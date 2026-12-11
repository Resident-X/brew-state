#!/usr/bin/env python3
"""The history command's frozen-pass mode, run on throwaway git repositories with their trees left uncommitted.

The command is run as the round runs it, from inside the repository, so each case also shows what a reader of its
output is told.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_history  # noqa: E402
from board_history_fixtures import Base, CRITICAL_ROWS, HAND, LOCKED, PLAN, ROUTED, Repo, board, critical, critical_pass, track  # noqa: E402,F401

EDITED = ["| WORK-1 | judgement | quality | pass | net-A, whole board, looked at again | |", CRITICAL_ROWS[1]]
ADVICE = "a re-route is recorded by appending the next pass, never by editing a routed one"
RELOCKED = track((5, 9), (20, 9), "A", True)
REROUTED = track((5, 11), (20, 11), "GND", False)


UNIT_READS = {
    "paths": [
        "hardware/tools/tests/",
    ],
    "products": [
        "unit-declarations",
    ],
    "tools": [
        "python",
    ],
}


class Frozen(Base):
    def routed_once(self, folder=None):
        """A placed board with pass 1 recorded and the router run; the Board judged commit."""
        if folder:
            self.repo.folder = folder
            os.makedirs(os.path.join(self.repo.path, folder))
        self.repo.placed()
        judged = self.repo.routed()
        self.repo.commit(message="b: critical routing pass 1",
                         critical=critical([critical_pass(1, judged, folder=folder)]))
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: router")
        return judged

    def routed_twice(self):
        judged = self.routed_once()
        self.repo.commit(board(copper=[LOCKED]), "b: remove the router's copper")
        second = self.repo.commit(board(copper=[RELOCKED]), "b: re-route A, locked")
        self.repo.commit(message="b: pass 2", critical=critical([critical_pass(1, judged), critical_pass(2, second)]))
        self.repo.commit(board(copper=[RELOCKED, REROUTED]), "b: router again")
        return judged, second

    def edit(self, *passes):
        """The plan rewritten with these passes and left uncommitted."""
        self.repo.plan(critical=critical(passes))

    def frozen(self, cwd=None):
        """The exit status, the report's lines and the JSON document of the mode run from inside `cwd`."""
        command = [sys.executable, os.path.join(TOOLS, "board_history.py"), "--frozen"]
        text = subprocess.run(command, cwd=cwd or self.repo.path, capture_output=True, text=True)
        data = subprocess.run(command + ["--json"], cwd=cwd or self.repo.path, capture_output=True, text=True)
        self.assertEqual(data.returncode, text.returncode, text.stderr + data.stderr)
        return text.returncode, text.stdout.splitlines(), json.loads(data.stdout)

    def assertAllowed(self):
        status, lines, document = self.frozen()
        self.assertEqual(status, 0, "\n".join(lines))
        self.assertEqual(document["result"], "PASS")
        self.assertTrue(lines[-1].startswith("RESULT | PASS |"), lines[-1])
        return document

    def assertRefusedChange(self, *words, board="b/b.kicad_pcb", number=1, also=()):
        status, lines, document = self.frozen()
        self.assertEqual(status, 1, "\n".join(lines))
        self.assertEqual(document["result"], "FAIL")
        (run,) = document["runs"]
        failed = [check for check in run["checks"] if check["verdict"] == "FAIL"]
        self.assertEqual({check["check"] for check in failed}, {f"pass {number} frozen", *also}, failed)
        printed = [line for line in lines
                   if any(line.startswith(f"CHECK | {check} | FAIL | ") for check in (f"pass {number} frozen", *also))]
        for word in (board, f"pass {number}", ADVICE) + words:
            self.assertTrue(any(word in check["detail"] for check in failed), f"{word}: {failed}")
            self.assertTrue(any(word in line for line in printed), f"{word}: {lines}")


class ARoutedPassIsFrozen(Frozen):
    def test_an_unchanged_pass_passes_with_the_tree_differing_from_the_last_commit(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.write("b/b.kicad_pcb", board((22, 10), copper=[LOCKED, ROUTED]))
        self.repo.write("untracked.txt", "new\n")
        self.repo.plan(placement="## Placement\n\nan edit outside the passes\n")
        document = self.assertAllowed()
        (run,) = document["runs"]
        self.assertEqual((run["board"], run["mode"]), ("b/b.kicad_pcb", "frozen"))
        self.assertEqual([check["check"] for check in run["checks"]], ["pass 1 frozen"])
        self.assertIn("as it stood before the router's commit", run["checks"][0]["detail"])

    def test_an_edited_row_fails_naming_the_board_the_pass_and_the_first_differing_line(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.edit(critical_pass(1, judged, EDITED))
        self.assertRefusedChange(f"first at '{board_history.clean(EDITED[0])}'")

    def test_an_edit_the_branch_has_already_committed_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.commit(message="b: a figure edited", critical=critical([critical_pass(1, judged, EDITED)]))
        self.assertRefusedChange("looked at again")

    def test_a_line_added_after_the_last_routed_pass_is_a_change_to_it(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.edit(critical_pass(1, judged) + "\nA note added later.\n")
        self.assertRefusedChange("first at 'A note added later.'")

    def test_a_routed_pass_removed_from_the_section_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged, second = self.routed_twice()
        self.edit(critical_pass(1, judged))
        self.assertRefusedChange("is missing from the working tree's b/layout-plan.md", "first at '### Pass 2'",
                                 number=2)

    def test_a_routed_pass_goes_missing_with_the_section_the_plan_or_the_placement_heading(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        plan = os.path.join(self.repo.path, "b", "layout-plan.md")
        gone = ("frozen plan",)
        for how, change, also in (
                ("the section removed", lambda: self.repo.write("b/layout-plan.md", PLAN), gone),
                ("the plan deleted", lambda: os.remove(plan), gone),
                ("the plan's removal staged", lambda: self.repo.git("rm", "-q", "b/layout-plan.md"), gone),
                ("the pass's heading retitled", lambda: self.repo.write(
                    "b/layout-plan.md",
                    Path(plan).read_text(encoding="utf-8").replace("### Pass 1", "### Pass 1 (old)")), ())):
            with self.subTest(how=how):
                self.repo.git("reset", "-q", "--hard")
                change()
                self.assertRefusedChange("is missing from the working tree's", also=also)

    def test_an_edit_to_the_pass_hidden_behind_an_unedited_copy_of_it_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.edit(critical_pass(1, judged, EDITED), critical_pass(1, judged))
        self.assertRefusedChange("looked at again")

    def test_editing_the_passs_own_fields_does_not_move_what_it_is_compared_with(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        head = self.repo.git("rev-parse", "HEAD")
        for cited in (head, "0123456789abcdef0123456789abcdef01234567", "none yet"):
            with self.subTest(cited=cited):
                self.edit(critical_pass(1, cited))
                self.assertRefusedChange("Board judged")

    def test_an_earlier_pass_is_frozen_after_a_later_one_was_appended(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged, second = self.routed_twice()
        self.assertAllowed()
        self.edit(critical_pass(1, judged, EDITED), critical_pass(2, second))
        self.assertRefusedChange("looked at again")
        self.edit(critical_pass(1, judged), critical_pass(2, second, EDITED))
        self.assertRefusedChange("looked at again", number=2)


class ACommittedChangeDoesNotHide(Frozen):
    def commit(self, *passes, message="b: the passes rewritten"):
        self.repo.commit(message=message, critical=critical(passes))

    def test_a_routed_first_pass_removed_and_committed_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged, second = self.routed_twice()
        self.commit(critical_pass(2, second))
        self.assertRefusedChange("is missing from the working tree's b/layout-plan.md", "first at '### Pass 1'")

    def test_a_routed_later_pass_removed_and_committed_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged, second = self.routed_twice()
        self.commit(critical_pass(1, judged))
        self.assertRefusedChange("is missing from the working tree's b/layout-plan.md", "first at '### Pass 2'",
                                 number=2)

    def test_a_row_edited_with_the_board_judged_field_moved_and_committed_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        for cited in ("0123456789abcdef0123456789abcdef01234567", self.repo.git("rev-parse", "HEAD"), "none yet"):
            with self.subTest(cited=cited):
                self.commit(critical_pass(1, cited, EDITED))
                self.assertRefusedChange("first at '", "Board judged")

    def test_a_routed_pass_removed_committed_and_later_commits_made_still_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        self.repo.commit(message="b: the section removed", critical="")
        self.repo.commit(message="b: something else")
        self.assertRefusedChange("is missing from the working tree's")

    def test_the_placement_heading_removed_and_committed_fails_beside_another_board(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        os.makedirs(os.path.join(self.repo.path, "other"))
        self.repo.write("other/o.kicad_pcb", board())
        self.repo.write("other/layout-plan.md", "## Placement\n")
        self.repo.commit(message="b: the heading removed", placement="")
        status, lines, document = self.frozen()
        self.assertEqual(status, 1, "\n".join(lines))
        runs = {run["board"]: run for run in document["runs"]}
        self.assertEqual(sorted(runs), ["b/b.kicad_pcb", "other/o.kicad_pcb"])
        self.assertEqual(runs["other/o.kicad_pcb"]["result"], "PASS")
        (failed,) = [check for check in runs["b/b.kicad_pcb"]["checks"] if check["verdict"] == "FAIL"]
        self.assertEqual(failed["check"], "frozen plan")
        for word in ("b/b.kicad_pcb: b/layout-plan.md holds no `## Placement` heading", "routed pass 1", ADVICE):
            self.assertIn(word, failed["detail"])

    def test_the_plan_removed_and_committed_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        self.repo.git("rm", "-q", "b/layout-plan.md")
        self.repo.git("commit", "-q", "-m", "b: the plan removed")
        self.assertRefusedChange("b/layout-plan.md is gone", "is missing from the working tree's",
                                 also=("frozen plan",))

    def test_a_routed_board_removed_whole_is_retired_uncommitted_and_committed(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        for commit in (False, True):
            with self.subTest(committed=commit):
                if commit:
                    self.repo.git("commit", "-q", "-m", "b: the design is removed")
                else:
                    self.repo.git("rm", "-q", "-r", "b")
                (run,) = self.assertAllowed()["runs"]
                self.assertEqual((run["board"], [check["check"] for check in run["checks"]]),
                                 ("b/b.kicad_pcb", ["retired"]))

    def test_the_board_file_alone_removed_with_its_plan_kept_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        self.repo.git("rm", "-q", "b/b.kicad_pcb")
        for commit in (False, True):
            with self.subTest(committed=commit):
                if commit:
                    self.repo.git("commit", "-q", "-m", "b: the board file removed")
                status, lines, _ = self.frozen()
                # Committed, the plan left beside no board is also refused.
                self.assertEqual(status, 2 if commit else 1, "\n".join(lines))
                self.assertTrue(any(line.startswith("CHECK | frozen plan | FAIL | ")
                                    and "the board file b/b.kicad_pcb is gone" in line for line in lines), lines)

    def test_a_board_file_added_again_or_replaced_under_another_name_is_a_new_board(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        for name in ("b.kicad_pcb", "other.kicad_pcb"):
            with self.subTest(added=name):
                self.repo = Repo(self)
                judged = self.routed_once()
                self.repo.git("rm", "-q", "b/b.kicad_pcb")
                self.repo.git("commit", "-q", "-m", "b: the board file removed")
                self.repo.write(f"b/{name}", board())
                self.repo.commit(message="b: a board added, the routed pass dropped", critical="")
                for run in self.assertAllowed()["runs"]:
                    self.assertEqual(run["board"], f"b/{name}")
                    self.assertNotIn(judged[:12], json.dumps(run))

    def test_a_pass_first_committed_with_an_earlier_passs_board_judged_field_takes_the_corrected_one(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.commit(board(copper=[LOCKED]), "b: remove the router's copper")
        second = self.repo.commit(board(copper=[RELOCKED]), "b: re-route A, locked")
        self.commit(critical_pass(1, judged), critical_pass(2, judged))
        self.commit(critical_pass(1, judged), critical_pass(2, second))
        (run,) = self.assertAllowed()["runs"]
        self.assertIn("is not frozen", run["checks"][1]["detail"])
        self.edit(critical_pass(1, judged), critical_pass(2, second, EDITED))
        self.assertAllowed()
        # Once a router runs after the correction, the pass is frozen as it stood before that router.
        self.repo.git("checkout", "-q", "b/layout-plan.md")
        self.repo.commit(board(copper=[RELOCKED, REROUTED]), "b: router again")
        self.assertAllowed()
        self.commit(critical_pass(1, judged), critical_pass(2, second, EDITED))
        self.assertRefusedChange("looked at again", number=2)

    def test_a_change_committed_after_a_folder_rename_fails_and_the_rename_alone_does_not(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once(folder="alpha")
        self.repo.rename("beta")
        self.commit(critical_pass(1, judged, folder="beta"))
        (run,) = self.assertAllowed()["runs"]
        self.assertEqual(run["board"], "beta/b.kicad_pcb")
        self.commit(critical_pass(1, judged, EDITED, folder="beta"))
        self.assertRefusedChange("looked at again", board="beta/b.kicad_pcb")

    def test_an_appended_pass_and_an_unrouted_pass_committed_pass(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.commit(board(copper=[LOCKED]), "b: remove the router's copper")
        second = self.repo.commit(board(copper=[RELOCKED]), "b: re-route A, locked")
        self.commit(critical_pass(1, judged), critical_pass(2, second))
        self.commit(critical_pass(1, judged), critical_pass(2, second, EDITED))
        self.assertAllowed()
        self.commit(critical_pass(1, judged))
        self.assertAllowed()

    def test_a_first_record_naming_no_commit_is_read_from_the_record_that_names_one(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.placed()
        judged = self.repo.routed()
        self.commit(critical_pass(1, "none yet"))
        self.commit(critical_pass(1, judged))
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: router")
        self.assertAllowed()
        self.commit(critical_pass(1, "none yet", EDITED))
        self.assertRefusedChange("Board judged")

    def test_an_earlier_designs_passes_carried_into_a_new_boards_plan_are_not_frozen(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        carried = critical([critical_pass(1, judged)])
        self.repo.remove()
        self.repo.restart("c")
        self.repo.commit(board(), "c: the new board, seeded with the earlier plan", placement="## Placement\n",
                         critical=carried)
        self.repo.commit(message="c: the carried pass dropped", critical="")
        runs = {run["board"]: run for run in self.assertAllowed()["runs"]}
        (check,) = runs["c/b.kicad_pcb"]["checks"]
        self.assertEqual((check["check"], check["verdict"]), ("pass 1 frozen", "PASS"), check)
        self.assertIn("is not frozen", check["detail"])
        # The earlier design itself, removed whole, is retired.
        self.assertEqual([check["check"] for check in runs["b/b.kicad_pcb"]["checks"]], ["retired"])


class WhatIsNotFrozen(Frozen):
    def test_a_pass_with_no_router_commit_may_change(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.placed()
        judged = self.repo.routed()
        self.repo.commit(message="b: pass 1", critical=critical([critical_pass(1, judged)]))
        self.edit(critical_pass(1, judged, EDITED))
        (run,) = self.assertAllowed()["runs"]
        self.assertIn("is not frozen", run["checks"][0]["detail"])
        self.repo.plan(critical="")
        self.assertAllowed()

    def test_a_new_pass_appended_after_the_last_is_allowed_uncommitted_and_committed_before_its_router(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.commit(board(copper=[LOCKED]), "b: remove the router's copper")
        second = self.repo.commit(board(copper=[RELOCKED]), "b: re-route A, locked")
        self.edit(critical_pass(1, judged), critical_pass(2, second))
        (run,) = self.assertAllowed()["runs"]
        self.assertEqual([check["check"] for check in run["checks"]], ["pass 1 frozen", "pass 2 frozen"])
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "b: pass 2")
        self.edit(critical_pass(1, judged), critical_pass(2, second, EDITED))
        self.assertAllowed()

    def merged_router(self):
        """Pass 1 recorded; a side line forked from there; the router's copper first appearing in the merge."""
        self.repo.placed()
        judged = self.repo.routed()
        self.repo.commit(message="b: pass 1", critical=critical([critical_pass(1, judged)]))
        self.repo.git("checkout", "-q", "-b", "side")
        self.repo.git("commit", "-q", "--allow-empty", "-m", "side")
        self.repo.git("checkout", "-q", "main")
        self.repo.merge("side", board(copper=[LOCKED, ROUTED]), "b: router in a merge")
        return judged

    def test_router_copper_first_appearing_in_a_merge_holds_the_pass_as_routed(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.merged_router()
        self.edit(critical_pass(1, judged, EDITED))
        self.assertRefusedChange("cannot be told from history", "merge commit")

    def test_a_side_line_adding_its_own_copper_before_the_router_holds_the_pass_as_routed(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        head = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.git("checkout", "-q", "-b", "side", "HEAD~1")
        self.repo.commit(board(copper=[LOCKED, REROUTED]), "side: its own unlocked track")
        self.repo.git("checkout", "-q", "main")
        self.repo.merge("side", board(copper=[LOCKED, ROUTED, REROUTED]), "b: merge the side line")
        self.assertNotEqual(head, self.repo.git("rev-parse", "HEAD").strip())
        self.edit(critical_pass(1, judged, EDITED))
        self.assertRefusedChange("cannot be told from history", "separate lines of history")

    def test_an_unchanged_pass_whose_router_cannot_be_told_passes(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.merged_router()
        self.assertAllowed()
        self.edit(critical_pass(1, judged))
        document = self.assertAllowed()
        self.assertIn("may have run", document["runs"][0]["checks"][0]["detail"])


    def test_a_pass_rewritten_after_an_undecided_router_stays_held_after_a_later_router(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.merged_router()
        judged = self.repo.commit(board(copper=[LOCKED]), "b: remove the router's copper")
        self.repo.commit(message="b: pass 1 rewritten", critical=critical([critical_pass(1, judged, EDITED)]))
        self.assertRefusedChange("cannot be told from history")
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: router again")
        self.assertRefusedChange("cannot be told from history")

    def test_an_unchanged_pass_fails_when_a_side_line_holds_a_different_text_of_it(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.placed()
        judged = self.repo.routed()
        self.repo.commit(message="b: pass 1", critical=critical([critical_pass(1, judged)]))
        self.repo.git("checkout", "-q", "-b", "side")
        self.repo.commit(board(copper=[LOCKED, REROUTED]), "side: its own unlocked track")
        self.repo.git("checkout", "-q", "main")
        self.repo.commit(message="b: pass 1 corrected", critical=critical([critical_pass(1, judged, EDITED)]))
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: router")
        self.repo.merge("side", board(copper=[LOCKED, ROUTED, REROUTED]), "b: merge the side line")
        self.assertRefusedChange("cannot be told from history", "separate lines of history")


    def test_an_undecided_pass_is_held_to_a_single_router_on_another_line_too(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.placed()
        self.repo.routed()
        self.repo.git("checkout", "-q", "-b", "a")
        judged_a = self.repo.commit(board((22, 10), copper=[LOCKED]), "a: judged")
        self.repo.commit(message="a: pass 1", critical=critical([critical_pass(1, judged_a)]))
        self.repo.git("checkout", "-q", "-b", "x")
        self.repo.git("commit", "-q", "--allow-empty", "-m", "x")
        self.repo.git("checkout", "-q", "a")
        self.repo.merge("x", board((22, 10), copper=[LOCKED, ROUTED]), "a: router in a merge")
        self.repo.git("checkout", "-q", "main")
        judged_b = self.repo.commit(board(copper=[LOCKED]), "b: judged")
        self.repo.commit(message="b: pass 1", critical=critical([critical_pass(1, judged_b, EDITED)]))
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: router")
        self.repo.merge("a", board(copper=[LOCKED, ROUTED]), "b: merge line a")
        self.assertRefusedChange("cannot be told from history", "2 separate lines of history")
        self.edit(critical_pass(1, judged_a))
        self.assertRefusedChange("cannot be told from history", "2 separate lines of history")


class ARenamedBoardFolder(Frozen):
    def test_a_committed_rename_with_the_pass_naming_the_new_folder_passes_and_any_other_edit_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once(folder="alpha")
        self.repo.rename("beta")
        self.assertRefusedChange("alpha/b.kicad_pcb", board="beta/b.kicad_pcb")
        self.edit(critical_pass(1, judged, folder="beta"))
        self.assertAllowed()
        self.edit(critical_pass(1, judged, EDITED, folder="beta"))
        self.assertRefusedChange("looked at again", board="beta/b.kicad_pcb")

    def test_a_rename_not_yet_committed_is_followed(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once(folder="alpha")
        self.repo.git("mv", "alpha", "beta")
        self.repo.folder = "beta"
        self.edit(critical_pass(1, judged, folder="beta"))
        (run,) = self.assertAllowed()["runs"]
        self.assertEqual([check["check"] for check in run["checks"]], ["pass 1 frozen"])
        self.assertIn("as it stood before", run["checks"][0]["detail"])
        self.edit(critical_pass(1, judged, EDITED, folder="beta"))
        self.assertRefusedChange("looked at again", board="beta/b.kicad_pcb")


class TheRoundsDeclaredReadsCoverTheCommand(unittest.TestCase):
    def test_every_module_the_command_and_its_tests_import_from_the_tooling_is_declared_as_read(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C3: The round gate's selection test shows the frozen-pass unit selected for a branch changing any file of its declared read set (a tracked layout plan, the history command, each tooling module the history command imports, the history command's tests and fixtures, the round gate's own selection code, or the task runner file), and not selected for a branch changing none of them. Out of scope: selection of the other board units.
        # The frozen-pass check is a unit of its own: every module the history command imports is among its
        # inputs, and each of the command's test files is a unit of its own beside it.
        firmware = os.path.join(os.path.dirname(os.path.dirname(TOOLS)), "firmware", "tools")
        sys.path.insert(0, firmware)
        import unit_reads

        repository = os.path.dirname(os.path.dirname(TOOLS))
        inputs = unit_reads.inputs_of(repository, "frozen-pass:frozen-pass-check")

        tests = os.path.dirname(os.path.abspath(__file__))
        names = sorted(name for name in os.listdir(tests)
                       if name.startswith("test_board_history_") and name.endswith(".py"))
        self.assertGreaterEqual(len(names), 4)
        waiting = [os.path.join(TOOLS, "board_history.py")]
        seen = set()
        while waiting:
            path = waiting.pop()
            if path in seen:
                continue
            seen.add(path)
            # Only what a module imports as it is loaded: an import inside a function is another command's.
            for node in ast.parse(Path(path).read_text(encoding="utf-8")).body:
                modules = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                           else [node.module] if isinstance(node, ast.ImportFrom) else [])
                for module in modules:
                    for folder in (TOOLS, tests):
                        found = os.path.join(folder, f"{module}.py")
                        if os.path.isfile(found):
                            waiting.append(found)
        for path in sorted(seen):
            relative = os.path.relpath(path, repository).replace(os.sep, "/")
            with self.subTest(path=relative):
                self.assertIn(relative, inputs)
        for name in names:
            with self.subTest(test=name):
                unit = f"hardware/tools/tests/{name}"
                self.assertIn(unit, unit_reads.inputs_of(repository, unit))


class WhatCannotBeJudged(Frozen):
    def assertRefused(self, words, cwd=None):
        status, lines, document = self.frozen(cwd)
        self.assertEqual(status, 2, "\n".join(lines))
        self.assertEqual(document["result"], "REFUSED")
        self.assertEqual([check for run in document["runs"] for check in run["checks"]], [])
        self.assertTrue(any(words in line for line in lines if line.startswith("REFUSED |")), "\n".join(lines))
        self.assertTrue(any(words in refusal["why"] for run in document["runs"] for refusal in run["refusals"]),
                        document)

    def test_a_shallow_clone_is_refused(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        shallow = os.path.join(self.repo.root, "shallow")
        subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{self.repo.path}", shallow], check=True,
                       capture_output=True)
        self.assertRefused("the repository is a shallow clone", cwd=shallow)

    def test_a_repository_with_no_commit_is_refused(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.plan(placement="## Placement\n")
        self.repo.git("add", "-A")
        self.assertRefused("the repository has no commit")

    def test_a_repository_with_no_placement_plan_or_a_plan_beside_no_board_is_refused(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.repo.commit(board(), "b: a board with a plan and no placement")
        self.assertRefused("holds a `## Placement` heading")
        os.remove(os.path.join(self.repo.path, "b", "b.kicad_pcb"))
        self.repo.commit(message="b: a placement and no board", placement="## Placement\n")
        self.assertRefused("the folder tracks 0 .kicad_pcb files")

    def test_a_working_plan_that_cannot_be_read_fails(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        with open(os.path.join(self.repo.path, "b", "layout-plan.md"), "wb") as handle:
            handle.write(b"\xff\xfe not text")
        status, lines, _ = self.frozen()
        self.assertEqual(status, 1, "\n".join(lines))
        self.assertTrue(any("the working tree's b/layout-plan.md cannot be read" in line for line in lines), lines)

    def test_a_board_version_in_the_history_that_cannot_be_read_fails_rather_than_reading_as_not_routed(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        judged = self.routed_once()
        self.repo.commit("(not_a_board)\n", "b: broken")
        self.repo.commit(board(copper=[LOCKED, ROUTED]), "b: mended")
        self.edit(critical_pass(1, judged, EDITED))
        status, lines, _ = self.frozen()
        self.assertEqual(status, 1, "\n".join(lines))
        self.assertTrue(any(line.startswith("CHECK | history | FAIL | b/b.kicad_pcb: ") for line in lines), lines)

    def test_the_mode_is_given_alone(self):
        # SOL-ROUTED-PASS-EDITS-REFUSED-BY-THE-ROUND.C2: On synthetic repositories, the frozen-pass check fails a plan whose routed pass differs from its text at its router's parent, or from which a routed pass is missing, whether the change is uncommitted or committed on the branch, with a message naming the board, the pass and the first differing line and saying that a re-route is recorded by appending the next pass rather than by editing a routed one; it also fails a plan or placement heading removed while the board's layout remains and its history holds a routed pass. It passes an unchanged pass, a pass whose only difference is the board's folder renamed, a pass with no router commit, a newly appended pass, a pass first committed with a Board judged field copied from an earlier pass and then corrected before any router ran, and a board removed whole, with changes uncommitted or committed. A pass's router is taken from the Board judged field as the plan's history recorded it, counting only a router after the commit that recorded that value, so editing the pass's own fields cannot move its comparison point. A pass whose router cannot be told from history, its router copper first appearing on more than one line of history or in a merge commit, is held as routed and stays held after any later router: it passes only while it equals its text at the parent of every such commit, and otherwise fails with a message saying its router cannot be told, as the history command fails that history. It still refuses a shallow clone and a repository with no commit, each with its own exit status distinct from a failed check, as the history command does. Out of scope: placement section checks, and a board file deleted and re-added or replaced under another name, which the history command treats as a new board.
        self.routed_once()
        for extra in (["--all"], ["--routed"], ["--board", self.repo.board]):
            with self.subTest(extra=extra):
                ran = subprocess.run([sys.executable, os.path.join(TOOLS, "board_history.py"), "--frozen", *extra],
                                     cwd=self.repo.path, capture_output=True, text=True)
                self.assertEqual(ran.returncode, 2)
                self.assertIn("or --frozen alone", ran.stderr)


if __name__ == "__main__":
    unittest.main()
