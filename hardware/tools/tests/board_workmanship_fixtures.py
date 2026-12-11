"""The synthetic design, record and entry the owner's workmanship acceptance tests are driven on."""

from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import board_fixtures  # noqa: E402

TODAY = datetime.date(2026, 11, 7)


FOLDER = "hardware/synth/board"


PROJECT = f"{FOLDER}/board.kicad_pro"


LAYOUT = f"{FOLDER}/board.kicad_pcb"


RECORD = f"{FOLDER}/{board_check.WORKMANSHIP_ACCEPTANCE_NAME}"


YAML = board_check.require_yaml()


def entry(rule="workmanship_detour", scope="/NET_A", count=1, **changed) -> dict:
    """A well-formed, signed entry of the record, with `changed` keys replacing its own."""
    return {**{"rule": rule, "scope": scope, "count": count, "reason": "a synthetic ground for the test",
               "bounded_by": "a synthetic element, which is no real part", "accepted_by": "test-owner",
               "accepted_on": "2026-11-01"}, **changed}


class Synthetic(unittest.TestCase):
    """A design in a repository of its own, with two nets and the parts R1, R2, TP1 and D1, and a record beside it."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="workmanship-acceptance-")
        self.addCleanup(self.scratch.cleanup)
        self.root = self.scratch.name
        self.variables = {"MAINS": "none", "NOT_FOR_MANUFACTURE": "true", "WORK_DETOUR_RATIO": "1.3"}
        self.tracked = [PROJECT, LAYOUT]
        self.write(LAYOUT, board_fixtures.layout([
            board_fixtures.footprint("R1", 10, 10, [board_fixtures.pad(1, 0, 0, "/NET_A", "passive")]),
            board_fixtures.footprint("R2", 30, 10, [board_fixtures.pad(1, 0, 0, "/NET_B", "passive")]),
            board_fixtures.footprint("TP1", 10, 30, [board_fixtures.pad(1, 0, 0, "/NET_B", "passive")]),
            board_fixtures.footprint("D1", 30, 30, [board_fixtures.pad(1, 0, 0, "/NET_A", "passive")])]))

    def write(self, path: str, text: str) -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    RULES = f"{FOLDER}/board.kicad_dru"

    def region_rules(self, *names, extra="") -> None:
        """The design's rules file, tracked, holding a floorplan region rule for each of `names` in the form the floorplan gives."""
        text = "(version 1)\n" + "".join(
            f'(rule "{name}"\n\t(condition "A.Type == \'Footprint\' && A.intersectsArea(\'{name.split()[0].lower()}\') && '
            f'A.Reference != \'U9\'")\n\t(constraint disallow footprint))\n' for name in names) + extra
        self.write(self.RULES, text)
        if self.RULES not in self.tracked:
            self.tracked.append(self.RULES)

    def record(self, entries, **top) -> None:
        """The record as written beside the design, tracked; JSON is YAML."""
        self.write(RECORD, json.dumps({"accepted_workmanship": entries, "synthetic": True, **top}))
        if RECORD not in self.tracked:
            self.tracked.append(RECORD)

    def judge(self, lines, entries=None, **top):
        """(the violations left, the ACCEPTED report lines) of `lines` against a record of `entries`, none written when None."""
        if entries is not None:
            self.record(entries, **top)
        self.write(PROJECT, json.dumps({"text_variables": self.variables}))
        accepted: list = []
        left = board_check.judge_accepted_workmanship(YAML, board_check.Repository(self.root, self.tracked),
                                                      board_check.Design(PROJECT), TODAY, list(lines), accepted)
        return left, accepted

    def read(self, entries=None, **top):
        if entries is not None:
            self.record(entries, **top)
        self.write(PROJECT, json.dumps({"text_variables": self.variables}))
        return board_check.load_workmanship_acceptance(YAML, self.root, board_check.Repository(self.root, self.tracked),
                                                       board_check.Design(PROJECT),
                                                       self.variables.get("NOT_FOR_MANUFACTURE") == "true")

    def failures(self, left):
        return [v for v in left if v.rule == "workmanship_acceptance"]
