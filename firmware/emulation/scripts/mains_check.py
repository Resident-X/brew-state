# Drives the target artefact's mains reading path under emulation, and reports
# what it read: the mains measurement chip on the serial port is given samples,
# its data-ready pin is driven low for each as the chip would drive it, and the
# hardware seam is asked for both mains channels between them. The calibration
# store is written by the artefact's own write function, the emulated machine is
# reset with it in flash, and the write is interrupted part-way to take a reading
# and to spoil its verification. Every line beginning "EMU " is a finding; the
# suite outside judges them. Nothing is asserted here.
#
# The runner defines six names before including this: PLAN_FILE, a file of
# Python literals naming the samples of each stretch and the values of each
# write; CHIP_COMMANDS, the writes that tell the port's model which pins the chip
# is on, made again after every reset; CHIP_WINDOWS, the chip model's host-side
# windows, as {name: address}; DATA_READY, the chip's data-ready pin as the
# board's record gives it, as (port letter, pin number); CONVERTER_INJECT, where
# the converter model takes the figure its first input hands back;
# CONVERTER_FAULT, the converter model's fault window and the fault that keeps
# its calibration from starting, as (address, value).

from Antmicro.Renode.Peripherals.CPU import RegisterValue

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]
flash = machine["sysbus.flashController"]

exec(open(PLAN_FILE).read())

CALL_TRAP = 0x20000100
CALL_SCRATCH = 0x20000200
NOP = 0xBF00
BRANCH_BACK = 0xE7FD

# The calibration word of a reading is set to this before each read, so a read
# that left it alone is not taken for one reporting "not applicable".
UNWRITTEN = 0xA5A5A5A5

# How far the core is run at a time while waiting on a call or a sample, and the
# most it is run before the wait is given up.
CHUNK = 2000
BUDGET = 20000000
SAMPLE_BUDGET = 40 * CHUNK

# The flash controller's bank 2 registers (RM0433), used from the host side only
# to put the store sector into the erased state a new part ships in.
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

SENSOR_CHANNEL_COUNT = 8
MAINS_VOLTAGE = 6
MAINS_CURRENT = 7

# The chip's sample period, in microseconds: 2 x 1024 periods of its 8 MHz clock.
SAMPLE_PERIOD_US = 256

# The chip registers reported once it is set up: mode, clock, gain and the
# isolated supply's converter.
CHIP_REGISTERS = (0x02, 0x03, 0x04, 0x31)

# A count above the converter's 16-bit scale, which the seam answers as a failed
# sample, given to its first input to put a channel into the failed status; and
# long enough for the seam to sample that input again.
CONVERTER_UNUSABLE = 65536
CONVERTER_REPEAT_US = 10000

# How many single instructions after a data-ready edge the core is watched for
# taking the interrupt: far more than the few the core needs to take it.
EDGE_STEPS = 200

# Every symbol the run calls or reads, looked up once: a reset of the machine
# leaves the emulator unable to look a symbol up again.
SYMBOLS = dict((name, bus.GetSymbolAddress(name)) for name in (
    "main", "hw_stm32_init", "hw_sensor_read", "hw_calibration_store_state",
    "mains_calibration_write", "nv_store_program", "nv_store_read", "uwTick",
    "__calibration_store_start", "__fault_log_start", "__start_log_start",
    "HAL_NVIC_EnableIRQ"))

STORE = SYMBOLS["__calibration_store_start"]
TICK = SYMBOLS["uwTick"]
DATA_READY_PORT = machine["sysbus.gpioPort%s" % DATA_READY[0]]
DATA_READY_PIN = DATA_READY[1]

elapsed_us = [0]


def returned():
    return cpu.PC.RawValue in (CALL_TRAP, CALL_TRAP + 2)


def run_until_returned(name):
    taken = 0
    while not returned() and taken < BUDGET:
        cpu.Step(CHUNK)
        taken += CHUNK
    if not returned():
        raise Exception("%s did not return within %d instructions" % (name, BUDGET))
    return cpu.GetRegister(0).RawValue


def enter(name, args):
    for index in range(len(args)):
        cpu.SetRegister(index, RegisterValue.Create(args[index] & 0xFFFFFFFF, 32))
    cpu.LR = RegisterValue.Create(CALL_TRAP | 1, 32)
    cpu.PC = RegisterValue.Create(SYMBOLS[name], 32)


def call(name, args):
    enter(name, args)
    return run_until_returned(name)


def call_until(name, args, stop):
    """Start a call and run it one instruction at a time until it reaches the
    entry of `stop`, leaving it there."""
    target = SYMBOLS[stop]
    enter(name, args)
    taken = 0
    while cpu.PC.RawValue != target and not returned() and taken < BUDGET:
        cpu.Step(1)
        taken += 1
    if cpu.PC.RawValue != target:
        raise Exception("%s did not reach %s" % (name, stop))


def nested(function):
    """Run `function`, which makes calls of its own, from the point a call was
    left at, and put the core back as it was so the call can go on."""
    saved = [cpu.GetRegister(index).RawValue for index in range(16)]
    result = function()
    for index in range(13):
        cpu.SetRegister(index, RegisterValue.Create(saved[index], 32))
    cpu.SP = RegisterValue.Create(saved[13], 32)
    cpu.LR = RegisterValue.Create(saved[14], 32)
    cpu.PC = RegisterValue.Create(saved[15], 32)
    return result


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def read(channel):
    prepare_read()
    call("hw_sensor_read", [CALL_SCRATCH, channel])
    # The two enumerations are a byte wide on the target, so only the low byte of
    # each word is theirs.
    return read_back()


def prepare_read():
    bus.WriteDoubleWord(CALL_SCRATCH, 0xFFFF)
    bus.WriteDoubleWord(CALL_SCRATCH + 4, 0)
    bus.WriteDoubleWord(CALL_SCRATCH + 8, UNWRITTEN)


def read_back():
    return (bus.ReadDoubleWord(CALL_SCRATCH) & 0xFF, signed(bus.ReadDoubleWord(CALL_SCRATCH + 4)),
            bus.ReadDoubleWord(CALL_SCRATCH + 8) & 0xFF)


def report_mains(label, kind="reading"):
    for channel in (MAINS_VOLTAGE, MAINS_CURRENT):
        status, value, calibration = read(channel)
        print("EMU %s %s %d %d %d %d" % (kind, label, channel, status, value, calibration))


def report_reading_interrupted_by_write(channel, label):
    """Read one mains channel, stopping the read where it turns the data-ready
    interrupt back on -- after it has taken the window's samples and before it
    applies a correction -- and making the whole of write `label` there before
    it goes on."""
    prepare_read()
    call_until("hw_sensor_read", [CALL_SCRATCH, channel], "HAL_NVIC_EnableIRQ")
    nested(lambda: write(label))
    run_until_returned("hw_sensor_read")
    status, value, calibration = read_back()
    print("EMU nested %s %d %d %d %d" % (label, channel, status, value, calibration))


def edge(label):
    """Drive the data-ready pin low once with a sample waiting, and say whether
    the core took the interrupt for it and how many frames the chip exchanged."""
    frames = bus.ReadDoubleWord(CHIP_WINDOWS["frames"])
    bus.WriteDoubleWord(CHIP_WINDOWS["ready"], 1)
    advance_time(SAMPLE_PERIOD_US)
    DATA_READY_PORT.OnGPIO(DATA_READY_PIN, False)
    entered = 0
    for _ in range(EDGE_STEPS):
        cpu.Step(1)
        if not returned():
            entered = 1
            break
    if entered:
        run_until_returned("the data-ready interrupt")
    DATA_READY_PORT.OnGPIO(DATA_READY_PIN, True)
    print("EMU edge %s %d %d" % (label, entered,
                                 bus.ReadDoubleWord(CHIP_WINDOWS["frames"]) - frames))


def report_others(label):
    for channel in range(SENSOR_CHANNEL_COUNT):
        if channel in (MAINS_VOLTAGE, MAINS_CURRENT):
            continue
        status, _, calibration = read(channel)
        print("EMU other %s %d %d %d" % (label, channel, status, calibration))


def report_chip(label):
    for register in CHIP_REGISTERS:
        bus.WriteDoubleWord(CHIP_WINDOWS["register_select"], register)
        print("EMU chip %s %d %d" % (label, register,
                                     bus.ReadDoubleWord(CHIP_WINDOWS["register_value"])))


def report_store(label):
    state = call("hw_calibration_store_state", []) & 0xFF
    data = "".join("%02x" % (bus.ReadByte(STORE + i) & 0xFF) for i in range(64))
    print("EMU store %s %d %s" % (label, state, data))


def advance_time(microseconds):
    before = elapsed_us[0] // 1000
    elapsed_us[0] += microseconds
    gained = elapsed_us[0] // 1000 - before
    if gained:
        bus.WriteDoubleWord(TICK, bus.ReadDoubleWord(TICK) + gained)


def present(sample):
    """Give the chip one sample of both channels and drive its data-ready pin low
    for it, as the chip does, then high again once the firmware has read it."""
    bus.WriteDoubleWord(CHIP_WINDOWS["sample_0"], sample[0] & 0xFFFFFF)
    bus.WriteDoubleWord(CHIP_WINDOWS["sample_1"], sample[1] & 0xFFFFFF)
    bus.WriteDoubleWord(CHIP_WINDOWS["ready"], 1)
    before = bus.ReadDoubleWord(CHIP_WINDOWS["samples_read"])
    advance_time(SAMPLE_PERIOD_US)
    DATA_READY_PORT.OnGPIO(DATA_READY_PIN, False)
    taken = 0
    limit = SAMPLE_BUDGET
    while (bus.ReadDoubleWord(CHIP_WINDOWS["samples_read"]) == before or not returned()) \
            and taken < limit:
        cpu.Step(CHUNK)
        taken += CHUNK
    DATA_READY_PORT.OnGPIO(DATA_READY_PIN, True)
    return bus.ReadDoubleWord(CHIP_WINDOWS["samples_read"]) != before


def feed(label):
    samples = SEGMENTS[label]
    read_count = 0
    for sample in samples:
        if present(sample):
            read_count += 1
    print("EMU fed %s %d %d" % (label, len(samples), read_count))


def write(label):
    values = WRITES[label]
    print("EMU write %s %d" % (label, call("mains_calibration_write", list(values)) & 0xFF))


def resume_write(label):
    print("EMU write %s %d" % (label, run_until_returned("mains_calibration_write") & 0xFF))


def erase_store():
    # Every sector the seam keeps records in: the calibration record's, the fault
    # log's two and the start log's two, under one unlock of the bank as the
    # part's reference sequence has it (the flash controller model refuses the
    # firmware's own unlock after the bank has been unlocked and locked five times).
    sectors = []
    for symbol, count in (("__calibration_store_start", 1), ("__fault_log_start", 2),
                          ("__start_log_start", 2)):
        first = (SYMBOLS[symbol] - BANK2) // SECTOR_BYTES
        sectors.extend(range(first, first + count))
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[0])
    bus.WriteDoubleWord(KEYR2, FLASH_KEYS[1])
    for sector in sectors:
        bus.WriteDoubleWord(CR2, CR_SER | (sector << 8))
        bus.WriteDoubleWord(CR2, CR_SER | (sector << 8) | CR_START)
        bus.WriteDoubleWord(CCR2, 0xFFFFFFFF)
    bus.WriteDoubleWord(CR2, CR_LOCK)
    bus.WriteDoubleWord(CCR2, 0xFFFFFFFF)


def start(label, first=False):
    """Run the image from reset to main and bring the seam up. The machine is
    started and paused once, before the first start, to bring the core up; after
    a reset the core is stepped from its entry alone, so it cannot run past main
    while the machine is let go."""
    for address, value in CHIP_COMMANDS:
        bus.WriteDoubleWord(address, value)
    # The chip holds data-ready high whenever no sample is waiting.
    DATA_READY_PORT.OnGPIO(DATA_READY_PIN, True)
    main_address = SYMBOLS["main"]
    if first:
        machine.Start()
        machine.Pause()
    taken = 0
    while cpu.PC.RawValue != main_address and taken < BUDGET:
        cpu.Step(1)
        taken += 1
    if cpu.PC.RawValue != main_address:
        raise Exception("the artefact's startup code did not reach main: it stands at 0x%X"
                        % cpu.PC.RawValue)
    bus.WriteWord(CALL_TRAP, NOP)
    bus.WriteWord(CALL_TRAP + 2, BRANCH_BACK)
    elapsed_us[0] = 0
    print("EMU init %s %d" % (label, call("hw_stm32_init", []) & 0xFF))


def reset_machine():
    """Reset the emulated machine as a power cycle resets the part, through the
    run's reset macro: the core starts again from the image's vector table, and
    flash keeps what was written to it."""
    monitor.Parse("machine Reset")
    machine.Pause()


# A part as it ships: the store sector erased.
erase_store()

start("first", first=True)
report_chip("first")
report_store("first")
report_mains("start")

# Absent until a whole window of samples exists, and valid once it does.
feed("short")
report_mains("short")
feed("complete")
report_mains("complete")

# The window's root-mean-square at each supply frequency, and refreshed as each
# control step's samples arrive.
feed("sine50")
report_mains("sine50")
feed("sine60")
report_mains("sine60")
feed("refresh")
report_mains("refresh")

# The artefact's own write function, and the next reading without a restart.
write("first")
report_store("first-write")
report_mains("first-write")
report_others("calibrated")
bus.WriteDoubleWord(CONVERTER_INJECT, CONVERTER_UNUSABLE)
advance_time(CONVERTER_REPEAT_US)
report_others("converter-failed")
bus.WriteDoubleWord(CONVERTER_INJECT, 0)

# A reset of the emulated machine keeps what was written.
reset_machine()
start("restart")
report_store("restart")
report_mains("restart")
feed("after-restart")
report_mains("after-restart")

# A reading taken while a write is in progress.
call_until("mains_calibration_write", list(WRITES["second"]), "nv_store_program")
nested(lambda: report_mains("during-write", "nested"))
resume_write("second")
report_mains("second-write")
report_store("second-write")

# A write whose own read-back raises a flash read error.
call_until("mains_calibration_write", list(WRITES["read-error"]), "nv_store_read")
flash.TriggerDoubleEccError(2)
resume_write("read-error")
report_store("read-error")
report_mains("read-error")

# A write whose read-back finds a check value that does not match.
call_until("mains_calibration_write", list(WRITES["mismatch"]), "nv_store_read")
bus.WriteByte(STORE + 12, (bus.ReadByte(STORE + 12) ^ 0x01) & 0xFF)
resume_write("mismatch")
report_store("mismatch")
report_mains("mismatch")

# A later write that verifies ends the failed verification.
write("recovered")
report_store("recovered")
report_mains("recovered")

# The chip stops answering: its next frame does not check.
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], CHIP_WINDOWS["fault_silent"])
feed("silent")
report_mains("silent")
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], 0)

# The chip answers again and fills a window, then stops signalling for longer
# than a control step.
feed("resumed")
report_mains("resumed")
advance_time(20000)
report_mains("stale")

# A chip that does not answer from the start.
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], CHIP_WINDOWS["fault_silent"])
reset_machine()
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], CHIP_WINDOWS["fault_silent"])
start("silent-start")
report_mains("silent-start")
report_store("silent-start")

# A converter whose calibration cannot start, so the seam's start fails before
# the chip is brought up: the mains readings still carry the stored state.
reset_machine()
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], 0)
bus.WriteDoubleWord(CONVERTER_FAULT[0], CONVERTER_FAULT[1])
start("converter-failed-start")
report_mains("converter-failed-start")
report_store("converter-failed-start")
bus.WriteDoubleWord(CONVERTER_FAULT[0], 0)

# A reading interrupted part-way by a whole write keeps one write's values and
# state, all of them; the next reading takes the new write's.
reset_machine()
bus.WriteDoubleWord(CONVERTER_FAULT[0], 0)
bus.WriteDoubleWord(CHIP_WINDOWS["fault"], 0)
start("late")
feed("late")
for channel, label in ((MAINS_VOLTAGE, "torn-voltage"), (MAINS_CURRENT, "torn-current")):
    report_store("before-" + label)
    report_reading_interrupted_by_write(channel, label)
    report_store(label)
    report_mains(label)

# The port stops moving bytes with the chip running: the first data-ready edge
# finds it so, and no edge after it holds the core again.
bus.WriteDoubleWord(CHIP_WINDOWS["port_fault"], CHIP_WINDOWS["port_fault_not_held"])
edge("wedged-first")
report_mains("wedged")
edge("wedged-second")
report_mains("wedged-later")

print("EMU done")
