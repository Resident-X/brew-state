"""The main board's seven dual Schottky clamps (three BAS70W-04 on the thermistor inputs, four BAT54SW,115 on the I2C lines), R301 and the board's assembled side, read from the committed board and records as the solution's criteria state them."""
from __future__ import annotations

import collections
import contextlib
import copy
import itertools
import json
import datetime
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import board_check  # noqa: E402
import board_geometry  # noqa: E402
import locked_copper  # noqa: E402
import sexpr  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
FOLDER = os.path.join("hardware", "sunbeam-em7000", "main-board")
BOARD = os.path.join(REPO, FOLDER)
PROJECT = os.path.join(FOLDER, "main-board.kicad_pro")
LAYOUT = os.path.join(BOARD, "main-board.kicad_pcb")

THERMISTOR_CLAMPS = ("D502", "D504", "D506")
I2C_CLAMPS = ("D523", "D524", "D527", "D528")
CLAMPS = THERMISTOR_CLAMPS + I2C_CLAMPS
#: The clamps of the analogue fallback dividers: the BAS70W-04 too, and none of the seven.
DIVIDER_CLAMPS = ("D532", "D533", "D534")
OLD_NUMBER = "C47546"
FOOTPRINT = "SOT-323_SC-70"
#: Each clamp's supply net and signal node, as the schematic carries them; pad 1 is GND on all seven.
SUPPLY = {"D502": "+3V3A", "D504": "+3V3A", "D506": "+3V3A", "D523": "+3V3", "D524": "+3V3", "D527": "+3V3", "D528": "+3V3"}
SIGNAL = {"D502": "NTC_COF", "D504": "NTC_STM", "D506": "NTC_WAND", "D523": "STM_SCL", "D524": "STM_SDA",
          "D527": "BREW_SCL", "D528": "BREW_SDA"}
FRONT = ("D502", "D506", "R301")
#: How near a poured zone's filled copper must come to a pad, in mm, to touch it.
FILL_CONTACT_MM = 0.01
KEEP_CLEAR_MM = 10.0

#: What a clamp part is and what its maker's sheet states: the fields the board and records carry (value, maker's number, catalogue
#: number, rating text), the clamps of the seven that carry it, the other positions that may name its number, and per diode the VF
#: maxima by IF, the IR maximum with its test condition, the capacitance maximum, VR, IF and the package's power.
Part = collections.namedtuple("Part", "value mpn lcsc rating clamps others vf_max_v ir_max_a ir_condition cd_max_f vr_max_v if_max_a ptot_mw")
#: Nexperia BAT54W series, product data sheet, Rev. 3, 20 November 2012
#: (https://www.lcsc.com/datasheet/lcsc_datasheet_2407241045_Nexperia-BAT54SW-115_C78606.pdf, the file behind it
#: datasheet.lcsc.com/datasheet/pdf/2d3d1fa2dfdc64e7bd0483bee1291320.pdf, 10 pages, read with pdftotext).
#: Table 7 (page 4), per diode, Tamb = 25 degC, pulse test tp <= 300 us, delta <= 0.02: VF maxima by IF, IR at VR = 25 V, Cd at 1 MHz, VR = 1 V.
#: Table 5 (page 3), limiting values: VR and IF per diode; Ptot per device, one diode loaded, Tamb <= 25 degC, on FR4 with single-sided copper.
#: Table 2 (page 2), the BAT54SW pinning: pin 1 anode of diode 1, pin 2 cathode of diode 2, pin 3 cathode of diode 1 and anode of diode 2.
BAT54SW = Part("BAT54SW", "BAT54SW,115", "C78606", "dual series Schottky 30V 200mA", I2C_CLAMPS, (),
               {0.1e-3: 0.240, 1e-3: 0.320, 10e-3: 0.400, 30e-3: 0.500, 100e-3: 0.800}, 2e-6, "25 V, 25 degC", 10e-12, 30.0, 0.2, 200.0)
#: Jiangsu Changjiang Electronics Technology (JCET, www.cj-elec.com; the catalogue's maker name is Jiangsu Changjing), "BAS70W/-04/-05/-06
#: Schottky barrier diode, SOT-323 Plastic-Encapsulate Diodes", revision "E,Oct,2015", 4 pages, the sheet LCSC serves for C77309
#: (file sha256 d7767cbab9cdc9306085bfafb71bf16cc9614b09c1908db534962c1394db7a70, read with pdftotext and page 2's curves from the PDF's own vectors).
#: Page 1, "Electrical characteristics", Ta = 25 degC: VF at most 410 mV at IF = 1 mA and 1000 mV at 15 mA; IR at most 100 nA at VR = 50 V; CD at most 2 pF at VR = 0 V, f = 1 MHz.
#: Page 1, "Maximum ratings", Ta = 25 degC: VR 70 V; IF, forward continuous current, 70 mA; PD 200 mW.
#: Page 1, the BAS70W-04 circuit drawing: pin 1 the anode of diode 1, pin 2 the cathode of diode 2, pin 3 the node between them, as the BAT54SW.
BAS70W = Part("BAS70W-04", "BAS70W-04", "C77309", "dual series Schottky 70V 70mA", THERMISTOR_CLAMPS, DIVIDER_CLAMPS,
              {1e-3: 0.410, 15e-3: 1.000}, 100e-9, "50 V, 25 degC", 2e-12, 70.0, 0.07, 200.0)
PARTS = (BAS70W, BAT54SW)
PART_OF = {reference: part for part in PARTS for reference in part.clamps}
#: The BAS70W-04 sheet's page 2, "Reverse Characteristics" (typical, pulsed), the only word it has on leakage at temperature: A at
#: {reverse volts: (at 25 degC, at 100 degC)}, the middle of the drawn line. The curves start at 1 V.
BAS70W_CURVE_A = {1.0: (0.00998e-6, 1.51e-6), 3.0: (0.0118e-6, 1.77e-6)}
BAS70W_CURVE_DEGC = (25.0, 100.0)
#: The width of that drawn line, 0.96 pt where a decade of current is 33.6 pt, as a share of the current: how far apart two readings of one curve may lie.
CURVE_LINE_SHARE = 10 ** (0.96 / 33.6) - 1
#: The two parts' pinning, the same in both sheets.
SHEET_PINS = {"1": "anode (diode 1)", "2": "cathode (diode 2)", "3": "common"}
#: The names the repository's BAT54S-family symbol gives those functions (its pin names in KiCad's netlist: A, K, COM).
SYMBOL_PIN_OF_FUNCTION = {"anode (diode 1)": "A", "cathode (diode 2)": "K", "common": "COM"}
#: The room a deck's diode model, fitted to the sheet's VF maxima, may sit below one in volts (rounding of the fit).
FIT_ROOM_V = 0.001
THERMAL_VOLTAGE_V = 0.025852
#: The circuit each thermistor clamp deck states: the lead at 5.25 V through a 1 kohm resistor.
CROSS_SHORT_V, SERIES_OHM = 5.25, 1000.0


# --- Reading the board and the records --------------------------------------------------------


UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/controller-part.yaml",
        "hardware/sunbeam-em7000/main-board/*",
        "hardware/sunbeam-em7000/main-board/bring-up/*",
        "hardware/sunbeam-em7000/main-board/circuit-proof/*",
        "hardware/sunbeam-em7000/main-board/circuit-proof/rejected-single-inverter/*",
        "hardware/sunbeam-em7000/main-board/layout-chain/*",
        "hardware/sunbeam-em7000/main-board/main-board.pretty/*",
        "hardware/sunbeam-em7000/main-board/sheets/*",
        "hardware/sunbeam-em7000/main-board/signal-study/*",
        "hardware/sunbeam-em7000/main-board/signal-study/decks/*",
        "hardware/sunbeam-em7000/main-board/signal-study/fd/cap2d.c",
        "hardware/sunbeam-em7000/main-board/spec-tools/*",
    ],
    "committed": [
        "hardware/sunbeam-em7000/separation-basis.yaml",
    ],
    "tools": [
        "git",
        "kicad",
        "python",
    ],
}


def read_tree(path=LAYOUT):
    with open(path, encoding="utf-8") as handle:
        return sexpr.parse_one(handle.read())


def footprints(tree):
    return board_check.board_footprints(tree)


def layer_of(footprint):
    layer = sexpr.child(footprint, "layer")
    return str(layer[1]) if layer is not None and len(layer) > 1 else "F.Cu"


def properties(footprint):
    found = {}
    for prop in sexpr.children(footprint, "property"):
        if len(prop) > 2:
            found[str(prop[1])] = str(prop[2])
    return found


def library_item(footprint):
    return str(footprint[1]).split(":")[-1]


def pads_of(tree, reference):
    return board_geometry.footprint_pads(footprints(tree)[reference], board_geometry.net_table(tree))


def pad_nets(tree, reference):
    return {pad.number: pad.net for pad in pads_of(tree, reference)}


def bare(net):
    """A net's name without the sheet path KiCad puts before a sheet-local one."""
    return net.rsplit("/", 1)[-1]


def read_text(*parts):
    with open(os.path.join(BOARD, *parts), encoding="utf-8") as handle:
        return handle.read()


def record(name):
    yaml = board_check.require_yaml()
    return board_check.strict_yaml(yaml, read_text(name))


def kicad_cli():
    found = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli")
    if not found:
        raise RuntimeError("kicad-cli is needed to read the schematic's netlist: set KICAD_CLI to it")
    return found


def schematic_netlist():
    """KiCad's own netlist of the main board's schematic: the parts and the nets as the schematic draws them."""
    with tempfile.TemporaryDirectory() as work:
        out = os.path.join(work, "board.net")
        done = subprocess.run([kicad_cli(), "sch", "export", "netlist", "--format", "kicadsexpr", "-o", out,
                               os.path.join(BOARD, "main-board.kicad_sch")], capture_output=True, text=True, timeout=240)
        if done.returncode != 0 or not os.path.isfile(out):
            raise RuntimeError(f"kicad-cli could not export the netlist: {done.stderr or done.stdout}")
        with open(out, encoding="utf-8") as handle:
            return sexpr.parse_one(handle.read())


_NETLIST_CACHE = []


def cached_netlist():
    """The schematic's netlist, exported once for the whole module."""
    if not _NETLIST_CACHE:
        _NETLIST_CACHE.append(schematic_netlist())
    return _NETLIST_CACHE[0]


def schematic_parts(netlist):
    """Each part of the netlist by reference: its footprint, description and the fields it carries."""
    parts = {}
    for group in board_check.walk(netlist, "components"):
        for comp in sexpr.children(group, "comp"):
            ref = str(sexpr.child(comp, "ref")[1])
            fields = {}
            for field in sexpr.children(sexpr.child(comp, "fields") or [], "field"):
                name = sexpr.child(field, "name")
                if name is not None and len(field) > 2:
                    fields[str(name[1])] = str(field[2])
            footprint = sexpr.child(comp, "footprint")
            description = sexpr.child(comp, "description")
            parts[ref] = {"footprint": str(footprint[1]) if footprint is not None else "",
                          "description": str(description[1]) if description is not None and len(description) > 1 else "",
                          "fields": fields}
    return parts


def schematic_pin_nets(netlist):
    """(reference, pin number) -> the net the schematic gives that pin."""
    nets = {}
    for name, pins in board_check.schematic_pin_nodes(netlist).items():
        for pin in pins:
            nets[(pin.ref, pin.pin)] = name
    return nets


def tracked_files():
    done = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True)
    return done.stdout.split("\n")


def design():
    return board_check.Design(PROJECT)


def repository():
    return board_check.Repository(REPO, tracked_files())


# --- The checks, each a function of what it reads so a synthetic fault can be fed to it --------------


def assembled_on_back(tree):
    """The assembled surface-mount parts standing on B.Cu: not left out of the position file, not a fiducial."""
    found = []
    for reference, footprint in footprints(tree).items():
        attributes = sexpr.child(footprint, "attr") or []
        if layer_of(footprint) == "B.Cu" and "smd" in attributes and "exclude_from_pos_files" not in attributes \
                and not board_check.fiducial_pads(footprint):
            found.append(reference)
    return sorted(found)


def back_fiducials(tree):
    return sorted(reference for reference, footprint in footprints(tree).items()
                  if layer_of(footprint) == "B.Cu" and board_check.fiducial_pads(footprint))


def back_non_test_points(tree):
    """The footprints on B.Cu that are not a test point pad."""
    return sorted(reference for reference, footprint in footprints(tree).items()
                  if layer_of(footprint) == "B.Cu" and not library_item(footprint).startswith("TestPoint_Pad"))


def side_problems(tree):
    problems = [f"{reference} is an assembled surface-mount part on B.Cu" for reference in assembled_on_back(tree)]
    problems += [f"{reference} is on B.Cu and is not a test point pad" for reference in back_non_test_points(tree)]
    problems += [f"{reference} is a fiducial on the back side" for reference in back_fiducials(tree)]
    problems += [f"{reference} is not on F.Cu" for reference in FRONT if layer_of(footprints(tree)[reference]) != "F.Cu"]
    problems += [f"{v.rule}: {v.location}" for v in board_check.missing_fiducials(design(), tree)]
    return problems


def courtyard_problems(tree, references):
    """Each reference whose courtyard overlaps or touches another part's, on the side it stands on."""
    held = footprints(tree)
    problems = []
    for reference in references:
        side = "F" if layer_of(held[reference]) == "F.Cu" else "B"
        yard = board_check.courtyard(held[reference], side, reference)
        if yard is None:
            problems.append(f"{reference} draws no courtyard")
            continue
        for other, footprint in held.items():
            if other == reference or layer_of(footprint) != layer_of(held[reference]):
                continue
            theirs = board_check.courtyard(footprint, side, other)
            if theirs is not None and board_check.polygon_gap(yard, theirs) <= 0:
                problems.append(f"the courtyard of {reference} meets that of {other}")
    return problems


def clamp_board_problems(tree, parts, pin_nets):
    """Every way the seven clamps on the board differ from what C2 states, each with its own part, against the schematic's parts and pin nets."""
    held = footprints(tree)
    problems = []
    for reference in CLAMPS:
        footprint = held.get(reference)
        if footprint is None:
            problems.append(f"{reference} is not on the board")
            continue
        board = properties(footprint)
        symbol = parts[reference]
        part = PART_OF[reference]
        if layer_of(footprint) != "F.Cu":
            problems.append(f"{reference} is not on F.Cu")
        if library_item(footprint) != FOOTPRINT:
            problems.append(f"{reference} has footprint {library_item(footprint)}")
        if board.get("LCSC") != part.lcsc or board.get("MPN") != part.mpn or board.get("Value") != part.value:
            problems.append(f"{reference} carries {board.get('LCSC')} / {board.get('MPN')} / {board.get('Value')} on the board, not {part.lcsc}")
        if OLD_NUMBER in sexpr.dump(footprint) or OLD_NUMBER in symbol["fields"].values():
            problems.append(f"{reference} still carries {OLD_NUMBER}")
        if symbol["footprint"].split(":")[-1] != library_item(footprint):
            problems.append(f"{reference} footprint differs: schematic {symbol['footprint']}, board {library_item(footprint)}")
        for name in ("LCSC", "MPN"):
            if symbol["fields"].get(name) != board.get(name):
                problems.append(f"{reference} {name} differs: schematic {symbol['fields'].get(name)}, board {board.get(name)}")
        if symbol["description"] != board.get("Description"):
            problems.append(f"{reference} description differs: schematic {symbol['description']}, board {board.get('Description')}")
        nets = pad_nets(tree, reference)
        wanted = {"1": "GND", "2": SUPPLY[reference], "3": SIGNAL[reference]}
        for number, name in wanted.items():
            if bare(nets.get(number, "")) != name:
                problems.append(f"{reference} pad {number} is on {nets.get(number)!r}, not {name}")
            if nets.get(number) != pin_nets.get((reference, number)):
                problems.append(f"{reference} pad {number} is on {nets.get(number)!r}, the schematic's pin {number} on {pin_nets.get((reference, number))!r}")
    return problems


def pad_touches(pad, tree, net):
    """Whether a track or via of the pad's own net reaches the pad's copper, on the board's own geometry."""
    table = board_geometry.net_table(tree)
    for node in tree:
        kind = sexpr.head(node)
        if kind not in ("segment", "via", "arc") or board_geometry.item_net(node, table, kind) != net:
            continue
        width = board_geometry.number(sexpr.child(node, "width" if kind != "via" else "size"), 1, kind)
        if kind == "via":
            if board_geometry.end_reaches(pad, board_geometry.xy(sexpr.child(node, "at"), "a via"), width):
                return True
            continue
        layer = str(sexpr.child(node, "layer")[1])
        if not pad.on(layer):
            continue
        start, end = board_geometry.xy(sexpr.child(node, "start"), kind), board_geometry.xy(sexpr.child(node, "end"), kind)
        if board_geometry.joins(pad, [start, end], width):
            return True
    return in_fill(pad, tree, net)


def in_fill(pad, tree, net):
    """Whether a poured zone of the pad's net, on a layer the pad has copper on, has its filled copper touching the pad."""
    table = board_geometry.net_table(tree)
    outline = pad.outline()
    for node in tree:
        if sexpr.head(node) != "zone" or board_geometry.item_net(node, table, "a zone") != net:
            continue
        for fill in sexpr.children(node, "filled_polygon"):
            layer = sexpr.child(fill, "layer")
            if layer is None or not pad.on(str(layer[1])):
                continue
            points = [board_geometry.xy(point, "a zone fill") for group in sexpr.children(fill, "pts") for point in sexpr.children(group, "xy")]
            if points and board_geometry.polygon_distance(outline, points) <= FILL_CONTACT_MM:
                return True
    return False


def unjoined_pads(tree, references):
    """Each pad of the references with no track or via of its own net reaching it, as 'REF pad N (net)'."""
    found = []
    for reference in references:
        for pad in pads_of(tree, reference):
            if not pad.net or not pad_touches(pad, tree, pad.net):
                found.append(f"{reference} pad {pad.number} ({pad.net or 'no net'})")
    return found


def exempted(rules, crystal):
    """The references the rule that keeps parts clear of `crystal` exempts, read from its one condition."""
    found = set()
    for rule in rules:
        text = board_check.sole_rule_form(rule)
        if text is not None and re.match(rf"A\.Reference == '{crystal}'", text):
            found |= set(re.findall(r"B\.Reference != '([^']+)'", text))
    return found


def keep_clear_problems(tree, rules):
    held = footprints(tree)
    problems = []
    if layer_of(held["R301"]) != "F.Cu":
        problems.append("R301 is not on F.Cu")
    gap = board_check.polygon_gap(board_check.courtyard(held["R301"], "F", "R301"), board_check.courtyard(held["Y401"], "F", "Y401"))
    if gap < KEEP_CLEAR_MM:
        problems.append(f"the courtyard of R301 is {gap:.2f} mm from that of Y401, under {KEEP_CLEAR_MM:g} mm")
    if "R301" in exempted(rules, "Y401"):
        problems.append("the Y401 keep-clear rule exempts R301")
    problems += [v.message for v in board_check.crystal_keep_clear(design(), rules, tree)]
    return problems


def r301_copper_problems(tree):
    problems = [f"R301 {pad}" for pad in unjoined_pads(tree, ["R301"])]
    nets = {pad.net for pad in pads_of(tree, "R301")}
    if {bare(net) for net in nets} != {"+3V3A_FB", "+3V3A"}:
        problems.append(f"R301 is on {sorted(nets)}")
    table = board_geometry.net_table(tree)
    pads = pads_of(tree, "R301")
    for node in tree:
        if sexpr.head(node) not in ("segment", "arc") or str(sexpr.child(node, "layer")[1]) != "B.Cu":
            continue
        if board_geometry.item_net(node, table, "a track") not in nets:
            continue
        ends = [board_geometry.xy(sexpr.child(node, "start"), "a track"), board_geometry.xy(sexpr.child(node, "end"), "a track")]
        if any(board_geometry.end_reaches(pad, end, 0.0) for pad in pads for end in ends):
            problems.append(f"copper of {board_geometry.item_net(node, table, 'a track')} on B.Cu ends on a pad of R301")
    return problems


def unresolved_clamps(limits, placed, netlist_pins):
    """The clamps the pin-limit check would evaluate against no entry, or against an entry that lacks one of the part's pins."""
    entries = {str(part["lcsc"]).strip(): part for part in limits["parts"]}
    found = []
    for reference in CLAMPS:
        number = ((placed.get(reference) or {}).get("lcsc") or "").strip()
        entry = entries.get(number)
        if entry is None:
            found.append(f"{reference} ({number or 'no LCSC number'}) has no pin-limit entry")
            continue
        listed = {str(pin["pin"]) for pin in entry["pins"]}
        for pin in netlist_pins.get(reference, ()):
            if pin not in listed:
                found.append(f"{reference} pin {pin} is listed by no pin of the entry for {number}")
    return found


def uncommented(name, text, folder=None):
    """The lines of a record that are not whole-line comments, for the formats that have them.

    The circuit-proof decks and generators are read whole, comments included, so no comment there may still name the old part. The yaml
    records keep their comment exemption: pin-limits.yaml and catalogue-extract.yaml each carry one historical comment explaining the replaced part.
    """
    if folder == "circuit-proof":
        return text.split("\n")
    if name.endswith((".yaml", ".py", ".cir")):
        return [line for line in text.split("\n") if not line.lstrip().startswith(("#", "*"))]
    return text.split("\n")


RECORD_FILES = [(name,) for name in ("parts-specification.yaml", "schematic-spec.yaml", "pin-limits.yaml", "catalogue-extract.yaml",
                                     "circuit-verdicts.md", "traceability.md", "derating-policy.yaml")]
RECORD_FILES += [("sheets", name) for name in sorted(os.listdir(os.path.join(BOARD, "sheets")))]
RECORD_FILES += [("circuit-proof", name) for name in sorted(os.listdir(os.path.join(BOARD, "circuit-proof")))
                 if name.startswith("C_") and name.endswith((".py", ".cir"))]


def old_number_lines(files=None):
    """Every non-comment line of the records that names the old number, as file:line."""
    found = []
    for path in files or RECORD_FILES:
        for number, line in enumerate(uncommented(path[-1], read_text(*path), path[0] if len(path) > 1 else None), 1):
            if OLD_NUMBER in line:
                found.append(f"{'/'.join(path)}:{number}")
    return found


def verdict_rows(text):
    return [line for line in text.split("\n") if re.match(r"\| (D\d{3}) \(", line)]


def row_problems(text, rows_of=verdict_rows):
    """Clamp rows of the circuit verdicts that do not name the part and number their clamp carries, and rows naming a clamp's number for a reference that does not carry it."""
    problems = []
    for row in rows_of(text):
        reference = re.match(r"\| (D\d{3}) \(", row).group(1)
        named = row.split("|")[1]
        if reference in CLAMPS:
            part = PART_OF[reference]
            if f"({part.value} {part.lcsc})" not in named or OLD_NUMBER in row:
                problems.append(f"{reference}: {named.strip()}")
            continue
        for part in PARTS:
            if part.lcsc in named and reference not in part.others:
                problems.append(f"{reference} names {part.lcsc} but does not carry it")
    return problems


def traceability_problems(text):
    problems = []
    for line in text.split("\n"):
        if OLD_NUMBER in line:
            problems.append(f"names {OLD_NUMBER}: {line[:60]}")
        for reference, name in re.findall(r"\b(D5\d\d)\b[^|]{0,6}?\b(BAT54\w*|BAS70[\w-]*)", line):
            if reference in CLAMPS and name != PART_OF[reference].value:
                problems.append(f"{reference} is paired with {name}, not {PART_OF[reference].value}")
    return problems


def part_entry_problems(entries, key, number_key):
    """Each part's number is named by the clamps that carry it and the other positions that may, and by no other; and each of the seven has an entry with its own part's value and the footprint."""
    problems = []
    for part in PARTS:
        named = {entry[key] for entry in entries if str(entry.get(number_key)) == part.lcsc}
        if named != set(part.clamps + part.others):
            problems.append(f"entries naming {part.lcsc}: {sorted(named)}")
    for entry in entries:
        if entry.get(key) not in CLAMPS:
            continue
        part = PART_OF[entry[key]]
        if str(entry.get(number_key)) != part.lcsc or entry.get("value") != part.value \
                or FOOTPRINT not in str(entry.get("package") or entry.get("footprint")):
            problems.append(f"{entry.get(key)} reads {entry.get(number_key)} / {entry.get('value')}")
    return problems


def sheet_entries():
    found = []
    for name in sorted(os.listdir(os.path.join(BOARD, "sheets"))):
        data = record(os.path.join("sheets", name))
        found += [entry for entry in (data.get("parts") if isinstance(data, dict) and "parts" in data else
                                      data.get("symbols") if isinstance(data, dict) and "symbols" in data else data
                                      if isinstance(data, list) else [])]
    return found


# --- The sheet comparison (C6) -----------------------------------------------------------------


def model_voltage(current, saturation, emission, resistance):
    return emission * THERMAL_VOLTAGE_V * math.log(current / saturation + 1) + current * resistance


def model_of(text):
    """The diode model a clamp deck or the generator that writes it states: (IS, N, RS)."""
    match = re.search(r"\.model DSCH D\(IS=([0-9.e+-]+) N=([0-9.]+) RS=([0-9.]+)\)", text)
    return tuple(float(value) for value in match.groups()) if match else None


def generator_models(text=None):
    """Each clamp model the deck generator holds, by the value of the part its comment names."""
    text = text if text is not None else read_text("circuit-proof", "C_gen_decks.py")
    return {line.split("* ", 1)[1].split(" as two diodes", 1)[0]: model_of(line)
            for line in text.split("\n") if re.match(r"\w+ = \"\* \S+ as two diodes", line)}


def deck_names():
    return [name for name in sorted(os.listdir(os.path.join(BOARD, "circuit-proof"))) if re.match(r"C_.*_clamp\.cir$", name)]


def deck_problems(texts):
    """What the clamp decks, given as texts, lack: each thermistor clamp in one deck, joined as the board joins it, with its part named and no other."""
    problems = []
    held = {}
    for text in texts:
        for reference in re.findall(r"^\* (D\d{3}): pin 1", text, re.M):
            held.setdefault(reference, []).append(text)
    if sorted(held) != sorted(THERMISTOR_CLAMPS) or any(len(found) != 1 for found in held.values()):
        problems.append(f"the clamp decks hold {sorted(held)}")
    for reference in sorted(set(held) & set(CLAMPS)):
        text, part = held[reference][0], PART_OF[reference]
        named = re.findall(r"^\* (\S+) as two diodes", text, re.M)
        if named != [part.value]:
            problems.append(f"the deck of {reference} models {named}, not {part.value}")
        for line in (f"{reference}_1 0 {SIGNAL[reference]} DSCH", f"{reference}_2 {SIGNAL[reference]} {SUPPLY[reference]} DSCH"):
            if line not in text.split("\n"):
                problems.append(f"the deck of {reference} has no line {line!r}")
    return problems


def deck_points(text):
    """(current in A, volts across the clamp) of each supply level a clamp deck's log prints."""
    found = {}
    for name, level, value in re.findall(r"^(pin|iclamp_ma)_rail(\dp\d) = (\S+)", text, re.M):
        found.setdefault(level, {})[name] = float(value)
    return [(row["iclamp_ma"] * 1e-3, row["pin"] - float(level.replace("p", "."))) for level, row in sorted(found.items())]


def front_end_script():
    return read_text("circuit-proof", "C_front_ends.py")


def log_line_between(cold, hot, share):
    """The current a straight line on the curve's logarithmic scale gives at `share` of the way from the cold curve to the hot one."""
    return cold * (hot / cold) ** share


def sheet_curve_leakage(tc):
    """The sheet's typical leakage at 3 V between its two temperatures, straight on the logarithmic scale against degC: the way the records read it."""
    low, high = BAS70W_CURVE_DEGC
    return log_line_between(*BAS70W_CURVE_A[3.0], (tc - low) / (high - low))


def sheet_curve_leakage_by_kelvin(tc):
    """The same between the two curves with the logarithm straight against 1/T, as a Schottky diode's leakage goes: higher in between than the reading above."""
    low, high = (1 / (t + 273.15) for t in BAS70W_CURVE_DEGC)
    return log_line_between(*BAS70W_CURVE_A[3.0], (low - 1 / (tc + 273.15)) / (low - high))


def script_curve(text):
    """The BAS70W-04 curve points the front-end script carries, {reverse volts: (A at 25 degC, A at the upper curve)}, and the upper curve's temperature."""
    points = re.search(r'"BAS70W-04-CJ": \{([^}]*)\}', text).group(1)
    hot = float(re.search(r'^T_HOT = .*"BAS70W-04-CJ": ([0-9.]+)', text, re.M).group(1))
    return {float(v): (float(a), float(b)) for v, a, b in re.findall(r"([0-9.]+): \(([0-9.e+-]+), ([0-9.e+-]+)\)", points)}, hot


def used_leakage(text=None):
    """The thermistor clamps' reverse leakage the front-end proof script carries into its ILEAK sum: a multiple of its curve at a stated voltage and temperature."""
    text = text if text is not None else front_end_script()
    if re.search(r"^ILEAK = I_CLAMP_70 \+", text, re.M) is None:
        raise AssertionError("the script's ILEAK sum does not open with I_CLAMP_70")
    factor, volts, tc = (float(v) for v in re.search(r'^I_CLAMP_70 = ([0-9.]+) \* i_rev\("BAS70W-04-CJ", ([0-9.]+), ([0-9.]+)\)', text, re.M).groups())
    points, hot = script_curve(text)
    return factor * log_line_between(*points[volts], (tc - 25.0) / (hot - 25.0))


def script_maxima(text=None):
    """The 25 degC leakage maxima the front-end script scales by the curves: (the BAS70W-04's, the BAT54SW's)."""
    text = text if text is not None else front_end_script()
    return (float(re.search(r"^I_MAX_25 = ([0-9.e+-]+)", text, re.M).group(1)),
            float(re.search(r'I_MAX_25 \* ratio if part == "BAS70W-04-CJ" else ([0-9.e+-]+) \* ratio', text).group(1)))


def term_value(term):
    value = 1.0
    for factor in term.split("*"):
        value *= float(factor)
    return value


def pin_capacitance_terms(text=None):
    """The terms of the line-capacitance sum the front-end script evaluates, in the order it writes them (the clamp's is the last)."""
    text = text if text is not None else front_end_script()
    expression = re.search(r"^c_pins = ([^#\n]+?)\s*(?:#|$)", text, re.M).group(1)
    return [term_value(term.strip()) for term in expression.split("+")]


def used_capacitance(text=None):
    return pin_capacitance_terms(text)[-1]


def budget_leakage(text=None):
    text = text if text is not None else read_text("error-budget.md")
    return [float(v) * 1e-6 for v in re.findall(r"BAT54SW ([0-9.]+) uA", text)]


def budget_share_now(text=None):
    """The front end's error in degC the error budget states for the present thermistor clamps."""
    text = text if text is not None else read_text("error-budget.md")
    return float(re.search(r"the front end's 1\.05 degC becomes ([0-9.]+) degC", text).group(1))


def logged_share():
    """The front end's error at 88 degC, beta 3950 K, with the 1 % divider, as the front-end log prints it."""
    text = read_text("circuit-proof", "C_front_ends.log")
    block = text[text.index("1 % 100 ppm/K divider"):]
    return float(re.search(r"beta  3950 K : worst front-end error \(degC\) at 25/60/88/100/150 degC =((?:\s+[0-9.]+){5})", block).group(1).split()[2])


def clamp_rows(part, text=None):
    text = text if text is not None else read_text("circuit-verdicts.md")
    return [row for row in verdict_rows(text) if re.match(rf"\| D\d{{3}} \({re.escape(part.value)} ", row) and row[2:6] in part.clamps]


def verdict_power_mw(rows):
    """Every Ptot the verdict rows state for the clamps, in mW."""
    return [float(f) for row in rows for f in re.findall(r"against Ptot ([0-9.]+) mW", row)]


def verdict_currents_a(rows):
    """(current, rating) in A of each 'IF x mA of y mA' the rows state."""
    return [(float(i) * 1e-3, float(f) * 1e-3) for row in rows for i, f in re.findall(r"IF ([0-9.]+) mA of ([0-9.]+) mA", row)]


def verdict_surge_ratings_a(rows):
    """The forward rating the rows hold the clamp's share of a discharge to."""
    return [float(f) * 1e-3 for row in rows for f in re.findall(r"mA of an 8 kV spike, under its ([0-9.]+) mA", row)]


def verdict_voltage_limits_v(rows):
    return [float(f) for row in rows for f in re.findall(r"VR [0-9.]+ V of ([0-9.]+) V", row)]


def verdict_leakages_a(rows):
    """{temperature in degC: [A]} of the typical leakage the thermistor rows state."""
    found = {}
    for row in rows:
        for text in re.findall(r"Leakage ((?:[0-9.]+ uA at [0-9.]+ degC(?: and )?)+), interpolated between the sheet's typical curves", row):
            for amps, tc in re.findall(r"([0-9.]+) uA at ([0-9.]+) degC", text):
                found.setdefault(float(tc), []).append(float(amps) * 1e-6)
    return found


def verdict_capacitances_f(rows):
    return [float(f) * 1e-12 for row in rows for f in re.findall(r"Capacitance ([0-9.]+) pF max", row)]


def verdict_forward_points(rows):
    """(current in A, volts) of every forward-voltage figure the rows use: 'the N A point of Table 7 (x V)' of the I2C rows, and in the thermistor
    rows the two pin levels, each less its supply, at the current the cross-shorted lead drives through the series resistor."""
    points = []
    for row in rows:
        points += [(float(i), float(v)) for i, v in re.findall(r"the ([0-9.]+) A point of Table 7 \(([0-9.]+) V\)", row)]
        for low, low_rail, high, high_rail in re.findall(r"the pin sits at ([0-9.]+) V \(\+3V3A ([0-9.]+) V\) to ([0-9.]+) V \(([0-9.]+) V", row):
            points += [((CROSS_SHORT_V - float(pin)) / SERIES_OHM, float(pin) - float(rail)) for pin, rail in ((low, low_rail), (high, high_rail))]
    return points


def sheet_forward_floor(part, current):
    """The least volts a figure held to the sheet's VF maxima may state at `current`, or None above the table.

    At a tabulated current it is that maximum. Between two it is the straight line joining them: a diode's voltage against current bends
    downward, so every curve through the two maxima lies on or above that line. Below the first point it is the first maximum.
    """
    points = sorted(part.vf_max_v.items())
    if current <= points[0][0]:
        return points[0][1]
    for (low, low_v), (high, high_v) in zip(points, points[1:]):
        if current <= high * (1 + 1e-9):
            return low_v + (high_v - low_v) * (current - low) / (high - low)
    return None


def symbol_pins(netlist):
    """reference -> {pin number: (pin name, pin type)} of each of the seven clamps in the schematic's netlist."""
    found = {}
    for group in board_check.walk(netlist, "nets"):
        for net in sexpr.children(group, "net"):
            for node in sexpr.children(net, "node"):
                reference = str(sexpr.child(node, "ref")[1])
                if reference not in CLAMPS:
                    continue
                pin, function, kind = (str(sexpr.child(node, key)[1]) for key in ("pin", "pinfunction", "pintype"))
                if function.endswith("_" + pin):
                    function = function[:-len(pin) - 1]
                found.setdefault(reference, {})[pin] = (function, kind)
    return found


def comparison_problems(part, leaks_a, models, voltage_limits_v, power_mw, capacitances_f, current_limits_a, forward_points, pins):
    """Each way a figure the records use for a part's clamps is worse than its sheet's, the use being the number it is passed.

    `leaks_a` holds (figure used, the sheet's figure, the sheet's condition); `capacitances_f` may be empty only for a part no line-capacitance sum counts.
    """
    problems = []
    if not leaks_a:
        problems.append("no record states the leakage")
    for leak, floor, condition in leaks_a:
        if leak < floor * (1 - 1e-9):
            problems.append(f"the leakage used, {leak:g} A, is below the sheet's {floor:g} A at {condition}")
    if not models or None in models:
        problems.append("a clamp deck states no diode model")
    for model in models:
        for current, ceiling in part.vf_max_v.items():
            if model is not None and model_voltage(current, *model) < ceiling - FIT_ROOM_V:
                problems.append(f"the deck model gives {model_voltage(current, *model):.4f} V at {current:g} A, under the sheet's {ceiling} V maximum")
    if not forward_points:
        problems.append("no verdict row states a forward voltage")
    for current, volts in forward_points:
        floor = sheet_forward_floor(part, current)
        if floor is None:
            problems.append(f"a forward voltage used at {current:g} A is above the sheet's table")
        elif volts < floor - FIT_ROOM_V:
            problems.append(f"a record uses {volts:g} V at {current:g} A, under the {floor:.4g} V the sheet's maxima give")
    if not voltage_limits_v:
        problems.append("no record states the reverse voltage")
    for limit in voltage_limits_v:
        if limit > part.vr_max_v:
            problems.append(f"a pin limit of {limit:g} V is above the sheet's {part.vr_max_v:g} V")
    for figure in power_mw:
        if figure > part.ptot_mw:
            problems.append(f"a power rating of {figure:g} mW is above the sheet's {part.ptot_mw:g} mW")
    if not capacitances_f and part is BAT54SW:
        problems.append("no record states the capacitance")
    for capacitance in capacitances_f:
        if capacitance < part.cd_max_f:
            problems.append(f"the capacitance used, {capacitance:g} F, is below the sheet's {part.cd_max_f:g} F")
    if not current_limits_a and part is BAS70W:
        problems.append("no verdict row states the forward current rating")
    for current in current_limits_a:
        if current > part.if_max_a:
            problems.append(f"a forward current rating of {current:g} A is above the sheet's {part.if_max_a:g} A")
    for reference in part.clamps:
        held = pins.get(reference)
        if held is None:
            problems.append(f"{reference} has no pins in the schematic's netlist")
            continue
        if set(held) != set(SHEET_PINS):
            problems.append(f"{reference} has pins {sorted(held)}, the sheet's package has {sorted(SHEET_PINS)}")
        for number, function in SHEET_PINS.items():
            name = (held.get(number) or ("", ""))[0]
            if name != SYMBOL_PIN_OF_FUNCTION[function]:
                problems.append(f"{reference} pin {number} is {name!r} in the symbol, the sheet's pin {number} is the {function}")
    return problems


def pin_limit_figures(part):
    entry = [entry for entry in record("pin-limits.yaml")["parts"] if str(entry["lcsc"]) == part.lcsc][0]
    return [abs(float(pin[side])) for pin in entry["pins"] for side in ("absolute_max_v", "absolute_min_v")]


def derating_share(quantity):
    policy = record("derating-policy.yaml")
    return [c for c in policy["classes"] if c["class"] == "semiconductor"][0][quantity]["share"]


def worst_power_mw(part, current):
    """The most a clamp can dissipate at `current`: that current times the sheet's VF maximum at its next tabulated current up."""
    return current * min(volts for point, volts in part.vf_max_v.items() if point >= current) * 1e3


def curve_leaks(figures):
    """The comparison entries of {degC: [A]} read off the BAS70W-04's typical curve, each allowed the width of the drawn line."""
    return [(leak, sheet_curve_leakage(tc) * (1 - CURVE_LINE_SHARE), f"3 V, {tc:g} degC, typical, between the sheet's curves")
            for tc, leaks in figures.items() for leak in leaks]


def script_leaks(text=None):
    """The comparison entries of the front-end script's own BAS70W-04 figures: its maximum, each point of its curve and the leakage it carries into the thermistor sum."""
    text = text if text is not None else front_end_script()
    points, hot = script_curve(text)
    if hot != BAS70W_CURVE_DEGC[1] or sorted(points) != [0.5, 3.0]:
        raise AssertionError(f"the script reads the curve at {sorted(points)} V and {hot} degC")
    entries = [(script_maxima(text)[0], BAS70W.ir_max_a, BAS70W.ir_condition)]
    # The script's 0.5 V point stands for the sheet's 1 V, where the curves start.
    for volts, sheet_volts in ((0.5, 1.0), (3.0, 3.0)):
        entries += [(used, stated * (1 - CURVE_LINE_SHARE), f"{sheet_volts:g} V, {tc:g} degC, typical curve")
                    for used, stated, tc in zip(points[volts], BAS70W_CURVE_A[sheet_volts], BAS70W_CURVE_DEGC)]
    used = used_leakage(text)
    entries.append((used, BAS70W.ir_max_a, BAS70W.ir_condition))
    entries.append((used, sheet_curve_leakage_by_kelvin(70.0), "3 V, 70 degC, typical, between the sheet's curves against 1/T"))
    return entries


def unsigned_violation_lines(lines):
    """The VIOLATION lines of a check's output: the check prints a line the signed records accept as ACCEPTED or WARNING."""
    return [line for line in lines if line.startswith("VIOLATION")]


def line_rule(line):
    """The rule or class a report line names: its third ' | ' field."""
    fields = line.split(" | ")
    return fields[2] if len(fields) > 2 else ""


def accepted_rule(line):
    """The rule class a signed-workmanship ACCEPTED line covers: it opens the line's fifth field, its message, before ' at '."""
    fields = line.split(" | ")
    if len(fields) < 5 or fields[2] != "workmanship_acceptance":
        return ""
    return fields[4].split(" at ", 1)[0]


def signed_classes():
    """The rule classes the committed workmanship-acceptance record signs, and those the severity-policy record marks WARNING."""
    yaml = board_check.require_yaml()
    with open(os.path.join(BOARD, board_check.WORKMANSHIP_ACCEPTANCE_NAME), encoding="utf-8") as handle:
        accepted = {entry["rule"] for entry in yaml.safe_load(handle)["accepted_workmanship"]}
    with open(os.path.join(BOARD, board_check.SEVERITY_POLICY_NAME), encoding="utf-8") as handle:
        warning = {entry["class"] for entry in yaml.safe_load(handle)["severity_policy"] if entry["severity"] == "WARNING"}
    return accepted, warning


def full_check_problems(lines, accepted, warned):
    """What a full-check result lacks or carries wrongly: an unsigned violation, a missing tier of signed lines, a side_fiducials line."""
    signed, policy = signed_classes()
    problems = [f"unsigned: {line}" for line in unsigned_violation_lines(lines)]
    if not any(line.startswith("ACCEPTED") and accepted_rule(line) in signed for line in accepted):
        problems.append("no ACCEPTED line of a signed workmanship class")
    if not any(line.startswith("WARNING") and line_rule(line) in policy for line in warned):
        problems.append("no WARNING line of a class the severity policy marks WARNING")
    problems += [f"side_fiducials line: {line}" for line in lines if "side_fiducials" in line]
    return problems


def covered_shortfall_problems(accepted):
    """What a full-check result shows wrongly of the covered shortfall pairs: none judged at all, or a covering line missing its ground or bound.
    A run that judged no pair proves nothing about coverage, and a covering line must state the ground of the exception and the element bounding the fault."""
    covered = [line for line in accepted if line.startswith("ACCEPTED") and line_rule(line) == "spacing_exception"]
    if not covered:
        return ["no ACCEPTED spacing_exception line: the run judged no covered shortfall pair"]
    return [f"covering line without ground or bound: {line}" for line in covered
            if "accepted exception:" not in line or "reason: " not in line or "bounded by: " not in line]


#: The small test-point footprint the board's own library holds, the number of test points the board carries, the centre-to-centre
#: pitch the board holds them to (the footprint's own description says "can stand 2.5 mm apart"), and the five harness headers
#: whose plated holes the separation basis record accepts by a same_connector_pins entry.
TEST_POINT_FOOTPRINT = "TestPoint_Pad_D1.0mm_Tight"
TEST_POINT_COUNT = 69
TEST_POINT_PITCH_MM = 2.5
SAME_CONNECTOR_HEADERS = ("J630", "J635", "J791", "J821", "J861")


def pad_footprints_of_test_points(tree):
    """The library item of each footprint whose reference begins TP, by reference."""
    return {reference: library_item(footprint) for reference, footprint in footprints(tree).items() if reference.startswith("TP")}


def pad_footprint_problems(items):
    """What the test points of a board lack of the criterion: the count, or any that is not the small library footprint."""
    problems = []
    if len(items) != TEST_POINT_COUNT:
        problems.append(f"{len(items)} test points, not {TEST_POINT_COUNT}")
    problems += [f"{reference} uses {item}" for reference, item in sorted(items.items()) if item != TEST_POINT_FOOTPRINT]
    return problems


def pad_courtyard_gaps():
    """From the library file of the small test-point footprint: the pad-to-courtyard gap and the courtyard-to-courtyard gap, in mm, of two at the board's pitch."""
    with open(os.path.join(BOARD, "main-board.pretty", TEST_POINT_FOOTPRINT + ".kicad_mod"), encoding="utf-8") as handle:
        module = sexpr.parse_one(handle.read())
    circles = [item for item in sexpr.children(module, "fp_circle") if str(sexpr.child(item, "layer")[1]) == "F.CrtYd"]
    if len(circles) != 1:
        raise AssertionError(f"{len(circles)} courtyard circles in the footprint, not one")
    reach = math.dist(board_geometry.xy(sexpr.child(circles[0], "center"), "the courtyard"), board_geometry.xy(sexpr.child(circles[0], "end"), "the courtyard"))
    pad = sexpr.children(module, "pad")[0]
    pad_radius = float(sexpr.child(pad, "size")[1]) / 2
    return TEST_POINT_PITCH_MM - pad_radius - reach, TEST_POINT_PITCH_MM - 2 * reach


def courtyard_clear_pitch_mm():
    """From the footprint file and the rule: the centre-to-centre pitch, in mm, under which a test point's pad stands nearer than the rule to the courtyard of the next one."""
    pad_gap_at_pitch, _ = pad_courtyard_gaps()
    return TEST_POINT_PITCH_MM - (pad_gap_at_pitch - courtyard_rule_mm())


MAINS_TEST_POINTS = tuple(f"TP{n}" for n in (*range(101, 109), *range(603, 609), 702, 712))
#: The signed minimum pitch of two low-voltage test points and of any pair with a mains-side test point, in mm (layout plan TEST-1, owner-sign-off S-80).
SIGNED_LOW_VOLTAGE_PITCH_MM = 1.5
MAINS_TEST_POINT_PITCH_MM = 2.5
#: The pitch under which a pair of low-voltage test points is a pair the workmanship record signs, in mm.
SIGNED_PAIR_ABOVE_MM = 1.8


def test_point_centres(tree):
    """The pad centre of each test point of the board, by reference."""
    table = board_geometry.net_table(tree)
    centres = {}
    for reference, footprint in footprints(tree).items():
        if reference.startswith("TP"):
            pads = board_geometry.footprint_pads(footprint, table)
            if len(pads) != 1:
                raise AssertionError(f"{reference} has {len(pads)} pads, not one")
            centres[reference] = (pads[0].centre[0], pads[0].centre[1])
    return centres


def signed_test_point_pairs(text):
    """The pairs S-80 of the sign-off record lists, as ({frozenset pair: mm}, [(first, last, mm)]): the pairs written TPa/TPb d and the range written TPa to TPb d."""
    row = next((line for line in text.splitlines() if line.startswith("- S-80.")), None)
    if row is None:
        raise AssertionError("no S-80 row in the sign-off record")
    listed = row[row.index("(TP"):]
    pairs, ranges = {}, []
    for segment in re.findall(r"(TP\d+(?:/TP\d+)?(?: and TP\d+/TP\d+)*(?: to TP\d+)? \d\.\d+)", listed):
        figure = float(segment.rsplit(" ", 1)[1])
        for a, b in re.findall(r"(TP\d+)/(TP\d+)", segment):
            pairs[frozenset((a, b))] = figure
        ranges += [(a, b, figure) for a, b in re.findall(r"(TP\d+) to (TP\d+)", segment)]
    return pairs, ranges


def test_point_pair_problems(centres, signed_text):
    """What the board's test-point pitches lack of the signed record: a pair nearer than the signed figure, a pair under 1.8 mm that S-80 does not list, a listed pair that is not under it or whose figure differs from the board's, and a mains-side pair nearer than 2.5 mm."""
    pairs, ranges = signed_test_point_pairs(signed_text)
    problems = []
    measured = {}
    names = sorted(centres)
    for position, first in enumerate(names):
        for second in names[position + 1:]:
            measured[frozenset((first, second))] = math.dist(centres[first], centres[second])
    near = {pair: d for pair, d in measured.items() if d < SIGNED_PAIR_ABOVE_MM}
    for pair, d in sorted(measured.items(), key=lambda item: item[1]):
        if d < SIGNED_LOW_VOLTAGE_PITCH_MM - 1e-6:
            problems.append(f"{'/'.join(sorted(pair))} stands {d:.3f} mm apart, under the signed {SIGNED_LOW_VOLTAGE_PITCH_MM} mm")
        if d < MAINS_TEST_POINT_PITCH_MM and pair & set(MAINS_TEST_POINTS):
            problems.append(f"{'/'.join(sorted(pair))} involves a mains-side test point and stands {d:.3f} mm apart, under {MAINS_TEST_POINT_PITCH_MM} mm")
    covered = set()
    for pair, d in pairs.items():
        if pair not in measured:
            problems.append(f"S-80 lists {'/'.join(sorted(pair))}, which the board does not hold")
        elif abs(measured[pair] - d) > 0.0051:
            problems.append(f"S-80 lists {'/'.join(sorted(pair))} at {d} mm, the board has {measured[pair]:.3f} mm")
        covered.add(pair)
    for first, last, d in ranges:
        low, high = int(first[2:]), int(last[2:])
        members = {f"TP{n}" for n in range(low, high + 1)}
        inside = {pair for pair, value in near.items() if pair <= members and abs(value - d) <= 0.0051}
        if not inside:
            problems.append(f"S-80 lists {first} to {last} at {d} mm and the board holds no such pair")
        covered |= inside
    for pair, d in sorted(near.items(), key=lambda item: item[1]):
        if pair not in covered:
            problems.append(f"{'/'.join(sorted(pair))} stands {d:.3f} mm apart, under {SIGNED_PAIR_ABOVE_MM} mm, and S-80 does not list it")
    for pair in sorted(covered, key=sorted):
        if pair not in near:
            problems.append(f"S-80 lists {'/'.join(sorted(pair))}, which stands at {measured.get(pair, 0):.3f} mm, not under {SIGNED_PAIR_ABOVE_MM} mm")
    return problems


def courtyard_pair_lines(lines):
    """The test_point_courtyard lines of a check run that name a test point against another test point, as frozenset pairs."""
    return {frozenset(m.groups()) for m in (re.search(r"point (TP\d+) is [\d.]+ mm from the [FB]\.CrtYd courtyard of (TP\d+)", line)
                                          for line in lines if "test_point_courtyard" in line) if m}


def courtyard_rule_mm():
    """The test-point-to-courtyard distance the committed project holds, its text variable TEST_COURTYARD_MM."""
    with open(os.path.join(REPO, PROJECT), encoding="utf-8") as handle:
        return float(json.load(handle)["text_variables"]["TEST_COURTYARD_MM"])


def plated_hole_lines(lines, header):
    """The report lines that accept the plated-hole spacing of one header, and those that fail it: a spacing_exception line naming the connector."""
    named = [line for line in lines if line_rule(line) == "spacing_exception" and f"plated-hole spacing of connector {header} " in line]
    return [line for line in named if line.startswith("ACCEPTED")], [line for line in named if line.startswith("VIOLATION")]


def plated_pairs_at_pitch(tree, header, pitch_mm=2.0):
    """How many pairs of plated pads of one header of the layout stand pitch_mm apart centre to centre: the plated-hole shortfalls the rule can report for it."""
    centres = board_check.plated_pad_centres(footprints(tree)[header])
    return sum(1 for position, one in enumerate(centres) for other in centres[position + 1:]
               if abs(math.dist(one, other) - pitch_mm) <= board_check.PITCH_TOLERANCE_MM + 1e-9)


def plated_hole_problems(lines, tree):
    """What a full-check result lacks of the plated-hole rule: a hole_to_hole violation, or a header whose pairs at its pitch are not each accepted by one line."""
    problems = [f"hole_to_hole violation: {line}" for line in lines if line.startswith("VIOLATION") and "hole_to_hole" in line]
    for header in SAME_CONNECTOR_HEADERS:
        accepted, failed = plated_hole_lines(lines, header)
        pairs = plated_pairs_at_pitch(tree, header)
        if pairs < 2 or len(accepted) != pairs or failed:
            problems.append(f"{header}: {len(accepted)} accepted and {len(failed)} failed plated-hole lines for {pairs} pairs at pitch")
    return problems


def full_check_lines(check=None):
    """The lines of the repository's own pre-order check of the main board design alone, as the report prints them.

    The check's KiCad runs are prepared as the entry point prepares them: KiCad's version required, a temporary folder
    holding the check's own library tables, and the environment that isolates it set for the call and put back to the
    value it held before, whether the check returns or raises. `check` stands in for the design function in tests of that.
    """
    check = check or board_check.check_design
    cli = kicad_cli()
    version = board_check.require_kicad(cli)
    accepted, warned = [], []
    previous = board_check.KICAD_ENVIRONMENT
    with tempfile.TemporaryDirectory(prefix="board-check-kicad-") as home:
        board_check.KICAD_ENVIRONMENT = board_check.isolate_kicad(cli, version, home)
        try:
            found = check(design(), repository(), cli, board_check.require_yaml(), datetime.date.today(), [], None, accepted, warned)
        finally:
            board_check.KICAD_ENVIRONMENT = previous
    return [v.line() for v in found] + accepted + warned, accepted, warned


@contextlib.contextmanager
def empty_user_configuration():
    """The caller's KiCad user configuration pointed at an empty folder: a host with no library tables of its own."""
    with tempfile.TemporaryDirectory(prefix="empty-kicad-config-") as home:
        with mock.patch.dict(os.environ, {"KICAD_CONFIG_HOME": home}):
            yield home


#: The one full check of the committed main board this module runs, once it has run.
_COMMITTED_CHECK = []


def committed_full_check():
    """full_check_lines() of the committed board in an empty user configuration, run once and copied to each reader."""
    if not _COMMITTED_CHECK:
        with empty_user_configuration():
            _COMMITTED_CHECK.append(full_check_lines())
    return tuple(list(part) for part in _COMMITTED_CHECK[0])


# --- Fixtures ----------------------------------------------------------------------------------


class Committed(unittest.TestCase):
    """The committed board and its schematic's netlist (exported once for the module)."""

    @classmethod
    def setUpClass(cls):
        cls.tree = read_tree()
        cls.netlist = cached_netlist()
        cls.parts = schematic_parts(cls.netlist)
        cls.pin_nets = schematic_pin_nets(cls.netlist)


class BoardSide(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C1: On the committed main board no assembled surface-mount part stands on B.Cu, D502, D506 and R301 stand on F.Cu, the back side carries no fiducial, and the pre-order check on the main board prints no side_fiducials line. The test fails on a board with any assembled surface-mount part on B.Cu, and on a synthetic board with an assembled surface-mount part on B.Cu and no fiducial there. Out of scope: any other rule's line.
    def test_no_assembled_part_stands_on_the_back_and_a_synthetic_back_part_without_a_fiducial_is_found(self):
        self.assertEqual(board_check.missing_fiducials(design(), self.tree), [])
        self.assertEqual(side_problems(self.tree), [])
        self.assertEqual(assembled_on_back(self.tree), [])
        self.assertEqual(back_fiducials(self.tree), [])
        # Every footprint on B.Cu of the committed board is a test point pad, which is the measured fact behind the smd-attribute rule.
        self.assertEqual(back_non_test_points(self.tree), [])
        for reference in FRONT:
            self.assertEqual(layer_of(footprints(self.tree)[reference]), "F.Cu")
        # The board's back side holds only test points left out of the position file: the faults below are real faults.
        back = [r for r, f in footprints(self.tree).items() if layer_of(f) == "B.Cu"]
        self.assertTrue(back)
        # A synthetic board with D502 on B.Cu and no fiducial there: both the part list and the check's own rule find it.
        moved = copy.deepcopy(self.tree)
        sexpr.child(footprints(moved)["D502"], "layer")[1] = "B.Cu"
        self.assertEqual(assembled_on_back(moved), ["D502"])
        self.assertIn("side_fiducials", [v.rule for v in board_check.missing_fiducials(design(), moved)])
        self.assertIn("D502 is not on F.Cu", side_problems(moved))
        # R301 and D506 moved to the back are named too.
        for reference in ("D506", "R301"):
            again = copy.deepcopy(self.tree)
            sexpr.child(footprints(again)[reference], "layer")[1] = "B.Cu"
            self.assertIn(f"{reference} is not on F.Cu", side_problems(again))
        # A footprint on B.Cu that is no test point pad is found even with no smd attribute (a back-side part the attribute rule would miss).
        renamed = copy.deepcopy(self.tree)
        back_one = next(r for r, f in footprints(renamed).items() if layer_of(f) == "B.Cu")
        footprints(renamed)[back_one][1] = "main-board:R_0603_1608Metric"
        self.assertEqual(back_non_test_points(renamed), [back_one])
        self.assertIn(f"{back_one} is on B.Cu and is not a test point pad", side_problems(renamed))
        # A back-side footprint that is smd and left out of the position file but is no test point pad is found by the non-test-point rule.
        hidden = copy.deepcopy(self.tree)
        back_two = next(r for r, f in footprints(hidden).items() if layer_of(f) == "B.Cu")
        node = footprints(hidden)[back_two]
        node[1] = "main-board:R_0603_1608Metric"
        sexpr.child(node, "attr")[1:] = ["smd", "exclude_from_pos_files"]
        self.assertEqual(assembled_on_back(hidden), [])
        self.assertEqual(back_non_test_points(hidden), [back_two])
        self.assertIn(f"{back_two} is on B.Cu and is not a test point pad", side_problems(hidden))
        # A fiducial on the back side is found.
        fiducial = copy.deepcopy(self.tree)
        front = next(r for r, f in footprints(fiducial).items() if board_check.fiducial_pads(f))
        sexpr.child(footprints(fiducial)[front], "layer")[1] = "B.Cu"
        self.assertEqual(back_fiducials(fiducial), [front])
        self.assertIn(f"{front} is a fiducial on the back side", side_problems(fiducial))


class ClampParts(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C2: D502, D504, D506, D523, D524, D527 and D528 carry the Nexperia BAT54SW,115 (LCSC C78606) in a SOT-323 footprint in both the schematic symbol and the board, with matching footprint, LCSC, MPN and description fields; the bill of materials holds that one line for the seven parts; D502 and D506 stand on F.Cu, D504, D523, D524, D527 and D528 stay on F.Cu, and each of the seven has its courtyard clear of every other courtyard; and on the board pad 1 is on GND, pad 2 on its supply (+3V3A for D502, D504 and D506, +3V3 for the others) and pad 3 on its signal node (NTC_COF for D502, NTC_STM for D504, NTC_WAND for D506, STM_SCL and STM_SDA for D523 and D524, BREW_SCL and BREW_SDA for D527 and D528), each the net the schematic symbol's pin of the same number carries. The test fails on a swapped pad 1 and 2, on a footprint field that disagrees with the schematic, on any of the seven still carrying C47546 in the symbol, board or bill of materials, and on a pad on a net other than the schematic's. Out of scope: the records that name the part (the part-records criterion covers them), the electrical-equivalence reading, the routing of the moved parts, R301 and the vias.
    # The part named for D502, D504 and D506 is superseded: since 2026-12-24 they carry the Jiangsu Changjing BAS70W-04 (LCSC C77309), the same package and pin order, and the BAT54SW,115 stays on D523, D524, D527 and D528, so the bill of materials holds one line for each part.
    def test_the_seven_clamps_are_the_sot_323_part_with_the_schematics_fields_and_nets_and_clear_courtyards(self):
        self.assertEqual(clamp_board_problems(self.tree, self.parts, self.pin_nets), [])
        self.assertEqual(courtyard_problems(self.tree, CLAMPS), [])
        # The parts the schematic and the board both carry under each number are the clamps of that part and the divider clamps, and no other.
        for part in PARTS:
            holders = sorted(part.clamps + part.others)
            self.assertEqual(sorted(r for r, f in footprints(self.tree).items() if properties(f).get("LCSC") == part.lcsc), holders)
            self.assertEqual(sorted(r for r, p in self.parts.items() if p["fields"].get("LCSC") == part.lcsc), holders)

        def bill_lines(tree, references):
            # The bill of materials groups parts by value, footprint and number.
            held = footprints(tree)
            return {(properties(held[r]).get("Value"), library_item(held[r]), properties(held[r]).get("LCSC")) for r in references}

        specification = {p["reference"]: p for p in record("parts-specification.yaml")["positions"] if p["reference"] in CLAMPS}
        for part in PARTS:
            self.assertEqual(bill_lines(self.tree, part.clamps), {(part.value, FOOTPRINT, part.lcsc)})
            self.assertEqual({(p["value"], p["package"], p["rating"], str(p["lcsc"])) for r, p in specification.items() if r in part.clamps},
                             {(part.value, FOOTPRINT, part.rating, part.lcsc)})
        # Faults: swapped pads 1 and 2, a footprint field that disagrees, the old number, a wrong net, a courtyard overlap.
        swapped = copy.deepcopy(self.tree)
        for pad in sexpr.children(footprints(swapped)["D504"], "pad"):
            if str(pad[1]) in ("1", "2"):
                sexpr.child(pad, "net")[1] = "+3V3A" if str(pad[1]) == "1" else "GND"
        self.assertTrue(any("D504 pad 1" in p for p in clamp_board_problems(swapped, self.parts, self.pin_nets)))
        wrong = copy.deepcopy(self.tree)
        for prop in sexpr.children(footprints(wrong)["D523"], "property"):
            if str(prop[1]) == "MPN":
                prop[2] = "BAT54S,215"
        self.assertTrue(any("D523 MPN differs" in p for p in clamp_board_problems(wrong, self.parts, self.pin_nets)))
        old = copy.deepcopy(self.tree)
        for prop in sexpr.children(footprints(old)["D527"], "property"):
            if str(prop[1]) == "LCSC":
                prop[2] = OLD_NUMBER
        self.assertTrue(any("D527" in p and OLD_NUMBER in p for p in clamp_board_problems(old, self.parts, self.pin_nets)))
        # A clamp carrying the other clamp part in board and symbol alike, one each way: only its own part's fields can name it.
        for reference, wrong_part in (("D504", BAT54SW), ("D528", BAS70W)):
            crossed, crossed_parts = copy.deepcopy(self.tree), copy.deepcopy(self.parts)
            for prop in sexpr.children(footprints(crossed)[reference], "property"):
                if str(prop[1]) in ("LCSC", "MPN", "Value"):
                    prop[2] = {"LCSC": wrong_part.lcsc, "MPN": wrong_part.mpn, "Value": wrong_part.value}[str(prop[1])]
            crossed_parts[reference]["fields"].update(LCSC=wrong_part.lcsc, MPN=wrong_part.mpn)
            self.assertEqual(clamp_board_problems(crossed, crossed_parts, self.pin_nets),
                             [f"{reference} carries {wrong_part.lcsc} / {wrong_part.mpn} / {wrong_part.value} on the board, not {PART_OF[reference].lcsc}"])
        # Only the symbol/netlist LCSC field of one clamp still says C47546, everything else swapped: that clamp is named, and no other.
        symbol_only = copy.deepcopy(self.parts)
        symbol_only["D524"]["fields"]["LCSC"] = OLD_NUMBER
        named = clamp_board_problems(self.tree, symbol_only, self.pin_nets)
        self.assertIn(f"D524 still carries {OLD_NUMBER}", named)
        self.assertTrue(any("D524 LCSC differs" in p for p in named))
        self.assertTrue(all(p.startswith("D524 ") for p in named))
        other = copy.deepcopy(self.parts)
        other["D528"]["footprint"] = "Package_TO_SOT_SMD:SOT-23"
        self.assertTrue(any("D528 footprint differs" in p for p in clamp_board_problems(self.tree, other, self.pin_nets)))
        net = copy.deepcopy(self.pin_nets)
        net[("D506", "3")] = "/NTC_COF"
        self.assertTrue(any("D506 pad 3" in p for p in clamp_board_problems(self.tree, self.parts, net)))
        crowded = copy.deepcopy(self.tree)
        near = footprints(crowded)["D502"]
        node, other_at = sexpr.child(near, "at"), sexpr.child(footprints(crowded)["D504"], "at")
        node[1], node[2] = other_at[1], other_at[2]
        self.assertTrue(any("courtyard of D502" in p for p in courtyard_problems(crowded, ["D502"])))
        # The board and the schematic's netlist both agree on a wrong supply for D502: only the stated constants can name it.
        both = copy.deepcopy(self.tree)
        agreed = copy.deepcopy(self.pin_nets)
        for pad in sexpr.children(footprints(both)["D502"], "pad"):
            if str(pad[1]) == "2":
                sexpr.child(pad, "net")[1] = "+3V3"
                agreed[("D502", "2")] = sexpr.child(pad, "net")[1]
        named = clamp_board_problems(both, self.parts, agreed)
        self.assertTrue(any(p.startswith("D502 pad 2") for p in named), named)
        self.assertTrue(all(p.startswith("D502 ") for p in named), named)
        # One clamp with a different LCSC (and one with a different value) no longer forms its part's one bill-of-materials line.
        for reference, field, value in (("D524", "LCSC", "C12345"), ("D524", "Value", "BAT54S"), ("D506", "LCSC", "C78606"), ("D506", "Value", "BAT54SW")):
            split = copy.deepcopy(self.tree)
            for prop in sexpr.children(footprints(split)[reference], "property"):
                if str(prop[1]) == field:
                    prop[2] = value
            self.assertEqual(len(bill_lines(split, PART_OF[reference].clamps)), 2, (reference, field))
        # A courtyard overlap on a clamp other than D502.
        stacked = copy.deepcopy(self.tree)
        node, other_at = sexpr.child(footprints(stacked)["D528"], "at"), sexpr.child(footprints(stacked)["D527"], "at")
        node[1], node[2] = other_at[1], other_at[2]
        self.assertTrue(any("courtyard of D528" in p for p in courtyard_problems(stacked, ["D528"])))


class RStandsClear(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C3: R301 stands on F.Cu with its courtyard 10 mm or more from the Y401 courtyard, so the 'Crystal keep-clear Y401' rule holds with no exemption for R301 in the rules file; the +3V3A_FB and +3V3A nets are connected to every pad of R301, on the board and not only in the netlist, with no B.Cu track of either net ending on a pad of R301. The test fails on a courtyard within 10 mm of the Y401 courtyard, on a rule exemption for R301, and on an R301 pad not joined by copper to its net, and on a B.Cu track of either net ending on an R301 pad. Out of scope: the seven BAT54SW,115 clamps.
    def test_r301_stands_on_the_front_clear_of_the_crystal_with_no_exemption_and_joined_to_its_nets(self):
        rules, problems = board_check.read_rules(REPO, design(), repository())
        self.assertEqual(problems, [])
        self.assertEqual(keep_clear_problems(self.tree, rules), [])
        self.assertEqual(r301_copper_problems(self.tree), [])
        # Faults: an exemption written into the rule, a part moved inside the 10 mm, a pad with its copper removed, copper of the net on B.Cu.
        with open(os.path.join(BOARD, "main-board.kicad_dru"), encoding="utf-8") as handle:
            text = handle.read()
        exempting = text.replace("(rule \"Crystal keep-clear Y401\"\n\t(condition \"A.Reference == 'Y401' && ",
                                 "(rule \"Crystal keep-clear Y401\"\n\t(condition \"A.Reference == 'Y401' && B.Reference != 'R301' && ")
        self.assertNotEqual(exempting, text)
        self.assertIn("the Y401 keep-clear rule exempts R301", keep_clear_problems(self.tree, sexpr.parse(exempting, comments=True)))
        close = copy.deepcopy(self.tree)
        at = sexpr.child(footprints(close)["R301"], "at")
        crystal = sexpr.child(footprints(close)["Y401"], "at")
        at[1], at[2] = crystal[1], str(float(crystal[2]) + 3)
        self.assertTrue(any("from that of Y401, under" in p for p in keep_clear_problems(close, rules)))
        back = copy.deepcopy(self.tree)
        sexpr.child(footprints(back)["R301"], "layer")[1] = "B.Cu"
        self.assertIn("R301 is not on F.Cu", keep_clear_problems(back, rules))
        bare_tree = [node for node in self.tree if not (sexpr.head(node) in ("segment", "via") and self.touches_r301(node))]
        self.assertTrue(any("R301 pad" in p for p in r301_copper_problems(bare_tree)))
        stray = copy.deepcopy(self.tree)
        pad = pads_of(stray, "R301")[0]
        stray.append(sexpr.parse_one(f'(segment (start {pad.centre[0]} {pad.centre[1]}) (end {pad.centre[0] + 0.5} {pad.centre[1]}) '
                                     f'(width 0.2) (layer "B.Cu") (net "{pad.net}"))'))
        self.assertTrue(any("on B.Cu ends on a pad of R301" in p for p in r301_copper_problems(stray)))

    def touches_r301(self, node):
        pads = pads_of(self.tree, "R301")
        table = board_geometry.net_table(self.tree)
        return board_geometry.item_net(node, table, "x") in {pad.net for pad in pads} and any(
            pad_touches(pad, [node], pad.net) for pad in pads)


class RecordsNameTheSwappedPart(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C5: Every record in the main board folder that names the clamp part for any of D502, D504, D506, D523, D524, D527 and D528 states the swapped part, Nexperia BAT54SW,115 (LCSC C78606): the per-reference rows of the parts specification, the per-reference rows of the schematic specification and of every sheet record that names a clamp, the per-reference clamp rows of the circuit verdicts, the circuit-proof clamp decks and the generators and comments that write them, the traceability rows that name the clamp, and the catalogue extract, which carries an entry for C78606 so the board tier's catalogue check passes. The pin-limits record's single shared clamp entry is re-keyed to C78606 with pins 1, 2 and 3 limited from the maker's sheet, with no split entries, and the C47546 clamp entry is gone unless another part still uses it, so the pin-limit and derating check evaluates all seven references and prints no skipped-part line for any. The test fails when any such record still names C47546 for one of the seven, when a record names C78606 for a reference outside the seven, when the pin-limits record lacks the C78606 entry or keeps a second clamp entry for the same references, when the catalogue extract lacks C78606, and when the check run on the main board evaluates a clamp reference against no entry. Out of scope: the electrical-equivalence reading (the equivalence criterion), and the schematic symbol and board fields.
    # The part named for D502, D504 and D506 is superseded: since 2026-12-24 they carry the Jiangsu Changjing BAS70W-04 (LCSC C77309), the same package and pin order, and the BAT54SW,115 stays on D523, D524, D527 and D528; the records name each clamp's own part, C77309 is also named for D532, D533 and D534, and each number has one pin-limits entry.
    def test_every_record_naming_a_clamp_states_the_swapped_part_and_the_pin_limit_check_resolves_all_seven(self):
        self.assertEqual(old_number_lines(), [])
        limits = record("pin-limits.yaml")
        for part in PARTS:
            clamp = [entry for entry in limits["parts"] if str(entry["lcsc"]) == part.lcsc]
            self.assertEqual(len(clamp), 1, part.lcsc)
            self.assertEqual({str(pin["pin"]) for pin in clamp[0]["pins"]}, {"1", "2", "3"}, part.lcsc)
        self.assertEqual([part for part in limits["parts"] if str(part["lcsc"]) == OLD_NUMBER], [])
        loaded, problems = board_check.load_pin_limits(board_check.require_yaml(), REPO, repository(), design(), False)
        self.assertEqual(problems, [])
        placed, _, _ = board_check.placed_positions(REPO, design(), repository())
        pins = {}
        for (reference, pin), _ in self.pin_nets.items():
            pins.setdefault(reference, set()).add(pin)
        self.assertEqual(unresolved_clamps(loaded, placed, pins), [])
        extract = record("catalogue-extract.yaml")
        for part in PARTS:
            self.assertEqual([str(entry["lcsc"]) for entry in extract["entries"]].count(part.lcsc), 1, part.lcsc)
        # The per-reference records, row by row.
        self.assertEqual(part_entry_problems(record("parts-specification.yaml")["positions"], "reference", "lcsc"), [])
        spec = [part for sheet in record("schematic-spec.yaml")["sheets"] for part in sheet["parts"]]
        self.assertEqual(part_entry_problems(spec, "ref", "lcsc"), [])
        for reference, number in (("D506", OLD_NUMBER), ("D506", BAT54SW.lcsc), ("D523", BAS70W.lcsc)):
            spoiled = copy.deepcopy(spec)
            next(part for part in spoiled if part["ref"] == reference)["lcsc"] = number
            self.assertTrue(any(p.startswith(f"{reference} reads {number}") for p in part_entry_problems(spoiled, "ref", "lcsc")))
        self.assertEqual(part_entry_problems(sheet_entries(), "ref", "lcsc"), [])
        self.assertEqual(row_problems(read_text("circuit-verdicts.md")), [])
        self.assertEqual(traceability_problems(read_text("traceability.md")), [])
        self.assertIn("D502 BAS70W-04", read_text("traceability.md"))
        self.assertIn("D523/D524 BAT54SW", read_text("traceability.md"))
        # The clamp decks model each thermistor clamp's own part on its own node.
        decks = [read_text("circuit-proof", name) for name in deck_names()]
        self.assertEqual(deck_problems(decks), [])
        # Faults, each fed as a synthetic input.
        self.assertEqual(deck_problems([decks[0].replace("* BAS70W-04 as", "* BAT54SW as")] + decks[1:]), ["the deck of D502 models ['BAT54SW'], not BAS70W-04"])
        self.assertTrue(any("the clamp decks hold" in p for p in deck_problems(decks[1:])))
        self.assertTrue(any("has no line" in p for p in deck_problems([decks[0].replace("D502_2 NTC_COF +3V3A", "D502_2 +3V3A NTC_COF")] + decks[1:])))
        for number in (BAS70W, BAT54SW):
            stale, split = copy.deepcopy(loaded), copy.deepcopy(loaded)
            next(part for part in stale["parts"] if str(part["lcsc"]) == number.lcsc)["lcsc"] = OLD_NUMBER
            self.assertEqual([p.split(" ")[0] for p in unresolved_clamps(stale, placed, pins)], list(number.clamps))
            entry = next(part for part in split["parts"] if str(part["lcsc"]) == number.lcsc)
            entry["pins"] = entry["pins"][:2]
            self.assertEqual([p.split(" is ")[0] for p in unresolved_clamps(split, placed, pins)], [f"{r} pin 3" for r in number.clamps])
        wrong = copy.deepcopy(placed)
        wrong["D524"]["lcsc"] = OLD_NUMBER
        self.assertEqual(len(unresolved_clamps(loaded, wrong, pins)), 1)
        verdicts = read_text("circuit-verdicts.md")
        for stated, spoilt, finding in (("| D523 (BAT54SW C78606)", "| D523 (BAT54S C47546)", "D523: "), ("| D523 (BAT54SW C78606)", "| D523 (BAS70W-04 C77309)", "D523: "),
                                        ("| D504 (BAS70W-04 C77309)", "| D504 (BAT54SW C78606)", "D504: "),
                                        ("| D521 (PESD5V0F1BL C45961)", "| D521 (PESD5V0F1BL C78606)", "D521 names C78606"),
                                        ("| D521 (PESD5V0F1BL C45961)", "| D521 (PESD5V0F1BL C77309)", "D521 names C77309")):
            self.assertIn(stated, verdicts)
            found = row_problems(verdicts.replace(stated, spoilt))
            self.assertEqual(len(found), 1, found)
            self.assertTrue(found[0].startswith(finding), found)
        trace = read_text("traceability.md")
        for stated, spoilt in (("D502 BAS70W-04", "D502 BAT54S"), ("D502 BAS70W-04", "D502 BAT54SW"), ("D523/D524 BAT54SW", "D523/D524 BAT54S"), ("D523/D524 BAT54SW", "D523/D524 BAS70W-04")):
            self.assertTrue(traceability_problems(trace.replace(stated, spoilt)), spoilt)
        entries = copy.deepcopy(record("parts-specification.yaml")["positions"])
        next(e for e in entries if e["reference"] == "D504")["lcsc"] = OLD_NUMBER
        self.assertTrue(part_entry_problems(entries, "reference", "lcsc"))
        for part in PARTS:
            extra = copy.deepcopy(record("parts-specification.yaml")["positions"])
            next(e for e in extra if e["reference"] == "D521")["lcsc"] = part.lcsc
            found = part_entry_problems(extra, "reference", "lcsc")
            self.assertEqual(len(found), 1, found)
            self.assertTrue(found[0].startswith(f"entries naming {part.lcsc}") and "D521" in found[0], found)
        self.assertEqual(uncommented("x.yaml", "# C47546 history\nlcsc: C78606"), ["lcsc: C78606"])
        self.assertEqual(len(uncommented("x.yaml", "lcsc: C47546")), 1)
        self.assertEqual(len(uncommented("x.md", "# heading naming C47546")), 1)
        deck = "* clamp deck\n# generator comment still naming C47546\n.model D"
        self.assertEqual(sum(OLD_NUMBER in line for line in uncommented("C_x.py", deck, "circuit-proof")), 1)
        self.assertEqual(sum(OLD_NUMBER in line for line in uncommented("C_x.cir", "* deck naming C47546", "circuit-proof")), 1)
        self.assertEqual(sum(OLD_NUMBER in line for line in uncommented("pin-limits.yaml", "# SOT-23 BAT54S (C47546) to this part", None)), 0)
        self.assertEqual(sum(OLD_NUMBER in line for line in uncommented("pin-limits.yaml", "# SOT-23 BAT54S (C47546) to this part", "sheets")), 0)


class SheetFigures(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C6: The maker's sheet for the swapped part (https://www.lcsc.com/datasheet/lcsc_datasheet_2407241045_Nexperia-BAT54SW-115_C78606.pdf, fetched by curl and read with pdftotext) is read, and each figure the records use for each of the seven clamp references is compared with the sheet's figure for the BAT54SW,115 with the arithmetic shown in the evidence. The uses are read from the netlist: the thermistor inputs NTC_COF (D502), NTC_STM (D504) and NTC_WAND (D506), the steam-path pressure I2C pins STM_SCL and STM_SDA (D523, D524) and the brew-path pressure I2C pins BREW_SCL and BREW_SDA (D527, D528). The figures compared are reverse leakage against the 2 uA at 25 V and 25 degC that the error budget's 0.56 degC clamp-leakage term and the front-end proof script use; forward voltage against the 0.24 V at 0.1 mA and 0.32 V at 1 mA maxima that fit the thermistor clamp decks, the shorted-lead verdict rows and the I2C pin-voltage rows; reverse voltage against the 30 V of the pin limits and the 0.75 derating share of 22.5 V; total power and forward current against the 200 mW and 200 mA the derating rows use; diode capacitance against the 10 pF of the line-capacitance sums, thermistor and I2C bus alike; and the sheet's pin functions against the board's pads, pin 1 the anode of diode 1, pin 2 the cathode of diode 2 and pin 3 the common node. Each figure of the swapped part is at least as good as the one used, or the record that uses it is re-derived with the sheet's figure and its margin shown to hold. The inspection fails on a sheet figure worse than the one a record uses with that record unchanged, on a node among the seven uses left uncompared, and on a figure compared without the sheet's test condition. Out of scope: parts other than the BAT54SW,115, and measurement on built boards.
    # The part named for D502, D504 and D506 is superseded: since 2026-12-24 they carry the Jiangsu Changjing BAS70W-04 (LCSC C77309), the same package and pin order, and the BAT54SW,115 stays on D523, D524, D527 and D528; the thermistor clamps' figures are compared with the BAS70W-04 maker's sheet and the I2C clamps' with the BAT54SW,115 sheet.
    def test_every_figure_the_records_use_for_the_clamps_is_no_better_than_the_sheet_states_and_the_pins_match(self):
        pins = symbol_pins(self.netlist)
        # The pins are the symbol's own, in the netlist the schematic exports, for each of the seven: pin 1 A, pin 2 K, pin 3 COM, all passive;
        # on the board pin 1 is on GND, pin 2 on the supply and pin 3 on the signal node.
        for reference in CLAMPS:
            self.assertEqual(pins[reference], {"1": ("A", "passive"), "2": ("K", "passive"), "3": ("COM", "passive")})
            nets = pad_nets(self.tree, reference)
            self.assertEqual((bare(nets["1"]), bare(nets["2"]), bare(nets["3"])), ("GND", SUPPLY[reference], SIGNAL[reference]))
        # The seven uses are the thermistor inputs and the two I2C buses, each a clamp of the seven on the node it names and each under one of the two sheets.
        self.assertEqual({SIGNAL[r] for r in BAS70W.clamps}, {"NTC_COF", "NTC_STM", "NTC_WAND"})
        self.assertEqual({SIGNAL[r] for r in BAT54SW.clamps}, {"STM_SCL", "STM_SDA", "BREW_SCL", "BREW_SDA"})
        self.check_thermistor_clamps(pins)
        self.check_i2c_clamps(pins)

    def check_pin_faults(self, part, used):
        # A symbol whose pins 1 and 2 are swapped, one missing its pin 3, and a clamp with no pins.
        reference = part.clamps[-1]
        swapped, short = copy.deepcopy(used["pins"]), copy.deepcopy(used["pins"])
        swapped[reference]["1"], swapped[reference]["2"] = swapped[reference]["2"], swapped[reference]["1"]
        del short[reference]["3"]
        self.assertTrue(any(p.startswith(f"{reference} pin 1") for p in comparison_problems(part, **dict(used, pins=swapped))))
        self.assertTrue(any(f"{reference} has pins" in p for p in comparison_problems(part, **dict(used, pins=short))))
        self.assertTrue(any(f"{reference} has no pins" in p for p in comparison_problems(part, **dict(used, pins={r: v for r, v in used["pins"].items() if r != reference}))))

    def check_thermistor_clamps(self, pins):
        """D502, D504 and D506 against the BAS70W-04 sheet."""
        rows = clamp_rows(BAS70W)
        self.assertEqual(len(rows), 3)
        deck_texts = [read_text("circuit-proof", name) for name in deck_names()]
        decks = [model_of(text) for text in deck_texts]
        self.assertEqual(len(decks), 3)
        self.assertEqual(decks, [generator_models()["BAS70W-04"]] * 3)
        logged = [deck_points(read_text("circuit-proof", name.replace(".cir", ".log"))) for name in deck_names()]
        self.assertEqual([len(points) for points in logged], [4] * 3)
        leakages = verdict_leakages_a(rows)
        self.assertEqual({tc: len(found) for tc, found in leakages.items()}, {70.0: 3, 85.0: 3})
        currents = verdict_currents_a(rows)
        self.assertEqual(len(currents), 3)
        used = dict(leaks_a=script_leaks() + curve_leaks(leakages), models=decks,
                    voltage_limits_v=pin_limit_figures(BAS70W) + verdict_voltage_limits_v(rows), power_mw=verdict_power_mw(rows),
                    capacitances_f=verdict_capacitances_f(rows), current_limits_a=[rating for _, rating in currents] + verdict_surge_ratings_a(rows),
                    forward_points=verdict_forward_points(rows) + [point for points in logged for point in points], pins=pins)
        self.assertEqual(comparison_problems(BAS70W, **used), [])
        # What each reading found, so a clause that stopped matching would leave a count short.
        self.assertEqual(used["current_limits_a"], [BAS70W.if_max_a] * 6)
        self.assertEqual(used["power_mw"], [BAS70W.ptot_mw] * 3)
        self.assertEqual(len(verdict_forward_points(rows)), 3 * 2)
        self.assertEqual(len(used["voltage_limits_v"]), 3 * 2 + 3)
        self.assertEqual(len(used["leaks_a"]), 7 + 6)
        # The current the rows state is the most the decks' logs print for the supply levels the rows name, 3.3 V and 3.4 V, to the digit they give.
        for current, _ in currents:
            self.assertAlmostEqual(current, max(i for points in logged for i, _ in points[:2]), delta=0.05e-3)
        # The rows hold the clamp to the sheet's 200 mW, and the 1.5 mW they state is worked out here: the clamp current at the sheet's next VF maximum up (1.0 V at 15 mA), inside the policy's share of the sheet's 200 mW.
        self.assertLess(worst_power_mw(BAS70W, max(i for i, _ in currents)), derating_share("power") * BAS70W.ptot_mw)
        self.assertAlmostEqual(worst_power_mw(BAS70W, 1.5e-3), 1.5)
        self.assertRaises(ValueError, worst_power_mw, BAS70W, 26e-3)
        # The derating policy's 0.75 share of the sheet's 70 V is 52.5 V, above the 3.6 V the rows state across a clamp.
        self.assertAlmostEqual(derating_share("voltage") * BAS70W.vr_max_v, 52.5)
        # The leakage the script carries is what its log prints, and the error budget's present figure is the log's.
        log = read_text("circuit-proof", "C_front_ends.log")
        self.assertAlmostEqual(used_leakage() * 1e6, float(re.search(r"leakage taken: clamp ([0-9.]+) uA", log).group(1)), delta=0.005)
        self.assertEqual(budget_share_now(), logged_share())
        self.assertNotEqual(budget_share_now(read_text("error-budget.md").replace("becomes 0.68 degC", "becomes 0.38 degC")), logged_share())

        def worse(**change):
            return comparison_problems(BAS70W, **dict(used, **change))

        # Faults, each fed as a synthetic record text or reading: every figure made worse than the sheet's is found.
        self.check_pin_faults(BAS70W, used)
        # (a) forward current: a verdict row text with a limit above the sheet's 70 mA, in either place the rows state it.
        bigger = [row.replace("of 70 mA", "of 200 mA") for row in rows]
        self.assertEqual(len([p for p in worse(current_limits_a=[rating for _, rating in verdict_currents_a(bigger)]) if "forward current rating" in p]), 3)
        surge = [row.replace("under its 70 mA", "under its 100 mA") for row in rows]
        self.assertEqual(len([p for p in worse(current_limits_a=verdict_surge_ratings_a(surge)) if "forward current rating" in p]), 3)
        self.assertTrue(worse(current_limits_a=[]))
        # (b) forward voltage: the BAT54SW's model left in a deck, a fitted model that gives less, a log and a verdict row with a lower pin level, and a current above the table.
        self.assertTrue(any("deck model gives" in p for p in worse(models=decks[1:] + [generator_models()["BAT54SW"]])))
        weak = deck_texts[0].replace("N=1.04", "N=1.00")
        self.assertNotEqual(weak, deck_texts[0])
        self.assertTrue(any("deck model gives" in p for p in worse(models=decks[1:] + [model_of(weak)])))
        self.assertTrue(worse(models=[]))
        self.assertTrue(worse(models=[model_of("no model here")]))
        old_levels = [row.replace("sits at 3.74 V", "sits at 3.635 V").replace("to 3.83 V", "to 3.73 V") for row in rows]
        self.assertEqual(len([p for p in worse(forward_points=verdict_forward_points(old_levels)) if "a record uses" in p]), 6)
        low_log = read_text("circuit-proof", "C_ntc_cof_clamp.log").replace("pin_rail3p4 = 3.834842e+00", "pin_rail3p4 = 3.734842e+00")
        self.assertEqual(len([p for p in worse(forward_points=deck_points(low_log)) if "a record uses" in p]), 1)
        self.assertTrue(any("above the sheet's table" in p for p in worse(forward_points=[(26e-3, 1.4)])))
        self.assertTrue(worse(forward_points=[]))
        # (c) leakage: the script's maximum, a point of its curve, the multiple it carries, and a verdict row, each made smaller than the sheet's.
        script = front_end_script()
        for stated, spoilt, count in (("I_MAX_25 = 0.1e-6", "I_MAX_25 = 0.05e-6", 1), ("3.0: (0.013e-6, 1.7e-6)", "3.0: (0.013e-6, 1.5e-6)", 1),
                                      ("0.5: (0.010e-6, 1.5e-6), 3.0: (0.013e-6", "0.5: (0.008e-6, 1.5e-6), 3.0: (0.013e-6", 1),
                                      ("I_CLAMP_70 = 2 * i_rev", "I_CLAMP_70 = 1 * i_rev", 1), ('"BAS70W-04-CJ", 3.0, 70.0)   #', '"BAS70W-04-CJ", 3.0, 25.0)   #', 2)):
            self.assertIn(stated, script)
            self.assertEqual(len([p for p in worse(leaks_a=script_leaks(script.replace(stated, spoilt))) if "leakage used" in p]), count, spoilt)
        for stated, spoilt in (("0.24 uA at 70 degC", "0.12 uA at 70 degC"), ("0.64 uA at 85 degC", "0.32 uA at 85 degC")):
            small = verdict_leakages_a([row.replace(stated, spoilt) for row in rows])
            self.assertEqual(len([p for p in worse(leaks_a=curve_leaks(small)) if "leakage used" in p]), 3, spoilt)
        self.assertTrue(worse(leaks_a=[]))
        # (d) reverse voltage, power and capacitance, the last two stated by no row today and compared if one does.
        self.assertTrue(any("pin limit" in p for p in worse(voltage_limits_v=used["voltage_limits_v"] + [75.0])))
        self.assertEqual(len([p for p in worse(voltage_limits_v=verdict_voltage_limits_v([row.replace("of 70 V", "of 100 V") for row in rows])) if "pin limit" in p]), 3)
        self.assertTrue(worse(voltage_limits_v=[]))
        self.assertTrue(any("power rating" in p for p in worse(power_mw=verdict_power_mw([rows[0] + " against Ptot 250 mW"]))))
        self.assertTrue(any("capacitance used" in p for p in worse(capacitances_f=verdict_capacitances_f([rows[0] + " Capacitance 1 pF max"]))))

    def check_i2c_clamps(self, pins):
        """D523, D524, D527 and D528 against the BAT54SW,115 sheet."""
        rows = clamp_rows(BAT54SW)
        self.assertEqual(len(rows), 4)
        terms = pin_capacitance_terms()
        # The generator's own statement of the pins' capacitance is the sum of the terms the script evaluates.
        self.assertAlmostEqual(sum(terms) * 1e12, float(re.search(r"the pins take ([0-9.]+) pF", read_text("circuit-proof", "C_gen_decks.py")).group(1)), places=6)

        def maxima(figures):
            return [(figure, BAT54SW.ir_max_a, BAT54SW.ir_condition) for figure in figures]

        used = dict(leaks_a=maxima([script_maxima()[1]] + budget_leakage()), models=[generator_models()["BAT54SW"]],
                    voltage_limits_v=pin_limit_figures(BAT54SW) + verdict_voltage_limits_v(rows), power_mw=verdict_power_mw(rows),
                    capacitances_f=[used_capacitance()] + verdict_capacitances_f(rows), current_limits_a=[rating for _, rating in verdict_currents_a(rows)],
                    forward_points=verdict_forward_points(rows), pins=pins)
        self.assertEqual(comparison_problems(BAT54SW, **used), [])
        # What each reading found, so a clause that stopped matching would leave a count short.
        self.assertGreaterEqual(len(budget_leakage()), 1)
        self.assertEqual(len(verdict_capacitances_f(rows)), 4)
        self.assertEqual(used["forward_points"], [(0.1, 0.8)] * 4)
        self.assertEqual(len(used["voltage_limits_v"]), 3 * 2)
        # The derating policy's 0.75 share of the sheet's 30 V is 22.5 V, above the 3.6 V supply the clamps stand across.
        self.assertAlmostEqual(derating_share("voltage") * BAT54SW.vr_max_v, 22.5)

        def worse(**change):
            return comparison_problems(BAT54SW, **dict(used, **change))

        # Faults, each fed as a synthetic record text or reading: every figure made worse than the sheet's is found.
        self.check_pin_faults(BAT54SW, used)
        # (a) forward current and power, stated by no I2C row today and compared if one does.
        self.assertTrue(any("forward current rating" in p for p in worse(current_limits_a=[r for _, r in verdict_currents_a([rows[0] + " IF 1.6 mA of 400 mA"])])))
        self.assertTrue(any("power rating" in p for p in worse(power_mw=verdict_power_mw([rows[0] + " against Ptot 250 mW"]))))
        # (b) capacitance: the front-end script's sum with the clamp's term made smaller than the sheet's 10 pF, and a verdict row text likewise.
        script = front_end_script()
        smaller = script.replace("2 * 0.55e-12 + 10e-12", "2 * 0.55e-12 + 6e-12")
        self.assertNotEqual(smaller, script)
        self.assertEqual(used_capacitance(smaller), 6e-12)
        self.assertTrue(any("capacitance used" in p for p in worse(capacitances_f=[used_capacitance(smaller)])))
        small_rows = [row.replace("Capacitance 10 pF max", "Capacitance 4 pF max") for row in rows]
        self.assertEqual(len([p for p in worse(capacitances_f=verdict_capacitances_f(small_rows)) if "capacitance used" in p]), 4)
        self.assertTrue(worse(capacitances_f=[]))
        # (c) forward voltage: a model that gives less than the sheet's maxima, and a verdict row text with a lower figure than Table 7's.
        weak = generator_models(read_text("circuit-proof", "C_gen_decks.py").replace("N=1.04", "N=1.00"))
        self.assertTrue(any("deck model gives" in p for p in worse(models=[weak["BAT54SW"]])))
        low_rows = [row.replace("Table 7 (0.8 V)", "Table 7 (0.6 V)") for row in rows]
        self.assertEqual(len([p for p in worse(forward_points=verdict_forward_points(low_rows)) if "a record uses" in p]), 4)
        self.assertTrue(worse(forward_points=[]))
        # (d) leakage in the error budget and the script, and reverse voltage: each made worse than the sheet's.
        budget = read_text("error-budget.md")
        self.assertIn("BAT54SW 2 uA", budget)
        self.assertTrue(any("leakage used" in p for p in worse(leaks_a=maxima(budget_leakage(budget.replace("BAT54SW 2 uA", "BAT54SW 1 uA"))))))
        self.assertTrue(any("leakage used" in p for p in worse(leaks_a=maxima([script_maxima(script.replace("else 2e-6 * ratio", "else 1e-6 * ratio"))[1]]))))
        self.assertTrue(worse(leaks_a=[]))
        self.assertTrue(any("pin limit" in p for p in worse(voltage_limits_v=used["voltage_limits_v"] + [36.0])))
        self.assertTrue(any("pin limit" in p for p in worse(voltage_limits_v=verdict_voltage_limits_v([rows[0] + " VR 3.6 V of 40 V"]))))
        self.assertTrue(worse(voltage_limits_v=[]))


class FullCheckEnvironment(unittest.TestCase):
    def run_stand_in(self, check):
        """(the environment the stand-in saw, the module's environment before and after, what full_check_lines raised or returned)."""
        seen = []

        def stand_in(*arguments):
            seen.append(board_check.KICAD_ENVIRONMENT)
            return check()

        before = board_check.KICAD_ENVIRONMENT
        try:
            outcome = full_check_lines(stand_in)
        except RuntimeError as error:
            outcome = error
        return seen, before, board_check.KICAD_ENVIRONMENT, outcome

    def test_the_check_runs_in_the_isolated_environment_and_it_is_put_back_after_a_return(self):
        # SOL-BOARD-TOOLING-TESTS-DO-NOT-ASSUME-THE-OWNERS-MAC.C2: The test that runs the full pre-order check on the committed main board reports no line saying the design does not include a footprint or symbol library, and no violation line beyond the board's accepted ones, on a host whose layout editor user configuration holds no library tables, and after the run, whether the check passed or raised, the check's KiCad environment is as it was before. Out of scope are the board's accepted lines and any other check.
        with empty_user_configuration() as home:
            seen, before, after, outcome = self.run_stand_in(lambda: [])
        self.assertIsNone(before)
        self.assertIsNone(after)
        self.assertEqual(outcome, ([], [], []))
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0], dict)
        self.assertNotEqual(seen[0].get("KICAD_CONFIG_HOME"), home, "the check's own configuration, not the caller's")

    def test_the_environment_the_module_held_before_is_put_back_after_a_raise(self):
        # SOL-BOARD-TOOLING-TESTS-DO-NOT-ASSUME-THE-OWNERS-MAC.C2: The test that runs the full pre-order check on the committed main board reports no line saying the design does not include a footprint or symbol library, and no violation line beyond the board's accepted ones, on a host whose layout editor user configuration holds no library tables, and after the run, whether the check passed or raised, the check's KiCad environment is as it was before. Out of scope are the board's accepted lines and any other check.
        def fail():
            raise RuntimeError("the check failed")

        held = {"HELD": "before"}
        with mock.patch.object(board_check, "KICAD_ENVIRONMENT", held):
            seen, before, after, outcome = self.run_stand_in(fail)
            self.assertIs(before, held)
            self.assertIs(after, held)
        self.assertIsInstance(outcome, RuntimeError)
        self.assertEqual(len(seen), 1)
        self.assertIsNot(seen[0], held)
        self.assertIn("KICAD_CONFIG_HOME", seen[0])


class FullCheck(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C4: The full pre-order check on the committed main board passes with no violation line other than its signed accepted lines, and the locked critical copper at the seven clamps, the NTC_COF, NTC_STM and NTC_WAND copper, carries the copper lock flag on the committed board. The evidence names the gate run and the commit it ran on. Out of scope: the owner's decision on vias in pads.
    # SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C8: The pre-order check, run on the finished layout against the records the schematic leaf authored, passes, and a failing rule is resolved by a change to the design or to a record, never by judging the failure unimportant. The run includes the plated-hole spacing rule with no hole_to_hole violation outside the same_connector_pins entries of the record, each such entry and each mains exception entry confirmed against the finished layout, and the test-point courtyard rule, which the board's 84 test points meet by using a small test-point footprint in the board's own library whose courtyard clears that rule at their pitch. Authoring the records, and comparing the cable between the two boards' headers pin for pin, are out of scope.
    def test_the_full_pre_order_check_of_the_committed_main_board_has_no_violation_line_beyond_its_accepted_ones(self):
        # SOL-MAIN-BOARD-EXCEPTIONS-COVER-EVERY-REPORTED-SHORTFALL-PAIR.C1: A run of the pre-order check on the finished main board lists no mains-to-mains shortfall pair that no draft entry of the separation basis record covers, and each pair added to the record has a draft entry stating its ground and the element bounding the fault. Out of scope is signing any entry.
        # SOL-BOARD-TOOLING-TESTS-DO-NOT-ASSUME-THE-OWNERS-MAC.C2: The test that runs the full pre-order check on the committed main board reports no line saying the design does not include a footprint or symbol library, and no violation line beyond the board's accepted ones, on a host whose layout editor user configuration holds no library tables, and after the run, whether the check passed or raised, the check's KiCad environment is as it was before. Out of scope are the board's accepted lines and any other check.
        lines, accepted, warned = committed_full_check()
        self.assertEqual(unsigned_violation_lines(lines), [])
        self.assertTrue(all(line.startswith("ACCEPTED") for line in accepted))
        # The tiers ran: accepted lines of a class the workmanship record signs, warning lines of a class the severity policy marks, and no side_fiducials line.
        self.assertEqual(full_check_problems(lines, accepted, warned), [])
        # Faults for that assertion: a result whose ACCEPTED list is emptied (a skipped tier), one whose WARNING lines are dropped, one with a side_fiducials line.
        self.assertIn("no ACCEPTED line of a signed workmanship class", full_check_problems(lines, [], warned))
        self.assertIn("no WARNING line of a class the severity policy marks WARNING", full_check_problems(lines, accepted, []))
        extra = board_check.Violation("main-board", "side_fiducials", "B.Cu", "a synthetic fault").line()
        found = full_check_problems(lines + [extra], accepted, warned)
        self.assertTrue(any("side_fiducials" in p for p in found))
        # Self-test of the line filter only (not evidence the check can fail): it returns exactly the VIOLATION lines it is given.
        self.assertEqual(unsigned_violation_lines(lines + [extra]), [extra])
        # The uncovered-pair half of the criterion is the VIOLATION-free assertion above: an uncovered shortfall prints as a VIOLATION.
        # This half: at least one covered pair was judged, and every covering line states its ground and bound.
        self.assertEqual(covered_shortfall_problems(accepted), [])
        self.assertEqual(covered_shortfall_problems([]), ["no ACCEPTED spacing_exception line: the run judged no covered shortfall pair"])
        covering = next(line for line in accepted if line.startswith("ACCEPTED") and line_rule(line) == "spacing_exception")
        for token in ("bounded by: ", "reason: ", "accepted exception:"):
            self.assertEqual(covered_shortfall_problems([covering.replace(token, "")]),
                             [f"covering line without ground or bound: {covering.replace(token, '')}"])

    # SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C8: The pre-order check, run on the finished layout against the records the schematic leaf authored, passes, and a failing rule is resolved by a change to the design or to a record, never by judging the failure unimportant. The run includes the plated-hole spacing rule with no hole_to_hole violation outside the same_connector_pins entries of the record, each such entry and each mains exception entry confirmed against the finished layout, and the test-point courtyard rule, which the board's 84 test points meet by using a small test-point footprint in the board's own library whose courtyard clears that rule at their pitch. Authoring the records, and comparing the cable between the two boards' headers pin for pin, are out of scope.
    def test_the_74_test_points_use_the_small_footprint_that_clears_the_courtyard_rule_and_each_same_connector_header_pair_is_accepted_once(self):
        # The test points: all 69 on the board's own small footprint.
        items = pad_footprints_of_test_points(self.tree)
        self.assertEqual(pad_footprint_problems(items), [])
        self.assertIn("68 test points, not 69", pad_footprint_problems({k: items[k] for k in sorted(items)[1:]}))
        renamed = dict(items, **{sorted(items)[0]: "TestPoint_Pad_D1.0mm_Drill0.5mm"})
        self.assertEqual(pad_footprint_problems(renamed), [f"{sorted(items)[0]} uses TestPoint_Pad_D1.0mm_Drill0.5mm"])
        # The courtyard arithmetic: the footprint's drawn courtyard at the board's pitch leaves the rule's distance, pad to courtyard and courtyard to courtyard.
        rule = courtyard_rule_mm()
        pad_gap, yard_gap = pad_courtyard_gaps()
        self.assertEqual(rule, 1.0)
        self.assertAlmostEqual(yard_gap, 1.0)
        self.assertAlmostEqual(pad_gap, 1.25)
        self.assertGreaterEqual(pad_gap + 1e-9, rule)
        # The pitch under which the rule is broken is derived from the footprint file and the rule; the library's stated pitch clears it, and the board's own pitches are measured.
        self.assertAlmostEqual(courtyard_clear_pitch_mm(), 2.25)
        self.assertLess(courtyard_clear_pitch_mm(), TEST_POINT_PITCH_MM)
        self.assertIn(f"can stand {TEST_POINT_PITCH_MM:g} mm apart", read_text("main-board.pretty", TEST_POINT_FOOTPRINT + ".kicad_mod"))
        centres = test_point_centres(self.tree)
        self.assertEqual(len(centres), TEST_POINT_COUNT)
        sign_off = read_text("owner-sign-off.md")
        self.assertEqual(test_point_pair_problems(centres, sign_off), [])
        listed, ranges = signed_test_point_pairs(sign_off)
        self.assertEqual((len(listed), ranges), (6, []))
        # Fault: a test point moved beside another makes a new pair under 1.8 mm that S-80 does not list, or under the signed 1.5 mm; a mains-side one nearer than 2.5 mm is caught.
        moved = dict(centres, TP501=(centres["TP502"][0] + 1.7, centres["TP502"][1]))
        self.assertTrue(any(problem.startswith("TP501/TP502 stands 1.700 mm apart, under 1.8 mm") for problem in test_point_pair_problems(moved, sign_off)))
        closer = dict(centres, TP501=(centres["TP502"][0] + 1.4, centres["TP502"][1]))
        self.assertTrue(any("under the signed 1.5 mm" in problem for problem in test_point_pair_problems(closer, sign_off)))
        mains = dict(centres, TP101=(centres["TP501"][0] + 2.0, centres["TP501"][1]))
        self.assertTrue(any("mains-side" in problem for problem in test_point_pair_problems(mains, sign_off)))
        # Fault: a pair S-80 lists that the board has moved apart, and a sign-off record without the row, are each found.
        apart = dict(centres, TP792=(centres["TP792"][0] + 1.0, centres["TP792"][1]))
        self.assertTrue(test_point_pair_problems(apart, sign_off))
        self.assertRaises(AssertionError, test_point_pair_problems, centres, sign_off.replace("- S-80.", "- S-79."))
        # The same full-check run as the test above: no hole_to_hole violation, and each pair of plated pads at 2.0 mm of each of the five headers accepted by exactly one line.
        lines, _, _ = committed_full_check()
        # Each pair of test points the check reports against each other's courtyard is a pair S-80 signs, and the check reports at least one.
        reported = courtyard_pair_lines(lines)
        self.assertTrue(reported)
        signed_near = {frozenset(pair) for pair in itertools.combinations(sorted(centres), 2)
                       if math.dist(centres[pair[0]], centres[pair[1]]) < courtyard_clear_pitch_mm()}
        self.assertLessEqual(reported, signed_near)
        self.assertEqual(courtyard_pair_lines(["WARNING | x | test_point_courtyard | pad | point TP1 is 0.25 mm from the B.CrtYd courtyard of C1"]), set())
        self.assertEqual(plated_hole_problems(lines, self.tree), [])
        for header in SAME_CONNECTOR_HEADERS:
            accepted, failed = plated_hole_lines(lines, header)
            self.assertEqual((len(accepted), failed), (plated_pairs_at_pitch(self.tree, header), []), header)
            self.assertGreaterEqual(len(accepted), 2, header)
            # Fault: the run without one of that header's lines, and with a line repeated, are each found.
            self.assertEqual(len(plated_hole_problems([line for line in lines if line != accepted[0]], self.tree)), 1)
            self.assertEqual(len(plated_hole_problems(lines + accepted[:1], self.tree)), 1)
        synthetic = board_check.Violation("main-board", "hole_to_hole", "J630", "a synthetic fault").line()
        self.assertEqual(len(plated_hole_problems(lines + [synthetic], self.tree)), 1)

    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C4: The full pre-order check on the committed main board passes with no violation line other than its signed accepted lines, and the locked critical copper at the seven clamps, the NTC_COF, NTC_STM and NTC_WAND copper, carries the copper lock flag on the committed board. The evidence names the gate run and the commit it ran on. Out of scope: the owner's decision on vias in pads.
    def test_the_locked_critical_copper_of_the_thermistor_nets_carries_the_copper_lock_flag_on_the_committed_board(self):
        text = read_text("main-board.kicad_pcb")
        items = board_items(text)
        for net in THERMISTOR_NETS:
            copper = [item for item in items if bare(item["net"]) == net]
            self.assertTrue(copper, net)
            self.assertTrue(all(item["locked"] for item in copper), net)
        self.assertEqual(unlocked_thermistor(items), [])
        # Fault: the board's own text with the lock token removed from one item of each net, read by the same parser as the real board.
        for net in THERMISTOR_NETS:
            found = unlocked_thermistor(board_items(unlock_one(text, net)))
            self.assertEqual(len(found), 1, net)
            self.assertTrue(found[0].endswith(f"on /{net}"), found)


class SherlockHeadersInTheFullCheck(Committed):
    def test_the_two_sherlock_headers_hole_spacing_is_accepted_at_1_20_mm_by_their_own_entries_and_by_no_other_line(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C5: The separation basis record's same-connector hole spacing entries for J791 and J821 each state 1.20 mm, give the 0.80 mm drill of the maker's drawing as their reason, and carry the date of the owner's re-acceptance, and the record's header note states the change from 1.25 mm. An entry for J791 or J821 left at 1.25 mm, or one without the re-acceptance date, fails. The pre-order check passes both headers' hole spacing against the record. Out of scope: entries of other connectors.
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        lines, _, _ = committed_full_check()
        self.assertEqual(sherlock_spacing_problems(lines, self.tree), [])
        # the check can fail: a header's lines missing, a line at the old 1.25 mm, and a failing line are each found
        for header in ("J791", "J821"):
            accepted, _ = plated_hole_lines(lines, header)
            self.assertTrue(sherlock_spacing_problems([line for line in lines if line not in accepted], self.tree))
            self.assertTrue(sherlock_spacing_problems([line.replace("accepted down to 1.2 mm", "accepted down to 1.25 mm") for line in lines], self.tree))
            failing = accepted[0].replace("ACCEPTED", "VIOLATION", 1)
            self.assertTrue(sherlock_spacing_problems(lines + [failing], self.tree))


def sherlock_spacing_problems(lines, tree):
    """What the full check's result lacks of the two Sherlock headers' plated-hole spacing: each pair of their 2.0 mm-pitch holes
    accepted once, at the measured 1.2 mm against the entry's 1.2 mm, and no failing line naming either."""
    problems = []
    for header in ("J791", "J821"):
        accepted, failed = plated_hole_lines(lines, header)
        pairs = plated_pairs_at_pitch(tree, header)
        if pairs != 8 or len(accepted) != pairs:
            problems.append(f"{header}: {len(accepted)} accepted lines for {pairs} pairs at pitch, not 8")
        problems += [f"{header}: failing line {line}" for line in failed]
        problems += [f"{header}: not at 1.2 mm against 1.2 mm: {line}" for line in accepted
                     if "measures 1.2 mm, accepted down to 1.2 mm" not in line]
    return problems

class OneFullCheck(unittest.TestCase):
    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C4: The clamp and side test module runs the main board's full pre-order check once, inside the empty user configuration its callers use now, and both tests that read its result use that one run; the tests' assertions are unchanged and each still fails when its checked property is absent from the result. Out of scope: the module's other tests.
    def test_both_readers_of_the_full_check_share_one_run_in_an_empty_user_configuration_and_each_fails_on_a_result_lacking_its_property(self):
        ran = []

        def lacking():
            home = os.environ.get("KICAD_CONFIG_HOME")
            ran.append((home, os.listdir(home)))
            return [], [], []

        readers = ("test_the_full_pre_order_check_of_the_committed_main_board_has_no_violation_line_beyond_its_accepted_ones",
                   "test_the_74_test_points_use_the_small_footprint_that_clears_the_courtyard_rule_and_each_same_connector_header_pair_is_accepted_once")
        module = sys.modules[__name__]
        with mock.patch.object(module, "_COMMITTED_CHECK", []), mock.patch.object(module, "full_check_lines", lacking):
            result = unittest.TestResult()
            unittest.TestSuite(FullCheck(name) for name in readers).run(result)
        self.assertEqual(result.errors, [])
        self.assertEqual(sorted(test._testMethodName for test, _ in result.failures), sorted(readers))
        self.assertEqual(len(ran), 1)
        self.assertEqual(ran[0][1], [], "the run's user configuration was not empty")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C4: The clamp and side test module runs the main board's full pre-order check once, inside the empty user configuration its callers use now, and both tests that read its result use that one run; the tests' assertions are unchanged and each still fails when its checked property is absent from the result. Out of scope: the module's other tests.
    def test_a_reader_that_changes_its_copy_of_the_result_leaves_the_next_readers_whole(self):
        module = sys.modules[__name__]
        with mock.patch.object(module, "_COMMITTED_CHECK", []), \
                mock.patch.object(module, "full_check_lines", lambda: (["a"], ["b"], ["c"])):
            for part in committed_full_check():
                part.clear()
            self.assertEqual(committed_full_check(), (["a"], ["b"], ["c"]))


class ClampCopper(Committed):
    # SOL-MAIN-BOARD-BACK-SIDE-PARTS-AND-VIAS-IN-PADS-MOVED-BY-THE-PLACEMENT-METHOD.C7: On the committed board the pads of D502, D504, D506, D523, D524, D527 and D528 are connected by copper, and not only in the netlist, to the nets they carry in the schematic (GND, the supply, and the signal node: NTC_COF for D502, NTC_STM for D504, NTC_WAND for D506, STM_SCL and STM_SDA for D523 and D524, BREW_SCL and BREW_SDA for D527 and D528), checked from the board file's copper; and the locked critical copper at the seven clamps, the NTC_COF, NTC_STM and NTC_WAND copper, carries the copper lock flag on the committed board. The test fails on a pad of any of the seven joined to a different net or left unconnected, and on locked critical copper that does not carry the lock flag. Out of scope: R301, the copper lock for any other net, and the question whether any via should leave a surface-mount pad (the sibling vias-in-pads item owns the decision).
    def test_the_clamp_pads_are_joined_by_copper_to_their_nets_and_the_thermistor_copper_there_is_locked(self):
        self.assertEqual(unjoined_pads(self.tree, CLAMPS), [])
        text = read_text("main-board.kicad_pcb")
        self.assertEqual(unlocked_thermistor(board_items(text)), [])
        # Faults: a pad whose net is changed to another net is not joined to it; a pad with its copper removed is unjoined;
        # thermistor copper with its lock token removed from the board text is found.
        moved = copy.deepcopy(self.tree)
        for pad in sexpr.children(footprints(moved)["D506"], "pad"):
            if str(pad[1]) == "3":
                sexpr.child(pad, "net")[1] = "/NTC_STM"
        self.assertTrue(any("D506 pad 3" in p for p in unjoined_pads(moved, ["D506"])))
        stripped = [node for node in self.tree if sexpr.head(node) not in ("segment", "via")]
        self.assertEqual(len(unjoined_pads(stripped, CLAMPS)), 2 * len(CLAMPS))
        self.assertEqual(len(unlocked_thermistor(board_items(unlock_one(text, "NTC_COF")))), 1)


THERMISTOR_NETS = ("NTC_COF", "NTC_STM", "NTC_WAND")


def board_items(text):
    """The copper of a board's text read by the parser the real board goes through: the file read, then the copper of its layout."""
    with tempfile.TemporaryDirectory() as work:
        path = os.path.join(work, "board.kicad_pcb")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return locked_copper.copper(locked_copper.read_layout(path), path)


def unlock_one(text, net):
    """The board's text with the lock token removed from the first locked item of `net`, and nothing else changed."""
    for found in re.finditer(r"\n\t\((?:segment|arc|via)\n(?:\t\t.*\n)*?\t\)", text):
        item = found.group(0)
        if f'(net "/{net}")' in item and "\t\t(locked yes)\n" in item:
            return text[:found.start()] + item.replace("\t\t(locked yes)\n", "", 1) + text[found.end():]
    raise AssertionError(f"no locked item on {net}")


def unlocked_thermistor(items):
    """Each track, via or zone on a thermistor net the clamps stand on (NTC_COF, NTC_STM, NTC_WAND and their sensed ends) that is not locked."""
    nets = {"NTC_COF", "NTC_STM", "NTC_WAND", "NTC_COF_SENS", "NTC_STM_SENS", "NTC_WAND_SENS"}
    return [f"{item['kind']} {item['uuid']} on {item['net']}" for item in items if bare(item["net"]) in nets and not item["locked"]]


if __name__ == "__main__":
    unittest.main()
