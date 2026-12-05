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

import provision  # noqa: E402
import register_map  # noqa: E402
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


class _Model:
    """A peripheral model executed on the host as the emulator executes it: one
    namespace, the script run afresh for each access."""

    def __init__(self, name):
        path = os.path.join(runner.PERIPHERALS, "%s.py" % name)
        with open(path, encoding="utf-8") as handle:
            self.code = compile(handle.read(), path, "exec")
        self.namespace = {}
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
