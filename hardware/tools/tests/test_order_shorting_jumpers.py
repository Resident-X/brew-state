#!/usr/bin/env python3
"""Declared shorting jumpers in the order's parts list, the placement step and the pre-order check's parts rule.

The synthetic parts drive the three callers of the one rule over made-up files; the real-record tests hold the two boards'
committed records to the same rule.
"""

from __future__ import annotations

import datetime
import io
import itertools
import json
import os
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import production_files  # noqa: E402
import board_parts_fixtures as parts_base  # noqa: E402
import production_files_fixtures as sets_base  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
MACHINE = os.path.join(REPO, "hardware", "sunbeam-em7000")
JUMPER_NUMBER = "C0005"
#: Header J1 is drawn and fitted by the assembler in the synthetic order; each entry here is one position of the record.
HEADER = ("J1", "C0004", {"fitted_by": "assembler"})
SHUNT = ("J1_JUMPER", JUMPER_NUMBER, {"jumper_on": "J1", "fitted_by": "assembler"})
BASE = [("U1", "C0001", {"fitted_by": "assembler"}), ("R1", "C0002", {"fitted_by": "assembler"}),
        ("C1", "C0003", {"fitted_by": "assembler"}), HEADER, ("X1", "C0002", {"fitted_by": "owner"}),
        ("M1", "none", {"fitted_by": "none"})]
COMMENTS = sets_base.COMMENTS + [(JUMPER_NUMBER, "shorting jumper"), ("C0006", "pin header 3 way")]


UNIT_READS = {
    "paths": [
        "hardware/proof/circuit-review-proof/circuit-review-proof.kicad_sch",
        "hardware/proof/gate-proof/gate-proof.kicad_sch",
        "hardware/proof/method-proof/method-proof.kicad_sch",
        "hardware/proof/record-keys-proof/record-keys-proof.kicad_sch",
        "hardware/proof/review-proof/review-proof.kicad_sch",
        "hardware/sunbeam-em7000/heater-wall-board/*",
        "hardware/sunbeam-em7000/main-board/*",
    ],
    "tools": [
        "git",
        "python",
    ],
}


class Order(sets_base.Synthetic):
    def setUp(self):
        super().setUp()
        self.schematic = os.path.join(self.work, "b.kicad_sch")
        self.catalogue = os.path.join(self.work, "catalogue-extract.yaml")
        sets_base.write(self.catalogue, sets_base.catalogue_text(COMMENTS))
        self.limits = os.path.join(self.work, "manufacturer-limits.yaml")
        sets_base.write(self.limits, sets_base.limits_text())
        self.symbols = [("U1", "tri", "C0001", ""), ("R1", "10k", "C0002", ""), ("C1", "100n", "C0003", ""),
                        ("J1", "hdr", "C0004", ""), ("X1", "10k", "C0002", ""), ("M1", "shield", "none", "")]

    def keep(self, *entries):
        sets_base.write(self.record, sets_base.record_text(list(entries)))

    def list(self, fmt="text", out="list"):
        sets_base.write(self.schematic, sets_base.schematic_text(self.symbols))
        folder = os.path.join(self.work, out)
        return sets_base.run(["parts-list", "--schematic", self.schematic, "--board", self.board, "--fitting", self.record,
                              "--catalogue", self.catalogue, "--out", folder, "--format", fmt,
                              "--limits", self.limits, "--unavailable", self.none_unavailable()]) + (folder,)

    def refused_by(self, runner, because, fmt):
        status, lines, folder = runner(fmt)
        self.assertEqual(status, 1, lines)
        self.assertFalse(os.path.exists(folder), "nothing is written")
        if fmt == "json":
            refused = json.loads("\n".join(lines))["refused"]
        else:
            self.assertEqual(lines[-1], "RESULT | REFUSED | nothing was written")
            refused = lines
        self.assertTrue(any(because in line for line in refused), (because, refused))


class TheOrdersParts(Order):
    """The parts list and the placement step over synthetic orders."""

    folders = itertools.count()

    def test_declared_jumpers_are_rows_of_the_full_list_only_sharing_a_row_by_number(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C1: Over a synthetic design with a header the schematic draws and a parts specification position declared as a shorting jumper on that header, fitted by the assembler and with no schematic symbol, the parts list writer succeeds. The full parts list holds a row for the jumper with its catalogue number, the one comment the catalogue extract holds for that number, and its designator, on one line with any other position of the same number. The surface-mount-only parts list holds no row for it, and the placement files hold no row for it. Out of scope: the jumper's footprint, and any position a header carries that is not declared as a shunt.
        self.keep(*BASE, SHUNT, ("J1_JUMPER_B", JUMPER_NUMBER, {"jumper_on": "J1", "fitted_by": "assembler"}),
                  ("J1_SHARE", "C0004", {"jumper_on": "J1", "fitted_by": "assembler"}))
        status, lines, folder = self.list(fmt="json")
        self.assertEqual(status, 0, lines)
        document = json.loads("\n".join(lines))
        full = {row[3]: row for row in document["sets"]["full"]}
        self.assertEqual(full[JUMPER_NUMBER][:3], ["shorting jumper", "J1_JUMPER, J1_JUMPER_B", ""],
                         "comment from the extract, designators in natural order, Footprint empty for a row of shunts only")
        self.assertEqual(full["C0004"][1], "J1, J1_SHARE", "a shunt of a number a drawn position carries joins its row")
        self.assertEqual(full["C0004"][2], "Lib:F", "the footprint is the drawn position's")
        self.assertNotIn(JUMPER_NUMBER, [row[3] for row in document["sets"]["smd"]])
        self.assertFalse(any("J1_" in row[1] for row in document["sets"]["smd"]))
        rows = sets_base.read_rows(os.path.join(folder, production_files.SET_FILES["parts"][0]))
        self.assertIn(["shorting jumper", "J1_JUMPER, J1_JUMPER_B", "", JUMPER_NUMBER], rows)
        smd = sets_base.read_rows(os.path.join(folder, production_files.SET_FILES["parts"][1]))
        self.assertNotIn(JUMPER_NUMBER, [row[3] for row in smd])

    def test_a_shunt_number_the_extract_holds_no_entry_for_is_refused_and_an_owner_fitted_shunt_is_in_no_list(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C1: Over a synthetic design with a header the schematic draws and a parts specification position declared as a shorting jumper on that header, fitted by the assembler and with no schematic symbol, the parts list writer succeeds. The full parts list holds a row for the jumper with its catalogue number, the one comment the catalogue extract holds for that number, and its designator, on one line with any other position of the same number. The surface-mount-only parts list holds no row for it, and the placement files hold no row for it. Out of scope: the jumper's footprint, and any position a header carries that is not declared as a shunt.
        self.keep(*BASE, ("J1_JUMPER", "C0099", {"jumper_on": "J1", "fitted_by": "assembler"}))
        self.refused_by(lambda fmt: self.list(fmt=fmt), "holds no entry for the catalogue number C0099", "text")
        self.keep(*BASE, ("J1_JUMPER", JUMPER_NUMBER, {"jumper_on": "J1", "fitted_by": "owner"}))
        status, lines, _ = self.list(fmt="json")
        self.assertEqual(status, 0, lines)
        self.assertNotIn(JUMPER_NUMBER, [row[3] for row in json.loads("\n".join(lines))["sets"]["full"]])

    def test_a_declared_jumper_has_no_placement_row_and_is_listed_omitted_in_text_and_json(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C1: Over a synthetic design with a header the schematic draws and a parts specification position declared as a shorting jumper on that header, fitted by the assembler and with no schematic symbol, the parts list writer succeeds. The full parts list holds a row for the jumper with its catalogue number, the one comment the catalogue extract holds for that number, and its designator, on one line with any other position of the same number. The surface-mount-only parts list holds no row for it, and the placement files hold no row for it. Out of scope: the jumper's footprint, and any position a header carries that is not declared as a shunt.
        self.keep(*BASE, SHUNT)
        for fmt in ("text", "json"):
            with self.subTest(fmt=fmt):
                status, lines, folder = self.place(record=self.record, out="p" + fmt, fmt=fmt)
                self.assertEqual(status, 0, lines)
                reason = "shorting jumper on J1, no placement row"
                if fmt == "json":
                    document = json.loads("\n".join(lines))
                    self.assertIn({"reference": "J1_JUMPER", "reason": reason}, document["omitted"])
                    self.assertNotIn("J1_JUMPER", [row[0] for rows in document["sets"].values() for row in rows])
                else:
                    self.assertIn(f"OMITTED | J1_JUMPER | {reason}", lines)
                for name in production_files.SET_FILES["placement"]:
                    self.assertNotIn("J1_JUMPER", [row[0] for row in sets_base.read_rows(os.path.join(folder, name))])

    def invalid_records(self):
        return (
            ("an assembler-fitted position with no symbol and no declaration",
             BASE + [("Z1", "C0005", {"fitted_by": "assembler"})], "Z1"),
            ("a declaration on a header the schematic does not draw",
             BASE + [("Z1", "C0005", {"jumper_on": "J9", "fitted_by": "assembler"})], "Z1"),
            ("a declaration on a listed assembler-fitted header the schematic does not draw",
             BASE + [("J9", "C0004", {"fitted_by": "assembler"}), ("Z1", "C0005", {"jumper_on": "J9", "fitted_by": "assembler"})], "Z1"),
            ("a declaration on an owner-fitted header",
             BASE + [("Z1", "C0005", {"jumper_on": "X1", "fitted_by": "assembler"})], "Z1"),
            ("a declaration on a header fitted by none",
             BASE + [("Z1", "C0005", {"jumper_on": "M1", "fitted_by": "assembler"})], "Z1"),
            ("a declaration on a header marked not fitted",
             [e for e in BASE if e[0] != "J1"] + [("J1", "C0004", {"fitted_by": "assembler", "fitted": "'no'"}),
                                                   ("Z1", "C0005", {"jumper_on": "J1", "fitted_by": "assembler"})], "Z1"),
            ("a declaration on a position the schematic draws",
             [e if e[0] != "R1" else ("R1", "C0002", {"fitted_by": "assembler", "jumper_on": "J1"}) for e in BASE], "R1"),
        )

    def test_each_unexplained_position_is_refused_by_the_parts_list_in_text_and_json_naming_it(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        for what, entries, named in self.invalid_records():
            for fmt in ("text", "json"):
                with self.subTest(what=what, fmt=fmt):
                    self.keep(*entries)
                    self.refused_by(lambda f: self.list(fmt=f, out=f"list-{next(self.folders)}"), named, fmt)

    def test_the_placement_step_refuses_the_same_records_and_names_the_export_when_nothing_explains_the_position(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        for what, entries, named in self.invalid_records():
            with self.subTest(what=what):
                self.keep(*entries)
                status, lines, folder = self.place(record=self.record, out=f"r{next(self.folders)}")
                self.assertEqual(status, 1, lines)
                self.assertTrue(any(line.startswith("REFUSED") and named in line for line in lines), lines)
                self.assertFalse(os.path.exists(folder))
        self.keep(*BASE, ("Z1", "C0005", {"fitted_by": "assembler"}))
        _, lines, _ = self.place(record=self.record, out="r2")
        self.assertTrue(any("Z1 is marked for the assembler but the position export lists no row for it" in line for line in lines), lines)

    def test_an_owner_fitted_or_not_fitted_position_with_no_symbol_is_judged_as_before(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.keep(*BASE, ("Z1", "C0005", {"fitted_by": "owner"}), ("Z2", "C0005", {"fitted": "'no'", "fitted_by": "assembler"}),
                  ("Z3", "none", {"fitted_by": "none"}))
        self.assertEqual(self.list()[0], 0)
        self.assertEqual(self.place(record=self.record)[0], 0)


class TheChecksParts(unittest.TestCase):
    """The pre-order check's parts rule over synthetic designs."""

    J1 = {"reference": "J1", "lcsc": "C300", "fitted_by": "assembler"}
    R1 = {"reference": "R1", "lcsc": "C100", "fitted_by": "assembler"}
    DRAWN = [("J1", "Conn:PIN", "PinHeader", "C300"), ("R1", "Device:R", "R_0603", "C100")]

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = self.scratch.name
        self.yaml = board_check.require_yaml()
        self.design = board_check.Design("hw/machine/board/board.kicad_pro")
        self.life = {}
        self.rebuild(self.positions())

    def put(self, path, text):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    def rebuild(self, positions, drawn=None, extract=None):
        self.put(self.design.project, "{}")
        self.put(self.design.layout, "")
        self.put(self.design.schematic, parts_base.sheet_file(
            *(parts_base.symbol(lib, ref, "v", fp, num) for ref, lib, fp, num in (drawn or self.DRAWN))))
        record = ["positions:"]
        for entry in positions:
            record.append("  - " + "\n    ".join(f"{k}: {v}" for k, v in entry.items()))
        self.put("hw/machine/parts-specification.yaml", "\n".join(record) + "\nsynthetic: true\n")
        self.put("hw/machine/catalogue-extract.yaml", self.extract(extract or {"C100": 500, "C300": 5, "C400": 5}))

    def extract(self, entries):
        text = ["source: a synthetic reading", "read_on: 2026-10-01", "max_age_days: 30", "entries:"]
        for number, stock in entries.items():
            text += [f"  - lcsc: {number}", "    library_class: basic", f"    stock: {stock}", "    unit_price: 0.01"]
            if self.life.get(number, "active") is not None:
                text += ["    lifecycle:", f"      status: {self.life.get(number, 'active')}", "      source: s",
                         "      read_on: 2026-09-30"]
        return "\n".join(text) + "\nsynthetic: true\n"

    def lines(self):
        files = [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                 for d, _, names in os.walk(self.root) for n in names]
        found = board_check.check_parts(self.yaml, self.root, self.design, board_check.Repository(self.root, files),
                                        parts_base.TODAY, True)
        return [v.line() for v in found]

    def positions(self, *more):
        return [self.J1, self.R1, *more]

    def test_a_valid_declaration_passes_and_a_header_may_carry_more_than_one(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.rebuild(self.positions({"reference": "J1_A", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "J1"},
                                    {"reference": "J1_B", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "J1"}))
        self.assertEqual(self.lines(), [])

    def test_each_unexplained_position_fails_as_parts_part_at_its_position_naming_the_design(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        cases = {
            "no declaration": {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler"},
            "header not drawn": {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "J9"},
            "header owner-fitted": {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "H2"},
            "header fitted by none": {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "H3"},
            "header not fitted": {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "H4"},
            "declared on a drawn position": {"reference": "R1", "lcsc": "C100", "fitted_by": "assembler", "jumper_on": "J1"},
        }
        headers = [{"reference": "H2", "lcsc": "C300", "fitted_by": "owner"},
                   {"reference": "H3", "lcsc": "none", "fitted_by": "none"},
                   {"reference": "H4", "lcsc": "C300", "fitted_by": "assembler", "fitted": "'no'"}]
        drawn = self.DRAWN + [("H2", "Conn:PIN", "PinHeader", "C300"), ("H3", "Conn:PIN", "PinHeader", "none"),
                              ("H4", "Conn:PIN", "PinHeader", "C300")]
        for what, entry in cases.items():
            with self.subTest(what=what):
                base = [self.J1, *headers] + ([] if entry["reference"] == "R1" else [self.R1])
                self.rebuild(base + [entry], drawn)
                found = [line for line in self.lines() if "parts_part" in line]
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith(
                    f"VIOLATION | {self.design.project} | parts_part | {entry['reference']} position | "), found)
                if "jumper_on" in entry:
                    self.assertIn(entry["jumper_on"], found[0])

    def test_a_declaration_on_a_listed_header_the_design_does_not_draw_fails(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.rebuild(self.positions({"reference": "H9", "lcsc": "C300", "fitted_by": "assembler", "jumper_on": "J1"},
                                    {"reference": "Z1", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "H9"}))
        found = [line for line in self.lines() if "parts_part | Z1 position" in line]
        self.assertEqual(len(found), 1, found)
        self.assertIn("H9", found[0])

    def test_a_position_with_no_symbol_fitted_by_the_owner_none_or_not_fitted_is_not_failed(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.rebuild(self.positions({"reference": "Z1", "lcsc": "C400", "fitted_by": "owner"},
                                    {"reference": "Z2", "lcsc": "none", "fitted_by": "none"},
                                    {"reference": "Z3", "lcsc": "C400", "fitted_by": "assembler", "fitted": "'no'"}))
        self.assertEqual(self.lines(), [])

    def test_a_declared_jumper_is_held_to_the_extracts_listing_stock_and_lifecycle(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        shunt = {"reference": "J1_J", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "J1"}
        self.rebuild(self.positions(shunt), extract={"C100": 500, "C300": 5})
        found = self.lines()
        self.assertTrue(any("parts_catalogue | J1_J lcsc" in line and "does not list" in line for line in found), found)
        self.rebuild(self.positions(shunt), extract={"C100": 500, "C300": 5, "C400": 0})
        found = self.lines()
        self.assertTrue(any("parts_catalogue | J1_J lcsc" in line and "no stock" in line for line in found), found)
        self.life = {"C400": "obsolete"}
        self.rebuild(self.positions(shunt))
        self.assertTrue(any("parts_lifecycle | J1_J lifecycle" in line for line in self.lines()))
        self.life = {"C400": None}
        self.rebuild(self.positions(shunt))
        self.assertTrue(any("parts_lifecycle | J1_J lifecycle" in line and "no lifecycle" in line for line in self.lines()))

    def test_an_owner_fitted_declared_jumper_is_not_held_to_the_extract(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.rebuild(self.positions({"reference": "J1_J", "lcsc": "C999", "fitted_by": "owner", "jumper_on": "J1"}))
        self.assertEqual(self.lines(), [])

    def test_the_record_reader_accepts_jumper_on_as_text_and_refuses_it_as_anything_else(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C2: Over synthetic designs, each of the following is refused by the parts list writer, in text and in JSON output, naming the position, and nothing is written: an assembler-fitted position with no schematic symbol and no jumper declaration; a jumper declaration on a header the schematic does not draw; a jumper declaration on a header fitted by the owner, fitted by none or marked not fitted; and a jumper declaration on a position the schematic draws. The placement step refuses the first of them as before. The pre-order check fails each of the same four records as parts_part, naming the rule, the design and the position, and fails a declared jumper fitted by the assembler whose catalogue number the extract does not list or shows with no stock, as it fails a placed part. Out of scope: a position fitted by the owner or marked not fitted that has no schematic symbol, which the records already treat as before.
        self.assertIn("jumper_on", board_check.POSITION_KEYS)
        self.rebuild(self.positions({"reference": "J1_J", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": "J1"}))
        self.assertEqual(self.lines(), [])
        self.rebuild(self.positions({"reference": "J1_J", "lcsc": "C400", "fitted_by": "assembler", "jumper_on": 5}))
        self.assertTrue(any("parts_record" in line and "jumper_on" in line for line in self.lines()))


class TheRealBoards(unittest.TestCase):
    """The two real boards' committed records."""

    def record(self, board):
        yaml = board_check.require_yaml()
        with open(os.path.join(MACHINE, board, "parts-specification.yaml"), encoding="utf-8") as handle:
            return board_check.strict_yaml(yaml, handle.read())["positions"]

    def write_lists(self, board, out):
        folder = os.path.join(MACHINE, board)
        none = os.path.join(out, "unavailable.yaml")
        with open(none, "w", encoding="utf-8") as handle:
            handle.write("source: test\nread_on: 2030-01-02\nunavailable: []\n")
        with open(os.path.join(folder, "catalogue-extract.yaml"), encoding="utf-8") as handle:
            read_on = board_check.require_yaml().safe_load(handle)["read_on"]
        stream = io.StringIO()
        # judged on the day the extract was read, so the committed records are checked as they stood and never by the calendar
        status = production_files.parts_list(
            os.path.join(folder, f"{board}.kicad_sch"), os.path.join(folder, f"{board}.kicad_pcb"),
            os.path.join(folder, "parts-specification.yaml"), os.path.join(folder, "catalogue-extract.yaml"),
            os.path.join(out, "list"), none, "json", stream,
            limits=os.path.join(folder, "manufacturer-limits.yaml"), today=read_on)
        self.assertEqual(status, 0, stream.getvalue())
        return os.path.join(out, "list")

    def test_every_jumper_line_of_the_main_board_declares_the_header_it_is_named_for(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C3: The committed parts specification and catalogue extract of each controller board write both parts lists without refusal, the main board's full list carrying each shorting jumper line of its record as a designator on the row of the jumper's catalogue number and its surface-mount list carrying none, the pre-order check's parts rule passes each board's committed records, and the ordering records test passes over both. Out of scope: the placement sets of the real boards, which need the position export and the assembler's fetched footprints and are written at the order; placing the order; and the assembler's own acceptance of the files.
        jumpers = [p for p in self.record("main-board") if p["reference"].endswith("_JUMPER")]
        self.assertEqual(len(jumpers), 11)
        for position in jumpers:
            with self.subTest(reference=position["reference"]):
                self.assertEqual(position.get("jumper_on"), position["reference"][:-len("_JUMPER")])
        self.assertFalse([p for p in self.record("heater-wall-board") if "jumper_on" in p])

    def test_the_main_boards_full_list_carries_every_jumper_on_its_number_row_and_the_smd_list_none(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C3: The committed parts specification and catalogue extract of each controller board write both parts lists without refusal, the main board's full list carrying each shorting jumper line of its record as a designator on the row of the jumper's catalogue number and its surface-mount list carrying none, the pre-order check's parts rule passes each board's committed records, and the ordering records test passes over both. Out of scope: the placement sets of the real boards, which need the position export and the assembler's fetched footprints and are written at the order; placing the order; and the assembler's own acceptance of the files.
        # A jumper the owner fits (fitted_by owner, as JP401_JUMPER is since finding M5) is in neither list.
        jumpers = {p["reference"] for p in self.record("main-board") if "jumper_on" in p and p.get("fitted_by") != "owner"}
        numbers = {p["lcsc"] for p in self.record("main-board") if p["reference"] in jumpers}
        self.assertEqual(len(numbers), 1)
        with tempfile.TemporaryDirectory() as out:
            folder = self.write_lists("main-board", out)
            full, smd = (sets_base.read_rows(os.path.join(folder, name))[1:] for name in production_files.SET_FILES["parts"])
        row = [r for r in full if r[3] in numbers]
        self.assertEqual(len(row), 1)
        listed = set(row[0][1].split(", "))
        self.assertTrue(jumpers <= listed, jumpers - listed)
        self.assertFalse(any(j in r[1].split(", ") for r in smd for j in jumpers))

    def test_the_heater_wall_list_writes_and_the_parts_rule_passes_each_board_but_for_the_extracts_age(self):
        # SOL-ORDER-PARTS-LIST-CARRIES-DECLARED-SHORTING-JUMPERS-AND-REFUSES-UNEXPLAINED-POSITIONS.C3: The committed parts specification and catalogue extract of each controller board write both parts lists without refusal, the main board's full list carrying each shorting jumper line of its record as a designator on the row of the jumper's catalogue number and its surface-mount list carrying none, the pre-order check's parts rule passes each board's committed records, and the ordering records test passes over both. Out of scope: the placement sets of the real boards, which need the position export and the assembler's fetched footprints and are written at the order; placing the order; and the assembler's own acceptance of the files.
        with tempfile.TemporaryDirectory() as out:
            self.write_lists("heater-wall-board", out)
        yaml = board_check.require_yaml()
        files = board_check.tracked_files("git", REPO)
        repository = board_check.Repository(REPO, files)
        designs, _, _ = board_check.discover(REPO, files)
        real = [d for d in designs if d.project.startswith("hardware/sunbeam-em7000/")]
        self.assertEqual(len(real), 2)
        for design in real:
            with self.subTest(design=design.project):
                found = board_check.check_parts(yaml, REPO, design, repository, datetime.date.today(), False)
                others = [v.line() for v in found
                          if "days before today" not in v.message and "days the extract allows" not in v.message]
                self.assertEqual(others, [])


if __name__ == "__main__":
    unittest.main()
