"""Support for the build round gate's tests: the synthetic repositories the gate is
driven against, and the readers of the task runner's declaration. Shared by the
tests of the gate and of the checks that read it."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

#: The tasks the project's round gate is handed, tier by tier, as check:round hands them.
HOST = ["fw:build", "fw:check", "fw:test", "fw:run"]
DOCS = ["docs:check"]
EMULATION = ["fw:emulate"]
BOARD = ["hw:frozen-passes", "hw:verify", "hw:test:round", "hw:case:test"]
#: The board task that is the frozen-pass check, handed over ahead of the other board tasks.
FROZEN = "hw:frozen-passes"
#: The twin tier's tasks: the model build's, the viewer's and the bridge's tests.
TWIN = ["twin:test:model", "twin:test:viewer", "twin:test:bridge"]
HISTORY = "hw:history:all"
#: The gate that holds a board's circuit proof to its schematic, which the nightly runs and the round never hands over.
CIRCUIT_PROOF = "sim:circuit-proof"
SIGNAL_STUDY = "sim:signal-study"
SWEEP = "fw:sweep"
#: A workflow declaration.
WORKFLOW = ".github/workflows/nightly-verify.yml"

#: Git told nothing about the user running the tests: no global or system
#: configuration, and an identity of its own.
GIT_ENVIRONMENT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Synthetic",
    "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
    "GIT_COMMITTER_NAME": "Synthetic",
    "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
}

#: The files the synthetic main of the measurement tests starts with.
BASELINE = {
    "firmware/src/control/loop.c": "int loop(void) { return 0; }\n",
    "firmware/src/control/old.c": "int old(void) { return 0; }\n",
    "firmware/src/plant/common/plant_step.c": "one\ntwo\nthree\nfour\nfive\n",
    "firmware/include/hw.h": "#pragma once\n",
    "docs/machine/notes.md": "# notes\n",
    "Taskfile.yml": "version: '3'\n",
    ".gitattributes": "*.sh text eol=lf\n",
    ".gitignore": "firmware/.pio/\n",
}


class SyntheticRepository:
    """A repository whose remote-tracking main is its main, on a branch off it."""

    def __init__(self, with_tracking: bool = True, files: dict | None = None):
        self.directory = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.directory.name)
        self.baseline = BASELINE if files is None else files
        self.git("init", "-q", "-b", "main")
        for path, content in self.baseline.items():
            self.write(path, content)
        self.commit("baseline")
        if with_tracking:
            self.track("main")
        self.git("checkout", "-q", "-b", "feature")

    def cleanup(self) -> None:
        self.directory.cleanup()

    def git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", "-C", self.root, *arguments],
            capture_output=True,
            text=True,
            check=True,
            env=GIT_ENVIRONMENT,
        ).stdout

    def write(self, path: str, content: str = "changed\n") -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def change_and_commit(self, path: str) -> None:
        self.write(path, self.baseline.get(path, "") + "changed\n")
        self.commit(f"change {path}")

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def track(self, commit: str) -> None:
        """Point the remote-tracking main at a commit, as a fetch would leave it."""
        self.git("update-ref", "refs/remotes/origin/main", commit)


def task_commands(taskfile: str, name: str) -> list[str]:
    """The entries under a task's `cmds`, read from the Taskfile as text.

    Read as text so the host tier, which runs these tests, needs nothing beyond
    the standard library. A task is a key indented two spaces under `tasks:`;
    its commands are the list items indented six.
    """
    lines = taskfile.splitlines()
    start = lines.index(f"  {name}:")
    commands = []
    for line in lines[start + 1:]:
        if line.strip() and (len(line) - len(line.lstrip(" "))) <= 2:
            break
        if line.startswith("      - "):
            commands.append(line[len("      - "):].strip())
    return commands


def declared_gates(taskfile: str) -> list[str]:
    """The gates the complete verification declares, in order: what it hands its driver."""
    (command,) = task_commands(taskfile, "fw:verify")
    words = command.split()
    return [words[i + 1] for i, word in enumerate(words) if word == "--gate"]


def round_tiers(taskfile: str) -> dict[str, list[str]]:
    """The tasks check:round hands its gate, by the option that hands each over."""
    (command,) = task_commands(taskfile, "check:round")
    words = command.split()
    found: dict[str, list[str]] = {}
    for index, word in enumerate(words[:-1]):
        if word.startswith("--") and word not in ("--task", "--repo") and not words[index + 1].startswith("-"):
            found.setdefault(word, []).append(words[index + 1])
    return found


# --- A synthetic repository holding units of every kind ---------------------------------


#: Every runner the synthetic repository's tasks start: it logs what it was asked to run, one line a run, and
#: fails a unit named in the failing file, or says CANNOT RUN for one named in the cannot file.
LOG_SCRIPT = '''\
import os, sys
kind, words = sys.argv[1], sys.argv[2:]
names, index = [], 0
while index < len(words):
    if words[index] in ("--only", "--suite", "--environment", "--design"):
        names.append(words[index + 1]); index += 2
    else:
        names.append(words[index]); index += 1
def listed(variable):
    path = os.environ.get(variable, "")
    return set(open(path).read().split()) if path and os.path.exists(path) else set()
failing, cannot = listed("ROUND_FAIL"), listed("ROUND_CANNOT")
with open(os.environ["ROUND_LOG"], "a") as handle:
    handle.write(" ".join([kind] + names) + "\\n")
edit = os.environ.get("ROUND_EDIT", "").split("|", 2)
if edit[0] == kind:
    with open(edit[1], "a") as handle:
        handle.write(edit[2])
status = 0
for name in names or [kind]:
    if name in cannot or kind in cannot:
        sys.stderr.write("CANNOT RUN | " + name + " needs a tool that is too old here\\n"); status = 2
    elif name in failing or kind in failing:
        print("FAILED " + name + ": 1 tests"); status = status or 1
    else:
        print("ok     " + name + ": 1 tests in 0.0s")
sys.exit(status)
'''

#: The synthetic sweep: logs that it ran and writes back an account of a sweep that found no line to sweep.
SWEEP_SCRIPT = '''\
import json, os, shutil, sys
words = sys.argv[1:]
result = words[words.index("--changed-lines-result") + 1]
with open(os.environ["ROUND_LOG"], "a") as handle:
    handle.write("sweep\\n")
if os.environ.get("ROUND_HANDED"):
    shutil.copy(words[words.index("--changed-lines") + 1], os.environ["ROUND_HANDED"])
    with open(os.environ["ROUND_HANDED"] + ".marker", "w") as handle:
        handle.write(os.environ.get("MULL_SWEEP_ROUND_ACCOUNT", ""))
told = json.load(open(os.environ["ROUND_SWEEP"])) if os.environ.get("ROUND_SWEEP") else {
    "status": 0, "account": {"state": "skipped", "outcome": "skipped", "files": 0, "lines": 0,
                             "detail": "none of the changed paths is a source the sweep draws mutants from."}}
if told["account"] is not None:
    with open(result, "w") as handle:
        json.dump(told["account"], handle)
sys.exit(told["status"])
'''

TASKFILE = '''\
version: "3"
vars:
  OUT: out
includes:
  board:
    taskfile: taskfiles/board.yml
    flatten: true
tasks:
  t:build:
    dir: "{{.OUT}}"
    cmds:
      - python3 ../log.py build alpha
      - python3 ../log.py build beta
  t:check:
    dir: "{{.OUT}}"
    cmds:
      - python3 ../log.py check one
      - python3 ../log.py check two
  t:test:
    cmds:
      - python3 log.py suite
      - python3 log.py module {{.CLI_ARGS}}
  t:run:
    cmds:
      - python3 log.py host-run
  t:docs:
    cmds:
      - python3 log.py document
      - python3 log.py record
  t:emulate:
    cmds:
      - python3 log.py emulation {{.CLI_ARGS}}
  t:twin:
    cmds:
      - python3 log.py twin {{.CLI_ARGS}}
  t:sweep:
    cmds:
      - python3 sweep.py {{.CLI_ARGS}}
'''

BOARD_TASKS = '''\
version: "3"
tasks:
  t:frozen:
    cmds:
      - python3 log.py frozen {{.CLI_ARGS}}
  t:design:
    cmds:
      - python3 log.py design
  t:boardtests:
    cmds:
      - python3 log.py boardtest {{.CLI_ARGS}}
  t:widget:
    cmds:
      - python3 log.py widget {{.CLI_ARGS}}
'''

DECLARATIONS = '''\
suites:
  - tests: tests
    task: t:test
    search: [tests, tools]
  - tests: records
    task: t:docs
  - tests: emu
    task: t:emulate
  - tests: boardtests
    task: t:boardtests
  - tests: twin
    task: t:twin
discover:
  - {task: t:build, kind: build, pattern: 'log.py build (\\S+)$'}
  - {task: t:check, kind: check, pattern: 'log.py check (\\S+)$'}
  - {glob: "suites/*/", kind: suite, name: basename, task: t:test}
  - {task: t:build, kind: host-run, pattern: 'log.py build (alpha)$', unit_task: t:run}
  - {task: t:docs, kind: document-check, pattern: 'log.py document', name: documents}
  - {task: t:frozen, kind: frozen-pass, pattern: 'log.py frozen', name: frozen}
  - {glob: "**/*.kicad_pro", kind: design, task: t:design}
  - {glob: "widgets/*.widget", kind: widget, task: t:widget}
products:
  build:alpha: {paths: [src/]}
  build:beta: {paths: [src/beta/]}
  sim:run: {paths: [model/], products: [build:beta]}
units:
  - {id: build:alpha, products: [build:alpha]}
  - {id: build:beta, products: [build:beta]}
  - {id: check:one, paths: [src/one.c], products: [build:alpha]}
  - {id: check:two, paths: [docs/checked.md]}
  - {id: suite:alpha, paths: [suites/alpha/, src/]}
  - {id: host-run:alpha, paths: [params/], products: [build:alpha]}
  - {id: document-check:documents, paths: [docs/checked.md, docs/template.md]}
  - {id: frozen-pass:frozen, paths: ["**/plan.md"], tools: [git]}
  - {id: "design:boards/a/a.kicad_pro", files: [boardtool/check.py], paths: [boards/a/, boards/shared.yaml], tools: [kicad]}
  - {id: "design:boards/b/b.kicad_pro", files: [boardtool/check.py], paths: [boards/b/, boards/shared.yaml], tools: [kicad]}
  - {id: "widget:widgets/w.widget", paths: [widgets/w.widget]}
runners:
  - {kind: build, task: t:build, run: own-command}
  - {kind: check, task: t:check, run: own-command}
  - {kind: suite, task: t:test, run: command, command: log.py suite, select: ["--suite", "{name}"]}
  - {kind: test-module, task: t:test, run: command, command: log.py module, select: ["--only", "{module}"]}
  - {kind: host-run, task: t:run, run: command, command: log.py host-run, select: ["--environment", "{name}"]}
  - {kind: document-check, task: t:docs, run: command, command: log.py document}
  - {kind: test-module, task: t:docs, run: command, command: log.py record, select: ["--only", "{module}"]}
  - {kind: test-module, task: t:emulate, run: task, select: ["--only", "{module}"]}
  - {kind: frozen-pass, task: t:frozen, run: task}
  - {kind: design, task: t:design, run: command, command: log.py design, select: ["--design", "{name}"], alone: true}
  - {kind: test-module, task: t:boardtests, run: task, select: ["--only", "{module}"]}
  - {kind: widget, task: t:widget, run: task, select: ["--only", "{name}"]}
  - {kind: test-module, task: t:twin, run: task, select: ["--only", "{module}"]}
'''


def module(declaration: str, *imports: str) -> str:
    return "".join(f"import {name}\n" for name in imports) + f"UNIT_READS = {declaration}\n"


#: Every file of the synthetic repository of units.
UNIT_FILES = {
    "Taskfile.yml": TASKFILE,
    "taskfiles/board.yml": BOARD_TASKS,
    "verification-units.yaml": DECLARATIONS,
    "log.py": LOG_SCRIPT,
    "sweep.py": SWEEP_SCRIPT,
    "out/.keep": "",
    "src/one.c": "int one;\n",
    "src/beta/beta.c": "int beta;\n",
    "suites/alpha/test_alpha.c": "int test;\n",
    "params/alpha.params": "mass 1\n",
    "model/plant.txt": "plant\n",
    "docs/checked.md": "# checked\n",
    "docs/template.md": "# template\n",
    "docs/unread.md": "# read by nothing\n",
    "docs/fixture-data.md": "data\n",
    "tools/tool.py": "VALUE = 1\n",
    "tests/fixture_helper.py": "HELP = 1\n",
    "tests/test_tool.py": module('{"tools": ["python"]}', "tool"),
    "tests/test_fixture.py": module('{"paths": ["docs/fixture-data.md"]}', "fixture_helper"),
    "records/test_record.py": module('{"paths": ["docs/checked.md"]}'),
    "emu/test_emu.py": module('{"products": ["sim:run"]}'),
    "boardtests/test_tasks.py": module('{"paths": ["taskfiles/board.yml"]}'),
    "boardtests/test_proof.py": module('{"committed": ["proofs/p.kicad_pcb"]}'),
    "proofs/p.kicad_pcb": "(kicad_pcb proof)\n",
    "twin/test_twin.py": module('{"paths": ["src/"], "tools": ["python"]}'),
    "boardtool/check.py": "CHECK = 1\n",
    "boards/a/a.kicad_pro": "{}\n",
    "boards/a/plan.md": "# plan\n",
    "boards/b/b.kicad_pro": "{}\n",
    "boards/shared.yaml": "shared: record\n",
    "widgets/w.widget": "widget\n",
}

#: Each unit of the synthetic repository, by the line its runner logs when it runs.
LOGGED = {
    "build alpha": "build:alpha", "build beta": "build:beta", "check one": "check:one", "check two": "check:two",
    "suite alpha": "suite:alpha", "module test_tool": "tests/test_tool.py",
    "module test_fixture": "tests/test_fixture.py", "host-run alpha": "host-run:alpha",
    "document": "document-check:documents", "record test_record": "records/test_record.py",
    "emulation test_emu": "emu/test_emu.py", "frozen": "frozen-pass:frozen",
    "design boards/a/a.kicad_pro": "design:boards/a/a.kicad_pro",
    "design boards/b/b.kicad_pro": "design:boards/b/b.kicad_pro",
    "boardtest test_tasks": "boardtests/test_tasks.py", "boardtest test_proof": "boardtests/test_proof.py",
    "widget widgets/w.widget": "widget:widgets/w.widget", "twin test_twin": "twin/test_twin.py",
}

#: The tiers the synthetic gate is handed, as the project's check:round hands its own.
SYNTHETIC_TIERS = [
    ("--host", "t:build"), ("--host", "t:check"), ("--host", "t:test"), ("--host", "t:run"),
    ("--docs", "t:docs"), ("--emulation", "t:emulate"),
    ("--board", "t:frozen"), ("--board", "t:design"), ("--board", "t:boardtests"), ("--board", "t:widget"),
    ("--twin", "t:twin"),
]


class UnitRepository(SyntheticRepository):
    """A synthetic repository holding units of every kind, with products shared between them, and the
    stand-ins for the tools: KiCad answers a version, the GitHub tool answers nothing unless told to."""

    def __init__(self, files: dict | None = None):
        super().__init__(files=dict(UNIT_FILES, **(files or {})))
        self.side = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.side.name, "ran.log")
        self.failing = os.path.join(self.side.name, "failing")
        self.cannot = os.path.join(self.side.name, "cannot")
        self.kicad = self.executable("kicad-cli", "#!/bin/sh\necho 10.0.7\n")
        self.gh = os.path.join(self.side.name, "no-gh")

    def cleanup(self) -> None:
        super().cleanup()
        self.side.cleanup()

    def executable(self, name: str, body: str) -> str:
        path = os.path.join(self.side.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def fail(self, *names: str) -> None:
        with open(self.failing, "w", encoding="utf-8") as handle:
            handle.write("\n".join(names) + "\n")

    def say_cannot(self, *names: str) -> None:
        with open(self.cannot, "w", encoding="utf-8") as handle:
            handle.write("\n".join(names) + "\n")

    def durations(self, run_id: int, units: dict[str, float]) -> None:
        """Make the GitHub tool answer a nightly that ran in full, with these units' durations."""
        history = json.dumps([{"databaseId": run_id, "status": "completed", "conclusion": "success",
                               "createdAt": "2026-12-01T02:00:00Z", "headSha": "abc",
                               "url": f"https://example.test/runs/{run_id}"}])
        jobs = json.dumps({"jobs": [{"name": "Every gate but the sweep", "conclusion": "success"}]})
        record = json.dumps({"units": units, "products": {}})
        self.gh = self.executable("gh", textwrap.dedent(f"""\
            #!/bin/sh
            case "$2" in
              list) printf '%s' '{history}';;
              view) printf '%s' '{jobs}';;
              download) printf '%s' '{record}' > "$7/unit-durations.json";;
            esac
            """))

    def environment(self, **extra: str) -> dict:
        return {**GIT_ENVIRONMENT, "ROUND_LOG": self.log, "ROUND_FAIL": self.failing, "ROUND_CANNOT": self.cannot,
                "KICAD_CLI": self.kicad, **extra}

    def round(self, *extra: str, root: str | None = None, tools: str = TOOLS,
              **environment: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        """Run the gate once; what it printed and the units it ran, in order, products built for them aside."""
        if os.path.exists(self.log):
            os.remove(self.log)
        arguments = [sys.executable, os.path.join(tools, "round_gate.py"), "--task", shutil.which("task") or "task",
                     "--sweep", "t:sweep", "--gh", self.gh]
        for option, name in SYNTHETIC_TIERS:
            arguments += [option, name]
        result = subprocess.run(arguments + list(extra), cwd=root or self.root, capture_output=True, text=True,
                                check=False, env=self.environment(**environment))
        started = [line[len("round gate: running "):] for line in result.stdout.splitlines()
                   if line.startswith("round gate: running ") and " unit(s)" not in line and "(mutation sweep)" not in line]
        return result, [unit for line in started for unit in line.split(", ")]

    def built(self, result: subprocess.CompletedProcess) -> list[str]:
        """The products the gate built for the units it ran."""
        prefix = "round gate: building the product "
        return [line[len(prefix):].split(",")[0] for line in result.stdout.splitlines() if line.startswith(prefix)]

    def ran(self) -> list[str]:
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.strip()]
        found = []
        for line in lines:
            if line == "sweep":
                continue
            words = line.split()
            if words[0] in ("module", "record", "emulation", "boardtest", "twin", "design", "suite", "host-run",
                            "widget") and len(words) > 2:
                found += [LOGGED[f"{words[0]} {name}"] for name in words[1:]]
            else:
                found.append(LOGGED[line])
        return found

    def store(self) -> str:
        return os.path.join(self.root, ".git", "verification-passes")

    def records(self) -> dict[str, set[str]]:
        """The keys of the passes recorded, by unit."""
        found: dict[str, set[str]] = {}
        if os.path.isdir(self.store()):
            for name in os.listdir(self.store()):
                if name.endswith(".json"):
                    with open(os.path.join(self.store(), name), encoding="utf-8") as handle:
                        record = json.load(handle)
                    found.setdefault(record["unit"], set()).add(record["key"])
        return found


#: Every unit of the synthetic repository.
EVERY_UNIT = sorted(set(LOGGED.values()))
