#!/usr/bin/env python3
"""The documents and the task definitions that describe the build round's gate say what the gate does.

Each case reads the project instructions, the hardware, firmware and emulation notes, the
round gate's own description or the task definitions and holds what they say to the gate's
behaviour; none drives the gate against a synthetic repository.
"""

import os
import re
import unittest

import round_gate_fixtures  # noqa: F401  -- puts the tools folder on the path
from round_gate_fixtures import (  # noqa: E402
    BOARD, CIRCUIT_PROOF, DOCS, EMULATION, HISTORY, HOST, SIGNAL_STUDY, SWEEP, TWIN, declared_gates, round_tiers,
    task_commands,
)

import round_gate  # noqa: E402

TOOLS = round_gate_fixtures.TOOLS
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))


UNIT_READS = {
    "paths": [
        ".github/workflows/nightly-verify.yml",
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/README.md",
        "firmware/emulation/README.md",
        "hardware/README.md",
        "hardware/tools/tests/board_kicad_fixtures.py",
        "taskfiles/firmware.yml",
        "taskfiles/hardware.yml",
    ],
    "products": [
        "unit-catalogue",
    ],
    "tools": [
        "python",
    ],
}


def read(path: str) -> str:
    with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
        return handle.read()


def read_tasks() -> str:
    """The root task file and the group files it includes, as one text."""
    return "\n".join(read(path) for path in ("Taskfile.yml", "taskfiles/firmware.yml", "taskfiles/hardware.yml"))


def flat(text: str) -> str:
    return " ".join(text.split())


def description(taskfile: str, name: str) -> str:
    lines = taskfile.splitlines()
    start = lines.index(f"  {name}:")
    return next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))


def accounts() -> dict:
    """Every account of the gate, by where it is: the text that describes the round in each."""
    claude = flat(read("CLAUDE.md"))
    hardware = flat(read("hardware/README.md"))
    firmware = flat(read("firmware/README.md"))
    taskfile = read_tasks()
    return {
        "the project instructions' account of the gates": claude[claude.index("**Gates.**"):
                                                                  claude.index("**Generated records pin their inputs.**")],
        "the hardware notes on when the board check runs": hardware[hardware.index("## When the board check runs"):
                                                                    hardware.index("## The locked-copper check")],
        "the firmware notes": firmware[firmware.index("Verification runs at two cadences."):
                                       firmware.index("A night that would repeat a verdict already held")],
        "the emulation notes": flat(read("firmware/emulation/README.md")),
        "the round gate's module description": flat(round_gate.__doc__),
        "the round-gate task's description": flat(description(taskfile, "check:round")),
        "the daily-verification task's description": flat(description(taskfile, "fw:verify")),
    }


#: What every account states, each as the words that state it.
STATED = (
    ("the round runs each unit whose inputs changed since it last passed", ("since it last passed",)),
    ("where the passes are kept", ("verification-passes",)),
    ("how old a pass may be", ("seven days",)),
    ("how to make a round disregard them", ("--fresh",)),
    ("that the nightly runs every unit", ("every unit",)),
    ("that the nightly checks the declarations by observed reads, dependency output and the closed tree",
     ("seen to read", "dependency output", "closed")),
    ("that the round gate is the only verification before a merge, with no separate pull-request gate",
     ("only verification", "no separate pull-request gate")),
    ("that a build round's gate worker finds it as the task the project declares for a build round",
     ("declares for a build round",)),
    ("that the seeded-fault proof stays on demand", ("seeded-fault proof", "on demand")),
    ("that the rasteriser and the monospaced font are needed by board tooling tests the round can run",
     ("rasteriser", "monospaced font")),
)

#: Statements of selection by whole tier or of a sweep in every gate, which no account may still make.
STALE = (
    r"HOST_READS", r"EMULATION_READS", r"BOARD_READS", r"FROZEN_READS", r"TWIN_[A-Z]+_READS", r"DOCS_SELECTION",
    r"only when the branch changes a path", r"for a change to a path (it|they|that unit) reads?",
    r"judged on (the )?changed paths alone", r"for a change that can matter to a board",
    r"(the )?sweep (runs|is run) in every (gate|round)",
)

#: A promise that a branch needs none of another tier's tools, which may stand only qualified.
TOOL_PROMISE = re.compile(r"[^.]*needs? no(ne of them| KiCad| Blender)[^.]*\.")


class EveryAccountOfTheGateDescribesSelectionByUnit(unittest.TestCase):
    def test_every_account_states_selection_by_unit_where_the_passes_are_kept_their_age_and_how_to_disregard_them(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5: These accounts of the gate state that the round runs each unit whose inputs changed since it last passed, where the passes are kept, how old a pass may be, and how to make a round disregard them: - the project instructions' account of the gates, including its paragraph on the nightly closed-tree run; - the hardware notes' account of when the board check runs; - the firmware notes and the emulation notes; - the round gate's module description; - the descriptions of the round-gate and daily-verification tasks. They also state that: - the nightly runs every unit and checks the declarations by observed reads, by build dependency output and by the host tier's closed tree; - the round gate is the only verification a change gets before it merges, with no separate pull-request gate, and a build round's gate worker finds it as the task the project declares for a build round; - the seeded-fault proof stays on demand; - the rasteriser and the monospaced font are needed by board tooling tests the round can run. None of these accounts, nor the mutation sweep's task description, still states that a tier is selected as a whole by changed path, or that the sweep runs in every gate. The document checks that compare these accounts with the gate's behaviour pass against the new wording. None of them promises that a branch touching one tier needs none of another tier's tools without qualification: a machine with no recorded pass selects every unit, so the promise holds only once a pass is recorded. Out of scope: any cadence the verification-cadence decision does not set, and the operator skills installed from upstream.
        for where, text in accounts().items():
            for what, words in STATED:
                for word in words:
                    with self.subTest(account=where, states=what, words=word):
                        self.assertIn(word, text)

    def test_no_account_states_whole_tier_selection_or_an_unqualified_tool_promise(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5: These accounts of the gate state that the round runs each unit whose inputs changed since it last passed, where the passes are kept, how old a pass may be, and how to make a round disregard them: - the project instructions' account of the gates, including its paragraph on the nightly closed-tree run; - the hardware notes' account of when the board check runs; - the firmware notes and the emulation notes; - the round gate's module description; - the descriptions of the round-gate and daily-verification tasks. They also state that: - the nightly runs every unit and checks the declarations by observed reads, by build dependency output and by the host tier's closed tree; - the round gate is the only verification a change gets before it merges, with no separate pull-request gate, and a build round's gate worker finds it as the task the project declares for a build round; - the seeded-fault proof stays on demand; - the rasteriser and the monospaced font are needed by board tooling tests the round can run. None of these accounts, nor the mutation sweep's task description, still states that a tier is selected as a whole by changed path, or that the sweep runs in every gate. The document checks that compare these accounts with the gate's behaviour pass against the new wording. None of them promises that a branch touching one tier needs none of another tier's tools without qualification: a machine with no recorded pass selects every unit, so the promise holds only once a pass is recorded. Out of scope: any cadence the verification-cadence decision does not set, and the operator skills installed from upstream.
        found = dict(accounts())
        found["the mutation sweep's task description"] = flat(description(read_tasks(), "fw:sweep"))
        for where, text in found.items():
            for stale in STALE:
                with self.subTest(account=where, stale=stale):
                    self.assertIsNone(re.search(stale, text), stale)
            for promise in TOOL_PROMISE.finditer(text):
                with self.subTest(account=where, promise=promise.group(0)):
                    self.assertRegex(promise.group(0), r"(no recorded pass|once (a pass is|passes are) recorded"
                                                       r"|mutation toolchain)")

    def test_the_closed_tree_paragraph_names_the_union_and_a_round_that_skips_a_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5: These accounts of the gate state that the round runs each unit whose inputs changed since it last passed, where the passes are kept, how old a pass may be, and how to make a round disregard them: - the project instructions' account of the gates, including its paragraph on the nightly closed-tree run; - the hardware notes' account of when the board check runs; - the firmware notes and the emulation notes; - the round gate's module description; - the descriptions of the round-gate and daily-verification tasks. They also state that: - the nightly runs every unit and checks the declarations by observed reads, by build dependency output and by the host tier's closed tree; - the round gate is the only verification a change gets before it merges, with no separate pull-request gate, and a build round's gate worker finds it as the task the project declares for a build round; - the seeded-fault proof stays on demand; - the rasteriser and the monospaced font are needed by board tooling tests the round can run. None of these accounts, nor the mutation sweep's task description, still states that a tier is selected as a whole by changed path, or that the sweep runs in every gate. The document checks that compare these accounts with the gate's behaviour pass against the new wording. None of them promises that a branch touching one tier needs none of another tier's tools without qualification: a machine with no recorded pass selects every unit, so the promise holds only once a pass is recorded. Out of scope: any cadence the verification-cadence decision does not set, and the operator skills installed from upstream.
        text = accounts()["the project instructions' account of the gates"]
        nightly = text[text.index("**Nightly.**"):]
        for words in ("`fw:host-closure`", "the union of the host units' declared inputs",
                      "rather than being skipped by a round whose declarations miss it", "`fw:unit-reads`"):
            self.assertIn(words, nightly)

    def test_the_accounts_state_the_age_and_place_the_selection_uses_and_how_the_task_passes_the_choice_on(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5: These accounts of the gate state that the round runs each unit whose inputs changed since it last passed, where the passes are kept, how old a pass may be, and how to make a round disregard them: - the project instructions' account of the gates, including its paragraph on the nightly closed-tree run; - the hardware notes' account of when the board check runs; - the firmware notes and the emulation notes; - the round gate's module description; - the descriptions of the round-gate and daily-verification tasks. They also state that: - the nightly runs every unit and checks the declarations by observed reads, by build dependency output and by the host tier's closed tree; - the round gate is the only verification a change gets before it merges, with no separate pull-request gate, and a build round's gate worker finds it as the task the project declares for a build round; - the seeded-fault proof stays on demand; - the rasteriser and the monospaced font are needed by board tooling tests the round can run. None of these accounts, nor the mutation sweep's task description, still states that a tier is selected as a whole by changed path, or that the sweep runs in every gate. The document checks that compare these accounts with the gate's behaviour pass against the new wording. None of them promises that a branch touching one tier needs none of another tier's tools without qualification: a machine with no recorded pass selects every unit, so the promise holds only once a pass is recorded. Out of scope: any cadence the verification-cadence decision does not set, and the operator skills installed from upstream.
        import unit_passes  # noqa: PLC0415
        self.assertEqual(7, unit_passes.AGE_LIMIT.days)
        self.assertEqual("verification-passes", unit_passes.STORE_FOLDER)
        (command,) = task_commands(read("Taskfile.yml"), "check:round")
        self.assertTrue(command.endswith("{{.CLI_ARGS}}"), command)
        self.assertIn("--fresh", flat(round_gate.__doc__))


class TheTaskRunnerDeclaresTheRound(unittest.TestCase):
    def setUp(self):
        self.taskfile = read_tasks()
        self.tiers = round_tiers(read("Taskfile.yml"))
        self.verify = declared_gates(read("Taskfile.yml"))
        (self.round,) = task_commands(read("Taskfile.yml"), "check:round")

    def description(self, name: str) -> str:
        return description(self.taskfile, name)

    def test_the_round_hands_over_every_tier_task_the_complete_verification_runs(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C5: These accounts of the gate state that the round runs each unit whose inputs changed since it last passed, where the passes are kept, how old a pass may be, and how to make a round disregard them: - the project instructions' account of the gates, including its paragraph on the nightly closed-tree run; - the hardware notes' account of when the board check runs; - the firmware notes and the emulation notes; - the round gate's module description; - the descriptions of the round-gate and daily-verification tasks. They also state that: - the nightly runs every unit and checks the declarations by observed reads, by build dependency output and by the host tier's closed tree; - the round gate is the only verification a change gets before it merges, with no separate pull-request gate, and a build round's gate worker finds it as the task the project declares for a build round; - the seeded-fault proof stays on demand; - the rasteriser and the monospaced font are needed by board tooling tests the round can run. None of these accounts, nor the mutation sweep's task description, still states that a tier is selected as a whole by changed path, or that the sweep runs in every gate. The document checks that compare these accounts with the gate's behaviour pass against the new wording. None of them promises that a branch touching one tier needs none of another tier's tools without qualification: a machine with no recorded pass selects every unit, so the promise holds only once a pass is recorded. Out of scope: any cadence the verification-cadence decision does not set, and the operator skills installed from upstream.
        self.assertEqual(HOST, self.tiers["--host"])
        self.assertEqual(DOCS, self.tiers["--docs"])
        self.assertEqual(EMULATION, self.tiers["--emulation"])
        self.assertEqual(BOARD, self.tiers["--board"])
        self.assertEqual(TWIN, self.tiers["--twin"])
        handed = [name for option in ("--host", "--docs", "--emulation", "--board", "--twin") for name in self.tiers[option]]
        self.assertEqual(handed, [name for name in self.verify if name in handed])
        for nightly_only in ("fw:host-closure", CIRCUIT_PROOF, SIGNAL_STUDY, HISTORY, "fw:unit-reads"):
            self.assertNotIn(nightly_only, handed)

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

    def test_the_round_hands_over_the_sweep_only_as_its_sweep_step(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # The sweep reaches the round only as the gate's sweep step, which
        # always restricts it, and never as a tier run as it stands.
        self.assertEqual([SWEEP], self.tiers["--sweep"])
        handed = [name for option in ("--host", "--docs", "--emulation", "--board", "--twin") for name in self.tiers[option]]
        self.assertNotIn(SWEEP, handed)
        self.assertNotIn("mull_sweep", self.round)

    def test_the_complete_verification_keeps_its_declaration_of_every_gate(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C6: The complete verification's declaration lists hw:frozen-passes beside the other board gates, so the nightly runs it, and the round gate's test of the board tasks it is handed shows them equal to the declaration's board gates less the history command's, the frozen-pass check included and handed first. Out of scope: the nightly's other gates.
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C1: The round gate runs the host tier and the emulation tier only for changes each exercises
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        self.assertEqual(
            [
                "fw:build", "fw:check", "fw:test", "fw:run", "fw:host-closure", "docs:check",
                "fw:emulate", "hw:frozen-passes", "hw:verify", "hw:test:round", "hw:case:test", "twin:test:model",
                "twin:test:viewer", "twin:test:bridge", "fw:sweep", "sim:circuit-proof", "sim:signal-study", "hw:history:all",
                "fw:unit-reads",
            ],
            self.verify,
        )

    def test_the_complete_verification_runs_the_host_closure_and_the_round_does_not(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        self.assertIn("fw:host-closure", self.verify)
        self.assertNotIn("host-closure", self.round)
        self.assertNotIn("host_closure", self.round)
        (command,) = task_commands(self.taskfile, "fw:host-closure")
        words = command.split()
        self.assertIn("tools/host_closure.py", command)
        # It is handed the very tasks the round hands the host tier, and no paths:
        # those are the union of the inputs the units of those tasks declare.
        self.assertEqual(self.tiers["--host"], [words[i + 1] for i, word in enumerate(words) if word == "--host"])
        self.assertNotIn("--path", words)


class TheNightlyRunsEveryBoardUnit(unittest.TestCase):
    def test_the_single_declaration_lists_every_board_unit_and_the_hosted_runner_has_the_board_tools(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C9: The complete verification's single declaration lists every board unit, the tooling tests that run the seeded-fault proof excepted. The scheduled nightly run against main therefore runs every board unit to completion, even after another gate fails, on a hosted runner. That runner has the rasteriser and the monospaced font the tooling tests need. The run reports board failures the way it reports every other gate. Out of scope: the seeded-fault proof, which stays on demand; runners for other operating systems; caching the CAD tool install beyond what the runner offers; and installing the CAD tool at the required version, which the nightly verification's CAD tool installation solution owns.
        import unit_reads  # noqa: PLC0415
        verify = declared_gates(read("Taskfile.yml"))
        catalogue = unit_reads.discover(REPOSITORY)
        board = {unit.task for unit in catalogue.units if unit.task and unit.task.startswith("hw:")}
        # Every board unit's task is a gate of the single declaration, the printed case's aside, which its own
        # solution adds; the seeded-fault proof's tests (hw:test, hw:prove) are no gate, so they stay on demand.
        self.assertEqual(set(), board - set(verify) - {"hw:case:test"})
        self.assertNotIn("hw:test", verify)
        self.assertNotIn("hw:prove", verify)
        nightly = read(".github/workflows/nightly-verify.yml")
        for words in ("kicad-10.0-releases", "resvg", "fonts-dejavu-core", "runs-on: ubuntu"):
            self.assertIn(words, nightly)


class TheDocumentsStateTheTwinTierAndItsTools(unittest.TestCase):
    def read(self, path: str) -> str:
        return flat(read(path))

    def test_the_hardware_notes_list_the_twin_s_tools_at_their_minimum_versions(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C9: The model build and the viewer's tests run under the project's verification, on a runner that has the tools
        text = self.read("hardware/README.md")
        needs = text[text.index("## What you need"): text.index("## The commands")]
        rows = [row for row in needs.split(" |---|---|---| ")[1].split(" | ") ]
        for tool, minimum in (("Blender, for the machine twin", "Blender 5.3"), ("Node.js, for the machine twin", "Node.js 24")):
            index = next(i for i, cell in enumerate(rows) if cell.startswith(f"| {tool}") or cell.startswith(tool))
            self.assertEqual(minimum, rows[index + 1])
        self.assertIn("`kicad-packages3d`", needs)


class TheDocumentsSayWhenTheBoardCheckRuns(unittest.TestCase):
    def read(self, path: str) -> str:
        return flat(read(path))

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


class TheDocumentsSayWhatTheFirmwareChecksRead(unittest.TestCase):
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
