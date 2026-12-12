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
# WRITES that wire the models, the SUPPLY's figures, the PROOF_OF_LIFE_PIN,
# ZERO_CROSS_PIN and HEATER_PINS, the PANEL wiring, how each channel with no
# sensor behind it is DRIVEN, the STORE_SYMBOL, FAULT_LOG_SYMBOL and
# START_LOG_SYMBOL (the starts of the calibration record's sector, the fault log's
# two and the start log's two), the IMAGE_BASE
# and IMAGE_LENGTH the artefact occupies, the PERFORMANCE_MIPS and
# GLOBAL_QUANTUM_S the emulator runs at, and the host-side windows SOURCE_RAISED,
# SOURCE_FIRST_RAISED, SAMPLES_READ and CONVERTER_LOG.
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

import mains_plant
import panel
import plant_bridge

import clr

for assembly in ("System.Net.Sockets", "System.Net.Primitives", "System.Security.Cryptography"):
    try:
        clr.AddReference(assembly)
    except Exception:
        pass

from System import Action, BitConverter
from System.Collections.Concurrent import ConcurrentQueue
from System.Diagnostics import Stopwatch
from System.IO import File, StreamReader, StreamWriter, TextWriter
from System.Net.Sockets import TcpClient
from System.Security.Cryptography import SHA256
from System.Threading import ManualResetEvent, Thread, ThreadStart
from Antmicro.Renode.Core import EmulationManager
from Antmicro.Renode.Time import ClockEntry

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

TICK_US = 1000

# The ports' register window (RM0433), read for the heater drive pins.
GPIO_BASE = 0x58020000
GPIO_STRIDE = 0x400
GPIO_MODER = 0x00
GPIO_ODR = 0x14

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
# What the runner's flash command writes out: bank 2 from its base through the end
# of the start log, which the host decoder reads.
FLASH_IMAGE_BYTES = 0xA0000


def now_us():
    found, current = bus.TryGetCurrentCPU()
    if found:
        current.SyncTime()
    return int(machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds)


def erase_sectors(sectors):
    """Erase the given sectors of bank 2 under one unlock, as the part's own
    reference sequence does, and lock the bank again."""
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[0])
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[1])
    for sector in sectors:
        bus.WriteDoubleWord(CR2, CR_SER | (sector << 8))
        bus.WriteDoubleWord(CR2, CR_SER | (sector << 8) | CR_START)
        bus.WriteDoubleWord(CCR2, 0xFFFFFFFF)
    bus.WriteDoubleWord(CR2, CR_LOCK)
    bus.WriteDoubleWord(CCR2, 0xFFFFFFFF)


def erase_store():
    """The sectors the machine keeps its records in, as a new part ships them:
    the calibration record's, the fault log's two and the start log's two."""
    sectors = []
    for symbol, count in ((STORE_SYMBOL, 1), (FAULT_LOG_SYMBOL, 2), (START_LOG_SYMBOL, 2)):
        first = (bus.GetSymbolAddress(symbol) - BANK2) // SECTOR_BYTES
        sectors.extend(range(first, first + count))
    erase_sectors(sectors)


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

    # The simulated supply, wired to the pins the records name: it watches the
    # proof-of-life output and the heater drives and drives the zero-crossing
    # input.
    supply = mains_plant.attach(mains_plant.MainsPlant(**SUPPLY))

    def port_of(pin):
        return machine["sysbus.gpioPort%s" % pin[0]]

    def driven(element):
        port, pin = HEATER_PINS[element]
        start = GPIO_BASE + GPIO_STRIDE * (ord(port) - ord("A"))
        return ((bus.ReadDoubleWord(start + GPIO_MODER) >> (2 * pin)) & 3 == 1
                and (bus.ReadDoubleWord(start + GPIO_ODR) >> pin) & 1 == 1)

    supply.drive = driven
    zero_port = port_of(ZERO_CROSS_PIN)
    supply.zero_cross = lambda level: zero_port.OnGPIO(ZERO_CROSS_PIN[1], level)
    port_of(PROOF_OF_LIFE_PIN).Connections[PROOF_OF_LIFE_PIN[1]].AddStateChangedHook(
        Action[bool](lambda level: supply.proof_of_life(level, now_us())))
    bridge.attach_heater_gate(supply.heats, supply.is_shorted)
    # Converter inputs 0 and 1 are the coffee and steam casting temperatures, in
    # the plant's element order.
    bridge.attach_unusable_inputs(
        lambda converter_input: supply.casting_unestablished(converter_input))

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
        supply.update(now_us())
        send("state", reason=reason, sim_us=sim_us, wall_us=wall_us(),
             contact=int(supply.contact_closed),
             coffee_a=supply.element_amps(mains_plant.COFFEE),
             steam_a=supply.element_amps(mains_plant.STEAM),
             current_a=supply.current_amps(),
             pol_us=-1 if supply.last_edge_us is None else supply.last_edge_us,
             pol_gap_us=supply.longest_gap_us,
             pol_high_us=-1 if supply.shortest_high_us is None else supply.shortest_high_us,
             pol_low_us=-1 if supply.shortest_low_us is None else supply.shortest_low_us,
             opened_us=-1 if supply.opened_us is None else supply.opened_us,
             opened_by=supply.opened_by or "",
             injected=",".join(sorted(supply.injected)),
             keys=",".join(sorted(board.held)),
             shows=",".join("%s:%d" % (name, shown) for name, shown in sorted(decoded.items())),
             brew_c=bridge.quantity(plant_bridge.PLANT_QUANTITY_BREW_TEMPERATURE_C),
             steam_c=bridge.quantity(plant_bridge.PLANT_QUANTITY_STEAM_TEMPERATURE_C),
             brew_bar=bridge.quantity(plant_bridge.PLANT_QUANTITY_BREW_PRESSURE_BAR),
             steam_bar=bridge.quantity(plant_bridge.PLANT_QUANTITY_STEAM_PRESSURE_BAR))

    board.listener = lambda at_us, decoded: state("change", at_us, decoded)

    # The part's reset values for the ports the panel's lines are on, which the
    # panel's models take from the writes that put them there.
    PANEL_PORT_RESET = ((0x58020C00, 0xFFFFFFFF), (0x58020C14, 0), (0x58020400, 0xFFFFFEBF),
                        (0x58020414, 0), (0x58021000, 0xFFFFFFFF), (0x58021014, 0))

    def start_cold():
        """The controller comes up again as a power cycle brings it up: the core
        starts from the image's vector table and the ports are as the part's
        reset leaves them; flash keeps what was written to it."""
        emulation = EmulationManager.Instance.CurrentEmulation
        try:
            emulation.PauseAll()
            for port in ("gpioPortA", "gpioPortC"):
                machine["sysbus." + port].Reset()
            for address, value in PANEL_PORT_RESET:
                bus.WriteDoubleWord(address, value)
            machine["sysbus.nvic"].Reset()
            cpu.Reset()
            cpu.VectorTableOffset = 0x08000000
            cpu.IsHalted = False
            supply.mains_on()
            emulation.StartAll()
            send("ok")
        except Exception as error:
            finished["failed"] = True
            send("fail", message=repr(error).replace("\n", " "))
            stopped.Set()

    def handle(line):
        words = line.split()
        now = now_us()
        board.poll(now)
        if words[0] == "press":
            board.press(words[1])
        elif words[0] == "release":
            board.release(words[1])
        elif words[0] == "drive":
            how, what = DRIVEN[words[1]]
            value = int(words[2])
            if how == "line":
                board.drive_line(what[0], what[1], value)
            else:
                for address, fixed in what:
                    bus.WriteDoubleWord(address, value if fixed is None else fixed)
        elif words[0] == "inject":
            supply.inject(words[1], now)
        elif words[0] == "clear":
            supply.clear(words[1])
        elif words[0] == "mains" and words[1] == "off" and supply.mains:
            # The supply is gone: the controller stops where it is and the panel
            # it was driving goes dark.
            supply.mains_off(now)
            cpu.IsHalted = True
            for address, value in PANEL_PORT_RESET:
                bus.WriteDoubleWord(address, value)
        elif words[0] == "mains" and words[1] == "on" and not supply.mains:
            # Applied from outside the emulation's own thread, with it paused.
            starter = Thread(ThreadStart(start_cold))
            starter.IsBackground = True
            starter.Start()
            return
        elif words[0] == "flash":
            # Bank 2 as it stands, as a debug probe would read it, for the host
            # decoder of the fault log.
            File.WriteAllBytes(words[1], bus.ReadBytes(BANK2, FLASH_IMAGE_BYTES))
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
            first_raised = bus.ReadDoubleWord(SOURCE_FIRST_RAISED)
            send("stopped", sim_us=finished["sim_us"], wall_us=finished["wall_us"],
                 plant_ms=bridge.plant_millis, plant_refused=bridge.refused_steps,
                 plant_lag_ms=bridge.largest_lag_millis,
                 samples_raised=raised, samples_first_raised=first_raised,
                 samples_read=bus.ReadDoubleWord(SAMPLES_READ))
except Exception as error:
    send("fail", message=repr(error).replace("\n", " "))

client.Close()
