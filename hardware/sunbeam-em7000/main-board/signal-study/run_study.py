#!/usr/bin/env python3
"""Re-run the main board's signal study from the committed board files and write every output.

    python3 run_study.py --out DIR [--ngspice PATH] [--cc CC] [--workers N]

Reads the board file and project file named in manifest.yaml (paths from the repository root), models them as the study describes
(signal-study.md), and writes into DIR: figures.json (every figure, one number per dotted name), nets.json and results.md
(the tables the prose quotes), decks/*.cir and decks/*.log (the ngspice decks and their trimmed logs).
`task sim:signal-study` runs this in a scratch copy and holds figures.json to the committed one within conditions.yaml.
Needs Python 3.9 or newer with PyYAML, a C compiler (cc) and ngspice 47. No numpy.

Exit status: 0 when the study ran; 75 when a tool it needs is missing (the status `signal_study_check.py` reads as "cannot run", named
there as CANNOT_RUN_STATUS); any other non-zero status, an argument error's 2 included, is a failure.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import yaml  # noqa: E402

CANNOT_RUN_STATUS = 75

import analysis  # noqa: E402
import report  # noqa: E402
import netstats  # noqa: E402
import section2  # noqa: E402
import stackup  # noqa: E402
from board_model import Board, Planes  # noqa: E402


def load_manifest() -> dict:
    with open(os.path.join(HERE, "manifest.yaml"), encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def repository_root() -> str:
    here = HERE
    while not os.path.exists(os.path.join(here, ".git")) and os.path.dirname(here) != here:
        here = os.path.dirname(here)
    return here


def pinned(manifest: dict, root: str, suffix: str) -> str:
    """The one manifest-pinned board file ending `suffix`, as a path under `root`."""
    found = [e["path"] for e in manifest["inputs"] if e["path"].endswith(suffix)]
    if len(found) != 1:
        raise SystemExit(f"manifest.yaml must pin exactly one {suffix} file, it pins {len(found)}")
    return os.path.join(root, found[0])


def read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--root", default=repository_root(), help="the repository root the manifest's paths are relative to")
    parser.add_argument("--ngspice", default=os.environ.get("NGSPICE", "ngspice"))
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if shutil.which(args.ngspice) is None or shutil.which(args.cc) is None:
        print(f"signal-study: cannot run: {args.ngspice} and {args.cc} must both be installed", file=sys.stderr)
        return CANNOT_RUN_STATUS
    manifest = load_manifest()
    board = Board(read(pinned(manifest, args.root, ".kicad_pcb")), read(pinned(manifest, args.root, ".kicad_pro")))
    planes = Planes(board)
    os.makedirs(os.path.join(args.out, "decks"), exist_ok=True)
    figures: dict = {}
    with tempfile.TemporaryDirectory() as scratch:
        solver = stackup.Solver(scratch, args.cc)
        # section 1: the nets
        stats = {}
        nets = sorted(set(board.nets_of_class("Fast")) | set(board.nets_of_class("Sense")))
        for net in nets:
            stats[net] = netstats.tree_stats(board, planes, net, solver)
        for net, s in stats.items():
            key = f"net.{board.short_name(net)}"
            figures[f"{key}.length_mm"] = s["length"]
            figures[f"{key}.vias"] = float(s["vias"])
            figures[f"{key}.plane_fraction"] = s["plane_fraction"] if s["plane_fraction"] is not None else -1.0
            figures[f"{key}.longest_no_plane_mm"] = s["longest_no_plane"]
            figures[f"{key}.stub_mm"] = s["stub"]
            for pad, p in s["paths"].items():
                figures[f"{key}.to.{pad}.delay_ns"] = p["delay_ns"]
        short = {board.short_name(n): s for n, s in stats.items()}
        amc = {"AMC_SCLK_AMC": short["AMC_SCLK"], "AMC_DIN_AMC": short["AMC_DIN"]}
        figures.update(analysis.skew({**short, **amc}))
        # section 2: transmission lines in ngspice
        figures.update(section2.run_all(board, solver, args.ngspice, os.path.join(args.out, "decks"), args.workers))
        figures.update(section2.budget(figures))
        # section 3: crystals
        index = netstats.Neighbours(board)
        fig3, crystal_info = analysis.crystals(board, planes, index, solver)
        figures.update(fig3)
        # section 4: sense chains and the shunt's pickup
        fig4, sense_info = analysis.sense_chains(board, planes, solver, index)
        figures.update(fig4)
        figures.update(analysis.shunt_pickup(board))
        # section 5: supply impedance in ngspice
        fig5, pdn_meta = analysis.run_pdn(board, args.ngspice, os.path.join(args.out, "decks"))
        figures.update(fig5)
        # the stackup the lines were solved for
        for layer, w in (("F.Cu", 0.2), ("In3.Cu", 0.2)):
            for h in stackup.H_OUTER_SWEEP if layer == "F.Cu" else (stackup.H_NOMINAL,):
                z0, delay, c = solver.line(layer, w, h)
                figures[f"stackup.{layer}.h{h:.2f}.z0_ohm"] = round(z0, 3)
                figures[f"stackup.{layer}.h{h:.2f}.delay_ps_per_mm"] = round(delay, 4)
                figures[f"stackup.{layer}.h{h:.2f}.c_pf_per_mm"] = round(c, 5)
    # a run that found no crossing has no delay to report: -1 stands for it, so the output is valid JSON
    figures = {k: (-1.0 if isinstance(figures[k], float) and figures[k] != figures[k] else figures[k]) for k in sorted(figures)}
    with open(os.path.join(args.out, "figures.json"), "w", encoding="utf-8") as handle:
        json.dump(figures, handle, indent=1, sort_keys=True)
        handle.write("\n")
    with open(os.path.join(args.out, "nets.json"), "w", encoding="utf-8") as handle:
        json.dump({"nets": stats, "crystals": crystal_info, "sense": sense_info, "pdn": pdn_meta}, handle, indent=1, sort_keys=True)
        handle.write("\n")
    info = {"nets": stats, "crystals": crystal_info, "sense": sense_info, "pdn": pdn_meta}
    with open(os.path.join(args.out, "results.md"), "w", encoding="utf-8") as handle:
        handle.write(report.results(board, figures, info))
    print(f"signal-study: {len(figures)} figures written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
