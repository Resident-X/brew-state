"""The KiCad result cache against the real kicad-cli, on copies of the proof design.

Every KiCad run of a check is counted. A check whose inputs an earlier one ran
must run KiCad not at all and report what that one did; a seeded fault must be
reported, after a clean run has filled the cache, as a check with no cache
reports it.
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
import board_views  # noqa: E402
import kicad_cache  # noqa: E402
import locked_copper  # noqa: E402

KICAD_CLI = os.environ.get("KICAD_CLI") or "kicad-cli"
RESVG = os.environ.get("RESVG") or "resvg"


UNIT_READS = {
    "paths": [
        "hardware/proof/gate-proof/",
    ],
    "committed": [
        "hardware/proof/gate-proof/",
        "hardware/proof/manufacturer-limits.yaml",
    ],
    "tools": [
        "python",
    ],
}


def setUpModule():
    board_fixtures.require_tools(KICAD_CLI)


@contextlib.contextmanager
def counted():
    """Every KiCad command that writes an output, as it is really run."""
    ran = []
    real = subprocess.run

    def run(command, *args, **kwargs):
        if command[0] == KICAD_CLI and "-o" in command:
            ran.append(command)
        return real(command, *args, **kwargs)

    with mock.patch.object(subprocess, "run", run):
        yield ran


@contextlib.contextmanager
def cache_named(folder):
    with mock.patch.dict(os.environ):
        os.environ.pop(kicad_cache.ENVIRONMENT, None)
        if folder:
            os.environ[kicad_cache.ENVIRONMENT] = folder
        yield


def verdict(status, text, root):
    """The report, its root taken out, and with it KiCad's unsteady naming of a line's items: their order, and for a
    missing connection which two of a net's items it names, such a line being read by its design, rule, net and
    message."""
    lines = []
    for line in text.replace(os.path.realpath(root), "<root>").replace(root, "<root>").splitlines():
        fields = line.split(" | ")
        if fields[0] == "VIOLATION" and len(fields) > 3:
            nets = sorted(set(re.findall(r"\[([^\]]*)\]", fields[3])))
            if fields[2] == "unconnected_items" and nets:
                fields[3] = "net " + ", ".join(nets)
            else:
                fields[3] = "; ".join(sorted(fields[3].split("; ")))
        lines.append(" | ".join(fields))
    return status, sorted(lines)


def line(rule, items, message="Missing connection between items", design="d/d.kicad_pro"):
    return f"VIOLATION | {design} | {rule} | {items} | {message}"


class TheComparisonStillTellsVerdictsApart(unittest.TestCase):
    PAD = "PTH pad 1 [/A] of R2 @ (45, 10) mm"
    SHORT = "Track [/A] on F.Cu, length 2.0000 mm @ (56, 9) mm"
    LONG = "Track [/A] on F.Cu, length 5.0000 mm @ (40, 9) mm"

    def same(self, one, other, status=(1, 1)):
        return verdict(status[0], "\n".join(one), "/r") == verdict(status[1], "\n".join(other), "/r")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_only_which_items_a_missing_connection_names_is_overlooked(self):
        first = line("unconnected_items", f"{self.PAD}; {self.SHORT}")
        self.assertTrue(self.same([first], [line("unconnected_items", f"{self.LONG}; {self.SHORT}")]))
        other_net = f"{self.PAD}; {self.SHORT}".replace("[/A]", "[/B]")
        for name, changed in (("another net", [line("unconnected_items", other_net)]),
                              ("another rule", [line("clearance", f"{self.PAD}; {self.SHORT}")]),
                              ("another message", [line("unconnected_items", self.PAD, "Something else")]),
                              ("another design", [line("unconnected_items", self.PAD, design="e/e.kicad_pro")]),
                              ("one more of the same", [first, first]),
                              ("none", [])):
            with self.subTest(name=name):
                self.assertFalse(self.same([first], changed))
        self.assertFalse(self.same([first], [first], status=(1, 0)))
        self.assertFalse(self.same([line("clearance", f"{self.PAD}; {self.SHORT}")],
                                   [line("clearance", f"{self.PAD}; {self.LONG}")]),
                         "another rule's items are compared")
        self.assertFalse(self.same([line("unconnected_items", "Footprint R1")],
                                   [line("unconnected_items", "Footprint R2")]),
                         "a line naming no net is compared by its items")


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="kicad-cache-real-")
        cls.addClassCleanup(temporary.cleanup)
        cls.top = temporary.name
        cls.cache = os.path.join(cls.top, "cache")
        os.makedirs(cls.cache)
        cls.clean, cls.clean_runs = cls.check(cls.cache)

    @classmethod
    def check(cls, cache, edit=None):
        """(the verdict, the KiCad commands run) of one check of a new copy of the proof design."""
        seed = board_prove.prepare(tempfile.mkdtemp(dir=cls.top))
        if edit is not None:
            edit(seed)
        board_prove.git(seed, "add", "-A")
        board_prove.git(seed, "commit", "-q", "--allow-empty", "-m", "seeded copy")
        out = io.StringIO()
        with cache_named(cache), counted() as ran:
            status = board_check.run(seed.root, KICAD_CLI, out=out)
        return verdict(status, out.getvalue(), seed.root), ran

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_repeated_check_runs_no_kicad_command_and_gives_the_first_runs_verdict(self):
        self.assertEqual(self.clean[0], 0, self.clean[1])
        self.assertGreaterEqual(len(self.clean_runs), 4)
        again, ran = self.check(self.cache)
        self.assertEqual(ran, [])
        self.assertEqual(again, self.clean)
        without, ran = self.check(None)
        self.assertEqual(len(ran), len(self.clean_runs))
        self.assertEqual(again, without)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_check_differing_only_in_a_record_runs_no_kicad_command(self):
        def record(seed):
            with open(os.path.join(seed.design, "parts-specification.yaml"), "a", encoding="utf-8") as handle:
                handle.write("# a record KiCad does not read\n")

        found, ran = self.check(self.cache, record)
        self.assertEqual(ran, [])
        self.assertEqual(found, self.clean)

    def assert_caught(self, edit, expected):
        """The seeded copy, checked after a clean one filled the cache, reports as it does with no cache, then repeats."""
        found, ran = self.check(self.cache, edit)
        self.assertTrue(ran, "a changed design was answered wholly from the cache")
        self.assertEqual(found[0], 1, found[1])
        self.assertTrue(any(line.startswith("VIOLATION") and expected in line for line in found[1]), found[1])
        without, _ = self.check(None, edit)
        self.assertEqual(found, without)
        again, ran = self.check(self.cache, edit)
        self.assertEqual(ran, [])
        self.assertEqual(again, found)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_layout_fault_is_caught_after_a_clean_run(self):
        self.assert_caught(board_prove.crowd, "clearance")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_schematic_fault_is_caught_after_a_clean_run(self):
        self.assert_caught(board_prove.drop_label, "pin_not_connected")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_fault_in_a_sub_sheet_alone_is_caught_after_a_clean_run_of_the_same_sheets(self):
        def sheeted(seed):
            board_prove.sheet_named("sub")(seed)

        def broken(seed):
            sheeted(seed)
            text = seed.read("sub.kicad_sch")
            start = text.index("(label ")
            depth = 0
            for end in range(start, len(text)):
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                if depth == 0:
                    break
            seed.write("sub.kicad_sch", text[:start] + text[end + 1:])

        whole, _ = self.check(self.cache, sheeted)
        found, ran = self.check(self.cache, broken)
        self.assertTrue(any("erc" in command for command in ran), "the sub-sheet change was answered from the cache")
        self.assertNotEqual(found, whole)
        without, _ = self.check(None, broken)
        self.assertEqual(found, without)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_rules_file_kicad_will_not_load_is_named_alike_from_the_cache(self):
        def typo(seed):
            seed.write(".kicad_dru", seed.read(".kicad_dru") + '(rule "typo"\n\t(constraint nonsense (min 1mm)))\n')

        self.assert_caught(typo, "rule 'typo'")


class OtherCallersOfTheRunner(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="kicad-cache-callers-")
        self.addCleanup(temporary.cleanup)
        self.top = temporary.name
        self.cache = os.path.join(self.top, "cache")
        os.makedirs(self.cache)
        self.folder = os.path.join(self.top, "gate-proof")
        shutil.copytree(os.path.join(board_prove.REPO, board_prove.DESIGN), self.folder)
        self.board = os.path.join(self.folder, "gate-proof.kicad_pcb")
        self.project = os.path.join(self.folder, "gate-proof.kicad_pro")

    def assert_untouched(self, call):
        """`call` gives the same result with a cache folder named as without, runs KiCad every time, and writes nothing there."""
        with cache_named(None), counted() as without:
            expected = call()
        with cache_named(self.cache), counted() as first, \
                mock.patch.object(kicad_cache, "load") as load, mock.patch.object(kicad_cache, "store") as store:
            self.assertEqual(call(), expected)
            self.assertEqual(call(), expected)
        self.assertTrue(without)
        self.assertEqual(len(first), 2 * len(without))
        load.assert_not_called()
        store.assert_not_called()
        self.assertEqual(os.listdir(self.cache), [])

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C8: Tests show that a KiCad run by a caller of the board check's runner other than the board check's own design checks, the layout review views tool and the locked copper check included, reads and writes no cache entry and is not reused within a run while a cache directory is named, and gives the same result as with none. Out of scope: those tools' own verdicts.
    def test_the_locked_copper_check(self):
        def confirm():
            out = io.StringIO()
            status = locked_copper.main(["--kicad-cli", KICAD_CLI, "confirm", "--class", "Mains",
                                         "--board", self.board, "--project", self.project], out=out)
            self.assertEqual(status, 0, out.getvalue())
            return out.getvalue()

        self.assert_untouched(confirm)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C8: Tests show that a KiCad run by a caller of the board check's runner other than the board check's own design checks, the layout review views tool and the locked copper check included, reads and writes no cache entry and is not reused within a run while a cache directory is named, and gives the same result as with none. Out of scope: those tools' own verdicts.
    def test_the_layout_review_views(self):
        with open(self.project, encoding="utf-8") as handle:
            data = json.load(handle)
        data["board"]["design_settings"]["rules"].update(min_track_width=0.2, min_clearance=0.2)
        with open(self.project, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)

        def views():
            folder = tempfile.mkdtemp(dir=self.top)
            out = io.StringIO()
            status = board_views.main(["--kicad-cli", KICAD_CLI, "--resvg", RESVG, "--board", self.board,
                                       "--project", self.project, "--class", "Mains", "--out",
                                       os.path.join(folder, "views")], out=out)
            self.assertEqual(status, 0, out.getvalue())
            with open(os.path.join(folder, "views", "index.json"), encoding="utf-8") as handle:
                return json.load(handle)["images"]

        self.assert_untouched(views)


if __name__ == "__main__":
    unittest.main()
