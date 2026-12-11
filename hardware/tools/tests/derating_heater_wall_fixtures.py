"""The heater wall board, parsed once, for the derating policy and discharge record tests."""

from __future__ import annotations

import datetime
import os
import sys
import tempfile
from typing import Dict, List, Set

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import sexpr  # noqa: E402

class Board:
    """The committed board: its design, its netlist and a repository view, read once."""

    nets = None
    design = None

    @classmethod
    def load(cls):
        if cls.nets is None:
            files = board_check.tracked_files("git", REPO)
            designs, _, _ = board_check.discover(REPO, files)
            cls.design = next(d for d in designs if d.directory.replace(os.sep, "/").endswith("sunbeam-em7000/heater-wall-board"))
            cls.parsed = netlist_of(cls.design.schematic)
            cls.nets = board_check.schematic_pin_nodes(cls.parsed)
            cls.mains = board_check.schematic_mains(board_check.schematic_nets(cls.parsed))
        return cls

    @classmethod
    def run(cls, root, design, nets=None):
        """The derated-voltage rule on `design` under `root`: its violations and its ACCEPTED lines."""
        # The repository's own files are the ones git tracks; a scratch copy is no checkout, so it is walked.
        files = board_check.tracked_files("git", root) if root == REPO else [
            os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/") for d, _, names in os.walk(root) for n in names]
        repository = board_check.Repository(root, files)
        signed = board_check.Signed(3.0, 10.0, {"working_voltage": "253 V rms"})
        accepted: List[str] = []
        found = board_check.voltage_rules(design, board_check.require_yaml(), root, repository, False, "present", signed,
                                          nets or cls.nets, cls.mains, TODAY, accepted)
        return found, accepted


REPO = os.path.dirname(os.path.dirname(TOOLS))


#: The day the check is told it is: after the owner's acceptance of the four entries.
TODAY = datetime.date(2026, 11, 21)


def netlist_of(schematic: str):
    """KiCad's own netlist of the schematic at `schematic` (repository-relative), parsed."""
    with tempfile.TemporaryDirectory() as scratch:
        text, why = board_check.run_kicad([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr",
                                           os.path.join(REPO, schematic)], scratch, "netlist.net")
    assert text is not None, f"kicad-cli gave no netlist: {why}"
    return sexpr.parse_one(text)


KICAD_CLI = os.environ.get("KICAD_CLI") or "kicad-cli"
