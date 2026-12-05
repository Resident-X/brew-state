"""The converter settings the target configures are the ones the resolution and
settling record states, and a departure of any kind the record rests on fails.

Each departure is seeded into a copy of the record, the implementation or the
build file, so the reading that passes the tree is the one shown to fail.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import check_converter_settings as check  # noqa: E402
import round_gate  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class _Seeded(unittest.TestCase):
    """A copy of the record, the implementation and the build file to alter."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.record_path = os.path.join(directory.name, "record.json")
        self.source_path = os.path.join(directory.name, "hw_stm32.c")
        self.project = directory.name
        shutil.copyfile(check.RECORD, self.record_path)
        shutil.copyfile(check.SOURCE, self.source_path)
        shutil.copyfile(os.path.join(check.PROJECT, "platformio.ini"),
                        os.path.join(directory.name, "platformio.ini"))

    def findings(self):
        return check.findings(self.record_path, self.source_path, self.project)

    def replace(self, path, old, new):
        text = read(path)
        self.assertEqual(1, text.count(old), "%r is not there once to seed over" % old)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace(old, new))

    def source(self, old, new):
        self.replace(self.source_path, old, new)

    def build(self, old, new):
        self.replace(os.path.join(self.project, "platformio.ini"), old, new)

    def amend(self, change):
        record = json.loads(read(self.record_path))
        change(record)
        with open(self.record_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)

    def assertFound(self, kind):
        found = self.findings()
        self.assertTrue(
            [finding for finding in found if finding.startswith(kind + ":")],
            "no %r finding in %r" % (kind, found))


class TheTreeAgreesWithTheRecord(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_the_implementation_as_it_stands_has_no_finding(self):
        self.assertEqual([], check.findings())
        self.assertEqual([], self.findings())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_the_round_runs_this_check_for_a_change_to_the_settings_or_the_record(self):
        for path in (check.RECORD, check.SOURCE, os.path.join(check.PROJECT, "platformio.ini")):
            relative = os.path.relpath(path, check.REPOSITORY).replace(os.sep, "/")
            with self.subTest(path=relative):
                self.assertTrue(round_gate.reads(relative, round_gate.HOST_READS))


class AClockTheRecordDoesNotCoverFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_another_prescaler_on_either_revision_fails(self):
        for old, new in (("ADC_CLOCK_ASYNC_DIV8 :", "ADC_CLOCK_ASYNC_DIV4 :"),
                         (": ADC_CLOCK_ASYNC_DIV4;", ": ADC_CLOCK_ASYNC_DIV2;")):
            with self.subTest(seeded=new):
                self.setUp()
                self.source(old, new)
                self.assertFound("converter clock")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_another_source_or_a_clock_from_the_bus_fails(self):
        for old, new in (
                ("RCC_ADCCLKSOURCE_CLKP", "RCC_ADCCLKSOURCE_PLL2"),
                ("RCC_CLKPSOURCE_HSE", "RCC_CLKPSOURCE_HSI"),
                ("RCC_HSE_ON", "RCC_HSE_BYPASS"),
                ("if (!init_converter_clock()) {", "if (false) {"),
                ("HAL_GetREVID() <= REV_ID_Y ? ADC_CLOCK_ASYNC_DIV8 : ADC_CLOCK_ASYNC_DIV4",
                 "ADC_CLOCK_SYNC_PCLK_DIV4")):
            with self.subTest(seeded=new):
                self.setUp()
                self.source(old, new)
                self.assertFound("converter clock")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_crystal_declared_to_the_library_at_another_frequency_or_not_at_all_fails(self):
        for new in ("-D HSE_VALUE=25000000UL", ""):
            with self.subTest(seeded=new):
                self.setUp()
                self.build("-D HSE_VALUE=8000000UL", new)
                self.assertFound("converter clock")


class ABoosterOrBoostModeUnlikeTheRecordFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_booster_left_off_or_recorded_off_fails(self):
        self.source("HAL_SYSCFG_EnableBOOST();", "")
        self.assertFound("booster")
        self.setUp()
        self.amend(lambda r: r["settings"].update(io_analog_switch_booster="disabled"))
        self.assertFound("booster")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_boost_mode_recorded_or_set_otherwise_fails(self):
        for change in ({"boost_rev_y": 1}, {"boost_rev_v": "01"}):
            with self.subTest(seeded=change):
                self.setUp()
                self.amend(lambda r: r["settings"].update(change))
                self.assertFound("boost mode")
        self.setUp()
        self.source("return calibrate_converter(&adc);",
                    "SET_BIT(ADC1->CR, ADC_CR_BOOST_0);\n    return calibrate_converter(&adc);")
        self.assertFound("boost mode")
        self.setUp()
        self.build("-D HSE_VALUE=8000000UL", "-D HSE_VALUE=200000000UL")
        self.assertFound("boost mode")


class AShorterAcquisitionFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_shorter_sample_time_fails(self):
        self.source("ADC_SAMPLETIME_810CYCLES_5", "ADC_SAMPLETIME_387CYCLES_5")
        self.assertFound("acquisition time")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_longer_time_stated_for_one_channels_pin_fails(self):
        self.amend(lambda r: r["channels"]["PC5"].update(acquisition_time_min_s=0.001))
        found = self.findings()
        self.assertEqual(1, len(found))
        self.assertIn("PC5", found[0])


class ARequiredPreparationTheFirmwareDoesNotPerformFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_required_ordering_discarded_conversion_or_wait_fails(self):
        for key, value, kind in (
                ("conversion_ordering", "after the internal reference", "ordering"),
                ("discarded_conversion", "one before each read", "discarded conversion"),
                ("wait_before_sampling", "10 us after selection", "wait")):
            with self.subTest(required=kind):
                self.setUp()
                self.amend(lambda r: r["channels"]["PA6"].update({key: value}))
                self.assertFound(kind)


class AChannelSampledAgainTooSoonFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_guard_shortened_removed_or_forgotten_fails(self):
        for old, new in (
                ("#define ADC_REPEAT_INTERVAL_MS 5u", "#define ADC_REPEAT_INTERVAL_MS 4u"),
                # The interval with no tick of margin: two starts may then be
                # nearly a tick closer than it.
                ("(ADC_REPEAT_INTERVAL_MS + 1u)", "(ADC_REPEAT_INTERVAL_MS)"),
                ("HAL_GetTick() - channel_converted_at[channel] < ADC_REPEAT_INTERVAL_TICKS",
                 "false"),
                ("    channel_converted[channel] = true;\n", ""),
                ("    peripherals_ready = false;\n",
                 "    peripherals_ready = false;\n    channel_converted[0] = false;\n")):
            with self.subTest(seeded=new):
                self.setUp()
                self.source(old, new)
                self.assertFound("repeat interval")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_longer_interval_recorded_fails(self):
        self.amend(lambda r: r["channels"]["PC0"].update(repeat_interval_min_s=0.008))
        self.assertFound("repeat interval")


class AChannelWithNoEntryInTheRecordFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_pin_the_record_does_not_hold_fails(self):
        self.amend(lambda r: r["channels"].pop("PC1"))
        self.assertFound("record")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_channel_moved_to_a_pin_outside_the_record_or_given_no_pin_fails(self):
        for new in ("{ GPIOB, GPIO_PIN_7 }", "{ NULL, 0u }"):
            with self.subTest(seeded=new):
                self.setUp()
                self.source("{ GPIOC, GPIO_PIN_5 }", new)
                self.assertFound("record")


if __name__ == "__main__":
    unittest.main()
