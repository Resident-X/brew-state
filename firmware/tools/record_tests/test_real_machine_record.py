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
    ("component-specification.md", "three of four channels"),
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
        "firmware/src/control/steam_control.h",
        "firmware/src/control/switch_on.c",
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
        self.assertEqual({"enumerated": 24, "allocated": 3, "anticipated": 3, "not fitted": 1, "fitted on the main board": 1},
                         {status: [r["status"] for r in rows].count(status)
                          for status in ("enumerated", "allocated", "anticipated", "not fitted", "fitted on the main board")})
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
            if row["status"] in ("anticipated", "not fitted", "fitted on the main board"):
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
             "rows|channels|status=anticipated,not fitted|channel;standing;source",
             "rows|channels|status=fitted on the main board|channel;standing;source",
             "rows|confirmation-channels|channel kind=electrical,thermal,hydraulic,effect-only|output record;"
             "observation record;channel kind+how established;effect;ambiguity;time in words;worst corner"], markers)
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
        self.assertEqual("DEC-IN-STREAM-PROBES-PT100-JUMPER-SELECTED",
                         by_id["brew-outlet-and-steam-outlet-temperature-probes"]["provenance"]["decision"])

    def test_a_pending_cell_of_the_real_table_names_active_work_and_renders_the_mark(self):
        # SOL-MACHINE-FIGURES-CHANNEL-TABLE.C3: The enumeration renders its channel rows from the channel table, and the purchase list and electrical requirements sheet take each channel fact from it
        pending = [row for row in real_table("channel-figures")["rows"] if isinstance(row["token"], dict)]
        self.assertEqual(["operator-panel-led-indicators-update-rate-pending"], [row["id"] for row in pending])
        mark = ("pending (the forward voltage of each panel indicator element and the current each draws from its "
                "shared line, read on the built machine and recorded against the panel indicator rows; "
                "`SOL-HW-BUILT-MACHINE-READINGS-END-THE-PENDING-MARKS.C1`)")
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


CONFIRMATION = f"{REAL_TABLES}/confirmation-channels.yaml"
#: What each in-scope output is, by its row of the channel table; the load-power contact has none.
CONFIRMED_OUTPUTS = {
    "coffee-thermoblock-element-switching", "steam-thermoblock-element-switching", "coffee-pump", "steam-pump",
    "two-way-solenoid-valve", "three-way-diverter-solenoid-valve",
}
#: Outputs that only inform a person: no confirmation row.
INFORMING_OUTPUTS = {
    "espresso-resistance-to-pour-gauge", "milk-temperature-gauge", "gauge-driver-reset", "operator-panel-led-indicators",
    "indicator-anode-rail-gate", "panel-buzzer", "low-water-indicator", "display-serial-port",
}
KINDS = {"electrical", "thermal", "hydraulic", "effect-only"}


def section_in(text: str) -> str:
    """The generated section of an enumeration's text that states what confirms each output."""
    return text[text.index("## What confirms each output"):text.index("## What depends on this enumeration")]


def section_of(document: str) -> str:
    """The generated section of the enumeration that states what confirms each output."""
    return section_in(real_text(f"{MACHINE}/{document}"))


#: Marker syntax the generator reads: a single-brace marker or a stray brace pair left in rendered text is unresolved.
UNRESOLVED_MARKER = re.compile(r"\{\{|\}\}|\{[a-z]+\|")


def unresolved_markers(text: str) -> list[str]:
    """Every marker the rendered text still holds unresolved."""
    return UNRESOLVED_MARKER.findall(text)


def rendered_rows(section: str) -> list[list[str]]:
    """The cells of each row of the section's table of outputs, in the order of the table's rows."""
    lines = section.split("\n")
    start = next(index for index, line in enumerate(lines) if line.startswith("| Output | Observation |"))
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("| "):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split(" | ")])
    return rows


def numbers_in(text: str) -> list[float]:
    """The numbers a figure cell writes, a range's two ends included."""
    return [float(found) for found in re.findall(r"[0-9]+(?:\.[0-9]+)?", text)]


def copy_record(root: str) -> list[str]:
    """Copy what the generator reads of the real record into root, for a test to change a copy of."""
    listed, _ = generator.reads(REPOSITORY)
    for path in listed:
        source = os.path.join(REPOSITORY, path)
        if os.path.isdir(source):
            shutil.copytree(source, os.path.join(root, path), ignore=shutil.ignore_patterns("photos"),
                            dirs_exist_ok=True)
        elif os.path.exists(source):
            os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
            shutil.copy(source, os.path.join(root, path))
    return listed


def declared_number(path: str, pattern: str) -> float:
    """A number a firmware file or parameter declaration writes, read independently of the generator."""
    (found,) = re.findall(pattern, real_text(path))
    return float(found)


class TheConfirmationOfEachOutputIsRecordedWithItsChannelAndTime(unittest.TestCase):
    """Every output that acts on the process, the observation that confirms it and the time that takes."""

    def rows(self) -> list[dict]:
        return real_table("confirmation-channels")["rows"]

    def test_every_output_that_acts_on_the_process_has_a_row_and_no_output_that_only_informs_a_person_has_one(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C1: Every output that acts on the process has its confirmation channel stated, or is stated to have none
        rows = self.rows()
        referenced = {row["output"] for row in rows if row["output"] != "none"}
        self.assertEqual({f"channels:{name}" for name in CONFIRMED_OUTPUTS}, referenced)
        channels = {row["id"]: row for row in real_table("channels")["rows"]}
        for name in CONFIRMED_OUTPUTS | INFORMING_OUTPUTS:
            self.assertIn(channels[name]["direction"], ("Output", "Bidirectional"), name)
        for name in INFORMING_OUTPUTS:
            self.assertNotIn(f"channels:{name}", {row["output"] for row in rows}, name)
            self.assertFalse([row for row in rows if f"channels:{name}" in row["provenance"]["inputs"]], name)
        # Each output that acts is one of the channel table's output rows, and every other output row informs.
        self.assertEqual(CONFIRMED_OUTPUTS | INFORMING_OUTPUTS,
                         {name for name, row in channels.items() if row["direction"] in ("Output", "Bidirectional")})
        # Each row's output and observation name a row of the channel table; the kind is one of the four.
        for row in rows:
            for column in ("output", "observation"):
                if row[column] != "none":
                    self.assertIn(row[column].removeprefix("channels:"), channels, (row["id"], column))
            self.assertIn(row["channel kind"], KINDS, row["id"])
        self.assertEqual(11, len(rows))
        self.assertEqual(len(rows), len({row["id"] for row in rows}))

    def test_the_load_power_contact_row_references_its_design_record_and_states_it_is_no_channel_table_row(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C1: Every output that acts on the process has its confirmation channel stated, or is stated to have none
        (contact,) = [row for row in self.rows() if row["output"] == "none" and row["channel kind"] != "effect-only"]
        self.assertEqual("load-power-contact-electrical", contact["id"])
        words = " ".join(contact["output record"].split())
        self.assertIn("It is not a row of the channel table", words)
        self.assertIn("§ Interlock removal time and drive", words)
        self.assertIn("controller-board-design-constraints.md", words)
        self.assertIn("DEC-LOAD-POWER-CONFIRMED-AND-WELD-CHECKED-BY-BRIEF-HEATER-COMMANDS", words)
        # The design record names the section the row cites, and the channel table holds no row for the contact.
        self.assertIn("### Interlock removal time and drive",
                      real_text(f"{MACHINE}/controller-board-design-constraints.md"))
        self.assertFalse([row for row in real_table("channels")["rows"] if "interlock" in row["id"] or "load-power" in row["id"]])
        # And only the contact's row states it, so no output that has a channel-table row claims to lack one.
        self.assertEqual([contact["id"]], [row["id"] for row in self.rows() if "not a row of the channel table" in row["output record"]])

    def test_every_row_names_how_its_observation_was_established_and_an_effect_only_row_states_effect_and_ambiguity(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C1: Every output that acts on the process has its confirmation channel stated, or is stated to have none
        rows = self.rows()
        effect_only = [row for row in rows if row["channel kind"] == "effect-only"]
        self.assertEqual({"steam-pump-effect-only", "two-way-valve-effect-only", "three-way-diverter-effect-only"},
                         {row["id"] for row in effect_only})
        for row in rows:
            for column in ("output record", "observation record", "how established", "effect", "ambiguity"):
                self.assertGreater(len(row[column].strip()), 40, (row["id"], column))
            self.assertRegex(row["how established"], r"(?i)\b(read|traced|inferred|observed)\b", row["id"])
            self.assertTrue(all(":" in item for item in row["provenance"]["inputs"]), row["id"])
        for row in effect_only:
            self.assertEqual("none", row["observation"], row["id"])
            self.assertEqual("none", row["time"], row["id"])
            self.assertEqual("none", row["time in supply periods"], row["id"])
            self.assertIn("No time is stated", row["time in words"], row["id"])
            self.assertTrue(row["ambiguity"].strip() and row["effect"].strip(), row["id"])
        for row in rows:
            if row["channel kind"] != "effect-only":
                self.assertNotEqual("none", row["observation"], row["id"])
        # Each output with an electrical channel names the aggregate current, and each states the aggregate cannot say which.
        for row in [row for row in rows if row["channel kind"] == "electrical"]:
            self.assertEqual("channels:current-sensing", row["observation"], row["id"])
            self.assertIn("cannot say which", " ".join(row["ambiguity"].split()), row["id"])

    def test_the_current_sensing_row_reads_fitted_and_the_two_mains_presence_rows_state_not_fitted_and_name_d2(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C1: Every output that acts on the process has its confirmation channel stated, or is stated to have none
        channels = {row["id"]: row for row in real_table("channels")["rows"]}
        sensing = channels["current-sensing"]
        self.assertEqual("fitted on the main board", sensing["status"])
        self.assertNotIn("Not fitted", sensing["standing"])
        self.assertIn("Fitted on the main board", sensing["standing"])
        self.assertIn("SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT", sensing["source"])
        self.assertIn("D3", sensing["standing"])
        for name in ("coffee-element-mains-presence-confirm", "steam-element-mains-presence-confirm"):
            row = channels[name]
            self.assertIn("not fitted on the drawn boards", row["retention"], name)
            self.assertIn("owner decision D2", row["retention"], name)
            self.assertIn("the same safe response", row["retention"], name)
            self.assertNotIn("pending", row["retention"], name)
            self.assertNotIn("the new boards provide this", row["retention"], name)
            self.assertNotIn("opto-isolator the new boards provide", row["peripheral class"], name)
            self.assertIn("D2", row["peripheral class"], name)
        # D2 is a decision of the division record, which the drawn boards stand without, and no row of the confirmation table rests on a confirm.
        self.assertRegex(real_text(f"{MACHINE}/controller-board-division.md"), r"\*\*D2\. Whether the two mains-presence confirms")
        for row in self.rows():
            self.assertNotIn("mains-presence-confirm", row["observation"], row["id"])
        # The documents that render the rows carry the corrections, and the one that restated 'not fitted' no longer does.
        enumeration = real_text(f"{MACHINE}/controller-io.md")
        (current,) = [line for line in enumeration.split("\n") if line.startswith("| Mains current sensing")]
        self.assertNotIn("Not fitted", current)
        self.assertIn("Fitted on the main board", current)
        self.assertIn("the drawn boards do not fit", " ".join(enumeration.split()))
        self.assertNotIn("recorded in `controller-io.md` § Channels not enumerated as not fitted and not decided",
                         real_text(f"{MACHINE}/component-specification.md"))
        # No document of the machine folder, generated or written, still says the new boards provide the confirm or
        # that its time is unestablished measurement work; the CSV rows for the confirm name D2 and point to the record.
        folder = os.path.join(REPOSITORY, MACHINE)
        for name in sorted(os.listdir(folder)):
            if name.endswith((".md", ".csv")):
                text = " ".join(real_text(f"{MACHINE}/{name}").split())
                self.assertNotIn("new boards provide this isolated sense", text, name)
                self.assertNotIn("The time it takes is not established here and is measurement work", text, name)
        bom = real_text(f"{MACHINE}/controller-io-bom.csv").split("\n")
        requirements = real_text(f"{MACHINE}/control-board-electrical-requirements.csv").split("\n")
        for line in [l for l in bom if l.startswith(("D6,", "D7,"))] + [l for l in requirements if l.startswith("E13,")]:
            self.assertIn("owner decision D2", line)
            self.assertIn("What confirms each output", line)
        self.assertEqual(3, len([l for l in bom if l.startswith(("D6,", "D7,"))] + [l for l in requirements if l.startswith("E13,")]))

    def test_every_row_with_a_channel_has_a_time_that_resolves_to_a_computed_figure_with_a_unit_and_names_its_corner(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        computed = {row["id"]: row["figure"] for row in real_table("computed")["rows"]}
        provenance = {row["id"]: row["provenance"] for row in self.rows()}
        for row in self.rows():
            if row["channel kind"] == "effect-only":
                continue
            table, _, figure = row["time"].partition(":")
            self.assertEqual("computed", table, row["id"])
            self.assertIn(figure, computed, row["id"])
            self.assertIn(computed[figure]["unit"], ("s",), row["id"])
            self.assertIn("{{row|computed|" + figure + "|figure}}", row["time in words"], row["id"])
            self.assertGreater(len(row["worst corner"].strip()), 80, row["id"])
            self.assertEqual("inferred", provenance[row["id"]]["grade"], row["id"])
            self.assertIn(row["time"], provenance[row["id"]]["inputs"], row["id"])
            self.assertIn(row["observation"], provenance[row["id"]]["inputs"], row["id"])
        # The time of a channel is its own row's: no two channels share a figure but the one electrical reading.
        times = [row["time"] for row in self.rows() if row["channel kind"] in ("thermal", "hydraulic")]
        self.assertEqual(len(times), len(set(times)))
        # The corners the thermal time takes are both worked, and the time is the longer of them.
        for side in ("coffee", "steam"):
            figure = computed[f"{side}-thermal-confirmation-time"]
            self.assertEqual("larger-of", figure["operation"], side)
            self.assertEqual({f"computed:{side}-sensing-rise-time-from-cold:figure",
                              f"computed:{side}-sensing-rise-time-from-trip:figure"},
                             {operand["cell"] for operand in figure["operands"]}, side)

    def test_an_electrical_channel_is_claimed_only_where_the_draw_at_the_low_supply_corner_exceeds_the_resolution(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        computed = {row["id"]: row["figure"] for row in real_table("computed")["rows"]}
        resolution = "configuration:mains-current-resolution:value"
        for draw in ("coffee-element-current-at-216-v", "steam-element-current-at-216-v", "coffee-pump-current-at-216-v",
                     "steam-pump-current-at-216-v", "valve-coil-inrush-current-at-216-v"):
            self.assertIn({"at least": {"cell": resolution}}, computed[draw]["bounds"], draw)
        # The valves' draw at the low end, at the lower end of the marking, does not exceed it, and the bound says so.
        self.assertIn({"at most": {"cell": resolution}}, computed["valve-coil-current-at-216-v-lower-marking"]["bounds"])
        by_output = {}
        for row in self.rows():
            by_output.setdefault(row["output"], set()).add(row["channel kind"])
        for valve in ("channels:two-way-solenoid-valve", "channels:three-way-diverter-solenoid-valve",
                      "channels:steam-pump"):
            self.assertIn("effect-only", by_output[valve], valve)
        self.assertNotIn("electrical", by_output["channels:two-way-solenoid-valve"])
        self.assertNotIn("electrical", by_output["channels:three-way-diverter-solenoid-valve"])
        # The low corner is the supply span's low end, read from the one row that holds the span, for every draw.
        span = real_table("configuration")["rows"]
        (span_row,) = [row for row in span if row["id"] == "declared-supply-span"]
        self.assertEqual("216–253 V", span_row["value"])
        for draw in computed:
            if draw.endswith("-at-216-v") or "-at-216-v-" in draw:
                self.assertIn({"cell": "configuration:declared-supply-span:value", "end": "low"},
                              computed[draw]["operands"], draw)
        # The aggregate cannot say which output drew, in the enumeration's own words.
        self.assertIn("cannot say which one drew", " ".join(section_of("controller-io.md").split()))

    def test_each_load_draw_at_the_low_supply_corner_is_recomputed_from_its_cited_figures(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        figures = {row["id"]: row["figure"] for row in real_table("channel-figures")["rows"]}
        demands = {row["id"]: row["figure"] for row in real_table("device-demands")["rows"]}
        configuration = {row["id"]: row["value"] for row in real_table("configuration")["rows"]}
        computed = {row["id"]: row["figure"] for row in real_table("computed")["rows"]}
        low = numbers_in(configuration["declared-supply-span"])[0]
        resolution = numbers_in(configuration["mains-current-resolution"])[0]
        valve_va = numbers_in(figures["two-way-solenoid-valve-signal-9-13-5-va"])
        valve_volts = numbers_in(figures["two-way-solenoid-valve-signal-230-v"])[0]
        coil_kilohm = numbers_in(demands["two-way-solenoid-valve-coil-cold-resistance"])[0]
        # Every draw in the unit its computed figure states: amperes for an element, milliamperes for the rest.
        expected = {
            "coffee-element-current-at-216-v": low / numbers_in(figures["coffee-thermoblock-element-switching-signal-52-7-ohm"])[0],
            "steam-element-current-at-216-v": low / numbers_in(figures["steam-thermoblock-element-switching-signal-47-0-ohm"])[0],
            "coffee-pump-current-at-216-v": 1000 * numbers_in(figures["coffee-pump-source-48-w"])[0]
            / numbers_in(demands["coffee-pump-nameplate-voltage"])[0] * low / numbers_in(demands["coffee-pump-nameplate-voltage"])[0],
            "steam-pump-current-at-216-v": 1000 * numbers_in(figures["steam-pump-source-22-w"])[0]
            / numbers_in(demands["steam-pump-nameplate-voltage"])[0] * low / numbers_in(demands["steam-pump-nameplate-voltage"])[0],
            "valve-coil-current-at-216-v-lower-marking": 1000 * valve_va[0] * low / valve_volts / valve_volts,
            "valve-coil-current-at-216-v-upper-marking": 1000 * valve_va[1] * low / valve_volts / valve_volts,
            "valve-coil-inrush-current-at-216-v": 1000 * low / (coil_kilohm * 1000),
        }
        by_id = {row["id"]: cells for row, cells in zip(self.rows(), rendered_rows(section_of("controller-io.md")))}
        where = {
            "coffee-element-current-at-216-v": "coffee-element-electrical",
            "steam-element-current-at-216-v": "steam-element-electrical",
            "coffee-pump-current-at-216-v": "coffee-pump-electrical",
            "steam-pump-current-at-216-v": "steam-pump-electrical",
            "valve-coil-current-at-216-v-lower-marking": "two-way-valve-effect-only",
            "valve-coil-current-at-216-v-upper-marking": "two-way-valve-effect-only",
            "valve-coil-inrush-current-at-216-v": "three-way-diverter-effect-only",
        }
        for figure, value in expected.items():
            unit = computed[figure]["unit"]
            stated = f"{value:.{computed[figure]['places']}f} {unit}"
            self.assertIn(stated, by_id[where[figure]][3], figure)
            milliamps = value * 1000 if unit == "A" else value
            if figure.endswith("lower-marking"):
                self.assertLess(milliamps, resolution, figure)
            else:
                self.assertGreater(milliamps, resolution, figure)
        # The valve coil's upper marking straddles the resolution with the lower, and both rows say so.
        self.assertLess(expected["valve-coil-current-at-216-v-lower-marking"], resolution)
        self.assertGreater(expected["valve-coil-current-at-216-v-upper-marking"], resolution)
        for name in ("two-way-valve-effect-only", "three-way-diverter-effect-only"):
            effect = " ".join(by_id[name][3].split())
            self.assertIn("straddles the channel's resolution", effect, name)
            self.assertIn("inrush", effect, name)
            self.assertIn("so no channel is rested on it", effect, name)
            self.assertIn("connector-pinouts.md", effect, name)
        # The two valve rows share every figure: one coil model, so the three-way row's draw is the two-way row's.
        self.assertEqual(by_id["two-way-valve-effect-only"][3].split("The aggregate")[1],
                         by_id["three-way-diverter-effect-only"][3].split("The aggregate")[1])
        # The source figures a draw is worked from are the record's own, whose coil resistance the pinout record states.
        self.assertIn("2.496 kΩ", real_text(f"{MACHINE}/connector-pinouts.md"))

    def test_no_marker_is_left_unresolved_in_the_rendered_table_and_each_electrical_time_states_the_nominal_frequency(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        section = section_of("controller-io.md")
        self.assertEqual([], unresolved_markers(section))
        rows = self.rows()
        rendered = rendered_rows(section)
        self.assertEqual(len(rows), len(rendered))
        frequency = real_table("channel-figures")["rows"]
        (hertz,) = [row["figure"] for row in frequency if row["id"] == "mains-zero-cross-detection-update-rate-50-hz"]
        for row, cells in zip(rows, rendered):
            self.assertEqual(7, len(cells), row["id"])
            self.assertEqual([], unresolved_markers(" ".join(cells)), row["id"])
            if row["channel kind"] == "electrical":
                self.assertIn(hertz, cells[5], row["id"])
                self.assertIn("nominal, not a declared bound", cells[5], row["id"])

    def test_a_row_carrying_a_single_brace_marker_leaves_text_the_unresolved_marker_check_catches(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        marker = "{{row|channel-figures|mains-zero-cross-detection-update-rate-50-hz|figure}}"
        with tempfile.TemporaryDirectory() as root:
            copy_record(root)
            table = os.path.join(root, CONFIRMATION)
            with open(table, encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            electrical = [row for row in data["rows"] if row["channel kind"] == "electrical"]
            self.assertGreater(len(electrical), 1)
            for row in electrical[:2]:
                self.assertIn(marker, row["time in words"])
                row["time in words"] = row["time in words"].replace(marker, marker[1:-1])
            with open(table, "w", encoding="utf-8") as handle:
                yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True, width=10**9)
            generator.run(root, write=True)
            with open(os.path.join(root, f"{MACHINE}/controller-io.md"), encoding="utf-8") as handle:
                section = section_in(handle.read())
            # The check the real section passes refuses this one: two markers unresolved, and the frequency absent.
            self.assertEqual(["{row|", "{row|"], unresolved_markers(section))
            rendered = rendered_rows(section)
            self.assertNotIn("50 Hz", rendered[0][5])
            self.assertIn("{row|channel-figures|mains-zero-cross-detection-update-rate-50-hz|figure}", rendered[0][5])
            # And the same text with the marker written as the table convention has it renders the frequency.
            self.assertIn("50 Hz", section_of("controller-io.md"))

    def test_each_row_states_only_comparisons_that_hold_for_it(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C1: Every output that acts on the process has its confirmation channel stated, or is stated to have none
        for row in self.rows():
            for column in ("effect", "ambiguity", "worst corner"):
                words = " ".join(row[column].split())
                self.assertNotIn("largest of any", words, (row["id"], column))
                self.assertNotIn("the least it can be", words, (row["id"], column))
        # The pump rows say the draw is the least while the pump delivers its nameplate power, and that a pump
        # without its prime may draw less, which the ambiguity states.
        for name in ("coffee-pump-electrical", "steam-pump-electrical"):
            (row,) = [row for row in self.rows() if row["id"] == name]
            self.assertIn("while it delivers its nameplate power", " ".join(row["effect"].split()), name)
            self.assertIn("lost its prime", " ".join(row["ambiguity"].split()), name)
            self.assertIn("may draw less than its nameplate power", " ".join(row["ambiguity"].split()), name)
        # A row that does call its draw the largest says it of the load whose draw is the largest of the six.
        draws = {row["id"]: row["figure"] for row in real_table("computed")["rows"]}
        self.assertEqual("A", draws["steam-element-current-at-216-v"]["unit"])
        figures = {row["id"]: row["figure"] for row in real_table("channel-figures")["rows"]}
        coffee_amps = 216 / numbers_in(figures["coffee-thermoblock-element-switching-signal-52-7-ohm"])[0]
        steam_amps = 216 / numbers_in(figures["steam-thermoblock-element-switching-signal-47-0-ohm"])[0]
        for row in self.rows():
            if "largest" in row["effect"]:
                self.assertEqual("steam-element-electrical", row["id"])
                self.assertGreater(steam_amps, coffee_amps)

    def test_the_load_power_time_is_the_firmware_half_cycle_count_and_waits_the_settle_strictly(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        source = "firmware/src/control/switch_on.c"
        text = real_text(source)
        edges = int(declared_number(source, r"#define SWITCH_ON_EDGES_PER_CYCLE ([0-9]+)u"))
        reading = int(declared_number(source, r"#define SWITCH_ON_READING_CYCLES ([0-9]+)u")) * edges
        pulse = int(declared_number(source, r"#define SWITCH_ON_PULSE_CYCLES ([0-9]+)u")) * edges
        # The firmware's own path: CLOSED_ALL_OFF waits QUIET_EDGES, then CONFIRM_PULSE waits PULSE_EDGES plus the one
        # more edge pulse_finished waits before it reads.
        (quiet_extra,) = re.findall(r"#define QUIET_EDGES \(READING_EDGES \+ ([0-9]+)u\)", text)
        (after_pulse,) = re.findall(r"if \(counted < PULSE_EDGES \+ ([0-9]+)u\)", text)
        self.assertIn("#define PULSE_EDGES (SWITCH_ON_PULSE_CYCLES * SWITCH_ON_EDGES_PER_CYCLE)", text)
        self.assertIn("#define READING_EDGES (SWITCH_ON_READING_CYCLES * SWITCH_ON_EDGES_PER_CYCLE)", text)
        self.assertRegex(text, r"case SWITCH_ON_CLOSED_ALL_OFF:\s+if \(edges - machine->mark_edges >= QUIET_EDGES")
        self.assertRegex(text, r"case SWITCH_ON_CONFIRM_PULSE:\s+if \(pulse_finished\(")
        firmware_half_cycles = (reading + int(quiet_extra)) + (pulse + int(after_pulse))
        rows = {row["id"]: row for row in real_table("configuration")["rows"]}
        record_half_cycles = (rows["current-reading-window-cycles"]["count"] * rows["half-cycles-per-supply-cycle"]["count"]
                              + rows["quiet-half-cycles-before-a-reading"]["count"]
                              + rows["heater-pulse-cycles"]["count"] * rows["half-cycles-per-supply-cycle"]["count"]
                              + rows["reading-half-cycles-after-a-pulse"]["count"])
        self.assertEqual(firmware_half_cycles, record_half_cycles)
        self.assertEqual(int(after_pulse), rows["reading-half-cycles-after-a-pulse"]["count"])
        self.assertEqual(int(quiet_extra), rows["quiet-half-cycles-before-a-reading"]["count"])
        # The record states that count and the time it makes with the settle at the nominal frequency.
        hertz = numbers_in(next(row["figure"] for row in real_table("channel-figures")["rows"]
                                if row["id"] == "mains-zero-cross-detection-update-rate-50-hz"))[0]
        settle = declared_number(source, r"#define SWITCH_ON_SETTLE_MS ([0-9]+)u") / 1000
        section = " ".join(section_of("controller-io.md").split())
        self.assertIn(f"{firmware_half_cycles} half-cycles of the supply, which is {firmware_half_cycles / 2 / hertz:.2f} s", section)
        self.assertIn(f"{settle + firmware_half_cycles / 2 / hertz:.2f} s at the nominal frequency", section)
        # The firmware waits the settle strictly, so the record says the time is a little over its figure, and says
        # nothing that the settle is waited exactly.
        waits = re.findall(r"mark_millis (>=|>) SWITCH_ON_SETTLE_MS", text)
        self.assertTrue(waits)
        self.assertEqual({">"}, set(waits))
        self.assertIn("and a little more: the firmware waits out its settle", section)
        self.assertIn("moving on only once more than the settle has passed", section)

    def test_each_thermal_time_is_the_arithmetic_of_the_sources_at_the_slowest_corner_and_each_held_figure_equals_its_source(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        section = " ".join(section_of("controller-io.md").split())
        params = "firmware/params/thermoblock.params"
        description = real_text(params)
        rows = {row["id"]: row for row in real_table("configuration")["rows"]}

        def declaration(name: str) -> tuple[float, float, str]:
            (found,) = re.findall(rf"(?m)^{re.escape(name)} = ([0-9.]+) ~ ([0-9.]+) @\w+ (.*)$", description)
            return float(found[0]), float(found[1]), found[2]

        def share(row: str) -> float:
            return float(rows[row]["value"].split()[0]) / 100

        # The stated errors the record holds are the plant description's own, each read from its declaration.
        for row, name in (("thermal-mass-stated-error", "brew.thermal_mass_j_per_k"),
                          ("thermal-mass-stated-error", "steam.thermal_mass_j_per_k"),
                          ("loss-stated-error", "brew.loss_w_per_k"), ("loss-stated-error", "steam.loss_w_per_k"),
                          ("pressure-time-constant-stated-error", "brew.pressure_time_constant_s")):
            self.assertAlmostEqual(declaration(name)[1], share(row), msg=(row, name))
        self.assertNotIn("element-hot-running-derate", rows)
        # The element's rated power is cited from its declaration, and its low fraction equals the declaration's account.
        for side, key in (("coffee", "brew"), ("steam", "steam")):
            self.assertEqual({"param": f"{params}|{key}.heater_power_w", "unit": "W"},
                             rows[f"{side}-element-rated-power"]["value"], side)
        supply_low = numbers_in(rows["declared-supply-span"]["value"])[0]
        _, _, coffee_account = declaration("brew.heater_power_w")
        (reference, derate, written) = re.search(
            r"low side is the low supply, \(([0-9]+)/([0-9]+)\)\^2 = [0-9.]+, times the roughly two percent an element gives "
            r"up as it runs hot, ([0-9.]+): ([0-9.]+)", coffee_account).group(2, 3, 4)
        self.assertEqual(supply_low, float(re.search(r"\(([0-9]+)/", coffee_account).group(1)))
        low_fraction = round((supply_low / float(reference)) ** 2 * float(derate), 3)
        self.assertEqual(float(written), low_fraction)
        self.assertAlmostEqual(low_fraction, share("coffee-element-power-low-fraction"))
        # The steam element's low end is the declared fraction below its value, which its account names against the
        # supply and hot-running low side.
        steam_value, steam_spread, steam_account = declaration("steam.heater_power_w")
        self.assertAlmostEqual(1 - steam_spread, share("steam-element-power-low-fraction"))
        self.assertIn(f"{1 - steam_spread:.2f} against {low_fraction}", steam_account)
        # The trip points the starts are taken at are the firmware's, cited, and the sensing errors likewise.
        trips = {"coffee": declared_number("firmware/src/control/control.h", r"#define CONTROL_PROTECTION_TRIP_C ([0-9.]+)f"),
                 "steam": declared_number("firmware/src/control/steam_control.h",
                                          r"#define STEAM_CONTROL_PROTECTION_TRIP_C ([0-9.]+)f")}
        errors = {"coffee": declared_number("firmware/src/control/control.c", r"#define CONTROL_SENSING_ERROR_C ([0-9.]+)f"),
                  "steam": declared_number("firmware/src/control/steam_control.c",
                                           r"#define STEAM_CONTROL_SENSING_ERROR_C ([0-9.]+)f")}
        self.assertEqual({"fw": "firmware/src/control/control.h|CONTROL_PROTECTION_TRIP_C", "unit": "K"},
                         rows["coffee-protection-trip"]["value"])
        self.assertEqual({"fw": "firmware/src/control/steam_control.h|STEAM_CONTROL_PROTECTION_TRIP_C", "unit": "K"},
                         rows["steam-protection-trip"]["value"])
        room = numbers_in(rows["room-temperature-lowest"]["value"])[0]
        for side, key, rated, fraction in (("coffee", "brew", declaration("brew.heater_power_w")[0], low_fraction),
                                           ("steam", "steam", steam_value, 1 - steam_spread)):
            power = rated * fraction
            mass, mass_error, _ = declaration(f"{key}.thermal_mass_j_per_k")
            loss, loss_error, _ = declaration(f"{key}.loss_w_per_k")
            energy = mass * (1 + mass_error) * errors[side]
            cold = energy / (power - loss * (1 + loss_error) * errors[side])
            from_trip = energy / (power - loss * (1 + loss_error) * (trips[side] - room + errors[side]))
            # The start at the trip point is the slower one, and the record names it and states the longer time.
            self.assertGreater(from_trip, cold, side)
            self.assertIn(f"{from_trip:.2f} s, the longer of {cold:.2f} s from a cold start at the room's low end and "
                          f"{from_trip:.2f} s from the casting at its protection's trip point", section, side)
            self.assertIn(f"{power:.1f} W (its rated power {rated:.0f} W times {fraction * 100:g} %)", section, side)
        (row,) = [row for row in self.rows() if row["id"] == "coffee-element-thermal"]
        self.assertIn("protection opens", " ".join(row["worst corner"].split()))
        self.assertIn("overshoot a commanded working temperature", " ".join(row["worst corner"].split()))

    def test_the_cycle_counts_the_record_holds_equal_the_firmware_symbols_they_are_read_from(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        source = "firmware/src/control/switch_on.c"
        rows = {row["id"]: row for row in real_table("configuration")["rows"]}
        self.assertEqual(declared_number(source, r"#define SWITCH_ON_READING_CYCLES ([0-9]+)u"),
                         rows["current-reading-window-cycles"]["count"])
        self.assertEqual(declared_number(source, r"#define SWITCH_ON_PULSE_CYCLES ([0-9]+)u"),
                         rows["heater-pulse-cycles"]["count"])
        text = real_text(source)
        self.assertIn("#define QUIET_EDGES (READING_EDGES + 1u)", text)
        self.assertEqual(1, rows["quiet-half-cycles-before-a-reading"]["count"])
        self.assertIn("SWITCH_ON_EDGES_PER_CYCLE 2u", text)
        self.assertEqual(2, rows["half-cycles-per-supply-cycle"]["count"])
        for name in ("load-power-settle", "coffee-sensing-error", "steam-sensing-error", "coffee-protection-trip",
                     "steam-protection-trip"):
            self.assertIn("fw", rows[name]["value"], name)
        for name in ("coffee-loss-estimate", "steam-loss-estimate", "pressure-time-constant-estimate",
                     "coffee-element-rated-power", "steam-element-rated-power"):
            self.assertIn("param", rows[name]["value"], name)

    def test_the_electrical_and_hydraulic_times_are_the_arithmetic_of_the_declared_operands(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        section = " ".join(section_of("controller-io.md").split())
        rows = {row["id"]: row for row in real_table("configuration")["rows"]}
        hertz = numbers_in(next(row["figure"] for row in real_table("channel-figures")["rows"]
                                if row["id"] == "mains-zero-cross-detection-update-rate-50-hz"))[0]
        # The electrical time: two whole reading windows of the firmware's own cycle count, at the nominal frequency.
        cycles = declared_number("firmware/src/control/switch_on.c", r"#define SWITCH_ON_READING_CYCLES ([0-9]+)u")
        self.assertEqual(2, rows["windows-to-first-whole-window"]["count"])
        total = rows["windows-to-first-whole-window"]["count"] * int(cycles)
        self.assertIn(f"{total} whole mains cycles", section)
        self.assertIn(f"that is {total / hertz:.2f} s", section)
        # The hydraulic time: the time constant at the top of its stated error, and one control step.
        (found,) = re.findall(r"(?m)^brew\.pressure_time_constant_s = ([0-9.]+) ~ ([0-9.]+) ", real_text("firmware/params/thermoblock.params"))
        step = declared_number("firmware/src/control/control.h", r"#define CONTROL_STEP_INTERVAL_MS ([0-9]+)u") / 1000
        constant = float(found[0]) * (1 + float(found[1]))
        self.assertIn(f"{constant + step:.2f} s: the pressure time constant at the top of its stated error", section)

    def test_each_thermal_row_states_the_estimate_and_that_the_plant_description_carries_no_lag(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        thermal = [row for row in self.rows() if row["channel kind"] == "thermal"]
        self.assertEqual({"coffee-element-thermal", "steam-element-thermal"}, {row["id"] for row in thermal})
        for row in thermal:
            words = " ".join(row["ambiguity"].split())
            self.assertIn("no sensor lag and no element lag", words, row["id"])
            self.assertIn("shortest the true time can be", words, row["id"])
            self.assertIn("DEL-BREW-PLANT-FIDELITY", words, row["id"])
            self.assertIn("estimate", words, row["id"])
            self.assertIn("read from {{fw|", row["effect"], row["id"])
            self.assertIn("the longer of", row["time in words"], row["id"])
            self.assertIn("room's high end only lowers the loss", row["worst corner"], row["id"])
        hydraulic = [row for row in self.rows() if row["channel kind"] == "hydraulic"]
        self.assertEqual(["coffee-pump-hydraulic"], [row["id"] for row in hydraulic])
        self.assertIn("DEC-FLOW-SENSED-UPSTREAM-OF-PUMP", hydraulic[0]["effect"])

    def test_the_table_is_indexed_rendered_and_read_by_the_check_and_a_changed_operand_regenerates_the_time(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        readme = real_text(f"{REAL_TABLES}/README.md")
        self.assertRegex(readme, r"(?m)^\| `confirmation-channels.yaml` \|.*\*What confirms each output\*")
        listed, report = generator.reads(REPOSITORY)
        self.assertEqual([], report["errors"])
        self.assertTrue(any(unit_reads.expand(entry, [CONFIRMATION]) for entry in listed))
        self.assertIn("firmware/src/control/switch_on.c", UNIT_READS["paths"])
        # Every firmware file a table cites is a declared read of this unit, so a change to it selects the unit.
        cited = set()
        for name in sorted(os.listdir(os.path.join(REPOSITORY, REAL_TABLES))):
            if name.endswith(".yaml"):
                cited.update(re.findall(r'\{fw: ?"?(firmware/[^|"}]+)', real_text(f"{REAL_TABLES}/{name}")))
        self.assertIn("firmware/src/control/steam_control.h", cited)
        for path in sorted(cited):
            self.assertTrue(any(path == entry or (entry.endswith("/") and path.startswith(entry)) for entry in UNIT_READS["paths"]), path)
        listed_text = "\n".join(listed)
        self.assertIn("firmware/src/control/switch_on.c", listed_text)
        # A changed operand reaches the rendered time: the share of its rated power an element delivers moves the heating times.
        with tempfile.TemporaryDirectory() as root:
            copy_record(root)
            self.assertEqual("pass", generator.run(root, write=False)["verdict"])
            configuration = os.path.join(root, f"{REAL_TABLES}/configuration.yaml")
            with open(configuration, encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            (fraction,) = [row for row in data["rows"] if row["id"] == "coffee-element-power-low-fraction"]
            self.assertEqual("86.4 %", fraction["value"])
            fraction["value"] = "50 %"
            with open(configuration, "w", encoding="utf-8") as handle:
                yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True, width=10**9)
            report = generator.run(root, write=False)
            self.assertEqual("fail", report["verdict"])
            self.assertIn(f"{MACHINE}/controller-io.md", {e["document"] for e in report["documents"] if e["status"] == "differs"})
            generator.run(root, write=True)
            with open(os.path.join(root, f"{MACHINE}/controller-io.md"), encoding="utf-8") as handle:
                regenerated = handle.read()
            self.assertNotEqual(section_of("controller-io.md"), regenerated[regenerated.index("## What confirms each output"):
                                                                          regenerated.index("## What depends on this enumeration")])
            self.assertEqual("pass", generator.run(root, write=False)["verdict"])

    def test_a_row_of_the_table_with_no_provenance_or_a_time_naming_no_figure_is_refused(self):
        # SOL-CONFIRMATION-CHANNEL-AND-TIME-ESTABLISHED-FOR-EVERY-OUTPUT-THAT-ACTS-ON-THE-PROCESS.C2: The time confirmation takes is stated for each channel at the worst of the declared supply, load and starting-temperature span
        with tempfile.TemporaryDirectory() as root:
            copy_record(root)
            table = os.path.join(root, CONFIRMATION)
            with open(table, encoding="utf-8") as handle:
                original = handle.read()
            data = yaml.safe_load(original)
            for edit, kind in ((lambda row: row.pop("provenance"), "table-provenance"),
                               (lambda row: row.__setitem__("time", "computed:no-such-figure"), "table-reference"),
                               (lambda row: row.pop("worst corner"), "table-column")):
                changed = yaml.safe_load(original)
                edit(changed["rows"][1])
                with open(table, "w", encoding="utf-8") as handle:
                    yaml.safe_dump(changed, handle, sort_keys=False, allow_unicode=True, width=10**9)
                report = generator.run(root, write=False)
                self.assertEqual("fail", report["verdict"], kind)
                self.assertIn(kind, {error["kind"] for error in report["errors"]}, kind)
            del data


if __name__ == "__main__":
    unittest.main()
