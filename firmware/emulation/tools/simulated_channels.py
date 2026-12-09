#!/usr/bin/env python3
"""Where every pin and converter channel of the simulated machine comes from.

The simulated machine models the channels listed here and no others, and the
pin or converter channel of each is read from the boards' own records: the main
board's pin allocation and converter-input records and the heater wall board's
pin allocation record. A channel the records do not name has no wiring, and a
wiring that differs from the records is a fault the runner refuses to start on.

The panel's keys are named by the words the indication declaration uses, in one
table that pins each word to the main board record's key channel. The records
carry no such word: which panel connector pin carries which key is the machine's
connector pinout record's to say, and the table is held to it.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
REPOSITORY = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))

import panel  # noqa: E402
import plant_bridge  # noqa: E402

MAIN_BOARD = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")
PIN_RECORD = os.path.join(MAIN_BOARD, "pin-allocation.yaml")
INPUT_MAP = os.path.join(MAIN_BOARD, "controller-input-map.yaml")
WALL_RECORD = os.path.join(
    REPOSITORY, "hardware", "sunbeam-em7000", "heater-wall-board", "pin-allocation.yaml")
CONNECTOR_PINOUTS = os.path.join(REPOSITORY, "docs", "sunbeam-em7000", "connector-pinouts.md")
PLATFORM = os.path.join(HERE, "..", "platform", "brew_state_stm32h743.repl.in")

#: The panel's keys: the indication declaration's word for each, and the main
#: board record's channel it is.
KEY_NAMES = (("PWR", "key1"), ("MAN", "key2"), ("ONE", "key3"), ("TWO", "key4"), ("PRG", "key5"))
PANEL_CONNECTOR = "J821"

#: The seam's sensor channels behind the converter model's inputs, in the order
#: the model numbers them, which is hw_sensor_channel_t's.
CONVERTER_SENSORS = ("HW_SENSOR_BREW_TEMPERATURE", "HW_SENSOR_STEAM_TEMPERATURE",
                     "HW_SENSOR_BREW_PRESSURE", "HW_SENSOR_STEAM_PRESSURE")

#: actuation_channel_t's enumerators, in its order.
ACTUATION_CHANNELS = ("ACTUATION_CHANNEL_BREW_HEATER", "ACTUATION_CHANNEL_STEAM_HEATER",
                      "ACTUATION_CHANNEL_PUMP", "ACTUATION_CHANNEL_STEAM_PUMP")

#: The ports the emulated machine's description models.
MODELLED_PORTS = ("A", "B", "C", "D", "E")

#: The record channels the models of the mains chip, the panel and the heater
#: outputs stand on.
MAINS_CHIP = {"select": "amc_cs", "data_ready": "amc_drdy", "reset": "amc_reset"}
PANEL = {"anode": "anode_gate", "buzzer": "buzzer", "low_water": "lowwater_k"}

#: The interlock's proof-of-life output and the zero-crossing input, which the
#: simulated supply stands behind.
SUPPLY = {"proof_of_life": "pol_out", "zero_cross": "zc_in"}

#: The serial bus the mains chip's model answers on.
MAINS_BUS = {"clock": "spi3_sck", "data_in": "spi3_miso", "data_out": "spi3_mosi"}

#: What the main board's pin allocation record lists as fitted but not committed:
#: the load cells' lines, the in-stream probes' converter selects and the spare
#: analogue inputs, the two current-sensing headers among them. Each is an input
#: with no sensor behind it, which only a simulator-side command drives.
LOAD_CELL_LINES = ("wt1_data", "wt1_clk", "wt2_data", "wt2_clk")
PROBE_SELECTS = ("pt1_cs", "pt2_cs")
SPARE_ANALOGUE = ("spare_an2", "curr1_an", "curr2_an")
#: The mains-presence inputs the record reserves, held on the same terms.
MAINS_PRESENCE_LINES = ("mains_pres_c", "mains_pres_s")

#: The roles of those channels, and the two of them that are lines of a port.
LINE_ROLES = ("uncommitted_line", "presence_line")
UNSENSED_ROLES = LINE_ROLES + ("uncommitted_select", "uncommitted_analogue")

#: The ports whose models can hold a line at a level from outside.
LINE_PORTS = ("B", "D", "E")

#: The platform's own models that stand for blocks inside the controller, with
#: no line to the board.
INTERNAL_MODELS = ("adc12Common", "dbgmcu", "rcc", "syscfg")

#: Which modelled channels each other model of this project's stands behind.
MODEL_CHANNELS = {
    "adc1": lambda e: e["role"] in ("sensor", "uncommitted_analogue"),
    "tim1": lambda e: str(e.get("drive")).startswith("TIM1_"),
    "gpioPortB": lambda e: e["role"] in PANEL_ROLES + LINE_ROLES and e["pin"][0] == "B",
    "gpioPortD": lambda e: e["pin"][0] == "D" and (
        e.get("drive") == "output" or e["role"] in LINE_ROLES + ("uncommitted_select",)),
    "gpioPortE": lambda e: e["role"] in PANEL_ROLES + LINE_ROLES and e["pin"][0] == "E",
    "spi3": lambda e: e["role"].startswith("mains_") or e["role"] == "uncommitted_select",
}

#: The roles only the panel's port models answer: on another port the machine's
#: description models, the line would never move and would never be decoded.
PANEL_ROLES = ("key",) + tuple("panel_" + role for role in sorted(PANEL))


class RecordError(RuntimeError):
    """A record does not name what the simulated machine models, or names it
    otherwise."""


def _yaml(path):
    import yaml

    try:
        with open(path, encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise RecordError("%s cannot be read: %s" % (path, error))
    if not isinstance(loaded, dict):
        raise RecordError("%s holds no record" % path)
    return loaded


def _entries(path, key):
    entries = _yaml(path).get(key)
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise RecordError("%s lists no %s" % (path, key))
    return entries


def pin_of(text, where):
    matched = re.match(r"^P([A-K])([0-9]{1,2})$", str(text or ""))
    if matched is None or int(matched.group(2)) > 15:
        raise RecordError("%s gives no controller pin for %s" % (where[0], where[1]))
    return (matched.group(1), int(matched.group(2)))


def mains_chip_pins(pin_record=PIN_RECORD):
    """{role of MAINS_CHIP: (port letter, pin number)}, from the pin allocation
    record alone."""
    entries = dict((e.get("channel"), e) for e in _entries(pin_record, "channels"))
    return dict(
        (role, pin_of(entries.get(name, {}).get("controller_pin"), (pin_record, name)))
        for role, name in MAINS_CHIP.items())


class Records(object):
    """The three board records, read once."""

    def __init__(self, pin_record=PIN_RECORD, input_map=INPUT_MAP, wall_record=WALL_RECORD):
        self.pin_record = pin_record
        self.input_map = input_map
        self.wall_record = wall_record
        self.channels = dict(
            (entry.get("channel"), entry) for entry in _entries(pin_record, "channels"))
        self.inputs = dict(
            (entry.get("controller_pin"), entry.get("converter_input"))
            for entry in _entries(input_map, "inputs"))
        self.wall = dict(
            (entry.get("channel"), entry) for entry in _entries(wall_record, "channels"))

    def entry(self, channel):
        if channel not in self.channels:
            raise RecordError("%s names no channel %s" % (self.pin_record, channel))
        return self.channels[channel]

    def pin(self, channel):
        return pin_of(self.entry(channel).get("controller_pin"), (self.pin_record, channel))

    def by_field(self, field, value):
        found = [name for name, entry in self.channels.items() if entry.get(field) == value]
        if len(found) != 1:
            raise RecordError("%s names %d channels with %s %s, and one is needed"
                              % (self.pin_record, len(found), field, value))
        return found[0]

    def converter_channel(self, channel):
        """The converter channel number of a record channel's pin."""
        pin = self.entry(channel).get("controller_pin")
        named = re.match(r"^ADC_CHANNEL_([0-9]+)$", str(self.inputs.get(pin) or ""))
        if named is None:
            raise RecordError("%s gives no converter input for %s, the pin of %s"
                              % (self.input_map, pin, channel))
        return int(named.group(1))

    def heater(self, channel):
        """The main board's channel for a heater drive the wall board's record
        takes across its header."""
        entry = self.wall.get(channel)
        if entry is None or not entry.get("far_channel"):
            raise RecordError("%s takes no channel %s across to the main board"
                              % (self.wall_record, channel))
        return entry["far_channel"]


def wiring(records=None):
    """Every channel the simulated machine models, as the records wire it:
    a list of {"channel", "role", "pin"} with "converter_input" and
    "converter_channel" on a sensor and "drive" on an output."""
    records = records or Records()
    modelled = []

    def add(role, channel, **more):
        entry = {"channel": channel, "role": role, "pin": records.pin(channel)}
        entry.update(more)
        modelled.append(entry)

    for index in sorted(plant_bridge.SENSOR_QUANTITY_BY_CONVERTER_INPUT):
        channel = records.by_field("firmware_sensor", CONVERTER_SENSORS[index])
        add("sensor", channel, converter_input=index,
            converter_channel=records.converter_channel(channel))
    for compare, actuation in sorted(plant_bridge.ACTUATION_CHANNEL_BY_COMPARE.items()):
        add("output", records.by_field("firmware_channel", ACTUATION_CHANNELS[actuation]),
            drive="TIM1_CH%d" % (compare + 1))
    for actuation in plant_bridge.PLAIN_OUTPUT_CHANNELS:
        channel = records.by_field("firmware_channel", ACTUATION_CHANNELS[actuation])
        far = [records.heater(name) for name in records.wall
               if records.wall[name].get("far_channel") == channel]
        if not far:
            raise RecordError("%s takes no drive across for %s" % (records.wall_record, channel))
        add("output", far[0], drive="output")
    for role, channel in sorted(MAINS_CHIP.items()):
        add("mains_" + role, channel)
    for role, channel in sorted(MAINS_BUS.items()):
        add("mains_" + role, channel)
    for role, channel in sorted(SUPPLY.items()):
        add(role, channel)
    for role, channel in sorted(PANEL.items()):
        add("panel_" + role, channel)
    for name, channel in KEY_NAMES:
        add("key", channel, name=name)
    for channel in LOAD_CELL_LINES:
        add("uncommitted_line", channel)
    for channel in MAINS_PRESENCE_LINES:
        add("presence_line", channel)
    for index, channel in enumerate(PROBE_SELECTS):
        add("uncommitted_select", channel, probe=index)
    for channel in SPARE_ANALOGUE:
        add("uncommitted_analogue", channel,
            converter_channel=records.converter_channel(channel))
    return modelled


def interrupt_pins(platform=PLATFORM):
    """The pins the machine's description wires to the external interrupt
    controller, the only ones a data-ready edge can reach the core from."""
    pins = set()
    port = None
    with open(platform, encoding="utf-8") as handle:
        for line in handle:
            declared = re.match(r"^(\S+?):", line)
            if declared:
                port = re.match(r"^gpioPort([A-K])$", declared.group(1))
            routed = re.match(r"^\s+\[([0-9]+)\]\s*->\s*exti@", line)
            if routed and port:
                pins.add((port.group(1), int(routed.group(1))))
    return pins


def wiring_faults(modelled, records=None):
    """What is wrong with a set of modelled channels, as text, one per fault: a
    channel the records do not name, one wired otherwise than they give, or one
    on a pin where no model answers for its role."""
    records = records or Records()
    faults = []
    for entry in modelled:
        channel = entry["channel"]
        try:
            pin = records.pin(channel)
            if tuple(entry["pin"]) != pin:
                faults.append("%s is modelled on P%s%d, and the record gives P%s%d"
                              % ((channel,) + tuple(entry["pin"]) + pin))
            if pin[0] not in MODELLED_PORTS:
                faults.append("%s is on port %s, which the machine does not model"
                              % (channel, pin[0]))
            elif entry["role"] in PANEL_ROLES and pin[0] not in panel.PORTS:
                faults.append("%s is on P%s%d, and no panel model serves port %s"
                              % ((channel,) + pin + (pin[0],)))
            elif entry["role"] in LINE_ROLES and pin[0] not in LINE_PORTS:
                faults.append("%s is on P%s%d, and no model holds a line of port %s"
                              % ((channel,) + pin + (pin[0],)))
            elif entry["role"] in ("mains_data_ready", "zero_cross") and pin not in interrupt_pins():
                faults.append("%s is on P%s%d, which the machine wires to no interrupt"
                              % ((channel,) + pin))
            if "converter_channel" in entry:
                number = records.converter_channel(channel)
                if entry["converter_channel"] != number:
                    faults.append(
                        "%s is modelled on converter channel %d, and the records give %d"
                        % (channel, entry["converter_channel"], number))
            if "drive" in entry:
                recorded = records.entry(channel).get("firmware_drive")
                if entry["drive"] != recorded:
                    faults.append("%s is modelled as driven by %s, and the record gives %s"
                                  % (channel, entry["drive"], recorded))
        except RecordError as error:
            faults.append(str(error))
    return faults


def platform_models(platform=PLATFORM):
    """The names of this project's own models in the machine's description."""
    with open(platform, encoding="utf-8") as handle:
        return re.findall(r"^(\S+?):\s*Python\.PythonPeripheral\b", handle.read(), re.M)


def model_faults(modelled, platform=PLATFORM):
    """A fault for each model in the machine's description that no modelled
    channel stands behind, so that a model cannot be added outside the set."""
    return ["the machine's model %s has no channel in the modelled set" % name
            for name in platform_models(platform)
            if name not in INTERNAL_MODELS
            and not any(MODEL_CHANNELS.get(name, lambda e: False)(e) for e in modelled)]


def panel_pin_words(path=CONNECTOR_PINOUTS):
    """{key word: panel connector pin} from the connector pinout record's pin
    map, whose rows read "| 3 | `PWR` group: ..."."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise RecordError("%s cannot be read: %s" % (path, error))
    words = {}
    for pin, word in re.findall(r"^\|\s*([0-9]+)\s*\|\s*`([A-Z]+)`\s+group:", text, re.M):
        if word in words and words[word] != pin:
            raise RecordError("%s puts %s on two pins" % (path, word))
        words[word] = pin
    if not words:
        raise RecordError("%s holds no panel pin map" % path)
    return words


def key_name_faults(table=KEY_NAMES, records=None, pinouts=CONNECTOR_PINOUTS):
    """What is wrong with the key name table: a word pinned to a channel other
    than the one the panel connector pin gives it, or a word or key left out."""
    records = records or Records()
    words = panel_pin_words(pinouts)
    faults = []
    names = [name for name, _ in table]
    channels = [channel for _, channel in table]
    for word in sorted(set(words) - set(names)):
        faults.append("the panel pin map names %s, and the name table does not" % word)
    for repeated in sorted(set(n for n in names if names.count(n) > 1)):
        faults.append("the name table names %s twice" % repeated)
    for repeated in sorted(set(c for c in channels if channels.count(c) > 1)):
        faults.append("the name table pins two names to %s" % repeated)
    for name, channel in table:
        if name not in words:
            faults.append("the panel pin map names no key %s" % name)
            continue
        entry = records.channels.get(channel)
        if entry is None:
            faults.append("%s names no channel %s" % (records.pin_record, channel))
        elif (entry.get("connector"), str(entry.get("connector_pin"))) != (
                PANEL_CONNECTOR, words[name]):
            faults.append("%s is pinned to %s, on %s pin %s, and the panel pin map puts %s "
                          "on pin %s" % (name, channel, entry.get("connector"),
                                         entry.get("connector_pin"), name, words[name]))
    return faults


def checked_wiring(records=None, pinouts=CONNECTOR_PINOUTS, platform=PLATFORM):
    """The wiring, once it and the key name table are held to the records."""
    records = records or Records()
    modelled = wiring(records)
    faults = (wiring_faults(modelled, records) + model_faults(modelled, platform)
              + key_name_faults(KEY_NAMES, records, pinouts))
    if faults:
        raise RecordError("the simulated machine's channels differ from the records:\n  %s"
                          % "\n  ".join(faults))
    return modelled
