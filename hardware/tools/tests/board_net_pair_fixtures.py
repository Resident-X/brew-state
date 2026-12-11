"""The net pair exception record's band rows and entries the net pair and mains item pair tests are driven on."""

from __future__ import annotations

import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

from board_spacing_fixtures import RECORD, DESIGN, TODAY, basis, read, read_text  # noqa: E402

def band(volts, creepage, clearance, **inputs) -> dict:
    """One functional band row of a record at pollution degree 2 and material group IIIb, `inputs` set over its inputs."""
    held = {"working_voltage_v": volts, "insulation": "functional", "location": "conductor", "pollution_degree": 2,
            "material_group": "IIIb"}
    held.update(inputs)
    figure = {"creepage_mm": creepage, "clearance_mm": clearance}
    return {"citation": {"document": "synthetic", "edition": "none", "locator": f"row at {volts} V"},
            "inputs": {key: value for key, value in held.items() if value is not None},
            "figure": {key: value for key, value in figure.items() if value is not None}}


#: At 125 V the creepage band is 0.5 mm and the clearance band 0.4 mm.
BANDS = [band(50, 0.3, 0.2), band(125, 0.5, 0.4), band(250, 1.0, 0.8)]


def net_entry(**changes) -> dict:
    """A well-formed net-pair entry, with `changes` set over it and a key set to None left out."""
    held = {"pair": "mains_to_mains", "constraint": "clearance", "nets_a": [MAINS_L], "nets_b": [MAINS_N],
            "working_voltage_v": 125, "accepted_mm": 0.8, "reason": "a synthetic divider chain",
            "bounded_by": "a synthetic independent element", "accepted_by": "maintainer", "accepted_on": "2026-10-01"}
    held.update(changes)
    return {key: value for key, value in held.items() if value is not None}


def net_basis(*entries, rows=None, **changes) -> dict:
    return basis(*entries, table_rows=BANDS if rows is None else rows, **changes)


MAINS_L, MAINS_N, MAINS_M, LV_A = "/MAINS_L", "/MAINS_N", "/MAINS_M", "/LV_A"
