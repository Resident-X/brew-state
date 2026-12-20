#!/usr/bin/env python3
"""The main board's two 9-way harness headers as fitted: the Sherlock footprint with every pin on its harness net, every part on the front
but the test points, no courtyard over either header's, and each clamp on its pin's line at the connector, read from the committed board."""

from __future__ import annotations

import copy
import datetime
import os
import re
import sys
import types
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(TESTS)
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import sexpr  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
LAYOUT = os.path.join(BOARD, "main-board.kicad_pcb")
FOOTPRINT = "main-board:Molex_Sherlock_35362-0950_1x09_P2.00mm_Vertical"
HEADERS = ("J791", "J821")
#: Each harness header's pin map as the schematic sheets carry it (contact 1 first), which the change keeps pin for pin.
PIN_NETS = {
    "J791": ["+5V_GAUGE", "GND", "/Gauge drive/GAUGE_RST_B", "/Gauge drive/GAUGE_STEP1_B", "/Gauge drive/GAUGE_DIR1_B",
             "/LOWWATER_CATHODE", "/Gauge drive/ANODE_GAUGE", "/Gauge drive/GAUGE_DIR2_B", "/Gauge drive/GAUGE_STEP2_B"],
    "J821": ["/Operator panel and indicators/BUZZER_P", "/Operator panel and indicators/BUZZER_N", "/KEY1", "/KEY2", "/KEY3",
             "/KEY4", "/ANODE_RAIL", "/KEY5", "GND"],
}
#: Each clamp and the header pin whose line it stands on (findings M41 and M44, layout check CONN-1).
CLAMPS = {"D791": ("J791", "1"), "D792": ("J791", "3"), "D793": ("J791", "4"), "D794": ("J791", "5"), "D795": ("J791", "6"),
          "D796": ("J791", "7"), "D797": ("J791", "8"), "D798": ("J791", "9"),
          "D822": ("J821", "3"), "D823": ("J821", "4"), "D824": ("J821", "5"), "D825": ("J821", "6"), "D826": ("J821", "8")}
#: The parts the change moved or replaced, besides the headers and the clamps.
MOVED = ("C791", "R801", "R802", "R803", "R804", "R805")
NEAR = 0.002


UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/parts-specification.yaml",
        "hardware/sunbeam-em7000/main-board/catalogue-extract.yaml",
        "hardware/sunbeam-em7000/main-board/schematic-spec.yaml",
        "hardware/sunbeam-em7000/main-board/sheets/730-gauge-drive.yaml",
        "hardware/sunbeam-em7000/main-board/sheets/740-operator-panel-and-indicators.yaml",
        "hardware/sunbeam-em7000/main-board/730-gauge-drive.kicad_sch",
        "hardware/sunbeam-em7000/main-board/740-operator-panel-and-indicators.kicad_sch",
        "hardware/sunbeam-em7000/main-board/fabrication-notes.md",
        "hardware/sunbeam-em7000/main-board/sherlock-header-record.md",
    ],
    "tools": [
        "python",
    ],
}


#: The catalogue entry read for the header on 2026-12-20, which no position carries since the owner buys and fits it.
READ_NUMBER = "C563771"
#: The sheet each header is drawn on.
SHEETS = {"J791": "730-gauge-drive", "J821": "740-operator-panel-and-indicators"}


def record(name):
    yaml = board_check.require_yaml()
    with open(os.path.join(BOARD, name), encoding="utf-8") as handle:
        return board_check.strict_yaml(yaml, handle.read())


def text(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as handle:
        return handle.read()


def drawn_field(sheet_text, reference, field):
    """The value of a field of the placed symbol carrying `reference` in a schematic sheet's text."""
    at = sheet_text.find(f'(property "Reference" "{reference}"')
    start = sheet_text.rfind("\n\t(symbol\n", 0, at)
    end = sheet_text.find("\n\t(symbol\n", at)
    found = re.search(rf'\(property "{field}" "([^"]*)"', sheet_text[start:end if end > 0 else None])
    return found.group(1) if found else None


def owner_fitting_problems(positions, spec_parts, drawn, board_parts, extract_numbers):
    """What departs from both headers being owner-fitted with no catalogue number, in each record that carries the
    position: the parts specification, the schematic specification, the drawn symbol and the board footprint."""
    problems = []
    for header in HEADERS:
        position = positions.get(header) or {}
        if position.get("fitted_by") != "owner":
            problems.append(f"{header}: the parts specification gives fitted_by {position.get('fitted_by')!r}")
        if str(position.get("lcsc")).strip() != "none":
            problems.append(f"{header}: the parts specification gives the catalogue number {position.get('lcsc')!r}")
        if board_check.is_assembler_fitted(position):
            problems.append(f"{header}: the check reads the position as assembler-fitted")
        part = spec_parts.get(header) or {}
        if str(part.get("lcsc")).strip() != "none" or part.get("hand") is not True or part.get("class") != "none":
            problems.append(f"{header}: the schematic specification gives lcsc {part.get('lcsc')!r}, hand {part.get('hand')!r}, class {part.get('class')!r}")
        if (part.get("maker"), str(part.get("mpn"))) != ("Molex", "35362-0950"):
            problems.append(f"{header}: the schematic specification names {part.get('maker')!r} {part.get('mpn')!r}")
        if drawn.get(header) != "none":
            problems.append(f"{header}: the drawn LCSC field is {drawn.get(header)!r}")
        node = board_parts.get(header)
        if node is None:
            problems.append(f"{header}: not on the board")
            continue
        fields = {str(p[1]): str(p[2]) for p in sexpr.children(node, "property")}
        if fields.get("LCSC") != "none":
            problems.append(f"{header}: the board footprint's LCSC field is {fields.get('LCSC')!r}")
        attributes = [str(a) for a in (sexpr.child(node, "attr") or [])[1:]]
        if "exclude_from_pos_files" not in attributes or "exclude_from_bom" in attributes:
            problems.append(f"{header}: the board footprint's attributes are {attributes}")
    if READ_NUMBER in extract_numbers:
        problems.append(f"the catalogue extract holds {READ_NUMBER}, which no position uses")
    return problems


def board():
    with open(LAYOUT, encoding="utf-8") as handle:
        return sexpr.parse_one(handle.read())


def footprints(tree):
    return {board_geometry.reference(node): node for node in sexpr.children(tree, "footprint")}


def layer(node):
    return str(sexpr.child(node, "layer")[1])


def courtyard_box(node):
    """The box round a footprint's front courtyard on the board, from its courtyard rectangles, lines and polygons."""
    at = board_geometry.placement(node, "a footprint")
    points = []
    for kind in ("fp_rect", "fp_line", "fp_poly"):
        for item in sexpr.children(node, kind):
            item_layer = sexpr.child(item, "layer")
            if item_layer is None or str(item_layer[1]) != "F.CrtYd":
                continue
            if kind == "fp_poly":
                local = [board_geometry.xy(p, "a courtyard point") for p in sexpr.children(sexpr.child(item, "pts"), "xy")]
            else:
                (x0, y0), (x1, y1) = (board_geometry.xy(sexpr.child(item, key), "a courtyard corner") for key in ("start", "end"))
                local = [(x0, y0), (x1, y1), (x0, y1), (x1, y0)]
            points += [board_geometry.placed(point, at) for point in local]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def overlap(one, other):
    """The overlap of two boxes along each axis; both positive only where they overlap with area."""
    return min(one[2], other[2]) - max(one[0], other[0]), min(one[3], other[3]) - max(one[1], other[1])


def placement_problems(tree):
    """What the committed board lacks of the criterion's placement: a part on the back that is not a test point, a moved part off
    the front, or a front courtyard overlapping either header's."""
    parts = footprints(tree)
    problems = [f"{reference} is on the back" for reference, node in sorted(parts.items())
                if layer(node) != "F.Cu" and not reference.startswith("TP")]
    problems += [f"{reference} is not on the front" for reference in HEADERS + tuple(CLAMPS) + MOVED if layer(parts[reference]) != "F.Cu"]
    for header in HEADERS:
        own = courtyard_box(parts[header])
        for reference, node in sorted(parts.items()):
            if reference == header or layer(node) != "F.Cu":
                continue
            box = courtyard_box(node)
            if box is not None and min(overlap(own, box)) > 1e-6:
                problems.append(f"{reference}'s courtyard overlaps {header}'s")
    return problems


def copper(tree, net):
    """The front-copper segments and the vias of a net: ([(start, end)], [centre])."""
    segments = [(board_geometry.xy(sexpr.child(s, "start"), "a segment"), board_geometry.xy(sexpr.child(s, "end"), "a segment"), layer(s))
                for s in sexpr.children(tree, "segment") if str(sexpr.child(s, "net")[1]) == net]
    vias = [board_geometry.xy(sexpr.child(v, "at"), "a via") for v in sexpr.children(tree, "via") if str(sexpr.child(v, "net")[1]) == net]
    return segments, vias


def same(a, b):
    return abs(a[0] - b[0]) <= NEAR and abs(a[1] - b[1]) <= NEAR


def clamp_problems(tree):
    """What a clamp lacks of standing on its pin's line: an unbroken run of front copper from the header pin to the clamp's pad, with
    no via and no other branch on the way, the clamp on the front and its other pad on ground."""
    parts = footprints(tree)
    table = board_geometry.net_table(tree)
    problems = []
    for clamp, (header, number) in sorted(CLAMPS.items()):
        pin = next(p for p in board_geometry.footprint_pads(parts[header], table) if p.number == number)
        pads = {p.number: p for p in board_geometry.footprint_pads(parts[clamp], table)}
        if layer(parts[clamp]) != "F.Cu":
            problems.append(f"{clamp} is not on the front")
        if pads["1"].net != pin.net or pads["2"].net != "GND":
            problems.append(f"{clamp} pads are on {pads['1'].net} and {pads['2'].net}, not {pin.net} and GND")
            continue
        segments, vias = copper(tree, pin.net)
        front = [(a, b) for a, b, lay in segments if lay == "F.Cu"]
        reach = min(pads["1"].size) / 2
        point, used, found = pin.centre, set(), False
        for _ in range(8):
            if math_dist(point, pads["1"].centre) <= reach:
                found = True
                break
            onward = [(i, b if same(a, point) else a) for i, (a, b) in enumerate(front) if i not in used and (same(a, point) or same(b, point))]
            if point is not pin.centre and (len(onward) != 1 or any(same(v, point) for v in vias)):
                problems.append(f"{clamp}: the run from {header} pin {number} branches or meets a via at {point}")
                break
            # from the pin itself the run to the clamp is the front segment heading for it; the pin's other branches leave the
            # pin, not the run
            if not onward:
                break
            index, nxt = min(onward, key=lambda item: math_dist(item[1], pads["1"].centre))
            used.add(index)
            point = nxt
        if not found and not any(clamp in p for p in problems):
            problems.append(f"{clamp}: no front-copper run from {header} pin {number} reaches its pad")
    return problems


def math_dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


class SherlockHeaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = board()

    def test_both_headers_are_the_sherlock_footprint_and_every_pin_keeps_its_harness_net(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part is placed on the back side. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        parts = footprints(self.tree)
        table = board_geometry.net_table(self.tree)
        for header in HEADERS:
            with self.subTest(header=header):
                node = parts[header]
                self.assertEqual(str(node[1]), FOOTPRINT)
                self.assertEqual(board_geometry.placement(node, header)[2] % 360, 270.0)
                pads = sorted(board_geometry.footprint_pads(node, table), key=lambda p: int(p.number))
                self.assertEqual([p.net for p in pads], PIN_NETS[header])
                # pin 1 at the top of the board and the pins running down it, 2.0 mm apart
                self.assertEqual([round(p.centre[1] - pads[0].centre[1], 3) for p in pads], [2.0 * i for i in range(9)])
                self.assertEqual(len({round(p.centre[0], 3) for p in pads}), 1)
                drills = {float(sexpr.child(p, "drill")[1]) for p in sexpr.children(node, "pad")}
                self.assertEqual(drills, {0.8})

    def test_every_part_but_the_test_points_is_on_the_front_and_no_courtyard_overlaps_either_header(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part is placed on the back side. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        self.assertEqual(placement_problems(self.tree), [])
        # the check can fail: a clamp turned to the back, and a neighbour moved onto a header, are each found
        flipped = copy.deepcopy(self.tree)
        clamp = footprints(flipped)["D822"]
        sexpr.child(clamp, "layer")[1] = "B.Cu"
        self.assertIn("D822 is on the back", placement_problems(flipped))
        pushed = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(pushed)["D823"], "at")
        at[1] = str(float(at[1]) - 0.1)
        self.assertIn("D823's courtyard overlaps J821's", placement_problems(pushed))
        pushed = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(pushed)["J761"], "at")
        at[2] = str(float(at[2]) - 0.2)
        self.assertIn("J761's courtyard overlaps J791's", placement_problems(pushed))
        pushed = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(pushed)["R803"], "at")
        at[1] = str(float(at[1]) + 0.1)
        self.assertIn("R803's courtyard overlaps J821's", placement_problems(pushed))

    def test_each_clamp_stands_on_its_pins_line_on_the_front_with_no_via_or_branch_between(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part is placed on the back side. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        self.assertEqual(clamp_problems(self.tree), [])
        # the check can fail: a via dropped on a key line's bend, a branch leaving a gauge line's bend, and a run cut short are each found
        tree = copy.deepcopy(self.tree)
        pin = (111.349, 37.037)
        bend = next(b if same(a, pin) else a for a, b, lay in copper(tree, "/KEY2")[0] if lay == "F.Cu" and (same(a, pin) or same(b, pin)) and max(a[0], b[0]) > 113)
        tree.append(["via", ["at", str(bend[0]), str(bend[1])], ["size", "0.6"], ["drill", "0.3"], ["layers", "F.Cu", "B.Cu"], ["net", "/KEY2"]])
        self.assertTrue(any(p.startswith("D823:") for p in clamp_problems(tree)))
        tree = copy.deepcopy(self.tree)
        tree.append(["segment", ["start", str(bend[0]), str(bend[1])], ["end", str(bend[0]), str(bend[1] + 1)], ["width", "0.2"],
                     ["layer", "F.Cu"], ["net", "/KEY2"]])
        self.assertTrue(any(p.startswith("D823:") for p in clamp_problems(tree)))
        tree = copy.deepcopy(self.tree)
        for node in sexpr.children(tree, "segment"):
            if str(sexpr.child(node, "net")[1]) == "/Gauge drive/GAUGE_DIR1_B" and str(sexpr.child(node, "layer")[1]) == "F.Cu":
                end = board_geometry.xy(sexpr.child(node, "end"), "a segment")
                if end[0] > 130:
                    sexpr.child(node, "end")[1] = "129.5"
        self.assertTrue(any(p.startswith("D794: ") for p in clamp_problems(tree)), clamp_problems(tree))


class OwnerFittedHeaders(unittest.TestCase):
    def test_both_headers_are_owner_fitted_with_no_catalogue_number_and_the_records_name_the_entry_read(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C4: The parts specification, catalogue extract, schematic, generated component documents and the board's records give the 9-way part as Molex 35362-0950, fitted by the owner with no catalogue number on either position, and name C563771 as the catalogue entry read, with its stock, price and lifecycle status read at build and dated, and give C791 as its 0402 catalogue part with its stock read at build and dated. They give each moved part at its new position wherever a position is recorded. The component documents' check passes on the regenerated documents. No record names the JST PH 9-way header or its housing for J791 or J821. Out of scope: records of other connectors.
        positions = {p["reference"]: p for p in record("parts-specification.yaml")["positions"]}
        spec_parts = {p["ref"]: p for s in record("schematic-spec.yaml")["sheets"] for p in s["parts"]}
        sheet_parts = {h: next(p for p in record(f"sheets/{SHEETS[h]}.yaml")["parts"] if p["ref"] == h) for h in HEADERS}
        drawn = {h: drawn_field(text(f"{SHEETS[h]}.kicad_sch"), h, "LCSC") for h in HEADERS}
        parts = footprints(board())
        numbers = {str(e["lcsc"]).strip() for e in record("catalogue-extract.yaml")["entries"]}
        self.assertEqual(owner_fitting_problems(positions, spec_parts, drawn, parts, numbers), [])
        # the sheet sources the schematic specification is built from say the same
        self.assertEqual(owner_fitting_problems(positions, sheet_parts, drawn, parts, numbers), [])
        # the check judges neither position against the extract, and would refuse the entry read had it stayed on them
        design = types.SimpleNamespace(project="main-board.kicad_pro")
        stale = board_check.Extract({READ_NUMBER: 0}, {READ_NUMBER: {"status": "not recommended for new designs", "source": "s",
                                                                    "read_on": datetime.date(2026, 12, 20)}}, 36500)
        today = datetime.date(2026, 12, 20)
        for header in HEADERS:
            self.assertEqual(board_check.catalogue_judgement(design, header, positions[header]["lcsc"], stale, today), [])
            refused = {v.rule for v in board_check.catalogue_judgement(design, header, READ_NUMBER, stale, today)}
            self.assertEqual(refused, {"parts_catalogue", "parts_lifecycle"})
            self.assertIsNotNone(board_check.fitter_problem("assembler", positions[header]["lcsc"]))
        # each near miss is found: an assembler fitter, a catalogue number left on a record, an attribute missing, the entry kept
        for name, spoil in (
                ("fitter", lambda p, s, d, b, n: p["J791"].update(fitted_by="assembler")),
                ("record number", lambda p, s, d, b, n: p["J821"].update(lcsc=READ_NUMBER)),
                ("sheet number", lambda p, s, d, b, n: s["J821"].update(lcsc=READ_NUMBER, hand=False)),
                ("drawn number", lambda p, s, d, b, n: d.update(J791=READ_NUMBER)),
                ("position file", lambda p, s, d, b, n: sexpr.child(b["J791"], "attr").remove("exclude_from_pos_files")),
                ("bill of materials", lambda p, s, d, b, n: sexpr.child(b["J821"], "attr").append("exclude_from_bom")),
                ("extract", lambda p, s, d, b, n: n.add(READ_NUMBER))):
            with self.subTest(near_miss=name):
                p, s, d, b, n = (copy.deepcopy(x) for x in (positions, spec_parts, drawn, parts, numbers))
                spoil(p, s, d, b, n)
                self.assertTrue(owner_fitting_problems(p, s, d, b, n))
        # the records name the part by maker and part number for the purchase, and the entry read with its stock, price, status and date
        for name in ("parts-specification.yaml", "catalogue-extract.yaml", "fabrication-notes.md", "sherlock-header-record.md"):
            with self.subTest(record=name):
                body = text(name)
                self.assertIn("35362-0950", body)
                self.assertIn(READ_NUMBER, body)
                self.assertIn("2026-12-20", body)
                self.assertIn("not recommended for new design", body)
                self.assertRegex(body, r"stock 0")
                self.assertIn("0.2602 USD", body)
        notes = text("fabrication-notes.md")
        self.assertIn("### Harness headers J791 and J821, bought and fitted by hand", notes)
        for header in HEADERS:
            self.assertIn(f"# {header}: maker Molex; MPN 35362-0950", text("parts-specification.yaml"))


if __name__ == "__main__":
    unittest.main()
