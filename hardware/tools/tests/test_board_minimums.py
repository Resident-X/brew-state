#!/usr/bin/env python3
"""The pre-order check's manufacturer limits record and board-minimums rule, driven on synthetic designs with no KiCad involved.

What is under test is everything the rule decides for itself: how the manufacturer
limits record is found, read and refused, which process a layout falls in, and
which of the board's minimums (the board setup's, each net class's, each custom
rule's) are looser than the limit of that process. Each of these can be wrong
while the check still reports a pass, which is the failure worth a test. The
check run against KiCad, the tracked designs and the seeded-fault proof are in
the test_board_check_kicad_*.py files.
"""

from __future__ import annotations

import copy
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import board_fixtures  # noqa: E402
import sexpr  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
DESIGN = board_check.Design("hw/machine/board/board.kicad_pro")
RECORD = "hw/machine/manufacturer-limits.yaml"
TODAY = datetime.date(2026, 10, 12)

CITATION = {"section": "Tracks and spacing", "limit": "Minimum track width and spacing",
            "condition": "1- and 2-layer boards, 1 oz finished copper"}


UNIT_READS = {
    "paths": [
        "docs/board-manufacturer-jlcpcb.md",
        "hardware/README.md",
        "hardware/**/manufacturer-limits.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/board-rules.yaml",
        "hardware/sunbeam-em7000/main-board/board-rules.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pcb",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pro",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pro",
    ],
    "tools": [
        "python",
    ],
}


def figure(mm, **edits) -> dict:
    return {"mm": mm, "citation": dict(CITATION, **edits)}


TWO_LAYERS = {"copper_layers": 2, "outer_copper_oz": 1,
              "limits": {"min_track_width": figure(0.1), "min_clearance": figure(0.1),
                         "min_through_hole_diameter": figure(0.2)}}
FOUR_LAYERS = {"copper_layers": 4, "outer_copper_oz": 1,
               "limits": {"min_track_width": figure(0.09), "min_clearance": figure(0.09)}}
COMPLETE = {"read_on": datetime.date(2026, 10, 1), "source": "none -- a synthetic reading", "max_age_days": 30,
            "processes": [TWO_LAYERS, FOUR_LAYERS], "synthetic": True}


def changed(**edits) -> dict:
    """The complete record with the top-level keys given replaced, a key set to Ellipsis removed."""
    record = copy.deepcopy(COMPLETE)
    for key, value in edits.items():
        if value is Ellipsis:
            del record[key]
        else:
            record[key] = value
    return record


def with_process(index: int = 0, **edits) -> dict:
    """The complete record with the keys of one process replaced, a key set to Ellipsis removed."""
    record = copy.deepcopy(COMPLETE)
    for key, value in edits.items():
        if value is Ellipsis:
            del record["processes"][index][key]
        else:
            record["processes"][index][key] = value
    return record


def with_limits(limits) -> dict:
    return with_process(limits=limits)


class Tree(unittest.TestCase):
    """A synthetic repository holding one design under hw/machine/board/ and the records it is held to."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = self.scratch.name
        self.yaml = board_check.require_yaml()

    def write(self, path: str, text: str) -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    def repository(self, tracked=True):
        files = [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                 for d, _, names in os.walk(self.root) for n in names] if tracked else []
        return board_check.Repository(self.root, files)

    def load(self, record, path: str = RECORD, manufacturable: bool = False, tracked: bool = True,
             today: datetime.date = TODAY, aged=None):
        """The limits and violations the reader gives for `record`, a mapping or the text of the file, written at `path`."""
        if record is not None:
            self.write(path, record if isinstance(record, str) else self.yaml.safe_dump(record, sort_keys=False))
        return board_check.load_manufacturer_limits(self.yaml, self.root, self.repository(tracked), DESIGN, today,
                                                    not manufacturable, aged)

    def problems(self, record, **more):
        return self.load(record, **more)[1]

    def assertFails(self, record, where: str, words: str, **more):
        problems = self.problems(record, **more)
        self.assertTrue([v for v in problems if v.location.endswith(where) and words in v.message],
                        [(v.location, v.message) for v in problems])
        self.assertEqual({v.rule for v in problems}, {"manufacturer_limits_record"})
        return problems


class TheManufacturerLimitsRecordIsRead(Tree):
    def test_a_complete_synthetic_record_is_accepted_for_a_design_not_for_manufacture_and_its_processes_returned(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C3: The board-minimums rule and the lifecycle rule are added to the existing pre-order check as further rules, run by the same one task-runner command, each reading only the design's files and the records the design is held to. This leaf extends the check's record reader to accept the manufacturer limits record, the board rules record's fabrication mapping and the required lifecycle mapping on every catalogue entry, and the reader still fails a key the decisions do not define. Out of scope: a second tool, a parallel reader, any read of firmware source, and applying the rules to a real board's own records, which is that board's design task.
        limits, problems = self.load(COMPLETE)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(limits.processes), [(2, 1.0), (4, 1.0)])
        self.assertEqual(limits.processes[(2, 1.0)]["min_track_width"], (0.1, CITATION))
        self.assertEqual(set(limits.processes[(4, 1.0)]), {"min_track_width", "min_clearance"})
        self.assertEqual(limits.record, RECORD)

    def test_a_design_whose_folders_hold_no_record_fails_naming_where_one_belongs(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C4: A failure of any rule in this leaf is reported with the rule's name, the design, and the offending item (net, pin, part reference, record key or figure) in terms a builder can act on, in the same report as the existing checks. Out of scope: the wording of passing output and the report of rules outside this leaf.
        limits, problems = self.load(None)
        self.assertIsNone(limits)
        self.assertEqual([(v.design, v.rule, v.location) for v in problems],
                         [("hw/machine/board/board.kicad_pro", "manufacturer_limits_record",
                           "hw/machine/board/manufacturer-limits.yaml")])
        self.assertIn("no manufacturer-limits.yaml in the design's folder or any folder above it", problems[0].message)

    def test_the_record_in_the_nearest_folder_at_or_above_the_design_is_the_one_read(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.write(RECORD, self.yaml.safe_dump(COMPLETE, sort_keys=False))
        near = with_limits({"min_track_width": figure(0.5)})
        limits, problems = self.load(near, path="hw/machine/board/manufacturer-limits.yaml")
        self.assertEqual(problems, [])
        self.assertEqual(limits.processes[(2, 1.0)], {"min_track_width": (0.5, CITATION)})
        self.assertEqual(limits.record, "hw/machine/board/manufacturer-limits.yaml")
        self.write("hw/manufacturer-limits.yaml", "not: a record\n")
        self.assertEqual(self.load(None)[0].record, "hw/machine/board/manufacturer-limits.yaml")

    def test_a_record_the_repository_does_not_track_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        problems = self.problems(COMPLETE, tracked=False)
        self.assertEqual([v.rule for v in problems], ["manufacturer_limits_record"])
        self.assertIn("not tracked", problems[0].message)

    def test_a_synthetic_record_applied_to_an_orderable_board_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        problems = self.assertFails(COMPLETE, "manufacturer-limits.yaml synthetic", "marked synthetic", manufacturable=True)
        self.assertIn("a proof record cannot let it pass", problems[0].message)
        self.assertEqual(self.problems(changed(synthetic=False), manufacturable=True), [])
        self.assertEqual(self.problems(changed(synthetic=...), manufacturable=True), [])
        self.assertFails(changed(synthetic="yes"), "manufacturer-limits.yaml synthetic", "where it is true on a manufacturer limits record")

    def test_a_record_read_longer_ago_than_its_max_age_days_fails_and_one_at_the_limit_passes(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        aged = []
        self.assertEqual(self.problems(COMPLETE, today=datetime.date(2026, 10, 31), aged=aged), [], "30 days old, the limit")
        self.assertEqual(aged, [], "at the limit it is not reported")
        limits, problems = self.load(COMPLETE, today=datetime.date(2026, 11, 1), aged=aged)
        self.assertEqual(problems, [], "the record's age alone does not fail it")
        self.assertEqual(len(aged), 1, aged)
        self.assertTrue(aged[0].startswith(f"AGED | {DESIGN.project} | manufacturer_limits_record | {RECORD} read_on | "
                                           "read on 2026-10-01, 31 days before today (2026-11-01), past the 30 days it allows itself"),
                        aged[0])
        self.assertIsNotNone(limits, "an aged record is still read, so the minimums are judged against it")
        self.assertEqual(sorted(limits.processes), [(2, 1.0), (4, 1.0)])

    def test_a_record_dated_later_than_today_fails_so_it_cannot_stay_fresh_for_ever(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        problems = self.problems(changed(read_on=datetime.date(2026, 10, 13)))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("is dated 2026-10-13, later than today (2026-10-12)", problems[0].message)

    def test_a_record_missing_a_key_fails_naming_it(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for key in ("read_on", "source", "max_age_days", "processes"):
            with self.subTest(missing=key):
                self.assertFails(changed(**{key: ...}), f"manufacturer-limits.yaml {key}", f"lacks {key}")

    def test_a_date_an_age_or_a_source_that_is_not_usable_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for bad in ("01/10/2026", "2026-02-30", "soon", 20261001, None):
            with self.subTest(read_on=bad):
                self.assertFails(changed(read_on=bad), "read_on", "is not a valid calendar date written as YYYY-MM-DD")
        for bad in (0, -3, 1.5, "30", True, None):
            with self.subTest(max_age_days=bad):
                self.assertFails(changed(max_age_days=bad), "max_age_days", "where it is a whole number of days above zero")
        for bad in ("", "  ", 4, None):
            with self.subTest(source=bad):
                self.assertFails(changed(source=bad), "manufacturer-limits.yaml source", "non-empty string")

    def test_processes_must_be_a_non_empty_list_of_mappings_each_with_all_three_keys(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertFails(changed(processes=[]), "processes", "lists no processes")
        self.assertFails(changed(processes="two layers"), "processes", "is not a list of processes")
        self.assertFails(changed(processes=["two layers"]), "processes[0]", "not a mapping of the keys")
        for key in ("copper_layers", "outer_copper_oz", "limits"):
            with self.subTest(missing=key):
                self.assertFails(with_process(**{key: ...}), f"processes[0].{key}", f"lacks {key}")

    def test_the_copper_layers_and_weight_of_a_process_must_be_usable_numbers(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for layers in (0, -2, 2.5, "2", True, None):
            with self.subTest(copper_layers=layers):
                self.assertFails(with_process(copper_layers=layers), "processes[0].copper_layers", "where it is a whole number from 1 to 64")
        for weight in (0, -1, "1", "1 oz", True, None, float("nan")):
            with self.subTest(outer_copper_oz=weight):
                self.assertFails(with_process(outer_copper_oz=weight), "processes[0].outer_copper_oz", "not a positive number of ounces")

    def test_a_process_stated_twice_fails_but_the_same_layers_at_another_weight_does_not(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        twin = changed(processes=[TWO_LAYERS, dict(TWO_LAYERS, outer_copper_oz=1.0)])
        self.assertFails(twin, "processes", "lists the process '2 copper layers at 1 oz' more than once")
        heavier = changed(processes=[TWO_LAYERS, dict(TWO_LAYERS, outer_copper_oz=2)])
        limits, problems = self.load(heavier)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(limits.processes), [(2, 1.0), (2, 2.0)])

    def test_the_limits_of_a_process_must_be_a_non_empty_mapping_of_named_minimums(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertFails(with_limits({}), "processes[0].limits", "lists no limit")
        self.assertFails(with_limits(["min_track_width"]), "processes[0].limits", "is not a mapping from the name of a board-setup minimum")
        for name in ("track_width", "MIN_TRACK_WIDTH", "min track width", "max_error", 3):
            with self.subTest(name=name):
                self.assertFails(with_limits({name: figure(0.1)}), f"processes[0].limits.{name}", "not the name of a board-setup minimum as KiCad names it")

    def test_each_limit_needs_a_positive_figure_in_millimetres_and_a_citation_naming_its_entry(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for key in ("mm", "citation"):
            gone = {k: v for k, v in figure(0.1).items() if k != key}
            self.assertFails(with_limits({"min_track_width": gone}), f"limits.min_track_width.{key}", f"lacks {key}")
        for mm in (0, -0.1, "0.1", "0.1mm", True, None, float("inf")):
            with self.subTest(mm=mm):
                self.assertFails(with_limits({"min_track_width": figure(mm)}), "limits.min_track_width.mm", "not a positive number of millimetres")
        for part in ("section", "limit", "condition"):
            gone = dict(figure(0.1)["citation"])
            del gone[part]
            self.assertFails(with_limits({"min_track_width": {"mm": 0.1, "citation": gone}}),
                             f"limits.min_track_width.citation.{part}", f"lacks {part}")
            for blank in ("", "  ", 3, None):
                with self.subTest(part=part, blank=blank):
                    self.assertFails(with_limits({"min_track_width": figure(0.1, **{part: blank})}),
                                     f"limits.min_track_width.citation.{part}", "non-empty string")
        self.assertFails(with_limits({"min_track_width": {"mm": 0.1, "citation": "Tracks and spacing"}}),
                         "limits.min_track_width.citation", "not a mapping of the keys section, limit, condition")

    def test_a_key_the_decisions_do_not_define_fails_at_every_depth_naming_it(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C3: The board-minimums rule and the lifecycle rule are added to the existing pre-order check as further rules, run by the same one task-runner command, each reading only the design's files and the records the design is held to. This leaf extends the check's record reader to accept the manufacturer limits record, the board rules record's fabrication mapping and the required lifecycle mapping on every catalogue entry, and the reader still fails a key the decisions do not define. Out of scope: a second tool, a parallel reader, any read of firmware source, and applying the rules to a real board's own records, which is that board's design task.
        cases = [
            (dict(COMPLETE, max_age=30), "manufacturer-limits.yaml max_age", "holds the key 'max_age'"),
            (with_process(outer_copper_ounces=1), "processes[0].outer_copper_ounces", "holds the key 'outer_copper_ounces'"),
            (with_limits({"min_track_width": {"mm": 0.1, "citation": CITATION, "source": "x"}}), "limits.min_track_width.source", "holds the key 'source'"),
            (with_limits({"min_track_width": figure(0.1, page="3")}), "min_track_width.citation.page", "holds the key 'page'"),
        ]
        for record, where, words in cases:
            with self.subTest(where=where):
                self.assertFails(record, where, words)

    def test_a_key_given_twice_or_a_merge_key_fails_because_the_shared_reader_refuses_both(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C3: The board-minimums rule and the lifecycle rule are added to the existing pre-order check as further rules, run by the same one task-runner command, each reading only the design's files and the records the design is held to. This leaf extends the check's record reader to accept the manufacturer limits record, the board rules record's fabrication mapping and the required lifecycle mapping on every catalogue entry, and the reader still fails a key the decisions do not define. Out of scope: a second tool, a parallel reader, any read of firmware source, and applying the rules to a real board's own records, which is that board's design task.
        self.assertIn("more than once", self.problems("read_on: 2026-10-01\nread_on: 2026-10-02\n")[0].message)
        self.assertIn("merge key", self.problems("base: &b {x: 1}\nsource: a\n<<: *b\n")[0].message)
        problems = self.problems("- not a mapping\n")
        self.assertEqual([v.rule for v in problems], ["manufacturer_limits_record"])
        self.assertIn("not a mapping", problems[0].message)

    def test_a_record_not_in_its_form_returns_no_limits_so_no_minimum_is_judged_against_it(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertIsNone(self.load(with_limits({"min_track_width": figure(-1)}))[0])


# --- The rule ---------------------------------------------------------------------------------------------

FOUR_COPPER = board_fixtures.LAYER_TABLE + ['(4 "In1.Cu" signal)', '(6 "In2.Cu" signal)']


def tree_of(layers=None) -> list:
    return sexpr.parse_one(board_fixtures.layout([], layers=layers))


def limits_of(**processes) -> board_check.Limits:
    """Limits for the processes given as name=(copper layers, weight, {limit: mm}), each limit cited as CITATION."""
    return board_check.Limits({(layers, float(weight)): {name: (mm, dict(CITATION)) for name, mm in held.items()}
                               for layers, weight, held in processes.values()}, RECORD)


STANDARD = {"two": (2, 1, {"min_track_width": 0.1, "min_clearance": 0.1, "min_through_hole_diameter": 0.2})}


def project_of(rules=None, classes=()) -> dict:
    return {"board": {"design_settings": {"rules": {"min_track_width": 0.1, "min_clearance": 0.1, "min_through_hole_diameter": 0.2}
                                          if rules is None else rules}},
            "net_settings": {"classes": list(classes)}}


def rules_of(text: str) -> list:
    return board_check.rule_forms("(version 1)\n" + text)


def minimums(project=None, rules=None, limits=None, tree=None, weight=1):
    return board_check.board_minimums(DESIGN, project if project is not None else project_of(), rules,
                                      tree if tree is not None else tree_of(), limits or limits_of(**STANDARD), weight)


TOOLING_SECTION = "Tooling holes for Economic assembly"


def tooling_figure(key: str, value, limit: str) -> dict:
    return {key: value, "citation": {"section": TOOLING_SECTION, "limit": limit, "condition": "Boards under Economic assembly"}}


TOOLING = {"read_on": datetime.date(2026, 10, 5), "source": "https://example.invalid/tooling",
           "diameter_mm": tooling_figure("mm", 1.152, "Tooling hole diameter"),
           "mask_expansion_mm": tooling_figure("mm", 0.148, "Tooling hole solder-mask expansion"),
           "min_count": tooling_figure("count", 2, "Tooling holes per board, fewest"),
           "max_count": tooling_figure("count", 3, "Tooling holes per board, most")}


def with_tooling(**edits) -> dict:
    """The complete record carrying the tooling-hole mapping with the keys given replaced, a key set to Ellipsis removed."""
    mapping = copy.deepcopy(TOOLING)
    for key, value in edits.items():
        if value is Ellipsis:
            del mapping[key]
        else:
            mapping[key] = value
    return changed(assembly_tooling_holes=mapping)


class TheToolingHoleFiguresAreRead(Tree):
    def test_a_record_may_leave_the_mapping_out_and_one_with_every_figure_is_read_into_the_limits(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        limits, problems = self.load(COMPLETE)
        self.assertEqual((problems, limits.tooling), ([], None))
        limits, problems = self.load(with_tooling())
        self.assertEqual(problems, [])
        self.assertEqual(limits.tooling, board_check.ToolingFigures(datetime.date(2026, 10, 5), "https://example.invalid/tooling",
                                                                    1.152, 0.148, 2, 3, RECORD))

    def test_a_mapping_lacking_a_key_or_holding_a_misspelt_one_fails_naming_it(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        for key in board_check.TOOLING_LIMIT_KEYS:
            with self.subTest(missing=key):
                self.assertFails(with_tooling(**{key: ...}), f"assembly_tooling_holes.{key}", f"lacks {key}")
        self.assertFails(with_tooling(diameter=1.152), "assembly_tooling_holes.diameter", "holds the key 'diameter'")
        for value in ("none", [1.152], True):
            with self.subTest(value=value):
                self.assertFails(changed(assembly_tooling_holes=value), "manufacturer-limits.yaml assembly_tooling_holes", "not a mapping")

    def test_a_figure_that_is_not_positive_or_a_count_that_is_not_whole_fails_and_so_does_one_with_no_citation(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        for key, limit in (("diameter_mm", "Tooling hole diameter"), ("mask_expansion_mm", "Tooling hole solder-mask expansion")):
            for bad in (0, -1, "1.152", True, None):
                with self.subTest(key=key, mm=bad):
                    self.assertFails(with_tooling(**{key: tooling_figure("mm", bad, limit)}), f"assembly_tooling_holes.{key}.mm",
                                     "not a positive number of millimetres")
        for key, limit in (("min_count", "Tooling holes per board, fewest"), ("max_count", "Tooling holes per board, most")):
            for bad in (0, 2.5, "2", True, None, 65):
                with self.subTest(key=key, count=bad):
                    self.assertFails(with_tooling(**{key: tooling_figure("count", bad, limit)}), f"assembly_tooling_holes.{key}.count",
                                     "where it is a whole number from 1 to 64")
        self.assertFails(with_tooling(diameter_mm={"mm": 1.152}), "assembly_tooling_holes.diameter_mm.citation", "lacks citation")
        self.assertFails(with_tooling(diameter_mm=tooling_figure("count", 1, "x")), "assembly_tooling_holes.diameter_mm.count",
                         "holds the key 'count'")
        figure_ = tooling_figure("mm", 1.152, "Tooling hole diameter")
        figure_["citation"]["limit"] = " "
        self.assertFails(with_tooling(diameter_mm=figure_), "assembly_tooling_holes.diameter_mm.citation.limit", "non-empty string")

    def test_a_blank_source_or_a_bad_date_fails_and_the_fewest_may_not_exceed_the_most(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertFails(with_tooling(source=" "), "assembly_tooling_holes.source", "non-empty string")
        for bad in ("2026-02-30", "soon", 20261005, None):
            with self.subTest(read_on=bad):
                self.assertFails(with_tooling(read_on=bad), "assembly_tooling_holes.read_on", "not a valid calendar date")
        self.assertFails(with_tooling(min_count=tooling_figure("count", 4, "Tooling holes per board, fewest")),
                         "assembly_tooling_holes.min_count", "above max_count")
        self.assertEqual(self.problems(with_tooling(min_count=tooling_figure("count", 3, "Tooling holes per board, fewest"))), [])

    def test_a_mapping_not_in_its_form_returns_no_limits_so_no_minimum_is_judged_against_it(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        limits, problems = self.load(with_tooling(diameter_mm=tooling_figure("mm", 0, "Tooling hole diameter")))
        self.assertIsNone(limits)
        self.assertTrue(problems)

    def test_the_mappings_date_is_aged_by_the_records_own_max_age_days_whatever_the_records_own_date(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C1: Over a synthetic design whose catalogue extract, lifecycle readings and manufacturer limits record are each read longer ago than their own limit and are otherwise sound, the pre-order check exits as it does for a fresh design, with the same DESIGN and RESULT lines, and prints in its text report, its only report, an AGED line for each aged record naming the rule, the record, the date it was read, its age in days and its limit: one for the extract, one for the manufacturer limits record, and one for each distinct lifecycle read date past the limit naming the catalogue numbers read on it. A record at exactly its limit gives no AGED line. A reading dated later than the day of the check, a malformed record, a part the extract does not list, a part with no stock and a lifecycle status of end of life each still fail the same design. Out of scope: the figures the records hold and reading the catalogue again.
        self.assertEqual(self.problems(with_tooling(read_on=datetime.date(2026, 9, 12))), [], "30 days before today, the limit")
        aged = []
        limits, problems = self.load(with_tooling(read_on=datetime.date(2026, 9, 11)), aged=aged)
        self.assertEqual(problems, [], "a stale tooling mapping is reported as AGED, not failed")
        self.assertEqual(len(aged), 1, aged)
        self.assertIn(f"{RECORD} assembly_tooling_holes.read_on", aged[0])
        self.assertIn("2026-09-11", aged[0])
        self.assertIn("31 days", aged[0])
        self.assertIn("30 days", aged[0])
        self.assertIsNotNone(limits, "a stale mapping is still read, so the holes are judged beside the report")
        self.assertEqual(limits.tooling.read_on, datetime.date(2026, 9, 11))
        aged_at_limit = []
        self.load(with_tooling(read_on=datetime.date(2026, 9, 12)), aged=aged_at_limit)
        self.assertEqual(aged_at_limit, [], "a mapping at exactly its limit gives no AGED line")

    def test_a_mapping_dated_later_than_today_fails_so_it_cannot_stay_fresh_for_ever(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        problems = self.problems(with_tooling(read_on=datetime.date(2026, 10, 13)))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("the tooling-hole figures are dated 2026-10-13, later than today (2026-10-12)", problems[0].message)


class TheBoardIsHeldToTheLimitsOfItsProcess(unittest.TestCase):
    def test_a_board_at_or_above_every_limit_passes_and_a_figure_exactly_at_a_limit_is_not_looser(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertEqual(minimums(), [])
        self.assertEqual(minimums(project_of({"min_track_width": 0.1 + 1e-12, "min_clearance": 0.3, "min_through_hole_diameter": 0.2})), [])
        self.assertEqual(minimums(project_of({"min_track_width": 0.1 - 1e-12, "min_clearance": 0.1, "min_through_hole_diameter": 0.2})), [],
                         "float rounding below a limit is not looser")

    def test_a_board_setup_minimum_looser_than_its_limit_fails_naming_the_key_the_figure_and_the_limit_cited(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C4: A failure of any rule in this leaf is reported with the rule's name, the design, and the offending item (net, pin, part reference, record key or figure) in terms a builder can act on, in the same report as the existing checks. Out of scope: the wording of passing output and the report of rules outside this leaf.
        found = minimums(project_of({"min_track_width": 0.05, "min_clearance": 0.1, "min_through_hole_diameter": 0.2}))
        self.assertEqual(len(found), 1, found)
        self.assertEqual((found[0].design, found[0].rule),
                         ("hw/machine/board/board.kicad_pro", "board_minimums"))
        self.assertEqual(found[0].location, "hw/machine/board/board.kicad_pro board.design_settings.rules.min_track_width")
        for words in ("min_track_width is 0.05 mm", "looser than the manufacturer's", f"{RECORD} limits min_track_width, 0.1 mm for 2 copper layers at 1 oz",
                      "Tracks and spacing: Minimum track width and spacing, 1- and 2-layer boards, 1 oz finished copper"):
            self.assertIn(words, found[0].message)
        self.assertTrue(found[0].line().startswith("VIOLATION | hw/machine/board/board.kicad_pro | board_minimums | "))

    def test_every_limit_the_record_states_is_held_so_each_looser_minimum_is_found(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        found = minimums(project_of({"min_track_width": 0.01, "min_clearance": 0.01, "min_through_hole_diameter": 0.01}))
        self.assertEqual(sorted(v.location.rsplit(".", 1)[1] for v in found), ["min_clearance", "min_through_hole_diameter", "min_track_width"])

    def test_a_minimum_the_record_does_not_bound_is_not_judged_however_small_it_is(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        rules = {"min_track_width": 0.1, "min_clearance": 0.1, "min_through_hole_diameter": 0.2, "min_hole_to_hole": 0.0,
                 "min_via_diameter": 0.0, "min_silk_clearance": 0, "max_error": 0.005, "min_connection": 0}
        self.assertEqual(minimums(project_of(rules)), [])

    def test_a_minimum_the_record_bounds_and_the_project_file_does_not_state_fails_naming_the_key(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        found = minimums(project_of({"min_track_width": 0.1, "min_clearance": 0.1}))
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0].location, "hw/machine/board/board.kicad_pro board.design_settings.rules.min_through_hole_diameter")
        self.assertIn("states no min_through_hole_diameter", found[0].message)
        self.assertIn("KiCad would apply its own default, which no record reviews", found[0].message)
        self.assertEqual(len(minimums(project_of({}))), 3)
        self.assertEqual(len(minimums({"board": {}, "net_settings": {"classes": []}})), 3)
        self.assertEqual(len(minimums({})), 3)

    def test_a_board_setup_minimum_that_is_not_a_number_fails_since_it_cannot_be_held_to_the_limit(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for bad in ("0.2", True, [0.2], {"mm": 0.2}, float("nan")):
            with self.subTest(value=bad):
                found = minimums(project_of({"min_track_width": bad, "min_clearance": 0.1, "min_through_hole_diameter": 0.2}))
                self.assertEqual(len(found), 1, found)
                self.assertIn("is not a number of millimetres", found[0].message)

    def test_each_net_classs_clearance_and_track_width_is_held_to_the_matching_limit(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        classes = [{"name": "Default", "clearance": 0.2, "track_width": 0.25},
                   {"name": "Fine", "clearance": 0.08, "track_width": 0.2},
                   {"name": "Thin", "clearance": 0.3, "track_width": 0.05}]
        found = minimums(project_of(classes=classes))
        self.assertEqual(sorted(v.location for v in found), [
            "hw/machine/board/board.kicad_pro net_settings.classes 'Fine' clearance",
            "hw/machine/board/board.kicad_pro net_settings.classes 'Thin' track_width"])
        fine = next(v for v in found if "'Fine'" in v.location)
        self.assertIn("the net class Fine has a clearance of 0.08 mm, looser than the manufacturer's", fine.message)
        self.assertIn("limits min_clearance, 0.1 mm", fine.message)
        self.assertEqual(minimums(project_of(classes=[{"name": "At", "clearance": 0.1, "track_width": 0.1}])), [])

    def test_a_net_class_that_states_no_figure_or_one_no_limit_bounds_is_not_judged(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        classes = [{"name": "Quiet"}, {"name": "Via", "via_diameter": 0.01, "via_drill": 0.0, "diff_pair_gap": 0.0}, "not a class"]
        self.assertEqual(minimums(project_of(classes=classes)), [])
        only_tracks = limits_of(two=(2, 1, {"min_track_width": 0.1, "min_clearance": 0.1}))
        self.assertEqual(minimums(project_of({"min_track_width": 0.1, "min_clearance": 0.1}, classes=[{"name": "C", "clearance": 0.2}]),
                                  limits=only_tracks), [])
        unbounded = limits_of(two=(2, 1, {"min_track_width": 0.1}))
        self.assertEqual(minimums(project_of({"min_track_width": 0.1}, classes=[{"name": "C", "clearance": 0.0, "track_width": 0.2}]),
                                  limits=unbounded), [], "no min_clearance limit, so no clearance is judged")

    def test_a_net_class_figure_that_is_not_a_number_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for bad in ("0.2", True, None):
            with self.subTest(value=bad):
                found = minimums(project_of(classes=[{"name": "Odd", "clearance": bad}]))
                self.assertEqual(len(found), 1, found)
                self.assertIn("the net class Odd gives its clearance as", found[0].message)

    CONSTRAINTS = {"clearance": "min_clearance", "track_width": "min_track_width", "hole_size": "min_through_hole_diameter",
                   "hole_to_hole": "min_hole_to_hole", "annular_width": "min_via_annular_width", "via_diameter": "min_via_diameter",
                   "hole_clearance": "min_hole_clearance", "edge_clearance": "min_copper_edge_clearance"}

    def everything_limits(self):
        return limits_of(two=(2, 1, {name: 0.2 for name in self.CONSTRAINTS.values()}))

    def everything_project(self):
        return project_of({name: 0.2 for name in self.CONSTRAINTS.values()})

    def test_a_custom_rules_minimum_is_held_to_the_limit_of_the_board_setup_key_its_constraint_maps_to(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for constraint, key in self.CONSTRAINTS.items():
            with self.subTest(constraint=constraint):
                loose = rules_of(f'(rule "loose"\n\t(condition "A.hasNetclass(\'Fine\')")\n\t(constraint {constraint} (min 0.1mm)))\n')
                found = minimums(self.everything_project(), loose, self.everything_limits())
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0].location, f"{DESIGN.rules} rule 'loose' at line 2")
                self.assertIn(f"sets a {constraint} minimum of 0.1 mm, looser than the manufacturer's", found[0].message)
                self.assertIn(f"limits {key}, 0.2 mm", found[0].message)
                tight = rules_of(f'(rule "tight"\n\t(constraint {constraint} (min 0.2mm)))\n')
                self.assertEqual(minimums(self.everything_project(), tight, self.everything_limits()), [])

    def test_a_constraint_kind_the_map_does_not_hold_is_not_judged(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        text = ('(rule "angles"\n\t(constraint track_angle (min 1)))\n'
                '(rule "creep"\n\t(constraint creepage (min 0.001mm)))\n'
                '(rule "yard"\n\t(constraint courtyard_clearance (min 0mm)))\n'
                '(rule "jog"\n\t(constraint track_segment_length (min 0.001mm)))\n'
                '(rule "thermal"\n\t(constraint zone_connection thermal_reliefs))\n'
                '(rule "keepout"\n\t(constraint disallow footprint))\n')
        self.assertEqual(minimums(self.everything_project(), rules_of(text), self.everything_limits()), [])

    def test_a_constraint_whose_limit_the_record_does_not_state_is_not_judged(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        loose = rules_of('(rule "loose"\n\t(constraint hole_to_hole (min 0mm)))\n')
        self.assertEqual(minimums(rules=loose), [])

    def test_a_rule_figure_is_converted_to_millimetres_from_the_unit_it_is_written_in(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        # the limit is 0.2 mm: 8 mil is 0.2032 mm, 7 mil is 0.1778 mm
        cases = [("0.2mm", False), ("0.2", False), ("0.05", True), ("8mil", False), ("7mil", True), ("3mil", True),
                 ("0.008in", False), ("0.007in", True), ("0.1mm", True), ("0", True), ("100mil", False)]
        for written, looser in cases:
            with self.subTest(written=written):
                found = minimums(self.everything_project(), rules_of(f'(rule "r"\n\t(constraint track_width (min {written})))\n'),
                                 self.everything_limits())
                self.assertEqual(bool(found), looser, found)
        found = minimums(self.everything_project(), rules_of('(rule "r"\n\t(constraint track_width (min 3mil)))\n'), self.everything_limits())
        self.assertIn("sets a track_width minimum of 0.0762 mm", found[0].message)

    def test_a_minimum_written_in_a_form_that_cannot_be_read_as_a_length_fails(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for written in ('"0.2mm"', "0.2cm", "wide", "(expr 1)", "-0.1mm", "1e-3mm", "0.2mm 0.01mm", ""):
            with self.subTest(written=written):
                found = minimums(self.everything_project(), rules_of(f'(rule "r"\n\t(constraint track_width (min {written})))\n'),
                                 self.everything_limits())
                self.assertEqual(len(found), 1, found)
                self.assertIn("cannot be shown to be no looser than the limit", found[0].message)

    def test_only_a_minimum_is_held_so_a_maximum_or_an_optimum_alone_is_not_judged(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        text = '(rule "ceiling"\n\t(constraint hole_size (max 0.05mm) (opt 0.01mm)))\n'
        self.assertEqual(minimums(self.everything_project(), rules_of(text), self.everything_limits()), [])
        both = '(rule "both"\n\t(constraint hole_size (min 0.1mm) (max 6mm)))\n'
        self.assertEqual(len(minimums(self.everything_project(), rules_of(both), self.everything_limits())), 1)

    def test_every_loose_rule_is_reported_each_at_its_own_line_and_a_design_with_no_rules_file_is_not_failed(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C4: A failure of any rule in this leaf is reported with the rule's name, the design, and the offending item (net, pin, part reference, record key or figure) in terms a builder can act on, in the same report as the existing checks. Out of scope: the wording of passing output and the report of rules outside this leaf.
        text = ('(rule "first"\n\t(constraint clearance (min 0.1mm)))\n(rule "ok"\n\t(constraint clearance (min 0.3mm)))\n'
                '(rule "second"\n\t(constraint edge_clearance (min 0.1mm)))\n')
        found = minimums(self.everything_project(), rules_of(text), self.everything_limits())
        self.assertEqual([v.location for v in found], [f"{DESIGN.rules} rule 'first' at line 2",
                                                        f"{DESIGN.rules} rule 'second' at line 6"])
        self.assertEqual(minimums(rules=None), [])
        self.assertEqual(minimums(rules=[]), [])

    def test_a_process_the_record_does_not_list_fails_naming_the_layers_the_weight_and_what_it_lists(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        found = minimums(tree=tree_of(FOUR_COPPER))
        self.assertEqual(len(found), 1, found)
        self.assertEqual((found[0].rule, found[0].location), ("board_minimums", RECORD))
        self.assertIn("the board has 4 copper layers and its board rules record declares a finished outer copper weight of 1 oz", found[0].message)
        self.assertIn("it lists 2 copper layers at 1 oz", found[0].message)
        found = minimums(weight=2)
        self.assertEqual(len(found), 1, found)
        self.assertIn("finished outer copper weight of 2 oz, a process", found[0].message)

    def test_the_process_is_the_layers_stack_and_the_declared_weight_together(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        both = limits_of(two=(2, 1, {"min_track_width": 0.1}), four=(4, 1, {"min_track_width": 0.09}), heavy=(2, 2, {"min_track_width": 0.16}))
        project = project_of({"min_track_width": 0.1})
        self.assertEqual(minimums(project, limits=both, tree=tree_of(), weight=1), [])
        self.assertEqual(minimums(project, limits=both, tree=tree_of(FOUR_COPPER), weight=1), [], "four layers: 0.1 mm is no looser than 0.09 mm")
        found = minimums(project, limits=both, tree=tree_of(), weight=2)
        self.assertEqual(len(found), 1, found)
        self.assertIn("limits min_track_width, 0.16 mm for 2 copper layers at 2 oz", found[0].message)
        self.assertEqual(minimums(project, limits=both, tree=tree_of(), weight=1.0), [], "an integer weight and a float one are one weight")

    def test_a_layout_naming_no_copper_layers_is_read_as_the_two_outer_ones(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertEqual(minimums(tree=tree_of(['(25 "Edge.Cuts" user)'])), [])


# --- The record cannot drift from its source ----------------------------------------------------------

PROSE = """\
# Board manufacturer: a synthetic page

## Fabrication limits

### Tracks and spacing

| Limit | Value | Condition | Grade | Source | Read |
|---|---|---|---|---|---|
| Minimum track width and spacing | 0.10 mm / 0.10 mm (4 / 4 mil) | 1- and 2-layer boards, 1 oz finished copper | published | https://example.invalid/a | 2026-10-13 |
| Minimum track width and spacing | 0.09 mm / 0.09 mm (3.5 / 3.5 mil) | Multilayer boards, 1 oz | published | https://example.invalid/a | 2026-10-13 |

### Drills, vias and annular rings

| Limit | Value | Condition | Grade | Source | Read |
|---|---|---|---|---|---|
| Minimum via hole / via diameter | 0.15 mm / 0.25 mm | 2-layer and multilayer boards | published | https://example.invalid/b | 2026-10-13 |
| PTH annular ring | 0.25 mm recommended, 0.18 mm absolute minimum | 2-layer boards, 1 oz | published | https://example.invalid/b | 2026-10-13 |
| Plated hole to track | 0.28 mm minimum | Any board | published | https://example.invalid/b | 2026-10-13 |

## Assembly limits

| Limit | Value | Condition | Grade | Source | Read |
|---|---|---|---|---|---|
| Minimum track width and spacing | 9.99 mm | 1- and 2-layer boards, 1 oz finished copper | published | https://example.invalid/c | 2026-10-13 |

### Tooling holes for Economic assembly

| Limit | Value | Condition | Grade | Source | Read |
|---|---|---|---|---|---|
| Tooling hole diameter | 1.152 mm (45.4 mil), round, non-plated | Boards under Economic assembly | published | https://example.invalid/t | 2026-11-29 |
| Tooling hole solder-mask expansion | 0.148 mm | Boards under Economic assembly | published | https://example.invalid/t | 2026-11-29 |
| Tooling holes per board, fewest | 2 | Boards under Economic assembly | published | https://example.invalid/t | 2026-11-29 |
| Tooling holes per board, most | 3 | Boards under Economic assembly | published | https://example.invalid/t | 2026-11-29 |
"""


C3 = ("SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: "
      "The pre-order check fails a Board Setup minimum below the maker's recommended figure unless the record states what forces it")
C4 = ("SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C4: "
      "Every tracked design passes the recommended-figure rule and the hardware notes state its keys and line")
PROCESS_KEY = (2, 1.0)
CAUSE = {"forced_by": "the oval pads of T1, 1.5 mm across on a 1.1 mm drill", "item": "BOARD-1"}


def recommended_limits(recommended=None, accepted=None) -> board_check.Limits:
    """A two-layer, 1 oz process bounding annular width and hole clearance, recommending 0.25 and 0.35 mm."""
    held = {"min_via_annular_width": (0.18, dict(CITATION)), "min_hole_clearance": (0.28, dict(CITATION))}
    return board_check.Limits({PROCESS_KEY: held}, RECORD,
                              {PROCESS_KEY: {"min_via_annular_width": 0.25, "min_hole_clearance": 0.35}
                               if recommended is None else recommended},
                              {PROCESS_KEY: accepted or {}})


def rules_project(annular=0.25, clearance=0.35) -> dict:
    return {"board": {"design_settings": {"rules": {"min_via_annular_width": annular, "min_hole_clearance": clearance}}},
            "net_settings": {"classes": []}}


def below(project, limits):
    return [v for v in minimums(project, limits=limits) if v.rule == "minimum_below_recommended"]


class ABoardSetupMinimumBelowTheRecommendedFigureFails(unittest.TestCase):
    def test_a_minimum_below_its_recommended_figure_with_no_entry_fails_naming_the_setting_and_both_figures(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        found = below(rules_project(annular=0.2), recommended_limits())
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0].location, "hw/machine/board/board.kicad_pro board.design_settings.rules.min_via_annular_width")
        for words in ("min_via_annular_width is 0.2 mm", "below the 0.25 mm the manufacturer recommends", "no below_recommended entry"):
            self.assertIn(words, found[0].message)
        self.assertTrue(found[0].line().startswith("VIOLATION | hw/machine/board/board.kicad_pro | minimum_below_recommended | "))
        self.assertEqual([v for v in minimums(rules_project(annular=0.2), limits=recommended_limits()) if v.rule == "board_minimums"], [],
                         "a figure above the stated minimum is not looser than it")

    def test_a_minimum_at_or_above_its_recommended_figure_passes_and_float_rounding_below_it_is_not_below(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        for annular in (0.25, 0.3, 0.25 - 1e-12):
            with self.subTest(annular=annular):
                self.assertEqual(minimums(rules_project(annular=annular), limits=recommended_limits()), [])

    def test_every_setting_below_its_figure_is_reported_each_at_its_own_key(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        found = below(rules_project(annular=0.2, clearance=0.28), recommended_limits())
        self.assertEqual(sorted(v.location.rsplit(".", 1)[1] for v in found), ["min_hole_clearance", "min_via_annular_width"])

    def test_a_limit_the_record_gives_no_recommended_figure_for_is_held_to_its_stated_limit_alone(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits = recommended_limits(recommended={"min_hole_clearance": 0.35})
        self.assertEqual(minimums(rules_project(annular=0.18), limits=limits), [])
        self.assertEqual(len(below(rules_project(annular=0.18, clearance=0.3), limits)), 1)

    def test_an_entry_stating_the_figure_its_cause_and_its_item_lets_a_setting_at_that_figure_pass(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits = recommended_limits(accepted={"min_via_annular_width": (0.2, CAUSE["forced_by"], CAUSE["item"])})
        self.assertEqual(minimums(rules_project(annular=0.2), limits=limits), [])

    def test_an_entry_does_not_excuse_a_setting_smaller_than_the_figure_it_states_or_a_different_setting(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits = recommended_limits(accepted={"min_via_annular_width": (0.2, CAUSE["forced_by"], CAUSE["item"])})
        smaller = below(rules_project(annular=0.19), limits)
        self.assertEqual(len(smaller), 1, smaller)
        self.assertIn("below the 0.2 mm the below_recommended entry for min_via_annular_width", smaller[0].message)
        other = below(rules_project(annular=0.2, clearance=0.3), limits)
        self.assertEqual([v.location.rsplit(".", 1)[1] for v in other], ["min_hole_clearance"])

    def test_an_entry_that_names_no_cause_fails_saying_so_whichever_of_cause_or_item_is_empty(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        for forced_by, item, lacking in (("", "BOARD-1", "forced_by"), ("the pads", "", "item")):
            with self.subTest(lacking=lacking):
                limits = recommended_limits(accepted={"min_via_annular_width": (0.2, forced_by, item)})
                found = below(rules_project(annular=0.2), limits)
                self.assertEqual(len(found), 1, found)
                self.assertIn("names no cause", found[0].message)
                self.assertIn(f"its {lacking} is empty", found[0].message)

    def test_a_process_the_record_gives_no_recommended_figure_for_at_all_is_not_judged_by_the_new_rule(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits = board_check.Limits(*limits_of(**STANDARD))
        self.assertEqual(minimums(limits=limits), [])


def recommending(**edits) -> dict:
    """The complete record with the first process's annular and hole-clearance limits given and the keys given set."""
    record = copy.deepcopy(COMPLETE)
    record["processes"][0]["limits"]["min_via_annular_width"] = dict(figure(0.18), recommended_mm=0.25)
    record["processes"][0]["limits"].update(edits.pop("limits", {}))
    record["processes"][0].update(edits)
    return record


def entry(**edits) -> dict:
    return {"setting": "min_via_annular_width", "figure_mm": 0.2, **CAUSE, **edits}


class TheRecommendedFigureAndTheEntriesBelowItAreRead(Tree):
    def test_a_recommended_figure_and_an_entry_below_it_are_read_into_the_limits(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits, problems = self.load(recommending(below_recommended=[entry()]))
        self.assertEqual(problems, [])
        self.assertEqual(limits.recommended[PROCESS_KEY], {"min_via_annular_width": 0.25})
        self.assertEqual(limits.accepted[PROCESS_KEY], {"min_via_annular_width": (0.2, CAUSE["forced_by"], CAUSE["item"])})
        self.assertEqual(limits.processes[PROCESS_KEY]["min_via_annular_width"], (0.18, CITATION),
                         "the stated limit is unchanged by the recommended figure")

    def test_an_entry_with_a_blank_cause_is_read_so_the_rule_can_fail_it_and_the_record_is_not_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        limits, problems = self.load(recommending(below_recommended=[entry(forced_by="  ", item=3)]))
        self.assertEqual(problems, [])
        self.assertEqual(limits.accepted[PROCESS_KEY]["min_via_annular_width"], (0.2, "", ""))
        without = {key: value for key, value in entry().items() if key != "item"}
        limits, problems = self.load(recommending(below_recommended=[without]))
        self.assertEqual(problems, [])
        self.assertEqual(limits.accepted[PROCESS_KEY]["min_via_annular_width"], (0.2, CAUSE["forced_by"], ""))

    def test_a_malformed_recommended_figure_or_entry_fails_the_record_naming_the_key(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C3: A design whose Board Setup minimum is below the recommended_mm the manufacturer limits record gives fails, naming the setting and both figures, and a design whose record carries a below_recommended entry stating the figure, what forces it and the item it rests on passes; an entry that names no cause fails. Tests cover each case with synthetic designs and records, and the proof design's copy carries a seeded fault for the failure and one for the entry with no cause. Out of scope - limits the record gives no recommended figure for.
        cases = (
            ("limits.min_via_annular_width.recommended_mm", "is 'big'", recommending(limits={"min_via_annular_width": dict(figure(0.18), recommended_mm="big")})),
            ("limits.min_via_annular_width.recommended_mm", "below the stated minimum", recommending(limits={"min_via_annular_width": dict(figure(0.18), recommended_mm=0.1)})),
            ("below_recommended[0].setting", "gives no recommended_mm", recommending(below_recommended=[entry(setting="min_track_width")])),
            ("below_recommended[0].figure_mm", "not below the recommended 0.25 mm", recommending(below_recommended=[entry(figure_mm=0.25)])),
            ("below_recommended[0].figure_mm", "is -1", recommending(below_recommended=[entry(figure_mm=-1)])),
            ("below_recommended[0].note", "which is not one", recommending(below_recommended=[entry(note="x")])),
            ("below_recommended", "more than once", recommending(below_recommended=[entry(), entry()])),
            ("below_recommended", "is not a list", recommending(below_recommended={"setting": "x"})),
        )
        for where, words, record in cases:
            with self.subTest(where=where, words=words):
                self.assertFails(record, where, words)


def process_of(record: dict, layers: int, weight: float, project: str) -> dict:
    """The process of a limits record that a board of `layers` copper layers and a finished outer copper weight of `weight` is
    ordered to, as the check selects it: both together. A record listing none or more than one fails with a message naming the project."""
    held = [p for p in record["processes"] if p["copper_layers"] == layers and float(p["outer_copper_oz"]) == float(weight)]
    if len(held) != 1:
        raise AssertionError(f"{project}: the limits record lists {len(held)} processes of {layers} copper layers at {weight:g} oz, "
                             "where the check selects exactly one")
    return held[0]


def board_setup_minimum(rules: dict, name: str, project: str) -> float:
    """The Board Setup minimum `name` the project file states; one it does not state fails with a message naming the project and the setting."""
    if name not in rules:
        raise AssertionError(f"{project}: the project file's board setup states no {name}")
    return rules[name]


class EveryTrackedDesignPassesTheRecommendedFigureRule(unittest.TestCase):
    def test_every_tracked_record_that_states_a_recommended_figure_has_an_entry_for_each_board_setting_below_it(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C4: The main board's and the heater wall board's manufacturer limits records carry recommended_mm for each limit that has one and a below_recommended entry for each minimum their design settings hold below it, each naming its cause, so that no tracked design fails the rule, and hardware/README.md states the new keys and the check's line. Out of scope - the board designs themselves.
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C2: The test that walks the tracked designs picks each design's process by its copper layer count and its declared outer copper weight together, as the check does, and reads each Board Setup minimum so that a project file lacking one fails the test with a message naming the project and the setting instead of raising a key error. A test over a synthetic project lacking a minimum and one over a record with two weights for the same layer count shows both. Out of scope: the check's own reading of those keys, which the recommended-figure criteria already hold.
        yaml = board_check.require_yaml()
        tracked = board_check.tracked_files("git", REPO)
        records = [path for path in tracked if os.path.basename(path) == board_check.MANUFACTURER_LIMITS_NAME]
        projects = [path for path in tracked if path.endswith(".kicad_pro")]
        checked = 0
        for record in records:
            with open(os.path.join(REPO, record), encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            if data.get("synthetic") is True:
                continue
            folder = os.path.dirname(record)
            for project in (p for p in projects if os.path.dirname(p) == folder):
                with open(os.path.join(REPO, project), encoding="utf-8") as handle:
                    rules = json.load(handle)["board"]["design_settings"]["rules"]
                with open(os.path.join(REPO, project.replace(".kicad_pro", ".kicad_pcb")), encoding="utf-8") as handle:
                    layers = len(board_check.copper_layers(sexpr.parse_one(handle.read())))
                board_rules = board_check.find_record(REPO, folder, set(tracked), board_check.BOARD_RULES_NAME)
                self.assertIsNotNone(board_rules, f"{project}: no {board_check.BOARD_RULES_NAME} at or above its folder")
                with open(os.path.join(REPO, board_rules), encoding="utf-8") as handle:
                    weight = yaml.safe_load(handle)["fabrication"]["outer_copper_oz"]
                process = process_of(data, layers, weight, project)
                accepted = {e["setting"]: e for e in process.get("below_recommended", [])}
                for name, held in process["limits"].items():
                    if "recommended_mm" not in held:
                        continue
                    minimum = board_setup_minimum(rules, name, project)
                    if minimum < held["recommended_mm"] - 1e-9:
                        with self.subTest(project=project, setting=name):
                            self.assertIn(name, accepted)
                            self.assertLessEqual(accepted[name]["figure_mm"], minimum + 1e-9)
                        checked += 1
        self.assertGreater(checked, 0, "a tracked board takes a minimum below its recommended figure, so an entry is exercised")


class TheTrackedDesignTestSelectsItsProcessAndReadsItsMinimumsWithAMessage(unittest.TestCase):
    PROJECT = "hw/synthetic/board.kicad_pro"

    def record(self) -> dict:
        return {"processes": [{"copper_layers": 2, "outer_copper_oz": 1, "limits": {"min_track_width": {"mm": 0.1}}},
                              {"copper_layers": 2, "outer_copper_oz": 2, "limits": {"min_track_width": {"mm": 0.16}}},
                              {"copper_layers": 4, "outer_copper_oz": 1, "limits": {"min_track_width": {"mm": 0.09}}}]}

    def test_a_record_with_two_weights_for_one_layer_count_gives_the_process_of_the_declared_weight(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C2: The test that walks the tracked designs picks each design's process by its copper layer count and its declared outer copper weight together, as the check does, and reads each Board Setup minimum so that a project file lacking one fails the test with a message naming the project and the setting instead of raising a key error. A test over a synthetic project lacking a minimum and one over a record with two weights for the same layer count shows both. Out of scope: the check's own reading of those keys, which the recommended-figure criteria already hold.
        record = self.record()
        self.assertEqual(process_of(record, 2, 1, self.PROJECT)["limits"]["min_track_width"]["mm"], 0.1)
        self.assertEqual(process_of(record, 2, 2.0, self.PROJECT)["limits"]["min_track_width"]["mm"], 0.16)
        self.assertEqual(process_of(record, 4, 1, self.PROJECT)["limits"]["min_track_width"]["mm"], 0.09)

    def test_a_layer_count_and_weight_the_record_does_not_list_fails_naming_the_project_and_not_with_a_key_error(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C2: The test that walks the tracked designs picks each design's process by its copper layer count and its declared outer copper weight together, as the check does, and reads each Board Setup minimum so that a project file lacking one fails the test with a message naming the project and the setting instead of raising a key error. A test over a synthetic project lacking a minimum and one over a record with two weights for the same layer count shows both. Out of scope: the check's own reading of those keys, which the recommended-figure criteria already hold.
        for layers, weight in ((4, 2), (6, 1)):
            with self.subTest(layers=layers, weight=weight):
                with self.assertRaises(AssertionError) as raised:
                    process_of(self.record(), layers, weight, self.PROJECT)
                self.assertIn(self.PROJECT, str(raised.exception))
                self.assertIn(f"{layers} copper layers at {weight:g} oz", str(raised.exception))

    def test_a_process_listed_twice_fails_since_the_check_selects_exactly_one(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C2: The test that walks the tracked designs picks each design's process by its copper layer count and its declared outer copper weight together, as the check does, and reads each Board Setup minimum so that a project file lacking one fails the test with a message naming the project and the setting instead of raising a key error. A test over a synthetic project lacking a minimum and one over a record with two weights for the same layer count shows both. Out of scope: the check's own reading of those keys, which the recommended-figure criteria already hold.
        record = self.record()
        record["processes"].append(dict(record["processes"][0]))
        with self.assertRaises(AssertionError) as raised:
            process_of(record, 2, 1, self.PROJECT)
        self.assertIn("lists 2 processes", str(raised.exception))

    def test_a_project_file_lacking_a_minimum_fails_naming_the_project_and_the_setting_not_with_a_key_error(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C2: The test that walks the tracked designs picks each design's process by its copper layer count and its declared outer copper weight together, as the check does, and reads each Board Setup minimum so that a project file lacking one fails the test with a message naming the project and the setting instead of raising a key error. A test over a synthetic project lacking a minimum and one over a record with two weights for the same layer count shows both. Out of scope: the check's own reading of those keys, which the recommended-figure criteria already hold.
        rules = {"min_track_width": 0.1}
        self.assertEqual(board_setup_minimum(rules, "min_track_width", self.PROJECT), 0.1)
        with self.assertRaises(AssertionError) as raised:
            board_setup_minimum(rules, "min_hole_clearance", self.PROJECT)
        self.assertIn(self.PROJECT, str(raised.exception))
        self.assertIn("min_hole_clearance", str(raised.exception))
        self.assertNotIsInstance(raised.exception, KeyError)


class TheHardwareNotesStateTheRecommendedFigureKeysAndLine(unittest.TestCase):
    def test_the_notes_state_recommended_mm_below_recommended_its_four_keys_and_the_reported_name(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-FROM-THE-HEATER-WALL-BOARD-CLOSE-IN-THE-METHOD-AND-THE-CHECK.C4: The main board's and the heater wall board's manufacturer limits records carry recommended_mm for each limit that has one and a below_recommended entry for each minimum their design settings hold below it, each naming its cause, so that no tracked design fails the rule, and hardware/README.md states the new keys and the check's line. Out of scope - the board designs themselves.
        with open(os.path.join(REPO, "hardware", "README.md"), encoding="utf-8") as handle:
            text = handle.read()
        for phrase in ("`recommended_mm`", "`below_recommended`", "`setting`", "`figure_mm`", "`forced_by`", "`item`"):
            self.assertIn(phrase, text)
        row = next(line for line in text.splitlines() if line.startswith("| `minimum_below_recommended` |"))
        for phrase in ("`recommended_mm`", "`below_recommended`", "names no cause", "exempt"):
            self.assertIn(phrase, row)


def prose_entries(text: str) -> list:
    """Every table row of the dated prose manufacturer record as (section, limit, condition, value cell), the section being the
    nearest heading above its table; a table is one whose header row names Limit, Value and Condition columns."""
    entries, section, columns = [], "", None
    for line in text.splitlines():
        heading = re.match(r"#{2,4}\s+(.*\S)\s*$", line)
        if heading:
            section, columns = heading.group(1), None
            continue
        if not line.startswith("|"):
            columns = None if line.strip() == "" else columns
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if columns is None:
            columns = {name: cells.index(name) for name in ("Limit", "Value", "Condition") if name in cells}
            columns = columns if len(columns) == 3 else None
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        entries.append((section, cells[columns["Limit"]], cells[columns["Condition"]], cells[columns["Value"]]))
    return entries


def drift(record: dict, prose: str) -> list:
    """What differs between each limit of a manufacturer limits record and the entry of the prose record it cites.

    A limit is held to the table row under the section it names whose limit and condition cells equal the citation's, and its
    figure must be among the millimetre figures of that row's value cell, and a recommended_mm must be a figure that cell gives as
    "<figure> mm recommended". A citation that names no such row is a difference.
    """
    entries = prose_entries(prose)
    found = []
    for process in record["processes"]:
        for name, held in process["limits"].items():
            cite = held["citation"]
            row = [e for e in entries if e[0] == cite["section"] and e[1] == cite["limit"] and e[2] == cite["condition"]]
            if not row:
                found.append(f"{name}: no entry in section '{cite['section']}' has the limit '{cite['limit']}' under the condition "
                             f"'{cite['condition']}'")
                continue
            shown = [float(n) for n in re.findall(r"[0-9]+(?:\.[0-9]+)?", re.sub(r"\([^)]*\)", "", row[0][3]))]
            if "mm" not in row[0][3] or held["mm"] not in shown:
                found.append(f"{name}: the record states {held['mm']:g} mm and the entry's value is '{row[0][3]}'")
            said = [float(n) for n in re.findall(r"([0-9]+(?:\.[0-9]+)?) mm recommended", row[0][3])]
            if "recommended_mm" in held and held["recommended_mm"] not in said:
                found.append(f"{name}: the record recommends {held['recommended_mm']:g} mm and the entry's value, '{row[0][3]}', "
                             "does not state that figure as recommended")
    mapping = record.get("assembly_tooling_holes")
    for name in (list(mapping) if isinstance(mapping, dict) else []):
        held = mapping[name]
        if not isinstance(held, dict) or "citation" not in held:
            continue
        cite = held["citation"]
        row = [e for e in entries if e[0] == cite["section"] and e[1] == cite["limit"] and e[2] == cite["condition"]]
        if not row:
            found.append(f"{name}: no entry in section '{cite['section']}' has the limit '{cite['limit']}' under the condition "
                         f"'{cite['condition']}'")
            continue
        shown = [float(n) for n in re.findall(r"[0-9]+(?:\.[0-9]+)?", re.sub(r"\([^)]*\)", "", row[0][3]))]
        stated = held["mm"] if "mm" in held else held["count"]
        if ("mm" in held and "mm" not in row[0][3]) or stated not in shown:
            found.append(f"{name}: the record states {stated:g} and the entry's value is '{row[0][3]}'")
    return found


def mirrored(**edits) -> dict:
    record = {"read_on": "2026-10-13", "source": "docs/a-synthetic-page.md", "max_age_days": 30, "processes": [
        {"copper_layers": 2, "outer_copper_oz": 1, "limits": {
            "min_track_width": figure(0.1),
            "min_via_diameter": {"mm": 0.25, "citation": {"section": "Drills, vias and annular rings", "limit": "Minimum via hole / via diameter",
                                                           "condition": "2-layer and multilayer boards"}}}}]}
    record.update(edits)
    return record


class TheRecordCannotDriftFromTheDatedProseItCites(unittest.TestCase):
    def test_a_record_whose_every_figure_matches_the_entry_it_cites_has_no_difference(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        self.assertEqual(drift(mirrored(), PROSE), [])

    def test_a_figure_that_differs_from_its_entry_is_a_difference_naming_the_limit_and_both_figures(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        record = mirrored()
        record["processes"][0]["limits"]["min_track_width"]["mm"] = 0.12
        found = drift(record, PROSE)
        self.assertEqual(len(found), 1, found)
        self.assertIn("min_track_width: the record states 0.12 mm and the entry's value is '0.10 mm / 0.10 mm (4 / 4 mil)'", found[0])

    def test_a_citation_that_names_no_entry_by_section_limit_and_condition_is_a_difference(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        for part, wrong in (("section", "Assembly limits"), ("limit", "Minimum spacing"), ("condition", "Multilayer boards, 2 oz")):
            with self.subTest(part=part):
                record = mirrored()
                record["processes"][0]["limits"]["min_track_width"]["citation"][part] = wrong
                found = drift(record, PROSE)
                self.assertEqual(len(found), 1, found)
                if part == "section":
                    self.assertIn("the entry's value is '9.99 mm'", found[0], "the other section's row has the limit and condition")
                else:
                    self.assertIn("no entry in section", found[0])

    def test_a_recommended_figure_must_be_one_the_cited_row_states_as_recommended_and_not_merely_a_figure_of_the_row(self):
        # SOL-BOARD-LAYOUT-REVIEW-FINDINGS-RECOMMENDED-FIGURE-TOOLING-AND-RECORD-POLISH.C4: Every recommended_mm in the main board's and the heater wall board's manufacturer limits records carries, as a comment on its own line, the row of docs/board-manufacturer-jlcpcb.md it equals (the two-layer annular ring 0.25 mm, the multilayer annular ring 0.20 mm and the plated hole to track 0.35 mm) with that row's read date, and a test holds each figure among the figures of the row its record cites and requires that row to say recommended. Out of scope: figures with no recommended value, and a new key in the limits record's form.
        ring = {"mm": 0.18, "recommended_mm": 0.25, "citation": {"section": "Drills, vias and annular rings", "limit": "PTH annular ring",
                                                                  "condition": "2-layer boards, 1 oz"}}
        record = mirrored()
        record["processes"][0]["limits"]["min_via_annular_width"] = ring
        self.assertEqual(drift(record, PROSE), [])
        ring["recommended_mm"] = 0.3
        found = drift(record, PROSE)
        self.assertEqual(len(found), 1, found)
        self.assertIn("min_via_annular_width: the record recommends 0.3 mm", found[0])
        ring["recommended_mm"] = 0.18
        self.assertEqual(len(drift(record, PROSE)), 1, "the row's minimum is a figure of the row but is not said to be recommended")
        record["processes"][0]["limits"]["min_hole_clearance"] = {
            "mm": 0.28, "recommended_mm": 0.28, "citation": {"section": "Drills, vias and annular rings", "limit": "Plated hole to track",
                                                              "condition": "Any board"}}
        ring["recommended_mm"] = 0.25
        found = drift(record, PROSE)
        self.assertEqual(len(found), 1, found)
        self.assertIn("min_hole_clearance: the record recommends 0.28 mm", found[0], "a row that names no recommended figure supports none")

    def test_the_section_is_part_of_the_entry_so_the_same_limit_and_condition_in_another_section_is_another_entry(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        record = mirrored()
        record["processes"][0]["limits"]["min_track_width"]["citation"]["section"] = "Assembly limits"
        found = drift(record, PROSE)
        self.assertEqual(len(found), 1, found)
        self.assertIn("the record states 0.1 mm and the entry's value is '9.99 mm'", found[0])

    def test_the_prose_record_of_the_repository_is_read_into_entries_the_test_can_hold_a_record_to(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        with open(os.path.join(REPO, "docs", "board-manufacturer-jlcpcb.md"), encoding="utf-8") as handle:
            entries = prose_entries(handle.read())
        sections = {entry[0] for entry in entries}
        self.assertIn("Tracks and spacing", sections)
        self.assertIn("Drills, vias and annular rings", sections)
        self.assertGreater(len(entries), 20)
        self.assertTrue(all(entry[1] and entry[2] and entry[3] for entry in entries))

    def test_every_tracked_record_not_marked_synthetic_is_held_to_the_prose_record_its_source_names(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        yaml = board_check.require_yaml()
        tracked = board_check.tracked_files("git", REPO)
        records = [path for path in tracked if os.path.basename(path) == board_check.MANUFACTURER_LIMITS_NAME]
        self.assertTrue(records, "the repository tracks a manufacturer limits record")
        for path in records:
            with open(os.path.join(REPO, path), encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            if data.get("synthetic") is True:
                continue
            with self.subTest(record=path):
                named = re.findall(r"docs/[A-Za-z0-9_.-]+\.md", str(data.get("source")))
                self.assertTrue(named and os.path.isfile(os.path.join(REPO, named[0])),
                                f"the source of {path} names no dated prose record in docs/ to hold its figures to")
                with open(os.path.join(REPO, named[0]), encoding="utf-8") as handle:
                    self.assertEqual(drift(data, handle.read()), [])

    def test_a_synthetic_record_is_exempt_because_it_exists_only_to_prove_the_rule(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C6: A manufacturer limits record, found by the nearest-folder rule and marked synthetic in a proof design, states the date read, its source, a max_age_days and per process the limits (minimum track width, clearance, drill, annular ring, hole-to-hole and every other board-setup or rule key it bounds) each with the citation of the published entry it was read from. The design's process is its copper layer count, derived from its own layer stack, and its finished outer copper weight, declared in the board rules record's fabrication mapping because no layout file carries it. The rule fails a board whose board-setup minimums, each net class's clearance and track width, or any minimum a custom rule sets, is looser than its process's limit; a board whose process the record does not list; a board-setup minimum the record bounds that the project file does not state; a design that declares no outer copper weight; a design with no usable record; and a synthetic record applied to an orderable board. A record older than its own max_age_days is not failed for its age. A test holds each recorded figure of a record not marked synthetic to the matching entry of the dated prose manufacturer record it cites (SOL-HW-MANUFACTURER-BOUNDS-DATED.C1), each citation naming the entry's section, limit and condition, so the record cannot drift from its source. Out of scope: choosing the real manufacturer figures and the copper weight for a real board, and any minimum the record does not state.
        record = mirrored()
        record["processes"][0]["limits"]["min_track_width"]["mm"] = 0.12
        self.assertNotEqual(drift(record, PROSE), [])
        self.assertTrue(COMPLETE["synthetic"] is True)


class TheToolingFiguresCannotDriftFromTheDatedProseEither(unittest.TestCase):
    def mirrored_tooling(self, **edits) -> dict:
        record = mirrored()
        record["assembly_tooling_holes"] = {key: value for key, value in TOOLING.items() if key not in ("read_on", "source")}
        record["assembly_tooling_holes"].update(edits)
        return record

    def test_a_mapping_whose_every_figure_matches_the_row_it_cites_has_no_difference(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        self.assertEqual(drift(self.mirrored_tooling(), PROSE), [])

    def test_a_length_or_a_count_that_differs_from_its_row_is_a_difference_naming_the_figure_and_the_row_value(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        for key, limit, kind, wrong in (("diameter_mm", "Tooling hole diameter", "mm", 1.2), ("mask_expansion_mm", "Tooling hole solder-mask expansion", "mm", 0.15),
                                        ("min_count", "Tooling holes per board, fewest", "count", 3), ("max_count", "Tooling holes per board, most", "count", 2)):
            with self.subTest(key=key):
                found = drift(self.mirrored_tooling(**{key: tooling_figure(kind, wrong, limit)}), PROSE)
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith(f"{key}: the record states {wrong:g} and the entry's value is"), found)

    def test_a_citation_that_names_no_row_is_a_difference(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        for part, wrong in (("section", "Assembly limits"), ("limit", "Tooling hole size"), ("condition", "Standard assembly")):
            with self.subTest(part=part):
                figure_ = tooling_figure("mm", 1.152, "Tooling hole diameter")
                figure_["citation"][part] = wrong
                found = drift(self.mirrored_tooling(diameter_mm=figure_), PROSE)
                self.assertEqual(len(found), 1, found)
                self.assertIn("diameter_mm: no entry in section", found[0])

    def test_every_tracked_record_that_states_the_mapping_is_held_to_the_prose_record_its_source_names(self):
        # SOL-BOARD-TOOLING-HOLES-OR-SIGNED-RELIANCE-ON-THE-ASSEMBLER.C2: On a synthetic design declared for the assembler's economy service, the pre-order check fails a board that has no tooling holes (footprints whose library item name marks them as tooling holes, as the solution states), one whose holes differ from the specification in diameter, plating, copper ring, solder-mask expansion or placement (outside a corner region, no two in diagonally opposite corners, or not wholly inside the outline), one that has fewer than two or more than three, and one whose manufacturer limits record holds no tooling-hole figures, and that carries no signed reliance statement; it passes a board whose holes meet the specification, and a board with a signed statement and no holes. It fails a board rules record with no assembly declaration, and one declaring no assembly service while its parts specification gives a fitted part to the assembler. Each failure names the board and what it lacks, in the check's text report, its only form. Out of scope: the assembler's own check of holes it adds, and boards declared for no assembly or for the standard service, whose holes are judged only by the clearance criterion.
        yaml = board_check.require_yaml()
        records = [path for path in board_check.tracked_files("git", REPO) if os.path.basename(path) == board_check.MANUFACTURER_LIMITS_NAME]
        stated = 0
        for path in records:
            with open(os.path.join(REPO, path), encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
            if data.get("synthetic") is True or "assembly_tooling_holes" not in data:
                continue
            stated += 1
            with self.subTest(record=path):
                self.assertEqual(sorted(data["assembly_tooling_holes"]), sorted(board_check.TOOLING_LIMIT_KEYS))
                with open(os.path.join(REPO, "docs", "board-manufacturer-jlcpcb.md"), encoding="utf-8") as handle:
                    self.assertEqual(drift({"processes": [], "assembly_tooling_holes": data["assembly_tooling_holes"]}, handle.read()), [])
                self.assertEqual(data["assembly_tooling_holes"]["diameter_mm"]["mm"], 1.152)
        self.assertEqual(stated, 2, "the main board and the heater wall board state the assembler's tooling-hole figures")


class WhatTheRoundReads(Tree):
    def test_a_designs_reads_include_its_manufacturer_limits_record_wherever_it_sits(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C6: Every design git tracks passes the board-minimums rule and the lifecycle rule, carrying the records they read, synthetic where the design is not for manufacture. A change to a design's board files or to any record these rules read re-runs the board tier of the build round, and the nightly run of main runs the rules whatever changed, through the board gate the pre-order check already uses. The board-reads listing's description names every record a design is held to, including the manufacturer limits record this leaf adds. Out of scope: a new gate, a new tool, the full seeded-fault proof, which stays on demand, and any real board's records.
        self.write("hw/machine/board/board.kicad_pro", "{}")
        self.write("hw/machine/board/board.kicad_pcb", "")
        self.write("hw/machine/board/board.kicad_sch", "")
        self.write(RECORD, "synthetic: true\n")
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        reads = board_check.design_reads(self.root, board_check.tracked_files("git", self.root))
        self.assertIn(RECORD, reads)


class TheHardwareNotesCarryAnEntryForEachRule(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(REPO, "hardware", "README.md"), encoding="utf-8") as handle:
            self.text = handle.read()
        table = self.text[self.text.index("| Rule | Meaning |"):]
        table = table[:table.index("\n\n")]
        self.rows = {line.split("|")[1].strip().strip("`"): line.split("|")[2] for line in table.splitlines()[2:]}

    def test_each_rule_has_a_row_naming_what_fails_it_what_exempts_a_design_and_the_name_it_is_reported_under(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C7: The hardware notes' table of the pre-order check's rules carries one entry for each of the board-minimums rule and the lifecycle rule, naming what fails it, what exempts a design, and the name its failure is reported under, and the notes state the form of the manufacturer limits record and of the board rules record's fabrication mapping, and that the copper weight declared there is the weight the order must select. Out of scope: the design method's convention and the rules owned by other leaves of this task.
        for name, words in (("board_minimums", ("not one the manufacturer limits record lists", "smaller than the limit of its process",
                                                 "not stated by the project file", "are exempt")),
                            ("parts_lifecycle", ("holds no `lifecycle` mapping", "`end of life`, `obsolete` or `not recommended for new designs`",
                                                 "`no source publishes one`", "are exempt")),
                            ("manufacturer_limits_record", ("missing", "synthetic on an orderable board", "`max_age_days`"))):
            with self.subTest(rule=name):
                self.assertIn(name, self.rows)
                for phrase in words:
                    self.assertIn(phrase, self.rows[name])
        self.assertIn("declares no `fabrication.outer_copper_oz`", self.rows["board_rules_record"])

    def test_the_notes_state_the_form_of_the_limits_record_and_of_the_fabrication_mapping_and_that_the_declared_weight_is_the_one_ordered(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C7: The hardware notes' table of the pre-order check's rules carries one entry for each of the board-minimums rule and the lifecycle rule, naming what fails it, what exempts a design, and the name its failure is reported under, and the notes state the form of the manufacturer limits record and of the board rules record's fabrication mapping, and that the copper weight declared there is the weight the order must select. Out of scope: the design method's convention and the rules owned by other leaves of this task.
        section = self.text[self.text.index("## The board-minimums and lifecycle rules"):]
        section = section[:section.index("\n## ")]
        for phrase in ("`read_on`", "`source`", "`max_age_days`", "`processes`", "`copper_layers`", "`outer_copper_oz`", "`limits`",
                       "`mm`", "`citation`", "`section`, `limit` and `condition`",
                       "**The fabrication mapping**", "`outer_copper_oz`, the finished outer copper weight in ounces",
                       "may not state `none`",
                       "**The copper weight declared there is the weight the order must select**"):
            self.assertIn(phrase, section)
        form = self.text[self.text.index("## The one form each file is read in"):]
        self.assertIn("Manufacturer limits record (`manufacturer-limits.yaml`)", form)
        self.assertIn("`fabrication` a mapping of exactly `outer_copper_oz`", form)

    def test_the_reads_listing_and_the_gate_description_name_the_manufacturer_limits_record(self):
        # SOL-PRE-ORDER-CHECK-DATED-RECORDS-MINIMUMS-AND-LIFECYCLE.C6: Every design git tracks passes the board-minimums rule and the lifecycle rule, carrying the records they read, synthetic where the design is not for manufacture. A change to a design's board files or to any record these rules read re-runs the board tier of the build round, and the nightly run of main runs the rules whatever changed, through the board gate the pre-order check already uses. The board-reads listing's description names every record a design is held to, including the manufacturer limits record this leaf adds. Out of scope: a new gate, a new tool, the full seeded-fault proof, which stays on demand, and any real board's records.
        self.assertEqual(self.text.count("board rules and manufacturer limits records it is held to"), 2)


if __name__ == "__main__":
    unittest.main()
