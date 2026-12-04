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
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import build_environments  # noqa: E402

PROJECT = os.path.dirname(TOOLS)
SEAM = os.path.join(PROJECT, "src", "hw", "stm32")

#: The selected part, STMicroelectronics' name for it in the 100-lead LQFP
#: package with 2 Mbyte of flash.
PART = "stm32h743vit6"
FLASH_BYTES = 2 * 1024 * 1024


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

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_seam_implementation_includes_only_the_selected_familys_device_header(self):
        included = {}
        for name in sorted(os.listdir(SEAM)):
            for header in re.findall(r'^\s*#\s*include\s*[<"](stm32\w*\.h)[>"]', read(SEAM, name), re.MULTILINE):
                if header != "hw_stm32.h":
                    included.setdefault(name, set()).add(header)

        self.assertEqual(
            {"hw_stm32.c": {"stm32h7xx_hal.h"}, "hw_stm32_vectors.c": {"stm32h7xx_hal.h"}}, included
        )

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_vector_source_names_the_selected_parts_startup_file_and_vectors(self):
        source = read(SEAM, "hw_stm32_vectors.c")
        listed = re.findall(r"^\s*X\((\w+)\)", source, re.MULTILINE)

        self.assertEqual(["startup_stm32h743xx.s"], re.findall(r"startup_\w+\.s", source))
        # The startup file gives 148 handler names a weak default; SysTick has a
        # handler of its own and every other one is listed once.
        self.assertEqual(147, len(listed))
        self.assertEqual(147, len(set(listed)))
        self.assertNotIn("SysTick_Handler", listed)
        self.assertIn("void SysTick_Handler(void)", source)
        for vector in ("PVD_AVD_IRQHandler", "FDCAN1_IT0_IRQHandler", "ADC3_IRQHandler",
                       "DMAMUX1_OVR_IRQHandler", "WAKEUP_PIN_IRQHandler"):
            self.assertIn(vector, listed)

    # SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C1: The target environment's board definition, the seam implementation's device header, and that implementation's interrupt vector and startup source name the part the controller selection records, and the target environment builds an image for it. The environment's comment no longer says the family is nominated for a pre-hardware build. Out of scope: the emulated machine, which the emulation leaf carries; the clock tree.
    def test_the_target_configuration_no_longer_calls_the_family_nominated(self):
        configuration = read(PROJECT, "platformio.ini")

        self.assertNotIn("nominated", configuration.lower())
        self.assertIn("STM32H743VIT6", configuration)


if __name__ == "__main__":
    unittest.main()
