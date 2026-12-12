#!/usr/bin/env python3
"""Drive the target artefact's mains reading path under emulation, and set what it
read beside what the host build computes from the same samples and record.

The run is scripts/mains_check.py. This module decides the samples the emulated
chip presents and the values each write stores, runs the emulator, gathers its
findings, and builds the host build's own correction and root-mean-square --
src/hw/common, with the simulated store beside it -- into a library the suite
calls through ctypes, so the figure the target computed under emulation is held
to the one the host computes rather than to a figure re-derived in Python.

Run directly it prints the run's findings.
"""

import argparse
import ctypes
import hashlib
import math
import os
import platform
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import provision  # noqa: E402
import register_map  # noqa: E402
import run_emulation_check as base  # noqa: E402

SCRIPT_TEMPLATE = os.path.join(base.EMULATION_DIR, "scripts", "mains_check.resc.in")
EXERCISE = os.path.join(base.EMULATION_DIR, "scripts", "mains_check.py")

#: The chip's sample rate on the board, and the samples one reading is taken over.
SAMPLE_RATE_HZ = 8000000.0 / 2.0 / 1024.0
WINDOW = 390

#: The chip's channels as it numbers them: the shunt on 0, the divider on 1.
CHIP_CURRENT = 0
CHIP_VOLTAGE = 1

#: The seam's mains channels, as hw_interface.h enumerates them.
SEAM_VOLTAGE = 6
SEAM_CURRENT = 7

#: The board's drawn scale: a code's worth of each channel, in thousandths.
MILLI_PER_CODE = {CHIP_VOLTAGE: 1441200.0 / 8388608.0, CHIP_CURRENT: 37500.0 / 8388608.0}

#: The supply and a heater's draw, as peaks in codes, and the phase each channel
#: starts at. The two channels are given different figures and phases, so a
#: reading taken through the wrong one is caught reporting the other's.
VOLTS_RMS = 230.0
AMPS_RMS = 4.8

#: The values each write stores: voltage gain, voltage offset, current gain,
#: current offset; gains in millionths and offsets in codes.
WRITES = {
    "first": (1012000, 40000, 987000, -30000),
    "second": (1004000, -20, 1021000, 35),
    "read-error": (1100000, 0, 1100000, 0),
    "mismatch": (900000, 10, 900000, 10),
    "recovered": (1007000, 5, 993000, -5),
    # Each made in the middle of a reading of one channel, and each unlike the
    # write before it in every value.
    "torn-voltage": (1300000, 70000, 700000, -60000),
    "torn-current": (800000, -50000, 1250000, 45000),
}


def sine(count, start_index, frequency, rms, chip_channel, phase):
    peak_codes = rms * 1000.0 * math.sqrt(2.0) / MILLI_PER_CODE[chip_channel]
    return [int(round(peak_codes * math.sin(
        2.0 * math.pi * frequency * (start_index + i) / SAMPLE_RATE_HZ + phase)))
        for i in range(count)]


def stretch(count, start_index, frequency, volts=VOLTS_RMS, amps=AMPS_RMS, dc=(0, 0)):
    """`count` samples of both channels at `frequency`, as (channel 0, channel 1)."""
    current = sine(count, start_index, frequency, amps, CHIP_CURRENT, 0.4)
    voltage = sine(count, start_index, frequency, volts, CHIP_VOLTAGE, 1.3)
    return [(current[i] + dc[0], voltage[i] + dc[1]) for i in range(count)]


def plan():
    """The samples of each stretch, in the order the run presents them."""
    segments = {}
    index = 0
    for label, count, frequency, extra in (
            ("short", WINDOW - 1, 50.0, {}),
            ("complete", 1, 50.0, {}),
            ("sine50", WINDOW, 50.0, {"dc": (2000, -3000)}),
            ("sine60", WINDOW, 60.0, {}),
            ("refresh", 39, 60.0, {"volts": 245.0, "amps": 1.2}),
            # Standing on the first write's offsets, so the offsets are large
            # enough against the alternating part to tell where they were taken off.
            ("after-restart", WINDOW, 50.0, {"volts": 221.0, "amps": 3.3,
                                             "dc": (-30000, 40000)}),
            ("silent", 1, 50.0, {}),
            ("resumed", WINDOW, 60.0, {"volts": 240.0, "amps": 0.05}),
            # After a reset with the recovered write's record in flash: the
            # window a reading is interrupted part-way through, by a whole write.
            ("late", WINDOW, 50.0, {"volts": 228.0, "amps": 2.6, "dc": (-4000, 6000)})):
        segments[label] = stretch(count, index, frequency, **extra)
        index += count
    return segments


def _literal_plan(segments):
    lines = ["SEGMENTS = {"]
    for label, samples in segments.items():
        lines.append("    %r: [%s]," % (label, ", ".join("(%d, %d)" % s for s in samples)))
    lines.append("}")
    lines.append("WRITES = %r" % (WRITES,))
    return "\n".join(lines) + "\n"


def chip_windows(svd_path):
    model = register_map.model_constants("spi3")
    base_address = register_map.peripheral_map(svd_path, "SPI3")[0]
    windows = {name: base_address + model[constant] for name, constant in (
        ("sample_0", "CHIP_SAMPLE_0"), ("sample_1", "CHIP_SAMPLE_1"),
        ("ready", "CHIP_SAMPLE_READY"), ("samples_read", "CHIP_SAMPLES_READ"),
        ("frames", "CHIP_FRAMES"), ("fault", "CHIP_FAULT"),
        ("register_select", "CHIP_REGISTER_SELECT"), ("register_value", "CHIP_REGISTER_VALUE"))}
    windows["fault_silent"] = model["CHIP_FAULT_SILENT"]
    # The port's own fault window: configuration writes not held, which leaves
    # an enabled port that no longer moves a byte.
    windows["port_fault"] = base_address + model["FAULT"]
    windows["port_fault_not_held"] = model["FAULT_CONFIGURATION_NOT_HELD"]
    return windows


def converter_fault(svd_path):
    """(the converter model's fault window, the fault that refuses its disable):
    a converter whose calibration cannot start, so the seam's start fails."""
    model = register_map.model_constants("adc1")
    return (register_map.peripheral_map(svd_path, "ADC1")[0] + model["FAULT"],
            model["FAULT_REFUSE_DISABLE"])


def chip_commands(svd_path, pins):
    model = register_map.model_constants("spi3")
    base_address = register_map.peripheral_map(svd_path, "SPI3")[0]
    return [(base_address + model["CHIP_SELECT_PIN"], base.pin_number(pins["select"])),
            (base_address + model["CHIP_RESET_PIN"], base.pin_number(pins["reset"]))]


def parse_findings(output):
    findings = {"init": {}, "store": {}, "reading": {}, "nested": {}, "other": {}, "fed": {},
                "write": {}, "chip": {}, "edge": {}, "completed": False}
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("EMU "):
            continue
        parts = line.split()[1:]
        kind = parts[0]
        if kind == "done":
            findings["completed"] = True
        elif kind == "init":
            findings["init"][parts[1]] = int(parts[2])
        elif kind == "store":
            findings["store"][parts[1]] = {"state": int(parts[2]), "bytes": bytes.fromhex(parts[3])}
        elif kind in ("reading", "nested"):
            findings[kind].setdefault(parts[1], {})[int(parts[2])] = {
                "status": int(parts[3]), "value_milli": int(parts[4]),
                "calibration": int(parts[5])}
        elif kind == "other":
            findings["other"].setdefault(parts[1], {})[int(parts[2])] = {
                "status": int(parts[3]), "calibration": int(parts[4])}
        elif kind == "fed":
            findings["fed"][parts[1]] = {"presented": int(parts[2]), "read": int(parts[3])}
        elif kind == "write":
            findings["write"][parts[1]] = int(parts[2])
        elif kind == "edge":
            findings["edge"][parts[1]] = {"entered": int(parts[2]), "frames": int(parts[3])}
        elif kind == "chip":
            findings["chip"].setdefault(parts[1], {})[int(parts[2])] = int(parts[3])
    return findings


def run(pio=base.DEFAULT_PIO, build=True):
    tooling = provision.ensure(quiet=True)
    artefact = base.build_target(pio) if build else {"path": base.TARGET_ARTEFACT}
    pins = base.mains_chip_pins()
    segments = plan()
    plan_file = os.path.join(base.BUILD_DIR, "mains_check_plan.py")
    os.makedirs(base.BUILD_DIR, exist_ok=True)
    with open(plan_file, "w", encoding="utf-8") as handle:
        handle.write(_literal_plan(segments))
    platform_file = base.render(
        base.PLATFORM_TEMPLATE, os.path.join(base.BUILD_DIR, "brew_state_stm32h743.repl"),
        {"PERIPHERALS": base.PERIPHERALS})
    log_file = os.path.join(base.BUILD_DIR, "mains_check.log")
    if os.path.exists(log_file):
        os.unlink(log_file)
    script_file = base.render(
        SCRIPT_TEMPLATE, os.path.join(base.BUILD_DIR, "mains_check.resc"),
        {"PLATFORM": platform_file, "ELF": artefact["path"], "LOG": log_file,
         "SVD": tooling["svd"], "EXERCISE": EXERCISE, "PLAN": plan_file,
         "CHANNEL_MAP": base.machine_setup_commands(),
         "ACCESS_LOG": base.access_log_commands(),
         "CHIP_COMMANDS": repr(chip_commands(tooling["svd"], pins)),
         "CHIP_WINDOWS": repr(chip_windows(tooling["svd"])),
         "DATA_READY": repr(tuple(pins["data_ready"])),
         "CONVERTER_INJECT": "0x%X" % (register_map.peripheral_map(tooling["svd"], "ADC1")[0]
                                       + register_map.model_constants("adc1")["INJECT_BASE"]),
         "CONVERTER_FAULT": repr(converter_fault(tooling["svd"]))})
    completed = subprocess.run(
        [tooling["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
         script_file],
        cwd=base.EMULATION_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    findings = parse_findings(completed.stdout)
    if not findings["completed"]:
        raise base.EmulationError(
            "the mains run did not finish. Emulator output follows:\n%s\n%s"
            % (completed.stdout[-8000:], completed.stderr[-4000:]))
    log_text = ""
    if os.path.exists(log_file):
        with open(log_file, encoding="utf-8", errors="replace") as handle:
            log_text = handle.read()
    findings.update(base.access_findings(log_text, tooling["svd"]))
    findings["log_text"] = log_text
    findings["segments"] = segments
    findings["pins"] = pins
    findings["stdout"] = completed.stdout
    findings["svd"] = tooling["svd"]
    return findings


# --- The host build's correction and root-mean-square, through ctypes ---------

SOURCES = [
    os.path.join(base.FIRMWARE_DIR, "src", "hw", "common", "mains_calibration.c"),
    os.path.join(base.FIRMWARE_DIR, "src", "hw", "common", "fault_log.c"),
    os.path.join(base.FIRMWARE_DIR, "src", "hw", "sim", "hw_sim.c"),
]
INCLUDES = [os.path.join(base.FIRMWARE_DIR, "include"),
            os.path.join(base.FIRMWARE_DIR, "src", "hw", "common"),
            os.path.join(base.FIRMWARE_DIR, "src", "hw", "sim")]


class Correction(ctypes.Structure):
    _fields_ = [("gain_ppm", ctypes.c_int32), ("offset_codes", ctypes.c_int32)]


def host_library(build_dir=os.path.join(base.FIRMWARE_DIR, ".pio", "build", "mains_host")):
    """The host build's mains module, compiled into a shared library."""
    extension = ".dylib" if platform.system().lower() == "darwin" else ".so"
    library = os.path.join(build_dir, "libmains" + extension)
    digest = hashlib.sha256()
    for path in SOURCES + [os.path.join(include, name) for include in INCLUDES
                           for name in sorted(os.listdir(include)) if name.endswith(".h")]:
        with open(path, "rb") as handle:
            digest.update(handle.read())
    marker = library + ".sources-sha256"
    if not (os.path.exists(library) and os.path.exists(marker)
            and open(marker, encoding="utf-8").read().strip() == digest.hexdigest()):
        os.makedirs(build_dir, exist_ok=True)
        command = [os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                   "-shared", "-fPIC", "-O1", "-o", library]
        for include in INCLUDES:
            command += ["-I", include]
        completed = subprocess.run(command + SOURCES, capture_output=True, text=True)
        if completed.returncode != 0:
            raise base.EmulationError("building the host mains library failed:\n%s\n%s"
                                      % (completed.stdout, completed.stderr))
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write(digest.hexdigest() + "\n")
    loaded = ctypes.CDLL(library)
    loaded.mains_rms_milli.restype = ctypes.c_bool
    loaded.mains_rms_milli.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int32),
                                       ctypes.c_size_t, ctypes.POINTER(Correction),
                                       ctypes.POINTER(ctypes.c_int32)]
    loaded.mains_record_verify.restype = ctypes.c_int
    loaded.mains_record_verify.argtypes = [ctypes.c_char_p, ctypes.POINTER(Correction * 2)]
    return loaded


#: What the module's record verification answers, in its own order.
RECORD_ABSENT, RECORD_VERIFIED, RECORD_FAILED = 0, 1, 2


def host_corrections(library, record):
    """(verification, {chip channel: Correction}) for a record's 64 bytes, as the
    host build reads it; a record that does not verify leaves the drawn scale."""
    corrections = (Correction * 2)()
    state = library.mains_record_verify(record, ctypes.byref(corrections))
    if state != RECORD_VERIFIED:
        corrections = (Correction * 2)(Correction(1000000, 0), Correction(1000000, 0))
    return state, {CHIP_CURRENT: corrections[0], CHIP_VOLTAGE: corrections[1]}


def host_reading(library, samples, chip_channel, correction):
    """The host build's reading of one chip channel over `samples`."""
    codes = (ctypes.c_int32 * len(samples))(*[s[chip_channel] for s in samples])
    rms_milli = ctypes.c_int32(0)
    if not library.mains_rms_milli(chip_channel, codes, len(samples), ctypes.byref(correction),
                                   ctypes.byref(rms_milli)):
        raise base.EmulationError("the host build gives no reading of chip channel %d over "
                                  "these samples" % chip_channel)
    return rms_milli.value


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pio", default=base.DEFAULT_PIO)
    parser.add_argument("--no-build", action="store_true")
    arguments = parser.parse_args(argv)
    findings = run(pio=arguments.pio, build=not arguments.no_build)
    for line in findings["stdout"].splitlines():
        if line.strip().startswith("EMU "):
            print(line.strip()[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
