"""Outside body of the machine: casing shell, cup bay, drip tray, cup tray, water tank, feet.

The casing is a thin hollow shell made of separately named skins so the viewer
can hide each one. The upper front fascia is left clean for panel.py.

Manifest nodes beyond the shells (see common.py for the kinds):

  tank_water          level  switch.tank_low    the water in the tank drawer, origin at its bottom
  level_window_water  level  switch.tank_low    the column in the splash-back window, origin at its foot
  readout_tank        readout  switch.tank_low    an empty behind the tank drawer
  readout_shot_weight readout  weight.drip_tray   an empty in front of and above the drip tray
  load_cell_platform  internal                    a thin platform under the drip tray (not fitted yet)
The tank drawer (tank, with its face, float, seal and water as children) and the drip tray
(drip_tray, with its grille, float and badge) keep their one-parent structure but carry no
manifest entry for moving them: the machine cannot sense where they are.
"""

import math
import os
import xml.etree.ElementTree as ET

import bmesh
import bpy

import common
from common import WIDTH, DEPTH, HEIGHT

# --- Interface constants for the other modules -----------------------------
# Body envelope 283 W x 360 D x 347 H (published); all values metres.
WALL = 0.0015                    # casing skin thickness
CHEEK_T = 0.018                  # thickness (in X) of each C-shaped side cheek
FASCIA_Y = -DEPTH / 2            # Y of the fascia's bottom (forward-most) edge (-0.180)
FASCIA_RAKE_DEG = 22.0           # the fascia leans back from vertical by this much, top edge rearmost
FASCIA_Z_MIN = 0.288             # bottom edge of the brushed fascia (top of the chrome chin)
FASCIA_Z_MAX = 0.335             # top of the usable fascia band (the skin runs on to the deck at 0.347)
FASCIA_X_HALF = WIDTH / 2 - CHEEK_T  # fascia spans X = -/+ this, between the cheeks (0.1235)
CHIN_Z_MIN = 0.258               # bottom of the polished chin below the fascia
BAY_Z_TOP = CHIN_Z_MIN           # underside of the head overhang, where the group head mounts
BAY_Y_BACK = -0.008              # splash-back (back wall of the cup bay), outside face
BAY_Z_BOTTOM = 0.060             # top of the drip tray grille, where cups stand
GROUP_XY = (0.0, -0.105)         # group head centre on the head underside
BODY_Y_BACK = DEPTH / 2          # rear face of the casing; the tank sits inside, ahead of it
TOP_Z = HEIGHT                   # top face of the casing (cup tray border)
LEVEL_WINDOW = (0.085, 0.095, 0.195)  # water level window in the splash-back: X centre, Z min, Z max
TANK_BOX = (-(WIDTH / 2 - CHEEK_T), WIDTH / 2 - CHEEK_T, 0.090, DEPTH / 2, 0.020, 0.170)  # drawer x0, x1, y0, y1, z0, z1

# --- private layout -------------------------------------------------------
HW = WIDTH / 2
IX = FASCIA_X_HALF               # inner face of the cheeks
BASE_Z = 0.004                   # underside of the casing (feet below)
ARM_Z = 0.030                    # top of the low cheek arms flanking the drip tray
ARM_Y_FRONT = -0.150             # front end of the cheek arms; the tray nose is wider ahead of it
TRAY_Y_BACK = BAY_Y_BACK - 0.002
LID_Y0, LID_Y1 = 0.118, DEPTH / 2  # sliding lid strip across the rear of the top face
COL_Y = 0.070                    # front edge of the rear column; the bay side is open ahead of it
CHIN_Y = FASCIA_Y + 0.022        # where the chin meets the head underside
RAKE_DY = (HEIGHT - FASCIA_Z_MIN) * math.tan(FASCIA_RAKE_DEG * math.pi / 180)
BODY_Y = 0.062                   # back of the dark inner body behind the bay liner


def _fillet(pts, radii, segs=8):
    """Round the corners of a polygon/polyline; radius 0 keeps the corner."""
    out = []
    n = len(pts)
    for i, b in enumerate(pts):
        r = radii[i] if i < len(radii) else 0.0
        if r <= 0.0:
            out.append(b)
            continue
        a, c = pts[i - 1], pts[(i + 1) % n]
        d1 = (a[0] - b[0], a[1] - b[1])
        d2 = (c[0] - b[0], c[1] - b[1])
        l1, l2 = math.hypot(*d1), math.hypot(*d2)
        d1 = (d1[0] / l1, d1[1] / l1)
        d2 = (d2[0] / l2, d2[1] / l2)
        theta = math.acos(max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1])))
        t = r / math.tan(theta / 2)
        bis = (d1[0] + d2[0], d1[1] + d2[1])
        lb = math.hypot(*bis)
        cx = b[0] + bis[0] / lb * r / math.sin(theta / 2)
        cy = b[1] + bis[1] / lb * r / math.sin(theta / 2)
        s = (b[0] + d1[0] * t, b[1] + d1[1] * t)
        e = (b[0] + d2[0] * t, b[1] + d2[1] * t)
        a0 = math.atan2(s[1] - cy, s[0] - cx)
        a1 = math.atan2(e[1] - cy, e[0] - cx)
        da = a1 - a0
        while da > math.pi:
            da -= 2 * math.pi
        while da < -math.pi:
            da += 2 * math.pi
        for k in range(segs + 1):
            ang = a0 + da * k / segs
            out.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return out


def _rrect(x0, y0, x1, y1, r_front, r_back=None, segs=8):
    """Rounded rectangle outline, counter-clockwise; y0 edge is the 'front'."""
    r_back = r_front if r_back is None else r_back
    return _fillet([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], [r_front, r_front, r_back, r_back], segs)


def _offset(path, d, closed):
    """Offset a 2D path to its left by d (negative: right)."""
    out = []
    n = len(path)
    for i, p in enumerate(path):
        a = path[i - 1] if (closed or i > 0) else p
        c = path[(i + 1) % n] if (closed or i < n - 1) else p
        tx, ty = c[0] - a[0], c[1] - a[1]
        l = math.hypot(tx, ty) or 1.0
        out.append((p[0] - ty / l * d, p[1] + tx / l * d))
    return out


_PLANES = {
    "xy": lambda u, v, w: (u, v, w),
    "yz": lambda u, v, w: (w, u, v),
    "xz": lambda u, v, w: (u, w, v),
}


class Part:
    """Accumulates geometry into one mesh object."""

    def __init__(self):
        self.bm = bmesh.new()

    def _loop(self, pts, w, plane):
        f = _PLANES[plane]
        ws = w if isinstance(w, (list, tuple)) else [w] * len(pts)  # w may be given per point
        return [self.bm.verts.new(f(p[0], p[1], wi)) for p, wi in zip(pts, ws)]

    def prism(self, outline, w0, w1, plane="xy"):
        lo = self._loop(outline, w0, plane)
        hi = self._loop(outline, w1, plane)
        self.bm.faces.new(lo)
        self.bm.faces.new(hi)
        n = len(lo)
        for i in range(n):
            j = (i + 1) % n
            self.bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
        return self

    def strip(self, path, thick, w0, w1, plane="xy", closed=False):
        """A wall following path, thickened to the path's left by thick."""
        inner = _offset(path, thick, closed)
        a0, a1 = self._loop(path, w0, plane), self._loop(path, w1, plane)
        b0, b1 = self._loop(inner, w0, plane), self._loop(inner, w1, plane)
        n = len(path)
        for i in range(n if closed else n - 1):
            j = (i + 1) % n
            self.bm.faces.new((a0[i], a0[j], a1[j], a1[i]))
            self.bm.faces.new((b0[i], b0[j], b1[j], b1[i]))
            self.bm.faces.new((a0[i], a0[j], b0[j], b0[i]))
            self.bm.faces.new((a1[i], a1[j], b1[j], b1[i]))
        if not closed:
            self.bm.faces.new((a0[0], b0[0], b1[0], a1[0]))
            self.bm.faces.new((a0[-1], b0[-1], b1[-1], a1[-1]))
        return self

    def rings(self, loops, plane="xy", cap0=False, cap1=False):
        """Loft through (outline, w) loops of equal point count."""
        vs = [self._loop(o, w, plane) for o, w in loops]
        n = len(vs[0])
        for a, b in zip(vs, vs[1:]):
            for i in range(n):
                j = (i + 1) % n
                self.bm.faces.new((a[i], a[j], b[j], b[i]))
        if cap0:
            self.bm.faces.new(vs[0])
        if cap1:
            self.bm.faces.new(vs[-1])
        return self

    def box(self, x0, x1, y0, y1, z0, z1):
        return self.prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)

    def done(self, name, collection, material, parent=None, sharp_deg=35.0, weld=False):
        bm = self.bm
        if weld:
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        lim = sharp_deg * common.DEG
        for e in bm.edges:
            if len(e.link_faces) == 2:
                e.smooth = e.calc_face_angle(0.0) < lim
        for f in bm.faces:
            f.smooth = True
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        obj.data.materials.append(common.mat(material) if isinstance(material, str) else material)
        if parent is not None:
            obj.parent = parent
        wn = obj.modifiers.new("normals", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        return obj


def _text(name, body, size, location, rotation, collection, material, parent, depth=0.0003, spacing=1.0):
    bpy.ops.object.text_add(location=location, rotation=rotation)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.body = body
    obj.data.size = size
    obj.data.align_x = "CENTER"
    obj.data.align_y = "CENTER"
    obj.data.extrude = depth
    obj.data.space_character = spacing
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.active_object
    obj.name = name
    obj["text"] = body  # the words it reads, carried into the glTF file as the node's extras
    return common.link(obj, collection, material, parent)


# The Staircase logo, from the repository's own artwork: flat faces in a 100-unit-tall frame,
# y down, in groups silhouette, light, dark and sheets (the stacked-sheet edge lines).
LOGO_SVG = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "hardware",
                                         "sunbeam-em7000", "heater-wall-board", "case", "staircase-logo.svg"))


def _logo(c, parent, y_face, zc, height):
    """Emboss the logo on a face at y = y_face that looks toward +Y, centred on x = 0, z = zc.
    Light faces stand proud and polished, dark faces lower in a dark satin, on a ground the
    shape of the silhouette. It reads the right way round from behind the machine."""
    if not os.path.isfile(LOGO_SVG):
        raise FileNotFoundError(f"the Staircase logo artwork is missing: {LOGO_SVG}")
    ns = "{http://www.w3.org/2000/svg}"
    svg = ET.parse(LOGO_SVG).getroot()
    _, _, vw, vh = (float(v) for v in svg.get("viewBox").split())
    s = height / vh

    def place(u, v):  # seen from behind, the viewer's right is -X
        return (-(u - vw / 2) * s, zc + (vh / 2 - v) * s)

    def lum(fill):
        r, g, b = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    groups = {g.get("id"): g for g in svg.iter(ns + "g")}

    def faces(gid):
        for poly in groups[gid].iter(ns + "polygon"):
            pts = [tuple(float(t) for t in pair.split(",")) for pair in poly.get("points").split()]
            yield [place(u, v) for u, v in pts], lum(poly.get("fill"))

    ground = Part()
    for pts, _ in faces("silhouette"):
        ground.prism(pts, y_face - 0.0002, y_face + 0.0002, "xz")
    logo = ground.done("back_logo", c, common.mat("logo_ground", (0.30, 0.30, 0.31, 1.0), 1.0, 0.50), parent)
    tiers = {}
    for pts, l in faces("light"):
        k = min(2, max(0, int((l - 0.20) / 0.17)))
        tiers.setdefault(("light", k), Part()).prism(pts, y_face, y_face + 0.0007, "xz")
    for pts, l in faces("dark"):
        tiers.setdefault(("dark", 0 if l < 0.2 else 1), Part()).prism(pts, y_face, y_face + 0.0004, "xz")
    lines = tiers.setdefault(("dark", 0), Part())
    for ln in groups["sheets"].iter(ns + "line"):
        a = place(float(ln.get("x1")), float(ln.get("y1")))
        d = place(float(ln.get("x2")), float(ln.get("y2")))
        length = math.hypot(d[0] - a[0], d[1] - a[1]) or 1.0
        nx, nz = -(d[1] - a[1]) / length * 0.25 * s, (d[0] - a[0]) / length * 0.25 * s
        lines.prism([(a[0] + nx, a[1] + nz), (d[0] + nx, d[1] + nz), (d[0] - nx, d[1] - nz), (a[0] - nx, a[1] - nz)],
                    y_face, y_face + 0.0009, "xz")
    for (kind, k), part in sorted(tiers.items()):
        if kind == "light":
            m = common.mat(f"logo_light_{k}", (0.60 + 0.17 * k,) * 3 + (1.0,), 1.0, 0.42 - 0.05 * k)
        else:
            m = common.mat(f"logo_dark_{k}", (0.025 + 0.06 * k,) * 3 + (1.0,), 0.0, 0.60)
        part.done(f"back_logo_{kind}_{k}", c, m, logo)
    return logo


def _cheek_profile():
    """Side silhouette in (y, z): a C (rear column, head arm, low base arm) with a raked head front."""
    b = DEPTH / 2
    pts = [(ARM_Y_FRONT, BASE_Z), (b, BASE_Z), (b, HEIGHT), (FASCIA_Y + RAKE_DY, HEIGHT),
           (FASCIA_Y, FASCIA_Z_MIN), (CHIN_Y, CHIN_Z_MIN), (COL_Y, CHIN_Z_MIN), (COL_Y, ARM_Z),
           (ARM_Y_FRONT, ARM_Z)]
    return _fillet(pts, [0.012, 0.014, 0.014, 0.012, 0.010, 0.010, 0.020, 0.020, 0.010], 12)


def _stadium(cx, cz, w, h, segs=10):
    r = w / 2
    pts = []
    for k in range(segs + 1):
        a = math.pi * k / segs
        pts.append((cx + r * math.cos(a), cz + h / 2 - r + r * math.sin(a)))
    for k in range(segs + 1):
        a = math.pi + math.pi * k / segs
        pts.append((cx + r * math.cos(a), cz - h / 2 + r + r * math.sin(a)))
    return pts


def _casing(c, manifest):
    frame = common.mat("frame_gunmetal", (0.18, 0.18, 0.19, 1.0), 1.0, 0.45)
    bright = common.mat("chrome_bright", (0.93, 0.93, 0.95, 1.0), 1.0, 0.07)
    liner = common.mat("liner_brushed", (0.76, 0.76, 0.78, 1.0), 1.0, 0.30)
    emboss = common.mat("emboss_steel", (0.58, 0.58, 0.60, 1.0), 0.7, 0.35)
    b = DEPTH / 2
    prof = _cheek_profile()
    nrm = [(q[0] - p_[0], q[1] - p_[1]) for p_, q in zip(prof, _offset(prof, 1.0, True))]
    rad = [0.006 + 0.009 * min(max((y - (b - 0.014)) / 0.014, 0.0), 1.0) for y, _ in prof]
    for name, sx in (("shell_left", -1), ("shell_right", 1)):
        p = Part()
        # the outer edge rolls over: 6 mm round the frame, opening to 15 mm down the rear vertical
        # corner; a last shallow ring crowns the face
        x_in = HW - 0.016
        p.strip(prof, WALL, sx * IX, sx * x_in, "yz", closed=True)
        loops = [(prof, sx * x_in)]
        for k in range(7):
            a = k * math.pi / 12
            loops.append(([(q[0] + n[0] * r * (1 - math.cos(a)), q[1] + n[1] * r * (1 - math.cos(a)))
                           for q, n, r in zip(prof, nrm, rad)],
                          [sx * (HW - 0.0008 - r + r * math.sin(a)) for r in rad]))
        loops.append(([(q[0] + n[0] * (r + 0.004), q[1] + n[1] * (r + 0.004))
                       for q, n, r in zip(prof, nrm, rad)], sx * HW))
        p.rings(loops, "yz", cap1=True)
        side = p.done(name, c, frame, weld=True)
        manifest.append({"name": name, "kind": "shell"})
        for i, (y, z) in enumerate(((0.150, 0.045), (0.150, 0.305), (0.060, 0.030))):
            common.cylinder(f"{name}_screw{i}", 0.003, 0.001, (sx * (HW + 0.0002), y, z), c, "steel_polished",
                            rotation=(0, 90 * common.DEG, 0), vertices=14, parent=side)

    # head skin between the frames: chrome underside and chin, then the raked brushed fascia
    # rolling over into the top deck. One filleted path, split at the fascia's bottom edge.
    ytop = FASCIA_Y + RAKE_DY
    path = _fillet([(COL_Y, CHIN_Z_MIN), (CHIN_Y, CHIN_Z_MIN), (FASCIA_Y, FASCIA_Z_MIN), (ytop, HEIGHT),
                    (ytop + 0.016, HEIGHT)], [0, 0.010, 0.010, 0.012, 0], 10)
    Part().strip(path[17:], -WALL, -IX, IX, "yz").done("shell_front", c, "steel_brushed")
    manifest.append({"name": "shell_front", "kind": "shell"})
    Part().strip(path[:18], -WALL, -IX, IX, "yz").done("shell_chin", c, bright)
    manifest.append({"name": "shell_chin", "kind": "shell"})

    # bay liner: a bright splash-back with a rolled chrome border, standing clear of the dark
    # frame, with the dark inner body behind it; the bay's sides stay open
    lx, lz1 = IX - 0.004, CHIN_Z_MIN - 0.010
    bay = Part().box(-lx + 0.004, lx - 0.004, BAY_Y_BACK, BAY_Y_BACK + 0.004, BASE_Z + 0.002, lz1 - 0.004).done(
        "shell_bay", c, liner)
    manifest.append({"name": "shell_bay", "kind": "shell"})
    lo = _rrect(-lx, BASE_Z, lx, lz1, 0.016, None, 8)
    Part().rings([(_offset(lo, ins, True), BAY_Y_BACK + dy) for ins, dy in
                  ((0.0, 0.008), (0.0, -0.003), (0.0008, -0.0050), (0.0025, -0.0060), (0.0085, -0.0060),
                   (0.0102, -0.0050), (0.0110, -0.003), (0.0110, 0.0))], "xz").done(
        "bay_liner_border", c, bright, bay)
    # the closed inner body behind the liner: a dark front panel the full width between the
    # frames and a dark wall each side, set back by the frame's thickness, running back to the rear column, so the side
    # opening shows the cup bay and a closed wall, never the works. Hollow: it hides with the liner.
    body = Part()
    wx_in = IX + 0.0012  # flush with the frame's inner face: the pump brackets reach to within 1 mm of it
    body.box(-IX, IX, BAY_Y_BACK + 0.004, BAY_Y_BACK + 0.0055, BASE_Z + 0.002, CHIN_Z_MIN)
    for sx in (-1, 1):
        body.box(min(sx * wx_in, sx * (wx_in - WALL)), max(sx * wx_in, sx * (wx_in - WALL)),
                 BAY_Y_BACK + 0.004, COL_Y + WALL, BASE_Z + 0.002, CHIN_Z_MIN)
    body.done("bay_body", c, common.mat("body_dark", (0.05, 0.05, 0.055, 1.0), 0.0, 0.6), bay)
    # side trim: a thick polished rolled band each side, up the splash-back's side edge, round a
    # generous bend at the bottom and forward along the side of the drip tray deck
    zc, yv = BAY_Z_BOTTOM - 0.001, BAY_Y_BACK - 0.0045
    tpath = _fillet([(ARM_Y_FRONT + 0.004, zc), (yv, zc), (yv, CHIN_Z_MIN - 0.020)], [0, 0.030, 0], 14)
    sec = []
    for k in range(18):
        t = 2 * math.pi * k / 18
        cs, sn = math.cos(t), math.sin(t)
        sec.append((0.0068 * math.copysign(abs(cs) ** 0.8, cs), 0.0050 * math.copysign(abs(sn) ** 0.8, sn)))
    for name, sx in (("bay_trim_left", -1), ("bay_trim_right", 1)):
        tp = Part()
        vs = [tp._loop(_offset(tpath, s, False), sx * (IX - 0.0062 + xo), "yz") for s, xo in sec]
        for k in range(len(vs)):
            va, vb = vs[k], vs[(k + 1) % len(vs)]
            for i in range(len(va) - 1):
                tp.bm.faces.new((va[i], va[i + 1], vb[i + 1], vb[i]))
        tp.bm.faces.new([v[0] for v in vs])
        tp.bm.faces.new([v[-1] for v in vs])
        tp.done(name, c, bright, bay, sharp_deg=50.0)
    wx, wz0, wz1 = LEVEL_WINDOW
    Part().prism(_stadium(wx, (wz0 + wz1) / 2, 0.014, wz1 - wz0), BAY_Y_BACK - 0.0006, BAY_Y_BACK + 0.0002,
                 "xz").done("level_window", c, common.mat("smoked", (0.03, 0.05, 0.07, 1.0), 0.0, 0.08), bay)
    # the water column in the window, modelled full with its origin at its foot so it scales with the level
    col_h = wz1 - wz0 - 0.008
    col = Part().prism(_stadium(0.0, col_h / 2, 0.008, col_h), -0.0008, -0.0005, "xz").done(
        "level_window_water", c, "water", bay)
    col.location = (wx, BAY_Y_BACK, wz0 + 0.004)
    manifest.append({"name": "level_window_water", "kind": "level", "input": "switch.tank_low", "axis": "y",
                     "low_scale": 0.12})
    marks = Part()
    labels = ((wz1 - 0.022, "2.0 L"), (wz0 + 0.034, "1.0 L"), (wz0 + 0.016, "MIN"))
    for z, _ in labels:
        marks.box(wx + 0.009, wx + 0.014, BAY_Y_BACK - 0.0003, BAY_Y_BACK, z - 0.0004, z + 0.0004)
    marks.done("level_marks", c, "print_black", bay)
    for i, (z, label) in enumerate(labels):
        _text("level_text_max" if i == 0 else f"level_text_{i}", label, 0.0040,
              (wx + 0.022, BAY_Y_BACK - 0.0002, z), (90 * common.DEG, 0, 0), c, "print_black", bay, depth=0.0001)

    # back: a fixed brushed panel above the tank drawer with the Staircase logo embossed on it
    tz1 = TANK_BOX[5]
    back = Part().box(-IX, IX, b - WALL, b, tz1 + 0.006, HEIGHT - 0.016).done("shell_back", c, "steel_brushed")
    manifest.append({"name": "shell_back", "kind": "shell"})
    _logo(c, back, b, 0.262, 0.060)
    # mains lead: out low at the rear on the operator's right, under the tank drawer, then along the bench
    cx, cz, cy = 0.096, 0.011, b - 0.012
    common.cylinder("cord_grommet", 0.0055, 0.010, (cx, cy, cz), c, "rubber_black",
                    rotation=(90 * common.DEG, 0, 0), vertices=24, bevel=0.0015, parent=back)
    common.tube("mains_cord", [(cx, cy - 0.004, cz), (cx, cy + 0.014, cz), (cx + 0.002, b + 0.022, 0.0050),
                               (cx + 0.014, b + 0.048, 0.0038), (cx + 0.050, b + 0.070, 0.0038),
                               (cx + 0.110, b + 0.076, 0.0038), (cx + 0.180, b + 0.060, 0.0038)],
                0.0036, c, "rubber_black", parent=back)
    common.box("rating_plate", (0.050, 0.0006, 0.014), (-0.085, b + 0.0001, tz1 + 0.022), c, emboss,
               parent=back)

    # top: one pressed brushed sheet with a recessed, round-cornered cup tray and raised ribs
    floor = HEIGHT - 0.004
    yf = ytop + 0.012
    tx, ty0, ty1 = IX - 0.020, yf + 0.018, LID_Y0 - 0.014
    top = Part().box(-IX, IX, yf, LID_Y0, floor, HEIGHT).done("shell_top", c, "steel_brushed")
    ro = _rrect(-tx, ty0, tx, ty1, 0.016, None, 8)
    common.boolean_cut(top, Part().prism(ro, floor - 0.01, HEIGHT + 0.01).done("_top_cutter", c, "steel_brushed"))
    for poly in top.data.polygons:  # a flat deck: the cut leaves long thin faces that shade badly smooth
        poly.use_smooth = False
    manifest.append({"name": "shell_top", "kind": "shell"})
    Part().box(-IX, IX, yf, LID_Y0, floor - WALL, floor).done("cup_tray_floor", c, "steel_brushed", top)
    # the pressed wall of the recess: an S-curve from the deck down to the tray floor
    Part().rings([(_offset(ro, 0.010 * t, True), HEIGHT - 0.004 * (3 * t * t - 2 * t ** 3))
                  for t in (k / 8 for k in range(9))]).done("cup_tray_press", c, "steel_brushed", top)
    ribs = Part()
    n = 14
    for i in range(n):
        x = -tx + 0.018 + (2 * tx - 0.036) * i / (n - 1)
        rib = _rrect(x - 0.0034, ty0 + 0.016, x + 0.0034, ty1 - 0.016, 0.0033, None, 5)
        ribs.rings([(rib, floor - 0.0002), (rib, floor + 0.0008), (_offset(rib, 0.0008, True), floor + 0.0019),
                    (_offset(rib, 0.0020, True), floor + 0.0026)], cap1=True)
    ribs.done("cup_tray_ribs", c, "steel_brushed", top)
    lid = Part().prism(_fillet([(LID_Y0 + 0.0008, HEIGHT - 0.016), (b, HEIGHT - 0.016), (b, HEIGHT),
                                (LID_Y0 + 0.0008, HEIGHT)], [0, 0, 0.014, 0], 10), -IX, IX, "yz").done(
        "tank_lid", c, "steel_brushed", top)
    _text("tank_lid_text", "PUSH BACK TO OPEN", 0.0036, (0.0, LID_Y0 + 0.012, HEIGHT + 0.0001), (0, 0, 0), c,
          "plastic_grey", lid, depth=0.0001)

    # base pan; not a shell: parts stand on it
    base = Part().box(-IX, IX, -b + 0.018, b - 0.014, BASE_Z, BASE_Z + 0.002).done("base_pan", c, "plastic_black")
    for i, (x, y) in enumerate(((-0.114, -0.150), (0.114, -0.150), (-0.114, 0.150), (0.114, 0.150))):
        common.cylinder(f"foot{i}", 0.010, BASE_Z + 0.001, (x, y, (BASE_Z + 0.001) / 2), c, "rubber_black",
                        vertices=24, parent=base)
    return back, base


def _drip_tray(c):
    b = DEPTH / 2
    nx, bx = HW - 0.003, IX - 0.013  # between the arms the tray stands inside the liner's side trim bands
    yj = ARM_Y_FRONT - 0.001
    yc = -b + 0.006
    # bowed nose: the front edge is a shallow arc between the rounded corners
    nose = [(-nx + 2 * nx * k / 12, yc - 0.006 * (1 - ((k - 6) / 6) ** 2)) for k in range(13)]
    outline = _fillet(nose + [(nx, yj), (bx, yj), (bx, TRAY_Y_BACK), (-bx, TRAY_Y_BACK), (-bx, yj), (-nx, yj)],
                      [0.020] + [0] * 11 + [0.020, 0, 0, 0, 0, 0, 0], 12)
    z0, z1 = BASE_Z + 0.002, BAY_Z_BOTTOM

    def off(d):
        return _offset(outline, d, True)

    steel = common.mat("tray_steel", (0.90, 0.90, 0.92, 1.0), 1.0, 0.10)
    tray = Part()
    def tuck(d, scoop=0.0):
        """The outline drawn in at the nose and sides by d, for the chamfer under the front face;
        scoop deepens it under the middle of the front, the finger recess."""
        out = []
        for x, y in outline:
            w = min(max((yj - y) / (yj + b), 0.0), 1.0)
            s = max(0.0, 1 - (x / 0.058) ** 2) if w > 0.5 else 0.0
            out.append((x * (1 - d / nx), y + (d + scoop * s * s) * w))
        return out

    tray.rings([(tuck(0.010, 0.016), z0), (tuck(0.0016, 0.005), z0 + 0.0125), (tuck(0.0004), z0 + 0.0145),
                (outline, z0 + 0.017), (outline, z1 - 0.005),
                (off(0.0004), z1 - 0.003), (off(0.0014), z1 - 0.0012), (off(0.003), z1 - 0.0003),
                (off(0.005), z1 - 0.0003), (off(0.005), z1 - 0.004)])
    tray.prism(off(0.004), z1 - 0.004, z1 - 0.0015)
    tray = tray.done("drip_tray", c, steel, weld=True)

    # stainless grille: slots running front to back, cross bar with float and drain holes
    gx, gy0, gy1 = bx - 0.004, -0.165, TRAY_Y_BACK - 0.008
    Part().box(-gx + 0.002, gx - 0.002, gy0 + 0.002, gy1 - 0.002, z1 - 0.0016, z1 - 0.0012).done(
        "drip_tray_well", c, "rubber_black", tray)
    grille = Part().prism(_rrect(-gx, gy0, gx, gy1, 0.004), z1 - 0.0013, z1).done(
        "drip_tray_grille", c, common.mat("liner_brushed", (0.76, 0.76, 0.78, 1.0), 1.0, 0.30), tray)
    cut = Part()
    bar_y = (gy0 + gy1) / 2
    for i in range(13):
        x = -0.096 + 0.016 * i
        for ya, yb in ((gy0 + 0.008, bar_y - 0.011), (bar_y + 0.011, gy1 - 0.007)):
            cut.prism(_rrect(x - 0.003, ya, x + 0.003, yb, 0.0029, None, 4), z1 - 0.01, z1 + 0.01)
    for hx, hr in ((0.0, 0.0065), (-0.028, 0.0065), (0.028, 0.0065)):
        cut.prism([(hx + hr * math.cos(a * math.pi / 10), bar_y + hr * math.sin(a * math.pi / 10))
                   for a in range(20)], z1 - 0.01, z1 + 0.01)
    common.boolean_cut(grille, cut.done("_grille_cutter", c, "steel_brushed"))
    for p in grille.data.polygons:
        p.use_smooth = False
    # water-level float: red stem that rises through the grille as the tray fills
    common.cylinder("drip_tray_float", 0.0047, 0.012, (0.0, bar_y, z1 - 0.0045), c,
                    common.mat("float_red", (0.85, 0.08, 0.04, 1.0), 0.0, 0.4), vertices=20, bevel=0.0008,
                    parent=tray)

    # name badge on the tray front: silver on dark
    by = -b - 0.0008
    plate = common.box("brand_plate", (0.055, 0.0016, 0.028), (0.0, by, 0.039), c, "plastic_black",
                       bevel=0.0005, parent=tray)
    _text("brand_text", "brew-state", 0.0086, (0.0, by - 0.0009, 0.0397), (90 * common.DEG, 0, 0), c,
          common.mat("badge_silver", (0.84, 0.84, 0.86, 1.0), 0.6, 0.35), plate, spacing=1.12)
    return tray


def _tank(c, manifest):
    """The water tank: a clear drawer in the foot of the rear column that slides out rearward."""
    x0, x1, y0, y1, z0, z1 = TANK_BOX
    outline = _rrect(x0 + 0.002, y0 + 0.002, x1 - 0.002, y1 - 0.003, 0.004, None, 4)
    tank = Part()
    tank.strip(outline, 0.0025, z0, z1, closed=True)
    tank.prism(_offset(outline, 0.0005, True), z0, z0 + 0.003)
    tank = tank.done("tank", c, "tank_clear")
    manifest.append({"name": "tank", "kind": "shell"})
    # the water, modelled full, with its origin at the bottom of the volume so it scales with the level
    wz = z0 + 0.0035
    water = Part().prism(_offset(outline, 0.0032, True), 0.0, z1 - 0.006 - wz).done("tank_water", c, "water", tank)
    water.location = (0.0, 0.0, wz)
    manifest.append({"name": "tank_water", "kind": "level", "input": "switch.tank_low", "axis": "y",
                     "low_scale": 0.12})
    # brushed outer face with a recessed finger pull low on it
    Part().box(x0, x1, y1 - 0.002, y1, 0.018, z1 + 0.004).done("tank_face", c, "steel_brushed", tank)
    Part().prism(_rrect(-0.048, 0.028, 0.048, 0.044, 0.005, None, 6), y1 - 0.001, y1 + 0.0003, "xz").done(
        "tank_face_pull", c, "plastic_grey", tank)
    # at the machine side: a clear float housing with a white float, and the round outlet seal
    # (the float rides directly behind the reed switch on the controller board)
    try:
        import boards
        rx, _, rz = boards.REED_WORLD
    except Exception:
        rx, _, rz = (0.0553, 0.087, 0.0995)
    fx, fy = rx, y0 + 0.014
    common.box("tank_float_housing", (0.022, 0.020, rz + 0.016 - z0), (fx, fy, (z0 + rz + 0.016) / 2), c,
               "tank_clear", bevel=0.002, parent=tank)
    common.box("tank_float", (0.016, 0.014, 0.012), (fx, fy, rz), c,
               common.mat("filter_white", (0.9, 0.9, 0.88, 1.0), 0.0, 0.7), bevel=0.002, parent=tank)
    common.cylinder("tank_valve", 0.012, 0.010, (fx - 0.040, y0 + 0.007, z0 + 0.018), c, "plastic_black",
                    rotation=(90 * common.DEG, 0, 0), vertices=32, bevel=0.002, parent=tank)
    # an anchor behind and above the drawer where the view may show the tank's state
    common.empty("readout_tank", (0.0, y1 + 0.015, z1 + 0.015), c)
    manifest.append({"name": "readout_tank", "kind": "readout", "inputs": ["switch.tank_low"], "label": "Tank"})
    # the floor the drawer slides on: fixed, so not a child of the drawer
    Part().box(x0, x1, y0, y1 - 0.014, BASE_Z + 0.002, z0 - 0.001).done("tank_dock", c, "plastic_black")
    return tank


def build(collection):
    manifest = []
    back, base = _casing(collection, manifest)
    _drip_tray(collection).parent = base
    _tank(collection, manifest)
    # a load cell platform under the drip tray: anticipated, not fitted, so kept out of sight
    b = DEPTH / 2
    Part().prism(_rrect(-0.095, -b + 0.030, 0.095, -0.030, 0.008), BASE_Z + 0.002, BASE_Z + 0.0045).done(
        "load_cell_platform", collection, "plastic_grey", base)
    manifest.append({"name": "load_cell_platform", "kind": "internal", "label": "Load cell (not fitted yet)"})
    common.empty("readout_shot_weight", (0.0, -b - 0.035, BAY_Z_BOTTOM + 0.055), collection)
    manifest.append({"name": "readout_shot_weight", "kind": "readout", "inputs": ["weight.drip_tray"],
                     "label": "In the cup"})
    return manifest
