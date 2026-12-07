#!/usr/bin/env python3
"""A board's signal study, held to the board files it models and to its own committed figures.

A board's signal study (`<board>/signal-study/`) is a model of its layout: scripts that read the board's KiCad files, solve
and simulate, and write one number for each figure the study quotes. Nothing about a committed figure says the board still
is the one it was computed for, or that the scripts still give it, so this command checks both, for every tracked folder
holding a `conditions.yaml` beside a `manifest.yaml`:

1. Inputs. `manifest.yaml` names the commit the study models and lists every board file the study reads, by its path from the
   repository root, with its sha256.
   A file that is missing, or whose bytes differ from the recorded hash, fails, naming the file: a change to the board's
   copper stays red until its leaf re-runs the study and records the new hashes. This part reads no tool and is what the
   build round's board tooling tests run (`--manifest-only`).
2. Figures. The folder's own script (`run` in the conditions file, `run_study.py` by default) runs again, in a scratch tree
   holding the study's inputs, the tool files its conditions list and only the board files the manifest pins (so a script that reads any other board file fails),
   writing into a scratch directory, and the `figures.json` it writes is held to the committed `figures.json`, figure by figure, to the relative
   tolerance and absolute floor the conditions file states (a figure that is sensitive to the machine it runs on has an
   entry of its own, with its reason). A figure set that is empty on either side, a figure one side lacks, a figure that is not a number, a run that exits non-zero
   and a conditions entry no figure needs each fail, naming what is at fault. The decks and logs the run writes are
   regenerated and are not compared.

The tree is built from an allow-list, never by copying the folder: the study's scripts and source files `conditions.yaml` lists under
`inputs`, the two record files, the tooling and the pinned board files. The committed outputs (`figures.json`, `nets.json`,
`results.md`, the decks and logs) and anything else in the folder are not in it, so a script that reads one of them fails
instead of reproducing a committed figure.

Limit (threat model): the check catches accidental drift and stale or unpinned relative reads by the project's own scripts. It is
not a sandbox: a script that deliberately escapes the tree, by an absolute path to the real checkout or by an environment
variable, still reaches files the tree leaves out.

A study's run script reports a missing tool with exit status 75 alone; any other non-zero status, 2 from an argument error included,
is a failed study.

Exit status: 0 when every study passes, 1 when any check fails (a malformed manifest or conditions file included), 2 when
the command cannot run (a tool missing, no study found, a folder without its files). Needs Python 3.9 or newer with
PyYAML, and for the figures part the tools the study's script names (a C compiler and ngspice 47 for the main board's).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:  # pragma: no cover - reported by main
    yaml = None

CONDITIONS = "conditions.yaml"
MANIFEST = "manifest.yaml"
FIGURES = "figures.json"
CANNOT_RUN_STATUS = 75  # the exit status a study's run script reserves for "a tool I need is missing"; documented in run_study.py
DEFAULT_TOLERANCE = 1e-3
DEFAULT_ABSOLUTE = 1e-4
DEFAULT_SCRIPT = "run_study.py"
DEFAULT_TIMEOUT_S = 3600.0
MAX_LISTED = 40
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
# The board files a study's run script reads and so the manifest must pin, one of each (run_study.py refuses any other count).
REQUIRED_BOARD_FILES = ((".kicad_pcb", "layout"), (".kicad_pro", "project"))


class CannotRun(Exception):
    """A tool or an input is missing, so no verdict can be given."""


class Malformed(Exception):
    """A record of the study cannot be read; the study fails, naming the record."""


def load_yaml(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except OSError as error:
        raise Malformed(f"{path} cannot be read: {error}")
    except yaml.YAMLError as error:
        raise Malformed(f"{path} is not valid YAML: {error}")
    if not isinstance(data, dict):
        raise Malformed(f"{path} is not a mapping")
    return data


def load_manifest(folder: str) -> dict:
    path = os.path.join(folder, MANIFEST)
    data = load_yaml(path)
    unknown = sorted(set(data) - {"commit", "model_of", "inputs"})
    if unknown:
        raise Malformed(f"{path} has unknown key(s): {', '.join(unknown)}")
    if not isinstance(data.get("commit"), str) or not COMMIT.match(data["commit"]):
        raise Malformed(f"{path} needs `commit`, the 40 hexadecimal digits of the board commit the study models")
    inputs = data.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        raise Malformed(f"{path} needs `inputs`, a non-empty list of the board files the study reads")
    seen = set()
    for entry in inputs:
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
            raise Malformed(f"{path}: every inputs entry needs exactly path and sha256")
        if not isinstance(entry["path"], str) or not entry["path"].strip():
            raise Malformed(f"{path}: an inputs entry has no path")
        if not isinstance(entry["sha256"], str) or not SHA256.match(entry["sha256"]):
            raise Malformed(f"{path}: the sha256 of {entry['path']} is not 64 lowercase hexadecimal digits")
        normal = os.path.normpath(entry["path"])
        if os.path.isabs(normal) or normal == ".." or normal.startswith(".." + os.sep) or normal != entry["path"]:
            raise Malformed(f"{path}: {entry['path']} must be a normalised path relative to the repository root, with no `..`")
        if normal in seen:
            raise Malformed(f"{path}: {entry['path']} is listed twice")
        seen.add(normal)
    for suffix, what in REQUIRED_BOARD_FILES:
        count = sum(1 for p in seen if p.endswith(suffix))
        if count != 1:
            raise Malformed(f"{path} must pin exactly one {suffix} file, the board's {what}, which the study reads; it pins {count}")
    return data


def load_conditions(folder: str) -> dict:
    path = os.path.join(folder, CONDITIONS)
    data = load_yaml(path)
    unknown = sorted(set(data) - {"run", "timeout_s", "tolerance", "absolute", "tolerances", "tooling", "inputs"})
    if unknown:
        raise Malformed(f"{path} has unknown key(s): {', '.join(unknown)}")
    data.setdefault("run", DEFAULT_SCRIPT)
    data.setdefault("timeout_s", DEFAULT_TIMEOUT_S)
    data.setdefault("tolerance", DEFAULT_TOLERANCE)
    data.setdefault("absolute", DEFAULT_ABSOLUTE)
    data.setdefault("tolerances", [])
    data.setdefault("tooling", [])
    data.setdefault("inputs", [])
    if not isinstance(data["run"], str) or os.path.basename(data["run"]) != data["run"]:
        raise Malformed(f"{path}: `run` must be the name of a script in the study's folder")
    for key in ("timeout_s", "tolerance", "absolute"):
        if isinstance(data[key], bool) or not isinstance(data[key], (int, float)) or data[key] < 0 or not math.isfinite(data[key]):
            raise Malformed(f"{path}: `{key}` must be a non-negative number")
    if not isinstance(data["tooling"], list) or not all(isinstance(t, str) and t == os.path.normpath(t) and not os.path.isabs(t) and not t.startswith("..") for t in data["tooling"]):
        raise Malformed(f"{path}: `tooling` must be a list of normalised repository paths of the tool files the study imports")
    if not isinstance(data["inputs"], list):
        raise Malformed(f"{path}: `inputs` must be a list of the study's files the study reads")
    escaping = [str(t) for t in data["inputs"] if not (isinstance(t, str) and t == os.path.normpath(t) and not os.path.isabs(t) and not t.startswith(".."))]
    if escaping:
        raise Malformed(f"{path}: `inputs` must be normalised paths from the study's folder; not so: {', '.join(escaping)}")
    outputs = [t for t in data["inputs"] if os.path.basename(t) in (FIGURES, "nets.json", "results.md") or t.split(os.sep)[0] == "decks"]
    if outputs:
        raise Malformed(f"{path}: `inputs` lists {', '.join(outputs)}, which the study writes; a committed output is not an input")
    if not isinstance(data["tolerances"], list):
        raise Malformed(f"{path}: `tolerances` must be a list")
    for entry in data["tolerances"]:
        if not isinstance(entry, dict) or {"figure", "tolerance", "reason"} - set(entry) or set(entry) - {"figure", "tolerance", "absolute", "reason"}:
            raise Malformed(f"{path}: every tolerances entry needs figure, tolerance and reason (and may state absolute)")
        if not str(entry["reason"]).strip():
            raise Malformed(f"{path}: the tolerances entry for {entry['figure']} has an empty reason")
        for key in ("tolerance", "absolute"):
            if key in entry and (isinstance(entry[key], bool) or not isinstance(entry[key], (int, float)) or entry[key] < 0):
                raise Malformed(f"{path}: the tolerances entry for {entry['figure']} has a {key} that is not a non-negative number")
    return data


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_manifest(root: str, manifest: dict) -> list:
    problems = []
    for entry in manifest["inputs"]:
        target = os.path.join(root, entry["path"])
        shown = os.path.relpath(target)
        if not os.path.isfile(target):
            problems.append(f"{shown}: the study reads this board file and it does not exist")
            continue
        actual = sha256_of(target)
        if actual != entry["sha256"]:
            problems.append(
                f"{shown}: its sha256 is {actual} and the manifest records {entry['sha256']}, so the board file differs from the "
                f"one the study models (commit {manifest['commit'][:8]}); re-run the study and record the new hashes"
            )
    return problems


def tolerance_for(name: str, conditions: dict):
    for entry in conditions["tolerances"]:
        if fnmatch.fnmatchcase(name, entry["figure"]):
            return float(entry["tolerance"]), float(entry.get("absolute", conditions["absolute"]))
    return float(conditions["tolerance"]), float(conditions["absolute"])


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def compare_figures(committed: dict, rerun: dict, conditions: dict) -> list:
    problems = []
    for side, figures in (("committed output", committed), ("re-run", rerun)):
        if not figures:
            problems.append(f"the {side} holds no figure at all, so there is nothing to hold the study to")
    for name in sorted(set(committed) | set(rerun)):
        if name not in rerun:
            problems.append(f"{name}: the committed output holds {committed[name]!r} and the re-run has no such figure")
        elif name not in committed:
            problems.append(f"{name}: the re-run gives {rerun[name]!r} and the committed output has no such figure")
        elif not is_number(committed[name]) or not is_number(rerun[name]):
            problems.append(f"{name}: not a number (committed {committed[name]!r}, re-run {rerun[name]!r})")
        else:
            old, new = float(committed[name]), float(rerun[name])
            relative, absolute = tolerance_for(name, conditions)
            allowed = max(relative * max(abs(old), abs(new)), absolute)
            if abs(old - new) > allowed:
                problems.append(f"{name}: {old:g} in the committed output and {new:g} on the re-run, further apart than the {allowed:g} the conditions allow")
    names = set(committed) | set(rerun)
    for entry in conditions["tolerances"]:
        if not any(fnmatch.fnmatchcase(n, entry["figure"]) for n in names):
            problems.append(f"{CONDITIONS}: the tolerances entry for {entry['figure']} matches no figure")
    return problems


def read_figures(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as error:
        raise Malformed(f"{path} cannot be read: {error}")
    except ValueError as error:
        raise Malformed(f"{path} is not valid JSON: {error}")
    if not isinstance(data, dict):
        raise Malformed(f"{path} is not a mapping of figure names to numbers")
    return data


def rerun(root: str, folder: str, manifest: dict, conditions: dict, extra: list, scratch: str) -> dict:
    """Run the study's script in a scratch tree holding only its declared inputs and the board files the manifest pins.

    The tree has the repository's own layout and is built from an allow-list: the run script, the two record files, the
    files `inputs` lists, the tooling and the pinned board files. A script that opens any other board file, or a committed
    output of the study, finds nothing there and fails.
    """
    script = os.path.join(folder, conditions["run"])
    if not os.path.isfile(script):
        raise Malformed(f"{script} does not exist, so the study cannot be re-run")
    tree = os.path.join(scratch, "tree")
    where = os.path.relpath(folder, root)
    own = [os.path.join(where, name) for name in dict.fromkeys([conditions["run"], CONDITIONS, MANIFEST, *conditions["inputs"]])]
    for relative in own + [e["path"] for e in manifest["inputs"]] + conditions["tooling"]:
        source = os.path.join(root, relative)
        target = os.path.join(tree, relative)
        if not os.path.isfile(source):
            raise Malformed(f"{relative} does not exist, so the study cannot be re-run")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if not os.path.exists(target):
            shutil.copyfile(source, target)
    out = os.path.join(scratch, "out")
    os.makedirs(out)
    command = [sys.executable, os.path.join(tree, where, conditions["run"]), "--out", out, "--root", tree, *extra]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=float(conditions["timeout_s"]), cwd=tree)
    except subprocess.TimeoutExpired:
        raise Malformed(f"{conditions['run']} did not finish within {conditions['timeout_s']:g} s")
    if done.returncode == CANNOT_RUN_STATUS:
        raise CannotRun(f"{conditions['run']} cannot run: {(done.stderr or done.stdout).strip()}")
    if done.returncode != 0:
        tail = "\n".join((done.stderr or done.stdout).strip().splitlines()[-8:])
        raise Malformed(f"{conditions['run']} exited {done.returncode} (it may read only the board files {MANIFEST} pins): {tail}")
    return read_figures(os.path.join(out, FIGURES))


def check_study(folder: str, manifest_only: bool, extra: list, root: str) -> list:
    """The problems of one study folder; Malformed records are problems of the folder, tool absences raise CannotRun."""
    problems = []
    try:
        manifest = load_manifest(folder)
        problems += check_manifest(root, manifest)
        conditions = load_conditions(folder)
        if manifest_only:
            return problems
        committed = read_figures(os.path.join(folder, FIGURES))
        with tempfile.TemporaryDirectory() as scratch:
            problems += compare_figures(committed, rerun(root, folder, manifest, conditions, extra, scratch), conditions)
    except Malformed as error:
        problems.append(str(error))
    return problems


def tracked_studies(root: str) -> list:
    done = subprocess.run(["git", "ls-files", "-z", "--", f"*/{CONDITIONS}"], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise CannotRun(f"git could not list the tracked files: {done.stderr.strip()}")
    return sorted(os.path.join(root, os.path.dirname(p)) for p in done.stdout.split("\0") if p and os.path.basename(os.path.dirname(p)) == "signal-study")


def report(folder: str, problems: list) -> None:
    print(f"STUDY | {os.path.relpath(folder)} | {'FAIL' if problems else 'PASS'}")
    for problem in problems[:MAX_LISTED]:
        print(f"  {problem}")
    if len(problems) > MAX_LISTED:
        print(f"  ... and {len(problems) - MAX_LISTED} more")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=".", help="the repository root; every tracked signal-study folder is checked")
    parser.add_argument("--folder", action="append", help="check this study folder only (repeatable)")
    parser.add_argument("--manifest-only", action="store_true", help="hold the board files to the manifest's hashes and run nothing else")
    parser.add_argument("--ngspice", default=os.environ.get("NGSPICE", "ngspice"))
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    try:
        if yaml is None:
            raise CannotRun("PyYAML is not installed")
        if not args.manifest_only:
            for tool in (args.ngspice, args.cc):
                if shutil.which(tool) is None:
                    raise CannotRun(f"{tool} is not installed or not on PATH (set NGSPICE or CC)")
        folders = [os.path.abspath(f) for f in args.folder] if args.folder else tracked_studies(os.path.abspath(args.root))
        if not folders:
            raise CannotRun(f"no tracked signal-study folder has a {CONDITIONS}")
        failed = False
        for folder in folders:
            problems = check_study(folder, args.manifest_only, ["--ngspice", args.ngspice, "--cc", args.cc, "--workers", str(args.workers)], os.path.abspath(args.root))
            report(folder, problems)
            failed = bool(problems) or failed
    except CannotRun as error:
        print(f"signal-study: cannot run: {error}", file=sys.stderr)
        return 2
    scope = "every pinned board file matches its recorded hash" if args.manifest_only else "every pinned board file matches its recorded hash and every figure re-runs to its committed value"
    print("signal-study: " + ("FAILED" if failed else scope))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
