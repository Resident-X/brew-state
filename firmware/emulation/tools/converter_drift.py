#!/usr/bin/env python3
"""Hold the converter settings the target artefact applies under emulation to the
converter resolution and settling record.

`observation` gathers, from one converter run on one silicon revision, what the
artefact applied to each channel it reads through the controller's converter,
each channel under the controller pin the firmware's pin table reads it on.
`findings` is the one comparator: it names every way an observation departs from
a record. Neither reads the implementation's source for a setting, so how the
settings are written there is free to change while what is applied still matches.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPOSITORY = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import register_map  # noqa: E402
import run_emulation_check as base  # noqa: E402
import seam_channels  # noqa: E402

RECORD = os.path.join(
    REPOSITORY, "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")

#: How the part's converter instances are named, in its register description and
#: in the machine's table of checked peripherals.
_INSTANCE = re.compile(r"^ADC\d$")

#: The extent of one converter instance's register window.
INSTANCE_WINDOW = 0x100

#: The converter's kernel clock selection taking the peripheral clock, the
#: peripheral clock selection taking the external crystal, and the clock mode
#: that divides that kernel clock rather than the bus clock.
KERNEL_PERIPHERAL_CLOCK = 2
PERIPHERAL_CRYSTAL = 2
ASYNCHRONOUS = 0

#: What revision V and later divide the converter clock by on their own.
FIXED_DIVISION = {"Y": 1, "V": 2}

#: The statements of a record that ask nothing of the implementation, whole: a
#: statement worded any other way is taken to require something.
NO_ORDERING = ("none required: any channel, internal channels included, may precede",)
NOTHING = ("none",)

#: The one form of a required ordering that can be held to an observation: the
#: whole statement names the pin whose conversion has to come first.
_AFTER_PIN = re.compile(r"after (P[A-K]\d+)")

_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(ns|us|ms|s)\b")
_SECONDS = {"ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1.0}

#: What a figure may fall short of a stated time by and still meet it, in
#: seconds: the rounding of the record's own figures.
ROUNDING_S = 1e-9


def modelled_converters():
    """The converter instances the machine models, by name."""
    return sorted(name for name in base.CHECKED_PERIPHERALS.values() if _INSTANCE.match(name))


def log_fields():
    """The figures the converter model logs for each conversion, in its order."""
    path = os.path.join(base.PERIPHERALS, "adc1.py")
    with open(path, encoding="utf-8") as handle:
        found = re.search(r"^LOG_FIELDS = \(([^)]*)\)", handle.read(), re.MULTILINE)
    return re.findall(r'"(\w+)"', found.group(1))


def converters_used(accesses, unanswered_writes, svd_path):
    """(used, unmodelled): the converter instances of the part the artefact
    brought up in a run, and those among them the machine models no converter
    for. A modelled instance is used if the artefact accessed it at all; any
    other if the artefact wrote into its window, which lands on nothing.
    """
    used = set(base.CHECKED_PERIPHERALS[name] for name in accesses
               if _INSTANCE.match(base.CHECKED_PERIPHERALS.get(name, "")))
    unmodelled = set()
    written = [int(address, 16) for address in unanswered_writes]
    for number in range(1, 10):
        name = "ADC%d" % number
        try:
            start = register_map.peripheral_map(svd_path, name)[0]
        except KeyError:
            continue
        if any(start <= address < start + INSTANCE_WINDOW for address in written):
            unmodelled.add(name)
    return sorted(used | unmodelled), sorted(unmodelled)


def _closest_starts_s(runs, index):
    """The shortest time between two conversion starts on one input within any
    one run, or None where no run holds two."""
    shortest = None
    for entries in runs:
        times = [entry["start_us"] for entry in entries if entry["input"] == index]
        for earlier, later in zip(times, times[1:]):
            gap = ((later - earlier) & 0xFFFFFFFF) * 1e-6
            shortest = gap if shortest is None else min(shortest, gap)
    return shortest


def observation(run, pins=None, wired=None):
    """What one converter run saw the artefact apply:

    {"revision", "converters", "unmodelled", "channels": {pin: {"sensor",
    "conversions": every conversion started on the channel, "read": every
    conversion one read of it started, in order, "shortest_start_to_start_s"}},
    "unpinned": [sensor channels the converter reads for which no pin is stated]}
    """
    pins = seam_channels.sensor_input_pins() if pins is None else pins
    wired = seam_channels.converter_inputs() if wired is None else wired
    used, unmodelled = converters_used(run["accesses"], run["unanswered_writes"], run["svd"])
    runs = list(run["conversions"].values())
    channels = {}
    for index in sorted(wired):
        if index not in pins:
            continue
        channels["P%s%d" % pins[index]] = {
            "sensor": index,
            "conversions": [entry for entries in runs for entry in entries
                            if entry["input"] == index],
            "read": run["conversions"].get("read/%d" % index, []),
            "shortest_start_to_start_s": _closest_starts_s(runs, index),
        }
    return {"revision": run["revision"], "converters": used, "unmodelled": unmodelled,
            "channels": channels,
            "unpinned": [index for index in sorted(wired) if index not in pins]}


def _clock_findings(pin, revision, conversion, settings, entry):
    if (conversion["kernel_selection"] != KERNEL_PERIPHERAL_CLOCK
            or conversion["peripheral_selection"] != PERIPHERAL_CRYSTAL
            or conversion["clock_mode"] != ASYNCHRONOUS
            or not conversion["crystal_running"]):
        return ["converter clock: %s is not converted from the running crystal through the "
                "peripheral clock with an asynchronous prescaler, the clock the record covers" % pin]
    found = []
    stated = settings["prescaler_rev_%s" % revision.lower()]
    if conversion["division"] != stated:
        found.append("converter clock: %s is prescaled by %d on revision %s, the record states %d"
                     % (pin, conversion["division"], revision, stated))
    hertz = conversion["clock_hz"]
    source = hertz * conversion["division"] * FIXED_DIVISION[revision]
    if source != settings["converter_clock_source_hz"]:
        found.append("converter clock: %s is converted from a %d Hz source, the record covers %g Hz"
                     % (pin, source, settings["converter_clock_source_hz"]))
    if hertz != entry["converter_clock_nominal_hz"] or hertz > entry["converter_clock_max_hz"]:
        found.append("converter clock: %s is converted at %d Hz on revision %s, the record covers "
                     "%g Hz" % (pin, hertz, revision, entry["converter_clock_nominal_hz"]))
    return found


def _analogue_findings(pin, revision, conversion, settings):
    found = []
    enabled = bool(conversion["booster"])
    if enabled != (settings["io_analog_switch_booster"] == "enabled"):
        found.append("booster: %s is converted with it %s, the record states it is %s"
                     % (pin, "enabled" if enabled else "off", settings["io_analog_switch_booster"]))
    stated = (int(settings["boost_rev_y"]) if revision == "Y"
              else int(str(settings["boost_rev_v"]), 2))
    if conversion["boost"] != stated:
        found.append("boost mode: %s is converted with BOOST %d on revision %s, the record states %d"
                     % (pin, conversion["boost"], revision, stated))
    return found


def _acquisition_findings(pin, conversion, entry):
    cycles = conversion["sample_half_cycles"] / 2.0
    # At the fastest the record allows the clock to be, which is the shortest the
    # configured cycles may come to on the board.
    seconds = cycles / entry["converter_clock_max_hz"]
    if (cycles >= entry["sampling_time_cycles"]
            and seconds >= entry["acquisition_time_min_s"] - ROUNDING_S):
        return []
    return ["acquisition time: %s is sampled for %g cycles, %g s at the fastest clock, and the "
            "record states %g cycles and %g s" % (pin, cycles, seconds,
                                                  entry["sampling_time_cycles"],
                                                  entry["acquisition_time_min_s"])]


def _preparation_findings(pin, channel, entry, channels):
    """Ordering, discarded conversion and wait, against the conversions one read
    of the channel started. `channels` is every observed channel by pin."""
    read = channel["read"]
    own = [place for place, conversion in enumerate(read)
           if conversion["input"] == channel["sensor"]]
    if not own:
        return ["conversion: one read of %s started no conversion on it" % pin]
    used = read[own[-1]]
    found = []
    ordering = entry["conversion_ordering"]
    if ordering not in NO_ORDERING:
        named = _AFTER_PIN.fullmatch(ordering)
        predecessor = channels.get(named.group(1)) if named else None
        if predecessor is None or predecessor["sensor"] == channel["sensor"]:
            found.append("ordering: the record requires one for %s (%s), which names no other "
                         "observed channel to convert first" % (pin, ordering))
        elif not any(conversion["input"] == predecessor["sensor"]
                     for conversion in read[:own[-1]]):
            found.append("ordering: the record requires one for %s (%s), and a read of it does "
                         "not convert that channel first" % (pin, ordering))
    if entry["discarded_conversion"] not in NOTHING and len(own) < 2:
        found.append("discarded conversion: the record requires one for %s (%s), and a read of it "
                     "converts it once" % (pin, entry["discarded_conversion"]))
    wait = entry["wait_before_sampling"]
    if wait not in NOTHING:
        stated = _DURATION.search(wait)
        waited = used["since_selection_us"] * 1e-6
        if stated is None or waited < float(stated.group(1)) * _SECONDS[stated.group(2)] - ROUNDING_S:
            found.append("wait: the record requires one for %s (%s), and a read of it starts "
                         "converting %g s after selecting it" % (pin, wait, waited))
    return found


def _interval_findings(pin, channel, entry):
    shortest = channel["shortest_start_to_start_s"]
    if shortest is None:
        return ["repeat interval: %s was never seen converted twice, so how soon it may be is not "
                "known" % pin]
    if shortest >= entry["repeat_interval_min_s"] - ROUNDING_S:
        return []
    return ["repeat interval: %s may be converted again after %g s, the record assumes at least "
            "%g s" % (pin, shortest, entry["repeat_interval_min_s"])]


def findings(observation, record):
    """Every way what the artefact was observed to apply departs from `record`,
    each as "kind: statement"."""
    settings = record["settings"]
    revision = observation["revision"]
    found = ["converter: the artefact brings up %s, which the machine models no converter for, so "
             "what it applies there is not observed" % name for name in observation["unmodelled"]]
    found += ["record: sensor channel %d is read through the converter and the firmware states no "
              "pin for it" % index for index in observation["unpinned"]]
    if not observation["channels"]:
        found.append("record: no channel was observed")
    for pin, channel in sorted(observation["channels"].items()):
        entry = record["channels"].get(pin)
        if entry is None:
            found.append("record: %s, read as sensor channel %d, has no entry"
                         % (pin, channel["sensor"]))
            continue
        for conversion in channel["conversions"]:
            found += _clock_findings(pin, revision, conversion, settings, entry)
            found += _analogue_findings(pin, revision, conversion, settings)
            found += _acquisition_findings(pin, conversion, entry)
        found += _preparation_findings(pin, channel, entry, observation["channels"])
        found += _interval_findings(pin, channel, entry)
    # One departure seen at every conversion is one finding.
    return list(dict.fromkeys(found))


def load_record(path=RECORD):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)
