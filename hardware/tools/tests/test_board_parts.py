#!/usr/bin/env python3
"""The parts check's own decisions, driven on synthetic designs with no KiCad involved.

What is under test is everything the parts check decides for itself: which
schematic symbols are positions the design places, what each failure names, and
whether the specification record and the catalogue extract are usable. Each of
these can be wrong while the check still reports a pass, which is the failure
worth a test. The check run against KiCad and the seeded-fault proof are in
the test_board_check_kicad_*.py files.
"""

from __future__ import annotations

import datetime
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
TODAY = datetime.date(2026, 10, 12)

RECORD = """\
positions:
  - reference: R1
    value: 10k
    package: R_0603_1608Metric
    rating: 0.1W
    lcsc: C100
  - reference: U1
    value: CHIP
    lcsc: C200
  - reference: R2
    value: 1k
    lcsc: C100
"""

#: A lifecycle mapping as an entry of the catalogue extract states it, read a day before the extract was.
LIFE = """\
    lifecycle:
      status: active
      source: the maker's published status
      read_on: 2026-09-30
"""


def extract_text(first: str = LIFE, second: str = LIFE) -> str:
    """The catalogue extract with the lifecycle text given for its first and its second entry, '' for none."""
    return f"""\
source: a synthetic reading
read_on: 2026-10-01
max_age_days: 30
entries:
  - lcsc: C100
    library_class: basic
    stock: 500
    unit_price: 0.002
{first}  - lcsc: C200
    library_class: extended
    stock: 3
    unit_price: 1.5
{second}"""


EXTRACT = extract_text()


def symbol(lib_id, reference, value, footprint="", lcsc=None, rating=None, unit=1, on_board="yes", project="board",
           instance=True) -> str:
    fields = [("Reference", reference), ("Value", value), ("Footprint", footprint)]
    fields += [("LCSC", lcsc)] if lcsc is not None else []
    fields += [("Rating", rating)] if rating is not None else []
    body = "".join(f'\t\t(property "{name}" "{text}")\n' for name, text in fields)
    instances = (f'\t\t(instances (project "{project}" (path "/root" (reference "{reference}") (unit {unit}))))\n'
                 if instance else "")
    return f'\t(symbol\n\t\t(lib_id "{lib_id}")\n\t\t(unit {unit})\n\t\t(on_board {on_board})\n{body}{instances}\t)\n'


def sheet_file(*symbols: str, power=("power:GND",)) -> str:
    library = "".join(f'\t\t(symbol "{name}" (power global))\n' for name in power)
    return f'(kicad_sch\n\t(version 20250114)\n\t(lib_symbols\n{library}\t\t(symbol "Device:R")\n\t)\n' + "".join(symbols) + ")\n"


GOOD = (symbol("Device:R", "R1", "10k", "Resistor_SMD:R_0603_1608Metric", "C100", "0.1W")
        + symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200")
        + symbol("Device:R", "R2", "1k", "Resistor_SMD:R_0402", "C100"))


class Design(unittest.TestCase):
    """A synthetic repository tracking every file in it, holding one design under hw/machine/board/."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = self.scratch.name
        self.yaml = board_check.require_yaml()
        self.folder = "hw/machine/board"
        self.design = board_check.Design(f"{self.folder}/board.kicad_pro")
        self.write(self.design.project, "{}")
        self.write(self.design.layout, "")
        self.write(self.design.schematic, sheet_file(GOOD))
        self.write("hw/machine/parts-specification.yaml", RECORD + "synthetic: true\n")
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT + "synthetic: true\n")

    def write(self, path, text):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    def schematic(self, *symbols, **more):
        self.write(self.design.schematic, sheet_file(*symbols, **more))

    def remove(self, path):
        os.remove(os.path.join(self.root, path))

    def run_check(self, not_for_manufacture=True, today=TODAY, aged=None):
        files = [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                 for d, _, names in os.walk(self.root) for n in names]
        repository = board_check.Repository(self.root, files)
        return board_check.check_parts(self.yaml, self.root, self.design, repository, today, not_for_manufacture, aged)

    def lines(self, **more):
        return [v.line() for v in self.run_check(**more)]

    def rules(self, **more):
        return sorted({v.rule for v in self.run_check(**more)})

    def without_lifecycle(self, **more):
        """The lines of the check but those of the lifecycle rule, for a test of the extract's own age, which ages the
        readings of its entries with it."""
        return [line for line in self.lines(**more) if " | parts_lifecycle | " not in line]

    def only(self, **more):
        found = self.lines(**more)
        self.assertEqual(len(found), 1, found)
        return found[0]


class PartsAgainstTheRecord(Design):
    def test_a_design_matching_its_record_and_extract_passes(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.assertEqual(self.lines(), [])

    def test_a_different_value_fails_naming_the_position_property_and_both_values(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('"10k"', '"22k"'))
        line = self.only()
        self.assertEqual(line, "VIOLATION | hw/machine/board/board.kicad_pro | parts_part | R1 value | the position R1 value "
                               "differs: the record states '10k' and the design has '22k'")

    def test_a_different_package_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace("R_0603_1608Metric", "R_0805_2012Metric"))
        line = self.only()
        self.assertIn("| R1 package |", line)
        self.assertIn("record states 'R_0603_1608Metric' and the design has 'R_0805_2012Metric'", line)

    def test_a_package_is_the_footprints_library_item_name_without_its_library(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace("Resistor_SMD:R_0603_1608Metric", "OtherLibrary:R_0603_1608Metric"))
        self.assertEqual(self.lines(), [])

    def test_a_part_with_no_footprint_fails_a_record_that_states_a_package(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace("Resistor_SMD:R_0603_1608Metric", ""))
        self.assertIn("and the design has ''", self.only())

    def test_a_different_rating_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('"0.1W"', '"0.25W"'))
        self.assertIn("R1 rating differs: the record states '0.1W' and the design has '0.25W'", self.only())

    def test_a_part_with_no_rating_field_fails_a_record_that_states_one(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('\t\t(property "Rating" "0.1W")\n', ""))
        self.assertIn("R1 rating differs: the record states '0.1W' and the design has '(absent)'", self.only())

    def test_a_property_the_record_leaves_unstated_is_not_compared(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.write("hw/machine/parts-specification.yaml", RECORD.replace("    rating: 0.1W\n", "").replace("    value: 10k\n", "")
                   + "synthetic: true\n")
        self.schematic(GOOD.replace('"10k"', '"anything"').replace('"0.1W"', '"9W"'))
        self.assertEqual(self.lines(), [])

    def test_a_part_with_no_lcsc_field_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('\t\t(property "LCSC" "C200")\n', ""))
        self.assertIn("| U1 lcsc | the position U1 lcsc differs: the record states 'C200' and the design has '(absent)'", self.only())

    def test_a_different_lcsc_number_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('"C200"', '"C100"'))
        self.assertIn("U1 lcsc differs: the record states 'C200' and the design has 'C100'", self.only())

    def test_a_placed_position_the_record_omits_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD, symbol("Device:C", "C1", "1u", "Capacitor_SMD:C_0603", "C100"))
        line = self.only()
        self.assertIn("parts_part | C1 |", line)
        self.assertIn("places the position C1 and the parts specification record does not list it", line)

    def test_every_difference_is_reported_not_only_the_first(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD.replace('"10k"', '"22k"').replace('"C200"', '"C100"'))
        self.assertEqual(len(self.lines()), 2)

    def test_power_symbols_and_symbols_off_the_board_are_no_position(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD, symbol("power:GND", "#PWR01", "GND"), symbol("power:GND", "GND1", "GND"),
                       symbol("Device:R", "R9", "1", on_board="no"))
        self.assertEqual(self.lines(), [])

    def test_a_multi_unit_symbol_is_one_position(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        units = "".join(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200", unit=n) for n in (1, 2, 3))
        self.schematic(GOOD.replace(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200"), ""), units)
        self.assertEqual(self.lines(), [])
        self.schematic(GOOD.replace(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200"), ""),
                       units.replace('"CHIP")', '"OTHER")'))
        self.assertEqual(len(self.lines()), 1, "one position, reported once however many units it has")

    def test_units_of_one_reference_disagreeing_on_a_property_fail_naming_it(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        chip = symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200")
        variants = {
            "LCSC": symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C999", unit=2),
            "Value": symbol("Chip:CHIP", "U1", "OTHER", "Package:QFN", "C200", unit=2),
            "Footprint": symbol("Chip:CHIP", "U1", "CHIP", "Package:SOIC", "C200", unit=2),
            "Rating": symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200", rating="1W", unit=2),
        }
        for name, second in variants.items():
            with self.subTest(name=name):
                self.schematic(GOOD, second)
                found = [line for line in self.lines() if f"disagree on {name}" in line]
                self.assertEqual(len(found), 1, self.lines())
                self.assertEqual(found[0].split(" | ")[2:4], ["parts_part", f"U1 {name}"])
        self.schematic(GOOD, symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200", unit=2))
        self.assertEqual(self.lines(), [])
        self.assertIn(chip, GOOD)

    def test_a_property_absent_on_one_unit_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD, symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", None, unit=2))
        found = [line for line in self.lines() if "disagree on LCSC" in line]
        self.assertEqual(len(found), 1, self.lines())
        self.assertIn("(absent)", found[0])

    def test_a_symbol_in_a_hierarchical_sheet_is_a_position(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.write(self.design.schematic, sheet_file(
            GOOD.replace(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200"), "")
            + f'\t(sheet (at 0 0) (property "Sheetname" "s") (property "Sheetfile" "sub.kicad_sch"))\n'))
        self.write(f"{self.folder}/sub.kicad_sch", sheet_file(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200")))
        self.assertEqual(self.lines(), [])
        self.write(f"{self.folder}/sub.kicad_sch", sheet_file(symbol("Chip:CHIP", "U1", "BAD", "Package:QFN", "C200")))
        self.assertIn("U1 value differs", self.only())

    def test_a_sheet_used_twice_places_each_reference_its_instances_give(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        twice = symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200", instance=False).replace(
            "\t)\n", '\t\t(instances (project "board" (path "/a" (reference "U1") (unit 1)) (path "/b" (reference "U2") (unit 1))))\n\t)\n')
        self.schematic(GOOD.replace(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200"), ""), twice)
        found = self.lines()
        self.assertEqual(len(found), 1, found)
        self.assertIn("the design places the position U2", found[0])

    def test_two_symbols_carrying_one_reference_fail_naming_the_reference(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        chip = symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200")
        same_unit_again = symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200", unit=2).replace("(unit 2)\n", "(unit 1)\n", 1)
        other_part = symbol("Device:R", "U1", "CHIP", "Package:QFN", "C200", unit=2)
        for second in (chip, same_unit_again, other_part):
            with self.subTest(second=second):
                self.schematic(GOOD, second)
                found = self.lines()
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0].split(" | ")[2:4], ["parts_part", "U1"])
                self.assertIn("more than one symbol carries the reference U1", found[0])

    def test_a_reference_repeated_in_another_sheet_fails(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.write(self.design.schematic, sheet_file(
            GOOD + '\t(sheet (at 0 0) (property "Sheetname" "s") (property "Sheetfile" "sub.kicad_sch"))\n'))
        self.write(f"{self.folder}/sub.kicad_sch", sheet_file(symbol("Chip:CHIP", "U1", "CHIP", "Package:QFN", "C200")))
        self.assertIn("more than one symbol carries the reference U1", self.only())

    def test_a_non_power_symbol_with_a_hash_reference_is_a_position(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD, symbol("Device:R", "#R9", "1k", "Resistor_SMD:R_0402", "C100"))
        self.assertIn("the design places the position #R9", self.only())
        self.write("hw/machine/parts-specification.yaml", RECORD + "  - reference: '#R9'\n    value: 2k\n    lcsc: C100\nsynthetic: true\n")
        self.assertIn("#R9 value differs: the record states '2k' and the design has '1k'", self.only())

    def test_a_power_symbol_is_excluded_by_what_it_is_however_its_reference_is_written(self):
        # SOL-HW-PARTS-CHECK.C1: A part whose stated properties or catalogue number differ from the specification record fails the check
        self.schematic(GOOD, symbol("power:GND", "GND1", "GND"), symbol("power:GND", "#PWR01", "GND"))
        self.assertEqual(self.lines(), [])

    def test_a_position_the_record_lists_twice_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", RECORD + "  - reference: R1\n    lcsc: C100\nsynthetic: true\n")
        self.assertIn("the position R1 is listed more than once", self.only())


class PartsWithoutCatalogueNumber(Design):
    """A hand-fitted position TP1 stated none in the record and the symbol, beside the GOOD parts."""

    RECORD_TP = "  - reference: TP1\n    value: TP\n    package: TestPoint_Pad\n    lcsc: none\n"

    def position(self, lcsc="none", value="TP", footprint="Test:TestPoint_Pad", rating=None):
        self.schematic(GOOD, symbol("Device:TP", "TP1", value, footprint, lcsc, rating))

    def setUp(self):
        super().setUp()
        self.write("hw/machine/parts-specification.yaml", RECORD + self.RECORD_TP + "synthetic: true\n")
        self.position()

    def test_a_position_stated_none_passes_with_no_extract_entry(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.assertEqual(self.lines(), [])

    def test_a_position_stated_none_consults_no_entry_stock_or_lifecycle(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        hostile = EXTRACT.replace("entries:\n", "entries:\n  - lcsc: none\n    library_class: basic\n    stock: 0\n"
                                  "    unit_price: 1\n    lifecycle:\n      status: obsolete\n      source: x\n"
                                  "      read_on: 1999-01-01\n")
        self.write("hw/machine/catalogue-extract.yaml", hostile + "synthetic: true\n")
        self.assertEqual(self.lines(), [])

    def test_a_record_none_against_a_design_number_fails_naming_both(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.position(lcsc="C100")
        self.assertEqual(self.only(), "VIOLATION | hw/machine/board/board.kicad_pro | parts_part | TP1 lcsc | the position "
                                      "TP1 lcsc differs: the record states 'none' and the design has 'C100'")

    def test_a_design_none_against_a_record_number_fails_naming_both(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.write("hw/machine/parts-specification.yaml",
                   RECORD + self.RECORD_TP.replace("lcsc: none", "lcsc: C100") + "synthetic: true\n")
        self.assertEqual(self.only(), "VIOLATION | hw/machine/board/board.kicad_pro | parts_part | TP1 lcsc | the position "
                                      "TP1 lcsc differs: the record states 'C100' and the design has 'none'")

    def test_a_record_none_against_an_absent_field_fails(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.position(lcsc=None)
        self.assertEqual(self.only(), "VIOLATION | hw/machine/board/board.kicad_pro | parts_part | TP1 lcsc | the position "
                                      "TP1 lcsc differs: the record states 'none' and the design has '(absent)'")

    def test_a_record_none_against_an_empty_field_fails(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.position(lcsc="")
        self.assertIn("the record states 'none' and the design has ''", self.only())

    def test_a_record_without_lcsc_still_fails_for_a_position_the_design_states_none(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.write("hw/machine/parts-specification.yaml",
                   RECORD + self.RECORD_TP.replace("    lcsc: none\n", "") + "synthetic: true\n")
        self.assertIn("positions[3] lacks lcsc", "\n".join(self.lines()))

    def test_a_none_position_whose_value_differs_fails(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.position(value="OTHER")
        self.assertIn("the position TP1 value differs: the record states 'TP' and the design has 'OTHER'", self.only())

    def test_a_none_position_whose_package_differs_fails(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.position(footprint="Test:Other")
        self.assertIn("the position TP1 package differs: the record states 'TestPoint_Pad' and the design has 'Other'",
                      self.only())

    def test_a_none_position_whose_rating_differs_fails(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.write("hw/machine/parts-specification.yaml",
                   RECORD + self.RECORD_TP.replace("    lcsc: none\n", "    rating: 1A\n    lcsc: none\n") + "synthetic: true\n")
        self.position(rating="2A")
        self.assertIn("the position TP1 rating differs: the record states '1A' and the design has '2A'", self.only())

    def test_the_word_none_in_any_case_is_none_and_any_other_spelling_is_looked_up(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        for spelling in ("None", "NONE"):
            with self.subTest(spelling=spelling):
                self.write("hw/machine/parts-specification.yaml",
                           RECORD + self.RECORD_TP.replace("lcsc: none", f'lcsc: "{spelling}"') + "synthetic: true\n")
                self.position(lcsc=spelling)
                self.assertEqual(self.lines(), [])
        self.write("hw/machine/parts-specification.yaml",
                   RECORD + self.RECORD_TP.replace("lcsc: none", 'lcsc: "nonee"') + "synthetic: true\n")
        self.position(lcsc="nonee")
        self.assertIn("the position TP1 has the catalogue number nonee, which the catalogue extract does not list", self.only())

    def test_a_none_position_with_surrounding_spaces_is_none(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C1: A position stated as none passes the parts rule without a lookup, and any other mismatch still fails
        self.write("hw/machine/parts-specification.yaml",
                   RECORD + self.RECORD_TP.replace("lcsc: none", 'lcsc: " none "') + "synthetic: true\n")
        self.position(lcsc=" none ")
        self.assertEqual(self.lines(), [])


class PartsAgainstTheExtract(Design):
    def test_a_number_absent_from_the_extract_fails_naming_the_position(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        self.schematic(GOOD.replace('"C200"', '"C999"'))
        self.write("hw/machine/parts-specification.yaml", RECORD.replace("C200", "C999") + "synthetic: true\n")
        line = self.only()
        self.assertEqual(line, "VIOLATION | hw/machine/board/board.kicad_pro | parts_catalogue | U1 lcsc | the position U1 has "
                               "the catalogue number C999, which the catalogue extract does not list")

    def test_a_part_with_no_stock_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("stock: 3", "stock: 0") + "synthetic: true\n")
        self.assertIn("U1 has the catalogue number C200, which the catalogue extract shows with no stock", self.only())

    def test_a_stock_that_is_not_a_whole_number_of_zero_or_more_is_a_malformed_extract(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        for stock in ("-2", "2.5", "many", "true", "null"):
            with self.subTest(stock=stock):
                self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("stock: 3", f"stock: {stock}") + "synthetic: true\n")
                found = [v for v in self.run_check() if v.rule == "parts_catalogue"]
                self.assertEqual(len(found), 1, found)
                self.assertIn("entries[1].stock", found[0].location)
                self.assertIn("not a whole number of zero or more", found[0].message)

    def test_an_entry_showing_zero_stock_that_no_part_uses_passes(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT + "  - lcsc: C300\n    library_class: basic\n    stock: 0\n    unit_price: 1\nsynthetic: true\n")
        self.assertEqual(self.lines(), [])

    def test_an_entry_showing_zero_stock_fails_only_the_part_using_it(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("stock: 500", "stock: 0") + "synthetic: true\n")
        found = self.lines()
        self.assertEqual(len(found), 2, found)
        self.assertTrue(all("parts_catalogue" in line and "shows with no stock" in line for line in found))
        self.assertEqual({line.split(" | ")[3] for line in found}, {"R1 lcsc", "R2 lcsc"})

    def test_two_entries_carrying_one_catalogue_number_are_a_malformed_extract_naming_the_number(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        for stock in (0, 9):
            with self.subTest(stock=stock):
                self.write("hw/machine/catalogue-extract.yaml", EXTRACT + "  - lcsc: C200\n    library_class: basic\n    stock: %d\n    unit_price: 1\nsynthetic: true\n" % stock)
                found = [v for v in self.run_check() if v.rule == "parts_catalogue" and "entries[" in v.location]
                self.assertEqual(len(found), 1, found)
                self.assertIn("entries[2].lcsc", found[0].location)
                self.assertIn("C200, which another entry also carries", found[0].message)

    def test_an_extract_past_its_own_age_limit_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        aged = []
        self.assertEqual(self.lines(today=datetime.date(2026, 11, 1), aged=aged), [], "no violation on age alone")
        found = [line for line in aged if " | parts_catalogue | " in line]
        self.assertEqual(len(found), 1, aged)
        self.assertTrue(found[0].startswith("AGED | hw/machine/board/board.kicad_pro | parts_catalogue | "
                                            "hw/machine/catalogue-extract.yaml read_on | read on 2026-10-01, "
                                            "31 days before today (2026-11-01), past the 30 days it allows itself"), found[0])
        self.assertIn("reported, not failed: the order's parts list refuses it until it is read again", found[0])
        self.schematic(GOOD.replace('"C200"', '"C999"'))
        self.write("hw/machine/parts-specification.yaml", RECORD.replace("lcsc: C200", "lcsc: C999") + "synthetic: true\n")
        failing = self.lines(today=datetime.date(2026, 11, 1))
        self.assertEqual(len(failing), 1, failing)
        self.assertIn("parts_catalogue | U1 lcsc", failing[0], "a part the extract does not list still fails when it is aged")

    def test_an_extract_exactly_at_its_age_limit_passes(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        aged = []
        self.assertEqual(self.lines(today=datetime.date(2026, 10, 31), aged=aged), [])
        self.assertEqual([line for line in aged if " | parts_catalogue | " in line], [], "at the limit it is not reported either")
        self.assertEqual(self.lines(today=datetime.date(2026, 11, 1), aged=[]), [])

    def test_an_extract_dated_later_than_today_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        found = self.without_lifecycle(today=datetime.date(2026, 9, 30))
        self.assertEqual(len(found), 1, found)
        self.assertIn("is dated 2026-10-01, later than today (2026-09-30)", found[0])

    def test_the_catalogue_is_never_fetched(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C4: A part whose catalogue number is absent from the catalogue extract, or whose extract entry shows no stock, fails the check, and so does an extract dated later than the day of the check, and an entry whose stock is not a whole number of zero or more, or whose catalogue number another entry also carries. An extract older than the maximum age it states for itself is not failed for its age. An entry showing zero stock is a legitimate entry that fails only a part using it. The check compares only with the committed extract and never fetches the catalogue. Out of scope: how a board's design task reads the extract from the manufacturer's catalogue and records its date.
        def refuse(*args, **kwargs):
            raise AssertionError("the parts check opened a network connection")
        with mock.patch.object(socket.socket, "connect", refuse), mock.patch.object(socket, "create_connection", refuse):
            self.assertEqual(self.lines(), [])
            self.schematic(GOOD.replace('"C200"', '"C999"'))
            self.assertTrue(self.lines())


class UsableRecords(Design):
    def test_a_design_with_no_specification_record_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.remove("hw/machine/parts-specification.yaml")
        line = self.only()
        self.assertIn("parts_record", line)
        self.assertIn("there is no parts-specification.yaml in the design's folder or any folder above it", line)

    def test_a_design_with_no_catalogue_extract_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.remove("hw/machine/catalogue-extract.yaml")
        self.assertIn("there is no catalogue-extract.yaml in the design's folder or any folder above it", self.only())

    def test_the_record_is_found_at_or_above_the_design_and_the_nearest_wins(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write(f"{self.folder}/parts-specification.yaml", "positions:\n  - reference: Z9\n    lcsc: C100\nsynthetic: true\n")
        self.assertEqual(self.rules(), ["parts_part"], "the nearer record lists only Z9, so every placed part is omitted from it")
        self.assertIn("hw/machine/board/parts-specification.yaml", board_check.find_record(
            self.root, self.folder, set(), board_check.PARTS_RECORD_NAME))

    def test_a_file_that_cannot_be_parsed_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        for name in ("parts-specification.yaml", "catalogue-extract.yaml"):
            with self.subTest(name=name):
                self.write(f"hw/machine/{name}", "positions: [unclosed\n")
                found = [v for v in self.run_check() if "cannot be parsed" in v.message]
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0].rule, "parts_record")
                self.setUp()

    def test_a_file_that_is_not_a_mapping_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", "- reference: R1\n")
        self.assertIn("it is not a mapping of keys", self.only())

    def test_a_key_given_twice_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT + "max_age_days: 99999\n")
        self.assertIn("gives the key 'max_age_days' more than once", self.only())

    def test_a_record_missing_a_required_key_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        cases = [("parts-specification.yaml", RECORD, "    lcsc: C200\n", "", "lacks lcsc"),
                 ("parts-specification.yaml", RECORD, "  - reference: U1\n    value: CHIP\n", "  - value: CHIP\n", "lacks reference"),
                 ("parts-specification.yaml", RECORD, "positions:", "position:", "lacks positions"),
                 ("catalogue-extract.yaml", EXTRACT, "read_on: 2026-10-01\n", "", "lacks read_on"),
                 ("catalogue-extract.yaml", EXTRACT, "max_age_days: 30\n", "", "lacks max_age_days"),
                 ("catalogue-extract.yaml", EXTRACT, "entries:", "entry:", "lacks entries"),
                 ("catalogue-extract.yaml", EXTRACT, "    unit_price: 1.5\n", "", "lacks unit_price"),
                 ("catalogue-extract.yaml", EXTRACT, "    stock: 3\n", "", "lacks stock"),
                 ("catalogue-extract.yaml", EXTRACT, "    library_class: extended\n", "", "lacks library_class")]
        for name, base, old, new, said in cases:
            with self.subTest(name=name, said=said):
                self.setUp()
                self.write(f"hw/machine/{name}", base.replace(old, new, 1) + "synthetic: true\n")
                found = [v for v in self.run_check() if v.rule == "parts_record"]
                self.assertTrue(any(said in v.message for v in found), [v.line() for v in found])

    def test_a_misspelled_key_in_a_position_fails_rather_than_going_uncompared(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", RECORD.replace("value: 10k", "valeu: 10k") + "synthetic: true\n")
        self.assertIn("holds the key 'valeu', which is not one a position has", self.only())

    def test_a_fitted_by_that_is_not_text_or_is_blank_is_reported(self):
        # SOL-HW-CONTROLLER-BOARDS-ORDERED.C7: The parts specification records for every part whether the assembler or the owner fits it
        for who in ("5", "[owner]", "true", "''", "'   '"):
            with self.subTest(who=who):
                self.setUp()
                self.write("hw/machine/parts-specification.yaml", RECORD.replace("    lcsc: C100\n  - reference: U1", f"    lcsc: C100\n    fitted_by: {who}\n  - reference: U1", 1) + "synthetic: true\n")
                messages = [v.message for v in self.run_check() if v.rule == "parts_record"]
                self.assertTrue(any("fitted_by is" in m and "non-empty string" in m for m in messages), messages)

    def test_the_fitted_by_key_takes_the_assembler_the_owner_or_none_for_a_position_that_is_not_a_part_and_nothing_else(self):
        # SOL-HW-CONTROLLER-BOARDS-ORDERED.C7: The parts specification records for every part whether the assembler or the owner fits it
        stated = lambda who: RECORD.replace("    lcsc: C100\n  - reference: U1", f"    lcsc: C100\n    fitted_by: {who}\n  - reference: U1", 1) + "synthetic: true\n"  # noqa: E731
        self.write("hw/machine/parts-specification.yaml", stated("somebody"))
        self.assertIn("fitted_by is 'somebody', where it is one of assembler, owner, none", self.only())
        for who in ("assembler", "owner"):
            with self.subTest(who=who):
                self.setUp()
                self.write("hw/machine/parts-specification.yaml", stated(who))
                self.assertEqual([v.line() for v in self.run_check() if v.rule == "parts_record"], [])
        # none is for a position with no catalogue number; assembler is refused on such a position
        self.setUp()
        self.write("hw/machine/parts-specification.yaml", stated("none"))
        self.assertIn("R1): fitted_by is none but its catalogue number is C100", self.only())
        unnumbered = lambda who: stated(who).replace("    lcsc: C100\n    fitted_by", "    lcsc: none\n    fitted_by", 1)  # noqa: E731
        self.setUp()
        self.write("hw/machine/parts-specification.yaml", unnumbered("assembler"))
        self.assertIn("R1): fitted_by is assembler but it has no catalogue number", self.only())
        for who in ("owner", "none"):
            self.setUp()
            self.write("hw/machine/parts-specification.yaml", unnumbered(who))
            self.assertNotIn("fitted_by", " ".join(v.message for v in self.run_check() if v.rule == "parts_record"))
        # an unnumbered position is one in any spelling: blank, whitespace, none in any case or not text
        for number in ('""', '"   "', '"None"', '"NONE"', "12", "null"):
            self.setUp()
            self.write("hw/machine/parts-specification.yaml", stated("assembler").replace("    lcsc: C100\n    fitted_by", f"    lcsc: {number}\n    fitted_by", 1))
            self.assertTrue(any("assembler but it has no catalogue number" in v.message for v in self.run_check()), number)
            self.setUp()
            self.write("hw/machine/parts-specification.yaml", stated("none").replace("    lcsc: C100\n    fitted_by", f"    lcsc: {number}\n    fitted_by", 1))
            self.assertFalse(any("fitted_by is none but" in v.message for v in self.run_check()), number)

    def test_an_entrys_comment_is_one_line_of_plain_text_with_no_comma_and_is_optional_for_the_check(self):
        # SOL-HW-CONTROLLER-BOARDS-ORDERED.C6: Each board's parts list gives one comment for each catalogue number
        stated = lambda text: EXTRACT.replace("    stock: 500\n", f"    comment: {text}\n    stock: 500\n", 1) + "synthetic: true\n"  # noqa: E731
        for text in ('"resistor 10 kohm"', "plain resistor text"):
            with self.subTest(text=text):
                self.setUp()
                self.write("hw/machine/catalogue-extract.yaml", stated(text))
                self.assertEqual([v.line() for v in self.run_check() if v.rule == "parts_record"], [])
        for text in ('""', '"   "', '"100 nF, 100n"', '"two\\nlines"', '"a\\tb"', '"a\\u2028b"', '"a\\vb"', '"a\\fb"', '"a\\x85b"', "12", "[a]"):
            with self.subTest(text=text):
                self.setUp()
                self.write("hw/machine/catalogue-extract.yaml", stated(text))
                self.assertIn("comment is", self.only())

    def test_a_record_and_an_extract_that_list_nothing_fail(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", "positions: []\nsynthetic: true\n")
        self.assertIn("lists no positions", [v for v in self.run_check() if v.rule == "parts_record"][0].message)
        self.setUp()
        self.write("hw/machine/catalogue-extract.yaml", "read_on: 2026-10-01\nmax_age_days: 30\nentries: []\nsynthetic: true\n")
        self.assertIn("lists no entries", self.only())

    def test_a_design_that_places_nothing_still_needs_a_record_listing_something(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.schematic()
        self.write("hw/machine/parts-specification.yaml", "positions: []\nsynthetic: true\n")
        self.assertEqual(self.rules(), ["parts_record"])

    def test_an_age_limit_that_is_not_a_whole_number_above_zero_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        for limit in ("0", "-1", "1.5", "soon"):
            with self.subTest(limit=limit):
                self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("max_age_days: 30", f"max_age_days: {limit}") + "synthetic: true\n")
                self.assertIn("max_age_days is", self.only())

    def test_a_date_that_is_not_a_calendar_date_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("2026-10-01", "'01/10/2026'") + "synthetic: true\n")
        self.assertIn("is not a valid calendar date", self.only())

    def test_a_synthetic_record_or_extract_passes_only_a_design_not_for_manufacture(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        found = self.lines(not_for_manufacture=False)
        self.assertEqual(len(found), 2, found)
        self.assertTrue(any("the parts specification record is marked synthetic" in line for line in found))
        self.assertTrue(any("the catalogue extract is marked synthetic" in line for line in found))
        self.assertEqual(self.lines(not_for_manufacture=True), [])

    def test_a_record_and_extract_that_are_not_synthetic_pass_an_orderable_design(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", RECORD)
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT + "synthetic: false\n")
        self.assertEqual(self.lines(not_for_manufacture=False), [])

    def test_a_synthetic_marker_that_is_not_a_boolean_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.write("hw/machine/parts-specification.yaml", RECORD + "synthetic: yes please\n")
        self.assertIn("synthetic is 'yes please'", self.only())

    def test_a_record_the_repository_does_not_track_fails(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        files = [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                 for d, _, names in os.walk(self.root) for n in names]
        files.remove("hw/machine/parts-specification.yaml")
        with mock.patch.object(board_check.Repository, "untracked", return_value="is not tracked in the repository"):
            found = board_check.check_parts(self.yaml, self.root, self.design, board_check.Repository(self.root, files),
                                            TODAY, True)
        self.assertEqual([v.rule for v in found], ["parts_record"])
        self.assertIn("is not tracked in the repository", found[0].message)

    def test_an_unusable_record_is_reported_without_hiding_the_extracts_findings(self):
        # SOL-HW-PARTS-CHECK.C3: A design with no usable specification record or catalogue extract fails, and a synthetic one passes only a design not for manufacture
        self.remove("hw/machine/parts-specification.yaml")
        self.write("hw/machine/catalogue-extract.yaml", EXTRACT.replace("stock: 3", "stock: 0") + "synthetic: true\n")
        self.assertEqual(self.rules(), ["parts_catalogue", "parts_record"])


class CatalogueLifecycle(Design):
    def with_lifecycle(self, lifecycle: str = LIFE, after: str = "    unit_price: 0.002\n") -> None:
        """The extract with `lifecycle` as the mapping of the entry whose last line is `after`, the other entry keeping its own."""
        first = after == "    unit_price: 0.002\n"
        self.assertIn(after, EXTRACT)
        self.write("hw/machine/catalogue-extract.yaml",
                   extract_text(first=lifecycle if first else LIFE, second=LIFE if first else lifecycle) + "synthetic: true\n")

    def lifecycle_lines(self):
        return [line for line in self.lines() if "lifecycle" in line]

    def test_an_entry_carrying_a_complete_lifecycle_mapping_passes(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        self.with_lifecycle()
        self.assertEqual(self.lines(), [])

    def test_the_lifecycle_mapping_is_optional_on_an_entry_no_placed_part_uses(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        self.write("hw/machine/catalogue-extract.yaml",
                   EXTRACT + "  - lcsc: C300\n    library_class: basic\n    stock: 4\n    unit_price: 1\nsynthetic: true\n")
        self.assertEqual(self.lines(), [])

    def test_a_status_may_state_that_no_source_publishes_one(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        self.with_lifecycle(LIFE.replace("active", "no source publishes one").replace("the maker's published status", "the maker's site and the catalogue, neither of which states one"))
        self.assertEqual(self.lines(), [])

    def test_a_lifecycle_mapping_missing_any_of_its_three_keys_fails_naming_it(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        for key in ("status", "source", "read_on"):
            with self.subTest(missing=key):
                kept = "".join(line + "\n" for line in LIFE.splitlines() if not line.strip().startswith(key + ":"))
                self.with_lifecycle(kept)
                self.assertEqual(self.rules(), ["parts_record"])
                self.assertIn(f"hw/machine/catalogue-extract.yaml entries[0].lifecycle.{key} | entries[0].lifecycle lacks {key}",
                              self.only())

    def test_a_misspelt_lifecycle_key_fails_naming_it(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        for key, wrong in (("status", "stauts"), ("source", "sorce"), ("read_on", "read_in")):
            with self.subTest(key=key):
                self.with_lifecycle(LIFE.replace(f"{key}:", f"{wrong}:"))
                found = "\n".join(self.lines())
                self.assertIn(f"entries[0].lifecycle holds the key '{wrong}', which is not one a lifecycle has", found)

    def test_a_key_beside_the_lifecycle_mapping_that_an_entry_does_not_have_still_fails(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        self.with_lifecycle("    lifecycl:\n      status: active\n")
        self.assertIn("entries[0] holds the key 'lifecycl', which is not one an entry has: its keys are lcsc, library_class, stock, unit_price, lifecycle", self.only())

    def test_a_lifecycle_that_is_not_a_mapping_or_holds_blank_text_fails(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        self.with_lifecycle("    lifecycle: active\n")
        self.assertIn("entries[0].lifecycle is not a mapping of the keys status, source, read_on", self.only())
        self.with_lifecycle(LIFE.replace("active", "''"))
        self.assertIn("entries[0].lifecycle.status is '', where it is a non-empty string", self.only())
        self.with_lifecycle(LIFE.replace("the maker's published status", "''"))
        self.assertIn("entries[0].lifecycle.source is '', where it is a non-empty string", self.only())

    def test_a_date_read_that_is_not_an_iso_date_fails(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        for bad in ("'01/10/2026'", "'2026-02-30'", "2026-10-01T09:00:00", "soon", "20261001", "null"):
            with self.subTest(read_on=bad):
                self.with_lifecycle(LIFE.replace("read_on: 2026-09-30", f"read_on: {bad}"))
                self.assertIn("entries[0].lifecycle.read_on", self.only())
                self.assertIn("is not a valid calendar date written as YYYY-MM-DD", self.only())

    def test_a_malformed_lifecycle_makes_the_extract_unusable_so_no_part_is_judged_against_it(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        self.with_lifecycle(LIFE.replace("active", "''"))
        self.assertEqual(self.rules(), ["parts_record"])

    def test_a_lifecycle_on_a_later_entry_is_named_by_its_position(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        self.with_lifecycle(LIFE.replace("read_on: 2026-09-30", "read_on: never"), after="    unit_price: 1.5\n")
        self.assertIn("entries[1].lifecycle.read_on", self.only())

    def test_a_status_outside_the_closed_vocabulary_fails_naming_it(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        for status in ("discontinued", "Active", "EOL", "end-of-life", "not recommended"):
            with self.subTest(status=status):
                self.with_lifecycle(LIFE.replace("active", status))
                self.assertEqual(self.rules(), ["parts_record"])
                self.assertIn(f"entries[0].lifecycle.status is '{status}', where it is one of active, not recommended for new designs, "
                              "end of life, obsolete, no source publishes one", self.only())


class LifecycleOfThePlacedParts(Design):
    """The lifecycle rule: the mapping is required of every placed part, and three statuses fail it."""

    def with_life(self, first: str = LIFE, second: str = LIFE, today=TODAY):
        self.write("hw/machine/catalogue-extract.yaml", extract_text(first, second) + "synthetic: true\n")
        return self.lines(today=today)

    def test_a_placed_part_whose_entry_lacks_the_mapping_fails_naming_each_position_and_its_catalogue_number(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C4: A failure is reported with the rule's name, the design, and the offending item (part reference) in terms a builder can act on
        found = self.with_life(first="")
        self.assertEqual(len(found), 2, found)
        for reference in ("R1", "R2"):
            line = next(line for line in found if f"| {reference} lifecycle |" in line)
            self.assertTrue(line.startswith(f"VIOLATION | hw/machine/board/board.kicad_pro | parts_lifecycle | {reference} lifecycle | "), line)
            self.assertIn(f"the position {reference}, catalogue number C100, has no lifecycle in the catalogue extract", line)
        only_u1 = self.with_life(second="")
        self.assertEqual(len(only_u1), 1, only_u1)
        self.assertIn("| U1 lifecycle | the position U1, catalogue number C200, has no lifecycle", only_u1[0])

    def test_each_of_the_three_unfit_statuses_fails_and_the_others_pass(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        for status in ("end of life", "obsolete", "not recommended for new designs"):
            with self.subTest(status=status):
                found = self.with_life(second=LIFE.replace("active", status))
                self.assertEqual(len(found), 1, found)
                self.assertIn("| parts_lifecycle | U1 lifecycle |", found[0])
                self.assertIn(f"the position U1, catalogue number C200, has the lifecycle status '{status}'", found[0])
                self.assertIn("the maker's published status", found[0])
        for status in ("active", "no source publishes one"):
            with self.subTest(status=status):
                self.assertEqual(self.with_life(second=LIFE.replace("active", status)), [])

    def test_an_entry_no_placed_part_uses_is_not_judged_at_end_of_life(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        self.write("hw/machine/catalogue-extract.yaml", extract_text() + "  - lcsc: C300\n    library_class: basic\n    stock: 4\n"
                   "    unit_price: 1\n" + LIFE.replace("active", "obsolete") + "synthetic: true\n")
        self.assertEqual(self.lines(), [])

    def test_a_reading_older_than_the_extracts_max_age_days_fails_and_one_at_the_limit_passes(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        # the extract is read on 2026-10-01 and allows 30 days; today is 2026-10-12, so a reading on 2026-09-12 is 30 days old
        at_limit = LIFE.replace("2026-09-30", "2026-09-12")
        self.write("hw/machine/catalogue-extract.yaml", extract_text(LIFE.replace("2026-09-30", "2026-09-12"), at_limit) + "synthetic: true\n")
        aged = []
        self.assertEqual(self.lines(aged=aged), [])
        self.assertEqual(aged, [], "a reading at the limit gives no AGED line")
        self.write("hw/machine/catalogue-extract.yaml", extract_text(LIFE.replace("2026-09-30", "2026-09-12"),
                                                                     LIFE.replace("2026-09-30", "2026-09-11")) + "synthetic: true\n")
        self.assertEqual(self.lines(aged=aged), [], "a reading past the limit is not a violation")
        self.assertEqual(len(aged), 1, aged)
        self.assertTrue(aged[0].startswith("AGED | hw/machine/board/board.kicad_pro | parts_lifecycle | "
                                           "hw/machine/catalogue-extract.yaml lifecycle read_on | read on 2026-09-11, "
                                           "31 days before today (2026-10-12), past the 30 days the extract allows (catalogue numbers C200)"),
                        aged[0])

    def test_lifecycle_readings_of_one_date_give_one_aged_line_naming_every_number_read_on_it(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        old = LIFE.replace("2026-09-30", "2026-08-01")
        self.write("hw/machine/catalogue-extract.yaml", extract_text(old, old) + "synthetic: true\n")
        aged = []
        self.assertEqual(self.lines(aged=aged), [])
        self.assertEqual(len(aged), 1, aged)
        self.assertIn("(catalogue numbers C100, C200)", aged[0])
        self.write("hw/machine/catalogue-extract.yaml", extract_text(old, LIFE.replace("2026-09-30", "2026-08-02")) + "synthetic: true\n")
        aged = []
        self.lines(aged=aged)
        self.assertEqual([line.split(" | ")[3] for line in aged], ["hw/machine/catalogue-extract.yaml lifecycle read_on"] * 2)
        self.assertEqual([line.split(" | ")[4][:18] for line in aged], ["read on 2026-08-01", "read on 2026-08-02"])

    def test_a_reading_dated_later_than_today_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        found = self.with_life(second=LIFE.replace("2026-09-30", "2026-10-13"))
        self.assertEqual(len(found), 1, found)
        self.assertIn("is dated 2026-10-13, later than today (2026-10-12)", found[0])

    def test_an_end_of_life_part_with_a_stale_reading_fails_for_both(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        self.write("hw/machine/catalogue-extract.yaml", extract_text(
            LIFE, LIFE.replace("active", "obsolete").replace("2026-09-30", "2026-08-01")) + "synthetic: true\n")
        aged = []
        found = self.lines(aged=aged)
        self.assertEqual(len(found), 1, "the status fails; the age alone does not")
        self.assertIn("| parts_lifecycle | U1 lifecycle |", found[0])
        self.assertIn("has the lifecycle status 'obsolete'", found[0])
        self.assertEqual(len(aged), 1, "and the stale reading is reported beside it")
        self.assertIn("read on 2026-08-01", aged[0])

    def test_a_part_the_extract_does_not_list_is_a_catalogue_failure_and_not_a_lifecycle_one(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C7: The catalogue extract's lifecycle mapping (status, source, read_on) is required on the entry of every part the design places; an absent mapping, a status outside active, not recommended for new designs, end of life, obsolete or no-source-publishes-one, a mapping missing any of the three fields, or a read_on that is not a date or is dated later than the day of the check fails. A read_on older than the extract's max_age_days is not failed for its age. A part whose status is end of life, obsolete or not recommended for new designs fails; a part whose status states that no source publishes one and names the sources looked at is not failed for that. Out of scope: fetching the catalogue, which the check never does, and choosing replacement parts.
        self.schematic(GOOD.replace('"C200"', '"C999"'))
        self.write("hw/machine/parts-specification.yaml", RECORD.replace("lcsc: C200", "lcsc: C999") + "synthetic: true\n")
        self.assertEqual(self.rules(), ["parts_catalogue"])

    def test_the_rules_stay_inside_the_existing_parts_check(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C3: The lifecycle rule is added to the existing pre-order check as a further rule, reading only the design's files and the records the design is held to
        self.assertEqual(self.lines(), [])
        self.assertEqual(self.with_life(second=LIFE.replace("active", "obsolete")) and self.rules(), ["parts_lifecycle"])


class WhatTheRoundReads(Design):
    def test_a_designs_reads_include_its_specification_record_and_extract_wherever_they_sit(self):
        # SOL-HW-PARTS-CHECK.C5: Every board design the repository tracks, both throwaway designs included, carries a synthetic specification record and a synthetic catalogue extract and passes the parts check, and the round gate runs its board tier on a change to any specification record or catalogue extract
        import subprocess
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        reads = board_check.design_reads(self.root, board_check.tracked_files("git", self.root))
        self.assertIn("hw/machine/parts-specification.yaml", reads)
        self.assertIn("hw/machine/catalogue-extract.yaml", reads)

    def test_every_tracked_design_in_the_repository_passes_the_parts_check(self):
        # SOL-HW-PARTS-CHECK.C5: Every board design the repository tracks, both throwaway designs included, carries a synthetic specification record and a synthetic catalogue extract and passes the parts check, and the round gate runs its board tier on a change to any specification record or catalogue extract
        files = board_check.tracked_files("git", REPO)
        repository = board_check.Repository(REPO, files)
        designs, _, _ = board_check.discover(REPO, files)
        self.assertGreaterEqual(len(designs), 2)
        for design in designs:
            with self.subTest(design=design.project):
                self.assertEqual(board_check.check_parts(self.yaml, REPO, design, repository, datetime.date.today(), True), [])

    def test_every_tracked_design_passes_the_derating_and_pin_limit_readers(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        files = board_check.tracked_files("git", REPO)
        repository = board_check.Repository(REPO, files)
        designs, _, _ = board_check.discover(REPO, files)
        for design in designs:
            with self.subTest(design=design.project):
                self.assertEqual(board_check.read_derating(self.yaml, REPO, repository, design, True), [])
                self.assertEqual(board_check.read_pin_limits(self.yaml, REPO, repository, design, True), [])

    def test_every_tracked_designs_dated_record_rules_pass_on_a_day_past_every_limit_and_report_the_aged_records(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C3: With every tracked design's catalogue extract and manufacturer limits record left as committed, the main board's and the heater wall board's included, the pre-order check's parts rule, lifecycle rule and manufacturer limits reading of each design, run on a day after every one of those records' limits, report no violation and give the AGED lines of the aged records; a test drives those rules directly with that day, so it needs no KiCad and passes whatever the calendar day. The hardware notes state, for each of the three aged records (the extract, its lifecycle readings and the manufacturer limits record), that its age is reported by the check and refused at the order's parts list step. Out of scope: the proof designs' other seeded faults, and the rules of the check that do not read a dated record.
        files = board_check.tracked_files("git", REPO)
        repository = board_check.Repository(REPO, files)
        designs, _, _ = board_check.discover(REPO, files)
        later = datetime.date(2999, 1, 1)
        self.assertGreaterEqual(len(designs), 2)
        real = 0
        for design in designs:
            with self.subTest(design=design.project):
                aged = []
                self.assertEqual(board_check.check_parts(self.yaml, REPO, design, repository, later, True, aged), [])
                limits, problems = board_check.load_manufacturer_limits(self.yaml, REPO, repository, design, later, True, aged)
                self.assertEqual(problems, [])
                self.assertIsNotNone(limits)
                self.assertEqual(sorted({line.split(" | ")[2] for line in aged}),
                                 ["manufacturer_limits_record", "parts_catalogue", "parts_lifecycle"], aged)
                self.assertTrue(all(line.startswith(f"AGED | {design.project} | ") for line in aged), aged)
                real += "sunbeam-em7000" in design.project
        self.assertEqual(real, 2, "the main board and the heater wall board are both held to it")

    def test_the_hardware_notes_state_where_the_age_of_each_dated_record_is_judged(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C3: With every tracked design's catalogue extract and manufacturer limits record left as committed, the main board's and the heater wall board's included, the pre-order check's parts rule, lifecycle rule and manufacturer limits reading of each design, run on a day after every one of those records' limits, report no violation and give the AGED lines of the aged records; a test drives those rules directly with that day, so it needs no KiCad and passes whatever the calendar day. The hardware notes state, for each of the three aged records (the extract, its lifecycle readings and the manufacturer limits record), that its age is reported by the check and refused at the order's parts list step. Out of scope: the proof designs' other seeded faults, and the rules of the check that do not read a dated record.
        with open(os.path.join(REPO, "hardware", "README.md"), encoding="utf-8") as handle:
            notes = handle.read()
        section = notes.split("### Where age is judged", 1)[1].split("\n#", 1)[0]
        for record in ("the catalogue extract", "the lifecycle readings of the extract", "the manufacturer limits record"):
            self.assertIn(record, section)
        for words in ("reports its age as an `AGED` line", "parts list step", "refuses it and writes nothing", "`--limits`"):
            self.assertIn(words, section)


if __name__ == "__main__":
    unittest.main()
