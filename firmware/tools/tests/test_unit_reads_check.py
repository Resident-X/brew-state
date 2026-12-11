"""The nightly judgement of the units' declarations, on synthetic units really run observed.

Each test writes a synthetic repository whose test modules do one thing each
(open a file, list a folder, start a process), runs them through the shared test
runner with an observation folder named, as the complete verification runs
them, and judges what was seen with unit_reads_check, in text and in JSON.
"""

from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import unit_observe  # noqa: E402
import unit_reads_check  # noqa: E402
import workflow_declarations  # noqa: E402

UNIT_READS = {
    "paths": [".github/workflows/nightly-verify.yml", "Taskfile.yml", "taskfiles/firmware.yml", "firmware/tools/run_tool_tests.py",
              "firmware/tools/unit_reads_check.py", "firmware/tools/unit_observe_hook/sitecustomize.py"],
    "tools": ["python", "git"],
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

TASKFILE = textwrap.dedent("""\
    version: "3"
    tasks:
      t:test:
        cmds: [python3 run.py]
      t:build:
        cmds: ["pio run -e alpha"]
      t:check:
        dir: "{{.ROOT_DIR}}"
        cmds:
          - python3 tools/check_one.py data/one.txt
      t:verify:
        dir: "{{.ROOT_DIR}}"
        cmds:
          - python3 tools/board.py --root .
      t:cases:
        cmds: [python3 run_cases.py]
      t:hostrun:
        dir: "{{.ROOT_DIR}}"
        cmds:
          - python3 tools/run_host.py --params params
      t:suites:
        dir: "{{.ROOT_DIR}}"
        cmds:
          - python3 tools/run_suites.py --params params
    """)

TIER = textwrap.dedent("""\
    suites:
      - tests: suite
        task: t:test
    """)

#: The head every synthetic unit starts with: where the repository is, and one test to run.
HEAD = textwrap.dedent("""\
    import os, subprocess, tempfile, unittest
    REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    """)


def unit(declaration: str, body: str) -> str:
    return HEAD + f"UNIT_READS = {declaration}\n" + textwrap.dedent(f"""\
        class Does(unittest.TestCase):
            def test_it(self):
        """) + textwrap.indent(textwrap.dedent(body), "        ") + "\n"


class Setting:
    def __init__(self, files: dict[str, str]):
        self.directory = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.directory.name)
        self.root = os.path.join(base, "repo")
        self.observations = os.path.join(base, "observations")
        os.makedirs(self.observations)
        for path, content in {"Taskfile.yml": TASKFILE, "verification-units.yaml": TIER, **files}.items():
            self.write(path, content)
        for arguments in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "synthetic")):
            subprocess.run(["git", "-C", self.root, *arguments], capture_output=True, check=True, env=GIT_ENVIRONMENT)

    def write(self, path: str, content: str) -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def ran(self, *gates: str) -> None:
        with open(os.path.join(self.observations, unit_reads_check.GATES_FILE), "a", encoding="utf-8") as handle:
            for gate in gates:
                handle.write(json.dumps({"gate": gate, "status": 0}) + "\n")

    def left_out(self, *gates: str) -> None:
        """What the complete verification records of a gate it was asked to leave out."""
        with open(os.path.join(self.observations, unit_reads_check.GATES_FILE), "a", encoding="utf-8") as handle:
            for gate in gates:
                handle.write(json.dumps({"gate": gate, "left_out": True}) + "\n")

    def run_suite(self, *extra: str) -> subprocess.CompletedProcess:
        """The suite run as the complete verification runs it: through the runner, observed."""
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, self.observations)
        done = subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", os.path.join(self.root, "suite"),
             *extra],
            capture_output=True, text=True, check=False, env=environment)
        self.ran("t:test")
        return done

    def judge(self, *extra: str) -> tuple[subprocess.CompletedProcess, subprocess.CompletedProcess]:
        command = [sys.executable, os.path.join(TOOLS, "unit_reads_check.py"), "--root", self.root,
                   "--observations", self.observations, *extra]
        as_text = subprocess.run(command, capture_output=True, text=True, check=False)
        as_json = subprocess.run(command + ["--format", "json"], capture_output=True, text=True, check=False)
        return as_text, as_json


def findings(as_json: subprocess.CompletedProcess) -> list[tuple[str, str, str]]:
    return [(item["unit"], item["what"], item["path"]) for item in json.loads(as_json.stdout)["failures"]]


class AReadOutsideAUnitsInputsFailsNamingTheUnitAndTheFile(unittest.TestCase):
    def judged(self, files: dict[str, str]):
        setting = Setting({"declared/a.txt": "a", "declared/deep/b.txt": "b", "secret/s.txt": "s",
                           "secret/t.txt": "t", **files})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        return setting.judge()

    def test_a_unit_that_opens_an_undeclared_file_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_opens.py": unit(
            "{'paths': ['declared/']}",
            "open(os.path.join(REPO, 'declared', 'a.txt')).read()\nopen(os.path.join(REPO, 'secret', 's.txt')).read()")})
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_opens.py", "file", "secret/s.txt")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_opens.py | secret/s.txt | opened", as_text.stdout)

    def test_a_unit_that_lists_an_undeclared_folder_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_lists.py": unit(
            "{'paths': ['declared/', 'secret/s.txt']}",
            "os.listdir(os.path.join(REPO, 'declared'))\nsorted(os.listdir(os.path.join(REPO, 'secret')))")})
        self.assertEqual(1, as_text.returncode)
        # declared/ is a folder taken whole; secret/ holds a file the unit does not declare.
        self.assertEqual([("suite/test_lists.py", "folder", "secret/")], findings(as_json))
        self.assertIn("LISTED OUTSIDE ITS INPUTS | suite/test_lists.py | secret/ | listed", as_text.stdout)

    def test_a_unit_that_starts_a_process_on_an_undeclared_path_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_starts.py": unit(
            "{'paths': ['declared/']}",
            "subprocess.run(['cat', 'declared/a.txt', 'secret/t.txt'], cwd=REPO, capture_output=True)\n"
            "subprocess.run(['git', '-C', REPO, 'show', 'HEAD:secret/s.txt'], capture_output=True)")})
        self.assertEqual(1, as_text.returncode)
        self.assertEqual(
            sorted([("suite/test_starts.py", "file", "secret/t.txt"), ("suite/test_starts.py", "file", "secret/s.txt")]),
            sorted(findings(as_json)))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_starts.py | secret/t.txt | passed to cat", as_text.stdout)

    def test_a_unit_running_a_shell_string_through_os_system_is_judged_word_by_word(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_system.py": unit(
            "{'paths': ['declared/'], 'tools': ['python']}",
            "os.system('true;cat ' + os.path.join(REPO, 'secret', 's.txt') + ';')")})
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_system.py", "file", "secret/s.txt")], findings(as_json))

    def test_only_git_reads_a_path_out_of_an_argument_holding_a_colon(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_names.py": unit(
            "{'paths': ['declared/'], 'tools': ['python']}",
            "subprocess.run(['echo', 't:secret', 't:secret/s.txt'], cwd=REPO, capture_output=True)\n"
            "open(os.path.join(REPO, 'declared', 'a.txt')).read()")})
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_unit_that_reads_only_its_declared_inputs_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({
            "suite/test_clean.py": unit(
                "{'paths': ['declared/', 'secret/s.txt'], 'tools': ['python']}",
                "import helper\nopen(os.path.join(REPO, 'declared', 'deep', 'b.txt')).read()\n"
                "for folder, _, names in os.walk(os.path.join(REPO, 'declared')): pass\n"
                "subprocess.run(['cat', os.path.join(REPO, 'secret', 's.txt')], capture_output=True)"),
            "suite/helper.py": "VALUE = 1\n",
        })
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))
        self.assertIn("UNIT READS PASSED", as_text.stdout)

    def test_a_unit_reading_only_the_interpreter_and_its_own_temporary_files_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged({"suite/test_scratch.py": unit(
            "{}",
            "import json, email.parser\n"
            "with tempfile.TemporaryDirectory() as scratch:\n"
            "    path = os.path.join(scratch, 'f.txt')\n"
            "    open(path, 'w').write('x')\n"
            "    open(path).read()\n"
            "    os.listdir(scratch)\n"
            "    subprocess.run(['cat', path], capture_output=True)")})
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))


class TheMetadataFindersListingOfTheImportPathIsNoReadOfTheUnit(unittest.TestCase):
    def test_a_unit_asking_which_distributions_are_installed_lists_no_folder_of_the_repository(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/beside.txt": "a file of the unit's folder that it does not declare",
                           "suite/test_installed.py": unit("{'tools': ['python']}", "import importlib.metadata\n"
                                                           "list(importlib.metadata.distributions())")})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        as_text, as_json = setting.judge()
        self.assertEqual([], findings(as_json), as_text.stdout)


class TheObservationHooksOwnFilesAreNoUnitsInput(unittest.TestCase):
    def test_opening_or_passing_a_hook_file_fails_no_unit_while_any_other_undeclared_file_does(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        hook = os.path.relpath(unit_observe.HOOK_DIR, REPOSITORY).replace(os.sep, "/") + "/sitecustomize.py"
        beside = "firmware/tools/unit_observe.py"
        coverage = unit_reads_check.Coverage((), (), {hook, beside})
        for kind in ("open", "spawn"):
            for path, expected in ((hook, []), (beside, [beside])):
                full = os.path.join(REPOSITORY, path)
                event = {"open": full} if kind == "open" else {"spawn": [REPOSITORY, "python3", full]}
                found = unit_reads_check.judge_events("a-unit", [event], coverage, REPOSITORY)
                self.assertEqual(expected, [failure["path"] for failure in found], (kind, path))


class ABuildIsJudgedAgainstTheCompilersDependencyOutput(unittest.TestCase):
    TIER_BUILD = TIER + textwrap.dedent("""\
        discover:
          - task: t:build
            kind: build
            pattern: 'run -e (\\S+)$'
            dependencies: project/.pio/build/{name}/
        units:
          - id: build:alpha
            paths: [project/src/, project/include/declared.h]
            tools: [cc]
        """)

    def setting(self, dependencies: str) -> Setting:
        setting = Setting({
            "verification-units.yaml": self.TIER_BUILD,
            "suite/test_alpha.py": unit("{}", "pass"),
            "project/src/main.c": "", "project/include/declared.h": "", "project/include/other.h": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.write("project/.pio/build/alpha/src/main.d", dependencies)
        setting.run_suite()
        setting.ran("t:build")
        return setting

    def test_a_build_whose_dependency_output_names_an_undeclared_header_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting(".pio/build/alpha/src/main.o: src/main.c include/declared.h \\\n"
                               "  include/other.h /usr/include/stdio.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("build:alpha", "file", "project/include/other.h")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | build:alpha | project/include/other.h | a dependency in the "
                      "compiler's output", as_text.stdout)

    def test_a_build_depending_only_on_its_inputs_and_the_system_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting(".pio/build/alpha/src/main.o: src/main.c include/declared.h /usr/include/stdio.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_build_that_ran_and_left_no_dependency_output_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting("")
        os.remove(os.path.join(setting.root, "project/.pio/build/alpha/src/main.d"))
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("build:alpha", "nothing observed", "project/.pio/build/alpha/")], findings(as_json))


class AProductBuildIsJudgedAgainstTheCompilersDependencyOutputToo(unittest.TestCase):
    TIER_PRODUCT = TIER + textwrap.dedent("""\
        products:
          thing:
            dependencies: project/.pio/build/thing/
            paths: [project/src/, project/include/declared.h]
        """)

    def setting(self, dependencies: str | None) -> Setting:
        setting = Setting({
            "verification-units.yaml": self.TIER_PRODUCT,
            "suite/test_consumer.py": unit("{'products': ['thing']}", "pass"),
            "project/src/main.c": "", "project/include/declared.h": "", "project/include/other.h": "",
        })
        self.addCleanup(setting.directory.cleanup)
        if dependencies is not None:
            setting.write("project/.pio/build/thing/src/main.d", dependencies)
        setting.run_suite()
        return setting

    def test_a_product_build_whose_dependency_output_names_an_undeclared_header_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting(".pio/build/thing/src/main.o: src/main.c include/declared.h include/other.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("product thing", "file", "project/include/other.h")], findings(as_json))

    def test_a_product_build_depending_only_on_its_inputs_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting(".pio/build/thing/src/main.o: src/main.c include/declared.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_product_a_ran_task_consumes_that_left_no_dependency_output_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        for dependencies in (None, ""):
            with self.subTest(folder_exists=dependencies is not None):
                setting = self.setting(dependencies)
                as_text, as_json = setting.judge()
                self.assertEqual(1, as_text.returncode)
                self.assertEqual([("product thing", "nothing observed", "project/.pio/build/thing/")],
                                 findings(as_json))


class AnUndeclaredFolderIsNotCoveredByAGlobBelowIt(unittest.TestCase):
    def test_listing_a_folder_above_a_globs_own_directory_is_outside_the_unit_and_listing_that_directory_is_not(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        tracked = {"docs/a.md", "docs/b.md", "docs/deep/c.md", "top.txt", "firmware/tools/x.py", "firmware/y.py"}
        coverage = unit_reads_check.Coverage(["docs/a.md", "docs/b.md"], ["docs/*.md"], tracked)
        self.assertTrue(coverage.folder("docs"))
        self.assertFalse(coverage.folder(""))
        self.assertFalse(coverage.folder("docs/deep"))
        coverage = unit_reads_check.Coverage(["firmware/tools/x.py"], ["firmware/tools/*.py"], tracked)
        self.assertTrue(coverage.folder("firmware/tools"))
        self.assertFalse(coverage.folder(""))
        self.assertFalse(coverage.folder("firmware"))
        deep = unit_reads_check.Coverage(["firmware/tools/x.py", "firmware/y.py"], ["firmware/**/*.py"], tracked)
        self.assertTrue(deep.folder("firmware"))
        self.assertTrue(deep.folder("firmware/tools"))
        self.assertFalse(deep.folder(""))
        wild = unit_reads_check.Coverage(["docs/a.md"], ["*/a.md"], tracked)
        self.assertTrue(wild.folder("docs"))
        self.assertFalse(wild.folder(""))


class AShellCommandStringIsReadWordByWord(unittest.TestCase):
    def judged(self, string: str, argv0: str = "/bin/sh", flag: str = "-c") -> list[str]:
        root = "/repo"
        tracked = {"secret.txt", "declared.txt", "out.txt", "in.txt"}
        coverage = unit_reads_check.Coverage(["declared.txt"], [], tracked)
        event = {"spawn": [root, argv0, flag, string]}
        return sorted(failure["path"] for failure in unit_reads_check.judge_events("a-unit", [event], coverage, root))

    def test_a_path_in_the_command_string_of_a_shell_is_judged_like_a_whole_argument(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        self.assertEqual(["secret.txt"], self.judged("cat secret.txt"))
        self.assertEqual(["secret.txt"], self.judged("cat secret.txt", "/usr/bin/bash"))
        self.assertEqual(["secret.txt"], self.judged("cat secret.txt", flag="-ec"))
        self.assertEqual(["secret.txt"], self.judged("cat 'secret.txt' | wc -l"))
        self.assertEqual(["secret.txt"], self.judged("sh -c 'cat secret.txt'"))
        self.assertEqual(["secret.txt"], self.judged("FOO=secret.txt cat declared.txt"))

    def test_a_redirection_in_the_command_string_names_the_file_it_reads_or_writes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        self.assertEqual(["out.txt"], self.judged("cat declared.txt > out.txt"))
        self.assertEqual(["out.txt"], self.judged("cat declared.txt >out.txt"))
        self.assertEqual(["in.txt"], self.judged("sort < in.txt"))
        self.assertEqual(["out.txt"], self.judged("cat declared.txt 2>&1 >> out.txt"))

    def test_a_shell_started_through_env_and_a_command_substitution_in_the_string_are_judged_too(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        for events in ({"spawn": ["/repo", "/usr/bin/env", "FOO=1", "-i", "sh", "-c", "cat secret.txt"]},
                       {"spawn": ["/repo", "env", "bash", "-c", "echo \"$(cat secret.txt)\""]},
                       {"spawn": ["/repo", "sh", "-c", "echo `cat secret.txt`"]},
                       {"spawn": ["/repo", "sh", "-c", "echo $(echo $(cat secret.txt))"]},
                       {"spawn": ["/repo", "/bin/sh", "-c", "true;cat secret.txt;"]}):
            coverage = unit_reads_check.Coverage(["declared.txt"], [], {"secret.txt", "declared.txt"})
            found = unit_reads_check.judge_events("a-unit", [events], coverage, "/repo")
            self.assertEqual(["secret.txt"], [failure["path"] for failure in found], events)
        for argv in (["env", "-u", "HOME", "sh", "-c", "cat secret.txt"],
                     ["/usr/bin/env", "-C", "/repo", "-i", "-u", "A", "FOO=1", "bash", "-c", "cat secret.txt"],
                     ["env", "--unset=A", "--chdir", "/repo", "sh", "-c", "cat secret.txt"],
                     ["env", "-S", "sh -c 'cat secret.txt'"]):
            coverage = unit_reads_check.Coverage(["declared.txt"], [], {"secret.txt", "declared.txt"})
            found = unit_reads_check.judge_events("a-unit", [{"spawn": ["/repo"] + argv}], coverage, "/repo")
            self.assertEqual(["secret.txt"], [failure["path"] for failure in found], argv)
        coverage = unit_reads_check.Coverage(["declared.txt"], [], {"secret.txt", "declared.txt"})
        clean = {"spawn": ["/repo", "env", "FOO=1", "sh", "-c", "echo $(cat declared.txt) `echo hi`"]}
        self.assertEqual([], unit_reads_check.judge_events("a-unit", [clean], coverage, "/repo"))

    def test_a_command_string_touching_only_declared_or_temporary_paths_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        self.assertEqual([], self.judged("cat declared.txt"))
        self.assertEqual([], self.judged("cat declared.txt > /tmp/scratch.txt && echo done"))
        self.assertEqual([], self.judged("echo 'secret.txt is quoted text, not a path' | wc -c"))

class AUnitWhoseTaskIsNotAGateFailsUnlessItsGateWasLeftOut(unittest.TestCase):
    TIER_CASES = TIER + "  - tests: cases\n    task: t:cases\n"

    def setting(self) -> Setting:
        setting = Setting({
            "verification-units.yaml": self.TIER_CASES,
            "suite/test_alpha.py": unit("{}", "pass"),
            "cases/test_case_a.py": unit("{'paths': ['declared/']}", "open(os.path.join(REPO, 'declared', 'a.txt')).read()"),
            "declared/a.txt": "a",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        return setting

    def test_a_declared_unit_whose_task_is_not_a_gate_fails_naming_the_unit_and_its_task(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting()
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("cases/test_case_a.py", "not a gate", "t:cases")], findings(as_json))
        self.assertIn("NOT A GATE | cases/test_case_a.py | t:cases |", as_text.stdout)

    def test_a_unit_whose_gate_was_left_out_on_purpose_is_not_judged(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting()
        setting.left_out("t:cases")
        as_text, as_json = setting.judge()
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_unit_a_ran_tasks_own_selection_left_out_is_not_judged_and_any_other_unobserved_unit_is(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting()
        setting.ran("t:cases")
        as_text, as_json = setting.judge()
        self.assertEqual([("cases/test_case_a.py", "not observed", "t:cases")], findings(as_json))
        unit_observe.record_left_out(os.path.join(setting.root, "cases/test_case_a.py"), setting.observations)
        as_text, as_json = setting.judge()
        self.assertNotIn("not observed", [what for _, what, _ in findings(as_json)])
        self.assertNotIn("cases/test_case_a.py", [unit for unit, _, _ in findings(as_json)])

    def test_the_verification_records_each_gate_it_leaves_out_beside_the_gates_that_ran(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        import verify_gate  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            executable = os.path.join(folder, "task")
            with open(executable, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\nexit 0\n")
            os.chmod(executable, 0o755)
            observed = os.path.join(folder, "observed")
            saved = os.environ.get(unit_observe.OBSERVE_DIR)
            os.environ[unit_observe.OBSERVE_DIR] = observed
            try:
                verify_gate.verify(executable, ["a:one", "a:two"], ["a:two"], folder)
            finally:
                if saved is None:
                    os.environ.pop(unit_observe.OBSERVE_DIR)
                else:
                    os.environ[unit_observe.OBSERVE_DIR] = saved
            self.assertEqual({"a:one": 0}, unit_reads_check.gates_ran(observed))
            self.assertEqual({"a:two"}, unit_reads_check.gates_left_out(observed))


class AProductBuildIsObservedAsItsOwnUnitAndJudgedAgainstTheProductsInputs(unittest.TestCase):
    TIER_PRODUCT = TIER + textwrap.dedent("""\
        products:
          thing:
            build: {module: tools/make.py, call: build}
            files: [tools/make.py]
            paths: [declared/]
        """)
    MAKE = textwrap.dedent("""\
        import os
        REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        def build():
            open(os.path.join(REPO, 'declared', 'a.txt')).read()
            %s
            return 1
        """)
    CONSUMER = unit("{'products': ['thing']}",
                    "import sys\nsys.path.insert(0, %r)\nimport unit_products\n"
                    "assert unit_products.obtain('thing', lambda: 0) == 1" % TOOLS)

    def judged(self, extra_read: str):
        setting = Setting({
            "verification-units.yaml": self.TIER_PRODUCT,
            "tools/make.py": self.MAKE % extra_read,
            "suite/test_consumer.py": self.CONSUMER,
            "declared/a.txt": "a", "secret/s.txt": "s",
        })
        self.addCleanup(setting.directory.cleanup)
        done = setting.run_suite("--products")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return setting.judge()

    def test_a_product_that_reads_an_undeclared_file_while_building_fails_naming_the_product(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open(os.path.join(REPO, 'secret', 's.txt')).read()")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("product thing", "file", "secret/s.txt")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | product thing | secret/s.txt | opened", as_text.stdout)

    def test_a_product_that_reads_only_its_declared_inputs_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("pass")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_product_whose_consumers_ran_but_whose_build_left_no_observation_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({
            "verification-units.yaml": self.TIER_PRODUCT,
            "tools/make.py": self.MAKE % "pass",
            "suite/test_consumer.py": self.CONSUMER,
            "declared/a.txt": "a",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("product thing", "not observed", "thing")], findings(as_json))


class AHelperImportedByTwoProductBuildsIsObservedForEachProduct(unittest.TestCase):
    TIER_PRODUCTS = TIER + textwrap.dedent("""\
        products:
          one:
            build: {module: tools/make_one.py, call: build}
            files: [tools/make_one.py, tools/helper.py]
            paths: [data/h.txt]
          two:
            build: {module: tools/make_two.py, call: build}
            files: [tools/make_two.py, tools/helper.py]
            paths: [%s]
        """)
    MAKE = "import helper\ndef build():\n    return 1\n"
    HELPER = "import os\nopen(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'h.txt')).read()\n"
    CONSUMER = unit("{'products': ['one', 'two']}",
                    "import sys\nsys.path.insert(0, %r)\nimport unit_products\n"
                    "assert unit_products.obtain('one', lambda: 0) == 1\n"
                    "assert unit_products.obtain('two', lambda: 0) == 1" % TOOLS)

    def judged(self, second_paths: str):
        setting = Setting({
            "verification-units.yaml": self.TIER_PRODUCTS % second_paths,
            "tools/make_one.py": self.MAKE, "tools/make_two.py": self.MAKE, "tools/helper.py": self.HELPER,
            "suite/test_consumer.py": self.CONSUMER, "data/h.txt": "h", "data/other.txt": "o",
        })
        self.addCleanup(setting.directory.cleanup)
        done = setting.run_suite("--products")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return setting.judge()

    def test_the_second_product_that_imports_the_same_helper_is_held_to_the_files_the_helper_reads(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("data/other.txt")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("product two", "file", "data/h.txt")], findings(as_json))

    def test_two_products_that_each_declare_the_files_their_shared_helper_reads_pass(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("data/h.txt")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))


class TheBoardChecksOwnReadsAreJudgedAgainstTheUnionOfTheDesignsInputs(unittest.TestCase):
    TIER_BOARD = TIER + textwrap.dedent("""\
        discover:
          - glob: "**/*.kicad_pro"
            kind: design
            task: t:verify
        units:
          - id: design:boards/a/a.kicad_pro
            files: [tools/board.py]
            paths: [boards/a/, data/ok.txt]
          - id: design:boards/b/b.kicad_pro
            files: [tools/board.py]
            paths: [boards/b/]
        """)

    def judged(self, board: str):
        setting = Setting({
            "verification-units.yaml": self.TIER_BOARD,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/board.py": board,
            "boards/a/a.kicad_pro": "", "boards/b/b.kicad_pro": "", "data/ok.txt": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "tools/board.py", "--root", "."], cwd=setting.root, env=environment, check=True)
        setting.ran("t:verify")
        return setting.judge()

    def test_an_undeclared_read_by_the_board_check_fails_naming_the_check_and_the_file(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('boards/b/b.kicad_pro').read()\nopen('data/ok.txt').read()\n"
                                       "open('data/bad.txt').read()\n")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:verify (every design in one process)", "file", "data/bad.txt")], findings(as_json))

    def test_a_board_check_reading_what_any_design_declares_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('boards/b/b.kicad_pro').read()\nopen('data/ok.txt').read()\n")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_board_check_whose_task_ran_with_no_observed_process_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({
            "verification-units.yaml": self.TIER_BOARD,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/board.py": "", "boards/a/a.kicad_pro": "", "boards/b/b.kicad_pro": "", "data/ok.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        setting.ran("t:verify")
        as_text, as_json = setting.judge()
        self.assertEqual([("t:verify (every design in one process)", "not observed", "t:verify")], findings(as_json))


class TheHostRunScriptIsJudgedAgainstTheUnionOfTheHostRunUnitsInputs(unittest.TestCase):
    TIER_HOST = TIER + textwrap.dedent("""\
        discover:
          - glob: "**/*.hostenv"
            kind: host-run
            task: t:hostrun
        units:
          - id: host-run:envs/a.hostenv
            files: [tools/run_host.py]
            paths: [params/, envs/a.hostenv]
          - id: host-run:envs/b.hostenv
            files: [tools/run_host.py]
            paths: [params/, envs/b.hostenv, data/ok.txt]
        """)

    def setting(self, script: str) -> Setting:
        setting = Setting({
            "verification-units.yaml": self.TIER_HOST,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/run_host.py": script,
            "envs/a.hostenv": "", "envs/b.hostenv": "", "params/p.yaml": "", "data/ok.txt": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        return setting

    def judged(self, script: str):
        setting = self.setting(script)
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "tools/run_host.py", "--params", "params"], cwd=setting.root, env=environment,
                       check=True)
        setting.ran("t:hostrun")
        return setting.judge()

    def test_an_undeclared_read_by_the_host_run_script_fails_naming_the_script_and_the_file(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('params/p.yaml').read()\nopen('data/bad.txt').read()\n")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:hostrun (every host executable in one process)", "file", "data/bad.txt")],
                         findings(as_json))

    def test_a_host_run_script_reading_what_any_host_run_unit_declares_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('params/p.yaml').read()\nopen('data/ok.txt').read()\n")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_host_run_task_that_ran_with_no_observed_process_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting("")
        setting.ran("t:hostrun")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:hostrun (every host executable in one process)", "not observed", "t:hostrun")],
                         findings(as_json))


class ATaskCommandThatChangesFolderFirstIsTheProcessItRuns(unittest.TestCase):
    def test_a_host_run_script_started_by_a_command_that_changes_folder_first_is_observed_and_judged(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        tier = TheHostRunScriptIsJudgedAgainstTheUnionOfTheHostRunUnitsInputs.TIER_HOST
        taskfile = TASKFILE.replace("python3 tools/run_host.py --params params",
                                    "cd tools && python3 run_host.py --params ../params")
        setting = Setting({
            "Taskfile.yml": taskfile, "verification-units.yaml": tier,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/run_host.py": "open('../params/p.yaml').read()\nopen('../data/bad.txt').read()\n",
            "envs/a.hostenv": "", "envs/b.hostenv": "", "params/p.yaml": "", "data/ok.txt": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "run_host.py", "--params", "../params"], cwd=os.path.join(setting.root, "tools"),
                       env=environment, check=True)
        setting.ran("t:hostrun")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:hostrun (every host executable in one process)", "file", "data/bad.txt")],
                         findings(as_json))


class TheSuiteLauncherIsJudgedAgainstTheUnionOfTheSuiteUnitsInputs(unittest.TestCase):
    TIER_SUITE = TIER + textwrap.dedent("""\
        discover:
          - glob: "**/*.suite"
            kind: suite
            task: t:suites
        units:
          - id: suite:envs/a.suite
            files: [tools/run_suites.py]
            paths: [params/, envs/a.suite]
          - id: suite:envs/b.suite
            files: [tools/run_suites.py]
            paths: [params/, envs/b.suite, data/ok.txt]
        """)

    def setting(self, script: str) -> Setting:
        setting = Setting({
            "verification-units.yaml": self.TIER_SUITE,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/run_suites.py": script,
            "envs/a.suite": "", "envs/b.suite": "", "params/p.yaml": "", "data/ok.txt": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        return setting

    def judged(self, script: str):
        setting = self.setting(script)
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "tools/run_suites.py", "--params", "params"], cwd=setting.root, env=environment,
                       check=True)
        setting.ran("t:suites")
        return setting.judge()

    def test_an_undeclared_read_by_the_suite_launcher_fails_naming_the_script_and_the_file(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('params/p.yaml').read()\nopen('data/bad.txt').read()\n")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:suites (every suite in one process)", "file", "data/bad.txt")],
                         findings(as_json))

    def test_a_suite_launcher_reading_what_any_suite_unit_declares_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("open('params/p.yaml').read()\nopen('data/ok.txt').read()\n")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_suite_task_that_ran_with_no_observed_process_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = self.setting("")
        setting.ran("t:suites")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("t:suites (every suite in one process)", "not observed", "t:suites")],
                         findings(as_json))

    def modules(self, reads: str):
        """The task also runs test modules through a launcher of their own, which reads `reads`."""
        setting = Setting({
            "verification-units.yaml": TIER.replace("t:test", "t:suites") + self.TIER_SUITE[len(TIER):] +
            "runners:\n  - {kind: test-module, task: t:suites, run: command, command: run_modules.py}\n",
            "Taskfile.yml": TASKFILE.replace("- python3 tools/run_suites.py --params params",
                                             "- python3 tools/run_suites.py --params params\n"
                                             "      - python3 tools/run_modules.py"),
            "suite/test_alpha.py": unit('{"paths": ["data/ok.txt"]}', "open(os.path.join(REPO, 'data/ok.txt')).read()"),
            "tools/run_suites.py": "open('params/p.yaml').read()\n",
            "tools/run_modules.py": reads,
            "envs/a.suite": "", "envs/b.suite": "", "params/p.yaml": "", "data/ok.txt": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        for script in ("run_suites.py", "run_modules.py"):
            arguments = ["--params", "params"] if script == "run_suites.py" else []
            subprocess.run(["python3", "tools/" + script, *arguments], cwd=setting.root, env=environment, check=True)
        subprocess.run([sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests",
                        os.path.join(setting.root, "suite")], env=environment, check=True, capture_output=True)
        setting.ran("t:suites")
        return findings(setting.judge()[1])

    def test_the_test_modules_launcher_of_a_suite_task_is_held_to_what_the_modules_declare(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        self.assertEqual([], self.modules("open('data/ok.txt').read()\n"))
        self.assertEqual([("t:suites (the test modules' launcher)", "file", "data/bad.txt")],
                         self.modules("open('data/bad.txt').read()\n"))

    def test_a_runner_observed_as_a_task_script_keeps_its_units_reads_out_of_its_own_log(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/test_alpha.py": unit('{"paths": ["data/ok.txt"]}',
                                                       "open(os.path.join(REPO, 'data/ok.txt')).read()"),
                           "data/ok.txt": ""})
        self.addCleanup(setting.directory.cleanup)
        self.assertEqual(0, setting.run_suite().returncode)

        def logs(folder: str) -> str:
            found = glob.glob(os.path.join(setting.observations, folder, "*.jsonl"))
            self.assertTrue(found, folder)
            recorded = ""
            for path in found:
                with open(path, encoding="utf-8") as handle:
                    recorded += handle.read()
            return recorded

        self.assertIn("data/ok.txt", logs("units"))
        self.assertNotIn("data/ok.txt", logs("scripts"))


class AUnitOfAKindTheJudgeCannotHoldToItsReadsFailsNamingIt(unittest.TestCase):
    def test_a_declared_unit_of_an_unknown_kind_or_a_build_with_no_dependency_output_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        tier = TIER + textwrap.dedent("""\
            discover:
              - task: t:check
                kind: mystery
                pattern: '^python3 tools/(.+)$'
              - task: t:build
                kind: build
                pattern: 'pio run -e (\\S+)'
            units:
              - id: "mystery:check_one.py data/one.txt"
                files: [tools/check_one.py]
                paths: [data/one.txt]
              - id: build:alpha
                paths: [data/one.txt]
            """)
        setting = Setting({
            "verification-units.yaml": tier,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/check_one.py": "import sys\nopen(sys.argv[1]).read()\n",
            "data/one.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        setting.ran("t:check", "t:build")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual(sorted([("mystery:check_one.py data/one.txt", "not judged", "mystery"),
                                 ("build:alpha", "not judged", "build")]), sorted(findings(as_json)))
        self.assertIn("NOT JUDGED | mystery:check_one.py data/one.txt | mystery | no judgement holds a unit of the "
                      "kind mystery to what it reads", as_text.stdout)
        self.assertIn("NOT JUDGED | build:alpha | build | it is a build that names no dependency output folder",
                      as_text.stdout)


class TheOrphanDiscoveryIsJudgedAgainstItsOwnDeclarationAndJoinsTheBoardChecksUnion(unittest.TestCase):
    TIER_BOARD = TIER + textwrap.dedent("""\
        discover:
          - glob: "**/*.kicad_pro"
            kind: design
            task: t:verify
          - task: t:verify
            kind: orphans
            pattern: 'board\\.py'
            name: orphan-discovery
        units:
          - id: design:boards/a/a.kicad_pro
            files: [tools/board.py]
            paths: [boards/a/]
          - id: orphans:orphan-discovery
            files: [tools/board.py]
            paths: ["**/*.kicad_*"]
        """)

    def judged(self, orphan_read: str | None):
        board = textwrap.dedent(f"""\
            import os, sys
            sys.path.insert(0, {TOOLS!r})
            import unit_observe
            open('boards/a/a.kicad_pro').read()
            open('boards/b/b.kicad_sch').read()
            ORPHAN_READ = {orphan_read!r}
            if ORPHAN_READ:
                with unit_observe.observe_into(os.environ.get('UNIT_OBSERVE_DIR'), 'orphans:orphan-discovery'):
                    open('boards/a/a.kicad_pro').read()
                    open(ORPHAN_READ).read()
            """)
        setting = Setting({
            "verification-units.yaml": self.TIER_BOARD,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/board.py": board,
            "boards/a/a.kicad_pro": "", "boards/b/b.kicad_sch": "", "data/bad.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "tools/board.py", "--root", "."], cwd=setting.root, env=environment, check=True)
        setting.ran("t:verify")
        return setting.judge()

    def test_the_orphan_discovery_reading_only_what_it_declares_passes_and_its_reads_join_the_union(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        # The one process reads boards/b/b.kicad_sch, which only the orphan discovery declares.
        as_text, as_json = self.judged("boards/b/b.kicad_sch")
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_the_orphan_discovery_reading_outside_its_declaration_fails_naming_it_and_the_file(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("data/bad.txt")
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("orphans:orphan-discovery", "file", "data/bad.txt")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | orphans:orphan-discovery | data/bad.txt | opened", as_text.stdout)

    def test_the_orphan_discovery_unobserved_while_its_task_ran_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged(None)
        self.assertEqual([("orphans:orphan-discovery", "not observed", "t:verify")], findings(as_json))


class ARepositoryScriptAUnitStartsIsObservedAsTheUnits(unittest.TestCase):
    """The unit starts tools/tool.py, which imports tools/helper.py, which opens docs/doc.md."""

    FILES = {
        "tools/tool.py": "import helper\n",
        "tools/helper.py": "import os\nopen(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "
                           "'docs', 'doc.md')).read()\n",
        "docs/doc.md": "doc\n", "docs/other.md": "other\n",
    }

    def judged(self, declaration: str, body: str, after=None):
        setting = Setting({"suite/test_starts.py": unit(declaration, body), **self.FILES})
        self.addCleanup(setting.directory.cleanup)
        if after is not None:
            after(setting)
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations, setting.root)
        done = subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", os.path.join(setting.root, "suite")],
            capture_output=True, text=True, check=False, env=environment)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        setting.ran("t:test")
        return setting.judge()

    START = "import sys\nsubprocess.run([sys.executable, os.path.join(REPO, 'tools', 'tool.py')], check=True)"

    def test_a_read_by_a_module_the_started_script_imports_fails_the_unit_naming_the_file(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("{'paths': ['tools/tool.py']}", self.START)
        self.assertEqual(1, as_text.returncode)
        # tools/helper.py is loaded by the started script and is an input through its imports; docs/doc.md is not.
        self.assertEqual([("suite/test_starts.py", "file", "docs/doc.md")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_starts.py | docs/doc.md | opened", as_text.stdout)

    def test_the_same_unit_declaring_what_the_started_script_reads_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        as_text, as_json = self.judged("{'paths': ['tools/tool.py', 'docs/doc.md']}", self.START)
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_script_outside_the_repository_or_untracked_in_it_is_a_tool_and_not_observed(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        script = os.path.join(os.path.realpath(outside.name), "tool.py")

        def scripts(setting):
            reader = f"open({os.path.join(setting.root, 'docs', 'other.md')!r}).read()\n"
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(reader)
            setting.write("tools/untracked.py", reader)

        body = ("import sys\n"
                f"subprocess.run([sys.executable, {script!r}], check=True)\n"
                "subprocess.run([sys.executable, os.path.join(REPO, 'tools', 'untracked.py')], check=True)")
        as_text, as_json = self.judged("{}", body, after=scripts)
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_repository_script_run_directly_as_the_program_is_judged_as_a_path_passed_to_a_process(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.

        def executable(setting):
            setting.write("tools/run.sh", "#!/bin/sh\nexit 0\n")
            os.chmod(os.path.join(setting.root, "tools", "run.sh"), 0o755)
            subprocess.run(["git", "-C", setting.root, "add", "tools/run.sh"], check=True, env=GIT_ENVIRONMENT)

        as_text, as_json = self.judged("{}", "subprocess.run([os.path.join(REPO, 'tools', 'run.sh')], check=True)",
                                       after=executable)
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_starts.py", "file", "tools/run.sh")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_starts.py | tools/run.sh | passed to run.sh", as_text.stdout)


class ARepositoryScriptStartedOutOfTheObserversSightFailsItsUnit(unittest.TestCase):
    """The unit starts tools/plain.py where its reads cannot be observed."""

    FILES = {"tools/plain.py": "VALUE = 1\n"}

    def judged(self, declaration: str, body: str, kicad_python: str | None = None):
        setting = Setting({"suite/test_starts.py": unit(declaration, body), **self.FILES})
        self.addCleanup(setting.directory.cleanup)
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations, setting.root)
        environment.pop("KICAD_PYTHON", None)
        if kicad_python is not None:
            environment["KICAD_PYTHON"] = kicad_python
        done = subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", os.path.join(setting.root, "suite")],
            capture_output=True, text=True, check=False, env=environment)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        setting.ran("t:test")
        return setting.judge()

    SCRIPT = "os.path.join(REPO, 'tools', 'plain.py')"
    DECLARED = "{'paths': ['tools/plain.py']}"

    def assert_unseen(self, as_text, as_json, why: str):
        self.assertEqual(1, as_text.returncode, as_text.stdout)
        self.assertEqual([("suite/test_starts.py", "unobserved", "tools/plain.py")], findings(as_json))
        self.assertIn("UNOBSERVED REPOSITORY SCRIPT | suite/test_starts.py | tools/plain.py | "
                      f"started out of the observer's sight: {why}", as_text.stdout)

    def test_a_script_started_with_the_hook_stripped_from_its_environment_fails_the_unit_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        for why, change in (("its environment's PYTHONPATH lacks", "env['PYTHONPATH'] = REPO"),
                            ("its environment lacks UNIT_OBSERVE_INNER",
                             "del env['UNIT_OBSERVE_INNER']\nenv.pop('UNIT_OBSERVE_OUTER', None)")):
            with self.subTest(why=why):
                body = f"import sys\nenv = dict(os.environ)\n{change}\nsubprocess.run([sys.executable, {self.SCRIPT}], check=True, env=env)"
                as_text, as_json = self.judged(self.DECLARED, body)
                self.assertEqual(1, as_text.returncode, as_text.stdout)
                self.assertEqual([("suite/test_starts.py", "unobserved", "tools/plain.py")], findings(as_json))
                self.assertIn(why, as_text.stdout)

    def test_a_script_started_by_an_isolated_interpreter_fails_the_unit_naming_the_options(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        for options, why in (("'-I'", "-I"), ("'-E', '-B'", "-E"), ("'-BS'", "-S")):
            with self.subTest(options=options):
                body = f"import sys\nsubprocess.run([sys.executable, {options}, {self.SCRIPT}], check=True)"
                as_text, as_json = self.judged(self.DECLARED, body)
                self.assert_unseen(as_text, as_json, f"its interpreter is given {why},")

    def test_a_script_run_directly_with_the_hook_stripped_fails_the_unit(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        body = ("import stat, sys\n"
                f"script = {self.SCRIPT}\n"
                "subprocess.run([script], check=False, env={'PATH': os.environ['PATH']})")
        self.FILES = {"tools/plain.py": "#!/usr/bin/env python3\n"}
        original = Setting.write

        def executable(setting, path, content):
            original(setting, path, content)
            if path == "tools/plain.py":
                os.chmod(os.path.join(setting.root, path), 0o755)

        with mock.patch.object(Setting, "write", executable):
            as_text, as_json = self.judged(self.DECLARED, body)
        self.assert_unseen(as_text, as_json, "its environment's PYTHONPATH lacks")

    def test_a_repository_script_given_an_observation_of_its_own_records_its_reads_to_its_starter_too(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        outer = tempfile.TemporaryDirectory()
        self.addCleanup(outer.cleanup)
        log = os.path.join(outer.name, "outer.jsonl")
        open(log, "w", encoding="utf-8").close()
        script = os.path.join(TOOLS, "unit_reads.py")
        environment = unit_observe.observed_environment(
            {**GIT_ENVIRONMENT, unit_observe.OBSERVE_INNER: log}, os.path.join(outer.name, "own"))
        self.assertNotIn(unit_observe.OBSERVE_INNER, environment)
        self.assertEqual(log, environment[unit_observe.OBSERVE_OUTER])
        subprocess.run([sys.executable, script, "--help"], capture_output=True, check=True, env=environment)
        with open(log, encoding="utf-8") as handle:
            opened = [record.get("open") for record in map(json.loads, handle)]
        self.assertIn(script, opened)

    def test_a_unit_declaring_kicad_may_start_it_in_kicads_own_interpreter(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        body = f"import sys\nsubprocess.run([sys.executable, '-I', {self.SCRIPT}], check=True)"
        declared = "{'paths': ['tools/plain.py'], 'tools': ['kicad']}"
        as_text, as_json = self.judged(declared, body, kicad_python=sys.executable)
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))
        # The interpreter the unit was given as KiCad's still is, when the unit hides the variable before the start.
        hidden = f"import sys\nos.environ.pop('KICAD_PYTHON')\n{body.split(chr(10), 1)[1]}"
        self.assertEqual([], findings(self.judged(declared, hidden, kicad_python=sys.executable)[1]))
        # Neither the declaration without the interpreter being KiCad's, nor KiCad's without the declaration.
        self.assert_unseen(*self.judged(declared, body), "its interpreter is given -I,")
        self.assert_unseen(*self.judged(self.DECLARED, body, kicad_python=sys.executable),
                           "its interpreter is given -I,")


class AnUndeclaredUnitAndAnEmptySubjectFail(unittest.TestCase):
    def test_an_undeclared_unit_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/test_alpha.py": unit("{}", "pass"),
                           "suite/test_bare.py": HEAD + "class Does(unittest.TestCase):\n    def test_it(self):\n        pass\n"})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_bare.py", "undeclared", "suite/test_bare.py")], findings(as_json))
        self.assertIn("UNDECLARED | suite/test_bare.py |", as_text.stdout)

    def test_discovery_that_finds_no_unit_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/helper.py": ""})
        self.addCleanup(setting.directory.cleanup)
        setting.ran("t:test")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        units = [item[0] for item in findings(as_json)]
        self.assertIn("(discovery)", units)
        self.assertIn("discovery found no verification unit", as_text.stdout)

    def test_a_unit_whose_observation_records_no_read_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/test_alpha.py": unit("{}", "pass")})
        self.addCleanup(setting.directory.cleanup)
        unit_file = os.path.join(setting.root, "suite", "test_alpha.py")
        log = unit_observe.unit_log(setting.observations, unit_file)
        os.makedirs(os.path.dirname(log))
        with open(log, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"kind": "unit", "unit": unit_file, "argv": [], "cwd": setting.root}) + "\n")
            handle.write(json.dumps({"seconds": 0.1}) + "\n")
        setting.ran("t:test")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_alpha.py", "nothing observed", "")], findings(as_json))
        self.assertIn("NOTHING OBSERVED | suite/test_alpha.py |  | the unit's observation records no read at all",
                      as_text.stdout)

    def test_a_unit_whose_task_ran_unobserved_fails_and_one_whose_task_did_not_run_is_not_judged(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({"suite/test_alpha.py": unit("{}", "pass")})
        self.addCleanup(setting.directory.cleanup)
        # Nothing ran: the whole verification observed nothing, which does not pass either.
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_alpha.py", "not a gate", "t:test"),
                          ("(observation)", "nothing observed", setting.observations)], findings(as_json))
        setting.ran("t:test")
        as_text, as_json = setting.judge()
        self.assertEqual([("suite/test_alpha.py", "not observed", "t:test"),
                          ("(observation)", "nothing observed", setting.observations)], findings(as_json))
        self.assertIn("NOT OBSERVED | suite/test_alpha.py | t:test |", as_text.stdout)

    def test_run_on_its_own_with_no_observation_folder_it_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        environment = {key: value for key, value in os.environ.items() if key != unit_observe.OBSERVE_DIR}
        for form in ([], ["--format", "json"]):
            done = subprocess.run([sys.executable, os.path.join(TOOLS, "unit_reads_check.py"), "--root", REPOSITORY,
                                   *form], capture_output=True, text=True, check=False, env=environment)
            self.assertEqual(1, done.returncode)
            self.assertIn("no observation folder", done.stdout)


class ACheckATaskStartsIsObservedAsItsUnit(unittest.TestCase):
    def test_a_check_started_by_its_task_is_judged_against_its_declaration(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        tier = TIER + textwrap.dedent("""\
            discover:
              - task: t:check
                kind: check
                pattern: '^python3 tools/(.+)$'
            units:
              - id: "check:check_one.py data/one.txt"
                files: [tools/check_one.py]
                paths: [data/one.txt]
            """)
        setting = Setting({
            "verification-units.yaml": tier,
            "suite/test_alpha.py": unit("{}", "pass"),
            "tools/check_one.py": "import sys\nopen(sys.argv[1]).read()\nopen('data/two.txt').read()\n",
            "data/one.txt": "", "data/two.txt": "",
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, setting.observations)
        subprocess.run(["python3", "tools/check_one.py", "data/one.txt"], cwd=setting.root, env=environment, check=True)
        setting.ran("t:check")
        as_text, as_json = setting.judge()
        self.assertEqual([("check:check_one.py data/one.txt", "file", "data/two.txt")], findings(as_json))
        durations = json.loads(as_json.stdout)["durations"]["units"]
        self.assertIn("check:check_one.py data/one.txt", durations)


class EachUnitsDurationIsRecordedAndPublished(unittest.TestCase):
    def test_the_durations_file_holds_each_units_measured_duration(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        setting = Setting({
            "suite/test_quick.py": unit("{}", "pass"),
            "suite/test_slow.py": unit("{}", "import time\ntime.sleep(1.2)"),
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        as_text, _ = setting.judge()
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        with open(os.path.join(setting.observations, unit_reads_check.DURATIONS_FILE), encoding="utf-8") as handle:
            record = json.load(handle)
        self.assertEqual(unit_reads_check.DURATIONS_ARTIFACT, record["artifact"])
        self.assertEqual({"suite/test_quick.py", "suite/test_slow.py"}, set(record["units"]))
        self.assertGreaterEqual(record["units"]["suite/test_slow.py"], 1.2)
        self.assertLess(record["units"]["suite/test_quick.py"], record["units"]["suite/test_slow.py"])
        self.assertEqual([], record["not_measured"])
        elsewhere = os.path.join(setting.observations, "elsewhere.json")
        setting.judge("--durations", elsewhere)
        with open(elsewhere, encoding="utf-8") as handle:
            self.assertEqual(set(record["units"]), set(json.load(handle)["units"]))

    def test_a_unit_with_fast_tests_and_a_long_run_is_listed_as_slow_for_what_it_checks(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        setting = Setting({
            "suite/test_setup_heavy.py": unit("{}", "pass"),
            "suite/test_work_heavy.py": unit("{}", "pass"),
            "suite/test_quick.py": unit("{}", "pass"),
            "suite/test_edge.py": unit("{}", "pass"),
        })
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        measured = [("suite/test_setup_heavy.py", 45.0, 2.0), ("suite/test_work_heavy.py", 45.0, 40.0),
                    ("suite/test_quick.py", 5.0, 1.0), ("suite/test_edge.py", 30.0, 9.9)]
        with open(os.path.join(setting.observations, "durations.jsonl"), "w", encoding="utf-8") as handle:
            for name, seconds, tests in measured:
                handle.write(json.dumps({"unit": name, "seconds": seconds, "test_seconds": tests}) + "\n")
        _, as_json = setting.judge()
        record = json.loads(as_json.stdout)["durations"]
        self.assertEqual(["suite/test_setup_heavy.py"], record["slow_with_fast_tests"])

    def test_a_run_whose_every_unit_is_quick_or_does_real_work_lists_none(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        setting = Setting({"suite/test_quick.py": unit("{}", "pass")})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        _, as_json = setting.judge()
        self.assertEqual([], json.loads(as_json.stdout)["durations"]["slow_with_fast_tests"])

    def test_the_runner_records_each_modules_own_test_time_beside_its_run(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: A run of the nightly workflow, started by hand against this solution's branch, passes with no undeclared unit, no read outside a unit's inputs, no build dependency outside its declaration, and no closed-tree failure. Its record lists the following. - Reads the catalogue found missing. For each read the catalogue found the board tier's selection missing, the record names the unit that now declares it. Those reads are: - the board design method; - the manufacturer record; - the nightly workflow declaration; - the cutover check's folders; - the four board records the solution names; - the committed designs the proof-design tests read. - Test identifiers. The record lists the test identifiers each suite ran before and after the change. Every difference is a move, naming the old and the new identifier. - Slow units with fast tests. The record lists every unit whose own tests take under ten seconds but whose run, setup included, takes more than thirty. The list is empty. The before-and-after test identifiers come from the same suites on this solution's base commit and on its branch. Out of scope: a unit's declaration staying correct after this run, which the nightly checks from then on.
        setting = Setting({"suite/test_slow.py": unit("{}", "import time\ntime.sleep(0.6)")})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        with open(os.path.join(setting.observations, "durations.jsonl"), encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle if line.strip()]
        self.assertEqual([os.path.join(setting.root, "suite", "test_slow.py")], [line["unit"] for line in lines])
        self.assertGreaterEqual(lines[0]["test_seconds"], 0.6)
        self.assertGreaterEqual(lines[0]["seconds"], lines[0]["test_seconds"])

    def test_the_nightly_uploads_the_durations_file_under_the_fixed_artifact_name(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        with open(os.path.join(REPOSITORY, ".github", "workflows", "nightly-verify.yml"), encoding="utf-8") as handle:
            nightly = handle.read()
        job = nightly[nightly.index("\n  gates:\n"):nightly.index("\n  host-build-macos:\n")]
        verification = job[job.index("      - name: Run the complete verification"):]
        observed = verification[:verification.index("      - name: Publish")]
        folder = "${{ runner.temp }}/unit-observations"
        self.assertIn(f"UNIT_OBSERVE_DIR: {folder}", observed)
        upload = verification[verification.index("      - name: Publish each unit's measured duration"):]
        self.assertIn("if: ${{ !cancelled() }}", upload)
        self.assertRegex(upload, r"uses: actions/upload-artifact@[0-9a-f]{40} ")
        self.assertIn(f"name: {unit_reads_check.DURATIONS_ARTIFACT}\n", upload)
        self.assertIn(f"path: {folder}/{unit_reads_check.DURATIONS_FILE}\n", upload)
        self.assertIn("if-no-files-found: error", upload)
        self.assertIn("actions/upload-artifact", " ".join(workflow_declarations.uses(nightly)))

    def test_the_complete_verification_judges_the_declarations_last(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The complete verification runs every Python unit with its reads observed: files opened, folders listed, and repository paths passed to processes it starts. It fails, naming the unit and the file, when a unit reads a repository file outside its inputs. It judges the builds, including those the emulation suite consumes, against the compiler's dependency output in the same way. It ignores reads outside the repository, reads of the interpreter and installed packages, and reads of temporary folders the unit creates. It fails, naming the unit, when a unit has no declaration. It fails, naming why, when discovery finds no unit, and when a unit's observation records no read at all, so that a check that observed nothing does not pass. It records each unit's measured duration and uploads the record as a per-unit durations file, an artifact of the nightly run under a fixed name that a reader looks up by run id. Tests over synthetic units drive each of these cases, and each test fails if the verdict or the named file is wrong: - a unit that opens an undeclared file; - a unit that lists an undeclared folder; - a unit that starts a process on an undeclared path; - a unit that reads only declared inputs; - a unit that reads only interpreter and temporary files; - a build whose dependency output includes an undeclared header; - an undeclared unit; - discovery that finds no unit; - a unit whose observation records no read; - the durations file, which holds each unit's duration and is uploaded under the fixed artifact name. Out of scope: reads made inside a tool that a board or emulation unit starts, which are declared through products and the board check's own read listing.
        import round_gate_fixtures  # noqa: PLC0415

        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        gates = round_gate_fixtures.declared_gates(taskfile)
        self.assertEqual("fw:unit-reads", gates[-1])
        with open(os.path.join(REPOSITORY, "taskfiles", "firmware.yml"), encoding="utf-8") as handle:
            (command,) = round_gate_fixtures.task_commands(handle.read(), "fw:unit-reads")
        self.assertIn("tools/unit_reads_check.py", command)


if __name__ == "__main__":
    unittest.main()
