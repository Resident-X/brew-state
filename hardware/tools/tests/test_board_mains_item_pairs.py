#!/usr/bin/env python3
"""The pre-order check's own measure of every same-layer pair of Mains-class copper, and its guard on KiCad's creepage report, driven on synthetic layouts with no KiCad involved.

KiCad names one creepage path for each pair of nets, the shortest, so a pair of
items on those nets that is not the shortest is never named; and a net pair its
search loses is never named either. The check therefore measures each pair of
Mains-class copper on one layer itself, from the layout file, prints a line for
each pair standing under its signed figure that KiCad's report does not name,
and fails a run whose creepage report leaves out a net pair its own measure
found short. These tests build the layouts, feed the judgement the reports
KiCad writes (whole, and with an entry dropped), and read the lines it prints.
"""

from __future__ import annotations

import json
import math
import os
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
from board_layer_fixtures import board, outline, slot, smd, track, via, zone, part, header, pad  # noqa: E402
from board_net_pair_fixtures import net_basis, net_entry  # noqa: E402
from board_spacing_fixtures import DESIGN, RECORD, TODAY, read  # noqa: E402

A, B, NC, T = "/A", "/B", "/NC", "/T"
MAINS = {A, B, NC, T}
TERMINAL = board_check.TERMINAL_RULE
MAINS_RULE = board_check.MAINS_TO_MAINS_RULE


UNIT_READS = {
    "tools": [
        "python",
    ],
}


def entry(between, accepted_mm, constraint="creepage", **changes) -> dict:
    held = {"pair": "mains_to_mains", "constraint": constraint, "between": list(between), "accepted_mm": accepted_mm,
            "reason": "a synthetic ground", "bounded_by": "a synthetic independent element",
            "accepted_by": "maintainer", "accepted_on": "2026-10-01"}
    held.update(changes)
    return held


def record(*entries, creepage=2.5, ahead=None, reinforced=()) -> board_check.Signed:
    """A mains-present synthetic record accepting `entries`, holding mains pairs to `creepage` and the terminal clearance of 2 mm."""
    held = {"clearance_mm": 1.5, "terminal_clearance_mm": 2.0, "creepage_mm": creepage,
            "creepage_ahead_of_fuse_mm": creepage if ahead is None else ahead, "entry_fuse": "F1",
            "held_at_reinforced": [list(pair) for pair in reinforced]}
    if ahead is not None and ahead > creepage:
        held["downstream_basis"] = "a synthetic fault current and an entry fuse that clears a tracking fault at it"
    signed, problems = read(net_basis(*entries, mains_to_mains=held))
    assert problems == [], [problem.line() for problem in problems]
    return signed


def kicad_line(kind, first, second, actual, figure=2.5, rule=MAINS_RULE) -> dict:
    """A clearance or creepage line as KiCad's JSON report writes it between two items described as it describes them."""
    return {"type": kind, "severity": "error",
            "description": f"{kind.capitalize()} violation (rule '{rule}' {kind} {figure:.4f} mm; actual {actual:.4f} mm)",
            "items": [{"description": first, "pos": {"x": 1, "y": 2}}, {"description": second, "pos": {"x": 3, "y": 4}}]}


def measure(tree, signed=None, mains=MAINS, entry_nets=()):
    return board_check.mains_item_pairs(DESIGN, tree, set(mains), set(entry_nets), signed or record())


def gaps(tree, signed=None, **more) -> list:
    found, problems = measure(tree, signed, **more)
    assert problems == [], [problem.line() for problem in problems]
    return [(pair.test, round(pair.gap, 4)) for pair in found]


def classes(mains=MAINS, entry=()) -> dict:
    return {"Mains": set(mains), "Mains_Entry": set(entry)}


def judged(tree, signed, kicad=(), creepage=None):
    """What the check makes of a layout and the lines KiCad reported for it: the lines, the judgement of the entries and the problems."""
    lines, problems = board_check.item_pair_pass(DESIGN, tree, classes(), signed, list(kicad), creepage)
    result = board_check.judge_exceptions(DESIGN, RECORD, signed, lines, tree, TODAY, set(MAINS), [])
    left = [board_check.kicad_violation(DESIGN, line, "x") for line in lines if id(line) not in result.consumed]
    return lines, result, left, problems


#: Two pads of one part would be the same-part measure's; a no-connect pad, one track beside it that KiCad names and a second that it does not.
def nc_beside_tracks() -> list:
    return board(part("U1", 0, 0, '(pad "5" smd rect (at 10 10) (size 1 1) (layers "F.Cu") (net "/NC"))'),
                 track(T, 12, 5, 12, 15, "F.Cu"), track(T, 7.4, 5, 7.4, 15, "F.Cu"), track(T, 6, 5, 6, 15, "F.Cu"))


NC_PAD, T_TRACK = "Pad 5 [/NC] of U1 on F.Cu", "Track [/T] on F.Cu"
#: Edge to edge from the 1 mm pad at x 10 to the 0.25 mm tracks at x 12, 7.4 and 6.
NEAREST, SECOND, FAR = 1.375, 1.975, 3.375


class EveryPairOfMainsCopperIsMeasured(unittest.TestCase):
    def test_a_pair_of_pads_of_two_parts_under_the_terminal_clearance_prints_a_line_and_one_at_it_prints_none(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        pads = lambda gap: board(smd("R1", A, 10, 10), smd("R2", B, 11 + gap, 10))
        self.assertEqual(gaps(pads(2.0)), [])
        self.assertEqual(gaps(pads(2.5)), [])
        self.assertEqual(gaps(pads(1.8)), [("clearance", 1.8)])
        lines, result, left, problems = judged(pads(1.8), record())
        self.assertEqual(problems, [])
        (line,) = left
        self.assertEqual(line.rule, "clearance")
        for words in ("Pad 1 [/A] of R1 on F.Cu", "Pad 1 [/B] of R2 on F.Cu", f"rule '{TERMINAL}' clearance 2.0000 mm", "actual 1.8000 mm"):
            self.assertIn(words, line.line())

    def test_a_pair_of_pads_of_two_parts_with_an_entry_prints_an_accepted_line_naming_it_and_with_none_a_violation(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        tree = board(smd("R1", A, 10, 10), smd("R2", B, 12.8, 10))
        signed = record(entry(["R1.1", "R2.1"], 1.5, constraint="clearance"))
        lines, result, left, problems = judged(tree, signed)
        self.assertEqual((left, result.violations), ([], []))
        (accepted,) = result.accepted
        self.assertTrue(accepted.startswith("ACCEPTED | "))
        for words in ("accepted_exceptions[0]", "between R1.1 and R2.1", "Pad 1 [/A] of R1 on F.Cu", "measures 1.8 mm"):
            self.assertIn(words, accepted)
        stale = record(entry(["R1.1", "R2.1"], 1.5, constraint="clearance"))
        _, gone, left, _ = judged(board(smd("R1", A, 10, 10), smd("R2", B, 14, 10)), stale)
        self.assertEqual(left, [])
        self.assertIn("where the layout rule check reports no shortfall", gone.violations[0].message)

    def test_a_no_connect_pad_beside_two_tracks_prints_the_one_kicad_does_not_name_and_the_pair_it_names_once(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        tree = nc_beside_tracks()
        found, problems = measure(tree)
        self.assertEqual(problems, [])
        self.assertEqual([(pair.test, round(pair.gap, 4)) for pair in found], [("creepage", NEAREST), ("creepage", SECOND)])
        named = kicad_line("creepage", NC_PAD, T_TRACK, NEAREST)
        lines, result, left, _ = judged(tree, record(), [named])
        self.assertIs(lines[0], named)
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(left), 2)
        self.assertIn(f"actual {NEAREST:.4f} mm", left[0].line())
        self.assertIn(f"actual {SECOND:.4f} mm", left[1].line())
        for violation in left:
            self.assertEqual(violation.rule, "creepage")
            self.assertIn(NC_PAD, violation.line())
            self.assertIn(T_TRACK, violation.line())
            self.assertIn(f"rule '{MAINS_RULE}' creepage 2.5000 mm", violation.line())
        silent, _, still, _ = judged(tree, record())
        self.assertEqual(len(silent), 2)
        self.assertEqual(len(still), 2)

    def test_a_pair_at_the_figure_prints_none_and_one_just_under_it_prints_a_line(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        at = lambda figure: gaps(board(via(A, 20, 10), via(B, 24.5, 10)), record(creepage=figure))
        self.assertEqual(at(3.7), [])
        self.assertEqual(at(3.6), [])
        self.assertEqual(at(3.7001), [("creepage", 3.7)])

    def test_a_via_and_a_pour_fill_are_measured_as_a_pad_and_a_track_are(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        tree = board(track(A, 10, 10, 20, 10, "F.Cu"), via(B, 15, 11.8), zone(B, "F.Cu", (10, 12.0, 20, 14), (10, 12.0, 20, 14)))
        found, _ = measure(tree)
        self.assertEqual({(pair.one.kind, pair.two.kind) for pair in found}, {("track", "via"), ("track", "zone")})
        names = " ".join(pair.entry()["items"][1]["description"] for pair in found)
        self.assertIn("Via [/B] on F.Cu - B.Cu", names)
        self.assertIn("Zone [/B] on F.Cu", names)
        _, _, left, _ = judged(tree, record())
        self.assertEqual(len(left), 2)

    def test_a_pair_either_side_of_a_slot_prints_nothing_where_the_route_reaches_the_figure_and_the_route_where_it_does_not(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        short = lambda figure: gaps(board(via(A, 20, 10), via(B, 24.5, 10), edge=outline() + slot(21.5, 9, 22.5, 11)),
                                    record(creepage=figure))
        self.assertEqual(gaps(board(via(A, 20, 10), via(B, 24.5, 10)), record(creepage=3.8)), [("creepage", 3.7)])
        self.assertEqual(short(3.8), [])
        self.assertEqual(short(4.5), [("creepage", 4.239)])
        long = gaps(board(via(A, 20, 10), via(B, 24.5, 10), edge=outline() + slot(21.5, 5, 22.5, 15)), record(creepage=5.5))
        self.assertEqual(long, [])
        tree = board(via(A, 20, 10), via(B, 24.5, 10), edge=outline() + slot(21.5, 9, 22.5, 11))
        (pair,), _ = measure(tree, record(creepage=4.5))
        self.assertEqual(pair.rounds, 1)
        _, _, left, _ = judged(tree, record(creepage=4.5))
        self.assertIn("actual 4.2390 mm, round 1 slot)", left[0].line())

    def test_a_pair_of_pads_of_one_part_is_the_same_part_measures_and_prints_no_line(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.

        close = board(part("U1", 0, 0, pad("1", "smd", A, 10, 10, (1, 1), '"F.Cu"'), pad("2", "smd", B, 11.5, 10, (1, 1), '"F.Cu"')))
        self.assertEqual(gaps(close), [])
        two_parts = board(smd("R1", A, 10, 10), smd("R2", B, 11.5, 10))
        self.assertEqual(gaps(two_parts), [("clearance", 0.5)])

    def test_a_pair_of_pads_of_two_parts_held_at_reinforced_is_held_to_the_reinforced_figure(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.

        pads = lambda gap, signed: measure(board(smd("R1", A, 10, 10), smd("R2", B, 11 + gap, 10)), signed)[0]
        self.assertEqual(pads(2.5, record()), [])
        (held,) = pads(2.5, record(reinforced=[(A, B)]))
        self.assertEqual((held.test, held.figure, held.rule), ("clearance", 3.0, f"{board_check.REINFORCED_RULE} 1"))
        self.assertEqual(pads(3.0, record(reinforced=[(A, B)])), [])
        self.assertEqual(pads(3.5, record(reinforced=[(A, B)])), [])

    def test_only_mains_copper_of_two_nets_on_a_shared_layer_is_a_pair(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        self.assertEqual(gaps(board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 11.5, 20, 11.5, "B.Cu"))), [])
        self.assertEqual(gaps(board(track(A, 10, 10, 20, 10, "F.Cu"), track(A, 10, 11.5, 20, 11.5, "F.Cu"))), [])
        self.assertEqual(gaps(board(track(A, 10, 10, 20, 10, "F.Cu"), track("/LV", 10, 11.5, 20, 11.5, "F.Cu"))), [])
        self.assertEqual(gaps(board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 11.5, 20, 11.5, "F.Cu"))), [("creepage", 1.25)])
        plated = board(header("J1", A, 15, 10, '"*.Cu" "*.Mask"'), track(B, 10, 11.5, 20, 11.5, "In1.Cu"))
        self.assertEqual(gaps(plated), [("creepage", 0.575)])

    def test_the_figure_is_the_one_the_rule_kicad_holds_the_pair_to_gives(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        pair = lambda signed, **more: measure(board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 14, 20, 14, "F.Cu")), signed, **more)[0]
        self.assertEqual(pair(record(creepage=3.5)), [])
        (plain,) = pair(record(creepage=3.8, ahead=5.0))
        self.assertEqual((plain.figure, plain.rule), (3.8, MAINS_RULE))
        self.assertEqual(pair(record(creepage=3.5, ahead=3.5), entry_nets=(A,)), [])
        (ahead,) = pair(record(creepage=3.5, ahead=5.0), entry_nets=(B,))
        self.assertEqual((ahead.figure, ahead.rule), (5.0, board_check.AHEAD_OF_FUSE_RULE))
        (held,) = pair(record(creepage=3.0, reinforced=[(A, B)]))
        self.assertEqual((held.figure, held.rule), (14.0, f"{board_check.REINFORCED_RULE} 1"))

    def test_copper_the_layout_file_does_not_size_stops_the_measure_where_it_stands_beside_another_nets_copper(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        custom = part("U1", 0, 0, '(pad "1" smd custom (at 10 10) (size 1 1) (layers "F.Cu") (net "/A"))')
        found, problems = measure(board(custom, track(B, 10, 12, 14, 12, "F.Cu")))
        self.assertEqual(found, [])
        (problem,) = problems
        self.assertEqual(problem.rule, board_check.ITEM_PAIR_RULE)
        self.assertIn("cannot be measured", problem.message)
        self.assertEqual(measure(board(custom, track(B, 10, 40, 14, 40, "F.Cu")))[1], [])

    def test_the_lines_are_the_same_in_the_json_of_a_report_and_in_the_text_the_check_prints(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C1: On a synthetic board holding a pair of pads of different parts at a gap under the signed 2.0 mm pad clearance, and a no-connect pad of one part beside two tracks of another net pair, one at a gap under the signed 2.6 mm creepage that the layout tool's creepage report does not name, the pre-order check prints a violation line for each pair when no entry covers it and an accepted line naming the entry that covers it when one does, so a pair is never passed without a line, and a pair at or above its figure prints no line. A pair the layout tool's report also names prints one line, not two. The measure covers a via and a pour fill as well as a pad and a track, and takes the route round a barrier slot: a pair of mains items either side of a slot whose straight-line gap is under the figure and whose route is at or above it prints no line, and one whose route is under it prints a line giving the route length. Out of scope are the signed figures and the owner's acceptance.
        tree = nc_beside_tracks()
        named = json.loads(json.dumps(kicad_line("creepage", NC_PAD, T_TRACK, NEAREST)))
        lines, _, left, _ = judged(tree, record(), [named])
        json.loads(json.dumps(lines))
        self.assertEqual([board_check.kicad_violation(DESIGN, line, "x").line() for line in lines], [violation.line() for violation in left])


class ANetPairEntryNamesEveryItemPairItCovers(unittest.TestCase):
    ENTRY = net_entry(constraint="creepage", nets_a=[NC], nets_b=[T], accepted_mm=1.0, working_voltage_v=125)

    def test_the_accepted_line_names_both_item_pairs_with_their_gaps(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C4: On a synthetic board where a net-pair entry covers two item pairs of the same two nets, its accepted line names both item pairs with their gaps, and an entry that covers no measured pair fails as an unused entry. Out of scope is any entry the owner has not signed.
        tree = nc_beside_tracks()
        signed = record(self.ENTRY)
        named = kicad_line("creepage", NC_PAD, T_TRACK, NEAREST)
        lines, result, left, _ = judged(tree, signed, [named])
        self.assertEqual((left, result.violations), ([], []))
        (accepted,) = result.accepted
        for words in ("net pair mains_to_mains creepage between [/NC] and [/T]", "2 of 2 shortfalls covered"):
            self.assertIn(words, accepted)
        for gap in (NEAREST, SECOND):
            self.assertTrue(f"{NC_PAD} and {T_TRACK} at {gap:g} mm" in accepted or f"{T_TRACK} and {NC_PAD} at {gap:g} mm" in accepted,
                            accepted)
        self.assertEqual(accepted.count("item pairs covered:"), 1)

    def test_an_entry_that_covers_no_measured_pair_fails_as_an_unused_entry(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C4: On a synthetic board where a net-pair entry covers two item pairs of the same two nets, its accepted line names both item pairs with their gaps, and an entry that covers no measured pair fails as an unused entry. Out of scope is any entry the owner has not signed.
        far = board(part("U1", 0, 0, '(pad "5" smd rect (at 10 10) (size 1 1) (layers "F.Cu") (net "/NC"))'), track(T, 6, 5, 6, 15, "F.Cu"))
        _, result, left, _ = judged(far, record(self.ENTRY))
        self.assertEqual((left, result.accepted), ([], []))
        (failure,) = result.violations
        self.assertEqual(failure.rule, "spacing_exception")
        self.assertIn("covers mains_to_mains creepage between [/NC] and [/T]", failure.message)
        self.assertIn("reports no shortfall", failure.message)

    def test_a_pair_the_entry_accepts_less_than_fails_naming_the_gap_and_a_pair_over_it_is_covered(self):
        # SOL-PRE-ORDER-CHECK-PRINTS-A-LINE-FOR-EVERY-MAINS-PAIR-UNDER-ITS-SIGNED-FIGURE.C4: On a synthetic board where a net-pair entry covers two item pairs of the same two nets, its accepted line names both item pairs with their gaps, and an entry that covers no measured pair fails as an unused entry. Out of scope is any entry the owner has not signed.
        strict = net_entry(constraint="creepage", nets_a=[NC], nets_b=[T], accepted_mm=1.5, working_voltage_v=125)
        _, result, left, _ = judged(nc_beside_tracks(), record(strict), [kicad_line("creepage", NC_PAD, T_TRACK, NEAREST)])
        self.assertEqual(left, [])
        self.assertTrue(any(f"leaves {NEAREST:g} mm" in violation.message for violation in result.violations))
        self.assertTrue(any(f"{SECOND:g} mm" in line for line in result.accepted))


class AReportThatLeavesOutANetPairFailsTheRun(unittest.TestCase):
    def pairs(self):
        tree = board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 11.5, 20, 11.5, "F.Cu"),
                     track(T, 10, 20, 20, 20, "F.Cu"), track(NC, 10, 21.75, 20, 21.75, "F.Cu"))
        whole = [kicad_line("creepage", "Track [/A] on F.Cu", "Track [/B] on F.Cu", 1.25),
                 kicad_line("creepage", "Track [/T] on F.Cu", "Track [/NC] on F.Cu", 1.4)]
        return tree, whole

    def test_dropping_the_entry_for_a_net_pair_fails_the_run_naming_the_pair_the_items_and_the_gap(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        tree, whole = self.pairs()
        measured, _ = measure(tree)
        self.assertEqual(len(measured), 2)
        for dropped in (0, 1):
            with self.subTest(dropped=dropped):
                report = [line for index, line in enumerate(whole) if index != dropped]
                lines, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), report, report)
                (failure,) = [problem for problem in problems if problem.rule == board_check.CREEPAGE_OMITTED_RULE]
                nets = (A, B) if dropped == 0 else (NC, T)
                text = failure.line()
                for words in ("creepage result is incomplete", f"nets {nets[0]} and {nets[1]}", "Track [", "1.250 mm" if dropped == 0 else "1.500 mm",
                              "on F.Cu", "under the 2.5 mm signed creepage"):
                    self.assertIn(words, text)
        none, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [], [])
        self.assertEqual(len([p for p in problems if p.rule == board_check.CREEPAGE_OMITTED_RULE]), 2)

    def test_an_item_pair_of_the_dropped_net_pair_that_is_not_the_nearest_is_named_for_the_nearest(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        tree = nc_beside_tracks()
        other = kicad_line("creepage", "Pad 1 [/X] of U9 on F.Cu", "Track [/Y] on F.Cu", 0.5)
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [other], [other])
        (failure,) = problems
        self.assertIn(f"{NEAREST:.3f} mm", failure.message)
        self.assertNotIn(f"{SECOND:.3f} mm", failure.message)

    def test_a_route_within_the_tolerance_of_the_figure_is_not_an_omission_and_one_beyond_it_is(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.

        pair = lambda apart: board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 10 + 0.25 + apart, 20, 10 + 0.25 + apart, "F.Cu"))
        figure = 2.5
        self.assertEqual(board_check.OMISSION_TOLERANCE_MM, 0.05)
        for apart, fails in ((figure - 0.03, False), (figure - 0.04, False), (figure - 0.06, True), (figure - 0.2, True)):
            with self.subTest(apart=apart):
                tree = pair(apart)
                self.assertEqual(len(measure(tree)[0]), 1)
                _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [], [])
                omitted = [problem for problem in problems if problem.rule == board_check.CREEPAGE_OMITTED_RULE]
                self.assertEqual(len(omitted), 1 if fails else 0)

    def test_a_pair_inside_the_tolerance_band_that_kicad_does_not_name_is_still_a_measured_line_judged_against_the_figure(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        pair = lambda apart: board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 10 + 0.25 + apart, 20, 10 + 0.25 + apart, "F.Cu"))
        tree = pair(2.5 - 0.03)
        lines, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [], [])
        self.assertEqual([p for p in problems if p.rule == board_check.CREEPAGE_OMITTED_RULE], [], "only the incomplete failure is suppressed")
        self.assertEqual(len(lines), 1, "the measured pair is still a line of its own")
        _, result, left, _ = judged(tree, record(), creepage=[])
        (violation,) = left
        self.assertIn("2.47", violation.message, "the unsigned pair fails, judged at its measured gap against the signed figure")
        held = net_entry(constraint="creepage", nets_a=[A], nets_b=[B], accepted_mm=2.0, working_voltage_v=125)
        _, result, left, _ = judged(tree, record(held), creepage=[])
        self.assertEqual(left, [])
        self.assertEqual(len(result.accepted), 1, "a covering signed entry accepts it as it would any measured pair")
        at_figure = pair(2.5)
        self.assertEqual(board_check.item_pair_pass(DESIGN, at_figure, classes(), record(), [], [])[0], [], "a pair at the figure prints no line")

    def omitted(self, *entries, tree=None):
        tree = tree if tree is not None else board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 11.5, 20, 11.5, "F.Cu"))
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(*entries), [], [])
        return [problem for problem in problems if problem.rule == board_check.CREEPAGE_OMITTED_RULE]

    def test_a_pair_a_signed_net_pair_entry_covers_at_or_above_its_figure_is_not_an_omission(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        for accepted in (1.0, 1.25):
            with self.subTest(accepted=accepted):
                held = net_entry(constraint="creepage", nets_a=[A], nets_b=[B], accepted_mm=accepted, working_voltage_v=125)
                self.assertEqual(self.omitted(held), [])
        both_ways = net_entry(constraint="creepage", nets_a=[B], nets_b=[A], accepted_mm=1.0, working_voltage_v=125)
        self.assertEqual(self.omitted(both_ways), [])
        one_list = net_entry(constraint="creepage", nets_a=[A, B], nets_b=None, accepted_mm=1.0, working_voltage_v=125)
        self.assertEqual(self.omitted(one_list), [])

    def test_a_pair_under_the_figure_of_the_entry_that_covers_it_still_fails(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        held = net_entry(constraint="creepage", nets_a=[A], nets_b=[B], accepted_mm=1.3, working_voltage_v=125)
        self.assertEqual(len(self.omitted(held)), 1)

    def test_a_pair_no_net_pair_entry_covers_still_fails(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        other = net_entry(constraint="creepage", nets_a=[NC], nets_b=[T], accepted_mm=1.0, working_voltage_v=125)
        one_side = net_entry(constraint="creepage", nets_a=[A], nets_b=[NC], accepted_mm=1.0, working_voltage_v=125)
        clearance = net_entry(constraint="clearance", nets_a=[A], nets_b=[B], accepted_mm=0.8, working_voltage_v=125)
        for held in ((), (other,), (one_side,), (clearance,)):
            with self.subTest(entries=str(held)[:60]):
                self.assertEqual(len(self.omitted(*held)), 1)

    def test_a_pair_covered_only_by_an_item_pair_entry_still_fails(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        between = entry(("Track [/A] on F.Cu", "Track [/B] on F.Cu"), 1.0)
        self.assertEqual(len(self.omitted(between)), 1)
        by_nets = entry((A, B), 1.0)
        self.assertEqual(len(self.omitted(by_nets)), 1)

    def test_an_entry_that_is_unsigned_or_refused_by_the_record_holds_no_pair(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.
        held = {"clearance_mm": 1.5, "terminal_clearance_mm": 2.0, "creepage_mm": 2.5, "creepage_ahead_of_fuse_mm": 2.5,
                "entry_fuse": "F1", "held_at_reinforced": []}

        def covered(**changes):
            signed, _ = read(net_basis(net_entry(constraint="creepage", nets_a=[A], nets_b=[B],
                                                 **{"accepted_mm": 1.0, "working_voltage_v": 125, **changes}), mains_to_mains=held))
            return board_check.signed_net_pair_creepage(signed, frozenset((A, B)), TODAY)

        self.assertEqual(covered(), 1.0)
        for changes in ({"accepted_by": "TBD"}, {"accepted_on": "2999-01-01"}, {"working_voltage_v": 9999}, {"accepted_mm": 0.1}):
            with self.subTest(changes=changes):
                self.assertIsNone(covered(**changes))

    def test_a_pair_of_pads_of_two_parts_under_the_terminal_clearance_is_never_an_omission_from_the_creepage_report(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.

        tree = board(smd("R1", A, 10, 10), smd("R2", B, 11.8, 10))
        (clearance,) = measure(tree)[0]
        self.assertEqual(clearance.test, "clearance")
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [], [])
        self.assertEqual(problems, [])

    def test_a_creepage_line_with_an_item_that_has_no_description_is_read_without_error_and_names_no_pair(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.

        tree = board(track(A, 10, 10, 20, 10, "F.Cu"), track(B, 10, 11.5, 20, 11.5, "F.Cu"))
        malformed = {"type": "creepage", "severity": "error", "description": "Creepage violation (actual 1.0 mm)",
                     "items": [{"pos": {"x": 1, "y": 2}}, {"pos": {"x": 3, "y": 4}}]}
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [malformed], [malformed])
        self.assertEqual([problem.rule for problem in problems], [board_check.CREEPAGE_OMITTED_RULE])
        self.assertIsNone(board_check.Shortfall(malformed, "", 0.0, malformed["items"]).nets({A, B}))

    def test_the_nets_of_a_shortfall_are_read_from_the_longest_bracketed_name_and_none_where_an_item_has_no_brackets(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C4: On a synthetic board whose mains pair stands under its signed creepage on one layer, the check is run with the layout tool's creepage report having an entry for that net pair removed, and the run fails naming the omitted net pair, the two items and the gap, and does not pass, unless a signed net-pair creepage entry of the separation basis covers both nets and the gap is at or above the distance that entry accepts; a pair under that distance, or covered by no such entry, fails. A pair whose measured route is under the signed figure by no more than 0.05 mm (the layout tool approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it) is not an omission and does not fail the run as an incomplete report: where the report does not name it, it is still printed as a measured line and judged against the figure like any other measured pair, so it fails when unsigned or under the distance of the entry that covers it, and a pair under the figure by more than 0.05 mm that the report leaves out fails the run as incomplete. Out of scope: how long the runs take, and any pair the layout tool's report names.

        both = [{"description": "Track [/A] on F.Cu"}, {"description": "Track [/B/LONG] on F.Cu"}]
        self.assertEqual(board_check.Shortfall({"type": "creepage"}, "", 0.0, both).nets({"/A", "/B", "/B/LONG"}), ("/A", "/B/LONG"))
        unknown = [{"description": "Track [/Z] on F.Cu"}, {"description": "Track [/B] on F.Cu"}]
        self.assertEqual(board_check.Shortfall({"type": "creepage"}, "", 0.0, unknown).nets({"/B"}), ("/Z", "/B"))
        bare = [{"description": "Track on F.Cu"}, {"description": "Track [/B] on F.Cu"}]
        self.assertIsNone(board_check.Shortfall({"type": "creepage"}, "", 0.0, bare).nets({"/B"}))

    def test_a_pass_that_ran_no_creepage_test_makes_no_claim_about_a_report_and_a_complete_one_fails_nothing(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C2: On the same synthetic board with the layout tool's creepage report complete, the check passes the omission test, prints the same lines as before for each pair the layout tool names, and does not fail a pair whose length the layout tool reports differently from the check's own measure. Out of scope: the length the layout tool reports for a pair, which stays the layout tool's.
        tree, whole = self.pairs()
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [], None)
        self.assertEqual(problems, [])
        lines, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), list(whole), whole)
        self.assertEqual(problems, [])
        self.assertEqual(lines, whole)

    def test_the_lines_for_the_pairs_kicad_names_are_unchanged_and_a_different_length_of_its_own_fails_nothing(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C2: On the same synthetic board with the layout tool's creepage report complete, the check passes the omission test, prints the same lines as before for each pair the layout tool names, and does not fail a pair whose length the layout tool reports differently from the check's own measure. Out of scope: the length the layout tool reports for a pair, which stays the layout tool's.
        tree, whole = self.pairs()
        longer = [kicad_line("creepage", "Track [/A] on F.Cu", "Track [/B] on F.Cu", 1.9),
                  kicad_line("creepage", "Track [/T] on F.Cu", "Track [/NC] on F.Cu", 0.7)]
        before = json.dumps(longer, sort_keys=True)
        lines, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), list(longer), longer)
        self.assertEqual(problems, [])
        self.assertEqual(json.dumps(lines, sort_keys=True), before)
        self.assertEqual([id(line) for line in lines], [id(line) for line in longer])
        lines, _, left, _ = judged(tree, record(), whole)
        self.assertEqual([violation.line() for violation in left],
                         [board_check.kicad_violation(DESIGN, line, "x").line() for line in whole])

    def test_a_net_pair_the_report_names_by_a_different_pair_of_items_is_named_not_omitted(self):
        # SOL-PRE-ORDER-CHECK-CREEPAGE-RESULT-IS-THE-SAME-ON-EVERY-RUN.C2: On the same synthetic board with the layout tool's creepage report complete, the check passes the omission test, prints the same lines as before for each pair the layout tool names, and does not fail a pair whose length the layout tool reports differently from the check's own measure. Out of scope: the length the layout tool reports for a pair, which stays the layout tool's.
        tree = nc_beside_tracks()
        elsewhere = kicad_line("creepage", "Pad 7 [/NC] of U2 on F.Cu", "Track [/T] on F.Cu", 1.0)
        _, problems = board_check.item_pair_pass(DESIGN, tree, classes(), record(), [elsewhere], [elsewhere])
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
