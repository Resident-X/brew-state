"""The synthetic separation basis record and the exception entry the spacing and net pair exception tests are driven on."""

from __future__ import annotations

import datetime
import os
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402

TODAY = datetime.date(2026, 10, 12)


RECORD = "hardware/m/separation-basis.yaml"


DESIGN = board_check.Design("hardware/m/board/board.kicad_pro")


def entry(**changes) -> dict:
    """A well-formed accepted_exceptions entry, with `changes` set over it and a key set to None left out."""
    held = {"pair": "mains_to_low_voltage", "constraint": "creepage", "between": ["R1.2", "J2.1"], "accepted_mm": 13.0,
            "reason": "a synthetic ground", "bounded_by": "a synthetic independent element",
            "accepted_by": "maintainer", "accepted_on": "2026-10-01"}
    held.update(changes)
    return {key: value for key, value in held.items() if value is not None}


def basis(*entries, **changes) -> dict:
    """A mains-present record accepting `entries`, with `changes` set over it and a key set to None left out."""
    record = {
        "standard": "synthetic", "supply": "230 V", "working_voltage": "250 V rms", "pollution_degree": 2, "material_group": "IIIb",
        "environment": "indoors", "overvoltage_category": 2, "altitude_m": 2000, "barriers": [], "barrier_types": [],
        "mains_to_low_voltage": {"clearance_mm": 3.0, "creepage_mm": 14.0},
        "mains_to_mains": {"clearance_mm": 1.5, "terminal_clearance_mm": 2.0, "creepage_mm": 2.5,
                           "creepage_ahead_of_fuse_mm": 2.5, "entry_fuse": "F1", "held_at_reinforced": []},
        "accepted_exceptions": list(entries),
        "accepted_by": "maintainer", "accepted_on": "2026-10-05", "synthetic": True}
    record.update(changes)
    return {key: value for key, value in record.items() if value is not None}


def read_text(text: str):
    """What read_record finds of a record written as `text` in a temporary folder."""
    import yaml
    with tempfile.TemporaryDirectory() as folder:
        os.makedirs(os.path.join(folder, os.path.dirname(RECORD)))
        with open(os.path.join(folder, RECORD), "w", encoding="utf-8") as handle:
            handle.write(text)
        return board_check.read_record(yaml, folder, DESIGN, RECORD, True, TODAY)


def read(data: dict):
    import yaml
    return read_text(yaml.safe_dump(data))


TERMINAL = board_check.TERMINAL_RULE
