"""The hardware notes held to the files of the main board's tracked layout chain, with no KiCad run."""

from __future__ import annotations

import os
import unittest


REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
FOLDER = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
CHAIN = os.path.join(FOLDER, "layout-chain")


UNIT_READS = {
    "paths": [
        "hardware/README.md",
        "hardware/sunbeam-em7000/main-board/layout-chain/*",
    ],
    "tools": [
        "python",
    ],
}


class TheNotesDescribeTheChain(unittest.TestCase):
    def section(self):
        with open(os.path.join(REPO, "hardware", "README.md"), encoding="utf-8") as handle:
            text = handle.read()
        start = text.index("## The main board's layout chain")
        return text[start:text.index("\n## ", start + 5)]

    def test_the_hardware_notes_give_the_command_inputs_outputs_tables_and_prerequisites_and_name_every_tracked_file(self):
        """The notes read clause by clause: the command, the inputs, the outputs, the board folder tables read and the prerequisites."""
        # SOL-BOARD-METHOD-SCRIPTED-LAYOUT-TOOLS-ARE-TRACKED-AND-REUSED-BY-THE-NEXT-BOARD.C5: The block scripts and coordinate tables that draw the main board's copper are tracked in the main board's folder with paths relative to the repository, and running the chain runner over them from the placed board writes the same mains and low-voltage copper the committed board holds. This does not cover the wall board's scripts, which its own work delivers.
        section = self.section()
        for clause in ("**Command**", "**Inputs**", "**Outputs**", "**The tables it reads", "**Prerequisites**", "hardware/tools/chain_runner.py",
                       "hardware/sunbeam-em7000/main-board/layout-chain/chain.json", "KICAD_PYTHON", "KICAD_CLI", "KICAD_FOOTPRINTS"):
            self.assertIn(clause, section)
        for name in sorted(os.listdir(CHAIN)):
            if os.path.isfile(os.path.join(CHAIN, name)) and not name.endswith(".pyc"):
                self.assertIn(name, section, name)
        self.assertNotRegex(section, r"/Users/|real5")


if __name__ == "__main__":
    unittest.main()
