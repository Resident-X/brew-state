# Run after exercise.py, in the same interpreter, when the runner is asked to
# show that its checks on where accesses landed can fail.
#
# The core itself makes the stores: a two-instruction routine is placed in the
# tightly-coupled data memory and run, so what the emulator logs is an access by
# an instruction the emulated processor executed, not by the harness. The
# artefact is not altered and holds no hook for this.

# str r1, [r0] ; bx lr
STORE_ROUTINE = 0x20000400
STORE_INSTRUCTION = 0x6001
RETURN_INSTRUCTION = 0x4770

# Where the converter data register sat on the part the emulation tier modelled
# before this one: reserved on this part, so nothing is mapped there.
EARLIER_DATA_REGISTER = 0x4001204C
# An offset inside this converter's own window at which it declares no register:
# the earlier part had an injected data register there.
UNDECLARED_CONVERTER_OFFSET = ADC1_BASE + 0x48
# The control register of the second converter, which the seam never drives and
# which this machine therefore maps nothing to, but which the part does declare.
SECOND_CONVERTER_CONTROL = 0x40022108

bus.WriteWord(STORE_ROUTINE, STORE_INSTRUCTION)
bus.WriteWord(STORE_ROUTINE + 2, RETURN_INSTRUCTION)

for address in (EARLIER_DATA_REGISTER, UNDECLARED_CONVERTER_OFFSET, SECOND_CONVERTER_CONTROL):
    call_at(STORE_ROUTINE, "the stray store", [address, 0x5A])
    print("EMU stray %d" % address)
