#!/usr/bin/env python3
"""Bring the target artefact up under emulation and report how it left the serial
port the temperature converters and the mains measurement chip share, then judge
that with the comparator in serial_bus_settings.py.

Run directly it prints the run's findings and the comparator's verdict, and exits
0 when the comparator finds nothing and 1 when it finds anything.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import provision  # noqa: E402
import register_map  # noqa: E402
import run_emulation_check as base  # noqa: E402
import serial_bus_settings  # noqa: E402

SCRIPT_TEMPLATE = os.path.join(base.EMULATION_DIR, "scripts", "serial_bus_check.resc.in")
EXERCISE = os.path.join(base.EMULATION_DIR, "scripts", "serial_bus_check.py")

#: The registers read back once start-up completes, by peripheral and register
#: as the part's register description names them.
READ_BACK = {
    "RCC": ("CR", "D1CCIPR", "D2CCIP1R", "APB1LENR"),
    "SYSCFG": ("CCCSR",),
    "GPIOA": ("MODER", "OSPEEDR", "ODR"),
    "GPIOC": ("MODER", "OSPEEDR", "AFRH"),
    "GPIOD": ("MODER", "OSPEEDR", "ODR"),
    "SPI3": ("CR1", "CFG1", "CFG2", "SR"),
}

#: The port model's host-side windows, by the name the run reports each under and
#: the model's own constant for its offset.
PORT_WINDOWS = {
    "GPIOA.MODER": "AT_ENABLE_A_MODER",
    "GPIOA.ODR": "AT_ENABLE_A_ODR",
    "GPIOD.MODER": "AT_ENABLE_D_MODER",
    "GPIOD.ODR": "AT_ENABLE_D_ODR",
    "enables": "ENABLES",
    "fault": "FAULT",
}

#: The faults of the port's setup the run injects, by the model's own constants.
PORT_FAULTS = {
    "mode-fault": "FAULT_MODE_FAULT",
    "configuration-not-held": "FAULT_CONFIGURATION_NOT_HELD",
}


#: The faster settings written to the edge registers once the runs end: the
#: fastest output speed on the clock and data outputs, and the
#: high-speed-at-low-voltage option on.
FAST_SETTINGS = {
    "GPIOC.OSPEEDR": sum(0x3 << (2 * number)
                         for _, number in serial_bus_settings.JUDGED_PINS.values()),
    "SYSCFG.CCCSR": serial_bus_settings.CCCSR_HSLV,
}


def registers(svd_path):
    """{"PERIPHERAL.REGISTER": address} for every register read back."""
    found = {}
    for peripheral, names in READ_BACK.items():
        base_address, offsets, _ = register_map.peripheral_map(svd_path, peripheral)
        for name in names:
            found["%s.%s" % (peripheral, name)] = base_address + offsets[name]
    return found


def port_windows(svd_path):
    model = register_map.model_constants("spi3")
    base_address = register_map.peripheral_map(svd_path, "SPI3")[0]
    return {name: base_address + model[constant] for name, constant in PORT_WINDOWS.items()}


def port_faults():
    model = register_map.model_constants("spi3")
    return sorted((case, model[constant]) for case, constant in PORT_FAULTS.items())


def converter_inject(svd_path):
    return (register_map.peripheral_map(svd_path, "ADC1")[0]
            + register_map.model_constants("adc1")["INJECT_BASE"])


def _literal(mapping):
    return "{%s}" % ", ".join("'%s': 0x%X" % item for item in sorted(mapping.items()))


def parse_findings(output):
    """{label: {"init", "registers", "port", "ready"}}, {register: {"written",
    "read"}} for each faster setting written once the runs end, and whether the run
    ended."""
    runs = {}
    kept = {}
    completed = False
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("EMU "):
            continue
        parts = line.split()[1:]
        kind = parts[0]
        if kind == "done":
            completed = True
            continue
        if kind == "kept":
            kept[parts[1]] = {"written": int(parts[2]), "read": int(parts[3])}
            continue
        run = runs.setdefault(parts[1], {"registers": {}, "port": {}})
        if kind == "init":
            run["init"] = int(parts[2])
        elif kind == "register":
            run["registers"][parts[2]] = int(parts[3])
        elif kind == "port":
            run["port"][parts[2]] = int(parts[3])
        elif kind == "ready":
            run["ready"] = {"output_accepted": int(parts[2]), "sensor_status": int(parts[3])}
    return runs, kept, completed


def observation(run, failed_setups=None):
    """What the comparator judges, from one start-up of the run."""
    return {
        "registers": dict(run["registers"]),
        "enables": run["port"]["enables"],
        "at_enable": {name: run["port"][name] for name in PORT_WINDOWS
                      if name not in ("enables", "fault")},
        "failed_setups": dict(failed_setups or {}),
    }


def failed_setups(runs):
    """{case: {"init", "output_accepted", "sensor_status"}} for each injected fault."""
    return {case: dict(runs[case]["ready"], init=runs[case]["init"]) for case in PORT_FAULTS}


def run(pio=base.DEFAULT_PIO, build=True):
    tooling = provision.ensure(quiet=True)
    artefact = base.build_target(pio) if build else {"path": base.TARGET_ARTEFACT}
    platform_file = base.render(
        base.PLATFORM_TEMPLATE, os.path.join(base.BUILD_DIR, "brew_state_stm32h743.repl"),
        {"PERIPHERALS": base.PERIPHERALS})
    log_file = os.path.join(base.BUILD_DIR, "serial_bus_check.log")
    if os.path.exists(log_file):
        os.unlink(log_file)
    script_file = base.render(
        SCRIPT_TEMPLATE, os.path.join(base.BUILD_DIR, "serial_bus_check.resc"),
        {"PLATFORM": platform_file, "ELF": artefact["path"], "LOG": log_file,
         "SVD": tooling["svd"], "EXERCISE": EXERCISE,
         "CHANNEL_MAP": base.machine_setup_commands(),
         "ACCESS_LOG": base.access_log_commands(),
         "REGISTERS": _literal(registers(tooling["svd"])),
         "PORT_WINDOWS": _literal(port_windows(tooling["svd"])),
         "PORT_FAULTS": "[%s]" % ", ".join("('%s', %d)" % item for item in port_faults()),
         "CONVERTER_INJECT": "0x%X" % converter_inject(tooling["svd"]),
         "FAST_SETTINGS": "{%s}" % ", ".join(
             "'%s': 0x%X" % item for item in sorted(FAST_SETTINGS.items()))})
    completed = subprocess.run(
        [tooling["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
         script_file],
        cwd=base.EMULATION_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    runs, kept, finished = parse_findings(completed.stdout)
    if not finished:
        raise base.EmulationError(
            "the serial port run did not finish. Emulator output follows:\n%s\n%s"
            % (completed.stdout[-8000:], completed.stderr[-4000:]))
    log_text = ""
    if os.path.exists(log_file):
        with open(log_file, encoding="utf-8", errors="replace") as handle:
            log_text = handle.read()
    findings = {"runs": runs, "kept": kept, "stdout": completed.stdout, "svd": tooling["svd"],
                "crystal_hz": serial_bus_settings.declared_crystal_hz()}
    findings.update(base.access_findings(log_text, tooling["svd"]))
    findings["observation"] = observation(runs["first"], failed_setups(runs))
    return findings


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pio", default=base.DEFAULT_PIO)
    parser.add_argument("--no-build", action="store_true")
    arguments = parser.parse_args(argv)
    findings = run(pio=arguments.pio, build=not arguments.no_build)
    for line in findings["stdout"].splitlines():
        if line.strip().startswith("EMU "):
            print(line.strip())
    text, status = serial_bus_settings.report(findings["observation"], findings["crystal_hz"])
    print(text)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
