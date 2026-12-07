#!/usr/bin/env python3
"""The repository's own signal studies are current: every board file a manifest pins still has the hash it records.

This is the cheap half of `task sim:signal-study` that the build round runs (it reads the files as bytes to hash them and
runs no simulation), so a change to a pinned board file fails the round until that change's leaf re-runs the study and
records the new hashes. The study's own figures are re-run nightly, not here.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import signal_study_check as check  # noqa: E402


def studies():
    return check.tracked_studies(REPOSITORY)


class ManifestsAreCurrentTest(unittest.TestCase):
    def test_a_signal_study_is_tracked_and_every_pinned_board_file_has_its_recorded_hash(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C3: The signal study's check fails when a board design file the study's manifest pins differs from its recorded hash, and fails when a re-run figure differs from the committed output by more than the tolerance its committed conditions state; each failure names the file or figure at fault.
        found = studies()
        self.assertTrue(found, "no tracked signal-study folder: the main board's study is missing")
        for folder in found:
            with self.subTest(folder=os.path.relpath(folder, REPOSITORY)):
                self.assertEqual([], check.check_study(folder, True, []))

    def test_the_manifest_names_a_commit_whose_board_files_are_the_ones_it_pins(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C1: The main board's signal study names the board commit it models, which is the commit the order is placed on, redoes every section of the study on that commit, and has its models, simulation decks, scripts and their inputs committed so that running them again reproduces its figures within the tolerance its committed conditions state; and a check fails while any board design file the study reads differs from that commit's.
        for folder in studies():
            manifest = check.load_manifest(folder)
            commit = manifest["commit"]
            known = subprocess.run(["git", "cat-file", "-e", commit + "^{commit}"], cwd=REPOSITORY, capture_output=True)
            if known.returncode != 0:
                self.skipTest(f"commit {commit[:8]} is not in this clone (a shallow checkout); the hashes were held to it where it is")
            for entry in manifest["inputs"]:
                relative = os.path.relpath(os.path.normpath(os.path.join(folder, entry["path"])), REPOSITORY)
                shown = subprocess.run(["git", "show", f"{commit}:{relative}"], cwd=REPOSITORY, capture_output=True)
                self.assertEqual(0, shown.returncode, f"{relative} does not exist at commit {commit[:8]}")
                import hashlib
                self.assertEqual(entry["sha256"], hashlib.sha256(shown.stdout).hexdigest(), f"{relative} at commit {commit[:8]} is not the file the manifest pins")


if __name__ == "__main__":
    unittest.main()
