"""The synthetic board text and the layer separation rule's helpers the separation tests are driven on."""

from __future__ import annotations

import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import sexpr  # noqa: E402
from board_spacing_fixtures import DESIGN  # noqa: E402

FOUR = '(0 "F.Cu" signal) (4 "In1.Cu" signal) (6 "In2.Cu" signal) (2 "B.Cu" signal)'


MAINS, LOW = "/M", "/LV"


def outline(width: float = 60, height: float = 40) -> str:
    return "".join(f'(gr_line (start {a}) (end {b}) (stroke (width 0.1) (type default)) (layer "Edge.Cuts"))'
                   for a, b in ((f"0 0", f"{width} 0"), (f"{width} 0", f"{width} {height}"),
                                (f"{width} {height}", f"0 {height}"), (f"0 {height}", "0 0")))


def slot(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'(gr_rect (start {x1} {y1}) (end {x2} {y2}) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts"))'


def track(net: str, x1: float, y1: float, x2: float, y2: float, layer: str, width: float = 0.25) -> str:
    return f'(segment (start {x1} {y1}) (end {x2} {y2}) (width {width}) (layer "{layer}") (net "{net}"))'


def via(net: str, x: float, y: float, layers: tuple = ("F.Cu", "B.Cu"), size: float = 0.8) -> str:
    named = " ".join(f'"{layer}"' for layer in layers)
    return f'(via (at {x} {y}) (size {size}) (drill 0.4) (layers {named}) (net "{net}"))'


def pad(number: str, kind: str, net: str, x: float, y: float, size: tuple, layers: str, extra: str = "") -> str:
    shape = "circle" if kind == "thru_hole" and size[0] == size[1] and not extra else "rect"
    drill = " (drill 0.8)" if kind == "thru_hole" else ""
    net_text = f' (net "{net}")' if net else ""
    return (f'(pad "{number}" {kind} {shape} (at {x} {y}) (size {size[0]} {size[1]}){drill} (layers {layers}){net_text}{extra})')


def part(reference: str, x: float, y: float, *pads: str) -> str:
    return (f'(footprint "lib:part" (layer "F.Cu") (at {x} {y}) (property "Reference" "{reference}" (at 0 0 0)) '
            + " ".join(pads) + ")")


def header(reference: str, net: str, x: float, y: float, layers: str, size: float = 1.6) -> str:
    """A part of two plated pads, the second on a net of its own well away, so it is a part and not a fixing."""
    return part(reference, 0, 0, pad("1", "thru_hole", net, x, y, (size, size), layers),
                pad("2", "thru_hole", "/FAR", 55, 35, (size, size), layers))


def smd(reference: str, net: str, x: float, y: float, layer: str = "F.Cu", size: tuple = (1, 1), number: str = "1") -> str:
    return part(reference, 0, 0, pad(number, "smd", net, x, y, size, f'"{layer}"'))


def zone(net: str, layer: str, box: tuple, fill: tuple = None, keepout: bool = False) -> str:
    def points(rect: tuple) -> str:
        left, top, right, bottom = rect
        return f"(pts (xy {left} {top}) (xy {right} {top}) (xy {right} {bottom}) (xy {left} {bottom}))"
    net_text = f'(net "{net}") ' if net else ""
    filled = f'(filled_polygon (layer "{layer}") {points(fill)})' if fill else ""
    kept = "(keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed) (copperpour not_allowed) (footprints allowed))" if keepout else ""
    return f'(zone {net_text}(layer "{layer}") {kept} (polygon {points(box)}) {filled})'


def board(*items: str, edge: str = None) -> list:
    return sexpr.parse_one(f"(kicad_pcb (version 20260206) (layers {FOUR}) {edge if edge is not None else outline()} {' '.join(items)})")


def found(tree: list, clearance: float = 3.0, creepage: float = 4.0, mains=(MAINS,)):
    return board_check.layer_separation(tree, set(mains), clearance, creepage)


def named(result, test: str):
    return [finding for finding in result.findings if finding.test == test]


def words(result) -> str:
    stack = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    return " ".join(violation.message for violation in board_check.layer_violations(DESIGN, result.findings, result.unmeasured, stack))
