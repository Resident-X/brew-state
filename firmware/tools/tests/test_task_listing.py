#!/usr/bin/env python3
"""The task-listing record names every task with its description and its commands on both sides of a change, so a
reader can check from the record that no task was added, lost, renamed or changed.

Each case is driven against a synthetic repository whose task file is committed, edited and committed again.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import task_listing  # noqa: E402

UNIT_READS = {
    "tools": ["python", "git"],
}

GIT = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Synthetic",
       "GIT_AUTHOR_EMAIL": "synthetic@example.invalid", "GIT_COMMITTER_NAME": "Synthetic",
       "GIT_COMMITTER_EMAIL": "synthetic@example.invalid"}

BASE = textwrap.dedent("""\
    version: "3"
    vars:
      OUT: build
    tasks:
      t:one:
        desc: Builds the first part
        cmds:
          - echo one {{.OUT}}
          - echo two
      t:two:
        desc: Checks the second part
        cmds:
          - echo check
      t:where:
        desc: Names its folder
        cmds:
          - echo {{.ROOT_DIR}}/a
    """)


class Listing(unittest.TestCase):
    def setUp(self):
        if shutil.which("task") is None:
            self.fail("the task runner is not installed")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = scratch.name
        self.git("init", "-q", "-b", "main")
        self.commit(BASE)
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *arguments: str) -> str:
        return subprocess.run(["git", "-C", self.root, *arguments], capture_output=True, text=True, check=True,
                              env=GIT).stdout

    def commit(self, taskfile: str) -> None:
        with open(os.path.join(self.root, "Taskfile.yml"), "w", encoding="utf-8") as handle:
            handle.write(taskfile)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def compared(self, taskfile: str) -> dict:
        self.commit(taskfile)
        return task_listing.compare(task_listing.snapshot("task", self._at(self.base)),
                                    task_listing.snapshot("task", self.root))

    def _at(self, commit: str) -> str:
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        task_listing._checkout(self.root, commit, folder)
        return folder

    def verdicts(self, answer: dict) -> dict:
        return {name: item["verdict"] for name, item in answer.items()}

    def test_an_unchanged_task_file_lists_every_task_with_its_description_and_commands(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch, and shows that no task was added, lost, renamed or changed.
        self.commit(BASE + "\n")
        answer = task_listing.compare(task_listing.snapshot("task", self._at(self.base)),
                                      task_listing.snapshot("task", self.root))
        self.assertEqual({"t:one": "unchanged", "t:two": "unchanged", "t:where": "unchanged"}, self.verdicts(answer))
        self.assertIn("echo <root>/a", task_listing.report(answer))
        self.assertTrue(task_listing.untouched(answer))
        text = task_listing.report(answer)
        self.assertIn("3 task(s) listed; unchanged 3, changed 0, added 0, lost 0, renamed 0.", text)
        self.assertIn("base description: Builds the first part", text)
        self.assertIn("head description: Builds the first part", text)
        self.assertIn("base command 1: echo one build", text)
        self.assertIn("head command 2: echo two", text)
        self.assertIn("head command 1: echo check", text)

    def test_an_added_lost_changed_and_renamed_task_are_each_told_apart(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch, and shows that no task was added, lost, renamed or changed.
        edited = BASE.replace("t:two:", "t:renamed:").replace("echo two", "echo three") + (
            "  t:new:\n    desc: Something new\n    cmds:\n      - echo new\n")
        answer = self.compared(edited)
        self.assertEqual({"t:one": "changed", "t:renamed": "renamed", "t:two": "renamed", "t:new": "added", "t:where": "unchanged"},
                         self.verdicts(answer))
        self.assertFalse(task_listing.untouched(answer))
        lost = self.compared(BASE.split("  t:two:")[0])
        self.assertEqual({"t:one": "unchanged", "t:two": "lost", "t:where": "lost"}, self.verdicts(lost))
        text = task_listing.report(lost)
        self.assertIn("t:two: LOST", text)
        self.assertIn("base command 1: echo check", text)
        self.assertIn("head: absent", text)

    def test_a_changed_description_or_a_changed_root_variable_is_a_change(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: Every variable an included task uses resolves to the value it had before.
        self.assertEqual("changed", self.verdicts(self.compared(BASE.replace("first part", "other part")))["t:one"])
        self.assertEqual("changed", self.verdicts(self.compared(BASE.replace("OUT: build", "OUT: other")))["t:one"])

    def test_a_changed_called_task_or_dependency_or_its_variables_is_a_change_and_is_listed(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch, and shows that no task was added, lost, renamed or changed.
        caller = BASE + (
            "  t:calls:\n    desc: Calls and depends\n    deps: [t:one]\n    cmds:\n"
            "      - task: t:two\n        vars: {X: '1'}\n")
        self.commit(caller)
        before = self.git("rev-parse", "HEAD").strip()
        def compared(taskfile: str) -> dict:
            self.commit(taskfile)
            return task_listing.compare(task_listing.snapshot("task", self._at(before)),
                                        task_listing.snapshot("task", self.root))
        self.assertEqual("unchanged", self.verdicts(compared(caller + "\n"))["t:calls"])
        changed = compared(caller.replace("- task: t:two", "- task: t:one"))
        self.assertEqual("changed", self.verdicts(changed)["t:calls"])
        self.assertIn("head calls task: t:one (vars: {\"X\": \"1\"})", task_listing.report(changed))
        self.assertIn("base calls task: t:two (vars: {\"X\": \"1\"})", task_listing.report(changed))
        moved = compared(caller.replace("deps: [t:one]", "deps: [t:two]"))
        self.assertEqual("changed", self.verdicts(moved)["t:calls"])
        self.assertIn("head depends on: t:two", task_listing.report(moved))
        self.assertEqual("changed", self.verdicts(compared(caller.replace("X: '1'", "X: '2'")))["t:calls"])

    def test_a_deferred_task_and_the_list_a_called_task_is_called_for_are_recorded(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch, and shows that no task was added, lost, renamed or changed.
        text = BASE + (
            "  t:wraps:\n    desc: Defers and loops\n    cmds:\n      - defer: {task: t:two}\n"
            "      - task: t:one\n        for: [a, b]\n")
        self.commit(text)
        before = self.git("rev-parse", "HEAD").strip()
        self.commit(text.replace("defer: {task: t:two}", "defer: {task: t:one}").replace("[a, b]", "[a, c]"))
        answer = task_listing.compare(task_listing.snapshot("task", self._at(before)),
                                      task_listing.snapshot("task", self.root))
        self.assertEqual("changed", self.verdicts(answer)["t:wraps"])
        report = task_listing.report(answer)
        self.assertIn("base defers task: t:two", report)
        self.assertIn("head defers task: t:one", report)
        self.assertIn('base calls task: t:one (for: ["a", "b"])', report)
        self.assertIn('head calls task: t:one (for: ["a", "c"])', report)

    def test_a_task_defined_in_an_included_file_is_listed_with_what_it_calls(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch, and shows that no task was added, lost, renamed or changed.
        os.makedirs(os.path.join(self.root, "sub"))
        with open(os.path.join(self.root, "sub", "inc.yml"), "w", encoding="utf-8") as handle:
            handle.write('version: "3"\ntasks:\n  init:\n    desc: Initialises\n    cmds:\n      - task: t:one\n')
        self.commit(BASE + "includes:\n  sc:\n    taskfile: sub/inc.yml\n")
        snapshot = task_listing.snapshot("task", self.root)
        self.assertEqual(["t:one"], snapshot["sc:init"]["calls"])

    def test_the_command_line_prints_the_record_and_exits_by_the_verdict(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C7: The record lists every task with its description and its commands, as the task runner reports them at the solution's base commit and on the branch.
        def run(*extra: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, os.path.join(TOOLS, "task_listing.py"), "--repo", self.root,
                                   "--base", self.base, *extra], capture_output=True, text=True, check=False)

        same = run()
        self.assertEqual(0, same.returncode, same.stderr)
        self.assertIn("base command 2: echo two", same.stdout)
        self.commit(BASE.replace("echo check", "echo checked"))
        changed = run("--head", "HEAD")
        self.assertEqual(1, changed.returncode)
        self.assertIn("t:two: CHANGED", changed.stdout)
        self.assertIn("head command 1: echo checked", changed.stdout)
        refused = run("--head", "no-such-commit")
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("CANNOT RUN", refused.stderr)


if __name__ == "__main__":
    unittest.main()
