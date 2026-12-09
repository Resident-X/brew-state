# Peripheral model for GPIOD, the port the STM32 hardware-seam implementation
# drives the heater outputs on as plain outputs (PD11 for the brew heater, PD12
# for the steam heater).
#
# A register model of the port, as tim1.py is of the timer: it answers the
# accesses the vendor library makes on the firmware's behalf and moves a pin's
# output state only when a write to the set/reset or output data register names
# that pin. Alongside each pin's state it keeps a count of the writes that named
# it, which tells a pin never written from one written the state it already
# held -- the second being what a command sent to the wrong pin looks like.
#
# Register offsets are those of the STM32H743's GPIOD; the part's register
# description is applied over the same window so every access is named in the
# emulator's log by the register it lands on.
#
# The window below is not the part's. It is addressed only from the host side of
# the emulator, never by the firmware:
#
#   0x100 + 4*n   how many writes have named pin n.
#   0x140 + 4*n   the level, 0 or 1, that pin n's line is held at from outside
#                 the controller, where nothing the controller drives holds it.
#                 It reads through the input data register unless the pin is a
#                 plain output, or left analogue, which reads low as on the part.
#
# The output state is read back through the output data register's own offset.

MODER = 0x00
IDR = 0x10
ODR = 0x14
BSRR = 0x18
COUNT_BASE = 0x100
EXTERNAL_BASE = 0x140
PINS = 16
MODE_OUTPUT = 1
MODE_ANALOGUE = 3

# The port's mode register comes out of reset with every pin in analogue mode.
MODER_RESET = 0xFFFFFFFF


def _count(mask):
    for pin in range(PINS):
        if mask & (1 << pin):
            writes[pin] = writes[pin] + 1


if request.IsInit:
    registers = {MODER: MODER_RESET}
    writes = [0] * PINS
    external = {}

elif request.IsWrite:
    offset = request.Offset
    value = request.Value
    if COUNT_BASE <= offset < COUNT_BASE + 4 * PINS:
        writes[(offset - COUNT_BASE) // 4] = value
    elif EXTERNAL_BASE <= offset < EXTERNAL_BASE + 4 * PINS:
        external[(offset - EXTERNAL_BASE) // 4] = 1 if value else 0
    elif offset == BSRR:
        set_pins = value & 0xFFFF
        reset_pins = (value >> 16) & 0xFFFF
        output = registers.get(ODR, 0)
        registers[ODR] = (output & ~reset_pins & 0xFFFF) | set_pins
        _count(set_pins | reset_pins)
    elif offset == ODR:
        _count((registers.get(ODR, 0) ^ value) & 0xFFFF)
        registers[ODR] = value & 0xFFFF
    elif offset != IDR:
        registers[offset] = value

elif request.IsRead:
    offset = request.Offset
    if COUNT_BASE <= offset < COUNT_BASE + 4 * PINS:
        request.Value = writes[(offset - COUNT_BASE) // 4]
    elif EXTERNAL_BASE <= offset < EXTERNAL_BASE + 4 * PINS:
        request.Value = external.get((offset - EXTERNAL_BASE) // 4, 0)
    elif offset == BSRR:
        request.Value = 0
    elif offset == IDR:
        value = registers.get(ODR, 0)
        for pin, level in external.items():
            mode = (registers.get(MODER, MODER_RESET) >> (2 * pin)) & 3
            if mode != MODE_OUTPUT:
                value &= ~(1 << pin) & 0xFFFF
                if mode != MODE_ANALOGUE:
                    value |= level << pin
        request.Value = value
    else:
        request.Value = registers.get(offset, 0)
