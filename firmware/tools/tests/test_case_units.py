#!/usr/bin/env python3
"""The printed case's test files are verification units the round selects by what they read and the nightly runs.

Two kinds of case. The first drives the build round's gate against a synthetic
repository that holds the case's units as the project declares them (a suite
folder, a task that starts the real case runner, a runner entry with its note, a
pin file) and a stand-in for the CAD environment's interpreter that logs what it
was asked to run. The second reads the project's own task files, declaration and
nightly workflow, as the other tests of the gates do.
"""

from __future__ import annotations

import ast
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import run_case_tests  # noqa: E402
import unit_reads  # noqa: E402
import workflow_declarations  # noqa: E402
from round_gate_fixtures import (  # noqa: E402
    BOARD_TASKS, DECLARATIONS, GIT_ENVIRONMENT, TASKFILE, UnitRepository, declared_gates, round_tiers, task_commands)

UNIT_READS = {
    "paths": [
        "**/verification-units.yaml",
        ".github/workflows/nightly-verify.yml",
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/emulation/tests/",
        "firmware/emulation/tools/",
        "firmware/test/",
        "firmware/tools/generate_component_docs.py",
        "firmware/tools/record_tests/",
        "firmware/tools/run_host_artefacts.py",
        "firmware/tools/run_host_tests.py",
        "firmware/tools/tests/",
        "hardware/README.md",
        "hardware/cad-environment.txt",
        "hardware/sunbeam-em7000/heater-wall-board/case/params.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/case/tests/",
        "hardware/tools/board_check.py",
        "hardware/tools/board_history.py",
        "hardware/tools/tests/",
        "taskfiles/",
        "twin/bridge/",
        "twin/model/tests/",
        "twin/web/test/",
        "firmware/tools/round_gate.py",
    ],
    "tools": [
        "python",
        "git",
    ],
}

CASE_DIR = "hardware/sunbeam-em7000/heater-wall-board/case"
CASE_TESTS = f"{CASE_DIR}/tests"

PINS = "python==3.13\nbuild123d==0.13.0\ntrimesh==5.2.2\n"
RIGHT = '{"python": "3.13", "packages": {"build123d": "0.13.0", "trimesh": "5.2.2"}}'
OLD_PACKAGE = '{"python": "3.13", "packages": {"build123d": "0.12.0", "trimesh": "5.2.2"}}'
OLD_PYTHON = '{"python": "3.12", "packages": {"build123d": "0.13.0", "trimesh": "5.2.2"}}'

#: The stand-in for the CAD environment's interpreter: asked its versions it answers from FAKE_VERSIONS, asked to run a
#: test file it logs the arguments and passes, or fails a file named in CASE_FAIL, or runs no test when CASE_EMPTY is set.
FAKE_INTERPRETER = """#!/bin/sh
if [ "$1" = "-c" ]; then printf '%s\\n' "$FAKE_VERSIONS"; exit 0; fi
printf '%s\\n' "$*" >> "$CASE_LOG"
env | grep -E '^(PYTEST_|CASE_HEAVY|CASE_ONLY)' >> "$CASE_LOG.env"
case "$*" in
  *"$CASE_FAIL"*) [ -n "$CASE_FAIL" ] && { echo "1 failed in 0.1s"; exit 1; } ;;
esac
if [ -n "$CASE_NOISE" ]; then echo "3 skipped"; echo "9 failed in 9.9s"; fi
if [ -n "$CASE_DESELECT" ]; then echo "3 passed, 2 deselected in 0.1s"; exit 0; fi
if [ -n "$CASE_SKIP" ]; then echo "2 passed, 1 skipped in 0.1s"; exit 0; fi
if [ -n "$CASE_EMPTY" ]; then echo "no tests ran in 0.1s"; exit 5; fi
echo "3 passed in 0.1s"
"""

CASE_TASK = """  t:case:
    cmds:
      - python3 casetools/run_case_tests.py --python "$CAD_PYTHON" --root . --tests casetests {{if eq .CASE_HEAVY "1"}}--heavy {{end}}{{if .CASE_ONLY}}--only {{.CASE_ONLY | replace " " " --only "}} {{end}}{{.CLI_ARGS}}
"""

NOTE = "its tests marked heavy were left out, because the build round never runs them"


def case_files() -> dict:
    """What a synthetic repository holds besides the project's own units: the case's suite, task, runner and pins."""
    taskfile = TASKFILE.replace("vars:\n  OUT: out\n", "vars:\n  OUT: out\n  CASE_HEAVY: '{{.CASE_HEAVY | default \"\"}}'\n"
                                                   "  CASE_ONLY: '{{.CASE_ONLY | default \"\"}}'\n", 1)
    declarations = DECLARATIONS.replace(
        "suites:\n", "suites:\n  - tests: casetests\n    task: t:case\n    modules: \"test_case*.py\"\n", 1)
    declarations += ("  - {kind: test-module, task: t:case, run: task, select: [\"--only\", \"{module}\"], "
                     f"note: \"{NOTE}\"}}\n")
    files = {
        "Taskfile.yml": taskfile,
        "taskfiles/board.yml": BOARD_TASKS + CASE_TASK,
        "verification-units.yaml": declarations,
        unit_reads.CAD_PINS: PINS,
        "casedata/params.yaml": "gap: 0.2\n",
        "casedata/shared.txt": "shared\n",
        "casetests/test_case_a.py": "UNIT_READS = {'paths': ['casedata/params.yaml', 'casedata/shared.txt'], "
                                    "'tools': ['python', 'cad-python']}\n",
        "casetests/test_case_b.py": "UNIT_READS = {'paths': ['casedata/shared.txt'], "
                                    "'tools': ['python', 'cad-python']}\n",
    }
    for name in ("run_case_tests.py", "unit_observe.py", "unit_reads.py"):
        with open(os.path.join(TOOLS, name), encoding="utf-8") as handle:
            files[f"casetools/{name}"] = handle.read()
    return files


CASE_A = "casetests/test_case_a.py"
CASE_B = "casetests/test_case_b.py"
BOARD_TEST = "boardtests/test_tasks.py"


class CaseRounds(unittest.TestCase):
    """A synthetic repository holding the case's two test files beside the project's other units."""

    def setUp(self):
        if shutil.which("task") is None:
            self.fail("the task runner is not installed; the gate starts every unit through it")
        self.repository = UnitRepository(case_files())
        self.addCleanup(self.repository.cleanup)
        self.interpreter = self.repository.executable("cad-python", FAKE_INTERPRETER)
        self.case_log = os.path.join(self.repository.side.name, "case.log")
        result = self.round()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({CASE_A, CASE_B}, set(self.ran_case(result)), result.stdout)

    def round(self, *extra, **environment):
        """One round, the case's interpreter standing for the CAD environment unless told otherwise."""
        if os.path.exists(self.case_log):
            os.remove(self.case_log)
        settings = {"CAD_PYTHON": self.interpreter, "FAKE_VERSIONS": RIGHT, "CASE_LOG": self.case_log}
        settings.update(environment)
        result, _ = self.repository.round("--board", "t:case", *extra, **settings)
        return result

    def case_runs(self) -> list[str]:
        """The lines the interpreter logged: one for each test file it was asked to run."""
        if not os.path.exists(self.case_log):
            return []
        with open(self.case_log, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]

    def ran_case(self, result) -> list[str]:
        """The case units the round says it ran, as the interpreter was asked for them."""
        return [unit for unit in (CASE_A, CASE_B) if any(unit in line for line in self.case_runs())]

    def passes(self, unit: str) -> int:
        return len(self.repository.records().get(unit, set()))

    def test_a_case_unit_runs_when_what_it_reads_changed_and_is_skipped_when_nothing_it_reads_did(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        # A read only the first file declares selects the first file alone.
        self.repository.write("casedata/params.yaml", "gap: 0.3\n")
        result = self.round()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual([CASE_A], self.ran_case(result))
        self.assertIn(f"{CASE_B} (in the board tier) was SKIPPED", result.stdout)
        # A read both declare selects both.
        self.repository.write("casedata/shared.txt", "shared, edited\n")
        result = self.round()
        self.assertEqual({CASE_A, CASE_B}, set(self.ran_case(result)))
        # Nothing a case unit reads changed: no case unit runs, and no CAD environment is needed, so a machine without
        # one passes the round. A path changed from the merge-base that no case unit reads selects nothing either.
        self.repository.write("docs/unread.md", "# read by nothing, edited\n")
        result = self.round(CAD_PYTHON=os.path.join(self.repository.side.name, "no-such-python"))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual([], self.case_runs())
        self.assertIn(f"{CASE_A} (in the board tier) was SKIPPED", result.stdout)
        self.assertIn(f"{CASE_B} (in the board tier) was SKIPPED", result.stdout)

    def test_a_branch_changing_a_case_read_in_a_commit_does_not_select_by_the_changed_path(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        # The branch has committed a change to a read, yet the content is back to the one that passed: the unit is
        # skipped, because the selection is by content and a pass is recorded for it, whatever the branch changed.
        self.repository.write("casedata/params.yaml", "gap: 0.3\n")
        self.repository.commit("change a read")
        self.repository.write("casedata/params.yaml", "gap: 0.2\n")
        self.repository.commit("change it back")
        result = self.round(CAD_PYTHON=os.path.join(self.repository.side.name, "no-such-python"))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual([], self.case_runs())

    def test_a_missing_cad_environment_stops_the_round_naming_it_and_records_no_pass(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        before = self.passes(CASE_A)
        self.repository.write("casedata/params.yaml", "gap: 0.3\n")
        result = self.round(CAD_PYTHON=os.path.join(self.repository.side.name, "no-such-python"))
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn("ROUND GATE FAILED", result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) COULD NOT RUN", result.stdout)
        self.assertIn("cad-python", result.stdout)
        self.assertIn("task hw:cad", result.stdout)
        self.assertEqual([], self.case_runs())
        self.assertEqual(before, self.passes(CASE_A))
        # The unit was not skipped for the missing tool, and the round says what to do.
        self.assertNotIn(f"{CASE_A} (in the board tier) was SKIPPED", result.stdout)
        self.assertIn("The round does not skip it for that", result.stdout)

    def test_a_cad_environment_at_another_version_than_its_pin_stops_the_round_naming_what_differs(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        for versions, said in ((OLD_PACKAGE, "build123d is 0.12.0 in the CAD environment, not the pinned 0.13.0"),
                               (OLD_PYTHON, "the CAD environment's Python is 3.12, not the pinned 3.13")):
            with self.subTest(said=said):
                self.repository.write("casedata/params.yaml", f"gap: {len(said)}\n")
                result = self.round(FAKE_VERSIONS=versions)
                self.assertNotEqual(0, result.returncode, result.stdout)
                self.assertIn(said, result.stdout + result.stderr)
                self.assertIn(f"{CASE_A} (in the board tier) COULD NOT RUN", result.stdout)
                self.assertEqual([], self.case_runs())
        # A change of the pin file, the one place the pins live, changes what the runner holds the environment to.
        self.repository.write(unit_reads.CAD_PINS, "python==3.13\nbuild123d==0.14.0\ntrimesh==5.2.2\n")
        result = self.round()
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn("build123d is 0.13.0 in the CAD environment, not the pinned 0.14.0", result.stdout + result.stderr)

    def test_the_case_units_report_under_the_board_tier_after_the_board_tooling_and_one_at_a_time(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        self.repository.write("casedata/shared.txt", "shared, edited\n")
        self.repository.write("taskfiles/board.yml", self.repository.git("show", "HEAD:taskfiles/board.yml") + "\n# edited\n")
        result = self.round()
        self.assertEqual(0, result.returncode, result.stdout)
        started = [line for line in result.stdout.splitlines() if line.startswith("round gate: running ")]
        board_tests = next(index for index, line in enumerate(started) if BOARD_TEST in line)
        case = next(index for index, line in enumerate(started) if CASE_A in line)
        self.assertLess(board_tests, case, started)
        # One run of the case task holds both files, which its runner runs one after the other.
        self.assertIn(f"round gate: running {CASE_A}, {CASE_B}", result.stdout)
        runs = self.case_runs()
        self.assertEqual([CASE_A, CASE_B], [next(unit for unit in (CASE_A, CASE_B) if unit in line) for line in runs])
        self.assertIn("one file at a time", result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) RAN and PASSED", result.stdout)
        self.assertIn(f"{CASE_B} (in the board tier) RAN and PASSED", result.stdout)

    def test_the_closing_lines_say_the_heavy_tests_were_left_out_of_a_case_unit_that_ran(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/params.yaml", "gap: 0.4\n")
        result = self.round()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual([CASE_A], self.ran_case(result))
        self.assertFalse(any("--heavy" in line for line in self.case_runs()), self.case_runs())
        self.assertIn(f"{CASE_A} ran, but {NOTE}", result.stdout)
        # A unit that was skipped ran nothing, so the line is not said of it.
        self.assertNotIn(f"{CASE_B} ran, but", result.stdout)
        # A round that selects no case unit says nothing of heavy tests.
        result = self.round()
        self.assertNotIn("ran, but", result.stdout)

    def test_a_failing_case_file_fails_the_round_naming_it_and_the_later_tier_is_not_reached(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        before = self.passes(CASE_B)
        self.repository.write("casedata/shared.txt", "shared, edited again\n")
        self.repository.write("src/beta/beta.c", "int beta2;\n")
        result = self.round(CASE_FAIL="test_case_b")
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn(f"{CASE_B} (in the board tier) RAN and FAILED", result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) RAN and PASSED", result.stdout)
        self.assertIn("twin/test_twin.py (in the twin tier) was NOT REACHED", result.stdout)
        self.assertEqual(before, self.passes(CASE_B))

    def test_a_heavy_run_with_a_deselected_test_fails_naming_the_file(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        heavy = self.run_task(CASE_HEAVY="1", CASE_DESELECT="1")
        self.assertNotEqual(0, heavy.returncode, heavy.stdout)
        self.assertIn("FAILED test_case_a", heavy.stdout)
        self.assertIn("deselected 2 test(s) though the heavy tests were asked for", heavy.stdout)
        # Without the heavy tests asked for, deselecting them is how they are left out.
        plain = self.run_task(CASE_DESELECT="1")
        self.assertEqual(0, plain.returncode, plain.stdout + plain.stderr)

    def test_a_skipped_case_unit_says_why_no_time_saved_is_given(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        self.repository.durations(7, {"build:alpha": 4.0})
        result = self.round()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        (line,) = [line for line in result.stdout.splitlines() if line.startswith(f"{CASE_A} (in the board tier)")]
        self.assertIn("the nightly's unit-durations hold no entry for the printed case's tests", line)
        self.assertIn("case-unit-durations-<group>", line)
        self.assertIn("heavy tests included, which do not measure what the round saves", line)
        self.assertNotIn("the nightly's durations for the printed case's tests include", line)
        self.assertNotIn("recorded no duration", line)

    def test_a_case_file_that_runs_no_test_fails_instead_of_passing(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/params.yaml", "gap: 0.5\n")
        result = self.round(CASE_EMPTY="1")
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) RAN and FAILED", result.stdout)
        self.assertIn("the file ran no test", result.stdout)

    def run_task(self, **environment) -> subprocess.CompletedProcess:
        """The case's task run alone in the synthetic repository, as a person or the nightly runs it."""
        if os.path.exists(self.case_log):
            os.remove(self.case_log)
        settings = {"CAD_PYTHON": self.interpreter, "FAKE_VERSIONS": RIGHT, "CASE_LOG": self.case_log}
        settings.update(environment)
        return subprocess.run([shutil.which("task"), "t:case"], cwd=self.repository.root, capture_output=True, text=True,
                              check=False, env={**GIT_ENVIRONMENT, **settings})

    def test_the_nightly_setting_and_the_heavy_option_add_the_heavy_tests_to_every_file(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        plain = self.run_task()
        self.assertEqual(0, plain.returncode, plain.stdout + plain.stderr)
        self.assertEqual(2, len(self.case_runs()))
        self.assertFalse(any("--heavy" in line for line in self.case_runs()))
        self.assertIn("heavy tests left out", plain.stdout)
        nightly = self.run_task(CASE_HEAVY="1")
        self.assertEqual(0, nightly.returncode, nightly.stdout + nightly.stderr)
        self.assertEqual(2, len(self.case_runs()))
        self.assertTrue(all(line.endswith("--heavy") for line in self.case_runs()), self.case_runs())
        self.assertIn("heavy tests included", nightly.stdout)
        # On demand, through the task's own arguments, one file.
        demand = subprocess.run([shutil.which("task"), "t:case", "--", "--heavy", "--only", "test_case_a"],
                                cwd=self.repository.root, capture_output=True, text=True, check=False,
                                env={**GIT_ENVIRONMENT, "CAD_PYTHON": self.interpreter, "FAKE_VERSIONS": RIGHT,
                                     "CASE_LOG": self.case_log})
        self.assertEqual(0, demand.returncode, demand.stdout + demand.stderr)
        self.assertEqual(1, len(self.case_runs()[-1:]))
        self.assertTrue(self.case_runs()[-1].endswith("--heavy") and "test_case_a" in self.case_runs()[-1])

    def test_the_round_never_runs_the_heavy_tests_whatever_the_callers_environment_holds(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/params.yaml", "gap: 0.6\n")
        result = self.round(CASE_HEAVY="1")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual([CASE_A], self.ran_case(result))
        self.assertFalse(any("--heavy" in line for line in self.case_runs()), self.case_runs())
        self.assertIn(f"{CASE_A} ran, but {NOTE}", result.stdout)
        self.assertIn("heavy tests left out", result.stdout)

    def test_the_round_takes_no_selection_of_case_files_from_the_callers_environment(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/shared.txt", "changed\n")
        result = self.round(CASE_ONLY="test_case_b")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({CASE_A, CASE_B}, set(self.ran_case(result)), result.stdout)
        self.assertEqual(2, len(self.case_runs()), self.case_runs())

    def test_a_selection_of_files_runs_only_those_and_records_the_others_as_left_out(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C2: The complete verification's single declaration lists the printed case's test units and the nightly run of main runs them on every night that is not carried, each to completion even after another gate fails, in a job of their own on a hosted runner that provisions the CAD environment through the hardware task group's CAD setup, whose read-back fails on a version other than the pin. The case job is gated on the nightly's carry decision like the other heavy jobs: it needs the decision job, is skipped on a carried night and still runs when the decision job fails, and the test that holds the nightly's job list and skip condition covers it. The carry behaviour is SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS's, and this criterion adds its job under it. The gates job leaves the case units out with its leave-out option while the declaration still lists them, and the case job's timeout follows the gates job's measured-budget rule, which a test holds. Out of scope: the build round's selection of the units, and the physical demonstrations on the delivered board.
        with tempfile.TemporaryDirectory() as observations:
            done = self.run_task(CASE_ONLY="test_case_b", UNIT_OBSERVE_DIR=observations)
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            self.assertEqual(1, len(self.case_runs()), self.case_runs())
            self.assertIn("test_case_b", self.case_runs()[0])
            with open(os.path.join(observations, run_case_tests.unit_observe.LEFT_OUT_FILE), encoding="utf-8") as handle:
                left_out = [json.loads(line)["unit"] for line in handle]
        self.assertEqual(["test_case_a.py"], [os.path.basename(path) for path in left_out])

    def test_a_case_file_with_a_skipped_test_fails_instead_of_passing(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/params.yaml", "gap: 0.7\n")
        result = self.round(CASE_SKIP="1")
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) RAN and FAILED", result.stdout)
        self.assertIn("a skipped test is a failure here", result.stdout)

    def test_the_runner_takes_no_pytest_option_from_the_callers_environment(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.repository.write("casedata/params.yaml", "gap: 0.8\n")
        env_log = self.case_log + ".env"
        if os.path.exists(env_log):
            os.remove(env_log)
        result = self.round(PYTEST_ADDOPTS="--heavy -k x", PYTEST_PLUGINS="nothing", CASE_HEAVY="1")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual([CASE_A], self.ran_case(result))
        (line,) = self.case_runs()
        self.assertNotIn("--heavy", line)
        self.assertNotIn("-k", line.split())
        held = ""
        if os.path.exists(env_log):
            with open(env_log, encoding="utf-8") as handle:
                held = handle.read().strip()
        self.assertEqual("PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", held,
                         "the child pytest was started with a PYTEST_ or CASE_HEAVY variable of the caller's")
        self.assertIn("3 tests", result.stdout)

    def test_a_summary_line_on_the_error_stream_is_not_read(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        done = subprocess.CompletedProcess([], 0, stdout="3 passed in 0.1s\n", stderr="9 passed, 4 skipped in 9.9s\n")
        with mock.patch.object(run_case_tests.subprocess, "run", return_value=done), \
                mock.patch.object(run_case_tests.unit_observe, "record_duration"):
            result = run_case_tests.run_module("test_case_a", self.repository.root, "python", False)
        self.assertEqual((3, 0), (result["tests"], result["skipped"]))
        self.assertIn("9 passed, 4 skipped", result["output"])

    def test_the_cleaned_environment_loads_no_plugin_for_being_installed(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        cleaned = run_case_tests.clean_environment({"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "", "PATH": "p"})
        self.assertEqual({"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PATH": "p"}, cleaned)

    def test_the_counts_are_read_only_from_pytests_final_summary_line(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        self.assertEqual(({"passed": 3}, 0.1), run_case_tests.summary_counts("3 passed in 0.1s\n"))
        self.assertEqual(({"passed": 2, "skipped": 1}, 1.5),
                         run_case_tests.summary_counts("====== 2 passed, 1 skipped in 1.5s ======\n"))
        self.assertEqual(({}, None), run_case_tests.summary_counts("3 skipped\nno summary here\n"))
        self.assertEqual(({"passed": 3}, 0.1),
                         run_case_tests.summary_counts("9 skipped in 9.9s is printed by a test\n3 passed in 0.1s\n"))
        self.repository.write("casedata/params.yaml", "gap: 0.9\n")
        result = self.round(CASE_NOISE="1")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn("a skipped test is a failure here", result.stdout)
        self.assertIn(f"{CASE_A} (in the board tier) RAN and PASSED", result.stdout)

    def test_only_a_setting_of_exactly_one_adds_the_heavy_tests_to_the_task(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        for value in ("0", "true", ""):
            with self.subTest(value=value):
                done = self.run_task(CASE_HEAVY=value)
                self.assertEqual(0, done.returncode, done.stdout + done.stderr)
                self.assertFalse(any("--heavy" in line for line in self.case_runs()), self.case_runs())
                self.assertIn("heavy tests left out", done.stdout)

    def test_a_case_file_the_folder_does_not_hold_fails_before_any_file_runs(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        result = subprocess.run([shutil.which("task"), "t:case", "--", "--only", "test_case_gone"], cwd=self.repository.root,
                                capture_output=True, text=True, check=False,
                                env={**GIT_ENVIRONMENT, "CAD_PYTHON": self.interpreter, "FAKE_VERSIONS": RIGHT,
                                     "CASE_LOG": self.case_log})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("no case test file test_case_gone", result.stdout + result.stderr)


class TheCaseRunnerReadsTheEnvironmentBack(unittest.TestCase):
    """The runner's own reading of the CAD environment, against the pins, without a round."""

    def interpreter(self, folder: str, answer: str) -> str:
        path = os.path.join(folder, "python")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(f"#!/bin/sh\nprintf '%s\\n' '{answer}'\n")
        os.chmod(path, 0o755)
        return path

    def test_an_environment_is_held_to_every_pin_and_each_difference_is_named(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        import tempfile  # noqa: PLC0415

        pins = [("python", "3.13"), ("build123d", "0.13.0"), ("trimesh", "5.2.2")]
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual([], run_case_tests.environment_problems(self.interpreter(folder, RIGHT), pins))
            self.assertEqual(
                ["build123d is 0.12.0 in the CAD environment, not the pinned 0.13.0"],
                run_case_tests.environment_problems(self.interpreter(folder, OLD_PACKAGE), pins))
            missing = '{"python": "3.13", "packages": {"build123d": "0.13.0", "trimesh": null}}'
            self.assertEqual(
                ["trimesh is not installed in the CAD environment, not the pinned 5.2.2"],
                run_case_tests.environment_problems(self.interpreter(folder, missing), pins))
            both = '{"python": "3.11", "packages": {"build123d": "0.1", "trimesh": "5.2.2"}}'
            self.assertEqual(2, len(run_case_tests.environment_problems(self.interpreter(folder, both), pins)))
            # An interpreter that answers nothing readable is a problem, never a pass.
            self.assertEqual(1, len(run_case_tests.environment_problems(self.interpreter(folder, "not json"), pins)))
            self.assertEqual(
                [f"no CAD environment at {os.path.join(folder, 'absent')} (task hw:cad creates it)"],
                run_case_tests.environment_problems(os.path.join(folder, "absent"), pins))


class TheProjectsOwnCaseUnitsAndNightlyJob(unittest.TestCase):
    def setUp(self):
        def read(path: str) -> str:
            with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
                return handle.read()

        self.read = read
        self.taskfile = read("Taskfile.yml")
        self.hardware = read("taskfiles/hardware.yml")
        self.nightly = read(".github/workflows/nightly-verify.yml")

    def job(self, name: str) -> str:
        match = re.search(rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", self.nightly)
        self.assertIsNotNone(match, f"the nightly declares no job {name}")
        return match.group(1)

    def test_every_case_test_file_is_a_unit_of_the_case_task_with_the_declared_environment_and_a_runner(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C1: The printed case's test files are verification units. Each carries the declaration of its reads that SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN writes, and this solution writes no second set. The build round's gate runs a case unit when no pass is recorded for the content it reads, and does not select it by the paths a branch changes from the merge-base with main. A branch changing nothing a case unit reads runs no case unit and needs no CAD environment. A selected case unit on a machine that lacks the CAD environment, or has it at a version other than the pin, stops the round naming it. The case units report under the board tier and run one at a time, after the board tooling stage, with the pins taken from the single pin file, and the closing lines say which ran and which were skipped. Tests over a synthetic repository show a case unit selected when one of its reads changes, not selected when none does, stopping the round when the CAD environment is missing or at another version, and reported under the board tier. Out of scope: the content of the case tests, the board check's units, and the nightly workflow (the next criterion).
        catalogue = unit_reads.discover(REPOSITORY)
        # The case's own refusals: another unit's is that unit's to answer, and a tree holding only some of the
        # repository's files refuses the units whose files it lacks.
        self.assertEqual([], [refusal.reason for refusal in catalogue.refusals if CASE_TESTS in refusal.unit])
        files = sorted(name for name in os.listdir(os.path.join(REPOSITORY, CASE_TESTS))
                       if name.startswith("test_case") and name.endswith(".py"))
        self.assertTrue(files)
        units = [unit for unit in catalogue.units if unit.task == "hw:case:test"]
        self.assertEqual([f"{CASE_TESTS}/{name}" for name in files], sorted(unit.id for unit in units))
        runner = catalogue.runner(units[0])
        self.assertIsNotNone(runner)
        self.assertEqual("task", runner.run)
        self.assertEqual(["--only", "{module}"], runner.select)
        self.assertIn("heavy", runner.note)
        for unit in units:
            with self.subTest(unit=unit.id):
                self.assertIsNotNone(unit.declaration)
                self.assertIn("cad-python", [tool for tool in unit.declaration.tools])
        # The round hands the case task over in the board tier after the board tooling's, and the complete
        # verification declares it, so the declaration the nightly runs lists the units.
        board = round_tiers(self.taskfile)["--board"]
        self.assertEqual("hw:case:test", board[board.index("hw:test:round") + 1])
        self.assertIn("hw:case:test", declared_gates(self.taskfile))
        # One pin file serves the environment's setup and the reader.
        setup = self.hardware[self.hardware.index("  hw:cad:"):self.hardware.index("  hw:case:\n")]
        self.assertIn("hardware/cad-environment.txt", setup.replace("{{.HW_DIR}}", "hardware"))

    def test_the_nightly_runs_the_case_in_a_job_of_its_own_gated_like_the_other_heavy_jobs(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C2: The complete verification's single declaration lists the printed case's test units and the nightly run of main runs them on every night that is not carried, each to completion even after another gate fails, in a job of their own on a hosted runner that provisions the CAD environment through the hardware task group's CAD setup, whose read-back fails on a version other than the pin. The case job is gated on the nightly's carry decision like the other heavy jobs: it needs the decision job, is skipped on a carried night and still runs when the decision job fails, and the test that holds the nightly's job list and skip condition covers it. The carry behaviour is SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS's, and this criterion adds its job under it. The gates job leaves the case units out with its leave-out option while the declaration still lists them, and the case job's timeout follows the gates job's measured-budget rule, which a test holds. Out of scope: the build round's selection of the units, and the physical demonstrations on the delivered board.
        self.assertIn("case", workflow_declarations.keys(self.nightly, "jobs"))
        self.assertEqual("decide", workflow_declarations.find(self.nightly, "jobs", "case", "needs")[0])
        self.assertEqual("${{ !cancelled() && needs.decide.outputs.action != 'skip' }}",
                         workflow_declarations.find(self.nightly, "jobs", "case", "if")[0])
        self.assertEqual("ubuntu-24.04", workflow_declarations.find(self.nightly, "jobs", "case", "runs-on")[0])
        job = self.job("case")
        # The environment is provisioned through the hardware task group's setup, which reads each version back, before
        # the verification step runs.
        self.assertLess(job.index("run: task hw:cad"), job.index("task fw:verify"))
        # The one verification step runs the declaration with every gate but the case's and the judge of the declarations
        # left out, every one by name, and with the heavy tests asked for.
        (script,) = [[line for line in script if line.strip()] for script in workflow_declarations.scripts(job)
                     if any("fw:verify" in line for line in script)]
        left_out = re.findall(r"--leave-out (\S+)", script[-1])
        gates = declared_gates(self.taskfile)
        self.assertEqual([gate for gate in gates if gate not in ("hw:case:test", "fw:unit-reads")], left_out)
        self.assertRegex(script[-1], r"task fw:verify --( --leave-out [\w:.-]+)+$")
        self.assertRegex(job, r'(?m)^          CASE_HEAVY: "1"$')
        self.assertRegex(job, r"(?m)^          UNIT_OBSERVE_DIR: \$\{\{ runner\.temp \}\}/unit-observations$")
        # Its durations are published, the heavy tests' among them, under a name of their own.
        self.assertRegex(job, r"(?m)^          CASE_ONLY: \$\{\{ matrix\.files \}\}$")
        self.assertRegex(job, r"(?m)^          name: case-unit-durations-\$\{\{ matrix\.group \}\}$")
        # The gates job leaves the case's gate out and the declaration still lists it.
        gates_job = self.job("gates")
        self.assertIn("--leave-out hw:case:test", gates_job)
        self.assertIn("hw:case:test", gates)

    def instances(self) -> list[dict]:
        """The case job's matrix entries: each instance's group, its files and its budget in minutes."""
        found = re.findall(r"(?m)^          - group: (\S+)\n            files: (.+)\n            budget: (\d+)$",
                           self.job("case"))
        return [{"group": group, "files": files.split(), "budget": int(budget)} for group, files, budget in found]

    def test_the_case_job_is_one_instance_for_each_group_of_files_and_together_they_run_every_file_once(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C2: The complete verification's single declaration lists the printed case's test units and the nightly run of main runs them on every night that is not carried, each to completion even after another gate fails, in a job of their own on a hosted runner that provisions the CAD environment through the hardware task group's CAD setup, whose read-back fails on a version other than the pin. The case job is gated on the nightly's carry decision like the other heavy jobs: it needs the decision job, is skipped on a carried night and still runs when the decision job fails, and the test that holds the nightly's job list and skip condition covers it. The carry behaviour is SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS's, and this criterion adds its job under it. The gates job leaves the case units out with its leave-out option while the declaration still lists them, and the case job's timeout follows the gates job's measured-budget rule, which a test holds. Out of scope: the build round's selection of the units, and the physical demonstrations on the delivered board.
        instances = self.instances()
        self.assertEqual([["test_case"], ["test_case_plate"],
                          ["test_case_record", "test_case_tray_fixing", "test_case_cut_bound", "test_case_fit"]],
                         [instance["files"] for instance in instances])
        self.assertEqual(len(instances), len({instance["group"] for instance in instances}), "artifact names collide")
        self.assertEqual(run_case_tests.discover(os.path.join(REPOSITORY, CASE_TESTS)),
                         sorted(name for instance in instances for name in instance["files"]))
        job = self.job("case")
        # One instance failing cancels none of the others, so each file runs to completion.
        self.assertRegex(job, r"(?m)^      fail-fast: false$")
        self.assertEqual("${{ matrix.budget }}",
                         workflow_declarations.find(self.nightly, "jobs", "case", "timeout-minutes")[0])

    def test_each_case_instances_budget_follows_the_gates_jobs_rule_and_stays_under_the_hosted_limit(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C2: The complete verification's single declaration lists the printed case's test units and the nightly run of main runs them on every night that is not carried, each to completion even after another gate fails, in a job of their own on a hosted runner that provisions the CAD environment through the hardware task group's CAD setup, whose read-back fails on a version other than the pin. The case job is gated on the nightly's carry decision like the other heavy jobs: it needs the decision job, is skipped on a carried night and still runs when the decision job fails, and the test that holds the nightly's job list and skip condition covers it. The carry behaviour is SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS's, and this criterion adds its job under it. The gates job leaves the case units out with its leave-out option while the declaration still lists them, and the case job's timeout follows the gates job's measured-budget rule, which a test holds. Out of scope: the build round's selection of the units, and the physical demonstrations on the delivered board.
        # The rule of the gates job: the measured run, times the slowest runner's ratio, with about 30 percent of margin, and
        # the provisioning, under the 360 minutes GitHub allows a hosted job; here for each instance on its own files.
        # Seconds each file measured on the hosted runner, heavy tests included, in the passing hosted run
        # 48521928493 (every case instance succeeded): the figures of its case-unit-durations artifacts.
        measured = {"test_case": 6122, "test_case_plate": 7275, "test_case_record": 519, "test_case_tray_fixing": 468,
                    "test_case_cut_bound": 523, "test_case_fit": 74}
        hosted_ratio, margin, provisioning = 1.6, 1.3, 30
        for instance in self.instances():
            with self.subTest(group=instance["group"]):
                seconds = sum(measured[name] for name in instance["files"])
                floor = math.ceil(seconds / 60 * hosted_ratio * margin) + provisioning
                self.assertEqual(floor, instance["budget"], "the budget is not the rule's figure for the measured run")
                self.assertLessEqual(instance["budget"], 360, "a budget above 360 minutes is not honoured by a hosted runner")
        # The six together would not fit one job, which is why there are several.
        self.assertGreater(math.ceil(sum(measured.values()) / 60 * hosted_ratio * margin) + provisioning, 360)
        # The gates job still states the rule it measured, so the figures this follows are the ones it holds.
        self.assertIn("1.6 times slower", self.job("gates"))
        self.assertIn("360 minutes", self.job("gates"))

    def test_the_heavy_tests_are_marked_deselected_unless_asked_and_the_figure_agrees_across_the_documents(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        heavy = []
        for name in sorted(os.listdir(os.path.join(REPOSITORY, CASE_TESTS))):
            if not (name.startswith("test_case") and name.endswith(".py")):
                continue
            tree = ast.parse(self.read(f"{CASE_TESTS}/{name}"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and any(
                        isinstance(mark, ast.Attribute) and mark.attr == "heavy" for mark in node.decorator_list):
                    heavy.append(f"{name}::{node.name}")
        # The extreme seating-range rebuilds and the lid-cutting refusal are the heavy ones.
        self.assertIn("test_case.py::test_c16_seating_range_every_extreme", heavy)
        self.assertIn("test_case_cut_bound.py::test_a_lid_at_the_long_edge_land_is_refused_at_the_bound_and_its_child_is_ended",
                      heavy)
        self.assertGreaterEqual(len(heavy), 4, heavy)
        # The suite's collection hook drops them unless --heavy is given, and every other test is kept.
        conftest = self.read(f"{CASE_TESTS}/conftest.py")
        self.assertIn('config.getoption("--heavy")', conftest)
        self.assertIn('item.get_closest_marker("heavy")', conftest)
        self.assertIn('parser.addoption("--heavy"', conftest)
        # The measurement the heavy option's help text states is the one the task's description, the hardware notes and
        # the round's closing line state.
        for where, text in (("the heavy option's help text", conftest),
                            ("the task's description", self.hardware[self.hardware.index("  hw:case:test:"):]),
                            ("the hardware notes", self.read("hardware/README.md")),
                            ("the closing line's declaration", self.read("hardware/verification-units.yaml"))):
            with self.subTest(where=where):
                self.assertIn("250 minutes on the hosted runner (14981 s in the passing hosted run 48521928493)", " ".join(text.split()))

    def test_the_task_adds_the_heavy_tests_on_demand_and_for_the_nightly_and_the_round_never_does(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C4: The printed case's tests are split by the suite's existing heavy marker. Tests marked heavy, the extreme seating-range rebuilds, run only in the nightly. Every other case test, the negative controls included, runs whenever its unit is selected, in the round and in the nightly. The skin-fit refusal test of SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND is marked heavy by that solution, and this criterion states only the rule that heavy tests run in the nightly. The heavy tests' run time is measured during the build and recorded, and the heavy option's help text states that measurement. Each heavy test is shown to run in the nightly and on demand, and a round that runs a case unit without its heavy tests says in its closing lines that they were left out and why. Out of scope: the content of either set of tests.
        if shutil.which("task") is None:
            self.fail("the task runner is not installed")

        def command(*arguments: str, **environment: str) -> str:
            env = {key: value for key, value in os.environ.items() if key not in ("CASE_HEAVY", "CASE_ONLY")}
            env.update(environment)
            done = subprocess.run([shutil.which("task"), "--dry", "hw:case:test", *arguments], cwd=REPOSITORY,
                                  capture_output=True, text=True, check=False, env=env)
            self.assertEqual(0, done.returncode, done.stderr)
            (line,) = [line for line in (done.stdout + done.stderr).splitlines() if "run_case_tests.py" in line]
            return line

        self.assertNotIn("--heavy", command())
        self.assertIn("--heavy", command(CASE_HEAVY="1"))
        for value in ("0", "true"):
            self.assertNotIn("--heavy", command(CASE_HEAVY=value))
        # The real task starts the runner, never the interpreter's pytest directly, with the environment the round keys
        # its units on and the case's tests folder, so the read-back and the refusal of an empty file reach the round.
        line = command(CAD_PYTHON="/probe/cad-python")
        self.assertIn("tools/run_case_tests.py", line)
        self.assertNotIn("-m pytest", line)
        words = shlex.split(line)
        self.assertEqual("/probe/cad-python", words[words.index("--python") + 1])
        self.assertEqual(".", words[words.index("--root") + 1])
        self.assertEqual(f"hardware/{CASE_TESTS.split('/', 1)[1]}", words[words.index("--tests") + 1])
        self.assertIn("--heavy", command("--", "--heavy"))
        self.assertIn("--only test_case_record", command("--", "--only", "test_case_record"))
        # Each instance of the nightly's case job names its files in CASE_ONLY.
        self.assertNotIn("--only", command(CASE_ONLY=""))
        words = shlex.split(command(CASE_ONLY="test_case_fit test_case_record", CASE_HEAVY="1"))
        self.assertEqual(["--heavy", "--only", "test_case_fit", "--only", "test_case_record"],
                         words[words.index("--heavy"):])
        # The round runs the task for a unit through its runner's words alone, which hold no heavy option.
        catalogue = unit_reads.discover(REPOSITORY)
        unit = next(unit for unit in catalogue.units if unit.task == "hw:case:test")
        words = catalogue.runner(unit).words(unit)
        self.assertNotIn("--heavy", words)
        self.assertEqual(["--only", os.path.splitext(os.path.basename(unit.files[0]))[0]], words)

    def test_the_project_instructions_and_the_hardware_notes_say_when_the_cases_tests_run_and_what_selects_them(self):
        # SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes state that the printed case's tests are units the build round runs when what they read has changed and the nightly runs on main, and say which reads select them, in the one account of selection by unit that SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5 requires. Out of scope: the account of the board check's own cadence, which its own solution states.
        project = " ".join(self.read("CLAUDE.md").split())
        notes = " ".join(self.read("hardware/README.md").split())
        for where, text in (("CLAUDE.md", project), ("hardware/README.md", notes)):
            with self.subTest(where=where):
                for phrase in ("printed case", "hw:case:test", "heavy", "CAD environment", "params.yaml",
                               "board's layout file", "board-model STEP file", "separation basis record", "logo artwork",
                               "committed slice files", "UNIT_READS", "hardware task group", "one at a time",
                               "not by the paths a branch changes"):
                    self.assertIn(phrase, text)
        # Every file any case unit reads is named, as its own name or as the folder of the case it lies in, in each
        # account, and neither says a branch changing only some of them selects nothing: the reads come from the
        # units' own declarations, not from a list kept here.
        self.assertNotIn("A branch changing none of those runs no case unit", project)
        catalogue = unit_reads.discover(REPOSITORY)
        resolver = unit_reads.Resolver(catalogue)
        case_folder = "hardware/sunbeam-em7000/heater-wall-board/case/"
        folders = {"out/": "case/out/", "slice/": "case/slice/", "board-model/": "case/board-model/",
                   "renders/": "logo preview render", "tests/": "UNIT_READS"}
        units = [unit for unit in catalogue.units if unit.task == "hw:case:test"]
        self.assertEqual(6, len(units))
        for unit in units:
            for path in resolver.unit(unit).files:
                for where, text in (("CLAUDE.md", project), ("hardware/README.md", notes)):
                    with self.subTest(where=where, unit=unit.id, path=path):
                        if not path.startswith(case_folder):
                            self.assertIn(os.path.basename(path), text)
                            continue
                        inside = path[len(case_folder):]
                        if inside.endswith(".py") and "/" not in inside:
                            continue  # the case's sources, named as such
                        folder = next((name for name in folders if inside.startswith(name)), None)
                        self.assertIn(folders[folder] if folder else os.path.basename(path), text)
        # The nightly's own account: a job of its own, provisioned through hw:cad, skipped on a carried night.
        for where, text in (("CLAUDE.md", project), ("hardware/README.md", notes)):
            with self.subTest(where=where, part="nightly"):
                self.assertIn("The printed case's tests", text)
                self.assertIn("task hw:cad", text)
        self.assertIn("carries an earlier pass", notes)
        self.assertIn("runs the tests not marked heavy", project)
        # The selection's account stays one account: the case's paragraph sits inside the round's selection bullets.
        self.assertLess(project.index("**Selection by unit.**"), project.index("**The printed case's tests**"))
        self.assertLess(project.index("**The printed case's tests**"), project.index("**Nightly.**"))


if __name__ == "__main__":
    unittest.main()
