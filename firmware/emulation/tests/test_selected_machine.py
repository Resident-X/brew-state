"""What the emulated machine's description, models and harness say about the
selected part, held to the part's register description without running the
emulator; and what the generated records say after being produced on it.
"""

import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
EMULATION_DIR = os.path.abspath(os.path.join(HERE, ".."))
FIRMWARE_DIR = os.path.abspath(os.path.join(EMULATION_DIR, ".."))
REPOSITORY_DIR = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))
TOOLS = os.path.join(EMULATION_DIR, "tools")
sys.path.insert(0, TOOLS)

import converter_drift  # noqa: E402
import provision  # noqa: E402
import register_map  # noqa: E402
import run_converter_check as converter_runner  # noqa: E402
import run_cross_tier_check as cross_tier  # noqa: E402
import run_emulation_check as runner  # noqa: E402
import seam_channels  # noqa: E402

sys.path.insert(0, runner.PERIPHERALS)
import plant_bridge  # noqa: E402

PINS = provision.load_pins()
SVD = None

_DECLARATION = re.compile(r"^(\w+):\s*([\w.]+)(.*)$")

#: The registrations the reader understands: one address on the system bus, with
#: or without the size of the window.
_REGISTRATION = re.compile(
    r"^\s+@\s+sysbus\s+"
    r"(?:(0x[0-9A-Fa-f]+)|<(0x[0-9A-Fa-f]+),\s*\+(0x[0-9A-Fa-f]+)>)\s*$")

#: The size of a window, written on its own line under the declaration.
_SIZE = re.compile(r"^\s+size:\s*(.*?)\s*$")

#: The core is on the bus and occupies no address of it.
_CORE_REGISTRATION = re.compile(r"^\s+@\s+sysbus\s*$")


UNIT_READS = {
    "paths": [
        "firmware/emulation/platform/",
        "firmware/emulation/tools/pins.json",
        "firmware/emulation/scripts/exercise.py",
        "firmware/emulation/scripts/converter_check.py",
        "firmware/include/hw_interface.h",
        "firmware/src/hw/stm32/converter_scaling.h",
        "firmware/emulation/peripherals/",
        "firmware/src/hw/stm32/hw_stm32.c",
        "firmware/params/",
        "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
        "docs/sunbeam-em7000/connector-pinouts.md",
        "docs/casting-peak.md",
        "docs/parameter-dominance.md",
        "docs/parameter-identifiability.md",
        "docs/parameter-stability.md",
        "docs/protection-margin.md",
    ],
    "tools": [
        "python",
    ],
}


class UnreadableDeclaration(AssertionError):
    """A line of the description that declares something this reader cannot place."""


def declarations(text):
    """{name: (type, base, size or None)} for everything the description declares
    at an address.

    Every line that is not blank, a comment or indented under a declaration has
    to be a declaration this reads in full. A form it does not know is refused:
    passed over, it would leave a peripheral outside every check taken on what
    this returns.
    """
    found = {}
    names = set()
    last = None
    for line in text.splitlines():
        if not line.strip() or line.startswith("//"):
            continue
        if line[0] in " \t":
            sized = _SIZE.match(line)
            if sized and last in found:
                kind, base, registered = found[last]
                try:
                    size = int(sized.group(1), 0)
                except ValueError:
                    raise UnreadableDeclaration("%s has a size this cannot read: %r" % (last, line))
                if registered not in (None, size):
                    raise UnreadableDeclaration("%s states two sizes: %r" % (last, line))
                found[last] = (kind, base, size)
            continue
        declared = _DECLARATION.match(line)
        if declared is None:
            raise UnreadableDeclaration("not a declaration this reads: %r" % line)
        name, kind, rest = declared.groups()
        last = name
        if name in names:
            raise UnreadableDeclaration("%s is declared twice" % name)
        names.add(name)
        if kind == "CPU.CortexM" and _CORE_REGISTRATION.match(rest):
            continue
        placed = _REGISTRATION.match(rest)
        if placed is None:
            raise UnreadableDeclaration("%s is registered in a form this cannot read: %r"
                                        % (name, line))
        plain, base, size = placed.groups()
        found[name] = (kind, int(plain or base, 16), int(size, 16) if size else None)
    return found


def setUpModule():
    global SVD
    SVD = provision.ensure(quiet=True)["svd"]


def machine():
    """{name: (type, base, size or None)} for what the description maps."""
    with open(runner.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
        return declarations(handle.read())


def field_width(peripheral_name, register_name, field_name):
    """The width in bits the part declares for one field, following derivation."""
    root = ElementTree.parse(SVD).getroot()
    by_name = {p.findtext("name"): p for p in root.iter("peripheral")}
    element = by_name[peripheral_name]
    while element.find("registers") is None:
        element = by_name[element.get("derivedFrom")]
    for register in element.iter("register"):
        if register.findtext("name") == register_name:
            for field in register.iter("field"):
                if field.findtext("name") == field_name:
                    return int(field.findtext("bitWidth"))
    raise AssertionError("no %s %s %s" % (peripheral_name, register_name, field_name))


#: What the machine maps that the access check does not look into: the memories
#: and the core's interrupt controller, each at its own base and size. Pinned one
#: by one because the check is blind inside them, so another window of the same
#: kind, or one of these grown over a neighbouring range, would absorb a stray
#: access without a word. The interrupt controller states no size of its own.
UNCHECKED_REGIONS = {
    "nvic": ("IRQControllers.NVIC", 0xE000E000, None),
    "flashBank1": ("Memory.MappedMemory", 0x08000000, 0x100000),
    "flashBank2": ("Memory.MappedMemory", 0x08100000, 0x100000),
    "axiSram": ("Memory.MappedMemory", 0x24000000, 0x80000),
    "dtcm": ("Memory.MappedMemory", 0x20000000, 0x20000),
}

UNCHECKED_KINDS = tuple(sorted({kind for kind, _, _ in UNCHECKED_REGIONS.values()}))


def unchecked(mapped):
    """{name: (type, base, size)} for what is mapped of a kind the access check skips."""
    return {name: declared for name, declared in mapped.items()
            if declared[0] in UNCHECKED_KINDS}


class TheModelsUseTheSelectedPartsRegisters(unittest.TestCase):
    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_converter_models_offsets_and_bits_are_the_parts(self):
        _, registers, fields = register_map.peripheral_map(SVD, "ADC1")
        model = register_map.model_constants("adc1")
        for name in ("ISR", "CR", "SQR1", "DR"):
            with self.subTest(register=name):
                self.assertEqual(model[name], registers[name])
        for constant, register, field in (
                ("ISR_ADRDY", "ISR", "ADRDY"), ("ISR_EOC", "ISR", "EOC"),
                ("ISR_EOS", "ISR", "EOS"), ("CR_ADEN", "CR", "ADEN"),
                ("CR_ADDIS", "CR", "ADDIS"), ("CR_ADSTART", "CR", "ADSTART"),
                ("CR_JADSTART", "CR", "JADSTART"), ("CR_ADSTP", "CR", "ADSTP"),
                ("CR_JADSTP", "CR", "JADSTP"), ("CR_DEEPPWD", "CR", "DEEPPWD"),
                ("CR_ADCAL", "CR", "ADCAL")):
            with self.subTest(bit=constant):
                self.assertEqual(model[constant], 1 << fields[register][field])
        self.assertEqual(model["SQR1_SQ1_SHIFT"], fields["SQR1"]["SQ1"])
        self.assertEqual(
            model["SQR1_SQ1_MASK"], (1 << field_width("ADC1", "SQR1", "SQ1")) - 1)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_converters_data_is_the_width_the_part_declares_and_the_seam_scales_by(self):
        width = field_width("ADC1", "DR", "RDATA")
        self.assertEqual(width, 16)
        counts, _ = cross_tier.converter_scale()
        self.assertEqual(counts, (1 << width) - 1)
        self.assertEqual(plant_bridge.ADC_FULL_SCALE_COUNTS, counts)
        harness = register_map.source_constants(runner.EXERCISE)
        self.assertEqual(harness["UNUSABLE_COUNTS"], counts + 1)
        self.assertEqual(harness["FULL_SCALE_COUNTS"], counts)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_timer_models_compare_offsets_are_the_parts(self):
        _, registers, _ = register_map.peripheral_map(SVD, "TIM1")
        model = register_map.model_constants("tim1")
        for index in range(model["COMPARE_CHANNELS"]):
            with self.subTest(channel=index + 1):
                self.assertEqual(model["CCR1"] + 4 * index, registers["CCR%d" % (index + 1)])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_every_peripheral_of_the_machine_sits_at_the_parts_base_address(self):
        mapped = machine()
        for name, declared in runner.CHECKED_PERIPHERALS.items():
            with self.subTest(peripheral=name):
                self.assertEqual(mapped[name][1], register_map.peripheral_map(SVD, declared)[0])
        harness = register_map.source_constants(runner.EXERCISE)
        self.assertEqual(harness["ADC1_BASE"], register_map.peripheral_map(SVD, "ADC1")[0])
        self.assertEqual(harness["TIM1_BASE"], register_map.peripheral_map(SVD, "TIM1")[0])
        self.assertEqual(harness["GPIOD_BASE"], register_map.peripheral_map(SVD, "GPIOD")[0])
        self.assertEqual(harness["SPI3_BASE"], register_map.peripheral_map(SVD, "SPI3")[0])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_no_peripheral_of_the_machine_escapes_the_access_check(self):
        mapped = machine()
        self.assertEqual(unchecked(mapped), UNCHECKED_REGIONS)
        self.assertEqual(
            set(mapped) - set(UNCHECKED_REGIONS),
            set(runner.CHECKED_PERIPHERALS) | {runner.DEBUG_PERIPHERAL})

    # Puts altered descriptions to the pinned reading above: an added window, a
    # moved one and a grown one.
    def test_a_memory_window_the_access_check_would_skip_is_refused(self):
        with open(runner.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual(unchecked(declarations(text)), UNCHECKED_REGIONS)
        for altered in (
                text + "\nadc2: Memory.MappedMemory @ sysbus 0x40022100\n    size: 0x100\n",
                text + "\nnvic2: IRQControllers.NVIC @ sysbus 0x40022100\n",
                text.replace("dtcm: Memory.MappedMemory @ sysbus 0x20000000",
                             "dtcm: Memory.MappedMemory @ sysbus 0x40022100"),
                text.replace("sysbus 0x24000000\n    size: 0x80000",
                             "sysbus 0x24000000\n    size: 0x10000000")):
            with self.subTest(added=altered[-80:]):
                self.assertNotEqual(altered, text)
                self.assertNotEqual(unchecked(declarations(altered)), UNCHECKED_REGIONS)

    # Holds the reader above to refusing what it cannot place in full.
    def test_a_registration_the_machine_reader_cannot_place_is_refused(self):
        readable = (
            "// a comment\n"
            "cpu: CPU.CortexM @ sysbus\n"
            "    nvic: nvic\n"
            "rcc: Miscellaneous.STM32H7_RCC @ sysbus 0x58024400\n"
            "tim3: Python.PythonPeripheral @ sysbus <0x40000400, +0x400>\n"
            "    size: 0x400\n")
        self.assertEqual(
            declarations(readable),
            {"rcc": ("Miscellaneous.STM32H7_RCC", 0x58024400, None),
             "tim3": ("Python.PythonPeripheral", 0x40000400, 0x400)})
        for sized in ("ram: Memory.MappedMemory @ sysbus 0x30000000\n    size: 4 * 1024\n",
                      "adc2: Python.PythonPeripheral @ sysbus <0x40022100, +0x100>\n"
                      "    size: 0x200\n"):
            with self.subTest(declaration=sized):
                with self.assertRaises(UnreadableDeclaration):
                    declarations(readable + sized)
        for unreadable in (
                "adc2: Python.PythonPeripheral @ {\n    sysbus 0x40022100\n}\n",
                "adc2: Python.PythonPeripheral @ sysbus new Bus.BusMultiRegistration "
                "{ address: 0x40022100; size: 0x100; region: \"registers\" }\n",
                "adc2: Python.PythonPeripheral @ sysbus <0x40022100, 0x40022200>\n",
                "adc2: Python.PythonPeripheral\n",
                "tim3: Python.PythonPeripheral @ sysbus 0x40000800\n"):
            with self.subTest(declaration=unreadable):
                with self.assertRaises(UnreadableDeclaration):
                    declarations(readable + unreadable)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_converter_window_stops_short_of_the_second_converter(self):
        _, base, size = machine()["adc1"]
        self.assertLessEqual(base + size, register_map.peripheral_map(SVD, "ADC2")[0])
        self.assertEqual(
            machine()["adc12Common"][1], register_map.peripheral_map(SVD, "ADC12_Common")[0])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_harness_windows_shadow_no_register_either_converter_block_declares(self):
        model = register_map.model_constants("adc1")
        _, base, size = machine()["adc1"]
        common_base = register_map.peripheral_map(SVD, "ADC12_Common")[0]
        occupied = {base + offset for offset in register_map.declared_offsets(SVD, "ADC1")}
        occupied |= {
            common_base + offset
            for offset in register_map.declared_offsets(SVD, "ADC12_Common")}
        seen = set()
        for window in ("CHANNEL_BASE", "COUNT_BASE", "INJECT_BASE"):
            for offset in range(model[window], model[window] + 4 * model["PORT_INPUTS"]):
                with self.subTest(window=window, offset=hex(offset)):
                    self.assertLess(offset, size)
                    self.assertNotIn(base + offset, occupied)
                    self.assertNotIn(offset, seen, "two harness windows overlap")
                    seen.add(offset)
        harness = register_map.source_constants(runner.EXERCISE)
        self.assertEqual(harness["ADC1_INJECT"], base + model["INJECT_BASE"])
        self.assertEqual(harness["ADC1_CONVERSIONS"], base + model["COUNT_BASE"])


class TheConverterChannelsAreTheSeamsOwnTable(unittest.TestCase):
    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C3: Every port and pin the seam implementation's output table and converter-input table name is a pin of the selected part's package, and every converter channel the converter-input table names is one that pin carries on the selected part. The reading is made against the controller part record (port pins of the package) and the controller input record (converter channels) in the machine's hardware folder, with the entry-by-entry reading shown. Out of scope: which channel is wired to which board pin, which the channel-mapping leaf carries.
    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_each_sensor_is_read_on_the_converter_channel_its_pin_carries(self):
        # A deliberate literal copy of the controller input record,
        # hardware/sunbeam-em7000/main-board/controller-input-map.yaml, for the
        # four pins the seam samples. The converter model learns its channel
        # numbers from the seam's own table, so two entries exchanged there
        # emulate as well as the right ones; only a figure held apart from that
        # table can tell. This tier does not read the hardware tree.
        recorded = {
            "HW_SENSOR_BREW_TEMPERATURE": ("PC0", 10),
            "HW_SENSOR_STEAM_TEMPERATURE": ("PC1", 11),
            "HW_SENSOR_BREW_PRESSURE": ("PA6", 3),
            "HW_SENSOR_STEAM_PRESSURE": ("PC5", 8),
        }
        sensors = seam_channels.sensor_channels()
        self.assertEqual(
            {sensors[index]: number
             for index, number in seam_channels.converter_inputs().items()},
            {sensor: number for sensor, (_, number) in recorded.items()})
        # The pins put into analogue mode are the sensor pin table's, each on
        # its own port, and the table's pins are the record's.
        self.assertEqual(
            {sensors[index]: "P%s%d" % pin for index, pin in seam_channels.sensor_input_pins().items()},
            {sensor: pin for sensor, (pin, _) in recorded.items()})
        with open(seam_channels.CONVERTER_TABLE_SOURCE, encoding="utf-8") as handle:
            driver = handle.read()
        analogue = driver[driver.index("static bool init_analogue_inputs(void)"):]
        analogue = analogue[: analogue.index("\n}\n")]
        self.assertRegex(analogue, r"pins\.Mode\s*=\s*GPIO_MODE_ANALOG;")
        self.assertRegex(
            analogue,
            r"pins\.Pin\s*=\s*sensor_input_pin\[i\]\.pin;\s*"
            r"HAL_GPIO_Init\(sensor_input_pin\[i\]\.port,")

    def source(self, table):
        handle = tempfile.NamedTemporaryFile("w", suffix=".c", delete=False)
        with handle:
            handle.write(table)
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_every_wired_sensor_channel_has_a_converter_channel_of_its_own(self):
        wired = seam_channels.converter_inputs()
        self.assertEqual(sorted(wired), [0, 1, 2, 3])
        self.assertEqual(len(set(wired.values())), len(wired))

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_the_model_is_told_the_channels_the_table_names_and_no_others(self):
        path = self.source(
            "static const uint32_t sensor_adc_channel[N] = {\n"
            "    ADC_CHANNEL_9, /* ADC_CHANNEL_1 in prose */\n"
            "    SENSOR_INPUT_NONE,\n"
            "    ADC_CHANNEL_3,\n"
            "};\n")
        self.assertEqual(seam_channels.converter_inputs(path), {0: 9, 2: 3})
        base = register_map.source_constants(runner.EXERCISE)["ADC1_BASE"]
        window = register_map.model_constants("adc1")["CHANNEL_BASE"]
        self.assertEqual(
            runner.channel_map_commands(path).split("\n"),
            ["sysbus WriteDoubleWord 0x%X 9" % (base + window),
             "sysbus WriteDoubleWord 0x%X 3" % (base + window + 8)])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_a_table_that_cannot_be_read_is_refused_rather_than_read_as_empty(self):
        for table in (
                "int nothing;\n",
                "static const uint32_t sensor_adc_channel[N] = { SENSOR_INPUT_NONE };\n",
                "static const uint32_t sensor_adc_channel[N] = { ADC_CHANNEL_VBAT };\n"):
            with self.subTest(table=table):
                with self.assertRaises(seam_channels.Unreadable):
                    seam_channels.converter_inputs(self.source(table))

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_an_input_past_what_the_model_holds_is_refused(self):
        path = self.source(
            "static const uint32_t sensor_adc_channel[N] = {\n"
            "    ADC_CHANNEL_1, ADC_CHANNEL_2, ADC_CHANNEL_3, ADC_CHANNEL_4, ADC_CHANNEL_5 };\n")
        with self.assertRaises(runner.EmulationError):
            runner.channel_map_commands(path)


class _Access:
    def __init__(self, kind, offset=0, value=0):
        self.IsInit = kind == "init"
        self.IsRead = kind == "read"
        self.IsWrite = kind == "write"
        self.Offset = offset
        self.Value = value


class _Bus:
    """The system bus as a model reading another peripheral sees it: the words
    the test puts there, and zero everywhere else."""

    def __init__(self):
        self.words = {}
        self.SystemBus = self
        self.TimeElapsed = self.ElapsedVirtualTime = self
        self.TotalMicroseconds = 0

    def GetMachine(self):
        return self

    def GetCurrentCPU(self):
        return self

    def SyncTime(self):
        pass

    def ReadDoubleWord(self, address):
        return self.words.get(address, 0)


class _Model:
    """A peripheral model executed on the host as the emulator executes it: one
    namespace, the script run afresh for each access."""

    def __init__(self, name):
        path = os.path.join(runner.PERIPHERALS, "%s.py" % name)
        with open(path, encoding="utf-8") as handle:
            self.code = compile(handle.read(), path, "exec")
        self.bus = _Bus()
        self.namespace = {"self": self.bus}
        self.access(_Access("init"))

    def access(self, request):
        self.namespace["request"] = request
        exec(self.code, self.namespace)
        return request.Value

    def read(self, offset):
        return self.access(_Access("read", offset))

    def write(self, offset, value):
        self.access(_Access("write", offset, value))


class TheConverterModelAnswersWhatTheDriverWaitsOn(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("BREW_STATE_EMULATION_PERIPHERALS_DIR", None)
        self.adc = _Model("adc1")
        self.at = register_map.model_constants("adc1")
        # Input 2 wired to converter channel 9, handing back a full-scale figure.
        self.adc.write(self.at["CHANNEL_BASE"] + 8, 9)
        self.adc.write(self.at["INJECT_BASE"] + 8, 0xFFFF)
        self.adc.write(self.at["SQR1"], 9 << self.at["SQR1_SQ1_SHIFT"])

    def control(self):
        return self.adc.read(self.at["CR"])

    def status(self):
        return self.adc.read(self.at["ISR"])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_calibration_clears_itself(self):
        self.adc.write(self.at["CR"], self.at["CR_ADCAL"])
        self.assertEqual(self.control() & self.at["CR_ADCAL"], 0)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_enabling_sets_ready_and_disabling_takes_the_converter_off(self):
        self.assertEqual(self.status() & self.at["ISR_ADRDY"], 0)
        self.adc.write(self.at["CR"], self.at["CR_ADEN"])
        self.assertTrue(self.status() & self.at["ISR_ADRDY"])
        # Writing a zero to a set-only bit changes nothing.
        self.adc.write(self.at["CR"], 0)
        self.assertTrue(self.control() & self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADDIS"])
        self.assertEqual(self.control() & (self.at["CR_ADEN"] | self.at["CR_ADDIS"]), 0)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_a_start_sets_end_of_conversion_and_reading_the_data_clears_it(self):
        self.adc.write(self.at["CR"], self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADSTART"])
        self.assertEqual(self.control() & self.at["CR_ADSTART"], 0)
        self.assertTrue(self.control() & self.at["CR_ADEN"])
        self.assertTrue(self.status() & self.at["ISR_EOC"])
        self.assertEqual(self.adc.read(self.at["DR"]), 0xFFFF)
        self.assertEqual(self.status() & self.at["ISR_EOC"], 0)
        self.assertEqual(self.adc.read(self.at["COUNT_BASE"] + 8), 1)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_status_flags_are_cleared_by_writing_ones_to_them(self):
        self.adc.write(self.at["CR"], self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADSTART"])
        self.adc.write(self.at["ISR"], self.at["ISR_EOC"])
        self.assertEqual(self.status() & self.at["ISR_EOC"], 0)
        self.assertTrue(self.status() & self.at["ISR_EOS"])

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_a_converter_that_is_not_enabled_converts_nothing(self):
        self.adc.write(self.at["CR"], self.at["CR_ADSTART"])
        self.assertEqual(self.status() & self.at["ISR_EOC"], 0)
        self.assertEqual(self.adc.read(self.at["COUNT_BASE"] + 8), 0)

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_a_channel_no_input_is_wired_to_reads_as_nothing(self):
        self.adc.write(self.at["SQR1"], 4 << self.at["SQR1_SQ1_SHIFT"])
        self.adc.write(self.at["CR"], self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADSTART"])
        self.assertEqual(self.adc.read(self.at["DR"]), 0)


class TheConverterModelRepresentsCalibration(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("BREW_STATE_EMULATION_PERIPHERALS_DIR", None)
        self.adc = _Model("adc1")
        self.at = register_map.model_constants("adc1")

    def calibrate(self, request):
        self.adc.write(self.at["CR"], self.at["CR_ADVREGEN"] | request)

    def start(self):
        self.adc.write(self.at["CR"], self.at["CR_ADVREGEN"] | self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADVREGEN"] | self.at["CR_ADSTART"])

    def early(self):
        return self.adc.read(self.at["EARLY_STARTS"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_run_asking_for_linearity_does_both_calibrations_and_no_start_is_early(self):
        self.calibrate(self.at["CR_ADCAL"] | self.at["CR_ADCALLIN"])
        self.assertEqual(self.at["CALIBRATED_BOTH"], self.adc.read(self.at["CALIBRATED"]))
        self.start()
        self.assertEqual(0, self.early())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_start_with_the_linearity_calibration_omitted_is_counted(self):
        self.calibrate(self.at["CR_ADCAL"])
        self.assertEqual(self.at["CALIBRATED_OFFSET"], self.adc.read(self.at["CALIBRATED"]))
        self.start()
        self.assertEqual(1, self.early())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_start_with_no_calibration_run_or_one_lost_to_deep_power_down_is_counted(self):
        self.start()
        self.assertEqual(1, self.early())
        self.adc = _Model("adc1")
        self.calibrate(self.at["CR_ADCAL"] | self.at["CR_ADCALLIN"])
        self.adc.write(self.at["CR"], self.at["CR_DEEPPWD"])
        self.start()
        self.assertEqual(1, self.early())

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C1: Every converter in use is calibrated for offset and linearity before its first conversion
    def test_a_calibration_asked_of_an_enabled_or_unpowered_converter_does_nothing(self):
        self.adc.write(self.at["CR"], self.at["CR_ADCAL"] | self.at["CR_ADCALLIN"])
        self.assertEqual(0, self.adc.read(self.at["CALIBRATED"]))
        self.adc.write(self.at["CR"], self.at["CR_ADVREGEN"] | self.at["CR_ADEN"])
        self.calibrate(self.at["CR_ADCAL"] | self.at["CR_ADCALLIN"])
        self.assertEqual(0, self.adc.read(self.at["CALIBRATED"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_each_calibration_kind_can_be_made_never_to_complete(self):
        request = self.at["CR_ADCAL"] | self.at["CR_ADCALLIN"]
        for fault in ("FAULT_HANG_OFFSET", "FAULT_HANG_LINEARITY"):
            with self.subTest(fault=fault):
                self.adc.write(self.at["FAULT"], self.at[fault])
                self.calibrate(request)
                self.assertTrue(self.adc.read(self.at["CR"]) & self.at["CR_ADCAL"])
                self.assertEqual(0, self.adc.read(self.at["CALIBRATED"]))
                self.adc.write(self.at["FAULT"], 0)
                self.assertFalse(self.adc.read(self.at["CR"]) & self.at["CR_ADCAL"])
        # A run that does not ask for linearity is not stopped by its fault.
        self.adc.write(self.at["FAULT"], self.at["FAULT_HANG_LINEARITY"])
        self.calibrate(self.at["CR_ADCAL"])
        self.assertFalse(self.adc.read(self.at["CR"]) & self.at["CR_ADCAL"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C2: A failed or unfinished calibration leaves every directly read channel reading failed
    def test_a_converter_made_to_refuse_disabling_stays_enabled(self):
        self.adc.write(self.at["FAULT"], self.at["FAULT_REFUSE_DISABLE"])
        self.assertTrue(self.adc.read(self.at["CR"]) & self.at["CR_ADEN"])
        self.adc.write(self.at["CR"], self.at["CR_ADDIS"])
        self.assertTrue(self.adc.read(self.at["CR"]) & self.at["CR_ADEN"])


class TheConverterModelRepresentsClockAndAcquisitionTime(unittest.TestCase):
    #: Revision identifiers as the debug block reports them, in its upper half.
    REVISIONS = {"Y": 0x10036450, "V": 0x20036450}

    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("BREW_STATE_EMULATION_PERIPHERALS_DIR", None)
        self.at = register_map.model_constants("adc1")

    def converted(self, revision, prescaler, sample_code, channel=10, crystal=True,
                  kernel=True, booster=True):
        """(clock in hertz, acquisition in nanoseconds, boost word) of one
        conversion started with these settings."""
        at = self.at
        adc = _Model("adc1")
        adc.bus.words.update({
            at["DBGMCU_IDC"]: self.REVISIONS[revision],
            at["RCC_CR"]: at["RCC_CR_HSERDY"] if crystal else 0,
            at["RCC_D1CCIPR"]: 2 << at["D1CCIPR_CKPERSEL_SHIFT"],
            at["RCC_D3CCIPR"]: (at["ADCSEL_PER_CK"] if kernel else 0)
            << at["D3CCIPR_ADCSEL_SHIFT"],
            at["ADC_COMMON_CCR"]: prescaler << at["CCR_PRESC_SHIFT"],
            at["SYSCFG_PMCR"]: at["SYSCFG_PMCR_BOOSTE"] if booster else 0,
        })
        adc.write(at["CHANNEL_BASE"], channel)
        register = at["SMPR1"] if channel < 10 else at["SMPR2"]
        adc.write(register, sample_code << (3 * (channel % 10)))
        adc.write(at["SQR1"], channel << at["SQR1_SQ1_SHIFT"])
        adc.write(at["CR"], at["CR_ADEN"])
        adc.write(at["CR"], at["CR_ADSTART"])
        return (adc.read(at["CLOCK_HZ"]), adc.read(at["ACQUIRE_BASE"]),
                adc.read(at["BOOST_SEEN"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_clock_follows_the_prescaler_and_the_revisions_own_halving(self):
        # Prescaler field 4 divides by 8, field 2 by 4.
        self.assertEqual((1000000, 810500, 256), self.converted("Y", 4, 7))
        self.assertEqual((1000000, 810500, 256), self.converted("V", 2, 7))
        self.assertEqual(2000000, self.converted("Y", 2, 7)[0])
        self.assertEqual(500000, self.converted("V", 4, 7)[0])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_acquisition_time_follows_the_selected_channels_sample_time(self):
        for channel in (3, 10):
            with self.subTest(channel=channel):
                self.assertEqual(64500, self.converted("Y", 4, 5, channel=channel)[1])
                self.assertEqual(1500, self.converted("Y", 4, 0, channel=channel)[1])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_a_clock_not_selected_or_not_running_and_a_booster_left_off_are_reported(self):
        self.assertEqual((0, 0), self.converted("Y", 4, 7, crystal=False)[:2])
        self.assertEqual((0, 0), self.converted("Y", 4, 7, kernel=False)[:2])
        self.assertEqual(0, self.converted("Y", 4, 7, booster=False)[2])


class TheConverterModelLogsEachConversion(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("BREW_STATE_EMULATION_PERIPHERALS_DIR", None)
        self.at = register_map.model_constants("adc1")
        self.adc = _Model("adc1")
        self.adc.write(self.at["CHANNEL_BASE"] + 4, 11)

    def figure(self, entry, name):
        fields = converter_drift.log_fields()
        self.adc.write(self.at["LOG_SELECT"], entry * self.at["LOG_STRIDE"] + fields.index(name))
        return self.adc.read(self.at["LOG_DATA"])

    def start_at(self, selected_us, started_us):
        self.adc.bus.TotalMicroseconds = selected_us
        self.adc.write(self.at["SQR1"], 11 << self.at["SQR1_SQ1_SHIFT"])
        self.adc.bus.TotalMicroseconds = started_us
        self.adc.write(self.at["CR"], self.at["CR_ADEN"] | self.at["CR_ADSTART"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_each_start_is_logged_with_its_time_input_and_time_since_selection(self):
        self.start_at(100, 130)
        self.start_at(5200, 5207)
        self.assertEqual(2, self.adc.read(self.at["LOG_COUNT"]))
        for entry, started, waited in ((0, 130, 30), (1, 5207, 7)):
            with self.subTest(entry=entry):
                self.assertEqual(1, self.figure(entry, "input"))
                self.assertEqual(started, self.figure(entry, "start_us"))
                self.assertEqual(waited, self.figure(entry, "since_selection_us"))
        self.adc.write(self.at["LOG_COUNT"], 0)
        self.assertEqual(0, self.adc.read(self.at["LOG_COUNT"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_logged_settings_are_the_registers_at_the_start(self):
        at = self.at
        self.adc.bus.words.update({
            at["DBGMCU_IDC"]: 0x20036450, at["RCC_CR"]: at["RCC_CR_HSERDY"],
            at["RCC_D1CCIPR"]: 2 << at["D1CCIPR_CKPERSEL_SHIFT"],
            at["RCC_D3CCIPR"]: at["ADCSEL_PER_CK"] << at["D3CCIPR_ADCSEL_SHIFT"],
            at["ADC_COMMON_CCR"]: 2 << at["CCR_PRESC_SHIFT"],
            at["SYSCFG_PMCR"]: at["SYSCFG_PMCR_BOOSTE"]})
        self.adc.write(at["SMPR2"], 7 << 3)
        self.start_at(0, 1)
        for name, expected in (("kernel_selection", 2), ("peripheral_selection", 2),
                               ("crystal_running", 1), ("clock_mode", 0), ("division", 4),
                               ("clock_hz", 1000000), ("sample_half_cycles", 1621),
                               ("boost", 0), ("booster", 1)):
            with self.subTest(figure=name):
                self.assertEqual(expected, self.figure(0, name))


class TheNewModelsUseTheSelectedPartsRegisters(unittest.TestCase):
    def peripheral(self, name):
        return register_map.peripheral_map(SVD, name)

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_what_the_converter_model_reads_is_where_the_part_puts_it(self):
        model = register_map.model_constants("adc1")
        _, adc, adc_fields = self.peripheral("ADC1")
        for name in ("SMPR1", "SMPR2"):
            self.assertEqual(adc[name], model[name])
        self.assertEqual(model["CR_ADCALLIN"], 1 << adc_fields["CR"]["ADCALLIN"])
        self.assertEqual(model["CR_ADVREGEN"], 1 << adc_fields["CR"]["ADVREGEN"])
        self.assertEqual(model["CR_BOOST_SHIFT"], adc_fields["CR"]["BOOST"])
        rcc_base, rcc, rcc_fields = self.peripheral("RCC")
        for constant, register in (("RCC_CR", "CR"), ("RCC_D1CCIPR", "D1CCIPR"),
                                   ("RCC_D3CCIPR", "D3CCIPR")):
            self.assertEqual(rcc_base + rcc[register], model[constant])
        self.assertEqual(model["RCC_CR_HSERDY"], 1 << rcc_fields["CR"]["HSERDY"])
        self.assertEqual(model["D1CCIPR_CKPERSEL_SHIFT"], rcc_fields["D1CCIPR"]["CKPERSRC"])
        self.assertEqual(model["D3CCIPR_ADCSEL_SHIFT"], rcc_fields["D3CCIPR"]["ADCSRC"])
        common_base, common, common_fields = self.peripheral("ADC12_Common")
        self.assertEqual(common_base + common["CCR"], model["ADC_COMMON_CCR"])
        self.assertEqual(model["CCR_CKMODE_SHIFT"], common_fields["CCR"]["CKMODE"])
        self.assertEqual(model["CCR_PRESC_SHIFT"], common_fields["CCR"]["PRESC"])
        syscfg_base, syscfg, syscfg_fields = self.peripheral("SYSCFG")
        self.assertEqual(syscfg_base + syscfg["PMCR"], model["SYSCFG_PMCR"])
        self.assertEqual(model["SYSCFG_PMCR_BOOSTE"], 1 << syscfg_fields["PMCR"]["BOOSTE"])
        self.assertEqual(machine()["dbgmcu"][1], model["DBGMCU_IDC"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_clock_controller_model_answers_the_parts_registers_and_ready_flags(self):
        model = register_map.model_constants("rcc")
        _, registers, fields = self.peripheral("RCC")
        self.assertEqual((registers["CR"], registers["CFGR"]), (model["CR"], model["CFGR"]))
        for name in ("HSEON", "HSERDY", "HSIDIVF", "D1CKRDY", "D2CKRDY"):
            self.assertEqual(model["CR_%s" % name], 1 << fields["CR"][name])
        rcc = _Model("rcc")
        rcc.write(model["CR"], model["CR_HSEON"])
        self.assertTrue(rcc.read(model["CR"]) & model["CR_HSERDY"])
        rcc.write(model["CRYSTAL_FAULT"], 1)
        self.assertFalse(rcc.read(model["CR"]) & model["CR_HSERDY"])
        rcc.write(model["CR"], model["CR_HSEON"])
        self.assertFalse(rcc.read(model["CR"]) & model["CR_HSERDY"])
        rcc.write(registers["D3CCIPR"], 0x20000)
        self.assertEqual(0x20000, rcc.read(registers["D3CCIPR"]))

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C5: Calibration and sampling changes stay behind the hardware seam and the closed loop still runs
    def test_the_new_harness_windows_shadow_no_register_the_part_declares(self):
        adc = register_map.model_constants("adc1")
        windows = [adc[name] for name in ("FAULT", "CALIBRATED", "EARLY_STARTS", "CLOCK_HZ",
                                          "BOOST_SEEN", "START_REQUESTS")]
        windows += [adc["ACQUIRE_BASE"] + 4 * i for i in range(adc["PORT_INPUTS"])]
        windows += [adc[name] for name in ("LOG_COUNT", "LOG_SELECT", "LOG_DATA")]
        declared = register_map.declared_offsets(SVD, "ADC1")
        for offset in windows:
            with self.subTest(window=hex(offset)):
                self.assertNotIn(offset, declared)
                self.assertLess(offset, adc["CHANNEL_BASE"])
        self.assertEqual(len(windows), len(set(windows)))
        crystal = register_map.model_constants("rcc")["CRYSTAL_FAULT"]
        self.assertNotIn(crystal, register_map.declared_offsets(SVD, "RCC"))
        revision = register_map.model_constants("dbgmcu")["REVISION_SELECT"]
        self.assertNotIn(revision, runner.DEBUG_OFFSETS)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
    def test_the_mains_chip_windows_shadow_no_register_the_port_declares(self):
        spi3 = register_map.model_constants("spi3")
        windows = [spi3[name] for name in ("CHIP_SAMPLE_0", "CHIP_SAMPLE_1", "CHIP_SAMPLE_READY",
                                           "CHIP_SAMPLES_READ", "CHIP_FRAMES", "CHIP_FAULT",
                                           "CHIP_REGISTER_SELECT", "CHIP_REGISTER_VALUE",
                                           "CHIP_SELECT_PIN", "CHIP_RESET_PIN", "CHIP_LAST_COMMAND")]
        self.assertEqual(sorted(windows), sorted(spi3["CHIP_WINDOWS"]))
        declared = register_map.declared_offsets(SVD, "SPI3")
        for offset in windows + list(spi3["HOST_WINDOWS"]) + [spi3["FAULT"], spi3["ENABLES"]]:
            with self.subTest(window=hex(offset)):
                for byte in range(offset, offset + 4):
                    self.assertNotIn(byte, declared)
        self.assertEqual(len(windows), len(set(windows)))
        # The port's transmit and receive registers the transfers run through are
        # the part's.
        _, registers, _ = register_map.peripheral_map(SVD, "SPI3")
        self.assertEqual(registers["TXDR"], spi3["TXDR"])
        self.assertEqual(registers["RXDR"], spi3["RXDR"])

    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C3: Every channel the firmware reads through its own converter is sampled with the settings the analysis requires
    def test_the_converter_harness_addresses_are_the_models_own_windows(self):
        harness = register_map.source_constants(converter_runner.EXERCISE)
        adc = register_map.model_constants("adc1")
        for name, window in (("ADC_CR", "CR"), ("ADC_FAULT", "FAULT"),
                             ("ADC_CALIBRATED", "CALIBRATED"),
                             ("ADC_EARLY_STARTS", "EARLY_STARTS"),
                             ("ADC_START_REQUESTS", "START_REQUESTS"),
                             ("ADC_LOG_COUNT", "LOG_COUNT"), ("ADC_LOG_SELECT", "LOG_SELECT"),
                             ("ADC_LOG_DATA", "LOG_DATA"), ("LOG_STRIDE", "LOG_STRIDE"),
                             ("ADC_CONVERSIONS", "COUNT_BASE"), ("ADC_INJECT", "INJECT_BASE")):
            with self.subTest(address=name):
                self.assertEqual(adc[window], harness[name])
        for name in ("FAULT_HANG_OFFSET", "FAULT_HANG_LINEARITY", "FAULT_REFUSE_DISABLE",
                     "FAULT_WITHHOLD_CONVERSION"):
            self.assertEqual(adc[name], harness[name])
        self.assertEqual(len(converter_drift.log_fields()), harness["LOG_FIELDS"])
        self.assertLessEqual(harness["LOG_FIELDS"], adc["LOG_STRIDE"])
        self.assertEqual(
            machine()["rcc"][1] + register_map.model_constants("rcc")["CRYSTAL_FAULT"],
            harness["RCC_CRYSTAL_FAULT"])
        self.assertEqual(
            machine()["dbgmcu"][1] + register_map.model_constants("dbgmcu")["REVISION_SELECT"],
            harness["DBGMCU_REVISION"])


class TheGeneratedRecordsAreTheSelectedMachines(unittest.TestCase):
    RECORDS = ("casting-peak.md", "parameter-dominance.md", "parameter-identifiability.md",
               "parameter-stability.md", "protection-margin.md")

    def read(self, name):
        with open(os.path.join(REPOSITORY_DIR, "docs", name), encoding="utf-8") as handle:
            return handle.read()

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C4: The closed-loop run of the target image against the plant model passes on the selected-part machine, and its evidence is recorded on this leaf: the generated records are regenerated on the new machine, and none still describes the stand-in or the earlier converter's resolution. Out of scope: a closed-loop run of the stand-in machine, which is retired, and hardware in the loop.
    def test_no_record_describes_the_earlier_part_or_its_converters_resolution(self):
        stale = re.compile(r"(?i)f407|stm32f4|\b12[- ]bit|\b409[56]\b|\b0\.0488\b")
        for name in self.RECORDS:
            with self.subTest(record=name):
                self.assertIsNone(stale.search(self.read(name)))

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C4: The closed-loop run of the target image against the plant model passes on the selected-part machine, and its evidence is recorded on this leaf: the generated records are regenerated on the new machine, and none still describes the stand-in or the earlier converter's resolution. Out of scope: a closed-loop run of the stand-in machine, which is retired, and hardware in the loop.
    def test_the_records_that_rest_on_one_count_of_the_converter_state_the_selected_ones(self):
        counts, milli = cross_tier.converter_scale()
        one_count = "%.3g" % (milli / counts / 1000.0)
        for name, statement in (
                ("parameter-stability.md", "**%s C, which is one count" % one_count),
                ("parameter-identifiability.md", "| %s C | %s C |" % (one_count, one_count))):
            with self.subTest(record=name):
                self.assertIn(statement, self.read(name))


if __name__ == "__main__":
    unittest.main()
