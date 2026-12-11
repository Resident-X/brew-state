#!/usr/bin/env python3
"""Replay merged pull requests against today's verification units, to show selection by unit loses no coverage.

The build round runs each unit whose declared inputs changed since it last
passed (round_gate, unit_passes). Before it, the round chose whole tiers by
changed path. This tool replays the most recent merged pull requests against
today's units and declarations, the recorded passes disregarded, and for each
states:

- the units the old tier selection ran and the units the new selection runs,
  with the time each takes from a per-unit durations file (the unit-durations
  artifact of the last nightly that ran in full);
- every unit the old selection ran and the new one skips, which passes only when
  the unit's reads hold none of the changed files;
- every unit whose reads hold a changed file, which passes only when the new
  selection runs it.

A unit's reads are the ones the nightly established, read from a reads file
(`reads`, below): for a Python unit the files it was seen to open, list or pass
to a process; for a build, a firmware unit-test suite and a host run the
compiler's dependency output; for reads inside a tool a board or emulation unit
starts, which are not observed, the unit's declared inputs, and the record marks
that for those units the check can only confirm the declaration. With no reads
file, every unit's reads are its declared inputs and the record says so. A
changed file that no longer exists is matched by its path against the declared
folders and globs.

The old selection is the round gate as it stood at the base commit, read from
that commit and run on each pull request's changed paths; the files the board
designs and the document generator read, which it asked the task runner for,
are given as their listings stand today.

Usage:
  round_replay.py reads --observations DIR [--out FILE]
      the reads each unit was seen to make in a complete verification whose
      observation folder is DIR, as JSON (the nightly publishes it as unit-reads)
  round_replay.py replay --base REF [--count N] [--reads FILE] [--durations FILE] [--format text|json]
      replay the N pull requests merged most recently before REF (default 30)
Exit status of replay: 0 when no pull request loses coverage, 1 when one does, 2 when it cannot run.
"""

from __future__ import annotations

import argparse
import configparser
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_reads  # noqa: E402

#: The kinds whose reads happen, in part, inside a tool the unit starts, where they are not observed: for these the
#: unit's declared inputs stand for its reads, and the check can only confirm the declaration.
TOOL_KINDS = ("design", "viewer-test")
#: The tasks whose units start a tool whose reads are not observed.
TOOL_TASKS = ("fw:emulate",)
#: What the record says of a unit that nothing in the observation folders observed.
NOT_OBSERVED = "declared, not observed"

#: The old tiers, as the round gate at the base commit named them, and the tasks whose units each covered.
OLD_TIERS = {
    "host": ("fw:build", "fw:check", "fw:test", "fw:run"),
    "docs": ("docs:check",),
    "emulation": ("fw:emulate",),
    "frozen": ("hw:frozen-passes",),
    "board": ("hw:verify", "hw:test:round"),
    "twin-model": ("twin:test:model",),
    "twin-viewer": ("twin:test:viewer",),
    "twin-bridge": ("twin:test:bridge",),
}

#: The tasks whose units the round selects today and no old tier ran, so the old selection ran none of them: the
#: printed case's test units. They are replayed all the same, so a pull request changing a file they read is
#: checked to select them.
NEW_TASKS = ("hw:case:test",)


def _git(root: str, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", root, *arguments], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"round_replay: CANNOT RUN | git {' '.join(arguments[:2])} failed: {done.stderr.strip()}")
    return done.stdout


# --- The reads the nightly established -------------------------------------------------


def merged_observations(folders: Sequence[str], target: str) -> str:
    """One observation folder holding what several held: each folder's unit and script logs under names of their
    own, and its duration and gate records appended, so a unit observed in any of them is observed in the result."""
    import shutil  # noqa: PLC0415

    for kind in ("units", "scripts"):
        os.makedirs(os.path.join(target, kind), exist_ok=True)
    for number, folder in enumerate(folders):
        for kind in ("units", "scripts"):
            for name in sorted(os.listdir(os.path.join(folder, kind))) if os.path.isdir(os.path.join(folder, kind)) else []:
                shutil.copy(os.path.join(folder, kind, name), os.path.join(target, kind, f"{number}-{name}"))
        for name in ("durations.jsonl", "gates.jsonl"):
            source = os.path.join(folder, name)
            if os.path.isfile(source):
                with open(source, encoding="utf-8") as handle, open(os.path.join(target, name), "a", encoding="utf-8") as out:
                    out.write(handle.read())
    return target


def merged_records(records: Sequence[dict]) -> dict:
    """The reads records of several jobs as one: each unit takes the entries that observed something of it, their
    reads and listings united; a unit no job observed stays held to its declared inputs, labelled not observed."""
    merged: Dict[str, dict] = {}
    for record in records:
        for unit, entry in record["units"].items():
            held = merged.get(unit)
            if held is None or (held["source"] == NOT_OBSERVED and entry["source"] != NOT_OBSERVED):
                merged[unit] = {"reads": list(entry["reads"]), "listed": list(entry.get("listed", [])),
                                "source": entry["source"]}
            elif entry["source"] != NOT_OBSERVED:
                held["reads"] = sorted(set(held["reads"]) | set(entry["reads"]))
                held["listed"] = sorted(set(held["listed"]) | set(entry.get("listed", [])))
            elif held["source"] == NOT_OBSERVED:
                held["reads"] = sorted(set(held["reads"]) | set(entry["reads"]))
    return {"units": merged}


def observed_reads(root: str, folder: str) -> dict:
    """Each unit's reads from a complete verification's observation folder, and where they came from."""
    import unit_reads_check as check  # noqa: PLC0415 - the judge's own readers of the observation folder

    root = os.path.abspath(root)
    catalogue = unit_reads.discover(root)
    resolver = unit_reads.Resolver(catalogue)
    tracked = check.Tracked(check.tracked_files(root))
    # The events are filed under their units, and read into paths, exactly as the read check's judge does it, so a
    # read that is a finding there is a read the replay holds the unit to. A group's one process and a task's
    # launcher belong to no single unit: the judge holds each to the union of its units, and none is given them.
    events = check.collect_events(root, folder, catalogue, {}).events

    def paths_of(recorded: List[dict]) -> Tuple[Set[str], Set[str]]:
        files: Set[str] = set()
        listed: Set[str] = set()
        for what, relative, _how, _tool in check.interpret_events(recorded, root, tracked):
            if what == "file":
                files.add(relative)
            elif what == "folder":
                listed.add(relative)
        return files, listed

    answer = {}
    for unit in catalogue.units:
        if unit.declaration is None:
            continue
        try:
            declared = sorted(resolver.unit(unit).files)
        except unit_reads.Refused:
            continue
        seen: Set[str] = set()
        listed: Set[str] = set()
        source = "observed"
        if unit.kind in check.OBSERVED_KINDS:
            seen, listed = paths_of(events.get(unit.id, []))
            if unit.id not in events or not check.has_reads(events[unit.id]):
                # Nothing of it was observed in this record: it is held to its declared inputs, never to no reads.
                seen, listed, source = set(declared), set(), NOT_OBSERVED
        elif unit.kind in check.BUILD_KINDS and unit.dependencies:
            seen = {relative for _, path in check.dependency_paths(os.path.join(root, unit.dependencies))
                    for relative in [check._relative(path, root)] if relative in tracked}
            source = "dependency output"
            if not seen:
                # No compiler output where this job ran: held to its declared inputs, never to no reads.
                seen, source = set(declared), NOT_OBSERVED
        elif unit.kind in ("host-run", "suite"):
            name = unit.id.split(":", 1)[1]
            environment = name if unit.kind == "host-run" else suite_environment(root, name)
            build = os.path.join(root, "firmware", ".pio", "build", environment or name)
            # Every suite built in an environment compiles that environment's shared sources, so those are each
            # one's reads; only the objects of another suite's own test folder are not.
            seen = {relative for dependency, path in check.dependency_paths(build)
                    if unit.kind == "host-run" or not _another_suites(dependency, build, name)
                    for relative in [check._relative(path, root)] if relative in tracked}
            source = "dependency output"
            if not seen:
                seen, source = set(declared), NOT_OBSERVED
        else:
            # A design is checked inside KiCad, where its reads are not observed: its declared inputs stand for
            # its reads and the check only confirms the declaration.
            seen, source = set(declared), "declared, confirmed only"
        if (unit.kind in TOOL_KINDS or unit.task in TOOL_TASKS) and source != NOT_OBSERVED:
            seen |= set(declared)
            source = "declared, confirmed only"
        answer[unit.id] = {"reads": sorted(seen), "listed": sorted(listed), "source": source}
    return {"units": answer}


def suite_environment(root: str, suite: str) -> Optional[str]:
    """The environment of the firmware's project file that builds a unit-test suite, the one whose test filter names it."""
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read(os.path.join(root, "firmware", "platformio.ini"), encoding="utf-8")
    except (OSError, configparser.Error):
        return None
    for section in parser.sections():
        if section.startswith("env:") and suite in re.split(r"[,\s]+", parser.get(section, "test_filter", fallback="")):
            return section[len("env:"):]
    return None


def _another_suites(dependency: str, build: str, suite: str) -> bool:
    """Whether a dependency file lies in the build folder of another suite's own test objects."""
    parts = os.path.relpath(dependency, build).split(os.sep)
    return len(parts) > 2 and parts[0] == "test" and parts[1] != suite


# --- The old selection --------------------------------------------------------------------


def old_gate(root: str, base: str):
    """The round gate as it stood at the base commit, loaded from that commit."""
    folder = tempfile.mkdtemp(prefix="old-round-gate-")
    for name in ("round_gate.py", "task_gate.py"):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(_git(root, "show", f"{base}:firmware/tools/{name}"))
    sys.path.insert(0, folder)
    try:
        spec = importlib.util.spec_from_file_location("old_round_gate", os.path.join(folder, "round_gate.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules["old_round_gate"] = module
        saved = sys.modules.pop("task_gate", None)
        spec.loader.exec_module(module)
        if saved is not None:
            sys.modules["task_gate"] = saved
    finally:
        sys.path.remove(folder)
    return module


def listings(root: str) -> Tuple[List[str], List[str]]:
    """The files the board designs read and the files the document generator reads, as listed today."""
    board = subprocess.run([sys.executable, os.path.join(root, "hardware", "tools", "board_check.py"), "--root", root,
                            "--list-reads"], capture_output=True, text=True, check=False).stdout
    documents = subprocess.run([sys.executable, os.path.join(root, "firmware", "tools", "generate_component_docs.py"),
                                "reads", "--root", root], capture_output=True, text=True, check=False).stdout
    return ([line.split(" | ")[-1] for line in board.splitlines() if line.strip()],
            [line.strip() for line in documents.splitlines() if line.strip()])


def old_selection(gate, paths: List[str], board: List[str], documents: List[str]) -> Set[str]:
    """The old tiers that would have run for a change to these paths."""
    change = gate.Change("head", "base", sorted(paths), lines={}, untracked=[])
    chosen = set()
    if gate.host_scope(change).run:
        chosen.add("host")
    if gate.scope(change).run_emulation:
        chosen.add("emulation")
    if gate.board_scope(change, lambda: (board, "")).run:
        chosen.add("board")
    if gate.frozen_scope(change).run:
        chosen.add("frozen")
    if gate.docs_scope(change, lambda: (documents, "")).run:
        chosen.add("docs")
    for unit in getattr(gate, "TWIN_UNITS", ()):
        if gate.twin_scope(change, unit, lambda: (board, "")).run:
            chosen.add(f"twin-{unit.key}")
    return chosen


# --- The replay ---------------------------------------------------------------------------


def merged(root: str, base: str, count: int) -> List[Tuple[str, str, List[str]]]:
    """The pull requests merged most recently before the base: (commit, subject, changed paths)."""
    found = []
    for line in _git(root, "log", "--first-parent", "--merges", f"-{count}", "--format=%H%x09%s", base).splitlines():
        commit, subject = line.split("\t", 1)
        paths = [path for path in _git(root, "diff", "--name-only", "--no-renames", f"{commit}^1", commit).splitlines()
                 if path]
        found.append((commit, subject, paths))
    return found


def new_selection(paths: List[str], inputs: Dict[str, unit_reads.Inputs], raw: Dict[str, List[str]]) -> Set[str]:
    """The units whose declared inputs hold a changed path, a path no longer in the tree matched by its entries."""
    chosen = set()
    for unit, held in inputs.items():
        entries = held.entries + raw.get(unit, [])
        for path in paths:
            if path in held.files or any(unit_reads.expand(entry, [path]) for entry in entries):
                chosen.add(unit)
                break
    return chosen


def replay(root: str, base: str, count: int, reads: Optional[dict], durations: Optional[dict]) -> dict:
    root = os.path.abspath(root)
    catalogue = unit_reads.discover(root)
    resolver = unit_reads.Resolver(catalogue)
    inputs: Dict[str, unit_reads.Inputs] = {}
    raw: Dict[str, List[str]] = {}
    undeclared = []
    round_tasks = {task for tasks in OLD_TIERS.values() for task in tasks} | set(NEW_TASKS)
    for unit in catalogue.units:
        if unit.task not in round_tasks:
            continue
        if unit.declaration is None:
            undeclared.append(unit.id)
            continue
        try:
            inputs[unit.id] = resolver.unit(unit)
        except unit_reads.Refused:
            undeclared.append(unit.id)
            continue
        if unit.listing:
            name = unit.id.split(":", 1)[1]
            command = [part.replace("{name}", name) for part in shlex.split(unit.listing)]
            command[0] = sys.executable if command[0] in ("python", "python3") else command[0]
            listed = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False).stdout
            raw[unit.id] = [line.strip() for line in listed.splitlines() if line.strip().endswith("/")]
    tiers = {unit.id: tier for unit in catalogue.units for tier, tasks in OLD_TIERS.items() if unit.task in tasks}
    gate = old_gate(root, base)
    board, documents = listings(root)
    seconds = (durations or {}).get("units", {})
    known = (reads or {}).get("units", {})
    reads_of = {unit: set(known[unit]["reads"]) if unit in known and known[unit].get("source") != NOT_OBSERVED
                else set(held.files) for unit, held in inputs.items()}
    not_observed = sorted(unit for unit in inputs if reads and known.get(unit, {}).get("source") in (NOT_OBSERVED, None))
    listed_of = {unit: set(known.get(unit, {}).get("listed", [])) for unit in inputs}
    source = {unit: (reads or {}).get("units", {}).get(unit, {}).get("source", "declared (no reads file)")
              for unit in inputs}
    records, lost = [], 0
    for commit, subject, paths in merged(root, base, count):
        old_tiers = old_selection(gate, paths, board, documents)
        old = {unit for unit, tier in tiers.items() if tier in old_tiers} | set(undeclared)
        new = new_selection(paths, inputs, raw) | set(undeclared)
        changed = set(paths)
        folders = {os.path.dirname(path) for path in paths}

        def reads_changed(unit: str) -> bool:
            return bool(reads_of[unit] & changed or listed_of[unit] & folders)

        skipped_wrongly = sorted(unit for unit in old - new if unit in reads_of and reads_changed(unit))
        missed = sorted(unit for unit in reads_of if reads_changed(unit) and unit not in new)
        lost += bool(skipped_wrongly or missed)
        records.append({
            "commit": commit, "pull_request": subject, "changed": paths,
            "old_tiers": sorted(old_tiers), "old_units": len(old), "new_units": sorted(new),
            "old_seconds": round(sum(seconds.get(unit, 0.0) for unit in old), 1),
            "new_seconds": round(sum(seconds.get(unit, 0.0) for unit in new), 1),
            "old_skipped_by_new": len(old - new),
            "skipped_but_reads_a_changed_file": skipped_wrongly,
            "reads_a_changed_file_but_not_selected": missed,
        })
    confirmed_only = sorted(unit for unit, where in source.items() if where == "declared, confirmed only")
    return {"base": base, "count": len(records), "units": len(inputs), "undeclared": undeclared,
            "reads": "the nightly's" if reads else "declared inputs (no reads file given)",
            "confirmed_only": confirmed_only, "not_observed": not_observed, "durations_run": (durations or {}).get("run"),
            "pull_requests": records, "lost_coverage": lost}


def text(answer: dict) -> str:
    lines = [f"Replayed the {answer['count']} pull requests merged most recently before {answer['base']} against "
             f"{answer['units']} units; reads are {answer['reads']}."]
    if answer["confirmed_only"]:
        lines.append(f"{len(answer['confirmed_only'])} unit(s) read inside a tool they start, so for them the reads "
                     "are their declared inputs and the check only confirms the declaration.")
    if answer.get("not_observed"):
        lines.append(f"{len(answer['not_observed'])} unit(s) have no observation in the record, so for them the reads "
                     "are their declared inputs and nothing was observed.")
    for record in answer["pull_requests"]:
        verdict = "LOST COVERAGE" if (record["skipped_but_reads_a_changed_file"]
                                      or record["reads_a_changed_file_but_not_selected"]) else "ok"
        lines.append(f"{verdict} | {record['pull_request'][:70]} | {len(record['changed'])} changed file(s) | old: "
                     f"{record['old_units']} unit(s), {record['old_seconds']} s ({', '.join(record['old_tiers']) or 'none'}) "
                     f"| new: {len(record['new_units'])} unit(s), {record['new_seconds']} s")
        for unit in record["skipped_but_reads_a_changed_file"]:
            lines.append(f"    {unit}: the old selection ran it, the new one skips it, and it reads a changed file")
        for unit in record["reads_a_changed_file_but_not_selected"]:
            lines.append(f"    {unit}: reads a changed file and is not selected")
    lines.append(f"{answer['lost_coverage']} of {answer['count']} pull request(s) lose coverage.")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the repository root")
    commands = parser.add_subparsers(dest="command", required=True)
    reads = commands.add_parser("reads", help="the reads each unit was seen to make")
    reads.add_argument("--observations", action="append", default=[],
                       help="an observation folder; repeat it to merge the folders of several jobs")
    reads.add_argument("--merge", nargs="+", metavar="RECORD",
                       help="reads records, as each job wrote them where its build output was, to merge into one")
    reads.add_argument("--out")
    play = commands.add_parser("replay", help="replay merged pull requests")
    play.add_argument("--base", required=True)
    play.add_argument("--count", type=int, default=30)
    play.add_argument("--reads")
    play.add_argument("--durations")
    play.add_argument("--format", choices=("text", "json"), default="text")
    arguments = parser.parse_args(argv)
    if arguments.command == "reads":
        if bool(arguments.merge) == bool(arguments.observations):
            parser.error("reads takes observation folders to read or records to merge, one of the two")
        if arguments.merge:
            records = []
            for path in arguments.merge:
                with open(path, encoding="utf-8") as handle:
                    records.append(json.load(handle))
            answer = merged_records(records)
        else:
            with tempfile.TemporaryDirectory() as scratch:
                folder = (arguments.observations[0] if len(arguments.observations) == 1
                          else merged_observations(arguments.observations, scratch))
                answer = observed_reads(arguments.root, folder)
        if arguments.out:
            with open(arguments.out, "w", encoding="utf-8") as handle:
                json.dump(answer, handle, indent=1, sort_keys=True)
        else:
            json.dump(answer, sys.stdout, indent=1, sort_keys=True)
        return 0

    def load(path: Optional[str]) -> Optional[dict]:
        if not path:
            return None
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    answer = replay(arguments.root, arguments.base, arguments.count, load(arguments.reads), load(arguments.durations))
    if arguments.format == "json":
        json.dump(answer, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        print(text(answer))
    return 1 if answer["lost_coverage"] else 0


if __name__ == "__main__":
    sys.exit(main())
