#!/usr/bin/env python3
"""The circuit proof check, run on throwaway boards with stand-ins for KiCad and ngspice.

The stand-in `kicad-cli` copies the netlist a fixture holds beside the schematic to where it is asked to write
one; the stand-in `ngspice` writes the log from the deck's own `* OUT` lines and exits with its `* EXIT` line, so
every verdict comes from the check's reading of decks, logs and netlists and not from either tool.
"""

from __future__ import annotations

import contextlib
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import circuit_proof_check  # noqa: E402

FAKE_KICAD = """#!/usr/bin/env python3
import shutil, sys
args = sys.argv[1:]
schematic = args[-1]
target = args[args.index("-o") + 1]
shutil.copy(schematic + ".netlist.xml", target)
"""

FAKE_NGSPICE = """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
deck = args[args.index("-b") + 1]
log = args[args.index("-o") + 1]
status = 0
out = []
for line in open(deck):
    if line.startswith("* OUT "):
        out.append(line[6:])
    if line.startswith("* EXIT "):
        status = int(line[7:])
open(log, "w").write("".join(out))
sys.exit(status)
"""

CONDITIONS = "schematic: b.kicad_sch\ntolerance: 0.001\nnot_decks: []\nvalue_differs: []\n"


UNIT_READS = {
    "paths": [
        "taskfiles/hardware.yml",
        ".github/workflows/nightly-verify.yml",
        "Taskfile.yml",
        "hardware/sunbeam-em7000/main-board/circuit-proof.md",
    ],
    "tools": [
        "python",
    ],
}


def netlist(parts: dict) -> str:
    rows = ""
    for ref, (value, dnp) in parts.items():
        # A part held back as KiCad's own attribute writes it (an empty `dnp` property), or by the `dnp` field some sheets use.
        flag = '<property name="dnp"/>' if dnp == "attribute" else ""
        field = '<field name="dnp">true</field>' if dnp is True else ""
        rows += f'<comp ref="{ref}"><value>{value}</value><fields>{field}</fields>{flag}</comp>'
    return f"<export><components>{rows}</components></export>"


class Project:
    """A board folder with a deck, its log, a conditions file and the stand-in tools."""

    def __init__(self, parts=None, deck=None, log="t = 1.0e-3\n", conditions=CONDITIONS):
        self.dir = tempfile.TemporaryDirectory()
        root = self.dir.name
        self.board = os.path.join(root, "board")
        self.folder = os.path.join(self.board, "circuit-proof")
        os.makedirs(self.folder)
        self.write(os.path.join(self.board, "b.kicad_sch"), "")
        self.write(os.path.join(self.board, "b.kicad_sch.netlist.xml"), netlist(parts or {"R101": ("10k", False), "C201": ("100 nF", False)}))
        self.write(os.path.join(self.folder, "a.cir"), deck if deck is not None else "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n")
        if log is not None:
            self.write(os.path.join(self.folder, "a.log"), log)
        self.write(os.path.join(self.folder, circuit_proof_check.CONDITIONS), conditions)
        self.kicad = self.tool("kicad-cli", FAKE_KICAD)
        self.ngspice = self.tool("ngspice", FAKE_NGSPICE)

    def write(self, path: str, text: str):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def tool(self, name: str, text: str) -> str:
        path = os.path.join(self.dir.name, name)
        self.write(path, text.replace("#!/usr/bin/env python3", f"#!{sys.executable}"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def run(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--board", self.board, "--kicad-cli", self.kicad, "--ngspice", self.ngspice, *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = circuit_proof_check.main(argv)
        return status, out.getvalue(), err.getvalue()

    def close(self):
        self.dir.cleanup()


class CircuitProofCheck(unittest.TestCase):
    def project(self, **kwargs) -> Project:
        project = Project(**kwargs)
        self.addCleanup(project.close)
        return project

    def assertFails(self, project: Project, *needles: str):
        status, out, _ = project.run()
        self.assertEqual(1, status, out)
        self.assertIn("| FAIL", out)
        for needle in needles:
            self.assertIn(needle, out)

    def test_a_board_whose_decks_match_its_schematic_and_its_logs_passes(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        status, out, _ = self.project().run()
        self.assertEqual(0, status, out)
        self.assertIn("| 1 deck(s) | PASS", out)

    def test_a_deck_value_that_differs_from_the_schematic_fails_naming_deck_line_and_part(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(deck="R101 in out 12k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"),
                         "a.cir:1 R101: the deck has 12k and the schematic has 10k")

    def test_a_spice_suffix_and_a_schematic_unit_text_are_read_as_the_same_number(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        parts = {"R101": ("1 Meg", False), "C201": ("4.7 uF", False)}
        status, out, _ = self.project(parts=parts, deck="R101 a b 1Meg\nC201 b 0 4.7u\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n").run()
        self.assertEqual(0, status, out)
        # Milli and mega differ: the deck's `1M` is a milliohm.
        self.assertFails(self.project(parts=parts, deck="R101 a b 1M\nC201 b 0 4.7u\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"), "R101: the deck has 1M")

    def test_a_deck_part_the_schematic_lacks_fails(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(deck="R999 in out 10k\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"), "a.cir:1 R999: the schematic has no such part")

    def test_a_deck_part_the_board_does_not_fit_fails(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(parts={"R101": ("10k", True), "C201": ("100 nF", False)}), "R101: the board does not fit this part")

    def test_a_part_flagged_do_not_populate_by_kicads_own_attribute_fails_as_the_field_form_does(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(parts={"R101": ("10k", "attribute"), "C201": ("100 nF", False)}), "R101: the board does not fit this part")

    def test_an_indented_or_lower_case_deck_line_is_held_to_the_schematic_too(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(deck="  r101 in out 12k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"), "a.cir:1 R101: the deck has 12k")

    def test_a_capacitor_fitted_at_a_resistors_position_is_held_to_that_position_and_a_parts_own_resistance_to_none(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        parts = {"R202": ("10n", False), "C201": ("100 nF", False)}
        deck = "CR202 out 0 %s\nC201 out esr 100n\nRC201 esr 0 10m\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"
        status, out, _ = self.project(parts=parts, deck=deck % "10n").run()
        self.assertEqual(0, status, out)
        self.assertFails(self.project(parts=parts, deck=deck % "22n"), "a.cir:1 R202: the deck has 22n and the schematic has 10n")
        self.assertFails(self.project(parts={"C201": ("100 nF", False)}, deck=deck % "10n"), "a.cir:1 R202: the schematic has no such part")

    def test_a_schematic_value_that_is_not_a_number_fails_instead_of_passing_unchecked(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        self.assertFails(self.project(parts={"R101": ("DNP", False), "C201": ("100 nF", False)}), "cannot compare the deck's '10k' with the schematic's 'DNP'")

    def test_a_deliberate_difference_is_allowed_only_at_its_listed_value_and_only_while_needed(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C1: A deck's resistor and capacitor values are held to the board's schematic
        listed = CONDITIONS.replace("value_differs: []", "value_differs:\n  - {ref: C201, deck: a.cir, value: 126n, reason: worst-case tolerance}")
        deck = "R101 in out 10k\nC201 out 0 126n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n"
        status, out, _ = self.project(deck=deck, conditions=listed).run()
        self.assertEqual(0, status, out)
        # The deck drifts from the listed value.
        self.assertFails(self.project(deck=deck.replace("126n", "130n"), conditions=listed), "the conditions file says 126n but the deck has 130n")
        # The deck returns to the schematic's value, so the listing is stale.
        self.assertFails(self.project(conditions=listed), "so the listing is not needed")
        # The listing names a deck line that does not exist.
        gone = listed.replace("ref: C201", "ref: C202")
        self.assertFails(self.project(conditions=gone), "value_differs lists C202 in a.cir, which the deck has no line for")

    def test_a_measurement_that_moves_beyond_the_tolerance_fails_and_one_within_it_passes(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        close = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0005e-3\n"
        status, out, _ = self.project(deck=close).run()
        self.assertEqual(0, status, out)
        far = close.replace("1.0005e-3", "1.01e-3")
        self.assertFails(self.project(deck=far), "t was 1.0e-3 in the committed log and is 1.01e-3 now")

    def test_a_measurement_only_one_side_holds_fails(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        extra = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n.meas tran u find v(out) at=2\n* OUT u = 5\n"
        self.assertFails(self.project(deck=extra), "the run printed u = 5 and the committed log has no such line")
        declared_only = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n.meas tran v find v(out) at=2\n* OUT t = 1.0e-3\n"
        self.assertFails(self.project(deck=declared_only, log="t = 1.0e-3\nv = 2\n"), "the run printed no line for v and the committed log has v = 2")

    def test_a_non_numeric_measurement_is_compared_as_text(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        deck = "R101 in out 10k\nC201 out 0 100n\n.meas tran mode find v(out) at=1\n* OUT mode = low\n"
        status, out, _ = self.project(deck=deck, log="mode = low\n").run()
        self.assertEqual(0, status, out)
        self.assertFails(self.project(deck=deck, log="mode = high\n"), "mode was high in the committed log and is low now")

    def test_only_the_measurements_a_deck_declares_are_compared_and_other_simulator_lines_are_ignored(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        deck = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n* OUT stack = 0\n"
        status, out, _ = self.project(deck=deck).run()
        self.assertEqual(0, status, out)
        control = "R101 in out 10k\nC201 out 0 100n\n.control\nrun\nmeas tran t find v(out) at=1\n.endc\n* OUT t = 1.0e-3\n"
        status, out, _ = self.project(deck=control).run()
        self.assertEqual(0, status, out)
        printed = "R101 in out 10k\nC201 out 0 100n\n.control\nrun\nlet t = v(out)\nprint t\n.endc\n* OUT t = 1.0e-3\n* OUT noise = 7\n"
        status, out, _ = self.project(deck=printed).run()
        self.assertEqual(0, status, out)

    def test_a_deck_given_its_own_tolerance_is_held_to_it_and_a_listing_that_names_no_deck_fails(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        deck = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.01e-3\n"
        own = CONDITIONS.replace("value_differs: []", "value_differs: []\ntolerances:\n  - {deck: a.cir, tolerance: 0.02, reason: sensitive to the machine}")
        status, out, _ = self.project(deck=deck, conditions=own).run()
        self.assertEqual(0, status, out)
        self.assertFails(self.project(deck=deck.replace("1.01e-3", "1.05e-3"), conditions=own), "t was 1.0e-3 in the committed log and is 1.05e-3 now")
        stray = own.replace("deck: a.cir", "deck: b.cir")
        self.assertFails(self.project(conditions=stray), "tolerances lists b.cir, which is not a deck of this folder")
        blank = own.replace("reason: sensitive to the machine", "reason: ' '")
        self.assertEqual(2, self.project(conditions=blank).run()[0])

    def test_a_deck_with_no_committed_log_or_no_measurement_at_all_fails(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        self.assertFails(self.project(log=None), "a.cir: no committed log a.log")
        self.assertFails(self.project(deck="R101 in out 10k\nC201 out 0 100n\n", log="nothing here\n"), "declares no measurement, so nothing could be compared")
        unreached = "R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n.meas tran never find v(out) at=9\n* OUT t = 1.0e-3\n"
        status, out, _ = self.project(deck=unreached).run()
        self.assertEqual(0, status, out)
        self.assertFails(self.project(deck="R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n", log="nothing\n"), "holds a line for any of t, so nothing was compared")

    def test_a_run_that_exits_non_zero_fails_whatever_it_printed(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        self.assertFails(self.project(deck="R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* OUT t = 1.0e-3\n* EXIT 3\n"), "a.cir: ngspice exited 3")

    def test_a_deck_that_never_finishes_fails_after_the_limit_instead_of_stalling_the_gate(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        project = self.project(deck="R101 in out 10k\nC201 out 0 100n\n.meas tran t find v(out) at=1\n* HANG\n* OUT t = 1.0e-3\n")
        project.ngspice = project.tool("slow-ngspice", FAKE_NGSPICE.replace("status = 0", "import time\nstatus = 0\nif any(l.startswith('* HANG') for l in open(deck)): time.sleep(30)"))
        status, out, _ = project.run("--deck-timeout", "1")
        self.assertEqual(1, status, out)
        self.assertIn("a.cir: ngspice did not finish within 1 s", out)

    def test_a_file_listed_as_not_a_deck_is_neither_compared_nor_run(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        project = self.project(conditions=CONDITIONS.replace("not_decks: []", "not_decks: [export.cir]"))
        project.write(os.path.join(project.folder, "export.cir"), "R999 x y 1\n* EXIT 9\n")
        status, out, _ = project.run()
        self.assertEqual(0, status, out)
        self.assertIn("| 1 deck(s) | PASS", out)

    def test_the_committed_folder_is_left_as_it_was_found(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C2: Every simulation deck's measurements are held to the committed result
        project = self.project()
        before = sorted(os.listdir(project.folder))
        project.run()
        self.assertEqual(before, sorted(os.listdir(project.folder)))

    def test_a_missing_tool_a_missing_board_and_a_bad_conditions_file_are_refused_not_failed(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C3: The nightly complete verification runs the circuit proof check and the build round does not
        project = self.project()
        status, _, err = project.run("--ngspice", os.path.join(project.dir.name, "absent"))
        self.assertEqual(2, status)
        self.assertIn("is not installed or not on PATH", err)
        bad = self.project(conditions=CONDITIONS + "surprise: 1\n")
        status, _, err = bad.run()
        self.assertEqual(2, status)
        self.assertIn("unknown key(s): surprise", err)
        nothing = self.project(conditions="schematic: absent.kicad_sch\n")
        status, _, err = nothing.run()
        self.assertEqual(2, status)
        self.assertIn("absent.kicad_sch does not exist", err)
        empty_reason = self.project(conditions=CONDITIONS.replace("value_differs: []", "value_differs:\n  - {ref: C201, deck: a.cir, value: 126n, reason: ' '}"))
        self.assertEqual(2, empty_reason.run()[0])

    def test_a_board_is_found_from_the_files_git_tracks_and_a_repository_with_none_is_refused(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C3: The nightly complete verification runs the circuit proof check and the build round does not
        project = self.project()
        root = project.dir.name
        subprocess.run(["git", "init", "-q", root], check=True)
        out, err = io.StringIO(), io.StringIO()
        argv = ["--root", root, "--kicad-cli", project.kicad, "--ngspice", project.ngspice]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(2, circuit_proof_check.main(argv))
        self.assertIn("no tracked board has a circuit-proof/proof-conditions.yaml", err.getvalue())
        subprocess.run(["git", "-C", root, "add", "board/circuit-proof/proof-conditions.yaml"], check=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, circuit_proof_check.main(argv))
        self.assertIn("PASS", out.getvalue())


class Declaration(unittest.TestCase):
    """The task, the single declaration of the complete verification and the hosted runner."""

    ROOT = os.path.dirname(os.path.dirname(TOOLS))

    def read(self, path: str) -> str:
        with open(os.path.join(self.ROOT, path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_complete_verification_declares_the_check_and_the_build_round_does_not_run_it(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C3: The nightly complete verification runs the circuit proof check and the build round does not
        taskfile = self.read("Taskfile.yml") + "\n" + self.read("taskfiles/hardware.yml")
        verify = taskfile[taskfile.index("  fw:verify:"): taskfile.index("  fw:verify:") + taskfile[taskfile.index("  fw:verify:"):].index("\n\n")]
        self.assertIn("--gate sim:circuit-proof ", verify)
        self.assertIn("circuit_proof_check.py", taskfile[taskfile.index("  sim:circuit-proof:"):])
        round_gate = taskfile[taskfile.index("  check:round:"): taskfile.index("  check:round:") + taskfile[taskfile.index("  check:round:"):].index("\n\n")]
        self.assertNotIn("circuit-proof", round_gate.split("desc:", 1)[1].split("\n", 1)[1])

    def test_the_hosted_runner_builds_ngspice_at_a_held_version_from_a_checked_archive_and_reads_it_back(self):
        # SOL-HW-CIRCUIT-PROOF-HELD-TO-THE-BOARD-NIGHTLY.C3: The nightly complete verification runs the circuit proof check and the build round does not
        workflow = self.read(".github/workflows/nightly-verify.yml")
        gates = workflow[workflow.index("  gates:"): workflow.index("  host-build-macos:")]
        start = gates.index("- name: Build ngspice from its release source")
        step = gates[start: gates.index("\n      - name:", start + 10)]
        self.assertRegex(step, r'NGSPICE_VERSION: "47"')
        self.assertRegex(step, r'NGSPICE_SHA256: "[0-9a-f]{64}"')
        self.assertLess(step.index("sha256sum -c"), step.index("tar -xzf"))
        self.assertIn('"ngspice-${NGSPICE_VERSION}"', step)
        self.assertLess(start, gates.index("task fw:verify"))
        # The committed logs were written by this version: the notes name it too.
        self.assertIn("ngspice 47", self.read("hardware/sunbeam-em7000/main-board/circuit-proof.md"))


if __name__ == "__main__":
    unittest.main()
