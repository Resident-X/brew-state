"""What the target artefact's converter bring-up and sensor reads have to have
done under emulation, on each silicon revision the board may carry.

Each revision is run once for the whole suite (converter_check.py drives the
cases) and every assertion reads what that run's converter model saw. The
settings held to are the ones the converter resolution and settling record states
for the pin each channel is read on.
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
FIRMWARE_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
REPOSITORY_DIR = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))
sys.path.insert(0, TOOLS)

import run_converter_check as runner  # noqa: E402
import seam_channels  # noqa: E402

RECORD = os.path.join(
    REPOSITORY_DIR, "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")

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


def setUpModule():
    RUNS["Y"] = runner.run("Y")
    RUNS["V"] = runner.run("V", build=False)


def record():
    with open(RECORD, encoding="utf-8") as handle:
        return json.load(handle)


def wired():
    """{sensor channel index: the record's entry for the pin it is read on}."""
    channels = record()["channels"]
    return {index: channels["P%s%d" % pin]
            for index, pin in seam_channels.sensor_input_pins().items()}


def sensor_count():
    return len(seam_channels.sensor_channels())


def instances():
    return seam_channels.converter_instances()


class EveryConverterIsCalibratedBeforeItConverts(unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_each_instance_has_both_calibrations_done_by_the_end_of_initialisation(self):
        for revision, run in RUNS.items():
            self.assertEqual(1, run["init"]["first"])
            for instance in instances():
                with self.subTest(revision=revision, instance=instance):
                    self.assertEqual(CALIBRATED_BOTH, run["calibrated"][instance])
            # Initialisation itself converts nothing.
            self.assertEqual(0, run["first_starts"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_no_instance_started_a_conversion_before_both_calibrations(self):
        for revision, run in RUNS.items():
            for instance in instances():
                with self.subTest(revision=revision, instance=instance):
                    converter = run["converter"][instance]
                    self.assertEqual(0, converter["early"])
                    self.assertGreater(sum(converter["conversions"]), 0)


class AFailedCalibrationLeavesEveryChannelFailed(unittest.TestCase):
    def assert_channels_read_failed_or_absent(self, run, label):
        reads = run["reads"][label]
        self.assertEqual(sensor_count(), len(reads))
        for channel, (status, value) in reads.items():
            with self.subTest(case=label, channel=channel):
                self.assertEqual(FAILED if channel in wired() else ABSENT, status)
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
                self.assertEqual(VALID if channel in wired() else ABSENT, status)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_an_error_or_a_calibration_that_never_completes_fails_initialisation_and_reads(self):
        for revision, run in RUNS.items():
            for instance in instances():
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


class ChannelsAreSampledWithTheRecordedSettings(unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_converter_clock_boost_and_booster_are_the_records_on_each_revision(self):
        settings = record()["settings"]
        for revision, run in RUNS.items():
            for instance in instances():
                with self.subTest(revision=revision, instance=instance):
                    converter = run["converter"][instance]
                    self.assertEqual(
                        settings["converter_clock_nominal_hz"], converter["clock_hz"])
                    expected = (int(settings["boost_rev_y"]) if revision == "Y"
                                else int(settings["boost_rev_v"], 2))
                    self.assertEqual(expected, converter["boost"])
                    self.assertEqual(
                        settings["io_analog_switch_booster"] == "enabled", converter["booster"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_every_channel_is_acquired_for_at_least_the_time_its_pin_requires(self):
        for revision, run in RUNS.items():
            (instance,) = instances()
            acquired = run["converter"][instance]["acquired_ns"]
            conversions = run["converter"][instance]["conversions"]
            for channel, entry in wired().items():
                with self.subTest(revision=revision, channel=channel):
                    self.assertEqual(1, conversions[channel], "the channel was not converted once")
                    self.assertAlmostEqual(
                        entry["sampling_time_cycles"] / entry["converter_clock_nominal_hz"] * 1e9,
                        acquired[channel], delta=1)
                    self.assertGreaterEqual(
                        acquired[channel] / 1e9, entry["acquisition_time_min_s"])
            self.assertEqual(len(wired()), run["read_starts"]["first"],
                             "reading each channel once asked for other than one conversion each: "
                             "the record requires no ordering and no discarded conversion")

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
            for instance in instances():
                with self.subTest(revision=revision, instance=instance):
                    self.assertEqual((FAILED, 0), run["withheld"][instance])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_a_conversion_that_did_not_complete_still_holds_the_repeat_interval(self):
        for revision, run in RUNS.items():
            for instance in instances():
                with self.subTest(revision=revision, instance=instance):
                    again = run["timed"]["after-withheld/%s" % instance]
                    self.assertEqual(
                        (FAILED, 0, 0),
                        (again["status"], again["value_milli"], again["starts"]))


class TheRunsStayOnTheSelectedPartsMachine(unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C5: Calibration and sampling changes stay behind the hardware seam and the closed loop still runs
    def test_the_new_bring_up_touches_only_registers_the_part_declares(self):
        for revision, run in RUNS.items():
            with self.subTest(revision=revision):
                self.assertEqual([], run["undeclared_accesses"])
                self.assertEqual([SECOND_CONVERTER_CONTROL], run["unanswered_reads"])
                self.assertEqual(
                    [REVISION_Y_BUS_WORKAROUND] if revision == "Y" else [],
                    run["unanswered_writes"])


class AnInstanceNobodyModelsIsRefused(unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_converter_added_to_the_implementation_without_a_model_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "hw.c"), "w", encoding="utf-8") as handle:
                handle.write("a.Instance = ADC1;\nb.Instance = ADC3; /* c.Instance = ADC2 */\n")
            found = seam_channels.converter_instances(directory)
        self.assertEqual(["ADC1", "ADC3"], found)
        with self.assertRaises(runner.base.EmulationError):
            runner.converters(RUNS["V"]["svd"], found)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_converter_given_or_named_in_a_form_not_read_is_refused(self):
        for seeded in ("hadc->Instance = ADC2;", "b.Instance = (ADC_TypeDef *)ADC2;",
                       "b.Instance = SECOND;", "table[0]->Instance = other;",
                       "LL_ADC_REG_StartConversion(ADC2);",
                       "static ADC_TypeDef *const all[] = { ADC1, ADC3 };",
                       "#define SECOND ((ADC_TypeDef *)ADC2_BASE)"):
            with self.subTest(seeded=seeded), tempfile.TemporaryDirectory() as directory:
                with open(os.path.join(directory, "hw.c"), "w", encoding="utf-8") as handle:
                    handle.write("a.Instance = ADC1;\n%s\n" % seeded)
                with self.assertRaises(seam_channels.Unreadable):
                    seam_channels.converter_instances(directory)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_an_implementation_naming_no_converter_is_refused_rather_than_read_as_none(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(seam_channels.Unreadable):
                seam_channels.converter_instances(directory)


if __name__ == "__main__":
    unittest.main()
