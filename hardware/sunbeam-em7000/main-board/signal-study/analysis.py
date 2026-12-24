"""Sections 3 to 5 of the study and the skew and shunt-pickup figures: crystals, sense chains, supply impedance.

Every figure the functions return is a plain number keyed by a dotted name, so the checker compares it with the committed
copy; the tables the prose quotes are built from the same dictionaries.
"""

from __future__ import annotations

import cmath
import math
import os
import re
import subprocess
from collections import defaultdict
from typing import Dict, List, Tuple

from board_model import Board, Planes, Tree
import netstats
import stackup

EPS0 = 8.8541878128e-12
FILTER_NETS = [  # (short net name, converter group[, the net whose capacitor filters it, when that is a node behind a series resistor])
    ("NTC_COF", "adc16"), ("NTC_STM", "adc16"), ("NTC_WAND", "adc16"), ("STMP_AN", "adc16"), ("BREW_AN", "adc16"),
    ("SPARE_AN2", "adc16"), ("CURR1_AN", "adc16"), ("CURR2_AN", "adc16"), ("VREF+", "adc16"),
    ("PT1_RTDINP", "rtd15"), ("PT2_RTDINP", "rtd15"),
    ("WT1_SN_RAW", "hx711", "WT1_INA_N"), ("WT1_SP_RAW", "hx711", "WT1_INA_P"), ("WT2_SN_RAW", "hx711", "WT2_INA_N"), ("WT2_SP_RAW", "hx711", "WT2_INA_P"),
    ("WT1_INA_N", "hx711"), ("WT1_INA_P", "hx711"), ("WT2_INA_N", "hx711"), ("WT2_INA_P", "hx711"),
    ("AMC_AIN0P", "amc"), ("AMC_AIN1P", "amc"),
]
# one step of each converter, volts: STM32 16-bit of 3.3 V; MAX31865 15-bit of its 2.05 V reference (circuit-proof E3.1);
# HX711 +-20 mV full scale over 24 bits (40 mV / 2^24); AMC131M02 channel at gain 32, +-37.5 mV (75 mV / 2^24)
STEP_V = {"adc16": 3.3 / 2 ** 16, "rtd15": 2.05 / 2 ** 15, "hx711": 40e-3 / 2 ** 24, "amc": 75e-3 / 2 ** 24}


def part_value_pf(text: str) -> float:
    m = re.match(r"^\s*([0-9.]+)\s*([pnuµ]?)F?", text.replace("µ", "u"))
    return float(m.group(1)) * {"p": 1.0, "n": 1e3, "u": 1e6}.get(m.group(2).lower() or "p", 1.0) if m else 0.0


# ---------------------------------------------------------------- section 3: crystals
def node_stray_pf(board: Board, solver: stackup.Solver, net: str, h: float) -> Dict[str, float]:
    """Capacitance to the plane of one oscillator node: its tracks, its pads over the plane, and its vias."""
    tracks = 0.0
    for layer, x1, y1, x2, y2, w in board.tracks.get(net, []):
        _, _, c_pf_mm = solver.line(layer, w, h)
        tracks += c_pf_mm * math.hypot(x2 - x1, y2 - y1)
    pads = 0.0
    for pad in board.pads.get(net, []):
        if pad["kind"] == "smd" and len(pad["layers"]) == 1:
            pads += EPS0 * stackup.ER * (pad["w"] * 1e-3) * (pad["h"] * 1e-3) / (h * 1e-3) * 1e12
    vias = len(board.vias.get(net, [])) * 0.4
    return {"tracks": tracks, "pads": pads, "vias": vias, "total": tracks + pads + vias}


def cl_nodes(c1: float, c2: float, s1: float, s2: float) -> float:
    return (c1 + s1) * (c2 + s2) / (c1 + s1 + c2 + s2)


def crystals(board: Board, planes: Planes, index: netstats.Neighbours, solver: stackup.Solver) -> Tuple[Dict[str, float], dict]:
    fig: Dict[str, float] = {}
    strays = {}
    for short in ("HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"):
        net = board.net_named(short)
        strays[short] = {}
        fig[f"crystal.{short}.track_mm"] = round(sum(math.hypot(t[3] - t[1], t[4] - t[2]) for t in board.tracks.get(net, [])), 3)
        for h in stackup.H_OUTER_SWEEP:
            s = node_stray_pf(board, solver, net, h)
            strays[short][h] = s["total"]
            fig[f"crystal.{short}.h{h:.2f}.stray_pf"] = round(s["total"], 3)
    CIO = 5.0   # pF: the controller pin (DS12110 Table 50), added on each pin
    lo, nom, hi = stackup.H_OUTER_SWEEP[2], stackup.H_NOMINAL, stackup.H_OUTER_SWEEP[0]   # 0.20 mm = least stray, 0.07 = most
    # HSE: YSX530GA 8 MHz, CL 20 pF, ESR 80 ohm max, C0 7 pF max, Gm_crit max 1.5 mA/V; C414 = C415 = 30 pF +-5 percent
    f, esr, c0, gm_max = 8e6, 80.0, 7.0, 1.5e-3
    c1 = float(board.parts["C414"]["value"].split()[0]) if "C414" in board.parts else 30.0
    c2 = float(board.parts["C415"]["value"].split()[0]) if "C415" in board.parts else 30.0
    w = 2 * math.pi * f
    for name, cap_scale, hh in (("nominal", 1.0, nom), ("low_corner", 0.95, lo), ("high_corner", 1.05, hi)):
        cl = cl_nodes(c1 * cap_scale, c2 * cap_scale, CIO + strays["HSE_IN"][hh], CIO + strays["HSE_OUT"][hh])
        gm = 4 * esr * w ** 2 * ((c0 + cl) * 1e-12) ** 2
        fig[f"crystal.hse.{name}.cl_pf"] = round(cl, 3)
        fig[f"crystal.hse.{name}.margin"] = round(gm_max / gm, 4)
    # the AN's rough 10 pF per node, for the comparison the prose makes
    cl_an = cl_nodes(c1, c2, 10.0, 10.0)
    fig["crystal.hse.an4938.margin"] = round(gm_max / (4 * esr * w ** 2 * ((c0 + cl_an) * 1e-12) ** 2), 4)
    # LSE: FC-135 12.5 pF, R1 70 kohm max, C0 1 pF typical, LSEDRV 11 Gm_crit max 2.7 uA/V; C416 = C417 = 18 pF (not fitted)
    f, esr, c0, gm_max = 32768.0, 70e3, 1.0, 2.7e-6
    c1 = float(board.parts["C416"]["value"].split()[0]) if "C416" in board.parts else 18.0
    c2 = float(board.parts["C417"]["value"].split()[0]) if "C417" in board.parts else 18.0
    w = 2 * math.pi * f
    for name, cap_scale, hh in (("nominal", 1.0, nom), ("low_corner", 0.95, lo), ("high_corner", 1.05, hi)):
        cl = cl_nodes(c1 * cap_scale, c2 * cap_scale, CIO + strays["LSE_IN"][hh], CIO + strays["LSE_OUT"][hh])
        gm = 4 * esr * w ** 2 * ((c0 + cl) * 1e-12) ** 2
        fig[f"crystal.lse.{name}.cl_pf"] = round(cl, 3)
        fig[f"crystal.lse.{name}.margin"] = round(gm_max / gm, 4)
    # the neighbours of each node: the capacitance a track or pad beside it adds, summed, and the largest single neighbour; and the
    # capacitance between the two nodes of one crystal across their gap
    tables = {stackup.H_NOMINAL: {"plane": stackup.mutual_table(solver, 0.2, stackup.H_NOMINAL), "noplane": stackup.mutual_table(solver, 0.2, stackup.H_NO_PLANE)}}
    neighbours = {}
    for short in ("HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"):
        scan = netstats.neighbour_scan(board, planes, index, board.net_named(short), tables, 1.0)
        nb = scan["neighbours"]
        fig[f"crystal.{short}.neighbour_cm_pf"] = round(sum(v["cm_pf"] or 0.0 for v in nb.values()), 5)
        fig[f"crystal.{short}.neighbours_within_2mm"] = float(len(nb))
        top = max(nb.items(), key=lambda kv: kv[1]["cm_pf"] or 0.0, default=None)
        neighbours[short] = {"largest": top[0] if top else None, "detail": top[1] if top else None, "all": nb}
    for a, b in (("HSE_IN", "HSE_OUT"), ("LSE_IN", "LSE_OUT")):
        pair = neighbours[a]["all"].get(b)
        fig[f"crystal.{a}_{b}.coupled_mm"] = pair["length"] if pair else 0.0
        fig[f"crystal.{a}_{b}.mutual_pf"] = pair["cm_pf"] if pair else 0.0
        fig[f"crystal.{a}_{b}.min_gap_mm"] = pair["min_gap"] if pair else -1.0
    return fig, {"strays": {k: {str(h): v for h, v in d.items()} for k, d in strays.items()}, "neighbours": neighbours}


# ---------------------------------------------------------------- section 4: sense chains
def sense_chains(board: Board, planes: Planes, solver: stackup.Solver, index: netstats.Neighbours) -> Tuple[Dict[str, float], dict]:
    fig: Dict[str, float] = {}
    tables = {h: {"plane": stackup.mutual_table(solver, 0.2, h), "noplane": stackup.mutual_table(solver, 0.2, stackup.H_NO_PLANE)} for h in stackup.H_OUTER_SWEEP}
    for h, tab in tables.items():
        for kind, rows_ in tab.items():
            for gap, cm in rows_:
                fig[f"mutual.h{h:.2f}.{kind}.gap{gap:g}_pf_per_mm"] = round(cm, 6)
    rows = []
    for entry in FILTER_NETS:
        short, group = entry[0], entry[1]
        net = board.net_named(short)
        if not net:
            fig[f"sense.{short}.present"] = 0.0
            continue
        c_pf, c_ref = netstats.filter_capacitance_pf(board, board.net_named(entry[2]) if len(entry) > 2 else net)
        scan = netstats.neighbour_scan(board, planes, index, net, tables, c_pf)
        length = sum(math.hypot(t[3] - t[1], t[4] - t[2]) for t in board.tracks.get(net, []))
        fig[f"sense.{short}.filter_pf"] = c_pf
        for h in stackup.H_OUTER_SWEEP:
            v = scan["steps_v"][str(h)]
            fig[f"sense.{short}.h{h:.2f}.step_uv"] = round(v * 1e6, 5) if v is not None else -1.0
        worst = scan["steps_v"][str(stackup.H_OUTER_SWEEP[-1])]
        fig[f"sense.{short}.worst_over_lsb"] = round(worst / STEP_V[group], 6) if worst is not None else -1.0
        if group == "hx711" and worst is not None:
            fig[f"sense.{short}.worst_ppm_of_full_scale"] = round(worst / 40e-3 * 1e6, 4)    # the +-20 mV span
        # a track's own capacitance moves the filter corner by its share of the filter
        c_track = solver.line("F.Cu", 0.2, stackup.H_NOMINAL)[2] * length
        fig[f"sense.{short}.corner_shift_pct"] = round(100 * c_track / c_pf, 4) if c_pf else -1.0
        rows.append({"net": short, "filter_ref": c_ref, "filter_pf": c_pf, "group": group, "scan": scan, "length": round(length, 2)})
    # SENSE-4 aggregate over every Sense-class net
    agg = defaultdict(float)
    for net in board.nets_of_class("Sense"):
        scan = netstats.neighbour_scan(board, planes, index, net, {stackup.H_NOMINAL: tables[stackup.H_NOMINAL]}, 0.0)
        for k, v in scan["close"].items():
            agg[k] += v
    for k, v in agg.items():
        fig[f"sense4.{k}_mm"] = round(v, 2)
    fig["sense4.nets"] = float(len(board.nets_of_class("Sense")))
    return fig, {"rows": rows, "tables": {str(h): {k: [(g, round(c, 6)) for g, c in v] for k, v in t.items()} for h, t in tables.items()}}


# ---------------------------------------------------------------- shunt Kelvin pair against the mains trunks
LAYER_Z = {"F.Cu": 0.0, "In1.Cu": 0.15, "In2.Cu": 0.59, "In3.Cu": 1.03, "In4.Cu": 1.47, "B.Cu": 1.6}
MU0_OVER_4PI = 1e-7   # H/m


def elements(segments, step: float = 0.25):
    """Straight elements of at most `step` mm from a list of ((x1, y1), (x2, y2), z) segments."""
    out = []
    for (x1, y1), (x2, y2), z in segments:
        length = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(math.ceil(length / step)))
        for k in range(n):
            a, b = k / n, (k + 1) / n
            out.append(((x1 + a * (x2 - x1)), (y1 + a * (y2 - y1)), (x1 + b * (x2 - x1)), (y1 + b * (y2 - y1)), z))
    return out


def neumann(loop: list, seg: list, rmin: float) -> float:
    """Mutual inductance in henries of two element lists (coordinates in mm), with a floor on the separation."""
    total = 0.0
    for ax1, ay1, ax2, ay2, az in loop:
        adx, ady = ax2 - ax1, ay2 - ay1
        acx, acy = (ax1 + ax2) / 2, (ay1 + ay2) / 2
        for bx1, by1, bx2, by2, bz in seg:
            r = math.sqrt((acx - (bx1 + bx2) / 2) ** 2 + (acy - (by1 + by2) / 2) ** 2 + (az - bz) ** 2 + rmin ** 2)
            total += (adx * (bx2 - bx1) + ady * (by2 - by1)) / r
    return MU0_OVER_4PI * total * 1e-3   # dl dl / r has the units of mm, so mm -> m


def chain(board: Board, net: str):
    """A net's tracks as one ordered run of ((x1, y1), (x2, y2), z) segments, end to end (the net must be a chain)."""
    tree = Tree(board, net)
    nodes, lines = tree.reduced()
    adj = defaultdict(list)
    for k, line in enumerate(lines):
        adj[line["a"]].append(k)
        adj[line["b"]].append(k)
    ends = [n for n, ks in adj.items() if len(ks) == 1]
    if len(ends) != 2:
        raise SystemExit(f"net {net} is not a single chain of tracks ({len(ends)} ends)")
    segs, node, used = [], ends[0], set()
    while True:
        nxt = [k for k in adj[node] if k not in used]
        if not nxt:
            break
        k = nxt[0]
        used.add(k)
        line = lines[k]
        if line["points"]:
            seq = line["points"] if line["a"] == node else line["points"][::-1]
            segs += [(p, q, LAYER_Z[line["layer"]]) for p, q in zip(seq, seq[1:])]
        node = line["b"] if line["a"] == node else line["a"]
    return segs


def strip_filaments(poly, z: float, lines_across: int = 5):
    """A fill polygon as parallel filaments along its long axis, spread across its own mean width (area over length)."""
    n = len(poly)
    area = 0.5 * abs(sum(poly[k][0] * poly[(k + 1) % n][1] - poly[(k + 1) % n][0] * poly[k][1] for k in range(n)))
    if n < 3 or area <= 0:
        return []
    cx, cy = sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n
    sxx = sum((p[0] - cx) ** 2 for p in poly)
    syy = sum((p[1] - cy) ** 2 for p in poly)
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in poly)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    ux, uy = math.cos(theta), math.sin(theta)
    along = [(p[0] - cx) * ux + (p[1] - cy) * uy for p in poly]
    length = max(along) - min(along)
    if length <= 0:
        return []
    mid = (max(along) + min(along)) / 2
    width = area / length
    out = []
    for k in range(lines_across):
        off = (k + 0.5) / lines_across * width - width / 2
        ox, oy = cx + mid * ux - off * uy, cy + mid * uy + off * ux
        out.append(((ox - length / 2 * ux, oy - length / 2 * uy), (ox + length / 2 * ux, oy + length / 2 * uy), z))
    return out


def shunt_pickup(board: Board) -> Dict[str, float]:
    a, b = board.net_named("SHUNT_SENSE_IN"), board.net_named("SHUNT_SENSE_NEUTRAL")
    sa, sb = chain(board, a), chain(board, b)
    first_a, last_a = sa[0][0], sa[-1][1]
    if math.hypot(first_a[0] - sb[0][0][0], first_a[1] - sb[0][0][1]) > math.hypot(first_a[0] - sb[-1][1][0], first_a[1] - sb[-1][1][1]):
        sb = [(q, p, z) for p, q, z in sb[::-1]]
    # out along one, a straight closing run, back along the other, a closing run at the start
    loop_segs = list(sa) + [(sa[-1][1], sb[-1][1], sa[-1][2])] + [(q, p, z) for p, q, z in sb[::-1]] + [(sb[0][0], sa[0][0], sa[0][2])]
    loop = elements(loop_segs)
    total = 0.0
    segments = 0
    for (layer, net), polygons in sorted(board.fills.items()):
        if board.class_of(net) != "MainsTrunk":
            continue
        for poly in polygons:
            filaments = strip_filaments(poly, LAYER_Z[layer])
            if not filaments:
                continue
            # the whole current in every fill, each fill spread over its own width: an upper bound
            total += sum(abs(neumann(loop, elements([f]), 0.1)) for f in filaments) / len(filaments)
            segments += 1
    pts = [s[0] for s in loop_segs]
    area = 0.5 * abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])))
    i_rms, f_mains = 11.0, 50.0
    v_rms = 2 * math.pi * f_mains * total * i_rms
    signal = 21.2e-3                      # the shunt's signal at 15 A peak (R105 1 mohm), volts
    return {"shunt.kelvin_mm": round(sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q, _ in sa), 3),
            "shunt.loop_area_mm2": round(area, 3), "shunt.mutual_nh_upper": round(total * 1e9, 4), "shunt.trunk_segments": float(segments),
            "shunt.pickup_uv_rms_at_11a": round(v_rms * 1e6, 4), "shunt.pickup_pct_of_signal": round(100 * v_rms * math.sqrt(2) / signal, 5)}


# ---------------------------------------------------------------- skew
def skew(stats: Dict[str, dict]) -> Dict[str, float]:
    """Path-delay differences on the shared bus, from each net's driver-to-pad delays at the nominal outer height."""
    def d(short, pad):
        return stats[short]["paths"][pad]["delay_ns"]
    def only(short):
        # a two-pad net (the converter's branch behind its series resistor): the one path it has
        (path,) = stats[short]["paths"].values()
        return path["delay_ns"]
    out = {}
    out["skew.amc_sclk_to_din_ns"] = round(abs((d("SPI3_SCK", "R610.1") + only("AMC_SCLK_AMC")) - (d("SPI3_MOSI", "R611.1") + only("AMC_DIN_AMC"))), 4)
    for u, sck_pad, mosi_pad, miso_pad in (("U620", "U620.12", "U620.11", "U620.14"), ("U621", "U621.12", "U621.11", "U621.14")):
        # the clock and data reach the converters through R655 and R656
        sck = d("SPI3_SCK", "R655.1") + d("RTD_SCK", sck_pad)
        mosi = d("SPI3_MOSI", "R656.1") + d("RTD_MOSI", mosi_pad)
        out[f"skew.sck_to_mosi_{u}_ns"] = round(abs(sck - mosi), 4)
        out[f"skew.sck_to_miso_round_trip_{u}_ns"] = round(sck + d("SPI3_MISO", miso_pad), 4)
    return out


# ---------------------------------------------------------------- section 5: supply impedance
GND_NETS = ("GND",)


class Islands:
    """The tracks of one supply net as separate islands (the pour joins them), with the track path length between two pads."""

    def __init__(self, board: Board, net: str):
        tree = Tree(board, net)
        self.nodes, self.lines = tree.reduced()
        self.adj = defaultdict(list)
        for k, line in enumerate(self.lines):
            self.adj[line["a"]].append(k)
            self.adj[line["b"]].append(k)
        self.pad_node = {}
        for i, node in enumerate(self.nodes):
            for pad in node["pads"]:
                self.pad_node[(pad["ref"], pad["number"])] = i

    def path(self, a: Tuple[str, str], b: Tuple[str, str]):
        """(track mm, vias) from pad a to pad b along tracks, or None when no track joins them."""
        import heapq
        if a not in self.pad_node or b not in self.pad_node:
            return None
        start, goal = self.pad_node[a], self.pad_node[b]
        best = {start: (0.0, 0)}
        heap = [(0.0, 0, start)]
        while heap:
            d, v, n = heapq.heappop(heap)
            if n == goal:
                return d, v
            if (d, v) > best.get(n, (1e18, 0)):
                continue
            for k in self.adj[n]:
                line = self.lines[k]
                other = line["b"] if line["a"] == n else line["a"]
                nd, nv = d + (0.0 if line["layer"] in ("via", "pad") else line["length"]), v + (1 if line["layer"] == "via" else 0)
                if (nd, nv) < best.get(other, (1e18, 0)):
                    best[other] = (nd, nv)
                    heapq.heappush(heap, (nd, nv, other))
        return None


def caps_near(board: Board, net: str, pin: dict, radius: float = 12.0, fallback: int = 3) -> List[dict]:
    """The capacitors of the pin's supply net within `radius` mm of it; when fewer than two stand that close, the `fallback` nearest."""
    found = []
    seen = set()
    for pad in sorted(board.pads.get(net, []), key=lambda p: (math.hypot(p["x"] - pin["x"], p["y"] - pin["y"]), p["ref"], p["number"])):
        if not pad["ref"].startswith("C") or pad["ref"] == pin["ref"] or pad["ref"] in seen:
            continue
        seen.add(pad["ref"])
        found.append({"ref": pad["ref"], "number": pad["number"], "layer": pad["layers"][0] if pad["layers"] else "F.Cu",
                      "value_pf": part_value_pf(pad["value"]), "d_mm": math.hypot(pad["x"] - pin["x"], pad["y"] - pin["y"]), "x": pad["x"], "y": pad["y"]})
    near = [c for c in found if c["d_mm"] <= radius]
    return near if len(near) >= 2 else found[:fallback]


def ground_leg_mm(board: Board, cap_ref: str) -> float:
    """Distance from the capacitor's ground-side pad to the nearest ground via."""
    best = 0.0
    for pad in board.pads.get("GND", []):
        if pad["ref"] == cap_ref:
            best = min((math.hypot(pad["x"] - v[0], pad["y"] - v[1]) for v in board.vias.get("GND", [])), default=0.0)
    return best


VIA_NH_PER_MM = 0.5     # barrel inductance per millimetre of via, the study's 0.8 nH for the full 1.6 mm board
TRACK_NH_PER_MM = 0.28  # a 0.2 to 0.45 mm track over the plane


def via_nh(layer: str, to: str) -> float:
    return VIA_NH_PER_MM * abs(LAYER_Z[layer] - LAYER_Z[to])


def derate(value_pf: float, pessimistic: bool) -> float:
    if pessimistic:
        return 0.6
    return 0.8 if value_pf <= 150e3 else (0.6 if value_pf <= 12e6 else 0.5)


# the supply pins the study holds to the target impedance: (net, the parts whose pins on it count)
SUPPLY_PINS = [("+3V3", ("U401", "U601", "U620", "U621", "U630", "U631")), ("+5V_WT1", ("U630",)), ("+5V_WT2", ("U631",))]
# a capacitor of this size or more on the supply, or on the regulator behind it, helps every pin whatever its distance
BULK_PF = 1e6
BULK_NETS = {"+3V3": ("+3V3", "+3V3_REG"), "+5V_WT1": ("+5V_WT1",), "+5V_WT2": ("+5V_WT2",)}


def bulk_caps(board: Board, short: str, pin: dict, have: set) -> List[dict]:
    found = []
    for name in BULK_NETS[short]:
        for pad in board.pads.get(board.net_named(name), []):
            if pad["ref"].startswith("C") and pad["ref"] not in have and part_value_pf(pad["value"]) >= BULK_PF:
                have.add(pad["ref"])
                found.append({"ref": pad["ref"], "number": pad["number"], "layer": pad["layers"][0] if pad["layers"] else "F.Cu",
                              "value_pf": part_value_pf(pad["value"]), "d_mm": math.hypot(pad["x"] - pin["x"], pad["y"] - pin["y"]), "x": pad["x"], "y": pad["y"]})
    return sorted(found, key=lambda c: (c["d_mm"], c["ref"]))


def pdn_deck(board: Board) -> Tuple[str, List[dict]]:
    """One AC deck of every supply pin's local network: the capacitors near it, each behind its own loop inductance."""
    pins = []
    for net_short, refs in SUPPLY_PINS:
        net = board.net_named(net_short)
        for pad in board.pads.get(net, []):
            if pad["ref"] in refs:
                pins.append({"net": net, "short": net_short, "pad": pad})
    pins.sort(key=lambda p: (p["pad"]["ref"], int(re.sub(r"\D", "", p["pad"]["number"]) or 0), p["short"]))
    lines = ["* supply impedance at each supply pin, 1 A injected, base and pessimistic corners", "* generated by signal-study/run_study.py: do not edit"]
    meta = []
    names = []
    islands: Dict[str, Islands] = {}
    for corner, pess in (("base", False), ("pess", True)):
        for k, p in enumerate(pins):
            pad = p["pad"]
            node = f"p{k}_{corner}"
            caps = caps_near(board, p["net"], pad)
            caps += bulk_caps(board, p["short"], pad, {c["ref"] for c in caps})
            meta.append({"corner": corner, "pin": f"{pad['ref']}.{pad['number']}", "net": p["short"], "caps": caps})
            lines.append(f"I{node} 0 {node} DC 0 AC 1")
            isl = islands.setdefault(p["net"], Islands(board, p["net"]))
            for j, c in enumerate(caps):
                d = c["d_mm"]
                leg = ground_leg_mm(board, c["ref"])
                joined = isl.path((pad["ref"], pad["number"]), (c["ref"], c["number"]))
                pin_layer = pad["layers"][0] if pad["layers"] else "F.Cu"
                if joined:
                    # the pin and the capacitor are on one island of track: its length and vias are the connection
                    l_conn = TRACK_NH_PER_MM * joined[0] + 0.8 * joined[1]
                    c["via"] = "track"
                else:
                    # joined through the In2 pour: a via at each end and the spreading inductance of the plane pair between them,
                    # mu0 h / pi x ln(d / r) with h the In2 to In1 gap and r the via's radius
                    l_spread = 0.4 * 0.423 * math.log(max(d, 1.0) / 0.15)
                    l_conn = via_nh(pin_layer, "In2.Cu") + via_nh(c["layer"], "In2.Cu") + l_spread
                    c["via"] = "pour"
                esl = 0.8 if pess else 0.5
                mount = 1.0 if pess else 0.5
                ground_plane = "In1.Cu" if c["layer"] == "F.Cu" else "In4.Cu"
                l_tot = (l_conn + esl + mount + TRACK_NH_PER_MM * leg + via_nh(c["layer"], ground_plane)) * 1e-9
                esr = 0.05 if pess else 0.01
                cap = c["value_pf"] * 1e-12 * derate(c["value_pf"], pess)
                lines.append(f"R{node}_{j} {node} {node}_{j}a {esr}")
                lines.append(f"L{node}_{j} {node}_{j}a {node}_{j}b {l_tot:.5g}")
                lines.append(f"C{node}_{j} {node}_{j}b 0 {cap:.5g}")
                c["l_loop_nh"] = round(l_tot * 1e9, 3)
                c["ground_leg_mm"] = round(leg, 2)
            if not caps:
                lines.append(f"Rn{node} {node} 0 1e6")
            names.append(node)
    lines.append(".ac dec 40 1e5 1e9")
    lines.append(".control\nset wr_vecnames\nrun")
    lines.append("wrdata pdn.dat " + " ".join(f"mag(v({n}))" for n in names))
    lines.append(".endc\n.end")
    return "\n".join(lines) + "\n", meta


def run_pdn(board: Board, ngspice: str, outdir: str) -> Tuple[Dict[str, float], list]:
    from lines import run_ngspice, read_wrdata
    text, meta = pdn_deck(board)
    with open(os.path.join(outdir, "pdn.cir"), "w", encoding="utf-8") as handle:
        handle.write(text)
    run_ngspice(ngspice, "pdn.cir", outdir)
    dat = os.path.join(outdir, "pdn.dat")
    waves = read_wrdata(dat, len(meta))
    os.remove(dat)
    fig: Dict[str, float] = {}
    for m, (f, z) in zip(meta, waves):
        def at(freq):
            return min(zip(f, z), key=lambda p: abs(math.log(p[0] / freq)))[1]
        tag = f"pdn.{m['pin']}.{m['net']}.{m['corner']}"
        for label, freq in (("1mhz", 1e6), ("10mhz", 1e7), ("100mhz", 1e8)):
            fig[f"{tag}.z_{label}_ohm"] = round(at(freq), 4)
        above = next((fr for fr, mag in zip(f, z) if fr >= 1e6 and mag > 1.4), None)
        fig[f"{tag}.first_above_1v4_mhz"] = round(above / 1e6, 2) if above else -1.0
        above = next((fr for fr, mag in zip(f, z) if fr >= 1e6 and mag > 0.33), None)
        fig[f"{tag}.first_above_0v33_mhz"] = round(above / 1e6, 2) if above else -1.0
        fig[f"{tag}.cap_count"] = float(len(m["caps"]))
        fig[f"{tag}.nearest_cap_mm"] = round(m["caps"][0]["d_mm"], 2) if m["caps"] else -1.0
    return fig, meta
