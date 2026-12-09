"""The record of the test identifiers each suite ran before and after a restructuring.

Synthetic trees and a synthetic repository stand in for the real ones: modules
written into the suite folders the tool lists, a base commit and a branch commit
that move a test, and the moves the tool is told about. Only the last class reads
the repository's own declarations, to hold the tool's suite folders to the ones
its tiers declare.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import suite_identifiers  # noqa: E402
import unit_reads  # noqa: E402

UNIT_READS = {
    "paths": [
        "**/verification-units.yaml",
        "Taskfile.yml",
        "firmware/emulation/tests/",
        "firmware/emulation/tools/",
        "firmware/test/",
        "firmware/tools/generate_component_docs.py",
        "firmware/tools/record_tests/",
        "firmware/tools/run_host_artefacts.py",
        "firmware/tools/run_host_tests.py",
        "firmware/tools/test-identifier-moves.txt",
        "firmware/tools/tests/",
        "hardware/sunbeam-em7000/heater-wall-board/case/tests/",
        "hardware/tools/board_check.py",
        "hardware/tools/board_history.py",
        "hardware/tools/tests/",
        "taskfiles/",
        "twin/bridge/",
        "twin/model/tests/",
        "twin/web/test/",
    ],
    "tools": [
        "python",
        "git",
    ],
}

SUITE = "firmware/tools/tests"
CASE = "hardware/sunbeam-em7000/heater-wall-board/case/tests"
GIT_ENVIRONMENT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Synthetic",
    "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
    "GIT_COMMITTER_NAME": "Synthetic",
    "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
}


def module(*classes: str) -> str:
    """A test module holding classes, each `Name: test_a test_b`."""
    out = ["import unittest\n"]
    for line in classes:
        name, _, tests = line.partition(":")
        out.append(f"class {name.strip()}(unittest.TestCase):")
        out.extend(f"    def {test}(self):\n        pass" for test in tests.split())
        out.append("")
    return "\n".join(out) + "\n"


def write(root: str, files: dict[str, str]) -> None:
    for path, content in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)


class Tree:
    def __init__(self, files: dict[str, str]):
        self.directory = tempfile.TemporaryDirectory()
        self.root = self.directory.name
        write(self.root, files)

    def git(self, *arguments: str) -> str:
        done = subprocess.run(["git", "-C", self.root, *arguments], capture_output=True, text=True, check=True,
                              env=GIT_ENVIRONMENT)
        return done.stdout.strip()

    def commit(self, message: str) -> str:
        if not os.path.isdir(os.path.join(self.root, ".git")):
            self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")


def listed(files: dict[str, str]) -> dict[str, list[str]]:
    tree = Tree(files)
    try:
        return suite_identifiers.list_tree(tree.root, workers=2)
    finally:
        tree.directory.cleanup()


class ATreeIsListedWithoutRunningItsTests(unittest.TestCase):
    def test_each_suites_unittest_identifiers_are_listed_by_module_class_and_test(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        found = listed({
            f"{SUITE}/test_alpha.py": module("Holds: test_one test_two", "Other: test_three"),
            f"{SUITE}/helper.py": module("NotATest: test_ignored"),
            "twin/bridge/test_bridge.py": module("Bridge: test_link"),
        })
        self.assertEqual([f"{SUITE}/test_alpha.py::Holds.test_one", f"{SUITE}/test_alpha.py::Holds.test_two",
                          f"{SUITE}/test_alpha.py::Other.test_three"], found[SUITE])
        self.assertEqual(["twin/bridge/test_bridge.py::Bridge.test_link"], found["twin/bridge"])
        self.assertEqual([], found["hardware/tools/tests"])

    def test_a_test_body_is_never_run_while_listing(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        tree = Tree({f"{SUITE}/test_alpha.py": textwrap.dedent("""\
            import unittest
            class Holds(unittest.TestCase):
                def test_one(self):
                    open("ran.txt", "w").close()
            """)})
        self.addCleanup(tree.directory.cleanup)
        suite_identifiers.list_tree(tree.root, workers=1)
        self.assertFalse(os.path.exists(os.path.join(tree.root, SUITE, "ran.txt")))

    def test_the_pytest_case_suite_is_read_from_its_source_without_importing_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        found = listed({f"{CASE}/test_case_fit.py": textwrap.dedent("""\
            import not_installed_anywhere

            def test_a_function():
                pass

            def helper():
                pass

            class TestGroup:
                def test_a_method(self):
                    pass

                def not_a_test(self):
                    pass
            """)})
        self.assertEqual([f"{CASE}/test_case_fit.py::TestGroup.test_a_method",
                          f"{CASE}/test_case_fit.py::test_a_function"], found[CASE])

    def test_a_module_that_cannot_be_loaded_is_listed_as_a_load_error_naming_why(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        found = listed({f"{SUITE}/test_broken.py": "import a_module_nobody_installed\n"})
        self.assertEqual(1, len(found[SUITE]))
        self.assertTrue(found[SUITE][0].startswith(f"{SUITE}/test_broken.py::{suite_identifiers.LOAD_ERROR} "))
        self.assertIn("a_module_nobody_installed", found[SUITE][0])


def identifiers(*names: str, folder: str = SUITE) -> dict[str, list[str]]:
    return {folder: sorted(f"{folder}/{name}" for name in names)}


class EveryDifferenceMustBeAMove(unittest.TestCase):
    def test_a_test_that_moved_and_is_named_by_a_move_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        record = suite_identifiers.compare(
            identifiers("test_a.py::K.test_x", "test_a.py::K.test_y"),
            identifiers("test_a.py::K.test_y", "test_b.py::K.test_x"),
            {f"{SUITE}/test_a.py::K.test_x": f"{SUITE}/test_b.py::K.test_x"})
        self.assertTrue(record["ok"], record["findings"])
        self.assertEqual([{"old": f"{SUITE}/test_a.py::K.test_x", "new": f"{SUITE}/test_b.py::K.test_x"}],
                         record["moved"])
        self.assertEqual((2, 2, 1), (record["before"], record["after"], record["unchanged"]))

    def test_a_test_that_is_gone_and_named_by_no_move_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        record = suite_identifiers.compare(identifiers("test_a.py::K.test_x", "test_a.py::K.test_y"),
                                           identifiers("test_a.py::K.test_y"), {})
        self.assertFalse(record["ok"])
        self.assertEqual([{"what": "an identifier is gone and no move names it",
                           "identifier": f"{SUITE}/test_a.py::K.test_x"}], record["findings"])

    def test_a_stale_move_is_refused_whichever_end_is_wrong(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        before = identifiers("test_a.py::K.test_x", "test_a.py::K.test_z")
        after = identifiers("test_b.py::K.test_x", "test_a.py::K.test_z")
        cases = {
            "a move names an old identifier the base does not hold":
                {f"{SUITE}/test_a.py::K.nope": f"{SUITE}/test_b.py::K.test_x"},
            "a move names a new identifier the branch does not hold":
                {f"{SUITE}/test_a.py::K.test_x": f"{SUITE}/test_b.py::K.nope"},
            "a move names an old identifier the branch still holds":
                {f"{SUITE}/test_a.py::K.test_z": f"{SUITE}/test_b.py::K.test_x"},
        }
        for reason, moves in cases.items():
            with self.subTest(reason):
                record = suite_identifiers.compare(before, after, moves)
                self.assertFalse(record["ok"])
                self.assertIn(reason, [finding["what"] for finding in record["findings"]])

    def test_a_module_that_could_not_be_loaded_on_either_side_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        broken = f"{SUITE}/test_a.py::{suite_identifiers.LOAD_ERROR} boom"
        for sides in (({SUITE: [broken]}, identifiers("test_a.py::K.t")), (identifiers("test_a.py::K.t"), {SUITE: [broken]})):
            record = suite_identifiers.compare(*sides, {})
            self.assertFalse(record["ok"])
            self.assertEqual("module could not be loaded", record["findings"][0]["what"])

    def test_added_tests_are_listed_by_module_and_say_whether_the_module_is_new(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        record = suite_identifiers.compare(
            identifiers("test_a.py::K.t"),
            identifiers("test_a.py::K.t", "test_a.py::K.u", "test_new.py::N.v"), {})
        self.assertTrue(record["ok"])
        self.assertEqual([
            {"module": f"{SUITE}/test_a.py", "new_module": False, "identifiers": [f"{SUITE}/test_a.py::K.u"]},
            {"module": f"{SUITE}/test_new.py", "new_module": True, "identifiers": [f"{SUITE}/test_new.py::N.v"]},
        ], record["added"])

    def test_the_text_names_each_move_each_addition_and_each_difference(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        record = suite_identifiers.compare(
            identifiers("test_a.py::K.x", "test_a.py::K.gone"), identifiers("test_b.py::K.x", "test_new.py::N.v"),
            {f"{SUITE}/test_a.py::K.x": f"{SUITE}/test_b.py::K.x"})
        shown = suite_identifiers.text(record)
        self.assertIn(f"MOVED | {SUITE}/test_a.py::K.x -> {SUITE}/test_b.py::K.x", shown)
        self.assertIn(f"ADDED | {SUITE}/test_new.py (a new module): 1", shown)
        self.assertIn(f"DIFFERENCE NOT A MOVE | an identifier is gone and no move names it | {SUITE}/test_a.py::K.gone",
                      shown)
        self.assertIn("TEST IDENTIFIERS FAILED: 1 difference(s) not accounted for", shown)


class TheMovesFileIsRead(unittest.TestCase):
    def moves(self, content: str):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = os.path.join(directory.name, "moves.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return suite_identifiers.read_moves(path)

    def test_lines_are_old_arrow_new_and_comments_and_blank_lines_are_skipped(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        self.assertEqual({"a.py::K.x": "b.py::K.x", "a.py::K.y": "b.py::K.y"}, self.moves(
            "# a comment\n\na.py::K.x -> b.py::K.x\na.py::K.y -> b.py::K.y  # moved with it\n"))

    def test_a_line_that_is_not_a_move_or_moves_one_identifier_twice_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        for content in ("a.py::K.x b.py::K.x\n", "a.py::K.x ->\n", "K.x -> K.y\n",
                        "a.py::K.x -> b.py::K.x\na.py::K.x -> c.py::K.x\n"):
            with self.subTest(content), self.assertRaises(suite_identifiers.Refused):
                self.moves(content)


class TheRecordIsTakenFromTwoCommits(unittest.TestCase):
    def repository(self, moves: str):
        tree = Tree({f"{SUITE}/test_a.py": module("K: test_x test_y")})
        self.addCleanup(tree.directory.cleanup)
        base = tree.commit("base")
        write(tree.root, {f"{SUITE}/test_a.py": module("K: test_y"), f"{SUITE}/test_b.py": module("K: test_x"),
                          suite_identifiers.MOVES_FILE: moves})
        tree.commit("branch")
        return tree, base

    def record(self, tree: Tree, base: str, *extra: str):
        return subprocess.run([sys.executable, os.path.join(TOOLS, "suite_identifiers.py"), "record", "--base", base,
                               "--root", tree.root, "--workers", "2", *extra],
                              capture_output=True, text=True, check=False, env=GIT_ENVIRONMENT)

    def test_a_moved_test_named_in_the_branchs_moves_file_passes_in_text_and_json(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        tree, base = self.repository(f"{SUITE}/test_a.py::K.test_x -> {SUITE}/test_b.py::K.test_x\n")
        as_text = self.record(tree, base)
        self.assertEqual(0, as_text.returncode, as_text.stdout + as_text.stderr)
        self.assertIn("2 before, 2 after, 1 unchanged, 1 moved, 0 added", as_text.stdout)
        self.assertIn("TEST IDENTIFIERS PASSED", as_text.stdout)
        as_json = self.record(tree, base, "--format", "json")
        self.assertEqual(0, as_json.returncode)
        parsed = json.loads(as_json.stdout)
        self.assertTrue(parsed["ok"])
        self.assertEqual([{"old": f"{SUITE}/test_a.py::K.test_x", "new": f"{SUITE}/test_b.py::K.test_x"}],
                         parsed["moved"])

    def test_the_same_move_left_out_of_the_moves_file_fails_naming_the_lost_test(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        tree, base = self.repository("# nothing is named\n")
        done = self.record(tree, base)
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn(f"DIFFERENCE NOT A MOVE | an identifier is gone and no move names it | {SUITE}/test_a.py::K.test_x",
                      done.stdout)

    def test_the_record_is_written_to_the_file_named(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        tree, base = self.repository(f"{SUITE}/test_a.py::K.test_x -> {SUITE}/test_b.py::K.test_x\n")
        destination = os.path.join(tree.root, "record.json")
        self.assertEqual(0, self.record(tree, base, "--output", destination).returncode)
        with open(destination, encoding="utf-8") as handle:
            self.assertTrue(json.load(handle)["ok"])

    def test_a_commit_git_does_not_know_is_refused_and_the_working_tree_is_left_alone(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        tree, _ = self.repository("")
        before = tree.git("status", "--porcelain")
        done = self.record(tree, "0" * 40)
        self.assertEqual(2, done.returncode)
        self.assertIn("REFUSED", done.stderr)
        self.assertEqual(before, tree.git("status", "--porcelain"))


class TheRepositorysOwnSuitesAndMovesAreHeld(unittest.TestCase):
    def test_every_test_module_the_tiers_declare_lies_in_a_suite_the_record_lists(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        catalogue = unit_reads.discover(REPOSITORY)
        folders = {os.path.dirname(unit.id) for unit in catalogue.units if unit.kind == "test-module"}
        self.assertTrue(folders)
        listed_folders = set(suite_identifiers.UNITTEST_SUITES) | set(suite_identifiers.PYTEST_SUITES)
        self.assertEqual(set(), folders - listed_folders)

    def test_the_moves_file_reads_and_names_tests_in_listed_suites_only(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        moves = suite_identifiers.read_moves(os.path.join(REPOSITORY, suite_identifiers.MOVES_FILE))
        self.assertTrue(moves)
        folders = set(suite_identifiers.UNITTEST_SUITES) | set(suite_identifiers.PYTEST_SUITES)
        for old, new in moves.items():
            for identifier in (old, new):
                self.assertIn(os.path.dirname(identifier.split("::", 1)[0]), folders, identifier)


if __name__ == "__main__":
    unittest.main()
