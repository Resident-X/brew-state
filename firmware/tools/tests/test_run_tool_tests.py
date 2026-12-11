#!/usr/bin/env python3
"""The runner of the tool tests runs every module, reports each, and fails on nothing to run.

Each case builds a directory of synthetic test modules and runs the runner on it
as a command, reading the exit status and what it prints.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import run_tool_tests  # noqa: E402

UNIT_READS = {
    "paths": [
        ".github/workflows/*.yml",
        "Taskfile.yml",
        "firmware/tools/unit_observe_hook/sitecustomize.py",
        "taskfiles/",
    ],
    "tools": [
        "python",
        "git",
    ],
}

PASSING = """
import unittest
class Passes(unittest.TestCase):
    def test_one(self):
        pass
    def test_two(self):
        pass
"""

FAILING = """
import unittest
class Fails(unittest.TestCase):
    def test_breaks(self):
        self.fail("the marker that must reach the output")
"""

NO_TEST = """
import unittest
class Empty(unittest.TestCase):
    pass
"""

UNIMPORTABLE = """
import a_module_that_does_not_exist_anywhere
"""


class TheRunnerRunsEveryModuleAndFailsOnNothingToRun(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def module(self, name: str, source: str) -> None:
        with open(os.path.join(self.directory.name, name + ".py"), "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent(source))

    def run_runner(self, *extra: str, tests: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", tests or self.directory.name, *extra],
            capture_output=True, text=True, check=False,
        )

    def test_only_the_modules_named_run_and_a_name_it_does_not_hold_fails_naming_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.module("test_alpha", PASSING)
        self.module("test_beta", FAILING)
        self.module("test_gamma", PASSING)
        outcome = self.run_runner("--only", "test_alpha", "--only", "test_gamma")
        self.assertEqual(0, outcome.returncode, outcome.stdout + outcome.stderr)
        self.assertIn("2 modules, 4 tests, 0 failed", outcome.stdout)
        self.assertNotIn("test_beta", outcome.stdout)
        outcome = self.run_runner("--only", "test_beta")
        self.assertEqual(1, outcome.returncode)
        self.assertIn("FAILED: 1 modules", outcome.stdout)
        outcome = self.run_runner("--only", "test_alpha", "--only", "test_missing")
        self.assertEqual(1, outcome.returncode)
        self.assertIn("no test module test_missing", outcome.stderr)
        self.assertNotIn("test_alpha", outcome.stdout)
        # A run that is started still fails when the module it runs holds no test.
        self.module("test_empty", NO_TEST)
        outcome = self.run_runner("--only", "test_empty")
        self.assertEqual(1, outcome.returncode)

    def test_passing_modules_pass_and_their_tests_are_counted_across_modules(self):
        """Two passing modules exit 0 and the closing line totals the tests of both."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        self.module("test_a", PASSING)
        self.module("test_b", PASSING)
        result = self.run_runner()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("ok     test_a: 2 tests", result.stdout)
        self.assertIn("ok     test_b: 2 tests", result.stdout)
        self.assertIn("PASSED: 2 modules, 4 tests, 0 failed", result.stdout)

    def test_a_failing_module_fails_the_run_names_it_and_prints_its_output(self):
        """One failing module among passing ones fails the run, and only it is named with its output."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        self.module("test_good", PASSING)
        self.module("test_bad", FAILING)
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        self.assertIn("FAILED test_bad: 1 tests", result.stdout)
        self.assertIn("ok     test_good", result.stdout)
        self.assertIn("the marker that must reach the output", result.stdout)
        self.assertIn("FAILED: 2 modules, 3 tests, 1 failed", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("test_bad"), result.stdout)

    def test_a_directory_with_no_test_module_fails(self):
        """A directory holding no test module fails rather than passing having run nothing."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        self.module("helper_not_a_test", PASSING)
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        self.assertIn("no test module found", result.stderr)
        self.assertNotIn("PASSED", result.stdout)

    def test_a_missing_directory_fails(self):
        """A test directory that does not exist fails as one with nothing in it does."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        result = self.run_runner(tests=os.path.join(self.directory.name, "absent"))
        self.assertEqual(1, result.returncode)
        self.assertIn("no test module found", result.stderr)

    def test_a_module_that_cannot_be_imported_fails_the_run_and_shows_why(self):
        """A module that errors on import fails the run and the import error reaches the output."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        self.module("test_good", PASSING)
        self.module("test_broken", UNIMPORTABLE)
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        self.assertIn("FAILED test_broken", result.stdout)
        self.assertIn("a_module_that_does_not_exist_anywhere", result.stdout)

    def test_a_module_that_runs_no_test_fails_the_run(self):
        """A module defining no test is a failure whatever status the Python in use gives an empty run."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        self.module("test_empty", NO_TEST)
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        self.assertIn("FAILED test_empty: 0 tests", result.stdout)

    def test_one_worker_gives_the_same_verdict_as_several(self):
        """Running the modules one at a time passes and fails exactly as running them side by side does."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        self.module("test_a", PASSING)
        self.assertEqual(0, self.run_runner("--workers", "1").returncode)
        self.module("test_bad", FAILING)
        self.assertEqual(1, self.run_runner("--workers", "1").returncode)

    def test_fewer_than_one_worker_is_refused(self):
        """A worker count below one is refused instead of running nothing."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        self.module("test_a", PASSING)
        result = self.run_runner("--workers", "0")
        self.assertEqual(2, result.returncode)
        self.assertIn("--workers must be at least 1", result.stderr)

    def test_modules_run_in_separate_processes(self):
        """A module's global state does not reach another: the second sees what the first set as unset."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        self.module("test_sets", """
            import os, unittest
            class Sets(unittest.TestCase):
                def test_sets(self):
                    os.environ["RUN_TOOL_TESTS_LEAK"] = "1"
            """)
        self.module("test_reads", """
            import os, unittest
            class Reads(unittest.TestCase):
                def test_reads(self):
                    self.assertNotIn("RUN_TOOL_TESTS_LEAK", os.environ)
            """)
        result = self.run_runner("--workers", "1")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


    def test_each_module_that_passes_alone_also_passes_together(self):
        """Two modules each passing when run alone on one worker pass together, side by side, with the same counts."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        alone = []
        for name in ("test_a", "test_b"):
            with tempfile.TemporaryDirectory() as only:
                with open(os.path.join(only, name + ".py"), "w", encoding="utf-8") as handle:
                    handle.write(textwrap.dedent(PASSING))
                result = self.run_runner("--workers", "1", tests=only)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertIn(f"ok     {name}: 2 tests", result.stdout)
                alone.append(name)
        for name in alone:
            self.module(name, PASSING)
        together = self.run_runner("--workers", "2")
        self.assertEqual(0, together.returncode, together.stdout + together.stderr)
        for name in alone:
            self.assertIn(f"ok     {name}: 2 tests", together.stdout)
        self.assertIn("PASSED: 2 modules, 4 tests, 0 failed", together.stdout)
        self.assertIn("on 2 workers", together.stdout)
        self.assertRegex(together.stdout, r"PASSED: .*, \d+\.\d+s on 2 workers")

    def test_the_worker_count_asked_for_is_the_one_reported(self):
        """The closing line states the number of workers the run used."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        self.module("test_a", PASSING)
        self.assertRegex(self.run_runner("--workers", "3").stdout, r", \d+\.\d+s on 3 workers")

    def test_without_a_worker_count_the_cpu_count_is_used_up_to_six(self):
        """Unasked, the runner uses the CPU count, never more than six, and one when the count is unknown."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        self.assertEqual(6, run_tool_tests.default_workers(32))
        self.assertEqual(6, run_tool_tests.default_workers(6))
        self.assertEqual(2, run_tool_tests.default_workers(2))
        self.assertEqual(1, run_tool_tests.default_workers(1))
        self.assertEqual(1, run_tool_tests.default_workers(None))
        self.module("test_a", PASSING)
        result = self.run_runner()
        self.assertIn(f"on {min(os.cpu_count() or 1, 6)} workers", result.stdout)

    def test_a_module_that_cannot_be_started_fails_and_says_so(self):
        """A module whose process cannot be started is a failure carrying the reason, never a pass."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C2: The tooling test run fails when it finds nothing to run or any module does not pass
        with mock.patch.object(run_tool_tests.subprocess, "run", side_effect=OSError("no interpreter")):
            result = run_tool_tests.run_module("test_a", self.directory.name)
        self.assertNotEqual(0, result["status"])
        self.assertEqual(0, result["tests"])
        self.assertIn("could not start: no interpreter", result["output"])
        self.assertFalse(run_tool_tests.passed(result))

    def test_the_task_passes_the_callers_arguments_to_the_runner(self):
        """The Taskfile's test task hands its command-line arguments to the runner, so the worker count is settable through it."""
        # SOL-TOOL-TESTS-RUN-SIDE-BY-SIDE.C1: The task running the firmware tooling's tests runs each test module in a process of its own, side by side
        with open(os.path.join(REPOSITORY, "taskfiles", "firmware.yml"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        start = lines.index("  fw:test:")
        commands = []
        for line in lines[start + 1:]:
            if line.strip() and (len(line) - len(line.lstrip(" "))) <= 2:
                break
            if line.startswith("      - "):
                commands.append(line[len("      - "):].strip())
        (runner,) = [command for command in commands if "tools/run_tool_tests.py" in command]
        self.assertTrue(runner.endswith("{{.CLI_ARGS}}"), runner)


CANNOT_RUN = """
import sys, unittest
def setUpModule():
    print("CANNOT RUN | the tool named {name} was not found", file=sys.stderr, flush=True)
    raise unittest.SkipTest("tool missing")
class Needs(unittest.TestCase):
    def test_needs(self):
        pass
"""


class TheRunnerRunsFilesFromTheSerialRunsDirectoryAndForwardsAMissingTool(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.tests = os.path.join(self.directory.name, "tests")
        os.mkdir(self.tests)

    def module(self, name: str, source: str) -> None:
        with open(os.path.join(self.tests, name + ".py"), "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent(source))

    def run_runner(self, *extra: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", self.tests,
             "--cwd", self.root.name, *extra],
            capture_output=True, text=True, check=False, env=env,
        )

    def test_each_file_runs_from_the_named_directory_with_the_runners_environment(self):
        """Every file sees the working directory it was told to and the environment the runner was given."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.module("test_where", f"""
            import os, unittest
            class Where(unittest.TestCase):
                def test_where(self):
                    self.assertEqual(os.path.realpath({self.root.name!r}), os.path.realpath(os.getcwd()))
                    self.assertEqual("kept", os.environ.get("RUN_TOOL_TESTS_MARK"))
            """)
        self.module("test_where_too", f"""
            import os, unittest
            class WhereToo(unittest.TestCase):
                def test_where(self):
                    self.assertEqual(os.path.realpath({self.root.name!r}), os.path.realpath(os.getcwd()))
            """)
        result = self.run_runner(env={**os.environ, "RUN_TOOL_TESTS_MARK": "kept"})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("PASSED: 2 modules, 2 tests", result.stdout)

    def test_a_file_commits_unsigned_though_signing_is_on_in_the_runners_environment(self):
        """Side by side files do not queue on a signing agent: git is told not to sign, and the count already set is kept."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.module("test_commit", f"""
            import os, subprocess, tempfile, unittest
            class Commits(unittest.TestCase):
                def test_commit(self):
                    with tempfile.TemporaryDirectory() as repo:
                        run = lambda *a: subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True)
                        self.assertEqual(0, run("init").returncode)
                        done = run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "x")
                        self.assertEqual(0, done.returncode, done.stderr)
                        self.assertEqual("a", os.environ.get("GIT_CONFIG_VALUE_0"))
            """)
        env = {**os.environ, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "user.note", "GIT_CONFIG_VALUE_0": "a",
               "GIT_CONFIG_KEY_1": "commit.gpgsign", "GIT_CONFIG_VALUE_1": "true"}
        env["GIT_CONFIG_COUNT"] = "3"
        env.update({"GIT_CONFIG_KEY_2": "gpg.program", "GIT_CONFIG_VALUE_2": "/nonexistent/gpg"})
        result = self.run_runner(env=env)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_every_failing_crashing_or_unimportable_file_is_named_and_the_stage_fails(self):
        """A failing file, a file that cannot be imported and a file that crashes the interpreter are all named."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.module("test_good", PASSING)
        self.module("test_bad", FAILING)
        self.module("test_unimportable", UNIMPORTABLE)
        self.module("test_crashes", """
            import os, unittest
            class Crashes(unittest.TestCase):
                def test_crashes(self):
                    os._exit(7)
            """)
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        for name in ("test_bad", "test_unimportable", "test_crashes"):
            self.assertIn(f"FAILED {name}", result.stdout)
        self.assertNotIn("FAILED test_good", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("test_bad, test_crashes, test_unimportable"), result.stdout)

    def test_each_result_is_reported_as_the_file_finishes(self):
        """A quick file's line is out before a slow file has finished."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        marker = os.path.join(self.root.name, "quick-done")
        self.module("test_slow", f"""
            import os, time, unittest
            class Slow(unittest.TestCase):
                def test_waits_for_the_quick_report(self):
                    for _ in range(300):
                        if os.path.exists({marker!r}):
                            return
                        time.sleep(0.1)
                    self.fail("the quick file was not reported while this one ran")
            """)
        self.module("test_quick", PASSING)
        process = subprocess.Popen(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", self.tests,
             "--cwd", self.root.name, "--workers", "2"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        first = process.stdout.readline()
        open(marker, "w").close()
        rest = process.stdout.read()
        process.wait()
        self.assertIn("ok     test_quick", first)
        self.assertEqual(0, process.returncode, first + rest)

    def test_a_modules_own_test_count_is_read_not_a_nested_runs_it_printed_first(self):
        """A module whose output holds a nested run's `Ran 0 tests` before its own `Ran 3 tests` is counted as 3 and passes."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.module("test_nests", """
            import unittest
            print("Ran 0 tests in 0.001s")
            print("OK (skipped=1)")
            class Three(unittest.TestCase):
                def test_a(self): pass
                def test_b(self): pass
                def test_c(self): pass
            """)
        for workers in ("1", "2"):
            result = self.run_runner("--workers", workers)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertIn("ok     test_nests: 3 tests", result.stdout)
            self.assertIn("PASSED: 1 modules, 3 tests, 0 failed", result.stdout)

    def test_an_empty_directory_fails_when_run_from_a_directory(self):
        """A directory with no test file fails the stage in this form too."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        self.assertIn("no test module found", result.stderr)

    def test_the_same_verdict_side_by_side_as_one_after_another(self):
        """A mixed directory and an all-passing one each give the verdict and the named files on one worker as on several."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.module("test_a", PASSING)
        self.module("test_b", PASSING)
        for workers in ("1", "4"):
            self.assertEqual(0, self.run_runner("--workers", workers).returncode)
        self.module("test_bad", FAILING)
        self.module("test_unimportable", UNIMPORTABLE)
        closings = []
        for workers in ("1", "4"):
            result = self.run_runner("--workers", workers)
            self.assertEqual(1, result.returncode)
            closings.append(result.stdout.rstrip().splitlines()[-1].rsplit(": ", 1)[1])
        self.assertEqual(["test_bad, test_unimportable"] * 2, closings)

    def test_a_missing_tool_is_reported_once_on_the_error_output_at_the_start_of_a_line(self):
        """Three files that each report the same missing tool put one CANNOT RUN line on stderr, and the stage fails."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        for name in ("test_one", "test_two", "test_three"):
            self.module(name, CANNOT_RUN.format(name="synthetic-cad-tool"))
        self.module("test_other", CANNOT_RUN.format(name="resvg"))
        result = self.run_runner()
        self.assertEqual(1, result.returncode)
        lines = result.stderr.splitlines()
        self.assertEqual(1, lines.count("CANNOT RUN | the tool named synthetic-cad-tool was not found"), result.stderr)
        self.assertEqual(1, lines.count("CANNOT RUN | the tool named resvg was not found"), result.stderr)
        self.assertEqual(2, len([line for line in lines if line.startswith("CANNOT RUN |")]))
        self.assertNotIn("PASSED", result.stdout)

    def test_the_round_reads_the_runners_missing_tool_line_as_a_failure_to_look(self):
        """The round's own reader of a task's error output notes the one line the real runner forwards."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        import task_gate
        for name in ("test_one", "test_two"):
            self.module(name, CANNOT_RUN.format(name="synthetic-cad-tool"))
        stub = os.path.join(self.root.name, "task")
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write(f"#!/bin/sh\nexec {sys.executable} {os.path.join(TOOLS, 'run_tool_tests.py')} "
                         f"--tests {self.tests} --cwd {self.root.name} >/dev/null\n")
        os.chmod(stub, 0o755)
        with open(os.devnull, "w") as quiet, mock.patch.object(task_gate, "say"), \
                mock.patch.object(sys, "stderr", new=quiet):
            status, noted = task_gate.run_noting(
                stub, "hw:test:round", REPOSITORY, "round", "tests", "CANNOT RUN |")
        self.assertEqual(1, status)
        self.assertEqual(["CANNOT RUN | the tool named synthetic-cad-tool was not found"], noted)

    def test_the_worker_cap_bounds_the_default_and_a_request_overrides_it(self):
        """Unasked, a suite's own cap bounds the worker count; asked, the request is used whatever the cap."""
        # SOL-BOARD-TIER-TESTS-RUN-SIDE-BY-SIDE.C1: Over a synthetic directory of test files, the stage runs each file in a process of its own from the serial run's working directory, with the serial run's environment and test selection, several at once, at most four unless asked for more; reports each file's result as it finishes; and exits non-zero naming every file that fails, a file that crashes or cannot be imported included. A directory holding no test file fails the stage rather than passing. A file that cannot run because a tool it needs is missing makes the stage report that tool by name on its error output in the form the round reads as a failure to look, once however many files report it, so the round stops naming the tool rather than reporting a finding. The stage gives the same verdict run side by side as run one file after another, and two synthetic files that each need the one installed CAD tool both pass when run side by side. The on-demand full run of the board tooling's tests runs its files the same way. A test file divided to shorten the stage keeps every test it held, each in exactly one of the files it is divided into: the stage runs the same tests before and after the division, and the tests that need the seeded-fault proof stay outside the stage and inside the on-demand full run, as before. Tests of one class that only read a copy of a proof design and the result of checking it share one copy and one check made for the class, and a test that changes its copy has a copy of its own, so a test that changed a shared copy would be caught and no test sees another's change. Every test process the stage starts makes its git commits unsigned, whatever signing the user's own git configuration asks for, so scratch commits neither queue on one signing agent across the files run at once nor wait on a passphrase. The stage states its wall time and how many files it ran at once when it finishes. Out of scope: selecting tiers by changed path and the seeded-fault proof.
        self.assertEqual(8, run_tool_tests.default_workers(10, 8))
        self.assertEqual(3, run_tool_tests.default_workers(3, 8))
        self.assertEqual(2, run_tool_tests.default_workers(10, 2))
        self.module("test_a", PASSING)
        self.assertIn("on 2 workers", self.run_runner("--worker-cap", "2").stdout)
        self.assertIn("on 4 workers", self.run_runner("--worker-cap", "2", "--workers", "4").stdout)
        refused = self.run_runner("--worker-cap", "0")
        self.assertEqual(2, refused.returncode)
        self.assertIn("--worker-cap must be at least 1", refused.stderr)


#: A module recording the cache folder it was named, and whether that is a folder while it runs.
RECORDS_THE_CACHE = """
import os, unittest
class Records(unittest.TestCase):
    def test_records(self):
        named = os.environ.get("BOARD_CHECK_KICAD_CACHE")
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), __name__ + ".saw"), "w") as handle:
            handle.write("%s\\n%s" % (named, named is not None and os.path.isdir(named)))
"""

#: A module that leaves a file in the cache folder and fails.
FILLS_THE_CACHE_AND_FAILS = RECORDS_THE_CACHE + """
        with open(os.path.join(named, "entry"), "w") as handle:
            handle.write("held")
        self.fail("a failing worker")
"""


class TheRunnersCacheOptionMakesOneFolderForTheRun(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = {name: value for name, value in os.environ.items() if name != "BOARD_CHECK_KICAD_CACHE"}

    def module(self, name, source):
        with open(os.path.join(self.directory.name, name + ".py"), "w", encoding="utf-8") as handle:
            handle.write(source)

    def run_runner(self, *extra, **environment):
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", self.directory.name, *extra],
            capture_output=True, text=True, check=False, env={**self.environment, **environment},
        )

    def saw(self, name):
        with open(os.path.join(self.directory.name, name + ".saw"), encoding="utf-8") as handle:
            named, folder = handle.read().split("\n")
        return named, folder == "True"

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_every_worker_is_named_one_folder_which_is_gone_when_the_run_ends(self):
        for name in ("test_a", "test_b"):
            self.module(name, RECORDS_THE_CACHE)
        result = self.run_runner("--kicad-cache")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        first, second = self.saw("test_a"), self.saw("test_b")
        self.assertEqual(first, second)
        self.assertTrue(first[1], "the folder did not exist while the module ran")
        self.assertFalse(os.path.exists(first[0]))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_each_run_makes_a_folder_of_its_own_whatever_folder_it_inherited(self):
        self.module("test_a", RECORDS_THE_CACHE)
        inherited = tempfile.mkdtemp(dir=self.directory.name)
        self.run_runner("--kicad-cache", BOARD_CHECK_KICAD_CACHE=inherited)
        first = self.saw("test_a")[0]
        self.run_runner("--kicad-cache")
        second = self.saw("test_a")[0]
        self.assertNotEqual(first, second)
        self.assertNotIn(inherited, (first, second))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_the_folder_is_removed_with_what_it_holds_when_a_worker_fails(self):
        self.module("test_a", FILLS_THE_CACHE_AND_FAILS)
        result = self.run_runner("--kicad-cache")
        self.assertEqual(1, result.returncode)
        self.assertIn("a failing worker", result.stdout)
        named, existed = self.saw("test_a")
        self.assertTrue(existed)
        self.assertFalse(os.path.exists(named))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_the_folder_is_removed_when_the_run_itself_is_broken_off(self):
        self.module("test_a", RECORDS_THE_CACHE)
        named = []

        def broken(module, directory, cwd, extra):
            named.append(extra["BOARD_CHECK_KICAD_CACHE"])
            raise KeyboardInterrupt

        with mock.patch.object(run_tool_tests, "run_module", broken):
            with self.assertRaises(KeyboardInterrupt):
                run_tool_tests.main(["--tests", self.directory.name, "--kicad-cache"])
        self.assertEqual(1, len(named))
        self.assertFalse(os.path.exists(named[0]))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_without_the_option_no_folder_is_named(self):
        self.module("test_a", RECORDS_THE_CACHE)
        result = self.run_runner()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(("None", False), self.saw("test_a"))


#: The option, or any shortening of it the runner's command line would take for it, or the variable the board check
#: reads, other than where a command line clears it for the command it runs, which names no folder.
CLEARED = "BOARD_CHECK_KICAD_CACHE= "
NAMES_THE_CACHE = re.compile(r"BOARD_CHECK_KICAD_CACHE(?!= )|--kicad-cache")
#: The programs that run the pre-order check when a task starts them.
PRE_ORDER = re.compile(r"/tools/board_(check|prove)\.py\b")
SHORTENED = re.compile(r"--k(i(c(a(d(-(c(a(c(h(e)?)?)?)?)?)?)?)?)?)?(?![\w-])")


def names_the_cache(line):
    return bool(NAMES_THE_CACHE.search(line) or ("run_tool_tests.py" in line and SHORTENED.search(line)))


def declarations(path, section):
    """(the task or job, the line) of every line of a declaration file, comments aside; section is "tasks" or "jobs"."""
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    inside, owner = None, None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            inside, owner = line.split(":")[0], None
        elif inside == section and re.match(r"  \S", line):
            owner = line.strip().split(": ")[0].rstrip(":")
        yield owner or "(top level)", line


def included(path):
    """Every task file `path` includes, and those they include."""
    found = []
    inside = False
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            inside = line.startswith("includes:")
            if inside and line.strip() != "includes:":
                raise AssertionError(f"{path} writes its includes in a form this test does not read: {line}")
            continue
        if not inside:
            continue
        named = re.match(r"  [^ :][^:]*:\s*(\S+)?\s*$", line) or re.match(r"    taskfile:\s*(\S+)\s*$", line)
        if named and named.group(1):
            target = os.path.normpath(os.path.join(os.path.dirname(path), named.group(1).strip("\"'")))
            if os.path.isdir(target):
                target = os.path.join(target, "Taskfile.yml")
            found += [target] + included(target)
        elif named is None and not re.match(r"    (dir|optional|internal|flatten|aliases|vars|excludes|checksum)\b|      ", line):
            raise AssertionError(f"{path} writes an include in a form this test does not read: {line}")
    return found


def cache_users(taskfile, workflows):
    """Every (file name, task or job) naming the cache in the task file, those it includes and the workflows."""
    files = [(path, "tasks") for path in [taskfile] + included(taskfile)] + [(path, "jobs") for path in workflows]
    return sorted({(os.path.basename(path), owner) for path, section in files
                   for owner, line in declarations(path, section) if names_the_cache(line)})


def pre_order_lines(taskfile):
    """Every (task, command) of the task file and those it includes that starts the pre-order check."""
    return [(owner, line.strip()[2:]) for path in [taskfile] + included(taskfile)
            for owner, line in declarations(path, "tasks") if line.strip().startswith("- ") and PRE_ORDER.search(line)]


def seen_by(command):
    """The cache variable as the program of the task's command line sees it, run by a shell that inherits a folder."""
    probe = "python3 -c 'import os; print(repr(os.environ.get(\"BOARD_CHECK_KICAD_CACHE\")))'"
    command, found = re.subn(r"python3 \S+/tools/board_(check|prove)\.py.*$", lambda _: probe, command)
    assert found == 1, command
    return subprocess.run(["sh", "-c", command], capture_output=True, text=True, check=True,
                          env={**os.environ, "BOARD_CHECK_KICAD_CACHE": "/inherited"}).stdout.strip()


class OnlyTheBoardToolingsTestTasksEnableTheCache(unittest.TestCase):
    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_exactly_the_two_board_test_tasks_pass_the_option_and_nothing_else_names_a_folder(self):
        folder = os.path.join(REPOSITORY, ".github", "workflows")
        workflows = [os.path.join(folder, name) for name in sorted(os.listdir(folder))]
        self.assertIn(os.path.join(folder, "nightly-verify.yml"), workflows)
        taskfile = os.path.join(REPOSITORY, "Taskfile.yml")
        self.assertEqual([("hardware.yml", "hw:test"), ("hardware.yml", "hw:test:round")], cache_users(taskfile, workflows))
        group = os.path.join(REPOSITORY, "taskfiles", "hardware.yml")
        for task in ("hw:test", "hw:test:round"):
            lines = [line for owner, line in declarations(group, "tasks") if owner == task and names_the_cache(line)]
            self.assertEqual(1, len(lines), lines)
            self.assertRegex(lines[0], r"^      - python3 \S+/tools/run_tool_tests\.py --tests \{\{\.HW_DIR\}\}/tools/tests .*\{\{\.CLI_ARGS\}\} --kicad-cache$")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_the_tasks_that_start_the_pre_order_check_clear_an_inherited_folder(self):
        lines = pre_order_lines(os.path.join(REPOSITORY, "Taskfile.yml"))
        self.assertEqual(["hw:prove", "hw:reads", "hw:verify"], sorted(owner for owner, _ in lines))
        for owner, command in lines:
            with self.subTest(task=owner):
                self.assertTrue(command.startswith(CLEARED + "python3 "), command)
                self.assertEqual("''", seen_by(command))
                # Without the clearing the inherited folder would reach the check.
                self.assertEqual("'/inherited'", seen_by(command[len(CLEARED):]))

    def test_a_folder_named_anywhere_else_is_found(self):
        with tempfile.TemporaryDirectory() as top:
            def write(name, text):
                os.makedirs(os.path.dirname(os.path.join(top, name)), exist_ok=True)
                with open(os.path.join(top, name), "w", encoding="utf-8") as handle:
                    handle.write(text)
                return os.path.join(top, name)

            taskfile = write("Taskfile.yml", "version: '3'\nincludes:\n  a: more/a.yml\n  b:\n    taskfile: ./b\n"
                             "env:\n  BOARD_CHECK_KICAD_CACHE: /tmp/x\ntasks:\n  quiet:\n    cmds:\n"
                             "      # --kicad-cache in a comment\n      - python3 tool.py --kicad-cli x\n"
                             "  hw:verify:\n    cmds:\n      - python3 t/run_tool_tests.py --kicad-c\n"
                             "  cleared:\n    cmds:\n      - BOARD_CHECK_KICAD_CACHE= python3 t/tools/board_check.py\n"
                             "  named:\n    cmds:\n      - BOARD_CHECK_KICAD_CACHE=/tmp/z python3 t/tools/board_check.py\n")
            write("more/a.yml", "tasks:\n  hidden:\n    env:\n      BOARD_CHECK_KICAD_CACHE: x\n")
            write("b/Taskfile.yml", "includes:\n  c: c.yml\ntasks: {}\n")
            write("b/c.yml", "tasks:\n  deep:\n    cmds:\n      - run --kicad-cache\n")
            workflow = write("night.yml", "name: n\njobs:\n  gates:\n    env:\n      BOARD_CHECK_KICAD_CACHE: y\n"
                             "    steps:\n      - run: task fw:verify\n  other:\n    steps:\n      - run: task hw:verify\n")
            self.assertEqual([("Taskfile.yml", "(top level)"), ("Taskfile.yml", "hw:verify"), ("Taskfile.yml", "named"),
                              ("a.yml", "hidden"), ("c.yml", "deep"), ("night.yml", "gates")], cache_users(taskfile, [workflow]))



class EachModuleIsObservedAsAUnitWhenTheRunIsObserved(unittest.TestCase):
    def test_each_module_gets_its_own_log_and_its_measured_duration(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        import json  # noqa: PLC0415
        import unit_observe  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            tests, observations = os.path.join(folder, "tests"), os.path.join(folder, "observations")
            os.makedirs(tests)
            reading = os.path.join(folder, "read-me.txt")
            with open(reading, "w", encoding="utf-8") as handle:
                handle.write("x")
            for name, body in (("test_a", f"open({reading!r}).read()"), ("test_b", "pass")):
                with open(os.path.join(tests, name + ".py"), "w", encoding="utf-8") as handle:
                    handle.write(f"import unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n        {body}\n")
            environment = unit_observe.observed_environment(os.environ, observations)
            done = subprocess.run([sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", tests],
                                  capture_output=True, text=True, check=False, env=environment)
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            logs = {}
            for path in os.listdir(os.path.join(observations, "units")):
                with open(os.path.join(observations, "units", path), encoding="utf-8") as handle:
                    lines = [json.loads(line) for line in handle]
                logs[os.path.basename(lines[0]["unit"])] = lines
            self.assertEqual({"test_a.py", "test_b.py"}, set(logs))
            self.assertIn({"open": os.path.realpath(reading)},
                          [{"open": os.path.realpath(line["open"])} for line in logs["test_a.py"] if "open" in line])
            self.assertNotIn(os.path.realpath(reading),
                             [os.path.realpath(line["open"]) for line in logs["test_b.py"] if "open" in line])
            with open(os.path.join(observations, "durations.jsonl"), encoding="utf-8") as handle:
                durations = [json.loads(line) for line in handle]
            self.assertEqual({"test_a.py", "test_b.py"}, {os.path.basename(item["unit"]) for item in durations})
            self.assertTrue(all(item["seconds"] > 0 for item in durations))

    def test_an_unobserved_run_writes_no_observation(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "test_a.py"), "w", encoding="utf-8") as handle:
                handle.write(textwrap.dedent(PASSING))
            # No observation of the runner's own: only this unit's log stays, so the runner is observed into it.
            environment = {key: value for key, value in os.environ.items()
                           if key == "UNIT_OBSERVE_INNER" or not key.startswith("UNIT_OBSERVE")}
            done = subprocess.run([sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", folder],
                                  capture_output=True, text=True, check=False, env=environment)
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            self.assertEqual(["test_a.py"], [name for name in os.listdir(folder) if name != "__pycache__"])


PRODUCT_TIER = """\
suites:
  - tests: tests
    task: t:test
products:
  thing:
    build: {module: tools/make.py, call: build}
    files: [tools/make.py]
"""

#: A module that reads the product and fails if it has to build it itself.
CONSUMER = """\
import os, sys, unittest
sys.path.insert(0, %(tools)r)
import unit_products
UNIT_READS = {"products": ["thing"]}
class Reads(unittest.TestCase):
    def test_reads_the_product(self):
        def build():
            with open(os.environ["MARKER"], "a") as handle:
                handle.write("built by %(name)s\\n")
            return {"value": 41}
        self.assertEqual(%(value)s, unit_products.obtain("thing", build)["value"])
"""

MAKE = """\
import os, time
def build():
    time.sleep(0.3)
    with open(os.environ["MARKER"], "a") as handle:
        handle.write("built as the product\\n")
    if os.environ.get("BREAK"):
        raise RuntimeError("the product could not be made")
    return {"value": 42}
"""


class AProductIsBuiltAsAProductBeforeTheModulesThatConsumeIt(unittest.TestCase):
    def setting(self, value: int = 42):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = os.path.realpath(folder.name)
        files = {
            "Taskfile.yml": "version: '3'\ntasks:\n  t:test:\n    cmds: [python3 run.py]\n",
            "verification-units.yaml": PRODUCT_TIER,
            "tools/make.py": MAKE,
            "tests/test_one.py": CONSUMER % {"tools": TOOLS, "name": "one", "value": value},
            "tests/test_two.py": CONSUMER % {"tools": TOOLS, "name": "two", "value": value},
        }
        for path, content in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
            with open(os.path.join(root, path), "w", encoding="utf-8") as handle:
                handle.write(content)
        return root

    def run_runner(self, root: str, *extra: str, **environment: str) -> subprocess.CompletedProcess:
        import unit_observe  # noqa: PLC0415

        # This unit's own log is kept: the observation made here hands it on, so the runner stays observed.
        base = {key: value for key, value in os.environ.items()
                if (key == unit_observe.OBSERVE_INNER or not key.startswith("UNIT_OBSERVE")) and key != "UNIT_PRODUCTS_DIR"}
        observed = unit_observe.observed_environment(base, os.path.join(root, "observations"))
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", os.path.join(root, "tests"), *extra],
            capture_output=True, text=True, check=False,
            env={**observed, "MARKER": os.path.join(root, "marker"), **environment})

    def built(self, root: str) -> list[str]:
        path = os.path.join(root, "marker")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()

    def test_the_product_is_built_once_first_and_timed_as_the_products_not_a_modules(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        import json  # noqa: PLC0415

        root = self.setting()
        done = self.run_runner(root, "--products")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["built as the product"], self.built(root))
        self.assertIn("unit_products: built thing in", done.stdout)
        with open(os.path.join(root, "observations", "durations.jsonl"), encoding="utf-8") as handle:
            durations = [json.loads(line) for line in handle]
        (product,) = [item for item in durations if item["unit"] == "product:thing"]
        self.assertGreaterEqual(product["seconds"], 0.3)
        modules = [item for item in durations if item["unit"].endswith(".py")]
        self.assertEqual(2, len(modules))
        self.assertTrue(all(item["seconds"] < product["seconds"] + 5 for item in modules))

    def test_a_product_that_cannot_be_built_fails_the_run_before_any_module_runs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        root = self.setting()
        done = self.run_runner(root, "--products", BREAK="1")
        self.assertEqual(1, done.returncode)
        self.assertIn("thing could not be built", done.stdout)
        self.assertNotIn("test_one", done.stdout)

    def test_without_the_products_step_each_module_builds_what_it_consumes_itself(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        root = self.setting(value=41)
        done = self.run_runner(root)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["built by one", "built by two"], sorted(self.built(root)))

    def test_a_run_of_named_modules_builds_their_products_and_runs_only_them(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        import json  # noqa: PLC0415

        root = self.setting()
        done = self.run_runner(root, "--products", "--only", "test_two")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["built as the product"], self.built(root))
        self.assertIn("1 modules", done.stdout)
        with open(os.path.join(root, "observations", "durations.jsonl"), encoding="utf-8") as handle:
            ran = sorted(json.loads(line)["unit"] for line in handle)
        self.assertEqual(sorted(["product:thing", os.path.join(root, "tests", "test_two.py")]), ran)

if __name__ == "__main__":
    unittest.main()
