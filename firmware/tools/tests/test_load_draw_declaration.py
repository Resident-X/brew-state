"""Tests for the check that reads the declared load-draw trip and carries it
into a build, and for the compile-time ceiling behind it.

Every refusal is put to the check on a declaration of its own, and the compiler
is asked of the control source with a header written by hand, so a build whose
header did not come from the check is refused too.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRMWARE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import check_load_draw_declaration as check  # noqa: E402

CC = os.environ.get("CC", "clang")

SHIPPED = os.path.join(FIRMWARE, "params", "load_draw.declaration")
SEEDED = os.path.join(TOOLS, "seeded", "load_draw_above_ceiling.declaration")
INCLUDE = os.path.join(FIRMWARE, "include")

UNIT_READS = {
    "paths": [
        "firmware/include/",
        "firmware/params/load_draw.declaration",
        "firmware/src/control/",
        "firmware/src/plant/thermoblock/",
        "firmware/tools/check_load_draw_declaration.py",
        "firmware/tools/pio_seam_checks.py",
        "firmware/tools/seeded/load_draw_above_ceiling.declaration",
        "taskfiles/firmware.yml",
    ],
    "tools": ["cc", "python"],
}

GOOD = "load-draw-trip = %s milli-a @estimated A figure for the test.\n"


def run(declaration, header=None):
    arguments = [sys.executable, os.path.join(TOOLS, "check_load_draw_declaration.py"),
                 "--include-dir", INCLUDE, "--declaration", declaration]
    if header:
        arguments += ["--header", header]
    return subprocess.run(arguments, capture_output=True, text=True, check=False, timeout=60)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TheDeclaredTripIsReadAndRefused(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name

    def declaration(self, text):
        path = os.path.join(self.directory, "load_draw.declaration")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_the_shipped_trip_is_50_ma_and_is_carried_into_a_header(self):
        header = os.path.join(self.directory, "generated", "load_draw_trip.h")
        result = run(SHIPPED, header)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("#define LOAD_DRAW_TRIP_MILLIAMPS 50\n", read(header))

        stamped = os.stat(header).st_mtime_ns
        self.assertEqual(run(SHIPPED, header).returncode, 0)
        self.assertEqual(os.stat(header).st_mtime_ns, stamped)

        report = run(SHIPPED)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("50 milli-a", report.stdout)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_lower_figure_is_taken_from_the_data_alone(self):
        header = os.path.join(self.directory, "load_draw_trip.h")
        for figure in ("1", "30", "49", "50"):
            with self.subTest(figure=figure):
                result = run(self.declaration(GOOD % figure), header)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("#define LOAD_DRAW_TRIP_MILLIAMPS %s\n" % figure, read(header))

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_figure_above_50_ma_is_refused_and_writes_no_header(self):
        header = os.path.join(self.directory, "load_draw_trip.h")
        for path in (SEEDED, self.declaration(GOOD % "100")):
            with self.subTest(path=path):
                result = run(path, header)
                self.assertEqual(result.returncode, 1)
                self.assertIn("above the 50 milli-a", result.stderr)
                self.assertFalse(os.path.exists(header))

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_declaration_that_states_no_usable_trip_is_refused(self):
        cases = {
            "nothing": ("# only a comment\n", "declared nowhere"),
            "twice": (GOOD % "40" + GOOD % "30", "declared 2 times"),
            "zero": (GOOD % "0", "counts no rise"),
            "negative": (GOOD % "-5", "not a whole number"),
            "fraction": (GOOD % "49.5", "not a whole number"),
            "unit": ("load-draw-trip = 50 amps @estimated Wrong unit.\n", "not a figure in"),
            "unnamed": ("load-draw-trop = 50 milli-a @estimated Misspelt.\n", "is not a"),
            "no origin": ("load-draw-trip = 50 milli-a\n", "needs an origin"),
            "unknown kind": ("load-draw-trip = 50 milli-a @guessed Somehow.\n", "needs an origin"),
            "no account": ("load-draw-trip = 50 milli-a @estimated\n", "needs an origin"),
        }
        for label, (text, said) in cases.items():
            with self.subTest(label):
                result = run(self.declaration(text))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(said, result.stderr)
        absent = run(os.path.join(self.directory, "absent.declaration"))
        self.assertEqual(absent.returncode, 2)
        self.assertIn("no declaration", absent.stderr)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_the_compiler_holds_the_compiled_figure_to_the_same_ceiling(self):
        for figure, admitted in ((30, True), (50, True), (51, False), (0, False)):
            with self.subTest(figure=figure):
                header = os.path.join(self.directory, "load_draw_trip.h")
                with open(header, "w", encoding="utf-8") as handle:
                    handle.write("#define LOAD_DRAW_TRIP_MILLIAMPS %d\n" % figure)
                result = subprocess.run(
                    [CC, "-std=c11", "-fsyntax-only", "-I", self.directory, "-I", INCLUDE,
                     "-I", os.path.join(FIRMWARE, "src", "control"),
                     "-I", os.path.join(FIRMWARE, "src", "plant", "thermoblock"),
                     os.path.join(FIRMWARE, "src", "control", "switch_on.c")],
                    capture_output=True, text=True, check=False, timeout=60)
                self.assertEqual(result.returncode == 0, admitted, result.stderr)
                if not admitted:
                    self.assertIn("above the ceiling", result.stderr)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_the_check_task_and_every_build_run_the_check_on_the_shipped_declaration(self):
        tasks = read(os.path.join(os.path.dirname(FIRMWARE), "taskfiles", "firmware.yml"))
        self.assertIn("python3 tools/check_load_draw_declaration.py --include-dir include "
                      "--declaration params/load_draw.declaration", tasks)
        built = read(os.path.join(TOOLS, "pio_seam_checks.py"))
        self.assertIn('"check_load_draw_declaration.py"', built)
        self.assertIn('"load_draw.declaration"', built)
        self.assertEqual(check.CEILING_MILLIAMPS, 50)


if __name__ == "__main__":
    unittest.main()
