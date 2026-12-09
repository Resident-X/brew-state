"""The host-tier closure check runs the host tasks in a tree of declared paths only.

Run on synthetic repositories and a stand-in task runner that reads the files it
is told to and records the tree it ran in, so what the check builds, what it
fails on and what it refuses to pass are observed without running a build.
"""

from __future__ import annotations

import ast
import os
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)


UNIT_READS = {
    "paths": [
        "CLAUDE.md",
        "Taskfile.yml",
        "firmware/tools/host_closure.py",
        "taskfiles/firmware.yml",
    ],
    "tools": [
        "python",
        "git",
    ],
}

GIT_ENVIRONMENT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Synthetic",
    "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
    "GIT_COMMITTER_NAME": "Synthetic",
    "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
}

TASKS = ["t:one", "t:two"]

#: The stand-in task runner: records the task and where it ran, lists the files in the
#: tree it was started in, fails the task it is told to, and reads each file named in
#: the list it is handed -- failing, as a test reading a missing file does, when one is absent.
TASK_RUNNER = (
    "#!/bin/sh\n"
    'echo "$1" >> "$CLOSURE_LOG/asked"\n'
    'pwd -P >> "$CLOSURE_LOG/cwd"\n'
    'find . -path ./.git -prune -o -type f -print | sort > "$CLOSURE_LOG/files"\n'
    '[ -d .git ] && echo yes > "$CLOSURE_LOG/hasgit"\n'
    'git log --format="%an|%s" > "$CLOSURE_LOG/gitlog" 2>&1\n'
    'git ls-files > "$CLOSURE_LOG/committed" 2>&1\n'
    'if [ "$1" = "$CLOSURE_FAIL" ]; then exit 3; fi\n'
    'if [ -f "$CLOSURE_READS" ]; then\n'
    '  while read -r name; do\n'
    '    [ -f "$name" ] || { echo "cannot read $name" >&2; exit 4; }\n'
    '  done < "$CLOSURE_READS"\n'
    'fi\n'
    "exit 0\n"
)


class Setting:
    """A synthetic repository, a log directory and the stand-in runner, removed after the test."""

    def __init__(self, files: dict[str, str]):
        self.directory = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.directory.name)
        self.repo = os.path.join(base, "repo")
        self.log = os.path.join(base, "log")
        os.makedirs(self.repo)
        os.makedirs(self.log)
        self.runner = os.path.join(base, "task")
        with open(self.runner, "w", encoding="utf-8") as handle:
            handle.write(TASK_RUNNER)
        os.chmod(self.runner, os.stat(self.runner).st_mode | stat.S_IEXEC)
        self.git("init", "-q")
        for path, content in files.items():
            self.write(path, content)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "synthetic")

    def git(self, *arguments: str) -> None:
        subprocess.run(
            ["git", "-C", self.repo, *arguments], capture_output=True, check=True, env=GIT_ENVIRONMENT
        )

    def write(self, path: str, content: str = "content\n") -> None:
        full = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def reads(self, *names: str) -> None:
        """The files the stand-in runner must find in the tree it runs in."""
        with open(os.path.join(self.log, "reads"), "w", encoding="utf-8") as handle:
            handle.write("".join(f"./{name}\n" for name in names))

    def logged(self, name: str) -> list[str]:
        path = os.path.join(self.log, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return handle.read().split()

    def run(
        self, paths: tuple[str, ...] | None, fail: str = "", tasks: list[str] = TASKS,
        repo: str | None = None, include_untracked: bool = False,
    ):
        arguments = [sys.executable, os.path.join(TOOLS, "host_closure.py"), "--task", self.runner]
        if include_untracked:
            arguments.append("--include-untracked")
        for name in tasks:
            arguments += ["--host", name]
        for path in paths or ():
            arguments += ["--path", path]
        arguments += ["--repo", repo or self.repo]
        environment = {
            **GIT_ENVIRONMENT,
            "CLOSURE_LOG": self.log,
            "CLOSURE_READS": os.path.join(self.log, "reads"),
            "CLOSURE_FAIL": fail,
        }
        return subprocess.run(
            arguments, cwd=self.log, capture_output=True, text=True, check=False, env=environment
        )


FILES = {
    "declared/a.txt": "a\n",
    "declared/deep/b.txt": "b\n",
    "outside/c.txt": "c\n",
    "top.txt": "top\n",
    "top.txt.orig": "orig\n",
}


class TheHostTierRunsInATreeOfTheDeclaredPathsOnly(unittest.TestCase):
    def setUp(self):
        self.setting = Setting(FILES)
        self.addCleanup(self.setting.directory.cleanup)

    def test_a_command_reading_only_declared_files_passes_and_every_task_runs_in_order(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        self.setting.reads("declared/a.txt", "declared/deep/b.txt", "top.txt")
        result = self.setting.run(("declared/", "top.txt"))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(TASKS, self.setting.logged("asked"))
        self.assertIn("HOST CLOSURE PASSED", result.stdout)
        self.assertIn("3 tracked file(s)", result.stdout)

    def test_a_command_reading_a_file_outside_the_declared_paths_fails_and_the_file_is_absent(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        self.setting.reads("declared/a.txt", "outside/c.txt")
        result = self.setting.run(("declared/",))
        self.assertNotEqual(0, result.returncode)
        self.assertIn("HOST CLOSURE FAILED: t:one failed (exit status 4)", result.stdout)
        self.assertIn("cannot read ./outside/c.txt", result.stderr)
        self.assertIn("reads something outside the paths given", result.stdout)
        # The tree held the declared files and nothing else.
        self.assertEqual(["./declared/a.txt", "./declared/deep/b.txt"], self.setting.logged("files"))
        self.assertNotIn("HOST CLOSURE PASSED", result.stdout)

    def test_the_same_command_passes_once_the_file_it_reads_is_declared(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        # What failed above failed for the declaration, not for anything else about the setting.
        self.setting.reads("declared/a.txt", "outside/c.txt")
        result = self.setting.run(("declared/", "outside/"))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_a_declared_set_selecting_no_tracked_file_fails_and_runs_nothing(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        for paths in (("nothing/",), ("nothing.txt",), ("declared",), ("top.tx",)):
            with self.subTest(paths=paths):
                result = self.setting.run(paths)
                self.assertNotEqual(0, result.returncode, result.stdout)
                self.assertIn("select no file git tracks", result.stdout)
                self.assertEqual([], self.setting.logged("asked"))
                self.assertNotIn("PASSED", result.stdout)

    def test_a_declared_entry_selecting_no_file_fails_naming_it_while_others_match(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        for stale in ("renamed/", "gone.txt", "declared/missing.txt"):
            with self.subTest(stale=stale):
                result = self.setting.run(("declared/", stale, "top.txt"))
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertIn("HOST CLOSURE FAILED: 1 declared path(s) select no file", result.stdout)
                self.assertIn(f"    {stale}\n", result.stdout)
                self.assertNotIn("    declared/\n", result.stdout)
                self.assertNotIn("    top.txt\n", result.stdout)
                self.assertEqual([], self.setting.logged("asked"))
                self.assertNotIn("PASSED", result.stdout)

    def test_every_stale_entry_is_named(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("declared/", "gone/", "also-gone.txt"))
        self.assertEqual(1, result.returncode)
        self.assertIn("2 declared path(s) select no file", result.stdout)
        self.assertIn("    gone/\n", result.stdout)
        self.assertIn("    also-gone.txt\n", result.stdout)

    def test_an_entry_matched_only_by_an_untracked_file_is_not_stale_when_those_are_included(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        self.setting.write("fresh/new.txt")
        refused = self.setting.run(("declared/", "fresh/"))
        self.assertEqual(1, refused.returncode)
        self.assertIn("    fresh/\n", refused.stdout)
        result = self.setting.run(("declared/", "fresh/"), include_untracked=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_paths_with_pattern_characters_spaces_or_odd_names_are_taken_literally(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        odd = ["star*.txt", "set[1].txt", "what?.txt", "with space.txt", "dir [x]/in side.txt", ":colon.txt", "a1.txt"]
        setting = Setting({**FILES, **{name: "x\n" for name in odd}})
        self.addCleanup(setting.directory.cleanup)
        for declared, expected in (
            ("star*.txt", ["./star*.txt"]),
            ("set[1].txt", ["./set[1].txt"]),
            ("what?.txt", ["./what?.txt"]),
            ("with space.txt", ["./with space.txt"]),
            ("dir [x]/", ["./dir [x]/in side.txt"]),
            (":colon.txt", ["./:colon.txt"]),
        ):
            with self.subTest(declared=declared):
                setting.reads(expected[0][2:])
                result = setting.run((declared,))
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                (listed,) = [line for line in open(os.path.join(setting.log, "files"), encoding="utf-8").read().splitlines()]
                self.assertEqual(expected[0], listed)
                self.assertIn("copied 1 tracked file(s)", result.stdout)
        # A pattern character is not a wildcard: "*" selects nothing here, and "set[1].txt" does not take "set1.txt".
        setting.reads()
        self.assertEqual(1, setting.run(("*.txt",)).returncode)
        setting.write("set1.txt")
        setting.git("add", "-A")
        setting.git("commit", "-q", "-m", "more")
        result = setting.run(("set[1].txt",))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("copied 1 tracked file(s)", result.stdout)

    def test_a_file_that_is_not_tracked_is_not_in_the_tree(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        self.setting.write("declared/untracked.txt")
        self.setting.reads("declared/untracked.txt")
        result = self.setting.run(("declared/",))
        self.assertNotEqual(0, result.returncode)
        self.assertNotIn("./declared/untracked.txt", self.setting.logged("files"))

    def test_the_tree_is_a_git_repository_of_its_own_holding_the_files_in_one_commit(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        before = subprocess.run(
            ["git", "-C", self.setting.repo, "log", "--format=%H"], capture_output=True, text=True,
            env=GIT_ENVIRONMENT, check=True,
        ).stdout
        result = self.setting.run(("declared/", "top.txt"))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(["yes"], self.setting.logged("hasgit"))
        # One commit, by the fixed identity, and git itself lists the files committed.
        self.assertEqual(["host-closure|host", "closure"], self.setting.logged("gitlog"))
        self.assertEqual(["declared/a.txt", "declared/deep/b.txt", "top.txt"], self.setting.logged("committed"))
        # The real repository is left as it was: no commit, no configuration written.
        after = subprocess.run(
            ["git", "-C", self.setting.repo, "log", "--format=%H"], capture_output=True, text=True,
            env=GIT_ENVIRONMENT, check=True,
        ).stdout
        self.assertEqual(before, after)
        self.assertFalse(os.path.exists(os.path.join(self.setting.repo, ".git", "host-closure")))
        config = subprocess.run(
            ["git", "-C", self.setting.repo, "config", "--local", "--list"], capture_output=True, text=True,
            env=GIT_ENVIRONMENT, check=True,
        ).stdout
        self.assertNotIn("host-closure", config)

    def test_untracked_files_are_copied_only_when_asked_for_and_ignored_ones_never(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        self.setting.write(".gitignore", "declared/ignored.txt\n")
        self.setting.git("add", ".gitignore")
        self.setting.git("commit", "-q", "-m", "ignore")
        self.setting.write("declared/new.txt")
        self.setting.write("declared/ignored.txt")
        self.setting.write("outside/new.txt")
        self.setting.reads("declared/new.txt")
        refused = self.setting.run(("declared/",))
        self.assertNotEqual(0, refused.returncode)
        result = self.setting.run(("declared/",), include_untracked=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(
            ["./declared/a.txt", "./declared/deep/b.txt", "./declared/new.txt"],
            self.setting.logged("files"),
        )
        self.assertIn("copied 3 tracked or untracked file(s)", result.stdout)
        self.assertIn("3 tracked or untracked file(s) among", result.stdout.split("HOST CLOSURE PASSED")[1])
        self.assertNotIn("tracked file(s) among", result.stdout.replace("tracked or untracked file(s)", ""))

    def test_the_number_of_files_copied_is_printed(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("declared/",))
        self.assertIn("copied 2 tracked file(s)", result.stdout)

    def test_a_path_naming_a_file_does_not_take_a_file_that_only_shares_its_prefix(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("top.txt",))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(["./top.txt"], self.setting.logged("files"))

    def test_a_failing_command_fails_the_run_and_the_tasks_after_it_do_not_run(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("declared/",), fail="t:one")
        self.assertEqual(1, result.returncode)
        self.assertEqual(["t:one"], self.setting.logged("asked"))
        self.assertIn("HOST CLOSURE FAILED: t:one failed (exit status 3)", result.stdout)
        self.assertNotIn("PASSED", result.stdout)

    def test_a_later_task_failing_fails_the_run_after_the_earlier_ones_passed(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("declared/",), fail="t:two")
        self.assertEqual(1, result.returncode)
        self.assertEqual(TASKS, self.setting.logged("asked"))
        self.assertIn("t:two failed (exit status 3)", result.stdout)

    def test_the_tasks_run_in_a_tree_of_their_own_that_is_removed_afterwards(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        result = self.setting.run(("declared/",))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        (first, second) = self.setting.logged("cwd")
        self.assertEqual(first, second)
        self.assertNotEqual(self.setting.repo, first)
        self.assertFalse(first.startswith(self.setting.repo))
        self.assertFalse(os.path.exists(first))

    def test_a_task_runner_that_cannot_start_fails_the_run(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        os.remove(self.setting.runner)
        result = self.setting.run(("declared/",))
        self.assertEqual(1, result.returncode)
        self.assertIn("could not be started", result.stdout)
        self.assertIn("HOST CLOSURE FAILED", result.stdout)

    def test_a_tracked_file_missing_from_the_working_tree_fails_naming_it(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        os.remove(os.path.join(self.setting.repo, "declared", "a.txt"))
        result = self.setting.run(("declared/",))
        self.assertEqual(1, result.returncode)
        self.assertIn("    declared/a.txt", result.stdout)
        self.assertEqual([], self.setting.logged("asked"))

    def test_a_directory_that_is_not_a_repository_fails(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        with tempfile.TemporaryDirectory() as bare:
            result = self.setting.run(("declared/",), repo=bare)
        self.assertEqual(1, result.returncode)
        self.assertEqual([], self.setting.logged("asked"))
        self.assertIn("HOST CLOSURE FAILED", result.stdout)

    def test_a_symbolic_link_is_carried_as_a_link(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        os.symlink("a.txt", os.path.join(self.setting.repo, "declared", "link.txt"))
        self.setting.git("add", "-A")
        self.setting.git("commit", "-q", "-m", "link")
        self.setting.reads("declared/link.txt")
        result = self.setting.run(("declared/",))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


#: A task file whose host tasks run a build-time check and a suite of test modules.
UNION_TASKFILE = """\
version: "3"
tasks:
  t:one:
    cmds: ["python3 tools/check_one.py"]
  t:two:
    cmds: ["python3 run.py"]
  t:other:
    cmds: ["python3 tools/check_other.py"]
"""

#: The tier's declarations: the check reads a folder, the test module a file and a
#: product, and a unit of a task that is not the host tier's reads something else.
UNION_TIER = """\
suites:
  - tests: tests
    task: t:two
discover:
  - task: t:one
    kind: check
    pattern: '^python3 tools/(.+)$'
  - task: t:other
    kind: check
    pattern: '^python3 tools/(.+)$'
products:
  made:
    paths: [made/]
units:
  - id: check:check_one.py
    files: [tools/check_one.py]
    paths: [declared/]
  - id: check:check_other.py
    files: [tools/check_other.py]
    paths: [outside/]
"""

UNION_FILES = {
    **FILES,
    "Taskfile.yml": UNION_TASKFILE,
    "verification-units.yaml": UNION_TIER,
    "tools/check_one.py": "import shared\n",
    "tools/shared.py": "",
    "tools/check_other.py": "",
    "tests/test_one.py": "import helper\nUNIT_READS = {'paths': ['top.txt'], 'products': ['made']}\n",
    "tests/helper.py": "",
    "made/m.txt": "m\n",
}

#: What the union of the host units' declared inputs holds in that repository.
UNION = [
    "./declared/a.txt", "./declared/deep/b.txt", "./made/m.txt", "./tests/helper.py", "./tests/test_one.py",
    "./tools/check_one.py", "./tools/shared.py", "./top.txt",
]


class TheTreeHoldsTheUnionOfTheHostUnitsDeclaredInputs(unittest.TestCase):
    def setting(self, files: dict[str, str] = UNION_FILES) -> Setting:
        setting = Setting(files)
        self.addCleanup(setting.directory.cleanup)
        return setting

    def test_without_paths_given_the_tree_holds_exactly_the_union_of_the_host_units_inputs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        setting = self.setting()
        setting.reads("declared/a.txt", "top.txt", "made/m.txt")
        result = setting.run(None)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(TASKS, setting.logged("asked"))
        self.assertEqual(UNION, sorted(setting.logged("files")))
        self.assertIn("HOST CLOSURE PASSED", result.stdout)
        self.assertIn("the union of the host units' declared inputs (8 file(s))", result.stdout)

    def test_a_host_unit_made_to_read_a_file_outside_the_union_through_a_process_it_starts_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        # The stand-in task runner is the process the host task starts; it reads what it is told to.
        setting = self.setting()
        for outside in ("outside/c.txt", "top.txt.orig", "tools/check_other.py"):
            with self.subTest(outside=outside):
                setting.reads("declared/a.txt", outside)
                result = setting.run(None)
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertIn("HOST CLOSURE FAILED: t:one failed (exit status 4)", result.stdout)
                self.assertIn(f"cannot read ./{outside}", result.stderr)
                self.assertIn("add the path to the declaration of the unit that reads it", result.stdout)
                self.assertNotIn("PASSED", result.stdout)

    def test_the_same_read_passes_once_the_unit_that_reads_it_declares_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        setting = self.setting({**UNION_FILES, "tests/test_one.py":
                                "UNIT_READS = {'paths': ['top.txt', 'outside/c.txt'], 'products': ['made']}\n"})
        setting.reads("declared/a.txt", "outside/c.txt")
        result = setting.run(None)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("./outside/c.txt", setting.logged("files"))

    def test_a_union_that_selects_no_tracked_file_fails_and_runs_nothing(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        files = {"Taskfile.yml": UNION_TASKFILE, "verification-units.yaml": "suites:\n  - tests: tests\n    task: t:two\n",
                 "tests/test_one.py": "UNIT_READS = {}\n"}
        setting = self.setting(files)
        # The one unit's only input is a file git does not track.
        setting.git("rm", "-q", "--cached", "tests/test_one.py")
        setting.git("commit", "-q", "-m", "untrack")
        result = setting.run(None)
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("declared inputs (1 file(s)) selects no file git tracks", result.stdout)
        self.assertIn("A set that selects nothing fails the run rather than passing it", result.stdout)
        self.assertEqual([], setting.logged("asked"))

    def test_a_host_unit_with_no_declaration_or_a_refused_one_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        for name, content, entry in (
            ("tests/test_bare.py", "import unittest\n", "UNIT_READS"),
            ("tests/test_bad.py", "UNIT_READS = {'paths': ['gone.txt']}\n", "gone.txt"),
        ):
            with self.subTest(unit=name):
                setting = self.setting({**UNION_FILES, name: content})
                result = setting.run(None)
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertIn("HOST CLOSURE FAILED: the union of the host units' declared inputs cannot be read",
                              result.stdout)
                self.assertIn(f"    {name}: {entry}:", result.stdout)
                self.assertEqual([], setting.logged("asked"))

    def test_the_runs_in_the_tree_are_not_observed(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        setting = self.setting()
        with open(os.path.join(setting.log, "env-runner"), "w", encoding="utf-8") as handle:
            handle.write(TASK_RUNNER.replace("exit 0\n", 'env > "$CLOSURE_LOG/environment"\nexit 0\n'))
        os.chmod(os.path.join(setting.log, "env-runner"), 0o755)
        setting.runner = os.path.join(setting.log, "env-runner")
        observed = os.path.join(setting.log, "observations")
        arguments = [sys.executable, os.path.join(TOOLS, "host_closure.py"), "--task", setting.runner,
                     "--host", "t:one", "--repo", setting.repo]
        environment = {**GIT_ENVIRONMENT, "CLOSURE_LOG": setting.log, "CLOSURE_READS": "", "CLOSURE_FAIL": "",
                       "UNIT_OBSERVE_DIR": observed, "UNIT_OBSERVE_INNER": "1"}
        result = subprocess.run(arguments, cwd=setting.log, capture_output=True, text=True, env=environment)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        with open(os.path.join(setting.log, "environment"), encoding="utf-8") as handle:
            seen = handle.read()
        self.assertNotIn("UNIT_OBSERVE", seen)


def project_file(*path: str) -> str:
    with open(os.path.join(os.path.dirname(os.path.dirname(TOOLS)), *path), encoding="utf-8") as handle:
        return handle.read()


class TheClosedTreesAccountsNameTheUnion(unittest.TestCase):
    def test_the_task_the_tool_and_the_project_instructions_name_the_union_not_the_round_gates_list(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C3: The complete verification's closed-tree run of the host tier builds, from the tracked files, a tree holding exactly the union of the host units' inputs. It runs the host tier's builds, build-time checks and tests in that tree, and fails when any of them fails. A union that selects no tracked file fails the run rather than passing it. This replaces the round gate's single list as the run's path set, and the closed-tree task's description, the tool's own description and error messages, and the project instructions' account of the closed tree name the union of the host units' declared inputs, not the round gate's list. Tests over synthetic trees show the run failing when a host unit is made to read, through a started process, a file outside the union, and passing when every file read lies inside it. The round does not run this check. The nightly runs it, through the complete verification's declaration. Out of scope: closed-tree runs of the emulation and board tiers, and how long the run takes.
        lines = project_file("taskfiles", "firmware.yml").splitlines()
        start = lines.index("  fw:host-closure:")
        description = next(line for line in lines[start + 1:] if line.strip().startswith("desc:"))
        commands = "\n".join(lines[start:lines.index("  fw:emulate:provision:")])
        self.assertIn("union of the host units' declared inputs", description)
        self.assertNotIn("HOST_READS", commands)
        tool = project_file("firmware", "tools", "host_closure.py")
        self.assertIn("union of the host units' declared inputs", tool.split('"""')[1])
        self.assertNotIn("HOST_READS", tool)
        instructions = project_file("CLAUDE.md")
        nightly = next(line for line in instructions.splitlines() if line.lstrip().startswith("- **Nightly.**"))
        closure = nightly[nightly.index("`fw:host-closure`"):]
        self.assertIn("union of the host units' declared inputs", closure[:300])
        self.assertNotIn("HOST_READS", nightly)


class TheClosureCheckNeedsOnlyTheStandardLibrary(unittest.TestCase):
    """The nightly runs the check and the host tier runs these tests, so a third-party
    import in either fails them on a machine that lacks it."""

    def test_the_check_and_its_tests_import_only_the_standard_library(self):
        # SOL-VERIFY-ROUND-GATE-HOST-TIER-BY-PATH.C4: The complete verification runs the host tier in a tree holding only the paths the round declares it reads
        for path in (os.path.join(TOOLS, "host_closure.py"), os.path.abspath(__file__)):
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    imported.add(node.module.split(".")[0])
            foreign = sorted(
                name for name in imported
                if name not in sys.stdlib_module_names
                and name not in ("__future__", "round_gate", "task_gate", "unit_observe", "unit_reads")
            )
            with self.subTest(path=os.path.basename(path)):
                self.assertIn("subprocess", imported)
                self.assertEqual([], foreign)


if __name__ == "__main__":
    unittest.main()
