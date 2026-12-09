"""The converter resolution and settling record: what it covers, its arithmetic, its settings,
its staleness check and its verdicts.

The arithmetic is exercised on synthetic channels, figures and constants. The staleness
check is exercised on a copy of the files the record is computed from, because what it
has to notice is a change to those files.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import converter_resolution as tool  # noqa: E402
import unit_reads  # noqa: E402

REPOSITORY = tool.REPOSITORY
SCRIPT = os.path.join(TOOLS, "converter_resolution.py")


UNIT_READS = {
    "paths": ["docs/sunbeam-em7000/converter-resolution-and-settling.json", "docs/sunbeam-em7000/converter-resolution-and-settling.md", "firmware/src/control/control.h", "hardware/sunbeam-em7000/main-board/controller-input-map.yaml", "hardware/sunbeam-em7000/main-board/parts-specification.yaml", "hardware/sunbeam-em7000/main-board/pin-allocation.yaml", "hardware/sunbeam-em7000/main-board/circuit-proof/C_front_end_constants.py", "hardware/sunbeam-em7000/main-board/circuit-proof/C_gen_sheets.py"],
    "products": ["unit-declarations"],
    "tools": ["python"],
}


def read(relative: str, root: str = REPOSITORY) -> str:
    with open(os.path.join(root, relative), encoding="utf-8") as handle:
        return handle.read()


def constants(**changes) -> types.SimpleNamespace:
    """Synthetic front-end constants, round numbers chosen so the arithmetic can be followed."""
    values = dict(
        CADC=4e-12, NBITS=16, VDDA_MAX=3.6, SOURCE_HZ=8e6, TS_CYC=810.5, FADC=1.0e6, FADC_MAX=1.0e6,
        REPEAT_MIN_S=5e-3, RAIN_REVY=50e3, RAIN_REVV=170.0, R_HI=1.0, C_LO=1.0, C_HI=1.0, TOL_R=0.0, TCR=0.0, T_REF=25.0, T_HOT=70.0, TOL_C=0.0, TC_C=0.0,
        CONTROLLER_PART="STM32H743VIT6", PACKAGE_FAMILY="LQFP", PACKAGE_PINS=100, FRONT_END_PARTS=(),
        OVERSAMPLING="none", AVERAGING="none", CONVERSION_ORDERING="any", DISCARDED_CONVERSION="none",
        WAIT_BEFORE_SAMPLING="none", IO_ANALOG_SWITCH_BOOSTER="enabled", VOLTAGE_REFERENCE_BUFFER="off",
        INTERNAL_CALIBRATION="run",
    )
    values.update(changes)
    return types.SimpleNamespace(**values)


def cell(net: str, kind: str = "scaled", top=10e3, bottom=20e3, series=1e3, cap=47e-9) -> dict:
    return dict(net=net, kind=kind, refs=("R901", "C901"), top=top,
                bottom=None if kind == "thermistor" else bottom, series=series, cap=cap)


def entry(channel: str, net: str, pin: str) -> dict:
    return dict(channel=channel, net=net, controller_pin=pin)


INPUTS = {"ADC_CHANNEL_1": ["PA1"], "ADC_CHANNEL_2": ["PA2"]}


def wired_synthetic(*cells: dict) -> list[dict]:
    return [
        dict(channel=f"tst_{index}", net=item["net"], pin=f"PA{index + 1}", converter_input=f"ADC_CHANNEL_{index + 1}", cell=item)
        for index, item in enumerate(cells)
    ]


class Copy:
    """A tree holding only the files the record is computed from and the record itself."""

    def __init__(self, case: unittest.TestCase):
        directory = tempfile.TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        self.root = directory.name
        for relative in [path for path, _ in tool.PINNED] + [tool.RECORD, tool.DATA]:
            target = os.path.join(self.root, relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(REPOSITORY, relative), target)

    def edit(self, relative: str, old: str, new: str) -> None:
        text = read(relative, self.root)
        if old not in text:
            raise AssertionError(f"{old!r} is not in {relative}")
        with open(os.path.join(self.root, relative), "w", encoding="utf-8") as handle:
            handle.write(text.replace(old, new, 1))

    def run(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, SCRIPT, "--root", self.root, *arguments], capture_output=True, text=True, timeout=60
        )


def committed() -> dict:
    return json.loads(read(tool.DATA))


class EveryConverterChannelIsAnalysed(unittest.TestCase):
    def test_the_committed_record_covers_exactly_the_channels_the_board_records_wire_to_the_converter(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        # Joined here independently of the tool: the pins of the converter-input map against the allocation record's text.
        mapped = set(re.findall(r"(?m)^\s+controller_pin: (P[A-K][0-9]+)", read(tool.INPUT_MAP)))
        allocated = set(re.findall(r"(?m)^\s+controller_pin: (P[A-K][0-9]+)", read(tool.ALLOCATION)))
        wired = mapped & allocated
        self.assertTrue(wired)
        self.assertEqual(wired, set(committed()["channels"]))
        text = read(tool.RECORD)
        table = text[text.index("| Pin | Channel | kick(C_min)"): text.index("Not covered: static errors")]
        self.assertEqual(wired, set(re.findall(r"(?m)^\| (P[A-K][0-9]+) \|", table)))

    def test_a_channel_wired_to_the_converter_with_no_entry_in_the_analysis_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        with self.assertRaisesRegex(tool.Problem, r"tst_b \(net TST_B\) is wired to the converter on PA2"):
            tool.wired_channels([entry("tst_a", "TST_A", "PA1"), entry("tst_b", "TST_B", "PA2")], INPUTS, [cell("TST_A")])

    def test_an_entry_for_a_channel_no_longer_wired_to_the_converter_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        for entries in ([entry("tst_a", "TST_A", "PA1")],
                        [entry("tst_a", "TST_A", "PA1"), entry("tst_b", "TST_B", "PE9")]):
            with self.subTest(entries=entries):
                with self.assertRaisesRegex(tool.Problem, "net TST_B, which is no longer wired"):
                    tool.wired_channels(entries, INPUTS, [cell("TST_A"), cell("TST_B")])

    def test_a_pin_listed_twice_and_a_record_wiring_nothing_are_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        with self.assertRaisesRegex(tool.Problem, "listed twice"):
            tool.wired_channels([entry("tst_a", "TST_A", "PA1"), entry("tst_b", "TST_B", "PA1")], INPUTS,
                                [cell("TST_A"), cell("TST_B")])
        with self.assertRaisesRegex(tool.Problem, "nothing to establish"):
            tool.wired_channels([entry("tst_a", "TST_A", "PE9")], INPUTS, [])

    def test_the_check_fails_on_a_copy_of_the_records_that_wires_one_more_channel_or_one_fewer(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        added = Copy(self)
        added.edit(tool.ALLOCATION, "channels:\n", "channels:\n  - channel: tst_new\n    net: TST_NEW\n    controller_pin: PA1\n")
        result = added.run("--check")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("tst_new (net TST_NEW) is wired to the converter on PA1 and the analysis has no entry", result.stdout)
        removed = Copy(self)
        removed.edit(tool.ALLOCATION, "net: SPARE_AN2\n    controller_pin: PA0", "net: SPARE_AN2\n    controller_pin: PE9")
        result = removed.run("--check")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("SPARE_AN2, which is no longer wired", result.stdout)

    def test_a_new_channel_on_a_pad_the_map_leaves_out_or_on_a_mistyped_pin_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        for pin, words in (("PC2_C", "a converter pad the converter-input map does not list"),
                           ("PC3_C", "a converter pad the converter-input map does not list"),
                           ("PC2", "a converter pad the converter-input map does not list"),
                           ("PA16", "'PA16', which is not a port pin"),
                           ("pa1", "'pa1', which is not a port pin"),
                           ("'PA1 '", "'PA1 ', which is not a port pin")):
            with self.subTest(pin=pin):
                copy = Copy(self)
                copy.edit(tool.ALLOCATION, "channels:\n",
                          f"channels:\n  - channel: tst_new\n    net: TST_NEW\n    controller_pin: {pin}\n")
                before = read(tool.RECORD, copy.root), read(tool.DATA, copy.root)
                for arguments in ((), ("--check",)):
                    result = copy.run(*arguments)
                    self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                    self.assertIn("channel tst_new (net TST_NEW)", result.stdout)
                    self.assertIn(words, result.stdout)
                self.assertEqual(before, (read(tool.RECORD, copy.root), read(tool.DATA, copy.root)))

    def test_a_channel_with_a_front_end_moved_to_a_pin_the_map_does_not_list_is_named(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        with self.assertRaisesRegex(tool.Problem, r"tst_b \(net TST_B\) has a front end and is on PE9, which the "
                                                  "converter-input map does not list"):
            tool.wired_channels([entry("tst_a", "TST_A", "PA1"), entry("tst_b", "TST_B", "PE9")], INPUTS,
                                [cell("TST_A"), cell("TST_B")])
        # A digital channel on a port pin the map does not list is no converter channel.
        wired = tool.wired_channels([entry("tst_a", "TST_A", "PA1"), entry("tst_d", "TST_D", "PE9")], INPUTS, [cell("TST_A")])
        self.assertEqual(["tst_a"], [item["channel"] for item in wired])

    def test_an_entry_that_names_no_pin_and_is_no_connector_rail_is_not_a_pass(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        for line in ("    controler_pin: PA1\n", "    controller_pin:\n"):
            with self.subTest(line=line):
                copy = Copy(self)
                copy.edit(tool.ALLOCATION, "channels:\n", "channels:\n  - channel: tst_new\n    net: TST_NEW\n" + line)
                result = copy.run("--check")
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn("entry 1 has no usable 'controller_pin'", result.stderr)

    def test_the_worst_source_is_the_open_sensor_at_the_highest_resistance(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        self.assertEqual((11e3 * 1.02, 10e3 * 1.02), tool.source_resistances(cell("T", "thermistor"), 1.02))
        r_filter, r_header = tool.source_resistances(cell("T"), 1.02)
        self.assertAlmostEqual(21e3 * 1.02, r_filter)
        self.assertAlmostEqual(30e3 * 1.02, r_header)
        for sensor in (0.0, 100.0, 1e4, 1e7):
            connected = ((10e3 + sensor) * 20e3 / (10e3 + sensor + 20e3) + 1e3) * 1.02
            self.assertLess(connected, r_filter)

    def test_the_record_states_the_allowance_it_assumes_for_an_unsourced_sensor_output(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        text = read(tool.RECORD)
        self.assertIn("Conditions of every verdict (allowances", text)
        self.assertIn("a resistance of any value from zero to open", text)
        self.assertIn(f"is at most {tool.HEADER_CAP_ALLOWANCE_F * 1e9:g} nF", text)


class TheResolutionIsTheDatasheetsNoise(unittest.TestCase):
    def test_one_step_is_the_rms_noise_of_the_coarsest_applying_figure(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        figures = [dict(revision="Y", snr_db=80.0), dict(revision="V", snr_db=60.0)]
        stated = tool.resolution(figures, vref=2.0)
        noise = 2.0 / (2 * math.sqrt(2)) / 1000.0
        self.assertIs(figures[1], stated["figure"])
        self.assertAlmostEqual(noise, stated["step_v"], delta=1e-12)
        self.assertAlmostEqual(noise, stated["noise_v_rms"], delta=1e-12)
        self.assertAlmostEqual(math.log2(2.0 / noise), stated["bits"])

    def test_the_boost_setting_the_clock_implies_picks_the_revision_y_figure(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        for clock, boost, snr in ((1e6, 0, 74.0), (20e6, 0, 74.0), (21e6, 1, 72.0)):
            with self.subTest(clock=clock):
                chosen, missing = tool.applicable_figures(tool.boost_settings(clock), "single-ended", 16)
                self.assertEqual([], missing)
                self.assertEqual([(boost, snr)], [(f["conditions"]["boost"], f["snr_db"]) for f in chosen if f["revision"] == "Y"])
                self.assertEqual([77.0], [f["snr_db"] for f in chosen if f["revision"] == "V"])
                self.assertEqual({"single-ended"}, {f["mode"] for f in chosen})

    def test_the_figure_for_the_configured_boost_setting_is_taken_whether_it_is_finer_or_coarser(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        figures = tuple(
            dict(revision=revision, table="Table T", notes="", bits=16, mode="single-ended", snr_db=snr,
                 conditions=dict(clock_hz=(0.0, 36e6), boost=boost, supply_v=3.3, package="BGA"))
            for revision, boost, snr in (("Y", 0, 60.0), ("Y", 1, 80.0), ("V", "11", 90.0))
        )
        for clocks, boost, snr in ((dict(), 0, 60.0), (dict(SOURCE_HZ=50e6, FADC=25e6, FADC_MAX=25e6), 1, 80.0)):
            with self.subTest(boost=boost):
                k = constants(**clocks)
                chosen, missing = tool.applicable_figures(tool.operating_point(k.SOURCE_HZ, k.FADC, k.FADC_MAX, k.TS_CYC, k.NBITS,
                                                                             k.REPEAT_MIN_S)["boost"],
                                                          "single-ended", 16, figures)
                self.assertEqual([], missing)
                self.assertEqual([("Y", boost, snr), ("V", "11", 90.0)],
                                 [(f["revision"], f["conditions"]["boost"], f["snr_db"]) for f in chosen])
                channels, findings, stated = tool.analyse(wired_synthetic(cell("TST_A")), k, figures=figures)
                self.assertEqual(snr, stated["figure"]["snr_db"])
                with mock.patch.object(tool, "NOISE_FIGURES", figures):
                    text = tool.record(REPOSITORY, channels, findings, stated, k)
                self.assertIn(f"not used: the revision's figure for the configured BOOST setting ({boost}) is taken", text)
                self.assertIn("a setting the clock never selects is not a condition of the board", text)
                self.assertIn("BOOST setting (here {})".format(tool.settings(k)["boost_rev_v"]), text)

    def test_the_record_says_its_effective_bits_are_not_the_printed_enob(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        text = read(tool.RECORD)
        self.assertIn("Table 78 prints 12 bits for revision Y, single-ended, BOOST 0", text)
        self.assertIn("the 13.79 bits stated here are the RMS-noise effective resolution", text)
        self.assertIn("**not an ENOB**", text)

    def test_a_revision_with_no_figure_at_the_resolution_and_input_mode_raises_a_finding_and_assumes_none(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        self.assertEqual(([], ["Y", "V"]), tool.applicable_figures(tool.boost_settings(1e6), "single-ended", 14))
        only_v = tuple(f for f in tool.NOISE_FIGURES if f["revision"] == "V")
        for changes, figures, revisions in ((dict(), only_v, ["Y"]), (dict(NBITS=14), tool.NOISE_FIGURES, ["Y", "V"])):
            with self.subTest(changes=changes):
                k = constants(**changes)
                channels, findings, stated = tool.analyse(wired_synthetic(cell("TST_A")), k, figures=figures)
                self.assertIsNone(stated)
                self.assertEqual(len(revisions), len(findings))
                for revision, finding in zip(revisions, findings):
                    self.assertIn(f"No published noise figure applies to silicon revision {revision} at {k.NBITS}-bit", finding)
                self.assertEqual("fail", channels[0]["verdict"])
                self.assertIsNone(channels[0]["margin_v"])
                machine = tool.data(REPOSITORY, channels, findings, stated, k)
                self.assertIsNone(machine["channels"]["PA1"]["step_v"])
                self.assertIsNone(machine["channels"]["PA1"]["effective_resolution_bits"])
                text = tool.record(REPOSITORY, channels, findings, stated, k)
                self.assertIn("No resolution is stated", text)
                self.assertNotIn("one step = the RMS noise", text)

    def test_each_condition_the_maker_states_and_the_settings_miss_is_named_for_either_revision(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        chosen = tool.settings(constants(PACKAGE_FAMILY="BGA", PACKAGE_PINS=176))
        rate = 1e6 / 819.0
        for revision, boost in (("Y", 0), ("V", "00")):
            met = dict(clock_hz=(0.0, 36e6), boost=boost, rate_sps=rate, supply_v=3.3, io_booster="enabled", package="BGA")
            misses = (
                (dict(), None),
                (dict(clock_hz=(25e6, 25e6)), "converter clock (here 1 MHz nominal, at most 1 MHz)"),
                (dict(boost="11"), f"BOOST setting (here {boost})"),
                (dict(rate_sps=2e6), "sampling rate (here at most 1.22 kSPS on one converter)"),
                (dict(supply_v=2.5), "supply and reference (here 3.3 V nominal, up to 3.3 V)"),
                (dict(io_booster="disabled"), "I/O analog switch booster (here enabled)"),
                (dict(package="TFBGA"), "package (here BGA176)"),
            )
            for change, difference in misses:
                with self.subTest(revision=revision, change=change), \
                        mock.patch.object(tool, "BOARD_SUPPLY_V", (3.3, 3.3)):
                    status = tool.condition_status(dict(revision=revision, conditions=dict(met, **change)), chosen)
                    expected = ("within stated condition" if difference is None
                                else f"used outside stated condition: {difference} (limit)")
                    self.assertEqual(expected, status)

    def test_the_committed_record_describes_no_used_figure_as_holding_where_a_stated_condition_is_missed(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        text = read(tool.RECORD)
        table = text[text.index("| Silicon revision | Table | Bits"):].split("\n\n")[0]
        rows = [[c.strip() for c in line.strip("|").split("|")] for line in table.splitlines()[2:]]
        self.assertEqual(len(tool.NOISE_FIGURES), len(rows))
        used = {row[0]: row for row in rows if not row[6].startswith("not used: ")}
        self.assertEqual({"Y", "V"}, set(used))
        self.assertEqual(("74", "77"), (used["Y"][4], used["V"][4]))
        for revision, differences in (
            ("Y", ("sampling rate", "supply and reference", "package (here LQFP100)")),
            ("V", ("converter clock (here 1 MHz nominal, at most 1.01 MHz)", "BOOST setting (here 00)",
                   "supply and reference", "package (here LQFP100)")),
        ):
            status = used[revision][6]
            self.assertTrue(status.startswith("used outside stated condition: "), status)
            self.assertTrue(status.endswith("(limit)"), status)
            for difference in differences:
                with self.subTest(revision=revision, difference=difference):
                    self.assertIn(difference, status)
        self.assertNotIn("converter clock", used["Y"][6])
        self.assertNotIn("BOOST setting", used["Y"][6])
        self.assertIn("converter clock 25 MHz; BOOST 11; VDDA = VREF+ = 3.3 V", used["V"][5])

    def test_the_step_does_not_move_with_the_settling_error(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        quick = tool.analyse(wired_synthetic(cell("TST_A", bottom=1e3)), constants())[2]
        slow = tool.analyse(wired_synthetic(cell("TST_A", bottom=1e7)), constants(CADC=40e-12))[2]
        self.assertEqual(quick["step_v"], slow["step_v"])

    def test_the_committed_figure_follows_from_74_db_and_the_record_states_its_conditions_and_limits(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        step = 3.3 / (2 * math.sqrt(2)) / 10 ** (74 / 20)
        for pin, channel in committed()["channels"].items():
            with self.subTest(pin=pin):
                self.assertAlmostEqual(step, channel["step_v"], delta=1e-9)
                self.assertAlmostEqual(math.log2(3.3 / step), channel["effective_resolution_bits"], places=3)
        text = read(tool.RECORD)
        for words in (
            "DS12110 Rev 11", "Table 78", "Table 176", "VDDA = VREF+ = 3.3 V", "Reference buffer", "converter clock at most 36 MHz",
            "single-ended", "LQFP100", "revision Y", "revision V", "**typical only**", "no oversampling or averaging",
            "**limit**: no maximum noise is published", "**coarser** applying figure",
        ):
            with self.subTest(words=words):
                self.assertIn(words, text)


class TheSettlingErrorIsBelowOneStep(unittest.TestCase):
    C = constants()

    def settle(self, r_filter=20e3, r_header=30e3, c_min=36e-9, c_max=59e-9, cadc=4e-12, vdda=3.6,
               window=800e-6, repeat=5e-3, header=1e-9):
        return tool.settling(r_filter, r_header, c_min, c_max, cadc, vdda, window, repeat, header)

    def test_the_window_part_is_the_worst_over_the_whole_capacitance_range(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        # Cases whose worst capacitance is the low end, the high end and inside the range.
        for window, c_min, c_max in ((10e-6, 36e-9, 59e-9), (5e-3, 36e-9, 59e-9), (800e-6, 5e-9, 200e-9)):
            with self.subTest(window=window, c_min=c_min):
                result = self.settle(window=window, c_min=c_min, c_max=c_max)
                grid = []
                for step in range(20001):
                    c = c_min + (c_max - c_min) * step / 20000
                    grid.append(3.6 * 4e-12 / (c + 4e-12) * math.exp(-window / (20e3 * (c + 4e-12) + 30e3 * 1e-9)))
                self.assertAlmostEqual(max(grid), result["window_error_v"], delta=max(grid) * 1e-6)
                self.assertGreaterEqual(result["window_error_v"] * (1 + 1e-9), max(grid))

    def test_both_parts_bound_a_simulation_of_the_two_node_network_sampled_repeatedly(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        # A scaled front end integrated node by node: header node (top to the divider node, sensor open), divider
        # node to ground through the bottom resistor, filter node behind the series resistor. The divider node holds
        # no charge of its own, so it is solved at each step.
        top, bottom, series, header = 10e3, 20e3, 1e3, 1e-9
        window, repeat, vdda, cadc = 800e-6, 5e-3, 3.6, 4e-12
        for c in (36e-9, 59e-9):
            with self.subTest(c=c):
                capacitance = c + cadc

                def slope(filter_node, header_node):
                    divider = (header_node / top + filter_node / series) / (1 / top + 1 / bottom + 1 / series)
                    return ((divider - filter_node) / series / capacitance, (divider - header_node) / top / header)

                def advance(state, duration, steps):
                    h = duration / steps
                    for _ in range(steps):
                        a = slope(*state)
                        b = slope(state[0] + h / 2 * a[0], state[1] + h / 2 * a[1])
                        c_ = slope(state[0] + h / 2 * b[0], state[1] + h / 2 * b[1])
                        d = slope(state[0] + h * c_[0], state[1] + h * c_[1])
                        state = tuple(state[i] + h / 6 * (a[i] + 2 * b[i] + 2 * c_[i] + d[i]) for i in range(2))
                    return state

                state, history, error = (0.0, 0.0), 0.0, 0.0
                for _ in range(6):
                    history = state[0]
                    state = (state[0] - vdda * cadc / capacitance, state[1])
                    state = advance(state, window, 800)
                    error = state[0]
                    state = advance(state, repeat - window, 800)
                result = self.settle(r_filter=bottom + series, r_header=top + bottom, c_min=c, c_max=c)
                self.assertLessEqual(-history, result["history_error_v"])
                self.assertLessEqual(-error, result["total_error_v"])
                self.assertGreater(-error, 0.5 * result["window_error_v"])

    def test_the_history_part_bounds_every_earlier_sample_at_the_shortest_repeat_interval(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        for repeat in (1e-3, 5e-3):
            result = self.settle(repeat=repeat)
            for c in (36e-9, 47e-9, 59e-9):
                tau = 20e3 * (c + 4e-12) + 30e3 * 1e-9
                earlier = sum(3.6 * 4e-12 / (c + 4e-12) * math.exp(-n * repeat / tau) for n in range(1, 500))
                self.assertLessEqual(earlier, result["history_error_v"])
            self.assertAlmostEqual(result["window_error_v"] + result["history_error_v"], result["total_error_v"])
        self.assertGreater(self.settle(repeat=1e-3)["history_error_v"], 10 * self.settle(repeat=5e-3)["history_error_v"])

    def test_the_charge_shared_is_the_whole_highest_supply_across_the_sampling_capacitor(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        self.assertAlmostEqual(3.6 * 4e-12 / (36e-9 + 4e-12), self.settle()["kick_max_v"])

    def test_a_highest_supply_below_the_boards_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        for volts in (0.36, 3.3, 3.399):
            with self.subTest(volts=volts):
                with self.assertRaisesRegex(tool.Problem, f"VDDA_MAX = {volts:g} V, is below the 3.4 V"):
                    tool.analyse(wired_synthetic(cell("TST_A")), constants(VDDA_MAX=volts))
        tool.analyse(wired_synthetic(cell("TST_A")), constants(VDDA_MAX=3.4))
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "VDDA_MAX = 3.6 ", "VDDA_MAX = 0.36 ")
        before = read(tool.RECORD, copy.root), read(tool.DATA, copy.root)
        result = copy.run()
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("is below the 3.4 V the board's supply can reach", result.stdout)
        self.assertEqual(before, (read(tool.RECORD, copy.root), read(tool.DATA, copy.root)))

    def test_a_capacitance_or_resistance_that_is_not_above_zero_is_refused_and_not_a_traceback(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        for changes, name in ((dict(CADC=0.0), "CADC is 0"), (dict(CADC=-4e-12), "CADC is -4e-12"),
                              (dict(R_HI=0.0), "R_HI is 0"), (dict(C_LO=0.0), "C_LO is 0"), (dict(C_HI=0.0), "C_HI is 0")):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(tool.Problem, name):
                    tool.analyse(wired_synthetic(cell("TST_A")), constants(**changes))
        for broken in (cell("TST_A", cap=0.0), cell("TST_A", bottom=0.0, series=0.0)):
            with self.assertRaisesRegex(tool.Problem, "both must be above zero"):
                tool.analyse(wired_synthetic(broken), constants())
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "CADC = 4e-12 ", "CADC = 0.0 ")
        result = copy.run()
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("CADC is 0, which is not above zero", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_each_part_alone_below_a_step_does_not_pass_a_channel_whose_sum_is_not(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        wired = wired_synthetic(cell("TST_A", bottom=20e3))
        for repeat in (x * 1e-5 for x in range(100, 600)):
            channel, _, stated = (lambda r: (r[0][0], r[1], r[2]))(tool.analyse(wired, constants(REPEAT_MIN_S=repeat)))
            parts = channel["settling"]
            if (parts["window_error_v"] < stated["step_v"] and parts["history_error_v"] < stated["step_v"]
                    and parts["total_error_v"] >= stated["step_v"]):
                self.assertEqual("fail", channel["verdict"])
                return
        self.fail("no repeat interval put each part below a step and their sum above it")

    def test_every_committed_channel_is_below_its_step_with_the_stated_margin(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        for pin, channel in committed()["channels"].items():
            with self.subTest(pin=pin):
                total = channel["settling_window_error_v"] + channel["settling_history_error_v"]
                self.assertAlmostEqual(total, channel["settling_total_error_v"], delta=1e-9)
                self.assertLess(total, channel["step_v"])
                self.assertAlmostEqual(channel["step_v"] - total, channel["margin_v"], delta=1e-9)
        text = read(tool.RECORD)
        self.assertIn("**typical only**: a limit of every verdict", text)
        self.assertIn("| Margin (uV) |", text)

    def test_the_stated_sampling_capacitance_limit_is_where_the_verdict_turns(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        wired = wired_synthetic(cell("TST_A"))
        limit = tool.analyse(wired, constants())[0][0]["cadc_limit_f"]
        self.assertGreater(limit, 4e-12)
        self.assertEqual("pass", tool.analyse(wired, constants(CADC=limit * 0.999))[0][0]["verdict"])
        self.assertEqual("fail", tool.analyse(wired, constants(CADC=limit * 1.001))[0][0]["verdict"])


class TheRecordStatesTheSettings(unittest.TestCase):
    #: The sampling times DS12110's converter offers, in converter clock cycles.
    SAMPLING_TIMES = (1.5, 2.5, 8.5, 16.5, 32.5, 64.5, 387.5, 810.5)

    def test_every_channel_carries_its_settings_and_verdict_in_the_machine_readable_file(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        for pin, channel in committed()["channels"].items():
            with self.subTest(pin=pin):
                self.assertIn(channel["sampling_time_cycles"], self.SAMPLING_TIMES)
                self.assertLessEqual(channel["converter_clock_nominal_hz"], channel["converter_clock_max_hz"])
                self.assertLessEqual(channel["converter_clock_max_hz"], 6.25e6)
                self.assertAlmostEqual(channel["sampling_time_cycles"] / channel["converter_clock_max_hz"],
                                       channel["acquisition_time_min_s"], delta=1e-9)
                self.assertGreater(channel["repeat_interval_min_s"], 0)
                for key in ("conversion_ordering", "discarded_conversion", "wait_before_sampling"):
                    self.assertTrue(channel[key])
                self.assertIn(channel["verdict"], ("pass", "fail"))

    def test_the_prose_record_states_every_setting_the_verdicts_depend_on(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        text = read(tool.RECORD)
        section = text[text.index("## Settings every verdict depends on"): text.index("## Noise-limited effective resolution")]
        for words in (
            "single-ended, 16 bit", "Oversampling and averaging | none", "1 MHz nominal, never above 1.01 MHz",
            "810.5 converter clock cycles", "at least 802.48 us", "Shortest repeat interval of one pin | 5 ms",
            "Conversion ordering | none required", "Discarded conversion, wait before sampling | none, none",
            "BOOST", "booster | enabled", "Voltage reference buffer | off", "calibration", "prescaler of 8",
            "of 4 on revision V",
        ):
            with self.subTest(words=words):
                self.assertIn(words, section)

    def test_a_changed_declaration_of_a_chosen_setting_changes_every_place_that_states_it(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        copy = Copy(self)
        changed = {
            "OVERSAMPLING": ("oversampling", "tst-oversampling"),
            "AVERAGING": ("averaging", "tst-averaging"),
            "CONVERSION_ORDERING": ("conversion_ordering", "tst-ordering"),
            "DISCARDED_CONVERSION": ("discarded_conversion", "tst-discard"),
            "WAIT_BEFORE_SAMPLING": ("wait_before_sampling", "tst-wait"),
            "IO_ANALOG_SWITCH_BOOSTER": ("io_analog_switch_booster", "tst-booster"),
            "VOLTAGE_REFERENCE_BUFFER": ("voltage_reference_buffer", "tst-buffer"),
            "INTERNAL_CALIBRATION": ("internal_calibration", "tst-calibration"),
        }
        with open(os.path.join(copy.root, tool.CONSTANTS), "a", encoding="utf-8") as handle:
            handle.write("".join(f'{name} = "{value}"\n' for name, (_, value) in changed.items()))
        self.assertEqual(0, copy.run().returncode)
        machine = json.loads(read(tool.DATA, copy.root))
        text = read(tool.RECORD, copy.root)
        for key, value in changed.values():
            with self.subTest(key=key):
                self.assertEqual(value, machine["settings"][key])
                self.assertIn(value, text)
        for pin, channel in machine["channels"].items():
            with self.subTest(pin=pin):
                self.assertEqual(("tst-ordering", "tst-discard", "tst-wait"), tuple(
                    channel[key] for key in ("conversion_ordering", "discarded_conversion", "wait_before_sampling")))
        # The booster is a condition of the revision Y figure: the unmet condition follows the declaration.
        self.assertIn("I/O analog switch booster (here tst-booster)", text)
        self.assertNotIn("I/O analog switch booster (here", read(tool.RECORD))
        counted = "nothing for the oversampling (tst-oversampling) or the averaging (tst-averaging) set above"
        self.assertEqual(2, text.count(counted))
        self.assertNotIn("no oversampling or averaging", text)

    def test_the_record_names_the_supply_range_the_revision_y_clock_limits_are_stated_for(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C2: Each channel's noise-limited effective resolution comes from the converter maker's datasheet under stated conditions
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        row = next(line for line in read(tool.RECORD).splitlines() if line.startswith("| BOOST |"))
        for words in ("rev Y clock limits are stated for 2 V <= VDDA <= 3.3 V (Table 77)",
                      "3.3 V nominal and up to 3.4 V, is not held within it (**limit**)"):
            with self.subTest(words=words):
                self.assertIn(words, row)
        with mock.patch.object(tool, "BOARD_SUPPLY_V", (3.0, 3.2)):
            self.assertIn("3 V nominal and up to 3.2 V, stays within it", tool.boost_supply_limit("Y"))
        for supply in ((1.9, 3.2), (3.3, 3.5)):
            with mock.patch.object(tool, "BOARD_SUPPLY_V", supply):
                self.assertIn("(**limit**)", tool.boost_supply_limit("Y"))

    def test_the_window_is_taken_at_the_fastest_clock_the_settings_allow(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        wired = wired_synthetic(cell("TST_A"))
        at_nominal = tool.analyse(wired, constants())[0][0]["settling"]["window_error_v"]
        faster = constants(FADC_MAX=1.1e6)
        self.assertAlmostEqual(810.5 / 1.1e6, tool.settings(faster)["acquisition_time_min_s"])
        self.assertGreater(tool.analyse(wired, faster)[0][0]["settling"]["window_error_v"], at_nominal)


class TheSettingsFollowFromOneOperatingPoint(unittest.TestCase):
    def test_each_revisions_boost_setting_turns_at_the_makers_clock_limits(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        for clock, rev_y, rev_v in (
            (6.25e6, 0, "00"), (6.26e6, 0, "01"), (12.5e6, 0, "01"), (12.6e6, 0, "10"), (20e6, 0, "10"),
            (20.1e6, 1, "10"), (25e6, 1, "10"), (25.1e6, 1, "11"), (36e6, 1, "11"),
        ):
            with self.subTest(clock=clock):
                self.assertEqual({"Y": rev_y, "V": rev_v}, tool.boost_settings(clock))
        with self.assertRaisesRegex(tool.Problem, "above the 36 MHz silicon revision Y supports"):
            tool.boost_settings(36.1e6)

    def test_an_operating_point_the_part_or_the_clock_tree_cannot_provide_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        for arguments, words in (
            ((8e6, 25e6, 25.25e6, 810.5), "25 MHz cannot be divided from a 8 MHz source on silicon revision Y"),
            ((8e6, 8e6, 8e6, 810.5), "on silicon revision V: it needs a prescaler of 0.5"),
            ((14e6, 1e6, 1e6, 810.5), "needs a prescaler of 14"),
            ((8e6, 1e6, 1.01e6, 100.5), "100.5 cycles is not a sampling time the part offers"),
            ((8e6, 1e6, 0.99e6, 810.5), "at most its stated maximum"),
            ((50e6, 25e6, 25e6, 1.5), "shorter than the 172 ns"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(tool.Problem, re.escape(words)):
                    tool.operating_point(*arguments, 16, 5e-3)

    def test_a_repeat_interval_shorter_than_one_conversion_or_not_above_zero_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        conversion = (810.5 + 0.5 + 8) / 1e6
        for repeat, words in ((0.0, "is not above zero"), (-5e-3, "is not above zero"),
                              (float("nan"), "is not above zero"), (conversion * 0.999, "shorter than one conversion")):
            with self.subTest(repeat=repeat):
                with self.assertRaisesRegex(tool.Problem, words):
                    tool.operating_point(8e6, 1e6, 1.01e6, 810.5, 16, repeat)
                with self.assertRaisesRegex(tool.Problem, words):
                    tool.analyse(wired_synthetic(cell("TST_A")), constants(REPEAT_MIN_S=repeat))
        tool.operating_point(8e6, 1e6, 1.01e6, 810.5, 16, conversion)
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "REPEAT_MIN_S = 5e-3", "REPEAT_MIN_S = 0.0")
        result = copy.run()
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("is not above zero", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_the_command_refuses_a_25_mhz_clock_from_the_boards_crystal_and_writes_nothing(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "FADC = 1.0e6", "FADC = 25e6")
        copy.edit(tool.CONSTANTS, "FADC_MAX = 1.01e6", "FADC_MAX = 25.25e6")
        before = read(tool.RECORD, copy.root), read(tool.DATA, copy.root)
        for arguments in ((), ("--check",)):
            result = copy.run(*arguments)
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("cannot be divided from a 8 MHz source", result.stdout)
        self.assertEqual(before, (read(tool.RECORD, copy.root), read(tool.DATA, copy.root)))

    def test_the_record_and_the_machine_readable_file_follow_a_different_operating_point(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        k = constants(SOURCE_HZ=50e6, FADC=25e6, FADC_MAX=25e6, TS_CYC=64.5)
        channels, findings, stated = tool.analyse(wired_synthetic(cell("TST_A")), k)
        self.assertEqual(72.0, stated["figure"]["snr_db"])
        machine = tool.data(REPOSITORY, channels, findings, stated, k)["settings"]
        self.assertEqual((1, "10", 2, 1, "ADC_SAMPLETIME_64CYCLES_5", False),
                         tuple(machine[name] for name in (
                             "boost_rev_y", "boost_rev_v", "prescaler_rev_y", "prescaler_rev_v",
                             "sampling_time_hal_name", "sampling_time_is_longest")))
        text = tool.record(REPOSITORY, channels, findings, stated, k)
        for words in (
            "rev Y: BOOST bit 1 (clock at most 36 MHz); rev V: BOOST = 10 (clock at most 25 MHz)",
            "board's 50 MHz crystal", "prescaler of 2 on silicon revision Y and of 1 on revision V",
            "64.5 converter clock cycles, one of the times the part offers, the longest being 810.5",
            "`ADC_SAMPLETIME_64CYCLES_5`", "BOOST setting (here 10)",
        ):
            with self.subTest(words=words):
                self.assertIn(words, text)
        for words in ("the longest the part offers", "810CYCLES", "at most 20 MHz", "at most 6.25 MHz"):
            with self.subTest(absent=words):
                self.assertNotIn(words, text)


class TheControlStepIsTheFirmwaresOwn(unittest.TestCase):
    HEADER = "firmware/src/control/control.h"

    @staticmethod
    def problem(header: str, step_s: float, repeat_s: float) -> str | None:
        declared = re.findall(r"(?m)^#define\s+CONTROL_STEP_INTERVAL_MS\s+([0-9]+)u?\b", header)
        if len(declared) != 1:
            return "the header does not declare the control step once"
        if not math.isclose(int(declared[0]) / 1e3, step_s):
            return "the front-end analysis uses another control step"
        if step_s < repeat_s:
            return "the control step is shorter than the repeat interval the verdicts require"
        return None

    def test_the_front_end_analysis_uses_the_declared_control_step_and_it_is_no_shorter_than_the_repeat_interval(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C6: The analysis extends the existing front-end figures and every document restating them agrees
        k = tool.load_module(REPOSITORY, tool.CONSTANTS, "converter_constants_under_test")
        self.assertIsNone(self.problem(read(self.HEADER), k.STEP_S, k.REPEAT_MIN_S))

    def test_a_changed_or_too_short_control_step_is_noticed(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C6: The analysis extends the existing front-end figures and every document restating them agrees
        header = "#define CONTROL_STEP_INTERVAL_MS 10u\n"
        self.assertIsNone(self.problem(header, 10e-3, 5e-3))
        self.assertIn("another control step", self.problem(header.replace("10u", "2u"), 10e-3, 5e-3))
        self.assertIn("shorter than the repeat interval", self.problem(header.replace("10u", "2u"), 2e-3, 5e-3))
        self.assertIn("does not declare", self.problem("", 10e-3, 5e-3))

    def test_the_record_claims_nothing_about_the_firmwares_cadence(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C4: The record states the acquisition settings every channel's verdict depends on
        text = read(tool.RECORD)
        self.assertNotIn("control step", text)
        self.assertIn("the record makes no claim that any firmware keeps it", text)


class TheRecordIsGeneratedAndPinned(unittest.TestCase):
    def test_the_committed_files_are_what_their_inputs_regenerate(self):
        # SOL-CONVERTER-RECORD-AGREES-WITH-THE-PIN-ALLOCATION-RECORD-IT-PINS.C1: The converter resolution record equals its regeneration from the pinned files as they stand
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        result = Copy(self).run("--check")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        differing = tool.stale(REPOSITORY, dict(zip((tool.RECORD, tool.DATA), tool.generate(REPOSITORY)[:2])))
        self.assertEqual([], differing)

    def test_both_files_print_the_hash_of_every_file_the_figures_are_computed_from(self):
        # SOL-CONVERTER-RECORD-AGREES-WITH-THE-PIN-ALLOCATION-RECORD-IT-PINS.C1: The converter resolution record equals its regeneration from the pinned files as they stand
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        text, inputs = read(tool.RECORD), committed()["inputs"]
        self.assertEqual({tool.ALLOCATION, tool.INPUT_MAP, tool.PARTS_RECORD, tool.PARTS_TABLE, tool.CONSTANTS, tool.GENERATOR}, set(inputs))
        for path, digest in inputs.items():
            with self.subTest(path=path):
                with open(os.path.join(REPOSITORY, path), "rb") as handle:
                    self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), digest)
                self.assertIn(f"`{path}` | `{digest}`", text)

    def test_a_change_to_any_pinned_input_fails_the_check(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        for path, _ in tool.PINNED:
            with self.subTest(path=path):
                copy = Copy(self)
                with open(os.path.join(copy.root, path), "a", encoding="utf-8") as handle:
                    handle.write("\n# a comment\n")
                result = copy.run("--check")
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn(f"stale: {tool.RECORD}", result.stdout)
                self.assertIn(f"stale: {tool.DATA}", result.stdout)

    def test_a_changed_board_value_changes_the_figures(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        copy = Copy(self)
        with open(os.path.join(copy.root, tool.PARTS_TABLE), "a", encoding="utf-8") as handle:
            handle.write('\nS1.part("R502")["value"] = "2k"\n')
        self.assertEqual(1, copy.run("--check").returncode)
        self.assertEqual(0, copy.run().returncode)
        changed = json.loads(read(tool.DATA, copy.root))["channels"]
        self.assertGreater(changed["PC0"]["settling_total_error_v"], committed()["channels"]["PC0"]["settling_total_error_v"])
        self.assertEqual(changed["PA0"]["settling_total_error_v"], committed()["channels"]["PA0"]["settling_total_error_v"])
        self.assertEqual(0, copy.run("--check").returncode)

    def test_an_edited_or_missing_record_fails_the_check_and_is_not_rewritten_by_it(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        for path, old, new in ((tool.RECORD, "13.79 bits", "15.79 bits"), (tool.DATA, '"verdict": "pass"', '"verdict": "fail"')):
            with self.subTest(path=path):
                copy = Copy(self)
                copy.edit(path, old, new)
                before = read(path, copy.root)
                result = copy.run("--check")
                self.assertEqual(1, result.returncode)
                self.assertIn(f"stale: {path} differs", result.stdout)
                self.assertEqual(before, read(path, copy.root))
                os.remove(os.path.join(copy.root, path))
                self.assertIn(f"stale: {path} is missing", copy.run("--check").stdout)

    def test_an_input_that_cannot_be_read_is_not_a_pass(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        for path in (tool.ALLOCATION, tool.INPUT_MAP, tool.PARTS_RECORD, tool.PARTS_TABLE, tool.CONSTANTS):
            with self.subTest(path=path):
                copy = Copy(self)
                os.remove(os.path.join(copy.root, path))
                result = copy.run("--check")
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn("cannot inspect", result.stderr)

    def test_a_change_to_any_pinned_input_or_to_the_record_runs_the_host_tier(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        # This test module is the unit that holds the record to its inputs, so its declared inputs hold them all.
        repository = os.path.dirname(os.path.dirname(TOOLS))
        unit = os.path.relpath(os.path.abspath(__file__), repository).replace(os.sep, "/")
        inputs = unit_reads.inputs_of(repository, unit)
        for path in [pinned for pinned, _ in tool.PINNED] + [tool.RECORD, tool.DATA]:
            with self.subTest(path=path):
                self.assertIn(path, inputs)

    def test_the_machine_readable_file_states_each_channels_resolution_by_pin(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        machine = committed()
        self.assertEqual("controller pin", machine["key"])
        brew = machine["channels"]["PA6"]
        self.assertEqual(("brew_an", "BREW_AN", "ADC_CHANNEL_3"), (brew["channel"], brew["net"], brew["converter_input"]))
        self.assertIsInstance(brew["effective_resolution_bits"], float)
        self.assertIsInstance(brew["step_v"], float)


class TheBoardFactsComeFromThePartsRecord(unittest.TestCase):
    CRYSTAL = "- reference: Y401\n    value: 8 MHz"
    CONTROLLER = "- reference: U401\n    value: STM32H743VIT6\n    package: LQFP-100_14x14mm_P0.5mm"

    def test_a_changed_crystal_fails_the_check_and_changes_the_operating_point_and_the_hash(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        copy = Copy(self)
        copy.edit(tool.PARTS_RECORD, self.CRYSTAL, self.CRYSTAL.replace("8 MHz", "16 MHz"))
        checked = copy.run("--check")
        self.assertEqual(1, checked.returncode, checked.stdout + checked.stderr)
        self.assertIn(f"stale: {tool.DATA}", checked.stdout)
        self.assertEqual(0, copy.run().returncode)
        changed = json.loads(read(tool.DATA, copy.root))
        self.assertEqual((16e6, 16, 8), tuple(changed["settings"][name] for name in
                                             ("converter_clock_source_hz", "prescaler_rev_y", "prescaler_rev_v")))
        self.assertNotEqual(committed()["inputs"][tool.PARTS_RECORD], changed["inputs"][tool.PARTS_RECORD])
        text = read(tool.RECORD, copy.root)
        self.assertIn("board's 16 MHz crystal", text)
        self.assertNotIn("8 MHz crystal", text.replace("16 MHz crystal", ""))

    def refused(self, old: str, new: str, status: int, words: str) -> None:
        copy = Copy(self)
        copy.edit(tool.PARTS_RECORD, old, new)
        before = read(tool.RECORD, copy.root), read(tool.DATA, copy.root)
        for arguments in ((), ("--check",)):
            result = copy.run(*arguments)
            self.assertEqual(status, result.returncode, result.stdout + result.stderr)
            self.assertIn(words, result.stdout + result.stderr)
        self.assertEqual(before, (read(tool.RECORD, copy.root), read(tool.DATA, copy.root)))

    def test_a_controller_package_other_than_the_one_the_converter_input_map_is_for_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C1: The analysis covers every channel the controller reads through its own converter
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        self.assertIn("in LQFP100", read(tool.INPUT_MAP).splitlines()[0])
        self.assertEqual(("LQFP", 100), tool.INPUT_MAP_PACKAGE)
        self.assertIn("LQFP100. **Limit**: no LQFP figure is published", read(tool.RECORD))
        for package, named in (("LQFP-144_", "LQFP144"), ("UFBGA-176_", "UFBGA176"), ("TFBGA-100_", "TFBGA100")):
            with self.subTest(package=package):
                self.refused(self.CONTROLLER, self.CONTROLLER.replace("LQFP-100_", package), 1,
                             f"U401 is in {named}, and the converter-input map is for LQFP100")

    def test_a_missing_repeated_or_unparsable_crystal_or_controller_is_not_a_pass(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        for old, new, words in (
            (self.CRYSTAL, self.CRYSTAL.replace("Y401", "Y499"), "Y401 is listed 0 times"),
            (self.CRYSTAL, self.CRYSTAL + "\n  - reference: Y401\n    value: 8 MHz", "Y401 is listed 2 times"),
            (self.CRYSTAL, self.CRYSTAL.replace("8 MHz", "eight"), "Y401 has value 'eight'"),
            (self.CRYSTAL, "- reference: Y401\n    note: none", "Y401 has value None"),
            (self.CONTROLLER, self.CONTROLLER.replace("U401", "U499"), "U401 is listed 0 times"),
            (self.CONTROLLER, self.CONTROLLER.replace("LQFP-100_14x14mm_P0.5mm", "square"), "U401 has package 'square'"),
            (self.CONTROLLER, self.CONTROLLER.replace("STM32H743VIT6", "unknown"), "U401 has value 'unknown'"),
        ):
            with self.subTest(words=words):
                if "note: none" in new:
                    old, new = self.CRYSTAL + "\n", new + "\n"
                self.refused(old, new, 2, words)

    def test_a_board_that_no_longer_matches_what_the_figures_rest_on_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        link = "- reference: R302\n    value: '0'"
        burden = "- reference: R572\n    value: DNP\n    package: R_0603_1608Metric\n    rating: 1% 100ppm/K 0603 100mW\n    lcsc: C25804\n    class: none\n    fitted: \"no\""
        for old, new, words in (
            (link, link.replace("'0'", "10k"), "R302 has value '10k'"),
            (burden, burden.replace('fitted: "no"', "fitted_by: assembler"), "R572 is fitted"),
            (self.CONTROLLER, self.CONTROLLER.replace("STM32H743VIT6", "STM32F407VGT6"), "U401 is STM32F407VGT6"),
            (self.CRYSTAL, self.CRYSTAL + "\n    fitted: \"no\"", "Y401 is not fitted"),
        ):
            with self.subTest(words=words):
                self.refused(old, new, 1, words)

    def test_a_regulator_other_than_the_one_the_supply_bound_belongs_to_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        part = "- reference: U302\n    value: LT1963AEST-3.3#TRPBF"
        for old, new, status, words in (
            (part, part.replace("LT1963AEST-3.3#TRPBF", "AP7361C-33ER-13"), 1, "U302 has value 'AP7361C-33ER-13'"),
            (part, part.replace("-3.3#", "-5#"), 1, "U302 has value 'LT1963AEST-5#TRPBF'"),
            (part, "- reference: U302\n    note: none\n    was: x", 1, "U302 has value None"),
            (part, part + '\n    fitted: "no"', 1, "U302 is not fitted"),
            (part, part.replace("U302", "U399"), 2, "U302 is listed 0 times"),
        ):
            with self.subTest(words=words):
                self.refused(old, new, status, words)

    def test_a_fitted_value_other_than_the_string_no_is_not_a_pass(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C5: The figures are a generated record that states each channel's resolution in machine-readable form, pins its inputs and reads on its own
        text = read(tool.PARTS_RECORD)
        for reference in (tool.CRYSTAL, tool.CONTROLLER, tool.REFERENCE_LINK, tool.REGULATOR, *tool.BURDENS):
            block = re.search(rf"(?m)^ *- reference: {reference}\n(?:    .*\n)+", text).group(0)
            head, rest = block.split("\n", 1)
            rest = re.sub(r"(?m)^ +fitted: .*\n", "", rest)
            indent = re.match(r" *", rest).group(0)
            for written, read_as in (("no", "False"), ("yes", "True"), ('"yes"', "'yes'"), ("", "None")):
                with self.subTest(reference=reference, written=written):
                    self.refused(block, f"{head}\n{indent}fitted: {written}\n{rest}", 2,
                                 f"{reference} has fitted {read_as};")

    def test_the_record_names_the_regulator_and_the_datasheet_table_its_supply_bound_comes_from(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)
        sources = next(line for line in text.splitlines() if line.startswith("Datasheet: "))
        for words in ("LT1963A series data sheet 1963aff", "Electrical Characteristics table", "3.200 to 3.400 V",
                      "https://www.analog.com/media/en/technical-documentation/data-sheets/1963aff.pdf"):
            with self.subTest(words=words):
                self.assertIn(words, sources)
        self.assertIn("(U302, LT1963AEST-3.3#TRPBF; at most 3.4 V", text)

    def test_the_tolerances_the_record_words_are_the_front_end_constants(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C6: The analysis extends the existing front-end figures and every document restating them agrees
        copy = Copy(self)
        for old, new in (("TOL_R, TCR = 0.01, 100e-6", "TOL_R, TCR = 0.02, 200e-6"),
                         ("T_REF, T_HOT = 25.0, 70.0", "T_REF, T_HOT = 20.0, 80.0"),
                         ("TOL_C, TC_C = 0.10, 0.15", "TOL_C, TC_C = 0.05, 0.12")):
            copy.edit(tool.CONSTANTS, old, new)
        self.assertEqual(0, copy.run().returncode)
        self.assertIn("Resistors are 2 % and 200 ppm/degC over 20 to 80 degC", read(tool.RECORD, copy.root))
        text = read(tool.RECORD, copy.root)
        self.assertIn("capacitors 5 % and X7R 12 %", text)
        self.assertIn("section 11 (200 ppm/degC)", text)
        self.assertIn("X7R capacitance change of 12 % over temperature", text)


class EveryChannelPassesOrIsRaised(unittest.TestCase):
    def test_every_committed_channel_passes_and_no_finding_is_raised(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C7: Every channel passes under the stated settings, and a channel that cannot is carried into the graph
        machine = committed()
        self.assertEqual({"pass"}, {channel["verdict"] for channel in machine["channels"].values()})
        self.assertEqual([], machine["findings"])
        self.assertIn("8 of 8 channels pass and 0 fail", read(tool.RECORD))

    def test_a_channel_that_cannot_pass_is_recorded_as_failing_and_raised_without_a_finer_claim(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C7: Every channel passes under the stated settings, and a channel that cannot is carried into the graph
        wired = wired_synthetic(cell("TST_A"), cell("TST_B", bottom=10e6))
        channels, findings, stated = tool.analyse(wired, constants())
        self.assertEqual(["pass", "fail"], [channel["verdict"] for channel in channels])
        self.assertEqual(1, len(findings))
        self.assertRegex(findings[0], r"Channel tst_1 \(PA2, net TST_B\) fails")
        self.assertIn("requirement in the project graph", findings[0])
        machine = tool.data(REPOSITORY, channels, findings, stated, constants())
        self.assertEqual(findings, machine["findings"])
        self.assertEqual("fail", machine["channels"]["PA2"]["verdict"])
        self.assertEqual(machine["channels"]["PA1"]["effective_resolution_bits"],
                         machine["channels"]["PA2"]["effective_resolution_bits"])
        text = tool.record(REPOSITORY, channels, findings, stated, constants())
        self.assertIn("1 of 2 channels pass and 1 fail", text)
        self.assertIn(f"## Findings\n\n- {findings[0]}", text)

    def test_the_command_exits_non_zero_and_prints_the_finding_when_a_channel_fails(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C7: Every channel passes under the stated settings, and a channel that cannot is carried into the graph
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "TS_CYC = 810.5 ", "TS_CYC = 64.5 ")
        result = copy.run()
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("finding: Channel brew_an (PA6, net BREW_AN) fails", result.stdout)
        self.assertEqual("fail", json.loads(read(tool.DATA, copy.root))["channels"]["PA6"]["verdict"])
        text = read(tool.RECORD, copy.root)
        self.assertIn("ADC_SAMPLETIME_64CYCLES_5", text)
        self.assertNotIn("the longest the part offers", text)
        checked = copy.run("--check")
        self.assertEqual(1, checked.returncode, "a record that matches its inputs but holds a failure still fails")
        self.assertNotIn("stale:", checked.stdout)


class TheFiguresComeFromTheFrontEndAnalysis(unittest.TestCase):
    def test_a_changed_tolerance_in_the_front_end_constants_moves_the_figures(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C6: The analysis extends the existing front-end figures and every document restating them agrees
        copy = Copy(self)
        copy.edit(tool.CONSTANTS, "C_LO = (1 - TOL_C) * (1 - TC_C)", "C_LO = 0.50 * (1 - TC_C)")
        self.assertEqual(0, copy.run().returncode)
        changed = json.loads(read(tool.DATA, copy.root))["channels"]
        for pin, channel in committed()["channels"].items():
            with self.subTest(pin=pin):
                self.assertNotEqual(channel["settling_total_error_v"], changed[pin]["settling_total_error_v"])


class ABuilderCanFollowEveryVerdict(unittest.TestCase):
    @staticmethod
    def rows(text: str, heading: str) -> dict[str, list[str]]:
        table = text[text.index(heading):].split("\n\n")[0]
        cells = [[c.strip(" *") for c in line.strip("|").split("|")] for line in table.splitlines()[2:]]
        return {row[0]: row for row in cells}

    def test_every_verdict_follows_from_the_figures_and_formulas_the_record_prints(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)

        def printed(pattern):
            return float(re.search(pattern, text).group(1))

        cadc = printed(r"CADC = ([0-9.]+) pF") * 1e-12
        vdda = printed(r"kick\(C\) = ([0-9.]+) V x CADC")
        header = printed(r"R_h x ([0-9.]+) nF") * 1e-9
        window = printed(r"with t = ([0-9.]+) us") * 1e-6
        repeat = printed(r"T = ([0-9.]+) ms apart") * 1e-3
        step = printed(r"RMS noise = [0-9.]+ V / 10\^\([0-9.]+/20\) = [0-9.]+ / [0-9.]+ = ([0-9.]+) uV")
        ends = self.rows(text, "| Pin | Channel (net, converter input)")
        sums = self.rows(text, "| Pin | Channel | kick(C_min)")
        self.assertEqual(set(ends), set(sums))
        for pin, row in sums.items():
            with self.subTest(pin=pin):
                r_filter, r_header = float(ends[pin][4]) * 1e3, float(ends[pin][5]) * 1e3
                c_min, c_max = (float(v) * 1e-9 for v in ends[pin][6].split(" to "))
                worst = float(row[3]) * 1e-9
                tau = r_filter * (worst + cadc) + r_header * header
                a = vdda * cadc / (worst + cadc) * math.exp(-window / tau)
                q = math.exp(-repeat / (r_filter * (c_max + cadc) + r_header * header))
                b = vdda * cadc / (c_min + cadc) * q / (1 - q)
                self.assertAlmostEqual(float(row[6]), a * 1e6, delta=0.3)
                self.assertAlmostEqual(float(row[8]), b * 1e6, delta=0.05)
                self.assertAlmostEqual(float(row[9]), (a + b) * 1e6, delta=0.3)
                self.assertEqual(step, float(row[10]))
                self.assertAlmostEqual(step - float(row[9]), float(row[11]), delta=0.11)
                self.assertEqual("pass" if float(row[9]) < step else "fail", row[14])

    def test_the_record_names_each_front_end_part_by_maker_part_number_and_catalogue_number(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        line = next(line for line in read(tool.RECORD).splitlines() if line.startswith("Front-end resistors and capacitors"))
        for words in ("Samsung Electro-Mechanics CL10B473KB8NNNC (C1622: C501, C502, C503, C522",
                      "UNI-ROYAL 0603WAF1002T5E (C25804: R501", "UNI-ROYAL 0402WGF2002TCE (C25765: R571, R575)"):
            with self.subTest(words=words):
                self.assertIn(words, line)
        named = set(re.findall(r"\b[RC][0-9]{3}\b", line))
        ends = self.rows(read(tool.RECORD), "| Pin | Channel (net, converter input)")
        self.assertEqual({ref for row in ends.values() for ref in row[2].split(", ")}, named)

    def test_a_front_end_part_the_two_parts_records_number_differently_is_refused(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        position = "- reference: C501\n    value: 47n\n    package: C_0603_1608Metric\n    rating: 10% X7R 50V 0603\n    lcsc: C1622"
        for new, status, words in (
            (position.replace("C1622", "C9999"), 1, "C501 is catalogue number C9999"),
            (position.replace("C1622", "none"), 2, "C501 has lcsc 'none'"),
            (position.replace("C501", "C599"), 2, "C501 is listed 0 times"),
        ):
            with self.subTest(words=words):
                copy = Copy(self)
                copy.edit(tool.PARTS_RECORD, position, new)
                result = copy.run("--check")
                self.assertEqual(status, result.returncode, result.stdout + result.stderr)
                self.assertIn(words, result.stdout + result.stderr)

    def test_the_record_says_why_the_divider_node_it_leaves_out_is_negligible(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)
        note = next(line for line in text.splitlines() if line.startswith("**Not in the two-node model:**"))
        printed = float(re.search(r"adds at most ([0-9.]+) us", note).group(1))
        # 20 kohm bottom resistor at its highest, times 10 pF.
        self.assertAlmostEqual(20e3 * (1 + 0.01 + 100e-6 * 45) * 10e-12 * 1e6, printed, delta=0.006)
        self.assertLess(float(re.search(r"by more than ([0-9.]+) uV", note).group(1)), 0.5)
        thermistor = wired_synthetic(cell("TST_A", "thermistor"))
        channels, findings, stated = tool.analyse(thermistor, constants())
        self.assertNotIn("two-node model:", tool.record(REPOSITORY, channels, findings, stated, constants()))

    def test_the_record_states_the_makers_input_impedance_limits_and_why_they_do_not_govern(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)
        settling = text[text.index("## Settling arithmetic"):text.index("## Findings")]
        for words in ("Table 174 (rev V) gives at most 170 ohm at 16 bit, TJ = 125 degC, for a tolerance of 10 LSB (footnote 7)",
                      "Table 77 (rev Y) gives at most 50 kohm", "8 of 8 are above the rev V figure and 0 of 8 above the rev Y figure",
                      "a filter capacitor stands at the pin", "so RAIN is not the condition the verdicts are judged against",
                      "**Limit**: the datasheet gives neither figure for a circuit with a capacitor at the pin"):
            with self.subTest(words=words):
                self.assertIn(words, settling)
        sources = [float(row[4]) for row in self.rows(text, "| Pin | Channel (net, converter input)").values()]
        self.assertIn(f"R_f, is {min(sources):.3f} to {max(sources):.3f} kohm", settling)
        channels, findings, stated = tool.analyse(wired_synthetic(cell("TST_A", bottom=100e3), cell("TST_B")), constants())
        self.assertIn("2 of 2 are above the rev V figure and 1 of 2 above the rev Y figure",
                      tool.record(REPOSITORY, channels, findings, stated, constants()))

    def test_the_record_states_the_conditions_of_the_sampling_time_figure_it_refuses_against(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)
        for words in ("Table 175 (rev V) gives 172 ns for 16 bits from a 47 ohm source",
                      "A window shorter than that figure is refused",
                      "footnote 2 gives the data as valid at up to 125 degC with a 47 pF PCB capacitor and VDDA = 1.6 V"):
            with self.subTest(words=words):
                self.assertIn(words, text)

    def test_the_record_names_dc_bias_as_outside_the_capacitance_range_and_computes_the_margin_left(self):
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C3: Each channel's settling error is below one step of its effective resolution, counting both the acquisition window and recovery between samples
        # SOL-FW-CONVERTER-RESOLUTION-AND-SETTLING-ESTABLISHED.C8: A builder holding only the record and the public datasheet can follow every verdict
        text = read(tool.RECORD)
        ends = text[text.index("## Front ends and their worst source"):text.index("## Settling arithmetic")]
        for words in ("**Limit of the C range:** it is tolerance times temperature only", "(47 nF nominal) lose under DC bias is **not included**",
                      "publishes no bias curve", "`hardware/sunbeam-em7000/main-board/open-items.md`, item M6",
                      "cut by a further 50 %", "No source gives the 50 % used next: it is a deliberately large cut",
                      "8 of 8 channels stay below one step"):
            with self.subTest(words=words):
                self.assertIn(words, ends)
        # Recomputed here from the printed figures, apart from the tool.
        rows = self.rows(text, "| Pin | Channel (net, converter input)")
        window = float(re.search(r"with t = ([0-9.]+) us", text).group(1)) * 1e-6
        step = committed()["channels"]["PA6"]["step_v"]
        margins = {}
        for pin, row in rows.items():
            r_filter, r_header = float(row[4]) * 1e3, float(row[5]) * 1e3
            c_min, c_max = (float(v) * 1e-9 for v in row[6].split(" to "))
            c_min *= 0.5

            def left(c):
                return 3.6 * 4e-12 / (c + 4e-12) * math.exp(-window / (r_filter * (c + 4e-12) + r_header * 1e-9))

            a = max(left(c_min + (c_max - c_min) * i / 4000) for i in range(4001))
            q = math.exp(-5e-3 / (r_filter * (c_max + 4e-12) + r_header * 1e-9))
            margins[pin] = step - a - 3.6 * 4e-12 / (c_min + 4e-12) * q / (1 - q)
        least = min(margins, key=margins.get)
        printed = re.search(r"smallest margin is ([0-9.]+) uV \([0-9]+ % of a step\), on (P[A-K][0-9]+)", ends)
        self.assertAlmostEqual(margins[least] * 1e6, float(printed.group(1)), delta=0.3)
        self.assertAlmostEqual(margins[least] * 1e6, margins[printed.group(2)] * 1e6, delta=0.3)
        failing = wired_synthetic(cell("TST_A", bottom=10e6))
        channels, findings, stated = tool.analyse(failing, constants())
        self.assertIn("0 of 1 channels stay below one step", tool.record(REPOSITORY, channels, findings, stated, constants()))


if __name__ == "__main__":
    unittest.main()
