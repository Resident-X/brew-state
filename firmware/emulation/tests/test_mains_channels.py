"""The target artefact's mains reading path and calibration store, under emulation.

The artefact is run once for the whole suite (scripts/mains_check.py drives it,
tools/run_mains_check.py decides its samples and writes): the mains measurement
chip on the serial port is given alternating samples at 50 Hz and 60 Hz on the
pins the board's pin allocation record gives, the calibration record is written
by the artefact's own write function, the emulated machine is reset with it in
flash, a write is interrupted to take a reading and to spoil its verification,
and the chip is made to stop answering. Every figure the artefact reported is
held here to the one the host build's own correction and root-mean-square
compute from the same samples and the record the emulated flash holds, called
through ctypes, so the two builds are compared rather than either being compared
with a figure re-derived in Python.
"""

import math
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import run_mains_check as runner  # noqa: E402

FINDINGS = {}
HOST = {}

HW_READING_ABSENT, HW_READING_FAILED, HW_READING_VALID = 0, 1, 2
NOT_APPLICABLE, UNCALIBRATED, CALIBRATED = 0, 1, 2
STORE_ABSENT, STORE_VERIFIED, STORE_FAILED = 0, 1, 2

VOLTAGE = runner.SEAM_VOLTAGE
CURRENT = runner.SEAM_CURRENT
CHIP_CHANNEL = {VOLTAGE: runner.CHIP_VOLTAGE, CURRENT: runner.CHIP_CURRENT}

#: The order the run presents its stretches of samples in.
ORDER = ["short", "complete", "sine50", "sine60", "refresh", "after-restart", "silent",
         "resumed", "late"]


UNIT_READS = {
    "products": [
        "build:stm32",
    ],
    "paths": [
        "firmware/emulation/scripts/",
        "firmware/emulation/peripherals/",
        "firmware/emulation/platform/",
        "firmware/emulation/tools/pins.json",
        "firmware/params/",
        "firmware/src/hw/stm32/hw_stm32.c",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
        "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
        "docs/sunbeam-em7000/connector-pinouts.md",
    ],
    "tools": [
        "python",
        "emulator",
        "cc",
    ],
}


class _RunsTheCheck:
    """What a class that reads the run starts from: the run, made once for the
    process by the first such class to start and shared by the rest, never for
    the module as a whole. It holds no test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not FINDINGS:
            FINDINGS.update(runner.run())
            HOST["library"] = runner.host_library()


def samples_through(label, restart_after=None):
    """Every sample the chip presented up to and including stretch `label`, from
    the start or from the last reset of the machine."""
    taken = []
    for stretch in ORDER:
        if stretch == restart_after:
            taken = []
        taken += FINDINGS["segments"][stretch]
        if stretch == label:
            return taken
    raise KeyError(label)


def window(label, restart_after=None):
    """The 390 samples the reading after stretch `label` is taken over."""
    return samples_through(label, restart_after)[-runner.WINDOW:]


def reading(label, channel, kind="reading"):
    return FINDINGS[kind][label][channel]


def record(label):
    return FINDINGS["store"][label]["bytes"]


def host(samples, channel, record_bytes=None):
    """The host build's reading of `channel` over `samples` under a record, or at
    the drawn scale with none."""
    if record_bytes is None:
        correction = runner.Correction(1000000, 0)
    else:
        state, corrections = runner.host_corrections(HOST["library"], record_bytes)
        assert state == runner.RECORD_VERIFIED, "the record the store holds does not verify"
        correction = corrections[CHIP_CHANNEL[channel]]
    return runner.host_reading(HOST["library"], samples, CHIP_CHANNEL[channel], correction)


def true_rms_milli(samples, channel):
    codes = [s[CHIP_CHANNEL[channel]] for s in samples]
    return math.sqrt(sum(c * c for c in codes) / len(codes)) * \
        runner.MILLI_PER_CODE[CHIP_CHANNEL[channel]]


class TheReadingIsTheWindowsRootMeanSquare(_RunsTheCheck, unittest.TestCase):

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_each_channel_reports_absent_until_a_full_window_of_samples_exists(self):
        for label in ("short", "complete"):
            fed = FINDINGS["fed"][label]
            self.assertEqual(fed["presented"], fed["read"], "a sample of %s went unread" % label)
        self.assertEqual(runner.WINDOW - 1, len(FINDINGS["segments"]["short"]))
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                self.assertEqual(HW_READING_ABSENT, reading("start", channel)["status"])
                self.assertEqual(HW_READING_ABSENT, reading("short", channel)["status"],
                                 "a reading was given before a whole window of samples existed")
                self.assertEqual(HW_READING_VALID, reading("complete", channel)["status"],
                                 "the window's last sample did not make the reading valid")
                self.assertEqual(host(window("complete"), channel),
                                 reading("complete", channel)["value_milli"])
        # After a reset the window starts empty again.
        for channel in (VOLTAGE, CURRENT):
            self.assertEqual(HW_READING_ABSENT, reading("restart", channel)["status"])

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_the_reading_is_the_root_mean_square_at_50_and_60_hz_and_the_host_builds_figure(self):
        for label, frequency in (("sine50", 50.0), ("sine60", 60.0)):
            samples = window(label)
            for channel in (VOLTAGE, CURRENT):
                with self.subTest(frequency=frequency, channel=channel):
                    got = reading(label, channel)
                    self.assertEqual(HW_READING_VALID, got["status"])
                    self.assertEqual(host(samples, channel), got["value_milli"],
                                     "the target and the host computed different readings")
                    # The window's own root-mean-square, to the rounding of one
                    # code in the root and half a thousandth in the output.
                    expected = true_rms_milli(samples, channel)
                    tolerance = runner.MILLI_PER_CODE[CHIP_CHANNEL[channel]] + 0.5
                    self.assertLessEqual(abs(got["value_milli"] - expected), tolerance)
                    # And within a fraction of a percent of the sine's: the
                    # window holds whole cycles at either frequency, nearly.
                    nominal = (runner.VOLTS_RMS if channel == VOLTAGE else runner.AMPS_RMS) * 1000
                    self.assertLess(abs(got["value_milli"] - nominal) / nominal, 0.002)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_a_reading_is_refreshed_by_one_control_steps_samples(self):
        # 39 samples are one 10 ms control step's worth at 256 us each.
        self.assertEqual(39, len(FINDINGS["segments"]["refresh"]))
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                before = reading("sine60", channel)["value_milli"]
                after = reading("refresh", channel)["value_milli"]
                self.assertNotEqual(before, after,
                                    "one control step's samples did not move the reading")
                self.assertEqual(host(window("refresh"), channel), after)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_the_channels_are_reported_failed_when_the_chip_does_not_answer(self):
        self.assertEqual(0, FINDINGS["fed"]["silent"]["read"])
        for label in ("silent", "stale", "silent-start"):
            for channel in (VOLTAGE, CURRENT):
                with self.subTest(case=label, channel=channel):
                    got = reading(label, channel)
                    self.assertEqual(HW_READING_FAILED, got["status"])
                    self.assertEqual(0, got["value_milli"])
        # A chip that answers again fills a window and is read once more, so the
        # failures above were the chip's and not the seam's.
        for channel in (VOLTAGE, CURRENT):
            self.assertEqual(HW_READING_VALID, reading("resumed", channel)["status"])
        # A chip silent from the start does not stop the rest of the seam coming up.
        self.assertEqual(1, FINDINGS["init"]["silent-start"])

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_a_port_that_stops_moving_bytes_fails_the_channels_and_is_not_waited_on_again(self):
        # Valid just before, so the failure below is the port's.
        for channel in (VOLTAGE, CURRENT):
            self.assertEqual(HW_READING_VALID, reading("torn-current", channel)["status"])
        first = FINDINGS["edge"]["wedged-first"]
        self.assertEqual(1, first["entered"], "the first data-ready edge was not taken")
        self.assertEqual(0, first["frames"], "the stopped port still exchanged a frame")
        for label in ("wedged", "wedged-later"):
            for channel in (VOLTAGE, CURRENT):
                with self.subTest(case=label, channel=channel):
                    got = reading(label, channel)
                    self.assertEqual(HW_READING_FAILED, got["status"])
                    self.assertEqual(0, got["value_milli"])
                    self.assertEqual(CALIBRATED, got["calibration"])
        # Every later edge would hold the core at the top priority for the
        # exchange's whole bound again; the interrupt is off, so none is taken.
        self.assertEqual(0, FINDINGS["edge"]["wedged-second"]["entered"],
                         "a data-ready edge after the port stopped was taken again")

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_the_chip_is_read_on_spi3_and_the_pins_the_records_gives_and_set_up_as_the_board_assumes(self):
        self.assertEqual({"select": ("A", 15), "data_ready": ("C", 6), "reset": ("C", 8)},
                         FINDINGS["pins"])
        # The chip as the firmware left it: channel 0 (the shunt) at gain 32 and
        # channel 1 (the divider) at gain 1, oversampling 1024 with the clock
        # divided by 2, its isolated supply on, its reset flag cleared.
        chip = FINDINGS["chip"]["first"]
        self.assertEqual(0x0005, chip[0x04])
        self.assertEqual(0x030E, chip[0x03])
        self.assertEqual(0x0001, chip[0x31])
        self.assertEqual(0x0110, chip[0x02])
        # The firmware held the record's reset pin low and released it before it
        # first addressed the chip.
        reset_bit = 1 << FINDINGS["pins"]["reset"][1]
        writes = [int(value, 16) for value in re.findall(
            r"gpioPort%s: \[cpu: 0x[0-9A-F]+\] WriteUInt32 to 0x18 \(\w+\), value 0x([0-9A-F]+)"
            % FINDINGS["pins"]["reset"][0], FINDINGS["log_text"])]
        reset_writes = [w for w in writes if w & (reset_bit | reset_bit << 16)]
        self.assertGreaterEqual(len(reset_writes), 2)
        self.assertEqual(reset_bit << 16, reset_writes[0], "the reset pin was not driven low first")
        self.assertEqual(reset_bit, reset_writes[1], "the reset pin was not released")
        # Every access the artefact made landed on a register the part declares.
        self.assertEqual([], FINDINGS["undeclared_accesses"])
        self.assertEqual([], FINDINGS["unanswered_writes"])
        self.assertEqual(["40022108"], FINDINGS["unanswered_reads"])


class TheStoredCalibrationIsAppliedPerSample(_RunsTheCheck, unittest.TestCase):

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_a_start_with_no_record_marks_both_mains_readings_uncalibrated(self):
        self.assertEqual(STORE_ABSENT, FINDINGS["store"]["first"]["state"])
        self.assertEqual(b"\xff" * 64, record("first"))
        for label in ("start", "short", "sine50", "refresh"):
            for channel in (VOLTAGE, CURRENT):
                with self.subTest(label=label, channel=channel):
                    self.assertEqual(UNCALIBRATED, reading(label, channel)["calibration"])

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_the_first_reading_after_the_images_own_verified_write_is_corrected_and_calibrated(self):
        self.assertEqual(1, FINDINGS["write"]["first"])
        self.assertEqual(STORE_VERIFIED, FINDINGS["store"]["first-write"]["state"])
        state, corrections = runner.host_corrections(HOST["library"], record("first-write"))
        self.assertEqual(runner.RECORD_VERIFIED, state)
        written = runner.WRITES["first"]
        self.assertEqual((written[0], written[1]), (corrections[runner.CHIP_VOLTAGE].gain_ppm,
                                                    corrections[runner.CHIP_VOLTAGE].offset_codes))
        self.assertEqual((written[2], written[3]), (corrections[runner.CHIP_CURRENT].gain_ppm,
                                                    corrections[runner.CHIP_CURRENT].offset_codes))
        samples = window("refresh")
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                got = reading("first-write", channel)
                self.assertEqual(CALIBRATED, got["calibration"])
                self.assertEqual(host(samples, channel, record("first-write")), got["value_milli"])
                self.assertNotEqual(reading("refresh", channel)["value_milli"], got["value_milli"],
                                    "the stored gain and offset were not applied")

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_the_gain_and_the_offset_are_each_applied_to_each_sample(self):
        samples = window("after-restart")
        stored = record("restart")
        _, corrections = runner.host_corrections(HOST["library"], stored)
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                got = reading("after-restart", channel)["value_milli"]
                correction = corrections[CHIP_CHANNEL[channel]]
                codes = [s[CHIP_CHANNEL[channel]] for s in samples]
                scale = runner.MILLI_PER_CODE[CHIP_CHANNEL[channel]]
                gain = correction.gain_ppm / 1e6
                per_sample = math.sqrt(sum(((c - correction.offset_codes) * gain) ** 2
                                           for c in codes) / len(codes)) * scale
                raw_rms = math.sqrt(sum(c * c for c in codes) / len(codes))
                offset_after = (raw_rms - correction.offset_codes) * gain * scale
                gain_ignored = math.sqrt(sum((c - correction.offset_codes) ** 2
                                             for c in codes) / len(codes)) * scale
                offset_ignored = raw_rms * gain * scale
                self.assertLessEqual(abs(got - per_sample), scale + 0.5)
                for wrong in (offset_after, gain_ignored, offset_ignored):
                    self.assertGreater(abs(got - wrong), scale + 0.5)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_a_reset_of_the_emulated_machine_keeps_the_stored_values_and_starts_calibrated(self):
        self.assertEqual(1, FINDINGS["init"]["restart"])
        self.assertEqual(STORE_VERIFIED, FINDINGS["store"]["restart"]["state"])
        self.assertEqual(record("first-write"), record("restart"))
        samples = window("after-restart", restart_after="after-restart")
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                self.assertEqual(CALIBRATED, reading("restart", channel)["calibration"])
                got = reading("after-restart", channel)
                self.assertEqual(CALIBRATED, got["calibration"])
                self.assertEqual(host(samples, channel, record("restart")), got["value_milli"])
                self.assertNotEqual(host(samples, channel), got["value_milli"],
                                    "the values written before the reset were not in use after it")

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_a_reading_taken_while_a_write_is_in_progress_keeps_the_previous_values_and_state(self):
        samples = window("after-restart", restart_after="after-restart")
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                during = reading("during-write", channel, kind="nested")
                self.assertEqual(reading("after-restart", channel), during)
                self.assertEqual(host(samples, channel, record("restart")), during["value_milli"])
                after = reading("second-write", channel)
                self.assertEqual(host(samples, channel, record("second-write")), after["value_milli"])
                self.assertNotEqual(during["value_milli"], after["value_milli"])
        self.assertEqual(1, FINDINGS["write"]["second"])

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_a_write_failing_its_verification_changes_neither_values_nor_state_in_use(self):
        for label in ("read-error", "mismatch"):
            with self.subTest(case=label):
                self.assertEqual(0, FINDINGS["write"][label])
                self.assertEqual(STORE_FAILED, FINDINGS["store"][label]["state"])
                for channel in (VOLTAGE, CURRENT):
                    self.assertEqual(reading("second-write", channel), reading(label, channel))
        # The read-error write did reach the flash whole; only its read was refused.
        state, _ = runner.host_corrections(HOST["library"], record("read-error"))
        self.assertEqual(runner.RECORD_VERIFIED, state)
        state, _ = runner.host_corrections(HOST["library"], record("mismatch"))
        self.assertEqual(runner.RECORD_FAILED, state)
        # A later write that verifies ends the failed verification, without a restart.
        self.assertEqual(1, FINDINGS["write"]["recovered"])
        self.assertEqual(STORE_VERIFIED, FINDINGS["store"]["recovered"]["state"])
        samples = window("after-restart", restart_after="after-restart")
        for channel in (VOLTAGE, CURRENT):
            self.assertEqual(host(samples, channel, record("recovered")),
                             reading("recovered", channel)["value_milli"])


    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
    def test_a_reading_interrupted_by_a_whole_write_keeps_one_writes_values_and_state(self):
        samples = window("late", restart_after="late")
        self.assertEqual(record("recovered"), record("before-torn-voltage"))
        for channel, label in ((VOLTAGE, "torn-voltage"), (CURRENT, "torn-current")):
            with self.subTest(channel=channel):
                self.assertEqual(1, FINDINGS["write"][label])
                self.assertEqual(STORE_VERIFIED, FINDINGS["store"][label]["state"])
                before, after = record("before-" + label), record(label)
                self.assertNotEqual(host(samples, channel, before), host(samples, channel, after))
                got = reading(label, channel, kind="nested")
                self.assertEqual(HW_READING_VALID, got["status"])
                self.assertEqual(CALIBRATED, got["calibration"])
                self.assertEqual(host(samples, channel, before), got["value_milli"],
                                 "the reading paired what was in use when it began with the "
                                 "correction of a write made part-way through it")
                # The next reading takes the new write's, all of it.
                following = reading(label, channel)
                self.assertEqual(CALIBRATED, following["calibration"])
                self.assertEqual(host(samples, channel, after), following["value_milli"])


class TheCalibrationStateStandsApartFromTheStatus(_RunsTheCheck, unittest.TestCase):

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C4: The calibration state is reported alongside the reading's absent, failed or valid status and is not derived from it. A test, in both the simulated build and the emulated machine, fails if any sensor channel other than the two mains channels reports a calibration state other than not applicable, whatever its status, or if a mains reading whose status is absent or failed does not carry the calibration state the store gives it. Out of scope: how a consumer acts on the state, which the increments that read it decide.
    def test_every_other_channel_reports_not_applicable_whatever_its_status(self):
        seen = set()
        for label in ("calibrated", "converter-failed"):
            for channel, got in FINDINGS["other"][label].items():
                with self.subTest(label=label, channel=channel):
                    self.assertNotIn(channel, (VOLTAGE, CURRENT))
                    self.assertEqual(NOT_APPLICABLE, got["calibration"])
                    seen.add(got["status"])
        self.assertEqual(SENSOR_CHANNEL_COUNT - 2, len(FINDINGS["other"]["calibrated"]))
        self.assertEqual({HW_READING_ABSENT, HW_READING_FAILED, HW_READING_VALID}, seen)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C4: The calibration state is reported alongside the reading's absent, failed or valid status and is not derived from it. A test, in both the simulated build and the emulated machine, fails if any sensor channel other than the two mains channels reports a calibration state other than not applicable, whatever its status, or if a mains reading whose status is absent or failed does not carry the calibration state the store gives it. Out of scope: how a consumer acts on the state, which the increments that read it decide.
    def test_a_mains_reading_absent_or_failed_carries_the_state_the_store_gives_it(self):
        for label, status, calibration in (
                ("start", HW_READING_ABSENT, UNCALIBRATED),
                ("restart", HW_READING_ABSENT, CALIBRATED),
                ("silent", HW_READING_FAILED, CALIBRATED),
                ("silent-start", HW_READING_FAILED, CALIBRATED),
                ("converter-failed-start", HW_READING_FAILED, CALIBRATED)):
            for channel in (VOLTAGE, CURRENT):
                with self.subTest(label=label, channel=channel):
                    got = reading(label, channel)
                    self.assertEqual(status, got["status"])
                    self.assertEqual(calibration, got["calibration"])
        self.assertEqual(STORE_VERIFIED, FINDINGS["store"]["silent-start"]["state"])


    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C4: The calibration state is reported alongside the reading's absent, failed or valid status and is not derived from it. A test, in both the simulated build and the emulated machine, fails if any sensor channel other than the two mains channels reports a calibration state other than not applicable, whatever its status, or if a mains reading whose status is absent or failed does not carry the calibration state the store gives it. Out of scope: how a consumer acts on the state, which the increments that read it decide.
    def test_a_start_that_fails_before_the_chip_still_gives_the_mains_readings_the_stored_state(self):
        # The start fails at the converter, before the serial port and the chip
        # are reached, with a verified record in flash from the image's own write.
        self.assertEqual(0, FINDINGS["init"]["converter-failed-start"])
        self.assertEqual(STORE_VERIFIED, FINDINGS["store"]["converter-failed-start"]["state"])
        self.assertEqual(record("recovered"), record("converter-failed-start"))
        for channel in (VOLTAGE, CURRENT):
            with self.subTest(channel=channel):
                got = reading("converter-failed-start", channel)
                self.assertEqual(HW_READING_FAILED, got["status"])
                self.assertEqual(0, got["value_milli"])
                self.assertEqual(CALIBRATED, got["calibration"],
                                 "a failed start left the mains readings without the stored state")

SENSOR_CHANNEL_COUNT = 8


if __name__ == "__main__":
    unittest.main()
