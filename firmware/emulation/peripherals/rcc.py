# Model of the STM32H743's reset and clock controller, as far as this firmware
# and the vendor's start-up code reach into it.
#
# The emulator's own model of this block answers the oscillator ready flags but
# does not keep the registers that select the peripheral clock and the
# converter's kernel clock, which is what the converter model reads to say how
# fast the converter the firmware configured would run. So this holds every
# register as written and adds the one behaviour the vendor's code waits on: a
# ready flag follows its enable bit, and the system clock switch reports the
# source it was asked for. No clock is run: the core stays at its reset 64 MHz.
# The serial port's kernel clock selection and clock enable are held the same
# way, as written, for the serial port's check to read back.
#
# One window is not the part's, sits above the last register the block declares
# and is addressed only from the host side of the emulator:
#
#   0x3F0   while non-zero, the external oscillator never becomes ready, which
#           is a crystal that does not start.

CR = 0x00
CFGR = 0x10

CR_RESET = 0x25  # HSI on, ready, divider settled

CR_HSEON = 1 << 16
CR_HSERDY = 1 << 17
CR_HSIDIVF = 1 << 5
CR_D1CKRDY = 1 << 14
CR_D2CKRDY = 1 << 15

# (enable bit, ready bit) of each oscillator and PLL.
READY_FOLLOWS = ((1 << 0, 1 << 2), (1 << 7, 1 << 8), (1 << 12, 1 << 13),
                 (CR_HSEON, CR_HSERDY), (1 << 24, 1 << 25), (1 << 26, 1 << 27),
                 (1 << 28, 1 << 29))

CFGR_SW_MASK = 0x7
CFGR_SWS_SHIFT = 3

CRYSTAL_FAULT = 0x3F0


def _control(value):
    ready = CR_HSIDIVF | CR_D1CKRDY | CR_D2CKRDY
    held = value & ~ready
    for enable, flag in READY_FOLLOWS:
        held = held & ~flag
        if value & enable and not (enable == CR_HSEON and crystal_dead):
            held = held | flag
    return held | CR_HSIDIVF


if request.IsInit:
    crystal_dead = 0
    registers = {CR: CR_RESET}

elif request.IsWrite:
    offset = request.Offset
    if offset == CRYSTAL_FAULT:
        crystal_dead = request.Value
        registers[CR] = _control(registers.get(CR, 0))
    elif offset == CR:
        registers[CR] = _control(request.Value)
    elif offset == CFGR:
        selected = request.Value & CFGR_SW_MASK
        registers[CFGR] = ((request.Value & ~(CFGR_SW_MASK << CFGR_SWS_SHIFT))
                           | (selected << CFGR_SWS_SHIFT))
    else:
        registers[offset] = request.Value

elif request.IsRead:
    if request.Offset == CRYSTAL_FAULT:
        request.Value = crystal_dead
    else:
        request.Value = registers.get(request.Offset, 0)
