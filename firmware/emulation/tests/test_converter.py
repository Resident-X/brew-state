"""What the target artefact's converter bring-up and sensor reads have to have
done under emulation, on each silicon revision the board may carry.

Each revision is run once for the whole suite (converter_check.py drives the
cases) and every assertion reads what that run's converter model saw. The
settings held to are the ones the converter resolution and settling record states
for the pin each channel is read on, by the one comparator in converter_drift.py;
it is shown to fail by giving it the same observation and a copy of the record
altered for each kind of drift.
"""

import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import converter_drift  # noqa: E402
import register_map  # noqa: E402
import run_converter_check as runner  # noqa: E402
import seam_channels  # noqa: E402

ABSENT, FAILED, VALID = 0, 1, 2

CALIBRATED_BOTH = 3

#: The fault cases the run drives on each converter instance.
CALIBRATION_FAULTS = (
    "offset-never-completes", "linearity-never-completes", "calibration-error")

#: The one access of a run that nothing answers on every revision: the vendor's
#: bring-up reading the second converter's control register.
SECOND_CONVERTER_CONTROL = "40022108"

#: Revision Y's start-up code also writes the bus matrix's workaround register,
#: which the machine maps nothing to.
REVISION_Y_BUS_WORKAROUND = "51008108"

RUNS = {}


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
        "docs/sunbeam-em7000/converter-resolution-and-settling.json",
    ],
    "tools": [
        "python",
        "emulator",
    ],
}


class _RunsTheConverter:
    """What a class that reads the run starts from: the run, made once for the
    process by the first such class to start and shared by the rest, never for
    the module as a whole. It holds no test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not RUNS:
            RUNS["Y"] = runner.run("Y")
            RUNS["V"] = runner.run("V", build=False)


def record():
    return converter_drift.load_record()


def wired():
    """{sensor channel index: the record's entry for the pin it is read on}."""
    channels = record()["channels"]
    return {index: channels["P%s%d" % pin]
            for index, pin in seam_channels.sensor_input_pins().items()}


def sensor_count():
    return len(seam_channels.sensor_channels())


def mains():
    """The sensor channels read from the mains measurement chip: fitted, and read
    through no converter input. The converter run gives the chip no samples and
    reads past its start allowance, so they report failed in every case for that
    reason, whether or not the converters' bring-up failed."""
    return set(index for index, name in seam_channels.sensor_channels().items()
               if "MAINS" in name)


def observed(revision):
    return RUNS[revision]["observation"]


class EveryConverterIsCalibratedBeforeItConverts(_RunsTheConverter, unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_each_instance_brought_up_has_both_calibrations_done_by_the_end_of_initialisation(self):
        for revision, run in RUNS.items():
            self.assertEqual(1, run["init"]["first"])
            self.assertIn("ADC1", observed(revision)["converters"])
            self.assertEqual([], observed(revision)["unmodelled"])
            for instance in observed(revision)["converters"]:
                with self.subTest(revision=revision, instance=instance):
                    self.assertEqual(CALIBRATED_BOTH, run["calibrated"][instance])
            # Initialisation itself converts nothing.
            self.assertEqual(0, run["first_starts"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_no_instance_started_a_conversion_before_both_calibrations(self):
        for revision, run in RUNS.items():
            for instance in observed(revision)["converters"]:
                with self.subTest(revision=revision, instance=instance):
                    converter = run["converter"][instance]
                    self.assertEqual(0, converter["early"])
                    self.assertGreater(sum(converter["conversions"]), 0)
                    # Nor in any of the reads that follow an initialisation again.
                    self.assertEqual(0, run["early_after_observation"][instance])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_second_instance_the_artefact_writes_is_found_and_reported_as_unmodelled(self):
        run = RUNS["V"]
        second, third = (register_map.peripheral_map(run["svd"], name)[0]
                         for name in ("ADC2", "ADC3"))
        for name, address in (("ADC2", second + 0x08), ("ADC3", third + 0x08)):
            with self.subTest(instance=name):
                used, unmodelled = converter_drift.converters_used(
                    run["accesses"], run["unanswered_writes"] + ["%x" % address], run["svd"])
                self.assertEqual((["ADC1", name], [name]), (used, unmodelled))
                observation = dict(observed("V"), converters=used, unmodelled=unmodelled)
                found = converter_drift.findings(observation, record())
                self.assertEqual(["converter"], [f.split(":")[0] for f in found])
                self.assertIn(name, found[0])


class AFailedCalibrationLeavesEveryChannelFailed(_RunsTheConverter, unittest.TestCase):
    def assert_channels_read_failed_or_absent(self, run, label):
        reads = run["reads"][label]
        self.assertEqual(sensor_count(), len(reads))
        for channel, (status, value) in reads.items():
            with self.subTest(case=label, channel=channel):
                self.assertEqual(FAILED if channel in wired() or channel in mains() else ABSENT,
                                 status)
                self.assertEqual(0, value, "a reading that is not valid carries no value")
        self.assertEqual(0, run["read_starts"][label], "a conversion was started")

    def assert_case(self, run, case):
        outcome = run["case"][case]
        self.assertEqual(0, outcome["init"], "initialisation reported success")
        self.assertEqual(0, outcome["starts"], "a conversion was started")
        # For the rest of the run, however long after.
        self.assert_channels_read_failed_or_absent(run, case)
        self.assert_channels_read_failed_or_absent(run, case + "/later")
        # Until a later initialisation in which every calibration succeeds.
        self.assertEqual(1, run["recovered"][case])
        for channel, (status, _) in run["reads"][case + "/recovered"].items():
            with self.subTest(case=case, recovered=channel):
                # The run gives the mains measurement chip no samples and reads
                # a second after the recovered start, past the chip's start
                # allowance, so both mains channels report failed as overdue.
                if channel in mains():
                    expected = FAILED
                elif channel in wired():
                    expected = VALID
                else:
                    expected = ABSENT
                self.assertEqual(expected, status)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_an_error_or_a_calibration_that_never_completes_fails_initialisation_and_reads(self):
        for revision, run in RUNS.items():
            for instance in observed(revision)["converters"]:
                for fault in CALIBRATION_FAULTS:
                    with self.subTest(revision=revision, instance=instance, fault=fault):
                        self.assert_case(run, "%s/%s" % (instance, fault))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_a_crystal_that_does_not_start_fails_initialisation_and_reads(self):
        for revision, run in RUNS.items():
            with self.subTest(revision=revision):
                self.assert_case(run, "crystal-does-not-start")

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_a_read_before_any_calibration_reads_as_failed(self):
        for revision, run in RUNS.items():
            with self.subTest(revision=revision):
                self.assert_channels_read_failed_or_absent(run, "before-init")


class ChannelsAreSampledWithTheRecordedSettings(_RunsTheConverter, unittest.TestCase):
    def channels(self):
        """(revision, pin, what was observed on it, the record's entry for it)."""
        pins = {"P%s%d" % pin for index, pin in seam_channels.sensor_input_pins().items()
                if index in seam_channels.converter_inputs()}
        for revision in RUNS:
            self.assertEqual(pins, set(observed(revision)["channels"]))
            for pin, channel in observed(revision)["channels"].items():
                yield revision, pin, channel, record()["channels"][pin]

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_every_conversion_has_the_records_clock_boost_and_booster_on_each_revision(self):
        settings = record()["settings"]
        for revision, pin, channel, entry in self.channels():
            boost = (int(settings["boost_rev_y"]) if revision == "Y"
                     else int(settings["boost_rev_v"], 2))
            with self.subTest(revision=revision, pin=pin):
                self.assertTrue(channel["conversions"])
                for conversion in channel["conversions"]:
                    self.assertEqual(
                        (converter_drift.KERNEL_PERIPHERAL_CLOCK,
                         converter_drift.PERIPHERAL_CRYSTAL, converter_drift.ASYNCHRONOUS, 1),
                        tuple(conversion[name] for name in (
                            "kernel_selection", "peripheral_selection", "clock_mode",
                            "crystal_running")))
                    self.assertEqual(
                        settings["prescaler_rev_%s" % revision.lower()], conversion["division"])
                    self.assertEqual(entry["converter_clock_nominal_hz"], conversion["clock_hz"])
                    self.assertEqual(boost, conversion["boost"])
                    self.assertEqual(settings["io_analog_switch_booster"] == "enabled",
                                     bool(conversion["booster"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_one_read_converts_the_channel_once_for_at_least_the_time_its_pin_requires(self):
        for revision, pin, channel, entry in self.channels():
            with self.subTest(revision=revision, pin=pin):
                # The record asks for no ordering and no discarded conversion.
                (conversion,) = channel["read"]
                self.assertEqual(channel["sensor"], conversion["input"])
                cycles = conversion["sample_half_cycles"] / 2.0
                self.assertEqual(entry["sampling_time_cycles"], cycles)
                self.assertGreaterEqual(
                    cycles / conversion["clock_hz"], entry["acquisition_time_min_s"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_read_back_to_back_no_channel_is_converted_again_sooner_than_the_interval(self):
        for revision, pin, channel, entry in self.channels():
            with self.subTest(revision=revision, pin=pin):
                index = channel["sensor"]
                for label in ("single/%d" % index, "initialised-again/%d" % index, "in-turn",
                              "in-turn-initialised-again"):
                    runs = [c for c in RUNS[revision]["conversions"][label]
                            if c["input"] == index]
                    self.assertGreaterEqual(len(runs), 3, "%s was not read for long" % label)
                # No sooner than the record assumes, and within a tick of it: the
                # reads did press up against whatever holds them apart.
                self.assertGreaterEqual(
                    channel["shortest_start_to_start_s"], entry["repeat_interval_min_s"])
                self.assertLess(
                    channel["shortest_start_to_start_s"], entry["repeat_interval_min_s"] + 0.001)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_a_read_sooner_than_the_repeat_interval_fails_and_starts_nothing(self):
        interval_ms = max(e["repeat_interval_min_s"] for e in wired().values()) * 1000
        self.assertEqual(5, interval_ms)
        # The tick has 1 ms resolution, so two ticks five apart may be little
        # more than four milliseconds apart: six apart is the first read allowed.
        for revision, run in RUNS.items():
            timed = run["timed"]
            for label in ("same-tick", "five-ticks", "refused-between", "five-over-the-wrap",
                          "soon-after-reinit"):
                with self.subTest(revision=revision, refused=label):
                    self.assertEqual(FAILED, timed[label]["status"])
                    self.assertEqual(0, timed[label]["value_milli"], "an earlier value stood in")
                    self.assertEqual(0, timed[label]["starts"])
            for label in ("start", "six-ticks", "six-after-the-last-start", "before-the-wrap",
                          "six-over-the-wrap", "before-reinit", "later-after-reinit"):
                with self.subTest(revision=revision, allowed=label):
                    self.assertEqual(VALID, timed[label]["status"])
                    self.assertEqual(1, timed[label]["starts"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_one_channels_interval_does_not_hold_another_back(self):
        for revision, run in RUNS.items():
            with self.subTest(revision=revision):
                other = run["timed"]["other-channel"]
                self.assertEqual((1, VALID, 1), (other["channel"], other["status"], other["starts"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_a_conversion_that_does_not_complete_reads_the_channel_as_failed(self):
        for revision, run in RUNS.items():
            for instance in observed(revision)["converters"]:
                with self.subTest(revision=revision, instance=instance):
                    self.assertEqual((FAILED, 0), run["withheld"][instance])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_a_conversion_that_did_not_complete_still_holds_the_repeat_interval(self):
        for revision, run in RUNS.items():
            for instance in observed(revision)["converters"]:
                with self.subTest(revision=revision, instance=instance):
                    again = run["timed"]["after-withheld/%s" % instance]
                    self.assertEqual(
                        (FAILED, 0, 0),
                        (again["status"], again["value_milli"], again["starts"]))


class TheRunsStayOnTheSelectedPartsMachine(_RunsTheConverter, unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C5: Calibration and sampling changes stay behind the hardware seam and the closed loop still runs
    def test_the_new_bring_up_touches_only_registers_the_part_declares(self):
        for revision, run in RUNS.items():
            with self.subTest(revision=revision):
                self.assertEqual([], run["undeclared_accesses"])
                self.assertEqual([SECOND_CONVERTER_CONTROL], run["unanswered_reads"])
                self.assertEqual(
                    [REVISION_Y_BUS_WORKAROUND] if revision == "Y" else [],
                    run["unanswered_writes"])


class TheDriftCheckHoldsTheObservedSettingsToTheRecord(_RunsTheConverter, unittest.TestCase):
    """The real observation of each revision and the real comparator, against the
    record as it stands and against copies of it altered."""

    def drift(self, revision, change):
        altered = copy.deepcopy(record())
        change(altered)
        return converter_drift.findings(observed(revision), altered)

    def assert_drift(self, revision, kind, change, pins):
        """The altered record draws findings of one kind, naming exactly `pins`."""
        found = self.drift(revision, change)
        self.assertEqual({kind}, {finding.split(":")[0] for finding in found}, found)
        self.assertEqual(
            set(pins),
            {pin for pin in observed(revision)["channels"]
             if any(" %s" % pin in finding for finding in found)}, found)

    def every_pin(self):
        pins = sorted(observed("V")["channels"])
        self.assertEqual(len(wired()), len(pins))
        return pins

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_the_artefact_as_it_stands_has_no_finding_on_either_revision(self):
        for revision in RUNS:
            with self.subTest(revision=revision):
                self.assertEqual([], converter_drift.findings(observed(revision), record()))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_clock_the_record_does_not_cover_fails(self):
        for revision in RUNS:
            prescaler = "prescaler_rev_%s" % revision.lower()
            with self.subTest(revision=revision, altered=prescaler):
                self.assert_drift(revision, "converter clock",
                                  lambda r: r["settings"].update({prescaler: 16}),
                                  self.every_pin())
            with self.subTest(revision=revision, altered="source"):
                self.assert_drift(revision, "converter clock",
                                  lambda r: r["settings"].update(converter_clock_source_hz=25e6),
                                  self.every_pin())
            for pin in self.every_pin():
                with self.subTest(revision=revision, altered=pin):
                    self.assert_drift(
                        revision, "converter clock",
                        lambda r: r["channels"][pin].update(converter_clock_nominal_hz=500000.0),
                        [pin])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_booster_unlike_the_records_fails(self):
        for revision in RUNS:
            with self.subTest(revision=revision):
                self.assert_drift(
                    revision, "booster",
                    lambda r: r["settings"].update(io_analog_switch_booster="disabled"),
                    self.every_pin())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_boost_mode_unlike_the_records_fails_on_the_revision_it_is_stated_for(self):
        for revision, key, value, other in (("Y", "boost_rev_y", 1, "V"),
                                            ("V", "boost_rev_v", "01", "Y")):
            with self.subTest(revision=revision):
                change = lambda r: r["settings"].update({key: value})
                self.assert_drift(revision, "boost mode", change, self.every_pin())
                self.assertEqual([], self.drift(other, change))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_longer_acquisition_time_stated_for_any_one_pin_fails(self):
        for revision in RUNS:
            for pin in self.every_pin():
                for key, value in (("acquisition_time_min_s", 0.001),
                                   ("sampling_time_cycles", 811.5)):
                    with self.subTest(revision=revision, pin=pin, altered=key):
                        self.assert_drift(revision, "acquisition time",
                                          lambda r: r["channels"][pin].update({key: value}), [pin])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_longer_repeat_interval_stated_for_any_one_pin_fails(self):
        for revision in RUNS:
            for pin in self.every_pin():
                with self.subTest(revision=revision, pin=pin):
                    self.assert_drift(
                        revision, "repeat interval",
                        lambda r: r["channels"][pin].update(repeat_interval_min_s=0.006), [pin])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_stated_ordering_discarded_conversion_or_wait_the_artefact_does_not_perform_fails(self):
        for revision in RUNS:
            for pin in self.every_pin():
                for key, value, kind in (
                        ("conversion_ordering", "after the internal reference", "ordering"),
                        ("conversion_ordering", "none required except after the reference",
                         "ordering"),
                        ("discarded_conversion", "one before each read", "discarded conversion"),
                        ("wait_before_sampling", "2 ms after selection", "wait"),
                        ("wait_before_sampling", "until the front end has settled", "wait")):
                    with self.subTest(revision=revision, pin=pin, stated=value):
                        self.assert_drift(revision, kind,
                                          lambda r: r["channels"][pin].update({key: value}), [pin])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_named_predecessor_must_be_the_one_a_read_converts_first(self):
        for revision in RUNS:
            pins = self.every_pin()
            for place, pin in enumerate(pins):
                first, other = pins[place - 1], pins[place - 2]
                with self.subTest(revision=revision, pin=pin):
                    # The artefact converts nothing ahead of the channel.
                    self.assert_drift(
                        revision, "ordering",
                        lambda r: r["channels"][pin].update(conversion_ordering="after " + first),
                        [pin, first])
                    seen = copy.deepcopy(observed(revision))
                    read = seen["channels"][pin]["read"]
                    read.insert(0, dict(read[-1], input=seen["channels"][first]["sensor"]))
                    for named, count in ((first, 0), (other, 1), (pin, 1)):
                        altered = copy.deepcopy(record())
                        altered["channels"][pin]["conversion_ordering"] = "after " + named
                        found = converter_drift.findings(seen, altered)
                        self.assertEqual(count, len(found), found)
                        self.assertTrue(all(f.startswith("ordering:") for f in found), found)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C4: A check fails when the firmware's acquisition settings drift from the record
    def test_a_pin_with_no_entry_in_the_record_fails(self):
        for revision in RUNS:
            for pin in self.every_pin():
                with self.subTest(revision=revision, pin=pin):
                    self.assert_drift(revision, "record", lambda r: r["channels"].pop(pin), [pin])


if __name__ == "__main__":
    unittest.main()
