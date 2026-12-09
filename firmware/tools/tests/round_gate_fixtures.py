"""Support for the build round gate's tests: the synthetic repository the gate is
driven against, the names of the tasks it hands over, and the readers of the task
runner's declaration. Shared by the tests of the gate and of the checks that read it."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import round_gate  # noqa: E402

HOST = ["fw:build", "fw:check", "fw:test", "fw:run"]
EMULATION = ["fw:emulate"]
BOARD = ["hw:verify", "hw:test:round"]
#: The board task that is the frozen-pass check, handed over ahead of the other board tasks.
FROZEN = "hw:frozen-passes"
#: The twin tier's units, in the order the round runs them: the model build's, the viewer's and the bridge's tests.
TWIN = ["twin:test:model", "twin:test:viewer", "twin:test:bridge"]
HISTORY = "hw:history:all"
#: The gate that holds a board's circuit proof to its schematic, which the nightly runs and the round never hands over.
CIRCUIT_PROOF = "sim:circuit-proof"
SIGNAL_STUDY = "sim:signal-study"
BOARD_READS = "hw:reads"
#: What the gate asks the task runner for before anything else when no changed path is
#: one the board tier reads by its name: which files the board designs read.
READS_ASKED = [BOARD_READS]
SWEEP = "fw:sweep"
#: A workflow declaration: the host tier reads it, the emulation tier does not.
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

#: The files the synthetic main starts with, at the places the real ones sit.
BASELINE = {
    "firmware/src/control/loop.c": "int loop(void) { return 0; }\n",
    "firmware/src/control/old.c": "int old(void) { return 0; }\n",
    "firmware/src/plant/common/plant_step.c": "one\ntwo\nthree\nfour\nfive\n",
    "firmware/include/hw.h": "#pragma once\n",
    "firmware/params/thermoblock.params": "mass 1.0\n",
    "firmware/platformio.ini": "[env:native]\nplatform = native\n",
    "firmware/tools/check_example.py": "print('check')\n",
    "firmware/emulation/tests/test_example.py": "pass\n",
    "docs/protection-margin.md": "# margin\n",
    "docs/casting-peak.md": "# casting peak\n",
    "docs/sunbeam-em7000/controller-board-design-constraints.md": "# figures\n",
    "docs/parameter-dominance.md": "# dominance\n",
    "docs/parameter-identifiability.md": "# identifiability\n",
    "docs/parameter-stability.md": "# stability\n",
    "docs/machine/notes.md": "# notes\n",
    "specs/example.req.yaml": "id: REQ-TEST-001\n",
    "hardware/tools/board_check.py": "print('check')\n",
    "hardware/m/board/board.kicad_pro": "{}\n",
    "hardware/m/board/board.kicad_sch": "(kicad_sch)\n",
    "hardware/m/board/board.kicad_pcb": "(kicad_pcb)\n",
    "hardware/m/separation-basis.yaml": "standard: synthetic\n",
    "shared/lib/part.kicad_sym": "(kicad_symbol_lib)\n",
    "shared/lib/part.pretty/license.txt": "licence\n",
    "shared/parts/notes.txt": "a note\n",
    "firmware/tools/round_gate.py": "print('gate')\n",
    "firmware/tools/task_gate.py": "print('task')\n",
    "Taskfile.yml": "version: '3'\n",
    ".github/workflows/nightly-verify.yml": "name: nightly\n",
    "CLAUDE.md": "# instructions\n",
    "hardware/README.md": "# hardware\n",
    "hardware/tools/board_views.py": "print('views')\n",
    "hardware/tools/tests/board_kicad_fixtures.py": "pass\n",
    ".gitattributes": "*.sh text eol=lf\n",
    ".gitignore": "firmware/.pio/\n",
}


class SyntheticRepository:
    """A repository whose remote-tracking main is its main, on a branch off it."""

    def __init__(self, with_tracking: bool = True):
        self.directory = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.directory.name)
        self.git("init", "-q", "-b", "main")
        for path, content in BASELINE.items():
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
        self.write(path, BASELINE.get(path, "") + "changed\n")
        self.commit(f"change {path}")

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def track(self, commit: str) -> None:
        """Point the remote-tracking main at a commit, as a fetch would leave it."""
        self.git("update-ref", "refs/remotes/origin/main", commit)

    def scope(self) -> round_gate.Scope:
        return round_gate.scope(round_gate.changed(self.root))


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
