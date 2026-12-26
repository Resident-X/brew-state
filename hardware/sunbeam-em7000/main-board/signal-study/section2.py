"""Section 2 driver: the SPI3 bus's three signals at three dielectric heights, and the figures the waveforms give.

The controller-driven signals are run over the swept edge and source resistance, and again at the driver corner the maker's
IBIS model gives for GPIO speed Low (ibis-low-speed.yaml) and for its fastest speed (ibis-fastest-speed.yaml), in decks of
their own.
"""

from __future__ import annotations

import concurrent.futures
import os
from typing import Dict, List, Tuple

import yaml

import lines as L
import stackup
from board_model import Board

# Thresholds as fractions of the supply. Sources: the datasheets named in circuit-proof/E_spi_bus.py (SBASA56 6.8; MAX31865;
# DS12110 Table 60). The AMC131M02 is stricter (0.8 / 0.2) than the MAX31865 and the controller (0.7 / 0.3).
THRESH = {"max": (0.7, 0.3), "amc": (0.8, 0.2), "mcu": (0.7, 0.3)}
SLAVE_EDGE_NS = 2.0            # the slaves' output edge, assumed (neither datasheet states one)
AMC_ROUT = (100.0, 330.0, 660.0)   # ohm: DOUT's output impedance up to the 1 mA VOH limit (SBASA56 6.8): (0.2 x 3.3 V)/1 mA = 660
MAX_ROUT = (50.0, 250.0)           # ohm: the MAX31865's SDO, to the 1.6 mA VOH limit


HERE = os.path.dirname(os.path.abspath(__file__))
# the maker's driver corners, by the name their figures and decks carry: speed Low, which the firmware sets, and the fastest speed
IBIS_RECORDS = {"ibis": "ibis-low-speed.yaml", "fastest": "ibis-fastest-speed.yaml"}


def ibis_corner(name: str = "ibis") -> dict:
    """A driver corner read from the maker's IBIS model: edge, source resistance and each signal's package pin."""
    def record(file):
        with open(os.path.join(HERE, file), encoding="utf-8") as handle:
            return yaml.safe_load(handle)
    return {**record(IBIS_RECORDS[name])["driver_corner"], "package_pins": record(IBIS_RECORDS["ibis"])["package_pins"]}


def ibis_copies(rx: List[Tuple[str, str, str]], pads: List[Tuple[str, str]], signal: str, corner: dict, name: str = "ibis") -> List[dict]:
    """The IBIS driver corner without and with clamp diodes: the swept network, driven through the package pin."""
    pin = corner["package_pins"][signal]
    copies = []
    for clamp in (0, 1):
        caps = {"drv": L.CTRL_PIN_C}
        for port, label, _ in rx:
            caps[port] = L.PIN_C
        copies.append({"key": (name, clamp), "driver": "drv", "rout": corner["rout_ohm"], "tr_ns": corner["edge_ns"], "clamp": clamp, "caps": caps,
                       "package": (pin["r_ohm"], pin["l_nh"] * 1e-9), "measure": [(port, label) for port, label, _ in rx] + pads})
    return copies


def forward_copies(rx: List[Tuple[str, str, str]], pads: List[Tuple[str, str]]) -> List[dict]:
    copies = []
    for tr in L.EDGES_NS:
        for rout in L.ROUT:
            for clamp in (0, 1):
                caps = {"drv": L.CTRL_PIN_C}
                for port, label, _ in rx:
                    caps[port] = L.PIN_C
                copies.append({"key": (tr, rout, clamp), "driver": "drv", "rout": rout, "tr_ns": tr, "clamp": clamp, "caps": caps,
                               "measure": [(port, label) for port, label, _ in rx] + pads})
    return copies


def decks_for(board: Board, solver: stackup.Solver, h: float) -> List[dict]:
    def n(short):
        net = board.net_named(short)
        if not net:
            raise SystemExit(f"net {short} is not on the board")
        return net
    sck, amc_sclk, rtd_sck = n("SPI3_SCK"), n("AMC_SCLK"), n("RTD_SCK")
    mosi, amc_din, rtd_mosi = n("SPI3_MOSI"), n("AMC_DIN"), n("RTD_MOSI")
    miso, amc_dout = n("SPI3_MISO"), n("AMC_DOUT_PIN")
    r = lambda ref: float(board.parts[ref]["value"].replace("k", "e3").split()[0])
    out = []
    out.append({
        "name": f"sck_h{h:.2f}", "signal": "sck", "h": h, "nets": [sck, amc_sclk, rtd_sck],
        "ports": {"U401.78": (sck, "drv"), "R655.1": (sck, "r655a"), "R655.2": (rtd_sck, "r655b"), "U620.12": (rtd_sck, "u620"), "U621.12": (rtd_sck, "u621"), "R610.1": (sck, "r610a"), "R610.2": (amc_sclk, "r610b"), "U601.18": (amc_sclk, "u601")},
        "series": [("r610a", "r610b", r("R610")), ("r655a", "r655b", r("R655"))],
        "copies": forward_copies([("u620", "U620.12", "max"), ("u621", "U621.12", "max"), ("u601", "U601.18", "amc")], [("r610a", "R610.1")]),
    })
    out.append({
        "name": f"mosi_h{h:.2f}", "signal": "mosi", "h": h, "nets": [mosi, amc_din, rtd_mosi],
        "ports": {"U401.80": (mosi, "drv"), "R656.1": (mosi, "r656a"), "R656.2": (rtd_mosi, "r656b"), "U620.11": (rtd_mosi, "u620"), "U621.11": (rtd_mosi, "u621"), "R611.1": (mosi, "r611a"), "R611.2": (amc_din, "r611b"), "U601.20": (amc_din, "u601")},
        "series": [("r611a", "r611b", r("R611")), ("r656a", "r656b", r("R656"))],
        "copies": forward_copies([("u620", "U620.11", "max"), ("u621", "U621.11", "max"), ("u601", "U601.20", "amc")], [("r611a", "R611.1")]),
    })
    swept_decks = (
        (out[0], [("u620", "U620.12", "max"), ("u621", "U621.12", "max"), ("u601", "U601.18", "amc")], [("r610a", "R610.1")]),
        (out[1], [("u620", "U620.11", "max"), ("u621", "U621.11", "max"), ("u601", "U601.20", "amc")], [("r611a", "R611.1")]),
    )
    for name in IBIS_RECORDS:
        corner = ibis_corner(name)
        for swept, rx, pads in swept_decks:
            out.append({**swept, "name": f"{name}_{swept['name']}", "copies": ibis_copies(rx, pads, swept["signal"], corner, name)})
    copies = []
    for source, label, routs in (("amc", "AMC", AMC_ROUT), ("u620", "U620", MAX_ROUT), ("u621", "U621", MAX_ROUT)):
        for rout in routs:
            caps = {"u620": L.PIN_C, "u621": L.PIN_C, "amc": L.PIN_C, "rx": L.CTRL_PIN_C}
            copies.append({"key": (label, rout), "driver": source, "rout": rout, "tr_ns": SLAVE_EDGE_NS, "clamp": 0, "caps": caps, "measure": [("rx", "U401.79")]})
    out.append({
        "name": f"miso_h{h:.2f}", "signal": "miso", "h": h, "nets": [miso, amc_dout],
        "ports": {"U401.79": (miso, "rx"), "U620.14": (miso, "u620"), "U621.14": (miso, "u621"), "R613.2": (miso, "r613b"), "R613.1": (amc_dout, "r613a"), "U601.12": (amc_dout, "amc")},
        "series": [("r613a", "r613b", r("R613"))],
        "copies": copies,
    })
    return out


def run_deck(spec: dict, board: Board, solver: stackup.Solver, ngspice: str, outdir: str) -> Dict[str, float]:
    deck_name = spec["name"] + ".cir"
    text, order, sub, dats = L.build_deck(f"{spec['name']} {spec['signal']}", spec["name"], board, solver, spec["h"], spec["nets"], spec["ports"], spec["series"], spec["copies"])
    # the AMC pin of the MISO deck joins its net to the resistor's first pad: the driver port is the pad itself
    with open(os.path.join(outdir, deck_name), "w", encoding="utf-8") as handle:
        handle.write(text)
    L.run_ngspice(ngspice, deck_name, outdir)
    waves = []
    for dat in (os.path.join(outdir, name) for name in dats):
        waves += L.read_wrdata(dat, len(order) // len(dats))
        os.remove(dat)
    figures: Dict[str, float] = {}
    h = spec["h"]
    for (key, label), (t, v) in zip(order, waves):
        if spec["signal"] in ("sck", "mosi"):
            if key[0] in IBIS_RECORDS:
                corner_name, clamp = key
                tr = ibis_corner(corner_name)["edge_ns"]
            else:
                tr, rout, clamp = key
                corner_name = f"tr{tr:g}.r{rout:g}"
            kind = "amc" if label.startswith("U601") else "max"
            vih, vil = (x * L.VDD for x in THRESH[kind])
            m = L.edge_metrics(t, v, vih, vil, tr)
            if label.startswith("R"):          # a series part's pad is no receiver: only its overshoot and undershoot are figures
                m = {name: m[name] for name in ("overshoot_v", "undershoot_v")}
            base = f"{spec['signal']}.h{h:.2f}.{corner_name}.clamp{clamp}.{label}"
            for name, value in m.items():
                figures[f"{base}.{name}"] = round(value, 4)
        else:
            source, rout = key
            rise0 = L.T_RISE_AT * 1e-9
            level = 0.7 * L.VDD
            crossed = L.crossings(t, v, level, True, rise0, L.T_FALL_AT * 1e-9)
            src = rise0 + 0.7 * SLAVE_EDGE_NS * 1e-9          # the source ramp's own 70 percent instant
            added = (crossed[0] - src) * 1e9 if crossed else float("nan")
            m = L.edge_metrics(t, v, level, 0.3 * L.VDD, SLAVE_EDGE_NS)
            base = f"miso.h{h:.2f}.{source}.r{rout:g}"
            figures[f"{base}.added_ns"] = round(added, 4)
            figures[f"{base}.recross"] = m["recross"]
    figures[f"{spec['signal']}.h{h:.2f}.track_c_pf"] = round(sub.total_c, 3)
    figures[f"{spec['signal']}.h{h:.2f}.vias"] = float(sub.vias)
    return figures


def run_all(board: Board, solver: stackup.Solver, ngspice: str, outdir: str, workers: int = 4) -> Dict[str, float]:
    specs = [s for h in stackup.H_OUTER_SWEEP for s in decks_for(board, solver, h)]
    # solver caches are filled serially before the pool starts, so no two threads run the same solve
    for spec in specs:
        L.Subckt("probe", board, spec["nets"], solver, spec["h"], spec["ports"])
    figures: Dict[str, float] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(lambda s: run_deck(s, board, solver, ngspice, outdir), specs):
            figures.update(part)
    return figures


# ---- the read-back budget: the figures it adds up are the datasheet's, named here with their source ----
T_CDD_NS = 80.0       # MAX31865: SCLK falling edge to SDO valid, 80 ns max, measured with 50 pF (circuit-proof E_spi_bus.py)
T_SU_MI_NS = 2.0      # STM32H743 SPI master: data input setup, DS12110 Table 106
T_P_SCDO_NS = 20.0    # AMC131M02: SCLK to DOUT valid, 20 ns max, SBASA56 6.10
MAKER_LOAD_PF = 50.0  # the load the maker measured tCDD with
CLOCKS_MHZ = (5.0, 4.0, 2.0)   # the MAX31865's limit, the limit the study asked of the firmware, and the clock the firmware runs


def budget(figures: Dict[str, float]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    arrival = max(figures[f"sck.h{h:.2f}.tr5.r50.clamp0.{rx}.delay_ns"] for h in stackup.H_OUTER_SWEEP for rx in ("U620.12", "U621.12"))
    added_max = max(figures[f"miso.h{h:.2f}.{src}.r250.added_ns"] for h in stackup.H_OUTER_SWEEP for src in ("U620", "U621"))
    added_amc = max(figures[f"miso.h{h:.2f}.AMC.r660.added_ns"] for h in stackup.H_OUTER_SWEEP)
    total_max = T_CDD_NS + added_max + arrival + T_SU_MI_NS
    total_amc = T_P_SCDO_NS + added_amc + arrival + T_SU_MI_NS
    out["budget.sck_arrival_ns"] = round(arrival, 3)
    out["budget.max31865.added_ns"] = round(added_max, 3)
    out["budget.max31865.total_ns"] = round(total_max, 3)
    out["budget.amc.added_ns"] = round(added_amc, 3)
    out["budget.amc.total_ns"] = round(total_amc, 3)
    for mhz in CLOCKS_MHZ:
        half = 500.0 / mhz
        out[f"budget.max31865.margin_ns.{mhz:g}mhz"] = round(half - total_max, 3)
        out[f"budget.amc.margin_ns.{mhz:g}mhz"] = round(half - total_amc, 3)
    for h in stackup.H_OUTER_SWEEP:
        load = figures[f"miso.h{h:.2f}.track_c_pf"] + figures[f"miso.h{h:.2f}.vias"] * 0.4 + 2 * L.PIN_C * 1e12 + L.CTRL_PIN_C * 1e12
        out[f"budget.miso.h{h:.2f}.load_pf"] = round(load, 3)
    return out
