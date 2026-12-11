"""Tests of the boards in the model: exported from their committed designs, and refused when missing or mismatched.

Each test exports synthetic board designs from a temporary git repository with
the shipped command (`python3 twin/model/export_boards.py`) and builds the boards
module with the shipped build command (`--only boards`). The repository's real
designs are never read. Needs Blender (BLENDER) and kicad-cli (KICAD_CLI).
"""

import hashlib
import json
import os
import shutil
import stat
import sys
import unittest

import twin_fixtures as fx

sys.path.insert(0, fx.MODEL)
import export_boards  # noqa: E402

TASK = "task twin:boards"


UNIT_READS = {
    "paths": ["hardware/proof/gate-proof/gate-proof.kicad_pro", "twin/model/build.py", "twin/model/export_boards.py", "twin/model/common.py"],
    "tools": ["python", "git", "kicad", "blender"],
}


def setUpModule():
    fx.require_blender()
    fx.require_kicad()


def tearDownModule():
    fx.cleanup()


def exported_repo():
    """A synthetic repository and a folder of its exported boards."""
    repo = fx.synthetic_repo()
    boards = fx.scratch("twin-boards-")
    done = fx.export(repo, boards)
    if done.returncode != 0:
        raise AssertionError(f"the synthetic boards did not export: {done.stdout}{done.stderr}")
    return repo, boards


def build_boards(repo, boards):
    out = fx.scratch("twin-out-")
    return fx.build(out, boards, repo, "--only", "boards"), out


class TheExportComesFromTheCommittedDesign(unittest.TestCase):

    def test_each_tracked_board_is_exported_with_a_record_of_its_design(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        self.assertEqual(sorted(os.listdir(boards)), ["heater-wall-board.glb", "heater-wall-board.json",
                                                      "main-board.glb", "main-board.json"])
        for name in (fx.MAIN, fx.WALL):
            with open(os.path.join(boards, name + ".json"), encoding="utf-8") as handle:
                record = json.load(handle)
            layout = f"hardware/sunbeam-em7000/{name}/{name}.kicad_pcb"
            self.assertEqual(record["kicad_pcb"], layout)
            with open(os.path.join(repo, layout), "rb") as handle:
                self.assertEqual(record["kicad_pcb_sha256"], hashlib.sha256(handle.read()).hexdigest())
            self.assertEqual(tuple(record["outline_mm"]), fx.OUTLINES[name])
            self.assertRegex(record["kicad_cli_version"], r"^\d+\.\d+")
            self.assertEqual(record["command"][:4], ["kicad-cli", "pcb", "export", "glb"])
            fx.glb_json(os.path.join(boards, name + ".glb"))

    def test_an_untracked_design_is_not_a_board(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo = fx.synthetic_repo()
        folder = os.path.join(repo, "hardware", "sunbeam-em7000", "loose-board")
        os.makedirs(folder)
        for suffix in (".kicad_pro", ".kicad_pcb"):
            shutil.copy(os.path.join(repo, "hardware", "sunbeam-em7000", fx.MAIN, fx.MAIN + suffix),
                        os.path.join(folder, "loose-board" + suffix))
        boards = fx.scratch("twin-boards-")
        done = fx.export(repo, boards)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("loose-board.glb", os.listdir(boards))

    def test_a_changed_design_regenerated_is_carried_into_the_model(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        before, out = build_boards(repo, boards)
        self.assertEqual(before.returncode, 0, before.stdout[-2000:] + before.stderr[-2000:])
        gltf, _ = fx.glb_json(os.path.join(out, "machine.glb"))
        vertices_before = fx.subtree_vertices(gltf, "board_main")
        # the design gains four parts and is committed; the boards are exported again
        x0, y0 = fx.OUTLINES[fx.MAIN][:2]
        items = [fx.part("R1", x0 + 10, y0 + 10)] + [fx.part(f"R{i}", x0 + 20 + 10 * i, y0 + 40) for i in range(2, 6)]
        layout = fx.write_board(repo, fx.MAIN, items)
        again = fx.export(repo, boards)
        self.assertEqual(again.returncode, 0, again.stderr)
        after, out = build_boards(repo, boards)
        self.assertEqual(after.returncode, 0, after.stdout[-2000:] + after.stderr[-2000:])
        gltf, _ = fx.glb_json(os.path.join(out, "machine.glb"))
        self.assertGreater(fx.subtree_vertices(gltf, "board_main"), vertices_before)
        with open(layout, "rb") as handle:
            self.assertEqual(fx.node_extras(gltf, "board_main")["design_sha256"], hashlib.sha256(handle.read()).hexdigest())
        self.assertEqual(fx.node_extras(gltf, "board_main")["placement"], "record")
        self.assertEqual(fx.node_extras(gltf, "board_heater_wall")["placement"], "estimate")


class AMissingOrMismatchedBoardFailsTheBuild(unittest.TestCase):

    def assert_fails_naming(self, done, out, board, *said):
        self.assertEqual(done.returncode, 1, done.stdout[-2000:] + done.stderr[-2000:])
        text = done.stdout + done.stderr
        self.assertIn("BUILD FAILED IN: boards", text)
        self.assertIn(f"{board}:", text)
        for words in said:
            self.assertIn(words, text)
        self.assertEqual(os.listdir(out), [])

    def test_an_absent_export_fails_naming_the_board_and_the_command(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        os.remove(os.path.join(boards, fx.WALL + ".glb"))
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, fx.WALL, "no export of the committed design", f"run `{TASK}`")

    def test_an_export_whose_size_differs_from_the_outline_fails_naming_the_board_and_the_command(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        shutil.copy(os.path.join(boards, fx.WALL + ".glb"), os.path.join(boards, fx.MAIN + ".glb"))
        # the record is brought up to the swapped file, so only the outline can tell it
        record_path = os.path.join(boards, fx.MAIN + ".json")
        with open(record_path, encoding="utf-8") as handle:
            record = json.load(handle)
        record["glb_sha256"] = hashlib.sha256(open(os.path.join(boards, fx.MAIN + ".glb"), "rb").read()).hexdigest()
        with open(record_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, fx.MAIN, "the exported board is 45.00 x 75.00 mm, its design's outline "
                                 "131.00 x 125.60 mm", f"run `{TASK}`")

    def test_a_design_changed_since_its_export_fails_naming_the_board_and_the_command(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        # same outline, one more part: only the design's content tells it from the export
        x0, y0 = fx.OUTLINES[fx.WALL][:2]
        fx.write_board(repo, fx.WALL, [fx.part("R1", x0 + 10, y0 + 10), fx.part("R2", x0 + 20, y0 + 30)])
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, fx.WALL, "the committed design differs from the one exported",
                                 f"run `{TASK}`")

    def test_a_three_d_model_the_design_names_and_kicad_cannot_find_fails(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        x0, y0 = fx.OUTLINES[fx.WALL][:2]
        fx.write_board(repo, fx.WALL, [fx.part("R1", x0 + 10, y0 + 10),
                                       fx.part("U7", x0 + 20, y0 + 30, model="${KIPRJMOD}/models/no_such_part.step")])
        done = fx.export(repo, boards)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"EXPORT FAILED: {fx.WALL}: KiCad could not find 1 3D model(s) the design names: U7", done.stderr)
        self.assertIn("no_such_part.step", done.stderr)
        self.assertIn(f"run `{TASK}`", done.stderr)
        # the board's earlier export is not left to stand for the design, so the build refuses it too
        self.assertNotIn(fx.WALL + ".glb", os.listdir(boards))
        self.assertIn(fx.MAIN + ".glb", os.listdir(boards))
        built, out = build_boards(repo, boards)
        self.assert_fails_naming(built, out, fx.WALL, "no export of the committed design", f"run `{TASK}`")

    def test_an_export_file_swapped_for_another_boards_fails_naming_the_board_and_the_command(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        with open(os.path.join(boards, fx.MAIN + ".json"), encoding="utf-8") as handle:
            record = json.load(handle)
        self.assertEqual(record["glb_sha256"], hashlib.sha256(open(os.path.join(boards, fx.MAIN + ".glb"), "rb").read()).hexdigest())
        shutil.copy(os.path.join(boards, fx.WALL + ".glb"), os.path.join(boards, fx.MAIN + ".glb"))
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, fx.MAIN, "is not the file its record describes", f"run `{TASK}`")

    def test_a_model_kicad_s_library_does_not_hold_passes_and_is_recorded_and_any_other_missing_one_fails(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        x0, y0 = fx.OUTLINES[fx.WALL][:2]
        listed = "Fuse.3dshapes/Fuse_Schurter_UMT250.step"
        self.assertIn(listed, export_boards.ABSENT_FROM_KICAD_LIBRARY)
        library = "${KICAD10_3DMODEL_DIR}/" + listed
        fx.write_board(repo, fx.WALL, [fx.part("R1", x0 + 10, y0 + 10),
                                       fx.part("F1", x0 + 20, y0 + 30, model=library)])
        done = fx.export(repo, boards, fx.WALL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(os.path.join(boards, fx.WALL + ".json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["absent_library_models"], [listed])
        with open(os.path.join(boards, fx.MAIN + ".json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["absent_library_models"], [])
        self.assertIn(listed, done.stdout)
        # a missing model that is not listed still fails, with the listed one beside it
        fx.write_board(repo, fx.WALL, [fx.part("F1", x0 + 20, y0 + 30, model=library),
                                       fx.part("U7", x0 + 10, y0 + 10, model="${KIPRJMOD}/models/Fuse.3dshapes/Other.step")])
        done = fx.export(repo, boards, fx.WALL)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("could not find 1 3D model(s)", done.stderr)
        self.assertIn("U7", done.stderr)
        self.assertNotIn("F1 ", done.stderr.split("EXPORT FAILED FOR")[0])

    def test_a_record_naming_a_model_the_exporter_does_not_list_fails_the_build_naming_the_board(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        record_path = os.path.join(boards, fx.WALL + ".json")
        with open(record_path, encoding="utf-8") as handle:
            record = json.load(handle)
        self.assertEqual(record["absent_library_models"], [])
        record["absent_library_models"] = ["Fuse.3dshapes/Not_Listed.step"]
        with open(record_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, fx.WALL, "names a model the exporter does not list as absent",
                                 "Fuse.3dshapes/Not_Listed.step", f"run `{TASK}`")
        record["absent_library_models"] = [export_boards.ABSENT_FROM_KICAD_LIBRARY[0]]
        with open(record_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        done, _ = build_boards(repo, boards)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])

    def test_a_listed_model_named_under_the_projects_own_folder_still_fails(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        x0, y0 = fx.OUTLINES[fx.WALL][:2]
        listed = "Fuse.3dshapes/Fuse_Schurter_UMT250.step"
        fx.write_board(repo, fx.WALL, [fx.part("F1", x0 + 20, y0 + 30, model="${KIPRJMOD}/models/" + listed)])
        done = fx.export(repo, boards, fx.WALL)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("could not find 1 3D model(s)", done.stderr)
        self.assertIn("F1 ", done.stderr)
        self.assertNotIn(fx.WALL + ".glb", os.listdir(boards))

    def test_listed_absent_matches_only_the_library_variable_or_its_resolved_folder(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        listed = "Fuse.3dshapes/Fuse_Schurter_UMT250.step"
        saved = dict(os.environ)
        try:
            for key in [k for k in os.environ if k.startswith("KICAD")]:
                del os.environ[key]
            self.assertEqual(export_boards.listed_absent("${KICAD10_3DMODEL_DIR}/" + listed), listed)
            self.assertEqual(export_boards.listed_absent("${KICAD9_3DMODEL_DIR}\\" + listed.replace("/", "\\")), listed)
            for other in ("${KIPRJMOD}/models/" + listed, "/work/models/" + listed, "/lib/3d/" + listed, listed,
                          "${KICAD10_3DMODEL_DIR}/Fuse.3dshapes/Other.step"):
                self.assertIsNone(export_boards.listed_absent(other), other)
            os.environ["KICAD10_3DMODEL_DIR"] = "/lib/3d/"
            self.assertEqual(export_boards.listed_absent("/lib/3d/" + listed), listed)
            self.assertIsNone(export_boards.listed_absent("/lib/3dx/" + listed))
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def test_a_tracked_board_the_twin_cannot_place_fails_naming_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo, boards = exported_repo()
        fx.write_board(repo, "display-board", [fx.part("R1", 10, 10)], box=(0, 0, 40, 30))
        self.assertEqual(fx.export(repo, boards).returncode, 0)
        done, out = build_boards(repo, boards)
        self.assert_fails_naming(done, out, "display-board", "the twin has no mounted position for this board")

    def test_a_missing_kicad_stops_the_export_with_cannot_run(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo = fx.synthetic_repo()
        boards = fx.scratch("twin-boards-")
        done = fx.run([fx.sys.executable, fx.EXPORT, "--root", repo, "--out", boards,
                       "--kicad-cli", os.path.join(boards, "no-kicad-cli-here")])
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.startswith("CANNOT RUN | kicad-cli was not found"), done.stderr)
        self.assertEqual(os.listdir(boards), [])

    def test_a_too_old_kicad_stops_the_export_with_cannot_run(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C2: The boards in the model are exported from their committed designs and a missing or mismatched board fails the build
        repo = fx.synthetic_repo()
        boards = fx.scratch("twin-boards-")
        old = os.path.join(fx.scratch("twin-old-"), "kicad-cli")
        with open(old, "w") as handle:
            handle.write("#!/bin/sh\necho '9.0.4'\n")
        os.chmod(old, os.stat(old).st_mode | stat.S_IEXEC)
        done = fx.run([fx.sys.executable, fx.EXPORT, "--root", repo, "--out", boards, "--kicad-cli", old])
        self.assertEqual(done.returncode, 2)
        self.assertIn("CANNOT RUN | kicad-cli at", done.stderr)
        self.assertIn("older than the 10.0", done.stderr)


if __name__ == "__main__":
    unittest.main()
