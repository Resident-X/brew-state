#!/usr/bin/env python3
"""Measure the lid's cutting stage to set `lid.cut_bound_s` in params.yaml, and see whether the long land still hangs.

    python measure_cut_bound.py [--workers 4] [--multiplier 4] [--hang-probe-s 180]

Part one builds the nominal case in each of `--workers` processes at once (the load of the suite's four pool workers) and times
every call of the cutting stage in each, child start-up included, which is what the bound limits. It prints each figure, the
slowest, and the bound that slowest figure gives at the multiplier. Part two builds the case with the edge land at the far-end
block's distance to the lid's chamfer plus 0.5 mm, the land that once ran for more than eleven minutes, under a probe bound of
`--hang-probe-s`, and prints whether it was refused at that bound or finished, and how long it took. The figures print as one JSON
line, `result:`, for a reader or a probe workflow to take.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import case  # noqa: E402,I001  (build123d before vtk)
import solids  # noqa: E402
from core import OutlineRefused  # noqa: E402


def _timed_build(overrides):
    """Build in the calling process with the cutting stage timed; returns the stage's durations, or the refusal."""
    durations = []
    real = case.cut_bounded

    def timed(shape, steps, bound_s):
        start = time.monotonic()
        try:
            return real(shape, steps, bound_s)
        finally:
            durations.append(time.monotonic() - start)

    case.cut_bounded = timed
    try:
        case.build(overrides, ("single", "two"))
        return {"durations_s": durations, "refused": None}
    except OutlineRefused as exc:
        return {"durations_s": durations, "refused": str(exc)}
    finally:
        case.cut_bounded = real


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--multiplier", type=float, default=4.0)
    ap.add_argument("--hang-probe-s", type=float, default=180.0)
    args = ap.parse_args()

    nominal = case.build({}, ("single",))
    to_chamfer = nominal.skin.block(nominal.core)["to_chamfer_mm"]
    long_land = round(to_chamfer + 0.5, 3)
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(args.workers) as pool:
        runs = pool.map(_timed_build, [{}] * args.workers)
    figures = [d for run in runs for d in run["durations_s"]]
    slowest = max(figures)
    for k, run in enumerate(runs):
        print(f"worker {k}: cutting stage " + ", ".join(f"{d:.2f} s" for d in run["durations_s"]) + (f" REFUSED {run['refused']}" if run["refused"] else ""))
    print(f"slowest cutting stage under {args.workers} workers: {slowest:.2f} s; bound at x{args.multiplier:g}: {slowest * args.multiplier:.1f} s")

    probe = _timed_build({"skins.flow.lines.edge_land_mm": long_land, "lid.cut_bound_s": args.hang_probe_s})
    hung = probe["refused"] is not None
    print(f"edge land {long_land} mm with a bound of {args.hang_probe_s:g} s: " + ("refused, so the cut hangs here" if hung else
          f"finished in {sum(probe['durations_s']):.1f} s, so the hang does not reproduce here"))
    print("result: " + json.dumps({"platform": sys.platform, "workers": args.workers, "multiplier": args.multiplier, "cutting_stage_s": figures,
                                   "slowest_s": slowest, "bound_s": round(slowest * args.multiplier, 1), "long_land_mm": long_land,
                                   "long_land_hangs": hung, "long_land_durations_s": probe["durations_s"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
