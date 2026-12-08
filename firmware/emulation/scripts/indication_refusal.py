# Starts the target artefact from reset, as a power-up does, and reports whether
# main() reached the control path. Every line beginning "EMU " is a finding; the
# suite outside judges them. Nothing is asserted here.
#
# The runner defines four names before including this: LABEL, what the run is
# reported under; SEED, None or (offset, byte), a byte written into the carried
# indication table before the core starts; RUN_FOR_S, how many emulated seconds
# the core may run before the run ends; and CONVERTER_INJECT, where the
# converter model takes the figure its first input hands back.
#
# Entering the control path is control_init being called. Its first instruction
# is replaced with a branch to itself, so a core that reaches it stays there and
# is seen there however long the run goes on.

import time

from Antmicro.Renode.Peripherals.CPU import ExecutionMode

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

BRANCH_TO_SELF = 0xE7FE
INJECTED = 1234
LOOK_EVERY_S = 0.002
LOOK_AT_MOST_EVERY_S = 0.5
BACKSTOP_HOST_S = 1800.0


def virtual_seconds():
    return machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds / 1e6


bus.WriteDoubleWord(CONVERTER_INJECT, INJECTED)

table = bus.GetSymbolAddress("reference_indication")
if SEED is not None:
    offset, byte = SEED
    bus.WriteByte(table + offset, byte)
    print("EMU seeded %s %d %d" % (LABEL, offset, bus.ReadByte(table + offset)))

control_init = bus.GetSymbolAddress("control_init")
bus.WriteWord(control_init, BRANCH_TO_SELF)

# Through the start-up code to main, a step at a time, as the other runs reach it.
main_address = bus.GetSymbolAddress("main")
machine.Start()
machine.Pause()
taken = 0
while cpu.PC.RawValue != main_address and taken < 2000000:
    cpu.Step(1)
    taken += 1
if cpu.PC.RawValue != main_address:
    raise Exception("the artefact's startup code did not reach main")

cpu.ExecutionMode = ExecutionMode.Continuous
reached = False
wait = LOOK_EVERY_S
started = time.time()
while virtual_seconds() < RUN_FOR_S:
    if time.time() - started >= BACKSTOP_HOST_S:
        raise Exception("the emulator did not advance %s emulated seconds within %d seconds "
                        "of host time" % (RUN_FOR_S, BACKSTOP_HOST_S))
    machine.Start()
    time.sleep(wait)
    machine.Pause()
    if cpu.PC.RawValue == control_init:
        reached = True
        break
    wait = min(wait * 2, LOOK_AT_MOST_EVERY_S)

pc = cpu.PC.RawValue
print("EMU run %s %d %.6f %s" % (LABEL, 1 if reached else 0, virtual_seconds(),
                                  bus.FindSymbolAt(pc) or "0x%X" % pc))
print("EMU done")
