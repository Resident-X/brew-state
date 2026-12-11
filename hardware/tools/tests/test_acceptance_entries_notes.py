"""The hardware notes and the generator's tracked files held to what the acceptance-entry generator does, with no KiCad run."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import acceptance_entries  # noqa: E402

HARDWARE = os.path.dirname(TOOLS)


UNIT_READS = {
    "paths": [
        "hardware/README.md",
        "hardware/sunbeam-em7000/main-board/acceptance-reasons.yaml",
    ],
    "tools": [
        "python",
    ],
}


class TheNotesAndThePaths(unittest.TestCase):
    def notes(self) -> str:
        with open(os.path.join(HARDWARE, "README.md"), encoding="utf-8") as handle:
            text = handle.read()
        start = text.index("## The acceptance-entry generator")
        return text[start:text.index("\n## ", start + 1)]

    def test_the_notes_describe_the_command_its_inputs_outputs_table_and_every_option(self):
        # SOL-BOARD-METHOD-SCRIPTED-LAYOUT-TOOLS-ARE-TRACKED-AND-REUSED-BY-THE-NEXT-BOARD.C11: Each tool in this set has a test that runs it on a synthetic design built by the test, and the hardware notes describe each tool's command, its inputs, the board folder table it reads and the manual step of fetching an assembler's library footprints. Checked by reading the hardware notes against the list of tools clause by clause. This does not apply to the fetch of an assembler's library footprints, which stays a documented manual step.
        notes = self.notes()
        self.assertIn("python3 hardware/tools/acceptance_entries.py", notes)
        for needed in ("Inputs", "Output", "acceptance-reasons.yaml", "workmanship-acceptance.yaml", "refuses", "PyYAML"):
            self.assertIn(needed, notes)
        done = subprocess.run([sys.executable, os.path.join(TOOLS, "acceptance_entries.py"), "--help"], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        options = set(re.findall(r"--[a-z][a-z-]+", done.stdout)) - {"--help"}
        self.assertTrue(options)
        self.assertEqual(sorted(option for option in options if option not in notes), [], "an option the notes do not name")
        self.assertTrue(os.path.isfile(os.path.join(HARDWARE, "sunbeam-em7000", "main-board", "acceptance-reasons.yaml")))

    def test_the_main_boards_table_is_read_by_the_generator_and_every_kind_has_its_reasons(self):
        # SOL-BOARD-METHOD-SCRIPTED-LAYOUT-TOOLS-ARE-TRACKED-AND-REUSED-BY-THE-NEXT-BOARD.C9: Over a synthetic board and check log, every entry the generator writes, with its reason taken from the board's table by net kind, is accepted by the pre-order check, which then no longer reports the entry's line as failing. Tests cover each net kind in the table and a net kind missing from the table, which the generator refuses by name. This does not cover the reasons themselves, which each board's table holds.
        # Only the table's form is read here, since a test names no real board's nets; the table is held to what the tool reads.
        import datetime
        table = acceptance_entries.Table(os.path.join(HARDWARE, "sunbeam-em7000", "main-board", "acceptance-reasons.yaml"),
                                         datetime.date.today())
        self.assertGreaterEqual(len(table.kinds), 1)
        for kind in table.kinds:
            self.assertTrue({"workmanship_pad_corner", "workmanship_pad_entry", "workmanship_detour"} <= set(kind["reasons"]), kind["kind"])

    def test_the_tool_holds_no_path_fixed_to_one_machine(self):
        # SOL-BOARD-METHOD-SCRIPTED-LAYOUT-TOOLS-ARE-TRACKED-AND-REUSED-BY-THE-NEXT-BOARD.C12: Each tracked layout tool that needs KiCad's scripting interface runs it in the interpreter named by a documented environment variable, and the tool and its tests fail naming that variable when it is unset or names nothing runnable. The silkscreen command names the missing package when numpy, shapely or Pillow is not installed. No tool holds a path fixed to one machine: every tool, interpreter and board path is an argument or an environment variable. Tests cover the variable unset, the variable naming a missing file, a missing package and a path given as an argument, in text and in JSON.
        fixed = re.compile(r"(/Users/|/home/[a-z]|/Applications/|/opt/homebrew|/usr/local/|/Library/|[A-Za-z]:\\|\bProgram Files\b)")
        for path in (os.path.join(TOOLS, "acceptance_entries.py"),
                     os.path.join(HARDWARE, "sunbeam-em7000", "main-board", "acceptance-reasons.yaml")):
            with self.subTest(file=os.path.basename(path)):
                with open(path, encoding="utf-8") as handle:
                    self.assertEqual([l.strip() for l in handle if fixed.search(l)], [])

    def test_the_tool_needs_no_kicad_scripting_interpreter_and_runs_without_the_variable(self):
        # SOL-BOARD-METHOD-SCRIPTED-LAYOUT-TOOLS-ARE-TRACKED-AND-REUSED-BY-THE-NEXT-BOARD.C12: Each tracked layout tool that needs KiCad's scripting interface runs it in the interpreter named by a documented environment variable, and the tool and its tests fail naming that variable when it is unset or names nothing runnable. The silkscreen command names the missing package when numpy, shapely or Pillow is not installed. No tool holds a path fixed to one machine: every tool, interpreter and board path is an argument or an environment variable. Tests cover the variable unset, the variable naming a missing file, a missing package and a path given as an argument, in text and in JSON.
        env = {k: v for k, v in os.environ.items() if k not in ("KICAD_PYTHON", "KICAD_CLI")}
        done = subprocess.run([sys.executable, os.path.join(TOOLS, "acceptance_entries.py"), "--help"], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("kicad-python", done.stdout)


if __name__ == "__main__":
    unittest.main()
