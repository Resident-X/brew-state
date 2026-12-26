"""Tests for the surface-path check that counts part bodies: synthetic boards, body tables and basis records in a temporary folder.

Every board is 30 mm by 20 mm with a mains pad whose right edge is at x 10 and a low-voltage pad further right. A slot
cut between them from the top edge to near the bottom edge makes the way over the bare board long; what stands on the
board makes it short. The places are multiples of the 0.1 mm grid, so that each distance can be summed by hand.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))
sys.path.insert(0, TESTS)

import footprint_audit_fixtures as parts  # noqa: E402
import layout_tool_fixtures as fixtures  # noqa: E402
import surface_paths  # noqa: E402

UNIT_READS = {
    "paths": [
        "hardware/tools/surface_paths_solver.c",
    ],
    "tools": [
        "cc",
        "python",
    ],
}

MAINS, OTHER, LOW = "/MAINS_A", "/MAINS_B", "/SENSE"
PROJECT = {"net_settings": {"classes": [], "netclass_assignments": {MAINS: "Mains", "/MAINS_IN": ["Mains", "Mains_Entry"]},
                            "netclass_patterns": [{"netclass": "Mains", "pattern": "/MAINS_B*"}]}}
BASIS = """mains_to_low_voltage: {clearance_mm: 8.0, creepage_mm: 10.0}
mains_to_mains:
  clearance_mm: 1.5
  creepage_mm: 2.6
  creepage_ahead_of_fuse_mm: 3.0
  held_at_reinforced: [[/MAINS_A, /MAINS_B2]]
pollution_degree: 2
"""


def pad(number: str, x: float, y: float, net: str, size=(1.0, 1.0)) -> str:
    return (f'(pad "{number}" smd rect (at {x} {y}) (size {size[0]} {size[1]}) (layers "F.Cu" "F.Mask")'
            + (f' (net "{net}")' if net else "") + ")")


def part(reference: str, name: str, x: float, y: float, *pads: str, angle: float = 0.0, attributes: str = "(attr smd)", layer: str = "F.Cu") -> str:
    return parts.footprint(reference, name, x, y, angle=angle, layer=layer, items=[attributes, *pads])


def cut(x0: float, y0: float, x1: float, y1: float) -> str:
    return f'(gr_rect (start {x0} {y0}) (end {x1} {y1}) (stroke (width 0.05) (type default)) (fill no) (layer "Edge.Cuts"))'


def body(x0: float, y0: float, x1: float, y1: float, stand_off="0", **more) -> dict:
    """A body table entry with its surface mapping; `more` gives dimensions, leads or height."""
    surface = {"source": "a synthetic maker drawing", "stand_off": stand_off,
               "bodies": [{"name": "body", "x0": x0, "y0": y0, "x1": x1, "y1": y1, "height": more.pop("height", 4)}], **more}
    return {"kind": "test part", "source": "a synthetic maker drawing", "surface": surface,
            "rects": [{"name": "body", "x0": -1, "y0": -1, "x1": 1, "y1": 1, "height_mm": 4}]}


OUTLINE = cut(0, 0, 30, 20)
#: A pad in the mains net with its right edge at x 10, and one in the low-voltage net with its left edge at x 17; each stands
#: in a footprint of its own whose recorded body lies away from the other.
MAINS_PAD = part("T1", "test:Tab", 9.5, 5, pad("1", 0, 0, MAINS))
LOW_PAD = part("T2", "test:Pin", 17.5, 5, pad("1", 0, 0, LOW))
SMALL = {"test:Tab": body(-0.3, -0.3, 0.3, 0.3), "test:Pin": body(-0.3, -0.3, 0.3, 0.3)}


class SurfacePaths(fixtures.Work):
    @classmethod
    def setUpClass(cls):
        """The solver is built once for a class, by the check's own build, and each run of the check is given it."""
        super().setUpClass()
        folder = tempfile.TemporaryDirectory(prefix="surface-paths-test-")
        cls.addClassCleanup(folder.cleanup)
        cls.build = staticmethod(surface_paths.build_solver)
        built = surface_paths.build_solver(os.environ.get("CC", "cc"), folder.name)
        stand_in = mock.patch.object(surface_paths, "build_solver", return_value=built)
        stand_in.start()
        cls.addClassCleanup(stand_in.stop)

    def arguments(self, items, table, *more, basis=BASIS, project=None):
        """The command line for a board of `items`, its body table and basis written to the scratch folder."""
        text = fixtures.board_text([OUTLINE, *items])
        return ["--board", self.write("b.kicad_pcb", text), "--project", self.write("b.kicad_pro", json.dumps(project or PROJECT)),
                "--bodies", self.write("bodies.yaml", json.dumps({"footprints": table})), "--basis", self.write("basis.yaml", basis),
                "--jobs", "1", *more]

    def measured(self, items, table, *more, **options):
        """(exit status, report) of the check at the nominal sizes unless `more` says otherwise."""
        return self.run_json(surface_paths.main, *self.arguments(items, {**SMALL, **table}, *(more or ("--sizes", "nominal")), **options))

    def places(self, report, kind="mains to low voltage"):
        return {(place["from"], place["to"]): place for place in report["places"] if place["kind"] == kind}

    def passes(self, items, table, *more, **options):
        status, report = self.measured(items, table, *more, **options)
        self.assertEqual((status, report["result"], report["under"], report["unjudged"]), (0, "PASS", 0, []), report)
        return report

    def fails(self, items, table, pair, length, bodies, *more, **options):
        """The board fails at `pair` alone, by a path of `length` across `bodies`."""
        status, report = self.measured(items, table, *more, **options)
        self.assertEqual((status, report["result"], report["unjudged"]), (1, "FAIL", []), report)
        under = {(place["from"], place["to"]): place for place in report["places"] if place["under"]}
        self.assertEqual(set(under), {pair})
        place = under[pair]
        self.assertEqual(place["bodies"], bodies)
        self.assertAlmostEqual(place["limits_mm"] if "limits" in more or "both" in more else place["nominal_mm"], length, delta=0.1)
        return place, report

    def refused(self, words, items=(MAINS_PAD, LOW_PAD), table=None, *more, **options):
        """Both forms of output refuse the input with status 2 and a CANNOT RUN naming `words`."""
        argv = self.arguments(items, {**SMALL, **(table or {})}, *more, **options)
        self.refused_argv(words, argv)

    def refused_argv(self, words, argv):
        for form in ("text", "json"):
            errors, out = io.StringIO(), io.StringIO()
            with contextlib.redirect_stderr(errors):
                status = surface_paths.main(argv + ["--format", form], out=out)
            self.assertEqual(status, 2)
            self.assertTrue(errors.getvalue().startswith("CANNOT RUN | "), errors.getvalue())
            self.assertIn(words, errors.getvalue())
            if form == "json":
                found = json.loads(out.getvalue())
                self.assertEqual((found["result"], found["places"]), ("CANNOT RUN", []))
                self.assertIn(words, found["detail"])
            else:
                self.assertEqual(out.getvalue(), "")


#: A slot from the board's top edge to 2 mm above its bottom one, from x 12 to x 16.
SLOT = cut(12, 0.5, 16, 18)


class OneBody(SurfacePaths):
    """A body resting on the board beside the slot, reaching over it."""

    def board(self, end: float):
        return [SLOT, MAINS_PAD, LOW_PAD, part("U1", "test:Block", 11, 5)], {"test:Block": body(-0.5, -1, round(end - 11, 3), 1)}

    def test_the_bare_slot_keeps_the_pads_apart(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: a synthetic board that passes: the same slot with no body over it.
        report = self.passes([SLOT, MAINS_PAD, LOW_PAD], {})
        self.assertEqual(report["places"], [])

    def test_a_body_that_ends_0_9_mm_short_of_the_far_side_of_the_slot_bridges_it(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm, between a body and the board: one that fails under a single body.
        place, _ = self.fails(*self.board(15.1), ("T1.1", "T2.1"), 7.0, ["U1"])
        self.assertEqual(place["from_net"], MAINS)
        self.assertEqual(place["to_net"], LOW)
        self.assertEqual(place["figure_mm"], 10.0)

    def test_a_body_that_ends_exactly_1_mm_short_does_not(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm: exactly 1 mm is not bridged.
        self.passes(*self.board(15.0))

    def test_a_body_that_ends_1_1_mm_short_does_not(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm: 1.1 mm is a near miss.
        self.passes(*self.board(14.9))

    def test_the_gap_crossed_follows_the_pollution_degree(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm: the gap is the one of the basis's pollution degree.
        self.passes(*self.board(15.1), basis=BASIS.replace("degree: 2", "degree: 1"))
        self.fails(*self.board(14.9), ("T1.1", "T2.1"), 7.0, ["U1"], "--sizes", "nominal", basis=BASIS.replace("degree: 2", "degree: 3"))

    def test_a_body_on_the_back_bridges_the_slot_too(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It covers the whole board: a part on the back bridges the slot as one on the front does.
        table = {"test:Block": body(-4.1, -1, 0.5, 1)}  # the table draws a part as its front is seen, so x turns over on the back
        back = lambda reference, name, x, *pads: part(reference, name, x, 5, *(each.replace("F.", "B.") for each in pads), layer="B.Cu")
        items = [SLOT, back("T1", "test:Tab", 9.5, pad("1", 0, 0, MAINS)), back("T2", "test:Pin", 17.5, pad("1", 0, 0, LOW)),
                 back("U1", "test:Block", 11)]
        self.fails(items, table, ("T1.1", "T2.1"), 7.0, ["U1"])

    def test_a_poured_area_is_copper_a_path_can_end_on(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It also takes in the ground pours, which the pre-order check's creepage pass leaves out.
        pour = ('(zone (net "/SENSE") (layer "F.Cu") (uuid "00000000-0000-4000-8000-000000000001") (name "P") (hatch edge 0.5) '
                '(connect_pads (clearance 0.5)) (min_thickness 0.25) (filled_areas_thickness no) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5)) '
                '(polygon (pts (xy 17 3) (xy 20 3) (xy 20 7) (xy 17 7))) (filled_polygon (layer "F.Cu") (pts (xy 17 3) (xy 20 3) (xy 20 7) (xy 17 7))))')
        items, table = self.board(15.1)
        items[2] = pour
        self.fails(items, table, ("T1.1", LOW), 7.0, ["U1"])


class TwoBodies(SurfacePaths):
    """Two bodies side by side over the slot, each resting on its own side of it."""

    def board(self, gap: float):
        items = [SLOT, MAINS_PAD, LOW_PAD, part("U1", "test:Left", 11, 5), part("U2", "test:Right", 17, 5)]
        return items, {"test:Left": body(-0.5, -1, 2.5, 1), "test:Right": body(round(13.5 + gap - 17, 3), -1, -0.5, 1)}

    def test_two_bodies_0_9_mm_apart_bridge_the_slot_and_neither_does_alone(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: between two bodies side by side: one that fails only across two neighbouring bodies.
        items, table = self.board(0.9)
        self.fails(items, table, ("T1.1", "T2.1"), 7.0, ["U1", "U2"])
        for left_out in (3, 4):
            self.passes(items[:left_out] + items[left_out + 1:], table)

    def test_two_bodies_1_mm_or_more_apart_do_not(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: between two bodies side by side: exactly 1 mm apart is not bridged, nor is 1.1 mm.
        for gap in (1.0, 1.1):
            with self.subTest(gap=gap):
                self.passes(*self.board(gap))

    def test_two_bodies_out_of_place_toward_each_other_close_the_gap(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: It puts each part out of place both ways along both axes: the gap two parts close between them counts at the limits.
        items, table = self.board(1.3)
        place, _ = self.fails(items, table, ("T1.1", "T2.1"), 7.0, ["U1", "U2"], "--sizes", "both")
        self.assertIsNone(place["nominal_mm"])
        moved = {name: found["out_of_place_mm"][0] for name, found in place["at_limits"].items()}
        self.assertEqual((moved["U1"], moved["U2"]), (0.2, -0.2))

    def test_a_gap_the_placement_error_leaves_at_1_mm_stays_open(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: by 0.2 mm if none is stated: a gap 1.4 mm wide is closed to exactly 1 mm and stays open, and closes at a larger stated error.
        items, table = self.board(1.4)
        self.passes(items, table, "--sizes", "both")
        self.fails(items, table, ("T1.1", "T2.1"), 7.0, ["U1", "U2"], "--sizes", "both", "--misplaced", "0.3")


class Leads(SurfacePaths):
    """A lead bent over the board toward the low-voltage pad: metal that ends nearer than its own pad does."""

    def board(self, end: float):
        """The lead of T1's pad leaves its body at 2 mm, runs out level, comes down and lies along the board to x `end`; T2's pad starts at x 22."""
        lead = {"pad": "1", "width": 0.6, "thickness": 0.2, "line": [[0, 0, 2.1], [0.5, 0, 2.1], [0.5, 0, 0.1], [round(end - 9.5, 3), 0, 0.1]]}
        return [MAINS_PAD, part("T2", "test:Pin", 22.5, 5, pad("1", 0, 0, LOW))], {"test:Tab": body(-2, -0.5, 0, 0.5, "0", leads=[lead])}

    def test_a_lead_bent_over_is_measured_from_its_end(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: bent leads as metal: a lead that ends 9.8 mm from low voltage fails where its pad, 12 mm off, passes.
        items, table = self.board(12.2)
        self.fails(items, table, ("T1.1", "T2.1"), 9.8, [])
        self.passes(items, {})

    def test_a_lead_exactly_at_the_figure_is_not_under_it(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: every path between mains and low voltage that then falls under 10.0 mm: a lead exactly 10.0 mm off is not under it, and is named as close.
        report = self.passes(*self.board(12.0))
        place = self.places(report)[("T1.1", "T2.1")]
        self.assertAlmostEqual(place["nominal_mm"], 10.0, delta=0.02)
        self.assertFalse(place["under"])

    def test_a_lead_just_over_the_figure_is_not_listed(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: every path between mains and low voltage that then falls under 10.0 mm: one 10.2 mm off is a near miss.
        self.assertEqual(self.passes(*self.board(11.8))["places"], [])

    def test_a_lead_at_its_longest_counts_at_the_limits_only(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: It takes the bodies and leads at the largest and smallest sizes.
        items, table = self.board(11.0)
        surface = table["test:Tab"]["surface"]
        surface["dimensions"] = {"R": [1.0, 1.4, 2.6]}
        surface["leads"][0]["line"][-1][0] = "R"
        place, _ = self.fails(items, table, ("T1.1", "T2.1"), 9.7, [], "--sizes", "both")
        self.assertIsNone(place["nominal_mm"])
        self.assertEqual(place["at_limits"]["T1"], {"sizes": {"R": "most"}, "out_of_place_mm": [0.2, 0.0]})


class StandOff(SurfacePaths):
    """A body over the slot from bank to bank, held off the board."""

    def board(self, stand_off, **more):
        return [SLOT, MAINS_PAD, LOW_PAD, part("U1", "test:Block", 14, 5)], {"test:Block": body(-3, -1, 3, 1, stand_off, **more)}

    def test_a_body_bridges_only_from_under_1_mm(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm, between a body and the board: 0.9 mm is crossed twice, 1.0 mm and 1.1 mm are not.
        self.fails(*self.board(0.9), ("T1.1", "T2.1"), 8.18, ["U1"])
        for stand_off in (1.0, 1.1):
            with self.subTest(stand_off=stand_off):
                self.passes(*self.board(stand_off))

    def test_the_makers_least_stand_off_is_tried(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: at the lowest and nominal stand-off their makers give: the lowest bridges where the nominal does not.
        items, table = self.board("A1", dimensions={"A1": [0.4, 1.2, 1.5]})
        place, _ = self.fails(items, table, ("T1.1", "T2.1"), 7.1, ["U1"], "--sizes", "both")
        self.assertIsNone(place["nominal_mm"])
        self.assertEqual(place["at_limits"]["U1"]["sizes"], {"A1": "least"})
        table["test:Block"]["surface"]["dimensions"] = {"A1": [1.0, 1.2, 1.5]}
        self.passes(items, table, "--sizes", "both")

    def test_the_path_across_a_parts_own_body_runs_from_lead_to_lead(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: The paths across each part's own body are included, leads counted as metal.
        lead = lambda number, side: {"pad": number, "width": 0.6, "thickness": 0.2, "line": [[f"{side}*3", 0, 2], [f"{side}*4", 0, 2], [f"{side}*4", 0, 0.1], [f"{side}*4.6", 0, 0.1]]}
        across = body(-3, -0.3, 3, 0.3, 0.4, leads=[lead("1", -1), lead("2", 1)])
        items = [cut(12, 0.5, 16, 18), part("U1", "test:Opto", 14, 5, pad("1", -5, 0, MAINS), pad("2", 5, 0, LOW))]
        place, _ = self.fails(items, {"test:Opto": across}, ("U1.1", "U1.2"), 6.0, ["U1"])
        self.assertEqual((place["from_part"], place["to_part"]), ("U1", "U1"))


class NotRecorded(SurfacePaths):
    """A part whose body or stand-off the table does not hold is named, and never passed in silence."""

    def board(self, end: float = 16.0):
        yard = f'(fp_rect (start -3 -1) (end {round(end - 14, 3)} 1) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))'
        return [SLOT, MAINS_PAD, LOW_PAD, part("U1", "test:Unknown", 14, 5, pad("1", -2.5, 0, MAINS), yard)]

    def lines(self, items, table):
        return self.run_tool(surface_paths.main, *self.arguments(items, {**SMALL, **table}, "--sizes", "nominal"))

    def test_a_part_with_no_recorded_body_on_a_path_is_unjudged(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It covers the whole board: a part with no recorded body on a path is named and fails the check, in text and in JSON.
        status, report = self.measured(self.board(), {})
        self.assertEqual((status, report["result"]), (1, "FAIL"))
        self.assertEqual([(each["part"], each["footprint"], each["lacks"]) for each in report["unjudged"]], [("U1", "test:Unknown", ["its body is not recorded"])])
        self.assertEqual(self.places(report)[("U1.1", "T2.1")]["not_recorded"], ["U1"])
        status, lines = self.lines(self.board(), {})
        self.assertEqual(status, 1)
        self.assertIn("UNJUDGED | U1 | test:Unknown | its body is not recorded; a path under its figure crosses the block it is taken for", lines)
        self.assertIn("across U1 (a stand-in block)", lines[0])

    def test_a_body_with_no_recorded_stand_off_is_unjudged(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It covers the whole board: a body recorded without its stand-off is unjudged too.
        table = body(-3, -1, 3, 1)
        del table["surface"]["stand_off"]
        for entry in (table, {key: value for key, value in table.items() if key != "surface"} | {"rects": [{"name": "b", "x0": -3, "y0": -1, "x1": 3, "y1": 1, "height_mm": 4}]}):
            status, report = self.measured(self.board(), {"test:Unknown": entry})
            self.assertEqual(status, 1)
            self.assertEqual([(each["part"], each["lacks"]) for each in report["unjudged"]], [("U1", ["its body's height above the board is not recorded"])])

    def test_a_part_with_no_recorded_body_off_every_path_is_named_and_passes(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It covers the whole board: a part no path under its figure crosses is still named, the board passing; a block ending exactly 1 mm short is the boundary.
        self.assertEqual(self.measured(self.board(15.1), {})[0], 1)
        report = self.passes(self.board(15.0), {})
        self.assertEqual([each["part"] for each in report["not_recorded"]], ["U1"])
        status, lines = self.lines(self.board(14.9), {})
        self.assertEqual(status, 0)
        self.assertTrue(any(line.startswith("NOT RECORDED | U1 |") for line in lines), lines)

    def test_a_part_across_the_barrier_with_no_recorded_leads_is_unjudged(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: bent leads as metal: a part across the barrier whose leads are not recorded is unjudged however far apart its pads are.
        items = [part("U1", "test:Wide", 14, 5, pad("1", -9, 0, MAINS), pad("2", 9, 0, LOW))]
        status, report = self.measured(items, {"test:Wide": body(-6, -1, 6, 1, 1.5)})
        self.assertEqual((status, report["places"]), (1, []))
        self.assertEqual([(each["part"], each["spans_the_barrier"], each["lacks"]) for each in report["unjudged"]], [("U1", True, ["its leads are not recorded"])])

    def test_a_footprint_that_holds_no_part_is_named(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It covers the whole board: a footprint taken to hold no part is named.
        items = [SLOT, MAINS_PAD, LOW_PAD, part("H1", "test:Hole", 25, 5, pad("1", 0, 0, ""), attributes="(attr exclude_from_bom)")]
        self.assertEqual(self.passes(items, {})["holds_no_part"], ["H1"])
        self.assertTrue(any(line.startswith("HOLDS NO PART | H1 |") for line in self.lines(items, {})[1]))


class MainsToMains(SurfacePaths):
    """Two mains nets, held to the basis's own figure, where a body shortens the way between them."""

    #: A narrow slot between the pads, so that the bare way between them is longer than any figure.
    GROOVE = cut(10.5, 0.5, 11.6, 18)

    def board(self, near: float, net: str = OTHER, first: str = MAINS):
        items = [self.GROOVE, part("T1", "test:Tab", 9.5, 5, pad("1", 0, 0, first)), part("T3", "test:Tab", near + 0.5, 5, pad("1", 0, 0, net)),
                 part("U1", "test:Block", 11, 5)]
        return items, {"test:Block": body(-1, -0.5, 1, 0.5)}

    def test_a_body_between_two_mains_nets_is_held_to_the_mains_figure(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: counts part bodies as bridging any gap under 1 mm: between two mains nets the basis's own figure is asked, 2.5 mm under it, 2.6 mm at it and 2.8 mm over it.
        place, _ = self.fails(*self.board(12.5), ("T1.1", "T3.1"), 2.5, ["U1"])
        self.assertEqual((place["kind"], place["figure_mm"]), ("mains to mains", 2.6))
        self.assertFalse(self.places(self.passes(*self.board(12.6)), "mains to mains")[("T1.1", "T3.1")]["under"])
        self.assertEqual(self.passes(*self.board(12.8))["places"], [])

    def test_a_path_the_body_does_not_shorten_is_not_listed(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: The pre-order check does neither: a path between two mains nets that no body shortens is left to that check.
        items, table = self.board(12.0)
        for sizes in ("nominal", "both"):
            self.assertEqual(self.passes(items[1:], table, "--sizes", sizes)["places"], [])

    def test_the_stricter_figures_are_asked_of_the_nets_they_name(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: every path: the figure ahead of the fuse and that of a pair held at reinforced are asked where the basis asks them.
        self.assertEqual(self.fails(*self.board(12.8, first="/MAINS_IN"), ("T1.1", "T3.1"), 2.8, ["U1"])[0]["figure_mm"], 3.0)
        self.assertEqual(self.fails(*self.board(15.0, net="/MAINS_B2"), ("T1.1", "T3.1"), 5.0, ["U1"])[0]["figure_mm"], 10.0)


class Output(SurfacePaths):
    def test_text_and_json_state_the_ends_the_distances_and_the_bodies(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It lists every path between mains and low voltage that then falls under 10.0 mm, with its distance at nominal sizes and at the makers' limits.
        items = [SLOT, MAINS_PAD, LOW_PAD, part("U1", "test:Block", 14, 5)]
        table = {"test:Block": body(-3, -1, 3, 1, "A1", dimensions={"A1": [0.4, 0.8, 1.2]})}
        status, report = self.measured(items, table, "--sizes", "both")
        place = self.places(report)[("T1.1", "T2.1")]
        self.assertEqual((status, report["under"], report["misplaced_mm"], report["grid_mm"], report["bridged_gap_mm"]), (1, 1, 0.2, 0.1, 1.0))
        self.assertLess(place["limits_mm"], place["nominal_mm"])
        self.assertEqual((place["path"][0][0], place["path"][-1][0]), (10.0, 17.0))
        self.assertGreater(len(place["path"]), 2)
        status, lines = self.run_tool(surface_paths.main, *self.arguments(items, {**SMALL, **table}))
        self.assertEqual(status, 1)
        self.assertEqual(lines[0], f"UNDER | mains to low voltage | T1.1 [/MAINS_A] to T2.1 [/SENSE] | nominal {place['nominal_mm']:.2f} mm, "
                                   f"at the makers' limits {place['limits_mm']:.2f} mm, asked 10 mm | across U1")
        self.assertEqual(lines[-1], "RESULT | FAIL | 1 places under their figure, 0 parts unjudged, 0 more not recorded, 3 parts judged from the body table")

    def test_the_text_of_a_board_that_passes(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: a synthetic board that passes: the text states it.
        status, lines = self.run_tool(surface_paths.main, *self.arguments([SLOT, MAINS_PAD, LOW_PAD], SMALL))
        self.assertEqual((status, lines), (0, ["RESULT | PASS | 0 places under their figure, 0 parts unjudged, 0 more not recorded, 2 parts judged from the body table"]))

    def test_the_text_groups_the_paths_between_the_same_two_parts(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: It lists every path: the text gives the shortest between two parts and counts the rest, --every gives each its own line.
        items = [MAINS_PAD, part("T2", "test:Pin", 15.5, 5, pad("1", 0, 0, LOW), pad("2", 0, 2, "/OTHER"))]
        argv = self.arguments(items, SMALL, "--sizes", "nominal")
        lines = self.run_tool(surface_paths.main, *argv)[1]
        self.assertEqual(len([line for line in lines if line.startswith("UNDER")]), 1)
        self.assertTrue(lines[0].endswith("across no body | 1 longer between the same two"), lines[0])
        lines = self.run_tool(surface_paths.main, *argv, "--every")[1]
        self.assertEqual(len([line for line in lines if line.startswith("UNDER")]), 2)


class Malformed(SurfacePaths):
    """An input that cannot be read, or a tool that is missing, stops the check with status 2."""

    def test_a_malformed_surface_entry_is_refused(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: by a script committed with the board tooling: a body table it cannot read is refused, never passed.
        lead = {"pad": "1", "width": 0.5, "thickness": 0.2, "line": [[0, 0, 1], [1, 0, 1]]}
        whole = body(-1, -1, 1, 1, "A1", dimensions={"A1": [0.1, 0.1, 0.1]}, leads=[lead])
        self.assertEqual(self.measured([SLOT, MAINS_PAD, LOW_PAD], {"test:Tab": whole})[0], 0)
        surface = lambda **change: {"test:Tab": {**whole, "surface": {**whole["surface"], **change}}}
        rect = whole["surface"]["bodies"][0]
        for words, table in (
                ("not a mapping", {"test:Tab": {**whole, "surface": [1]}}),
                ("carries standoff", surface(standoff=1)),
                ("has no `source`", surface(source="")),
                ("not in the order least, nominal, most", surface(dimensions={"A1": [0.3, 0.2, 0.1]})),
                ("not a name with [least, nominal, most]", surface(dimensions={"A1": [0.1, 0.2]})),
                ("not a number in millimetres or a sum", surface(stand_off="A2")),
                ("not a number in millimetres or a sum", surface(stand_off="__import__('os')")),
                ("not a number in millimetres", surface(stand_off="1/0")),
                ("under nought", surface(stand_off=-0.1)),
                ("bodies is not a list", surface(bodies=[])),
                ("lacks height", surface(bodies=[{key: value for key, value in rect.items() if key != "height"}])),
                ("has no volume", surface(bodies=[{**rect, "x1": -1}])),
                ("a lead for pad 9", surface(leads=[{**lead, "pad": "9"}])),
                ("two or more points", surface(leads=[{**lead, "line": [[0, 0, 1]]}])),
                ("no width", surface(leads=[{**lead, "width": 0}]))):
            with self.subTest(words=words):
                self.refused(words, (MAINS_PAD, LOW_PAD), table)

    def test_a_malformed_basis_project_or_board_is_refused(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: by a script committed with the board tooling: a basis, project or board it cannot read is refused, never passed.
        self.refused("lacks mains_to_low_voltage", basis="pollution_degree: 2\n")
        self.refused("creepage_mm", basis=BASIS.replace("creepage_mm: 10.0", "creepage_mm: ten"))
        self.refused("not over nought", basis=BASIS.replace("creepage_mm: 10.0", "creepage_mm: 0"))
        self.refused("pollution_degree", basis=BASIS.replace("degree: 2", "degree: 4"))
        self.refused("held_at_reinforced", basis=BASIS.replace("[[/MAINS_A, /MAINS_B2]]", "[/MAINS_A]"))
        self.refused("no mains copper", project={"net_settings": {}})
        self.refused("no net of the board", project={"net_settings": {"netclass_assignments": {"/GONE": "Mains"}}})
        argv = self.arguments([MAINS_PAD, LOW_PAD], SMALL)
        for flag, text in (("--board", "(kicad_pcb (general"), ("--project", "{"), ("--bodies", "footprints: ["), ("--basis", "- 1")):
            with self.subTest(flag=flag):
                spoilt = list(argv)
                spoilt[argv.index(flag) + 1] = self.write("spoilt.txt", text)
                self.refused_argv("spoilt.txt", spoilt)
                spoilt[argv.index(flag) + 1] = self.path("absent.txt")
                self.refused_argv("absent.txt", spoilt)
        self.write("b.kicad_pcb", fixtures.board_text([MAINS_PAD, LOW_PAD]))
        self.refused_argv("no outline", argv)

    def test_arguments_out_of_range_and_a_missing_compiler_are_refused(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: by the assembler's stated placement error: one that is no distance is refused, and 0.5 mm, the most taken, is not.
        for misplaced in ("-0.1", "0.51", "nan"):
            self.refused("--misplaced", (MAINS_PAD, LOW_PAD), None, "--misplaced", misplaced)
        self.passes([SLOT, MAINS_PAD, LOW_PAD], {}, "--misplaced", "0.5")
        self.refused("--jobs", (MAINS_PAD, LOW_PAD), None, "--jobs", "0")
        given = mock.patch.object(surface_paths, "build_solver", self.build)
        given.start()
        self.addCleanup(given.stop)
        self.refused("the C compiler", (MAINS_PAD, LOW_PAD), None, "--cc", self.path("no-such-compiler"))
        self.refused("does not build", (MAINS_PAD, LOW_PAD), None, "--cc", "false")


if __name__ == "__main__":
    unittest.main()
