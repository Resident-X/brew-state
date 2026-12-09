"""The hardware notes, the method and the task definitions held to what the views command does, with no KiCad run."""

from __future__ import annotations

import os
import sys
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_views  # noqa: E402
from review_kit import messages  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


UNIT_READS = {
    "paths": [
        "taskfiles/hardware.yml",
        "Taskfile.yml",
        "docs/board-design-method.md",
        "hardware/README.md",
    ],
    "tools": [
        "python",
    ],
}


class Documentation(unittest.TestCase):
    """SOL-BOARD-REVIEW-RENDER-VIEWS.C1: One task-runner command renders every layout review view of a board from its design files."""

    def read(self, *path):
        with open(os.path.join(REPO, *path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_command_its_views_and_its_tools_are_named_in_the_method_and_the_readme(self):
        """SOL-BOARD-REVIEW-RENDER-VIEWS.C1: One task-runner command renders every layout review view of a board from its design files."""
        readme, method = self.read("hardware", "README.md"), self.read("docs", "board-design-method.md")
        taskfile = self.read("taskfiles", "hardware.yml")
        task = taskfile[taskfile.index("  hw:views:"):]
        task = task[:task.index("\n\n")]
        for name, text in (("README", readme), ("method", method), ("task", task)):
            with self.subTest(document=name):
                for words in ("task hw:views", "resvg", "RESVG=/path/to/resvg"):
                    self.assertIn(words, text)
        for name, text in (("README", readme), ("method", method)):
            with self.subTest(document=name):
                self.assertIn("https://github.com/linebender/resvg/releases", text)
                self.assertIn(f"resvg {board_views.MIN_RESVG[0]}.{board_views.MIN_RESVG[1]}", text)
                for route in ("resvg-win64.zip", "brew install resvg", "cargo install resvg", "https://rustup.rs/"):
                    self.assertIn(route, text)
                self.assertIn("1568", text)
        self.assertIn(f"resvg {board_views.MIN_RESVG[0]}.{board_views.MIN_RESVG[1]} or newer", task)
        tools = method[method.index("## Tools"):method.index("KiCad's bundled Python is the one")]
        for font in ("DejaVu Sans Mono", "https://dejavu-fonts.github.io/", "Menlo", "Consolas"):
            with self.subTest(font=font):
                self.assertIn(font, readme)
                self.assertIn(font, tools)
        self.assertIn("resvg and a monospaced font for the captions", method)
        for name, text in (("README", readme), ("method", method)):
            with self.subTest(document=name):
                self.assertIn("whose nearest pad is closest to it", text)
                self.assertIn("as having no decoupling parts", text)
                # A crop is widened to the narrowest image, so it can take in a neighbour's parts: the docs promise
                # only what is delivered, that a crop frames and names its own and draws the rest unnamed.
                self.assertIn(f"A crop is at least {board_views.MIN_WIDTH_PX} pixels wide", text)
                self.assertIn("A crop is framed on, and names, only its own circuit and that circuit's decoupling "
                              "parts", text)
                self.assertIn("drawn but not named", text)
                self.assertNotIn("never shows another circuit's decoupling", text)
                self.assertIn("not itself an integrated circuit, with its two pads on two different nets", text)
        self.assertIn("Each of them, whatever the reason, is also reported as a `MODEL` line", readme)
        self.assertNotIn("A model KiCad cannot find is also reported as a `MODEL` line", readme)
        self.assertIn("each part the three-dimensional views draw without its model, whatever the reason", method)
        views = readme[readme.index("## The layout review views"):]
        self.assertIn("a board KiCad's lock file shows open in an editor", views)
        self.assertIn("told apart even where letter case is not", views)
        for view in ("layer-<layer>", "assembly-top", "net-<net>", "classes", "crop-<reference>", "3d-top",
                     "3d-angled", "index.txt", "index.json", "facts.txt", "facts.json"):
            self.assertIn(view, readme)
        self.assertIn("pixels per millimetre = 3 / (the smaller of the board's minimum track width and minimum "
                      "clearance, in millimetres)", method)
        self.assertIn("https://platform.claude.com/docs/en/build-with-claude/vision, read on 2026-10-13", method)
        self.assertIn("1568 visual patches of 28 by 28 pixels", method)
        section = method[method.index("## Layout review views"):]
        for view in ("layer-<layer>", "assembly-top", "net-<net>", "classes", "crop-<reference>", "3d-angled"):
            self.assertIn(view, section)
        for fact in ("rule area", "cannot find", "zoomed out", "not carried", "reaching past the outline",
                     "every two-dimensional view that shows one of its layers", "do not draw rule areas",
                     "pcb export glb"):
            with self.subTest(fact=fact):
                self.assertIn(fact, readme)
                self.assertIn(fact, section)
        self.assertIn("KiCad 10.0", readme)

    def test_the_readme_and_the_method_state_the_net_view_rule_the_index_fields_and_the_stream_limit(self):
        """SOL-BOARD-REVIEW-NET-VIEWS-DRAW-ONLY-TILES-HOLDING-THE-NET.C4: The hardware notes (hardware/README.md) and the board design method (docs/board-design-method.md) each state, where they describe the net views and the critical-routing review's shared context, that a net's view holds only the tiles with some of the net's copper, that the index lists the tiles written and the count left out for each net, and that the review kit refuses a shared context over 268,435,456 characters before any session starts, with the figure's source, the agent command line's own refusal and the version it was read from, and the method's rule for which tiles a verdict rests on is corrected to read every written tile of a net, a tile not written holding none of that net. Each statement is checked against the delivered command and kit, clause by clause, and the text that said every net is written as the full grid of tiles is corrected in each place that said it. Out of scope: the other sections of the method and the notes, which this item leaves as they are."""
        readme, method = self.read("hardware", "README.md"), self.read("docs", "board-design-method.md")
        flat = {"README": " ".join(readme.split()), "method": " ".join(method.split())}
        for name, text in flat.items():
            with self.subTest(document=name):
                self.assertRegex(text, r"hold(ing)? some of (the|that) net's copper")
                self.assertIn("NET TILES", text)
                self.assertIn("left out", text)
                self.assertIn(f"{messages.STREAM_LIMIT:,} characters", text, "the figure is the kit's constant")
                self.assertIn("2.1.304", text)
                self.assertIn("before any session starts", text)
        self.assertIn("a tile not written holds none of that net", flat["method"])
        self.assertIn("every written tile", flat["method"])
        self.assertNotIn("an item judged over the whole board on every tile.", flat["method"])
        self.assertIn("none left out", flat["README"])
        self.assertIn("`net_tiles`", flat["README"])


if __name__ == "__main__":
    unittest.main()
