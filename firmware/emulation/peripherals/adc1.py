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
# It answers what the vendor driver waits on and no more: a calibration request
# clears itself, enabling sets the ready flag, disabling takes the converter off
# again, starting sets the end-of-conversion flags and clears the start bit, and
# reading the data register clears the end-of-conversion flag. A conversion
# completes at once: this model says nothing about how long one takes, only which
# input it read. The data register is the part's 16-bit result in a 32-bit
# register, and the model hands back whatever figure its input holds without
# masking it, which is what lets a sample no 16-bit conversion could produce be
# driven in.
#
# Three windows here are not the part's: they sit above the last register ADC1
# declares. They are addressed only from the host side of the emulator and never
# by the firmware, which is what keeps them from being a peripheral the firmware
# could accidentally depend on:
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
# The last of them is also how a channel is driven into reporting a failed
# reading rather than an absent or a trustworthy one: a figure written there
# above the converter's own full scale is a sample that came back unusable, and
# the seam answers it as a failure. Nothing else this model can do produces that
# status -- a conversion left never completing would be the part's other way of
# failing, but the seam waits for one against a clock this firmware never
# advances under emulation, so a model that withheld completion would hang the
# run instead of being reported by it.
#
# A converter input's figure is drawn from the plant bridge instead of the
# injected window -- see plant_bridge.py -- when the closed-loop runner has
# configured one. It is opt-in on the same terms tim3.py's own bridge call is: the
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
CR_DEEPPWD = 1 << 29
CR_ADCAL = 1 << 31

# The bits software can only set: writing a zero to one of them changes nothing,
# and the part clears it.
CR_SET_ONLY = (CR_ADEN | CR_ADDIS | CR_ADSTART | CR_JADSTART | CR_ADSTP
               | CR_JADSTP | CR_ADCAL)

CR_RESET = CR_DEEPPWD

SQR1_SQ1_SHIFT = 6
SQR1_SQ1_MASK = 0x1F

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


def _selected_input():
    """The input the first conversion of the regular sequence reads, or None
    for a converter channel no input is wired to. The sequence this firmware
    configures is one conversion long.
    """
    number = (registers.get(SQR1, 0) >> SQR1_SQ1_SHIFT) & SQR1_SQ1_MASK
    for index in range(PORT_INPUTS):
        if wired[index] == number:
            return index
    return None


if request.IsInit:
    registers = {CR: CR_RESET}
    wired = [None] * PORT_INPUTS
    injected = [0] * PORT_INPUTS
    conversions = [0] * PORT_INPUTS

elif request.IsWrite:
    offset = request.Offset
    value = request.Value
    if _window(offset, CHANNEL_BASE) is not None:
        wired[_window(offset, CHANNEL_BASE)] = value
    elif _window(offset, INJECT_BASE) is not None:
        injected[_window(offset, INJECT_BASE)] = value
    elif _window(offset, COUNT_BASE) is not None:
        conversions[_window(offset, COUNT_BASE)] = value
    elif offset == ISR:
        # The status flags are cleared by writing a one to them.
        registers[ISR] = registers.get(ISR, 0) & ~value
    elif offset == CR:
        held = registers.get(CR, 0)
        control = (value & ~CR_SET_ONLY) | ((held | value) & CR_SET_ONLY)
        status = registers.get(ISR, 0)
        if value & CR_ADCAL:
            control = control & ~CR_ADCAL
        if value & CR_ADEN:
            status = status | ISR_ADRDY
        if value & CR_ADDIS:
            control = control & ~(CR_ADEN | CR_ADDIS)
        if value & CR_ADSTP:
            control = control & ~(CR_ADSTART | CR_ADSTP)
        if value & CR_ADSTART:
            # A converter that is not enabled converts nothing.
            if control & CR_ADEN:
                status = status | ISR_EOC | ISR_EOS
                index = _selected_input()
                if index is not None:
                    conversions[index] = conversions[index] + 1
            control = control & ~CR_ADSTART
        registers[CR] = control
        registers[ISR] = status
    else:
        registers[offset] = value

elif request.IsRead:
    offset = request.Offset
    if _window(offset, CHANNEL_BASE) is not None:
        request.Value = wired[_window(offset, CHANNEL_BASE)] or 0
    elif _window(offset, INJECT_BASE) is not None:
        request.Value = injected[_window(offset, INJECT_BASE)]
    elif _window(offset, COUNT_BASE) is not None:
        request.Value = conversions[_window(offset, COUNT_BASE)]
    elif offset == DR:
        # An input the seam wires nothing to reads as nothing rather than as
        # another input's figure.
        registers[ISR] = registers.get(ISR, 0) & ~ISR_EOC
        index = _selected_input()
        bridge = _plant_bridge()
        if index is None:
            request.Value = 0
        elif bridge is not None:
            request.Value = bridge.injected_counts.get(index, 0)
        else:
            request.Value = injected[index]
    else:
        request.Value = registers.get(offset, 0)
