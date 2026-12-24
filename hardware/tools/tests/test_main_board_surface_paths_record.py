#!/usr/bin/env python3
"""The main board's surface-path record was made on the board file as committed.

The record lists the shortest surface paths with the part bodies counted. No gate makes it again, so a later move of a mains part would leave its distances standing for a board that no longer exists. It
names the sha256 of the board file it was made on; this holds that hash to the file. It reads both as bytes and text and
measures nothing.
"""

from __future__ import annotations

import hashlib
import os
import re
import unittest

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
FOLDER = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")

UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/surface-paths.md",
    ],
    "tools": [
        "python",
    ],
}


def problem(record: str, board: bytes) -> str | None:
    """Why the record does not stand for this board file, or None when it does."""
    named = re.findall(r"on the board file with sha256 `([0-9a-f]{64})`", record)
    if len(named) != 1:
        return f"the record names {len(named)} board files it was made on, not one"
    if named[0] != hashlib.sha256(board).hexdigest():
        return "the record was made on another board file: run surface_paths.py again and correct the record"
    return None


class SurfacePathsRecord(unittest.TestCase):
    def test_the_record_was_made_on_the_committed_board_file(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: Every check and record that pins the
        # board file's content is regenerated in the same change and passes.
        with open(os.path.join(FOLDER, "surface-paths.md"), encoding="utf-8") as handle:
            record = handle.read()
        with open(os.path.join(FOLDER, "main-board.kicad_pcb"), "rb") as handle:
            board = handle.read()
        self.assertIsNone(problem(record, board))
        self.assertIn("another board file", problem(record, board + b"\n"))

    def test_a_record_that_names_no_board_file_or_two_is_refused(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: Every check and record that pins the
        # board file's content is regenerated in the same change and passes.
        line = f"on the board file with sha256 `{hashlib.sha256(b'board').hexdigest()}`"
        self.assertIsNone(problem(line, b"board"))
        self.assertIn("names 0", problem("made on the board file", b"board"))
        self.assertIn("names 2", problem(line + "\n" + line, b"board"))


if __name__ == "__main__":
    unittest.main()
