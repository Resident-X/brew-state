# Drives the target artefact's converter bring-up and sensor reads through the
# cases its calibration and sampling settings have to answer for, and reports
# what the converter model saw. Every line beginning "EMU " is a finding; the
# suite outside judges them. Nothing is asserted here.
#
# The runner defines three names before including this: REVISION_ID, the silicon
# revision the emulated part reports; CONVERTERS, the converter instances the
# machine models, as (name, base address) pairs; and WIRED, the sensor channels
# the hardware seam's converter table wires an input to.
#
# Calls are made with the core running in long stretches rather than counted one
# instruction at a time, because two of the cases wait: the calibration's bounded
# wait runs to its end, and the crystal's start-up and a withheld conversion are
# given up on against the millisecond tick, which advances as the core runs.

import time

from Antmicro.Renode.Peripherals.CPU import ExecutionMode, RegisterValue

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

CALL_TRAP = 0x20000100
CALL_SCRATCH = 0x20000200
# A no-operation and a branch back to it, left at the return address so a call
# that has returned stays there until the harness looks. A branch to itself would
# not do: the emulator's core does not leave one when sent elsewhere.
NOP = 0xBF00
BRANCH_BACK = 0xE7FD

DBGMCU_REVISION = 0x5C0013F0
RCC_CRYSTAL_FAULT = 0x580247F0
SYSTICK_CONTROL = 0xE000E010
SYSTICK_ON = 0x7

# Offsets within a converter model's window.
ADC_CR = 0x08
ADC_FAULT = 0x50
ADC_CALIBRATED = 0x54
ADC_EARLY_STARTS = 0x58
ADC_START_REQUESTS = 0x94
ADC_LOG_COUNT = 0x98
ADC_LOG_SELECT = 0x9C
ADC_LOG_DATA = 0xA8
LOG_STRIDE = 16
LOG_FIELDS = 12
ADC_CONVERSIONS = 0xE0
ADC_INJECT = 0xF0
CONVERTER_INPUTS = 4

# Deep power-down, as the part resets, with every bit of the revision's BOOST
# field set, a setting the board's clock never selects, so that a firmware that
# left the field alone is seen. Revision Y's field is one bit, later ones' two.
REVISION_Y = 0x1003
ADC_CR_DEEPPWD = 1 << 29
ADC_CR_BOOST_REVISION_Y = 1 << 8
ADC_CR_BOOST_LATER = 3 << 8

FAULT_HANG_OFFSET = 1
FAULT_HANG_LINEARITY = 2
FAULT_REFUSE_DISABLE = 4
FAULT_WITHHOLD_CONVERSION = 8

SENSOR_CHANNEL_COUNT = 8

# The driver of a run of reads made back to back by the core itself, so that
# nothing of the host's time comes between them, assembled for the core from:
#
#   start:  wait SETTLE ticks of uwTick (r8), so every channel may be sampled;
#           wait for the system timer to reach its last r11 counts before the
#           next tick, where a start leaves the least room to the tick after;
#           read each channel of the list at r5 (r6 long) once, through r7;
#           call r10 unless it is zero;
#           read each channel of the list in turn, again and again, until r9
#           more ticks have passed; return to the trap.
#
# r4 points at the room for a returned reading.
DRIVER = (
    0xF8D8, 0x0000, 0xF8D8, 0x1000, 0x1A09, 0x2914, 0xD3FA, 0xF24E, 0x0218, 0xF2CE, 0x0200,
    0x6810, 0x4558, 0xD9FC, 0x6810, 0x4558, 0xD8FC, 0x2000, 0x4683, 0x4620, 0xF855, 0x102B,
    0x47B8, 0xF10B, 0x0B01, 0x45B3, 0xD3F7, 0xF1BA, 0x0F00, 0xD000, 0x47D0, 0xF8D8, 0x0000,
    0x4481, 0xF04F, 0x0B00, 0x4620, 0xF855, 0x102B, 0x47B8, 0xF10B, 0x0B01, 0x45B3, 0xD3F7,
    0xF8D8, 0x0000, 0xEBB9, 0x0000, 0xD8F0, 0xF240, 0x1001, 0xF2C2, 0x0000, 0x4700)
DRIVER_AT = 0x20000300
DRIVER_CHANNELS = 0x20000400
# The system timer counts down from one tick's worth at 64 MHz, so this is the
# last tenth of a tick.
DRIVER_START_WITHIN = 6400
# How long each run reads for, in ticks: several of any interval the guard keeps.
DRIVER_TICKS = 40
INJECTED = [1234, 2345, 3456, 500]

# How long the core is left running between looks at where it is, in seconds of
# the host's time. Nothing a run reports depends on how long the core ran on at
# the return address.
LOOK_EVERY_S = 0.002
LOOK_AT_MOST_EVERY_S = 0.5
# How long one call is given before it is reported as never returning, in the
# emulated machine's own time, so a heavily loaded host cannot fail a call that
# would have returned. It is well above the longest bounded wait the firmware
# makes (the crystal's start-up timeout of a few seconds). The host-time limit is
# only a backstop for an emulator that stops advancing at all.
CALL_LIMIT_VIRTUAL_S = 30.0
CALL_BACKSTOP_HOST_S = 1800.0


def virtual_seconds():
    return machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds / 1e6


def returned():
    return cpu.PC.RawValue in (CALL_TRAP, CALL_TRAP + 2)


def run_until_returned(name):
    cpu.ExecutionMode = ExecutionMode.Continuous
    wait = LOOK_EVERY_S
    started = time.time()
    started_virtual = virtual_seconds()
    while virtual_seconds() - started_virtual < CALL_LIMIT_VIRTUAL_S:
        if time.time() - started >= CALL_BACKSTOP_HOST_S:
            raise Exception("%s: the emulator did not advance %d emulated seconds "
                            "within %d seconds of host time"
                            % (name, CALL_LIMIT_VIRTUAL_S, CALL_BACKSTOP_HOST_S))
        machine.Start()
        time.sleep(wait)
        machine.Pause()
        if returned():
            return
        wait = min(wait * 2, LOOK_AT_MOST_EVERY_S)
    raise Exception("%s did not return within %d emulated seconds"
                    % (name, CALL_LIMIT_VIRTUAL_S))


def call(name, args):
    for index in range(len(args)):
        cpu.SetRegister(index, RegisterValue.Create(args[index], 32))
    cpu.LR = RegisterValue.Create(CALL_TRAP | 1, 32)
    cpu.PC = RegisterValue.Create(bus.GetSymbolAddress(name), 32)
    run_until_returned(name)
    return cpu.GetRegister(0).RawValue


def init():
    return call("hw_stm32_init", []) & 0xFF


def read_sensor(channel):
    bus.WriteDoubleWord(CALL_SCRATCH, 0)
    bus.WriteDoubleWord(CALL_SCRATCH + 4, 0)
    call("hw_sensor_read", [CALL_SCRATCH, channel])
    value = bus.ReadDoubleWord(CALL_SCRATCH + 4)
    if value >= 0x80000000:
        value -= 0x100000000
    return bus.ReadDoubleWord(CALL_SCRATCH), value


def window(offset):
    return [bus.ReadDoubleWord(base + offset) for _, base in CONVERTERS]


def starts():
    return sum(window(ADC_START_REQUESTS))


def read_all(label):
    """Every channel the seam declares, and how many conversion starts reading
    them asked for."""
    before = starts()
    for channel in range(SENSOR_CHANNEL_COUNT):
        status, value = read_sensor(channel)
        print("EMU read %s %d %d %d" % (label, channel, status, value))
    print("EMU read-starts %s %d" % (label, starts() - before))


def set_tick(value):
    bus.WriteDoubleWord(bus.GetSymbolAddress("uwTick"), value & 0xFFFFFFFF)


def tick():
    return bus.ReadDoubleWord(bus.GetSymbolAddress("uwTick"))


def hold_tick():
    """Stop the system timer, so the tick is only what the harness writes.

    A timer interrupt that became pending before the timer stopped is still
    taken the next time the core runs. One call is made here so that it is
    taken now, not inside the next timed read, where it would move the tick
    on by one after the harness wrote it and could put a stamp a tick ahead
    of the read that follows."""
    bus.WriteDoubleWord(SYSTICK_CONTROL, 0)
    call("HAL_GetTick", [])


def release_tick():
    bus.WriteDoubleWord(SYSTICK_CONTROL, SYSTICK_ON)


def read_at(label, channel, at):
    set_tick(at)
    before = starts()
    status, value = read_sensor(channel)
    print("EMU timed %s %d %d %d %d" % (label, channel, status, value, starts() - before))


def empty_logs():
    for _, base in CONVERTERS:
        bus.WriteDoubleWord(base + ADC_LOG_COUNT, 0)


def print_logs(label):
    """Every conversion the converters logged since the logs were emptied."""
    for name, base in CONVERTERS:
        for entry in range(bus.ReadDoubleWord(base + ADC_LOG_COUNT)):
            figures = []
            for field in range(LOG_FIELDS):
                bus.WriteDoubleWord(base + ADC_LOG_SELECT, entry * LOG_STRIDE + field)
                figures.append(bus.ReadDoubleWord(base + ADC_LOG_DATA))
            print("EMU conversion %s %s %s" % (label, name, ",".join(str(v) for v in figures)))


def back_to_back(label, channels, initialise_again):
    """Read the channels in turn as fast as the core can, from late in a tick,
    initialising again after the first read of each if asked to."""
    for index in range(len(DRIVER)):
        bus.WriteWord(DRIVER_AT + 2 * index, DRIVER[index])
    for index in range(len(channels)):
        bus.WriteDoubleWord(DRIVER_CHANNELS + 4 * index, channels[index])
    values = {
        4: CALL_SCRATCH, 5: DRIVER_CHANNELS, 6: len(channels),
        7: bus.GetSymbolAddress("hw_sensor_read") | 1, 8: bus.GetSymbolAddress("uwTick"),
        9: DRIVER_TICKS,
        10: bus.GetSymbolAddress("hw_stm32_init") | 1 if initialise_again else 0,
        11: DRIVER_START_WITHIN}
    for register in sorted(values):
        cpu.SetRegister(register, RegisterValue.Create(values[register], 32))
    cpu.LR = RegisterValue.Create(CALL_TRAP | 1, 32)
    cpu.PC = RegisterValue.Create(DRIVER_AT, 32)
    empty_logs()
    run_until_returned(label)
    print_logs(label)


def observe():
    """What the artefact applies when it reads: the conversions one read of each
    wired channel starts, and the closest together it lets conversions start when
    each channel, and all of them in turn, are read back to back."""
    for channel in WIRED:
        set_tick(tick() + 1000)
        empty_logs()
        read_sensor(channel)
        print_logs("read/%d" % channel)
    for channel in WIRED:
        back_to_back("single/%d" % channel, [channel], False)
        back_to_back("initialised-again/%d" % channel, [channel], True)
    back_to_back("in-turn", list(WIRED), False)
    back_to_back("in-turn-initialised-again", list(WIRED), True)
    for name, base in CONVERTERS:
        print("EMU early-after-observation %s %d" % (
            name, bus.ReadDoubleWord(base + ADC_EARLY_STARTS)))


bus.WriteDoubleWord(DBGMCU_REVISION, REVISION_ID)
boost_set = ADC_CR_BOOST_REVISION_Y if REVISION_ID <= REVISION_Y else ADC_CR_BOOST_LATER
for _, base in CONVERTERS:
    bus.WriteDoubleWord(base + ADC_CR, ADC_CR_DEEPPWD | boost_set)
    for index in range(CONVERTER_INPUTS):
        bus.WriteDoubleWord(base + ADC_INJECT + 4 * index, INJECTED[index])

main_address = bus.GetSymbolAddress("main")
machine.Start()
machine.Pause()
taken = 0
while cpu.PC.RawValue != main_address and taken < 2000000:
    cpu.Step(1)
    taken += 1
if cpu.PC.RawValue != main_address:
    raise Exception("the artefact's startup code did not reach main")
bus.WriteWord(CALL_TRAP, NOP)
bus.WriteWord(CALL_TRAP + 2, BRANCH_BACK)

# A read made before any calibration has completed.
read_all("before-init")

# The first initialisation, with nothing wrong.
print("EMU init first %d" % init())
for name, base in CONVERTERS:
    print("EMU calibrated first %s %d" % (name, bus.ReadDoubleWord(base + ADC_CALIBRATED)))
print("EMU first-starts %d" % starts())
read_all("first")
for name, base in CONVERTERS:
    print("EMU converter %s early=%d conversions=%s" % (
        name,
        bus.ReadDoubleWord(base + ADC_EARLY_STARTS),
        ",".join(str(bus.ReadDoubleWord(base + ADC_CONVERSIONS + 4 * i))
                 for i in range(CONVERTER_INPUTS))))

# What the artefact applies when it reads, with the system timer running.
observe()

# The repeat interval, with the tick held so that it is exactly what is written.
hold_tick()
read_at("start", 0, 100000)
read_at("same-tick", 0, 100000)
read_at("five-ticks", 0, 100005)
read_at("six-ticks", 0, 100006)
read_at("other-channel", 1, 100006)
read_at("refused-between", 0, 100009)
read_at("six-after-the-last-start", 0, 100012)
read_at("before-the-wrap", 0, 0xFFFFFFFD)
read_at("five-over-the-wrap", 0, 2)
read_at("six-over-the-wrap", 0, 3)
read_at("before-reinit", 0, 200000)
release_tick()
print("EMU init again %d" % init())
hold_tick()
read_at("soon-after-reinit", 0, 200001)
read_at("later-after-reinit", 0, 200006)
release_tick()

# A conversion that never ends, and the same channel read again, with the fault
# gone, at a tick still inside the interval from that conversion's start.
for name, base in CONVERTERS:
    started_at = tick() + 1000
    set_tick(started_at)
    bus.WriteDoubleWord(base + ADC_FAULT, FAULT_WITHHOLD_CONVERSION)
    status, value = read_sensor(0)
    print("EMU withheld %s %d %d" % (name, status, value))
    bus.WriteDoubleWord(base + ADC_FAULT, 0)
    hold_tick()
    # Short of the interval by more than the one tick that may already be
    # pending when the timer is stopped.
    read_at("after-withheld/%s" % name, 0, started_at + 3)
    release_tick()


def fault_case(case, set_fault, clear_fault):
    """One initialisation with something wrong, after a good one, and what every
    channel reads for the rest of that run; then the good initialisation that
    ends it."""
    set_tick(tick() + 1000)
    for _, base in CONVERTERS:
        bus.WriteDoubleWord(base + ADC_FAULT, 0)
    set_fault()
    before = starts()
    result = init()
    print("EMU case %s init=%d starts=%d calibrated=%s" % (
        case, result, starts() - before, ",".join(str(v) for v in window(ADC_CALIBRATED))))
    set_tick(tick() + 1000)
    read_all(case)
    set_tick(tick() + 1000)
    read_all(case + "/later")
    clear_fault()
    set_tick(tick() + 1000)
    print("EMU case-recovered %s %d" % (case, init()))
    # Read a set time after the start rather than whenever the start happened to
    # finish, so the mains channels -- their chip given no samples -- are past
    # its start allowance and report failed on every case alike.
    set_tick(tick() + 1000)
    read_all(case + "/recovered")


def converter_fault(base, bits):
    return (lambda: bus.WriteDoubleWord(base + ADC_FAULT, bits),
            lambda: bus.WriteDoubleWord(base + ADC_FAULT, 0))


for name, base in CONVERTERS:
    for kind, bits in (("offset-never-completes", FAULT_HANG_OFFSET),
                       ("linearity-never-completes", FAULT_HANG_LINEARITY),
                       ("calibration-error", FAULT_REFUSE_DISABLE)):
        fault_case("%s/%s" % (name, kind), *converter_fault(base, bits))

fault_case("crystal-does-not-start",
           lambda: bus.WriteDoubleWord(RCC_CRYSTAL_FAULT, 1),
           lambda: bus.WriteDoubleWord(RCC_CRYSTAL_FAULT, 0))

print("EMU done")
