#!/usr/bin/env python3
"""The real task definitions, workflow and documents say how the component document check is run.

Each case reads the repository's own Taskfile, nightly workflow, project instructions or
firmware notes, or the real machine record's test module, and holds what they say to the
units' declarations and the generator's. None builds a synthetic project.
"""

import ast
import os
import re
import unittest

import round_gate_fixtures  # noqa: F401  -- puts the tools folder on the path
from component_docs_fixtures import (  # noqa: E402
    DOCS_CHECK, DOCS_READS, RECORD_TESTS_COMMAND, RECORD_TESTS_FOLDER, RECORD_TESTS_MODULE,
)
from round_gate_fixtures import declared_gates, task_commands  # noqa: E402

import run_tool_tests  # noqa: E402
import unit_reads  # noqa: E402

TOOLS = round_gate_fixtures.TOOLS
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))


UNIT_READS = {
    "paths": [
        ".github/workflows/nightly-verify.yml",
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/README.md",
        "firmware/tools/generate_component_docs.py",
        "firmware/tools/record_tests/",
        "firmware/tools/run_tool_tests.py",
        "firmware/tools/tests/",
        "taskfiles/firmware.yml",
    ],
    "products": [
        "unit-declarations",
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
        # The module is a unit of its own, and every repository module it imports is among its inputs.
        # The imports alone: expanding the module's declared paths would need every record it reads to be there.
        (unit,) = [unit for unit in unit_reads.discover(REPOSITORY, modules={RECORD_TESTS_MODULE}).units
                   if unit.id == RECORD_TESTS_MODULE]
        inputs = unit_reads.import_closure(unit.files, REPOSITORY, unit.search)
        local = []
        for name in sorted(imported):
            found = [path for path in (f"firmware/tools/{name}.py", f"firmware/tools/tests/{name}.py")
                     if os.path.exists(os.path.join(REPOSITORY, path))]
            if found:
                local.extend(found)
                self.assertIn(found[0], inputs, f"{name} is imported by the moved module and not among its inputs")
        self.assertEqual(["firmware/tools/generate_component_docs.py", "firmware/tools/unit_reads.py"], sorted(local))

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
        # The check's unit reads what the generator lists as read, through the same listing docs:reads gives.
        (reads,) = task_commands(self.text("taskfiles/firmware.yml"), DOCS_READS)
        self.assertIn("generate_component_docs.py reads --root .", reads)
        catalogue = unit_reads.discover(REPOSITORY, modules=set())
        (unit,) = [unit for unit in catalogue.units if unit.task == DOCS_CHECK and unit.kind == "document-check"]
        self.assertIn("generate_component_docs.py reads --root .", unit.listing)
        # Its own task: neither the host tier nor the closed-tree host run is handed it.
        self.assertNotIn(DOCS_CHECK, [words[i + 1] for i, word in enumerate(words) if word == "--host"])
        (closure,) = task_commands(self.text("taskfiles/firmware.yml"), "fw:host-closure")
        self.assertNotIn("docs:", closure)
        self.assertIn(DOCS_CHECK, declared_gates(taskfile))
        nightly = self.text(".github/workflows/nightly-verify.yml")
        # The gates job runs it; the printed case's job, which runs one gate of its own, leaves it out.
        gates_job = re.search(r"(?ms)^  gates:\n(.*?)(?=^  [\w-]+:\n|\Z)", nightly).group(1)
        self.assertNotIn(f"--leave-out {DOCS_CHECK}", gates_job)
        self.assertRegex(nightly, r'"python3-yaml=\$\{YAML_VERSION\}"')
        self.assertIsNotNone(catalogue.runner(unit))

    def test_the_project_instructions_say_what_the_round_and_the_nightly_do(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        text = " ".join(self.text("CLAUDE.md").split())
        gates = text[text.index("**Gates.**"): text.index("**Generated records pin their inputs.**")]
        round_part, nightly_part = gates.split("**Nightly.**")
        for words in (
            "the **component documents** (`docs:check`", "every file the generator lists as read with `task docs:reads`",
            "`task docs:regenerate`", "`firmware/tools/record_tests`", "is a unit of its own beside it",
        ):
            self.assertIn(words, round_part)
        self.assertIn("the component document check (`docs:check`) with the real machine record's tests it runs",
                      nightly_part)
        notes = " ".join(self.text("firmware/README.md").split())
        for words in ("`task docs:check`", "`task docs:reads`", "the component document check, the host tier"):
            self.assertIn(words, notes)

if __name__ == "__main__":
    unittest.main()
