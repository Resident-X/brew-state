#!/usr/bin/env python3
"""The main board's two 9-way harness headers as fitted: the Sherlock footprint with every pin on its harness net, every part on the front
but the test points, no courtyard over either header's, and each clamp on its pin's line at the connector, read from the committed board."""

from __future__ import annotations

import copy
import datetime
import hashlib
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
import locked_copper  # noqa: E402
import pad_nets  # noqa: E402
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
#: The least copper gap a back-side test point off ground keeps to a header ground pad, for a soldering iron between them.
TEST_POINT_GAP = 0.5
#: The one footprint a part on the back may carry: the bare test-point pad.
BACK_FOOTPRINT = "main-board:TestPoint_Pad_D1.0mm_Tight"
#: The net of every pad of the parts the change moved or replaced, taken from the board at fbc5160c.
PAD_NETS = os.path.join(BOARD, "sherlock-header-pad-nets.txt")
#: The board's locked critical-class copper at fbc5160c, with the comparison's changed and added items.
LOCKED = os.path.join(BOARD, "sherlock-header-locked-copper.tsv")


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
        "hardware/sunbeam-em7000/main-board/sherlock-header-pad-nets.txt",
        "hardware/sunbeam-em7000/main-board/sherlock-header-locked-copper.tsv",
        "hardware/sunbeam-em7000/main-board/part-bodies.yaml",
        "hardware/sunbeam-em7000/main-board/",
        "docs/sunbeam-em7000/",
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
                if layer(node) != "F.Cu" and str(node[1]) != BACK_FOOTPRINT]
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


def recorded_pad_nets(body):
    """The pad-net table: {"REFERENCE.NUMBER": the net as the export prints it}, from its PAD lines."""
    found = {}
    for line in body.splitlines():
        if line.startswith("PAD | "):
            _, pad, net = line.split(" | ", 2)
            found[pad] = net
    return found


def pad_net_problems(recorded, tree):
    """Every pad of the recorded parts whose net on the board differs from the table's, or that only one of them has."""
    parts = {pad.rsplit(".", 1)[0] for pad in recorded}
    now = {pad: pad_nets.shown(nets) for pad, nets in pad_nets.layout_nets(tree, LAYOUT).items() if pad.rsplit(".", 1)[0] in parts}
    problems = [f"{pad} is on {now[pad]}, was on {net}" for pad, net in sorted(recorded.items()) if pad in now and now[pad] != net]
    problems += [f"{pad} is not on the board" for pad in sorted(set(recorded) - set(now))]
    problems += [f"{pad} is on the board but not in the table" for pad in sorted(set(now) - set(recorded))]
    return problems


def recorded_locked(body):
    """The locked-copper table: (critical nets, {uuid: (kind, net, digest)}, changed uuids, added uuids, removed uuids)."""
    nets, items, changed, added, removed = set(), {}, set(), set(), set()
    for line in body.splitlines():
        fields = line.split("\t")
        if fields[0] == "CLASS":
            nets.update(fields[2:])
        elif fields[0] == "ITEM":
            items[fields[1]] = tuple(fields[2:5])
        elif fields[0] == "CHANGED":
            changed.add(fields[1])
        elif fields[0] == "ADDED":
            added.add(fields[1])
        elif fields[0] == "REMOVED":
            removed.add(fields[1])
    return nets, items, changed, added, removed


def digest(item):
    return hashlib.sha256(locked_copper.key(item).encode()).hexdigest()[:16]


def locked_copper_comparison(table, tree):
    """The board's critical-class copper against the table, read with the locked-copper check's own reader:
    (problems, changed uuids, added uuids). A problem is a recorded item missing that the table does not name as removed,
    one it names as removed that is still there, one moved to another net or unlocked, or an item on a critical net not
    locked."""
    nets, items, _, _, removed = table
    current = {item["uuid"]: item for item in locked_copper.copper(tree, LAYOUT) if item["net"] in nets}
    problems, changed = [], set()
    for uuid, (kind, net, was) in sorted(items.items()):
        item = current.get(uuid)
        if item is None or item["kind"] != kind:
            if uuid not in removed:
                problems.append(f"MISSING {kind} {uuid} on {net}")
            continue
        if uuid in removed:
            problems.append(f"STILL THERE {kind} {uuid} on {net}, which the table names as removed")
        if item["net"] != net:
            problems.append(f"MOVED {kind} {uuid} from {net} to {item['net']}")
        if digest(item) != was:
            changed.add(uuid)
    problems += [f"UNLOCKED {item['kind']} {uuid} on {item['net']}" for uuid, item in sorted(current.items()) if not item["locked"]]
    return problems, changed, set(current) - set(items)


#: The mated plug, housing 35507-0900, in the header's own coordinates: below its latch lever's thumb pad it reaches no
#: further than its hooks, 2.80 mm from the pin row on the bump side (-y); the thumb pad reaches the part-body table's
#: access zone, from THUMB_FLOOR up to the mated height. Molex SD-35507-001 revision G2 and SD-35362-002 revision F3.
HOOK_REACH = -2.80
THUMB_FLOOR = 7.25
#: The lowest the hooks stand above the board (mm), SD-35507-001 as the record reads it, and the least a plug's floor
#: must stand above a part it overlaps, or lies within HOOK_NEAR of in plan, which the courtyard figures are only a proxy for.
HOOK_FLOOR = 0.7
MIN_SEPARATION = 0.2
HOOK_NEAR = 0.2
#: The most each part under a header's thumb pad rises above the board (mm), from its package's maximum.
HEIGHTS = {"Diode_SMD:D_SOD-882": 0.5, "Diode_SMD:D_SOD-323": 1.1, "Package_TO_SOT_SMD:SOT-23": 1.2,
           "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm": 1.2, "Resistor_SMD:R_0603_1608Metric": 0.55,
           "Capacitor_SMD:C_0402_1005Metric": 0.55}
#: The neighbouring headers whose plugs, JST XH housings, sit within their own header's body.
PLUGGED = ("J523", "J761")


def test_point_ground_gaps(tree):
    """The copper gap of every back-side test point not on ground to every ground pad of J791 and J821: [(test point, header, pad, gap)]."""
    table = board_geometry.net_table(tree)
    found = []
    for name, node in sorted(footprints(tree).items()):
        if layer(node) != "B.Cu" or not name.startswith("TP"):
            continue
        for tp in board_geometry.footprint_pads(node, table):
            if tp.net == "GND":
                continue
            radius = tp.size[0] / 2
            for header in HEADERS:
                for pad in board_geometry.footprint_pads(footprints(tree)[header], table):
                    if pad.net == "GND" and pad.on("B.Cu"):
                        found.append((name, header, pad.number, pad.distance(tp.centre) - radius))
    return found


def bodies():
    return record("part-bodies.yaml")["footprints"]


def placed_box(node, rect):
    """A footprint-coordinate rectangle (x0, y0, x1, y1) as the box it covers on the board."""
    at = board_geometry.placement(node, "a footprint")
    x0, y0, x1, y1 = rect
    points = [board_geometry.placed(point, at) for point in ((x0, y0), (x1, y1), (x0, y1), (x1, y0))]
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def gap(one, other):
    """The least distance between two boxes; negative by the smaller overlap where they overlap with area."""
    across, along = overlap(one, other)
    if across > 0 and along > 0:
        return -min(across, along)
    return (max(-across, 0) ** 2 + max(-along, 0) ** 2) ** 0.5


def neighbour_body(node, table):
    """A plugged neighbour header's body, which holds its plug: its part-body rectangles, else its fabrication rectangle."""
    entry = table.get(str(node[1]))
    if entry:
        rects = [(r["x0"], r["y0"], r["x1"], r["y1"]) for r in entry["rects"]]
    else:
        rects = [tuple(c for key in ("start", "end") for c in board_geometry.xy(sexpr.child(item, key), "a fabrication corner"))
                 for item in sexpr.children(node, "fp_rect") if str(sexpr.child(item, "layer")[1]) == "F.Fab"]
    boxes = [placed_box(node, rect) for rect in rects]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def mated_plug_clearances(tree, table, heights=HEIGHTS):
    """Each header's mated plug against its neighbours: (problems, figures). Below the thumb pad the plug must clear
    every other front part's courtyard, and each plugged neighbour header's body; every part the thumb pad passes over
    must have a known height below the pad. The figures are the least gaps, with the parts at that gap, keyed
    (header, kind): "courtyard" below the thumb pad to any courtyard, "plug" to a plugged neighbour's body, "under" the
    least height the pad stands above a part it passes over, and "beside" the thumb pad to a courtyard it does not."""
    parts = footprints(tree)
    problems, figures = [], {}
    for header in HEADERS:
        node = parts[header]
        zone = next(z for z in table[str(node[1])]["access_zones"] if z["name"] == "mated plug")
        lower = placed_box(node, (zone["x0"], HOOK_REACH, zone["x1"], zone["y1"]))
        thumb = placed_box(node, (zone["x0"], zone["y0"], zone["x1"], HOOK_REACH))
        courtyard, plug, under, beside, hooks = [], [], [], [], []
        for reference, other in sorted(parts.items()):
            if reference == header or layer(other) != "F.Cu":
                continue
            box = courtyard_box(other)
            if box is None:
                origin = board_geometry.placement(other, "a footprint")[:2]
                reach = (min(lower[0], thumb[0]) - 1, min(lower[1], thumb[1]) - 1, max(lower[2], thumb[2]) + 1, max(lower[3], thumb[3]) + 1)
                if reach[0] <= origin[0] <= reach[2] and reach[1] <= origin[1] <= reach[3]:
                    problems.append(f"{reference} stands by {header}'s plug with no courtyard")
            if box is not None:
                courtyard.append((round(gap(lower, box), 3), reference))
                if reference not in PLUGGED and gap(lower, box) <= HOOK_NEAR:
                    height = heights.get(str(other[1]))
                    if height is None:
                        problems.append(f"{reference} stands by {header}'s plug hooks with no known height")
                    elif HOOK_FLOOR - height < MIN_SEPARATION - 1e-9:
                        problems.append(f"{reference}, {height} mm high, is within {MIN_SEPARATION} mm of {header}'s plug hooks at {HOOK_FLOOR} mm")
                    else:
                        hooks.append((round(HOOK_FLOOR - height, 3), reference))
                if min(overlap(thumb, box)) > 1e-6:
                    height = heights.get(str(other[1]))
                    if height is None:
                        problems.append(f"{reference} stands under {header}'s plug thumb pad with no known height")
                    elif height >= THUMB_FLOOR:
                        problems.append(f"{reference}, {height} mm high, meets {header}'s plug thumb pad at {THUMB_FLOOR} mm")
                    elif THUMB_FLOOR - height < MIN_SEPARATION - 1e-9:
                        problems.append(f"{reference}, {height} mm high, is within {MIN_SEPARATION} mm of {header}'s plug thumb pad at {THUMB_FLOOR} mm")
                    else:
                        under.append((round(THUMB_FLOOR - height, 3), reference))
                else:
                    beside.append((round(gap(thumb, box), 3), reference))
            if reference in PLUGGED:
                plug.append((round(gap(lower, neighbour_body(other, table)), 3), reference))
        for kind, found in (("courtyard", courtyard), ("plug", plug), ("under", under), ("beside", beside), ("hooks", hooks)):
            if not found:
                continue
            least = min(g for g, _ in found)
            figures[(header, kind)] = (least, tuple(r for g, r in found if g == least))
            if kind in ("courtyard", "plug") and least <= 0:
                problems.append(f"{header}'s mated plug meets {', '.join(r for g, r in found if g == least)} ({kind}, {least} mm)")
    return problems, figures


def set_reference(node, reference):
    for prop in sexpr.children(node, "property"):
        if str(prop[1]) == "Reference":
            prop[2] = reference


#: Every main-board and machine record a later change could name the PH 9-way part in: the board folder's own files,
#: its schematic sheet sources, and the machine folder's documents and their templates.
RECORD_FOLDERS = (BOARD, os.path.join(BOARD, "sheets"), os.path.join(REPO, "docs", "sunbeam-em7000"),
                  os.path.join(REPO, "docs", "sunbeam-em7000", "templates"))
RECORD_SUFFIXES = (".md", ".yaml", ".kicad_sch", ".kicad_pcb", ".kicad_sym", ".tmpl", ".txt")
#: The JST PH 9-way header and housing: the header, its catalogue number and the housing.
PH_PART = re.compile(r"B9B-PH|PHR-9|C157968")
#: The one citation of C157968 that names a document, not a part: JST's PH catalogue as LCSC serves it.
PH_CITATION = "the copy LCSC serves for C157968"
#: A record whose opening is a dated annotation that its rows record the PH part their round reviewed.
ANNOTATED_HEAD = "**Annotated 2026-12-20 (the Sherlock headers).**"
#: Records of what was, not what is fitted: the change's own record of what it replaced, and the review folders' file lists.
HISTORY = ("sherlock-header-record.md", "independent-review-folders.tsv")
DATED_ANNOTATION = re.compile(r"\*(Annotated|Settled) \d{4}-\d{2}-\d{2}")
DATED_COMMENT = re.compile(r"^\s*# \d{4}-\d{2}-\d{2}")


def live_lines(name, body):
    """Each (number, line) of a record outside a dated passage: a markdown line carrying a dated annotation, or a comment
    entry opening with its date and its continuation lines."""
    if os.path.basename(name) in HISTORY or ANNOTATED_HEAD in body[:2000]:
        return
    dated = False
    for number, line in enumerate(body.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("#") and not name.endswith((".md", ".tmpl")):
            dated = bool(DATED_COMMENT.match(line)) or (dated and not re.match(r"^\s*# \S", line))
        else:
            dated = False
        if not (dated or DATED_ANNOTATION.search(line)):
            yield number, line


def ph_part_mentions(name, body):
    """Each line of a record that names the PH 9-way part outside a dated passage."""
    return [f"{name}:{number}: {line.strip()[:120]}" for number, line in live_lines(name, body)
            if PH_PART.search(line.replace(PH_CITATION, ""))]


STALE_SPACING = re.compile(r"1\.25 ?mm|0\.75 ?mm drill")
HEADER_REF = re.compile(r"J791|J821")


def stale_hole_figures(name, body):
    """Each live line that gives J791 or J821 the PH header's 1.25 mm hole spacing or 0.75 mm drill: a figure counts when
    J791 or J821 stands within its clause, the 40 characters before it back to the last ';' or '.', or the 25 after it up to the next ';', '.', '|' or ')'."""
    found = []
    for number, line in live_lines(name, body):
        for hit in STALE_SPACING.finditer(line):
            before = re.split(r"[;.]", line[max(0, hit.start() - 40):hit.start()])[-1]
            if HEADER_REF.search(before) or HEADER_REF.search(re.split(r"[;.|)]", line[hit.end():hit.end() + 25])[0]):
                found.append(f"{name}:{number}: {line.strip()[:120]}")
                break
    return found


def records():
    """Each record in the record folders: (path from the repository, text)."""
    for folder in RECORD_FOLDERS:
        for entry in sorted(os.listdir(folder)):
            path = os.path.join(folder, entry)
            if entry.endswith(RECORD_SUFFIXES) and os.path.isfile(path):
                with open(path, encoding="utf-8") as handle:
                    yield os.path.relpath(path, REPO), handle.read()


class SherlockHeaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = board()

    def test_both_headers_are_the_sherlock_footprint_and_every_pin_keeps_its_harness_net(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C2: J791 and J821 carry Molex 35362-0950 on a footprint whose holes are drilled 0.80 ±0.05 mm and whose courtyard and fabrication outline enclose the body including its end ears and lock bumps, at the back-face and bump-face offsets read from the maker's drawing SD-35362-002, with how each offset was read stated. Each header keeps its present rotation, its pin 1 sits where its harness pin map puts it, and its bump face points the way the drawing's chirality requires for that pin 1. Every pin keeps its net. The board's part-body table carries the header's entry read from the same drawing, body height and mated height included, in place of the PH header's. The check of each figure against the drawing, the footprint's and the part-body entry's, is stated in the leaf's record. Out of scope: the other connectors.
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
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
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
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
        # the back side admits the test-point footprint only, whatever a part is called: a clamp named as a test point and
        # turned to the back is found
        renamed = copy.deepcopy(self.tree)
        clamp = footprints(renamed)["R827"]
        set_reference(clamp, "TP999")
        sexpr.child(clamp, "layer")[1] = "B.Cu"
        self.assertIn("TP999 is on the back", placement_problems(renamed))

    def test_each_clamp_stands_on_its_pins_line_on_the_front_with_no_via_or_branch_between(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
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

    def test_every_pad_of_the_moved_and_replaced_parts_is_on_the_net_it_was_on_before_the_change(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        table = recorded_pad_nets(text("sherlock-header-pad-nets.txt"))
        # the table holds every pad of every part the change moved or replaced, taken from the board before the change
        self.assertEqual({pad.rsplit(".", 1)[0] for pad in table}, set(HEADERS) | set(CLAMPS) | set(MOVED))
        self.assertEqual(len(table), 56)
        self.assertEqual(pad_net_problems(table, self.tree), [])
        # a near miss: one pad's net swapped in a copy of the board, and a pad the table lacks, are each found
        swapped = copy.deepcopy(self.tree)
        names = {str(n[1]): n for n in sexpr.children(swapped, "net")}
        pad = next(p for p in sexpr.children(footprints(swapped)["R803"], "pad") if str(p[1]) == "1")
        sexpr.child(pad, "net")[1:] = [names["GND"][1], "GND"] if len(sexpr.child(pad, "net")) > 2 else ["GND"]
        self.assertEqual(len(pad_net_problems(table, swapped)), 1)
        self.assertTrue(pad_net_problems(table, swapped)[0].startswith("R803.1 is on GND, was on "))
        short = dict(table)
        short.pop("D791.2")
        self.assertEqual(pad_net_problems(short, self.tree), ["D791.2 is on the board but not in the table"])

    def test_the_locked_critical_copper_compared_with_the_board_before_names_every_changed_item_and_none_is_unlocked_or_missing(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        table = recorded_locked(text("sherlock-header-locked-copper.tsv"))
        nets, items, changed, added, removed = table
        self.assertEqual((len(items), len(nets)), (1753, 130))
        self.assertEqual((len(changed), len(added), len(removed)), (48, 288, 257))
        self.assertLessEqual(removed, set(items))
        problems, now_changed, now_added = locked_copper_comparison(table, self.tree)
        self.assertEqual(problems, [])
        self.assertEqual(now_changed, changed)
        self.assertEqual(now_added, added)
        # near misses, each in a copy of the board: an item unlocked, an item deleted, and a locked item moved that the
        # comparison does not name
        segments = [n for n in sexpr.children(self.tree, "segment") if str(sexpr.child(n, "uuid")[1]) in items
                    and str(sexpr.child(n, "uuid")[1]) not in changed]
        # a removal the table does not name is found, and so is one it names that did not happen
        unnamed = (nets, items, changed, added, removed - {min(removed)})
        self.assertEqual([p.split()[0] for p in locked_copper_comparison(unnamed, self.tree)[0]], ["MISSING"])
        target = str(sexpr.child(segments[0], "uuid")[1])
        unlocked = copy.deepcopy(self.tree)
        node = next(n for n in sexpr.children(unlocked, "segment") if str(sexpr.child(n, "uuid")[1]) == target)
        node.remove(sexpr.child(node, "locked"))
        self.assertTrue(any(p.startswith("UNLOCKED") and target in p for p in locked_copper_comparison(table, unlocked)[0]))
        deleted = copy.deepcopy(self.tree)
        deleted.remove(next(n for n in sexpr.children(deleted, "segment") if str(sexpr.child(n, "uuid")[1]) == target))
        self.assertTrue(any(p.startswith("MISSING") and target in p for p in locked_copper_comparison(table, deleted)[0]))
        untrue = (nets, items, changed, added, removed | {target})
        self.assertTrue(any(p.startswith("STILL THERE") and target in p for p in locked_copper_comparison(untrue, self.tree)[0]))
        moved = copy.deepcopy(self.tree)
        node = next(n for n in sexpr.children(moved, "segment") if str(sexpr.child(n, "uuid")[1]) == target)
        sexpr.child(node, "end")[1] = str(float(sexpr.child(node, "end")[1]) + 0.05)
        self.assertEqual(locked_copper_comparison(table, moved)[1], changed | {target})

    def test_every_back_side_test_point_off_ground_keeps_half_a_millimetre_of_copper_gap_to_the_headers_ground_pads(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        gaps = test_point_ground_gaps(self.tree)
        self.assertTrue(any(name == "TP835" and header == "J821" for name, header, _, _ in gaps))
        self.assertEqual([g for g in gaps if g[3] < TEST_POINT_GAP], [])
        # near miss, in a copy of the board: TP835 put back 0.30 mm east, a 0.2 mm gap too narrow to hand-solder, is found
        moved = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(moved)["TP835"], "at")
        at[1] = str(float(at[1]) + 0.3)
        narrow = [g for g in test_point_ground_gaps(moved) if g[3] < TEST_POINT_GAP]
        self.assertEqual([(n, h, p) for n, h, p, _ in narrow], [("TP835", "J821", "9")])

    def test_each_mated_plug_clears_every_neighbouring_part_and_every_neighbouring_headers_plug(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        table = bodies()
        problems, figures = mated_plug_clearances(self.tree, table)
        self.assertEqual(problems, [])
        clamps791 = tuple(f"D79{i}" for i in range(1, 9))
        clamps821 = tuple(f"D82{i}" for i in range(2, 7))
        # the least clearances the leaf's record states, each a boundary the plug stands at
        self.assertEqual(figures, {
            ("J791", "courtyard"): (0.113, clamps791), ("J791", "plug"): (0.823, ("J761",)),
            ("J791", "under"): (6.75, clamps791), ("J791", "beside"): (0.323, ("J761",)),
            ("J791", "hooks"): (0.2, clamps791), ("J821", "hooks"): (0.2, clamps821),
            ("J821", "courtyard"): (0.001, clamps821), ("J821", "plug"): (0.799, ("J523",)),
            ("J821", "under"): (6.05, ("Q823",)), ("J821", "beside"): (0.313, ("J570",))})
        record_text = text("sherlock-header-record.md")
        for figure in ("0.113", "0.823", "6.75", "0.323", "0.001", "0.799", "6.05", "0.313"):
            self.assertTrue(figure in record_text, figure)
        # the plug's reach is the part-body table's access zone, read from the housing drawing
        zone = table[FOOTPRINT]["access_zones"][0]
        self.assertEqual((zone["name"], zone["y0"], zone["y1"], zone["height_mm"]), ("mated plug", -3.45, 2.95, 8.5))
        # near misses at each boundary: a clamp moved 0.114 mm onto J791's hooks, a key clamp 0.002 mm onto J821's,
        # J523 moved 0.80 mm onto J821's plug, a tall part under a thumb pad, and a part of unknown height under one
        for reference, axis, step, found in (("D795", 1, -0.114, "J791's mated plug meets D795 (courtyard"),
                                             ("D824", 1, -0.002, "J821's mated plug meets D824 (courtyard"),
                                             ("J523", 1, 0.80, "J821's mated plug meets J523 (plug")):
            with self.subTest(near_miss=reference):
                pushed = copy.deepcopy(self.tree)
                at = sexpr.child(footprints(pushed)[reference], "at")
                at[axis] = str(round(float(at[axis]) + step, 4))
                self.assertTrue(any(p.startswith(found) for p in mated_plug_clearances(pushed, table)[0]),
                                mated_plug_clearances(pushed, table)[0])
        # and just short of the boundary the clamp still clears
        pushed = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(pushed)["D795"], "at")
        at[1] = str(round(float(at[1]) - 0.112, 4))
        self.assertEqual(mated_plug_clearances(pushed, table)[0], [])
        tall = dict(HEIGHTS, **{"Package_TO_SOT_SMD:SOT-23": THUMB_FLOOR})
        self.assertIn("Q823, 7.25 mm high, meets J821's plug thumb pad at 7.25 mm", mated_plug_clearances(self.tree, table, tall)[0])
        unknown = {k: v for k, v in HEIGHTS.items() if k != "Diode_SMD:D_SOD-882"}
        self.assertIn("D791 stands under J791's plug thumb pad with no known height", mated_plug_clearances(self.tree, table, unknown)[0])
        # the courtyard gap is a plan-view proxy: the hooks (0.7 mm up) stand 0.2 mm over the 0.5 mm clamps beside them
        taller = dict(HEIGHTS, **{"Diode_SMD:D_SOD-882": 0.55})
        self.assertIn("D822, 0.55 mm high, is within 0.2 mm of J821's plug hooks at 0.7 mm", mated_plug_clearances(self.tree, table, taller)[0])
        level = dict(HEIGHTS, **{"Diode_SMD:D_SOD-882": HOOK_FLOOR})
        self.assertIn("D822, 0.7 mm high, is within 0.2 mm of J821's plug hooks at 0.7 mm", mated_plug_clearances(self.tree, table, level)[0])
        # a front part beside a plug with no courtyard is refused, not skipped
        stripped = copy.deepcopy(self.tree)
        node = footprints(stripped)["D795"]
        for kind in ("fp_rect", "fp_line", "fp_poly"):
            for item in list(sexpr.children(node, kind)):
                if str(sexpr.child(item, "layer")[1]) == "F.CrtYd":
                    node.remove(item)
        self.assertIsNone(courtyard_box(node))
        self.assertIn("D795 stands by J791's plug with no courtyard", mated_plug_clearances(stripped, table)[0])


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

    def test_no_live_record_names_the_jst_ph_nine_way_header_or_its_housing(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C4: The parts specification, catalogue extract, schematic, generated component documents and the board's records give the 9-way part as Molex 35362-0950, fitted by the owner with no catalogue number on either position, and name C563771 as the catalogue entry read, with its stock, price and lifecycle status read at build and dated, and give C791 as its 0402 catalogue part with its stock read at build and dated. They give each moved part at its new position wherever a position is recorded. The component documents' check passes on the regenerated documents. No record names the JST PH 9-way header or its housing for J791 or J821. Out of scope: records of other connectors.
        found = [line for name, body in records() for line in ph_part_mentions(name, body)]
        self.assertEqual(found, [])
        # the scan reaches the records the criterion names
        names = {name for name, _ in records()}
        for name in ("parts-specification.yaml", "catalogue-extract.yaml", "schematic-spec.yaml", "fabrication-notes.md",
                     "730-gauge-drive.kicad_sch", "main-board.kicad_pcb", "sheets/730-gauge-drive.yaml"):
            self.assertIn(f"hardware/sunbeam-em7000/main-board/{name}", names)
        self.assertIn("docs/sunbeam-em7000/connector-pinouts.md", names)
        # near misses: the header, the housing or the catalogue number put back on a live line, or in a comment that is
        # not a dated entry, are each found; the same words in a dated annotation, a dated comment entry, a record opened
        # by the dated annotation or the change's own record are history and pass
        for line in ("    mpn: B9B-PH-K-S", "| J821 | housing PHR-9 |", "    lcsc: C157968", "# J791: maker JST; MPN B9B-PH-K-S"):
            with self.subTest(live=line):
                self.assertEqual(len(ph_part_mentions("parts-specification.yaml", f"positions:\n{line}\n")), 1)
        self.assertEqual(ph_part_mentions("open-items.md", "| CON2 | B9B-PH-K | *Settled 2026-12-20: Sherlock |\n"), [])
        self.assertEqual(ph_part_mentions("catalogue-extract.yaml",
                                          "# 2026-12-20, J791 moves from C157968\n#   (JST B9B-PH-K-S) to C563771\nentries:\n"), [])
        self.assertEqual(len(ph_part_mentions("catalogue-extract.yaml",
                                              "# 2026-12-20, J791 moves\n# C157968 still fitted\n")), 1)
        self.assertEqual(ph_part_mentions("layout-review.md", f"{ANNOTATED_HEAD} Rows name B9B-PH-K-S.\n"), [])
        self.assertEqual(ph_part_mentions("hardware/x/sherlock-header-record.md", "in place of B9B-PH-K-S\n"), [])
        self.assertEqual(len(ph_part_mentions("layout-plan.md", "J821 is the B9B-PH-K-S header\n")), 1)
        self.assertEqual(ph_part_mentions("connector-pinouts.md", "JST's PH catalogue, the copy LCSC serves for C157968\n"), [])

    def test_no_live_record_gives_either_header_the_ph_hole_spacing_or_drill(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C5: The separation basis record's same-connector hole spacing entries for J791 and J821 each state 1.20 mm, give the 0.80 mm drill of the maker's drawing as their reason, and carry the date of the owner's re-acceptance, and the record's header note states the change from 1.25 mm. An entry for J791 or J821 left at 1.25 mm, or one without the re-acceptance date, fails. The pre-order check passes both headers' hole spacing against the record. Out of scope: entries of other connectors.
        found = [line for name, body in records() for line in stale_hole_figures(name, body)]
        self.assertEqual(found, [])
        # near misses: either header given 1.25 mm or the 0.75 mm drill on a live line is found, before or after the figure
        for line in ("The plated-hole pairs at 1.25 mm (J791, J821 and J861) and at 1.15 mm",
                     "J791, J821 and J861 keep the 0.75 mm drill and 1.25 mm. |",
                     "| J821 | holes at the 0.75 mm drill |",
                     "J791 holes 1.25 mm apart"):
            with self.subTest(live=line):
                self.assertEqual(len(stale_hole_figures("layout-plan.md", line + "\n")), 1)
        # the J861 figure, the headers' own 1.20 mm, a dated annotation and a dated comment entry pass
        for name, body in (("fabrication-notes.md", "at 1.20 mm (J791 and J821, drilled 0.80 mm), at 1.25 mm (J861) and at 1.15 mm\n"),
                           ("layout-plan.md", "J791 and J821 are drilled 0.80 mm with 1.20 mm; J861 alone keeps the 0.75 mm drill and 1.25 mm. |\n"),
                           ("layout-plan.md", "J861 keeps 1.25 mm. J791 and J821 stand at 1.20 mm\n"),
                           ("open-items.md", "J791 held 1.25 mm *Settled 2026-12-20: Sherlock |\n"),
                           ("separation-basis.yaml", "# 2026-12-20, J791 and J821 left 1.25 mm\n#   for 1.20 mm\nentries:\n")):
            with self.subTest(passing=body):
                self.assertEqual(stale_hole_figures(name, body), [])


if __name__ == "__main__":
    unittest.main()
