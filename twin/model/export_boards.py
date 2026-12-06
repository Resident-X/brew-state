"""Export the committed controller board designs for the machine twin.

Plain Python 3.9 or newer (not Blender):
    python3 twin/model/export_boards.py [--root REPO] [--out DIR] [--kicad-cli PATH] [--no-copper] [board ...]
or `task twin:boards`.

The boards are the designs git tracks under the machine's hardware folder
(hardware/sunbeam-em7000/<board>/<board>.kicad_pro, found as the board check
finds designs), so a board joins the twin by being committed. Each one's layout
is exported by KiCad's own command-line 3D export (`kicad-cli pcb export glb`)
into DIR/<board>.glb, and beside it DIR/<board>.json records the layout file's
path and sha256, the outline read from its Edge.Cuts layer, the command and the
kicad-cli version. boards.py imports the exports, and refuses to build when an
export or its record is missing, when the layout file has changed since it was
exported, or when the imported board's size differs from the recorded outline.

The twin shows what the design's own export shows and adds no part model from
outside the repository and KiCad's own library. A 3D model the design names
that KiCad cannot find fails the export of that board, naming it and the model,
and leaves no export of that board behind. The one exception is a model KiCad's
own library does not hold, since its stock footprints name some it does not
ship (ABSENT_FROM_KICAD_LIBRARY): each is listed there by name, counts only when
the design names it under KiCad's 3D model library, and the record
repeats those the board uses under "absent_library_models". The export file's
own sha256 is recorded too ("glb_sha256"), so a swapped file is caught.

kicad-cli is found and version-checked by the board check's own routine
(--kicad-cli, else KICAD_CLI, else kicad-cli on PATH). At most two exports run
at once, under `nice`.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "twin"))
sys.path.insert(0, os.path.join(REPO, "hardware", "tools"))

import board_geometry  # noqa: E402
import sexpr  # noqa: E402
import tools  # noqa: E402

#: Where the machine's board designs sit, repository-relative.
MACHINE_HARDWARE = "hardware/sunbeam-em7000/"
DEFAULT_OUT = os.path.join("twin", "web", "assets", "boards")
TASK = "task twin:boards"

# Boards whose outer copper (tracks, vias and zones) is exported. The main
# board's tracks and zones take its file from 25 MB to 59 MB, so it is exported
# without them: body, parts, pads, silkscreen and solder mask.
WITH_COPPER = {"heater-wall-board"}

# The board body, the component models (STEP in place of VRML where both exist),
# and the outer-layer pads, silkscreen and solder mask, so the board reads as
# the real one. Inner copper is left out: it cannot be seen and only adds size.
BASE_FLAGS = ["--force", "--subst-models", "--include-pads", "--include-silkscreen",
              "--include-soldermask"]
COPPER_FLAGS = ["--include-tracks", "--include-zones"]

MAX_PARALLEL = 2

# The 3D models KiCad's own library does not ship although its stock footprints name
# them, by library-relative path; a missing model not listed here still fails the export.
ABSENT_FROM_KICAD_LIBRARY = (
    "Fuse.3dshapes/Fuse_1812_4532Metric.step",
    "Fuse.3dshapes/Fuse_Schurter_UMT250.step",
    "Fuse.3dshapes/Fuse_Littelfuse-NANO2-451_453.step",
    "Oscillator.3dshapes/Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm.step",
)

# What kicad-cli prints, and exits zero after, for a 3D model it cannot find.
MISSING_MODEL = re.compile(r"Could not add 3D model for (\S+?)\.?\s*$")
NOT_FOUND = re.compile(r"File not found: (.+?)\s*$")


class ExportFailed(Exception):
    """One board could not be exported as its design stands."""


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tracked_boards(root):
    """{board name: layout path relative to root} for every board design git tracks in the machine's folder."""
    done = subprocess.run(["git", "-C", root, "ls-files", "-z", "--", MACHINE_HARDWARE],
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"export_boards: cannot list the tracked files of {root} with git: {done.stderr.strip()}")
    files = set(f for f in done.stdout.split("\0") if f)
    boards = {}
    for path in sorted(files):
        if not path.endswith(".kicad_pro"):
            continue
        layout = path[:-len(".kicad_pro")] + ".kicad_pcb"
        if layout not in files:
            raise SystemExit(f"export_boards: the board design {path} has no tracked layout beside it ({layout})")
        boards[os.path.basename(path)[:-len(".kicad_pro")]] = layout
    return boards


def outline_of(layout_path):
    """The board outline's extent on its Edge.Cuts layer, (x0, y0, x1, y1) in KiCad mm."""
    with open(layout_path, encoding="utf-8") as handle:
        tree = sexpr.parse(handle.read())[0]
    loops = [loop for loop in board_geometry.edge_loops(tree) if not loop.round]
    if not loops:
        raise ExportFailed(f"{layout_path} draws no outline on Edge.Cuts")
    return tuple(round(v, 4) for v in (min(lp.bounds[0] for lp in loops), min(lp.bounds[1] for lp in loops),
                                       max(lp.bounds[2] for lp in loops), max(lp.bounds[3] for lp in loops)))


def flags(copper):
    return BASE_FLAGS + (COPPER_FLAGS if copper else [])


def missing_models(output):
    """[(reference, model path)] for each 3D model kicad-cli reported it could not find."""
    found = []
    lines = output.splitlines()
    for i, line in enumerate(lines):
        m = MISSING_MODEL.search(line)
        if m:
            path = next((NOT_FOUND.search(x).group(1) for x in lines[i + 1:i + 3] if NOT_FOUND.search(x)), "?")
            found.append((m.group(1), path))
    return found


LIBRARY_VARIABLE = re.compile(r"^[$][{(]KICAD\d*_3DMODEL_DIR[})]/(.+)$")
LIBRARY_FOLDER_VARIABLE = re.compile(r"^KICAD\d*_3DMODEL_DIR$")


def listed_absent(path):
    """The ABSENT_FROM_KICAD_LIBRARY entry a missing model's path names under KiCad's 3D model library, else None.

    Only a path under the library's own variable (as the design names it) or under the library folder
    that variable resolves to in the environment counts; the same file name under the project's own
    folder, or anywhere else, is a missing model like any other.
    """
    normal = path.replace("\\", "/")
    relative = None
    held = LIBRARY_VARIABLE.match(normal)
    if held:
        relative = held.group(1)
    else:
        for key, folder in os.environ.items():
            if LIBRARY_FOLDER_VARIABLE.match(key) and folder:
                prefix = folder.replace("\\", "/").rstrip("/") + "/"
                if normal.startswith(prefix):
                    relative = normal[len(prefix):]
                    break
    return relative if relative in ABSENT_FROM_KICAD_LIBRARY else None


def _remove(*paths):
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def export(cli, version, root, out, name, layout, copper):
    """Export one board and write its record; returns the record."""
    src = os.path.join(root, layout)
    glb = os.path.join(out, name + ".glb")
    record_path = os.path.join(out, name + ".json")
    # an earlier export is never left to stand for a design that did not export
    _remove(glb, record_path)
    digest = sha256_of(src)
    use = flags(copper and name in WITH_COPPER)
    # kicad-cli writes temporary files of fixed names in its working folder and beside its output, so
    # each export runs and writes in a folder of its own and the result is moved into place
    with tempfile.TemporaryDirectory(prefix="twin-export-") as work:
        written = os.path.join(work, name + ".glb")
        command = [cli, "pcb", "export", "glb", *use, "--output", written, src]
        run = ["nice", "-n", "10", *command] if shutil.which("nice") else command
        done = subprocess.run(run, capture_output=True, text=True, cwd=work)
        said = done.stdout + done.stderr
        found_missing = missing_models(said)
        missing = [(ref, path) for ref, path in found_missing if listed_absent(path) is None]
        absent = sorted({listed_absent(path) for _, path in found_missing} - {None})
        if done.returncode != 0 or not os.path.exists(written) or missing:
            if missing:
                raise ExportFailed(
                    f"{name}: KiCad could not find {len(missing)} 3D model(s) the design names: "
                    + "; ".join(f"{ref} {path}" for ref, path in missing)
                    + ". Install KiCad's 3D model library at the KiCad version in use, or correct the model path "
                    f"in the design, then run `{TASK}`")
            raise ExportFailed(f"{name}: kicad-cli failed (exit {done.returncode}): {said.strip()[-2000:]}")
        shutil.move(written, glb)
    record = {
        "board": name,
        "kicad_pcb": layout,
        "kicad_pcb_sha256": digest,
        "outline_mm": list(outline_of(src)),
        "command": ["kicad-cli", *command[1:-3], "--output", name + ".glb", layout],
        "kicad_cli_version": version,
        "glb_sha256": sha256_of(glb),
        "absent_library_models": absent,
    }
    with open(record_path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1)
        handle.write("\n")
    return record, os.path.getsize(glb)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export the committed board designs for the machine twin.")
    parser.add_argument("--root", default=REPO, help="the repository whose tracked designs are exported")
    parser.add_argument("--out", default=None, help=f"where the exports go (default: <root>/{DEFAULT_OUT})")
    parser.add_argument("--kicad-cli", default=os.environ.get("KICAD_CLI", "kicad-cli"),
                        help="kicad-cli, 10.0 or newer (default: $KICAD_CLI, else kicad-cli on PATH)")
    parser.add_argument("--no-copper", action="store_true", help="leave out tracks and zones on every board")
    parser.add_argument("boards", nargs="*", help="export only these boards")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    out = os.path.abspath(args.out or os.path.join(root, DEFAULT_OUT))
    try:
        version = tools.require_kicad(args.kicad_cli)
    except tools.CannotRun as error:
        tools.stop(error)
        return 2
    boards = tracked_boards(root)
    if not boards:
        print(f"export_boards: no board design is tracked under {MACHINE_HARDWARE} in {root}", file=sys.stderr)
        return 1
    names = args.boards or sorted(boards)
    unknown = [n for n in names if n not in boards]
    if unknown:
        print(f"export_boards: unknown board(s) {', '.join(unknown)}: one of {', '.join(sorted(boards))}",
              file=sys.stderr)
        return 1
    os.makedirs(out, exist_ok=True)
    failed = []

    def one(name):
        try:
            return name, export(args.kicad_cli, version, root, out, name, boards[name], not args.no_copper), None
        except ExportFailed as error:
            return name, None, str(error)

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
        for name, done, error in pool.map(one, names):
            if error:
                print(f"EXPORT FAILED: {error}", file=sys.stderr)
                failed.append(name)
                continue
            record, size = done
            print(f"{name}: {size / 1e6:.1f} MB  {os.path.relpath(os.path.join(out, name + '.glb'), root)}  "
                  f"layout sha256 {record['kicad_pcb_sha256'][:12]}  kicad-cli {version}")
            for entry in record["absent_library_models"]:
                print(f"{name}: model not in KiCad's library, listed: {entry}")
    if failed:
        print(f"EXPORT FAILED FOR: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
