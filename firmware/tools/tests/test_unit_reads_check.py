"""The nightly judgement of the units' declarations, on synthetic units really run observed.

Each test writes a synthetic repository whose test modules do one thing each
(open a file, list a folder, start a process), runs them through the shared test
runner with an observation folder named, as the complete verification runs
them, and judges what was seen with unit_reads_check, in text and in JSON.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import unit_observe  # noqa: E402
import unit_reads_check  # noqa: E402
import workflow_declarations  # noqa: E402

UNIT_READS = {
    "paths": [".github/workflows/nightly-verify.yml", "Taskfile.yml", "firmware/tools/run_tool_tests.py",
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

    def run_suite(self) -> subprocess.CompletedProcess:
        """The suite run as the complete verification runs it: through the runner, observed."""
        environment = unit_observe.observed_environment(GIT_ENVIRONMENT, self.observations)
        done = subprocess.run(
            [sys.executable, os.path.join(TOOLS, "run_tool_tests.py"), "--tests", os.path.join(self.root, "suite")],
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        as_text, as_json = self.judged({"suite/test_opens.py": unit(
            "{'paths': ['declared/']}",
            "open(os.path.join(REPO, 'declared', 'a.txt')).read()\nopen(os.path.join(REPO, 'secret', 's.txt')).read()")})
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_opens.py", "file", "secret/s.txt")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_opens.py | secret/s.txt | opened", as_text.stdout)

    def test_a_unit_that_lists_an_undeclared_folder_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        as_text, as_json = self.judged({"suite/test_lists.py": unit(
            "{'paths': ['declared/', 'secret/s.txt']}",
            "os.listdir(os.path.join(REPO, 'declared'))\nsorted(os.listdir(os.path.join(REPO, 'secret')))")})
        self.assertEqual(1, as_text.returncode)
        # declared/ is a folder taken whole; secret/ holds a file the unit does not declare.
        self.assertEqual([("suite/test_lists.py", "folder", "secret/")], findings(as_json))
        self.assertIn("LISTED OUTSIDE ITS INPUTS | suite/test_lists.py | secret/ | listed", as_text.stdout)

    def test_a_unit_that_starts_a_process_on_an_undeclared_path_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        as_text, as_json = self.judged({"suite/test_starts.py": unit(
            "{'paths': ['declared/']}",
            "subprocess.run(['cat', 'declared/a.txt', 'secret/t.txt'], cwd=REPO, capture_output=True)\n"
            "subprocess.run(['git', '-C', REPO, 'show', 'HEAD:secret/s.txt'], capture_output=True)")})
        self.assertEqual(1, as_text.returncode)
        self.assertEqual(
            sorted([("suite/test_starts.py", "file", "secret/t.txt"), ("suite/test_starts.py", "file", "secret/s.txt")]),
            sorted(findings(as_json)))
        self.assertIn("READ OUTSIDE ITS INPUTS | suite/test_starts.py | secret/t.txt | passed to cat", as_text.stdout)

    def test_a_unit_that_reads_only_its_declared_inputs_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = self.setting(".pio/build/alpha/src/main.o: src/main.c include/declared.h \\\n"
                               "  include/other.h /usr/include/stdio.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("build:alpha", "file", "project/include/other.h")], findings(as_json))
        self.assertIn("READ OUTSIDE ITS INPUTS | build:alpha | project/include/other.h | a dependency in the "
                      "compiler's output", as_text.stdout)

    def test_a_build_depending_only_on_its_inputs_and_the_system_passes(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = self.setting(".pio/build/alpha/src/main.o: src/main.c include/declared.h /usr/include/stdio.h\n")
        as_text, as_json = setting.judge()
        self.assertEqual(0, as_text.returncode, as_text.stdout)
        self.assertEqual([], findings(as_json))

    def test_a_build_that_ran_and_left_no_dependency_output_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = self.setting("")
        os.remove(os.path.join(setting.root, "project/.pio/build/alpha/src/main.d"))
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("build:alpha", "nothing observed", "project/.pio/build/alpha/")], findings(as_json))


class AnUndeclaredUnitAndAnEmptySubjectFail(unittest.TestCase):
    def test_an_undeclared_unit_fails_naming_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = Setting({"suite/test_alpha.py": unit("{}", "pass"),
                           "suite/test_bare.py": HEAD + "class Does(unittest.TestCase):\n    def test_it(self):\n        pass\n"})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("suite/test_bare.py", "undeclared", "suite/test_bare.py")], findings(as_json))
        self.assertIn("UNDECLARED | suite/test_bare.py |", as_text.stdout)

    def test_discovery_that_finds_no_unit_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = Setting({"suite/helper.py": ""})
        self.addCleanup(setting.directory.cleanup)
        setting.ran("t:test")
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        units = [item[0] for item in findings(as_json)]
        self.assertIn("(discovery)", units)
        self.assertIn("discovery found no verification unit", as_text.stdout)

    def test_a_unit_whose_observation_records_no_read_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        setting = Setting({"suite/test_alpha.py": unit("{}", "pass")})
        self.addCleanup(setting.directory.cleanup)
        # Nothing ran: the whole verification observed nothing, which does not pass either.
        as_text, as_json = setting.judge()
        self.assertEqual(1, as_text.returncode)
        self.assertEqual([("(observation)", "nothing observed", setting.observations)], findings(as_json))
        setting.ran("t:test")
        as_text, as_json = setting.judge()
        self.assertEqual([("suite/test_alpha.py", "not observed", "t:test"),
                          ("(observation)", "nothing observed", setting.observations)], findings(as_json))
        self.assertIn("NOT OBSERVED | suite/test_alpha.py | t:test |", as_text.stdout)

    def test_run_on_its_own_with_no_observation_folder_it_fails(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        environment = {key: value for key, value in os.environ.items() if key != unit_observe.OBSERVE_DIR}
        for form in ([], ["--format", "json"]):
            done = subprocess.run([sys.executable, os.path.join(TOOLS, "unit_reads_check.py"), "--root", REPOSITORY,
                                   *form], capture_output=True, text=True, check=False, env=environment)
            self.assertEqual(1, done.returncode)
            self.assertIn("no observation folder", done.stdout)


class ACheckATaskStartsIsObservedAsItsUnit(unittest.TestCase):
    def test_a_check_started_by_its_task_is_judged_against_its_declaration(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: Every unit in the repository passes the nightly declaration check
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: Every unit in the repository passes the nightly declaration check
        setting = Setting({"suite/test_quick.py": unit("{}", "pass")})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        _, as_json = setting.judge()
        self.assertEqual([], json.loads(as_json.stdout)["durations"]["slow_with_fast_tests"])

    def test_the_runner_records_each_modules_own_test_time_beside_its_run(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C4: Every unit in the repository passes the nightly declaration check
        setting = Setting({"suite/test_slow.py": unit("{}", "import time\ntime.sleep(0.6)")})
        self.addCleanup(setting.directory.cleanup)
        setting.run_suite()
        with open(os.path.join(setting.observations, "durations.jsonl"), encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle if line.strip()]
        self.assertEqual([os.path.join(setting.root, "suite", "test_slow.py")], [line["unit"] for line in lines])
        self.assertGreaterEqual(lines[0]["test_seconds"], 0.6)
        self.assertGreaterEqual(lines[0]["seconds"], lines[0]["test_seconds"])

    def test_the_nightly_uploads_the_durations_file_under_the_fixed_artifact_name(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C2: The nightly fails a unit that reads a repository file outside its inputs
        import round_gate_fixtures  # noqa: PLC0415

        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        gates = round_gate_fixtures.declared_gates(taskfile)
        self.assertEqual("fw:unit-reads", gates[-1])
        (command,) = round_gate_fixtures.task_commands(taskfile, "fw:unit-reads")
        self.assertIn("tools/unit_reads_check.py", command)


if __name__ == "__main__":
    unittest.main()
