"""The controller boards as designed, and the enclosure the main board sits in.

The boards are never modelled by hand: export_boards.py (`task twin:boards`) exports
each board design git tracks under hardware/sunbeam-em7000/ to <board>.glb with
KiCad's own 3D export and records beside it the layout file's sha256 and outline,
and build() imports those files. The build fails, naming the board and that command,
when a tracked board has no export or record, when its layout file differs from the
one exported, when the imported board body differs from the recorded outline, or
when the twin has no mounted position for it (PLACEMENT_BASIS).

WHERE THE FIGURES COME FROM

From the machine record (docs/sunbeam-em7000/reference-machine.md, section
"Controller enclosure as found"), all in its datum (inside lower-left corner of
the cavity looking at the board's component face, X right, Y up, mm):
  * cavity 133.5 x 130.5 mm, 34.5 mm from the floor to the rim the lid closes on;
  * two floor intrusions (47.5 x 20 mm plus a half circle, 3.5 mm high, corner at
    X 58, Y 0; a 133.5 x 3 mm strip along Y = 0, 1.85 mm high);
  * four mounting bosses 4 mm high at (6.5, 6.5) (126.7, 6.5) (6.5, 123.5)
    (127, 123.5); the lid screws down through the lower two;
  * the left wall open from Y = 8 to 122.5 (mains bundle), the right wall cut away
    33 mm wide centred on Y = 103.5 (low-voltage bundle);
  * the lid's rim drops 5.63 mm, its inside is ribbed four columns by five rows
    with ribs 1.5 mm deep, and a wider raised portion at the top covers the DC
    wiring;
  * the tank is directly behind the board, so the cavity's floor faces the tank
    and the component face looks to the front of the machine.
From the main board's committed layout: its mounting holes are at KiCad
(6.5, 5.5) (127, 5.5) (6.5, 122.5) (126.7, 122.5), which are the record's four
points with datum X = KiCad x and datum Y = 129 - KiCad y. The board is placed
by that relation on the 4 mm bosses, so its position in the cavity is the
record's, not an estimate.
From the heater wall board's printed case (hardware/.../heater-wall-board/case,
params.yaml): the case frame (u across the board 0..45, v out from the plate
0..75, z up from the component face), the spreader plate standing vertical on
the machine's metal wall, the board projecting horizontally from it with its
component side down. The case's own exported meshes are imported around the
board. controller-board-division.md puts the wall board "at the bottom next to
the pumps", bolted through a cut in the side plastic to the metal wall.

ESTIMATES (not in the record): where the enclosure sits across the body and
how high (centred, datum Y = 0 at the drip tray's top; front to back it is
against the tank's front wall, as the record says, with the reed position
REED_WORLD for the tank's float to line up with); the wall thickness of the
enclosure and lid, the depth of the right wall's cut-away and the size of the
lid's wider portion; which side wall the heater wall board is on and exactly
where (the operator's left wall, on the floor of the slot behind the splash-back,
under the steam pump and below the enclosure: the record's "at the bottom next
to the pumps").
"""

import hashlib
import json
import os
import subprocess

import bpy
from mathutils import Matrix, Vector

import common
import exterior as _ext
from common import DEG, WIDTH

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
# The repository whose tracked designs the boards come from, and the folder holding their exports
# and records (export_boards.py). build.py sets both through configure().
ROOT = REPO
BOARD_DIR = os.path.join(REPO, "twin", "web", "assets", "boards")
CASE_DIR = os.path.join(REPO, "hardware", "sunbeam-em7000", "heater-wall-board", "case", "out")
MACHINE_HARDWARE = "hardware/sunbeam-em7000/"
EXPORT_TASK = "task twin:boards"

MM = 0.001
# How far an imported board body may differ from its design's outline in either direction, mm.
SIZE_TOLERANCE_MM = 0.5

# The tank's front face, the bay and the cheeks, from the outside module.
TANK_FRONT_Y = float(_ext.TANK_BOX[2])
CHEEK_T = float(_ext.CHEEK_T)
BAY_Z_BOTTOM = float(_ext.BAY_Z_BOTTOM)
BAY_Z_TOP = float(_ext.BAY_Z_TOP)
BODY_Y_BACK = float(_ext.BODY_Y_BACK)
BAY_Y_BACK = float(_ext.BAY_Y_BACK)
TANK_Z1 = float(_ext.TANK_BOX[5])

# Record figures, mm
CAV_X, CAV_Y, CAV_H = 133.5, 130.5, 34.5
STANDOFF = 4.0
MOUNTS = ((6.5, 6.5), (126.7, 6.5), (6.5, 123.5), (127.0, 123.5))
LID_DROP = 5.63
# Estimates, mm
WALL = 2.0

# Where the cavity's datum corner is in the body, metres.
# Along Y it follows the record: the tank is directly behind the board, parted from it
# only by the enclosure's wall and the tank's own, so the enclosure's floor wall lies
# against the tank's front wall (1 mm of air is left so the two do not coincide).
# Across X and in height it is an estimate: centred, with the datum's Y = 0 at the level
# of the drip tray's top, which puts the tank-level reed (datum X 122, Y 17.5 to 37.5,
# REED_WORLD below) low on the tank's machine-facing wall on the operator's right. The
# tank's level float belongs directly behind REED_WORLD, within about 5 mm (the record).
ENC_X0 = -CAV_X * MM / 2
ENC_FLOOR_Y = TANK_FRONT_Y - WALL * MM - 0.001
ENC_Z0 = BAY_Z_BOTTOM
REED_WORLD = (ENC_X0 + 0.122, ENC_FLOOR_Y, ENC_Z0 + 0.0275)  # the reed's midpoint, on the cavity floor

# The main board's datum relation, from its mounting holes: datum Y = 129 - KiCad y.
MAIN_DATUM_Y_FLIP = 129.0

# The record puts the heater wall board at the bottom next to the pumps, its heat plate
# bolted through a cut in the side plastic to the machine's metal wall. Which side and the
# exact place are estimates: the operator's left wall, on the floor of the slot between the
# splash-back and the tank, under the steam pump and below the enclosure. Plate against the
# wall, board projecting inward, component side down (the case's own orientation rule).
WALL_PLANE_X = -(WIDTH / 2 - CHEEK_T) + 0.001  # the inner face of the left wall
WALL_ASSY_Y = TANK_FRONT_Y - 0.0205  # world Y of the case frame's u = 0 (u runs towards -Y)
WALL_ASSY_Z = 0.035                  # world Z of the board's component face

# Where each board's mounted position comes from: "record" where the machine record gives it,
# "estimate" where it does not (see ESTIMATES above). A tracked board with no entry here
# cannot be placed and fails the build.
PLACEMENT_BASIS = {
    "main-board": "record",          # on the enclosure's four bosses, by the mounting-hole relation
    "heater-wall-board": "estimate",  # which wall and where on it are not in the record
}


def configure(root=None, boards=None):
    """Take the boards from the designs tracked in `root` and their exports in `boards`."""
    global ROOT, BOARD_DIR
    if root:
        ROOT = os.path.abspath(root)
    if boards:
        BOARD_DIR = os.path.abspath(boards)


def datum_to_world(x_mm, y_mm, h_mm=0.0):
    """A point in the enclosure datum (X, Y, height above the cavity floor) in world metres."""
    return (ENC_X0 + x_mm * MM, ENC_FLOOR_Y - h_mm * MM, ENC_Z0 + y_mm * MM)


def _dbox(name, x0, x1, y0, y1, h0, h1, coll, material):
    """A box given by datum extents in mm."""
    c = datum_to_world((x0 + x1) / 2, (y0 + y1) / 2, (h0 + h1) / 2)
    return common.box(name, ((x1 - x0) * MM, (h1 - h0) * MM, (y1 - y0) * MM), c, coll, material)


def _dcyl(name, x, y, h0, h1, r, coll, material, vertices=24):
    """A cylinder standing off the cavity floor, datum mm."""
    c = datum_to_world(x, y, (h0 + h1) / 2)
    return common.cylinder(name, r * MM, (h1 - h0) * MM, c, coll, material,
                           rotation=(90 * DEG, 0, 0), vertices=vertices)


def _join(parts, name):
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = name
    obj.select_set(False)
    return obj


def _enclosure(coll):
    m = "plastic_grey"
    w = WALL
    parts = [
        _dbox("enc_floor", -w, CAV_X + w, -w, CAV_Y + w, -w, 0, coll, m),
        _dbox("enc_wall_bottom", -w, CAV_X + w, -w, 0, 0, CAV_H, coll, m),
        _dbox("enc_wall_top", -w, CAV_X + w, CAV_Y, CAV_Y + w, 0, CAV_H, coll, m),
        # left wall: open from Y = 8 to Y = 122.5, where the mains bundle enters
        _dbox("enc_wall_left_lo", -w, 0, 0, 8.0, 0, CAV_H, coll, m),
        _dbox("enc_wall_left_hi", -w, 0, 122.5, CAV_Y, 0, CAV_H, coll, m),
        # right wall: cut away 33 mm wide centred on Y = 103.5 for the low-voltage bundle
        _dbox("enc_wall_right_lo", CAV_X, CAV_X + w, 0, 87.0, 0, CAV_H, coll, m),
        _dbox("enc_wall_right_hi", CAV_X, CAV_X + w, 120.0, CAV_Y, 0, CAV_H, coll, m),
        _dbox("enc_wall_right_sill", CAV_X, CAV_X + w, 87.0, 120.0, 0, 6.0, coll, m),
        # floor intrusions
        _dbox("enc_intrusion_strip", 0, CAV_X, 0, 3.0, 0, 1.85, coll, m),
        _dbox("enc_intrusion_1", 58.0, 105.5, 0, 20.0, 0, 3.5, coll, m),
    ]
    half = _dcyl("enc_intrusion_1_round", 81.75, 20.0, 0, 3.5, 23.75, coll, m, vertices=48)
    cutter = _dbox("enc_cut", 50, 115, -10, 19.9, -1, 5, coll, None)
    common.boolean_cut(half, cutter)
    parts.append(half)
    for i, (x, y) in enumerate(MOUNTS):
        parts.append(_dcyl(f"enc_boss_{i + 1}", x, y, 0, STANDOFF, 3.5, coll, m))
    tray = _join(parts, "controller_enclosure")

    lm = common.mat("enclosure_lid", (0.16, 0.16, 0.17, 1.0), 0.0, 0.55)
    lid_parts = [
        _dbox("lid_plate", -w, CAV_X + w, -w, CAV_Y + w, CAV_H, CAV_H + w, coll, lm),
        # the wider raised portion at the top that covers the DC wiring (size estimated)
        _dbox("lid_wide", CAV_X + w, CAV_X + 28.0, 84.0, CAV_Y + w, CAV_H - 14.0, CAV_H + w, coll, lm),
    ]
    # rim band, 1.35 mm wide, dropping 5.63 mm inside the walls
    r, d = 1.35, LID_DROP
    lid_parts += [
        _dbox("lid_rim_b", 0, CAV_X, 0, r, CAV_H - d, CAV_H, coll, lm),
        _dbox("lid_rim_t", 0, CAV_X, CAV_Y - r, CAV_Y, CAV_H - d, CAV_H, coll, lm),
        _dbox("lid_rim_l", 0, r, 0, CAV_Y, CAV_H - d, CAV_H, coll, lm),
        _dbox("lid_rim_r", CAV_X - r, CAV_X, 0, CAV_Y, CAV_H - d, CAV_H, coll, lm),
    ]
    # ribs: four columns by five rows of panels, 1.5 mm deep
    for i in range(1, 4):
        x = CAV_X * i / 4
        lid_parts.append(_dbox(f"lid_rib_c{i}", x - 0.6, x + 0.6, r, CAV_Y - r, CAV_H - 1.5, CAV_H, coll, lm))
    for j in range(1, 5):
        y = CAV_Y * j / 5
        lid_parts.append(_dbox(f"lid_rib_r{j}", r, CAV_X - r, y - 0.6, y + 0.6, CAV_H - 1.5, CAV_H, coll, lm))
    # the two screw bosses over the board's lower two mounts
    for i, (x, y) in enumerate(MOUNTS[:2]):
        lid_parts.append(_dcyl(f"lid_boss_{i + 1}", x, y, STANDOFF + 1.6, CAV_H, 3.2, coll, lm))
    lid = _join(lid_parts, "controller_enclosure_lid")
    return tray, lid


class BoardError(RuntimeError):
    """A board export that is missing, stale or does not match its design."""


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tracked_boards():
    """{board name: layout path} for every board design git tracks in ROOT's machine folder."""
    done = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--", MACHINE_HARDWARE],
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise BoardError(f"cannot list the board designs tracked in {ROOT}: {done.stderr.strip()}")
    files = [f for f in done.stdout.split("\0") if f.endswith(".kicad_pro")]
    return {os.path.basename(f)[:-len(".kicad_pro")]: f[:-len(".kicad_pro")] + ".kicad_pcb" for f in files}


def listed_absent_models():
    """The models the exporter lists as ones KiCad's own library does not hold, read from its source."""
    import ast
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "export_boards.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "ABSENT_FROM_KICAD_LIBRARY"
                                                for t in node.targets):
            return tuple(ast.literal_eval(node.value))
    raise BoardError("export_boards.py lists no ABSENT_FROM_KICAD_LIBRARY")


def board_records():
    """Each tracked board's export record, checked against the design as it is now.

    Fails, naming every board at fault and the command that regenerates the exports, when
    a board has no export or no record, when its layout file differs from the one exported,
    when the exported file is not the one its record describes, or when the twin has no mounted position for it.
    """
    problems = []
    records = {}
    boards = tracked_boards()
    if not boards:
        raise BoardError(f"no board design is tracked under {MACHINE_HARDWARE} in {ROOT}")
    for name, layout in sorted(boards.items()):
        glb = os.path.join(BOARD_DIR, name + ".glb")
        record_path = os.path.join(BOARD_DIR, name + ".json")
        if name not in PLACEMENT_BASIS:
            problems.append(f"{name}: the twin has no mounted position for this board; give it one in "
                            "twin/model/boards.py")
            continue
        if not os.path.exists(glb) or not os.path.exists(record_path):
            problems.append(f"{name}: no export of the committed design in {BOARD_DIR} "
                            f"({os.path.basename(glb)} and its record {os.path.basename(record_path)}): "
                            f"run `{EXPORT_TASK}`")
            continue
        with open(record_path, encoding="utf-8") as handle:
            record = json.load(handle)
        layout_path = os.path.join(ROOT, layout)
        now = _sha256(layout_path) if os.path.exists(layout_path) else None
        if record.get("kicad_pcb") != layout or record.get("kicad_pcb_sha256") != now:
            problems.append(f"{name}: the committed design differs from the one exported (exported "
                            f"{record.get('kicad_pcb')} sha256 {str(record.get('kicad_pcb_sha256'))[:12]}, "
                            f"the design is now {layout} sha256 {str(now)[:12]}): run `{EXPORT_TASK}`")
            continue
        if record.get("glb_sha256") != _sha256(glb):
            problems.append(f"{name}: {os.path.basename(glb)} is not the file its record describes (the record holds "
                            f"sha256 {str(record.get('glb_sha256'))[:12]}, the file is {_sha256(glb)[:12]}): "
                            f"run `{EXPORT_TASK}`")
            continue
        outline = record.get("outline_mm")
        if not (isinstance(outline, list) and len(outline) == 4 and outline[2] > outline[0]
                and outline[3] > outline[1]):
            problems.append(f"{name}: the export's record holds no outline: run `{EXPORT_TASK}`")
            continue
        claimed = record.get("absent_library_models")
        if not isinstance(claimed, list):
            problems.append(f"{name}: the export's record holds no list of the models KiCad's library lacks: "
                            f"run `{EXPORT_TASK}`")
            continue
        unlisted = [m for m in claimed if m not in listed_absent_models()]
        if unlisted:
            problems.append(f"{name}: the export's record names a model the exporter does not list as absent from "
                            f"KiCad's library ({', '.join(str(m) for m in unlisted)}): run `{EXPORT_TASK}`")
            continue
        records[name] = dict(record, glb=glb)
    if problems:
        raise BoardError("the boards cannot be built as designed:\n  " + "\n  ".join(problems))
    return records


def _import_glb(path, coll):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    if not any(o.type == "MESH" for o in new):
        raise BoardError(f"{path} imported no mesh")
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
    bpy.context.view_layer.update()
    return new


def _bbox(objs):
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != "MESH":
            continue
        for corner in o.bound_box:
            p = o.matrix_world @ Vector(corner)
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    return lo, hi


def _board(name, board, record, coll):
    """Import a board's export, scale it to metres and return (empty, body lo, body hi) at identity.

    The board body (the widest mesh about one board thickness tall) must match the outline
    recorded from the design to SIZE_TOLERANCE_MM in both directions, or the build fails
    naming the board and the command that regenerates the exports.
    """
    x0, y0, x1, y1 = record["outline_mm"]
    want = (x1 - x0, y1 - y0)
    objs = _import_glb(record["glb"], coll)
    lo, hi = _bbox(objs)
    # kicad-cli writes metres; an export in millimetres is scaled down
    scale = MM if max(hi.x - lo.x, hi.y - lo.y) > max(want) * MM * 100 else 1.0
    root = common.empty(name, (0, 0, 0), coll)
    for o in objs:
        if o.parent is None:
            o.parent = root
    root.scale = (scale, scale, scale)
    root["design_sha256"] = record["kicad_pcb_sha256"]
    root["placement"] = PLACEMENT_BASIS[board]
    bpy.context.view_layer.update()
    body = None
    for o in objs:
        if o.type != "MESH":
            continue
        blo, bhi = _bbox([o])
        if 0.0006 < bhi.z - blo.z < 0.0026:
            area = (bhi.x - blo.x) * (bhi.y - blo.y)
            if body is None or area > body[0]:
                body = (area, blo, bhi)
    if body is None:
        raise BoardError(f"{board}: the export holds no board body: run `{EXPORT_TASK}`")
    lo, hi = body[1], body[2]
    got = ((hi.x - lo.x) / MM, (hi.y - lo.y) / MM)
    if any(abs(g - w) > SIZE_TOLERANCE_MM for g, w in zip(got, want)):
        raise BoardError(f"{board}: the exported board is {got[0]:.2f} x {got[1]:.2f} mm, its design's outline "
                         f"{want[0]:.2f} x {want[1]:.2f} mm: run `{EXPORT_TASK}`")
    print(f"{board}: board body {got[0]:.1f} x {got[1]:.1f} mm matches its outline, placement from the "
          f"{PLACEMENT_BASIS[board]}")
    return root, lo, hi


def _stl(name, filename, coll, material, parent):
    path = os.path.join(CASE_DIR, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"the heater wall board's case mesh is missing: {path}")
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    obj = bpy.context.active_object
    obj.name = name
    common.link(obj, coll, material)
    obj.parent = parent
    return obj


def build(collection):
    manifest = []
    _enclosure(collection)
    manifest.append({"name": "controller_enclosure", "kind": "internal",
                     "label": "Controller enclosure (plastic tray, as found)"})
    manifest.append({"name": "controller_enclosure_lid", "kind": "shell"})

    records = board_records()

    # Main board: component face to the front, on the 4 mm bosses.
    x0, y0, x1, y1 = records["main-board"]["outline_mm"]
    root, lo, hi = _board("board_main", "main-board", records["main-board"], collection)
    # enclosure frame: local x = datum X, local y = datum Y, local z = height off the floor
    frame = Matrix.Translation(datum_to_world(0, 0, 0)) @ Matrix.Rotation(90 * DEG, 4, "X")
    target = Vector((x0 * MM, (MAIN_DATUM_Y_FLIP - y1) * MM, STANDOFF * MM))
    root.matrix_world = frame @ Matrix.Translation(target - lo) @ Matrix.Diagonal((*root.scale, 1.0))
    manifest.append({"name": "board_main", "kind": "board",
                     "label": "Main controller board (as designed, from the KiCad layout)"})

    # Heater wall board in its printed case on the spreader plate.
    # Case mesh frame: x = u, y = -v, z up from the component face (z = 0).
    # On the machine: v out from the left wall (+X), component side down, so u runs along -Y.
    assy = common.empty("heater_wall_assembly", (0, 0, 0), collection)
    wx0, wy0, wx1, wy1 = records["heater-wall-board"]["outline_mm"]
    wroot, lo, hi = _board("board_heater_wall", "heater-wall-board", records["heater-wall-board"], collection)
    wroot.parent = assy
    wroot.matrix_world = (Matrix.Translation(Vector((0.0, -(wy1 - wy0) * MM, 0.0))
                                             - Vector((lo.x, lo.y, hi.z)))
                          @ Matrix.Diagonal((*wroot.scale, 1.0)))
    case_m = common.mat("case_print", (0.08, 0.08, 0.09, 1.0), 0.0, 0.6)
    plate_m = common.mat("spreader_aluminium", (0.78, 0.79, 0.8, 1.0), 1.0, 0.4)
    _stl("heater_wall_case_tray", "tray.stl", collection, case_m, assy)
    lid = _stl("heater_wall_case_lid", "lid_single.stl", collection, case_m, assy)
    _stl("heater_wall_spreader_plate", "plate.stl", collection, plate_m, assy)
    # case x (u) -> world -Y, case y (-v) -> world -X, case z -> world -Z
    rot = Matrix(((0, -1, 0, 0), (-1, 0, 0, 0), (0, 0, -1, 0), (0, 0, 0, 1)))
    # the plate's wall face is at case y = +6 mm
    assy.matrix_world = Matrix.Translation((WALL_PLANE_X + 0.006, WALL_ASSY_Y, WALL_ASSY_Z)) @ rot
    bpy.context.view_layer.update()
    half = WIDTH / 2 - CHEEK_T
    roof_z = ENC_Z0 - WALL * MM  # the underside of the enclosure
    for n in ("heater_wall_case_tray", "heater_wall_case_lid", "heater_wall_spreader_plate"):
        o = bpy.data.objects.get(n)
        if o is None:
            continue
        lo, hi = _bbox([o])
        if (lo.x < -half - 0.0005 or lo.y < BAY_Y_BACK + 0.009 or hi.y > TANK_FRONT_Y or lo.z < 0.006
                or hi.z > roof_z):
            raise RuntimeError(f"{n} does not fit on the slot floor between the splash-back and the tank, "
                               f"under the enclosure: {tuple(round(v, 4) for v in lo)} to "
                               f"{tuple(round(v, 4) for v in hi)}")
    manifest.append({"name": "board_heater_wall", "kind": "board",
                     "label": "Heater wall board (as designed, from the KiCad layout)"})
    for n, label in (("heater_wall_case_tray", "Heater wall board printed case, tray"),
                     ("heater_wall_spreader_plate", "Heater wall board spreader plate (bolts to the metal wall)")):
        if bpy.data.objects.get(n):
            manifest.append({"name": n, "kind": "internal", "label": label})
    if lid is not None:
        manifest.append({"name": "heater_wall_case_lid", "kind": "shell"})
    return manifest
