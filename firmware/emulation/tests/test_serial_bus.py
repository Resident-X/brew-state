"""How the target artefact leaves the serial port the temperature converters and
the mains measurement chip share, under emulation.

The artefact is run once for the whole suite (serial_bus_check.py drives it):
brought up as it ships, then once for each fault of the port's setup the port
model can inject, each followed by a good start-up. Every assertion reads what
that run's models held. The comparator in serial_bus_settings.py is shown to fail
by giving it the run's own observation altered for each kind of departure, as the
converter check is shown to fail on altered records.
"""

import copy
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import register_map  # noqa: E402
import run_serial_bus_check as runner  # noqa: E402
import serial_bus_settings as settings  # noqa: E402

sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "tools")))

import generate_component_docs as generator  # noqa: E402
import round_gate  # noqa: E402

FINDINGS = {}

#: The vendor's converter bring-up reads the second converter's control register,
#: which nothing is mapped to.
SECOND_CONVERTER_CONTROL = "40022108"

#: Where the firmware states the clock it sets the port to, which the component
#: documents pin.
REPOSITORY = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SEAM = "firmware/src/hw/stm32/hw_stm32.c"
SEAM_SOURCE = os.path.join(REPOSITORY, *SEAM.split("/"))
CONTROL_HEADER = os.path.join(REPOSITORY, "firmware", "src", "control", "control.h")

#: The documents that state the serial port clock the exchange time is worked
#: from, and the template the component specification is generated from.
SPECIFICATION = "docs/sunbeam-em7000/component-specification.md"
SPECIFICATION_TEMPLATE = "docs/sunbeam-em7000/templates/component-specification.md.tmpl"
DIVISION = "docs/sunbeam-em7000/controller-board-division.md"
IO_LIST = "docs/sunbeam-em7000/controller-io-bom.csv"

#: The marker that pins the component specification's clock to the firmware's.
CLOCK_PIN = re.compile(
    r"\{\{(pin\|[^|{}]+\|fw\|%s\|SERIAL_BUS_CLOCK_MHZ\|number)\}\}" % re.escape(SEAM))

#: A converter exchange: an address byte and two data bytes.
EXCHANGE_BITS = 24


def read_repository(path):
    with open(os.path.join(REPOSITORY, *path.split("/")), encoding="utf-8") as handle:
        return handle.read()


def firmware_constant(path, name):
    with open(path, encoding="utf-8") as handle:
        stated = re.findall(r"^#define %s (\d+)u$" % name, handle.read(), re.MULTILINE)
    if len(stated) != 1:
        raise AssertionError("%s is not defined once in %s" % (name, path))
    return int(stated[0])


def serial_bus_statement(path, text):
    """The one statement of a document about the serial port's exchange time."""
    if path == SPECIFICATION:
        found = re.findall(r"The SPI bus is shared[^\n]*?of the step per converter\.", text)
    elif path == DIVISION:
        found = [line for line in text.splitlines()
                 if line.startswith("| 11 |") and "SPI3 on PC10" in line]
    else:
        found = [line for line in text.splitlines() if line.startswith("T-B0,")]
    if len(found) != 1:
        raise AssertionError("%s has %d serial port statements, not one" % (path, len(found)))
    return found[0]


def document_findings(texts, clock_mhz, step_ms):
    """Every document whose serial port statement does not state the clock and the
    exchange time worked from it, or still states the assumed 1 MHz clock."""
    time_us = EXCHANGE_BITS / clock_mhz
    share = "%g %%" % (time_us / (step_ms * 1000.0) * 100)
    wanted = {
        SPECIFICATION: ("at the clock of %g MHz the firmware sets" % clock_mhz,
                        "takes %g µs" % time_us, share),
        DIVISION: ("at the %g MHz the firmware sets takes **%g µs, %s of the %d ms step each**"
                   % (clock_mhz, time_us, share, step_ms),),
        IO_LIST: ("run by the firmware at %g MHz" % clock_mhz,
                  "%g µs per three-byte exchange" % time_us),
    }
    found = []
    for path, phrases in sorted(wanted.items()):
        statement = serial_bus_statement(path, texts[path])
        if re.search(r"(?<![\d.])1 MHz", statement):
            found.append("%s still states the assumed 1 MHz clock" % path)
        for phrase in phrases:
            if phrase not in statement:
                found.append("%s does not state %r" % (path, phrase))
    return found


class _SeededSources(generator.Sources):
    """The document generator's sources with some files' text replaced."""

    def __init__(self, replaced):
        super().__init__(REPOSITORY, generator.Machine())
        self.replaced = replaced

    def content(self, path):
        if path in self.replaced:
            self.consult(path)
            return self.replaced[path].encode("utf-8")
        return super().content(path)


def setUpModule():
    FINDINGS.update(runner.run())


def shipped():
    return copy.deepcopy(FINDINGS["observation"])


def crystal():
    return FINDINGS["crystal_hz"]


def with_register(observation, name, clear, set_bits):
    observation["registers"][name] = (observation["registers"][name] & ~clear) | set_bits
    return observation


def speed_bits(pin, speed):
    return 0x3 << (2 * pin[1]), speed << (2 * pin[1])


class TheShippedConfigurationPasses(unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_port_as_the_artefact_leaves_it_has_no_finding(self):
        self.assertEqual([], settings.setting_findings(shipped(), crystal()))
        self.assertEqual(("serial port: no finding", 0), settings.report(shipped(), crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_clock_and_data_outputs_are_at_the_low_setting_and_the_clock_is_2_mhz(self):
        registers = shipped()["registers"]
        for name, pin in settings.JUDGED_PINS.items():
            with self.subTest(pin=name):
                self.assertEqual(0, (registers["GPIOC.OSPEEDR"] >> (2 * pin[1])) & 0x3)
        self.assertEqual(0, registers["SYSCFG.CCCSR"] & settings.CCCSR_HSLV)
        self.assertEqual(8000000, crystal())
        self.assertEqual((8000000, None), settings.kernel_clock_hz(registers, crystal()))
        self.assertEqual((2000000, None), settings.clock_hz(registers, crystal()))


class TheCheckFailsAFastEdge(unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_faster_speed_setting_on_the_clock_or_data_output_fails(self):
        for name, pin in settings.JUDGED_PINS.items():
            for speed in (1, 2, 3):
                with self.subTest(pin=name, speed=speed):
                    seeded = with_register(shipped(), "GPIOC.OSPEEDR", *speed_bits(pin, speed))
                    found = settings.setting_findings(seeded, crystal())
                    self.assertEqual(1, len(found))
                    self.assertTrue(found[0].startswith("edge: %s (PC%d)" % (name, pin[1])))
                    self.assertIn(settings.EDGE_FIGURES[speed]["setting"], found[0])
                    text, status = settings.report(seeded, crystal())
                    self.assertEqual(1, status)
                    self.assertIn(found[0], text.splitlines())

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_faster_setting_on_the_data_input_is_not_judged(self):
        seeded = with_register(shipped(), "GPIOC.OSPEEDR",
                               *speed_bits(settings.UNJUDGED_PINS["MISO"], 3))
        self.assertEqual([], settings.setting_findings(seeded, crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_high_speed_at_low_voltage_option_on_fails(self):
        seeded = with_register(shipped(), "SYSCFG.CCCSR", 0, settings.CCCSR_HSLV)
        found = settings.setting_findings(seeded, crystal())
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].startswith("edge: the high-speed-at-low-voltage option is on"))
        self.assertEqual(1, settings.report(seeded, crystal())[1])


class TheCheckFailsAFastClock(unittest.TestCase):
    MBR = settings.CFG1_MBR_MASK << settings.CFG1_MBR_SHIFT

    def prescaler(self, observation, division_exponent):
        return with_register(observation, "SPI3.CFG1", self.MBR,
                             (division_exponent - 1) << settings.CFG1_MBR_SHIFT)

    def peripheral_clock(self, observation, source):
        mask = settings.CKPERSEL_MASK << settings.CKPERSEL_SHIFT
        return with_register(observation, "RCC.D1CCIPR", mask, source << settings.CKPERSEL_SHIFT)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_prescaler_giving_more_than_4_mhz_fails(self):
        # Divided by 2 from a 10 MHz crystal, and by 4 from the internal oscillator.
        seeded = self.prescaler(shipped(), 1)
        found = settings.setting_findings(seeded, 10000000)
        self.assertEqual(["clock: the port runs at 5e+06 Hz, above 4000000 Hz"], found)
        self.assertEqual(1, settings.report(seeded, 10000000)[1])
        seeded = self.peripheral_clock(shipped(), settings.CKPERSEL_HSI)
        self.assertEqual(["clock: the port runs at 1.6e+07 Hz, above 4000000 Hz"],
                         settings.setting_findings(seeded, crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_clock_of_exactly_4_mhz_and_one_well_below_pass(self):
        self.assertEqual([], settings.setting_findings(self.prescaler(shipped(), 1), crystal()))
        seeded = self.prescaler(self.peripheral_clock(shipped(), settings.CKPERSEL_HSI), 5)
        self.assertEqual((2000000, None), settings.clock_hz(seeded["registers"], crystal()))
        self.assertEqual([], settings.setting_findings(seeded, crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_the_kernel_clock_left_on_a_phase_locked_loop_fails(self):
        mask = settings.SPI123SEL_MASK << settings.SPI123SEL_SHIFT
        for selection, name in settings.SPI123SEL_PLL.items():
            with self.subTest(selection=name):
                seeded = with_register(shipped(), "RCC.D2CCIP1R", mask,
                                       selection << settings.SPI123SEL_SHIFT)
                found = settings.setting_findings(seeded, crystal())
                self.assertEqual(["clock: the port's kernel clock is left on a phase-locked loop "
                                  "(%s)" % name], found)
                self.assertEqual(1, settings.report(seeded, crystal())[1])

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_kernel_clock_whose_frequency_cannot_be_told_fails(self):
        cases = {
            "the audio clock input": with_register(
                shipped(), "RCC.D2CCIP1R", settings.SPI123SEL_MASK << settings.SPI123SEL_SHIFT,
                settings.SPI123SEL_I2S_CKIN << settings.SPI123SEL_SHIFT),
            "the crystal not running": with_register(
                shipped(), "RCC.CR", settings.RCC_CR_HSERDY, 0),
            "a reserved peripheral clock source": self.peripheral_clock(shipped(), 3),
        }
        for name, seeded in cases.items():
            with self.subTest(seeded=name):
                found = settings.setting_findings(seeded, crystal())
                self.assertEqual(1, len(found))
                self.assertTrue(found[0].startswith("clock: "))
        found = settings.setting_findings(shipped(), None)
        self.assertEqual(["clock: the target build declares no single crystal frequency"], found)


class ThePortIsAModeOneMasterWithItsSelectsDeselected(unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_once_start_up_completes_the_port_is_an_enabled_mode_1_master_with_8_bit_frames(self):
        observation = shipped()
        registers = observation["registers"]
        self.assertEqual(1, FINDINGS["runs"]["first"]["init"])
        self.assertTrue(registers["SPI3.CR1"] & settings.CR1_SPE)
        self.assertTrue(registers["SPI3.CFG2"] & settings.CFG2_MASTER)
        self.assertFalse(registers["SPI3.CFG2"] & settings.CFG2_CPOL)
        self.assertTrue(registers["SPI3.CFG2"] & settings.CFG2_CPHA)
        self.assertEqual(settings.EIGHT_BIT_FRAME, registers["SPI3.CFG1"] & settings.CFG1_DSIZE_MASK)
        self.assertFalse(registers["SPI3.SR"] & settings.SR_MODF)
        self.assertEqual(1, observation["enables"])
        self.assertEqual([], settings.port_findings(observation))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_each_chip_select_is_a_high_output_from_before_the_port_is_enabled(self):
        observation = shipped()
        at_enable = observation["at_enable"]
        for name, (port, number) in settings.CHIP_SELECTS.items():
            with self.subTest(select=name):
                self.assertEqual(settings.MODER_OUTPUT,
                                 (at_enable["GPIO%s.MODER" % port] >> (2 * number)) & 0x3)
                self.assertEqual(1, (at_enable["GPIO%s.ODR" % port] >> number) & 1)
                self.assertEqual(1, (observation["registers"]["GPIO%s.ODR" % port] >> number) & 1)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_a_port_left_disabled_slave_in_another_mode_or_frame_size_fails(self):
        cases = {
            "disabled": ("SPI3.CR1", settings.CR1_SPE, 0, "port: the port is disabled"),
            "slave": ("SPI3.CFG2", settings.CFG2_MASTER, 0, "port: the port is a slave"),
            "mode 0": ("SPI3.CFG2", settings.CFG2_CPHA, 0,
                       "port: the port is in SPI mode 0, not mode 1"),
            "mode 3": ("SPI3.CFG2", 0, settings.CFG2_CPOL,
                       "port: the port is in SPI mode 3, not mode 1"),
            "mode 2": ("SPI3.CFG2", settings.CFG2_CPHA, settings.CFG2_CPOL,
                       "port: the port is in SPI mode 2, not mode 1"),
            "16-bit frames": ("SPI3.CFG1", settings.CFG1_DSIZE_MASK, 15,
                              "port: the port's frames are 16 bits, not 8"),
            "a mode fault": ("SPI3.SR", 0, settings.SR_MODF, "port: the port reports a mode fault"),
        }
        for name, (register, clear, set_bits, expected) in cases.items():
            with self.subTest(seeded=name):
                seeded = with_register(shipped(), register, clear, set_bits)
                self.assertEqual([expected], settings.port_findings(seeded))
                self.assertEqual(1, settings.report(seeded, crystal())[1])

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_a_chip_select_low_or_not_an_output_when_the_port_is_enabled_fails(self):
        for name, (port, number) in settings.CHIP_SELECTS.items():
            with self.subTest(select=name, seeded="low"):
                seeded = shipped()
                seeded["at_enable"]["GPIO%s.ODR" % port] &= ~(1 << number)
                self.assertEqual(["select: %s (P%s%d) is driven low when the port was enabled"
                                  % (name, port, number)], settings.port_findings(seeded))
            with self.subTest(select=name, seeded="not an output"):
                seeded = shipped()
                seeded["at_enable"]["GPIO%s.MODER" % port] |= 0x3 << (2 * number)
                self.assertEqual(["select: %s (P%s%d) is not an output when the port was enabled"
                                  % (name, port, number)], settings.port_findings(seeded))
            with self.subTest(select=name, seeded="low afterwards"):
                seeded = with_register(shipped(), "GPIO%s.ODR" % port, 1 << number, 0)
                self.assertEqual(["select: %s (P%s%d) is driven low once start-up completes"
                                  % (name, port, number)], settings.port_findings(seeded))
        seeded = shipped()
        seeded["enables"] = 0
        self.assertEqual(["port: the port was never enabled"], settings.port_findings(seeded))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_the_ports_setup_touches_only_registers_the_part_declares(self):
        self.assertIn("spi3", FINDINGS["accesses"])
        self.assertEqual([], FINDINGS["undeclared_accesses"])
        self.assertEqual([], FINDINGS["unanswered_writes"])
        self.assertEqual([SECOND_CONVERTER_CONTROL], FINDINGS["unanswered_reads"])


class AFailedSetupLeavesTheSeamNotReady(unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_a_failed_step_of_the_ports_setup_leaves_the_seam_not_ready(self):
        runs = FINDINGS["runs"]
        self.assertEqual({"output_accepted": 1, "sensor_status": settings.READING_VALID},
                         runs["first"]["ready"])
        for case in runner.PORT_FAULTS:
            with self.subTest(fault=case):
                self.assertEqual(0, runs[case]["init"])
                self.assertEqual({"output_accepted": 0, "sensor_status": settings.READING_FAILED},
                                 runs[case]["ready"])
                self.assertEqual([], settings.failed_setup_findings(
                    case, shipped()["failed_setups"][case]))
                # Until a start-up in which every step succeeds.
                recovered = runs[case + "/recovered"]
                self.assertEqual(1, recovered["init"])
                self.assertEqual({"output_accepted": 1, "sensor_status": settings.READING_VALID},
                                 recovered["ready"])
                self.assertEqual([], settings.port_findings(runner.observation(recovered)))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_each_injected_fault_is_one_the_port_model_really_raised(self):
        runs = FINDINGS["runs"]
        mode_fault = runs["mode-fault"]["registers"]
        self.assertTrue(mode_fault["SPI3.SR"] & settings.SR_MODF)
        self.assertFalse(mode_fault["SPI3.CR1"] & settings.CR1_SPE)
        self.assertEqual(0, runs["mode-fault"]["port"]["enables"])
        not_held = runs["configuration-not-held"]["registers"]
        self.assertFalse(not_held["SPI3.CFG2"] & settings.CFG2_MASTER)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_the_seam_standing_ready_after_a_failed_step_fails(self):
        good = {"init": 0, "output_accepted": 0, "sensor_status": settings.READING_FAILED}
        cases = {
            "start-up reported success": (dict(good, init=1), "not-ready: start-up reported success"),
            "an output command taken": (dict(good, output_accepted=1),
                                        "not-ready: an output command was taken"),
            "a valid read": (dict(good, sensor_status=settings.READING_VALID),
                             "not-ready: a sensor read was answered with status 2"),
        }
        for name, (outcome, expected) in cases.items():
            with self.subTest(seeded=name):
                found = settings.failed_setup_findings("mode-fault", outcome)
                self.assertEqual(1, len(found))
                self.assertTrue(found[0].startswith(expected))
                seeded = shipped()
                seeded["failed_setups"]["mode-fault"] = outcome
                self.assertEqual(1, settings.report(seeded, crystal())[1])


class TheDocumentsStateTheClockTheFirmwareSets(unittest.TestCase):
    def texts(self):
        return {path: read_repository(path) for path in (SPECIFICATION, DIVISION, IO_LIST)}

    def step_ms(self):
        return firmware_constant(CONTROL_HEADER, "CONTROL_STEP_INTERVAL_MS")

    def pin_marker(self):
        found = CLOCK_PIN.findall(read_repository(SPECIFICATION_TEMPLATE))
        self.assertEqual(1, len(found), "the specification does not pin its clock once")
        return found[0]

    def pin(self, replaced):
        renderer = generator.Renderer(_SeededSources(replaced), SPECIFICATION, None)
        return renderer.substitute(self.pin_marker())

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_the_clock_constant_the_documents_pin_is_the_clock_the_artefact_applies(self):
        stated = firmware_constant(SEAM_SOURCE, "SERIAL_BUS_CLOCK_MHZ")
        self.assertEqual((stated * 1000000, None),
                         settings.clock_hz(shipped()["registers"], crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_the_specification_pins_its_clock_to_the_firmwares_and_fails_when_they_differ(self):
        stated = firmware_constant(SEAM_SOURCE, "SERIAL_BUS_CLOCK_MHZ")
        self.assertEqual("pin|%d|fw|%s|SERIAL_BUS_CLOCK_MHZ|number" % (stated, SEAM),
                         self.pin_marker())
        self.assertEqual(str(stated), self.pin({})[0])
        source = read_repository(SEAM)
        seeded = source.replace("#define SERIAL_BUS_CLOCK_MHZ %du" % stated,
                                "#define SERIAL_BUS_CLOCK_MHZ %du" % (stated * 2))
        self.assertNotEqual(source, seeded)
        with self.assertRaises(generator.Problem) as raised:
            self.pin({SEAM: seeded})
        self.assertEqual("pin-differs", raised.exception.kind)
        self.assertIn("SERIAL_BUS_CLOCK_MHZ", str(raised.exception))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_the_three_documents_state_the_clock_the_firmware_sets_and_its_exchange_time(self):
        clock_mhz = settings.clock_hz(shipped()["registers"], crystal())[0] / 1000000
        self.assertEqual(firmware_constant(SEAM_SOURCE, "SERIAL_BUS_CLOCK_MHZ"), clock_mhz)
        self.assertEqual([], document_findings(self.texts(), clock_mhz, self.step_ms()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_a_document_still_stating_the_assumed_1_mhz_clock_fails(self):
        assumed = {
            SPECIFICATION: (("at the clock of 2 MHz the firmware sets", "at a clock of 1 MHz"),
                            ("takes 12 µs", "takes 24 µs"), ("0.12 %", "0.24 %")),
            DIVISION: (("at the 2 MHz the firmware sets takes **12 µs, 0.12 %",
                        "at 1 MHz takes **24 µs, 0.24 %"),),
            IO_LIST: (("run by the firmware at 2 MHz; 12 µs",
                       "run by the firmware at 1 MHz; 24 µs"),),
        }
        for path, swaps in assumed.items():
            with self.subTest(document=path):
                texts = self.texts()
                for old, new in swaps:
                    self.assertIn(old, texts[path])
                    texts[path] = texts[path].replace(old, new)
                found = document_findings(texts, 2, self.step_ms())
                self.assertIn("%s still states the assumed 1 MHz clock" % path, found)
                self.assertTrue(all(f.startswith(path) for f in found), found)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_a_document_stating_a_clock_or_time_unlike_the_firmwares_fails(self):
        found = document_findings(self.texts(), 4, self.step_ms())
        self.assertEqual({SPECIFICATION, DIVISION, IO_LIST},
                         {f.split(" ")[0] for f in found})

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value, so the document check fails when they differ; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. A test fails the component specification when its stated clock differs from the firmware's, and fails any of the three documents still stating the assumed 1 MHz clock.
    def test_the_documents_are_declared_as_read_by_the_emulation_tier(self):
        for path in (SPECIFICATION, SPECIFICATION_TEMPLATE, DIVISION, IO_LIST):
            with self.subTest(path=path):
                self.assertIn(path, round_gate.EMULATION_READS)


class TheRunReadsThePartsRegisters(unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_every_register_read_back_is_at_the_parts_address(self):
        registers = runner.registers(FINDINGS["svd"])
        spi3, offsets, _ = register_map.peripheral_map(FINDINGS["svd"], "SPI3")
        self.assertEqual(spi3 + offsets["CFG1"], registers["SPI3.CFG1"])
        rcc, offsets, _ = register_map.peripheral_map(FINDINGS["svd"], "RCC")
        self.assertEqual(rcc + offsets["D2CCIP1R"], registers["RCC.D2CCIP1R"])
        self.assertEqual(set(shipped()["registers"]), set(registers))


if __name__ == "__main__":
    unittest.main()
