"""Section 1 of the study: what each Fast and Sense net of the board actually has, and its neighbours."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Dict, List, Tuple

from board_model import Board, Planes, Tree, COPPER
import stackup

STEP = 0.2          # mm: spacing of the samples taken along every run
NEAR = 2.0          # mm: neighbours within this edge gap count
SWING = {"Fast": 3.3, "Noisy": 5.0, "Supply5V": 0.2, "Supply3V3": 0.1, "Default": 3.3}  # volts a neighbour's edge can swing
MAINS = ("Mains", "MainsBranch", "MainsTrunk", "Mains_Entry")


def polyline_samples(points: List[Tuple[float, float]], step: float = STEP):
    """Points along a polyline every `step` mm (the first and last included), with the length each stands for."""
    out = []
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(round(length / step)))
        for k in range(n):
            u = (k + 0.5) / n
            out.append((x1 + u * (x2 - x1), y1 + u * (y2 - y1), length / n))
    return out


def seg_distance(px: float, py: float, seg) -> float:
    _, x1, y1, x2, y2, _ = seg
    dx, dy = x2 - x1, y2 - y1
    span = dx * dx + dy * dy
    u = 0.0 if span == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / span))
    return math.hypot(px - (x1 + u * dx), py - (y1 + u * dy))


class Neighbours:
    """Spatial index of every other net's tracks, by layer, in 2 mm cells."""

    CELL = 2.0

    def __init__(self, board: Board):
        self.cells: Dict[tuple, list] = defaultdict(list)
        for net, segs in board.tracks.items():
            if net == "GND":
                continue
            for seg in segs:
                layer, x1, y1, x2, y2, w = seg
                reach = NEAR + w / 2
                for cx in range(int((min(x1, x2) - reach) // self.CELL), int((max(x1, x2) + reach) // self.CELL) + 1):
                    for cy in range(int((min(y1, y2) - reach) // self.CELL), int((max(y1, y2) + reach) // self.CELL) + 1):
                        self.cells[(layer, cx, cy)].append((net, seg))

    def around(self, layer: str, x: float, y: float):
        return self.cells.get((layer, int(x // self.CELL), int(y // self.CELL)), ())


# the pads that feed the converters' clock and data nets, behind the 68 ohm resistors
SERIES_FED = ("R655.2", "R656.2")


def tree_stats(board: Board, planes: Planes, net: str, solver: stackup.Solver) -> dict:
    tree = Tree(board, net)
    nodes, lines = tree.reduced()
    by_layer: Dict[str, float] = defaultdict(float)
    for layer, x1, y1, x2, y2, w in board.tracks.get(net, []):
        by_layer[layer] += math.hypot(x2 - x1, y2 - y1)
    total = sum(by_layer.values())
    covered = samples = 0.0
    longest = 0.0
    for line in lines:
        if line["layer"] in ("via", "pad") or not line["points"]:
            continue
        run = 0.0
        for x, y, length in polyline_samples(line["points"]):
            samples += length
            if planes.under(line["layer"], x, y):
                covered += length
                run = 0.0
            else:
                run += length
                longest = max(longest, run)
    # stubs: spurs that lead to no pad
    adj = defaultdict(list)
    for k, line in enumerate(lines):
        adj[line["a"]].append(k)
        adj[line["b"]].append(k)
    alive = set(range(len(lines)))
    changed = True
    while changed:
        changed = False
        for n, ks in list(adj.items()):
            live = [k for k in ks if k in alive]
            if len(live) == 1 and not nodes[n]["pads"]:
                alive.discard(live[0])
                changed = True
    stub = sum(lines[k]["length"] for k in range(len(lines)) if k not in alive)
    # path from the driver (the controller's pad when there is one, a series resistor's far pad on the nets behind it) to every other pad
    pads = [(i, p) for i, n in enumerate(nodes) for p in n["pads"]]
    driver = next(((i, p) for i, p in pads if p["ref"].startswith("U401") or f"{p['ref']}.{p['number']}" in SERIES_FED), pads[0] if pads else None)
    paths = {}
    if driver:
        from heapq import heappush, heappop
        dist = {driver[0]: (0.0, 0.0)}
        heap = [(0.0, driver[0], 0.0)]
        delay_of = {}
        while heap:
            d, n, ps = heappop(heap)
            if d > dist.get(n, (1e18,))[0] + 1e-12:
                continue
            for k in adj[n]:
                line = lines[k]
                other = line["b"] if line["a"] == n else line["a"]
                if line["layer"] in ("via", "pad"):
                    nd, nps = d, ps
                else:
                    z0, dly, _ = solver.line(line["layer"], line["width"], stackup.H_NOMINAL)
                    nd, nps = d + line["length"], ps + line["length"] * dly
                if nd < dist.get(other, (1e18,))[0] - 1e-12:
                    dist[other] = (nd, nps)
                    heappush(heap, (nd, other, nps))
        for i, p in pads:
            if p is driver[1] or i == driver[0] and p["ref"] == driver[1]["ref"] and p["number"] == driver[1]["number"]:
                continue
            if i in dist:
                straight = math.hypot(nodes[i]["x"] - nodes[driver[0]]["x"], nodes[i]["y"] - nodes[driver[0]]["y"])
                paths[f"{p['ref']}.{p['number']}"] = {"length": round(dist[i][0], 3), "delay_ns": round(dist[i][1] / 1000.0, 4), "straight": round(straight, 3)}
    return {
        "net": net, "class": board.class_of(net), "length": round(total, 3), "by_layer": {k: round(v, 3) for k, v in sorted(by_layer.items())},
        "vias": len(board.vias.get(net, [])), "plane_fraction": round(covered / samples, 4) if samples else None,
        "longest_no_plane": round(longest, 2), "stub": round(stub, 3), "functional": round(total - stub, 3),
        "pads": sorted(f"{p['ref']}.{p['number']}" for _, p in pads), "paths": paths,
        "components_with_pads": len([c for c in tree.components if any(tree.nodes[i]['pads'] for i in c)]),
    }


def neighbour_scan(board: Board, planes: Planes, index: Neighbours, net: str, tables: Dict[float, dict], filt_c_pf: float) -> dict:
    """Aggressors within NEAR mm of a net, the worst-case step each height lets them inject onto a filter capacitor of filt_c_pf.

    `tables[h]` holds the mutual-capacitance tables {'plane': [...], 'noplane': [...]} in pF/mm for outer height h.
    Every neighbour's edge is taken to step together (worst case); the step a victim sees is sum(Cm dV) / (C + sum Cm).
    """
    tree = Tree(board, net)
    _, lines = tree.reduced()
    agg: Dict[str, dict] = defaultdict(lambda: {"length": 0.0, "min_gap": 9.0, "cm": defaultdict(float)})
    close = {"within_0.8": 0.0, "0.8_to_2": 0.0, "mains_within_2": 0.0, "noisy_fast_5v_mains_within_0.8": 0.0, "noisy_fast_5v_mains_3v3_within_0.8": 0.0}
    for line in lines:
        if line["layer"] in ("via", "pad") or not line["points"]:
            continue
        for x, y, length in polyline_samples(line["points"]):
            plane = planes.under(line["layer"], x, y)
            best: Dict[str, float] = {}
            for other, seg in index.around(line["layer"], x, y):
                if other == net:
                    continue
                gap = seg_distance(x, y, seg) - (line["width"] + seg[5]) / 2.0
                if gap < NEAR and gap < best.get(other, 9.0):
                    best[other] = gap
            nearest_loud = 9.0
            nearest_loud_3v3 = 9.0
            for other, gap in best.items():
                cls = board.class_of(other)
                a = agg[other]
                a["length"] += length
                a["min_gap"] = min(a["min_gap"], gap)
                kind = "plane" if plane else "noplane"
                for h, tab in tables.items():
                    a["cm"][h] += stackup.interp_loglog(tab[kind], max(gap, 0.2)) * length
                if cls in MAINS:
                    close["mains_within_2"] += length
                if cls in ("Noisy", "Fast", "Supply5V") or cls in MAINS:
                    nearest_loud = min(nearest_loud, gap)
                if cls in ("Noisy", "Fast", "Supply5V", "Supply3V3") or cls in MAINS:
                    nearest_loud_3v3 = min(nearest_loud_3v3, gap)
            if nearest_loud < 0.8:
                close["noisy_fast_5v_mains_within_0.8"] += length
            if nearest_loud_3v3 < 0.8:
                close["noisy_fast_5v_mains_3v3_within_0.8"] += length
            if best:
                if min(best.values()) < 0.8:
                    close["within_0.8"] += length
                else:
                    close["0.8_to_2"] += length
    steps = {}
    for h in tables:
        cm_total = sum(a["cm"][h] for a in agg.values())
        charge = sum(a["cm"][h] * SWING.get(board.class_of(n), 0.0) for n, a in agg.items())   # pF x V
        steps[h] = charge / (filt_c_pf + cm_total) if filt_c_pf else None   # pF x V over pF is volts
    biggest = None
    for n, a in agg.items():
        sw = SWING.get(board.class_of(n), 0.0)
        score = a["cm"][stackup.H_NOMINAL] * sw if stackup.H_NOMINAL in a["cm"] else 0
        if biggest is None or score > biggest[0]:
            biggest = (score, n, a["length"], a["min_gap"])
    neighbours = {board.short_name(n): {"length": round(a["length"], 2), "min_gap": round(a["min_gap"], 3),
                                        "cm_pf": round(a["cm"][stackup.H_NOMINAL], 5) if stackup.H_NOMINAL in a["cm"] else None}
                  for n, a in sorted(agg.items())}
    return {"steps_v": {str(h): v for h, v in steps.items()}, "close": {k: round(v, 3) for k, v in close.items()}, "neighbours": neighbours,
            "biggest": None if not biggest or biggest[0] == 0 else {"net": biggest[1], "length": round(biggest[2], 2), "min_gap": round(biggest[3], 3)}}


CAP_VALUE = re.compile(r"^\s*([0-9.]+)\s*([pnuµ]?)F?\s*$", re.IGNORECASE)
SCALE = {"p": 1.0, "n": 1e3, "u": 1e6, "µ": 1e6}


def filter_capacitance_pf(board: Board, net: str) -> Tuple[float, str]:
    """The largest capacitor with a pad on the net, in pF, and its reference (0 when none)."""
    best = (0.0, "")
    for pad in board.pads.get(net, []):
        if not pad["ref"].startswith("C"):
            continue
        m = CAP_VALUE.match(pad["value"].replace("µ", "u"))
        if m:
            value = float(m.group(1)) * SCALE.get(m.group(2).lower(), 1.0)
            if value > best[0]:
                best = (value, pad["ref"])
    return best
