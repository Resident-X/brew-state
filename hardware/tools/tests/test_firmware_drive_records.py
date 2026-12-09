#!/usr/bin/env python3
"""The drive form the pin allocation record gives each firmware output, held to the controller pin table.

The firmware's output check compares its tables with firmware_drive in the YAML record, and never reads the pin table,
which is prose. So that the key cannot drift from what the board's pin table says the pin does, each entry carrying it
is held here to the pin table's function text for its pin: a timer channel must open that text, and the word output
must be met by a pin whose function begins GPIO output. The function classes are those of the order record's reading.
"""

from __future__ import annotations

import os
import re
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)

from ordering_records_fixtures import NEED_PATTERNS, allocation, pin_table  # noqa: E402

#: How the record writes a plain output's drive form.
PLAIN_OUTPUT = "output"
#: The function text a plain output's pin must open with.
PLAIN_FUNCTION = "GPIO output"


UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/main-board/controller-pin-table.md",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
    ],
    "tools": [
        "python",
    ],
}


def drive_disagreements(entries, table):
    """Every entry whose firmware_drive the pin table's function text for its pin does not bear out."""
    found = []
    for entry in entries:
        if "firmware_drive" not in entry:
            continue
        channel, pin, drive = entry["channel"], entry.get("controller_pin"), entry["firmware_drive"]
        function = table.get(pin)
        if function is None:
            found.append(f"{channel}: the pin table has no row for {pin}")
        elif drive == PLAIN_OUTPUT:
            if not (re.search(NEED_PATTERNS["plain output"], function) and function.startswith(PLAIN_FUNCTION)):
                found.append(f"{channel}: firmware_drive is output, the pin table's function for {pin} is {function!r}")
        elif re.fullmatch(NEED_PATTERNS["timer output"], drive) is None:
            found.append(f"{channel}: firmware_drive {drive!r} is neither a timer channel nor {PLAIN_OUTPUT}")
        elif not re.match(re.escape(drive) + r"\b", function):
            found.append(f"{channel}: firmware_drive is {drive}, the pin table's function for {pin} is {function!r}")
    return found


class TheFirmwareDriveFollowsThePinTable(unittest.TestCase):
    def test_every_main_board_firmware_drive_opens_its_pins_function_text(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: A board-tier test asserts the pin table's function text for that pin begins with the entry's firmware_drive when it is a timer channel, and with "GPIO output" when it is the word output.
        entries = allocation("main-board")
        drives = [entry for entry in entries if "firmware_drive" in entry]
        self.assertEqual(4, len(drives), "the record gives a drive form for each of the firmware's four outputs")
        self.assertEqual({"output", "TIM1_CH1", "TIM1_CH2"}, {entry["firmware_drive"] for entry in drives})
        self.assertEqual([], drive_disagreements(entries, pin_table()))

    def test_a_seeded_swap_of_two_timer_channels_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: The board-tier test shows by a seeded swap of two timer channels that it fails.
        # OBL-VERIFICATION-DISCIPLINE-001.C9: A check is shown to fail on the defect it exists to catch rather than asserted to be capable of it.
        entries = [dict(entry) for entry in allocation("main-board")]
        timers = [entry for entry in entries if entry.get("firmware_drive", PLAIN_OUTPUT) != PLAIN_OUTPUT]
        self.assertEqual(2, len(timers))
        timers[0]["firmware_drive"], timers[1]["firmware_drive"] = timers[1]["firmware_drive"], timers[0]["firmware_drive"]
        found = drive_disagreements(entries, pin_table())
        self.assertEqual(2, len(found), found)
        for entry in timers:
            self.assertTrue(any(line.startswith(f"{entry['channel']}: firmware_drive is {entry['firmware_drive']}")
                                for line in found), found)

    def test_a_seeded_swap_of_a_timer_channel_with_output_fails(self):
        # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C1: The board-tier test shows by a seeded swap of a timer channel with output that it fails.
        # OBL-VERIFICATION-DISCIPLINE-001.C9: A check is shown to fail on the defect it exists to catch rather than asserted to be capable of it.
        entries = [dict(entry) for entry in allocation("main-board")]
        timer = next(entry for entry in entries if entry.get("firmware_drive", PLAIN_OUTPUT) != PLAIN_OUTPUT)
        plain = next(entry for entry in entries if entry.get("firmware_drive") == PLAIN_OUTPUT)
        timer["firmware_drive"], plain["firmware_drive"] = PLAIN_OUTPUT, timer["firmware_drive"]
        found = drive_disagreements(entries, pin_table())
        self.assertEqual(2, len(found), found)
        self.assertTrue(any(line.startswith(f"{timer['channel']}: firmware_drive is output") for line in found), found)
        self.assertTrue(any(line.startswith(f"{plain['channel']}: firmware_drive is {plain['firmware_drive']}")
                            for line in found), found)


if __name__ == "__main__":
    unittest.main()
