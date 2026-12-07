# Peripheral model for SPI3, the serial port the STM32 hardware-seam
# implementation sets up for the two temperature converters and the mains
# measurement chip.
#
# A register model of the port, as tim1.py is of the timer: it holds the
# configuration the firmware and the vendor library write, and reports the port
# enabled once the enable bit is set. A byte written to the transmit register of
# an enabled, started master is exchanged at once with whichever chip is selected,
# and the byte that comes back is held for the receive register. Of the three
# chips on the bus only the mains measurement chip is modelled; a byte clocked
# with none of it selected comes back as the idle line, all ones.
#
# The mains measurement chip is an AMC131M02 (TI SBASA56) as far as the firmware
# reaches into it: frames of four 24-bit words, the host's command in the first
# and the chip's answer to the previous frame's command, its two channels'
# samples and a CCITT CRC over the first three coming back; single-register reads
# and writes, the identity, mode, clock, gain and isolated-supply registers, the
# status word with its reset, word-length, supply-fault and new-sample bits. It
# answers only with its select low and its reset line an output driven high,
# each on the pin the harness names from the board's pin allocation record. It
# does not see its reset line pulsed -- nothing tells a model of this kind when a
# pin changes -- so it is a chip whose registers come up at their reset values
# when the machine starts; whether the firmware pulses the line is read from the
# emulator's log of the port's writes. A frame begins with the first byte after
# the select has been seen high, which the firmware shows by reading the status
# register before it selects the chip.
#
# The harness gives the chip its samples: it writes both channels' codes and
# marks the sample new, then drives the chip's data-ready pin low, and the next
# frame the firmware reads carries that sample with both new-sample bits set.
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
#
# and, for the mains measurement chip:
#
#   0x380   the next sample's channel 0 code, a 24-bit two's complement figure.
#   0x384   the next sample's channel 1 code.
#   0x388   1 while a sample is ready and not yet read. Writing 1 makes the codes
#           above the ready sample.
#   0x38C   how many frames have carried a new sample. Writing it sets the count.
#   0x390   how many whole frames the chip has exchanged.
#   0x394   faults to inject, as the bits CHIP_FAULT_* name: a chip that does not
#           answer, every byte coming back as the idle line.
#   0x398   a chip register's address, for the window below.
#   0x39C   that register's value as the chip holds it.
#   0x3A0   the chip's select pin, as port number times 16 plus pin (PA15 is 15).
#   0x3A4   the chip's reset pin, the same way.
#   0x3A8   the last command the chip received.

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

TXDR = 0x20
RXDR = 0x30
CR1_CSTART = 1 << 9
SR_RXP = 1 << 0

CHIP_SAMPLE_0 = 0x380
CHIP_SAMPLE_1 = 0x384
CHIP_SAMPLE_READY = 0x388
CHIP_SAMPLES_READ = 0x38C
CHIP_FRAMES = 0x390
CHIP_FAULT = 0x394
CHIP_REGISTER_SELECT = 0x398
CHIP_REGISTER_VALUE = 0x39C
CHIP_SELECT_PIN = 0x3A0
CHIP_RESET_PIN = 0x3A4
CHIP_LAST_COMMAND = 0x3A8

CHIP_FAULT_SILENT = 1

CHIP_WINDOWS = (CHIP_SAMPLE_0, CHIP_SAMPLE_1, CHIP_SAMPLE_READY, CHIP_SAMPLES_READ, CHIP_FRAMES,
                CHIP_FAULT, CHIP_REGISTER_SELECT, CHIP_REGISTER_VALUE, CHIP_SELECT_PIN,
                CHIP_RESET_PIN, CHIP_LAST_COMMAND)

GPIO_BASE = 0x58020000
GPIO_STRIDE = 0x400
GPIO_MODER = 0x00
GPIO_ODR = 0x14

# The chip's registers at reset (SBASA56, Table 8-13), and the ones its host may write.
CHIP_ID = 0x00
CHIP_STATUS = 0x01
CHIP_MODE = 0x02
CHIP_CLOCK = 0x03
CHIP_GAIN = 0x04
CHIP_DCDC_CTRL = 0x31
CHIP_RESET_REGISTERS = {CHIP_ID: 0x2240, CHIP_MODE: 0x0510, CHIP_CLOCK: 0x030E, CHIP_GAIN: 0x0000,
                        CHIP_DCDC_CTRL: 0x0000}
CHIP_WRITABLE = (CHIP_MODE, CHIP_CLOCK, CHIP_GAIN, CHIP_DCDC_CTRL)

STATUS_RESET = 1 << 10
STATUS_WLENGTH_24 = 1 << 8
STATUS_SEC_FAIL = 1 << 6
STATUS_DRDY_BOTH = 0x3
MODE_RESET = 1 << 10
DCDC_EN = 1 << 0

FRAME_BYTES = 12


def _word(address):
    return self.GetMachine().SystemBus.ReadDoubleWord(address)


def _pin_level(pin, register):
    if pin < 0:
        return None
    return (_word(GPIO_BASE + GPIO_STRIDE * (pin // 16) + register) >> (pin % 16)) & 1


def _pin_mode(pin):
    if pin < 0:
        return None
    return (_word(GPIO_BASE + GPIO_STRIDE * (pin // 16) + GPIO_MODER) >> (2 * (pin % 16))) & 3


def _chip_selected():
    return _pin_level(chip["select_pin"], GPIO_ODR) == 0


def _chip_running():
    return (_pin_mode(chip["reset_pin"]) == 1 and _pin_level(chip["reset_pin"], GPIO_ODR) == 1
            and not chip["fault"] & CHIP_FAULT_SILENT)


def _crc(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def _status():
    value = STATUS_WLENGTH_24
    if chip["registers"][CHIP_MODE] & MODE_RESET:
        value |= STATUS_RESET
    if chip["supply_fault_latched"]:
        value |= STATUS_SEC_FAIL
    if chip["ready"]:
        value |= STATUS_DRDY_BOTH
    # Reading the status clears the latched supply fault once the supply is up.
    chip["supply_fault_latched"] = not chip["registers"][CHIP_DCDC_CTRL] & DCDC_EN
    return value


def _sample_word(code):
    return code & 0xFFFFFF


def _begin_frame():
    # A response that is the status word is the status as the frame goes out.
    response = _status() if chip["response"] is None else chip["response"]
    words = [response << 8, _sample_word(chip["samples"][0]),
             _sample_word(chip["samples"][1])]
    data = []
    for word in words:
        data += [(word >> 16) & 0xFF, (word >> 8) & 0xFF, word & 0xFF]
    crc = _crc(data)
    data += [(crc >> 8) & 0xFF, crc & 0xFF, 0]
    chip["out"] = data
    chip["carries_sample"] = chip["ready"]
    chip["in"] = []


def _end_frame():
    received = chip["in"]
    command = (received[0] << 8) | received[1]
    data = (received[3] << 8) | received[4]
    chip["last_command"] = command
    chip["frames"] += 1
    if chip["carries_sample"]:
        chip["ready"] = False
        chip["samples_read"] += 1
    address = (command >> 7) & 0x3F
    if command & 0xE000 == 0xA000 and command & 0x7F == 0 and address == CHIP_STATUS:
        chip["response"] = _status()
    elif command & 0xE000 == 0xA000 and command & 0x7F == 0:
        chip["response"] = chip["registers"].get(address, 0)
    elif command & 0xE000 == 0x6000 and command & 0x7F == 0:
        if address in CHIP_WRITABLE:
            chip["registers"][address] = data
        chip["response"] = 0x4000 | (address << 7)
    else:
        chip["response"] = None


def _exchange(byte):
    if not _chip_selected() or not _chip_running():
        chip["position"] = 0
        return 0xFF
    if chip["position"] == 0:
        _begin_frame()
    out = chip["out"][chip["position"]]
    chip["in"].append(byte & 0xFF)
    chip["position"] += 1
    if chip["position"] == FRAME_BYTES:
        _end_frame()
        chip["position"] = 0
    return out


def _signed(value):
    value &= 0xFFFFFF
    return value - 0x1000000 if value & 0x800000 else value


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
    received = []
    chip = {"registers": dict(CHIP_RESET_REGISTERS), "response": None, "position": 0, "out": [],
            "in": [], "samples": [0, 0], "ready": False, "carries_sample": False,
            "samples_read": 0, "frames": 0, "fault": 0, "select": 0, "select_pin": -1,
            "reset_pin": -1, "supply_fault_latched": True, "last_command": 0}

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
    elif offset == CHIP_SAMPLE_0:
        chip["samples"][0] = _signed(value)
    elif offset == CHIP_SAMPLE_1:
        chip["samples"][1] = _signed(value)
    elif offset == CHIP_SAMPLE_READY:
        chip["ready"] = bool(value)
    elif offset == CHIP_SAMPLES_READ:
        chip["samples_read"] = value
    elif offset == CHIP_FRAMES:
        chip["frames"] = value
    elif offset == CHIP_FAULT:
        chip["fault"] = value
    elif offset == CHIP_REGISTER_SELECT:
        chip["select"] = value
    elif offset == CHIP_SELECT_PIN:
        chip["select_pin"] = value
    elif offset == CHIP_RESET_PIN:
        chip["reset_pin"] = value
    elif offset == TXDR:
        control = registers.get(CR1, 0)
        if control & CR1_SPE and control & CR1_CSTART and registers.get(CFG2, 0) & CFG2_MASTER:
            received.append(_exchange(value))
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
    elif offset == CHIP_SAMPLE_0:
        request.Value = chip["samples"][0] & 0xFFFFFF
    elif offset == CHIP_SAMPLE_1:
        request.Value = chip["samples"][1] & 0xFFFFFF
    elif offset == CHIP_SAMPLE_READY:
        request.Value = 1 if chip["ready"] else 0
    elif offset == CHIP_SAMPLES_READ:
        request.Value = chip["samples_read"]
    elif offset == CHIP_FRAMES:
        request.Value = chip["frames"]
    elif offset == CHIP_FAULT:
        request.Value = chip["fault"]
    elif offset == CHIP_REGISTER_SELECT:
        request.Value = chip["select"]
    elif offset == CHIP_REGISTER_VALUE:
        request.Value = chip["registers"].get(chip["select"], 0)
    elif offset == CHIP_SELECT_PIN:
        request.Value = chip["select_pin"] & 0xFFFFFFFF
    elif offset == CHIP_RESET_PIN:
        request.Value = chip["reset_pin"] & 0xFFFFFFFF
    elif offset == CHIP_LAST_COMMAND:
        request.Value = chip["last_command"]
    elif offset == RXDR:
        request.Value = received.pop(0) if received else 0
    elif offset == SR:
        # The select seen high ends any frame in progress, as the chip's own
        # framing does.
        if chip["position"] and not _chip_selected():
            chip["position"] = 0
        request.Value = registers.get(SR, 0) | (SR_RXP if received else 0)
    else:
        request.Value = registers.get(offset, 0)
