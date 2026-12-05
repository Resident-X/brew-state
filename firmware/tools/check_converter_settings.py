#!/usr/bin/env python3
"""Hold the converter settings the target's hardware implementation configures
to the converter resolution and settling record.

The record states, per controller pin, the converter clock, acquisition time,
repeat interval and any ordering, discarded conversion or wait its resolution and
settling figures rest on, and for the board the booster and boost-mode settings.
Each channel the implementation reads through the controller's converter is
mapped to its pin through the implementation's own tables, and what its source
configures is read as text, since it compiles only for the target.

A source written in a form this does not read is a finding, not a pass.
"""

import ast
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPOSITORY = os.path.dirname(PROJECT)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PROJECT, "emulation", "tools"))

import build_environments  # noqa: E402
import seam_channels  # noqa: E402
from vendor_symbols import strip_comments_and_strings  # noqa: E402

RECORD = os.path.join(
    REPOSITORY, "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")
SOURCE = seam_channels.CONVERTER_TABLE_SOURCE
TARGET_ENVIRONMENT = "stm32"

#: What the vendor library takes the external oscillator to run at when the
#: build does not say.
VENDOR_HSE_HZ = 25000000

#: The sample times the part's converter offers, in cycles of its clock.
SAMPLE_CYCLES = {
    "ADC_SAMPLETIME_1CYCLE_5": 1.5, "ADC_SAMPLETIME_2CYCLES_5": 2.5,
    "ADC_SAMPLETIME_8CYCLES_5": 8.5, "ADC_SAMPLETIME_16CYCLES_5": 16.5,
    "ADC_SAMPLETIME_32CYCLES_5": 32.5, "ADC_SAMPLETIME_64CYCLES_5": 64.5,
    "ADC_SAMPLETIME_387CYCLES_5": 387.5, "ADC_SAMPLETIME_810CYCLES_5": 810.5,
}

_ASYNC_PRESCALER = r"ADC_CLOCK_ASYNC_DIV(\d+)"
_BY_REVISION = re.compile(
    r"^HAL_GetREVID\(\)\s*<=\s*REV_ID_Y\s*\?\s*%s\s*:\s*%s$"
    % (_ASYNC_PRESCALER, _ASYNC_PRESCALER))


def assigned(source, field):
    """What the source assigns `field`, when it assigns it exactly once."""
    values = re.findall(r"\b%s\s*=(?!=)\s*([^;]+);" % re.escape(field), source)
    return " ".join(values[0].split()) if len(values) == 1 else None


def body_of(source, function):
    found = re.search(r"\b%s\s*\([^;{)]*\)\s*\{(.*?)\n\}" % function, source, re.DOTALL)
    return found.group(1) if found else ""


def defined(source, name, seen=()):
    """The whole number a macro of the source comes to, from numbers, earlier
    macros and addition, or None."""
    found = re.search(r"^[ \t]*#[ \t]*define[ \t]+%s[ \t]+(.+?)[ \t]*$" % name, source,
                      re.MULTILINE)
    if found is None or name in seen:
        return None

    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            return defined(source, node.id, seen + (name,))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = value(node.left), value(node.right)
            return None if left is None or right is None else left + right
        return None

    try:
        return value(ast.parse(re.sub(r"\b(\d+)[uUlL]+\b", r"\1", found.group(1)),
                               mode="eval").body)
    except SyntaxError:
        return None


def hse_hz(build_flags):
    values = re.findall(r"-D\s*HSE_VALUE=(\d+)[uUlL]*(?=\s|$)", build_flags)
    return int(values[-1]) if values else VENDOR_HSE_HZ


def configured_clock(source, build_flags):
    """(source frequency in hertz, {revision: prescaler division}) as the
    implementation's configuration yields it; either is None where the source
    does not configure it in a form read here.
    """
    bring_up = body_of(source, "init_converter_clock")
    called = body_of(source, "init_analogue_inputs")
    selected = (
        assigned(bring_up, "oscillator.HSEState") == "RCC_HSE_ON"
        and assigned(bring_up, "kernel.CkperClockSelection") == "RCC_CLKPSOURCE_HSE"
        and assigned(bring_up, "kernel.AdcClockSelection") == "RCC_ADCCLKSOURCE_CLKP"
        and assigned(bring_up, "kernel.PeriphClockSelection")
        == "RCC_PERIPHCLK_CKPER | RCC_PERIPHCLK_ADC"
        and "HAL_RCC_OscConfig(&oscillator)" in bring_up
        and "HAL_RCCEx_PeriphCLKConfig(&kernel)" in bring_up
        and "init_converter_clock()" in called)
    prescaler = assigned(source, "adc.Init.ClockPrescaler") or ""
    by_revision = _BY_REVISION.match(prescaler)
    fixed = re.match(r"^%s$" % _ASYNC_PRESCALER, prescaler)
    if by_revision:
        divisions = {"Y": int(by_revision.group(1)), "V": int(by_revision.group(2))}
    elif fixed:
        divisions = {"Y": int(fixed.group(1)), "V": int(fixed.group(1))}
    else:
        divisions = None
    return (hse_hz(build_flags) if selected else None), divisions


def converter_hz(source_hz, divisions, revision):
    # Revision V and later divide by two once more by themselves.
    return source_hz / divisions[revision] / (2 if revision == "V" else 1)


def vendor_boost(source_hz, divisions, revision):
    """The BOOST setting the vendor library chooses for the configured clock."""
    hertz = converter_hz(source_hz, divisions, revision)
    if revision == "Y":
        return 1 if hertz > 20000000 else 0
    return 0 if hertz <= 6250000 else 1 if hertz <= 12500000 else 2 if hertz <= 25000000 else 3


def clock_findings(record, source, build_flags, entries):
    settings = record["settings"]
    source_hz, divisions = configured_clock(source, build_flags)
    if source_hz is None or divisions is None:
        return ["converter clock: the configuration is not one the record covers (the crystal "
                "through the peripheral clock, with an asynchronous prescaler)"]
    found = []
    if source_hz != settings["converter_clock_source_hz"]:
        found.append("converter clock: the source is declared as %d Hz, the record covers %d Hz"
                     % (source_hz, settings["converter_clock_source_hz"]))
    for revision in ("Y", "V"):
        stated = settings["prescaler_rev_%s" % revision.lower()]
        if divisions[revision] != stated:
            found.append("converter clock: revision %s is divided by %d, the record states %d"
                         % (revision, divisions[revision], stated))
        hertz = converter_hz(source_hz, divisions, revision)
        for pin, entry in entries:
            if hertz != entry["converter_clock_nominal_hz"] or hertz > entry["converter_clock_max_hz"]:
                found.append("converter clock: %s is converted at %g Hz on revision %s, the record "
                             "covers %g Hz" % (pin, hertz, revision,
                                               entry["converter_clock_nominal_hz"]))
    return found


def boost_findings(record, source, build_flags):
    settings = record["settings"]
    found = []
    called = body_of(source, "init_analogue_inputs")
    enable = called.find("HAL_SYSCFG_EnableBOOST()")
    enabled = (
        enable >= 0 and enable < called.find("HAL_ADC_Init(&adc)")
        and "__HAL_RCC_SYSCFG_CLK_ENABLE()" in called[:enable]
        and "HAL_SYSCFG_DisableBOOST" not in source)
    if enabled != (settings["io_analog_switch_booster"] == "enabled"):
        found.append("booster: the record states it is %s, and the configuration %s it"
                     % (settings["io_analog_switch_booster"],
                        "enables" if enabled else "does not enable"))
    if re.search(r"\bADC_CR_BOOST\w*|\bADC_ConfigureBoostMode\b", source):
        found.append("boost mode: the implementation sets it itself rather than leaving the vendor "
                     "library to take it from the clock, which is not read here")
    source_hz, divisions = configured_clock(source, build_flags)
    if source_hz is not None and divisions is not None:
        for revision, stated in (("Y", int(settings["boost_rev_y"])),
                                 ("V", int(str(settings["boost_rev_v"]), 2))):
            chosen = vendor_boost(source_hz, divisions, revision)
            if chosen != stated:
                found.append("boost mode: revision %s is set to %d, the record states %d"
                             % (revision, chosen, stated))
    return found


def acquisition_findings(source, entries):
    name = assigned(source, "selection.SamplingTime")
    if name not in SAMPLE_CYCLES:
        return ["acquisition time: the sample time is not configured as one the part offers"]
    cycles = SAMPLE_CYCLES[name]
    return [
        "acquisition time: %s is sampled for %g cycles, shorter than the %g the record states"
        % (pin, cycles, entry["sampling_time_cycles"])
        for pin, entry in entries
        if cycles < entry["sampling_time_cycles"]
        or cycles / entry["converter_clock_max_hz"] < entry["acquisition_time_min_s"] - 1e-9]


def preparation_findings(entries):
    """The implementation performs one conversion for a read, in no particular
    order, discarding none and waiting for nothing; a record requiring otherwise
    requires something it does not do."""
    found = []
    for pin, entry in entries:
        for what, key, absent in (("ordering", "conversion_ordering", "none required"),
                                  ("discarded conversion", "discarded_conversion", "none"),
                                  ("wait", "wait_before_sampling", "none")):
            if not str(entry[key]).startswith(absent):
                found.append("%s: the record requires one for %s (%s), and the implementation "
                             "performs none" % (what, pin, entry[key]))
    return found


def interval_findings(source, entries):
    body = body_of(source, "hw_sensor_read")
    guard = re.search(
        r"if\s*\(\s*channel_converted\[channel\]\s*&&\s*HAL_GetTick\(\)\s*-\s*"
        r"channel_converted_at\[channel\]\s*<\s*(\w+)\s*\)\s*\{\s*return\s+reading\s*;\s*\}", body)
    start = body.find("HAL_ADC_Start(&adc)")
    stamped = [body.find(text) for text in
               ("channel_converted[channel] = true;",
                "channel_converted_at[channel] = HAL_GetTick();")]
    writes = len(re.findall(r"\bchannel_converted(?:_at)?\s*\[[^\]]*\]\s*=(?!=)", source))
    if (guard is None or not 0 <= guard.start() < start or min(stamped) < start or writes != 2
            or re.search(r"memset\s*\(\s*&?\s*channel_converted", source)):
        return ["repeat interval: nothing read here keeps a channel from being sampled again "
                "sooner than the record assumes"]
    ticks = defined(source, guard.group(1))
    if ticks is None:
        return ["repeat interval: %s is not a figure read here" % guard.group(1)]
    # Two starts this many ticks apart may be nearly one tick closer than that.
    guaranteed = (ticks - 1) / 1000.0
    return [
        "repeat interval: %s may be sampled again after %g s, the record assumes at least %g s"
        % (pin, guaranteed, entry["repeat_interval_min_s"])
        for pin, entry in entries if guaranteed < entry["repeat_interval_min_s"]]


def findings(record_path=RECORD, source_path=SOURCE, project=PROJECT):
    """Every way the implementation's settings depart from the record."""
    with open(record_path, encoding="utf-8") as handle:
        record = json.load(handle)
    with open(source_path, encoding="utf-8") as handle:
        source = strip_comments_and_strings(handle.read())
    (environment,) = [e for e in build_environments.load(project) if e.name == TARGET_ENVIRONMENT]
    build_flags = environment.get("build_flags")

    pins = seam_channels.sensor_input_pins(source_path)
    found = []
    entries = []
    for index in sorted(seam_channels.converter_inputs(source_path)):
        if index not in pins:
            found.append("record: sensor channel %d is read through the converter and states no "
                         "pin" % index)
            continue
        pin = "P%s%d" % pins[index]
        if pin not in record["channels"]:
            found.append("record: %s, read as sensor channel %d, has no entry" % (pin, index))
            continue
        entries.append((pin, record["channels"][pin]))

    return (found
            + clock_findings(record, source, build_flags, entries)
            + boost_findings(record, source, build_flags)
            + acquisition_findings(source, entries)
            + preparation_findings(entries)
            + interval_findings(source, entries))


def main():
    found = findings()
    for finding in found:
        print(finding)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
