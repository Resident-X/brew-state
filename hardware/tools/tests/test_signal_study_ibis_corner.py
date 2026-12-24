#!/usr/bin/env python3
"""The main board's signal study grades the SPI3 overshoot on the controller maker's driver model.

`signal-study/ibis-low-speed.yaml` and `ibis-fastest-speed.yaml` record what was read from the maker's IBIS file at the pin
speed the firmware sets and at the fastest the controller has, and the driver corner worked out from each. These tests hold
the corners to the figures read, the committed decks to the corners and to the damping resistors, and the study's verdict and
quoted figures to the committed figures. No tool is run: the nightly re-run holds the figures to the scripts.
"""

from __future__ import annotations

import json
import os
import re
import unittest

import yaml

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
BOARD = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")
STUDY = os.path.join(BOARD, "signal-study")
HEIGHTS = ("0.07", "0.10", "0.20")
PINS = {"sck": ("U620.12", "U621.12"), "mosi": ("U620.11", "U621.11")}
PADS = {"sck": "R610.1", "mosi": "R611.1"}
LIMIT_V = 0.3
DAMPING_OHM = 68.0     # R655 and R656, at the head of the clock and data branches to the temperature converters
DAMPING = {"sck": "r655", "mosi": "r656"}
# the maker's driver corners: the prefix of their decks, the name their figures carry and their record
CORNERS = {"ibis": "ibis-low-speed.yaml", "fastest": "ibis-fastest-speed.yaml"}


UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/main-board/signal-study.md",
        "hardware/sunbeam-em7000/main-board/signal-study/citers.md",
        "hardware/sunbeam-em7000/main-board/signal-study/conditions.yaml",
        "hardware/sunbeam-em7000/main-board/signal-study/decks/*",
        "hardware/sunbeam-em7000/main-board/signal-study/figures.json",
        "hardware/sunbeam-em7000/main-board/signal-study/ibis-fastest-speed.yaml",
        "hardware/sunbeam-em7000/main-board/signal-study/ibis-low-speed.yaml",
    ],
    "tools": [
        "python",
    ],
}


def text_of(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


def record(corner="ibis"):
    return yaml.safe_load(text_of(STUDY, CORNERS[corner]))


def figures():
    return json.loads(text_of(STUDY, "figures.json"))


def worst(found, signal, nodes, corner="ibis"):
    """The worst overshoot or undershoot at these nodes, every height and both clamp cases present or a KeyError."""
    return max(found[f"{signal}.h{h}.{corner}.clamp{c}.{node}.{kind}_v"]
               for h in HEIGHTS for c in (0, 1) for node in nodes for kind in ("overshoot", "undershoot"))


class DriverCornerTest(unittest.TestCase):
    def test_the_driver_corner_follows_from_the_figures_read_from_the_makers_model(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        for name in CORNERS:
            with self.subTest(name):
                read = record(name)
                fastest_20_80 = min(read["ramp"][edge]["max"][1] for edge in ("rising", "falling"))
                self.assertAlmostEqual(fastest_20_80 * 80 / 60, read["driver_corner"]["edge_ns"], places=3)
                near_rail = [read["output_resistance"][side] for side in ("pulldown", "pullup")]
                for side in near_rail:
                    self.assertAlmostEqual(side["v"] / (side["ma"] / 1000), side["ohm"], places=3)
                self.assertEqual(min(side["ohm"] for side in near_rail), read["driver_corner"]["rout_ohm"])
        self.assertEqual(record("fastest")["source_record"], CORNERS["ibis"])
        self.assertLess(record("fastest")["driver_corner"]["edge_ns"], record("ibis")["driver_corner"]["edge_ns"])
        for key in ("downloaded_sha256", "zip_sha256", "ibs_sha256"):
            self.assertRegex(record()["source"][key], r"^[0-9a-f]{64}$")

    def test_the_record_is_a_declared_input_and_the_committed_decks_drive_the_corner_it_gives(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        declared = yaml.safe_load(text_of(STUDY, "conditions.yaml"))["inputs"]
        package = record()["package_pins"]
        for name, file in CORNERS.items():
            self.assertIn(file, declared)
            corner = record(name)["driver_corner"]
            for signal, pin in package.items():
                for h in HEIGHTS:
                    with self.subTest(corner=name, signal=signal, height=h):
                        deck = text_of(STUDY, "decks", f"{name}_{signal}_h{h}.cir")
                        self.assertRegex(deck, rf"(?m)^Vsrc src 0 PULSE\(0 3\.3 5\.0n {corner['edge_ns']}n {corner['edge_ns']}n ")
                        self.assertIn(f"\nRo_drv src drv_die {corner['rout_ohm']}\n", deck)
                        self.assertIn(f"\nLpk_drv drv_die drv_pk {pin['l_nh'] * 1e-9:.4g}\n", deck)
                        self.assertIn(f"\nRpk_drv drv_pk drv {pin['r_ohm']:.4g}\n", deck)

    def test_every_clock_and_data_deck_drives_the_converters_through_the_damping_resistor(self):
        # SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED.C2: An analysis of the board as changed, by the signal study's method for the SPI3 lines, shows the overshoot and the undershoot at the SCK and MOSI pins of both MAX31865 temperature converters are 0.3 V or less, the converter maker's published absolute maximum for its digital pins above DVDD and below ground, at the controller's fastest edge setting and lowest output impedance over the stated dielectric range: the fast corner of the controller maker's IBIS model for that setting, a 0.751 ns edge behind 7.04 ohm with the pin's package, without clamp diodes, at outer dielectric heights of 0.07, 0.10 and 0.20 mm. The study's 1 ns, 15 ohm corner is reported and meets the same limit. The analysis is made with the resistors' value and placement chosen to meet it; the study's section for those inputs is updated to the changed board and states the result, and the simulation deck or script and its inputs are committed with it so the figures can be re-run.

        for prefix in ("", *(f"{name}_" for name in CORNERS)):
            for signal, part in DAMPING.items():
                for h in HEIGHTS:
                    with self.subTest(deck=f"{prefix}{signal}_h{h}"):
                        deck = text_of(STUDY, "decks", f"{prefix}{signal}_h{h}.cir")
                        self.assertIn(f"\nR_{part}a_{part}b {part}a {part}b {DAMPING_OHM}\n", deck)


class VerdictAgreesWithTheFiguresTest(unittest.TestCase):
    def test_the_converters_pins_stay_inside_the_limit_at_the_corner_the_study_closes_on(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        found = figures()
        for signal, pins in PINS.items():
            with self.subTest(signal):
                self.assertLessEqual(worst(found, signal, pins), LIMIT_V, "the study says resolved by analysis and a converter pin is over the limit")

    def test_the_converters_pins_stay_inside_the_limit_at_the_fastest_edge_and_lowest_output_impedance(self):
        # SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED.C2: An analysis of the board as changed, by the signal study's method for the SPI3 lines, shows the overshoot and the undershoot at the SCK and MOSI pins of both MAX31865 temperature converters are 0.3 V or less, the converter maker's published absolute maximum for its digital pins above DVDD and below ground, at the controller's fastest edge setting and lowest output impedance over the stated dielectric range: the fast corner of the controller maker's IBIS model for that setting, a 0.751 ns edge behind 7.04 ohm with the pin's package, without clamp diodes, at outer dielectric heights of 0.07, 0.10 and 0.20 mm. The study's 1 ns, 15 ohm corner is reported and meets the same limit. The analysis is made with the resistors' value and placement chosen to meet it; the study's section for those inputs is updated to the changed board and states the result, and the simulation deck or script and its inputs are committed with it so the figures can be re-run.

        found = figures()
        for signal, pins in PINS.items():
            with self.subTest(signal):
                self.assertLessEqual(worst(found, signal, pins, "fastest"), LIMIT_V)
                swept = max(found[f"{signal}.h{h}.tr1.r15.clamp0.{pin}.{kind}_v"] for h in HEIGHTS for pin in pins for kind in ("overshoot", "undershoot"))
                self.assertLessEqual(swept, LIMIT_V, "the study's 1 ns, 15 ohm corner is over the limit")

    def test_the_study_quotes_the_corners_pin_and_pad_figures(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        found = figures()
        study = text_of(BOARD, "signal-study.md")
        def row(label, nodes):
            cells = [worst(found, signal, nodes[signal], corner) for corner in CORNERS for signal in ("sck", "mosi")]
            return f"| {label} | " + " | ".join(f"{cell:.2f} V" for cell in cells) + " |"
        for label, node in (("MAX31865 pin U620", 0), ("MAX31865 pin U621", 1)):
            self.assertIn(row(label, {signal: pins[node:node + 1] for signal, pins in PINS.items()}), study)
        self.assertIn(row("Pad R610.1 (SCK), R611.1 (MOSI)", {signal: (pad,) for signal, pad in PADS.items()}), study)
        for corner in CORNERS:
            pin = max(worst(found, signal, pins, corner) for signal, pins in PINS.items())
            self.assertIn(f"{pin:.4f} V", study)

    def test_the_pads_before_the_series_parts_have_figures_at_every_swept_corner(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        found = figures()
        study = text_of(BOARD, "signal-study.md")
        cells = []
        for rout in (15, 50):
            for edge in ("1", "2.5", "5", "10"):
                values = [found[f"{signal}.h{h}.tr{edge}.r{rout}.clamp0.{pad}.{kind}_v"]
                          for signal, pad in PADS.items() for h in HEIGHTS for kind in ("overshoot", "undershoot")]
                cells.append(f"{max(values):.2f}")
        self.assertIn("| Pads R610.1, R611.1 (before the 33 ohm) | none | " + " | ".join(cells) + " |", study)

    def test_the_record_of_the_studys_claims_quotes_the_figures_the_study_gives_now(self):
        # SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED.C3: Every live graph node and board record that gives a figure for, or describes, the SCK and MOSI branches to the two MAX31865 temperature converters agrees with the parts fitted and with the redone signal study: none says the branches are unterminated or carry no series resistor, and each overshoot figure and each read-back margin it gives for them is the redone study's. The live statement of the study's figures in the main board's design criteria, the bring-up criterion for the signal readings and the board's traceability record are among them. The study's section states that the analysis settles the overshoot before the board is ordered, so a builder without a scope can rely on the fitted parts, and says what the parts are for. Dated records of what an earlier board or study found stay as they were.
        found = figures()
        claims = text_of(STUDY, "citers.md").split("## Claims added with the maker's driver corner", 1)[1].split("\n### ", 1)[0]
        low, fast = (max(worst(found, signal, pins, corner) for signal, pins in PINS.items()) for corner in ("ibis", "fastest"))
        self.assertIn(f"| Pins U620, U621: worst {low:.4f} V at speed Low and {fast:.4f} V at the fastest speed |", claims)
        chip = {"sck": ("U601.18",), "mosi": ("U601.20",)}
        cells = [max(worst(found, signal, nodes[signal], corner) for signal in PINS)
                 for corner in ("ibis", "fastest") for nodes in (chip, {signal: (pad,) for signal, pad in PADS.items()})]
        self.assertIn("| AMC pins {:.2f} V and pads {:.2f} V at speed Low, {:.2f} V and {:.2f} V at the fastest speed; no re-crossing |".format(*cells), claims)
        swept = {(rout, edge): max(found[f"{signal}.h{h}.tr{edge}.r{rout}.clamp{c}.{pad}.{kind}_v"]
                                   for signal, pad in PADS.items() for h in HEIGHTS for c in (0, 1) for kind in ("overshoot", "undershoot"))
                 for rout in (15, 50) for edge in ("1", "2.5", "5", "10")}
        corner = swept.pop((15, "1"))
        self.assertIn(f"| Swept pad figures: {corner:.2f} V at the 1 ns, 15 ohm corner and {max(swept.values()):.2f} V at every slower or weaker one |", claims)


if __name__ == "__main__":
    unittest.main()
