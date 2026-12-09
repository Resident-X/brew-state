"""The sunbeam main board's circuit proof sheet files, read and copied for the sheet generator's tests."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def scratch_copy():
    """A scratch copy of the proof folder and the sheets folder, laid out as the generator expects (the sheets beside the proof folder)."""
    root = tempfile.mkdtemp(prefix="proof-gen-")
    shutil.copytree(PROOF, os.path.join(root, "circuit-proof"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(SHEETS, os.path.join(root, "sheets"), ignore=shutil.ignore_patterns("__pycache__"))
    return root


REPO = os.path.dirname(os.path.dirname(TOOLS))


BOARD = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")


PROOF = os.path.join(BOARD, "circuit-proof")


SHEETS = os.path.join(BOARD, "sheets")
