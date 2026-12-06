# Brings the target artefact up under emulation and reports how it left the
# serial port the temperature converters and the mains measurement chip share:
# the registers that set the port's edges, clock and mode, what the chip selects
# were when the port was enabled, and what the hardware seam answers after a
# setup in which one step of the port's failed. Every line beginning "EMU " is a
# finding; the suite outside judges them. Nothing is asserted here.
#
# The runner defines five names before including this: REGISTERS, the registers
# read back once start-up completes, as {name: address} taken from the part's
# register description; PORT_WINDOWS, the port model's host-side windows, as
# {name: address}; PORT_FAULTS, the faults the port model can inject, as
# [(name, bits)]; CONVERTER_INJECT, where the converter model takes the figure
# its first input hands back; and FAST_SETTINGS, the faster settings written to
# the edge registers once the runs end, as {name: bits}, to show each register's
# model keeps such a write rather than reading back its reset value.
#
# Calls are made with the core running in long stretches, as the converter run
# makes them: the converter's calibration and the crystal's start-up wait against
# the core's progress.

import time

from Antmicro.Renode.Peripherals.CPU import ExecutionMode, RegisterValue

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

CALL_TRAP = 0x20000100
CALL_SCRATCH = 0x20000200
NOP = 0xBF00
BRANCH_BACK = 0xE7FD

# A figure inside the converter's range, so a read the seam allows is valid.
INJECTED = 1234

# The output channel and sensor channel asked of the seam to see whether it
# stands ready: the first of each, the output commanded off.
OUTPUT_CHANNEL = 0
SENSOR_CHANNEL = 0

LOOK_EVERY_S = 0.002
LOOK_AT_MOST_EVERY_S = 0.5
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


def output_accepted():
    return call("hw_output_set", [OUTPUT_CHANNEL, 0]) & 0xFF


def set_tick(value):
    bus.WriteDoubleWord(bus.GetSymbolAddress("uwTick"), value & 0xFFFFFFFF)


def tick():
    return bus.ReadDoubleWord(bus.GetSymbolAddress("uwTick"))


def sensor_status():
    """The status of one read of the first sensor channel, made long enough
    after the last that the seam's repeat interval cannot be what refuses it."""
    set_tick(tick() + 1000)
    bus.WriteDoubleWord(CALL_SCRATCH, 0)
    bus.WriteDoubleWord(CALL_SCRATCH + 4, 0)
    call("hw_sensor_read", [CALL_SCRATCH, SENSOR_CHANNEL])
    return bus.ReadDoubleWord(CALL_SCRATCH)


def report_ready(label):
    print("EMU ready %s %d %d" % (label, output_accepted(), sensor_status()))


def report_port(label):
    for name in sorted(REGISTERS):
        print("EMU register %s %s %d" % (label, name, bus.ReadDoubleWord(REGISTERS[name])))
    for name in sorted(PORT_WINDOWS):
        if name != "fault":
            print("EMU port %s %s %d" % (label, name, bus.ReadDoubleWord(PORT_WINDOWS[name])))


bus.WriteDoubleWord(CONVERTER_INJECT, INJECTED)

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

# Start-up as the artefact ships, from reset.
print("EMU init first %d" % init())
report_port("first")
report_ready("first")

# One start-up for each fault of the port's setup, each after a good one, and the
# good start-up that ends it.
for case, bits in PORT_FAULTS:
    bus.WriteDoubleWord(PORT_WINDOWS["enables"], 0)
    bus.WriteDoubleWord(PORT_WINDOWS["fault"], bits)
    print("EMU init %s %d" % (case, init()))
    report_port(case)
    report_ready(case)
    bus.WriteDoubleWord(PORT_WINDOWS["fault"], 0)
    recovered = case + "/recovered"
    bus.WriteDoubleWord(PORT_WINDOWS["enables"], 0)
    print("EMU init %s %d" % (recovered, init()))
    report_port(recovered)
    report_ready(recovered)

# Whether the models of the registers that set the edges keep a faster setting
# written to them, so a faster setting the artefact left would be read back. Each
# register is put back as the runs left it.
for name, bits in sorted(FAST_SETTINGS.items()):
    before = bus.ReadDoubleWord(REGISTERS[name])
    bus.WriteDoubleWord(REGISTERS[name], before | bits)
    print("EMU kept %s %d %d" % (name, bits, bus.ReadDoubleWord(REGISTERS[name])))
    bus.WriteDoubleWord(REGISTERS[name], before)

print("EMU done")
