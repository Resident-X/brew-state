"""The committed separation basis record of the Sunbeam EM7000 machine, read by the board check's own reader."""
from __future__ import annotations

import datetime
import fractions
import math
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import board_check  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
RECORD = os.path.join("hardware", "sunbeam-em7000", board_check.RECORD_NAME)
DESIGN = board_check.Design(os.path.join("hardware", "sunbeam-em7000", "board", "board.kicad_pro"))
#: The day the reader is told it is: the day the record was signed. A date after it reads as unsigned.
TODAY = datetime.date(2026, 12, 24)
#: How many entries the record holds before its net-pair and same-part entries: the four triac creepage entries and the five connector entries.
ORIGINAL_ENTRIES = 9
#: The opto-triacs whose unconnected pin 5 has two same-part pairs each, held to the full mains figures: a creepage and a clearance entry per pair.
NO_CONNECT_PART_REFS = ("U701", "U711")
#: The gate resistors of the two pump drives hold no entry: the re-laid board (two 2512 resistors and a fuse per pump, pads 4.7 mm apart) has no pair short, so the entries written for the old 1206 parts at 1.8 mm were removed on 2026-12-03.
GATE_RESISTOR_REFS = ()
#: The old 1206 gate resistors whose creepage and clearance entries were removed, and the entry that excused R704 pad 2 against a PUMP_C_MT2 track at 2.05 mm.
REMOVED_GATE_RESISTOR_REFS = ("R704", "R705", "R714", "R715")
REMOVED_GATE_ENTRIES = 2 * len(REMOVED_GATE_RESISTOR_REFS)
#: The 1206 discharge resistors across the mains entry, each with one clearance entry at the package's own 1.80 mm pad gap (their creepage is covered by a net-pair entry).
DISCHARGE_RESISTOR_REFS = ("R101", "R102", "R103", "R104")
#: The same-part creepage entries that name the set N of neutral-referenced nets: the two sense-pad pairs of R105 and R605 to R608.
KEPT_SAME_PART_COUNT = 5
#: The same-part clearance entries: the discharge resistors, the gate resistors, and pin 5 of each opto-triac against pins 4 and 6.
SAME_PART_CLEARANCE_COUNT = len(DISCHARGE_RESISTOR_REFS) + len(GATE_RESISTOR_REFS) + 2 * len(NO_CONNECT_PART_REFS)
#: Every entry the record holds, and how the count came about: 98 were drafted before the layout was finished; the signed run of the layout rule check on the finished board found 29 used by a shortfall and 69 used by none and
#: removed, and reported the four gate-resistor pairs short with no entry, which were added (33); the C606 pad-pair entry was then removed (SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED, 32); the re-laid mains side
#: of 2026-11-14 removed the two R105 creepage entries it no longer reports short (30) and added the twelve same-part clearance entries it reports (42); the re-laid board of 2026-12-03 then removed the eight gate-resistor
#: entries and the R606 creepage entry, which no pair uses any more (33).
EARLIER_EXCEPTIONS = 33
#: The item-pair entries of 2026-11-28: the pairs of pad 5 of U701 and U711 against a track or a via of another net, and of R704 pad 2 against a PUMP_C_MT2 track,
#: written with between, so that an entry covers every pair of its two items the check measures: six pairs stand in four entries (the R704 pad 2 entry was removed with the old gate resistors).
ITEM_PAIR_ENTRIES = 4
EXCEPTION_COUNT = EARLIER_EXCEPTIONS + ITEM_PAIR_ENTRIES
KINGHELM_HEADERS = ("J630", "J635")
DRAFTED_EXCEPTIONS, USED_BY_A_SHORTFALL, REMOVED_AS_USED_BY_NONE = 98, 29, 69
C606_REMOVED, R105_STALE_REMOVED, R606_REMOVED = 1, 2, 1
#: The signature the record and every exception carry: the owner, with the note that Claude entered it on the owner's written instruction.
OWNER = "David Baker"
#: The record's own day: the owner's re-signing of 2026-12-24, with the distances over the bodies of K741 and K201.
RECORD_DAY = "2026-12-24"
#: The owner's re-signing of 2026-12-20, in his words "fine accept": the day of the same-connector entries of the two
#: 9-way harness headers, which moved from the JST PH header's 0.75 mm drill (1.25 mm between hole edges) to the Molex Sherlock header's 0.80 mm (1.20 mm).
SHERLOCK_DAY = "2026-12-20"
SHERLOCK_HEADERS = ("J791", "J821")
SHERLOCK_ACCEPTED_BY = 'David Baker (owner), accepted in session 2026-12-20, words "fine accept"'


UNIT_READS = {
    "paths": [
        "docs/board-design-method.md",
        "docs/sunbeam-em7000/controller-board-design-constraints.md",
        "docs/sunbeam-em7000/controller-board-division.md",
        "hardware/README.md",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/separation-basis.yaml",
    ],
    "tools": [
        "python",
    ],
}


def committed():
    import yaml
    with open(os.path.join(ROOT, RECORD), encoding="utf-8") as handle:
        return yaml, board_check.strict_yaml(yaml, handle.read())


def reading(data=None):
    """What read_record finds of the committed record, or of `data` written in its place, in a temporary folder."""
    import tempfile
    import yaml
    with tempfile.TemporaryDirectory() as folder:
        name = os.path.join("hardware", "sunbeam-em7000", board_check.RECORD_NAME)
        os.makedirs(os.path.join(folder, os.path.dirname(name)))
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            if data is None:
                with open(os.path.join(ROOT, RECORD), encoding="utf-8") as source:
                    handle.write(source.read())
            else:
                yaml.safe_dump(data, handle)
        return board_check.read_record(yaml, folder, DESIGN, name, False, TODAY)


def signed_from(data):
    pair = data["mains_to_low_voltage"]
    return board_check.Signed(float(pair["clearance_mm"]), float(pair["creepage_mm"]), data)


def assert_signed(case, data):
    """The record is signed by the owner: the record and every exception name the owner, give a valid date no later than the day the check runs, and no exception is dated after the record."""
    for holder, label in [(data, "record")] + [(entry, entry.get("between") or entry.get("connector") or entry.get("nets_a")) for entry in data["accepted_exceptions"]]:
        acceptor = holder.get("accepted_by")
        case.assertIsInstance(acceptor, str, label)
        case.assertTrue(acceptor.strip(), label)
        case.assertFalse(board_check.is_placeholder(acceptor), label)
        case.assertIn(OWNER, acceptor, label)
        case.assertIn("owner", acceptor, label)
        day = board_check.iso_date(holder.get("accepted_on"))
        case.assertIsNotNone(day, (label, holder.get("accepted_on")))
        case.assertLessEqual(day, datetime.date.today(), label)
    record_day = board_check.iso_date(data["accepted_on"])
    for entry in data["accepted_exceptions"]:
        case.assertIsNone(board_check.entry_unsigned(entry, record_day, TODAY), entry.get("between") or entry.get("connector") or entry.get("nets_a"))


def assert_reads_clean(case, problems):
    """The check's reader found nothing wrong with the record: signed, in form, with every figure present."""
    case.assertEqual([p.line() for p in problems], [])


class SeparationBasisRecord(unittest.TestCase):
    def test_the_record_is_signed_by_the_owner_on_every_exception_and_the_reader_finds_no_problem(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C1: The committed separation-basis.yaml holds accepted_by and accepted_on at its top level, accepted_by non-empty, naming the owner and not a placeholder, accepted_on a calendar date written YYYY-MM-DD no later than the day the check runs; every entry of accepted_exceptions holds the same two fields under the same tests and dated no later than the record; and the check's own reader reads the record with no problem of any kind and returns it signed. The signed figures equal those the criteria it carries name: mains_to_mains clearance_mm 1.5, terminal_clearance_mm 2.0, creepage_mm 2.6, creepage_ahead_of_fuse_mm 2.6 and entry_fuse F101, mains_to_low_voltage clearance_mm 3.0 and creepage_mm 10.0, pollution degree 2, material group IIIa. A record with its acceptance removed, a placeholder or a future date is read as unsigned by the same reader. Out of scope is the owner's instruction itself.
        # SOL-SEPARATION-BASIS-RECORD-MAINS-TO-MAINS-ACCEPTED-BY-OWNER.C4: With the acceptance committed, the check's reader on the committed record, the existing test route, finds it signed and reports no separation_basis failure of the record as unsigned, and the check's judgement of the record's accepted exceptions, in each of its three entry forms, reports no spacing_exception failure of an entry as unsigned or as dated after the record's own acceptance. Failures that concern a board's layout against the figures are out of scope here.
        yaml, data = committed()
        self.assertIsNot(data.get("synthetic"), True)
        signed, problems = reading()
        assert_reads_clean(self, problems)
        self.assertIsNotNone(signed)
        assert_signed(self, data)
        # the signed figures are those the record's criteria name, and signing changed none of them
        held = data["mains_to_mains"]
        self.assertEqual({key: held[key] for key in ("clearance_mm", "terminal_clearance_mm", "creepage_mm", "creepage_ahead_of_fuse_mm")},
                         {"clearance_mm": 1.5, "terminal_clearance_mm": 2.0, "creepage_mm": 2.6, "creepage_ahead_of_fuse_mm": 2.6})
        self.assertEqual(held["entry_fuse"], "F101")
        self.assertEqual((data["mains_to_low_voltage"]["clearance_mm"], data["mains_to_low_voltage"]["creepage_mm"]), (3.0, 10.0))
        self.assertEqual((data["pollution_degree"], data["material_group"]), (2, "IIIa"))
        self.assertEqual(tuple(signed), (3.0, 10.0))
        # the same reader reads the record as unsigned once its acceptance is removed, a placeholder or a future date, so the checks above can fail
        for broken, what in ((dict((k, v) for k, v in data.items() if k != "accepted_by"), "accepted_by"),
                             (dict((k, v) for k, v in data.items() if k != "accepted_on"), "accepted_on"),
                             (dict(data, accepted_by="tbd"), "accepted_by"), (dict(data, accepted_by="<owner>"), "accepted_by"),
                             (dict(data, accepted_on="2026-12-31"), "accepted_on"), (dict(data, accepted_on="5 November"), "accepted_on")):
            found, problems = reading(broken)
            self.assertIsNone(found, (what, broken.get(what)))
            self.assertTrue(any(p.location.endswith(what) and "unsigned" in p.message for p in problems), (what, broken.get(what)))
        # an exception signed later than the record is no acceptance the record covers
        late = [dict(e) for e in data["accepted_exceptions"]]
        late[0]["accepted_on"] = "2026-12-31"
        self.assertIsNotNone(board_check.entry_unsigned(late[0], board_check.iso_date(data["accepted_on"]), datetime.date(2026, 12, 31)))
        for field, value in (("accepted_by", ""), ("accepted_by", "TBD"), ("accepted_on", "2099-01-01"), ("accepted_on", "")):
            self.assertIsNotNone(board_check.entry_unsigned(dict(data["accepted_exceptions"][0], **{field: value}), board_check.iso_date(data["accepted_on"]), TODAY), (field, value))

    def test_the_check_fails_an_exception_entry_that_is_unsigned_or_dated_after_the_record_in_each_of_the_three_entry_forms(self):
        # SOL-SEPARATION-BASIS-RECORD-MAINS-TO-MAINS-ACCEPTED-BY-OWNER.C4: With the acceptance committed, the check's reader on the committed record, the existing test route, finds it signed and reports no separation_basis failure of the record as unsigned, and the check's judgement of the record's accepted exceptions, in each of its three entry forms, reports no spacing_exception failure of an entry as unsigned or as dated after the record's own acceptance. Failures that concern a board's layout against the figures are out of scope here.
        _, data = committed()
        entries = data["accepted_exceptions"]
        forms = {"between": next(i for i, e in enumerate(entries) if board_check.NET_PAIR_FORM_KEY not in e and e.get("pair") != board_check.SAME_CONNECTOR_PAIR),
                 "nets": next(i for i, e in enumerate(entries) if board_check.NET_PAIR_FORM_KEY in e),
                 "connector": next(i for i, e in enumerate(entries) if e.get("pair") == board_check.SAME_CONNECTOR_PAIR)}
        record_day = board_check.iso_date(data["accepted_on"])
        after = record_day + datetime.timedelta(days=1)
        later = record_day + datetime.timedelta(days=6)

        def refusals(index, today, **change):
            changed = [dict(e) for e in entries]
            changed[index].update(change)
            signed, problems = reading(dict(data, accepted_exceptions=changed))
            self.assertIsNotNone(signed)
            self.assertEqual(problems, [])
            judged = board_check.judge_exceptions(DESIGN, RECORD, signed, [], ["kicad_pcb"], today, set())
            return [v for v in judged.violations if v.rule == "spacing_exception" and v.location.endswith(f"accepted_exceptions[{index}]")
                    and "is not an acceptance, so it excuses nothing" in v.message]

        for form, index in forms.items():
            # the signed entry as committed is not refused as unsigned
            self.assertEqual(refusals(index, TODAY), [], form)
            for change, said in (({"accepted_by": ""}, "accepted_by"), ({"accepted_by": "tbd"}, "placeholder"),
                                 ({"accepted_by": None}, "accepted_by"), ({"accepted_on": "soon"}, "not a valid calendar date"),
                                 ({"accepted_on": "2099-01-01"}, "later than today")):
                found = refusals(index, TODAY, **change)
                self.assertEqual(len(found), 1, (form, change))
                self.assertIn(said, found[0].message, (form, change))
                self.assertIn(f"accepted_exceptions[{index}]", found[0].message)
            # dated after the record's own acceptance, though not after the day the check runs
            found = refusals(index, later, accepted_on=after.isoformat())
            self.assertEqual(len(found), 1, form)
            self.assertIn(f"later than the record's own accepted_on {record_day.isoformat()}", found[0].message)

    def test_every_barrier_has_exactly_one_type_and_the_floor_holds_on_its_own_figures(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: Every barrier named has exactly one barrier_types entry, giving its insulation type, basic or reinforced, whether its low-voltage side is bonded to protective earth, the low-voltage parts a person can touch beyond it (such as a service port, the operator's controls or the enclosure), and the part or spacing that forms it; The mains-to-low-voltage clearance and creepage are at or above the floor those rows give. It also runs the check's floor rule on the record's own figures taken as signed and finds no violation.
        _, data = committed()
        names = data["barriers"]
        self.assertEqual(sorted(entry["barrier"] for entry in data["barrier_types"]), sorted(names))
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed_from(data)), [])

    def test_a_figure_below_its_floor_is_caught_by_the_same_rule(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: The mains-to-low-voltage clearance and creepage are at or above the floor those rows give.
        _, data = committed()
        for key in ("clearance_mm", "creepage_mm"):
            low = dict(data, mains_to_low_voltage=dict(data["mains_to_low_voltage"], **{key: 0.5}))
            found = board_check.separation_floor(DESIGN, RECORD, signed_from(low))
            self.assertEqual(len(found), 1, key)
            self.assertIn(f"mains_to_low_voltage.{key}", found[0].location)

    def test_every_barrier_is_reinforced_and_the_pressure_sensors_are_functional_insulation_not_a_barrier(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: Every barrier named has exactly one barrier_types entry, giving its insulation type, basic or reinforced, whether its low-voltage side is bonded to protective earth, the low-voltage parts a person can touch beyond it (such as a service port, the operator's controls or the enclosure), and the part or spacing that forms it;
        _, data = committed()
        with open(os.path.join(ROOT, RECORD), encoding="utf-8") as handle:
            text = handle.read()
        types = {entry["barrier"]: entry["insulation"] for entry in data["barrier_types"]}
        self.assertEqual(len(types), 8)
        self.assertEqual(set(types.values()), {"reinforced"}, types)
        self.assertNotIn("pressure-sensor-water-path", data["barriers"])
        self.assertNotIn("pressure-sensor-water-path", types)
        # the removed barrier is recorded as functional insulation, with its reason
        self.assertIn("functional\n# insulation, and no barrier is declared for it", text)
        self.assertIn("DEC-PRESSURE-SENSOR-INSULATION-IS-FUNCTIONAL", text)
        # the record's own day follows its latest re-signing (2026-12-24, the distances over the bodies of K741 and K201); the 2026-12-09 signing stays in accepted_by
        self.assertEqual(data["accepted_on"], RECORD_DAY)
        self.assertIn("Sign both (Recommended)", data["accepted_by"])
        strongest = max(types.values(), key=board_check.STRENGTH.get)
        self.assertEqual(strongest, "reinforced")

    def test_the_record_states_the_inputs_the_figures_are_read_at(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: It states: the named standard, or a cited, freely available derivation of its tables; the declared supply, and the working voltage at the top of its span; the pollution degree, taken as 3 unless the boards are protected against moisture, and saying which; the material group, with its reason; the environment, with water, steam and repeated heating; the overvoltage category and the altitude; the barriers; only the table rows its own inputs select, never a whole table, each with its citation.
        _, data = committed()
        for key in ("standard", "supply", "working_voltage", "pollution_degree", "material_group", "environment",
                    "overvoltage_category", "altitude_m", "table_rows"):
            self.assertTrue(data.get(key), key)
        self.assertEqual(board_check.basis_voltage(data["working_voltage"]), 253.0)
        self.assertEqual(data["pollution_degree"], 2)
        for row in data["table_rows"]:
            self.assertTrue(all(row["citation"][k].strip() for k in board_check.CITATION_KEYS))
        strongest = max((entry["insulation"] for entry in data["barrier_types"]), key=board_check.STRENGTH.get)
        for row in data["table_rows"]:
            # a row of basic insulation is the floor of the mains-to-mains figures, so it is read at its own insulation; a functional band row sits below the supply voltage by design and is read by the net-pair band, not the floor
            if row["inputs"].get("insulation") != "functional":
                self.assertTrue(board_check.row_applies(row["inputs"], data, 253.0, row["inputs"].get("insulation", strongest)), row["inputs"])
            for key in ("overvoltage_category", "pollution_degree", "material_group", "altitude_m"):
                if key in row["inputs"]:
                    self.assertEqual(row["inputs"][key], data[key], key)

    def test_a_barrier_without_an_entry_is_refused(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: Every barrier named has exactly one barrier_types entry, giving its insulation type, basic or reinforced, whether its low-voltage side is bonded to protective earth, the low-voltage parts a person can touch beyond it (such as a service port, the operator's controls or the enclosure), and the part or spacing that forms it;
        _, data = committed()
        short = dict(data, barrier_types=data["barrier_types"][1:])
        _, problems = reading(short)
        self.assertTrue(any("holds no entry" in p.message for p in problems))

    def test_an_input_no_table_row_is_read_at_leaves_the_figure_without_a_floor(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: The mains-to-low-voltage clearance and creepage are at or above the floor those rows give.
        _, data = committed()
        low_clearance = ["mains_to_low_voltage.clearance_mm"]
        low_creepage = ["mains_to_low_voltage.creepage_mm"]
        mains_clearance = ["mains_to_mains.clearance_mm", "mains_to_mains.terminal_clearance_mm"]
        mains_creepage = ["mains_to_mains.creepage_mm", "mains_to_mains.creepage_ahead_of_fuse_mm"]
        # each mutation leaves the rows as drafted and changes the input they are read at; the keys are the figures left with no applicable row
        mutations = [("altitude_m", 3000, low_clearance + mains_clearance),
                     ("material_group", "IIIb", low_creepage + mains_creepage),
                     ("pollution_degree", 3, low_clearance + low_creepage + mains_clearance + mains_creepage),
                     ("overvoltage_category", 3, low_clearance + mains_clearance),
                     ("working_voltage", "400 V rms", low_clearance + low_creepage + mains_clearance + mains_creepage)]
        for key, value, figures in mutations:
            found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, **{key: value})))
            self.assertEqual(sorted(p.location.split(" ", 1)[1] for p in found), sorted(figures), key)
            self.assertTrue(all("no table row" in p.message for p in found), key)

    def test_an_input_the_floor_needs_and_the_record_lacks_is_refused(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: It states: the named standard, or a cited, freely available derivation of its tables; the declared supply, and the working voltage at the top of its span; the pollution degree, taken as 3 unless the boards are protected against moisture, and saying which; the material group, with its reason; the environment, with water, steam and repeated heating; the overvoltage category and the altitude; the barriers; only the table rows its own inputs select, never a whole table, each with its citation.
        _, data = committed()
        for key in ("overvoltage_category", "altitude_m"):
            found = board_check.separation_floor(DESIGN, RECORD, signed_from({k: v for k, v in data.items() if k != key}))
            self.assertEqual([p.location for p in found], [f"{RECORD} {key}"], key)
        found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, working_voltage="about 253 V")))
        self.assertEqual([p.location for p in found], [f"{RECORD} working_voltage"])

    def test_a_duplicate_or_incomplete_barrier_entry_is_refused(self):
        # SOL-HW-SEPARATION-BASIS-SIGNED.C1: Every barrier named has exactly one barrier_types entry, giving its insulation type, basic or reinforced, whether its low-voltage side is bonded to protective earth, the low-voltage parts a person can touch beyond it (such as a service port, the operator's controls or the enclosure), and the part or spacing that forms it;
        _, data = committed()
        entries = data["barrier_types"]
        _, problems = reading(dict(data, barrier_types=entries + [dict(entries[0])]))
        self.assertTrue(any("already describes" in p.message for p in problems))
        for key in ("touchable", "formed_by", "insulation", "earth_bonded"):
            incomplete = [{k: v for k, v in entries[0].items() if k != key}] + entries[1:]
            _, problems = reading(dict(data, barrier_types=incomplete))
            self.assertTrue(any(key in p.message for p in problems), key)


BOARD = os.path.join("hardware", "sunbeam-em7000", "main-board", "main-board.kicad_pcb")
#: The pump triacs, whose two-lead land the main board draws.
TRIAC_REFS = ("T701", "T711")
#: How close the recorded figure must be to the land's measured edge-to-edge distance, in mm.
LAND_TOLERANCE_MM = 0.01


def triac_pads():
    """The numbered pads of each pump triac as the main board draws them, by reference (the unnumbered paste pads are no lead or tab)."""
    import board_geometry
    import sexpr
    with open(os.path.join(ROOT, BOARD), encoding="utf-8") as handle:
        tree = sexpr.parse_one(handle.read())
    table = board_geometry.net_table(tree)
    footprints = board_check.board_footprints(tree)
    return {ref: [pad for pad in board_geometry.footprint_pads(footprints[ref], table) if pad.number] for ref in TRIAC_REFS}


def check_triac_entries(case, data, pads):
    """The record's entries for the pump triacs against the land: `pads` maps each reference to the numbered Pad objects of its land."""
    import board_geometry
    held = data["mains_to_mains"]
    record_day = board_check.iso_date(data["accepted_on"])
    case.assertIsNotNone(record_day)
    for ref, land in pads.items():
        numbers = {pad.number: pad for pad in land}
        case.assertEqual(sorted(numbers), ["1", "2", "3"], ref)
        entries = [e for e in data["accepted_exceptions"] if "between" in e and any(pad.split(".")[0] == ref for pad in e["between"])]
        for entry in entries:
            case.assertEqual(len(entry["between"]), 2, entry["between"])
            for pad in entry["between"]:
                case.assertEqual(pad.split(".")[0], ref, entry["between"])
                case.assertIn(pad.split(".")[1], numbers, entry["between"])
        pairs = [frozenset(e["between"]) for e in entries]
        case.assertEqual(len(pairs), len(set(pairs)), ref)
        # every pair of the land: measured, and an entry if and only if the measure is under the signed creepage
        measured = {}
        for one, other in ((a, b) for a in sorted(numbers) for b in sorted(numbers) if a < b):
            measured[frozenset((f"{ref}.{one}", f"{ref}.{other}"))] = board_geometry.polygon_distance(numbers[one].outline(), numbers[other].outline())
        for pair, distance in measured.items():
            if distance >= held["creepage_mm"]:
                case.assertNotIn(pair, pairs, (sorted(pair), distance))
            else:
                case.assertIn(pair, pairs, (sorted(pair), distance))
        # the entries are the tab pad against each outer lead pad
        case.assertEqual(set(pairs), {frozenset((f"{ref}.2", f"{ref}.1")), frozenset((f"{ref}.2", f"{ref}.3"))}, ref)
        for entry in entries:
            label = entry["between"]
            case.assertEqual(entry["pair"], "mains_to_mains", label)
            case.assertEqual(entry["constraint"], "creepage", label)
            case.assertEqual(entry["accepted_mm"], 2.0, label)
            distance = measured[frozenset(entry["between"])]
            case.assertLessEqual(abs(entry["accepted_mm"] - distance), LAND_TOLERANCE_MM, label)
            case.assertGreaterEqual(distance + LAND_TOLERANCE_MM / 10, held["terminal_clearance_mm"], label)
            case.assertLess(distance, held["creepage_mm"], label)
            for key in ("reason", "bounded_by"):
                case.assertIsInstance(entry.get(key), str, (label, key))
                case.assertTrue(entry[key].strip(), (label, key))
            case.assertIn("tab pad", entry["reason"], label)
            case.assertIn("lead pad", entry["reason"], label)
            lead = next(pad.split(".")[1] for pad in entry["between"] if not pad.endswith(".2"))
            case.assertIn(f"lead pad of pin {lead}", entry["reason"], label)
            case.assertIn(f"lead pad {lead}", entry["bounded_by"], label)
            acceptor = entry.get("accepted_by")
            case.assertIsInstance(acceptor, str, label)
            case.assertTrue(acceptor.strip(), label)
            day = board_check.iso_date(entry.get("accepted_on"))
            case.assertIsNotNone(day, label)
            case.assertLessEqual(day, record_day, label)



class MainsToMainsRecord(unittest.TestCase):
    """The committed record's mains_to_mains figures, table rows and accepted exceptions, read through the check's own reader."""

    def test_the_mains_to_mains_mapping_holds_the_four_figures_and_the_entry_fuse(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C4: The committed record's mains_to_mains holds creepage_mm 2.6 and creepage_ahead_of_fuse_mm 2.6, clearance_mm 1.5, terminal_clearance_mm 2.0, entry_fuse F101 and the same held_at_reinforced pairs as before, and its mains_to_low_voltage holds clearance_mm 3.0 and creepage_mm 10.0. The check's own reader reads it with no problem other than the unsigned acceptance. Out of scope is any figure not named here.
        _, data = committed()
        assert_signed(self, data)
        held = data["mains_to_mains"]
        self.assertEqual({key: held[key] for key in ("clearance_mm", "terminal_clearance_mm", "creepage_mm", "creepage_ahead_of_fuse_mm")},
                         {"clearance_mm": 1.5, "terminal_clearance_mm": 2.0, "creepage_mm": 2.6, "creepage_ahead_of_fuse_mm": 2.6})
        self.assertEqual(held["entry_fuse"], "F101")
        self.assertIn("held_at_reinforced", held)
        self.assertEqual((data["mains_to_low_voltage"]["clearance_mm"], data["mains_to_low_voltage"]["creepage_mm"]), (3.0, 10.0))
        self.assertEqual(board_check.read_mains_to_mains(DESIGN, RECORD, data), [])
        _, problems = reading()
        assert_reads_clean(self, problems)
        for key in held:
            if key == "downstream_basis":
                continue
            without = dict(data, mains_to_mains={k: v for k, v in held.items() if k != key})
            _, problems = reading(without)
            self.assertTrue(any(f"mains_to_mains.{key}" in p.location or key in p.message for p in problems), key)

    def test_the_entry_fuse_must_be_a_reference_the_record_names_and_the_figures_stay_in_order(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C4: The committed record's mains_to_mains holds creepage_mm 2.6 and creepage_ahead_of_fuse_mm 2.6, clearance_mm 1.5, terminal_clearance_mm 2.0, entry_fuse F101 and the same held_at_reinforced pairs as before, and its mains_to_low_voltage holds clearance_mm 3.0 and creepage_mm 10.0. The check's own reader reads it with no problem other than the unsigned acceptance. Out of scope is any figure not named here.
        _, data = committed()
        held = data["mains_to_mains"]
        for key, value in (("entry_fuse", ""), ("clearance_mm", 0), ("creepage_mm", "2.6")):
            _, problems = reading(dict(data, mains_to_mains=dict(held, **{key: value})))
            self.assertTrue(any(f"mains_to_mains.{key}" in p.location for p in problems), key)
        _, problems = reading(dict(data, mains_to_mains=dict(held, terminal_clearance_mm=1.0)))
        self.assertTrue(any("terminal_clearance_mm" in p.location for p in problems))

    def test_every_figure_rests_on_a_cited_row_and_a_figure_below_its_floor_fails(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C5: The record's derived basic creepage row has working_voltage_v 253, pollution_degree 2 and material_group IIIa, figure creepage_mm 2.6, and a citation that names the 250 V row (2.5 mm) and the 320 V row (3.2 mm) of the pollution degree 2 material group III column of IEC 60664-1 Table F.4, the arithmetic giving 2.53 mm, the clause that allows the interpolation (IEC 60664-1:2007 clause 5.2.4), the 0.1 mm margin over the standard's own rounded 2.5 mm, and that the rows are read from reproductions and not from the standard. The citation keeps the fallback of the 320 V row, 3.2 mm, should the household-appliance standard refuse interpolation. Out of scope is the standard's own text.
        _, data = committed()
        rows = data["table_rows"]
        by = {}
        for row in rows:
            inputs = row["inputs"]
            by[(inputs.get("insulation"), inputs.get("location", "conductor"), tuple(sorted(row["figure"])))] = row
            self.assertTrue(all(row["citation"][key].strip() for key in board_check.CITATION_KEYS), row["inputs"])
        clearance = by[("basic", "conductor", ("clearance_mm",))]
        terminal = by[("basic", "terminal", ("clearance_mm",))]
        derived = by[("basic", "conductor", ("creepage_mm",))]
        self.assertEqual(sum(1 for row in rows if row["inputs"].get("insulation") == "basic" and "creepage_mm" in row["figure"]), 1)
        self.assertEqual(clearance["inputs"].get("working_voltage_v"), 300)
        self.assertIn("2.5 kV", clearance["citation"]["locator"])
        self.assertEqual(terminal["inputs"]["location"], "terminal")
        self.assertEqual(terminal["figure"]["clearance_mm"], 2.0)
        self.assertEqual(derived["inputs"]["working_voltage_v"], 253)
        self.assertEqual(derived["inputs"]["material_group"], data["material_group"])
        self.assertEqual(derived["figure"]["creepage_mm"], 2.6)
        self.assertEqual((derived["inputs"]["pollution_degree"], derived["inputs"]["material_group"]), (2, "IIIa"))
        cited = " ".join(derived["citation"].values())
        for phrase in ("250 V", "320 V", "2.5 mm", "3.2 mm", "2.5 + (3.2 - 2.5) x (253 - 250) / (320 - 250)", "2.53 mm", "clause 5.2.4", "0.1 mm",
                       "pollution degree 2", "reproductions", "not the standard"):
            self.assertIn(phrase, cited)
        # the floor rule finds nothing below its floor on the record's own figures, and each figure is held to its row
        signed = signed_from(data)
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed), [])
        for key, low in (("creepage_mm", 2.5), ("creepage_ahead_of_fuse_mm", 2.5), ("clearance_mm", 1.4), ("terminal_clearance_mm", 1.9)):
            held = dict(data["mains_to_mains"], **{key: low})
            if key == "clearance_mm":
                held["terminal_clearance_mm"] = 2.0
            found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, mains_to_mains=held)))
            self.assertEqual([p.location.split(" ", 1)[1] for p in found], [f"mains_to_mains.{key}"], key)
            self.assertIn("below the", found[0].message)
        # the figures at their floor pass
        at_floor = dict(data["mains_to_mains"], creepage_mm=2.6, creepage_ahead_of_fuse_mm=2.6, clearance_mm=1.5, terminal_clearance_mm=2.0)
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, mains_to_mains=at_floor))), [])
        # a row removed leaves its figure with no floor, which fails by name
        for position, row in enumerate(rows):
            if row in (clearance, terminal, derived):
                short = dict(data, table_rows=rows[:position] + rows[position + 1:])
                found = board_check.separation_floor(DESIGN, RECORD, signed_from(short))
                self.assertTrue(found and all("no table row" in p.message for p in found), position)

    def test_the_four_triac_entries_are_signed_creepage_entries_and_the_twelve_clearance_entries_each_name_two_pads_of_one_part(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-PUMP-TRIAC-EXCEPTIONS-FOLLOW-THE-LAND-DRAWN.C1: accepted_exceptions holds four mains_to_mains creepage entries for the pump triacs, one for each of T701 and T711 for the tab pad (pad 2) against each outer lead pad (pads 1 and 3) of the two-lead land the main board draws for it, which has no middle-lead pad, each with accepted_mm 2.0, and holds no entry naming a pad the land lacks, so none for a pair of lead pads of one triac. Each such entry's accepted_mm equals the edge-to-edge distance between its two pads read from that land, to 0.01 mm, which is at or above the signed terminal clearance and under the signed creepage; it names the one pair of pads it excuses in between; its reason and bounding element are each non-empty and name the tab pad and the lead pad; and it carries the owner's accepted_by and accepted_on, dated no later than the record. A pair at or above the signed creepage has no entry. Out of scope: choosing a different triac, the owner's acceptance, the entries for R105 and the 1206 series resistors that their own leaves hold, and the mains-to-low-voltage entries.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C2: The committed record's accepted_exceptions holds 42 entries: 4 pump-triac tab-to-lead creepage entries at 2.0 mm, 5 same-connector hole_to_hole entries, 3 at 1.25 mm for J791, J821 and J861 and 2 at 1.15 mm for J630 and J635, 7 net-pair entries, 6 same-part creepage entries, 12 same-part clearance entries, 4 opto-triac pin-5 creepage entries at 0.76 mm for U701 and U711, and 4 gate-resistor creepage entries. The test states why the count is 42 and not the 98 drafted before the layout was finished: 29 entries were used by a shortfall of the finished layout and the other 69 are removed, the 4 gate-resistor entries were added to the 29, the C606 pad-pair entry was removed on 2026-11-07 (SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED), the 2 R105 creepage entries the re-laid mains side no longer reports short were removed on 2026-11-14, and the 12 same-part clearance entries that layout reports short were added on 2026-11-14. Every entry's pair is mains_to_mains or same_connector_pins, every entry has a non-empty reason and bounding element, and each between entry names two pads of one part. Out of scope is any figure not named here.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C4: The committed record holds six same-part creepage entries, for the two sense-pad pairs of R105 (pad 1 with pad 2 and pad 4 with pad 3) and R605 to R608, and none for C606 or for the R105 pairs pad 1 with pad 3 and pad 4 with pad 2, whose entries were removed as stale on 2026-11-07 (C606, SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED) and on 2026-11-14 (R105), each with accepted_mm equal to the pair's edge-to-edge pad gap in the layout, each below 1.5 mm and below the signed creepage, each of pair mains_to_mains, naming the part and the set N of neutral-referenced nets with a working voltage under 10 V in its reason and the entry fuse and branch fuses in its bounding element. It also holds twelve same-part clearance entries, each between two pads of one part, for R101 to R104, R704, R705, R714 and R715 at 1.8 mm and for pad 5 of U701 and of U711 with pads 4 and 6 at 0.76 mm, each of pair mains_to_mains, each with accepted_mm equal to the pair's gap in the layout and below the signed terminal clearance of 2.0 mm, each stating in its reason that the gap is the part's own pad gap and the entry excuses only that pair. It holds no same-part entry for a pair under 1.5 mm that the finished layout reports no shortfall for, the C606 pair and the two R105 pairs named above included. Out of scope is a pair of 1.5 mm or more.
        # The layout rule check on the re-laid mains side reports twelve pairs of pads of one part short of the 2.0 mm pad-to-pad terminal clearance, so the record holds twelve clearance entries, each for the one pair it names.
        _, data = committed()
        assert_signed(self, data)
        held = data["mains_to_mains"]
        entries = [e for e in data["accepted_exceptions"] if e["pair"] == "mains_to_mains" and e["constraint"] == "clearance" and "between" in e]
        self.assertEqual(len(entries), SAME_PART_CLEARANCE_COUNT)
        self.assertEqual(len(entries), 8)
        expected = {frozenset((f"{ref}.1", f"{ref}.2")): 1.8 for ref in DISCHARGE_RESISTOR_REFS + GATE_RESISTOR_REFS}
        expected.update({frozenset((f"{ref}.5", f"{ref}.{other}")): 1.54 for ref in NO_CONNECT_PART_REFS for other in (4, 6)})
        self.assertEqual({frozenset(e["between"]): e["accepted_mm"] for e in entries}, expected)
        self.assertEqual(len(expected), 8, "no pair is entered twice")
        # the old gate-resistor pairs are absent: their 1.8 mm entries were removed with the 1206 parts
        self.assertEqual([e for e in data["accepted_exceptions"] if "between" in e and e["between"][0].split(".")[0] in REMOVED_GATE_RESISTOR_REFS], [])
        for entry in entries:
            with self.subTest(between=entry["between"]):
                self.assertEqual(len({pad.split(".")[0] for pad in entry["between"]}), 1)
                self.assertLess(entry["accepted_mm"], held["terminal_clearance_mm"])
                self.assertIn("falls short of the 2.0 mm pad-to-pad terminal clearance", entry["reason"])
                self.assertIn("The part is not changed, and the entry excuses only this pair of pads", entry["reason"])
                self.assertTrue(entry["reason"].strip() and entry["bounded_by"].strip())
                self.assertEqual(entry["accepted_on"], "2026-11-18")
        # the triacs' two-lead land has no middle-lead pad, so no entry names the pair of lead pads, and the tab pad is excused at 2.0 mm of creepage
        creepage = [e for e in data["accepted_exceptions"][:ORIGINAL_ENTRIES] if e["pair"] == "mains_to_mains"]
        self.assertEqual({(tuple(e["between"]), e["accepted_mm"]) for e in creepage},
                         {(("T701.2", "T701.1"), 2.0), (("T701.2", "T701.3"), 2.0), (("T711.2", "T711.1"), 2.0), (("T711.2", "T711.3"), 2.0)})
        for entry in creepage:
            self.assertEqual(entry["constraint"], "creepage")
            self.assertLess(entry["accepted_mm"], held["creepage_mm"])
            self.assertTrue(entry["reason"].strip() and entry["bounded_by"].strip())
        pairs = {frozenset(e["between"]) for e in data["accepted_exceptions"] if "between" in e}
        self.assertNotIn(frozenset(("T701.1", "T701.3")), pairs)
        # the parts that hold a pad-pair clearance entry are the discharge resistors, the gate resistors and the two opto-triacs, and no triac, shunt or sense resistor does
        parts = {pad.split(".")[0] for e in data["accepted_exceptions"] if "between" in e and e["constraint"] == "clearance" for pad in e["between"]}
        self.assertEqual(parts, set(DISCHARGE_RESISTOR_REFS + GATE_RESISTOR_REFS + NO_CONNECT_PART_REFS))
        self.assertTrue(parts.isdisjoint({"T701", "T711", "R105", "R605", "R606", "R607", "R608"}))
        # the reader finds the entries well formed and the record signed
        _, problems = reading()
        assert_reads_clean(self, problems)
        # an entry missing a key, or naming one pad, is refused by the same reader
        first = data["accepted_exceptions"][0]
        for key in ("between", "accepted_mm", "reason", "bounded_by"):
            broken = [{k: v for k, v in first.items() if k != key}] + data["accepted_exceptions"][1:]
            _, problems = reading(dict(data, accepted_exceptions=broken))
            self.assertTrue(any(key in p.message for p in problems), key)
        _, problems = reading(dict(data, accepted_exceptions=[dict(first, between=["T701.2"])] + data["accepted_exceptions"][1:]))
        self.assertTrue(any("between" in p.location for p in problems))

    def test_the_pump_triac_entries_equal_the_land_the_board_draws_and_a_fault_in_either_is_refused(self):
        # SOL-SEPARATION-BASIS-PUMP-TRIAC-EXCEPTIONS-FOLLOW-THE-LAND-DRAWN.C1: accepted_exceptions holds four mains_to_mains creepage entries for the pump triacs, one for each of T701 and T711 for the tab pad (pad 2) against each outer lead pad (pads 1 and 3) of the two-lead land the main board draws for it, which has no middle-lead pad, each with accepted_mm 2.0, and holds no entry naming a pad the land lacks, so none for a pair of lead pads of one triac. Each such entry's accepted_mm equals the edge-to-edge distance between its two pads read from that land, to 0.01 mm, which is at or above the signed terminal clearance and under the signed creepage; it names the one pair of pads it excuses in between; its reason and bounding element are each non-empty and name the tab pad and the lead pad; and it carries the owner's accepted_by and accepted_on, dated no later than the record. A pair at or above the signed creepage has no entry. Out of scope: choosing a different triac, the owner's acceptance, the entries for R105 and the 1206 series resistors that their own leaves hold, and the mains-to-low-voltage entries.
        _, data = committed()
        pads = triac_pads()
        check_triac_entries(self, data, pads)
        # the land's own distances: the tab pad stands 2.00 mm from each outer lead pad
        import board_geometry
        for ref, land in pads.items():
            by = {pad.number: pad for pad in land}
            self.assertAlmostEqual(board_geometry.polygon_distance(by["2"].outline(), by["1"].outline()), 2.0, delta=0.01, msg=ref)
            self.assertAlmostEqual(board_geometry.polygon_distance(by["2"].outline(), by["3"].outline()), 2.0, delta=0.01, msg=ref)

        import copy

        def entries_of(changed):
            return dict(data, accepted_exceptions=changed)

        def edit(ref, other, **fields):
            """The record with the entry for the tab pad and `other` of `ref` changed."""
            target = frozenset((f"{ref}.2", f"{ref}.{other}"))
            return entries_of([dict(e, **fields) if "between" in e and frozenset(e["between"]) == target else e for e in data["accepted_exceptions"]])

        def added(between):
            entry = next(e for e in data["accepted_exceptions"] if e.get("between") and e["between"][0] == "T701.2")
            return entries_of(data["accepted_exceptions"] + [dict(entry, between=between)])

        def removed(ref, other):
            target = frozenset((f"{ref}.2", f"{ref}.{other}"))
            return entries_of([e for e in data["accepted_exceptions"] if not ("between" in e and frozenset(e["between"]) == target)])

        def moved(ref, gap):
            """The land of `ref` with its pad 1 moved along x so that its gap to the tab pad is `gap` mm."""
            land = []
            for pad in pads[ref]:
                pad = copy.copy(pad)
                if pad.number == "1":
                    pad.centre = (pad.centre[0] + gap - 2.0, pad.centre[1])
                land.append(pad)
            return dict(pads, **{ref: land})

        faults = [
            ("accepted_mm 2.05, over 0.01 off the land", edit("T701", "1", accepted_mm=2.05), pads),
            ("accepted_mm 1.9", edit("T711", "3", accepted_mm=1.9), pads),
            ("lead-pair entry for T711", added(["T711.1", "T711.3"]), pads),
            ("lead-pair entry for T701", added(["T701.1", "T701.3"]), pads),
            ("entry removed", removed("T701", "3"), pads),
            ("entry removed for T711", removed("T711", "1"), pads),
            ("entry for a pad the land lacks", added(["T701.2", "T701.4"]), pads),
            ("entry for the middle lead pad against a lead", added(["T701.4", "T701.1"]), pads),
            ("constraint changed to clearance", edit("T701", "1", constraint="clearance"), pads),
            ("reason without the tab pad", edit("T701", "3", reason="The lead pad of pin 3 stands 2.00 mm from pin 2."), pads),
            ("reason without the lead pad", edit("T711", "3", reason="The tab pad stands 2.00 mm from pin 3."), pads),
            ("empty bounded_by", edit("T711", "1", bounded_by=""), pads),
            ("bounded_by of the other lead pad", edit("T711", "1", bounded_by=next(e for e in data["accepted_exceptions"] if e.get("between") == ["T711.2", "T711.3"])["bounded_by"]), pads),
            ("no accepted_by", edit("T711", "1", accepted_by=""), pads),
            ("accepted after the record", edit("T701", "1", accepted_on="2099-01-01"), pads),
            ("land gap 1.5 mm, under the terminal clearance and the entry understating", data, moved("T701", 1.5)),
            ("land gap 2.7 mm, at or above the creepage with an entry still present", data, moved("T701", 2.7)),
            ("land gap 1.5 mm on T711", data, moved("T711", 1.5)),
        ]
        for label, record, land in faults:
            with self.assertRaises(AssertionError, msg=label):
                check_triac_entries(self, record, land)
        # a land gap of 2.005 mm is within 0.01 mm of the entry and is read as the same land
        check_triac_entries(self, data, moved("T701", 2.005))

    def test_the_record_holds_no_mains_to_low_voltage_entry_and_names_none_of_the_bought_parts(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C6: The committed record holds no accepted_exceptions entry of pair mains_to_low_voltage and no entry naming a pad of U601, U602, K201, K731 or K741, because the slots between their pad rows hold the gaps at the signed figure and the check reports no shortfall for them. The check's own reader still reads a mains_to_low_voltage creepage entry in the check's form with no problem and refuses a pair kind outside its vocabulary. The division record's judgement of the four parts is unchanged: the figures inside the parts the board's gaps do not measure stay recorded there against the signed figure and are not excused by an entry. Out of scope is the owner's decision on those figures.
        # The signed run of the layout rule check on the final board found each of the seven drafted bought-part entries (U601 at 8.0 mm, U701 and U711 at 7.0 mm) used by no shortfall: the board's slots between the pad rows hold the gaps of U601, U701, U711 and U602 at their figure, so the record holds none, and the reader keeps the pair kind in its vocabulary.
        _, data = committed()
        assert_signed(self, data)
        entries = [e for e in data["accepted_exceptions"] if e["pair"] == "mains_to_low_voltage"]
        self.assertEqual(entries, [])
        named = {pad.split(".")[0] for e in data["accepted_exceptions"] for pad in e.get("between", [])}
        self.assertTrue(named.isdisjoint({"U601", "U602", "K201", "K731", "K741"}), named)
        # a mains_to_low_voltage creepage entry is still read as well formed, and a pair kind outside the vocabulary is refused
        sample = dict(data["accepted_exceptions"][0], pair="mains_to_low_voltage", between=["U601.10", "U601.11"], accepted_mm=8.0)
        _, problems = reading(dict(data, accepted_exceptions=[sample] + data["accepted_exceptions"]))
        assert_reads_clean(self, problems)
        _, problems = reading(dict(data, accepted_exceptions=[dict(sample, pair="mains_to_ground")] + data["accepted_exceptions"]))
        self.assertTrue(any("pair" in p.location for p in problems))
        _, problems = reading()
        assert_reads_clean(self, problems)

    def test_the_pair_across_the_open_interlock_contact_is_held_at_the_reinforced_figures(self):
        # SOL-SEPARATION-BASIS-SIGNS-MAINS-TO-MAINS-SPACING-AND-EXCEPTIONS.C8: held_at_reinforced in the committed record lists the net pair LINE and LINE1 and the net pair LINE_IN and LINE1, held to 3.0 mm clearance and 10.0 mm creepage, with no credit taken for the relay's own contact gap. The check's reader reads the pair. Other pairs of mains nets are out of scope and take the mains-to-mains figures.
        _, data = committed()
        pairs = data["mains_to_mains"]["held_at_reinforced"]
        self.assertEqual(sorted(sorted(pair) for pair in pairs),
                         sorted([sorted(["/LINE", "/LINE1"]), sorted(["/Mains entry and load feed/LINE_IN", "/LINE1"])]))
        _, problems = reading()
        assert_reads_clean(self, problems)
        self.assertEqual(signed_from(data).mains_to_mains["held_at_reinforced"], pairs)
        # the rules the check appends hold each pair at the mains-to-low-voltage figures, 3.0 mm and 10.0 mm, whatever the mains-to-mains ones are
        rules = board_check.mains_to_mains_rules(signed_from(data))
        for first, second in pairs:
            self.assertIn(f"A.NetName == '{first}' && B.NetName == '{second}'", rules)
        reinforced = rules[rules.index(board_check.REINFORCED_RULE):]
        self.assertEqual(reinforced.count("(min 3mm)"), 2)
        self.assertEqual(reinforced.count("(min 10mm)"), 2)
        # a pair that is not two net names is refused by the reader
        for bad in (["/LINE"], ["/LINE", ""], "LINE LINE1"):
            _, problems = reading(dict(data, mains_to_mains=dict(data["mains_to_mains"], held_at_reinforced=[bad])))
            self.assertTrue(any("held_at_reinforced" in p.location for p in problems), bad)

    def test_a_downstream_creepage_below_the_basic_figure_needs_a_stated_basis(self):
        # SOL-SEPARATION-BASIS-SIGNS-MAINS-TO-MAINS-SPACING-AND-EXCEPTIONS.C9: Before any creepage_mm below creepage_ahead_of_fuse_mm is signed, the record holds downstream_basis stating the prospective fault current at the downstream conductors, the entry fuse's clearing time for a tracking fault between them at that current, and the argument that this satisfies the standard's allowance; until then both creepage figures are the basic 4.1 mm. Figures for the pairs ahead of the fuse are out of scope here.
        _, data = committed()
        held = data["mains_to_mains"]
        self.assertNotIn("downstream_basis", held)
        self.assertEqual(held["creepage_mm"], held["creepage_ahead_of_fuse_mm"])
        lower = dict(held, creepage_mm=2.0)
        _, problems = reading(dict(data, mains_to_mains=lower))
        self.assertTrue(any("downstream_basis" in p.message for p in problems))
        stated = dict(lower, downstream_basis="a prospective fault current and the entry fuse clearing a tracking fault at it")
        _, problems = reading(dict(data, mains_to_mains=stated))
        self.assertFalse(any("downstream_basis" in p.message for p in problems))
        # with a stated basis the floor is the functional row at or above the working voltage, the 320 V band row (3.2 mm), so the lower figure still fails by name
        found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, mains_to_mains=stated)))
        self.assertEqual([p.location.split(" ", 1)[1] for p in found], ["mains_to_mains.creepage_mm"])
        self.assertIn("3.2 mm floor", found[0].message)


DIVISION = os.path.join("docs", "sunbeam-em7000", "controller-board-division.md")


def record_text():
    with open(os.path.join(ROOT, RECORD), encoding="utf-8") as handle:
        return handle.read()


class MainsToMainsReadings(unittest.TestCase):
    """What the committed record and the division record say about the readings behind the mains-to-mains figures."""

    def test_the_division_record_restates_the_signed_figures_and_holds_no_old_bound(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C10: The division record states the new figures at each place it stated the replaced ones, the places being its separation row, assumption A3, the option row on the second division, the paragraph on mains against mains, the rule list, finding 3, D15 and the bracket paragraph, the verification table's creepage row, the verification script's basis constants, expected-output strings and seeded faults, and the sentences reporting pairs under the basic creepage. A search of the record for 4.1 mm as a creepage figure and for pollution degree 3 finds none left unexplained, and the verification script passes on the record as edited. Out of scope is a distance the record chose larger than the figure for its own reason, such as the 5.0 mm wall-edge distance.
        with open(os.path.join(ROOT, DIVISION), encoding="utf-8") as handle:
            text = handle.read()
        _, data = committed()
        held = data["mains_to_mains"]
        # the old bound, and the statement that the basis gives no mains-to-mains figure, are gone wherever they appeared
        for old in ("keeps 3.0 mm in a straight line and 5.0 mm by surface path", "keeps 3.0 mm in a straight line and the basic creepage, 5.0 mm",
                    "3.0 mm straight and 5.0 mm by path", "3.0 mm or more apart and 5.0 mm or more by path",
                    "The file gives no mains-to-mains distance", "The basis states no mains-to-mains distance",
                    "Mains-to-mains spacing is not in the basis", "is held apart by 3.0 mm and 5.0 mm of path",
                    "the basis's basic creepage row, 5.0 mm", "the basis's own creepage row for basic insulation at 320 V"):
            self.assertNotIn(old, text, old)
        # the restatements state the signed figures, the interpolated row selection and the accepted exceptions
        stated = {"clearance": f"{held['clearance_mm']:.1f} mm", "creepage": f"{held['creepage_mm']:.1f} mm",
                  "terminal": f"{held['terminal_clearance_mm']:.1f} mm"}
        for heading in ("| Separation basis |", "| A3 |", "**Mains against mains (A3).**", "3. **Mains-to-mains spacing is signed in the basis"):
            start = text.index(heading)
            row = text[start:text.index("\n", start)]
            self.assertIn(stated["clearance"], row, heading)
            self.assertIn(stated["creepage"], row, heading)
            self.assertIn("exception", row, heading)
        a3 = text[text.index("| A3 |"):]
        a3 = a3[:a3.index("\n")]
        for phrase in ("250 V row (2.5 mm) and 320 V row (3.2 mm)", "pollution degree 2", "253 V", "rounded up", stated["terminal"],
                       "T701 and T711 at 2.0 mm of creepage between the tab and each lead pad", "R105 at 0.51 mm", "1206 gate resistors R704, R705, R714 and R715 at 1.8 mm of creepage and again of clearance",
                       "discharge resistors R101 to R104 at 1.8 mm of clearance", "at 0.76 to 0.85 mm"):
            self.assertIn(phrase, a3, phrase)
        # the entries the layout no longer needs are not listed as exceptions
        for gone in ("C606", "R105 at 0.44 mm", "0.65 to 0.85 mm"):
            self.assertNotIn(gone, a3, gone)
        # the mains-to-earth pair states the same row selection
        d15 = text[text.index("**D15."):]
        d15 = d15[:d15.index("\n")]
        self.assertIn(stated["creepage"], d15)
        self.assertEqual(stated["creepage"], "2.6 mm")
        self.assertIn("same row selection", d15)
        # the script reads the signed mains-to-mains figures from the record and checks the data against them
        script = text[text.index("```python"):]
        for name in ("m_clearance", "m_terminal", "m_creepage", "'mains_to_mains'"):
            self.assertIn(name, script, name)
        data_block = text[text.index("```floorplan-data"):]
        for fragment in (f'"m_clearance": {held["clearance_mm"]}', f'"m_terminal": {held["terminal_clearance_mm"]}',
                         f'"m_creepage": {held["creepage_mm"]}'):
            self.assertIn(fragment, data_block, fragment)

    def test_the_record_signs_group_iiia_on_a_fabrication_notes_requirement_and_cites_no_laminate(self):
        # SOL-SEPARATION-BASIS-SIGNS-MAINS-TO-MAINS-SPACING-AND-EXCEPTIONS.C7: A footnote of the household-appliance standard's creepage tables, as reproduced in two certification reports, allows the lowest material group (IIIb) at pollution degree 3 only up to a working voltage of 50 V. The record signs material_group IIIa. The stated ground is a requirement on the main board's fabrication notes, carried by the main-board layout leaf (SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT): a laminate whose published comparative tracking index is at least 175. No laminate is chosen yet, so the record states that ground as a requirement on the fabrication notes and cites no laminate maker's document. The creepage rows at 253 V are equal for groups IIIa and IIIb (5.0 mm at the 320 V row), so no figure changes. The mains_to_low_voltage 10.0 mm figure rests on the same basis and is unchanged. A reading of the standard's own text, which the reports only reproduce, is out of scope and is noted as unread. The derived row's material_group input is stated as IIIa.
        _, data = committed()
        self.assertEqual(data["material_group"], "IIIa")
        comments = " ".join(line[1:].strip() for line in record_text().splitlines() if line.startswith("#"))
        for phrase in ("requirement on the main board's fabrication notes", "comparative tracking index", "at least 175",
                       "SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT", "no laminate is chosen yet",
                       "equal for IIIa and IIIb", "was not read"):
            self.assertIn(phrase, " ".join(comments.split()), phrase)
        # every row that states a group states IIIa, the derived creepage row included, and the 10.0 mm figure is unchanged
        groups = {row["inputs"]["material_group"] for row in data["table_rows"] if "material_group" in row["inputs"]}
        self.assertEqual(groups, {"IIIa"})
        derived = next(row for row in data["table_rows"] if row["inputs"].get("working_voltage_v") == 253)
        self.assertEqual(derived["inputs"]["material_group"], "IIIa")
        self.assertEqual(data["mains_to_low_voltage"]["creepage_mm"], 10.0)
        self.assertNotIn("only up to a working voltage of 50 V", " ".join(record_text().split()))
        # no laminate maker's document is cited
        self.assertNotIn("laminate maker", " ".join(row["citation"]["document"] for row in data["table_rows"]))

    def test_the_readings_for_the_owner_to_check_are_marked_and_the_interpolation_permission_is_stated_from_the_2007_text(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C5: The record's derived basic creepage row has working_voltage_v 253, pollution_degree 2 and material_group IIIa, figure creepage_mm 2.6, and a citation that names the 250 V row (2.5 mm) and the 320 V row (3.2 mm) of the pollution degree 2 material group III column of IEC 60664-1 Table F.4, the arithmetic giving 2.53 mm, the clause that allows the interpolation (IEC 60664-1:2007 clause 5.2.4), the 0.1 mm margin over the standard's own rounded 2.5 mm, and that the rows are read from reproductions and not from the standard. The citation keeps the fallback of the 320 V row, 3.2 mm, should the household-appliance standard refuse interpolation. Out of scope is the standard's own text.
        _, data = committed()
        terminal = next(row for row in data["table_rows"] if row["inputs"].get("location") == "terminal")
        marked = " ".join(terminal["citation"].values())
        for phrase in ("0.5 mm", "Table 16", "certification reports", "drafter's reading", "unverified", "not found"):
            self.assertIn(phrase, marked, phrase)
        derived = next(row for row in data["table_rows"] if row["inputs"].get("working_voltage_v") == 253)
        cited = " ".join(derived["citation"].values())
        for phrase in ("clause 5.2.4", "clause 5.2.3 for functional insulation", "2007 edition", "2020 edition and AMD1:2025 not read",
                       "drafter's reading", "IEC 60335-1", "not verified", "fallback is the 320 V row, 3.2 mm", "2.5 mm", "design margin of 0.1 mm"):
            self.assertIn(phrase, cited, phrase)
        text = " ".join(" ".join(line[1:].strip() for line in record_text().splitlines() if line.startswith("#")).split())
        for phrase in ("pollution degree 2, material group III: 250 V = 2.5 mm, 320 V = 3.2 mm", "fallback is the 320 V row, 3.2 mm",
                       "linear interpolation for intermediate voltages",
                       "rounds the result to the same number of digits as the table values", "owner, or a test house, confirms",
                       "creepage keeps the larger 10.0 mm figure"):
            self.assertIn(phrase, text, phrase)
        # the old comment that said the 320 V row is used and no interpolation is made is gone
        self.assertNotIn("no interpolation is made", text)
        self.assertNotIn("the next row up, 320 V, is the one used", text)


class BoughtPartsJudged(unittest.TestCase):
    """The four bought parts judged against the signed figures: the division record's judgement, and the record holding no entry for them."""

    def division(self):
        with open(os.path.join(ROOT, DIVISION), encoding="utf-8") as handle:
            text = handle.read()
        start = text.index("### The four parts judged against the signed figures")
        return text[start:text.index("\n## ", start)]

    def rows(self):
        found = {}
        for line in self.division().splitlines():
            if line.startswith("| ") and not line.startswith(("| Part", "|---")):
                cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                found[(cells[0], cells[1])] = cells
        return found

    def test_each_part_and_quantity_has_a_row_with_the_signed_figure_and_absent_where_the_makers_state_nothing(self):
        # SOL-BOUGHT-PART-CREEPAGE-OF-K201-K731-K741-AND-U602-JUDGED.C2: For each of K201, K731, K741 and U602, the committed record and division record show exactly one of three states: the part's published creepage and clearance meet 10.0 mm and 3.0 mm; or the part's board pad gaps are what the check measures and the pad pairs that fall short each carry an accepted_exceptions entry in the check's form, with accepted_mm no greater than the measured gap, a stated ground and a bounding element, left unsigned; or the part is replaced by one in the first or second state. A figure inside the part that the board's pad gaps do not measure (K731's and K741's published creepage over 8 mm, the clearance of the three relays and U602's creepage and clearance where the maker publishes none) is recorded in the division record against the signed figure and counts as absent where unpublished: it is carried by the owner's recorded acceptance of bought-part creepage and put to the owner as an open decision to accept, change the part or find a published figure, and is never excused by an entry the check cannot judge. K201's published creepage, 10 mm coil to contact on the sheet of its HF115F-I/005-1HS3A, equals the signed 10.0 mm and is recorded in the division record as meeting it, with its clearance still counted absent. The owner's signature of the record is out of scope here and belongs to the acceptance leaf.

        rows = self.rows()
        self.assertEqual(sorted(rows), sorted([("K201", "Creepage"), ("K201", "Clearance"), ("K731 and K741", "Creepage"),
                                               ("K731 and K741", "Clearance"), ("U602", "Creepage"), ("U602", "Clearance")]))
        for (part, quantity), cells in rows.items():
            self.assertEqual(len(cells), 7, cells)
            self.assertIn("10.0 mm" if quantity == "Creepage" else "3.0 mm", cells[3], cells)
            self.assertTrue(cells[4] and cells[5], cells)
        # a figure the makers' table calls absent stays absent, and none is turned into an estimate
        for key in (("K201", "Clearance"), ("K731 and K741", "Clearance"), ("U602", "Creepage"), ("U602", "Clearance")):
            self.assertTrue(rows[key][2].startswith("absent"), rows[key])
            self.assertIn("absent", rows[key][4], rows[key])
        # the valve relays' creepage is still the unsplit over 8 mm; the interlock relay's HF115F-I sheet states 10 mm, which equals the signed 10.0 mm and so meets it, and it is no longer called short
        key = ("K731 and K741", "Creepage")
        self.assertIn("over 8 mm", rows[key][2])
        self.assertIn("not shown to meet", rows[key][4])
        self.assertIn("8.0 mm at least, short by up to 2.0 mm (20 %)", rows[key][4])
        key = ("K201", "Creepage")
        self.assertIn("10 mm coil to contact", rows[key][2])
        self.assertNotIn("over 8 mm", rows[key][2])
        self.assertIn("10 mm equals 10.0 mm", rows[key][4])
        self.assertIn("met on a published figure", rows[key][4])
        for phrase in ("not shown to meet", "short by"):
            self.assertNotIn(phrase, rows[key][4])
        self.assertIn("10 mm equals the declared 10.0 mm; clearance still counted absent", rows[key][5])
        # U602's board gap is what the row's arithmetic states; the record holds no entry for it, since the signed run of the layout rule check reported no shortfall for it (the slots hold the gap at its figure), so the figure is the one the row states
        _, data = committed()
        self.assertEqual([e for e in data["accepted_exceptions"] if e["pair"] == "mains_to_low_voltage"], [])
        accepted_mm = 7.6
        arithmetic = rows[("U602", "Creepage")][4]
        facing = round(9.0 - 1.3, 2)
        shortfall = round(data["mains_to_low_voltage"]["creepage_mm"] - facing, 1)
        self.assertEqual((facing, shortfall), (7.7, 2.3))
        self.assertLess(accepted_mm, facing)
        self.assertIn(f"{facing} mm for the facing pairs", arithmetic)
        self.assertIn("7.77 mm for the diagonals", arithmetic)
        self.assertIn(f"short of 10.0 mm by {shortfall} mm ({round(100 * shortfall / 10.0)} %)", arithmetic)
        self.assertIn(f"{accepted_mm} mm each", rows[("U602", "Creepage")][6])

    def test_the_relays_and_the_unpublished_figures_are_left_to_the_owner_and_no_entry_names_them(self):
        # SOL-BOUGHT-PART-CREEPAGE-OF-K201-K731-K741-AND-U602-JUDGED.C2: For each of K201, K731, K741 and U602, the committed record and division record show exactly one of three states: the part's published creepage and clearance meet 10.0 mm and 3.0 mm; or the part's board pad gaps are what the check measures and the pad pairs that fall short each carry an accepted_exceptions entry in the check's form, with accepted_mm no greater than the measured gap, a stated ground and a bounding element, left unsigned; or the part is replaced by one in the first or second state. A figure inside the part that the board's pad gaps do not measure (K731's and K741's published creepage over 8 mm, the clearance of the three relays and U602's creepage and clearance where the maker publishes none) is recorded in the division record against the signed figure and counts as absent where unpublished: it is carried by the owner's recorded acceptance of bought-part creepage and put to the owner as an open decision to accept, change the part or find a published figure, and is never excused by an entry the check cannot judge. K201's published creepage, 10 mm coil to contact on the sheet of its HF115F-I/005-1HS3A, equals the signed 10.0 mm and is recorded in the division record as meeting it, with its clearance still counted absent. The owner's signature of the record is out of scope here and belongs to the acceptance leaf.

        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C6: The committed record holds no accepted_exceptions entry of pair mains_to_low_voltage and no entry naming a pad of U601, U602, K201, K731 or K741, because the slots between their pad rows hold the gaps at the signed figure and the check reports no shortfall for them. The check's own reader still reads a mains_to_low_voltage creepage entry in the check's form with no problem and refuses a pair kind outside its vocabulary. The division record's judgement of the four parts is unchanged: the figures inside the parts the board's gaps do not measure stay recorded there against the signed figure and are not excused by an entry. Out of scope is the owner's decision on those figures.
        text = self.division()
        for phrase in ("accept the figure as published, change the part, or find a published figure",
                       "accept this distance, change the part, or find a published figure", "*Recommendation:* accept K201, K731 and K741",
                       "VDE 0700 and 0631", "Open layout item (not an exception)", "5.06 mm apart", "no exception for it",
                       "K201's clearance absent; K731 and K741's combined over 8 mm and separate clearance absent",
                       "K201's creepage, 10 mm on the HF115F-I sheet, equals the signed 10.0 mm and does not fall below it",
                       "K201 on its published 10 mm, which equals the signed 10.0 mm, and K731 and K741 at their published over 8 mm",
                       "10 mm equals the declared 10.0 mm; clearance still counted absent"):
            self.assertIn(phrase, " ".join(text.split()), phrase)
        _, data = committed()
        assert_signed(self, data)
        parts = {pad.split(".")[0] for e in data["accepted_exceptions"] for pad in e.get("between", [])}
        self.assertTrue(parts.isdisjoint({"K201", "K731", "K741"}), parts)

    def test_no_entry_names_u602_since_the_slots_hold_its_gaps_at_the_figure(self):
        # SOL-BOUGHT-PART-CREEPAGE-OF-K201-K731-K741-AND-U602-JUDGED.C2: For each of K201, K731, K741 and U602, the committed record and division record show exactly one of three states: the part's published creepage and clearance meet 10.0 mm and 3.0 mm; or the part's board pad gaps are what the check measures and the pad pairs that fall short each carry an accepted_exceptions entry in the check's form, with accepted_mm no greater than the measured gap, a stated ground and a bounding element, left unsigned; or the part is replaced by one in the first or second state. A figure inside the part that the board's pad gaps do not measure (K731's and K741's published creepage over 8 mm, the clearance of the three relays and U602's creepage and clearance where the maker publishes none) is recorded in the division record against the signed figure and counts as absent where unpublished: it is carried by the owner's recorded acceptance of bought-part creepage and put to the owner as an open decision to accept, change the part or find a published figure, and is never excused by an entry the check cannot judge. K201's published creepage, 10 mm coil to contact on the sheet of its HF115F-I/005-1HS3A, equals the signed 10.0 mm and is recorded in the division record as meeting it, with its clearance still counted absent. The owner's signature of the record is out of scope here and belongs to the acceptance leaf.

        # The signed run of the layout rule check on the final board used none of the four drafted U602 entries, since the slots between its pad rows hold the gaps at the signed figure, so the record holds none; no entry names U602 and the division record's row carries the board gap.
        _, data = committed()
        parts = {pad.split(".")[0] for e in data["accepted_exceptions"] for pad in e.get("between", [])}
        self.assertNotIn("U602", parts)
        self.assertEqual([e for e in data["accepted_exceptions"] if e["pair"] == "mains_to_low_voltage"], [])
        _, problems = reading()
        assert_reads_clean(self, problems)


#: Each 2.0 mm-pitch harness header's plated-hole drill, the footprint its reason names, and the day its entry was last accepted.
SAME_CONNECTOR_DRILLS = {"J630": (0.85, "own project footprint", "2026-11-18"), "J635": (0.85, "own project footprint", "2026-11-18"),
                         "J791": (0.80, "Molex Sherlock footprint", SHERLOCK_DAY), "J821": (0.80, "Molex Sherlock footprint", SHERLOCK_DAY),
                         "J861": (0.75, "JST PH footprint", "2026-11-18")}


def sherlock_entry_problems(data, header):
    """What the record lacks of the two Sherlock headers' same-connector entries and of its header note on the change from 1.25 mm."""
    problems = []
    for connector in SHERLOCK_HEADERS:
        found = [e for e in data["accepted_exceptions"] if e.get("pair") == "same_connector_pins" and e.get("connector") == connector]
        if len(found) != 1:
            problems.append(f"{connector}: {len(found)} same_connector_pins entries, not one")
            continue
        entry = found[0]
        if entry.get("accepted_mm") != 1.2:
            problems.append(f"{connector}: accepted_mm {entry.get('accepted_mm')}, not 1.20")
        reason = " ".join(str(entry.get("reason", "")).split())
        for phrase in ("0.80 mm drill of its Molex Sherlock footprint", "the maker's drawing SD-35362-002", "1.20 mm between the edges"):
            if phrase not in reason:
                problems.append(f"{connector}: reason lacks {phrase!r}")
        if str(entry.get("accepted_on")) != SHERLOCK_DAY:
            problems.append(f"{connector}: accepted_on {entry.get('accepted_on')}, not the re-acceptance day {SHERLOCK_DAY}")
        if entry.get("accepted_by") != SHERLOCK_ACCEPTED_BY:
            problems.append(f"{connector}: accepted_by {entry.get('accepted_by')!r}, not the owner's re-acceptance")
    if str(data.get("accepted_on")) != RECORD_DAY or '"fine accept"' not in str(data.get("accepted_by")):
        problems.append("the record is not re-signed on the re-acceptance day in the owner's words")
    for phrase in ("On 2026-12-20 the two 9-way harness headers J791 and J821 changed from the JST PH header (0.75 mm drill) to the Molex Sherlock header 35362-0950",
                   "drilled 0.80 mm", "changed from 1.25 mm to 1.20 mm", 'in his words "fine accept"', "J861 is unchanged at 0.75 mm and 1.25 mm",
                   "J861 is the maker's own 0.7 +0.1 mm part and keeps the 0.75 mm drill and 1.25 mm"):
        if phrase not in header:
            problems.append(f"the header lacks {phrase!r}")
    return problems


class SameConnectorRecord(unittest.TestCase):
    """The committed record's same_connector_pins entries, one for each 2.0 mm-pitch harness header, read through the check's own reader."""

    HEADERS = ("J630", "J635", "J791", "J821", "J861")

    def entries(self, data):
        return [e for e in data["accepted_exceptions"] if e["pair"] == board_check.SAME_CONNECTOR_PAIR]

    def test_each_of_the_five_headers_has_one_entry_signed_as_the_record_is(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C10: The committed record's two same-connector hole_to_hole entries for the Kinghelm load-cell headers J630 and J635 each state accepted_mm 1.15, each state in their reason the 0.80 +0.10/-0.00 mm hole the maker's sheet asks for, and each carry accepted_on 2026-11-18. The record's three same-connector hole_to_hole entries for the JST headers J791, J821 and J861 keep accepted_mm 1.25. The record's header states that the plated holes of J630 and J635 become 0.85 mm, that the entries stand at 1.15 mm in place of 1.25 mm, that they carried the day 2026-11-14 until the acceptance of 2026-11-18, and that the other three headers keep their 0.75 mm drill and 1.25 mm. An entry of a Kinghelm header left at an earlier day is refused. Out of scope is any entry of another connector.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C2: The committed record's accepted_exceptions holds 42 entries: 4 pump-triac tab-to-lead creepage entries at 2.0 mm, 5 same-connector hole_to_hole entries, 3 at 1.25 mm for J791, J821 and J861 and 2 at 1.15 mm for J630 and J635, 7 net-pair entries, 6 same-part creepage entries, 12 same-part clearance entries, 4 opto-triac pin-5 creepage entries at 0.76 mm for U701 and U711, and 4 gate-resistor creepage entries. The test states why the count is 42 and not the 98 drafted before the layout was finished: 29 entries were used by a shortfall of the finished layout and the other 69 are removed, the 4 gate-resistor entries were added to the 29, the C606 pad-pair entry was removed on 2026-11-07 (SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED), the 2 R105 creepage entries the re-laid mains side no longer reports short were removed on 2026-11-14, and the 12 same-part clearance entries that layout reports short were added on 2026-11-14. Every entry's pair is mains_to_mains or same_connector_pins, every entry has a non-empty reason and bounding element, and each between entry names two pads of one part. Out of scope is any figure not named here.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C1: The committed separation-basis.yaml holds accepted_by and accepted_on at its top level, accepted_by non-empty, naming the owner and not a placeholder, accepted_on a calendar date written YYYY-MM-DD no later than the day the check runs; every entry of accepted_exceptions holds the same two fields under the same tests and dated no later than the record; and the check's own reader reads the record with no problem of any kind and returns it signed. The signed figures equal those the criteria it carries name: mains_to_mains clearance_mm 1.5, terminal_clearance_mm 2.0, creepage_mm 2.6, creepage_ahead_of_fuse_mm 2.6 and entry_fuse F101, mains_to_low_voltage clearance_mm 3.0 and creepage_mm 10.0, pollution degree 2, material group IIIa. A record with its acceptance removed, a placeholder or a future date is read as unsigned by the same reader. Out of scope is the owner's instruction itself.
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C5: The separation basis record's same-connector hole spacing entries for J791 and J821 each state 1.20 mm, give the 0.80 mm drill of the maker's drawing as their reason, and carry the date of the owner's re-acceptance, and the record's header note states the change from 1.25 mm. An entry for J791 or J821 left at 1.25 mm, or one without the re-acceptance date, fails. The pre-order check passes both headers' hole spacing against the record. Out of scope: entries of other connectors.
        # The 1.25 mm and the day the earlier criteria here state for J791 and J821 are superseded: since 2026-12-20 those two entries stand at 1.20 mm for the 0.80 mm drill of the Molex Sherlock header, re-accepted that day.
        _, data = committed()
        assert_signed(self, data)
        entries = self.entries(data)
        self.assertEqual([e["connector"] for e in entries], list(self.HEADERS))
        for entry in entries:
            with self.subTest(connector=entry["connector"]):
                self.assertEqual(sorted(entry), sorted(board_check.SAME_CONNECTOR_KEYS))
                self.assertEqual((entry["constraint"], entry["pitch_mm"]), ("hole_to_hole", 2.0))
                # the pitch less the drill of the header's footprint, and below the plated-hole figure the layout practice derives:
                # the 0.75 mm drill of the JST PH footprint leaves 1.25 mm, the 0.85 mm drill of the Kinghelm headers' own footprint 1.15 mm,
                # and the 0.80 mm drill of the Molex Sherlock footprint of the two 9-way harness headers 1.20 mm
                drill, footprint, day = SAME_CONNECTOR_DRILLS[entry["connector"]]
                self.assertAlmostEqual(entry["accepted_mm"], round(entry["pitch_mm"] - drill, 2))
                self.assertIn(f"{drill:.2f} mm drill of its {footprint}", entry["reason"])
                self.assertIn(f"{entry['pitch_mm'] - drill:.2f} mm between the edges", entry["reason"])
                self.assertEqual(entry["accepted_on"], day)
                self.assertIn("slow signals only", entry["reason"])
                self.assertIn("no fast signal crosses its strip", entry["reason"])
                self.assertIn("the owner makes, which the tool does not check", entry["reason"])
                self.assertIn(entry["connector"], entry["reason"])
                self.assertTrue(entry["bounded_by"].strip())
                self.assertIn(OWNER, entry["accepted_by"])

    def test_the_two_sherlock_headers_stand_at_1_20_mm_on_the_0_80_mm_drill_re_accepted_and_the_header_states_the_change(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C5: The separation basis record's same-connector hole spacing entries for J791 and J821 each state 1.20 mm, give the 0.80 mm drill of the maker's drawing as their reason, and carry the date of the owner's re-acceptance, and the record's header note states the change from 1.25 mm. An entry for J791 or J821 left at 1.25 mm, or one without the re-acceptance date, fails. The pre-order check passes both headers' hole spacing against the record. Out of scope: entries of other connectors.
        import copy
        _, data = committed()
        header = CoatAfterBringUpAndTheReSigning.header()
        self.assertEqual(sherlock_entry_problems(data, header), [])
        _, problems = reading()
        assert_reads_clean(self, problems)
        # J861 keeps its own statement and figure
        j861 = next(e for e in data["accepted_exceptions"] if e.get("connector") == "J861")
        self.assertEqual((j861["accepted_mm"], str(j861["accepted_on"])), (1.25, "2026-11-18"))
        # the check is real: each Sherlock header's entry left at 1.25 mm, carrying the old 0.75 mm reason, without the re-acceptance day, or with the
        # old signer, and a record not re-signed or a header that does not state the change, are each caught
        for connector in SHERLOCK_HEADERS:
            at = next(i for i, e in enumerate(data["accepted_exceptions"]) if e.get("connector") == connector)
            for change in ({"accepted_mm": 1.25}, {"reason": data["accepted_exceptions"][at]["reason"].replace("0.80 mm drill of its Molex Sherlock footprint", "0.75 mm drill of its JST PH footprint")},
                           {"accepted_on": "2026-11-18"}, {"accepted_by": CoatAfterBringUpAndTheReSigning.ACCEPTED_BY}):
                broken = copy.deepcopy(data)
                broken["accepted_exceptions"][at].update(change)
                with self.subTest(connector=connector, change=sorted(change)):
                    self.assertTrue(sherlock_entry_problems(broken, header))
            stale = copy.deepcopy(data)
            del stale["accepted_exceptions"][at]["accepted_on"]
            self.assertTrue(sherlock_entry_problems(stale, header))
        self.assertTrue(sherlock_entry_problems(dict(data, accepted_on="2026-12-09"), header))
        self.assertTrue(sherlock_entry_problems(data, header.replace("changed from 1.25 mm to 1.20 mm", "stay at 1.25 mm")))
        # the check refuses each Sherlock entry as unsigned under a record that was not re-signed, its day being after the record's
        for connector in SHERLOCK_HEADERS:
            entry = next(e for e in data["accepted_exceptions"] if e.get("connector") == connector)
            self.assertIsNone(board_check.entry_unsigned(entry, board_check.iso_date(data["accepted_on"]), TODAY), connector)
            self.assertIsNotNone(board_check.entry_unsigned(entry, board_check.iso_date("2026-12-09"), TODAY), connector)

    def test_the_checks_own_reader_accepts_each_entry_as_a_form_and_refuses_a_broken_one(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-SAME-CONNECTOR-PLATED-HOLE-SPACING-EXCEPTIONS.C6: The committed record holds one same_connector_pins entry for each of J630, J635, J791, J821 and J861 with pitch_mm 2.0, an accepted_mm drafted from the schematic and the division record, the reason that the header carries slow signals only and no fast signal crosses its strip, a bounding element, and the entry's own accepted_by and accepted_on empty. The five entries are read through the check's own reader from the committed record in whatever acceptance state the record as a whole is in, and each is accepted as a form; the test asserts nothing about whether the record as a whole reads signed or unsigned.
        _, data = committed()
        _, problems = reading()
        self.assertEqual([p.line() for p in problems if "accepted_exceptions" in p.location], [])
        first = next(i for i, e in enumerate(data["accepted_exceptions"]) if e["pair"] == board_check.SAME_CONNECTOR_PAIR)
        for key in board_check.SAME_CONNECTOR_KEYS:
            broken = [dict(e) for e in data["accepted_exceptions"]]
            del broken[first][key]
            _, found = reading(dict(data, accepted_exceptions=broken))
            self.assertTrue(any(p.location.endswith(f"accepted_exceptions[{first}].{key}") and f"lacks {key}" in p.message
                                for p in found), key)
        twice = [dict(e) for e in data["accepted_exceptions"]]
        twice[first + 1]["connector"] = twice[first]["connector"]
        _, found = reading(dict(data, accepted_exceptions=twice))
        self.assertTrue(any(p.location.endswith(f"accepted_exceptions[{first + 1}].connector") for p in found))
        held = [dict(e) for e in data["accepted_exceptions"]]
        held[first]["between"] = ["J630.1", "J630.2"]
        _, found = reading(dict(data, accepted_exceptions=held))
        self.assertTrue(any(p.location.endswith(f"accepted_exceptions[{first}].between") for p in found))


def band_figure(rows, voltage, key):
    """The band rule as the record's citation states it, in exact arithmetic: the figure at `voltage` read from the functional band `rows`."""
    points = sorted((fractions.Fraction(str(row["inputs"]["working_voltage_v"])), fractions.Fraction(str(row["figure"][key]))) for row in rows)
    voltage = fractions.Fraction(str(voltage))
    if voltage <= points[0][0]:
        return float(points[0][1])
    if voltage > points[-1][0]:
        return None
    for (low_v, low), (high_v, high) in zip(points, points[1:]):
        if low_v <= voltage <= high_v:
            exact = low + (high - low) * (voltage - low_v) / (high_v - low_v)
            return math.ceil(exact * 10) / 10
    raise AssertionError(voltage)


def band_rows(data):
    return [row for row in data["table_rows"] if row["inputs"].get("insulation") == "functional"]


def comment_text():
    """The record's whole comment text, whitespace-normalised."""
    return " ".join(" ".join(line[1:].strip() for line in record_text().splitlines() if line.startswith("#")).split())


class PollutionDegreeTwoRecord(unittest.TestCase):
    """The record at pollution degree 2 on a coated board: its inputs, conditions, band rows and restated documents."""

    def test_the_record_reads_pollution_degree_2_and_credits_no_pollution_degree_1(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C1: The committed separation-basis.yaml holds pollution_degree 2, and no table_rows entry and no other value in the record reads pollution degree 1. The test reads the record through the check's own reader. Out of scope is the check refusing a pollution degree below 3 that states no protection, which the record's own wording and the owner's acceptance carry.
        _, data = committed()
        self.assertEqual(data["pollution_degree"], 2)
        found = []

        def walk(node, path):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "pollution_degree":
                        found.append((path, value))
                    walk(value, path + [key])
            elif isinstance(node, list):
                for position, value in enumerate(node):
                    walk(value, path + [position])

        walk(data, [])
        self.assertTrue(found)
        self.assertEqual({value for _, value in found}, {2}, found)
        _, problems = reading()
        assert_reads_clean(self, problems)
        # the same record with a row read at pollution degree 1 is a different record: the walk would find it
        rows = [dict(row, inputs=dict(row["inputs"], pollution_degree=1)) if position == 1 else row for position, row in enumerate(data["table_rows"])]
        found.clear()
        walk(dict(data, table_rows=rows), [])
        self.assertIn(1, {value for _, value in found})

    def test_the_environment_says_the_boards_are_protected_against_moisture_by_the_enclosure(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C2: The environment text of the committed record contains the words "protected against moisture: enclosure", names the conformal coat as a supporting measure, and no longer contains "uncoated" or "not protected against moisture". The test reads the committed record. Out of scope is whether a coat is applied, which the layout leaves and the bring-up task carry.
        _, data = committed()
        environment = data["environment"]
        self.assertIn("protected against moisture: enclosure", environment)
        self.assertIn("conformal coat as a supporting measure", environment)
        self.assertNotIn("moisture: coated", environment)
        self.assertNotIn("uncoated", environment)
        self.assertNotIn("not protected against moisture", environment)

    def test_the_header_holds_the_six_conditions_in_order_the_sources_the_readings_and_the_carrying_nodes(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C3: The header comment of the committed record holds a numbered block of six conditions, each naming its subject, in this order and with these figures: the coat before the boards are energised in the machine, with the coat type and datasheet named in the fabrication notes and the gaps between mains pads covered except documented contact keep-outs; the protection stated as coated and credited at pollution degree 2 only, never 1; a laminate comparative tracking index of at least 175; slots in creepage paths at least 1.0 mm wide, 1.5 mm if a pollution degree 3 credit must survive; the bring-up humidity reading confirming no condensation while energised, with the fall back to pollution degree 3 and 4.1 mm as a fresh basis; and the whole record re-signed by the owner. The header no longer says that coating the boards later would be a fresh basis. Out of scope is any condition beyond those six. The header also names the open reproductions the figures rest on (the EMA table, TI SLUP421 and SLUAAR5, IECEx document 1422 and the IECEE decision sheet) and says they are reproductions and not the standard's text, lists the readings the owner or a test house is to confirm, and names by node id the layout leaves and the bring-up task that carry the coat, the laminate and the humidity requirements.
        text = comment_text()
        start = text.index("The credit of pollution degree 2 on a board its enclosure protects rests on six conditions")
        block = text[start:text.index("The tables are those of IEC 60664-1")]
        items = re.split(r"\s(?=[1-6]\. [A-Z][a-z]+:)", block)[1:]
        self.assertEqual([item[3:item.index(":")] for item in items], ["Enclosure", "Degree", "Laminate", "Slots", "Humidity", "Signature"])
        enclosure, degree, laminate, slots, humidity, signature = items
        for phrase in ("the credit stands on the enclosure", "supporting measure that does not itself earn the credit",
                       "after bring-up, once the machine is deemed functional from a hardware perspective", "coat type and cite its datasheet", "covers the gaps between mains pads",
                       "except the keep-outs documented for contacts"):
            self.assertIn(phrase, enclosure)
        for phrase in ("protected against moisture, by the enclosure, with the coat a supporting measure", "credits pollution degree 2 only", "Pollution degree 1 is never credited"):
            self.assertIn(phrase, degree)
        for phrase in ("comparative tracking index", "at least 175"):
            self.assertIn(phrase, laminate)
        for phrase in ("at least 1.0 mm wide", "1.5 mm if a pollution degree 3 credit must survive"):
            self.assertIn(phrase, slots)
        for phrase in ("humidity reading", "no condensation on the boards while energised", "pollution degree 3 and 4.1 mm", "fresh basis"):
            self.assertIn(phrase, humidity)
        for phrase in ("whole record is re-signed by the owner",):
            self.assertIn(phrase, signature)
        # the nodes that carry the coat, the laminate and the humidity requirements are named by id
        for node in ("SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT", "SOL-HW-HEATER-WALL-BOARD-PROVEN-AND-LAID-OUT", "DEL-HW-BRING-UP"):
            self.assertIn(node, block, node)
        # and so are the criteria within them
        for criterion in ("SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C16", "SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C17",
                          "SOL-HW-HEATER-WALL-BOARD-PROVEN-AND-LAID-OUT.C10", "DEL-HW-BRING-UP.C16", "DEL-HW-BRING-UP.C17"):
            node, number = criterion.split(".")
            self.assertRegex(block, re.escape(node) + r"\W+(?:\w+\W+){0,3}?" + number + r"\b", criterion)
        self.assertNotIn("Coating them later would be a fresh basis", text)
        self.assertNotIn("boards not protected against moisture", text)
        # the open reproductions the figures rest on, and that they are not the standard's text
        for phrase in ("EMA Design Automation", "SLUP421", "SLUAAR5", "IECEx document 1422", "IECEE decision sheet", "note 1 of Table F.4",
                       "reproductions and not the standard's text", "pollution degree 2, material group III: 250 V = 2.5 mm, 320 V = 3.2 mm"):
            self.assertIn(phrase, text, phrase)
        # the readings the owner or a test house is to check name the coat conditions and the band rows
        readings = text[text.index("Readings the drafter made"):text.index("The credit of pollution degree 2")]
        for phrase in ("The conditions below", "functional band rows", "the fallback is the 320 V row, 3.2 mm"):
            self.assertIn(phrase, readings, phrase)

    def test_the_mains_to_low_voltage_rows_are_read_at_pollution_degree_2_and_the_floor_holds(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C6: The record's rows for the mains-to-low-voltage clearance and creepage are read at pollution degree 2 (clearance 3.0 mm from Table F.2 at 4.0 kV, creepage 6.4 mm, the 3.2 mm of the 320 V row doubled for reinforced insulation), the check's floor rule run on the record's own figures taken as signed finds no violation, and a creepage_mm of 2.5 or a pollution degree 3 on those rows fails it. The record says the margin of the signed 10.0 mm over 6.4 mm is deliberate. Out of scope is changing the signed 3.0 mm and 10.0 mm.
        _, data = committed()
        rows = data["table_rows"]
        clearance = next(r for r in rows if r["inputs"].get("insulation") == "reinforced" and "clearance_mm" in r["figure"])
        creepage = next(r for r in rows if r["inputs"].get("insulation") == "reinforced" and "creepage_mm" in r["figure"])
        self.assertEqual((clearance["inputs"]["pollution_degree"], clearance["figure"]["clearance_mm"]), (2, 3.0))
        self.assertIn("Table F.2: 4.0 kV, pollution degree 2, 3.0 mm", clearance["citation"]["locator"])
        self.assertEqual((creepage["inputs"]["pollution_degree"], creepage["figure"]["creepage_mm"]), (2, 6.4))
        self.assertIn("3.2 mm basic, doubled to 6.4 mm", creepage["citation"]["locator"])
        self.assertEqual((data["mains_to_low_voltage"]["clearance_mm"], data["mains_to_low_voltage"]["creepage_mm"]), (3.0, 10.0))
        self.assertIn("3.6 mm over", comment_text())
        self.assertIn("3.6 mm over it, deliberately", creepage["citation"]["locator"])
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed_from(data)), [])
        low = dict(data, mains_to_low_voltage=dict(data["mains_to_low_voltage"], creepage_mm=2.5))
        found = board_check.separation_floor(DESIGN, RECORD, signed_from(low))
        self.assertEqual(len(found), 1)
        self.assertIn("mains_to_low_voltage.creepage_mm", found[0].location)
        self.assertIn("below the", found[0].message)
        # a record read at pollution degree 3 leaves every figure without an applicable row
        found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, pollution_degree=3)))
        self.assertEqual(sorted(p.location.split(" ", 1)[1] for p in found if "mains_to_low_voltage" in p.location),
                         ["mains_to_low_voltage.clearance_mm", "mains_to_low_voltage.creepage_mm"])
        self.assertTrue(all("no table row" in p.message for p in found))

    def test_the_record_carries_the_eight_functional_band_rows_and_the_floor_reads_the_same_with_them(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C7: The record's table_rows hold exactly eight rows of insulation functional, location conductor, pollution degree 2 and material group IIIa, at working_voltage_v 10, 25, 50, 125, 160, 200, 250 and 320 with creepage_mm 0.40, 0.50, 1.20, 1.5, 1.6, 2.0, 2.5 and 3.2 and clearance_mm 0.2, 0.2, 0.2, 1.5, 1.5, 1.5, 1.5 and 1.5, the rows from 10 V to 50 V cited as readings from open reproductions with the IEC text unread, each citing Table F.4 and its reproduction, with exactly the keys inputs {working_voltage_v, insulation functional, location conductor, pollution_degree 2, material_group IIIa} and figure {creepage_mm, clearance_mm} and no downstream_basis in the mapping, and the check's own reader reads them with no problem. The mains_to_mains floor rule, run with them present, reads the same floors as without them. Out of scope is any row at another pollution degree or material group.
        _, data = committed()
        rows = band_rows(data)
        self.assertEqual(len(rows), 8)
        self.assertEqual([(r["inputs"]["working_voltage_v"], r["figure"]["creepage_mm"], r["figure"]["clearance_mm"]) for r in rows],
                         [(10, 0.40, 0.2), (25, 0.50, 0.2), (50, 1.20, 0.2), (125, 1.5, 1.5), (160, 1.6, 1.5), (200, 2.0, 1.5), (250, 2.5, 1.5), (320, 3.2, 1.5)])
        for row in rows:
            self.assertEqual(set(row["inputs"]), {"working_voltage_v", "insulation", "location", "pollution_degree", "material_group"})
            self.assertEqual((row["inputs"]["insulation"], row["inputs"]["location"], row["inputs"]["pollution_degree"], row["inputs"]["material_group"]),
                             ("functional", "conductor", 2, "IIIa"))
            self.assertEqual(set(row["figure"]), {"creepage_mm", "clearance_mm"})
            cited = " ".join(row["citation"].values())
            self.assertIn("Table F.4", cited)
            self.assertIn("reproduction", cited)
        for row in rows[:3]:
            cited = " ".join(row["citation"].values())
            self.assertIn("open reproductions", cited)
            self.assertIn("IEC text unread", cited)
        self.assertNotIn("downstream_basis", data["mains_to_mains"])
        _, problems = reading()
        assert_reads_clean(self, problems)
        without = dict(data, table_rows=[r for r in data["table_rows"] if r not in rows])
        self.assertEqual(len(without["table_rows"]), 5)
        signed = signed_from(data)
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed), [])
        self.assertEqual(board_check.separation_floor(DESIGN, RECORD, signed_from(without)), [])
        # the equality is not vacuous: a figure under the floor fails the same way with the rows present and without them
        for key, low in (("creepage_mm", 2.5), ("clearance_mm", 1.4)):
            lowered = dict(data["mains_to_mains"], **{key: low})
            with_rows = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, mains_to_mains=lowered)))
            no_rows = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(without, mains_to_mains=lowered)))
            self.assertEqual([(p.location, p.message) for p in with_rows], [(p.location, p.message) for p in no_rows], key)
            self.assertEqual(len(with_rows), 1, key)
        # a stated downstream basis would pull the functional 320 V row into the creepage floor, which is why the record holds none
        stated = dict(data["mains_to_mains"], downstream_basis="a prospective fault current and the entry fuse clearing a tracking fault at it")
        found = board_check.separation_floor(DESIGN, RECORD, signed_from(dict(data, mains_to_mains=stated)))
        self.assertTrue(found)

    def test_the_enclosure_credit_the_unread_standards_and_the_single_fault_basis_are_stated(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C3: The header states the enclosure as the credit, that the figures are single-sourced reproductions and that IEC 60335-1, IEC 60335-2-15, IEC 60664-1 and IEC 60664-3 are unread, an owner-accepted residual risk dated 2026-10-31 quoting the owner, and that a reduced pair rests on normal operation plus a recorded single-fault analysis whose table the check does not read.
        text = comment_text()
        required = ("the credit stands on the enclosure", "single-sourced reproductions", "IEC 60335-2-15 (appliances for heating liquids",
                    "IEC 60664-3 is unread", "accepted by the owner on 2026-10-31",
                    "I'm not buying the standards, this is a hobby project, we probably won't insulation test with equipment",
                    "single-fault analysis recorded for that listing", "The fault table is a comment of this record: the check does not read it")
        for phrase in required:
            self.assertIn(phrase, text, phrase)
        # a header that drops any one sentence is caught, and none asks for a purchase or an independent read as a step
        for phrase in required:
            self.assertNotIn(phrase, text.replace(phrase, ""), phrase)
        for step in ("buy the standard", "purchase the standard", "independent read before", "before the boards are ordered, read the standard"):
            self.assertNotIn(step, text)

    def test_the_band_rule_is_stated_and_gives_the_listed_figures_on_the_committed_rows(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C8: The citation of the band rows states the band rule in these terms: between two adjacent rows the figure is the linear interpolation rounded up to 0.1 mm, below 10 V the 10 V row is read, above the 320 V row there is no band figure, and a pair at the supply voltage keeps 2.6 mm. The test evaluates the stated rule on creepage at 10 V (0.4 mm), 30 V (0.7 mm), 84.5 V (1.4 mm), 126.5 V (1.6 mm), 168.5 V (1.7 mm), 178.7 V (1.8 mm) and 253 V (2.6 mm), and on clearance at 10 V (0.2 mm), 50 V (0.2 mm) and 125 V (1.5 mm), from the committed rows and finds those figures. Out of scope is the check's use of the rows.
        _, data = committed()
        rows = band_rows(data)
        for row in rows:
            locator = " ".join(row["citation"]["locator"].split())
            for term in ("between two adjacent rows the figure is the linear interpolation rounded up to 0.1 mm", "below 10 V the 10 V row is read",
                         "above the 320 V row there is no band figure", "a pair at the supply voltage in normal operation keeps 2.6 mm",
                         "a pair reaching it only on a single fault being reduced only with that listing's single-fault table"):
                self.assertIn(term, locator, term)
        for voltage, creepage in ((10, 0.4), (30, 0.7), (84.5, 1.4), (126.5, 1.6), (168.5, 1.7), (178.7, 1.8), (253, 2.6)):
            self.assertEqual(band_figure(rows, voltage, "creepage_mm"), creepage, voltage)
        for voltage, clearance in ((10, 0.2), (50, 0.2), (125, 1.5)):
            self.assertEqual(band_figure(rows, voltage, "clearance_mm"), clearance, voltage)
        self.assertEqual(band_figure(rows, 5, "creepage_mm"), 0.4)
        self.assertIsNone(band_figure(rows, 321, "creepage_mm"))
        # the pair at the supply voltage reads the signed mains-to-mains figure
        self.assertEqual(band_figure(rows, 253, "creepage_mm"), data["mains_to_mains"]["creepage_mm"])
        # a changed row changes a figure the rule gives
        shifted = [dict(r, figure=dict(r["figure"], creepage_mm=r["figure"]["creepage_mm"] + 0.3)) if r["inputs"]["working_voltage_v"] == 50 else r for r in rows]
        self.assertNotEqual(band_figure(shifted, 84.5, "creepage_mm"), 1.4)

    def test_the_division_record_states_no_old_figure_unexplained_and_its_script_passes(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C10: The division record states the new figures at each place it stated the replaced ones, the places being its separation row, assumption A3, the option row on the second division, the paragraph on mains against mains, the rule list, finding 3, D15 and the bracket paragraph, the verification table's creepage row, the verification script's basis constants, expected-output strings and seeded faults, and the sentences reporting pairs under the basic creepage. A search of the record for 4.1 mm as a creepage figure and for pollution degree 3 finds none left unexplained, and the verification script passes on the record as edited. Out of scope is a distance the record chose larger than the figure for its own reason, such as the 5.0 mm wall-edge distance.
        with open(os.path.join(ROOT, DIVISION), encoding="utf-8") as handle:
            text = handle.read()
        # every place that states the replaced creepage or pollution degree 3 says why (the fall back, or the figure replaced)
        for pattern in (r"(?<![\d.])4\.1 mm", r"pollution degree 3"):
            for match in re.finditer(pattern, text):
                around = " ".join(text[max(0, match.start() - 200):match.end() + 200].split())
                self.assertTrue("fall back" in around or "replaced" in around, around)
        # a distance the record chose larger than the figure for its own reason stays as drawn
        self.assertIn("least 5.0 mm of 2.6", text)
        # the script compares the record with the data and with its expected output, and ends with the verdict
        script = re.search(r"^```python\n(.*?)^```", text, re.S | re.M).group(1)
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "checks.py")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(script)
            for board in ("main", "wall"):
                done = subprocess.run([sys.executable, "-I", path, os.path.join(ROOT, DIVISION), board], capture_output=True, text=True, cwd=ROOT, timeout=900)
                self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
                self.assertEqual(done.stdout.strip().splitlines()[-1], f"all {board} board checks pass")

    def test_the_division_separation_row_quotes_the_records_own_creepage_rows(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C10: The division record states the new figures at each place it stated the replaced ones, the places being its separation row, assumption A3, the option row on the second division, the paragraph on mains against mains, the rule list, finding 3, D15 and the bracket paragraph, the verification table's creepage row, the verification script's basis constants, expected-output strings and seeded faults, and the sentences reporting pairs under the basic creepage.
        _, data = committed()
        rows = {r["inputs"]["working_voltage_v"]: r["figure"]["creepage_mm"] for r in data["table_rows"]
                if r["inputs"].get("insulation") == "functional" and r["inputs"].get("working_voltage_v") in (250, 320)}
        self.assertEqual(sorted(rows), [250, 320])
        with open(os.path.join(ROOT, DIVISION), encoding="utf-8") as handle:
            row = next(line for line in handle.read().splitlines() if line.startswith("| Separation basis"))
        self.assertIn(f"{rows[250]} mm at 250 V and {rows[320]} mm at 320 V", row)
        self.assertIn(f"{data['mains_to_mains']['creepage_mm']} mm", row)
        for old in ("(4.0 mm)", "(5.0 mm)", "250 V row (", "320 V row ("):
            self.assertNotIn(old, row)

    def test_the_constraints_record_the_readme_and_the_method_restate_pollution_degree_2(self):
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C11: The constraints record's pollution degree row reads 2 with the boards protected against moisture by a coat and cites the decision's conditions, its separation and material-group rows restate the figures of the committed record, and a search of the record for pollution degree 3 and 4.1 mm finds none left unexplained. Out of scope is any row about another quantity.
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C12: hardware/README.md states, in its adopter steps, that pollution degree 3 is taken unless the boards are protected against moisture and that a coat credits pollution degree 2 only on the stated conditions, and describes the functional band rows of table_rows beside the record keys it lists. Out of scope is the net_pairs exception form, which the pre-order check leaf documents.
        # SOL-SEPARATION-BASIS-TAKES-POLLUTION-DEGREE-2-ON-A-COATED-BOARD.C13: Item MAINS-4 of docs/board-design-method.md states that the width it requires of a slot or groove is the pollution degree 2 figure, 1.0 mm, that it is held wider than 1 mm, and that a pollution degree 3 basis needs 1.5 mm. Out of scope is any other item.
        with open(os.path.join(ROOT, "docs", "sunbeam-em7000", "controller-board-design-constraints.md"), encoding="utf-8") as handle:
            constraints = handle.read()
        row = next(line for line in constraints.splitlines() if line.startswith("| Pollution degree the enclosure warrants"))
        for phrase in ("| 2, boards protected against moisture by the enclosure", "supporting measure", "never 1", "IEC 60335-2-15", "inferred"):
            self.assertIn(phrase, row)
        material = next(line for line in constraints.splitlines() if line.startswith("| Laminate's tracking resistance"))
        self.assertNotIn("pollution degree 3", material)
        self.assertNotIn("5.0 mm", material)
        self.assertIn("2.5 mm at 250 V and 3.2 mm at 320 V", material)
        separation = {line.split("|")[1].strip(): line for line in constraints.splitlines() if line.startswith(("| Mains-to-low-voltage separation", "| Mains-to-mains separation"))}
        self.assertEqual(sorted(separation), ["Mains-to-low-voltage separation", "Mains-to-mains separation"])
        self.assertIn("6.4 mm", separation["Mains-to-low-voltage separation"])
        self.assertIn("2.6 mm creepage", separation["Mains-to-mains separation"])
        for line in constraints.splitlines():
            for match in re.finditer(r"pollution degree 3|(?<![\d.])4\.1 mm", line):
                self.assertTrue("fall" in line or "survive" in line, line[:120])
        with open(os.path.join(ROOT, "hardware", "README.md"), encoding="utf-8") as handle:
            readme = " ".join(handle.read().split())
        for phrase in ("Pollution degree is 3 unless your boards are protected against moisture", "The credit stands on the enclosure",
                       "supporting measure and is not itself the credit", "credits pollution degree 2 only, never 1", "IEC 60335-2-15",
                       "the fault table is a comment of the record",
                       "slots at least 1.0 mm wide", "functional **band rows**", "below the lowest row that row is read"):
            self.assertIn(phrase, readme, phrase)
        with open(os.path.join(ROOT, "docs", "board-design-method.md"), encoding="utf-8") as handle:
            method = handle.read()
        item = method[method.index("#### MAINS-4."):]
        item = " ".join(item[:item.index("\n#### ")].split())
        for phrase in ("wider than 1 mm", "pollution degree 2 groove width", "1.0 mm is the pollution degree 2 groove width", "a record at pollution degree 3 needs 1.5 mm"):
            self.assertIn(phrase, item, phrase)
        for field in ("**Applies when:**", "**Asks:**", "**Passes:**", "**Fails, as the views show it:**", "**Judged on:**"):
            self.assertIn(field, item, field)


S, P, Z, M = ("/Supply voltage and current measurement/", "/Pump drives/", "/Zero-crossing detector/", "/Mains entry and load feed/")
#: The fifteen neutral-referenced nets, as the main board's netlist writes them: the thirteen on the converter and the shunt, the net of U601's unconnected pin 6 and the converter's high-side ground.
SET_N = ["/NEUTRAL", M + "NEUTRAL_IN", "/SHUNT_SENSE_IN", "/SHUNT_SENSE_NEUTRAL", S + "AMC_AIN0P", S + "AMC_AIN0N", S + "AMC_AIN1P",
         S + "AMC_AIN1N", S + "AMC_DCDC_OUT", S + "AMC_DCDC_HGND", S + "AMC_HGND", S + "AMC_HLDO_IN", S + "AMC_HLDO_OUT", S + "VMEAS_DIV",
         "unconnected-(U601-GPO-Pad6)"]
#: The triac gate nets and the zero-cross LED anode, which pair only with /NEUTRAL.
GATE_AND_LED = [P + "PUMP_C_TRIAC_G", P + "PUMP_S_TRIAC_G", Z + "ZC_LED_A"]
#: The net-pair entries the record holds, each with its number among the eleven the draft held (the single-fault table and the entries' reasons cite those numbers): number, constraint, nets_a, nets_b (None where omitted), working voltage, accepted distance.
#: The signed run of the layout rule check used seven of the eleven; entries 4, 6, 7 and 9 (DISCH_A against DISCH_B, the VMEAS_N1 and VMEAS_N2 pairs against their own sets and LINE against VMEAS_N2) reported no shortfall once the pads moved and are removed.
NET_PAIRS_DRAFTED = [
    ("creepage", SET_N, None, 10, 0.4),
    ("clearance", SET_N, None, 10, 0.2),
    ("creepage", [M + "DISCH_A", M + "DISCH_B"], ["/LINE", "/NEUTRAL"], 126.5, 1.6),
    ("creepage", [M + "DISCH_A"], [M + "DISCH_B"], 10, 0.4),
    ("creepage", [Z + "ZC_N1"], ["/LINE", "/NEUTRAL", Z + "ZC_LED_A"], 126.5, 1.6),
    ("creepage", [S + "VMEAS_N1"], ["/LINE", S + "VMEAS_N2"], 84.5, 1.4),
    ("creepage", [S + "VMEAS_N2"], [S + "VMEAS_DIV", "/NEUTRAL", S + "AMC_HGND", M + "NEUTRAL_IN"], 94.5, 1.4),
    ("creepage", [S + "VMEAS_N1"], [S + "VMEAS_DIV", "/NEUTRAL", S + "AMC_HGND", M + "NEUTRAL_IN"], 178.8, 1.8),
    ("creepage", ["/LINE"], [S + "VMEAS_N2"], 168.6, 1.7),
    ("creepage", GATE_AND_LED, ["/NEUTRAL"], 10, 0.4),
    ("clearance", GATE_AND_LED, ["/NEUTRAL"], 10, 0.2),
]
#: Which of the eleven drafted entries the record keeps, by number from 1.
KEPT_NET_PAIRS = (1, 2, 3, 5, 8, 10, 11)
NET_PAIRS = [row for number, row in enumerate(NET_PAIRS_DRAFTED, 1) if number in KEPT_NET_PAIRS]
#: Each same-part pad pair under 1.5 mm in the committed main-board layout, and its edge-to-edge gap rounded down to 0.01 mm.
SAME_PART = [
    ("C601", "1", "2", 0.90), ("C602", "1", "2", 0.90), ("C603", "1", "2", 0.65), ("C604", "1", "2", 0.65), ("C605", "1", "2", 0.65),
    ("C606", "1", "2", 0.65), ("C608", "1", "2", 0.65), ("F601", "1", "2", 0.70), ("F602", "1", "2", 0.70),
    ("R105", "1", "2", 0.51), ("R105", "4", "3", 0.51),
    ("R604", "1", "2", 0.85), ("R605", "1", "2", 0.85), ("R606", "1", "2", 0.85), ("R607", "1", "2", 0.85), ("R608", "1", "2", 0.85),
    ("U601", "1", "2", 0.67), ("U601", "2", "3", 0.67), ("U601", "3", "4", 0.67), ("U601", "4", "5", 0.67), ("U601", "7", "8", 0.67),
    ("U601", "8", "9", 0.67), ("U601", "9", "10", 0.67), ("U602", "1", "2", 1.04),
]


#: The same-part pairs the layout rule check reports as a creepage shortfall: R105's two sense-pad pairs that stand 0.51 mm apart (its pad 1 with 3 and 4 with 2 stand 3.25 mm apart, clear of the figure) and R605 to R608; the other pairs report none, C606 among them.
KEPT_SAME_PART = (("R105", "1", "2"), ("R105", "4", "3"),
                  ("R605", "1", "2"), ("R607", "1", "2"), ("R608", "1", "2"))


def decimal(value):
    return fractions.Fraction(str(value))


def held_across(entry, held_pairs):
    """The held pairs an entry lists on opposite sides, as the check refuses them."""
    first = list(entry["nets_a"])
    second = list(entry.get("nets_b") or first)
    return [(one, other) for one, other in held_pairs if (one in first and other in second) or (other in first and one in second)]


SET_N_CAVEAT = (
    "while the circuit is intact", "R604 open", "VMEAS_DIV floats toward the divider",
    "R604 open", "VMEAS_DIV floats toward the divider", "loss of NEUTRAL", "0.281 mA", "no AMC_* net",
    "within about 1.2 V of NEUTRAL", "entries 10 and 11",
)
#: A row of the single-fault table: entry number, fault, volts, current in amperes, limiting element, arithmetic.
FAULT_ROW = re.compile(r"^\s*#\s+(\d+) \| fault: (.+?) \| volts: ([\d.]+) V \| current_a: ([\d.]+(?:e-?\d+)?) A \| limit: (.+?) \| arithmetic: (.+)$")


class CoatAfterBringUpAndTheReSigning(unittest.TestCase):
    """The header's coat timing and the owner's re-signing day, as the maintenance item that governs them states."""

    RESIGNED = "2026-11-06"
    #: The day the owner accepted the 59 kohm zero-cross feed in the working session, in his word "Accept": history now, the day of the three entries that name R630 and R631 until the acceptance of 2026-11-18.
    ZERO_CROSS_DAY = "2026-11-07"
    #: The day the owner accepted the changes the re-laid mains side needed: history now, the record's own day until the acceptance of 2026-11-18.
    RELAID = "2026-11-14"
    #: The day the owner accepted the whole record in the working session, and the words the record and each of its 42 entries carry as accepted_by.
    ACCEPTED = "2026-11-18"
    ACCEPTED_BY = 'David Baker (owner), accepted in session 2026-11-18, words "I accept the separation basis record as signed."'
    #: The day the owner accepted the seven item pairs and the record was re-signed: the record's own day and that of the item-pair entries.
    RESIGNED_FOR_ITEM_PAIRS = "2026-11-28"

    @classmethod
    def day_and_signer_hold(cls, case, data):
        """The record and each of its entries read the owner's acceptance of 2026-11-18, day and signer; the three entries that name R630 and R631 still state the 59 kohm feed."""
        case.assertEqual(data["accepted_on"], RECORD_DAY)
        case.assertTrue(data["accepted_by"].startswith(cls.ACCEPTED_BY[:-1]), data["accepted_by"])
        case.assertIn("2026-11-28", data["accepted_by"])
        entries = data["accepted_exceptions"]
        case.assertEqual(len([e for e in entries if "R630" in e["reason"]]), 3)
        for position, entry in enumerate(entries):
            if entry.get("connector") in SHERLOCK_HEADERS:
                case.assertEqual((entry["accepted_on"], entry["accepted_by"]), (SHERLOCK_DAY, SHERLOCK_ACCEPTED_BY), position)
            elif position < EARLIER_EXCEPTIONS:
                case.assertEqual((entry["accepted_on"], entry["accepted_by"]), (cls.ACCEPTED, cls.ACCEPTED_BY), position)
            else:
                case.assertEqual(entry["accepted_on"], cls.RESIGNED_FOR_ITEM_PAIRS, position)
                case.assertIn("2026-11-28", entry["accepted_by"], position)
                case.assertIn("David Baker (owner)", entry["accepted_by"], position)
            if "R630" in entry["reason"]:
                case.assertIn("59 kohm" if "nets_a" in entry and "ZC_N1" in " ".join(entry["nets_a"]) else "118 kohm", entry["reason"])
                case.assertNotIn("60.4 kohm", entry["reason"])
                case.assertNotIn("120.8 kohm", entry["reason"])

    @staticmethod
    def header():
        """The record's header comment up to its first line of data, whitespace-normalised."""
        lines = []
        for line in record_text().splitlines():
            if line.strip() and not line.startswith("#"):
                break
            lines.append(line[1:].strip() if line.startswith("#") else "")
        return " ".join(" ".join(lines).split())

    def test_the_first_condition_states_the_coat_after_bring_up_and_the_credit_on_the_enclosure(self):
        # SOL-SEPARATION-BASIS-HEADER-STATES-THE-COAT-AFTER-BRING-UP-AND-THE-RE-SIGNING.C1: The header comment of the committed record states, in its first condition, that the pollution degree 2 credit stands on the enclosure, that the conformal coat is a supporting measure that does not itself earn the credit and is applied after bring-up, once the machine is deemed functional from a hardware perspective, that the first connection to mains and the bring-up bench tests run on the uncoated boards in a clean room, and that until the coat is applied it is no part of the bound on any fault between mains pads. No sentence of the header says the boards are coated before they are energised or before mains is first connected. The test fails on a header that says either of the latter, or that omits the after-bring-up timing or the uncoated first connection. Out of scope is the wording of any other condition of the header and any figure of the record.
        header = self.header()
        self.condition_holds(header)
        # the check is real: a header that keeps the old timing, says mains is connected before the coat, or drops the uncoated first connection is caught
        for broken in (header.replace("after bring-up, once the machine is deemed functional from a hardware perspective", "before they are energised in the machine"),
                       header.replace("run on the uncoated boards, in a clean room", "run on the coated boards"),
                       header.replace("until the coat is applied it is no part of the bound on any fault between mains pads", "the coat is part of the bound"),
                       header + " The boards are coated before mains is first connected."):
            self.assertNotEqual(broken, header)
            with self.assertRaises(AssertionError):
                self.condition_holds(broken)

    def condition_holds(self, header):
        start = header.index("1. Enclosure:")
        condition = header[start:header.index("2. Degree:", start)]
        for phrase in ("the credit stands on the enclosure", "supporting measure that does not itself earn the credit",
                       "after bring-up, once the machine is deemed functional from a hardware perspective",
                       "run on the uncoated boards, in a clean room",
                       "until the coat is applied it is no part of the bound on any fault between mains pads"):
            self.assertIn(phrase, condition, phrase)
        for phrase in ("before they are energised", "before the boards are energised", "before mains is first connected",
                       "before mains is connected", "coated before"):
            self.assertNotIn(phrase, header, phrase)

    STALE_DAY_STATEMENTS = ("every other entry keeps its signer and", "they carry accepted_on 2026-11-14", "The record's top-level accepted_on reads 2026-11-07",
                            "carry accepted_by naming that acceptance and accepted_on 2026-11-07.", "is entered on 2026-11-06", "is entered on 2026-11-05",
                            "except the three entries the header names as accepted on 2026-11-07")

    @staticmethod
    def comment_text(text):
        """Every comment line of the record, header and body, whitespace-normalised and joined."""
        return " ".join(" ".join(line.strip().lstrip("#").split()) for line in text.splitlines() if line.strip().startswith("#"))

    def test_the_record_and_every_exception_carry_the_re_signing_day_and_the_header_states_it(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-HEADER-STATES-THE-COAT-AFTER-BRING-UP-AND-THE-RE-SIGNING.C6: The committed record's top-level accepted_on reads 2026-11-28, the day the owner accepted the seven further pairs in the working session and re-signed the record, the accepted_on of each of its accepted_exceptions entries reads 2026-11-18 on the 42 entries of the finished layout and 2026-11-28 on the item-pair entries that cover the seven further pairs (the day-count item pins the counts), and the accepted_by of the record and of every entry names the owner's acceptance of its day in the session and quotes his words; no exception is dated later than the record. The header states that the owner accepted the whole record on 2026-11-18, that on 2026-11-28 he accepted the seven further pairs and the record was re-signed, that Claude entered each acceptance, that no figure, pair, distance, reason or bound of the 42 earlier entries changed with the date, and states the earlier acceptances of 2026-11-05, 2026-11-06, 2026-11-07 and 2026-11-14 as history, each superseded on every earlier entry by the acceptance of 2026-11-18, with no sentence stating an earlier day as the one the record now carries. The check's reader on the committed record finds it and every exception signed. The test fails on a record or an exception dated or signed otherwise, an exception dated after the record, or a header that does not state the acceptances and keep the earlier days as history. Out of scope is the derating policy and any field of the record other than accepted_by, accepted_on and the header.
        _, data = committed()
        self.assertEqual(len(data["accepted_exceptions"]), EXCEPTION_COUNT)
        self.day_and_signer_hold(self, data)
        for position, entry in enumerate(data["accepted_exceptions"]):
            self.assertLessEqual(board_check.iso_date(entry["accepted_on"]), board_check.iso_date(data["accepted_on"]), position)
        header = self.header()
        for phrase in ("On 2026-11-18 the owner accepted the whole record in the working session",
                       'in his words "I accept the separation basis record as signed."',
                       "entered that acceptance, as its own commit, in the record's own accepted_by and accepted_on and in the accepted_by and accepted_on of each of its 42 accepted_exceptions entries",
                       "the record and every one of the 42 entries read accepted_on 2026-11-18",
                       "no figure, pair, distance, reason or bound changed with the date",
                       "are history, each superseded on every entry by the acceptance of 2026-11-18"):
            self.assertIn(phrase, header, phrase)
        # the header states the 2026-11-28 acceptance of the seven further pairs and the re-signing, and that the 42 earlier entries keep 2026-11-18
        for phrase in ("On 2026-11-28 the owner accepted seven further item pairs in the working session",
                       '"Agree 7 pairs as signed"',
                       "chose to re-sign the record that day",
                       "and Claude entered them and re-signed the record that day",
                       "the record's own accepted_on reads 2026-11-28 and its 42 earlier entries keep 2026-11-18",
                       "each entry carries accepted_on 2026-11-28",
                       "No figure, pair, distance, reason or bound of the 42 earlier entries changed"):
            self.assertIn(phrase, header, phrase)
        self.assertLess(header.index("2026-11-18 the owner accepted the whole record"), header.index("On 2026-11-28 the owner accepted seven further item pairs"))
        # the earlier acceptances stay in the header as history
        self.assertIn("The owner accepted it on 2026-11-05 by telling Claude, in writing in the working session, to enter the owner's acceptance on the owner's behalf", header)
        self.assertLess(header.index("The owner accepted it on 2026-11-05"), header.index("2026-11-18 the owner accepted the whole record"))
        self.assertIn("On 2026-11-06 the owner re-signed the whole record in writing", header)
        for phrase in ("On 2026-11-07 the owner accepted", "from 60.4 kohm to 59 kohm", "rows 5, 10 and 11", "accepted_on 2026-11-07 until the acceptance of 2026-11-18",
                       "every other entry kept its signer and the day 2026-11-06", "not re-signed as a whole on 2026-11-07"):
            self.assertIn(phrase, header, phrase)
        for phrase in ("On 2026-11-14 the owner, in writing to Claude, accepted the changes the re-laid mains side needed", "twelve entries of constraint clearance were added",
                       "now state the 0.51 mm gap", "the record's own accepted_on read 2026-11-14 as the latest acceptance",
                       "every other entry kept its signer and day", "HF115F-I/005-1HS3A now fitted as K201"):
            self.assertIn(phrase, header, phrase)
        # no comment line of the record, header or body, states a day other than 2026-11-18 as the one the record or an entry now carries
        for stale in self.STALE_DAY_STATEMENTS:
            self.assertNotIn(stale, header, stale)
        comments = self.comment_text(record_text())
        for stale in self.STALE_DAY_STATEMENTS:
            self.assertNotIn(stale, comments, stale)
        # the scan is real: a body comment that says an earlier day is the day an entry carries is caught
        faulty = record_text().replace("  # accepted_by and accepted_on was entered on 2026-11-06", "  # accepted_by and accepted_on is entered on 2026-11-06", 1)
        self.assertNotEqual(faulty, record_text())
        self.assertIn("is entered on 2026-11-06", self.comment_text(faulty))
        with self.assertRaises(AssertionError):
            for stale in self.STALE_DAY_STATEMENTS:
                self.assertNotIn(stale, self.comment_text(faulty), stale)
        signed, problems = reading()
        self.assertIsNotNone(signed)
        assert_reads_clean(self, problems)
        # a record dated before its exceptions, or an exception dated after the record, is not signed
        late = [dict(e) for e in data["accepted_exceptions"]]
        late[0]["accepted_on"] = "2026-12-31"
        self.assertIsNotNone(board_check.entry_unsigned(late[0], board_check.iso_date(data["accepted_on"]), datetime.date(2026, 12, 31)))
        # the check is real: an entry on any earlier day, with another signer, or a record on an earlier day is caught
        for position in range(len(data["accepted_exceptions"])):
            for day in (self.RESIGNED, self.ZERO_CROSS_DAY, self.RELAID):
                entries = [dict(e) for e in data["accepted_exceptions"]]
                entries[position]["accepted_on"] = day
                with self.assertRaises(AssertionError, msg=(position, day)):
                    self.day_and_signer_hold(self, dict(data, accepted_exceptions=entries))
            entries = [dict(e) for e in data["accepted_exceptions"]]
            entries[position]["accepted_by"] = "David Baker (owner), entered by Claude on the owner's written instruction"
            with self.assertRaises(AssertionError, msg=position):
                self.day_and_signer_hold(self, dict(data, accepted_exceptions=entries))
        for day in (self.RESIGNED, self.ZERO_CROSS_DAY, self.RELAID):
            with self.assertRaises(AssertionError, msg=day):
                self.day_and_signer_hold(self, dict(data, accepted_on=day))


    @staticmethod
    def day_split_holds(case, data):
        """The record's accepted_exceptions number 47, the 42 of the finished layout reading accepted_on 2026-11-18 and the five item-pair entries 2026-11-28, and the record's own day reads 2026-11-28; any other count or day on any entry fails."""
        import collections
        entries = data["accepted_exceptions"]
        case.assertEqual(len(entries), EXCEPTION_COUNT)
        days = collections.Counter(str(board_check.iso_date(entry.get("accepted_on"))) for entry in entries)
        case.assertEqual(days, collections.Counter({"2026-11-18": EARLIER_EXCEPTIONS - len(SHERLOCK_HEADERS), "2026-11-28": ITEM_PAIR_ENTRIES,
                                                    SHERLOCK_DAY: len(SHERLOCK_HEADERS)}))
        case.assertEqual([str(board_check.iso_date(entry.get("accepted_on"))) for entry in entries[:EARLIER_EXCEPTIONS]],
                         [SHERLOCK_DAY if entry.get("connector") in SHERLOCK_HEADERS else "2026-11-18" for entry in entries[:EARLIER_EXCEPTIONS]])
        case.assertEqual(str(board_check.iso_date(data.get("accepted_on"))), RECORD_DAY)

    def test_the_committed_exceptions_split_across_the_three_acceptance_days_as_stated(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-RE-SIGNING-ITEM-DAY-COUNTS-MATCH-THE-RECORD.C3: The committed separation basis record holds 47 accepted_exceptions entries, 42 reading accepted_on 2026-11-18 and 5 reading accepted_on 2026-11-28 (the five cover the seven pairs the owner accepted), and the record's own accepted_on reads 2026-11-28, the day the owner accepted the seven further pairs in the working session and re-signed the record; no entry reads a day later than the record. A test of the record reads the committed record and fails on any other count, on any entry reading a day other than those two, on a different number of entries for either day, and on a record reading another day. Out of scope is every other field of the record and the days of the earlier acceptances, which are history.

        import copy
        _, data = committed()
        self.day_split_holds(self, data)
        faulty = {}
        for day in ("2026-11-06", "2026-11-07", "2026-11-14", "2026-11-05", "2026-11-29"):
            moved = copy.deepcopy(data)
            moved["accepted_exceptions"][0]["accepted_on"] = day
            faulty[f"one entry on {day}"] = moved
        for position in range(len(data["accepted_exceptions"])):
            moved = copy.deepcopy(data)
            moved["accepted_exceptions"][position]["accepted_on"] = "2026-11-14"
            faulty[f"entry {position} on 2026-11-14"] = moved
        dropped = copy.deepcopy(data)
        del dropped["accepted_exceptions"][0]
        faulty["dropped"] = dropped
        duplicated = copy.deepcopy(data)
        duplicated["accepted_exceptions"].append(copy.deepcopy(duplicated["accepted_exceptions"][0]))
        faulty["duplicated"] = duplicated
        faulty["record on an earlier day"] = dict(copy.deepcopy(data), accepted_on="2026-11-14")
        for label, broken in faulty.items():
            with self.assertRaises(AssertionError, msg=label):
                self.day_split_holds(self, broken)

    def test_the_two_kinghelm_headers_state_the_maker_hole_band_and_the_record_header_states_the_ruling(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C10: The committed record's two same-connector hole_to_hole entries for the Kinghelm load-cell headers J630 and J635 each state accepted_mm 1.15, each state in their reason the 0.80 +0.10/-0.00 mm hole the maker's sheet asks for, and each carry accepted_on 2026-11-18. The record's three same-connector hole_to_hole entries for the JST headers J791, J821 and J861 keep accepted_mm 1.25. The record's header states that the plated holes of J630 and J635 become 0.85 mm, that the entries stand at 1.15 mm in place of 1.25 mm, that they carried the day 2026-11-14 until the acceptance of 2026-11-18, and that the other three headers keep their 0.75 mm drill and 1.25 mm. An entry of a Kinghelm header left at an earlier day is refused. Out of scope is any entry of another connector.

        # The owner's ruling of 2026-11-14 on the Kinghelm headers' holes: J630 and J635 are drilled 0.85 mm, the middle of the maker's 0.80 +0.10/-0.00 mm, so their same-connector entries state 1.15 mm and the header states the ruling and the day.
        _, data = committed()
        for entry in (e for e in data["accepted_exceptions"] if e.get("connector") in KINGHELM_HEADERS):
            self.assertEqual(entry["accepted_on"], "2026-11-18")
            self.assertIn("0.80 +0.10/-0.00 mm hole the Kinghelm KH-PH-5P-Z sheet asks for", entry["reason"])
        header = self.header()
        for phrase in ("the plated holes of J630 and J635 become 0.85 mm", "the stock 0.75 mm is below it", "at the 1.15 mm that a 2.0 mm pitch leaves with that drill",
                       "in place of 1.25 mm", "they carried accepted_on 2026-11-14 until the acceptance of 2026-11-18", "J861 is the maker's own 0.7 +0.1 mm part and keeps the 0.75 mm drill and 1.25 mm, and kept the day 2026-11-06 until the acceptance of 2026-11-18; J791 and J821 did the same until the change of 2026-12-20 below"):
            self.assertIn(phrase, header, phrase)
        self.assertIn("J630 and J635 are at 1.15 mm (0.85 mm drill of their own project footprint)", " ".join(record_text().split()).replace("# ", ""))
        # the check can fail: a header of the old figure, or an entry left at the old day, is caught
        for connector in KINGHELM_HEADERS:
            entries = [dict(e) for e in data["accepted_exceptions"]]
            at = next(i for i, e in enumerate(entries) if e.get("connector") == connector)
            entries[at]["accepted_on"] = self.RESIGNED
            with self.assertRaises(AssertionError):
                self.day_and_signer_hold(self, dict(data, accepted_exceptions=entries))

    REMOVAL_STATEMENT = ("entry for the C606 pad pair", "was removed on 2026-11-07", "on the owner's written instruction",
                         "the removal excuses nothing and relaxes nothing", "the removal changed no signature day")

    @classmethod
    def removal_and_day_hold(cls, case, data, header):
        """The record's signature day and the header's removal statement, judged as the removal item requires."""
        case.assertEqual(len(data["accepted_exceptions"]), EXCEPTION_COUNT)
        cls.day_and_signer_hold(case, data)
        for phrase in cls.REMOVAL_STATEMENT:
            case.assertIn(phrase, header, phrase)

    @staticmethod
    def c606_entries(data):
        """Entries naming a C606 pad in the between, nets_a or nets_b form."""
        return [e for e in data["accepted_exceptions"]
                if any("C606" in str(name) for key in ("between", "nets_a", "nets_b") for name in (e.get(key) or []))]

    def test_the_c606_scan_catches_the_pair_in_between_nets_a_and_nets_b(self):
        # SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED.C1: The main board's separation basis record holds no accepted_exceptions entry for mains_to_mains creepage between C606.1 and C606.2. The record's test fails on a record that holds such an entry, whether the pair is named in an entry's between, nets_a or nets_b. Out of scope: every other entry and every figure of the record.
        _, data = committed()
        self.assertEqual(self.c606_entries(data), [])
        for form in ({"between": ["C606.1", "C606.2"]}, {"nets_a": ["C606.1"], "nets_b": ["C606.2"]},
                     {"nets_a": ["C606.1", "C606.2"]}, {"nets_b": ["C606.1", "C606.2"]}):
            entry = dict(data["accepted_exceptions"][0])
            for key in ("between", "nets_a", "nets_b"):
                entry.pop(key, None)
            entry.update(form, constraint="creepage", pair="mains_to_mains")
            self.assertEqual(self.c606_entries(dict(data, accepted_exceptions=data["accepted_exceptions"] + [entry])), [entry], form)

    def test_the_record_holds_no_c606_entry_keeps_every_day_and_the_header_states_the_removal(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED.C1: The main board's separation basis record holds no accepted_exceptions entry for mains_to_mains creepage between C606.1 and C606.2. The record's test fails on a record that holds such an entry, whether the pair is named in an entry's between, nets_a or nets_b. Out of scope: every other entry and every figure of the record.
        # SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED.C2: Every test and record under the repository that states the number of the record's accepted_exceptions entries states the number the record holds, and none lists the C606 pair among them. The record's own test pins that number and fails on a record whose count differs. Out of scope: the day each entry carries, which the finished header item's criterion on the re-signing day and later acceptances governs.
        # SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED.C3: The header comment of the record states in one sentence that the entry for the C606 pad pair was removed on 2026-11-07 on the owner's written instruction, that the removal excuses nothing and relaxes nothing, and that the removal changed no signature day. The record's test fails on a header lacking any part of that sentence. Out of scope: any figure, pair or reason.
        _, data = committed()
        header = self.header()
        self.assertEqual(self.c606_entries(data), [])
        self.assertEqual(len(data["accepted_exceptions"]), EXCEPTION_COUNT)
        self.removal_and_day_hold(self, data, header)
        sentence = [s for s in header.split(". ") if "C606" in s and "removed on 2026-11-07" in s]
        self.assertEqual(len(sentence), 1)
        for phrase in self.REMOVAL_STATEMENT:
            self.assertIn(phrase, sentence[0])
        # the check is real: a changed top-level day, a changed entry day, or a header without the statement is caught
        moved = dict(data, accepted_on=self.RESIGNED)
        with self.assertRaises(AssertionError):
            self.removal_and_day_hold(self, moved, header)
        for position in (0, 15, EXCEPTION_COUNT - 1):
            entries = [dict(e) for e in data["accepted_exceptions"]]
            entries[position]["accepted_on"] = "2026-11-05"
            with self.assertRaises(AssertionError):
                self.removal_and_day_hold(self, dict(data, accepted_exceptions=entries), header)
        for phrase in self.REMOVAL_STATEMENT:
            with self.assertRaises(AssertionError):
                self.removal_and_day_hold(self, data, header.replace(phrase, "x"))
        with self.assertRaises(AssertionError):
            self.removal_and_day_hold(self, data, header.replace("removed on 2026-11-07", "removed on 2026-11-06"))
        with self.assertRaises(AssertionError):
            self.removal_and_day_hold(self, dict(data, accepted_exceptions=data["accepted_exceptions"][:-1]), header)
        _, problems = reading()
        assert_reads_clean(self, problems)


class NetPairAndSamePartDrafts(unittest.TestCase):
    """The net-pair, same-part, opto-triac pin-5 and gate-resistor entries that follow the earlier entries of the committed record, signed with it."""

    def net_pairs(self, data):
        return [e for e in data["accepted_exceptions"] if "nets_a" in e]

    def same_part(self, data):
        """The same-part creepage entries that name the set N: not the opto-triac, gate-resistor or clearance entries, which state their own grounds."""
        return [e for e in data["accepted_exceptions"][ORIGINAL_ENTRIES:]
                if "between" in e and e["constraint"] == "creepage" and e["between"][0].split(".")[0] not in NO_CONNECT_PART_REFS + GATE_RESISTOR_REFS]

    def test_the_seven_kept_net_pair_entries_hold_the_lists_working_voltages_and_distances_the_leaf_sets(self):
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED-C1-MATCHES-THE-SIGNED-RECORD.C1: The criterion SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C1 (or the criterion that supersedes it) states the net-pair entry count the committed separation basis record holds at the commit it is judged against, which is seven, its title and its text give the same count, and a test that names that count traces to it. Out of scope is any entry of another form.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C3: The committed record holds exactly seven net-pair entries, numbers 1, 2, 3, 5, 8, 10 and 11 of the eleven drafted, with the constraint, nets_a, nets_b, working_voltage_v and accepted_mm of those entries (the 10 V entries 1 and 10 at 0.4 mm creepage and 2 and 11 at 0.2 mm clearance), none of entries 4, 6, 7 and 9, each accepted_mm the record's band figure for its working voltage, no entry reducing a pair that can reach the supply voltage or a held pair, and its single-fault table holding a row for each of those seven numbers and for no other. The check's own reader reads the entries with no problem. Out of scope is any entry of another form.
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C10: The committed record holds exactly seven accepted_exceptions entries of the net-pair form, numbers 1, 2, 3, 5, 8, 10 and 11 of the eleven this leaf drafts, whose constraint, nets_a, nets_b, working_voltage_v and accepted_mm equal those of the entries this leaf lists (entries 1 and 10 at 0.4 mm and entries 2 and 11 at 0.2 mm, all at 10 V), holds none of entries 4, 6, 7 and 9, and the check's own reader reads them with no problem. Out of scope is any entry of another form.
        # Seven of the eleven are kept: the signed run of the layout rule check reported no shortfall for entries 4, 6, 7 and 9, which are removed.
        _, data = committed()
        entries = self.net_pairs(data)
        found = [(e["constraint"], e["nets_a"], e.get("nets_b"), e["working_voltage_v"], e["accepted_mm"]) for e in entries]
        self.assertEqual(found, NET_PAIRS)
        self.assertEqual(len(entries), 7)
        self.assertEqual(len({(c, tuple(a), tuple(b or ()), v, k) for c, a, b, v, k in found}), 7)
        for entry in entries:
            self.assertEqual(entry["pair"], "mains_to_mains")
        _, problems = reading()
        assert_reads_clean(self, problems)
        # the reader reads an entry whose list is emptied or whose voltage is dropped as broken
        first = data["accepted_exceptions"].index(entries[2])
        for key in ("nets_a", "working_voltage_v"):
            broken = list(data["accepted_exceptions"])
            broken[first] = {k: v for k, v in entries[2].items() if k != key}
            _, problems = reading(dict(data, accepted_exceptions=broken))
            self.assertTrue(any(p.location.endswith(f"accepted_exceptions[{first}].{'between' if key == 'nets_a' else key}") for p in problems), key)

    def test_every_listed_net_is_written_as_the_netlist_writes_it_and_none_repeats(self):
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C2: Every net a net-pair entry lists is a Mains-class net of the main board. Inspected against the main board's project file and netlist on the branch that carries it: each of the nets below matches a Mains-class pattern of its net_settings and is a net of the netlist, and this test holds only the naming form and the distinctness of the lists.
        _, data = committed()
        known = set(SET_N) | set(GATE_AND_LED) | {M + "DISCH_A", M + "DISCH_B", "/LINE", Z + "ZC_N1", S + "VMEAS_N1", S + "VMEAS_N2"}
        for entry in self.net_pairs(data):
            for key in ("nets_a", "nets_b"):
                names = entry.get(key, [])
                self.assertEqual(len(names), len(set(names)), names)
                for name in names:
                    self.assertIsInstance(name, str)
                    self.assertTrue((name.startswith("/") or name.startswith("unconnected-(U")) and name == name.strip(), name)
                    self.assertIn(name, known)
        for name in known:
            self.assertEqual(name.count("/"), 0 if not name.startswith("/") else 1 if not name[1:].count("/") else 2, name)

    def test_each_accepted_distance_is_the_band_figure_for_its_working_voltage(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C3: The committed record holds exactly seven net-pair entries, numbers 1, 2, 3, 5, 8, 10 and 11 of the eleven drafted, with the constraint, nets_a, nets_b, working_voltage_v and accepted_mm of those entries (the 10 V entries 1 and 10 at 0.4 mm creepage and 2 and 11 at 0.2 mm clearance), none of entries 4, 6, 7 and 9, each accepted_mm the record's band figure for its working voltage, no entry reducing a pair that can reach the supply voltage or a held pair, and its single-fault table holding a row for each of those seven numbers and for no other. The check's own reader reads the entries with no problem. Out of scope is any entry of another form.
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C3: Each creepage entry's accepted distance is the band figure for its working voltage
        _, data = committed()
        for entry in self.net_pairs(data):
            with self.subTest(nets=entry["nets_a"][:1], volts=entry["working_voltage_v"], constraint=entry["constraint"]):
                figure = board_check.band_figure(data, f"{entry['constraint']}_mm", entry["working_voltage_v"])
                self.assertEqual(decimal(entry["accepted_mm"]), figure)
                self.assertIsNone(board_check.net_pair_entry_problem(entry, data))
                lowered = dict(entry, accepted_mm=float(decimal(entry["accepted_mm"]) - fractions.Fraction(1, 10)))
                self.assertIsNotNone(board_check.net_pair_entry_problem(lowered, data), "a distance 0.1 mm below the band figure is refused")
                raised = dict(entry, working_voltage_v=entry["working_voltage_v"] + 1)
                if entry["constraint"] == "creepage" and entry["working_voltage_v"] >= 50:
                    # the same distance at a voltage one step up can fall under the next band figure; the helper judges it on the rows, not on the entry's own word
                    self.assertEqual(board_check.net_pair_entry_problem(raised, data) is None,
                                     decimal(entry["accepted_mm"]) >= board_check.band_figure(data, "creepage_mm", raised["working_voltage_v"]))
        ten = [e for e in self.net_pairs(data) if e["working_voltage_v"] == 10]
        self.assertEqual({(e["constraint"], e["accepted_mm"], tuple(e["nets_a"])) for e in ten if e["nets_a"] in (SET_N, GATE_AND_LED)},
                         {("creepage", 0.4, tuple(SET_N)), ("clearance", 0.2, tuple(SET_N)),
                          ("creepage", 0.4, tuple(GATE_AND_LED)), ("clearance", 0.2, tuple(GATE_AND_LED))})

    def test_no_entry_reduces_a_pair_that_can_reach_the_supply_voltage_or_a_held_pair(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C3: The committed record holds exactly seven net-pair entries, numbers 1, 2, 3, 5, 8, 10 and 11 of the eleven drafted, with the constraint, nets_a, nets_b, working_voltage_v and accepted_mm of those entries (the 10 V entries 1 and 10 at 0.4 mm creepage and 2 and 11 at 0.2 mm clearance), none of entries 4, 6, 7 and 9, each accepted_mm the record's band figure for its working voltage, no entry reducing a pair that can reach the supply voltage or a held pair, and its single-fault table holding a row for each of those seven numbers and for no other. The check's own reader reads the entries with no problem. Out of scope is any entry of another form.
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C4: No net-pair entry reduces the figure of a pair that can reach the supply voltage or of a held pair
        _, data = committed()
        held = data["mains_to_mains"]["held_at_reinforced"]
        entries = self.net_pairs(data)
        for entry in entries:
            self.assertLess(entry["working_voltage_v"], 250, entry["nets_a"])
            self.assertLess(entry["working_voltage_v"], board_check.basis_voltage(data["working_voltage"]))
            self.assertEqual(held_across(entry, held), [], entry["nets_a"])
            listed = set(entry["nets_a"]) | set(entry.get("nets_b", []))
            for name in listed:
                leaf = name.rsplit("/", 1)[-1]
                for excluded in ("LINE_MOD", "LINE_IN", "LINE_F", "LINE1", "SNUB", "GATE_R", "MT2", "OPTO_MT"):
                    self.assertNotIn(excluded, leaf, name)
        # the check for a held pair can fail: the same entries with the held pair listed on opposite sides are caught
        crossed = dict(entries[2], nets_a=["/LINE"], nets_b=["/LINE1"])
        self.assertEqual(held_across(crossed, held), [("/LINE", "/LINE1")])
        crossed = dict(entries[2], nets_a=["/Mains entry and load feed/LINE_IN"], nets_b=["/LINE1"])
        self.assertEqual(len(held_across(crossed, held)), 1)
        # a triac gate net or the zero-cross LED anode is paired with /NEUTRAL alone, never listed in set N, and a gate
        # network net is in no entry; the one other entry listing the LED anode is the zero-cross midpoint's own
        def placed_right(entry):
            names = set(entry["nets_a"]) | set(entry.get("nets_b", []))
            if {P + "PUMP_C_GATE_R", P + "PUMP_S_GATE_R"} & names:
                return False
            if not names & set(GATE_AND_LED):
                return True
            if entry["nets_a"] == [Z + "ZC_N1"]:
                return True
            return entry["nets_a"] == GATE_AND_LED and entry.get("nets_b") == ["/NEUTRAL"]
        for entry in entries:
            self.assertTrue(placed_right(entry), entry["nets_a"])
        # the check can fail: a gate net in set N, against a measurement net, beside a second net, or a gate network net listed
        for bad in (dict(entries[0], nets_a=SET_N + [P + "PUMP_C_TRIAC_G"]), dict(entries[5], nets_b=[S + "AMC_AIN0P"]),
                    dict(entries[5], nets_b=["/NEUTRAL", Z + "ZC_LED_A"]), dict(entries[5], nets_a=GATE_AND_LED[:2]),
                    dict(entries[2], nets_a=[P + "PUMP_C_GATE_R"])):
            self.assertFalse(placed_right(bad), bad["nets_a"])

    def test_each_net_pair_reason_states_the_derivation_of_its_working_voltage(self):
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C5: Each net-pair entry's reason states the derivation of its working voltage
        _, data = committed()
        entries = self.net_pairs(data)
        needles = {
            0: ("10 V", "0.000832639467", "2.7 V", "3.2 V", "fifteen"), 1: ("10 V", "0.2 mm", "fifteen"),
            2: ("253 / 2 = 126.5 V", "R101", "R104", "intact"), 3: ("126.5 V", "0.5 %", "10 V", "intact"),
            4: ("253 / 2 = 126.5 V", "R630", "R631", "intact"),
            5: ("0.666944", "0.333888", "253 x", "84.3 V is the value", "84.5 V written", "intact"),
            6: ("0.333888", "84.5 + 10 = 94.5", "intact"), 7: ("0.666944", "168.7 + 10 = 178.7", "178.8", "intact"),
            8: ("0.333888", "253 x (1 - 0.333888) = 168.5", "168.6", "intact"),
            9: ("1.2 V above NEUTRAL", "10 V band row (creepage 0.4 mm)", "PUMP_C_GATE_R", "microamps", "118 kohm", "2.14 mA", "rows 10"),
            10: ("1.2 V above NEUTRAL", "10 V band row (clearance 0.2 mm)", "PUMP_S_GATE_R", "microamps", "118 kohm", "2.14 mA", "rows 11"),
        }
        for position, entry in zip(KEPT_NET_PAIRS, entries):
            position -= 1
            with self.subTest(position=position):
                for needle in needles[position]:
                    self.assertIn(needle, entry["reason"])
                self.assertIn("drafter's figure for the owner to accept or correct", entry["reason"])
                if 2 <= position <= 8:
                    self.assertIn(f"judged in row {position + 1} of the single-fault table", entry["reason"])
                self.assertTrue(entry["bounded_by"].strip())
                self.assertRegex(entry["bounded_by"], r"F101|branch fuses|energy")
                self.assertNotIn("the part itself", entry["bounded_by"])

    def test_the_set_n_reasons_state_the_reduction_holds_while_the_circuit_is_intact_and_name_the_fault_states(self):
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C5: Each net-pair entry's reason states the derivation of its working voltage
        _, data = committed()
        entries = self.net_pairs(data)[:2]
        self.assertEqual([e["constraint"] for e in entries], ["creepage", "clearance"])
        for entry in entries:
            with self.subTest(constraint=entry["constraint"]):
                for needle in SET_N_CAVEAT:
                    self.assertIn(needle, entry["reason"])

    def test_each_same_part_pad_pair_the_layout_reports_short_has_one_creepage_entry_and_the_set_n_parts_hold_no_clearance_entry(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C4: The committed record holds six same-part creepage entries, for the two sense-pad pairs of R105 (pad 1 with pad 2 and pad 4 with pad 3) and R605 to R608, and none for C606 or for the R105 pairs pad 1 with pad 3 and pad 4 with pad 2, whose entries were removed as stale on 2026-11-07 (C606, SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED) and on 2026-11-14 (R105), each with accepted_mm equal to the pair's edge-to-edge pad gap in the layout, each below 1.5 mm and below the signed creepage, each of pair mains_to_mains, naming the part and the set N of neutral-referenced nets with a working voltage under 10 V in its reason and the entry fuse and branch fuses in its bounding element. It also holds twelve same-part clearance entries, each between two pads of one part, for R101 to R104, R704, R705, R714 and R715 at 1.8 mm and for pad 5 of U701 and of U711 with pads 4 and 6 at 0.76 mm, each of pair mains_to_mains, each with accepted_mm equal to the pair's gap in the layout and below the signed terminal clearance of 2.0 mm, each stating in its reason that the gap is the part's own pad gap and the entry excuses only that pair. It holds no same-part entry for a pair under 1.5 mm that the finished layout reports no shortfall for, the C606 pair and the two R105 pairs named above included. Out of scope is a pair of 1.5 mm or more.
        # The draft held both for each of 27 pairs (54 entries). The signed run of the layout rule check on the final board reported a creepage shortfall for nine of the pairs and none for the other eighteen, so nine creepage entries were kept; the owner removed the C606 entry on 2026-11-07 as stale, and the re-laid mains side of 2026-11-14 removed R105's pairs 1 with 3 and 4 with 2 (the new shunt footprint stands them 3.25 mm apart), leaving six. The clearance entries of the same layout are for other parts and are held to their own test.
        _, data = committed()
        entries = self.same_part(data)
        self.assertEqual(len(SAME_PART), 24)
        self.assertEqual(len(entries), len(KEPT_SAME_PART))
        self.assertEqual(len(entries), KEPT_SAME_PART_COUNT)
        self.assertEqual([e["constraint"] for e in entries], ["creepage"] * len(KEPT_SAME_PART))
        for ref, one, other, gap in SAME_PART:
            with self.subTest(pair=f"{ref}.{one}-{other}"):
                found = [e for e in entries if e["between"] == [f"{ref}.{one}", f"{ref}.{other}"]]
                if (ref, one, other) not in KEPT_SAME_PART:
                    self.assertEqual(found, [])
                    continue
                self.assertEqual([e["constraint"] for e in found], ["creepage"])
                for entry in found:
                    self.assertEqual(entry["pair"], "mains_to_mains")
                    self.assertEqual(decimal(entry["accepted_mm"]), decimal(gap))
                    self.assertLess(entry["accepted_mm"], 1.5)
                    self.assertLess(entry["accepted_mm"], data["mains_to_mains"]["creepage_mm"])
        # a pair of one of these parts standing 1.5 mm or more apart, or a part whose pins clear the figure, has no entry
        pairs = {frozenset(e["between"]) for e in entries}
        for left, right in (("C607.1", "C607.2"), ("R105.1", "R105.4"), ("R105.1", "R105.3"), ("R105.4", "R105.2"), ("U601.1", "U601.3"), ("U601.8", "U601.10"), ("T701.1", "T701.3")):
            self.assertNotIn(frozenset((left, right)), pairs)
        self.assertEqual({e["between"][0].split(".")[0] for e in entries}.isdisjoint({"T701", "T711", "U701", "U711", "K201", "K731", "K741"}), True)
        # no part of the set N pairs holds a clearance entry, and no pair in the table has both a creepage and a clearance same-part entry of the set N kind
        clearance_parts = {pad.split(".")[0] for e in data["accepted_exceptions"] if "between" in e and e["constraint"] == "clearance" for pad in e["between"]}
        self.assertTrue(clearance_parts.isdisjoint({ref for ref, _, _, _ in SAME_PART}), clearance_parts)
        _, problems = reading()
        assert_reads_clean(self, problems)

    def test_each_same_part_entry_states_its_ground_and_bounding_element(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C4: The committed record holds six same-part creepage entries, for the two sense-pad pairs of R105 (pad 1 with pad 2 and pad 4 with pad 3) and R605 to R608, and none for C606 or for the R105 pairs pad 1 with pad 3 and pad 4 with pad 2, whose entries were removed as stale on 2026-11-07 (C606, SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED) and on 2026-11-14 (R105), each with accepted_mm equal to the pair's edge-to-edge pad gap in the layout, each below 1.5 mm and below the signed creepage, each of pair mains_to_mains, naming the part and the set N of neutral-referenced nets with a working voltage under 10 V in its reason and the entry fuse and branch fuses in its bounding element. It also holds twelve same-part clearance entries, each between two pads of one part, for R101 to R104, R704, R705, R714 and R715 at 1.8 mm and for pad 5 of U701 and of U711 with pads 4 and 6 at 0.76 mm, each of pair mains_to_mains, each with accepted_mm equal to the pair's gap in the layout and below the signed terminal clearance of 2.0 mm, each stating in its reason that the gap is the part's own pad gap and the entry excuses only that pair. It holds no same-part entry for a pair under 1.5 mm that the finished layout reports no shortfall for, the C606 pair and the two R105 pairs named above included. Out of scope is a pair of 1.5 mm or more.
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C7: Each same-part between entry of constraint creepage that names the set N of neutral-referenced nets has a reason that names that the part's pitch forces the gap, that both pads are on nets of the neutral-referenced set with a working voltage under 10 V across the gap, and that the part is not changed, and its bounded_by names the energy limit of the circuit and the entry fuse for any path to the line. Each same-part clearance entry, and each creepage entry for a pad pair outside set N, states its own ground in its reason instead, that the gap is the part's own pad gap and the entry excuses only that pair, and a bounding element. Out of scope is the owner's acceptance.
        _, data = committed()
        for entry in self.same_part(data):
            with self.subTest(between=entry["between"], constraint=entry["constraint"]):
                for phrase in ("pitch of", "forces the gap", "set N", "under 10 V rms", "The part is not changed"):
                    self.assertIn(phrase, entry["reason"])
                self.assertIn(entry["between"][0].split(".")[0], entry["reason"])
                for phrase in ("neutral-referenced circuit can supply", "F101", "branch fuses"):
                    self.assertIn(phrase, entry["bounded_by"])
        # R105's two sense-pad pairs are one part's pairs and share their bounding element, so the texts cannot drift apart
        entries = [e for e in self.same_part(data) if e["between"][0].startswith("R105.")]
        self.assertEqual(len(entries), 2)
        for entry in entries[1:]:
            self.assertEqual(entry["bounded_by"], entries[0]["bounded_by"])

    def test_each_same_part_clearance_entry_states_its_own_ground_and_bounding_element(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.C7: Each same-part between entry of constraint creepage that names the set N of neutral-referenced nets has a reason that names that the part's pitch forces the gap, that both pads are on nets of the neutral-referenced set with a working voltage under 10 V across the gap, and that the part is not changed, and its bounded_by names the energy limit of the circuit and the entry fuse for any path to the line. Each same-part clearance entry, and each creepage entry for a pad pair outside set N, states its own ground in its reason instead, that the gap is the part's own pad gap and the entry excuses only that pair, and a bounding element. Out of scope is the owner's acceptance.
        _, data = committed()
        entries = data["accepted_exceptions"]
        clearance = [e for e in entries if "between" in e and e["constraint"] == "clearance"]
        self.assertEqual(len(clearance), SAME_PART_CLEARANCE_COUNT)
        for entry in clearance:
            ref = entry["between"][0].split(".")[0]
            with self.subTest(between=entry["between"]):
                self.assertIn(ref, entry["reason"])
                self.assertIn("The part is not changed", entry["reason"])
                self.assertIn("excuses only this pair of pads", entry["reason"])
                self.assertIn("pad-to-pad terminal clearance", entry["reason"])
                self.assertTrue(entry["bounded_by"].strip())
                if ref in DISCHARGE_RESISTOR_REFS:
                    for phrase in ("1.80 mm apart edge to edge", "the 1206 package's own pad gap and not a layout choice", "253 / 2 = 126.5 V rms", "net-pair creepage entry at 1.6 mm"):
                        self.assertIn(phrase, entry["reason"])
                    for phrase in ("F101", "branch fuses", "1 Mohm"):
                        self.assertIn(phrase, entry["bounded_by"])
                elif ref in GATE_RESISTOR_REFS:
                    for phrase in ("1.80 mm apart edge to edge", "the 1206 package's own pad gap and not a layout choice", "the same figure as the creepage entry of the same pair"):
                        self.assertIn(phrase, entry["reason"])
                    self.assertIn("NOT independent of the controller", entry["bounded_by"])
                else:
                    self.assertIn(ref, NO_CONNECT_PART_REFS)
                    for phrase in ("forces the gap", "pin 5", "1.54 mm edge to edge"):
                        self.assertIn(phrase, entry["reason"])
                    self.assertIn("F101", entry["bounded_by"])
                # a pair that also holds a creepage entry is bounded by the same words, so the two cannot drift apart
                twin = [e for e in entries if "between" in e and e["constraint"] == "creepage" and set(e["between"]) == set(entry["between"])]
                self.assertLessEqual(len(twin), 1)
                for other in twin:
                    self.assertEqual(other["bounded_by"], entry["bounded_by"])
                    self.assertEqual(other["accepted_mm"], entry["accepted_mm"])
                self.assertEqual(bool(twin), ref not in DISCHARGE_RESISTOR_REFS)

    def test_the_record_holds_42_entries_each_signed_and_the_earlier_entries_are_unchanged(self):
        # SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS.C5: The separation basis record's same-connector hole spacing entries for J791 and J821 each state 1.20 mm, give the 0.80 mm drill of the maker's drawing as their reason, and carry the date of the owner's re-acceptance, and the record's header note states the change from 1.25 mm. An entry for J791 or J821 left at 1.25 mm, or one without the re-acceptance date, fails. The pre-order check passes both headers' hole spacing against the record. Out of scope: entries of other connectors.
        # The 1.25 mm and the day the earlier criteria here state for J791 and J821 are superseded: since 2026-12-20 those two entries stand at 1.20 mm for the 0.80 mm drill of the Molex Sherlock header, re-accepted that day.
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C2: The committed record's accepted_exceptions holds 42 entries: 4 pump-triac tab-to-lead creepage entries at 2.0 mm, 5 same-connector hole_to_hole entries, 3 at 1.25 mm for J791, J821 and J861 and 2 at 1.15 mm for J630 and J635, 7 net-pair entries, 6 same-part creepage entries, 12 same-part clearance entries, 4 opto-triac pin-5 creepage entries at 0.76 mm for U701 and U711, and 4 gate-resistor creepage entries. The test states why the count is 42 and not the 98 drafted before the layout was finished: 29 entries were used by a shortfall of the finished layout and the other 69 are removed, the 4 gate-resistor entries were added to the 29, the C606 pad-pair entry was removed on 2026-11-07 (SOL-SEPARATION-BASIS-STALE-C606-CREEPAGE-EXCEPTION-REMOVED), the 2 R105 creepage entries the re-laid mains side no longer reports short were removed on 2026-11-14, and the 12 same-part clearance entries that layout reports short were added on 2026-11-14. Every entry's pair is mains_to_mains or same_connector_pins, every entry has a non-empty reason and bounding element, and each between entry names two pads of one part. Out of scope is any figure not named here.
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C1: The committed separation-basis.yaml holds accepted_by and accepted_on at its top level, accepted_by non-empty, naming the owner and not a placeholder, accepted_on a calendar date written YYYY-MM-DD no later than the day the check runs; every entry of accepted_exceptions holds the same two fields under the same tests and dated no later than the record; and the check's own reader reads the record with no problem of any kind and returns it signed. The signed figures equal those the criteria it carries name: mains_to_mains clearance_mm 1.5, terminal_clearance_mm 2.0, creepage_mm 2.6, creepage_ahead_of_fuse_mm 2.6 and entry_fuse F101, mains_to_low_voltage clearance_mm 3.0 and creepage_mm 10.0, pollution degree 2, material group IIIa. A record with its acceptance removed, a placeholder or a future date is read as unsigned by the same reader. Out of scope is the owner's instruction itself.
        _, data = committed()
        assert_signed(self, data)
        entries = data["accepted_exceptions"][:EARLIER_EXCEPTIONS]
        # 98 were drafted; 29 are used by a shortfall of the finished layout and 69 are removed, the four gate-resistor pairs the layout reports short are added (33), the C606 entry is removed (32), the re-laid mains side removes two R105 entries (30) and adds twelve clearance entries (42)
        self.assertEqual(DRAFTED_EXCEPTIONS - REMOVED_AS_USED_BY_NONE, USED_BY_A_SHORTFALL)
        self.assertEqual(ORIGINAL_ENTRIES + 7 + 9 + 4, USED_BY_A_SHORTFALL)
        # the four gate-resistor creepage entries added at the finished layout were removed again with their four clearance entries (they are not in SAME_PART_CLEARANCE_COUNT now), and the R606 entry went the same day
        self.assertEqual(USED_BY_A_SHORTFALL - C606_REMOVED - R105_STALE_REMOVED - R606_REMOVED + SAME_PART_CLEARANCE_COUNT, EARLIER_EXCEPTIONS)
        self.assertEqual(len(entries), EARLIER_EXCEPTIONS)
        self.assertEqual(len(entries), ORIGINAL_ENTRIES + 7 + KEPT_SAME_PART_COUNT + 4 + len(GATE_RESISTOR_REFS) + SAME_PART_CLEARANCE_COUNT)
        self.assertEqual({(e["pair"], e["constraint"]) for e in entries},
                         {("mains_to_mains", "creepage"), ("mains_to_mains", "clearance"), ("same_connector_pins", "hole_to_hole")})
        self.assertEqual(sum(1 for e in entries if e["pair"] == "same_connector_pins"), 5)
        self.assertEqual(sum(1 for e in entries if "nets_a" in e), 7)
        self.assertEqual(sum(1 for e in entries if "between" in e), 4 + KEPT_SAME_PART_COUNT + 4 + len(GATE_RESISTOR_REFS) + SAME_PART_CLEARANCE_COUNT)
        self.assertEqual(sum(1 for e in entries if "between" in e and e["constraint"] == "clearance"), SAME_PART_CLEARANCE_COUNT)
        self.assertEqual(SAME_PART_CLEARANCE_COUNT, 8)
        self.assertEqual(sum(1 for e in entries if "between" in e and e["constraint"] == "creepage"), 4 + KEPT_SAME_PART_COUNT + 4 + len(GATE_RESISTOR_REFS))
        for entry in entries:
            self.assertTrue(entry["reason"].strip() and entry["bounded_by"].strip(), entry.get("between") or entry.get("connector") or entry.get("nets_a"))
            if "between" in entry:
                self.assertEqual(len({pad.split(".")[0] for pad in entry["between"]}), 1, entry["between"])
        creepage_between = [e for e in entries if "between" in e and e["constraint"] == "creepage"]
        self.assertEqual([e["between"][0].split(".")[0] for e in creepage_between[-4:]], ["U701", "U701", "U711", "U711"])
        for entry in creepage_between[-4:]:
            self.assertEqual((entry["constraint"], entry["accepted_mm"]), ("creepage", 1.54))
        _, problems = reading()
        assert_reads_clean(self, problems)
        earlier = [(e["pair"], e["constraint"], tuple(e.get("between") or ()), e.get("connector"), e["accepted_mm"]) for e in entries[:ORIGINAL_ENTRIES]]
        expected = ([("mains_to_mains", "creepage", pads, None, 2.0) for pads in (
            ("T701.2", "T701.1"), ("T701.2", "T701.3"), ("T711.2", "T711.1"), ("T711.2", "T711.3"))]
                    + [("same_connector_pins", "hole_to_hole", (), connector, round(2.0 - SAME_CONNECTOR_DRILLS[connector][0], 2)) for connector in ("J630", "J635", "J791", "J821", "J861")])
        self.assertEqual(earlier, expected)
        # the count can fail: an entry dropped or added is a different record from the one the reader signs
        self.assertNotEqual(len(entries[:-1]), EARLIER_EXCEPTIONS)
        self.assertNotEqual(len(entries + [entries[-1]]), EARLIER_EXCEPTIONS)
        self.assertNotEqual(len([e for e in entries if not (e.get("constraint") == "clearance" and "between" in e)]), EARLIER_EXCEPTIONS)

    def test_each_gate_resistor_has_one_signed_creepage_entry_and_one_clearance_entry_at_1_8_mm_bounded_by_the_interlock_relay(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The earlier solution's per-resistor entries at 1.8 mm (SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C5) are superseded: the pump gate strings are two 2512 resistors and a fuse per pump, 4.7 mm between pads, so the check reports no shortfall for them and fails an entry nothing uses.
        # The test keeps its name; it now asserts the removal, and that none of the removed entries is among the 37 the record holds.
        _, data = committed()
        assert_signed(self, data)
        entries = data["accepted_exceptions"]
        for ref in REMOVED_GATE_RESISTOR_REFS:
            with self.subTest(ref=ref):
                self.assertEqual([e for e in entries if any(pad.startswith(ref + ".") for pad in e.get("between", ()))], [])
        # the R704 pad 2 against PUMP_C_MT2 entry (2.05 mm) is gone with them, 
        self.assertEqual([e for e in entries if any("PUMP_C_MT2" in item for item in e.get("between", ()))], [])
        self.assertEqual(len(entries), EXCEPTION_COUNT)
        self.assertEqual(len(entries), 37)
        # the removal is stated in the header and says it excuses nothing and relaxes nothing
        header = comment_text()
        sentence = next(s for s in header.split(". ") if "removed nine entries that no pair on the board uses any more" in s)
        self.assertIn("R704, R705, R714 and R715", sentence)
        self.assertIn("The removal excuses nothing and relaxes nothing", header)
        _, problems = reading()
        assert_reads_clean(self, problems)
        # the check is real: the same reader refuses a gate-resistor entry put back without its ground or bound
        restored = dict(entries[-1], between=["R704.1", "R704.2"], accepted_mm=1.8)
        for key in ("reason", "bounded_by"):
            broken = dict(restored)
            del broken[key]
            _, found = reading(dict(data, accepted_exceptions=entries + [broken]))
            self.assertTrue(any(key in p.message for p in found), key)

    def test_the_single_fault_table_has_a_bounded_row_for_each_net_pair_entry(self):
        # SOL-SEPARATION-BASIS-RECORD-STANDS-SIGNED-ON-THE-FINISHED-LAYOUTS-EXCEPTION-SET.C3: The committed record holds exactly seven net-pair entries, numbers 1, 2, 3, 5, 8, 10 and 11 of the eleven drafted, with the constraint, nets_a, nets_b, working_voltage_v and accepted_mm of those entries (the 10 V entries 1 and 10 at 0.4 mm creepage and 2 and 11 at 0.2 mm clearance), none of entries 4, 6, 7 and 9, each accepted_mm the record's band figure for its working voltage, no entry reducing a pair that can reach the supply voltage or a held pair, and its single-fault table holding a row for each of those seven numbers and for no other. The check's own reader reads the entries with no problem. Out of scope is any entry of another form.
        lines = [line for line in record_text().splitlines() if re.match(r"^\s*#\s+\d+ \| fault:", line)]
        rows = [FAULT_ROW.match(line) for line in lines]
        self.assertTrue(all(rows), "every table line has the five items in order")
        self.assertEqual(sorted({int(row.group(1)) for row in rows}), list(KEPT_NET_PAIRS))
        for row in rows:
            number, fault, volts, current, limit, arithmetic = row.groups()
            with self.subTest(number=number, fault=fault):
                self.assertGreater(float(volts), 0)
                self.assertLessEqual(float(volts), 253)
                self.assertGreater(float(current), 0)
                self.assertLess(float(current), 0.01)
                for part in (fault, limit, arithmetic):
                    self.assertTrue(part.strip())
                self.assertRegex(arithmetic, r"\d")
        by_number = {}
        for row in rows:
            by_number.setdefault(int(row.group(1)), []).append(row)
        # the current of each row is recomputed from the schematic's part values
        for number, ohms in ((1, 900000), (2, 900000), (3, 1000000), (5, 59000), (8, 600750), (10, 118000), (11, 118000)):
            self.assertAlmostEqual(float(by_number[number][0].group(4)), 253 / ohms, delta=0.006 * 253 / ohms, msg=number)
        for number in (10, 11):
            faults = " ".join(r.group(2) for r in by_number[number])
            self.assertIn("gate junction open while the opto-triac is off", faults)
            self.assertIn("U602 LED open", faults)
        for number in (3, 5, 8):
            self.assertIn("shorted", by_number[number][0].group(2))
        # the table's numbers are those of the eleven drafted entries; rows 4, 6, 7 and 9 went with their entries
        # the check can fail: a missing number, a row lacking an item, and a number beyond eleven are all found
        without_eight = [line for line in lines if not re.match(r"^\s*#\s+8 \|", line)]
        self.assertNotEqual(sorted({int(FAULT_ROW.match(line).group(1)) for line in without_eight}), list(KEPT_NET_PAIRS))
        self.assertIsNone(FAULT_ROW.match(lines[0].replace(" | limit:", " | lim:")))
        self.assertIsNone(FAULT_ROW.match(lines[0].replace(" | current_a:", " | amps:")))
        self.assertEqual(int(FAULT_ROW.match(lines[0].replace("#   1 |", "#   12 |")).group(1)), 12)



def entries_lacking_ground_or_bound(entries):
    """The entries whose reason (ground) or bounded_by (the element bounding the fault) is not a non-empty string."""
    return [i for i, entry in enumerate(entries)
            if not all(isinstance(entry.get(key), str) and entry[key].strip() for key in ("reason", "bounded_by"))]


class EveryEntryStatesItsGroundAndBound(unittest.TestCase):
    def test_every_entry_of_the_committed_record_states_a_ground_and_a_bounding_element(self):
        # SOL-MAIN-BOARD-EXCEPTIONS-COVER-EVERY-REPORTED-SHORTFALL-PAIR.C1: A run of the pre-order check on the finished main board lists no mains-to-mains shortfall pair that no draft entry of the separation basis record covers, and each pair added to the record has a draft entry stating its ground and the element bounding the fault. Out of scope is signing any entry.
        _, data = committed()
        entries = data["accepted_exceptions"]
        self.assertTrue(entries)
        self.assertEqual(entries_lacking_ground_or_bound(entries), [])
        good = dict(entries[0])
        for key in ("reason", "bounded_by"):
            for bad in ("", "   \n", 7, None):
                self.assertEqual(entries_lacking_ground_or_bound([good, dict(good, **{key: bad})]), [1], (key, bad))
            self.assertEqual(entries_lacking_ground_or_bound([{k: v for k, v in good.items() if k != key}]), [0], key)
        self.assertEqual(entries_lacking_ground_or_bound(entries[:3] + [dict(good, reason="")]), [3])


def laminate_condition(text):
    """Condition 3 of the header's numbered block of six, whitespace-normalised."""
    start = text.index("The credit of pollution degree 2 on a board its enclosure protects rests on six conditions")
    block = text[start:text.index("The tables are those of IEC 60664-1")]
    items = re.split(r"\s(?=[1-6]\. [A-Z][a-z]+:)", block)[1:]
    return items, items[2]


def assert_laminate_needs_no_index(case, text):
    """The header states that no comparative tracking index is a precondition at pollution degree 2 and limits the index of 175."""
    _, laminate = laminate_condition(text)
    for phrase in ("the creepage figures use the material group III column at pollution degree 2",
                   "covers groups IIIa and IIIb alike", "a CTI is not a precondition at pollution degree 2",
                   "a laminate under 175 changes none of the figures"):
        case.assertIn(phrase, laminate, phrase)
    case.assertNotIn("required by the main board's fabrication notes", laminate)
    for phrase in ("is needed only for the pollution degree 3 fallback of condition 5 or the printed-wiring column",
                   "The printed-wiring column, which excludes IIIb, is not used",
                   "as the preferred laminate, as margin and not as a precondition"):
        case.assertIn(phrase, laminate, phrase)


class LaminateConditionAtPollutionDegree2(unittest.TestCase):
    """The header's laminate condition: no index is a precondition at pollution degree 2."""

    def test_the_header_states_that_no_comparative_tracking_index_is_a_precondition_at_pollution_degree_2(self):
        # SOL-SEPARATION-BASIS-LAMINATE-CONDITION-NEEDS-NO-INDEX-AT-POLLUTION-DEGREE-2.C1: The header comment of the committed record states, in its third condition, that the creepage figures use the material group III column at pollution degree 2, which covers groups IIIa and IIIb alike, and that a comparative tracking index is not a precondition at pollution degree 2 because a laminate index under 175 changes none of the figures. The test fails on a header whose condition 3 states an index of at least 175 as required of the laminate without limiting it to the fallback and the printed-wiring column.
        assert_laminate_needs_no_index(self, comment_text())

    def test_the_header_limits_the_index_of_175_to_the_fallback_and_the_printed_wiring_column_and_states_the_margin(self):
        # SOL-SEPARATION-BASIS-LAMINATE-CONDITION-NEEDS-NO-INDEX-AT-POLLUTION-DEGREE-2.C2: The header's third condition states that a comparative tracking index of at least 175 (material group IIIa) is needed only for the pollution degree 3 fallback named in the bring-up condition or for the printed-wiring column, which the record does not use, and that the main board's fabrication notes prefer families printing 175 or more as margin and not as a precondition. The test fails if either limit or the margin statement is absent.
        assert_laminate_needs_no_index(self, comment_text())
        _, laminate = laminate_condition(comment_text())
        self.assertIn("A comparative tracking index (CTI) of at least 175 (material group IIIa) is needed only", laminate)
        self.assertIn("families that print 175 or more", laminate)

    def test_a_header_that_loses_either_statement_fails(self):
        # SOL-SEPARATION-BASIS-LAMINATE-CONDITION-NEEDS-NO-INDEX-AT-POLLUTION-DEGREE-2.C1: The header comment of the committed record states, in its third condition, that the creepage figures use the material group III column at pollution degree 2, which covers groups IIIa and IIIb alike, and that a comparative tracking index is not a precondition at pollution degree 2 because a laminate index under 175 changes none of the figures. The test fails on a header whose condition 3 states an index of at least 175 as required of the laminate without limiting it to the fallback and the printed-wiring column.
        # SOL-SEPARATION-BASIS-LAMINATE-CONDITION-NEEDS-NO-INDEX-AT-POLLUTION-DEGREE-2.C2: The header's third condition states that a comparative tracking index of at least 175 (material group IIIa) is needed only for the pollution degree 3 fallback named in the bring-up condition or for the printed-wiring column, which the record does not use, and that the main board's fabrication notes prefer families printing 175 or more as margin and not as a precondition. The test fails if either limit or the margin statement is absent.
        original = comment_text()
        for old, new in (("so a CTI is not a precondition at pollution degree 2: ", "so a CTI of at least 175 is required: "),
                         ("is needed only for the pollution degree 3 fallback of condition 5 or the printed-wiring column", "is needed of the laminate"),
                         ("as the preferred laminate, as margin and not as a precondition", "as the required laminate"),
                         ("The printed-wiring column, which excludes IIIb, is not used. ", "")):
            self.assertIn(old, original, old)
            with self.assertRaises(AssertionError, msg=old):
                assert_laminate_needs_no_index(self, original.replace(old, new))

    def test_the_header_still_holds_six_conditions_and_the_record_stays_signed_on_2026_11_28_and_reads_clean(self):
        # SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C3: Each board change is made through Konnect and the board's check passes on it.
        # The counts the earlier solutions' criteria below state (42 and 47 entries, twelve clearance entries, six same-part entries, five item-pair entries) are superseded: the record holds 37 entries since 2026-12-03 (33 and 4 item-pair entries, eight same-part clearance entries, five same-part creepage entries), the old 1206 gate-resistor and R606 entries removed.
        # SOL-SEPARATION-BASIS-LAMINATE-CONDITION-NEEDS-NO-INDEX-AT-POLLUTION-DEGREE-2.C3: After the change the header holds the numbered block of six conditions in the order the sealed solution's third criterion gives, the figures of the record are unchanged and its signature state is the owner's re-signing of 2026-11-28 (the record's accepted_on reads 2026-11-28 and the 42 earlier entries 2026-11-18), and the check's reader finds no problem the change introduced.
        items, _ = laminate_condition(comment_text())
        self.assertEqual([item[3:item.index(":")] for item in items], ["Enclosure", "Degree", "Laminate", "Slots", "Humidity", "Signature"])
        _, data = committed()
        self.assertEqual(str(data["accepted_on"]), RECORD_DAY)
        earlier = [entry for entry in data["accepted_exceptions"] if str(entry["accepted_on"]) == "2026-11-18"]
        self.assertEqual(len(earlier), EARLIER_EXCEPTIONS - len(SHERLOCK_HEADERS))
        self.assertEqual(data["mains_to_low_voltage"]["creepage_mm"], 10.0)
        _, problems = reading()
        assert_reads_clean(self, problems)


if __name__ == "__main__":
    unittest.main()
