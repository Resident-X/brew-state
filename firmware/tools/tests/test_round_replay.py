#!/usr/bin/env python3
"""The replay of merged pull requests against today's units states what the old and the new selection run and
finds any unit the new selection skips although it reads a changed file.

Each case is driven against a synthetic repository holding units declared as the project's are, an old round gate
committed at the base the replay reads it from, and merged branches as the pull requests.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import round_replay  # noqa: E402
import unit_reads_check  # noqa: E402
from round_gate_fixtures import DECLARATIONS, TASKFILE, UnitRepository  # noqa: E402

UNIT_READS = {
    "paths": [
        "firmware/tools/round_gate.py",
        "firmware/tools/task_gate.py",
    ],
    "tools": [
        "python",
        "git",
    ],
}

#: An old round gate as the replay reads one from the base: the host tier for anything under src/ or tools/, the
#: document check for anything under docs/, nothing else.
OLD_GATE = '''\
from dataclasses import dataclass, field

@dataclass
class Change:
    head: object
    base: object
    paths: list
    problem: str = ""
    lines: dict = None
    lines_problem: str = ""
    root: object = None
    unreadable: dict = field(default_factory=dict)
    untracked: list = field(default_factory=list)

class Chosen:
    def __init__(self, run):
        self.run = self.run_emulation = run

def host_scope(change):
    return Chosen(any(path.startswith(("src/", "tools/")) for path in change.paths))

def scope(change):
    return Chosen(False)

def board_scope(change, listing):
    return Chosen(False)

def frozen_scope(change):
    return Chosen(False)

def docs_scope(change, listing):
    return Chosen(any(path.startswith("docs/") for path in change.paths))
'''

#: The synthetic tasks, by the old tier that ran them.
TIERS = {"host": ("t:build", "t:check", "t:test", "t:run"), "docs": ("t:docs",)}


class Replay(unittest.TestCase):
    def setUp(self):
        self.repository = UnitRepository(files={"firmware/tools/round_gate.py": OLD_GATE,
                                                "firmware/tools/task_gate.py": "\n"})
        self.addCleanup(self.repository.cleanup)
        self.repository.git("checkout", "-q", "main")

    def pull_request(self, name: str, **files: str) -> None:
        self.repository.git("checkout", "-q", "-b", name, "main")
        for path, content in files.items():
            self.repository.write(path, content)
        self.repository.commit(name)
        self.repository.git("checkout", "-q", "main")
        self.repository.git("merge", "-q", "--no-ff", "-m", f"Merge pull request from {name}", name)

    def replay(self, reads: dict | None = None, durations: dict | None = None) -> dict:
        with mock.patch.object(round_replay, "OLD_TIERS", TIERS):
            return round_replay.replay(self.repository.root, "HEAD", 30, reads, durations)

    def test_each_pull_request_states_the_old_and_new_units_and_their_time_and_loses_nothing(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.pull_request("docs", **{"docs/template.md": "# template, edited\n"})
        self.pull_request("tool", **{"tools/tool.py": "VALUE = 2\n"})
        answer = self.replay(durations={"run": 7, "units": {"tests/test_tool.py": 2.0, "check:one": 30.0}})
        self.assertEqual((2, 0), (answer["count"], answer["lost_coverage"]))
        tool, docs = answer["pull_requests"]
        self.assertEqual(["host"], tool["old_tiers"])
        self.assertEqual(["tests/test_tool.py"], tool["new_units"])
        self.assertEqual((32.0, 2.0), (tool["old_seconds"], tool["new_seconds"]))
        self.assertEqual(["docs"], docs["old_tiers"])
        self.assertEqual(["document-check:documents"], docs["new_units"])
        self.assertIn("0 of 2 pull request(s) lose coverage.", round_replay.text(answer))

    def test_a_unit_of_a_task_no_old_tier_ran_is_replayed_and_selected_by_the_file_it_reads(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected.
        self.pull_request("widget", **{"widgets/w.widget": "edited\n"})
        without = self.replay()
        with mock.patch.object(round_replay, "NEW_TASKS", ("t:widget",)):
            with mock.patch.object(round_replay, "OLD_TIERS", TIERS):
                answer = round_replay.replay(self.repository.root, "HEAD", 30, None, None)
        self.assertEqual(without["units"] + 1, answer["units"])
        (record,) = answer["pull_requests"]
        self.assertIn("widget:widgets/w.widget", record["new_units"])
        self.assertEqual(without["pull_requests"][0]["old_units"], record["old_units"])
        reads = {"units": {"widget:widgets/w.widget": {"reads": ["widgets/other.widget"], "source": "observed"}}}
        with mock.patch.object(round_replay, "NEW_TASKS", ("t:widget",)):
            with mock.patch.object(round_replay, "OLD_TIERS", TIERS):
                moved = round_replay.replay(self.repository.root, "HEAD", 30, reads, None)
        self.assertEqual(0, moved["lost_coverage"])

    def test_the_default_replay_covers_the_printed_cases_test_units(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: For every pull request: - Every unit whose reads include a changed file is selected.
        self.assertEqual(("hw:case:test",), round_replay.NEW_TASKS)

    def test_a_unit_the_new_selection_skips_although_its_reads_hold_a_changed_file_is_found(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.pull_request("tool", **{"tools/tool.py": "VALUE = 2\n"})
        reads = {"units": {"check:one": {"reads": ["tools/tool.py"], "source": "observed"}}}
        answer = self.replay(reads=reads)
        (record,) = answer["pull_requests"]
        self.assertEqual(["check:one"], record["skipped_but_reads_a_changed_file"])
        self.assertEqual(["check:one"], record["reads_a_changed_file_but_not_selected"])
        self.assertEqual(1, answer["lost_coverage"])
        self.assertIn("LOST COVERAGE", round_replay.text(answer))

    def test_a_deleted_file_is_matched_by_its_path_against_the_declared_folders(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.repository.write("src/gone.c", "int gone;\n")
        self.repository.commit("a file to delete")
        self.repository.git("checkout", "-q", "-b", "delete", "main")
        self.repository.git("rm", "-q", "src/gone.c")
        self.repository.commit("delete")
        self.repository.git("checkout", "-q", "main")
        self.repository.git("merge", "-q", "--no-ff", "-m", "Merge pull request from delete", "delete")
        (record,) = self.replay()["pull_requests"]
        self.assertEqual(["src/gone.c"], record["changed"])
        self.assertIn("build:alpha", record["new_units"])
        self.assertIn("suite:alpha", record["new_units"])

    def test_the_reads_a_verification_observed_are_attributed_to_each_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        folder = os.path.join(self.repository.side.name, "observations")
        os.makedirs(os.path.join(folder, "units"))
        with open(os.path.join(folder, "units", "one.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"kind": "unit", "unit": os.path.join(self.repository.root, "tests", "test_tool.py")}) + "\n")
            handle.write(json.dumps({"open": os.path.join(self.repository.root, "docs", "checked.md")}) + "\n")
            handle.write(json.dumps({"open": "/somewhere/else"}) + "\n")
        done = subprocess.run([sys.executable, os.path.join(TOOLS, "round_replay.py"), "--root", self.repository.root,
                               "reads", "--observations", folder], capture_output=True, text=True, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        units = json.loads(done.stdout)["units"]
        self.assertEqual({"reads": ["docs/checked.md"], "listed": [], "source": "observed"}, units["tests/test_tool.py"])
        # A design is checked inside KiCad, where its reads are not observed: they are its declared inputs.
        design = units["design:boards/a/a.kicad_pro"]
        self.assertEqual("declared, confirmed only", design["source"])
        self.assertIn("boards/a/a.kicad_pro", design["reads"])


class ObservedReads(unittest.TestCase):
    """What the nightly establishes as each unit's reads is read from the observation logs as the read check's judge
    reads them: one interpretation of the events, filed under the unit each belongs to."""

    def build(self, files: dict | None = None) -> UnitRepository:
        repository = UnitRepository(files=dict({"firmware/tools/round_gate.py": OLD_GATE,
                                                "firmware/tools/task_gate.py": "\n"}, **(files or {})))
        self.addCleanup(repository.cleanup)
        repository.git("checkout", "-q", "main")
        self.repository = repository
        self.folder = os.path.join(repository.side.name, "observations")
        os.makedirs(os.path.join(self.folder, "units"))
        os.makedirs(os.path.join(self.folder, "scripts"))
        return repository

    def at(self, path: str) -> str:
        return os.path.join(self.repository.root, path)

    def unit_log(self, unit: str, events: list) -> None:
        name = unit.replace("/", "_")
        with open(os.path.join(self.folder, "units", f"{name}.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"kind": "unit", "unit": self.at(unit)}) + "\n")
            handle.writelines(json.dumps(event) + "\n" for event in events)

    def script_log(self, name: str, argv: list, events: list) -> None:
        with open(os.path.join(self.folder, "scripts", f"{name}.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"kind": "script", "argv": argv, "cwd": self.repository.root}) + "\n")
            handle.writelines(json.dumps(event) + "\n" for event in events)

    def reads(self) -> dict:
        return round_replay.observed_reads(self.repository.root, self.folder)["units"]

    def merge(self, name: str, **files: str) -> None:
        self.repository.git("checkout", "-q", "-b", name, "main")
        for path, content in files.items():
            self.repository.write(path.replace("__", "/"), content)
        self.repository.commit(name)
        self.repository.git("checkout", "-q", "main")
        self.repository.git("merge", "-q", "--no-ff", "-m", f"Merge pull request from {name}", name)

    def replay(self, reads: dict) -> dict:
        with mock.patch.object(round_replay, "OLD_TIERS", dict(TIERS, board=("t:design",))):
            return round_replay.replay(self.repository.root, "HEAD", 30, {"units": reads}, None)

    def test_observations_merged_from_several_jobs_give_each_unit_the_reads_its_own_job_observed(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        self.unit_log("tests/test_tool.py", [{"open": self.at("docs/checked.md")}])
        second = os.path.join(self.repository.side.name, "second")
        os.makedirs(os.path.join(second, "units"))
        with open(os.path.join(second, "units", "twin.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"kind": "unit", "unit": self.at("twin/test_twin.py")}) + "\n")
            handle.write(json.dumps({"open": self.at("src/one.c")}) + "\n")
        done = subprocess.run([sys.executable, os.path.join(TOOLS, "round_replay.py"), "--root", self.repository.root,
                               "reads", "--observations", self.folder, "--observations", second],
                              capture_output=True, text=True, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        units = json.loads(done.stdout)["units"]
        self.assertEqual(("observed", ["docs/checked.md"]), (units["tests/test_tool.py"]["source"], units["tests/test_tool.py"]["reads"]))
        self.assertEqual(("observed", ["src/one.c"]), (units["twin/test_twin.py"]["source"], units["twin/test_twin.py"]["reads"]))

    def test_a_unit_with_no_observation_is_held_to_its_declared_inputs_and_labelled_not_observed(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        self.unit_log("tests/test_tool.py", [{"open": self.at("tools/tool.py")}])
        units = self.reads()
        silent = units["records/test_record.py"]
        self.assertEqual(round_replay.NOT_OBSERVED, silent["source"])
        self.assertEqual(["docs/checked.md", "records/test_record.py"], silent["reads"])
        # A unit whose log holds no read at all is not observed either.
        self.unit_log("twin/test_twin.py", [])
        self.assertEqual(round_replay.NOT_OBSERVED, self.reads()["twin/test_twin.py"]["source"])
        # The replay holds it to its declared inputs: a pull request changing one selects it and loses nothing, and
        # a record that says it observed nothing of it does not make it read nothing.
        self.merge("docs", **{"docs__checked.md": "# checked, edited\n"})
        record = {"units": units}
        with mock.patch.object(round_replay, "OLD_TIERS", dict(TIERS, board=("t:design",))):
            answer = round_replay.replay(self.repository.root, "HEAD", 30, record, None)
        (pull,) = answer["pull_requests"]
        self.assertIn("records/test_record.py", pull["new_units"])
        self.assertEqual(0, answer["lost_coverage"])
        self.assertIn("records/test_record.py", answer["not_observed"])
        self.assertNotIn("tests/test_tool.py", answer["not_observed"])
        self.assertIn("have no observation in the record", round_replay.text(answer))
        empty = {"units": {"records/test_record.py": {"reads": [], "listed": [], "source": round_replay.NOT_OBSERVED}}}
        with mock.patch.object(round_replay, "OLD_TIERS", dict(TIERS, board=("t:design",))):
            held = round_replay.replay(self.repository.root, "HEAD", 30, empty, None)
        self.assertIn("records/test_record.py", held["pull_requests"][0]["new_units"])

    def test_a_unit_that_opens_an_undeclared_file_a_pull_request_changed_is_reported_not_selected(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        self.unit_log("tests/test_tool.py", [{"open": self.at("docs/unread.md")}])
        reads = self.reads()
        self.assertEqual(["docs/unread.md"], reads["tests/test_tool.py"]["reads"])
        self.merge("unread", **{"docs__unread.md": "# changed\n"})
        (record,) = self.replay(reads)["pull_requests"]
        self.assertEqual(["tests/test_tool.py"], record["reads_a_changed_file_but_not_selected"])
        self.assertNotIn("tests/test_tool.py", record["new_units"])

    def test_a_design_is_not_given_the_reads_of_another_design(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        self.script_log("designs", ["python3", "log.py", "design"], [{"open": self.at("boards/b/plan.md")},
                                                                      {"open": self.at("boards/a/plan.md")}])
        reads = self.reads()
        first, second = reads["design:boards/a/a.kicad_pro"], reads["design:boards/b/b.kicad_pro"]
        self.assertEqual("declared, confirmed only", first["source"])
        self.assertIn("boards/a/plan.md", first["reads"])
        self.assertNotIn("boards/b/plan.md", first["reads"])
        self.assertNotIn("boards/a/plan.md", second["reads"])
        self.merge("other-design", **{"boards__b__plan.md": "# plan, edited\n"})
        (record,) = self.replay(reads)["pull_requests"]
        self.assertIn("design:boards/b/b.kicad_pro", record["new_units"])
        self.assertNotIn("design:boards/a/a.kicad_pro", record["new_units"])
        self.assertEqual([], record["reads_a_changed_file_but_not_selected"])

    def test_a_suite_is_not_given_the_reads_of_another_suite(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        declarations = DECLARATIONS.replace("units:\n", "units:\n  - {id: suite:beta, paths: [suites/beta/]}\n")
        self.build({"verification-units.yaml": declarations, "suites/beta/test_beta.c": "int beta;\n"})
        self.script_log("suites", ["python3", "log.py", "suite"], [{"open": self.at("suites/beta/test_beta.c")},
                                                                    {"open": self.at("docs/unread.md")}])
        reads = self.reads()
        self.assertEqual("declared, not observed", reads["suite:alpha"]["source"])
        self.assertNotIn("suites/beta/test_beta.c", reads["suite:alpha"]["reads"])
        self.assertNotIn("docs/unread.md", reads["suite:alpha"]["reads"])
        self.assertIn("suites/beta/test_beta.c", reads["suite:beta"]["reads"])

    def suite_build(self, own: bool = True) -> dict:
        declarations = DECLARATIONS.replace("units:\n", "units:\n  - {id: suite:beta, paths: [suites/beta/]}\n")
        self.build({"verification-units.yaml": declarations, "suites/beta/test_beta.c": "int beta;\n",
                    "firmware/platformio.ini": "[env:native_test]\ntest_filter = alpha, beta\n"})
        if own:
            folder = os.path.join(self.repository.root, "firmware", ".pio", "build", "native_test")
            for name, dependencies in (("src/one.d", ["src/one.c"]), ("test/alpha/alpha.d", ["suites/alpha/test_alpha.c", "src/one.c"]),
                                       ("test/beta/beta.d", ["suites/beta/test_beta.c", "src/one.c"])):
                os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
                with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                    handle.write("o.o: " + " ".join(self.at(path) for path in dependencies) + "\n")
        return self.reads()

    def test_a_suites_reads_are_its_environments_shared_sources_and_its_own_test_folder_only(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        reads = self.suite_build()
        self.assertEqual("dependency output", reads["suite:alpha"]["source"])
        self.assertEqual(["src/one.c", "suites/alpha/test_alpha.c"], reads["suite:alpha"]["reads"])
        self.assertEqual(["src/one.c", "suites/beta/test_beta.c"], reads["suite:beta"]["reads"])

    def test_a_suite_with_no_dependency_output_is_held_to_its_declared_inputs_and_marked_so(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        reads = self.suite_build(own=False)
        self.assertEqual("declared, not observed", reads["suite:alpha"]["source"])
        self.assertIn("suites/alpha/test_alpha.c", reads["suite:alpha"]["reads"])

    def test_a_build_with_no_dependency_output_is_held_to_its_declared_inputs_and_never_to_no_reads(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        declarations = DECLARATIONS.replace("{task: t:build, kind: build, pattern: 'log.py build (\\S+)$'}",
                                            "{task: t:build, kind: build, pattern: 'log.py build (\\S+)$', "
                                            "dependencies: 'out/{name}/'}")
        self.assertNotEqual(declarations, DECLARATIONS)
        self.build({"verification-units.yaml": declarations})
        reads = self.reads()
        self.assertEqual("declared, not observed", reads["build:alpha"]["source"])
        self.assertIn("src/one.c", reads["build:alpha"]["reads"])
        self.repository.write("out/alpha/one.d", "out/alpha/one.o: %s\n" % self.at("src/one.c"))
        reads = self.reads()
        self.assertEqual(("dependency output", ["src/one.c"]),
                         (reads["build:alpha"]["source"], reads["build:alpha"]["reads"]))

    def test_an_emulation_unit_nothing_observed_is_not_observed_and_one_that_was_stays_confirmed_only(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        with mock.patch.object(round_replay, "TOOL_TASKS", ("t:emulate",)):
            silent = self.reads()["emu/test_emu.py"]
            self.unit_log("emu/test_emu.py", [{"open": self.at("docs/checked.md")}])
            seen = self.reads()["emu/test_emu.py"]
        self.assertEqual(round_replay.NOT_OBSERVED, silent["source"])
        self.assertEqual("declared, confirmed only", seen["source"])

    def test_the_reads_records_of_several_jobs_merge_each_unit_taking_the_job_that_observed_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build()
        gates = {"units": {"build:alpha": {"reads": ["src/a.c"], "listed": [], "source": "dependency output"},
                           "case:one": {"reads": ["declared.md"], "listed": [], "source": round_replay.NOT_OBSERVED}}}
        case = {"units": {"build:alpha": {"reads": ["declared.md"], "listed": [], "source": round_replay.NOT_OBSERVED},
                          "case:one": {"reads": ["seen.md"], "listed": ["docs"], "source": "observed"},
                          "case:two": {"reads": ["two.md"], "listed": [], "source": round_replay.NOT_OBSERVED}}}
        paths = []
        for number, record in enumerate((gates, case)):
            paths.append(os.path.join(self.repository.side.name, f"record-{number}.json"))
            with open(paths[-1], "w", encoding="utf-8") as handle:
                json.dump(record, handle)
        done = subprocess.run([sys.executable, os.path.join(TOOLS, "round_replay.py"), "--root", self.repository.root,
                               "reads", "--merge", *paths], capture_output=True, text=True, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        units = json.loads(done.stdout)["units"]
        self.assertEqual({"reads": ["src/a.c"], "listed": [], "source": "dependency output"}, units["build:alpha"])
        self.assertEqual({"reads": ["seen.md"], "listed": ["docs"], "source": "observed"}, units["case:one"])
        self.assertEqual(round_replay.NOT_OBSERVED, units["case:two"]["source"])
        # Records to merge and folders to read are two things, and giving neither or both is refused.
        neither = subprocess.run([sys.executable, os.path.join(TOOLS, "round_replay.py"), "--root",
                                  self.repository.root, "reads"], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, neither.returncode)

    def test_a_listing_makes_a_unit_read_the_folders_direct_entries_and_not_every_file_below(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        self.build({"docs/deep/inner.md": "# inner\n"})
        self.unit_log("tests/test_tool.py", [{"list": self.at("docs")}])
        reads = self.reads()
        record = reads["tests/test_tool.py"]
        self.assertEqual([], record["reads"])
        self.assertEqual(["docs"], record["listed"])
        self.merge("deep", **{"docs__deep__inner.md": "# inner, edited\n"})
        self.merge("direct", **{"docs__unread.md": "# changed\n"})
        self.merge("added", **{"docs__added.md": "# a new direct entry\n"})
        added, direct, deep = self.replay(reads)["pull_requests"]
        self.assertEqual([], deep["reads_a_changed_file_but_not_selected"])
        self.assertEqual(["tests/test_tool.py"], direct["reads_a_changed_file_but_not_selected"])
        self.assertEqual(["tests/test_tool.py"], added["reads_a_changed_file_but_not_selected"])

    def test_a_launchers_reads_are_filed_under_the_launcher_and_not_under_a_member_unit(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C6: A run of the nightly workflow, started by hand against this solution's branch, provides each current unit's reads as the nightly established them. For a Python unit these are its observed reads. For a build, a firmware unit-test suite and a host run they are the compiler's dependency output. For reads inside a tool that a board or emulation unit starts, they are the unit's declared inputs, and the record marks that the check for those units can only confirm the declaration. For each of the thirty pull requests merged most recently before the branch, the record replays the pull request's changed files against today's units and declarations, with the pass store disregarded. A changed file that no longer exists is matched by its path. For every pull request: - Every unit the old tier selection ran but the new selection skips has reads that include none of the changed files. - Every unit whose reads include a changed file is selected. The record also reports, for each pull request, the units and time the old selection ran and the units and time the new selection runs, using the per-unit durations file of the last nightly that ran in full, the same record the closing lines' time saved reads. Two live rounds are measured on the reference machine, each after a full round has recorded passes: - A round on a branch changing only a document that no unit reads runs no unit. - A round changing only a document that document checks read completes in at most two minutes, with the machine otherwise idle. Out of scope: rounds on a clean clone with no recorded pass.
        taskfile = TASKFILE.replace("python3 log.py module {{.CLI_ARGS}}", "python3 launcher.py {{.CLI_ARGS}}")
        declarations = DECLARATIONS.replace("command: log.py module", "command: launcher.py")
        self.build({"Taskfile.yml": taskfile, "verification-units.yaml": declarations, "launcher.py": "LAUNCH = 1\n"})
        self.script_log("launcher", ["python3", "launcher.py"],
                        [{"open": self.at("launcher.py")}, {"open": self.at("docs/unread.md")}])
        catalogue = unit_reads_check.unit_reads.discover(self.repository.root)
        filed = unit_reads_check.collect_events(self.repository.root, self.folder, catalogue, {}).events
        self.assertEqual([unit_reads_check.launcher_name("t:test")], list(filed))
        reads = self.reads()
        for unit in ("suite:alpha", "tests/test_tool.py", "tests/test_fixture.py"):
            self.assertNotIn("docs/unread.md", reads[unit]["reads"], unit)


if __name__ == "__main__":
    unittest.main()
