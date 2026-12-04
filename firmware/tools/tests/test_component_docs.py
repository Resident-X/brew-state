#!/usr/bin/env python3
"""The component documents are regenerated from their sources, checked, and selected by the round.

Every case is driven against a synthetic project in a temporary directory: four
templates, a requirement graph of generic ids, a parameter description and a
declaration, two firmware files and a build configuration, a declared
configuration, a controller part record and a file cited as evidence, all laid
out where the generator looks. Nothing here reads the real documents or the real
graph; the comparison of those is its own task.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

import yaml  # noqa: F401  -- required; an import failure is the failure

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import generate_component_docs as generator  # noqa: E402
import round_gate  # noqa: E402
from test_round_gate import (  # noqa: E402
    BOARD, EMULATION, GIT_ENVIRONMENT, HOST, SyntheticRepository, declared_gates, task_commands,
)

SCRIPT = os.path.join(TOOLS, "generate_component_docs.py")
FOLDER = "docs/sunbeam-em7000"
ENUMERATION = f"{FOLDER}/controller-io.md"
SPECIFICATION = f"{FOLDER}/component-specification.md"
PURCHASE = f"{FOLDER}/controller-io-bom.csv"
SHEET = f"{FOLDER}/control-board-electrical-requirements.csv"
DOCUMENTS = (ENUMERATION, SPECIFICATION, PURCHASE, SHEET)
REFERENCE = f"{FOLDER}/reference-machine.md"
PART = "hardware/sunbeam-em7000/controller-part.yaml"
EVIDENCE = f"{FOLDER}/evidence.md"
DECLARATION = "firmware/params/tst.declaration"
PARAMETERS = "firmware/params/tst.params"
SOURCE = "firmware/src/tst.c"
HEADER = "firmware/src/tst.h"
BUILD = "firmware/tst.ini"
REQUIREMENT = "specs/requirements/REQ-TEST-001.req.yaml"
FIRST = "specs/requirements/REQ-TEST-001.C1.req.yaml"
SECOND = "specs/requirements/REQ-TEST-001.C2.req.yaml"
DECISION = "specs/decisions/DEC-TEST-001.req.yaml"
UNRELATED = "specs/decisions/DEC-TEST-099.req.yaml"


def template(document: str) -> str:
    return f"firmware/tools/component_docs/{os.path.basename(document)}.tmpl"


def node(identifier: str, title: str, status: str = "active") -> str:
    return f"id: {identifier}\ntype: criterion\ntitle: {title}\nstatus: {status}\ntext: synthetic\n"


def p(path: str, name: str, field: str) -> str:
    return f"{{{{param|{path}|{name}|{field}}}}}"


def fw(path: str, symbol: str, field: str) -> str:
    return f"{{{{fw|{path}|{symbol}|{field}}}}}"


ENUMERATION_TEMPLATE = (
    "# Enumeration\n\n"
    f"Band {p(DECLARATION, 'tst-band', 'value')} {p(DECLARATION, 'tst-band', 'unit')}, "
    f"that is {p(DECLARATION, 'tst-band', 'scaled')} C, @{p(DECLARATION, 'tst-band', 'kind')}.\n"
    f"Step account @{p(DECLARATION, 'tst-step', 'kind')}.\n"
    f"Power {p(PARAMETERS, 'tst.power_w', 'number')} W, written {p(PARAMETERS, 'tst.power_w', 'value')} ~ "
    f"{p(PARAMETERS, 'tst.power_w', 'spread')}.\n"
    f"Error `{fw(SOURCE, 'TST_ERROR', 'value')}` ({fw(SOURCE, 'TST_ERROR', 'number')}) at "
    f"`{{{{path|{SOURCE}}}}}:{fw(SOURCE, 'TST_ERROR', 'line')}`.\n"
    f"Step {fw(HEADER, 'TST_STEP_MS', 'number')} ms ({fw(HEADER, 'TST_STEP_MS', 'hz')} Hz), "
    f"board {fw(BUILD, 'tst_base:board', 'value')}.\n"
    "Node {{node|REQ-TEST-001|title}} is {{node|REQ-TEST-001|status}}.\n"
    "Cites `REQ-TEST-001.C1` and `.C2`, and `DEC-TEST-001`.\n"
    "Part {{part|part}} ({{part|lcsc}}), {{part|pins}} pins.\n"
    "See [`{{path|reference-machine.md}}`]({{path|reference-machine.md}}) § {{section|Already\nfitted}}, "
    "§ {{section|Heating and load}}.\n"
    "Evidence {{path|evidence.md}}. Rating pending (not yet read).\n\n"
    "| Channel | Signal | Count |\n"
    "| --- | --- | --- |\n"
    "| {{device|Tst pump}} | `AB123` driver | 2 (one each) |\n"
    "| {{device|Tst key|Two tst keys}} | contact closure | 3 keys |\n"
    "| Tst heater | {{machine|Heating and load|rated (\\d+) W}} W, held within "
    f"±{p(DECLARATION, 'tst-band', 'scaled')} C | 1 |\n"
)

SPECIFICATION_TEMPLATE = (
    "# Specification\n\n{{device|Tst pump}} follows `DEC-TEST-001`; part {{part|part}}.\n"
)
PURCHASE_TEMPLATE = (
    "Ref,Qty,Item\nP1,{{count|Tst pump}},{{row|Tst pump|Signal|`(AB\\d+)`}} driver\n"
    "P2,1,{{row|Tst heater|Signal|^(\\d+) W}} W heater within {{row|Tst heater|Signal|±([\\d.]+) C}} C\n"
)
SHEET_TEMPLATE = (
    "Ref,Qty,Serves\nE1,{{count|Tst pump+Tst key}},REQ-TEST-001\n"
    "E2,1,{{row|Tst heater|Signal|^(\\d+) W}} W within {{row|Tst heater|Signal|±([\\d.]+) C}} C\n"
)

PROJECT = {
    template(ENUMERATION): ENUMERATION_TEMPLATE,
    template(SPECIFICATION): SPECIFICATION_TEMPLATE,
    template(PURCHASE): PURCHASE_TEMPLATE,
    template(SHEET): SHEET_TEMPLATE,
    DECLARATION: "# bands\ntst-band = 1500 milli-c @document From a synthetic book.\n\n"
                 "tst-step @estimated Chosen for the test.\n",
    PARAMETERS: "tst.power_w = 900.0 ~ 0.2 @measured Made up.\n",
    SOURCE: "/* a source */\n#define TST_ERROR 3.0f /* kelvin */\nint tst;\n",
    HEADER: "#pragma once\n#define TST_STEP_MS 20u\n",
    BUILD: "[other]\nboard = wrongboard\n\n[tst_base]\nboard = tstboard1\n",
    REFERENCE: "# Machine\n\n## Supply\n\n- Tst lamp, not fitted here\n\n## Already fitted\n\nSensing:\n\n"
               "- Tst pump, one only, with a Tst impeller\n- Two tst keys (a pair)\n\n## Heating and load\n\n"
               "Element rated 470 W.\n\n### Detail\n\nStill rated 470 W.\n\n## Other\n\nElsewhere rated 999 W.\n",
    PART: "part: \"TSTPART9\"\nlcsc: \"C000001\"\npins:\n  - PA0\n  - PA1\n",
    EVIDENCE: "observed\n",
    REQUIREMENT: node("REQ-TEST-001", "A synthetic requirement"),
    FIRST: node("REQ-TEST-001.C1", "First"),
    SECOND: node("REQ-TEST-001.C2", "Second"),
    DECISION: node("DEC-TEST-001", "A synthetic decision"),
    UNRELATED: node("DEC-TEST-099", "Nobody cites this"),
}


def write(root: str, path: str, content: str | bytes) -> None:
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as handle:
        handle.write(content if isinstance(content, bytes) else content.encode("utf-8"))


def read(root: str, path: str) -> str:
    with open(os.path.join(root, path), "rb") as handle:
        return handle.read().decode("utf-8")


def run(root: str, action: str, *extra: str, env: dict | None = None):
    return subprocess.run(
        [sys.executable, SCRIPT, action, "--root", root, *extra],
        capture_output=True, text=True, check=False, env=env,
    )


class Project(unittest.TestCase):
    """A synthetic project whose four documents have just been regenerated."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        for path, content in PROJECT.items():
            write(self.root, path, content)
        report = generator.run(self.root, write=True)
        self.assertEqual("pass", report["verdict"], report["errors"])

    def replace(self, path: str, old: str, new: str) -> None:
        text = read(self.root, path)
        self.assertIn(old, text)
        write(self.root, path, text.replace(old, new))

    def check(self) -> dict:
        return generator.run(self.root, write=False)

    def assert_differs(self, document: str, source: str) -> dict:
        report = self.check()
        self.assertEqual("fail", report["verdict"], report)
        self.assertEqual([], report["errors"])
        entry = next(e for e in report["documents"] if e["document"] == document)
        self.assertEqual("differs", entry["status"], report)
        self.assertIn(source, [d["source"] for d in entry["differences"]], entry)
        return entry

    def assert_passes_once_regenerated(self) -> None:
        self.assertEqual("pass", generator.run(self.root, write=True)["verdict"])
        self.assertEqual("pass", self.check()["verdict"])

    def errors(self) -> list[dict]:
        report = self.check()
        self.assertEqual("fail", report["verdict"], report)
        return report["errors"]

    def assert_error(self, kind: str, source: str, words: str) -> dict:
        found = self.errors()
        matching = [e for e in found if e["kind"] == kind and e["source"] == source]
        self.assertTrue(matching, found)
        saying = [e for e in matching if words in e["message"]]
        self.assertTrue(saying, f"{words!r} in none of {matching}")
        self.assertEqual("task docs:regenerate", saying[0]["command"])
        return saying[0]


class OneCommandRegeneratesAllFour(Project):
    def test_every_value_is_substituted_from_its_source_and_the_authored_wording_is_kept(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        self.assertEqual(
            "# Enumeration\n\n"
            "Band 1500 milli-c, that is 1.5 C, @document.\n"
            "Step account @estimated.\n"
            "Power 900 W, written 900.0 ~ 0.2.\n"
            f"Error `3.0f` (3) at `{SOURCE}:2`.\n"
            "Step 20 ms (50 Hz), board tstboard1.\n"
            "Node A synthetic requirement is active.\n"
            "Cites `REQ-TEST-001.C1` and `.C2`, and `DEC-TEST-001`.\n"
            "Part TSTPART9 (C000001), 2 pins.\n"
            "See [`reference-machine.md`](reference-machine.md) § Already\nfitted, § Heating and load.\n"
            "Evidence evidence.md. Rating pending (not yet read).\n\n"
            "| Channel | Signal | Count |\n| --- | --- | --- |\n"
            "| Tst pump | `AB123` driver | 2 (one each) |\n| Tst key | contact closure | 3 keys |\n"
            "| Tst heater | 470 W, held within ±1.5 C | 1 |\n",
            read(self.root, ENUMERATION),
        )
        self.assertEqual(
            "# Specification\n\nTst pump follows `DEC-TEST-001`; part TSTPART9.\n", read(self.root, SPECIFICATION)
        )
        self.assertEqual(
            "Ref,Qty,Item\nP1,2,AB123 driver\nP2,1,470 W heater within 1.5 C\n", read(self.root, PURCHASE)
        )
        self.assertEqual("Ref,Qty,Serves\nE1,5,REQ-TEST-001\nE2,1,470 W within 1.5 C\n", read(self.root, SHEET))

    def test_regeneration_from_nothing_writes_all_four_and_a_second_run_changes_no_byte(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        first = {document: read(self.root, document) for document in DOCUMENTS}
        for document in DOCUMENTS:
            os.remove(os.path.join(self.root, document))
        # No engine and nothing else on the path: the files of the repository are all it needs.
        result = run(self.root, "regenerate", "--format", "json", env={**os.environ, "PATH": ""})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(["written"] * 4, [entry["status"] for entry in report["documents"]])
        self.assertEqual(first, {document: read(self.root, document) for document in DOCUMENTS})
        again = json.loads(run(self.root, "regenerate", "--format", "json").stdout)
        self.assertEqual(["current"] * 4, [entry["status"] for entry in again["documents"]])
        self.assertEqual(first, {document: read(self.root, document) for document in DOCUMENTS})

    def test_line_endings_and_quoting_of_a_template_are_carried_byte_for_byte(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        write(self.root, template(SHEET), b'Ref,Qty\r\n"E,1","{{count|Tst key}} ""keys"""\r\n')
        self.assert_differs(SHEET, template(SHEET))
        self.assert_passes_once_regenerated()
        with open(os.path.join(self.root, SHEET), "rb") as handle:
            self.assertEqual(b'Ref,Qty\r\n"E,1","3 ""keys"""\r\n', handle.read())

    def test_a_node_is_found_by_its_id_wherever_its_file_sits(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        os.makedirs(os.path.join(self.root, "specs/elsewhere/deeper"))
        os.rename(os.path.join(self.root, REQUIREMENT),
                  os.path.join(self.root, "specs/elsewhere/deeper/REQ-TEST-001.req.yaml"))
        self.assertEqual("pass", self.check()["verdict"])

    def test_a_cited_evidence_path_must_exist_and_its_content_is_not_read(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        write(self.root, EVIDENCE, b"\xff\xfe not text at all")
        self.assertEqual("pass", self.check()["verdict"])
        write(self.root, EVIDENCE, "")
        self.assertEqual("pass", self.check()["verdict"])
        os.remove(os.path.join(self.root, EVIDENCE))
        self.assert_error("path-missing", "evidence.md", "the cited path evidence.md does not exist")

    def test_every_cited_section_of_the_declared_configuration_must_be_a_heading(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        # The second of a chain, cited across a line break, is held as the first is.
        # A heading cut short is not the one cited.
        self.replace(REFERENCE, "## Heating and load", "## Heating")
        self.assert_error("heading-missing", REFERENCE, "§ Heating and load")
        self.replace(REFERENCE, "## Heating", "## Heating and load")
        for unmarked in ("§ Supply", "§ {{section|Supply}}, § Heating and load"):
            with self.subTest(unmarked=unmarked):
                write(self.root, template(SPECIFICATION),
                      f"# S\n\nSee `{{{{path|reference-machine.md}}}}` {unmarked}.\n")
                self.assert_error("source-malformed", template(SPECIFICATION), "without a section marker")

    def test_the_task_runner_declares_one_command_that_regenerates(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        for task, action in (("docs:regenerate", "regenerate"), ("docs:check", "check"), ("docs:reads", "reads")):
            (command,) = task_commands(taskfile, task)
            self.assertIn(f"tools/generate_component_docs.py {action} --root .", command)
            self.assertTrue(command.endswith("{{.CLI_ARGS}}"), command)
        self.assertEqual(set(DOCUMENTS), set(generator.DOCUMENTS))


class ADocumentThatDiffersFails(Project):
    def test_a_hand_edit_to_each_of_the_four_documents_fails_and_passes_when_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        for document in DOCUMENTS:
            with self.subTest(document=document):
                write(self.root, document, read(self.root, document) + "by hand\n")
                result = run(self.root, "check")
                self.assertEqual(1, result.returncode)
                self.assertIn(f"{document} DIFFERS", result.stdout)
                self.assert_differs(document, template(document))
                self.assert_passes_once_regenerated()
                self.assertEqual(0, run(self.root, "check").returncode)

    def test_a_missing_document_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        os.remove(os.path.join(self.root, SHEET))
        report = self.check()
        self.assertEqual("fail", report["verdict"])
        self.assertEqual(["current", "current", "current", "missing"], [e["status"] for e in report["documents"]])
        self.assert_passes_once_regenerated()

    def test_a_change_to_each_source_without_regenerating_fails_and_passes_when_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        changes = (
            ("graph title", REQUIREMENT, "A synthetic requirement", "A renamed requirement", ENUMERATION),
            ("graph status", REQUIREMENT, "status: active", "status: deprecated", ENUMERATION),
            ("declaration value", DECLARATION, "1500", "2500", ENUMERATION),
            ("declaration kind", DECLARATION, "tst-step @estimated", "tst-step @measured", ENUMERATION),
            ("description value", PARAMETERS, "900.0", "950.0", ENUMERATION),
            ("description spread", PARAMETERS, "~ 0.2", "~ 0.3", ENUMERATION),
            ("part number", PART, "TSTPART9", "TSTPART8", SPECIFICATION),
            ("part pins", PART, "  - PA1\n", "  - PA1\n  - PA2\n", ENUMERATION),
            ("firmware value", HEADER, "20u", "25u", ENUMERATION),
            ("firmware source value", SOURCE, "3.0f", "4.0f", ENUMERATION),
            ("build setting", BUILD, "tstboard1", "tstboard2", ENUMERATION),
            ("declared configuration", REFERENCE, "rated 470 W.\n\n### Detail\n\nStill rated 470 W",
             "rated 480 W.\n\n### Detail\n\nStill rated 480 W", ENUMERATION),
        )
        for name, path, old, new, document in changes:
            with self.subTest(change=name):
                self.replace(path, old, new)
                self.assert_differs(document, path)
                self.assertEqual(1, run(self.root, "check").returncode)
                self.assert_passes_once_regenerated()

    def test_a_changed_enumeration_row_leaves_both_views_differing(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        self.replace(template(ENUMERATION), "`AB123` driver | 2 (one each)", "`AB999` driver | 4 (two each)")
        purchase = self.assert_differs(PURCHASE, ENUMERATION)
        self.assertIn('row "Tst pump", column Signal', [d["locator"] for d in purchase["differences"]])
        self.assert_differs(SHEET, ENUMERATION)
        self.assert_passes_once_regenerated()
        self.assertIn("P1,4,AB999 driver\n", read(self.root, PURCHASE))
        self.assertIn("E1,7,REQ-TEST-001\n", read(self.root, SHEET))

    def test_a_figure_changed_in_an_enumeration_row_or_where_it_is_held_changes_both_views(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        changes = (
            ("row figure", template(ENUMERATION), "| Tst heater | {{machine|Heating and load|rated (\\d+) W}} W",
             "| Tst heater | 530 W", ENUMERATION, "530 W", "1.5 C"),
            ("declaration behind a row", DECLARATION, "1500", "2500", DECLARATION, "530 W", "2.5 C"),
        )
        for name, path, old, new, source, watts, band in changes:
            with self.subTest(change=name):
                self.replace(path, old, new)
                self.assert_differs(ENUMERATION, template(ENUMERATION) if name == "row figure" else source)
                for view in (PURCHASE, SHEET):
                    self.assert_differs(view, ENUMERATION)
                self.assertEqual(1, run(self.root, "check").returncode)
                self.assert_passes_once_regenerated()
                for view in (PURCHASE, SHEET):
                    self.assertRegex(read(self.root, view), rf"{watts}.* within {band}")

    def test_a_figure_of_the_declared_configuration_is_read_from_its_section_alone(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        self.replace(REFERENCE, "Elsewhere rated 999 W", "Elsewhere rated 111 W")
        self.assertEqual("pass", self.check()["verdict"])
        original = read(self.root, REFERENCE)
        for old, new, kind, words in (
            ("Still rated 470 W", "Still rated 471 W", "value-absent", "gives 2 values"),
            ("rated 470 W", "of 470 W", "value-absent", "gives 0 values"),
            ("## Heating and load", "## Heating", "heading-missing", '0 headings "Heating and load"'),
            ("## Other", "## Heating and load", "heading-missing", '2 headings "Heating and load"'),
        ):
            with self.subTest(words=words):
                write(self.root, REFERENCE, original.replace(old, new))
                self.assert_error(kind, REFERENCE, words)
                write(self.root, REFERENCE, original)
                self.assertEqual("pass", self.check()["verdict"])

    def test_a_cited_firmware_line_that_moves_with_its_value_unchanged_fails_until_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        self.replace(SOURCE, "/* a source */\n", "/* a source */\n\n")
        entry = self.assert_differs(ENUMERATION, SOURCE)
        self.assertEqual(["TST_ERROR line"], [d["locator"] for d in entry["differences"]])
        self.assert_passes_once_regenerated()
        self.assertIn(f"`{SOURCE}:3`", read(self.root, ENUMERATION))

    def test_a_cited_firmware_symbol_that_is_gone_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        self.replace(HEADER, "TST_STEP_MS", "TST_STEP_US")
        self.assert_error("symbol-absent", HEADER, "TST_STEP_MS is absent")

    def test_a_setting_in_another_section_does_not_stand_for_the_cited_one(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        self.replace(BUILD, "board = tstboard1\n", "")
        self.assert_error("symbol-absent", BUILD, "tst_base:board is absent")

    def test_a_cited_node_id_that_no_longer_resolves_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        for path, identifier in ((DECISION, "DEC-TEST-001"), (FIRST, "REQ-TEST-001.C1"),
                                 (SECOND, "REQ-TEST-001.C2")):
            with self.subTest(identifier=identifier):
                content = read(self.root, path)
                os.remove(os.path.join(self.root, path))
                self.assert_error("node-unresolved", identifier, f"{identifier} does not resolve")
                self.assertEqual(1, run(self.root, "check").returncode)
                write(self.root, path, content)
                self.assertEqual("pass", self.check()["verdict"])

    def test_a_device_no_longer_leading_a_fitted_bullet_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        original = read(self.root, REFERENCE)
        for device, bullet in (("Tst pump", "- Tst pump, one only, with a Tst impeller\n"),
                               ("Two tst keys", "- Two tst keys (a pair)\n")):
            for name, changed in (
                ("removed", original.replace(bullet, "")),
                ("renamed", original.replace(f"- {device}", f"- {device}x")),
                ("not leading", original.replace(f"- {device}", f"- One {device}")),
                ("a longer name", original.replace(f"- {device}", f"- {device} bracket")),
                ("a compound name", original.replace(f"- {device}", f"- {device}-bracket")),
                ("moved under another heading",
                 original.replace(bullet, "").replace("Elsewhere", bullet + "Elsewhere")),
            ):
                with self.subTest(device=device, change=name):
                    write(self.root, REFERENCE, changed)
                    self.assert_error("device-not-fitted", REFERENCE, f'the device "{device}"')
                    self.assertEqual(1, run(self.root, "check").returncode)
                    write(self.root, REFERENCE, original)
                    self.assert_passes_once_regenerated()

    def test_a_device_name_ends_at_punctuation_or_at_the_end_of_its_bullet(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        original = read(self.root, REFERENCE)
        for ending in ("", ", one", " (one)", " — one", " -- one", " - one", ".", ": one"):
            with self.subTest(ending=ending):
                write(self.root, REFERENCE,
                      original.replace("- Tst pump, one only, with a Tst impeller", f"- Tst pump{ending}"))
                self.assertEqual("pass", self.check()["verdict"])

    def test_a_cited_heading_that_no_longer_exists_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A committed document that differs from regenerated output fails
        self.replace(REFERENCE, "## Heating and load", "## Heating, and load")
        self.assert_error("heading-missing", REFERENCE, "no heading")


class TheVerdictNamesDocumentSourceAndCommand(Project):
    def test_a_difference_is_reported_in_text_and_json_with_its_document_source_and_command(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(DECLARATION, "1500", "2500")
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        for words in (f"{ENUMERATION} DIFFERS", f"from {DECLARATION} (tst-band value)",
                      f"from {DECLARATION} (tst-band scaled)", "regenerate with: task docs:regenerate"):
            self.assertIn(words, text.stdout)
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        report = json.loads(machine.stdout)
        self.assertEqual("fail", report["verdict"])
        entry = report["documents"][0]
        self.assertEqual((ENUMERATION, "differs", "task docs:regenerate"),
                         (entry["document"], entry["status"], entry["command"]))
        # Only the substitutions that differ are named, not their neighbours on the line.
        self.assertEqual(
            {(DECLARATION, "tst-band value"), (DECLARATION, "tst-band scaled")},
            {(d["source"], d["locator"]) for d in entry["differences"]},
        )
        self.assertEqual([3, 3, 19], [d["line"] for d in entry["differences"]])

    def test_regeneration_reports_in_text_and_json_what_it_rewrote_and_from_where(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(PART, "TSTPART9", "TSTPART8")
        text = run(self.root, "regenerate")
        self.assertEqual(0, text.returncode, text.stdout)
        for words in (f"{SPECIFICATION} was REGENERATED", f"from {PART} (part)", "task docs:regenerate"):
            self.assertIn(words, text.stdout)
        self.replace(PART, "TSTPART8", "TSTPART7")
        report = json.loads(run(self.root, "regenerate", "--format", "json").stdout)
        entry = next(e for e in report["documents"] if e["document"] == SPECIFICATION)
        self.assertEqual("written", entry["status"])
        self.assertEqual([PART], [d["source"] for d in entry["differences"]])
        self.assertEqual("task docs:regenerate", entry["command"])

    def broken(self, path: str, how: str) -> None:
        full = os.path.join(self.root, path)
        os.remove(full)
        if how == "unreadable":
            os.makedirs(full)
        elif how == "malformed":
            write(self.root, path, b"\xff\xfe\x00")
        elif how == "empty":
            write(self.root, path, "  \n")

    def test_a_missing_unreadable_malformed_or_empty_source_each_has_its_own_message_naming_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        sources = (template(SPECIFICATION), DECLARATION, PARAMETERS, SOURCE, BUILD, REFERENCE, PART, DECISION)
        for path in sources:
            messages = []
            original = read(self.root, path)
            for how in ("missing", "unreadable", "malformed", "empty"):
                with self.subTest(source=path, how=how):
                    self.broken(path, how)
                    kind, source = f"source-{how}", path
                    # A node file that is not there is an id that does not resolve,
                    # and a folder in its place is not a node file.
                    if path == DECISION and how in ("missing", "unreadable"):
                        kind, source = "node-unresolved", "DEC-TEST-001"
                    error = self.assert_error(kind, source, source)
                    messages.append(error["message"])
                    text = run(self.root, "check")
                    self.assertEqual(1, text.returncode, text.stderr)
                    self.assertIn(error["message"], text.stdout)
                    self.assertIn(f"source: {source}", text.stdout)
                    self.assertIn("task docs:regenerate", text.stdout)
                    machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                    self.assertIn(error, machine["errors"])
                    regeneration = json.loads(run(self.root, "regenerate", "--format", "json").stdout)
                    self.assertIn(error, regeneration["errors"])
                    full = os.path.join(self.root, path)
                    if os.path.isdir(full):
                        os.rmdir(full)
                    write(self.root, path, original)
            if path != DECISION:
                self.assertEqual(4, len(set(messages)), messages)
        self.assertEqual("pass", self.check()["verdict"])

    def test_text_that_is_not_the_sources_form_is_malformed(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        cases = (
            (DECLARATION, "not a declaration\n", DECLARATION, "malformed at line 1"),
            (DECLARATION, "tst-band = 1 milli-c @x\ntst-band = 2 milli-c @x\n", DECLARATION, "declares tst-band 2 times"),
            (PART, "part: [unclosed\n", PART, "not YAML"),
            (PART, "- a list\n", PART, "holds no mapping"),
            (PART, "part: X\nlcsc: C1\n", PART, "must state part, lcsc"),
            (PART, "part: X\nlcsc: C1\npins: PA0\n", PART, "must state part, lcsc"),
            (PART, "part: 9\nlcsc: C1\npins: [PA0]\n", PART, "must state part, lcsc"),
            (PART, "part: X\nlcsc: C1\npins: [5]\n", PART, "must state part, lcsc"),
            (DECISION, "id: DEC-TEST-002\ntitle: other\n", DECISION, "its id is not DEC-TEST-001"),
            (SOURCE, "#define TST_ERROR 3.0f\n#define TST_ERROR 4.0f\n", SOURCE, "defines TST_ERROR 2 times"),
            (REFERENCE, "no headings\n", REFERENCE, "holds no heading"),
            (template(SPECIFICATION), "{{wrong|marker}}\n", template(SPECIFICATION), "is no marker"),
            (template(SPECIFICATION), "{{device|Tst pump\n", template(SPECIFICATION), "opened and not closed"),
            (template(SPECIFICATION), "part|part}}\n", template(SPECIFICATION), "closed and not opened"),
            (template(SPECIFICATION), "{{part|part}} lcsc}}\n", template(SPECIFICATION), "closed and not opened"),
            (template(SPECIFICATION), "{{path|}}\n", template(SPECIFICATION), "is no marker"),
            (template(SPECIFICATION), "{{device|Tst pump| }}\n", template(SPECIFICATION), "is no marker"),
            (template(SPECIFICATION), "{{machine|Heating and load|rated}}\n", template(SPECIFICATION),
             "one group is needed"),
        )
        for path, content, source, words in cases:
            with self.subTest(path=path, words=words):
                original = read(self.root, path)
                write(self.root, path, content)
                self.assert_error("source-malformed", source, words)
                write(self.root, path, original)

    def test_an_empty_or_blank_field_of_the_part_record_is_refused_naming_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        before = {document: read(self.root, document) for document in DOCUMENTS}
        for content, field in (
            ('part: ""\nlcsc: C1\npins: [PA0]\n', "part"),
            ('part: "  "\nlcsc: C1\npins: [PA0]\n', "part"),
            ('part: X\nlcsc: ""\npins: [PA0]\n', "lcsc"),
            ("part: X\nlcsc:\npins: [PA0]\n", "lcsc"),
            ('part: X\nlcsc: C1\npins: [PA0, ""]\n', "pins, entry 2"),
            ("part: X\nlcsc: C1\npins:\n  -\n", "pins, entry 1"),
            ("part: X\nlcsc: C1\npins: []\n", "pins"),
            ("part: X\nlcsc: C1\npins:\n", "pins"),
        ):
            with self.subTest(content=content):
                write(self.root, PART, content)
                self.assert_error("source-empty", PART, f"{PART} is empty in its field {field}")
                result = run(self.root, "regenerate")
                self.assertEqual(1, result.returncode)
                self.assertIn(f"is empty in its field {field}", result.stdout)
                self.assertEqual(before, {document: read(self.root, document) for document in DOCUMENTS})

    def test_no_marker_stands_for_a_blank(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        write(self.root, template(PURCHASE), "Ref\n{{row|Tst pump|Signal|AB123`( *)}}\n")
        self.assert_error("value-absent", ENUMERATION, "gives a blank for")

    def test_a_file_cited_in_a_templates_own_wording_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command regenerates all four documents from repository-held sources
        for cited, named in (
            ("see missing.md here", "missing.md"),
            ("see [it](evidence.md).", "evidence.md"),
            ("`firmware/src/gone.c:3`", "firmware/src/gone.c"),
            ("under hardware/nowhere", "hardware/nowhere"),
            ("the `photos/` folder", "photos/"),
            ("`tst.declaration`", "tst.declaration"),
        ):
            with self.subTest(cited=cited):
                write(self.root, template(SPECIFICATION), f"# S\n\n{cited}\n")
                self.assert_error("source-malformed", template(SPECIFICATION), f"it cites {named}")
        write(self.root, template(SPECIFICATION),
              "# S\n\n{{external|vendor_hal.h}}, {{path|evidence.md}}, I2C/UART, e.g. https://example.org/a.pdf\n")
        self.assert_passes_once_regenerated()
        self.assertIn("vendor_hal.h, evidence.md", read(self.root, SPECIFICATION))

    def test_an_unresolved_id_and_an_absent_symbol_have_messages_of_their_own(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        os.remove(os.path.join(self.root, DECISION))
        self.replace(HEADER, "TST_STEP_MS", "OTHER")
        text = run(self.root, "check").stdout
        self.assertIn("the cited node id DEC-TEST-001 does not resolve", text)
        self.assertIn(f"the cited firmware symbol TST_STEP_MS is absent from {HEADER}", text)
        kinds = {(e["kind"], e["source"]) for e in self.errors()}
        self.assertIn(("node-unresolved", "DEC-TEST-001"), kinds)
        self.assertIn(("symbol-absent", HEADER), kinds)

    def test_an_absent_value_a_missing_row_and_a_missing_graph_each_name_their_source(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(DECLARATION, "tst-band =", "tst-bond =")
        self.assert_error("value-absent", DECLARATION, "declares no tst-band")
        self.replace(DECLARATION, "tst-bond =", "tst-band =")
        self.replace(template(ENUMERATION), "| {{device|Tst pump}} |", "| Another |")
        self.assert_error("row-missing", ENUMERATION, "0 rows")
        shutil.rmtree(os.path.join(self.root, "specs"))
        self.assert_error("source-missing", "specs", "the requirement graph folder specs is missing")

    def test_a_failing_source_writes_no_document_at_all(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        before = {document: read(self.root, document) for document in DOCUMENTS}
        self.replace(PART, "TSTPART9", "TSTPART8")
        os.remove(os.path.join(self.root, PARAMETERS))
        result = run(self.root, "regenerate")
        self.assertEqual(1, result.returncode)
        self.assertIn("FAILED: nothing was written", result.stdout)
        self.assertEqual(before, {document: read(self.root, document) for document in DOCUMENTS})

    def test_a_missing_yaml_reader_is_reported_as_a_missing_tool(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        write(self.root, "shadow/yaml.py", "raise ImportError('absent')\n")
        result = run(self.root, "check", env={**os.environ, "PYTHONPATH": os.path.join(self.root, "shadow")})
        self.assertEqual(1, result.returncode)
        self.assertRegex(result.stderr, r"(?m)^CANNOT RUN \| PyYAML is needed")


class TheGeneratorListsWhatItReads(Project):
    EXPECTED = sorted((
        *DOCUMENTS, "firmware/tools/component_docs/", *(template(d) for d in DOCUMENTS),
        generator.GENERATOR, generator.TESTS, DECLARATION, PARAMETERS, SOURCE, HEADER, BUILD,
        REFERENCE, PART, REQUIREMENT, FIRST, SECOND, DECISION,
    ))

    def test_the_listing_holds_every_file_read_and_neither_evidence_nor_an_uncited_node(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        result = run(self.root, "reads")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.EXPECTED, result.stdout.splitlines())
        self.assertEqual(self.EXPECTED, json.loads(run(self.root, "reads", "--format", "json").stdout)["reads"])

    def test_a_listing_that_cannot_be_whole_fails_and_prints_no_part_of_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        os.remove(os.path.join(self.root, DECISION))
        result = run(self.root, "reads")
        self.assertEqual(1, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("DEC-TEST-001", result.stderr)
        machine = run(self.root, "reads", "--format", "json")
        self.assertEqual(1, machine.returncode)
        report = json.loads(machine.stdout)
        self.assertEqual("fail", report["verdict"])
        self.assertNotIn("reads", report)
        self.assertIn("node-unresolved", [error["kind"] for error in report["errors"]])


# --- The round's selection ---------------------------------------------------

DOCS_CHECK = "docs:check"
DOCS_READS = "docs:reads"
UNIT = "component document check, a unit of the host group,"


class RoundProject(unittest.TestCase):
    """A synthetic repository holding the synthetic project on its main, and a task
    runner whose document tasks run the real generator over it."""

    def setUp(self):
        self.repository = SyntheticRepository()
        self.addCleanup(self.repository.cleanup)
        root = self.repository.root
        self.repository.git("checkout", "-q", "main")
        for path, content in PROJECT.items():
            write(root, path, content)
        write(root, generator.GENERATOR, "# stands where the generator sits\n")
        self.assertEqual("pass", generator.run(root, write=True)["verdict"])
        self.repository.commit("the synthetic project")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "-B", "feature")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.log = os.path.join(scratch.name, "asked.log")
        self.fail = os.path.join(scratch.name, "failing")
        self.task = os.path.join(scratch.name, "task")
        with open(self.task, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                f'echo "$1" >> "{self.log}"\n'
                f'if [ -f "{self.fail}" ] && grep -qx "$1" "{self.fail}"; then exit 3; fi\n'
                f'case "$1" in\n'
                f'  {DOCS_READS}) exec "{sys.executable}" "{SCRIPT}" reads --root . ;;\n'
                f'  {DOCS_CHECK}) exec "{sys.executable}" "{SCRIPT}" check --root . ;;\n'
                "  fw:sweep)\n"
                '    while [ $# -gt 0 ]; do [ "$1" = "--changed-lines-result" ] && '
                'echo \'{"state": "skipped", "outcome": "skipped"}\' > "$2"; shift; done ;;\n'
                "esac\n"
                "exit 0\n"
            )
        os.chmod(self.task, os.stat(self.task).st_mode | stat.S_IEXEC)

    def gate(self, failing: tuple[str, ...] = (), env: dict | None = None):
        if os.path.exists(self.log):
            os.remove(self.log)
        with open(self.fail, "w", encoding="utf-8") as handle:
            handle.write("".join(f"{name}\n" for name in failing))
        arguments = [sys.executable, os.path.join(TOOLS, "round_gate.py"), "--task", self.task]
        for option, names in (("--host", HOST), ("--emulation", EMULATION), ("--board", BOARD)):
            for name in names:
                arguments += [option, name]
        arguments += ["--board-reads", "hw:reads", "--sweep", "fw:sweep",
                      "--docs", DOCS_CHECK, "--docs-reads", DOCS_READS]
        result = subprocess.run(
            arguments, cwd=self.repository.root, capture_output=True, text=True, check=False,
            env={**GIT_ENVIRONMENT, **(env or {})},
        )
        with open(self.log, encoding="utf-8") as handle:
            return result, handle.read().split()

    def closing(self, result) -> str:
        start = result.stdout.rfind("ROUND GATE ")
        self.assertGreaterEqual(start, 0, result.stdout)
        return result.stdout[start:]

    def assert_ran(self, path: str) -> str:
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn(DOCS_CHECK, asked)
        closing = self.closing(result)
        self.assertIn(f"The {UNIT} ran and passed (docs:check), because", closing)
        self.assertIn(f"    {path}", closing.split(f"The {UNIT}")[1])
        return closing


class TheRoundChecksTheDocumentsWhenWhatTheyReadChanges(RoundProject):
    def test_a_changed_read_path_runs_the_check_and_fails_the_round_on_a_difference(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, DECLARATION, PROJECT[DECLARATION].replace("1500", "2500"))
        result, asked = self.gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertEqual(HOST + [DOCS_CHECK], [a for a in asked if a not in ("hw:reads", DOCS_READS)])
        closing = self.closing(result)
        self.assertIn(f"ROUND GATE FAILED: the {UNIT} failed at docs:check", closing)
        self.assertIn(f"    {DECLARATION}", closing)
        self.assertIn("The emulation tier was NOT REACHED", closing)
        self.assertIn("The board tier was NOT REACHED", closing)
        self.assertIn("The mutation sweep was NOT REACHED", closing)
        self.assertIn(f"{ENUMERATION} DIFFERS", result.stdout)
        self.assertNotIn("PASSED:", closing)

    def test_a_hand_edited_document_runs_the_check_with_the_host_tier_skipped(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, SHEET, "by hand\n")
        result, asked = self.gate()
        self.assertEqual(1, result.returncode)
        self.assertEqual([DOCS_CHECK], [a for a in asked if a not in ("hw:reads", DOCS_READS)])
        self.assertIn("The host tier was correctly SKIPPED", self.closing(result))

    def test_a_changed_generator_file_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, generator.GENERATOR, "# changed\n")
        self.assert_ran(generator.GENERATOR)

    def test_a_new_template_file_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, "firmware/tools/component_docs/new.tmpl", "new\n")
        self.assert_ran("firmware/tools/component_docs/new.tmpl")

    def test_a_changed_cited_graph_node_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, DECISION, node("DEC-TEST-001", "Reworded"))
        self.assert_ran(DECISION)

    def test_a_deleted_cited_node_leaves_the_listing_unreadable_and_runs_the_check_which_names_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        os.remove(os.path.join(self.repository.root, DECISION))
        result, asked = self.gate()
        self.assertEqual(1, result.returncode)
        self.assertIn(DOCS_CHECK, asked)
        self.assertIn("could not list the files the document generator reads", self.closing(result))
        self.assertIn("DEC-TEST-001 does not resolve", result.stdout)

    def test_an_unrelated_changed_graph_node_does_not_run_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, UNRELATED, node("DEC-TEST-099", "Reworded"))
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn(DOCS_READS, asked)
        self.assertNotIn(DOCS_CHECK, asked)
        closing = self.closing(result)
        self.assertIn(f"The {UNIT} was correctly SKIPPED, because none of the 1 changed path(s)", closing)
        self.assertIn(f"    {UNRELATED}", closing.split(f"The {UNIT}")[1])

    def test_an_unreadable_listing_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, UNRELATED, node("DEC-TEST-099", "Reworded"))
        result, asked = self.gate(failing=(DOCS_READS,))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn(DOCS_CHECK, asked)
        self.assertIn("could not list the files the document generator reads", self.closing(result))
        self.assertIn(f"{DOCS_READS} exited with status 3", self.closing(result))

    def test_the_selection_code_and_the_task_runner_file_run_the_check_without_a_listing(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        for path in ("firmware/tools/round_gate.py", "firmware/tools/task_gate.py", "Taskfile.yml"):
            with self.subTest(path=path):
                write(self.repository.root, path, "changed\n")
                self.assert_ran(path)
                result, asked = self.gate()
                self.assertNotIn(DOCS_READS, asked)
                self.repository.git("checkout", "-q", "--", ".")

    def test_a_change_that_cannot_be_told_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        self.repository.git("update-ref", "-d", "refs/remotes/origin/main")
        result, asked = self.gate()
        self.assertIn(DOCS_CHECK, asked)
        self.assertIn(f"The {UNIT} ran and passed", self.closing(result))

    def test_an_empty_change_skips_the_check_without_a_listing(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn(DOCS_CHECK, asked)
        self.assertNotIn(DOCS_READS, asked)
        self.assertIn(f"The {UNIT} was correctly SKIPPED, because the branch changes nothing", self.closing(result))

    def test_a_host_failure_says_the_check_was_not_reached(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, DECLARATION, PROJECT[DECLARATION] + "\n")
        result, asked = self.gate(failing=("fw:check",))
        self.assertEqual(1, result.returncode)
        self.assertNotIn(DOCS_CHECK, asked)
        closing = self.closing(result)
        self.assertIn(f"The {UNIT} was NOT REACHED", closing)
        self.assertIn("it would have run, because", closing.split(f"The {UNIT}")[1])

    def test_a_later_failure_still_says_the_check_passed(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, DECLARATION, PROJECT[DECLARATION] + "\n")
        for failing in ("fw:emulate", "hw:verify", "fw:sweep", None):
            with self.subTest(failing=failing):
                write(self.repository.root, "hardware/m/board/board.kicad_pcb", "changed\n")
                result, asked = self.gate(failing=(failing,) if failing else ())
                self.assertEqual(1 if failing else 0, result.returncode, result.stdout + result.stderr)
                self.assertIn("fw:sweep" if failing in ("fw:sweep", None) else failing, asked)
                self.assertIn(f"The {UNIT} ran and passed (docs:check)", self.closing(result))

    def test_a_missing_yaml_reader_stops_the_round_naming_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        shadow = tempfile.TemporaryDirectory()
        self.addCleanup(shadow.cleanup)
        write(shadow.name, "yaml.py", "raise ImportError('absent')\n")
        write(self.repository.root, SHEET, "by hand\n")
        result, _ = self.gate(env={"PYTHONPATH": shadow.name})
        self.assertEqual(1, result.returncode)
        closing = self.closing(result)
        self.assertIn(f"the {UNIT} COULD NOT RUN at docs:check", closing)
        self.assertIn("    CANNOT RUN | PyYAML is needed", closing)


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
        (closure,) = task_commands(taskfile, "fw:host-closure")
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
            "a path the generator lists as read (`task docs:reads`", "the graph node files of the cited ids",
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
