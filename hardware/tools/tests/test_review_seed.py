#!/usr/bin/env python3
"""The seeding command of the layout review's blind proof, against KiCad itself.

The command is run as shipped, on a copy of hardware/proof/review-proof in a
temporary git work tree outside the repository, with the real kicad-cli named by
KICAD_CLI and the real resvg named by RESVG (or found on the search path).
Nothing is skipped when a tool is absent: a missing tool fails the run, because a
command that cannot be exercised has not been shown to work.

What these tests cannot do is the review itself, which a reviewing session does
from the folder the command writes; they show that the folder and the seed list
are what that review needs and nothing more.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import board_fixtures  # noqa: E402
import board_prove  # noqa: E402
import review_seed  # noqa: E402
import sexpr  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
KICAD_CLI = os.environ.get("KICAD_CLI") or "kicad-cli"
RESVG = os.environ.get("RESVG") or "resvg"
METHOD = os.path.join(REPO, "docs", "board-design-method.md")


def setUpModule():
    board_fixtures.require_tools(KICAD_CLI)


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        status = review_seed.main(argv)
    return status, out.getvalue().splitlines()


def catalogue_items():
    """The layout catalogue's item identifiers: the section the layout review judges, not the circuit catalogue."""
    with open(METHOD, encoding="utf-8") as handle:
        section = re.search(r"^## Layout practice catalogue[ \t]*\n(.*?)(?=^## |\Z)", handle.read(), re.M | re.S)
    return re.findall(r"^#### ([A-Z]+-\d+)\. ", section.group(1) if section else "", re.M)


def contents(folder):
    """Every file directly in `folder`, by name, as bytes."""
    found = {}
    for name in os.listdir(folder):
        if os.path.isfile(os.path.join(folder, name)):
            with open(os.path.join(folder, name), "rb") as handle:
                found[name] = handle.read()
    return found


UUID = re.compile(r'\(uuid "([^"]*)"\)')
#: The form of every identifier KiCad gives an item: a random (version 4) UUID.
RANDOM_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def stepped_zones(layout_text):
    """Every +3V3 zone on B.Cu in a layout, as (its outline's points, its filled copper's points)."""
    tree = sexpr.parse_one(layout_text)
    found = []
    for zone in review_seed.zones(tree, "/+3V3"):
        if sexpr.child(zone, "layer")[1] != "B.Cu":
            continue
        pts = sexpr.child(sexpr.child(zone, "polygon"), "pts")
        found.append(([(float(xy[1]), float(xy[2])) for xy in sexpr.children(pts, "xy")],
                      [(float(xy[1]), float(xy[2])) for filled in sexpr.children(zone, "filled_polygon")
                       for xy in sexpr.children(sexpr.child(filled, "pts"), "xy")]))
    return found


def outline_step(outline):
    """The one inward step of an outline's right edge, as (inset in mm, run angle in degrees, the step's mid y as a
    fraction of the edge's height, the shorter of the two parallel stretches it leaves), or None if the right edge is
    one straight line."""
    import math
    right = max(x for x, _ in outline)
    top, bottom = min(y for _, y in outline), max(y for _, y in outline)
    edges = list(zip(outline, outline[1:] + outline[:1]))
    slants = [(a, b) for a, b in edges if a[0] != b[0] and a[1] != b[1]]
    if len(slants) != 1:
        return None
    (ax, ay), (bx, by) = slants[0]
    upper = [e for e in edges if e[0][0] == e[1][0] == max(ax, bx)]
    lower = [e for e in edges if e[0][0] == e[1][0] == min(ax, bx)]
    if max(ax, bx) != right or not upper or not lower:
        return None
    stretch = min(abs(upper[0][0][1] - upper[0][1][1]), abs(lower[0][0][1] - lower[0][1][1]))
    angle = math.degrees(math.atan2(abs(by - ay), abs(bx - ax)))
    return abs(bx - ax), angle, ((ay + by) / 2 - top) / (bottom - top), stretch


def inside_outline(outline, at):
    """Whether a point lies inside a polygon, by the crossings of a ray to its right."""
    x, y = at
    crossings = 0
    for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            crossings += 1
    return crossings % 2 == 1


def files_under(folder):
    return sorted(os.path.relpath(os.path.join(directory, name), folder)
                  for directory, _, names in os.walk(folder) for name in names)


class TheSeededReviewFolder(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.mkdtemp(prefix="review-seed-test-")
        cls.out = os.path.join(cls.work, "review")
        cls.seeds = os.path.join(cls.work, "seeds.json")
        cls.status, cls.lines = run(["--seeds", cls.seeds, "--out", cls.out, "--kicad-cli", KICAD_CLI, "--resvg", RESVG])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_the_seeded_copy_passes_the_pre_order_check_and_the_folder_is_written(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Every seed leaves the copy passing the automated pre-order check, as a real board does before its review begins.
        self.assertEqual(self.status, 0, "\n".join(self.lines))
        self.assertEqual(self.lines[-1], f"RESULT | WRITTEN | {self.out}")
        with open(os.path.join(self.out, review_seed.REPORT), encoding="utf-8") as handle:
            report = handle.read().splitlines()
        self.assertIn(f"DESIGN | {review_seed.DESIGN}/{review_seed.NAME}.kicad_pro | PASS", report)
        self.assertEqual(report[-1], "RESULT | PASS | all 1 designs passed")

    def test_the_zone_outline_step_seed_is_in_the_copy_the_check_passes_and_kicad_fills_it(self):
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C2: The seeding script's list holds a seed for WORK-11, a step under 1 mm in a zone outline on the review-proof design's copy, and the copy still passes the pre-order check.
        self.assertEqual(self.status, 0, "\n".join(self.lines))
        with open(os.path.join(self.out, review_seed.REPORT), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines()[-1], "RESULT | PASS | all 1 designs passed")
        with open(os.path.join(self.out, review_seed.DESIGN, "review-proof.kicad_pcb"), encoding="utf-8") as handle:
            copied = stepped_zones(handle.read())
        with open(os.path.join(REPO, review_seed.DESIGN, "review-proof.kicad_pcb"), encoding="utf-8") as handle:
            self.assertEqual([z for z in stepped_zones(handle.read()) if outline_step(z[0])], [],
                             "the committed design carries no stepped zone")
        stepped = [(outline, filled) for outline, filled in copied if outline_step(outline)]
        self.assertEqual(len(stepped), 1, copied)
        filled = stepped[0][1]
        self.assertTrue(filled, "KiCad removed the seeded area or left it unfilled, so no step shows in the views")
        self.assertTrue([(x, y) for x, y in filled if abs(x - 40.5) < 0.05 and 15.8 < y < 16.05],
                        f"the fill is carved back above the step, so its outer edge does not show: {filled}")
        self.assertTrue([(x, y) for x, y in filled if abs(x - 39.7) < 0.05 and abs(y - 16.8) < 0.05],
                        f"the fill does not follow the step to its foot: {filled}")
        with open(self.seeds, encoding="utf-8") as handle:
            listed = {seed["id"]: seed for seed in json.load(handle)["seeds"]}
        self.assertEqual((listed["S22"]["item"], listed["S22"]["layer"]), ("WORK-11", "B.Cu"))
        self.assertTrue(inside_outline(stepped[0][0], (listed["S22"]["position"]["x"] - 0.05, listed["S22"]["position"]["y"])),
                        "the seed is located away from its area")

    def test_the_folder_holds_only_what_the_review_step_gives_a_reviewer(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The review is given only the copy's design files, the checklist, the rendered views, the pre-order check's report on the copy, and the committed floorplan and plan.
        # SOL-BOARD-LAYOUT-PLACEMENT-CHECKPOINTS.C2: The seeded blind review's folder builder renders the placement view and its measures into a folder of their own beside the views it hands the reviewer.
        self.assertEqual(sorted(os.listdir(self.out)), ["check-report.txt", "docs", "hardware", "placement", "views"])
        files = files_under(self.out)
        others = [path for path in files if not path.startswith(("views/", "placement/", review_seed.DESIGN + "/"))]
        self.assertEqual(others, ["check-report.txt", "docs/board-design-method.md", "hardware/README.md"])
        design = [path for path in files if path.startswith(review_seed.DESIGN + "/")]
        self.assertEqual(design, sorted(f"{review_seed.DESIGN}/{name}" for name in (
            "layout-plan.md", "design-rules.md", "constraints.md", "separation-basis.yaml", "fp-lib-table",
            "review-proof.pretty/QFN-20-1EP_4x4mm_P0.5mm_EP2.6x2.6mm.kicad_mod",
            "review-proof.kicad_pro", "review-proof.kicad_sch", "review-proof.kicad_pcb", "review-proof.kicad_dru")))
        method = "docs/board-design-method.md"
        with open(os.path.join(self.out, method), "rb") as given:
            self.assertEqual(given.read(), board_prove.committed(method)[method], "the method is given as committed")
        with open(os.path.join(self.out, "views", "index.txt"), encoding="utf-8") as handle:
            index = handle.read()
        for view in ("layer-F.Cu", "layer-In1.Cu", "layer-B.Cu", "classes", "assembly-top", "crop-U4", "net-_GND", "3d-angled"):
            self.assertIn(view, index)
        self.assertTrue(os.path.exists(os.path.join(self.out, "views", "facts.txt")))
        placement = sorted(os.listdir(os.path.join(self.out, review_seed.PLACEMENT)))
        self.assertLessEqual({"index.txt", "index.json", "measures.txt", "measures.json"}, set(placement))
        with open(os.path.join(self.out, review_seed.PLACEMENT, "index.json"), encoding="utf-8") as handle:
            images = json.load(handle)["images"]
        self.assertTrue(images)
        self.assertEqual(sorted(name for name in placement if name.endswith(".png")), sorted(image["file"] for image in images))
        self.assertTrue(all(image["view"] == "placement" and image["file"].startswith("placement") for image in images))
        with open(os.path.join(self.out, review_seed.PLACEMENT, "measures.json"), encoding="utf-8") as handle:
            measured = json.load(handle)
        self.assertEqual([region["name"] for region in measured["regions"]],
                         ["mains", "low voltage", "analog sensing", "digital"])
        self.assertTrue(measured["nets"] and measured["total_length_mm"] > 0)

    def test_the_copy_carries_the_seeds_and_the_committed_design_does_not(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The seeding script writes a copy of the clean proof design outside the tracked tree carrying deliberately placed layout defects.
        def ground_zones(path):
            with open(path, encoding="utf-8") as handle:
                tree = sexpr.parse_one(handle.read())
            return review_seed.zones(tree, review_seed.GND)
        self.assertEqual(ground_zones(os.path.join(self.out, review_seed.DESIGN, "review-proof.kicad_pcb")), [])
        self.assertEqual(len(ground_zones(os.path.join(REPO, review_seed.DESIGN, "review-proof.kicad_pcb"))), 4)
        self.assertFalse(review_seed.inside(self.out, REPO))

    def test_the_seed_list_is_written_apart_with_each_seed_located(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The script records the list of seeded defects and where each lies apart from the copy, where the review cannot read it.
        with open(self.seeds, encoding="utf-8") as handle:
            listed = json.load(handle)
        self.assertEqual(listed["design"], review_seed.DESIGN)
        self.assertEqual([seed["id"] for seed in listed["seeds"]], [seed[0] for seed in review_seed.SEEDS])
        items = set(catalogue_items())
        for seed in listed["seeds"]:
            self.assertEqual(set(seed), {"id", "item", "layer", "position", "description"})
            self.assertIn(seed["item"], items)
            self.assertTrue(seed["layer"] and seed["description"])
            self.assertIsInstance(seed["position"]["x"], (int, float))
            self.assertIsInstance(seed["position"]["y"], (int, float))
        self.assertFalse(review_seed.inside(self.seeds, self.out))

    def test_nothing_in_the_folder_names_the_seeds_or_the_repository(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        tell = [REPO, os.path.realpath(REPO), self.seeds] + [seed[4] for seed in review_seed.SEEDS]
        for path in files_under(self.out):
            if path.endswith(".png"):
                continue
            with open(os.path.join(self.out, path), encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            for word in tell:
                self.assertNotIn(word, text, f"{path} names {word!r}")

    def test_the_seeded_layout_is_as_kicad_itself_saves_it(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        # Saved again by KiCad, the layout is unchanged: every item, seeded or not, sits in KiCad's own order and form,
        # so no seed is told by being grouped at the end of the file or written in another layout.
        given = os.path.join(self.out, review_seed.DESIGN)
        with tempfile.TemporaryDirectory() as scratch:
            for name in ("review-proof.kicad_pcb", "review-proof.kicad_pro", "review-proof.kicad_dru"):
                shutil.copyfile(os.path.join(given, name), os.path.join(scratch, name))
            saved = subprocess.run([KICAD_CLI, "pcb", "drc", "--refill-zones", "--save-board", "--output",
                                    os.path.join(scratch, "drc.rpt"), os.path.join(scratch, "review-proof.kicad_pcb")],
                                   capture_output=True, text=True)
            self.assertEqual(saved.returncode, 0, saved.stdout + saved.stderr)
            with open(os.path.join(scratch, "review-proof.kicad_pcb"), encoding="utf-8") as again, \
                    open(os.path.join(given, "review-proof.kicad_pcb"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), again.read(), "the seeded layout is not as KiCad saves it")

    def test_every_item_a_seed_adds_carries_an_identifier_of_the_designs_own_form_and_sits_among_its_like(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        name = f"{review_seed.DESIGN}/review-proof.kicad_pcb"
        committed = set(UUID.findall(board_prove.committed(name)[name].decode("utf-8")))
        self.assertTrue(committed and all(RANDOM_UUID.match(ident) for ident in committed), "the premise: KiCad's own form")
        with open(os.path.join(self.out, name), encoding="utf-8") as handle:
            text = handle.read()
        added = [ident for ident in UUID.findall(text) if ident not in committed]
        self.assertGreater(len(added), 20, "the seeds add tracks and vias")
        for ident in added:
            self.assertRegex(ident, RANDOM_UUID, "a seeded item carries an identifier of a form the design's own do not")
        self.assertEqual(len({ident[:8] for ident in added}), len(added),
                         "seeded identifiers share a leading group, as numbered or patterned ones do and random ones do not")
        order = [sexpr.child(item, "uuid")[1] for item in sexpr.parse_one(text)
                 if isinstance(item, list) and item and item[0] in ("segment", "via")]
        first = min(order.index(ident) for ident in added if ident in order)
        self.assertTrue(any(ident in committed for ident in order[first:]),
                        "the seeded tracks and vias are grouped after every one the design already had")

    def test_the_designs_own_review_record_is_withheld_from_the_folder(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The review is given only what the review step gives a reviewer, and the reviewing session has no record of what was found or seeded.
        record = f"{review_seed.DESIGN}/layout-review.md"
        self.assertIn(record, board_prove.committed(review_seed.DESIGN), "the premise: the design commits its review record")
        given = files_under(self.out)
        self.assertNotIn(record, given, "the design's own review record reached the review folder")
        self.assertFalse(any(path.endswith("layout-review.md") for path in given), given)

    def test_the_folder_holds_the_committed_files_and_none_is_told_by_its_time_or_form(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        held = board_prove.committed(review_seed.DESIGN)
        given = [path for path in files_under(self.out) if path.startswith(review_seed.DESIGN + "/")]
        self.assertEqual(given, sorted(path for path in held if review_seed.given(os.path.relpath(path, review_seed.DESIGN))),
                         "the design folder holds other files than the committed design's the review step gives")
        times = {os.stat(os.path.join(directory, name)).st_mtime
                 for directory, folders, names in os.walk(self.out) for name in names + folders}
        times.add(os.stat(self.out).st_mtime)
        self.assertEqual(len(times), 1, "files in the folder carry different times, so an edited one stands out")
        for path in given:
            with open(os.path.join(self.out, path), "rb") as handle:
                seeded, clean = handle.read(), held[path]
            self.assertEqual(seeded.endswith(b"\n"), clean.endswith(b"\n"), f"{path} ends unlike the committed file")
            self.assertEqual(seeded.lower().count(b"seed"), clean.lower().count(b"seed"), f"{path} names a seed")
            if path.endswith(".kicad_pro"):
                for text in (seeded, clean):
                    self.assertEqual(text.decode("utf-8"), json.dumps(json.loads(text), indent=2) + "\n",
                                     f"{path} is not written as KiCad writes a project file")


class TheSeeds(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    def test_every_catalogue_area_has_a_seed_and_the_named_defects_are_among_them(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: At least one seeded defect for each area the catalogue covers, and among them ground drawn as thin traces, a decoupling capacitor routed the long way round to its pin, low-voltage copper inside the mains region, and a high-current pad without the copper it needs.
        items = catalogue_items()
        areas = {item.split("-")[0] for item in items}
        self.assertEqual(len(areas), 12, areas)
        seeded = [seed[1] for seed in review_seed.SEEDS]
        self.assertEqual(areas - {item.split("-")[0] for item in seeded}, set(), "a catalogue area has no seed")
        self.assertLessEqual({"GROUND-1", "DECOUPLE-1", "MAINS-2", "POWER-5"}, set(seeded))
        self.assertEqual(set(seeded) - set(items), set(), "a seed names an item the catalogue does not hold")
        self.assertEqual(len({seed[0] for seed in review_seed.SEEDS}), len(review_seed.SEEDS), "two seeds share an identifier")

    def test_every_workmanship_item_is_seeded_and_the_subtle_measured_defects_are_proven_by_the_checks_faults(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C2: The test that every workmanship item has a seed counts eleven items.
        work = [item for item in catalogue_items() if item.startswith("WORK-")]
        self.assertEqual(len(work), 11, work)
        self.assertIn("WORK-11", work)
        self.assertEqual(set(work) - {seed[1] for seed in review_seed.SEEDS}, set())
        # A copy holding any of these fails the check, so the check's own seeded faults prove them, not the review.
        faults = {fault[0]: fault[2] for fault in board_prove.FAULTS}
        for name, rule in (("a short stub", "track_dangling"), ("an unneeded via", "via_dangling"),
                           ("a short jog", "track_segment_length"), ("a corner a few degrees off 45", "track_angle")):
            self.assertEqual(faults.get(name), rule, name)

    def test_the_work_11_seed_adds_one_connected_copper_area_whose_right_edge_steps_08_mm_in_by_a_45_degree_run_half_way_down(self):
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C2: The seed is a copper area added on the copy whose right edge steps 0.8 mm inward by a 45-degree run half way down, recorded in the seed list with the item WORK-11 as the one that covers it.
        listed = [seed for seed in review_seed.SEEDS if seed[1] == "WORK-11"]
        self.assertEqual(len(listed), 1, "WORK-11 is covered by exactly one seed")
        ident, _, layer, position, description, edit = listed[0]
        self.assertEqual((ident, layer), ("S22", "B.Cu"))
        self.assertIn("zone outline", description)
        with tempfile.TemporaryDirectory() as scratch:
            seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
            before = seed.read(".kicad_pcb")
            others = {name: seed.read(name) for name in ("design-rules.md", ".kicad_pro", ".kicad_dru")}
            edit(seed)
            after = seed.read(".kicad_pcb")
            self.assertEqual({name: seed.read(name) for name in others}, others, "the seed changes only the layout")
        self.assertEqual(stepped_zones(before), [], "the committed design has no +3V3 area on B.Cu")
        added = stepped_zones(after)
        self.assertEqual(len(added), 1, added)
        outline = added[0][0]
        step = outline_step(outline)
        self.assertIsNotNone(step, f"the area's right edge does not step: {outline}")
        inset, angle, height, stretch = step
        self.assertAlmostEqual(inset, 0.8, places=6)
        self.assertLess(inset, 1.0, "a step of 1 mm or more is a taper the item passes")
        self.assertAlmostEqual(angle, 45.0, places=6)
        self.assertGreater(height, 0.25, "the step sits at a corner, where a chamfer passes")
        self.assertLess(height, 0.75, "the step sits at a corner, where a chamfer passes")
        self.assertGreaterEqual(stretch, 1.0, "the step must leave two parallel stretches of the one edge")
        tree = sexpr.parse_one(after)
        track = review_seed.segment(tree, (38.5, 14), (38.5, 19))
        self.assertEqual((sexpr.child(track, "layer")[1], sexpr.child(track, "net")[1]), ("B.Cu", "/+3V3"))
        self.assertTrue(inside_outline(outline, (38.5, 14)) and inside_outline(outline, (38.5, 19)),
                        "the area does not enclose the +3V3 track, so KiCad would remove it as an island")
        self.assertTrue(inside_outline(outline, (position[0] - 0.05, position[1])), "the seed is located away from the step")
        x_step = [x for x, y in outline if abs(y - position[1]) < 1]
        self.assertTrue(x_step and min(abs(x - position[0]) for x in x_step) < 0.5, "the seed's position is not at the step")

    def test_the_catalogue_holds_work_11_as_a_cosmetic_judgement_item_that_says_why_it_is_not_a_measured_rule(self):
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C1: docs/board-design-method.md holds the item WORK-11 in the workmanship area, in the catalogue's item form, judgement kind, cosmetic severity, asking that a zone outline carry no offset or step under 1 mm other than a chamfer at about 45 degrees at a corner or a neck, of any length. Its Source names the heater wall board's layout review, round 7, finding 7.2, and states that the item is not a measured rule because WORK-5's 1 mm is a track figure with no published source, and that a published guide on the edge steps of a copper pour would make it one. The item adds no check line.
        with open(METHOD, encoding="utf-8") as handle:
            method = handle.read()
        area = re.search(r"^### Workmanship \(WORK\)[ \t]*\n(.*?)(?=^### |^## |\Z)", method, re.M | re.S).group(1)
        items = re.findall(r"^#### (WORK-\d+)\. ", area, re.M)
        self.assertEqual(items[-2:], ["WORK-10", "WORK-11"], "WORK-11 follows WORK-10 in the workmanship area")
        item = re.search(r"^#### WORK-11\. (.*?)\n(.*?)(?=^#### |^Out of scope|\Z)", area, re.M | re.S)
        title, body = item.group(1), item.group(2)
        self.assertIn("zone outline", title)
        self.assertIn("1 mm", title)
        self.assertIn("chamfer", title)
        fields = re.findall(r"^- \*\*([A-Za-z ,]+):\*\*", body, re.M)
        self.assertEqual(fields, ["Applies when", "Asks", "Passes", "Fails, as the views show it", "Judged on", "Kind",
                                  "Source"], "the item is in the catalogue's item form")
        self.assertIn("- **Kind:** judgement. **Severity:** cosmetic.", body)
        asks = re.search(r"^- \*\*Asks:\*\* (.*)$", body, re.M).group(1)
        self.assertIn("offset or step under 1 mm", asks)
        passes = re.search(r"^- \*\*Passes:\*\* (.*)$", body, re.M).group(1)
        for words in ("45 degrees", "at a corner", "at a neck", "of any length"):
            self.assertIn(words, passes)
        judged = re.search(r"^- \*\*Judged on:\*\* (.*)$", body, re.M).group(1)
        self.assertIn("layer-<copper layer>", judged)
        self.assertNotIn("pre-order check", judged, "a judgement item is judged on the views, not a check line")
        source = re.search(r"^- \*\*Source:\*\* (.*)$", body, re.M).group(1)
        for words in ("hardware/sunbeam-em7000/heater-wall-board/layout-review.md", "round 7, finding 7.2",
                      "Not a measured rule", "adds no check line", "`WORK-5`'s 1 mm is a track figure with no published source",
                      "A published guide on the edge steps of a copper pour"):
            self.assertIn(words, source)
        rules = re.findall(r"`workmanship_[a-z_]+`", body)
        self.assertEqual(rules, [], "the item names no check rule")

    def test_the_step_measure_tells_a_kink_from_a_straight_or_chamfered_edge(self):
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C2: The seed is a copper area added on the copy whose right edge steps 0.8 mm inward by a 45-degree run half way down.
        self.assertIsNone(outline_step([(37, 13), (40.5, 13), (40.5, 20), (37, 20)]), "a straight right edge has no step")
        self.assertIsNone(outline_step([(37, 13), (40.5, 13), (40.5, 16), (39.7, 16.8), (39.7, 18), (39, 20), (37, 20)]),
                          "two slanted runs are not one step")
        self.assertIsNone(outline_step([(37, 13), (40.5, 13), (40.5, 20), (37.8, 20), (37, 19.2)]),
                          "a chamfer on the left corner is not a step in the right edge")
        inset, angle, height, stretch = outline_step([(37, 13), (40.5, 13), (40.5, 13.4), (40.1, 13.8), (40.1, 20), (37, 20)])
        self.assertLess(height, 0.25, "a chamfer at the corner sits at the edge's end")
        self.assertLess(stretch, 1.0)

    def test_seeds_taking_a_nets_copper_areas_away_leave_the_boards_rule_areas(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        tree = sexpr.parse_one('(kicad_pcb (zone (net "/GND") (layer "F.Cu")) (zone (net "/MAINS_L") (layer "F.Cu")) '
                               '(zone (name "R3 ground return") (layer "F.Cu") (keepout (copperpour not_allowed))))')
        self.assertEqual([sexpr.child(zone, "net")[1] for zone in review_seed.zones(tree, review_seed.GND)], ["/GND"])
        for item in ("GROUND-1", "POWER-5"):
            edit = next(seed[5] for seed in review_seed.SEEDS if seed[1] == item)
            with self.subTest(item=item), tempfile.TemporaryDirectory() as scratch:
                seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
                edit(seed)
                self.assertIn('(name "R3 ground return")', seed.read(".kicad_pcb"))

    def test_each_kicad_check_seed_takes_out_its_row_and_leaves_the_others(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        for item, row in (("WORK-6", "| Stubs |"), ("WORK-7", "| Unconnected vias |")):
            edit = next(seed[5] for seed in review_seed.SEEDS if seed[1] == item)
            with self.subTest(item=item), tempfile.TemporaryDirectory() as scratch:
                seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
                before = seed.read("design-rules.md").splitlines()
                project, layout = seed.read(".kicad_pro"), seed.read(".kicad_pcb")
                edit(seed)
                after = seed.read("design-rules.md").splitlines()
                self.assertEqual([line for line in before if line not in after], [next(line for line in before if line.startswith(row))])
                self.assertIn("KiCad's", next(line for line in before if line.startswith(row)), "the row names KiCad's own check")
                self.assertEqual(len(after), len(before) - 1)
                self.assertEqual((seed.read(".kicad_pro"), seed.read(".kicad_pcb")), (project, layout),
                                 "a KiCad check's seed changes nothing but its row, since KiCad reports its defect unaided")

    def test_each_rule_kind_workmanship_seed_loosens_its_figure_in_the_rules_table_and_where_the_board_sets_it(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        rule_kind = {"WORK-2": ("WORK_DETOUR_RATIO", "2"), "WORK-4": (None, "(min 90)"), "WORK-5": (None, "(min 0.3mm)"),
                     "WORK-8": ("WORK_NECK_MM", "8"), "WORK-9": ("WORK_ANGLE_TOLERANCE_DEG", "15"),
                     "WORK-10": ("WORK_PAD_ENTRY_RATIO", "10")}
        for ident, item, _, _, _, edit in review_seed.SEEDS:
            if item not in rule_kind:
                continue
            variable, value = rule_kind[item]
            with self.subTest(seed=ident), tempfile.TemporaryDirectory() as scratch:
                seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
                table, project, rules = seed.read("design-rules.md"), seed.read(".kicad_pro"), seed.read(".kicad_dru")
                edit(seed)
                self.assertNotEqual(seed.read("design-rules.md"), table, "the rules table's row is not loosened")
                if variable is not None:
                    self.assertEqual(json.loads(project)["text_variables"][variable] != value, True)
                    self.assertEqual(json.loads(seed.read(".kicad_pro"))["text_variables"][variable], value)
                else:
                    self.assertNotIn(value, rules)
                    self.assertIn(value, seed.read(".kicad_dru"))

    def test_each_seed_changes_the_copy(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Each seed is a deliberately placed layout defect in the copy.
        for ident, _, _, _, _, edit in review_seed.SEEDS:
            with self.subTest(seed=ident), tempfile.TemporaryDirectory() as scratch:
                seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
                before = contents(seed.design)
                edit(seed)
                self.assertNotEqual(contents(seed.design), before, f"seed {ident} changed nothing")

    def test_a_seed_the_check_catches_is_refused_and_nothing_is_written(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The script refuses a copy that does not pass the pre-order check.
        caught = ("X1", "MAINS-1", "F.Cu", (0, 0), "a separation rule below the signed figure",
                  lambda seed: seed.replace(".kicad_dru", "(constraint clearance (min 3mm))", "(constraint clearance (min 2mm))"))
        with tempfile.TemporaryDirectory() as work, mock.patch.object(review_seed, "SEEDS", [caught]):
            out, seeds = os.path.join(work, "review"), os.path.join(work, "seeds.json")
            status, lines = run(["--seeds", seeds, "--out", out, "--kicad-cli", KICAD_CLI, "--resvg", RESVG])
            self.assertEqual(status, 1, lines)
            self.assertTrue(lines[0].startswith("REFUSED | the pre-order check fails the seeded copy"), lines)
            self.assertTrue(any("separation_rule" in line for line in lines), lines)
            self.assertEqual(lines[-1], "RESULT | REFUSED | nothing was written")
            self.assertFalse(os.path.exists(out))
            self.assertFalse(os.path.exists(seeds))

    def test_the_prompt_names_nothing_seeded(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where, and follows the method's review step as written.
        # SOL-BOARD-LAYOUT-PLACEMENT-CHECKPOINTS.C2: The seeded blind review's fixed reviewer prompt names the placement view and its measures among what it is given.
        status, lines = run(["--print-prompt"])
        self.assertEqual(status, 0)
        prompt = "\n".join(lines)
        self.assertIn('"Layout review" section of docs/board-design-method.md', prompt)
        self.assertIn("views/index.txt", prompt)
        self.assertIn("check-report.txt", prompt)
        self.assertIn("placement/index.txt", prompt)
        self.assertIn("placement/measures.txt", prompt)
        self.assertIn('section "The placement view"', prompt)
        self.assertIn("The views in views/ and placement/ are the full set", prompt)
        for ident, item, _, _, description, _ in review_seed.SEEDS:
            self.assertNotIn(item, prompt)
            self.assertNotIn(description, prompt)
        self.assertNotIn("seed", prompt.lower())


class TheGivenFiles(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    def test_only_kicads_files_and_the_named_records_of_a_design_are_given(self):
        # SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4: Following the review step blind on a seeded copy reports every seeded workmanship defect
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The review is given only the copy's design files, the checklist, the rendered views, the pre-order check's report on the copy, and the committed floorplan and plan.
        for name in ("test-proof.kicad_pro", "test-proof.kicad_sch", "test-proof.kicad_pcb", "test-proof.kicad_dru",
                     "sub-sheet.kicad_sch", "parts.kicad_sym", "parts.pretty/pad.kicad_mod", "sym-lib-table", "fp-lib-table",
                     "layout-plan.md", "design-rules.md", "constraints.md", "separation-basis.yaml"):
            self.assertTrue(review_seed.given(name), name)
        for name in ("layout-review.md", "circuit-proof.md", "bring-up.md", "notes.md", "README.md", "test-proof.kicad_prl",
                     "notes/layout-plan.md", "old/design-rules.md", "layout-review.md.orig", "fp-info-cache"):
            self.assertFalse(review_seed.given(name), name)


class TheRefusals(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="review-seed-refusals-")
        self.out = os.path.join(self.work, "review")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def refused(self, seeds, out, because):
        status, lines = run(["--seeds", seeds, "--out", out, "--kicad-cli", KICAD_CLI, "--resvg", RESVG])
        self.assertEqual(status, 1, lines)
        self.assertTrue(any(line.startswith("REFUSED | ") and because in line for line in lines), lines)
        self.assertEqual(lines[-1], "RESULT | REFUSED | nothing was written")
        self.assertFalse(os.path.exists(seeds))

    def test_a_seed_list_inside_the_review_folder_is_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The seed list is kept apart from the copy, where the review cannot read it.
        self.refused(os.path.join(self.out, "seeds.json"), self.out, "is inside the review folder")
        self.assertFalse(os.path.exists(self.out))

    def test_a_seed_list_inside_a_design_folder_is_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The seed list is kept apart from the copy, where the review cannot read it.
        design = os.path.join(self.work, "board", "deeper")
        os.makedirs(design)
        with open(os.path.join(self.work, "board", "board.kicad_pro"), "w", encoding="utf-8") as handle:
            handle.write("{}")
        self.refused(os.path.join(design, "seeds.json"), self.out, "is inside the design folder")

    def test_a_review_folder_inside_the_repository_is_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        self.refused(os.path.join(self.work, "seeds.json"), os.path.join(REPO, "review-folder-that-must-not-be-made"),
                     "is inside the repository")
        self.assertFalse(os.path.exists(os.path.join(REPO, "review-folder-that-must-not-be-made")))

    def test_a_review_folder_already_holding_files_is_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The review is given only what the review step gives a reviewer.
        os.makedirs(self.out)
        with open(os.path.join(self.out, "left-over.txt"), "w", encoding="utf-8") as handle:
            handle.write("from an earlier run")
        self.refused(os.path.join(self.work, "seeds.json"), self.out, "already holds files")
        self.assertEqual(os.listdir(self.out), ["left-over.txt"])

    def test_a_review_folder_that_is_a_file_is_refused(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The review is given only what the review step gives a reviewer.
        with open(self.out, "w", encoding="utf-8") as handle:
            handle.write("not a folder")
        self.refused(os.path.join(self.work, "seeds.json"), self.out, "is a file")


class TheGeneralisedSeed(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    def test_the_seeded_fault_mechanics_copy_the_design_they_are_given(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The seeding script writes a copy of the proof design outside the tracked tree, by the pre-order check's own seeded-fault mechanics.
        with tempfile.TemporaryDirectory() as scratch:
            seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
            self.assertEqual(seed.name, review_seed.NAME)
            self.assertTrue(os.path.isfile(seed.path(".kicad_pcb")))
            self.assertFalse(os.path.exists(os.path.join(seed.root, board_prove.DESIGN)))
            self.assertFalse(review_seed.inside(seed.root, REPO))
            default = board_prove.prepare(os.path.join(scratch, "default"))
            self.assertEqual(default.name, board_prove.NAME)
            self.assertTrue(os.path.isfile(default.path(".kicad_pcb")))
            self.assertTrue(default.path(".kicad_pcb").endswith(os.path.join(board_prove.DESIGN, "gate-proof.kicad_pcb")))

    def test_the_copy_is_the_committed_design_not_the_working_tree(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The seeding script writes a copy of the clean proof design, as committed, outside the tracked tree.
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as scratch:
            design = os.path.join(repo, "hardware", "proof", "test-proof")
            os.makedirs(design)
            for name, text in (("test-proof.kicad_pcb", "committed layout\n"), ("layout-plan.md", "committed plan\n")):
                with open(os.path.join(design, name), "w", encoding="utf-8") as handle:
                    handle.write(text)
            for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-q", "-m", "c"]):
                subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)
            with open(os.path.join(design, "test-proof.kicad_pcb"), "w", encoding="utf-8") as handle:
                handle.write("edited, not committed\n")
            with open(os.path.join(design, "untracked.md"), "w", encoding="utf-8") as handle:
                handle.write("beside it\n")
            with mock.patch.object(board_prove, "REPO", repo):
                seed = board_prove.prepare(scratch, "hardware/proof/test-proof", "test-proof")
            self.assertEqual(seed.files, ["layout-plan.md", "test-proof.kicad_pcb"])
            self.assertEqual(seed.read(".kicad_pcb"), "committed layout\n")
            self.assertEqual(sorted(os.listdir(seed.design)), ["layout-plan.md", "test-proof.kicad_pcb"])

    def test_a_layout_kicad_cannot_save_stops_the_command(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        with tempfile.TemporaryDirectory() as scratch:
            seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
            seed.write(".kicad_pcb", "(kicad_pcb (version 1) (no-such-item")
            with self.assertRaises(board_check.CannotRun):
                review_seed.settle_layout(seed, KICAD_CLI)

    def test_kicads_leftovers_are_taken_from_the_settled_copy(self):
        # SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: The reviewing session has no record of what was seeded or where.
        with tempfile.TemporaryDirectory() as scratch:
            seed = board_prove.prepare(scratch, review_seed.DESIGN, review_seed.NAME)
            before = contents(seed.design)
            review_seed.settle_layout(seed, KICAD_CLI)
            self.assertEqual(files_under(seed.design), seed.files)
            self.assertEqual(contents(seed.design), before, "saving the committed design through KiCad changed it")


if __name__ == "__main__":
    unittest.main()
