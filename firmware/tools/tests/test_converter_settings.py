"""What can be held between the converter resolution and settling record and the
target's tables without its binary: every converter channel's pin has an entry,
and the record states values the selected part supports. What the artefact
applies is compared with the record in the emulation tier.

Each departure is seeded into a copy of the record or of the implementation.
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
import unit_reads  # noqa: E402


UNIT_READS = {
    "paths": ["docs/sunbeam-em7000/converter-resolution-and-settling.json", "firmware/platformio.ini", "firmware/emulation/peripherals/adc1.py", "firmware/src/hw/stm32/hw_stm32.c"],
    "products": ["unit-declarations"],
    "tools": ["python"],
}


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class _Seeded(unittest.TestCase):
    """A copy of the record and of the implementation's tables to alter."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.record_path = os.path.join(directory.name, "record.json")
        self.source_path = os.path.join(directory.name, "hw_stm32.c")
        shutil.copyfile(check.RECORD, self.record_path)
        shutil.copyfile(check.SOURCE, self.source_path)
        self.build_path = os.path.join(directory.name, "platformio.ini")
        self.model_path = os.path.join(directory.name, "adc1.py")
        shutil.copyfile(check.BUILD, self.build_path)
        shutil.copyfile(check.MODEL, self.model_path)

    def findings(self):
        return check.findings(
            self.record_path, self.source_path, self.build_path, self.model_path)

    def alter(self, path, old, new):
        text = read(path)
        self.assertEqual(1, text.count(old), "%r is not there once to seed over" % old)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace(old, new))

    def source(self, old, new):
        self.alter(self.source_path, old, new)

    def amend(self, change):
        record = json.loads(read(self.record_path))
        change(record)
        with open(self.record_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)


class TheTreeAgreesWithTheRecord(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_the_tables_and_the_record_as_they_stand_have_no_finding(self):
        self.assertEqual([], check.findings())
        self.assertEqual([], self.findings())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_the_round_runs_this_check_for_a_change_to_the_tables_or_the_record(self):
        # This test module is the unit that runs the check, so its declared inputs hold both files.
        unit = os.path.relpath(os.path.abspath(__file__), check.REPOSITORY).replace(os.sep, "/")
        inputs = unit_reads.inputs_of(check.REPOSITORY, unit)
        for path in (check.RECORD, check.SOURCE):
            relative = os.path.relpath(path, check.REPOSITORY).replace(os.sep, "/")
            with self.subTest(path=relative):
                self.assertIn(relative, inputs)


class AChannelWithNoEntryInTheRecordFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_pin_the_record_does_not_hold_fails(self):
        self.amend(lambda r: r["channels"].pop("PC1"))
        self.assertEqual(["record: PC1, read as sensor channel 1, has no entry"], self.findings())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_channel_moved_to_a_pin_outside_the_record_or_given_no_pin_fails(self):
        for new in ("{ GPIOB, GPIO_PIN_7 }", "{ NULL, 0u }"):
            with self.subTest(seeded=new):
                self.setUp()
                self.source("{ GPIOC, GPIO_PIN_5 }", new)
                (finding,) = self.findings()
                self.assertTrue(finding.startswith("record:"), finding)


class ARecordStatingWhatThePartDoesNotSupportFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_an_unsupported_setting_fails(self):
        for key, value in (("resolution_bits_configured", 18), ("prescaler_rev_y", 3),
                           ("prescaler_rev_v", 5), ("sampling_time_cycles", 84.5),
                           ("sampling_time_hal_name", "ADC_SAMPLETIME_84CYCLES"),
                           ("sampling_time_hal_name", "ADC_SAMPLETIME_387CYCLES_5"),
                           ("boost_rev_y", 2), ("boost_rev_v", "4"),
                           ("io_analog_switch_booster", "sometimes")):
            with self.subTest(setting=key, value=value):
                self.setUp()
                self.amend(lambda r: r["settings"].update({key: value}))
                found = self.findings()
                self.assertTrue(found)
                self.assertEqual({"setting"}, {f.split(":")[0] for f in found})

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_an_entry_no_sample_time_of_the_part_can_meet_fails(self):
        for key, value in (("sampling_time_cycles", 900.5), ("acquisition_time_min_s", 0.001)):
            with self.subTest(stated=key):
                self.setUp()
                self.amend(lambda r: r["channels"]["PC5"].update({key: value}))
                (finding,) = self.findings()
                self.assertIn("PC5", finding)

class ACrystalFrequencyUnlikeTheRecordsClockSourceFails(_Seeded):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_target_build_declaring_another_crystal_or_none_fails(self):
        for new in ("-D HSE_VALUE=25000000UL", ""):
            with self.subTest(seeded=new):
                self.setUp()
                self.alter(self.build_path, "-D HSE_VALUE=8000000UL", new)
                (finding,) = self.findings()
                self.assertTrue(finding.startswith("crystal: the target build"), finding)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_an_emulated_model_declaring_another_crystal_fails(self):
        self.alter(self.model_path, "HSE_HZ = 8000000", "HSE_HZ = 25000000")
        (finding,) = self.findings()
        self.assertTrue(finding.startswith("crystal: the emulated converter model"), finding)


if __name__ == "__main__":
    unittest.main()
