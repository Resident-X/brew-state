#!/usr/bin/env python3
"""The repository's own signal studies are current: every board file a manifest pins still has the hash it records.

This is the cheap half of `task sim:signal-study` that the build round runs (it reads the files as bytes to hash them and
runs no simulation), so a change to a pinned board file fails the round until that change's leaf re-runs the study and
records the new hashes. The study's own figures are re-run nightly, not here.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import signal_study_check as check  # noqa: E402


UNIT_READS = {
    "paths": [
        "firmware/emulation/tools/serial_bus_settings.py",
        "firmware/src/hw/stm32/hw_stm32.c",
        "hardware/sunbeam-em7000/main-board/circuit-proof/b_oscillators.py",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pro",
        "hardware/sunbeam-em7000/main-board/signal-study.md",
        "hardware/sunbeam-em7000/main-board/signal-study/*",
    ],
    "tools": [
        "git",
        "python",
    ],
}


def studies():
    return check.tracked_studies(REPOSITORY)


MAIN_BOARD = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")

def committed_figures():
    with open(os.path.join(MAIN_BOARD, "signal-study", "figures.json"), encoding="utf-8") as handle:
        return json.load(handle)


COMMIT_STAND_IN = "0123456789abcdef0123456789abcdef01234567"


def text_of(*parts):
    with open(os.path.join(REPOSITORY, *parts), encoding="utf-8") as handle:
        return handle.read()


def absent_commit(case, commit, environ):
    """A shallow clone lacks the manifest's commit: skip the commit-versus-hash comparison, except where CI is set, whose checkout is full."""
    message = f"commit {commit[:8]} is not in this clone (a shallow checkout)"
    if environ.get("CI"):
        case.fail(message + "; a CI checkout must hold full history so the pinned hashes are held to the commit")
    case.skipTest(message + "; the hashes were held to it where it is")


class ManifestsAreCurrentTest(unittest.TestCase):
    def test_an_absent_commit_skips_on_a_developer_clone_and_fails_where_ci_is_set(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        with self.assertRaises(unittest.SkipTest):
            absent_commit(self, COMMIT_STAND_IN, {})
        with self.assertRaises(unittest.SkipTest):
            absent_commit(self, COMMIT_STAND_IN, {"CI": ""})
        with self.assertRaises(AssertionError) as raised:
            absent_commit(self, COMMIT_STAND_IN, {"CI": "true"})
        self.assertIn("full history", str(raised.exception))
        self.assertIn(COMMIT_STAND_IN[:8], str(raised.exception))

    def test_a_signal_study_is_tracked_and_every_pinned_board_file_has_its_recorded_hash(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        found = studies()
        self.assertTrue(found, "no tracked signal-study folder: the main board's study is missing")
        for folder in found:
            with self.subTest(folder=os.path.relpath(folder, REPOSITORY)):
                self.assertEqual([], check.check_study(folder, True, [], REPOSITORY))

    def test_the_runs_script_reserves_the_status_the_check_reads_as_cannot_run(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        script = text_of("hardware", "sunbeam-em7000", "main-board", "signal-study", "run_study.py")
        self.assertIn(f"CANNOT_RUN_STATUS = {check.CANNOT_RUN_STATUS}\n", script)
        self.assertIn("return CANNOT_RUN_STATUS", script)
        self.assertNotIn("return 2", script)

    def test_the_manifest_names_a_commit_whose_board_files_are_the_ones_it_pins(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        for folder in studies():
            manifest = check.load_manifest(folder)
            commit = manifest["commit"]
            known = subprocess.run(["git", "cat-file", "-e", commit + "^{commit}"], cwd=REPOSITORY, capture_output=True)
            if known.returncode != 0:
                absent_commit(self, commit, os.environ)
            for entry in manifest["inputs"]:
                relative = entry["path"]
                shown = subprocess.run(["git", "show", f"{commit}:{relative}"], cwd=REPOSITORY, capture_output=True)
                self.assertEqual(0, shown.returncode, f"{relative} does not exist at commit {commit[:8]}")
                self.assertEqual(entry["sha256"], hashlib.sha256(shown.stdout).hexdigest(), f"{relative} at commit {commit[:8]} is not the file the manifest pins")


class RestatedFiguresAgreeTest(unittest.TestCase):
    """The repository files that take a limit or a figure from the study agree with the committed figures."""

    def test_the_firmware_sets_the_low_speed_and_a_clock_the_redone_figures_allow(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        source = text_of("firmware", "src", "hw", "stm32", "hw_stm32.c")
        setup = re.search(r"__HAL_RCC_SPI3_CLK_ENABLE\(\);(.*?)HAL_GPIO_Init\(SERIAL_BUS_PINS_PORT", source, re.S)
        self.assertIsNotNone(setup, "hw_stm32.c has no SPI3 pin setup to read")
        speeds = re.findall(r"pins\.Speed = (\w+);", setup.group(1))
        self.assertEqual({"GPIO_SPEED_FREQ_LOW"}, set(speeds), "SPI3 SCK and MOSI are not left at the Low speed setting")
        figures = committed_figures()
        ring = [v for k, v in figures.items()
                if re.match(r"^(sck|mosi)\.h[\d.]+\.ibis\.clamp[01]\.U62[01]\.\d+\.(overshoot|undershoot)_v$", k)]
        self.assertTrue(ring, "the study holds no MAX31865 pin figure at the maker's Low speed driver corner")
        self.assertLessEqual(max(ring), 0.3, "a MAX31865 pin rings past 0.3 V at the Low setting")
        check_source = text_of("firmware", "emulation", "tools", "serial_bus_settings.py")
        clock = int(re.search(r"^CLOCK_LIMIT_HZ = ([0-9_]+)", check_source, re.M).group(1))
        self.assertLessEqual(clock, 4_000_000, "the firmware's clock limit is above the 4 MHz the study allows")
        margin = figures.get(f"budget.max31865.margin_ns.{clock / 1e6:g}mhz")
        self.assertIsNotNone(margin, "the study holds no read-back margin at the firmware's clock limit")
        self.assertGreater(margin, 0.0, "the MAX31865 read-back has no margin left at the firmware's clock limit")

    def test_the_circuit_proofs_crystal_script_takes_the_studys_board_strays_to_one_decimal(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        figures = committed_figures()
        script = text_of("hardware", "sunbeam-em7000", "main-board", "circuit-proof", "b_oscillators.py")
        def rounded(node, height):
            return round(figures[f"crystal.{node}.h{height}.stray_pf"], 1)
        def numbers(pattern):
            found = re.search(pattern, script)
            self.assertIsNotNone(found, f"b_oscillators.py has no line matching {pattern}")
            return [float(x) for x in found.groups()]
        for names, nominal, low, high in (
            (("HSE_IN", "HSE_OUT"), r"s_in, s_out = CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12", r"lo = cl_nodes\(c1 \* \(1 - tol\), c2 \* \(1 - tol\), CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12\)",
             r"hi = cl_nodes\(c1 \* \(1 \+ tol\), c2 \* \(1 \+ tol\), CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12\)"),
            (("LSE_IN", "LSE_OUT"), r"sl_in, sl_out = CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12", r"c1l \* \.95, c2l \* \.95, CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12",
             r"c1l \* 1\.05, c2l \* 1\.05, CIO \+ ([0-9.]+)e-12, CIO \+ ([0-9.]+)e-12"),
        ):
            with self.subTest(names[0]):
                self.assertEqual([rounded(names[0], "0.10"), rounded(names[1], "0.10")], numbers(nominal))
                self.assertEqual([rounded(names[0], "0.20"), rounded(names[1], "0.20")], numbers(low))
                self.assertEqual([rounded(names[0], "0.07"), rounded(names[1], "0.07")], numbers(high))

    def test_the_studys_text_names_its_commit_and_quotes_the_figures_the_nodes_restate(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; a check fails while any board design file the study reads differs from that commit's, and that check runs in the build round's board tooling tests, while the full re-run of the study against its committed figures runs in the nightly complete verification and never in the build round.
        figures = committed_figures()
        study = text_of("hardware", "sunbeam-em7000", "main-board", "signal-study.md")
        manifest = check.load_manifest(os.path.join(MAIN_BOARD, "signal-study"))
        self.assertIn(manifest["commit"], study, "the study does not name the commit its manifest pins")
        for number in range(1, 9):
            self.assertRegex(study, rf"(?m)^## {number}\. ", f"the study has no section {number}")
        # the headline figures of its bottom line are the committed ones as the study rounds them
        self.assertIn(f"about {round(figures['budget.max31865.margin_ns.5mhz'])} ns left of a 100 ns half period at 5 MHz", study)
        self.assertIn(f"about {round(figures['budget.max31865.margin_ns.4mhz'])} ns at 4 MHz", study)
        ring = [v for k, v in figures.items() if re.match(r"^(sck|mosi)\.h[\d.]+\.fastest\.clamp[01]\.U62[01]\.\d+\.(overshoot|undershoot)_v$", k)]
        self.assertTrue(ring, "no MAX31865 ring figure at the maker's fastest driver corner in figures.json")
        self.assertIn(f"the converters' pins overshoot by {max(ring):.2f} V at most even at the controller's fastest speed setting", study)
        mains = [v for k, v in figures.items() if re.match(r"^(sck|mosi)\.h[\d.]+\.fastest\.clamp[01]\.U601\.\d+\.(overshoot|undershoot)_v$", k)]
        self.assertIn(f"the mains measurement chip's pins (U601, behind R610 and R611) would ring by {max(mains):.1f} V", study)
        self.assertIn(f"{figures['shunt.pickup_uv_rms_at_11a']:.1f} uV rms at 11 A", study)
        for folder in ("decks", "fd", "manifest.yaml", "conditions.yaml", "figures.json", "run_study.py"):
            self.assertTrue(os.path.exists(os.path.join(MAIN_BOARD, "signal-study", folder)), f"signal-study/{folder} is not committed")


if __name__ == "__main__":
    unittest.main()
