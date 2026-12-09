"""The pre-order check checks, and lists the reads of, one design at a time.

Each board design is a verification unit of its own, so a build round can check
only the designs whose reads changed. These cases drive the check's own command
line over synthetic designs in throwaway git repositories. KiCad's own checks are
stood in for by recording which designs the check asked to judge, since what is
under test is which designs are checked and which reads are attributed to each,
not the rules a design is judged by.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402

UNIT_READS = {
    "tools": [
        "git",
        "python",
    ],
}

SCHEMATIC = '(kicad_sch (version 20250114) (generator "eeschema"))\n'

RECORD = """\
standard: synthetic
mains_to_low_voltage:
  clearance_mm: 6.4
  creepage_mm: 6.4
"""


class Repository(unittest.TestCase):
    """A throwaway git repository holding synthetic designs."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = os.path.realpath(scratch.name)
        self.git("init", "-q")

    def git(self, *arguments: str) -> None:
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@invalid", *arguments],
                       check=True, capture_output=True)

    def write(self, path: str, text: str = "") -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    def design(self, folder: str) -> str:
        for suffix, text in ((".kicad_pro", "{}\n"), (".kicad_pcb", "(kicad_pcb)\n"), (".kicad_sch", SCHEMATIC)):
            self.write(f"{folder}/board{suffix}", text)
        return f"{folder}/board.kicad_pro"

    def track(self) -> None:
        self.git("add", "-A")

    def main(self, *arguments: str):
        out, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(error):
            status = board_check.main(["--root", self.root, *arguments])
        return status, out.getvalue().splitlines(), error.getvalue()


class ANamedDesignIsCheckedAlone(Repository):
    """--design checks only the design it names and reports it as the full run does."""

    #: What the stand-in for KiCad's checks finds in each design: one violation in two, none in one.
    FOUND = {"hw/m/one/board.kicad_pro": [], "hw/m/two/board.kicad_pro": [
        board_check.Violation("hw/m/two/board.kicad_pro", "clearance", "pad 1 of R1", "too close")]}

    def check(self, *arguments: str):
        checked = []

        def judge(design, repository, kicad_cli, yaml, today, already, read=None, accepted=None, warnings=None,
                  aged=None):
            checked.append(design.project)
            read.append(("rule", "VARIABLE", f"figure of {design.project}"))
            return list(self.FOUND[design.project]) + list(already)

        with mock.patch.object(board_check, "require_kicad", return_value="10.0.7") as kicad, \
                mock.patch.object(board_check, "isolate_kicad", return_value={}), \
                mock.patch.object(board_check, "check_design", side_effect=judge):
            status, lines, error = self.main("--kicad-cli", "kicad-cli", *arguments)
        return status, lines[1:], error, checked, kicad.called

    @staticmethod
    def of(lines, project):
        """The lines the report gives one design: its verdict, figures and findings."""
        return [line for line in lines if line.split(" | ")[1:2] == [project]]

    def test_a_named_design_is_the_only_one_checked_and_gets_the_full_runs_verdict_and_findings(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        one, two = self.design("hw/m/one"), self.design("hw/m/two")
        self.track()
        full_status, full, _, full_checked, _ = self.check()
        self.assertEqual((1, [one, two]), (full_status, full_checked))
        for project, expected_status in ((one, 0), (two, 1)):
            with self.subTest(design=project):
                status, lines, error, checked, _ = self.check("--design", project)
                self.assertEqual(([project], expected_status, ""), (checked, status, error))
                self.assertEqual(self.of(full, project), self.of(lines, project))
                self.assertTrue(self.of(lines, project))
                self.assertEqual([], [line for line in lines if line.split(" | ")[1:2] not in ([project], ["PASS"], ["FAIL"])
                                      and not line.startswith("RESULT")])
                self.assertEqual("RESULT | " + ("PASS | all 1 designs passed" if expected_status == 0
                                                else "FAIL | 1 of 1 designs failed"), lines[-1])

    def test_a_name_that_is_not_a_tracked_design_is_refused_naming_it_before_kicad_is_asked_for(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        self.design("hw/m/one")
        self.track()
        loose = self.design("hw/m/loose")
        for name in (loose, "hw/m/gone/board.kicad_pro", "hw/m/one/board.kicad_sch"):
            with self.subTest(name=name):
                status, lines, error, checked, asked_kicad = self.check("--design", name)
                self.assertEqual((1, [], [], False), (status, lines, checked, asked_kicad))
                self.assertIn(f"{name} is not the project file of a design git tracks", error)
                listed_status, listed, listed_error = self.main("--list-reads", "--design", name)
                self.assertEqual((1, []), (listed_status, listed))
                self.assertIn(f"{name} is not the project file of a design git tracks", listed_error)


class OrphanDiscoveryIsAUnitOfItsOwn(ANamedDesignIsCheckedAlone):
    """--orphans-only judges the tracked layouts and schematics that belong to no design, which --design drops."""

    def orphans(self, *arguments: str):
        with mock.patch.object(board_check, "require_kicad", side_effect=AssertionError("KiCad is not needed")), \
                mock.patch.object(board_check, "check_design", side_effect=AssertionError("no design is checked")):
            return self.main("--orphans-only", *arguments)

    def test_a_tracked_layout_beside_no_project_fails_the_orphans_only_mode_naming_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        self.design("hw/m/one")
        self.write("hw/m/stray/loose.kicad_pcb", "(kicad_pcb)\n")
        self.track()
        status, lines, error = self.orphans()
        self.assertEqual((1, ""), (status, error))
        self.assertIn("DESIGN | hw/m/stray/loose.kicad_pcb | FAIL | 1 violation", lines)
        self.assertTrue(any("a layout is tracked without being part of any board design" in line for line in lines))
        self.assertEqual("RESULT | FAIL | 1 of 1 designs failed", lines[-1])
        # --design leaves the orphan to this mode, as the full run's verdict on one design does.
        status, lines, _, checked, _ = self.check("--design", "hw/m/one/board.kicad_pro")
        self.assertEqual((0, ["hw/m/one/board.kicad_pro"]), (status, checked))

    def test_deleting_a_designs_project_file_fails_on_its_orphaned_layout_and_schematic(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        self.design("hw/m/one")
        two = self.design("hw/m/two")
        self.track()
        self.git("rm", "-q", "-f", two)
        status, lines, error = self.orphans()
        self.assertEqual((1, ""), (status, error))
        self.assertEqual({"hw/m/two/board.kicad_pcb", "hw/m/two/board.kicad_sch"},
                         {line.split(" | ")[1] for line in lines if line.startswith("DESIGN | ") and " | FAIL" in line})
        self.assertEqual("RESULT | FAIL | 2 of 2 designs failed", lines[-1])

    def test_every_layout_and_schematic_belonging_to_a_design_passes_without_asking_kicad(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        self.design("hw/m/one")
        self.track()
        status, lines, error = self.orphans()
        self.assertEqual((0, "", "RESULT | PASS | all 0 designs passed"), (status, error, lines[-1]))

    def test_a_repository_tracking_no_design_still_fails_as_the_full_run_does(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        self.write("notes.md", "x\n")
        self.track()
        status, lines, _ = self.orphans()
        self.assertEqual(1, status)
        self.assertTrue(any("no board design was found" in line for line in lines))

    def test_the_mode_is_refused_beside_a_design_name_or_a_listing(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        one = self.design("hw/m/one")
        self.track()
        for extra in (("--design", one), ("--list-reads",)):
            with self.subTest(extra=extra), self.assertRaises(SystemExit) as stop:
                self.orphans(*extra)
            self.assertEqual(2, stop.exception.code)


class EachDesignsReadsAreListedApartAndTheSharedOnesMarked(Repository):
    def listing(self, *arguments: str):
        with mock.patch.object(board_check, "require_kicad", side_effect=AssertionError("KiCad is not needed to list")):
            status, lines, error = self.main("--list-reads", *arguments)
        self.assertEqual((0, ""), (status, error))
        return lines

    def by_owner(self):
        found = {}
        for line in self.listing():
            owner, path = line.split(" | ")
            found.setdefault(owner, set()).add(path)
        return found

    def test_a_record_above_two_designs_is_marked_shared_and_each_designs_own_reads_stay_apart(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        one, two = self.design("hw/m/one"), self.design("hw/m/two")
        self.write("hw/m/separation-basis.yaml", RECORD)
        self.write("hw/manufacturer-limits.yaml", "limits: synthetic\n")
        self.track()
        owners = self.by_owner()
        self.assertEqual({"shared", one, two}, set(owners))
        self.assertEqual({"hw/m/separation-basis.yaml", "hw/manufacturer-limits.yaml"}, owners["shared"])
        self.assertIn("hw/m/one/", owners[one])
        self.assertIn("hw/m/two/", owners[two])
        self.assertFalse([path for path in owners[one] if path.startswith("hw/m/two")])
        self.assertFalse([path for path in owners[two] if path.startswith("hw/m/one")])
        self.assertFalse(owners["shared"] & (owners[one] | owners[two]))
        # One design's own listing holds the shared reads with its own, and nothing of the other's.
        alone = set(self.listing("--design", one))
        self.assertEqual(owners[one] | owners["shared"], alone)

    def test_a_record_beside_one_design_is_that_designs_alone_and_not_shared(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        one, two = self.design("hw/m/one"), self.design("hw/m/two")
        self.write("hw/m/one/separation-basis.yaml", RECORD)
        self.write("hw/m/two/separation-basis.yaml", RECORD)
        self.write("hw/m/separation-basis.yaml", RECORD)
        self.track()
        owners = self.by_owner()
        self.assertNotIn("shared", owners)
        self.assertIn("hw/m/one/separation-basis.yaml", owners[one])
        self.assertNotIn("hw/m/one/separation-basis.yaml", owners[two])
        self.assertIn("hw/m/two/separation-basis.yaml", owners[two])
        # The record above both is held by neither: each design's nearer record wins.
        self.assertNotIn("hw/m/separation-basis.yaml", owners[one] | owners[two])
        self.assertNotIn("hw/m/two/separation-basis.yaml", set(self.listing("--design", one)))

    def test_the_checks_own_code_is_shared_by_every_design_in_this_repository(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C8: The board check accepts the name of one tracked design and checks only that design, giving the verdict and findings the full run gives for it. It refuses, naming it, a design that is not tracked. Its read listing states each design's reads apart from the others, and marks as shared the reads every design has: the tool code, the manufacturer record and other records found above the designs. Tests over synthetic designs drive each of the following, and each test fails if the designs checked or the reads attributed are wrong: - a named design; - an untracked name; - two designs sharing a record; - a design-local record. Out of scope: the design rules the check applies.
        repository = os.path.dirname(os.path.dirname(TOOLS))
        shared = board_check.tool_code(repository)
        self.assertIn("hardware/tools/board_check.py", shared)
        self.assertIn("hardware/tools/sexpr.py", shared)
        self.assertFalse([path for path in shared if not path.startswith("hardware/tools/")], shared)


if __name__ == "__main__":
    unittest.main()
