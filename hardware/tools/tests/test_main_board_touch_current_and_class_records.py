"""The main board's touch-current and bought-part insulation-class records, read as their criteria state them."""
from __future__ import annotations

import math
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
DIVISION = os.path.join(REPO, "docs", "sunbeam-em7000", "controller-board-division.md")


UNIT_READS = {
    "paths": [
        "docs/sunbeam-em7000/controller-board-division.md",
        "hardware/sunbeam-em7000/main-board/circuit-proof.md",
        "hardware/sunbeam-em7000/main-board/open-items.md",
        "hardware/sunbeam-em7000/main-board/schematic-review.md",
    ],
    "tools": [
        "python",
    ],
}


def text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def row(document, start):
    """The one table row of `document` that begins with `start`."""
    rows = [line for line in document.splitlines() if line.startswith(start)]
    assert len(rows) == 1, (start, len(rows))
    return rows[0]


def touch_section():
    """Finding F5 of the circuit proof, from its heading to the next."""
    document = text(os.path.join(BOARD, "circuit-proof.md"))
    begin = document.index("### F5. Touch current")
    return document[begin:document.index("\n### F6.", begin)]


def class_section():
    document = text(DIVISION)
    begin = document.index("\n## The insulation class of the pump opto-triacs")
    return document[begin:document.index("\n## Sources read", begin)]


class TouchCurrentBudget(unittest.TestCase):
    def test_the_budget_is_itemised_by_source_and_its_arithmetic_reproduces_the_estimate(self):
        # SOL-TOUCH-CURRENT-OF-THE-UNEARTHED-LOW-VOLTAGE-SIDE-BROUGHT-UNDER-ITS-LIMIT.C1: A budget table lists each contribution to the touchable low-voltage side's touch current (the Y capacitor of the IRM-20-5 module, the filter parts returning current to the low-voltage side and every other bridging part the estimate counted) with its datasheet figure, its source and its arithmetic at the top of the declared supply span, and a total that equals the earlier estimate of 0.34 mA or whose difference from it is stated. Out of scope is a measurement on the built board.
        section = touch_section()
        for source in ("U301 IRM-20-5", "Mains-side filter parts", "The ten barrier parts", "Any other capacitor"):
            with self.subTest(source=source):
                self.assertIn("| " + source, section)
        module = 0.25 * 253 / 277
        barrier = 10 * 2 * math.pi * 60 * 10e-12 * 253 * 1000
        self.assertAlmostEqual(barrier, 0.0095, places=4)
        self.assertAlmostEqual(module * 1.2 * 1.2 + 0.010, 0.339, places=3)
        self.assertAlmostEqual(module + barrier, 0.238, places=3)
        for figure in ("0.2282 mA", "0.2739 mA", "0.3287 mA", "0.954 uA", "0.339 mA", "0.238 mA", "**0.34 mA**"):
            with self.subTest(figure=figure):
                self.assertIn(figure, section)
        self.assertIn("IRM-20-SPEC 2025-11-21", section)
        for voltage, module_ma, barrier_ma, total in ((253, "0.2283", "0.0080", "0.236"), (244, "0.2202", "0.0077", "0.228"), (230, "0.2076", "0.0072", "0.215")):
            module_value = 0.25 * voltage / 277
            barrier_value = 10 * 2 * math.pi * 50 * 10e-12 * voltage * 1000
            self.assertAlmostEqual(module_value, float(module_ma), places=4)
            self.assertAlmostEqual(barrier_value, float(barrier_ma), delta=0.0001)
            self.assertAlmostEqual(module_value + barrier_value, float(total), places=3)
            self.assertLess(module_value + barrier_value, 0.25)
            for figure in (module_ma + " mA", barrier_ma + " mA", "**" + total + " mA**"):
                with self.subTest(voltage=voltage, figure=figure):
                    self.assertIn(figure, section)
        self.assertIn("| Sourced: U301 IRM-20-5", section)
        self.assertIn("| **Sourced total**", section)
        self.assertIn("pessimistic worst case", section)

    def test_the_total_over_the_limit_is_returned_to_the_owner_with_his_decision_and_the_bring_up_check(self):
        # SOL-TOUCH-CURRENT-OF-THE-UNEARTHED-LOW-VOLTAGE-SIDE-BROUGHT-UNDER-ITS-LIMIT.C2: The budget table recomputed with the chosen fix (a lower-leakage module, less Y capacitance, a different filter or another change it names, with the ground for choosing it) totals no more than 0.25 mA using each part's datasheet maximum at the top of the declared supply span; where no fix does, the item states that and names the limit as the owner's to decide. Out of scope is the verification of the 0.25 mA figure against the standard.
        section = touch_section()
        flat = section.replace("\n", " ")
        self.assertIn("0.09 mA over", section)
        self.assertIn("each is under it, by 0.014 mA at 253 V", flat)
        self.assertIn("No fix is chosen and none is needed on the sourced estimate", section)
        self.assertIn("owner's decisions of 2026-11-29", section)
        self.assertIn("I'm not sure about item 2 but yes restate my acceptance based on this new understanding of how our analysis is concluded under the 0.25mA", section)
        self.assertIn("I agreed to your list, approve and we just try and confirm exact status on power up.", section)
        self.assertIn("the owner decided not to pursue the bond", flat)
        self.assertIn("The low-voltage side stays floating (unearthed) because the machine's purpose is precise sensing", flat)
        self.assertIn("I think we don't need it, we confirmed we are under the 0.25mA and the point of this machine is good sensors like NTC, load cell, pt1000s", flat)
        self.assertIn("an analysis from the maker's maximum and not a measurement", flat)
        self.assertIn("the bond is only one of the options he would have", flat)
        self.assertNotIn("a noted option, not decided", flat)
        self.assertIn("0.35 mA the North American UL/CSA figure", flat)
        self.assertIn("whether the maker's 0.25 mA is a maximum, a typical figure or includes tolerance", flat)
        self.assertIn("a reading above 0.25 mA returns to the owner", flat)
        self.assertIn("a measurement of touch current at bring-up", section)
        self.assertNotIn("open owner decision", section)
        self.assertNotIn("Open after the fix rounds", section)

    def test_the_open_items_state_the_touch_current_against_the_adopted_limit_marked_unverified(self):
        # SOL-TOUCH-CURRENT-OF-THE-UNEARTHED-LOW-VOLTAGE-SIDE-BROUGHT-UNDER-ITS-LIMIT.C3: Every document of the board folder that judges the touch current estimate against 0.75 mA, the open item numbered M24 among them, judges it against 0.25 mA and says the figure is unverified, and a search of the folder for 0.75 mA finds none left applied to the touchable low-voltage side. Out of scope is a document that quotes 0.75 mA as the Class I portable figure for explanation.
        items = text(os.path.join(BOARD, "open-items.md"))
        touch = row(items, "| M24 |")
        self.assertIn("At most 0.25 mA", touch)
        self.assertIn("**unverified**", touch)
        self.assertIn("0.34 mA", touch)
        self.assertIn("0.236 mA at 253 V", touch)
        self.assertIn("I'm not sure about item 2 but yes restate my acceptance", touch)
        self.assertIn("`DEL-HW-BRING-UP.C20`", touch)
        self.assertIn("2026-11-29", touch)
        self.assertNotIn("before the boards are ordered", touch)
        superseded = row(items, "| 4.19 TOUCH-1 |")
        self.assertIn("**Superseded:**", superseded)
        self.assertIn("0.25 mA", superseded)
        self.assertIn("2026-11-29", superseded)
        self.assertNotIn("Open after the fix rounds", items)
        self.assertRegex(items, r"Touch current of the unearthed low-voltage side, 0\.236 mA sourced estimate at 253 V \(50 Hz\) against the adopted 0\.25 mA; 0\.34 mA pessimistic worst case")
        review = text(os.path.join(BOARD, "schematic-review.md"))
        amendment = review[review.index("## Amendment of 2026-11-29"):]
        self.assertIn("0.25 mA", amendment)
        self.assertIn("not yet verified against the standard", amendment)
        self.assertIn("DEL-HW-BRING-UP.C20", amendment)


class InsulationClassOfTheOptocouplers(unittest.TestCase):
    def test_the_pump_opto_triac_class_is_recorded_unsourced_from_the_makers_current_document(self):
        # SOL-BOUGHT-PART-INSULATION-CLASS-OF-THE-OPTO-TRIAC-AND-VOLTAGE-OPTOCOUPLER-CONFIRMED.C1: The record states, for the MOC3052SVM, the safety approval the maker's current document gives, the insulation class it covers and the document's revision and source, and states whether the part is rated for reinforced insulation; a class the document does not give is recorded as unsourced and counts as absent. Out of scope is the part's creepage and clearance.
        section = class_section()
        pump = row(section, "| The pump opto-triacs U701 and U711, MOC3052SVM |")
        self.assertIn("MOC3052M/D, Rev. 4, September 2022", pump)
        self.assertIn("4170 Vrms", pump)
        self.assertIn("VIOTM 6000 V pk", pump)
        self.assertIn("states no insulation class", pump)
        self.assertIn("**Unsourced**", pump)
        self.assertIsNone(re.search(r"\*\*Reinforced\*\*", pump))

    def test_the_voltage_optocoupler_certificate_scope_is_recorded_and_the_part_kept_as_the_owners_accepted_exception(self):
        # SOL-BOUGHT-PART-INSULATION-CLASS-OF-THE-OPTO-TRIAC-AND-VOLTAGE-OPTOCOUPLER-CONFIRMED.C2: The record states, from the maker's published documents, that VDE No. 094722 belongs to the -V option specification (DIN VDE 0884:1992-06) and does not cover the plain LTV-814S-TA1-A bought, and records that part as unsourced for class and owner-accepted, with the owner's decision of 2026-11-29, the exposure accepted (the barrier between mains and the touchable low-voltage side rests on the part's 5 kV test figure with no stated class or creepage) and its mitigation; neither the certifying body nor the maker is asked and the part is not replaced. Out of scope is the choice among replacement parts.
        section = class_section()
        voltage = row(section, "| The voltage optocoupler U602, LTV-814S-TA1-A")
        for fact in ("C108051", "5 000 Vrms", "094722", "-V option", "**Unsourced**"):
            with self.subTest(fact=fact):
                self.assertIn(fact, voltage)
        self.assertIn("does not cover it", voltage)
        flat = section.replace("\n", " ")
        self.assertIn("does not ask the maker for the VDE certificate and does not replace the part", flat)
        self.assertIn("2026-11-29", flat)
        self.assertIn("DEL-HW-BRING-UP.C19", flat)
        items = text(os.path.join(BOARD, "open-items.md"))
        self.assertIn("Lite-On is not asked and no certificate is requested", row(items, "| 2. The LTV-814S states no creepage"))
        self.assertNotIn("Ask Lite-On for the package's creepage", items)


if __name__ == "__main__":
    unittest.main()
