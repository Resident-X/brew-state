#!/usr/bin/env python3
"""What the hardware seam declares, read out of its own source.

The emulation run and the suites that judge it work from figures the seam
declares: the channels it enumerates, and the scale the converter behind those
channels reports at. Written down and left there, each of those is a copy, and a
copy is a thing that eventually disagrees with the original -- a channel added to
the seam without a converter input or a compare register behind it, exactly the
defect this tier exists to catch, would be a channel the run never reaches and
the suite never misses, and every assertion would pass over the smaller, older
set.

So the declarations are read here, and the callers assert their own figures
against what this returns. The reading follows the same convention as the
build-time header checks beside it (`firmware/tools/check_actuation_declaration.py`):
comments and string literals are stripped first, the enum body is found by the
type it names, and the terminating count is named rather than taken as "the last
one", so a channel appended after the count is reported instead of silently
becoming the terminator.

A source that cannot be read, or that declares no such enumeration or no such
macro, raises rather than returning an empty list or a stand-in figure. A check
that inspects nothing must not report success.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
INCLUDE_DIR = os.path.join(FIRMWARE_DIR, "include")
FIRMWARE_TOOLS = os.path.join(FIRMWARE_DIR, "tools")

if FIRMWARE_TOOLS not in sys.path:
    sys.path.insert(0, FIRMWARE_TOOLS)

from vendor_symbols import strip_comments_and_strings  # noqa: E402

#: The sensor channels the control logic can read, and the count terminating them.
SENSOR_HEADER = os.path.join(INCLUDE_DIR, "hw_interface.h")
SENSOR_TYPE = "hw_sensor_channel_t"
SENSOR_COUNT = "HW_SENSOR_CHANNEL_COUNT"

#: The output channels the control logic can command, and the count terminating them.
OUTPUT_HEADER = os.path.join(INCLUDE_DIR, "machine_actuation.h")
OUTPUT_TYPE = "actuation_channel_t"
OUTPUT_COUNT = "ACTUATION_CHANNEL_COUNT"

#: The target implementation of the seam, and the table in it naming the
#: converter channel each sensor channel is read through.
CONVERTER_TABLE_SOURCE = os.path.join(FIRMWARE_DIR, "src", "hw", "stm32", "hw_stm32.c")
CONVERTER_TABLE = "sensor_adc_channel"
CONVERTER_TABLE_UNWIRED = "SENSOR_INPUT_NONE"

_CONVERTER_CHANNEL = re.compile(r"^ADC_CHANNEL_(\d+)$")

_ENUMERATOR = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)")


class Unreadable(RuntimeError):
    """The source is not there, or declares no such enumeration or macro."""


def defined_value(path, macro):
    """The whole number a source file defines a macro as.

    Written once here rather than in each caller, because two of them already
    ask this of the same file about the same pair of macros -- the converter's
    full scale -- and two readers of one declaration are what eventually
    disagree about it. Deliberately narrow: it reads a decimal figure and
    nothing else, so a macro defined as an expression is reported as absent
    rather than guessed at.
    """
    if not os.path.isfile(path):
        raise Unreadable("no source at %s to read %s out of" % (path, macro))

    with open(path, "r", encoding="utf-8") as handle:
        found = re.search(r"#define\s+%s\s+(\d+)\b" % re.escape(macro), handle.read())
    if found is None:
        raise Unreadable("%s declares no #define %s" % (path, macro))
    return int(found.group(1))


def declared(path, type_name, count_name):
    """The enumerators of `type_name` in declaration order, without the count."""
    if not os.path.isfile(path):
        raise Unreadable("no header at %s to read %s out of" % (path, type_name))

    with open(path, "r", encoding="utf-8") as handle:
        cleaned = strip_comments_and_strings(handle.read())

    body = re.search(
        r"\benum\b[^;{]*\{([^}]*)\}\s*" + re.escape(type_name) + r"\s*;",
        cleaned, re.DOTALL)
    if body is None:
        raise Unreadable(
            "%s declares no %s, so the channels it is meant to enumerate "
            "cannot be established" % (path, type_name))

    names = []
    for entry in body.group(1).split(","):
        matched = _ENUMERATOR.match(entry)
        if matched is not None:
            names.append(matched.group(1))

    if count_name not in names:
        raise Unreadable(
            "%s declares %s without a terminating %s, so how many channels "
            "there are cannot be established" % (path, type_name, count_name))
    if names[-1] != count_name:
        raise Unreadable(
            "%s declares a channel after %s, which the count does not cover"
            % (path, count_name))
    return [name for name in names if name != count_name]


def sensor_channels():
    """{index: name} for every sensor channel the seam declares."""
    return dict(enumerate(declared(SENSOR_HEADER, SENSOR_TYPE, SENSOR_COUNT)))


def output_channels():
    """{index: name} for every output channel the seam declares."""
    return dict(enumerate(declared(OUTPUT_HEADER, OUTPUT_TYPE, OUTPUT_COUNT)))


def converter_inputs(path=CONVERTER_TABLE_SOURCE):
    """{sensor channel index: converter channel number} for every sensor channel
    the target's table wires an input to, read out of the table itself.
    """
    if not os.path.isfile(path):
        raise Unreadable("no source at %s to read %s out of" % (path, CONVERTER_TABLE))

    with open(path, "r", encoding="utf-8") as handle:
        cleaned = strip_comments_and_strings(handle.read())

    body = re.search(
        r"\b%s\s*\[[^\]]*\]\s*=\s*\{([^}]*)\}\s*;" % CONVERTER_TABLE, cleaned, re.DOTALL)
    if body is None:
        raise Unreadable("%s defines no %s table" % (path, CONVERTER_TABLE))

    wired = {}
    entries = [entry.strip() for entry in body.group(1).split(",") if entry.strip()]
    for index, entry in enumerate(entries):
        if entry == CONVERTER_TABLE_UNWIRED:
            continue
        matched = _CONVERTER_CHANNEL.match(entry)
        if matched is None:
            raise Unreadable(
                "%s: entry %d of %s is %r, which is neither a converter channel "
                "nor %s" % (path, index, CONVERTER_TABLE, entry, CONVERTER_TABLE_UNWIRED))
        wired[index] = int(matched.group(1))
    if not wired:
        raise Unreadable("%s: %s wires no converter input" % (path, CONVERTER_TABLE))
    return wired


#: The directory holding the target implementation of the seam.
SEAM_SOURCES = os.path.dirname(CONVERTER_TABLE_SOURCE)

_CONVERTER_INSTANCE = re.compile(r"\.Instance\s*=\s*(ADC\d+)\s*;")

#: Every assignment of a peripheral to a handle, however its right side is written.
_INSTANCE_ASSIGNMENT = re.compile(r"[\w\]\)]+\s*(?:\.|->)\s*Instance\s*=(?!=)[^;]*;")

#: The one assignment of a handle's peripheral that is not a converter's.
_TIMER_ASSIGNMENT = re.compile(r"^handle->Instance\s*=\s*timer\s*;$")

_CONVERTER_NAMED = re.compile(r"\b(ADC[1-9])(?:_BASE)?\b")


def converter_instances(directory=SEAM_SOURCES):
    """The converter instances the target implementation configures, read out of
    every source of it, sorted by name. A handle given a peripheral in a form not
    read here, or a converter named that no such reading accounts for, is refused.
    """
    found = set()
    named = set()
    for name in sorted(os.listdir(directory)):
        if not name.endswith((".c", ".h")):
            continue
        with open(os.path.join(directory, name), encoding="utf-8") as handle:
            source = strip_comments_and_strings(handle.read())
        for assignment in _INSTANCE_ASSIGNMENT.findall(source):
            resolved = _CONVERTER_INSTANCE.search(assignment)
            if resolved is not None:
                found.add(resolved.group(1))
            elif not _TIMER_ASSIGNMENT.match(assignment):
                raise Unreadable("%s: \"%s\" gives a handle a peripheral in a form that does not "
                                 "say which converter it is" % (name, assignment))
        named.update(_CONVERTER_NAMED.findall(source))
    if not found:
        raise Unreadable("no source under %s configures a converter instance" % directory)
    if named - found:
        raise Unreadable("%s under %s: named, but not as a converter instance a handle is given"
                         % (", ".join(sorted(named - found)), directory))
    return sorted(found)


#: The table in the target implementation naming the line behind each output
#: channel, and the one naming the pin each sensor channel's input arrives on.
OUTPUT_LINE_TABLE = "output_line"
SENSOR_PIN_TABLE = "sensor_input_pin"

#: How a plain output's drive form is written once read.
PLAIN_OUTPUT = "output"

_TIMER_DRIVE = re.compile(r"^TIM([0-9]+)_CH([1-6])$")
_PIN_ENTRY = re.compile(r"^\{\s*GPIO([A-K])\s*,\s*GPIO_PIN_([0-9]+)\s*\}$")
_NO_PIN_ENTRY = re.compile(r"^\{\s*NULL\s*,\s*0[uU]?\s*\}$")


def _table_elements(path, name):
    """The top-level entries of one of the target implementation's tables."""
    import check_pin_assignment

    if not os.path.isfile(path):
        raise Unreadable("no source at %s to read %s out of" % (path, name))
    with open(path, "r", encoding="utf-8") as handle:
        cleaned = strip_comments_and_strings(handle.read())
    declaration = re.search(r"\b%s\s*\[[^\]]*\]\s*=\s*\{" % name, cleaned)
    if declaration is None:
        raise Unreadable("%s defines no %s table" % (path, name))
    elements, _ = check_pin_assignment.table_entries(cleaned, declaration.end())
    if not elements:
        raise Unreadable("%s: %s lists nothing, or is never closed" % (path, name))
    return elements


def output_lines(path=CONVERTER_TABLE_SOURCE):
    """[{port, pin, drive, compare}] for each output channel, in enumerator order.

    Read out of the output line table with the output check's own reader, so the
    emulation is held to the same reading of each entry the check compares with
    the board's record. `compare` is the timer compare channel's index from zero
    for a timer drive, and None for a plain output.
    """
    import check_pin_assignment

    lines = []
    for index, element in enumerate(_table_elements(path, OUTPUT_LINE_TABLE)):
        line, unreadable = check_pin_assignment.read_line(element)
        if unreadable is not None or "fault" in line:
            raise Unreadable("%s: entry %d of %s: %s"
                             % (path, index, OUTPUT_LINE_TABLE, unreadable or line["fault"]))
        drive = _TIMER_DRIVE.match(line["drive"])
        lines.append({
            "port": line["pin"][1],
            "pin": int(line["pin"][2:]),
            "drive": line["drive"],
            "timer": None if drive is None else "TIM%s" % drive.group(1),
            "compare": None if drive is None else int(drive.group(2)) - 1,
        })
    return lines


def sensor_input_pins(path=CONVERTER_TABLE_SOURCE):
    """{sensor channel index: (port letter, pin number)} for every channel the
    sensor pin table states a pin for, read out of the table itself."""
    pins = {}
    for index, element in enumerate(_table_elements(path, SENSOR_PIN_TABLE)):
        if _NO_PIN_ENTRY.match(element):
            continue
        matched = _PIN_ENTRY.match(element)
        if matched is None:
            raise Unreadable("%s: entry %d of %s is %r, which is neither a port and pin nor "
                             "NULL and 0" % (path, index, SENSOR_PIN_TABLE, element))
        pins[index] = (matched.group(1), int(matched.group(2)))
    return pins
