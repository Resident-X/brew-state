"""The parts inside the casing: thermoblocks, pumps, valves, tubing and wiring.

WHAT IS FROM THE RECORD (docs/sunbeam-em7000/reference-machine.md):
the set of parts and how they join. Two thermoblocks, coffee (espresso and hot
water) and steam; a thermostat in series with each element (110 C coffee, 200 C
steam); an NTC on each block; the coffee pump (Ulka EP5, 48 W) with a 110 C
thermostat and a pulsation damper; the steam pump (JYPC-4, 22 W) with an
over-pressure valve on its cold side discharging to the drip tray; a flow meter
on the suction line ahead of the coffee pump; a three-way solenoid valve on the
coffee block's outlet sending water to the group head or the hot water outlet; a
two-way solenoid valve on a second coffee block outlet opening to the drain; a
brass relief adapter on the coffee block (function not established); the steam
path through a manual knob valve to the wand; the mains bundle entering the
controller enclosure along its left edge and the low-voltage bundle through the
cut-away in its right wall; a chassis earth stud with a green-and-yellow wire in
the top section. The steam block is above and behind the board, the coffee block
above and forward of it, and water tubes run along the left and right sides of
the enclosure.

WHAT IS AN ESTIMATE: every position, size and shape here. The record gives no
positions inside the body beyond the neighbour distances above, and no part's
dimensions, so each part is the recognisable generic form of its kind, placed
plausibly inside the volumes exterior.py leaves: the head above the cup bay,
the slot between the splash-back and the tank, and the base under the drip
tray. The cup bay is open at the front and the sides and the drip tray fills
the base under it, so nothing is put forward of the splash-back below the head.
The tank has one outlet on its machine-facing wall (the owner's photograph);
the record does not say how the two pumps share it, so a tee is assumed, with
the flow meter in the coffee pump's branch as the record places it. Which pump
sits on which side, the tube routes and the fittings' places are guesses. Every
tube and wire path and every solid part's bounding box is checked against those
volumes as it is built, and anything outside them fails the build.

NOT MODELLED AS ASKED: there is no pressure-gauge capillary. The record's two
panel gauges are driven electrically, so they get wires from the low-voltage
bundle instead of a capillary the machine does not have. No separate thermal
fuse is modelled either: the record says none was found.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import common
from common import DEG

# The body's volumes, read from the outside module at build time: a failure to load it fails the build.
import exterior as _ext  # noqa: E402
from boards import CAV_X, CAV_Y, datum_to_world  # noqa: E402

IX = float(_ext.FASCIA_X_HALF)
FASCIA_Y = float(_ext.FASCIA_Y)
BAY_Z_TOP = float(_ext.BAY_Z_TOP)
BAY_Z_BOTTOM = float(_ext.BAY_Z_BOTTOM)
BAY_Y_BACK = float(_ext.BAY_Y_BACK)
GROUP_XY = tuple(_ext.GROUP_XY)[:2]
TOP_Z = float(_ext.TOP_Z)
TANK_Y0 = float(_ext.TANK_BOX[2])
TANK_Z0 = float(_ext.TANK_BOX[4])
TANK_Z1 = float(_ext.TANK_BOX[5])
BODY_Y_BACK = float(_ext.BODY_Y_BACK)
RAKE = math.tan(float(_ext.FASCIA_RAKE_DEG) * math.pi / 180)

# The volumes a part may occupy (metres), from the exterior's constants.
HEAD_Z0 = BAY_Z_TOP + 0.005          # floor of the head
HEAD_Z1 = TOP_Z - 0.012              # under the cup tray
Y_FRONT = FASCIA_Y + 0.006
TANK_FRONT = TANK_Y0 - 0.002         # just ahead of the tank's front wall
SLOT_Y0 = BAY_Y_BACK + 0.003         # behind the splash-back
BASE_Z0, BASE_Z1 = 0.008, BAY_Z_BOTTOM - 0.012
OVER_TANK = TANK_Z1 + 0.008          # above this the body runs back over the tank
HEAD_Y_REAR = BODY_Y_BACK - 0.012 if OVER_TANK < HEAD_Z0 else TANK_FRONT

PX, NX, PY, NY, PZ, NZ = (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)
_OUTSIDE = []
_PATHS = {}  # each tube's filleted centre line, as built, by name
_RADII = {}  # and its radius


def _front(z):
    """The foremost Y a part may reach at height z: the fascia leans back as it rises."""
    return Y_FRONT + max(0.0, z - BAY_Z_TOP) * RAKE


def _inside(p, slack=0.0):
    """True where a part may be: the head, the slot behind the splash-back, and over the tank.

    Below the head nothing may be forward of the splash-back: the cup bay is open and the
    drip tray fills the base under it.
    """
    x, y, z = p
    if abs(x) > IX - 0.001 + slack or z < BASE_Z0 - 0.003 or z > HEAD_Z1 + slack:
        return False
    rear = BODY_Y_BACK - 0.012 if (z > OVER_TANK or z < TANK_Z0 - 0.004) else TANK_FRONT
    if z >= HEAD_Z0 - 0.002:
        return _front(z) - slack <= y <= rear + slack
    return SLOT_Y0 - slack <= y <= rear + slack


def _turn(root, c, rows):
    """Turn a built part (and its children) about c; returns the map for points on it."""
    m = Matrix.Translation(Vector(c)) @ Matrix(rows).to_4x4() @ Matrix.Translation(-Vector(c))
    root.matrix_world = m @ root.matrix_world
    return lambda p: tuple(m @ Vector(p))


def _m(name, rgba, metallic=0.0, roughness=0.5, alpha=1.0):
    return common.mat(name, rgba, metallic, roughness, alpha)


def _adopt(obj, parent):
    if parent is not None:
        obj.parent = parent
        obj.matrix_parent_inverse = parent.matrix_basis.inverted()
    return obj


def _aim(origin, direction):
    q = Vector((0, 0, 1)).rotation_difference(Vector(direction).normalized())
    return Matrix.Translation(Vector(origin)) @ q.to_matrix().to_4x4()


def _lathe(name, prof, origin, direction, coll, material, parent=None, seg=40, smooth=True):
    """A profile of (radius, distance along the axis) spun about the axis from origin along direction."""
    verts, rings = [], []
    for r, t in prof:
        if r <= 1e-7:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, t))
        else:
            rings.append(list(range(len(verts), len(verts) + seg)))
            verts.extend((r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg), t)
                         for k in range(seg))
    faces = []
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for k in range(seg):
            k2 = (k + 1) % seg
            if len(a) == 1:
                faces.append((a[0], b[k], b[k2]))
            elif len(b) == 1:
                faces.append((a[k], b[0], a[k2]))
            else:
                faces.append((a[k], b[k], b[k2], a[k2]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
        split = obj.modifiers.new("split", "EDGE_SPLIT")
        split.split_angle = 38 * DEG
    mesh.materials.append(common.mat(material) if isinstance(material, str) else material)
    obj.matrix_world = _aim(origin, direction)
    return _adopt(obj, parent)


def _hex(name, across, length, origin, direction, coll, material="brass", parent=None):
    """A chamfered hexagon (a nut or a fitting's flats); across is the flat-to-flat size."""
    r = across / 2 / math.cos(math.pi / 6)
    c = length * 0.14
    return _lathe(name, [(0, 0), (r * 0.9, 0), (r, c), (r, length - c), (r * 0.9, length), (0, length)],
                  origin, direction, coll, material, parent, seg=6, smooth=False)


def _rbox(name, size, loc, coll, material, bevel, parent=None):
    return _adopt(common.box(name, size, loc, coll, material, bevel=bevel), parent)


def _add(p, d, k):
    return (p[0] + d[0] * k, p[1] + d[1] * k, p[2] + d[2] * k)


def _fillet(pts, radius=0.010, n=7):
    """Round every corner of a polyline; each rounded corner stays inside the corner's own triangle."""
    clean = []
    for p in pts:
        v = Vector(p)
        if not clean or (v - clean[-1]).length > 2e-4:
            clean.append(v)
    out = [clean[0]]
    for a, b, c in zip(clean, clean[1:], clean[2:]):
        d1, d2 = a - b, c - b
        l1, l2 = d1.length, d2.length
        ang = d1.angle(d2)
        if ang > math.pi - 0.05:
            out.append(b)
            continue
        t = min(radius / math.tan(ang / 2), 0.48 * l1, 0.48 * l2)
        p1, p2 = b + d1 / l1 * t, b + d2 / l2 * t
        for k in range(n + 1):
            u = k / n
            out.append((1 - u) ** 2 * p1 + 2 * u * (1 - u) * b + u * u * p2)
    out.append(clean[-1])
    return out


def _tube(name, pts, radius, coll, material, parent=None, bend=0.010, check=True):
    """A smooth swept tube through the waypoints, checked against the body's volumes."""
    path = _fillet(pts, bend)
    _PATHS[name] = [tuple(p) for p in path]
    _RADII[name] = radius
    if check:
        bad = [tuple(round(v, 3) for v in p) for p in path if not _inside(p)]
        if bad:
            _OUTSIDE.append((name, bad[0], len(bad)))
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    curve.use_fill_caps = True
    spline = curve.splines.new("POLY")
    spline.points.add(len(path) - 1)
    for sp, p in zip(spline.points, path):
        sp.co = (p[0], p[1], p[2], 1.0)
    spline.use_smooth = True
    obj = bpy.data.objects.new(name, curve)
    coll.objects.link(obj)
    obj.data.materials.append(common.mat(material) if isinstance(material, str) else material)
    return _adopt(obj, parent)


def _sensor_pair(tag, c, along, coll):
    """An in-line sensor pair: a small brass manifold the run passes through, carrying a sheathed
    temperature probe and a pressure transducer side by side, both standing up.

    Returns the two parts and the points their leads leave from.
    """
    steel = _m(f"sensor_pressure_{tag}_steel", (0.74, 0.75, 0.78, 1.0), 1.0, 0.25)   # its own: it glows
    black = _m("sensor_cable_gland", (0.03, 0.03, 0.035, 1.0), 0.0, 0.5)
    size = (0.028, 0.014, 0.014) if abs(along[0]) > 0.5 else (0.014, 0.028, 0.014)
    block = _rbox(f"sensor_manifold_{tag}", size, c, coll, "brass", 0.0018)
    tp, pp = _add(_add(c, along, 0.0072), PZ, 0.007), _add(_add(c, along, -0.0072), PZ, 0.007)
    _hex(f"sensor_pressure_{tag}_hex", 0.0125, 0.004, tp, PZ, coll, "steel_polished", block)
    trans = _lathe(f"sensor_pressure_{tag}", [(0, 0.004), (0.0066, 0.004), (0.0070, 0.0048), (0.0070, 0.0165),
                                              (0.0062, 0.0180), (0.0040, 0.0190), (0, 0.0190)], tp, PZ, coll,
                   steel, block, seg=32)
    _lathe(f"sensor_pressure_{tag}_gland", [(0, 0.0190), (0.0034, 0.0190), (0.0034, 0.0225), (0.0024, 0.0235),
                                            (0, 0.0235)], tp, PZ, coll, black, trans, seg=20)
    _hex(f"sensor_temperature_{tag}_hex", 0.0085, 0.0040, pp, PZ, coll, "brass", block)
    probe = _lathe(f"sensor_temperature_{tag}_outlet", [(0, 0.004), (0.0020, 0.004), (0.0020, 0.0130),
                                                        (0.0034, 0.0138), (0.0034, 0.0200), (0.0026, 0.0210),
                                                        (0, 0.0210)], pp, PZ, coll, "steel_polished", block, seg=20)
    return _add(pp, PZ, 0.0210), _add(tp, PZ, 0.0235)


def _sweep(coll, trim=0.014, gap=0.0005):
    """Where a tube or wire runs into something: a list of warnings, not a failure.

    Each run's centre line (less its last few millimetres, where it enters its own fittings) is
    tested against every other run's centre line with both radii, and against the bounding box
    of every solid part grown by the run's radius. Wires are not tested against other wires:
    they lie together in the looms.
    """
    import numpy as np

    def samples(name):
        pts = [Vector(p) for p in _PATHS[name]]
        out, run = [], 0.0
        total = sum((b - a).length for a, b in zip(pts, pts[1:]))
        for a, b in zip(pts, pts[1:]):
            seg = (b - a).length
            for k in range(max(1, int(seg / 0.002))):
                s = run + seg * k / max(1, int(seg / 0.002))
                if trim <= s <= total - trim:
                    out.append(tuple(a.lerp(b, k / max(1, int(seg / 0.002)))))
            run += seg
        return np.array(out) if out else np.zeros((0, 3))

    names = [n for n in _PATHS if "serpentine" not in n]
    pts = {n: samples(n) for n in names}
    wire = {n: n.startswith(("wiring", "earth")) for n in names}
    warnings = []
    for ai, a in enumerate(names):
        for b in names[ai + 1:]:
            if (wire[a] and wire[b]) or not len(pts[a]) or not len(pts[b]):
                continue
            d = np.sqrt(((pts[a][:, None, :] - pts[b][None, :, :]) ** 2).sum(-1)).min()
            need = _RADII[a] + _RADII[b] + gap
            if d < need:
                warnings.append(f"{a} and {b} come within {d * 1000:.1f} mm (need {need * 1000:.1f})")
    bpy.context.view_layer.update()
    for o in coll.all_objects:
        if o.type != "MESH" or o.name.endswith("_barb") or o.name.startswith("sensor_manifold"):
            continue
        up, skip = o.parent, False
        while up is not None:
            skip = skip or up.type == "CURVE"   # a run's own clips, nuts and sleeves
            up = up.parent
        if skip:
            continue
        cs = [o.matrix_world @ Vector(v) for v in o.bound_box]
        lo = np.array([min(c[k] for c in cs) for k in range(3)])
        hi = np.array([max(c[k] for c in cs) for k in range(3)])
        for n in names:
            if not len(pts[n]):
                continue
            r = _RADII[n] - 0.0003
            hit = ((pts[n] > lo - r) & (pts[n] < hi + r)).all(axis=1).sum()
            if hit:
                warnings.append(f"{n} passes through the box of {o.name} ({hit * 2} mm of it)")
    return warnings


def _gltf_path(name, step=0.006, most=60):
    """A tube's centre line for the viewer: points along the path its mesh was swept on, in glTF
    world coordinates (x, Blender z, minus Blender y), in the order the tube was laid."""
    pts = [Vector(p) for p in _PATHS[name]]
    seg = [(b - a).length for a, b in zip(pts, pts[1:])]
    total = sum(seg)
    n = max(2, min(most, int(total / step) + 1))
    out, k, run = [], 0, 0.0
    for j in range(n):
        s = total * j / (n - 1)
        while k < len(seg) - 1 and run + seg[k] < s:
            run += seg[k]
            k += 1
        t = 0.0 if seg[k] < 1e-9 else min(max((s - run) / seg[k], 0.0), 1.0)
        p = pts[k].lerp(pts[k + 1], t)
        out.append([round(p.x, 4), round(p.z, 4), round(-p.y, 4)])
    return out


def _union(name, p, d, coll, parent, bore=0.003):
    """A threaded brass port with its hexagon, standing on a part at p along d. Returns the tip."""
    _lathe(f"{name}_boss", [(0, 0), (bore + 0.0030, 0), (bore + 0.0030, 0.004), (bore + 0.0022, 0.0045),
                            (bore + 0.0022, 0.012), (bore + 0.0012, 0.013), (0, 0.013)],
           p, d, coll, "brass", parent, seg=28)
    _hex(f"{name}_hex", (bore + 0.0042) * 2, 0.005, _add(p, d, 0.003), d, coll, "brass", parent)
    return _add(p, d, 0.011)


def _barb(name, p, d, coll, parent, material="brass", r=0.0032):
    """A hose barb standing on a part at p along d. Returns the point the hose starts from."""
    prof = [(0, 0), (r + 0.0022, 0), (r + 0.0022, 0.003), (r + 0.0004, 0.0034)]
    for i in range(3):
        t = 0.004 + i * 0.0036
        prof += [(r + 0.0010, t), (r, t + 0.0034)]
    prof += [(r * 0.75, 0.0155), (0, 0.0155)]
    _lathe(f"{name}_barb", prof, p, d, coll, material, parent, seg=28)
    return _add(p, d, 0.004)


def _end(name, p, d, radius, coll, parent, kind):
    """What holds a tube's end: a hose clip, or a compression nut and sleeve."""
    if kind == "hose":
        r = radius + 0.0003
        _lathe(f"{name}_clip", [(r, 0), (r + 0.0009, 0.0003), (r + 0.0009, 0.0042), (r, 0.0045)],
               _add(p, d, 0.004), d, coll, "steel_polished", parent, seg=28)
        up = Vector((0, 0, 1)) if abs(d[2]) < 0.9 else Vector((1, 0, 0))
        q = Vector(_add(p, d, 0.00625)) + up * (r + 0.0018)
        _rbox(f"{name}_clip_screw", (0.0036, 0.0036, 0.0034), q, coll, "steel_polished", 0.0006, parent)
    else:
        _hex(f"{name}_nut", (radius + 0.0030) * 2, 0.007, p, d, coll, "brass", parent)
        _lathe(f"{name}_sleeve", [(radius + 0.0016, 0), (radius + 0.0016, 0.004), (radius + 0.0004, 0.006)],
               _add(p, d, 0.007), d, coll, "brass", parent, seg=24)


def _snake(cx, cy, z, sx, sy, passes):
    """A serpentine over a block's face: the cast-in water tube's bulge."""
    pts = []
    for i in range(passes):
        x = cx - sx / 2 + sx * i / (passes - 1)
        ys = (cy - sy / 2, cy + sy / 2) if i % 2 == 0 else (cy + sy / 2, cy - sy / 2)
        pts += [(x, ys[0], z), (x, ys[1], z)]
    return pts


def _thermostat(name, p, coll, parent, tab_dir=PX):
    """A round bimetal disc thermostat: metal cup, phenolic body, clamp strap, two spade tabs.

    Stands on p; the tabs point along tab_dir (an X direction). Returns the tabs' ends.
    """
    cup = _m("thermostat_cup", (0.8, 0.8, 0.82, 1.0), 1.0, 0.25)
    phen = _m("phenolic", (0.16, 0.09, 0.05, 1.0), 0.0, 0.45)
    t = _lathe(name, [(0, 0), (0.0082, 0), (0.0086, 0.0006), (0.0086, 0.0030), (0.0078, 0.0036),
                      (0.0078, 0.0040)], p, PZ, coll, cup, parent, seg=40)
    _lathe(f"{name}_body", [(0.0074, 0.0038), (0.0074, 0.0090), (0.0066, 0.0100), (0, 0.0100)],
           p, PZ, coll, phen, t, seg=40)
    _rbox(f"{name}_strap", (0.007, 0.032, 0.0009), _add(p, PZ, 0.0036), coll, "steel_polished", 0.0003, t)
    ends = []
    for i, s in enumerate((-1, 1)):
        e = _add(_add(p, PY, s * 0.0125), PZ, 0.0045)
        _lathe(f"{name}_strap_screw_{i}", [(0, 0), (0.0026, 0), (0.0026, 0.0010), (0.0016, 0.0018), (0, 0.0018)],
               e, PZ, coll, "steel_polished", t, seg=16)
        q = _add(_add(p, PY, s * 0.0036), PZ, 0.0104)
        _rbox(f"{name}_tab_{i}", (0.0085, 0.0048, 0.0006), _add(q, tab_dir, 0.0052), coll, "brass", 0.0002, t)
        _lathe(f"{name}_rivet_{i}", [(0, 0), (0.0014, 0), (0.0010, 0.0008), (0, 0.0009)], q, PZ, coll,
               "brass", t, seg=12)
        ends.append(_add(_add(q, PZ, 0.0003), tab_dir, 0.009))
    return ends


def _thermoblock(name, c, size, coll, steam, term_dir):
    """A cast aluminium thermoblock: two bolted halves with the water tube's serpentine standing proud.

    Returns the element terminals' ends, the thermostat tabs' ends and the NTC's lead point.
    """
    cx, cy, cz = c
    sx, sy, sz = size
    # each block has its own material, shared with nothing else, so the viewer can tint it with heat
    # (the coffee block a warm satin alloy, the steam block a cooler, darker one, to tell them apart)
    cast = _m(f"{name}_cast", (0.50, 0.56, 0.64, 1.0) if steam else (0.72, 0.64, 0.52, 1.0), 1.0, 0.38)
    gap = 0.0012
    hz = (sz - gap) / 2
    lower = _rbox(name, (sx, sy, hz), (cx, cy, cz - gap / 2 - hz / 2), coll, cast, 0.0045)
    _rbox(f"{name}_upper", (sx, sy, hz), (cx, cy, cz + gap / 2 + hz / 2), coll, cast, 0.0045, lower)
    _rbox(f"{name}_gasket", (sx - 0.004, sy - 0.004, gap + 0.001), c, coll,
          _m("gasket", (0.05, 0.05, 0.05, 1.0), 0.0, 0.8), 0.0, lower)
    # the cast-in tube's serpentine, half proud of the top and bottom faces
    for tag, z in (("top", cz + sz / 2 - 0.001), ("bottom", cz - sz / 2 + 0.001)):
        _tube(f"{name}_serpentine_{tag}", _snake(cx, cy, z, sx - 0.034, sy - 0.034, 5), 0.0058, coll,
              cast, lower, bend=0.007, check=False)
    # bolt bosses down the long edges, with hexagon bolts and washers
    n = 0
    for sxn in (-1, 0, 1):
        for syn in (-1, 1):
            bx, by = cx + sxn * (sx / 2 - 0.009), cy + syn * (sy / 2 - 0.0015)
            _lathe(f"{name}_boss_{n}", [(0, 0), (0.0056, 0), (0.0062, 0.0008), (0.0062, sz + 0.0022),
                                        (0.0056, sz + 0.003), (0, sz + 0.003)],
                   (bx, by, cz - sz / 2 - 0.0015), PZ, coll, cast, lower, seg=28)
            top = (bx, by, cz + sz / 2 + 0.0015)
            _lathe(f"{name}_washer_{n}", [(0, 0), (0.0046, 0), (0.0046, 0.0007), (0, 0.0007)], top, PZ, coll,
                   "steel_polished", lower, seg=20)
            _hex(f"{name}_bolt_{n}", 0.0062, 0.0034, _add(top, PZ, 0.0007), PZ, coll, "steel_polished", lower)
            n += 1
    # two mounting lugs on the end away from the element
    for i, s in enumerate((-1, 1)):
        _lathe(f"{name}_lug_{i}", [(0, 0), (0.0068, 0), (0.0074, 0.0008), (0.0074, 0.0052), (0.0068, 0.006),
                                   (0.0030, 0.006), (0.0030, 0.0045), (0, 0.0045)],
               (cx - term_dir[0] * (sx / 2 + 0.0035), cy + s * (sy / 2 - 0.010), cz - sz / 2), PZ, coll, cast,
               lower, seg=28)
    # heater element: two sheathed cold ends with ceramic seals and spade terminals
    cer = _m("ceramic", (0.93, 0.91, 0.85, 1.0), 0.0, 0.55)
    terms = []
    for i, dy in enumerate((-0.015, 0.015)):
        p = (cx + term_dir[0] * (sx / 2 - 0.001), cy + dy, cz - sz * 0.22)
        _lathe(f"{name}_element_boss_{i}", [(0, 0), (0.0072, 0), (0.0066, 0.0030), (0, 0.0030)], p, term_dir,
               coll, cast, lower, seg=28)
        _lathe(f"{name}_element_sheath_{i}", [(0, 0), (0.0041, 0), (0.0041, 0.009), (0.0036, 0.0095),
                                              (0, 0.0095)], p, term_dir, coll, "steel_polished", lower, seg=24)
        _lathe(f"{name}_element_seal_{i}", [(0.0034, 0.0095), (0.0034, 0.0125), (0.0026, 0.0135), (0, 0.0135)],
               p, term_dir, coll, cer, lower, seg=24)
        _lathe(f"{name}_element_pin_{i}", [(0.0012, 0.0135), (0.0012, 0.016), (0, 0.016)], p, term_dir, coll,
               "steel_polished", lower, seg=12)
        _rbox(f"{name}_element_tab_{i}", (0.0085, 0.0063, 0.0008), _add(p, term_dir, 0.0195), coll, "brass",
              0.0002, lower)
        terms.append(_add(p, term_dir, 0.024))
    # thermostat and NTC on the top face, on small cast pads
    tp = (cx + term_dir[0] * sx * 0.16, cy, cz + sz / 2 + 0.0058)
    _lathe(f"{name}_thermostat_pad", [(0, 0), (0.0105, 0), (0.0098, 0.0010), (0, 0.0010)],
           (tp[0], tp[1], tp[2] - 0.0010), PZ, coll, cast, lower, seg=32)
    tname = "thermostat_steam" if steam else "thermostat_coffee"
    tabs = _thermostat(tname, tp, coll, lower, term_dir)
    nname = "ntc_steam" if steam else "ntc_coffee"
    np_ = (cx - term_dir[0] * sx * 0.30, cy - sy * 0.18, cz + sz / 2 + 0.0058)
    ntc = _lathe(nname, [(0, 0), (0.0045, 0), (0.0050, 0.0006), (0.0050, 0.0034), (0.0030, 0.0040),
                         (0.0030, 0.0085), (0.0022, 0.0095), (0, 0.0095)], np_, PZ, coll, "brass", lower, seg=24)
    _hex(f"{nname}_hex", 0.0085, 0.0028, _add(np_, PZ, 0.0008), PZ, coll, "brass", ntc)
    _lathe(f"{nname}_boot", [(0.0026, 0.0090), (0.0026, 0.0130), (0.0016, 0.0145), (0, 0.0145)], np_, PZ,
           coll, "rubber_black", ntc, seg=16)
    return {"terms": terms, "tabs": tabs, "ntc": _add(np_, PZ, 0.0145)}


def _pump(name, c, coll, s=1.0):
    """A vibration pump lying along Y: plastic inlet to the rear (+Y), brass outlet to the front (-Y).

    The round wound coil sits in the window of a rectangular laminated yoke, and the pump hangs
    in two rubber bushes on a bracket. Returns the outlet and inlet tips and the terminal points.
    """
    cx, cy, cz = c
    plastic = _m("pump_plastic", (0.86, 0.84, 0.76, 1.0), 0.0, 0.45)
    lam = _m("lamination_steel", (0.30, 0.30, 0.32, 1.0), 1.0, 0.55)
    # the coil wrap tells the two pumps apart: amber on the coffee pump, blue on the steam pump
    tape = _m(f"{name}_coil_tape", (0.10, 0.38, 0.80, 1.0) if "steam" in name else (0.92, 0.62, 0.06, 1.0), 0.0, 0.42)
    bobbin = _m("coil_bobbin", (0.04, 0.04, 0.045, 1.0), 0.0, 0.4)
    o = (cx, cy, cz)

    def P(dx, dy, dz):
        return (cx + dx * s, cy + dy * s, cz + dz * s)

    def L(nm, prof, origin, d, material, seg=40, parent=None):
        return _lathe(nm, [(r * s, t * s) for r, t in prof], origin, d, coll, material, parent, seg)

    # the tube the piston runs in, inside the coil
    root = L(name, [(0, -0.020), (0.0098, -0.020), (0.0105, -0.019), (0.0105, 0.020), (0, 0.020)], o, PY, bobbin, 32)
    # wound coil: tape-wrapped winding between two black bobbin cheeks
    L(f"{name}_coil", [(0.0105, -0.0125), (0.0150, -0.0125), (0.0166, -0.0110), (0.0170, -0.0090),
                       (0.0170, 0.0090), (0.0166, 0.0110), (0.0150, 0.0125), (0.0105, 0.0125)], o, PY, tape, 48, root)
    for i, t in enumerate((-0.0142, 0.0126)):
        L(f"{name}_bobbin_cheek_{i}", [(0.0100, t), (0.0178, t), (0.0182, t + 0.0004), (0.0182, t + 0.0012),
                                       (0.0178, t + 0.0016), (0.0100, t + 0.0016)], o, PY, bobbin, 48, root)
    # laminated yoke: a rectangular frame lying flat, the coil in its window
    for i, sgn in enumerate((-1, 1)):
        _rbox(f"{name}_yoke_end_{i}", (0.050 * s, 0.0075 * s, 0.022 * s), P(0, sgn * 0.0188, 0), coll, lam,
              0.0006, root)
        _rbox(f"{name}_yoke_side_{i}", (0.0075 * s, 0.045 * s, 0.022 * s), P(sgn * 0.02125, 0, 0), coll, lam,
              0.0006, root)
    for i, (dx, dy) in enumerate(((-0.0213, -0.0188), (0.0213, -0.0188), (-0.0213, 0.0188), (0.0213, 0.0188))):
        L(f"{name}_yoke_rivet_{i}", [(0, 0.011), (0.0022, 0.011), (0.0020, 0.0118), (0, 0.012)], P(dx, dy, 0), PZ,
          "steel_polished", 12, root)
    # brass outlet: body, hexagon, threaded nose
    L(f"{name}_outlet", [(0, 0.0200), (0.0092, 0.0200), (0.0092, 0.0300), (0.0080, 0.0312), (0.0080, 0.0345),
                         (0.0062, 0.0352), (0.0062, 0.0440), (0.0050, 0.0450), (0, 0.0450)], o, NY, "brass", 36, root)
    _hex(f"{name}_outlet_hex", 0.019 * s, 0.006 * s, P(0, -0.0345, 0), NY, coll, "brass", root)
    # plastic inlet: body with a moulded shoulder, then the barb
    L(f"{name}_inlet", [(0, 0.0200), (0.0118, 0.0200), (0.0122, 0.0206), (0.0122, 0.0330), (0.0105, 0.0350),
                        (0.0070, 0.0362), (0.0062, 0.0400), (0, 0.0400)], o, PY, plastic, 36, root)
    inlet = _barb(f"{name}_inlet", P(0, 0.0400, 0), PY, coll, root, plastic, 0.0034)
    # terminal block on the rear bobbin cheek, two spade tabs lying back over the yoke
    _rbox(f"{name}_terminal_block", (0.016 * s, 0.006 * s, 0.005 * s), P(0, 0.0134, 0.0178), coll, bobbin, 0.0008,
          root)
    terms = []
    for i, dx in enumerate((-0.0045, 0.0045)):
        _rbox(f"{name}_terminal_{i}", (0.0048, 0.0085, 0.0007), P(dx, 0.0134 + 0.0065, 0.0192), coll, "brass",
              0.0002, root)
        terms.append(P(dx, 0.0134 + 0.0110, 0.0192))
    # rubber bushes at both ends, in the bracket's saddles
    for i, (t, r) in enumerate(((-0.0262, 0.0092), (0.0268, 0.0122))):
        L(f"{name}_bush_{i}", [(r, -0.0040), (r + 0.0050, -0.0040), (r + 0.0058, -0.0032), (r + 0.0058, -0.0012),
                               (r + 0.0034, -0.0010), (r + 0.0034, 0.0010), (r + 0.0058, 0.0012),
                               (r + 0.0058, 0.0032), (r + 0.0050, 0.0040), (r, 0.0040)],
          P(0, t, 0), PY, "rubber_black", 36, root)
        _rbox(f"{name}_saddle_{i}", (0.040 * s, 0.0016, 0.023 * s), P(0, t, -0.0125), coll, "steel_brushed", 0.0003,
              root)
    _rbox(f"{name}_bracket", (0.044 * s, 0.070 * s, 0.0016), P(0, 0, -0.0240), coll, "steel_brushed", 0.0004, root)
    return root, {"out": P(0, -0.0450, 0), "in": inlet, "terms": terms, "yoke_top": P(0, -0.0188, 0.011)}


def _valve(name, c, coll, ports):
    """A solenoid valve: brass body, plunger tube, rectangular moulded coil with spade terminals.

    ports maps a port's key to its direction; returns each port's tip, and the terminals' ends.
    """
    cx, cy, cz = c
    coil_m = _m("valve_coil", (0.035, 0.05, 0.11, 1.0), 0.0, 0.35)
    body = _rbox(name, (0.022, 0.022, 0.020), c, coll, "brass", 0.0022)
    _lathe(f"{name}_neck", [(0, 0.010), (0.0085, 0.010), (0.0085, 0.0125), (0.0070, 0.0135), (0, 0.0135)], c, PZ,
           coll, "brass", body, seg=32)
    _hex(f"{name}_neck_hex", 0.015, 0.004, _add(c, PZ, 0.0135), PZ, coll, "brass", body)
    _lathe(f"{name}_plunger_tube", [(0, 0.0175), (0.0046, 0.0175), (0.0046, 0.0505), (0.0040, 0.0515),
                                    (0, 0.0515)], c, PZ, coll, "steel_polished", body, seg=28)
    _rbox(f"{name}_coil", (0.024, 0.030, 0.028), (cx, cy, cz + 0.0325), coll, coil_m, 0.0030, body)
    _lathe(f"{name}_coil_clip", [(0.0046, 0.0468), (0.0072, 0.0468), (0.0072, 0.0478), (0.0046, 0.0478)], c, PZ,
           coll, "steel_polished", body, seg=24)
    _rbox(f"{name}_terminal_block", (0.014, 0.005, 0.012), (cx, cy + 0.0170, cz + 0.0325), coll, coil_m, 0.0012, body)
    terms = []
    for i, dx in enumerate((-0.0038, 0.0038)):
        _rbox(f"{name}_terminal_{i}", (0.0008, 0.0085, 0.0063), (cx + dx, cy + 0.0235, cz + 0.0325), coll, "brass",
              0.0002, body)
        terms.append((cx + dx, cy + 0.0285, cz + 0.0325))
    tips = {}
    for key, d in ports.items():
        tips[key] = _union(f"{name}_port_{key}", _add(c, d, 0.0105), d, coll, body)
    return tips, terms


# Manifest nodes: every part named in LABELS is "internal". Beyond that each tube_* run also carries
# "flow" entries (with the rate input and the centre-line path), thermoblock_coffee and
# thermoblock_steam carry "heat", pump_coffee and pump_steam (each one parent with its parts as
# children) carry "vibrate", steam_valve_manual and the two pressure transducers (sensor_pressure_brew,
# sensor_pressure_steam) carry "pressure", and empties named readout_* carry "readout"; see build().
# What the viewer shows on hover: plain words a builder would recognise.
LABELS = {
    "thermoblock_coffee": "Coffee thermoblock (heats the brew water and the hot water)",
    "thermostat_coffee": "Coffee thermoblock safety thermostat (cuts the heater at 110 C)",
    "ntc_coffee": "Coffee block casing temperature sensor (clamped on the outside of the block)",
    "sensor_pressure_brew": "Brew pressure transducer (in the brew line, at the group)",
    "sensor_temperature_brew_outlet": "Brew water temperature probe (in the brew line, at the group)",
    "sensor_pressure_steam": "Steam pressure transducer (in the steam line, ahead of the steam valve)",
    "sensor_temperature_steam_outlet": "Steam temperature probe (in the steam line, ahead of the steam valve)",
    "relief_adapter_brass": "Brass relief fitting on the coffee thermoblock",
    "thermoblock_steam": "Steam thermoblock (flashes water to steam for the wand)",
    "thermostat_steam": "Steam thermoblock safety thermostat (cuts the heater at 200 C)",
    "ntc_steam": "Steam block casing temperature sensor (clamped on the outside of the block)",
    "pump_coffee": "Coffee pump (vibration pump that pushes water through the coffee)",
    "pump_steam": "Steam pump (small vibration pump that feeds the steam thermoblock)",
    "thermostat_pump": "Coffee pump overheat thermostat (110 C)",
    "pulsation_damper": "Pulsation damper (smooths the coffee pump's pulses)",
    "over_pressure_valve": "Steam pump over-pressure valve (spills to the drip tray at about 4 to 5 bar)",
    "flow_meter": "Flow meter (counts the water drawn by the coffee pump)",
    "tank_tee": "Tee from the tank outlet to the two pumps",
    "valve_three_way": "Three-way solenoid valve (sends hot water to the group head or the hot water spout)",
    "valve_two_way": "Two-way solenoid valve (releases group pressure to the drip tray)",
    "steam_valve_manual": "Steam valve (opened by the steam dial)",
    "tube_tank_to_tee": "Water hose from the tank outlet",
    "tube_tee_to_flow_meter": "Water hose, tank tee to the flow meter",
    "tube_flow_meter_to_pump_coffee": "Water hose, flow meter to the coffee pump",
    "tube_tee_to_pump_steam": "Water hose, tank tee to the steam pump",
    "tube_pump_coffee_to_thermoblock": "Pressure tube, coffee pump up to the coffee thermoblock",
    "tube_thermoblock_to_valve_three_way": "Hot water tube, coffee thermoblock to the three-way valve",
    "tube_valve_three_way_to_group": "Brew water tube, three-way valve to the group head",
    "tube_valve_three_way_to_hot_water": "Hot water tube, three-way valve to the hot water spout",
    "tube_thermoblock_to_valve_two_way": "Tube from the coffee thermoblock to the two-way valve",
    "tube_valve_two_way_to_drain": "Drain hose, two-way valve to the drip tray",
    "tube_pump_steam_to_thermoblock": "Pressure tube, steam pump up to the steam thermoblock",
    "tube_over_pressure_to_drain": "Drain hose, over-pressure valve to the drip tray",
    "tube_thermoblock_steam_to_valve": "Steam tube, steam thermoblock to the steam valve",
    "tube_steam_valve_to_wand": "Steam tube, steam valve to the steam wand",
    "wiring_mains_bundle": "Mains wiring loom (heaters, pumps and valves to the controller board's left edge)",
    "wiring_low_voltage_bundle": "Low-voltage wiring loom (sensors, gauges and buttons to the controller board's right edge)",
    "earth_stud": "Chassis earth stud",
    "earth_wire": "Earth wire (green and yellow)",
}


def build(collection):
    coll = collection
    man = []
    _OUTSIDE.clear()

    def add(name, label):
        man.append({"name": name, "kind": "internal", "label": LABELS.get(name, label)})

    gx, gy = GROUP_XY
    # the fittings panel.py hangs the wand (left) and the spout (right) from
    import panel
    outlets = panel.outlet_positions()
    wand, spout = outlets["wand"][:2], outlets["spout"][:2]
    enc_r = datum_to_world(CAV_X, 0)[0] + 0.002
    enc_floor_y = datum_to_world(0, 0)[1]
    slot_y = (SLOT_Y0 + TANK_FRONT) / 2     # the middle of the slot behind the splash-back
    low = HEAD_Z0 + 0.013                   # the level the head's pipework and valve bodies sit at
    block_z = HEAD_Z0 + 0.022               # thermoblock centres: the blocks lie on the head's floor

    # --- thermoblocks, in the head (positions estimated) ---------------------------
    # the coffee block sits just behind the group head, which its front outlet feeds through
    # the three-way valve standing in front of it
    bsize = (0.105, 0.085, 0.032)
    brew_c = (gx, gy + 0.0815 + bsize[1] / 2, block_z)  # set back, so its link to the valve is long enough to watch
    bx, by, bz = brew_c
    brew = _thermoblock("thermoblock_coffee", brew_c, bsize, coll, steam=False, term_dir=NX)
    add("thermoblock_coffee", "Coffee thermoblock (espresso and hot water), 1004 W at 230 V")
    add("thermostat_coffee", "Coffee thermoblock thermostat, 110 C, in series with the element")
    add("ntc_coffee", "Coffee thermoblock temperature sensor (NTC)")
    block = bpy.data.objects["thermoblock_coffee"]
    rp = (bx + 0.030, by + 0.022, bz + bsize[2] / 2)
    relief = _lathe("relief_adapter_brass", [(0, 0), (0.0062, 0), (0.0062, 0.004), (0.0050, 0.0048),
                                             (0.0050, 0.012), (0.0036, 0.0135), (0.0036, 0.0165), (0, 0.0165)],
                    rp, PZ, coll, "brass", seg=28)
    _hex("relief_adapter_brass_hex", 0.013, 0.005, _add(rp, PZ, 0.0045), PZ, coll, "brass", relief)
    add("relief_adapter_brass", "Brass relief adapter on the coffee thermoblock (setting and function not established)")
    v3_x = gx + 0.045
    brew_in = _union("thermoblock_coffee_inlet", (bx + bsize[0] / 2, by + 0.010, bz + 0.008), PX, coll, block)
    brew_out = _union("thermoblock_coffee_outlet", (v3_x, by - bsize[1] / 2, low), NY, coll, block)
    brew_out2 = _union("thermoblock_coffee_outlet_2", (bx + bsize[0] / 2, by - 0.025, low), PX, coll, block)
    v3_y = gy + 0.015                        # the valve stands clear ahead of the block: a link long enough to watch

    # the steam block is up and back from the board: behind the coffee block, over the
    # enclosure, and further back over the tank where the body runs over it
    ssize = (0.095, 0.078, 0.032)
    s_rear = HEAD_Y_REAR - 0.004             # at the back of the head, stepped behind the coffee block
    steam_c = (-0.030, s_rear - ssize[1] / 2, block_z)
    sx_, sy_, sz_ = steam_c
    steam = _thermoblock("thermoblock_steam", steam_c, ssize, coll, steam=True, term_dir=PX)
    add("thermoblock_steam", "Steam thermoblock (flash generator), 1126 W at 230 V")
    add("thermostat_steam", "Steam thermoblock thermostat, 200 C, in series with the element")
    add("ntc_steam", "Steam thermoblock temperature sensor (NTC)")
    sblock = bpy.data.objects["thermoblock_steam"]
    steam_in = _union("thermoblock_steam_inlet", (sx_ - ssize[0] / 2, sy_ + 0.020, sz_ - 0.008), NX, coll, sblock)
    steam_out = _union("thermoblock_steam_outlet", (sx_ - 0.032, sy_ - ssize[1] / 2, sz_ + 0.008), NY, coll, sblock)

    # --- pumps: standing in the slot either side of the enclosure, inlets down (estimated) -----
    px = IX - 0.0235
    cp_c = (px, slot_y, 0.078)
    cp_root, cp = _pump("pump_coffee", cp_c, coll, 0.92)
    _lathe("thermostat_pump_pad", [(0, 0), (0.009, 0), (0.009, 0.0006), (0, 0.0006)], cp["yoke_top"], PZ, coll,
           "steel_brushed", cp_root, seg=24)
    ptabs = _thermostat("thermostat_pump", _add(cp["yoke_top"], PZ, 0.0006), coll, cp_root, NX)
    # outlet up, bracket to the cheek: pump X -> +Y, pump Y -> -Z, pump Z -> -X
    f = _turn(cp_root, cp_c, ((0, 0, -1), (1, 0, 0), (0, -1, 0)))
    cp = {k: ([f(q) for q in v] if isinstance(v, list) else f(v)) for k, v in cp.items()}
    ptabs = [f(q) for q in ptabs]
    add("pump_coffee", "")
    add("thermostat_pump", "")
    sp_c = (-px, slot_y, 0.112)              # raised to clear the heater wall board on the slot floor under it
    sp_root, sp = _pump("pump_steam", sp_c, coll, 0.86)
    f = _turn(sp_root, sp_c, ((0, 0, 1), (-1, 0, 0), (0, -1, 0)))
    sp = {k: ([f(q) for q in v] if isinstance(v, list) else f(v)) for k, v in sp.items()}
    add("pump_steam", "")

    # pulsation damper: an in-line bulb standing on the coffee pump's outlet
    dm = _m("damper_plastic", (0.08, 0.08, 0.09, 1.0), 0.0, 0.35)
    d0 = _add(cp["out"], PZ, 0.001)
    _hex("pulsation_damper_nut", 0.013, 0.005, d0, PZ, coll, "brass", None)
    damper = _lathe("pulsation_damper", [(0, 0.005), (0.0050, 0.005), (0.0050, 0.008), (0.0100, 0.011),
                                         (0.0115, 0.014), (0.0115, 0.026), (0.0100, 0.030), (0.0050, 0.033),
                                         (0.0050, 0.035), (0, 0.035)], d0, PZ, coll, dm, seg=40)
    _adopt(bpy.data.objects["pulsation_damper_nut"], damper)
    cp_out = _union("pulsation_damper_outlet", _add(d0, PZ, 0.035), PZ, coll, damper)
    add("pulsation_damper", "")

    # over-pressure valve standing on the steam pump's outlet: body, spring cap, spigot to the tray
    ot = _add(sp["out"], PZ, 0.002)
    opv = _lathe("over_pressure_valve", [(0, 0), (0.0068, 0), (0.0068, 0.018), (0, 0.018)], ot, PZ, coll, "brass",
                 seg=32)
    _hex("over_pressure_valve_hex", 0.0145, 0.005, _add(ot, PZ, 0.001), PZ, coll, "brass", opv)
    opv_mid = _add(ot, PZ, 0.011)
    _lathe("over_pressure_valve_cap", [(0, 0.005), (0.0058, 0.005), (0.0058, 0.015), (0.0048, 0.0165), (0, 0.0165)],
           opv_mid, NX, coll, "brass", opv, seg=28)
    _hex("over_pressure_valve_cap_hex", 0.0105, 0.004, _add(opv_mid, NX, 0.0100), NX, coll, "brass", opv)
    opv_out = _union("over_pressure_valve_outlet", _add(ot, PZ, 0.018), PZ, coll, opv)
    opv_relief = _barb("over_pressure_valve_relief", _add(opv_mid, NY, 0.006), NY, coll, opv)
    add("over_pressure_valve", "")

    # the tank's one outlet (the round seal low on its machine-facing wall), a tee to the two
    # pumps, and the flow meter in the coffee pump's branch
    try:
        from boards import REED_WORLD
        ox = REED_WORLD[0] - 0.040          # where exterior.py puts the tank's outlet seal
    except Exception:
        ox = 0.015
    oz = TANK_Z0 + 0.018
    plastic = _m("pump_plastic", (0.86, 0.84, 0.76, 1.0), 0.0, 0.45)
    tee_y = TANK_FRONT - 0.060               # the tee stands well forward, so the tank hose is long enough to watch
    tee_c = (ox - 0.012, tee_y, oz)
    tee = _lathe("tank_tee", [(0, -0.008), (0.0058, -0.008), (0.0058, 0.008), (0, 0.008)], tee_c, PX, coll, plastic,
                 seg=28)
    _lathe("tank_tee_stem", [(0, 0), (0.0058, 0), (0.0058, 0.008), (0, 0.008)], tee_c, PY, coll, plastic, tee, seg=28)
    tee_in = _barb("tank_tee_in", _add(tee_c, PY, 0.008), PY, coll, tee, plastic, 0.0034)
    tee_r = _barb("tank_tee_right", _add(tee_c, PX, 0.008), PX, coll, tee, plastic, 0.0034)
    tee_l = _barb("tank_tee_left", _add(tee_c, NX, 0.008), NX, coll, tee, plastic, 0.0034)
    add("tank_tee", "")
    fm_c = (px - 0.0265, tee_c[1], oz)
    fmm = _m("flow_meter_body", (0.10, 0.10, 0.11, 1.0), 0.0, 0.35)
    fm = _lathe("flow_meter", [(0, -0.0065), (0.0118, -0.0065), (0.0126, -0.0055), (0.0126, 0.0055),
                               (0.0118, 0.0065), (0, 0.0065)], fm_c, PY, coll, fmm, seg=40)
    _rbox("flow_meter_sensor", (0.010, 0.0050, 0.007), _add(fm_c, NY, 0.0085), coll, "plastic_grey", 0.001, fm)
    fm_in = _barb("flow_meter_in", _add(fm_c, NX, 0.0105), NX, coll, fm, fmm)
    fm_out = _barb("flow_meter_out", _add(fm_c, PX, 0.0105), PX, coll, fm, fmm)
    add("flow_meter", "")

    # --- solenoid valves, in the head ------------------------------------------------
    v3_c = (v3_x, v3_y, low)
    v3, v3_t = _valve("valve_three_way", v3_c, coll, {"in": PY, "group": NY, "hot": PX})
    add("valve_three_way", "")
    v2_c = (brew_out2[0] + 0.0305, brew_out2[1], low)   # beside the coffee block, on its right
    v2, v2_t = _valve("valve_two_way", v2_c, coll, {"in": NX, "drain": NY})
    add("valve_two_way", "")

    # manual steam valve behind the steam dial on the head's left side
    sv_c = (wand[0], FASCIA_Y + 0.040, steam_out[2] + 0.012)
    # its body has its own material, so the viewer can make it glow with the steam pressure
    sv = _rbox("steam_valve_manual", (0.020, 0.022, 0.020), sv_c, coll,
               _m("steam_valve_brass", (0.78, 0.57, 0.22, 1.0), 1.0, 0.35), 0.0025)
    _lathe("steam_valve_manual_bonnet", [(0, 0.010), (0.0072, 0.010), (0.0072, 0.0150), (0.0036, 0.0160),
                                         (0.0036, 0.0205), (0, 0.0205)], sv_c, NX, coll, "brass", sv, seg=28)
    _hex("steam_valve_manual_gland", 0.0125, 0.0045, _add(sv_c, NX, 0.0105), NX, coll, "brass", sv)
    sv_in = _union("steam_valve_manual_in", _add(sv_c, PY, 0.011), PY, coll, sv)
    sv_out = _union("steam_valve_manual_out", _add(sv_c, NZ, 0.010), NZ, coll, sv)
    add("steam_valve_manual", "")

    # --- tubing: every run leaves its fittings along their axes --------------------------
    sil = "silicone_tube"
    ptfe = _m("ptfe_tube", (0.93, 0.93, 0.9, 1.0), 0.0, 0.35, 0.9)
    group_top = (gx, gy, HEAD_Z0 + 0.001)
    zs = BASE_Z0 + 0.008                     # the suction hoses' low level, under the pumps
    zw = BAY_Z_BOTTOM - 0.011                # the steam suction hose's level, over the heater wall board
    dy = SLOT_Y0 + 0.007                     # the drain hoses' line, against the splash-back
    yf = gy - 0.037                          # the brew line's run across behind the fascia, where its sensors sit
    runs = [
        ("tube_tank_to_tee", sil, 0.0046, "hose",
         [(ox, TANK_FRONT, oz), (ox, tee_y + 0.044, oz), (tee_c[0], tee_y + 0.030, oz), tee_in]),
        ("tube_tee_to_flow_meter", sil, 0.0046, "hose", [tee_r, fm_in]),
        ("tube_flow_meter_to_pump_coffee", sil, 0.0046, "hose",
         [fm_out, (px, tee_c[1], oz), (px, tee_c[1], zs), (px, slot_y, zs), cp["in"]]),
        ("tube_tee_to_pump_steam", sil, 0.0046, "hose",
         # up and over the heater wall board's case, then along to the pump's inlet
         [tee_l, (tee_c[0] - 0.028, tee_c[1], oz), (tee_c[0] - 0.028, tee_c[1], zw), (-px, tee_c[1], zw),
          (-px, slot_y, zw),
          sp["in"]]),
        ("tube_pump_coffee_to_thermoblock", ptfe, 0.003, "pipe",
         [cp_out, (px, slot_y, brew_in[2]), (px, brew_in[1], brew_in[2]), brew_in]),
        ("tube_thermoblock_to_valve_three_way", ptfe, 0.003, "pipe", [brew_out, v3["in"]]),
        ("tube_valve_three_way_to_group", ptfe, 0.003, "pipe",
         [v3["group"], (v3_x, yf, low), (gx, yf, low), (gx, gy, low), group_top]),
        ("tube_valve_three_way_to_hot_water", ptfe, 0.003, "pipe",
         [v3["hot"], (spout[0], v3_y, low), (spout[0], spout[1], low), (spout[0], spout[1], HEAD_Z0 + 0.001)]),
        ("tube_thermoblock_to_valve_two_way", ptfe, 0.003, "pipe", [brew_out2, v2["in"]]),
        ("tube_valve_two_way_to_drain", sil, 0.004, "hose",
         [v2["drain"], (v2_c[0], v2_c[1] - 0.036, low), (px + 0.014, v2_c[1] - 0.036, low),
          (px + 0.014, dy, low - 0.012), (px + 0.014, dy, BAY_Z_BOTTOM + 0.010),
          (px - 0.016, dy, BAY_Z_BOTTOM - 0.004)]),
        ("tube_pump_steam_to_thermoblock", ptfe, 0.003, "pipe",
         [opv_out, (-px, slot_y, steam_in[2]), (-px, steam_in[1], steam_in[2]), steam_in]),
        ("tube_over_pressure_to_drain", sil, 0.004, "hose",
         [opv_relief, (-px, dy, opv_relief[2]), (-px, dy, BAY_Z_BOTTOM + 0.010),
          (-px + 0.020, dy, BAY_Z_BOTTOM - 0.004)]),
        ("tube_thermoblock_steam_to_valve", ptfe, 0.003, "pipe",
         [steam_out, (steam_out[0], steam_out[1] - 0.016, steam_out[2]),
          (sv_in[0], steam_out[1] - 0.016, steam_out[2]), (sv_in[0], sv_in[1] + 0.046, steam_out[2]),
          (sv_in[0], sv_in[1] + 0.020, sv_in[2]), sv_in]),
        ("tube_steam_valve_to_wand", ptfe, 0.003, "pipe",
         [sv_out, (sv_out[0], sv_out[1], HEAD_Z0 + 0.007), (wand[0], wand[1], HEAD_Z0 + 0.007),
          (wand[0], wand[1], HEAD_Z0 + 0.001)]),
    ]
    # one clean look for every hydraulic run: the same pale silicone, the same generous bore
    hyd = _m("hydraulic_silicone", (0.92, 0.92, 0.88, 1.0), 0.0, 0.32, 0.88)
    for name, material, radius, kind, pts in runs:
        material, radius = hyd, 0.0048
        t = _tube(name, pts, radius, coll, material)
        a, b = Vector(pts[0]), Vector(pts[-1])
        _end(f"{name}_a", pts[0], tuple((Vector(pts[1]) - a).normalized()), radius, coll, t, kind)
        _end(f"{name}_b", pts[-1], tuple((Vector(pts[-2]) - b).normalized()), radius, coll, t, kind)
        add(name, "")

    # --- the added in-line sensing: a temperature probe and a pressure transducer on each path ----
    # (record: the brew-path and steam-path pressure rows and the in-stream probe row of the
    # controller I/O enumeration; the steam tap is between the steam block and the steam valve)
    brew_probe, brew_trans = _sensor_pair("brew", ((v3_x + gx) / 2, yf, low), PX, coll)
    steam_mid = (sv_in[0], (steam_out[1] - 0.016 + sv_in[1] + 0.046) / 2, steam_out[2])
    steam_probe, steam_trans = _sensor_pair("steam", steam_mid, PY, coll)
    for n in ("sensor_pressure_brew", "sensor_temperature_brew_outlet", "sensor_pressure_steam",
              "sensor_temperature_steam_outlet"):
        add(n, "")

    # --- operation mirrored from published state (kinds in common.py) ----------------------
    # Which run carries what, and when. From the record: the three-way valve is never closed; left
    # de-energised it joins the coffee block to the group, energised (terminal HOTVALVE) it diverts
    # to the hot water outlet; the two-way valve connects the block's second outlet to the drain.
    # "unless" names inputs that must be off; a viewer that ignores it treats the run as carrying
    # whenever "when" holds. The tank hose feeds both pumps, so it carries two entries. The
    # over-pressure drain has no entry: no published input says when that valve lifts.
    pc, ps = "actuator.pump_coffee", "actuator.pump_steam"
    v3on, v2on, knob = "actuator.valve_three_way", "actuator.valve_two_way", "switch.steam"
    fc, sr = ("flow.coffee", 4.0), ("flow.steam", 2.0)  # what sets each run's pulse: (input, its value at full rate)
    flows = [
        ("tube_tank_to_tee", [pc], None, "water", fc),
        ("tube_tank_to_tee", [ps], None, "water", sr),
        ("tube_tee_to_flow_meter", [pc], None, "water", fc),
        ("tube_flow_meter_to_pump_coffee", [pc], None, "water", fc),
        ("tube_pump_coffee_to_thermoblock", [pc], None, "water", fc),
        ("tube_thermoblock_to_valve_three_way", [pc], None, "water", fc),
        ("tube_valve_three_way_to_group", [pc], [v3on], "water", fc),
        ("tube_valve_three_way_to_hot_water", [pc, v3on], None, "water", fc),
        ("tube_thermoblock_to_valve_two_way", [v2on], None, "water", None),
        ("tube_valve_two_way_to_drain", [v2on], None, "water", None),
        ("tube_tee_to_pump_steam", [ps], None, "water", sr),
        ("tube_pump_steam_to_thermoblock", [ps], None, "water", sr),
        ("tube_thermoblock_steam_to_valve", [ps, knob], None, "steam", sr),
        ("tube_steam_valve_to_wand", [ps, knob], None, "steam", sr),
    ]
    bpy.context.view_layer.update()
    for name, when, unless, fluid, rate in flows:
        entry = {"name": name, "kind": "flow", "when": when, "fluid": fluid}
        if unless:
            entry["unless"] = unless
        if rate:
            entry["rate"], entry["rate_max"] = rate
        # every run above is laid from its source to where it delivers, so the path's order is the flow's
        entry["path"] = _gltf_path(name)
        tube = bpy.data.objects[name]
        ends = tube.data.splines[0].points
        for q, end_pt in ((entry["path"][0], ends[0]), (entry["path"][-1], ends[-1])):
            at = tube.matrix_world @ Vector(end_pt.co[:3])
            if (Vector((q[0], -q[2], q[1])) - at).length > 0.003:
                raise RuntimeError(f"the flow path of {name} does not end on its tube: {q} against {tuple(at)}")
        man.append(entry)
    man.append({"name": "thermoblock_coffee", "kind": "heat", "input": "temperature.coffee", "min_c": 20,
                "max_c": 110})
    man.append({"name": "thermoblock_steam", "kind": "heat", "input": "temperature.steam", "min_c": 20,
                "max_c": 150})
    man.append({"name": "pump_coffee", "kind": "vibrate", "when": [pc], "amplitude_m": 0.0004})
    man.append({"name": "pump_steam", "kind": "vibrate", "when": [ps], "amplitude_m": 0.0004})
    man.append({"name": "steam_valve_manual", "kind": "pressure", "input": "pressure.steam", "max_bar": 4})
    man.append({"name": "sensor_pressure_brew", "kind": "pressure", "input": "pressure.brew", "max_bar": 12})
    man.append({"name": "sensor_pressure_steam", "kind": "pressure", "input": "pressure.steam", "max_bar": 4})
    # readout anchors: empties standing just clear of each part, where the view may show its values
    for name, at, inputs, label in (
            ("readout_coffee_block", (bx, by, bz + bsize[2] / 2 + 0.030),
             ["temperature.coffee", "actuator.heater_coffee"], "Coffee block casing"),
            ("readout_steam_block", (sx_, sy_, sz_ + ssize[2] / 2 + 0.030),
             ["temperature.steam", "actuator.heater_steam"], "Steam block casing"),
            ("readout_steam_outlet", (steam_mid[0] - 0.012, steam_mid[1], steam_mid[2] + 0.050),
             ["pressure.steam", "temperature.steam_outlet", "flow.steam"], "Steam outlet"),
            ("readout_pump_coffee", (cp_c[0] + 0.030, cp_c[1] - 0.030, cp_c[2] + 0.020), [pc], "Coffee pump"),
            ("readout_pump_steam", (sp_c[0] - 0.030, sp_c[1] - 0.030, sp_c[2] + 0.020), [ps], "Steam pump")):
        common.empty(name, at, coll)
        man.append({"name": name, "kind": "readout", "inputs": inputs, "label": label})

    # --- wiring: two looms, each wire breaking out beside its own device -----------------
    # Mains loom: tied along the left edge of the enclosure, splitting to the nine tabs (tab
    # heights from the record). In the head it runs front to back along the left of the
    # blocks and every wire leaves it square, at its own Y, so no two wires cross.
    loom = _m("wire_loom", (0.05, 0.05, 0.06, 1.0), 0.0, 0.7)
    colours = ("wire_red", "wire_blue", "wire_black")
    tabs = (13.6, 22.3, 30.6, 52.9, 66.2, 79.1, 91.4, 101.2, 111.4)
    t0 = datum_to_world(-9.0, 6.0, 16.0)
    tx, ty = t0[0], t0[1]
    wz = HEAD_Z1 - 0.008                      # the mains wires' level over the blocks
    lz = HEAD_Z1 - 0.003                      # the low-voltage leads' level, above them
    turn_z = HEAD_Z0 - 0.012                  # where the looms cross under the head's floor
    mx2 = sx_ - ssize[0] / 2 - 0.0105         # between the steam block and the steam riser
    outs = []                                 # (path from the loom, colour index)

    def breakout(term, ax=0.0, yk=None):
        yk = term[1] if yk is None else yk
        outs.append([(mx2, yk, wz), (term[0] + ax, yk, wz), (term[0] + ax, yk, term[2]), term])

    for term in brew["terms"] + brew["tabs"]:       # coffee element and its thermostat
        breakout(term, -0.005)
    for term in steam["terms"] + steam["tabs"]:     # steam element and its thermostat
        breakout(term, 0.006)
    for vt in (v3_t, v2_t):                         # the two valve coils
        for i, term in enumerate(vt):
            breakout(term, 0.0, term[1] + 0.005 + 0.003 * i)
    ys = [o[0][1] for o in outs]
    mains = _tube("wiring_mains_bundle", [t0, (tx, ty, turn_z), (mx2, ty, turn_z), (mx2, ty, wz),
                                          (mx2, min(ys) - 0.004, wz)], 0.0055, coll, loom, bend=0.012)
    _tube("wiring_mains_bundle_rear", [(mx2, ty, wz), (mx2, max(ys) + 0.004, wz)], 0.0050, coll, loom, mains)
    add("wiring_mains_bundle", "")
    for i, tab in enumerate(tabs):
        _tube(f"wiring_mains_tail_{i + 1}", [datum_to_world(-9.0, tab + 7.0, 16.0), datum_to_world(-9.0, tab, 16.0),
                                             datum_to_world(-2.0, tab, 12.0), datum_to_world(8.5, tab, 12.0)],
              0.0013, coll, colours[i % 3], mains, bend=0.004)
    # down from the loom's foot: the steam pump beside it, and under the enclosure to the
    # coffee pump and its thermostat, each wire at its own level
    for i, term in enumerate(sp["terms"]):
        zq = term[2] - 0.007 - 0.003 * i
        outs.append([t0, (tx, ty, zq), (term[0], ty, zq), (term[0], term[1], zq), term])
    for i, term in enumerate(cp["terms"]):
        zq = BAY_Z_BOTTOM - 0.012 - 0.003 * i
        outs.append([t0, (tx, ty, zq), (term[0], ty, zq), (term[0], term[1], zq), term])
    for i, tab in enumerate(ptabs):
        zq = BAY_Z_BOTTOM - 0.005 - 0.003 * i
        xq = enc_r + 0.0055 - 0.003 * i
        outs.append([t0, (tx, ty, zq), (xq, ty, zq), (xq, ty, tab[2]), (xq, tab[1], tab[2]), tab])
    for i, pts in enumerate(outs):
        _tube(f"wiring_mains_branch_{i + 1}", pts, 0.0014, coll, colours[i % 3], mains, bend=0.006)

    # Low-voltage loom: through the cut-away in the right wall (X = 133.5, Y = 103.5 in the
    # datum), up the right of the enclosure, forward along the right of the head and across
    # behind the fascia, above the mains wires' level.
    lv_in = datum_to_world(CAV_X - 12.0, 103.5, 14.0)
    lv_x = enc_r + 0.006
    lv_hx = px + 0.008                        # up the right wall, outboard of the pump's riser
    lv_y = _front(lz) + 0.040
    lv = _tube("wiring_low_voltage_bundle", [lv_in, (lv_x, lv_in[1], lv_in[2]), (lv_x, lv_in[1], turn_z),
                                             (lv_hx, lv_in[1], turn_z), (lv_hx, lv_in[1], lz), (lv_hx, lv_y, lz),
                                             (wand[0] + 0.010, lv_y, lz)], 0.0042, coll,
               _m("wire_loom_lv", (0.78, 0.78, 0.74, 1.0), 0.0, 0.6), bend=0.010)
    add("wiring_low_voltage_bundle", "")
    lvw = _m("wire_white", (0.9, 0.9, 0.88, 1.0), 0.0, 0.5)

    def lead(i, pts, material=lvw):
        _tube(f"wiring_low_voltage_branch_{i}", pts, 0.0011, coll, material, lv, bend=0.006)

    bn, sn = brew["ntc"], steam["ntc"]
    lead(1, [(lv_hx, bn[1], lz), (bn[0], bn[1], lz), bn], "wire_red")
    lead(2, [(lv_hx, sn[1], lz), (sn[0], sn[1], lz), sn])
    # steam wand temperature sensor: its lead comes up the wand into the head
    lead(3, [(wand[0] + 0.018, lv_y, lz), (wand[0] + 0.018, wand[1], lz), (wand[0] + 0.018, wand[1], HEAD_Z0 + 0.002)])
    # flow meter: down the right of the enclosure and under it
    fs = _add(fm_c, NY, 0.011)
    fz = fm_c[2] + 0.018                      # over the flow meter, then down to its sensor from the front
    lead(4, [(lv_x, lv_in[1], lv_in[2]), (lv_x, lv_in[1], fz), (fs[0], lv_in[1], fz), (fs[0], fs[1] - 0.006, fz),
             (fs[0], fs[1] - 0.006, fs[2]), fs], "wire_black")
    # the two gauges and the key bank, behind the fascia
    for i, gx_ in enumerate((-0.078, 0.045)):
        lead(5 + i, [(gx_, lv_y, lz), (gx_, _front(lz) + 0.010, lz), (gx_, _front(lz) + 0.010, lz - 0.020)], "wire_black")

    # the four in-line sensors: each lead up to the loom's level and along to the loom
    for k, tip in enumerate((brew_probe, brew_trans)):
        lead(7 + k, [tip, (tip[0], tip[1], lz), (tip[0], lv_y, lz)], "wire_black" if k else "wire_red")
    for k, tip in enumerate((steam_probe, steam_trans)):
        xo = tip[0] - 0.012 + 0.003 * k
        lead(9 + k, [tip, (tip[0], tip[1], lz - 0.004), (xo, tip[1], lz), (xo, lv_y, lz), (wand[0] + 0.010, lv_y, lz)],
             "wire_black" if k else "wire_red")

    # --- earth stud on the right cheek, in the top section -----------------------------
    ep = (IX - 0.0005, slot_y - 0.012, HEAD_Z1 - 0.022)
    stud = _lathe("earth_stud", [(0, 0), (0.0020, 0), (0.0020, 0.012), (0.0015, 0.0128), (0, 0.0128)], ep, NX, coll,
                  "steel_polished", seg=16)
    _lathe("earth_stud_washer", [(0, 0.0020), (0.0050, 0.0020), (0.0050, 0.0028), (0, 0.0028)], ep, NX, coll,
           "steel_polished", stud, seg=20)
    _hex("earth_stud_nut", 0.0070, 0.0030, _add(ep, NX, 0.0036), NX, coll, "steel_polished", stud)
    _lathe("earth_stud_ring_terminal", [(0, 0.0010), (0.0046, 0.0010), (0.0046, 0.0020), (0, 0.0020)], ep, NX, coll,
           "brass", stud, seg=20)
    gy_m = _m("wire_green_yellow", (0.40, 0.70, 0.05, 1.0), 0.0, 0.55)
    ex = ep[0] - 0.008
    ey = min(TANK_FRONT - 0.004, ty + 0.009)
    _tube("earth_wire", [(ex, ep[1], ep[2] - 0.004), (ex, ep[1], lz), (ex, ey, lz), (mx2, ey, lz),
                         (mx2, ey, turn_z), (tx - 0.008, ey, turn_z),
                         (tx - 0.008, ey, datum_to_world(0, 10.0)[2])], 0.0017, coll, gy_m, bend=0.008)
    add("earth_stud", "")
    add("earth_wire", "")

    # --- nothing through anything else: reported, not fatal --------------------------------
    for w in _sweep(coll):
        print("SWEEP WARNING:", w)

    return man


def check_inside(coll):
    """Stop the build, naming each one, when a run or a solid part of coll leaves the body's volumes.

    Runs are checked along their centre lines as _tube builds them (each is held until the
    collection holding it is checked); every mesh's bounding box is checked here against the
    same volumes, with 1.2 mm of slack for a skin's thickness. build.py calls this for every
    module that builds parts inside the casing, once all modules have built.
    """
    bpy.context.view_layer.update()
    mine = {o.name for o in coll.all_objects}
    found = [e for e in _OUTSIDE if e[0] in mine]
    _OUTSIDE[:] = [e for e in _OUTSIDE if e[0] not in mine]
    for o in coll.all_objects:
        if o.type != "MESH":
            continue
        bad = [c for c in (o.matrix_world @ Vector(v) for v in o.bound_box) if not _inside(c, 0.0012)]
        if bad:
            found.append((o.name, tuple(round(v, 3) for v in bad[0]), len(bad)))
    if found:
        for name, p, n in found:
            print(f"OUTSIDE BODY: {name}: {n} points, first {p}")
        raise RuntimeError(f"{len(found)} parts or runs leave the body: " + ", ".join(name for name, _, _ in found))
