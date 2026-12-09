"""What the board check's KiCad tests share: the tool check, the seeded-fault proof's pooled outcomes, a copy of the proof design and the exclusion of what needs the proof.

The check's KiCad tests are divided by topic into the files
test_board_check_kicad_*.py, each run in a process of its own, and every one of
them takes its setup from here, so the division changes where a test lives and
nothing about it.

Every seeded fault is proved once per file that asks for it and shared inside
that file, since each costs two KiCad runs; a test then asks of those outcomes
what each criterion needs.

What needs the proof is exactly what derives from Proved, and the one test that
runs the whole proof as the shipped command does. Run with the variable named
by WITHOUT_PROOF set, each file loads everything else and nothing of those:
that is the part a build round and the nightly run, the proof itself staying on
demand. A test that needs the pooled proof therefore derives from Proved, and a
test that does not must not, or it drops out of the round without anyone
choosing that.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_fixtures  # noqa: E402
import board_prove  # noqa: E402

KICAD_CLI = os.environ.get("KICAD_CLI") or "kicad-cli"


def _record_names():
    """The name of every record the check looks up by the nearest-folder rule, as the module's own constants name them."""
    names = [getattr(board_check, constant) for constant in dir(board_check)
             if constant.endswith("_NAME") and constant != "DEFAULT_SHEET_NAME"
             and isinstance(getattr(board_check, constant), str) and getattr(board_check, constant).endswith(".yaml")]
    return sorted(set(names) | {board_check.RECORD_NAME})


def place_records(seed, design):
    """Put every record the check finds at or above `design`'s folder into the seed's copy, each at the same place from the root.

    The copy holds the design's folder alone, so a record that sits above the folder is absent from it and the check
    would fail the copied design for lacking it. A record the copy already holds is left as it is.
    """
    for name in _record_names():
        found = board_check.find_record(board_prove.REPO, design, name=name)
        if found is None:
            continue
        target = os.path.join(seed.root, found)
        if os.path.isfile(target):
            continue
        held = board_prove.committed(found)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if held is not None:
            with open(target, "wb") as handle:
                handle.write(held[found])
        else:
            shutil.copyfile(os.path.join(board_prove.REPO, found), target)


def spacing_acceptances(lines):
    """The report's ACCEPTED lines of kind spacing_exception, the kind spacing and net-pair acceptances print under."""
    return [line for line in lines if line.startswith("ACCEPTED | ") and line.split(" | ")[2:3] == ["spacing_exception"]]


def basis_record(seed, design):
    """The separation basis record the check holds `design` to, as (path in the seed's copy, whether it is a proof design's own record, one in the design's own folder of a design
    outside every machine folder; a machine design's own record carries that design's signed entries).

    The record is found as the check finds it, the nearest at or above the design's folder. Every record the check finds
    above the folder is placed in the copy too, at the same place from the repository's root, where the check finds it.
    """
    found = board_check.find_record(board_prove.REPO, design)
    if found is None:
        raise AssertionError(f"no separation basis record at or above {design}")
    place_records(seed, design)
    place_siblings(seed, design)
    return os.path.join(seed.root, found), os.path.dirname(found) == design and board_check.machine_folder(design) is None


def place_siblings(seed, design):
    """Put every other tracked design of `design`'s machine folder into the seed's copy, with the records each finds.

    A design's far channels are judged against the pin allocation records of the other designs in its machine folder,
    which the check finds by discovering those designs, so a copy of one design alone fails a design that lists a far
    channel for lacking the design that lists the channel. A design outside a machine folder has no siblings.
    """
    folder = board_check.machine_folder(design)
    if folder is None:
        return
    tracked = subprocess.run(["git", "ls-files", "*.kicad_pro"], cwd=board_prove.REPO, capture_output=True,
                             text=True, check=True).stdout.split()
    for project in tracked:
        other = os.path.dirname(project)
        if other == design or not (other + "/").startswith(folder + "/"):
            continue
        held = board_prove.committed(other)
        if held is None:
            raise AssertionError(f"git holds no committed files for {other}")
        for path, content in held.items():
            target = os.path.join(seed.root, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(content)
        place_records(seed, other)

#: The environment variable that, set to anything, leaves out every test that needs the seeded-fault proof.
WITHOUT_PROOF = "BOARD_TESTS_WITHOUT_PROOF"

_OUTCOMES = {}


def setUpModule():
    board_fixtures.require_tools(KICAD_CLI)


class _Outcomes:
    """The seeded faults' outcomes by name -> (caught, evidence), each proved the first time it is asked for."""

    def __contains__(self, name):
        return any(fault[0] == name for fault in board_prove.FAULTS)

    def __getitem__(self, name):
        if name not in _OUTCOMES:
            fault = next((fault for fault in board_prove.FAULTS if fault[0] == name), None)
            if fault is None:
                raise KeyError(name)
            _OUTCOMES[name] = board_prove.prove(fault, KICAD_CLI)
        return _OUTCOMES[name]


def outcomes():
    """Every seeded fault's outcome, proved when asked for and then kept: name -> (caught, evidence)."""
    return _Outcomes()


class Proved(unittest.TestCase):
    """A test that needs the seeded-fault proof: it asks the pooled outcomes, or runs the proof itself."""

    def assertCaught(self, *names: str):
        found = outcomes()
        for name in names:
            with self.subTest(fault=name):
                self.assertIn(name, found, "no such seeded fault")
                caught, evidence = found[name]
                self.assertTrue(caught, evidence)


def tests_of(suite):
    """Every test case in a suite, however deeply the suites nest."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from tests_of(test)
        else:
            yield test


def load_tests(loader, tests, pattern):
    """Every test of the module, or all but those needing the proof when WITHOUT_PROOF is set."""
    if not os.environ.get(WITHOUT_PROOF):
        return tests
    return unittest.TestSuite(test for test in tests_of(tests) if not isinstance(test, Proved))


class Copy(unittest.TestCase):
    """A fresh copy of the proof design in its own git work tree."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="board-test-")
        self.addCleanup(self.scratch.cleanup)
        self.seed = board_prove.prepare(self.scratch.name)

    def check(self):
        status, lines, stderr = board_prove.check(self.seed, KICAD_CLI)
        self.assertNotEqual(status, 2, stderr)
        return status, lines

    def violations(self, lines):
        return [line.split(" | ") for line in lines if line.startswith("VIOLATION | ")]

    def drc(self, *flags):
        """KiCad's own DRC report on the copy as it stands, without the check in between."""
        out = os.path.join(self.scratch.name, "drc.json")
        subprocess.run([KICAD_CLI, "pcb", "drc", "--format", "json", "--severity-all", *flags, "-o", out,
                        board_prove.NAME + ".kicad_pcb"], cwd=self.seed.design, check=True, capture_output=True)
        with open(out, encoding="utf-8") as handle:
            return json.load(handle)


def tree_fingerprint(root: str) -> str:
    """A hash of the names and contents of every file under `root`, the git folder aside, whose own files git rewrites when it only reads."""
    digest = hashlib.sha256()
    for directory, folders, files in os.walk(root):
        folders[:] = sorted(folder for folder in folders if folder != ".git")
        for file in sorted(files):
            path = os.path.join(directory, file)
            digest.update(os.path.relpath(path, root).encode("utf-8") + b"\0")
            with open(path, "rb") as handle:
                digest.update(handle.read())
            digest.update(b"\0")
    return digest.hexdigest()


class SharedCopy(unittest.TestCase):
    """A copy of the proof design, and the result of checking it, made once for the class and shared by its tests.

    For a class whose tests only read the copy and that result. A test that
    changes its copy, seeding a fault or editing a file, derives from Copy
    instead and has a copy of its own. The copy is fingerprinted once the class
    has made it, and verified unchanged after each test, so a test that changed
    what the others share fails by name.
    """

    @classmethod
    def prepare_seed(cls, root: str):
        return board_prove.prepare(root)

    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="board-test-")
        cls.addClassCleanup(scratch.cleanup)
        cls.scratch = scratch
        cls.seed = cls.prepare_seed(scratch.name)
        cls.result = board_prove.check(cls.seed, KICAD_CLI)
        cls.fingerprint = tree_fingerprint(scratch.name)

    def tearDown(self):
        self.assertEqual(self.fingerprint, tree_fingerprint(self.scratch.name),
                         "this test changed the copy of the design its class shares")

    def check(self):
        status, lines, stderr = self.result
        self.assertNotEqual(status, 2, stderr)
        return status, lines

    def violations(self, lines):
        return [line.split(" | ") for line in lines if line.startswith("VIOLATION | ")]
