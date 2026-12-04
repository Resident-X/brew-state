#!/usr/bin/env python3
"""Generate the converter resolution and settling record of the main board, and check it.

For every channel the board's records wire to the controller's own converter this
states the noise-limited effective resolution the converter maker's datasheet
supports, shows the settling error left in a conversion result, and names the
acquisition settings that verdict requires. Two files are written side by side:
a record a builder reads, and a machine-readable file other tools pin.

Which channels there are is read from the board's pin allocation record and the
controller's converter-input map; the crystal, the controller part and its
package, the supply regulator, the reference link, the unfitted burden
positions and the front-end parts' catalogue numbers from the board's parts
specification record; component values and maker part numbers from the parts
table that writes the sheets, and tolerances and acquisition settings from the
front-end constants module. The datasheet noise figures, with the conditions the maker
states for each, are the cited constants below. Every converter setting stated is
derived from one operating point; one the part does not support is refused.

Exit status: 0 when every channel passes (and, with --check, the committed files
equal what the inputs regenerate); 1 when a channel fails, a finding is raised,
the records disagree about the channels, the operating point is refused or the
committed files differ; 2 when an input cannot be read.

Usage: converter_resolution.py [--root <repository>] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_pin_assignment import RecordForm, load_yaml, strict_yaml  # noqa: E402
from check_sensor_assignment import read_map  # noqa: E402
from check_support_status import Uninspectable, read_input  # noqa: E402

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BOARD = "hardware/sunbeam-em7000/main-board"
ALLOCATION = BOARD + "/pin-allocation.yaml"
INPUT_MAP = BOARD + "/controller-input-map.yaml"
PARTS_RECORD = BOARD + "/parts-specification.yaml"
PARTS_TABLE = BOARD + "/circuit-proof/C_gen_sheets.py"
CONSTANTS = BOARD + "/circuit-proof/C_front_end_constants.py"
GENERATOR = "firmware/tools/converter_resolution.py"
RECORD = "docs/sunbeam-em7000/converter-resolution-and-settling.md"
DATA = "docs/sunbeam-em7000/converter-resolution-and-settling.json"

#: Every project file the figures are computed from, with what it supplies.
PINNED = (
    (ALLOCATION, "Which channel is wired to which controller pin"),
    (INPUT_MAP, "Which controller pins reach the converter"),
    (PARTS_RECORD, "The board's crystal and controller package, its supply regulator, reference link, burden positions "
                   "and front-end catalogue numbers"),
    (PARTS_TABLE, "Front-end component values and maker part numbers"),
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
#: The board's analogue supply and reference, nominal and highest: a linear regulator, the
#: reference pin tied to its output. The highest is the tolerance the analysis allows, the
#: top of the output range the maker gives over line, load and temperature (Linear
#: Technology 1963aff: 3.200 to 3.400 V). The bound belongs to this part alone: the parts
#: specification record must name it.
BOARD_SUPPLY_V = (3.3, 3.4)
REGULATOR_PART = "LT1963AEST-3.3#TRPBF"
REGULATOR_DOCUMENT = (
    "Linear Technology LT1963A series data sheet 1963aff, Electrical Characteristics table (fixed 3.3 V output "
    "over input voltage, load and temperature: 3.200 to 3.400 V), "
    "https://www.analog.com/media/en/technical-documentation/data-sheets/1963aff.pdf"
)

#: The positions of the parts specification record the analysis reads.
CRYSTAL = "Y401"
CONTROLLER = "U401"
REFERENCE_LINK = "R302"
REGULATOR = "U302"
BURDENS = ("R572", "R576")
#: The package the converter-input map is written for (its header: the STM32H743VIT6 in
#: LQFP100). Which pins reach the converter differs between packages.
INPUT_MAP_PACKAGE = ("LQFP", 100)
#: A controller pin written as a port letter and number.
PORT_PIN = re.compile(r"P[A-K](?:1[0-5]|[0-9])")
#: Converter pads the converter-input map does not list: the analogue-only pads of the
#: LQFP100 package, and the port names they would be mistaken for.
UNMAPPED_CONVERTER_PADS = ("PC2_C", "PC3_C", "PC2", "PC3")
#: The controller families the cited datasheet covers.
DATASHEET_PARTS = ("STM32H742", "STM32H743")

#: The fastest converter clock each BOOST setting covers, per silicon revision, as
#: (clock, setting): Table 77 (rev Y, the BOOST bit) and Table 174 (rev V, BOOST[1:0]).
BOOST_RANGES = {
    "Y": ((20e6, 0), (36e6, 1)),
    "V": ((6.25e6, "00"), (12.5e6, "01"), (25e6, "10"), (50e6, "11")),
}
#: The supply range a revision's BOOST clock limits are stated for, where the table
#: states one: Table 77 (rev Y), 2 V <= VDDA <= 3.3 V.
BOOST_LIMIT_SUPPLY_V = {"Y": (2.0, 3.3)}
#: The divisions the converter's clock prescaler offers (RM0433 Rev 8, ADC_CCR PRESC).
PRESCALERS = (1, 2, 4, 6, 8, 10, 12, 16, 32, 64, 128, 256)
#: How much each revision divides the clock again after the prescaler (RM0433 Rev 8, ADC clock scheme).
FIXED_DIVIDER = {"Y": 1, "V": 2}
#: The sampling times the converter offers, in converter clock cycles, each with its
#: name in ST's STM32H7 HAL.
SAMPLING_TIMES = {
    1.5: "ADC_SAMPLETIME_1CYCLE_5", 2.5: "ADC_SAMPLETIME_2CYCLES_5", 8.5: "ADC_SAMPLETIME_8CYCLES_5",
    16.5: "ADC_SAMPLETIME_16CYCLES_5", 32.5: "ADC_SAMPLETIME_32CYCLES_5", 64.5: "ADC_SAMPLETIME_64CYCLES_5",
    387.5: "ADC_SAMPLETIME_387CYCLES_5", 810.5: "ADC_SAMPLETIME_810CYCLES_5",
}


def _figures(revision: str, table: str, notes: str, conditions: dict, rows) -> tuple[dict, ...]:
    return tuple(
        dict(revision=revision, table=table, notes=notes, bits=16, mode=mode, snr_db=snr_db,
             conditions=dict(conditions, boost=boost))
        for mode, boost, snr_db in rows
    )


#: Every signal-to-noise ratio the datasheet publishes for the converter, all of them
#: typical, each with the conditions the maker states for it. `clock_hz` is the range
#: the converter clock must lie in, `rate_sps` the sampling rate the figure is given at
#: (absent where the table states none), `supply_v` the supply and reference.
NOISE_FIGURES = (
    _figures("Y", "Table 78 (ADC accuracy, rev Y)", "footnotes 1, 4 and 5",
             dict(clock_hz=(0.0, 36e6), rate_sps=2e6, supply_v=VREF, io_booster="enabled", package="BGA"),
             (("single-ended", 1, 72.0), ("single-ended", 0, 74.0), ("differential", 1, 82.0), ("differential", 0, 83.0)))
    + _figures("V", "Table 176 (ADC accuracy, rev V)", "footnotes 1 and 3",
               dict(clock_hz=(25e6, 25e6), supply_v=VREF, package="BGA"),
               (("single-ended", "11", 77.0), ("differential", "11", 81.0)))
)
REVISIONS = ("Y", "V")
#: The effective number of bits Table 78 prints beside one of those figures, as
#: (revision, input mode, BOOST, bits).
ENOB_PRINTED = ("Y", "single-ended", 0, 12)

#: Capacitance the analysis allows on the header side of each front end (leads, sensor
#: and the clamps there). No record states a sensor's or a lead's capacitance.
HEADER_CAP_ALLOWANCE_F = 1e-9

#: DS12110 Table 175 (rev V), 16 bit, 47 ohm source, slow channels: the shortest sampling
#: time the maker gives for the sampling capacitor itself to settle.
TABLE_175_MIN_S = 172e-9
#: The conditions of that figure: the table's source resistance, and its footnote 2.
TABLE_175_SOURCE_OHM = 47
TABLE_175_VDDA_V = 1.6
TABLE_175_BOARD_CAP_F = 47e-12
TABLE_175_TJ_C = 125

#: DS12110 Table 174 (rev V): the junction temperature its 16-bit external input impedance
#: is given at, and the tolerance its footnote 7 gives that impedance for.
RAIN_REVV_TJ_C = 125
RAIN_REVV_TOLERANCE_LSB = 10

#: A capacitance assumed at the divider node of a scaled channel, well above the few
#: picofarads of the parts there, to show what leaving that node out of the model is worth.
DIVIDER_CAP_PROBE_F = 10e-12

#: The further cut of the lowest filter capacitance at which the record shows what is left
#: of each margin. A probe of the verdicts against DC bias, not a bound on it: the maker
#: publishes no bias curve for the part.
DC_BIAS_PROBE_CUT = 0.5
#: Where the project records that the bias curve is unpublished.
DC_BIAS_OPEN_ITEM = BOARD + "/open-items.md"


class Problem(Exception):
    """The records disagree about the channels, or ask for an operating point the part does
    not support, so no figure can be stated."""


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


def read_board_parts(path: str, front_end_references: tuple[str, ...] = ()) -> dict:
    """What the analysis takes from the board's parts specification record.

    A position that is absent, listed twice or not readable cannot be inspected. A
    position that reads but contradicts what the analysis rests on is refused.
    """
    yaml = load_yaml()
    text = read_input(path, "parts specification record")
    try:
        document = strict_yaml(yaml, text)
    except (RecordForm, yaml.YAMLError) as refused:
        raise Uninspectable(f"record {path}: {refused}") from refused
    if not isinstance(document, dict) or not isinstance(document.get("positions"), list):
        raise Uninspectable(f"record {path}: it has no 'positions' list")

    def position(reference: str) -> dict:
        found = [p for p in document["positions"] if isinstance(p, dict) and p.get("reference") == reference]
        if len(found) != 1:
            raise Uninspectable(f"record {path}: {reference} is listed {len(found)} times, not once")
        return found[0]

    def parsed(reference: str, key: str, pattern: str, what: str) -> re.Match:
        value = position(reference).get(key)
        match = re.fullmatch(pattern, value) if isinstance(value, str) else None
        if match is None:
            raise Uninspectable(f"record {path}: {reference} has {key} {value!r}, which is not {what}")
        return match

    def fitted(reference: str) -> bool:
        entry = position(reference)
        if "fitted" not in entry:
            return entry.get("fitted_by") != "none"
        if entry["fitted"] != "no":
            raise Uninspectable(f"record {path}: {reference} has fitted {entry['fitted']!r}; "
                                "the only value read is the string 'no'")
        return False

    crystal = parsed(CRYSTAL, "value", r"([0-9]+(?:\.[0-9]+)?) ?([kM])Hz", "a frequency in kHz or MHz")
    part = parsed(CONTROLLER, "value", r"STM32[A-Z0-9]+", "an STM32 part number").group(0)
    package = parsed(CONTROLLER, "package", r"([A-Z]+)-?([0-9]+)(?:_.*)?", "a package family and pin count")
    link = position(REFERENCE_LINK).get("value")
    regulator = position(REGULATOR).get("value")
    problems = [f"{reference} is not fitted, and the analysis rests on it"
                for reference in (CRYSTAL, CONTROLLER, REFERENCE_LINK, REGULATOR) if not fitted(reference)]
    if not part.startswith(DATASHEET_PARTS):
        problems.append(f"{CONTROLLER} is {part}, and the datasheet figures cited here are for "
                        f"{' and '.join(DATASHEET_PARTS)}")
    if link != "0":
        problems.append(f"{REFERENCE_LINK} has value {link!r}: the reference pin is no longer tied to the supply by a 0 ohm link")
    if regulator != REGULATOR_PART:
        problems.append(f"{REGULATOR} has value {regulator!r}: the supply bound cited here is for {REGULATOR_PART}")
    if (package.group(1), int(package.group(2))) != INPUT_MAP_PACKAGE:
        problems.append(f"{CONTROLLER} is in {package.group(1)}{package.group(2)}, and the converter-input map is for "
                        f"{INPUT_MAP_PACKAGE[0]}{INPUT_MAP_PACKAGE[1]}")
    problems += [f"{reference} is fitted: the front ends are analysed with their burden positions empty"
                 for reference in BURDENS if fitted(reference)]
    catalogue = {reference: parsed(reference, "lcsc", r"C[0-9]+", "a catalogue number").group(0)
                 for reference in front_end_references}
    if problems:
        raise Problem("\n".join(f"record {path}: {problem}" for problem in problems))
    return dict(
        SOURCE_HZ=float(crystal.group(1)) * {"k": 1e3, "M": 1e6}[crystal.group(2)],
        CONTROLLER_PART=part, PACKAGE_FAMILY=package.group(1), PACKAGE_PINS=int(package.group(2)),
        CATALOGUE=catalogue,
    )


def front_end_parts(cells: list[dict], catalogue: dict[str, str]) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    """The resistors and capacitors of the front ends as (maker, maker part number, catalogue
    number, references): the first two from the parts table, the catalogue number from the
    parts specification record, which must name the same one."""
    grouped: dict[tuple[str, str, str], list[str]] = {}
    problems = []
    for cell in cells:
        for reference in cell["refs"]:
            listed = cell["sheet"].part(reference)
            if not listed.get("maker") or not listed.get("mpn"):
                problems.append(f"the parts table gives {reference} no maker and part number")
            elif listed.get("lcsc") != catalogue[reference]:
                problems.append(f"{reference} is catalogue number {catalogue[reference]} in the parts specification "
                                f"record and {listed.get('lcsc')} in the parts table")
            else:
                grouped.setdefault((listed["maker"], listed["mpn"], catalogue[reference]), []).append(reference)
    if problems:
        raise Problem("\n".join(problems))
    return tuple((*key, tuple(sorted(references))) for key, references in sorted(grouped.items()))


def with_board(constants, board: dict) -> types.SimpleNamespace:
    """The front-end constants together with the facts read from the board's parts record."""
    named = {name: getattr(constants, name) for name in dir(constants) if name.isupper()}
    return types.SimpleNamespace(**dict(named, **board))


def read_allocation(path: str) -> list[dict]:
    """The allocation record's entries that name a controller pin. Only an entry for a
    connector rail may name none."""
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
        if "controller_pin" not in entry and "rail" in entry:
            continue
        for key in ("channel", "net", "controller_pin"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise Uninspectable(f"record {path}: entry {index} has no usable '{key}'")
        entries.append(entry)
    return entries


def wired_channels(entries: list[dict], inputs: dict[str, list[str]], cells: list[dict]) -> list[dict]:
    """The channels wired to the converter, each joined to its front end.

    A wired channel with no front end, and a front end whose channel is no longer
    wired to the converter, are both refused. So is every pin that cannot be told
    to be away from the converter: one not written as a port pin, a converter pad
    the map does not list, and any unlisted pin under a net the analysis holds a
    front end for.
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
        if pin in UNMAPPED_CONVERTER_PADS:
            problems.append(f"channel {entry['channel']} (net {net}) is on {pin}, a converter pad the converter-input "
                            "map does not list, so it cannot be analysed")
            continue
        if not PORT_PIN.fullmatch(pin):
            problems.append(f"channel {entry['channel']} (net {net}) has controller pin {pin!r}, which is not a port "
                            "pin, so whether it reaches the converter cannot be told")
            continue
        if pin not in by_pin:
            if net in front:
                problems.append(f"channel {entry['channel']} (net {net}) has a front end and is on {pin}, which the "
                                "converter-input map does not list")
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


def boost_settings(fadc_max_hz: float) -> dict:
    """The BOOST setting each silicon revision needs at a converter clock of up to `fadc_max_hz`."""
    chosen = {}
    for revision in REVISIONS:
        covering = [setting for limit, setting in BOOST_RANGES[revision] if fadc_max_hz <= limit]
        if not covering:
            raise Problem(
                f"a converter clock of up to {fadc_max_hz / 1e6:g} MHz is above the "
                f"{BOOST_RANGES[revision][-1][0] / 1e6:g} MHz silicon revision {revision} supports"
            )
        chosen[revision] = covering[0]
    return chosen


def operating_point(source_hz: float, fadc_hz: float, fadc_max_hz: float, ts_cycles: float,
                    bits: int, repeat_s: float) -> dict:
    """Every converter setting that follows from the source clock, the converter clock, the
    sampling time, the resolution and the shortest repeat interval, or a refusal when the part
    or the clock tree cannot provide them."""
    if not 0 < fadc_hz <= fadc_max_hz:
        raise Problem(f"the nominal converter clock {fadc_hz / 1e6:g} MHz is not above zero and at most "
                      f"its stated maximum {fadc_max_hz / 1e6:g} MHz")
    boost = boost_settings(fadc_max_hz)
    prescaler = {}
    for revision in REVISIONS:
        division = source_hz / (fadc_hz * FIXED_DIVIDER[revision])
        whole = round(division)
        if whole not in PRESCALERS or not math.isclose(division, whole, rel_tol=1e-9):
            raise Problem(f"a converter clock of {fadc_hz / 1e6:g} MHz cannot be divided from a "
                          f"{source_hz / 1e6:g} MHz source on silicon revision {revision}: it needs a "
                          f"prescaler of {division:g}, which the part does not offer")
        prescaler[revision] = whole
    if ts_cycles not in SAMPLING_TIMES:
        raise Problem(f"{ts_cycles:g} cycles is not a sampling time the part offers "
                      f"({', '.join(f'{value:g}' for value in SAMPLING_TIMES)})")
    window = ts_cycles / fadc_max_hz
    if window < TABLE_175_MIN_S:
        raise Problem(f"a sampling window of {window * 1e9:.0f} ns is shorter than the {TABLE_175_MIN_S * 1e9:g} ns "
                      "the maker gives for the sampling capacitor itself to settle")
    cycles = ts_cycles + 0.5 + bits / 2
    conversion = cycles / fadc_hz
    if not repeat_s > 0:
        raise Problem(f"the shortest repeat interval of one pin, {repeat_s:g} s, is not above zero")
    if repeat_s < conversion:
        raise Problem(f"the shortest repeat interval of one pin, {repeat_s * 1e3:g} ms, is shorter than one "
                      f"conversion, {conversion * 1e3:g} ms at the nominal converter clock")
    return dict(
        source_hz=source_hz, fadc_hz=fadc_hz, fadc_max_hz=fadc_max_hz, ts_cycles=ts_cycles,
        conversion_cycles=cycles, conversion_time_nominal_s=conversion,
        acquisition_time_min_s=window, boost=boost,
        boost_limit_hz={revision: next(limit for limit, setting in BOOST_RANGES[revision] if setting == boost[revision])
                        for revision in REVISIONS},
        prescaler=prescaler, sampling_time_name=SAMPLING_TIMES[ts_cycles],
        sampling_time_is_longest=ts_cycles == max(SAMPLING_TIMES),
    )


def applicable_figures(boost: dict, mode: str, bits: int, figures=NOISE_FIGURES) -> tuple[list[dict], list[str]]:
    """The published figures that apply, and the revisions that publish none.

    A figure applies to a revision when the maker gives it for that revision at the
    resolution and input mode. Where a revision publishes figures at more than one BOOST
    setting, the one for the configured setting is taken: the setting follows from the
    converter clock, so a setting the clock never selects is no condition of the board.
    A revision with none at the configured setting keeps those it publishes, and their
    unmet conditions are limits.
    """
    chosen, missing = [], []
    for revision in REVISIONS:
        published = [f for f in figures if (f["revision"], f["mode"], f["bits"]) == (revision, mode, bits)]
        if not published:
            missing.append(revision)
            continue
        chosen.extend([f for f in published if f["conditions"]["boost"] == boost[revision]] or published)
    return chosen, missing


def megahertz(low: float, high: float) -> str:
    return f"{high / 1e6:g} MHz" if low in (0.0, high) else f"{low / 1e6:g} to {high / 1e6:g} MHz"


def rate(samples_per_second: float) -> str:
    for scale, unit in ((1e6, "MSPS"), (1e3, "kSPS")):
        if samples_per_second >= scale:
            return f"{samples_per_second / scale:.3g} {unit}"
    return f"{samples_per_second:.3g} SPS"


def stated_conditions(figure: dict) -> str:
    """The conditions the maker states for a figure, in words."""
    c = figure["conditions"]
    low, high = c["clock_hz"]
    words = [f"converter clock {'at most ' if low == 0 else ''}{megahertz(low, high)}", f"BOOST {c['boost']}"]
    if "rate_sps" in c:
        words.append(f"sampling rate {rate(c['rate_sps'])}")
    words.append(f"VDDA = VREF+ = {c['supply_v']:g} V")
    if "io_booster" in c:
        words.append(f"I/O analog switch booster {c['io_booster']}")
    words.append(f"{c['package']} package")
    return "; ".join(words)


def unmet_conditions(figure: dict, chosen: dict) -> list[str]:
    """Each condition the maker states for a figure that the board or the settings do not meet."""
    c = figure["conditions"]
    unmet = []
    low, high = c["clock_hz"]
    nominal, fastest = chosen["converter_clock_nominal_hz"], chosen["converter_clock_max_hz"]
    if not (low <= nominal and fastest <= high):
        unmet.append(f"converter clock (here {nominal / 1e6:g} MHz nominal, at most {fastest / 1e6:g} MHz)")
    boost = chosen["boost_rev_" + figure["revision"].lower()]
    if c["boost"] != boost:
        unmet.append(f"BOOST setting (here {boost})")
    highest_rate = 1 / (chosen["conversion_cycles"] / fastest)
    if "rate_sps" in c and not math.isclose(highest_rate, c["rate_sps"], rel_tol=0.01):
        unmet.append(f"sampling rate (here at most {rate(highest_rate)} on one converter)")
    if any(volts != c["supply_v"] for volts in BOARD_SUPPLY_V):
        unmet.append(f"supply and reference (here {BOARD_SUPPLY_V[0]:g} V nominal, up to {BOARD_SUPPLY_V[1]:g} V)")
    if "io_booster" in c and chosen["io_analog_switch_booster"] != c["io_booster"]:
        unmet.append(f"I/O analog switch booster (here {chosen['io_analog_switch_booster']})")
    if not chosen["package_family"].endswith(c["package"]):
        unmet.append(f"package (here {chosen['package_family']}{chosen['package_pins']})")
    return unmet


def condition_status(figure: dict, chosen: dict) -> str:
    unmet = unmet_conditions(figure, chosen)
    return f"used outside stated condition: {', '.join(unmet)} (limit)" if unmet else "within stated condition"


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


def refuse_unsound(constants) -> None:
    """Refuse constants under which the settling arithmetic would bound nothing: a highest
    supply below the board's, or a capacitance or tolerance factor that is not above zero."""
    k = constants
    problems = [f"{name} is {getattr(k, name):g}, which is not above zero"
                for name in ("CADC", "R_HI", "C_LO", "C_HI") if not getattr(k, name) > 0]
    if not k.VDDA_MAX >= BOARD_SUPPLY_V[1]:
        problems.append(f"the highest supply the charge sharing is taken at, VDDA_MAX = {k.VDDA_MAX:g} V, is below "
                        f"the {BOARD_SUPPLY_V[1]:g} V the board's supply can reach")
    if problems:
        raise Problem("\n".join(problems))


def analyse(wired: list[dict], constants, figures=NOISE_FIGURES, mode: str = INPUT_MODE) -> tuple[list[dict], list[str], dict | None]:
    """Each channel's figures and verdict, the findings raised, and the stated resolution."""
    k = constants
    refuse_unsound(k)
    point = operating_point(k.SOURCE_HZ, k.FADC, k.FADC_MAX, k.TS_CYC, k.NBITS, k.REPEAT_MIN_S)
    applying, missing = applicable_figures(point["boost"], mode, k.NBITS, figures)
    findings = [
        f"No published noise figure applies to silicon revision {revision} at {k.NBITS}-bit resolution with a "
        f"{mode} input; no figure is assumed, so no channel has a resolution."
        for revision in missing
    ]
    stated = None if missing else resolution(applying)
    window = point["acquisition_time_min_s"]
    channels = []
    for item in wired:
        cell = item["cell"]
        r_filter, r_header = source_resistances(cell, k.R_HI)
        c_min, c_max = cell["cap"] * k.C_LO, cell["cap"] * k.C_HI
        if not (r_filter > 0 and c_min > 0):
            raise Problem(f"channel {item['channel']} (net {item['net']}) has a filter-node resistance of {r_filter:g} ohm "
                          f"and a lowest filter capacitance of {c_min:g} F; both must be above zero")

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
    """The acquisition settings every verdict depends on: the only place the record and the
    machine-readable file take a setting from."""
    k = constants
    point = operating_point(k.SOURCE_HZ, k.FADC, k.FADC_MAX, k.TS_CYC, k.NBITS, k.REPEAT_MIN_S)
    return dict(
        controller_part=k.CONTROLLER_PART,
        package_family=k.PACKAGE_FAMILY,
        package_pins=k.PACKAGE_PINS,
        input_mode=INPUT_MODE,
        resolution_bits_configured=k.NBITS,
        oversampling=k.OVERSAMPLING,
        averaging=k.AVERAGING,
        converter_clock_source_hz=point["source_hz"],
        converter_clock_nominal_hz=point["fadc_hz"],
        converter_clock_max_hz=point["fadc_max_hz"],
        prescaler_rev_y=point["prescaler"]["Y"],
        prescaler_rev_v=point["prescaler"]["V"],
        sampling_time_cycles=point["ts_cycles"],
        sampling_time_hal_name=point["sampling_time_name"],
        sampling_time_is_longest=point["sampling_time_is_longest"],
        acquisition_time_min_s=point["acquisition_time_min_s"],
        conversion_cycles=point["conversion_cycles"],
        conversion_time_nominal_s=point["conversion_time_nominal_s"],
        repeat_interval_min_s=k.REPEAT_MIN_S,
        conversion_ordering=k.CONVERSION_ORDERING,
        discarded_conversion=k.DISCARDED_CONVERSION,
        wait_before_sampling=k.WAIT_BEFORE_SAMPLING,
        boost_rev_y=point["boost"]["Y"],
        boost_rev_v=point["boost"]["V"],
        boost_limit_rev_y_hz=point["boost_limit_hz"]["Y"],
        boost_limit_rev_v_hz=point["boost_limit_hz"]["V"],
        io_analog_switch_booster=k.IO_ANALOG_SWITCH_BOOSTER,
        voltage_reference_buffer=k.VOLTAGE_REFERENCE_BUFFER,
        internal_calibration=k.INTERNAL_CALIBRATION,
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


def dc_bias_probe(channels: list[dict], constants, window_s: float, step_v: float) -> list[dict]:
    """Each channel's total settling error and margin with its lowest filter capacitance cut
    by a further DC_BIAS_PROBE_CUT, everything else as in its verdict."""
    k = constants
    probed = []
    for item in channels:
        total = settling(item["r_filter_ohm"], item["r_header_ohm"], item["c_min_f"] * (1 - DC_BIAS_PROBE_CUT),
                         item["c_max_f"], k.CADC, k.VDDA_MAX, window_s, k.REPEAT_MIN_S)["total_error_v"]
        probed.append(dict(pin=item["pin"], total_error_v=total, margin_v=step_v - total))
    return probed


def counted_toward_resolution(chosen: dict) -> str:
    """What the stated resolution counts of the declared oversampling and averaging: nothing."""
    declared = chosen["oversampling"], chosen["averaging"]
    if declared == ("none", "none"):
        return "no oversampling or averaging"
    return f"nothing for the oversampling ({declared[0]}) or the averaging ({declared[1]}) set above"


def boost_supply_limit(revision: str) -> str:
    """Whether the board's supply stays within the range a revision's BOOST clock limits are stated for."""
    low, high = BOOST_LIMIT_SUPPLY_V[revision]
    words = f"The rev {revision} clock limits are stated for {low:g} V <= VDDA <= {high:g} V (Table 77); this board's VDDA, "
    words += f"{BOARD_SUPPLY_V[0]:g} V nominal and up to {BOARD_SUPPLY_V[1]:g} V, "
    if low <= BOARD_SUPPLY_V[0] and BOARD_SUPPLY_V[1] <= high:
        return words + "stays within it"
    return words + "is not held within it (**limit**)"


def divider_node_note(channels: list[dict], constants, window_s: float) -> str | None:
    """Why the capacitance at a scaled channel's divider node, which the two-node model
    leaves out, is negligible: what an assumed one adds to the time constants and errors."""
    k = constants
    scaled = [item for item in channels if item["cell"]["kind"] == "scaled"]
    if not scaled:
        return None
    added, share, rise = 0.0, 0.0, 0.0
    for item in scaled:
        extra = item["cell"]["bottom"] * k.R_HI * DIVIDER_CAP_PROBE_F
        with_node = settling(item["r_filter_ohm"], item["r_header_ohm"], item["c_min_f"], item["c_max_f"], k.CADC,
                             k.VDDA_MAX, window_s, k.REPEAT_MIN_S,
                             header_cap=HEADER_CAP_ALLOWANCE_F + extra / item["r_header_ohm"])
        added = max(added, extra)
        share = max(share, extra / item["settling"]["tau_max_s"])
        rise = max(rise, with_node["total_error_v"] - item["settling"]["total_error_v"])
    return ("**Not in the two-node model:** capacitance at the divider node of a scaled channel (a clamp there, for "
            f"one). It is negligible at a few pF: even an assumed {DIVIDER_CAP_PROBE_F * 1e12:g} pF sees at most the bottom "
            f"resistor, so it adds at most {added * 1e6:.2f} us to the sum of time constants, {100 * share:.3f} % of "
            f"tau(C_max) at most, and raises no channel's (a) + (b) by more than {rise * 1e6:.2f} uV.")


def dc_bias_limit(channels: list[dict], constants, window_s: float, stated: dict | None) -> str:
    """What the stated capacitance range leaves out, and what is left of the margins without it."""
    nominal = ", ".join(f"{value:g}" for value in sorted({item["cell"]["cap"] * 1e9 for item in channels}))
    words = (f"**Limit of the C range:** it is tolerance times temperature only. The capacitance the X7R filter "
             f"capacitors ({nominal} nF nominal) lose under DC bias is **not included**: their maker publishes no bias "
             f"curve for the part (`{DC_BIAS_OPEN_ITEM}`, item M6). Bias lowers the capacitance, so no verdict here is "
             "guaranteed at the biased value.")
    words += (f" No source gives the {DC_BIAS_PROBE_CUT * 100:g} % used next: it is a deliberately large cut, chosen to show "
              "whether the verdicts come near turning on the missing curve.")
    probe = f" As a probe, not a bound on the loss, with every lowest capacitance cut by a further {DC_BIAS_PROBE_CUT * 100:g} %"
    if stated is None:
        return words + probe + " no margin can be given, since no step is stated."
    step = stated["step_v"]
    probed = dc_bias_probe(channels, constants, window_s, step)
    least = min(probed, key=lambda item: item["margin_v"])
    below = sum(item["total_error_v"] < step for item in probed)
    return (words + probe + f" and the same arithmetic otherwise, {below} of {len(probed)} channels stay below one step "
            f"of {uv(step)} uV; the smallest margin is {uv(least['margin_v'])} uV "
            f"({100 * least['margin_v'] / step:.0f} % of a step), on {least['pin']}, where (a) + (b) is "
            f"{uv(least['total_error_v'])} uV.")


def input_impedance_limit(channels: list[dict], constants) -> str:
    """The maker's maximum external input impedance beside this board's sources, and why the
    verdicts are not judged against it."""
    k = constants
    sources = [item["r_filter_ohm"] for item in channels]
    count = len(sources)
    ratio = min(item["c_min_f"] for item in channels) / k.CADC
    return (f"**The maker's maximum external input impedance (RAIN).** Table 174 (rev V) gives at most "
            f"{k.RAIN_REVV:g} ohm at {k.NBITS} bit, TJ = {RAIN_REVV_TJ_C} degC, for a tolerance of "
            f"{RAIN_REVV_TOLERANCE_LSB} LSB (footnote 7); Table 77 (rev Y) gives at most {k.RAIN_REVY / 1e3:g} kohm. "
            f"The highest source resistance at the filter node, R_f, is {min(sources) / 1e3:.3f} to "
            f"{max(sources) / 1e3:.3f} kohm on these channels: {sum(r > k.RAIN_REVV for r in sources)} of {count} are "
            f"above the rev V figure and {sum(r > k.RAIN_REVY for r in sources)} of {count} above the rev Y figure. "
            "The maker's connection diagram (Figures 39 and 89) draws RAIN between the signal and the pin, with only "
            "the parasitic capacitance of board and pad at the pin (and warns that a high parasitic value lowers "
            f"accuracy). Here a filter capacitor stands at the pin, at least {ratio:.0f} times CADC: it supplies the "
            "sampling charge during the window, and the source resistance restores it afterwards. What that leaves in "
            "a result is bounded by (a) and (b) from the two-node network, so RAIN is not the condition the verdicts "
            "are judged against. **Limit**: the datasheet gives neither figure for a circuit with a capacitor at the "
            "pin, so the verdicts rest on the arithmetic here and not on a datasheet guarantee.")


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
        f"microcontroller, an {chosen['controller_part']} ({chosen['package_pins']}-pin {chosen['package_family']} package). "
        "For each, this record states how finely the "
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
        f"Chip Resistors data sheet (Feb. 12 2019, V.3), section 11 ({k.TCR * 1e6:g} ppm/degC); Samsung Electro-Mechanics MLCC "
        f"catalogue (November 2015), X7R capacitance change of {k.TC_C * 100:g} % over temperature; supply regulator, {REGULATOR_DOCUMENT}.")
    say("")
    say("Front-end resistors and capacitors, each as maker and part number (parts table), catalogue number (parts "
        "specification record) and board references: "
        + "; ".join(f"{maker} {number} ({catalogue}: {', '.join(references)})"
                    for maker, number, catalogue, references in k.FRONT_END_PARTS) + ".")
    say("")
    say("## Settings every verdict depends on")
    say("")
    say("| Setting | Value |")
    say("|---|---|")
    clock, fastest = chosen["converter_clock_nominal_hz"] / 1e6, chosen["converter_clock_max_hz"] / 1e6
    cycles = f"{chosen['sampling_time_cycles']:g}"
    offered = ("the longest the part offers" if chosen["sampling_time_is_longest"]
               else f"one of the times the part offers, the longest being {max(SAMPLING_TIMES):g}")
    say(f"| Input mode and resolution | {chosen['input_mode']}, {chosen['resolution_bits_configured']} bit |")
    say(f"| Oversampling and averaging | {chosen['oversampling']}, {chosen['averaging']} |")
    say(f"| Converter (analogue) clock | {clock:g} MHz nominal, never above {fastest:g} MHz |")
    say(f"| Sampling time | {cycles} converter clock cycles, {offered} (Tables 77 and 174) |")
    say(f"| Acquisition time (sampling window) | at least {window * 1e6:.2f} us: {cycles} cycles at the fastest clock, "
        f"{fastest:g} MHz |")
    say(f"| Conversion time | tS + 0.5 + {chosen['resolution_bits_configured']}/2 cycles = {conversion * 1e6:.1f} us at {clock:g} MHz; "
        f"{len(channels)} channels in turn take {len(channels) * conversion * 1e3:.2f} ms on one converter |")
    say(f"| Shortest repeat interval of one pin | {chosen['repeat_interval_min_s'] * 1e3:g} ms between the starts of two samples of the "
        "same pin, by any converter. The verdicts require this; the record makes no claim that any firmware keeps it |")
    say(f"| Conversion ordering | {chosen['conversion_ordering']} |")
    say(f"| Discarded conversion, wait before sampling | {chosen['discarded_conversion']}, {chosen['wait_before_sampling']} |")
    say(f"| BOOST | rev Y: BOOST bit {chosen['boost_rev_y']} (clock at most {chosen['boost_limit_rev_y_hz'] / 1e6:g} MHz); "
        f"rev V: BOOST = {chosen['boost_rev_v']} (clock at most {chosen['boost_limit_rev_v_hz'] / 1e6:g} MHz). "
        f"{boost_supply_limit('Y')} |")
    say(f"| I/O analog switch voltage booster | {chosen['io_analog_switch_booster']} (BOOSTEN, a condition of Table 78, footnote 4) |")
    say(f"| Voltage reference buffer | {chosen['voltage_reference_buffer']} |")
    say(f"| Converter calibration | the part's internal calibration {chosen['internal_calibration']} (Table 78 footnote 2, Table 176 footnote 2) |")
    say("")
    say(f"The clock is reached from the board's {chosen['converter_clock_source_hz'] / 1e6:g} MHz crystal as the asynchronous "
        f"converter clock (per_ck sourced from the external oscillator) with a prescaler of {chosen['prescaler_rev_y']} on "
        f"silicon revision Y and of {chosen['prescaler_rev_v']} on revision V, which divides the clock by {FIXED_DIVIDER['V']} "
        "once more by itself (ST's STM32H7 HAL, `ADC_ConfigureBoostMode`). The sampling time is "
        f"`{chosen['sampling_time_hal_name']}` there.")
    say("")
    say("## Noise-limited effective resolution")
    say("")
    say("The datasheet publishes the converter's noise as a signal-to-noise ratio (SNR). Every published figure "
        "is **typical only**; the maker guarantees no minimum.")
    say("")
    say("A published figure applies to a silicon revision when the maker gives it for that revision at the "
        "configured resolution and input mode. Where the maker publishes figures for a revision at more than one "
        "BOOST setting, the one for the setting the firmware configures is taken, since the setting follows from "
        "the converter clock and a setting the clock never selects is not a condition of the board. Where the "
        "figures that so apply differ between silicon revisions, the coarser resolution is stated. Each condition "
        "the maker states for a used figure that this board or these settings do not meet is named beside it, and "
        "is a limit of the result.")
    say("")
    say("| Silicon revision | Table | Bits | Input mode | SNR (dB, typ) | Conditions the maker states | This board and these settings |")
    say("|---|---|---|---|---|---|---|")
    applying, _ = applicable_figures({revision: chosen["boost_rev_" + revision.lower()] for revision in REVISIONS},
                                     chosen["input_mode"], chosen["resolution_bits_configured"], NOISE_FIGURES)
    for figure in NOISE_FIGURES:
        if figure in applying:
            status = condition_status(figure, chosen)
        elif figure["bits"] != chosen["resolution_bits_configured"]:
            status = "not used: other resolution"
        elif figure["mode"] != chosen["input_mode"]:
            status = "not used: other input mode"
        else:
            status = ("not used: the revision's figure for the configured BOOST setting "
                      f"({chosen['boost_rev_' + figure['revision'].lower()]}) is taken")
        say(f"| {figure['revision']} | {figure['table']}, {figure['notes']} | {figure['bits']} | {figure['mode']} | "
            f"{figure['snr_db']:g} | {stated_conditions(figure)} | {status} |")
    say("")
    if stated is None:
        say("No resolution is stated: see Findings.")
    else:
        figure = stated["figure"]
        ratio = 10 ** (figure["snr_db"] / 20)
        say(f"The board may carry either revision, so the **coarser** applying figure is stated, with the limits named beside it above: {figure['snr_db']:g} dB "
            f"({figure['table']}), at VREF+ = {VREF} V. Noise alone, counting {counted_toward_resolution(chosen)}:")
        say("")
        say(f"- full-scale sine, RMS = VREF+ / (2 x sqrt 2) = {VREF} / 2.82843 = {VREF / (2 * math.sqrt(2)):.5f} V")
        say(f"- RMS noise = {VREF / (2 * math.sqrt(2)):.5f} V / 10^({figure['snr_db']:g}/20) = "
            f"{VREF / (2 * math.sqrt(2)):.5f} / {ratio:.1f} = {uv(stated['noise_v_rms'])} uV")
        say(f"- **one step = the RMS noise = {uv(stated['step_v'])} uV**")
        say(f"- **effective resolution = log2({VREF} V / {uv(stated['step_v'])} uV) = {stated['bits']:.2f} bits** "
            f"(the ideal {chosen['resolution_bits_configured']}-bit count is {uv(VREF / 2 ** chosen['resolution_bits_configured'])} uV)")
        say("")
        say("It is the same for every channel. It is fixed by the datasheet and the settings above, and does not depend "
            "on the settling error.")
    say("")
    say("### What else bears on the figures")
    say("")
    say("| Matter | The datasheet's | This board and these settings |")
    say("|---|---|---|")
    say(f"| Supply and reference | stated with each figure above | VDDA from a {BOARD_SUPPLY_V[0]:g} V linear regulator "
        f"({REGULATOR}, {REGULATOR_PART}; at most {BOARD_SUPPLY_V[1]:g} V, the top of its maker's output range), VREF+ tied to it through "
        f"the 0 ohm link {REFERENCE_LINK} |")
    say(f"| Reference buffer | external reference voltage; the tables name no use of the internal buffer | {chosen['voltage_reference_buffer']} |")
    say(f"| Input mode | single-ended and differential published apart | {chosen['input_mode']} |")
    board_package = f"{chosen['package_family']}{chosen['package_pins']}"
    if not any(chosen["package_family"].endswith(figure["conditions"]["package"]) for figure in NOISE_FIGURES):
        board_package += f". **Limit**: no {chosen['package_family']} figure is published"
    say("| Package | figures characterised on BGA packages; \"the values for LQFP packages might differ\" (Table 78 footnote 1, "
        f"Table 176 footnote 1) | {board_package} |")
    say("| Silicon revision | Table 78 is revision Y, Table 176 revision V | not fixed by the order; both read, coarser stated |")
    say("| Statistic | typical | **limit**: no maximum noise is published |")
    if stated is not None and any((f["revision"], f["mode"], f["conditions"]["boost"]) == ENOB_PRINTED[:3] for f in applying):
        say(f"| Effective number of bits (ENOB) | Table 78 prints {ENOB_PRINTED[3]} bits for revision {ENOB_PRINTED[0]}, "
            f"{ENOB_PRINTED[1]}, BOOST {ENOB_PRINTED[2]} | the {stated['bits']:.2f} bits stated here are the RMS-noise "
            "effective resolution, log2(full scale / RMS noise), and are **not an ENOB** |")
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
        "node and a bottom resistor from that node to ground; the burden positions beside the bottom resistors "
        f"({', '.join(BURDENS)}) are not fitted.")
    say("")
    say(f"Resistors are {k.TOL_R * 100:g} % and {k.TCR * 1e6:g} ppm/degC over {k.T_REF:g} to {k.T_HOT:g} degC (highest value "
        f"x{k.R_HI:.4f}); capacitors {k.TOL_C * 100:g} % and X7R {k.TC_C * 100:g} % (x{k.C_LO:.3f} to x{k.C_HI:.3f}). Source resistance is highest with the **sensor open**: for a thermistor "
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
    say(dc_bias_limit(channels, k, window, stated))
    say("")
    divider = divider_node_note(channels, k, window)
    if divider:
        say(divider)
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
        f"T = {chosen['repeat_interval_min_s'] * 1e3:g} ms apart, so their sum is at most kick(C_min) x q / (1 - q) with q = exp(-T / tau(C_max)), "
        "which takes the largest kick with the slowest decay. It holds for any history of other channels in between.")
    say("")
    say("The sampling capacitor itself reaches the voltage of the filter capacitor through the converter's input "
        f"switch far within the window: Table 175 (rev V) gives {TABLE_175_MIN_S * 1e9:g} ns for 16 bits from a "
        f"{TABLE_175_SOURCE_OHM} ohm source on a slow channel (the longest of its channel kinds), "
        f"{window / TABLE_175_MIN_S:.0f} times shorter than the window. A window shorter than that figure is refused. "
        f"**Limit**: the table is for revision V only, its footnote 2 gives the data as valid at up to "
        f"{TABLE_175_TJ_C} degC with a {TABLE_175_BOARD_CAP_F * 1e12:g} pF PCB capacitor and VDDA = "
        f"{TABLE_175_VDDA_V:g} V, which are not this board's conditions, and the switch resistance itself is not "
        "published here.")
    say("")
    say(input_impedance_limit(channels, k))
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
        say(f"None. Every channel passes under the settings above, its resolution counting {counted_toward_resolution(chosen)}.")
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
    front_end = load_module(root, CONSTANTS, "converter_front_end_constants")
    parts = load_module(root, PARTS_TABLE, "converter_front_end_parts")
    cells = front_end.converter_cells(parts)
    references = tuple(reference for cell in cells for reference in cell["refs"])
    constants = with_board(front_end, read_board_parts(os.path.join(root, PARTS_RECORD), references))
    constants.FRONT_END_PARTS = front_end_parts(cells, constants.CATALOGUE)
    inputs, problems = read_map(os.path.join(root, INPUT_MAP))
    if problems:
        raise Uninspectable("\n".join(problems))
    entries = read_allocation(os.path.join(root, ALLOCATION))
    wired = wired_channels(entries, inputs, cells)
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
