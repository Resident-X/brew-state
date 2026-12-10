"""What the closed-loop run has to have shown before it counts as evidence.

The run happens once for the whole suite, on the same terms
test_emulation_check.py's does: it is one exercise of one artefact, and every
assertion below reads the findings that run produced rather than reaching for
the emulator itself.
"""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
FIRMWARE_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, TOOLS)
sys.path.insert(0, HERE)

import build_plant_library  # noqa: E402
import register_map  # noqa: E402
import run_closed_loop_check as runner  # noqa: E402
import seam_channels  # noqa: E402
from synthetic_elf import run_over_a_large_artefact  # noqa: E402

FINDINGS = None

# Read out of closed_loop.py's own source rather than duplicated here, on the
# same terms register_map.py already reads tim1.py's and adc1.py's register
# constants without executing either -- closed_loop.py references Renode's
# `bus`/`cpu`/`monitor` at module scope and cannot be imported outside it.
DRAW_STEPS = register_map.source_constants(runner.EXERCISE)["DRAW_STEPS"]
STEP_BUDGET = register_map.source_constants(runner.EXERCISE)["STEP_BUDGET"]

# The least headroom the dearest call keeps under the harness's step budget: its
# measured cost times this must still fit. Four means the cost can grow by about
# a quarter before this suite fails, so a doubling is noticed here and not as a
# call the harness reports as never returning.
STEP_BUDGET_HEADROOM = 4

INCLUDE_DIR = os.path.join(FIRMWARE_DIR, "include")
CONVERTER_SCALING_SOURCE = os.path.join(
    FIRMWARE_DIR, "src", "hw", "stm32", "converter_scaling.h")

# plant_bridge.py is a plain importable module -- unlike tim1.py, adc1.py and
# closed_loop.py, nothing at its top level touches Renode's request/bus/cpu
# globals -- so its own vocabulary constants are read by importing it, the
# same way any of this bridge's other consumers would.
sys.path.insert(0, runner.PERIPHERALS)
import plant_bridge  # noqa: E402


def _enum_member_order(header_path, enum_name):
    """The member names of one C enum, in declaration order.

    A light regex parse rather than a real C parser -- sufficient for the
    fixed-form enums this vocabulary declares, and this is a check against
    drift, not a compiler. Comments are stripped first so a member mentioned
    only in prose is not read as declared.
    """
    with open(header_path, encoding="utf-8") as handle:
        source = handle.read()
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//.*", "", source)
    match = re.search(
        r"typedef\s+enum\s*\{(.*?)\}\s*%s\s*;" % re.escape(enum_name), source, re.DOTALL)
    if not match:
        raise AssertionError("%s declares no `typedef enum { ... } %s;`" % (header_path, enum_name))
    members = []
    for entry in match.group(1).split(","):
        name = entry.strip().split("=")[0].strip()
        if name:
            members.append(name)
    return members


CONTROL_STEP_ACTUATED = 0
CONTROL_STEP_TOO_SOON = 1
CONTROL_STEP_SENSOR_INVALID = 2
CONTROL_STEP_OUTPUT_REFUSED = 3
CONTROL_STEP_FAULT_LATCHED = 4
CONTROL_STEP_LATE = 5
CONTROL_STEP_NO_TARGET = 6
CONTROL_STEP_DELIVERY_DEPARTED = 7

# A step whose result says the loop actually ran and did not fault, refuse, or
# find itself with nothing commanded -- the only results a run of this
# harness, which always keeps a target commanded, is entitled to see.
ORDINARY_DRIVEN_RESULTS = (CONTROL_STEP_ACTUATED, CONTROL_STEP_TOO_SOON, CONTROL_STEP_LATE)

# The margin the final brew-temperature reading must clear over the baseline
# for the run to count as evidence the loop moved the model rather than
# leaving it where it started -- generous under what a real run reaches (about
# 9 degrees over three simulated seconds from a 20-degree start), so a run
# that barely moved still fails clearly rather than by a coin's width.
MINIMUM_BREW_RISE_C = 2.0


UNIT_READS = {
    "paths": [
        "docs/sunbeam-em7000/converter-resolution-and-settling.json",
    ],
    "products": [
        "simulation:closed-loop",
    ],
    "tools": [
        "python",
    ],
}


class _RunsTheLoop:
    """What a class that reads the run starts from: the run, obtained as the
    product the products step builds, in the classes that read it and never for
    the module as a whole. It holds no test."""

    @classmethod
    def setUpClass(cls):
        global FINDINGS
        FINDINGS = runner.run_once()


class PlantModelIsTheHostTiersOwnImplementation(_RunsTheLoop, unittest.TestCase):
    """SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: The plant model driven
    under emulation is the host tier's own implementation, not a re-expression
    of it.
    """

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: driven under emulation
    # is the host tier's own implementation.
    def test_the_bridge_compiles_exactly_the_plant_common_and_thermoblock_sources(self):
        """The shared library's source list matches the tree, not a snapshot.

        A file added to src/plant/common or src/plant/thermoblock without this
        list being updated would leave the bridge quietly calling a stale
        subset of the model -- the exact failure "not a re-expression of it"
        exists to rule out. Comparing against a directory listing taken now,
        rather than a second hard-coded list, is what catches that drift.
        """
        common_dir = os.path.join(FIRMWARE_DIR, "src", "plant", "common")
        structure_dir = os.path.join(FIRMWARE_DIR, "src", "plant", "thermoblock")
        expected = {
            os.path.join(common_dir, name) for name in os.listdir(common_dir)
            if name.endswith(".c")
        } | {
            os.path.join(structure_dir, name) for name in os.listdir(structure_dir)
            if name.endswith(".c")
        }
        actual = {os.path.abspath(path) for path in build_plant_library.SOURCES}
        self.assertEqual(
            expected, actual,
            "the plant bridge's source list has drifted from src/plant/common and "
            "src/plant/thermoblock")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: not a re-expression of
    # it -- the library is compiled fresh from the tree's own bytes, not
    # carried as a prebuilt artefact nothing here re-derives.
    def test_the_bridge_library_is_freshly_compiled_from_the_sources_on_disk(self):
        digest = hashlib.sha256()
        for source in sorted(build_plant_library.SOURCES):
            with open(source, "rb") as handle:
                digest.update(handle.read())
        marker = FINDINGS["plant_library"] + ".sources-sha256"
        with open(marker, encoding="utf-8") as handle:
            recorded = handle.read().strip()
        self.assertEqual(
            digest.hexdigest(), recorded,
            "the compiled bridge library does not match the plant sources on disk")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: driven under emulation
    # is the host tier's own implementation -- its steps must be admissible on
    # the seam's own terms, not merely appear to run.
    def test_every_step_the_bridge_took_was_admissible(self):
        self.assertTrue(
            FINDINGS["plant_last_step_ok"],
            "the plant bridge's last step was refused by the seam's own admissibility check")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: the host tier's own
    # implementation -- which depends on the bridge addressing the same
    # channels and quantities machine_actuation.h and plant_types.h declare,
    # not a second, drift-prone copy of their ordering.
    def test_the_bridges_pump_channel_index_matches_the_shared_vocabularys_order(self):
        members = _enum_member_order(
            os.path.join(INCLUDE_DIR, "machine_actuation.h"), "actuation_channel_t")
        self.assertEqual(
            plant_bridge.ACTUATION_CHANNEL_PUMP, members.index("ACTUATION_CHANNEL_PUMP"),
            "the bridge's pump channel index has drifted from actuation_channel_t's own order")
        self.assertEqual(
            plant_bridge.ACTUATION_CHANNEL_BREW_HEATER,
            members.index("ACTUATION_CHANNEL_BREW_HEATER"),
            "the bridge's brew heater channel index has drifted from actuation_channel_t's "
            "own order, so the level a run reports the heater was driven at is another "
            "channel's")
        self.assertEqual(
            plant_bridge.ACTUATION_CHANNEL_COUNT, members.index("ACTUATION_CHANNEL_COUNT"),
            "the bridge's channel count has drifted from actuation_channel_t's own order")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: the host tier's own
    # implementation -- each converter input's figure must be read as the
    # quantity plant_types.h names at that position, not a re-numbered one.
    def test_the_bridges_quantity_indices_match_plant_types_own_order(self):
        members = _enum_member_order(
            os.path.join(INCLUDE_DIR, "plant_types.h"), "plant_quantity_t")
        expected_by_input = {
            0: "PLANT_QUANTITY_BREW_TEMPERATURE_C",
            1: "PLANT_QUANTITY_STEAM_TEMPERATURE_C",
            2: "PLANT_QUANTITY_BREW_PRESSURE_BAR",
            3: "PLANT_QUANTITY_STEAM_PRESSURE_BAR",
        }
        for converter_input, quantity in plant_bridge.SENSOR_QUANTITY_BY_CONVERTER_INPUT.items():
            with self.subTest(converter_input=converter_input):
                self.assertEqual(
                    members.index(expected_by_input[converter_input]), quantity,
                    "converter input %d reads a quantity plant_types.h does not place there"
                    % converter_input)

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C1: the host tier's own
    # implementation -- the counts-to-quantity conversion must be the exact
    # inverse of hw_stm32.c's own scaling, or a reading the artefact computes
    # from a converter count and a reading this bridge injects as one would
    # disagree about the same channel.
    def test_the_bridges_converter_scale_matches_hw_stm32cs_own(self):
        self.assertEqual(
            plant_bridge.ADC_FULL_SCALE_COUNTS,
            seam_channels.defined_value(CONVERTER_SCALING_SOURCE, "ADC_FULL_SCALE_COUNTS"))
        self.assertEqual(
            plant_bridge.SENSOR_FULL_SCALE_MILLI,
            seam_channels.defined_value(CONVERTER_SCALING_SOURCE, "SENSOR_FULL_SCALE_MILLI"))


class ThePlantIsHandedTheCommandedLevel(_RunsTheLoop, unittest.TestCase):
    """The plant bridge hands the plant each heater's commanded level, read from
    the seam, and each pump's level from its own compare register."""

    def bridge(self):
        environment = {
            plant_bridge.LIBRARY_ENV: FINDINGS["plant_library"],
            plant_bridge.PARAMETERS_ENV: runner.PLANT_PARAMETERS,
        }
        with mock.patch.dict(os.environ, environment):
            return plant_bridge.PlantBridge()

    # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: hw_output_set stores each channel's commanded level in output_commanded_permille[], and the emulated plant is handed that level read from the symbol at the pump compare write, so its input equals the host seam's. Another test asserts the plant bridge hands the plant the commanded level.
    def test_the_bridge_hands_the_plant_each_heaters_commanded_level_at_the_pump_write(self):
        bridge = self.bridge()
        commanded = [437, 1, 0, 0]
        bridge.attach_commanded_levels(lambda: list(commanded))
        bridge.on_compare_write(0, 250)
        self.assertEqual(0, bridge.step_count, "a write to the steam pump's compare channel stepped the plant")
        bridge.on_compare_write(1, 600)
        self.assertEqual(1, bridge.step_count)
        self.assertTrue(bridge.last_step_ok)
        self.assertEqual([437, 1, 600, 250], bridge.actuation_levels)
        commanded[0], commanded[1] = 999, 0
        bridge.on_compare_write(1, 0)
        self.assertEqual([999, 0, 0, 250], bridge.actuation_levels,
                         "a heater level between zero and full scale did not reach the plant as commanded")

    # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: The emulated plant is handed that level read from the symbol at the pump compare write.
    def test_a_step_with_no_reader_of_the_commanded_levels_is_refused(self):
        bridge = self.bridge()
        bridge.on_compare_write(1, 600)
        self.assertEqual(0, bridge.step_count)
        self.assertFalse(bridge.last_step_ok)

    # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: The emulated plant is handed that level read from the symbol at the pump compare write, so its input equals the host seam's.
    def test_the_bridges_compare_channels_and_plain_outputs_are_the_seams_own_table(self):
        lines = seam_channels.output_lines()
        self.assertEqual(
            {line["compare"]: index for index, line in enumerate(lines) if line["compare"] is not None},
            plant_bridge.ACTUATION_CHANNEL_BY_COMPARE)
        self.assertEqual(
            tuple(index for index, line in enumerate(lines) if line["compare"] is None),
            plant_bridge.PLAIN_OUTPUT_CHANNELS)
        self.assertEqual({"TIM1"}, {line["timer"] for line in lines if line["timer"] is not None},
                         "the bridge is stepped by tim1.py, and a pump is driven by another timer")

    # SOL-FW-CHANNELS-MAPPED-TO-THE-MAIN-BOARD-PINS-AND-COMPARED.C2: The emulated plant is handed the commanded level read from the symbol at the pump compare write, so its input equals the host seam's.
    def test_the_draw_handed_the_plant_heater_levels_between_zero_and_full_scale(self):
        levels = {entry["heater_permille"] for entry in FINDINGS["trajectory"]}
        self.assertTrue(any(0 < level < 1000 for level in levels),
                        "every heater level the plant was handed was off or full, as a pin would read")


class ActuationReachesThePlantModelEveryInterval(_RunsTheLoop, unittest.TestCase):
    """SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C2: Actuation the firmware
    commands through TIM1 reaches the plant model every control interval.
    """

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C2: reaches the plant model
    # every control interval -- one bridge step per interval the firmware
    # actually drove outputs on, at least.
    def test_every_actuating_interval_produced_at_least_one_plant_step(self):
        self.assertGreater(FINDINGS["draw_actuated_count"], 0,
                           "the draw never reached an actuating control interval")
        self.assertGreaterEqual(
            FINDINGS["plant_step_count"], FINDINGS["draw_actuated_count"],
            "fewer plant steps were taken than the firmware drove actuating intervals for")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C2: every interval, not
    # merely the first -- a bridge that stepped once and then silently stopped
    # reaching the plant model would still show a nonzero step count above.
    def test_the_plant_was_stepped_across_the_whole_draw_not_only_at_its_start(self):
        checkpoints = FINDINGS["checkpoints"]
        self.assertEqual(len(checkpoints), 2, "the run reported neither checkpoint reading")
        self.assertGreater(
            checkpoints[0], FINDINGS["baseline_brew_c"],
            "the plant model had not moved by the draw's first checkpoint")
        self.assertGreater(
            checkpoints[1], checkpoints[0],
            "the plant model stopped advancing between the two checkpoints")


class SensorReadingsReflectThePostActuationState(_RunsTheLoop, unittest.TestCase):
    """SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C3: Sensor readings the
    firmware receives via ADC1 reflect the plant model's state after the
    actuation that produced them.
    """

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C3: reflect the plant
    # model's state after the actuation that produced them -- a sensor window
    # still holding the harness's cold-start figure would leave the estimator
    # reconstructing a temperature that never moves, and the closed loop would
    # never learn it was approaching the target.
    def test_the_final_reading_reflects_the_actuation_the_run_commanded(self):
        rise = FINDINGS["final_brew_c"] - FINDINGS["baseline_brew_c"]
        self.assertGreaterEqual(
            rise, MINIMUM_BREW_RISE_C,
            "the brew temperature ADC1 reported rose by only %.3fC over the draw, which is "
            "not evidence the reading tracked the actuated plant" % rise)

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C3: after the actuation
    # that produced them -- the reading changes because the actuation the
    # control law itself commanded produced it, not because of some other
    # figure the harness happened to inject.
    def test_the_control_law_actually_commanded_the_delivery_this_run_measured(self):
        self.assertTrue(FINDINGS["command"], "control_command_temperature was refused")
        # The control path is brought up against the description's coefficients
        # and against what that description says those coefficients may be
        # wrong by. Both are asserted, because the second is what the margin a
        # commanded target is held to is sized from: a run that loaded only the
        # first brings the loop up faulted, and every interval of the draw
        # below then reports a latched fault with the heater standing at
        # nothing -- a shape a reader can mistake for a loop that simply had
        # little to do.
        self.assertTrue(FINDINGS["parameters_loaded"], "plant_parameters_load was refused")
        self.assertTrue(FINDINGS["budget_loaded"], "plant_parameter_budget_load was refused")
        self.assertTrue(FINDINGS["control_init"], "control_init was refused")
        self.assertEqual(
            FINDINGS["flow_refusals"], 0,
            "%s of the draw's flow commands were refused, so the water this run reports "
            "moving was not the water it asked for" % FINDINGS["flow_refusals"])


class ClosedLoopRunsAFullSimulatedDraw(_RunsTheLoop, unittest.TestCase):
    """SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: The closed loop runs a
    full simulated draw with no target hardware present.
    """

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: runs a full simulated
    # draw -- every interval of it, not a run that stopped short.
    def test_the_draw_ran_every_commanded_interval(self):
        self.assertEqual(FINDINGS["draw_steps"], DRAW_STEPS)
        self.assertEqual(len(FINDINGS["draw_results"]), DRAW_STEPS)

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: with no target hardware
    # present -- every interval the artefact reported was one of the ordinary
    # results a fully-commanded, fault-free run produces; a fault, a refusal,
    # or an interval reporting nothing commanded would mean the loop broke
    # down somewhere across the draw rather than ran it.
    def test_every_interval_reported_an_ordinary_result(self):
        for index, result in enumerate(FINDINGS["draw_results"]):
            with self.subTest(interval=index):
                self.assertIn(
                    result, ORDINARY_DRIVEN_RESULTS,
                    "interval %d reported control_step result %d, which is not an ordinary "
                    "driven result" % (index, result))

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: a full simulated draw
    # -- almost every interval actually actuated, which is the threshold this
    # criterion is measured against: a harness whose cadence starved most
    # intervals into CONTROL_STEP_TOO_SOON would technically run the draw
    # without ever driving it.
    def test_almost_every_interval_actuated(self):
        self.assertGreaterEqual(
            FINDINGS["draw_actuated_count"], FINDINGS["draw_steps"] - 1,
            "fewer than all but one commanded interval actually drove the outputs")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: the run is evidence
    # about the artefact actually built, on the same terms
    # SOL-EMULATED-BINARY-AND-MODELLED-PERIPHERALS.C1 already establishes for
    # the channel-addressing run.
    def test_the_artefact_emulated_is_the_target_environments_own_output(self):
        self.assertEqual(
            os.path.abspath(FINDINGS["artefact"]["path"]),
            os.path.abspath(runner.base.TARGET_ARTEFACT))
        self.assertEqual(
            FINDINGS["image"]["fnv1a64"], FINDINGS["expected_image_fnv1a64"],
            "flash under emulation does not hold the loadable segments of the artefact")

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: the run is evidence
    # about the artefact actually built
    def test_the_comparison_covers_the_whole_of_the_artefact(self):
        artefact = FINDINGS["artefact"]["path"]
        self.assertEqual(FINDINGS["image"]["length"], runner.base.image_span(artefact))
        with mock.patch.object(runner.build_plant_library, "build", return_value="none"):
            findings, contents = run_over_a_large_artefact(self, runner, runner.base)
            self.assertEqual(findings["image"]["length"], len(contents))
            self.assertEqual(findings["expected_image_fnv1a64"], runner.base.fnv1a64(contents))
            with self.assertRaisesRegex(runner.base.EmulationError, "compared 131072 bytes"):
                run_over_a_large_artefact(self, runner, runner.base, reads=0x20000)

    # SOL-EMULATED-FIRMWARE-CLOSED-LOOP-WITH-PLANT.C4: the run is evidence
    # about the artefact actually built
    def test_the_finished_script_run_by_hand_compares_the_whole_image(self):
        # With the three variables the notes name and no other, up to the line
        # reporting the image; the run after it is the one already made.
        environment = {name: value for name, value in os.environ.items()
                       if not name.startswith("BREW_STATE_")}
        environment.update(
            BREW_STATE_PLANT_LIBRARY=FINDINGS["plant_library"],
            BREW_STATE_PLANT_PARAMETERS=runner.PLANT_PARAMETERS,
            BREW_STATE_EMULATION_PERIPHERALS_DIR=runner.PERIPHERALS)
        with tempfile.TemporaryDirectory() as directory:
            by_hand = os.path.join(directory, "by_hand.resc")
            with open(FINDINGS["script"], encoding="utf-8") as handle:
                script = handle.read().replace(
                    FINDINGS["log"], os.path.join(directory, "by_hand.log"))
            with open(by_hand, "w", encoding="utf-8") as handle:
                handle.write(script)
            emulator = subprocess.Popen(
                [FINDINGS["emulator"], "--disable-xwt", "--console", "--hide-log", "--plain",
                 by_hand], cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                start_new_session=True)
            stop = lambda: os.killpg(emulator.pid, signal.SIGKILL)
            watchdog = threading.Timer(300, stop)
            watchdog.start()
            said, image = [], None
            try:
                for line in emulator.stdout:
                    said.append(line)
                    if line.startswith("EMU image "):
                        image = [int(v) for v in line.split()[2:]]
                        break
            finally:
                watchdog.cancel()
                if emulator.poll() is None:
                    stop()
                emulator.wait()
                emulator.stdout.close()
        self.assertEqual(
            image, [runner.base.FLASH_BASE,
                    runner.base.image_span(FINDINGS["artefact"]["path"]),
                    FINDINGS["expected_image_fnv1a64"]], "".join(said[-40:]))


class TheLoopRunsUnderTheRecordedAcquisitionSettings(_RunsTheLoop, unittest.TestCase):
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C5: Calibration and sampling changes stay behind the hardware seam and the closed loop still runs
    def test_every_interval_of_the_draw_converted_every_channel_under_the_recorded_settings(self):
        record_path = os.path.join(
            FIRMWARE_DIR, "..", "docs", "sunbeam-em7000", "converter-resolution-and-settling.json")
        with open(record_path, encoding="utf-8") as handle:
            settings = json.load(handle)["settings"]
        converter = FINDINGS["converter"]

        self.assertEqual(1, FINDINGS["init"])
        self.assertEqual(0, converter["early"], "a conversion started before calibration")
        self.assertEqual(settings["converter_clock_nominal_hz"], converter["clock_hz"])
        self.assertEqual(0, converter["boost"])
        self.assertTrue(converter["booster"])
        for acquired in converter["acquired_ns"]:
            self.assertGreaterEqual(acquired / 1e9, settings["acquisition_time_min_s"])
        # Each wired channel was converted at least once for every interval of
        # the draw, and every conversion asked for completed. A read refused as
        # too soon asks for no conversion, so this bounds refusals through the
        # per-channel count only; the refusal itself is tested in test_converter.
        for conversions in converter["conversions"]:
            self.assertGreaterEqual(conversions, DRAW_STEPS)
        self.assertEqual(sum(converter["conversions"]), converter["requests"])


class TheLoopClosesOnTheSelectedPartsMachine(_RunsTheLoop, unittest.TestCase):
    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C4: The closed-loop run of the target image against the plant model passes on the selected-part machine, and its evidence is recorded on this leaf: the generated records are regenerated on the new machine, and none still describes the stand-in or the earlier converter's resolution. Out of scope: a closed-loop run of the stand-in machine, which is retired, and hardware in the loop.
    def test_the_draw_ran_on_the_selected_parts_machine_and_description(self):
        with open(FINDINGS["platform"], encoding="utf-8") as handle:
            platform = handle.read()
        self.assertIn('cpuType: "cortex-m7"', platform)
        self.assertEqual(os.path.basename(FINDINGS["svd"]), "STM32H743x.svd")
        self.assertEqual(FINDINGS["draw_steps"], DRAW_STEPS)
        self.assertEqual(FINDINGS["init"], 1)
        self.assertEqual(
            FINDINGS["unanswered_writes"], [],
            "the draw wrote to an address the selected part's machine maps nothing to")


class TheDrawsAccessesAreHeldToTheSelectedPart(_RunsTheLoop, unittest.TestCase):
    #: The vendor's converter bring-up reads the second converter's control
    #: register, which nothing is mapped to. Nothing else of the draw may miss.
    SECOND_CONVERTER_CONTROL = "40022108"

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_every_access_of_the_draw_landed_on_a_declared_register(self):
        self.assertEqual(FINDINGS["undeclared_accesses"], [])
        self.assertEqual(FINDINGS["unanswered_writes"], [])
        self.assertEqual(FINDINGS["unanswered_reads"], [self.SECOND_CONVERTER_CONTROL])
        self.assertEqual(
            set(FINDINGS["accesses"]),
            set(runner.base.CHECKED_PERIPHERALS)
            | {runner.base.DEBUG_PERIPHERAL},
            "a peripheral the check covers was never seen being accessed during the draw, "
            "so the checks above say nothing about it")

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C3: Each peripheral model uses the selected part's register offsets and widths, including the converter's 16-bit data, and the emulation tier's addressing check passes on the machine for every modelled access. A test makes the firmware touch a register the selected part does not have at the stand-in's offset and asserts the addressing check reports it. Out of scope: peripherals the firmware does not drive, and the timing of the target, which only the board can measure.
    def test_a_stray_access_during_the_draw_is_reported_by_the_closed_loop_run(self):
        stray = (
            "12:00:00.0000 [INFO] adc1: [cpu: 0x8000000] WriteUInt32 to 0x48 (unknown), "
            "value 0x1\n"
            "12:00:00.0001 [WARNING] sysbus: [cpu: 0x8000000] ReadDoubleWord from non existing "
            "peripheral at 0x4001204C, returning 0x0.\n"
            "12:00:00.0002 [WARNING] sysbus: [cpu: 0x8000000] WriteDoubleWord of value 0x5A "
            "to an unimplemented register ADC2:CR (0x40022108) generated from SVD\n")
        scripts = []
        with tempfile.TemporaryDirectory() as workspace:
            # The emulator alone is stood in for: it writes the log and prints
            # what the real draw printed, and the run reads both as its own.
            def emulate(command, **_):
                with open(command[-1], encoding="utf-8") as handle:
                    scripts.append(handle.read())
                with open(os.path.join(workspace, "closed_loop.log"), "w",
                          encoding="utf-8") as handle:
                    handle.write(stray)
                return mock.Mock(returncode=0, stdout=FINDINGS["stdout"], stderr="")

            tooling = {"emulator": FINDINGS["emulator"], "svd": FINDINGS["svd"]}
            with mock.patch.object(runner.base, "BUILD_DIR", workspace), \
                    mock.patch.object(runner.base.provision, "ensure", return_value=tooling), \
                    mock.patch.object(runner.build_plant_library, "build",
                                      return_value=FINDINGS["plant_library"]), \
                    mock.patch.object(runner.base.subprocess, "run", side_effect=emulate):
                findings = runner.run(build=False)

        self.assertEqual(findings["undeclared_accesses"], [("adc1", 0x48)])
        self.assertEqual(findings["unanswered_reads"], ["4001204c"])
        self.assertEqual(findings["unanswered_writes"], ["40022108"])
        self.assertIn(runner.base.access_log_commands(), scripts[0])


class HarnessStepBudgetKeepsHeadroom(_RunsTheLoop, unittest.TestCase):
    """The per-call instruction budget stays a bound that catches a call which never returns, not a limit the artefact's own work is close to."""

    def test_every_call_the_run_made_is_reported_with_its_cost(self):
        for name in ("hw_stm32_init", "estimator_limits_load", "delivery_tolerance_load",
                     "control_init", "control_command_temperature", "control_step"):
            with self.subTest(call=name):
                self.assertGreater(FINDINGS["call_steps"].get(name, 0), 0,
                                   "the run reported no instruction count for %s" % name)

    def test_the_dearest_call_costs_a_fraction_of_the_budget(self):
        name, cost = max(FINDINGS["call_steps"].items(), key=lambda item: item[1])
        self.assertLessEqual(
            cost * STEP_BUDGET_HEADROOM, STEP_BUDGET,
            "%s took %d instructions; with %dx headroom that needs a budget of %d, and "
            "STEP_BUDGET is %d" % (name, cost, STEP_BUDGET_HEADROOM,
                                   cost * STEP_BUDGET_HEADROOM, STEP_BUDGET))

    def test_the_budget_is_still_a_bound_a_runaway_call_meets(self):
        self.assertLess(STEP_BUDGET, 100 * max(FINDINGS["call_steps"].values()),
                        "the budget is so far above any call's cost that a call that never "
                        "returns would take minutes of core time to be reported")


if __name__ == "__main__":
    unittest.main()
