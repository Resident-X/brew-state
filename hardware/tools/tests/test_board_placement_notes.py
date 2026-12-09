"""The hardware notes and the task definitions held to what the placement view command does, with no KiCad, resvg or render setup."""

from __future__ import annotations

import os
import unittest


REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


UNIT_READS = {
    "paths": [
        "taskfiles/hardware.yml",
        "Taskfile.yml",
        "hardware/README.md",
    ],
    "tools": [
        "python",
    ],
}


class Documentation(unittest.TestCase):
    """SOL-BOARD-LAYOUT-PLACEMENT-CHECKPOINTS.C1: One command draws a placement's unrouted connections and measures them."""

    def read(self, *path):
        with open(os.path.join(REPO, *path), encoding="utf-8") as handle:
            return handle.read()

    def test_the_guide_describes_the_command_as_it_describes_the_views_command(self):
        # SOL-BOARD-LAYOUT-PLACEMENT-CHECKPOINTS.C1: The hardware tools' guide describes the command as it describes the views command: its task, its outputs and their names, its measures, its refusals and stops, and the tools it needs.
        readme = self.read("hardware", "README.md")
        section = readme[readme.index("## The placement view"):]
        section = section[:section.index("\n## ")]
        for words in ("task hw:placement -- --board <board>.kicad_pcb --project <board>.kicad_pro --out <folder>",
                      "`placement`", "`index.txt`", "`index.json`", "`measures.txt`", "`measures.json`",
                      "minimum spanning tree", "Copper already laid is ignored", "total length", "each net's length",
                      "crossing", "intersect, touch or overlap", "outside", "courtyard", "listed in no region",
                      "a board KiCad's lock file shows open in an editor", "no minimum track width",
                      "an output folder inside any design's folder", "already holds files", "is missing",
                      "cannot be read", "recorded as `none`", "not on the board", "resvg", "KiCad", "`CANNOT RUN`",
                      "`UNREADABLE`", "`REFUSED`", "-r<row>c<column>"):
            with self.subTest(words=words):
                self.assertIn(words, section)
        taskfile = self.read("taskfiles", "hardware.yml")
        task = taskfile[taskfile.index("  hw:placement:"):]
        task = task[:task.index("\n\n")]
        for words in ("board_placement.py", "RESVG", "KICAD_CLI", "resvg 0.47 or newer", "layout-plan.md"):
            self.assertIn(words, task)
        test = taskfile[taskfile.index("  hw:test:"):]
        self.assertIn("the placement view", test.splitlines()[1], "hw:test's description names the tools it tests")
        self.assertIn("`task hw:placement`", readme[:readme.index("## The locked-copper check")])


if __name__ == "__main__":
    unittest.main()
