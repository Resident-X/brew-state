#!/usr/bin/env python3
"""Record the test identifiers each suite runs before and after a restructuring, and judge every difference.

Restructuring moves tests between modules but removes none. This lists the
identifiers each suite holds in two trees, the base commit's and the branch's,
and compares them with a file that names each move, old identifier and new:

    <module path>::<Class>.<test>  ->  <module path>::<Class>.<test>

An identifier the base holds and the branch does not is fine only when a move
names it and its new identifier is in the branch; a move that names an old
identifier the base never held, a new one the branch lacks, or an old one the
branch still holds is a stale move and fails. A module that cannot be loaded in
either tree fails, since its tests would be missing from the record without
anyone noticing. Identifiers the branch holds beyond the moves' targets are
listed as added, by module, so a reader sees them; they are tests written for
the change and do not fail the record.

The suites are the unittest folders of the repository's tiers, each module loaded
by its own process as the runner would load it, and the printed case's test
folder, which runs under pytest and is read from its source, a test function or
a test method, so no CAD environment is needed to list it.

Usage:
  suite_identifiers.py list --tree DIR [--workers N]       print one tree's identifiers, as JSON
  suite_identifiers.py compare --before FILE --after FILE [--moves FILE] [--format text|json]
  suite_identifiers.py record --base REF [--head REF] [--moves FILE] [--workers N] [--format text|json]
                             [--output FILE]               list the commits' trees and compare them
Exit status: 0 when every difference is a move, 1 when one is not, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: The folders of Python test modules the unittest suites run, relative to the repository.
UNITTEST_SUITES = (
    "firmware/tools/tests",
    "firmware/tools/record_tests",
    "firmware/emulation/tests",
    "hardware/tools/tests",
    "twin/model/tests",
    "twin/bridge",
)

#: The folders of test modules that run under pytest, read from their source.
PYTEST_SUITES = ("hardware/sunbeam-em7000/heater-wall-board/case/tests",)

#: Where the moves of the restructuring are recorded, relative to the repository.
MOVES_FILE = "firmware/tools/test-identifier-moves.txt"

LOAD_ERROR = "LOAD-ERROR"
MOVE_ARROW = "->"
LOAD_SECONDS = 900

LOADER = r"""
import os, sys, unittest
folder, module = sys.argv[1], sys.argv[2]
sys.path.insert(0, folder)
os.chdir(folder)

def walk(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from walk(test)
        elif type(test).__name__ == "_FailedTest":
            try:
                getattr(test, test._testMethodName)()
            except BaseException as error:
                raise RuntimeError(str(error).strip().splitlines()[-1] if str(error).strip() else repr(error))
        else:
            yield test.id()

try:
    for identifier in walk(unittest.defaultTestLoader.loadTestsFromName(module)):
        print(identifier)
except BaseException as error:
    print("LOAD-ERROR " + repr(error)[:300])
    sys.exit(3)
"""


class Refused(Exception):
    """A moves file or a request the tool cannot act on."""


def _modules(root: str, folder: str) -> List[str]:
    directory = os.path.join(root, folder)
    if not os.path.isdir(directory):
        return []
    return sorted(name for name in os.listdir(directory) if name.startswith("test") and name.endswith(".py"))


def _load_unittest(root: str, folder: str, module: str) -> List[str]:
    path = f"{folder}/{module}"
    try:
        done = subprocess.run([sys.executable, "-c", LOADER, os.path.join(root, folder), module[:-3]],
                              capture_output=True, text=True, check=False, timeout=LOAD_SECONDS)
    except subprocess.TimeoutExpired:
        return [f"{path}::{LOAD_ERROR} timed out after {LOAD_SECONDS} seconds"]
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    failed = [line for line in lines if line.startswith(LOAD_ERROR + " ")]
    if done.returncode != 0 or failed:
        reason = failed[0][len(LOAD_ERROR) + 1:] if failed else (done.stderr.strip().splitlines() or ["no output"])[-1]
        return [f"{path}::{LOAD_ERROR} {reason}"]
    prefix = module[:-3] + "."
    return [f"{path}::{line[len(prefix):] if line.startswith(prefix) else line}" for line in lines]


def _static_pytest(root: str, folder: str, module: str) -> List[str]:
    path = f"{folder}/{module}"
    try:
        with open(os.path.join(root, path), encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
    except (OSError, SyntaxError) as error:
        return [f"{path}::{LOAD_ERROR} {error}"]
    found: List[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found.append(f"{path}::{node.name}")
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name.startswith("test"):
                    found.append(f"{path}::{node.name}.{member.name}")
    return found


def list_tree(root: str, workers: int = 4) -> Dict[str, List[str]]:
    """The identifiers each suite of a tree holds, by suite folder, sorted. Nothing is run, only loaded."""
    jobs: List[Tuple[str, str, bool]] = [(folder, module, False) for folder in UNITTEST_SUITES
                                         for module in _modules(root, folder)]
    jobs += [(folder, module, True) for folder in PYTEST_SUITES for module in _modules(root, folder)]
    listing: Dict[str, List[str]] = {folder: [] for folder in UNITTEST_SUITES + PYTEST_SUITES}

    def one(job: Tuple[str, str, bool]) -> Tuple[str, List[str]]:
        folder, module, static = job
        return folder, (_static_pytest if static else _load_unittest)(root, folder, module)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for folder, found in pool.map(one, jobs):
            listing[folder].extend(found)
    return {folder: sorted(set(found)) for folder, found in listing.items()}


def read_moves(path: str) -> Dict[str, str]:
    """The moves a file names, old identifier to new. A line is `old -> new`; `#` starts a comment."""
    moves: Dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            old, arrow, new = (part.strip() for part in line.partition(MOVE_ARROW))
            if not arrow or not old or not new or "::" not in old or "::" not in new:
                raise Refused(f"{path}:{number}: a move reads `<module path>::<name> -> <module path>::<name>`")
            if old in moves:
                raise Refused(f"{path}:{number}: {old} is moved twice")
            moves[old] = new
    return moves


def _flat(listing: Dict[str, List[str]]) -> List[str]:
    return sorted({identifier for found in listing.values() for identifier in found})


def _module(identifier: str) -> str:
    return identifier.split("::", 1)[0]


def compare(before: Dict[str, List[str]], after: Dict[str, List[str]], moves: Dict[str, str]) -> dict:
    """Judge the difference between two listings against the moves. Every difference is a move or it fails."""
    base, head = set(_flat(before)), set(_flat(after))
    findings: List[dict] = []
    for side, identifiers in (("before", base), ("after", head)):
        for identifier in sorted(identifiers):
            if f"::{LOAD_ERROR}" in identifier:
                findings.append({"what": "module could not be loaded", "side": side, "identifier": identifier})
    base = {identifier for identifier in base if f"::{LOAD_ERROR}" not in identifier}
    head = {identifier for identifier in head if f"::{LOAD_ERROR}" not in identifier}
    moved: List[Tuple[str, str]] = []
    for old, new in sorted(moves.items()):
        if old not in base:
            findings.append({"what": "a move names an old identifier the base does not hold", "old": old, "new": new})
        elif old in head:
            findings.append({"what": "a move names an old identifier the branch still holds", "old": old, "new": new})
        elif new not in head:
            findings.append({"what": "a move names a new identifier the branch does not hold", "old": old, "new": new})
        else:
            moved.append((old, new))
    explained = {old for old, _ in moved}
    for identifier in sorted(base - head - explained):
        findings.append({"what": "an identifier is gone and no move names it", "identifier": identifier})
    targets = {new for _, new in moved}
    base_modules = {_module(identifier) for identifier in base}
    added: Dict[str, List[str]] = {}
    for identifier in sorted(head - base - targets):
        added.setdefault(_module(identifier), []).append(identifier)
    return {
        "before": len(base),
        "after": len(head),
        "unchanged": len(base & head),
        "moved": [{"old": old, "new": new} for old, new in moved],
        "added": [{"module": module, "new_module": module not in base_modules, "identifiers": found}
                  for module, found in sorted(added.items())],
        "findings": findings,
        "ok": not findings,
    }


def text(record: dict) -> str:
    lines = [f"test identifiers: {record['before']} before, {record['after']} after, "
             f"{record['unchanged']} unchanged, {len(record['moved'])} moved, "
             f"{sum(len(group['identifiers']) for group in record['added'])} added"]
    for move in record["moved"]:
        lines.append(f"MOVED | {move['old']} -> {move['new']}")
    for group in record["added"]:
        origin = "a new module" if group["new_module"] else "an existing module"
        lines.append(f"ADDED | {group['module']} ({origin}): {len(group['identifiers'])}")
    for finding in record["findings"]:
        detail = " -> ".join(finding[key] for key in ("old", "new", "identifier") if key in finding)
        lines.append(f"DIFFERENCE NOT A MOVE | {finding['what']} | {detail}")
    lines.append("TEST IDENTIFIERS PASSED: every difference is a move" if record["ok"]
                 else f"TEST IDENTIFIERS FAILED: {len(record['findings'])} difference(s) not accounted for")
    return "\n".join(lines)


def extract(root: str, reference: str, destination: str) -> None:
    """The tree a commit holds, into a folder, from git, so the working tree is never touched."""
    archive = subprocess.run(["git", "-C", root, "archive", "--format=tar", reference], capture_output=True, check=False)
    if archive.returncode != 0:
        raise Refused(f"git cannot archive {reference}: {archive.stderr.decode(errors='replace').strip()}")
    unpacked = subprocess.run(["tar", "-x", "-C", destination], input=archive.stdout, capture_output=True, check=False)
    if unpacked.returncode != 0:
        raise Refused(f"cannot unpack {reference}: {unpacked.stderr.decode(errors='replace').strip()}")


def _dump(record: dict, output_format: str) -> str:
    return json.dumps(record, indent=1, sort_keys=True) if output_format == "json" else text(record)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="print one tree's test identifiers as JSON")
    listing.add_argument("--tree", required=True)
    listing.add_argument("--workers", type=int, default=4)
    judging = commands.add_parser("compare", help="judge two saved listings against the moves")
    judging.add_argument("--before", required=True)
    judging.add_argument("--after", required=True)
    recording = commands.add_parser("record", help="list the trees of two commits and judge the difference")
    recording.add_argument("--base", required=True)
    recording.add_argument("--head", default="HEAD")
    recording.add_argument("--root", default=REPOSITORY)
    recording.add_argument("--workers", type=int, default=4)
    recording.add_argument("--output", default=None)
    for sub in (judging, recording):
        sub.add_argument("--moves", default=None)
        sub.add_argument("--format", choices=("text", "json"), default="text")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "list":
            print(json.dumps(list_tree(arguments.tree, arguments.workers), indent=1, sort_keys=True))
            return 0
        if arguments.command == "compare":
            with open(arguments.before, encoding="utf-8") as handle:
                before = json.load(handle)
            with open(arguments.after, encoding="utf-8") as handle:
                after = json.load(handle)
            moves = read_moves(arguments.moves or os.path.join(REPOSITORY, MOVES_FILE))
        else:
            with tempfile.TemporaryDirectory(prefix="test-identifiers-") as scratch:
                trees = []
                for name in ("base", "head"):
                    os.makedirs(os.path.join(scratch, name))
                    extract(arguments.root, getattr(arguments, name), os.path.join(scratch, name))
                    trees.append(os.path.join(scratch, name))
                before, after = (list_tree(tree, arguments.workers) for tree in trees)
                moves_path = arguments.moves or os.path.join(trees[1], MOVES_FILE)
                moves = read_moves(moves_path)
    except (Refused, OSError, json.JSONDecodeError) as error:
        print(f"REFUSED | {error}", file=sys.stderr)
        return 2
    record = compare(before, after, moves)
    rendered = _dump(record, arguments.format)
    print(rendered)
    if getattr(arguments, "output", None):
        with open(arguments.output, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
