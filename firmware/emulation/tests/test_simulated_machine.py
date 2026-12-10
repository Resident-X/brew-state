"""The simulated machine: the target artefact running free with the plant coupled
and a panel driven by text commands.

The runs that need the emulator go through the runner the `sim:run` task starts,
or through the task itself. The command reading, the record checks and the
panel's decoding are also held without an emulator, where every case of them can
be put.
"""

import ast
import collections
import glob
import io
import json
import math
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, HERE)

import yaml  # noqa: E402

import mains_plant  # noqa: E402
import panel  # noqa: E402
import plant_bridge as base_plant  # noqa: E402
import provision  # noqa: E402
import register_map  # noqa: E402
import round_gate  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_mains_check as mains  # noqa: E402
import run_simulated_machine as runner  # noqa: E402
import simulated_channels as channels  # noqa: E402
from synthetic_elf import synthetic_elf  # noqa: E402
import test_selected_machine as selected  # noqa: E402

REPOSITORY = channels.REPOSITORY
SAMPLE_PERIOD_S = 256e-6
KEYS = ("PWR", "MAN", "ONE", "TWO", "PRG")
GPIOB = 0x58020400
GPIOE = 0x58021000
ARTEFACT = {}


def setUpModule():
    provision.ensure(quiet=True)
    ARTEFACT.update(base.build_target())


def interrupt_bound_s(load=None, processors=None):
    """How long an interrupted run may take to end: 10 s, longer in proportion on
    a host loaded past its processors, and always short of the runner's own wait
    before it kills an emulator that has not ended when told."""
    load = os.getloadavg()[0] if load is None else load
    processors = os.cpu_count() if processors is None else processors
    return min(10.0 * max(1.0, load / processors), runner.CLOSE_WAIT_S - 1.0)


def record_pins():
    """{channel: (port, pin)} read straight from the main board's record."""
    with open(channels.PIN_RECORD, encoding="utf-8") as handle:
        entries = yaml.safe_load(handle)["channels"]
    return {e["channel"]: (e["controller_pin"][1], int(e["controller_pin"][2:]))
            for e in entries if "controller_pin" in e}


def emulators_running():
    script = os.path.join(base.BUILD_DIR, runner.RUN_PREFIX) + "[^/]*/simulated_machine[.]resc"
    listed = subprocess.run(["pgrep", "-f", script],
                            capture_output=True, text=True)
    return listed.stdout.split()


class Lines(object):
    """An output stream whose lines a test waits for."""

    def __init__(self):
        self.queue = queue.Queue()
        self.all = []
        self._held = ""

    def write(self, text):
        self._held += text
        *whole, self._held = self._held.split("\n")
        for line in whole:
            self.all.append(line)
            self.queue.put(line)

    def flush(self):
        pass

    def next_of(self, kind, timeout=90):
        """The next JSON record of `kind`; an error record fails the test."""
        deadline = time.monotonic() + timeout
        while True:
            line = self.queue.get(timeout=max(0.1, deadline - time.monotonic()))
            record = json.loads(line)
            if record["type"] == kind:
                return record
            if record["type"] == "error":
                raise AssertionError("the run failed: %s" % record["message"])


def wait_for_sim(send, output, sim_s, timeout=600):
    """Ask for reports until one shows simulated time past `sim_s`, so that a
    slow or loaded host takes longer and does not fail; returns that report."""
    deadline = time.monotonic() + timeout
    while True:
        send("report")
        record = output.next_of("state")
        while record["reason"] != "report":
            record = output.next_of("state")
        if record["sim_s"] > sim_s:
            return record
        if time.monotonic() > deadline:
            raise AssertionError("simulated time reached only %.3f s" % record["sim_s"])
        time.sleep(0.5)


class Session(object):
    """The runner, run in this process, with its commands on a pipe."""

    def __init__(self, test, text=False, factory=runner.SimulatedMachine, artefact=None):
        read, write = os.pipe()
        self.input = os.fdopen(write, "wb", 0)
        self.commands = os.fdopen(read, "rb", 0)
        self.output = Lines()
        self.status = None
        self.machines = []

        def make(artefact, events):
            self.machines.append(factory(artefact, events))
            return self.machines[-1]

        def go():
            self.status = runner.run(self.commands, self.output, text=text,
                                     build=lambda pio: dict(artefact or ARTEFACT),
                                     machine_factory=make)

        self.thread = threading.Thread(target=go, daemon=True)
        self.thread.start()
        test.addCleanup(self.close)

    def send(self, *commands):
        for command in commands:
            self.input.write((command + "\n").encode("utf-8"))

    def finish(self, timeout=90):
        if not self.input.closed:
            self.input.close()
        self.thread.join(timeout)
        if self.thread.is_alive():
            raise AssertionError("the runner did not end")
        return self.status

    def close(self):
        if not self.input.closed:
            self.input.close()
        self.thread.join(90)
        for machine in self.machines:
            machine.close()
        self.commands.close()


#: A stand-in for the emulator's side that also lets a test reach the machine the
#: shipped side is running: it takes register writes and memory reads from a cue
#: file, keeps the panel keys' port input register in another, and then runs the
#: shipped script unchanged.
PROBE = '''
from Antmicro.Renode.Time import ClockEntry

PROBE_MACHINE = monitor.Machine
PROBE_BUS = PROBE_MACHINE.SystemBus
PROBE_WINDOW = PROBE_BUS.GetSymbolAddress("mains_window")
PROBE_COMMANDED = PROBE_BUS.GetSymbolAddress("output_commanded_permille")
PROBE_DONE = [0]
PROBE_POWER = [False]


def probe():
    if PROBE_POWER[0]:
        import mains_plant
        now = int(PROBE_MACHINE.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds)
        mains_plant.attached().proof_of_life(False, now - 200)
        mains_plant.attached().proof_of_life(True, now)
    try:
        cues = open(r"%(cue)s").read().split("\\n")[:-1]
    except IOError:
        cues = []
    for cue in cues[PROBE_DONE[0]:]:
        words = cue.split()
        if words[0] == "write":
            PROBE_BUS.WriteDoubleWord(int(words[1]), int(words[2]))
        elif words[0] == "halt":
            PROBE_MACHINE["sysbus.cpu"].IsHalted = words[1] == "1"
        elif words[0] == "command":
            PROBE_BUS.WriteWord(PROBE_COMMANDED + 2 * int(words[1]), int(words[2]))
        elif words[0] == "power":
            PROBE_POWER[0] = words[1] == "1"
        else:
            values = [PROBE_BUS.ReadDoubleWord(PROBE_WINDOW + 4 * i) for i in range(int(words[1]))]
            with open(r"%(dump)s", "w") as handle:
                handle.write(" ".join(str(int(v)) for v in values) + "\\n")
    PROBE_DONE[0] = len(cues)
    with open(r"%(inputs)s", "a") as handle:
        handle.write("%%d %%d\\n" %% (len(cues), PROBE_BUS.ReadDoubleWord(%(idr)d)))


PROBE_MACHINE.ClockSource.AddClockEntry(
    ClockEntry(50000, 1000000, probe, PROBE_MACHINE["sysbus.cpu"], "probe"))
monitor.Parse(r"include @%(controller)s")
'''


class Probe(object):
    def __init__(self, test):
        directory = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, directory, True)
        self.cue = os.path.join(directory, "cue")
        self.dump = os.path.join(directory, "dump")
        self.inputs = os.path.join(directory, "inputs")
        self.script = os.path.join(directory, "probe.py")
        self.cues = 0
        with open(self.script, "w", encoding="utf-8") as handle:
            handle.write(PROBE % {"cue": self.cue, "dump": self.dump, "inputs": self.inputs,
                                  "idr": GPIOE + 0x10, "controller": runner.CONTROLLER})

    def factory(self, artefact, events):
        return runner.SimulatedMachine(artefact, events, controller=self.script)

    def tell(self, *cues):
        with open(self.cue, "a", encoding="utf-8") as handle:
            for cue in cues:
                handle.write(cue + "\n")
        self.cues += len(cues)
        self.input_register()

    def write(self, address, value):
        self.tell("write %d %d" % (address, value))

    def input_register(self):
        """The keys' port input register, read after every cue so far."""
        deadline = time.monotonic() + 30
        seen = self._readings()
        while time.monotonic() < deadline:
            time.sleep(0.15)
            now = self._readings()
            if len(now) > len(seen) and now[-1][0] >= self.cues:
                return now[-1][1]
        raise AssertionError("the probe is not answering")

    def _readings(self):
        if not os.path.exists(self.inputs):
            return []
        with open(self.inputs, encoding="utf-8") as handle:
            return [tuple(int(w) for w in line.split())
                    for line in handle.read().split("\n")[:-1]]


# --- C1: one command, the build's own artefact, the plant coupled ---------------

class OneCommandRunsTheArtefactTheBuildWrote(unittest.TestCase):

    def _task(self, *arguments, stdin=subprocess.PIPE):
        task = shutil.which("task")
        self.assertIsNotNone(task, "the sim:run task needs the task runner")
        # The task runner writes its own `::error` annotation to standard output when it
        # sees GITHUB_ACTIONS (any value), as it does under a hosted runner. These tests
        # are about the program's output, so the task starts without the marker.
        environment = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        process = subprocess.Popen([task, "sim:run"] + list(arguments), cwd=REPOSITORY,
                                   stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=environment)
        self.addCleanup(self._end, process)
        return process

    @staticmethod
    def _end(process):
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
        process.wait(timeout=60)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: One command runs the artefact the target build wrote, unmodified, with the plant coupled and no machine hardware; the plant's time stays equal to the simulated time to within one plant step, no step is refused, data-ready is raised at the sample rate, and no emulator process is left behind
    def test_the_task_runs_the_artefact_with_the_plant_in_step_and_leaves_nothing_behind(self):
        process = self._task()
        output = Lines()

        def drain():
            for line in process.stdout:
                output.write(line.decode("utf-8"))

        threading.Thread(target=drain, daemon=True).start()
        started = output.next_of("started", timeout=240)
        self.assertEqual(started["artefact"], base.TARGET_ARTEFACT)
        self.assertEqual(started["sha256"], base.digest_of(base.TARGET_ARTEFACT))
        def send(command):
            process.stdin.write(command.encode("utf-8") + b"\n")
            process.stdin.flush()

        wait_for_sim(send, output, 2.0)
        send("stop")
        stopped = output.next_of("stopped")
        self.assertEqual(process.wait(timeout=90), 0, process.stderr.read())
        self.assertGreater(stopped["sim_s"], 2.0)
        self.assertEqual(stopped["plant_steps_refused"], 0)
        # One plant step is the control interval, ten milliseconds.
        self.assertLessEqual(abs(stopped["sim_s"] - stopped["plant_s"]), 0.010 + 0.001)
        # And it was never further behind than that before being brought up to
        # date, the bring-up and the stop included.
        self.assertGreater(stopped["plant_lag_s"], 0.0)
        self.assertLessEqual(stopped["plant_lag_s"], 0.010 + 0.001)
        expected = stopped["sim_s"] / SAMPLE_PERIOD_S
        self.assertAlmostEqual(stopped["mains_samples_raised"], expected, delta=expected * 0.01)
        # The firmware takes them: all but those raised before it listens.
        self.assertGreater(stopped["mains_samples_read"],
                           stopped["mains_samples_raised"] * 0.98)
        self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: free-running until told to stop by the stop command or by the end of its command input
    def test_the_end_of_the_commands_stops_the_run_cleanly(self):
        process = self._task(stdin=subprocess.DEVNULL)
        stdout, stderr = process.communicate(timeout=240)
        self.assertEqual(process.returncode, 0, stderr)
        self.assertEqual([json.loads(line)["type"] for line in stdout.splitlines()],
                         ["started", "stopped"])
        self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: a build that cannot start is reported with a non-zero exit
    def test_a_build_that_fails_or_cannot_start_is_reported_and_exits_non_zero(self):
        for pio in (shutil.which("false"), "/nonexistent/pio"):
            with self.subTest(pio=pio):
                process = self._task("--", "--pio", pio, stdin=subprocess.DEVNULL)
                stdout, _ = process.communicate(timeout=120)
                self.assertNotEqual(process.returncode, 0)
                records = [json.loads(line) for line in stdout.splitlines()]
                self.assertEqual([r["type"] for r in records], ["error"])
                self.assertTrue(records[0]["message"])
        self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-FAILURE-TEST-READS-ONLY-THE-PROGRAMS-OUTPUT.C1: A build that cannot start is reported as one error record with a non-zero exit wherever the test runs
    def test_a_build_that_cannot_start_is_one_error_record_under_the_hosted_marker(self):
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
            process = self._task("--", "--pio", "/nonexistent/pio", stdin=subprocess.DEVNULL)
            stdout, _ = process.communicate(timeout=120)
        self.assertNotEqual(process.returncode, 0)
        lines = stdout.splitlines()
        self.assertEqual(len(lines), 1, stdout)
        self.assertEqual(json.loads(lines[0])["type"], "error")

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: A text form of the same report is readable by the builder
    def test_the_task_writes_text_when_asked(self):
        process = self._task("--", "--format", "text", "--pio", "/nonexistent/pio",
                             stdin=subprocess.DEVNULL)
        stdout, _ = process.communicate(timeout=120)
        self.assertNotEqual(process.returncode, 0)
        self.assertTrue(stdout.startswith(b"error: "), stdout)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: an emulator that cannot start is reported with a non-zero exit
    def test_an_emulator_that_cannot_start_is_reported_and_exits_non_zero(self):
        for emulator, said in (("/nonexistent/renode", "cannot be started"),
                               (shutil.which("false"), "did not bring the machine up")):
            with self.subTest(emulator=emulator):
                output = io.StringIO()
                status = runner.run(
                    io.BytesIO(b""), output, build=lambda pio: dict(ARTEFACT),
                    machine_factory=lambda a, e: runner.SimulatedMachine(a, e, emulator=emulator))
                self.assertEqual(status, 1)
                self.assertIn(said, json.loads(output.getvalue())["message"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: a check over the whole set of modelled channels fails for one the records do not name or one wired to a pin other than the records give
    def test_the_runner_refuses_to_start_on_wiring_the_records_do_not_bear_out(self):
        swapped = (("PWR", "key2"), ("MAN", "key1")) + channels.KEY_NAMES[2:]
        output = io.StringIO()
        with mock.patch.object(channels, "KEY_NAMES", swapped):
            status = runner.run(
                io.BytesIO(b""), output, build=lambda pio: dict(ARTEFACT),
                machine_factory=lambda a, e: runner.SimulatedMachine(
                    a, e, emulator="/nonexistent/renode"))
        self.assertEqual(status, 1)
        self.assertIn("differ from the records", json.loads(output.getvalue())["message"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: no emulator process is left behind
    def test_an_interrupted_run_ends_promptly_and_leaves_nothing_behind(self):
        for sent in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=sent.name):
                process = subprocess.Popen(
                    [sys.executable, runner.__file__], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(self._end, process)
                watchdog = threading.Timer(240, process.kill)
                watchdog.start()
                self.addCleanup(watchdog.cancel)
                self.assertEqual(json.loads(process.stdout.readline())["type"], "started")
                began = time.monotonic()
                process.send_signal(sent)
                self.assertEqual(process.wait(timeout=60), 130, process.stderr.read())
                self.assertLess(time.monotonic() - began, interrupt_bound_s())
                self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: an emulator that fails during the run is reported with a non-zero exit
    def test_an_emulator_that_dies_during_the_run_is_reported_and_exits_non_zero(self):
        session = Session(self)
        session.output.next_of("started")
        os.killpg(session.machines[0].process.pid, signal.SIGKILL)
        self.assertEqual(session.finish(), 1)
        self.assertEqual(json.loads(session.output.all[-1])["type"], "error")
        self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: a peripheral model that fails during the run is reported with a non-zero exit
    def test_a_peripheral_model_that_fails_during_the_run_is_reported_and_exits_non_zero(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        broken = os.path.join(directory, "peripherals")
        shutil.copytree(base.PERIPHERALS, broken,
                        ignore=shutil.ignore_patterns("__pycache__"))
        path = os.path.join(broken, "adc1.py")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        marker = "    elif offset == DR:\n"
        self.assertIn(marker, text)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace(marker, marker + "        raise Exception('seeded')\n"))

        session = Session(self, factory=lambda a, e: runner.SimulatedMachine(
            a, e, peripherals=broken))
        session.output.next_of("started")
        # Standby converts nothing: the power key has the firmware read the
        # castings, which is the access the broken model fails on.
        wait_for_sim(session.send, session.output, 0.5)
        session.send("press PWR")
        session.thread.join(120)
        self.assertEqual(session.finish(), 1)
        self.assertEqual(json.loads(session.output.all[-1])["type"], "error")
        self.assertEqual(emulators_running(), [])


class RunsKeepToThemselves(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: One command runs the artefact the target build wrote, unmodified
    def test_two_runs_at_once_share_no_files_and_each_removes_its_own(self):
        first, second = Session(self), Session(self)
        for session in (first, second):
            session.output.next_of("started", timeout=240)
        one, two = first.machines[0], second.machines[0]
        self.assertNotEqual(one.run_dir, two.run_dir)
        for name in ("log_file", "console_file"):
            self.assertEqual(os.path.dirname(getattr(one, name)), one.run_dir)
            self.assertEqual(os.path.dirname(getattr(two, name)), two.run_dir)
        files = sorted(os.listdir(one.run_dir))
        self.assertIn("simulated_machine_settings.py", files)
        self.assertEqual(sorted(os.listdir(two.run_dir)), files)
        self.assertEqual(first.finish(), 0)
        self.assertFalse(os.path.exists(one.run_dir))
        second.send("report")
        second.output.next_of("state")
        self.assertEqual(sorted(os.listdir(two.run_dir)), files)
        self.assertEqual(second.finish(), 0)
        self.assertFalse(os.path.exists(two.run_dir))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: a failure during the run is reported with a non-zero exit
    def test_an_error_logged_as_the_run_ends_is_still_reported_after_its_files_are_gone(self):
        machine = runner.SimulatedMachine({"path": ""}, queue.Queue())
        machine.run_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, machine.run_dir, True)
        machine.log_file = os.path.join(machine.run_dir, "log")
        with open(machine.log_file, "w", encoding="utf-8") as handle:
            handle.write("12:00 [ERROR] seeded\n")
        machine.close()
        self.assertFalse(os.path.exists(machine.run_dir))
        self.assertEqual(machine.new_errors(), ["12:00 [ERROR] seeded"])
        self.assertEqual(machine.new_errors(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: no emulator process is left behind
    def test_the_interrupt_bound_allows_for_load_and_stays_a_bound(self):
        self.assertEqual(interrupt_bound_s(0.5, 10), 10.0)
        self.assertEqual(interrupt_bound_s(10.0, 10), 10.0)
        self.assertEqual(interrupt_bound_s(15.0, 10), 15.0)
        self.assertEqual(interrupt_bound_s(400.0, 10), runner.CLOSE_WAIT_S - 1.0)


class TheLiveRunIsCoupledToThePlant(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: with the emulation tier's existing coupling to the plant model; the plant's time stays equal to the simulated time to within one plant step
    def test_a_commanded_heater_warms_the_plant_and_what_the_firmware_converts(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        watched = os.path.join(directory, "peripherals")
        shutil.copytree(base.PERIPHERALS, watched,
                        ignore=shutil.ignore_patterns("__pycache__"))
        counts = os.path.join(directory, "counts")
        path = os.path.join(watched, "adc1.py")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        marker = "            request.Value = bridge.injected_counts.get(index, 0)\n"
        self.assertIn(marker, text)
        # Each new figure the firmware is handed from the data register.
        record = ("            if globals().get('handed%%d' %% index) != request.Value:\n"
                  "                globals()['handed%%d' %% index] = request.Value\n"
                  "                with open(r'%s', 'a') as handed:\n"
                  "                    handed.write('%%d %%d\\n' %% (index, request.Value))\n"
                  % counts)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace(marker, marker + record))

        def brew_counts():
            if not os.path.exists(counts):
                return []
            with open(counts, encoding="utf-8") as handle:
                return [int(line.split()[1]) for line in handle.read().split("\n")[:-1]
                        if line.split()[0] == "0"]

        probe = Probe(self)
        session = Session(self, factory=lambda a, e: runner.SimulatedMachine(
            a, e, peripherals=watched, controller=probe.script))
        session.output.next_of("started")
        cold = wait_for_sim(session.send, session.output, 0.5)
        cold_count = base_plant._quantity_to_counts(cold["simulator_truth"]["brew_temperature_c"])
        # The firmware in standby commands nothing, so the level written stays
        # the one commanded, and the element has power while the contact is held
        # closed by the edges the probe gives it.
        probe.tell("power 1", "command 0 1000")
        warm = wait_for_sim(session.send, session.output, cold["sim_s"] + 5.0)
        self.assertGreater(warm["simulator_truth"]["brew_temperature_c"],
                           cold["simulator_truth"]["brew_temperature_c"] + 0.1)
        probe.tell("command 0 0", "power 0")
        # The power key has the firmware read the castings, and it is handed the
        # warmed figure.
        session.send("press PWR")
        deadline = time.monotonic() + 600
        while not brew_counts() and time.monotonic() < deadline:
            time.sleep(0.5)
        self.assertTrue(brew_counts(), "the firmware converted nothing")
        self.assertGreater(brew_counts()[-1], cold_count)
        probe.tell("halt 1")
        session.send("stop")
        stopped = session.output.next_of("stopped")
        self.assertEqual(session.finish(), 0)
        # Nothing has converted since the core was held, and the plant is still
        # at the simulated time.
        self.assertLessEqual(abs(stopped["sim_s"] - stopped["plant_s"]), 0.010 + 0.001)


class FakeMachine(object):
    """The runner's side of an emulator that says what a test scripts."""

    def __init__(self, artefact, events, ready="abc", refused=0, rewrites=False, wedged=None,
                 shown=()):
        self.shown = shown
        self.artefact = artefact
        self.events = events
        self.sent = []
        self.ready = ready
        self.refused = refused
        self.rewrites = rewrites
        self.wedged = wedged
        self.process = type("Process", (), {"poll": staticmethod(lambda: None)})()
        self.closed = False

    @staticmethod
    def state_message(reason, at_us, shows):
        """A state line whose indicators are `shows`, the lit ones' names."""
        names = ("BUZZER", "LOW_WATER", "MAN", "ONE", "PRG", "PWR", "TWO")
        return ("state reason=%s sim_us=%d wall_us=%d keys= shows=%s brew_c=20.0 steam_c=20.0 "
                "brew_bar=0.0 steam_bar=0.0 contact=0 coffee_a=0.0 steam_a=0.0 current_a=0.055 "
                "pol_us=-1 pol_gap_us=0 pol_high_us=-1 pol_low_us=-1 opened_us=-1 injected="
                % (reason, at_us, at_us, ",".join("%s:%d" % (n, n in shows) for n in names)))

    def start(self):
        if self.wedged == "ready":
            return "abc"
        self.events.put(("message", "ready image_sha256=%s" % self.ready))
        return "abc"

    def send(self, line):
        self.sent.append(line)
        if self.wedged and line.split()[0] == self.wedged:
            return
        if line == "stop":
            if self.rewrites:
                with open(self.artefact["path"], "ab") as handle:
                    handle.write(b" rebuilt")
            self.events.put(("message", "stopped sim_us=2000000 wall_us=2000000 plant_ms=1995 plant_lag_ms=10 "
                             "plant_refused=%d samples_raised=7 samples_read=6" % self.refused))
        elif line != "start":
            if line == "report" and self.shown:
                for reason, at_us, shows in self.shown:
                    self.events.put(("message", self.state_message(reason, at_us, shows)))
            elif line == "report":
                self.events.put(("message", "state reason=report sim_us=1500000 wall_us=1600000 "
                                 "keys=MAN,PWR shows=BUZZER:1,LOW_WATER:0,MAN:0,ONE:1,PRG:0,"
                                 "PWR:0,TWO:0 brew_c=20.5 steam_c=21.0 brew_bar=0.25 steam_bar=0.0 "
                                 "contact=1 coffee_a=4.364 steam_a=0.0 current_a=4.419 "
                                 "pol_us=1495000 pol_gap_us=11000 pol_high_us=9000 pol_low_us=120 "
                                 "opened_us=-1 "
                                 "injected=steam-heater-open"))
            self.events.put(("message", "ok"))

    def new_errors(self):
        return []

    def diagnostics(self):
        return ""

    def close(self):
        self.closed = True


def converse_with(commands, text=False, changed_artefact=False, **machine):
    """(exit status, output lines, the fake machine) for one scripted run."""
    made = []
    with tempfile.NamedTemporaryFile(suffix=".elf") as artefact:
        artefact.write(b"the artefact")
        artefact.flush()
        built = {"path": artefact.name, "sha256": base.digest_of(artefact.name)}
        if changed_artefact:
            built["sha256"] = "0" * 64

        def factory(a, e):
            made.append(FakeMachine(a, e, **machine))
            return made[0]

        output = io.StringIO()
        status = runner.run(io.BytesIO(commands), output, text=text,
                            build=lambda pio: built, machine_factory=factory)
    return status, output.getvalue().splitlines(), made[0]



class TheConditionIsDecodedFromThePins(unittest.TestCase):
    """The state line's condition: the indication-table condition the decoded
    indicators match, read from the lines alone."""

    def decoder(self):
        return runner.ConditionDecoder(*runner.read_indication_table())

    @staticmethod
    def flash(decoder, keys, on_s, off_s, start_s, cycles):
        """Feed `cycles` flashes of `keys` as the panel decodes them, its window
        of 10 ms keeping a key shown that long after the pin stops; return the
        time the run has reached."""
        at = start_s
        for _ in range(cycles):
            decoder.observe(dict((key, True) for key in keys), at)
            at += on_s + 0.01
            decoder.observe(dict((key, False) for key in keys), at)
            at += off_s - 0.01
        return at

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_each_entry_is_read_from_its_keys_and_rhythm(self):
        entries, rhythms = runner.read_indication_table()
        self.assertEqual(entries["checking-or-retrying"], (frozenset({"PWR"}), "slow"))
        self.assertEqual(entries["load-power-not-confirmed"], (frozenset({"PWR"}), "fast"))
        self.assertEqual(rhythms["slow"], (0.5, 0.5))
        self.assertEqual(rhythms["fast"], (0.125, 0.125))
        self.assertEqual(rhythms["steady"], (1.0, 0.0))

        for name, (keys, rhythm) in sorted(entries.items()):
            with self.subTest(condition=name):
                decoder = self.decoder()
                on, off = rhythms[rhythm]
                if off:
                    at = self.flash(decoder, keys, on, off, 1.0, 4)
                    decoder.observe(dict((key, True) for key in keys), at)
                    self.assertEqual(decoder.read(at), name)
                    self.assertEqual(decoder.read(at + on), name)
                else:
                    decoder.observe(dict((key, True) for key in keys), 1.0)
                    self.assertEqual(decoder.read(3.0), name)

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_a_slow_flash_becomes_a_fast_one_and_the_condition_follows(self):
        decoder = self.decoder()
        at = self.flash(decoder, ["PWR"], 0.5, 0.5, 0.0, 6)
        decoder.observe({"PWR": True}, at)
        self.assertEqual(decoder.read(at), "checking-or-retrying")
        decoder.observe({"PWR": False}, at + 0.51)
        at = self.flash(decoder, ["PWR"], 0.125, 0.125, at + 1.0, 5)
        decoder.observe({"PWR": True}, at)
        self.assertEqual(decoder.read(at), "load-power-not-confirmed")
        # Dark in the middle of a fast flash, still the same.
        decoder.observe({"PWR": False}, at + 0.135)
        self.assertEqual(decoder.read(at + 0.135 + 0.1), "load-power-not-confirmed")

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_nothing_lit_or_not_yet_told_apart_or_matching_no_entry_is_none(self):
        decoder = self.decoder()
        decoder.observe({}, 0.0)
        self.assertIsNone(decoder.read(5.0))

        # Just lit, with no rhythm seen yet.
        decoder.observe({"PWR": True}, 6.0)
        self.assertIsNone(decoder.read(6.05))

        # Keys no entry lights together, or flashing at different rhythms.
        decoder = self.decoder()
        at = self.flash(decoder, ["MAN"], 0.5, 0.5, 0.0, 4)
        decoder.observe({"MAN": True}, at)
        self.assertIsNone(decoder.read(at))
        decoder = self.decoder()
        lit = {"PWR": False, "MAN": False}
        events = sorted([(k * 1.0 + edge, "PWR", edge == 0.0) for k in range(4) for edge in (0.0, 0.51)]
                        + [(k * 0.25 + edge, "MAN", edge == 0.0) for k in range(16)
                           for edge in (0.0, 0.135)])
        for at, key, value in events:
            lit[key] = value
            decoder.observe(dict(lit), at)
        lit["PWR"] = lit["MAN"] = True
        decoder.observe(dict(lit), 4.5)
        self.assertIsNone(decoder.read(4.5))

        # A flash that has stopped for longer than its dark time is no longer shown.
        decoder = self.decoder()
        at = self.flash(decoder, ["PWR"], 0.5, 0.5, 0.0, 4)
        self.assertEqual(decoder.read(at - 0.4), "checking-or-retrying")
        self.assertIsNone(decoder.read(at + 3.0))

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_a_lit_stretch_off_every_rhythm_is_not_a_condition(self):
        decoder = self.decoder()
        self.flash(decoder, ["PWR"], 0.3, 0.3, 0.0, 4)
        decoder.observe({"PWR": True}, 3.0)
        self.assertIsNone(decoder.read(3.0))

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_the_state_line_carries_the_condition_in_both_outputs(self):
        slow = []
        at = 0
        for _ in range(4):
            slow += [("change", at, {"PWR"}), ("change", at + 510000, set())]
            at += 1000000
        slow.append(("report", at, {"PWR"}))
        for text in (False, True):
            status, lines, _ = converse_with(b"report\n", text=text, shown=slow)
            self.assertEqual(status, 0)
            if text:
                self.assertIn("condition checking-or-retrying", lines[-2])
                self.assertIn("condition none", lines[1])
            else:
                records = [json.loads(line) for line in lines if '"state"' in line]
                self.assertEqual([r["condition"] for r in records[:2]], [None, None])
                self.assertEqual(records[-1]["condition"], "checking-or-retrying")
                self.assertEqual(records[-1]["reason"], "report")


class TheImageRunIsTheOneTheBuildWrote(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_an_image_that_differs_from_the_artefact_is_never_started(self):
        status, lines, machine = converse_with(b"report\n", ready="def")
        self.assertEqual(status, 1)
        self.assertNotIn("start", machine.sent)
        self.assertEqual([json.loads(line)["type"] for line in lines], ["error"])
        self.assertTrue(machine.closed)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_an_artefact_changed_under_the_run_fails_it(self):
        status, lines, machine = converse_with(b"stop\n", rewrites=True)
        self.assertEqual(status, 1)
        self.assertIn("start", machine.sent)
        self.assertIn("has changed", json.loads(lines[-1])["message"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_an_artefact_changed_before_the_start_is_never_started(self):
        status, lines, machine = converse_with(b"report\n", changed_artefact=True)
        self.assertEqual(status, 1)
        self.assertNotIn("start", machine.sent)
        self.assertEqual([json.loads(line)["type"] for line in lines], ["error"])
        self.assertIn("has changed", json.loads(lines[0])["message"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_memory_that_differs_from_the_artefact_is_refused_by_the_emulators_own_hash(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        script = os.path.join(directory, "altered.py")
        last = 0x08000000 + base.image_span(ARTEFACT["path"]) - 1
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("BUS = monitor.Machine.SystemBus\n"
                         "BUS.WriteByte(%d, BUS.ReadByte(%d) ^ 1)\n"
                         "monitor.Parse(r'include @%s')\n" % (last, last, runner.CONTROLLER))
        session = Session(self, factory=lambda a, e: runner.SimulatedMachine(
            a, e, controller=script))
        self.assertEqual(session.finish(), 1)
        records = [json.loads(line) for line in session.output.all]
        self.assertEqual([r["type"] for r in records], ["error"])
        self.assertIn("not the one the build wrote", records[0]["message"])
        self.assertEqual(emulators_running(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: runs that artefact file
    def test_the_span_compared_reaches_the_end_of_every_flash_segment(self):
        flash = 0x08000000
        path = synthetic_elf(self, [(flash, b"\x01\x02\x03\x04"),
                                    (flash + 8, b"\x05\x00\x00\x00\x00\x00"),
                                    (0x20000000, b"\x09")])
        self.assertEqual(base.image_span(path, flash, 0x100), 14)
        self.assertEqual(base.image_of(path, flash, 14),
                         b"\x01\x02\x03\x04\0\0\0\0\x05\0\0\0\0\0")
        # A window ending part-way through a segment holds the part inside it.
        self.assertEqual(base.image_of(path, flash, 9), b"\x01\x02\x03\x04\0\0\0\0\x05")

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_an_artefact_with_nothing_in_flash_is_refused_not_matched_on_no_bytes(self):
        for segments in ([], [(0x20000000, b"\x09")]):
            path = synthetic_elf(self, segments)
            with self.assertRaisesRegex(base.EmulationError, "loads nothing"):
                base.image_span(path, 0x08000000, 0x100)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_an_image_larger_than_one_flash_bank_is_compared_to_its_end(self):
        contents = b"\x5a" * 0x100000 + b"\x01\x02\x03\x04"
        path = synthetic_elf(self, [(base.FLASH_BASE, contents)])
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        with mock.patch.object(base, "BUILD_DIR", directory):
            machine = runner.SimulatedMachine(
                {"path": path}, queue.Queue(),
                emulator=os.path.join(directory, "no-emulator"))
            with self.assertRaisesRegex(runner.SimulationFailed, "cannot be started"):
                machine.start()
        with open(os.path.join(machine.run_dir, "simulated_machine_settings.py"),
                  encoding="utf-8") as handle:
            self.assertIn("IMAGE_LENGTH = %d\n" % len(contents), handle.read())
        self.assertEqual(base.image_of(path, base.FLASH_BASE, len(contents)), contents)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: A test fails when the image run differs from the one the build just wrote
    def test_a_segment_past_the_flash_is_refused_not_clipped(self):
        flash = base.FLASH_BASE
        for address, size in ((flash + 0xFC, 8), (flash + 0x100, 4)):
            path = synthetic_elf(self, [(flash, b"\x01"), (address, b"\x02" * size)])
            with self.assertRaisesRegex(base.EmulationError, "past the 256 bytes of flash"):
                base.image_span(path, flash, 0x100)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: an emulator that fails during the run is reported with a non-zero exit
    def test_an_emulator_that_never_answers_fails_the_run_in_bounded_time(self):
        for wedged, commands, said in (
                ("ready", b"", "readiness"), ("press", b"press PWR\n", "'press PWR'"),
                ("stop", b"stop\n", "'stop'"), ("stop", b"", "'stop'")):
            with self.subTest(wedged=wedged, commands=commands):
                done = []

                def go():
                    done.append(converse_with(commands, wedged=wedged))

                with mock.patch.object(runner, "REPLY_TIMEOUT_S", 0.5):
                    thread = threading.Thread(target=go, daemon=True)
                    thread.start()
                    thread.join(30)
                self.assertTrue(done, "the runner is still waiting")
                status, lines, machine = done[0]
                self.assertEqual(status, 1)
                last = json.loads(lines[-1])
                self.assertEqual(last["type"], "error")
                self.assertIn("did not answer %s" % said, last["message"])
                self.assertTrue(machine.closed)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: no plant step is refused
    def test_a_refused_plant_step_fails_the_run(self):
        status, lines, _ = converse_with(b"stop\n", refused=3)
        self.assertEqual(status, 1)
        self.assertEqual([json.loads(line)["type"] for line in lines],
                         ["started", "stopped", "error"])


def plant_environment(test):
    """The plant library built and named to the bridge for one test: the
    bridge's module."""
    import build_plant_library
    import plant_bridge
    import run_closed_loop_check as closed_loop
    library = build_plant_library.build(closed_loop.PLANT_LIBRARY_BUILD_DIR)
    held = dict(os.environ)
    os.environ.update({plant_bridge.LIBRARY_ENV: library,
                       plant_bridge.PARAMETERS_ENV: closed_loop.PLANT_PARAMETERS})
    test.addCleanup(lambda: (os.environ.clear(), os.environ.update(held)))
    return plant_bridge


class ThePlantFollowsSimulatedTime(unittest.TestCase):
    """The free-running bridge, over the plant model itself."""

    def setUp(self):
        self.module = plant_environment(self)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: During the free run the plant's own time follows the emulator's simulated time: no plant step is refused
    def test_the_plant_advances_by_elapsed_time_under_the_levels_then_in_force(self):
        bridge = self.module.PlantBridge()
        clock = [0]
        heaters = [0, 0, 0, 0]
        bridge.attach_commanded_levels(lambda: list(heaters))
        bridge.run_free(lambda: clock[0])
        cold = bridge.quantity(self.module.PLANT_QUANTITY_BREW_TEMPERATURE_C)

        heaters[0] = 1000
        clock[0] = 20000000
        bridge.on_converter_read()
        # The 20 s up to here passed with the heater off.
        self.assertEqual(bridge.plant_millis, 20000)
        self.assertAlmostEqual(
            bridge.quantity(self.module.PLANT_QUANTITY_BREW_TEMPERATURE_C), cold, places=3)

        clock[0] = 40000999
        bridge.on_compare_write(1, 0)
        self.assertEqual(bridge.plant_millis, 40000)
        self.assertGreater(
            bridge.quantity(self.module.PLANT_QUANTITY_BREW_TEMPERATURE_C), cold + 1.0)
        self.assertEqual(bridge.refused_steps, 0)
        self.assertEqual(bridge.step_count, 4000)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: no plant step is refused
    def test_a_step_the_plant_refuses_is_counted(self):
        bridge = self.module.PlantBridge()
        clock = [0]
        bridge.run_free(lambda: clock[0])
        bridge.actuation_levels[self.module.ACTUATION_CHANNEL_PUMP] = 1001
        clock[0] = 30000
        bridge.on_converter_read()
        self.assertEqual(bridge.refused_steps, 3)
        self.assertEqual(bridge.plant_millis, 30)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: with the emulation tier's existing coupling to the plant model
    def test_a_bridge_not_asked_to_run_free_steps_on_the_pump_write_alone(self):
        bridge = self.module.PlantBridge()
        bridge.attach_commanded_levels(lambda: [0, 0, 0, 0])
        bridge.on_converter_read()
        self.assertEqual(bridge.step_count, 0)
        bridge.on_compare_write(1, 0)
        self.assertEqual(bridge.step_count, 1)


def sample_source(test):
    """The serial port's model run on the host with its periodic source started:
    (a call that lets one period pass, the data-ready levels driven, the chip's
    GPIO registers, the model's names)."""
    spi = register_map.model_constants("spi3")
    registers, driven, entries = {}, [], []
    names = {}
    port = type("Port", (), {"OnGPIO": lambda self, pin, level: driven.append(level)})()

    class Machine(object):
        SystemBus = type("Bus", (), {"ReadDoubleWord":
                                     lambda self, address: registers.get(address, 0)})()
        ClockSource = type("Clock", (), {"AddClockEntry":
                                         lambda self, entry: entries.append(entry)})()

        def __getitem__(self, name):
            return port

    time_module = type(sys)("Antmicro.Renode.Time")
    time_module.ClockEntry = lambda period, frequency, call, owner, name: call
    modules = {"Antmicro": type(sys)("Antmicro"), "Antmicro.Renode": type(sys)("Antmicro.Renode"),
               "Antmicro.Renode.Time": time_module}
    patched = mock.patch.dict(sys.modules, modules)
    patched.start()
    test.addCleanup(patched.stop)
    with open(os.path.join(base.PERIPHERALS, "spi3.py"), encoding="utf-8") as handle:
        code = compile(handle.read(), "spi3.py", "exec")

    def access(offset=None, value=0):
        names["request"] = type("Request", (), {
            "IsInit": offset is None, "IsWrite": offset is not None, "IsRead": False,
            "Offset": offset, "Value": value})()
        exec(code, names)

    names["self"] = type("Self", (), {"GetMachine": lambda self: Machine()})()
    access()
    access(spi["CHIP_RESET_PIN"], 3)          # PA3
    access(spi["SOURCE_DRDY_PIN"], 4)
    access(spi["SOURCE_PERIOD_US"], 256)
    del driven[:]
    return entries[0], driven, registers, access, names


class TheMainsChipSamplesTheSupply(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: the mains measurement chip's model raising data-ready at the firmware's sample rate
    def test_data_ready_is_not_raised_by_a_chip_in_reset_or_silent(self):
        tick, driven, registers, access, names = sample_source(self)
        spi = register_map.model_constants("spi3")

        def raises():
            del driven[:]
            before = names["source"]["raised"]
            tick()
            return names["source"]["raised"] - before, driven

        mode, output = 0x58020000, 0x58020014
        self.assertEqual(raises(), (0, []), "reset line not yet an output")
        registers[mode] = 1 << 6
        self.assertEqual(raises(), (0, []), "held in reset")
        registers[output] = 1 << 3
        self.assertEqual(raises(), (1, [False, True]))
        access(spi["CHIP_FAULT"], spi["CHIP_FAULT_SILENT"])
        self.assertEqual(raises(), (0, []), "silent")
        access(spi["CHIP_FAULT"], 0)
        self.assertEqual(raises(), (1, [False, True]))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: with the emulation tier's existing coupling and the mains measurement chip's model raising data-ready at the firmware's sample rate
    def test_the_sources_windows_shadow_no_register_and_its_period_is_the_boards(self):
        svd = provision.ensure(quiet=True)["svd"]
        spi = register_map.model_constants("spi3")
        occupied = register_map.declared_offsets(svd, "SPI3")
        self.assertEqual(len(spi["SOURCE_WINDOWS"]), 6)
        for offset in spi["SOURCE_WINDOWS"]:
            self.assertFalse(set(range(offset, offset + 4)) & set(occupied), hex(offset))
        self.assertFalse(set(spi["SOURCE_WINDOWS"]) & set(spi["CHIP_WINDOWS"]))
        writes = runner.settings(channels.wiring(), svd)["WRITES"]
        base_address = register_map.peripheral_map(svd, "SPI3")[0]
        self.assertEqual(writes[-1], (base_address + spi["SOURCE_PERIOD_US"], 256))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: the mains measurement chip's model raising data-ready at the firmware's sample rate with samples of a supply voltage and an idle current
    def test_the_window_the_firmware_holds_is_the_supply_and_the_idle_current(self):
        probe = Probe(self)
        session = Session(self, factory=probe.factory)
        session.output.next_of("started")
        wait_for_sim(session.send, session.output, 1.0)
        probe.tell("dump 780")
        with open(probe.dump, encoding="utf-8") as handle:
            words = [int(v) for v in handle.read().split()]
        self.assertEqual(session.finish(), 0)
        signed = [v - (1 << 32) if v >= 1 << 31 else v for v in words]
        for chip_channel, expected in ((mains.CHIP_VOLTAGE, 230.0), (mains.CHIP_CURRENT, 0.055)):
            with self.subTest(channel=chip_channel):
                samples = signed[390 * chip_channel:390 * (chip_channel + 1)]
                rms = math.sqrt(sum(s * s for s in samples) / 390.0)
                value = rms * mains.MILLI_PER_CODE[chip_channel] / 1000.0
                self.assertAlmostEqual(value, expected, delta=expected * 0.03)
                # 390 samples of 256 us hold five cycles of 50 Hz, ten
                # crossings; the ring's seam may add or lose one.
                crossings = sum(1 for a, b in zip(samples, samples[1:]) if (a < 0) != (b < 0))
                self.assertTrue(9 <= crossings <= 11, crossings)


# --- C1: everything the plant coupling rests on ----------------------------------

#: The record channel each converter input is, its converter channel and the
#: plant quantity it reads.
CONVERTER_ROWS = (
    ("ntc_cof", 0, 10, "BREW_TEMPERATURE_C"),
    ("ntc_stm", 1, 11, "STEAM_TEMPERATURE_C"),
    ("brew_an", 2, 3, "BREW_PRESSURE_BAR"),
    ("stmp_an", 3, 8, "STEAM_PRESSURE_BAR"),
)
#: Each actuation channel, the compare register that drives it (None for a plain
#: output) and a level of its own.
ACTUATION_ROWS = (
    ("BREW_HEATER", None, 110),
    ("STEAM_HEATER", None, 220),
    ("PUMP", 1, 330),
    ("STEAM_PUMP", 0, 440),
)
#: Every call that moves the coupled plant or connects it, as (file, method, how
#: many places call it).
COUPLING_CALLS = {
    ("adc1.py", "on_converter_read"): 1,
    ("tim1.py", "on_compare_write"): 1,
    ("simulated_machine.py", "attach_commanded_levels"): 1,
    ("simulated_machine.py", "run_free"): 1,
    ("simulated_machine.py", "attach_heater_gate"): 1,
    ("simulated_machine.py", "attach_unusable_inputs"): 1,
    # The tick, a report and the stop.
    ("simulated_machine.py", "catch_up"): 3,
}


def peripheral_model(name, machine=None):
    """A peripheral model run on the host: a call making one register access."""
    names = {"self": mock.MagicMock()}
    if machine is not None:
        names["self"] = type("Self", (), {"GetMachine": lambda self: machine})()
    with open(os.path.join(base.PERIPHERALS, "%s.py" % name), encoding="utf-8") as handle:
        code = compile(handle.read(), "%s.py" % name, "exec")

    def access(offset=None, value=0, read=False):
        names["request"] = type("Request", (), {
            "IsInit": offset is None, "IsWrite": offset is not None and not read,
            "IsRead": read, "Offset": offset, "Value": value})()
        exec(code, names)
        return names["request"].Value

    access()
    return access


class ControllerRig(object):
    """The shipped emulator-side script run on the host over a real plant bridge,
    with the emulator's objects stood in for. `scenario` is run as the emulation
    would be: it moves the clock, gives commands and lets ticks pass."""

    def __init__(self, bridge, scenario, raised=0, read=0):
        self.bridge = bridge
        self.clock = [0]
        self.commanded = [0, 0, 0, 0]
        self.sent = []          # (line, the plant's time as it was sent)
        directory = tempfile.mkdtemp()
        try:
            self._run(directory, scenario, raised, read)
        finally:
            shutil.rmtree(directory, True)

    def command(self, line):
        self.names["commands"].Enqueue(line)
        self.tick()

    def tick(self):
        self.names["tick"]()

    def message(self, kind):
        for line, plant_millis in self.sent:
            if line.split()[0] == kind:
                return dict(p.split("=", 1) for p in line.split()[1:]), plant_millis
        raise AssertionError("no %s message: %r" % (kind, self.sent))

    def _run(self, directory, scenario, raised, read):
        rig = self
        values = runner.settings(channels.wiring(), provision.ensure(quiet=True)["svd"])
        figures = {values["SOURCE_RAISED"]: raised, values["SAMPLES_READ"]: read}
        values.update({"PORT": 0, "PERIPHERALS": base.PERIPHERALS, "STORE_SYMBOL": "store",
                       "IMAGE_BASE": 0, "IMAGE_LENGTH": 1})
        settings_file = os.path.join(directory, "settings.py")
        with open(settings_file, "w", encoding="utf-8") as handle:
            handle.write("".join("%s = %r\n" % item for item in sorted(values.items())))
        commanded_at = 0x24000000
        bus = mock.MagicMock()
        bus.TryGetCurrentCPU.return_value = (False, None)
        bus.GetSymbolAddress.side_effect = lambda name: (
            commanded_at if name == "output_commanded_permille" else 0x08100000)
        bus.ReadWord.side_effect = lambda address: rig.commanded[(address - commanded_at) // 2]
        bus.ReadDoubleWord.side_effect = lambda address: figures.get(address, 0)

        class Elapsed(object):
            @property
            def TotalMicroseconds(self):
                return rig.clock[0]

        machine = mock.MagicMock()
        machine.SystemBus = bus
        machine.ElapsedVirtualTime.TimeElapsed = Elapsed()
        monitor = mock.MagicMock()
        monitor.Machine = machine

        class Queue(object):
            def __init__(self):
                self.held = []

            def Enqueue(self, line):
                self.held.append(line)

            def TryDequeue(self):
                return (True, self.held.pop(0)) if self.held else (False, None)

        writer = mock.MagicMock()
        writer.WriteLine.side_effect = lambda line: rig.sent.append(
            (line, rig.bridge.plant_millis))
        emulation = mock.MagicMock()
        emulation.StartAll.side_effect = lambda: scenario(rig)
        names = ("clr", "System", "System.Collections", "System.Collections.Concurrent",
                 "System.Diagnostics", "System.IO", "System.Net", "System.Net.Sockets",
                 "System.Security", "System.Security.Cryptography", "System.Threading",
                 "Antmicro", "Antmicro.Renode", "Antmicro.Renode.Core", "Antmicro.Renode.Time")
        modules = dict((name, mock.MagicMock()) for name in names)
        modules["System.Collections.Concurrent"].ConcurrentQueue.__getitem__.return_value = Queue
        modules["System.Diagnostics"].Stopwatch.return_value.Elapsed.TotalMilliseconds = 0.0
        modules["System.IO"].StreamReader.return_value.ReadLine.return_value = "start"
        modules["System.IO"].TextWriter.Synchronized.return_value = writer
        modules["Antmicro.Renode.Core"].EmulationManager.Instance.CurrentEmulation = emulation
        self.names = {"SETTINGS_FILE": settings_file, "monitor": monitor}
        with open(runner.CONTROLLER, encoding="utf-8") as handle:
            code = compile(handle.read(), "simulated_machine.py", "exec")
        plant = sys.modules["plant_bridge"]
        with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, "path", list(sys.path)), \
                mock.patch.object(panel, "get", return_value=panel.Panel()), \
                mock.patch.object(mains_plant, "_attached", None), \
                mock.patch.object(plant, "_bridge", self.bridge):
            exec(code, self.names)
        failed = [line for line, _ in self.sent if line.startswith("fail")]
        if failed:
            raise AssertionError(failed[0])


class TheCouplingInventory(unittest.TestCase):
    """One table of everything the live plant coupling rests on. Each element is
    exercised on its own through the code that ships, and the table is held to
    the sets that code declares and the calls it makes, so that an element added
    there has no row until it is given one."""

    def setUp(self):
        self.module = plant_environment(self)
        os.environ["BREW_STATE_EMULATION_PERIPHERALS_DIR"] = base.PERIPHERALS
        self.svd = provision.ensure(quiet=True)["svd"]
        self.patches = []
        self.addCleanup(self.unpatch)

    def unpatch(self):
        while self.patches:
            self.patches.pop().stop()

    def bridge(self):
        """A fresh bridge, recording the actuation each step hands the plant."""
        bridge = self.module.PlantBridge()
        bridge.handed = []
        step = bridge._lib.plant_model_step_reporting

        def watched(model, actuation, *rest):
            bridge.handed.append(list(actuation._obj.level_permille))
            return step(model, actuation, *rest)

        bridge._lib.plant_model_step_reporting = watched
        return bridge

    def free_bridge(self):
        bridge = self.bridge()
        clock = [0]
        bridge.run_free(lambda: clock[0])
        return bridge, clock

    def shipped(self, bridge):
        """The shipped models reach `bridge` as the one in the emulator."""
        patched = mock.patch.object(self.module, "_bridge", bridge)
        patched.start()
        self.patches.append(patched)

    def advanced(self, bridge, plant_millis):
        self.assertEqual(plant_millis, 40)
        self.assertEqual(len(bridge.handed), 4)
        self.assertEqual(bridge.largest_lag_millis, 40)

    # --- the triggers, each alone ---

    def trigger_converter_read(self):
        bridge, clock = self.free_bridge()
        self.shipped(bridge)
        converter = peripheral_model("adc1")
        clock[0] = 40000
        converter(register_map.model_constants("adc1")["DR"], read=True)
        self.advanced(bridge, bridge.plant_millis)

    def trigger_compare_write(self):
        bridge, clock = self.free_bridge()
        self.shipped(bridge)
        timer = peripheral_model("tim1")
        clock[0] = 40000
        timer(register_map.model_constants("tim1")["CCR1"] + 4, 0)
        self.advanced(bridge, bridge.plant_millis)

    def controller_trigger(self, line, kind):
        def scenario(rig):
            if line is None:
                rig.clock[0] = 9000
                rig.tick()
                self.assertEqual(rig.bridge.plant_millis, 0, "not yet a step behind")
                rig.clock[0] = 10000
                rig.tick()
                self.assertEqual(rig.bridge.plant_millis, 10)
            else:
                # Short of a step, so the tick's own advance does not answer.
                rig.clock[0] = 9000
                rig.command(line)
            if line != "stop":
                rig.command("stop")

        rig = ControllerRig(self.bridge(), scenario)
        if kind == "state":
            self.assertEqual(rig.message("state")[1], 9)
        elif kind == "stopped":
            fields, plant_millis = rig.message("stopped")
            self.assertEqual((fields["plant_ms"], plant_millis), ("9", 9))
            self.assertEqual(fields["plant_lag_ms"], "9")

    def trigger_tick(self):
        self.controller_trigger(None, None)

    def trigger_report(self):
        self.controller_trigger("report", "state")

    def trigger_stop(self):
        self.controller_trigger("stop", "stopped")

    # --- the actuation channels ---

    def actuation(self, name, compare, level):
        channel = getattr(self.module, "ACTUATION_CHANNEL_%s" % name)
        bridge = self.bridge()
        if compare is None:
            # A plain output's level reaches the plant from the firmware's own
            # commanded levels, through the reader the shipped script attaches.
            def scenario(rig):
                mains_plant.attached().contact_closed = True
                rig.commanded[channel] = level
                rig.clock[0] = 10000
                rig.tick()
                rig.clock[0] = 20000
                rig.tick()
                rig.command("stop")

            ControllerRig(bridge, scenario)
        else:
            clock = [0]
            bridge.run_free(lambda: clock[0])
            self.shipped(bridge)
            peripheral_model("tim1")(register_map.model_constants("tim1")["CCR1"] + 4 * compare,
                                     level)
            clock[0] = 10000
            bridge.catch_up()
        expected = [0] * self.module.ACTUATION_CHANNEL_COUNT
        expected[channel] = level
        self.assertEqual(bridge.handed[-1], expected)

    # --- the converter channels ---

    def converter(self, channel):
        wiring = channels.wiring()
        model = register_map.model_constants("adc1")
        start = register_map.peripheral_map(self.svd, "ADC1")[0]
        window = start + model["CHANNEL_BASE"]
        converter = peripheral_model("adc1")
        for address, number in runner.settings(wiring, self.svd)["WRITES"]:
            if window <= address < window + 4 * model["PORT_INPUTS"]:
                converter(address - start, number)

        bridge = self.module.PlantBridge()
        quantity_of = dict((name, getattr(self.module, "PLANT_QUANTITY_%s" % quantity))
                           for name, _, _, quantity in CONVERTER_ROWS)
        quantities = dict((quantity, 1.0) for quantity in quantity_of.values())
        bridge.quantity = quantities.__getitem__
        self.shipped(bridge)

        def readings():
            bridge._refresh_injected_counts()
            read = {}
            for name, _, number, _ in CONVERTER_ROWS:
                converter(model["SQR1"], number << model["SQR1_SQ1_SHIFT"])
                read[name] = converter(model["DR"], read=True)
            return read

        before = readings()
        quantities[quantity_of[channel]] += 10.0
        after = readings()
        self.assertGreater(after[channel], before[channel])
        self.assertEqual({k: v for k, v in after.items() if k != channel},
                         {k: v for k, v in before.items() if k != channel})

    # --- the data-ready sample source, wired by the runner's own writes ---

    def source(self):
        """390 periods of the serial port's model after the runner's writes, with
        the chip's reset released: (period, the pins driven, the samples)."""
        spi = register_map.model_constants("spi3")
        start = register_map.peripheral_map(self.svd, "SPI3")[0]
        reset = record_pins()["amc_reset"]
        registers, driven, entries, ports = {}, [], [], []
        gpio = 0x58020000 + 0x400 * "ABCDEFGHIJK".index(reset[0])
        registers[gpio] = 1 << 2 * reset[1]
        registers[gpio + 0x14] = 1 << reset[1]

        class Port(object):
            def __init__(self, name):
                self.name = name

            def OnGPIO(self, pin, level):
                driven.append((self.name[-1], pin, level))

        class Machine(object):
            SystemBus = type("Bus", (), {"ReadDoubleWord":
                                         lambda self, address: registers.get(address, 0)})()
            ClockSource = type("Clock", (), {"AddClockEntry":
                                             lambda self, entry: entries.append(entry)})()

            def __getitem__(self, name):
                return Port(name)

        time_module = type(sys)("Antmicro.Renode.Time")
        time_module.ClockEntry = lambda period, frequency, call, owner, name: (
            period / float(frequency), call)
        with mock.patch.dict(sys.modules, {"Antmicro": type(sys)("Antmicro"),
                                           "Antmicro.Renode": type(sys)("Antmicro.Renode"),
                                           "Antmicro.Renode.Time": time_module}):
            port = peripheral_model("spi3", Machine())
            for address, value in runner.settings(channels.wiring(), self.svd)["WRITES"]:
                if start <= address < start + 0x400:
                    port(address - start, value)
            self.assertEqual(len(entries), 1, "no periodic source started")
            period, sample = entries[0]
            del driven[:]
            samples = []
            for _ in range(390):
                sample()
                samples.append([port(spi["CHIP_SAMPLE_%d" % channel], read=True)
                                for channel in (0, 1)])
        signed = [[v - (1 << 32) if v >= 1 << 31 else v for v in column]
                  for column in zip(*samples)]
        signed = [[v - (1 << 24) if v >= 1 << 23 else v for v in column] for column in signed]
        return period, driven, signed

    def source_pin(self):
        _, driven, _ = self.source()
        port, pin = record_pins()["amc_drdy"]
        self.assertEqual(driven[:2], [(port, pin, False), (port, pin, True)])

    def source_period(self):
        self.assertAlmostEqual(self.source()[0], SAMPLE_PERIOD_S)

    def source_peak(self, chip_channel, rms):
        samples = self.source()[2][chip_channel]
        expected = runner.peak_code(rms, chip_channel)
        self.assertAlmostEqual(max(samples), expected, delta=expected * 0.01)

    def source_frequency(self):
        samples = self.source()[2][mains.CHIP_VOLTAGE]
        crossings = sum(1 for a, b in zip(samples, samples[1:]) if (a < 0) != (b < 0))
        self.assertTrue(9 <= crossings <= 11, crossings)

    def source_counts(self):
        def scenario(rig):
            rig.command("stop")

        fields, _ = ControllerRig(self.bridge(), scenario, raised=7, read=6).message("stopped")
        self.assertEqual((fields["samples_raised"], fields["samples_read"]), ("7", "6"))

    # --- what the runner hands the emulator so the models find the plant ---

    def environment(self, name):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        held = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("BREW_STATE_")}
        try:
            machine = runner.SimulatedMachine({"path": ARTEFACT["path"]}, queue.Queue())
            with mock.patch.object(base, "BUILD_DIR", directory), \
                    mock.patch.object(runner.subprocess, "Popen",
                                      side_effect=OSError("not started")) as started, \
                    mock.patch.object(runner.build_plant_library, "build",
                                      return_value="the-library"):
                with self.assertRaises(runner.SimulationFailed):
                    machine.start()
            machine.close()
        finally:
            os.environ.update(held)
        expected = {"BREW_STATE_PLANT_LIBRARY": "the-library",
                    "BREW_STATE_PLANT_PARAMETERS": runner.closed_loop.PLANT_PARAMETERS,
                    "BREW_STATE_EMULATION_PERIPHERALS_DIR": base.PERIPHERALS}
        self.assertEqual(started.call_args[1]["env"].get(name), expected[name])

    def rows(self):
        rows = [
            (("trigger", "adc1.py"), self.trigger_converter_read),
            (("trigger", "tim1.py"), self.trigger_compare_write),
            (("trigger", "tick"), self.trigger_tick),
            (("trigger", "report"), self.trigger_report),
            (("trigger", "stop"), self.trigger_stop),
        ]
        rows += [(("actuation", name), lambda r=(name, compare, level): self.actuation(*r))
                 for name, compare, level in ACTUATION_ROWS]
        rows += [(("converter", name), lambda n=name: self.converter(n))
                 for name, _, _, _ in CONVERTER_ROWS]
        rows += [(("source", window), check) for window, check in (
            ("SOURCE_DRDY_PIN", self.source_pin),
            ("SOURCE_PERIOD_US", self.source_period),
            ("SOURCE_VOLTAGE_PEAK",
             lambda: self.source_peak(mains.CHIP_VOLTAGE, 230.0)),
            ("SOURCE_CURRENT_PEAK",
             lambda: self.source_peak(mains.CHIP_CURRENT, 0.055)),
            ("SOURCE_MILLIHERTZ", self.source_frequency),
            ("SOURCE_RAISED", self.source_counts))]
        rows += [(("environment", name), lambda n=name: self.environment(n))
                 for name in ("BREW_STATE_PLANT_LIBRARY", "BREW_STATE_PLANT_PARAMETERS",
                              "BREW_STATE_EMULATION_PERIPHERALS_DIR")]
        return rows

    def table_is_the_codes_own_sets(self, rows):
        module = self.module
        of = collections.defaultdict(list)
        for (kind, element), _ in rows:
            of[kind].append(element)

        found = collections.Counter()
        for path in glob.glob(os.path.join(base.PERIPHERALS, "*.py")) + [runner.CONTROLLER]:
            if os.path.basename(path) == "plant_bridge.py":
                continue
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "bridge" and node.func.attr != "quantity"):
                    found[(os.path.basename(path), node.func.attr)] += 1
        self.assertEqual(dict(found), COUPLING_CALLS)
        self.assertEqual(len(of["trigger"]),
                         sum(count for (_, method), count in COUPLING_CALLS.items()
                             if method not in ("attach_commanded_levels", "run_free",
                                           "attach_heater_gate", "attach_unusable_inputs")))

        self.assertEqual(sorted(getattr(module, "ACTUATION_CHANNEL_%s" % n) for n in of["actuation"]),
                         list(range(module.ACTUATION_CHANNEL_COUNT)))
        channel = lambda name: getattr(module, "ACTUATION_CHANNEL_%s" % name)
        self.assertEqual({c: channel(n) for n, c, _ in ACTUATION_ROWS if c is not None},
                         module.ACTUATION_CHANNEL_BY_COMPARE)
        self.assertEqual(tuple(channel(n) for n, c, _ in ACTUATION_ROWS if c is None),
                         module.PLAIN_OUTPUT_CHANNELS)

        wiring = channels.wiring()
        self.assertEqual(sorted(of["converter"]),
                         sorted(e["channel"] for e in wiring if e["role"] == "sensor"))
        self.assertEqual({index: getattr(module, "PLANT_QUANTITY_%s" % quantity)
                          for _, index, _, quantity in CONVERTER_ROWS},
                         module.SENSOR_QUANTITY_BY_CONVERTER_INPUT)
        self.assertEqual({(e["converter_input"], e["converter_channel"])
                          for e in wiring if e["role"] == "sensor"},
                         {(index, number) for _, index, number, _ in CONVERTER_ROWS})

        spi = register_map.model_constants("spi3")
        self.assertEqual(sorted(spi[window] for window in of["source"]),
                         sorted(spi["SOURCE_WINDOWS"]))

        read = set()
        for name in ("plant_bridge", "adc1", "tim1"):
            with open(os.path.join(base.PERIPHERALS, "%s.py" % name), encoding="utf-8") as handle:
                read |= set(re.findall(r"[\"'](BREW_STATE_\w+)[\"']", handle.read()))
        self.assertEqual(sorted(of["environment"]), sorted(read))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C1: with the emulation tier's existing coupling to the plant model and the mains measurement chip's model raising data-ready at the firmware's sample rate; During the free run the plant's own time follows the emulator's simulated time
    def test_every_element_of_the_plant_coupling_works_on_its_own(self):
        rows = self.rows()
        with self.subTest(element="the table is the code's own sets"):
            self.table_is_the_codes_own_sets(rows)
        for element, check in rows:
            with self.subTest(element=element):
                try:
                    check()
                finally:
                    self.unpatch()


# --- C2: keys at their pins, indicators and buzzer from the pins -----------------

def panel_wiring():
    pins = record_pins()
    return dict(keys={name: pins["key%d" % (i + 1)] for i, name in enumerate(KEYS)},
                low_water=pins["lowwater_k"], anode=pins["anode_gate"], buzzer=pins["buzzer"])


class Board(object):
    """A panel on its own, with the register writes a controller makes."""

    def __init__(self):
        self.wiring = panel_wiring()
        self.panel = panel.Panel()
        self.panel.configure(**self.wiring)
        self.changes = []
        self.panel.listener = lambda at, shown: self.changes.append(
            (at, {name for name, on in shown.items() if on}))
        self.now = 0
        # As a controller reading them would: each key line an input.
        for key in self.wiring["keys"]:
            self.mode(key, 0)

    def pin(self, name):
        if name in self.wiring["keys"]:
            return self.wiring["keys"][name]
        return self.wiring[name]

    def mode(self, name, mode):
        port, pin = self.pin(name)
        held = self.panel.read(port, panel.MODER)
        self.panel.write(port, panel.MODER, (held & ~(3 << 2 * pin)) | (mode << 2 * pin), self.now)

    def drive(self, name, level):
        port, pin = self.pin(name)
        self.panel.write(port, panel.BSRR, 1 << (pin if level else pin + 16), self.now)

    def output(self, name, level):
        self.drive(name, level)
        self.mode(name, 1)

    def open_drain(self, name):
        port, pin = self.pin(name)
        self.panel.write(port, panel.OTYPER, 1 << pin, self.now)

    def level(self, name):
        port, pin = self.pin(name)
        return (self.panel.read(port, panel.IDR) >> pin) & 1

    def at(self, milliseconds):
        self.now = int(milliseconds * 1000)
        self.panel.poll(self.now)

    def lit(self):
        return {name for name, on in self.panel.decoded().items() if on}


class TheKeyLinesReadAsTheBoardsDo(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: a key line is pulled up, so a released key reads high from start
    def test_every_released_key_reads_high_once_its_pin_is_an_input(self):
        board = Board()
        for key in KEYS:
            board.mode(key, 0)
            self.assertEqual(board.level(key), 1, key)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every key the panel has arrives at the controller pin the board's records give it, where a physical press would arrive
    def test_a_key_pin_reads_low_only_while_analogue_and_its_line_otherwise(self):
        board = Board()
        for key in KEYS:
            port, pin = board.pin(key)
            untouched = panel.Panel()
            untouched.configure(**board.wiring)
            self.assertEqual(untouched.read(port, panel.IDR) >> pin & 1, 0, key)
            # Analogue reads low whatever the key does. An input, and a pin
            # given to a timer, read the line.
            for mode, released, pressed in ((3, 0, 0), (2, 1, 0), (0, 1, 0)):
                board.mode(key, mode)
                self.assertEqual(board.level(key), released, (key, mode))
                board.panel.press(key)
                self.assertEqual(board.level(key), pressed, (key, mode))
                board.output("anode", 1)
                self.assertEqual(board.level(key), released, (key, mode, "rail on"))
                board.drive("anode", 0)
                board.panel.release(key)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: A key stays pressed until released, any number may be pressed at once
    def test_each_key_pulls_only_its_own_line_and_any_number_at_once(self):
        board = Board()
        for key in KEYS:
            board.panel.press(key)
            for other in KEYS:
                self.assertEqual(board.level(other), 0 if other == key else 1, (key, other))
            board.panel.release(key)
        for key in KEYS:
            board.panel.press(key)
        board.panel.press("PWR")
        self.assertEqual([board.level(k) for k in KEYS], [0] * 5)
        board.panel.release("ONE")
        board.panel.release("ONE")
        self.assertEqual([board.level(k) for k in KEYS], [0, 0, 1, 0, 0])
        with self.assertRaises(KeyError):
            board.panel.press("FOUR")

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: a pressed key reads low only while the shared anode rail is off, and while the rail is on a pressed key reads high
    def test_a_pressed_key_reads_high_while_the_rail_is_on(self):
        board = Board()
        board.panel.press("MAN")
        board.output("anode", 1)
        self.assertEqual(board.level("MAN"), 1)
        board.drive("anode", 0)
        self.assertEqual(board.level("MAN"), 0)


class IndicatorsAndBuzzerAreDecodedFromThePins(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: a key's indicator is lit by the controller driving that key line low as an output; the low-water indicator is lit by driving its line high; every indicator counts as lit only while the shared anode rail is on
    def test_each_indicator_needs_its_own_drive_and_the_rail(self):
        for name, shown, level in [(k, k, 0) for k in KEYS] + [("low_water", "LOW_WATER", 1)]:
            with self.subTest(indicator=shown):
                board = Board()
                board.output(name, level)
                self.assertEqual(board.lit(), set(), "lit with the rail off")
                board.output("anode", 1)
                self.assertEqual(board.lit(), {shown})
                board.at(100)
                self.assertEqual(board.lit(), {shown}, "held steady")
                board.drive(name, 1 - level)
                board.at(120)
                self.assertEqual(board.lit(), set())

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: only while the firmware drives its line as an output at its lit level, so a pressed key is never reported as a lit indicator
    def test_a_pressed_key_or_a_line_not_driven_as_an_output_lights_nothing(self):
        board = Board()
        board.output("anode", 1)
        for key in KEYS:
            board.panel.press(key)
        board.panel.poll(0)
        self.assertEqual(board.lit(), set())
        # Output data low, but the pin an input, then a timer's.
        board.drive("PWR", 0)
        for mode in (0, 2, 3):
            board.mode("PWR", mode)
            self.assertEqual(board.lit(), set(), mode)
        # An open-drain output drives low but never high.
        board.open_drain("low_water")
        board.output("low_water", 1)
        self.assertEqual(board.lit(), set())

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: the shared anode rail is on while the anode gate line is driven high as a plain output
    def test_a_timer_driven_gate_is_not_a_rail(self):
        board = Board()
        board.output("PWR", 0)
        board.drive("anode", 1)
        board.mode("anode", 2)
        self.assertEqual(board.lit(), set())
        board.mode("anode", 1)
        self.assertEqual(board.lit(), {"PWR"})

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: at the same moment as the shared anode rail is on, at some point within a decode window of at most 10 ms
    def test_a_line_and_a_rail_that_never_coincide_light_nothing(self):
        board = Board()
        board.mode("PWR", 1)
        board.mode("anode", 1)
        for step in range(50):
            board.now = step * 2000
            board.drive("PWR", 1)
            board.drive("anode", 1)
            board.drive("anode", 0)
            board.drive("PWR", 0)
        self.assertEqual(board.changes, [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: decoded within a window of at most 10 ms, short enough that the fastest declared flash is never read as steady; a driven waveform reads as one period, not one change per edge
    def test_a_multiplexed_rail_and_a_driven_buzzer_each_read_as_one_period(self):
        self.assertLessEqual(panel.WINDOW_US, 10000)
        board = Board()
        board.output("PWR", 0)
        board.mode("anode", 1)
        board.mode("buzzer", 1)
        # 50 us of rail and a tone toggling every 250 us, for 100 ms.
        for step in range(400):
            board.at(step * 0.25)
            board.drive("buzzer", step % 2 == 0)
            if step % 32 == 0:
                board.drive("anode", 1)
                board.now += 50
                board.drive("anode", 0)
        board.at(200)
        for name in ("PWR", "BUZZER"):
            on = [name in shown for _, shown in board.changes]
            edges = sum(1 for a, b in zip([False] + on, on) if a != b)
            self.assertEqual(edges, 2, name)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: short enough that the fastest declared flash is never read as steady
    def test_the_fastest_declared_flash_is_read_as_a_flash_with_its_times(self):
        with open(os.path.join(REPOSITORY, "firmware", "params", "indication.declaration"),
                  encoding="utf-8") as handle:
            figures = dict(line.split("=", 1) for line in handle
                           if line.startswith("rhythm.") and "=" in line)
        times = [int(v.split()[0]) for k, v in figures.items() if int(v.split()[0])]
        half = min(times)
        self.assertGreater(half * 1000, panel.WINDOW_US)
        board = Board()
        board.output("anode", 1)
        board.output("ONE", 1)
        for beat in range(8):
            board.at(beat * half)
            board.drive("ONE", beat % 2)
        board.at(8 * half)
        self.assertEqual([shown for _, shown in board.changes], [{"ONE"}, set()] * 4)
        self.assertEqual([at for at, _ in board.changes],
                         [t * 1000 for beat in range(4)
                          for t in (2 * beat * half, (2 * beat + 1) * half + 10)])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: the buzzer sounds while its line is high
    def test_the_buzzer_needs_no_rail(self):
        board = Board()
        board.output("buzzer", 1)
        self.assertEqual(board.lit(), {"BUZZER"})


class ThePanelPortsAreThePartsPorts(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every indicator the records name, and the buzzer, are decoded from the emulated pins alone
    def test_the_ports_answer_in_a_run_that_is_not_the_simulated_machines(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        platform_file = base.render(
            base.PLATFORM_TEMPLATE, os.path.join(directory, "machine.repl"),
            {"PERIPHERALS": base.PERIPHERALS})
        script = os.path.join(directory, "ports.resc")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                'mach create "ports"\n'
                "machine LoadPlatformDescription @%s\n"
                "sysbus WriteDoubleWord 0x%X 0x1\n"
                "sysbus WriteDoubleWord 0x%X 0x20\n"
                "sysbus ReadDoubleWord 0x%X\n"
                "sysbus ReadDoubleWord 0x%X\n"
                "quit\n" % (platform_file, GPIOE + panel.MODER, GPIOB + panel.BSRR,
                             GPIOB + panel.ODR, GPIOE + panel.MODER))
        environment = {k: v for k, v in os.environ.items()
                       if k != "BREW_STATE_EMULATION_PERIPHERALS_DIR"}
        completed = subprocess.run(
            [provision.ensure(quiet=True)["emulator"], "--disable-xwt", "--console",
             "--hide-log", "--plain", script], env=environment, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=120)
        values = [line.strip() for line in completed.stdout.splitlines()
                  if line.strip().startswith("0x")]
        self.assertEqual(values, ["0x00000020", "0x00000001"], completed.stdout)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every indicator the records name, and the buzzer, are decoded from the emulated pins alone
    def test_the_models_offsets_and_reset_values_are_the_parts(self):
        svd = provision.ensure(quiet=True)["svd"]
        for port, base_address in (("B", GPIOB), ("E", GPIOE)):
            found, registers, _ = register_map.peripheral_map(svd, "GPIO" + port)
            self.assertEqual(found, base_address)
            for name in ("MODER", "OTYPER", "IDR", "ODR", "BSRR"):
                self.assertEqual(getattr(panel, name), registers[name], name)
        # The description declares these ports as copies of port A, so it holds
        # port A's reset value only. From it come the mode a debug pin resets in
        # (PA13) and the mode every other pin does (PA0); the reference manual
        # says port B's debug pins are PB3 and PB4 and port E has none.
        described = {p.findtext("name"): p for p in ElementTree.parse(svd).iter("peripheral")}
        reset = {r.findtext("name"): int(r.findtext("resetValue"), 0)
                 for r in described["GPIOA"].iter("register")}
        debug_mode, other_mode = (reset["MODER"] >> 2 * 13) & 3, reset["MODER"] & 3
        self.assertNotEqual(debug_mode, other_mode)
        self.assertEqual(sorted(panel.MODER_RESET), ["B", "E"])
        for port, debug_pins in (("B", (3, 4)), ("E", ())):
            self.assertEqual(described["GPIO" + port].get("derivedFrom"), "GPIOA")
            self.assertEqual(
                panel.MODER_RESET[port],
                sum((debug_mode if pin in debug_pins else other_mode) << 2 * pin
                    for pin in range(16)), port)
        # The model takes every other register to reset to zero.
        self.assertEqual((reset["OTYPER"], reset["ODR"]), (0, 0))


class TheCommandsReachTheEmulatedPins(unittest.TestCase):
    """The shipped runner and emulator side, with the pins read and driven from
    beside them."""

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every key the panel has arrives at the controller pin the board's records give it, where a physical press would arrive; commands take effect in the order received
    def test_a_press_command_pulls_the_recorded_pin_low_until_released(self):
        probe = Probe(self)
        session = Session(self, factory=probe.factory)
        session.output.next_of("started")
        # The core held, so that the firmware does not answer the power key by
        # driving the panel while its lines are read.
        probe.tell("halt 1")
        pins = panel_wiring()["keys"]
        inputs = panel.MODER_RESET["E"]
        for _, pin in pins.values():
            inputs &= ~(3 << 2 * pin)
        probe.write(GPIOE + panel.MODER, inputs)

        def low_after(*commands):
            session.send(*(commands + ("report",)))
            held = session.output.next_of("state")["keys_held"]
            value = probe.input_register()
            return held, {name for name, (_, pin) in pins.items() if not value >> pin & 1}

        self.assertEqual(low_after(), ([], set()))
        for key in KEYS:
            self.assertEqual(low_after("press " + key), ([key], {key}))
            self.assertEqual(low_after("release " + key), ([], set()))
        self.assertEqual(low_after("press PWR", "press PRG", "press TWO"),
                         (["PRG", "PWR", "TWO"], {"PWR", "PRG", "TWO"}))
        self.assertEqual(low_after("release PRG", "press PRG", "release PWR"),
                         (["PRG", "TWO"], {"PRG", "TWO"}))
        self.assertEqual(session.finish(), 0)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: A state line is emitted on every change of a decoded indicator or the buzzer, stamped with the simulated time of the change
    def test_driving_the_ports_emits_a_state_line_for_each_change(self):
        probe = Probe(self)
        session = Session(self, factory=probe.factory)
        session.output.next_of("started")
        # The core held, so that nothing but this test drives the ports.
        probe.tell("halt 1")
        wiring = panel_wiring()
        session.send("press MAN")

        def moder(reset, *pins):
            for pin in pins:
                reset = (reset & ~(3 << 2 * pin)) | (1 << 2 * pin)
            return reset

        def changed(shown):
            record = session.output.next_of("state", timeout=30)
            self.assertEqual(record["reason"], "change")
            self.assertEqual(record["keys_held"], ["MAN"])
            lit = {n for n, on in record["indicators"].items() if on}
            self.assertEqual(lit | ({"BUZZER"} if record["buzzer"] else set()), shown)
            return record

        anode, buzzer = wiring["anode"][1], wiring["buzzer"][1]
        pwr, water = wiring["keys"]["PWR"][1], wiring["low_water"][1]
        # The rail, then PWR's line low and the low-water line high.
        probe.write(GPIOB + panel.BSRR, 1 << anode)
        probe.write(GPIOB + panel.MODER, moder(panel.MODER_RESET["B"], anode, buzzer))
        probe.write(GPIOE + panel.MODER, moder(panel.MODER_RESET["E"], pwr))
        on = changed({"PWR"})
        probe.write(GPIOE + panel.BSRR, 1 << water)
        probe.write(GPIOE + panel.MODER, moder(panel.MODER_RESET["E"], pwr, water))
        changed({"PWR", "LOW_WATER"})
        probe.write(GPIOB + panel.BSRR, 1 << buzzer)
        changed({"PWR", "LOW_WATER", "BUZZER"})
        probe.write(GPIOB + panel.BSRR, 1 << (anode + 16))
        off = changed({"BUZZER"})
        self.assertGreater(off["sim_s"], on["sim_s"])
        probe.write(GPIOB + panel.BSRR, 1 << (buzzer + 16))
        changed(set())
        self.assertEqual(session.finish(), 0)


# --- C3: the lines and the commands ----------------------------------------------

class StateIsOneJsonObjectToALine(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: Each state line is one JSON object carrying simulated time, wall-clock time, the keys held, the indicators and buzzer as decoded from the pins, and the simulator's own truth under a separate, labelled member
    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: every state line, in both the JSON and the text output, carries the indicators and buzzer, simulated and wall time, and the simulator's truth of contact state and of each current, with its unit, labelled apart from what the firmware sees
    def test_a_report_carries_its_members_with_the_truth_apart(self):
        status, lines, _ = converse_with(b"report\n")
        self.assertEqual(status, 0)
        state = json.loads(lines[1])
        self.assertEqual(state, {
            "type": "state", "reason": "report", "sim_s": 1.5, "wall_s": 1.6,
            "keys_held": ["MAN", "PWR"],
            "indicators": {"LOW_WATER": False, "MAN": False, "ONE": True, "PRG": False,
                           "PWR": False, "TWO": False},
            "buzzer": True,
            "condition": None,
            "simulator_truth": {
                "label": runner.TRUTH_LABEL, "brew_temperature_c": 20.5,
                "steam_temperature_c": 21.0, "brew_pressure_bar": 0.25,
                "steam_pressure_bar": 0.0, "supply_voltage_v_rms": 230.0,
                "load_power_contact_closed": True, "coffee_heater_current_a_rms": 4.364,
                "steam_heater_current_a_rms": 0.0, "current_a_rms": 4.419,
                "proof_of_life_last_edge_s": 1.495, "proof_of_life_longest_gap_s": 0.011,
                "proof_of_life_shortest_high_s": 0.009, "proof_of_life_shortest_low_s": 0.00012,
                "contact_opened_s": None, "injected": ["steam-heater-open"]}})

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: A text form of the same report is readable by the builder
    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: every state line, in both the JSON and the text output, carries the indicators and buzzer, simulated and wall time, and the simulator's truth of contact state and of each current, with its unit, labelled apart from what the firmware sees
    def test_the_text_form_says_what_the_json_line_does(self):
        status, lines, _ = converse_with(b"report\nbogus\n", text=True)
        self.assertEqual(status, 0)
        self.assertTrue(lines[0].startswith("started: "))
        for said in ("report at 1.500 s", "wall 1.600 s", "keys held MAN PWR", "lit ONE",
                     "buzzer on", "condition none", runner.TRUTH_LABEL, "brew 20.500 C 0.250 bar",
                     "steam 21.000 C 0.000 bar", "supply 230.0 V", "contact closed",
                     "coffee heater 4.364 A", "steam heater 0.000 A", "current 4.419 A",
                     "last proof-of-life edge 1.495000 s", "longest gap 0.011000 s",
                     "shortest high phase 0.009000 s", "shortest low phase 0.000120 s",
                     "contact opened never", "injected steam-heater-open"):
            self.assertIn(said, lines[1])
        self.assertEqual(lines[2], "refused 'bogus': unknown command bogus")
        self.assertIn("stopped at 2.000 s simulated", lines[3])
        self.assertIn("largest lag 0.010 s", lines[3])
        with self.assertRaises(ValueError):
            json.loads(lines[1])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: A malformed, empty or unknown command, or an unknown key name, is answered with a refusal naming it and changes nothing
    def test_every_bad_command_is_refused_by_name_and_sends_nothing(self):
        bad = {
            "": "empty command", "   ": "empty command", "pres PWR": "pres",
            "PRESS PWR": "PRESS", "press": "press", "press PWR MAN": "press",
            "press pwr": "pwr", "release FOUR": "FOUR", "release": "release",
            "report now": "report", "stop now": "stop", "inject welded": "welded",
            "clear welded": "welded", "inject": "inject", "mains": "mains",
            "mains up": "mains", "mains on off": "mains", "�\x00": "�",
        }
        commands = "".join(c + "\n" for c in bad).encode("utf-8") + b"\xff\xfe\n"
        status, lines, machine = converse_with(commands)
        self.assertEqual(status, 0)
        self.assertEqual(machine.sent, ["start", "stop"])
        refusals = [json.loads(line) for line in lines[1:-1]]
        self.assertEqual([r["type"] for r in refusals], ["refusal"] * (len(bad) + 1))
        for refusal, (command, said) in zip(refusals, bad.items()):
            self.assertEqual(refusal["command"], command)
            self.assertIn(said, refusal["reason"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: commands take effect in the order received
    def test_commands_are_passed_on_in_order_and_nothing_after_stop(self):
        status, lines, machine = converse_with(
            b"press PWR\r\nwhat\nrelease PWR\n  press   MAN  \nstop\npress ONE")
        self.assertEqual(status, 0)
        self.assertEqual(machine.sent,
                         ["start", "press PWR", "release PWR", "press MAN", "stop"])
        self.assertEqual([json.loads(line)["type"] for line in lines],
                         ["started", "refusal", "stopped"])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: the inject and clear commands, which are refused until a leaf models a named failure
    def test_a_further_command_is_registered_into_the_same_loop(self):
        loop = runner.CommandLoop(KEYS)
        with self.assertRaises(runner.Refused):
            loop.handle("inject welded")
        loop.register("inject", lambda words: "inject " + words[0])
        self.assertEqual(loop.handle("inject welded"), "inject welded")

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: The commands and the line fields are described where the command that runs the machine is documented
    def test_every_command_and_line_field_is_documented(self):
        with open(os.path.join(base.EMULATION_DIR, "README.md"), encoding="utf-8") as handle:
            text = handle.read()
        section = text[text.index("## The simulated machine"):text.index("## What is here")]
        self.assertIn("task sim:run", section)
        self.assertIn("--format text", section)
        for command in runner.CommandLoop(KEYS).commands:
            self.assertIn("`%s" % command, section, command)
        status, lines, _ = converse_with(b"report\nbogus\n")
        records = [json.loads(line) for line in lines]
        records.append({"type": "error", "message": ""})
        for record in records:
            fields = dict(record)
            fields.update(fields.pop("simulator_truth", {}))
            fields.update(fields.pop("indicators", {}))
            for name in list(fields) + [record["type"]]:
                self.assertIn("`%s`" % name, section, name)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C3: No command is reachable over the controller's own protocol
    def test_the_machine_models_no_port_a_protocol_could_carry_a_command_over(self):
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            declared = [line for line in handle.read().splitlines()
                        if "@ sysbus" in line and not line.startswith("//")]
        for line in declared:
            self.assertNotRegex(line.lower(), r"uart|usart|usb|ethernet|\bcan")


# --- C4: the channels come from the records --------------------------------------

def synthetic_records(directory, edit=None):
    """Records of a made-up board, as Records and a pinout file; `edit` may alter
    the three record dictionaries and the pinout text first."""
    main = {"channels": [
        {"channel": "tst_sensor", "controller_pin": "PC0", "firmware_sensor": "S"},
        {"channel": "tst_key", "controller_pin": "PE2", "connector": "J821",
         "connector_pin": "3"},
        {"channel": "tst_pump", "controller_pin": "PA9", "firmware_drive": "TIM1_CH2"},
    ]}
    inputs = {"inputs": [{"converter_input": "ADC_CHANNEL_10", "controller_pin": "PC0"}]}
    wall = {"channels": [{"channel": "tst_heat", "far_channel": "tst_heat"}]}
    pinouts = ["| 3 | `PWR` group: two switches |\n"]
    if edit:
        edit(main, inputs, wall, pinouts)
    paths = []
    for name, data in (("main.yaml", main), ("inputs.yaml", inputs), ("wall.yaml", wall)):
        paths.append(os.path.join(directory, name))
        with open(paths[-1], "w", encoding="utf-8") as handle:
            yaml.safe_dump(data, handle)
    paths.append(os.path.join(directory, "pinouts.md"))
    with open(paths[-1], "w", encoding="utf-8") as handle:
        handle.write("".join(pinouts))
    return paths


MODELLED = [
    {"channel": "tst_sensor", "role": "sensor", "pin": ("C", 0), "converter_input": 0,
     "converter_channel": 10},
    {"channel": "tst_key", "role": "key", "pin": ("E", 2), "name": "PWR"},
    {"channel": "tst_pump", "role": "output", "pin": ("A", 9), "drive": "TIM1_CH2"},
]


class EveryModelledChannelIsOneTheRecordsName(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)

    def records(self, edit=None):
        paths = synthetic_records(self.directory, edit)
        return channels.Records(*paths[:3]), paths[3]

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: Every pin and converter channel the simulated machine models is resolved from the main board's pin allocation and converter-input records and the heater wall board's pin allocation record
    def test_the_modelled_set_is_the_records_channels_on_the_records_pins(self):
        wiring = channels.wiring()
        pins = record_pins()
        self.assertEqual(
            {entry["channel"] for entry in wiring},
            {"ntc_cof", "ntc_stm", "brew_an", "stmp_an", "pump_c_gate", "pump_s_gate",
             "heat_c_drv", "heat_s_drv", "amc_cs", "amc_drdy", "amc_reset", "anode_gate",
             "spi3_sck", "spi3_miso", "spi3_mosi", "pol_out", "zc_in",
             "buzzer", "lowwater_k", "key1", "key2", "key3", "key4", "key5",
             "wt1_data", "wt1_clk", "wt2_data", "wt2_clk", "pt1_cs", "pt2_cs", "spare_an2",
             "curr1_an", "curr2_an", "mains_pres_c", "mains_pres_s"})
        for entry in wiring:
            self.assertEqual(tuple(entry["pin"]), pins[entry["channel"]], entry["channel"])
        self.assertEqual(
            {e["channel"]: e["converter_channel"] for e in wiring if e["role"] == "sensor"},
            {"ntc_cof": 10, "ntc_stm": 11, "brew_an": 3, "stmp_an": 8})
        self.assertEqual(channels.wiring_faults(wiring), [])
        self.assertEqual(channels.key_name_faults(), [])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: Every pin and converter channel the simulated machine models is resolved from the records
    def test_the_channels_the_models_stand_for_are_numbered_as_the_firmware_numbers_them(self):
        def members(header, prefix):
            with open(os.path.join(REPOSITORY, "firmware", "include", header),
                      encoding="utf-8") as handle:
                return re.findall(r"^\s*(%s[A-Z_]+)\s*(?:=\s*0)?,?\s*(?:/\*.*)?$" % prefix,
                                  handle.read(), re.M)

        sensors = members("hw_interface.h", "HW_SENSOR_")
        self.assertEqual(tuple(sensors[:4]), channels.CONVERTER_SENSORS)
        outputs = [m for m in members("machine_actuation.h", "ACTUATION_CHANNEL_")
                   if not m.endswith("_COUNT")]
        self.assertEqual(tuple(outputs), channels.ACTUATION_CHANNELS)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: Every pin and converter channel the simulated machine models is resolved from the records
    def test_the_models_are_wired_from_that_set(self):
        svd = provision.ensure(quiet=True)["svd"]
        wiring = channels.wiring()
        moved = [dict(e) for e in wiring]
        for entry in moved:
            if entry["role"] == "mains_data_ready":
                entry["pin"] = ("D", 7)
            if entry["channel"] == "key1":
                entry["pin"] = ("E", 9)
            if entry["channel"] == "ntc_cof":
                entry["converter_channel"] = 17
        before = runner.settings(wiring, svd)
        after = runner.settings(moved, svd)
        spi = register_map.peripheral_map(svd, "SPI3")[0]
        converter = register_map.peripheral_map(svd, "ADC1")[0]
        model = register_map.model_constants("adc1")
        self.assertIn((spi + 0x3B0, 2 * 16 + 6), before["WRITES"])
        self.assertIn((spi + 0x3B0, 3 * 16 + 7), after["WRITES"])
        self.assertIn((converter + model["CHANNEL_BASE"], 17), after["WRITES"])
        self.assertEqual(before["PANEL"]["keys"]["PWR"], ("E", 2))
        self.assertEqual(after["PANEL"]["keys"]["PWR"], ("E", 9))
        self.assertTrue(any("key1" in f for f in channels.wiring_faults(moved)))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: a check over the whole set of modelled channels fails for one the records do not name or one wired to a pin other than the records give
    def test_an_unnamed_channel_or_another_pin_converter_channel_or_drive_is_a_fault(self):
        records, _ = self.records()
        self.assertEqual(channels.wiring_faults(MODELLED, records), [])
        for index, change, said in (
                (0, {"channel": "tst_other"}, "names no channel tst_other"),
                (0, {"pin": ("C", 1)}, "tst_sensor is modelled on PC1"),
                (0, {"converter_channel": 11}, "converter channel 11"),
                (1, {"pin": ("E", 3)}, "tst_key is modelled on PE3"),
                (2, {"drive": "TIM1_CH1"}, "driven by TIM1_CH1")):
            with self.subTest(change=change):
                modelled = [dict(e) for e in MODELLED]
                modelled[index].update(change)
                faults = channels.wiring_faults(modelled, records)
                self.assertEqual(len(faults), 1, faults)
                self.assertIn(said, faults[0])

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: a check over the whole set of modelled channels fails for one the records do not name or one wired to a pin other than the records give
    def test_a_model_the_set_has_no_channel_for_is_a_fault(self):
        wiring = channels.wiring()
        self.assertEqual(channels.model_faults(wiring), [])
        for name, behind in channels.MODEL_CHANNELS.items():
            with self.subTest(model=name):
                faults = channels.model_faults([e for e in wiring if not behind(e)])
                self.assertTrue(any(" %s " % name in f for f in faults), faults)
        path = os.path.join(self.directory, "machine.repl.in")
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text + "\ntstModel: Python.PythonPeripheral @ sysbus <0x50000000, +0x4>\n")
        with self.assertRaisesRegex(channels.RecordError, "model tstModel has no channel"):
            channels.checked_wiring(platform=path)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: Every pin and converter channel the simulated machine models is resolved from the records
    def test_the_older_checks_read_the_mains_chips_pins_from_the_same_set(self):
        self.assertEqual(
            base.mains_chip_pins(),
            {e["role"][len("mains_"):]: e["pin"] for e in channels.wiring()
             if e["channel"] in ("amc_cs", "amc_drdy", "amc_reset")})
        path = os.path.join(self.directory, "main.yaml")
        for content in ("channels: [", "channels: []\n",
                        "channels:\n  - {channel: amc_cs, controller_pin: PZ99}\n"):
            with self.subTest(content=content):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(content)
                with self.assertRaisesRegex(base.EmulationError, "main.yaml"):
                    base.mains_chip_pins(path)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every key the panel has arrives at the controller pin the board's records give it, where a physical press would arrive
    def test_a_line_recorded_where_no_model_answers_for_it_is_refused(self):
        path = os.path.join(self.directory, "main.yaml")
        for channel, pin, said in (
                ("key1", "PD3", "no panel model serves port D"),
                ("anode_gate", "PA2", "no panel model serves port A"),
                ("buzzer", "PC9", "no panel model serves port C"),
                ("lowwater_k", "PD4", "no panel model serves port D"),
                ("amc_drdy", "PC7", "wires to no interrupt"),
                ("amc_drdy", "PE6", "wires to no interrupt")):
            with self.subTest(channel=channel, pin=pin):
                with open(channels.PIN_RECORD, encoding="utf-8") as handle:
                    record = yaml.safe_load(handle)
                for entry in record["channels"]:
                    if entry["channel"] == channel:
                        entry["controller_pin"] = pin
                with open(path, "w", encoding="utf-8") as handle:
                    yaml.safe_dump(record, handle)
                with self.assertRaisesRegex(channels.RecordError,
                                            "%s is on %s, .*%s" % (channel, pin, said)):
                    channels.checked_wiring(channels.Records(pin_record=path))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C2: Every key the panel has arrives at the controller pin the board's records give it, where a physical press would arrive
    def test_the_ports_the_check_allows_are_the_ones_the_machine_gives_the_panel(self):
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            text = handle.read()
        given = []
        for port in "ABCDE":
            block = text[text.index("\ngpioPort%s:" % port) + 1:].split("\n\n")[0]
            if '/gpio%s.py"' % port.lower() in block:
                with open(os.path.join(base.PERIPHERALS, "gpio%s.py" % port.lower()),
                          encoding="utf-8") as handle:
                    if "import panel" in handle.read():
                        given.append(port)
        self.assertEqual(tuple(given), panel.PORTS)
        self.assertEqual(channels.interrupt_pins(), {("A", 10), ("C", 6)})

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: A channel the records do not name is absent from the models
    def test_a_record_that_drops_a_channel_leaves_nothing_to_model_it_by(self):
        for dropped in ("buzzer", "key3", "amc_drdy", "spi3_miso", "ntc_stm", "heat_s_drv"):
            with self.subTest(dropped=dropped):
                with open(channels.PIN_RECORD, encoding="utf-8") as handle:
                    record = yaml.safe_load(handle)
                record["channels"] = [e for e in record["channels"] if e["channel"] != dropped]
                path = os.path.join(self.directory, "main.yaml")
                with open(path, "w", encoding="utf-8") as handle:
                    yaml.safe_dump(record, handle)
                with self.assertRaises(channels.RecordError):
                    channels.wiring(channels.Records(pin_record=path))
        path = os.path.join(self.directory, "wall.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            yaml.safe_dump({"channels": [{"channel": "heat_c_drv", "far_channel": "heat_c_drv"}]},
                           handle)
        with self.assertRaises(channels.RecordError):
            channels.wiring(channels.Records(wall_record=path))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: a check fails for a record that cannot be read
    def test_an_empty_or_malformed_record_is_refused_by_name(self):
        for content in ("", "channels: [", "- a list\n", "channels: nothing\n", "other: 1\n"):
            with self.subTest(content=content):
                path = os.path.join(self.directory, "bad.yaml")
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(content)
                with self.assertRaisesRegex(channels.RecordError, "bad.yaml"):
                    channels.Records(pin_record=path)
        with self.assertRaises(channels.RecordError):
            channels.panel_pin_words(os.path.join(self.directory, "absent.md"))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: The panel's key names are the words the indication declaration uses, held in one name table that pins each name to the record's key channel
    def test_the_names_are_the_declarations_words(self):
        header = os.path.join(REPOSITORY, "firmware", "include", "indication_declaration.h")
        with open(header, encoding="utf-8") as handle:
            text = handle.read()
        words = text[text.index("#define INDICATION_KEY_WORDS"):]
        words = words[:words.index("}")].split('"')[1::2]
        self.assertEqual([name for name, _ in channels.KEY_NAMES], words)
        with open(channels.PIN_RECORD, encoding="utf-8") as handle:
            for entry in yaml.safe_load(handle)["channels"]:
                self.assertNotIn("name", entry)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: a check fails when a name is pinned to a channel other than the one the panel connector pin gives it
    def test_a_name_pinned_to_another_channel_is_a_fault(self):
        swapped = (("PWR", "key2"), ("MAN", "key1")) + channels.KEY_NAMES[2:]
        faults = channels.key_name_faults(swapped)
        self.assertEqual(len(faults), 2, faults)
        self.assertTrue(channels.key_name_faults(channels.KEY_NAMES[:-1]))
        records, pinouts = self.records()
        self.assertEqual(channels.key_name_faults((("PWR", "tst_key"),), records, pinouts), [])

        def moved(main, inputs, wall, text):
            text[0] = "| 4 | `PWR` group: two switches |\n"

        records, pinouts = self.records(moved)
        self.assertTrue(channels.key_name_faults((("PWR", "tst_key"),), records, pinouts))

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C4: The round gate's emulation read list names every record the runner or its checks read, so a change to one selects the emulation tier
    def test_every_record_read_selects_the_emulation_tier(self):
        read = (channels.PIN_RECORD, channels.INPUT_MAP, channels.WALL_RECORD,
                channels.CONNECTOR_PINOUTS)
        for path in read:
            relative = os.path.relpath(path, REPOSITORY)
            with self.subTest(record=relative):
                self.assertIn(relative, round_gate.EMULATION_READS)


# --- C5: no clock is kept --------------------------------------------------------

class TheModelsOfferNoSensingTheBoardsDoNotProvide(unittest.TestCase):
    """The set of channels the machine presents, held to the boards' records by
    what each lets the firmware observe, and the models behind the channels with
    no sensor, run on the host."""

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C1: The models measure aggregate neutral current only, with no per-heater sense and no relay or valve readback
    def test_nothing_presented_is_a_per_heater_current_a_relay_or_a_valve_readback(self):
        wiring = channels.wiring()
        self.assertEqual(channels.wiring_faults(wiring), [])
        by_role = {}
        for entry in wiring:
            by_role.setdefault(entry["role"], set()).add(entry["channel"])
        # Every channel, by what the firmware can learn through it. A channel
        # added to the set has to be put here, in a role, to pass.
        self.assertEqual(by_role, {
            # What the firmware's converter reads: two temperatures and two
            # pressures.
            "sensor": {"ntc_cof", "ntc_stm", "brew_an", "stmp_an"},
            # The mains measurement chip and its bus: the aggregate neutral
            # current and the supply voltage.
            "mains_select": {"amc_cs"}, "mains_data_ready": {"amc_drdy"},
            "mains_reset": {"amc_reset"}, "mains_clock": {"spi3_sck"},
            "mains_data_in": {"spi3_miso"}, "mains_data_out": {"spi3_mosi"},
            "zero_cross": {"zc_in"}, "key": {"key1", "key2", "key3", "key4", "key5"},
            # Driven by the controller.
            "proof_of_life": {"pol_out"},
            "output": {"pump_c_gate", "pump_s_gate", "heat_c_drv", "heat_s_drv"},
            "panel_anode": {"anode_gate"}, "panel_buzzer": {"buzzer"},
            "panel_low_water": {"lowwater_k"},
            # No sensor behind any of these.
            "uncommitted_line": {"wt1_data", "wt1_clk", "wt2_data", "wt2_clk"},
            "uncommitted_select": {"pt1_cs", "pt2_cs"},
            "uncommitted_analogue": {"spare_an2", "curr1_an", "curr2_an"},
            "presence_line": {"mains_pres_c", "mains_pres_s"},
        })
        # The sensing the plant stands behind is the four temperature and
        # pressure channels' and the mains chip's: no other converter input,
        # and so neither current-sensing header, is given a plant figure.
        self.assertEqual({e["converter_input"] for e in wiring if "converter_input" in e},
                         {0, 1, 2, 3})
        self.assertEqual(sorted(base_plant.SENSOR_QUANTITY_BY_CONVERTER_INPUT), [0, 1, 2, 3])
        # No relay or valve contact is read back: the record names none as an
        # input, and the interlock's contact is seen only by what it lets draw.
        values = runner.settings(wiring, provision.ensure(quiet=True)["svd"])
        self.assertEqual(sorted(values["DRIVEN"]), sorted(
            by_role["uncommitted_line"] | by_role["uncommitted_select"]
            | by_role["uncommitted_analogue"] | by_role["presence_line"]))
        # And what each writes, None standing for the value given.
        svd = provision.ensure(quiet=True)["svd"]
        adc, spi, port = (register_map.model_constants(n) for n in ("adc1", "spi3", "gpiod"))
        adc_at, spi_at, port_at = (register_map.peripheral_map(svd, n)[0]
                                   for n in ("ADC1", "SPI3", "GPIOD"))
        expected = {"mains_pres_c": ("line", ("E", 15)), "mains_pres_s": ("line", ("B", 11))}
        for channel, pin in (("wt1_data", 5), ("wt1_clk", 6), ("wt2_data", 2), ("wt2_clk", 3)):
            expected[channel] = ("writes", [(port_at + port["EXTERNAL_BASE"] + 4 * pin, None)])
        for probe, channel in enumerate(("pt1_cs", "pt2_cs")):
            expected[channel] = ("writes", [(spi_at + spi["PROBE_VALUE_BASE"] + 4 * probe, None)])
        for channel, number in (("spare_an2", 16), ("curr1_an", 14), ("curr2_an", 15)):
            expected[channel] = ("writes", [(adc_at + adc["SPARE_SELECT"], number),
                                            (adc_at + adc["SPARE_VALUE"], None)])
        self.assertEqual(values["DRIVEN"], expected)
        # The one current the supply gives is the aggregate, on the one chip.
        self.assertEqual([m for m in vars(mains_plant.MainsPlant)
                          if m.endswith("current_amps")], ["current_amps"])

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_the_channels_with_no_sensor_are_the_records_own_and_none_has_a_firmware_channel(self):
        records = channels.Records()
        named = (channels.LOAD_CELL_LINES + channels.PROBE_SELECTS + channels.SPARE_ANALOGUE)
        self.assertEqual(set(named), {"wt1_data", "wt1_clk", "wt2_data", "wt2_clk", "pt1_cs",
                                      "pt2_cs", "spare_an2", "curr1_an", "curr2_an"})
        presented = {e["channel"] for e in channels.wiring()}
        for channel in named + channels.MAINS_PRESENCE_LINES:
            with self.subTest(channel=channel):
                self.assertIn(channel, presented)
                entry = records.entry(channel)
                self.assertNotIn("firmware_sensor", entry)
                self.assertNotIn("firmware_channel", entry)
        # What later increments commit stays out of the models.
        for channel in ("ntc_wand", "tank_level", "knob_hot", "knob_steam", "flow_in"):
            self.assertNotIn(channel, presented)

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_drive_is_taken_for_those_channels_alone_and_within_their_range(self):
        loop = runner.CommandLoop(KEYS)
        for command in ("drive wt1_data 1", "drive mains_pres_s 0", "drive pt2_cs 255",
                        "drive curr1_an 4294967295", "drive spare_an2 0"):
            self.assertEqual(loop.handle(command), command)
        for command, said in (
                ("drive", "channel name and a value"), ("drive wt1_data", "and a value"),
                ("drive wt1_data 1 1", "and a value"), ("drive ntc_cof 1", "unknown channel"),
                ("drive key1 0", "unknown channel"), ("drive wt1_data 2", "from 0 to 1"),
                ("drive pt1_cs 256", "from 0 to 255"),
                ("drive curr2_an 4294967296", "from 0 to 4294967295"),
                ("drive spare_an2 -1", "whole number"), ("drive spare_an2 high", "whole number"),
                ("drive spare_an2 \u0663", "whole number")):
            with self.subTest(command=command):
                with self.assertRaisesRegex(runner.Refused, said):
                    loop.handle(command)

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_driven_line_reads_at_its_level_unless_analogue_or_driven_by_the_controller(self):
        board = panel.Panel()
        board.configure({"PWR": ("E", 2)}, ("E", 12), ("B", 5), ("B", 2))
        board.drive_line("E", 15, 1)
        self.assertEqual(board.read("E", panel.IDR) >> 15 & 1, 0, "analogue reads low")
        board.write("E", panel.MODER, panel.MODER_RESET["E"] & ~(3 << 30), 0)
        for level in (1, 0, 1):
            board.drive_line("E", 15, level)
            self.assertEqual(board.read("E", panel.IDR) >> 15 & 1, level)
        # An output holds its own line.
        board.write("E", panel.MODER, (panel.MODER_RESET["E"] & ~(3 << 30)) | (1 << 30), 1)
        self.assertEqual(board.read("E", panel.IDR) >> 15 & 1, 0)

        port = selected._Model("gpiod")
        at = register_map.model_constants("gpiod")
        window = at["EXTERNAL_BASE"] + 4 * 5
        port.write(window, 1)
        self.assertEqual(port.read(window), 1)
        self.assertEqual(port.read(at["IDR"]) >> 5 & 1, 0, "analogue reads low")
        port.write(at["MODER"], 0xFFFFFFFF & ~(3 << 10))
        for level in (1, 0, 1):
            port.write(window, level)
            self.assertEqual(port.read(at["IDR"]) >> 5 & 1, level)
        # The other pins read as before, and an output holds its own line.
        port.write(at["BSRR"], 1 << 11)
        self.assertEqual(port.read(at["IDR"]), (1 << 11) | (1 << 5))
        port.write(at["MODER"], (0xFFFFFFFF & ~(3 << 10)) | (1 << 10))
        self.assertEqual(port.read(at["IDR"]) >> 5 & 1, 0)

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_spare_converter_input_answers_the_figure_it_is_held_at(self):
        adc = selected._Model("adc1")
        at = register_map.model_constants("adc1")
        for channel in (14, 15, 16):
            adc.write(at["SPARE_SELECT"], channel)
            adc.write(at["SPARE_VALUE"], 0)
        adc.write(at["CHANNEL_BASE"], 10)
        adc.write(at["INJECT_BASE"], 1234)
        for channel, figure in ((14, 0xFFFF), (15, 1), (16, 0xFFFFFFFF), (14, 7)):
            with self.subTest(channel=channel, figure=figure):
                adc.write(at["SPARE_SELECT"], channel)
                adc.write(at["SPARE_VALUE"], figure)
                adc.write(at["SQR1"], channel << at["SQR1_SQ1_SHIFT"])
                self.assertEqual(adc.read(at["DR"]), figure)
        # A wired input is untouched by them, and a channel nothing names reads
        # as nothing.
        adc.write(at["SQR1"], 10 << at["SQR1_SQ1_SHIFT"])
        self.assertEqual(adc.read(at["DR"]), 1234)
        adc.write(at["SQR1"], 5 << at["SQR1_SQ1_SHIFT"])
        self.assertEqual(adc.read(at["DR"]), 0)
        # A conversion started on a spare channel is counted, so a count of
        # none says none was started.
        adc.write(at["CR"], at["CR_ADEN"])
        self.assertEqual(adc.read(at["SPARE_READS"]), 0)
        for count, channel in enumerate((14, 15, 16), 1):
            adc.write(at["SQR1"], channel << at["SQR1_SQ1_SHIFT"])
            adc.write(at["CR"], at["CR_ADSTART"])
            self.assertEqual(adc.read(at["SPARE_READS"]), count)

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_selected_probe_converter_answers_the_byte_it_is_held_at(self):
        port = selected._Model("spi3")
        at = register_map.model_constants("spi3")
        window = at["PROBE_PIN_BASE"]
        port.write(window, 48)
        port.write(window + 4, 49)
        port.write(at["PROBE_VALUE_BASE"] + 4, 0x5A)
        pins = port.bus.words
        pins.update({0x58020C00: 0x5, 0x58020C14: 0x3})
        port.write(at["CFG2"], at["CFG2_MASTER"])
        port.write(at["CR1"], at["CR1_SPE"] | at["CR1_CSTART"])

        def exchange():
            port.write(at["TXDR"], 0)
            return port.read(at["RXDR"])

        # Both selects held high: deselected, the idle line, nothing exchanged.
        self.assertEqual(exchange(), 0xFF)
        self.assertEqual(port.read(at["PROBE_BYTES"]), 0)
        pins[0x58020C14] = 0x1
        self.assertEqual(exchange(), 0x5A)
        pins[0x58020C14] = 0x2
        self.assertEqual(exchange(), 0xFF, "a probe nothing has driven is the idle line")
        self.assertEqual(port.read(at["PROBE_BYTES"]), 2)

    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_the_new_windows_shadow_no_register_the_part_declares(self):
        svd = provision.ensure(quiet=True)["svd"]
        adc = register_map.model_constants("adc1")
        port = register_map.model_constants("gpiod")
        spi = register_map.model_constants("spi3")
        for name, offsets in (
                ("ADC1", [adc[n] for n in ("SPARE_SELECT", "SPARE_VALUE", "SPARE_READS")]),
                ("GPIOD", [port["EXTERNAL_BASE"] + 4 * pin for pin in range(port["PINS"])]),
                ("SPI3", [spi["PROBE_PIN_BASE"], spi["PROBE_PIN_BASE"] + 4,
                          spi["PROBE_VALUE_BASE"], spi["PROBE_VALUE_BASE"] + 4,
                          spi["PROBE_BYTES"]])):
            declared = register_map.declared_offsets(svd, name)
            for offset in offsets:
                with self.subTest(peripheral=name, offset=hex(offset)):
                    self.assertNotIn(offset, declared)


class NoClockSurvivesAPowerCycle(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C5: stopping the simulated machine and starting it again begins its time from zero
    def test_a_second_start_begins_from_zero(self):
        def run_for(sim_s):
            session = Session(self)
            session.output.next_of("started")
            session.send("report")
            first = session.output.next_of("state")
            if sim_s:
                wait_for_sim(session.send, session.output, sim_s)
            session.send("stop")
            last = session.output.next_of("stopped")
            self.assertEqual(session.finish(), 0)
            return first, last

        _, ran = run_for(2.0)
        again, _ = run_for(0)
        self.assertGreater(ran["sim_s"], 2.0)
        self.assertLess(again["sim_s"], 1.0)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C5: The emulated machine models no battery-backed or retained clock, and no start passes the firmware the host's date or the earlier run's time
    def test_the_machine_has_no_clock_and_is_given_no_date(self):
        svd = provision.ensure(quiet=True)["svd"]
        rtc = register_map.peripheral_map(svd, "RTC")[0]
        spans = []
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        for index, line in enumerate(lines):
            if line.startswith("//") or "@ sysbus" not in line:
                continue
            address = line.split("@ sysbus", 1)[1].strip().lstrip("<").split(",")[0]
            if address:
                size = 0x400
                if index + 1 < len(lines) and lines[index + 1].strip().startswith("size:"):
                    size = int(lines[index + 1].split(":")[1], 16)
                spans.append((int(address, 16), size))
        self.assertGreater(len(spans), 10)
        for clock in (rtc, 0x38800000):   # the clock and the battery-backed SRAM
            self.assertFalse([s for s in spans if s[0] <= clock < s[0] + s[1]], hex(clock))
        given = [runner.SCRIPT_TEMPLATE, runner.CONTROLLER]
        for path in given:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for word in ("DateTime", "RealTimeClock", "time.time", "SetClock", "rtc"):
                self.assertNotIn(word, text, path)
        values = runner.settings(channels.wiring(), svd)
        self.assertLess(max(v for _, v in values["WRITES"]), 10 ** 8)


# --- C6: real-time pace ----------------------------------------------------------

#: The marker a hosted runner sets in its environment.
HOSTED_MARKER = "GITHUB_ACTIONS"


def pace_processors(sysctl=None):
    """The processors the emulator keeps pace on: a laptop with performance and
    efficiency cores keeps pace only on its performance cores, so their count is
    the load a run can carry and still be judged; any other computer gives its
    processor count."""
    def read(name):
        try:
            return int(subprocess.run(["sysctl", "-n", name], capture_output=True, text=True,
                                      check=True, timeout=5).stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    read = read if sysctl is None else sysctl
    levels = read("hw.nperflevels")
    performance = read("hw.perflevel0.physicalcpu")
    if levels is not None and levels > 1 and performance:
        return performance
    return os.cpu_count()


def judge_pace(case, stopped, environment, record=sys.stderr, processors=None):
    """Hold a run's pace to within 2 % on the builder's computer; on a hosted
    runner, or on a laptop loaded past the processors the pace is judged against
    (its processor count, or the count the caller gives), record it and skip the
    assertion, saying why."""
    processors = os.cpu_count() if processors is None else processors
    ratio = stopped["sim_s"] / stopped["wall_s"]
    figures = "simulated %.3f s in %.3f s of wall clock, ratio %.5f, load average %s" % (
        stopped["sim_s"], stopped["wall_s"], ratio, stopped["load_average"])
    record.write("\npace: %s\n" % figures)
    if environment.get(HOSTED_MARKER) == "true":
        case.skipTest("a hosted runner's speed is not the builder's laptop's, so the pace is "
                      "recorded and not asserted: %s" % figures)
    if stopped["load_average"][0] > processors:
        case.skipTest("not judged: the laptop's one-minute load average %.2f exceeds its %d "
                      "processors the pace is judged against, so the run measured the other work "
                      "sharing it, not the "
                      "emulator: %s" % (stopped["load_average"][0], processors, figures))
    case.assertAlmostEqual(ratio, 1.0, delta=0.02, msg=figures)


class ThePaceIsHeld(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C6: A free-running run of at least 60 s with the plant coupled, the mains chip sampled at the firmware's rate and the panel reporting asserts that simulated time stays within 2 % of wall-clock time
    def test_a_minute_of_free_running_keeps_within_two_percent_of_the_wall_clock(self):
        probe = Probe(self)
        session = Session(self, factory=probe.factory)
        session.output.next_of("started")
        # The panel reporting, change lines included: a flashing indicator.
        wiring = panel_wiring()
        anode, pwr = wiring["anode"][1], wiring["keys"]["PWR"][1]
        # Once the firmware has set the panel's lines up and left them in standby.
        wait_for_sim(session.send, session.output, 0.5)
        probe.write(GPIOB + panel.BSRR, 1 << anode)
        probe.write(GPIOB + panel.MODER,
                    (panel.MODER_RESET["B"] & ~(3 << 2 * anode)) | (1 << 2 * anode))
        began = time.monotonic()
        mode = panel.MODER_RESET["E"]
        lit = False
        while time.monotonic() - began < 62:
            lit = not lit
            probe.write(GPIOE + panel.MODER,
                        (mode & ~(3 << 2 * pwr)) | ((1 if lit else 0) << 2 * pwr))
            session.send("report")
            time.sleep(1.0)
        session.send("stop")
        stopped = session.output.next_of("stopped")
        self.assertEqual(session.finish(), 0)
        records = [json.loads(line) for line in session.output.all]
        reasons = [r.get("reason") for r in records]
        self.assertGreater(reasons.count("change"), 20)
        self.assertGreater(reasons.count("report"), 20)
        self.assertGreaterEqual(stopped["wall_s"], 60.0)
        self.assertEqual(stopped["plant_steps_refused"], 0)
        # Raised at the sample rate over the simulated time the run reached.
        self.assertAlmostEqual(stopped["mains_samples_raised"], stopped["sim_s"] / SAMPLE_PERIOD_S,
                               delta=stopped["sim_s"] / SAMPLE_PERIOD_S * 0.01)
        # And the firmware takes them, so the pace is that of a machine doing its work.
        self.assertGreater(stopped["mains_samples_read"],
                           stopped["mains_samples_raised"] * 0.98)
        self.assertEqual(len(stopped["load_average"]), 3)
        judge_pace(self, stopped, os.environ)

    # SOL-SIMULATED-MACHINE-RUNS-THE-TARGET-IMAGE-ON-A-LAPTOP-WITH-A-PANEL.C6: On a hosted runner, known by the runner's own continuous-integration marker, it records the ratio and reports the assertion skipped with the reason; on a laptop whose load average exceeds its processor count the run is reported not judged; in a judged run a miss fails and the figure is not relaxed
    def test_a_miss_fails_on_the_laptop_and_is_skipped_with_its_ratio_on_a_hosted_runner(self):
        def stopped(sim):
            return {"sim_s": sim, "wall_s": 100.0, "load_average": [1.0, 2.0, 3.0]}

        said = io.StringIO()
        for sim in (98.0001, 100.0, 101.9999):
            judge_pace(self, stopped(sim), {}, said)
        for sim in (97.9, 102.1, 50.0):
            with self.subTest(sim=sim):
                with self.assertRaises(AssertionError):
                    judge_pace(self, stopped(sim), {}, said)
        with self.assertRaisesRegex(unittest.SkipTest, "ratio 0.50000.*load average"):
            judge_pace(self, stopped(50.0), {HOSTED_MARKER: "true"}, said)
        self.assertIn("ratio 0.50000", said.getvalue())
        # On a laptop loaded past its processors the run is not judged, and says so;
        # at its processor count it is judged, so a miss there still fails.
        def loaded(sim, load):
            return {"sim_s": sim, "wall_s": 100.0, "load_average": [load, 2.0, 3.0]}

        with self.assertRaisesRegex(unittest.SkipTest, "not judged.*7.60 exceeds its 4.*ratio 0.90000"):
            judge_pace(self, loaded(90.0, 7.6), {}, said, processors=4)
        with self.assertRaises(AssertionError):
            judge_pace(self, loaded(90.0, 4.0), {}, said, processors=4)
        judge_pace(self, loaded(100.0, 4.0), {}, said, processors=4)
        # Wall clock and simulated time are both measured to the stop command.
        self.assertEqual(
            runner.stopped_record(dict(sim_us="3000000", wall_us="6000000", plant_ms="2999",
                                       plant_lag_ms="10",
                                       plant_refused="0", samples_raised="1",
                                       samples_read="1"), (1, 2, 3))["pace"], 0.5)


if __name__ == "__main__":
    unittest.main()
