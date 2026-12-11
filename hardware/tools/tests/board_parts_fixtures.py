"""The synthetic design and the record, extract and schematic text the parts check's tests are driven on."""

from __future__ import annotations

import datetime
import os
import sys
import tempfile
import unittest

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
