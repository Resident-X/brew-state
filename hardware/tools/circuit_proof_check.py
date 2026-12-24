#!/usr/bin/env python3
"""The circuit proof's simulations, held to the schematic and to their committed results.

A board's circuit proof (`docs/board-design-method.md`, "Proving value-critical
circuits before layout") is a set of ngspice decks whose results are committed
beside them as logs. Nothing about a committed log says the deck still describes
the board or still gives that result, so this command checks both, for every
board whose `circuit-proof/` folder holds a `proof-conditions.yaml`:

1. Values. KiCad exports the board's schematic as a netlist, and every resistor
   and capacitor line of every deck that names a reference present in the
   schematic is held to that part's value there, to one part in a million. A
   deck line that names a part the schematic lacks, names a part the board does
   not fit, or carries a value that is not a number fails. A deck that stands a
   part at another value on purpose (a tolerance case) is listed under
   `value_differs` in the conditions file with the value and the reason; the
   listing is itself checked, so a listing the deck no longer needs fails.
2. Results. Every deck runs again, in a copy of the folder, and each measurement
   line it prints for a measurement the deck declares with `.meas`, or `meas` in a `.control` block, or asks a `print` for by name (`name =
   value`) is held to the same line in the committed log of the same name, to the
   relative tolerance the conditions file sets (`tolerance`, default 1e-3; a deck
   whose result is sensitive to the machine it runs on is given its own under
   `tolerances`, with the reason). A measurement the deck declares that its run or
   its log lacks, a run that exits non-zero, and a deck with no committed log
   fail. Other lines a simulator prints are not compared.

A file in the folder that is not a self-contained deck is listed under
`not_decks` in the conditions file and is neither compared nor run.

Exit status: 0 when every board passes, 1 when any check fails, 2 when the
command cannot run (a tool missing, no board opts in, a conditions file unreadable).
Needs Python 3.9 or newer with PyYAML, KiCad 10.0 or newer's `kicad-cli`, and
ngspice 47, the release the committed logs were written by (another release may print other
lines or differ in the third figure, and then fails the comparison).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

try:
    import yaml
except ImportError:  # pragma: no cover - reported by main
    yaml = None

CONDITIONS = "proof-conditions.yaml"
DEFAULT_TOLERANCE = 1e-3
VALUE_TOLERANCE = 1e-6
DECK_TIMEOUT_S = 600.0
TIMED_OUT = "timed out"
SCALES = {
    "": 1.0, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3,
    "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15,
}
NUMBER = re.compile(r"^([0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)(meg|mil|[tgkmunpf])?[a-z]*$", re.IGNORECASE)
PLAIN_NUMBER = re.compile(r"^-?[0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?$", re.IGNORECASE)
# a deck line for a board part, by the part's designator. A simulator takes an element's kind from its first letter, so a
# capacitor fitted at a resistor's position R202 is written CR202 and is held to R202; an RC202 is a part's own resistance
# (the ESR of C202) and is no board part.
DECK_PART = re.compile(r"^\s*(?:C(?=R[0-9]))?([RC][0-9]{3,4})\s+\S+\s+\S+\s+(\S+)", re.IGNORECASE)
MEASUREMENT = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s*=\s*(\S+)")
PLAIN_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
DECLARED_MEASUREMENT = re.compile(r"^\s*\.?meas(?:ure)?\s+\w+\s+([A-Za-z][A-Za-z0-9_]*)\b", re.IGNORECASE)


class CannotRun(Exception):
    """A tool or an input is missing, so no verdict can be given."""


def spice_value(text: str):
    """Return a SPICE value as a float, or None when it is not a plain number with a SPICE suffix."""
    match = NUMBER.match("".join(text.split()).replace("µ", "u"))
    if not match:
        return None
    scale = (match.group(2) or "").lower()
    if scale == "mil":
        return float(match.group(1)) * 25.4e-6
    return float(match.group(1)) * SCALES[scale]


def same_value(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance * max(abs(a), abs(b), 1e-30)


def load_conditions(folder: str) -> dict:
    path = os.path.join(folder, CONDITIONS)
    try:
        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as error:
        raise CannotRun(f"{path} cannot be read: {error}")
    if not isinstance(data, dict):
        raise CannotRun(f"{path} is not a mapping")
    known = {"schematic", "tolerance", "tolerances", "not_decks", "value_differs"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise CannotRun(f"{path} has unknown key(s): {', '.join(unknown)}")
    if not isinstance(data.get("schematic"), str):
        raise CannotRun(f"{path} needs `schematic`, the board's root schematic file name")
    data.setdefault("tolerance", DEFAULT_TOLERANCE)
    data.setdefault("not_decks", [])
    data.setdefault("value_differs", [])
    data.setdefault("tolerances", [])
    for entry in data["tolerances"]:
        if not isinstance(entry, dict) or {"deck", "tolerance", "reason"} - set(entry):
            raise CannotRun(f"{path}: every tolerances entry needs deck, tolerance and reason")
        if not str(entry["reason"]).strip():
            raise CannotRun(f"{path}: tolerances entry for {entry['deck']} has an empty reason")
    for entry in data["value_differs"]:
        if not isinstance(entry, dict) or {"ref", "deck", "value", "reason"} - set(entry):
            raise CannotRun(f"{path}: every value_differs entry needs ref, deck, value and reason")
        if not str(entry["reason"]).strip():
            raise CannotRun(f"{path}: value_differs entry for {entry['ref']} has an empty reason")
    return data


def schematic_values(kicad_cli: str, schematic: str, scratch: str) -> dict:
    """Export the netlist and return {reference: (value, do_not_populate)}."""
    target = os.path.join(scratch, "netlist.xml")
    done = subprocess.run(
        [kicad_cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", target, schematic],
        capture_output=True, text=True,
    )
    if done.returncode != 0 or not os.path.exists(target):
        raise CannotRun(f"kicad-cli could not export {schematic}: {(done.stderr or done.stdout).strip()}")
    parts = {}
    for comp in ET.parse(target).getroot().iter("comp"):
        fields = {f.get("name"): (f.text or "") for f in comp.iter("field")}
        # KiCad's own do-not-populate attribute is exported as an empty `dnp` property of the part; a `dnp` field is the
        # older convention this repository's sheets also use.
        flagged = any(prop.get("name") == "dnp" for prop in comp.findall("property"))
        parts[comp.get("ref")] = (comp.findtext("value") or "", flagged or fields.get("dnp", "").lower() == "true")
    return parts


def decks_in(folder: str, not_decks: list) -> list:
    return sorted(name for name in os.listdir(folder) if name.endswith(".cir") and name not in not_decks)


def check_values(folder: str, decks: list, parts: dict, conditions: dict) -> list:
    problems = []
    declared = {(e["ref"], e["deck"]): e for e in conditions["value_differs"]}
    used = set()
    for deck in decks:
        with open(os.path.join(folder, deck), encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
        for number, line in enumerate(lines, start=1):
            match = DECK_PART.match(line)
            if not match:
                continue
            ref, deck_text = match.group(1).upper(), match.group(2)
            where = f"{deck}:{number} {ref}"
            if ref not in parts:
                problems.append(f"{where}: the schematic has no such part")
                continue
            value_text, dnp = parts[ref]
            if dnp:
                problems.append(f"{where}: the board does not fit this part (do not populate), so the deck models a part that is not there")
                continue
            held, wanted = spice_value(deck_text), spice_value(value_text)
            if (ref, deck) in declared:
                used.add((ref, deck))
                stated = spice_value(str(declared[(ref, deck)]["value"]))
                if held is not None and wanted is not None and same_value(held, wanted, VALUE_TOLERANCE):
                    problems.append(f"{CONDITIONS}: value_differs lists {ref} in {deck} but the deck holds the schematic's own value, so the listing is not needed")
                elif held is None or stated is None or not same_value(held, stated, VALUE_TOLERANCE):
                    problems.append(f"{where}: the conditions file says {declared[(ref, deck)]['value']} but the deck has {deck_text}")
                continue
            if held is None or wanted is None:
                problems.append(f"{where}: cannot compare the deck's {deck_text!r} with the schematic's {value_text!r} as numbers")
            elif not same_value(held, wanted, VALUE_TOLERANCE):
                problems.append(f"{where}: the deck has {deck_text} and the schematic has {value_text}")
    for key in sorted(set(declared) - used):
        problems.append(f"{CONDITIONS}: value_differs lists {key[0]} in {key[1]}, which the deck has no line for")
    return problems


def declared_measurements(path: str) -> set:
    """The names a deck says it reports: `.meas` and `meas` lines, and the plain names a `print` line asks for."""
    names = set()
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = DECLARED_MEASUREMENT.match(line)
            if match:
                names.add(match.group(1).lower())
            words = line.split()
            if words and words[0].lower() == "print":
                names.update(w.lower() for w in words[1:] if PLAIN_NAME.match(w))
    return names


def measurements(path: str, names: set) -> dict:
    found = {}
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = MEASUREMENT.match(line.strip())
            if match and match.group(1).lower() in names:
                found[match.group(1).lower()] = match.group(2)
    return found


def run_deck(ngspice: str, folder: str, deck: str, timeout: float):
    """Run one deck; a run that outlasts the limit is reported with the status TIMED_OUT, not left to stall the gate."""
    log = os.path.join(folder, "rerun-" + deck[:-4] + ".log")
    try:
        done = subprocess.run([ngspice, "-b", deck, "-o", log], cwd=folder, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return deck, TIMED_OUT, log
    return deck, done.returncode, log


def differs(old: str, new: str, tolerance: float) -> bool:
    if PLAIN_NUMBER.match(old) and PLAIN_NUMBER.match(new):
        return not same_value(float(old), float(new), tolerance)
    return old != new


def check_results(ngspice: str, folder: str, decks: list, conditions: dict, workers: int, scratch: str, timeout: float = DECK_TIMEOUT_S) -> list:
    work = os.path.join(scratch, "rerun")
    shutil.copytree(folder, work, ignore=shutil.ignore_patterns("*.exit"))
    problems = []
    own = {e["deck"]: e["tolerance"] for e in conditions["tolerances"]}
    for deck in sorted(set(own) - set(decks)):
        problems.append(f"{CONDITIONS}: tolerances lists {deck}, which is not a deck of this folder")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda d: run_deck(ngspice, work, d, timeout), decks))
    for deck, status, log in results:
        committed = os.path.join(folder, deck[:-4] + ".log")
        if status == TIMED_OUT:
            problems.append(f"{deck}: ngspice did not finish within {timeout:g} s")
            continue
        if status != 0:
            problems.append(f"{deck}: ngspice exited {status}")
            continue
        if not os.path.exists(committed):
            problems.append(f"{deck}: no committed log {deck[:-4]}.log to hold the result to")
            continue
        names = declared_measurements(os.path.join(folder, deck))
        if not names:
            problems.append(f"{deck}: declares no measurement, so nothing could be compared")
            continue
        old, new = measurements(committed, names), measurements(log, names)
        tolerance = float(own.get(deck, conditions["tolerance"]))
        if not old and not new:
            problems.append(f"{deck}: neither the committed log nor the run holds a line for any of {', '.join(sorted(names))}, so nothing was compared")
            continue
        for name in sorted(names):
            if name not in new and name not in old:
                continue  # a level the run never reaches prints no line, in the committed log as in the run
            if name not in new:
                problems.append(f"{deck}: the run printed no line for {name} and the committed log has {name} = {old[name]}")
            elif name not in old:
                problems.append(f"{deck}: the run printed {name} = {new[name]} and the committed log has no such line")
            elif differs(old[name], new[name], tolerance):
                problems.append(f"{deck}: {name} was {old[name]} in the committed log and is {new[name]} now")
    return problems


def tracked_boards(root: str) -> list:
    done = subprocess.run(["git", "ls-files", "-z", "--", f"*/circuit-proof/{CONDITIONS}"], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise CannotRun(f"git could not list the tracked files: {done.stderr.strip()}")
    return sorted(os.path.join(root, os.path.dirname(os.path.dirname(p))) for p in done.stdout.split("\0") if p)


def check_board(board: str, kicad_cli: str, ngspice: str, workers: int, timeout: float = DECK_TIMEOUT_S) -> list:
    folder = os.path.join(board, "circuit-proof")
    conditions = load_conditions(folder)
    schematic = os.path.join(board, conditions["schematic"])
    if not os.path.exists(schematic):
        raise CannotRun(f"{schematic} does not exist")
    decks = decks_in(folder, conditions["not_decks"])
    if not decks:
        raise CannotRun(f"{folder} holds no deck")
    with tempfile.TemporaryDirectory() as scratch:
        parts = schematic_values(kicad_cli, schematic, scratch)
        problems = check_values(folder, decks, parts, conditions)
        problems += check_results(ngspice, folder, decks, conditions, workers, scratch, timeout)
    print(f"BOARD | {os.path.relpath(board)} | {len(decks)} deck(s) | {'FAIL' if problems else 'PASS'}")
    for problem in problems:
        print(f"  {problem}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=".", help="the repository root; every tracked board that opts in is checked")
    parser.add_argument("--board", action="append", help="check this board folder only (repeatable)")
    parser.add_argument("--kicad-cli", default=os.environ.get("KICAD_CLI", "kicad-cli"))
    parser.add_argument("--ngspice", default=os.environ.get("NGSPICE", "ngspice"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--deck-timeout", type=float, default=DECK_TIMEOUT_S, help="seconds one deck may run before it is a failure")
    args = parser.parse_args(argv)
    try:
        if yaml is None:
            raise CannotRun("PyYAML is not installed")
        for tool in (args.kicad_cli, args.ngspice):
            if shutil.which(tool) is None:
                raise CannotRun(f"{tool} is not installed or not on PATH (set KICAD_CLI or NGSPICE)")
        boards = [os.path.abspath(b) for b in args.board] if args.board else tracked_boards(os.path.abspath(args.root))
        if not boards:
            raise CannotRun(f"no tracked board has a circuit-proof/{CONDITIONS}")
        failed = False
        for board in boards:
            failed = bool(check_board(board, args.kicad_cli, args.ngspice, args.workers, args.deck_timeout)) or failed
    except CannotRun as error:
        print(f"circuit-proof: cannot run: {error}", file=sys.stderr)
        return 2
    print("circuit-proof: " + ("FAILED" if failed else "every deck matches its schematic and its committed result"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
