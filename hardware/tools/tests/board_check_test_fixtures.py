"""The synthetic repository and pin record trees the board check's tests are driven on."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402

def write(root: str, path: str, text: str) -> str:
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full) or root, exist_ok=True)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class Tree(unittest.TestCase):
    """A synthetic repository in a temporary directory."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = self.scratch.name

    def write(self, path: str, text: str = "") -> str:
        return write(self.root, path, text)

    def everything(self) -> board_check.Repository:
        """The tree as a repository tracking every file in it."""
        files = [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                 for d, _, names in os.walk(self.root) for n in names]
        return board_check.Repository(self.root, files)

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@invalid", *args],
                       check=True, capture_output=True)


class PinRecordTree(Tree):
    """A pin allocation record beside a design two folders down, read as the check reads it."""

    design = board_check.Design("hardware/m/board/board.kicad_pro")

    def record(self, text: str, not_for_manufacture: bool = False):
        self.write("hardware/m/pin-allocation.yaml", text)
        found = board_check.find_record(self.root, self.design.directory, name=board_check.PIN_RECORD_NAME)
        return board_check.read_pin_record(board_check.require_yaml(), self.root, self.design, found, not_for_manufacture)

    def assertFails(self, text: str, location_end: str, words: str, not_for_manufacture: bool = False):
        channels, problems = self.record(text, not_for_manufacture)
        self.assertIsNone(channels)
        self.assertTrue(any(v.rule == "pin_allocation" and v.location.endswith(location_end) and words in v.message
                            for v in problems), [(v.location, v.message) for v in problems])


def netlist_text(nets: dict) -> str:
    """KiCad's netlist of the given nets, each name -> its (reference, pin number, pin name or None) nodes."""
    parts = []
    for code, (name, nodes) in enumerate(nets.items(), 1):
        body = "".join(f'(node (ref "{ref}") (pin "{pin}")' + (f' (pinfunction "{function}")' if function else "") + ' (pintype "passive"))'
                       for ref, pin, function in nodes)
        parts.append(f'(net (code "{code}") (name "{name}") (class "Default") {body})')
    return "(export (version \"E\") (nets " + " ".join(parts) + "))"
