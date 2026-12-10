# Peripheral model for ADC1, the converter the STM32 hardware-seam
# implementation samples every sensor channel through.
#
# It is a register model, not a re-expression of the seam: it answers the
# memory-mapped accesses the compiled firmware really makes -- the ones the
# vendor library issues on its behalf -- and knows nothing about the seam's
# vocabulary. What makes it a model of four channels rather than of one is that
# the value it returns from the data register is selected by the regular-sequence
# register the firmware wrote first. A model returning one figure whatever was
# selected would let a firmware that addressed the wrong converter input pass.
#
# Register offsets are those of the STM32H743's ADC1; the part's register
# description is applied to the machine so that an access is named in the
# emulator's log by the register it lands on, and the check beside this model
# holds every offset the firmware touches to the ones that description declares.
#
# It answers what the firmware and the vendor driver wait on: a calibration
# request clears itself, enabling sets the ready flag, disabling takes the
# converter off again, starting sets the end-of-conversion flags and clears the
# start bit, and reading the data register clears the end-of-conversion flag. A
# conversion completes at once. The data register is the part's 16-bit result in
# a 32-bit register, and the model hands back whatever figure its input holds
# without masking it, which is what lets a sample no 16-bit conversion could
# produce be driven in.
#
# It keeps what the part's two calibrations are: a calibration run does the
# offset calibration, and the linearity calibration too when the request asks for
# it, and only on a converter that is out of deep power-down, with its regulator
# on and disabled. Entering deep power-down loses both. A conversion started
# before both are done is counted.
#
# And it keeps a log of the conversions started, each with what it would be
# converted under, worked out at the start from the registers the firmware wrote:
# the kernel clock the reset and clock controller selects, with the external
# oscillator at the board's crystal frequency, the common block's clock mode and
# prescaler, the further halving revision V and later make, the sample time of
# the selected channel, the boost field and the analogue switch booster. Each is
# stamped with the emulation's virtual time, and with how long before it the
# channel was last selected. Nothing takes that long to convert: the figures are
# reported, not waited out.
#
# The windows below are not the part's: each is at an offset ADC1 declares no
# register at. They are addressed only from the host side of the emulator and
# never by the firmware, which is what keeps them from being a peripheral the
# firmware could accidentally depend on:
#
#   0x50         faults to inject, as the bits FAULT_* name. Writing it, zero
#                included, also leaves the converter uncalibrated and releases
#                whatever an earlier fault held stuck.
#   0x54         the calibrations done: bit 0 offset, bit 1 linearity.
#   0x58         conversions started before both calibrations were done.
#   0x5C         the converter clock of the last conversion started, in hertz,
#                and 0 when the selected source is not running or not modelled.
#   0x70 + 4*n   the acquisition time of the last conversion started on input n,
#                in nanoseconds.
#   0x90         at the last conversion started: the BOOST field, with the
#                analogue switch booster's enable at bit 8.
#   0x94         conversion starts the firmware asked for, honoured or not.
#   0x98         how many conversions the log holds. Writing it empties the log.
#   0x9C         the logged figure to read: the conversion's place in the log
#                times LOG_STRIDE, plus the figure's place in LOG_FIELDS.
#   0xA8         the figure selected.
#
#   0x44         the converter channel number the next write to 0x48 holds a
#                figure for: a channel with no sensor behind it, which the model
#                then answers with that figure.
#   0x48         the figure the selected such channel answers.
#   0x2C         conversions started on such a channel.
#
#   0xD0 + 4*n   the converter channel number input n is wired to. Written by
#                the emulator's script from the table the hardware seam itself
#                declares, so no channel number is stated a second time here.
#   0xE0 + 4*n   how many conversions have been completed on input n. Read by
#                the harness afterwards, so that a channel nothing sampled is
#                distinguishable from one that sampled and returned zero.
#   0xF0 + 4*n   the conversion result to hand back when input n is selected.
#                The harness writes these before the firmware runs.
#
# The last of them is one way a channel is driven into reporting a failed
# reading rather than an absent or a trustworthy one: a figure written there
# above the converter's own full scale is a sample that came back unusable, and
# the seam answers it as a failure. The other is a conversion withheld, which the
# seam gives up on against the millisecond tick, so only a run that lets the core
# run freely gets an answer from it.
#
# A converter input's figure is drawn from the plant bridge instead of the
# injected window -- see plant_bridge.py -- when the closed-loop runner has
# configured one. It is opt-in on the same terms tim1.py's own bridge call is: the
# channel-addressing run this tier's own tests exercise configures no bridge,
# so INJECT_BASE stays exactly what the harness wrote there on that run.

import os

ISR = 0x00
CR = 0x08
SQR1 = 0x30
DR = 0x40

ISR_ADRDY = 1 << 0
ISR_EOC = 1 << 2
ISR_EOS = 1 << 3

CR_ADEN = 1 << 0
CR_ADDIS = 1 << 1
CR_ADSTART = 1 << 2
CR_JADSTART = 1 << 3
CR_ADSTP = 1 << 4
CR_JADSTP = 1 << 5
CR_BOOST_SHIFT = 8
CR_BOOST_MASK = 0x3
CR_ADCALLIN = 1 << 16
CR_ADVREGEN = 1 << 28
CR_DEEPPWD = 1 << 29
CR_ADCAL = 1 << 31

# The bits software can only set: writing a zero to one of them changes nothing,
# and the part clears it.
CR_SET_ONLY = (CR_ADEN | CR_ADDIS | CR_ADSTART | CR_JADSTART | CR_ADSTP
               | CR_JADSTP | CR_ADCAL)

CR_RESET = CR_DEEPPWD

SQR1_SQ1_SHIFT = 6
SQR1_SQ1_MASK = 0x1F

SMPR1 = 0x14
SMPR2 = 0x18
SMP_BITS = 3
SMP_PER_REGISTER = 10
# The sample times the part offers, in half cycles of the converter clock, by the
# value of a channel's sample-time field.
SMP_HALF_CYCLES = (3, 5, 17, 33, 65, 129, 775, 1621)

# What the converter's clock is made from, each register at its part address.
RCC_CR = 0x58024400
RCC_CR_HSIRDY = 1 << 2
RCC_CR_CSIRDY = 1 << 8
RCC_CR_HSERDY = 1 << 17
RCC_D1CCIPR = 0x5802444C
RCC_D3CCIPR = 0x58024458
D1CCIPR_CKPERSEL_SHIFT = 28
D3CCIPR_ADCSEL_SHIFT = 16
ADCSEL_PER_CK = 2
SELECTOR_MASK = 0x3
ADC_COMMON_CCR = 0x40022308
CCR_CKMODE_SHIFT = 16
CCR_PRESC_SHIFT = 18
CCR_PRESC_MASK = 0xF
ASYNC_DIVIDERS = (1, 2, 4, 6, 8, 10, 12, 16, 32, 64, 128, 256)
SYNC_DIVIDERS = (None, 1, 2, 4)
DBGMCU_IDC = 0x5C001000
REVISION_Y = 0x1003
SYSCFG_PMCR = 0x58000404
SYSCFG_PMCR_BOOSTE = 1 << 8
BOOSTER_SHIFT = 8

HSI_HZ = 64000000
CSI_HZ = 4000000
# The crystal on the board, which the emulated part's external oscillator is.
HSE_HZ = 8000000

# What the log holds for each conversion: the input read (NO_INPUT for a channel
# none is wired to), the virtual time of the start in microseconds, the kernel
# clock selection, the peripheral clock selection, whether the crystal is
# running, the common block's clock mode, the division its prescaler makes, the
# converter clock in hertz (0 when the selected source is not running or not
# modelled), the selected channel's sample time in half cycles, the microseconds
# since the channel was selected, the BOOST field and the booster's enable.
LOG_FIELDS = ("input", "start_us", "kernel_selection", "peripheral_selection",
              "crystal_running", "clock_mode", "division", "clock_hz",
              "sample_half_cycles", "since_selection_us", "boost", "booster")
LOG_STRIDE = 16
NO_INPUT = 0xFF

CALIBRATED_OFFSET = 1
CALIBRATED_LINEARITY = 2
CALIBRATED_BOTH = 3

# The faults. A calibration that never completes, when it does the named kind;
# a converter that reads as enabled and will not be disabled, which is what the
# firmware's calibration reports an error on; and a conversion that never ends.
FAULT_HANG_OFFSET = 1
FAULT_HANG_LINEARITY = 2
FAULT_REFUSE_DISABLE = 4
FAULT_WITHHOLD_CONVERSION = 8

FAULT = 0x50
CALIBRATED = 0x54
EARLY_STARTS = 0x58
CLOCK_HZ = 0x5C
ACQUIRE_BASE = 0x70
BOOST_SEEN = 0x90
START_REQUESTS = 0x94
LOG_COUNT = 0x98
LOG_SELECT = 0x9C
LOG_DATA = 0xA8
SPARE_SELECT = 0x44
SPARE_VALUE = 0x48
SPARE_READS = 0x2C

CHANNEL_BASE = 0xD0
COUNT_BASE = 0xE0
INJECT_BASE = 0xF0
PORT_INPUTS = 4

_BRIDGE_PERIPHERALS_DIR_ENV = "BREW_STATE_EMULATION_PERIPHERALS_DIR"


def _plant_bridge():
    peripherals_dir = os.environ.get(_BRIDGE_PERIPHERALS_DIR_ENV)
    if not peripherals_dir:
        return None
    import sys
    if peripherals_dir not in sys.path:
        sys.path.insert(0, peripherals_dir)
    import plant_bridge
    return plant_bridge.get()


def _window(offset, base):
    if base <= offset < base + 4 * PORT_INPUTS and (offset - base) % 4 == 0:
        return (offset - base) // 4
    return None


def _selected_channel():
    return (registers.get(SQR1, 0) >> SQR1_SQ1_SHIFT) & SQR1_SQ1_MASK


def _word(address):
    return self.GetMachine().SystemBus.ReadDoubleWord(address)


def _revision():
    return _word(DBGMCU_IDC) >> 16


def _now_us():
    machine = self.GetMachine()
    # The core's own progress, which virtual time otherwise lags by up to a
    # synchronisation quantum.
    machine.SystemBus.GetCurrentCPU().SyncTime()
    return int(machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds) & 0xFFFFFFFF


def _kernel_selection():
    return (_word(RCC_D3CCIPR) >> D3CCIPR_ADCSEL_SHIFT) & SELECTOR_MASK


def _peripheral_selection():
    return (_word(RCC_D1CCIPR) >> D1CCIPR_CKPERSEL_SHIFT) & SELECTOR_MASK


def _kernel_clock_hz():
    """The converter's asynchronous kernel clock as the reset and clock
    controller selects it, 0 for a source that is not running or a PLL, which
    this machine does not model.
    """
    if _kernel_selection() != ADCSEL_PER_CK:
        return 0
    chosen = _peripheral_selection()
    sources = ((RCC_CR_HSIRDY, HSI_HZ), (RCC_CR_CSIRDY, CSI_HZ), (RCC_CR_HSERDY, HSE_HZ))
    if chosen >= len(sources):
        return 0
    ready, hertz = sources[chosen]
    return hertz if _word(RCC_CR) & ready else 0


def _clock():
    """(clock mode, division, converter clock in hertz), the last two 0 for a
    prescaler the part does not offer."""
    common = _word(ADC_COMMON_CCR)
    mode = (common >> CCR_CKMODE_SHIFT) & SELECTOR_MASK
    if mode:
        division = SYNC_DIVIDERS[mode]
        hertz = HSI_HZ // division
    else:
        prescaler = (common >> CCR_PRESC_SHIFT) & CCR_PRESC_MASK
        if prescaler >= len(ASYNC_DIVIDERS):
            return mode, 0, 0
        division = ASYNC_DIVIDERS[prescaler]
        hertz = _kernel_clock_hz() // division
    return mode, division, hertz // 2 if _revision() > REVISION_Y else hertz


def _sample_half_cycles():
    channel = _selected_channel()
    register = SMPR1 if channel < SMP_PER_REGISTER else SMPR2
    shift = SMP_BITS * (channel % SMP_PER_REGISTER)
    return SMP_HALF_CYCLES[(registers.get(register, 0) >> shift) & ((1 << SMP_BITS) - 1)]


def _log_start(control, index):
    """Keep what a conversion started now is converted under, and when."""
    now = _now_us()
    mode, division, hertz = _clock()
    half_cycles = _sample_half_cycles()
    boost = (control >> CR_BOOST_SHIFT) & CR_BOOST_MASK
    booster = 1 if _word(SYSCFG_PMCR) & SYSCFG_PMCR_BOOSTE else 0
    log.append((
        NO_INPUT if index is None else index, now, _kernel_selection(), _peripheral_selection(),
        1 if _word(RCC_CR) & RCC_CR_HSERDY else 0, mode, division, hertz, half_cycles,
        (now - selected_at) & 0xFFFFFFFF, boost, booster))
    observed[CLOCK_HZ] = hertz
    observed[BOOST_SEEN] = boost | (booster << BOOSTER_SHIFT)
    if index is not None:
        acquired[index] = (half_cycles * 500000000 // hertz) if hertz else 0


def _logged(selection):
    entry, field = selection // LOG_STRIDE, selection % LOG_STRIDE
    if entry >= len(log) or field >= len(LOG_FIELDS):
        return 0
    return log[entry][field]


def _calibrate(control, requested):
    """What a calibration request does: the CR value left behind."""
    global calibrated
    linearity = requested & CR_ADCALLIN
    if fault & FAULT_HANG_OFFSET or (linearity and fault & FAULT_HANG_LINEARITY):
        return control
    if control & CR_ADVREGEN and not control & (CR_DEEPPWD | CR_ADEN):
        calibrated = calibrated | CALIBRATED_OFFSET
        if linearity:
            calibrated = calibrated | CALIBRATED_LINEARITY
    return control & ~CR_ADCAL


def _selected_input():
    """The input the first conversion of the regular sequence reads, or None
    for a converter channel no input is wired to. The sequence this firmware
    configures is one conversion long.
    """
    number = _selected_channel()
    for index in range(PORT_INPUTS):
        if wired[index] == number:
            return index
    return None


if request.IsInit:
    registers = {CR: CR_RESET}
    wired = [None] * PORT_INPUTS
    injected = [0] * PORT_INPUTS
    conversions = [0] * PORT_INPUTS
    fault = 0
    calibrated = 0
    observed = {EARLY_STARTS: 0, CLOCK_HZ: 0, BOOST_SEEN: 0, START_REQUESTS: 0}
    acquired = [0] * PORT_INPUTS
    log = []
    selection = 0
    selected_at = 0
    spare = {}
    spare_select = 0
    spare_reads = 0

elif request.IsWrite:
    offset = request.Offset
    value = request.Value
    if _window(offset, CHANNEL_BASE) is not None:
        wired[_window(offset, CHANNEL_BASE)] = value
    elif _window(offset, INJECT_BASE) is not None:
        injected[_window(offset, INJECT_BASE)] = value
    elif _window(offset, COUNT_BASE) is not None:
        conversions[_window(offset, COUNT_BASE)] = value
    elif _window(offset, ACQUIRE_BASE) is not None:
        acquired[_window(offset, ACQUIRE_BASE)] = value
    elif offset == LOG_COUNT:
        del log[:]
    elif offset == LOG_SELECT:
        selection = int(value)
    elif offset == SPARE_SELECT:
        spare_select = int(value)
    elif offset == SPARE_VALUE:
        spare[spare_select] = value
    elif offset == SPARE_READS:
        spare_reads = value
    elif offset == FAULT:
        fault = value
        calibrated = 0
        held = registers.get(CR, 0) & ~(CR_ADCAL | CR_ADEN | CR_ADDIS | CR_ADSTART)
        registers[CR] = held | (CR_ADEN if fault & FAULT_REFUSE_DISABLE else 0)
    elif offset in observed:
        observed[offset] = value
    elif offset == ISR:
        # The status flags are cleared by writing a one to them.
        registers[ISR] = registers.get(ISR, 0) & ~value
    elif offset == CR:
        held = registers.get(CR, 0)
        control = (value & ~CR_SET_ONLY) | ((held | value) & CR_SET_ONLY)
        status = registers.get(ISR, 0)
        if value & CR_DEEPPWD:
            calibrated = 0
        if value & CR_ADCAL:
            control = _calibrate(control, value)
        if value & CR_ADEN:
            status = status | ISR_ADRDY
        if value & CR_ADDIS and not fault & FAULT_REFUSE_DISABLE:
            control = control & ~(CR_ADEN | CR_ADDIS)
        if value & CR_ADSTP:
            control = control & ~(CR_ADSTART | CR_ADSTP)
        if value & CR_ADSTART:
            observed[START_REQUESTS] = observed[START_REQUESTS] + 1
            if calibrated != CALIBRATED_BOTH:
                observed[EARLY_STARTS] = observed[EARLY_STARTS] + 1
            withheld = fault & FAULT_WITHHOLD_CONVERSION
            # A converter that is not enabled converts nothing.
            if control & CR_ADEN:
                index = _selected_input()
                _log_start(control, index)
                if index is not None:
                    conversions[index] = conversions[index] + 1
                elif _selected_channel() in spare:
                    spare_reads = spare_reads + 1
                if not withheld:
                    status = status | ISR_EOC | ISR_EOS
            if not (withheld and control & CR_ADEN):
                control = control & ~CR_ADSTART
        registers[CR] = control
        registers[ISR] = status
    else:
        registers[offset] = value
        if offset == SQR1:
            selected_at = _now_us()

elif request.IsRead:
    offset = request.Offset
    if _window(offset, CHANNEL_BASE) is not None:
        request.Value = wired[_window(offset, CHANNEL_BASE)] or 0
    elif _window(offset, INJECT_BASE) is not None:
        request.Value = injected[_window(offset, INJECT_BASE)]
    elif _window(offset, COUNT_BASE) is not None:
        request.Value = conversions[_window(offset, COUNT_BASE)]
    elif _window(offset, ACQUIRE_BASE) is not None:
        request.Value = acquired[_window(offset, ACQUIRE_BASE)]
    elif offset == LOG_COUNT:
        request.Value = len(log)
    elif offset == LOG_SELECT:
        request.Value = selection
    elif offset == LOG_DATA:
        request.Value = _logged(selection)
    elif offset == SPARE_SELECT:
        request.Value = spare_select
    elif offset == SPARE_VALUE:
        request.Value = spare.get(spare_select, 0)
    elif offset == SPARE_READS:
        request.Value = spare_reads
    elif offset == FAULT:
        request.Value = fault
    elif offset == CALIBRATED:
        request.Value = calibrated
    elif offset in observed:
        request.Value = observed[offset]
    elif offset == DR:
        # An input the seam wires nothing to reads as nothing rather than as
        # another input's figure, or as what an unsensed one is held at.
        registers[ISR] = registers.get(ISR, 0) & ~ISR_EOC
        index = _selected_input()
        bridge = _plant_bridge()
        if bridge is not None:
            bridge.on_converter_read()
        if index is None:
            request.Value = spare.get(_selected_channel(), 0)
        elif bridge is not None:
            request.Value = bridge.injected_counts.get(index, 0)
        else:
            request.Value = injected[index]
    else:
        request.Value = registers.get(offset, 0)
