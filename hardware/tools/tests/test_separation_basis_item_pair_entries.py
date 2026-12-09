"""The item-pair entries of the committed separation basis records, judged against the pairs the check measures on the committed boards.

The measure is the check's own (board_check.mains_item_pairs) run on the committed layout files, so no KiCad is needed: a
pair of mains copper on two nets that stands under its signed figure and that no entry covers, an entry that accepts more
than the gap the layout leaves, and an entry no pair uses are each caught here as the full check would catch them.
"""
from __future__ import annotations

import copy
import datetime
import fnmatch
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import board_check  # noqa: E402
import sexpr  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
MAIN = os.path.join("hardware", "sunbeam-em7000", "main-board")
WALL = os.path.join("hardware", "sunbeam-em7000", "heater-wall-board")
MAIN_RECORD = os.path.join("hardware", "sunbeam-em7000", board_check.RECORD_NAME)
WALL_RECORD = os.path.join(WALL, board_check.RECORD_NAME)
TODAY = datetime.date(2026, 11, 29)

#: The entries the main board's record holds besides the 33 of the finished layout still in use (the 42 less the eight 1206 gate-resistor
#: pad-pair entries removed on 2026-12-03 with the 2512 gate strings and the R606 pad pair the M49 swap cleared), and the pairs they cover (gap in mm, as the check measures them on
#: the committed board).  The R704.2 to PUMP_C_MT2 entry went with them: no copper of the re-laid rows stands under 2.6 mm of it.
MAIN_ENTRIES_BEFORE = 33
MAIN_PAIRS = {("U711.5", "/Pump drives/PUMP_S_TRIAC_G"): (1.7757, 2.133), ("U701.5", "/Pump drives/PUMP_C_TRIAC_G"): (1.999, 2.0699),
              ("U711.5", "/Pump drives/PUMP_S_OPTO_MT"): (2.137,), ("U701.5", "/Pump drives/PUMP_C_OPTO_MT"): (2.331,)}
#: The heater wall board's record: the 24 pad-pair entries of 2026-11-19 and the entries of 2026-11-29 after them, and the pairs each covers.
WALL_ENTRIES_BEFORE = 24
C, S = "/Coffee heater switch/", "/Steam heater switch/"
WALL_PAIRS = {}
for side, base, r1, r2, u, t, out in ((C, "HEAT_C", "R911", "R912", "U911", "T911", "OUT_C"), (S, "HEAT_S", "R921", "R922", "U921", "T921", "OUT_S")):
    gate, opto, tri = side + base + "_GATE_R", side + base + "_OPTO_MT", side + base + "_TRIAC_G"
    WALL_PAIRS[(r1 + ".2", opto)] = (2.1125,)
    WALL_PAIRS[(r1 + ".1", gate)] = (2.1125,)
    WALL_PAIRS[(r2 + ".2", gate)] = (2.1125,)
    WALL_PAIRS[(r2 + ".1", tri)] = (2.1125,)
    WALL_PAIRS[(gate, opto)] = (2.425,)
    WALL_PAIRS[(gate, tri)] = (2.425,)
    WALL_PAIRS[(u + ".5", opto)] = (1.54, 1.7405, 2.0379) if u == "U911" else (1.54,)
    WALL_PAIRS[(u + ".5", side + out)] = (1.94,) if u == "U911" else (1.56,)
    WALL_PAIRS[(t + ".2", tri)] = (2.16,)
    WALL_PAIRS[(t + ".1", side + out)] = (1.5005,)
    WALL_PAIRS[(t + ".3", side + out)] = (1.5005,)
    WALL_PAIRS[(t + ".2", "/RET")] = (1.5005,)
    WALL_PAIRS[("/RET", side + out)] = (1.6534,)


UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pcb",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pro",
        "hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pro",
        "hardware/sunbeam-em7000/separation-basis.yaml",
    ],
    "tools": [
        "python",
    ],
}


def read_all(board_folder: str, record: str, project: str):
    """The committed layout, record and Mains nets of one design, as the check reads them."""
    import yaml
    design = board_check.Design(os.path.join(board_folder, project))
    with open(os.path.join(ROOT, record), encoding="utf-8") as handle:
        data = board_check.strict_yaml(yaml, handle.read())
    signed, problems = board_check.read_record(yaml, ROOT, design, record, False, TODAY)
    assert problems == [], [problem.line() for problem in problems]
    with open(os.path.join(ROOT, board_folder, project), encoding="utf-8") as handle:
        patterns = [row["pattern"] for row in json.load(handle)["net_settings"]["netclass_patterns"] if row["netclass"] == "Mains"]
    with open(os.path.join(ROOT, board_folder, project.replace(".kicad_pro", ".kicad_pcb")), encoding="utf-8") as handle:
        tree = sexpr.parse_one(handle.read())
    names = board_check.layout_nets(tree)
    mains = {name for name in names if any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)}
    return design, data, signed, tree, mains


def judge(design, record, signed, tree, mains):
    """The check's judgement of every measured pair on `tree` against the entries of `signed`: the violations of the entries, and the pair lines no entry took."""
    lines, problems = board_check.item_pair_pass(design, tree, {"Mains": set(mains), "Mains_Entry": set()}, signed, [], None)
    assert problems == [], [problem.line() for problem in problems]
    result = board_check.judge_exceptions(design, record, signed, lines, tree, TODAY, set(mains), [])
    left = [line for line in lines if id(line) not in result.consumed]
    return lines, result, left


def with_entries(data, entries):
    import yaml
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        name = os.path.join("hardware", "sunbeam-em7000", "x", board_check.RECORD_NAME)
        os.makedirs(os.path.join(folder, os.path.dirname(name)))
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            yaml.safe_dump(dict(data, accepted_exceptions=entries), handle)
        design = board_check.Design(os.path.join("hardware", "sunbeam-em7000", "x", "x.kicad_pro"))
        signed, problems = board_check.read_record(yaml, folder, design, name, False, TODAY)
    assert problems == [], [problem.line() for problem in problems]
    return signed


def new_entries(entries, before):
    return entries[before:]


class MainBoardItemPairEntries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design, cls.data, cls.signed, cls.tree, cls.mains = read_all(MAIN, MAIN_RECORD, "main-board.kicad_pro")
        cls.lines, cls.result, cls.left = judge(cls.design, MAIN_RECORD, cls.signed, cls.tree, cls.mains)

    def entry_failures(self, result, first=MAIN_ENTRIES_BEFORE):
        """The failures judged on the item-pair entries, which the record holds after the 42 of the finished layout."""
        return [v.message for v in result.violations if v.rule == "spacing_exception"
                and int(v.location.rsplit("[", 1)[1].rstrip("]")) >= first]

    def test_the_item_pair_entries_cover_every_pair_the_check_measures_and_no_pair_is_left(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C13: The committed record's accepted_exceptions holds, besides the entries of the finished layout (4 pump-triac tab-to-lead creepage entries at 2.0 mm, 5 same-connector hole_to_hole entries, 3 at 1.25 mm for J791, J821 and J861 and 2 at 1.15 mm for J630 and J635, 7 net-pair entries, 6 same-part creepage entries, 12 same-part clearance entries, 4 opto-triac pin-5 creepage entries at 0.76 mm for U701 and U711, and 4 gate-resistor creepage entries), the item-pair creepage entries dated 2026-11-28 against the signed 2.6 mm creepage, which cover the owner's seven pairs: four entries for pad 5 of U701 and of U711 (not connected) against a track or a via of another net on the front layer, which between them cover six pairs, and one entry for pad 2 of R704 against a PUMP_C_MT2 track, covering one. Each entry names its two items, covers the pairs of them that the check measures, and states an accepted distance below the 2.6 mm figure and at or under the least measured gap it covers. Every entry's pair is mains_to_mains or same_connector_pins, every entry has a non-empty reason and bounding element, and each between entry of the 42 of the finished layout names two pads of one part while each of the item-pair entries names one pad and one net. The test asserts the presence and content of these entries and no total count. Out of scope are the count of entries and the days they carry, which the day-count item pins, and any figure not named here.

        # The seven item pairs of the owner's decision of 2026-11-28 (pad 5 of U701 and U711 against a track or a via of another net, and pad 2 of R704 against a
        # PUMP_C_MT2 track) are the whole of what the check measures under the 2.6 mm creepage that no entry of the 42 covers; the five entries written with between
        # take all seven, each at an accepted distance at or under the least gap it covers, and no measured pair is left to be a violation.
        entries = self.data["accepted_exceptions"]
        self.assertEqual(len(entries), MAIN_ENTRIES_BEFORE + len(MAIN_PAIRS))
        self.assertEqual([tuple(e["between"]) for e in new_entries(entries, MAIN_ENTRIES_BEFORE)], list(MAIN_PAIRS))
        self.assertEqual(self.entry_failures(self.result), [])
        self.assertEqual([line["description"] for line in self.left if line["type"] == "creepage"], [])
        for entry in new_entries(entries, MAIN_ENTRIES_BEFORE):
            gaps = MAIN_PAIRS[tuple(entry["between"])]
            self.assertLessEqual(entry["accepted_mm"], min(gaps), entry["between"])
            self.assertLess(entry["accepted_mm"], 2.6)
            self.assertEqual((entry["pair"], entry["constraint"], entry["accepted_on"]), ("mains_to_mains", "creepage", "2026-11-28"))
            self.assertTrue(entry["reason"].strip() and entry["bounded_by"].strip())
        measured = sorted(round(float(line.split("measures ")[1].split(" mm")[0]), 4) for line in self.result.accepted
                          if line.split(" | ")[3].rsplit("[", 1)[1].rstrip("]").isdigit()
                          and int(line.split(" | ")[3].rsplit("[", 1)[1].rstrip("]")) >= MAIN_ENTRIES_BEFORE)
        self.assertEqual(measured, sorted(round(g, 4) for gaps in MAIN_PAIRS.values() for g in gaps))

    def test_a_missing_entry_an_entry_above_the_gap_and_an_entry_no_pair_uses_are_each_caught(self):
        entries = copy.deepcopy(self.data["accepted_exceptions"])
        for position in range(MAIN_ENTRIES_BEFORE, len(entries)):
            # an entry dropped leaves its pairs to be violations
            dropped = entries[:position] + entries[position + 1:]
            _, result, left = judge(self.design, MAIN_RECORD, with_entries(self.data, dropped), self.tree, self.mains)
            uncovered = [line for line in left if line["type"] == "creepage"]
            self.assertEqual(len(uncovered), len(MAIN_PAIRS[tuple(entries[position]["between"])]), position)
            # an entry accepting more than the least gap it covers is refused, naming the gap
            raised = copy.deepcopy(entries)
            raised[position]["accepted_mm"] = round(min(MAIN_PAIRS[tuple(entries[position]["between"])]) + 0.01, 2)
            _, result, _ = judge(self.design, MAIN_RECORD, with_entries(self.data, raised), self.tree, self.mains)
            self.assertTrue(any("below it" in m for m in self.entry_failures(result)), position)
        # an entry naming items no measured pair joins fails as unused
        unused = entries + [dict(entries[MAIN_ENTRIES_BEFORE], between=["U701.5", "/Pump drives/PUMP_S_OPTO_MT"])]
        _, result, _ = judge(self.design, MAIN_RECORD, with_entries(self.data, unused), self.tree, self.mains)
        self.assertTrue(any("reports no shortfall" in m for m in self.entry_failures(result)))


class HeaterWallBoardItemPairEntries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design, cls.data, cls.signed, cls.tree, cls.mains = read_all(WALL, WALL_RECORD, "heater-wall-board.kicad_pro")
        cls.lines, cls.result, cls.left = judge(cls.design, WALL_RECORD, cls.signed, cls.tree, cls.mains)

    def entry_failures(self, result):
        return [v.message for v in result.violations if v.rule == "spacing_exception"
                and int(v.location.rsplit("[", 1)[1].rstrip("]")) >= WALL_ENTRIES_BEFORE]

    def test_the_entries_of_2026_11_29_cover_every_pair_the_check_measures_on_the_committed_wall_board_and_none_is_left(self):
        # SOL-HEATER-WALL-BOARD-SEPARATION-BASIS-CARRIES-THE-SIGNED-GATE-RESISTOR-AND-FLOATING-PAD-PAIRS.C1: The committed separation basis of the heater wall board holds one accepted entry for each of 18 pairs: the 12 gate-resistor pairs of group 1 (the HEAT_C_GATE_R and HEAT_S_GATE_R tracks against the HEAT_C_OPTO_MT, HEAT_C_TRIAC_G, HEAT_S_OPTO_MT and HEAT_S_TRIAC_G tracks, and against pads 1 and 2 of R911, R912, R921 and R922) and the 6 floating-pad pairs of group 2 (pin 5 of U911 against its HEAT_C_OPTO_MT tracks and the OUT_C pour, pin 5 of U921 against its HEAT_S_OPTO_MT track and the OUT_S pour), each entry naming its two items, an accepted distance at or under the gap the check measures, the owner's ground and the bounding element, dated by the owner's decision of 2026-11-29, and the pre-order check on the board reports each pair as accepted by that entry and reports no entry as unused. Out of scope are the 15 pairs fixed in copper (the triac lands and gate tracks against the pours, and pour against pour) and any pair the owner has not decided.
        # SOL-HEATER-WALL-BOARD-POUR-CLEARANCE-REACHES-THE-MAINS-CREEPAGE-BETWEEN-HEATER-LEAD-AND-NEUTRAL.C1: On the committed heater wall board no same-layer pair of items at different mains potentials stands under the signed 2.6 mm creepage figure unless an entry of the board's separation basis covers that pair, and the pre-order check prints a line for each pair that stands under it. Out of scope are the pairs the owner signed and the main board.
        # The wall board's measured pairs under the 2.6 mm creepage that the 24 pad-pair entries do not cover are the gate-resistor tracks, pad 5 of U911 and U921,
        # the triac pad row against the pours, the pours against each other and the gate tracks against pin 2 of T911 and T921; the entries of 2026-11-29 take every one,
        # each at an accepted distance at or under the least gap it covers, and the check prints no creepage line that no entry took.
        entries = self.data["accepted_exceptions"]
        self.assertEqual(len(entries), WALL_ENTRIES_BEFORE + len(WALL_PAIRS))
        self.assertEqual(self.entry_failures(self.result), [])
        self.assertEqual([line["description"] for line in self.left if line["type"] == "creepage"], [])
        self.assertEqual(len(self.signed.exceptions), len(entries))
        for entry in entries[:WALL_ENTRIES_BEFORE]:
            self.assertEqual(str(board_check.iso_date(entry["accepted_on"])), "2026-11-19")
        for entry in entries[WALL_ENTRIES_BEFORE:]:
            key = tuple(entry["between"])
            self.assertIn(key, WALL_PAIRS)
            self.assertLessEqual(entry["accepted_mm"], min(WALL_PAIRS[key]), key)
            self.assertEqual((entry["pair"], entry["constraint"], str(board_check.iso_date(entry["accepted_on"]))),
                             ("mains_to_mains", "creepage", "2026-11-29"))
            self.assertIn("REQ-ACTUATION-CONFIRMATION-001.C10", entry["bounded_by"])
        self.assertEqual(str(board_check.iso_date(self.data["accepted_on"])), "2026-11-29")

    def test_a_missing_entry_an_entry_above_the_gap_and_an_entry_no_pair_uses_are_each_caught(self):
        entries = copy.deepcopy(self.data["accepted_exceptions"])
        for position in range(WALL_ENTRIES_BEFORE, len(entries)):
            dropped = entries[:position] + entries[position + 1:]
            _, result, left = judge(self.design, WALL_RECORD, with_entries(self.data, dropped), self.tree, self.mains)
            # the pair is left as a violation, or a later entry written with between that reaches it (the entry of the nets of two tracks takes a pad of either net)
            # fails because it accepts more than the gap
            self.assertTrue([line for line in left if line["type"] == "creepage"] or self.entry_failures(result), position)
            raised = copy.deepcopy(entries)
            raised[position]["accepted_mm"] = round(min(WALL_PAIRS[tuple(entries[position]["between"])]) + 0.01, 2)
            _, result, _ = judge(self.design, WALL_RECORD, with_entries(self.data, raised), self.tree, self.mains)
            self.assertTrue(any("below it" in m for m in self.entry_failures(result)), position)
        unused = entries + [dict(entries[WALL_ENTRIES_BEFORE], between=["R911.2", "/Steam heater switch/HEAT_S_OPTO_MT"])]
        _, result, _ = judge(self.design, WALL_RECORD, with_entries(self.data, unused), self.tree, self.mains)
        self.assertTrue(any("reports no shortfall" in m for m in self.entry_failures(result)))


if __name__ == "__main__":
    unittest.main()
