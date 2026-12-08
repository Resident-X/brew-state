#!/usr/bin/env python3
"""Build the target artefact, run it under emulation, and report what happened.

This module runs the check and gathers findings. It decides nothing: the
assertions live in the suite beside it, so that the thing producing the evidence
and the thing judging it are not the same thing. Run directly it prints the
findings and exits zero if the run completed, which is a different question from
whether the findings are the right ones.

The artefact is the target build's own output and nothing else. The path is
derived from the project rather than accepted as an argument, the build that
produces it is run here, and its digest is taken immediately afterwards and
again after the emulator has finished with it -- so a run against a stale copy,
a copy from another environment, or a file swapped mid-run is a run that fails
rather than one that quietly reports about the wrong binary.
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EMULATION_DIR = os.path.abspath(os.path.join(HERE, ".."))
FIRMWARE_DIR = os.path.abspath(os.path.join(EMULATION_DIR, ".."))

sys.path.insert(0, HERE)

import provision  # noqa: E402  (path is set immediately above)
import register_map  # noqa: E402
import seam_channels  # noqa: E402

# The environment whose artefact is the one that would be flashed, and the file
# that environment's build writes. Held here rather than passed in, because a
# check that can be pointed at another artefact is not a check about this one.
TARGET_ENVIRONMENT = "stm32"
TARGET_ARTEFACT = os.path.join(
    FIRMWARE_DIR, ".pio", "build", TARGET_ENVIRONMENT, "firmware.elf")

BUILD_DIR = os.path.join(FIRMWARE_DIR, ".pio", "build", TARGET_ENVIRONMENT, "emulation")

PLATFORM_TEMPLATE = os.path.join(EMULATION_DIR, "platform", "brew_state_stm32h743.repl.in")
SCRIPT_TEMPLATE = os.path.join(EMULATION_DIR, "scripts", "emulation_check.resc.in")
EXERCISE = os.path.join(EMULATION_DIR, "scripts", "exercise.py")
STRAY_STORES = os.path.join(EMULATION_DIR, "scripts", "stray_stores.py")
PERIPHERALS = os.path.join(EMULATION_DIR, "peripherals")
# Where the panel ports' models import their shared module from, in any run of
# the emulator started from this tier's tooling.
os.environ.setdefault("BREW_STATE_PANEL_MODEL_DIR", PERIPHERALS)

DEFAULT_PIO = os.path.expanduser(os.environ.get("PIO", "~/.platformio/penv/bin/pio"))


class EmulationError(RuntimeError):
    """The run did not get far enough to have findings."""


def digest_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def build_target(pio=DEFAULT_PIO):
    """Build the target environment and return the digest of what it wrote."""
    before = os.path.getmtime(TARGET_ARTEFACT) if os.path.exists(TARGET_ARTEFACT) else None
    completed = subprocess.run(
        [pio, "run", "-e", TARGET_ENVIRONMENT],
        cwd=FIRMWARE_DIR, capture_output=True, text=True)
    if completed.returncode != 0:
        raise EmulationError(
            "the target build failed, so there is no artefact to emulate:\n%s\n%s"
            % (completed.stdout[-4000:], completed.stderr[-4000:]))
    if not os.path.exists(TARGET_ARTEFACT):
        raise EmulationError(
            "the target build reported success but wrote no %s" % TARGET_ARTEFACT)
    return {
        "path": TARGET_ARTEFACT,
        "sha256": digest_of(TARGET_ARTEFACT),
        "rebuilt": before != os.path.getmtime(TARGET_ARTEFACT),
    }


def render(template_path, destination, substitutions):
    with open(template_path, encoding="utf-8") as handle:
        text = handle.read()
    for token, value in substitutions.items():
        text = text.replace("{{%s}}" % token, value)
    remaining = [t for t in ("{{",) if t in text]
    if remaining:
        raise EmulationError("%s still holds an unfilled placeholder" % template_path)
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    with open(destination, "w", encoding="utf-8") as handle:
        handle.write(text)
    return destination


#: The main board's pin allocation record, which names the mains measurement
#: chip's select, data-ready and reset pins, and the record's names for them.
PIN_RECORD = os.path.abspath(os.path.join(
    FIRMWARE_DIR, "..", "hardware", "sunbeam-em7000", "main-board", "pin-allocation.yaml"))
MAINS_CHIP_PINS = {"select": "amc_cs", "data_ready": "amc_drdy", "reset": "amc_reset"}


def mains_chip_pins(record=PIN_RECORD):
    """{"select" | "data_ready" | "reset": (port letter, pin number)} for the mains
    measurement chip, as the board's pin allocation record gives them."""
    import yaml

    with open(record, encoding="utf-8") as handle:
        channels = yaml.safe_load(handle).get("channels") or []
    by_name = dict((entry.get("channel"), entry.get("controller_pin")) for entry in channels)
    pins = {}
    for role, name in MAINS_CHIP_PINS.items():
        pin = by_name.get(name)
        matched = re.match(r"^P([A-K])([0-9]{1,2})$", str(pin or ""))
        if matched is None:
            raise EmulationError("%s gives no controller pin for %s" % (record, name))
        pins[role] = (matched.group(1), int(matched.group(2)))
    return pins


def pin_number(pin):
    """A pin as the port models number it: port number times 16 plus the pin."""
    return (ord(pin[0]) - ord("A")) * 16 + pin[1]


def mains_chip_commands(pins=None):
    """The emulator commands telling the serial port's model which pins the mains
    measurement chip's select and reset lines are on."""
    pins = pins or mains_chip_pins()
    model = register_map.model_constants("spi3")
    base = register_map.source_constants(EXERCISE)["SPI3_BASE"]
    return "\n".join([
        "sysbus WriteDoubleWord 0x%X %d" % (base + model["CHIP_SELECT_PIN"],
                                            pin_number(pins["select"])),
        "sysbus WriteDoubleWord 0x%X %d" % (base + model["CHIP_RESET_PIN"],
                                            pin_number(pins["reset"])),
    ])


def channel_map_commands(source=seam_channels.CONVERTER_TABLE_SOURCE):
    """The emulator commands telling the converter model which converter channel
    each of its inputs is wired to, taken from the table the seam itself
    declares.
    """
    harness = register_map.source_constants(EXERCISE)
    model = register_map.model_constants("adc1")
    commands = []
    for index, number in sorted(seam_channels.converter_inputs(source).items()):
        if index >= model["PORT_INPUTS"]:
            raise EmulationError(
                "%s wires sensor channel %d, and the converter model holds only %d inputs"
                % (source, index, model["PORT_INPUTS"]))
        commands.append("sysbus WriteDoubleWord 0x%X %d" % (
            harness["ADC1_BASE"] + model["CHANNEL_BASE"] + 4 * index, number))
    return "\n".join(commands)


def machine_setup_commands(source=seam_channels.CONVERTER_TABLE_SOURCE):
    """Every command that wires the machine's models to the board before the
    artefact runs: the converter channel each converter input is, and the pins
    the mains measurement chip is on."""
    return "\n".join([channel_map_commands(source), mains_chip_commands()])


#: The peripherals of the machine whose every access by the artefact is held to
#: the offsets the part declares, as the platform description names them and as
#: the part's register description does.
CHECKED_PERIPHERALS = {
    "adc1": "ADC1",
    "adc12Common": "ADC12_Common",
    "tim1": "TIM1",
    "spi3": "SPI3",
    "rcc": "RCC",
    "syscfg": "SYSCFG",
    "exti": "EXTI",
    "gpioPortA": "GPIOA",
    "gpioPortB": "GPIOB",
    "gpioPortC": "GPIOC",
    "gpioPortD": "GPIOD",
    "gpioPortE": "GPIOE",
    "flashController": "Flash",
    "fmcBank1Control": "FMC",
}

#: The checked peripherals the artefact does not yet touch: the panel's two ports,
#: which are on the machine for the simulated panel to press keys at and read
#: indicators from. An access to one is held to the part's offsets like any other.
UNDRIVEN_PERIPHERALS = ("gpioPortB", "gpioPortE")

#: The debug block is not in the part's register description, so the one
#: register modelled of it is declared here: the identity register, from the
#: reference manual's debug chapter.
DEBUG_PERIPHERAL = "dbgmcu"
DEBUG_OFFSETS = frozenset(range(4))


def access_log_commands():
    return "\n".join(
        "sysbus LogPeripheralAccess sysbus.%s true" % name
        for name in sorted(list(CHECKED_PERIPHERALS) + [DEBUG_PERIPHERAL]))


#: The part's two banks of flash, and where its memory map leaves flash for RAM.
FLASH_BASE = 0x08000000
FLASH_BYTES = 0x200000
RAM_BASE = 0x20000000


def image_of(elf_path, base, length):
    """The bytes the emulator will hold in `length` bytes of flash from `base`.

    Assembled from the artefact's own loadable segments, at the addresses the
    loader places them, so it can be compared against what the emulator reports
    having in memory. This is the host side of the binary-identity question:
    both sides are derived from the same file, by different routes.
    """
    image = bytearray(length)
    for physical, contents in load_segments(elf_path):
        start = physical - base
        # A segment reaching past the window gives it the part that lies inside.
        first, last = max(start, 0), min(start + len(contents), length)
        if first < last:
            image[first:last] = contents[first - start:last - start]
    return bytes(image)


def image_span(elf_path, base=FLASH_BASE, length=FLASH_BYTES):
    """How many bytes from `base` the artefact's flash segments occupy.

    Taken from where the segments end, not from what they hold: a segment ending
    in zero bytes is loaded to its end like any other. A flash segment reaching
    past `length` is refused, so that no comparison covers only part of the image.
    """
    span = 0
    for physical, contents in load_segments(elf_path):
        if base <= physical < RAM_BASE:
            end = physical - base + len(contents)
            if end > length:
                raise EmulationError(
                    "%s loads to 0x%08X, past the %d bytes of flash at 0x%08X"
                    % (elf_path, base + end, length, base))
            span = max(span, end)
    if not span:
        raise EmulationError("%s loads nothing at 0x%08X" % (elf_path, base))
    return span


#: Where a script that reports the loaded image is told how far to read.
IMAGE_LENGTH_VARIABLE = "BREW_STATE_IMAGE_LENGTH"


def image_environment(elf_path):
    """The emulator's environment for a run that reports the image it loaded."""
    environment = dict(os.environ)
    environment[IMAGE_LENGTH_VARIABLE] = str(image_span(elf_path))
    return environment


def expected_image_digest(elf_path, reported):
    """The digest the emulator's `reported` image has to carry.

    Over the artefact's whole span, whatever the run says it read: a run that
    read any other range has compared something else and is refused.
    """
    length = image_span(elf_path)
    if (reported["base"], reported["length"]) != (FLASH_BASE, length):
        raise EmulationError(
            "the run compared %d bytes from 0x%08X, but %s occupies %d bytes from 0x%08X"
            % (reported["length"], reported["base"], elf_path, length, FLASH_BASE))
    return fnv1a64(image_of(elf_path, FLASH_BASE, length))


def load_segments(elf_path):
    """(physical address, bytes) of each loadable segment the artefact holds."""
    with open(elf_path, "rb") as handle:
        data = handle.read()
    if data[:4] != b"\x7fELF":
        raise EmulationError("%s is not an ELF file" % elf_path)
    if data[4] != 1 or data[5] != 1:
        raise EmulationError("%s is not a little-endian 32-bit ELF file" % elf_path)

    def word(offset, size):
        return int.from_bytes(data[offset:offset + size], "little")

    program_header_offset = word(0x1C, 4)
    program_header_size = word(0x2A, 2)
    program_header_count = word(0x2C, 2)
    for index in range(program_header_count):
        entry = program_header_offset + index * program_header_size
        if word(entry, 4) != 1:  # PT_LOAD
            continue
        file_offset = word(entry + 0x04, 4)
        physical = word(entry + 0x0C, 4)
        file_size = word(entry + 0x10, 4)
        if file_size == 0:
            continue
        yield physical, data[file_offset:file_offset + file_size]


def fnv1a64(data):
    digest = 0xCBF29CE484222325
    for byte in data:
        digest = ((digest ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return digest


#: How the emulator reports an access that no peripheral of this machine answers.
#
# Written as patterns over the emulator's wording rather than matched exactly,
# because the wording is not ours; what has to be picked out of it is the
# address, since an address nothing answers is a command that reached nothing.
# There are two wordings. An address the applied register description names a
# register at is reported as an unimplemented register, and any other as a
# non-existing peripheral -- and reading only the second would pass over every
# stray access that happened to land on some other register of the part.
_NOTHING_THERE = (
    r"(?:non existing peripheral\b[^\n]*?|an unimplemented register \S+ \()"
    r"0x([0-9A-Fa-f]+)")
_UNANSWERED_WRITE = re.compile(r"\bWrite\w*(?: of value 0x[0-9A-Fa-f]+)? to " + _NOTHING_THERE)
_UNANSWERED_READ = re.compile(r"\bRead\w* from " + _NOTHING_THERE)


def _addresses(pattern, log_text):
    return sorted(set(match.group(1).lower() for match in pattern.finditer(log_text)))


def unanswered_writes(log_text):
    """Every address the run wrote to that no modelled peripheral answered."""
    return _addresses(_UNANSWERED_WRITE, log_text)


def unanswered_reads(log_text):
    """Every address the run read from that no modelled peripheral answered."""
    return _addresses(_UNANSWERED_READ, log_text)


#: One access the artefact itself made to a peripheral whose accesses are being
#: logged. The emulator names the instruction that made it; an access made from
#: the host side, by the harness, carries no such name and is not the artefact's.
_ARTEFACT_ACCESS = re.compile(
    r"\] (\w+): \[cpu: 0x[0-9A-Fa-f]+\] (?:Read|Write)(\w+) (?:from|to) 0x([0-9A-Fa-f]+)")

_ACCESS_WIDTHS = {"Byte": 1, "UInt16": 2, "UInt32": 4, "UInt64": 8}


def artefact_accesses(log_text):
    """{peripheral name: set of (offset, width in bytes)} the artefact made."""
    accesses = {}
    for match in _ARTEFACT_ACCESS.finditer(log_text):
        name, kind, offset = match.groups()
        if kind not in _ACCESS_WIDTHS:
            raise EmulationError(
                "the emulator reported an access of a width this check does not know: %s" % kind)
        accesses.setdefault(name, set()).add((int(offset, 16), _ACCESS_WIDTHS[kind]))
    return accesses


def declared_for(svd_path, name):
    """Every byte offset the part declares a register at in one modelled peripheral."""
    if name == DEBUG_PERIPHERAL:
        return DEBUG_OFFSETS
    return register_map.declared_offsets(svd_path, CHECKED_PERIPHERALS[name])


def undeclared_accesses(log_text, svd_path):
    """Every access the artefact made to a modelled peripheral at an offset the
    part declares no register at, as sorted (peripheral name, offset) pairs.
    """
    found = set()
    for name, accesses in artefact_accesses(log_text).items():
        if name != DEBUG_PERIPHERAL and name not in CHECKED_PERIPHERALS:
            raise EmulationError("accesses to %s are logged but nothing says what it declares" % name)
        declared = declared_for(svd_path, name)
        for offset, width in accesses:
            if any(byte not in declared for byte in range(offset, offset + width)):
                found.add((name, offset))
    return sorted(found)


def access_findings(log_text, svd_path):
    """Where the accesses of one run on this machine landed, read out of its log.

    Every run of the artefact on the machine is judged by this, so that none is
    held to fewer of the checks than another.
    """
    return {
        "unanswered_writes": unanswered_writes(log_text),
        "unanswered_reads": unanswered_reads(log_text),
        "accesses": artefact_accesses(log_text),
        "undeclared_accesses": undeclared_accesses(log_text, svd_path),
    }


#: The port whose pins the machine models the plain outputs on.
PLAIN_OUTPUT_PORT = "D"


def channel_state(entry, lines):
    """One reported output state, with each output channel's own part of it.

    The run reports the whole modelled timer and port; which compare channel or
    pin backs each output channel is the seam's own output line table's to say.
    A timer-driven channel's value is its compare register and its writes are
    that register's; a plain output's value is its pin, 1 on and 0 off, and its
    writes are the writes that named that pin.
    """
    values = []
    writes = []
    for index, line in enumerate(lines):
        if line["compare"] is not None:
            if line["compare"] >= len(entry["compare_values"]):
                raise EmulationError(
                    "output channel %d is on compare channel %d, which the timer model does not "
                    "hold" % (index, line["compare"] + 1))
            values.append(entry["compare_values"][line["compare"]])
            writes.append(entry["compare_writes"][line["compare"]])
        else:
            if line["port"] != PLAIN_OUTPUT_PORT:
                raise EmulationError(
                    "output channel %d is a plain output on port %s, and the machine models plain "
                    "outputs on port %s only" % (index, line["port"], PLAIN_OUTPUT_PORT))
            values.append((entry["pins"] >> line["pin"]) & 1)
            writes.append(entry["pin_writes"][line["pin"]])
    entry["values"] = values
    entry["writes"] = writes
    return entry


def parse_findings(output, lines=None):
    """Turn the emulator's `EMU ` lines into the record the suite reads.

    `lines` is the seam's output line table as seam_channels reads it; it is
    read from the seam's source when not given.
    """
    if lines is None:
        lines = seam_channels.output_lines()
    findings = {
        "image": None,
        "injected": {},
        "startup": None,
        "init": None,
        "sensor": {},
        "failed": {},
        "restored": {},
        "full_scale": {},
        "stray": [],
        "conversions": {},
        "compare": [],
        "refusals": {},
        "tick": None,
        "fault_marker_before": None,
        "fault_marker_after": None,
        "default_handler_present": None,
        "completed": False,
    }
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("EMU "):
            continue
        parts = line.split()[1:]
        kind = parts[0]
        if kind == "image":
            findings["image"] = {
                "base": int(parts[1]), "length": int(parts[2]), "fnv1a64": int(parts[3])}
        elif kind == "injected":
            findings["injected"][int(parts[1])] = int(parts[2])
        elif kind == "startup":
            findings["startup"] = int(parts[1])
        elif kind == "init":
            findings["init"] = int(parts[1])
        elif kind in ("sensor", "failed", "restored", "full_scale"):
            findings[kind][int(parts[1])] = {
                "status": int(parts[2]), "value_milli": int(parts[3]),
                "calibration": int(parts[4]) if len(parts) > 4 else None}
        elif kind == "stray":
            findings["stray"].append(int(parts[1]))
        elif kind == "conversions":
            findings["conversions"][int(parts[1])] = int(parts[2])
        elif kind == "output":
            findings["compare"].append(channel_state({
                "label": parts[1],
                "level": int(parts[2]),
                "accepted": int(parts[3]) != 0,
                "compare_values": [int(v) for v in parts[4].split(",")],
                "compare_writes": [int(v) for v in parts[5].split(",")],
                "pins": int(parts[6]),
                "pin_writes": [int(v) for v in parts[7].split(",")],
            }, lines))
        elif kind == "refusal":
            findings["refusals"][parts[1]] = int(parts[2]) != 0
        elif kind == "tick":
            findings["tick"] = {
                "before": int(parts[1]), "after": int(parts[2]), "steps_taken": int(parts[3])}
        elif kind == "fault-marker-before":
            findings["fault_marker_before"] = int(parts[1])
        elif kind == "fault-marker-after":
            findings["fault_marker_after"] = {
                "value": int(parts[1]), "steps_taken": int(parts[2])}
        elif kind == "default-handler-present":
            findings["default_handler_present"] = int(parts[1]) != 0
        elif kind == "done":
            findings["completed"] = True
    return findings


def run(pio=DEFAULT_PIO, build=True, stray_stores=False):
    """One run of the exercise. With `stray_stores`, the core is afterwards made
    to store to addresses the artefact has no business with, so that the checks
    on where accesses landed can be shown to report them. That run keeps its own
    files, so it does not overwrite the ordinary run's.
    """
    suffix = "_stray" if stray_stores else ""
    tooling = provision.ensure(quiet=True)
    artefact = build_target(pio) if build else {
        "path": TARGET_ARTEFACT, "sha256": digest_of(TARGET_ARTEFACT), "rebuilt": False}

    platform_file = render(
        PLATFORM_TEMPLATE, os.path.join(BUILD_DIR, "brew_state_stm32h743.repl"),
        {"PERIPHERALS": PERIPHERALS})
    log_file = os.path.join(BUILD_DIR, "emulation_check%s.log" % suffix)
    if os.path.exists(log_file):
        os.unlink(log_file)
    script_file = render(
        SCRIPT_TEMPLATE, os.path.join(BUILD_DIR, "emulation_check%s.resc" % suffix),
        {"PLATFORM": platform_file, "ELF": artefact["path"], "LOG": log_file,
         "SVD": tooling["svd"], "EXERCISE": EXERCISE,
         "CHANNEL_MAP": machine_setup_commands(), "ACCESS_LOG": access_log_commands(),
         "AFTERWARDS": "include @%s" % STRAY_STORES if stray_stores else ""})

    completed = subprocess.run(
        [tooling["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
         script_file],
        cwd=EMULATION_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        env=image_environment(artefact["path"]))

    findings = parse_findings(completed.stdout)
    findings["artefact"] = artefact
    findings["artefact"]["sha256_after_run"] = digest_of(artefact["path"])
    findings["emulator"] = tooling["emulator"]
    findings["svd"] = tooling["svd"]
    findings["script"] = script_file
    findings["platform"] = platform_file
    findings["log"] = log_file
    if os.path.exists(log_file):
        with open(log_file, encoding="utf-8", errors="replace") as handle:
            findings["log_text"] = handle.read()
    else:
        findings["log_text"] = ""
    findings.update(access_findings(findings["log_text"], tooling["svd"]))
    findings["returncode"] = completed.returncode
    findings["stdout"] = completed.stdout
    findings["stderr"] = completed.stderr

    if not findings["completed"]:
        raise EmulationError(
            "the emulation run did not finish. Emulator output follows:\n%s\n%s"
            % (completed.stdout[-8000:], completed.stderr[-4000:]))

    findings["expected_image_fnv1a64"] = expected_image_digest(
        artefact["path"], findings["image"])
    return findings


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pio", default=DEFAULT_PIO,
                        help="the PlatformIO executable that builds the target environment")
    parser.add_argument("--no-build", action="store_true",
                        help="emulate the artefact already in the build directory")
    arguments = parser.parse_args(argv)
    findings = run(pio=arguments.pio, build=not arguments.no_build)
    for line in findings["stdout"].splitlines():
        if line.strip().startswith("EMU "):
            print(line.strip())
    print("EMU artefact %s %s" % (findings["artefact"]["path"], findings["artefact"]["sha256"]))
    print("EMU expected-image %d" % findings["expected_image_fnv1a64"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
