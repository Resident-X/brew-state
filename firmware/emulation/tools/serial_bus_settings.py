#!/usr/bin/env python3
"""Judge how the target artefact leaves the serial port the temperature
converters and the mains measurement chip share, from what it applied under
emulation.

The routed main board's signal study asks that the port's clock and data outputs
be left at the Low speed setting and that the port run at 4 MHz or lower.
`setting_findings` judges the edge by the selected part's published maximum rise
and fall time for the output speed setting each pin was left at, and the clock as
the port's kernel clock over its prescaler. `port_findings` judges the port's mode
and its chip selects, and what the hardware seam answered after a setup that
failed. Neither reads the implementation's source for a setting, so how the setup
is written there is free to change while what is applied still holds.

The figures are the maker's maxima, and every speed setting but Low is published
under the threshold below, so only Low passes. The sheet states no minimum edge
time; the study takes the Low setting's fast edge from the maker's IBIS model.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(FIRMWARE, "tools"))

import check_converter_settings  # noqa: E402

#: The datasheet the edge figures are read from, and the tables they are in.
DATASHEET = "STM32H742xI/G STM32H743xI/G datasheet DS12110 Rev 11 (January 2026)"
TABLES = ("Table 53 (silicon revision Y, page 141)", "Table 150 (silicon revision V, page 245)")
TABLE_TITLE = "Output timing characteristics (HSLV OFF)"

#: The maximum output rise and fall time the datasheet states for each output
#: speed setting, at 2.7 V to 3.6 V with the high-speed-at-low-voltage option
#: off, at the lightest load row of the table, 10 pF: the smallest figure the
#: sheet states for the setting. The two tables' rows for these settings agree.
#: Keyed by the value of the pin's two bits in the port's output speed register.
EDGE_FIGURES = {
    0: {"setting": "Low", "max_edge_ns": 10.0,
        "row": "speed 00, tr/tf (output high to low level fall time and output low to high "
               "level rise time), C=10 pF, 2.7 V<=VDD<=3.6 V, Max"},
    1: {"setting": "Medium", "max_edge_ns": 2.8,
        "row": "speed 01, tr/tf (output high to low level fall time and output low to high "
               "level rise time), C=10 pF, 2.7 V<=VDD<=3.6 V, Max"},
    2: {"setting": "High", "max_edge_ns": 1.8,
        "row": "speed 10, tr/tf (output high to low level fall time and output low to high "
               "level rise time), C=10 pF, 2.7 V<=VDD<=3.6 V, Max (compensation cell on)"},
    3: {"setting": "Very high", "max_edge_ns": 1.5,
        "row": "speed 11, tr/tf (output high to low level fall time and output low to high "
               "level rise time), C=10 pF, 2.7 V<=VDD<=3.6 V, Max (compensation cell on)"},
}

#: The published edge that every speed setting but Low is under, and the highest
#: clock the signal study admits.
SLOWEST_EDGE_LIMIT_NS = 5.0
CLOCK_LIMIT_HZ = 4000000

#: The port's pins, as port letter and pin number. The clock and data output are
#: judged; the data input is an input on a master, so its speed drives no edge.
JUDGED_PINS = {"SCK": ("C", 10), "MOSI": ("C", 12)}
UNJUDGED_PINS = {"MISO": ("C", 11)}

#: The chip selects, by the board's net names.
CHIP_SELECTS = {"PT1_CS": ("D", 0), "PT2_CS": ("D", 1), "AMC_CS": ("A", 15)}

# The register fields read, each as the part's reference manual (RM0433) lays it
# out.
RCC_CR_HSIDIV_SHIFT = 3
RCC_CR_HSIDIV_MASK = 0x3
RCC_CR_HSIRDY = 1 << 2
RCC_CR_CSIRDY = 1 << 8
RCC_CR_HSERDY = 1 << 17
CKPERSEL_SHIFT = 28
CKPERSEL_MASK = 0x3
SPI123SEL_SHIFT = 12
SPI123SEL_MASK = 0x7
CCCSR_HSLV = 1 << 16
CFG1_MBR_SHIFT = 28
CFG1_MBR_MASK = 0x7
CFG1_DSIZE_MASK = 0x1F
CFG2_CPHA = 1 << 24
CFG2_CPOL = 1 << 25
CFG2_MASTER = 1 << 22
CR1_SPE = 1 << 0
SR_MODF = 1 << 9
MODER_OUTPUT = 1

#: The port's kernel clock selection: the three phase-locked loop outputs, the
#: external audio clock input, and the peripheral clock.
SPI123SEL_PLL = {0: "PLL1 Q", 1: "PLL2 P", 2: "PLL3 P"}
SPI123SEL_I2S_CKIN = 3
SPI123SEL_PER_CK = 4

#: The peripheral clock's sources, as its selection field names them.
HSI_HZ = 64000000
CSI_HZ = 4000000
CKPERSEL_HSI, CKPERSEL_CSI, CKPERSEL_HSE = 0, 1, 2

#: A data size field's value for an 8-bit frame.
EIGHT_BIT_FRAME = 7

#: What the seam's reads answer when it is not ready, and when it is.
READING_FAILED, READING_VALID = 1, 2


def declared_crystal_hz(build_path=check_converter_settings.BUILD):
    """The crystal frequency the target build declares, or None when it does not
    declare exactly one."""
    declared = check_converter_settings.build_crystal_hz(build_path)
    return declared[0] if len(declared) == 1 else None


def _field(value, shift, mask):
    return (value >> shift) & mask


def _speed(registers, pin):
    port, number = pin
    return _field(registers["GPIO%s.OSPEEDR" % port], 2 * number, 0x3)


def edge_findings(observation):
    """Every judged pin whose published edge is faster than the limit, and the
    high-speed-at-low-voltage option left on."""
    registers = observation["registers"]
    found = []
    for name, pin in sorted(JUDGED_PINS.items()):
        speed = _speed(registers, pin)
        figure = EDGE_FIGURES[speed]
        if figure["max_edge_ns"] < SLOWEST_EDGE_LIMIT_NS:
            found.append(
                "edge: %s (P%s%d) is at the %s speed setting, whose published edge is %g ns at "
                "most (%s, %s), faster than %g ns"
                % (name, pin[0], pin[1], figure["setting"], figure["max_edge_ns"],
                   DATASHEET, figure["row"], SLOWEST_EDGE_LIMIT_NS))
    if registers["SYSCFG.CCCSR"] & CCCSR_HSLV:
        found.append("edge: the high-speed-at-low-voltage option is on, and the published "
                     "figures graded here are for it off")
    return found


def kernel_clock_hz(registers, crystal_hz):
    """(the port's kernel clock in hertz, None) or (None, why it cannot be told)."""
    selection = _field(registers["RCC.D2CCIP1R"], SPI123SEL_SHIFT, SPI123SEL_MASK)
    if selection in SPI123SEL_PLL:
        return None, ("the port's kernel clock is left on a phase-locked loop (%s)"
                      % SPI123SEL_PLL[selection])
    if selection == SPI123SEL_I2S_CKIN:
        return None, "the port's kernel clock is the external audio clock input, whose " \
                     "frequency nothing declares"
    if selection != SPI123SEL_PER_CK:
        return None, "the port's kernel clock selection %d is reserved" % selection
    control = registers["RCC.CR"]
    source = _field(registers["RCC.D1CCIPR"], CKPERSEL_SHIFT, CKPERSEL_MASK)
    if source == CKPERSEL_HSI:
        name, ready = "the internal oscillator", RCC_CR_HSIRDY
        hertz = HSI_HZ >> _field(control, RCC_CR_HSIDIV_SHIFT, RCC_CR_HSIDIV_MASK)
    elif source == CKPERSEL_CSI:
        name, ready, hertz = "the low-power internal oscillator", RCC_CR_CSIRDY, CSI_HZ
    elif source == CKPERSEL_HSE:
        if crystal_hz is None:
            return None, "the target build declares no single crystal frequency"
        name, ready, hertz = "the crystal", RCC_CR_HSERDY, crystal_hz
    else:
        return None, "the peripheral clock selection %d is reserved" % source
    if not control & ready:
        return None, "the peripheral clock is %s, which is not running" % name
    return hertz, None


def clock_hz(registers, crystal_hz):
    """(the port's clock in hertz, None) or (None, why it cannot be told)."""
    kernel, problem = kernel_clock_hz(registers, crystal_hz)
    if problem:
        return None, problem
    division = 2 << _field(registers["SPI3.CFG1"], CFG1_MBR_SHIFT, CFG1_MBR_MASK)
    return kernel / division, None


def clock_findings(observation, crystal_hz):
    hertz, problem = clock_hz(observation["registers"], crystal_hz)
    if problem:
        return ["clock: %s" % problem]
    if hertz > CLOCK_LIMIT_HZ:
        return ["clock: the port runs at %g Hz, above %d Hz" % (hertz, CLOCK_LIMIT_HZ)]
    return []


def setting_findings(observation, crystal_hz):
    """Every way the port's edges and clock break the signal study's limits."""
    return edge_findings(observation) + clock_findings(observation, crystal_hz)


def _select_findings(moder, odr, at):
    found = []
    for name, pin in sorted(CHIP_SELECTS.items()):
        port, number = pin
        if _field(moder[port], 2 * number, 0x3) != MODER_OUTPUT:
            found.append("select: %s (P%s%d) is not an output %s" % (name, port, number, at))
        elif not (odr[port] >> number) & 1:
            found.append("select: %s (P%s%d) is driven low %s" % (name, port, number, at))
    return found


def port_findings(observation):
    """Every way the port, once start-up completes, is not a mode 1 master with
    8-bit frames and its chip selects deselected from before it was enabled."""
    registers = observation["registers"]
    found = []
    if not registers["SPI3.CR1"] & CR1_SPE:
        found.append("port: the port is disabled")
    if registers["SPI3.SR"] & SR_MODF:
        found.append("port: the port reports a mode fault")
    configuration = registers["SPI3.CFG2"]
    if not configuration & CFG2_MASTER:
        found.append("port: the port is a slave")
    if configuration & CFG2_CPOL or not configuration & CFG2_CPHA:
        found.append("port: the port is in SPI mode %d, not mode 1"
                     % (2 * bool(configuration & CFG2_CPOL) + bool(configuration & CFG2_CPHA)))
    size = registers["SPI3.CFG1"] & CFG1_DSIZE_MASK
    if size != EIGHT_BIT_FRAME:
        found.append("port: the port's frames are %d bits, not 8" % (size + 1))
    if observation["enables"] < 1:
        found.append("port: the port was never enabled")
    else:
        at_enable = observation["at_enable"]
        found += _select_findings(
            {"A": at_enable["GPIOA.MODER"], "D": at_enable["GPIOD.MODER"]},
            {"A": at_enable["GPIOA.ODR"], "D": at_enable["GPIOD.ODR"]},
            "when the port was enabled")
    found += _select_findings(
        {"A": registers["GPIOA.MODER"], "D": registers["GPIOD.MODER"]},
        {"A": registers["GPIOA.ODR"], "D": registers["GPIOD.ODR"]},
        "once start-up completes")
    return found


def failed_setup_findings(case, outcome):
    """Every way the seam stood ready after a start-up in which a step of the
    port's setup failed: start-up reporting success, an output command taken, or a
    sensor read answered as valid."""
    found = []
    if outcome["init"]:
        found.append("not-ready: start-up reported success with %s" % case)
    if outcome["output_accepted"]:
        found.append("not-ready: an output command was taken after %s" % case)
    if outcome["sensor_status"] != READING_FAILED:
        found.append("not-ready: a sensor read was answered with status %d after %s"
                     % (outcome["sensor_status"], case))
    return found


def report(observation, crystal_hz):
    """(the text of the verdict, the exit status): 0 when nothing is found."""
    found = setting_findings(observation, crystal_hz) + port_findings(observation)
    for case, outcome in sorted(observation.get("failed_setups", {}).items()):
        found += failed_setup_findings(case, outcome)
    if not found:
        return "serial port: no finding", 0
    return "\n".join(["serial port: %d findings" % len(found)] + found), 1
