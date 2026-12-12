#!/usr/bin/env python3
"""Read the fault log and the start log out of a raw image of the machine's flash
bank 2 and print what the machine recorded, in order, without the firmware source.

The machine keeps a record of what it observed each time it stopped, and a start
counter beside it, in flash of its own: bank 2 of the controller's flash, which
the program never occupies. Bank 2 begins at the address 0x08100000. From there:

    offset 0x00000  the mains calibration record (one 128 Kbyte sector; not read here)
    offset 0x20000  the fault log, two 128 Kbyte sectors of 4096 entries
    offset 0x60000  the start log, two 128 Kbyte sectors of 4096 entries

Each entry is 32 bytes holding its type, layout version and check value. This
reads the two logs, verifies every entry's check value, and prints every entry:
one that does not verify is shown as such with its bytes and is never skipped,
because a write cut off by losing power is how a fault record is most likely to
look. A fault record says what was observed -- the condition, whether it was
found at switch-on or in service, the current measured and the all-off baseline it
was judged against, whether load power was commanded -- and in which start of the
machine and how many seconds after that start. The machine holds no clock across
power-off, so the order, the start number and the seconds since the start are its
time. A record names no cause: where two causes cannot be told apart, both are
named.

Get the image from a real board with a debug probe, for example with the free
OpenOCD and an ST-LINK:

    openocd -f interface/stlink.cfg -f target/stm32h7x.cfg \\
        -c "init; reset halt; dump_image bank2.bin 0x08100000 0xA0000; exit"

and from the machine simulated on the laptop with the runner's `flash` command,
`flash bank2.bin`, which writes the same image of the emulated flash. Then:

    decode_fault_log.py bank2.bin [--format text|json]

A baseline marked "carried forward" is the previous sector's last accepted baseline
copied into a fresh sector so that the older one could be erased; it is the same
baseline, not a further switch-on. A sector whose entries do not run from its start
with nothing erased between is erase debris: its entries are shown and marked, never
read as records, and it does not decide the order of the output.

A bank-2 or mass erase while programming the board loses the records: read them
first.

Exit status: 0 when every entry verifies, 1 when some entry does not (all are
still printed), 2 when the image cannot be read as one.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib

BANK2_BASE = 0x08100000
SECTOR_BYTES = 0x20000
ENTRY_BYTES = 32
# An entry as the firmware lays it out: type, version, kind, condition, flags,
# sequence, start, seconds, measured, baseline and check value.
ENTRY_FORMAT = "<IBBBBIIIiiI"
SLOTS = SECTOR_BYTES // ENTRY_BYTES
FAULT_LOG_OFFSET = 0x20000
START_LOG_OFFSET = 0x60000
IMAGE_BYTES = 0xA0000

TYPE = 0x474F4C46
LAYOUT_VERSION = 1
NO_READING = -(2 ** 31)

KINDS = {1: "fault", 2: "acknowledgement", 3: "start", 4: "baseline"}
FAULT_LOG_KINDS = (1, 2)
START_LOG_KINDS = (3, 4)

CONDITIONS = {
    1: ("load-power-not-confirmed",
        "load power not confirmed: no heater drew when load power was commanded"),
    2: ("checks-cannot-run", "the switch-on checks could not run"),
    3: ("load-draws-while-off", "a load draws while every load is commanded off"),
    4: ("welded-or-bypass",
        "contact welded or bypassed: the current stayed above the all-off baseline with load "
        "power released"),
    5: ("switch-on-weld",
        "contact welded, found by the switch-on weld check: a heater drew with load power "
        "commanded open"),
}
CANDIDATES = {
    4: ["a welded contact", "a draw path that does not pass through the contact"],
}
FLAG_IN_SERVICE = 0x01
FLAG_LOAD_POWER = 0x02
FLAG_CALIBRATION_SHIFT = 2
FLAG_CALIBRATION_MASK = 0x03
FLAG_CARRIED = 0x10
FLAG_ENTRIES_DROPPED = 0x20
CALIBRATION = {0: "not applicable", 1: "uncalibrated", 2: "calibrated"}


class Unreadable(Exception):
    """The image is not one this can read."""


def decode_entry(word: bytes, kinds) -> dict:
    """One 32-byte entry as a dictionary; `verifies` is false when it does not."""
    entry = {"verifies": False, "bytes": word.hex()}
    type_, version, kind, condition, flags, sequence, start, seconds, measured, baseline, check = \
        struct.unpack(ENTRY_FORMAT, word)
    if type_ != TYPE:
        entry["problem"] = "its type word is not the log's"
        return entry
    if version != LAYOUT_VERSION:
        entry["problem"] = "its layout version is %d, which this reads as %d" % (
            version, LAYOUT_VERSION)
        return entry
    if check != zlib.crc32(word[:28]) & 0xFFFFFFFF:
        entry["problem"] = "its check value does not match its contents"
        return entry
    if kind not in kinds:
        entry["problem"] = "its kind %d is not one this log holds" % kind
        return entry
    entry["verifies"] = True
    entry["kind"] = KINDS[kind]
    entry["sequence"] = sequence
    entry["start_number"] = start
    entry["seconds_since_start"] = seconds
    entry["found"] = "in service" if flags & FLAG_IN_SERVICE else "at switch-on"
    entry["load_power_commanded"] = bool(flags & FLAG_LOAD_POWER)
    entry["calibration_state"] = CALIBRATION.get((flags >> FLAG_CALIBRATION_SHIFT) & FLAG_CALIBRATION_MASK,
                                                  "unknown")
    entry["entries_dropped_before"] = bool(flags & FLAG_ENTRIES_DROPPED)
    entry["measured_ma"] = None if measured == NO_READING else measured
    entry["baseline_ma"] = None if baseline == NO_READING else baseline
    if kind == 4:
        entry["carried"] = bool(flags & FLAG_CARRIED)
    if kind in FAULT_LOG_KINDS:
        name, words = CONDITIONS.get(condition, ("unknown-%d" % condition,
                                                  "a condition value %d this does not know" % condition))
        entry["condition"] = name
        entry["condition_text"] = words
        entry["condition_value"] = condition
        if condition in CANDIDATES:
            entry["candidates"] = CANDIDATES[condition]
    else:
        del entry["found"], entry["measured_ma"]
    return entry


DEBRIS = ("it lies in a sector whose entries do not run from its start with nothing erased "
          "between, which is what a cut-off erase leaves: debris, not an entry")


def decode_log(image: bytes, offset: int, kinds) -> list:
    """Every entry of a log's two sectors, the older sector first, with the slot
    it is in. Blank slots are not entries. A sector that is not a run of entries
    from its start (erase debris) is shown, its entries marked as debris and not
    verifying, and it never decides the order of the output."""
    sectors = []
    debris = []
    for sector in range(2):
        found = []
        blank_seen = False
        run_broken = False
        for slot in range(SLOTS):
            at = offset + sector * SECTOR_BYTES + slot * ENTRY_BYTES
            word = image[at:at + ENTRY_BYTES]
            if word == b"\xff" * ENTRY_BYTES:
                blank_seen = True
                continue
            run_broken = run_broken or blank_seen
            entry = decode_entry(word, kinds)
            entry["sector"] = sector
            entry["slot"] = slot
            found.append(entry)
        sectors.append(found)
        debris.append(run_broken)
    for found, broken in zip(sectors, debris):
        if broken:
            for entry in found:
                entry["verifies"] = False
                entry["debris"] = True
                entry["problem"] = DEBRIS

    def newest(found):
        return max((entry["sequence"] for entry in found if entry["verifies"]), default=-1)

    if debris[0] != debris[1]:
        # The debris is placed first, ahead of the sector that holds entries.
        if debris[1]:
            sectors.reverse()
    elif newest(sectors[1]) < newest(sectors[0]):
        sectors.reverse()
    return sectors[0] + sectors[1]


def decode_image(image: bytes) -> dict:
    """Both logs of a raw image of bank 2 from its base address."""
    if len(image) < IMAGE_BYTES:
        raise Unreadable("the image is %d bytes; bank 2's logs end at 0x%X, so at least %d are "
                         "needed" % (len(image), IMAGE_BYTES, IMAGE_BYTES))
    return {
        "image_base_address": "0x%08X" % BANK2_BASE,
        "fault_log": decode_log(image, FAULT_LOG_OFFSET, FAULT_LOG_KINDS),
        "start_log": decode_log(image, START_LOG_OFFSET, START_LOG_KINDS),
    }


def reading(value) -> str:
    return "no reading" if value is None else "%d mA" % value


DROPPED_NOTE = ("; entries were dropped before this one for want of room while an erase "
                "ran, so the log is missing some")


def describe(entry: dict) -> str:
    text = describe_entry(entry)
    if entry["verifies"] and entry["entries_dropped_before"]:
        first, _, rest = text.partition("\n")
        text = first + DROPPED_NOTE + ("\n" + rest if rest else "")
    return text


def describe_entry(entry: dict) -> str:
    where = "sector %d slot %d" % (entry["sector"], entry["slot"])
    if not entry["verifies"]:
        return "%s: DOES NOT VERIFY (%s); bytes %s" % (where, entry["problem"], entry["bytes"])
    when = "start %d, %d s after the start" % (entry["start_number"], entry["seconds_since_start"])
    head = "#%d %s: %s" % (entry["sequence"], where, when)
    if entry["kind"] == "start":
        return "%s: the machine started" % head
    if entry["kind"] == "baseline":
        return "%s: a switch-on passed its checks; it accepted a contact-open all-off baseline of " \
               "%s (calibration %s)%s" % (head, reading(entry["baseline_ma"]),
                                          entry["calibration_state"],
                                          "; carried forward from the sector before"
                                          if entry["carried"] else "")
    lines = ["%s: %s" % (head, "acknowledged" if entry["kind"] == "acknowledgement" else "fault"),
             "    condition: %s (%s)" % (entry["condition"], entry["condition_text"]),
             "    found %s; load power was %s" % (
                 entry["found"], "commanded" if entry["load_power_commanded"] else "not commanded"),
             "    measured %s against a baseline of %s; calibration %s" % (
                 reading(entry["measured_ma"]), reading(entry["baseline_ma"]),
                 entry["calibration_state"])]
    if "candidates" in entry:
        lines.append("    either: " + ", or ".join(entry["candidates"]))
    return "\n".join(lines)


def as_text(decoded: dict) -> str:
    out = ["bank 2 image from %s" % decoded["image_base_address"]]
    for title, key in (("fault log", "fault_log"), ("start log", "start_log")):
        out.append("")
        out.append("%s: %d entries" % (title, len(decoded[key])))
        out.extend(describe(entry) for entry in decoded[key])
    return "\n".join(out)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     epilog=__doc__.split("\n\n", 1)[1],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", help="a raw image of flash bank 2 from 0x08100000")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    arguments = parser.parse_args(argv)
    try:
        with open(arguments.image, "rb") as handle:
            decoded = decode_image(handle.read())
    except (OSError, Unreadable) as error:
        print("decode_fault_log: %s" % error, file=sys.stderr)
        return 2
    if arguments.format == "json":
        print(json.dumps(decoded, indent=2))
    else:
        print(as_text(decoded))
    unverified = any(not entry["verifies"] for key in ("fault_log", "start_log")
                     for entry in decoded[key])
    return 1 if unverified else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
