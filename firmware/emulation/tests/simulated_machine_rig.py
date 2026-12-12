"""The rig the simulated machine's suites share: the runner driven in this process
over a pipe, a scripted stand-in for the emulator's side, and the shipped
emulator-side script run on the host over a real plant bridge. It holds no test."""

import io
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, HERE)

import mains_plant  # noqa: E402
import panel  # noqa: E402
import provision  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_simulated_machine as runner  # noqa: E402
import simulated_channels as channels  # noqa: E402

KEYS = ("PWR", "MAN", "ONE", "TWO", "PRG")
ARTEFACT = {}


class Access:
    def __init__(self, kind, offset=0, value=0):
        self.IsInit = kind == "init"
        self.IsRead = kind == "read"
        self.IsWrite = kind == "write"
        self.Offset = offset
        self.Value = value


class Bus:
    """The system bus as a model reading another peripheral sees it: the words
    the test puts there, and zero everywhere else."""

    def __init__(self):
        self.words = {}
        self.SystemBus = self
        self.TimeElapsed = self.ElapsedVirtualTime = self
        self.TotalMicroseconds = 0

    def GetMachine(self):
        return self

    def GetCurrentCPU(self):
        return self

    def SyncTime(self):
        pass

    def ReadDoubleWord(self, address):
        return self.words.get(address, 0)


class HostModel:
    """A peripheral model executed on the host as the emulator executes it: one
    namespace, the script run afresh for each access."""

    def __init__(self, name):
        path = os.path.join(base.PERIPHERALS, "%s.py" % name)
        with open(path, encoding="utf-8") as handle:
            self.code = compile(handle.read(), path, "exec")
        self.bus = Bus()
        self.namespace = {"self": self.bus}
        self.access(Access("init"))

    def access(self, request):
        self.namespace["request"] = request
        exec(self.code, self.namespace)
        return request.Value

    def read(self, offset):
        return self.access(Access("read", offset))

    def write(self, offset, value):
        self.access(Access("write", offset, value))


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
                "pol_us=-1 pol_gap_us=0 pol_high_us=-1 pol_low_us=-1 opened_us=-1 opened_by= injected="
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
                             "plant_refused=%d samples_raised=7 samples_first_raised=3 samples_read=6" % self.refused))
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
                                 "opened_us=-1 opened_by= "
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


class ControllerRig(object):
    """The shipped emulator-side script run on the host over a real plant bridge,
    with the emulator's objects stood in for. `scenario` is run as the emulation
    would be: it moves the clock, gives commands and lets ticks pass."""

    def __init__(self, bridge, scenario, raised=0, read=0, first_raised=0):
        self.bridge = bridge
        self.clock = [0]
        self.commanded = [0, 0, 0, 0]
        self.sent = []          # (line, the plant's time as it was sent)
        directory = tempfile.mkdtemp()
        try:
            self._run(directory, scenario, raised, read, first_raised)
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

    def _run(self, directory, scenario, raised, read, first_raised):
        rig = self
        values = runner.settings(channels.wiring(), provision.ensure(quiet=True)["svd"])
        figures = {values["SOURCE_RAISED"]: raised, values["SAMPLES_READ"]: read,
                   values["SOURCE_FIRST_RAISED"]: first_raised}
        values.update({"PORT": 0, "PERIPHERALS": base.PERIPHERALS, "STORE_SYMBOL": "store",
                       "FAULT_LOG_SYMBOL": "fault_log", "START_LOG_SYMBOL": "start_log",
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


#: The marker a hosted runner sets in its environment.
HOSTED_MARKER = "GITHUB_ACTIONS"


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
