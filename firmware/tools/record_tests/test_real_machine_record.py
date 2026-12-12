#!/usr/bin/env python3
"""The real machine record regenerates from its tables, and its instructions describe them.

These cases read the real machine folder, its tables, templates and generated
documents, and through the generator the requirement graph and every path the
documents cite. They are not host-tier tests: the host tier declares only the
files it reads, and these read what the component document check reads. They
live in a folder of their own that the firmware tooling's tests (fw:test) do
not discover, and the component document check (docs:check) runs them with
firmware/tools/run_tool_tests.py --tests, after its check of the real folder.
Each test module here is a verification unit of that task and declares what it
reads, so the round runs it when one of those files changes since it last passed.

The cases that run the generator over a synthetic project stay in
firmware/tools/tests/test_component_docs.py.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml  # noqa: F401  -- required; an import failure is the failure

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import generate_component_docs as generator  # noqa: E402
import unit_reads  # noqa: E402

SCRIPT = os.path.join(TOOLS, "generate_component_docs.py")

#: Each count of channels or rows left in the wording of a template, as read: none is a count of the channel
#: table's rows. Those are computed figures over the row selection, substituted (READ_COUNTS_COMPUTED); these
#: count a timer's channels, the earlier design's probes, the resource assessment's rows and the purchase rows.
READ_COUNTS_OF_ROWS = [
    ("component-specification.md", "four channels"), ("component-specification.md", "two channels"),
    ("component-specification.md", "One row"), ("component-specification.md", "one is a channel"),
    ("component-specification.md", "three of four channels"), ("component-specification.md", "nine channels"),
    ("component-specification.md", "Three PT1000 channels"), ("component-specification.md", "one row"),
    ("component-specification.md", "Two rows"),
]
#: The computed figures that state a count of the channel table's rows, each the number of rows selected.
READ_COUNTS_COMPUTED = (
    "rows-the-enumeration-correction-added", "rows-the-actuation-decision-brought-current",
    "rows-the-parts-down-select-updates", "heater-rows", "pump-rows", "valve-rows", "opto-triac-switched-rows",
    "rows-not-paced-by-the-step", "allocated-rows", "rows-with-a-declared-sensing-error",
)

MACHINE = generator.DEFAULT_MACHINE
REAL_TABLES = f"{MACHINE}/tables"
REAL_DOCUMENTS = (f"{MACHINE}/controller-io.md", f"{MACHINE}/component-specification.md",
                  f"{MACHINE}/controller-io-bom.csv", f"{MACHINE}/control-board-electrical-requirements.csv")


UNIT_READS = {
    "paths": [
        "CLAUDE.md",
        "docs/board-manufacturer-jlcpcb.md",
        "docs/sunbeam-em7000/",
        "firmware/README.md",
        "firmware/boards/genericSTM32H743VIT6.json",
        "firmware/emulation/",
        "firmware/include/hw_interface.h",
        "firmware/params/",
        "firmware/platformio.ini",
        "firmware/src/control/control.c",
        "firmware/src/control/control.h",
        "firmware/src/control/steam_control.c",
        "firmware/src/hw/stm32/hw_stm32.c",
        "firmware/src/hw/stm32/hw_stm32_vectors.c",
        "firmware/tools/run_tool_tests.py",
        "firmware/tools/tests/test_component_docs.py",
        "hardware/sunbeam-em7000/",
        "specs/",
        "taskfiles/firmware.yml",
    ],
    "tools": [
        "python",
    ],
}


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
        self.assertIn("PASSED: 9 document(s) match regenerated output.", text.stdout)

    def test_the_check_passes_over_the_computed_figures_and_the_reads_listing_names_the_computed_table(self):
        # SOL-MACHINE-FIGURES-COMPUTED-FIGURES.C6: The real machine record regenerates in agreement with the computed figures
        report = generator.run(REPOSITORY, write=False)
        self.assertEqual(("pass", []), (report["verdict"], report["errors"]), report)
        tables = generator.Sources(REPOSITORY, generator.Machine()).tables()
        places = tables.computed_places()
        self.assertGreater(len(places), 40)
        for place in places:
            self.assertIsInstance(tables.results[place], generator.Computed, place)
            self.assertEqual("value", tables.results[place].state, place)
        self.assertEqual([], tables.broken)
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        for name in ("computed", "configuration", "parts", "devices", "device-demands"):
            self.assertIn(f"{REAL_TABLES}/{name}.yaml", listed)
        self.assertIn("firmware/src/control/control.h", listed)
        self.assertIn("firmware/params/steam_control.declaration", listed)

    def test_the_reads_listing_names_the_tables(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C7: The machine record regenerates in agreement with the channel table
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        for path in (f"{REAL_TABLES}/channels.yaml", f"{REAL_TABLES}/channel-figures.yaml", f"{REAL_TABLES}/",
                     f"{MACHINE}/controller-board-design-constraints.md"):
            self.assertIn(path, listed)
        # A table added to the folder is selected by the folder, before any marker names it, as the
        # component-document check's unit expands its listing (unit_reads.expand).
        def selected(path):
            return any(unit_reads.expand(entry, [path]) for entry in listed)

        self.assertTrue(selected(f"{REAL_TABLES}/another.yaml"))
        self.assertTrue(selected(f"{REAL_TABLES}/channel-figures.yaml"))
        self.assertFalse(selected("docs/unlisted/other.yaml"))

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

    def test_a_count_of_channel_rows_is_a_computed_figure_and_what_stays_prose_counts_no_row(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C6: Each channel row's provenance and each channel count in the documents this increment changes is read against its source
        computed = {row["id"]: row["figure"] for row in real_table("computed")["rows"]}
        templates = "".join(real_text(f"{MACHINE}/templates/{name}.tmpl") for name in (
            "controller-io.md", "component-specification.md")) + real_text(f"{REAL_TABLES}/channels.yaml")
        for identifier in READ_COUNTS_COMPUTED:
            self.assertEqual([{"count": "channels"}], [{"count": operand.get("count")} for operand in
                                                       computed[identifier]["operands"]], identifier)
            self.assertIn("{{row|computed|" + identifier + "|figure|", templates, identifier)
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
        self.assertEqual("inferred", graded["steam-path-pressure-transducer-count-two"])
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
        gates = instructions[instructions.index("**component documents**"):instructions.index("**Nightly.**")]
        notes = " ".join(self.text("firmware/README.md").split())
        readme = notes[notes.index("The component document check (`task docs:check`)"):]
        for words in (gates, readme[:readme.index("The complete verification")]):
            self.assertIn("`tables/`", words)
        self.assertIn("tables", gates.split("`task docs:reads` (")[1].split(")")[0])
        # What each says the listing holds is in the listing the real machine gives.
        self.assertIn(f"{generator.DEFAULT_MACHINE}/tables/channels.yaml", listed)

    def test_the_task_runner_describes_the_regeneration_as_reading_the_tables(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C11: The machine folder states the procedure for adding a figure
        taskfile = self.text("taskfiles/firmware.yml")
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



class TheCheckTaskPrintsOneJsonDocumentWhileTheRecordTestsRun(unittest.TestCase):
    """The task's commands, run as the task runs them, over the real folder."""

    def commands(self) -> list[str]:
        with open(os.path.join(REPOSITORY, "taskfiles", "firmware.yml"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        block = lines[lines.index("  docs:check:") + 1:]
        commands = []
        for line in block:
            if line.strip() and (len(line) - len(line.lstrip(" "))) <= 2:
                break
            if line.startswith("      - "):
                commands.append(line[len("      - "):].strip())
        return commands

    def test_standard_output_of_the_json_check_parses_as_one_document_while_the_record_tests_run(self):
        # SOL-REAL-RECORD-TESTS-RUN-WITH-THE-COMPONENT-DOCUMENT-CHECK.C2: The real machine record's tests run with the component document check and are selected by what the generator reads
        check, tests = self.commands()
        self.assertTrue(check.endswith("{{.CLI_ARGS}}"), check)
        self.assertTrue(tests.endswith(" 1>&2"), tests)
        # The runner runs a module of its own here in place of this folder, which would run these cases again;
        # it prints its lines as it does for the real one, and they must not reach standard output.
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "test_stand_in.py"), "w", encoding="utf-8") as handle:
                handle.write("import unittest\n\n\nclass StandIn(unittest.TestCase):\n"
                             "    def test_it_prints(self):\n        print('a line a test prints')\n"
                             "        self.assertTrue(True)\n")
            expanded = []
            for command in (check, tests):
                command = command.replace("{{.FW_DIR}}", "firmware").replace("{{.CLI_ARGS}}", "--format json")
                expanded.append(command.replace("firmware/tools/record_tests", folder))
            outputs = [subprocess.run(command, shell=True, cwd=REPOSITORY, capture_output=True, text=True,
                                      check=False) for command in expanded]
        for output in outputs:
            self.assertEqual(0, output.returncode, output.stdout + output.stderr)
        self.assertEqual("pass", json.loads(outputs[0].stdout)["verdict"])
        self.assertEqual("", outputs[1].stdout)
        self.assertIn("PASSED: 1 modules, 1 tests", outputs[1].stderr)
        self.assertEqual("pass", json.loads("".join(output.stdout for output in outputs))["verdict"])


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
        self.assertEqual(5, len(note_templates))
        for name in note_templates:
            self.assertIn(f"{MACHINE}/templates/{name}", listed)
        instructions = " ".join(real_text("CLAUDE.md").split())
        gates = instructions[instructions.index("**component documents**"):instructions.index("**Nightly.**")]
        notes = " ".join(real_text("firmware/README.md").split())
        readme = notes[notes.index("The component document check (`task docs:check`)"):]
        for words in (gates, readme[:readme.index("The complete verification")]):
            self.assertIn("the register of dated records (`tables/dated-records.yaml`)", words)
            self.assertIn("the note templates", words)


if __name__ == "__main__":
    unittest.main()
