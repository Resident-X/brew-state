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

import ast
import builtins
import contextlib
import io
import json
import os
import re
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
CHANNELS = f"{FOLDER}/tables/channels.yaml"
GRADES = f"{FOLDER}/controller-board-design-constraints.md"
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
    "Ref,Qty,Item\nP1,{{count|tst-pump}}," + cell("Tst pump", "AB123", "`AB123` driver") + " driver\n"
    "P2,1," + cell("Tst heater", "470", "470 W element.") + " W heater\n"
)
SHEET_TEMPLATE = (
    f"Ref,Qty,Serves\nE1,{pin('3', 'count', 'tst-key')},REQ-TEST-001\n"
    "E2,1," + cell("Tst heater", "470", "470 W element.") + " W\n"
)

GRADES_TEXT = (
    "# Constraints\n\n### Evidence grades\n\nEach value carries one of these grades.\n\n"
    "| Grade | Meaning |\n|---|---|\n| **measured** | Read with an instrument. |\n"
    "| **parts list** | Read off the parts list. |\n| **inferred** | Worked out from other entries. |\n"
    "| **owner statement** | Stated by the owner. |\n\n### Supply\n\nNothing here.\n"
)


def channel_rows(*rows: tuple[str, str, int, str]) -> str:
    """A channel table of rows (id, signal, count, grade), each read off a synthetic parts list."""
    text = "columns:\n  channel: text\n  signal: text\n  count: count\nrows:\n"
    for identifier, signal, count, grade in rows:
        text += (f"  - id: {identifier}\n    channel: {identifier.replace('-', ' ').capitalize()}\n"
                 f"    signal: {signal}\n    count: {count}\n"
                 f"    provenance: {{grade: {grade}, basis: the synthetic parts list}}\n")
    return text


CHANNELS_TEXT = channel_rows(("tst-pump", "AB123 driver", 2, "parts list"),
                             ("tst-key", "contact closure", 3, "owner statement"),
                             ("tst-heater", "element", 1, "measured"))

PROJECT = {
    CHANNELS: CHANNELS_TEXT,
    GRADES: GRADES_TEXT,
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
    DECISION: node("DEC-TEST-001", "A synthetic decision").replace("type: criterion", "type: decision"),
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
        write(self.root, template(SHEET), b'Ref,Qty\r\n"E,1","{{count|tst-key}} ""keys"""\r\n')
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
        write(self.root, template(SHEET), marker("count", "tst-key+1") + " "
              + pin("six", "count", "tst-pump+tst-key+1") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("4 six\n", read(self.root, SHEET))
        self.replace(CHANNELS, "count: 3", "count: 4")
        self.assert_error("pin-differs", CHANNELS, 'now gives "7"')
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
        self.replace(CHANNELS, "count: 2", "count: 4")
        self.assert_differs(PURCHASE, CHANNELS)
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
            ("count", CHANNELS, "count: 3", "count: 4", "3", "4"),
        ):
            with self.subTest(source=name):
                original = read(self.root, path)
                self.replace(path, old, new)
                source = path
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

    def test_a_stray_or_escaped_backtick_does_not_keep_a_comment_alive(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: an anchor naming a rendered note template fails when the anchored sentence is absent or occurs more than once
        original = read(self.root, REFERENCE)
        before = "A first sentence. Element\nrated 470 W. A last one."
        said = "Element rated 470 W. It drew 6.25 V."
        for name, text in (
            ("list items", f"- the 5` mark\n<!-- {said} -->\n- a `name`"),
            ("heading", f"#### A ` stray\n<!--\n{said}\n-->\nThen `x`."),
            ("escaped", f"An escaped \\` tick <!-- {said} --> and `x`."),
            ("escaped closer", f"A ` tick <!-- {said} --> and \\` more."),
        ):
            with self.subTest(name):
                write(self.root, REFERENCE, original.replace(before, text).replace("Still rated 470 W.", "Same."))
                write(self.root, template(SHEET), rated() + "\n")
                error = self.assert_error("anchor-absent", REFERENCE, '"Element rated 470 W."')
                self.assertIn("ERROR [anchor-absent]", run(self.root, "check").stdout)
                self.assertIn(error, json.loads(run(self.root, "check", "--format", "json").stdout)["errors"])
                # No source states what the comment holds, so it may be declared authored.
                write(self.root, REFERENCE, original)
                write(self.root, NOTES, f"# N\n\n{text}\n")
                write(self.root, template(SHEET), "Ref,Serves\nE1,{{authored|6.25 V|derived}}\n")
                self.assert_passes_once_regenerated()
                os.remove(os.path.join(self.root, NOTES))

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
        for wording in ("{{count|tst-pump+}}", "{{count|+tst-pump}}", "{{count|tst-pump+ +1}}",
                        pin("2", "count", "tst-pump+")):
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
                ("{{row|tst-pump|signal}}\n", "is no marker"),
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
        self.replace(CHANNELS, "count: 2", "count: " + "9" * 5000)
        self.assert_error("source-malformed", CHANNELS, "ValueError")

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
        f"{FOLDER}/", GRADES, CHANNELS, f"{FOLDER}/tables/", f"{FOLDER}/tables/dated-records.yaml",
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

    def test_a_changed_table_file_selects_the_check_and_a_file_no_listing_holds_does_not(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C7: The machine record regenerates in agreement with the channel table
        text = read(self.repository.root, CHANNELS)
        write(self.repository.root, CHANNELS, text.replace("the synthetic parts list", "the synthetic parts list again"))
        self.assert_ran(CHANNELS)
        self.repository.git("checkout", "-q", "--", ".")
        write(self.repository.root, f"{FOLDER}/tables/new.yaml", "columns: {a: text}\nrows: []\n")
        self.assert_ran(f"{FOLDER}/tables/new.yaml")
        self.repository.git("checkout", "-q", "--", ".")
        os.remove(os.path.join(self.repository.root, f"{FOLDER}/tables/new.yaml"))
        write(self.repository.root, "docs/other-machine/tables/unrelated.yaml", "columns: {a: text}\nrows: []\n")
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn(DOCS_CHECK, asked)
        self.assertIn(f"The {UNIT} was correctly SKIPPED", self.closing(result))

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


FACTS = f"{FOLDER}/tables/facts.yaml"
FACT_COLUMNS = {
    "note": "text", "rating": "figure", "qty": "count", "link": "reference",
    "spare": {"kind": "text", "none": "Not applicable"},
}
READING = {"grade": "measured", "basis": "a reading on the synthetic machine"}


def fact(identifier="f1", **changes) -> dict:
    """One well-formed row of the synthetic facts table, with some cells changed;
    a change to None leaves that key out."""
    row = {"id": identifier, "note": "a note", "rating": "4.80 A", "qty": 3, "link": "channels:tst-pump",
           "spare": "none", "provenance": dict(READING)}
    row.update(changes)
    return {key: value for key, value in row.items() if value is not None}


class TheTableForm(Project):
    """A table of the machine's folder is held to the table form, and each refusal names the table, row and column."""

    def put(self, *rows, columns=None, name="facts") -> str:
        path = f"{FOLDER}/tables/{name}.yaml"
        write(self.root, path, yaml.safe_dump({"columns": columns or FACT_COLUMNS, "rows": list(rows)},
                                              sort_keys=False, allow_unicode=True))
        return path

    def use(self, *cells: str) -> None:
        """Substitute cells of the synthetic table's first row in the sheet."""
        write(self.root, template(SHEET), "".join(marker("row", "facts", "f1", cell) + "\n" for cell in cells))

    def refused(self, kind: str, words: str, row: str | None, column: str | None, table: str = "facts") -> dict:
        path = f"{FOLDER}/tables/{table}.yaml"
        found = [e for e in self.errors() if e["kind"] == kind and words in e["message"]]
        self.assertTrue(found, (kind, words, self.errors()))
        error = found[0]
        self.assertEqual(path, error["source"])
        self.assertEqual((table, row, column), (error["table"], error["row"], error["column"]))
        self.assertIn(path, error["message"])
        if row:
            self.assertIn(repr(row), error["message"])
        if column:
            self.assertIn(repr(column), error["message"])
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode, text.stdout)
        self.assertIn(f"ERROR [{kind}]", text.stdout)
        self.assertIn(error["message"], text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn((kind, table, row, column),
                      [(e["kind"], e.get("table"), e.get("row"), e.get("column")) for e in machine["errors"]])
        return error

    def test_a_well_formed_table_passes_and_a_none_cell_renders_as_its_head_declares(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1"), fact("f2", spare="a spare"))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        write(self.root, template(SHEET), "{{row|facts|f1|spare}}|{{row|facts|f2|spare}}|{{row|facts|f1|rating}}|"
              "{{row|facts|f1|qty}}|{{row|facts|f1|link}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("Not applicable|a spare|4.80 A|3|channels:tst-pump\n", read(self.root, SHEET))
        self.put(fact("f1"), columns={**FACT_COLUMNS, "spare": "text"})
        write(self.root, template(SHEET), "{{row|facts|f1|spare}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("none\n", read(self.root, SHEET))

    def test_a_row_without_an_id_or_with_a_repeated_one_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1"), fact(None))
        self.refused("table-row-id", "has no id", "#2", "id")
        self.put(fact("f1"), fact("f1", note="another"))
        self.refused("table-row-id", "repeats the id 'f1'", "f1", "id")
        self.put(fact("f1"), fact("  "))
        self.refused("table-row-id", "has no id", "#2", "id")
        self.put(fact("f1"), "not a mapping")
        self.refused("table-row", "no mapping of columns", "#2", None)

    def test_a_row_that_omits_a_declared_column_or_carries_an_undeclared_one_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", rating=None))
        self.refused("table-column", "omits a column the table declares", "f1", "rating")
        self.put(fact("f1", extra="x"))
        self.refused("table-column", "carries a column the table does not declare", "f1", "extra")

    def test_a_head_that_declares_no_column_kind_or_a_reserved_name_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1"), columns={**FACT_COLUMNS, "note": "prose"})
        self.refused("table-head", "declares no column kind", None, "note")
        self.put(fact("f1"), columns={**FACT_COLUMNS, "provenance": "text"})
        self.refused("table-head", "a row's own key", None, "provenance")
        write(self.root, FACTS, "rows: []\n")
        self.refused("table-head", "declares no columns", None, None)
        write(self.root, FACTS, "columns: {note: text}\n")
        self.refused("table-head", "holds no `rows` list", None, None)
        write(self.root, FACTS, "- a list\n")
        self.assert_error("source-malformed", FACTS, "holds no mapping")

    def test_a_figure_in_an_unknown_unit_or_a_count_that_is_not_whole_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        for written in ("4.80 flurbs", "4.80", "A 4.80", "4 A 5 V", "4 A to 5 V", 4.8, ["4.80 A"]):
            with self.subTest(figure=written):
                self.put(fact("f1", rating=written))
                code = "table-figure" if isinstance(written, str) else "table-cell"
                self.refused(code, "", "f1", "rating")
        for written in (2.5, "3", -1, True):
            with self.subTest(count=written):
                self.put(fact("f1", qty=written))
                self.refused("table-count", "", "f1", "qty")
        for written in ("4.80 A", "0.4-2.5 V", "1 000.50 kohm", "85–90 °C", "none"):
            with self.subTest(good=written):
                self.put(fact("f1", rating=written))
                self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])

    def test_a_reference_to_a_row_that_does_not_exist_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        for written in ("channels:no-such-row", "no-such-table:tst-pump", "tst-pump", "channels:"):
            with self.subTest(reference=written):
                self.put(fact("f1", link=written))
                self.refused("table-reference", "names no row of a table", "f1", "link")

    def test_a_listed_criterion_that_is_absent_or_not_active_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", criteria=["REQ-TEST-001.C1", "REQ-TEST-001.C2"]))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        self.put(fact("f1", criteria=["REQ-TEST-001.C9"]))
        self.refused("table-node", "REQ-TEST-001.C9 cannot be used", "f1", "criteria")
        write(self.root, SECOND, node("REQ-TEST-001.C2", "Second", status="deprecated"))
        self.put(fact("f1", criteria=["REQ-TEST-001.C2"]))
        self.refused("table-node", "REQ-TEST-001.C2 is not active", "f1", "criteria")
        self.put(fact("f1", criteria="REQ-TEST-001.C1"))
        self.refused("table-criteria", "something other than a list of ids", "f1", "criteria")

    def test_a_row_with_no_provenance_or_more_than_one_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", provenance=None))
        self.refused("table-provenance", "carries no provenance", "f1", "provenance")
        self.put(fact("f1", provenance={}))
        self.refused("table-provenance", "carries no provenance", "f1", "provenance")
        self.put(fact("f1", provenance=[dict(READING), dict(READING)]))
        self.refused("table-provenance", "carries 2 provenances", "f1", "provenance")
        self.put(fact("f1", provenance={**READING, "decision": "DEC-TEST-001"}))
        self.refused("table-provenance", "more than one provenance (grade, decision)", "f1", "provenance")
        self.put(fact("f1", provenance={"basis": "alone"}))
        self.refused("table-provenance", "no provenance kind", "f1", "provenance")
        self.put(fact("f1", provenance={"pending": "later", "node": "REQ-TEST-001.C1"}))
        self.refused("table-provenance", "a pending mark belongs to the cell", "f1", "provenance")

    def test_a_grade_the_shared_vocabulary_does_not_hold_or_without_a_basis_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", provenance={"grade": "hearsay", "basis": "a rumour"}))
        error = self.refused("table-grade", "'hearsay' is none of the shared evidence grades", "f1", "provenance")
        self.assertIn(GRADES, error["message"])
        for basis in (None, "", "  "):
            self.put(fact("f1", provenance={"grade": "measured", **({} if basis is None else {"basis": basis})}))
            self.refused("table-basis", "carries no basis", "f1", "provenance")
        self.put(fact("f1", provenance={"grade": "measured", "basis": "x", "inputs": ["facts:f2"]}))
        self.refused("table-inputs", "only an inferred grade names inputs", "f1", "provenance")
        os.remove(os.path.join(self.root, GRADES))
        self.put(fact("f1"))
        self.assert_error("source-missing", GRADES, "is missing")

    def test_an_inferred_grade_names_inputs_that_resolve_to_rows(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        worked = {"grade": "inferred", "basis": "worked from the pump's rating"}
        self.put(fact("f1", provenance={**worked, "inputs": ["facts:f2", "channels:tst-pump"]}), fact("f2"))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        for inputs in (None, [], "facts:f2", [3]):
            self.put(fact("f1", provenance={**worked, **({} if inputs is None else {"inputs": inputs})}), fact("f2"))
            self.refused("table-inputs", "names no inputs", "f1", "provenance")
        self.put(fact("f1", provenance={**worked, "inputs": ["facts:f2"], "record": "a record"}), fact("f2"))
        self.refused("table-provenance", "has no key 'record'", "f1", "provenance")
        self.put(fact("f1", provenance={**worked, "inputs": ["facts:gone"]}), fact("f2"))
        self.refused("table-reference", "'facts:gone' names no row", "f1", "provenance")

    def test_an_inferred_grade_naming_its_own_row_as_an_input_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        worked = {"grade": "inferred", "basis": "worked from itself"}
        for inputs in (["facts:f1"], ["facts:f2", "facts:f1"]):
            self.put(fact("f1", provenance={**worked, "inputs": inputs}), fact("f2"))
            self.refused("table-inputs", "names its own row as an input", "f1", "provenance")

    def test_a_decision_provenance_names_an_active_decision_node(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", provenance={"decision": "DEC-TEST-001"}))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        for named, words in (("DEC-TEST-404", "cannot be used"), ("REQ-TEST-001.C1", "is no decision"), ("", "names no decision"),
                             (None, "names no decision")):
            self.put(fact("f1", provenance={"decision": named}))
            self.refused("table-provenance" if not named else "table-node", words, "f1", "provenance")
        write(self.root, DECISION, node("DEC-TEST-001", "Gone", status="deprecated").replace("criterion", "decision"))
        self.put(fact("f1", provenance={"decision": "DEC-TEST-001"}))
        self.refused("table-node", "DEC-TEST-001 is not active", "f1", "provenance")

    def test_a_pending_cell_names_active_work_holds_no_value_and_renders_the_mark(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        pending = {"pending": "not yet read; read at bring-up", "node": "REQ-TEST-001.C1"}
        self.put(fact("f1", rating={"provenance": pending}))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        self.use("rating")
        self.assert_passes_once_regenerated()
        self.assertEqual("pending (not yet read; read at bring-up; `REQ-TEST-001.C1`)\n", read(self.root, SHEET))
        self.put(fact("f1", rating={"bold": True, "provenance": pending}))
        self.assert_passes_once_regenerated()
        self.assertEqual("**pending** (not yet read; read at bring-up; `REQ-TEST-001.C1`)\n", read(self.root, SHEET))
        self.put(fact("f1", rating={"value": "4.80 A", "provenance": pending}))
        self.refused("table-pending", "holds a value", "f1", "rating")
        for broken, kind, words in (
            ({"pending": "words", "node": "DEC-TEST-404"}, "table-node", "DEC-TEST-404 cannot be used"),
            ({"pending": "words"}, "table-pending", "names no graph node"),
            ({"pending": "", "node": "REQ-TEST-001.C1"}, "table-pending", "says in no words"),
            ({"pending": "words", "node": "REQ-TEST-001.C1", "value": "x"}, "table-provenance", "has no key 'value'"),
        ):
            self.put(fact("f1", rating={"provenance": broken}))
            self.refused(kind, words, "f1", "rating")
        write(self.root, SECOND, node("REQ-TEST-001.C2", "Second", status="deprecated"))
        self.put(fact("f1", rating={"provenance": {**pending, "node": "REQ-TEST-001.C2"}}))
        self.refused("table-node", "REQ-TEST-001.C2 is not active", "f1", "rating")

    def test_a_cell_with_its_own_provenance_is_governed_by_it(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        own = {"value": "4.80 A", "provenance": {"decision": "DEC-TEST-001"}}
        self.put(fact("f1", rating=own))
        self.assertEqual("pass", self.check()["verdict"], self.check()["errors"])
        self.put(fact("f1", rating={"value": "4.80 A"}))
        self.refused("table-provenance", "carries no provenance", "f1", "rating")
        self.put(fact("f1", rating={"provenance": {"decision": "DEC-TEST-001"}}))
        self.refused("table-cell", "holds no value", "f1", "rating")
        self.put(fact("f1", rating={**own, "provenance": {"grade": "hearsay", "basis": "x"}}))
        self.refused("table-grade", "'hearsay'", "f1", "rating")

    def test_a_marker_inside_a_text_cell_is_read_in_the_document_that_substitutes_it(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", note="Draws " + p(PARAMETERS, "tst.power_w", "number") + " W; see `{{path|evidence.md}}`."))
        self.use("note")
        self.assert_passes_once_regenerated()
        self.assertEqual("Draws 900 W; see `evidence.md`.\n", read(self.root, SHEET))
        # A figure the cell states outside a marker is judged in the document, which has it undeclared there.
        self.put(fact("f1", note="Draws 143 mA."))
        found = self.errors()
        self.assertEqual({"figure-undeclared"}, {e["kind"] for e in found}, found)
        self.assertEqual([SHEET], [e["document"] for e in found])
        self.assertIn('"143 mA"', found[0]["message"])
        # The same cell, where a document declares it, passes there; in the document that does not it fails there.
        self.put(fact("f1", note="Draws {{authored|143 mA|derived}}."))
        self.assert_passes_once_regenerated()
        # A marker that names nothing is refused where the cell is substituted.
        self.put(fact("f1", note="Cites {{device|No such device}}."))
        self.assert_error("device-not-fitted", REFERENCE, "No such device")

    def test_a_cell_of_the_wrong_yaml_type_is_refused_in_text_and_json_and_never_crashes_the_render(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        for column, wrong, kind, words in (
            ("rating", 5, "table-cell", "is not written as text"),
            ("rating", 4.8, "table-cell", "is not written as text"),
            ("rating", True, "table-cell", "is not written as text"),
            ("rating", None, "table-cell", "is not written as text"),
            ("rating", ["4.8 A"], "table-cell", "is not written as text"),
            ("rating", {"unit": "A"}, "table-cell", "has no key"),
            ("note", 5, "table-cell", "is not written as text"),
            ("note", False, "table-cell", "is not written as text"),
            ("note", None, "table-cell", "is not written as text"),
            ("note", ["a", "b"], "table-cell", "is not written as text"),
            ("qty", "3", "table-count", "is not a whole number"),
            ("qty", True, "table-count", "is not a whole number"),
            ("qty", None, "table-count", "is not a whole number"),
            ("qty", [3], "table-count", "is not a whole number"),
            ("qty", -1, "table-count", "is not a whole number"),
            ("link", 5, "table-cell", "is not written as text"),
            ("link", ["channels:tst-pump"], "table-cell", "is not written as text"),
        ):
            with self.subTest(column=column, written=wrong):
                row = fact("f1")
                row[column] = wrong
                self.put(row)
                self.use(column)
                self.refused(kind, words, "f1", column)
                regenerated = run(self.root, "regenerate")
                for output in (run(self.root, "check", "--format", "json").stdout, regenerated.stdout + regenerated.stderr):
                    self.assertNotIn("Traceback", output)
                    self.assertNotIn("TypeError", output)
                # The marker that substitutes the cell reports it too, naming the cell, on the sheet's line.
                if column != "link":
                    drawn = [e for e in self.errors() if e["document"] == SHEET and e.get("column") == column]
                    self.assertTrue(drawn, self.errors())
                    self.assertEqual({("facts", "f1", column)}, {(e["table"], e["row"], e["column"]) for e in drawn})

    def test_a_figure_row_whose_channel_cell_does_not_substitute_it_is_refused_naming_table_row_and_column(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        figures = {"channel": "reference", "cell": "text", "figure": "figure"}

        def build(signal, cell="signal", channel="channels:tst-pump"):
            write(self.root, CHANNELS, channel_rows(("tst-pump", signal, 2, "parts list")))
            write(self.root, f"{FOLDER}/tables/channel-figures.yaml", yaml.safe_dump({
                "columns": figures,
                "rows": [{"id": "fig-volts", "channel": channel, "cell": cell, "figure": "5 V",
                          "provenance": dict(READING)}]}, sort_keys=False, allow_unicode=True))

        # A row the cell it names substitutes passes.
        build("AB123 driver at {{row|channel-figures|fig-volts|figure}}")
        self.assertEqual([], [e for e in self.errors() if e["kind"] == "figure-orphan"])
        # An orphan: the cell it names says the figure in no marker.
        build("AB123 driver at 5 V")
        error = self.refused("figure-orphan", "does not substitute it", "fig-volts", "cell", table="channel-figures")
        self.assertIn("{{row|channel-figures|fig-volts|COLUMN}}", error["message"])
        self.assertIn("'signal'", error["message"])
        # A misplaced row: another cell of the channel's row substitutes it, the cell the row names does not.
        write(self.root, CHANNELS, channel_rows(("tst-pump", "AB123 driver", 2, "parts list")).replace(
            "channel: Tst pump", "channel: Tst pump {{row|channel-figures|fig-volts|figure}}"))
        self.refused("figure-orphan", "does not substitute it", "fig-volts", "cell", table="channel-figures")
        # A row naming a column the channel table does not declare, or a marker for another row of the table, is an orphan.
        build("AB123 driver at {{row|channel-figures|fig-volts|figure}}", cell="colour")
        self.refused("figure-orphan", "does not declare for row 'tst-pump'", "fig-volts", "cell", table="channel-figures")
        build("AB123 driver at {{row|channel-figures|another|figure}}")
        self.refused("figure-orphan", "does not substitute it", "fig-volts", "cell", table="channel-figures")

    def test_a_quote_from_a_row_marker_inside_a_text_cell_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", note=cell("Tst pump", "AB123", "`AB123` driver")))
        self.refused("table-text", "quote-from-a-row marker", "f1", "note")
        self.put(fact("f1", note="{{unclosed"))
        self.use("note")
        self.assert_error("source-malformed", FACTS, "opened and not closed")

    def test_a_cell_that_substitutes_itself_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        self.put(fact("f1", note="again {{row|facts|f1|note}}"))
        self.use("note")
        self.assert_error("table-cycle", FACTS, "substitutes itself")

    def test_a_table_that_cannot_be_read_is_reported_once_whatever_draws_on_it(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C1: A table row without a unique id, every declared column or one honest provenance is refused
        write(self.root, FACTS, "columns: [unclosed\n")
        self.assert_error("source-malformed", FACTS, "is not YAML")
        write(self.root, FACTS, "")
        self.assert_error("source-empty", FACTS, "is empty")
        self.assertEqual(1, run(self.root, "regenerate").returncode)
        self.assertEqual(1, run(self.root, "reads").returncode)


class TheRowMarkerSubstitutesACellAsWritten(Project):
    def put(self, *rows) -> None:
        write(self.root, FACTS, yaml.safe_dump({"columns": FACT_COLUMNS, "rows": list(rows)},
                                               sort_keys=False, allow_unicode=True))

    def test_a_row_marker_keeps_the_spelling_of_the_cell_it_names(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        spellings = ("4.80 A", "1 000 W", "0.4–2.5 V", "85-90 °C", "12.50 kohm", "10 000.0 mA")
        for written in spellings:
            with self.subTest(figure=written):
                self.put(fact("f1", rating=written))
                write(self.root, template(SHEET), marker("row", "facts", "f1", "rating") + "\n")
                self.assert_passes_once_regenerated()
                self.assertEqual(written + "\n", read(self.root, SHEET))

    def test_a_marker_naming_an_absent_table_row_or_column_is_refused_naming_its_template_line(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1"))
        for wording, kind, source, words in (
            ("{{row|nowhere|f1|rating}}", "table-missing", f"{FOLDER}/tables/nowhere.yaml", "nowhere.yaml is missing"),
            ("{{row|facts|f9|rating}}", "row-missing", FACTS, "has no row 'f9'"),
            ("{{row|facts|f1|colour}}", "column-missing", FACTS, "declares no column 'colour'"),
            ("{{rows|nowhere|rating=9 A|note}}", "table-missing", f"{FOLDER}/tables/nowhere.yaml", "nowhere.yaml is missing"),
            ("{{rows|facts|rating=9 A|note}}", "row-missing", FACTS, "has no row where rating=9 A"),
            ("{{rows|facts|colour=red|note}}", "source-malformed", template(SHEET), "selects by 'colour=red'"),
        ):
            with self.subTest(marker=wording):
                write(self.root, template(SHEET), f"Ref,Item\nfirst line\nE1,{wording}\n")
                error = self.assert_error(kind, source, words)
                self.assertEqual([3], error["lines"])
                if kind != "source-malformed":
                    self.assertIn("line 3 of " + template(SHEET), error["message"])
                text = run(self.root, "check")
                self.assertIn(f"ERROR [{kind}]", text.stdout)
                self.assertIn(words, text.stdout)
                machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                self.assertIn((kind, [3]), [(e["kind"], e["lines"]) for e in machine["errors"]])

    def test_a_marker_with_the_wrong_number_of_fields_is_no_marker(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1"))
        for wording in ("{{row|facts|f1}}", "{{row|facts|f1|rating|x}}", "{{row|facts| |rating}}", "{{rows|facts|note}}"):
            with self.subTest(marker=wording):
                write(self.root, template(SHEET), wording + "\n")
                self.assert_error("source-malformed", template(SHEET), "is no marker")

    def test_a_count_cell_read_with_the_words_field_renders_as_the_number_word(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1", qty=3), fact("f2", qty=0), fact("f3", qty=20))
        write(self.root, template(SHEET), "{{row|facts|f1|qty|words}} {{row|facts|f1|qty|Words}} {{row|facts|f2|qty|words}} "
              "{{row|facts|f3|qty|words}} {{row|facts|f1|qty}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("three Three zero twenty 3\n", read(self.root, SHEET))
        self.put(fact("f1", qty=4), fact("f2", qty=0), fact("f3", qty=20))
        self.assert_differs(SHEET, FACTS)
        self.assert_passes_once_regenerated()
        self.assertEqual("four Four zero twenty 4\n", read(self.root, SHEET))

    def test_the_words_field_beyond_the_list_or_on_a_column_that_is_no_count_is_refused_naming_the_template_line(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1", qty=21), fact("f2", qty="none"))
        for wording, kind, source, words in (
            ("{{row|facts|f1|qty|words}}", "words-range", template(SHEET), "the number words stop at twenty"),
            ("{{row|facts|f1|rating|words}}", "words-column", template(SHEET), "is no count column"),
            ("{{row|facts|f1|note|Words}}", "words-column", template(SHEET), "is no count column"),
            ("{{row|facts|f2|qty|words}}", "value-absent", FACTS, "holds no whole number"),
            ("{{row|facts|f1|qty|digits}}", "source-malformed", template(SHEET), "its fourth field is 'digits'"),
            ("{{row|facts|f1|qty|words|more}}", "source-malformed", template(SHEET), "is no marker"),
            ("{{count|tst-pump|digits}}", "source-malformed", template(SHEET), "its second field is 'digits'"),
        ):
            with self.subTest(marker=wording):
                write(self.root, template(SHEET), f"Ref,Item\nfirst line\nE1,{wording}\n")
                error = self.assert_error(kind, source, words)
                self.assertEqual([3], error["lines"])
                if kind in ("words-range", "words-column"):
                    self.assertIn("line 3", error["message"])
                    self.assertIn("facts", error["message"])
                text = run(self.root, "check")
                self.assertIn(f"ERROR [{kind}]", text.stdout)
                self.assertIn(words, text.stdout)
                machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                self.assertIn((kind, [3]), [(e["kind"], e["lines"]) for e in machine["errors"]])
        write(self.root, template(SHEET), "Ref,Item\nE1,{{row|facts|f1|qty|words}}\n")
        error = self.assert_error("words-range", template(SHEET), "the number words stop at twenty")
        self.assertEqual(("facts", "f1", "qty"), (error["table"], error["row"], error["column"]))

    def test_the_all_capital_words_field_renders_a_count_and_a_sum_and_is_refused_where_the_words_field_is(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C6: Each bare integer under three digits and each number word in the documents this increment changes that states a channel count is read and is a substitution rendered as the word where the record wrote the word and as the digit where it wrote the digit; each that states a count of channel rows is read and listed in the evidence with its line, and stays prose for the computed figures increment.
        self.put(fact("f1", qty=3), fact("f2", qty=21))
        write(self.root, template(SHEET), "{{row|facts|f1|qty|WORDS}} {{row|facts|f1|qty|Words}} {{count|tst-pump+tst-key|WORDS}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("THREE Three FIVE\n", read(self.root, SHEET))
        for wording, kind, words in (
            ("{{row|facts|f1|rating|WORDS}}", "words-column", "is no count column"),
            ("{{row|facts|f2|qty|WORDS}}", "words-range", "the number words stop at twenty"),
            ("{{row|facts|f1|qty|WoRDS}}", "source-malformed", "its fourth field is 'WoRDS'"),
            ("{{count|tst-pump|WoRDS}}", "source-malformed", "its second field is 'WoRDS'"),
        ):
            with self.subTest(marker=wording):
                write(self.root, template(SHEET), f"Ref,Item\nfirst line\nE1,{wording}\n")
                self.assert_error(kind, template(SHEET), words)
                text = run(self.root, "check")
                self.assertIn(f"ERROR [{kind}]", text.stdout)
                self.assertIn(words, text.stdout)
                machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                self.assertIn((kind, [3]), [(e["kind"], e["lines"]) for e in machine["errors"]])

    def test_the_count_marker_with_the_words_field_renders_the_sum_as_a_number_word(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        write(self.root, template(SHEET), "{{count|tst-pump+tst-key|words}} {{count|tst-pump+tst-key|Words}} {{count|tst-pump+tst-key}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("five Five 5\n", read(self.root, SHEET))
        self.replace(CHANNELS, "count: 2", "count: 20")
        write(self.root, template(SHEET), "Ref,Item\nE1,{{count|tst-pump+tst-key|words}}\n")
        error = self.assert_error("words-range", template(SHEET), "the number words stop at twenty")
        self.assertEqual([2], error["lines"])
        text = run(self.root, "check")
        self.assertIn("ERROR [words-range]", text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn("words-range", [e["kind"] for e in machine["errors"]])

    def test_changing_one_row_and_regenerating_changes_every_document_at_every_marker_naming_it(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1", rating="4.80 A"))
        here = marker("row", "facts", "f1", "rating")
        for document in (ENUMERATION, SPECIFICATION, PURCHASE, SHEET):
            path = template(document)
            write(self.root, path, read(self.root, path).rstrip("\n") + f"\nreach {here} and {here} again\n")
        self.assert_passes_once_regenerated()
        for document in DOCUMENTS:
            self.assertIn("reach 4.80 A and 4.80 A again", read(self.root, document))
        self.put(fact("f1", rating="4.85 A"))
        report = self.check()
        self.assertEqual("fail", report["verdict"])
        reached = {}
        for entry in report["documents"]:
            self.assertEqual("differs", entry["status"], entry)
            reached[entry["document"]] = [(d["source"], d["locator"]) for d in entry["differences"]]
        self.assertEqual(set(DOCUMENTS), set(reached))
        for document, drawn in reached.items():
            self.assertEqual({(FACTS, 'row "f1", column rating')}, set(drawn), document)
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        for document in DOCUMENTS:
            self.assertIn(f"{document} DIFFERS from regenerated output", text.stdout)
        self.assertIn(f'from {FACTS} (row "f1", column rating)', text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertEqual(set(DOCUMENTS), {d["document"] for d in machine["documents"] if d["status"] == "differs"})
        self.assertEqual({(FACTS, 'row "f1", column rating')},
                         {(diff["source"], diff["locator"]) for d in machine["documents"] for diff in d["differences"]})
        self.assert_passes_once_regenerated()
        for document in DOCUMENTS:
            self.assertIn("reach 4.85 A and 4.85 A again", read(self.root, document))
            self.assertNotIn("4.80", read(self.root, document))

    def test_a_text_cell_that_changes_reaches_the_document_through_the_row(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1", note="first wording"))
        write(self.root, template(SHEET), "Ref,Item\nE1," + marker("row", "facts", "f1", "note") + "\n")
        self.assert_passes_once_regenerated()
        self.put(fact("f1", note="second wording"))
        entry = self.assert_differs(SHEET, FACTS)
        self.assertEqual('row "f1", column note', entry["differences"][0]["locator"])
        self.assert_passes_once_regenerated()
        self.assertEqual("Ref,Item\nE1,second wording\n", read(self.root, SHEET))

    def test_a_rows_marker_renders_the_selected_rows_of_a_table_in_file_order(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C12: A row marker substitutes a cell as written, and a changed row unregenerated fails the check naming each document it reaches
        self.put(fact("f1", note="one", qty=1, spare="s1"), fact("f2", note="two", qty=2, spare="none"),
                 fact("f3", note="three", qty=3, spare="s3"))
        write(self.root, template(SHEET), "{{rows|facts|spare=s1,s3|note;qty+spare}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("| one | 1 s1 |\n| three | 3 s3 |\n", read(self.root, SHEET))
        write(self.root, template(SHEET), "{{rows|facts|spare=none|note;qty+spare;spare}}\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("| two | 2 | Not applicable |\n", read(self.root, SHEET))
        self.put(fact("f1", note="one", qty=1, spare="s1"), fact("f2", note="changed", qty=2, spare="none"))
        self.assert_differs(SHEET, FACTS)


class TheCountMarkerReadsTheCountColumn(Project):
    def test_the_count_marker_reads_the_channel_tables_count_column_by_row_id(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        write(self.root, template(SHEET), marker("count", "tst-pump+tst-key+1") + " "
              + pin("6", "count", "tst-pump+tst-key+1") + "\n")
        self.assert_passes_once_regenerated()
        self.assertEqual("6 6\n", read(self.root, SHEET))
        # The leading figure of the enumeration's Count cell is no source: the cell may say anything.
        self.replace(template(ENUMERATION), "| 2 (one each) |", "| 99 (one each) |")
        self.assert_passes_once_regenerated()
        self.assertEqual("6 6\n", read(self.root, SHEET))
        write(self.root, template(SHEET), marker("count", "tst-pump+tst-key+1") + "\n")
        self.assert_passes_once_regenerated()
        self.replace(CHANNELS, "count: 2", "count: 5")
        self.assert_differs(SHEET, CHANNELS)

    def test_a_count_read_by_channel_name_is_refused_naming_the_row_id_to_use(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        write(self.root, template(SHEET), "Ref,Qty\nE1,{{count|Tst pump}}\n")
        error = self.assert_error("count-from-prose", template(SHEET), "{{count|tst-pump}}")
        self.assertIn("line 2", error["message"])
        self.assertEqual([2], error["lines"])
        text = run(self.root, "check")
        self.assertIn("ERROR [count-from-prose]", text.stdout)
        self.assertIn("write {{count|tst-pump}}", text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn("count-from-prose", [e["kind"] for e in machine["errors"]])
        write(self.root, template(SHEET), "Ref,Qty\nE1," + pin("2", "count", "Tst pump") + "\n")
        error = self.assert_error("count-from-prose", template(SHEET), "{{count|tst-pump}}")
        self.assertIn("line 2", error["message"])
        self.assertEqual([2], error["lines"])
        text = run(self.root, "check")
        self.assertIn("ERROR [count-from-prose]", text.stdout)
        self.assertIn("write {{count|tst-pump}}", text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn("count-from-prose", [e["kind"] for e in machine["errors"]])
        write(self.root, template(SHEET), "Ref,Qty\nE1,{{count|no-such}}\n")
        self.assert_error("row-missing", CHANNELS, "has no row 'no-such'")

    def test_a_quote_from_a_row_anchor_naming_the_count_column_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        write(self.root, template(SHEET), "Ref,Qty\nE1," + cell("Tst pump", "2", "2 (one each)", "Count") + "\n")
        error = self.assert_error("count-from-prose", template(SHEET), "reads a count from the Count cell")
        self.assertIn("{{count|tst-pump}}", error["message"])
        self.assertIn("line 2", error["message"])
        self.assertIn("count-from-prose", [e["kind"] for e in json.loads(
            run(self.root, "check", "--format", "json").stdout)["errors"]])
        self.assertIn("ERROR [count-from-prose]", run(self.root, "check").stdout)
        write(self.root, template(SHEET), "Ref,Qty\nE1," + cell("Tst nothing", "2", "2", "Count") + "\n")
        self.assert_error("count-from-prose", template(SHEET), "reads a count from the Count cell")

    def test_a_count_cell_that_is_no_whole_number_is_refused_naming_table_row_and_column(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        for written in ("2 (one each)", "2.5", "two", "-1", "'3'", "null"):
            with self.subTest(written=written):
                self.replace(CHANNELS, "count: 2", f"count: {written}")
                found = [e for e in self.errors() if e["kind"] in ("table-count", "table-cell")]
                self.assertTrue(found, written)
                self.assertEqual(("channels", "tst-pump", "count"), (found[0]["table"], found[0]["row"], found[0]["column"]))
                self.assertIn("ERROR [", run(self.root, "check").stdout)
                self.replace(CHANNELS, f"count: {written}", "count: 2")

    def test_a_count_whose_row_holds_no_number_is_refused(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C8: The in-flight count-cell source is removed with its tests
        self.replace(CHANNELS, "count: 2", "count: none")
        write(self.root, template(SHEET), "Ref,Qty\nE1,{{count|tst-pump}}\n")
        self.assert_error("value-absent", CHANNELS, "holds no whole number")
        os.remove(os.path.join(self.root, CHANNELS))
        self.assert_error("table-missing", CHANNELS, "is missing")


#: Each count of channels or rows stated in the wording of a template, as read: none is a count of the
#: enumeration's channels that the table holds, so each stays prose until the computed figures substitute it.
READ_COUNTS_OF_ROWS = [
    ("controller-io.md", "three channels"), ("controller-io.md", "Five rows"), ("controller-io.md", "three rows"),
    ("controller-io.md", "Five channels"), ("controller-io.md", "two channels"), ("controller-io.md", "Three channels"),
    ("controller-io.md", "two heater rows"), ("controller-io.md", "two pump rows"), ("controller-io.md", "five rows"),
    ("component-specification.md", "four channels"), ("component-specification.md", "four channels"),
    ("component-specification.md", "two relay-switched valve channels"),
    ("component-specification.md", "two heater channels"), ("component-specification.md", "two heater channels"),
    ("component-specification.md", "7 channel"),
    ("component-specification.md", "two channels"), ("component-specification.md", "seven timer channels"),
    ("component-specification.md", "One row"), ("component-specification.md", "one is a channel"),
    ("component-specification.md", "seven channels"), ("component-specification.md", "three of four channels"),
    ("component-specification.md", "nine channels"), ("component-specification.md", "Three PT1000 channels"),
    ("component-specification.md", "one row"), ("component-specification.md", "Two rows"),
]

MACHINE = generator.DEFAULT_MACHINE
REAL_TABLES = f"{MACHINE}/tables"
REAL_DOCUMENTS = (f"{MACHINE}/controller-io.md", f"{MACHINE}/component-specification.md",
                  f"{MACHINE}/controller-io-bom.csv", f"{MACHINE}/control-board-electrical-requirements.csv")


def real_table(name: str) -> dict:
    with open(os.path.join(REPOSITORY, REAL_TABLES, name + ".yaml"), encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def real_text(path: str) -> str:
    with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
        return handle.read()


class TheRealMachineRecordRendersFromItsChannelTable(unittest.TestCase):
    """The one place the tests read the real machine folder: its table and what the table is rendered into."""

    def test_the_check_over_the_real_machine_folder_passes(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C7: The machine record regenerates in agreement with the channel table
        report = generator.run(REPOSITORY, write=False)
        self.assertEqual(("pass", []), (report["verdict"], report["errors"]), report)
        self.assertEqual({"current"}, {entry["status"] for entry in report["documents"]})
        result = subprocess.run([sys.executable, SCRIPT, "check", "--root", REPOSITORY, "--format", "json"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual("pass", json.loads(result.stdout)["verdict"])
        text = subprocess.run([sys.executable, SCRIPT, "check", "--root", REPOSITORY],
                              capture_output=True, text=True, check=False)
        self.assertIn("PASSED: 8 document(s) match regenerated output.", text.stdout)

    def test_the_reads_listing_names_the_tables(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C7: The machine record regenerates in agreement with the channel table
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        for path in (f"{REAL_TABLES}/channels.yaml", f"{REAL_TABLES}/channel-figures.yaml", f"{REAL_TABLES}/",
                     f"{MACHINE}/controller-board-design-constraints.md"):
            self.assertIn(path, listed)
        # A table added to the folder is selected by the folder, before any marker names it.
        self.assertTrue(round_gate.reads(f"{REAL_TABLES}/another.yaml", listed))
        self.assertFalse(round_gate.reads("docs/unlisted/other.yaml", listed))
        self.assertTrue(round_gate.reads_listed(f"{REAL_TABLES}/another.yaml", listed))
        self.assertTrue(round_gate.reads_listed(f"{REAL_TABLES}/channel-figures.yaml", listed))
        self.assertFalse(round_gate.reads_listed("docs/unlisted/other.yaml", listed))

    def test_the_channel_table_holds_every_channel_the_enumeration_lists_with_its_harness_and_status(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        table = real_table("channels")
        rows = table["rows"]
        self.assertEqual(32, len(rows))
        self.assertEqual({"enumerated": 24, "allocated": 3, "anticipated": 3, "not fitted": 2},
                         {status: [r["status"] for r in rows].count(status)
                          for status in ("enumerated", "allocated", "anticipated", "not fitted")})
        self.assertEqual(len({r["id"] for r in rows}), 32)
        for column in ("channel", "direction", "signal", "peripheral class", "count", "retention", "safety-relevant",
                       "accuracy", "resolution", "update rate", "source", "harness", "harness reason", "status",
                       "signal kind", "header and controller pins", "controller hardware", "origin"):
            self.assertIn(column, table["columns"])
        for row in rows:
            self.assertEqual(set(table["columns"]) | {"id", "provenance"}, set(row), row["id"])
            if row["status"] in ("enumerated", "allocated"):
                self.assertIn(row["harness"], ("harness", "no harness"), row["id"])
                self.assertNotEqual("none", row["harness reason"], row["id"])
                self.assertIsInstance(row["count"], int, row["id"])
            if row["status"] != "allocated":
                for extra in ("signal kind", "header and controller pins", "controller hardware", "origin"):
                    self.assertEqual("none", row[extra], (row["id"], extra))
            else:
                self.assertEqual("none", row["signal"])
            if row["status"] in ("anticipated", "not fitted"):
                self.assertEqual("none", row["count"] if not isinstance(row["count"], int) else "none")

    def test_the_four_channel_tables_of_the_enumeration_render_from_the_table_by_status(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        template_text = real_text(f"{MACHINE}/templates/controller-io.md.tmpl")
        markers = [m.group(1) for m in generator.MARKER.finditer(template_text) if m.group(1).startswith("rows|")]
        self.assertEqual(
            ["rows|channels|status=enumerated;direction=Input|channel;signal;peripheral class;count+count note;"
             "retention;safety-relevant;accuracy;resolution;update rate;source",
             "rows|channels|status=enumerated;direction=Output|channel;signal;peripheral class;count+count note;"
             "retention;safety-relevant;accuracy;resolution;update rate;source",
             "rows|channels|status=allocated|channel;direction;signal kind;count;header and controller pins;"
             "controller hardware;origin",
             "rows|channels|status=anticipated,not fitted|channel;standing;source"], markers)
        # No channel row is typed in the template any more.
        for line in template_text.split("\n"):
            self.assertFalse(line.startswith("| ") and line.count("|") > 6 and "{{device|" in line, line[:80])
        rendered = generator.table_rows(real_text(f"{MACHINE}/controller-io.md"))
        channels = real_table("channels")["rows"]
        self.assertEqual(32, len(rendered))
        shown = [generator.MARKER.sub(lambda m: m.group(1).split("|")[1] if m.group(1).startswith("device|") else "",
                                      row["channel"]).strip()[:24] for row in channels]
        self.assertEqual(shown, [row["Channel"].strip()[:24] for row in rendered])

    def test_the_two_sheets_state_their_channel_figures_and_counts_through_the_tables(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        figures = {row["id"] for row in real_table("channel-figures")["rows"]}
        for name in ("controller-io-bom.csv", "control-board-electrical-requirements.csv"):
            text = real_text(f"{MACHINE}/templates/{name}.tmpl")
            used = {m.group(1).split("|")[2] for m in generator.MARKER.finditer(text) if m.group(1).startswith("row|channel-figures|")}
            self.assertTrue(used, name)
            self.assertLessEqual(used, figures)
            self.assertNotIn("{{quote|row|", text)
            self.assertIn("{{count|", text)

    def test_no_template_anchors_a_channel_figure_or_reads_a_count_from_a_prose_cell(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C4: No template anchors a channel figure or reads a count from a prose cell
        ids = {row["id"] for row in real_table("channels")["rows"]}
        for name in ("controller-io.md", "component-specification.md", "controller-io-bom.csv",
                     "control-board-electrical-requirements.csv"):
            text = real_text(f"{MACHINE}/templates/{name}.tmpl")
            self.assertNotIn("{{quote|row|", text, name)
            for match in generator.MARKER.finditer(text):
                fields = match.group(1).split("|")
                terms = fields[1] if fields[0] == "count" else fields[3] if fields[:1] == ["pin"] and fields[2:3] == ["count"] else None
                if terms is not None:
                    for term in terms.split("+"):
                        self.assertTrue(term.isdigit() or term in ids, (name, term))

    def test_the_anchors_into_the_earlier_design_folder_that_stand_hold_no_channel_figure(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C4: No template anchors a channel figure or reads a count from a prose cell
        channel_figures = set()
        for table in ("channels", "channel-figures"):
            for row in real_table(table)["rows"]:
                for value in row.values():
                    if isinstance(value, str):
                        channel_figures |= {f.key for f in generator.figures(generator.MARKER.sub("", value))}
                    elif isinstance(value, dict) and isinstance(value.get("value"), str):
                        channel_figures |= {f.key for f in generator.figures(value["value"])}
        rendered_enumeration = real_text(f"{MACHINE}/controller-io.md")
        row_figures = set()
        for row in generator.table_rows(rendered_enumeration):
            for cell in row.values():
                row_figures |= {f.key for f in generator.figures(cell)}
        kept = 0
        for name in ("controller-io.md", "component-specification.md"):
            text = real_text(f"{MACHINE}/templates/{name}.tmpl")
            for match in generator.MARKER.finditer(text):
                fields = generator._fields(match.group(1))
                if fields[:2] == ["quote", "coincidence"]:
                    fields = ["quote", *fields[3:]]
                if fields[:2] == ["quote", "file"] and fields[2].startswith("controller-design/"):
                    kept += 1
                    for found in generator.figures(fields[4]):
                        self.assertNotIn(found.key, row_figures - {("10", "A")}, fields[4:5])
        self.assertEqual(9, kept)

    def test_a_count_of_channel_rows_stated_in_prose_is_read_and_stays_prose(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C6: Each channel row's provenance and each channel count in the documents this increment changes is read against its source
        words = "|".join(generator.NUMBER_WORDS)
        pattern = re.compile(rf"(?<![\w.\-])(?:{words}|\d{{1,2}})(?![\w.%\-])(?:\s+[\w\-]+){{0,2}}?\s+(?:channels?|rows?)\b",
                             re.IGNORECASE)
        found = []
        for name in ("controller-io.md", "component-specification.md", "controller-io-bom.csv",
                     "control-board-electrical-requirements.csv"):
            text = generator.MARKER.sub("\0", real_text(f"{MACHINE}/templates/{name}.tmpl"))
            found += [(name, " ".join(m.group(0).split())) for m in pattern.finditer(text)]
        self.assertEqual(sorted(READ_COUNTS_OF_ROWS), sorted(found))

    def test_each_rows_provenance_is_one_the_row_names_and_a_decision_is_the_rows_own(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C6: Each channel row's provenance and each channel count in the documents this increment changes is read against its source
        by_id = {row["id"]: row for row in real_table("channels")["rows"]}
        rows = {table: real_table(table)["rows"] for table in ("channels", "channel-figures")}
        row_ids = {f"{table}:{row['id']}" for table, listed in rows.items() for row in listed}
        for table, listed in rows.items():
            for row in listed:
                given = row["provenance"]
                self.assertEqual(1, len({"grade", "decision"} & set(given)), row["id"])
                if "decision" in given:
                    self.assertEqual({"decision"}, set(given), row["id"])
                    self.assertRegex(given["decision"], r"^DEC-[A-Z0-9-]+$", row["id"])
                    if table == "channels":
                        self.assertTrue(given["decision"] in " ".join(str(v) for v in row.values()), row["id"])
                    continue
                self.assertTrue(given["basis"].strip(), row["id"])
                if given["grade"] == "inferred":
                    self.assertTrue(given.get("inputs"), row["id"])
                    for item in given["inputs"]:
                        self.assertIn(item, row_ids, row["id"])
                        self.assertNotEqual(f"{table}:{row['id']}", item, row["id"])
                else:
                    self.assertNotIn("inputs", given, row["id"])
        # A figure row is read against its own source, so the channel row that states it may be graded otherwise.
        for row in rows["channel-figures"]:
            self.assertIn(row["channel"].split(":")[1], by_id, row["id"])
        graded = {row["id"]: row["provenance"].get("grade") for row in rows["channel-figures"]}
        self.assertEqual("measured", graded["coffee-thermoblock-element-switching-signal-52-7-ohm"])
        self.assertEqual("inferred", graded["coffee-thermoblock-element-switching-signal-4-80-a"])
        self.assertEqual("schematic", graded["panel-buzzer-signal-1-kohm"])
        self.assertEqual("parts list", graded["steam-wand-temperature-sensor-signal-em70024"])
        self.assertNotEqual(by_id["coffee-thermoblock-element-switching"]["provenance"],
                            [r for r in rows["channel-figures"]
                             if r["id"] == "coffee-thermoblock-element-switching-signal-52-7-ohm"][0]["provenance"])
        # Where the source says only that the owner remembers, or reads a thing off a drawing, the grade says that.
        self.assertEqual("owner statement", by_id["panel-buzzer"]["provenance"]["grade"])
        self.assertEqual("owner statement", by_id["steam-wand-temperature-sensor"]["provenance"]["grade"])
        self.assertEqual("schematic", by_id["mains-zero-cross-detection"]["provenance"]["grade"])
        self.assertEqual("DEC-IN-STREAM-PROBES-ANTICIPATED",
                         by_id["brew-outlet-and-steam-outlet-temperature-probes"]["provenance"]["decision"])

    def test_a_pending_cell_of_the_real_table_names_active_work_and_renders_the_mark(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        pending = [row for row in real_table("channel-figures")["rows"] if isinstance(row["token"], dict)]
        self.assertEqual(["operator-panel-led-indicators-update-rate-pending"], [row["id"] for row in pending])
        mark = ("pending (not yet read; it is read when the board carrying the device is designed, and does not "
                "block the division of the circuitry into boards; `SOL-HW-MACHINE-AS-FOUND-FIT-RECORD.C4`)")
        for document in (f"{MACHINE}/controller-io.md", f"{MACHINE}/control-board-electrical-requirements.csv"):
            self.assertIn(mark, real_text(document), document)

    def test_a_changed_channel_fact_regenerates_into_the_enumeration_and_each_of_the_two_sheets(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        listed, _ = generator.reads(REPOSITORY)
        with tempfile.TemporaryDirectory() as root:
            for path in listed:
                source = os.path.join(REPOSITORY, path)
                if os.path.isdir(source):
                    shutil.copytree(source, os.path.join(root, path), ignore=shutil.ignore_patterns("photos"),
                                    dirs_exist_ok=True)
                elif os.path.exists(source):
                    os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
                    shutil.copy(source, os.path.join(root, path))
            self.assertEqual("pass", generator.run(root, write=False)["verdict"])
            figures = f"{REAL_TABLES}/channel-figures.yaml"
            # A row no anchor quotes and no coincidence names: a change to one that is would
            # be refused until those are read again.
            row = "operator-panel-keys-signal-47-ohm"
            before = {d: real_text(d) for d in REAL_DOCUMENTS}
            with open(os.path.join(root, figures), encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            (changed,) = [r for r in data["rows"] if r["id"] == row]
            self.assertEqual("47 Ω", changed["figure"])
            changed["figure"] = "68 Ω"
            with open(os.path.join(root, figures), "w", encoding="utf-8") as handle:
                yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True, width=10**9)
            report = generator.run(root, write=False)
            self.assertEqual("fail", report["verdict"])
            reached = {e["document"] for e in report["documents"] if e["status"] == "differs"}
            self.assertLessEqual({REAL_DOCUMENTS[0], REAL_DOCUMENTS[2], REAL_DOCUMENTS[3]}, reached)
            for entry in report["documents"]:
                if entry["document"] in (REAL_DOCUMENTS[2], REAL_DOCUMENTS[3]):
                    self.assertIn((figures, f'row "{row}", column figure'),
                                  [(d["source"], d["locator"]) for d in entry["differences"]], entry["document"])
                for difference in entry["differences"]:
                    self.assertIn(difference["source"], (figures, f"{REAL_TABLES}/channels.yaml"))
            generator.run(root, write=True)
            for document in (REAL_DOCUMENTS[0], REAL_DOCUMENTS[2], REAL_DOCUMENTS[3]):
                with open(os.path.join(root, document), encoding="utf-8") as handle:
                    regenerated = handle.read()
                self.assertIn("68 Ω", regenerated, document)
                self.assertLess(regenerated.count("47 Ω"), before[document].count("47 Ω"), document)
            self.assertEqual("pass", generator.run(root, write=False)["verdict"])


class TheTablesAreDescribedWhereTheCheckIsDescribed(unittest.TestCase):
    def text(self, path: str) -> str:
        with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_instructions_and_the_readme_name_the_tables_the_reads_listing_holds(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C7: The machine record regenerates in agreement with the channel table
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        folders = [path for path in listed if path.startswith(generator.DEFAULT_MACHINE) and path.endswith("/tables/")]
        self.assertEqual([f"{generator.DEFAULT_MACHINE}/tables/"], folders)
        instructions = " ".join(self.text("CLAUDE.md").split())
        gates = instructions[instructions.index("**Component documents**"):instructions.index("**Nightly.**")]
        notes = " ".join(self.text("firmware/README.md").split())
        readme = notes[notes.index("The round also runs the component document check"):]
        for words in (gates, readme[:readme.index("The complete verification")]):
            self.assertIn("`tables/`", words)
        self.assertIn("tables", gates.split("(`task docs:reads`:")[1].split(")")[0])
        # What each says the listing holds is in the listing the real machine gives.
        self.assertIn(f"{generator.DEFAULT_MACHINE}/tables/channels.yaml", listed)

    def test_the_task_runner_describes_the_regeneration_as_reading_the_tables(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C11: The machine folder states the procedure for adding a figure
        taskfile = self.text("Taskfile.yml")
        (block,) = [part for part in taskfile.split("\n\n") if part.lstrip().startswith("docs:regenerate:")]
        description = [line for line in block.split("\n") if line.strip().startswith("desc:")][0]
        self.assertIn("tables of figures under docs/sunbeam-em7000/tables", description)

    def test_the_markers_reference_documents_the_markers_this_increment_adds_and_changes(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C11: The machine folder states the procedure for adding a figure
        reference = generator.__doc__
        for words in ("{{count|ROW+ROW}}", "{{row|TABLE|ROW|COLUMN}}", "{{rows|TABLE|SELECT|COLUMNS}}",
                      "{{row|TABLE|ROW|COLUMN|words}}", "{{count|ROW+ROW|words}}", "figure-orphan",
                      "{{quote|row|CHANNEL|COLUMN|FIGURE|SENTENCE}}", "pending (WORDS; `NODE-ID`)",
                      "any marker of\nthis language but a quote of a row", "never a text cell of a\n"):
            self.assertIn(words, reference)
        self.assertNotIn("records held as tables rather than prose are not read", " ".join(reference.split()))
        self.assertIn("tables of the machine's folder are read through the table\nform", reference)
        self.assertNotIn("leading figures of the Count cells", reference)

    def test_the_tables_readme_states_the_procedure_the_kinds_the_provenances_the_mark_and_every_refusal(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C11: The machine folder states the procedure for adding a figure
        readme = self.text(f"{generator.DEFAULT_MACHINE}/tables/README.md")
        steps = ("choose the table of its kind", "add the row", "substitute it", "task docs:regenerate", "task docs:check")
        positions = [readme.lower().index(step.lower()) for step in steps]
        self.assertEqual(sorted(positions), positions)
        for words in ("`text`", "`count`", "`figure`", "`reference`", "A shared evidence grade", "A decision", "Pending",
                      "controller-board-design-constraints.md", "owned by the shared evidence grades section",
                      "pending (WORDS; `NODE-ID`)", "**pending** (WORDS; `NODE-ID`)", "`{{quote|row|...}}`",
                      "{{row|TABLE|ROW|COLUMN}}", "{{rows|TABLE|SELECT|COLUMNS}}", "{{count|ROW+ROW}}",
                      "{{row|TABLE|ROW|COLUMN|words}}", "{{count|ROW+ROW|words}}", "figure-orphan",
                      "task docs:check -- --format json", "task docs:reads"):
            self.assertIn(words, readme)
        with open(generator.__file__, encoding="utf-8") as handle:
            source = handle.read()
        kinds = set(re.findall(r'"(table-[a-z\-]+)"', source)) | {
            "row-missing", "column-missing", "count-from-prose", "value-absent", "source-malformed",
            "figure-orphan", "words-column", "words-range"}
        # Every kind the generator emits, from each place it constructs one.
        kinds |= set(re.findall(r'Problem\(\s*"([a-z]+(?:-[a-z]+)+)"', source))
        kinds |= set(re.findall(r'kind, said = "([a-z]+(?:-[a-z]+)+)"', source))
        kinds |= set(re.findall(r'"kind": "([a-z]+(?:-[a-z]+)+)"', source))
        # And from every call that passes a kind literal: a refusal built by Problem(kind, ...), by malformed(said, kind)
        # on any line it spans, or by any call's kind= keyword.
        # And from the second positional argument of every fail(table, kind, ...) call, as Tables.fail takes it.
        shaped = re.compile(r"[a-z]+(?:-[a-z]+)+")
        walked = set()
        for call in (node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)):
            name = getattr(call.func, "attr", None) or getattr(call.func, "id", "")
            passed = [keyword.value for keyword in call.keywords if keyword.arg == "kind"]
            if name == "malformed" and len(call.args) > 1:
                passed.append(call.args[1])
            if name == "Problem" and call.args:
                passed.append(call.args[0])
            if name == "fail" and len(call.args) > 1:
                passed.append(call.args[1])
            walked |= {value.value for value in passed
                       if isinstance(value, ast.Constant) and isinstance(value.value, str) and shaped.fullmatch(value.value)}
        self.assertIn("figure-orphan", walked)
        self.assertIn("name-unresolved", walked)
        kinds |= walked
        self.assertIn("name-unresolved", kinds)
        self.assertGreater(len(kinds), 45)
        for kind in sorted(kinds):
            self.assertIn(f"| `{kind}` |", readme, kind)
            (fix,) = re.findall(rf"(?m)^\| `{kind}` \| (.+) \|$", readme)
            self.assertGreater(len(fix.strip()), 10, kind)
        # The grade vocabulary is read from the shared section: a grade it holds is not copied into the readme's rule.
        self.assertNotIn("published unverified", readme)


REGISTER = f"{FOLDER}/tables/dated-records.yaml"
NOTES = f"{FOLDER}/notes-of-it.md"
NOTE_TEMPLATE = f"{FOLDER}/templates/notes-of-it.md.tmpl"
OTHER = f"{FOLDER}/other.md"
OTHER_TEMPLATE = f"{FOLDER}/templates/other.md.tmpl"
GRADES_TEMPLATE = f"{FOLDER}/templates/{os.path.basename(GRADES)}.tmpl"
NET_COLUMNS = {"note": "text", "rating": "figure", "qty": "count"}


def net_row(identifier: str, rating: str, qty="none", provenance=None) -> dict:
    return {"id": identifier, "note": "a note", "rating": rating, "qty": qty,
            "provenance": provenance or dict(READING)}


NET_ROWS = (net_row("amps", "4.80 A", 123), net_row("span", "0.4–2.5 V"), net_row("rail", "3.3 V"))


def registered(identifier: str, file: str, kind: str, date="none", trail="none", tool="none") -> dict:
    return {"id": identifier, "file": file, "kind": kind, "date": date, "trail": trail, "tool": tool,
            "provenance": {"decision": "DEC-TEST-001"}}


def register_text(*rows: dict) -> str:
    return yaml.safe_dump({"columns": dict.fromkeys(("file", "kind", "date", "trail", "tool"), "text"),
                           "rows": list(rows)}, sort_keys=False, allow_unicode=True)


def facts_text(*rows: dict) -> str:
    return yaml.safe_dump({"columns": NET_COLUMNS, "rows": list(rows)}, sort_keys=False, allow_unicode=True)


class Net(Project):
    """A synthetic project whose facts table holds figures the net must keep to one owner."""

    def setUp(self):
        super().setUp()
        write(self.root, FACTS, facts_text(*NET_ROWS))

    def sheet(self, text: str) -> None:
        write(self.root, template(SHEET), f"Ref,Serves\nE1,{text}\n")

    def net(self, kind: str, document: str, line: int, row: str) -> dict:
        """The one failure of a kind in a file, in the report, naming its line and row, and in text."""
        report = self.check()
        self.assertEqual("fail", report["verdict"], report)
        found = [e for e in report["errors"] if e["kind"] == kind and e["document"] == document]
        self.assertEqual(1, len([e for e in found if e["lines"] == [line] and e["row"] == row]), report["errors"])
        error = next(e for e in found if e["lines"] == [line] and e["row"] == row)
        self.assertIn(f"{document} line {line}:", error["message"])
        self.assertIn(row, error["message"])
        self.assertEqual("facts", error["table"])
        result = run(self.root, "check")
        self.assertEqual(1, result.returncode)
        self.assertIn(f"ERROR [{kind}] {document}", result.stdout)
        self.assertIn(error["message"], result.stdout)
        machine = run(self.root, "check", "--format", "json")
        self.assertEqual(1, machine.returncode)
        self.assertIn(error, json.loads(machine.stdout)["errors"])
        return error

    def passing(self) -> None:
        self.assert_passes_once_regenerated()


class ARowFigureHasOneOwner(Net):
    def test_a_note_stating_a_row_figure_or_a_three_digit_count_fails_naming_file_line_and_row(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, NOTES, "# N\n\nIt draws 4,80 amps.\nThere are 123 of them.\nOutput 2.5 V.\n")
        error = self.net("restated-figure", NOTES, 3, "amps")
        self.assertIn("{{row|facts|amps|rating}}", error["message"])
        self.assertIn(NOTE_TEMPLATE, error["message"])
        self.assertEqual("qty", self.net("restated-figure", NOTES, 4, "amps")["column"])
        self.net("restated-figure", NOTES, 5, "span")

    def test_a_grouped_whole_number_is_the_count_a_row_holds(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, FACTS, facts_text(*NET_ROWS, net_row("many", "9 mm", 1200)))
        for written in ("1200", "1,200", "1 200", "1\u2009200"):
            for document, said in ((NOTES, written), (NOTE_TEMPLATE, written)):
                with self.subTest(written=written, document=document):
                    write(self.root, document, f"# N\n\nThere are {said} of them.\n")
                    self.assertEqual("qty", self.net("restated-figure", document, 3, "many")["column"])
                    os.remove(os.path.join(self.root, document))
        write(self.root, NOTES, "# N\n\nThere are 1,201 of them, 1,2 of those and 0,120 more.\n")
        self.passing()

    def test_what_is_not_the_figure_a_row_holds_passes(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, NOTES, "# N\n\nIt is 4.8 A, 4.80 V, 12 pins, 123 W, 1234 turns, 123.0 mm,\n"
                                "dated 2026-01-23, part AB123.\n")
        write(self.root, f"{FOLDER}/controller-design/history.md", "# H\n\nIt drew 4.80 A, 123 of them.\n")
        self.passing()

    def test_a_figure_in_fenced_code_a_comment_or_struck_text_fails_and_is_reported(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, REGISTER, register_text(registered("trail", "trail.md", "dated record", date="2026-01-31")))
        for name, body, line in (
            ("fence", "```\nI = 4.80 A\n```\n", 4),
            ("tilde fence", "~~~text\n4.80A\n~~~\n", 4),
            ("comment", "<!-- was 4.80 A -->\n", 3),
            ("long comment", "<!--\n4.80 A\n-->\n", 4),
            ("struck", "~~It drew 4.80 A.~~\n", 3),
            ("opener in code", "Write `<!--` to open one.\nIt draws 4.80 A.\n", 4),
        ):
            with self.subTest(name):
                write(self.root, NOTES, "# N\n\n" + body)
                self.net("restated-figure", NOTES, line, "amps")
                os.remove(os.path.join(self.root, NOTES))
                write(self.root, NOTE_TEMPLATE, "# N\n\n" + body)
                self.net("restated-figure", NOTE_TEMPLATE, line, "amps")
                write(self.root, f"{FOLDER}/trail.md", "# T\n\n" + body)
                report = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)
                listed = [{"line": line, "figure": "4.80A" if name == "tilde fence" else "4.80 A",
                           "rows": ["facts:amps"]}]
                self.assertEqual({NOTE_TEMPLATE: listed, f"{FOLDER}/trail.md": listed},
                                 {entry["file"]: entry["figures"] for entry in report["files"]})
                text = run(self.root, "check", "--report").stdout
                self.assertEqual(2, text.count(f"line {line}: {listed[0]['figure']}  held by facts:amps"), text)
                os.remove(os.path.join(self.root, NOTE_TEMPLATE))

    def test_a_figure_typed_in_a_table_cell_is_refused_and_listed_naming_the_cell(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        facts = lambda note: facts_text(*NET_ROWS, net_row("wire", "7 mm") | {"note": note})
        cell_of = {"file": FACTS, "row": "wire", "column": "note"}
        where = f"the cell of {FACTS}, row 'wire', column 'note'"
        pulled = marker("row", "facts", "wire", "note")
        selected = marker("rows", "facts", "rating=7 mm", "note")
        for written, kind, row in (
            ("draws 4.80 A here", "restated-figure", "amps"),
            ("draws " + marker("coincidence", "4.80 A", "facts:span"), "coincidence-row", "span"),
        ):
            write(self.root, FACTS, facts(written))
            for body in (pulled, "| H |\n|---|\n" + selected):
                with self.subTest(written=written, body=body):
                    write(self.root, NOTE_TEMPLATE, f"# N\n\n{body}\n")
                    report = self.check()
                    found = [e for e in report["errors"] if e["kind"] == kind and e["row"] == row]
                    self.assertEqual([(FACTS, [], cell_of)],
                                     [(e["document"], e["lines"], e["cell"]) for e in found], report["errors"])
                    self.assertTrue(found[0]["message"].startswith(where + ": "), found[0]["message"])
                    text = run(self.root, "check").stdout
                    self.assertIn(f"ERROR [{kind}] {FACTS}", text)
                    self.assertIn(found[0]["message"], text)
                    machine = json.loads(run(self.root, "check", "--format", "json").stdout)
                    self.assertIn(found[0], machine["errors"])
        # One cell two files substitute is one failure.
        write(self.root, FACTS, facts("draws 4.80 A here"))
        write(self.root, NOTE_TEMPLATE, f"# N\n\n{pulled}\n\n{pulled}\n")
        write(self.root, OTHER_TEMPLATE, f"# O\n\n{pulled}\n")
        self.assertEqual(1, len([e for e in self.check()["errors"] if e["kind"] == "restated-figure"]))
        # The report places a figure and a dated reading of a cell in the cell.
        write(self.root, FACTS, facts("gap 8 g. {{dated|2026-01-31|facts:amps|Then 4.80 A.}}"))
        os.remove(os.path.join(self.root, OTHER_TEMPLATE))
        write(self.root, NOTE_TEMPLATE, f"# N\n\n{pulled}\n")
        report = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)
        (entry,) = report["files"]
        self.assertEqual([cell_of], [item["cell"] for item in entry["figures"] if item["figure"] == "8 g"])
        self.assertEqual([cell_of], [reading["cell"] for reading in report["dated_readings"]])
        text = run(self.root, "check", "--report").stdout
        self.assertEqual(2, text.count(f"in the cell of {FACTS}, row 'wire', column 'note'"), text)

    def test_a_note_of_a_record_documents_name_in_a_subfolder_is_under_the_rule(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        for folder in ("old", "old/older"):
            with self.subTest(folder=folder):
                path = f"{FOLDER}/{folder}/{os.path.basename(SPECIFICATION)}"
                write(self.root, path, "It draws 4.80 A.\n")
                self.net("restated-figure", path, 1, "amps")
                os.remove(os.path.join(self.root, path))
        write(self.root, f"{FOLDER}/controller-design/{os.path.basename(SPECIFICATION)}", "It draws 4.80 A.\n")
        self.passing()

    def test_a_markdown_file_beside_the_templates_is_a_note_under_the_rule(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        for name in ("README.md", "old/notes.md", os.path.basename(SPECIFICATION)):
            with self.subTest(name):
                path = f"{FOLDER}/templates/{name}"
                write(self.root, path, "It draws 4.80 A.\n")
                self.assertIn("has no template", self.net("restated-figure", path, 1, "amps")["message"])
                os.remove(os.path.join(self.root, path))
        self.passing()

    def test_a_note_below_a_subfolder_is_told_it_has_no_template(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, f"{FOLDER}/photos/README.md", "Shows 4.80 A.\n")
        self.assertIn("has no template", self.net("restated-figure", f"{FOLDER}/photos/README.md", 1, "amps")["message"])

    def test_a_record_template_that_types_the_figure_fails_and_substituting_it_passes(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        self.sheet("4.80 A")
        self.net("restated-figure", template(SHEET), 2, "amps")
        self.sheet(marker("row", "facts", "amps", "rating"))
        self.passing()

    def test_a_declared_authored_row_figure_fails_unless_it_names_a_row_that_holds_it(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it, and record documents stay closed-world
        self.sheet(marker("authored", "4.80 A", "derived"))
        error = self.net("restated-figure", template(SHEET), 2, "amps")
        self.assertIn("{{authored|4.80 A|REASON|row|facts:amps}}", error["message"])
        self.sheet(marker("authored", "4.80 A", "derived", "row", "facts:amps"))
        self.passing()
        self.sheet(marker("authored", "4.80 A", "derived", "row", "facts:span"))
        self.net("coincidence-row", template(SHEET), 2, "span")
        self.net("restated-figure", template(SHEET), 2, "amps")

    def test_a_record_documents_figure_still_needs_its_authored_reason_beside_a_coincidence(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: record documents stay closed-world
        self.sheet(marker("coincidence", "4.80 A", "facts:amps"))
        self.assert_error("figure-undeclared", template(SHEET), "4.80 A")
        self.sheet(marker("coincidence", "7 mm", "facts:amps"))
        self.assert_error("figure-undeclared", template(SHEET), "7 mm")

    def test_an_anchor_on_a_row_figure_fails_wherever_it_points_unless_declared(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        write(self.root, FACTS, facts_text(*NET_ROWS, net_row("coil", "6.6 W")))
        held = marker("row", "facts", "amps", "rating")
        write(self.root, f"{FOLDER}/templates/reference-machine.md.tmpl",
              PROJECT[REFERENCE] + f"\n## Draw\n\nThe pump draws {held}.\n")
        write(self.root, f"{FOLDER}/templates/evidence.md.tmpl", f"# Seen\n\nThe coil drew {held}.\n")
        write(self.root, template(ENUMERATION), ENUMERATION_TEMPLATE
              + "| Tst coil | " + marker("row", "facts", "coil", "rating") + " coil. | 1 |\n")
        anchors = (
            # Into the declared configuration, with its unit written after the marker.
            ("amps", marker("quote", "machine", "Draw", "4.80", "The pump draws 4.80 A.") + " A"),
            # Into another file of the folder.
            ("amps", marker("quote", "file", "evidence.md", "Seen", "4.80 A", "The coil drew 4.80 A.")),
            # Into a cell of the enumeration.
            ("coil", cell("Tst coil", "6.6", "6.6 W coil.") + " W"),
        )
        for row, quote in anchors:
            with self.subTest(quote=quote):
                self.sheet(quote)
                error = self.net("anchored-figure", template(SHEET), 2, row)
                self.assertIn("{{quote|coincidence|facts:" + row + "|", error["message"])
                fields = quote[len("{{quote|"):]
                self.sheet("{{quote|coincidence|facts:" + row + "|" + fields)
                self.passing()
                self.sheet("{{quote|dated|2026-01-31|facts:" + row + "|" + fields)
                self.passing()
                self.sheet("{{quote|coincidence|facts:span|" + fields)
                self.net("coincidence-row", template(SHEET), 2, "span")

    def test_an_anchor_on_a_figure_no_row_holds_stands_an_enumeration_cell_among_them(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it
        self.sheet(rated() + " W and " + cell("Tst heater", "470", "470 W element.") + " W")
        self.passing()

    def test_a_pinned_row_figure_is_refused_in_a_note_template_and_a_record_template(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: A figure a row holds is refused when a template or note restates or anchors it, and record documents stay closed-world
        write(self.root, PARAMETERS, PROJECT[PARAMETERS] + "tst.draw_a = 4.80 ~ 0.2 @measured Made up.\n"
                                                           "tst.turns = 123 ~ 1 @measured Made up.\n")
        for name, figure in (("tst.draw_a", "4.80"), ("tst.turns", "123")):
            pinned = pin(figure, "param", PARAMETERS, name, "number") + (" A" if figure == "4.80" else " turns")
            with self.subTest(name):
                write(self.root, NOTE_TEMPLATE, f"# N\n\nIt has {pinned}.\n")
                self.net("restated-figure", NOTE_TEMPLATE, 3, "amps")
                os.remove(os.path.join(self.root, NOTE_TEMPLATE))
                self.sheet(pinned)
                self.net("restated-figure", template(SHEET), 2, "amps")
                self.sheet(marker("row", "facts", "amps", "rating" if figure == "4.80" else "qty"))
                self.passing()
        write(self.root, NOTE_TEMPLATE, "# N\n\nAt " + POWER + " W.\n")
        self.passing()

    def test_a_note_template_that_declares_a_row_figure_authored_still_fails(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: the authored marker does not pass a restatement in a note template
        write(self.root, NOTE_TEMPLATE, "# N\n\nIt draws " + marker("authored", "4.80 A", "datasheet") + ".\n")
        error = self.net("restated-figure", NOTE_TEMPLATE, 3, "amps")
        self.assertIn("{{coincidence|4.80 A|facts:amps}}", error["message"])
        for fixed in (marker("row", "facts", "amps", "rating"), marker("coincidence", "4.80 A", "facts:amps"),
                      marker("authored", "4.80 A", "datasheet", "row", "facts:amps")):
            write(self.root, NOTE_TEMPLATE, f"# N\n\nIt draws {fixed}, over 7 mm at 8 V.\n")
            self.passing()
        write(self.root, NOTE_TEMPLATE, "# N\n\n" + marker("coincidence", "4.80 A", "facts:rail") + "\n")
        self.net("coincidence-row", NOTE_TEMPLATE, 3, "rail")

    def test_a_rail_passes_in_a_record_document_and_fails_in_a_note_and_a_note_template(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: the supply-rail reason passes in a record document and a rail a row holds fails in a note
        self.sheet(marker("authored", "3.3 V", "rail"))
        self.passing()
        write(self.root, NOTES, "# N\n\nOn the 3.3 V rail.\n")
        self.net("restated-figure", NOTES, 3, "rail")
        write(self.root, NOTE_TEMPLATE, "# N\n\nOn the " + marker("authored", "3.3 V", "rail") + " rail.\n")
        self.net("restated-figure", NOTE_TEMPLATE, 3, "rail")
        write(self.root, NOTE_TEMPLATE, "# N\n\nOn the " + marker("coincidence", "3.3 V", "facts:rail") + " rail.\n")
        self.passing()

    def test_a_note_with_a_template_is_read_through_it_and_still_a_source_for_the_authored_guard(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C1: a note with a template is read through its template, and a rendered note stays a source
        write(self.root, NOTE_TEMPLATE, "# N\n\nIt weighs 8.5 g.\n")
        self.passing()
        write(self.root, NOTES, "# N\n\nTyped by hand: 4.80 A, 8.5 g.\n")
        report = self.check()
        self.assertEqual([], report["errors"])
        self.assertIn("differs", [e["status"] for e in report["documents"] if e["document"] == NOTES])
        self.sheet(marker("authored", "8.5 g", "derived"))
        self.assert_error("figure-stated-by-source", NOTES, "8.5 g")


class ANoteTemplateRendersFirst(Net):
    SENTENCE = "The coil drew 4.80 A."

    def setUp(self):
        super().setUp()
        write(self.root, NOTE_TEMPLATE, "# Seen\n\nThe coil drew " + marker("row", "facts", "amps", "rating")
              + ". It weighs 8.5 g.\n")
        self.sheet(marker("quote", "file", "notes-of-it.md", "Seen", "8.5 g", "It weighs 8.5 g."))

    def test_it_renders_to_the_notes_name_before_the_record_documents_which_anchor_into_it(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: A note template renders before the record documents, and an anchor may read a rendered note template
        # No rendered note yet: the anchor resolves against what the template renders.
        self.sheet(marker("quote", "dated", "2026-01-31", "facts:amps", "file", "notes-of-it.md", "Seen", "4.80 A",
                          self.SENTENCE))
        report = generate(self.root, True)
        self.assertEqual("pass", report["verdict"], report["errors"])
        self.assertEqual(NOTES, report["documents"][0]["document"])
        self.assertEqual(f"# Seen\n\n{self.SENTENCE} It weighs 8.5 g.\n", read(self.root, NOTES))
        self.assertEqual("Ref,Serves\nE1,4.80 A\n", read(self.root, SHEET))

    def test_an_anchor_into_it_fails_when_the_sentence_is_absent_or_stands_twice(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: an anchor naming a rendered note template fails when the anchored sentence is absent or occurs more than once
        self.passing()
        write(self.root, NOTE_TEMPLATE, "# Seen\n\nNothing here.\n")
        self.assert_error("anchor-absent", NOTES, "It weighs 8.5 g.")
        write(self.root, NOTE_TEMPLATE, "# Seen\n\nIt weighs 8.5 g. It weighs 8.5 g.\n")
        self.assert_error("anchor-ambiguous", NOTES, "occurs 2 times")
        result = run(self.root, "check")
        self.assertIn("ERROR [anchor-ambiguous]", result.stdout)
        self.assertIn("anchor-ambiguous", [e["kind"] for e in
                                           json.loads(run(self.root, "check", "--format", "json").stdout)["errors"]])

    def test_an_anchor_into_a_record_document_is_refused_naming_the_template_line_and_the_file(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: an anchor naming a record document is refused with the refusal naming the template line and the file
        self.sheet(marker("quote", "file", "component-specification.md", "Specification", "470", "x 470."))
        error = self.assert_error("source-malformed", template(SHEET),
                                  "a quote at line 2 names component-specification.md")
        self.assertIn(template(SHEET), error["message"])
        self.assertIn(error["message"], run(self.root, "check").stdout)
        self.assertIn(error["message"], [e["message"] for e in
                                         json.loads(run(self.root, "check", "--format", "json").stdout)["errors"]])
        write(self.root, NOTE_TEMPLATE, "# Seen\n\n" + cell("Tst heater", "470", "470 W element.") + " W\n")
        self.assert_error("source-malformed", NOTE_TEMPLATE, "a record document")

    def refused_as_a_document(self, status: str, said: str) -> None:
        report = self.check()
        self.assertEqual("fail", report["verdict"], report)
        (entry,) = [e for e in report["documents"] if e["document"] == NOTES]
        self.assertEqual((status, NOTE_TEMPLATE, COMMAND), (entry["status"], entry["template"], entry["command"]))
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        self.assertIn(f"{NOTES} {said}", text.stdout)
        self.assertIn(f"template: {NOTE_TEMPLATE}", text.stdout)
        self.assertIn(f"regenerate with: {COMMAND}", text.stdout)
        machine = json.loads(run(self.root, "check", "--format", "json").stdout)
        self.assertIn(entry, machine["documents"])

    def test_a_note_with_a_template_and_no_rendered_file_is_refused_until_regenerated(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: a note with a template and no rendered file is refused
        self.passing()
        os.remove(os.path.join(self.root, NOTES))
        self.refused_as_a_document("missing", "is MISSING")
        self.passing()

    def test_a_rendered_note_that_differs_fails_naming_note_template_and_command_and_is_rewritten(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: a committed rendered note that differs from what its template renders fails the check, and regeneration rewrites it
        self.passing()
        rendered = read(self.root, NOTES)
        write(self.root, NOTES, rendered.replace("drew", "took"))
        self.refused_as_a_document("differs", "DIFFERS from regenerated output")
        self.passing()
        self.assertEqual(rendered, read(self.root, NOTES))

    def test_the_grades_are_read_from_the_templates_section_and_a_marker_there_is_refused(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C2: a marker inside the evidence grades section is refused naming the line, the grades read from the template
        fresh = GRADES_TEXT.replace("| **measured** |", "| **freshly graded** | New. |\n| **measured** |")
        write(self.root, GRADES_TEMPLATE, fresh)
        write(self.root, FACTS, facts_text(*NET_ROWS, net_row(
            "new", "9.9 A", provenance={"grade": "freshly graded", "basis": "the synthetic reading"})))
        report = self.check()
        # The rendered record still lacks the grade: only the template is read for it.
        self.assertEqual([], report["errors"])
        self.passing()
        marked = GRADES_TEXT.replace("Each value carries", marker("row", "facts", "amps", "rating") + " Each value carries")
        write(self.root, GRADES_TEMPLATE, marked)
        line = marked[:marked.index("{{")].count("\n") + 1
        error = self.assert_error("grades-marker", GRADES_TEMPLATE, f"at line {line}")
        self.assertIn(f"ERROR [grades-marker] {GRADES_TEMPLATE}", run(self.root, "check").stdout)
        self.assertIn(error, json.loads(run(self.root, "check", "--format", "json").stdout)["errors"])
        for opening, closing in (("<!-- ", " -->"), ("~~", "~~"), ("<!--\n", "\n-->")):
            with self.subTest(hidden=opening):
                hidden = GRADES_TEXT.replace("Each value carries", opening + marker("row", "facts", "amps", "rating")
                                             + closing + " Each value carries")
                write(self.root, GRADES_TEMPLATE, hidden)
                line = hidden[:hidden.index("{{")].count("\n") + 1
                error = self.assert_error("grades-marker", GRADES_TEMPLATE, f"at line {line}")
                self.assertIn(f"ERROR [grades-marker] {GRADES_TEMPLATE}", run(self.root, "check").stdout)
                self.assertIn(error, json.loads(run(self.root, "check", "--format", "json").stdout)["errors"])
        outside = fresh.replace("Nothing here.", "Draws " + marker("row", "facts", "amps", "rating") + ".")
        write(self.root, GRADES_TEMPLATE, outside)
        self.passing()


class ADatedReadingKeepsItsWords(Net):
    PASSAGE = "Read then: 4.80 A | 123 of them | 2.5 V."

    def setUp(self):
        super().setUp()
        write(self.root, NOTE_TEMPLATE, "# N\n\n{{dated|2026-01-31|facts:amps+facts:span|" + self.PASSAGE + "}}\n")

    def test_it_renders_as_written_passes_and_does_not_follow_the_row(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C3: A dated reading renders as written, is never a live substitution
        self.passing()
        rendered = read(self.root, NOTES)
        self.assertEqual(f"# N\n\n{self.PASSAGE}\n", rendered)
        write(self.root, FACTS, facts_text(net_row("amps", "7.70 A", 321), *NET_ROWS[1:]))
        self.passing()
        self.assertEqual(rendered, read(self.root, NOTES))

    def test_it_is_listed_against_its_rows_in_text_and_json(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C3: A dated reading is listed against its row
        self.passing()
        (listed,) = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)["dated_readings"]
        self.assertEqual((NOTE_TEMPLATE, 3, "2026-01-31", ["facts:amps", "facts:span"], self.PASSAGE),
                         (listed["file"], listed["line"], listed["date"], listed["rows"], listed["passage"]))
        text = run(self.root, "check", "--report").stdout
        self.assertIn(f"dated reading of 2026-01-31 at {NOTE_TEMPLATE} line 3, against facts:amps, facts:span", text)

    def test_one_with_no_date_or_an_absent_row_is_refused_in_text_and_json(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C3: a dated-reading marker with no date or naming an absent row is refused
        for written, kind in (("{{dated|facts:amps|Read.}}", "dated-date"),
                              ("{{dated||facts:amps|Read.}}", "dated-date"),
                              ("{{dated|2026-02-30|facts:amps|Read.}}", "dated-date"),
                              ("{{dated|2026-01-31|facts:gone|Read.}}", "dated-row"),
                              ("{{dated|2026-01-31|nowhere:amps|Read.}}", "dated-row"),
                              ("{{quote|dated|later|facts:amps|machine|Heating and load|470|Element rated 470 W.}}",
                               "dated-date")):
            with self.subTest(written=written):
                write(self.root, NOTE_TEMPLATE, f"# N\n\n{written}\n")
                error = self.assert_error(kind, NOTE_TEMPLATE, "line 3")
                self.assertIn(f"ERROR [{kind}]", run(self.root, "check").stdout)
                self.assertIn(kind, [e["kind"] for e in
                                     json.loads(run(self.root, "check", "--format", "json").stdout)["errors"]])

    def test_a_marker_inside_a_dated_passage_is_refused_wherever_it_stands(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C8: the generator's top-of-file marker reference documents the dated-reading marker (a passage holds no marker)
        inner = "{{row|facts|amps|rating}}"
        nested = "{{dated|2026-01-30|facts:amps|Older.}}"
        for passage, held in ((f"It is {inner}", inner), (f"It is {inner} still.", inner),
                              (f"It was {nested}", nested), (f"{nested} and since.", nested)):
            with self.subTest(passage=passage):
                write(self.root, NOTE_TEMPLATE, "# N\n\n{{dated|2026-01-31|facts:amps|" + passage + "}}\n")
                error = self.assert_error("dated-marker", NOTE_TEMPLATE, f"holds the marker {held}")
                self.assertIn(f"line 3 of {NOTE_TEMPLATE}", error["message"])
                self.assertEqual(["dated-marker"], [e["kind"] for e in self.errors()])
                text = run(self.root, "check")
                self.assertEqual(1, text.returncode)
                self.assertIn("ERROR [dated-marker]", text.stdout)
                self.assertIn(error["message"], text.stdout)
                machine = run(self.root, "check", "--format", "json")
                self.assertEqual(1, machine.returncode)
                self.assertIn(error, json.loads(machine.stdout)["errors"])
                self.assertEqual("fail", generate(self.root, True)["verdict"])
                self.assertFalse(os.path.exists(os.path.join(self.root, NOTES))
                                 and "{{" in read(self.root, NOTES))


class TheRegisterOfDatedRecords(Net):
    RECORD = f"{FOLDER}/trail.md"
    GENERATED = f"{FOLDER}/made.md"

    def setUp(self):
        super().setUp()
        write(self.root, self.RECORD, "# Trail\n\nThen it drew 4.80 A.\n")
        write(self.root, self.GENERATED, "# Made\n\nIt works at 3.3 V.\n")

    def register(self, *rows: dict) -> None:
        write(self.root, REGISTER, register_text(*rows))

    def rows(self) -> tuple[dict, dict]:
        return (registered("trail", "trail.md", "dated record", trail="its amendments"),
                registered("made", "made.md", "generated", tool="tools/make.py"))

    def test_registered_notes_are_exempt_and_listed_with_their_matches_and_tool(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C4: The register declares which notes are exempt from the restatement rule as files and how each is listed
        self.net("restated-figure", self.RECORD, 3, "amps")
        self.register(*self.rows())
        self.passing()
        report = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)
        found = {entry["file"]: entry for entry in report["files"]}
        self.assertEqual(("dated record", [{"line": 3, "figure": "4.80 A", "rows": ["facts:amps"]}]),
                         (found[self.RECORD]["kind"], found[self.RECORD]["figures"]))
        self.assertEqual(("generated note", "tools/make.py"),
                         (found[self.GENERATED]["kind"], found[self.GENERATED]["tool"]))
        text = run(self.root, "check", "--report").stdout
        self.assertIn(f"{self.GENERATED} (generated note, written by tools/make.py)", text)
        self.assertIn("line 3: 4.80 A  held by facts:amps", text)
        self.register(registered("trail", "trail.md", "dated record", date="2026-01-31"), self.rows()[1])
        self.passing()

    def refused(self, kind: str, row: str, column: str) -> None:
        report = self.check()
        found = [e for e in report["errors"] if e["kind"] == kind]
        self.assertEqual([("dated-records", row, column)], [(e["table"], e["row"], e["column"]) for e in found],
                         report["errors"])
        self.assertIn(f"row {row!r}", found[0]["message"])
        text = run(self.root, "check")
        self.assertEqual(1, text.returncode)
        self.assertIn(found[0]["message"], text.stdout)
        self.assertIn(found[0], json.loads(run(self.root, "check", "--format", "json").stdout)["errors"])

    def test_each_bad_row_is_refused_naming_the_register_row(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C4: an undated dated record, a toolless generated note, a missing file and a row of neither kind are refused
        trail, made = self.rows()
        for kind, column, row in (
            ("register-undated", "date", registered("trail", "trail.md", "dated record")),
            ("register-undated", "date", registered("trail", "trail.md", "dated record", date="last week")),
            ("register-tool", "tool", registered("trail", "trail.md", "generated")),
            ("register-file", "file", registered("trail", "gone.md", "dated record", date="2026-01-31")),
            ("register-file", "file", registered("trail", "../../escape.md", "dated record", date="2026-01-31")),
            ("register-file", "file", registered("trail", "templates", "dated record", date="2026-01-31")),
            ("register-kind", "kind", registered("trail", "trail.md", "notes", date="2026-01-31")),
        ):
            with self.subTest(kind=kind, row=row):
                self.register(row, made)
                self.refused(kind, "trail", column)

    def test_a_row_without_a_unique_id_or_one_provenance_is_refused_as_in_any_table(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C4: tables/dated-records.yaml is read as a table
        trail, made = self.rows()
        self.register(trail, {**made, "id": "trail"})
        self.refused("table-row-id", "trail", "id")
        bare = {key: value for key, value in trail.items() if key != "provenance"}
        self.register(bare, made)
        self.refused("table-provenance", "trail", "provenance")

    def inferred(self, given) -> None:
        write(self.root, FACTS, facts_text(*NET_ROWS, net_row(
            "worked", "9.9 A", provenance={"grade": "inferred", "basis": "worked", "inputs": [given]})))

    def test_an_inferred_input_names_a_dated_record_with_its_section_and_date(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C4: an inferred provenance names a dated record of the register with its section and date
        self.register(*self.rows())
        good = {"record": "dated-records:trail", "section": "Trail", "date": "2026-01-31"}
        self.inferred(good)
        self.passing()
        for given, words in (
            ({**good, "record": "dated-records:gone"}, "names no dated record the register holds"),
            ({**good, "record": "dated-records:made"}, "names no dated record the register holds"),
            ({**good, "record": "trail.md"}, "names no dated record the register holds"),
            ({key: value for key, value in good.items() if key != "section"}, "names no section"),
            ({key: value for key, value in good.items() if key != "date"}, "no reading or amendment date"),
            ({**good, "page": "1"}, "has no key 'page'"),
            ("dated-records:trail", "names no section"),
        ):
            with self.subTest(given=given):
                self.inferred(given)
                report = self.check()
                found = [e for e in report["errors"] if e["kind"] == "table-inputs" and words in e["message"]]
                self.assertEqual([("facts", "worked")], [(e["table"], e["row"]) for e in found], report["errors"])
                self.assertIn(found[0]["message"], run(self.root, "check").stdout)
                self.assertIn(found[0], json.loads(run(self.root, "check", "--format", "json").stdout)["errors"])


class TheReport(Net):
    def test_it_lists_each_kind_as_such_and_never_fails_for_what_it_finds(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C5: A report lists the figures each note template, dated record and generated note leaves outside a marker
        write(self.root, NOTE_TEMPLATE, "# N\n\nGap 7 mm.\nDraws " + marker("row", "facts", "amps", "rating")
              + ".\n{{dated|2026-01-31|facts:amps|Then 4.80 A.}}\n")
        write(self.root, f"{FOLDER}/trail.md", "# T\n\nIt drew 4.80 A.\n")
        write(self.root, f"{FOLDER}/made.md", "# M\n\nWeighs 8 g.\n")
        write(self.root, REGISTER, register_text(
            registered("trail", "trail.md", "dated record", date="2026-01-31"),
            registered("made", "made.md", "generated", tool="tools/make.py")))
        # A plain note restating a row fails the check, and the report still does not fail.
        write(self.root, NOTES.replace("notes-of-it", "plain"), "4.80 A\n")
        result = run(self.root, "check", "--report", "--format", "json")
        self.assertEqual(0, result.returncode, result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual("pass", report["verdict"])
        found = {entry["file"]: entry for entry in report["files"]}
        self.assertEqual({NOTE_TEMPLATE, f"{FOLDER}/trail.md", f"{FOLDER}/made.md"}, set(found))
        self.assertEqual([{"line": 3, "figure": "7 mm", "rows": []}], found[NOTE_TEMPLATE]["figures"])
        self.assertEqual([{"line": 4, "figure": "4.80 A", "rows": ["facts:amps"]}], found[NOTE_TEMPLATE]["substituted"])
        self.assertEqual([{"line": 3, "figure": "4.80 A", "rows": ["facts:amps"]}], found[f"{FOLDER}/trail.md"]["figures"])
        self.assertEqual("tools/make.py", found[f"{FOLDER}/made.md"]["tool"])
        self.assertEqual([{"line": 3, "figure": "8 g", "rows": []}], found[f"{FOLDER}/made.md"]["figures"])
        self.assertEqual([5], [reading["line"] for reading in report["dated_readings"]])
        text = run(self.root, "check", "--report")
        self.assertEqual(0, text.returncode)
        for words in (f"{NOTE_TEMPLATE} (note template): 1 figure(s) outside a marker", "line 3: 7 mm",
                      "line 4: 4.80 A substituted from facts:amps", f"{FOLDER}/trail.md (dated record)",
                      "written by tools/make.py", "dated reading of 2026-01-31"):
            self.assertIn(words, text.stdout)
        # Regenerate takes the argument too and writes nothing.
        self.assertFalse(os.path.exists(os.path.join(self.root, NOTES)))
        self.assertEqual(text.stdout, run(self.root, "regenerate", "--report").stdout)
        self.assertFalse(os.path.exists(os.path.join(self.root, NOTES)))

    def test_a_parted_whole_number_no_row_holds_is_listed(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C5: A report lists the figures each note template, dated record and generated note leaves outside a marker
        written = ("1,750", "2 750", "3\u2009750")
        body = "# N\n\n" + "".join(f"It has {number} turns.\n" for number in written) + "And 1750 more.\n"
        write(self.root, NOTE_TEMPLATE, body)
        write(self.root, f"{FOLDER}/trail.md", body)
        write(self.root, REGISTER, register_text(
            registered("trail", "trail.md", "dated record", date="2026-01-31")))
        expected = [{"line": line, "figure": " ".join(number.split()), "rows": []}
                    for line, number in enumerate(written, 3)]
        report = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)
        found = {entry["file"]: entry["figures"] for entry in report["files"]}
        self.assertEqual({NOTE_TEMPLATE: expected, f"{FOLDER}/trail.md": expected}, found)
        text = run(self.root, "check", "--report").stdout
        for kind, path in (("note template", NOTE_TEMPLATE), ("dated record", f"{FOLDER}/trail.md")):
            self.assertIn(f"{path} ({kind}): {len(written)} figure(s) outside a marker", text)
        for item in expected:
            self.assertEqual(2, text.count(f"line {item['line']}: {item['figure']}"), text)

    def test_a_folder_with_nothing_to_list_is_reported_as_empty(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C5: a folder with no note template, dated record or generated note is reported as empty
        report = json.loads(run(self.root, "check", "--report", "--format", "json").stdout)
        self.assertEqual(("pass", [], []), (report["verdict"], report["files"], report["dated_readings"]))
        result = run(self.root, "check", "--report")
        self.assertEqual(0, result.returncode)
        self.assertIn("No note template, dated record, generated note or dated reading.", result.stdout)

    def test_it_is_an_argument_of_the_existing_tasks_and_no_task_of_its_own(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C5: An argument of the existing component-document tasks selects a report and adds no task to the task runner
        taskfile = real_text("Taskfile.yml")
        self.assertEqual(["docs:regenerate", "docs:check", "docs:reads"], re.findall(r"(?m)^  (docs:[a-z-]+):$", taskfile))
        for name in ("docs:regenerate", "docs:check"):
            (command,) = task_commands(taskfile, name)
            self.assertIn("{{.CLI_ARGS}}", command)
        self.assertEqual(2, run(self.root, "reads", "--report").returncode)


class TheRoundSelectsTheCheckForTheNetsFiles(RoundProject):
    def setUp(self):
        super().setUp()
        self.repository.git("checkout", "-q", "main")
        write(self.repository.root, FACTS, facts_text(*NET_ROWS))
        write(self.repository.root, NOTE_TEMPLATE, "# N\n\nIt draws " + marker("row", "facts", "amps", "rating") + ".\n")
        write(self.repository.root, REGISTER, register_text(
            registered("trail", "evidence.md", "dated record", date="2026-01-31")))
        self.assertEqual("pass", generate(self.repository.root, True)["verdict"])
        self.repository.commit("the net's files")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "-B", "feature")

    def test_a_change_to_the_register_or_a_note_template_selects_the_check_and_an_unlisted_one_skips_it(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C7: a change to the register or a note template selects the component document check while a change to no listed file skips it
        for path, old, new in ((REGISTER, "2026-01-31", "2026-02-01"), (NOTE_TEMPLATE, "# N", "# N\n\n")):
            with self.subTest(path=path):
                write(self.repository.root, path, read(self.repository.root, path).replace(old, new))
                if path == NOTE_TEMPLATE:
                    generate(self.repository.root, True)
                self.assert_ran(path)
                self.repository.git("checkout", "-q", "--", ".")
        write(self.repository.root, "docs/other-machine/tables/dated-records.yaml", "columns: {a: text}\nrows: []\n")
        result, asked = self.gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn(DOCS_CHECK, asked)


class TheRealRecordAgreesWithTheNet(unittest.TestCase):
    def test_the_register_declares_the_two_dated_records_and_the_generated_note(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C7: The real machine record regenerates in agreement with the net
        rows = {row["file"]: row for row in real_table("dated-records")["rows"]}
        self.assertEqual("dated record", rows["controller-board-division.md"]["kind"])
        self.assertEqual("dated record", rows["controller-board-cost-estimate.md"]["kind"])
        made = rows["converter-resolution-and-settling.md"]
        self.assertEqual(("generated", "firmware/tools/converter_resolution.py"), (made["kind"], made["tool"]))
        self.assertEqual(3, len(rows))

    def test_every_note_stating_a_channel_figure_is_a_template_and_no_undeclared_anchor_remains(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C7: every note the restatement rule found stating a channel row's figure is a template and no anchor whose figure a channel row holds remains
        report = generator.run(REPOSITORY, write=False)
        self.assertEqual(("pass", []), (report["verdict"], report["errors"]))
        notes = {f"{MACHINE}/{name}.md" for name in (
            "reference-machine", "connector-pinouts", "controller-board-design-constraints",
            "controller-board-function-forms")}
        self.assertLessEqual(notes, {e["document"] for e in report["documents"]})
        sources = generator.Sources(REPOSITORY, generator.Machine())
        held = sources.held()
        for renderer in generator.render_all(sources):
            standing = generator.figures(renderer.output, renderer.document.endswith(".csv"), integers=True)
            for start in renderer.anchors:
                (end,) = {e for s, e, _, _ in renderer.spans if s == start}
                if renderer.anchored_keys(start, end, standing) & set(held):
                    self.assertTrue(start in renderer.excused or start in renderer.dated,
                                    (renderer.template, renderer.output[start:end]))

    def test_the_tables_readme_documents_the_dated_record_input_and_the_fix_for_each_of_its_refusals(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C8: tables/README.md gives each net refusal's message with the fix it names
        (row,) = [line for line in real_text(f"{MACHINE}/tables/README.md").splitlines()
                  if line.startswith("| `table-inputs` |")]
        self.assertIn('{record: dated-records:ROW, section: ..., date: "YYYY-MM-DD"}', row)
        for words in ("names no dated record the register holds", "names no section of the record",
                      "names no reading or amendment date", "has no key"):
            self.assertIn(f"`{words}`", row)
            self.assertIn(words, " ".join(real_text("firmware/tools/generate_component_docs.py").replace(
                '"\n                      "', "").split()))

    def test_the_reads_listing_and_the_descriptions_name_the_register_and_the_note_templates(self):
        # SOL-MACHINE-FIGURES-RESTATEMENT-NET.C7: the reads listing names the register and every note template, and the descriptions name them
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        self.assertIn(f"{MACHINE}/tables/dated-records.yaml", listed)
        templates = os.listdir(os.path.join(REPOSITORY, MACHINE, "templates"))
        note_templates = [name for name in templates if name.endswith(".md.tmpl")
                          and f"{MACHINE}/{name[:-5]}" not in REAL_DOCUMENTS]
        self.assertEqual(4, len(note_templates))
        for name in note_templates:
            self.assertIn(f"{MACHINE}/templates/{name}", listed)
        instructions = " ".join(real_text("CLAUDE.md").split())
        gates = instructions[instructions.index("**Component documents**"):instructions.index("**Nightly.**")]
        notes = " ".join(real_text("firmware/README.md").split())
        readme = notes[notes.index("The round also runs the component document check"):]
        for words in (gates, readme[:readme.index("The complete verification")]):
            self.assertIn("the register of dated records (`tables/dated-records.yaml`)", words)
            self.assertIn("the note templates", words)


if __name__ == "__main__":
    unittest.main()
