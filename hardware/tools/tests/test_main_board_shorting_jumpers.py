"""The main board's parts record holds each shorting jumper as a position of its own, and the notes state the position JP301 ships in."""
from __future__ import annotations

import copy
import os
import re
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import board_check  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
JUMPER_WORDS = re.compile(r"jumper|shunt|short(ing)? circuit cap", re.IGNORECASE)
SUFFIX = "_JUMPER"


def record(name):
    yaml = board_check.require_yaml()
    with open(os.path.join(BOARD, name), encoding="utf-8") as handle:
        return board_check.strict_yaml(yaml, handle.read())


def read_text(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as handle:
        return handle.read()


def jumpered_headers(specification, schematic_parts):
    """References whose parts specification rating or whose schematic record (rating, part number, extra parts) says a jumper ships with them."""
    found = set()
    for position in specification:
        if JUMPER_WORDS.search(position.get("rating", "")) and not position["reference"].endswith(SUFFIX):
            found.add(position["reference"])
    for part in schematic_parts:
        said = " ".join(str(part.get(key, "")) for key in ("rating", "mpn")) + " ".join(str(e.get("what", "")) for e in part.get("extra_bom", []))
        if JUMPER_WORDS.search(said):
            found.add(part["ref"])
    return found


def jumper_problems(specification, schematic_parts, extract_numbers):
    """What departs from one jumper line of its own for every jumpered header, as a list of sentences."""
    by_reference = {p["reference"]: p for p in specification}
    problems = []
    for header in sorted(jumpered_headers(specification, schematic_parts)):
        line = by_reference.get(header + SUFFIX)
        if line is None:
            problems.append(f"{header} has no jumper line {header}{SUFFIX}")
            continue
        number = str(line.get("lcsc", "")).strip()
        if not board_check.is_numbered(number):
            problems.append(f"{header}{SUFFIX} has no catalogue number")
        elif number not in extract_numbers:
            problems.append(f"{header}{SUFFIX} number {number} is not in the catalogue extract")
        if board_check.fitter_problem(line.get("fitted_by"), number) or line.get("fitted_by") not in board_check.FITTERS:
            problems.append(f"{header}{SUFFIX} does not state who fits it (assembler or owner)")
        if not re.search(r"quantity 1\b", line.get("rating", "")):
            problems.append(f"{header}{SUFFIX} does not state its quantity")
        head = by_reference.get(header)
        if head is not None:
            if str(head.get("lcsc", "")).strip() == number:
                problems.append(f"{header} and {header}{SUFFIX} carry the same catalogue number {number}")
            if JUMPER_WORDS.search(head.get("rating", "")):
                problems.append(f"{header}'s rating text names a jumper, so one line stands for both parts")
    return problems


def real():
    spec = record("parts-specification.yaml")["positions"]
    parts = [part for sheet in record("schematic-spec.yaml")["sheets"] for part in sheet["parts"]]
    numbers = {str(e["lcsc"]) for e in record("catalogue-extract.yaml")["entries"]}
    return spec, parts, numbers


class EachJumperHasItsOwnLine(unittest.TestCase):
    def test_every_jumpered_header_of_the_real_record_has_a_jumper_line_with_number_quantity_and_fitter(self):
        # SOL-MAIN-BOARD-PARTS-RECORD-CARRIES-EACH-SHORTING-JUMPER-AND-THE-SELECTOR-SHIPPING-POSITION.C1: The main board's parts specification holds, for every header whose parts specification rating or any record says it ships with a shorting jumper, a line for the jumper separate from the header's line, with the assembler's catalogue part number, the quantity and who fits it, and no header line's rating text or part number stands for both parts.
        spec, parts, numbers = real()
        members = jumpered_headers(spec, parts)
        self.assertEqual(members, {"JP301", "JP302", "JP401", "JP402", "J622", "J623", "J627", "J628", "JP761", "JP791", "JP821"})
        self.assertEqual(jumper_problems(spec, parts, numbers), [])
        self.assertEqual({p["lcsc"] for p in spec if p["reference"].endswith(SUFFIX)}, {"C100114"})

    def test_the_checker_names_each_departure_from_one_line_each(self):
        # SOL-MAIN-BOARD-PARTS-RECORD-CARRIES-EACH-SHORTING-JUMPER-AND-THE-SELECTOR-SHIPPING-POSITION.C1: A header named as jumpered by any record that has no jumper line fails the criterion.
        spec, parts, numbers = real()

        def broken(change):
            copied = copy.deepcopy(spec)
            change(copied)
            return jumper_problems(copied, parts, numbers)

        missing = [p for p in copy.deepcopy(spec) if p["reference"] != "J628" + SUFFIX]
        self.assertEqual(jumper_problems(missing, parts, numbers), ["J628 has no jumper line J628_JUMPER"])

        def number_of_header(s):
            next(p for p in s if p["reference"] == "JP402_JUMPER")["lcsc"] = "C492401"
        self.assertTrue(any("same catalogue number" in p for p in broken(number_of_header)))

        def not_in_extract(s):
            next(p for p in s if p["reference"] == "JP761_JUMPER")["lcsc"] = "C1"
        self.assertTrue(any("not in the catalogue extract" in p for p in broken(not_in_extract)))

        def no_fitter(s):
            del next(p for p in s if p["reference"] == "JP301_JUMPER")["fitted_by"]
        self.assertTrue(any("who fits" in p for p in broken(no_fitter)))

        def no_quantity(s):
            next(p for p in s if p["reference"] == "J622_JUMPER")["rating"] = "2.54 mm shorting jumper"
        self.assertTrue(any("quantity" in p for p in broken(no_quantity)))

        def header_stands_for_both(s):
            next(p for p in s if p["reference"] == "JP302")["rating"] = "1x2 2.54 mm header with shorting jumper"
        self.assertTrue(any("stands for both" in p or "one line stands" in p for p in broken(header_stands_for_both)))

    def test_the_jumper_number_is_an_extended_or_basic_catalogue_entry_in_stock(self):
        # SOL-MAIN-BOARD-PARTS-RECORD-CARRIES-EACH-SHORTING-JUMPER-AND-THE-SELECTOR-SHIPPING-POSITION.C1: with the assembler's catalogue part number
        entry = next(e for e in record("catalogue-extract.yaml")["entries"] if str(e["lcsc"]) == "C100114")
        self.assertGreater(entry["stock"], 0)
        self.assertIn(entry["library_class"], ("basic", "extended", "preferred"))
        self.assertIn("shorting jumper", entry["comment"])
        header = next(e for e in record("catalogue-extract.yaml")["entries"] if str(e["lcsc"]) == "C42431798")
        self.assertNotIn("cap", header["comment"].lower())


class ShippedPosition(unittest.TestCase):
    def test_the_notes_and_the_jumper_line_state_pins_1_and_2_and_who_supplies_it(self):
        # SOL-MAIN-BOARD-PARTS-RECORD-CARRIES-EACH-SHORTING-JUMPER-AND-THE-SELECTOR-SHIPPING-POSITION.C2: A record of the main board states the position of the 5 V source selector JP301 in which the board ships (pins 1 and 2, the module, as the records name the default) and who supplies its jumper, and the parts specification's jumper line for JP301 agrees with that statement.
        notes = read_text("fabrication-notes.md")
        section = notes.split("### Shorting jumpers and the position JP301 ships in", 1)[1].split("\n### ", 1)[0]
        self.assertRegex(section, r"JP301, on pins 1 and 2 \(the module position")
        self.assertRegex(section, r"assembler supplies and fits that jumper")
        self.assertIn("`JP301_JUMPER`", section)
        spec = {p["reference"]: p for p in record("parts-specification.yaml")["positions"]}
        line = spec["JP301_JUMPER"]
        self.assertEqual((line["lcsc"], line["fitted_by"]), ("C100114", "assembler"))
        self.assertIn("C100114", section)
        self.assertIn("quantity 1", section)
        text = read_text("parts-specification.yaml")
        self.assertIn("JP301 ships with its one shorting jumper on pins 1 and 2", text)

    def test_the_agreement_fails_when_the_notes_name_another_fitter_or_position(self):
        # SOL-MAIN-BOARD-PARTS-RECORD-CARRIES-EACH-SHORTING-JUMPER-AND-THE-SELECTOR-SHIPPING-POSITION.C2: and the parts specification's jumper line for JP301 agrees with that statement.
        notes = read_text("fabrication-notes.md")
        section = notes.split("### Shorting jumpers and the position JP301 ships in", 1)[1].split("\n### ", 1)[0]
        for old, new in (("assembler supplies and fits", "owner supplies and fits"), ("on pins 1 and 2 (the module", "on pins 2 and 3 (the cable")):
            self.assertNotEqual(section.replace(old, new), section)
            altered = section.replace(old, new)
            self.assertIsNone(re.search(r"JP301, on pins 1 and 2 \(the module position", altered) and re.search(r"assembler supplies and fits that jumper", altered))


if __name__ == "__main__":
    unittest.main()
