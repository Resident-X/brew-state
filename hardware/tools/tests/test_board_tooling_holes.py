#!/usr/bin/env python3
"""The pre-order check's assembly tooling-hole rules, driven on synthetic layouts with no KiCad involved.

Every layout is a synthetic rectangle with synthetic footprints and records; no design of the repository is read.
"""

from __future__ import annotations

import datetime
import os
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import sexpr  # noqa: E402

DESIGN = board_check.Design("a/a.kicad_pro")
RECORD = "a/board-rules.yaml"
LIMITS_RECORD = "a/manufacturer-limits.yaml"
TODAY = datetime.date(2026, 12, 1)
FIGURES = board_check.ToolingFigures(datetime.date(2026, 11, 29), "https://example.invalid/tooling", 1.152, 0.148, 2, 3, LIMITS_RECORD)
LIMITS = board_check.Limits({}, LIMITS_RECORD, tooling=FIGURES)
NO_FIGURES = board_check.Limits({}, LIMITS_RECORD)
SIGNED = {"reason": "the assembler adds the holes for its economic process", "source": "none -- a synthetic source",
          "accepted_by": "Test Owner", "accepted_on": "2026-11-30"}
#: The synthetic board is 100 by 80 mm, so a corner region reaches 25 mm across and 20 mm down.
WIDTH, HEIGHT = 100, 80
PROJECT = {"board": {"design_settings": {"rules": {"min_hole_clearance": 0.35}}}}


UNIT_READS = {
    "paths": [
        "docs/board-design-method.md",
        "hardware/README.md",
        "hardware/sunbeam-em7000/heater-wall-board/design-rules.md",
        "hardware/sunbeam-em7000/main-board/design-rules.md",
        "hardware/sunbeam-em7000/heater-wall-board/layout-plan.md",
        "hardware/sunbeam-em7000/main-board/layout-plan.md",
    ],
    "tools": [
        "python",
    ],
}


def tree_of(*items: str, layers: int = 4, margin: float = 0.0) -> list:
    inner = "".join(f'(1 "In{i}.Cu" signal)' for i in range(1, layers - 1))
    return sexpr.parse_one(
        f'(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) {inner} (2 "B.Cu" signal) (25 "Edge.Cuts" user)) '
        f'(setup (pad_to_mask_clearance {margin})) ' + " ".join(items)
        + f' (gr_rect (start 0 0) (end {WIDTH} {HEIGHT}) (layer "Edge.Cuts") (stroke (width 0.1) (type solid)) (fill no)))')


def tooling(reference, x, y, name="MountingHole_1.152mm_Tooling", kind="np_thru_hole", shape="circle", drill="1.152",
            size=None, margin="0.148", footprint_margin=None, pads=1, drill_extra="") -> str:
    """A footprint with `pads` identical pads; margin or footprint_margin None leaves that margin out."""
    size = size if size is not None else drill.split()[-1]
    size = size if " " in size else f"{size} {size}"
    pad = (f'(pad "" {kind} {shape} (at 0 0) (size {size}) (drill {drill}{drill_extra}) (layers "*.Cu" "*.Mask") '
           + (f"(solder_mask_margin {margin}) " if margin is not None else "") + ")")
    return (f'(footprint "{name}" (layer "F.Cu") (at {x} {y}) '
            + (f"(solder_mask_margin {footprint_margin}) " if footprint_margin is not None else "")
            + f'(property "Reference" "{reference}" (at 0 -3 0) (layer "F.SilkS")) ' + " ".join([pad] * pads) + ")")


def conforming_pair():
    return [tooling("H5", 3, 77), tooling("H6", 97, 3)]


def segment(x1, y1, x2, y2, layer="F.Cu", net="A", width=0.2) -> str:
    return f'(segment (start {x1} {y1}) (end {x2} {y2}) (width {width}) (layer "{layer}") (net "{net}"))'


def via(x, y, net="A", layers='"F.Cu" "B.Cu"') -> str:
    return f'(via (at {x} {y}) (size 0.6) (drill 0.3) (layers {layers}) (net "{net}"))'


def judged(*items, service="economic", limits=LIMITS, statement=None, **tree_options):
    accepted, read = [], []
    found = board_check.judge_tooling_holes(DESIGN, tree_of(*items, **tree_options), RECORD, service, limits, statement, TODAY,
                                            accepted, read)
    return found, accepted, read


def clearance(*items, fills=(), figures=FIGURES, project=PROJECT, **tree_options):
    return board_check.tooling_hole_clearance(DESIGN, tree_of(*items, **tree_options), list(fills), project, figures)


def rules_of(found):
    return sorted({v.rule for v in found})


class AConformingSetOfToolingHolesPasses(unittest.TestCase):
    def test_two_conforming_holes_in_diagonally_opposite_corners_pass_and_the_figures_are_printed_with_their_source_and_date(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        found, accepted, read = judged(*conforming_pair())
        self.assertEqual((found, accepted), ([], []))
        self.assertEqual([(rule, variable) for rule, variable, _ in read], [("MFG-13 tooling holes", f"{LIMITS_RECORD} assembly_tooling_holes")])
        for words in ("2 or 3 non-plated holes of 1.152 mm", "0.148 mm solder-mask expansion", "https://example.invalid/tooling", "2026-11-29"):
            self.assertIn(words, read[0][2])

    def test_three_holes_pass_and_four_fail_naming_the_count_since_the_page_asks_for_two_or_three(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        three = conforming_pair() + [tooling("H7", 97, 77)]
        self.assertEqual(judged(*three)[0], [])
        found = judged(*three, tooling("H8", 3, 3))[0]
        self.assertEqual(rules_of(found), ["tooling_holes"])
        self.assertEqual(len(found), 1, [v.message for v in found])
        self.assertIn("carries 4 tooling holes, more than the 3 the assembler asks for", found[0].message)
        self.assertEqual(found[0].design, "a/a.kicad_pro")

    def test_the_other_diagonal_passes_too(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertEqual(judged(tooling("H5", 97, 77), tooling("H6", 3, 3))[0], [])
        self.assertEqual(judged(tooling("H5", 3, 3), tooling("H6", 97, 77))[0], [])


class ABoardWithoutAConformingSetFails(unittest.TestCase):
    def test_a_board_with_no_tooling_hole_fails_naming_the_board_and_what_it_lacks(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        found, _, _ = judged()
        self.assertEqual([(v.design, v.rule, v.location) for v in found], [("a/a.kicad_pro", "tooling_holes", "a/a.kicad_pcb")])
        self.assertIn("MFG-13 the board carries 0 conforming tooling holes in corner regions, fewer than the 2 the assembler asks for",
                      found[0].message)
        self.assertIn("assembler_tooling_holes statement", found[0].message)

    def test_one_hole_is_fewer_than_two_and_two_in_one_corner_pair_are_not_diagonal(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertIn("fewer than the 2", judged(tooling("H5", 3, 77))[0][0].message)
        same_side = judged(tooling("H5", 3, 77), tooling("H6", 97, 77))[0]
        self.assertEqual(len(same_side), 1)
        self.assertIn("no two of the board's tooling holes are in diagonally opposite corners (they are in the "
                      "south-east, south-west corners)", same_side[0].message)

    def test_a_hole_in_no_corner_region_fails_naming_it_and_the_boundary_is_a_quarter_of_the_width_and_of_the_height(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        middle = judged(tooling("H5", 3, 77), tooling("H6", 50, 40))[0]
        self.assertTrue([v for v in middle if "the tooling hole H6 at (50, 40) mm is in no corner region" in v.message])
        self.assertEqual(judged(tooling("H5", WIDTH / 4, 77), tooling("H6", 97, HEIGHT / 4))[0], [], "at a quarter exactly is in the region")
        for at in ((WIDTH / 4 + 0.01, 77), (3, HEIGHT * 3 / 4 - 0.01)):
            with self.subTest(at=at):
                found = judged(tooling("H5", *at), tooling("H6", 97, 3))[0]
                self.assertTrue([v for v in found if "in no corner region" in v.message], [v.message for v in found])

    def test_a_hole_not_wholly_inside_the_outline_fails_and_one_just_inside_it_passes(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        found = judged(tooling("H5", 0.3, 77), tooling("H6", 97, 3))[0]
        self.assertTrue([v for v in found if "the tooling hole H5 is not wholly inside the board outline" in v.message],
                        [v.message for v in found])
        self.assertEqual(judged(tooling("H5", 0.6, 77), tooling("H6", 97, 3))[0], [])

    def test_a_board_without_an_outline_fails_since_the_corners_cannot_be_found(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        board = sexpr.parse_one('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) ' + " ".join(conforming_pair()) + ")")
        found = board_check.judge_tooling_holes(DESIGN, board, RECORD, "economic", LIMITS, None, TODAY)
        self.assertEqual(rules_of(found), ["tooling_holes"])
        self.assertIn("draws no board outline", found[0].message)


class AToolingHoleThatMissesTheSpecificationFails(unittest.TestCase):
    def malformed(self, *, expect: str, **options):
        found = judged(tooling("H5", 3, 77, **options), tooling("H6", 97, 3))[0]
        mine = [v for v in found if "the tooling hole H5 is malformed" in v.message and expect in v.message]
        self.assertTrue(mine, [v.message for v in found])
        self.assertIn("no statement excuses a malformed hole", mine[0].message)
        self.assertEqual(rules_of(found) and {v.rule for v in found}, {"tooling_holes"})
        return found

    def test_a_wrong_diameter_fails_naming_both_figures_where_the_pad_follows_the_drill(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="its drill is 1.2 mm, where the assembler publishes 1.152 mm", drill="1.2")

    def test_a_plated_hole_fails(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="its pad is thru_hole, where a tooling hole's is non-plated", kind="thru_hole")

    def test_a_copper_ring_round_the_drill_fails(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="its pad is 2 by 2 mm round a 1.152 mm drill", size="2")
        self.malformed(expect="its pad is 1.152 by 2 mm round a 1.152 mm drill", size="1.152 2")
        self.malformed(expect="its pad is 2 by 1.152 mm round a 1.152 mm drill", size="2 1.152")

    def test_a_non_circular_pad_or_an_oval_or_offset_drill_fails(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="its pad is rect, where a tooling hole's is circular", shape="rect")
        self.malformed(expect="its drill is oval", drill="oval 1.152 1.152")
        self.malformed(expect="its drill is offset", drill_extra=" (offset 0.1 0)")

    def test_a_wrong_solder_mask_expansion_fails_whichever_margin_applies(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="its solder-mask expansion is 0.1 mm, where the assembler publishes 0.148 mm", margin="0.1")
        self.malformed(expect="its solder-mask expansion is 0 mm", margin=None)

    def test_the_expansion_is_the_pads_margin_else_the_footprints_else_the_board_setups(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        def passes(margin=None, footprint_margin=None, setup=0.0):
            return judged(tooling("H5", 3, 77, margin=margin, footprint_margin=footprint_margin), tooling("H6", 97, 3), margin=setup)[0] == []
        self.assertTrue(passes(margin="0.148"))
        self.assertTrue(passes(margin=None, footprint_margin="0.148"))
        self.assertTrue(passes(margin=None, footprint_margin=None, setup=0.148))
        self.assertTrue(passes(margin="0.148", footprint_margin="0.3", setup=0.3), "the pad's own margin wins")
        self.assertFalse(passes(margin="0.3", footprint_margin="0.148", setup=0.148), "the pad's own margin wins over the footprint's")
        self.assertFalse(passes(margin=None, footprint_margin="0.3", setup=0.148), "the footprint's margin wins over the setup's")
        self.assertFalse(passes(margin=None, footprint_margin=None, setup=0.0))

    def test_a_figure_within_half_a_micrometre_conforms_and_one_further_off_does_not(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertEqual(judged(tooling("H5", 3, 77, drill="1.1524", margin="0.1484"), tooling("H6", 97, 3))[0], [])
        self.malformed(expect="its drill is 1.1526 mm", drill="1.1526")
        self.malformed(expect="its solder-mask expansion is 0.1486 mm", margin="0.1486")

    def test_a_footprint_with_two_pads_or_none_is_malformed(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.malformed(expect="it has 2 pads where a tooling hole has exactly one", pads=2)
        self.malformed(expect="it has 0 pads", pads=0)

    def test_a_mounting_hole_with_the_same_hole_but_no_tooling_in_its_name_is_not_a_tooling_hole(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        plain = [tooling("H5", 3, 77, name="MountingHole_1.152mm"), tooling("H6", 97, 3, name="lib:MountingHole_1.152mm")]
        found = judged(*plain)[0]
        self.assertEqual(len(found), 1, [v.message for v in found])
        self.assertIn("carries 0 conforming tooling holes", found[0].message)
        self.assertEqual(board_check.tooling_footprints(tree_of(*plain)), [])
        wrong_plain = [tooling("H5", 3, 77, name="MountingHole_3.2mm", drill="3.2")]
        self.assertEqual(board_check.tooling_footprints(tree_of(*wrong_plain)), [])

    def test_the_name_may_carry_a_library_prefix_and_is_matched_case_sensitively_on_the_item_name_alone(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertEqual(judged(tooling("H5", 3, 77, name="main-board:MountingHole_1.152mm_Tooling"), tooling("H6", 97, 3))[0], [])
        self.assertEqual(board_check.tooling_footprints(tree_of(tooling("H5", 3, 77, name="MountingHole_1.152mm_tooling"))), [])
        self.assertEqual(board_check.tooling_footprints(tree_of(tooling("H5", 3, 77, name="Tooling:MountingHole_1.152mm"))), [])


class TheDeclarationAndTheFiguresDecideWhoIsHeld(unittest.TestCase):
    def test_a_board_that_declares_none_or_standard_is_held_to_no_count_or_placement(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        for service in ("none", "standard"):
            with self.subTest(service=service):
                self.assertEqual(judged(service=service)[0], [])
                self.assertEqual(judged(tooling("H5", 3, 77, drill="2"), service=service)[0], [])
                self.assertEqual(judged(service=service)[2], [], "no FIGURE line for a board not held to the figures")

    def test_an_economic_board_whose_manufacturer_limits_record_holds_no_tooling_figures_fails_naming_the_record(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        found = judged(*conforming_pair(), limits=NO_FIGURES)[0]
        self.assertEqual([(v.rule, v.location) for v in found], [("tooling_holes", LIMITS_RECORD)])
        self.assertIn("states no assembly_tooling_holes", found[0].message)

    def test_a_record_that_could_not_be_read_adds_no_second_failure(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertEqual(judged(*conforming_pair(), limits=None)[0], [])

    def test_a_board_that_declares_none_with_a_position_fitted_by_the_assembler_fails_naming_it(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        positions = {"R1": {"fitted_by": "assembler"}, "R2": {"fitted_by": "owner"}, "R3": {"fitted_by": "assembler", "fitted": "no"},
                     "H1": {"fitted_by": "none"}, "R4": {}, "U9": {"fitted_by": "assembler"}}
        found = board_check.assembly_scope(DESIGN, RECORD, "none", positions)
        self.assertEqual([(v.rule, v.location) for v in found], [("tooling_holes", f"{RECORD} assembly.service")] * 2)
        self.assertEqual([v.message.split("the position ")[1].split(" ")[0] for v in found], ["R1", "U9"])
        self.assertIn("declares the assembly service none", found[0].message)
        for service in ("economic", "standard"):
            self.assertEqual(board_check.assembly_scope(DESIGN, RECORD, service, positions), [])
        self.assertEqual(board_check.assembly_scope(DESIGN, RECORD, "none", None), [])
        self.assertEqual(board_check.assembly_scope(DESIGN, RECORD, "none", {"R2": {"fitted_by": "owner"}}), [])


class ASignedRelianceStatementTakesTheLackOfHoles(unittest.TestCase):
    def test_a_signed_statement_passes_a_board_with_no_hole_and_reports_it_as_accepted_with_reason_source_and_signature(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        found, accepted, _ = judged(statement=SIGNED)
        self.assertEqual(found, [])
        self.assertEqual(len(accepted), 1)
        for words in ("ACCEPTED | a/a.kicad_pro | tooling_holes | a/board-rules.yaml assembler_tooling_holes",
                      "the owner accepts that the assembler adds the tooling holes: the assembler adds the holes for its economic process",
                      "source none -- a synthetic source", "accepted by Test Owner on 2026-11-30",
                      "carries 0 conforming tooling holes"):
            self.assertIn(words, accepted[0])

    def test_a_statement_that_is_blank_a_placeholder_or_dated_after_the_run_excuses_nothing_and_the_lack_fails_with_that_said(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        for edits, words in (({"accepted_by": " "}, "accepted_by"), ({"accepted_by": "<owner>"}, "placeholder"),
                             ({"accepted_by": "TBD"}, "placeholder"), ({"accepted_on": "2026-12-02"}, "later than today"),
                             ({"accepted_on": "not a date"}, "not a valid calendar date")):
            with self.subTest(edits=edits):
                found, accepted, _ = judged(statement=dict(SIGNED, **edits))
                self.assertEqual(accepted, [])
                self.assertEqual(len(found), 1)
                self.assertIn(f"{RECORD} assembler_tooling_holes excuses nothing", found[0].message)
                self.assertIn(words, found[0].message)
                self.assertIn("carries 0 conforming tooling holes", found[0].message)

    def test_a_signed_statement_on_a_board_whose_holes_conform_fails_as_stale(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        found, accepted, _ = judged(*conforming_pair(), statement=SIGNED)
        self.assertEqual(accepted, [])
        self.assertEqual([(v.rule, v.location) for v in found], [("tooling_holes", f"{RECORD} assembler_tooling_holes")])
        self.assertIn("carries a conforming set, so the statement excuses nothing and is stale", found[0].message)

    def test_a_statement_on_a_board_not_declared_economic_fails_as_misplaced_whatever_its_signature(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        for service in ("standard", "none"):
            with self.subTest(service=service):
                found, accepted, _ = judged(statement=SIGNED, service=service)
                self.assertEqual(accepted, [])
                self.assertEqual([(v.rule, v.location) for v in found], [("tooling_holes", f"{RECORD} assembler_tooling_holes")])
                self.assertIn(f"declares the assembly service {service}", found[0].message)
                self.assertIn("misplaced", found[0].message)

    def test_a_signed_statement_never_excuses_a_malformed_hole_or_one_outside_the_outline(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        for hole, words in ((tooling("H5", 3, 77, drill="1.3"), "the tooling hole H5 is malformed"),
                            (tooling("H5", 0.3, 77), "the tooling hole H5 is not wholly inside the board outline")):
            with self.subTest(words=words):
                found, accepted, _ = judged(hole, tooling("H6", 97, 3), statement=SIGNED)
                self.assertEqual(len(accepted), 1, "the lack of a second hole is still taken")
                self.assertEqual([v for v in found if words in v.message and v.rule == "tooling_holes"], found)
                self.assertEqual(len(found), 1)

    def test_a_signed_statement_takes_a_misplaced_hole_and_a_surplus_one_as_lacks_of_placement_and_count(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        found, accepted, _ = judged(tooling("H5", 3, 77), tooling("H6", 50, 40), statement=SIGNED)
        self.assertEqual(found, [])
        self.assertIn("in no corner region", accepted[0])
        found, accepted, _ = judged(*conforming_pair(), tooling("H7", 97, 77), tooling("H8", 3, 3), statement=SIGNED)
        self.assertEqual(found, [])
        self.assertIn("4 tooling holes, more than the 3", accepted[0])

    def test_a_signed_statement_never_excuses_copper_too_near_a_hole_which_the_clearance_rule_judges_apart(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        items = (*conforming_pair(), segment(3, 77.9, 20, 77.9))
        self.assertEqual(judged(*items, statement=SIGNED)[0][0].rule, "tooling_holes")
        self.assertEqual(rules_of(clearance(*items)), ["tooling_hole_clearance"])
        self.assertEqual(judged(segment(3, 77.9, 20, 77.9), statement=SIGNED)[0], [])
        self.assertEqual(rules_of(clearance(tooling("H5", 3, 77), segment(3, 77.9, 20, 77.9))), ["tooling_hole_clearance"])


class ACopperNearAToolingHoleFailsOnAnyLayer(unittest.TestCase):
    """Hole H5 is at (3, 77), drill 1.152 mm, so its edge is 0.576 mm from the centre; the clearance is 0.35 mm."""

    def hole(self):
        return tooling("H5", 3, 77)

    def test_a_hole_clear_of_copper_on_every_layer_by_the_figure_passes_and_a_gap_exactly_at_it_meets_it(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        self.assertEqual(clearance(self.hole()), [])
        self.assertEqual(clearance(self.hole(), segment(3, 77 + 0.576 + 0.35 + 0.1, 20, 77 + 0.576 + 0.35 + 0.1)), [], "track edge 0.35 from the hole")
        self.assertEqual(clearance(self.hole(), segment(3, 77 + 0.576 + 0.351 + 0.1, 20, 77 + 0.576 + 0.351 + 0.1)), [])

    def test_a_track_via_pad_or_pour_fill_of_any_net_nearer_than_the_figure_fails_on_each_layer_it_is_on(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        pad = (f'(footprint "lib:part" (layer "F.Cu") (at 3 {near + 0.3}) (property "Reference" "R1" (at 0 0 0) (layer "F.SilkS")) '
               f'(pad "1" thru_hole rect (at 0 0) (size 1 1) (drill 0.5) (layers "*.Cu") (net "")))')
        fill = [("", "In1.Cu", [(2, near), (6, near), (6, near + 2), (2, near + 2)])]
        for kind, item, fills in (("track", segment(1, near - 0.1, 5, near - 0.1, net="B"), ()), ("via", via(3, near + 0.3, net=""), ()),
                                  ("pad", pad, ()), ("zone fill", "", fill)):
            with self.subTest(kind=kind):
                found = clearance(self.hole(), item, fills=fills)
                self.assertTrue(found)
                self.assertEqual(rules_of(found), ["tooling_hole_clearance"])
                self.assertTrue(all(f"has a {kind}" in v.message and "the tooling hole H5" in v.message for v in found), [v.message for v in found])
                self.assertTrue(all("H5" in v.location for v in found))
        every = clearance(self.hole(), pad)
        self.assertEqual(sorted(v.location.rsplit(" on ", 1)[1] for v in every), ["B.Cu", "F.Cu", "In1.Cu", "In2.Cu"])

    def test_a_breach_on_an_inner_layer_is_reported_as_a_missing_isolation_ring_and_one_on_an_outer_layer_is_not(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        inner = clearance(self.hole(), segment(1, near, 5, near, layer="In2.Cu"))
        self.assertEqual(len(inner), 1)
        self.assertIn("In2.Cu is an inner layer, so the hole is missing its isolation ring there", inner[0].message)
        outer = clearance(self.hole(), segment(1, near, 5, near, layer="B.Cu"))
        self.assertEqual(len(outer), 1)
        self.assertNotIn("isolation ring", outer[0].message)

    def test_the_figure_is_the_larger_of_the_boards_copper_to_hole_clearance_and_the_published_mask_expansion(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        track = lambda gap: segment(3, 77 + 0.576 + gap + 0.1, 20, 77 + 0.576 + gap + 0.1)
        small = {"board": {"design_settings": {"rules": {"min_hole_clearance": 0.1}}}}
        self.assertEqual(clearance(self.hole(), track(0.16), project=small), [], "0.1 and 0.148 make 0.148, and 0.16 clears it")
        found = clearance(self.hole(), track(0.13), project=small)
        self.assertEqual(len(found), 1)
        self.assertIn("inside the 0.148 mm", found[0].message)
        found = clearance(self.hole(), track(0.3))
        self.assertEqual(len(found), 1)
        self.assertIn("inside the 0.35 mm", found[0].message)
        self.assertEqual(len(clearance(self.hole(), track(0.13), project={})), 1, "a setting left out leaves the mask expansion")
        self.assertEqual(clearance(self.hole(), track(0.16), project={}), [])

    def test_a_two_layer_board_is_judged_on_its_outer_layers_alone(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        found = clearance(self.hole(), segment(1, near, 5, near, layer="In1.Cu"), segment(1, near, 5, near, layer="B.Cu"), layers=2)
        self.assertEqual([v.location.rsplit(" on ", 1)[1] for v in found], ["B.Cu"])
        self.assertEqual(clearance(self.hole(), segment(1, near, 5, near, layer="In1.Cu"), layers=2), [])
        clear = clearance(self.hole(), segment(1, 70, 5, 70, layer="F.Cu"), layers=2)
        self.assertEqual(clear, [])

    def test_the_holes_own_pad_is_no_copper_and_a_pad_of_another_hole_is(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        self.assertEqual(clearance(self.hole(), tooling("H6", 97, 3)), [])
        self.assertEqual(clearance(tooling("H5", 3, 77), tooling("H6", 3.9, 77, name="MountingHole_1.152mm_Tooling", size="1.5", kind="thru_hole")), [])

    def test_the_rule_holds_for_any_tooling_hole_of_any_board_and_leaves_other_mounting_holes_to_other_rules(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        track = segment(1, near, 5, near)
        self.assertTrue(clearance(self.hole(), track, figures=None), "no published figure: the hole's own mask expansion and the setting apply")
        self.assertEqual(clearance(tooling("H5", 3, 77, name="MountingHole_1.152mm"), track), [], "a plain mounting hole is not judged here")
        self.assertEqual(clearance(track), [])

    def test_a_malformed_hole_with_a_drill_is_still_held_clear_of_copper_and_one_with_none_is_skipped(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        self.assertTrue(clearance(tooling("H5", 3, 77, kind="thru_hole"), segment(1, near, 5, near)))
        self.assertEqual(clearance(tooling("H5", 3, 77, pads=2), segment(1, near, 5, near)), [])

    def test_every_layer_of_a_nearest_piece_is_reported_once_per_net_and_kind(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        near = 77 + 0.576 + 0.2
        found = clearance(self.hole(), segment(1, near, 5, near, net="A"), segment(1, near + 0.05, 5, near + 0.05, net="A"),
                          segment(1, near, 5, near, net="B"))
        self.assertEqual(len(found), 2)
        self.assertIn("0.100 mm", [v for v in found if "of net A" in v.message][0].message)


class TheFigureAndTheRecordsCarryTheStatementAndTheDeclarationInTheirOwnForms(unittest.TestCase):
    def test_the_two_rules_are_named_as_the_hardware_notes_and_the_method_say(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C1: Each board's board rules record declares the assembly service its order uses (economic, standard or none, with where the choice is recorded). Each board declared for the assembler's economy assembly service either carries two or three tooling holes that meet that service's published tooling-hole specification (round, unplated, of the published diameter, with the published solder-mask expansion and no copper ring, wholly inside the outline, in corner regions with two in diagonally opposite corners, in empty board space), or carries a statement signed by the owner that the order relies on the assembler adding the holes itself. The specification's figures, its source page and the date it was read are recorded in the board's manufacturer limits record, each figure citing its row of the dated prose manufacturer record, the pre-order check prints a FIGURE line for the item stating the figures, their source and the date read, the board's layout plan records its verdict on the practice item showing which of the two a board takes, the layout practice catalogue of docs/board-design-method.md holds that item (MFG-13), and hardware/README.md states the two rules, both new mappings and the assembly key. Out of scope: the assembler's standard service, panel rails and process edges, and any charge for holes the assembler adds.
        here = os.path.dirname(os.path.dirname(TOOLS))
        with open(os.path.join(here, "hardware", "README.md"), encoding="utf-8") as handle:
            readme = handle.read()
        rows = {line.split("|")[1].strip(): line for line in readme.splitlines() if line.startswith("| `")}
        self.assertEqual((board_check.TOOLING_RULE, board_check.TOOLING_CLEARANCE_RULE), ("tooling_holes", "tooling_hole_clearance"))
        for rule in ("tooling_holes", "tooling_hole_clearance"):
            self.assertIn(f"`{rule}`", rows)
            self.assertIn("MFG-13", rows[f"`{rule}`"])
        for words in ("`assembly`", "`assembler_tooling_holes`", "`assembly_tooling_holes`", "`economic`", "`MFG-13`"):
            self.assertIn(words, readme)
        with open(os.path.join(here, "docs", "board-design-method.md"), encoding="utf-8") as handle:
            method = handle.read()
        self.assertIn("#### MFG-13. A board ordered with the assembler's economy assembly carries tooling holes", method)
        item = method.split("#### MFG-13.")[1].split("\n#### ")[0].split("\n### ")[0]
        for words in ("- **Applies when:**", "- **Kind:** rule.", "jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order"):
            self.assertIn(words, item)

    def test_each_ordered_board_records_a_verdict_on_the_item_in_its_layout_plan_and_its_design_rules(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C1: Each board's board rules record declares the assembly service its order uses (economic, standard or none, with where the choice is recorded). Each board declared for the assembler's economy assembly service either carries two or three tooling holes that meet that service's published tooling-hole specification (round, unplated, of the published diameter, with the published solder-mask expansion and no copper ring, wholly inside the outline, in corner regions with two in diagonally opposite corners, in empty board space), or carries a statement signed by the owner that the order relies on the assembler adding the holes itself. The specification's figures, its source page and the date it was read are recorded in the board's manufacturer limits record, each figure citing its row of the dated prose manufacturer record, the pre-order check prints a FIGURE line for the item stating the figures, their source and the date read, the board's layout plan records its verdict on the practice item showing which of the two a board takes, the layout practice catalogue of docs/board-design-method.md holds that item (MFG-13), and hardware/README.md states the two rules, both new mappings and the assembly key. Out of scope: the assembler's standard service, panel rails and process edges, and any charge for holes the assembler adds.
        here = os.path.dirname(os.path.dirname(TOOLS))
        for board in ("main-board", "heater-wall-board"):
            for name, marker in (("layout-plan.md", "| MFG-13 |"), ("design-rules.md", "| Tooling holes |")):
                with self.subTest(board=board, record=name):
                    with open(os.path.join(here, "hardware", "sunbeam-em7000", board, name), encoding="utf-8") as handle:
                        rows = [line for line in handle.read().splitlines() if line.startswith(marker)]
                    self.assertEqual(len(rows), 1)
                    self.assertIn("MFG-13" if name == "design-rules.md" else "pre-order check", rows[0])


def hole_beside_mains(name, kind="np_thru_hole"):
    """A layout with a 1.152 mm hole H1 at the origin of the library item `name` and a Mains track whose edge is 8 mm from the hole's edge."""
    return sexpr.parse_one(
        '(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) (net 0 "") (net 1 "/MAINS_L")'
        f' (footprint "{name}" (layer "F.Cu") (at 0 0) (property "Reference" "H1" (at 0 0 0)) (attr exclude_from_pos_files exclude_from_bom)'
        f' (pad "" {kind} circle (at 0 0) (size 1.152 1.152) (drill 1.152) (layers "*.Cu")))'
        ' (segment (start 8.701 -9) (end 8.701 9) (width 0.25) (layer "F.Cu") (net "/MAINS_L")))')


class AToolingHoleIsNoFixingAndTheMountingHoleDistanceToMainsDoesNotHoldIt(unittest.TestCase):
    design = board_check.Design("hardware/m/board/board.kicad_pro")

    def gaps(self, tree, distance=10.0):
        return board_check.fixing_gaps(self.design, tree, [], board_check.hole_footprints(tree), {"/MAINS_L"}, distance)

    def test_a_tooling_hole_8_mm_from_mains_copper_is_no_fixing_and_passes_while_a_plain_mounting_hole_there_fails(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        tooling_tree = hole_beside_mains("MountingHole_1.152mm_Tooling")
        plain_tree = hole_beside_mains("MountingHole_1.152mm")
        self.assertEqual(board_check.hole_footprints(tooling_tree), [])
        self.assertEqual(self.gaps(tooling_tree), [])
        self.assertEqual(board_check.hole_footprints(plain_tree), ["H1"])
        found = self.gaps(plain_tree)
        self.assertEqual({v.rule for v in found}, {"mounting_hole"}, found)
        self.assertTrue(all("H1" in v.location for v in found))

    def test_a_tooling_name_is_matched_as_the_tooling_rules_match_it_so_a_lower_case_name_stays_a_fixing(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        self.assertEqual(board_check.hole_footprints(hole_beside_mains("MountingHole_1.152mm_tooling")), ["H1"])
        self.assertEqual(board_check.hole_footprints(hole_beside_mains("lib:MountingHole_3mm_Tooling")), [])

    def test_kicads_lines_for_a_tooling_holes_pad_are_left_out_and_those_of_any_other_pad_are_kept(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        tree = tree_of(tooling("H5", 3, 77), tooling("H1", 50, 40, name="MountingHole_3.2mm"))

        def line(text):
            return {"type": "creepage", "description": "Rule: Mains separation", "items": [{"description": "Track [/MAINS_L] on F.Cu"}, {"description": text}]}

        tooling_line = line("NPTH pad of H5 @ (3, 77) mm")
        other = line("NPTH pad 1 [<no net>] of H1")
        track_only = {"type": "creepage", "items": [{"description": "Track [/A] on F.Cu"}, {"description": "Track [/MAINS_L] on F.Cu"}]}
        self.assertEqual(board_check.without_tooling_lines(tree, [tooling_line, other, track_only]), [other, track_only])
        plain = tree_of(tooling("H5", 3, 77, name="MountingHole_1.152mm"))
        self.assertEqual(board_check.without_tooling_lines(plain, [tooling_line]), [tooling_line])

    def test_a_tooling_named_footprint_with_a_plated_pad_on_mains_or_a_ringed_hole_is_still_measured_on_a_board_that_declares_no_service(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        def named(reference, x, y, kind, size, net):
            return (f'(footprint "Lib:Fixture_Tooling_1.152mm" (layer "F.Cu") (at {x} {y}) (property "Reference" "{reference}" (at 0 -3 0) (layer "F.SilkS")) '
                    f'(pad "1" {kind} circle (at 0 0) (size {size} {size}) (drill 1.152) (layers "*.Cu" "*.Mask") (net "{net}")))')

        stack = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
        for kind, size in (("thru_hole", "1.152"), ("thru_hole", "1.6")):
            with self.subTest(kind=kind, size=size):
                tree = tree_of(tooling("H5", 3, 77), named("H7", 50, 40, kind, size, "/MAINS_L"))
                self.assertEqual(board_check.copperless_holes(tree), ["H5"])
                self.assertEqual(board_check.tooling_references(tree), ["H5"])
                items, _ = board_check.layer_items(tree, stack, board_check.copperless_holes(tree), {"/MAINS_L"})
                self.assertEqual([i.name for i in items if " of H5" in i.name], [], "the conforming hole is still excluded")
                self.assertTrue([i.name for i in items if " of H7" in i.name], "the plated pad stays a measured item")
                kept = {"type": "creepage", "items": [{"description": "Track [/A] on F.Cu"}, {"description": "Pad 1 [/MAINS_L] of H7 on F.Cu"}]}
                dropped = {"type": "creepage", "items": [{"description": "NPTH pad of H5 @ (3, 77) mm"}]}
                self.assertEqual(board_check.without_tooling_lines(tree, [kept, dropped]), [kept])
        plated = tree_of(named("H7", 50, 40, "thru_hole", "1.152", "/MAINS_L"))
        self.assertEqual(board_check.hole_footprints(plated), [], "a plated pad on a net is a terminal, not a fixing")
        ringed = tree_of(named("H7", 50, 40, "np_thru_hole", "1.6", ""))
        self.assertEqual(board_check.hole_footprints(ringed), ["H7"], "a ringed non-plated hole is measured as a fixing")

    def test_a_tooling_holes_pad_is_no_copper_item_of_the_cross_layer_measure_and_another_footprints_pad_is_one(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C3: On a synthetic multilayer design, the pre-order check fails a tooling hole whose edge stands closer to a pad, track, via or pour fill of any net, on any copper layer, than the larger of the board setup's copper-to-hole clearance and the published solder-mask expansion, reporting a breach on an inner layer as a missing isolation ring; it passes a hole clear of copper on every layer by that figure. On a synthetic two-layer design the same figure is held on the two outer layers and no inner-layer judgement is made. Out of scope: holes that are not tooling holes, whose clearance other rules judge.
        tree = tree_of(tooling("H5", 3, 77), tooling("H6", 97, 3, name="Spacer_1.152mm", kind="thru_hole", size="1.6", pads=2))
        self.assertEqual(board_check.copperless_holes(tree), ["H5"])
        items, _ = board_check.layer_items(tree, ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"], board_check.copperless_holes(tree))
        self.assertEqual([i.name for i in items if " of H5" in i.name], [])
        self.assertTrue([i.name for i in items if " of H6" in i.name], "a pad of another footprint stays an item")
