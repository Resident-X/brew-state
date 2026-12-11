"""The synthetic order, its files and the writers and readers of them the production file set tests are driven on."""

from __future__ import annotations

import contextlib
import csv
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import production_files  # noqa: E402

#: The assembler's footprint of the synthetic three-pad part, in its own frame (Y up, from its own origin, which is pad 1).
THREE_PADS = [("1", 0.0, 0.0), ("2", 2.0, 0.0), ("3", 1.0, -1.5)]


#: The same part as the board's footprint draws it (Y down, from the footprint's centre).
BOARD_THREE = [("1", -1.0, 0.0), ("2", 1.0, 0.0), ("3", 0.0, 1.5)]


def footprint(reference, side, x, y, rotation, lcsc, pads, attr="smd"):
    """A footprint as the layout file holds it."""
    layer = "F.Cu" if side == "top" else "B.Cu"
    text = [f'\t(footprint "Lib:{reference}"', f'\t\t(layer "{layer}")', f"\t\t(at {x} {y} {rotation})",
            f'\t\t(property "Reference" "{reference}")', f'\t\t(property "LCSC" "{lcsc}")']
    if attr:
        text.append(f"\t\t(attr {attr})")
    for number, px, py in pads:
        text.append(f'\t\t(pad "{number}" smd rect (at {px} {py}) (size 1 1) (layers "{layer}"))')
    return "\n".join(text) + "\n\t)\n"


def board_text(parts):
    return "(kicad_pcb\n" + "".join(parts) + ")\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def asm_file(folder, lcsc, pads):
    return write(os.path.join(folder, f"{lcsc}.json"), json.dumps(
        {"lcsc": lcsc, "source": "synthetic", "read_on": "2030-01-01",
         "pads": [{"number": n, "x": x, "y": y} for n, x, y in pads]}))


def positions_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(production_files.POSITION_COLUMNS)
        writer.writerows(rows)
    return path


def record_text(entries):
    lines = ["positions:"]
    for reference, lcsc, extra in entries:
        lines += [f"  - reference: {reference}", f"    lcsc: {lcsc}"] + [f"    {key}: {value}" for key, value in extra.items()]
    return "\n".join(lines) + "\n"


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        status = production_files.main(argv)
    return status, out.getvalue().splitlines()


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


class Synthetic(unittest.TestCase):
    """A synthetic order: a rotated and shifted three-pad part U1, a resistor R1, a bottom-side capacitor C1, a through-hole
    connector J1, an owner-fitted part X1 and a part with no catalogue number M1."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="production-sets-")
        self.addCleanup(shutil.rmtree, self.work, True)
        self.kept = os.path.join(self.work, "kept")
        asm_file(self.kept, "C0001", THREE_PADS)
        asm_file(self.kept, "C0002", [("1", -0.75, 0.0), ("2", 0.75, 0.0)])
        asm_file(self.kept, "C0003", [("1", -0.75, 0.0), ("2", 0.75, 0.0)])
        asm_file(self.kept, "C0004", [("1", 0.0, 0.0), ("2", 2.54, 0.0)])
        self.board = write(os.path.join(self.work, "b.kicad_pcb"), board_text([
            footprint("U1", "top", 30, 20, 90, "C0001", BOARD_THREE),
            footprint("R1", "top", 10, 5, 0, "C0002", [("1", -0.75, 0), ("2", 0.75, 0)]),
            footprint("C1", "bottom", 12, 8, 180, "C0003", [("1", 0.75, 0), ("2", -0.75, 0)]),
            footprint("J1", "top", 40, 40, 0, "C0004", [("1", 0, 0), ("2", 2.54, 0)], attr="through_hole"),
            footprint("X1", "top", 50, 50, 0, "C0002", [("1", -0.75, 0), ("2", 0.75, 0)]),
            footprint("M1", "top", 60, 60, 0, "none", [("1", 0, 0)]),
        ]))
        self.positions = positions_csv(os.path.join(self.work, "positions.csv"), [
            ["U1", "x", "p", "30", "-20", "90", "top"], ["R1", "x", "p", "10", "-5", "0", "top"],
            ["C1", "x", "p", "12", "-8", "180", "bottom"], ["J1", "x", "p", "40", "-40", "0", "top"],
            ["X1", "x", "p", "50", "-50", "0", "top"], ["M1", "x", "p", "60", "-60", "0", "top"]])
        self.record = write(os.path.join(self.work, "parts-specification.yaml"), record_text([
            ("U1", "C0001", {"fitted_by": "assembler"}), ("R1", "C0002", {"fitted_by": "assembler"}),
            ("C1", "C0003", {"fitted_by": "assembler"}), ("J1", "C0004", {"fitted_by": "assembler"}),
            ("X1", "C0002", {"fitted_by": "owner"}), ("M1", "none", {"fitted_by": "none"})]))

    def none_unavailable(self):
        return write(os.path.join(self.work, "none-unavailable.yaml"),
                     "source: the assembler's catalogue\nread_on: 2030-01-02\nunavailable: []\n")

    def place(self, *extra, record=None, out="sets", fmt="text"):
        folder = os.path.join(self.work, out)
        if "--unavailable" not in extra and "--bare" not in extra:
            extra = (*extra, "--unavailable", self.none_unavailable())
        extra = tuple(e for e in extra if e != "--bare")
        return run(["placement", "--positions", self.positions, "--board", self.board, "--assembler-footprints", self.kept,
                    "--fitting", record or self.record, "--out", folder, "--format", fmt, *extra]) + (folder,)


def schematic_text(symbols):
    out = ['(kicad_sch (lib_symbols (symbol "Lib:R" (property "Value" "lib")))']
    for reference, value, lcsc, extra in symbols:
        out.append(f'(symbol (lib_id "Lib:R") {extra} (property "Reference" "{reference}") (property "Value" "{value}") '
                   f'(property "Footprint" "Lib:F") (property "LCSC" "{lcsc}") '
                   f'(instances (project "b" (path "/1" (reference "{reference}") (unit 1)))))')
    return "\n".join(out) + ")\n"


def days_ago(days):
    """The date `days` before the day a command run now judges, as a record writes it."""
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


def catalogue_text(entries, read_on=None, max_age_days=30, lifecycle_on=None):
    """A catalogue extract holding `entries`, each (number, comment or None for none stated), read on `read_on` (today
    where not given) and allowing itself `max_age_days`; each entry carries a lifecycle reading dated `lifecycle_on` (a
    mapping from number to date) where one is given for its number."""
    out = [f"read_on: {read_on or days_ago(0)}", f"max_age_days: {max_age_days}", "entries:"]
    for number, comment in entries:
        out.append(f"- lcsc: {number}")
        if comment is not None:
            out.append(f"  comment: {json.dumps(comment)}")
        out += ["  library_class: basic", "  stock: 5", "  unit_price: 0.01"]
        if lifecycle_on and number in lifecycle_on:
            out += ["  lifecycle:", "    status: active", "    source: synthetic", f"    read_on: {lifecycle_on[number]}"]
    return "\n".join(out) + "\n"


def limits_text(read_on=None, max_age_days=30):
    """A manufacturer limits record carrying only what the order's age gate reads."""
    return f"read_on: {read_on or days_ago(0)}\nsource: synthetic\nmax_age_days: {max_age_days}\nprocesses: []\n"


COMMENTS = [("C0001", "triac"), ("C0002", "resistor 10 kohm"), ("C0003", "capacitor 100 nF"), ("C0004", "pin header")]


class Parts(Synthetic):
    """A synthetic order with the catalogue extract, the manufacturer limits and a schematic to write parts lists from."""

    def setUp(self):
        super().setUp()
        self.schematic = os.path.join(self.work, "b.kicad_sch")
        self.catalogue = os.path.join(self.work, "catalogue-extract.yaml")
        write(self.catalogue, catalogue_text(COMMENTS))
        self.limits = os.path.join(self.work, "manufacturer-limits.yaml")
        write(self.limits, limits_text())

    def list(self, symbols, fmt="text", out="list", bare=False, limits=True):
        write(self.schematic, schematic_text(symbols))
        folder = os.path.join(self.work, out)
        more = [] if bare else ["--unavailable", self.none_unavailable()]
        more += ["--limits", self.limits] if limits else []
        return run(["parts-list", "--schematic", self.schematic, "--board", self.board, "--fitting", self.record,
                    "--catalogue", self.catalogue, "--out", folder, "--format", fmt, *more]) + (folder,)

    def fitted_record(self):
        write(self.record, record_text([
            ("U1", "C0001", {"fitted_by": "assembler"}), ("R1", "C0002", {"fitted_by": "assembler"}), ("C1", "C0003", {"fitted_by": "assembler"}),
            ("J1", "C0004", {"fitted_by": "assembler"}), ("X1", "C0002", {"fitted_by": "assembler"}), ("M1", "none", {"fitted_by": "owner"})]))

    def clean(self):
        return [("U1", "tri", "C0001", ""), ("R1", "10k", "C0002", ""), ("C1", "100n", "C0003", ""), ("J1", "hdr", "C0004", ""),
                ("X1", "10k", "C0002", ""), ("M1", "shield", "none", "")]

    def refused(self, fmt):
        status, lines, folder = self.list(self.clean(), fmt=fmt)
        self.assertEqual(status, 1, lines)
        self.assertFalse(os.path.exists(folder))
        if fmt == "json":
            document = json.loads("\n".join(lines))
            self.assertEqual(document["result"], "REFUSED")
            return document["refused"]
        self.assertEqual(lines[-1], "RESULT | REFUSED | nothing was written")
        return lines
