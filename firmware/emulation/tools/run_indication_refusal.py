#!/usr/bin/env python3
"""Start the target artefact from reset with the indication table it carries, and
again with that table seeded so its loader refuses it, and report whether each
start reached the control path.

The seeded fault is one byte: the ready entry's rank made equal to another
entry's, which the indication loader refuses as two entries of one rank. It is
written into the artefact's own copy of the table in emulated flash, so the
image run is the one the build wrote, byte for byte, apart from that one byte.

Run directly it prints the findings.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import provision  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_serial_bus_check  # noqa: E402

SCRIPT_TEMPLATE = os.path.join(base.EMULATION_DIR, "scripts", "indication_refusal.resc.in")
EXERCISE = os.path.join(base.EMULATION_DIR, "scripts", "indication_refusal.py")
TABLE = os.path.join(base.FIRMWARE_DIR, "params", "indication.declaration")

#: The line seeded, and what its rank becomes: a rank another entry holds.
SEEDED_LINE = b"entry.ready.rank = 2\n"
SEEDED_RANK = b"5"
SHARED_WITH = b"entry.load-draws-while-off.rank = 5\n"

#: How long the start as built may take to reach the control path, in emulated
#: seconds, before the run is called stuck.
SHIPPED_LIMIT_S = 30.0


class SeedError(Exception):
    """The table no longer holds the lines the seeded fault is written against."""


def seed(table_path=TABLE):
    """(offset, byte) into the carried table that makes it refused."""
    with open(table_path, "rb") as handle:
        data = handle.read()
    if data.count(SEEDED_LINE) != 1 or data.count(SHARED_WITH) != 1:
        raise SeedError("%s no longer holds %r and %r once each, so the seeded fault cannot "
                        "be written" % (table_path, SEEDED_LINE, SHARED_WITH))
    offset = data.index(SEEDED_LINE) + len(SEEDED_LINE) - 2
    return offset, SEEDED_RANK[0]


def parse_findings(output):
    """{label: {"reached", "virtual_s", "at", "seeded"}} and whether every run ended."""
    runs = {}
    done = 0
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("EMU "):
            continue
        parts = line.split()[1:]
        if parts[0] == "done":
            done += 1
        elif parts[0] == "seeded":
            runs.setdefault(parts[1], {})["seeded"] = (int(parts[2]), int(parts[3]))
        elif parts[0] == "run":
            runs.setdefault(parts[1], {}).update(
                {"reached": parts[2] == "1", "virtual_s": float(parts[3]), "at": parts[4]})
    return runs, done


def _start(tooling, artefact, platform_file, label, seeded, run_for_s):
    log_file = os.path.join(base.BUILD_DIR, "indication_refusal_%s.log" % label)
    if os.path.exists(log_file):
        os.unlink(log_file)
    script_file = base.render(
        SCRIPT_TEMPLATE, os.path.join(base.BUILD_DIR, "indication_refusal_%s.resc" % label),
        {"PLATFORM": platform_file, "ELF": artefact["path"], "LOG": log_file,
         "SVD": tooling["svd"], "EXERCISE": EXERCISE,
         "CHANNEL_MAP": base.machine_setup_commands(),
         "LABEL": label,
         "SEED": "None" if seeded is None else "(%d, %d)" % seeded,
         "RUN_FOR_S": "%.6f" % run_for_s,
         "CONVERTER_INJECT": "0x%X" % run_serial_bus_check.converter_inject(tooling["svd"])})
    completed = subprocess.run(
        [tooling["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
         script_file],
        cwd=base.EMULATION_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    runs, done = parse_findings(completed.stdout)
    if done != 1 or label not in runs:
        raise base.EmulationError(
            "the %s indication refusal run did not finish. Emulator output follows:\n%s\n%s"
            % (label, completed.stdout[-8000:], completed.stderr[-4000:]))
    return runs[label]


def run(pio=base.DEFAULT_PIO, build=True):
    """The start as built, then the start with the table seeded, given at least
    twice as long plus a second as the first took to reach the control path."""
    tooling = provision.ensure(quiet=True)
    artefact = base.build_target(pio) if build else {"path": base.TARGET_ARTEFACT}
    platform_file = base.render(
        base.PLATFORM_TEMPLATE, os.path.join(base.BUILD_DIR, "brew_state_stm32h743.repl"),
        {"PERIPHERALS": base.PERIPHERALS})
    shipped = _start(tooling, artefact, platform_file, "shipped", None, SHIPPED_LIMIT_S)
    seeded_byte = seed()
    budget = 2.0 * shipped["virtual_s"] + 1.0
    refused = _start(tooling, artefact, platform_file, "seeded", seeded_byte, budget)
    return {"shipped": shipped, "seeded": refused, "seed": seeded_byte, "budget_s": budget}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pio", default=base.DEFAULT_PIO)
    parser.add_argument("--no-build", action="store_true")
    arguments = parser.parse_args(argv)
    findings = run(pio=arguments.pio, build=not arguments.no_build)
    for label in ("shipped", "seeded"):
        print(label, findings[label])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
