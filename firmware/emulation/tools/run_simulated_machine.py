#!/usr/bin/env python3
"""Run the machine simulated: the target build's own artefact, free-running in the
emulator at the host's pace with the plant coupled, and a panel driven by text
commands on standard input.

Builds the target environment, hands the emulator the artefact that build wrote,
and runs it until the `stop` command or the end of the commands. State is written
to standard output, one JSON object to a line, or as text with --format text. The
commands and the line fields are described in firmware/emulation/README.md.

Exits zero after a stop, and non-zero when the build, the records, the emulator or
a peripheral model fails.
"""

import argparse
import hashlib
import json
import math
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))

import build_plant_library  # noqa: E402
import mains_plant  # noqa: E402
import provision  # noqa: E402
import register_map  # noqa: E402
import run_closed_loop_check as closed_loop  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_mains_check as mains  # noqa: E402
import simulated_channels  # noqa: E402

SCRIPT_TEMPLATE = os.path.join(base.EMULATION_DIR, "scripts", "simulated_machine.resc.in")
CONTROLLER = os.path.join(base.EMULATION_DIR, "scripts", "simulated_machine.py")
#: The start of the name of the directory, in the build directory, that holds one
#: run's own files for as long as it runs.
RUN_PREFIX = "simulated_machine-"

#: The simulated supply, and what the machine draws from it with every load off.
SUPPLY_VOLTS_RMS = 230.0
IDLE_AMPS_RMS = 0.055
SUPPLY_HZ = 50.0
#: The supply the thermoblocks' declared element powers are stated at.
ELEMENT_REFERENCE_VOLTS = 230.0
#: The declared power of each element, in the plant's element order.
ELEMENT_POWERS = ("brew.heater_power_w", "steam.heater_power_w")
#: The record channel of each element's drive, in the same order.
HEATER_CHANNELS = ("heat_c_drv", "heat_s_drv")

#: The instructions the emulated core executes in a second of simulated time, in
#: millions. The part's core runs at 64 MHz here; the figure is set below that so
#: a laptop keeps pace while the serial port's model answers in Python, and far
#: enough above what the firmware needs that it takes every mains sample. The
#: emulation tier says nothing about the target's timing either way.
PERFORMANCE_MIPS = 32
#: How often the emulator synchronises its time sources, in seconds of simulated
#: time. One machine has nothing to be kept in step with.
GLOBAL_QUANTUM_S = "0.001"


#: How long the emulator may take to load the machine and connect.
START_TIMEOUT_S = 120.0
#: How long it may take to say it is ready, or to answer a command, before the
#: run is failed as wedged.
REPLY_TIMEOUT_S = 120.0
#: How long the emulator may take to end once told, before it is killed.
CLOSE_WAIT_S = 20.0

TRUTH_LABEL = "the simulator's own figures, which the firmware does not see"

#: The indication table the panel is read against.
INDICATION_TABLE = os.path.join(base.FIRMWARE_DIR, "params", "indication.declaration")
#: How far a lit or dark stretch of an indicator may be from a rhythm's time and
#: still be read as it, in seconds: the decode window's 10 ms either side of an
#: edge, and the emulator's own timing, with room.
RHYTHM_TOLERANCE_S = 0.03


class Refused(Exception):
    """A command that is answered with a refusal and changes nothing."""


class SimulationFailed(RuntimeError):
    """The simulated machine could not be started, or failed while running."""


def read_indication_table(path=INDICATION_TABLE):
    """({condition: (keys, rhythm)}, {rhythm: (on_s, off_s)}) of the indication
    table's entries and rhythms, as the firmware's loader reads them."""
    fields = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            name, sign, value = line.partition("=")
            if sign and not line.lstrip().startswith("#"):
                fields[name.strip()] = value.strip()
    rhythms = {}
    for name, value in fields.items():
        parts = name.split(".")
        if len(parts) == 3 and parts[0] == "rhythm" and parts[2] == "on":
            rhythms[parts[1]] = (int(value.split()[0]) / 1000.0,
                                 int(fields["rhythm.%s.off" % parts[1]].split()[0]) / 1000.0)
    entries = {}
    for name, value in fields.items():
        parts = name.split(".")
        if len(parts) == 3 and parts[0] == "entry" and parts[2] == "keys":
            entries[parts[1]] = (frozenset(key.strip() for key in value.split(",")),
                                 fields["entry.%s.rhythm" % parts[1]])
    return entries, rhythms


class ConditionDecoder(object):
    """The indication-table condition the panel's pins show, read from the state
    lines alone: which keys are lit and the rhythm each has been seen to keep.

    A rhythm is told from the lit and dark times of the key, so a condition is
    named only once its keys have been seen for long enough to tell the rhythm
    from the others: a key held lit longer than the longest flash's lit time is
    steady, and a flash is read from its last lit and dark times, which must
    agree with one rhythm and with the stretch it is in. Until then, and when no
    entry has these keys and this rhythm, the condition is None."""

    def __init__(self, entries, rhythms):
        self.entries = entries
        self.rhythms = rhythms
        self.keys = sorted(set().union(*(keys for keys, _ in entries.values())))
        self._since = {}
        self._lit = {}
        self._done = dict((key, []) for key in self.keys)

    def observe(self, indicators, at_s):
        """Take the indicators as shown at `at_s`, in the order the lines arrive."""
        for key in self.keys:
            lit = bool(indicators.get(key))
            if key not in self._lit:
                self._lit[key] = lit
                self._since[key] = at_s
            elif lit != self._lit[key]:
                self._done[key] = (self._done[key] + [(self._lit[key], at_s - self._since[key])])[-2:]
                self._lit[key] = lit
                self._since[key] = at_s

    def _rhythm_of(self, key, at_s):
        """The name of the rhythm the key is keeping at `at_s`, or None."""
        tolerance = RHYTHM_TOLERANCE_S
        elapsed = at_s - self._since[key]
        lit = self._lit[key]
        flashes = [(name, on, off) for name, (on, off) in self.rhythms.items() if off > 0]
        steady = [name for name, (on, off) in self.rhythms.items() if off == 0]
        if lit and steady and elapsed > max([on for _, on, _ in flashes] or [0]) + tolerance:
            return steady[0]
        lit_for = [t for was_lit, t in self._done[key] if was_lit]
        dark_for = [t for was_lit, t in self._done[key] if not was_lit]
        if not lit_for or not dark_for:
            return None
        for name, on, off in flashes:
            if (abs(lit_for[-1] - on) <= tolerance + 0.01 and abs(dark_for[-1] - off) <= tolerance
                    and elapsed <= (on + 0.01 if lit else off) + tolerance):
                return name
        return None

    def read(self, at_s):
        """The condition shown at `at_s`, as the table words it, or None."""
        active = {}
        for key in self.keys:
            rhythm = self._rhythm_of(key, at_s)
            if rhythm is not None:
                active[key] = rhythm
            elif self._lit[key]:
                return None
        rhythms = set(active.values())
        if len(rhythms) != 1:
            return None
        for name, (keys, rhythm) in self.entries.items():
            if keys == frozenset(active) and rhythm in rhythms:
                return name
        return None


class CommandLoop(object):
    """The panel's commands. A handler takes the words after the command's name
    and returns the line to put to the emulator, or raises Refused. A further
    command is registered here rather than read anywhere else."""

    def __init__(self, key_names):
        self.key_names = tuple(key_names)
        self.commands = {}
        self.register("press", lambda words: self._key("press", words))
        self.register("release", lambda words: self._key("release", words))
        self.register("report", lambda words: self._bare("report", words))
        self.register("stop", lambda words: self._bare("stop", words))
        self.register("inject", lambda words: self._failure("inject", words))
        self.register("clear", lambda words: self._failure("clear", words))
        self.register("mains", self._mains)
        self.register("drive", self._drive)
        self.register("flash", self._flash)

    def register(self, name, handler):
        self.commands[name] = handler

    def _key(self, command, words):
        if len(words) != 1:
            raise Refused("%s takes one key name, one of %s"
                          % (command, " ".join(self.key_names)))
        if words[0] not in self.key_names:
            raise Refused("unknown key name %s; the keys are %s"
                          % (words[0], " ".join(self.key_names)))
        return "%s %s" % (command, words[0])

    def _bare(self, command, words):
        if words:
            raise Refused("%s takes nothing after it" % command)
        return command

    def _failure(self, command, words):
        names = " ".join(sorted(mains_plant.INJECTIONS))
        if len(words) != 1:
            raise Refused("%s takes one failure name, one of %s" % (command, names))
        if words[0] not in mains_plant.INJECTIONS:
            raise Refused("unknown failure name %s; the failures are %s" % (words[0], names))
        return "%s %s" % (command, words[0])

    def _mains(self, words):
        if len(words) != 1 or words[0] not in ("on", "off"):
            raise Refused("mains takes on or off")
        return "mains %s" % words[0]

    def _flash(self, words):
        if len(words) != 1:
            raise Refused("flash takes one file name, the file to write bank 2 to")
        path = os.path.abspath(words[0])
        if len(path.split()) != 1 or path != path.strip():
            raise Refused("flash takes a file name with no space in its path, not %s" % path)
        return "flash %s" % path

    def _drive(self, words):
        channels = (simulated_channels.LOAD_CELL_LINES + simulated_channels.MAINS_PRESENCE_LINES
                    + simulated_channels.PROBE_SELECTS + simulated_channels.SPARE_ANALOGUE)
        if len(words) != 2:
            raise Refused("drive takes a channel name and a value, the channel one of %s"
                          % " ".join(channels))
        channel, text = words
        if channel not in channels:
            raise Refused("unknown channel name %s; the channels are %s"
                          % (channel, " ".join(channels)))
        if not (text.isascii() and text.isdigit()) or int(text) > drive_range(channel):
            raise Refused("%s takes a whole number from 0 to %d, not %s"
                          % (channel, drive_range(channel), text))
        return "drive %s %d" % (channel, int(text))

    def handle(self, line):
        words = line.split()
        if not words:
            raise Refused("empty command")
        if words[0] not in self.commands:
            raise Refused("unknown command %s" % words[0])
        return self.commands[words[0]](words[1:])


def parse_message(line):
    """(kind, {name: value}) of one of the emulator's lines. A fail message is the
    one whose value holds spaces, and it is the whole of the rest of the line."""
    kind, _, rest = line.partition(" ")
    if kind == "fail":
        return kind, {"message": rest.partition("=")[2]}
    return kind, dict(part.split("=", 1) for part in rest.split())


def seconds(micros):
    return int(micros) / 1000000.0


def state_record(fields):
    """A state line's object, from the emulator's fields."""
    shows = dict((name, value == "1") for name, value in
                 (part.split(":") for part in fields["shows"].split(",")))
    buzzer = shows.pop("BUZZER")

    def when(name):
        return None if int(fields[name]) < 0 else seconds(fields[name])

    return {
        "type": "state",
        "reason": fields["reason"],
        "sim_s": seconds(fields["sim_us"]),
        "wall_s": seconds(fields["wall_us"]),
        "keys_held": [name for name in fields["keys"].split(",") if name],
        "indicators": shows,
        "buzzer": buzzer,
        "condition": None,
        "simulator_truth": {
            "label": TRUTH_LABEL,
            "brew_temperature_c": round(float(fields["brew_c"]), 3),
            "steam_temperature_c": round(float(fields["steam_c"]), 3),
            "brew_pressure_bar": round(float(fields["brew_bar"]), 3),
            "steam_pressure_bar": round(float(fields["steam_bar"]), 3),
            "supply_voltage_v_rms": SUPPLY_VOLTS_RMS,
            "load_power_contact_closed": fields["contact"] == "1",
            "coffee_heater_current_a_rms": round(float(fields["coffee_a"]), 3),
            "steam_heater_current_a_rms": round(float(fields["steam_a"]), 3),
            "current_a_rms": round(float(fields["current_a"]), 3),
            "proof_of_life_last_edge_s": when("pol_us"),
            "proof_of_life_longest_gap_s": seconds(fields["pol_gap_us"]),
            "proof_of_life_shortest_high_s": when("pol_high_us"),
            "proof_of_life_shortest_low_s": when("pol_low_us"),
            "contact_opened_s": when("opened_us"),
            "contact_opened_by": fields["opened_by"] or None,
            "injected": [name for name in fields["injected"].split(",") if name],
        },
    }


def stopped_record(fields, load_average):
    sim_s = seconds(fields["sim_us"])
    wall_s = seconds(fields["wall_us"])
    return {
        "type": "stopped",
        "sim_s": sim_s,
        "wall_s": wall_s,
        "pace": round(sim_s / wall_s, 5) if wall_s else None,
        "load_average": [round(value, 2) for value in load_average],
        "plant_s": int(fields["plant_ms"]) / 1000.0,
        "plant_steps_refused": int(fields["plant_refused"]),
        "plant_lag_s": int(fields["plant_lag_ms"]) / 1000.0,
        "mains_samples_raised": int(fields["samples_raised"]),
        # The sample periods that had passed when the chip, once the firmware had
        # brought it up, first raised data-ready.
        "mains_first_raised_periods": int(fields["samples_first_raised"]),
        "mains_samples_read": int(fields["samples_read"]),
    }


def as_text(record):
    """One record as a line a person reads, carrying what the JSON line does."""
    kind = record["type"]
    if kind == "started":
        return "started: %s sha256 %s" % (record["artefact"], record["sha256"])
    if kind == "refusal":
        return "refused %r: %s" % (record["command"], record["reason"])
    if kind == "error":
        return "error: %s" % record["message"]
    if kind == "state":
        truth = record["simulator_truth"]
        lit = [name for name, shown in sorted(record["indicators"].items()) if shown]

        def when(value):
            return "never" if value is None else "%.6f s" % value

        return (
            "%s at %.3f s (wall %.3f s): keys held %s; lit %s; buzzer %s; condition %s | %s: brew %.3f C "
            "%.3f bar, steam %.3f C %.3f bar, supply %.1f V, contact %s, coffee heater %.3f A, "
            "steam heater %.3f A, current %.3f A, last proof-of-life edge %s, longest gap "
            "%.6f s, shortest high phase %s, shortest low phase %s, contact opened %s, cause %s, injected %s"
            % (record["reason"], record["sim_s"], record["wall_s"],
               " ".join(record["keys_held"]) or "none", " ".join(lit) or "none",
               "on" if record["buzzer"] else "off", record["condition"] or "none",
               truth["label"],
               truth["brew_temperature_c"], truth["brew_pressure_bar"],
               truth["steam_temperature_c"], truth["steam_pressure_bar"],
               truth["supply_voltage_v_rms"],
               "closed" if truth["load_power_contact_closed"] else "open",
               truth["coffee_heater_current_a_rms"], truth["steam_heater_current_a_rms"],
               truth["current_a_rms"], when(truth["proof_of_life_last_edge_s"]),
               truth["proof_of_life_longest_gap_s"],
               when(truth["proof_of_life_shortest_high_s"]),
               when(truth["proof_of_life_shortest_low_s"]), when(truth["contact_opened_s"]),
               truth["contact_opened_by"] or "none",
               " ".join(truth["injected"]) or "none"))
    return (
        "stopped at %.3f s simulated, %.3f s wall (pace %s, load %s); plant at %.3f s, %d steps "
        "refused, largest lag %.3f s; mains samples raised %d, read %d"
        % (record["sim_s"], record["wall_s"], record["pace"],
           " ".join("%.2f" % value for value in record["load_average"]), record["plant_s"],
           record["plant_steps_refused"], record["plant_lag_s"], record["mains_samples_raised"],
           record["mains_samples_read"]))


def peak_code(rms, chip_channel):
    return int(round(rms * 1000.0 * math.sqrt(2.0) / mains.MILLI_PER_CODE[chip_channel]))


def element_amps(path=closed_loop.PLANT_PARAMETERS, volts=SUPPLY_VOLTS_RMS):
    """Each heater element's current at `volts`, from the resistance its
    thermoblock's declared power gives at the supply it is stated at."""
    powers = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            name, sign, rest = line.partition("=")
            if sign and name.strip() in ELEMENT_POWERS:
                powers[name.strip()] = float(rest.split()[0])
    missing = [name for name in ELEMENT_POWERS if name not in powers]
    if missing:
        raise SimulationFailed("%s declares no %s" % (path, " or ".join(missing)))
    return tuple(volts * powers[name] / ELEMENT_REFERENCE_VOLTS ** 2 for name in ELEMENT_POWERS)


def drive_range(channel):
    """The largest value `drive` takes for a channel with no sensor behind it."""
    if channel in simulated_channels.PROBE_SELECTS:
        return 0xFF
    if channel in simulated_channels.SPARE_ANALOGUE:
        return 0xFFFFFFFF
    return 1


def settings(wiring, svd):
    """What the emulator's side needs: the register writes that wire the models
    to the board, the panel's wiring and the windows it reads back."""
    spi = register_map.model_constants("spi3")
    spi_base = register_map.peripheral_map(svd, "SPI3")[0]
    converter = register_map.model_constants("adc1")
    converter_base = register_map.peripheral_map(svd, "ADC1")[0]
    by_role = dict((entry["role"], entry["pin"]) for entry in wiring
                   if entry["role"] not in ("sensor", "output", "key")
                   + simulated_channels.UNSENSED_ROLES)
    port_d = register_map.model_constants("gpiod")
    port_d_base = register_map.peripheral_map(svd, "GPIOD")[0]
    #: What `drive` does for each channel with no sensor behind it: hold a line
    #: of a panel port's model, or make register writes, None standing for the
    #: value given.
    driven, unsensed = {}, []
    for entry in wiring:
        channel, role = entry["channel"], entry["role"]
        if role in simulated_channels.LINE_ROLES and entry["pin"][0] == "D":
            driven[channel] = ("writes", [
                (port_d_base + port_d["EXTERNAL_BASE"] + 4 * entry["pin"][1], None)])
        elif role in simulated_channels.LINE_ROLES:
            driven[channel] = ("line", tuple(entry["pin"]))
        elif role == "uncommitted_analogue":
            select = (converter_base + converter["SPARE_SELECT"], entry["converter_channel"])
            driven[channel] = ("writes", [select, (converter_base + converter["SPARE_VALUE"], None)])
            unsensed += [select, (converter_base + converter["SPARE_VALUE"], 0)]
        elif role == "uncommitted_select":
            driven[channel] = ("writes", [
                (spi_base + spi["PROBE_VALUE_BASE"] + 4 * entry["probe"], None)])
            unsensed.append((spi_base + spi["PROBE_PIN_BASE"] + 4 * entry["probe"],
                             base.pin_number(entry["pin"])))
    writes = [
        (converter_base + converter["CHANNEL_BASE"] + 4 * entry["converter_input"],
         entry["converter_channel"])
        for entry in wiring if entry["role"] == "sensor"]
    writes += unsensed
    writes += [
        (spi_base + spi["CHIP_SELECT_PIN"], base.pin_number(by_role["mains_select"])),
        (spi_base + spi["CHIP_RESET_PIN"], base.pin_number(by_role["mains_reset"])),
        (spi_base + spi["SOURCE_DRDY_PIN"], base.pin_number(by_role["mains_data_ready"])),
        (spi_base + spi["SOURCE_CURRENT_PEAK"], peak_code(IDLE_AMPS_RMS, mains.CHIP_CURRENT)),
        (spi_base + spi["SOURCE_VOLTAGE_PEAK"], peak_code(SUPPLY_VOLTS_RMS, mains.CHIP_VOLTAGE)),
        (spi_base + spi["SOURCE_MILLIHERTZ"], int(round(SUPPLY_HZ * 1000))),
        # Last: it starts the source.
        (spi_base + spi["SOURCE_PERIOD_US"], int(round(1000000.0 / mains.SAMPLE_RATE_HZ))),
    ]
    heaters = dict((entry["channel"], entry["pin"]) for entry in wiring
                   if entry.get("drive") == "output")
    return {
        "WRITES": writes,
        "DRIVEN": driven,
        "SUPPLY": {
            "hertz": SUPPLY_HZ,
            "volts": SUPPLY_VOLTS_RMS,
            "standing_amps": IDLE_AMPS_RMS,
            "amps": element_amps(),
            "codes_per_volt": 1000.0 / mains.MILLI_PER_CODE[mains.CHIP_VOLTAGE],
            "codes_per_amp": 1000.0 / mains.MILLI_PER_CODE[mains.CHIP_CURRENT],
        },
        "PROOF_OF_LIFE_PIN": tuple(by_role["proof_of_life"]),
        "ZERO_CROSS_PIN": tuple(by_role["zero_cross"]),
        # The coffee element's drive, then the steam element's.
        "HEATER_PINS": [tuple(heaters[channel]) for channel in HEATER_CHANNELS],
        "PANEL": {
            "keys": dict((e["name"], tuple(e["pin"])) for e in wiring if e["role"] == "key"),
            "anode": tuple(by_role["panel_anode"]),
            "buzzer": tuple(by_role["panel_buzzer"]),
            "low_water": tuple(by_role["panel_low_water"]),
        },
        "SOURCE_RAISED": spi_base + spi["SOURCE_RAISED"],
        "SOURCE_FIRST_RAISED": spi_base + spi["SOURCE_FIRST_RAISED"],
        "SAMPLES_READ": spi_base + spi["CHIP_SAMPLES_READ"],
        "CONVERTER_LOG": converter_base + converter["LOG_COUNT"],
        "PERFORMANCE_MIPS": PERFORMANCE_MIPS,
        "GLOBAL_QUANTUM_S": GLOBAL_QUANTUM_S,
    }


class SimulatedMachine(object):
    """One run of the artefact. `events` receives ("message", line) for each line
    from the emulator and ("closed",) when it closes the connection."""

    def __init__(self, artefact, events, peripherals=base.PERIPHERALS, controller=CONTROLLER,
                 emulator=None):
        self.artefact = artefact
        self.events = events
        self.peripherals = peripherals
        self.controller = controller
        self.emulator = emulator
        self.process = None
        self.connection = None
        self.run_dir = None
        self.log_file = None
        self.console_file = None
        self._log_read = 0
        self._unreported = []
        self._closed = False

    def start(self):
        tooling = provision.ensure(quiet=True)
        wiring = simulated_channels.checked_wiring()
        library = build_plant_library.build(closed_loop.PLANT_LIBRARY_BUILD_DIR)
        os.makedirs(base.BUILD_DIR, exist_ok=True)
        self.run_dir = tempfile.mkdtemp(prefix=RUN_PREFIX, dir=base.BUILD_DIR)
        self.log_file = os.path.join(self.run_dir, "simulated_machine.log")
        self.console_file = os.path.join(self.run_dir, "simulated_machine.console")
        platform_file = base.render(
            base.PLATFORM_TEMPLATE, os.path.join(self.run_dir, "simulated_machine.repl"),
            {"PERIPHERALS": self.peripherals})
        length = base.image_span(self.artefact["path"])

        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.2)

        values = settings(wiring, tooling["svd"])
        values.update({"PORT": listener.getsockname()[1], "PERIPHERALS": self.peripherals,
                       "STORE_SYMBOL": "__calibration_store_start",
                       "FAULT_LOG_SYMBOL": "__fault_log_start",
                       "START_LOG_SYMBOL": "__start_log_start",
                       "IMAGE_BASE": base.FLASH_BASE, "IMAGE_LENGTH": length})
        settings_file = os.path.join(self.run_dir, "simulated_machine_settings.py")
        with open(settings_file, "w", encoding="utf-8") as handle:
            handle.write("".join("%s = %r\n" % item for item in sorted(values.items())))
        script_file = base.render(
            SCRIPT_TEMPLATE, os.path.join(self.run_dir, "simulated_machine.resc"),
            {"PLATFORM": platform_file, "ELF": self.artefact["path"], "LOG": self.log_file,
             "SVD": tooling["svd"], "SETTINGS": settings_file, "CONTROLLER": self.controller})

        environment = dict(os.environ)
        environment.update({
            "BREW_STATE_PLANT_LIBRARY": library,
            "BREW_STATE_PLANT_PARAMETERS": closed_loop.PLANT_PARAMETERS,
            "BREW_STATE_EMULATION_PERIPHERALS_DIR": self.peripherals,
        })
        try:
            with open(self.console_file, "w", encoding="utf-8") as console:
                self.process = subprocess.Popen(
                    [self.emulator or tooling["emulator"], "--disable-xwt", "--console",
                     "--hide-log", "--plain", script_file],
                    cwd=base.EMULATION_DIR, env=environment, stdin=subprocess.PIPE, bufsize=0,
                    stdout=console, stderr=subprocess.STDOUT, start_new_session=True)
            # The emulator's console reader never stops at end of input: it queues
            # end marks while the script runs, until the queue overflows and the
            # emulator dies. So its input is a pipe held open for the whole run.
            # The one line on it is read only if the script fails, and ends the
            # emulator then.
            try:
                self.process.stdin.write(b"quit\n")
            except BrokenPipeError:
                pass
        except OSError as error:
            listener.close()
            raise SimulationFailed("the emulator cannot be started: %s" % error)

        try:
            waited = 0.0
            while self.connection is None:
                try:
                    self.connection = listener.accept()[0]
                except socket.timeout:
                    waited += 0.2
                    if self.process.poll() is not None or waited > START_TIMEOUT_S:
                        raise SimulationFailed(
                            "the emulator did not bring the machine up:\n%s" % self.diagnostics())
        finally:
            listener.close()
        self.connection.settimeout(None)
        threading.Thread(target=self._receive, daemon=True).start()
        return hashlib.sha256(
            base.image_of(self.artefact["path"], base.FLASH_BASE, length)).hexdigest()

    def _receive(self):
        try:
            with self.connection.makefile("r", encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    self.events.put(("message", line.rstrip("\r\n")))
        except (OSError, ValueError):
            pass
        self.events.put(("closed",))

    def send(self, line):
        try:
            self.connection.sendall((line + "\n").encode("utf-8"))
        except OSError as error:
            raise SimulationFailed("the emulator is gone: %s" % error)

    def new_errors(self):
        """Error lines the emulator has logged since last asked."""
        if self.log_file is None or not os.path.exists(self.log_file):
            held, self._unreported = self._unreported, []
            return held
        with open(self.log_file, "rb") as handle:
            handle.seek(self._log_read)
            text = handle.read()
        whole = text.rfind(b"\n") + 1
        self._log_read += whole
        return [line for line in text[:whole].decode("utf-8", "replace").splitlines()
                if "[ERROR]" in line]

    def diagnostics(self):
        text = []
        for path in (self.console_file, self.log_file):
            if path is not None and os.path.exists(path):
                with open(path, encoding="utf-8", errors="replace") as handle:
                    text.append(handle.read()[-3000:])
        return "\n".join(text)

    def close(self):
        """End the emulator and everything it started, then remove the run's
        files; errors it logged and has not reported are kept to be asked for."""
        if self._closed:
            return
        self._closed = True
        try:
            self._end_emulator()
        finally:
            if self.run_dir is not None:
                self._unreported = self.new_errors()
                shutil.rmtree(self.run_dir, ignore_errors=True)

    def _end_emulator(self):
        if self.connection is not None:
            # The reading thread's file object keeps the descriptor open through
            # close(); shutting down is what tells the emulator to stop.
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()
        if self.process is None:
            return
        try:
            self.process.wait(timeout=CLOSE_WAIT_S)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        self.process.wait()
        self.process.stdin.close()


def _lines(stream):
    """The stream's lines as they arrive. A stream with a descriptor is read from
    it directly, so that a reader still waiting holds no lock of the stream's when
    the process ends."""
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        yield from iter(stream.readline, b"")
        return
    held = b""
    while True:
        chunk = os.read(descriptor, 4096)
        if not chunk:
            break
        held += chunk
        *whole, held = held.split(b"\n")
        yield from whole
    if held:
        yield held


def _read_commands(stream, events):
    try:
        for line in _lines(stream):
            events.put(("command", line.decode("utf-8", "replace").rstrip("\r\n")))
    except (OSError, ValueError):
        pass
    events.put(("end",))


def check_artefact(artefact):
    """Fail unless the artefact's file is still the one the build wrote."""
    if base.digest_of(artefact["path"]) != artefact["sha256"]:
        raise SimulationFailed("the artefact is not the file the build wrote: it has changed since")


def converse(machine, events, loop, emit, image_sha256, table=INDICATION_TABLE):
    """Pass commands to the emulator one at a time, each after the one before has
    taken effect, and write what comes back, until the run has stopped."""
    decoder = ConditionDecoder(*read_indication_table(table))
    waiting = []
    ended = False
    started = False
    busy = True
    awaited, deadline = "readiness", time.monotonic() + REPLY_TIMEOUT_S
    while True:
        try:
            event = events.get(timeout=0.2)
        except queue.Empty:
            event = None
        errors = machine.new_errors()
        if errors:
            raise SimulationFailed("the emulator reported:\n%s" % "\n".join(errors[:10]))
        if busy and events.empty() and time.monotonic() > deadline:
            raise SimulationFailed("the emulator did not answer %s within %g s:\n%s"
                                   % (awaited, REPLY_TIMEOUT_S, machine.diagnostics()))
        if event is None:
            if machine.process.poll() is not None and events.empty():
                raise SimulationFailed("the emulator exited:\n%s" % machine.diagnostics())
        elif event[0] == "command":
            waiting.append(event[1])
        elif event[0] == "end":
            ended = True
        elif event[0] == "closed":
            raise SimulationFailed("the emulator ended the run:\n%s" % machine.diagnostics())
        else:
            kind, fields = parse_message(event[1])
            if kind == "ready":
                if fields["image_sha256"] != image_sha256:
                    raise SimulationFailed(
                        "the image the emulator holds is not the one the build wrote")
                check_artefact(machine.artefact)
                machine.send("start")
                emit({"type": "started", "artefact": machine.artefact["path"],
                      "sha256": machine.artefact["sha256"]})
                started = True
                busy = False
            elif kind == "ok":
                busy = False
            elif kind == "state":
                record = state_record(fields)
                decoder.observe(record["indicators"], record["sim_s"])
                record["condition"] = decoder.read(record["sim_s"])
                emit(record)
            elif kind == "stopped":
                return stopped_record(fields, os.getloadavg())
            else:
                raise SimulationFailed("the emulator's side failed: %s"
                                       % fields.get("message", event[1]))
        while started and not busy and (waiting or ended):
            line = waiting.pop(0) if waiting else "stop"
            try:
                machine.send(loop.handle(line))
                busy = True
                awaited, deadline = repr(line), time.monotonic() + REPLY_TIMEOUT_S
            except Refused as refusal:
                emit({"type": "refusal", "command": line, "reason": str(refusal)})


def run(commands, output, text=False, pio=base.DEFAULT_PIO, build=base.build_target,
        machine_factory=SimulatedMachine):
    """Build, run and converse until stopped. `commands` is a binary stream of
    command lines; each record is written to `output`. Returns the exit status."""

    def emit(record):
        output.write((as_text(record) if text else json.dumps(record)) + "\n")
        output.flush()

    events = queue.Queue()
    machine = None
    try:
        artefact = build(pio)
        machine = machine_factory(artefact, events)
        image_sha256 = machine.start()
        threading.Thread(target=_read_commands, args=(commands, events), daemon=True).start()
        loop = CommandLoop(name for name, _ in simulated_channels.KEY_NAMES)
        record = converse(machine, events, loop, emit, image_sha256)
        machine.close()
        errors = machine.new_errors()
        if errors:
            raise SimulationFailed("the emulator reported:\n%s" % "\n".join(errors[:10]))
        check_artefact(artefact)
        emit(record)
        if record["plant_steps_refused"]:
            raise SimulationFailed("the plant model refused %d steps"
                                   % record["plant_steps_refused"])
        return 0
    except (SimulationFailed, base.EmulationError, simulated_channels.RecordError,
            provision.RegisterDescriptionRefused, OSError, SystemExit) as error:
        emit({"type": "error", "message": str(error)})
        return 1
    finally:
        if machine is not None:
            machine.close()


def _terminated(signum, frame):
    raise KeyboardInterrupt


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", choices=("json", "text"), default="json",
                        help="how state is written (default: JSON lines)")
    parser.add_argument("--pio", default=base.DEFAULT_PIO,
                        help="the PlatformIO executable that builds the target environment")
    arguments = parser.parse_args(argv)
    # A shell starts a background job with the interrupt ignored, and Python then
    # leaves it ignored, so both signals that end a run are claimed here.
    signal.signal(signal.SIGINT, _terminated)
    signal.signal(signal.SIGTERM, _terminated)
    try:
        return run(sys.stdin.buffer, sys.stdout, text=arguments.format == "text",
                   pio=arguments.pio)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
