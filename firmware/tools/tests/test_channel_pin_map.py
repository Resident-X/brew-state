"""The firmware's channels against the main board's own pin record, read from the real files.

Unlike the checks' own tests, which drive them with synthetic inputs, these open
the main board's real pin allocation record and converter-input map and the
seam implementation's real tables on purpose: what they establish is that the
record names the firmware's channels and that the two checks pass on the board
that will be built. A legitimate change to the board's pins or the firmware's
channels is expected to fail here until the record and the tables are brought
to agree, which is the point. Both files are therefore among the paths the round
gate's host tier reads.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest

import yaml

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRMWARE = os.path.dirname(TOOLS)
REPOSITORY = os.path.dirname(FIRMWARE)
sys.path.insert(0, TOOLS)

import check_pin_assignment  # noqa: E402
from check_actuation_declaration import VOCABULARY_HEADER, vocabulary  # noqa: E402
from check_estimator_limits import CHANNEL_COUNT, CHANNEL_HEADER, CHANNEL_TYPE  # noqa: E402
from check_parameter_origins import enumerators  # noqa: E402
from test_plant_checks import run_check  # noqa: E402
from vendor_symbols import strip_comments_and_strings  # noqa: E402

MAIN_BOARD = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")
RECORD = os.path.join(MAIN_BOARD, "pin-allocation.yaml")
INPUT_MAP = os.path.join(MAIN_BOARD, "controller-input-map.yaml")
SEAM = os.path.join(FIRMWARE, "src", "hw", "stm32", "hw_stm32.c")
INCLUDE = os.path.join(FIRMWARE, "include")

NO_INPUT = "SENSOR_INPUT_NONE"


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def record_entries():
    return yaml.safe_load(read(RECORD))["channels"]


def output_channels():
    return vocabulary(os.path.join(INCLUDE, VOCABULARY_HEADER))


def sensor_channels():
    names = enumerators(read(os.path.join(INCLUDE, CHANNEL_HEADER)), CHANNEL_TYPE)
    return [name for name in names if name != CHANNEL_COUNT]


def table_elements(name):
    """The top-level elements of one of the seam's tables, comments removed."""
    cleaned = strip_comments_and_strings(read(SEAM))
    declaration = re.search(r"\b" + name + r"\s*\[[^\]]*\]\s*=\s*\{", cleaned)
    if declaration is None:
        raise AssertionError(f"hw_stm32.c declares no table named {name}")
    elements, _ = check_pin_assignment.table_entries(cleaned, declaration.end())
    if elements is None:
        raise AssertionError(f"hw_stm32.c's {name} is never closed")
    return elements


def wired_sensor_channels():
    """The sensor channels the seam backs with a converter input, by the table's order."""
    elements = [element for element in table_elements("sensor_adc_channel") for element in element.split(",")]
    values = [value.strip() for value in elements if value.strip()]
    return [channel for channel, value in zip(sensor_channels(), values) if value != NO_INPUT]


def run_checks(record):
    output = run_check(
        "check_pin_assignment.py", "--firmware", SEAM, "--include-dir", INCLUDE, "--record", record
    )
    sensor = run_check(
        "check_sensor_assignment.py", "--firmware", SEAM, "--include-dir", INCLUDE,
        "--record", record, "--map", INPUT_MAP,
    )
    return output, sensor


class TheRecordNamesTheFirmwaresChannels(unittest.TestCase):
    def test_every_enumerator_the_seam_backs_with_a_pin_is_named_by_exactly_one_entry(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: Every entry of the main board's pin allocation record whose channel the seam implementation backs with a pin carries the firmware channel key, or the firmware sensor key, naming that channel exactly as the firmware's enumeration does, and every output entry also carries a drive form under firmware_drive, a timer channel such as TIM1_CH2 or the word output. A test reads the record and the enumerations and asserts every enumerator the seam backs with a pin is named by exactly one entry.
        entries = record_entries()
        outputs = [entry["firmware_channel"] for entry in entries if "firmware_channel" in entry]
        sensors = [entry["firmware_sensor"] for entry in entries if "firmware_sensor" in entry]

        self.assertEqual(len(output_channels()), len(table_elements("output_line")))
        for channel in output_channels():
            with self.subTest(channel=channel):
                self.assertEqual(1, outputs.count(channel), f"{channel} is not named by exactly one entry")
        self.assertEqual(sorted(output_channels()), sorted(outputs), "an entry names an output the vocabulary lacks")

        wired = wired_sensor_channels()
        self.assertEqual(4, len(wired))
        for channel in wired:
            with self.subTest(channel=channel):
                self.assertEqual(1, sensors.count(channel), f"{channel} is not named by exactly one entry")
        self.assertEqual(sorted(wired), sorted(sensors), "an entry names a sensor the seam wires no input to")

        for entry in entries:
            if "firmware_channel" in entry:
                with self.subTest(entry=entry["channel"]):
                    self.assertRegex(entry.get("firmware_drive", ""), r"^(TIM[0-9]+_CH[1-6]|output)$")
            else:
                self.assertNotIn("firmware_drive", entry, entry["channel"])

    def test_the_flow_input_and_the_steam_knob_carry_no_key_and_stay_unwired(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: The flow input and the steam knob are not converter inputs, stay without a key at the firmware's no-input constant, and an entry the firmware has no channel for carries none of the keys.
        unwired = [channel for channel in sensor_channels() if channel not in wired_sensor_channels()]
        # The mains channels are not converter inputs either: they are read from
        # the mains measurement chip on the serial port.
        self.assertEqual(["HW_SENSOR_FLOW", "HW_SENSOR_STEAM_KNOB", "HW_SENSOR_MAINS_VOLTAGE",
                          "HW_SENSOR_MAINS_CURRENT"], unwired)
        keyed = {"heat_c_drv", "heat_s_drv", "pump_c_gate", "pump_s_gate", "ntc_cof", "ntc_stm", "brew_an", "stmp_an"}
        for entry in record_entries():
            firmware_keys = sorted(key for key in entry if key.startswith("firmware_"))
            with self.subTest(entry=entry["channel"]):
                if entry["channel"] in keyed:
                    self.assertTrue(firmware_keys)
                else:
                    self.assertEqual([], firmware_keys, "an entry the firmware has no channel for carries a key")

    def test_the_header_and_the_sensor_table_no_longer_say_what_is_not_so(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: The record's header comment no longer says no such key is written, and the comments in the firmware's sensor table that call the flow meter and the knob wired to the old controller are corrected.
        self.assertNotIn("No firmware_channel or firmware_sensor key is written", read(RECORD))
        source = read(SEAM)
        table = source[source.index("sensor_adc_channel[HW_SENSOR_CHANNEL_COUNT] = {"):source.index("port_pin_t;")]
        self.assertNotIn("OEM controller", table)
        self.assertIn("PB10", table)
        self.assertIn("PE14", table)


class TheTablesExpressEveryPinShape(unittest.TestCase):
    def test_no_entry_assumes_one_port_the_length_is_the_vocabularys_and_no_timer_output_is_shared(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: A test over the tables asserts no entry is expressed by a shape that assumes a single port, that the table's length equals the vocabulary's, and that no two timer outputs share a timer channel.
        elements = table_elements("output_line")
        self.assertEqual(len(output_channels()), len(elements))
        lines = []
        for element in elements:
            line, unreadable = check_pin_assignment.read_line(element)
            self.assertIsNone(unreadable, element)
            self.assertNotIn("fault", line, element)
            lines.append(line)
        timer_drives = [line["drive"] for line in lines if line["drive"] != "output"]
        self.assertEqual(len(set(timer_drives)), len(timer_drives), "two timer outputs share a timer channel")
        self.assertTrue(timer_drives and len(timer_drives) < len(lines), "the table holds both drive forms")
        self.assertGreater(len({line["pin"][1] for line in lines}), 1, "the outputs span one port only")

        pins = table_elements("sensor_input_pin")
        self.assertEqual(len(sensor_channels()), len(pins))
        for element in pins:
            self.assertRegex(element, r"^\{\s*(GPIO[A-K]\s*,\s*GPIO_PIN_[0-9]+|NULL\s*,\s*0u)\s*\}$")

        # A pin initialised on a port written into the call rather than taken
        # from its own entry is a shape that assumes one port.
        cleaned = strip_comments_and_strings(read(SEAM))
        self.assertIsNone(re.search(r"HAL_GPIO_Init\s*\(\s*GPIO[A-K]\b", cleaned))
        self.assertIsNone(re.search(r"__HAL_RCC_GPIO[A-K]_CLK_ENABLE", cleaned))

    def test_the_commanded_level_is_held_in_the_named_array_before_the_pin_is_driven(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: hw_output_set stores each channel's commanded level in output_commanded_permille[]; a plain-output pin is on for any non-zero commanded level and off at zero.
        source = strip_comments_and_strings(read(SEAM))
        body = source[source.index("bool hw_output_set("):]
        body = body[: body.index("\n}\n")]
        stored = body.index("output_commanded_permille[channel] = level_permille;")
        self.assertLess(stored, body.index("HAL_GPIO_WritePin"))
        self.assertLess(stored, body.index("__HAL_TIM_SET_COMPARE"))
        self.assertRegex(body, r"level_permille != 0u \? GPIO_PIN_SET : GPIO_PIN_RESET")


class BothChecksPassOnTheRealBoard(unittest.TestCase):
    def test_both_checks_pass_on_the_main_boards_record_map_and_tables(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C5: Run on the main board's real pin allocation record and converter-input map and on the seam implementation's tables as the leaf leaves them, both checks exit successfully, by a host test that opens the real files.
        output, sensor = run_checks(RECORD)
        self.assertEqual(0, output.returncode, output.stderr)
        self.assertIn("check_pin_assignment: 4 channel(s) are assigned the pins and drive forms the record names", output.stdout)
        self.assertEqual(0, sensor.returncode, sensor.stderr)
        self.assertIn("check_sensor_assignment: 4 channel(s) are assigned the pins the record names", sensor.stdout)

    def test_both_checks_fail_on_the_record_before_its_keys_exist(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C5: The run is recorded, together with the run of the same checks on the record before its keys exist, which exits with status 1.
        # OBL-VERIFICATION-DISCIPLINE-001.C9: A check is shown to fail on the defect it exists to catch rather than asserted to be capable of it.
        stripped = "".join(
            line for line in read(RECORD).splitlines(keepends=True)
            if not line.lstrip().startswith("firmware_")
        )
        self.assertNotEqual(stripped, read(RECORD))
        with tempfile.TemporaryDirectory() as directory:
            before = os.path.join(directory, "pin-allocation.yaml")
            with open(before, "w", encoding="utf-8") as handle:
                handle.write(stripped)
            output, sensor = run_checks(before)
        self.assertEqual(1, output.returncode, output.stdout + output.stderr)
        self.assertIn("no entry carries 'firmware_channel'", output.stderr)
        self.assertEqual(1, sensor.returncode, sensor.stdout + sensor.stderr)
        self.assertIn("no entry carries 'firmware_sensor'", sensor.stderr)


if __name__ == "__main__":
    unittest.main()
