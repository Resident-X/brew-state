#!/usr/bin/env python3
"""The pre-order check against KiCad itself, on the throwaway proof design, here the records a design is held to: separation, parts, names, record keys, voltage and pin coverage.

This is one of the files the check's KiCad tests are divided into by topic; the
shared setup, the seeded-fault proof's pooled outcomes and the exclusion of what
needs that proof are in board_kicad_fixtures.py.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_prove  # noqa: E402
from board_kicad_fixtures import load_tests, setUpModule  # noqa: E402,F401
from board_kicad_fixtures import Copy, KICAD_CLI, Proved, outcomes  # noqa: E402



UNIT_READS = {
    "paths": [
        "hardware/proof/gate-proof/gate-proof.kicad_pro",
        "hardware/proof/record-keys-proof/derating-policy.yaml",
    ],
    "committed": [
        "hardware/proof/gate-proof/",
        "hardware/proof/record-keys-proof/",
        "hardware/proof/manufacturer-limits.yaml",
    ],
    "tools": [
        "python",
    ],
}


class Separation(Proved):
    def test_every_separation_failure_fails(self):
        """SOL-HW-BOARD-RULE-CHECK-GATE.C3: The separation basis is a written rule the layout check enforces at no less than the signed figure, and a mains-carrying design without it fails."""
        self.assertCaught(*[fault[0] for fault in board_prove.FAULTS if fault[1].startswith("separation:")])



class Parts(Proved):
    def test_every_parts_failure_fails_and_is_named(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C5: The on-demand seeded-fault proof introduces, into a copy of the throwaway design outside the repository, a part with a wrong value, a part with no LCSC field, a part whose number is absent from the extract, a part the extract shows out of stock, an extract dated later than the day of the check, an entry with a stock that is not a whole number, two entries carrying one catalogue number, two symbols carrying one reference and a placed position the record omits, and requires the check to fail on each and to name it. An extract older than its own limit is not among the seeded faults, since the check does not fail it. The unmodified throwaway design passes, with its power symbols and any multi-unit symbol reported as no position. Out of scope: faults in connectivity or the firmware.
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("parts:")]
        names = {fault[0] for fault in faults}
        for required in ("a part whose value differs from the specification record", "a part with no LCSC field",
                         "a part whose number is absent from the extract", "a part the extract shows out of stock",
                         "an extract dated later than the day of the check",
                         "an extract entry whose stock is not a whole number",
                         "two extract entries carrying one catalogue number", "two symbols carrying one reference",
                         "a placed position the specification record omits"):
            self.assertIn(required, names)
        self.assertEqual({fault[2] for fault in faults}, {"parts_record", "parts_part", "parts_catalogue"})
        self.assertCaught(*names)

    def test_every_none_convention_failure_fails_and_is_named(self):
        # SOL-PRE-ORDER-CHECK-PARTS-WITHOUT-CATALOGUE-NUMBER.C2: The throwaway proof design gains a position stated none in its synthetic record and symbol, which its committed state satisfies. The on-demand seeded-fault proof introduces each failing case of the previous criterion into a copy outside the repository and requires each to be caught.
        required = ("a position stated none whose design field carries a number",
                    "a position stated none in the design where the record has a number",
                    "a position stated none in the record with no LCSC field in the design",
                    "a position stated none whose value differs from the specification record",
                    "a position stated none whose rating differs from the specification record",
                    "a part whose package differs from the specification record")
        self.assertCaught(*required)

    def test_the_unmodified_throwaway_design_passes_the_parts_check(self):
        # SOL-DATED-RECORD-AGE-IS-REFUSED-AT-THE-ORDER-AND-REPORTED-BY-THE-CHECK.C5: The on-demand seeded-fault proof introduces, into a copy of the throwaway design outside the repository, a part with a wrong value, a part with no LCSC field, a part whose number is absent from the extract, a part the extract shows out of stock, an extract dated later than the day of the check, an entry with a stock that is not a whole number, two entries carrying one catalogue number, two symbols carrying one reference and a placed position the record omits, and requires the check to fail on each and to name it. An extract older than its own limit is not among the seeded faults, since the check does not fail it. The unmodified throwaway design passes, with its power symbols and any multi-unit symbol reported as no position. Out of scope: faults in connectivity or the firmware.
        found = outcomes()
        self.assertIn("a part whose value differs from the specification record", found)
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch)
            status, lines = board_prove.check(seed, KICAD_CLI)[:2]
        self.assertEqual(status, 0, lines)
        self.assertEqual([line for line in lines if line.startswith("VIOLATION") and "| parts_" in line], [])



class ControllerPart(Proved):
    def test_every_controller_part_failure_fails_and_is_named(self):
        # SOL-HW-CONTROLLER-MCU-SELECTED.C4: Every tracked board design whose controller part differs from the selected part fails the pre-order board check. A design whose pin allocation names controller pins the selected part does not have also fails. The failure names the rule, the design and the offending part, as the check's other failures do, and it clears only when the design carries the selected part. The selected part is recorded in a record the board check reads, and the keys of that record are defined by an amendment to the design-records decision made in the same change, since the check refuses a key no decision names. The rule extends the existing pre-order board check rather than adding a separate check. It is proven to fail on a seeded fault, and every tracked design passes it. Proof designs marked not for manufacture are exempt only where their synthetic records say so. Out of scope: checks of the firmware's pin assignment, which already compare against the pin allocation record. The record holds the maker's orderable part number, the catalogue number, and the port-pin names the part has, with an optional synthetic marker. The check identifies the controller as every placed part with a port-pin-named pin, and its catalogue-number field must equal the record's. A design that places no such part passes. A design that places one and has no record fails. Each proof design is exempt only through a synthetic record that names its own synthetic controller.
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("controller part:")]
        names = {fault[0] for fault in faults}
        for required in ("a controller whose catalogue number differs from the controller part record",
                         "a controller with no LCSC field",
                         "a pin allocation entry naming a pin the controller part record omits",
                         "a controller part record that does not exist", "a controller part record that cannot be parsed",
                         "a controller part record lacking its catalogue number",
                         "a controller part record holding a key no decision names",
                         "a controller part record listing a pin twice",
                         "a controller part record not marked synthetic in the design's own folder",
                         "a second controller whose catalogue number differs from the controller part record",
                         "a synthetic controller part record applied to a design not marked not for manufacture"):
            self.assertIn(required, names)
        self.assertEqual({fault[2] for fault in faults}, {"controller_part", "controller_record"})
        self.assertCaught(*names)

    def test_each_controller_failure_is_caught_with_the_line_that_names_the_rule_the_design_and_the_part(self):
        # SOL-HW-CONTROLLER-MCU-SELECTED.C4: Every tracked board design whose controller part differs from the selected part fails the pre-order board check. A design whose pin allocation names controller pins the selected part does not have also fails. The failure names the rule, the design and the offending part, as the check's other failures do, and it clears only when the design carries the selected part. The selected part is recorded in a record the board check reads, and the keys of that record are defined by an amendment to the design-records decision made in the same change, since the check refuses a key no decision names. The rule extends the existing pre-order board check rather than adding a separate check. It is proven to fail on a seeded fault, and every tracked design passes it. Proof designs marked not for manufacture are exempt only where their synthetic records say so. Out of scope: checks of the firmware's pin assignment, which already compare against the pin allocation record. The record holds the maker's orderable part number, the catalogue number, and the port-pin names the part has, with an optional synthetic marker. The check identifies the controller as every placed part with a port-pin-named pin, and its catalogue-number field must equal the record's. A design that places no such part passes. A design that places one and has no record fails. Each proof design is exempt only through a synthetic record that names its own synthetic controller.
        found = outcomes()
        for name, words in (("a controller whose catalogue number differs from the controller part record", "gate-proof.kicad_sch U1"),
                            ("a controller with no LCSC field", "gate-proof.kicad_sch U1"),
                            ("a pin allocation entry naming a pin the controller part record omits", "pin-allocation.yaml channel lv_b"),
                            ("a second controller whose catalogue number differs from the controller part record", "gate-proof.kicad_sch U1B")):
            with self.subTest(fault=name):
                caught, evidence = found[name]
                self.assertTrue(caught, evidence)
                self.assertIn(" | controller_part | ", evidence)
                self.assertIn("gate-proof.kicad_pro", evidence)
                self.assertIn(words, evidence)


class TheUnmodifiedProofDesignPassesTheControllerRule(Copy):
    def test_the_throwaway_design_as_committed_passes_with_its_own_synthetic_controller(self):
        # SOL-HW-CONTROLLER-MCU-SELECTED.C4: Every tracked board design whose controller part differs from the selected part fails the pre-order board check. A design whose pin allocation names controller pins the selected part does not have also fails. The failure names the rule, the design and the offending part, as the check's other failures do, and it clears only when the design carries the selected part. The selected part is recorded in a record the board check reads, and the keys of that record are defined by an amendment to the design-records decision made in the same change, since the check refuses a key no decision names. The rule extends the existing pre-order board check rather than adding a separate check. It is proven to fail on a seeded fault, and every tracked design passes it. Proof designs marked not for manufacture are exempt only where their synthetic records say so. Out of scope: checks of the firmware's pin assignment, which already compare against the pin allocation record. The record holds the maker's orderable part number, the catalogue number, and the port-pin names the part has, with an optional synthetic marker. The check identifies the controller as every placed part with a port-pin-named pin, and its catalogue-number field must equal the record's. A design that places no such part passes. A design that places one and has no record fails. Each proof design is exempt only through a synthetic record that names its own synthetic controller.
        status, lines = self.check()
        self.assertEqual(status, 0, lines)
        self.assertEqual([v for v in self.violations(lines) if v[2] in ("controller_part", "controller_record")], [])
        record = self.seed.read("controller-part.yaml")
        self.assertIn("synthetic: true", record)
        self.assertIn("part: \"SYNTHETIC-CTRL\"", record)

    def test_a_synthetic_controller_record_is_refused_for_a_design_not_marked_not_for_manufacture(self):
        # SOL-HW-CONTROLLER-MCU-SELECTED.C4: Every tracked board design whose controller part differs from the selected part fails the pre-order board check. A design whose pin allocation names controller pins the selected part does not have also fails. The failure names the rule, the design and the offending part, as the check's other failures do, and it clears only when the design carries the selected part. The selected part is recorded in a record the board check reads, and the keys of that record are defined by an amendment to the design-records decision made in the same change, since the check refuses a key no decision names. The rule extends the existing pre-order board check rather than adding a separate check. It is proven to fail on a seeded fault, and every tracked design passes it. Proof designs marked not for manufacture are exempt only where their synthetic records say so. Out of scope: checks of the firmware's pin assignment, which already compare against the pin allocation record. The record holds the maker's orderable part number, the catalogue number, and the port-pin names the part has, with an optional synthetic marker. The check identifies the controller as every placed part with a port-pin-named pin, and its catalogue-number field must equal the record's. A design that places no such part passes. A design that places one and has no record fails. Each proof design is exempt only through a synthetic record that names its own synthetic controller.
        self.seed.project(lambda data: data["text_variables"].pop("NOT_FOR_MANUFACTURE"))
        status, lines = self.check()
        self.assertEqual(status, 1, lines)
        rules = {v[2] for v in self.violations(lines) if "controller-part.yaml" in v[3]}
        self.assertEqual(rules, {"controller_record"})


class Names(Proved):
    def test_a_tool_named_net_and_each_unnamed_sheet_fail_by_name_beside_a_pin_nothing_joins(self):
        # SOL-PRE-ORDER-CHECK-REFUSES-TOOL-NAMED-NETS-AND-UNNAMED-SHEETS.C2: Each refusal is shown to fail on a fault seeded for it in a copy of the throwaway design
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("names:")]
        self.assertEqual({fault[2] for fault in faults}, {"tool_named_net", "unnamed_sheet"})
        self.assertGreaterEqual(len([fault for fault in faults if fault[2] == "unnamed_sheet"]), 3)
        net = next(fault for fault in faults if fault[2] == "tool_named_net")
        self.assertEqual(net[6], "unconnected-(")
        self.assertCaught(*[fault[0] for fault in faults])



class NamesRunDirectly(unittest.TestCase):
    def test_the_seeded_net_run_carries_a_pin_nothing_joins_and_names_none_of_them_in_a_failure(self):
        # SOL-PRE-ORDER-CHECK-REFUSES-TOOL-NAMED-NETS-AND-UNNAMED-SHEETS.C2: Each refusal is shown to fail on a fault seeded for it in a copy of the throwaway design
        fault = next(fault for fault in board_prove.FAULTS if fault[2] == "tool_named_net")
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch)
            fault[4](seed)
            status, lines = board_prove.check(seed, KICAD_CLI)[:2]
        self.assertEqual(status, 1, lines)
        self.assertTrue(any("| tool_named_net |" in line for line in lines), lines)
        self.assertTrue(any("Pin not connected" in line for line in lines), "the run seeds no pin nothing joins")
        self.assertEqual([line for line in lines if line.startswith("VIOLATION") and "unconnected-(" in line], [])

    def test_the_proof_fails_a_fault_whose_run_names_what_the_check_must_leave_alone(self):
        # SOL-PRE-ORDER-CHECK-REFUSES-TOOL-NAMED-NETS-AND-UNNAMED-SHEETS.C2: Each refusal is shown to fail on a fault seeded for it in a copy of the throwaway design
        fault = next(fault for fault in board_prove.FAULTS if fault[2] == "tool_named_net")
        spared = (*fault[:6], "Net-(R1-Pad1)")
        caught, evidence = board_prove.prove(spared, KICAD_CLI)
        self.assertFalse(caught)
        self.assertIn("must leave alone", evidence)

    def test_the_unmodified_throwaway_design_passes_the_name_refusals(self):
        # SOL-PRE-ORDER-CHECK-REFUSES-TOOL-NAMED-NETS-AND-UNNAMED-SHEETS.C3: Every tracked design passes the refusals, which run in the build round for board changes and nightly on main
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch)
            status, lines = board_prove.check(seed, KICAD_CLI)[:2]
        self.assertEqual(status, 0, lines)
        self.assertEqual([line for line in lines if "| tool_named_net |" in line or "| unnamed_sheet |" in line], [])



class RecordKeys(Proved):
    def test_a_misspelt_key_in_each_kind_of_record_fails_and_is_named(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("record keys:")]
        self.assertEqual({fault[2] for fault in faults},
                         {"separation_basis", "derating_record", "pin_limits_record", "parts_record"})
        self.assertEqual({board_prove.target_of(fault) for fault in faults}, {board_prove.KEYS_TARGET})
        self.assertCaught(*[fault[0] for fault in faults])



class VoltageRulesProof(Proved):
    def test_each_voltage_rule_fault_is_caught_on_a_copy_of_the_throwaway_design_and_the_committed_design_stays_passing(self):
        # SOL-PRE-ORDER-CHECK-DERATED-VOLTAGE-AND-PIN-LIMITS.C5: The on-demand seeded-fault proof introduces into a copy of a throwaway design, outside the tracked tree, a part whose net exceeds the policy's voltage share of its rating, a position without its class, a position naming a class the policy lacks, a pin whose net exceeds absolute_max_v, a pin whose net falls below absolute_min_v, a pin driven from another domain while its own is unpowered, and an integrated circuit the pin-limit record omits, and requires the check to fail each
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith(("derated voltage:", "pin limits:"))]
        self.assertEqual(len(faults), 9)
        self.assertEqual(sorted(fault[2] for fault in faults), ["derated_voltage"] * 4 + ["pin_limit"] * 5)
        self.assertEqual({board_prove.target_of(fault) for fault in faults}, {board_prove.KEYS_TARGET})
        for words in ("working voltage of 353.553 V", "has no class", "names the class 'ghost'", "can reach 3.3 V, above the pin's absolute_max_v 3",
                      "can fall to 0 V, below the pin's absolute_min_v 0.5", "driven from the domain sense", "omits the integrated circuit U1",
                      "names the class none and the parts specification record gives '50V 0.25W'",
                      "which the part U1 does not have"):
            self.assertTrue(any(words in fault[3] for fault in faults), words)
        self.assertCaught(*[fault[0] for fault in faults])

    def test_a_seeded_fault_names_the_fault_and_the_rule_in_the_proofs_record_of_the_run(self):
        # SOL-PRE-ORDER-CHECK-DERATED-VOLTAGE-AND-PIN-LIMITS.C5: ... the record of each seeded run naming the fault and the rule that caught it
        for fault in board_prove.FAULTS:
            if fault[1].startswith(("derated voltage:", "pin limits:")):
                caught, evidence = outcomes()[fault[0]]
                self.assertTrue(caught, evidence)
                self.assertIn(f" | {fault[2]} | ", evidence)
                self.assertIn(fault[3], evidence)



class RidingDomainsProof(Proved):
    def test_a_divider_part_over_its_share_and_each_malformed_riding_declaration_is_caught_on_a_copy_of_the_throwaway_design(self):
        # SOL-PRE-ORDER-CHECK-DERATED-VOLTAGE-ACROSS-DERIVED-NETS.C3: The seeded-fault proof introduces, into copies of the throwaway proof design, a divider part whose difference exceeds its share and each malformed declaration, and requires each to be caught.
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("riding domains:")]
        self.assertEqual({board_prove.target_of(fault) for fault in faults}, {board_prove.KEYS_TARGET})
        self.assertEqual(sorted(fault[2] for fault in faults), ["derated_voltage"] * 2 + ["pin_limits_record"] * 12)
        for words in ("working voltage of 176.777 V", "rides on mains_line, whose chain ends at mains_line", "has rides_on 'ghost'",
                      "rides_on naming itself", "leads back to itself", "states fraction without rides_on", "states offset_v without rides_on",
                      "both fraction and offset_v", "has fraction 0,", "has fraction 1.5,", "has offset_v 0,", "leaves its figure",
                      "which differs from 176.777", "holds the key 'ride_on'"):
            self.assertTrue(any(words in fault[3] for fault in faults), words)
        self.assertCaught(*[fault[0] for fault in faults])

    def test_a_seeded_riding_fault_names_the_fault_and_the_rule_in_the_proofs_record_of_the_run(self):
        # SOL-PRE-ORDER-CHECK-DERATED-VOLTAGE-ACROSS-DERIVED-NETS.C3: The new keys are shown to fail on seeded faults and are stated in the hardware notes
        for fault in board_prove.FAULTS:
            if fault[1].startswith("riding domains:"):
                caught, evidence = outcomes()[fault[0]]
                self.assertTrue(caught, evidence)
                self.assertIn(f" | {fault[2]} | ", evidence)
                self.assertIn(fault[3], evidence)



class PinCoverageProof(Proved):
    def test_a_pin_left_out_of_a_listed_parts_entry_is_caught_on_a_copy_of_the_throwaway_design_that_spares_its_listed_pins(self):
        # SOL-PRE-ORDER-CHECK-EVERY-CONNECTED-PIN-LISTED.C4: The on-demand seeded-fault proof removes from a copy of a throwaway design, outside the tracked tree, the entry of one connected pin of a listed part that keeps its other pins listed and requires the check to fail it, the record of the seeded run naming the fault and the rule that caught it
        # OBL-VERIFICATION-DISCIPLINE-001.C9: A check is shown to fail on the defect it exists to catch rather than asserted to be capable of it
        # SOL-PRE-ORDER-CHECK-PIN-COVERAGE-PROOF-TEST-COUNTS-THE-FAULTS-IT-SEEDS.C1: The pin-coverage proof's test names each pin-coverage fault the proof seeds, requires the proof to hold exactly those, and requires each to be caught by the rule it names, so a fault added or removed without the test fails the test. Out of scope: the other seeded faults and the rule's own behaviour.
        left_out = "a connected pin of a listed integrated circuit left out of its entry"
        beside_unlisted = "a connected pin of a listed integrated circuit left out beside pins on no net"
        held = {fault[0] for fault in board_prove.FAULTS if fault[1].startswith("pin coverage:")}
        self.assertEqual(held, {left_out, beside_unlisted})
        for name in (left_out, beside_unlisted):
            with self.subTest(fault=name):
                named = [fault for fault in board_prove.FAULTS if fault[0] == name]
                self.assertEqual(len(named), 1)
                self.assertEqual(named[0][2], "pin_limit")
                self.assertCaught(name)
                caught, evidence = outcomes()[name]
                self.assertTrue(caught, evidence)
                self.assertIn(f" | {named[0][2]} | ", evidence)
        fault = next(fault for fault in board_prove.FAULTS if fault[0] == left_out)
        self.assertEqual(board_prove.target_of(fault), board_prove.KEYS_TARGET)
        self.assertEqual(fault[6], "U1 pin 2")
        self.assertCaught(fault[0])
        caught, evidence = outcomes()[fault[0]]
        self.assertTrue(caught, evidence)
        self.assertIn(" | pin_limit | ", evidence)
        self.assertIn("omits U1 pin 1, which is connected on net /LV_A", evidence)
        self.assertIn("C9000005", evidence)



class PinCoverageSparesUnconnectedPins(Proved):
    def test_a_pin_on_no_other_pin_and_no_rail_is_not_failed_beside_a_connected_pin_left_out_and_the_proof_notices_if_it_were(self):
        # SOL-PRE-ORDER-CHECK-EVERY-CONNECTED-PIN-LISTED.C4: ... a pin on no other pin and no rail is shown not to be failed.
        faults = [fault for fault in board_prove.FAULTS if fault[1].startswith("pin coverage:") and "on no other pin" in fault[1]]
        self.assertEqual(len(faults), 1)
        fault = faults[0]
        self.assertEqual(board_prove.target_of(fault), (board_prove.REVIEW_DESIGN, board_prove.REVIEW_NAME))
        self.assertEqual(fault[6], "U4 pin 5")
        self.assertCaught(fault[0])
        caught, evidence = outcomes()[fault[0]]
        self.assertTrue(caught, evidence)
        self.assertIn(" | pin_limit | ", evidence)
        self.assertIn("omits U4 pin 13, which is connected on net /WDI", evidence)
        self.assertNotIn("U4 pin 5", evidence)
        # the same run, told to leave alone the connected pin it does fail, is a missed proof: the spared pin is what the proof watches
        named = (*fault[:6], "U4 pin 13")
        caught, evidence = board_prove.prove(named, KICAD_CLI)
        self.assertFalse(caught)
        self.assertIn("must leave alone", evidence)



class PinCoverageSparesListedPins(unittest.TestCase):
    def test_the_proof_fails_a_run_that_names_the_listed_pin_it_must_leave_alone(self):
        # SOL-PRE-ORDER-CHECK-EVERY-CONNECTED-PIN-LISTED.C4: ... the entry of one connected pin of a listed part that keeps its other pins listed ... requires the check to fail it; the listed pins it keeps are not failed (the pin on no other pin and no rail is shown in PinCoverageSparesUnconnectedPins).
        fault = next(fault for fault in board_prove.FAULTS if fault[1].startswith("pin coverage:"))
        spared = (*fault[:6], "U1 pin 1")
        caught, evidence = board_prove.prove(spared, KICAD_CLI)
        self.assertFalse(caught)
        self.assertIn("must leave alone", evidence)



class TheRecordKeysProofDesignPasses(unittest.TestCase):
    def test_the_record_keys_proof_design_with_every_key_passes_the_check(self):
        # SOL-PRE-ORDER-CHECK-READS-RECORD-KEYS.C1: The check accepts and reads every key the record decisions define, fails one they do not, and is shown to on a seeded copy
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch, *board_prove.KEYS_TARGET)
            for name in ("separation-basis.yaml", "derating-policy.yaml", "pin-limits.yaml", "catalogue-extract.yaml"):
                self.assertIn(name, seed.files)
            status, lines = board_prove.check(seed, KICAD_CLI)[:2]
        self.assertEqual(status, 0, lines)
        self.assertEqual([line for line in lines if line.startswith("VIOLATION")], [])




class TheDeratingExceptionRules(Proved):
    """Each failure of the owner-accepted derating exceptions fails on a fault seeded for it in a throwaway copy of a proof design."""

    #: The seeded faults the proof must hold, each with the rule that must report it and the words its line must carry.
    FAULTS = {
        "an over-limit part with no accepted exception": ("derated_voltage", ("the position R1 sees a working voltage of 353.553 V",)),
        "an accepted exception below the working voltage": ("derated_voltage", ("the position R1 sees", "accepted_exceptions[0] accepts only 300 V")),
        "an unsigned accepted exception": ("derating_exception", ("accepted_exceptions[0] for R1", "is a placeholder")),
        "an accepted exception for no position of the schematic": ("derating_exception", ("names R99", "no position of the design's schematic")),
        "an accepted exception for a part within its limit": ("derating_exception", ("accepts 500 V for R1", "relaxes nothing")),
        "an accepted exception no failure uses": ("derating_exception", ("is used by no failure",)),
        "an accepted exception for one part beside a second over-limit part": ("derated_voltage", ("the position R2 sees",)),
    }

    def test_each_new_failure_is_caught_on_a_seeded_fault_under_the_rule_named_for_it(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-OWNER-ACCEPTED-DERATING-EXCEPTIONS.C5: The on-demand proof seeds into a copy of the proof design an over-limit part with no entry, an entry below the working voltage, an unsigned entry, an entry for no position, an entry for a part within its limit, an entry no failure uses, and an entry for one part beside a second over-limit part, and requires each to fail under its rule, the design itself passing first. Faults of the other rules are out of scope.
        self.assertCaught(*self.FAULTS)
        found = outcomes()
        for name, (rule, words) in self.FAULTS.items():
            with self.subTest(fault=name):
                fields = found[name][1].split(" | ")
                self.assertEqual((fields[1], fields[2]), (board_prove.KEYS_TARGET[0] + "/" + board_prove.KEYS_TARGET[1] + ".kicad_pro", rule))
                for word in words:
                    self.assertIn(word, found[name][1])
                self.assertEqual([entry[2] for entry in board_prove.FAULTS if entry[0] == name], [rule])

    def test_the_seeded_row_for_a_second_part_leaves_the_excused_part_alone(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-OWNER-ACCEPTED-DERATING-EXCEPTIONS.C5: The on-demand proof seeds into a copy of the proof design an over-limit part with no entry, an entry below the working voltage, an unsigned entry, an entry for no position, an entry for a part within its limit, an entry no failure uses, and an entry for one part beside a second over-limit part, and requires each to fail under its rule, the design itself passing first. Faults of the other rules are out of scope.
        caught, evidence = outcomes()["an accepted exception for one part beside a second over-limit part"]
        self.assertTrue(caught, evidence)
        self.assertNotIn("the position R1 sees", evidence)
        fault = next(entry for entry in board_prove.FAULTS if entry[0].endswith("beside a second over-limit part"))
        caught, evidence = board_prove.prove((*fault[:6], "the position R2 sees"), KICAD_CLI)
        self.assertFalse(caught)
        self.assertIn("must leave alone", evidence)


class TheDeratingExceptionRowsOfTheProof(unittest.TestCase):
    """The rows the proof holds for the owner-accepted derating exceptions, read without running it."""

    def test_the_proof_holds_a_row_for_each_of_the_seven_faults_and_leaves_the_other_rules_their_rows(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-OWNER-ACCEPTED-DERATING-EXCEPTIONS.C5: The on-demand proof seeds into a copy of the proof design an over-limit part with no entry, an entry below the working voltage, an unsigned entry, an entry for no position, an entry for a part within its limit, an entry no failure uses, and an entry for one part beside a second over-limit part, and requires each to fail under its rule, the design itself passing first. Faults of the other rules are out of scope.
        rows = [fault for fault in board_prove.FAULTS if fault[1].startswith("derating exceptions:")]
        self.assertEqual(sorted(fault[0] for fault in rows), sorted(TheDeratingExceptionRules.FAULTS))
        self.assertEqual(len(rows), 7)
        self.assertEqual(sorted(fault[2] for fault in rows), ["derated_voltage"] * 3 + ["derating_exception"] * 4)
        self.assertEqual({board_prove.target_of(fault) for fault in rows}, {board_prove.KEYS_TARGET})
        self.assertEqual(len([fault for fault in board_prove.FAULTS if fault[1].startswith(("derated voltage:", "pin limits:"))]), 9)
        self.assertEqual(len([fault for fault in board_prove.FAULTS if fault[1].startswith("riding domains:")]), 14)

    def test_the_tracked_record_keys_proof_design_is_not_edited_for_the_optional_key(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-OWNER-ACCEPTED-DERATING-EXCEPTIONS.C5: The on-demand proof seeds into a copy of the proof design an over-limit part with no entry, an entry below the working voltage, an unsigned entry, an entry for no position, an entry for a part within its limit, an entry no failure uses, and an entry for one part beside a second over-limit part, and requires each to fail under its rule, the design itself passing first. Faults of the other rules are out of scope.
        with open(os.path.join(board_prove.REPO, "hardware", "proof", "record-keys-proof", "derating-policy.yaml"), encoding="utf-8") as handle:
            self.assertNotIn("accepted_exceptions", handle.read())


class ASignedDeratingExceptionPassesOnTheProofDesign(unittest.TestCase):
    def test_a_signed_entry_for_the_over_limit_part_passes_the_design_and_is_reported_as_accepted(self):
        # SOL-PRE-ORDER-CHECK-JUDGES-OWNER-ACCEPTED-DERATING-EXCEPTIONS.C2: a position whose working voltage exceeds its limit passes when its entry is signed and its accepted_v is no less than that working voltage, and the check prints an ACCEPTED line.
        def layout_rating(tree):
            for prop in board_prove.sexpr.children(board_prove.footprint(tree, "R1"), "property"):
                if len(prop) > 2 and prop[1] == "Rating":
                    prop[2] = board_prove.sexpr.Quoted("100V")
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            seed = board_prove.prepare(scratch, *board_prove.KEYS_TARGET)
            board_prove.resistor_over_its_rating(seed)
            seed.layout(layout_rating)
            board_prove.derating_exceptions(board_prove.derating_entry("R1", 400))(seed)
            status, lines = board_prove.check(seed, KICAD_CLI)[:2]
        self.assertEqual(status, 0, lines)
        self.assertEqual([line for line in lines if line.startswith("VIOLATION")], [])
        accepted = [line for line in lines if line.startswith("ACCEPTED") and "| derating_exception |" in line]
        self.assertEqual(len(accepted), 1, lines)
        for words in ("accepted_exceptions[0]", "R1", "353.553 V", "80 V", "400 V", "a synthetic ground"):
            self.assertIn(words, accepted[0])


class TheProjectFilesNetClassesAreResolvedByKiCad(unittest.TestCase):
    """SOL-HW-BOARD-RULE-CHECK-GATE.C3: The separation basis is a written rule the layout check enforces at no less than the signed figure, and a mains-carrying design without it fails.

    The project file's Mains nets are read as KiCad resolves its assignments
    and patterns, for every net name given, whether or not any copper carries it.
    """

    def test_assignments_and_patterns_resolve_as_kicad_matches_them(self):
        with open(os.path.join(board_prove.REPO, board_prove.DESIGN, "gate-proof.kicad_pro"), encoding="utf-8") as handle:
            project = json.load(handle)
        settings = project["net_settings"]
        settings["netclass_assignments"] = {"/GHOST": "Mains", "/LV_A": ["Default", "Mains"], "/LV_B": "Default"}
        settings["netclass_patterns"].append({"netclass": "Mains", "pattern": "/re_[0-9]+"})
        names = {"/MAINS_L", "/MAINS_N", "/mains_l", "/LV_A", "/LV_B", "/GHOST", "/re_12", "/RE_12", 'odd "name"'}
        with tempfile.TemporaryDirectory(prefix="board-test-") as scratch:
            path = os.path.join(scratch, "p.kicad_pro")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(project, handle)
            found, why = board_check.project_mains(KICAD_CLI, scratch, path, names, "test")
            self.assertEqual(found, {"/MAINS_L", "/MAINS_N", "/LV_A", "/GHOST", "/re_12"}, why)
            settings["netclass_assignments"], settings["netclass_patterns"] = None, []
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(project, handle)
            self.assertEqual(board_check.project_mains(KICAD_CLI, scratch, path, names, "test2"), (set(), ""))
