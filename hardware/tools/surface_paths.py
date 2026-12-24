#!/usr/bin/env python3
"""The shortest surface paths of a populated board, its part bodies counted: mains to low voltage, and mains to mains.

    surface_paths.py --board B.kicad_pcb --bodies part-bodies.yaml --basis separation-basis.yaml [--project B.kicad_pro]
                     [--sizes nominal|limits|both] [--misplaced MM] [--every] [--jobs N] [--cc CC] [--format text|json]

A distance measured along the bare board is not the distance on the finished one. A part whose body stands off the
board by less than the bridging gap lets a path leave the board, cross the body and come down again, over a slot cut to
lengthen that same path; two bodies side by side less than that gap apart pass it on; and a lead bent over or a foot
reaches further than its pad. This check measures the paths with all of that counted, over the whole board.

What is measured. The board's front, back, edges and slots, and every face of every part body, are surfaces a path runs
along. A gap in air under the bridging gap (1 mm at the pollution degree 2 of the basis; 0.25 mm at 1, 1.5 mm at 3) is
crossed in a straight line and counts at its own length. A gap of exactly the bridging gap, or more, is not crossed.
Copper of the two outer layers, leads and feet are conductors, and so is the pin of a plated hole up to the body above
it. The nets of the project's Mains class are mains; every other piece of copper is low voltage.

Two results are given for each place: at nominal sizes with every part where the board file puts it, and at the makers'
limits with each part out of place by up to `--misplaced` (0.2 mm unless given) along both axes. The second is found by
search: starting from the parts at their nominal, largest and smallest sizes, each size, stand-off and position of each
part on the path is changed in turn, and every change that shortens the path is kept, until none does. Where a gap just too
wide to cross is in the way, which two changes must close between them, the search is first drawn to close it. The search
shows a path that exists; it does not prove that no combination gives a shorter one. Each distance is good to about 0.1 mm,
the step of the grid the surfaces are drawn on.

What it is judged by. Mains to low voltage is held to the basis's mains_to_low_voltage creepage. A path between two mains
nets is reported only where a body or lead makes it shorter than it is on the bare board, by more than 0.1 mm, since the
pre-order check measures the bare board. It is held to the basis's mains_to_mains creepage, to the figure ahead of the fuse
where a net is in the Mains_Entry class, and to the mains_to_low_voltage figure for a pair held at reinforced. An accepted
exception of the basis is not read: a place it covers is still listed. A place within 0.1 mm above its figure is listed as
CLOSE, since the grid cannot tell it apart. Clearance through open air is not measured.

What the body table must hold. `rects` alone give a body and not how high it stands. A footprint's `surface` mapping,
which this check alone reads, gives the rest, in the footprint's own coordinates and millimetres:

    surface:
      source: the maker's document the figures come from
      dimensions: {A1: [0.1, 0.2, 0.3], E: [6.1, 6.35, 6.6]}       # each [least, nominal, most]
      stand_off: A1                                                # the underside above the board
      bodies: [{name: body, x0: -4, y0: -E/2, x1: 4, y1: E/2, height: 3.5}]    # left out: `rects`, as they stand
      leads: [{pad: "1", width: 0.6, thickness: 0.25, line: [[-2, E/2, A1 + 1], [-2, 4.5, 0.125]]}]

A figure is a number or a sum of the dimensions. A lead's line is its middle, each point's height taken from the board.

A part the table does not hold, or holds without its stand-off or, for one with surface-mount pads on both sides of the
barrier, without its leads, cannot be judged. It is taken for the time being as a block resting on the board over its
pads, courtyard and drawn outline, which is no maker's figure. Each such part is named: `UNJUDGED`, and the check fails,
where a path under its figure crosses the block or the part spans the barrier, and `NOT RECORDED` where even the block
brings no path under its figure. A footprint the table does not hold that has no pads, or whose attributes say neither surface mount nor through hole,
is taken to hold no part and is named on a `HOLDS NO PART` line.

Output, the shortest first: a line `UNDER` or `CLOSE` for each two parts, or nets where the copper is no part's pad, with
the shortest path between them and how many others it stands for (`--every` gives each pair of conductors its own line),
then `UNJUDGED`, `NOT RECORDED` and `HOLDS NO PART`, and last `RESULT | PASS` or `RESULT | FAIL`; or one JSON object, which
holds every pair and each path's corners. Exit status: 0 when no place is under its figure and no part is unjudged, 1 when
one is, 2 with `CANNOT RUN` when an input cannot be read or a tool is missing.
Needs PyYAML and a C compiler (`cc`, or the one CC names), which builds surface_paths_solver.c afresh for each run.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import math
import os
import queue
import subprocess
import sys
import tempfile
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import footprint_audit  # noqa: E402
import sexpr  # noqa: E402
from acceptance_entries import wildcard  # noqa: E402
from board_check import CannotRun, clean  # noqa: E402

SOLVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "surface_paths_solver.c")

#: The grid the surfaces are drawn on, in mm, and so how near a figure a distance must stand for the grid to leave it in doubt.
STEP = 0.1
#: The coarser grid the sizes and positions that make each path shortest are searched on, in mm; the path is then measured on STEP.
SEARCH_STEP = 0.2
#: The widest gap a path does not cross in air, in mm, by pollution degree (IEC 60664-1, the least width X of a groove).
BRIDGED = {1: 0.25, 2: 1.0, 3: 1.5}
#: How far each part is taken to be out of place along each axis, in mm, unless the caller says otherwise.
MISPLACED = 0.2
#: How tall a part of no recorded height is taken to be, in mm.
UNKNOWN_HEIGHT = 5.0
#: How far over its figure a path at the first settings may stand and still be searched at the makers' limits, in mm.
MARGIN = 0.6
#: The solver's charge for each mm of a gap over the bridging gap, where the search is let across one.
TOLL = 4.0
#: How long a piece a sloping lead is cut into, in mm.
LEAD_PIECE = 0.2

LEAST, NOMINAL, MOST = 0, 1, 2
SURFACE_KEYS = {"source", "dimensions", "stand_off", "bodies", "leads"}
BODY_KEYS = {"name", "x0", "y0", "x1", "y1", "height"}
LEAD_KEYS = {"pad", "width", "thickness", "line"}

Box = Tuple[float, float, float, float, float, float]


# --- The body table's surface mapping ----------------------------------------------------


def evaluate(expression, sizes: Dict[str, float], what: str) -> float:
    """A figure of the table: a number, or a sum, difference, product or quotient of numbers and named dimensions."""
    def value(node) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in sizes:
            return sizes[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return -value(node.operand) if isinstance(node.op, ast.USub) else value(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = value(node.left), value(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            return left * right if isinstance(node.op, ast.Mult) else left / right
        raise ValueError(ast.unparse(node))

    try:
        found = value(ast.parse(str(expression), mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError) as error:
        raise CannotRun(f"{what} is {json.dumps(expression)}, not a number in millimetres or a sum of the entry's dimensions") from error
    if not math.isfinite(found):
        raise CannotRun(f"{what} is {json.dumps(expression)}, not a number in millimetres")
    return found


class Surface:
    """What a body table entry says of a part's surfaces: its dimensions, stand-off, bodies and leads."""

    def __init__(self, name: str, raw: dict):
        what = f"the surface entry for {name}"
        self.what = what
        self._keys(raw, SURFACE_KEYS, (), what)
        if not isinstance(raw.get("source"), str) or not raw["source"].strip():
            raise CannotRun(f"{what} has no `source` naming the maker's document its figures come from")
        self.dimensions: Dict[str, List[float]] = {}
        dimensions = raw.get("dimensions", {})
        if not isinstance(dimensions, dict):
            raise CannotRun(f"{what}.dimensions is not a mapping of name to [least, nominal, most]")
        for key, values in dimensions.items():
            if not str(key).isidentifier() or not isinstance(values, list) or len(values) != 3:
                raise CannotRun(f"{what}.dimensions.{key} is not a name with [least, nominal, most]")
            figures = [footprint_audit.number(value, f"{what}.dimensions.{key}") for value in values]
            if figures != sorted(figures):
                raise CannotRun(f"{what}.dimensions.{key} is not in the order least, nominal, most")
            self.dimensions[str(key)] = figures
        self.stand_off = raw.get("stand_off")
        self.bodies = self._listed(raw, "bodies", BODY_KEYS)
        self.leads = self._listed(raw, "leads", LEAD_KEYS)
        for index, lead in enumerate(self.leads or []):
            line = lead["line"]
            if not isinstance(line, list) or len(line) < 2 or any(not isinstance(point, list) or len(point) != 3 for point in line):
                raise CannotRun(f"{what}.leads[{index}].line is not two or more points [x, y, height]")
        for choice in (LEAST, NOMINAL, MOST):
            sizes = {key: values[choice] for key, values in self.dimensions.items()}
            self.at(sizes)

    @staticmethod
    def _keys(raw, allowed: Set[str], required: Sequence[str], what: str) -> None:
        if not isinstance(raw, dict):
            raise CannotRun(f"{what} is not a mapping")
        unknown, missing = sorted(set(map(str, raw)) - allowed), sorted(set(required) - set(raw))
        if unknown or missing:
            raise CannotRun(f"{what} " + (f"carries {', '.join(unknown)}, which it does not take" if unknown else f"lacks {', '.join(missing)}"))

    def _listed(self, raw: dict, key: str, keys: Set[str]) -> Optional[List[dict]]:
        if key not in raw:
            return None
        if not isinstance(raw[key], list) or (key == "bodies" and not raw[key]):
            raise CannotRun(f"{self.what}.{key} is not a list")
        for index, item in enumerate(raw[key]):
            self._keys(item, keys, sorted(keys), f"{self.what}.{key}[{index}]")
        return raw[key]

    def at(self, sizes: Dict[str, float]):
        """(stand-off or None, [(x0, y0, x1, y1, height)] or None, [(pad, width, thickness, line)] or None) at these sizes."""
        def figure(value, where: str) -> float:
            return evaluate(value, sizes, f"{self.what}.{where}")

        stand_off = None if self.stand_off is None else figure(self.stand_off, "stand_off")
        if stand_off is not None and stand_off < 0:
            raise CannotRun(f"{self.what}.stand_off is under nought")
        bodies = leads = None
        if self.bodies is not None:
            bodies = [tuple(figure(body[key], f"bodies[{index}].{key}") for key in ("x0", "y0", "x1", "y1", "height"))
                      for index, body in enumerate(self.bodies)]
            for index, (x0, y0, x1, y1, height) in enumerate(bodies):
                if x1 <= x0 or y1 <= y0 or height <= 0:
                    raise CannotRun(f"{self.what}.bodies[{index}] has no volume: x1 must exceed x0, y1 exceed y0 and height exceed nought")
        if self.leads is not None:
            leads = []
            for index, lead in enumerate(self.leads):
                where = f"leads[{index}]"
                width, thickness = figure(lead["width"], f"{where}.width"), figure(lead["thickness"], f"{where}.thickness")
                if width <= 0 or thickness <= 0:
                    raise CannotRun(f"{self.what}.{where} has no width or no thickness")
                leads.append((str(lead["pad"]), width, thickness,
                              [tuple(figure(value, f"{where}.line") for value in point) for point in lead["line"]]))
        return stand_off, bodies, leads


# --- The board --------------------------------------------------------------------------


class Item(NamedTuple):
    """One conductor: a part's pad with its lead, or all the other copper of a net."""

    name: str
    net: str
    part: str
    mains: bool


class Setting(NamedTuple):
    """How one part is taken to stand: which of its three sizes each dimension has, and how far out of place it is."""

    sizes: Tuple[int, ...]
    dx: float
    dy: float


class Fitted:
    """A part on the board: its body, stand-off and leads as the table gives them, or the block it is taken for without."""

    def __init__(self, part: footprint_audit.Part, pads: Sequence[board_geometry.Pad], entry: Optional[footprint_audit.Entry],
                 surface: Optional[Surface], mains: Set[str], index: int):
        self.part, self.pads, self.entry, self.surface, self.index = part, pads, entry, surface, index
        self.name = part.reference
        #: The plan of the most room the part and its pads take, and a millimetre round it.
        self.extent: footprint_audit.Rect = (0.0, 0.0, 0.0, 0.0)
        live = [pad for pad in pads if pad.net]
        self.spans = any(pad.net in mains for pad in live) and any(pad.net not in mains for pad in live)
        self.names = list(surface.dimensions) if surface else []
        through = {str(node[1]) for node in sexpr.children(part.node, "pad") if len(node) > 2 and str(node[2]) == "thru_hole"}
        self.lacks: List[str] = []
        self.block: List[footprint_audit.Rect] = []
        if entry is None or entry.courtyard:
            self.lacks.append("its body is not recorded" if entry is None else "its body is recorded as its courtyard, no maker's figure")
            self.block = self._block()
        nominal = surface.at({key: values[NOMINAL] for key, values in surface.dimensions.items()}) if surface else (None, None, None)
        if not self.block and nominal[0] is None:
            self.lacks.append("its body's height above the board is not recorded")
        if not self.block and nominal[2] is None and self.spans and any(pad.number not in through for pad in live):
            self.lacks.append("its leads are not recorded")
        for pad, *_ in nominal[2] or []:
            if pad not in {each.number for each in pads}:
                raise CannotRun(f"{surface.what} gives a lead for pad {pad}, which {self.name} does not have")
        self.pins = [(pad, drill) for pad, drill in self._holes()]

    def _block(self) -> List[footprint_audit.Rect]:
        """The box about the part's pads, courtyard and drawn outline, on the board."""
        boxes = [pad.box() for pad in self.pads]
        for suffix in ("CrtYd", "Fab"):
            found = outline_box(self.part, f"{'B' if self.part.back else 'F'}.{suffix}")
            if found is not None:
                boxes.append(footprint_audit.placed_rect(self.part, found, stored_frame=True))
        return [(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))] if boxes else []

    def _holes(self):
        for node, pad in zip(sexpr.children(self.part.node, "pad"), self.pads):
            drill = sexpr.child(node, "drill")
            if len(node) > 2 and str(node[2]) == "thru_hole" and drill is not None and pad.net:
                sizes = [float(value) for value in drill[1:] if not isinstance(value, list) and str(value) != "oval"]
                if sizes:
                    yield pad, min(sizes)

    def nominal(self) -> Setting:
        return Setting((NOMINAL,) * len(self.names), 0.0, 0.0)

    def every(self, choice: int, stand_off: int) -> Setting:
        """All sizes at `choice`, those the stand-off is made of at `stand_off`."""
        used = {node.id for node in ast.walk(ast.parse(str(self.surface.stand_off))) if isinstance(node, ast.Name)} if self.surface else set()
        return Setting(tuple(stand_off if name in used else choice for name in self.names), 0.0, 0.0)

    def boxes(self, setting: Setting, thickness: float, items: Dict[Tuple[str, str], int]) -> List[Tuple[int, int, Box]]:
        """(1 for metal, the conductor, box) for each box the part fills, `items` giving each pad's conductor."""
        sizes = {name: self.surface.dimensions[name][choice] for name, choice in zip(self.names, setting.sizes)}
        stand_off, bodies, leads = self.surface.at(sizes) if self.surface else (None, None, None)
        low = stand_off or 0.0

        def put(rect, z0: float, z1: float) -> Box:
            z = (-thickness - z1, -thickness - z0) if self.part.back else (z0, z1)
            return (rect[0] + setting.dx, rect[1] + setting.dy, z[0], rect[2] + setting.dx, rect[3] + setting.dy, z[1])

        plastic: List[Box] = [put(rect, 0.0, UNKNOWN_HEIGHT) for rect in self.block]
        if not self.block:
            if bodies is None:
                bodies = [rect + (UNKNOWN_HEIGHT if height is None else height,) for _, rect, height in self.entry.rects]
            plastic = [put(footprint_audit.placed_rect(self.part, body[:4]), low, low + body[4]) for body in bodies]
        found = [(0, -1, box) for box in plastic]
        for pad, width, thick, line in leads or []:
            conductor = items.get((self.name, pad))
            if conductor is not None:
                found += [(1, conductor, put(footprint_audit.placed_rect(self.part, rect), z0, z1)) for rect, z0, z1 in lead_boxes(width, thick, line)]
        for pad, drill in self.pins:
            x, y = pad.centre
            above = [box for box in plastic if box[0] <= x <= box[3] and box[1] <= y <= box[4]]
            conductor = items.get((self.name, pad.number))
            if above and low > 0 and conductor is not None:
                box = put((x - drill / 2, y - drill / 2, x + drill / 2, y + drill / 2), 0.0, low)
                found.append((1, conductor, (box[0] - setting.dx, box[1] - setting.dy, box[2], box[3] - setting.dx, box[4] - setting.dy, box[5])))
        return found


def lead_boxes(width: float, thickness: float, line) -> List[Tuple[footprint_audit.Rect, float, float]]:
    """A lead as boxes in the footprint's own frame: (plan rectangle, lowest, highest), a sloping run cut into short pieces."""
    found = []
    total = (line[-1][0] - line[0][0], line[-1][1] - line[0][1])
    for (ax, ay, az), (bx, by, bz) in zip(line, line[1:]):
        run, rise = math.hypot(bx - ax, by - ay), bz - az
        length = math.hypot(run, rise)
        if length == 0:
            continue
        heading = (bx - ax, by - ay) if run > 1e-9 else total if math.hypot(*total) > 1e-9 else (1.0, 0.0)
        size = math.hypot(*heading)
        ux, uy = heading[0] / size, heading[1] / size
        level = abs(uy) < 1e-9 or abs(ux) < 1e-9
        pieces = 1 if (level and (run < 1e-9 or abs(rise) < 1e-9)) else math.ceil(length / LEAD_PIECE)
        along, up = thickness / 2 * abs(rise) / length, thickness / 2 * run / length
        half_x, half_y = along * abs(ux) + width / 2 * abs(uy), along * abs(uy) + width / 2 * abs(ux)
        for piece in range(pieces):
            (x0, y0, z0), (x1, y1, z1) = ((ax + (bx - ax) * t, ay + (by - ay) * t, az + rise * t) for t in (piece / pieces, (piece + 1) / pieces))
            rect = (min(x0, x1) - half_x, min(y0, y1) - half_y, max(x0, x1) + half_x, max(y0, y1) + half_y)
            found.append((rect, max(0.0, min(z0, z1) - up), max(z0, z1) + up))
    return found


def outline_box(part: footprint_audit.Part, layer: str) -> Optional[footprint_audit.Rect]:
    """The box about what a footprint draws on a layer, in its own frame, or None when it draws nothing there."""
    points: List[Tuple[float, float]] = []
    for node in part.node[1:]:
        if not isinstance(node, list) or sexpr.head(node) not in ("fp_rect", "fp_line", "fp_poly", "fp_circle", "fp_arc"):
            continue
        on = sexpr.child(node, "layer")
        if on is None or len(on) < 2 or str(on[1]) != layer:
            continue
        what = f"the drawing of {part.reference}"
        if sexpr.head(node) == "fp_circle":
            (x, y), edge = (board_geometry.xy(sexpr.child(node, key), what) for key in ("center", "end"))
            radius = math.dist((x, y), edge)
            points += [(x - radius, y - radius), (x + radius, y + radius)]
            continue
        points += [board_geometry.xy(item, what) for key in ("start", "mid", "end") for item in sexpr.children(node, key)]
        points += [board_geometry.xy(point, what) for item in sexpr.children(node, "pts") for point in sexpr.children(item, "xy")]
    if not points:
        return None
    return (min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points))


def net_classes(project: dict, nets: Set[str], wanted: str) -> Set[str]:
    """The nets the project file's settings put in a class, by name or by any pattern."""
    settings = board_check.setting(project, "net_settings")
    settings = settings if isinstance(settings, dict) else {}
    assigned, patterns = settings.get("netclass_assignments") or {}, settings.get("netclass_patterns") or []
    if not isinstance(assigned, dict) or not isinstance(patterns, list):
        raise CannotRun("the project file's net_settings does not hold the net classes in the form KiCad writes, so a net's class cannot be told")
    found = set()
    for net in nets:
        named = assigned.get(net) or []
        named = named if isinstance(named, list) else [named]
        if wanted in [part.strip() for each in named for part in str(each).split(",")]:
            found.add(net)
    for entry in patterns:
        if isinstance(entry, dict) and entry.get("netclass") == wanted and isinstance(entry.get("pattern"), str):
            pattern = wildcard(entry["pattern"])
            found |= {net for net in nets if pattern.fullmatch(net)}
    return found


class Basis:
    """The figures of the separation basis this check holds a path to."""

    def __init__(self, path: str):
        data = read_yaml(path, "the separation basis")
        low, mains = data.get("mains_to_low_voltage"), data.get("mains_to_mains")
        if not isinstance(low, dict) or not isinstance(mains, dict):
            raise CannotRun(f"the separation basis {path} lacks mains_to_low_voltage or mains_to_mains")

        def figure(mapping: dict, key: str, where: str) -> float:
            found = footprint_audit.number(mapping.get(key), f"{where}.{key} of the separation basis")
            if found <= 0:
                raise CannotRun(f"{where}.{key} of the separation basis is not over nought")
            return found

        self.low_voltage = figure(low, "creepage_mm", "mains_to_low_voltage")
        self.mains = figure(mains, "creepage_mm", "mains_to_mains")
        self.ahead = figure(mains, "creepage_ahead_of_fuse_mm", "mains_to_mains")
        pairs = mains.get("held_at_reinforced") or []
        if not isinstance(pairs, list) or any(not isinstance(pair, list) or len(pair) != 2 for pair in pairs):
            raise CannotRun("mains_to_mains.held_at_reinforced of the separation basis is not a list of net pairs")
        self.reinforced = [frozenset(map(str, pair)) for pair in pairs]
        degree = data.get("pollution_degree")
        if degree not in BRIDGED or isinstance(degree, bool):
            raise CannotRun(f"the separation basis {path} gives pollution_degree {json.dumps(degree)}, and the gap a path crosses is known for 1, 2 and 3")
        self.gap = BRIDGED[degree]

    def between(self, one: Item, other: Item, entry: Set[str]) -> float:
        """The figure asked of a path between a mains conductor and another one."""
        if not other.mains:
            return self.low_voltage
        nets = frozenset((one.net, other.net))
        if nets in self.reinforced:
            return max(self.low_voltage, self.mains)
        return self.ahead if nets & entry else self.mains


def read_yaml(path: str, what: str) -> dict:
    try:
        import yaml
        with open(path, encoding="utf-8") as handle:
            data = board_check.strict_yaml(yaml, handle.read())
    except ImportError as error:
        raise CannotRun(f"{what} is read with PyYAML, which is not installed; install the package pyyaml") from error
    except (OSError, UnicodeDecodeError, board_check.RecordForm, yaml.YAMLError) as error:
        raise CannotRun(f"{what} {path} cannot be read ({error})") from error
    if not isinstance(data, dict):
        raise CannotRun(f"{what} {path} is not a mapping of keys")
    return data


class Board:
    """The board as the solver takes it: its outline, conductors and copper, and its parts."""

    def __init__(self, board: str, project_path: str, bodies: str):
        tree = footprint_audit.read_layout(board)
        try:
            with open(project_path, encoding="utf-8") as handle:
                project = json.load(handle)
        except (OSError, ValueError) as error:
            raise CannotRun(f"the project file {project_path} cannot be read ({error})") from error
        entries = footprint_audit.read_table(bodies)
        raw = read_yaml(bodies, "the body table")["footprints"]
        surfaces = {str(name): Surface(str(name), item["surface"]) for name, item in raw.items() if "surface" in item}
        try:
            self._read(tree, project, entries, surfaces)
        except board_geometry.Unreadable as error:
            raise CannotRun(str(error)) from error

    def _read(self, tree: list, project: dict, entries, surfaces) -> None:
        general = sexpr.child(tree, "general")
        thickness = sexpr.child(general, "thickness") if general is not None else None
        if thickness is None:
            raise CannotRun("the board file does not state the board's thickness")
        self.thickness = board_geometry.number(thickness, 1, "the board's thickness")
        loops = sorted(board_geometry.edge_loops(tree), key=lambda loop: -loop.area())
        if not loops:
            raise CannotRun("the board has no outline, so its edges and slots cannot be told")
        self.outer = [not any(other is not loop and board_geometry.within(loop.points[0], other.points) for other in loops) for loop in loops]
        self.loops = [loop.points for loop in loops]
        stack = board_check.copper_layers(tree)
        table = board_geometry.net_table(tree)
        nets = {pad.net for pad in board_geometry.pads(tree)}
        nets |= {board_geometry.item_net(node, table, "copper") for node in tree[1:] if isinstance(node, list) and sexpr.head(node) in ("segment", "arc", "via", "zone")}
        self.mains = net_classes(project, nets - {""}, "Mains")
        self.entry = net_classes(project, nets - {""}, "Mains_Entry")
        if not self.mains:
            raise CannotRun("the project file puts no net of the board in the class Mains, so there is no mains copper to measure from")
        self.items: List[Item] = []
        self.pads: Dict[Tuple[str, str], int] = {}
        index: Dict[Tuple[str, str, str], int] = {}

        def item(name: str, net: str, part: str) -> int:
            key = (name, net, part)
            if key not in index:
                index[key] = len(self.items)
                self.items.append(Item(name, net, part, net in self.mains))
            return index[key]

        copper, _ = board_check.layer_items(tree, stack, board_check.copperless_holes(tree), self.mains)
        self.copper: List[Tuple[int, int, list]] = []
        self.unsized: List[str] = []
        for piece in sorted(copper, key=lambda each: each.kind == "pad"):
            owner = board_check.REPORTED_PAD.search(piece.name) if piece.kind == "pad" else None
            if owner is not None:
                number, reference = owner.group(1) or "", owner.group(2)
                conductor = item(f"{reference}.{number}", piece.net, reference)
                if piece.net:
                    self.pads[(reference, number)] = conductor
            else:
                conductor = item(piece.net or board_check.NO_NET, piece.net, "")
            if piece.unmeasured:
                self.unsized.append(f"{piece.name}: {piece.unmeasured}")
            for side, layer in enumerate(("F.Cu", "B.Cu")):
                if layer in piece.reach:
                    self.copper += [(side, conductor, polygon) for polygon in piece.shape.polygons]
        self.parts: List[Fitted] = []
        self.no_part: List[str] = []
        for part in footprint_audit.parts(tree):
            attributes = {str(value) for value in (sexpr.child(part.node, "attr") or [])[1:]}
            entry = entries.get(part.footprint)
            pads = board_geometry.footprint_pads(part.node, table)
            if entry is None and (not pads or not attributes & {"smd", "through_hole"}):
                self.no_part.append(part.reference)
                continue
            fitted = Fitted(part, pads, entry, surfaces.get(part.footprint), self.mains, len(self.parts))
            solids = [box for choice in (LEAST, MOST) for _, _, box in fitted.boxes(fitted.every(choice, choice), self.thickness, {})]
            solids += [(box[0], box[1], 0, box[2], box[3], 0) for box in (pad.box() for pad in pads)]
            fitted.extent = (min(b[0] for b in solids) - 1, min(b[1] for b in solids) - 1, max(b[3] for b in solids) + 1, max(b[4] for b in solids) + 1)
            self.parts.append(fitted)

    def near(self, source: int, target: int, limit: float) -> List[Fitted]:
        """The parts a path under `limit` between two conductors can touch."""
        def bounds(conductor: int):
            points = [point for _, owner, polygon in self.copper if owner == conductor for point in polygon]
            return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)

        one, other = bounds(source), bounds(target)
        return [part for part in self.parts if footprint_audit.rect_gap(part.extent, one) + footprint_audit.rect_gap(part.extent, other) < limit]

    def boxes(self, settings: Dict[int, Setting], parts: Optional[Sequence[Fitted]] = None) -> str:
        """The solver's command that stands every part, or those given, as `settings` says, a part it leaves out at its nominal place."""
        lines = []
        for part in self.parts if parts is None else parts:
            for metal, conductor, box in part.boxes(settings.get(part.index) or part.nominal(), self.thickness, self.pads):
                lines.append(f"{metal} {conductor} {part.index} " + " ".join(f"{value:.5f}" for value in box))
        return f"S {len(lines)}\n" + "\n".join(lines) + "\n"

    def scene(self, step: float, reach: float) -> str:
        """The solver's scene file; the plan of every lead is drawn `reach` larger all round, as far as a part can be out of place."""
        points = [point for loop in self.loops for point in loop]
        x0, y0 = (math.floor(min(p[axis] for p in points) / step - 2) * step for axis in (0, 1))
        wide, high = (math.ceil(max(p[axis] for p in points) / step + 2) - round(low / step) + 1 for axis, low in ((0, x0), (1, y0)))

        def drawn(polygon) -> str:
            return f"{len(polygon)} " + " ".join(f"{x:.5f} {y:.5f}" for x, y in polygon)

        nets = {net: number for number, net in enumerate(sorted({item.net for item in self.items}))}
        lines = [f"{step} {x0:.5f} {y0:.5f} {wide} {high} {self.thickness}", str(len(self.loops))]
        lines += [f"{0 if outer else 1} {drawn(loop)}" for outer, loop in zip(self.outer, self.loops)]
        lines += [str(len(self.items))] + [f"{int(item.mains)} {nets[item.net]}" for item in self.items]
        lines += [str(len(self.copper))] + [f"{side} {conductor} {drawn(polygon)}" for side, conductor, polygon in self.copper]
        leads = [(conductor, box) for part in self.parts for choice in (LEAST, MOST) for metal, conductor, box in
                 part.boxes(part.every(choice, choice), self.thickness, self.pads) if metal]
        lines += [str(len(leads))] + [f"{conductor} {b[0] - reach:.5f} {b[1] - reach:.5f} {b[3] + reach:.5f} {b[4] + reach:.5f}" for conductor, b in leads]
        return "\n".join(lines) + "\n"


# --- The solver and the search -----------------------------------------------------------


class Way(NamedTuple):
    """One path: its length, its corners as (x, y, height, part or below nought for the board) and the parts it crosses."""

    length: float
    points: List[Tuple[float, float, float, int]]
    crossed: Tuple[int, ...]


def build_solver(compiler: str, folder: str) -> str:
    """The solver built from its source into `folder`; its path."""
    binary = os.path.join(folder, "solver")
    try:
        built = subprocess.run([compiler, "-O2", "-o", binary, SOLVER, "-lm"], capture_output=True, text=True)
    except OSError as error:
        raise CannotRun(f"the C compiler {compiler} cannot be run ({error}); name one with --cc or the variable CC") from error
    if built.returncode:
        raise CannotRun(f"the C compiler {compiler} does not build {os.path.basename(SOLVER)}: {built.stderr[:400]}")
    return binary


class Solver:
    """One running copy of the solver, holding the board on one grid."""

    def __init__(self, binary: str, scene: str):
        self.process = subprocess.Popen([binary, scene], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.standing = ""

    def close(self) -> None:
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()
        try:
            self.process.stdin.close()
        except BrokenPipeError:
            pass

    def ways(self, boxes: str, source: int, mains: bool, limit: float, gap: float, target: int = -1, bridged: Optional[float] = None) -> Dict[int, Way]:
        """Every path under `limit` from a conductor, by the conductor it ends on, or the one to `target` alone, with the parts
        standing as `boxes` says. A gap from `bridged` up to `gap` is crossed at a toll that adds to the length."""
        try:
            if self.standing != boxes:
                self.process.stdin.write(boxes)
                self.standing = boxes
            self.process.stdin.write(f"R {source} {int(mains)} {limit:.5f} {gap} {gap if bridged is None else bridged} {target}\n")
            self.process.stdin.flush()
        except BrokenPipeError as error:
            raise CannotRun("the solver stopped before it answered") from error
        found = {}
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise CannotRun("the solver stopped before it answered")
            if line == ".\n":
                return found
            fields = line.split()
            numbers = fields[4:]
            points = [(float(numbers[i]), float(numbers[i + 1]), float(numbers[i + 2]), int(numbers[i + 3])) for i in range(0, len(numbers), 4)]
            crossed = tuple(sorted({point[3] for point in points if point[3] >= 0}))
            found[int(fields[1])] = Way(float(fields[2]), points, crossed)


class Solvers:
    """`jobs` threads, each with a solver of its own on the fine grid and one on the coarse grid."""

    def __init__(self, compiler: str, folder: str, board: "Board", reach: float, jobs: int):
        binary = build_solver(compiler, folder)
        scenes = []
        for step in (STEP, SEARCH_STEP):
            scenes.append(os.path.join(folder, f"scene-{step}.txt"))
            with open(scenes[-1], "w", encoding="utf-8") as handle:
                handle.write(board.scene(step, reach))
        self.free: "queue.Queue[Tuple[Solver, Solver]]" = queue.Queue()
        self.all = [(Solver(binary, scenes[0]), Solver(binary, scenes[1])) for _ in range(jobs)]
        for pair in self.all:
            self.free.put(pair)
        self.threads = concurrent.futures.ThreadPoolExecutor(jobs)

    def close(self) -> None:
        self.threads.shutdown()
        for pair in self.all:
            for solver in pair:
                solver.close()

    def each(self, work, questions: Sequence) -> list:
        """work(fine solver, coarse solver, question) for each question, in order."""
        def one(question):
            pair = self.free.get()
            try:
                return work(pair[0], pair[1], question)
            finally:
                self.free.put(pair)
        return list(self.threads.map(one, questions))


def corners(points: Sequence[Tuple[float, float, float, int]]) -> List[List[float]]:
    """The points of a path at which it turns, with its two ends."""
    kept = [points[0]]
    for before, here, after in zip(points, points[1:], points[2:]):
        one, two = ([b - a for a, b in zip(p[:3], q[:3])] for p, q in ((kept[-1], here), (here, after)))
        size = math.hypot(*one) * math.hypot(*two)
        if size == 0 or sum(a * b for a, b in zip(one, two)) < 0.995 * size:
            if here[:3] != kept[-1][:3]:
                kept.append(here)
    return [[round(value, 2) for value in point[:3]] for point in kept + [points[-1]]]


class Place:
    """One pair of conductors: the shortest path between them at nominal sizes and at the makers' limits."""

    def __init__(self, source: int, target: int, figure: float):
        self.source, self.target, self.figure = source, target, figure
        self.nominal: Optional[Way] = None
        self.limits: Optional[Way] = None
        self.settings: Dict[int, Setting] = {}

    def worst(self) -> Optional[Way]:
        return min((way for way in (self.nominal, self.limits) if way is not None), key=lambda way: way.length, default=None)


class Measure:
    """The search over one board: every place at the settings asked for."""

    def __init__(self, board: Board, basis: Basis, solvers: Solvers, misplaced: float):
        self.board, self.basis, self.solvers, self.misplaced = board, basis, solvers, misplaced
        self.places: Dict[Tuple[int, int], Place] = {}
        #: The places a gap of the bridging gap or more would shorten, could the parts close it.
        self.ajar: Set[Tuple[int, int]] = set()
        self.sources = [index for index, item in enumerate(board.items) if item.mains]

    def limit(self, source: int, mains: bool) -> float:
        """The largest figure asked of any path from a conductor."""
        item = self.board.items[source]
        if not mains:
            return self.basis.low_voltage
        return max([self.basis.mains, self.basis.ahead if item.net in self.board.entry else 0.0]
                   + [max(self.basis.low_voltage, self.basis.mains) for pair in self.basis.reinforced if item.net in pair])

    def sweep(self, settings: Dict[int, Setting], gap: float, margin: float, coarse: bool) -> List[Tuple[int, int, Way]]:
        """Every path no more than `margin` over its figure, from every mains conductor, less those between two mains nets
        that the parts do not shorten: those are the bare board's own."""
        found = self.ask(self.board.boxes(settings), (False, True), gap, margin, coarse)
        bare = self.bare(gap, margin, coarse)
        return [(source, target, way) for source, target, way in found if way.length < bare.get((source, target), math.inf) - STEP]

    def bare(self, gap: float, margin: float, coarse: bool) -> Dict[Tuple[int, int], float]:
        """The length of each path between two mains nets on the board with no part on it."""
        return {(source, target): way.length for source, target, way in self.ask("S 0\n", (True,), gap, margin + STEP, coarse)}

    def ask(self, boxes: str, kinds: Sequence[bool], gap: float, margin: float, coarse: bool) -> List[Tuple[int, int, Way]]:
        asked = [(source, mains) for mains in kinds for source in self.sources]
        answers = self.solvers.each(lambda fine, rough, one: (rough if coarse else fine).ways(
            boxes, one[0], one[1], self.limit(*one) + margin, gap), asked)
        found = []
        for (source, mains), ways in zip(asked, answers):
            for target, way in ways.items():
                figure = self.basis.between(self.board.items[source], self.board.items[target], self.board.entry)
                if way.length < figure + margin and (not mains or source < target):
                    found.append((source, target, way))
        return found

    def place(self, source: int, target: int) -> Place:
        key = (source, target)
        if key not in self.places:
            self.places[key] = Place(source, target, self.basis.between(self.board.items[source], self.board.items[target], self.board.entry))
        return self.places[key]

    def at_nominal(self) -> None:
        for source, target, way in self.sweep({}, self.basis.gap, MARGIN, False):
            self.place(source, target).nominal = way

    def at_limits(self) -> None:
        """The shortest path of every place at the makers' limits.

        The places to search are those near their figure in two sweeps, every
        part at its largest and at its smallest with the lowest stand-off, in
        which a gap is crossed that any two parts out of place could close.
        """
        wider = min(2.0, self.basis.gap + 2 * math.hypot(self.misplaced, self.misplaced))
        starts = [{part.index: part.every(choice, LEAST) for part in self.board.parts} for choice in (MOST, LEAST)]
        begun: Dict[Tuple[int, int], Set[int]] = {key: set(place.nominal.crossed) for key, place in self.places.items()}
        for settings in starts:
            strict = {(source, target): way.length for source, target, way in self.sweep(settings, self.basis.gap, MARGIN, True)}
            for source, target, way in self.sweep(settings, wider, MARGIN, True):
                begun.setdefault((source, target), set()).update(way.crossed)
                if way.length < strict.get((source, target), math.inf) - STEP:
                    self.ajar.add((source, target))
        for key in begun:
            self.place(*key)
        self.solvers.each(lambda fine, coarse, key: self.search(fine, coarse, self.places[key], begun[key], starts, wider), sorted(begun))
        for key, length in self.bare(self.basis.gap, MARGIN, False).items():
            place = self.places.get(key)
            if place is not None and place.limits is not None and place.limits.length >= length - STEP:
                place.limits = None

    def search(self, fine: Solver, coarse: Solver, place: Place, crossed: Set[int], starts: Sequence[Dict[int, Setting]], wider: float) -> None:
        """The shortest path of one place over the sizes and positions of the parts on it, found on the coarse grid and measured on the fine one.

        No one change shortens a path that is still barred by a gap two changes
        must close between them. Where the sweeps found such a gap, the search is
        first made with it crossed at a toll, which each change toward closing
        it brings down, and the settings that leaves are a start like the others.
        """
        one, other = self.board.items[place.source], self.board.items[place.target]
        involved = crossed | {part.index for part in self.board.parts if part.name in (one.part, other.part)}
        begin = [{}] + [{index: start[index] for index in involved} for start in starts]
        if (place.source, place.target) in self.ajar:
            begin.append(self.descend(coarse, place, involved, begin, wider))
        held = self.descend(coarse, place, involved, begin, self.basis.gap)
        near = self.board.near(place.source, place.target, place.figure + 2 * MARGIN)
        way = fine.ways(self.board.boxes(held, near), place.source, other.mains, place.figure + MARGIN, self.basis.gap, place.target).get(place.target)
        if way is not None and (place.nominal is None or way.length < place.nominal.length):
            place.limits, place.settings = way, held
        else:
            place.limits = place.nominal

    def descend(self, coarse: Solver, place: Place, involved: Set[int], begin: Sequence[Dict[int, Setting]], gap: float) -> Dict[int, Setting]:
        """The settings no single change of which shortens the path, from the best of those to begin with; gaps up to `gap` are crossed."""
        mains = self.board.items[place.target].mains
        best = place.figure + 2 * MARGIN + 2 * TOLL * (gap - self.basis.gap)
        near = self.board.near(place.source, place.target, best)
        held: Dict[int, Setting] = {}
        tried: Set[str] = set()

        def attempt(settings: Dict[int, Setting]) -> bool:
            nonlocal best, held
            boxes = self.board.boxes(settings, near)
            if boxes in tried:
                return False
            tried.add(boxes)
            way = coarse.ways(boxes, place.source, mains, best - 0.01, gap, place.target, self.basis.gap).get(place.target)
            if way is None:
                return False
            best, held = way.length, settings
            involved.update(way.crossed)
            return True

        for settings in begin:
            attempt(settings)
        better = True
        while better:
            better = False
            for index in sorted(involved):
                part = self.board.parts[index]
                for position in range(len(part.names)):
                    for choice in (LEAST, MOST):
                        now = held.get(index) or part.nominal()
                        if choice != now.sizes[position]:
                            sizes = now.sizes[:position] + (choice,) + now.sizes[position + 1:]
                            better |= attempt({**held, index: now._replace(sizes=sizes)})
                for axis in ("dx", "dy"):
                    for shift in (-self.misplaced, self.misplaced):
                        now = held.get(index) or part.nominal()
                        if shift != getattr(now, axis):
                            better |= attempt({**held, index: now._replace(**{axis: shift})})
        return held


# --- The report -------------------------------------------------------------------------


def described(measure: Measure, place: Place) -> dict:
    """One place as the report gives it."""
    board = measure.board
    one, other, way = board.items[place.source], board.items[place.target], place.worst()
    choices = ("least", "nominal", "most")
    combination = {}
    for index in way.crossed + tuple(sorted(set(place.settings) - set(way.crossed))):
        setting = place.settings.get(index)
        if setting is not None and way is place.limits:
            part = board.parts[index]
            combination[part.name] = {"sizes": {name: choices[choice] for name, choice in zip(part.names, setting.sizes)},
                                      "out_of_place_mm": [setting.dx, setting.dy]}
    return {"kind": "mains to mains" if other.mains else "mains to low voltage",
            "from": one.name, "from_net": one.net, "to": other.name, "to_net": other.net, "from_part": one.part, "to_part": other.part, "figure_mm": place.figure,
            "nominal_mm": None if place.nominal is None else round(place.nominal.length, 2),
            "limits_mm": None if place.limits is None else round(place.limits.length, 2),
            "bodies": [board.parts[index].name for index in way.crossed],
            "not_recorded": [board.parts[index].name for index in way.crossed if board.parts[index].lacks],
            "under": way.length < place.figure - board_check.ROUNDING, "at_limits": combination,
            "path": corners(way.points)}


def report_of(measure: Measure, sizes: str) -> dict:
    """What the check found, as the JSON report holds it."""
    places = []
    for place in measure.places.values():
        way = place.worst()
        if way is None or way.length >= place.figure + STEP:
            continue
        places.append((way.length, described(measure, place)))
    places = [each for _, each in sorted(places, key=lambda pair: (pair[1]["kind"], pair[0], pair[1]["from"], pair[1]["to"]))]
    crossed = {name for place in places if place["under"] for name in place["not_recorded"]}
    unjudged, unrecorded = [], []
    for part in measure.board.parts:
        if not part.lacks:
            continue
        bears = part.spans or part.name in crossed
        (unjudged if bears else unrecorded).append({"part": part.name, "footprint": part.part.footprint, "spans_the_barrier": part.spans, "lacks": part.lacks})
    under = sum(place["under"] for place in places)
    failed = under or unjudged or measure.board.unsized
    return {"result": "FAIL" if failed else "PASS", "sizes": sizes, "misplaced_mm": measure.misplaced, "grid_mm": STEP, "bridged_gap_mm": measure.basis.gap,
            "mains_to_low_voltage_mm": measure.basis.low_voltage, "mains_to_mains_mm": measure.basis.mains, "under": under,
            "parts_judged": sum(not part.lacks for part in measure.board.parts), "places": places, "unjudged": unjudged,
            "not_recorded": unrecorded, "copper_not_sized": measure.board.unsized, "holds_no_part": measure.board.no_part}


def grouped(places: Sequence[dict]) -> List[Tuple[dict, int]]:
    """The shortest place between each two parts (or nets, for copper that is no part's pad) across the same bodies, and how many others it stands for."""
    first: Dict[tuple, List[dict]] = {}
    for place in places:
        key = (place["kind"], place["under"], place["from_part"] or place["from"], place["to_part"] or place["to"], tuple(place["bodies"]))
        first.setdefault(key, []).append(place)
    return [(found[0], len(found) - 1) for found in first.values()]


def print_report(report: dict, every: bool, out) -> None:
    def length(value) -> str:
        return "none to report" if value is None else f"{value:.2f} mm"

    for place, more in [(place, 0) for place in report["places"]] if every else grouped(report["places"]):
        crossed = ", ".join(name + (" (a stand-in block)" if name in place["not_recorded"] else "") for name in place["bodies"]) or "no body"
        words = [f"nominal {length(place['nominal_mm'])}"] if report["sizes"] != "limits" else []
        words += [f"at the makers' limits {length(place['limits_mm'])}"] if report["sizes"] != "nominal" else []
        print(f"{'UNDER' if place['under'] else 'CLOSE'} | {place['kind']} | {clean(place['from'])} [{clean(place['from_net'])}] to {clean(place['to'])} "
              f"[{clean(place['to_net']) or 'no net'}] | {', '.join(words)}, asked {place['figure_mm']:g} mm | across {crossed}"
              + (f" | {more} longer between the same two" if more else ""), file=out)
    for part in report["unjudged"]:
        print(f"UNJUDGED | {part['part']} | {clean(part['footprint'])} | {' and '.join(part['lacks'])}"
              + ("; it has mains and low-voltage pads" if part["spans_the_barrier"] else "; a path under its figure crosses the block it is taken for"), file=out)
    for text in report["copper_not_sized"]:
        print(f"UNJUDGED | {clean(text)}", file=out)
    if report["not_recorded"]:
        print(f"NOT RECORDED | {', '.join(part['part'] for part in report['not_recorded'])} | the body or stand-off is not recorded; "
              "taken as blocks resting on the board, they bring no path under its figure", file=out)
    if report["holds_no_part"]:
        print(f"HOLDS NO PART | {', '.join(map(clean, report['holds_no_part']))} | not in the body table, and no pads, or marked neither "
              "surface mount nor through hole; taken as bare board", file=out)
    print(f"RESULT | {report['result']} | {report['under']} places under their figure, {len(report['unjudged'])} parts unjudged, "
          f"{len(report['not_recorded'])} more not recorded, {report['parts_judged']} parts judged from the body table", file=out)


def main(argv: Optional[List[str]] = None, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--board", required=True)
    parser.add_argument("--bodies", required=True)
    parser.add_argument("--basis", required=True)
    parser.add_argument("--project", default="", help="the project file, beside the board under its name unless given")
    parser.add_argument("--sizes", choices=("nominal", "limits", "both"), default="both")
    parser.add_argument("--misplaced", type=float, default=MISPLACED)
    parser.add_argument("--every", action="store_true", help="print every pair of conductors, not the shortest between each two parts")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        if not 0 <= args.misplaced <= 0.5:
            raise CannotRun(f"--misplaced {args.misplaced} is not a distance from 0 to 0.5 mm")
        if args.jobs < 1:
            raise CannotRun(f"--jobs {args.jobs} is not one or more")
        basis = Basis(args.basis)
        board = Board(args.board, args.project or os.path.splitext(args.board)[0] + ".kicad_pro", args.bodies)
        with tempfile.TemporaryDirectory(prefix="surface-paths-") as folder:
            solvers = Solvers(args.cc, folder, board, args.misplaced, args.jobs)
            try:
                measure = Measure(board, basis, solvers, args.misplaced)
                if args.sizes != "limits":
                    measure.at_nominal()
                if args.sizes != "nominal":
                    measure.at_limits()
            finally:
                solvers.close()
        report = report_of(measure, args.sizes)
    except CannotRun as error:
        message = clean(str(error))
        if args.format == "json":
            print(json.dumps({"result": "CANNOT RUN", "detail": message, "places": []}, indent=2), file=out)
        print(f"CANNOT RUN | {message}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, indent=2), file=out)
    else:
        print_report(report, args.every, out)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
