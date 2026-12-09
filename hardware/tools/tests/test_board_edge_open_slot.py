#!/usr/bin/env python3
"""A barrier slot cut in from the board's edge is read as a slot, on synthetic layouts and on the committed boards.

The notch is drawn into the outline's own line, so the outline layer carries no
closed loop for it. What is under test is the reading of the outline that makes
it a slot, the creepage route and the slot pull-back that follow from reading
it, and the pad setting that narrows a plated pad's copper to the layers where
something connects to it. No KiCad is involved: the cases are layouts written
out by hand with their answers worked by hand.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import unittest

import yaml

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
sys.path.insert(0, TESTS)

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import sexpr  # noqa: E402
import board_layer_fixtures as fixtures  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
MAIN_BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board", "main-board.kicad_pcb")
WALL_BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "heater-wall-board", "heater-wall-board.kicad_pcb")

WIDTH, HEIGHT = 60, 40
STACK = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
EDGE_STROKE = "(stroke (width 0.1) (type default)) (layer \"Edge.Cuts\")"


UNIT_READS = {
    "paths": [
        "docs/board-design-lessons.md",
        "docs/sunbeam-em7000/controller-board-division.md",
        "hardware/README.md",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pcb",
        "hardware/sunbeam-em7000/heater-wall-board/layout-plan.md",
        "hardware/sunbeam-em7000/main-board/fabrication-notes.md",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pro",
        "hardware/sunbeam-em7000/separation-basis.yaml",
        "specs/deliverables/SOL-PRE-ORDER-CHECK-HOLDS-MAINS-APART-FROM-LOW-VOLTAGE-COPPER-ON-EVERY-LAYER.req.yaml",
    ],
    "tools": [
        "python",
    ],
}


def edge_line(a, b) -> str:
    return f"(gr_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) {EDGE_STROKE})"


def edge_arc(a, mid, b) -> str:
    return f"(gr_arc (start {a[0]} {a[1]}) (mid {mid[0]} {mid[1]}) (end {b[0]} {b[1]}) {EDGE_STROKE})"


def notch_pieces(centre: float = 30.0, width: float = 1.2, depth: float = 20.0, end: str = "square") -> list:
    """The outline of the 60 by 40 board drawn anticlockwise, with a notch cut in from the top edge (y = 0) down to `depth`."""
    left, right = centre - width / 2, centre + width / 2
    pieces = [("line", (0, 0), (left, 0)), ("line", (left, 0), (left, depth))]
    if end == "round":
        pieces.append(("arc", (left, depth), (centre, depth + width / 2), (right, depth)))
    else:
        pieces.append(("line", (left, depth), (right, depth)))
    pieces += [("line", (right, depth), (right, 0)), ("line", (right, 0), (WIDTH, 0)), ("line", (WIDTH, 0), (WIDTH, HEIGHT)),
               ("line", (WIDTH, HEIGHT), (0, HEIGHT)), ("line", (0, HEIGHT), (0, 0))]
    return pieces


def drawn(pieces: list, reverse: bool = False, turn=lambda point: point) -> str:
    """Pieces of the outline as the layout writes them, in the order given or in the opposite drawing direction."""
    if reverse:
        pieces = [(piece[0],) + tuple(reversed(piece[1:])) for piece in reversed(pieces)]
    text = ""
    for piece in pieces:
        points = [turn(point) for point in piece[1:]]
        text += edge_line(*points) if piece[0] == "line" else edge_arc(*points)
    return text


def read(path: str) -> list:
    with open(path, encoding="utf-8") as handle:
        return sexpr.parse_one(handle.read())


def tree_of(edge: str, *items: str) -> list:
    return fixtures.board(*items, edge=edge)


def notched(*items: str, reverse: bool = False, **notch) -> list:
    return tree_of(drawn(notch_pieces(**notch), reverse), *items)


def closed_slot(*items: str, left: float = 29.4, top: float = 5.0, right: float = 30.6, bottom: float = 20.0) -> list:
    return tree_of(fixtures.outline(WIDTH, HEIGHT) + fixtures.slot(left, top, right, bottom), *items)


def found(tree: list, clearance: float = 2.0, creepage: float = 40.0):
    return board_check.layer_separation(tree, {fixtures.MAINS}, clearance, creepage)


def named(result, test: str) -> list:
    return [finding for finding in result.findings if finding.test == test]


def text_of(result) -> str:
    return fixtures.words(result)


class TheCreepageRouteGoesRoundTheClosedEndOfAnEdgeOpenSlot(unittest.TestCase):
    # Two square pads 3.0 mm apart across a notch 1.2 mm wide that runs 20 mm in from the top edge; the pair stands 2.0 mm
    # from the edge, so a way through the mouth would be 2 * hypot(0.9, 1.5) + 1.2 = 4.70 mm and the way round the end is far longer.
    PAIR = (fixtures.smd("R1", fixtures.MAINS, 28, 2, "F.Cu", (1, 1)), fixtures.smd("U1", fixtures.LOW, 32, 2, "B.Cu", (1, 1)))
    ROUND = 2 * math.hypot(0.9, 17.5) + 1.2

    def test_the_route_is_the_length_round_the_closed_end_and_never_through_the_mouth_in_either_drawing_direction(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C1: On a synthetic board with a slot drawn from the board edge inward and two items on different layers either side of it, the creepage route length between them is the length of the shortest path round the slot's closed end, not the straight-line length, and the same pair with the slot absent keeps its straight-line length. The test draws the edge-open slot with its outline in either direction and fails if the route passes through the opening at the edge. Out of scope is the rule's threshold.
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                result = found(notched(*self.PAIR, reverse=reverse))
                (finding,) = named(result, "creepage")
                self.assertAlmostEqual(finding.measured, self.ROUND, places=4)
                self.assertEqual(finding.rounds, 1)
                self.assertGreater(finding.measured, 2 * math.hypot(0.9, 1.5) + 1.2 + 30)
                self.assertIn(f"{finding.measured:.3f} mm", text_of(result))
                self.assertIn("round 1 slot", text_of(result))

    def test_a_notch_with_a_round_end_is_gone_round_at_its_arc_and_the_same_pair_with_the_slot_absent_keeps_its_straight_length(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C1: On a synthetic board with a slot drawn from the board edge inward and two items on different layers either side of it, the creepage route length between them is the length of the shortest path round the slot's closed end, not the straight-line length, and the same pair with the slot absent keeps its straight-line length. The test draws the edge-open slot with its outline in either direction and fails if the route passes through the opening at the edge. Out of scope is the rule's threshold.
        result = found(notched(*self.PAIR, end="round"))
        (finding,) = named(result, "creepage")
        self.assertGreater(finding.measured, self.ROUND)
        self.assertLess(finding.measured, self.ROUND + 1.5)
        bare = found(fixtures.board(*self.PAIR))
        (straight,) = named(bare, "creepage")
        self.assertAlmostEqual(straight.measured, 3.0, places=6)
        self.assertEqual(straight.rounds, 0)

    def test_the_route_is_the_same_for_the_notch_cut_in_from_each_of_the_four_edges(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C1: On a synthetic board with a slot drawn from the board edge inward and two items on different layers either side of it, the creepage route length between them is the length of the shortest path round the slot's closed end, not the straight-line length, and the same pair with the slot absent keeps its straight-line length. The test draws the edge-open slot with its outline in either direction and fails if the route passes through the opening at the edge. Out of scope is the rule's threshold.
        turns = {"top": lambda p: p, "bottom": lambda p: (p[0], HEIGHT - p[1]), "left": lambda p: (p[1], p[0]),
                 "right": lambda p: (WIDTH - p[1], p[0])}
        for edge, turn in turns.items():
            for reverse in (False, True):
                with self.subTest(edge=edge, reverse=reverse):
                    items = [fixtures.smd("R1", fixtures.MAINS, *turn((28, 2)), "F.Cu", (1, 1)),
                             fixtures.smd("U1", fixtures.LOW, *turn((32, 2)), "B.Cu", (1, 1))]
                    tree = tree_of(drawn(notch_pieces(), reverse, turn), *items)
                    (finding,) = named(found(tree), "creepage")
                    self.assertAlmostEqual(finding.measured, self.ROUND, places=4)


class ThePullBackHoldsAnEdgeOpenSlotAsItHoldsAClosedOne(unittest.TestCase):
    WALL = 29.4 - 1.5 - 0.125

    def judged(self, tree_for, x: float):
        return board_check.layer_separation(tree_for(fixtures.track(fixtures.LOW, x, 8, x, 13, "In1.Cu")), {fixtures.MAINS}, 2.0, 4.0)

    def test_an_inner_item_nearer_the_wall_than_the_distance_fails_naming_the_slot_and_the_distance_and_at_the_distance_passes(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C2: On a synthetic board with an edge-open slot and a copper item on an inner layer nearer its wall than the rule's pull-back distance, the slot pull-back rule fails the item naming the slot and the distance, the same item at the pull-back distance or more passes, and the same layout on a closed slot gives the same verdicts. Out of scope is the pull-back distance itself.
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                near = self.judged(lambda *items: notched(*items, reverse=reverse), self.WALL + 0.05)
                (finding,) = named(near, "pull-back")
                self.assertAlmostEqual(finding.measured, 1.5 - 0.05, places=3)
                text = text_of(near)
                for word in ("pull-back", "the cut-out at (30.00, 10.00) mm, 1.20 by 20.00 mm", "1.5 mm", "1.450 mm"):
                    self.assertIn(word, text)
                self.assertEqual(self.judged(lambda *items: notched(*items, reverse=reverse), self.WALL).findings, [])
                self.assertEqual(self.judged(lambda *items: notched(*items, reverse=reverse), self.WALL - 0.5).findings, [])

    def test_the_same_layout_on_a_closed_slot_gives_the_same_distance_and_the_same_verdicts(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C2: On a synthetic board with an edge-open slot and a copper item on an inner layer nearer its wall than the rule's pull-back distance, the slot pull-back rule fails the item naming the slot and the distance, the same item at the pull-back distance or more passes, and the same layout on a closed slot gives the same verdicts. Out of scope is the pull-back distance itself.
        for x in (self.WALL + 0.3, self.WALL + 0.05, self.WALL, self.WALL - 0.5):
            with self.subTest(x=x):
                edge_open = named(self.judged(notched, x), "pull-back")
                closed = named(self.judged(closed_slot, x), "pull-back")
                self.assertEqual(len(edge_open), len(closed))
                for one, other in zip(edge_open, closed):
                    self.assertAlmostEqual(one.measured, other.measured, places=6)

    def test_the_violation_line_names_the_slot_the_item_and_the_figure(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C2: On a synthetic board with an edge-open slot and a copper item on an inner layer nearer its wall than the rule's pull-back distance, the slot pull-back rule fails the item naming the slot and the distance, the same item at the pull-back distance or more passes, and the same layout on a closed slot gives the same verdicts. Out of scope is the pull-back distance itself.
        result = self.judged(notched, self.WALL + 0.05)
        (violation,) = board_check.layer_violations(fixtures.DESIGN, result.findings, result.unmeasured, STACK)
        line = violation.line()
        self.assertTrue(line.startswith("VIOLATION | "))
        for word in ("pull-back from the cut-out at (30.00, 10.00) mm, 1.20 by 20.00 mm", "Track [/LV] on In1.Cu", "1.5 mm"):
            self.assertIn(word, line)


class ThePathsAndFiguresThatCrossNoEdgeOpenSlotAreUnchanged(unittest.TestCase):
    def test_a_closed_slot_gives_the_figure_it_gave_with_a_notch_elsewhere_on_the_board(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C3: Over the existing slot tests of the check, every figure is unchanged after the change, and a pair of items with no slot between them keeps its straight-line length. Out of scope are the committed boards' records, which the other criteria of this item hold.
        pair = (fixtures.smd("R1", fixtures.MAINS, 40, 10, "F.Cu", (1, 4)), fixtures.smd("U1", fixtures.LOW, 44.5, 10, "B.Cu", (1, 4)))
        slot = fixtures.slot(41.5, 7.5, 42.5, 12.5)
        wanted = math.hypot(1, 0.5) + 1.0 + math.hypot(1.5, 0.5)
        alone = found(tree_of(fixtures.outline(WIDTH, HEIGHT) + slot, *pair), creepage=4.0)
        (finding,) = named(alone, "creepage")
        self.assertAlmostEqual(finding.measured, wanted, places=4)
        pieces = notch_pieces(centre=10.0)
        with_notch = found(tree_of(drawn(pieces) + slot, *pair), creepage=4.0)
        (again,) = named(with_notch, "creepage")
        self.assertAlmostEqual(again.measured, finding.measured, places=9)
        self.assertEqual(again.rounds, finding.rounds)

    def test_a_pair_with_no_slot_between_them_keeps_its_straight_length_beside_a_notch(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C3: Over the existing slot tests of the check, every figure is unchanged after the change, and a pair of items with no slot between them keeps its straight-line length. Out of scope are the committed boards' records, which the other criteria of this item hold.
        pair = (fixtures.smd("R1", fixtures.MAINS, 40, 10, "F.Cu", (1, 1)), fixtures.smd("U1", fixtures.LOW, 43, 10, "B.Cu", (1, 1)))
        (finding,) = named(found(notched(*pair)), "creepage")
        self.assertAlmostEqual(finding.measured, 2.0, places=6)
        self.assertEqual(finding.rounds, 0)
        same_side = (fixtures.smd("R1", fixtures.MAINS, 20, 10, "F.Cu", (1, 1)), fixtures.smd("U1", fixtures.LOW, 24, 10, "B.Cu", (1, 1)))
        (side,) = named(found(notched(*same_side)), "creepage")
        self.assertAlmostEqual(side.measured, 3.0, places=6)


class OnlyAParallelWalledNotchOrAClosedCutOutIsASlot(unittest.TestCase):
    def slots_of(self, edge: str) -> list:
        return board_geometry.barrier_slots(tree_of(edge))

    def test_a_narrow_notch_is_a_slot_with_its_width_and_closed_end_as_drawn_in_either_direction(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        for reverse in (False, True):
            for end, closed_end in (("square", 20.0), ("round", 20.6)):
                with self.subTest(reverse=reverse, end=end):
                    (slot,) = self.slots_of(drawn(notch_pieces(end=end), reverse))
                    left, top, right, bottom = slot.bounds
                    self.assertAlmostEqual(right - left, 1.2, places=3)
                    self.assertAlmostEqual(left, 29.4, places=3)
                    self.assertAlmostEqual(top, 0.0, places=6)
                    self.assertAlmostEqual(bottom, closed_end, places=2)

    def test_a_closed_cut_out_is_a_slot_and_a_round_hole_is_not(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        edge = fixtures.outline(WIDTH, HEIGHT)
        (cut,) = self.slots_of(edge + fixtures.slot(10, 10, 11, 20))
        self.assertAlmostEqual(cut.area(), 10.0)
        hole = f'(gr_circle (center 20 20) (end 20.6 20) {EDGE_STROKE})'
        self.assertEqual(self.slots_of(edge + hole), [])

    def test_a_recess_of_the_outlines_own_shape_is_not_a_slot(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        recesses = {
            "an L-shaped corner": [(0, 0), (30, 0), (30, 20), (60, 20), (60, 40), (0, 40)],
            "a stepped edge": [(0, 0), (30, 0), (30, 3), (60, 3), (60, 40), (0, 40)],
            "a wide cut": [(0, 0), (20, 0), (20, 15), (26, 15), (26, 0), (60, 0), (60, 40), (0, 40)],
            "a cut just over the width bound": [(0, 0), (20, 0), (20, 15), (23.1, 15), (23.1, 0), (60, 0), (60, 40), (0, 40)],
            "a wedge": [(0, 0), (20, 0), (20.8, 15), (21.6, 0), (60, 0), (60, 40), (0, 40)],
            "a notch that widens inward": [(0, 0), (20, 0), (20.2, 15), (22.4, 15), (22.6, 0), (60, 0), (60, 40), (0, 40)],
            "a tab standing out of the edge": [(0, 0), (20, 0), (20, -10), (21, -10), (21, 0), (60, 0), (60, 40), (0, 40)],
            "a notch cut across a corner": [(0, 0), (20, 0), (20, 10), (0, 10), (0, 40), (60, 40), (60, 0)],
        }
        for label, points in recesses.items():
            for reverse in (False, True):
                with self.subTest(recess=label, reverse=reverse):
                    ring = list(reversed(points)) if reverse else points
                    edge = "".join(edge_line(a, b) for a, b in zip(ring, ring[1:] + ring[:1]))
                    self.assertEqual(self.slots_of(edge), [])

    def test_the_width_bound_separates_a_notch_from_a_wide_cut(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        bound = board_geometry.NOTCH_MAX_WIDTH_MM
        self.assertEqual(len(self.slots_of(drawn(notch_pieces(width=bound - 0.01)))), 1)
        self.assertEqual(self.slots_of(drawn(notch_pieces(width=bound + 0.01))), [])

    def test_a_notch_and_a_closed_cut_out_are_read_together_beside_a_round_hole(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        hole = f'(gr_circle (center 45 25) (end 45.6 25) {EDGE_STROKE})'
        slots = self.slots_of(drawn(notch_pieces()) + fixtures.slot(10, 10, 11, 20) + hole)
        self.assertEqual(sorted(round(slot.bounds[0]) for slot in slots), [10, 29])

    def test_the_committed_main_board_reads_the_link_slot_as_drawn(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        slots = board_geometry.barrier_slots(read(MAIN_BOARD))
        (link,) = [slot for slot in slots if slot.bounds[0] <= 1.0001 and slot.bounds[2] > 30]
        left, top, right, bottom = link.bounds
        self.assertAlmostEqual(left, 1.0, places=3)
        self.assertAlmostEqual(right, 38.3, places=2)
        self.assertAlmostEqual(top, 101.5, places=3)
        self.assertAlmostEqual(bottom, 102.7, places=3)
        self.assertAlmostEqual(bottom - top, 1.2, places=3)

    def test_the_committed_wall_board_reads_its_two_notches_as_drawn(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        slots = board_geometry.barrier_slots(read(WALL_BOARD))
        self.assertEqual(len(slots), 2)
        for slot, (top, bottom) in zip(sorted(slots, key=lambda s: s.bounds[1]), ((49.44, 50.94), (65.46, 66.96))):
            left, found_top, right, found_bottom = slot.bounds
            self.assertAlmostEqual(left, 51.0, places=3)
            self.assertAlmostEqual(right, 65.0, places=3)
            self.assertAlmostEqual(found_top, top, places=3)
            self.assertAlmostEqual(found_bottom, bottom, places=3)

def polygon_edge(points: list, reverse: bool = False) -> str:
    ring = list(reversed(points)) if reverse else points
    return "".join(edge_line(a, b) for a, b in zip(ring, ring[1:] + ring[:1]))


def cut_in(*inside: tuple, left: float = 20.0) -> list:
    """The 60 by 40 outline, drawn from the top left, with the given points drawn between (left, 0) and the point the edge comes back to."""
    return [(0, 0), (left, 0)] + list(inside) + [(60, 0), (60, 40), (0, 40)]


class TheWidthBoundIsTheGapBetweenTheWallsAndTheMouthMayWiden(unittest.TestCase):
    def read(self, points: list) -> list:
        counts = []
        for reverse in (False, True):
            counts.append(len(board_geometry.barrier_slots(tree_of(polygon_edge(points, reverse)))))
        self.assertEqual(counts[0], counts[1], "the drawing direction changed the reading")
        return counts[0]

    def test_a_shallow_recess_of_the_outlines_own_shape_is_not_a_slot_whatever_its_width_or_depth(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        for label, points in {
            "30 mm wide and 2 mm deep": cut_in((20, 2), (50, 2), (50, 0), left=20),
            "4 mm wide and 2.9 mm deep": cut_in((20, 2.9), (24, 2.9), (24, 0), left=20),
            "2.9 mm wide and 0.5 mm deep": cut_in((20, 0.5), (22.9, 0.5), (22.9, 0), left=20),
            "1.2 mm wide and just under twice as deep": cut_in((20, 2.3), (21.2, 2.3), (21.2, 0), left=20),
        }.items():
            with self.subTest(recess=label):
                self.assertEqual(self.read(points), 0)

    def test_a_notch_at_least_twice_as_deep_as_it_is_wide_is_a_slot_just_inside_the_rule(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        # Literal depths, so that a change to the rule's ratio is noticed: 1.2 mm wide is a slot from 2.4 mm deep.
        self.assertEqual(self.read(cut_in((20, 2.4), (21.2, 2.4), (21.2, 0))), 1)
        self.assertEqual(self.read(cut_in((20, 3.0), (21.2, 3.0), (21.2, 0))), 1)
        self.assertEqual(self.read(cut_in((20, 2.3), (21.2, 2.3), (21.2, 0))), 0)
        self.assertEqual(self.read(cut_in((20, 5.8), (22.9, 5.8), (22.9, 0))), 1)
        self.assertEqual(self.read(cut_in((20, 5.7), (22.9, 5.7), (22.9, 0))), 0)

    def test_a_widened_mouth_reaching_1_4_mm_in_is_a_slot_and_one_reaching_1_7_mm_in_is_not(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.

        def flared(depth: float) -> list:
            return cut_in((20, depth), (20, 8), (21, 8), (21, depth), (21.5, 0), left=19.5)
        for depth in (1.2, 1.4):
            with self.subTest(mouth_depth=depth):
                self.assertEqual(self.read(flared(depth)), 1)
        for depth in (1.7, 1.9):
            with self.subTest(mouth_depth=depth):
                self.assertEqual(self.read(flared(depth)), 0)

    def test_a_notch_with_a_chamfered_or_flared_mouth_is_a_slot_while_its_walls_are_straight_beyond_the_mouth_zone(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        chamfered = cut_in((20, 0.5), (20, 8), (21, 8), (21, 0.5), (21.5, 0), left=19.5)
        self.assertEqual(self.read(chamfered), 1)
        (slot,) = board_geometry.barrier_slots(tree_of(polygon_edge(chamfered)))
        self.assertAlmostEqual(slot.bounds[2] - slot.bounds[0], 2.0, places=3)
        flared = cut_in((20, 1.0), (20, 8), (21, 8), (21, 1.0), (22.0, 0), left=19.0)
        self.assertEqual(self.read(flared), 1)
        in_path = fixtures.smd("R1", fixtures.MAINS, 20.5, 14, "F.Cu", (1, 1))
        self.assertEqual(len(named(found(tree_of(polygon_edge(chamfered), in_path)), "pull-back")), 0)

    def test_a_widening_that_runs_past_the_mouth_zone_or_flares_too_wide_is_not_a_slot(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        self.assertEqual(self.read(cut_in((20, 4), (20, 12), (21, 12), (21, 4), (22.2, 0), left=18.8)), 0)
        self.assertEqual(self.read(cut_in((20, 1.4), (20, 8), (21, 8), (21, 1.4), (24.5, 0), left=16.5)), 0)

    def test_a_notch_whose_walls_bulge_between_the_mouth_and_the_end_is_not_parallel_walled(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        bulged = cut_in((20, 9), (18.5, 10), (20, 11), (20, 20), (21.2, 20), (21.2, 11), (22.7, 10), (21.2, 9), (21.2, 0))
        self.assertEqual(self.read(bulged), 0)
        thin = cut_in((20, 9.52), (19.9, 9.55), (20, 9.58), (20, 20), (21.2, 20), (21.2, 0))
        self.assertEqual(self.read(thin), 0)

    def test_a_run_whose_edge_does_not_go_on_the_same_way_beyond_it_is_not_a_notch(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C4: On a synthetic board whose outline carries a parallel-walled notch cut in from an edge, a closed cut-out inside the outline and a recess of the outline's own shape that is not a parallel-walled notch, the check reads the notch and the closed cut-out as barrier slots and does not read the recess or a round hole as one, the notch drawn in either direction; and on the committed main controller board the check reads SL_LINK, and on the committed heater wall board its two notches, as slots whose width and closed-end position match the drawing. Out of scope is the junction of two arms of a slot.
        self.assertEqual(self.read([(0, 0), (20, 0), (20, 8), (21.2, 8), (21.2, 0), (21.2, -10), (60, -10), (60, 40), (0, 40)]), 0)


class APadMarkedToRemoveItsUnusedLayersIsJudgedOnTheLayersItIsConnectedOn(unittest.TestCase):
    #: A plated pad 1.6 mm across 1.1 mm from the wall of the notch, on a net of its own.
    X, Y = 27.5, 10.0
    MARKED = "(remove_unused_layers yes) (keep_end_layers yes)"
    UNMARKED = "(remove_unused_layers no)"

    def pad_at(self, extra: str, net: str = fixtures.LOW) -> str:
        return fixtures.part("J1", 0, 0, fixtures.pad("1", "thru_hole", net, self.X, self.Y, (1.6, 1.6), '"*.Cu" "*.Mask"', extra),
                             fixtures.pad("2", "thru_hole", "/FAR", 55, 35, (1.6, 1.6), '"*.Cu" "*.Mask"'))

    def judged(self, extra: str, *connections: str, net: str = fixtures.LOW):
        return found(notched(self.pad_at(extra, net), *connections), creepage=4.0)

    def test_a_marked_pad_nothing_connects_to_on_an_inner_layer_passes_and_an_unmarked_one_fails_on_every_layer(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        self.assertEqual(self.judged(self.MARKED).findings, [])
        for extra in (self.UNMARKED, ""):
            with self.subTest(extra=extra):
                result = self.judged(extra)
                (finding,) = named(result, "pull-back")
                self.assertAlmostEqual(finding.measured, 29.4 - (self.X + 0.8), places=3)
                self.assertIn("copper on every copper layer", text_of(result))

    def test_a_marked_pad_with_a_track_a_via_or_a_same_net_pour_on_an_inner_layer_fails_naming_that_layer_and_no_other(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        connections = {
            "a track on In1": (fixtures.track(fixtures.LOW, self.X, self.Y, 15, self.Y, "In1.Cu"), "In1.Cu", "In2.Cu"),
            "a track on In2": (fixtures.track(fixtures.LOW, self.X, self.Y, 15, self.Y, "In2.Cu"), "In2.Cu", "In1.Cu"),
            "a via between the surface and In1": (fixtures.via(fixtures.LOW, self.X - 0.3, self.Y, ("F.Cu", "In1.Cu")), "In1.Cu", "In2.Cu"),
            "a pour on In2": (fixtures.zone(fixtures.LOW, "In2.Cu", (10, 5, 40, 15), (10, 5, 27.6, 15)), "In2.Cu", "In1.Cu"),
        }
        for label, (item, wanted, other) in connections.items():
            with self.subTest(connection=label):
                result = self.judged(self.MARKED, item)
                pulled = [finding for finding in named(result, "pull-back") if finding.other.name.startswith("PTH pad 1")]
                self.assertEqual(len(pulled), 1)
                self.assertIn(wanted, pulled[0].other.reach)
                self.assertNotIn(other, pulled[0].other.reach)
                self.assertIn(f"copper on F.Cu, {wanted}, B.Cu" if wanted == "In1.Cu" else f"copper on F.Cu, {wanted}, B.Cu", text_of(result))

    def test_a_connection_that_does_not_reach_the_pad_or_is_of_another_net_leaves_it_passing(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        for label, item in {
            "a track of the net short of the pad": fixtures.track(fixtures.LOW, 15, self.Y, 20, self.Y, "In1.Cu"),
            "a track of another net on the pad": fixtures.track("/OTHER", self.X, self.Y, 15, self.Y, "In1.Cu"),
            "a pour of the net on another layer's fill short of the pad": fixtures.zone(fixtures.LOW, "In2.Cu", (10, 5, 40, 15), (10, 5, 20, 15)),
            "a via of the net short of the pad": fixtures.via(fixtures.LOW, 20, self.Y, ("F.Cu", "In1.Cu")),
        }.items():
            with self.subTest(connection=label):
                result = self.judged(self.MARKED, item)
                self.assertEqual([finding for finding in named(result, "pull-back") if finding.other.name.startswith("PTH")], [])

    def test_a_marked_pad_connected_on_an_inner_layer_but_the_distance_from_the_wall_passes(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        track = fixtures.track(fixtures.LOW, 15, self.Y, 20, self.Y, "In1.Cu")
        far = fixtures.part("J1", 0, 0, fixtures.pad("1", "thru_hole", fixtures.LOW, 20, self.Y, (1.6, 1.6), '"*.Cu" "*.Mask"', self.MARKED),
                            fixtures.pad("2", "thru_hole", "/FAR", 55, 35, (1.6, 1.6), '"*.Cu" "*.Mask"'))
        self.assertEqual(found(notched(far, track), creepage=4.0).findings, [])

    def test_the_setting_is_read_from_the_pad_and_a_pad_without_it_is_not_marked(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        for extra, marked, ends in ((self.MARKED, True, True), ("(remove_unused_layers yes)", True, False),
                                    (self.UNMARKED, False, False), ("", False, False), ("(keep_end_layers yes)", False, True)):
            with self.subTest(extra=extra):
                (pad,) = [p for p in board_geometry.pads(notched(self.pad_at(extra))) if p.number == "1"]
                self.assertEqual((pad.removes_unused, pad.keeps_ends), (marked, ends))

    def test_a_marked_pad_with_no_kept_end_layers_keeps_copper_only_where_a_connection_touches(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        tree = notched(self.pad_at("(remove_unused_layers yes)"), fixtures.track(fixtures.LOW, self.X, self.Y, 15, self.Y, "B.Cu"))
        items, _ = board_check.layer_items(tree, STACK, [], set())
        (item,) = [i for i in items if i.name.startswith("PTH pad 1")]
        self.assertEqual(item.reach, ("B.Cu",))


    def test_a_marked_pad_is_connected_by_an_arc_on_an_inner_layer_and_only_within_a_micron_of_its_copper(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C5: On a synthetic board with an edge-open slot and a through-hole pad nearer its wall than the pull-back distance, a pad marked to remove its unused inner-layer copper is judged on the inner layers where a track, a via or a pour of its net connects and on no other, so it passes when nothing connects on a layer within the distance; the same pad with a track, a via or a same-net pour connecting on an inner layer within the distance fails the pull-back naming that layer; and a pad not so marked is judged on every layer as before. Out of scope is the pull-back distance.
        arc = f'(arc (start {self.X} {self.Y}) (mid 22 9) (end 18 10) (width 0.25) (layer "In1.Cu") (net "{fixtures.LOW}"))'
        result = self.judged(self.MARKED, arc)
        (pulled,) = [f for f in named(result, "pull-back") if f.other.name.startswith("PTH pad 1")]
        self.assertIn("In1.Cu", pulled.other.reach)
        left = self.X - 0.8
        for end, connected in ((left - 0.125 - 0.5, False), (left - 0.125 - 0.0005, True), (left - 0.125 - 0.02, False)):
            with self.subTest(end=end):
                result = self.judged(self.MARKED, fixtures.track(fixtures.LOW, 15, self.Y, end, self.Y, "In1.Cu"))
                pulls = [f for f in named(result, "pull-back") if f.other.name.startswith("PTH pad 1")]
                self.assertEqual(len(pulls), 1 if connected else 0)


MAIN_FOLDER = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
#: The pads of the main board whose unused inner-layer rings the owner decided to remove: (reference, number) and how many such pads there are.
UNUSED_RINGS = {("K201", "13"): 2, ("K201", "14"): 2, ("J102", "1"): 2}


def mains_nets() -> set:
    with open(os.path.join(MAIN_FOLDER, "main-board.kicad_pro"), encoding="utf-8") as handle:
        patterns = json.load(handle)["net_settings"]["netclass_patterns"]
    return {entry["pattern"] for entry in patterns if entry["netclass"] == "Mains"}


class TheCommittedMainBoardCarriesNoCopperOnTheUnusedInnerRings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = read(os.path.join(MAIN_FOLDER, "main-board.kicad_pcb"))
        cls.pads = board_geometry.pads(cls.tree)

    def test_exactly_the_six_pads_are_marked_to_remove_their_unused_layers_and_keep_their_outer_layers(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C6: On the committed main controller board the through-hole pads K201 13, K201 14 and J102 1 carry no copper on any inner layer, every other pad and every track, via and zone of the board is unchanged, the locked mains copper comparison gives the same result before and after, the layout tool's design rule check of the board reports the same number of violations and of unconnected items as before the edit, the cross-layer rule reports no pull-back finding, and the whole pre-order run of the main board's design passes. Out of scope is any other change to the board and the locked entry zones.
        marked = [(pad.reference, pad.number) for pad in self.pads if pad.removes_unused]
        self.assertEqual(sorted(marked), sorted(key for key, count in UNUSED_RINGS.items() for _ in range(count)))
        for pad in self.pads:
            if pad.removes_unused:
                self.assertTrue(pad.keeps_ends, pad.name())

    def test_the_six_pads_hold_copper_on_the_outer_layers_only_and_every_other_plated_pad_on_every_layer(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C6: On the committed main controller board the through-hole pads K201 13, K201 14 and J102 1 carry no copper on any inner layer, every other pad and every track, via and zone of the board is unchanged, the locked mains copper comparison gives the same result before and after, the layout tool's design rule check of the board reports the same number of violations and of unconnected items as before the edit, the cross-layer rule reports no pull-back finding, and the whole pre-order run of the main board's design passes. Out of scope is any other change to the board and the locked entry zones.
        stack = board_check.copper_layers(self.tree)
        self.assertGreater(len(stack), 2)
        items, _ = board_check.layer_items(self.tree, stack, board_check.hole_footprints(self.tree), mains_nets())
        pads = [item for item in items if item.kind == "pad" and item.name.startswith("PTH")]
        unused = [item for item in pads if any(item.name == f"PTH pad {number} [{item.net}] of {reference}"
                                                for reference, number in UNUSED_RINGS)]
        self.assertEqual(len(unused), 6)
        for item in unused:
            self.assertEqual(item.reach, (stack[0], stack[-1]), item.name)
        for item in pads:
            if item not in unused:
                self.assertEqual(set(item.reach), set(stack), item.name)

    def test_the_cross_layer_rule_reports_no_pull_back_with_the_link_slot_read_as_a_slot(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C6: On the committed main controller board the through-hole pads K201 13, K201 14 and J102 1 carry no copper on any inner layer, every other pad and every track, via and zone of the board is unchanged, the locked mains copper comparison gives the same result before and after, the layout tool's design rule check of the board reports the same number of violations and of unconnected items as before the edit, the cross-layer rule reports no pull-back finding, and the whole pre-order run of the main board's design passes. Out of scope is any other change to the board and the locked entry zones.
        with open(os.path.join(REPO, "hardware", "sunbeam-em7000", "separation-basis.yaml"), encoding="utf-8") as handle:
            record = yaml.safe_load(handle)["mains_to_low_voltage"]
        result = board_check.layer_separation(self.tree, mains_nets(), record["clearance_mm"], record["creepage_mm"])
        self.assertEqual(named(result, "pull-back"), [])
        self.assertTrue(any(slot.bounds[0] <= 1.0001 and slot.bounds[2] > 37 for slot in board_geometry.barrier_slots(self.tree)))

    def test_the_same_board_with_the_rings_put_back_fails_the_pull_back_on_all_six_pads(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C6: On the committed main controller board the through-hole pads K201 13, K201 14 and J102 1 carry no copper on any inner layer, every other pad and every track, via and zone of the board is unchanged, the locked mains copper comparison gives the same result before and after, the layout tool's design rule check of the board reports the same number of violations and of unconnected items as before the edit, the cross-layer rule reports no pull-back finding, and the whole pre-order run of the main board's design passes. Out of scope is any other change to the board and the locked entry zones.
        with open(os.path.join(MAIN_FOLDER, "main-board.kicad_pcb"), encoding="utf-8") as handle:
            text = handle.read()
        restored = text.replace("(remove_unused_layers yes)", "(remove_unused_layers no)")
        self.assertNotEqual(restored, text)
        with open(os.path.join(REPO, "hardware", "sunbeam-em7000", "separation-basis.yaml"), encoding="utf-8") as handle:
            record = yaml.safe_load(handle)["mains_to_low_voltage"]
        result = board_check.layer_separation(sexpr.parse_one(restored), mains_nets(), record["clearance_mm"], record["creepage_mm"])
        pulled = named(result, "pull-back")
        self.assertEqual(len(pulled), 6)
        self.assertEqual(sorted({finding.other.name.split(" [")[0] + " of " + finding.other.name.rsplit(" of ", 1)[1] for finding in pulled}),
                         ["PTH pad 1 of J102", "PTH pad 13 of K201", "PTH pad 14 of K201"])


class TheFabricationNotesRecordNoMakersTreatmentOnTheOwnersBehalf(unittest.TestCase):
    def test_a_line_about_a_plated_hole_with_no_inner_copper_carries_the_makers_page_and_day_or_the_owners_acceptance(self):
        # Not a trace of the item's C7: that criterion is verified by inspection and is unmet until the owner supplies the maker's own answer, so this
        # test can only hold any line the notes do carry about the treatment to a source and a day (it passes while the notes carry none).
        with open(os.path.join(MAIN_FOLDER, "fabrication-notes.md"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        about = [line for line in lines if re.search(r"unused (inner|layer)|no copper on (an|any) inner|remove_unused_layers|without (an )?inner copper", line, re.I)]
        for line in about:
            self.assertTrue(re.search(r"https?://", line) and re.search(r"read (on )?20\d\d-\d\d-\d\d", line, re.I)
                            or re.search(r"accepted_on|accepted by the owner", line, re.I), line)


class TheHardwareNotesAndRecordsStateTheReading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def text(*parts):
            with open(os.path.join(REPO, *parts), encoding="utf-8") as handle:
                return handle.read()
        cls.readme = text("hardware", "README.md")
        cls.division = text("docs", "sunbeam-em7000", "controller-board-division.md")
        cls.lessons = text("docs", "board-design-lessons.md")

    def test_the_hardware_notes_define_a_barrier_slot_to_include_a_notch_and_state_the_width_bound(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.
        paragraph = next(line for line in self.readme.splitlines() if line.startswith("The **mains layer separation**"))
        self.assertIn("a parallel-walled notch cut in from the board's edge", paragraph)
        self.assertIn("`NOTCH_MAX_WIDTH_MM`", paragraph)
        self.assertIn(f"no further apart than {board_geometry.NOTCH_MAX_WIDTH_MM:.1f} mm", paragraph)
        self.assertNotIn("a notch drawn into the outline's own line is part of the outline and not a slot", paragraph)

    def test_the_hardware_notes_state_that_a_pad_marked_to_remove_its_unused_layers_is_judged_on_its_connected_layers_only(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.
        paragraph = next(line for line in self.readme.splitlines() if line.startswith("The **mains layer separation**"))
        self.assertIn("marked to remove its unused layers", paragraph)
        self.assertIn("is judged on its connected layers only", paragraph)
        self.assertIn("A pad not so marked is judged on every layer.", paragraph)

    def test_the_division_record_states_the_link_slot_at_its_drawn_width_and_reach(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.
        row = next(line for line in self.division.splitlines() if line.startswith("| `SL_LINK` |"))
        self.assertIn("1.0 to 38.3", row)
        self.assertIn("1.2 mm wide", row)
        self.assertNotIn("1.0 to 31.0", row)

    def test_every_statement_of_the_link_slots_size_in_the_division_paragraphs_gives_1_2_mm_and_the_drawn_reach(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.

        paragraphs = {}
        for line in self.division.splitlines():
            if line.startswith(("**Mains against mains (A3).**", "**The slots.**")):
                paragraphs.setdefault(line.split("**")[1], line)
        across = paragraphs["Mains against mains (A3)."]
        self.assertIn("`SL_LINK`**, 1.2 mm wide as drawn", across)
        self.assertIn("to X = 38.3 (X 1.0 to 38.3 mm and Y 101.5 to 102.7 mm", across)
        self.assertNotIn("to X = 31.0", across)
        self.assertNotIn("`SL_LINK`**, 1.0 mm wide", across)
        slots = paragraphs["The slots."]
        self.assertIn("`SL_LINK`, which is drawn 1.2 mm wide, X 1.0 to 38.3 mm and Y 101.5 to 102.7 mm", slots)

    def test_the_floorplan_block_is_stated_to_be_the_floorplan_frame_wherever_it_carries_another_rectangle_for_the_link_slot(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.

        block = re.search(r"```floorplan-data\n(.*?)\n```", self.division, re.S).group(1)
        rects = re.findall(r'"id": "SL_LINK", "rect": (\[[^\]]*\])', block)
        self.assertEqual(rects, ["[1.0, 26.55, 31.0, 27.55]"] * 4)
        paragraph = next(line for line in self.division.splitlines() if line.startswith("One block holds the geometry of both boards"))
        self.assertIn("Every rectangle in the block is in the floorplan frame", paragraph)
        self.assertIn("(X 1.0 to 31.0, Y 26.55 to 27.55, in each of its four places)", paragraph)
        self.assertIn("1.2 mm wide at X 1.0 to 38.3 mm and Y 101.5 to 102.7 mm", paragraph)

    def test_the_wall_boards_plan_states_each_notch_with_its_closed_end_at_x_51_0_and_straight_walls_from_x_51_75_to_65_0(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.

        with open(os.path.join(REPO, "hardware", "sunbeam-em7000", "heater-wall-board", "layout-plan.md"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        outline = next(line for line in lines if line.startswith("**Outline.**"))
        board_three = next(line for line in lines if line.startswith("| BOARD-3 | the schematic carries opto-triacs"))
        for name, text in (("outline", outline), ("BOARD-3", board_three)):
            with self.subTest(statement=name):
                for words in ("51.0 mm", "the tip of the round end", "straight walls from x = 51.75 mm to the edge at x = 65.0 mm",
                              "49.44", "50.94", "65.46", "66.96"):
                    self.assertIn(words, text)

    def test_the_finished_item_that_defines_a_barrier_slot_as_a_closed_cut_out_points_to_the_amended_definition(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.

        path = os.path.join(REPO, "specs", "deliverables",
                            "SOL-PRE-ORDER-CHECK-HOLDS-MAINS-APART-FROM-LOW-VOLTAGE-COPPER-ON-EVERY-LAYER.req.yaml")
        with open(path, encoding="utf-8") as handle:
            text = re.sub(r"\s+", " ", handle.read())
        self.assertRegex(text, r"a barrier slot is a closed cut-out inside the board outline on the outline layer that is not a round hole, "
                               r"or a parallel-walled notch open to the board edge \(amended by SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE\)")

    def test_the_lessons_record_no_longer_lists_the_defect_as_open(self):
        # SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE.C8: The hardware notes define a barrier slot to include a parallel-walled notch open to the board edge and state the width bound of that reading; they state that a pad marked to remove its unused layers is judged on its connected layers only; every statement of SL_LINK's size in the division record (the paragraphs and the table row) states 1.2 mm wide, X 1.0 to 37.8 mm and Y 101.5 to 102.7 mm as drawn, and each embedded floorplan block carrying another rectangle for it is stated to be the floorplan frame; the heater wall board's records state each notch as drawn, a closed end at x = 51.0 mm (the tip of the round end) and straight walls from x = 51.75 mm to the edge at x = 65 mm, at y 49.44 to 50.94 mm and y 65.46 to 66.96 mm; the lessons record no longer lists this defect as open and states the commit that fixes it; and the text of the finished item that defines a barrier slot as a closed cut-out carries a pointer to this item's amended definition. Out of scope is any record not naming a barrier slot, SL_LINK or a wall board notch.
        line = next(line for line in self.lessons.splitlines() if "SOL-PRE-ORDER-CHECK-READS-A-SLOT-OPEN-TO-THE-BOARD-EDGE" in line)
        self.assertIn("Fixed in", line)


if __name__ == "__main__":
    unittest.main()
