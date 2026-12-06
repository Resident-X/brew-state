#!/usr/bin/env python3
"""The component documents are regenerated from their sources, checked, and selected by the round.

Every case is driven against a synthetic project in a temporary directory: a
machine record folder of its own holding four templates, a declared
configuration and a file cited as evidence, beside a requirement graph of
generic ids, a parameter description and a declaration, two firmware files, a
build configuration and a controller part record. Nothing here reads the real
documents or the real graph; the comparison of those is its own task.
"""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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
FOLDER = "docs/tst-machine"
ENUMERATION = f"{FOLDER}/controller-io.md"
SPECIFICATION = f"{FOLDER}/component-specification.md"
PURCHASE = f"{FOLDER}/controller-io-bom.csv"
SHEET = f"{FOLDER}/control-board-electrical-requirements.csv"
DOCUMENTS = (ENUMERATION, SPECIFICATION, PURCHASE, SHEET)
REFERENCE = f"{FOLDER}/reference-machine.md"
PART = "hardware/tst-machine/controller-part.yaml"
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
COMMAND = f"task docs:regenerate -- --machine {FOLDER}"


def template(document: str, folder: str = FOLDER) -> str:
    return f"{folder}/templates/{os.path.basename(document)}.tmpl"


def node(identifier: str, title: str, status: str = "active") -> str:
    return f"id: {identifier}\ntype: criterion\ntitle: {title}\nstatus: {status}\ntext: synthetic\n"


def marker(*fields: str) -> str:
    return "{{" + "|".join(fields) + "}}"


def p(path: str, name: str, field: str) -> str:
    return marker("param", path, name, field)


def fw(path: str, symbol: str, field: str) -> str:
    return marker("fw", path, symbol, field)


def pin(figure: str, *source: str) -> str:
    return marker("pin", figure, *source)


def rated(figure: str = "470", sentence: str = "Element rated 470 W.") -> str:
    return marker("quote", "machine", "Heating and load", figure, sentence)


def cell(channel: str, figure: str, sentence: str, column: str = "Signal") -> str:
    return marker("quote", "row", channel, column, figure, sentence)


POWER = pin("900", "param", PARAMETERS, "tst.power_w", "number")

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
    f"Names `{p(DECLARATION, 'tst-step', 'name')}`, `{fw(HEADER, 'TST_STEP_MS', 'name')}` and "
    f"`{p(PARAMETERS, 'tst.power_w', 'name')}`.\n"
    "Cites `REQ-TEST-001.C1` and `.C2`, and `DEC-TEST-001`.\n"
    "Part {{part|part}} ({{part|lcsc}}), {{part|pins}} pins.\n"
    "See [`{{path|reference-machine.md}}`]({{path|reference-machine.md}}) § {{section|Already\nfitted}}, "
    "§ {{section|Heating and load}}.\n"
    "Evidence {{path|evidence.md}}. Rating pending (not yet read).\n\n"
    f"At {POWER} W it draws about {{{{authored|3.9 A|derived}}}}; of {pin('2', 'part', 'pins')} pins one is spare.\n"
    f"The element is {rated()} W.\n\n"
    "| Channel | Signal | Count |\n"
    "| --- | --- | --- |\n"
    "| {{device|Tst pump}} | `AB123` driver | 2 (one each) |\n"
    "| {{device|Tst key|Two tst keys}} | contact closure | 3 keys |\n"
    f"| Tst heater | {rated()} W element. Held within ±{p(DECLARATION, 'tst-band', 'scaled')} C | 1 |\n"
)

SPECIFICATION_TEMPLATE = (
    "# Specification\n\n{{device|Tst pump}} follows `DEC-TEST-001`; part {{part|part}}.\n"
    f"It draws {rated()} W,\nthat is {rated()} W again, from {POWER} W.\n"
)
PURCHASE_TEMPLATE = (
    "Ref,Qty,Item\nP1,{{count|Tst pump}}," + cell("Tst pump", "AB123", "`AB123` driver") + " driver\n"
    "P2,1," + cell("Tst heater", "470", "470 W element.") + " W heater\n"
)
SHEET_TEMPLATE = (
    f"Ref,Qty,Serves\nE1,{pin('3', 'count', 'Tst key')},REQ-TEST-001\n"
    "E2,1," + cell("Tst heater", "470", "470 W element.") + " W\n"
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
               "A first sentence. Element\nrated 470 W. A last one.\n\n### Detail\n\nStill rated 470 W.\n\n"
               "## Other\n\nElsewhere rated 999 W.\n",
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
        [sys.executable, SCRIPT, action, "--root", root, "--machine", FOLDER, *extra],
        capture_output=True, text=True, check=False, env=env,
    )


def generate(root: str, write_documents: bool, folder: str = FOLDER) -> dict:
    return generator.run(root, write=write_documents, folder=folder)


class Project(unittest.TestCase):
    """A synthetic project whose four documents have just been regenerated."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        for path, content in PROJECT.items():
            write(self.root, path, content)
        report = generate(self.root, True)
        self.assertEqual("pass", report["verdict"], report["errors"])

    def replace(self, path: str, old: str, new: str) -> None:
        text = read(self.root, path)
        self.assertIn(old, text)
        write(self.root, path, text.replace(old, new))

    def documents(self) -> dict:
        return {document: read(self.root, document) for document in DOCUMENTS}

    def check(self) -> dict:
        return generate(self.root, False)

    def assert_differs(self, document: str, source: str) -> dict:
        report = self.check()
        self.assertEqual("fail", report["verdict"], report)
        self.assertEqual([], report["errors"])
        entry = next(e for e in report["documents"] if e["document"] == document)
        self.assertEqual("differs", entry["status"], report)
        self.assertIn(source, [d["source"] for d in entry["differences"]], entry)
        return entry

    def assert_passes_once_regenerated(self) -> None:
        report = generate(self.root, True)
        self.assertEqual("pass", report["verdict"], report["errors"])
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
        self.assertEqual(COMMAND, saying[0]["command"])
        return saying[0]

    def relied_on(self, kind: str) -> dict:
        """Every line each document relies on a failure of one kind at."""
        found: dict[str, list[int]] = {}
        for error in self.errors():
            if error["kind"] == kind:
                found.setdefault(error["document"], []).extend(error["lines"])
        return {document: sorted(lines) for document, lines in found.items()}


class OneCommandRendersAllFour(Project):
    def test_every_marker_renders_from_its_source_and_the_authored_wording_is_kept(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        self.assertEqual(
            "# Enumeration\n\n"
            "Band 1500 milli-c, that is 1.5 C, @document.\n"
            "Step account @estimated.\n"
            "Power 900 W, written 900.0 ~ 0.2.\n"
            f"Error `3.0f` (3) at `{SOURCE}:2`.\n"
            "Step 20 ms (50 Hz), board tstboard1.\n"
            "Names `tst-step`, `TST_STEP_MS` and `tst.power_w`.\n"
            "Cites `REQ-TEST-001.C1` and `.C2`, and `DEC-TEST-001`.\n"
            "Part TSTPART9 (C000001), 2 pins.\n"
            "See [`reference-machine.md`](reference-machine.md) § Already\nfitted, § Heating and load.\n"
            "Evidence evidence.md. Rating pending (not yet read).\n\n"
            "At 900 W it draws about 3.9 A; of 2 pins one is spare.\n"
            "The element is 470 W.\n\n"
            "| Channel | Signal | Count |\n| --- | --- | --- |\n"
            "| Tst pump | `AB123` driver | 2 (one each) |\n| Tst key | contact closure | 3 keys |\n"
            "| Tst heater | 470 W element. Held within ±1.5 C | 1 |\n",
            read(self.root, ENUMERATION),
        )
        self.assertEqual(
            "# Specification\n\nTst pump follows `DEC-TEST-001`; part TSTPART9.\n"
            "It draws 470 W,\nthat is 470 W again, from 900 W.\n", read(self.root, SPECIFICATION)
        )
        self.assertEqual("Ref,Qty,Item\nP1,2,AB123 driver\nP2,1,470 W heater\n", read(self.root, PURCHASE))
        self.assertEqual("Ref,Qty,Serves\nE1,3,REQ-TEST-001\nE2,1,470 W\n", read(self.root, SHEET))

    def test_regeneration_from_nothing_writes_all_four_and_a_second_run_changes_no_byte(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        first = self.documents()
        for document in DOCUMENTS:
            os.remove(os.path.join(self.root, document))
        # No engine and nothing else on the path: the files of the repository are all it needs.
        result = run(self.root, "regenerate", "--format", "json", env={**os.environ, "PATH": ""})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(["written"] * 4, [entry["status"] for entry in report["documents"]])
        self.assertEqual(first, self.documents())
        again = json.loads(run(self.root, "regenerate", "--format", "json").stdout)
        self.assertEqual(["current"] * 4, [entry["status"] for entry in again["documents"]])
        self.assertEqual(first, self.documents())

    def test_another_machine_folder_brings_its_own_templates_and_record(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        other = "docs/tst-other"
        shutil.copytree(os.path.join(self.root, FOLDER), os.path.join(self.root, other))
        write(self.root, "hardware/tst-other/controller-part.yaml", "part: OTHER7\nlcsc: C2\npins: [PB0, PB1]\n")
        self.replace(template(SPECIFICATION, other), "# Specification", "# Another specification")
        self.replace(f"{other}/reference-machine.md", "- Tst pump, one only", "- Tst pump, a second one")
        before = self.documents()
        report = generate(self.root, True, other)
        self.assertEqual("pass", report["verdict"], report["errors"])
        written = read(self.root, f"{other}/component-specification.md")
        self.assertTrue(written.startswith("# Another specification\n"), written)
        self.assertIn("part OTHER7.", written)
        self.assertEqual(f"task docs:regenerate -- --machine {other}", report["command"])
        self.assertEqual(before, self.documents())
        # The default folder is not read for a folder that is given.
        shutil.rmtree(os.path.join(self.root, other, "templates"))
        missing = generate(self.root, False, other)
        self.assertEqual(
            {template(document.replace(FOLDER, other), other) for document in DOCUMENTS},
            {error["source"] for error in missing["errors"] if error["kind"] == "source-missing"
             and error["source"].endswith(".tmpl")},
        )

    def test_line_endings_and_quoting_of_a_template_are_carried_byte_for_byte(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        write(self.root, template(SHEET), b'Ref,Qty\r\n"E,1","{{count|Tst key}} ""keys"""\r\n')
        self.assert_differs(SHEET, template(SHEET))
        self.assert_passes_once_regenerated()
        with open(os.path.join(self.root, SHEET), "rb") as handle:
            self.assertEqual(b'Ref,Qty\r\n"E,1","3 ""keys"""\r\n', handle.read())

    def test_an_anchor_holds_its_sentence_across_line_wrapping_and_with_a_separator_in_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        self.replace(REFERENCE, "Element\nrated 470 W.", "Element rated\n   470\nW.")
        self.assertEqual("pass", self.check()["verdict"])
        self.replace(REFERENCE, "## Other\n\n", "## Other\n\n| Tst lead | 12 A |\n\n")
        write(self.root, template(SHEET), marker("quote", "machine", "Other", "12", "| Tst lead | 12 A |") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("12\n", read(self.root, SHEET))

    def test_a_pin_holds_while_its_source_gives_the_same_number(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        write(self.root, template(SHEET), pin("900.00", "param", PARAMETERS, "tst.power_w", "value") + " "
              + pin("tstboard1", "fw", BUILD, "tst_base:board", "value") + " "
              + pin("TSTPART9", "part", "part") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("900.00 tstboard1 TSTPART9\n", read(self.root, SHEET))

    def test_a_count_takes_an_authored_addend_and_a_pin_may_write_it_in_words(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        write(self.root, template(SHEET), marker("count", "Tst key+1") + " "
              + pin("six", "count", "Tst pump+Tst key+1") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("4 six\n", read(self.root, SHEET))
        self.replace(template(ENUMERATION), "| 3 keys |", "| 4 keys |")
        self.assert_error("pin-differs", ENUMERATION, 'now gives "7"')
        write(self.root, template(SHEET), marker("count", "1+2") + "\n")
        self.assert_error("source-malformed", template(SHEET), "names no channel")

    def test_an_ini_section_name_is_written_from_its_setting(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        write(self.root, template(SHEET), fw(BUILD, "tst_base:board", "section") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("tst_base\n", read(self.root, SHEET))
        self.replace(BUILD, "[tst_base]", "[tst_other]")
        self.assert_error("symbol-absent", BUILD, "tst_base:board is absent")
        write(self.root, template(SHEET), fw(HEADER, "TST_STEP_MS", "section") + "\n")
        self.assert_error("source-malformed", template(SHEET), "has a section")

    def test_a_node_is_found_by_its_id_wherever_its_file_sits(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        os.makedirs(os.path.join(self.root, "specs/elsewhere/deeper"))
        os.rename(os.path.join(self.root, REQUIREMENT),
                  os.path.join(self.root, "specs/elsewhere/deeper/REQ-TEST-001.req.yaml"))
        self.assertEqual("pass", self.check()["verdict"])

    def test_every_cited_section_of_the_declared_configuration_is_written_with_its_marker(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        for unmarked in ("§ Supply", "§ {{section|Supply}}, § Heating and load"):
            with self.subTest(unmarked=unmarked):
                write(self.root, template(SPECIFICATION),
                      f"# S\n\nSee `{{{{path|reference-machine.md}}}}` {unmarked}.\n")
                error = self.assert_error("source-malformed", template(SPECIFICATION), "without a section marker")
                self.assertEqual([3], error["lines"])

    def test_a_device_name_ends_at_punctuation_or_at_the_end_of_its_bullet(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        original = read(self.root, REFERENCE)
        for ending in ("", ", one", " (one)", " — one", " -- one", " - one", ".", ": one"):
            with self.subTest(ending=ending):
                write(self.root, REFERENCE,
                      original.replace("- Tst pump, one only, with a Tst impeller", f"- Tst pump{ending}"))
                self.assertEqual("pass", self.check()["verdict"])

    def test_the_task_runner_declares_one_command_that_regenerates(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C1: One task-runner command renders all four documents from templates in the machine folder
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        for task, action in (("docs:regenerate", "regenerate"), ("docs:check", "check"), ("docs:reads", "reads")):
            (command,) = task_commands(taskfile, task)
            self.assertIn(f"tools/generate_component_docs.py {action} --root .", command)
            self.assertTrue(command.endswith("{{.CLI_ARGS}}"), command)
        default = generator.Machine()
        self.assertEqual("task docs:regenerate", default.command)
        self.assertEqual(f"{default.folder}/templates/", default.templates)
        self.assertEqual(
            [os.path.basename(document) for document in DOCUMENTS],
            [os.path.basename(document) for document in default.documents],
        )


class ASourceMovingAwayFails(Project):
    def test_a_hand_edit_to_each_of_the_four_documents_fails_and_passes_when_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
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
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        os.remove(os.path.join(self.root, SHEET))
        report = self.check()
        self.assertEqual("fail", report["verdict"])
        self.assertEqual(["current", "current", "current", "missing"], [e["status"] for e in report["documents"]])
        self.assert_passes_once_regenerated()

    def test_a_substituted_source_that_changes_fails_and_passes_once_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        changes = (
            ("declaration value", DECLARATION, "1500", "2500", ENUMERATION),
            ("declaration kind", DECLARATION, "tst-step @estimated", "tst-step @measured", ENUMERATION),
            ("description spread", PARAMETERS, "~ 0.2", "~ 0.3", ENUMERATION),
            ("part number", PART, "TSTPART9", "TSTPART8", SPECIFICATION),
            ("firmware value", HEADER, "20u", "25u", ENUMERATION),
            ("firmware source value", SOURCE, "3.0f", "4.0f", ENUMERATION),
            ("build setting", BUILD, "tstboard1", "tstboard2", ENUMERATION),
        )
        for name, path, old, new, document in changes:
            with self.subTest(change=name):
                self.replace(path, old, new)
                self.assert_differs(document, path)
                self.assertEqual(1, run(self.root, "check").returncode)
                self.assert_passes_once_regenerated()
                self.assertIn(new.split()[-1].rstrip("u"), read(self.root, document))

    def test_a_substituted_count_that_changes_passes_once_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.replace(template(ENUMERATION), "| 2 (one each) |", "| 4 (two each) |")
        self.assert_differs(PURCHASE, ENUMERATION)
        self.assert_passes_once_regenerated()
        self.assertIn("P1,4,AB123 driver\n", read(self.root, PURCHASE))

    def test_a_cited_firmware_line_that_moves_with_its_value_unchanged_fails_until_regenerated(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.replace(SOURCE, "/* a source */\n", "/* a source */\n\n")
        entry = self.assert_differs(ENUMERATION, SOURCE)
        self.assertEqual(["TST_ERROR line"], [d["locator"] for d in entry["differences"]])
        self.assert_passes_once_regenerated()
        self.assertIn(f"`{SOURCE}:3`", read(self.root, ENUMERATION))

    def test_a_pinned_value_whose_source_differs_fails_and_writes_nothing(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        before = self.documents()
        for name, path, old, new, figure, given in (
            ("parameter", PARAMETERS, "900.0", "950.0", "900", "950"),
            ("part record", PART, "  - PA1\n", "  - PA1\n  - PA2\n", "2", "3"),
            ("count", template(ENUMERATION), "| 3 keys |", "| 4 keys |", "3", "4"),
        ):
            with self.subTest(source=name):
                original = read(self.root, path)
                self.replace(path, old, new)
                source = ENUMERATION if name == "count" else path
                error = self.assert_error("pin-differs", source, f'the pinned figure "{figure}" no longer holds')
                self.assertIn(f'now gives "{given}"', error["message"])
                for action in ("check", "regenerate"):
                    self.assertEqual(1, run(self.root, action).returncode)
                self.assertEqual(before, self.documents())
                write(self.root, path, original)
                self.assert_passes_once_regenerated()

    def test_a_pinned_firmware_value_whose_source_differs_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, template(SHEET), pin("20", "fw", HEADER, "TST_STEP_MS", "number") + "\n")
        self.assert_passes_once_regenerated()
        self.replace(HEADER, "20u", "25u")
        self.assert_error("pin-differs", HEADER, 'now gives "25"')

    def test_an_anchored_sentence_that_is_absent_repeated_or_without_its_figure_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        for name, old, new, kind, words in (
            ("reworded", "rated 470 W. A last", "rated at 470 W. A last", "anchor-absent", "is absent from"),
            ("figure changed", "rated 470 W. A last", "rated 480 W. A last", "anchor-absent", "is absent from"),
            ("moved to another section", "Element\nrated 470 W. A last one.", "A last one.\n\n## Moved\n\n"
             "Element rated 470 W.", "anchor-absent", "is absent from"),
            ("repeated", "A last one.", "A last one. Element rated 470 W.", "anchor-ambiguous", "occurs 2 times"),
        ):
            with self.subTest(change=name):
                write(self.root, REFERENCE, original.replace(old, new))
                error = self.assert_error(kind, REFERENCE, words)
                self.assertIn('"Element rated 470 W."', error["message"])
                self.assertEqual(1, run(self.root, "check").returncode)
                write(self.root, REFERENCE, original)
                self.assertEqual("pass", self.check()["verdict"])
        for figure, sentence in (("999", "Element rated 470 W."), ("47", "Element rated 470 W."),
                                 ("70", "Element rated 470 W."), ("5", "Element rated 4.5 W."),
                                 ("4", "Element rated 4.5 W.")):
            with self.subTest(figure=figure, sentence=sentence):
                write(self.root, REFERENCE, original.replace("rated 470 W. A last", sentence[len("Element "):] + " A last"))
                write(self.root, template(SHEET), rated(figure, sentence) + "\n")
                self.assert_error("anchor-figure", REFERENCE, f'does not contain the figure "{figure}"')

    def test_an_anchored_enumeration_cell_that_moves_away_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, template(ENUMERATION))
        for name, old, new, kind, words in (
            ("reworded", "`AB123` driver |", "`AB999` driver |", "anchor-absent", "is absent from the Signal cell"),
            ("repeated", "`AB123` driver |", "`AB123` driver, `AB123` driver |", "anchor-ambiguous",
             "occurs 2 times"),
            ("moved to another cell", "| `AB123` driver | 2 (one each) |", "| driver | 2 `AB123` driver |",
             "anchor-absent", "is absent from the Signal cell"),
        ):
            with self.subTest(change=name):
                write(self.root, template(ENUMERATION), original.replace(old, new))
                self.assert_error(kind, ENUMERATION, words)
                write(self.root, template(ENUMERATION), original)
                self.assert_passes_once_regenerated()

    def test_a_substituted_value_inside_an_anchored_cell_sentence_fails_the_anchor(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, template(SHEET), cell("Tst heater", "1.5", "Held within ±1.5 C") + "\n")
        self.assert_passes_once_regenerated()
        self.replace(DECLARATION, "1500", "2500")
        self.assert_error("anchor-absent", ENUMERATION, '"Held within ±1.5 C"')

    def test_a_cited_node_id_that_is_unresolved_or_deprecated_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for path, identifier in ((DECISION, "DEC-TEST-001"), (FIRST, "REQ-TEST-001.C1"),
                                 (SECOND, "REQ-TEST-001.C2")):
            content = read(self.root, path)
            for how in ("removed", "deprecated"):
                with self.subTest(identifier=identifier, how=how):
                    if how == "removed":
                        os.remove(os.path.join(self.root, path))
                        self.assert_error("node-unresolved", identifier, f"{identifier} does not resolve")
                    else:
                        write(self.root, path, content.replace("status: active", "status: deprecated"))
                        error = self.assert_error("node-inactive", identifier, f"{identifier} is not active")
                        self.assertIn(f"{path} gives its status as deprecated", error["message"])
                    self.assertEqual(1, run(self.root, "check").returncode)
                    write(self.root, path, content)
                    self.assertEqual("pass", self.check()["verdict"])
        self.replace(UNRELATED, "status: active", "status: deprecated")
        self.assertEqual("pass", self.check()["verdict"])

    def test_a_cited_declaration_name_or_firmware_symbol_that_is_gone_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, template(SHEET), f"`{p(DECLARATION, 'tst-step', 'name')}` "
              f"`{p(PARAMETERS, 'tst.power_w', 'name')}` `{fw(HEADER, 'TST_STEP_MS', 'name')}`\n")
        self.assert_passes_once_regenerated()
        for path, old, new, kind, words in (
            (DECLARATION, "tst-step @", "tst-stride @", "value-absent", "declares no tst-step"),
            (PARAMETERS, "tst.power_w", "tst.watts_w", "value-absent", "declares no tst.power_w"),
            (HEADER, "TST_STEP_MS", "TST_STEP_US", "symbol-absent", "TST_STEP_MS is absent"),
        ):
            with self.subTest(path=path):
                original = read(self.root, path)
                self.replace(path, old, new)
                self.assert_error(kind, path, words)
                write(self.root, path, original)

    def test_a_setting_in_another_section_does_not_stand_for_the_cited_one(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.replace(BUILD, "board = tstboard1\n", "")
        self.assert_error("symbol-absent", BUILD, "tst_base:board is absent")

    def test_a_cited_heading_that_no_longer_exists_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        for old, new, words in (
            ("## Heating and load", "## Heating, and load", "no heading"),
            ("## Heating and load", "## Heating", "no heading"),
            ("## Heating and load", "## Heating, and load", '0 headings "Heating and load"'),
            ("## Other", "## Heating and load", '2 headings "Heating and load"'),
        ):
            with self.subTest(words=words, new=new):
                write(self.root, REFERENCE, original.replace(old, new))
                self.assert_error("heading-missing", REFERENCE, words)

    def test_a_device_no_longer_leading_a_fitted_bullet_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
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

    def test_a_cited_path_must_exist_and_its_content_is_not_read(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        cited = f"{FOLDER}/trace.log"
        write(self.root, cited, "observed\n")
        self.replace(template(SPECIFICATION), "from ", "see {{path|trace.log}}, from ")
        self.assert_passes_once_regenerated()
        write(self.root, cited, b"\xff\xfe not text at all")
        self.assertEqual("pass", self.check()["verdict"])
        write(self.root, cited, "")
        self.assertEqual("pass", self.check()["verdict"])
        os.remove(os.path.join(self.root, cited))
        self.assert_error("path-missing", "trace.log", "the cited path trace.log does not exist")

    def refused(self, wording: str, kind: str, words: str) -> dict:
        write(self.root, template(SPECIFICATION), f"# S\n\n{wording}\n")
        error = self.assert_error(kind, template(SPECIFICATION), words)
        self.assertEqual(1, run(self.root, "check").returncode)
        return error

    def test_a_known_declaration_name_or_symbol_outside_a_marker_is_refused_backticked_or_not(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording, name in (
            ("See `tst-step`.", "tst-step"), ("See tst-step here.", "tst-step"),
            ("See _tst-step_.", "tst-step"), ("A tst-step-like thing.", "tst-step"),
            ("See `tst.power_w`", "tst.power_w"), ("Ends with tst.power_w.", "tst.power_w"),
            ("Call TST_STEP_MS() now.", "TST_STEP_MS"), ("`TST_STEP_MS = 5`", "TST_STEP_MS"),
            ("Bare TST_ERROR here.", "TST_ERROR"), ("environment `tst_base`", "tst_base"),
            ("{{device|Tst pump}} and\n\ntst-band", "tst-band"),
            ("{{device|tst-band|Tst pump}}", "tst-band"),
        ):
            with self.subTest(wording=wording):
                line = 2 + len(wording.split("\n"))
                error = self.refused(wording, "unmarked-citation",
                                     f"symbol {name} stands outside a marker at line {line}")
                self.assertTrue(error["message"].startswith("unmarked citation"), error)
        text = run(self.root, "check")
        self.assertIn("ERROR [unmarked-citation]", text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn("unmarked-citation", [e["kind"] for e in machine["errors"]])
        self.refused("{{external|tst-step}}", "source-malformed", "a known declaration name or symbol, tst-step")

    def test_a_backticked_name_shaped_token_that_is_not_known_is_refused_as_unresolved(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording, name in (
            ("`tst-gone-band`", "tst-gone-band"), ("`tst_gone_run`", "tst_gone_run"),
            ("`tst_gone_run()`", "tst_gone_run"), ("`TST_GONE_2`", "TST_GONE_2"),
            ("`TST_GONE_MS = 5`", "TST_GONE_MS"),
        ):
            with self.subTest(wording=wording):
                self.refused(wording, "name-unresolved", f"`{name}` at template line 3 is unresolved")
        # A dotted name that is gone has the look of a file's, and is refused as one.
        for name in ("tst.gain", "tst.gone_w"):
            with self.subTest(name=name):
                self.refused(f"`{name}`", "source-malformed", f"it cites {name} without a path marker")

    def test_short_declared_words_prose_and_unbackticked_unknown_names_are_not_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, DECLARATION, read(self.root, DECLARATION) + "\nflow @estimated A short word.\n")
        write(self.root, BUILD, read(self.root, BUILD) + "\n[common]\nx = 1\n")
        # An unknown name without backticks cannot be told from prose.
        write(self.root, template(SPECIFICATION),
              "# S\n\nThe flow is common: `@estimated`, `board = x`, `PA3`, `R51`, `e.g.` x, TST_GONE_2, "
              "tst-gone-band, xTST_ERRORS.\n")
        self.assert_passes_once_regenerated()

    def test_a_definition_that_is_commented_out_or_disabled_is_absent(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, template(SHEET), fw(HEADER, "TST_STEP_MS", "number") + "\n")
        define = "#define TST_STEP_MS 20u\n"
        for disabled in (
            f"/*\n{define}*/\n", f"/* was:\n{define}   gone */\n", f"// {define}", f"// was \\\n{define}",
            f"#if 0\n{define}#endif\n", f"#if 0 /* off */\n#ifdef X\n{define}#endif\n#endif\n",
            f"#if 1\n#else\n{define}#endif\n", f"#if 0\n#elif 0\n{define}#endif\n",
            f"#if 0u\n{define}#endif\n", f"#if (0UL)\n{define}#endif\n", f"#if 0 && X\n{define}#endif\n",
            f"#if defined(X) && (0)\n{define}#endif\n", f"#if 1u\n#else\n{define}#endif\n",
            f"{define}#undef TST_STEP_MS\n", f"{define}#ifdef X\n  # undef TST_STEP_MS\n#endif\n",
        ):
            with self.subTest(disabled=disabled):
                write(self.root, HEADER, "#pragma once\n" + disabled)
                self.assert_error("symbol-absent", HEADER, "TST_STEP_MS is absent")
        for active in (
            f"#if 0\n#define TST_STEP_MS 99u\n#else\n{define}#endif\n",
            f"#if 0\n#elif defined(X)\n{define}#endif\n",
            f"#ifndef GUARD\n{define}#endif\n",
            f'const char *s = "/*";\n{define}',
            f"/* #if 0 */\n{define}",
            f"#if 0 || X\n{define}#endif\n", f"#if (0 || X) && Y\n{define}#endif\n",
            f"#if !(X && 0)\n{define}#endif\n", f"#undef TST_STEP_MS\n{define}",
            f"{define}#if 0\n#undef TST_STEP_MS\n#endif\n", f"{define}#undef TST_STEP_MS_OLD\n",
            "#define TST_STEP_MS /* ms */ 20u // each\n",
        ):
            with self.subTest(active=active):
                write(self.root, HEADER, "#pragma once\n" + active)
                self.assert_passes_once_regenerated()
                self.assertEqual("20\n", read(self.root, SHEET))

    def test_a_definition_continued_over_lines_is_read_whole_for_every_field(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, HEADER, "#pragma once\n#define \\\n    TST_STEP_MS \\\n    20u\n")
        write(self.root, template(SHEET), " ".join(
            fw(HEADER, "TST_STEP_MS", field) for field in ("value", "number", "hz", "line", "name")) + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("20u 20 50 2 TST_STEP_MS\n", read(self.root, SHEET))
        self.replace(HEADER, "    20u", "    25u")
        self.assert_differs(SHEET, HEADER)

    def anchored(self, original: str, figure: str, sentence: str) -> None:
        write(self.root, REFERENCE, original + f"\n## Figures\n\n{sentence}\n")
        write(self.root, template(SHEET), marker("quote", "machine", "Figures", figure, sentence) + "\n")

    def test_a_number_word_holds_a_figure_only_as_a_count_of_its_own(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        for figure, sentence in (
            ("2", "Twenty-two keys."), ("2", "Twenty two keys."), ("2", "Two hundred keys."),
            ("2", "Two thousand keys."), ("2", "Two million keys."), ("2", "Two dozen keys."),
            ("2", "Two and a half turns."), ("2", "Two-and-a-half turns."), ("2", "A hundred and two keys."),
            ("20", "Twenty-one keys."), ("twenty", "Twenty one keys."), ("twenty", "Twenty-first key."),
            ("5", "Twenty-five keys."), ("five", "Twenty-five keys."), ("5", "Minus five degrees."),
            ("5", "Negative five degrees."), ("five", "Minus five degrees."),
            ("4", "The fourth key."), ("4", "The 4th key."), ("1", "Twenty one keys."),
            ("1", "No one knows."), ("one", "No one knows."), ("1", "Any one of them."),
            ("1", "Every one of them."), ("1", "Some one else."), ("1", "The one fitted."),
        ):
            with self.subTest(figure=figure, sentence=sentence):
                self.anchored(original, figure, sentence)
                self.assert_error("anchor-figure", REFERENCE, f'does not contain the figure "{figure}"')
        for figure, sentence in (
            ("1", "Count: one."), ("1", "One pump is fitted."), ("1", "No pump, 1 gauge."),
            ("2", "Two microswitches, one on each knob."), ("5", "Ten switches, five signals."),
            ("10", "Ten switches, five signals."), ("20", "Twenty keys."), ("two", "A two-channel converter."),
            ("four", "A four-way connector."), ("two", "Leads are two-wire."), ("2", "2 (one per knob)"),
            ("five", "Five and the rest."), ("2", "One of two pumps."), ("2", "A two-way valve."),
        ):
            with self.subTest(held=figure, sentence=sentence):
                self.anchored(original, figure, sentence)
                self.assert_passes_once_regenerated()

    def test_a_figure_is_not_found_inside_a_comma_decimal_or_a_fraction(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        for figure, sentence in (
            ("5", "Rated 0,5 A."), ("0", "Rated 0,5 A."), ("3", "About 2/3 full."), ("2", "About 2/3 full."),
            ("3", "About 2\u20443 full."),
        ):
            with self.subTest(figure=figure, sentence=sentence):
                self.anchored(original, figure, sentence)
                self.assert_error("anchor-figure", REFERENCE, f'does not contain the figure "{figure}"')
        self.anchored(original, "5", "Pins 3, 5 and 7.")
        self.assert_passes_once_regenerated()

    def test_an_anchor_does_not_stand_in_what_is_struck_through_commented_out_or_fenced(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        write(self.root, template(SHEET), rated() + "\n")
        before = "A first sentence. Element\nrated 470 W. A last one."
        for text, kind in (
            ("~~Old.\n\nElement rated 470 W.\n\nGone.~~", "anchor-absent"),
            ("<!-- Element rated 470 W. -->", "anchor-absent"),
            ("<!--\n\nElement rated 470 W.\n\n-->", "anchor-absent"),
            ("```\nElement rated 470 W.\n```", "anchor-absent"),
            ("~~~text\n\nElement rated 470 W.\n~~~", "anchor-absent"),
            ("Rated approx. Element rated 470 W.", "anchor-unbounded"),
            ("As in e.g. Element rated 470 W.", "anchor-unbounded"),
        ):
            with self.subTest(text=text):
                write(self.root, REFERENCE, original.replace(before, text).replace("Still rated 470 W.", "Same."))
                self.assert_error(kind, REFERENCE, '"Element rated 470 W."')
        for text in (
            "```\ncode\n```\nElement rated 470 W.", "<!-- note -->\n\nElement rated 470 W.",
            "~~Old\n\ngone.~~\n\nElement rated 470 W.",
        ):
            with self.subTest(live=text):
                write(self.root, REFERENCE, original.replace(before, text).replace("Still rated 470 W.", "Same."))
                self.assert_passes_once_regenerated()
        for sentence, text in (
            ("Rated approx.", "Rated approx. 470 W."), ("470 W.", "Not approx. 470 W."),
        ):
            with self.subTest(sentence=sentence):
                write(self.root, REFERENCE, original + f"\n## Figures\n\n{text}\n")
                write(self.root, template(SHEET),
                      marker("quote", "machine", "Figures", "470" if "470" in sentence else "approx", sentence) + "\n")
                self.assert_error("anchor-unbounded", REFERENCE, "is only part of a sentence")
        self.anchored(original, "470", "Rated approx. 470 W.")
        self.assert_passes_once_regenerated()

    def test_an_id_hidden_by_what_is_joined_to_it_or_by_a_line_break_does_not_resolve(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording, token, words in (
            ("DEC-TEST-777-style", "DEC-TEST-777-style", "does not resolve"),
            ("DEC-TEST-001-style", "DEC-TEST-001-style", "does not resolve"),
            ("_DEC-TEST-777_", "_DEC-TEST-777_", "does not resolve"),
            ("pre-DEC-TEST-001", "pre-DEC-TEST-001", "does not resolve"),
            ("REQ-TEST-001.C9_", "REQ-TEST-001.C9_", "does not resolve"),
            ("REQ-TEST-001.C1-like", "REQ-TEST-001.C1-like", "does not resolve"),
            ("REQ-TEST-001.C1 and `.C9-like`", "REQ-TEST-001.C9-like", "does not resolve"),
            ("REQ-TEST-001.C1 and _.C2_", "REQ-TEST-001.C2_", "does not resolve"),
            ("DEC-TEST-\n777", "DEC-TEST", "split across a line break"),
            ("DEC-\nTEST-777", "DEC-", "split across a line break"),
            ("DEC-TEST\n-777", "DEC-TEST", "split across a line break"),
            ("REQ-TEST-001.\nC9", "REQ-TEST-001", "split across a line break"),
            ("DEC\n-TEST-001", "DEC", "split across a line break"),
            ("xDEC-TEST-777", "xDEC-TEST-777", "does not resolve"),
            ("7DEC-TEST-001", "7DEC-TEST-001", "does not resolve"),
            ("XDEC-TEST-001", "XDEC-TEST-001", "does not resolve"),
        ):
            with self.subTest(wording=wording):
                write(self.root, template(SPECIFICATION), f"# S\n\n{wording}\n")
                self.assertIn(words, self.assert_error("node-unresolved", token, words)["message"])
                self.assertEqual(1, run(self.root, "check").returncode)
        write(self.root, template(SPECIFICATION),
              "# S\n\n`REQ-TEST-001.C1`-`.C2`, REQ-TEST-001.C1\u2013.C2, DEC-TEST-001.\n- item, ARM-BASED, DEC-TEST-001\n")
        self.assert_passes_once_regenerated()

    def test_a_file_cited_in_a_templates_own_wording_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for cited, named in (
            ("see missing.md here", "missing.md"),
            ("see [it](evidence.md).", "evidence.md"),
            ("`firmware/src/gone.c:3`", "firmware/src/gone.c"),
            ("under hardware/nowhere", "hardware/nowhere"),
            ("the `photos/` folder", "photos/"),
            ("`other.declaration`", "other.declaration"),
            ("gone.cpp", "gone.cpp"), ("gone.png", "gone.png"), ("`startup_tst.s`", "startup_tst.s"),
            ("host www.tst.example did not answer", "www.tst.example"),
        ):
            with self.subTest(cited=cited):
                self.refused(cited, "source-malformed", f"it cites {named}")
        write(self.root, template(SPECIFICATION),
              "# S\n\n{{external|vendor_hal.h}}, {{path|evidence.md}}, I2C/UART, e.g. i.e. 4.36 A, 3.0-3.6V, "
              "1.2\u20131.4V, https://example.org/a.pdf\n")
        # The figures among them are figures, and none of them is read as a file's name.
        self.assertEqual({"figure-undeclared"}, {error["kind"] for error in self.errors()})
        write(self.root, template(SPECIFICATION),
              "# S\n\n{{external|vendor_hal.h}}, {{path|evidence.md}}, I2C/UART, e.g. i.e. "
              "{{authored|4.36 A|derived}}, {{authored|3.0-3.6V|datasheet}}, "
              "{{authored|1.2\u20131.4V|datasheet}}, https://example.org/a.pdf\n")
        self.assert_passes_once_regenerated()
        self.assertIn("vendor_hal.h, evidence.md", read(self.root, SPECIFICATION))

    def test_the_external_marker_refuses_a_path_of_the_repository(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for name in (
            "firmware/src/gone.c", "hardware/nowhere", "firmware/src/tst.c", "evidence.md",
            "./firmware/src/gone.c", "../firmware/src/gone.c", "../../firmware/src/gone.c",
            "x/../firmware/src/gone.c", "firmware/./src/gone.c", "./gone.c",
        ):
            with self.subTest(name=name):
                self.refused(marker("external", name), "source-malformed", f"a path of the repository, {name}")

    def test_the_external_marker_refuses_a_name_shaped_like_a_path_whether_or_not_it_is_there(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for name in (
            "gone/thing", "notes/tst-gone", "gone/", "gone.md", "Gone.CSV", "gone.yaml", "gone.py",
            "gone.c", "gone.json", "gone.png", "gone.declaration", "gone.kicad_pcb",
        ):
            with self.subTest(name=name):
                self.refused(marker("external", name), "source-malformed", f"a path of the repository, {name}")
        write(self.root, template(SPECIFICATION),
              "# S\n\n{{external|vendor_hal.h}}, {{external|startup_vendor.s}}, {{external|vendor.example}}.\n")
        self.assert_passes_once_regenerated()

    def test_a_path_marker_writes_its_target_or_the_targets_trailing_part(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for shown, target in (("firmware/src/gone.c", "evidence.md"), ("st.c", SOURCE), ("other.c", SOURCE)):
            with self.subTest(shown=shown):
                self.refused(marker("path", shown, target), "source-malformed", "or its trailing part")
        write(self.root, template(SPECIFICATION), " ".join(
            marker("path", shown, target) for shown, target in
            (("tst.c", SOURCE), ("src/tst.c", SOURCE), ("src/", "firmware/src"), (SOURCE, SOURCE))) + "\n")
        self.assert_passes_once_regenerated()

    def test_a_bullet_section_or_heading_that_stands_only_in_a_comment_or_fence_is_absent(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        pump = "- Tst pump, one only, with a Tst impeller\n"
        start, end = original.index("## Heating and load"), original.index("## Other")
        heating = original[start:end]
        fitted = original[original.index("## Already fitted"):start]
        hidden = (("<!--\n", "-->\n"), ("```\n", "```\n"), ("~~~text\n", "~~~\n"), ("~~", "~~\n"))
        for opening, closing in hidden:
            for name, part, expected in (
                ("bullet", pump, (("device-not-fitted", 'the device "Tst pump"'),)),
                ("anchored section", heating, (("heading-missing", '0 headings "Heating and load"'),
                                               ("heading-missing", 'cites "§ Heating and load"'))),
                ("fitted section", fitted, (("heading-missing", 'no "Already fitted" heading'),)),
            ):
                if opening == "~~" and name != "bullet":
                    part_hidden = opening + part.rstrip("\n") + closing
                elif opening == "~~":
                    part_hidden = "- ~~" + part[2:].rstrip("\n") + "~~\n"
                else:
                    part_hidden = opening + part + closing
                with self.subTest(hidden=opening, part=name):
                    write(self.root, REFERENCE, original.replace(part, part_hidden))
                    for kind, words in expected:
                        self.assert_error(kind, REFERENCE, words)
                    text = run(self.root, "check")
                    self.assertEqual(1, text.returncode, text.stdout)
                    machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                    self.assertEqual("fail", machine["verdict"])
        for opening, closing in hidden[:3]:
            gone = f"{original}\n{opening}## Gone\n{closing}"
            with self.subTest(heading_only_in=opening):
                write(self.root, REFERENCE, gone)
                write(self.root, template(SHEET), marker("section", "Gone") + "\n")
                self.assert_error("heading-missing", REFERENCE, 'cites "§ Gone"')
        # Nor does a hidden copy of a heading make two of it.
        write(self.root, template(SHEET), SHEET_TEMPLATE)
        write(self.root, REFERENCE, original + "\n<!--\n## Heating and load\n\nOld.\n-->\n")
        self.assert_passes_once_regenerated()

    def test_an_enumeration_row_that_stands_only_in_a_comment_or_fence_is_absent(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        row = "| {{device|Tst pump}} | `AB123` driver | 2 (one each) |\n"
        for opening, closing in (("<!--\n", "-->\n"), ("```\n", "```\n")):
            with self.subTest(hidden=opening):
                write(self.root, template(ENUMERATION), ENUMERATION_TEMPLATE.replace(row, opening + row + closing))
                self.assert_error("row-missing", ENUMERATION, "0 rows whose channel starts 'Tst pump'")

    def test_a_wrapped_or_stray_backtick_hides_no_later_unknown_token(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording, line in (
            ("a `wrapped\nspan` and `tst_gone_symbol` b", 4),
            ("a ` and `tst_gone_symbol` b", 3),
            ("a `and\ntst_gone_symbol` b", 4),
            ("a `x` stray ` then\n`tst_gone_symbol` b", 4),
            ("- item `wrapped\n  span` and `tst_gone_symbol`", 4),
        ):
            with self.subTest(wording=wording):
                self.refused(wording, "name-unresolved", f"`tst_gone_symbol` at template line {line} is unresolved")
        # A stray backtick reaches no further than its paragraph, list item or table row.
        write(self.root, template(SPECIFICATION),
              "# S\n\nA stray ` here.\n\nProse zero-cross and `x`.\n- a stray `\n- zero-cross `x`\n"
              "A `wrapped\nspan`, zero-cross and `y`.\n")
        self.assert_passes_once_regenerated()
        # Nor does one pair with another in a later record of a CSV template.
        write(self.root, template(SHEET), "r1,a ` stray\nr2,`tst_gone_symbol`\nr3,b ` stray\n")
        self.assert_error("name-unresolved", template(SHEET), "`tst_gone_symbol` at template line 2")

    def test_a_mixed_case_name_with_an_underscore_or_written_as_a_call_is_refused_unless_known(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for name, wording in (
            ("HAL_TST_WritePin", "`HAL_TST_WritePin`"), ("Tst_Gone", "`Tst_Gone`"), ("TST_gone", "`TST_gone`"),
            ("tstGoneSymbol", "`tstGoneSymbol()`"),
        ):
            with self.subTest(wording=wording):
                self.refused(wording, "name-unresolved", f"`{name}` at template line 3 is unresolved")
        write(self.root, template(SPECIFICATION),
              "# S\n\n`tstGoneSymbol`, `memcpy()`, `TstGone`, `{{external|HAL_TST_WritePin}}` and "
              "`{{external|tstGoneSymbol}}()`.\n")
        self.assert_passes_once_regenerated()

    def test_an_empty_term_of_a_count_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording in ("{{count|Tst pump+}}", "{{count|+Tst pump}}", "{{count|Tst pump+ +1}}",
                        pin("2", "count", "Tst pump+")):
            with self.subTest(wording=wording):
                self.refused(wording, "source-malformed", "a count marker has an empty term")

    def test_a_digit_anchor_holds_a_number_word_hyphenated_to_a_noun(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        for figure, sentence in (
            ("2", "Thermistors on two-wire leads."), ("2", "Thermistors on two wire leads."),
            ("3", "A three-phase supply."), ("two", "Thermistors on two-wire leads."),
            ("1", "A one-way vent."), ("1", "A one-second pause."),
        ):
            with self.subTest(held=figure, sentence=sentence):
                self.anchored(original, figure, sentence)
                self.assert_passes_once_regenerated()
        for figure, sentence in (
            ("2", "Twenty-two-wire loom."), ("2", "A two-hundred-way strip."), ("2", "A two-dozen-way strip."),
            ("2", "A two-and-a-half-turn pot."), ("2", "Two-thirds full."), ("two", "Two-thirds full."),
            ("2", "Two thirds full."), ("3", "A three-quarter-inch pipe."), ("1", "A one-third share."),
            ("1", "The one-way vent."), ("2", "A minus two-point swing."), ("20", "The twenty-third key."),
        ):
            with self.subTest(figure=figure, sentence=sentence):
                self.anchored(original, figure, sentence)
                self.assert_error("anchor-figure", REFERENCE, f'does not contain the figure "{figure}"')
        sentence = "Thermistors on two-wire leads."
        write(self.root, REFERENCE, original + f"\n## Figures\n\n{sentence}\n")
        write(self.root, template(SHEET), "NTC " + marker("quote", "machine", "Figures", "2", sentence) + "-wire\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("NTC 2-wire\n", read(self.root, SHEET))
        self.replace(REFERENCE, "two-wire", "three-wire")
        self.assert_error("anchor-absent", REFERENCE, "is absent from")

    def test_an_anchor_that_is_only_part_of_a_sentence_or_is_struck_through_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        write(self.root, template(SHEET), rated() + "\n")
        before = "A first sentence. Element\nrated 470 W. A last one."
        for text, kind in (
            ("Spare Element rated 470 W.", "anchor-unbounded"),
            ("Spare\nElement rated 470 W.", "anchor-unbounded"),
            ("Note: Element rated 470 W.", "anchor-unbounded"),
            ("~~Element rated 470 W.~~ Now 480 W.", "anchor-absent"),
            ("Old. ~~Gone. Element rated 470 W. Too.~~", "anchor-absent"),
        ):
            with self.subTest(text=text):
                write(self.root, REFERENCE, original.replace(before, text))
                self.assert_error(kind, REFERENCE, '"Element rated 470 W."')
        once = original.replace("Still rated 470 W.", "Still the same.")
        for figure, sentence in (("470", "470"), ("470", "rated 470 W."), ("470", "Element rated 470")):
            with self.subTest(fragment=sentence):
                write(self.root, REFERENCE, once)
                write(self.root, template(SHEET), rated(figure, sentence) + "\n")
                self.assert_error("anchor-unbounded", REFERENCE, "is only part of a sentence")
        write(self.root, template(SHEET), rated() + "\n")
        for text in (
            "Intro:\n- Element rated 470 W.", "**Element rated 470 W.** More.", "Done.** Element rated 470 W.",
            "| a | Element rated 470 W. |", "Lead\n\nElement rated 470 W.\n\nTail", "~~Old.~~ Element rated 470 W.",
        ):
            with self.subTest(bounded=text):
                write(self.root, REFERENCE, original.replace(before, text))
                self.assert_passes_once_regenerated()
        write(self.root, REFERENCE, original)
        write(self.root, template(SHEET), cell("Tst heater", "470", "470 W element") + "\n")
        self.assert_passes_once_regenerated()
        write(self.root, template(SHEET), cell("Tst heater", "470", "W element.") + "\n")
        self.assert_error("anchor-unbounded", ENUMERATION, "is only part of a sentence")

    def test_an_anchored_figure_is_not_part_of_a_longer_or_signed_number(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        original = read(self.root, REFERENCE)
        def anchored(figure: str, sentence: str) -> None:
            write(self.root, REFERENCE, original + f"\n## Figures\n\n{sentence}\n")
            write(self.root, template(SHEET), marker("quote", "machine", "Figures", figure, sentence) + "\n")
        for figure, sentence in (
            ("470", "Rated 1,470 W."), ("287", "Stock of 3 287."), ("3", "Stock of 3 287."),
            ("1", "Rated 1,470 W."), ("40", "Down to -40 C."), ("40", "Down to \u221240 C."),
            ("ten", "It is often so."), ("3", "Rated 3.5 W."),
        ):
            with self.subTest(figure=figure, sentence=sentence):
                anchored(figure, sentence)
                self.assert_error("anchor-figure", REFERENCE, f'does not contain the figure "{figure}"')
        for figure, sentence in (
            ("40", "From 9-40 C."), ("1,470", "Rated 1,470 W."), ("-40", "Down to -40 C."),
            ("253", "Span 216\u2013253 V."), ("2", "Two microswitches."), ("five", "Ten switches, 5 signals."),
            ("ten", "Ten switches."), ("nine", "A nine-way harness."),
        ):
            with self.subTest(held=figure, sentence=sentence):
                anchored(figure, sentence)
                self.assert_passes_once_regenerated()

WIRING = f"{FOLDER}/wiring/tst-wiring.md"
WIRING_TEXT = (
    "# Tst wiring\n\n## Tst coil\n\n"
    "Measured cold. The inrush is at most 143.3 mA\nfor one half-cycle. It is quiet after.\n\n"
    "Twice said 7 V. Twice said 7 V.\n\n"
    "~~The struck coil drew 55 mA.~~\n\n```\nThe fenced coil drew 66 mA.\n```\n\n"
    "| Contact | Resistance |\n| --- | --- |\n| one | 2.5 kohm cold |\n\n"
    "## Tst other\n\nAnother coil drew 88 mA.\n"
)
INRUSH = "The inrush is at most 143.3 mA for one half-cycle."


def wired(figure: str = "143.3", sentence: str = INRUSH, heading: str = "Tst coil",
          file: str = "wiring/tst-wiring.md") -> str:
    return marker("quote", "file", file, heading, figure, sentence)


class AFigureFromAnotherProseFileIsAnchored(Project):
    def setUp(self):
        super().setUp()
        write(self.root, WIRING, WIRING_TEXT)
        self.drawn(wired() + " mA, " + wired("2.5", "one | 2.5 kohm cold") + " kohm")
        self.assert_passes_once_regenerated()

    def drawn(self, wording: str) -> None:
        write(self.root, template(SPECIFICATION), f"# S\n\n{wording}\n")

    def failing(self, kind: str, source: str, words: str) -> None:
        """The failure, in the report and in what the command prints as text and as JSON."""
        self.assert_error(kind, source, words)
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        for said in (f"ERROR [{kind}] {SPECIFICATION}", f"source: {source}", f"regenerate with: {COMMAND}"):
            self.assertIn(said, text.stdout)
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        self.assertIn(
            (kind, SPECIFICATION, source, COMMAND),
            [(e["kind"], e["document"], e["source"], e["command"]) for e in json.loads(machine.stdout)["errors"]],
        )

    def test_the_figure_is_written_from_its_sentence_in_a_section_or_cell(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.assertIn("143.3 mA, 2.5 kohm", read(self.root, SPECIFICATION))
        self.assertEqual(0, run(self.root, "check").returncode)

    def test_a_figure_changed_in_the_prose_file_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(WIRING, "143.3", "150.0")
        self.failing("anchor-absent", WIRING, f'section "Tst coil" of {WIRING}')

    def test_each_way_the_anchor_cannot_hold_is_a_failure_of_its_own_kind(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for wording, kind, words in (
            (wired(heading="Tst gone"), "heading-missing", 'has 0 headings "Tst gone"'),
            (wired(sentence="The inrush is 143.3 mA."), "anchor-absent", "is absent from"),
            (wired(heading="Tst other"), "anchor-absent", 'section "Tst other"'),
            (wired("55", "The struck coil drew 55 mA."), "anchor-absent", "is absent from"),
            (wired("66", "The fenced coil drew 66 mA."), "anchor-absent", "is absent from"),
            (wired("7", "Twice said 7 V."), "anchor-ambiguous", "occurs 2 times"),
            (wired(sentence="at most 143.3 mA"), "anchor-unbounded", "is only part of a sentence"),
            (wired("43.3"), "anchor-figure", 'does not contain the figure "43.3"'),
        ):
            with self.subTest(wording=wording):
                self.drawn(wording)
                self.failing(kind, WIRING, words)

    def test_a_heading_that_stands_twice_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, WIRING, WIRING_TEXT + "\n## Tst coil\n\nAgain.\n")
        self.failing("heading-missing", WIRING, 'has 2 headings "Tst coil"')

    def test_a_missing_or_empty_prose_file_fails_naming_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, WIRING, "\n")
        self.failing("source-empty", WIRING, "is empty")
        os.remove(os.path.join(self.root, WIRING))
        self.failing("source-missing", WIRING, "is missing")

    def test_a_quote_of_no_source_of_the_machines_folder_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for file, words in (
            ("../../firmware/tst.ini", "no file of the machine's folder"),
            ("/etc/tst.md", "no file of the machine's folder"),
            ("component-specification.md", "a generated document or a template"),
            ("wiring/../controller-io.md", "a generated document or a template"),
            ("templates/component-specification.md.tmpl", "a generated document or a template"),
        ):
            with self.subTest(file=file):
                self.drawn(wired(file=file))
                self.failing("source-malformed", template(SPECIFICATION), words)

    def test_a_quote_with_a_field_missing_is_no_marker(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.drawn(marker("quote", "file", "wiring/tst-wiring.md", "Tst coil", "143.3"))
        self.failing("source-malformed", template(SPECIFICATION), "is no marker")

    def test_the_prose_file_is_listed_as_read_so_a_change_to_it_selects_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        result = run(self.root, "reads")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn(WIRING, result.stdout.splitlines())
        machine = run(self.root, "reads", "--format", "json")
        self.assertIn(WIRING, json.loads(machine.stdout)["reads"])
        self.assertTrue(round_gate.reads_listed(WIRING, result.stdout.splitlines()))


BUS = "firmware/src/tst_bus.h"
BUS_TEXT = "#pragma once\n#define TST_BUS_MHZ 2u\n"
DIVISION = f"{FOLDER}/tst-division.md"
DIVISION_TEXT = "# Tst division\n\n## Tst bus\n\nThe bus runs at the 2 MHz the firmware sets.\n"
BUS_SENTENCE = "The bus runs at the 2 MHz the firmware sets."


def bus_quote(sentence: str = BUS_SENTENCE, *drawn: str) -> str:
    return marker("quote", "file", "tst-division.md", "Tst bus",
                  *(drawn or ("fw", BUS, "TST_BUS_MHZ", "number", "MHz")), sentence)


class AQuotedFigureDrawnFromTheFirmware(Project):
    """A prose file quoted for a clock whose figure is drawn from the firmware's
    own value, beside a specification that pins the same value."""

    def setUp(self):
        super().setUp()
        write(self.root, BUS, BUS_TEXT)
        write(self.root, DIVISION, DIVISION_TEXT)
        self.drawn(f"Run at {bus_quote()}.")
        self.assert_passes_once_regenerated()

    def drawn(self, wording: str) -> None:
        write(self.root, template(PURCHASE), f"Ref,Qty,Item\nB1,1,\"{wording}\"\n")

    def pinned(self) -> None:
        write(self.root, template(SPECIFICATION),
              f"# S\n\nThe bus runs at {pin('2', 'fw', BUS, 'TST_BUS_MHZ', 'number')} MHz.\n")

    def failing(self, document: str, kind: str, source: str, words: str) -> None:
        """The failure, in the report and in what the command prints as text and as JSON."""
        self.assert_error(kind, source, words)
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        for said in (f"ERROR [{kind}] {document}", f"source: {source}", f"regenerate with: {COMMAND}"):
            self.assertIn(said, text.stdout)
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        self.assertIn(
            (kind, document, source, COMMAND),
            [(e["kind"], e["document"], e["source"], e["command"]) for e in json.loads(machine.stdout)["errors"]],
        )

    def test_the_figure_is_written_from_the_firmware_while_the_quoted_file_agrees(self):
        # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
        self.assertEqual('Ref,Qty,Item\nB1,1,"Run at 2 MHz."\n', read(self.root, PURCHASE))
        self.pinned()
        self.assert_passes_once_regenerated()
        self.assertEqual(0, run(self.root, "check").returncode)
        self.assertEqual("pass", json.loads(run(self.root, "check", "--format", "json").stdout)["verdict"])
        # Firmware, quoted file and the quote's sentence moved together still agree.
        self.replace(BUS, "TST_BUS_MHZ 2u", "TST_BUS_MHZ 4u")
        self.replace(DIVISION, "the 2 MHz", "the 4 MHz")
        self.drawn(f"Run at {bus_quote(BUS_SENTENCE.replace('2 MHz', '4 MHz'))}.")
        write(self.root, template(SPECIFICATION),
              f"# S\n\nThe bus runs at {pin('4', 'fw', BUS, 'TST_BUS_MHZ', 'number')} MHz.\n")
        self.assert_passes_once_regenerated()
        self.assertEqual('Ref,Qty,Item\nB1,1,"Run at 4 MHz."\n', read(self.root, PURCHASE))

    def test_a_firmware_clock_change_fails_the_specifications_pin_and_the_quote(self):
        # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
        self.pinned()
        self.assert_passes_once_regenerated()
        self.replace(BUS, "TST_BUS_MHZ 2u", "TST_BUS_MHZ 4u")
        self.failing(SPECIFICATION, "pin-differs", BUS, 'the pinned figure "2" no longer holds')
        self.failing(PURCHASE, "anchor-figure", DIVISION, 'does not contain the figure "4 MHz"')

    def test_a_quoted_file_stating_another_clock_than_the_firmwares_fails(self):
        # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
        assumed = BUS_SENTENCE.replace("2 MHz", "1 MHz")
        self.replace(DIVISION, BUS_SENTENCE, assumed)
        self.failing(PURCHASE, "anchor-absent", DIVISION, "is absent from")
        # The quote's sentence edited to match the file is still held to the firmware.
        self.drawn(f"Run at {bus_quote(assumed)}.")
        self.failing(PURCHASE, "anchor-figure", DIVISION, 'does not contain the figure "2 MHz"')

    def test_a_drawn_figure_takes_only_a_figure_field_and_every_field(self):
        # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
        self.drawn(bus_quote(BUS_SENTENCE, "fw", BUS, "TST_BUS_MHZ", "line", "MHz"))
        self.failing(PURCHASE, "source-malformed", template(PURCHASE), "line, which is no figure")
        self.drawn(bus_quote(BUS_SENTENCE, "fw", BUS, "TST_BUS_MHZ", "number"))
        self.failing(PURCHASE, "source-malformed", template(PURCHASE), "is no marker")
        self.drawn(bus_quote(BUS_SENTENCE, "fw", BUS, "TST_GONE", "number", "MHz"))
        self.failing(PURCHASE, "symbol-absent", BUS, "TST_GONE")

    def test_the_drawn_firmware_file_is_listed_as_read_and_its_symbol_is_a_known_name(self):
        # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
        result = run(self.root, "reads")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn(BUS, result.stdout.splitlines())
        self.assertIn(BUS, json.loads(run(self.root, "reads", "--format", "json").stdout)["reads"])
        self.drawn(f"Run at {bus_quote()}, TST_BUS_MHZ.")
        self.failing(PURCHASE, "unmarked-citation", template(PURCHASE), "TST_BUS_MHZ")


class TheVerdictNamesDocumentSourceAndCommand(Project):
    def test_a_difference_is_reported_in_text_and_json_with_its_document_source_and_command(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(DECLARATION, "1500", "2500")
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        for words in (f"{ENUMERATION} DIFFERS", f"from {DECLARATION} (tst-band value)",
                      f"from {DECLARATION} (tst-band scaled)", f"regenerate with: {COMMAND}"):
            self.assertIn(words, text.stdout)
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        report = json.loads(machine.stdout)
        self.assertEqual("fail", report["verdict"])
        entry = report["documents"][0]
        self.assertEqual((ENUMERATION, "differs", COMMAND),
                         (entry["document"], entry["status"], entry["command"]))
        # Only the substitutions that differ are named, not their neighbours on the line.
        self.assertEqual(
            {(DECLARATION, "tst-band value"), (DECLARATION, "tst-band scaled")},
            {(d["source"], d["locator"]) for d in entry["differences"]},
        )
        self.assertEqual([3, 3, 22], [d["line"] for d in entry["differences"]])

    def test_regeneration_reports_in_text_and_json_what_it_rewrote_and_from_where(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(PART, "TSTPART9", "TSTPART8")
        text = run(self.root, "regenerate")
        self.assertEqual(0, text.returncode, text.stdout)
        for words in (f"{SPECIFICATION} was REGENERATED", f"from {PART} (part)", COMMAND):
            self.assertIn(words, text.stdout)
        self.replace(PART, "TSTPART8", "TSTPART7")
        report = json.loads(run(self.root, "regenerate", "--format", "json").stdout)
        entry = next(e for e in report["documents"] if e["document"] == SPECIFICATION)
        self.assertEqual("written", entry["status"])
        self.assertEqual([PART], [d["source"] for d in entry["differences"]])
        self.assertEqual(COMMAND, entry["command"])

    def assert_reported_in_both_forms(self, kind: str, expected: dict) -> None:
        self.assertEqual(expected, self.relied_on(kind))
        for action in ("check", "regenerate"):
            text = run(self.root, action)
            machine = run(self.root, action, "--format", "json")
            self.assertEqual((1, 1), (text.returncode, machine.returncode))
            errors = [e for e in json.loads(machine.stdout)["errors"] if e["kind"] == kind]
            self.assertEqual(set(expected), {e["document"] for e in errors})
            for error in errors:
                block = (f"ERROR [{kind}] {error['document']}\n    source: {error['source']}\n"
                         f"    relied on at line(s): {', '.join(str(line) for line in error['lines'])}\n"
                         f"    {error['message']}\n"
                         f"    once the source is put right, regenerate with: {COMMAND}")
                self.assertIn(block, text.stdout)

    def test_a_failing_anchor_names_every_document_line_that_relies_on_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(REFERENCE, "A last one.", "A last one. Element rated 470 W.")
        self.assert_reported_in_both_forms(
            "anchor-ambiguous", {ENUMERATION: [16, 22], SPECIFICATION: [4, 5]},
        )

    def test_a_failing_row_anchor_names_every_view_line_that_relies_on_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(template(ENUMERATION), "W element. Held", "W heating element. Held")
        self.assert_reported_in_both_forms("anchor-absent", {PURCHASE: [3], SHEET: [3]})

    def test_a_failing_pin_names_every_document_line_that_relies_on_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(PARAMETERS, "900.0", "950.0")
        self.assert_reported_in_both_forms("pin-differs", {ENUMERATION: [15], SPECIFICATION: [5]})
        self.assertEqual(2, len(self.errors()))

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
                    self.assertIn(COMMAND, text.stdout)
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
            *((template(SPECIFICATION), content, template(SPECIFICATION), words) for content, words in (
                ("{{wrong|marker}}\n", "is no marker"),
                ("{{machine|Heating and load|rated (\\d+)}}\n", "is no marker"),
                ("{{row|Tst pump|Signal|(AB)}}\n", "is no marker"),
                ("{{quote|machine|Heating and load|470}}\n", "is no marker"),
                ("{{quote|elsewhere|Heating and load|470|Element rated 470 W.}}\n", "is no marker"),
                ("{{quote|row|Tst pump|Signal|AB123}}\n", "is no marker"),
                ("{{quote|machine|Heating and load| |Element rated 470 W.}}\n", "is no marker"),
                ("{{pin|1|external|x}}\n", "is no marker"),
                ("{{pin|1|part}}\n", "is no marker"),
                (pin("2", "fw", SOURCE, "TST_ERROR", "line") + "\n", "pins a line number"),
                ("{{device|Tst pump\n", "opened and not closed"),
                ("part|part}}\n", "closed and not opened"),
                ("{{part|part}} lcsc}}\n", "closed and not opened"),
                ("{{path|}}\n", "is no marker"),
                ("{{device|Tst pump| }}\n", "is no marker"),
                ("{{part|colour}}\n", "has no field colour"),
            )),
            (template(ENUMERATION), cell("Tst pump", "AB123", "`AB123` driver") + "\n",
             template(ENUMERATION), "cannot draw from its own rows"),
        )
        for path, content, source, words in cases:
            with self.subTest(path=path, words=words, content=content):
                original = read(self.root, path)
                write(self.root, path, content)
                self.assert_error("source-malformed", source, words)
                write(self.root, path, original)

    def test_a_source_the_reader_cannot_make_a_value_of_is_malformed_in_text_and_json(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        before = self.documents()
        deep = "[" * 5000
        for path, content, words in (
            (DECISION, node("DEC-TEST-001", "A decision") + "when: 2020-13-01\n", "ValueError: month must be in 1..12"),
            (PART, "part: 2020-13-01\nlcsc: C1\npins: [PA0]\n", "ValueError: month must be in 1..12"),
            (DECISION, deep, "nested too deeply"),
            (PART, deep, "nested too deeply"),
            (PARAMETERS, "tst.power_w = 1e999999999 ~ 0.2 @measured Made up.\n", "InvalidOperation"),
        ):
            with self.subTest(path=path, words=words):
                original = read(self.root, path)
                write(self.root, path, content)
                error = self.assert_error("source-malformed", path, words)
                self.assertIn(path, error["message"])
                for action in ("check", "regenerate", "reads"):
                    text = run(self.root, action)
                    self.assertEqual(1, text.returncode, text.stderr)
                    said = text.stderr if action == "reads" else text.stdout
                    self.assertIn("ERROR [source-malformed]", said)
                    self.assertIn(error["message"], said)
                    self.assertNotIn("Traceback", text.stderr)
                    machine = run(self.root, action, "--format", "json")
                    self.assertEqual(1, machine.returncode, machine.stderr)
                    self.assertIn(error["message"], [e["message"] for e in json.loads(machine.stdout)["errors"]])
                self.assertEqual(before, self.documents())
                write(self.root, path, original)

    def test_a_count_too_long_to_be_a_number_is_malformed(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        self.replace(template(ENUMERATION), "| 2 (one each) |", "| " + "9" * 5000 + " |")
        self.assert_error("source-malformed", ENUMERATION, "ValueError")

    @unittest.skipIf(os.geteuid() == 0, "permissions do not bind the superuser")
    def test_a_parameter_folder_that_cannot_be_listed_is_unreadable(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        folder = os.path.join(self.root, "firmware", "params")
        self.addCleanup(os.chmod, folder, 0o755)
        os.chmod(folder, 0o300)
        self.assert_error("source-unreadable", "firmware/params/", "cannot be read")

    def test_an_empty_or_blank_field_of_the_part_record_is_refused_naming_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        before = self.documents()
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
                self.assertEqual(before, self.documents())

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
        before = self.documents()
        self.replace(PART, "TSTPART9", "TSTPART8")
        os.remove(os.path.join(self.root, PARAMETERS))
        result = run(self.root, "regenerate")
        self.assertEqual(1, result.returncode)
        self.assertIn("FAILED: nothing was written", result.stdout)
        self.assertEqual(before, self.documents())

    def test_a_missing_yaml_reader_is_reported_as_a_missing_tool(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C4: The verdict names the document, the source and the regenerating command, in text and JSON
        write(self.root, "shadow/yaml.py", "raise ImportError('absent')\n")
        result = run(self.root, "check", env={**os.environ, "PYTHONPATH": os.path.join(self.root, "shadow")})
        self.assertEqual(1, result.returncode)
        self.assertRegex(result.stderr, r"(?m)^CANNOT RUN \| PyYAML is needed")


class TheGeneratorListsWhatItReads(Project):
    EXPECTED = sorted((
        # Cited paths: the first is asked after at the root and found beside the documents.
        "evidence.md", EVIDENCE, "reference-machine.md",
        # The machine's folder, whose every Markdown file a declared figure is held against.
        f"{FOLDER}/",
        *DOCUMENTS, f"{FOLDER}/templates/", *(template(d) for d in DOCUMENTS),
        generator.GENERATOR, generator.TESTS, "firmware/params/", DECLARATION, PARAMETERS, SOURCE, HEADER, BUILD,
        REFERENCE, PART, REQUIREMENT, FIRST, SECOND, DECISION,
    ))

    def test_the_listing_holds_every_file_read_and_cited_path_and_no_uncited_node(self):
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


LINES = f"{FOLDER}/lines.md"
COPY = f"{FOLDER}/controller-design/controller-io.md"
NOTE = f"{FOLDER}/controller-design/notes/deeper.md"


class AFigureOfATemplate(Project):
    """Every figure of a template's wording is bound to a source or declared."""

    def wording(self, text: str) -> None:
        write(self.root, template(SPECIFICATION), f"# S\n\n{text}\n")

    def only(self, kind: str) -> list[dict]:
        found = self.errors()
        self.assertEqual({kind}, {error["kind"] for error in found}, found)
        return found

    def passes(self, text: str) -> str:
        self.wording(text)
        self.assert_passes_once_regenerated()
        return read(self.root, SPECIFICATION)

    def test_an_undeclared_figure_of_each_shape_fails_naming_it_its_line_and_document(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for text, figure in (
            ("a 7 V line", "7 V"), ("a 7-V line", "7-V"), ("draws 143 mA", "143 mA"), ("is 2 kohm", "2 kohm"),
            ("at 14 bar", "14 bar"), ("an 7V3 line", "7V3"), ("a 10k part", "10k"), ("is 6 per cent", "6 per cent"),
            ("takes 12 milliseconds", "12 milliseconds"), ("a ratio of 1.7 times", "1.7"),
            ("costs 12 USD", "12 USD"), ("costs USD 12", "USD 12"), ("costs $12", "$12"),
            ("about \u00b10.8 of it", "0.8"), ("`7.5 V` quoted", "7.5 V"), ("over 1 001 W", "1 001 W"),
            ("VDD-0.7 V", "0.7 V"), ("## 7.5 V rail", "7.5 V"),
        ):
            with self.subTest(text=text):
                self.wording(text)
                error = self.only("figure-undeclared")[0]
                self.assertIn(f'the figure "{figure}" stands outside a marker at line 3 of {SPECIFICATION}',
                              error["message"])
                self.assertEqual(SPECIFICATION, error["document"])
                self.assertEqual([3], error["lines"])
                machine = run(self.root, "check", "--format", "json")
                self.assertEqual(1, machine.returncode)
                self.assertIn("figure-undeclared", [e["kind"] for e in json.loads(machine.stdout)["errors"]])
                said = run(self.root, "check")
                self.assertEqual(1, said.returncode)
                self.assertIn(f"ERROR [figure-undeclared] {SPECIFICATION}", said.stdout)
                self.assertIn(f'"{figure}"', said.stdout)

    def test_both_ends_of_a_range_are_figures_and_so_is_the_end_left_beside_a_marker(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for text, figures in (
            ("from 3\u20137 V", ["3", "7 V"]), ("from 3 to 7 V", ["3", "7 V"]),
            (f"from 3\u2013{rated()} W", ["3"]),
        ):
            with self.subTest(text=text):
                self.wording(text)
                found = self.only("figure-undeclared")
                self.assertEqual(
                    sorted(figures), sorted(error["message"].split('"')[1] for error in found),
                )

    def test_a_csv_record_parts_figures_at_its_commas(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        write(self.root, template(PURCHASE), "Ref,Qty,Item\nP1,2,300 W\n")
        self.assertIn('the figure "300 W" stands', self.only("figure-undeclared")[0]["message"])

    def test_what_is_no_figure_passes_undeclared(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for text in (
            "see \u00a7 4.2 and \u00a7 4.2\u20134.5", "in section 4.2, Table 3.1 and figure 2.5",
            "## 2.1 Parts", "read 2026-10-13, or 13.10.2026, 13 October 2026",
            "version 1.2, revision 3.0, rev. 2.1, release v4.5, V2.0 and 1.2.3",
            "an STM32H743, a 74LVC1G08, row E6, an AMS1117-3.3 and a MOC3063",
            "`REQ-TEST-001.C1` and DEC-TEST-001", "`x=7.5`", "https://example.org/7.5V",
            "{{path|evidence.md}} and I2C", "two of 6 pins in 100 steps, three-phase, 16-way",
        ):
            with self.subTest(text=text):
                self.passes(text)

    def undeclared(self, text: str) -> list[str]:
        self.wording(text)
        return [error["message"].split('"')[1] for error in self.only("figure-undeclared")]

    def test_each_unit_family_prefix_and_suffix_is_a_figure(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for figure in (
            "230 VAC", "275VAC", "12VDC", "230 Vac", "240 Vrms", "10 Apk", "5 Vpp", "3 mAdc", "2 kVA", "5 MW",
            "3 mOhm", "4 GOhm", "7 pF", "2 nH", "3 GHz", "45 sec", "6 msec", "9 \u00b5s", "1 hr", "2 hrs", "5 mins",
            "10 psi", "3 mbar", "2 kPa", "4 \u00b5m", "8 kg", "5 mK", "6 kilowatts", "7 microseconds", "2 mAh",
            "3 kJ", "5 \u20ac", "6 \u00a3", "7 $", "8 euros", "140 C", "9 \u00b0C", "4 degC", "2 permille", ".5 V",
        ):
            with self.subTest(figure=figure):
                self.assertEqual([figure], self.undeclared(f"at {figure} here"))
                self.assertEqual([figure], self.undeclared(f"at {figure}."))

    def test_markup_between_a_number_and_its_unit_is_read_through(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for text, figure in (
            ("10 **mA**", "10 **mA"), ("**10** mA", "10** mA"), ("10<br>mA", "10<br>mA"), ("10<br />mA", "10<br />mA"),
            ("10 <sub>mA</sub>", "10 <sub>mA"), ("_10_ mA", "10_ mA"), ("*10* mA", "10* mA"),
            ("10 `mA`", "10 `mA"), ("10 __mA__", "10 __mA"),
        ):
            with self.subTest(text=text):
                self.assertEqual([figure], self.undeclared(f"at {text} here"))

    def test_each_unit_spelling_the_declarations_and_long_names_write_is_a_figure(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for figure in (
            "1550 milli-bar", "1550 millibar", "2 milli-bars", "5 milli-c", "5 milli-k", "2 milli-ml-s",
            "9 milli-permille-per-bar", "9 milli-permille-per-k-s", "9 milli-permille-per-ml-per-s-s",
            "9 milli-permille-per-permille", "9 permille-per-s", "3 milliampere", "3 milli-ampere", "4 micro-volts",
            "2 kilo-ohm", "2 kilohm", "5 megohms", "6 kilowatt-hours", "7 millibar-per-s", "10 k", "230 VACrms",
            "200 mVp-p", "80 \u00b0F", "0.9 N\u00b7m", "16-bit", "8 bits", "4800 bps", "38400 baud", "10 years",
            "400 dpi",
        ):
            with self.subTest(figure=figure):
                self.assertEqual([figure], self.undeclared(f"at {figure} here"))
                self.assertEqual([figure], self.undeclared(f"at {figure}."))

    def test_a_compound_or_long_spelling_is_the_same_unit_however_it_is_written(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        def unit(written: str) -> str:
            return generator.figures(f"5 {written}")[0].unit

        for one, other in (("milli-bar", "mbar"), ("millibar", "mbar"), ("milli-k", "mK"), ("milli-ampere", "mA")):
            with self.subTest(one=one):
                self.assertEqual(unit(other), unit(one))
        for one, other in (("permille-per-s", "permille"), ("milli-ml-s", "mL"), ("milli-permille-per-k", "permille")):
            with self.subTest(one=one):
                self.assertNotEqual(unit(other), unit(one))
        # A word that only follows a hyphen is no part of the unit.
        for text in ("5 V-class", "5 V-min"):
            self.assertEqual(["V"], [found.unit for found in generator.figures(text)])
        write(self.root, LINES, "# Wiring\n\nThe floor is 25 mbar.\n")
        self.wording("a {{authored|25 milli-bar|derived}} x")
        self.assertEqual(LINES, self.only("figure-stated-by-source")[0]["source"])

    def test_a_thin_or_figure_space_parts_a_number_from_its_unit_and_its_thousands(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for space in ("\u2009", "\u2007"):
            for figure in (f"7{space}V", f"1{space}550 mbar", f"140{space}C"):
                with self.subTest(figure=figure):
                    # The message writes any run of spaces as one plain space.
                    self.assertEqual([" ".join(figure.split())], self.undeclared(f"at {figure} here"))
            self.assertEqual(["1550"], [found.number for found in generator.figures(f"1{space}550 mbar")])

    def test_every_unit_the_parameter_declarations_write_is_read_as_a_unit(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        sources = generator.Sources(REPOSITORY, generator.Machine())
        units = set()
        for name in sources.listing(generator.PARAMETER_FOLDER, "the parameter folder"):
            if not name.endswith(generator.PARAMETER_FILES):
                continue
            for line in sources.text(generator.PARAMETER_FOLDER + name, "the parameter declaration").split("\n"):
                match = None if line.startswith("#") else generator.DECLARATION.match(line.rstrip())
                if match and match.group("unit"):
                    units.add(match.group("unit"))
        self.assertTrue(units)
        for unit in sorted(units):
            with self.subTest(unit=unit):
                written = f"7 {unit}"
                found = generator.figures(written)
                self.assertEqual([(0, len(written))], [(f.start, f.end) for f in found])
                self.assertTrue(found[0].unit)

    def test_a_unit_that_an_anchored_table_row_does_not_give_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, f"{FOLDER}/fuse.md", "# Fuse\n\n| Part | Note |\n| --- | --- |\n| F1 | 7.5 mm long |\n")
        for row in ("| F1 | 7.5 mm long |", "F1 | 7.5 mm long"):
            with self.subTest(row=row):
                held = marker("quote", "file", "fuse.md", "Fuse", "7.5", row)
                self.assertEqual("# S\n\na 7.5 mm x\n", self.passes(f"a {held} mm x"))
                self.wording(f"a {held} kW x")
                error = self.only("anchor-unit")[0]
                self.assertEqual([3], error["lines"])
                self.assertIn("gives 7.5 in mm", error["message"])

    def test_a_unit_written_after_an_anchored_figure_that_its_sentence_does_not_give_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for text in (f"{rated()} mA", f"{rated()}-ms", f"{cell('Tst heater', '470', '470 W element.')} kW"):
            with self.subTest(text=text):
                self.wording(f"a {text} x")
                error = self.only("anchor-unit")[0]
                self.assertEqual([3], error["lines"])
                self.assertIn("gives 470 in W", error["message"])
                machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                self.assertIn("anchor-unit", [e["kind"] for e in machine["errors"]])
                self.assertIn(f"ERROR [anchor-unit] {SPECIFICATION}", run(self.root, "check").stdout)
        # The same unit however spelt, no unit at all, and a sentence that gives
        # the number none.
        self.passes(f"a {rated()} watts x, {rated()} of them")
        write(self.root, LINES, "# Wiring\n\n## Lines\n\nThe table, in mA, reads 7.5 here.\n")
        bare = marker("quote", "file", "lines.md", "Lines", "7.5", "The table, in mA, reads 7.5 here.")
        self.passes(f"a {bare} mA x")

    def test_a_coincidence_may_name_a_parameter_declaration(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.wording("a {{authored|1500 milli-c|datasheet}} x")
        self.assertEqual(DECLARATION, self.only("figure-stated-by-source")[0]["source"])
        sentence = "tst-band = 1500 milli-c @document From a synthetic book."
        self.passes("a " + coinciding("1500 milli-c", ("../../" + DECLARATION, sentence)) + " x")
        self.wording("a " + coinciding("1500 milli-c", ("../../" + DECLARATION, "No such 1500 milli-c.")) + " x")
        self.assertIn("coincidence-absent", [error["kind"] for error in self.errors()])

    def test_a_figure_that_starts_a_line_after_a_word_is_still_a_figure(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for text, figure in (("at least\n450 ns", "450 ns"), ("row E\n7.5 mA", "7.5 mA")):
            with self.subTest(text=text):
                self.assertEqual([figure], self.undeclared(text))

    def test_a_bare_c_that_is_no_temperature_and_a_part_number_are_no_figures(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.passes("a DIP-8B, an N-channel, 2 C-states, 4 Cs, 5C, I2C, bank 2  C, a Songle SRD-05VDC-SL-C, "
                    "TST_5V and a *starred* word")

    def test_a_decimal_comma_a_thousands_separator_and_a_leading_point_are_read_as_one_number(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for text, figure in (
            ("0,5 V", "0,5 V"), ("12,75 mA", "12,75 mA"), ("0,500 V", "0,500 V"), ("1,0005 V", "1,0005 V"),
            ("1,000 W", "1,000 W"), ("1,000,000 ohm", "1,000,000 ohm"), ("1 001 W", "1 001 W"),
            ("1,000.5 W", "1,000.5 W"), ("a ratio of 0,7 times", "0,7"), ("is .5 V", ".5 V"),
        ):
            with self.subTest(text=text):
                self.assertEqual([figure], self.undeclared(text))
        for written, key in (("0,5 V", "0.5"), (".5 V", "0.5"), ("0,500 V", "0.500"), ("1,000 W", "1000"),
                             ("1 001 W", "1001"), ("1,000,000 W", "1000000"), ("10,000 W", "10000")):
            with self.subTest(written=written):
                self.assertEqual([key], [found.number for found in generator.figures(written)])

    def test_a_figure_collides_with_a_source_however_its_separators_are_written(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for source, held in (
            ("0,5 V", "0.5 V"), ("0.5 V", "0,5 V"), (".5 V", "0.5 V"), ("1,000 W", "1000 W"),
            ("1 001 W", "1,001 W"), ("230 VAC", "230 V"), ("**7.5** mA", "7.5 mA"), ("140 C", "140 degC"),
        ):
            with self.subTest(source=source, held=held):
                write(self.root, LINES, f"# Wiring\n\nThe line takes {source} at most.\n")
                self.wording(f"a {{{{authored|{held}|derived}}}} x")
                self.assertEqual(LINES, self.only("figure-stated-by-source")[0]["source"])
        write(self.root, LINES, "# Wiring\n\n## Lines\n\nThe line takes 0,5 V at most.\n")
        anchor = marker("quote", "file", "lines.md", "Lines", "0.5 V", "The line takes 0,5 V at most.")
        self.assertEqual("# S\n\na 0.5 V x\n", self.passes(f"a {anchor} x"))
        self.passes(pin("900,0", "param", PARAMETERS, "tst.power_w", "number") + " W")

    def test_a_quoted_csv_field_holds_a_number_written_with_commas(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for row, figure in (('P1,2,"takes 0,5 V"', "0,5 V"), ('P1,2,"takes 1,000 W"', "1,000 W"),
                            ("P1,2,0,5 V", "5 V")):
            with self.subTest(row=row):
                write(self.root, template(PURCHASE), f"Ref,Qty,Item,Note\n{row}\n")
                self.assertEqual([figure],
                                 [e["message"].split('"')[1] for e in self.only("figure-undeclared")])

    def test_a_bare_number_takes_a_unit_only_from_the_figure_that_follows_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.assertEqual(["10 mA"], self.undeclared("from 10 mA to 20 here"))
        self.assertEqual(["10", "20 mA"], sorted(self.undeclared("from 10 to 20 mA here")))

    def test_an_authored_figure_renders_exactly_what_it_holds(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for reason in ("derived", "datasheet", "assumption", "example", "own-tally"):
            with self.subTest(reason=reason):
                rendered = self.passes(
                    f"a {{{{authored|7.5 V|{reason}}}}} line, {{{{authored|3\u20137 mA|{reason}}}}}, "
                    f"{{{{authored|USD 12|{reason}}}}}, \u00b1{{{{authored|0.8|{reason}}}}}"
                )
                self.assertEqual("# S\n\na 7.5 V line, 3\u20137 mA, USD 12, \u00b10.8\n", rendered)

    def test_an_unknown_reason_fails_and_so_does_a_marker_that_holds_no_one_figure(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.wording("a {{authored|7.5 V|guess}} line")
        error = self.only("reason-unknown")[0]
        self.assertIn('"guess"', error["message"])
        self.assertEqual([3], error["lines"])
        said = run(self.root, "check")
        self.assertIn("ERROR [reason-unknown]", said.stdout)
        for held in ("7", "about 7.5 V", "7.5 V and 8 V", "two", "7.5 V line"):
            with self.subTest(held=held):
                self.wording(f"a {{{{authored|{held}|derived}}}} x")
                self.assert_error("source-malformed", template(SPECIFICATION), "is not one figure")

    def test_a_declared_figure_that_a_source_states_fails_until_it_is_anchored(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, LINES, "# Wiring\n\n## Lines\n\nThe line draws 7.5 mA at most.\n")
        write(self.root, NOTE, "# Deeper\n\nA 2.5 kohm part costs USD 12.\n")
        for held, source in (
            ("7.5 mA", LINES), ("7.5mA", LINES), ("2.5 k\u03a9", NOTE), ("12 USD", NOTE), ("$12", NOTE),
            ("470 W", REFERENCE), ("900.0 W", None), ("5\u20137.5 mA", LINES),
        ):
            with self.subTest(held=held):
                self.wording(f"a {{{{authored|{held}|derived}}}} x")
                if source is None:
                    self.assert_passes_once_regenerated()
                    continue
                error = self.only("figure-stated-by-source")[0]
                self.assertEqual(source, error["source"])
                self.assertIn(f'the figure "{held}" at line 3 of {SPECIFICATION}', error["message"])
                machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                self.assertIn(source, [e["source"] for e in machine["errors"]])
                self.assertIn(f"source: {source}", run(self.root, "check").stdout)
        anchor = marker("quote", "file", "lines.md", "Lines", "7.5 mA", "The line draws 7.5 mA at most.")
        self.assertEqual("# S\n\na 7.5 mA x\n", self.passes(f"a {anchor} x"))

    def test_another_unit_or_another_way_of_writing_the_number_is_not_what_a_source_states(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        write(self.root, LINES, "# Wiring\n\nThe line draws 7.5 mA at most. ~~Once 8.5 mA.~~\n")
        self.passes("{{authored|7.5 V|derived}}, {{authored|7.50 mA|derived}}, {{authored|8.5 mA|derived}}")

    def test_a_unit_or_a_range_end_written_outside_the_marker_still_counts(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        write(self.root, LINES, "# Wiring\n\nThe line draws 7.5 mA at most.\n")
        for text in ("{{authored|7.5|derived}} mA", "{{authored|7.5|derived}}\u2013{{authored|9 mA|derived}}"):
            with self.subTest(text=text):
                self.wording(text)
                self.assertEqual(LINES, self.only("figure-stated-by-source")[0]["source"])

    def test_the_parameter_declarations_and_the_part_record_are_sources(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.replace(PARAMETERS, "Made up.", "Made up at 6.25 V.")
        self.replace(DECLARATION, "From a synthetic book.", "From a synthetic book at 6.35 V.")
        self.replace(PART, "pins:", "# rated 6.75 V\npins:")
        self.assert_passes_once_regenerated()
        for held, source in (("6.25 V", PARAMETERS), ("6.35 V", DECLARATION), ("6.75 V", PART)):
            with self.subTest(held=held):
                self.wording(f"{{{{authored|{held}|derived}}}}")
                self.assertEqual(source, self.only("figure-stated-by-source")[0]["source"])

    def test_every_prose_file_of_the_machines_folder_and_its_working_folder_is_a_source(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        for path in (f"{FOLDER}/other.md", f"{FOLDER}/controller-design/other.md",
                     f"{FOLDER}/controller-design/notes/deeper.md"):
            with self.subTest(path=path):
                write(self.root, path, "# Other\n\nIt drew 6.25 V.\n")
                self.wording("{{authored|6.25 V|derived}}")
                self.assertEqual(path, self.only("figure-stated-by-source")[0]["source"])
                os.remove(os.path.join(self.root, path))

    def test_the_documents_the_templates_the_earlier_copies_and_tables_are_no_sources(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        copies = [f"{FOLDER}/controller-design/{nested}{os.path.basename(document)}"
                  for document in DOCUMENTS for nested in ("", "notes/", "notes/older/")]
        for path in copies:
            write(self.root, path, "# Earlier\n\nIt drew 6.25 V.\n")
        write(self.root, f"{FOLDER}/templates/readme.md", "It drew 6.25 V.\n")
        write(self.root, f"{FOLDER}/controller-design/parts.csv", "Part,Note\nX,6.25 V\n")
        write(self.root, f"{FOLDER}/controller-design/parts.yaml", "note: 6.25 V\n")
        self.passes("{{authored|6.25 V|derived}}")
        # The enumeration is one of the four documents, so its rows are no source to the others.
        self.replace(template(ENUMERATION), "one is spare.", "one is spare at {{authored|6.5 bar|derived}}.")
        self.passes("{{authored|6.5 bar|derived}}")

    def test_a_listed_rail_spelling_is_exempt_and_no_other_figure_is_a_rail(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.assertEqual(("5 V", "5V", "3.3 V", "3V3"), generator.RAIL_SPELLINGS)
        write(self.root, LINES, "# Wiring\n\nThe rails are 5 V and 3.3 V.\n")
        self.passes(" ".join(f"{{{{authored|{rail}|rail}}}}" for rail in generator.RAIL_SPELLINGS))
        self.wording("{{authored|5 V|derived}}")
        self.only("figure-stated-by-source")
        for held in ("12 V", "5.0 V", "5 mA", "3.3V", "0\u20135 V"):
            with self.subTest(held=held):
                self.wording(f"{{{{authored|{held}|rail}}}}")
                self.assertEqual([3], self.only("rail-not-listed")[0]["lines"])
                self.assertIn("ERROR [rail-not-listed]", run(self.root, "check").stdout)

    def test_no_other_marker_lets_a_figure_through_unheld(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.wording("{{external|7.5 V}}")
        self.assert_error("source-malformed", template(SPECIFICATION), "the external marker holds a figure")
        self.wording("{{device|7.5 V|Tst pump}}")
        self.assertIn('"7.5 V"', self.only("figure-undeclared")[0]["message"])

    def test_the_declared_figures_of_each_document_are_printed_with_their_reasons(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.passes("{{authored|7.5 V|derived}}\n\nand {{authored|3V3|rail}}")
        result = run(self.root, "authored", "--format", "json")
        self.assertEqual(0, result.returncode, result.stderr)
        listed = {entry["document"]: entry["authored"] for entry in json.loads(result.stdout)["documents"]}
        self.assertEqual({
            ENUMERATION: [{"line": 15, "figure": "3.9 A", "reason": "derived", "coincidences": []}],
            SPECIFICATION: [{"line": 3, "figure": "7.5 V", "reason": "derived", "coincidences": []},
                            {"line": 5, "figure": "3V3", "reason": "rail", "coincidences": []}],
            PURCHASE: [], SHEET: [],
        }, listed)
        said = run(self.root, "authored")
        self.assertEqual(0, said.returncode)
        self.assertIn(f"{SPECIFICATION}: 2 figure(s) declared authored\n    line 3: 7.5 V (derived)\n"
                      "    line 5: 3V3 (rail)\n", said.stdout)
        self.wording("{{authored|7.5 V|guess}}")
        failing = run(self.root, "authored")
        self.assertEqual(1, failing.returncode)
        self.assertIn("ERROR [reason-unknown]", failing.stdout)

    def test_the_listing_of_reads_covers_every_source_a_declared_figure_is_held_against(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.root, NOTE, "# Deeper\n\nNothing.\n")
        listed = run(self.root, "reads").stdout.splitlines()
        for path in (f"{FOLDER}/", f"{FOLDER}/controller-design/", f"{FOLDER}/controller-design/notes/",
                     NOTE, EVIDENCE, REFERENCE, DECLARATION, PARAMETERS, PART):
            self.assertIn(path, listed)


CABLE = f"{FOLDER}/cable.md"
FUSE = f"{FOLDER}/fuse.md"
CABLED = "The cable is 7.5mm thick."
SLEEVED = "Its sleeve is 7.5 mm long."
FUSED = "A fuse stands 7.5 mm proud."


def coinciding(figure: str, *pairs: tuple[str, str], reason: str = "datasheet") -> str:
    return marker("authored", figure, reason, *(field for pair in pairs for field in pair))


class AFigureASourceHoldsAboutAnotherMatter(Project):
    """A declared figure whose number a source states about something else names
    the sentence that does, in every source that does."""

    def setUp(self):
        super().setUp()
        write(self.root, CABLE, f"# Cable\n\n{CABLED} {SLEEVED} It is grey.\n")
        write(self.root, FUSE, f"# Fuse\n\n| Part | Note |\n| --- | --- |\n| F1 | {FUSED} |\n")

    wording = AFigureOfATemplate.wording
    only = AFigureOfATemplate.only
    passes = AFigureOfATemplate.passes

    def refused(self, held: str, kind: str, source: str, *words: str) -> None:
        """One failure of a kind, naming its source and line, in text and JSON."""
        self.wording(f"a {held} x")
        found = [error for error in self.errors() if error["kind"] == kind]
        self.assertEqual([source], [error["source"] for error in found], self.errors())
        self.assertEqual([3], found[0]["lines"])
        for word in words:
            self.assertIn(word, found[0]["message"])
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        self.assertIn((kind, source), [(e["kind"], e["source"]) for e in json.loads(machine.stdout)["errors"]])
        said = run(self.root, "check")
        self.assertEqual(1, said.returncode)
        self.assertIn(f"ERROR [{kind}] {SPECIFICATION}\n    source: {source}\n", said.stdout)

    def test_it_passes_when_every_source_holding_the_number_is_named_by_a_sentence_that_does(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        held = coinciding("7.5 mm", ("cable.md", CABLED), ("fuse.md", FUSED))
        self.assertEqual("# S\n\na 7.5 mm x\n", self.passes(f"a {held} x"))
        # More than one sentence of a file may be named, wrapped over lines too.
        self.passes("a " + coinciding(
            "7.5 mm", ("cable.md", CABLED), ("cable.md", "Its sleeve is\n7.5 mm long."), ("fuse.md", FUSED)))

    def test_a_source_holding_the_number_that_is_not_named_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.refused(coinciding("7.5 mm", ("cable.md", CABLED)), "figure-stated-by-source", FUSE, f"{FUSE} states it")
        self.refused("{{authored|7.5 mm|datasheet}}", "figure-stated-by-source", CABLE, f"{CABLE}, {FUSE} state it")

    def test_a_named_sentence_that_is_not_there_once_and_whole_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        fuse = ("fuse.md", FUSED)
        for sentence, said in (("The cable is 7.5 mm wide.", "is absent from"),
                               ("cable is 7.5mm thick.", "is only part of a sentence")):
            with self.subTest(sentence=sentence):
                self.refused(coinciding("7.5 mm", ("cable.md", sentence), fuse), "coincidence-absent", CABLE, said)
        for hidden in (f"<!-- {CABLED} -->", f"~~{CABLED}~~"):
            with self.subTest(hidden=hidden):
                write(self.root, CABLE, f"# Cable\n\n{hidden} {SLEEVED}\n")
                self.refused(coinciding("7.5 mm", ("cable.md", CABLED), fuse), "coincidence-absent", CABLE,
                             "is absent from")
        write(self.root, CABLE, f"# Cable\n\n{CABLED}\n\n{CABLED}\n")
        self.refused(coinciding("7.5 mm", ("cable.md", CABLED), fuse), "coincidence-absent", CABLE, "occurs 2 times")

    def test_a_named_sentence_that_does_not_hold_the_number_and_unit_fails(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for sentence in ("It is grey.", "It is 7.5 mA, 17.5 mm and 7.50 mm."):
            with self.subTest(sentence=sentence):
                write(self.root, CABLE, f"# Cable\n\n{CABLED} {sentence}\n")
                self.refused(coinciding("7.5 mm", ("cable.md", sentence), ("cable.md", CABLED), ("fuse.md", FUSED)),
                             "coincidence-figure", CABLE, "does not hold the figure")

    def test_a_range_whose_two_numbers_one_file_states_fails_while_only_one_is_named(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        far = "The pump needs 8.5 mm of clearance."
        # The comment and the fence state nothing and keep their lines.
        write(self.root, CABLE,
              f"# Cable\n\n<!-- was\n8.5 mm -->\n\n```\n8.5 mm\n```\n\n{CABLED}\n\n{far}\n\nAllow 8.5 mm.\n")
        near = (("cable.md", CABLED), ("fuse.md", FUSED))
        self.refused(coinciding("7.5-8.5 mm", *near), "figure-stated-by-source", CABLE,
                     "no sentence named for", "holds 8.5 mm", "states at lines 12, 14")
        self.refused(coinciding("7.5-8.5 mm", ("cable.md", far), ("fuse.md", FUSED)),
                     "figure-stated-by-source", CABLE, "holds 7.5 mm", "states at line 10")
        # With each number named it passes; the file that states one of them names that one.
        held = coinciding("7.5-8.5 mm", *near, ("cable.md", far))
        self.assertEqual("# S\n\na 7.5-8.5 mm x\n", self.passes(f"a {held} x"))
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual((0, "pass"), (machine.returncode, json.loads(machine.stdout)["verdict"]))
        said = run(self.root, "check")
        self.assertEqual(0, said.returncode, said.stdout)
        self.assertIn("PASSED", said.stdout)

    def test_one_sentence_holding_both_numbers_of_a_range_names_both(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        both = "A gap runs 7.5 to 8.5 mm."
        write(self.root, CABLE, f"# Cable\n\n{both}\n")
        self.passes("a " + coinciding("7.5-8.5 mm", ("cable.md", both), ("fuse.md", FUSED)))

    def test_a_range_naming_a_sentence_that_is_not_there_reports_that_sentence_alone(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        write(self.root, CABLE, f"# Cable\n\n{CABLED} The pump needs 8.5 mm of clearance.\n")
        held = coinciding("7.5-8.5 mm", ("cable.md", CABLED), ("cable.md", "It needs 8.5 mm."), ("fuse.md", FUSED))
        self.refused(held, "coincidence-absent", CABLE, "is absent from")
        self.assertEqual(["coincidence-absent"], [error["kind"] for error in self.errors()])

    def test_a_named_file_that_does_not_hold_the_number_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        held = coinciding("7.5 mm", ("cable.md", CABLED), ("fuse.md", FUSED), ("evidence.md", "observed"))
        self.refused(held, "coincidence-file", EVIDENCE, "is no source that states it")
        write(self.root, COPY, f"# Earlier\n\n{CABLED}\n")
        held = coinciding("7.5 mm", ("cable.md", CABLED), ("fuse.md", FUSED),
                          ("controller-design/controller-io.md", CABLED))
        self.refused(held, "coincidence-file", COPY, "is no source that states it")
        for written in ("component-specification.md", "templates/component-specification.md.tmpl", "../out.md"):
            with self.subTest(written=written):
                self.wording("a " + coinciding("7.5 mm", (written, CABLED)))
                self.assert_error("source-malformed", template(SPECIFICATION), "a quote names")
        self.wording("a " + coinciding("7.5 mm", ("gone.md", CABLED)))
        self.assert_error("source-missing", f"{FOLDER}/gone.md", "is missing")

    def test_a_figure_a_source_holds_only_in_a_table_row_is_named_by_the_row_with_its_bars_escaped(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        # The cell alone stands twice, so only the whole row names one place.
        write(self.root, FUSE, "# Fuse\n\n| Part | Note |\n| --- | --- |\n| F1 | 7.5 mm |\n| F2 | 7.5 mm |\n")
        cable = ("cable.md", CABLED)
        row = "\\|".join(("", " F1 ", " 7.5 mm ", ""))
        held = coinciding("7.5 mm", cable, ("fuse.md", row))
        self.assertEqual("# S\n\na 7.5 mm x\n", self.passes(f"a {held} x"))
        listed = generator.authored(self.root, FOLDER)
        named = [c["sentence"] for d in listed["documents"] for a in d["authored"] for c in a["coincidences"]]
        self.assertIn("| F1 | 7.5 mm |", named)
        self.refused(coinciding("7.5 mm", cable, ("fuse.md", "7.5 mm")), "coincidence-absent", FUSE,
                     "occurs 2 times")
        gone = row.replace("F1", "F9")
        self.refused(coinciding("7.5 mm", cable, ("fuse.md", gone)), "coincidence-absent", FUSE,
                     "| F9 | 7.5 mm |", "is absent from")

    def test_a_figure_that_collides_with_nothing_names_no_coincidence(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.refused(coinciding("6.5 mm", ("cable.md", CABLED)), "coincidence-unneeded", template(SPECIFICATION),
                     "no source it is held against states it")
        write(self.root, CABLE, "# Cable\n\nThe rail is 5 V.\n")
        self.refused(coinciding("5 V", ("cable.md", "The rail is 5 V."), reason="rail"), "coincidence-unneeded",
                     template(SPECIFICATION), "name none")

    def test_a_file_without_its_sentence_is_no_marker(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        for fields in (("cable.md",), ("cable.md", CABLED, "fuse.md"), ("cable.md", " ")):
            with self.subTest(fields=fields):
                self.wording(marker("authored", "7.5 mm", "datasheet", *fields))
                self.assert_error("source-malformed", template(SPECIFICATION), "is no marker")

    def test_the_enumeration_is_no_source_and_cannot_be_named_as_a_coincidence(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C2: A source moving away from what a document cites fails the check
        self.replace(template(ENUMERATION), "one is spare.", "one is spare. A boss is {{authored|6.5 bar|derived}}.")
        self.assert_passes_once_regenerated()
        self.passes("{{authored|6.5 bar|datasheet}}")
        write(self.root, CABLE, f"# Cable\n\n{CABLED} {SLEEVED} A tube takes 6.5 bar.\n")
        self.wording(coinciding("6.5 bar", ("controller-io.md", "A boss is 6.5 bar.")))
        self.assert_error("source-malformed", template(SPECIFICATION), "a generated document")

    def test_a_bare_end_of_a_range_is_held_as_the_figure_it_is_where_it_stands(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        write(self.root, CABLE, "# Cable\n\nA kitchen reaches 35 to 41 degC.\n")
        far = "{{authored|86 degC|datasheet}}"
        self.refused("{{authored|41|datasheet}} to " + far, "figure-stated-by-source", CABLE, "states it")
        named = coinciding("41", ("cable.md", "A kitchen reaches 35 to 41 degC."))
        self.passes(f"from {named} to {far}")
        self.wording(f"{{{{authored|41|datasheet}}}} and {far}")
        self.assert_error("source-malformed", template(SPECIFICATION), "is not one figure")

    def test_the_coincidences_are_printed_beside_their_figure_and_their_files_listed_as_read(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C5: Every unit, decimal or currency figure in a template is bound to a source or declared authored with a reason
        self.passes(coinciding("7.5 mm", ("cable.md", CABLED), ("fuse.md", FUSED)))
        report = json.loads(run(self.root, "authored", "--format", "json").stdout)
        listed = {entry["document"]: entry["authored"] for entry in report["documents"]}
        self.assertEqual([{"line": 3, "figure": "7.5 mm", "reason": "datasheet", "coincidences": [
            {"file": "cable.md", "sentence": CABLED}, {"file": "fuse.md", "sentence": FUSED},
        ]}], listed[SPECIFICATION])
        self.assertIn(
            f'    line 3: 7.5 mm (datasheet)\n        coincides with cable.md: "{CABLED}"\n'
            f'        coincides with fuse.md: "{FUSED}"\n', run(self.root, "authored").stdout)
        read_paths = run(self.root, "reads").stdout.splitlines()
        for path in (CABLE, FUSE):
            self.assertIn(path, read_paths)


CITED_FILE = f"{FOLDER}/division.md"
CITED_FOLDER = "hardware/tst-machine/board/"
IN_CITED_FOLDER = CITED_FOLDER + "sheet.txt"
VENDOR = "vendor.example"
CITATIONS = (
    "\nSee {{path|division.md}}, {{path|" + CITED_FOLDER + "}} and {{path|board/|hardware/tst-machine/board}}"
    " from {{external|" + VENDOR + "}}.\n"
)


def cite(root: str) -> None:
    """Gives the synthetic project a cited file, a cited folder and a vendor's name."""
    write(root, CITED_FILE, "divided\n")
    write(root, IN_CITED_FOLDER, "a sheet\n")
    write(root, template(SPECIFICATION), SPECIFICATION_TEMPLATE + CITATIONS)
    report = generate(root, True)
    assert report["verdict"] == "pass", report["errors"]


@contextlib.contextmanager
def recorded(root: str):
    """Every path under the root that is opened, stat'ed or listed while this holds,
    however the program asks: the calls are wrapped beneath its own helpers."""
    seen: set[str] = set()

    def wrap(real):
        def call(path=".", *args, **kwargs):
            if isinstance(path, (str, os.PathLike)):
                full = os.path.normpath(os.fspath(path))
                if full.startswith(root + os.sep):
                    seen.add(os.path.relpath(full, root).replace(os.sep, "/"))
            return real(path, *args, **kwargs)
        return call

    targets = [(builtins, "open"), (io, "open"), *((os, name) for name in ("open", "stat", "lstat", "listdir", "scandir")),
               *((os.path, name) for name in ("exists", "lexists", "isfile", "isdir", "getsize", "getmtime"))]
    with contextlib.ExitStack() as patches:
        for owner, name in targets:
            patches.enter_context(mock.patch.object(owner, name, wrap(getattr(owner, name))))
        yield seen


def covered(path: str, listed: list[str]) -> bool:
    return round_gate.reads_listed(path, listed) or path + "/" in listed


class TheListingHoldsWhateverTheCheckDependsOn(Project):
    def setUp(self):
        super().setUp()
        cite(self.root)

    def test_every_path_the_commands_open_stat_or_list_is_in_the_listing(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        with recorded(self.root) as seen:
            self.assertEqual("pass", generator.run(self.root, write=False, folder=FOLDER)["verdict"])
            self.assertEqual("pass", generator.run(self.root, write=True, folder=FOLDER)["verdict"])
            listed, report = generator.reads(self.root, FOLDER)
        self.assertEqual("pass", report["verdict"], report["errors"])
        for path in (CITED_FILE, CITED_FOLDER.rstrip("/"), EVIDENCE, SOURCE, FIRST, DECLARATION, PART, REFERENCE):
            self.assertIn(path, seen)  # The recorder sees each kind of dependency.
        # Left out by design, and shown below to fail the listing when they come to matter:
        # the search of the graph by node name, and a vendor's name that is no path.
        search = {path for path in seen
                  if (path == "specs" or path.startswith("specs/")) and os.path.isdir(os.path.join(self.root, path))}
        vendor = {VENDOR, f"{FOLDER}/{VENDOR}"}
        self.assertEqual([], sorted(p for p in seen - search - vendor if not covered(p, listed)))
        self.assertIn(CITED_FILE, listed)
        self.assertIn(CITED_FOLDER, listed)
        self.assertNotIn(CITED_FOLDER.rstrip("/"), listed)
        self.assertFalse([p for p in listed if VENDOR in p])
        self.assertNotIn(UNRELATED, listed)

    def test_what_the_listing_leaves_out_fails_it_when_it_comes_to_matter(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        for path, content, kind in (
            (VENDOR, "now a file\n", "source-malformed"),
            ("specs/other/DEC-TEST-001.req.yaml", node("DEC-TEST-001", "Doubled"), "source-malformed"),
        ):
            with self.subTest(path=path):
                write(self.root, path, content)
                _, report = generator.reads(self.root, FOLDER)
                self.assertEqual("fail", report["verdict"])
                self.assertIn(kind, [error["kind"] for error in report["errors"]])
                os.remove(os.path.join(self.root, path))

    def test_a_cited_path_outside_the_repository_is_refused(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        outside = os.path.basename(self.root)
        write(self.root, template(SPECIFICATION), SPECIFICATION_TEMPLATE + "{{path|../" + outside + "}}\n")
        self.assert_error("path-missing", f"../{outside}", "does not exist")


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
        self.assertEqual("pass", generate(root, True)["verdict"])
        self.repository.commit("the synthetic project")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "-B", "feature")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.log = os.path.join(scratch.name, "asked.log")
        self.failing = os.path.join(scratch.name, "failing")
        self.task = os.path.join(scratch.name, "task")
        with open(self.task, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                f'echo "$1" >> "{self.log}"\n'
                f'if [ "$1" = "{DOCS_READS}" ] && [ -f "{self.failing}.empty" ]; then exit 0; fi\n'
                f'if [ -f "{self.failing}" ] && grep -qx "$1" "{self.failing}"; then exit 3; fi\n'
                f'case "$1" in\n'
                f'  {DOCS_READS}) exec "{sys.executable}" "{SCRIPT}" reads --root . --machine {FOLDER} ;;\n'
                f'  {DOCS_CHECK}) exec "{sys.executable}" "{SCRIPT}" check --root . --machine {FOLDER} ;;\n'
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
        with open(self.failing, "w", encoding="utf-8") as handle:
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
        write(self.repository.root, f"{FOLDER}/templates/new.tmpl", "new\n")
        self.assert_ran(f"{FOLDER}/templates/new.tmpl")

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

    def test_a_listing_that_succeeds_and_names_no_file_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        write(self.repository.root, UNRELATED, node("DEC-TEST-099", "Reworded"))
        write(os.path.dirname(self.failing), os.path.basename(self.failing) + ".empty", "")
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn(DOCS_CHECK, asked)
        self.assertIn("the listing succeeded and named no file", self.closing(result))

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


class TheRoundChecksTheDocumentsWhenACitedPathChanges(RoundProject):
    def setUp(self):
        super().setUp()
        self.repository.git("checkout", "-q", "main")
        cite(self.repository.root)
        self.repository.commit("cited paths")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "-B", "feature")

    def test_a_changed_cited_file_or_a_path_under_a_cited_folder_runs_the_check(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        for path in (CITED_FILE, IN_CITED_FOLDER, CITED_FOLDER + "added.txt"):
            with self.subTest(path=path):
                write(self.repository.root, path, "changed\n")
                self.assert_ran(path)
                self.repository.git("checkout", "-q", "--", ".")
                self.repository.git("clean", "-qfd")

    def test_a_renamed_or_deleted_cited_path_runs_the_check_which_names_it(self):
        # SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES.C3: The divergence check runs in the round when the documents or their sources change, and nightly
        for path, moved, named in (
            (CITED_FILE, f"{FOLDER}/renamed.md", "division.md"),
            (IN_CITED_FOLDER, None, CITED_FOLDER),
        ):
            with self.subTest(path=path):
                full = os.path.join(self.repository.root, path)
                if moved:
                    os.rename(full, os.path.join(self.repository.root, moved))
                else:
                    shutil.rmtree(os.path.dirname(full))
                result, asked = self.gate()
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertIn(DOCS_CHECK, asked)
                self.assertIn(f"the cited path {named} does not exist", result.stdout)
                self.repository.git("checkout", "-q", "--", ".")
                self.repository.git("clean", "-qfd")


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
