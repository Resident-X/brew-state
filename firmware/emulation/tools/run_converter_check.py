#!/usr/bin/env python3
"""Run the target artefact's converter bring-up and sensor reads under emulation
on one silicon revision, and report what the converter model saw.

Like the channel-addressing runner beside it, this gathers findings and decides
nothing.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import converter_drift  # noqa: E402
import provision  # noqa: E402
import register_map  # noqa: E402
import run_emulation_check as base  # noqa: E402
import seam_channels  # noqa: E402

SCRIPT_TEMPLATE = os.path.join(base.EMULATION_DIR, "scripts", "converter_check.resc.in")
EXERCISE = os.path.join(base.EMULATION_DIR, "scripts", "converter_check.py")

#: The silicon revisions the resolution and settling record covers, as the debug
#: block's identity register reports them.
REVISIONS = {"Y": 0x1003, "V": 0x2003}


def converters(svd_path):
    """[(instance name, base address)] for every converter instance the machine
    models. Which of them, or of the others the part has, the artefact brings up
    is read out of what it accessed (converter_drift.converters_used)."""
    return [(name, register_map.peripheral_map(svd_path, name)[0])
            for name in converter_drift.modelled_converters()]


def parse_findings(output):
    findings = {"conversions": {}, "early_after_observation": {},
                "init": {}, "calibrated": {}, "first_starts": None, "reads": {},
                "read_starts": {}, "converter": {}, "timed": {}, "withheld": {},
                "case": {}, "recovered": {}, "completed": False}
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("EMU "):
            continue
        parts = line.split()[1:]
        kind = parts[0]
        if kind == "init":
            findings["init"][parts[1]] = int(parts[2])
        elif kind == "calibrated":
            findings["calibrated"][parts[2]] = int(parts[3])
        elif kind == "first-starts":
            findings["first_starts"] = int(parts[1])
        elif kind == "read":
            findings["reads"].setdefault(parts[1], {})[int(parts[2])] = (
                int(parts[3]), int(parts[4]))
        elif kind == "read-starts":
            findings["read_starts"][parts[1]] = int(parts[2])
        elif kind == "converter":
            fields = dict(field.split("=") for field in parts[2:])
            findings["converter"][parts[1]] = {
                "early": int(fields["early"]),
                "conversions": [int(v) for v in fields["conversions"].split(",")],
            }
        elif kind == "conversion":
            figures = [int(v) for v in parts[3].split(",")]
            findings["conversions"].setdefault(parts[1], []).append(
                dict(zip(converter_drift.log_fields(), figures), converter=parts[2]))
        elif kind == "early-after-observation":
            findings["early_after_observation"][parts[1]] = int(parts[2])
        elif kind == "timed":
            findings["timed"][parts[1]] = {
                "channel": int(parts[2]), "status": int(parts[3]),
                "value_milli": int(parts[4]), "starts": int(parts[5])}
        elif kind == "withheld":
            findings["withheld"][parts[1]] = (int(parts[2]), int(parts[3]))
        elif kind == "case":
            fields = dict(field.split("=") for field in parts[2:])
            findings["case"][parts[1]] = {
                "init": int(fields["init"]), "starts": int(fields["starts"]),
                "calibrated": [int(v) for v in fields["calibrated"].split(",")]}
        elif kind == "case-recovered":
            findings["recovered"][parts[1]] = int(parts[2])
        elif kind == "done":
            findings["completed"] = True
    return findings


def run(revision, pio=base.DEFAULT_PIO, build=True):
    """One run of the converter cases on silicon revision "Y" or "V"."""
    tooling = provision.ensure(quiet=True)
    artefact = base.build_target(pio) if build else {"path": base.TARGET_ARTEFACT}
    platform_file = base.render(
        base.PLATFORM_TEMPLATE, os.path.join(base.BUILD_DIR, "brew_state_stm32h743.repl"),
        {"PERIPHERALS": base.PERIPHERALS})
    log_file = os.path.join(base.BUILD_DIR, "converter_check_%s.log" % revision)
    if os.path.exists(log_file):
        os.unlink(log_file)
    script_file = base.render(
        SCRIPT_TEMPLATE, os.path.join(base.BUILD_DIR, "converter_check_%s.resc" % revision),
        {"PLATFORM": platform_file, "ELF": artefact["path"], "LOG": log_file,
         "SVD": tooling["svd"], "EXERCISE": EXERCISE,
         "CHANNEL_MAP": base.machine_setup_commands(),
         "ACCESS_LOG": base.access_log_commands(),
         "REVISION": "0x%X" % REVISIONS[revision],
         "CONVERTERS": "[%s]" % ", ".join(
             "('%s', 0x%X)" % entry for entry in converters(tooling["svd"])),
         "WIRED": "[%s]" % ", ".join(
             str(index) for index in sorted(seam_channels.converter_inputs()))})
    completed = subprocess.run(
        [tooling["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
         script_file],
        cwd=base.EMULATION_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    findings = parse_findings(completed.stdout)
    findings["stdout"] = completed.stdout
    findings["revision"] = revision
    findings["svd"] = tooling["svd"]
    findings["log_text"] = ""
    if os.path.exists(log_file):
        with open(log_file, encoding="utf-8", errors="replace") as handle:
            findings["log_text"] = handle.read()
    findings.update(base.access_findings(findings["log_text"], tooling["svd"]))
    if not findings["completed"]:
        raise base.EmulationError(
            "the converter run did not finish. Emulator output follows:\n%s\n%s"
            % (completed.stdout[-8000:], completed.stderr[-4000:]))
    findings["observation"] = converter_drift.observation(findings)
    return findings


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", choices=sorted(REVISIONS))
    parser.add_argument("--pio", default=base.DEFAULT_PIO)
    parser.add_argument("--no-build", action="store_true")
    arguments = parser.parse_args(argv)
    findings = run(arguments.revision, pio=arguments.pio, build=not arguments.no_build)
    for line in findings["stdout"].splitlines():
        if line.strip().startswith("EMU "):
            print(line.strip())
    for finding in converter_drift.findings(findings["observation"], converter_drift.load_record()):
        print("EMU drift %s" % finding)
    print("EMU unanswered-writes %s" % findings["unanswered_writes"])
    print("EMU unanswered-reads %s" % findings["unanswered_reads"])
    print("EMU undeclared %s" % findings["undeclared_accesses"])
    print("EMU accesses %s" % {k: sorted(set(o for o, _ in v))[:30]
                                for k, v in findings["accesses"].items()})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
