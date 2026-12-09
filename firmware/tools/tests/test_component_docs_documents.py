#!/usr/bin/env python3
"""The real task definitions, workflow and documents say how the component document check is run.

Each case reads the repository's own Taskfile, nightly workflow, project instructions or
firmware notes, or the real machine record's test module, and holds what they say to the
round gate's and the generator's declarations. None builds a synthetic project.
"""

import ast
import os
import unittest

import round_gate_fixtures  # noqa: F401  -- puts the tools folder on the path
from component_docs_fixtures import (  # noqa: E402
    DECISION, DOCS_CHECK, DOCS_READS, ENUMERATION, RECORD_TESTS_COMMAND, RECORD_TESTS_FOLDER, RECORD_TESTS_MODULE,
)
from round_gate_fixtures import declared_gates, task_commands  # noqa: E402

import generate_component_docs as generator  # noqa: E402
import round_gate  # noqa: E402
import run_tool_tests  # noqa: E402

TOOLS = round_gate_fixtures.TOOLS
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))


UNIT_READS = {
    "paths": [
        ".github/workflows/nightly-verify.yml",
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/README.md",
        "firmware/tools/record_tests/",
        "firmware/tools/tests/",
        "taskfiles/firmware.yml",
    ],
    "tools": [
        "python",
    ],
}


class TheRealRecordTestsRunWithTheCheckAndNotWithTheHostTier(unittest.TestCase):
    def text(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_check_runs_the_moved_module_through_the_runner_and_fw_test_does_not_discover_it(self):
        # SOL-REAL-RECORD-TESTS-RUN-WITH-THE-COMPONENT-DOCUMENT-CHECK.C2: The real machine record's tests run with the component document check and are selected by what the generator reads
        taskfile = self.text("taskfiles/firmware.yml")
        self.assertEqual(RECORD_TESTS_COMMAND, task_commands(taskfile, DOCS_CHECK)[1])
        tree = ast.parse(self.text(RECORD_TESTS_MODULE))
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        self.assertLessEqual({"TheRealMachineRecordRendersFromItsChannelTable",
                              "TheTablesAreDescribedWhereTheCheckIsDescribed"}, classes)
        # The runner finds the module in the folder the task names, and fw:test's folder holds neither it
        # nor either class, nor does any command of fw:test name the folder.
        self.assertEqual(["test_real_machine_record"],
                         run_tool_tests.discover(os.path.join(REPOSITORY, RECORD_TESTS_FOLDER)))
        discovered = run_tool_tests.discover(run_tool_tests.TESTS)
        self.assertNotIn("test_real_machine_record", discovered)
        for module in discovered:
            source = self.text(f"firmware/tools/tests/{module}.py")
            for name in classes:
                self.assertNotIn(f"class {name}", source, module)
        for command in task_commands(taskfile, "fw:test"):
            self.assertNotIn("record_tests", command)

    def test_the_moved_module_imports_nothing_the_selection_leaves_out(self):
        # SOL-REAL-RECORD-TESTS-RUN-WITH-THE-COMPONENT-DOCUMENT-CHECK.C2: The real machine record's tests run with the component document check and are selected by what the generator reads
        tree = ast.parse(self.text(RECORD_TESTS_MODULE))
        imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                    for alias in node.names}
        imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                     and node.module}
        listed = set(round_gate.DOCS_SELECTION) | {generator.GENERATOR}
        local = []
        for name in sorted(imported):
            found = [path for path in (f"firmware/tools/{name}.py", f"firmware/tools/tests/{name}.py")
                     if os.path.exists(os.path.join(REPOSITORY, path))]
            if found:
                local.extend(found)
                self.assertIn(found[0], listed, f"{name} is imported by the moved module and not selected")
        self.assertEqual(["firmware/tools/generate_component_docs.py", "firmware/tools/round_gate.py"], sorted(local))

class TheDeclarationsAndTheInstructionsSayWhenTheCheckRuns(unittest.TestCase):
    def text(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_round_is_handed_the_check_and_its_listing_and_the_nightly_runs_it_unconditionally(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        taskfile = self.text("Taskfile.yml")
        (command,) = task_commands(taskfile, "check:round")
        words = command.split()
        self.assertEqual(DOCS_CHECK, words[words.index("--docs") + 1])
        self.assertEqual(DOCS_READS, words[words.index("--docs-reads") + 1])
        # Its own task: neither the host tier nor the closed-tree host run is handed it.
        self.assertNotIn(DOCS_CHECK, [words[i + 1] for i, word in enumerate(words) if word == "--host"])
        (closure,) = task_commands(self.text("taskfiles/firmware.yml"), "fw:host-closure")
        self.assertNotIn("docs:", closure)
        self.assertIn(DOCS_CHECK, declared_gates(taskfile))
        nightly = self.text(".github/workflows/nightly-verify.yml")
        self.assertNotIn(f"--leave-out {DOCS_CHECK}", nightly)
        self.assertRegex(nightly, r'"python3-yaml=\$\{YAML_VERSION\}"')
        self.assertFalse(any(round_gate.reads(path, round_gate.HOST_READS) for path in (ENUMERATION, DECISION)))

    def test_the_project_instructions_say_what_the_round_and_the_nightly_do(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        text = " ".join(self.text("CLAUDE.md").split())
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        for words in (
            "**Component documents** (`docs:check`, a unit of the host group and not a host-tier task)",
            "a path the generator lists as read (`task docs:reads`", "the graph node files of the cited ids", "their templates in the machine's folder",
            "it runs when what changed or that listing cannot be told, and is skipped otherwise",
            "`task docs:regenerate`",
        ):
            self.assertIn(words, round_part)
        # Every path the round selects the check by, as the gate declares them.
        for path in round_gate.DOCS_SELECTION:
            self.assertIn(f"`{path}`", round_part)
        self.assertIn("the component document check (`docs:check`) unconditionally", nightly_part)
        notes = " ".join(self.text("firmware/README.md").split())
        for words in ("`task docs:check`", "`task docs:reads`", "the component document check unconditionally"):
            self.assertIn(words, notes)


if __name__ == "__main__":
    unittest.main()
