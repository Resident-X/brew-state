"""The host decoder of the fault log held to the firmware headers it decodes: the
entry layout, the type word and layout version, the kinds, the flags, the
conditions, the no-reading value, the calibration states and the placement of the
logs in bank 2. The decoder is read without the firmware source, so nothing else
ties its figures to the source that writes the entries; a figure that moves in one
and not the other fails here, naming it.
"""

from __future__ import annotations

import os
import re
import struct
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRMWARE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import decode_fault_log as decoder  # noqa: E402

UNIT_READS = {
    "paths": [
        "firmware/tools/decode_fault_log.py",
        "firmware/src/hw/common/fault_log.h",
        "firmware/src/hw/common/nv_store.h",
        "firmware/include/hw_interface.h",
        "firmware/boards/stm32h743vit6_image_in_bank1.ld",
    ],
    "tools": ["python"],
}

#: What the decoder calls each condition the firmware's enumeration holds, which only
#: a person can say; the enumerators' values are read from the header.
CONDITION_NAMES = {
    "HW_FAULT_NOT_CONFIRMED": "load-power-not-confirmed",
    "HW_FAULT_CHECKS_CANNOT_RUN": "checks-cannot-run",
    "HW_FAULT_LOAD_DRAWS": "load-draws-while-off",
    "HW_FAULT_WELDED_OR_BYPASS": "welded-or-bypass",
    "HW_FAULT_SWITCH_ON_WELD": "switch-on-weld",
}
KIND_NAMES = {
    "FAULT_LOG_KIND_FAULT": "fault",
    "FAULT_LOG_KIND_ACKNOWLEDGEMENT": "acknowledgement",
    "FAULT_LOG_KIND_START": "start",
    "FAULT_LOG_KIND_BASELINE": "baseline",
}
CALIBRATION_NAMES = {
    "HW_CALIBRATION_NOT_APPLICABLE": "not applicable",
    "HW_CALIBRATION_UNCALIBRATED": "uncalibrated",
    "HW_CALIBRATION_CALIBRATED": "calibrated",
}
FIELDS = ("TYPE", "VERSION", "KIND", "CONDITION", "FLAGS", "SEQUENCE", "START", "SECONDS",
          "MEASURED", "BASELINE", "CHECK")


def read(*parts):
    with open(os.path.join(FIRMWARE, *parts), encoding="utf-8") as handle:
        return handle.read()


def defines(text):
    found = {}
    for name, value in re.findall(r"^#define\s+(\w+)\s+(\(?-?[0-9A-Fa-fx ()+-]+u?\)?)", text,
                                  re.MULTILINE):
        try:
            found[name] = int(value.strip("()").replace("u", "").replace(" ", ""), 0)
        except ValueError:
            continue
    return found


def enumerators(text, type_name):
    body = re.search(r"typedef enum \{([^{}]*)\}\s*%s;" % type_name, text).group(1)
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)
    values, next_value = {}, 0
    for item in body.split(","):
        item = item.strip()
        if not item:
            continue
        name, _, value = item.partition("=")
        next_value = int(value.strip(), 0) if value.strip() else next_value
        values[name.strip()] = next_value
        next_value += 1
    return values


class TheDecoderAgreesWithTheFirmwareHeaders(unittest.TestCase):

    def setUp(self):
        self.log = defines(read("src", "hw", "common", "fault_log.h"))
        self.store = defines(read("src", "hw", "common", "nv_store.h"))
        self.seam = read("include", "hw_interface.h")

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from a raw image from its base address and prints every record, naming the condition and every field in words a builder reads without the firmware source tree.
    def test_the_entry_layout_the_type_word_and_the_version_are_the_headers(self):
        offsets, at = {}, 0
        code = decoder.ENTRY_FORMAT[1:]
        self.assertEqual(len(FIELDS), len(code))
        for field, letter in zip(FIELDS, code):
            offsets[field] = at
            at += struct.calcsize("<" + letter)
        self.assertEqual(struct.calcsize(decoder.ENTRY_FORMAT), decoder.ENTRY_BYTES)
        self.assertEqual(self.store["NV_STORE_WORD_BYTES"], decoder.ENTRY_BYTES)
        for field in FIELDS:
            self.assertEqual(self.log["FAULT_LOG_AT_" + field], offsets[field], field)
        self.assertEqual(self.log["FAULT_LOG_AT_CHECK"], decoder.ENTRY_BYTES - 4)
        self.assertEqual(self.log["FAULT_LOG_TYPE"], decoder.TYPE)
        self.assertEqual(self.log["FAULT_LOG_LAYOUT_VERSION"], decoder.LAYOUT_VERSION)
        self.assertEqual(self.store["NV_STORE_SECTOR_BYTES"], decoder.SECTOR_BYTES)
        self.assertEqual(self.store["NV_STORE_SECTOR_BYTES"] // self.store["NV_STORE_WORD_BYTES"],
                         decoder.SLOTS)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from a raw image from its base address and prints every record, naming the condition and every field in words a builder reads without the firmware source tree.
    def test_the_kinds_and_the_flag_bits_are_the_headers(self):
        self.assertEqual(sorted(KIND_NAMES), sorted(n for n in self.log if n.startswith("FAULT_LOG_KIND_")))
        self.assertEqual({self.log[name]: word for name, word in KIND_NAMES.items()}, decoder.KINDS)
        self.assertEqual((self.log["FAULT_LOG_KIND_FAULT"], self.log["FAULT_LOG_KIND_ACKNOWLEDGEMENT"]),
                         decoder.FAULT_LOG_KINDS)
        self.assertEqual((self.log["FAULT_LOG_KIND_START"], self.log["FAULT_LOG_KIND_BASELINE"]),
                         decoder.START_LOG_KINDS)
        self.assertEqual(self.log["FAULT_LOG_FLAG_IN_SERVICE"], decoder.FLAG_IN_SERVICE)
        self.assertEqual(self.log["FAULT_LOG_FLAG_LOAD_POWER"], decoder.FLAG_LOAD_POWER)
        self.assertEqual(self.log["FAULT_LOG_FLAG_CALIBRATION_SHIFT"], decoder.FLAG_CALIBRATION_SHIFT)
        self.assertEqual(self.log["FAULT_LOG_FLAG_CALIBRATION_MASK"], decoder.FLAG_CALIBRATION_MASK)
        self.assertEqual(self.log["FAULT_LOG_FLAG_CARRIED"], decoder.FLAG_CARRIED)
        self.assertEqual(self.log["FAULT_LOG_FLAG_ENTRIES_DROPPED"], decoder.FLAG_ENTRIES_DROPPED)
        flags = sorted(n for n in self.log if n.startswith("FAULT_LOG_FLAG_"))
        self.assertEqual(["FAULT_LOG_FLAG_CALIBRATION_MASK", "FAULT_LOG_FLAG_CALIBRATION_SHIFT",
                          "FAULT_LOG_FLAG_CARRIED", "FAULT_LOG_FLAG_ENTRIES_DROPPED",
                          "FAULT_LOG_FLAG_IN_SERVICE",
                          "FAULT_LOG_FLAG_LOAD_POWER"], flags)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder names each condition in words, naming both candidates for a welded-or-bypass record, without the firmware source tree.
    def test_the_conditions_the_calibration_states_and_the_no_reading_value_are_the_headers(self):
        conditions = enumerators(self.seam, "hw_fault_condition_t")
        self.assertEqual(sorted(CONDITION_NAMES), sorted(conditions))
        self.assertEqual({conditions[name]: word for name, word in CONDITION_NAMES.items()},
                         {value: names[0] for value, names in decoder.CONDITIONS.items()})
        self.assertEqual([conditions["HW_FAULT_WELDED_OR_BYPASS"]], list(decoder.CANDIDATES))
        states = enumerators(self.seam, "hw_calibration_state_t")
        self.assertEqual(sorted(CALIBRATION_NAMES), sorted(states))
        self.assertEqual({states[name]: word for name, word in CALIBRATION_NAMES.items()},
                         decoder.CALIBRATION)
        kinds = enumerators(self.seam, "hw_fault_kind_t")
        self.assertEqual({"HW_FAULT_KIND_FAULT": self.log["FAULT_LOG_KIND_FAULT"],
                          "HW_FAULT_KIND_ACKNOWLEDGEMENT": self.log["FAULT_LOG_KIND_ACKNOWLEDGEMENT"]},
                         kinds)
        self.assertIn("#define HW_FAULT_NO_READING (-2147483647 - 1)", self.seam)
        self.assertEqual(-(2 ** 31), decoder.NO_READING)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: The builder retrieves the records from a raw image of bank 2 from its base address, each log at the offset the decoder's help states.
    def test_the_base_address_and_the_log_offsets_are_the_linker_scripts(self):
        script = read("boards", "stm32h743vit6_image_in_bank1.ld")
        origin = {name: int(value, 16) for name, value in
                  re.findall(r"^\s+(\w+)\s*\(r\)\s*:\s*ORIGIN = (0x[0-9A-Fa-f]+)", script, re.MULTILINE)}
        length = {name: int(value) * 1024 for name, value in
                  re.findall(r"^\s+(\w+)\s*\(r\)\s*:.*?LENGTH = (\d+)K", script, re.MULTILINE)}
        self.assertEqual(origin["STORE"], decoder.BANK2_BASE)
        self.assertEqual(origin["FAULT_LOG"] - decoder.BANK2_BASE, decoder.FAULT_LOG_OFFSET)
        self.assertEqual(origin["START_LOG"] - decoder.BANK2_BASE, decoder.START_LOG_OFFSET)
        self.assertEqual(2 * decoder.SECTOR_BYTES, length["FAULT_LOG"])
        self.assertEqual(2 * decoder.SECTOR_BYTES, length["START_LOG"])
        self.assertEqual(origin["START_LOG"] + length["START_LOG"] - decoder.BANK2_BASE,
                         decoder.IMAGE_BYTES)


if __name__ == "__main__":
    unittest.main()
