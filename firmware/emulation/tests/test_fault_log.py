"""The fault log and the start log in the simulated machine: the target artefact
running under emulation, a draw found in service, the runner's flash command that
writes bank 2 out, and the host decoder that reads the image.

The machine is the one the switch-on thread's tests drive; what is read here is
what the real board's debug-probe read of bank 2 would give.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, HERE)

import decode_fault_log as decoder  # noqa: E402
import provision  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_simulated_machine as runner  # noqa: E402
import simulated_channels as channels  # noqa: E402
import simulated_machine_rig as rig  # noqa: E402

DECODER = os.path.join(HERE, "..", "..", "tools", "decode_fault_log.py")

UNIT_READS = {
    "paths": [
        "firmware/",
        "firmware/emulation/peripherals/",
        "firmware/emulation/scripts/",
        "firmware/emulation/platform/brew_state_stm32h743.repl.in",
        "firmware/emulation/tools/pins.json",
        "docs/sunbeam-em7000/connector-pinouts.md",
        "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
        "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
    ],
    "products": [
        "build:stm32",
    ],
    "tools": [
        "python",
    ],
}

#: The mains current the switch-on reads with load power open, and the trip.
BASELINE_MA = 55
TRIP_MA = 50


def setUpModule():
    provision.ensure(quiet=True)
    rig.ARTEFACT.update(base.build_target())


class Machine(object):
    """The runner on the target artefact, with the commands the tests give it. The
    runner's own check holds the image run to the file the build wrote."""

    def __init__(self, test):
        self.session = rig.Session(test)
        self.session.output.next_of("started")

    def report(self):
        self.session.send("report")
        record = self.session.output.next_of("state")
        while record["reason"] != "report":
            record = self.session.output.next_of("state")
        return record

    def after(self, sim_s):
        """The report once `sim_s` more of simulated time has passed."""
        record = self.report()
        end = record["sim_s"] + sim_s
        deadline = time.monotonic() + 600
        while record["sim_s"] < end:
            if time.monotonic() > deadline:
                raise AssertionError("simulated time reached only %.3f s" % record["sim_s"])
            time.sleep(min(0.5, max(0.01, end - record["sim_s"])))
            record = self.report()
        return record

    def tap(self, key="PWR"):
        """Press and release a key, held for longer than its contacts bounce."""
        self.session.send("press " + key)
        self.after(0.06)
        self.session.send("release " + key)


class TheRunnersFlashCommand(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from emulated flash through a laptop-runner command. The command takes one file and refuses anything else, naming what it takes.
    def test_the_flash_command_takes_one_file_and_refuses_anything_else(self):
        loop = runner.CommandLoop(name for name, _ in channels.KEY_NAMES)
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        path = os.path.join(directory, "bank2.bin")

        self.assertEqual("flash " + path, loop.handle("flash " + path))
        self.assertEqual("flash " + os.path.abspath("bank2.bin"), loop.handle("flash bank2.bin"))
        for line in ("flash", "flash a b", "flash a b c"):
            with self.subTest(line=line):
                with self.assertRaises(runner.Refused) as refusal:
                    loop.handle(line)
                self.assertIn("flash takes one file name", str(refusal.exception))
        with self.assertRaises(runner.Refused):
            loop.handle("flash " + os.path.join(directory, "a b") + "/x")


class TheLogsAreReadFromTheEmulatedFlash(unittest.TestCase):

    #: Simulated time after a fault is first shown by which its settle and judged
    #: windows are over: the 200 ms settle, three 80 ms windows and a margin.
    JUDGED_S = 0.8

    def until_shown(self, machine, condition, within_s=2.5):
        """The first report showing `condition`, which must come within
        `within_s` of simulated time."""
        record = machine.report()
        end = record["sim_s"] + within_s
        deadline = time.monotonic() + 600
        while record["condition"] != condition:
            self.assertLess(record["sim_s"], end, "%s was never shown" % condition)
            self.assertLess(time.monotonic(), deadline, "simulated time stalled")
            time.sleep(0.1)
            record = machine.report()
        return record

    def found(self, machine, condition):
        """The report once `condition` is shown and any judgement of it is over."""
        self.until_shown(machine, condition)
        return machine.after(self.JUDGED_S)

    def in_service(self):
        """Switched on to ready with load power kept."""
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        self.until_shown(machine, "ready")
        record = machine.after(0.5)
        self.assertEqual("ready", record["condition"])
        return machine

    def bank2(self, machine):
        """Bank 2 as the runner's flash command writes it, and as the shipped
        decoder prints it as JSON."""
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        path = os.path.join(directory, "bank2.bin")
        machine.session.send("flash " + path)
        deadline = time.monotonic() + 120
        while not (os.path.exists(path) and os.path.getsize(path) == decoder.IMAGE_BYTES):
            self.assertLess(time.monotonic(), deadline, "the flash command wrote no image")
            machine.report()
            time.sleep(0.2)
        machine.report()
        result = subprocess.run([sys.executable, DECODER, path, "--format", "json"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: A host decoder reads the log sectors from emulated flash through a laptop-runner command and prints every record in text and as JSON, naming the condition and every field. Tests decode an emulated run. SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition that needs the operator writes one record of the observation, a draw found in service as soon as load power is released.
    def test_a_draw_found_in_service_is_in_the_log_the_decoder_reads_from_the_emulated_flash(self):
        machine = self.in_service()
        machine.session.send("inject load-draw-above-trip")
        found = self.found(machine, "load-draws-while-off")

        decoded = self.bank2(machine)
        faults = decoded["fault_log"]
        self.assertEqual(1, len(faults))
        record = faults[0]
        self.assertTrue(record["verifies"])
        self.assertEqual("fault", record["kind"])
        self.assertEqual("load-draws-while-off", record["condition"])
        self.assertEqual("in service", record["found"])
        self.assertTrue(record["load_power_commanded"])
        self.assertEqual(1, record["start_number"])
        self.assertGreaterEqual(record["measured_ma"] - record["baseline_ma"], TRIP_MA)
        self.assertAlmostEqual(BASELINE_MA, record["baseline_ma"], delta=3)
        self.assertLess(0, record["seconds_since_start"])
        self.assertLess(record["seconds_since_start"], found["sim_s"])

        starts = decoded["start_log"]
        self.assertEqual(["start", "baseline"], [entry["kind"] for entry in starts])
        self.assertEqual([1, 1], [entry["start_number"] for entry in starts])
        self.assertAlmostEqual(BASELINE_MA, starts[1]["baseline_ma"], delta=3)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, and each record carries that start number and the seconds since it. A start that follows a loss of mains with flash retained takes the next number and the earlier record is unchanged. SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: restoring a latched fault at start writes no new record.
    def test_a_loss_of_mains_keeps_the_records_and_the_next_start_takes_the_next_number(self):
        machine = self.in_service()
        machine.session.send("inject load-draw-above-trip")
        self.found(machine, "load-draws-while-off")
        before = self.bank2(machine)

        machine.session.send("mains off")
        machine.after(1.0)
        machine.session.send("mains on")
        machine.after(2.0)
        after = self.bank2(machine)

        self.assertEqual(before["fault_log"], after["fault_log"])
        self.assertEqual([1, 1, 2], [entry["start_number"] for entry in after["start_log"]])
        self.assertEqual(["start", "baseline", "start"],
                         [entry["kind"] for entry in after["start_log"]])

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: A welded-or-bypass judgement writes its own record as a further entry. SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C4: for a welded-or-bypass record the decoder names both candidates, a welded contact or a draw path that does not pass through the contact. Tests decode an emulated run.
    def test_welded_or_bypass_found_in_service_is_a_further_record_naming_both_candidates(self):
        machine = self.in_service()
        machine.session.send("inject load-power-contact-welded")
        machine.session.send("inject load-draw-above-trip")
        self.found(machine, "contact-welded")

        faults = self.bank2(machine)["fault_log"]
        self.assertEqual(["load-draws-while-off", "welded-or-bypass"],
                         [record["condition"] for record in faults])
        self.assertEqual(["in service", "in service"], [record["found"] for record in faults])
        self.assertEqual(["a welded contact",
                          "a draw path that does not pass through the contact"],
                         faults[1]["candidates"])
        self.assertLess(faults[0]["sequence"], faults[1]["sequence"])


if __name__ == "__main__":
    unittest.main()
