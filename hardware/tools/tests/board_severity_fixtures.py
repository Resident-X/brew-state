"""The synthetic design, record and entry the severity policy tests are driven on, over the workmanship acceptance fixtures."""

from __future__ import annotations

import json
import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
from board_workmanship_fixtures import FOLDER, PROJECT, RECORD as ACCEPTANCE_RECORD, TODAY, YAML, Synthetic  # noqa: E402

POLICY = f"{FOLDER}/{board_check.SEVERITY_POLICY_NAME}"


def entry(cls="track_angle", severity="WARNING", count=None, **changed) -> dict:
    """A well-formed, signed entry of the policy; an ERROR entry carries no count."""
    base = {"class": cls, "severity": severity, "reason": "a synthetic ground for the test", "accepted_by": "test-owner",
            "accepted_on": "2026-11-01"}
    if severity == "WARNING" or count is not None:
        base["count"] = 2 if count is None else count
    return {**base, **changed}


class Policed(Synthetic):
    def policy(self, entries, path=POLICY, **top):
        """The policy as written beside the design, tracked; JSON is YAML."""
        self.write(path, json.dumps({"severity_policy": entries, "synthetic": True, **top}))
        if path not in self.tracked:
            self.tracked.append(path)

    def run_policy(self, lines, entries=None, acceptance=None, **top):
        """(the violations left, the report lines of warnings and counts, the ACCEPTED lines) of `lines`."""
        if entries is not None:
            self.policy(entries, **top)
        if acceptance is not None:
            self.record(acceptance)
        self.write(PROJECT, json.dumps({"text_variables": self.variables}))
        warnings: list = []
        accepted: list = []
        left = board_check.judge_accepted_workmanship(YAML, board_check.Repository(self.root, self.tracked),
                                                      board_check.Design(PROJECT), TODAY, list(lines), accepted, warnings)
        return left, warnings, accepted

    def read(self, entries=None, **top):
        if entries is not None:
            self.policy(entries, **top)
        self.write(PROJECT, json.dumps({"text_variables": self.variables}))
        return board_check.load_severity_policy(YAML, self.root, board_check.Repository(self.root, self.tracked),
                                                board_check.Design(PROJECT), self.variables.get("NOT_FOR_MANUFACTURE") == "true")

    @staticmethod
    def failures(left):
        return [v for v in left if v.rule == "severity_policy"]

    @staticmethod
    def shown(warnings):
        return [w for w in warnings if w.startswith("WARNING | ")]

    def assertVoid(self, lines, left, warnings):
        """No line became a WARNING and every line stands as a violation beside the policy's own failure."""
        self.assertEqual(warnings, [])
        for line in lines:
            self.assertIn(line.line(), [v.line() for v in left])
        self.assertTrue(self.failures(left), left)
