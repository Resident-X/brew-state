#!/usr/bin/env python3
"""The complete verification runs every declared gate and names every failure.

The task runner is a shell script that records which tasks it was asked for and
fails the ones it is told to, so the order, the running on after a failure, the
leaving out of a gate and the closing account are observed without a build
behind them. The declaration itself, and the hosted workflow that runs it
nightly, are read from the repository as text, so these need nothing beyond the
standard library.
"""

from __future__ import annotations

import ast
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
FIRMWARE = os.path.dirname(TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import build_environments  # noqa: E402
import unit_reads  # noqa: E402
from round_gate_fixtures import declared_gates, task_commands  # noqa: E402
import workflow_declarations  # noqa: E402

GATES = ["fw:build", "fw:check", "fw:test", "fw:run", "fw:emulate", "fw:sweep"]

#: What the Taskfile's declaration of the complete verification lists, in order.
DECLARED = [
    "fw:build", "fw:check", "fw:test", "fw:run", "fw:host-closure", "docs:check", "fw:emulate",
    "hw:frozen-passes", "hw:verify",
    "hw:test:round", "hw:case:test", "twin:test:model", "twin:test:viewer", "twin:test:bridge", "fw:sweep",
    "sim:circuit-proof",
    "sim:signal-study", "hw:history:all", "fw:unit-reads",
]


UNIT_READS = {
    "paths": [
        ".github/workflows/mutation-sweep.yml",
        ".github/workflows/nightly-verify.yml",
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/README.md",
        "firmware/platformio.ini",
        "firmware/tools/verify_gate.py",
        "hardware/README.md",
        "hardware/tools/board_check.py",
        "hardware/tools/board_views.py",
        "taskfiles/firmware.yml",
        "taskfiles/hardware.yml",
    ],
    "products": [
        "unit-declarations",
    ],
    "tools": [
        "python",
    ],
}


class FakeTaskRunner:
    """Logs each task it is asked for and exits with the status it is told to for each."""

    def __init__(self, directory: str, statuses: dict[str, int] | None = None):
        self.log = os.path.join(directory, "asked.log")
        self.path = os.path.join(directory, "task")
        cases = "".join(
            f'  "{name}") exit {status} ;;\n' for name, status in (statuses or {}).items()
        )
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                f'echo "$1" >> "{self.log}"\n'
                'case "$1" in\n'
                f"{cases}"
                "esac\n"
                "exit 0\n"
            )
        os.chmod(self.path, os.stat(self.path).st_mode | stat.S_IEXEC)

    def asked(self) -> list[str]:
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return handle.read().split()


def own_records() -> dict:
    """The environment a synthetic verification runs in: without the folder an observing verification records into,
    so the gates it names are never written there as gates that ran."""
    return {name: value for name, value in os.environ.items() if name != "UNIT_OBSERVE_DIR"}


def run_verification(
    statuses: dict[str, int] | None = None,
    leave_out: tuple[str, ...] = (),
    gates: list[str] = GATES,
    task: str | None = None,
):
    with tempfile.TemporaryDirectory() as directory:
        runner = FakeTaskRunner(directory, statuses)
        arguments = [sys.executable, os.path.join(TOOLS, "verify_gate.py"),
                     "--task", task or runner.path, "--repo", directory]
        for name in gates:
            arguments += ["--gate", name]
        arguments.append("--")
        for name in leave_out:
            arguments += ["--leave-out", name]
        result = subprocess.run(arguments, capture_output=True, text=True, check=False, env=own_records())
        return result, runner.asked()


def closing(result: subprocess.CompletedProcess) -> str:
    """The account after the last gate's own output."""
    return result.stdout.rstrip("\n").split("\n\n")[-1]


class EveryGateRunsToCompletion(unittest.TestCase):
    def test_every_gate_passing_runs_each_in_order_and_reads_as_the_complete_verification(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(GATES, asked)
        account = closing(result)
        self.assertIn("COMPLETE VERIFICATION PASSED", account)
        self.assertIn("Gates that ran: " + ", ".join(f"{g} (passed)" for g in GATES), account)
        self.assertIn("Gates left out: none.", account)

    def test_an_early_failure_does_not_stop_the_gates_after_it(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification({"fw:build": 1})
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(GATES, asked)
        account = closing(result)
        self.assertIn("VERIFICATION FAILED: 1 of the 6 gate(s) that ran failed: fw:build "
                      "(exit status 1).", account)
        self.assertIn("fw:build (FAILED), fw:check (passed)", account)
        self.assertNotIn("PASSED", account)

    def test_every_failure_is_named_with_its_own_status(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification({"fw:check": 3, "fw:emulate": 2, "fw:sweep": 1})
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(GATES, asked)
        account = closing(result)
        self.assertIn(
            "3 of the 6 gate(s) that ran failed: fw:check (exit status 3), "
            "fw:emulate (exit status 2), fw:sweep (exit status 1).",
            account,
        )

    def test_only_the_last_gate_failing_still_fails_the_run(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification({"fw:sweep": 1})
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(GATES, asked)
        self.assertIn("failed: fw:sweep (exit status 1).", closing(result))

    def test_a_task_runner_that_cannot_start_fails_every_gate_and_names_each(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "no-such-task-runner")
            result, _ = run_verification(task=missing)
        self.assertNotEqual(0, result.returncode)
        for name in GATES:
            self.assertIn(f"{name} could not be started", result.stdout)
            self.assertIn(f"{name} (exit status 127)", closing(result))
        self.assertNotIn("PASSED", closing(result))


class AGateCanBeLeftOutByName(unittest.TestCase):
    def test_a_gate_left_out_is_not_run_and_the_pass_says_it_is_not_complete(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(leave_out=("fw:sweep",))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(GATES[:-1], asked)
        account = closing(result)
        self.assertIn("VERIFICATION PASSED WITH GATES LEFT OUT", account)
        self.assertIn("NOT the complete verification passing", account)
        self.assertNotIn("COMPLETE VERIFICATION PASSED", result.stdout)
        self.assertIn("Gates left out: fw:sweep.", account)
        self.assertNotIn("fw:sweep (", account)

    def test_a_failure_with_a_gate_left_out_names_both(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification({"fw:test": 1}, leave_out=("fw:emulate", "fw:sweep"))
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(["fw:build", "fw:check", "fw:test", "fw:run"], asked)
        account = closing(result)
        self.assertIn("1 of the 4 gate(s) that ran failed: fw:test (exit status 1).", account)
        self.assertIn("Gates left out: fw:emulate, fw:sweep.", account)

    def test_a_name_that_is_not_a_declared_gate_is_refused_before_anything_runs(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(leave_out=("fw:swep",))
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("--leave-out names no declared gate: fw:swep", result.stderr)
        self.assertIn("fw:sweep", result.stderr)
        self.assertNotIn("PASSED", result.stdout)

    def test_one_unknown_name_among_known_ones_is_still_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(leave_out=("fw:sweep", "hw:verify"))
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("no declared gate: hw:verify ", result.stderr)

    def test_leaving_out_every_gate_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(leave_out=tuple(GATES))
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("leaves out every declared gate", result.stderr)

    def test_a_gate_declared_twice_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(gates=GATES + ["fw:test"])
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("declared more than once: fw:test", result.stderr)

    def test_a_gate_left_out_twice_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked = run_verification(leave_out=("fw:sweep", "fw:emulate", "fw:sweep"))
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("--leave-out names a gate more than once: fw:sweep", result.stderr)


class OnlyAGateLeftOutMayBePassedOn(unittest.TestCase):
    """The task hands its own command line on to the driver after the
    declaration. Those words are a different source from the declaration and
    are read apart from it: the task runner and the gates come from the
    Taskfile, and what is passed on can only leave a declared gate out. These
    run the Taskfile's own command, rendered as the task runner renders it, so
    a declaration that let passed-on words reach the driver's other options is
    caught here and not only a driver that did."""

    def run_declared(self, forwarded: list[str], statuses: dict[str, int] | None = None):
        (command,) = task_commands(read("Taskfile.yml"), "fw:verify")
        with tempfile.TemporaryDirectory() as directory:
            declared = FakeTaskRunner(directory, statuses)
            substitute = os.path.join(directory, "substitute")
            substituted = os.path.join(directory, "substitute.log")
            with open(substitute, "w", encoding="utf-8") as handle:
                handle.write(f'#!/bin/sh\necho "$1" >> "{substituted}"\nexit 0\n')
            os.chmod(substitute, os.stat(substitute).st_mode | stat.S_IEXEC)
            forwarded = [substitute if word == "SUBSTITUTE" else word for word in forwarded]
            rendered = (
                command.replace("{{.FW_DIR}}", os.path.join(REPOSITORY, "firmware"))
                .replace("{{.TASK_EXE}}", declared.path)
                .replace("{{.CLI_ARGS}}", shlex.join(forwarded))
            )
            self.assertNotIn("{{", rendered, "the declaration uses a variable this does not render")
            words = shlex.split(rendered)
            self.assertEqual("python3", words[0])
            result = subprocess.run(
                [sys.executable, *words[1:]], cwd=directory,
                capture_output=True, text=True, check=False, env=own_records(),
            )
            ran_substitute = os.path.exists(substituted)
            return result, declared.asked(), ran_substitute

    def test_a_task_runner_or_gate_passed_on_is_refused_and_nothing_runs(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        for forwarded in (
            ["--task", "SUBSTITUTE"],
            ["--task=SUBSTITUTE"],
            ["--leave-out", "fw:sweep", "--task", "SUBSTITUTE"],
            ["--gate", "fw:extra"],
            ["--gate", "fw:build"],
            ["--repo", "/"],
            ["--", "--task", "SUBSTITUTE"],
            ["--ta", "SUBSTITUTE"],
        ):
            with self.subTest(forwarded=forwarded):
                result, asked, ran_substitute = self.run_declared(forwarded)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertEqual([], asked)
                self.assertFalse(ran_substitute, "a task runner passed on was run")
                self.assertIn("only --leave-out GATE may follow the declaration", result.stderr)
                self.assertNotIn("PASSED", result.stdout)

    def test_a_gate_left_out_through_the_declaration_runs_the_rest(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked, _ = self.run_declared(["--leave-out", "fw:sweep"], {"fw:check": 1})
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertEqual([name for name in DECLARED if name != "fw:sweep"], asked)
        account = closing(result)
        self.assertIn("failed: fw:check (exit status 1).", account)
        self.assertIn("Gates left out: fw:sweep.", account)

    def test_nothing_passed_on_runs_every_declared_gate(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked, _ = self.run_declared([])
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(DECLARED, asked)
        self.assertIn("COMPLETE VERIFICATION PASSED", closing(result))

    def test_an_undeclared_name_left_out_through_the_declaration_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        result, asked, _ = self.run_declared(["--leave-out", "fw:swep"])
        self.assertEqual(2, result.returncode)
        self.assertEqual([], asked)
        self.assertIn("--leave-out names no declared gate: fw:swep", result.stderr)

    def test_an_invocation_with_no_end_to_its_declaration_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        # Without the separator nothing tells the declaration from what was
        # passed on, so the driver will not guess.
        with tempfile.TemporaryDirectory() as directory:
            runner = FakeTaskRunner(directory)
            result = subprocess.run(
                [sys.executable, os.path.join(TOOLS, "verify_gate.py"), "--task", runner.path,
                 "--gate", "fw:build", "--gate", "fw:test"],
                cwd=directory, capture_output=True, text=True, check=False, env=own_records(),
            )
            self.assertEqual(2, result.returncode)
            self.assertEqual([], runner.asked())
        self.assertIn("the declaration must end with '--'", result.stderr)


def read(path: str) -> str:
    with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
        return handle.read()


def one_run_limit_seconds(board_check_source: str) -> int:
    """KICAD_TIMEOUT_S as the board check assigns it at module level, read without importing it."""
    for node in ast.parse(board_check_source).body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "KICAD_TIMEOUT_S" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, int)
        ):
            return node.value.value
    raise AssertionError("board_check.py assigns no module-level integer KICAD_TIMEOUT_S")


HOSTED_JOB_CAP_MINUTES = 360


def budget_within_hosted_cap(nightly_text: str) -> bool:
    """Whether the gates job's timeout-minutes is at most what GitHub allows a hosted job."""
    budget, _ = workflow_declarations.find(nightly_text, "jobs", "gates", "timeout-minutes")
    return int(budget) <= HOSTED_JOB_CAP_MINUTES


def budget_meets_floor(nightly_text: str, board_check_source: str) -> bool:
    """Whether the gates job's timeout-minutes is at least the one-run limit in minutes plus 60."""
    budget, _ = workflow_declarations.find(nightly_text, "jobs", "gates", "timeout-minutes")
    return int(budget) >= one_run_limit_seconds(board_check_source) / 60 + 60


class TheTaskRunnerDeclaresTheCompleteVerification(unittest.TestCase):
    def setUp(self):
        self.taskfile = "\n".join(read(path) for path in ("Taskfile.yml", "taskfiles/firmware.yml", "taskfiles/hardware.yml"))

    def test_the_declaration_is_one_driver_call_over_every_gate_in_order(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        (command,) = task_commands(self.taskfile, "fw:verify")
        self.assertIn("tools/verify_gate.py", command)
        # What is passed on comes after the end of the declaration and nowhere
        # else, so it cannot reach the driver's other options.
        self.assertTrue(command.endswith(" -- {{.CLI_ARGS}}"), command)
        self.assertEqual(1, command.count("{{.CLI_ARGS}}"), command)
        self.assertEqual(DECLARED, declared_gates(self.taskfile))

    def test_every_declared_gate_is_a_task_that_always_runs_afresh(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        # A gate the task runner could judge up to date would hand back an
        # earlier run's verdict rather than run.
        lines = self.taskfile.splitlines()
        for name in declared_gates(self.taskfile):
            self.assertIn(f"  {name}:", lines, f"{name} is not a task")
            start = lines.index(f"  {name}:")
            body = []
            for line in lines[start + 1:]:
                if line.strip() and (len(line) - len(line.lstrip(" "))) <= 2:
                    break
                body.append(line)
            for key in ("sources:", "status:", "method:"):
                self.assertFalse(
                    any(line.strip().startswith(key) for line in body),
                    f"{name} declares {key} and could be skipped as up to date",
                )


class TheNightlyRunsTheSameDeclaration(unittest.TestCase):
    def setUp(self):
        self.nightly = read(".github/workflows/nightly-verify.yml")
        self.sweep = read(".github/workflows/mutation-sweep.yml")

    def test_the_nightly_runs_the_declaration_leaving_out_only_the_sweep_and_calls_the_shards(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        # The invocation is the last thing its step runs and nothing follows it
        # on its line, so the step's result is the declaration's result: an
        # `|| true`, a `; exit 0` or a later command would turn a failed gate
        # into a passed step.
        steps = [
            script for script in workflow_declarations.scripts(self.job_text("gates"))
            if any("fw:verify" in line for line in script)
        ]
        self.assertEqual(1, len(steps), steps)
        script = [line for line in steps[0] if line.strip()]
        self.assertEqual(1, sum("fw:verify" in line for line in script), script)
        invocation = re.fullmatch(r"task fw:verify --((?: --leave-out [\w:.-]+)+)", script[-1])
        self.assertIsNotNone(invocation, f"the step does not end on the bare invocation: {script[-1]!r}")
        left_out = invocation.group(1).split()[1::2]
        # The sweep has its own shards, and the printed case's tests their own job.
        self.assertEqual(["fw:sweep", "hw:case:test"], left_out)
        self.assertIn("fw:sweep", declared_gates(read("Taskfile.yml")))
        self.assertIn(
            "$/.github/workflows/mutation-sweep.yml", list(workflow_declarations.uses(self.nightly))
        )
        self.assertRegex(self.sweep, r"(?m)^  workflow_call:")
        self.assertRegex(self.sweep, r"(?m)^  workflow_dispatch:")

    def board_tools_step(self) -> str:
        """The gates job's steps that install the board tools, as text: from the first of them
        to the step that runs the verification."""
        job = self.job_text("gates")
        return job[job.index("      - name: Install KiCad"): job.index("      - name: Run the complete verification")]

    def minimum(self, source: str, name: str) -> tuple[int, int]:
        """A tool's minimum version, read from the board tooling's own source."""
        match = re.search(rf"(?m)^{name} = \((\d+), (\d+)\)", read(source))
        self.assertIsNotNone(match, f"{source} states no {name}")
        return int(match.group(1)), int(match.group(2))

    def pinned(self, name: str) -> str:
        match = re.search(rf'(?m)^\s+{name}: "([^"]+)"', self.job_text("gates"))
        self.assertIsNotNone(match, f"the gates job does not pin {name}")
        return match.group(1)

    def test_the_nightly_leaves_out_no_board_gate_so_the_declaration_runs_them_on_main(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        gates = declared_gates(read("Taskfile.yml"))
        self.assertEqual(["hw:frozen-passes", "hw:verify", "hw:test:round", "hw:case:test", "hw:history:all"],
                         [name for name in gates if name.startswith("hw:")])
        self.assertEqual(["hw:frozen-passes", "hw:verify", "hw:test:round", "hw:case:test"],
                         [name for name in gates if name.startswith("hw:") and name != "hw:history:all"])
        self.assertNotIn("hw:prove", gates)
        self.assertNotIn("hw:test", gates)
        (script,) = [
            [line for line in script if line.strip()]
            for script in workflow_declarations.scripts(self.job_text("gates"))
            if any("fw:verify" in line for line in script)
        ]
        # Only the sweep and the printed case's tests, which have jobs of their own, are left out, so every other
        # declared gate, the board gates among them, runs here.
        self.assertEqual(["fw:sweep", "hw:case:test"], re.findall(r"--leave-out (\S+)", " ".join(script)))
        self.assertNotIn("hw:verify", " ".join(script))
        self.assertNotIn("hw:test:round", " ".join(script))

    def test_the_nightly_leaves_out_nothing_that_checks_the_hosts_declared_reads(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        # The declaration holds the closure check, the nightly runs the declaration leaving
        # out the sweep alone, and the workflow files the closure's tree carries are the
        # ones the host tier's own tests read, so the check and the workflow agree.
        self.assertIn("fw:host-closure", declared_gates(read("Taskfile.yml")))
        (script,) = [
            [line for line in script if line.strip()]
            for script in workflow_declarations.scripts(self.job_text("gates"))
            if any("fw:verify" in line for line in script)
        ]
        self.assertEqual(["fw:sweep", "hw:case:test"], re.findall(r"--leave-out (\S+)", " ".join(script)))
        self.assertNotIn("host-closure", " ".join(script))
        # The host tier's tooling tests read the workflow declarations, this module among them, so a change to one
        # runs them in a round.
        inputs = unit_reads.inputs_of(REPOSITORY, "firmware/tools/tests/test_verify_gate.py")
        self.assertIn(".github/workflows/nightly-verify.yml", inputs)

    def test_the_complete_verification_runs_the_history_command_on_every_board_with_a_placement_section_and_the_round_does_not(self):
        # SOL-BOARD-HISTORY-CHECK-PASSES-ON-THE-MAIN-BOARD-AFTER-ITS-FOLDER-RENAME.C5: The complete verification that runs nightly against main runs the placement and critical routing history command in plain and in routed mode on every board whose tracked layout plan holds a placement section heading, today the main board, the heater wall board and the method proof, so a later commit that moves a board or breaks a record the command judges fails that run and is seen, and a board that adds such a plan joins without a further edit. The nightly job's checkout carries the repository's full history, so the command is not refused for a shallow clone there; when a run's clone is shallow the command refuses, naming the shallow clone, and the run does not read it as met. The build round's gate is stated not to run it, because the command refuses a board or plan that differs from the last commit and a working tree in a round may differ, in the places that state when the board check runs. Out of scope: the build round's gate.
        taskfile = read("Taskfile.yml") + "\n" + read("taskfiles/hardware.yml")
        self.assertIn("hw:history:all", declared_gates(taskfile))
        (command,) = task_commands(taskfile, "hw:history:all")
        self.assertRegex(command, r'board_history\.py"? --all')
        self.assertNotIn("--board", command)
        round_text = " ".join(task_commands(taskfile, "check:round"))
        self.assertNotIn("hw:history", round_text)
        lines = taskfile.splitlines()
        start = lines.index("  check:round:")
        description = next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))
        self.assertIn("The round never runs the placement and critical routing history command", description)
        self.assertIn("the nightly runs it (hw:history:all)", description)

    def test_the_gates_job_checks_out_the_whole_history_with_the_actions_commit_pin_kept(self):
        # SOL-BOARD-HISTORY-CHECK-PASSES-ON-THE-MAIN-BOARD-AFTER-ITS-FOLDER-RENAME.C5: The complete verification that runs nightly against main runs the placement and critical routing history command in plain and in routed mode on every board whose tracked layout plan holds a placement section heading, today the main board, the heater wall board and the method proof, so a later commit that moves a board or breaks a record the command judges fails that run and is seen, and a board that adds such a plan joins without a further edit. The nightly job's checkout carries the repository's full history, so the command is not refused for a shallow clone there; when a run's clone is shallow the command refuses, naming the shallow clone, and the run does not read it as met. The build round's gate is stated not to run it, because the command refuses a board or plan that differs from the last commit and a working tree in a round may differ, in the places that state when the board check runs. Out of scope: the build round's gate.
        job = self.job_text("gates")
        (checkout,) = re.findall(r"(?ms)^      - uses: actions/checkout@(\S+)(.*?)(?=^      - name:|\Z)", job)
        self.assertRegex(checkout[0], r"^[0-9a-f]{40}$", "the checkout is pinned to a commit")
        self.assertRegex(checkout[1], r"(?m)^          fetch-depth: 0\s*$")
        self.assertRegex(checkout[1], r"(?m)^          persist-credentials: false\s*$")

    def test_the_project_instructions_and_the_hardware_notes_say_the_nightly_runs_the_history_command_and_the_round_does_not(self):
        # SOL-BOARD-HISTORY-CHECK-PASSES-ON-THE-MAIN-BOARD-AFTER-ITS-FOLDER-RENAME.C5: The complete verification that runs nightly against main runs the placement and critical routing history command in plain and in routed mode on every board whose tracked layout plan holds a placement section heading, today the main board, the heater wall board and the method proof, so a later commit that moves a board or breaks a record the command judges fails that run and is seen, and a board that adds such a plan joins without a further edit. The nightly job's checkout carries the repository's full history, so the command is not refused for a shallow clone there; when a run's clone is shallow the command refuses, naming the shallow clone, and the run does not read it as met. The build round's gate is stated not to run it, because the command refuses a board or plan that differs from the last commit and a working tree in a round may differ, in the places that state when the board check runs. Out of scope: the build round's gate.
        text = read("CLAUDE.md")
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        self.assertIn("`hw:history:all`", nightly_part)
        self.assertIn("never runs `hw:history:all`", round_part)
        notes = read("hardware/README.md")
        section = notes[notes.index("## When the board check runs"): notes.index("## The locked-copper check")]
        self.assertIn("`task hw:history:all`", section)
        self.assertIn("The round does not run it", section)

    def test_the_hosted_runner_installs_the_board_tools_before_it_runs_the_verification(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        job = self.job_text("gates")
        names = re.findall(r"(?m)^      - name: (.*)$", job)
        verify = next(i for i, name in enumerate(names) if name.startswith("Run the complete verification"))
        for step in ("Install KiCad with its standard libraries, a monospaced font and the YAML reader", "Install the rasteriser"):
            self.assertIn(step, names)
            self.assertLess(names.index(step), verify, f"{step} comes after the verification runs")
        installing = self.board_tools_step()
        self.assertIn("kicad-cli version", installing)
        self.assertIn("resvg --version", installing)
        for script in workflow_declarations.scripts(installing):
            self.assertEqual("set -euo pipefail", script[0].strip())

    def test_kicad_comes_from_the_projects_own_archive_at_a_version_the_check_accepts_with_its_key_checked(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        archive, version = self.pinned("KICAD_PPA"), self.pinned("KICAD_VERSION")
        self.assertEqual("kicad/kicad-10.0-releases", archive)
        found = re.match(r"(\d+)\.(\d+)\.\d+~ubuntu24\.04\.\d+$", version)
        self.assertIsNotNone(found, f"the KiCad package version {version!r} is not one of the archive's for this runner")
        self.assertGreaterEqual((int(found.group(1)), int(found.group(2))), self.minimum("hardware/tools/board_check.py", "MIN_KICAD"))
        # The archive's key is a full fingerprint, compared with what is fetched before it is trusted,
        # and the package is named at that exact version.
        self.assertRegex(self.pinned("KICAD_PPA_KEY"), r"^[0-9A-F]{40}$")
        installing = re.sub(r"\\\n\s*", " ", self.board_tools_step())
        self.assertIn('[ "${found}" != "${KICAD_PPA_KEY}" ]', installing)
        self.assertIn("exit 1", installing)
        self.assertIn("signed-by=", installing)
        self.assertRegex(installing, r'apt-get install -y --no-install-recommends\s+"kicad=\$\{KICAD_VERSION\}"')
        self.assertLess(installing.index("KICAD_PPA_KEY}\" ]"), installing.index("apt-get install"))

    def install_step(self) -> str:
        """The KiCad install step alone, from its name line to the next step's."""
        job = self.job_text("gates")
        start = job.index("      - name: Install KiCad")
        return job[start: job.index("      - name:", start + 1)]

    def offer_check(self) -> str:
        """The install step's pre-install check of what the archive offers, as the script text it runs:
        the loop over the three packages that comes before the install command."""
        (script,) = [
            lines for lines in workflow_declarations.scripts(self.install_step())
            if any("apt-cache madison" in line for line in lines)
        ]
        first = next(i for i, line in enumerate(script) if line.startswith("for package in kicad kicad-symbols kicad-footprints; do"))
        last = next(i for i in range(first, len(script)) if script[i] == "done")
        self.assertLess(last, next(i for i, line in enumerate(script) if "apt-get install" in line))
        return "\n".join(["set -euo pipefail"] + script[first: last + 1]) + "\n"

    def run_offer_check(self, listings: dict[str, str], version: str = "10.0.8~ubuntu24.04.1"):
        """Run the check with a stand-in `apt-cache` that prints each package's given `madison` listing."""
        archive = "kicad/kicad-10.0-releases"
        with tempfile.TemporaryDirectory() as root:
            bin_dir = os.path.join(root, "bin")
            os.mkdir(bin_dir)
            for package, text in listings.items():
                with open(os.path.join(root, package), "w", encoding="utf-8") as handle:
                    handle.write(text)
            stand_in = os.path.join(bin_dir, "apt-cache")
            with open(stand_in, "w", encoding="utf-8") as handle:
                handle.write(
                    "#!/bin/sh\n"
                    f'[ "$1" = madison ] || {{ echo "unexpected apt-cache $*" >&2; exit 64; }}\n'
                    f'[ -f "{root}/$2" ] && cat "{root}/$2"\n'
                    "exit 0\n"
                )
            os.chmod(stand_in, os.stat(stand_in).st_mode | stat.S_IXUSR)
            env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"], KICAD_PPA=archive, KICAD_VERSION=version)
            return subprocess.run(["bash", "-c", self.offer_check()], env=env, capture_output=True, text=True, timeout=60)

    @staticmethod
    def madison(package: str, *rows: tuple[str, str]) -> str:
        """An `apt-cache madison` listing: padded name and version columns and the source, as apt prints them."""
        return "".join(f"{package:>16} | {version:<22} | {source} Packages\n" for version, source in rows)

    PPA = "https://ppa.launchpadcontent.net/kicad/kicad-10.0-releases/ubuntu noble/main amd64"
    UBUNTU = "http://archive.ubuntu.com/ubuntu noble/universe amd64"

    def test_the_kicad_install_step_has_a_time_limit_of_its_own_well_under_the_jobs_budget(self):
        # SOL-NIGHTLY-VERIFY-INSTALLS-THE-KICAD-THE-BOARD-CHECKS-ARE-PINNED-TO.C2: When the exact version the workflow names for kicad, kicad-symbols or kicad-footprints is not among the versions the archive offers, the install step exits non-zero within ten minutes and its message names the package, the version it wanted, the versions on offer and the archive, and the job is not left to its own time limit. The step carries a time limit of its own of at most fifteen minutes, well under the job's budget, so that a wait inside the step, from whatever cause, ends as a failure of that step and not as a cancelled job. A test pins the step's time limit and drives the step's check with stand-in package commands that report the version missing, present, and absent from an empty listing, in each case without network or KiCad. Out of scope: the job's time budget, the other tools the step installs, and finding why the run of 2026-11-23 waited two hours.
        limit = re.findall(r"(?m)^        timeout-minutes: (\d+)\s*$", self.install_step())
        self.assertEqual(1, len(limit), "the install step does not carry exactly one time limit of its own")
        budget, _ = workflow_declarations.find(self.nightly, "jobs", "gates", "timeout-minutes")
        self.assertLessEqual(int(limit[0]), 15)
        self.assertGreater(int(limit[0]), 0)
        self.assertLess(int(limit[0]), int(budget) / 4, "the step's limit is not well under the job's budget")

    def test_a_version_the_archive_does_not_offer_fails_the_check_naming_the_package_the_version_the_versions_on_offer_and_the_archive(self):
        # SOL-NIGHTLY-VERIFY-INSTALLS-THE-KICAD-THE-BOARD-CHECKS-ARE-PINNED-TO.C2: When the exact version the workflow names for kicad, kicad-symbols or kicad-footprints is not among the versions the archive offers, the install step exits non-zero within ten minutes and its message names the package, the version it wanted, the versions on offer and the archive, and the job is not left to its own time limit. The step carries a time limit of its own of at most fifteen minutes, well under the job's budget, so that a wait inside the step, from whatever cause, ends as a failure of that step and not as a cancelled job. A test pins the step's time limit and drives the step's check with stand-in package commands that report the version missing, present, and absent from an empty listing, in each case without network or KiCad. Out of scope: the job's time budget, the other tools the step installs, and finding why the run of 2026-11-23 waited two hours.
        wanted = "10.0.8~ubuntu24.04.1"
        offered = ("10.0.9~ubuntu24.04.1", self.PPA), ("10.0.6~ubuntu24.04.1", self.PPA)
        listings = {name: self.madison(name, *offered) for name in ("kicad", "kicad-symbols", "kicad-footprints")}
        result = self.run_offer_check(listings)
        self.assertNotEqual(0, result.returncode, result.stderr)
        for named in ("kicad", wanted, "10.0.9~ubuntu24.04.1", "10.0.6~ubuntu24.04.1", "kicad/kicad-10.0-releases"):
            self.assertIn(named, result.stderr)
        # Only the package that lacks the version is named as the failure, the first one checked that does.
        listings["kicad"] = self.madison("kicad", (wanted, self.PPA))
        listings["kicad-symbols"] = self.madison("kicad-symbols", (wanted, self.PPA))
        result = self.run_offer_check(listings)
        self.assertNotEqual(0, result.returncode)
        self.assertTrue(result.stderr.startswith(f"kicad-footprints {wanted} is not offered"), result.stderr)
        self.assertNotIn("kicad-symbols", result.stderr)

    def test_a_listing_with_the_version_only_from_another_archive_or_no_listing_at_all_fails_the_check(self):
        # SOL-NIGHTLY-VERIFY-INSTALLS-THE-KICAD-THE-BOARD-CHECKS-ARE-PINNED-TO.C2: When the exact version the workflow names for kicad, kicad-symbols or kicad-footprints is not among the versions the archive offers, the install step exits non-zero within ten minutes and its message names the package, the version it wanted, the versions on offer and the archive, and the job is not left to its own time limit. The step carries a time limit of its own of at most fifteen minutes, well under the job's budget, so that a wait inside the step, from whatever cause, ends as a failure of that step and not as a cancelled job. A test pins the step's time limit and drives the step's check with stand-in package commands that report the version missing, present, and absent from an empty listing, in each case without network or KiCad. Out of scope: the job's time budget, the other tools the step installs, and finding why the run of 2026-11-23 waited two hours.
        wanted = "10.0.8~ubuntu24.04.1"
        names = ("kicad", "kicad-symbols", "kicad-footprints")
        # The version is on offer, but from a different archive: the pin is held to the project's own.
        elsewhere = {name: self.madison(name, (wanted, self.UBUNTU)) for name in names}
        result = self.run_offer_check(elsewhere)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("kicad/kicad-10.0-releases", result.stderr)
        # An empty listing is the archive offering nothing: the message says so and the check still fails.
        empty = {name: "" for name in names}
        result = self.run_offer_check(empty)
        self.assertNotEqual(0, result.returncode)
        self.assertIn(f"kicad {wanted} is not offered by the archive kicad/kicad-10.0-releases", result.stderr)
        # A package apt knows nothing about prints nothing at all; that fails the same way.
        result = self.run_offer_check({})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("kicad", result.stderr)

    def test_a_version_the_archive_offers_passes_the_check_silently_among_other_versions(self):
        # SOL-NIGHTLY-VERIFY-INSTALLS-THE-KICAD-THE-BOARD-CHECKS-ARE-PINNED-TO.C2: When the exact version the workflow names for kicad, kicad-symbols or kicad-footprints is not among the versions the archive offers, the install step exits non-zero within ten minutes and its message names the package, the version it wanted, the versions on offer and the archive, and the job is not left to its own time limit. The step carries a time limit of its own of at most fifteen minutes, well under the job's budget, so that a wait inside the step, from whatever cause, ends as a failure of that step and not as a cancelled job. A test pins the step's time limit and drives the step's check with stand-in package commands that report the version missing, present, and absent from an empty listing, in each case without network or KiCad. Out of scope: the job's time budget, the other tools the step installs, and finding why the run of 2026-11-23 waited two hours.
        wanted = "10.0.8~ubuntu24.04.1"
        rows = ((wanted, self.PPA), ("8.0.4+dfsg-1build1", self.UBUNTU), ("10.0.8~ubuntu24.04.10", self.PPA))
        listings = {name: self.madison(name, *rows) for name in ("kicad", "kicad-symbols", "kicad-footprints")}
        result = self.run_offer_check(listings)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        # A version that merely contains the wanted one is not the wanted one.
        prefix = {name: self.madison(name, ("10.0.8~ubuntu24.04.10", self.PPA)) for name in listings}
        self.assertNotEqual(0, self.run_offer_check(prefix).returncode)

    def test_the_pinned_kicad_version_is_the_one_the_check_is_run_with_and_not_older_than_the_minimum(self):
        # SOL-NIGHTLY-VERIFY-INSTALLS-THE-KICAD-THE-BOARD-CHECKS-ARE-PINNED-TO.C1: A manual dispatch of the nightly workflow on the branch completes the KiCad install step, installs kicad, kicad-symbols and kicad-footprints at one exact version the archive offers, which is not older than the minimum the board check requires, and prints the version its command-line tool reports; a second dispatch installs the same version. Out of scope: the KiCad an author runs locally, and runners for other operating systems.
        # The run itself is the demonstration; what a file can hold is that the one
        # version the step names reaches the check, the install and the read-back.
        version = self.pinned("KICAD_VERSION")
        self.assertGreaterEqual(tuple(int(n) for n in version.split("~")[0].split(".")[:2]), self.minimum("hardware/tools/board_check.py", "MIN_KICAD"))
        step = self.install_step()
        self.assertEqual(1, len(re.findall(r"(?m)^\s+KICAD_VERSION: ", step)))
        self.assertNotRegex(re.sub(r"(?m)^\s+KICAD_VERSION: .*$", "", step), r"\d+\.\d+\.\d+~ubuntu")
        self.assertIn('[ "${installed}" != "${KICAD_VERSION}" ]', step)
        self.assertIn("kicad-cli version", step)

    def test_the_standard_libraries_are_named_at_the_kicad_pin_and_asserted_present_without_recommended_packages(self):
        # SOL-BOARD-GATES-PASS-ON-HOSTED-RUNNER.C1: The board design check, run by the nightly verification on a hosted Ubuntu runner with the KiCad that workflow installs, passes every design the repository tracks, including the review proof design, which today reports library-configuration violations there for the standard symbol and footprint libraries. The workflow installs whatever the check needs from a free, named source at a pinned version, so no library comes from state present only on the author's machine.
        installing = re.sub(r"\\\n\s*", " ", self.install_step())
        (install,) = re.findall(r"apt-get install ([^\n]*)", installing)
        # Recommended packages stay out, so the libraries are named rather than left to arrive with kicad.
        self.assertIn("--no-install-recommends", install.split())
        packages = [word for word in install.split() if word.startswith('"')]
        self.assertIn('"kicad=${KICAD_VERSION}"', packages)
        self.assertIn('"kicad-symbols=${KICAD_VERSION}"', packages)
        self.assertIn('"kicad-footprints=${KICAD_VERSION}"', packages)
        for package in packages:
            with self.subTest(package=package):
                self.assertRegex(package, r'^"[a-z0-9][a-z0-9.+-]*=\$\{[A-Z_]+_VERSION\}"$', "a package installed without a pin")
        # The three-dimensional model library and the metapackage that recommends it are not what the checks read.
        for name in ("kicad-packages3d", "kicad-libraries"):
            self.assertNotIn(name, install)
        # The pins are the archive's own packages at the version the archive publishes for this release.
        self.assertRegex(self.pinned("KICAD_VERSION"), r"^\d+\.\d+\.\d+~ubuntu24\.04\.\d+$")

    def test_a_runner_missing_the_standard_libraries_fails_provisioning_naming_what_is_missing(self):
        # SOL-BOARD-GATES-PASS-ON-HOSTED-RUNNER.C1: The board design check, run by the nightly verification on a hosted Ubuntu runner with the KiCad that workflow installs, passes every design the repository tracks, including the review proof design, which today reports library-configuration violations there for the standard symbol and footprint libraries. The workflow installs whatever the check needs from a free, named source at a pinned version, so no library comes from state present only on the author's machine.
        installing = re.sub(r"\\\n\s*", " ", self.board_tools_step())
        after = installing[installing.index("apt-get install"):]
        # Each package is read back at its pin, and the failure names the package and the version found.
        self.assertIn("dpkg-query -W -f='${Version}'", after)
        self.assertIn('[ "${installed}" != "${KICAD_VERSION}" ]', after)
        self.assertIn("for package in kicad kicad-symbols kicad-footprints; do", after)
        # Both library-table templates the board check reads are required to exist and be non-empty.
        self.assertIn("for table in sym-lib-table fp-lib-table; do", after)
        self.assertIn('[ ! -s "/usr/share/kicad/template/${table}" ]', after)
        self.assertGreaterEqual(after.count("exit 1"), 2)
        self.assertGreaterEqual(after.count(">&2"), 2)
        # Both assertions run before KiCad is first used, so a missing library is provisioning, not a board gate.
        self.assertLess(after.index('[ ! -s "/usr/share/kicad/template/${table}" ]'), after.index("kicad-cli version"))
        self.assertLess(after.index('[ "${installed}" != "${KICAD_VERSION}" ]'), after.index("kicad-cli version"))
        # The board check's own isolation still names only the libraries KiCad installs with itself.
        isolation = read("hardware/tools/board_check.py")
        self.assertIn("_TEMPLATE_DIR}}/{kind}-lib-table", isolation)

    def test_the_rasteriser_is_the_release_at_or_above_the_minimum_checked_against_its_digest(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        version = self.pinned("RESVG_VERSION")
        found = re.match(r"(\d+)\.(\d+)\.\d+$", version)
        self.assertIsNotNone(found, version)
        self.assertGreaterEqual((int(found.group(1)), int(found.group(2))), self.minimum("hardware/tools/board_views.py", "MIN_RESVG"))
        self.assertRegex(self.pinned("RESVG_SHA256"), r"^[0-9a-f]{64}$")
        installing = self.board_tools_step()
        self.assertIn("resvg-linux-x86_64.tar.gz", installing)
        self.assertIn('echo "${RESVG_SHA256}  /tmp/resvg.tar.gz" | sha256sum -c -', installing)
        # The digest is checked after the download and before the archive is unpacked.
        self.assertLess(installing.index("sha256sum -c -", installing.index("RESVG_SHA256}")), installing.index("tar -xzf /tmp/resvg.tar.gz"))

    def test_the_font_installed_is_one_the_layout_review_views_draw_with_and_the_yaml_reader_is_present(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        views = read("hardware/tools/board_views.py")
        family = re.search(r'(?m)^FONT_FAMILY = "([^"]+)"', views).group(1)
        # DejaVu Sans Mono ships in the distribution's fonts-dejavu-core package.
        self.assertIn("DejaVu Sans Mono", family)
        installing = re.sub(r"\\\n\s*", " ", self.board_tools_step())
        self.assertIn('"fonts-dejavu-core=${FONT_VERSION}"', installing)
        self.assertIn('"python3-yaml=${YAML_VERSION}"', installing)
        for name in ("FONT_VERSION", "YAML_VERSION"):
            self.assertRegex(self.pinned(name), r"^\d")
        floor = self.minimum("hardware/tools/board_check.py", "MIN_PYYAML")
        self.assertRegex(self.pinned("YAML_VERSION"), r"^\d+\.\d+")
        found = re.match(r"(\d+)\.(\d+)", self.pinned("YAML_VERSION"))
        self.assertGreaterEqual((int(found.group(1)), int(found.group(2))), floor)

    def test_the_board_tools_are_installed_from_named_sources_only(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C2: The nightly full verification runs the board check against main
        installing = self.board_tools_step()
        for url in re.findall(r"https?://[^\s\"')]+", installing):
            with self.subTest(url=url):
                self.assertRegex(url, r"^https://(keyserver\.ubuntu\.com|ppa\.launchpadcontent\.net|github\.com/(go-task/task|linebender/resvg)|sourceforge\.net/projects/ngspice|download\.blender\.org/release|nodejs\.org/dist)/")
        # No unpinned fetch piped into a shell.
        self.assertNotRegex(installing, r"\|\s*(sudo\s+)?(ba)?sh\b")

    def twin_step(self, name: str) -> str:
        """One of the gates job's steps that install the machine twin's tools, from its name line to the next step's."""
        job = self.job_text("gates")
        start = job.index(f"      - name: {name}")
        return job[start: job.index("      - name:", start + 1)]

    def test_the_twin_s_tools_are_installed_before_the_verification_and_handed_to_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        job = self.job_text("gates")
        names = re.findall(r"(?m)^      - name: (.*)$", job)
        verify = next(i for i, name in enumerate(names) if name.startswith("Run the complete verification"))
        for step in ("Install KiCad's three-dimensional model library for the twin", "Install Blender", "Install Node.js"):
            self.assertIn(step, names)
            self.assertLess(names.index(step), verify, f"{step} comes after the verification runs")
            for script in workflow_declarations.scripts(self.twin_step(step)):
                self.assertEqual("set -euo pipefail", script[0].strip())
        self.assertIn('echo "BLENDER=${blender}" >> "${GITHUB_ENV}"', self.twin_step("Install Blender"))
        self.assertIn('echo "NODE=${node}" >> "${GITHUB_ENV}"', self.twin_step("Install Node.js"))
        # The twin tasks read the program from the variable the step sets.
        taskfile = read("taskfiles/hardware.yml")
        self.assertIn('--blender "{{.BLENDER}}"', " ".join(task_commands(taskfile, "twin:build")))
        self.assertIn('--node "{{.NODE}}"', " ".join(task_commands(taskfile, "twin:test:viewer")))

    def test_blender_and_node_are_pinned_releases_checked_against_their_digests_and_read_back(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        for step, tool, minimum, archive, read_back in (
            ("Install Blender", "BLENDER", (5, 3), "blender.tar.xz", '[ "${installed}" != "Blender ${BLENDER_VERSION}" ]'),
            ("Install Node.js", "NODE", (24, 0), "node.tar.xz", '[ "${installed}" != "v${NODE_VERSION}" ]'),
        ):
            with self.subTest(tool=tool):
                text = self.twin_step(step)
                version = re.search(rf'(?m)^\s+{tool}_VERSION: "([^"]+)"', text).group(1)
                found = re.match(r"(\d+)\.(\d+)\.\d+$", version)
                self.assertIsNotNone(found, version)
                self.assertGreaterEqual((int(found.group(1)), int(found.group(2))), minimum)
                self.assertRegex(re.search(rf'(?m)^\s+{tool}_SHA256: "([^"]+)"', text).group(1), r"^[0-9a-f]{64}$")
                check = f'echo "${{{tool}_SHA256}}  ${{RUNNER_TEMP}}/{archive}" | sha256sum -c -'
                self.assertIn(check, text)
                # The digest is checked after the download and before the archive is unpacked.
                self.assertLess(text.index("curl -fsSL"), text.index(check))
                self.assertLess(text.index(check), text.index("tar -xJf"))
                self.assertIn(read_back, text)
                self.assertIn("exit 1", text)

    def test_the_twin_s_model_library_is_installed_at_the_kicad_pin_and_read_back(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        text = self.twin_step("Install KiCad's three-dimensional model library for the twin")
        self.assertEqual(self.pinned("KICAD_VERSION"), re.search(r'(?m)^\s+KICAD_VERSION: "([^"]+)"', text).group(1))
        self.assertIn('"kicad-packages3d=${KICAD_VERSION}"', text)
        self.assertIn("--no-install-recommends", text)
        self.assertIn("dpkg-query -W -f='${Version}' kicad-packages3d", text)
        self.assertIn('[ "${installed}" != "${KICAD_VERSION}" ]', text)
        self.assertRegex(text, r"(?m)^        timeout-minutes: \d+\s*$")

    def test_the_nightly_is_scheduled_and_dispatchable_and_never_cancels_a_run(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        self.assertRegex(self.nightly, r'(?m)^name: Nightly verification$')
        self.assertRegex(self.nightly, r"(?m)^  schedule:\n(?:\s*#.*\n)*    - cron: ")
        self.assertRegex(self.nightly, r"(?m)^  workflow_dispatch:")
        self.assertNotRegex(self.nightly, r"cancel-in-progress:\s*true")

    def night(self, run_id: str, event: str) -> dict[str, str]:
        """What a nightly run, and the sweep it calls, see: in a called
        workflow the run, the ref and the workflow's name are the caller's."""
        name, _ = workflow_declarations.find(self.nightly, "name")
        return {"github.workflow": name, "github.ref": "refs/heads/main",
                "github.run_id": run_id, "github.event_name": event}

    def held(self, context: dict[str, str]) -> list[tuple[str, bool]]:
        """Every concurrency group one night's run joins, its own and its sweep's."""
        return (workflow_declarations.concurrency(self.nightly, context)
                + workflow_declarations.concurrency(self.sweep, context))

    def test_no_night_waits_on_or_cancels_another_night_or_its_own_sweep(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        # Two runs sharing a group do not both run: the later one waits, and a
        # pending run is displaced by a newer one even when nothing cancels in
        # progress. So a night keeps its result only if no group it joins --
        # its own, or the called sweep's, which is evaluated in the caller's
        # context -- is one another night joins too, and none of them is
        # cancelled by a newer run.
        nights = [self.night("1001", "schedule"), self.night("1002", "schedule"),
                  self.night("1003", "workflow_dispatch")]
        groups = []
        for context in nights:
            held = self.held(context)
            self.assertTrue(held, "a night joins no concurrency group to check")
            names = [group for group, _ in held]
            with self.subTest(run=context["github.run_id"]):
                self.assertEqual(len(names), len(set(names)),
                                 f"the night and the sweep it calls share a group: {names}")
                for group, cancels in held:
                    self.assertFalse(cancels, f"a newer run cancels the group {group}")
            groups.append(set(names))
        for earlier, later in ((0, 1), (0, 2), (1, 2)):
            self.assertEqual(set(), groups[earlier] & groups[later],
                             "two nights join the same concurrency group")

    def test_no_gate_or_shard_in_the_night_can_fail_or_be_skipped_without_failing_it(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        # A job or step allowed to fail reports success when it fails, and one
        # with a condition can be skipped, which also reads as success. Neither
        # has a place in a run whose result is the night's verdict, in the
        # nightly or in the sweep it calls -- except the one decision the night
        # makes about itself: whether an unchanged main's earlier full pass is
        # carried. That decision job may fail without failing the night, because
        # a decision that could not be made is a night that runs, and the gates,
        # the host build and the sweep are skipped on one condition only, the
        # decision saying skip. The carry job runs on the opposite condition.
        for key, value in ((key, value) for _, key, value in workflow_declarations.entries(self.sweep)):
            with self.subTest(workflow="sweep", key=key):
                self.assertNotIn(key, ("continue-on-error", "if"), f"sweep declares {key}: {value}")
        self.assertEqual(
            ["decide", "carry", "gates", "case", "reads", "host-build-macos", "sweep"],
            workflow_declarations.keys(self.nightly, "jobs"),
        )
        self.assertEqual("true", workflow_declarations.find(self.nightly, "jobs", "decide", "continue-on-error")[0])
        ran_unless_skipped = "${{ !cancelled() && needs.decide.outputs.action != 'skip' }}"
        for job in ("gates", "case", "reads", "host-build-macos", "sweep"):
            with self.subTest(job=job):
                self.assertEqual(ran_unless_skipped, workflow_declarations.find(self.nightly, "jobs", job, "if")[0])
                needs = workflow_declarations.find(self.nightly, "jobs", job, "needs")[0]
                self.assertEqual("[decide, gates, case]" if job == "reads" else "decide", needs)
        self.assertEqual("${{ needs.decide.outputs.action == 'skip' }}",
                         workflow_declarations.find(self.nightly, "jobs", "carry", "if")[0])
        # The case job's steps that publish its durations carry one too. Five steps beside them carry a condition, each `not cancelled` so it runs whether
        # or not a gate failed and is never skipped: publishing the units' durations,
        # recording and publishing each unit's reads, and recording and publishing the test
        # identifiers, which a run started by hand against a branch writes and any other run
        # says it has no base for.
        declared = [(key, value) for _, key, value in workflow_declarations.entries(self.nightly)
                    if key in ("continue-on-error", "if")]
        self.assertEqual(
            [("continue-on-error", "true"), ("if", "${{ needs.decide.outputs.action == 'skip' }}"),
             ("if", ran_unless_skipped)] + [("if", "${{ !cancelled() }}")] * 5
            + [("if", ran_unless_skipped)] + [("if", "${{ !cancelled() }}")] * 4
            + [("if", ran_unless_skipped)] * 3,
            declared,
        )
        gates = self.job_text("gates")
        conditional = gates[gates.index("if: ${{ !cancelled() }}") - 200:gates.index("if: ${{ !cancelled() }}") + 200]
        self.assertIn("- name: Publish each unit's measured duration", conditional)
        self.assertIn("uses: actions/upload-artifact@", conditional)
        self.assertEqual(5, gates.count("if: ${{ !cancelled() }}"))
        # Each observing job reads its own units' reads where its build output is and publishes the record; the
        # job that merges the records publishes the one record, under the name the readers look up.
        self.assertIn("round_replay.py reads --observations", gates)
        self.assertIn("name: unit-reads-gates", gates)
        self.assertNotIn("name: unit-reads\n", gates)
        case = self.job_text("case")
        self.assertIn("round_replay.py reads --observations", case)
        self.assertIn("name: case-reads-${{ matrix.group }}", case)
        reads = self.job_text("reads")
        self.assertIn("name: unit-reads-gates", reads)
        self.assertIn("pattern: case-reads-*", reads)
        self.assertIn("round_replay.py reads --merge records/gates/unit-reads-gates.json records/case/*/case-reads.json", reads)
        self.assertNotIn("--observations", reads)
        self.assertIn("name: unit-reads\n", reads)
        self.assertEqual(2, reads.count("actions/download-artifact@"))
        self.assertEqual(1, reads.count("actions/upload-artifact@"))
        self.assertIn("- name: Record the test identifiers before and after the branch", gates)
        self.assertIn("suite_identifiers.py record --base", gates)
        self.assertIn("name: test-identifiers", gates)

    def with_gates_budget(self, minutes: int) -> str:
        """The nightly with only the gates job's timeout-minutes changed."""
        job = self.job_text("gates")
        changed = re.sub(r"(?m)^(    timeout-minutes: )\d+", lambda m: f"{m.group(1)}{minutes}", job, count=1)
        self.assertNotEqual(job, changed)
        return self.nightly.replace(job, changed, 1)

    def job_text(self, name: str) -> str:
        """One job's lines of the nightly, from its key to the next job's."""
        match = re.search(rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", self.nightly)
        self.assertIsNotNone(match, f"the nightly declares no job {name}")
        return match.group(1)

    def test_the_nightly_builds_the_host_tier_on_a_linux_host_and_a_macos_arm64_host(self):
        # SOL-PLANT-FIXTURES-BUILD-CLEAN-UNDER-GCC.C2: A verification run builds the host tier with each supported host's default compiler
        # Which compiler a job builds with is which host it runs on, so the
        # hosts are what has to be right: Ubuntu for GCC and an arm64 macOS
        # image for Apple clang. A floating label, or an Intel image, would
        # change which compiler the job builds with without a line changing.
        gates, _ = workflow_declarations.find(self.nightly, "jobs", "gates", "runs-on")
        self.assertRegex(gates, r"ubuntu-\d+\.\d+$")
        macos, _ = workflow_declarations.find(self.nightly, "jobs", "host-build-macos", "runs-on")
        match = re.fullmatch(r"macos-(\d+)", macos)
        self.assertIsNotNone(match, f"the macOS job's runner is not a fixed, plain image: {macos!r}")
        self.assertGreaterEqual(int(match.group(1)), 14, "the first macOS image on arm64 is 14")

    def test_the_gates_job_budget_outlasts_the_board_checks_one_run_limit_by_an_hour(self):
        # SOL-NIGHTLY-VERIFY-JOB-BUDGET-FITS-THE-BOARD-CHECK-RUN-LIMIT.C1: The timeout-minutes of the gates job in .github/workflows/nightly-verify.yml is at least the board check's one-run limit, KICAD_TIMEOUT_S in hardware/tools/board_check.py, divided by 60 and raised by 60, so a hung KiCad run reaches its own limit and fails the design before the job is cancelled. The other jobs' budgets and the figure of the one-run limit are out of scope.
        # SOL-NIGHTLY-VERIFY-JOB-BUDGET-FITS-THE-BOARD-CHECK-RUN-LIMIT.C3: A test reads the gates job's timeout-minutes from the workflow file and the one-run limit from the board check, without KiCad, and fails both when the limit is raised without the budget and when the budget is lowered below the floor. Timing a real KiCad run is out of scope.
        # The test reads both figures from the files and does not import the
        # board check, which this module may not. It also shows itself able to
        # fail: the same texts with the limit raised and the budget unchanged,
        # and with the budget lowered below the floor, must not meet it.
        board_check = read("hardware/tools/board_check.py")
        limit = one_run_limit_seconds(board_check)
        self.assertGreater(limit, 0)
        self.assertTrue(
            budget_meets_floor(self.nightly, board_check),
            "the gates job's timeout-minutes is below the one-run limit in minutes plus 60",
        )
        raised = re.sub(
            r"(?m)^(KICAD_TIMEOUT_S = )\d+", lambda m: f"{m.group(1)}21600", board_check, count=1
        )
        self.assertEqual(21600, one_run_limit_seconds(raised))
        self.assertFalse(
            budget_meets_floor(self.nightly, raised),
            "raising the one-run limit to 21600 s with the budget unchanged must fail the floor",
        )
        lowered = self.with_gates_budget(limit // 60 + 59)
        self.assertFalse(
            budget_meets_floor(lowered, board_check),
            "a budget one minute under the floor must fail it",
        )
        at_floor = self.with_gates_budget(limit // 60 + 60)
        self.assertTrue(budget_meets_floor(at_floor, board_check), "the floor itself is met")

    def test_the_gates_job_budget_stays_within_the_hosted_job_cap(self):
        # SOL-NIGHTLY-GATES-BUDGET-COVERS-A-SLOW-HOSTED-RUNNER.C1: The gates job's budget covers the slowest measured hosted run with margin and stays under the hosted-job cap
        self.assertTrue(
            budget_within_hosted_cap(self.nightly),
            "the gates job's timeout-minutes is above the 360 minutes a hosted job may run",
        )
        self.assertFalse(
            budget_within_hosted_cap(self.with_gates_budget(361)),
            "a budget of 361 minutes must fail the cap",
        )
        self.assertTrue(
            budget_within_hosted_cap(self.with_gates_budget(360)), "the cap itself is met"
        )

    def test_the_macos_job_ends_on_the_bare_build_task_that_builds_every_host_environment(self):
        # SOL-PLANT-FIXTURES-BUILD-CLEAN-UNDER-GCC.C2: A verification run builds the host tier with each supported host's default compiler
        # The step's result is the build task's result: nothing follows the
        # invocation on its line or after it. And the task is the declaration
        # of the host builds, so an environment added later is built here
        # without a line here changing.
        scripts = [
            [line for line in script if line.strip()]
            for script in workflow_declarations.scripts(self.job_text("host-build-macos"))
            if any("fw:build" in line for line in script)
        ]
        self.assertEqual(1, len(scripts), scripts)
        self.assertEqual("task fw:build", scripts[0][-1])
        self.assertEqual(1, sum("fw:build" in line for line in scripts[0]))
        built = {
            name
            for line in task_commands(read("taskfiles/firmware.yml"), "fw:build")
            for name in re.findall(r"run -e (\w+)", line)
        }
        environments = build_environments.load(FIRMWARE)
        host = {e.name for e in build_environments.artefact_environments(environments)}
        machine = {e.name for e in build_environments.machine_environments(environments)}
        self.assertTrue(host)
        self.assertEqual(host | machine, built)

    def test_neither_host_job_selects_a_compiler_or_installs_one(self):
        # SOL-PLANT-FIXTURES-BUILD-CLEAN-UNDER-GCC.C2: A verification run builds the host tier with each supported host's default compiler
        # Each job builds with what its host defaults to. A compiler injected
        # through a setting, or installed beside the default, would be a
        # compiler a contributor on that platform does not run.
        # An install is read as one command whatever lines it is written over,
        # and it is a compiler installed that is refused: the gates job also
        # installs the board tools, which are not compilers.
        selecting = re.compile(
            r"\b(CC|CXX|CFLAGS|CPPFLAGS|DEVELOPER_DIR|PLATFORMIO_BUILD_FLAGS|PLATFORMIO_BUILD_SRC_FLAGS)\b"
            r"|apt(-get)? +install\b[^\n]*\b(gcc|g\+\+|clang|llvm|build-essential|cc|c\+\+|binutils)\b"
            r"|brew +install|update-alternatives|xcode-select|--toolchain"
        )
        for job in ("gates", "host-build-macos"):
            text = re.sub(r"\\\n\s*", " ", "\n".join(
                line for line in self.job_text(job).splitlines() if not line.lstrip().startswith("#")
            ))
            with self.subTest(job=job):
                self.assertTrue(text.strip())
                self.assertIsNone(selecting.search(text), selecting.search(text))
        # The pattern would pass a job selecting a compiler if it never matched.
        self.assertIsNotNone(selecting.search("export CC=clang"))
        self.assertIsNotNone(selecting.search("sudo apt-get install -y clang"))
        self.assertIsNotNone(selecting.search(re.sub(r"\\\n\s*", " ", "sudo apt-get install -y \\\n  clang")))
        self.assertIsNone(selecting.search("sudo apt-get install -y --no-install-recommends kicad"))

    def test_the_macos_job_pins_its_tools_as_the_linux_job_does_with_its_own_digest(self):
        # SOL-PLANT-FIXTURES-BUILD-CLEAN-UNDER-GCC.C2: A verification run builds the host tier with each supported host's default compiler
        def declared(job: str, name: str) -> str:
            match = re.search(rf'(?m)^\s+{name}: "([^"]+)"', self.job_text(job))
            self.assertIsNotNone(match, f"{job} does not pin {name}")
            return match.group(1)

        linux_digest = declared("gates", "TASK_SHA256")
        macos_digest = declared("host-build-macos", "TASK_SHA256")
        self.assertRegex(macos_digest, r"[0-9a-f]{64}")
        # An archive for one platform checked against another's digest would
        # fail every night, so the two must be told apart.
        self.assertNotEqual(linux_digest, macos_digest)
        for name in ("TASK_VERSION", "PLATFORMIO_VERSION"):
            self.assertEqual(declared("gates", name), declared("host-build-macos", name))
        job = self.job_text("host-build-macos")
        self.assertIn("task_darwin_arm64.tar.gz", job)
        self.assertNotIn("task_linux", job)
        self.assertIn('shasum -a 256 -c -', job)
        for script in workflow_declarations.scripts(job):
            self.assertEqual("set -euo pipefail", script[0].strip())

    def test_the_header_and_the_firmware_documentation_say_which_compiler_each_job_builds_with(self):
        # SOL-PLANT-FIXTURES-BUILD-CLEAN-UNDER-GCC.C2: A verification run builds the host tier with each supported host's default compiler
        header = re.sub(r"\s*\n#\s*", " ", self.nightly.split("\nname:", 1)[0])
        self.assertRegex(header, r"(?s)Ubuntu.*GCC")
        self.assertRegex(header, r"(?s)macOS.*Apple\s+clang")
        readme = read("firmware/README.md")
        readme = re.sub(r"\s+", " ", readme)
        self.assertRegex(readme, r"nightly.{0,600}GCC.{0,600}Apple clang|nightly.{0,600}Apple clang.{0,600}GCC")

    def test_a_step_in_a_form_the_workflow_reader_cannot_read_is_refused(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        # Each check over the workflows reads them through one reader; a step
        # written in a form it skipped would carry an unpinned action or a
        # condition past every check at once.
        for declared in (
            "jobs:\n  a:\n    steps:\n      - {uses: actions/checkout@v4}\n",
            'jobs:\n  a:\n    steps:\n      - "uses": actions/checkout@v4\n',
            "jobs:\n  a: {continue-on-error: true}\n",
        ):
            with self.subTest(declared=declared):
                with self.assertRaises(ValueError):
                    list(workflow_declarations.entries(declared))

    def test_every_action_is_pinned_to_a_full_commit_and_permissions_are_read_only(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        for text in (self.nightly, self.sweep):
            for used in workflow_declarations.uses(text):
                with self.subTest(used=used):
                    self.assertIsNone(workflow_declarations.unpinned(used))
            # Every grant, at the top and on every job, is read access to the
            # contents and nothing else; a one-line grant such as write-all
            # reads as the broad grant it is.
            workflow_declarations.find(text, "permissions")
            grants = workflow_declarations.permissions(text)
            self.assertTrue(grants)
            if text is self.nightly:
                # The one addition: the decision job lists the workflow's own
                # earlier runs and their jobs, and no other job grants anything.
                # A grant's trailing comment says why it is there; it is not the access.
                self.assertEqual({("contents", "read"), ("actions", "read")},
                                 {(scope, access.split(" #")[0]) for scope, access in grants})
                _, decide = workflow_declarations.find(text, "jobs", "decide", "permissions")
                self.assertEqual([("contents", "read"), ("actions", "read")],
                                 [(key, value.split(" #")[0]) for _, key, value in decide])
                self.assertEqual([("contents", "read")],
                                 [(key, value) for _, key, value in workflow_declarations.find(text, "permissions")[1]])
            else:
                self.assertEqual({("contents", "read")}, set(grants))

    def test_a_broad_or_writing_grant_anywhere_is_seen(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C2: A scheduled workflow runs the daily verification against main on hosted runners
        top = "permissions:\n  contents: read\njobs:\n  a:\n    runs-on: x\n"
        for job_grant, seen in (
            ("    permissions: write-all\n", ("*", "write-all")),
            ("    permissions:\n      contents: write\n", ("contents", "write")),
            ("    permissions:\n      id-token: write\n", ("id-token", "write")),
        ):
            with self.subTest(job_grant=job_grant):
                self.assertIn(seen, workflow_declarations.permissions(top + job_grant))


class TheVerificationNeedsOnlyTheStandardLibrary(unittest.TestCase):
    """The host tier discovers these tests and the nightly runs the driver, so a
    third-party import in either fails it on a machine that lacks it."""

    def test_the_driver_and_its_tests_import_only_the_standard_library(self):
        # SOL-VERIFY-NIGHTLY-FULL-ON-MAIN.C1: The daily verification runs every gate to completion and reports every failure
        local = (
            "__future__", "build_environments", "unit_reads", "task_gate", "round_gate_fixtures",
            "workflow_declarations", "unit_observe", "unit_reads_check",
        )
        for path in (
            os.path.join(TOOLS, "verify_gate.py"), os.path.join(TOOLS, "task_gate.py"),
            os.path.abspath(__file__), os.path.abspath(workflow_declarations.__file__),
        ):
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    imported.add(node.module.split(".")[0])
            foreign = sorted(
                name for name in imported
                if name not in sys.stdlib_module_names and name not in local
            )
            with self.subTest(path=os.path.basename(path)):
                self.assertTrue(imported)
                self.assertEqual([], foreign)


if __name__ == "__main__":
    unittest.main()
