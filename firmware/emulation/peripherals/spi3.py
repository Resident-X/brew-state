# Peripheral model for SPI3, the serial port the STM32 hardware-seam
# implementation sets up for the two temperature converters and the mains
# measurement chip.
#
# A register model of the port, as tim1.py is of the timer: it holds the
# configuration the firmware and the vendor library write, and reports the port
# enabled once the enable bit is set. No transfer is modelled: the traffic on this
# bus belongs to the work that sends it, and the firmware sends none yet.
#
# It keeps the part's rules that decide whether the port comes up as set: the two
# configuration registers do not take a write while the port is enabled, and
# enabling a master whose select is managed by software with its internal select
# low is a mode fault, which sets the mode fault flag and leaves the port disabled
# and in slave mode. Writing the flag's clear bit clears it.
#
# At each enable it takes a reading of the ports the chip selects sit on, so what
# the selects were when the port was enabled can be judged, not only what they
# are once start-up has finished.
#
# Register offsets are those of the STM32H743's SPI3; the part's register
# description is applied over the same window so every access is named in the
# emulator's log by the register it lands on.
#
# The windows below are not the part's: each is at an offset SPI3 declares no
# register at. They are addressed only from the host side of the emulator, never
# by the firmware:
#
#   0x3E0   at the last enable: GPIOA's mode register.
#   0x3E4   at the last enable: GPIOA's output data register.
#   0x3E8   at the last enable: GPIOD's mode register.
#   0x3EC   at the last enable: GPIOD's output data register.
#   0x3F0   faults to inject, as the bits FAULT_* name: a mode fault on every
#           enable, and configuration writes that are not held, which also puts
#           the configuration registers back at their reset values.
#   0x3F4   how many times the port has been enabled. Writing it sets the count.

CR1 = 0x00
CFG1 = 0x08
CFG2 = 0x0C
SR = 0x14
IFCR = 0x18
CRCPOLY = 0x40

CR1_SPE = 1 << 0
CR1_SSI = 1 << 12
CFG2_MASTER = 1 << 22
CFG2_SSM = 1 << 26
SR_MODF = 1 << 9
IFCR_MODFC = 1 << 9

# The part's reset values of the registers that do not reset to zero.
RESET = {CFG1: 0x00070007, SR: 0x00001002, CRCPOLY: 0x00000107}

GPIOA_MODER = 0x58020000
GPIOA_ODR = 0x58020014
GPIOD_MODER = 0x58020C00
GPIOD_ODR = 0x58020C14

AT_ENABLE_A_MODER = 0x3E0
AT_ENABLE_A_ODR = 0x3E4
AT_ENABLE_D_MODER = 0x3E8
AT_ENABLE_D_ODR = 0x3EC
FAULT = 0x3F0
ENABLES = 0x3F4

FAULT_MODE_FAULT = 1
FAULT_CONFIGURATION_NOT_HELD = 2

HOST_WINDOWS = (AT_ENABLE_A_MODER, AT_ENABLE_A_ODR, AT_ENABLE_D_MODER, AT_ENABLE_D_ODR)


def _word(address):
    return self.GetMachine().SystemBus.ReadDoubleWord(address)


def _mode_fault(control):
    if state["fault"] & FAULT_MODE_FAULT:
        return True
    configuration = registers.get(CFG2, 0)
    return bool(configuration & CFG2_MASTER and configuration & CFG2_SSM
                and not control & CR1_SSI)


def _enable(control):
    if _mode_fault(control):
        registers[SR] = registers.get(SR, 0) | SR_MODF
        registers[CFG2] = registers.get(CFG2, 0) & ~CFG2_MASTER
        return control & ~CR1_SPE
    state["enables"] = state["enables"] + 1
    for window, address in zip(HOST_WINDOWS, (GPIOA_MODER, GPIOA_ODR, GPIOD_MODER, GPIOD_ODR)):
        at_enable[window] = _word(address)
    return control


if request.IsInit:
    registers = dict(RESET)
    at_enable = dict((window, 0) for window in HOST_WINDOWS)
    state = {"fault": 0, "enables": 0}

elif request.IsWrite:
    offset = request.Offset
    value = request.Value
    if offset == FAULT:
        state["fault"] = value
        if value & FAULT_CONFIGURATION_NOT_HELD:
            registers[CFG1] = RESET[CFG1]
            registers[CFG2] = 0
    elif offset == ENABLES:
        state["enables"] = value
    elif offset in HOST_WINDOWS:
        at_enable[offset] = value
    elif offset == CR1:
        if value & CR1_SPE and not registers.get(CR1, 0) & CR1_SPE:
            value = _enable(value)
        registers[CR1] = value
    elif offset in (CFG1, CFG2):
        if not registers.get(CR1, 0) & CR1_SPE and not state["fault"] & FAULT_CONFIGURATION_NOT_HELD:
            registers[offset] = value
    elif offset == IFCR:
        if value & IFCR_MODFC:
            registers[SR] = registers.get(SR, 0) & ~SR_MODF
    elif offset != SR:
        registers[offset] = value

elif request.IsRead:
    offset = request.Offset
    if offset == FAULT:
        request.Value = state["fault"]
    elif offset == ENABLES:
        request.Value = state["enables"]
    elif offset in HOST_WINDOWS:
        request.Value = at_enable[offset]
    elif offset == IFCR:
        request.Value = 0
    else:
        request.Value = registers.get(offset, 0)
