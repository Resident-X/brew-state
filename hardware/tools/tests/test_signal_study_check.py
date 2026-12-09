#!/usr/bin/env python3
"""The signal study check, run on throwaway studies with a stand-in for the study's script.

A throwaway repository holds a board file, a `signal-study/` folder with a manifest pinning the board file, a conditions file,
a committed `figures.json`, and a stand-in `run_study.py` that writes figures worked out from the board file's own text, so
every verdict comes from the check's reading of manifests, conditions and figures and never from the real board or any tool.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import signal_study_check as check  # noqa: E402

C3 = ("The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a "
      "re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file "
      "or figure at fault.")
COMMIT = "0123456789abcdef0123456789abcdef01234567"

# The stand-in reads the pinned board file named in manifest.yaml and writes, as figures, the length of its text and what its
# `# scale` line says, so a changed board file changes a figure and a stand-in told to misbehave does.
STAND_IN = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
out = args[args.index("--out") + 1]
here = os.path.dirname(os.path.abspath(__file__))
mode = open(os.path.join(here, "mode")).read().strip()
if mode == "cannot":
    print("no simulator", file=sys.stderr); sys.exit(75)
if mode == "usage":
    print("usage: run_study.py: error: unrecognized arguments", file=sys.stderr); sys.exit(2)
if mode == "crash":
    print("Traceback: boom", file=sys.stderr); sys.exit(1)
board = open(os.path.join(here, "..", "board.kicad_pcb")).read()
if mode == "needs_helper":
    open(os.path.join(here, "..", "..", "tools", "helper.py")).read()
if mode == "copies_committed":
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "figures.json"), "w").write(open(os.path.join(here, "figures.json")).read()); sys.exit(0)
if mode == "reads_deck":
    open(os.path.join(here, "decks", "a.log")).read()
if mode == "reads_undeclared":
    open(os.path.join(here, "notes.txt")).read()
if mode == "reads_declared":
    open(os.path.join(here, "notes.txt")).read()
if mode == "reads_unpinned":
    open(os.path.join(here, "..", "unpinned.kicad_sch")).read()
figures = {"net.a.length_mm": float(len(board)), "net.a.delay_ns": 0.2500, "sck.h0.10.ring_v": 0.1000}
if mode == "drift":
    figures["net.a.delay_ns"] = 0.2600
    figures["sck.h0.10.ring_v"] = 0.1004
if mode == "extra":
    figures["net.b.length_mm"] = 1.0
if mode == "missing":
    del figures["net.a.delay_ns"]
if mode == "text":
    figures["net.a.delay_ns"] = "slow"
if mode == "empty":
    figures = {}
os.makedirs(out, exist_ok=True)
json.dump(figures, open(os.path.join(out, "figures.json"), "w"))
"""

BOARD = "(kicad_pcb (net 1))\n"
PROJECT = "(setup)\n"
CONDITIONS = "run: run_study.py\ntolerance: 0.001\nabsolute: 0.0001\ntolerances: []\ninputs:\n  - mode\n"


UNIT_READS = {
    "paths": [
        ".github/workflows/nightly-verify.yml",
        "Taskfile.yml",
        "taskfiles/hardware.yml",
    ],
    "tools": [
        "git",
        "python",
    ],
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Study:
    """A repository folder holding a board file and its signal study; `figures` are the committed figures."""

    def __init__(self, board=BOARD, figures=None, conditions=CONDITIONS, manifest=None):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name
        self.folder = os.path.join(self.root, "board", "signal-study")
        os.makedirs(self.folder)
        self.board_path = os.path.join(self.root, "board", "board.kicad_pcb")
        self.write(self.board_path, board)
        self.write(os.path.join(self.root, "board", "board.kicad_pro"), PROJECT)
        self.write(os.path.join(self.folder, "run_study.py"), STAND_IN)
        committed = figures if figures is not None else {"net.a.length_mm": float(len(BOARD)), "net.a.delay_ns": 0.25, "sck.h0.10.ring_v": 0.1}
        self.write(os.path.join(self.folder, "figures.json"), json.dumps(committed))
        self.write(os.path.join(self.folder, "mode"), "ok")
        self.write(os.path.join(self.folder, "conditions.yaml"), conditions)
        self.write(os.path.join(self.folder, "manifest.yaml"),
                   manifest if manifest is not None else f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n"
                   f"  - path: board/board.kicad_pro\n    sha256: {sha(PROJECT)}\n")

    def write(self, path, text):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def mode(self, name):
        self.write(os.path.join(self.folder, "mode"), name)

    def problems(self, manifest_only=False):
        return check.check_study(self.folder, manifest_only, [], self.root)

    def run(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = check.main(["--root", self.root, "--folder", self.folder, *args])
        return status, out.getvalue(), err.getvalue()

    def close(self):
        self.dir.cleanup()


class SignalStudyCheckTest(unittest.TestCase):
    def study(self, **kwargs):
        study = Study(**kwargs)
        self.addCleanup(study.close)
        return study

    def test_a_study_whose_board_files_and_figures_match_passes_and_says_so(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        self.assertEqual([], study.problems())
        status, out, _ = study.run("--ngspice", sys.executable, "--cc", sys.executable)
        self.assertEqual(0, status)
        self.assertIn("| PASS", out)
        self.assertIn("every figure re-runs to its committed value", out)

    def test_a_changed_board_file_fails_naming_the_file_and_both_hashes(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        changed = BOARD + "(segment (start 1 1))\n"
        study.write(study.board_path, changed)
        problems = study.problems(manifest_only=True)
        self.assertEqual(1, len(problems))
        self.assertIn("board.kicad_pcb", problems[0])
        self.assertIn(sha(changed), problems[0])
        self.assertIn(sha(BOARD), problems[0])
        self.assertIn(COMMIT[:8], problems[0])

    def test_a_single_changed_byte_in_a_pinned_file_is_enough(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.write(study.board_path, BOARD.replace("1", "2"))
        self.assertEqual(1, len(study.problems(manifest_only=True)))

    def test_the_manifest_only_check_runs_no_script_and_needs_no_tool(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.mode("crash")           # a re-run would fail; the manifest-only check never starts it
        status, out, err = study.run("--manifest-only", "--ngspice", "/no/such/ngspice", "--cc", "/no/such/cc")
        self.assertEqual((0, ""), (status, err))
        self.assertIn("matches its recorded hash", out)
        study.write(study.board_path, "(kicad_pcb (net 2))\n")
        status, out, _ = study.run("--manifest-only")
        self.assertEqual(1, status)
        self.assertIn("board.kicad_pcb", out)
        self.assertIn("FAIL", out)

    def test_a_pinned_file_that_is_missing_fails_naming_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        os.remove(study.board_path)
        problems = study.problems(manifest_only=True)
        self.assertEqual(1, len(problems))
        self.assertIn("board.kicad_pcb", problems[0])
        self.assertIn("does not exist", problems[0])

    def test_every_pinned_file_is_held_and_each_failure_names_its_own_file(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        second = "(setup)\n"
        manifest = (f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n"
                    f"  - path: board/board.kicad_pro\n    sha256: {sha(second)}\n")
        study = self.study(manifest=manifest)
        study.write(os.path.join(study.root, "board", "board.kicad_pro"), "(setup changed)\n")
        problems = study.problems(manifest_only=True)
        self.assertEqual(1, len(problems))
        self.assertIn("board.kicad_pro", problems[0])
        self.assertNotIn("board.kicad_pcb", problems[0])

    def test_a_missing_or_malformed_manifest_fails_instead_of_passing_unchecked(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        bad = {
            "not a mapping": "- just\n- a list\n",
            "no commit": f"inputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n",
            "short commit": f"commit: abc123\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n",
            "no inputs": f"commit: {COMMIT}\n",
            "empty inputs": f"commit: {COMMIT}\ninputs: []\n",
            "no hash": f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n",
            "upper case hash": f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD).upper()}\n",
            "short hash": f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: abcd\n",
            "listed twice": f"commit: {COMMIT}\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n",
            "unknown key": f"commit: {COMMIT}\nnote: x\ninputs:\n  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n",
            "unparseable": "commit: [unclosed\n",
        }
        for name, text in bad.items():
            with self.subTest(name):
                study = self.study(manifest=text)
                problems = study.problems(manifest_only=True)
                self.assertEqual(1, len(problems), problems)
                self.assertIn("manifest.yaml", problems[0])
        study = self.study()
        os.remove(os.path.join(study.folder, "manifest.yaml"))
        problems = study.problems(manifest_only=True)
        self.assertEqual(1, len(problems))
        self.assertIn("manifest.yaml", problems[0])

    def test_a_malformed_conditions_file_fails_naming_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        bad = {
            "unknown key": CONDITIONS + "speed: fast\n",
            "negative tolerance": "tolerance: -1\n",
            "text tolerance": "tolerance: loose\n",
            "a path as the script": "run: ../elsewhere.py\n",
            "entry without a reason": "tolerances:\n  - figure: 'sck.*'\n    tolerance: 0.1\n",
            "entry with a blank reason": "tolerances:\n  - figure: 'sck.*'\n    tolerance: 0.1\n    reason: '  '\n",
            "entry with a stray key": "tolerances:\n  - figure: 'sck.*'\n    tolerance: 0.1\n    reason: x\n    note: y\n",
            "not a mapping": "- a\n",
        }
        for name, text in bad.items():
            with self.subTest(name):
                study = self.study(conditions=text)
                problems = study.problems()
                self.assertEqual(1, len(problems), problems)
                self.assertIn("conditions.yaml", problems[0])

    def test_a_non_finite_or_negative_tolerance_anywhere_in_the_conditions_is_refused_so_no_figure_goes_unheld(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        entry = "tolerances:\n  - figure: 'sck.*'\n    tolerance: {tolerance}\n    absolute: {absolute}\n    reason: transient crossing\n"
        for value in (".nan", ".inf", "-.inf", "-1", "true"):
            for key in ("tolerance", "absolute"):
                with self.subTest(where="entry", key=key, value=value):
                    fields = {"tolerance": "0.005", "absolute": "0.001", key: value}
                    study = self.study(conditions=CONDITIONS.replace("tolerances: []\n", entry.format(**fields)))
                    study.mode("drift")
                    problems = study.problems()
                    self.assertEqual(1, len(problems), problems)
                    self.assertIn("conditions.yaml", problems[0])
                    self.assertIn(f"sck.* has a {key} that is not a finite non-negative number", problems[0])
            for key in ("timeout_s", "tolerance", "absolute"):
                with self.subTest(where="top level", key=key, value=value):
                    study = self.study(conditions=f"{key}: {value}\ninputs:\n  - mode\n")
                    problems = study.problems()
                    self.assertEqual(1, len(problems), problems)
                    self.assertIn(f"`{key}` must be a finite non-negative number", problems[0])
        finite = self.study(conditions=CONDITIONS.replace("tolerances: []\n", entry.format(tolerance="0", absolute="0")))
        self.assertEqual([], finite.problems())

    def test_a_figure_beyond_the_tolerance_fails_naming_the_figure_and_one_within_it_passes(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.mode("drift")           # net.a.delay_ns 0.25 -> 0.26 (4 percent); sck.h0.10.ring_v 0.1 -> 0.1004 (0.4 percent)
        problems = study.problems()
        self.assertEqual(2, len(problems), problems)       # both are further apart than 0.1 percent
        self.assertTrue(any(p.startswith("net.a.delay_ns:") for p in problems))
        self.assertTrue(any(p.startswith("sck.h0.10.ring_v:") for p in problems))
        # a tolerance that covers the small drift and not the large one lets exactly the small one through
        conditions = CONDITIONS.replace("tolerances: []", "tolerances:\n  - figure: 'sck.*'\n    tolerance: 0.005\n    reason: transient crossing\n")
        study = self.study(conditions=conditions)
        study.mode("drift")
        problems = study.problems()
        self.assertEqual(1, len(problems), problems)
        self.assertTrue(problems[0].startswith("net.a.delay_ns:"))
        self.assertIn("0.25", problems[0])
        self.assertIn("0.26", problems[0])

    def test_the_tolerance_is_relative_with_an_absolute_floor_and_its_edge_is_inclusive(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        conditions = {"tolerance": 0.01, "absolute": 0.5, "tolerances": []}
        self.assertEqual([], check.compare_figures({"x": 100.0}, {"x": 101.0}, conditions))          # exactly 1 percent of the larger? 1.0 <= 1.01
        self.assertEqual(1, len(check.compare_figures({"x": 100.0}, {"x": 102.5}, conditions)))     # 2.5 > 0.01 x 102.5
        self.assertEqual([], check.compare_figures({"x": 0.0}, {"x": 0.5}, conditions))              # inside the floor although relatively infinite
        self.assertEqual(1, len(check.compare_figures({"x": 0.0}, {"x": 0.51}, conditions)))
        self.assertEqual(1, len(check.compare_figures({"x": 100.0}, {"x": 98.0}, conditions)))      # below as well as above

    def test_a_figure_only_one_side_holds_or_that_is_not_a_number_fails_naming_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        for mode, name in (("extra", "net.b.length_mm"), ("missing", "net.a.delay_ns"), ("text", "net.a.delay_ns")):
            with self.subTest(mode):
                study = self.study()
                study.mode(mode)
                problems = study.problems()
                self.assertEqual(1, len(problems), problems)
                self.assertTrue(problems[0].startswith(name + ":"), problems)
        self.assertEqual(1, len(check.compare_figures({"x": True}, {"x": True}, {"tolerance": 1, "absolute": 1, "tolerances": []})))
        self.assertEqual(1, len(check.compare_figures({"x": float("nan")}, {"x": 1.0}, {"tolerance": 1, "absolute": 1, "tolerances": []})))

    def test_a_script_that_opens_a_board_file_the_manifest_does_not_pin_fails_naming_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.write(os.path.join(study.root, "board", "unpinned.kicad_sch"), "(kicad_sch)\n")
        study.mode("reads_unpinned")
        problems = study.problems()
        self.assertEqual(1, len(problems), problems)
        self.assertIn("unpinned.kicad_sch", problems[0])
        self.assertIn("manifest.yaml", problems[0])

    def test_a_tool_file_the_conditions_list_is_available_to_the_rerun_and_one_they_do_not_list_is_not(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study(conditions=CONDITIONS + "tooling:\n  - tools/helper.py\n")
        os.makedirs(os.path.join(study.root, "tools"))
        study.write(os.path.join(study.root, "tools", "helper.py"), "X = 1\n")
        study.mode("needs_helper")
        self.assertEqual([], study.problems())
        unlisted = self.study()
        os.makedirs(os.path.join(unlisted.root, "tools"))
        unlisted.write(os.path.join(unlisted.root, "tools", "helper.py"), "X = 1\n")
        unlisted.mode("needs_helper")
        problems = unlisted.problems()
        self.assertEqual(1, len(problems), problems)
        self.assertIn("helper.py", problems[0])

    def test_a_script_that_reads_the_committed_figures_or_a_committed_deck_fails_instead_of_reproducing_them(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        for mode in ("copies_committed", "reads_deck"):
            with self.subTest(mode):
                study = self.study()
                os.makedirs(os.path.join(study.folder, "decks"))
                study.write(os.path.join(study.folder, "decks", "a.log"), "committed deck\n")
                study.mode(mode)
                problems = study.problems()
                self.assertEqual(1, len(problems), problems)
                self.assertIn("run_study.py", problems[0])

    def test_a_file_of_the_study_folder_is_in_the_rerun_tree_only_when_the_conditions_declare_it_as_an_input(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        undeclared = self.study()
        undeclared.write(os.path.join(undeclared.folder, "notes.txt"), "notes\n")
        undeclared.mode("reads_undeclared")
        problems = undeclared.problems()
        self.assertEqual(1, len(problems), problems)
        self.assertIn("exited 1", problems[0])
        declared = self.study(conditions=CONDITIONS + "  - notes.txt\n")
        declared.write(os.path.join(declared.folder, "notes.txt"), "notes\n")
        declared.mode("reads_declared")
        self.assertEqual([], declared.problems())

    def test_a_declared_input_that_is_missing_or_is_a_committed_output_or_leaves_the_folder_is_refused(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        for name, entry in (("missing", "absent.txt"), ("figures", "figures.json"), ("deck", "decks/a.log"), ("nets", "sub/nets.json"), ("dotdot", "../board.kicad_pcb"), ("absolute", "/etc/hosts")):
            with self.subTest(name):
                study = self.study(conditions=CONDITIONS + f"  - {entry}\n")
                problems = study.problems()
                self.assertEqual(1, len(problems), problems)
                self.assertIn(entry, problems[0])
        for bad in ("inputs: notes.txt\n", "inputs:\n  - 3\n"):
            with self.subTest(bad):
                self.assertEqual(1, len(self.study(conditions="run: run_study.py\n" + bad).problems()))

    def test_a_manifest_that_does_not_pin_the_boards_layout_or_project_is_refused_naming_the_missing_one(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        layout = f"  - path: board/board.kicad_pcb\n    sha256: {sha(BOARD)}\n"
        project = f"  - path: board/board.kicad_pro\n    sha256: {sha(PROJECT)}\n"
        other = f"  - path: board/notes.txt\n    sha256: {sha('notes')}\n"
        for name, inputs, missing, other_suffix in (("no project", layout, ".kicad_pro", ".kicad_pcb"),
                                                    ("no layout", project, ".kicad_pcb", ".kicad_pro"),
                                                    ("neither, only another file", other, ".kicad_pcb", None)):
            with self.subTest(name):
                study = self.study(manifest=f"commit: {COMMIT}\ninputs:\n{inputs}")
                study.write(os.path.join(study.root, "board", "notes.txt"), "notes")
                for manifest_only in (True, False):
                    problems = study.problems(manifest_only=manifest_only)
                    self.assertEqual(1, len(problems), problems)
                    self.assertIn("manifest.yaml", problems[0])
                    self.assertIn(f"exactly one {missing} file", problems[0])
                    self.assertIn("it pins 0", problems[0])
                    if other_suffix:
                        self.assertNotIn(f"one {other_suffix} file", problems[0])
                status, out, _ = study.run("--manifest-only")
                self.assertEqual(1, status)
                self.assertIn("FAIL", out)
                self.assertIn(missing, out)
        two_layouts = layout + f"  - path: board/second.kicad_pcb\n    sha256: {sha(BOARD)}\n" + project
        study = self.study(manifest=f"commit: {COMMIT}\ninputs:\n{two_layouts}")
        study.write(os.path.join(study.root, "board", "second.kicad_pcb"), BOARD)
        problems = study.problems(manifest_only=True)
        self.assertEqual(1, len(problems), problems)
        self.assertIn("exactly one .kicad_pcb file", problems[0])
        self.assertIn("it pins 2", problems[0])
        self.assertEqual([], self.study().problems(manifest_only=True))

    def test_two_manifest_entries_for_one_path_or_a_path_outside_the_repository_are_refused(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        for name, path in (("dotdot", "../board.kicad_pcb"), ("absolute", "/board/board.kicad_pcb"), ("unnormalised", "board/./board.kicad_pcb"), ("dotdot inside", "board/../board/board.kicad_pcb")):
            with self.subTest(name):
                study = self.study(manifest=f"commit: {COMMIT}\ninputs:\n  - path: {path}\n    sha256: {sha(BOARD)}\n")
                problems = study.problems(manifest_only=True)
                self.assertEqual(1, len(problems), problems)
                self.assertIn(path, problems[0])

    def test_an_empty_committed_figure_set_fails_even_when_the_rerun_is_empty_too(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        for mode in ("ok", "empty"):
            with self.subTest(mode):
                study = self.study(figures={})
                study.mode(mode)
                problems = study.problems()
                self.assertTrue(any("committed output holds no figure" in p for p in problems), problems)
        self.assertTrue(any("committed output holds no figure" in p for p in check.compare_figures({}, {}, {"tolerance": 1, "absolute": 1, "tolerances": []})))

    def test_an_empty_rerun_figure_set_fails_even_when_the_committed_set_is_empty_too(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.mode("empty")
        problems = study.problems()
        self.assertTrue(any("re-run holds no figure" in p for p in problems), problems)
        both = check.compare_figures({}, {}, {"tolerance": 1, "absolute": 1, "tolerances": []})
        self.assertEqual(2, len(both), both)

    def test_a_tolerance_entry_that_matches_no_figure_fails_so_a_stale_listing_cannot_hide(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        conditions = CONDITIONS.replace("tolerances: []", "tolerances:\n  - figure: 'gone.*'\n    tolerance: 0.5\n    reason: a figure the study no longer has\n")
        study = self.study(conditions=conditions)
        problems = study.problems()
        self.assertEqual(1, len(problems))
        self.assertIn("gone.*", problems[0])

    def test_a_board_change_makes_the_figures_part_fail_too_because_the_rerun_differs(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.write(study.board_path, BOARD + "(more copper)\n")
        problems = study.problems()
        self.assertEqual(2, len(problems), problems)
        self.assertIn("board.kicad_pcb", problems[0])
        self.assertTrue(problems[1].startswith("net.a.length_mm:"))

    def test_a_committed_figures_file_that_is_missing_or_not_json_fails_naming_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.write(os.path.join(study.folder, "figures.json"), "{not json")
        problems = study.problems()
        self.assertEqual(1, len(problems))
        self.assertIn("figures.json", problems[0])
        os.remove(os.path.join(study.folder, "figures.json"))
        problems = study.problems()
        self.assertEqual(1, len(problems))
        self.assertIn("figures.json", problems[0])

    def test_a_script_that_crashes_fails_and_one_that_cannot_run_is_refused(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.mode("crash")
        problems = study.problems()
        self.assertEqual(1, len(problems))
        self.assertIn("exited 1", problems[0])
        self.assertIn("boom", problems[0])
        study.mode("cannot")
        status, _, err = study.run("--ngspice", sys.executable, "--cc", sys.executable)
        self.assertEqual(2, status)
        self.assertIn("no simulator", err)

    def test_a_run_script_argument_error_exiting_two_is_a_failed_study_not_a_cannot_run(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        study.mode("usage")
        problems = study.problems()
        self.assertEqual(1, len(problems))
        self.assertIn("exited 2", problems[0])
        self.assertIn("unrecognized arguments", problems[0])
        status, out, err = study.run("--ngspice", sys.executable, "--cc", sys.executable)
        self.assertEqual(1, status, (out, err))
        self.assertIn("exited 2", out + err)

    def test_a_missing_tool_and_a_repository_with_no_study_are_refused_not_failed(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        status, _, err = study.run("--ngspice", "/no/such/ngspice", "--cc", sys.executable)
        self.assertEqual(2, status)
        self.assertIn("ngspice", err)
        status, _, err = study.run("--ngspice", sys.executable, "--cc", "/no/such/cc")
        self.assertEqual(2, status)
        self.assertIn("/no/such/cc", err)
        with tempfile.TemporaryDirectory() as empty:
            subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = check.main(["--root", empty, "--manifest-only"])
            self.assertEqual(2, status)
            self.assertIn("no tracked signal-study folder", err.getvalue())

    def test_a_study_is_found_from_the_files_git_tracks_and_an_untracked_folder_is_not(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        study = self.study()
        subprocess.run(["git", "init", "-q"], cwd=study.root, check=True)
        self.assertEqual([], check.tracked_studies(study.root))
        subprocess.run(["git", "add", "-A"], cwd=study.root, check=True)
        self.assertEqual([study.folder], check.tracked_studies(study.root))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = check.main(["--root", study.root, "--manifest-only"])
        self.assertEqual(0, status)
        study.write(study.board_path, "(changed)\n")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(1, check.main(["--root", study.root, "--manifest-only"]))

    def test_a_long_list_of_failures_is_cut_to_a_screen_with_the_count_of_the_rest(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            check.report("/x/signal-study", [f"fig{i}: differs" for i in range(check.MAX_LISTED + 7)])
        self.assertIn("FAIL", out.getvalue())
        self.assertIn("... and 7 more", out.getvalue())
        self.assertIn(f"fig{check.MAX_LISTED - 1}:", out.getvalue())
        self.assertNotIn(f"fig{check.MAX_LISTED}:", out.getvalue())


class DeclarationTest(unittest.TestCase):
    """The task, the nightly's declaration and the round's silence about the check."""

    @classmethod
    def setUpClass(cls):
        cls.taskfile = ""
        for path in ("Taskfile.yml", os.path.join("taskfiles", "hardware.yml")):
            with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
                cls.taskfile += handle.read() + "\n"

    def task_block(self, name):
        start = self.taskfile.index(f"\n  {name}:\n") + 1
        end = self.taskfile.find("\n  # ----", start)
        following = self.taskfile.find("\n\n  ", start + 1)
        return self.taskfile[start:min(x for x in (end, following) if x != -1)]

    def test_the_task_runs_the_check_with_the_ngspice_and_compiler_the_repository_names(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        block = self.task_block("sim:signal-study")
        self.assertIn("signal_study_check.py", block)
        self.assertIn('--ngspice "{{.NGSPICE}}"', block)
        self.assertIn('--cc "{{.CC}}"', block)
        self.assertIn("ngspice 47", block)
        self.assertIn("not by the build round", block)

    def test_the_complete_verification_declares_the_check_and_the_build_round_does_not_run_it(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        verify = self.taskfile[self.taskfile.index("verify_gate.py --task"):]
        verify = verify[:verify.index("\n")]
        self.assertIn("--gate sim:signal-study", verify)
        self.assertLess(verify.index("--gate sim:circuit-proof"), verify.index("--gate sim:signal-study"))
        round_gate = self.taskfile[self.taskfile.index("round_gate.py --task"):]
        round_gate = round_gate[:round_gate.index("\n")]
        self.assertNotIn("signal-study", round_gate)

    def test_the_hosted_runner_already_builds_ngspice_47_and_a_compiler_comes_with_the_runner_image(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        with open(os.path.join(REPOSITORY, ".github", "workflows", "nightly-verify.yml"), encoding="utf-8") as handle:
            workflow = handle.read()
        # ngspice is built from its source archive on the runner, which needs the runner's C compiler: the study's solver is built by the same one
        self.assertIn('NGSPICE_VERSION: "47"', workflow)
        self.assertIn("./configure", workflow)
        self.assertIn("make -j", workflow)


if __name__ == "__main__":
    unittest.main()
