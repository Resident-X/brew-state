#!/usr/bin/env python3
"""The documents and the task definitions that describe the build round's gate say what the gate does.

Each case reads the project instructions, the hardware and firmware notes or the
Taskfile and holds what they say to the gate's declarations; none drives the gate
against a synthetic repository.
"""

import os
import re
import unittest

import round_gate_fixtures  # noqa: F401  -- puts the tools folder on the path
from round_gate_fixtures import (  # noqa: E402
    BOARD, BOARD_READS, CIRCUIT_PROOF, FROZEN, HISTORY, SIGNAL_STUDY, SWEEP, TWIN,
    declared_gates, task_commands,
)

import round_gate  # noqa: E402

TOOLS = round_gate_fixtures.TOOLS
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))


UNIT_READS = {
    "paths": ["CLAUDE.md", "Taskfile.yml", ".github/workflows/nightly-verify.yml", "firmware/README.md", "firmware/emulation/README.md", "hardware/README.md", "hardware/tools/tests/board_kicad_fixtures.py"],
    "tools": ["python"],
}


class TheTaskRunnerDeclaresTheTwinTier(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            self.taskfile = handle.read()
        (command,) = task_commands(self.taskfile, "check:round")
        self.round = command.split()
        self.verify = declared_gates(self.taskfile)

    def description(self, name: str) -> str:
        lines = self.taskfile.splitlines()
        start = lines.index(f"  {name}:")
        return next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))

    def test_the_round_hands_over_each_twin_unit_and_the_nightly_declares_them_unconditionally(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        for unit, name in zip(round_gate.TWIN_UNITS, TWIN):
            option = f"--twin-{unit.key}"
            self.assertEqual([name], [self.round[i + 1] for i, word in enumerate(self.round) if word == option])
        # The nightly declares the same three, in the round's order, after the board gates and before the sweep.
        self.assertEqual(TWIN, [name for name in self.verify if name.startswith("twin:")])
        self.assertEqual(self.verify.index(BOARD[-1]) + 1, self.verify.index(TWIN[0]))
        self.assertEqual(self.verify.index(TWIN[-1]) + 1, self.verify.index(SWEEP))
        # The build and the export are run on demand, by neither gate.
        for name in ("twin:boards", "twin:build"):
            self.assertNotIn(name, self.round + self.verify)

    def test_every_twin_task_runs_its_own_command_and_names_its_tools_and_minimum_versions(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        for name, command, needs in (
            ("twin:boards", 'twin/model/export_boards.py --root . --kicad-cli "{{.KICAD_CLI}}"', ("KiCad 10.0 or newer",)),
            ("twin:build", 'twin/model/build.py --blender "{{.BLENDER}}"', ("Blender 5.3 or newer",)),
            ("twin:test:model", "run_tool_tests.py --tests twin/model/tests", ("Blender 5.3 or newer", "KiCad 10.0 or newer")),
            ("twin:test:viewer", 'twin/web/test/run.py --node "{{.NODE}}"', ("Node.js 24 or newer",)),
            ("twin:test:bridge", "run_tool_tests.py --tests twin/bridge", ("PlatformIO",)),
        ):
            with self.subTest(task=name):
                (line,) = task_commands(self.taskfile, name)
                self.assertIn(command, line)
                description = self.description(name)
                self.assertIn("Needs", description)
                for words in needs:
                    self.assertIn(words, description)
        for name in ("twin:test:model", "twin:test:viewer", "twin:test:bridge", "twin:boards", "twin:build"):
            self.assertIn("CANNOT RUN", self.description(name))
        self.assertRegex(self.taskfile, r"(?m)^  BLENDER: '\{\{\.BLENDER \| default \"blender\"\}\}'$")
        self.assertRegex(self.taskfile, r"(?m)^  NODE: '\{\{\.NODE \| default \"node\"\}\}'$")

    def test_the_round_s_description_says_when_each_twin_unit_runs(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        description = self.description("check:round")
        for words in ("twin tier", "twin:test:model", "twin:test:viewer", "twin:test:bridge",
                      "needs no Blender, KiCad or Node.js", "stops the round naming the tool"):
            self.assertIn(words, description)
        self.assertIn("twin:test:model", self.description("fw:verify"))


class TheDocumentsStateTheTwinTierAndItsTools(unittest.TestCase):
    def read(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return " ".join(handle.read().split())

    def test_the_project_instructions_name_the_twin_units_their_reads_and_the_nightly(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        text = self.read("CLAUDE.md")
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        for words in ("`twin:test:model`", "`twin:test:viewer`", "`twin:test:bridge`", "`TWIN_MODEL_READS`",
                      "`TWIN_VIEWER_READS`", "`TWIN_BRIDGE_READS`", "Blender 5.3", "Node 24", "KiCad 10.0"):
            self.assertIn(words, round_part)
        for name in ("`twin:test:model`", "`twin:test:viewer`", "`twin:test:bridge`"):
            self.assertIn(name, nightly_part)

    def test_the_hardware_notes_list_the_twin_s_tools_at_their_minimum_versions(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        text = self.read("hardware/README.md")
        needs = text[text.index("## What you need"): text.index("## The commands")]
        rows = [row for row in needs.split(" |---|---|---| ")[1].split(" | ") ]
        for tool, minimum in (("Blender, for the machine twin", "Blender 5.3"), ("Node.js, for the machine twin", "Node.js 24")):
            index = next(i for i, cell in enumerate(rows) if cell.startswith(f"| {tool}") or cell.startswith(tool))
            self.assertEqual(minimum, rows[index + 1])
        self.assertIn("`kicad-packages3d`", needs)


class TheTaskRunnerDeclaresTheRound(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        self.round = task_commands(taskfile, "check:round")
        self.verify = declared_gates(taskfile)

    def round_arguments(self) -> list[str]:
        (command,) = self.round
        return command.split()

    def tasks_given(self, option: str) -> list[str]:
        arguments = self.round_arguments()
        return [arguments[i + 1] for i, word in enumerate(arguments) if word == option]

    def test_the_round_hands_over_every_host_task_the_complete_verification_runs(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C1: The round gate runs the host tier and the emulation tier only for changes each exercises
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        self.assertIn("tools/round_gate.py", " ".join(self.round_arguments()))
        self.assertEqual(
            [
                name for name in self.verify
                if name not in ("fw:host-closure", "docs:check", "fw:emulate", "fw:sweep", CIRCUIT_PROOF, SIGNAL_STUDY, HISTORY,
                                "fw:unit-reads")
                + (FROZEN,) + tuple(BOARD) + tuple(TWIN)
            ],
            self.tasks_given("--host"),
        )
        self.assertEqual(["fw:emulate"], self.tasks_given("--emulation"))

    def test_the_round_hands_over_the_board_gates_the_complete_verification_declares(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C6: The complete verification's declaration lists hw:frozen-passes beside the other board gates, so the nightly runs it, and the round gate's test of the board tasks it is handed shows them equal to the declaration's board gates less the history command's, the frozen-pass check included and handed first. Out of scope: the nightly's other gates.
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C1: The build round runs the board check when the branch changes a board design, anything it reads, or the check
        # The same two tasks, in the same order, and the tooling tests are the
        # ones without the seeded-fault proof, which neither hands over.
        self.assertEqual([FROZEN] + BOARD, self.tasks_given("--board"))
        # The history gate is the nightly's alone: the round never hands it over.
        self.assertEqual([name for name in self.verify if name.startswith("hw:") and name != HISTORY],
                         self.tasks_given("--board"))
        self.assertNotIn(HISTORY, self.round_arguments())
        self.assertNotIn(CIRCUIT_PROOF, self.round_arguments())
        self.assertNotIn(SIGNAL_STUDY, self.round_arguments())
        self.assertEqual([BOARD_READS], self.tasks_given("--board-reads"))
        self.assertNotIn("hw:prove", self.round_arguments() + self.verify)
        self.assertNotIn("hw:test", self.round_arguments() + self.verify)
        self.assertEqual(self.verify.index("fw:emulate") + 1, self.verify.index(FROZEN))
        # The twin tier's units come between the board gates and the sweep, as in the round.
        self.assertEqual(self.verify.index(SWEEP) - 1 - len(TWIN), self.verify.index(BOARD[-1]))
        self.assertNotIn(BOARD_READS, self.verify)

    def test_the_task_descriptions_say_when_the_board_tier_runs(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes say when the board check runs
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()

        def description(name: str) -> str:
            start = lines.index(f"  {name}:")
            return next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))

        round_description = description("check:round")
        for words in (
            "board tier (hw:verify", "hw:test:round", "tracked KiCad file anywhere", "hardware tree",
            "this task definition file", "judged on the changed paths alone",
            "a KiCad design file git does not track fails the round naming it",
            "a missing or too-old tool stops the round naming it rather than skipping the tier",
        ):
            self.assertIn(words, round_description)
        verify_description = description("fw:verify")
        for words in ("every board design", "without those that run the seeded-fault proof", "stays on demand"):
            self.assertIn(words, verify_description)
        self.assertIn("on demand", description("hw:prove"))
        self.assertIn("hw:test:round", description("hw:test"))

    def test_the_frozen_pass_task_the_round_knows_by_name_is_the_one_declared_and_it_runs_the_frozen_mode(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C6: The complete verification's declaration lists hw:frozen-passes beside the other board gates, so the nightly runs it, and the round gate's test of the board tasks it is handed shows them equal to the declaration's board gates less the history command's, the frozen-pass check included and handed first. Out of scope: the nightly's other gates.
        # The gate picks the check out of the board tasks by name, so a rename in either place would leave it run as
        # a KiCad unit under the board tier's reads.
        self.assertEqual(FROZEN, round_gate.FROZEN_PASS_TASK)
        self.assertEqual(FROZEN, self.tasks_given("--board")[0])
        self.assertIn(FROZEN, self.verify)
        self.assertNotIn("hw:history", FROZEN)
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            (command,) = task_commands(handle.read(), FROZEN)
        self.assertRegex(command, r'board_history\.py"? --frozen\b')
        self.assertNotIn("kicad", command.lower())

    def test_the_round_hands_over_the_sweep_only_as_its_sweep_step(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # The sweep reaches the round only as the gate's sweep step, which
        # always restricts it, and never as a tier run as it stands.
        self.assertEqual([SWEEP], self.tasks_given("--sweep"))
        self.assertNotIn(SWEEP, self.tasks_given("--host") + self.tasks_given("--emulation"))
        self.assertNotIn("mull_sweep", " ".join(self.round_arguments()))

    def test_the_task_descriptions_say_the_round_runs_the_changed_lines_sweep_and_never_the_full(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()

        def description(name: str) -> str:
            start = lines.index(f"  {name}:")
            return next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))

        round_description = description("check:round")
        self.assertIn("changed-lines mutation sweep", round_description)
        self.assertIn("never the full one", round_description)
        sweep_description = description("fw:sweep")
        self.assertIn("restricted to the lines the branch changes", sweep_description)
        self.assertNotIn("never part of a build round", sweep_description)

    def test_the_complete_verification_keeps_its_declaration_of_every_gate(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C6: The complete verification's declaration lists hw:frozen-passes beside the other board gates, so the nightly runs it, and the round gate's test of the board tasks it is handed shows them equal to the declaration's board gates less the history command's, the frozen-pass check included and handed first. Out of scope: the nightly's other gates.
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C1: The round gate runs the host tier and the emulation tier only for changes each exercises
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        self.assertEqual(
            [
                "fw:build", "fw:check", "fw:test", "fw:run", "fw:host-closure", "docs:check",
                "fw:emulate", "hw:frozen-passes", "hw:verify", "hw:test:round", "twin:test:model", "twin:test:viewer",
                "twin:test:bridge", "fw:sweep", "sim:circuit-proof", "sim:signal-study", "hw:history:all",
                "fw:unit-reads",
            ],
            self.verify,
        )

    def test_the_complete_verification_runs_the_host_closure_and_the_round_does_not(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        self.assertIn("fw:host-closure", self.verify)
        self.assertNotIn("host-closure", " ".join(self.round_arguments()))
        self.assertNotIn("host_closure", " ".join(self.round_arguments()))
        (command,) = task_commands(taskfile, "fw:host-closure")
        words = command.split()
        self.assertIn("tools/host_closure.py", command)
        # It is handed the very tasks the round hands the host tier, and no paths:
        # those are the union of the inputs the units of those tasks declare.
        self.assertEqual(self.tasks_given("--host"), [words[i + 1] for i, word in enumerate(words) if word == "--host"])
        self.assertNotIn("--path", words)

    def test_the_task_descriptions_say_the_round_runs_the_host_tier_only_for_what_it_reads(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C3: The project's instructions and the firmware documentation name the round gate as the build round's verification
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()

        def description(name: str) -> str:
            start = lines.index(f"  {name}:")
            return next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))

        round_description = description("check:round")
        self.assertIn("only when the branch changes a path the host tier reads", round_description)
        self.assertIn("runs the host tier and emulation anyway when it cannot tell what changed", round_description)
        self.assertNotIn("every time", round_description)
        self.assertIn("never of the build round", description("fw:host-closure"))
        self.assertIn("select no tracked file", description("fw:host-closure"))


class TheDocumentsSayWhenTheBoardCheckRuns(unittest.TestCase):
    """The project instructions, the hardware notes and the firmware documentation each
    state the board check's cadences, so a reader of any of them is not left to find the
    gate's code to learn them."""

    #: What each document must say, as patterns over its text with whitespace collapsed.
    EVERY_DOCUMENT = (
        ("the check runs in the round", r"board (tier|check)"),
        ("for a board design", r"board design"),
        ("for what a design reads", r"(anything|any file|files?) a board design reads"),
        ("for the board tooling", r"board (check's )?tooling"),
        ("for the round gate's own code", r"round gate's own code"),
        ("for the task definition file", r"Taskfile\.yml"),
        ("judged on changed paths", r"changed paths alone"),
        ("nightly", r"nightly"),
        ("the proof on demand", r"seeded-fault proof[^.]*(on demand|stays on demand)|on demand[^.]*seeded-fault proof"),
    )

    DOCUMENTS = (
        "CLAUDE.md",
        "hardware/README.md",
        "firmware/README.md",
        "firmware/emulation/README.md",
    )

    def read(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return " ".join(handle.read().split())

    def test_each_document_states_when_the_board_check_runs_and_that_its_proof_is_on_demand(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes say when the board check runs
        for path in self.DOCUMENTS:
            text = self.read(path)
            for what, pattern in self.EVERY_DOCUMENT:
                with self.subTest(document=path, says=what):
                    self.assertRegex(text, pattern)

    def test_the_project_instructions_name_the_gates_the_tier_runs_and_the_nightly_declares(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes say when the board check runs
        text = self.read("CLAUDE.md")
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        for name in ("hw:verify", "hw:test:round", "BOARD_READS", "task hw:reads"):
            self.assertIn(name, round_part)
        for name in ("hw:verify", "hw:test:round", "task hw:prove", "on demand"):
            self.assertIn(name, nightly_part)
        for words in (
            "anything under `hardware/`", "a tracked KiCad file anywhere", "or `Taskfile.yml`",
            "firmware-only branch that leaves `Taskfile.yml` alone", "fails the round, naming it",
            "stops the round naming the tool rather than skipping the tier",
            "when the changed paths or the files the designs read cannot be listed", "not on unknown changed lines alone",
        ):
            self.assertIn(words, round_part)

    def test_the_hardware_notes_say_the_rasteriser_and_font_are_needed_by_the_tests_the_round_runs(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes say when the board check runs
        text = self.read("hardware/README.md")
        needs = text[text.index("## What you need"): text.index("## The commands")]
        for tool in ("resvg", "A monospaced font"):
            row = next(row for row in needs.split("| ") if row.startswith(tool))
            self.assertIn("for the layout review views and for the tooling tests the build round runs", row)
        self.assertNotIn("for the layout review views only", needs)
        self.assertNotIn("The pre-order check does not need it", needs)
        section = text[text.index("## When the board check runs"): text.index("## The locked-copper check")]
        for words in (
            "tooling tests", "the rasteriser", "monospaced font", "`task hw:test:round`", "`task hw:verify`",
            "`BOARD_TESTS_WITHOUT_PROOF`", "`Proved`", "board_kicad_fixtures.py", "`task hw:reads`",
            "first nightly run demonstrates",
        ):
            self.assertIn(words, section)

    def test_the_hardware_notes_name_the_variable_and_base_class_the_split_is_made_with(self):
        # SOL-HW-GATE-IN-ROUND-AND-NIGHTLY.C3: The project instructions and the hardware notes say when the board check runs
        # What the notes say names what the code has, so a rename in one is seen in the other.
        notes = self.read("hardware/README.md")
        with open(os.path.join(REPOSITORY, "hardware", "tools", "tests", "board_kicad_fixtures.py"), encoding="utf-8") as handle:
            tests = handle.read()
        variable = re.search(r'(?m)^WITHOUT_PROOF = "([A-Z_]+)"', tests).group(1)
        self.assertIn(f"`{variable}`", notes)
        self.assertRegex(tests, r"(?m)^class Proved\(unittest\.TestCase\):")
        self.assertIn("derives from `Proved`", notes)


class TheDocumentsSayWhenTheHostTierRuns(unittest.TestCase):
    """No description of the host tier says it runs in every round, and the documents that
    describe the round name the paths it reads and what runs it unconditionally."""

    DOCUMENTS = ("CLAUDE.md", "firmware/README.md")

    def read(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return " ".join(handle.read().split())

    def test_no_document_says_the_host_tier_runs_every_round(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C3: The project's instructions and the firmware documentation name the round gate as the build round's verification
        for path in self.DOCUMENTS + (".github/workflows/nightly-verify.yml",):
            text = self.read(path)
            for stale in (
                r"host tier in full every time", r"host tier always runs", r"runs the host tier in full but",
                r"host tier[^.]{0,40}every (round|time)",
            ):
                with self.subTest(document=path, stale=stale):
                    self.assertIsNone(re.search(stale, text), stale)

    def test_the_project_instructions_name_the_host_tier_s_reads_and_what_checks_them_at_night(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C5: The real files are among the paths the round gate's host tier reads: both are added to HOST_READS, named in firmware/README.md's list of files the host tests open, counted in the project instructions' named hardware files, and the round gate tests that assert the tuple and that phrase follow.
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C3: The project's instructions and the firmware documentation name the round gate as the build round's verification
        text = self.read("CLAUDE.md")
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        for words in (
            "only when the branch", "changes a path the host tier reads (`HOST_READS` in `firmware/tools/round_gate.py`",
            "`firmware/`, `Taskfile.yml`, `.github/workflows/` and the few other files its tests open",
            "`CLAUDE.md`, `.gitattributes`, nine named files under `hardware/`, never the board designs, and the converter resolution record's two files under `docs/`",
            "the host tier runs anyway",
            "is the only verification a change gets before it merges",
        ):
            self.assertIn(words, round_part)
        self.assertIn("`fw:host-closure`", nightly_part)
        self.assertIn("`HOST_READS`", text[text.index("**Host.**"): text.index("**Emulation.**")])

    def test_the_firmware_notes_name_the_declaration_and_the_check_that_holds_it(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C5: The real files are among the paths the round gate's host tier reads: both are added to HOST_READS, named in firmware/README.md's list of files the host tests open, counted in the project instructions' named hardware files, and the round gate tests that assert the tuple and that phrase follow.
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C3: The project's instructions and the firmware documentation name the round gate as the build round's verification
        text = self.read("firmware/README.md")
        for words in (
            "`HOST_READS`", "[`tools/round_gate.py`](tools/round_gate.py)", "`task fw:host-closure`",
            "`.github/workflows/`", "the host tier runs whenever the paths cannot be told",
            "one of the few other files those tests open", "no board design among them",
        ):
            self.assertIn(words, text)
        # Every file the declaration names singly is named in the notes too.
        for path in round_gate.HOST_READS:
            if not path.endswith("/") and path not in ("Taskfile.yml",):
                self.assertIn(f"`{path}`", text, path)

    def test_the_firmware_notes_rows_for_the_pin_checks_state_the_records_the_check_target_gives_them(self):
        # SOL-HW-FIRMWARE-PIN-CHECKS-READ-MAIN-BOARD-RECORDS.C2: The project instructions and firmware README that describe the two checks state them (both records).
        with open(os.path.join(REPOSITORY, "firmware", "README.md"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        for script, records in (
            ("check_pin_assignment.py", ("pin-allocation.yaml",)),
            ("check_sensor_assignment.py", ("pin-allocation.yaml", "controller-input-map.yaml")),
        ):
            with self.subTest(script=script):
                (row,) = [line for line in lines if line.startswith(f"| `{script}` |")]
                self.assertIn("`fw:check` runs it against the main board's", row)
                self.assertNotIn("Not run by `fw:check`", row)
                for record in records:
                    self.assertIn(record, row)


if __name__ == "__main__":
    unittest.main()
