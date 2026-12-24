"""What can be held of the serial port check without the target's binary: the
speed setting it passes, the published edge figures its findings quote, the
crystal frequency it works the port's kernel clock out from, and the pins it reads the port and its
chip selects on. What the artefact applies is judged in the emulation tier.

Each departure is seeded into a copy of the figures, the build configuration or
the pin allocation record.
"""

from __future__ import annotations

import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import check_serial_bus_settings as check  # noqa: E402
import unit_reads  # noqa: E402

judged = check.judged

#: The figures as read from DS12110 Rev 11, Table 53 (rev Y) and Table 150 (rev
#: V), Output timing characteristics (HSLV OFF): tr/tf, C=10 pF, 2.7 V to 3.6 V,
#: maximum, for speed settings 00, 01, 10 and 11. The two tables agree.
PUBLISHED_NS = {0: 10.0, 1: 2.8, 2: 1.8, 3: 1.5}


UNIT_READS = {
    "paths": ["firmware/platformio.ini", "hardware/sunbeam-em7000/main-board/pin-allocation.yaml"],
    "products": ["unit-declarations"],
    "tools": ["python"],
}


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class _Seeded(unittest.TestCase):
    """Copies of the build configuration and the pin allocation record to alter."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.build_path = os.path.join(directory.name, "platformio.ini")
        self.record_path = os.path.join(directory.name, "pin-allocation.yaml")
        shutil.copyfile(check.BUILD, self.build_path)
        shutil.copyfile(check.PIN_RECORD, self.record_path)

    def alter(self, path, old, new):
        text = read(path)
        self.assertEqual(1, text.count(old), "%r is not there once to seed over" % old)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace(old, new))

    def figures(self, change):
        figures = copy.deepcopy(judged.EDGE_FIGURES)
        change(figures)
        return check.figure_findings(figures, judged.DATASHEET, judged.TABLES, judged.TABLE_TITLE)

    def run_check(self, *arguments):
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "check_serial_bus_settings.py"), *arguments],
            capture_output=True, text=True, timeout=120)


class TheCitedFiguresAreThePublishedOnes(_Seeded):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_each_speed_setting_carries_the_published_maximum_at_the_lightest_load(self):
        self.assertEqual(PUBLISHED_NS, {s: f["max_edge_ns"] for s, f in judged.EDGE_FIGURES.items()})
        self.assertEqual([], check.figure_findings(
            judged.EDGE_FIGURES, judged.DATASHEET, judged.TABLES, judged.TABLE_TITLE))
        self.assertIn("DS12110 Rev 11", judged.DATASHEET)
        self.assertEqual(("Table 53", "Table 150"),
                         tuple(" ".join(t.split()[:2]) for t in judged.TABLES))
        self.assertEqual("Low", judged.EDGE_FIGURES[judged.LOW_SPEED]["setting"])
        self.assertEqual(4000000, judged.CLOCK_LIMIT_HZ)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_figure_missing_uncited_or_out_of_order_fails(self):
        cases = {
            "no figure": lambda f: f.pop(1),
            "no edge time": lambda f: f[0].update(max_edge_ns="10 ns"),
            "a zero figure": lambda f: f[2].update(max_edge_ns=0),
            "the speed bits not named": lambda f: f[1].update(row=f[1]["row"].replace("speed 01,", "speed 1,")),
            "a heavier load row": lambda f: f[0].update(row=f[0]["row"].replace("C=10 pF", "C=50 pF")),
            "the low supply range": lambda f: f[0].update(
                row=f[0]["row"].replace("2.7 V<=VDD<=3.6 V", "1.62 V<=VDD<=2.7 V")),
            "a faster setting with a slower edge": lambda f: f[1].update(max_edge_ns=12.0),
            "a setting the part does not offer": lambda f: f.update({4: dict(f[3])}),
        }
        for name, change in cases.items():
            with self.subTest(seeded=name):
                self.assertNotEqual([], self.figures(change))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_citation_of_another_sheet_or_table_fails(self):
        self.assertTrue(check.figure_findings(
            judged.EDGE_FIGURES, "DS12110 Rev 7", judged.TABLES, judged.TABLE_TITLE))
        self.assertTrue(check.figure_findings(
            judged.EDGE_FIGURES, judged.DATASHEET, judged.TABLES[:1], judged.TABLE_TITLE))
        self.assertTrue(check.figure_findings(
            judged.EDGE_FIGURES, judged.DATASHEET, judged.TABLES,
            "Output timing characteristics (HSLV ON)"))


def observation(speeds=(), option=0, prescaler=1):
    """A synthetic register observation: the port's clock on an 8 MHz crystal
    divided by 2 << prescaler, every pin at Low except those named in speeds."""
    ospeedr = 0
    for pin, speed in speeds:
        ospeedr |= speed << (2 * pin[1])
    return {"registers": {
        "GPIOC.OSPEEDR": ospeedr,
        "SYSCFG.CCCSR": option,
        "RCC.CR": judged.RCC_CR_HSERDY,
        "RCC.D1CCIPR": judged.CKPERSEL_HSE << judged.CKPERSEL_SHIFT,
        "RCC.D2CCIP1R": judged.SPI123SEL_PER_CK << judged.SPI123SEL_SHIFT,
        "SPI3.CFG1": prescaler << judged.CFG1_MBR_SHIFT,
    }}


class TheVerdictIsTheSpeedSettingAndTheClock(unittest.TestCase):
    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C4: The firmware's check of its SPI3 configuration decides on the output speed setting itself: it fails a configuration whose SCK or MOSI output is at any speed setting other than Low, one with the high-speed-at-low-voltage option on, and one whose port clock, judged as the kernel clock over the prescaler, is above 4 MHz or is taken from the phase-locked loop, naming each failure in its report and failing by exit status, while the shipped configuration passes; no edge-time threshold decides its verdict.
    def test_the_low_setting_at_2_mhz_and_at_4_mhz_passes(self):
        for prescaler in (1, 0):
            with self.subTest(prescaler=prescaler):
                self.assertEqual([], judged.setting_findings(observation(prescaler=prescaler), 8000000))

    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C4: The firmware's check of its SPI3 configuration decides on the output speed setting itself: it fails a configuration whose SCK or MOSI output is at any speed setting other than Low, one with the high-speed-at-low-voltage option on, and one whose port clock, judged as the kernel clock over the prescaler, is above 4 MHz or is taken from the phase-locked loop, naming each failure in its report and failing by exit status, while the shipped configuration passes; no edge-time threshold decides its verdict.
    def test_every_other_speed_setting_on_the_clock_or_data_output_fails(self):
        for name, pin in judged.JUDGED_PINS.items():
            for speed, setting in ((1, "Medium"), (2, "High"), (3, "Very high")):
                with self.subTest(pin=name, speed=setting):
                    found = judged.setting_findings(observation([(pin, speed)]), 8000000)
                    self.assertEqual(1, len(found))
                    self.assertTrue(found[0].startswith(
                        "edge: %s (PC%d) is at the %s speed setting, not the Low setting; "
                        % (name, pin[1], setting)), found[0])

    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C4: The firmware's check of its SPI3 configuration decides on the output speed setting itself: it fails a configuration whose SCK or MOSI output is at any speed setting other than Low, one with the high-speed-at-low-voltage option on, and one whose port clock, judged as the kernel clock over the prescaler, is above 4 MHz or is taken from the phase-locked loop, naming each failure in its report and failing by exit status, while the shipped configuration passes; no edge-time threshold decides its verdict.
    def test_the_verdict_does_not_move_with_the_published_edge_figures(self):
        slow = {s: dict(f, max_edge_ns=100.0) for s, f in judged.EDGE_FIGURES.items()}
        fast = {s: dict(f, max_edge_ns=0.1) for s, f in judged.EDGE_FIGURES.items()}
        pin = judged.JUDGED_PINS["SCK"]
        for name, figures in (("all slow", slow), ("all fast", fast)):
            with self.subTest(figures=name), mock.patch.object(judged, "EDGE_FIGURES", figures):
                self.assertEqual([], judged.setting_findings(observation(), 8000000))
                self.assertEqual(1, len(judged.setting_findings(observation([(pin, 1)]), 8000000)))

    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C4: The firmware's check of its SPI3 configuration decides on the output speed setting itself: it fails a configuration whose SCK or MOSI output is at any speed setting other than Low, one with the high-speed-at-low-voltage option on, and one whose port clock, judged as the kernel clock over the prescaler, is above 4 MHz or is taken from the phase-locked loop, naming each failure in its report and failing by exit status, while the shipped configuration passes; no edge-time threshold decides its verdict.
    def test_the_high_speed_at_low_voltage_option_and_a_clock_above_4_mhz_fail(self):
        found = judged.setting_findings(observation(option=judged.CCCSR_HSLV), 8000000)
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].startswith("edge: the high-speed-at-low-voltage option is on"))
        self.assertEqual(["clock: the port runs at 5e+06 Hz, above 4000000 Hz"],
                         judged.setting_findings(observation(prescaler=0), 10000000))


class TheCrystalIsTheBuildsDeclaration(_Seeded):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_check_works_from_the_crystal_the_target_build_declares(self):
        self.assertEqual([], check.crystal_findings())
        self.assertEqual(check.check_converter_settings.build_crystal_hz(check.BUILD),
                         [judged.declared_crystal_hz()])
        self.alter(self.build_path, "-D HSE_VALUE=8000000UL", "-D HSE_VALUE=16000000UL")
        self.assertEqual(16000000, judged.declared_crystal_hz(self.build_path))
        self.assertEqual([], check.crystal_findings(self.build_path))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_build_declaring_no_crystal_or_two_fails(self):
        for new in ("", "-D HSE_VALUE=8000000UL -D HSE_VALUE=25000000UL"):
            with self.subTest(declared=new):
                self.setUp()
                self.alter(self.build_path, "-D HSE_VALUE=8000000UL", new)
                self.assertIsNone(judged.declared_crystal_hz(self.build_path))
                found = check.crystal_findings(self.build_path)
                self.assertEqual(1, len(found))
                self.assertTrue(found[0].startswith("crystal: "))


class TheCheckedPinsAreTheBoardsPins(_Seeded):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_pins_and_selects_read_are_the_pin_allocation_records(self):
        self.assertEqual([], check.pin_findings())
        self.assertEqual(("C", 10), judged.JUDGED_PINS["SCK"])
        self.assertEqual(("C", 12), judged.JUDGED_PINS["MOSI"])

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_pin_the_record_moves_or_drops_fails(self):
        self.alter(self.record_path, "controller_pin: PC12", "controller_pin: PC3")
        self.assertEqual(["pins: the check reads spi3_mosi on PC12, the pin allocation record gives PC3"],
                         check.pin_findings(self.record_path))
        self.setUp()
        self.alter(self.record_path, "channel: amc_cs", "channel: amc_select")
        self.assertEqual(["pins: the pin allocation record has no amc_cs, which the check reads on PA15"],
                         check.pin_findings(self.record_path))


class TheCheckReportsInTextAndByExitStatus(_Seeded):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_inputs_as_they_stand_pass_with_exit_status_zero(self):
        self.assertEqual([], check.findings())
        completed = self.run_check()
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("serial port check inputs: no finding\n", completed.stdout)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C4: The firmware's check of its SPI3 configuration decides on the output speed setting itself: it fails a configuration whose SCK or MOSI output is at any speed setting other than Low, one with the high-speed-at-low-voltage option on, and one whose port clock, judged as the kernel clock over the prescaler, is above 4 MHz or is taken from the phase-locked loop, naming each failure in its report and failing by exit status, while the shipped configuration passes; no edge-time threshold decides its verdict.
    def test_a_finding_is_printed_and_exits_one(self):
        self.alter(self.record_path, "controller_pin: PC10", "controller_pin: PC9")
        completed = self.run_check("--record", self.record_path)
        self.assertEqual(1, completed.returncode)
        self.assertEqual(
            "serial port check inputs: 1 findings\n"
            "pins: the check reads spi3_sck on PC10, the pin allocation record gives PC9\n",
            completed.stdout)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_round_runs_this_check_for_a_change_to_what_it_reads(self):
        # This test module is the unit that runs the check, so its declared inputs hold what the check reads.
        unit = os.path.relpath(os.path.abspath(__file__), check.REPOSITORY).replace(os.sep, "/")
        inputs = unit_reads.inputs_of(check.REPOSITORY, unit)
        for path in (check.BUILD, check.PIN_RECORD, judged.__file__):
            relative = os.path.relpath(os.path.abspath(path), check.REPOSITORY).replace(os.sep, "/")
            with self.subTest(path=relative):
                self.assertIn(relative, inputs)


if __name__ == "__main__":
    unittest.main()
