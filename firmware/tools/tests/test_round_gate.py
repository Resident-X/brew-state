#!/usr/bin/env python3
"""The build round's gate runs each verification unit whose inputs changed since it last passed.

Every case is driven against a synthetic repository holding units of every kind,
with products shared between them, each declared as the project's own units are
(unit_reads), and with the real task runner starting stand-in runners that log
which units they were asked to run and fail the ones they are told to. A first
round records a pass for every unit; what a later round runs, what it records and
what its closing lines say are then observed after each change.
"""

from __future__ import annotations

import ast
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import round_gate  # noqa: E402
import task_gate  # noqa: E402
import unit_passes  # noqa: E402
import unit_reads  # noqa: E402
from round_gate_fixtures import (  # noqa: E402
    EVERY_UNIT, GIT_ENVIRONMENT, SYNTHETIC_TIERS, SyntheticRepository, UnitRepository, task_commands)

UNIT_READS = {
    "paths": [
        ".gitattributes",
        "firmware/**/*.c",
        "firmware/**/*.h",
        "Taskfile.yml",
        "taskfiles/*.yml",
        # The selection code's own folder, whose Python files one test copies to run the round from an edited copy.
        "firmware/tools/*.py",
    ],
    "tools": [
        "python",
        "git",
    ],
}

READS_SRC = {"build:alpha", "check:one", "suite:alpha", "host-run:alpha", "twin/test_twin.py"}


class Rounds(unittest.TestCase):
    """A synthetic repository of units whose every unit has passed once."""

    record_first = True

    def setUp(self):
        if shutil.which("task") is None:
            self.fail("the task runner is not installed; the gate starts every unit through it")
        self.repository = UnitRepository()
        self.addCleanup(self.repository.cleanup)
        if self.record_first:
            result, ran = self.repository.round()
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual(EVERY_UNIT, sorted(ran))
            self.assertEqual(EVERY_UNIT, sorted(self.repository.records()))

    def ran_logged(self) -> list[str]:
        """The units the stand-in runners were started for, product builds among them, in order."""
        return self.repository.ran()

    def runs(self, *extra: str, **environment: str) -> tuple[subprocess.CompletedProcess, set[str]]:
        result, ran = self.repository.round(*extra, **environment)
        return result, set(ran)

    def closing(self, result: subprocess.CompletedProcess) -> list[str]:
        lines = result.stdout.splitlines()
        start = max(index for index, line in enumerate(lines) if line.startswith("ROUND GATE "))
        return lines[start:]

    def line_of(self, result: subprocess.CompletedProcess, unit: str) -> str:
        (line,) = [line for line in self.closing(result) if line.startswith(unit + " (")]
        return line


# --- What a round runs, and the passes it records (C1) ----------------------------------


class AUnitRunsOnlyWhenNoPassIsRecordedForWhatItReads(Rounds):
    def test_a_second_round_with_nothing_changed_runs_no_unit_and_says_each_was_skipped(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        before = self.repository.records()
        result, ran = self.runs()
        self.assertEqual((0, set()), (result.returncode, ran), result.stdout)
        self.assertEqual(before, self.repository.records())
        for unit in EVERY_UNIT:
            self.assertIn("was SKIPPED, because a pass at", self.line_of(result, unit))

    def test_a_changed_input_runs_exactly_the_units_that_read_it_and_records_their_new_passes(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        before = self.repository.records()
        self.repository.change_and_commit("src/one.c")
        result, ran = self.runs()
        self.assertEqual((0, READS_SRC), (result.returncode, ran), result.stdout)
        after = self.repository.records()
        self.assertEqual(READS_SRC, {unit for unit in EVERY_UNIT if after[unit] - before[unit]})
        result, ran = self.runs()
        self.assertEqual((0, set()), (result.returncode, ran))

    def test_a_file_added_to_a_declared_folder_runs_the_units_reading_the_folder(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.write("src/added.c", "int added;\n")
        self.assertEqual(READS_SRC, self.runs()[1])

    def test_a_deleted_input_runs_the_units_that_read_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.write("params/beta.params", "mass 2\n")
        self.repository.commit("a second description")
        self.assertEqual({"host-run:alpha"}, self.runs()[1])
        os.remove(os.path.join(self.repository.root, "params", "alpha.params"))
        self.assertEqual({"host-run:alpha"}, self.runs()[1])

    def test_a_renamed_input_runs_the_units_that_read_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.git("mv", "params/alpha.params", "params/renamed.params")
        self.assertEqual({"host-run:alpha"}, self.runs()[1])

    def test_an_input_that_becomes_tracked_runs_the_units_that_read_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.write("model/extra.txt", "loose\n")
        self.assertEqual({"emu/test_emu.py"}, self.runs()[1])
        self.assertEqual(set(), self.runs()[1])
        self.repository.git("add", "model/extra.txt")
        self.assertEqual({"emu/test_emu.py"}, self.runs()[1])

    def test_an_uncommitted_edit_runs_the_units_that_read_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.write("docs/checked.md", "# checked, edited\n")
        self.assertEqual({"check:two", "document-check:documents", "records/test_record.py"}, self.runs()[1])

    def test_a_changed_declaration_runs_the_unit_it_declares(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        path = os.path.join(self.repository.root, "verification-units.yaml")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.repository.write("verification-units.yaml", text.replace(
            "{id: check:two, paths: [docs/checked.md]}", "{id: check:two, paths: [docs/checked.md], tools: [git]}"))
        self.assertEqual({"check:two"}, self.runs()[1])

    def test_a_changed_tool_version_runs_the_units_that_name_the_tool(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        newer = self.repository.executable("newer-kicad", "#!/bin/sh\necho 10.0.8\n")
        result, ran = self.runs(KICAD_CLI=newer)
        self.assertEqual({"design:boards/a/a.kicad_pro", "design:boards/b/b.kicad_pro"}, ran, result.stdout)

    def age(self, days: int, units: tuple[str, ...] = ()) -> None:
        """Make the recorded passes of the units, or of all of them, this many days old."""
        store = self.repository.store()
        moment = unit_passes.stamp(unit_passes.now() - datetime.timedelta(days=days))
        for name in os.listdir(store):
            path = os.path.join(store, name)
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
            if not units or record["unit"] in units:
                record["passed_at"] = moment
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(record, handle)

    def test_a_pass_older_than_the_limit_runs_its_unit_again_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.age(6, ("check:two",))
        self.assertEqual(set(), self.runs()[1])
        self.age(8, ("check:two",))
        result, ran = self.runs()
        self.assertEqual({"check:two"}, ran)
        self.assertIn("older than the seven-day limit", self.line_of(result, "check:two"))

    def test_the_store_drops_records_past_the_limit_and_keeps_the_others(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.age(9, ("widget:widgets/w.widget", "check:two"))
        old_keys = set().union(*(self.repository.records()[unit] for unit in ("widget:widgets/w.widget", "check:two")))
        result, ran = self.runs("--fresh")
        self.assertIn("2 recorded pass(es) older than seven days were dropped", result.stdout)
        result, ran = self.runs()
        self.assertEqual(set(), ran)
        stored = os.listdir(self.repository.store())
        self.assertEqual(len(EVERY_UNIT), len([name for name in stored if name.endswith(".json")]))
        self.assertTrue(old_keys <= {name[:-5] for name in stored}, "a fresh pass replaced each dropped one")

    def test_a_failed_unit_records_no_pass_and_runs_again_in_the_next_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.change_and_commit("src/one.c")
        before = self.repository.records()
        self.repository.fail("test_twin")
        result, ran = self.runs()
        self.assertEqual(1, result.returncode)
        self.assertIn("twin/test_twin.py", ran)
        after = self.repository.records()
        self.assertEqual(before["twin/test_twin.py"], after["twin/test_twin.py"])
        self.assertTrue(after["check:one"] - before["check:one"])
        self.repository.fail()
        result, ran = self.runs()
        self.assertEqual((0, {"twin/test_twin.py"}), (result.returncode, ran))

    def test_a_pass_is_not_recorded_for_a_unit_whose_input_changed_while_the_round_ran(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.change_and_commit("src/one.c")
        before = self.repository.records()
        edited = os.path.join(self.repository.root, "src", "one.c")
        result, ran = self.runs(ROUND_EDIT=f"check|{edited}|int edited_during_the_round;\n")
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertIn("check:one", ran)
        self.assertEqual(before["check:one"], self.repository.records()["check:one"])
        closing = "\n".join(self.closing(result))
        self.assertIn("check:one what it reads changed while the round ran", closing)
        result, ran = self.runs()
        self.assertIn("check:one", ran)

    def test_a_store_shared_with_a_sibling_worktree_reuses_its_passes(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        sibling = os.path.join(self.repository.side.name, "sibling")
        self.repository.git("worktree", "add", "-q", "-b", "sibling", sibling)
        result, ran = self.repository.round(root=sibling)
        self.assertEqual((0, []), (result.returncode, ran), result.stdout)
        self.assertIn(self.repository.store(), result.stdout)
        with open(os.path.join(sibling, "docs", "checked.md"), "a", encoding="utf-8") as handle:
            handle.write("sibling\n")
        result, ran = self.repository.round(root=sibling)
        self.assertEqual({"check:two", "document-check:documents", "records/test_record.py"}, set(ran))
        self.assertFalse(os.path.exists(os.path.join(sibling, ".git", "verification-passes")))

    def test_two_rounds_recording_at_once_leave_every_record_whole(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        sibling = os.path.join(self.repository.side.name, "sibling")
        self.repository.git("worktree", "add", "-q", "-b", "sibling", sibling)
        results = {}

        def round_in(name: str, root: str) -> None:
            arguments = [sys.executable, os.path.join(TOOLS, "round_gate.py"), "--task", shutil.which("task"),
                         "--sweep", "t:sweep", "--gh", self.repository.gh, "--fresh"]
            from round_gate_fixtures import SYNTHETIC_TIERS  # noqa: PLC0415
            for option, task in SYNTHETIC_TIERS:
                arguments += [option, task]
            log = os.path.join(self.repository.side.name, name + ".log")
            results[name] = subprocess.run(arguments, cwd=root, capture_output=True, text=True, check=False,
                                           env=self.repository.environment(ROUND_LOG=log))

        rounds = [threading.Thread(target=round_in, args=("main", self.repository.root)),
                  threading.Thread(target=round_in, args=("sibling", sibling))]
        for each in rounds:
            each.start()
        for each in rounds:
            each.join()
        for name, result in results.items():
            self.assertEqual(0, result.returncode, name + result.stdout + result.stderr)
        stored = [name for name in os.listdir(self.repository.store())]
        self.assertFalse([name for name in stored if not name.endswith(".json")], stored)
        for name in stored:
            unit_passes.Store(self.repository.store())._read(os.path.join(self.repository.store(), name))
        self.assertEqual(EVERY_UNIT, sorted(self.repository.records()))
        self.assertEqual(set(), self.runs()[1])

    def test_a_round_that_disregards_the_store_runs_every_unit_and_says_so(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        result, ran = self.runs("--fresh")
        self.assertEqual((0, set(EVERY_UNIT)), (result.returncode, ran))
        self.assertIn("asked to disregard the recorded passes", self.line_of(result, "check:two"))

    def test_an_unreadable_store_runs_every_unit_says_why_and_does_not_fail_the_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        shutil.rmtree(self.repository.store())
        with open(self.repository.store(), "w", encoding="utf-8") as handle:
            handle.write("not a folder\n")
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(set(EVERY_UNIT), ran)
        self.assertIn("the store of recorded passes cannot be read", self.line_of(result, "check:two"))
        os.remove(self.repository.store())
        os.makedirs(self.repository.store())
        with open(os.path.join(self.repository.store(), "torn.json"), "w", encoding="utf-8") as handle:
            handle.write("{")
        self.assertEqual(0, self.runs()[0].returncode)


    def edit(self, path: str, old: str, new: str) -> None:
        with open(os.path.join(self.repository.root, path), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(old, text)
        self.repository.write(path, text.replace(old, new, 1))

    def test_an_edit_to_the_selection_code_runs_every_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        gate = os.path.join(self.repository.side.name, "gate")
        shutil.copytree(TOOLS, gate, ignore=lambda folder, names: [n for n in names if not n.endswith(".py")])

        def edited(name: str) -> set[str]:
            if name:
                with open(os.path.join(gate, name), "a", encoding="utf-8") as handle:
                    handle.write("# the selection is made differently now\n")
            result, ran = self.repository.round(tools=gate)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            return set(ran)

        # The copy holds the same code, so the passes recorded by the gate itself still stand.
        self.assertEqual(set(), edited(""))
        self.assertEqual(set(), edited("mutate.py"))
        for name in ("round_gate.py", "task_gate.py", "unit_reads.py"):
            self.assertEqual(set(EVERY_UNIT), edited(name), name)

    def test_a_changed_runner_script_runs_every_unit_the_script_runs(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        with open(os.path.join(self.repository.root, "log.py"), encoding="utf-8") as handle:
            script = handle.read()
        self.repository.write("log.py", script + "# the runner counts differently now\n")
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(set(EVERY_UNIT), ran)

    def test_a_changed_runner_task_environment_runs_only_the_units_that_task_runs(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "  t:emulate:\n    cmds:", "  t:emulate:\n    env:\n      ROUND_MODE: serial\n    cmds:")
        self.assertEqual({"emu/test_emu.py"}, self.runs()[1])

    def test_a_changed_runner_entry_runs_only_the_units_of_that_runner(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("verification-units.yaml", "{kind: test-module, task: t:emulate, run: task, select:",
                  "{kind: test-module, task: t:emulate, run: task, alone: true, select:")
        self.assertEqual({"emu/test_emu.py"}, self.runs()[1])

    def test_a_changed_task_of_a_product_a_unit_consumes_runs_the_consumer(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "  t:build:\n    dir:", "  t:build:\n    env:\n      ROUND_MODE: serial\n    dir:")
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        # check:one runs its own task, which did not change, and reads build:alpha only as a product.
        self.assertLessEqual({"build:alpha", "build:beta", "check:one", "host-run:alpha"}, ran)
        self.assertNotIn("check:two", ran)

    def record_path(self, unit: str) -> str:
        (key,) = self.repository.records()[unit]
        return os.path.join(self.repository.store(), key + ".json")

    def test_a_pass_stamped_later_than_the_clock_runs_its_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.age(-30, ("check:two",))
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({"check:two"}, ran)
        line = self.line_of(result, "check:two")
        self.assertIn("its recorded pass cannot be read", line)
        self.assertIn("later than the clock", line)
        self.assertEqual(set(), self.runs()[1])

    def test_unreadable_records_and_stale_partial_files_are_removed_and_a_fresh_partial_is_kept(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        store = self.repository.store()
        broken, stale, fresh = (os.path.join(store, name) for name in ("0000.json", ".old.partial", ".new.partial"))
        for path in (broken, stale, fresh):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{")
        old = (unit_passes.now() - datetime.timedelta(days=1)).timestamp()
        os.utime(stale, (old, old))
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(set(), ran)
        self.assertFalse(os.path.exists(broken))
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(os.path.exists(fresh))

    def test_a_truncated_record_runs_its_unit_and_the_closing_line_says_the_record_cannot_be_read(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        (key,) = self.repository.records()["check:two"]
        with open(os.path.join(self.repository.store(), key + ".json"), "w", encoding="utf-8") as handle:
            handle.write("{")
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({"check:two"}, ran)
        self.assertIn("its recorded pass cannot be read", self.line_of(result, "check:two"))


class AUnitWhoseDeclarationCannotBeReadRunsInEveryRoundAndIsNamed(Rounds):
    record_first = False

    def assertRunsEveryRound(self, unit: str, mention: str, **files: str) -> None:
        for path, content in files.items():
            self.repository.write(path, content)
        for attempt in (1, 2):
            with self.subTest(round=attempt):
                result, ran = self.runs()
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertIn(unit, ran)
                line = self.line_of(result, unit)
                self.assertIn("RAN and PASSED", line)
                self.assertIn(mention, line)
                self.assertIn("runs in every round", line)
        self.assertNotIn(unit, self.repository.records())

    def declarations(self, old: str, new: str) -> str:
        with open(os.path.join(self.repository.root, "verification-units.yaml"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(old, text)
        return text.replace(old, new)

    def test_an_unreadable_declaration_runs_its_unit_every_round_naming_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.assertRunsEveryRound("tests/test_tool.py", "cannot be read",
                                  **{"tests/test_tool.py": "import tool\nUNIT_READS = dict(tools=['python'])\n"})

    def test_a_declaration_naming_a_path_that_does_not_exist_runs_its_unit_every_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.assertRunsEveryRound("check:two", "names a path matching no file", **{
            "verification-units.yaml": self.declarations("{id: check:two, paths: [docs/checked.md]}",
                                                         "{id: check:two, paths: [docs/missing.md]}")})

    def test_a_declaration_naming_an_unknown_product_runs_its_unit_every_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.assertRunsEveryRound("check:two", "names no declared product", **{
            "verification-units.yaml": self.declarations("{id: check:two, paths: [docs/checked.md]}",
                                                         "{id: check:two, paths: [docs/checked.md], "
                                                         "products: [build:gamma]}")})

    def test_a_unit_with_no_declaration_runs_every_round_and_is_named(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.assertRunsEveryRound("tests/test_tool.py", "declares nothing it reads",
                                  **{"tests/test_tool.py": "import tool\n"})


class TheGateKeepsNoPathListOfItsOwn(unittest.TestCase):
    def test_the_gate_module_holds_no_list_of_repository_paths(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        with open(os.path.join(TOOLS, "round_gate.py"), encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Tuple, ast.List)):
                for item in node.value.elts:
                    if isinstance(item, ast.Constant) and isinstance(item.value, str):
                        self.assertNotIn("/", item.value, f"{ast.unparse(node.targets[0])} lists a path")
        for name in ("HOST_READS", "EMULATION_READS", "BOARD_READS", "FROZEN_READS", "TWIN_MODEL_READS",
                     "TWIN_VIEWER_READS", "TWIN_BRIDGE_READS", "DOCS_SELECTION", "BOARD_FILE_NAMES"):
            self.assertFalse(hasattr(round_gate, name), name)


# --- A change runs exactly the units that read what it changed (C2) ---------------------


class AChangeRunsExactlyTheUnitsThatReadIt(Rounds):
    def changed(self, path: str, content: str | None = None) -> set[str]:
        if content is None:
            with open(os.path.join(self.repository.root, path), encoding="utf-8") as handle:
                content = handle.read() + "changed\n"
        self.repository.write(path, content)
        result, ran = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        return ran

    def test_a_document_no_unit_reads_runs_no_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual(set(), self.changed("docs/unread.md"))

    def test_a_document_only_a_document_check_reads_runs_only_that_check(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"document-check:documents"}, self.changed("docs/template.md"))

    def test_one_tool_module_runs_its_tests_and_every_unit_importing_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"tests/test_tool.py"}, self.changed("tools/tool.py"))

    def test_one_board_design_runs_that_designs_check_and_nothing_else(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"design:boards/a/a.kicad_pro"}, self.changed("boards/a/a.kicad_pro", '{"changed": 1}\n'))
        self.assertEqual({"design:boards/a/a.kicad_pro", "design:boards/b/b.kicad_pro"},
                         self.changed("boards/shared.yaml"))

    def test_the_board_checks_code_checks_every_design(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"design:boards/a/a.kicad_pro", "design:boards/b/b.kicad_pro"},
                         self.changed("boardtool/check.py"))

    def test_a_firmware_source_runs_every_unit_whose_inputs_include_it_building_the_products_they_need(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual(READS_SRC | {"build:beta", "emu/test_emu.py"}, self.changed("src/beta/beta.c"))
        # A host run whose own input changes consumes a build whose unit is skipped: the build is made first.
        self.assertEqual({"host-run:alpha"}, self.changed("params/alpha.params"))
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertEqual(["build alpha", "host-run alpha", "sweep"], handle.read().split("\n")[:-1])

    def test_one_task_groups_file_runs_the_units_that_read_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"boardtests/test_tasks.py"}, self.changed("taskfiles/board.yml", self.board_tasks()))

    def board_tasks(self) -> str:
        with open(os.path.join(self.repository.root, "taskfiles", "board.yml"), encoding="utf-8") as handle:
            return handle.read() + "# a comment\n"

    def test_a_products_input_runs_every_consumer_of_the_product(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"emu/test_emu.py"}, self.changed("model/plant.txt"))

    def test_a_test_fixture_module_runs_the_tests_importing_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.assertEqual({"tests/test_fixture.py"}, self.changed("tests/fixture_helper.py"))

    def test_a_change_and_then_a_fix_to_one_units_input_runs_only_that_unit_the_second_time(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        self.repository.fail("test_fixture")
        self.repository.write("docs/fixture-data.md", "broken\n")
        result, ran = self.runs()
        self.assertEqual((1, {"tests/test_fixture.py"}), (result.returncode, ran))
        self.repository.fail()
        self.assertEqual({"tests/test_fixture.py"}, self.changed("docs/fixture-data.md", "fixed\n"))
        self.assertEqual(set(), self.runs()[1])



class ExecutionKey(unittest.TestCase):
    """The part of a unit's key that holds how the round runs it, over a small synthetic repository."""

    def setUp(self):
        self.repository = SyntheticRepository(files={
            "Taskfile.yml": "version: '3'\nvars:\n  OTHER: one\ntasks:\n  t:check:\n    cmds:\n"
                            "      - python3 check_a.py\n      - python3 check_b.py\n  t:other:\n    cmds:\n"
                            "      - echo {{.OTHER}}\n      - python3 check_c.py\n",
            "check_a.py": "print('a')\n", "check_b.py": "print('b')\n", "check_c.py": "print('c')\n",
            "a.txt": "a\n", "b.txt": "b\n",
            "verification-units.yaml": "discover:\n  - {task: t:check, kind: check, pattern: 'check_([a-z])[.]py$'}\n"
                                       "units:\n  - {id: check:a, paths: [a.txt]}\n  - {id: check:b, paths: [b.txt]}\n"
                                       "runners:\n  - {kind: check, task: t:check, run: own-command}\n"})
        self.addCleanup(self.repository.cleanup)

    def keys(self, task: str = "t:check") -> dict:
        catalogue = unit_reads.discover(self.repository.root)
        selection = unit_passes.select(catalogue, [task], None)
        return {choice.unit.id: choice for choice in selection.choices}

    def edit(self, path: str, old: str, new: str) -> None:
        with open(os.path.join(self.repository.root, path), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(old, text)
        self.repository.write(path, text.replace(old, new, 1))

    def test_editing_one_checks_script_changes_exactly_that_checks_key(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        before = self.keys()
        self.assertEqual({"check:a", "check:b"}, set(before))
        self.repository.write("check_a.py", "print('a changed')\n")
        after = self.keys()
        self.assertNotEqual(before["check:a"].key, after["check:a"].key)
        self.assertEqual(before["check:b"].key, after["check:b"].key)

    def test_a_root_variable_no_command_of_the_task_names_changes_no_key(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        before = self.keys()
        self.edit("Taskfile.yml", "OTHER: one", "OTHER: two")
        after = self.keys()
        self.assertEqual({name: choice.key for name, choice in before.items()},
                         {name: choice.key for name, choice in after.items()})

    def test_a_root_variable_a_command_names_changes_that_tasks_key(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "      - python3 check_a.py\n", "      - OTHER={{.OTHER}} python3 check_a.py\n")
        before = self.keys()
        self.edit("Taskfile.yml", "OTHER: one", "OTHER: two")
        after = self.keys()
        self.assertNotEqual(before["check:a"].key, after["check:a"].key)

    def test_a_script_started_after_a_leading_cd_or_a_root_variable_is_keyed(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.repository.write("sub/keep", "")
        self.edit("Taskfile.yml", "      - python3 check_a.py\n      - python3 check_b.py\n",
                  "      - cd sub && python3 ../check_a.py\n      - python3 {{.ROOT_DIR}}/check_b.py\n")
        before = self.keys()
        self.assertEqual({"check:a", "check:b"}, set(before))
        self.repository.write("check_a.py", "print('a changed')\n")
        after = self.keys()
        self.assertNotEqual(before["check:a"].key, after["check:a"].key)
        self.assertEqual(before["check:b"].key, after["check:b"].key)
        self.repository.write("check_b.py", "print('b changed')\n")
        later = self.keys()
        self.assertNotEqual(after["check:b"].key, later["check:b"].key)
        self.assertEqual(after["check:a"].key, later["check:a"].key)

    def test_a_script_word_that_cannot_be_resolved_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "      - python3 check_a.py\n", "      - python3 missing.py && python3 check_a.py\n")
        choices = self.keys()
        self.assertTrue(choices["check:a"].run)
        self.assertIn("missing.py", choices["check:a"].reason)
        self.assertIn("cannot be resolved", choices["check:a"].reason)
        self.assertNotIn("cannot be resolved", choices["check:b"].reason)

    def test_a_shell_variable_a_command_names_is_keyed_as_written_and_followed_through_what_it_names(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "  OTHER: one\n", "  OTHER: one\n  BASE: here\n  TOOL:\n    sh: echo {{.BASE}}/tool\n")
        self.edit("Taskfile.yml", "      - python3 check_a.py\n", "      - TOOL={{.TOOL}} python3 check_a.py\n")
        before = self.keys()
        self.assertFalse(any("cannot" in choice.reason for choice in before.values()), before)
        self.edit("Taskfile.yml", "sh: echo {{.BASE}}/tool", "sh: echo {{.BASE}}/tool; true")
        edited = self.keys()
        self.assertNotEqual(before["check:a"].key, edited["check:a"].key)
        self.assertEqual(before["check:b"].key, edited["check:b"].key)
        self.edit("Taskfile.yml", "BASE: here", "BASE: there")
        nested = self.keys()
        self.assertNotEqual(edited["check:a"].key, nested["check:a"].key)
        self.assertEqual(edited["check:b"].key, nested["check:b"].key)

    def test_the_root_environment_is_keyed_for_every_command_of_the_file(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        before = self.keys()
        self.edit("Taskfile.yml", "vars:\n", "env:\n  MODE: serial\nvars:\n")
        after = self.keys()
        for unit in ("check:a", "check:b"):
            self.assertNotEqual(before[unit].key, after[unit].key)

    def test_a_definition_in_a_form_the_key_cannot_follow_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "  OTHER: one\n", "  OTHER: one\n  ODD:\n    shell: echo odd\n")
        self.edit("Taskfile.yml", "      - python3 check_a.py\n", "      - ODD={{.ODD}} python3 check_a.py\n")
        choices = self.keys()
        self.assertTrue(choices["check:a"].run)
        self.assertIn("variable ODD, which t:check names, is written in a form the key cannot follow", choices["check:a"].reason)
        self.assertNotIn("cannot follow", choices["check:b"].reason)

    def test_an_expression_reaching_the_whole_variable_scope_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "      - python3 check_a.py\n", "      - X={{index . \"OTHER\"}} python3 check_a.py\n")
        choices = self.keys()
        self.assertTrue(choices["check:a"].run)
        self.assertIn("reaches the whole variable scope", choices["check:a"].reason)
        self.assertNotIn("whole variable scope", choices["check:b"].reason)

    def test_a_task_the_task_runner_cannot_compile_runs_its_units_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "      - python3 check_b.py\n", "      - Y={{.OTHER | nosuchfunction}} python3 check_b.py\n")
        choices = self.keys()
        for unit in ("check:a", "check:b"):
            self.assertTrue(choices[unit].run)
            self.assertIn("how it is run cannot be compiled", choices[unit].reason)

    def test_a_command_written_over_several_lines_is_compiled_whole_and_each_line_keyed(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "      - python3 check_b.py\n",
                  "      - |\n        echo {{.OTHER}}\n        python3 check_b.py\n")
        catalogue = unit_reads.discover(self.repository.root)
        compiler = unit_passes.Compiler(shutil.which("task"), self.repository.root, catalogue)
        self.assertEqual(["python3 check_a.py", "echo one\npython3 check_b.py"], compiler.commands("t:check"))
        before = self.keys()
        self.edit("Taskfile.yml", "OTHER: one", "OTHER: two")
        after = self.keys()
        self.assertNotEqual(before["check:b"].key, after["check:b"].key)
        self.assertEqual(before["check:a"].key, after["check:a"].key)

    def test_each_task_is_compiled_once_for_a_round_whatever_number_of_units_it_runs(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C2: Over a synthetic repository holding units of every kind, with products shared between them, tests drive a change to each of the following and fail if the round runs any unit that does not read the changed file or skips one that does: - a document no unit reads; - a document read only by a document check; - one tool module, which runs its tests and every unit importing it; - one board design, which runs that design's check and the units reading it; - the board check's code, which checks every design; - a firmware source, which runs the builds, checks, suites, host runs and emulation modules whose inputs include it, building the products they need; - one task group's file; - a product's input, which runs every consumer of that product; - a test fixture module; - a change and then a fix to one unit's input, where the second round runs only that unit. Out of scope: the mutation sweep's changed-lines selection.
        catalogue = unit_reads.discover(self.repository.root)
        compiler = unit_passes.Compiler(shutil.which("task"), self.repository.root, catalogue)
        with mock.patch.object(unit_passes.subprocess, "run", wraps=subprocess.run) as started:
            selection = unit_passes.select(catalogue, ["t:check"], None, compiler=compiler)
        self.assertEqual(2, len(selection.choices))
        compiled = [call for call in started.call_args_list if "--dry" in call.args[0]]
        self.assertEqual([["--dry", "t:check"]], [call.args[0][1:] for call in compiled])

    def test_a_top_level_task_file_setting_the_key_does_not_hold_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        before = self.keys()
        self.assertFalse(any(choice.run and "cannot be keyed" in choice.reason for choice in before.values()))
        for setting in ("dotenv: ['.env']\n", "set: [pipefail]\n"):
            self.edit("Taskfile.yml", "vars:\n", setting + "vars:\n")
            choices = self.keys()
            for unit in ("check:a", "check:b"):
                self.assertTrue(choices[unit].run, setting)
                self.assertIn("cannot be keyed", choices[unit].reason)
                self.assertIn(setting.split(":")[0], choices[unit].reason)
            self.edit("Taskfile.yml", setting, "")
        self.assertEqual({unit: choice.key for unit, choice in before.items()},
                         {unit: choice.key for unit, choice in self.keys().items()})

    def test_an_include_entry_setting_the_key_does_not_hold_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        with open(os.path.join(self.repository.root, "Taskfile.yml"), encoding="utf-8") as handle:
            head, tasks = handle.read().split("tasks:\n")
        self.repository.write("inner.yml", "version: '3'\ntasks:\n" + tasks)
        entry = "includes:\n  inner:\n    taskfile: inner.yml\n    flatten: true\n"
        self.repository.write("Taskfile.yml", head + entry)
        for handled in ("", "    optional: true\n", "    internal: false\n"):
            self.repository.write("Taskfile.yml", head + entry + handled)
            for choice in self.keys().values():
                self.assertNotIn("cannot be keyed", choice.reason, handled)
        for unhandled in ("    dir: .\n", "    foo: 1\n"):
            self.repository.write("Taskfile.yml", head + entry + unhandled)
            choices = self.keys()
            for unit in ("check:a", "check:b"):
                self.assertTrue(choices[unit].run, unhandled)
                self.assertIn("cannot be keyed", choices[unit].reason)
                self.assertIn(unhandled.split(":")[0].strip(), choices[unit].reason)

    def test_a_task_level_setting_a_command_run_leaves_out_runs_the_unit_and_says_why(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.edit("Taskfile.yml", "  t:check:\n    cmds:", "  t:check:\n    deps: [t:other]\n    cmds:")
        choices = self.keys()
        for unit in ("check:a", "check:b"):
            self.assertTrue(choices[unit].run)
            self.assertIn("t:check sets deps", choices[unit].reason)
        self.edit("Taskfile.yml", "    deps: [t:other]\n", "    desc: a note\n    silent: true\n")
        self.assertFalse(any("sets" in choice.reason for choice in self.keys().values()))

    def plan_of(self, unit_id: str):
        catalogue = unit_reads.discover(self.repository.root)
        compiler = unit_passes.Compiler(shutil.which("task"), self.repository.root, catalogue)
        (unit,) = [unit for unit in catalogue.units if unit.id == unit_id]
        return compiler.plan(catalogue.runner(unit), [unit])

    def test_a_command_run_by_the_shell_gets_the_root_file_and_task_environment_nearest_winning(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.edit("Taskfile.yml", "vars:\n", "env:\n  FROM_ROOT: root\n  SHARED: root\nvars:\n")
        self.edit("Taskfile.yml", "  t:check:\n    cmds:",
                  "  t:check:\n    env:\n      SHARED: task\n      WHERE: '{{.OTHER}}-here'\n      FLAG: true\n    cmds:")
        self.repository.write("check_a.py", "import os\nprint(os.environ.get('FROM_ROOT'), os.environ.get('SHARED'), "
                                            "os.environ.get('WHERE'), os.environ.get('FLAG'))\n")
        arguments, folder = self.plan_of("check:a")
        done = subprocess.run(arguments, cwd=folder, capture_output=True, text=True, check=True)
        self.assertEqual("root task one-here true", done.stdout.strip())

    def test_a_task_environment_the_shell_cannot_be_given_refuses_the_runner(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.edit("Taskfile.yml", "  t:check:\n    cmds:", "  t:check:\n    env:\n      FILLED:\n        sh: echo hi\n    cmds:")
        with self.assertRaises(unit_passes.RunnerProblem) as raised:
            self.plan_of("check:a")
        self.assertIn("FILLED", str(raised.exception))


class EveryDefinitionTheRealTaskFilesHoldIsKeyed(unittest.TestCase):
    """The project's own task files, copied: each definition of a variable or an environment entry, in each
    form it is written in, is edited in turn, and what the task files say of how each task runs, as the key
    holds it for a task that is run whole, must change for exactly the tasks that name it."""

    TASK_FILES = ["Taskfile.yml", "taskfiles/graph.yml", "taskfiles/firmware.yml", "taskfiles/hardware.yml"]

    def setUp(self):
        import yaml  # noqa: PLC0415

        self.yaml = yaml
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.documents = {}
        for path in self.TASK_FILES:
            with open(os.path.join(REPOSITORY, path), encoding="utf-8") as handle:
                self.documents[path] = yaml.safe_load(handle)
        top = self.documents["Taskfile.yml"]
        included = sorted(os.path.normpath(entry["taskfile"] if isinstance(entry, dict) else entry)
                          for entry in (top.get("includes") or {}).values())
        self.assertEqual(sorted(self.TASK_FILES[1:]), included, "the test copies every task file the root includes")

    def held(self, documents: dict, whole: bool = True) -> dict:
        for path, document in documents.items():
            os.makedirs(os.path.dirname(os.path.join(self.folder, path)), exist_ok=True)
            with open(os.path.join(self.folder, path), "w", encoding="utf-8") as handle:
                self.yaml.safe_dump(document, handle, sort_keys=False)
        tasks = unit_reads.task_definitions(self.folder, self.yaml)
        return {name: json.dumps(unit_passes.written(task, name, [] if whole else task["cmds"], whole),
                                 sort_keys=True, default=str)
                for name, task in tasks.items()}

    @staticmethod
    def references(text: str) -> list:
        """The variables the template actions of a text name, told without the code's pattern: each action is
        split into words at spaces, brackets, pipes and commas, and a word that is a dot and a name is one."""
        found = []
        for chunk in text.split("{{")[1:]:
            for word in re.split(r"[\s()|,]+", chunk.split("}}")[0]):
                if word.startswith(".") and word[1:].isidentifier():
                    found.append(word[1:])
        return found

    def naming(self, documents: dict, whole: bool = True) -> dict:
        """Which variables each task names, told the plain way: every `.NAME` written anywhere in the task, its
        environment or the definitions those reach, whatever form each is written in."""
        top = documents["Taskfile.yml"]
        found = {}
        for path, document in documents.items():
            for name, body in (document.get("tasks") or {}).items():
                body = body if isinstance(body, dict) else {"cmds": [body]}
                layers = [body.get("vars") or {}, document.get("vars") or {}, top.get("vars") or {}]
                own = body if whole else {"cmds": body.get("cmds"), "dir": body.get("dir"), "env": body.get("env")}
                seeds = [own, document.get("env") or {}, top.get("env") or {}]
                pending = [hit for seed in seeds for hit in self.references(self.yaml.safe_dump(seed))]
                seen = set()
                while pending:
                    variable = pending.pop()
                    if variable in seen:
                        continue
                    seen.add(variable)
                    for layer in layers:
                        if variable in layer:
                            pending += self.references(self.yaml.safe_dump(layer[variable]))
                found[name] = seen
        return found

    @staticmethod
    def edited(value):
        if isinstance(value, dict) and len(value) == 1:
            ((form, body),) = value.items()
            return {form: EveryDefinitionTheRealTaskFilesHoldIsKeyed.edited(body)}
        if isinstance(value, bool):
            return not value
        if isinstance(value, (int, float)):
            return value + 1
        return f"{value} # edited"

    def test_editing_each_definition_changes_the_key_of_exactly_the_tasks_that_name_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.every_definition(True)

    def test_editing_each_definition_changes_the_key_of_exactly_the_tasks_a_command_run_names(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        self.every_definition(False)

    def every_definition(self, whole: bool) -> None:
        import copy  # noqa: PLC0415

        baseline, naming = self.held(self.documents, whole), self.naming(self.documents, whole)
        edits = []
        for path, document in self.documents.items():
            for variable in document.get("vars") or {}:
                edits.append((path, ("vars", variable), {task for task, names in naming.items() if variable in names}
                              if path == "Taskfile.yml" else None))
            for variable in document.get("env") or {}:
                edits.append((path, ("env", variable), None))
            for task, body in (document.get("tasks") or {}).items():
                for layer in ("vars", "env"):
                    for variable in (body.get(layer) or {}) if isinstance(body, dict) else {}:
                        edits.append((path, ("tasks", task, layer, variable), None))
        for path, where, expected in edits:
            documents = copy.deepcopy(self.documents)
            holder = documents[path]
            for step in where[:-1]:
                holder = holder[step]
            value = holder[where[-1]]
            holder[where[-1]] = self.edited(value)
            after = self.held(documents, whole)
            changed = {task for task in baseline if baseline[task] != after[task]}
            if expected is None:
                tasks_of_file = set(documents[path].get("tasks") or {})
                if where[0] == "tasks":
                    # A task that is run whole is keyed as written, its own variables and environment included;
                    # one run by its commands is keyed by its environment and the variables its commands name.
                    expected = {where[1]} if whole or where[2] == "env" or where[3] in naming[where[1]] else set()
                elif where[0] == "env":
                    expected = tasks_of_file
                else:
                    expected = {task for task in tasks_of_file if where[1] in naming[task]}
            self.assertEqual(sorted(expected), sorted(changed), f"editing {path} {'/'.join(where)}")
        self.assertTrue(edits)


# --- Each tier runs exactly the units the round selected (C3) ----------------------------


class EachTierRunsExactlyItsSelectedUnits(Rounds):
    def test_a_tier_with_no_selected_unit_is_not_started_and_the_round_says_so(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write("docs/template.md", "# template, changed\n")
        result, ran = self.runs()
        self.assertEqual((0, {"document-check:documents"}), (result.returncode, ran))
        closing = self.closing(result)
        for name, count in (("host tier", 8), ("emulation tier", 1), ("board tier", 6), ("twin tier", 1)):
            self.assertIn(f"The {name} was not started: none of its {count} unit(s) was selected.", closing)
        self.assertNotIn("component-document group was not started", "\n".join(closing))
        self.assertTrue(closing[0].startswith("ROUND GATE PASSED: 1 unit(s) ran and passed, 17 were skipped"))
        self.assertIn("document-check:documents (in the component-document group) RAN and PASSED; it ran because "
                      "no pass is recorded for the content it reads now.", closing)

    def test_a_failing_unit_stops_the_round_and_later_units_and_the_sweep_are_not_reached(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        result, ran = self.runs("--fresh", ROUND_FAIL=self.failing("two"))
        self.assertEqual(1, result.returncode)
        self.assertEqual(["build:alpha", "build:beta", "check:one", "check:two"], self.ran_logged())
        closing = self.closing(result)
        self.assertTrue(closing[0].startswith("ROUND GATE FAILED: check:two failed (exit status 1)."), closing[0])
        self.assertIn("check:two (in the host tier) RAN and FAILED (exit status 1)", self.line_of(result, "check:two"))
        for unit in ("suite:alpha", "emu/test_emu.py", "design:boards/a/a.kicad_pro", "twin/test_twin.py"):
            self.assertIn("was NOT REACHED, so it neither passed nor failed", self.line_of(result, unit))
        self.assertIn("RAN and PASSED", self.line_of(result, "check:one"))
        self.assertEqual(round_gate.NOT_REACHED, closing[-1])
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertNotIn("sweep", handle.read())

    def failing(self, *names: str) -> str:
        path = os.path.join(self.repository.side.name, "failing-now")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(names) + "\n")
        return path

    def test_a_selected_unit_needing_a_missing_tool_stops_the_round_naming_it_after_the_frozen_pass_check(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write("boards/a/plan.md", "# plan, changed\n")
        self.repository.write("boards/a/a.kicad_pro", '{"changed": 1}\n')
        result, ran = self.runs(KICAD_CLI=os.path.join(self.repository.side.name, "no-kicad"))
        self.assertEqual(1, result.returncode)
        self.assertEqual(["frozen-pass:frozen"], self.ran_logged())
        closing = self.closing(result)
        self.assertIn("need(s) a tool this machine lacks: kicad", closing[0])
        line = self.line_of(result, "design:boards/a/a.kicad_pro")
        self.assertIn("COULD NOT RUN, so it neither passed nor failed: a tool it needs is missing: kicad", line)
        self.assertIn("RAN and PASSED", self.line_of(result, "frozen-pass:frozen"))
        self.assertEqual(round_gate.NOT_REACHED, closing[-1])

    def test_a_tool_too_old_for_its_runner_stops_the_round_naming_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.say_cannot("test_tasks")
        self.repository.write("taskfiles/board.yml", self.board_tasks())
        result, _ = self.runs()
        self.assertEqual(1, result.returncode)
        self.assertIn("CANNOT RUN | test_tasks needs a tool that is too old here", self.closing(result)[0])
        self.assertIn("COULD NOT RUN", self.line_of(result, "boardtests/test_tasks.py"))

    board_tasks = AChangeRunsExactlyTheUnitsThatReadIt.board_tasks

    def test_an_unreadable_record_is_named_for_a_unit_whose_tool_is_missing(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C1: The round gate computes, for each unit, a key over: - the content of its inputs as the working tree holds them, uncommitted files and files that are untracked but not ignored included; - whether git tracks each input; - the expanded list of those inputs; - its declaration; - the gate's selection code; - the versions of the tools its declaration names. It runs the unit unless a pass younger than seven days is recorded for that key. A tool the machine lacks counts against no pass recorded with it: the unit is judged on its other inputs, and when one of them differs the unit is selected and the round stops naming the tool. It records a pass only after the unit passes in a round and only when the unit's key computed after the run equals the key computed before it, so an input edited while the unit runs records no pass, writing each record atomically, and keeps the records in one store under git's common directory, shared by every worktree of the clone. The store drops records older than the age limit. A round asked to disregard the store runs every unit. When the store, a declaration or the working tree cannot be read, the affected units run and the round says why. A unit whose declaration names a path that does not exist or a product that is unknown, which the declaration reader refuses, runs in the round and is named in the closing lines with the reason; so does a unit with no declaration, which runs in every round. The round never skips such a unit and never fails on the reader's refusal. The gate keeps no path list of its own. Tests over a synthetic repository drive each of the following, and each test fails if the units run or the passes recorded are wrong: - a second round with nothing changed; - a changed input; - a file added to a declared folder; - a deleted input; - a renamed input; - an input that becomes tracked; - an uncommitted edit; - a changed declaration; - a changed tool version; - a tool absent where a pass was recorded with it; - an input edited while the unit runs; - a pass older than the limit; - a store pruned of records past the limit; - a failed unit rerun; - a store shared with a sibling worktree; - two rounds recording at once; - a round that disregards the store; - an unreadable store; - an unreadable declaration; - a declaration naming a path that does not exist; - a declaration naming an unknown product; - a unit with no declaration. Out of scope: sharing records between machines, and the content of the declarations.
        with open(self.record_path("design:boards/a/a.kicad_pro"), "w", encoding="utf-8") as handle:
            handle.write("{")
        result, _ = self.runs(KICAD_CLI=os.path.join(self.repository.side.name, "no-kicad"))
        line = self.line_of(result, "design:boards/a/a.kicad_pro")
        self.assertIn("its recorded pass cannot be read", line)
        self.assertNotIn("no pass is recorded", line)

    record_path = AUnitRunsOnlyWhenNoPassIsRecordedForWhatItReads.record_path

    def test_a_round_selecting_no_unit_that_needs_a_missing_tool_runs_without_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write("docs/checked.md", "# checked, edited\n")
        result, ran = self.runs(KICAD_CLI=os.path.join(self.repository.side.name, "no-kicad"))
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual({"check:two", "document-check:documents", "records/test_record.py"}, ran)
        self.assertIn("kicad, missing here, was at 10.0.7 when it passed",
                      self.line_of(result, "design:boards/a/a.kicad_pro"))

    def test_an_untracked_design_fails_the_round_naming_it_after_the_frozen_pass_check(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write("boards/c/c.kicad_sch", "(kicad_sch)\n")
        self.repository.write("boards/a/plan.md", "# plan, changed\n")
        result, ran = self.runs()
        self.assertEqual(1, result.returncode)
        self.assertEqual(["frozen-pass:frozen"], self.ran_logged())
        closing = self.closing(result)
        self.assertIn("1 KiCad design file(s) git does not track: boards/c/c.kicad_sch", closing[0])
        self.assertEqual(round_gate.NOT_REACHED, closing[-1])
        self.repository.git("add", "boards/c/c.kicad_sch")
        self.assertEqual(0, self.runs()[0].returncode)

    def test_an_untracked_design_the_repository_ignores_does_not_fail_the_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write(".gitignore", "scratch/\n")
        self.repository.commit("ignore the scratch folder")
        self.repository.write("scratch/c.kicad_sch", "(kicad_sch)\n")
        result, _ = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("ROUND GATE PASSED", result.stdout)
        self.assertNotIn("git does not track", result.stdout)

    def test_a_mixed_round_runs_each_tiers_selected_units_in_order_and_states_each_one(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.durations(4242, {"check:one": 12.5, "tests/test_tool.py": 3.0})
        self.repository.write("docs/checked.md", "# checked, edited\n")
        self.repository.write("model/plant.txt", "plant, edited\n")
        self.repository.write("widgets/w.widget", "widget, edited\n")
        self.repository.write("tools/tool.py", "VALUE = 2\n")
        result, ran = self.repository.round()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(["check:two", "tests/test_tool.py", "document-check:documents", "records/test_record.py",
                          "emu/test_emu.py", "widget:widgets/w.widget"], ran)
        # The emulation module consumes a build whose own unit is skipped: it is built first, and said so.
        self.assertEqual(["build:beta"], self.repository.built(result))
        self.assertIn("build:beta was built as a product a selected unit consumes, though its own build unit was "
                      "skipped.", self.closing(result))
        self.assertIn("check:one (in the host tier) was SKIPPED, because a pass at ", self.line_of(result, "check:one"))
        self.assertIn("this saved about 12.5 s, the time the last nightly that ran in full (run 4242) measured for it",
                      self.line_of(result, "check:one"))
        self.assertIn("the time this saved is unknown, because the last nightly that ran in full (run 4242) recorded "
                      "no duration for this unit", self.line_of(result, "suite:alpha"))
        self.assertIn("The twin tier was not started", "\n".join(self.closing(result)))
        self.assertIn("about 12 s saved by the 1 whose time the nightly measured", self.closing(result)[0])
        for line in self.closing(result)[1:-1]:
            if not line.startswith("The ") and "built as a product" not in line:
                self.assertRegex(line, r"^\S+ \(in the [a-z-]+ (tier|group)\) (RAN|was|COULD|reads)")

    def test_durations_that_cannot_be_read_leave_the_time_saved_unknown_and_never_fail_the_round(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        result, ran = self.runs()
        self.assertEqual((0, set()), (result.returncode, ran))
        self.assertIn("the time this saved is unknown, because the nightly's durations could not be read (the GitHub "
                      "command-line tool", self.line_of(result, "check:one"))

    def test_a_board_unit_of_a_kind_new_to_the_gate_runs_through_the_runner_its_declaration_brings(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.repository.write("widgets/w.widget", "widget, edited\n")
        result, ran = self.runs()
        self.assertEqual((0, {"widget:widgets/w.widget"}), (result.returncode, ran))
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertIn("widget widgets/w.widget\n", handle.read())
        self.assertIn("widget:widgets/w.widget (in the board tier) RAN and PASSED",
                      self.line_of(result, "widget:widgets/w.widget"))
        # The same kind with no runner declared cannot be run alone, and the round says so rather than skip it.
        with open(os.path.join(self.repository.root, "verification-units.yaml"), encoding="utf-8") as handle:
            text = handle.read()
        self.repository.write("verification-units.yaml", text.replace(
            '  - {kind: widget, task: t:widget, run: task, select: ["--only", "{name}"]}\n', ""))
        result, ran = self.runs("--fresh")
        self.assertEqual(1, result.returncode)
        self.assertIn("no runner is declared for widget units of t:widget", self.closing(result)[0])


    def whole_round_repository(self) -> None:
        """A declaration file with a runner entry the reader refuses, so the units it declares cannot be found."""
        with open(os.path.join(self.repository.root, "verification-units.yaml"), encoding="utf-8") as handle:
            text = handle.read()
        self.repository.write("verification-units.yaml", text + "  - {kind: widget, task: t:widget, run: task, extra: 1}\n")

    def logged_words(self) -> set[str]:
        with open(self.repository.log, encoding="utf-8") as handle:
            return {line.split()[0] for line in handle if line.strip()}

    def test_a_refused_declaration_makes_every_tier_run_whole_and_the_sweep_follow(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.whole_round_repository()
        result, _ = self.runs()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({"build", "check", "suite", "module", "host-run", "document", "record", "emulation", "frozen",
                           "design", "boardtest", "widget", "twin", "sweep"}, self.logged_words())
        self.assertIn("a declaration cannot be read", result.stdout)
        self.assertIn("ROUND GATE PASSED: every tier's tasks ran whole and passed", result.stdout)

    def test_an_untracked_design_fails_a_whole_round_naming_it_before_any_board_task(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.whole_round_repository()
        self.repository.write("boards/c/c.kicad_sch", "(kicad_sch)\n")
        result, _ = self.runs()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("ROUND GATE FAILED: the working tree holds 1 KiCad design file(s) git does not track: "
                      "boards/c/c.kicad_sch", result.stdout)
        self.assertEqual({"build", "check", "suite", "module", "host-run", "document", "record", "emulation"},
                         self.logged_words())
        self.assertEqual(round_gate.NOT_REACHED, result.stdout.splitlines()[-1])
        self.repository.git("add", "boards/c/c.kicad_sch")
        self.assertEqual(0, self.runs()[0].returncode)

    def round_through_the_task_file(self, handed: bool):
        """One round started as the project's check:round starts it, through the task runner, with the tool
        variable set nowhere but in the task file's default, and the units' passes not yet recorded."""
        arguments = [sys.executable, os.path.join(TOOLS, "round_gate.py"), "--task", shutil.which("task") or "task",
                     "--sweep", "t:sweep", "--gh", self.repository.gh]
        for option, name in SYNTHETIC_TIERS:
            arguments += [option, name]
        prefix = 'KICAD_CLI="{{.KICAD_CLI}}" ' if handed else ""
        self.repository.write("round.yml", "version: '3'\nvars:\n  KICAD_CLI: '{{.KICAD_CLI | default \"%s\"}}'\n"
                              "tasks:\n  round:\n    cmds:\n      - '%s%s'\n"
                              % (self.repository.kicad, prefix, " ".join(arguments)))
        # The variable is set nowhere but the task file: not by the synthetic repository and not by the caller,
        # whose own round hands it over (the project's check:round sets KICAD_CLI for every tier it runs).
        environment = {name: value for name, value in {**os.environ, **self.repository.environment()}.items()
                       if name != "KICAD_CLI"}
        # The search path is the caller's as it stands now: the repository's environment holds the one captured at
        # import, which on a machine keeping kicad-cli in a system folder (/usr/bin) would find it anyway.
        environment["PATH"] = os.environ["PATH"]
        return subprocess.run([shutil.which("task") or "task", "-t", "round.yml", "round"], cwd=self.repository.root,
                              capture_output=True, text=True, check=False, env=environment)

    def test_a_tool_found_only_through_the_task_files_default_is_present_not_absent(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        found = self.round_through_the_task_file(handed=True)
        self.assertEqual(0, found.returncode, found.stdout + found.stderr)
        self.assertNotIn("a tool this machine lacks", found.stdout)
        self.assertIn("ROUND GATE PASSED", found.stdout)
        # The same round with the variable not handed over looks for kicad-cli on the search path alone.
        shutil.rmtree(self.repository.store())
        # A search path holding only what the round starts, since a machine may keep kicad-cli in a system folder.
        with tempfile.TemporaryDirectory() as folder:
            for program in ("task", "git", "sh", "bash", "python3"):
                os.symlink(sys.executable if program == "python3" else shutil.which(program),
                           os.path.join(folder, program))
            with mock.patch.dict(os.environ, {"PATH": folder}):
                blind = self.round_through_the_task_file(handed=False)
        self.assertNotEqual(0, blind.returncode, blind.stdout)
        self.assertIn("a tool this machine lacks: kicad", blind.stdout)

    def test_the_project_hands_the_gate_every_tool_variable_the_task_file_defaults(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        import unit_reads  # noqa: PLC0415

        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        (command,) = [line for line in task_commands(taskfile, "check:round") if "round_gate.py" in line]
        for variable in unit_reads.TOOL_VARIABLES:
            with self.subTest(variable=variable):
                self.assertIn(f'{variable}="{{{{.{variable}}}}}"', command)
                self.assertRegex(taskfile, rf"(?m)^  {variable}:")
        # Every variable a tool query reads from the environment is one of them, or one the task file does not default.
        with open(os.path.join(TOOLS, "unit_reads.py"), encoding="utf-8") as handle:
            source = handle.read()
        read = set(re.findall(r'_executable\(env, "(\w+)"', source))
        self.assertEqual(set(), read - set(unit_reads.TOOL_VARIABLES))


class TheRunnerAUnitsKindDeclaresIsReadFromItsTiersFile(unittest.TestCase):
    """The runner of each kind of unit is part of the kind's declaration, so a new kind brings its runner and the
    gate does not change; a runner that cannot be used as written is refused, naming it."""

    def catalogue(self, runners: str):
        import unit_reads  # noqa: PLC0415
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        files = {
            "Taskfile.yml": "version: '3'\ntasks:\n  t:one:\n    cmds:\n      - python3 a.py\n      - python3 b.py\n"
                            "  t:two:\n    cmds:\n      - python3 a.py one\n      - python3 a.py two\n",
            "verification-units.yaml": "discover:\n  - {task: t:two, kind: thing, pattern: 'a.py (\\S+)$'}\n"
                                       "units:\n  - {id: thing:one}\n  - {id: thing:two}\n" + runners,
        }
        for path, content in files.items():
            with open(os.path.join(scratch.name, path), "w", encoding="utf-8") as handle:
                handle.write(content)
        return unit_reads.discover(scratch.name)

    def test_a_runner_matching_no_command_or_two_stops_the_round_with_its_closing_lines(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        catalogue = self.catalogue("runners:\n  - {kind: thing, task: t:two, run: command, command: one}\n")
        (unit, _) = catalogue.units
        for text, count in (("absent", 0), ("a.py", 2)):
            with self.subTest(count=count):
                runner = unit_reads.Runner("thing", "t:two", "command", command=text, source="verification-units.yaml")
                compiler = round_gate.Compiler("task", catalogue.root, catalogue)
                with mock.patch.object(compiler, "commands", return_value=["a.py one", "a.py two"]):
                    with self.assertRaises(unit_passes.RunnerProblem) as raised:
                        compiler.plan(runner, [unit])
                self.assertIn(f"{count} of t:two's commands hold {text!r}", str(raised.exception))
                outcome = round_gate.Outcome(unit_passes.Choice(unit, True, "it changed"), "host")
                with mock.patch.object(compiler.catalogue, "runner", return_value=runner), \
                        mock.patch.object(compiler, "commands", return_value=["a.py one", "a.py two"]):
                    failure = round_gate.run_units([outcome], compiler, None, catalogue.root, set(), [outcome])
                self.assertIn("could not be put together", failure)
                self.assertEqual("could-not-run", outcome.state)

    def test_a_runner_is_found_for_its_kind_and_task_and_a_malformed_one_is_refused_naming_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        catalogue = self.catalogue("runners:\n  - {kind: thing, task: t:two, run: task, select: [--only, '{name}']}\n")
        self.assertEqual([], [refusal.record() for refusal in catalogue.refusals])
        (one, two) = catalogue.units
        runner = catalogue.runner(one)
        self.assertEqual(("thing", "t:two", "task", False), (runner.kind, runner.task, runner.run, runner.alone))
        self.assertEqual(["--only", "one", "--only", "two"], runner.words(one) + runner.words(two))
        for runners, mention in (
            ("  - {kind: thing, task: t:none, run: task}\n", "names a task no task file defines"),
            ("  - {kind: thing, task: t:two, run: sometimes}\n", "is not one of own-command, command, task"),
            ("  - {kind: thing, task: t:one, run: command, command: py}\n", "2 of t:one's commands hold 'py'"),
            ("  - {kind: thing, task: t:one, run: command}\n", "names the text it holds"),
            ("  - {kind: thing, task: t:two, run: own-command, select: [x]}\n", "adds nothing"),
            ("  - {kind: thing, task: t:two, run: task, extra: 1}\n", "is not a key of a runner"),
            ("  - {kind: thing, task: t:two, run: task}\n  - {kind: thing, task: t:two, run: task}\n", "is declared again"),
        ):
            with self.subTest(mention=mention):
                refusals = [refusal.reason for refusal in self.catalogue("runners:\n" + runners).refusals]
                self.assertTrue([reason for reason in refusals if mention in reason], refusals)


# --- Units that read committed content (C4) -------------------------------------------------


class AUnitReadingTheLastCommitIsKeyedAndReportedOnIt(Rounds):
    PROOF = "proofs/p.kicad_pcb"
    UNIT = "boardtests/test_proof.py"

    def test_a_committed_change_runs_the_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C4: For a unit whose declaration marks inputs as read from the last commit, as the proof-design tests read their designs, the key is taken from the committed content of those inputs. When the working tree changes one of them without committing it, the closing lines state that the unit verified the committed version and name the file. Tests drive such a unit with a committed change, with an uncommitted change and with no change, and each fails if the unit is skipped against content it did not read or the statement is missing. Out of scope: making those tests read the working tree.
        self.repository.change_and_commit(self.PROOF)
        result, ran = self.runs()
        self.assertEqual((0, {self.UNIT}), (result.returncode, ran))
        self.assertFalse([line for line in self.closing(result) if "verified the committed version" in line])

    def test_an_uncommitted_change_does_not_run_the_unit_and_the_round_says_it_verified_the_committed_version(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C4: For a unit whose declaration marks inputs as read from the last commit, as the proof-design tests read their designs, the key is taken from the committed content of those inputs. When the working tree changes one of them without committing it, the closing lines state that the unit verified the committed version and name the file. Tests drive such a unit with a committed change, with an uncommitted change and with no change, and each fails if the unit is skipped against content it did not read or the statement is missing. Out of scope: making those tests read the working tree.
        self.repository.write(self.PROOF, "(kicad_pcb edited, not committed)\n")
        result, ran = self.runs()
        self.assertEqual((0, set()), (result.returncode, ran))
        self.assertIn(f"{self.UNIT} reads {self.PROOF} from the last commit, so it verified the committed version of "
                      f"{self.PROOF}, not the uncommitted change the working tree holds.", self.closing(result))
        result, ran = self.runs("--fresh")
        self.assertIn(self.UNIT, ran)
        self.assertIn(f"{self.UNIT} reads {self.PROOF} from the last commit, so it verified the committed version",
                      "\n".join(self.closing(result)))

    def test_no_change_runs_nothing_and_says_nothing_of_the_committed_version(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C4: For a unit whose declaration marks inputs as read from the last commit, as the proof-design tests read their designs, the key is taken from the committed content of those inputs. When the working tree changes one of them without committing it, the closing lines state that the unit verified the committed version and name the file. Tests drive such a unit with a committed change, with an uncommitted change and with no change, and each fails if the unit is skipped against content it did not read or the statement is missing. Out of scope: making those tests read the working tree.
        result, ran = self.runs()
        self.assertEqual((0, set()), (result.returncode, ran))
        self.assertFalse([line for line in self.closing(result) if "verified the committed version" in line])


class TheRoundSweepsTheChangedLinesAfterTheTiers(Rounds):
    def sweep(self, status: int, account: dict | None) -> dict:
        told = os.path.join(self.repository.side.name, "sweep.json")
        with open(told, "w", encoding="utf-8") as handle:
            json.dump({"status": status, "account": account}, handle)
        handed = os.path.join(self.repository.side.name, "handed.json")
        return {"ROUND_SWEEP": told, "ROUND_HANDED": handed}

    def test_the_sweep_runs_after_the_tiers_and_is_handed_the_changed_lines(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("src/one.c", "int one;\nint two;\n")
        environment = self.sweep(0, {"state": "ran", "outcome": "passed", "files": 1, "lines": 1})
        result, ran = self.runs(**environment)
        self.assertEqual(0, result.returncode, result.stdout)
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertEqual("sweep", handle.read().split()[-1])
        with open(environment["ROUND_HANDED"], encoding="utf-8") as handle:
            self.assertEqual({"src/one.c": [2]}, json.load(handle)["files"])
        with open(environment["ROUND_HANDED"] + ".marker", encoding="utf-8") as handle:
            self.assertTrue(handle.read())
        self.assertIn("the mutation sweep of the 1 changed plant line(s) in 1 file(s) ran and passed",
                      self.closing(result)[0])

    def test_a_seeded_surviving_mutant_reported_by_the_sweep_fails_the_round_as_a_finding(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        environment = self.sweep(1, {"state": "ran", "outcome": "found-a-problem", "files": 1, "lines": 2})
        result, ran = self.runs(**environment)
        self.assertEqual((1, set()), (result.returncode, ran))
        self.assertIn("FOUND A PROBLEM", self.closing(result)[0])
        self.assertIn("This is a finding, not a failure to look", self.closing(result)[-1])

    def test_a_sweep_leaving_no_account_fails_the_round_rather_than_passing(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        result, _ = self.runs(**self.sweep(0, None))
        self.assertEqual(1, result.returncode)
        self.assertIn("COULD NOT RUN", self.closing(result)[0])

    def test_an_unmeasurable_change_runs_the_tiers_then_fails_naming_the_cause_and_remedy(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("update-ref", "-d", "refs/remotes/origin/main")
        result, ran = self.runs()
        self.assertEqual((1, set()), (result.returncode, ran))
        self.assertIn("the mutation sweep COULD NOT RUN, because the round could not tell which plant lines",
                      self.closing(result)[0])
        self.assertIn("git fetch origin main", self.closing(result)[-1])

    def test_a_branch_changing_no_population_line_passes_and_says_the_sweep_was_skipped(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("docs/unread.md", "changed\n")
        result, _ = self.runs()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertIn("the mutation sweep was correctly SKIPPED", "\n".join(self.closing(result)))

    def test_a_sweep_that_could_not_look_fails_the_round_and_is_not_called_a_finding(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("src/one.c", "int one;\nint two;\n")
        result, _ = self.runs(**self.sweep(1, {"state": "could-not-run", "outcome": "could-not-look", "files": 1,
                                                "lines": 1, "detail": "the triage record cannot be read."}))
        self.assertEqual(1, result.returncode, result.stdout)
        closing = "\n".join(self.closing(result))
        self.assertIn("COULD NOT LOOK (exit status", closing)
        self.assertIn("the triage record cannot be read.", closing)
        self.assertNotIn("FOUND A PROBLEM", closing)

    def test_a_missing_toolchain_fails_the_round_and_says_it_is_missing(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("src/one.c", "int one;\nint two;\n")
        result, _ = self.runs(**self.sweep(1, {"state": "could-not-run", "outcome": "could-not-look", "files": 1,
                                                "lines": 1, "toolchain_missing": True,
                                                "detail": "no clang-19 was found."}))
        self.assertEqual(1, result.returncode, result.stdout)
        closing = "\n".join(self.closing(result))
        self.assertIn("the mutation toolchain the sweep needs is MISSING", closing)
        self.assertIn("no clang-19 was found.", closing)
        self.assertNotIn("FOUND A PROBLEM", closing)

    def test_an_account_the_exit_status_contradicts_fails_the_round(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        for status, outcome in ((0, "found-a-problem"), (0, "could-not-look"), (1, "passed"), (1, "skipped")):
            with self.subTest(status=status, outcome=outcome):
                result, _ = self.runs(**self.sweep(status, {"state": "ran", "outcome": outcome, "files": 1,
                                                            "lines": 1}))
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertIn("left no account the round can read", "\n".join(self.closing(result)))

    def test_a_problem_found_before_any_mutant_is_drawn_is_still_a_finding(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        result, _ = self.runs(**self.sweep(1, {"state": "could-not-run", "outcome": "found-a-problem"}))
        self.assertEqual(1, result.returncode, result.stdout)
        closing = "\n".join(self.closing(result))
        self.assertIn("FOUND A PROBLEM before drawing any mutant", closing)
        self.assertNotIn("COULD NOT", closing)

    def test_a_host_failure_leaves_the_sweep_not_reached(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("src/one.c", "changed\n")
        self.repository.fail("one")
        result, _ = self.runs()
        self.assertEqual(1, result.returncode, result.stdout)
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertNotIn("sweep", handle.read().split())
        self.assertIn("The mutation sweep was NOT REACHED", "\n".join(self.closing(result)))

    def test_an_emulation_failure_leaves_the_sweep_not_reached(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("model/plant.txt", "changed\n")
        self.repository.fail("test_emu")
        result, _ = self.runs()
        self.assertEqual(1, result.returncode, result.stdout)
        with open(self.repository.log, encoding="utf-8") as handle:
            self.assertNotIn("sweep", handle.read().split())
        self.assertIn("The mutation sweep was NOT REACHED", "\n".join(self.closing(result)))

    def lock(self, path: str) -> None:
        if os.geteuid() == 0:
            self.skipTest("a superuser reads a file whatever its mode")
        full = os.path.join(self.repository.root, path)
        os.chmod(full, 0)
        self.addCleanup(os.chmod, full, 0o644)

    def test_lines_of_a_source_that_cannot_be_read_are_handed_to_the_sweep_as_unread(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("tools/locked.c", "a\n")
        self.lock("tools/locked.c")
        environment = self.sweep(1, {"state": "could-not-run", "outcome": "could-not-look", "lines_unknown": True,
                                     "detail": "run the round again."})
        result, _ = self.runs(**environment)
        self.assertEqual(1, result.returncode, result.stdout)
        with open(environment["ROUND_HANDED"], encoding="utf-8") as handle:
            self.assertEqual(["tools/locked.c"], list(json.load(handle)["unreadable"]))
        closing = "\n".join(self.closing(result))
        self.assertIn("the round could not tell which plant lines", closing)
        self.assertNotIn("FOUND A PROBLEM", closing)

    def test_a_document_whose_lines_cannot_be_read_does_not_fail_the_round(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("docs/locked.md", "a\n")
        self.lock("docs/locked.md")
        environment = self.sweep(0, {"state": "skipped", "outcome": "skipped", "files": 0, "lines": 0})
        result, _ = self.runs(**environment)
        self.assertEqual(0, result.returncode, result.stdout)
        with open(environment["ROUND_HANDED"], encoding="utf-8") as handle:
            self.assertEqual(["docs/locked.md"], list(json.load(handle)["unreadable"]))

    def test_a_task_dropping_the_restriction_fails_the_round_without_sweeping(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("src/one.c", "int one;\nint two;\n")
        missing = os.path.join(self.repository.side.name, "no-project-here")
        dropping = self.repository.executable("dropping-task", (
            "#!/bin/sh\n"
            'for word in "$@"; do if [ "$word" = "t:sweep" ]; then\n'
            f'  exec "{sys.executable}" "{os.path.join(TOOLS, "mull_sweep.py")}" --project "{missing}"\n'
            "fi; done\n"
            f'exec "{shutil.which("task")}" "$@"\n'
        ))
        result, _ = self.runs("--task", dropping)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertFalse(os.path.exists(missing))
        closing = "\n".join(self.closing(result))
        self.assertIn("the mutation sweep COULD NOT LOOK", closing)
        self.assertIn("did not forward --changed-lines", closing)


# --- What the sweep is handed: the change measured from the merge-base -----------------


class TheBaseIsTheRemoteTrackingMain(unittest.TestCase):
    """The measurement guards against git state that is unusually configured, not against a producer rewriting the tree."""

    def setUp(self):
        self.repository = SyntheticRepository()
        self.addCleanup(self.repository.cleanup)
        self.repository.change_and_commit("firmware/src/control/loop.c")

    def test_a_stale_remote_tracking_main_charges_mains_later_change_to_the_branch(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("checkout", "-q", "main")
        self.repository.change_and_commit("firmware/include/hw.h")
        self.repository.git("checkout", "-q", "-B", "feature", "main")
        self.repository.change_and_commit("docs/machine/notes.md")
        change = round_gate.changed(self.repository.root)
        self.assertEqual(["docs/machine/notes.md", "firmware/include/hw.h"], change.paths)

    def test_a_local_branch_named_like_the_base_does_not_shadow_it(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("branch", "origin/main", "HEAD")
        self.assertEqual(["firmware/src/control/loop.c"], round_gate.changed(self.repository.root).paths)

    def test_git_that_cannot_be_run_leaves_the_change_untold_and_says_why(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        with mock.patch.dict(os.environ, {"PATH": empty.name}):
            change = round_gate.changed(self.repository.root)
        self.assertIsNone(change.paths)
        self.assertIn("git could not be run", change.lines_unknown_because)


class TheChangeIsMeasuredFromTheMergeBaseAndTheWorkingTree(unittest.TestCase):
    def setUp(self):
        self.repository = SyntheticRepository()
        self.addCleanup(self.repository.cleanup)

    def test_what_main_gained_after_the_branch_left_it_is_not_charged_to_the_branch(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("checkout", "-q", "main")
        self.repository.change_and_commit("firmware/src/control/loop.c")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "feature")
        self.repository.change_and_commit("docs/machine/notes.md")
        self.assertEqual(["docs/machine/notes.md"], round_gate.changed(self.repository.root).paths)

    def test_an_uncommitted_edit_to_a_firmware_file_counts(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("firmware/include/hw.h", "#pragma once\nint x;\n")
        change = round_gate.changed(self.repository.root)
        self.assertEqual(["firmware/include/hw.h"], change.paths)
        self.assertEqual({"firmware/include/hw.h": [2]}, change.lines)

    def test_a_staged_but_uncommitted_edit_counts(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("firmware/include/hw.h", "#pragma once\nint x;\n")
        self.repository.git("add", "firmware/include/hw.h")
        self.assertEqual(["firmware/include/hw.h"], round_gate.changed(self.repository.root).paths)

    def test_an_ignored_build_output_is_not_a_new_file_of_the_change(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("firmware/.pio/build/native/program", "binary\n")
        self.assertEqual([], round_gate.changed(self.repository.root).paths)

    def test_the_change_is_read_from_the_repository_root_when_started_below_it(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("firmware/src/control/new.c", "int new_one;\n")
        change = round_gate.changed(os.path.join(self.repository.root, "docs"))
        self.assertEqual(["firmware/src/control/new.c"], change.paths)

    def test_a_relative_diff_configuration_does_not_hide_changes_outside_the_start(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("config", "diff.relative", "true")
        self.repository.change_and_commit("firmware/src/control/loop.c")
        change = round_gate.changed(os.path.join(self.repository.root, "docs"))
        self.assertEqual(["firmware/src/control/loop.c"], change.paths)


PLANT = "firmware/src/plant/common/plant_step.c"


class TheChangedLinesAreMeasuredTheWayThePathsAre(unittest.TestCase):
    """The lines come from the same merge-base and working tree as the paths,
    so the sweep is handed exactly the change the tiers were chosen by."""

    def setUp(self):
        self.repository = SyntheticRepository()
        self.addCleanup(self.repository.cleanup)

    def lines(self) -> dict:
        change = round_gate.changed(self.repository.root)
        self.assertIsNotNone(change.lines, change.lines_problem)
        return change.lines

    def test_a_modified_line_is_a_changed_line_and_its_neighbours_are_not(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "one\ntwo\nTHREE\nfour\nfive\n")
        self.assertEqual({PLANT: [3]}, self.lines())

    def test_separate_hunks_each_contribute_their_new_side_lines(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "ONE\ntwo\nthree\nfour\nFIVE\nsix\n")
        self.assertEqual({PLANT: [1, 5, 6]}, self.lines())

    def test_inserted_lines_are_changed_lines_on_the_new_side(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "one\ntwo\nnew a\nnew b\nthree\nfour\nfive\n")
        self.assertEqual({PLANT: [3, 4]}, self.lines())

    def test_a_hunk_that_only_deletes_still_counts_the_file_as_changed(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "one\nthree\nfour\nfive\n")
        self.assertEqual({PLANT: []}, self.lines())

    def test_a_deleted_file_counts_as_changed_with_no_line_left(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("rm", "-q", PLANT)
        self.repository.commit("delete")
        self.assertEqual({PLANT: []}, self.lines())

    def test_every_line_of_a_new_file_not_yet_committed_is_a_changed_line(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write("firmware/src/plant/common/added.c", "a\nb\nc\n")
        self.repository.write("firmware/src/plant/common/unterminated.c", "a\nb")
        self.repository.write("firmware/src/plant/common/empty.c", "")
        self.assertEqual(
            {
                "firmware/src/plant/common/added.c": [1, 2, 3],
                "firmware/src/plant/common/unterminated.c": [1, 2],
                "firmware/src/plant/common/empty.c": [],
            },
            self.lines(),
        )

    def test_committed_and_uncommitted_lines_are_both_counted(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "ONE\ntwo\nthree\nfour\nfive\n")
        self.repository.commit("first line")
        self.repository.write(PLANT, "ONE\ntwo\nthree\nFOUR\nfive\n")
        self.assertEqual({PLANT: [1, 4]}, self.lines())

    def test_lines_main_changed_after_the_branch_left_it_are_not_charged_to_the_branch(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.git("checkout", "-q", "main")
        self.repository.write(PLANT, "ONE\ntwo\nthree\nfour\nfive\n")
        self.repository.commit("main's own change")
        self.repository.track("main")
        self.repository.git("checkout", "-q", "feature")
        self.repository.write(PLANT, "one\ntwo\nthree\nfour\nFIVE\n")
        self.assertEqual({PLANT: [5]}, self.lines())

    def test_every_changed_path_is_handed_over_with_its_lines(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # Which of them are in the sweep's population is the sweep's to say.
        self.repository.change_and_commit("docs/machine/notes.md")
        self.repository.write(PLANT, "one\nTWO\nthree\nfour\nfive\n")
        self.assertEqual({"docs/machine/notes.md": [2], PLANT: [2]}, self.lines())

    def test_a_path_with_pattern_characters_is_read_as_the_path_it_is(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        odd = "firmware/src/plant/common/odd name [1]*.c"
        self.repository.write(odd, "a\nb\n")
        self.repository.commit("odd")
        self.repository.track("HEAD")
        self.repository.write(odd, "a\nB\n")
        self.assertEqual({odd: [2]}, self.lines())

    def test_content_in_no_particular_encoding_is_measured(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        with open(os.path.join(self.repository.root, PLANT), "wb") as handle:
            handle.write(b"one\n\xff\xfe two\nthree\nfour\nfive\n")
        self.assertEqual({PLANT: [2]}, self.lines())

    def test_the_lines_are_relative_to_the_top_level_when_started_below_it(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.repository.write(PLANT, "one\ntwo\nthree\nfour\nFIVE\n")
        change = round_gate.changed(os.path.join(self.repository.root, "docs"))
        self.assertEqual(self.repository.root, os.path.realpath(change.root))
        self.assertEqual({PLANT: [5]}, change.lines)

    def measured_under(self, settings: dict[str, str], attributes: str = "",
                       environment: dict[str, str] | None = None) -> dict:
        """The lines measured with the repository configured and the environment set as given."""
        for key, value in settings.items():
            self.repository.git("config", key, value)
        if attributes:
            self.repository.write(".git/info/attributes", attributes)
        with mock.patch.dict(os.environ, environment or {}):
            return self.lines()

    def test_the_diff_settings_and_environment_that_shape_hunks_are_pinned(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # Lines 2 and 5 change and lines 3 and 4 between them do not. Each
        # setting below, left to itself, joins the two hunks, widens them with
        # context, hides them or shifts them, and would charge the branch with
        # lines it never changed or drop the ones it did.
        cases = {
            "diff.interHunkContext": ({"diff.interHunkContext": "5"}, "", None),
            "GIT_DIFF_OPTS": ({}, "", {"GIT_DIFF_OPTS": "-u3"}),
            "a -diff attribute": ({}, "*.c -diff\n", None),
            "a textconv driver": (
                {"diff.shift.textconv": "sed 1d"}, "*.c diff=shift\n", None
            ),
            "color.ui": ({"color.ui": "always"}, "", None),
            "diff.external": ({"diff.external": "true"}, "", None),
            "GIT_EXTERNAL_DIFF": ({}, "", {"GIT_EXTERNAL_DIFF": "true"}),
            "diff.relative": ({"diff.relative": "true"}, "", None),
            "diff.context": ({"diff.context": "4"}, "", None),
        }
        for name, (settings, attributes, environment) in cases.items():
            with self.subTest(setting=name):
                repository = SyntheticRepository()
                self.addCleanup(repository.cleanup)
                self.repository = repository
                repository.write(PLANT, "one\nTWO\nthree\nfour\nFIVE\n")
                self.assertEqual({PLANT: [2, 5]}, self.measured_under(settings, attributes, environment))

    def test_a_content_filter_the_repository_declares_is_applied(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # A clean filter is the repository's statement of what its content is,
        # not a way of showing a diff, so the measure is of the filtered
        # content: the filter drops the first line, and the change on line 5
        # is measured where the filtered file has it, on line 4.
        self.repository.write(PLANT, "one\ntwo\nthree\nfour\nFIVE\n")
        self.assertEqual({PLANT: [5]}, self.lines())
        self.assertEqual(
            {PLANT: [4]},
            self.measured_under({"filter.drop.clean": "sed 1d"}, f"/{PLANT} filter=drop\n"),
        )

    def test_this_repository_declares_no_content_filter_for_the_sweeps_sources(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # The measure applies a declared filter, so a filter on a C source or
        # header here would move the lines the round charges a branch with.
        # Every tracked one under the firmware is checked, which takes in all
        # the sweep can draw from.
        listed = subprocess.run(
            ["git", "-C", REPOSITORY, "ls-files", "-z", "--", "firmware/*.c", "firmware/*.h"],
            capture_output=True, text=True, check=True,
        )
        sources = [path for path in listed.stdout.split("\0") if path]
        self.assertTrue(sources)
        attributes = subprocess.run(
            ["git", "-C", REPOSITORY, "check-attr", "-z", "--stdin", "filter"],
            input="\0".join(sources) + "\0", capture_output=True, text=True, check=True,
        )
        fields = attributes.stdout.split("\0")
        declared = {
            fields[index]: fields[index + 2]
            for index in range(0, len(fields) - 2, 3)
            if fields[index + 2] != "unspecified"
        }
        self.assertEqual({}, declared)

    def test_the_diff_algorithm_and_hunk_placement_are_gits_defaults_whatever_is_configured(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        # Each pair is an edit two diffs of the same change attribute to
        # different lines: the configured one would charge the branch with
        # lines git's default does not.
        cases = {
            "diff.algorithm": (
                {"diff.algorithm": "histogram"},
                "b\n{\nb\n{\nb\n", "{\nb\n{\nb\na\nb\n{\nb\n", [1, 5, 6],
            ),
            "diff.indentHeuristic": (
                {"diff.indentHeuristic": "false"},
                "}\n}\n  b\n\nf {\n  a\n\n", "}\n}\n}\n  b\n\nf {\n  a\n\n", [2],
            ),
        }
        for name, (settings, old, new, expected) in cases.items():
            with self.subTest(setting=name):
                repository = SyntheticRepository()
                self.addCleanup(repository.cleanup)
                self.repository = repository
                repository.write(PLANT, old)
                repository.commit("old")
                repository.track("HEAD")
                repository.write(PLANT, new)
                self.assertEqual({PLANT: expected}, self.lines())
                self.assertEqual({PLANT: expected}, self.measured_under(settings))

    def test_no_remote_tracking_main_leaves_the_lines_unknown_and_says_why(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        repository = SyntheticRepository(with_tracking=False)
        self.addCleanup(repository.cleanup)
        change = round_gate.changed(repository.root)
        self.assertIsNone(change.lines)
        self.assertIn("no remote-tracking origin/main", change.lines_unknown_because)


    def lock(self, path: str) -> None:
        """Leave a file in the working tree that nothing can read."""
        if os.geteuid() == 0:
            self.skipTest("a superuser reads a file whatever its mode")
        full = os.path.join(self.repository.root, path)
        os.chmod(full, 0)
        self.addCleanup(os.chmod, full, 0o644)

    def test_an_unreadable_new_file_is_set_apart_while_every_other_line_is_told(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        locked = "firmware/src/plant/common/locked.c"
        self.repository.write(locked, "a\n")
        self.lock(locked)
        self.repository.write(PLANT, "one\nTWO\nthree\nfour\nfive\n")
        change = round_gate.changed(self.repository.root)
        self.assertEqual(sorted([locked, PLANT]), change.paths)
        self.assertEqual({PLANT: [2]}, change.lines)
        self.assertEqual([locked], list(change.unreadable))
        self.assertIn("could not be read", change.unreadable[locked])
        self.assertEqual("", change.lines_unknown_because)



    def test_the_gate_and_the_sweep_agree_on_what_kind_of_file_is_swept(self):
        # SOL-SWEEP-CHANGED-LINES-WITH-PATH-SELECTED-TIERS.C1: The round gate sweeps the mutants drawn from the plant lines the branch changes
        self.assertTrue(round_gate.could_be_swept("firmware/src/plant/common/plant_step.c"))
        self.assertTrue(round_gate.could_be_swept("firmware/src/plant/common/plant_step.h"))
        self.assertFalse(round_gate.could_be_swept("firmware/src/plant/common/notes.md"))
        self.assertFalse(round_gate.could_be_swept("firmware/src/plant/common/plant_step.cpp"))


class TheGateNotesAMarkerLineBehindAnEscapeSequence(unittest.TestCase):
    def run_noting_lines(self, lines):
        process = mock.Mock()
        process.stderr = iter(lines)
        process.wait.return_value = 2
        with mock.patch.object(task_gate.subprocess, "Popen", return_value=process), \
                mock.patch("sys.stderr") as stderr, mock.patch("builtins.print"):
            status, noted = task_gate.run_noting("task", "t", ".", "round gate", "board tier", round_gate.MISSING_TOOL)
        return noted, "".join(call.args[0] for call in stderr.write.call_args_list)

    def test_a_marker_line_led_by_an_escape_sequence_is_noted_and_passed_on_unchanged(self):
        # SOL-ROUND-GATE-NOTES-MISSING-TOOL-UNDER-HOSTED-RUNNER.C1: a pure case feeds the gate a marker line preceded by an escape sequence
        for lead in ("", "\x1b[0m", "\x1b[31;1m", "\x1b[0m\x1b[0m", "\x1b[?25h"):
            with self.subTest(lead=lead):
                line = f"{lead}CANNOT RUN | a tool is missing\n"
                noted, passed = self.run_noting_lines(["progress\n", line])
                self.assertEqual(["CANNOT RUN | a tool is missing"], noted)
                self.assertEqual("progress\n" + line, passed)

    def test_a_line_that_only_mentions_the_marker_or_has_none_is_not_noted(self):
        # SOL-ROUND-GATE-NOTES-MISSING-TOOL-UNDER-HOSTED-RUNNER.C1: the gate notes the line that begins with the marker
        noted, _ = self.run_noting_lines(["\x1b[0mtask: CANNOT RUN | x\n", "\x1b[0m plain\n", "\x1b[1mCANNOT\n"])
        self.assertEqual([], noted)


class TheRealTaskRunnerLetsTheMissingToolLineReachTheGate(unittest.TestCase):
    def noted_with(self, colour):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with open(os.path.join(directory.name, "Taskfile.yml"), "w", encoding="utf-8") as handle:
            handle.write(
                'version: "3"\n'
                "tasks:\n"
                "  needs-tool:\n"
                "    cmds:\n"
                "      - echo 'some progress' >&2\n"
                "      - echo 'CANNOT RUN | a tool the task needs is missing' >&2\n"
                "      - exit 2\n"
            )
        environment = {name: value for name, value in os.environ.items()
                       if name not in ("CI", "FORCE_COLOR", "NO_COLOR", "CLICOLOR_FORCE")}
        if colour:
            environment["CI"] = "true"
        with mock.patch.dict(os.environ, environment, clear=True), mock.patch("sys.stderr"), mock.patch("builtins.print"):
            return task_gate.run_noting(
                shutil.which("task"), "needs-tool", directory.name, "round gate", "board tier",
                round_gate.MISSING_TOOL,
            )

    def test_a_line_a_task_writes_to_standard_error_is_noted_by_its_marker(self):
        # SOL-ROUND-GATE-NOTES-MISSING-TOOL-UNDER-HOSTED-RUNNER.C1: The test runs the real task runner on a throwaway task under both settings and fails if either does not note the line
        for colour in (False, True):
            with self.subTest(colour_forced=colour):
                status, noted = self.noted_with(colour)
                self.assertNotEqual(0, status)
                self.assertEqual(["CANNOT RUN | a tool the task needs is missing"], noted)


class TheRoundNeedsOnlyTheStandardLibrary(unittest.TestCase):
    """The round runs the gate, so a third-party import made as the gate loads fails the round with a traceback on a
    machine that lacks it, where an import made when it is needed can say what is missing."""

    def test_the_gate_and_its_tests_import_only_the_standard_library(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C1: The round gate runs the host tier and the emulation tier only for changes each exercises
        modules = ("round_gate.py", "task_gate.py", "unit_passes.py", "unit_reads.py", "daily_status.py")
        for path in [os.path.join(TOOLS, name) for name in modules] + [os.path.abspath(__file__)]:
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            imported = set()
            for node in tree.body:
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    imported.add(node.module.split(".")[0])
            with self.subTest(path=os.path.basename(path)):
                self.assertIn("sys", imported)
                foreign = [name for name in imported - set(sys.stdlib_module_names) - {"__future__"}
                           if not any(os.path.exists(os.path.join(folder, name + ".py"))
                                      for folder in (TOOLS, os.path.dirname(os.path.abspath(__file__))))]
                self.assertEqual([], sorted(foreign))


if __name__ == "__main__":
    unittest.main()
