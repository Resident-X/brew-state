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

FINDINGS = {}

#: The vendor's converter bring-up reads the second converter's control register,
#: which nothing is mapped to.
SECOND_CONVERTER_CONTROL = "40022108"

#: Where the firmware states the clock it sets the port to, the value the
#: component documents are held to by the document check.
REPOSITORY = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SEAM_SOURCE = os.path.join(REPOSITORY, "firmware", "src", "hw", "stm32", "hw_stm32.c")


UNIT_READS = {
    "products": [
        "build:stm32",
    ],
    "paths": [
        "firmware/emulation/scripts/",
        "firmware/emulation/peripherals/",
        "firmware/emulation/platform/",
        "firmware/emulation/tools/pins.json",
        "firmware/params/",
        "firmware/src/hw/stm32/hw_stm32.c",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
        "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
        "docs/sunbeam-em7000/connector-pinouts.md",
    ],
    "tools": [
        "python",
        "emulator",
    ],
}


def firmware_constant(path, name):
    with open(path, encoding="utf-8") as handle:
        stated = re.findall(r"^#define %s (\d+)u$" % name, handle.read(), re.MULTILINE)
    if len(stated) != 1:
        raise AssertionError("%s is not defined once in %s" % (name, path))
    return int(stated[0])


class _RunsTheCheck:
    """What a class that reads the run starts from: the run, made once for the
    process by the first such class to start and shared by the rest, never for
    the module as a whole. It holds no test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not FINDINGS:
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


class TheShippedConfigurationPasses(_RunsTheCheck, unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    def test_the_port_as_the_artefact_leaves_it_has_no_finding(self):
        self.assertEqual([], settings.setting_findings(shipped(), crystal()))
        self.assertEqual(("serial port: no finding", 0), settings.report(shipped(), crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    def test_clock_and_data_outputs_are_at_the_low_setting_and_the_clock_is_2_mhz(self):
        registers = shipped()["registers"]
        for name, pin in settings.JUDGED_PINS.items():
            with self.subTest(pin=name):
                self.assertEqual(0, (registers["GPIOC.OSPEEDR"] >> (2 * pin[1])) & 0x3)
        self.assertEqual(0, registers["SYSCFG.CCCSR"] & settings.CCCSR_HSLV)
        self.assertEqual(8000000, crystal())
        self.assertEqual((8000000, None), settings.kernel_clock_hz(registers, crystal()))
        self.assertEqual((2000000, None), settings.clock_hz(registers, crystal()))

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    def test_a_faster_setting_written_to_the_edge_registers_is_read_back(self):
        # The shipped reads are the reset values, so they show the low setting only
        # if a faster one would have been kept: the models hold each faster setting
        # written to them once the runs end.
        kept = FINDINGS["kept"]
        self.assertEqual({"GPIOC.OSPEEDR", "SYSCFG.CCCSR"}, set(kept))
        ospeedr = kept["GPIOC.OSPEEDR"]
        for name, pin in settings.JUDGED_PINS.items():
            with self.subTest(pin=name):
                self.assertEqual(3, (ospeedr["written"] >> (2 * pin[1])) & 0x3)
                self.assertEqual(3, (ospeedr["read"] >> (2 * pin[1])) & 0x3)
        self.assertEqual(settings.CCCSR_HSLV, kept["SYSCFG.CCCSR"]["written"])
        self.assertTrue(kept["SYSCFG.CCCSR"]["read"] & settings.CCCSR_HSLV)
        # And the comparator fails the registers as they would then be read.
        seeded = shipped()
        seeded["registers"]["GPIOC.OSPEEDR"] = ospeedr["read"]
        found = settings.setting_findings(seeded, crystal())
        self.assertEqual(len(settings.JUDGED_PINS), len(found))
        self.assertTrue(all(line.startswith("edge: ") for line in found))


class TheCheckFailsAFastEdge(_RunsTheCheck, unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
    def test_a_faster_speed_setting_on_the_clock_or_data_output_fails(self):
        for name, pin in settings.JUDGED_PINS.items():
            for speed in (1, 2, 3):
                with self.subTest(pin=name, speed=speed):
                    seeded = with_register(shipped(), "GPIOC.OSPEEDR", *speed_bits(pin, speed))
                    found = settings.setting_findings(seeded, crystal())
                    self.assertEqual(1, len(found))
                    self.assertTrue(found[0].startswith("edge: %s (PC%d)" % (name, pin[1])))
                    self.assertIn("is at the %s speed setting, not the Low setting"
                                  % settings.EDGE_FIGURES[speed]["setting"], found[0])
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


class TheCheckFailsAFastClock(_RunsTheCheck, unittest.TestCase):
    MBR = settings.CFG1_MBR_MASK << settings.CFG1_MBR_SHIFT

    def prescaler(self, observation, division_exponent):
        return with_register(observation, "SPI3.CFG1", self.MBR,
                             (division_exponent - 1) << settings.CFG1_MBR_SHIFT)

    def peripheral_clock(self, observation, source):
        mask = settings.CKPERSEL_MASK << settings.CKPERSEL_SHIFT
        return with_register(observation, "RCC.D1CCIPR", mask, source << settings.CKPERSEL_SHIFT)

    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C1: A test of the firmware's configuration of the SPI3 port, reading what the target image applies, fails a configuration whose SCK or MOSI edge is faster than 5 ns at the pin, judged by the selected controller's published maximum output rise and fall time for the speed setting chosen at the datasheet table's lightest load row with the high-speed-at-low-voltage option off, and fails a clock above 4 MHz, judged as the kernel clock over the prescaler; the configuration the firmware ships passes, and a seeded faster speed setting, the high-speed-at-low-voltage option on, a prescaler giving more than 4 MHz and a kernel clock left on the phase-locked loop each fail. Out of scope are the signal study's figures and the readings on the built board, which the bring-up task carries.
    # DEL-HW-MAIN-BOARD-DESIGNED.C30: The firmware that configures the controller's SPI3 port, the one that reaches the two MAX31865 temperature converters and the AMC131M02, sets its SCK and MOSI outputs to the controller's Low speed setting and runs the port at a clock of 4 MHz or lower. The routed board's signal study (signal-study.md in the board's folder), which is a model of the board file at the commit it names and not a measurement, grades the port on the fast corner of the controller maker's IBIS model (7.0 ohm). It finds the pins of the two MAX31865 chips, each branch behind its 68 ohm resistor, overshoot by 0.09 V at most against 0.3 V even at the controller's fastest speed setting, and the AMC131M02's pins by 0.10 V at the Low setting and 1.0 V at the fastest, which is what the Low setting is kept for. The study also finds the MAX31865 read-back with about 2 ns left of the half period at 5 MHz in the worst datasheet corner and about 27 ns at 4 MHz. A test of the firmware's configuration of that port fails any other speed setting on SCK or MOSI, or a clock above 4 MHz. Out of scope: the study's figures, and the readings on the built board that check them, which the bring-up task carries.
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


class ThePortIsAModeOneMasterWithItsSelectsDeselected(_RunsTheCheck, unittest.TestCase):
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


class AFailedSetupLeavesTheSeamNotReady(_RunsTheCheck, unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C2: Under the emulation tier, once the target image's start-up completes, SPI3 is enabled as master in SPI mode 1 (clock idle low, data captured on the second edge) with 8-bit frames, and each of its three chip selects (the two temperature converters' and the mains measurement chip's) is an output driven high, deselected, from before the port is enabled; a seeded failure of a step of the port's setup leaves the hardware seam reporting its peripherals not ready, as a timer or converter setup failure does. A test fails a start-up that leaves the port disabled, in slave mode, in another SPI mode or another frame size, a chip select low or not an output when the port is enabled, or the seam ready after a failed setup step.
    def test_a_failed_step_of_the_ports_setup_leaves_the_seam_not_ready(self):
        runs = FINDINGS["runs"]
        self.assertEqual({"output_accepted": 1, "sensor_status": settings.READING_VALID},
                         runs["first"]["ready"])
        for case in runner.PORT_FAULTS:
            with self.subTest(fault=case):
                self.assertEqual(0, runs[case]["init"])
                # The port is left off, so a port not standing as set never drives the bus.
                self.assertFalse(runs[case]["registers"]["SPI3.CR1"] & settings.CR1_SPE)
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


class TheClockTheDocumentsAreHeldToIsTheAppliedClock(_RunsTheCheck, unittest.TestCase):
    # SOL-FW-SPI2-PORT-RUNS-SLOW-EDGES-AND-A-LOW-CLOCK.C3: Every document that states the SPI clock the controller's serial-bus exchange time is worked from states the clock the firmware sets and the exchange time derived from it: the component specification's serial-bus paragraph carries the firmware's clock pinned to the firmware's own value; the controller board division's row that restates it, and the controller I/O list that quotes that row, state the same clock and time. The document check fails the component specification when its pinned clock differs from the firmware's, and fails the controller board division's row or the controller I/O list when the clock they state differs from the firmware's, so none can still state the assumed 1 MHz clock; the document generator's tests over synthetic projects show each failure.
    def test_the_clock_constant_the_documents_pin_is_the_clock_the_artefact_applies(self):
        stated = firmware_constant(SEAM_SOURCE, "SERIAL_BUS_CLOCK_MHZ")
        self.assertEqual((stated * 1000000, None),
                         settings.clock_hz(shipped()["registers"], crystal()))


class TheRunReadsThePartsRegisters(_RunsTheCheck, unittest.TestCase):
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
