#!/usr/bin/env python3
"""The 3D picture commands' board reading, model injection and vendor-model alignment, on synthetic text."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_models_3d as bm  # noqa: E402
import fetch_3d_models as fm  # noqa: E402
import render_board_3d as rb  # noqa: E402
import render_fallback_models as ff  # noqa: E402
import board_collisions_3d as bc  # noqa: E402

BOARD = '''(kicad_pcb
\t(version 20240108)
\t(footprint "lib:Part_A"
\t\t(layer "F.Cu")
\t\t(at 10 20 90)
\t\t(property "Reference" "U1" (at 0 0 0) (layer "F.SilkS"))
\t\t(property "LCSC" "C12345" (at 0 0 0) (layer "F.Fab"))
\t\t(pad "1" smd rect (at -1 0) (size 1 1) (layers "F.Cu"))
\t\t(pad "2" smd rect (at 1 0) (size 1 1) (layers "F.Cu"))
\t)
\t(footprint "lib:Stock"
\t\t(layer "F.Cu")
\t\t(at 0 0)
\t\t(property "Reference" "R1" (at 0 0 0) (layer "F.SilkS"))
\t\t(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))
\t\t(model "${KICAD10_3DMODEL_DIR}/x.step"
\t\t\t(offset (xyz 0 0 0))
\t\t)
\t)
\t(footprint "lib:TestPoint_Pad"
\t\t(layer "B.Cu")
\t\t(at 5 5)
\t\t(property "Reference" "TP1" (at 0 0 0) (layer "F.SilkS"))
\t\t(pad "1" smd circle (at 0 0) (size 1 1) (layers "B.Cu"))
\t)
)
'''


UNIT_READS = {
    "paths": [
        "hardware/tools/",
    ],
    "tools": [
        "python",
    ],
}


class BoardReading(unittest.TestCase):
    def test_reads_lcsc_reference_pads_and_existing_model(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        fps = bm.read_footprints(BOARD)
        self.assertEqual([f.reference for f in fps], ["U1", "R1", "TP1"])
        self.assertEqual([f.lcsc for f in fps], ["C12345", "", ""])
        self.assertEqual([f.has_model for f in fps], [False, True, False])
        self.assertEqual([(p.name, p.x) for p in fps[0].pads], [("1", -1.0), ("2", 1.0)])
        self.assertEqual((fps[0].x, fps[0].y, fps[0].rot), (10.0, 20.0, 90.0))
        self.assertEqual([f.has_body for f in fps], [True, True, False])

    def test_injection_adds_a_model_only_where_asked_and_keeps_the_rest(self):
        out = bm.inject_models(BOARD, {0: bm.model_line("/c/a.step", (1, 2, 3), (0, 0, 90))})
        fps = bm.read_footprints(out)
        self.assertEqual([f.has_model for f in fps], [True, True, False])
        self.assertIn('(model "/c/a.step"', out)
        self.assertIn("(xyz 1.0000 2.0000 3.0000)", out)
        self.assertEqual(out.count("(footprint "), 3)
        self.assertEqual(out.count("(") , out.count(")"))
        # the footprints that were not given a block are byte for byte as before
        self.assertEqual(out[fps[1].start:fps[1].end], BOARD[bm.read_footprints(BOARD)[1].start:bm.read_footprints(BOARD)[1].end])

    def test_manifest_blocks_skip_stock_and_bodiless_footprints(self):
        # SOL-BOARD-REVIEW-RENDER-VIEWS.C1: The views are for whoever reviews the layout: a person or an agent session working for the Builder (PER-BUILDER-001) at a bench with freely available software, or an Adopter (PER-ADOPTER-001) running the command on their own board with only what is written, so the images and their index must carry every fact the review needs without the author's context. Build the command among the repository's existing hardware tasks, locating KiCad and the rasteriser and reporting a missing or too-old tool the same way the pre-order check does, each overridable by a path variable as KiCad is, and name it, with the views it produces and the tools it needs with their minimum versions and where to get them, in the method and the hardware readme. The rasteriser is resvg, chosen because it ships as one prebuilt program for each common operating system; the captions also need a monospaced font, which the readme names with where to get it. The command takes the board's layout file, its own project file, each critical class by name, and an output folder; it refuses a board KiCad's lock file shows open in an editor, since the views are drawn from the saved file, and an output folder inside any design's folder or one that already holds files, and resolves class membership by asking KiCad, with the same refusals as the locked-copper check's commands (rules confirmation, copper lock and copper record): an undefined or empty class, or a class list leaving out Mains on a board declaring mains. From those files it writes, as PNG images: an image of each copper, mask, paste, silkscreen and edge layer the board carries, and of every other layer that holds any item, so a keep-out or assembly note drawn on a user layer reaches the review; an assembly view of each side, showing that side's fabrication, silkscreen and courtyard layers over the board edge; for each net in a critical class, that net's copper drawn over a faint image of the whole board, the net's copper taken from a filtered copy of the board holding only that net's tracks, arcs, vias, zones and pads, made from a temporary copy of the whole board whose zones KiCad has refilled and saved first, so a pour is drawn as the whole board's copper leaves it and never refilled into space the filter emptied; a map drawing each critical class in its own colour; a crop around each integrated circuit and the parts on its supply nets; and top, bottom and angled three-dimensional views. An integrated circuit is a footprint whose reference begins with U; its supply nets are the nets on its pads whose pin type is power input or power output; the parts on them are the two-pad parts with both pads on those nets, the decoupling pattern of one rail and one return, each attributed to the one integrated circuit sharing those nets whose nearest pad is closest to the part, so a crop holds a circuit's own decoupling and never another circuit's on a shared rail. An integrated circuit with no pad typed as a power pin still gets its crop, and the index marks that crop as having no supply nets declared; one to which no part is attributed is marked as having no decoupling parts; so a missing decoupling set is never shown as an empty one or as another circuit's. Every image is on a dark background, and every output file has its own name, compared without regard to letter case and including any tile suffix, so no view overwrites another. Nothing the board holds is dropped from a view without a word: each whole-board view is framed on everything its layers hold, the outline and anything beyond it alike; a rule area, which KiCad does not plot, is drawn and named on every two-dimensional view of a layer it is on; a font KiCad substitutes, a fabrication or courtyard layer the board does not carry, and a part drawn in three dimensions without its model are each named in the captions where they bear, in the index and in the command's report. The resolution, tiling and coordinate rules that follow apply to the two-dimensional views; the three-dimensional views are each rendered as one image within the size limit, and their caption states the view direction and the image size instead of a scale and coordinates. The resolution in pixels per millimetre is the stated number of pixels divided by the smaller of the board's own minimum track width and minimum clearance, read from the board's design rules; the method states the formula and that number, three pixels, so that the smallest track and the smallest gap each span at least three pixels; a board whose rules state no minimum track width or no minimum clearance, or state zero or less, fails the command naming the missing figure. Every whole-board view and every crop larger than the size limit is tiled, and every image is kept within the size limit: a long edge of no more than 1568 pixels and no more than 1568 visual patches of 28 by 28 pixels, the standard tier of the vendor's published limits, below which no reviewing model downsamples it; the method states the limit, its source and the date it was read. Each image carries a caption drawn into it stating its layers, its net or class, its scale in pixels per millimetre and the board coordinates in millimetres it covers, and the command writes an index of every image with the same caption fields, and a table of per-net facts: track width range, via count, zones and class; the index and the table are each written as text and as JSON. The board must carry both outer copper layers, both masks, both pastes, both silkscreens and an edge layer holding the outline; a board missing one fails the command with a message naming the layer. Tests on a throwaway proof design built by the tests outside the repository, with an integrated circuit, decoupling parts, two critical classes and a zone whose fill depends on another net's copper, check that every view is written, the three-dimensional views among them within the size limit; that a net's overlay holds that net's copper and no other, its zone drawn with the fill the whole board gives it; that each crop contains its circuit and its decoupling parts and not those of another circuit on the same rail, a circuit with no attributed part is marked, and a circuit with no power-typed pad is marked in the index; that each crop and tile meets the derived resolution and, reduced by the vendor's published rule to the largest size a reviewing model reads without downsampling, is unchanged and so still spans the smallest track width and clearance over at least three pixels; that the index and fact table hold the right facts in both forms; that items beyond the outline, rotated and mirrored items, rule areas, substituted fonts, absent fabrication or courtyard layers, parts without a model and net names differing only in case are each framed, drawn or named as stated; and that an unknown, empty or doubled class, a class list leaving out Mains on a board declaring mains, a missing layer, a board stating no minimum or a zero or non-finite minimum, a board open in an editor, an output folder inside a design's folder or already holding files, a missing or too-old tool and an unreadable board each fail the command with a message naming it. Out of scope: judging the images.
        manifest = {"lib:Part_A|C12345": {"source": "fallback", "file": "fallback/a.step",
                                          "offset": [0, 0, 0], "rotate": [0, 0, 0]},
                    "lib:TestPoint_Pad|": {"source": "none"}}
        blocks, report = rb.model_blocks(BOARD, manifest, "/cache")
        self.assertEqual(sorted(blocks), [0])
        self.assertEqual((report["stock"], report["fallback"], report["none"], report["unlisted"]), (1, 1, 1, []))
        self.assertIn("/cache/fallback/a.step", blocks[0])


class VendorModel(unittest.TestCase):
    def test_model_reference_from_component_answer(self):
        node = '{"attrs":{"c_etype":"outline3D","uuid":"abc","z":"-13.7795"}}'
        answer = {"result": {"packageDetail": {"dataStr": {"shape": ["PAD~x", "SVGNODE~" + node]}}}}
        uuid, z = fm.extract_model_ref(answer)
        self.assertEqual(uuid, "abc")
        self.assertAlmostEqual(z, -3.5, places=2)
        self.assertIsNone(fm.extract_model_ref({"result": {"packageDetail": {"dataStr": {"shape": ["PAD~x"]}}}}))
        self.assertIsNone(fm.extract_model_ref({}))

    def test_alignment_finds_the_turn_and_offset_that_put_pins_on_pads(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        pads = [bm.Pad("1", "thru_hole", 0.0, 0.0, 2, 2, 0), bm.Pad("2", "thru_hole", 0.0, 7.6, 2, 2, 0)]
        # model pins stand along x at 100 and 107.6 (model frame, y up), reaching below the board
        verts = []
        for x in (100.0, 107.6):
            verts += [(x - 0.2, 5.0, -3.0), (x + 0.2, 5.2, -3.0), (x, 5.1, 0.5)]
        placement, note = fm.align_model(pads, verts)
        self.assertIsNotNone(placement, note)
        self.assertEqual(placement["quarter"] % 2, 1)  # a quarter or three-quarter turn, the pins lie along y
        # pins that no turn can bring onto the pads are refused
        far = [(0.0, 0.0, -3.0), (3.0, 0.0, -3.0), (6.0, 0.0, -3.0)]
        placement, note = fm.align_model(pads, far)
        self.assertIsNone(placement)
        self.assertIn("pads", note)


STOCK_MOD = '''(footprint "R_X"
\t(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))
\t(model "${KICAD10_3DMODEL_DIR}/Lib.3dshapes/R_X.step"
\t\t(offset
\t\t\t(xyz 0 0 0)
\t\t)
\t\t(scale
\t\t\t(xyz 1 1 1)
\t\t)
\t\t(rotate
\t\t\t(xyz 0 0 0)
\t\t)
\t)
)
'''


class StockModels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fp_dir = os.path.join(self.tmp.name, "footprints")
        self.model_dir = os.path.join(self.tmp.name, "3dmodels")
        os.makedirs(os.path.join(self.fp_dir, "Lib.pretty"))
        os.makedirs(os.path.join(self.model_dir, "Lib.3dshapes"))
        with open(os.path.join(self.fp_dir, "Lib.pretty", "R_X.kicad_mod"), "w") as handle:
            handle.write(STOCK_MOD)

    def test_a_board_without_the_stock_model_gets_the_librarys_block(self):
        open(os.path.join(self.model_dir, "Lib.3dshapes", "R_X.step"), "w").close()
        block = bm.stock_model_block("Lib:R_X", self.fp_dir, self.model_dir)
        self.assertIn('(model "${KICAD10_3DMODEL_DIR}/Lib.3dshapes/R_X.step"', block)
        self.assertEqual(block.count("("), block.count(")"))
        # it sits as a footprint's last child: two tabs for the model line, deeper for its fields
        self.assertTrue(block.startswith('\t\t(model '))
        self.assertIn("\t\t\t(offset\n\t\t\t\t(xyz 0 0 0)\n\t\t\t)\n", block)
        board = "(kicad_pcb\n\t(footprint \"Lib:R_X\"\n\t\t(layer \"F.Cu\")\n\t\t(at 0 0)\n\t)\n)\n"
        out = bm.inject_models(board, {0: block})
        self.assertTrue(bm.read_footprints(out)[0].has_model)
        self.assertEqual(out.count("("), out.count(")"))

    def test_no_block_for_a_footprint_the_library_lacks_or_whose_model_file_is_missing(self):
        self.assertIsNone(bm.stock_model_block("Lib:R_X", self.fp_dir, self.model_dir))  # step file missing
        self.assertIsNone(bm.stock_model_block("Lib:Nope", self.fp_dir, self.model_dir))
        self.assertIsNone(bm.stock_model_block("main-board:R_X", self.fp_dir, self.model_dir))
        self.assertIsNone(bm.stock_model_block("R_X", self.fp_dir, self.model_dir))
        self.assertIsNone(bm.stock_model_block("Lib:R_X", "", self.model_dir))

    def test_stock_entries_of_the_manifest_are_injected_for_footprints_without_a_model(self):
        manifest = {"lib:Part_A|C12345": {"source": "stock", "block": "\t\t(model \"X\")\n"},
                    "lib:TestPoint_Pad|": {"source": "none"}}
        blocks, report = rb.model_blocks(BOARD, manifest, "/cache")
        self.assertEqual(blocks, {0: "\t\t(model \"X\")\n"})
        self.assertEqual(report["stock"], 2)  # the entry, and the footprint that already carries one


class FallbackModels(unittest.TestCase):
    def wrl(self, name):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, name + ".wrl")
            ff.write_wrl(path, name, ff.PARTS[name]())
            return open(path).read()

    def test_every_part_is_a_coloured_vrml_with_muted_low_gloss_materials(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        for name in ff.PARTS:
            text = self.wrl(name)
            self.assertTrue(text.startswith("#VRML V2.0 utf8"), name)
            self.assertEqual(text.count("{"), text.count("}"), name)
            self.assertEqual(text.count("["), text.count("]"), name)
            colours = re.findall(r"diffuseColor ([\d. ]+)", text)
            self.assertTrue(colours, name)
            for colour in colours:
                r, g, b = (float(v) for v in colour.split())
                self.assertLessEqual(max(r, g, b), 0.7, f"{name}: {colour} is not muted")
                self.assertGreater(max(r, g, b), 0.0, f"{name}: black")
                self.assertLess(max(float(v) for v in re.findall(r"shininess ([\d.]+)", text)), 0.5, name)
            for spec in re.findall(r"specularColor ([\d. ]+)", text):
                self.assertLessEqual(max(float(v) for v in spec.split()), 0.3, name)

    def test_the_part_functions_and_their_material_table_agree(self):
        self.assertTrue(all(m in ff.MATERIALS for build in ff.PARTS.values() for _, _, m in build()))

    def test_writing_is_repeatable(self):
        self.assertEqual(self.wrl("LTV-814S_SMD-4"), self.wrl("LTV-814S_SMD-4"))

    def test_the_reed_body_is_under_the_board_and_its_leads_reach_the_front(self):
        solids = ff.PARTS["REED_PADS_P20.00mm"]()
        glass = [pts for pts, _, m in solids if m == "glass"][0]
        self.assertLess(max(z for _, _, z in glass), -ff.BOARD_THICKNESS)
        tops = [max(z for _, _, z in pts) for pts, _, m in solids if m == "tin"]
        self.assertGreater(max(tops), 0.5)  # a lead end and its solder cone stand above the front surface

    def test_a_convex_solid_is_wound_outward_and_the_y_is_negated(self):
        box = ff.body(0, 2, 10, 12, 0, 1, "body")
        pts = [(x, -y, z) for x, y, z in box[0]]
        centre = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
        for face in ff._outward(pts, box[1]):
            n = [0.0, 0.0, 0.0]
            for k in range(len(face)):
                c = ff._cross(pts[face[k]], pts[face[(k + 1) % len(face)]])
                n = [n[m] + c[m] for m in range(3)]
            mid = [sum(pts[i][m] for i in face) / len(face) for m in range(3)]
            self.assertGreater(sum(n[m] * (mid[m] - centre[m]) for m in range(3)), 0)

    def test_fetch_writes_the_vrml_for_a_named_part_and_a_generic_block_otherwise(self):
        fps = bm.read_footprints(BOARD.replace("lib:Part_A", "main-board:LTV-814S_SMD-4"))
        with tempfile.TemporaryDirectory() as tmp:
            name, how = fm.fallback_model(fps[0], tmp)
            self.assertEqual(name, os.path.join("fallback", "LTV-814S_SMD-4.wrl"))
            self.assertIn("simplified body", how)
            generic = bm.read_footprints(BOARD)[0]
            generic.lib_id = "lib:Unknown_Thing"
            name, how = fm.fallback_model(generic, tmp)
            self.assertTrue(name.endswith("Unknown_Thing.wrl"))
            self.assertIn("generic block", how)
            self.assertTrue(open(os.path.join(tmp, "Unknown_Thing.wrl")).read().startswith("#VRML V2.0"))


class FetchRobustness(unittest.TestCase):
    def test_a_transient_failure_is_retried_and_a_404_is_not(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        calls = []

        class Answer:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"ok"

        def flaky(request, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.URLError("reset")
            return Answer()

        with mock.patch.object(fm.urllib.request, "urlopen", flaky), mock.patch.object(fm.time, "sleep"):
            self.assertEqual(fm.http_get("https://x"), b"ok")
        self.assertEqual(len(calls), 3)
        calls.clear()

        def missing(request, timeout):
            calls.append(1)
            raise urllib.error.HTTPError("https://x", 404, "nf", {}, None)

        with mock.patch.object(fm.urllib.request, "urlopen", missing), mock.patch.object(fm.time, "sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                fm.http_get("https://x")
        self.assertEqual(len(calls), 1)

    def test_a_no_model_answer_expires_and_can_be_asked_again_on_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "C1.json")
            json.dump({"status": "none", "detail": "d", "at": time.time()}, open(path, "w"))
            self.assertEqual(fm.fetch_vendor("C1", tmp, 0, True), ("none", "d"))
            # asked again on request: offline, so it reports that it could not
            self.assertEqual(fm.fetch_vendor("C1", tmp, 0, True, retry_none=True)[0], "error")
            json.dump({"status": "none", "detail": "d", "at": time.time() - 2 * fm.NONE_TTL_SECONDS}, open(path, "w"))
            self.assertEqual(fm.fetch_vendor("C1", tmp, 0, True)[0], "error")
            json.dump({"status": "none", "detail": "d"}, open(path, "w"))  # an old file without a time is stale
            self.assertEqual(fm.fetch_vendor("C1", tmp, 0, True)[0], "error")


class AlignmentChoices(unittest.TestCase):
    def test_overshoot_measures_how_far_the_body_stands_outside_the_courtyard(self):
        verts = [(-3.0, -1.0, 0.0), (3.0, 1.0, 0.0)]
        court = (-2.5, -1.8, 2.5, 1.8)
        self.assertAlmostEqual(fm._overshoot(verts, 0.0, 0.0, court), 1.0)  # 0.5 beyond each x side
        rot = fm._rotate(verts, 1)  # a quarter turn puts the 6 mm length along y, beyond the 3.6 mm courtyard
        self.assertGreater(fm._overshoot(rot, 0.0, 0.0, court), 0.0)
        self.assertEqual(fm._overshoot(verts, 0.0, 0.0, None), 0.0)
        self.assertEqual(fm._overshoot(verts, 0.0, 0.0, (-9, -9, 9, 9)), 0.0)

    def test_pins_a_little_off_the_footprints_pitch_are_centred_on_it(self):
        pads = [bm.Pad("1", "thru_hole", -11.0, 0.0, 1.2, 2.4, 0, 0.6), bm.Pad("2", "thru_hole", 11.0, 0.0, 1.2, 2.4, 0, 0.6)]
        verts = []
        for x in (-10.95, 11.9):  # a 22.85 pitch against 22; each pin two prongs apart
            for y in (-0.6, 0.6):
                verts += [(x, y, -4.0), (x, y, 0.5)]
        placement, note = fm.align_model(pads, verts)
        self.assertIsNotNone(placement, note)
        self.assertAlmostEqual(placement["offset"][0], -0.475, places=2)

    def test_a_model_drawn_about_its_middle_is_lowered_to_the_boards_underside(self):
        pads = [bm.Pad("1", "thru_hole", 0.0, 0.0, 7.0, 1.45, 0, 1.0)]
        verts = [(x, y, z) for x in (-3.15, 3.15) for y in (-0.4, 0.4) for z in (-7.15, -5.5, 7.15)] + [(8.0, 0.0, -3.0)]
        placement, note = fm.align_model(pads, verts)
        self.assertIsNotNone(placement, note)
        self.assertAlmostEqual(placement["offset"][2], 5.55, places=2)

    def test_a_sense_pad_beside_the_terminals_needs_no_lead(self):
        pads = [bm.Pad("1", "smd", -2.5, 0, 3.3, 3.3, 0), bm.Pad("2", "smd", 0.0, -0.85, 0.76, 0.51, 0),
                bm.Pad("3", "smd", 2.5, 0, 3.3, 3.3, 0)]
        verts = [(x, y, 0.0) for x in (-3.1, -1.9, 1.9, 3.1) for y in (-1.5, 1.5)] + [(0, 0, 0.7)]
        placement, note = fm.align_model(pads, verts)
        self.assertIsNotNone(placement, note)
        self.assertEqual(placement["quarter"] % 2, 0)


class ClosePictures(unittest.TestCase):
    def test_a_close_up_from_below_mirrors_the_pan_in_x(self):
        fp = bm.read_footprints(BOARD)[0]
        text = BOARD
        top = rb.close_up_args(text, fp)
        below = rb.close_up_args(text, fp, mirror=True)
        tx, ty, _ = top[3].split(",")
        bx, by, _ = below[3].split(",")
        self.assertEqual((float(bx), by), (-float(tx), ty))
        self.assertIn("angled_opposite", rb.ANGLES)
        self.assertIn("low_side", rb.ANGLES)


class UsableModels(unittest.TestCase):
    def test_a_model_line_naming_a_missing_file_is_no_model(self):
        # SOL-BOARD-REVIEW-RENDER-VIEWS.C1: The views are for whoever reviews the layout: a person or an agent session working for the Builder (PER-BUILDER-001) at a bench with freely available software, or an Adopter (PER-ADOPTER-001) running the command on their own board with only what is written, so the images and their index must carry every fact the review needs without the author's context. Build the command among the repository's existing hardware tasks, locating KiCad and the rasteriser and reporting a missing or too-old tool the same way the pre-order check does, each overridable by a path variable as KiCad is, and name it, with the views it produces and the tools it needs with their minimum versions and where to get them, in the method and the hardware readme. The rasteriser is resvg, chosen because it ships as one prebuilt program for each common operating system; the captions also need a monospaced font, which the readme names with where to get it. The command takes the board's layout file, its own project file, each critical class by name, and an output folder; it refuses a board KiCad's lock file shows open in an editor, since the views are drawn from the saved file, and an output folder inside any design's folder or one that already holds files, and resolves class membership by asking KiCad, with the same refusals as the locked-copper check's commands (rules confirmation, copper lock and copper record): an undefined or empty class, or a class list leaving out Mains on a board declaring mains. From those files it writes, as PNG images: an image of each copper, mask, paste, silkscreen and edge layer the board carries, and of every other layer that holds any item, so a keep-out or assembly note drawn on a user layer reaches the review; an assembly view of each side, showing that side's fabrication, silkscreen and courtyard layers over the board edge; for each net in a critical class, that net's copper drawn over a faint image of the whole board, the net's copper taken from a filtered copy of the board holding only that net's tracks, arcs, vias, zones and pads, made from a temporary copy of the whole board whose zones KiCad has refilled and saved first, so a pour is drawn as the whole board's copper leaves it and never refilled into space the filter emptied; a map drawing each critical class in its own colour; a crop around each integrated circuit and the parts on its supply nets; and top, bottom and angled three-dimensional views. An integrated circuit is a footprint whose reference begins with U; its supply nets are the nets on its pads whose pin type is power input or power output; the parts on them are the two-pad parts with both pads on those nets, the decoupling pattern of one rail and one return, each attributed to the one integrated circuit sharing those nets whose nearest pad is closest to the part, so a crop holds a circuit's own decoupling and never another circuit's on a shared rail. An integrated circuit with no pad typed as a power pin still gets its crop, and the index marks that crop as having no supply nets declared; one to which no part is attributed is marked as having no decoupling parts; so a missing decoupling set is never shown as an empty one or as another circuit's. Every image is on a dark background, and every output file has its own name, compared without regard to letter case and including any tile suffix, so no view overwrites another. Nothing the board holds is dropped from a view without a word: each whole-board view is framed on everything its layers hold, the outline and anything beyond it alike; a rule area, which KiCad does not plot, is drawn and named on every two-dimensional view of a layer it is on; a font KiCad substitutes, a fabrication or courtyard layer the board does not carry, and a part drawn in three dimensions without its model are each named in the captions where they bear, in the index and in the command's report. The resolution, tiling and coordinate rules that follow apply to the two-dimensional views; the three-dimensional views are each rendered as one image within the size limit, and their caption states the view direction and the image size instead of a scale and coordinates. The resolution in pixels per millimetre is the stated number of pixels divided by the smaller of the board's own minimum track width and minimum clearance, read from the board's design rules; the method states the formula and that number, three pixels, so that the smallest track and the smallest gap each span at least three pixels; a board whose rules state no minimum track width or no minimum clearance, or state zero or less, fails the command naming the missing figure. Every whole-board view and every crop larger than the size limit is tiled, and every image is kept within the size limit: a long edge of no more than 1568 pixels and no more than 1568 visual patches of 28 by 28 pixels, the standard tier of the vendor's published limits, below which no reviewing model downsamples it; the method states the limit, its source and the date it was read. Each image carries a caption drawn into it stating its layers, its net or class, its scale in pixels per millimetre and the board coordinates in millimetres it covers, and the command writes an index of every image with the same caption fields, and a table of per-net facts: track width range, via count, zones and class; the index and the table are each written as text and as JSON. The board must carry both outer copper layers, both masks, both pastes, both silkscreens and an edge layer holding the outline; a board missing one fails the command with a message naming the layer. Tests on a throwaway proof design built by the tests outside the repository, with an integrated circuit, decoupling parts, two critical classes and a zone whose fill depends on another net's copper, check that every view is written, the three-dimensional views among them within the size limit; that a net's overlay holds that net's copper and no other, its zone drawn with the fill the whole board gives it; that each crop contains its circuit and its decoupling parts and not those of another circuit on the same rail, a circuit with no attributed part is marked, and a circuit with no power-typed pad is marked in the index; that each crop and tile meets the derived resolution and, reduced by the vendor's published rule to the largest size a reviewing model reads without downsampling, is unchanged and so still spans the smallest track width and clearance over at least three pixels; that the index and fact table hold the right facts in both forms; that items beyond the outline, rotated and mirrored items, rule areas, substituted fonts, absent fabrication or courtyard layers, parts without a model and net names differing only in case are each framed, drawn or named as stated; and that an unknown, empty or doubled class, a class list leaving out Mains on a board declaring mains, a missing layer, a board stating no minimum or a zero or non-finite minimum, a board open in an editor, an output folder inside a design's folder or already holding files, a missing or too-old tool and an unreadable board each fail the command with a message naming it. Out of scope: judging the images.
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "L.3dshapes"))
            open(os.path.join(tmp, "L.3dshapes", "there.step"), "w").close()
            board = (BOARD.replace('"${KICAD10_3DMODEL_DIR}/x.step"', '"${KICAD10_3DMODEL_DIR}/L.3dshapes/gone.step"'))
            fp = bm.read_footprints(board)[1]
            self.assertTrue(fp.has_model)
            self.assertFalse(fp.has_usable_model(tmp))
            self.assertTrue(bm.read_footprints(board.replace("gone", "there"))[1].has_usable_model(tmp))
            # a path with a variable this cannot resolve is taken as usable
            self.assertTrue(bm.read_footprints(board.replace("${KICAD10_3DMODEL_DIR}/L.3dshapes/gone.step", "${KIPRJMOD}/m.wrl"))[1]
                            .has_usable_model(tmp))

    def test_the_picture_gives_such_a_footprint_its_manifest_model(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        board = BOARD.replace('"${KICAD10_3DMODEL_DIR}/x.step"', '"${KICAD10_3DMODEL_DIR}/gone.step"')
        manifest = {"lib:Stock|": {"source": "fallback", "file": "fallback/s.wrl", "offset": [0, 0, 0], "rotate": [0, 0, 0]},
                    "lib:Part_A|C12345": {"source": "none"}, "lib:TestPoint_Pad|": {"source": "none"}}
        with tempfile.TemporaryDirectory() as tmp:
            blocks, report = rb.model_blocks(board, manifest, "/cache", tmp)
        self.assertEqual(sorted(blocks), [1])
        self.assertIn("/cache/fallback/s.wrl", blocks[1])

    def test_f101s_pigtail_fuse_has_a_body_of_its_own_and_no_vendor_lookup(self):
        name = "Fuse_SETfuse_SCT520PT_Axial_P28.0mm"
        self.assertIn(name, ff.PARTS)
        self.assertIn(name, fm.OWN_ONLY)
        solids = ff.PARTS[name]()
        xs = [x for pts, _, _ in solids for x, _, _ in pts]
        self.assertAlmostEqual(max(xs) - min(xs), 28.0, delta=1.0)  # the leads reach both holes, 28.0 mm apart
        self.assertEqual({m for _, _, m in solids} >= {"ceramic", "tin"}, True)
        body = [x for pts, _, m in solids if m == "ceramic" for x, _, _ in pts]
        self.assertAlmostEqual(max(body) - min(body), 20.0, delta=0.5)  # the 20 mm cartridge between the leads

    def test_k201s_body_is_the_drawings_29_by_12_7_on_its_pin_columns(self):
        solids = ff.PARTS["Relay_HF115F-I_1HS3A"]()
        pts = [p for part, _, _ in solids for p in part]
        self.assertAlmostEqual(max(p[0] for p in pts) - min(p[0] for p in pts), 29.0, delta=0.5)
        body = [p for part, _, m in solids if m == "body" for p in part]
        self.assertAlmostEqual(max(p[1] for p in body) - min(p[1] for p in body), 12.7, delta=0.1)
        self.assertAlmostEqual(max(p[2] for p in body) - min(p[2] for p in body), 15.4, delta=0.5)  # 15.7 less its standoff
        for x in (0.0, 20.16, 25.2):  # a pin stands under each column of the footprint
            self.assertTrue(any(abs(px - x) < 0.6 and pz < -3.0 for px, _, pz in pts), x)

    def test_the_te_tab_is_the_drawings_6_35_blade_14_02_overall_on_two_legs(self):
        solids = ff.PARTS["Tab_TE_63849-1"]()
        pts = [p for part, _, _ in solids for p in part]
        self.assertAlmostEqual(max(p[2] for p in pts) - min(p[2] for p in pts), 14.02, delta=0.05)
        blade = [p for part, _, m in solids if m == "tab" for p in part if p[2] > 1.5]
        self.assertAlmostEqual(max(p[0] for p in blade) - min(p[0] for p in blade), 6.35, delta=0.05)
        for x in (-2.54, 2.54):  # one leg through each of the footprint's two holes
            self.assertTrue(any(abs(px - x) < 0.6 and pz < -3.0 for px, _, pz in pts), x)

    def test_the_fallback_names_are_the_footprints_the_board_carries(self):
        self.assertEqual({"Relay_HF115F-I_1HS3A", "Fuse_SETfuse_SCT520PT_Axial_P28.0mm", "Tab_TE_63849-1"} - set(ff.PARTS), set())
        self.assertEqual({n for n in ff.PARTS if "HF115F-Q" in n or "BZXC" in n or n.startswith("Fuseholder_Clip")}, set())


class VendorAcceptance(unittest.TestCase):
    def test_fit_error_is_the_worst_pin_to_pad_distance_and_the_overshoot_is_reported(self):
        pads = [bm.Pad("1", "thru_hole", -11.0, 0.0, 1.2, 2.4, 0, 0.6), bm.Pad("2", "thru_hole", 11.0, 0.0, 1.2, 2.4, 0, 0.6)]
        verts = [(x, y, z) for x in (-10.95, 11.9) for y in (-0.6, 0.6) for z in (-4.0, 0.5)]
        placement, note = fm.align_model(pads, verts, (-11.5, -3.0, 11.0, 3.0))
        self.assertIsNotNone(placement, note)
        self.assertAlmostEqual(placement["fit_error_mm"], 0.425, places=2)
        self.assertLessEqual(placement["fit_error_mm"], fm.PIN_TOLERANCE)
        self.assertGreater(placement["overshoot_mm"], 0.0)
        self.assertEqual(fm.OVERSHOOT_LIMIT, 1.0)

    def test_run_refuses_a_vendor_model_whose_body_stands_far_outside_the_courtyard(self):
        board = BOARD.replace('(pad "1" smd rect (at -1 0)', '(fp_rect (start -2 -1) (end 2 1) (layer "F.CrtYd"))\n\t\t(pad "1" smd rect (at -1 0)', 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b.kicad_pcb")
            open(path, "w").write(board)
            cache = os.path.join(tmp, "cache")
            os.makedirs(os.path.join(cache, "vendor"))
            # a 30 mm wide model for a 4 mm courtyard, with leads on both pads
            obj = "".join(f"v {x} {y} {z}\n" for x in (-15, -1, 1, 15) for y in (-0.3, 0.3) for z in (0, 1))
            step = "ISO-10303-21;\n" + "".join(f"#1=CARTESIAN_POINT('',({x},{y},{z}));\n" for x in (-16, 16) for y in (-2, 2) for z in (-1, 2))
            open(os.path.join(cache, "vendor", "C12345.obj"), "w").write(obj)
            open(os.path.join(cache, "vendor", "C12345.step"), "w").write(step)
            json.dump({"status": "ok"}, open(os.path.join(cache, "vendor", "C12345.json"), "w"))
            import io
            manifest = fm.run(path, cache, 0, True, out=io.StringIO())
        entry = manifest["lib:Part_A|C12345"]
        self.assertEqual(entry["source"], "fallback")
        self.assertIn("outside the courtyard", entry["note"])


class Collisions(unittest.TestCase):
    def square(self, x, y, size=2.0):
        return [(x, y, 0.5), (x + size, y, 0.5), (x + size, y + size, 0.5), (x, y + size, 0.5),
                (x, y, 3.0), (x + size, y, 3.0), (x + size, y + size, 3.0), (x, y + size, 3.0)]

    def test_hull_and_separation_of_convex_outlines(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        a = bc.hull([(0, 0), (2, 0), (2, 2), (0, 2), (1, 1)])
        self.assertEqual(len(a), 4)
        self.assertAlmostEqual(bc.plan_gap(a, bc.hull([(5, 0), (7, 0), (7, 2), (5, 2)])), 3.0)
        self.assertAlmostEqual(bc.plan_gap(a, bc.hull([(1.5, 0), (3.5, 0), (3.5, 2), (1.5, 2)])), -0.5)

    def test_pairs_that_overlap_or_come_within_the_gap_are_listed_with_their_flags(self):
        parts = {"A1": {"top": self.square(0, 0), "bottom": []},
                 "B1": {"top": self.square(1.5, 0), "bottom": []},      # overlaps A1 by 0.5
                 "C1": {"top": self.square(2.2, 5), "bottom": []},      # clear
                 "D1": {"top": self.square(0, 2.1), "bottom": []},      # 0.1 from A1: inside the 0.3 gap
                 "E1": {"top": [], "bottom": self.square(0, 0)}}        # other side of the board
        found = bc.find_collisions(parts, 0.3)
        pairs = {(a, b) for a, b, *_ in found}
        self.assertEqual(pairs, {("A1", "B1"), ("A1", "D1"), ("B1", "D1")})
        self.assertLess(found[0][3], 0)  # the worst first
        lines = bc.report(found, {"B1": "relay"})
        self.assertTrue(any("HAND-FITTED B1 relay" in line for line in lines))
        self.assertIn("3 pairs closer than the gap, 1 with outlines overlapping in plan, 2 involving a hand-fitted part", lines[-1])

    def test_a_pair_separated_in_height_or_a_pin_end_is_not_a_collision(self):
        low = {"top": [(x, y, h * 0.4) for x, y, h in self.square(0, 0)], "bottom": []}   # 0.2 .. 1.2 mm
        high = {"top": [(x, y, 2.0 + h * 0.4) for x, y, h in self.square(0, 0)], "bottom": []}
        self.assertEqual(bc.find_collisions({"A": low, "B": high}, 0.3), [])
        pin = {"top": [], "bottom": [(x, y, 1.6 + h * 0.01) for x, y, h in self.square(0, 0)]}  # a 0.03 mm tip
        self.assertEqual(bc.find_collisions({"A": pin, "B": {"top": [], "bottom": self.square(0, 0)}}, 0.3), [])

    def test_hand_fitted_parts_are_picked_from_the_footprints(self):
        text = BOARD.replace("lib:Part_A", "main-board:RELAY_X").replace("lib:Stock", "Fuse:Fuse_1206")
        self.assertEqual(rb.hand_fitted(bm.read_footprints(text)), {"U1": "relay"})


class Simplifier(unittest.TestCase):
    """glb_simplify.py needs numpy, trimesh, fast-simplification and pillow, which the picture command keeps in a virtual
    environment of its own (rb.tool_python); the tests build that environment the way the command does and run the simplifier in it."""

    SCRIPT = r"""
import json, math, os, struct, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
import trimesh
import glb_simplify as gs

work = sys.argv[2]
mode = sys.argv[3]


def box(colour, origin, size=(10.0, 10.0, 1.0)):
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(origin)
    mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        baseColorFactor=[c / 255.0 for c in colour]))
    return mesh


def scene_of(*meshes):
    scene = trimesh.Scene()
    for i, mesh in enumerate(meshes):
        scene.add_geometry(mesh, node_name=f"part{i}", geom_name=f"geom{i}")
    return scene


BODY, MASK, RED = (107, 115, 74, 255), (40, 140, 60, 230), (200, 30, 30, 255)
if mode == "end_to_end":
    scene_of(box(BODY, (0, 0, 0)), box(MASK, (0, 0, 0.6), (10.0, 10.0, 0.1)), box(RED, (2, 2, 1.5), (2, 2, 2)),
             box(RED, (-2, -2, 1.5), (2, 2, 2))).export(os.path.join(work, "in.glb"))
    keep_translucent = len(sys.argv) > 4 and sys.argv[4] == "translucent"
    argv = [os.path.join(work, "in.glb"), os.path.join(work, "out.glb"), "--preview", os.path.join(work, "pic"), "--zoom-at", "0,0,8"]
    if keep_translucent:
        argv.append("--keep-translucent")
    status = gs.main(argv)
    back = gs.read_glb(os.path.join(work, "out.glb"))
    source = gs.load_groups(os.path.join(work, "in.glb"))
    low = np.vstack([p for parts in source.values() for p, _ in parts]).min(axis=0)
    high = np.vstack([p for parts in source.values() for p, _ in parts]).max(axis=0)
    got = np.vstack([p for p, _ in back.values()])
    print(json.dumps({"status": status, "colours": sorted(list(k) for k in back), "triangles": {str(k): len(f) for k, (p, f) in back.items()},
                      "source_triangles": sum(len(f) for parts in source.values() for _, f in parts),
                      "span_error": float(max(abs(got.min(axis=0) - low).max(), abs(got.max(axis=0) - high).max())),
                      "extent": float((high - low).max()),
                      "pictures": sorted(f for f in os.listdir(work) if f.endswith(".png")),
                      "magic": open(os.path.join(work, "out.glb"), "rb").read(4).decode()}))
elif mode == "decimate":
    drum = trimesh.creation.cylinder(radius=5, height=3, sections=200)
    block = trimesh.creation.box(extents=(1, 1, 1))
    groups = {(10, 20, 30, 255): [(np.asarray(drum.vertices), np.asarray(drum.faces))],
              (40, 50, 60, 255): [(np.asarray(block.vertices), np.asarray(block.faces))]}
    count = lambda g: {str(k): len(f) for k, (_, f) in g.items()}
    print(json.dumps({"full": count(gs.simplify(groups, 1.0)), "quarter": count(gs.simplify(groups, 0.25)),
                      "floored": count(gs.simplify(groups, 0.25, floor=len(block.faces))),
                      "drum": len(drum.faces), "block": len(block.faces)}))
elif mode == "weld_and_chunks":
    points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0], [1, 0, 0], [0, 1, 0], [5, 5, 5]], dtype=float)
    faces = np.array([[0, 1, 2], [3, 4, 5], [6, 6, 6]])
    welded_points, welded_faces = gs.weld(points, faces)
    count = 90000
    grid = np.arange(count * 9, dtype=float).reshape(-1, 3)
    big_faces = np.arange(count * 3).reshape(-1, 3)
    pieces = gs.chunks_of(grid, big_faces)
    print(json.dumps({"welded_points": len(welded_points), "welded_faces": len(welded_faces),
                      "pieces": len(pieces), "most_vertices": max(len(p) for p, _ in pieces),
                      "faces_kept": sum(len(f) for _, f in pieces)}))
"""

    @classmethod
    def setUpClass(cls):
        cls.cache = tempfile.mkdtemp(prefix="glb-simplify-test-")
        try:
            cls.python = rb.tool_python(cls.cache)
        except (subprocess.CalledProcessError, OSError) as error:
            shutil.rmtree(cls.cache, ignore_errors=True)
            message = ("the 3D picture tool environment could not be made: it needs a Python that makes a virtual environment and "
                       "network access to PyPI for " + ", ".join(rb.TOOL_PACKAGES) + f" ({board_check.clean(str(error))})")
            print(f"CANNOT RUN | {message}", file=sys.stderr, flush=True)
            raise board_check.CannotRun(message) from error

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cache, ignore_errors=True)

    def run_script(self, *args):
        work = tempfile.mkdtemp(prefix="work-", dir=self.cache)
        script = os.path.join(self.cache, "case.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(self.SCRIPT)
        done = subprocess.run([self.python, script, TOOLS, work, *args], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1]), work

    def test_the_command_makes_one_opaque_mesh_per_colour_keeping_every_triangle_and_the_shape(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        found, work = self.run_script("end_to_end")
        self.assertEqual(found["status"], 0)
        self.assertEqual(found["magic"], "glTF")
        self.assertEqual(found["colours"], [[40, 140, 60, 255], [200, 30, 30, 255]],
                         "the mask drawn opaque in its own colour, the board body folded into it, the two red parts one mesh")
        self.assertEqual(found["triangles"]["(200, 30, 30, 255)"], 24, "two boxes of twelve triangles, none decimated")
        self.assertEqual(sum(found["triangles"].values()), found["source_triangles"], "welding drops no triangle of a closed box")
        self.assertLess(found["span_error"], found["extent"] / 65535.0 * 2, "the 16 bit positions reach the source's extent")

    def test_the_translucent_option_leaves_the_mask_and_the_body_as_they_are(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        found, _ = self.run_script("end_to_end", "translucent")
        self.assertEqual(found["colours"], [[40, 140, 60, 230], [107, 115, 74, 255], [200, 30, 30, 255]])

    def test_the_preview_writes_the_top_the_angled_and_the_zoom_pictures_from_the_file_as_written(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        found, work = self.run_script("end_to_end")
        self.assertEqual(found["pictures"], ["pic-after-angled.png", "pic-after-top.png", "pic-after-zoom.png"])
        for name in found["pictures"]:
            self.assertGreater(os.path.getsize(os.path.join(work, name)), 1000, name)

    def test_a_keep_fraction_decimates_a_large_mesh_but_a_mesh_within_the_floor_is_kept_whole(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        found, _ = self.run_script("decimate")
        drum, block = "(10, 20, 30, 255)", "(40, 50, 60, 255)"
        full, quarter, floored = ({k: v for k, v in found[name].items()} for name in ("full", "quarter", "floored"))
        self.assertEqual((full[drum], full[block]), (found["drum"], found["block"]), "a keep of one decimates nothing")
        self.assertLess(quarter[drum], full[drum])
        self.assertEqual(floored[block], found["block"], "a mesh of no more than the floor is kept as it is")
        self.assertLess(floored[drum], full[drum])

    def test_welding_merges_equal_vertices_and_drops_degenerate_faces_and_no_piece_passes_sixteen_bits(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        found, _ = self.run_script("weld_and_chunks")
        self.assertEqual((found["welded_points"], found["welded_faces"]), (3, 2))
        self.assertGreater(found["pieces"], 1)
        self.assertLessEqual(found["most_vertices"], 65535)
        self.assertEqual(found["faces_kept"], 90000)

    def test_the_tool_environment_is_made_once_and_named_by_its_packages(self):
        # SOL-BOARD-REVIEW-3D-PICTURE-COMMANDS-ARE-TESTED-AND-STATE-THEIR-SOURCE.C1: Over the fetch, render, fallback-model, model-placement, collision and simplifier modules under hardware/tools, each module is imported by at least one test that runs one of its functions, the simplifier included, and every test that verifies a criterion of this item or of the review-view item opens with that criterion's id and text as a trace comment. Out of scope is any change to what a command does and the pictures and models it produces.
        again = rb.tool_python(self.cache)
        self.assertEqual(again, self.python)
        with open(os.path.join(self.cache, "venv", ".packages"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), " ".join(rb.TOOL_PACKAGES))

if __name__ == "__main__":
    unittest.main()
