#!/usr/bin/env python3
"""Hold the converter resolution and settling record to what can be checked
without the target's binary: every channel the target's hardware implementation
reads through the controller's converter has an entry for the pin it is read on,
and the values the record states are ones the selected part supports.

Whether the artefact applies those values is not read from its source here. The
emulation tier observes what it applies and compares that with the record
(emulation/tools/converter_drift.py).
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPOSITORY = os.path.dirname(PROJECT)
sys.path.insert(0, os.path.join(PROJECT, "emulation", "tools"))

import seam_channels  # noqa: E402

RECORD = os.path.join(
    REPOSITORY, "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")
SOURCE = seam_channels.CONVERTER_TABLE_SOURCE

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


def findings(record_path=RECORD, source_path=SOURCE):
    """Every way the record fails the tables of the implementation or the part."""
    with open(record_path, encoding="utf-8") as handle:
        record = json.load(handle)
    pins = seam_channels.sensor_input_pins(source_path)
    found = setting_findings(record["settings"])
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
