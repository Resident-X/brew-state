"""Tests of the one command that builds the machine model: outputs, failures, the body check and the contract.

Each test runs the shipped command (`python3 twin/model/build.py`, which runs
Blender headless) into a temporary folder, on boards exported from synthetic
designs in a temporary repository. Needs Blender (BLENDER) and kicad-cli (KICAD_CLI).
"""

import ast
import json
import os
import stat
import subprocess
import sys
import unittest

import twin_fixtures as fx

#: Makers' names that must appear nowhere on the model: the machine's maker among them.
MAKERS = ("sunbeam", "breville", "delonghi", "de'longhi", "gaggia", "rancilio", "lelit", "krups", "philips")

STATE = {}


UNIT_READS = {
    "paths": ["hardware/proof/gate-proof/gate-proof.kicad_pro", "twin/model/build.py", "twin/model/export_boards.py", "twin/model/common.py", "twin/README.md"],
    "tools": ["python", "git", "kicad", "blender"],
}


def setUpModule():
    fx.require_blender()
    fx.require_kicad()
    repo = fx.synthetic_repo()
    boards = fx.scratch("twin-boards-")
    exported = fx.export(repo, boards)
    if exported.returncode != 0:
        raise AssertionError(f"the synthetic boards did not export: {exported.stdout}{exported.stderr}")
    out = fx.scratch("twin-out-")
    built = fx.build(out, boards, repo)
    STATE.update(repo=repo, boards=boards, out=out, built=built)


def tearDownModule():
    fx.cleanup()


def contract_from_source():
    """common.CONTRACT read from the file as it stands, without Blender."""
    with open(fx.COMMON, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "CONTRACT" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("common.py assigns no CONTRACT literal")


def seeded_build(**modules):
    """A build of the real modules with these extra modules added, into a fresh folder."""
    out = fx.scratch("twin-out-")
    return fx.build(out, STATE["boards"], STATE["repo"], "--extra", fx.module_folder(**modules)), out


def readme_text():
    with open(os.path.join(fx.REPO, "twin", "README.md"), encoding="utf-8") as handle:
        return handle.read()


class TheReadmeRestatesTheCodeItDescribes(unittest.TestCase):

    def test_the_readme_names_every_contract_input_kind_and_every_listed_absent_model(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C10: The twin's readme tells a later increment how to connect a state source and a panel input
        sys.path.insert(0, fx.MODEL)
        import export_boards
        text = readme_text()
        contract = contract_from_source()
        for name in contract["inputs"]:
            self.assertIn(f"`{name}`", text, f"the readme does not list the input {name}")
        for kind in contract["kinds"]:
            self.assertIn(f"`{kind}`", text, f"the readme does not describe the kind {kind}")
        for model in export_boards.ABSENT_FROM_KICAD_LIBRARY:
            self.assertIn(f"`{model}`", text, f"the readme does not list the absent model {model}")


class TheCommandBuildsOneModelAndAManifest(unittest.TestCase):

    def test_a_clean_build_writes_the_model_and_the_manifest(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        built = STATE["built"]
        self.assertEqual(built.returncode, 0, built.stdout[-3000:] + built.stderr[-3000:])
        self.assertIn("BUILD OK", built.stdout)
        out = STATE["out"]
        self.assertEqual(sorted(os.listdir(out)), ["machine.glb", "manifest.json"])
        gltf, _ = fx.glb_json(os.path.join(out, "machine.glb"))
        self.assertIn("KHR_draco_mesh_compression", gltf.get("extensionsRequired", []))
        with open(os.path.join(out, "manifest.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertGreater(len(manifest["nodes"]), 50)
        # every part module contributed its entries
        names = {e["name"] for e in manifest["nodes"]}
        for expected in ("tank_water", "gauge_brew_needle", "board_main", "board_heater_wall"):
            self.assertTrue(any(n.startswith(expected) for n in names), expected)

    def test_the_model_file_loads_and_holds_every_manifest_name(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        glb = os.path.join(STATE["out"], "machine.glb")
        script = ("import bpy, sys\n"
                  "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                  f"bpy.ops.import_scene.gltf(filepath={glb!r})\n"
                  "print('LOADED', len([o for o in bpy.data.objects if o.type == 'MESH']))\n"
                  "print('NAMES', '|'.join(o.name for o in bpy.data.objects))\n")
        done = fx.run([fx.BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", script])
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        loaded = [line for line in done.stdout.splitlines() if line.startswith("LOADED ")]
        self.assertTrue(loaded and int(loaded[0].split()[1]) > 100, done.stdout[-2000:])
        names = set(next(line for line in done.stdout.splitlines() if line.startswith("NAMES ")).split(" ", 1)[1].split("|"))
        with open(os.path.join(STATE["out"], "manifest.json"), encoding="utf-8") as handle:
            wanted = {e["name"] for e in json.load(handle)["nodes"]}
        self.assertEqual(wanted - names, set())

    def test_the_model_carries_the_badge_and_the_mark_and_no_maker(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        gltf, text = fx.glb_json(os.path.join(STATE["out"], "machine.glb"))
        self.assertEqual(fx.node_extras(gltf, "brand_text").get("text"), "brew-state")
        logo = [n for n in gltf["nodes"] if n.get("name", "").startswith("back_logo")]
        self.assertGreaterEqual(len(logo), 2, "the back panel's Staircase mark is missing")
        self.assertTrue(any("mesh" in n for n in logo))
        words = [n["extras"]["text"] for n in gltf["nodes"] if "text" in n.get("extras", {})]
        self.assertGreater(len(words), 10)
        lowered = text.lower()
        for maker in MAKERS:
            self.assertNotIn(maker, lowered, f"the model names the maker {maker!r}")

    def test_the_outputs_are_not_tracked(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        for path in ("twin/web/assets/machine.glb", "twin/web/assets/manifest.json",
                     "twin/web/assets/boards/main-board.glb", "twin/web/assets/boards/main-board.json"):
            done = subprocess.run(["git", "-C", fx.REPO, "check-ignore", "-q", path])
            self.assertEqual(done.returncode, 0, f"{path} is not ignored by git")


class AFailingModuleFailsTheCommandNamingIt(unittest.TestCase):

    def test_a_module_that_raises_fails_the_build_naming_it_and_leaves_no_outputs(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        out = fx.scratch("twin-out-")
        for name in ("machine.glb", "manifest.json"):
            with open(os.path.join(out, name), "w") as handle:
                handle.write("from an earlier build")
        modules = fx.module_folder(seeded_failure="def build(collection):\n    raise ValueError('seeded')\n")
        done = fx.build(out, STATE["boards"], STATE["repo"], "--extra", modules)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("BUILD FAILED IN: seeded_failure", done.stdout)
        self.assertIn("ValueError: seeded", done.stderr + done.stdout)
        self.assertEqual(os.listdir(out), [], "a failed build left outputs that look valid")

    def test_a_module_that_cannot_import_fails_the_build_naming_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        done, out = seeded_build(seeded_syntax="def build(collection)\n    return []\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("BUILD FAILED IN: seeded_syntax", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_a_partial_build_without_an_explicit_out_is_refused_and_writes_nothing(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        default = os.path.join(fx.REPO, "twin", "web", "assets")
        before = sorted(os.listdir(default)) if os.path.isdir(default) else None
        done = fx.run([sys.executable, fx.BUILD, "--blender", fx.BLENDER, "--boards", STATE["boards"],
                       "--root", STATE["repo"], "--only", "boards"])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("--only builds a partial model", done.stderr)
        self.assertIn("explicit --out", done.stderr)
        self.assertEqual(before, sorted(os.listdir(default)) if os.path.isdir(default) else None)
        # with an explicit --out the partial build is allowed
        out = fx.scratch("twin-out-")
        self.assertEqual(fx.build(out, STATE["boards"], STATE["repo"], "--only", "boards").returncode, 0)

    def test_a_missing_blender_stops_with_cannot_run(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        out = fx.scratch("twin-out-")
        done = fx.build(out, STATE["boards"], STATE["repo"], blender=os.path.join(out, "no-blender-here"))
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.startswith("CANNOT RUN | Blender was not found"), done.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_a_too_old_blender_stops_with_cannot_run(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C1: One command builds the machine model from scripts into one glTF file and a manifest of its parts
        folder = fx.scratch("twin-old-")
        old = os.path.join(folder, "blender")
        with open(old, "w") as handle:
            handle.write("#!/bin/sh\necho 'Blender 4.2.0'\n")
        os.chmod(old, os.stat(old).st_mode | stat.S_IEXEC)
        done = fx.build(folder, STATE["boards"], STATE["repo"], blender=old)
        self.assertEqual(done.returncode, 2)
        self.assertIn("CANNOT RUN | Blender at", done.stderr)
        self.assertIn("older than the 5.3", done.stderr)


class APartOutsideTheBodyOrAMissingObjectFailsTheBuild(unittest.TestCase):

    def test_a_run_outside_the_body_fails_the_build_naming_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        source = ("import internals\n"
                  "def build(collection):\n"
                  "    # a tube from the slot behind the splash-back out through the right cheek\n"
                  "    internals._tube('seeded_run_through_the_cheek', [(0.0, 0.05, 0.10), (0.30, 0.05, 0.10)],\n"
                  "                    0.003, collection, 'silicone_tube')\n"
                  "    return []\n")
        done, out = seeded_build(seeded_outside=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("OUTSIDE BODY: seeded_run_through_the_cheek", done.stdout)
        self.assertIn("BUILD FAILED IN: seeded_outside", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_a_run_inside_the_body_passes_the_same_check(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        source = ("import internals\n"
                  "def build(collection):\n"
                  "    internals._tube('seeded_run_in_the_slot', [(0.0, 0.05, 0.10), (0.05, 0.05, 0.10)],\n"
                  "                    0.003, collection, 'silicone_tube')\n"
                  "    return []\n")
        done, _ = seeded_build(seeded_inside=source)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])

    def test_the_build_checks_a_seeded_module_that_never_calls_the_body_check(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        source = ("import internals\n"
                  "def build(collection):\n"
                  "    internals._tube('seeded_unchecked_run', [(0.0, 0.05, 0.10), (0.30, 0.05, 0.10)],\n"
                  "                    0.003, collection, 'silicone_tube')\n"
                  "    return []\n")
        done, out = seeded_build(seeded_unchecked=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("OUTSIDE BODY: seeded_unchecked_run", done.stdout)
        self.assertIn("PARTS LEAVE THE BODY IN: seeded_unchecked", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_the_build_checks_a_solid_part_a_seeded_module_leaves_outside(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        source = ("import bpy\n"
                  "def build(collection):\n"
                  "    bpy.ops.mesh.primitive_cube_add(size=0.05, location=(0.5, 0.0, 0.2))\n"
                  "    cube = bpy.context.object\n"
                  "    cube.name = 'seeded_block_outside'\n"
                  "    for c in list(cube.users_collection):\n"
                  "        c.objects.unlink(cube)\n"
                  "    collection.objects.link(cube)\n"
                  "    return []\n")
        done, out = seeded_build(seeded_block=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("OUTSIDE BODY: seeded_block_outside", done.stdout)
        self.assertIn("PARTS LEAVE THE BODY IN: seeded_block", done.stdout)

    def test_the_real_inside_parts_and_boards_modules_are_under_the_build_s_check(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        # a seeded module, built after them, displaces one real part of each out through the right cheek
        source = ("import bpy\n"
                  "def build(collection):\n"
                  "    for name in ('earth_stud', 'board_main'):\n"
                  "        bpy.data.objects[name].location.x += 1.0\n"
                  "    return []\n")
        done, out = seeded_build(seeded_displace=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("OUTSIDE BODY: earth_stud", done.stdout)
        self.assertIn("PARTS LEAVE THE BODY IN: internals", done.stdout)
        self.assertIn("PARTS LEAVE THE BODY IN: boards", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_a_manifest_name_with_no_object_fails_the_build_naming_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        source = ("def build(collection):\n"
                  "    return [{'name': 'seeded_part_the_model_lacks', 'kind': 'internal', 'label': 'nothing'}]\n")
        done, out = seeded_build(seeded_manifest=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("MANIFEST NAMES WITHOUT AN OBJECT: seeded_part_the_model_lacks", done.stdout)
        self.assertIn("BUILD FAILED IN: manifest", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_the_inside_parts_and_boards_take_the_body_from_the_outside_module_only(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C3: The build fails when a part inside the casing leaves the body or the manifest names a part the model lacks
        # an outside module that cannot load takes the inside parts and the boards down with it
        done, out = seeded_build(exterior="raise ImportError('seeded: the outside module cannot load')\n")
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        for module in ("exterior", "internals", "boards"):
            self.assertIn(f"MODULE FAILED: {module}", done.stdout)
        self.assertEqual(os.listdir(out), [])


class TheManifestHoldsToTheContract(unittest.TestCase):

    def test_the_manifest_carries_the_contract_and_every_entry_is_within_it(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
        with open(os.path.join(STATE["out"], "manifest.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        contract = contract_from_source()
        self.assertEqual(manifest["contract"], contract)
        self.assertEqual(set(contract["inputs"].values()), set(contract["classes"]))
        self.assertEqual(set(contract["classes"]),
                         {"measured", "delivery", "anticipated", "commanded", "estimated", "driven"})
        kinds = {e["kind"] for e in manifest["nodes"]}
        self.assertEqual(kinds, set(contract["kinds"]), "every kind of the contract is used by the model")
        for entry in manifest["nodes"]:
            named = [entry[f] for f in ("input", "rate") if f in entry]
            named += [x for f in ("when", "unless", "inputs") for x in entry.get(f, [])]
            for name in named:
                self.assertIn(name, contract["inputs"], f"{entry['name']} binds {name}")
            if "control" in entry:
                self.assertIn(entry["control"], contract["controls"])
        # the parts the viewer moves or lights, each with its input
        by_kind = {}
        for entry in manifest["nodes"]:
            by_kind.setdefault(entry["kind"], []).append(entry)
        self.assertEqual({e["input"] for e in by_kind["needle"]}, {"gauge.brew", "gauge.milk"})
        self.assertEqual({e["control"] for e in by_kind["button"] + by_kind["knob"]}, set(contract["controls"]))
        self.assertEqual({e["input"] for e in by_kind["level"]}, {"switch.tank_low"})
        self.assertEqual({e["input"] for e in by_kind["heat"]}, {"temperature.coffee", "temperature.steam"})
        self.assertTrue(all(e["when"] for e in by_kind["flow"] + by_kind["stream"] + by_kind["vibrate"]))

    def test_an_entry_binding_an_input_the_contract_lacks_fails_the_build(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
        source = ("import common\n"
                  "def build(collection):\n"
                  "    common.empty('seeded_water', (0, 0, 0.1), collection)\n"
                  "    return [{'name': 'seeded_water', 'kind': 'level', 'input': 'level.true_water',\n"
                  "             'axis': 'y', 'low_scale': 0.1}]\n")
        done, out = seeded_build(seeded_unknowable=source)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertIn("MANIFEST ENTRY OUTSIDE THE CONTRACT, from seeded_unknowable: 'seeded_water': "
                      "input 'level.true_water' is not an input the contract lists", done.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_an_entry_of_a_kind_the_contract_lacks_fails_the_build(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
        source = ("import common\n"
                  "def build(collection):\n"
                  "    common.empty('seeded_wand', (0, 0, 0.1), collection)\n"
                  "    return [{'name': 'seeded_wand', 'kind': 'swivel', 'control': 'wand_angle'}]\n")
        done, _ = seeded_build(seeded_kind=source)
        self.assertEqual(done.returncode, 1)
        self.assertIn("kind 'swivel' is not one of the contract's kinds", done.stdout)
        self.assertIn("control 'wand_angle' is not a control the contract lists", done.stdout)


if __name__ == "__main__":
    unittest.main()
