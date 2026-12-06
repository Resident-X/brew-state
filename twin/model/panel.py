"""Everything the operator touches or reads on the front of the machine.

Manifest nodes this module returns (names are stable; the viewer binds to them):

  gauge_brew_needle   needle     gauge.brew      espresso "resistance to pour" gauge (MOT1), right dial
  gauge_milk_needle   needle     gauge.milk      milk-temperature gauge (MOT2), left dial
  key_power           button     power           PWR key
  key_manual          button     manual          MAN key
  key_one_cup         button     one_cup         ONE key
  key_two_cup         button     two_cup         TWO key
  key_program         button     program         PRG key
  knob_hot_water      knob       hot_water       hot-water dial, right side (microswitch S7, HOT)
  knob_steam          knob       steam           steam dial, left side (microswitch S8, STM)
  led_power           indicator  indicator.power     PWR group, one element
  led_manual_a/_b     indicator  indicator.manual    MAN group, two elements
  led_one_cup         indicator  indicator.one_cup   ONE group, one element
  led_two_cup_a/_b    indicator  indicator.two_cup   TWO group, two elements
  led_program_a/_b    indicator  indicator.program   PRG group, two elements
  led_water           indicator  indicator.water     low-water lamp on the gauge assembly
  stream_coffee_left/_right  stream  coffee from each portafilter spout to the grille (children of the portafilter)
  stream_hot_water    stream     water from the hot water spout to the grille
  stream_steam        stream     the plume off the wand tip (child of the tip, so it follows the wand)
Streams are modelled full size with their origin at the source and are hidden from renders.
  group_collar        pressure   pressure.brew   the group ring, with its own material
  readout_group, readout_milk, readout_shot   readout  empties beside the group, the wand tip and the cup
The steam wand (steam_wand, pivot at its ball joint) and the portafilter (portafilter, origin on the
group axis, modelled locked) keep their pivots but carry no manifest entry: the machine cannot sense them.

Needles, keys and knobs are built so their Blender-local Z points out of the
surface they sit on, toward the operator (glTF-local Y after export). A needle
at rotation 0 rests on the scale's low end stop; a key is pressed by moving it
along minus that axis; a knob turns about it.

Static parts (no manifest entry): gauge bezels, faces, scales and glass, the
printed legends, the group head collar and shower screen, the portafilter, the
steam wand with its temperature-sensing disc, and the hot water spout.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import common
from common import DEG, HEIGHT, WIDTH, DEPTH, mat

# ---------------------------------------------------------------------------
# Where the body puts the fascia and the group. The body module owns these; the
# values here are estimates used only until it exports them.
# ---------------------------------------------------------------------------
_FALLBACK = {
    "FASCIA_Y": -DEPTH / 2,
    "FASCIA_Z_MIN": 0.268,
    "FASCIA_Z_MAX": 0.395,
    "BAY_Z_TOP": 0.268,
    "BAY_Z_BOTTOM": 0.060,
    "FASCIA_RAKE_DEG": 22.0,
    "GROUP_XY": (0.0, -0.105),
}


def _exterior_constants():
    values = dict(_FALLBACK)
    try:
        import exterior
    except Exception:
        return values
    for key in values:
        if hasattr(exterior, key):
            values[key] = getattr(exterior, key)
    for alt, key in (("GROUP_HEAD_XY", "GROUP_XY"), ("GROUP_POS", "GROUP_XY"),
                     ("FASCIA_FRONT_Y", "FASCIA_Y"), ("BAY_TOP_Z", "BAY_Z_TOP")):
        if hasattr(exterior, alt):
            values[key] = getattr(exterior, alt)
    values["GROUP_XY"] = tuple(values["GROUP_XY"])[:2]
    return values


# ---------------------------------------------------------------------------
# Mesh helpers. Everything is made in the parent's local frame, with no parent
# inverse, so a part's location is simply its place in that frame.
# ---------------------------------------------------------------------------

def _finish(bm, name, coll, material, parent, loc, rot, sharp=35.0, bevel=0.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.set_sharp_from_angle(angle=sharp * DEG)
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    if material is not None:
        me.materials.append(mat(material) if isinstance(material, str) else material)
    obj.parent = parent
    obj.location = loc
    obj.rotation_euler = rot
    if bevel > 0.0:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = "ANGLE"
        mod.angle_limit = 40 * DEG
    if bevel > 0.0 or len(me.polygons) > 150:  # curved surfaces; flat caps keep their own normals
        wn = obj.modifiers.new("normals", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
    return obj


def _lathe(name, profile, coll, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0),
           seg=64, closed=False, cap0=False, cap1=False, sharp=35.0, bevel=0.0):
    """Spin a (radius, z) profile about local Z."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * j / seg),
                                    r * math.sin(2 * math.pi * j / seg), z)) for j in range(seg)])
    n = len(rings)
    for i in range(n if closed else n - 1):
        a, b = rings[i], rings[(i + 1) % n]
        for j in range(seg):
            k = (j + 1) % seg
            bm.faces.new((a[j], a[k], b[k], b[j]))
    if cap0:
        bm.faces.new(rings[0])
    if cap1:
        bm.faces.new(rings[-1])
    return _finish(bm, name, coll, material, parent, loc, rot, sharp, bevel)


def _cyl(name, r, z0, z1, coll, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0),
         seg=48, bevel=0.0):
    return _lathe(name, [(r, z0), (r, z1)], coll, material, parent, loc, rot, seg,
                  cap0=True, cap1=True, bevel=bevel)


def _box(name, size, coll, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0),
         offset=(0, 0, 0), bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bmesh.ops.translate(bm, vec=offset, verts=bm.verts)
    return _finish(bm, name, coll, material, parent, loc, rot, bevel=bevel)


def _loft(name, rings, coll, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), cap0=False,
          cap1=False, sharp=40.0):
    """Skin a surface through rings of equal point count."""
    bm = bmesh.new()
    vs = [[bm.verts.new(q) for q in ring] for ring in rings]
    n = len(vs[0])
    for a, b in zip(vs, vs[1:]):
        for j in range(n):
            k = (j + 1) % n
            bm.faces.new((a[j], a[k], b[k], b[j]))
    if cap0:
        bm.faces.new(vs[0])
    if cap1:
        bm.faces.new(vs[-1])
    return _finish(bm, name, coll, material, parent, loc, rot, sharp)


def _superellipse(a, b, n, seg):
    out = []
    for j in range(seg):
        t = 2 * math.pi * j / seg
        c, s = math.cos(t), math.sin(t)
        out.append((a * math.copysign(abs(c) ** (2 / n), c), b * math.copysign(abs(s) ** (2 / n), s)))
    return out


def _catmull(pts, per=8):
    """Dense points on a smooth curve through pts."""
    P = [Vector(q) for q in pts]
    P = [P[0]] + P + [P[-1]]
    out = []
    for i in range(1, len(P) - 2):
        for k in range(per):
            t = k / per
            out.append(0.5 * (2 * P[i] + (P[i + 1] - P[i - 1]) * t
                              + (2 * P[i - 1] - 5 * P[i] + 4 * P[i + 1] - P[i + 2]) * t * t
                              + (3 * P[i] - P[i - 1] - 3 * P[i + 1] + P[i + 2]) * t ** 3))
    out.append(P[-2])
    return out


def _ink(name, rgba):
    """A printed colour that stays saturated behind the lens."""
    m = mat(name, rgba, 0.0, 0.5)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = rgba
    bsdf.inputs["Emission Strength"].default_value = 0.4
    return m


def _bright():
    return mat("chrome_bright", (0.93, 0.93, 0.95, 1.0), 1.0, 0.07)


def _stream(name, profile, fluid, coll, parent, loc=(0, 0, 0)):
    """A visible jet: spun about local Z from its source at the origin, translucent, kept out of renders."""
    look = {"coffee": (0.30, 0.15, 0.05, 0.80), "water": (0.70, 0.85, 1.0, 0.45), "steam": (1.0, 1.0, 1.0, 0.28)}
    obj = _lathe(name, profile, coll, mat(f"stream_{fluid}", look[fluid], 0.0, 0.3, look[fluid][3]), parent,
                 loc, seg=20, cap0=True, cap1=True, sharp=60.0)
    obj.hide_render = True
    return obj


def _sphere(name, r, coll, material, parent=None, loc=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    return _finish(bm, name, coll, material, parent, loc, (0, 0, 0), sharp=180.0)


def _empty(name, coll, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = 0.01
    coll.objects.link(obj)
    obj.parent = parent
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def _text(name, body, size, coll, material, parent=None, loc=(0, 0, 0), rotz=0.0,
          thickness=0.00012):
    """A printed legend: a text object converted to a thin mesh, facing local +Z."""
    cu = bpy.data.curves.new(name + "_font", "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.resolution_u = 2
    cu.extrude = thickness
    tmp = bpy.data.objects.new(name + "_tmp", cu)
    coll.objects.link(tmp)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    me.name = name
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(cu)
    obj = bpy.data.objects.new(name, me)
    obj["text"] = body  # the words it reads, carried into the glTF file as the node's extras
    coll.objects.link(obj)
    me.materials.append(mat(material) if isinstance(material, str) else material)
    obj.parent = parent
    obj.location = loc
    obj.rotation_euler = (0, 0, rotz)
    return obj


def _marks(name, marks, coll, material, parent, z):
    """Radial scale marks in one mesh. marks: (angle_rad, r_inner, r_outer, width)."""
    bm = bmesh.new()
    for ang, r0, r1, w in marks:
        res = bmesh.ops.create_cube(bm, size=1.0)
        verts = res["verts"]
        bmesh.ops.scale(bm, vec=(r1 - r0, w, 0.0002), verts=verts)
        bmesh.ops.translate(bm, vec=((r0 + r1) / 2, 0, 0), verts=verts)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Z"), verts=verts)
    return _finish(bm, name, coll, material, parent, (0, 0, z), (0, 0, 0))


def _arc(name, r0, r1, a0, a1, coll, material, parent, z, steps=24):
    """A flat printed band between two radii and two angles."""
    bm = bmesh.new()
    inner, outer = [], []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        inner.append(bm.verts.new((r0 * math.cos(a), r0 * math.sin(a), 0)))
        outer.append(bm.verts.new((r1 * math.cos(a), r1 * math.sin(a), 0)))
    for i in range(steps):
        bm.faces.new((inner[i], outer[i], outer[i + 1], inner[i + 1]))
    return _finish(bm, name, coll, material, parent, (0, 0, z), (0, 0, 0), sharp=180.0)


def _arc_text(name, body, size, radius, mid, coll, material, parent, z):
    """A legend bent round an arc: its middle at angle mid, reading clockwise."""
    t = _text(name, body, size, coll, material, parent, (0, 0, z), thickness=0.00006)
    for v in t.data.vertices:
        a = mid - v.co.x / radius
        r = radius + v.co.y
        v.co = (r * math.cos(a), r * math.sin(a), v.co.z)
    return t


def _tube(name, points, radius, coll, material, parent=None):
    obj = common.tube(name, points, radius, coll, material, parent=parent, resolution=12)
    obj.data.use_fill_caps = True
    obj.data.bevel_resolution = 5
    return obj


def _aim(direction):
    """Euler rotation that points local +Z along direction."""
    return Vector(direction).normalized().to_track_quat("Z", "Y").to_euler()


# ---------------------------------------------------------------------------
# Rounded-rectangle (and stadium) solids, for the gauge window and the key bank
# ---------------------------------------------------------------------------

def _rr_outline(w, h, r, per_corner=10):
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0.0), (-w / 2 + r, h / 2 - r, 90.0),
                       (-w / 2 + r, -h / 2 + r, 180.0), (w / 2 - r, -h / 2 + r, 270.0)):
        for i in range(per_corner + 1):
            a = (a0 + 90.0 * i / per_corner) * DEG
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _rr_solid(name, w, h, r, z0, z1, coll, material, parent=None, loc=(0, 0, 0), bevel=0.0,
              per_corner=10):
    bm = bmesh.new()
    out = _rr_outline(w, h, r, per_corner)
    lo = [bm.verts.new((x, y, z0)) for x, y in out]
    hi = [bm.verts.new((x, y, z1)) for x, y in out]
    bm.faces.new(lo)
    bm.faces.new(hi)
    for i in range(len(out)):
        k = (i + 1) % len(out)
        bm.faces.new((lo[i], lo[k], hi[k], hi[i]))
    return _finish(bm, name, coll, material, parent, loc, (0, 0, 0), bevel=bevel)


def _pillow(name, w, h, r, z0, z1, rnd, coll, material, parent=None, loc=(0, 0, 0),
            rot=(0, 0, 0), per_corner=8, steps=5):
    """A rounded-rectangle solid whose top edge rolls over with radius rnd."""
    bm = bmesh.new()
    loops = [[bm.verts.new((x, y, z0)) for x, y in _rr_outline(w, h, r, per_corner)]]
    for k in range(steps + 1):
        a = 0.5 * math.pi * k / steps
        d = rnd * (1 - math.cos(a))
        loops.append([bm.verts.new((x, y, z1 - rnd + rnd * math.sin(a))) for x, y in
                      _rr_outline(w - 2 * d, h - 2 * d, max(r - d, 1e-4), per_corner)])
    bm.faces.new(loops[0])
    bm.faces.new(loops[-1])
    n = len(loops[0])
    for a_, b_ in zip(loops, loops[1:]):
        for j in range(n):
            k = (j + 1) % n
            bm.faces.new((a_[j], a_[k], b_[k], b_[j]))
    return _finish(bm, name, coll, material, parent, loc, rot, sharp=50.0)


def _rr_ring(name, w, h, r, band, section, coll, material, parent=None, loc=(0, 0, 0),
             per_corner=12):
    """A bezel following a rounded rectangle. section: (inset, z) points, inset 0 = outer edge,
    inset 1 = inner edge (band metres further in)."""
    bm = bmesh.new()
    loops = []
    for t, z in section:
        d = band * t
        loops.append([bm.verts.new((x, y, z)) for x, y in
                      _rr_outline(w - 2 * d, h - 2 * d, r - d, per_corner)])
    n = len(loops[0])
    for i in range(len(loops)):
        a, b = loops[i], loops[(i + 1) % len(loops)]
        for j in range(n):
            k = (j + 1) % n
            bm.faces.new((a[j], a[k], b[k], b[j]))
    return _finish(bm, name, coll, material, parent, loc, (0, 0, 0), sharp=50.0)


# ---------------------------------------------------------------------------
# Gauges: two dials on one off-white face behind one stadium-shaped lens
# ---------------------------------------------------------------------------
SCALE_START = 210 * DEG  # low end stop (8 o'clock), measured anticlockwise from 3 o'clock
SCALE_SWEEP = 240 * DEG  # clockwise sweep to the high end stop (4 o'clock)
ORANGE = (1.0, 0.33, 0.0, 1.0)
RED = (0.92, 0.02, 0.02, 1.0)


def _scale_angle(fraction):
    return SCALE_START - SCALE_SWEEP * fraction


def _dial(gid, x, R, window, coll):
    """One dial on the shared face. Returns the needle object."""
    g = _empty(f"gauge_{gid}", coll, window, (x, 0.002, 0.0))
    zp = 0.00135
    n = 24
    marks = []
    for i in range(n + 1):
        major = i % 4 == 0
        marks.append((_scale_angle(i / n), R * (0.80 if major else 0.87), R,
                      0.0007 if major else 0.0004))
    _marks(f"gauge_{gid}_ticks", marks, coll, "print_black", g, zp)
    _arc(f"gauge_{gid}_scale_line", R * 0.985, R * 1.015, _scale_angle(0), _scale_angle(1), coll,
         "print_black", g, zp, steps=48)
    orange = _ink("print_orange", ORANGE)
    red = _ink("print_red", RED)
    if gid == "milk":
        # a narrow target band near the top right of the arc
        _arc(f"gauge_{gid}_band_target", R * 0.14, R * 0.86, 101 * DEG, 83 * DEG, coll, orange, g,
             zp - 0.00003)
        _arc_text(f"gauge_{gid}_legend", "OPTIMUM MILK TEMP", R * 0.125, R * 1.14, 122 * DEG, coll,
                  "print_black", g, zp)
        caption = "MILK\nTEMP"
    else:
        # a fan on the upper right: a grey sliver, amber, then red
        _arc(f"gauge_{gid}_band_grey", R * 0.14, R * 0.86, 102 * DEG, 86 * DEG, coll,
             _ink("print_grey", (0.45, 0.45, 0.47, 1.0)), g, zp - 0.00003)
        _arc(f"gauge_{gid}_band_orange", R * 0.14, R * 0.86, 86 * DEG, 48 * DEG, coll,
             _ink("print_amber", (1.0, 0.55, 0.0, 1.0)), g, zp - 0.00003)
        _arc(f"gauge_{gid}_band_red", R * 0.14, R * 0.86, 48 * DEG, -8 * DEG, coll, red, g,
             zp - 0.00003)
        caption = "COFFEE\nPRESSURE"
    _text(f"gauge_{gid}_caption", caption, R * 0.21, coll, "print_black", g, (0, -R * 0.95, zp))
    # end-stop pins the needle homes against
    for tag, f in (("lo", -0.05), ("hi", 1.05)):
        a = _scale_angle(f)
        _cyl(f"gauge_{gid}_stop_{tag}", 0.0006, 0.0012, 0.0032, coll, "plastic_black", g,
             (R * 0.45 * math.cos(a), R * 0.45 * math.sin(a), 0), seg=12)
    # needle: its own object, origin on the pivot, local Z out of the dial
    pivot = _empty(f"gauge_{gid}_pivot", coll, g, (0, 0, 0.0026), (0, 0, SCALE_START - math.pi / 2))
    bm = bmesh.new()
    L, tail, w0, w1, t = R * 0.92, R * 0.28, 0.0010, 0.00025, 0.0005
    vs = [(-w0, -tail), (w0, -tail), (w0, 0.0), (w1, L), (-w1, L), (-w0, 0.0)]
    lower = [bm.verts.new((px, py, 0.0)) for px, py in vs]
    upper = [bm.verts.new((px, py, t)) for px, py in vs]
    bm.faces.new(lower)
    bm.faces.new(upper)
    for i in range(len(vs)):
        k = (i + 1) % len(vs)
        bm.faces.new((lower[i], lower[k], upper[k], upper[i]))
    needle = _finish(bm, f"gauge_{gid}_needle", coll, "plastic_black", pivot, (0, 0, 0), (0, 0, 0))
    _lathe(f"gauge_{gid}_hub", [(0.0030, -0.0004), (0.0030, 0.0010), (0.0022, 0.0016)], coll,
           "plastic_black", needle, cap0=True, cap1=True, seg=32)
    return needle


def _gauge_cluster(x, zc, w, h, frame, coll, manifest):
    win = _empty("gauge_window", coll, frame, (x, zc, 0.0))
    band = 0.0045
    _rr_ring("gauge_bezel", w, h, h / 2, band,
             [(0.0, 0.0), (0.0, 0.0018), (0.04, 0.0030), (0.14, 0.0040), (0.30, 0.0047), (0.50, 0.0050),
              (0.70, 0.0047), (0.86, 0.0040), (0.96, 0.0030), (1.0, 0.0018), (1.0, 0.0)],
             coll, "chrome", win)
    iw, ih = w - 2 * band, h - 2 * band
    _rr_solid("gauge_face", iw, ih, ih / 2, 0.0, 0.0012, coll, "gauge_face", win, per_corner=16)
    _rr_solid("gauge_glass", iw, ih, ih / 2, 0.0036, 0.0041, coll,
              mat("gauge_lens", (0.95, 0.97, 1.0, 1.0), 0.0, 0.25, 0.02), win, per_corner=16)
    R = ih * 0.36
    dx = w * 0.235
    for gid, sx in (("milk", -1), ("brew", 1)):
        needle = _dial(gid, sx * dx, R, win, coll)
        manifest.append({"name": needle.name, "kind": "needle", "input": f"gauge.{gid}",
                         "axis": "y", "min_deg": 0,
                         "max_deg": -round(SCALE_SWEEP / DEG)})
    _text("gauge_fill_tank", "FILL TANK", ih * 0.075, coll, "print_black", win, (0, ih * 0.36, 0.0034))
    # low-water lamp on the gauge assembly, under its legend between the dials
    red = (1.0, 0.12, 0.05)
    _lathe("led_water", [(0.0018, 0.0012), (0.0018, 0.0018), (0.0010, 0.0022), (0.0, 0.0022)],
           coll, common.emissive("led_water_mat", red), win, (0, ih * 0.22, 0), seg=20)
    manifest.append({"name": "led_water", "kind": "indicator", "input": "indicator.water",
                     "color": list(red)})


# ---------------------------------------------------------------------------
# Keys and their indicators
# ---------------------------------------------------------------------------
KEYS = (
    # control id, legend drawn on the cap, indicator elements (record: PWR 1, MAN 2, ONE 1,
    # TWO 2, PRG 2)
    ("power", "icon_power", 1),
    ("manual", "MANUAL", 2),
    ("one_cup", "icon_cup", 1),
    ("two_cup", "icon_cups", 2),
    ("program", "PROGRAM", 2),
)
KEY_PROUD, KEY_TRAVEL = 0.0034, 0.0015
LED_WHITE = (0.85, 0.93, 1.0)


def _cup_icon(bm, cx, cy, s):
    """A cup on a saucer, seen from the side, about 2 s wide."""
    steps = 10
    rim = [bm.verts.new((cx + s * 0.62 * math.cos(math.pi + math.pi * i / steps),
                         cy + s * 0.15 + s * 0.62 * math.sin(math.pi + math.pi * i / steps), 0))
           for i in range(steps + 1)]
    bm.faces.new(rim)
    for x0, x1, y0, y1 in ((-s, s, -0.62 * s, -0.50 * s),):
        bm.faces.new([bm.verts.new((cx + px, cy + py, 0)) for px, py in
                      ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
    inner, outer = [], []
    for i in range(steps + 1):
        a = -80 * DEG + 160 * DEG * i / steps
        inner.append(bm.verts.new((cx + s * 0.62 + s * 0.16 * math.cos(a),
                                   cy - s * 0.08 + s * 0.16 * math.sin(a), 0)))
        outer.append(bm.verts.new((cx + s * 0.62 + s * 0.28 * math.cos(a),
                                   cy - s * 0.08 + s * 0.28 * math.sin(a), 0)))
    for i in range(steps):
        bm.faces.new((inner[i], outer[i], outer[i + 1], inner[i + 1]))


def _key_legend(name, legend, kw, kh, coll, key, z):
    ink = mat("print_key", (0.10, 0.10, 0.11, 1.0), 0.0, 0.6)
    y = kh * 0.12
    if legend == "icon_power":
        r = kh * 0.24
        bm = bmesh.new()
        steps = 24
        inner, outer = [], []
        for i in range(steps + 1):
            a = (125 + 290 * i / steps) * DEG
            inner.append(bm.verts.new((r * 0.80 * math.cos(a), y + r * 0.80 * math.sin(a), 0)))
            outer.append(bm.verts.new((r * math.cos(a), y + r * math.sin(a), 0)))
        for i in range(steps):
            bm.faces.new((inner[i], outer[i], outer[i + 1], inner[i + 1]))
        bm.faces.new([bm.verts.new((px, y + py, 0)) for px, py in
                      ((-r * 0.11, r * 0.25), (r * 0.11, r * 0.25), (r * 0.11, r * 1.15),
                       (-r * 0.11, r * 1.15))])
        return _finish(bm, name, coll, ink, key, (0, 0, z), (0, 0, 0), sharp=180.0)
    if legend in ("icon_cup", "icon_cups"):
        bm = bmesh.new()
        s = kh * 0.26
        if legend == "icon_cup":
            _cup_icon(bm, -s * 0.1, y, s)
        else:
            _cup_icon(bm, -s * 1.25, y, s)
            _cup_icon(bm, s * 1.05, y, s)
        return _finish(bm, name, coll, ink, key, (0, 0, z), (0, 0, 0), sharp=180.0)
    return _text(name, legend, kh * 0.27, coll, ink, key, (0, y, z), thickness=0.00006)


def _key_bank(x, zc, w, h, frame, coll, manifest):
    bank = _empty("key_bank", coll, frame, (x, zc, 0.0))
    _pillow("key_bank_surround", w, h, h * 0.42, 0.0, 0.0018, 0.0012, coll, "plastic_black", bank,
            per_corner=12)
    gap, margin = 0.0024, 0.0042
    kw = (w - 2 * margin - 4 * gap) / 5
    kh = h - 2 * margin
    for i, (control, legend, elements) in enumerate(KEYS):
        kx = -w / 2 + margin + kw / 2 + i * (kw + gap)
        key = _pillow(f"key_{control}", kw, kh, 0.0034, -0.003, KEY_PROUD, 0.0013, coll,
                      mat("key_cap_satin", (0.80, 0.80, 0.82, 1.0), 1.0, 0.28), bank, (kx, 0, 0))
        manifest.append({"name": key.name, "kind": "button", "control": control, "axis": "y",
                         "travel_m": KEY_TRAVEL, "press_dir": -1})
        _key_legend(f"legend_{control}", legend, kw, kh, coll, key, KEY_PROUD + 0.00003)
        # the indicator elements show through the cap, under the legend
        tags = [""] if elements == 1 else ["_a", "_b"]
        for j, tag in enumerate(tags):
            dx = 0.0 if elements == 1 else (-1 if j == 0 else 1) * kw * 0.16
            name = f"led_{control}{tag}"
            _rr_solid(name, kw * 0.22, kh * 0.11, kh * 0.055, 0.0, 0.0003, coll,
                      common.emissive(f"{name}_mat", LED_WHITE), key,
                      (dx, -kh * 0.30, KEY_PROUD), per_corner=4)
            manifest.append({"name": name, "kind": "indicator", "input": f"indicator.{control}",
                             "color": list(LED_WHITE)})


# ---------------------------------------------------------------------------
# Side dials
# ---------------------------------------------------------------------------

def _knob(control, x_sign, y, z, coll, manifest):
    side = "right" if x_sign > 0 else "left"
    frame = _empty(f"knob_{control}_frame", coll, None, (x_sign * WIDTH / 2, y, z),
                   (0, x_sign * 90 * DEG, 0))
    # polished cup housing the knob sits in, standing out of the side of the head
    _lathe(f"knob_{control}_escutcheon",
           [(0.0275, -0.022), (0.0275, 0.0075), (0.0270, 0.0098), (0.0256, 0.0114), (0.0238, 0.0120),
            (0.0218, 0.0116), (0.0208, 0.0102), (0.0205, 0.0070)],
           coll, _bright(), frame, seg=72, cap0=True, sharp=50.0)
    off = 0.0075
    prof = [(0.0180, off), (0.0188, off + 0.0020), (0.0190, off + 0.0050), (0.0190, off + 0.0190)]
    prof += [(0.0145 + 0.0045 * math.cos(a * DEG), off + 0.0190 + 0.0045 * math.sin(a * DEG))
             for a in (15, 30, 45, 60, 75, 90)]
    prof += [(0.0080, off + 0.0232), (0.0, off + 0.0230)]
    knob = _lathe(f"knob_{control}", prof, coll, "plastic_black", frame, seg=72, cap0=True, sharp=50.0)
    up = -x_sign  # the frame's local X that points up the machine
    # small pointer rib moulded on the knob's rim
    _pillow(f"knob_{control}_grip", 0.0070, 0.0042, 0.0020, off + 0.004, off + 0.0236, 0.0016, coll,
            "plastic_black", knob, (up * 0.0172, 0, 0), per_corner=6)
    _box(f"knob_{control}_mark", (0.0050, 0.0010, 0.0003), coll, "print_white", knob,
         (up * 0.0160, 0, off + 0.0237))
    # legend printed on the frame above the knob: an arc scale and its words
    ink = mat("print_frame", (0.02, 0.02, 0.02, 1.0), 0.0, 0.5)
    mid = 0.0 if up > 0 else math.pi
    _arc(f"knob_{control}_scale", 0.0320, 0.0345, mid - 38 * DEG, mid + 38 * DEG, coll, ink, frame, 0.0002)
    _marks(f"knob_{control}_ticks", [(mid + (-38 + 76 * j / 8) * DEG, 0.0348, 0.0374, 0.0005)
                                     for j in range(9)], coll, ink, frame, 0.0002)
    if control == "steam":  # the warning triangle ahead of the flush legend
        tri = _empty(f"knob_{control}_warning_frame", coll, frame, (up * 0.0522, -x_sign * 0.0275, 0.0002))
        _arc(f"knob_{control}_warning", 0.0011, 0.0021, mid, mid + 2 * math.pi, coll, ink, tri, 0.0, steps=3)
    words = [("HOT WATER" if control == "hot_water" else "STEAM", 0.0048, 0.0440), ("OFF", 0.0034, 0.0385)]
    if control == "steam":
        words.append(("FLUSH STEAM AFTER USE", 0.0034, 0.0520))
    for i, (word, size, r) in enumerate(words):
        _text(f"knob_{control}_legend_{i}", word, size, coll, ink, frame, (up * r, 0, 0.0002),
              rotz=x_sign * 90 * DEG, thickness=0.00006)
    manifest.append({"name": knob.name, "kind": "knob", "control": control,
                     "input": f"switch.{control}", "axis": "y",
                     "min_deg": 0, "max_deg": 90, "side": side})
    return knob


# ---------------------------------------------------------------------------
# Group head and portafilter
# ---------------------------------------------------------------------------
COLLAR_R_TOP, COLLAR_R_BOTTOM, COLLAR_H = 0.0470, 0.0440, 0.064
BELL_H, BELL_DY, BELL_N = 0.052, -0.008, 2.6
KNOB_BACK = 0.045  # the side dials' axis, this far behind the fascia's bottom edge


def _bell_ab(z):
    """Half-width and half-depth of the housing bell at height z below the head (z <= 0)."""
    t = min(max(-z / BELL_H, 0.0), 1.0)
    fl = math.exp(min(z, 0.0) / 0.005)
    return 0.051 - 0.004 * t + 0.008 * fl, 0.049 - 0.004 * t + 0.004 * fl


def _wrap_on_bell(obj, z_mid, inset=0.0):
    """Lay a flat legend (made in X-Z about the origin) on the front of the housing bell,
    sunk into it by inset."""
    for v in obj.data.vertices:
        x, depth, z = v.co.x, v.co.y, v.co.z + z_mid
        a, b = _bell_ab(z)
        front = b * (1 - min(abs(x) / a, 0.99) ** BELL_N) ** (1 / BELL_N)
        v.co = (x, BELL_DY - front - 0.00012 + depth + inset, z)


def _shoulder_section(u, reach_end, knob_dy):
    """Corner points (y, z) of the chrome wedge under the head at |x| = u, in the group's frame:
    fascia bottom edge, front and back of the flat underside, and where it meets the head."""
    s = min(max((u - 0.050) / (reach_end - 0.050), 0.0), 1.0)
    e = s * s * (3 - 2 * s)
    d = 0.032 - 0.008 * e                    # how far the wedge hangs below the head
    yb = -0.004 + (knob_dy + 0.020) * e
    yt = 0.030 + (knob_dy + 0.006) * e
    return [(-0.0735, 0.0195), (-0.046, -d), (yb, -d), (yt, 0.004), (yt, 0.020)]


def _shoulder_at(u, reach_end, knob_dy):
    """Where an outlet hangs from the wedge at |x| = u: (y, depth below the head)."""
    sec = _shoulder_section(u, reach_end, knob_dy)
    return (sec[1][0] + sec[2][0]) / 2, -sec[1][1]


def _soft_corners(pts, soft, c=0.005):
    """Break the listed corners of a closed polygon into three points so they shade as a soft crease."""
    out = []
    n = len(pts)
    for i, q in enumerate(pts):
        if i not in soft:
            out.append(q)
            continue
        q = Vector(q)
        da = (Vector(pts[i - 1]) - q).normalized()
        db = (Vector(pts[(i + 1) % n]) - q).normalized()
        out += [tuple(q + da * c), tuple(q + (da + db) * c * 0.28), tuple(q + db * c)]
    return out


def _housing(root, reach_end, knob_dy, coll):
    """The polished group housing: a bell under the head, and each side of it a broad faceted
    wedge of the head's underside rising outward to the knob housing. Returns the bell."""
    rr = 0.006
    zs = [0.014, 0.0, -0.002, -0.004, -0.007, -0.011, -0.016]
    zs += [-0.016 - (BELL_H - rr - 0.016) * k / 4 for k in range(1, 5)]
    rings = []
    for z in zs:
        a, b = _bell_ab(z)
        rings.append([(x, y + BELL_DY, z) for x, y in _superellipse(a, b, BELL_N, 96)])
    a, b = _bell_ab(-BELL_H)
    for k in range(1, 5):
        ph = k * math.pi / 8
        d = rr * (1 - math.cos(ph))
        rings.append([(x, y + BELL_DY, -BELL_H + rr - rr * math.sin(ph)) for x, y in
                      _superellipse(a - d, b - d, BELL_N, 96)])
    bell = _loft("group_housing", rings, coll, _bright(), root, cap0=True, cap1=True)
    n = 56
    rings = []
    for i in range(n + 1):
        x = -reach_end + 2 * reach_end * i / n
        sec = _soft_corners(_shoulder_section(abs(x), reach_end, knob_dy), (1, 2))
        rings.append([(x, y, z) for y, z in sec])
    _loft("group_shoulders", rings, coll, _bright(), root, cap0=True, cap1=True, sharp=42.0)
    return bell


def outlet_positions():
    """World (x, y, z) of the fittings the steam wand and the hot water spout hang from, for the
    module that pipes them."""
    c = _exterior_constants()
    gx, gy = c["GROUP_XY"]
    reach_end = WIDTH / 2 - 0.002
    reach = min(WIDTH / 2 - 0.040, 0.105 * WIDTH / 0.283)
    cy, hang = _shoulder_at(reach, reach_end, c["FASCIA_Y"] + KNOB_BACK - gy)
    z = c["BAY_Z_TOP"] - hang + 0.010  # the outlets hang from the flat underside of the shoulders
    return {"wand": (gx - reach, gy + cy, z), "spout": (gx + reach * 0.95, gy + cy, z)}


def _group(gx, gy, top, reach_end, knob_dy, grille_z, coll):
    root = _empty("group_head", coll, None, (gx, gy, top))
    bell = _housing(root, reach_end, knob_dy, coll)
    # the group ring under the bell, where the portafilter locks; its material is its own, so the
    # viewer can make it glow with the brew pressure
    zb = -BELL_H
    _lathe("group_collar",
           [(0.0400, zb + 0.004), (0.0450, zb + 0.0025), (0.0464, zb + 0.0005), (COLLAR_R_TOP, zb - 0.002),
            (COLLAR_R_TOP, -COLLAR_H + 0.004), (0.0465, -COLLAR_H + 0.0015), (0.0453, -COLLAR_H + 0.0004),
            (COLLAR_R_BOTTOM, -COLLAR_H), (0.0350, -COLLAR_H), (0.0350, -COLLAR_H + 0.012),
            (0.0300, -COLLAR_H + 0.012)],
           coll, mat("group_collar_chrome", (0.93, 0.93, 0.95, 1.0), 1.0, 0.07), root, seg=96, sharp=40.0)
    # the legend engraved in the front of the bell: each word is cut into the surface and a
    # frosted floor laid in the cut
    frost = mat("engraving_frost", (0.50, 0.50, 0.52, 1.0), 1.0, 0.55)
    for i, word in enumerate(("TWIN", "THERMOBLOCK", "SYSTEM")):
        z_mid = -0.0215 - i * 0.0072
        for tag, thick in (("", 0.00004), ("_cut", 0.0008)):
            t = _text(f"group_legend_{word.lower()}{tag}", word, 0.0044, coll, frost, root, thickness=thick)
            for v in t.data.vertices:  # stand the flat text up: its Y becomes Z, its thickness Y
                v.co = (v.co.x, -v.co.z, v.co.y)
            _wrap_on_bell(t, z_mid, 0.0 if tag else 0.0007)
            if tag:
                faces = len(bell.data.polygons)
                try:
                    common.boolean_cut(bell, t)
                except Exception:
                    bpy.data.objects.remove(t, do_unlink=True)
                if len(bell.data.polygons) == faces:
                    print("ENGRAVING NOT CUT:", word)
    bell.data.set_sharp_from_angle(angle=40 * DEG)
    zs = -COLLAR_H + 0.012
    _cyl("group_shower_screen", 0.0300, zs - 0.0008, zs, coll, "steel_polished", root, seg=64)
    for i, r in enumerate((0.008, 0.013, 0.018, 0.023, 0.027)):
        _lathe(f"group_screen_ring_{i}", [(r - 0.0006, zs - 0.0009), (r + 0.0006, zs - 0.0009)],
               coll, "plastic_grey", root, seg=48)
    _lathe("group_screen_screw", [(0.0035, zs - 0.0008), (0.0035, zs - 0.0018),
                                  (0.0022, zs - 0.0026), (0.0, zs - 0.0026)], coll,
           "steel_polished", root, seg=24)
    _lathe("group_gasket", [(0.0350, zs - 0.0005), (0.0300, zs - 0.0005)], coll, "rubber_black",
           root)
    # bayonet lugs cast inside the collar mouth, left and right
    for tag, sx in (("l", -1), ("r", 1)):
        _box(f"group_lug_{tag}", (0.005, 0.026, 0.004), coll, "cast_alloy", root,
             (sx * 0.0335, 0.0, -COLLAR_H + 0.003), bevel=0.001)

    # portafilter, locked: the handle sits a little past centre, toward the operator's right
    pf = _empty("portafilter", coll, root, (0, 0, -COLLAR_H), (0, 0, 12 * DEG))
    _lathe("portafilter_body",
           [(0.0300, 0.006), (0.0338, 0.006), (0.0345, 0.0050), (0.0345, 0.0012), (0.0368, -0.0005),
            (0.0378, -0.0020), (0.0380, -0.0045), (0.0372, -0.0065), (0.0368, -0.020), (0.0360, -0.026),
            (0.0338, -0.031), (0.0300, -0.0350), (0.0240, -0.0378), (0.0150, -0.0392), (0.0, -0.0396)],
           coll, "steel_polished", pf, seg=72, sharp=50.0)
    for tag, sx in (("l", -1), ("r", 1)):
        _box(f"portafilter_lug_{tag}", (0.006, 0.018, 0.004), coll, "chrome", pf,
             (sx * 0.0345, 0.0, 0.0085), bevel=0.001)
    # twin spouts
    _box("portafilter_spout_block", (0.038, 0.016, 0.011), coll, "chrome", pf, (0, 0, -0.040),
         bevel=0.004)
    for tag, s in (("l", -1), ("r", 1)):
        _tube(f"portafilter_spout_{tag}",
              [(s * 0.007, 0, -0.041), (s * 0.015, 0, -0.044), (s * 0.018, 0, -0.049),
               (s * 0.018, 0, -0.057)], 0.0050, coll, "chrome", pf)
        _lathe(f"portafilter_spout_bore_{tag}", [(0.0034, 0.0), (0.0, 0.0)], coll, "plastic_black",
               pf, (s * 0.018, 0, -0.0572), seg=16)
    # coffee from each spout down to the grille
    fall = top - COLLAR_H - 0.0572 - grille_z
    for side, s in (("left", -1), ("right", 1)):
        _stream(f"stream_coffee_{side}", [(0.0017, 0.0), (0.0013, -fall * 0.5), (0.0012, -fall)], "coffee", coll,
                pf, (s * 0.018, 0, -0.0572))
    # handle: chrome neck, black grip, tipped slightly down
    h = _empty("portafilter_handle_frame", coll, pf, (0, -0.034, -0.013), (98 * DEG, 0, 0))
    _lathe("portafilter_neck", [(0.0080, -0.004), (0.0080, 0.018), (0.0100, 0.024), (0.0112, 0.028)],
           coll, "steel_polished", h, seg=32, cap0=True, cap1=True)
    _lathe("portafilter_handle",
           [(0.0112, 0.028), (0.0124, 0.032), (0.0130, 0.040), (0.0127, 0.055), (0.0120, 0.075),
            (0.0119, 0.092), (0.0126, 0.110), (0.0140, 0.126), (0.0153, 0.138), (0.0157, 0.145),
            (0.0152, 0.151), (0.0132, 0.156), (0.0095, 0.1590), (0.0045, 0.1603), (0.0, 0.1606)],
           coll, "plastic_black", h, seg=40, cap0=True, sharp=50.0)
    return root


# ---------------------------------------------------------------------------
# Steam wand and hot water spout
# ---------------------------------------------------------------------------

def _wand(x, y, top, drop, grille_z, coll):
    """The steam wand in its parked pose, hanging from a ball joint under the head.
    x is on the operator's left, so the wand leans outward toward -X and forward."""
    root = _empty("steam_wand", coll, None, (x, y, top))
    _lathe("steam_wand_socket", [(0.0150, -0.010), (0.0150, -0.016), (0.0138, -0.0195), (0.0115, -0.0215),
                                 (0.0, -0.0215)], coll, _bright(), root, seg=48, cap0=True, sharp=50.0)
    _sphere("steam_wand_ball", 0.0095, coll, "chrome", root, (0, 0, -0.023))
    k = drop / 0.150
    ctrl = [(0, 0, -0.023), (0.0, -0.002, -0.040 * k), (-0.002, -0.010, -0.054 * k),
            (-0.006, -0.027, -0.068 * k), (-0.008, -0.040, -0.086 * k),
            (-0.008, -0.043, -0.110 * k), (-0.008, -0.044, -0.150 * k)]
    pts = _catmull(ctrl, 8)
    _tube("steam_wand_tube", [tuple(q) for q in pts], 0.0045, coll, "steel_polished", root)
    # black silicone grip over the sloping middle of the tube
    g = pts[17:35]
    _tube("steam_wand_grip", [tuple(q) for q in g], 0.0082, coll, "rubber_black", root)
    for tag, q in (("a", g[0]), ("b", g[-1])):
        _sphere(f"steam_wand_grip_end_{tag}", 0.0082, coll, "rubber_black", root, tuple(q))
    end, prev = pts[-1], pts[-2]
    d = (end - prev).normalized()
    tip = _empty("steam_wand_tip_frame", coll, root, end, _aim(d))
    _lathe("steam_wand_tip", [(0.0045, -0.004), (0.0058, -0.0025), (0.0062, -0.0005), (0.0062, 0.006),
                              (0.0058, 0.010), (0.0048, 0.0135), (0.0034, 0.0158), (0.0018, 0.0168),
                              (0.0, 0.017)], coll, "chrome", tip, seg=32, cap0=True, sharp=50.0)
    # the plume stops short of the grille at this rest pose
    tip_z = top + end.z + d.z * 0.017
    reach = min(0.103, (tip_z - grille_z - 0.004) / max(-d.z, 0.2))
    _stream("stream_steam", [(0.0012, 0.017)] + [(r * reach / 0.103, 0.017 + t * reach) for r, t in
                                                 ((0.0045, 0.15), (0.0100, 0.42), (0.0150, 0.76),
                                                  (0.0125, 0.92), (0.0, 1.0))], "steam", coll, tip)
    # temperature-sensing disc on the outside of the wand, seated in an O-ring
    side = Vector((0, -1, 0))
    side = (side - side.dot(d) * d).normalized()
    at = end - d * 0.022 + side * 0.0042
    disc = _empty("steam_wand_sensor_frame", coll, root, at, _aim(side))
    _lathe("steam_wand_sensor_oring", [(0.0046, -0.001), (0.0046, 0.0014), (0.0032, 0.0014)], coll,
           "rubber_black", disc, seg=24, cap0=True)
    _lathe("steam_wand_sensor_disc", [(0.0032, 0.0), (0.0032, 0.0020), (0.0026, 0.0025),
                                      (0.0, 0.0025)], coll, "steel_polished", disc, seg=24)
    return root


def _spout(x, y, top, grille_z, coll):
    """The hot water outlet: a short fixed polished tube straight down."""
    root = _empty("hot_water_spout", coll, None, (x, y, top))
    _lathe("hot_water_boss", [(0.0130, -0.010), (0.0130, -0.016), (0.0115, -0.0195), (0.0085, -0.0215),
                              (0.0050, -0.0215)], coll, _bright(), root, seg=48, cap0=True, sharp=50.0)
    _lathe("hot_water_tube", [(0.0050, 0.0), (0.0050, -0.060), (0.0058, -0.0625), (0.0064, -0.066),
                              (0.0064, -0.078), (0.0058, -0.0815), (0.0044, -0.083), (0.0034, -0.083),
                              (0.0034, -0.074)], coll, "chrome", root, seg=40, sharp=50.0)
    _cyl("hot_water_bore", 0.0034, -0.0741, -0.0740, coll, "plastic_black", root, seg=16)
    fall = top - 0.083 - grille_z
    _stream("stream_hot_water", [(0.0026, 0.0), (0.0020, -fall * 0.5), (0.0018, -fall)], "water", coll, root,
            (0, 0, -0.083))
    return root


# ---------------------------------------------------------------------------

def build(collection):
    coll = collection
    c = _exterior_constants()
    fy, z0, z1 = c["FASCIA_Y"], c["FASCIA_Z_MIN"], c["FASCIA_Z_MAX"]
    gx, gy = c["GROUP_XY"]
    bay_top = c["BAY_Z_TOP"]
    manifest = []

    # the fascia frame lies on the raked face: local X to the operator's right, local Y up the
    # slope from the fascia's bottom edge, local Z out of the fascia
    rake = c["FASCIA_RAKE_DEG"] * DEG
    frame = _empty("panel_frame", coll, None, (0.0, fy, z0), (90 * DEG - rake, 0, 0))
    slope = (z1 - z0) / math.cos(rake)
    k = WIDTH / 0.283          # the photographs are scaled against a 283 mm wide body
    row = slope * 0.53         # gauge window and key bank share one centre line

    # gauge window on the left half, key bank on the right half
    _gauge_cluster(-0.078 * k, row, 0.085 * k, 0.042 * k, frame, coll, manifest)
    _key_bank(0.045 * k, row, 0.150 * k, 0.022 * k, frame, coll, manifest)

    # side dials at the lower front corner of the head's side faces, where the head meets the
    # chrome shoulder: steam on the left above the wand, hot water on the right above the spout
    knob_y = fy + KNOB_BACK
    _knob("steam", -1, knob_y, bay_top, coll, manifest)
    _knob("hot_water", 1, knob_y, bay_top, coll, manifest)

    grille_z = c["BAY_Z_BOTTOM"]
    _group(gx, gy, bay_top, WIDTH / 2 - 0.002, knob_y - gy, grille_z, coll)
    out = outlet_positions()
    wx, wy, out_z = out["wand"]
    drop = min(0.150, out_z - grille_z - 0.029)
    _wand(wx, wy, out_z, drop, grille_z, coll)
    _spout(*out["spout"], grille_z, coll)
    # estimated pressure shown on the group ring, and anchors where the view may show values
    manifest.append({"name": "group_collar", "kind": "pressure", "input": "pressure.brew", "max_bar": 12})
    _empty("readout_group", coll, None, (gx + 0.072, gy - 0.030, bay_top - COLLAR_H + 0.008))
    manifest.append({"name": "readout_group", "kind": "readout", "inputs": ["pressure.brew", "temperature.brew_outlet", "flow.coffee"],
                     "label": "Group"})
    _empty("readout_milk", coll, None, (wx - 0.040, wy - 0.044, out_z - drop))
    manifest.append({"name": "readout_milk", "kind": "readout", "inputs": ["temperature.milk", "pressure.steam"],
                     "label": "Milk"})
    # the headline: in the open bay beside the spouts, where a cup stands, clear of the streams
    _empty("readout_shot", coll, None, (gx + 0.060, gy - 0.030, grille_z + 0.045))
    manifest.append({"name": "readout_shot", "kind": "readout",
                     "inputs": ["delivery.volume", "delivery.time", "pressure.brew", "temperature.brew_outlet"],
                     "label": "Shot"})
    # what comes out, mirrored from published state. De-energised, the three-way valve leaves the
    # coffee block on the group; energised it diverts to the hot water outlet (the record). A stream
    # also needs the flow meter turning: the twin shows water only where the machine measures it.
    for side in ("left", "right"):
        manifest.append({"name": f"stream_coffee_{side}", "kind": "stream",
                         "when": ["actuator.pump_coffee", "flow.coffee"],
                         "unless": ["actuator.valve_three_way"], "fluid": "coffee",
                         "rate": "flow.coffee", "rate_max": 4.0})
    manifest.append({"name": "stream_hot_water", "kind": "stream",
                     "when": ["actuator.pump_coffee", "actuator.valve_three_way", "flow.coffee"],
                     "fluid": "water", "rate": "flow.coffee", "rate_max": 4.0})
    manifest.append({"name": "stream_steam", "kind": "stream", "when": ["actuator.pump_steam", "switch.steam"],
                     "fluid": "steam", "rate": "flow.steam", "rate_max": 2.0})
    return manifest
