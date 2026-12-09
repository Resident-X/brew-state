# The emulator's side of the simulated machine: it wires the models to the board,
# lets the core run free, and answers the runner over a local socket.
#
# Everything that changes or reads the machine happens on the emulator's own time:
# a clock entry every millisecond of simulated time takes the runner's commands in
# the order they arrived and brings the panel's decoding up to now. The emulator
# itself holds simulated time to the host's clock, never ahead of it.
#
# The runner defines SETTINGS_FILE before including this: a file of Python
# literals naming the socket's PORT, the PERIPHERALS directory, the register
# WRITES that wire the models, the PANEL wiring, the STORE_SYMBOL, the IMAGE_BASE
# and IMAGE_LENGTH the artefact occupies, the PERFORMANCE_MIPS and
# GLOBAL_QUANTUM_S the emulator runs at, and the host-side windows SOURCE_RAISED,
# SAMPLES_READ and CONVERTER_LOG.
#
# Messages to the runner are lines of "KIND name=value ...":
#   ready    the SHA-256 of the image as the emulator holds it; the core has not
#            run an instruction, and does not until "start" is received.
#   state    the panel and the simulator's own figures, for a report or a change.
#   ok       a command has taken effect.
#   stopped  the figures of the whole run.
#   fail     something here raised.

import sys

exec(open(SETTINGS_FILE).read())

if PERIPHERALS not in sys.path:
    sys.path.insert(0, PERIPHERALS)

import panel
import plant_bridge

import clr

for assembly in ("System.Net.Sockets", "System.Net.Primitives", "System.Security.Cryptography"):
    try:
        clr.AddReference(assembly)
    except Exception:
        pass

from System import BitConverter
from System.Collections.Concurrent import ConcurrentQueue
from System.Diagnostics import Stopwatch
from System.IO import StreamReader, StreamWriter, TextWriter
from System.Net.Sockets import TcpClient
from System.Security.Cryptography import SHA256
from System.Threading import ManualResetEvent, Thread, ThreadStart
from Antmicro.Renode.Core import EmulationManager
from Antmicro.Renode.Time import ClockEntry

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

TICK_US = 1000

# The flash controller's bank 2 registers (RM0433), used from the host side only,
# to put the calibration store sector into the erased state a new part ships in.
FLASH_BASE = 0x52002000
KEYR2 = FLASH_BASE + 0x104
CR2 = FLASH_BASE + 0x10C
CCR2 = FLASH_BASE + 0x114
FLASH_KEYS = (0x45670123, 0xCDEF89AB)
CR_LOCK = 1 << 0
CR_SER = 1 << 2
CR_START = 1 << 7
BANK2 = 0x08100000
SECTOR_BYTES = 0x20000


def now_us():
    found, current = bus.TryGetCurrentCPU()
    if found:
        current.SyncTime()
    return int(machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds)


def erase_store():
    store = bus.GetSymbolAddress(STORE_SYMBOL)
    sector = (store - BANK2) // SECTOR_BYTES
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[0])
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[1])
    bus.WriteDoubleWord(CR2, CR_SER | (sector << 8))
    bus.WriteDoubleWord(CR2, CR_SER | (sector << 8) | CR_START)
    bus.WriteDoubleWord(CR2, CR_LOCK)
    bus.WriteDoubleWord(CCR2, 0xFFFFFFFF)


client = TcpClient("127.0.0.1", PORT)
client.NoDelay = True
reader = StreamReader(client.GetStream())
raw_writer = StreamWriter(client.GetStream())
raw_writer.AutoFlush = True
raw_writer.NewLine = "\n"
writer = TextWriter.Synchronized(raw_writer)


def send(kind, **fields):
    writer.WriteLine(" ".join([kind] + ["%s=%s" % item for item in sorted(fields.items())]))


try:
    image = SHA256.Create().ComputeHash(bus.ReadBytes(IMAGE_BASE, IMAGE_LENGTH))

    bridge = plant_bridge.get()
    commanded = bus.GetSymbolAddress("output_commanded_permille")
    bridge.attach_commanded_levels(
        lambda: [bus.ReadWord(commanded + 2 * index)
                 for index in range(plant_bridge.ACTUATION_CHANNEL_COUNT)])
    bridge.run_free(now_us)

    board = panel.get()
    board.configure(PANEL["keys"], PANEL["low_water"], PANEL["anode"], PANEL["buzzer"])

    # How much simulated time an instruction takes, and how often the emulator's
    # time is synchronised with itself: both are set for the host to keep pace
    # with the models answering in Python.
    cpu.PerformanceInMips = PERFORMANCE_MIPS
    monitor.Parse('emulation SetGlobalQuantum "%s"' % GLOBAL_QUANTUM_S)

    erase_store()
    for address, value in WRITES:
        bus.WriteDoubleWord(address, value)

    commands = ConcurrentQueue[str]()
    stopped = ManualResetEvent(False)
    wall = Stopwatch()
    finished = {}

    def wall_us():
        return int(wall.Elapsed.TotalMilliseconds * 1000)

    def state(reason, sim_us, decoded):
        send("state", reason=reason, sim_us=sim_us, wall_us=wall_us(),
             keys=",".join(sorted(board.held)),
             shows=",".join("%s:%d" % (name, shown) for name, shown in sorted(decoded.items())),
             brew_c=bridge.quantity(plant_bridge.PLANT_QUANTITY_BREW_TEMPERATURE_C),
             steam_c=bridge.quantity(plant_bridge.PLANT_QUANTITY_STEAM_TEMPERATURE_C),
             brew_bar=bridge.quantity(plant_bridge.PLANT_QUANTITY_BREW_PRESSURE_BAR),
             steam_bar=bridge.quantity(plant_bridge.PLANT_QUANTITY_STEAM_PRESSURE_BAR))

    board.listener = lambda at_us, decoded: state("change", at_us, decoded)

    def handle(line):
        words = line.split()
        now = now_us()
        board.poll(now)
        if words[0] == "press":
            board.press(words[1])
        elif words[0] == "release":
            board.release(words[1])
        elif words[0] == "report":
            bridge.catch_up()
            state("report", now, board.decoded())
        elif words[0] == "stop":
            bridge.catch_up()
            finished["sim_us"] = now
            finished["wall_us"] = wall_us()
            stopped.Set()
            return
        send("ok")

    ticks = [0]

    def tick():
        if finished:
            return
        try:
            now = now_us()
            board.poll(now)
            # With the firmware neither converting nor writing a compare
            # register, as during its bring-up, the plant still keeps up.
            if now // 1000 - bridge.plant_millis >= plant_bridge.FREE_STEP_MILLIS:
                bridge.catch_up()
            # The converter model logs every conversion for the runs that judge
            # them; nothing reads the log here, so it is emptied as it fills.
            ticks[0] += 1
            if ticks[0] % 1000 == 0:
                bus.WriteDoubleWord(CONVERTER_LOG, 0)
            taken, line = commands.TryDequeue()
            while taken and not finished:
                handle(line)
                taken, line = commands.TryDequeue()
        except Exception as error:
            finished["failed"] = True
            send("fail", message=repr(error).replace("\n", " "))
            stopped.Set()

    send("ready", image_sha256=BitConverter.ToString(image).replace("-", "").lower())

    # Nothing of the image runs until the runner has seen that it is the one the
    # build wrote.
    if reader.ReadLine() == "start":
        def listen():
            try:
                line = reader.ReadLine()
                while line is not None:
                    commands.Enqueue(line)
                    line = reader.ReadLine()
            except Exception:
                pass
            commands.Enqueue("stop")

        listener = Thread(ThreadStart(listen))
        listener.IsBackground = True
        listener.Start()

        machine.ClockSource.AddClockEntry(ClockEntry(TICK_US, 1000000, tick, cpu, "runner"))
        wall.Start()
        emulation = EmulationManager.Instance.CurrentEmulation
        emulation.StartAll()
        stopped.WaitOne()
        emulation.PauseAll()

        if "failed" not in finished:
            raised = bus.ReadDoubleWord(SOURCE_RAISED)
            send("stopped", sim_us=finished["sim_us"], wall_us=finished["wall_us"],
                 plant_ms=bridge.plant_millis, plant_refused=bridge.refused_steps,
                 plant_lag_ms=bridge.largest_lag_millis,
                 samples_raised=raised, samples_read=bus.ReadDoubleWord(SAMPLES_READ))
except Exception as error:
    send("fail", message=repr(error).replace("\n", " "))

client.Close()
