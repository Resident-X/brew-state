"""Build the machine twin's model and export it as one compressed binary glTF file and a manifest.

One command, from plain Python (it finds Blender, checks its version and runs this
same script in it headless from a clean start):
    python3 twin/model/build.py [--blender PATH] [--out DIR] [--boards DIR] [--root REPO]
                                [--render] [--only a,b] [--extra DIR]
or `task twin:build`, or directly in Blender:
    blender -b --factory-startup -P twin/model/build.py -- [the same options]

Loads the part modules in order (exterior: the outside; panel: the panel and its
fittings; internals: the parts inside the casing; boards: the controller boards,
from the exports `task twin:boards` writes) and writes DIR/machine.glb (Draco
compressed) and DIR/manifest.json, {"contract": common.CONTRACT, "nodes": [...]}.
DIR defaults to twin/web/assets; --boards defaults to DIR/boards and --root, the
repository whose tracked board designs the boards are checked against, to this one.
--only builds a partial model and is refused without an explicit --out.
--extra DIR loads every *.py module in DIR after those, each built the same way; one
named as a standard module takes its place.

The build fails, exiting 1 and naming each module at fault, when a module fails to
load or build, when a part or run any module builds inside the casing leaves the body's volumes (the
build checks every module but exterior and panel itself, once all have built), when a manifest entry falls outside the contract, or when a manifest
name has no object in the scene; it then leaves no machine.glb or manifest.json in
DIR, so a failed build is never mistaken for a good one. A missing Blender or one
older than tools.MIN_BLENDER stops it with a `CANNOT RUN | ...` line and exit 2.
"""

import importlib
import json
import os
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(REPO, "twin"))

import tools  # noqa: E402

MODULES = ["exterior", "panel", "internals", "boards"]
#: The modules that build no part inside the casing; every other module, an extra one included, is held to the body.
OUTSIDE_MODULES = ("exterior", "panel")
OUTPUTS = ("machine.glb", "manifest.json")


def _options(argv):
    opts = {"out": os.path.join(HERE, "..", "web", "assets"), "boards": None, "root": REPO,
            "render": False, "only": None, "extra": None, "blender": os.environ.get("BLENDER", "blender")}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--out", "--boards", "--root", "--only", "--extra", "--blender"):
            if i + 1 >= len(argv):
                raise SystemExit(f"build: {a} needs a value")
            opts[a[2:]] = argv[i + 1]
            i += 1
        elif a == "--render":
            opts["render"] = True
        else:
            raise SystemExit(f"build: unknown option {a!r}")
        i += 1
    if opts["only"] and not any(a == "--out" for a in argv):
        raise SystemExit("build: --only builds a partial model, so it needs an explicit --out DIR; "
                         "it never writes the default twin/web/assets, where a partial model would look complete")
    opts["out"] = os.path.abspath(opts["out"])
    opts["boards"] = os.path.abspath(opts["boards"] or os.path.join(opts["out"], "boards"))
    opts["root"] = os.path.abspath(opts["root"])
    opts["only"] = opts["only"].split(",") if opts["only"] else None
    return opts


def launch(argv):
    """From plain Python: check Blender and run this script in it headless; its exit status."""
    opts = _options(argv)
    try:
        version = tools.require_blender(opts["blender"])
    except tools.CannotRun as error:
        tools.stop(error)
        return 2
    print(f"build: {version}", flush=True)
    rest = [a for i, a in enumerate(argv) if a != "--blender" and (i == 0 or argv[i - 1] != "--blender")]
    return subprocess.run([opts["blender"], "-b", "--factory-startup", "--python-exit-code", "1",
                           "-P", os.path.abspath(__file__), "--", *rest]).returncode


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _look_at(obj, target):
    from mathutils import Vector
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _render(out, hide_shell_names):
    import common
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [
        e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
    ] else "BLENDER_EEVEE"
    scene.render.resolution_x = 1400
    scene.render.resolution_y = 1100
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs[0].default_value = (0.32, 0.33, 0.35, 1.0)
    background.inputs[1].default_value = 0.6
    # Polished parts need surroundings to reflect: light the scene with the
    # studio image Blender ships, when this installation has it.
    studio = os.path.join(bpy.utils.system_resource("DATAFILES"), "studiolights", "world", "studio.exr")
    if os.path.exists(studio):
        env = world.node_tree.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(studio)
        world.node_tree.links.new(env.outputs["Color"], background.inputs[0])
        background.inputs[1].default_value = 0.8
    scene.world = world
    for name, loc, energy in (("key", (-0.6, -1.0, 1.0), 45.0), ("fill", (0.9, -0.6, 0.6), 18.0),
                              ("rim", (0.2, 0.9, 0.9), 25.0)):
        light = bpy.data.lights.new(name, "AREA")
        light.energy = energy
        light.size = 0.8
        o = bpy.data.objects.new(name, light)
        o.location = loc
        scene.collection.objects.link(o)
        _look_at(o, (0, 0, common.HEIGHT / 2))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    scene.collection.objects.link(cam)
    scene.camera = cam
    centre = (0, 0, common.HEIGHT / 2)
    views = {
        "front": (0.0, -1.15, 0.24),
        "front-left": (-0.75, -0.9, 0.5),
        "front-right": (0.75, -0.9, 0.5),
        "back-right": (0.8, 0.9, 0.55),
        "top": (0.0, -0.25, 1.3),
        "panel-close": (0.0, -0.6, 0.36),
    }
    for view, loc in views.items():
        cam.location = loc
        _look_at(cam, centre if view != "panel-close" else (0, 0, 0.33))
        scene.render.filepath = os.path.join(out, f"render-{view}.png")
        bpy.ops.render.render(write_still=True)
    for name in hide_shell_names:
        obj = bpy.data.objects.get(name)
        if obj:
            obj.hide_render = True
            for child in obj.children_recursive:
                child.hide_render = True
    for view in ("front-left", "back-right", "top"):
        cam.location = views[view]
        _look_at(cam, centre)
        scene.render.filepath = os.path.join(out, f"render-inside-{view}.png")
        bpy.ops.render.render(write_still=True)


def _extra_modules(folder):
    if not folder:
        return []
    folder = os.path.abspath(folder)
    sys.path.insert(0, folder)
    # a module there named as one of MODULES takes that module's place rather than being built twice
    return sorted(f[:-3] for f in os.listdir(folder) if f.endswith(".py") and f[:-3] not in MODULES)


def _remove_outputs(out):
    for name in OUTPUTS:
        path = os.path.join(out, name)
        if os.path.exists(path):
            os.remove(path)


def main():
    import bpy
    import common

    if bpy.app.version[:2] < tools.MIN_BLENDER:
        tools.stop(tools.CannotRun(
            f"Blender {bpy.app.version_string} is older than the {tools.MIN_BLENDER[0]}.{tools.MIN_BLENDER[1]} "
            "the twin's model build was verified on. Install a newer Blender from https://www.blender.org/download/"))
        sys.exit(2)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = _options(argv)
    out = opts["out"]
    os.makedirs(out, exist_ok=True)
    _remove_outputs(out)
    _reset()
    manifest = []
    failed = []
    inside = []
    for name in MODULES + _extra_modules(opts["extra"]):
        if opts["only"] and name not in opts["only"]:
            continue
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
        try:
            module = importlib.import_module(name)
            if hasattr(module, "configure"):
                module.configure(root=opts["root"], boards=opts["boards"])
            entries = module.build(coll) or []
        except Exception:
            traceback.print_exc()
            print(f"MODULE FAILED: {name}", flush=True)
            failed.append(name)
            continue
        outside = [(e, p) for e in entries for p in [common.contract_problems(e)] if p]
        for entry, problems in outside:
            print(f"MANIFEST ENTRY OUTSIDE THE CONTRACT, from {name}: {entry.get('name')!r}: "
                  + "; ".join(problems), flush=True)
        if outside:
            failed.append(name)
        manifest.extend(entries)
        if name not in OUTSIDE_MODULES and name not in failed:
            inside.append((name, coll))
    for name, coll in inside:
        try:
            importlib.import_module("internals").check_inside(coll)
        except Exception:
            traceback.print_exc()
            print(f"PARTS LEAVE THE BODY IN: {name}", flush=True)
            failed.append(name)
    names = {o.name for o in bpy.data.objects}
    missing = [m.get("name") for m in manifest if m.get("name") not in names]
    if missing:
        print("MANIFEST NAMES WITHOUT AN OBJECT:", ", ".join(str(m) for m in missing), flush=True)
        failed.append("manifest")
    if failed:
        print("BUILD FAILED IN:", ", ".join(failed), flush=True)
        sys.exit(1)
    glb = os.path.join(out, "machine.glb")
    part = os.path.join(out, "manifest.json.part")
    with open(part, "w") as f:
        json.dump({"contract": common.CONTRACT, "nodes": manifest}, f, indent=1)
        f.write("\n")
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", export_apply=True, export_yup=True,
                              export_cameras=False, export_lights=False, export_extras=True,
                              export_draco_mesh_compression_enable=True,
                              export_draco_mesh_compression_level=6)
    if not os.path.exists(glb):
        os.remove(part)
        print("BUILD FAILED IN: export (no machine.glb written)", flush=True)
        sys.exit(1)
    os.replace(part, os.path.join(out, "manifest.json"))
    if opts["render"]:
        _render(out, [m["name"] for m in manifest if m["kind"] == "shell"])
    print("BUILD OK:", len(manifest), "manifest nodes,", len(names), "objects")


try:
    import bpy  # noqa: F401
except ImportError:
    sys.exit(launch(sys.argv[1:]))
main()
