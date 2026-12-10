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
from round_gate_fixtures import UnitRepository  # noqa: E402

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
        self.assertEqual({"reads": ["docs/checked.md"], "source": "observed"}, units["tests/test_tool.py"])
        # A design is checked inside KiCad, where its reads are not observed: they are its declared inputs.
        design = units["design:boards/a/a.kicad_pro"]
        self.assertEqual("declared, confirmed only", design["source"])
        self.assertIn("boards/a/a.kicad_pro", design["reads"])


if __name__ == "__main__":
    unittest.main()
