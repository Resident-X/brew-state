"""Shared fixtures for the tests of the twin's model build: the tools, a synthetic repository, the commands.

The board designs these tests export are synthetic, written by the board tooling's
own fixtures (hardware/tools/tests/board_fixtures.py) into a temporary git
repository laid out as the machine's hardware folder is; the tests never read the
repository's real designs. Blender is named by BLENDER and kicad-cli by KICAD_CLI;
a missing or too-old one stops the module with a `CANNOT RUN | ...` line.
"""

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.dirname(TESTS)
REPO = os.path.dirname(os.path.dirname(MODEL))
BUILD = os.path.join(MODEL, "build.py")
EXPORT = os.path.join(MODEL, "export_boards.py")
COMMON = os.path.join(MODEL, "common.py")
sys.path.insert(0, os.path.join(REPO, "twin"))
sys.path.insert(0, os.path.join(REPO, "hardware", "tools", "tests"))
sys.path.insert(0, os.path.join(REPO, "hardware", "tools"))

import board_fixtures  # noqa: E402
import tools  # noqa: E402

BLENDER = os.environ.get("BLENDER", "blender")
KICAD_CLI = os.environ.get("KICAD_CLI", "kicad-cli")

#: The synthetic boards: the machine's two boards by name, each a bare outline of the
#: size and at the place the twin's placement of that board expects.
MAIN = "main-board"
WALL = "heater-wall-board"
OUTLINES = {MAIN: (1.0, 2.0, 132.0, 127.6), WALL: (20.0, 21.0, 65.0, 96.0)}

_SCRATCH = []


def require_blender():
    try:
        tools.require_blender(BLENDER)
    except tools.CannotRun as error:
        tools.stop(error)
        raise


def require_kicad():
    try:
        tools.require_kicad(KICAD_CLI)
    except tools.CannotRun as error:
        tools.stop(error)
        raise


def scratch(prefix="twin-test-"):
    """A new empty folder, removed by cleanup()."""
    folder = tempfile.mkdtemp(prefix=prefix)
    _SCRATCH.append(folder)
    return folder


def cleanup():
    while _SCRATCH:
        shutil.rmtree(_SCRATCH.pop(), ignore_errors=True)


def outline(x0, y0, x1, y1):
    return (f'(gr_rect (start {x0} {y0}) (end {x1} {y1}) (stroke (width 0.05) (type default)) (fill no) '
            f'(layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-0000000000e0"))')


def part(reference, x, y, model=None):
    """A footprint with two pads at (x, y), naming `model` as its 3D model when given."""
    pads = [board_fixtures.pad(1, -1, 0, "GND", "passive"), board_fixtures.pad(2, 1, 0, "+3V3", "passive")]
    models = [board_fixtures.model(model)] if model else []
    return board_fixtures.footprint(reference, x, y, pads, models=models)


def git(repo, *args):
    done = subprocess.run(["git", "-C", repo, "-c", "commit.gpgsign=false", "-c", "user.name=twin test",
                           "-c", "user.email=twin-test@example.invalid", *args],
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
    return done.stdout


def write_board(repo, name, items=(), box=None):
    """Write (or rewrite) the synthetic design `name` under the machine's hardware folder and commit it."""
    folder = os.path.join(repo, "hardware", "sunbeam-em7000", name)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".kicad_pcb"), "w", encoding="utf-8") as handle:
        handle.write(board_fixtures.layout(list(items), outline=outline(*(box or OUTLINES[name]))))
    with open(os.path.join(folder, name + ".kicad_pro"), "w", encoding="utf-8") as handle:
        handle.write(board_fixtures.project())
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"board {name}")
    return os.path.join(folder, name + ".kicad_pcb")


def synthetic_repo():
    """A temporary git repository holding the two synthetic boards."""
    repo = scratch("twin-repo-")
    git(repo, "init", "-q")
    for name in (MAIN, WALL):
        write_board(repo, name, [part("R1", OUTLINES[name][0] + 10, OUTLINES[name][1] + 10)])
    return repo


def run(argv, timeout=600):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def export(repo, out, *extra):
    return run([sys.executable, EXPORT, "--root", repo, "--out", out, "--kicad-cli", KICAD_CLI, *extra])


def build(out, boards, root, *extra, blender=None):
    return run([sys.executable, BUILD, "--blender", blender or BLENDER, "--out", out, "--boards", boards,
                "--root", root, *extra])


def module_folder(**modules):
    """A folder of extra build modules, {name: source}."""
    folder = scratch("twin-modules-")
    for name, source in modules.items():
        with open(os.path.join(folder, name + ".py"), "w", encoding="utf-8") as handle:
            handle.write(source)
    return folder


def glb_json(path):
    """The JSON chunk of a binary glTF file, checked as one: magic, version 2, length, a JSON first chunk."""
    with open(path, "rb") as handle:
        data = handle.read()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise AssertionError(f"{path} is not a binary glTF 2 file (magic {magic!r}, version {version}, "
                             f"length {length} of {len(data)})")
    chunk_length, chunk_type = struct.unpack_from("<I4s", data, 12)
    if chunk_type != b"JSON":
        raise AssertionError(f"{path}: the first chunk is {chunk_type!r}, not JSON")
    return json.loads(data[20:20 + chunk_length].decode("utf-8")), data[20:20 + chunk_length].decode("utf-8")


def subtree_vertices(gltf, node_name):
    """The vertex count of every mesh in the node named node_name and below it."""
    nodes = gltf.get("nodes", [])
    start = [i for i, n in enumerate(nodes) if n.get("name") == node_name]
    if not start:
        raise AssertionError(f"no node named {node_name!r} in the model")
    total, todo = 0, list(start)
    while todo:
        node = nodes[todo.pop()]
        todo.extend(node.get("children", []))
        if "mesh" in node:
            for primitive in gltf["meshes"][node["mesh"]]["primitives"]:
                total += gltf["accessors"][primitive["attributes"]["POSITION"]]["count"]
    return total


def node_extras(gltf, node_name):
    for node in gltf.get("nodes", []):
        if node.get("name") == node_name:
            return node.get("extras", {})
    raise AssertionError(f"no node named {node_name!r} in the model")
