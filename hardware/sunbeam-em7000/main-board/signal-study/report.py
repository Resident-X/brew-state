"""The tables the study's prose quotes, worked out from the figures and written as results.md beside them."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, List

import analysis
import netstats
import stackup
from board_model import Board

KEY_NETS = ["SPI3_SCK", "RTD_SCK", "AMC_SCLK", "SPI3_MOSI", "RTD_MOSI", "AMC_DIN", "SPI3_MISO", "AMC_DOUT_PIN", "AMC_CLKIN", "AMC_CLK_OUT", "USB_DP", "USB_DM",
            "HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"]
# the signals section 6 of the study names, with the net each is read on and the pad a probe reaches when no test point sits on it
ACCESS = ["SPI3_SCK", "SPI3_MOSI", "RTD_SCK", "RTD_MOSI", "AMC_SCLK", "AMC_DIN", "SPI3_MISO", "AMC_CLKIN", "USB_DP", "USB_DM", "HSE_IN", "LSE_IN", "NTC_COF", "NTC_STM",
          "NTC_WAND", "STMP_AN", "BREW_AN", "SPARE_AN2", "CURR1_AN", "CURR2_AN", "VREF+", "PT1_RTDINP", "PT2_RTDINP", "WT1_INA_P", "WT2_INA_P", "AMC_AIN1P",
          "+3V3", "+3V3A", "+5V"]


def md_table(header: List[str], rows: List[List[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def worst(figures: Dict[str, float], pattern: str, field: str, pick=max):
    rx = re.compile(pattern)
    values = [v for k, v in figures.items() if rx.match(k) and k.endswith("." + field)]
    return pick(values) if values else None


def results(board: Board, figures: Dict[str, float], info: dict) -> str:
    out = ["# Results of the signal study, as worked out by run_study.py", "", "Generated: do not edit. Every number is a figure of figures.json."]
    rows = []
    for layer in ("F.Cu", "In3.Cu"):
        for h in (stackup.H_OUTER_SWEEP if layer == "F.Cu" else (stackup.H_NOMINAL,)):
            rows.append([layer, f"{h:.2f}" if layer == "F.Cu" else "centred", figures[f"stackup.{layer}.h{h:.2f}.z0_ohm"], figures[f"stackup.{layer}.h{h:.2f}.delay_ps_per_mm"], figures[f"stackup.{layer}.h{h:.2f}.c_pf_per_mm"]])
    out += ["", "## Lines the field solver gives (0.2 mm track)", "", md_table(["Layer", "Outer dielectric mm", "Z0 ohm", "Delay ps/mm", "Capacitance pF/mm"], rows)]
    rows = []
    for short in KEY_NETS:
        net = board.net_named(short)
        s = info["nets"].get(net)
        if not s:
            continue
        layers = ", ".join(f"{k.replace('.Cu', '')} {v}" for k, v in s["by_layer"].items())
        paths = "; ".join(f"{p} {v['delay_ns']} ns ({v['length']} mm, straight {v['straight']})" for p, v in sorted(s["paths"].items()))
        rows.append([short, s["length"], layers, s["vias"], f"{100 * s['plane_fraction']:.0f} %", s["longest_no_plane"], s["stub"], paths])
    out += ["", "## Section 1: the nets", "", md_table(["Net", "Length mm", "Layers (mm)", "Vias", "Plane under", "Longest run with no plane mm", "Stub mm", "Driver to pad: delay"], rows)]
    ring: Dict[tuple, float] = defaultdict(float)
    pattern = re.compile(r"^(?:sck|mosi)\.h[\d.]+\.tr([\d.]+)\.r(\d+)\.clamp(\d)\.(U\d+|R\d+)\.\d+\.(?:overshoot_v|undershoot_v)$")
    for k, v in figures.items():
        m = pattern.match(k)
        if m:
            tr, rout, clamp, part = m.groups()
            group = "pad" if part.startswith("R") else "amc" if part == "U601" else "max"
            ring[(group, int(clamp), rout, tr)] = max(ring[(group, int(clamp), rout, tr)], v)
    rows = []
    groups = (("max", "MAX31865 pins (U620, U621 behind R655/R656)"), ("amc", "AMC pins (U601 behind R610/R611)"), ("pad", "Pads R610.1, R611.1 (before the 33 ohm)"))
    for group, label in groups:
        for clamp in (0, 1):
            row = [label, "no clamp" if clamp == 0 else "clamp diodes"]
            for rout in ("15", "50"):
                for tr in ("1", "2.5", "5", "10"):
                    row.append(f"{ring[(group, clamp, rout, tr)]:.2f}")
            rows.append(row)
    out += ["", "## Section 2: worst overshoot or undershoot in volts, over both signals, three heights and every receiver or pad of its group",
            "", md_table(["Receiver", "Clamp", "15 ohm 1 ns", "15 ohm 2.5 ns", "15 ohm 5 ns", "15 ohm 10 ns", "50 ohm 1 ns", "50 ohm 2.5 ns", "50 ohm 5 ns", "50 ohm 10 ns"], rows)]
    for corner, title in (("ibis", "the maker's IBIS driver corner at GPIO speed Low (ibis-low-speed.yaml)"),
                          ("fastest", "the maker's IBIS driver corner at the fastest GPIO speed (ibis-fastest-speed.yaml)")):
        rows = []
        for label, node in (("MAX31865 pin U620 (.12 SCK, .11 MOSI)", r"U620\.\d+"), ("MAX31865 pin U621 (.12 SCK, .11 MOSI)", r"U621\.\d+"),
                            ("AMC pin U601 (.18 SCLK, .20 DIN)", r"U601\.\d+"), ("Pads R610.1, R611.1", r"R61[01]\.1")):
            row = [label]
            for signal in ("sck", "mosi"):
                for clamp in (0, 1):
                    base = rf"^{signal}\.h[\d.]+\.{corner}\.clamp{clamp}\.{node}\."
                    row.append(f"{worst(figures, base, 'overshoot_v'):.3f} / {worst(figures, base, 'undershoot_v'):.3f}")
            rows.append(row)
        out += ["", f"## Section 2: {title}, worst overshoot / undershoot in volts over the three heights",
                "", md_table(["Node", "SCK no clamp", "SCK clamp diodes", "MOSI no clamp", "MOSI clamp diodes"], rows)]
    re_cross = max((v for k, v in figures.items() if k.endswith(".recross") and k.split(".")[0] in ("sck", "mosi", "miso")), default=0)
    out += ["", f"Largest number of threshold re-crossings in any run (both signals, every corner, every receiver): {re_cross:g}."]
    rows = []
    for source in ("AMC.r100", "AMC.r330", "AMC.r660", "U620.r50", "U620.r250", "U621.r50", "U621.r250"):
        rows.append([source, *[figures[f"miso.h{h:.2f}.{source}.added_ns"] for h in stackup.H_OUTER_SWEEP]])
    out += ["", "## Return path: delay the line and its load add at the controller's 70 percent threshold, ns", "",
            md_table(["Driver and output impedance", "0.07 mm", "0.10 mm", "0.20 mm"], rows)]
    keys = [k for k in figures if k.startswith("budget.")]
    out += ["", "## Read-back budget", "", md_table(["Figure", "Value"], [[k, figures[k]] for k in keys])]
    rows = []
    for short in ("HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"):
        rows.append([short, figures[f"crystal.{short}.track_mm"], *[figures[f"crystal.{short}.h{h:.2f}.stray_pf"] for h in stackup.H_OUTER_SWEEP]])
    out += ["", "## Section 3: board stray capacitance per node, pF", "", md_table(["Node", "Track mm", "0.07 mm", "0.10 mm", "0.20 mm"], rows)]
    rows = [[k, figures[k]] for k in figures if k.startswith("crystal.hse.") or k.startswith("crystal.lse.")]
    out += ["", md_table(["Figure", "Value"], rows)]
    rows = []
    for entry in analysis.FILTER_NETS:
        short, group = entry[0], entry[1]
        if f"sense.{short}.filter_pf" not in figures:
            continue
        rows.append([short, figures[f"sense.{short}.filter_pf"] / 1000.0, *[figures[f"sense.{short}.h{h:.2f}.step_uv"] for h in stackup.H_OUTER_SWEEP], f"{analysis.STEP_V[group] * 1e6:.4g}", figures[f"sense.{short}.worst_over_lsb"], figures[f"sense.{short}.corner_shift_pct"]])
    out += ["", "## Section 4: worst-case step injected onto each sense input", "", md_table(["Input", "Filter nF", "0.07 mm uV", "0.10 mm uV", "0.20 mm uV", "One converter step uV", "Worst / step", "Corner shift %"], rows)]
    rows = [[k, figures[k]] for k in figures if k.startswith("sense4.") or k.startswith("shunt.")]
    out += ["", md_table(["Figure", "Value"], rows)]
    rows = []
    for m in info["pdn"]:
        if m["corner"] != "base":
            continue
        tag = f"pdn.{m['pin']}.{m['net']}"
        caps = ", ".join(f"{c['ref']} {c['value_pf'] / 1000:g} nF {c['d_mm']:.1f} mm ({c['via']})" for c in m["caps"])
        rows.append([f"{m['pin']} ({m['net']})", caps, figures[f"{tag}.base.z_1mhz_ohm"], figures[f"{tag}.base.z_10mhz_ohm"], figures[f"{tag}.base.z_100mhz_ohm"], figures[f"{tag}.base.first_above_1v4_mhz"], figures[f"{tag}.pess.first_above_1v4_mhz"]])
    out += ["", "## Section 5: supply impedance at each supply pin, ohm (base corner), and the first frequency above 1.4 ohm, MHz (base, pessimistic; -1 none to 1 GHz)", "",
            md_table(["Pin", "Capacitors (distance, joined by)", "1 MHz", "10 MHz", "100 MHz", "First above 1.4 base", "pessimistic"], rows)]
    rows = []
    for short in ACCESS:
        net = board.net_named(short)
        pads = board.pads.get(net, []) if net else []
        tps = sorted({p["ref"] for p in pads if p["ref"].startswith("TP")})
        # with no test point, the pad of a passive part on the net is where a probe reaches it, else the controller or converter pin
        passive = sorted(f"{p['ref']}.{p['number']}" for p in pads if p["ref"][0] in "CR")
        other = sorted(f"{p['ref']}.{p['number']}" for p in pads if p["ref"][0] not in "CRT")
        probe = (passive or other or ["-"])[0]
        rows.append([short, ", ".join(tps) if tps else f"none: probe at {probe}"])
    out += ["", "## Section 6: bring-up access points on the board as it stands", "", md_table(["Signal", "Test point on its net"], rows)]
    return "\n".join(out) + "\n"
