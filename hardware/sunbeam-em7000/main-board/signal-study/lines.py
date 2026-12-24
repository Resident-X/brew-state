"""Section 2 of the study: transmission-line transients of the SPI3 bus and the converter's clock branch, in ngspice.

Each routed net becomes lossless lines (Z0 and delay from the field solver for its layer, width and outer dielectric
height) joined at the nodes the extraction found; a via is 0.8 nH in series and 0.4 pF to ground; the series parts
(R610, R611, R613, 33 ohm; R655, R656, 68 ohm) and the receivers' pin capacitance are lumped. One deck holds one signal's network at one dielectric height and runs its corners one after another, so a deck
is one ngspice process. The deck, ngspice's log
and the figures worked out from the waveforms are the outputs.
"""

from __future__ import annotations

from array import array
import math
import os
import re
import subprocess
from typing import Dict, List, Tuple

from board_model import Board, Tree
import stackup

VDD = 3.3
VIA_L = 0.8e-9
VIA_C = 0.4e-12
TIE_OHM = "1m"           # a joint of two nodes that are one piece of copper; at 1 micro-ohm beside a via's 0.8 nH the transient solver's step collapses
PIN_C = 8e-12            # a receiver's pin and its bond, the study's assumption
CTRL_PIN_C = 5e-12       # the controller's pin (DS12110 Table 50, CIO typical)
EDGES_NS = (1.0, 2.5, 5.0, 10.0)
ROUT = (15.0, 50.0)
T_RISE_AT = 5.0          # ns, when the source starts to rise
T_FALL_AT = 65.0         # ns, when it starts to fall
T_STOP = 130.0           # ns
OFF_OHM = 1e12           # a source that does not drive in a corner
OFF_RAIL = 1000.0        # V: how far a clamp rail is moved for a corner without clamps
MIN_TD = 40e-12          # s: a line shorter than this (about 6 mm) is a lumped pi section of its own L and C


def node_name(tag: str, i: int) -> str:
    return f"{tag}_{i}"


class Subckt:
    """The routed network of one or more nets, with named pad ports."""

    def __init__(self, name: str, board: Board, nets: List[str], solver: stackup.Solver, h: float, ports: Dict[str, Tuple[str, str]]):
        self.name = name
        self.lines: List[str] = []
        self.port_nodes: Dict[str, str] = {}
        self.total_c = 0.0       # pF of track capacitance to the plane, for the load a net carries
        self.vias = 0
        for k, net in enumerate(nets):
            tree = Tree(board, net)
            nodes, lines = tree.reduced()
            tag = f"n{k}"
            for i, node in enumerate(nodes):
                for pad in node["pads"]:
                    key = f"{pad['ref']}.{pad['number']}"
                    if key in ports and ports[key][0] == net:
                        self.port_nodes[ports[key][1]] = node_name(tag, i)
            for j, line in enumerate(lines):
                a, b = node_name(tag, line["a"]), node_name(tag, line["b"])
                if line["layer"] == "pad":
                    self.lines.append(f"Rtie{k}_{j} {a} {b} {TIE_OHM}")
                elif line["layer"] == "via":
                    mid = f"{tag}_v{j}"
                    self.lines.append(f"Lv{k}_{j} {a} {mid} {VIA_L:.4g}")
                    self.lines.append(f"Rv{k}_{j} {mid} {b} {TIE_OHM}")
                    self.lines.append(f"Cv{k}_{j} {b} 0 {VIA_C:.4g}")
                    self.vias += 1
                else:
                    z0, ps_per_mm, c_pf_mm = solver.line(line["layer"], line["width"], h)
                    td = line["length"] * ps_per_mm * 1e-12
                    self.total_c += c_pf_mm * line["length"]
                    if td < MIN_TD:
                        self.lines.append(f"Ls{k}_{j} {a} {b} {z0 * td:.4g}")
                        self.lines.append(f"Cpa{k}_{j} {a} 0 {td / z0 / 2:.4g}")
                        self.lines.append(f"Cpb{k}_{j} {b} 0 {td / z0 / 2:.4g}")
                    else:
                        self.lines.append(f"T{k}_{j} {a} 0 {b} 0 Z0={z0:.5g} TD={td:.5g}")
            # the vias of the net that no line carries (a stub) still load the node
            for via in tree.vias:
                if len(via["nodes"]) == 1:
                    self.lines.append(f"Cs{k}_{via['nodes'][0]} {node_name(tag, via['nodes'][0])} 0 {VIA_C:.4g}")
                    self.vias += 1
        self.vias_pf = self.vias * VIA_C * 1e12

    def text(self) -> str:
        ports = list(self.port_nodes)
        # the subcircuit's own port names are the pad ports; internal node names are renamed to ports where a pad sits
        body = []
        rename = {v: k for k, v in self.port_nodes.items()}
        for line in self.lines:
            parts = line.split()
            head = parts[:1]
            nodes = parts[1:]
            out = [head[0]]
            for tok in nodes:
                out.append(rename.get(tok, tok) if re.match(r"^n\d+_\w+$", tok) else tok)
            body.append(" ".join(out))
        return f".subckt {self.name} {' '.join(ports)}\n" + "\n".join(body) + f"\n.ends {self.name}\n"


def pulse_values(tr_ns: float) -> str:
    return f"0 {VDD} {T_RISE_AT}n {tr_ns}n {tr_ns}n {T_FALL_AT - T_RISE_AT - tr_ns}n {T_STOP * 2}n"


def pulse(tr_ns: float) -> str:
    return f"PULSE({pulse_values(tr_ns)})"


def wrdata_vectors(names: List[str]) -> str:
    return " ".join(f"v({n})" for n in names)


def run_ngspice(ngspice: str, deck: str, workdir: str) -> str:
    """Run a deck; return its log text. A run ngspice gave up on is an error even where a later corner ran."""
    log = deck[:-4] + ".log"
    done = subprocess.run([ngspice, "-b", deck, "-o", log], cwd=workdir, capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        raise RuntimeError(f"ngspice failed on {deck}: {done.stderr or done.stdout}")
    path = os.path.join(workdir, log)
    full = open(path, encoding="utf-8", errors="replace").read().splitlines()
    if any("run simulation(s) aborted" in line for line in full):
        raise RuntimeError(f"ngspice gave up on a corner of {deck}: see {path}")
    # the log lists every node's starting voltage, thousands of lines; the committed log keeps its header and its closing lines
    keep = full[:12] + ["... (node listing trimmed)"] + [l for l in full[-12:] if l.strip()]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(keep) + "\n")
    return "\n".join(keep)


def read_wrdata(path: str, n_vectors: int):
    """Parse wrdata output: per vector a time column then a value column. Returns list of (times, values).

    One transient writes the same time column for every vector, so it is held once and shared; the columns are
    packed doubles, not lists of Python floats, which is what keeps a deck of hundreds of thousands of rows small.
    """
    times = array("d")
    cols = [array("d") for _ in range(n_vectors)]
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) != 2 * n_vectors:
                continue
            try:
                values = [float(tok) for tok in parts]
            except ValueError:
                continue                          # the header line of vector names
            if any(x != values[0] for x in values[2::2]):
                raise RuntimeError(f"{path}: the vectors of one run do not share a time column")
            times.append(values[0])
            for i in range(n_vectors):
                cols[i].append(values[2 * i + 1])
    return [(times, cols[i]) for i in range(n_vectors)]


def crossings(t: List[float], v: List[float], level: float, rising: bool, start: float = -1e9, stop: float = 1e9) -> List[float]:
    out = []
    for i in range(1, len(t)):
        if t[i] < start or t[i - 1] > stop:
            continue
        a, b = v[i - 1], v[i]
        if (rising and a < level <= b) or (not rising and a > level >= b):
            out.append(t[i - 1] + (t[i] - t[i - 1]) * (level - a) / (b - a))
    return out


def edge_metrics(t, v, vih: float, vil: float, tr_ns: float) -> Dict[str, float]:
    """Overshoot, undershoot, threshold re-crossings and the 50 percent delay of one receiver's waveform."""
    rise0, fall0 = T_RISE_AT * 1e-9, T_FALL_AT * 1e-9
    hi = [x for x, tt in zip(v, t) if tt >= rise0]
    ovs = max(hi) - VDD
    lo = [x for x, tt in zip(v, t) if tt >= fall0]
    uds = max(0.0, -min(lo))
    up = crossings(t, v, vih, True, rise0, fall0)
    recross = 0
    if up:
        recross += len(crossings(t, v, vih, False, up[0], fall0))
    down = crossings(t, v, vil, False, fall0)
    if down:
        recross += len(crossings(t, v, vil, True, down[0], 1e9))
    half = crossings(t, v, VDD / 2, True, rise0, fall0)
    src_half = rise0 + tr_ns * 1e-9 / 2
    delay = (half[0] - src_half) * 1e9 if half else float("nan")
    return {"overshoot_v": ovs, "undershoot_v": uds, "recross": float(recross), "delay_ns": delay}


def build_deck(title: str, dat_stem: str, board: Board, solver: stackup.Solver, h: float, nets: List[str], ports: Dict[str, Tuple[str, str]],
               series: List[Tuple[str, str, float]], copies: List[dict]) -> Tuple[str, List[Tuple[tuple, str]], "Subckt", List[str]]:
    """A deck with one routed network, run once for each corner, one corner after another.

    `ports` maps 'REF.PAD' to (net, port name); `series` is (port a, port b, ohms), the lumped parts that join two ports;
    each copy is one corner, {key, driver, rout, tr_ns, clamp, caps: {port: farads}, measure: [(port, label)]}, and may name
    package: (ohms, henries), the driver pin's series resistance and inductance between the source resistance and the port.
    The corners of a deck share their port capacitances, their package and their measured ports. Between runs the control
    script alters the source's edge, the source resistances (a port that does not drive in a corner sits behind OFF_OHM) and
    the clamp rails (moved OFF_RAIL volts away, where the diodes never conduct, for a corner without clamps). The corners are
    not held side by side in one run: the lines' reflections then give the solver breakpoints closer together than it can step.
    Returns the deck text, the (key, label) of each waveform in the order the runs write them, the subcircuit and each run's data file.
    """
    sub = Subckt("net", board, nets, solver, h, ports)
    for shared in ("caps", "measure", "package"):
        if any(copy.get(shared) != copies[0].get(shared) for copy in copies):
            raise ValueError(f"{title}: the corners of one deck must share {shared}")
    first = copies[0]
    drivers = sorted({copy["driver"] for copy in copies})
    clamped = any(copy.get("clamp") for copy in copies)
    lines = [f"* {title}", "* generated by signal-study/run_study.py: do not edit", sub.text()]
    lines.append(f"Xnet {' '.join(sub.port_nodes)} net")
    lines.append(f"Vsrc src 0 {pulse(first['tr_ns'])}")
    for port in drivers:
        ohms = first["rout"] if port == first["driver"] else OFF_OHM
        if "package" in first:
            r_pin, l_pin = first["package"]
            lines += [f"Ro_{port} src {port}_die {ohms}", f"Lpk_{port} {port}_die {port}_pk {l_pin:.4g}", f"Rpk_{port} {port}_pk {port} {r_pin:.4g}"]
        else:
            lines.append(f"Ro_{port} src {port} {ohms}")
    for a, b, ohms in series:
        lines.append(f"R_{a}_{b} {a} {b} {ohms}")
    for port, farads in first["caps"].items():
        lines.append(f"C_{port} {port} 0 {farads:.4g}")
        if clamped and port not in drivers:
            lines += [f"D_{port}a {port} rail_hi DCLAMP", f"D_{port}b rail_lo {port} DCLAMP"]
    if clamped:
        lines += [f"Vrail_hi rail_hi 0 {VDD}", "Vrail_lo rail_lo 0 0", ".model DCLAMP D(IS=1e-14 N=1 RS=2)"]
    vectors = wrdata_vectors([port for port, _ in first["measure"]])
    # only the measured nodes are kept: ngspice otherwise holds every node and branch for all the time points
    lines += [f".save {vectors}", f".tran 20p {T_STOP}n 0 20p", ".control", "set wr_vecnames"]
    order: List[Tuple[tuple, str]] = []
    dats: List[str] = []
    for n, copy in enumerate(copies):
        lines.append(f"* corner {' '.join(str(part) for part in copy['key'])}")
        lines.append(f"alter @vsrc[pulse] = [ {pulse_values(copy['tr_ns'])} ]")
        for port in drivers:
            lines.append(f"alter ro_{port} = {copy['rout'] if port == copy['driver'] else OFF_OHM}")
        if clamped:
            lines += [f"alter vrail_hi = {VDD if copy.get('clamp') else VDD + OFF_RAIL}", f"alter vrail_lo = {0 if copy.get('clamp') else -OFF_RAIL}"]
        dats.append(f"{dat_stem}.{n}.dat")
        lines += ["run", f"wrdata {dats[-1]} {vectors}", "destroy all"]
        order += [(copy["key"], label) for _, label in copy["measure"]]
    lines.append(".endc\n.end")
    return "\n".join(lines) + "\n", order, sub, dats
