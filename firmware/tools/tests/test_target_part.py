"""The target build and the seam behind it name the controller the machine is built on.

The part is written out here, as the controller selection records it, rather
than read from the hardware tree: the host tier reads only the paths the build
round declares for it, and the part record is not among them.

That the target environment builds an image is established by `task fw:build`,
which builds it; what is held here is what that image is built from.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import build_environments  # noqa: E402
from vendor_symbols import strip_comments_and_strings  # noqa: E402

PROJECT = os.path.dirname(TOOLS)
SEAM = os.path.join(PROJECT, "src", "hw", "stm32")

#: The selected part, STMicroelectronics' name for it in the 100-lead LQFP
#: package with 2 Mbyte of flash.
PART = "stm32h743vit6"
FLASH_BYTES = 2 * 1024 * 1024


#: What follows a name that C source changes in place: assignment, plain or
#: compound, and a trailing increment or decrement.
CHANGES = r"\s*(?:\+\+|--|(?:<<|>>|[-+*/%&|^])?=(?!=))"


UNIT_READS = {
    "paths": ["docs/sunbeam-em7000/converter-resolution-and-settling.json", "firmware/platformio.ini", "firmware/boards/genericSTM32H743VIT6.json", "firmware/src/hw/stm32/"],
    "tools": ["python"],
}


def writes(name: str) -> str:
    """A pattern for every way C source changes what `name` holds: assignment,
    plain or compound, and increment or decrement on either side of it.
    """
    word = r"\b%s\b" % re.escape(name)
    return r"(?:\+\+|--)\s*(?:\w+(?:\.|->))*%s|%s%s" % (word, word, CHANGES)


#: A preprocessor definition naming a part or part family of the maker's.
DEVICE_DEFINE = re.compile(r"-D\s*(STM32[A-Z]\w*(?:=\S*)?)")


def substitutions(environment, definition) -> list:
    """What a target environment sets of its own that could swap the part or its
    memory map out from under the board definition: any `board_build.*` option or
    device definition the definition does not itself carry with that value.
    """
    build = definition["build"]
    carried = set(DEVICE_DEFINE.findall(build["extra_flags"]))
    found = []
    for option in sorted(environment.options):
        value = environment.get(option)
        if option.startswith("board_build."):
            if build.get(option[len("board_build."):]) != value:
                found.append("%s = %s" % (option, value))
        else:
            found += ["%s: -D%s" % (option, define)
                      for define in DEVICE_DEFINE.findall(value) if define not in carried]
    return found


def read(*parts: str) -> str:
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


class TheTargetNamesTheSelectedPart(unittest.TestCase):
    def targets(self):
        targets = [e for e in build_environments.load(PROJECT) if not e.is_host]
        self.assertIn("stm32", [e.name for e in targets])
        return targets

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_every_target_environment_builds_for_a_tracked_definition_of_the_selected_part(self):
        for environment in self.targets():
            with self.subTest(environment=environment.name):
                board = environment.get("board").strip()
                definition = json.loads(read(PROJECT, "boards", f"{board}.json"))

                self.assertEqual(PART, definition["build"]["mcu"])
                self.assertEqual("cortex-m7", definition["build"]["cpu"])
                self.assertEqual("STM32H743xx", definition["build"]["product_line"])
                self.assertIn("-DSTM32H743xx", definition["build"]["extra_flags"].split())
                self.assertEqual(FLASH_BYTES, definition["upload"]["maximum_size"])
                self.assertEqual([], substitutions(environment, definition))

    # Puts build files to the reading above that swap the part or its memory map
    # from an environment, and ones that only repeat what the definition says.
    def test_an_environment_overriding_the_board_definition_is_seen(self):
        definition = {"build": {"mcu": "stm32h743vit6", "extra_flags": "-DSTM32H7 -DSTM32H743xx"}}
        for lines, expected in (
                ("board_build.mcu = stm32h750vbt6", 1),
                ("board_build.ldscript = other.ld", 1),
                ("board_build.extra_flags = -DSTM32H750xx", 1),
                ("build_flags = -DSTM32H750xx", 1),
                ("build_flags = -D STM32F407xx -Wall", 1),
                ("build_src_flags = -DSTM32H743xx=0", 1),
                ("build_flags = ${base.build_flags} -DSTM32H753xx", 1),
                ("board_build.mcu = stm32h743vit6", 0),
                ("build_flags = -D STM32H743xx -DSTM32H7 -DUSE_HAL_DRIVER", 0)):
            with self.subTest(lines=lines), tempfile.TemporaryDirectory() as project:
                with open(os.path.join(project, "platformio.ini"), "w", encoding="utf-8") as ini:
                    ini.write("[base]\nbuild_flags = -Wall\n\n[env:board]\nplatform = ststm32\n"
                              "board = b\n%s\n" % lines)
                (environment,) = build_environments.load(project)
                self.assertEqual(expected, len(substitutions(environment, definition)))

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_seam_implementation_includes_only_the_selected_familys_device_header(self):
        included = {}
        for name in sorted(os.listdir(SEAM)):
            for header in re.findall(r'^\s*#\s*include\s*[<"](stm32\w*\.h)[>"]', read(SEAM, name), re.MULTILINE):
                if header != "hw_stm32.h":
                    included.setdefault(name, set()).add(header)

        self.assertEqual(
            {"hw_stm32.c": {"stm32h7xx_hal.h"}, "hw_stm32_vectors.c": {"stm32h7xx_hal.h"},
             "nv_store_flash.c": {"stm32h7xx_hal.h"}}, included
        )

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_vector_source_names_the_selected_parts_startup_file_and_vectors(self):
        source = read(SEAM, "hw_stm32_vectors.c")
        listed = re.findall(r"^\s*X\((\w+)\)", source, re.MULTILINE)

        self.assertEqual(["startup_stm32h743xx.s"], re.findall(r"startup_\w+\.s", source))
        # The startup file gives 148 handler names a weak default; SysTick has a
        # handler of its own, the mains measurement chip's data-ready line and
        # the zero-crossing line each have one in the seam's driver, and every
        # other one is listed once.
        self.assertEqual(145, len(listed))
        self.assertEqual(145, len(set(listed)))
        self.assertNotIn("SysTick_Handler", listed)
        self.assertIn("void SysTick_Handler(void)", source)
        self.assertNotIn("EXTI9_5_IRQHandler", listed)
        self.assertIn("void EXTI9_5_IRQHandler(void)", read(SEAM, "hw_stm32.c"))
        self.assertNotIn("EXTI15_10_IRQHandler", listed)
        self.assertIn("void EXTI15_10_IRQHandler(void)", read(SEAM, "hw_stm32.c"))
        for vector in ("PVD_AVD_IRQHandler", "FDCAN1_IT0_IRQHandler", "ADC3_IRQHandler",
                       "DMAMUX1_OVR_IRQHandler", "WAKEUP_PIN_IRQHandler"):
            self.assertIn(vector, listed)

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_target_configuration_no_longer_calls_the_family_nominated(self):
        configuration = read(PROJECT, "platformio.ini")

        self.assertNotIn("nominated", configuration.lower())
        self.assertIn("STM32H743VIT6", configuration)


class TheDriverConfiguresTheConverterTheScalingAssumes(unittest.TestCase):
    """The host tests drive the scaling unit alone, and the driver beside it can
    only be compiled for the target. What a count means is set in the driver, so
    those settings are read out of it and held to the scaling unit's figure.
    """

    def driver(self):
        return strip_comments_and_strings(read(SEAM, "hw_stm32.c"))

    def configured(self, field):
        driver = self.driver()
        self.assertEqual(
            1, len(re.findall(writes(field), driver)), "%s is not written exactly once" % field)
        values = re.findall(r"\b%s\s*=(?!=)\s*([^;]+);" % re.escape(field), driver)
        self.assertEqual(1, len(values), "%s is not configured exactly once" % field)
        return values[0].strip()

    def applied_late(self, driver):
        """The converter settings not written before the one call that applies
        them to the part.
        """
        late = []
        for structure, call in (
                (r"adc\.(?:Instance|Init\.\w+)", r"\bHAL_ADC_Init\(\s*&adc\s*\)"),
                (r"selection\.\w+", r"\bHAL_ADC_ConfigChannel\(\s*&adc\s*,\s*&selection\s*\)")):
            applied = [found.start() for found in re.finditer(call, driver)]
            self.assertEqual(1, len(applied), "%s is not made exactly once" % call)
            settings = list(re.finditer(r"\b(%s)\b%s" % (structure, CHANGES), driver))
            self.assertTrue(settings, "nothing is written that %s applies" % call)
            # The nearest function opening ahead of the call: a setting written
            # in some earlier function is not one this call is known to follow.
            opened = driver.rfind("\n{", 0, applied[0])
            late += [found.group(1) for found in settings
                     if not opened < found.start() < applied[0]]
        return late

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
    def test_the_configured_resolution_is_the_one_the_scalings_full_scale_belongs_to(self):
        declared = re.search(
            r"#define\s+ADC_FULL_SCALE_COUNTS\s+(\d+)\b", read(SEAM, "converter_scaling.h"))
        full_scale = int(declared.group(1))
        bits = full_scale.bit_length()

        self.assertEqual((1 << bits) - 1, full_scale)
        self.assertEqual("ADC_RESOLUTION_%dB" % bits, self.configured("adc.Init.Resolution"))

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
    def test_nothing_else_configured_changes_what_a_count_is_worth(self):
        for field, value in (
                ("adc.Init.LeftBitShift", "ADC_LEFTBITSHIFT_NONE"),
                ("adc.Init.OversamplingMode", "DISABLE"),
                ("adc.Init.ConversionDataManagement", "ADC_CONVERSIONDATA_DR"),
                ("selection.SingleDiff", "ADC_SINGLE_ENDED"),
                ("selection.OffsetNumber", "ADC_OFFSET_NONE")):
            with self.subTest(field=field):
                self.assertEqual(value, self.configured(field))

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
    # SOL-FW-CONVERTER-CALIBRATED-AND-SET-AS-ANALYSED.C5: Calibration and sampling changes stay behind the hardware seam and the closed loop still runs
    def test_the_sample_time_and_clock_are_supported_ones_and_the_recorded_ones(self):
        # The sample times and asynchronous prescalers the selected part's
        # converter offers. Which of them is configured is the converter
        # resolution and settling record's to state.
        supported = ["ADC_SAMPLETIME_%s" % cycles for cycles in (
            "1CYCLE_5", "2CYCLES_5", "8CYCLES_5", "16CYCLES_5", "32CYCLES_5",
            "64CYCLES_5", "387CYCLES_5", "810CYCLES_5")]
        prescalers = ["ADC_CLOCK_ASYNC_DIV%d" % division
                      for division in (1, 2, 4, 6, 8, 10, 12, 16, 32, 64, 128, 256)]
        settings = json.loads(read(
            PROJECT, "..", "docs", "sunbeam-em7000",
            "converter-resolution-and-settling.json"))["settings"]

        sample_time = self.configured("selection.SamplingTime")
        chosen = set(re.findall(r"\bADC_CLOCK_(?:A?SYNC)\w*", self.driver()))

        self.assertIn(sample_time, supported)
        self.assertEqual(settings["sampling_time_hal_name"], sample_time)
        self.assertLessEqual(chosen, set(prescalers))
        # Which revision gets which is observed by the emulation tier.
        self.assertEqual(
            {"ADC_CLOCK_ASYNC_DIV%d" % settings["prescaler_rev_%s" % revision]
             for revision in ("y", "v")}, chosen)

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
    def test_a_reading_is_the_converters_count_put_through_the_scaling_unit(self):
        body = re.search(
            r"\bhw_sensor_read\s*\([^)]*\)\s*\{(.*?)\n\}", self.driver(), re.DOTALL).group(1)

        self.assertRegex(body, r"\bcounts\s*=\s*HAL_ADC_GetValue\(&adc\)\s*;")
        self.assertRegex(body, r"\bconverter_counts_to_milli\(\s*counts\s*,\s*&reading\.value_milli\s*\)")
        self.assertEqual(1, len(re.findall(writes("counts"), body)))
        self.assertEqual([], re.findall(writes("value_milli"), body))
        # A count the unit refuses leaves the read before it is called valid.
        refused = list(re.finditer(
            r"\bif\s*\(\s*!\s*converter_counts_to_milli\([^()]*\)\s*\)\s*"
            r"\{\s*return\s+reading\s*;\s*\}", body))
        self.assertEqual(1, len(refused), "a refused count does not end the read")
        valid = [found.start() for found in re.finditer(r"\bHW_READING_VALID\b", body)]
        self.assertEqual(1, len(valid))
        self.assertLess(refused[0].end(), valid[0])

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
    def test_every_converter_setting_is_written_before_the_call_that_applies_it(self):
        self.assertEqual([], self.applied_late(self.driver()))

    # Holds the pattern the readings above search with to every form of a write.
    def test_every_way_of_changing_a_value_is_seen_as_a_write(self):
        for statement in (
                "v = 1;", "v += 1;", "v -= 1;", "v *= 2;", "v /= 2;", "v %= 2;", "v &= 2;",
                "v |= 2;", "v ^= 2;", "v <<= 4;", "v >>= 4;", "v++;", "v--;", "++v;", "--v;",
                "++reading.v;", "reading.v >>= 4;"):
            with self.subTest(statement=statement):
                self.assertEqual(1, len(re.findall(writes("v"), statement)))
        for statement in (
                "a == v;", "v == 1;", "v != 1;", "v <= 1;", "v >= 1;", "v < 1;", "v >> 4;",
                "f(&reading.v);", "a = v + 1;", "a = v - -1;"):
            with self.subTest(statement=statement):
                self.assertEqual([], re.findall(writes("v"), statement))


if __name__ == "__main__":
    unittest.main()
