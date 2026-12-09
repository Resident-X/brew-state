"""The firmware's channel-to-pin assignment check, against synthetic firmware and records.

The check exists to fail when the firmware and the pin allocation record
disagree about which output is which, so every case that matters is a seeded
fault in an otherwise agreeing pair, and the pair itself is shown to pass. The
vacuous states are tested too -- an empty record, a record naming nothing, a
firmware with no table -- because those are where a comparison reports success
having compared nothing.

Nothing here reads this project's own firmware or any real record. The
vocabulary, the firmware source and the record are synthetic and live in a
temporary directory, so a legitimate change to the machine's channels or pins
does not break these tests. PyYAML is required, not optional: a test that
skipped without it would pass on a host that cannot run the check.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

import yaml  # noqa: F401  -- required; an import failure is the failure

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

from plant_check_fixtures import run_check  # noqa: E402

SCRIPT = "check_pin_assignment.py"

CHANNELS = ["TEST_CHANNEL_ALPHA", "TEST_CHANNEL_BETA", "TEST_CHANNEL_GAMMA"]

VOCABULARY = """
#ifndef MACHINE_ACTUATION_H
#define MACHINE_ACTUATION_H
typedef enum {
    TEST_CHANNEL_ALPHA = 0,
    TEST_CHANNEL_BETA,
    TEST_CHANNEL_GAMMA,
    ACTUATION_CHANNEL_COUNT
} actuation_channel_t;
#endif
"""


#: The lines of the synthetic table, after its port and pin: a plain output and
#: two outputs on compare channels of one timer.
DEFAULT_LINES = [
    ("OUTPUT_DRIVE_PLAIN", "NULL", "0u", "0u"),
    ("OUTPUT_DRIVE_TIM1_CH1", "TIM1", "TIM_CHANNEL_1", "GPIO_AF1_TIM1"),
    ("OUTPUT_DRIVE_TIM1_CH2", "TIM1", "TIM_CHANNEL_2", "GPIO_AF1_TIM1"),
]

#: The drive form the synthetic record states for each channel.
DRIVES = {
    "TEST_CHANNEL_ALPHA": "output",
    "TEST_CHANNEL_BETA": "TIM1_CH1",
    "TEST_CHANNEL_GAMMA": "TIM1_CH2",
}


UNIT_READS = {
    "paths": ["firmware/tools/check_pin_assignment.py"],
    "tools": ["python"],
}


def firmware_source(
    pins=("GPIO_PIN_3", "GPIO_PIN_4", "GPIO_PIN_5"), port="GPIOB", labels=None, ports=None, lines=None
):
    """A firmware source with one positional output line table and the function consuming it.

    `ports` gives each entry its own port; otherwise every entry is on `port`.
    `lines` gives each entry's drive, timer, compare channel and alternate
    function; a place past the default lines is a plain output.
    """
    labels = labels or CHANNELS
    ports = ports or [port] * len(pins)
    lines = lines or DEFAULT_LINES
    rows = []
    for place, (pin, label) in enumerate(zip(pins, labels)):
        drive = lines[place] if place < len(lines) else DEFAULT_LINES[0]
        rows.append(f"    /* {label} */\n    {{ {ports[place]}, {pin}, {', '.join(drive)} }}")
    body = ",\n".join(rows)
    return f"""
#include "hal.h"
/* output_line[] = {{ {{ GPIOB, GPIO_PIN_9, OUTPUT_DRIVE_PLAIN, NULL, 0u, 0u }} }} is only a comment */
static const output_line_t output_line[] = {{
{body}
}};

static bool init_outputs(void)
{{
    for (int i = 0; i < 3; i++) {{
        HAL_GPIO_Init(output_line[i].port, &init);
    }}
    return true;
}}
"""


def record_text(entries=None, extra=""):
    """A pin allocation record; `entries` are (channel, pin) or (channel, pin, drive).

    A pair takes the channel's drive form from DRIVES; a drive of None writes
    no firmware_drive.
    """
    entries = entries if entries is not None else [
        ("TEST_CHANNEL_ALPHA", "PB3"),
        ("TEST_CHANNEL_BETA", "PB4"),
        ("TEST_CHANNEL_GAMMA", "PB5"),
    ]
    lines = ["channels:"]
    for entry in entries:
        channel, pin = entry[0], entry[1]
        drive = entry[2] if len(entry) > 2 else DRIVES.get(channel, "output")
        lines.append(f"  - net: NET_{channel}")
        lines.append(f"    firmware_channel: {channel}")
        if pin is not None:
            lines.append(f"    controller_pin: {pin}")
        if drive is not None:
            lines.append(f"    firmware_drive: '{drive}'")
    return "\n".join(lines) + "\n" + extra


class Pair:
    """A synthetic include directory, firmware source and record on disk."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.include = os.path.join(self.root, "include")
        os.makedirs(self.include)
        self.vocabulary_path = os.path.join(self.include, "machine_actuation.h")
        self.firmware = os.path.join(self.root, "hw_test.c")
        self.record = os.path.join(self.root, "pin-allocation.yaml")
        self.write(self.vocabulary_path, VOCABULARY)
        self.write(self.firmware, firmware_source())
        self.write(self.record, record_text())

    def cleanup(self):
        self._tmp.cleanup()

    @staticmethod
    def write(path, text):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def run(self, *, hide_yaml=False):
        args = ["--firmware", self.firmware, "--include-dir", self.include, "--record", self.record]
        if not hide_yaml:
            return run_check(SCRIPT, *args)
        # sys.modules['yaml'] = None makes `import yaml` raise ImportError.
        program = (
            "import sys, runpy; sys.modules['yaml'] = None; "
            f"sys.argv = {[os.path.join(TOOLS, SCRIPT), *args]!r}; "
            f"runpy.run_path({os.path.join(TOOLS, SCRIPT)!r}, run_name='__main__')"
        )
        return subprocess.run(
            [sys.executable, "-c", program], capture_output=True, text=True, check=False
        )


class PinAssignmentCase(unittest.TestCase):
    def setUp(self):
        self.pair = Pair()
        self.addCleanup(self.pair.cleanup)

    def failing(self, *mentions):
        result = self.pair.run()
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        for mention in mentions:
            self.assertIn(mention, result.stderr)
        return result

    def uninspectable(self, *mentions):
        result = self.pair.run()
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        for mention in mentions:
            self.assertIn(mention, result.stderr)
        return result

    def firmware(self, **kwargs):
        self.pair.write(self.pair.firmware, firmware_source(**kwargs))

    def record(self, entries=None, extra=""):
        self.pair.write(self.pair.record, record_text(entries, extra))


class UnmodifiedPair(PinAssignmentCase):
    def test_the_unmodified_synthetic_pair_passes(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The unmodified synthetic pair passes.
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: A firmware assignment that matches the record on every channel passes.
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("3 channel(s)", result.stdout)

    def test_a_record_entry_without_a_firmware_channel_takes_no_part(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Only record entries that carry a firmware_channel key take part in the comparison; the board check holds the rest.
        self.pair.write(
            self.pair.record,
            record_text(
                extra="  - net: BOARD_ONLY\n    controller_pin: PB4\n  - net: NO_PIN_AT_ALL\n"
            ),
        )
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_comment_labels_beside_the_table_are_not_what_names_a_channel(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The check reads the pin from the firmware table's port and pin constants, matching the firmware channel by the vocabulary's order.
        self.firmware(labels=["WRONG_ONE", "WRONG_TWO", "WRONG_THREE"])
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_the_pin_named_in_a_comment_is_not_read_as_the_table(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The check reads it from the firmware table's port and pin constants.
        self.record([("TEST_CHANNEL_ALPHA", "PB9"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("TEST_CHANNEL_ALPHA", "PB3", "PB9")


class PinDisagreement(PinAssignmentCase):
    def test_a_channel_on_a_different_pin_than_the_record_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The check fails when the firmware assigns a channel to a controller pin other than the one the pin allocation record names for it, naming the channel and both pins.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_8", "GPIO_PIN_5"))
        result = self.failing("TEST_CHANNEL_BETA", "PB8", "PB4")
        self.assertNotIn("TEST_CHANNEL_ALPHA:", result.stderr)

    def test_the_port_is_read_from_each_entry_and_not_fixed_in_the_check(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The pin is the controller pin's own name, port letter then number; the check reads it from the firmware table's port and pin constants.
        self.firmware(port="GPIOD")
        self.failing("TEST_CHANNEL_ALPHA", "PD3", "PB3")
        self.record([("TEST_CHANNEL_ALPHA", "PD3"), ("TEST_CHANNEL_BETA", "PD4"), ("TEST_CHANNEL_GAMMA", "PD5")])
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_the_same_number_on_another_port_is_a_different_pin(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The pin is the controller pin's own name, port letter then number.
        self.record([("TEST_CHANNEL_ALPHA", "PA3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("TEST_CHANNEL_ALPHA", "PB3", "PA3")

    def test_a_channel_named_twice_in_the_record_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: A channel named twice fails whether the repeat is in the firmware table or in the record.
        self.record(
            [
                ("TEST_CHANNEL_ALPHA", "PB3"),
                ("TEST_CHANNEL_BETA", "PB4"),
                ("TEST_CHANNEL_GAMMA", "PB5"),
                ("TEST_CHANNEL_ALPHA", "PB3"),
            ]
        )
        self.failing("TEST_CHANNEL_ALPHA", "2 times")

    def test_two_channels_on_one_pin_in_the_firmware_table_fail(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: Two channels on one controller pin fail whether the repeat is in the firmware table or in the record.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_3", "GPIO_PIN_5"))
        self.failing("pin PB3", "firmware assigns it to", "TEST_CHANNEL_ALPHA", "TEST_CHANNEL_BETA")

    def test_two_channels_on_one_pin_in_the_record_fail(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: Two channels on one controller pin fail whether the repeat is in the firmware table or in the record.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB3"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("pin PB3", "record gives it to", "TEST_CHANNEL_ALPHA", "TEST_CHANNEL_BETA")

    def test_a_pin_not_written_as_port_letter_then_number_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The pin is the controller pin's own name, port letter then number, as in PC6.
        for written in ("pb3", "3", "PB16", "B3", "PB-3", "pin 3"):
            with self.subTest(written=written):
                self.record(
                    [("TEST_CHANNEL_ALPHA", f"'{written}'"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5")]
                )
                self.failing("TEST_CHANNEL_ALPHA", written)

    def test_a_table_entry_that_is_not_a_plain_pin_constant_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C1: The check reads the pin from the firmware table's port and pin constants.
        for written in ("GPIO_PIN_3 | GPIO_PIN_4", "GPIO_PIN_All", "3", "GPIO_PIN_16"):
            with self.subTest(written=written):
                self.firmware(pins=(written, "GPIO_PIN_4", "GPIO_PIN_5"))
                self.failing("TEST_CHANNEL_ALPHA", "cannot be read")


class DriveDisagreement(PinAssignmentCase):
    """The drive form, held between the table and the record, and within a table entry."""

    def test_a_timer_output_the_record_names_a_plain_output_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel sits on a different drive form from the record's entry (output against a timer channel).
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4", "output"), ("TEST_CHANNEL_GAMMA", "PB5")])
        result = self.failing("channel TEST_CHANNEL_BETA: firmware drives it as TIM1_CH1, record names output")
        self.assertNotIn("TEST_CHANNEL_GAMMA", result.stderr)

    def test_a_plain_output_the_record_names_a_timer_channel_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel sits on a different drive form from the record's entry (output against a timer channel).
        self.record([("TEST_CHANNEL_ALPHA", "PB3", "TIM1_CH3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("channel TEST_CHANNEL_ALPHA: firmware drives it as output, record names TIM1_CH3")

    def test_a_different_timer_than_the_record_names_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel sits on a different drive form from the record's entry (a different timer or channel).
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5", "TIM8_CH2")])
        self.failing("channel TEST_CHANNEL_GAMMA: firmware drives it as TIM1_CH2, record names TIM8_CH2")

    def test_a_different_timer_channel_than_the_record_names_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel sits on a different drive form from the record's entry (a different timer or channel).
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4", "TIM1_CH2"), ("TEST_CHANNEL_GAMMA", "PB5", "TIM1_CH1")])
        result = self.failing(
            "channel TEST_CHANNEL_BETA: firmware drives it as TIM1_CH1, record names TIM1_CH2",
            "channel TEST_CHANNEL_GAMMA: firmware drives it as TIM1_CH2, record names TIM1_CH1",
        )
        self.assertNotIn("TEST_CHANNEL_ALPHA", result.stderr)

    def test_an_alternate_function_naming_another_timer_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel has a timer entry whose alternate function names a different timer from its own timer field, shown by a synthetic table entry such as timer TIM1 with alternate function GPIO_AF2_TIM3.
        lines = list(DEFAULT_LINES)
        lines[2] = ("OUTPUT_DRIVE_TIM1_CH2", "TIM1", "TIM_CHANNEL_2", "GPIO_AF2_TIM3")
        self.firmware(lines=lines)
        self.failing(
            "output_line[2] (TEST_CHANNEL_GAMMA): its alternate function GPIO_AF2_TIM3 names TIM3, "
            "another timer than its timer TIM1"
        )

    def test_a_timer_field_disagreeing_with_the_drive_form_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel has a timer entry whose timer field disagrees with the timer in its drive form.
        lines = list(DEFAULT_LINES)
        lines[1] = ("OUTPUT_DRIVE_TIM1_CH1", "TIM3", "TIM_CHANNEL_1", "GPIO_AF2_TIM3")
        self.firmware(lines=lines)
        self.failing(
            "output_line[1] (TEST_CHANNEL_BETA): its timer TIM3 disagrees with the timer TIM1 its "
            "drive form TIM1_CH1 names"
        )

    def test_a_compare_channel_field_disagreeing_with_the_drive_form_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a table entry's drive cannot be read as the one timer channel it names.
        lines = list(DEFAULT_LINES)
        lines[1] = ("OUTPUT_DRIVE_TIM1_CH1", "TIM1", "TIM_CHANNEL_2", "GPIO_AF1_TIM1")
        self.firmware(lines=lines)
        self.failing(
            "output_line[1] (TEST_CHANNEL_BETA): its compare channel TIM_CHANNEL_2 disagrees with "
            "the channel its drive form TIM1_CH1 names"
        )

    def test_a_channel_on_a_different_port_than_the_record_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel sits on a different port from the record's entry.
        self.firmware(ports=["GPIOB", "GPIOC", "GPIOB"])
        result = self.failing("channel TEST_CHANNEL_BETA: firmware assigns PC4, record names PB4")
        self.assertNotIn("TEST_CHANNEL_ALPHA", result.stderr)

    def test_a_record_entry_whose_drive_form_cannot_be_read_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a record entry's channel or drive form cannot be read.
        for drive in (None, "TIM1", "pwm", "TIM1_CH7", "Output", ""):
            with self.subTest(drive=drive):
                self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4", drive), ("TEST_CHANNEL_GAMMA", "PB5")])
                self.failing("record entry 2 (TEST_CHANNEL_BETA): 'firmware_drive'", "is not a drive form")

    def test_a_record_entry_whose_channel_cannot_be_read_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a record entry's channel or drive form cannot be read.
        self.record(extra="  - firmware_channel: [a, b]\n    controller_pin: PB6\n    firmware_drive: output\n")
        self.failing("record entry 4: its 'firmware_channel' is empty or not a name")

    def test_a_channel_with_no_record_entry_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel is assigned and not recorded, or a channel has no record entry.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("channel TEST_CHANNEL_BETA: firmware assigns PB4, no record entry names it")

    def test_a_channel_recorded_and_not_assigned_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel is recorded and not assigned.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_4"))
        self.failing("so no line is stated for TEST_CHANNEL_GAMMA")

    def test_a_channel_named_twice_and_a_shared_pin_fail(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel is named twice, or shares a pin with another channel.
        self.record(
            [("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5"), ("TEST_CHANNEL_BETA", "PB4")]
        )
        self.failing("channel TEST_CHANNEL_BETA: record names it 2 times (PB4, PB4)")
        self.record()
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_5", "GPIO_PIN_5"))
        self.failing("pin PB5: firmware assigns it to TEST_CHANNEL_BETA, TEST_CHANNEL_GAMMA")


class OneSided(PinAssignmentCase):
    def test_a_firmware_channel_no_record_entry_names_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A channel the firmware assigns that no record entry names fails the check, naming the channel.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4")])
        self.failing("TEST_CHANNEL_GAMMA", "PB5", "no record entry names it")

    def test_a_record_entry_for_a_channel_the_firmware_does_not_assign_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record entry naming a channel the firmware does not assign fails the check, naming the channel.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_4"))
        self.failing("TEST_CHANNEL_GAMMA", "so no line is stated for")

    def test_a_line_table_shorter_than_the_vocabulary_fails_though_the_record_omits_the_channel_too(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a channel is recorded and not assigned.
        self.firmware(pins=("GPIO_PIN_3",))
        self.record([("TEST_CHANNEL_ALPHA", "PB3")])
        result = self.failing("firmware output_line lists 1 line(s) for a vocabulary of 3")
        self.assertIn("TEST_CHANNEL_BETA, TEST_CHANNEL_GAMMA", result.stderr)

    def test_a_record_entry_for_a_channel_outside_the_vocabulary_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record entry naming a channel the firmware does not assign fails the check, naming the channel.
        self.record(
            [
                ("TEST_CHANNEL_ALPHA", "PB3"),
                ("TEST_CHANNEL_BETA", "PB4"),
                ("TEST_CHANNEL_GAMMA", "PB5"),
                ("TEST_CHANNEL_DELTA", "PB6"),
            ]
        )
        self.failing("TEST_CHANNEL_DELTA", "PB6", "no such channel")

    def test_a_firmware_table_longer_than_the_vocabulary_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A channel present in only one of the firmware assignment and the record fails the check.
        self.firmware(
            pins=("GPIO_PIN_3", "GPIO_PIN_4", "GPIO_PIN_5", "GPIO_PIN_6"),
            labels=CHANNELS + ["EXTRA"],
        )
        self.failing("4 line(s) for a vocabulary of 3")

    def test_every_one_sided_channel_is_named_in_the_one_run(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Each fault names the channel.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_DELTA", "PB6")])
        self.failing("TEST_CHANNEL_GAMMA", "TEST_CHANNEL_DELTA")


class UnusableRecord(PinAssignmentCase):
    def test_a_record_that_is_not_yaml_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that cannot be parsed fails.
        self.pair.write(self.pair.record, "channels: [unclosed\n  - : :\n")
        self.failing("cannot be parsed")

    def test_a_record_with_bytes_that_are_not_text_cannot_be_inspected(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that cannot be parsed fails.
        with open(self.pair.record, "wb") as handle:
            handle.write(b"\xff\xfe\x00bad")
        self.uninspectable("pin allocation record", "cannot be read")

    def test_a_record_repeating_a_key_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that repeats a key fails.
        self.pair.write(
            self.pair.record,
            "channels:\n  - firmware_channel: TEST_CHANNEL_ALPHA\n    controller_pin: PB3\n"
            "    controller_pin: PB4\n",
        )
        self.failing("controller_pin", "more than once")

    def test_a_record_using_a_merge_key_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that repeats a key fails (a merge key folds one in unseen).
        self.pair.write(
            self.pair.record,
            "base: &b\n  controller_pin: PB3\nchannels:\n"
            "  - <<: *b\n    firmware_channel: TEST_CHANNEL_ALPHA\n",
        )
        self.failing("merge key")

    def test_a_record_with_no_channels_list_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that has no entry naming a channel fails.
        for text in ("", "other: 1\n", "channels: notalist\n", "- just\n- a list\n"):
            with self.subTest(text=text):
                self.pair.write(self.pair.record, text)
                self.failing("'channels' list")

    def test_an_empty_channels_list_fails_rather_than_passing_any_firmware(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that has no entry naming a channel fails, since an empty record would otherwise pass any firmware.
        self.pair.write(self.pair.record, "channels: []\n")
        self.failing("names no channel")

    def test_a_record_whose_entries_name_no_channel_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that has no entry naming a channel fails.
        self.pair.write(
            self.pair.record,
            "channels:\n  - net: ONLY_THE_BOARD\n    controller_pin: PB3\n",
        )
        self.failing("names no channel")

    def test_an_entry_missing_its_controller_pin_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that has an entry missing its controller_pin fails.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", None), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("TEST_CHANNEL_BETA", "no 'controller_pin'")

    def test_an_entry_whose_firmware_channel_is_empty_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that has an entry missing its firmware_channel fails.
        for value in ("", "~", "[a, b]", "7"):
            with self.subTest(value=value):
                self.record(extra=f"  - firmware_channel: {value}\n    controller_pin: PB6\n")
                self.failing("firmware_channel", "empty or not a name")

    def test_an_entry_that_is_not_a_mapping_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: A record that cannot be parsed into entries fails.
        self.record(extra="  - justastring\n")
        self.failing("not a mapping")


class UnusableFirmware(PinAssignmentCase):
    def test_firmware_with_no_pin_table_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Firmware in which no pin table is found fails.
        self.pair.write(self.pair.firmware, "static bool init_outputs(void) { return true; }\n")
        self.failing("no line table")

    def test_a_table_only_inside_a_comment_is_not_a_table(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Firmware in which no pin table is found fails.
        self.pair.write(
            self.pair.firmware,
            "/* static const output_line_t output_line[] = { { GPIOB, GPIO_PIN_3, "
            "OUTPUT_DRIVE_PLAIN, NULL, 0u, 0u } }; */\n",
        )
        self.failing("no line table")

    def test_an_empty_pin_table_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Firmware in which no pin table is found fails.
        self.pair.write(self.pair.firmware, "static const output_line_t output_line[] = { };\n")
        self.failing("lists no line")

    def test_a_table_spanning_two_ports_passes(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: No refusal the check had before is dropped, except the refusal of a table whose pins are initialised on other than exactly one port, which each entry's own port replaces; a test shows a table spanning two ports now passes.
        self.firmware(ports=["GPIOD", "GPIOA", "GPIOA"])
        self.record([("TEST_CHANNEL_ALPHA", "PD3"), ("TEST_CHANNEL_BETA", "PA4"), ("TEST_CHANNEL_GAMMA", "PA5")])
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("3 channel(s) are assigned the pins and drive forms", result.stdout)
        self.assertEqual("", result.stderr)

    def test_an_entry_whose_port_cannot_be_read_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a table entry's port, pin or drive cannot be read.
        for written in ("OUTPUT_PORT", "GPIOZ", "(GPIO_TypeDef *)0x58020400", "NULL"):
            with self.subTest(written=written):
                self.firmware(ports=[written, "GPIOB", "GPIOB"])
                self.failing("output_line[0] (TEST_CHANNEL_ALPHA)", "port cannot be read")

    def test_an_entry_whose_drive_cannot_be_read_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a table entry's port, pin or drive cannot be read.
        for drive in ("OUTPUT_DRIVE_PWM", "OUTPUT_DRIVE_TIM1", "1", "OUTPUT_DRIVE_TIM1_CH9"):
            with self.subTest(drive=drive):
                lines = list(DEFAULT_LINES)
                lines[1] = (drive,) + DEFAULT_LINES[1][1:]
                self.firmware(lines=lines)
                self.failing("output_line[1] (TEST_CHANNEL_BETA)", "drive cannot be read")

    def test_an_entry_with_the_wrong_number_of_fields_cannot_be_read_and_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C3: The output-channel check fails, with a finding in its text report and exit status 1, when a table entry's port, pin or drive cannot be read.
        self.pair.write(
            self.pair.firmware,
            "static const output_line_t output_line[] = {\n"
            "    { GPIOB, GPIO_PIN_3, OUTPUT_DRIVE_PLAIN, NULL, 0u, 0u },\n"
            "    { GPIOB, GPIO_PIN_4 },\n"
            "    GPIO_PIN_5\n};\n",
        )
        result = self.failing("output_line[1] (TEST_CHANNEL_BETA)", "states 2 field(s)")
        self.assertIn("output_line[2] (TEST_CHANNEL_GAMMA): 'GPIO_PIN_5' is not a brace-enclosed", result.stderr)

    def test_a_table_declared_twice_fails(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: Firmware in which no pin table is found fails (and two are not one).
        self.pair.write(self.pair.firmware, firmware_source() + firmware_source())
        self.failing("more than once")


class NotInspectable(PinAssignmentCase):
    def test_a_missing_record_file_is_reported_as_not_inspected(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: The check reports an input it could not read as not inspected, not as passing.
        os.remove(self.pair.record)
        self.uninspectable("could not inspect", "no pin allocation record")

    def test_a_missing_firmware_file_is_reported_as_not_inspected(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: The check reports an input it could not read as not inspected, not as passing.
        os.remove(self.pair.firmware)
        self.uninspectable("could not inspect", "no firmware source")

    def test_a_missing_vocabulary_is_reported_as_not_inspected(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C2: The check reports an input it could not read as not inspected, not as passing.
        os.remove(self.pair.vocabulary_path)
        self.uninspectable("could not inspect", "no vocabulary header")


class SeededFaults(PinAssignmentCase):
    """Each comparison fault, introduced into the passing pair, must fail and be named."""

    def test_the_pair_each_fault_is_seeded_into_passes(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The unmodified synthetic pair passes.
        result = self.pair.run()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_channel_on_another_pin_is_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce a channel on another pin and require the check to fail on it and to name it.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB7"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("TEST_CHANNEL_BETA", "PB4", "PB7")

    def test_a_channel_missing_from_the_firmware_is_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce a channel missing from the firmware and require the check to fail on it and to name it.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_4"))
        self.failing("TEST_CHANNEL_GAMMA")

    def test_a_channel_missing_from_the_record_is_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce a channel missing from the record and require the check to fail on it and to name it.
        self.record([("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB5")])
        self.failing("TEST_CHANNEL_ALPHA")

    def test_a_channel_named_twice_is_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce a channel named twice and require the check to fail on it and to name it.
        self.record(
            [
                ("TEST_CHANNEL_ALPHA", "PB3"),
                ("TEST_CHANNEL_BETA", "PB4"),
                ("TEST_CHANNEL_BETA", "PB4"),
                ("TEST_CHANNEL_GAMMA", "PB5"),
            ]
        )
        self.failing("TEST_CHANNEL_BETA")

    def test_two_channels_on_one_pin_are_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce two channels on one pin and require the check to fail on it and to name it.
        self.firmware(pins=("GPIO_PIN_3", "GPIO_PIN_4", "GPIO_PIN_4"))
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", "PB4")])
        self.failing("TEST_CHANNEL_BETA", "TEST_CHANNEL_GAMMA", "PB4")

    def test_an_entry_missing_its_controller_pin_is_caught_and_named(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce an entry missing its controller pin and require the check to fail on it and to name it.
        self.record([("TEST_CHANNEL_ALPHA", "PB3"), ("TEST_CHANNEL_BETA", "PB4"), ("TEST_CHANNEL_GAMMA", None)])
        self.failing("TEST_CHANNEL_GAMMA")

    def test_an_empty_record_is_caught(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce an empty record and require the check to fail on it and to name it.
        self.pair.write(self.pair.record, "channels: []\n")
        self.failing("record", "names no channel")

    def test_a_firmware_source_with_no_pin_table_is_caught(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: The tests introduce a firmware source with no pin table and require the check to fail on it and to name it.
        self.pair.write(self.pair.firmware, "int main(void) { return 0; }\n")
        self.failing("firmware", "no line table")

    def test_a_run_without_pyyaml_reports_it_could_not_inspect_rather_than_passing(self):
        # SOL-FW-PIN-ASSIGNMENT-MATCHES-RECORD.C3: A run without PyYAML reports that it could not inspect rather than passing.
        result = self.pair.run(hide_yaml=True)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("could not inspect", result.stderr)
        self.assertIn("PyYAML", result.stderr)
        self.assertIn("pip install pyyaml", result.stderr)
        self.assertNotIn("channel(s) are assigned", result.stdout)


if __name__ == "__main__":
    unittest.main()
