"""The assumed stackup and the line parameters the two-dimensional solver gives for it.

The board file carries no stackup block and the repository holds none, so the study assumes the stackup stated
here and sweeps the outer dielectric height. Everything that depends on the stackup asks this module, so a
stackup the maker states later is a change to the constants below and a re-run.
"""

from __future__ import annotations

import math
import os
import subprocess
import tempfile
from typing import Dict, Tuple

C_LIGHT = 2.99792458e8          # m/s
ER = 4.3                        # FR-4 relative permittivity, assumed
T_OUTER = 0.035                 # mm, outer copper
T_INNER = 0.0152                # mm, inner copper
H_OUTER_SWEEP = (0.07, 0.10, 0.20)   # mm: outer prepreg, F.Cu to In1.Cu and In4.Cu to B.Cu
H_NOMINAL = 0.10
D_INNER = 0.423                 # mm, each of the three inner dielectrics (1.6 mm board)
H_NO_PLANE = 0.55               # mm: where the next plane lies when the adjacent inner layer is not ground there
SOLVER_SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fd", "cap2d.c")


class Solver:
    """Compiles fd/cap2d.c once and answers capacitance questions, caching every answer."""

    def __init__(self, workdir: str, cc: str = "cc"):
        self.binary = os.path.join(workdir, "cap2d")
        subprocess.run([cc, "-O2", "-o", self.binary, SOLVER_SOURCE, "-lm"], check=True, capture_output=True, text=True)
        self.cache: Dict[Tuple, Dict[str, float]] = {}

    def run(self, *args) -> Dict[str, float]:
        key = tuple(str(a) for a in args)
        if key not in self.cache:
            done = subprocess.run([self.binary, *key], check=True, capture_output=True, text=True)
            self.cache[key] = {line.split()[0]: float(line.split()[1]) for line in done.stdout.splitlines() if line.strip()}
        return self.cache[key]

    # ---- lines ----
    def line(self, layer: str, width: float, h: float) -> Tuple[float, float, float]:
        """(Z0 ohm, delay ps/mm, capacitance to the plane(s) pF/mm) of a lossless line of `width` on `layer`."""
        if layer in ("F.Cu", "B.Cu"):
            r = self.run("micro", ER, width, T_OUTER, h, 0)
        else:
            r = self.run("strip", ER, width, T_INNER, D_INNER, D_INNER)
        c, ca = r["c_single"] * 1e-9, r["c_single_air"] * 1e-9          # F/m
        z0 = 1.0 / (C_LIGHT * math.sqrt(c * ca))
        delay = math.sqrt(c / ca) / C_LIGHT * 1e12 / 1e3                # ps per mm
        return z0, delay, r["c_single"]

    def mutual(self, width: float, h: float, gap: float) -> float:
        """Mutual capacitance in pF/mm of two outer-layer traces `gap` mm apart (edge to edge) over a plane `h` below."""
        return self.run("micro", ER, width, T_OUTER, h, gap)["c_mutual"]


def interp_loglog(table, x: float) -> float:
    """Log-log interpolation of (x, y) rows, held at the end values outside the table's range."""
    if x <= table[0][0]:
        return table[0][1]
    if x >= table[-1][0]:
        return table[-1][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x0 <= x <= x1:
            u = (math.log(x) - math.log(x0)) / (math.log(x1) - math.log(x0))
            return math.exp(math.log(y0) + u * (math.log(y1) - math.log(y0)))
    return table[-1][1]


GAPS = (0.2, 0.3, 0.5, 0.8, 1.5)   # mm edge gaps of the mutual-capacitance table


def mutual_table(solver: Solver, width: float, h: float):
    return [(g, solver.mutual(width, h, g)) for g in GAPS]
