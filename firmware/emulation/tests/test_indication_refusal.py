"""The target artefact does not enter its control path with an indication table
its loader refuses.

The artefact is started from reset twice (indication_refusal.py drives it):
once as built, and once with one byte of the table it carries seeded so the
indication loader refuses it. The start as built is the control: it shows the
run reaches the control path at all, so the seeded start not reaching it is the
table's doing and not the harness's.
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import run_indication_refusal as runner  # noqa: E402

FINDINGS = {}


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


class _RunsTheRefusal:
    """What a class that reads the run starts from: the run, made once for the
    process by the first such class to start and shared by the rest, never for
    the module as a whole. It holds no test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not FINDINGS:
            FINDINGS.update(runner.run())


class TheTargetDoesNotEnterItsControlPathWithARefusedTable(_RunsTheRefusal, unittest.TestCase):
    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_the_target_started_with_the_table_it_carries_enters_the_control_path(self):
        shipped = FINDINGS["shipped"]
        self.assertTrue(shipped["reached"], shipped)
        self.assertEqual("control_init", shipped["at"].split()[0])
        self.assertNotIn("seeded", shipped)

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_the_target_started_with_a_refused_table_halts_in_main_before_the_control_path(self):
        seeded = FINDINGS["seeded"]
        offset, byte = FINDINGS["seed"]
        self.assertEqual((offset, byte), seeded["seeded"], "the seeded byte did not land")
        self.assertFalse(seeded["reached"], seeded)
        self.assertEqual("main", seeded["at"].split()[0], seeded)
        # It ran past twice the time the start as built took to get there.
        self.assertGreaterEqual(seeded["virtual_s"], FINDINGS["budget_s"])
        self.assertGreater(FINDINGS["budget_s"], 2.0 * FINDINGS["shipped"]["virtual_s"])

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_the_seed_is_refused_rather_than_written_against_a_table_without_its_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "indication.declaration")
            with open(path, "wb") as handle:
                handle.write(b"entry.ready.rank = 3\nentry.load-draws-while-off.rank = 5\n")
            with self.assertRaises(runner.SeedError):
                runner.seed(path)
            with open(path, "wb") as handle:
                handle.write(runner.SEEDED_LINE + runner.SHARED_WITH)
            offset, byte = runner.seed(path)
            self.assertEqual(ord("5"), byte)
            self.assertEqual(ord("2"), (runner.SEEDED_LINE + runner.SHARED_WITH)[offset])


if __name__ == "__main__":
    unittest.main()
