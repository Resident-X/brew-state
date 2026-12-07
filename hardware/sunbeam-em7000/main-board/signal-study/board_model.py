"""Read a KiCad board file into the geometry the signal study models.

Pure Python, reusing hardware/tools/sexpr.py. Nothing here writes a board file.

What it builds, for a board file and its project file:
  - every routed track segment, via and pad, by net name;
  - the net classes the project file assigns (exact names and `*` patterns);
  - the ground (and other) copper fills of every inner layer as polygons, for the
    plane-under-the-track test;
  - for any net, its electrical tree: nodes where tracks, vias and pads meet, and the
    lines between them, each line a straight run on one layer with one width, with
    series nodes that join two runs of the same layer and width merged away.
"""

from __future__ import annotations

import fnmatch
import json
import math
import os
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
for candidate in (os.path.join(HERE, "..", "..", "..", "tools"), os.path.join(HERE, "tools")):
    if os.path.exists(os.path.join(candidate, "sexpr.py")):
        sys.path.insert(0, os.path.abspath(candidate))
import sexpr  # noqa: E402  (the board tooling's own s-expression reader)

COPPER = ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]
SNAP = 0.02  # mm: two points closer than this on one layer are one node


def f(node) -> float:
    return float(node)


class Board:
    def __init__(self, pcb_text: str, pro_text: str):
        root = sexpr.parse_one(pcb_text)
        self.tracks: Dict[str, list] = defaultdict(list)   # net -> (layer, x1, y1, x2, y2, width)
        self.vias: Dict[str, list] = defaultdict(list)     # net -> (x, y, size, drill, layers)
        self.pads: Dict[str, list] = defaultdict(list)     # net -> pad dict
        self.parts: Dict[str, dict] = {}                   # reference -> {value, layer, x, y}
        for seg in sexpr.children(root, "segment"):
            net = sexpr.child(seg, "net")
            if net is None:
                continue
            s, e = sexpr.child(seg, "start"), sexpr.child(seg, "end")
            self.tracks[net[1]].append((sexpr.child(seg, "layer")[1], f(s[1]), f(s[2]), f(e[1]), f(e[2]), f(sexpr.child(seg, "width")[1])))
        for via in sexpr.children(root, "via"):
            net = sexpr.child(via, "net")
            if net is None:
                continue
            at = sexpr.child(via, "at")
            layers = sexpr.child(via, "layers")[1:]
            self.vias[net[1]].append((f(at[1]), f(at[2]), f(sexpr.child(via, "size")[1]), f(sexpr.child(via, "drill")[1]), layers))
        for fp in sexpr.children(root, "footprint"):
            self._footprint(fp)
        self.fills: Dict[Tuple[str, str], list] = defaultdict(list)  # (layer, net) -> polygons [(x,y)...]
        for zone in sexpr.children(root, "zone"):
            net = sexpr.child(zone, "net")
            if net is None:
                continue
            for poly in sexpr.children(zone, "filled_polygon"):
                layer = sexpr.child(poly, "layer")[1]
                pts = sexpr.child(poly, "pts")
                self.fills[(layer, net[1])].append([(f(p[1]), f(p[2])) for p in pts[1:] if sexpr.head(p) == "xy"])
        project = json.loads(pro_text)
        self.netclass: Dict[str, str] = {}
        patterns = project.get("net_settings", {}).get("netclass_patterns", [])
        self._patterns = [(p["pattern"], p["netclass"]) for p in patterns]
        self.class_width = {c["name"]: c.get("track_width") for c in project.get("net_settings", {}).get("classes", [])}
        self._row_index: Dict[tuple, dict] = {}

    # ---- footprints and pads ----
    def _footprint(self, fp) -> None:
        props = {p[1]: p[2] for p in sexpr.children(fp, "property") if len(p) > 2}
        ref = props.get("Reference", "")
        at = sexpr.child(fp, "at")
        x, y = f(at[1]), f(at[2])
        angle = f(at[3]) if len(at) > 3 else 0.0
        layer = sexpr.child(fp, "layer")[1]
        self.parts[ref] = {"value": props.get("Value", ""), "layer": layer, "x": x, "y": y}
        th = math.radians(angle)
        cos, sin = math.cos(th), math.sin(th)
        for pad in sexpr.children(fp, "pad"):
            net = sexpr.child(pad, "net")
            pat = sexpr.child(pad, "at")
            px, py = f(pat[1]), f(pat[2])
            pangle = f(pat[3]) if len(pat) > 3 else angle
            size = sexpr.child(pad, "size")
            w, h = f(size[1]), f(size[2])
            if round(pangle / 90.0) % 2 == 1:  # an odd quarter turn swaps the pad's width and height
                w, h = h, w
            kind = pad[2]
            layers = sexpr.child(pad, "layers")[1:]
            if kind in ("thru_hole", "np_thru_hole") or any(l == "*.Cu" for l in layers):
                on = list(COPPER)
            else:
                on = [l for l in layers if l in COPPER]
            entry = {
                "ref": ref, "number": str(pad[1]), "x": x + px * cos + py * sin, "y": y - px * sin + py * cos,
                "w": w, "h": h, "layers": on, "kind": kind, "value": props.get("Value", ""),
            }
            self.pads[net[1] if net else ""].append(entry)

    # ---- net classes ----
    def class_of(self, net: str) -> str:
        if net not in self.netclass:
            found = "Default"
            for pattern, cls in self._patterns:
                if pattern == net or fnmatch.fnmatchcase(net, pattern):
                    found = cls
                    break
            self.netclass[net] = found
        return self.netclass[net]

    def nets_of_class(self, cls: str) -> List[str]:
        names = set(self.tracks) | set(self.vias) | set(n for n in self.pads if n)
        return sorted(n for n in names if self.class_of(n) == cls)

    def short_name(self, net: str) -> str:
        return net.rsplit("/", 1)[-1]

    def net_named(self, short: str) -> Optional[str]:
        names = set(self.tracks) | set(self.vias) | set(n for n in self.pads if n)
        hits = sorted(n for n in names if n.rsplit("/", 1)[-1] == short)
        return hits[0] if hits else None


# ---- point in polygon with a scanline index ----
class Plane:
    """Copper fills of one layer, answering whether a point lies in any of them."""

    BAND = 1.0

    def __init__(self, polygons: List[List[Tuple[float, float]]]):
        self.bands: Dict[int, list] = defaultdict(list)
        for poly in polygons:
            n = len(poly)
            for i in range(n):
                (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
                if y1 == y2:
                    continue
                lo, hi = (y1, y2) if y1 < y2 else (y2, y1)
                for band in range(int(math.floor(lo / self.BAND)), int(math.floor(hi / self.BAND)) + 1):
                    self.bands[band].append((x1, y1, x2, y2))

    def covers(self, x: float, y: float) -> bool:
        inside = False
        for x1, y1, x2, y2 in self.bands.get(int(math.floor(y / self.BAND)), ()):
            if (y1 > y) != (y2 > y):
                if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                    inside = not inside
        return inside


def adjacent_planes(layer: str) -> List[str]:
    """The inner layers whose ground copper counts as the plane under a run on `layer`."""
    return {"F.Cu": ["In1.Cu"], "B.Cu": ["In4.Cu"], "In1.Cu": ["In2.Cu"], "In2.Cu": ["In1.Cu"],
            "In3.Cu": ["In2.Cu", "In4.Cu"], "In4.Cu": ["In3.Cu"]}[layer]


class Planes:
    def __init__(self, board: Board):
        self.layer: Dict[str, Plane] = {}
        layers = defaultdict(list)
        for (layer, net), polys in board.fills.items():
            if net == "GND":
                layers[layer].extend(polys)
        for layer, polys in layers.items():
            self.layer[layer] = Plane(polys)

    def under(self, layer: str, x: float, y: float) -> bool:
        return any(p in self.layer and self.layer[p].covers(x, y) for p in adjacent_planes(layer))


# ---- electrical tree of one net ----
class Tree:
    """Nodes and lines of a net. A line is {a, b, layer, width, length, points}; `points` is the polyline."""

    def __init__(self, board: Board, net: str):
        self.net = net
        self.nodes: List[dict] = []
        self.lines: List[dict] = []
        self.vias: List[dict] = []
        self._build(board, net)

    def _node(self, x: float, y: float, layer: str) -> int:
        key = (layer, round(x / SNAP), round(y / SNAP))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                hit = self._grid.get((layer, key[1] + dx, key[2] + dy))
                if hit is not None and math.hypot(self.nodes[hit]["x"] - x, self.nodes[hit]["y"] - y) <= SNAP:
                    return hit
        self.nodes.append({"x": x, "y": y, "layer": layer, "pads": [], "via": False})
        self._grid[key] = len(self.nodes) - 1
        return len(self.nodes) - 1

    @staticmethod
    def _inside(pad: dict, x: float, y: float) -> bool:
        return abs(x - pad["x"]) <= pad["w"] / 2.0 + 0.01 and abs(y - pad["y"]) <= pad["h"] / 2.0 + 0.01

    def _split_at_pads(self, board: Board, net: str) -> list:
        """A track that runs across a pad of its net without ending on it is joined to the pad: split it at the pad centre's foot."""
        tracks = list(board.tracks.get(net, []))
        for pad in board.pads.get(net, []):
            if any(self._inside(pad, t[1], t[2]) or self._inside(pad, t[3], t[4]) for t in tracks if t[0] in pad["layers"]):
                continue
            best = None
            for k, (layer, x1, y1, x2, y2, w) in enumerate(tracks):
                if layer not in pad["layers"]:
                    continue
                dx, dy = x2 - x1, y2 - y1
                span = dx * dx + dy * dy
                if span == 0:
                    continue
                u = max(0.0, min(1.0, ((pad["x"] - x1) * dx + (pad["y"] - y1) * dy) / span))
                fx, fy = x1 + u * dx, y1 + u * dy
                gap = math.hypot(pad["x"] - fx, pad["y"] - fy)
                if self._inside(pad, fx, fy) and (best is None or gap < best[0]):
                    best = (gap, k, fx, fy)
            if best:
                _, k, fx, fy = best
                layer, x1, y1, x2, y2, w = tracks[k]
                tracks[k:k + 1] = [(layer, x1, y1, fx, fy, w), (layer, fx, fy, x2, y2, w)]
        return tracks

    def _build(self, board: Board, net: str) -> None:
        self._grid: Dict[tuple, int] = {}
        raw = []
        for layer, x1, y1, x2, y2, w in self._split_at_pads(board, net):
            a, b = self._node(x1, y1, layer), self._node(x2, y2, layer)
            if a != b:
                raw.append({"a": a, "b": b, "layer": layer, "width": w, "length": math.hypot(x2 - x1, y2 - y1), "points": [(x1, y1), (x2, y2)]})
        # pads join every node of their layers that lies under them
        parent = list(range(0))
        pad_nodes: List[Tuple[dict, int]] = []
        for pad in board.pads.get(net, []):
            reach = max(pad["w"], pad["h"]) / 2.0 + 0.01
            joined = []
            for layer in pad["layers"]:
                for i, node in enumerate(self.nodes):
                    if node["layer"] == layer and abs(node["x"] - pad["x"]) <= max(pad["w"], 0.01) / 2.0 + 0.01 and abs(node["y"] - pad["y"]) <= max(pad["h"], 0.01) / 2.0 + 0.01:
                        joined.append(i)
            if not joined:
                layer = pad["layers"][0] if pad["layers"] else "F.Cu"
                joined = [self._node(pad["x"], pad["y"], layer)]
            pad_nodes.append((pad, joined[0]))
            for i in joined:
                self.nodes[i]["pads"].append(pad)
            for i in joined[1:]:
                raw.append({"a": joined[0], "b": i, "layer": "pad", "width": 0.0, "length": 0.0, "points": []})
        for via in board.vias.get(net, []):
            x, y, size, drill, layers = via
            present = sorted({self.nodes[i]["layer"] for i in range(len(self.nodes)) if math.hypot(self.nodes[i]["x"] - x, self.nodes[i]["y"] - y) <= max(size, 0.2) / 2.0 + SNAP}, key=COPPER.index)
            ids = [self._node(x, y, l) for l in present]
            for i in ids:
                self.nodes[i]["via"] = True
            self.vias.append({"x": x, "y": y, "nodes": ids, "layers": present})
            for i in range(len(ids) - 1):
                raw.append({"a": ids[i], "b": ids[i + 1], "layer": "via", "width": 0.0, "length": 0.0, "points": []})
        self.lines = raw
        self._merge_pad_ties()

    def _merge_pad_ties(self) -> None:
        """Zero-length ties (pad on several layers) are kept as ties; callers treat layer 'pad' as a short."""
        self.components = self._components()

    def _components(self) -> List[set]:
        adj = defaultdict(set)
        for line in self.lines:
            adj[line["a"]].add(line["b"])
            adj[line["b"]].add(line["a"])
        seen, out = set(), []
        for i in range(len(self.nodes)):
            if i in seen:
                continue
            comp, stack = set(), [i]
            while stack:
                n = stack.pop()
                if n in comp:
                    continue
                comp.add(n)
                stack.extend(adj[n] - comp)
            seen |= comp
            out.append(comp)
        return out

    # ---- reduction: join runs through unprotected degree-2 nodes ----
    def reduced(self) -> Tuple[List[dict], List[dict]]:
        """Return (nodes, lines) with series nodes merged. Protected: pads, via sites, junctions, ends."""
        lines = [dict(l) for l in self.lines]
        protected = {i for i, n in enumerate(self.nodes) if n["pads"]}
        changed = True
        while changed:
            changed = False
            deg = defaultdict(list)
            for k, l in enumerate(lines):
                deg[l["a"]].append(k)
                deg[l["b"]].append(k)
            for n, ks in deg.items():
                if n in protected or len(ks) != 2:
                    continue
                l1, l2 = lines[ks[0]], lines[ks[1]]
                if l1["layer"] != l2["layer"] or l1["layer"] in ("via", "pad") or abs(l1["width"] - l2["width"]) > 1e-6 or ks[0] == ks[1]:
                    continue
                other1 = l1["b"] if l1["a"] == n else l1["a"]
                other2 = l2["b"] if l2["a"] == n else l2["a"]
                p1 = l1["points"] if l1["b"] == n else l1["points"][::-1]
                p2 = l2["points"] if l2["a"] == n else l2["points"][::-1]
                merged = {"a": other1, "b": other2, "layer": l1["layer"], "width": l1["width"], "length": l1["length"] + l2["length"], "points": p1 + p2[1:] if p1 and p2 else p1 + p2}
                lines = [l for k, l in enumerate(lines) if k not in ks] + [merged]
                changed = True
                break
        return self.nodes, lines
