#!/usr/bin/env python3
"""Hold the converter settings the target's hardware implementation configures
to the converter resolution and settling record.

The record states, per controller pin, the converter clock, acquisition time,
repeat interval and any ordering, discarded conversion or wait its resolution and
settling figures rest on, and for the board the booster and boost-mode settings.
Each channel the implementation reads through the controller's converter is
mapped to its pin through the implementation's own tables, and what its source
configures is read as text, since it compiles only for the target.

A source written in a form this does not read is a finding, not a pass. Every
statement in any source of the implementation that names something able to reach
one of these settings has to be one of the recognised statements, in the file and
function recognised for it, no more often than recognised. Anything else is named
as a finding, however it is spelt.
"""

import ast
import collections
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


#: An identifier able to reach a converter setting: the converter and its handle,
#: the analogue booster's controller, the clock controller and what is configured
#: through it, the sample time, the conversion, the interval's stamps and the tick
#: they are taken from.
_REACHING = re.compile(
    r"adc|syscfg|boost|smpr|sampl|periphcl|ckper|clkp|ccipr|adstart|rcc|hse|oscillator|kernel"
    r"|channel_converted|tick|deinit|revid|asm|^instance$|^converter$|^selection$", re.IGNORECASE)

#: An interrupt vector's name, which reaches nothing.
_VECTOR_NAME = re.compile(r"^\w+_(?:IRQ)?Handler$")

#: A number in the address space the part's peripherals occupy.
_PERIPHERAL_ADDRESS = re.compile(r"\b0[xX][45][0-9A-Fa-f]{7}[uUlL]*\b")

#: What a reaching statement is a finding about, by the first of these it names.
_KINDS = (
    ("repeat interval", r"channel_converted|tick"),
    ("boost mode", r"ADC_CR_BOOST|BoostMode"),
    ("booster", r"syscfg|boost"),
    ("acquisition time", r"smpr|sampl|SetChannel"),
    ("conversion", r"ADC\w*_Start(?!Calibration)|ADSTART|StartConversion|PollForConversion"),
    ("converter clock", r"rcc|clk|clock|ckper|oscillator|kernel|hse|ccipr|revid"),
)

#: The recognised statements, by source file and the function (or, outside any,
#: the empty name) they stand in. Each is recognised once for each time it is
#: listed. <n> stands for a whole number, <name> for the rest of an identifier
#: and <inputs> for the converter input table's entries: figures the readings
#: above and below hold to the record.
_RECOGNISED = {
    ("converter_scaling.h", ""): (
        "#define ADC_FULL_SCALE_COUNTS <n>",
    ),
    ("converter_scaling.c", "converter_counts_to_milli"): (
        "if (counts > (uint32_t)ADC_FULL_SCALE_COUNTS)",
        "*value_milli = (int32_t)(((uint64_t)counts * (uint64_t)SENSOR_FULL_SCALE_MILLI) "
        "/ (uint64_t)ADC_FULL_SCALE_COUNTS)",
    ),
    ("hw_stm32_vectors.c", "SysTick_Handler"): (
        "HAL_IncTick()",
    ),
    ("hw_stm32.c", ""): (
        "static const uint32_t sensor_adc_channel[HW_SENSOR_CHANNEL_COUNT] =",
        "<inputs>",
        "#define ADC_CONVERSION_TIMEOUT_MS <n>",
        "#define ADC_CALIBRATION_POLLS <n>",
        "#define ADC_CALIBRATION_SPINS_PER_POLL <n>",
        "#define ADC_REPEAT_INTERVAL_MS <n>",
        "#define ADC_REPEAT_INTERVAL_TICKS (ADC_REPEAT_INTERVAL_MS + <n>)",
        "static ADC_HandleTypeDef adc",
        "static bool channel_converted[HW_SENSOR_CHANNEL_COUNT]",
        "static uint32_t channel_converted_at[HW_SENSOR_CHANNEL_COUNT]",
        "static bool init_converter_clock(void)",
        "static bool calibrate_converter(ADC_HandleTypeDef *converter)",
    ),
    ("hw_stm32.c", "enable_port_clock"): (
        "SET_BIT(RCC->AHB4ENR, bit)",
        "(void)READ_BIT(RCC->AHB4ENR, bit)",
        "const uint32_t bit = RCC_AHB4ENR_GPIOAEN << index",
    ),
    ("hw_stm32.c", "enable_timer_clock"): (
        "__HAL_RCC_TIM1_CLK_ENABLE()",
    ),
    ("hw_stm32.c", "init_converter_clock"): (
        "RCC_OscInitTypeDef oscillator =",
        "RCC_PeriphCLKInitTypeDef kernel =",
        "oscillator.OscillatorType = RCC_OSCILLATORTYPE_HSE",
        "oscillator.HSEState = RCC_HSE_ON",
        "oscillator.PLL.PLLState = RCC_PLL_NONE",
        "if (HAL_RCC_OscConfig(&oscillator) != HAL_OK)",
        "kernel.PeriphClockSelection = RCC_PERIPHCLK_CKPER | RCC_PERIPHCLK_ADC",
        "kernel.CkperClockSelection = RCC_CLKPSOURCE_HSE",
        "kernel.AdcClockSelection = RCC_ADCCLKSOURCE_CLKP",
        "return HAL_RCCEx_PeriphCLKConfig(&kernel) == HAL_OK",
    ),
    ("hw_stm32.c", "calibrate_converter"): (
        "if (HAL_ADC_Stop(converter) != HAL_OK)",
        "LL_ADC_StartCalibration(converter->Instance, LL_ADC_CALIB_OFFSET_LINEARITY, "
        "LL_ADC_SINGLE_ENDED)",
        "for (uint32_t poll = 0; poll < ADC_CALIBRATION_POLLS; poll++)",
        "if (LL_ADC_IsCalibrationOnGoing(converter->Instance) == 0u)",
        "for (volatile uint32_t spin = 0; spin < ADC_CALIBRATION_SPINS_PER_POLL; spin++)",
    ),
    ("hw_stm32.c", "init_analogue_inputs"): (
        "__HAL_RCC_ADC12_CLK_ENABLE()",
        "if (!init_converter_clock())",
        "__HAL_RCC_SYSCFG_CLK_ENABLE()",
        "HAL_SYSCFG_EnableBOOST()",
        "memset(&adc, 0, sizeof adc)",
        "adc.Instance = ADC1",
        "adc.Init.ClockPrescaler = HAL_GetREVID() <= REV_ID_Y ? ADC_CLOCK_ASYNC_DIV<n> "
        ": ADC_CLOCK_ASYNC_DIV<n>",
        "adc.Init.Resolution = ADC_RESOLUTION_16B",
        "adc.Init.ScanConvMode = ADC_SCAN_DISABLE",
        "adc.Init.ContinuousConvMode = DISABLE",
        "adc.Init.DiscontinuousConvMode = DISABLE",
        "adc.Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE",
        "adc.Init.ExternalTrigConv = ADC_SOFTWARE_START",
        "adc.Init.NbrOfConversion = 1",
        "adc.Init.EOCSelection = ADC_EOC_SINGLE_CONV",
        "adc.Init.LowPowerAutoWait = DISABLE",
        "adc.Init.ConversionDataManagement = ADC_CONVERSIONDATA_DR",
        "adc.Init.Overrun = ADC_OVR_DATA_OVERWRITTEN",
        "adc.Init.LeftBitShift = ADC_LEFTBITSHIFT_NONE",
        "adc.Init.OversamplingMode = DISABLE",
        "if (HAL_ADC_Init(&adc) != HAL_OK)",
        "return calibrate_converter(&adc)",
    ),
    ("hw_stm32.c", "timer_handle"): (
        "if (output_timer[i].Instance == timer)",
        "handle->Instance = timer",
    ),
    ("hw_stm32.c", "hw_stm32_init"): (
        "if (HAL_Init() != HAL_OK)",
    ),
    ("hw_stm32.c", "hw_sensor_read"): (
        "ADC_ChannelConfTypeDef selection =",
        "if (sensor_adc_channel[channel] == SENSOR_INPUT_NONE)",
        "if (channel_converted[channel] && HAL_GetTick() - channel_converted_at[channel] "
        "< ADC_REPEAT_INTERVAL_TICKS)",
        "selection.Channel = sensor_adc_channel[channel]",
        "selection.Rank = ADC_REGULAR_RANK_1",
        "selection.SamplingTime = ADC_SAMPLETIME_<name>",
        "selection.SingleDiff = ADC_SINGLE_ENDED",
        "selection.OffsetNumber = ADC_OFFSET_NONE",
        "if (HAL_ADC_ConfigChannel(&adc, &selection) != HAL_OK)",
        "if (HAL_ADC_Start(&adc) != HAL_OK)",
        "channel_converted[channel] = true",
        "channel_converted_at[channel] = HAL_GetTick()",
        "if (HAL_ADC_PollForConversion(&adc, ADC_CONVERSION_TIMEOUT_MS) != HAL_OK)",
        "(void)HAL_ADC_Stop(&adc)",
        "const uint32_t counts = HAL_ADC_GetValue(&adc)",
        "(void)HAL_ADC_Stop(&adc)",
    ),
    ("hw_stm32.c", "hw_monotonic_millis"): (
        "return HAL_GetTick()",
    ),
}

_SLOTS = {
    "<n>": r"\d+[uUlL]*",
    "<name>": r"\w+",
    "<inputs>": r"(?:(?:ADC_CHANNEL_\d+|SENSOR_INPUT_NONE) ?,? ?)+",
}


def _recognised_form(statement):
    return "".join(_SLOTS.get(part, re.escape(part))
                   for part in re.split("(%s)" % "|".join(_SLOTS), statement))


def statements(source):
    """(function, statement) for every statement and preprocessor line of a source
    already stripped of comments and literals; the function is empty outside any."""
    source = re.sub(r"\\\r?\n", " ", source)
    found = []

    def directive(match):
        found.append(("", " ".join(match.group(0).split())))
        return ""

    code = re.sub(r"(?m)^[ \t]*#.*$", directive, source)
    function, depth, nested, pending = "", 0, 0, ""
    for part in re.split(r"([;{}()])", code):
        if part in ("(", ")"):
            nested += 1 if part == "(" else -1
        # A semicolon inside brackets separates a loop's clauses, not statements.
        if part not in (";", "{", "}") or (part == ";" and nested > 0):
            pending += part
            continue
        statement = " ".join(pending.split())
        if statement:
            found.append((function, statement))
        if part == "{":
            header = re.search(r"(\w+)\s*\([^=]*\)$", statement)
            if depth == 0 and header:
                function = header.group(1)
            depth += 1
        elif part == "}":
            depth -= 1
            if depth <= 0:
                function, depth = "", 0
        nested, pending = 0, ""
    if pending.strip():
        found.append((function, " ".join(pending.split())))
    return found


def reaching(statement):
    return bool(_PERIPHERAL_ADDRESS.search(statement) or "##" in statement) or any(
        _REACHING.search(word) and not _VECTOR_NAME.match(word)
        for word in re.findall(r"\b[A-Za-z_]\w*", statement))


def kind_of(statement):
    for kind, pattern in _KINDS:
        if re.search(pattern, statement, re.IGNORECASE):
            return kind
    return "converter setting"


def reach_findings(directory):
    """Every statement in the implementation's sources that can reach a converter
    setting and is not a recognised one at its recognised site."""
    found = []
    for name in sorted(os.listdir(directory)):
        if name.startswith("."):
            continue
        if not name.endswith((".c", ".h")):
            found.append("converter setting: %s is a source in a form this does not read" % name)
            continue
        with open(os.path.join(directory, name), encoding="utf-8") as handle:
            source = strip_comments_and_strings(handle.read())
        used = collections.Counter()
        for function, statement in statements(source):
            if not reaching(statement):
                continue
            allowed = _RECOGNISED.get((name, function), ())
            for form in allowed:
                if (re.fullmatch(_recognised_form(form), statement)
                        and used[function, form] < allowed.count(form)):
                    used[function, form] += 1
                    break
            else:
                found.append("%s: %s, in %s: \"%s\" can reach the setting and is not a recognised "
                             "statement there" % (kind_of(statement), name,
                                                  function or "file scope", statement))
    return found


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
        and "__HAL_RCC_SYSCFG_CLK_ENABLE()" in called[:enable])
    if enabled != (settings["io_analog_switch_booster"] == "enabled"):
        found.append("booster: the record states it is %s, and the configuration %s it"
                     % (settings["io_analog_switch_booster"],
                        "enables" if enabled else "does not enable"))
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


#: The statements of a record that ask nothing of the implementation, whole: a
#: statement worded any other way is taken to require something.
NO_ORDERING = ("none required: any channel, internal channels included, may precede",)
NOTHING = ("none",)


def preparation_findings(entries):
    """The implementation performs one conversion for a read, in no particular
    order, discarding none and waiting for nothing; a record requiring otherwise
    requires something it does not do."""
    found = []
    for pin, entry in entries:
        for what, key, absent in (("ordering", "conversion_ordering", NO_ORDERING),
                                  ("discarded conversion", "discarded_conversion", NOTHING),
                                  ("wait", "wait_before_sampling", NOTHING)):
            if entry[key] not in absent:
                found.append("%s: the record requires one for %s (%s), and the implementation "
                             "performs none" % (what, pin, entry[key]))
    return found


def interval_findings(source, entries):
    body = body_of(source, "hw_sensor_read")
    guard = re.search(
        r"if\s*\(\s*channel_converted\[channel\]\s*&&\s*HAL_GetTick\(\)\s*-\s*"
        r"channel_converted_at\[channel\]\s*<\s*(\w+)\s*\)\s*\{\s*return\s+reading\s*;\s*\}", body)
    # The stamps stand between a start that succeeded and the wait for its
    # result, so that a conversion that fails still holds the interval.
    stamped = re.search(
        r"if\s*\(\s*HAL_ADC_Start\(&adc\)\s*!=\s*HAL_OK\s*\)\s*\{\s*return\s+reading\s*;\s*\}\s*"
        r"channel_converted\[channel\]\s*=\s*true\s*;\s*"
        r"channel_converted_at\[channel\]\s*=\s*HAL_GetTick\(\)\s*;\s*"
        r"if\s*\(\s*HAL_ADC_PollForConversion\(", body)
    if guard is None or stamped is None or guard.start() > stamped.start():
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


def repetition_findings(source):
    """One read is one conversion: nothing in it goes round again."""
    if re.search(r"\b(?:for|while|do|goto)\b", body_of(source, "hw_sensor_read")):
        return ["conversion: a read can go round again, and convert more than once"]
    return []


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
            + interval_findings(source, entries)
            + repetition_findings(source)
            + reach_findings(os.path.dirname(source_path)))


def main():
    found = findings()
    for finding in found:
        print(finding)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
