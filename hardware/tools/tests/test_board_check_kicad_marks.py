#!/usr/bin/env python3
"""The pre-order check against KiCad itself, on the throwaway proof design, here the barrier, paste and pour rules, decoupling and silkscreen, test pad courtyards, fiducials and polarity marks.

This is one of the files the check's KiCad tests are divided into by topic; the
shared setup, the seeded-fault proof's pooled outcomes and the exclusion of what
needs that proof are in board_kicad_fixtures.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_prove  # noqa: E402
from board_kicad_fixtures import load_tests, setUpModule  # noqa: E402,F401
from board_kicad_fixtures import Copy, KICAD_CLI, Proved, SharedCopy, outcomes  # noqa: E402



UNIT_READS = {
    "committed": [
        "hardware/proof/",
    ],
    "tools": [
        "python",
    ],
}


class TheBarrierPasteAndPourRules(Proved):
    # SOL-BOARD-REVIEW-PROOF-BASELINE-CLEAN.C3: Each rule the proof design's review adds fails on a fault seeded for it and passes the clean design
    """Copper under a part that bridges the mains barrier, solder paste over a
    via's hole and a pour stopping short of copper of its own net each fail on
    a fault seeded for it in a throwaway copy of the gate's proof design.
    """

    def test_each_rule_fails_on_its_seeded_fault(self):
        # SOL-BOARD-REVIEW-PROOF-BASELINE-CLEAN.C3: Each rule the proof design's review adds fails on a fault seeded for it and passes the clean design
        self.assertCaught("a track under a part that joins mains to low voltage", "a via drilled through the paste of a pad",
                          "a pour stopping short of a track of its own net")
        rules = {fault[2] for fault in board_prove.FAULTS if fault[1].startswith(("separation: no copper", "manufacture:"))}
        self.assertGreaterEqual(rules, {"mains_barrier", "paste_via", "pour_gap"})

    def test_a_missing_or_malformed_figure_of_either_measured_area_fails_by_name(self):
        # SOL-BOARD-REVIEW-PROOF-BASELINE-CLEAN.C3: Each rule the proof design's review adds fails on a fault seeded for it and passes the clean design
        self.assertCaught("a barrier rule with no figure", "a paste rule with a figure written with a unit")

    def test_a_part_the_barrier_rule_cannot_measure_and_a_missing_rule_each_fail_by_name(self):
        # SOL-BOARD-REVIEW-PROOF-BASELINE-CLEAN.C3: Each rule the proof design's review adds fails on a fault seeded for it and passes the clean design
        self.assertCaught("a part whose Mains-class and other pads overlap on both axes",
                          "a part whose only pads off the Mains class have no net",
                          "a crystal on a board whose rules file has no keep-clear",
                          "a crystal keep-clear that exempts every other part",
                          "a second crystal's keep-clear followed by a rule naming the first crystal as B with ==",
                          "a rule with A.Reference != the first crystal at 0mm on a board of two crystals",
                          "a ground class on a board whose rules file has no relief rule",
                          "a relief rule exempting a pad that is not an exposed pad")

    def test_a_no_connect_pad_and_a_pad_on_a_mains_net_with_no_number_leave_the_part_measured(self):
        # SOL-PRE-ORDER-CHECK-MAINS-BARRIER-IGNORES-PADS-THAT-CARRY-NO-NET.C12: The seeded-fault harness holds a row on the throwaway proof design's bridging part with a no-connect pad added beside a mains pad and copper under the part, and the check reports mains_barrier.
        # SOL-PRE-ORDER-CHECK-MAINS-BARRIER-IGNORES-PADS-THAT-CARRY-NO-NET.C13: The seeded-fault harness holds a row on the throwaway proof design's bridging part with a pad on a Mains-class net given no number and copper under the part, and the check reports mains_barrier.
        names = ("a no-connect pad beside a mains pad of a part with copper under it",
                 "a pad on a Mains-class net given no number with copper under the part")
        self.assertCaught(*names)
        found = outcomes()
        for name in names:
            with self.subTest(fault=name):
                self.assertEqual(found[name][1].split(" | ")[2], "mains_barrier")

    def test_each_failure_names_where_on_the_board_it_is(self):
        # SOL-BOARD-REVIEW-PROOF-BASELINE-CLEAN.C3: Each rule the proof design's review adds fails on a fault seeded for it and passes the clean design
        found = outcomes()
        for name in ("a track under a part that joins mains to low voltage", "a via drilled through the paste of a pad",
                     "a pour stopping short of a track of its own net"):
            with self.subTest(fault=name):
                caught, line = found[name]
                self.assertTrue(caught, line)
                self.assertRegex(line.split(" | ")[3], r"\(\d+(\.\d+)?, \d+(\.\d+)?\) mm")



class TheSilkscreenLegendMinimums(Proved):
    """A silkscreen line under the fabricator's line width, one stating no stroke width and a silkscreen text under its
    text height each fail on a fault seeded for it in a throwaway copy of the gate's proof design, which passes the
    rules clean."""

    FAULTS = {"a silkscreen line under the fabricator's line width": "silk_line_width",
              "a silkscreen text under the fabricator's text height": "silk_text_height",
              "a silkscreen line stating no stroke width": "silk_unmeasured"}

    def test_each_silk_rule_fails_on_its_seeded_fault_and_names_where(self):
        # SOL-BOARD-PROOF-TESTS-HOLD-THE-SILK-RULES.C1: The seeded-fault proof holds a seed for silk_unmeasured that adds to a throwaway copy of the proof design a silkscreen line stating no stroke width, and the check run on that copy fails under silk_unmeasured naming the item, its layer and its position; the procedure test that holds every rule the check reports of its own to a seed passes. Out of scope: the proof design's own files.
        # SOL-PRE-ORDER-CHECK-MEASURES-SILK-TEXT-HEIGHT-AND-STROKE-WIDTH.C1: The pre-order check fails an unfilled silkscreen stroke or text that prints with a line width under 0.15 mm, and a silkscreen text under 1.0 mm high, the fabricator's published legend minimums held in one place in board_check.py with their source, a line naming the item, its layer, its position, the stated figure, the minimum and the name of the figure it reads, the rules being silk_text_height and silk_line_width and the figures SILK_TEXT_HEIGHT_MM and SILK_LINE_WIDTH_MM; both rule names join ACCEPTABLE_WORKMANSHIP, whose count goes from nineteen to twenty-one, the test test_the_closed_set_is_nineteen_names_and_side_fiducials_is_not_one_of_them keeping its name with its assertion updated to 21. A filled shape is not judged by the line-width rule, hidden text is skipped, and a text with no stated thickness is read at KiCad's default thickness. A design's workmanship acceptance record states an acceptance whose scope is that figure name, with a count and its reason, and the check passes up to the count; the check's other rules and its report form are unchanged. Tests build a synthetic design with a text under the height, an unfilled stroke under the width and a text under the width, and show each fails with the stated line; show a filled shape at 0.10 mm, a hidden text and a text with no stated thickness at the default pass; and show a text under the height passes with the stated acceptance and everything at the minimums passes, each in the report's text. Out of scope: silkscreen clearance to pads and edges, which the layout rule check reports, and any change to a board's silkscreen.
        self.assertCaught(*self.FAULTS)
        found = outcomes()
        for name, rule in self.FAULTS.items():
            with self.subTest(fault=name):
                line = found[name][1]
                self.assertEqual(line.split(" | ")[2], rule)
                self.assertRegex(line.split(" | ")[3], r"\(\d+(\.\d+)?, \d+(\.\d+)?\) mm")


class TheDecouplingAndSilkscreenRules(Proved):
    # SOL-BOARD-METHOD-FOLLOWABLE-AND-MACHINE-FREE.C3: Each rule the method proof design's review adds fails on a fault seeded for it and passes the clean design
    """A via between a decoupling capacitor and the pin it decouples, and a
    reference designator off the silkscreen each fail on a fault seeded for it
    in a throwaway copy of the gate's proof design.
    """

    FAULTS = {"a via between a decoupling capacitor's supply pad and the pin it decouples": "decoupling_via",
              "an integrated circuit with netted pads and no pad typed as a power pin on a design not marked not for manufacture": "decoupling_pintype",
              "an in-list category on an integrated circuit with a pad typed power input": "decoupling_pintype",
              "a category outside the list on an integrated circuit with netted pads and none typed power": "decoupling_pintype",
              "a reference designator on the fabrication layer": "reference_off_silkscreen",
              "a part with no reference text": "reference_off_silkscreen",
              "a reference designator inside a part's courtyard": "designator_astray"}

    def test_each_rule_fails_on_its_seeded_fault_and_names_where(self):
        # SOL-BOARD-REVIEW-LOOP-PROPORTIONATE.C5: Each of the three designs under hardware/proof passes the rule before it lands, and a seeded fault shows it fails.
        # SOL-BOARD-METHOD-FOLLOWABLE-AND-MACHINE-FREE.C3: Each rule the method proof design's review adds fails on a fault seeded for it and passes the clean design
        self.assertCaught(*self.FAULTS)
        found = outcomes()
        for name, rule in self.FAULTS.items():
            with self.subTest(fault=name):
                fields = found[name][1].split(" | ")
                self.assertEqual(fields[2], rule)
                self.assertRegex(fields[3], r"\(\d+(\.\d+)?, \d+(\.\d+)?\) mm")
        self.assertEqual({fault[2] for fault in board_prove.FAULTS if fault[0] in self.FAULTS}, set(self.FAULTS.values()))



class TheTestPadCourtyardRule(Proved):
    """A test point seeded inside a part's courtyard fails the rule in a throwaway copy of the gate's proof design."""

    FAULT = "a test point seeded inside a part's courtyard"

    def test_the_rule_fails_on_its_seeded_fault_and_names_the_test_point_the_part_and_the_distances(self):
        # SOL-PRE-ORDER-CHECK-TEST-POINT-COURTYARD-DISTANCE.C2: Show the rule fail on a test point seeded inside a part's courtyard and closer than the distance, in a throwaway design built outside the repository, and pass the clean design.
        self.assertCaught(self.FAULT)
        fields = outcomes()[self.FAULT][1].split(" | ")
        self.assertEqual(fields[2], "test_point_courtyard")
        self.assertEqual(fields[3], "pad 1 of TP9 at (20, 10) mm")
        for words in ("TEST-5", "test point TP9", "0 mm from the F.CrtYd courtyard of R1", "requires 1 mm", "move TP9 or R1"):
            self.assertIn(words, fields[4])
        self.assertEqual([fault[2] for fault in board_prove.FAULTS if fault[0] == self.FAULT], ["test_point_courtyard"])



class TheTrackedDesignsPassTheTestPadCourtyardRule(unittest.TestCase):
    """Every design the repository tracks passes the rule, and states its figure."""

    DESIGNS = ("circuit-review-proof", "gate-proof", "method-proof", "record-keys-proof", "review-proof")

    def test_every_tracked_design_passes_and_reports_the_figure(self):
        # SOL-PRE-ORDER-CHECK-TEST-POINT-COURTYARD-DISTANCE.C1: Every design the repository tracks passes it.
        # the machine's own design is held by the whole-repository check and its own tests, not by this list of proof designs
        tracked = {path for path in subprocess.run(["git", "ls-files", "*.kicad_pro"], cwd=board_prove.REPO, capture_output=True,
                                                   text=True, check=True).stdout.split() if path.startswith("hardware/proof/")}
        self.assertEqual(tracked, {f"hardware/proof/{name}/{name}.kicad_pro" for name in self.DESIGNS})
        for name in self.DESIGNS:
            with self.subTest(design=name), tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
                seed = board_prove.prepare(scratch, f"hardware/proof/{name}", name)
                status, lines, stderr = board_prove.check(seed, KICAD_CLI)
                self.assertNotEqual(status, 2, stderr)
                self.assertFalse([line for line in lines if "test_point_courtyard" in line or "TEST_COURTYARD_MM" in line
                                  and line.startswith("VIOLATION")], lines)
                figure = [line for line in lines if line.startswith("FIGURE") and "TEST-5 test point to courtyard" in line]
                self.assertEqual(len(figure), 1, lines)
                self.assertIn("| TEST_COURTYARD_MM | 1 mm at least from a test point's pad to the courtyard of any other part", figure[0])



class TheFiducialAndPolarityMarkRules(Proved):
    """Each seeded in a throwaway copy of the gate's proof design, the faults fail the rule that names them."""

    FAULTS = {
        "a side with surface-mount parts and two fiducials": ("side_fiducials", "the front side (F.Cu)",
                                                             ("MFG-10", "the front side has 1 surface-mount parts and 2 fiducials", "add 1 or more")),
        "a polarised part with no mark at its first pin": ("polarity_mark", "R2 pad 1 at (45, 10) mm",
                                                          ("R2 is not marked at pad 1", "draws nothing on F.SilkS")),
        "a polarised capacitor named only by its symbol with no mark": ("polarity_mark", "R2 pad 1 at (45, 10) mm",
                                                                        ("R2 is not marked at pad 1", "draws nothing on F.SilkS")),
        "a plated through-hole polarised part with no mark": ("polarity_mark", "R2 pad 1 at (45, 10) mm",
                                                              ("R2 is not marked at pad 1", "draws nothing on F.SilkS")),
        "a plated through-hole polarised part with no pad numbered 1 and holes a turn maps onto themselves": (
            "polarity_mark", "R2 at (45, 10) mm", ("R2 has no pad numbered 1", "its holes map onto themselves when turned")),
        "a polarity mark on the wrong side of the part": ("polarity_mark", "R2 pad 1 at (45, 10) mm",
                                                         ("R2 is not marked at pad 1", "no graphic on F.SilkS nearer pad 1")),
        "a symmetric outline on a symmetric pad pattern": ("polarity_mark", "R2 pad 1 at (45, 10) mm",
                                                          ("the silkscreen of R2 looks the same", "so that pad 1 moves")),
    }

    def test_each_rule_fails_on_its_seeded_fault_and_names_the_rule_the_design_and_the_item(self):
        # SOL-PRE-ORDER-CHECK-FIDUCIALS-AND-POLARITY-MARKS.C4: The on-demand seeded-fault proof introduces into a copy of a throwaway design, outside the tracked tree, a side with surface-mount parts and fewer than three fiducials, a polarised part with no silkscreen mark nearer pad one, a polarised capacitor named only by its symbol with no mark, a mark on the wrong side of the part, and a part on a pad pattern with a symmetry whose silkscreen outline is unchanged by it, and requires the check to fail each
        # SOL-PRE-ORDER-CHECK-FIDUCIALS-AND-POLARITY-MARKS.C3: A failure of any rule in this leaf is reported with the rule's name, the design, and the offending item
        self.assertCaught(*self.FAULTS)
        for fault, (rule, item, words) in self.FAULTS.items():
            with self.subTest(fault=fault):
                fields = outcomes()[fault][1].split(" | ")
                self.assertEqual(fields[1], "hardware/proof/gate-proof/gate-proof.kicad_pro")
                self.assertEqual((fields[2], fields[3]), (rule, item))
                for word in words:
                    self.assertIn(word, fields[4])
                self.assertEqual([entry[2] for entry in board_prove.FAULTS if entry[0] == fault], [rule])


    HOLES_FAULT = "a plated through-hole polarised part with no pad numbered 1 and holes a turn maps onto themselves"

    def test_the_seeded_part_with_no_pad_numbered_one_and_self_mapping_holes_is_caught_with_its_reason(self):
        # SOL-PRE-ORDER-CHECK-POLARITY-MARK-SKIPS-A-PART-WHOSE-HOLES-FIX-ITS-ORIENTATION.C9: The seeded-fault harness holds a row on the throwaway proof design that renames a polarised through-hole part's pads from numbers to names so that no pad is numbered 1, on a part whose holes a turn maps onto themselves, and the check reports polarity_mark
        self.assertCaught(self.HOLES_FAULT)
        fields = outcomes()[self.HOLES_FAULT][1].split(" | ")
        self.assertEqual((fields[2], fields[3]), ("polarity_mark", "R2 at (45, 10) mm"))
        self.assertIn("its holes map onto themselves when turned", fields[4])
        self.assertEqual([entry[2] for entry in board_prove.FAULTS if entry[0] == self.HOLES_FAULT], ["polarity_mark"])


class AnUnparseableSchematicFailsTheDesignWhichSwitchesOffPolarisationBySymbol(Copy):
    def test_a_schematic_kicad_cannot_read_fails_the_design_naming_the_schematic(self):
        # SOL-PRE-ORDER-CHECK-FIDUCIALS-AND-POLARITY-MARKS.C2: The fiducial rule and the polarity-mark rule are added to the existing pre-order check as further rules, each reading only the design's files
        # Without the netlist the polarity rule knows no symbol or pin name, so the design must fail rather than pass on pads alone.
        self.seed.write(".kicad_sch", "(kicad_sch (version")
        status, lines = self.check()
        self.assertEqual(status, 1, lines)
        schematic = f"hardware/proof/gate-proof/{board_prove.NAME}.kicad_sch"
        self.assertTrue([v for v in self.violations(lines) if v[2] == "design_unreadable" and v[3] == schematic], lines)



class TheTrackedDesignsPassTheFiducialAndPolarityMarkRules(unittest.TestCase):
    """Every design the repository tracks passes the two rules, and the report states the fiducial rule's count."""

    DESIGNS = TheTrackedDesignsPassTheTestPadCourtyardRule.DESIGNS

    def test_every_tracked_design_passes_and_reports_the_count(self):
        # SOL-PRE-ORDER-CHECK-FIDUCIALS-AND-POLARITY-MARKS.C5: Every design git tracks passes the fiducial rule and the polarity-mark rule
        for name in self.DESIGNS:
            with self.subTest(design=name), tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
                seed = board_prove.prepare(scratch, f"hardware/proof/{name}", name)
                status, lines, stderr = board_prove.check(seed, KICAD_CLI)
                self.assertNotEqual(status, 2, stderr)
                self.assertEqual([line for line in lines if line.startswith("VIOLATION") and (
                    "| side_fiducials |" in line or "| polarity_mark |" in line)], [])
                figure = [line for line in lines if line.startswith("FIGURE") and "MFG-10 fiducials on a side" in line]
                self.assertEqual(len(figure), 1, lines)
                self.assertIn("3 fiducials at least on each side that carries assembled surface-mount parts", figure[0])



STATEMENT = (
    "assembler_fiducials:\n"
    "  reason: \"the assembler adds the marks for its economic process\"\n"
    "  source: \"none -- a synthetic source\"\n"
    "  accepted_by: \"Test Owner\"\n"
    "  accepted_on: \"2026-01-02\"\n"
    "synthetic: true")


class TheCheckReadsTheOwnersAssemblerFiducialsStatement(unittest.TestCase):
    """The whole check, run on a throwaway copy of the proof design, takes a signed statement's word for a side short of fiducials and calls a stale one stale."""

    NAME = "gate-proof"

    def run_check(self, seeded):
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch, f"hardware/proof/{self.NAME}", self.NAME)
            if seeded:
                board_prove.fiducials_short(seed)
            seed.replace("board-rules.yaml", "synthetic: true", STATEMENT)
            status, lines, stderr = board_prove.check(seed, KICAD_CLI)
        self.assertNotEqual(status, 2, stderr)
        return status, lines

    def test_a_signed_statement_turns_the_violation_into_a_reported_acceptance(self):
        # SOL-HEATER-WALL-BOARD-SURFACE-MOUNT-PARTS-ARE-FITTED-BY-THE-ASSEMBLER.C1: the board's fiducial rule carries a signed exception (the whole check, as the report prints it)
        status, lines = self.run_check(seeded=True)
        self.assertEqual([line for line in lines if line.startswith("VIOLATION") and "| side_fiducials |" in line], [], lines)
        accepted = [line for line in lines if line.startswith("ACCEPTED") and "| side_fiducials |" in line]
        self.assertEqual(len(accepted), 1, lines)
        self.assertIn("the front side has 1 surface-mount parts and 2 fiducials", accepted[0])
        self.assertIn("Test Owner on 2026-01-02", accepted[0])

    def test_a_statement_on_a_board_that_needs_none_fails_as_stale(self):
        # SOL-HEATER-WALL-BOARD-SURFACE-MOUNT-PARTS-ARE-FITTED-BY-THE-ASSEMBLER.C1: the board's fiducial rule carries a signed exception (a statement excusing nothing fails the board)
        status, lines = self.run_check(seeded=False)
        stale = [line for line in lines if line.startswith("VIOLATION") and "| side_fiducials |" in line]
        self.assertEqual(len(stale), 1, lines)
        self.assertIn("is stale; remove it", stale[0])
        self.assertEqual(status, 1)


TOOLING_FIGURES = (
    "assembly_tooling_holes:\n"
    "  read_on: 2026-11-29\n"
    "  source: https://example.invalid/tooling\n"
    "  diameter_mm: {mm: 1.152, citation: {section: s, limit: l, condition: c}}\n"
    "  mask_expansion_mm: {mm: 0.148, citation: {section: s, limit: l, condition: c}}\n"
    "  min_count: {count: 2, citation: {section: s, limit: l, condition: c}}\n"
    "  max_count: {count: 3, citation: {section: s, limit: l, condition: c}}\n"
    "processes:\n")
TOOLING_STATEMENT = (
    "assembler_tooling_holes:\n"
    "  reason: \"the assembler adds the holes for its economic process\"\n"
    "  source: \"none -- a synthetic source\"\n"
    "  accepted_by: \"Test Owner\"\n"
    "  accepted_on: \"2026-11-28\"\n"
    "synthetic: true")


class TheCheckReadsTheAssemblyDeclarationAndRunsTheToolingHoleRules(unittest.TestCase):
    """The whole check, run on a throwaway copy of the proof design, reads each board's assembly service and holds an economic board to its tooling holes."""

    NAME = "gate-proof"

    def run_check(self, *edits):
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch, f"hardware/proof/{self.NAME}", self.NAME)
            for edit in edits:
                edit(seed)
            status, lines, stderr = board_prove.check(seed, KICAD_CLI)
        self.assertNotEqual(status, 2, stderr)
        return status, lines

    @staticmethod
    def economic(seed):
        seed.replace("board-rules.yaml", "service: none", "service: economic")

    @staticmethod
    def figures(seed):
        seed.replace_shared("hardware/proof/manufacturer-limits.yaml", "processes:\n", TOOLING_FIGURES)

    @staticmethod
    def tooling(lines):
        return [line for line in lines if line.startswith(("VIOLATION", "ACCEPTED")) and ("| tooling_holes |" in line or "| tooling_hole_clearance |" in line)]

    def test_a_board_declaring_no_assembly_service_is_held_to_no_tooling_holes_and_prints_no_tooling_figure(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        status, lines = self.run_check()
        self.assertEqual(self.tooling(lines), [], lines)
        self.assertEqual([line for line in lines if "MFG-13" in line], [])

    def test_an_economic_board_whose_limits_record_states_no_tooling_figures_fails_naming_the_record(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        status, lines = self.run_check(self.economic)
        found = self.tooling(lines)
        self.assertEqual(len(found), 1, lines)
        self.assertIn("hardware/proof/manufacturer-limits.yaml", found[0])
        self.assertIn("states no assembly_tooling_holes", found[0])
        self.assertEqual(status, 1)

    def test_an_economic_board_with_the_figures_and_no_hole_fails_and_prints_the_figure_line(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        status, lines = self.run_check(self.economic, self.figures)
        found = self.tooling(lines)
        self.assertEqual(len(found), 1, lines)
        self.assertIn("carries 0 conforming tooling holes in corner regions, fewer than the 2 the assembler asks for", found[0])
        figure = [line for line in lines if line.startswith("FIGURE") and "MFG-13 tooling holes" in line]
        self.assertEqual(len(figure), 1, lines)
        for words in ("2 or 3 non-plated holes of 1.152 mm", "0.148 mm solder-mask expansion", "https://example.invalid/tooling", "2026-11-29"):
            self.assertIn(words, figure[0])

    def test_a_signed_statement_takes_the_lack_and_is_reported_as_accepted_and_one_on_a_board_declaring_none_is_misplaced(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C4: A statement that the order relies on the assembler adding tooling holes is the board rules record's mapping assembler_tooling_holes, of exactly reason, source (the assembler's published words it rests on, with the page and the date read), accepted_by and accepted_on; the pre-order check rejects a statement with any of these missing or blank, one signed by a placeholder, one signed for a date later than the run, one on a board whose holes already meet the specification, and one on a board not declared for the economy service, and accepts one complete on an economy-service board that has no conforming set of holes, reporting it as an accepted line with its reason, source and signature. An accepted statement never excuses a tooling hole that is malformed or too near copper. Out of scope: the content of the assembler's own pages beyond the words the statement quotes.
        def statement(seed):
            seed.replace("board-rules.yaml", "synthetic: true", TOOLING_STATEMENT)
        status, lines = self.run_check(self.economic, self.figures, statement)
        self.assertEqual([line for line in self.tooling(lines) if line.startswith("VIOLATION")], [], lines)
        accepted = [line for line in self.tooling(lines) if line.startswith("ACCEPTED")]
        self.assertEqual(len(accepted), 1, lines)
        self.assertIn("accepted by Test Owner on 2026-11-28", accepted[0])
        status, lines = self.run_check(statement)
        found = self.tooling(lines)
        self.assertEqual(len(found), 1, lines)
        self.assertIn("declares the assembly service none", found[0])
        self.assertIn("misplaced", found[0])

    def test_a_board_declaring_none_whose_parts_specification_gives_a_part_to_the_assembler_fails_naming_the_position(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        def assembler_part(seed):
            seed.replace("parts-specification.yaml", 'lcsc: "C9000001"', 'lcsc: "C9000001"\n    fitted_by: assembler')
        status, lines = self.run_check(assembler_part)
        found = self.tooling(lines)
        self.assertEqual(len(found), 1, lines)
        self.assertIn("board-rules.yaml assembly.service", found[0])
        self.assertIn("fitted_by assembler", found[0])
        self.assertEqual(status, 1)


class TheCleanDesignStatesTheFiguresOfTheDecouplingAndSilkscreenRules(SharedCopy):
    # SOL-BOARD-METHOD-FOLLOWABLE-AND-MACHINE-FREE.C3: Each rule the method proof design's review adds fails on a fault seeded for it and passes the clean design
    """The report states the two inherent zeros, and how much of the layout the decoupling rule measured."""

    def test_the_inherent_zeros_are_stated_and_the_clean_design_passes_the_two_rules(self):
        # SOL-BOARD-REVIEW-LOOP-PROPORTIONATE.C5: Each of the three designs under hardware/proof passes the rule before it lands, and a seeded fault shows it fails.
        # SOL-BOARD-METHOD-FOLLOWABLE-AND-MACHINE-FREE.C3: Each rule the method proof design's review adds fails on a fault seeded for it and passes the clean design
        status, lines = self.check()
        self.assertEqual(status, 0, lines)
        design = "hardware/proof/gate-proof/gate-proof.kicad_pro"
        self.assertIn(f"FIGURE | {design} | DECOUPLE-6 via in the decoupling path | none, inherent zero | 0 vias between a "
                      "decoupling capacitor's supply pad and the pin it decouples", lines)
        self.assertIn(f"FIGURE | {design} | MFG-7 reference on silkscreen | none, inherent zero | 0 references off a silkscreen "
                      "layer or hidden", lines)
        self.assertIn(f"FIGURE | {design} | MFG-9 designator beside its part | none, inherent zero | 0 designators inside a "
                      "part's courtyard or nearer another part than their own", lines)
        self.assertIn(f"FIGURE | {design} | DECOUPLE-6 decoupling paths measured | the layout's pad pin types | 0 paths of 0 "
                      "circuits with a supply pin", lines)


class TheMainsToMainsRules(Proved):
    """Each failure of the spacing between conductors at different mains potentials fails on a fault seeded for it in a throwaway copy of a proof design."""

    #: The seeded faults the proof must hold, each with the rule that must report it and the words its line must carry.
    FAULTS = {
        "a record lacking the terminal clearance of its mains_to_mains": ("separation_basis", "hardware/proof/record-keys-proof/record-keys-proof.kicad_pro",
                                                                          ("mains_to_mains.terminal_clearance_mm", "lacks terminal_clearance_mm")),
        "a signed mains-to-mains clearance below the floor the table rows give": ("separation_floor", "hardware/proof/gate-proof/gate-proof.kicad_pro",
                                                                                   ("mains_to_mains.clearance_mm is 0.5 mm", "below the 0.6 mm floor")),
        "a project with no MAINS_ENTRY declaration": ("mains_declaration", "hardware/proof/gate-proof/gate-proof.kicad_pro",
                                                      ("text_variables.MAINS_ENTRY", "MAINS_ENTRY is not set")),
        "a Mains track nearer a Mains track of another net than the signed clearance": ("clearance", "hardware/proof/gate-proof/gate-proof.kicad_pro",
                                                                                          ("/MAINS_N", "/MAINS_L", "signed mains-to-mains spacing")),
        "a Mains track nearer a Mains track of another net than the signed creepage, clear of the clearance": (
            "creepage", "hardware/proof/gate-proof/gate-proof.kicad_pro", ("/MAINS_N", "/MAINS_L", "signed mains-to-mains spacing")),
        "a Mains track nearer a Mains_Entry track than the signed creepage ahead of the fuse": (
            "creepage", "hardware/proof/gate-proof/gate-proof.kicad_pro", ("/MAINS_N", "/MAINS_L", "signed creepage ahead of the fuse")),
        "a signed creepage below the creepage ahead of the fuse with no downstream_basis": (
            "separation_basis", "hardware/proof/gate-proof/gate-proof.kicad_pro", ("mains_to_mains.creepage_mm", "holds no downstream_basis")),
        "a pair held at reinforced inside the mains-to-low-voltage figures": ("clearance", "hardware/proof/gate-proof/gate-proof.kicad_pro",
                                                                              ("/MAINS_N", "/MAINS_L", "net pair held at reinforced")),
    }

    def test_each_new_failure_is_caught_on_a_seeded_fault_under_the_rule_named_for_it(self):
        # SOL-PRE-ORDER-CHECK-HOLDS-MAINS-TO-MAINS-SPACING.C6: The on-demand seeded-fault proof gains one row for each failure above (a record missing a key, a figure below its floor, an invalid declaration, a clearance fault, a creepage fault, an ahead-of-fuse fault, a creepage below the ahead-of-fuse figure with no downstream_basis and a held_at_reinforced pair closer than the mains-to-low-voltage figures), made in a copy outside the tracked tree, each caught under the rule named for it; the rows join the proof's required-names dictionary. A rule unchanged by this leaf has no row added. Rules this leaf does not touch are out of scope and get no row.
        self.assertCaught(*self.FAULTS)
        found = outcomes()
        for name, (rule, design, words) in self.FAULTS.items():
            with self.subTest(fault=name):
                fields = found[name][1].split(" | ")
                self.assertEqual((fields[1], fields[2]), (design, rule))
                for word in words:
                    self.assertIn(word, found[name][1])
                self.assertEqual([entry[2] for entry in board_prove.FAULTS if entry[0] == name], [rule])



class TheMainsToMainsRowsOfTheProof(unittest.TestCase):
    """The rows the proof holds for the spacing between conductors at different mains potentials, read without running it."""

    def test_the_proof_holds_a_row_for_each_of_the_eight_failures_and_for_no_rule_this_leaf_leaves_alone(self):
        # SOL-PRE-ORDER-CHECK-HOLDS-MAINS-TO-MAINS-SPACING.C6: The on-demand seeded-fault proof gains one row for each failure above (a record missing a key, a figure below its floor, an invalid declaration, a clearance fault, a creepage fault, an ahead-of-fuse fault, a creepage below the ahead-of-fuse figure with no downstream_basis and a held_at_reinforced pair closer than the mains-to-low-voltage figures), made in a copy outside the tracked tree, each caught under the rule named for it; the rows join the proof's required-names dictionary. A rule unchanged by this leaf has no row added. Rules this leaf does not touch are out of scope and get no row.
        rows = [fault for fault in board_prove.FAULTS if fault[1].startswith("mains to mains:")]
        self.assertEqual(sorted(fault[0] for fault in rows), sorted(TheMainsToMainsRules.FAULTS))
        self.assertEqual(len(rows), 8)
        # each is seeded in a copy of a proof design outside the tracked tree: the keys' own proof design for a missing key, else the gate's
        self.assertEqual({board_prove.target_of(fault) for fault in rows}, {(board_prove.DESIGN, board_prove.NAME), board_prove.KEYS_TARGET})
        # and the rules the leaf did not touch, the separation floor and the mounting holes, keep exactly the rows they had
        self.assertEqual(len([fault for fault in board_prove.FAULTS if fault[1].startswith("separation floor:")]), 4)
        self.assertEqual(len([fault for fault in board_prove.FAULTS if fault[1].startswith("mounting holes:")]), 5)
