#!/usr/bin/env python3
"""Generate the converter resolution and settling record of the main board, and check it.

For every channel the board's records wire to the controller's own converter this
states the noise-limited effective resolution the converter maker's datasheet
supports, shows the settling error left in a conversion result, and names the
acquisition settings that verdict requires. Two files are written side by side:
a record a builder reads, and a machine-readable file other tools pin.

Which channels there are is read from the board's pin allocation record and the
controller's converter-input map; component values from the parts table that
writes the sheets, and tolerances and acquisition settings from the front-end
constants module. The datasheet noise figures are the cited constants below.

Exit status: 0 when every channel passes (and, with --check, the committed files
equal what the inputs regenerate); 1 when a channel fails, a finding is raised,
the records disagree about the channels or the committed files differ; 2 when an
input cannot be read.

Usage: converter_resolution.py [--root <repository>] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_pin_assignment import RecordForm, load_yaml, strict_yaml  # noqa: E402
from check_sensor_assignment import read_map  # noqa: E402
from check_support_status import Uninspectable, read_input  # noqa: E402

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BOARD = "hardware/sunbeam-em7000/main-board"
ALLOCATION = BOARD + "/pin-allocation.yaml"
INPUT_MAP = BOARD + "/controller-input-map.yaml"
PARTS_TABLE = BOARD + "/circuit-proof/C_gen_sheets.py"
CONSTANTS = BOARD + "/circuit-proof/C_front_end_constants.py"
GENERATOR = "firmware/tools/converter_resolution.py"
RECORD = "docs/sunbeam-em7000/converter-resolution-and-settling.md"
DATA = "docs/sunbeam-em7000/converter-resolution-and-settling.json"

#: Every project file the figures are computed from, with what it supplies.
PINNED = (
    (ALLOCATION, "Which channel is wired to which controller pin"),
    (INPUT_MAP, "Which controller pins reach the converter"),
    (PARTS_TABLE, "Front-end component values"),
    (CONSTANTS, "Component tolerances, sampling capacitor, supply and acquisition settings"),
    (GENERATOR, "Datasheet noise figures, allowances and arithmetic"),
)

DOCUMENT = (
    "STMicroelectronics DS12110 Rev 11 (January 2026), STM32H742xI/G STM32H743xI/G datasheet, "
    "https://www.st.com/resource/en/datasheet/stm32h743vi.pdf"
)

INPUT_MODE = "single-ended"
#: The voltage the datasheet's noise figures are specified at, supply and reference alike.
VREF = 3.3
#: Rev Y: the converter's BOOST bit is clear up to this converter clock (Table 77).
REVY_BOOST_0_MAX_HZ = 20e6
REVY_MAX_HZ = 36e6

#: Every signal-to-noise ratio the datasheet publishes for the 16-bit converter, all of
#: them typical. `boost` is None where the table gives one figure with no choice of it.
NOISE_FIGURES = (
    dict(revision="Y", table="Table 78 (ADC accuracy, rev Y)", mode="single-ended", boost=1, snr_db=72.0),
    dict(revision="Y", table="Table 78 (ADC accuracy, rev Y)", mode="single-ended", boost=0, snr_db=74.0),
    dict(revision="Y", table="Table 78 (ADC accuracy, rev Y)", mode="differential", boost=1, snr_db=82.0),
    dict(revision="Y", table="Table 78 (ADC accuracy, rev Y)", mode="differential", boost=0, snr_db=83.0),
    dict(revision="V", table="Table 176 (ADC accuracy, rev V)", mode="single-ended", boost=None, snr_db=77.0),
    dict(revision="V", table="Table 176 (ADC accuracy, rev V)", mode="differential", boost=None, snr_db=81.0),
)
REVISIONS = ("Y", "V")

#: Capacitance the analysis allows on the header side of each front end (leads, sensor
#: and the clamps there). No record states a sensor's or a lead's capacitance.
HEADER_CAP_ALLOWANCE_F = 1e-9

#: DS12110 Table 175 (rev V), 16 bit, 47 ohm source, slow channels: the shortest sampling
#: time the maker gives for the sampling capacitor itself to settle.
TABLE_175_MIN_S = 172e-9


class Problem(Exception):
    """The records disagree about the channels, so no figure can be stated for them."""


def load_module(root: str, relative: str, name: str):
    path = os.path.join(root, relative)
    if not os.path.isfile(path):
        raise Uninspectable(f"no file at {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def sha256(root: str, relative: str) -> str:
    with open(os.path.join(root, relative), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def read_allocation(path: str) -> list[dict]:
    """The allocation record's entries that name a controller pin."""
    yaml = load_yaml()
    text = read_input(path, "pin allocation record")
    try:
        document = strict_yaml(yaml, text)
    except (RecordForm, yaml.YAMLError) as refused:
        raise Uninspectable(f"record {path}: {refused}") from refused
    if not isinstance(document, dict) or not isinstance(document.get("channels"), list):
        raise Uninspectable(f"record {path}: it has no 'channels' list")
    entries = []
    for index, entry in enumerate(document["channels"], start=1):
        if not isinstance(entry, dict):
            raise Uninspectable(f"record {path}: entry {index} is not a mapping of keys")
        if entry.get("controller_pin") is None:
            continue
        for key in ("channel", "net", "controller_pin"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise Uninspectable(f"record {path}: entry {index} has no usable '{key}'")
        entries.append(entry)
    return entries


def wired_channels(entries: list[dict], inputs: dict[str, list[str]], cells: list[dict]) -> list[dict]:
    """The channels wired to the converter, each joined to its front end.

    A wired channel with no front end, and a front end whose channel is no longer
    wired to the converter, are both refused.
    """
    by_pin: dict[str, str] = {}
    for converter_input, pins in inputs.items():
        for pin in pins:
            by_pin[pin] = converter_input
    front = {cell["net"]: cell for cell in cells}
    problems: list[str] = []
    wired: list[dict] = []
    seen_pins: set[str] = set()
    seen_nets: set[str] = set()
    for entry in entries:
        pin, net = entry["controller_pin"], entry["net"]
        if pin not in by_pin:
            continue
        if pin in seen_pins or net in seen_nets:
            problems.append(f"channel {entry['channel']}: pin {pin} or net {net} is listed twice")
            continue
        seen_pins.add(pin)
        seen_nets.add(net)
        if net not in front:
            problems.append(
                f"channel {entry['channel']} (net {net}) is wired to the converter on {pin} "
                "and the analysis has no entry for it"
            )
            continue
        wired.append(dict(channel=entry["channel"], net=net, pin=pin, converter_input=by_pin[pin], cell=front[net]))
    for net in front:
        if net not in seen_nets:
            problems.append(f"the analysis has an entry for net {net}, which is no longer wired to the converter")
    if not wired and not problems:
        problems.append("no channel is wired to the converter, so there is nothing to establish")
    if problems:
        raise Problem("\n".join(problems))
    return sorted(wired, key=lambda item: (item["pin"][1], int(item["pin"][2:])))


def applicable_figures(fadc_max_hz: float, mode: str, figures=NOISE_FIGURES) -> tuple[list[dict], list[str]]:
    """The published figures that apply under the settings, and the revisions none applies to."""
    chosen, missing = [], []
    for revision in REVISIONS:
        found = []
        for figure in figures:
            if figure["revision"] != revision or figure["mode"] != mode:
                continue
            if revision == "Y":
                if fadc_max_hz > REVY_MAX_HZ:
                    continue
                if figure["boost"] != (0 if fadc_max_hz <= REVY_BOOST_0_MAX_HZ else 1):
                    continue
            found.append(figure)
        if found:
            chosen.extend(found)
        else:
            missing.append(revision)
    return chosen, missing


def resolution(figures: list[dict], vref: float = VREF) -> dict:
    """The coarsest noise-limited resolution among the figures: RMS noise, bits and step.

    A signal-to-noise ratio is taken against a full-scale sine, whose RMS value on a
    single-ended input is VREF / (2 sqrt 2). One step is the RMS noise, and the
    effective resolution is the number of such steps in the full scale, in bits.
    """
    coarsest = min(figures, key=lambda figure: figure["snr_db"])
    noise = vref / (2 * math.sqrt(2)) / 10 ** (coarsest["snr_db"] / 20)
    return dict(figure=coarsest, noise_v_rms=noise, step_v=noise, bits=math.log2(vref / noise))


def source_resistances(cell: dict, r_hi: float) -> tuple[float, float]:
    """The highest resistance to ground seen from the filter node and from the header node, sensor open."""
    if cell["kind"] == "thermistor":
        return (cell["top"] + cell["series"]) * r_hi, cell["top"] * r_hi
    return (cell["bottom"] + cell["series"]) * r_hi, (cell["top"] + cell["bottom"]) * r_hi


def settling(r_filter: float, r_header: float, c_min: float, c_max: float, cadc: float, vdda: float,
             window_s: float, repeat_s: float, header_cap: float = HEADER_CAP_ALLOWANCE_F) -> dict:
    """The two parts of the worst settling error left in a conversion result, in volts.

    (a) The charge shared with the sampling capacitor at the start of the window,
    from a capacitor left at the opposite end of the supply, decayed to the end of
    the window; its worst over the filter capacitance range.
    (b) What earlier samples of the same pin leave: each shared at most the same
    charge, one repeat interval apart. Bounded by the largest charge (least
    capacitance) with the slowest decay (most capacitance).

    The time constant is the sum of each capacitance times the resistance it sees,
    which no mode of the passive network exceeds.
    """
    def kick(c):
        return vdda * cadc / (c + cadc)

    def tau(c):
        return r_filter * (c + cadc) + r_header * header_cap

    def left(c):
        return kick(c) * math.exp(-window_s / tau(c))

    candidates = [c_min, c_max]
    # With x = r_filter (C + CADC) and h = r_header header_cap, left(C) is stationary
    # where (x + h)^2 = window x.
    h = r_header * header_cap
    discriminant = (2 * h - window_s) ** 2 - 4 * h * h
    if discriminant >= 0:
        for sign in (-1, 1):
            x = ((window_s - 2 * h) + sign * math.sqrt(discriminant)) / 2
            c = x / r_filter - cadc
            if c_min < c < c_max:
                candidates.append(c)
    worst_c = max(candidates, key=left)
    q = math.exp(-repeat_s / tau(c_max))
    window_part = left(worst_c)
    history_part = kick(c_min) * q / (1 - q)
    return dict(
        kick_max_v=kick(c_min), worst_c_f=worst_c, kick_at_worst_c_v=kick(worst_c), tau_at_worst_c_s=tau(worst_c),
        tau_max_s=tau(c_max), window_error_v=window_part, history_error_v=history_part,
        total_error_v=window_part + history_part,
    )


def largest_cadc(passes, low: float, high: float = 1e-9) -> float:
    """The largest sampling capacitance, up to `high`, at which `passes(cadc)` still holds."""
    if not passes(low):
        return 0.0
    if passes(high):
        return high
    for _ in range(80):
        middle = (low + high) / 2
        low, high = (middle, high) if passes(middle) else (low, middle)
    return low


def analyse(wired: list[dict], constants, figures=NOISE_FIGURES, mode: str = INPUT_MODE) -> tuple[list[dict], list[str], dict | None]:
    """Each channel's figures and verdict, the findings raised, and the stated resolution."""
    k = constants
    chosen, missing = applicable_figures(k.FADC_MAX, mode, figures)
    findings = [
        f"No published noise figure applies to silicon revision {revision} with a {mode} input and a converter "
        f"clock of up to {k.FADC_MAX / 1e6:g} MHz; no figure is assumed, so no channel has a resolution."
        for revision in missing
    ]
    stated = None if missing else resolution(chosen)
    window = k.TS_CYC / k.FADC_MAX
    channels = []
    for item in wired:
        cell = item["cell"]
        r_filter, r_header = source_resistances(cell, k.R_HI)
        c_min, c_max = cell["cap"] * k.C_LO, cell["cap"] * k.C_HI

        def error(cadc, r_filter=r_filter, r_header=r_header, c_min=c_min, c_max=c_max):
            return settling(r_filter, r_header, c_min, c_max, cadc, k.VDDA_MAX, window, k.REPEAT_MIN_S)

        figures_of = error(k.CADC)
        result = dict(item, r_filter_ohm=r_filter, r_header_ohm=r_header, c_min_f=c_min, c_max_f=c_max,
                      settling=figures_of, verdict="fail", margin_v=None, cadc_limit_f=None)
        if stated is not None:
            step = stated["step_v"]
            result["margin_v"] = step - figures_of["total_error_v"]
            result["verdict"] = "pass" if figures_of["total_error_v"] < step else "fail"
            result["cadc_limit_f"] = largest_cadc(lambda cadc: error(cadc)["total_error_v"] < step, k.CADC)
            if result["verdict"] == "fail":
                findings.append(
                    f"Channel {item['channel']} ({item['pin']}, net {item['net']}) fails: settling error "
                    f"{figures_of['total_error_v'] * 1e6:.1f} uV is not below one step of {step * 1e6:.1f} uV. "
                    "A channel no setting can pass needs a requirement in the project graph for its remedy, "
                    "such as reading it through a dedicated converter."
                )
        channels.append(result)
    return channels, findings, stated


def settings(constants) -> dict:
    """The acquisition settings every verdict depends on."""
    k = constants
    return dict(
        input_mode=INPUT_MODE,
        resolution_bits_configured=k.NBITS,
        oversampling="none",
        averaging="none",
        converter_clock_nominal_hz=k.FADC,
        converter_clock_max_hz=k.FADC_MAX,
        sampling_time_cycles=k.TS_CYC,
        acquisition_time_min_s=k.TS_CYC / k.FADC_MAX,
        conversion_time_nominal_s=(k.TS_CYC + 0.5 + k.NBITS / 2) / k.FADC,
        repeat_interval_min_s=k.REPEAT_MIN_S,
        conversion_ordering="none required: any channel, internal channels included, may precede",
        discarded_conversion="none",
        wait_before_sampling="none",
        boost_rev_y=0,
        boost_rev_v="00",
        io_analog_switch_booster="enabled",
        voltage_reference_buffer="off (high impedance); the reference pin is driven by the analogue supply",
        internal_calibration="run before first use",
    )


def data(root: str, channels: list[dict], findings: list[str], stated: dict | None, constants) -> dict:
    """The machine-readable file's content, keyed by controller pin."""
    chosen = settings(constants)
    by_pin = {}
    for item in channels:
        s = item["settling"]
        by_pin[item["pin"]] = dict(
            channel=item["channel"], net=item["net"], converter_input=item["converter_input"],
            converter_clock_nominal_hz=chosen["converter_clock_nominal_hz"],
            converter_clock_max_hz=chosen["converter_clock_max_hz"],
            sampling_time_cycles=chosen["sampling_time_cycles"],
            acquisition_time_min_s=rounded(chosen["acquisition_time_min_s"]),
            repeat_interval_min_s=chosen["repeat_interval_min_s"],
            conversion_ordering=chosen["conversion_ordering"],
            discarded_conversion=chosen["discarded_conversion"],
            wait_before_sampling=chosen["wait_before_sampling"],
            effective_resolution_bits=None if stated is None else rounded(stated["bits"]),
            step_v=None if stated is None else rounded(stated["step_v"]),
            settling_window_error_v=rounded(s["window_error_v"]),
            settling_history_error_v=rounded(s["history_error_v"]),
            settling_total_error_v=rounded(s["total_error_v"]),
            margin_v=None if item["margin_v"] is None else rounded(item["margin_v"]),
            verdict=item["verdict"],
        )
    return dict(
        generated_by=GENERATOR,
        record=RECORD,
        key="controller pin",
        inputs={path: sha256(root, path) for path, _ in PINNED},
        settings={name: rounded(value) if isinstance(value, float) else value for name, value in chosen.items()},
        channels=by_pin,
        findings=findings,
    )


def rounded(value: float) -> float:
    """Six significant figures, so the file does not carry the last bits of the arithmetic."""
    return float(f"{value:.6g}")


def uv(volts: float) -> str:
    return f"{volts * 1e6:.1f}"


def record(root: str, channels: list[dict], findings: list[str], stated: dict | None, constants) -> str:
    """The prose record."""
    k = constants
    chosen = settings(k)
    window = chosen["acquisition_time_min_s"]
    conversion = chosen["conversion_time_nominal_s"]
    failing = [item for item in channels if item["verdict"] != "pass"]
    out: list[str] = []
    say = out.append

    say("# Resolution and settling of the channels the controller's own converter reads")
    say("")
    say(f"**Generated by `{GENERATOR}`. Do not edit by hand — re-run the tool.**")
    say("")
    say(f"The main board of this machine reads {len(channels)} analogue channels with the converter inside its "
        "microcontroller, an STM32H743VIT6 (100-pin LQFP package). For each, this record states how finely the "
        "converter can resolve it, limited by the converter's own noise; how much error the sampling leaves in a "
        "result; and the converter settings under which that error stays below one resolution step. "
        f"{len(channels) - len(failing)} of {len(channels)} channels pass and {len(failing)} fail.")
    say("")
    say("The same figures, keyed by controller pin, are in "
        f"[`{os.path.basename(DATA)}`]({os.path.basename(DATA)}). A tool that depends on them reads and pins that file.")
    say("")
    say("Units: V volts, uV microvolts, F farads, nF nanofarads, pF picofarads, ohm and kohm resistance, "
        "s, ms, us and ns time, Hz and MHz frequency, dB decibels.")
    say("")
    say("## What it was computed from")
    say("")
    say("| What | File | sha256 |")
    say("|---|---|---|")
    for path, what in PINNED:
        say(f"| {what} | `{path}` | `{sha256(root, path)}` |")
    say("")
    say(f"Datasheet: {DOCUMENT}. Table numbers below are that revision's. Component data: UNI-ROYAL Thick Film "
        "Chip Resistors data sheet (Feb. 12 2019, V.3), section 11 (100 ppm/degC); Samsung Electro-Mechanics MLCC "
        "catalogue (November 2015), X7R capacitance change of 15 % over temperature.")
    say("")
    say("## Settings every verdict depends on")
    say("")
    say("| Setting | Value |")
    say("|---|---|")
    say(f"| Input mode and resolution | {chosen['input_mode']}, {k.NBITS} bit |")
    say("| Oversampling and averaging | none |")
    say(f"| Converter (analogue) clock | {k.FADC / 1e6:g} MHz nominal, never above {k.FADC_MAX / 1e6:g} MHz |")
    say(f"| Sampling time | {k.TS_CYC} converter clock cycles, the longest the part offers (Tables 77 and 174) |")
    say(f"| Acquisition time (sampling window) | at least {window * 1e6:.2f} us: {k.TS_CYC} cycles at the fastest clock, "
        f"{k.FADC_MAX / 1e6:g} MHz |")
    say(f"| Conversion time | tS + 0.5 + {k.NBITS}/2 cycles = {conversion * 1e6:.1f} us at {k.FADC / 1e6:g} MHz; "
        f"{len(channels)} channels in turn take {len(channels) * conversion * 1e3:.2f} ms on one converter |")
    say(f"| Shortest repeat interval of one pin | {k.REPEAT_MIN_S * 1e3:g} ms between the starts of two samples of the "
        f"same pin, by any converter. Once per {k.STEP_S * 1e3:g} ms control step leaves {k.STEP_S / k.REPEAT_MIN_S:g} times that |")
    say(f"| Conversion ordering | {chosen['conversion_ordering']} |")
    say("| Discarded conversion, wait before sampling | none, none |")
    say("| BOOST | rev Y: BOOST bit 0 (clock at most 20 MHz); rev V: BOOST = 00 (clock at most 6.25 MHz) |")
    say("| I/O analog switch voltage booster | enabled (BOOSTEN, a condition of Table 78, footnote 4) |")
    say(f"| Voltage reference buffer | {chosen['voltage_reference_buffer']} |")
    say("| Converter calibration | the part's internal calibration run before first use (Table 78 footnote 2, Table 176 footnote 2) |")
    say("")
    say("The clock is reached from the board's 8 MHz crystal as the asynchronous converter clock (per_ck sourced from "
        "the external oscillator) with a prescaler of 8 on silicon revision Y and of 4 on revision V, which halves "
        "the clock once more by itself (ST's STM32H7 HAL, `ADC_ConfigureBoostMode`). The sampling time is "
        "`ADC_SAMPLETIME_810CYCLES_5` there.")
    say("")
    say("## Noise-limited effective resolution")
    say("")
    say("The datasheet publishes the converter's noise as a signal-to-noise ratio (SNR). Every published figure "
        "is **typical only**; the maker guarantees no minimum.")
    say("")
    say("| Silicon revision | Table | Input mode | BOOST | SNR (dB, typ) | Applies under these settings |")
    say("|---|---|---|---|---|---|")
    applying, _ = applicable_figures(k.FADC_MAX, INPUT_MODE)
    for figure in NOISE_FIGURES:
        say(f"| {figure['revision']} | {figure['table']} | {figure['mode']} | "
            f"{'not split' if figure['boost'] is None else figure['boost']} | {figure['snr_db']:g} | "
            f"{'yes' if figure in applying else 'no: ' + ('other input mode' if figure['mode'] != INPUT_MODE else 'other BOOST setting')} |")
    say("")
    if stated is None:
        say("No resolution is stated: see Findings.")
    else:
        figure = stated["figure"]
        ratio = 10 ** (figure["snr_db"] / 20)
        say(f"The board may carry either revision, so the **coarser** applying figure is stated: {figure['snr_db']:g} dB "
            f"({figure['table']}), at VREF+ = {VREF} V. Noise alone, with no oversampling or averaging:")
        say("")
        say(f"- full-scale sine, RMS = VREF+ / (2 x sqrt 2) = {VREF} / 2.82843 = {VREF / (2 * math.sqrt(2)):.5f} V")
        say(f"- RMS noise = {VREF / (2 * math.sqrt(2)):.5f} V / 10^({figure['snr_db']:g}/20) = "
            f"{VREF / (2 * math.sqrt(2)):.5f} / {ratio:.1f} = {uv(stated['noise_v_rms'])} uV")
        say(f"- **one step = the RMS noise = {uv(stated['step_v'])} uV**")
        say(f"- **effective resolution = log2({VREF} V / {uv(stated['step_v'])} uV) = {stated['bits']:.2f} bits** "
            f"(the ideal {k.NBITS}-bit count is {uv(VREF / 2 ** k.NBITS)} uV)")
        say("")
        say("It is the same for every channel. It is fixed by the datasheet and the settings above, and does not depend "
            "on the settling error.")
    say("")
    say("### Conditions the figure holds under, and how they match")
    say("")
    say("| Condition | The datasheet's | This board and these settings |")
    say("|---|---|---|")
    say("| Supply and reference | VDDA = VREF+ = 3.3 V (Table 78 footnote 5; Table 176 footnote 3) | VDDA from a 3.3 V "
        "linear regulator (3.4 V at most), VREF+ tied to it through a 0 ohm link. Matches at nominal; **limit**: no figure for other voltages |")
    say("| Reference buffer | external reference voltage; the table names no use of the internal buffer | buffer off |")
    say(f"| Converter clock | rev Y: at most 36 MHz (Table 78 footnote 4), SNR measured at 2 MSPS; rev V: 25 MHz, BOOST 11 "
        f"(Table 176 footnote 3) | at most {k.FADC_MAX / 1e6:g} MHz. Within rev Y's range; **limit**: neither table gives a figure at this clock and rate, "
        "and rev V's is outside its stated condition; the coarser rev Y figure is stated for both |")
    say("| Input mode | single-ended and differential published apart | single-ended |")
    say("| Package | figures characterised on BGA packages; \"the values for LQFP packages might differ\" (Table 78 footnote 1, "
        "Table 176 footnote 1) | LQFP100. **Limit**: no LQFP figure is published |")
    say("| Silicon revision | Table 78 is revision Y, Table 176 revision V | not fixed by the order; both read, coarser stated |")
    say("| Statistic | typical | **limit**: no maximum noise is published |")
    say("| Input level of the SNR | not stated | taken as a full-scale sine. **Limit**: a smaller test signal would mean less noise than stated |")
    say("")
    say("Not covered: the accuracy the control needs from any channel; offset, gain and total error of the converter; "
        "noise on the board with loads switching, which only measurement on the built machine settles.")
    say("")
    say("## Front ends and their worst source")
    say("")
    say("Each channel reaches its pin through a series resistor, with a filter capacitor at the pin. A thermistor "
        "channel has a resistor from the analogue supply to the sensor node and the thermistor from that node to "
        "ground. A scaled channel (a sensor with its own output) has a top resistor from the header to a divider "
        "node and a bottom resistor from that node to ground; the burden positions beside the bottom resistors are not fitted.")
    say("")
    say(f"Resistors are 1 % and 100 ppm/degC over 25 to 70 degC (highest value x{k.R_HI:.4f}); capacitors 10 % and X7R "
        f"15 % (x{k.C_LO:.3f} to x{k.C_HI:.3f}). Source resistance is highest with the **sensor open**: for a thermistor "
        "channel (top + series) x highest; for a scaled channel (bottom + series) x highest.")
    say("")
    say("**Conditions of every verdict (allowances, since no record states a sensor's output):** the sensor or "
        "thermistor is a resistance of any value from zero to open; the capacitance it, its leads and the parts at "
        f"the header add on the sensor side of the front end is at most {HEADER_CAP_ALLOWANCE_F * 1e9:g} nF; the pin "
        f"voltage stays within 0 to {k.VDDA_MAX} V.")
    say("")
    say("| Pin | Channel (net, converter input) | Parts | Top / bottom / series, filter C (nominal) | R_f: filter-node source, highest (kohm) | R_h: header-node resistance, highest (kohm) | C range (nF) |")
    say("|---|---|---|---|---|---|---|")
    for item in channels:
        cell = item["cell"]
        bottom = "sensor" if cell["bottom"] is None else f"{cell['bottom'] / 1e3:g} kohm"
        say(f"| {item['pin']} | {item['channel']} ({item['net']}, {item['converter_input']}) | {', '.join(cell['refs'])} | "
            f"{cell['top'] / 1e3:g} kohm / {bottom} / {cell['series'] / 1e3:g} kohm, {cell['cap'] * 1e9:g} nF | "
            f"{item['r_filter_ohm'] / 1e3:.3f} | {item['r_header_ohm'] / 1e3:.3f} | {item['c_min_f'] * 1e9:.2f} to {item['c_max_f'] * 1e9:.2f} |")
    say("")
    say("R_h is the resistance to ground seen from the sensor-side node with the sensor open: the top resistor for a "
        "thermistor channel, top + bottom for a scaled channel, each at its highest.")
    say("")
    say("## Settling arithmetic")
    say("")
    say(f"When the converter connects its sampling capacitor CADC = {k.CADC * 1e12:g} pF (Tables 77 and 174, **typical "
        "only**: a limit of every verdict) to the pin, the two share charge. The capacitor may have been left anywhere "
        f"in the supply by any earlier conversion, so at the highest supply, {k.VDDA_MAX} V, the pin is disturbed by at most")
    say("")
    say(f"    kick(C) = {k.VDDA_MAX} V x CADC / (C + CADC)")
    say("")
    say("and recovers through the source with a time constant no longer than")
    say("")
    say(f"    tau(C) = R_f x (C + CADC) + R_h x {HEADER_CAP_ALLOWANCE_F * 1e9:g} nF")
    say("")
    say("(the sum of each capacitance times the resistance it sees bounds every time constant of this resistor and "
        "capacitor network, and the disturbance at the node where the charge is taken never decays more slowly than the slowest).")
    say("")
    say(f"- **(a) Not settled by the end of the window:** kick(C) x exp(-t / tau(C)) with t = {window * 1e6:.2f} us, taken at "
        "the capacitance in the range where it is largest: either end of the range, or where (x + h)^2 = t x, with "
        "x = R_f (C + CADC) and h = R_h x the header allowance.")
    say(f"- **(b) Left from earlier samples of the same pin:** each earlier sample shared at most one kick, at least "
        f"T = {k.REPEAT_MIN_S * 1e3:g} ms apart, so their sum is at most kick(C_min) x q / (1 - q) with q = exp(-T / tau(C_max)), "
        "which takes the largest kick with the slowest decay. It holds for any history of other channels in between.")
    say("")
    say("The sampling capacitor itself reaches the voltage of the filter capacitor through the converter's input "
        f"switch far within the window: Table 175 (rev V) gives {TABLE_175_MIN_S * 1e9:g} ns for 16 bits from a 47 ohm "
        f"source on a slow channel, {window / TABLE_175_MIN_S:.0f} times shorter than the window. **Limit**: the table "
        "is for revision V only and the switch resistance itself is not published here.")
    say("")
    say("A channel passes when (a) + (b) is below one step.")
    say("")
    say("| Pin | Channel | kick(C_min) (uV) | worst C for (a) (nF) | kick there (uV) | tau there (us) | (a) (uV) | tau(C_max) (us) | (b) (uV) | (a)+(b) (uV) | Step (uV) | Margin (uV) | Margin (% of step) | CADC at which it would fail (pF) | Verdict |")
    say("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for item in channels:
        s = item["settling"]
        if stated is None:
            step = margin = share = limit = "none"
        else:
            step = uv(stated["step_v"])
            margin = uv(item["margin_v"])
            share = f"{100 * item['margin_v'] / stated['step_v']:.0f}"
            limit = f"{item['cadc_limit_f'] * 1e12:.1f}"
        say(f"| {item['pin']} | {item['channel']} | {uv(s['kick_max_v'])} | {s['worst_c_f'] * 1e9:.2f} | "
            f"{uv(s['kick_at_worst_c_v'])} | {s['tau_at_worst_c_s'] * 1e6:.1f} | {uv(s['window_error_v'])} | "
            f"{s['tau_max_s'] * 1e6:.1f} | {s['history_error_v'] * 1e6:.2f} | {uv(s['total_error_v'])} | {step} | {margin} | {share} | {limit} | "
            f"**{item['verdict']}** |")
    say("")
    say("Not covered: static errors from leakage, offset and gain; change of the signal between samples; noise coupled from switching loads.")
    say("")
    say("## Findings")
    say("")
    if findings:
        for finding in findings:
            say(f"- {finding}")
    else:
        say("None. Every channel passes under the settings above, with no oversampling or averaging counted toward its resolution.")
    say("")
    say("## What is not in this record")
    say("")
    say("Channels read by an external converter or over a digital interface (the in-stream temperature probes, the "
        "mains measurement converter, the load-cell converters and the pressure transducers on serial buses), and "
        "the converter-capable pins the board leaves unconnected.")
    say("")
    return "\n".join(out)


def generate(root: str) -> tuple[str, str, list[str]]:
    """The record, the machine-readable file and the findings, from the inputs under `root`."""
    constants = load_module(root, CONSTANTS, "converter_front_end_constants")
    parts = load_module(root, PARTS_TABLE, "converter_front_end_parts")
    inputs, problems = read_map(os.path.join(root, INPUT_MAP))
    if problems:
        raise Uninspectable("\n".join(problems))
    entries = read_allocation(os.path.join(root, ALLOCATION))
    wired = wired_channels(entries, inputs, constants.converter_cells(parts))
    channels, findings, stated = analyse(wired, constants)
    text = record(root, channels, findings, stated, constants)
    machine = json.dumps(data(root, channels, findings, stated, constants), indent=2) + "\n"
    return text, machine, findings


def stale(root: str, outputs: dict[str, str]) -> list[str]:
    """The committed files that differ from what the inputs regenerate."""
    differing = []
    for relative, expected in outputs.items():
        path = os.path.join(root, relative)
        if not os.path.isfile(path):
            differing.append(f"{relative} is missing")
            continue
        with open(path, encoding="utf-8", newline="") as handle:
            if handle.read() != expected:
                differing.append(f"{relative} differs from what its inputs regenerate")
    return differing


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=REPOSITORY, help="the repository the inputs are read from")
    parser.add_argument("--check", action="store_true", help="compare the committed files, writing nothing")
    arguments = parser.parse_args(argv)
    try:
        text, machine, findings = generate(arguments.root)
        outputs = {RECORD: text, DATA: machine}
        if arguments.check:
            differing = stale(arguments.root, outputs)
            for line in differing:
                print(f"stale: {line}; re-run {GENERATOR}")
            if differing:
                return 1
        else:
            for relative, content in outputs.items():
                path = os.path.join(arguments.root, relative)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(content)
                print(f"wrote {relative}")
    except Problem as disagreement:
        print(disagreement)
        return 1
    except (Uninspectable, OSError) as unreadable:
        print(f"cannot inspect: {unreadable}", file=sys.stderr)
        return 2
    for finding in findings:
        print(f"finding: {finding}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
