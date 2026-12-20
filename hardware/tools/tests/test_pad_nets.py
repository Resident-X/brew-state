#!/usr/bin/env python3
"""The pad-net comparison, on synthetic layouts and netlists: each pad's net read, and a pad that changed net, appeared or vanished found."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(TESTS)
sys.path.insert(0, TOOLS)

import pad_nets  # noqa: E402


UNIT_READS = {
    "paths": [],
    "tools": [
        "python",
    ],
}


def footprint(reference, x, pads, old_reference=False):
    """A footprint at (x, 10) whose pads are (number, net) pairs; a net of None leaves the pad on no net."""
    lines = [f'\t(footprint "test:Part"\n\t\t(layer "F.Cu")\n\t\t(at {x} 10 0)']
    if old_reference:
        lines.append(f'\t\t(fp_text reference "{reference}"\n\t\t\t(at 0 0)\n\t\t\t(layer "F.SilkS")\n\t\t)')
    else:
        lines.append(f'\t\t(property "Reference" "{reference}"\n\t\t\t(at 0 0 0)\n\t\t\t(layer "F.SilkS")\n\t\t)')
    for index, (number, net) in enumerate(pads):
        net_line = "" if net is None else f'\n\t\t\t(net "{net}")'
        lines.append(f'\t\t(pad "{number}" smd rect\n\t\t\t(at {index * 2} 0)\n\t\t\t(size 1 1)\n\t\t\t(layers "F.Cu"){net_line}\n\t\t)')
    return "\n".join(lines) + "\n\t)"


def layout(*footprints):
    return "(kicad_pcb\n\t(version 20260206)\n" + "\n".join(footprints) + "\n)\n"


def netlist(nets):
    """A KiCad S-expression netlist from {net: [(reference, pin), ...]}."""
    body = []
    for code, (name, nodes) in enumerate(nets.items(), 1):
        node_text = " ".join(f'(node (ref "{ref}") (pin "{pin}"))' for ref, pin in nodes)
        body.append(f'(net (code "{code}") (name "{name}") {node_text})')
    return '(export (version "E")\n (components)\n (nets\n  ' + "\n  ".join(body) + "))\n"


BEFORE = layout(footprint("J1", 0, [("1", "+5V"), ("2", "GND"), ("3", "KEY1")]), footprint("R10", 20, [("1", "KEY1"), ("2", None)]))


class PadNets(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def write(self, name, text):
        path = os.path.join(self.folder.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_tool(self, *argv):
        out = io.StringIO()
        status = pad_nets.run(list(argv), out)
        return status, out.getvalue()

    def test_a_moved_part_or_a_swapped_footprint_with_every_pin_on_its_net_compares_the_same(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        before = self.write("before.kicad_pcb", BEFORE)
        moved = BEFORE.replace("(at 0 10 0)", "(at 5 7 90)").replace('"test:Part"', '"test:Other"', 1)
        after = self.write("after.kicad_pcb", moved)
        status, text = self.run_tool("compare", "--before", before, "--after", after)
        self.assertEqual(status, 0, text)
        self.assertIn("RESULT | SAME | every one of 5 pads is on the net it was on", text)
        status, text = self.run_tool("compare", "--before", before, "--after", after, "--format", "json")
        found = json.loads(text)
        self.assertEqual((found["same"], found["changed"], found["added"], found["removed"]), (True, [], [], []))

    def test_a_pin_that_changed_net_or_a_pad_added_or_removed_is_named_and_fails(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        before = self.write("before.kicad_pcb", BEFORE)
        # two pins swapped: the header rotated a half turn would do this
        swapped = self.write("swapped.kicad_pcb", BEFORE.replace('(pad "1" smd rect\n\t\t\t(at 0 0)\n\t\t\t(size 1 1)\n\t\t\t(layers "F.Cu")\n\t\t\t(net "+5V")',
                                                                       '(pad "1" smd rect\n\t\t\t(at 0 0)\n\t\t\t(size 1 1)\n\t\t\t(layers "F.Cu")\n\t\t\t(net "KEY1")', 1)
                                                               .replace('(at 4 0)\n\t\t\t(size 1 1)\n\t\t\t(layers "F.Cu")\n\t\t\t(net "KEY1")',
                                                                        '(at 4 0)\n\t\t\t(size 1 1)\n\t\t\t(layers "F.Cu")\n\t\t\t(net "+5V")', 1))
        status, text = self.run_tool("compare", "--before", before, "--after", swapped)
        self.assertEqual(status, 1, text)
        self.assertIn("CHANGED | J1.1 | +5V -> KEY1", text)
        self.assertIn("CHANGED | J1.3 | KEY1 -> +5V", text)
        self.assertIn("RESULT | DIFFERENT | 2 pads changed net, 0 removed, 0 added", text)
        # a pad left on no net, and a pad with no net given a net
        unrouted = self.write("unrouted.kicad_pcb", BEFORE.replace('\n\t\t\t(net "GND")', "", 1))
        status, text = self.run_tool("compare", "--before", before, "--after", unrouted)
        self.assertEqual(status, 1)
        self.assertIn("CHANGED | J1.2 | GND -> (no net)", text)
        # a part with one pin fewer, and a part added
        fewer = self.write("fewer.kicad_pcb", layout(footprint("J1", 0, [("1", "+5V"), ("2", "GND")]), footprint("R10", 20, [("1", "KEY1"), ("2", None)]),
                                                     footprint("C9", 40, [("1", "GND")])))
        status, text = self.run_tool("compare", "--before", before, "--after", fewer, "--format", "json")
        self.assertEqual(status, 1)
        found = json.loads(text)
        self.assertEqual(found["removed"], [{"pad": "J1.3", "before": ["KEY1"]}])
        self.assertEqual(found["added"], [{"pad": "C9.1", "after": ["GND"]}])
        self.assertFalse(found["same"])

    def test_a_schematic_netlist_compares_with_a_netlist_or_a_layout_pin_for_pin(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        nets = {"+5V": [("J1", "1")], "GND": [("J1", "2")], "KEY1": [("J1", "3"), ("R10", "1")], "unconnected-(R10-Pad2)": [("R10", "2")]}
        schematic = self.write("a.net", netlist(nets))
        status, text = self.run_tool("export", "--design", schematic)
        self.assertEqual(status, 0)
        self.assertEqual([line for line in text.splitlines() if line.startswith("PAD")],
                         ["PAD | J1.1 | +5V", "PAD | J1.2 | GND", "PAD | J1.3 | KEY1", "PAD | R10.1 | KEY1", "PAD | R10.2 | unconnected-(R10-Pad2)"])
        self.assertEqual(self.run_tool("compare", "--before", schematic, "--after", self.write("b.net", netlist(nets)))[0], 0)
        moved = dict(nets, KEY1=[("J1", "3")], KEY2=[("R10", "1")])
        status, text = self.run_tool("compare", "--before", schematic, "--after", self.write("c.net", netlist(moved)))
        self.assertEqual(status, 1)
        self.assertIn("CHANGED | R10.1 | KEY1 -> KEY2", text)
        # a layout against its schematic: the net names a layout carries for a pad on no schematic net differ, and are named
        status, text = self.run_tool("compare", "--before", schematic, "--after", self.write("l.kicad_pcb", BEFORE))
        self.assertEqual(status, 1)
        self.assertIn("CHANGED | R10.2 | unconnected-(R10-Pad2) -> (no net)", text)
        self.assertEqual(text.count("CHANGED"), 1)

    def test_pads_sharing_a_number_older_reference_text_and_natural_order_are_read(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        board = layout(footprint("U2", 0, [("9", "GND"), ("9", "GND"), ("10", "A"), ("", "X")]),
                       footprint("R10", 10, [("1", "A")], old_reference=True), footprint("R9", 20, [("1", "B")]))
        status, text = self.run_tool("export", "--design", self.write("x.kicad_pcb", board), "--format", "json")
        self.assertEqual(status, 0)
        pads = json.loads(text)["pads"]
        self.assertEqual(list(pads), ["R9.1", "R10.1", "U2.9", "U2.10"])
        self.assertEqual(pads["U2.9"], ["GND"])
        # a pad number carrying two nets lists both, so a jumper pad moved to one net is still found
        split = layout(footprint("U2", 0, [("9", "GND"), ("9", "VCC")]))
        self.assertEqual(pad_nets.read_nets(self.write("y.kicad_pcb", split))["U2.9"], ("GND", "VCC"))

    def test_a_file_that_is_neither_a_layout_nor_a_netlist_or_cannot_be_read_stops_the_run(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C3: With both headers replaced, no part's courtyard overlaps either header's courtyard, and no part but the board's test points is placed on the back side; no back-side test point on a net other than ground stands within 0.5 mm, copper edge to copper edge, of a ground pad of either header, the joint the owner solders by hand. A recorded comparison of each pad's net on the board before and after the change, and of the schematic's exported netlist before and after, shows that no pin of any part changed net. Each gauge clamp D791 to D798 and key clamp D822 to D826 stands at its connector on the front side, on its pin's line with no via or other branch between the pin and the clamp, as the layout check CONN-1 requires and findings M41 and M44 place them. A recorded comparison of the board's locked critical copper before and after names every changed item and shows none unlocked or missing. Each retained plug, housing 35507-0900 mated on its header with its latch lever over the bump face, clears every neighbouring part and the mated plug of every neighbouring header, J761's at J791 and J523's at J821 included, by figures read from the maker's housing drawing, and the check and its figures are recorded in the leaf's record. Every check and record that pins the main board file's content is regenerated in the same change and passes. The main board passes its pre-order check, design rule check included, on the changed design. Out of scope: parts the change does not move.
        good = self.write("good.kicad_pcb", BEFORE)
        cases = {"missing": os.path.join(self.folder.name, "absent.kicad_pcb"),
                 "not a design": self.write("sym.kicad_sym", "(kicad_symbol_lib (version 1))\n"),
                 "broken": self.write("broken.kicad_pcb", "(kicad_pcb (footprint"),
                 "netlist without nets": self.write("empty.net", "(export (version \"E\"))\n"),
                 "footprint without reference": self.write("noref.kicad_pcb", '(kicad_pcb (footprint "x" (pad "1" smd rect)))\n')}
        for label, path in cases.items():
            with self.subTest(label):
                status, text = self.run_tool("compare", "--before", good, "--after", path)
                self.assertEqual(status, 2, text)
                self.assertTrue(text.startswith("CANNOT RUN | "), text)
                status, text = self.run_tool("compare", "--before", good, "--after", path, "--format", "json")
                self.assertEqual(status, 2)
                self.assertIn("cannot_run", json.loads(text))


if __name__ == "__main__":
    unittest.main()
