"""Footprint and pad text for the pad numbering rule's tests, with and without KiCad."""

from __future__ import annotations

import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_fixtures  # noqa: E402

def pad(number, x, y, kind="smd", layers=('"F.Cu"', '"F.Mask"', '"F.Paste"'), size=(1, 0.6)):
    return (f'(pad "{number}" {kind} rect (at {x} {y}) (size {size[0]} {size[1]}) (layers {" ".join(layers)}) '
            f'(net "/NET_{number}") (uuid {board_fixtures.uuid()}))')


def part(reference, pads, name="synth:Package", x=30.0, y=20.0, angle=0, layer="F.Cu", mpn=None):
    """A footprint with `pads`, placed at (x, y) turned to `angle` on `layer`, with an MPN field where one is given."""
    field = f'(property "MPN" "{mpn}" (at 0 0) (layer "F.Fab") (uuid {board_fixtures.uuid()})) ' if mpn else ""
    return (f'(footprint "{name}" (layer "{layer}") (uuid {board_fixtures.uuid()}) (at {x} {y} {angle}) '
            f'(property "Reference" "{reference}" (at 0 -4) (layer "F.SilkS") (uuid {board_fixtures.uuid()})) {field}'
            + " ".join(pads) + ")")
