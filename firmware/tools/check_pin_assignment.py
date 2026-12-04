#!/usr/bin/env python3
"""Fail when the firmware's channel-to-pin assignment differs from a pin allocation record.

A board and the code that drives it must not disagree about which output is
which. The board's side of that is held by the board check; this holds the
firmware's side, so the board tool never reads firmware source and this tier
never reads a board. Both are held to the same record.

The firmware's assignment is read out of its source rather than restated here:
the output line table, the positional array of lines in the order of the
channel vocabulary's enumerators -- so a channel is identified by its place in
the table and never by a comment beside the entry. Each entry states its own
port, pin, drive form (a timer channel, as OUTPUT_DRIVE_TIM1_CH2, or a plain
output, OUTPUT_DRIVE_PLAIN), timer, compare channel and alternate function, so
channels on different ports and driven in different ways are each read where
they are stated.

Each pin is written as the port letter then number, as in PC6, which is how the
record writes it. The record is the pin allocation record's `channels` list; an
entry takes part when it carries a `firmware_channel` key naming a channel by
the identifier the vocabulary gives it, and its `firmware_drive` states how the
pin is driven: a timer channel written TIMn_CHm, or the word output for a plain
output. The rest of the record belongs to the board check. The record is read
strictly: a key given twice or a YAML merge key is refused, since a reader and
this check could each take a different value.

Checked, each failure naming the channel and both sides where both exist:

  * a channel the firmware assigns that no record entry names,
  * a record entry naming a channel the firmware does not assign,
  * a channel on a different port or pin than the record names,
  * a channel driven in a different form than the record names (a plain output
    against a timer channel, or another timer or channel),
  * a timer entry whose alternate function names another timer than its timer
    field, and one whose timer or compare channel field disagrees with the
    timer channel its drive form names -- the vendor library cross-checks none
    of them, so such an entry compiles and drives nothing,
  * a channel the record names twice, and two channels on one pin, whether the
    repeat is in the firmware table or in the record,
  * a record that cannot be parsed, has no entry naming a channel, or has an
    entry naming a channel without a usable controller_pin or firmware_drive,
  * a table entry whose port, pin or drive cannot be read, and a table with fewer
    entries than the vocabulary, since an entry left out is zero-filled by the
    compiler and would otherwise leave its channel unchecked.

It fails rather than passes when there is nothing to inspect: an empty record
would otherwise pass any firmware, and firmware in which no line table is found
would pass any record.

Exit status: 0 when the assignment matches, 1 when it does not, 2 when the check
could not inspect its input (a file that is not there, no vocabulary, or PyYAML
not installed).

Usage: check_pin_assignment.py --firmware <source> --include-dir <dir> --record <yaml>
"""

from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_actuation_declaration import VOCABULARY_HEADER, vocabulary  # noqa: E402
from check_support_status import Uninspectable, read_input  # noqa: E402
from vendor_symbols import strip_comments_and_strings  # noqa: E402

#: The array the firmware lists each output channel's line in.
PIN_TABLE = "output_line"

#: The keys of the record this check reads. The rest belong to the board check.
RECORD_CHANNELS = "channels"
RECORD_CHANNEL = "firmware_channel"
RECORD_PIN = "controller_pin"
RECORD_DRIVE = "firmware_drive"

#: How the record writes a plain output's drive form.
PLAIN_OUTPUT = "output"

#: A controller pin as the record writes it: the port letter then the number.
_RECORD_PIN = re.compile(r"^P([A-K])([0-9]|1[0-5])$")
_RECORD_DRIVE = re.compile(r"^TIM([0-9]+)_CH([1-6])$")
_TABLE_PORT = re.compile(r"^GPIO([A-K])$")
_TABLE_PIN = re.compile(r"^GPIO_PIN_([0-9]|1[0-5])$")
_TABLE_PLAIN = "OUTPUT_DRIVE_PLAIN"
_TABLE_TIMER_DRIVE = re.compile(r"^OUTPUT_DRIVE_(TIM[0-9]+)_CH([1-6])$")
_TABLE_TIMER = re.compile(r"^TIM[0-9]+$")
_TABLE_CHANNEL = re.compile(r"^TIM_CHANNEL_([1-6])$")
_TABLE_ALTERNATE = re.compile(r"^GPIO_AF[0-9]+_(TIM[0-9]+)$")

#: The fields of one table entry, in the order the entry states them.
ENTRY_FIELDS = ("port", "pin", "drive", "timer", "channel", "alternate")

_TABLE_DECLARATION = re.compile(
    r"\b" + PIN_TABLE + r"\s*\[[^\]]*\]\s*=\s*\{"
)

INSTALL_HINT = "install it (pip install pyyaml, or the python3-yaml package)"


class RecordForm(Exception):
    """The record is YAML, but not in the one form this check reads."""


def load_yaml():
    """PyYAML, or the reason this check cannot run without it."""
    try:
        import yaml
    except ImportError as absent:
        raise Uninspectable(
            f"PyYAML is needed to read the pin allocation record and is not installed; "
            f"{INSTALL_HINT}"
        ) from absent
    return yaml


def strict_yaml(yaml, text: str):
    """The YAML document in `text`, refusing a key given twice or a merge key."""

    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            line = key_node.start_mark.line + 1
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise RecordForm(
                    f"it uses a YAML merge key (<<) at line {line}; write every key out in full"
                )
            key = loader.construct_object(key_node, deep=True)
            if key in keys:
                raise RecordForm(
                    f"it gives the key '{key}' more than once (again at line {line}); "
                    "give it once"
                )
            keys.add(key)
        return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    return yaml.load(text, Loader=Loader)


def read_record(
    path: str, key: str = RECORD_CHANNEL, drives: dict[str, list[str]] | None = None
) -> tuple[dict[str, list[str]], list[str]]:
    """The record's pins by channel, and what stops the record being usable.

    `key` is the entry key that names a channel for the check reading the
    record; an entry without it belongs to another check and takes no part.
    Each channel maps to every pin the record gives it, in order, so a channel
    named twice is visible rather than collapsed into the last entry. When
    `drives` is given, each entry must also state its drive form, which is
    gathered there by channel in the same way.
    """
    yaml = load_yaml()
    if not os.path.isfile(path):
        raise Uninspectable(f"no pin allocation record at {path}")

    problems: list[str] = []
    text = read_input(path, "pin allocation record")
    try:
        document = strict_yaml(yaml, text)
    except RecordForm as refused:
        return {}, [f"record {path}: {refused}"]
    except yaml.YAMLError as unreadable:
        detail = str(unreadable).replace("\n", " ")
        return {}, [f"record {path}: it cannot be parsed as YAML ({detail})"]

    if not isinstance(document, dict) or not isinstance(document.get(RECORD_CHANNELS), list):
        return {}, [f"record {path}: it has no '{RECORD_CHANNELS}' list"]

    pins: dict[str, list[str]] = {}
    for index, entry in enumerate(document[RECORD_CHANNELS], start=1):
        where = f"record entry {index}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: it is not a mapping of keys")
            continue
        if key not in entry:
            # Held by the board check, which compares the rest of the record.
            continue
        channel = entry[key]
        if not isinstance(channel, str) or not channel.strip():
            problems.append(f"{where}: its '{key}' is empty or not a name")
            continue
        pin = entry.get(RECORD_PIN)
        if pin is None:
            problems.append(f"{where} ({channel}): it has no '{RECORD_PIN}'")
            continue
        if not isinstance(pin, str) or _RECORD_PIN.match(pin) is None:
            problems.append(
                f"{where} ({channel}): '{RECORD_PIN}' {pin!r} is not a pin written as the "
                "port letter then number, as in PC6"
            )
            continue
        if drives is not None:
            drive = entry.get(RECORD_DRIVE)
            if not isinstance(drive, str) or (
                drive != PLAIN_OUTPUT and _RECORD_DRIVE.match(drive) is None
            ):
                problems.append(
                    f"{where} ({channel}): '{RECORD_DRIVE}' {drive!r} is not a drive form "
                    f"written as a timer channel, as in TIM1_CH2, or the word {PLAIN_OUTPUT}"
                )
                continue
            drives.setdefault(channel, []).append(drive)
        pins.setdefault(channel, []).append(pin)

    if not pins and not problems:
        problems.append(
            f"record {path}: no entry carries '{key}', so it names no channel to "
            "compare and would pass any firmware"
        )
    return pins, problems


def table_entries(cleaned: str, start: int) -> tuple[list[str] | None, int]:
    """The text of each brace-enclosed entry of the table opened at `start`.

    `start` is just past the table's opening brace. Returns None when the table
    is never closed, and otherwise the entries and the position of its closing
    brace. Text between entries that is not an entry is returned as an entry of
    its own, so it is reported as unreadable rather than skipped.
    """
    entries: list[str] = []
    depth = 0
    position = start
    loose = ""
    entry_start = 0
    while position < len(cleaned):
        character = cleaned[position]
        if character == "{":
            if depth == 0:
                if loose.strip(" \t\r\n,"):
                    entries.append(loose.strip(" \t\r\n,"))
                loose = ""
                entry_start = position + 1
            depth += 1
        elif character == "}":
            if depth == 0:
                if loose.strip(" \t\r\n,"):
                    entries.append(loose.strip(" \t\r\n,"))
                return entries, position
            depth -= 1
            if depth == 0:
                entries.append("{" + cleaned[entry_start:position] + "}")
        elif depth == 0:
            loose += character
        position += 1
    return None, position


def read_line(element: str) -> tuple[dict[str, str] | None, str | None]:
    """One table entry's port letter, pin number and drive form, or why it cannot be read.

    The drive form is returned as the record writes it: TIMn_CHm for a timer
    channel, the word output for a plain output. A timer entry is also held to
    itself: its timer, compare channel and alternate function must name the
    timer channel its drive form names.
    """
    if not (element.startswith("{") and element.endswith("}")):
        return None, f"'{element}' is not a brace-enclosed entry of {len(ENTRY_FIELDS)} fields"
    fields = [field.strip() for field in element[1:-1].split(",")]
    if fields and fields[-1] == "":
        fields.pop()
    if len(fields) != len(ENTRY_FIELDS):
        return None, (
            f"it states {len(fields)} field(s), not the {len(ENTRY_FIELDS)} of "
            f"{', '.join(ENTRY_FIELDS)}"
        )
    port, pin, drive, timer, channel, alternate = fields

    port_named = _TABLE_PORT.match(port)
    if port_named is None:
        return None, f"its port '{port}' is not a plain GPIOx port, so the port cannot be read"
    pin_named = _TABLE_PIN.match(pin)
    if pin_named is None:
        return None, f"its pin '{pin}' is not a plain GPIO_PIN_n constant, so the pin cannot be read"

    line = {"pin": f"P{port_named.group(1)}{pin_named.group(1)}"}
    if drive == _TABLE_PLAIN:
        line["drive"] = PLAIN_OUTPUT
        return line, None

    drive_named = _TABLE_TIMER_DRIVE.match(drive)
    if drive_named is None:
        return None, (
            f"its drive '{drive}' is neither {_TABLE_PLAIN} nor OUTPUT_DRIVE_TIMn_CHm, so the "
            "drive cannot be read"
        )
    drive_timer, drive_channel = drive_named.group(1), drive_named.group(2)
    line["drive"] = f"{drive_timer}_CH{drive_channel}"

    if _TABLE_TIMER.match(timer) is None:
        return None, f"its timer '{timer}' is not a plain TIMn instance, so the timer cannot be read"
    if timer != drive_timer:
        line["fault"] = (
            f"its timer {timer} disagrees with the timer {drive_timer} its drive form "
            f"{line['drive']} names"
        )
        return line, None
    channel_named = _TABLE_CHANNEL.match(channel)
    if channel_named is None:
        return None, (
            f"its compare channel '{channel}' is not a plain TIM_CHANNEL_n constant, so the "
            "channel cannot be read"
        )
    if channel_named.group(1) != drive_channel:
        line["fault"] = (
            f"its compare channel {channel} disagrees with the channel its drive form "
            f"{line['drive']} names"
        )
        return line, None
    alternate_named = _TABLE_ALTERNATE.match(alternate)
    if alternate_named is None:
        return None, (
            f"its alternate function '{alternate}' is not a plain GPIO_AFn_TIMm constant, so "
            "the timer it brings out cannot be read"
        )
    if alternate_named.group(1) != timer:
        line["fault"] = (
            f"its alternate function {alternate} names {alternate_named.group(1)}, "
            f"another timer than its timer {timer}"
        )
    return line, None


def read_firmware(
    path: str, channels: list[str]
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """The pin and drive form the firmware gives each channel, and what stops the table being read.

    The table is positional, so the channel at each place is the vocabulary's
    enumerator at that place. A place beyond the vocabulary names no channel,
    and a channel beyond the table is one the firmware does not assign.
    """
    if not os.path.isfile(path):
        raise Uninspectable(f"no firmware source at {path}")

    cleaned = strip_comments_and_strings(read_input(path, "firmware source"))

    declarations = list(_TABLE_DECLARATION.finditer(cleaned))
    if not declarations:
        return {}, [f"firmware {path}: no line table named '{PIN_TABLE}' is found"]
    if len(declarations) > 1:
        return {}, [f"firmware {path}: '{PIN_TABLE}' is declared more than once"]

    elements, _ = table_entries(cleaned, declarations[0].end())
    if elements is None:
        return {}, [f"firmware {path}: the '{PIN_TABLE}' table is never closed"]
    if not elements:
        return {}, [f"firmware {path}: the '{PIN_TABLE}' table lists no line"]

    problems: list[str] = []
    assigned: dict[str, dict[str, str]] = {}
    for place, element in enumerate(elements):
        label = channels[place] if place < len(channels) else f"place {place}"
        line, unreadable = read_line(element)
        if unreadable is not None:
            problems.append(f"firmware {PIN_TABLE}[{place}] ({label}): {unreadable}")
            continue
        if "fault" in line:
            problems.append(f"firmware {PIN_TABLE}[{place}] ({label}): {line['fault']}")
            continue
        if place < len(channels):
            assigned[channels[place]] = line

    if len(elements) > len(channels):
        problems.append(
            f"firmware {PIN_TABLE} lists {len(elements)} line(s) for a vocabulary of "
            f"{len(channels)} channel(s), so a line names no channel"
        )
    if len(elements) < len(channels):
        omitted = ", ".join(channels[len(elements):])
        problems.append(
            f"firmware {PIN_TABLE} lists {len(elements)} line(s) for a vocabulary of "
            f"{len(channels)} channel(s), so no line is stated for {omitted}"
        )
    return assigned, problems


def compare(
    channels: list[str],
    assigned: dict[str, dict[str, str]],
    recorded: dict[str, list[str]],
    recorded_drives: dict[str, list[str]],
) -> list[str]:
    """Every way the firmware's assignment and the record's disagree."""
    findings: list[str] = []

    for channel in channels:
        if channel in assigned and channel not in recorded:
            findings.append(
                f"channel {channel}: firmware assigns {assigned[channel]['pin']}, "
                "no record entry names it"
            )
    for channel, pins in recorded.items():
        if channel not in assigned and channel in channels:
            findings.append(
                f"channel {channel}: record names {pins[0]}, the firmware does not assign it"
            )
        elif channel not in channels:
            findings.append(
                f"channel {channel}: record names {pins[0]}, the vocabulary has no such channel "
                "so the firmware does not assign it"
            )
    for channel, pins in recorded.items():
        if len(pins) > 1:
            findings.append(
                f"channel {channel}: record names it {len(pins)} times ({', '.join(pins)})"
            )
    for channel in channels:
        if channel in assigned and channel in recorded:
            pin = assigned[channel]["pin"]
            if pin not in recorded[channel]:
                findings.append(
                    f"channel {channel}: firmware assigns {pin}, "
                    f"record names {', '.join(recorded[channel])}"
                )
            drive = assigned[channel]["drive"]
            if drive not in recorded_drives.get(channel, []):
                findings.append(
                    f"channel {channel}: firmware drives it as {drive}, "
                    f"record names {', '.join(recorded_drives.get(channel, []))}"
                )

    by_firmware: dict[str, list[str]] = {}
    for channel in channels:
        if channel in assigned:
            by_firmware.setdefault(assigned[channel]["pin"], []).append(channel)
    for pin, sharing in by_firmware.items():
        if len(sharing) > 1:
            findings.append(f"pin {pin}: firmware assigns it to {', '.join(sharing)}")

    by_record: dict[str, list[str]] = {}
    for channel, pins in recorded.items():
        for pin in set(pins):
            by_record.setdefault(pin, []).append(channel)
    for pin, sharing in by_record.items():
        if len(sharing) > 1:
            findings.append(f"pin {pin}: record gives it to {', '.join(sorted(sharing))}")

    return findings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--firmware", required=True, help="the source file holding the output line table")
    parser.add_argument(
        "--include-dir", required=True, help="the directory the channel vocabulary sits in"
    )
    parser.add_argument(
        "--record",
        required=True,
        help=f"the pin allocation record (YAML, a '{RECORD_CHANNELS}' list whose entries carry "
        f"'{RECORD_CHANNEL}', '{RECORD_PIN}' and '{RECORD_DRIVE}')",
    )
    args = parser.parse_args(argv)

    try:
        channels = vocabulary(os.path.join(args.include_dir, VOCABULARY_HEADER))
        if not channels:
            raise Uninspectable(
                "the vocabulary declares no channel, so there is nothing for a pin to be assigned to"
            )
        recorded_drives: dict[str, list[str]] = {}
        recorded, record_problems = read_record(args.record, RECORD_CHANNEL, recorded_drives)
        assigned, firmware_problems = read_firmware(args.firmware, channels)
    except Uninspectable as absent:
        print(f"check_pin_assignment: could not inspect: {absent}", file=sys.stderr)
        return 2

    # Compared only when both halves were read in full: a half that was not
    # would report every channel it lost as a disagreement of its own.
    findings = firmware_problems + record_problems
    if not findings:
        findings = compare(channels, assigned, recorded, recorded_drives)

    if findings:
        print(
            "check_pin_assignment: the firmware's channel-to-pin assignment is not the one the "
            "record names",
            file=sys.stderr,
        )
        for finding in findings:
            print(f"  {finding}", file=sys.stderr)
        return 1

    print(
        f"check_pin_assignment: {len(assigned)} channel(s) are assigned the pins and drive forms "
        "the record names"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
