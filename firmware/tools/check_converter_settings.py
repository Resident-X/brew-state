#!/usr/bin/env python3
"""Hold the converter resolution and settling record to what can be checked
without the target's binary: every channel the target's hardware implementation
reads through the controller's converter has an entry for the pin it is read on,
the values the record states are ones the selected part supports, and the crystal
frequency the target build and the emulated converter model each declare is the
record's converter clock source frequency.

Whether the artefact applies those values is not read from its source here. The
emulation tier observes what it applies and compares that with the record
(emulation/tools/converter_drift.py).
"""

import configparser
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPOSITORY = os.path.dirname(PROJECT)
sys.path.insert(0, os.path.join(PROJECT, "emulation", "tools"))

import seam_channels  # noqa: E402

RECORD = os.path.join(
    REPOSITORY, "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")
SOURCE = seam_channels.CONVERTER_TABLE_SOURCE
BUILD = os.path.join(PROJECT, "platformio.ini")
MODEL = os.path.join(PROJECT, "emulation", "peripherals", "adc1.py")

#: The build environment of the target artefact.
TARGET_ENVIRONMENT = "env:stm32"

#: The sample times the part's converter offers, in cycles of its clock, by the
#: names the record gives them.
SAMPLE_CYCLES = {
    "ADC_SAMPLETIME_1CYCLE_5": 1.5, "ADC_SAMPLETIME_2CYCLES_5": 2.5,
    "ADC_SAMPLETIME_8CYCLES_5": 8.5, "ADC_SAMPLETIME_16CYCLES_5": 16.5,
    "ADC_SAMPLETIME_32CYCLES_5": 32.5, "ADC_SAMPLETIME_64CYCLES_5": 64.5,
    "ADC_SAMPLETIME_387CYCLES_5": 387.5, "ADC_SAMPLETIME_810CYCLES_5": 810.5,
}

#: The divisions the part's asynchronous converter clock prescaler offers.
PRESCALERS = (1, 2, 4, 6, 8, 10, 12, 16, 32, 64, 128, 256)

RESOLUTION_BITS = (8, 10, 12, 14, 16)

#: The settings the part supports, by the record's key.
SUPPORTED = {
    "resolution_bits_configured": RESOLUTION_BITS,
    "prescaler_rev_y": PRESCALERS,
    "prescaler_rev_v": PRESCALERS,
    "sampling_time_cycles": tuple(SAMPLE_CYCLES.values()),
    "sampling_time_hal_name": tuple(SAMPLE_CYCLES),
    # One bit on revision Y, two on later ones, as the record writes each.
    "boost_rev_y": (0, 1),
    "boost_rev_v": ("00", "01", "10", "11"),
    "io_analog_switch_booster": ("enabled", "disabled"),
}


def setting_findings(settings):
    found = ["setting: %s is %r, which the selected part does not support"
             % (key, settings[key])
             for key, offered in SUPPORTED.items() if settings[key] not in offered]
    named = SAMPLE_CYCLES.get(settings["sampling_time_hal_name"])
    if named != settings["sampling_time_cycles"]:
        found.append("setting: %s is not the sample time of %g cycles the record states"
                     % (settings["sampling_time_hal_name"], settings["sampling_time_cycles"]))
    return found


def entry_findings(pin, entry):
    found = []
    if entry["sampling_time_cycles"] not in SAMPLE_CYCLES.values():
        found.append("entry: %s states a sample time of %g cycles, which the selected part does "
                     "not offer" % (pin, entry["sampling_time_cycles"]))
    longest = max(SAMPLE_CYCLES.values()) / entry["converter_clock_max_hz"]
    if entry["acquisition_time_min_s"] > longest:
        found.append("entry: %s requires an acquisition of %g s, longer than the part's longest "
                     "sample time lasts at the clock stated" % (pin, entry["acquisition_time_min_s"]))
    return found


def _build_value(parser, section, key, seen=()):
    """A build option with its inheritance and ${section.key} references resolved."""
    if (section, key) in seen or not parser.has_section(section):
        return ""
    seen += ((section, key),)
    if parser.has_option(section, key):
        return re.sub(r"\$\{([^}.]+)\.([^}]+)\}",
                      lambda m: _build_value(parser, m.group(1), m.group(2), seen),
                      parser.get(section, key))
    parent = parser.get(section, "extends", fallback=None)
    return "" if parent is None else _build_value(parser, parent.strip(), key, seen)


def build_crystal_hz(path=BUILD):
    """Every crystal frequency the target environment's build flags define."""
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";",))
    with open(path, encoding="utf-8") as handle:
        parser.read_file(handle)
    flags = _build_value(parser, TARGET_ENVIRONMENT, "build_flags")
    return [int(found) for found in re.findall(r"-D\s*HSE_VALUE=(\d+)[uUlL]*(?!\S)", flags)]


def model_crystal_hz(path=MODEL):
    """Every crystal frequency the emulated converter model declares."""
    with open(path, encoding="utf-8") as handle:
        return [int(found) for found in re.findall(r"^HSE_HZ = (\d+)$", handle.read(), re.MULTILINE)]


def crystal_findings(settings, build_path=BUILD, model_path=MODEL):
    stated = settings["converter_clock_source_hz"]
    return ["crystal: %s declares %s Hz, the record's converter clock source is %g Hz"
            % (name, " and ".join(map(str, declared)) or "no single", stated)
            for name, declared in (("the target build", build_crystal_hz(build_path)),
                                   ("the emulated converter model", model_crystal_hz(model_path)))
            if len(declared) != 1 or declared[0] != stated]


def findings(record_path=RECORD, source_path=SOURCE, build_path=BUILD, model_path=MODEL):
    """Every way the record fails the tables of the implementation or the part, or
    the declared crystal frequencies."""
    with open(record_path, encoding="utf-8") as handle:
        record = json.load(handle)
    pins = seam_channels.sensor_input_pins(source_path)
    found = setting_findings(record["settings"])
    found += crystal_findings(record["settings"], build_path, model_path)
    for index in sorted(seam_channels.converter_inputs(source_path)):
        if index not in pins:
            found.append("record: sensor channel %d is read through the converter and states no "
                         "pin" % index)
            continue
        pin = "P%s%d" % pins[index]
        entry = record["channels"].get(pin)
        if entry is None:
            found.append("record: %s, read as sensor channel %d, has no entry" % (pin, index))
        else:
            found += entry_findings(pin, entry)
    return found
