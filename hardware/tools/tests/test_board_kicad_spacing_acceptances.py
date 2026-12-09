#!/usr/bin/env python3
"""The tracked-design tests of spacing and net-pair exceptions, held to the ACCEPTED lines they refuse.

The tests need no KiCad: each runs a tracked-design test with the check's report replaced by synthetic lines.
"""

from __future__ import annotations

import importlib
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))

import board_kicad_fixtures  # noqa: E402
import board_prove  # noqa: E402

TRACKED_DESIGN_TESTS = (
    ("test_board_check_kicad_spacing_exceptions", "test_every_tracked_design_passes_and_none_of_them_holds_an_exception"),
    ("test_board_check_kicad_net_pair_exceptions", "test_every_tracked_design_passes_with_no_net_pair_entry_and_no_seeded_band_row"),
)
SPACING = "ACCEPTED | synthetic | spacing_exception | TST-ENTRY | a synthetic shortfall"
WORKMANSHIP = "ACCEPTED | synthetic | workmanship_acceptance | TST-ENTRY | accepts no spacing_exception"


UNIT_READS = {
    "committed": [
        "hardware/proof/circuit-review-proof/",
        "hardware/proof/gate-proof/",
        "hardware/proof/method-proof/",
        "hardware/proof/record-keys-proof/",
        "hardware/proof/review-proof/",
        "hardware/sunbeam-em7000/heater-wall-board/",
        "hardware/sunbeam-em7000/main-board/",
        "hardware/proof/manufacturer-limits.yaml",
        "hardware/sunbeam-em7000/controller-part.yaml",
        "hardware/sunbeam-em7000/separation-basis.yaml",
    ],
    "tools": [
        "python",
    ],
}


class TheTrackedDesignTestsRefuseOnlySpacingAcceptances(unittest.TestCase):
    def run_over(self, lines):
        """Each tracked-design test run alone, without its module's tool check, over a check that passes printing `lines`."""
        for module, method in TRACKED_DESIGN_TESTS:
            case = importlib.import_module(module).TheExceptionsKeepTheTrackedDesignsPassing(method)
            with self.subTest(module=module), mock.patch.object(board_prove, "check", return_value=(0, lines, "")):
                yield case

    def test_a_spacing_exception_acceptance_fails_each_even_among_workmanship_ones(self):
        # SOL-BOARD-PROOF-TESTS-HOLD-THE-SILK-RULES.C2: The spacing-exception and net-pair-exception tests that hold every tracked design passing fail when a proof design prints an ACCEPTED line of kind spacing_exception, and pass when its only ACCEPTED lines are workmanship acceptances; their assertions that the proof designs' records hold no spacing or net-pair exception are kept. Out of scope: workmanship acceptances' own tests.
        for case in self.run_over([WORKMANSHIP, SPACING]):
            with self.assertRaisesRegex(AssertionError, "TST-ENTRY \\| a synthetic shortfall"):
                case.debug()

    def test_workmanship_acceptances_alone_pass_each(self):
        # SOL-BOARD-PROOF-TESTS-HOLD-THE-SILK-RULES.C2: The spacing-exception and net-pair-exception tests that hold every tracked design passing fail when a proof design prints an ACCEPTED line of kind spacing_exception, and pass when its only ACCEPTED lines are workmanship acceptances; their assertions that the proof designs' records hold no spacing or net-pair exception are kept. Out of scope: workmanship acceptances' own tests.
        for case in self.run_over([WORKMANSHIP, WORKMANSHIP]):
            case.debug()

    def test_only_an_accepted_line_whose_kind_field_is_spacing_exception_is_one(self):
        # SOL-BOARD-PROOF-TESTS-HOLD-THE-SILK-RULES.C2: The spacing-exception and net-pair-exception tests that hold every tracked design passing fail when a proof design prints an ACCEPTED line of kind spacing_exception, and pass when its only ACCEPTED lines are workmanship acceptances; their assertions that the proof designs' records hold no spacing or net-pair exception are kept. Out of scope: workmanship acceptances' own tests.
        others = [WORKMANSHIP, "", "ACCEPTED", "ACCEPTED | synthetic",
                  "ACCEPTED | spacing_exception | workmanship_acceptance | TST-ENTRY | the design's name is the kind",
                  "VIOLATION | synthetic | spacing_exception | TST-ENTRY | a finding is no acceptance"]
        self.assertEqual(board_kicad_fixtures.spacing_acceptances(others + [SPACING]), [SPACING])


if __name__ == "__main__":
    unittest.main()
