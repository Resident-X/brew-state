"""The host decoder of the fault log and the start log, run on synthetic images of
flash bank 2, and its help.

The images are built here byte by byte, with the entry layout written out as
literals from the decision rather than imported from the decoder, so a decoder
that moved a field moves the failure with it. Nothing here names a real
requirement node's data; every figure is invented.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(TOOLS, "decode_fault_log.py")

UNIT_READS = {
    "paths": ["firmware/tools/decode_fault_log.py"],
    "tools": ["python"],
}

IMAGE_BYTES = 0xA0000
SECTOR = 0x20000
FAULT_LOG = 0x20000
START_LOG = 0x60000
NO_READING = -(2 ** 31)

FAULT, ACK, START, BASELINE = 1, 2, 3, 4
NOT_CONFIRMED, CANNOT_RUN, LOAD_DRAWS, WELDED_OR_BYPASS, SWITCH_ON_WELD = 1, 2, 3, 4, 5
IN_SERVICE, LOAD_POWER = 0x01, 0x02


def entry(kind, sequence, start, seconds, condition=0, flags=0, measured=NO_READING,
          baseline=NO_READING, calibration=0, version=1, type_word=0x474F4C46):
    body = struct.pack("<IBBBBIIIii", type_word, version, kind, condition,
                       flags | (calibration << 2), sequence, start, seconds, measured, baseline)
    return body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


def image(fault=(), start=(), fault_second=(), start_second=()):
    data = bytearray(b"\xff" * IMAGE_BYTES)
    for base, entries in ((FAULT_LOG, fault), (FAULT_LOG + SECTOR, fault_second),
                          (START_LOG, start), (START_LOG + SECTOR, start_second)):
        for slot, word in enumerate(entries):
            data[base + slot * 32:base + slot * 32 + 32] = word
    return bytes(data)


class Decoder(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def run_decoder(self, data, *arguments):
        path = os.path.join(self.directory.name, "bank2.bin")
        with open(path, "wb") as handle:
            handle.write(data)
        return subprocess.run([sys.executable, SCRIPT, path, *arguments], capture_output=True,
                              text=True, check=False)

    def as_json(self, data):
        result = self.run_decoder(data, "--format", "json")
        return result, json.loads(result.stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from emulated flash through a laptop-runner command and from a debug-probe (SWD) read of the real board's flash bank 2 as a raw image from its base address, which verifies each entry's check value, and prints every record in text and as JSON, naming the condition and every field in words a builder reads without the firmware source tree. Tests decode a synthetic dump in both output formats.
    def test_three_starts_with_faults_in_the_first_and_third_decode_in_order_with_start_and_seconds(self):
        data = image(
            fault=[entry(FAULT, 1, 1, 12, LOAD_DRAWS, IN_SERVICE | LOAD_POWER, 115, 55, 2),
                   entry(FAULT, 2, 3, 4000, NOT_CONFIRMED, LOAD_POWER, 51, 55, 2)],
            start=[entry(START, 1, 1, 0), entry(BASELINE, 2, 1, 5, baseline=55, calibration=2),
                   entry(START, 3, 2, 0), entry(START, 4, 3, 0)])

        result, decoded = self.as_json(data)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("0x08100000", decoded["image_base_address"])
        faults = decoded["fault_log"]
        self.assertEqual([1, 3], [record["start_number"] for record in faults])
        self.assertEqual([12, 4000], [record["seconds_since_start"] for record in faults])
        self.assertEqual(["load-draws-while-off", "load-power-not-confirmed"],
                         [record["condition"] for record in faults])
        self.assertEqual(["in service", "at switch-on"], [record["found"] for record in faults])
        self.assertEqual([115, 51], [record["measured_ma"] for record in faults])
        self.assertEqual([55, 55], [record["baseline_ma"] for record in faults])
        self.assertEqual([True, True], [record["load_power_commanded"] for record in faults])
        self.assertEqual(["calibrated", "calibrated"], [record["calibration_state"] for record in faults])
        self.assertEqual(["start", "baseline", "start", "start"],
                         [record["kind"] for record in decoded["start_log"]])
        self.assertEqual([1, 1, 2, 3], [record["start_number"] for record in decoded["start_log"]])
        self.assertEqual(55, decoded["start_log"][1]["baseline_ma"])

        text = self.run_decoder(data)
        self.assertEqual(0, text.returncode, text.stderr)
        self.assertIn("start 1, 12 s after the start", text.stdout)
        self.assertIn("start 3, 4000 s after the start", text.stdout)
        self.assertLess(text.stdout.index("start 1, 12 s"), text.stdout.index("start 3, 4000 s"))
        self.assertIn("a load draws while every load is commanded off", text.stdout)
        self.assertIn("found in service; load power was commanded", text.stdout)
        self.assertIn("measured 115 mA against a baseline of 55 mA", text.stdout)
        self.assertIn("accepted a contact-open all-off baseline of 55 mA", text.stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: it names the welded-or-bypass condition apart from the weld found by the switch-on weld check, and for a welded-or-bypass record names both candidates, a welded contact or a draw path that does not pass through the contact. Tests include a welded-or-bypass record whose output names both candidates and a switch-on weld-check weld record named differently, in both output formats.
    def test_welded_or_bypass_names_both_candidates_and_the_switch_on_weld_is_named_differently(self):
        data = image(fault=[
            entry(FAULT, 1, 4, 20, WELDED_OR_BYPASS, IN_SERVICE, 130, 55, 2),
            entry(FAULT, 2, 4, 90, WELDED_OR_BYPASS, 0, 120, 55, 2),
            entry(FAULT, 3, 5, 9, SWITCH_ON_WELD, 0, 1500, 55, 2)])

        _, decoded = self.as_json(data)
        in_service, refused, weld = decoded["fault_log"]
        for record in (in_service, refused):
            self.assertEqual("welded-or-bypass", record["condition"])
            self.assertEqual(["a welded contact",
                              "a draw path that does not pass through the contact"],
                             record["candidates"])
        self.assertEqual("in service", in_service["found"])
        self.assertEqual("at switch-on", refused["found"])
        self.assertEqual("switch-on-weld", weld["condition"])
        self.assertNotIn("candidates", weld)
        self.assertNotEqual(in_service["condition_text"], weld["condition_text"])

        text = self.run_decoder(data).stdout
        self.assertEqual(2, text.count("either: a welded contact, or a draw path that does not "
                                       "pass through the contact"))
        self.assertIn("contact welded, found by the switch-on weld check", text)
        self.assertIn("contact welded or bypassed", text)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: an entry that does not verify is shown as such, not skipped. Tests decode a dump with a corrupted newest entry, in both output formats.
    def test_a_corrupted_newest_entry_is_shown_as_not_verifying_and_the_rest_are_still_printed(self):
        good = entry(FAULT, 1, 1, 3, LOAD_DRAWS, IN_SERVICE, 115, 55, 2)
        newest = bytearray(entry(FAULT, 2, 1, 9, WELDED_OR_BYPASS, IN_SERVICE, 130, 55, 2))
        newest[20] ^= 0x01
        data = image(fault=[good, bytes(newest)])

        result, decoded = self.as_json(data)
        self.assertEqual(1, result.returncode)
        self.assertEqual([True, False], [record["verifies"] for record in decoded["fault_log"]])
        self.assertIn("check value", decoded["fault_log"][1]["problem"])
        self.assertEqual(bytes(newest).hex(), decoded["fault_log"][1]["bytes"])
        self.assertEqual("load-draws-while-off", decoded["fault_log"][0]["condition"])

        text = self.run_decoder(data)
        self.assertEqual(1, text.returncode)
        self.assertIn("DOES NOT VERIFY (its check value does not match its contents)", text.stdout)
        self.assertIn("a load draws while every load is commanded off", text.stdout)
        self.assertIn(bytes(newest).hex(), text.stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: verifies each entry's check value and prints every record. Tests cover entries that fail for other reasons than a check value.
    def test_an_entry_of_another_type_version_or_kind_is_shown_as_not_verifying_whatever_its_check(self):
        data = image(
            fault=[entry(FAULT, 1, 1, 1, LOAD_DRAWS, type_word=0x12345678),
                   entry(FAULT, 2, 1, 2, LOAD_DRAWS, version=2),
                   entry(START, 3, 1, 3, 0),
                   entry(FAULT, 4, 1, 4, LOAD_DRAWS, IN_SERVICE, 100, 55, 2)])

        result, decoded = self.as_json(data)
        self.assertEqual(1, result.returncode)
        records = decoded["fault_log"]
        self.assertEqual([False, False, False, True], [record["verifies"] for record in records])
        self.assertIn("type word", records[0]["problem"])
        self.assertIn("layout version is 2", records[1]["problem"])
        self.assertIn("kind 3 is not one this log holds", records[2]["problem"])

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: prints every record in text and as JSON, naming the condition and every field in words. Tests cover a record with no reading.
    def test_a_milliamp_field_with_no_reading_is_said_so_in_words_and_is_null_in_json(self):
        data = image(fault=[entry(FAULT, 1, 2, 7, CANNOT_RUN, 0, NO_READING, NO_READING, 0)])

        _, decoded = self.as_json(data)
        record = decoded["fault_log"][0]
        self.assertIsNone(record["measured_ma"])
        self.assertIsNone(record["baseline_ma"])
        self.assertEqual("checks-cannot-run", record["condition"])
        self.assertEqual("not applicable", record["calibration_state"])
        text = self.run_decoder(data).stdout
        self.assertIn("measured no reading against a baseline of no reading", text)
        self.assertIn("the switch-on checks could not run", text)
        self.assertNotIn("-2147483648", text)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C6: The decoder's text and JSON output of an acknowledgement record. The newest fault-log entry is served by kind, so the decoder names it.
    def test_an_acknowledgement_record_is_printed_as_acknowledged_in_text_and_as_a_kind_in_json(self):
        data = image(fault=[entry(FAULT, 1, 1, 20, WELDED_OR_BYPASS, IN_SERVICE, 130, 55, 2),
                            entry(ACK, 2, 2, 3, WELDED_OR_BYPASS, IN_SERVICE, NO_READING, 55, 2)])

        _, decoded = self.as_json(data)
        self.assertEqual(["fault", "acknowledgement"],
                         [record["kind"] for record in decoded["fault_log"]])
        self.assertEqual([1, 2], [record["start_number"] for record in decoded["fault_log"]])
        self.assertEqual("welded-or-bypass", decoded["fault_log"][1]["condition"])
        text = self.run_decoder(data).stdout
        self.assertIn("start 2, 3 s after the start: acknowledged", text)
        self.assertIn("start 1, 20 s after the start: fault", text)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from a raw image from its base address and prints every record, in order. Tests cover a log that has moved to its second sector.
    def test_records_are_printed_in_order_across_the_two_sectors_whichever_holds_the_older(self):
        older = [entry(FAULT, number, 1, number, LOAD_DRAWS, IN_SERVICE, 100 + number, 55, 2)
                 for number in (1, 2, 3)]
        newer = [entry(FAULT, number, 2, number, LOAD_DRAWS, IN_SERVICE, 100 + number, 55, 2)
                 for number in (4, 5)]
        for first, second in ((older, newer), (newer, older)):
            with self.subTest(older_in_sector=0 if first is older else 1):
                data = image(fault=first, fault_second=second)
                _, decoded = self.as_json(data)
                self.assertEqual([1, 2, 3, 4, 5],
                                 [record["sequence"] for record in decoded["fault_log"]])
                self.assertEqual([1, 1, 1, 2, 2],
                                 [record["start_number"] for record in decoded["fault_log"]])

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from emulated flash through a laptop-runner command and from a debug-probe (SWD) read of the real board's flash bank 2 as a raw image from its base address, whose address, region offsets and an example read using a freely available tool the decoder's help states, with a warning that a bank-2 or mass erase while programming the board loses the records, verifies each entry's check value, and prints every record in text and as JSON, naming the condition and every field in words a builder reads without the firmware source tree; it names the welded-or-bypass condition apart from the weld found by the switch-on weld check, and for a welded-or-bypass record names both candidates, a welded contact or a draw path that does not pass through the contact; an entry that does not verify is shown as such, not skipped. Tests decode a synthetic dump, an emulated run and a dump with a corrupted newest entry, in both output formats, including a welded-or-bypass record whose output names both candidates and a switch-on weld-check weld record named differently. Out of scope: reading the records over the controller's protocol and showing them on a display.
    def test_a_baseline_carried_into_a_new_sector_is_named_as_carried_in_text_and_json(self):
        data = image(start=[entry(START, 1, 7, 0), entry(BASELINE, 2, 7, 0, flags=LOAD_POWER,
                                                           baseline=61, calibration=2)],
                     start_second=[entry(BASELINE, 3, 7, 0, flags=LOAD_POWER | 0x10, baseline=61,
                                         calibration=2),
                                   entry(START, 4, 9, 0)])
        result, decoded = self.as_json(data)

        self.assertEqual([False, True],
                         [record["carried"] for record in decoded["start_log"] if "carried" in record])
        text = self.run_decoder(data).stdout
        self.assertEqual(1, text.count("carried forward from the sector before"))
        self.assertEqual(0, result.returncode)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from emulated flash through a laptop-runner command and from a debug-probe (SWD) read of the real board's flash bank 2 as a raw image from its base address, whose address, region offsets and an example read using a freely available tool the decoder's help states, with a warning that a bank-2 or mass erase while programming the board loses the records, verifies each entry's check value, and prints every record in text and as JSON, naming the condition and every field in words a builder reads without the firmware source tree; it names the welded-or-bypass condition apart from the weld found by the switch-on weld check, and for a welded-or-bypass record names both candidates, a welded contact or a draw path that does not pass through the contact; an entry that does not verify is shown as such, not skipped. Tests decode a synthetic dump, an emulated run and a dump with a corrupted newest entry, in both output formats, including a welded-or-bypass record whose output names both candidates and a switch-on weld-check weld record named differently. Out of scope: reading the records over the controller's protocol and showing them on a display.
    def test_a_sector_of_erase_debris_is_marked_and_never_orders_the_output_or_verifies(self):
        debris = {0: entry(FAULT, 90, 1, 1, LOAD_DRAWS, IN_SERVICE, 100, 55, 2),
                  5: entry(FAULT, 91, 1, 2, LOAD_DRAWS, IN_SERVICE, 100, 55, 2)}
        readable = [entry(FAULT, number, 2, number, LOAD_DRAWS, IN_SERVICE, 100, 55, 2)
                    for number in (1, 2)]
        for debris_in_sector in (0, 1):
            with self.subTest(debris_in_sector=debris_in_sector):
                spread = [debris.get(slot, b"\xff" * 32) for slot in range(6)]
                data = image(fault=spread if debris_in_sector == 0 else readable,
                             fault_second=readable if debris_in_sector == 0 else spread)
                result, decoded = self.as_json(data)
                faults = decoded["fault_log"]
                # Whatever its sequence numbers say, the debris comes ahead of the entries.
                self.assertEqual([True, True, False, False],
                                 [record.get("debris", False) for record in faults][:2] + [False, False])
                self.assertEqual([1, 2], [record["sequence"] for record in faults[2:]])
                self.assertFalse(any(record["verifies"] for record in faults[:2]))
                self.assertIn("debris", faults[0]["problem"])
                self.assertEqual(1, result.returncode)
                self.assertIn("debris", self.run_decoder(data).stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
    def test_an_entry_written_after_others_were_dropped_says_so_in_text_and_json(self):
        data = image(fault=[entry(FAULT, 1, 1, 1, LOAD_DRAWS, IN_SERVICE, 100, 55, 2),
                            entry(FAULT, 2, 1, 2, LOAD_DRAWS, IN_SERVICE | 0x20, 100, 55, 2)])
        result, decoded = self.as_json(data)

        self.assertEqual([False, True],
                         [record["entries_dropped_before"] for record in decoded["fault_log"]])
        text = self.run_decoder(data).stdout
        self.assertEqual(1, text.count("entries were dropped before this one"))
        self.assertEqual(0, result.returncode)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: Tests decode a synthetic dump. An image with nothing written to the logs decodes to no records.
    def test_an_erased_image_decodes_to_no_records_and_the_calibration_sector_is_not_read(self):
        data = bytearray(image())
        data[0:64] = b"\x00" * 64
        result, decoded = self.as_json(bytes(data))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([], decoded["fault_log"])
        self.assertEqual([], decoded["start_log"])
        text = self.run_decoder(bytes(data))
        self.assertIn("fault log: 0 entries", text.stdout)
        self.assertIn("start log: 0 entries", text.stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: whose address, region offsets and an example read using a freely available tool the decoder's help states, with a warning that a bank-2 or mass erase while programming the board loses the records.
    def test_the_help_states_the_address_the_offsets_a_free_read_tool_and_the_erase_warning(self):
        result = subprocess.run([sys.executable, SCRIPT, "--help"], capture_output=True, text=True,
                                check=False)
        self.assertEqual(0, result.returncode)
        for words in ("0x08100000", "0x20000", "0x60000", "openocd", "dump_image bank2.bin 0x08100000",
                      "A bank-2 or mass erase while programming the board loses the records",
                      "flash bank2.bin"):
            with self.subTest(words=words):
                self.assertIn(words, " ".join(result.stdout.split()))

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: Tests cover an image that cannot be read.
    def test_an_image_too_short_or_missing_is_refused_with_status_two(self):
        short = self.run_decoder(b"\xff" * 4096)
        self.assertEqual(2, short.returncode)
        self.assertIn("at least", short.stderr)
        self.assertEqual("", short.stdout)

        missing = subprocess.run([sys.executable, SCRIPT, os.path.join(self.directory.name, "none")],
                                 capture_output=True, text=True, check=False)
        self.assertEqual(2, missing.returncode)
        self.assertIn("decode_fault_log:", missing.stderr)


if __name__ == "__main__":
    unittest.main()
