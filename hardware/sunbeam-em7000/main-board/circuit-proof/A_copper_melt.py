#!/usr/bin/env python3
"""What a shorted varistor and a shorted hot-water valve coil do to the board's own mains copper, read from the finished board file.

Run:  python3 A_copper_melt.py > A_copper_melt.out     (needs numpy and shapely; about two minutes; exit 0 when no check fails)

The copper is what main-board.kicad_pcb holds: every filled pour, track, pad and via of the net, layer by layer.

Entry copper. A short across RV101 carries the mains fault through J102, LINE_IN, F101, LINE, RV101, NEUTRAL, R105, NEUTRAL_IN and
J103. Each of the four nets is solved as thin sheets on a square grid: the current is driven from the terminal it enters by to the
terminal it leaves by, each sheet's resistance following its own temperature, and the sheets are joined where a plated hole passes
through them. The heat stays in the copper and spreads only along it: none is given to the laminate, the solder, the leads or the
air, which is the worst case. The energy (the integral of current squared over time) at which the first copper reaches 1084 degC is
the energy at which it starts to melt. The net is solved with its sheets together, which gives the share each face carries where the
copper is narrowest, and again with each face that reaches both terminals carrying the whole current alone, which is the bound for
a face whose neighbour carries nothing.

Current: 1700 A, over the 1673 A the thermistor-free supply fault of b_branch_fuse.py gives, and 600 A, near the current at which
F101's 500 A2s takes one and a half milliseconds. The faster fault leaves less time for the heat to spread, so it is the lower
figure. Start temperature: 85 degC, over the hottest entry copper in service.

Copper: resistivity 1.678e-8 ohm m at 20 degC to 10.17e-8 at 1084 degC and specific heat 385 to 500 J/kgK over the same range
(Matula 1979 and the CRC Handbook tables), density 8960. Thickness: 35 um outer (1 oz finished), 15.2 um inner (0.5 oz, the maker's
stack-up figure); `least copper` repeats each figure at 90 percent of that thickness, where the energy falls to 81 percent.

Fuses, each maker's published melting energy at its rated breaking test: F101 SETfuse SCT520PT10A250V 500 A2s, F731 SCT520T0.5A250V
0.14 A2s (SETfuse SCT520 sheet, page 2, typical); Littelfuse 215 series sheet, page 2: 0.4 A 1.325 A2s, 0.5 A 0.42 A2s.
SETfuse gives no total clearing energy, so the margin over F101 is over its melting figure alone.
"""
import os
import sys

import numpy as np
from shapely import contains_xy, prepare
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
import board_geometry  # noqa: E402
import sexpr  # noqa: E402

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


T_K = np.array([293, 400, 500, 600, 700, 800, 900, 1000, 1200, 1357]) - 273.15
RHO = np.array([1.678, 2.402, 3.090, 3.792, 4.514, 5.262, 6.041, 6.858, 8.626, 10.17]) * 1e-8
CP = np.array([385, 398, 408, 417, 425, 433, 442, 452, 473, 500.0])
DENSITY, MELT, CONDUCT = 8960.0, 1084.0, 350.0
START = 85.0
THICK = {"F.Cu": 0.035, "B.Cu": 0.035, "In2.Cu": 0.0152, "In3.Cu": 0.0152}
F101_MELT = 500.0
GRID = 0.25

ENTRY = "/Mains entry and load feed/"
BOARD = sexpr.parse_one(open(os.path.join(HERE, "..", "main-board.kicad_pcb")).read())
PADS = board_geometry.pads(BOARD)


def strip_constant():
    """A2s per mm4 of cross-section squared for copper to go from the start temperature to melting with no heat lost."""
    t = np.linspace(START, MELT, 4000)
    y = DENSITY * np.interp(t, T_K, CP) / np.interp(t, T_K, RHO)
    return float(np.sum((y[1:] + y[:-1]) / 2 * np.diff(t))) * 1e-12


def fields(node):
    return {c[0]: c[1:] for c in node if isinstance(c, list)}


def points(node):
    return [(float(p[1]), float(p[2])) for p in node if isinstance(p, list) and p[0] == "xy"]


def pad_shape(pad):
    return Polygon(pad.outline()).buffer(0)


def copper(net, layer):
    """All the copper of a net on one layer."""
    out = []
    for item in BOARD:
        if not isinstance(item, list):
            continue
        f = fields(item)
        if item[0] == "zone" and f.get("net") == [net]:
            for part in item:
                if isinstance(part, list) and part[0] == "filled_polygon" and fields(part)["layer"] == [layer]:
                    out.append(Polygon(points(next(c for c in part if isinstance(c, list) and c[0] == "pts"))).buffer(0))
        elif item[0] == "segment" and f["net"] == [net] and f["layer"] == [layer]:
            out.append(LineString([[float(v) for v in f["start"]], [float(v) for v in f["end"]]]).buffer(float(f["width"][0]) / 2))
        elif item[0] == "via" and f["net"] == [net]:
            out.append(Point([float(v) for v in f["at"][:2]]).buffer(float(f["size"][0]) / 2))
    out += [pad_shape(p) for p in PADS if p.net == net and p.on(layer)]
    return unary_union(out)


def pads_at(*names):
    return [pad_shape(p) for p in PADS if (p.reference, p.number) in names]


def through(net):
    """Every plated hole of the net, as the disc over which it joins the sheets."""
    vias = [Point([float(v) for v in fields(i)["at"][:2]]).buffer(float(fields(i)["size"][0]) / 2)
            for i in BOARD if isinstance(i, list) and i[0] == "via" and fields(i)["net"] == [net]]
    return vias + [pad_shape(p) for p in PADS if p.net == net and "*.Cu" in p.layers]


def narrowest(shape, start, end):
    """The widest round tool that still passes from one terminal to the other inside the copper: the path's narrowest width."""
    low, high = 0.0, 40.0
    while high - low > 0.005:
        w = (low + high) / 2
        inside = shape.buffer(-w / 2)
        parts = list(getattr(inside, "geoms", [inside]))
        ok = any(not p.is_empty and any(p.distance(s) <= w / 2 + 1e-6 for s in start) and any(p.distance(e) <= w / 2 + 1e-6 for e in end)
                 for p in parts)
        low, high = (w, high) if ok else (low, w)
    return low


class Sheets:
    """The net's copper on a grid, one sheet per layer, joined at the plated holes."""

    def __init__(self, net, layers, start, end):
        shapes = {l: copper(net, l) for l in layers}
        box = unary_union(list(shapes.values())).bounds
        x = np.arange(box[0] - GRID, box[2] + 2 * GRID, GRID)
        y = np.arange(box[1] - GRID, box[3] + 2 * GRID, GRID)
        self.X, self.Y = np.meshgrid(x, y)
        self.mask = []
        for l in layers:
            prepare(shapes[l])
            self.mask.append(contains_xy(shapes[l], self.X, self.Y))
        self.mask = np.array(self.mask)
        self.thick = np.array([THICK[l] * 1e-3 for l in layers])[:, None, None]
        joined = np.zeros(self.X.shape, bool)
        for d in through(net):
            joined |= contains_xy(d, self.X, self.Y)
        self.joined = joined
        self.start = np.zeros(self.mask.shape, bool)
        self.end = np.zeros(self.mask.shape, bool)
        for where, target in ((start, self.start), (end, self.end)):
            for s in where:
                target |= contains_xy(s, self.X, self.Y)[None]
        self.start &= self.mask
        self.end &= self.mask
        self.keep_reached()
        self.v = np.where(self.start, 1.0, 0.0)

    def keep_reached(self):
        """Drop copper that no path joins to the entry terminal, which carries nothing and would leave the solution loose."""
        seen = self.start.copy()
        while True:
            n = seen.copy()
            n[:, 1:] |= seen[:, :-1]; n[:, :-1] |= seen[:, 1:]; n[:, :, 1:] |= seen[:, :, :-1]; n[:, :, :-1] |= seen[:, :, 1:]
            n |= seen.any(axis=0)[None] & self.joined[None]
            n &= self.mask
            if (n == seen).all():
                break
            seen = n
        self.mask = seen
        self.end &= seen

    def conductances(self, temp):
        s = np.where(self.mask, self.thick / np.interp(temp, T_K, RHO), 0.0)
        with np.errstate(divide="ignore", invalid="ignore"):
            gx = np.where(self.mask[:, :, 1:] & self.mask[:, :, :-1], 2 / (1 / s[:, :, 1:] + 1 / s[:, :, :-1]), 0.0)
            gy = np.where(self.mask[:, 1:] & self.mask[:, :-1], 2 / (1 / s[:, 1:] + 1 / s[:, :-1]), 0.0)
        gz = np.where(self.mask[1:] & self.mask[:-1] & self.joined[None], 20 * s.max(), 0.0) if len(s) > 1 else None
        return gx, gy, gz

    @staticmethod
    def flow(v, g):
        gx, gy, gz = g
        out = np.zeros_like(v)
        d = gx * (v[:, :, 1:] - v[:, :, :-1]); out[:, :, 1:] += d; out[:, :, :-1] -= d
        d = gy * (v[:, 1:] - v[:, :-1]); out[:, 1:] += d; out[:, :-1] -= d
        if gz is not None:
            d = gz * (v[1:] - v[:-1]); out[1:] += d; out[:-1] -= d
        return out

    def solve(self, temp):
        """Potentials for one volt between the terminals: conjugate gradients from the last solution."""
        g = self.conductances(temp)
        gx, gy, gz = g
        diag = np.zeros_like(self.v)
        diag[:, :, 1:] += gx; diag[:, :, :-1] += gx; diag[:, 1:] += gy; diag[:, :-1] += gy
        if gz is not None:
            diag[1:] += gz; diag[:-1] += gz
        free = self.mask & ~self.start & ~self.end & (diag > 0)
        inv = np.where(free, 1 / np.where(diag > 0, diag, 1), 0.0)
        v = np.where(self.start, 1.0, np.where(self.end, 0.0, self.v))
        r = np.where(free, -self.flow(v, g), 0.0)
        z = r * inv; p = z; rz = (r * z).sum(); rz0 = (diag * self.start).sum()
        for _ in range(6000):
            if rz <= 1e-12 * rz0:
                break
            ap = np.where(free, self.flow(p, g), 0.0)
            a = rz / (p * ap).sum()
            v = v + a * p; r = r - a * ap; z = r * inv
            new = (r * z).sum(); p = z + new / rz * p; rz = new
        self.v = v
        self.g = g
        return self.flow(v, g)[self.start].sum()     # amperes at one volt

    def heat(self):
        """Watts in each cell at one volt between the terminals."""
        gx, gy, _ = self.g
        v, q = self.v, np.zeros_like(self.v)
        d = gx * (v[:, :, 1:] - v[:, :, :-1]) ** 2 / 2; q[:, :, 1:] += d; q[:, :, :-1] += d
        d = gy * (v[:, 1:] - v[:, :-1]) ** 2 / 2; q[:, 1:] += d; q[:, :-1] += d
        return q

    def share(self, amps, where):
        """The share of the current each sheet carries across the row of the grid that holds the point."""
        _, gy, _ = self.g
        row = int(np.argmin(abs(self.Y[:, 0] - where[1])))
        row = min(row, gy.shape[1] - 1)
        across = abs((gy[:, row] * (self.v[:, row + 1] - self.v[:, row])).sum(axis=1))
        gx = self.g[0]
        col = min(int(np.argmin(abs(self.X[0] - where[0]))), gx.shape[2] - 1)
        along = abs((gx[:, :, col] * (self.v[:, :, col + 1] - self.v[:, :, col])).sum(axis=1))
        best = across if across.sum() > along.sum() else along
        return best / best.sum()

    def energy_to_melt(self, amps, limit=6000.0, solve_every=20.0):
        temp = np.full(self.mask.shape, START)
        cell = (GRID * 1e-3) ** 2
        dt = min(solve_every / 4 / amps ** 2, 0.2 * (GRID * 1e-3) ** 2 / 1.2e-4)
        gk = [np.where(self.mask[:, :, 1:] & self.mask[:, :, :-1], CONDUCT * self.thick, 0.0),
              np.where(self.mask[:, 1:] & self.mask[:, :-1], CONDUCT * self.thick, 0.0), None]
        done, next_solve, at500 = 0.0, 0.0, None
        while done < limit:
            if done >= next_solve:
                total = self.solve(temp)
                watts = self.heat() * (amps / total) ** 2
                next_solve += solve_every
                if not hasattr(self, "ohms"):
                    self.ohms = 1 / total
                    self.cold_v = self.v.copy(); self.cold_g = self.g
            c = DENSITY * np.interp(temp, T_K, CP) * self.thick * cell
            temp = np.where(self.mask, temp + dt * (watts - self.flow(temp, gk)) / c, START)
            done += amps ** 2 * dt
            if at500 is None and done >= F101_MELT:
                at500 = temp.max()
            hot = np.sort(temp, axis=None)[-3]          # three cells together, so one ragged edge cell does not decide it
            if hot >= MELT:
                break
        spot = np.unravel_index(np.argmax(temp), temp.shape)
        self.hot = (round(float(self.X[spot[1], spot[2]]), 1), round(float(self.Y[spot[1], spot[2]]), 1), spot[0])
        return (done if hot >= MELT else None), at500, temp.max()


K = strip_constant()
print(f"copper from {START:.0f} degC to the start of melting, no heat lost: {K:.0f} A2s per mm4 (a strip melts at that times its cross-section squared)\n")

# name, net, sheets, the terminals the fault current runs between, and the narrow stretch where the faces' shares are read
PATHS = [
    ("LINE_IN, J102 to F101", ENTRY + "LINE_IN", ("F.Cu", "B.Cu"), [("J102", "1")], [("F101", "1")]),
    ("LINE, F101 to RV101", "/LINE", ("F.Cu", "B.Cu"), [("F101", "2")], [("RV101", "1")]),
    ("NEUTRAL, RV101 to R105", "/NEUTRAL", ("F.Cu", "In2.Cu", "B.Cu"), [("RV101", "2")], [("R105", "4")]),
    ("NEUTRAL_IN, R105 to J103", ENTRY + "NEUTRAL_IN", ("F.Cu", "B.Cu"), [("R105", "1")], [("J103", "1")]),
]

FAULTS = (600.0, 1700.0)
lowest = {}


def run(label, net, layers, start, end, amps):
    """One solution: the resistance at the start temperature, the energy to melt and where, and the hottest copper when F101 melts."""
    s = Sheets(net, layers, start, end)
    if not s.end.any():
        return None
    melt, at500, hottest = s.energy_to_melt(amps)
    where = f"first at ({s.hot[0]:.1f}, {s.hot[1]:.1f}) mm on {layers[s.hot[2]]}" if melt else ""
    text = f"starts to melt at {melt:.0f} A2s, {where}" if melt else f"no melting to 6000 A2s ({hottest:.0f} degC there)"
    print(f"  {label}, {amps:.0f} A: {1e3 * s.ohms:.2f} mohm at {START:.0f} degC, {text}; hottest copper as F101 melts {at500:.0f} degC")
    return melt or 6000.0, s


print("Entry copper, RV101 shorted")
for name, net, layers, a, b in PATHS:
    start, end = pads_at(*a), pads_at(*b)
    print(name + ":")
    energies = []
    for amps in FAULTS:
        got = run("all faces together", net, layers, start, end, amps)
        energies.append(got[0])
    s = got[1]
    s.v, s.g = s.cold_v, s.cold_g
    share = s.share(1.0, (s.hot[0], s.hot[1]))
    print("  share of the current at the copper that melts first: "
          + ", ".join(f"{l} {100 * x:.0f} percent" for l, x in zip(layers, share)))
    lowest[name] = min(energies)

print("One face carrying the whole current, its neighbour carrying none")
J110 = [("J110", "1")]
K201 = [("K201", "14")]
ALONE = [
    ("LINE_IN, J102 to F101, front", ENTRY + "LINE_IN", "F.Cu", [("J102", "1")], [("F101", "1")]),
    ("LINE_IN, J102 to F101, back", ENTRY + "LINE_IN", "B.Cu", [("J102", "1")], [("F101", "1")]),
    ("LINE, F101 to K201, front", "/LINE", "F.Cu", [("F101", "2")], K201),
    ("LINE, F101 to K201, back", "/LINE", "B.Cu", [("F101", "2")], K201),
    ("LINE, K201 to RV101, back (the front has no copper between them)", "/LINE", "B.Cu", K201, [("RV101", "1")]),
    ("NEUTRAL, RV101 to J110, back", "/NEUTRAL", "B.Cu", [("RV101", "2")], J110),
    ("NEUTRAL, J110 to R105, front (R105 stands on the front alone)", "/NEUTRAL", "F.Cu", J110, [("R105", "4")]),
    ("NEUTRAL_IN, R105 to J103, front (R105 stands on the front alone)", ENTRY + "NEUTRAL_IN", "F.Cu", [("R105", "1")], [("J103", "1")]),
]
for name, net, layer, a, b in ALONE:
    start, end = pads_at(*a), pads_at(*b)
    width = narrowest(copper(net, layer), start, end)
    strip = K * (width * THICK[layer]) ** 2
    print(f"{name}: narrowest width clear of the end pads {width:.2f} mm, a long strip of which melts at {strip:.0f} A2s")
    energies = [run("alone", net, (layer,), start, end, amps)[0] for amps in FAULTS]
    lowest[name] = min(energies + [strip])

print()
for name, e in lowest.items():
    check(name, 0.81 * e > F101_MELT, f"starts to melt at {e:.0f} A2s at the lowest, {0.81 * e:.0f} with the least copper, against the {F101_MELT:.0f} A2s "
          f"at which F101 melts (x{0.81 * e / F101_MELT:.2f}); its maker gives no clearing figure")

print("\nHOTVALVE, the hot-water valve's feed, with the valve's coil shorted")
tracks = [fields(i) for i in BOARD if isinstance(i, list) and i[0] == "segment" and fields(i)["net"] == ["/HOTVALVE"]]
other = [i for i in BOARD if isinstance(i, list) and i[0] in ("arc", "via") and fields(i)["net"] == ["/HOTVALVE"]]
widths = {float(t["width"][0]) for t in tracks}
check("HOTVALVE width", widths == {0.6} and not other, f"{len(tracks)} tracks, every one {sorted(widths)} mm wide, on {sorted({t['layer'][0] for t in tracks})}, no via")
LINKS = [("SETfuse SCT520T0.5A250V, F731 as specified", 0.14), ("Littelfuse 0215.500, 0.5 A", 0.42), ("Littelfuse 0215.400, 0.4 A", 1.325)]
inner = K * (0.6 * THICK["In3.Cu"]) ** 2
thin = K * (0.6 * 0.0114) ** 2
print(f"  0.6 mm of 15.2 um inner copper starts to melt at {inner:.2f} A2s, at {thin:.2f} A2s at the 11.4 um least that IPC-6012 allows 0.5 oz inner copper;"
      f" the front piece at J109 at {K * (0.6 * THICK['F.Cu']) ** 2:.0f} A2s")
for link, e in LINKS:
    check(link, thin > e, f"melts at {e} A2s; the track stands {inner / e:.1f} times that, {thin / e:.1f} times at the least copper")

track = copper("/HOTVALVE", "In3.Cu")
pour = copper("/NEUTRAL", "In2.Cu")
over = track.intersection(pour).area
check("HOTVALVE under the NEUTRAL pour", over <= 5.0, f"they overlap by {over:.2f} mm2, limit 5 mm2")
islands = [Polygon(z.exterior) for z in getattr(pour, "geoms", [pour])]
low, high = 0.0, 10.0
filled = [Polygon(points(next(c for c in part if isinstance(c, list) and c[0] == "pts"))).buffer(0)
          for i in BOARD if isinstance(i, list) and i[0] == "zone" and fields(i).get("net") == ["/NEUTRAL"] and fields(i).get("layer") == ["In2.Cu"]
          for part in i if isinstance(part, list) and part[0] == "filled_polygon"]


def pieces(w):
    """How many pieces larger than 1 mm2 the pour falls into when w is taken off its narrow places."""
    left = filled[0].buffer(-w / 2)
    return sum(g.area > 1.0 for g in getattr(left, "geoms", [left]))


while high - low > 0.005:
    mid = (low + high) / 2
    low, high = (mid, high) if pieces(mid) == 1 else (low, mid)
check("NEUTRAL pour whole", len(filled) == 1 and len(islands) == 1, f"one filled piece of {filled[0].area:.0f} mm2, narrowest width {low:.2f} mm")
print(f"\n{len(fails)} checks failing")
sys.exit(1 if fails else 0)
