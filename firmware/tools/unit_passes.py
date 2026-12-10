#!/usr/bin/env python3
"""Which verification units a build round runs: each unit whose inputs changed since it last passed.

Every unit declares what it reads (unit_reads). A round computes, for each unit, a
key over everything that can change its verdict:

- the content of each of its inputs as the working tree holds it, uncommitted
  edits and files git does not track but does not ignore included;
- for an input the unit reads from the last commit, that commit's content of it;
- whether git tracks each input, since the board check, for one, finds only
  the designs git tracks;
- the expanded list of its inputs, so a file added to, removed from or renamed
  within a declared folder changes the key;
- its declaration, and those of the products it consumes;
- how it is run: the runner its kind declares, the commands that run it as the
  task runner compiles them (`task --dry`, once per task for a round), the task's
  folder, the environment in every layer, and every variable those name,
  followed through the definitions that name further ones, each as written in
  whatever form; a form or reference that cannot be followed, or a task that
  cannot be compiled, runs the unit and says why;
- the selection code: the round gate's own modules and the declaration reader;
- the versions of the tools its declaration names.

A unit runs unless a pass younger than the age limit (seven days) is recorded for
its key. A tool this machine lacks has no version to key on: the unit is then
skipped only when a pass is recorded for the same content made with the same
versions of the tools that are present, whatever version of the missing one it
was made with, so a round that selects no unit needing a tool runs without it,
and a unit that is selected and needs the missing tool stops the round naming it. A pass is recorded only after the unit passes in a round, never for a
unit that failed, was skipped or was not reached. The age limit bounds how long a
test that depends on the date, or a lucky pass of a flaky test, is reused.

The passes are kept in one store, a folder under git's common directory, so every
worktree of the clone shares it, and are never shared between machines. Each pass
is one file named by its key, written to a temporary file in the store and moved
into place, so two rounds recording at once cannot leave a torn record. The store
drops records older than the age limit when a round opens it. A round asked to
disregard the store runs every unit.

The round fails closed. When the store cannot be read, every unit runs and the
round says why; when a unit's declaration cannot be read, names a path that does
not exist or a product that is unknown, or when the unit declares nothing, that
unit runs and the round names it with the reason; when the content a unit reads
cannot be read, that unit runs and the round says why. None of these fails the
round, and none is ever a reason to skip.

Usage: unit_passes.py [--root DIR] [--fresh] [--format text|json] [TASK ...]
prints, for the units the named tasks run (every unit when none is named), whether
a round would run or skip each and why, recording nothing.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_reads  # noqa: E402

#: How long a recorded pass is reused.
AGE_LIMIT = datetime.timedelta(days=7)

#: A half-written record older than this was left by a round that was killed; a younger one may be one a round
#: running at the same time is writing now.
PARTIAL_LIMIT = datetime.timedelta(hours=1)

#: The store's folder, under git's common directory.
STORE_FOLDER = "verification-passes"

#: The selection code: the round gate, whose own modules it imports are followed, and
#: the declaration reader, as they sit beside this module.
SELECTION_CODE = ("round_gate.py", "unit_reads.py")

#: The folder the selection code sits in.
HERE = os.path.dirname(os.path.abspath(__file__))

#: How a pass time is written in a record and stated by the round.
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class Unreadable(Exception):
    """Something the selection needs could not be read; the message says what and why."""


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def stamp(moment: datetime.datetime) -> str:
    return moment.astimezone(datetime.timezone.utc).strftime(TIME_FORMAT)


def parse_stamp(text: str) -> datetime.datetime:
    return datetime.datetime.strptime(text, TIME_FORMAT).replace(tzinfo=datetime.timezone.utc)


def _git(root: str, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", root, *arguments], capture_output=True, check=False)


# --- The store -------------------------------------------------------------------


def store_folder(root: str) -> str:
    """The store's folder under git's common directory, shared by every worktree of the clone."""
    try:
        done = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    except OSError as error:
        raise Unreadable(f"git could not be run to find the repository's common directory ({error})") from None
    if done.returncode != 0:
        detail = done.stderr.decode(errors="replace").strip() or "no message"
        raise Unreadable(f"git could not name the repository's common directory ({detail})")
    return os.path.join(done.stdout.decode().strip(), STORE_FOLDER)


@dataclasses.dataclass
class Pass:
    unit: str
    key: str
    passed_at: datetime.datetime
    seconds: Optional[float] = None
    content: Optional[str] = None
    tools: Dict[str, Optional[str]] = dataclasses.field(default_factory=dict)


class Store:
    """The recorded passes: one file per key in one folder."""

    def __init__(self, folder: str, clock: Callable[[], datetime.datetime] = now):
        self.folder = folder
        self.clock = clock

    def _path(self, key: str) -> str:
        return os.path.join(self.folder, key + ".json")

    def open(self) -> None:
        """Make sure the store can be read: Unreadable when the folder exists and is not one or cannot be listed."""
        if not os.path.lexists(self.folder):
            return
        if not os.path.isdir(self.folder):
            raise Unreadable(f"the store {self.folder} is not a folder")
        try:
            os.listdir(self.folder)
        except OSError as error:
            raise Unreadable(f"the store {self.folder} cannot be listed ({error.strerror or error})") from None

    def prune(self) -> int:
        """Drop the records past the age limit, and what no round can use: a record that cannot be read and a
        half-written one a killed round left. How many records past the limit were dropped. Unreadable when the
        store cannot be read."""
        self.open()
        if not os.path.isdir(self.folder):
            return 0
        names = os.listdir(self.folder)
        dropped = 0
        for name in names:
            path = os.path.join(self.folder, name)
            if name.endswith(".partial"):
                try:
                    written = datetime.datetime.fromtimestamp(os.path.getmtime(path), datetime.timezone.utc)
                    if self.clock() - written > PARTIAL_LIMIT:
                        os.remove(path)
                except OSError:
                    pass
                continue
            if not name.endswith(".json"):
                continue
            try:
                record = self._read(path)
            except Unreadable:
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            if self.clock() - record.passed_at > AGE_LIMIT:
                try:
                    os.remove(path)
                    dropped += 1
                except FileNotFoundError:
                    pass
                except OSError as error:
                    raise Unreadable(f"a record past the age limit, {name}, cannot be removed "
                                     f"({error.strerror or error})") from None
        return dropped

    def _read(self, path: str) -> Pass:
        try:
            with open(path, encoding="utf-8") as handle:
                value = json.load(handle)
            found = Pass(str(value["unit"]), str(value["key"]), parse_stamp(value["passed_at"]),
                         value.get("seconds"), value.get("content"), dict(value.get("tools") or {}))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Unreadable(f"the record {os.path.basename(path)} cannot be read "
                             f"({error.__class__.__name__}: {error})") from None
        if found.passed_at > self.clock():
            raise Unreadable(f"the record {os.path.basename(path)} is stamped {stamp(found.passed_at)}, "
                             "later than the clock")
        return found

    def lookup(self, key: str) -> Optional[Pass]:
        """The pass recorded for a key, whatever its age, or None; Unreadable when its record cannot be read."""
        path = self._path(key)
        if not os.path.lexists(path):
            return None
        return self._read(path)

    def matching(self, content: str, present: Dict[str, Optional[str]]) -> Optional[Pass]:
        """The newest pass recorded for a content key whose tools agree with every tool present here; Unreadable
        when there is none and a record cannot be read, since that record may be the one."""
        best: Optional[Pass] = None
        problem: Optional[Unreadable] = None
        try:
            names = os.listdir(self.folder) if os.path.isdir(self.folder) else []
        except OSError as error:
            raise Unreadable(f"the store {self.folder} cannot be listed ({error.strerror or error})") from None
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                found = self._read(os.path.join(self.folder, name))
            except Unreadable as error:
                problem = error
                continue
            if found.content == content and all(found.tools.get(tool) == version for tool, version in present.items()):
                if best is None or found.passed_at > best.passed_at:
                    best = found
        if best is None and problem is not None:
            raise problem
        return best

    def record(self, unit: str, key: str, seconds: Optional[float] = None, content: Optional[str] = None,
               tools: Optional[Dict[str, Optional[str]]] = None) -> None:
        """Record a pass for a key, atomically: written beside the record and moved into place."""
        os.makedirs(self.folder, exist_ok=True)
        body = {"unit": unit, "key": key, "passed_at": stamp(self.clock()), "content": content, "tools": tools or {}}
        if seconds is not None:
            body["seconds"] = round(float(seconds), 3)
        descriptor, staging = tempfile.mkstemp(dir=self.folder, prefix=".", suffix=".partial")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(body, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(staging, self._path(key))
        except BaseException:
            if os.path.exists(staging):
                os.remove(staging)
            raise


# --- The content a unit reads --------------------------------------------------------


def blob_id(data: bytes) -> str:
    """git's own name for a file's content, so working-tree content compares with a commit's."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Content:
    """The content of the working tree and of the last commit, each read once per round."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self._working: Dict[str, Optional[str]] = {}
        self._committed: Optional[Dict[str, str]] = None
        self._tracked: Optional[Set[str]] = None

    def _listing(self, *arguments: str) -> List[bytes]:
        try:
            done = _git(self.root, *arguments)
        except OSError as error:
            raise Unreadable(f"git could not be run ({error})") from None
        if done.returncode != 0:
            detail = done.stderr.decode(errors="replace").strip() or "no message"
            raise Unreadable(f"git {' '.join(arguments[:2])} failed ({detail})")
        return [entry for entry in done.stdout.split(b"\0") if entry]

    @property
    def tracked(self) -> Set[str]:
        if self._tracked is None:
            self._tracked = {entry.decode() for entry in self._listing("ls-files", "-z")}
        return self._tracked

    @property
    def committed_ids(self) -> Dict[str, str]:
        if self._committed is None:
            found: Dict[str, str] = {}
            head = _git(self.root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
            if head.returncode == 0:
                for entry in self._listing("ls-tree", "-r", "-z", "HEAD"):
                    meta, _, path = entry.partition(b"\t")
                    found[path.decode()] = meta.split()[2].decode()
            self._committed = found
        return self._committed

    def working(self, path: str) -> Optional[str]:
        """The working tree's content of a path, as git names it, or None when the path is not there."""
        if path not in self._working:
            full = os.path.join(self.root, path)
            try:
                if os.path.islink(full):
                    data = os.readlink(full).encode()
                else:
                    with open(full, "rb") as handle:
                        data = handle.read()
                self._working[path] = blob_id(data)
            except FileNotFoundError:
                self._working[path] = None
            except OSError as error:
                raise Unreadable(f"{path} cannot be read from the working tree ({error.strerror or error})") from None
        return self._working[path]

    def committed(self, path: str) -> Optional[str]:
        """The last commit's content of a path, as git names it, or None when the commit does not hold it."""
        return self.committed_ids.get(path)


# --- The key ---------------------------------------------------------------------


def selection_digest(folder: str = HERE) -> str:
    """The digest of the selection code: the gate's modules, followed through their imports, and the reader,
    read where the running gate keeps them."""
    files = sorted(set(SELECTION_CODE) | set(unit_reads.import_closure(list(SELECTION_CODE), folder)))
    digest = hashlib.sha256()
    for path in files:
        try:
            with open(os.path.join(folder, path), "rb") as handle:
                data = handle.read()
        except OSError as error:
            raise Unreadable(f"the selection code {path} cannot be read ({error.strerror or error})") from None
        digest.update(path.encode() + b"\0" + blob_id(data).encode() + b"\n")
    return digest.hexdigest()


# --- How a unit is run: the task runner's compilation and every definition it names --------


class RunnerProblem(Exception):
    """A unit's runner cannot be put together; the message says why."""


#: A line of the task runner's dry run that starts a command: the task it belongs to and its first line.
_DRY_LINE = re.compile(r"^task: \[([^\]]+)\] ?(.*)$")


class Compiler:
    """The task runner's own compilation of a task's commands and the folder each task runs in, made once per
    task for a round and shared by the keys and the runs."""

    def __init__(self, task: str, repo: str, catalogue: unit_reads.Catalogue):
        self.task, self.repo, self.catalogue = task, repo, catalogue
        self._dry: Dict[str, List[Tuple[str, str]]] = {}
        self._variables: Optional[Dict[str, str]] = None

    def dry(self, name: str) -> List[Tuple[str, str]]:
        """Every command `task --dry` prints for a task, its dependencies' and the tasks it calls among them,
        as (task, command) in the order printed, a command written over several lines kept whole."""
        if name not in self._dry:
            try:
                done = subprocess.run([self.task, "--dry", name], cwd=self.repo, capture_output=True, text=True,
                                      errors="replace", check=False)
            except OSError as error:
                raise RunnerProblem(f"the task runner could not be started to compile {name} ({error})") from None
            if done.returncode != 0:
                raise RunnerProblem(f"the task runner could not compile {name} (exit status {done.returncode}: "
                                    f"{' '.join(_ESCAPE.sub('', done.stderr).split())[:300]})")
            entries: List[Tuple[str, str]] = []
            for stream in (done.stderr, done.stdout):
                current: Optional[List[str]] = None
                for line in stream.splitlines():
                    plain = _ESCAPE.sub("", line)
                    found = _DRY_LINE.match(plain)
                    if found:
                        current = [found.group(1), found.group(2)]
                        entries.append(current)  # type: ignore[arg-type]
                    elif current is not None:
                        current[1] += "\n" + plain
            self._dry[name] = [(task, command.rstrip("\n")) for task, command in entries]
        return self._dry[name]

    def commands(self, name: str) -> List[str]:
        """The task's own commands as the task runner compiles them, in order, one for each it declares."""
        compiled = [command for task, command in self.dry(name) if task == name]
        declared = self.catalogue.tasks.get(name, {}).get("cmds", [])
        if len(compiled) != len(declared):
            raise RunnerProblem(f"the task runner compiled {len(compiled)} command(s) of {name}, which declares "
                                f"{len(declared)}, so its commands cannot be told apart")
        for number, (written, made) in enumerate(zip(declared, compiled), 1):
            if written.count("\n") != made.count("\n"):
                raise RunnerProblem(f"command {number} of {name} is written over {written.count(chr(10)) + 1} "
                                    f"line(s) but compiles to {made.count(chr(10)) + 1}, so where it ends "
                                    "cannot be told")
        return compiled

    def variables(self) -> Dict[str, str]:
        """The root task file's variables that are plain text, which a task's folder may be written with."""
        if self._variables is None:
            import yaml  # noqa: PLC0415 - the reader has already needed it

            try:
                with open(os.path.join(self.repo, "Taskfile.yml"), encoding="utf-8") as handle:
                    found = (yaml.safe_load(handle) or {}).get("vars") or {}
            except (OSError, yaml.YAMLError) as error:
                raise RunnerProblem(f"the task file cannot be read ({error})") from None
            plain = {str(key): value for key, value in found.items() if isinstance(value, str) and "{{" not in value}
            plain.update(ROOT_DIR=self.repo, TASKFILE_DIR=self.repo, USER_WORKING_DIR=self.repo)
            self._variables = plain
        return self._variables

    def folder(self, name: str) -> str:
        """The folder a task's commands run in."""
        written = self.catalogue.tasks.get(name, {}).get("dir") or ""
        variables = self.variables()

        def fill(match: re.Match) -> str:
            if match.group(1) not in variables:
                raise RunnerProblem(f"{name} runs in {written!r}, which names a variable that is not plain text "
                                    f"({match.group(1)})")
            return variables[match.group(1)]

        resolved = re.sub(r"\{\{\s*\.(\w+)\s*\}\}", fill, written)
        return os.path.normpath(os.path.join(self.repo, resolved)) if resolved else self.repo

    def plan(self, runner: unit_reads.Runner, units: List[unit_reads.Unit]) -> Tuple[List[str], Optional[str]]:
        """What to start for the units: the arguments, and the folder when run by the shell (None: through the task)."""
        words = [word for unit in units for word in runner.words(unit)]
        if runner.run == "task":
            return [self.task, runner.task, *(["--"] + words if words else [])], None
        compiled = self.commands(runner.task)
        declared = self.catalogue.tasks[runner.task]["cmds"]
        if runner.run == "own-command":
            (unit,) = units
            if unit.command not in declared:
                raise RunnerProblem(f"{unit.id} was discovered from a command {runner.task} no longer declares")
            line = compiled[declared.index(unit.command)]
        else:
            matches = [position for position, command in enumerate(declared) if runner.command in command]
            if len(matches) != 1:
                raise RunnerProblem(f"{len(matches)} of {runner.task}'s commands hold {runner.command!r}, and the "
                                    "runner needs exactly one")
            line = compiled[matches[0]]
        shell = ["sh", "-c", line + "".join(" " + shlex.quote(word) for word in words)]
        environment = [f"{key}={value}" for key, value in self.environment(runner.task).items()]
        return (["env", *environment, *shell] if environment else shell), self.folder(runner.task)

    def environment(self, name: str) -> Dict[str, str]:
        """The environment the task runner gives a task's commands: the root task file's, the task's file's and
        the task's own, the nearer over the farther. A value that is not plain text, or names a variable that is
        not, cannot be given to a command run by the shell, so the runner is refused."""
        task = self.catalogue.tasks.get(name, {})
        variables = self.variables()
        layers = _environments(task)
        merged: Dict[str, str] = {}
        for layer in ("root", "file", "task"):
            for key, value in layers[layer].items():
                if not isinstance(value, (str, bool, int, float)):
                    raise RunnerProblem(f"the {layer} environment variable {key} of {name} is not plain text, so "
                                        "it cannot be given to a command the round runs itself")
                text = str(value).lower() if isinstance(value, bool) else str(value)

                def fill(match: re.Match) -> str:
                    if match.group(1) not in variables:
                        raise RunnerProblem(f"the {layer} environment variable {key} of {name} names a variable "
                                            f"that is not plain text ({match.group(1)})")
                    return variables[match.group(1)]

                text = re.sub(r"\{\{\s*\.(\w+)\s*\}\}", fill, text)
                if "{{" in text:
                    raise RunnerProblem(f"the {layer} environment variable {key} of {name} is a template the round "
                                        "cannot fill, so it cannot be given to a command the round runs itself")
                merged[str(key)] = text
        return merged


_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_SCRIPT = re.compile(r"[^\s\"'=]+\.py\b")
_LEADING_CD = re.compile(r"^\s*cd\s+(\S+)\s*&&")
#: A template action, `{{ ... }}`, and the string literals inside one, which name nothing.
_ACTION = re.compile(r"\{\{(.*?)\}\}", re.S)
_LITERAL = re.compile(r'"(?:\\.|[^"\\])*"|`[^`]*`')
#: A variable a template expression names: `.NAME`, or `$.NAME`, not a field of something else (`.A.b`).
_NAMED = re.compile(r"(?<![\w.)\]])\.([A-Za-z_]\w*)")
#: The whole scope, `.` or `$` standing alone, through which an expression can reach any variable.
_WHOLE_SCOPE = re.compile(r"(?<![\w.)\]])\.(?![A-Za-z_])|\$(?![\w.])")
#: The forms a definition is written in besides plain values: a shell command, a reference, a map.
_FORMS = {"sh": str, "ref": str, "map": dict}
#: The variable layers a name is looked up in, nearest first.
_LAYERS = ("task", "include", "file", "root")


def _expression_names(expression: str, where: str) -> List[str]:
    """The variables a template expression names; Unreadable when it reaches the whole scope."""
    bare = _LITERAL.sub('""', expression)
    if _WHOLE_SCOPE.search(bare):
        raise Unreadable(f"{where} reaches the whole variable scope ({expression.strip()[:80]!r}), so which "
                         "variables it names cannot be told")
    return _NAMED.findall(bare)


def _text_names(text: str, where: str) -> List[str]:
    """The variables the template actions of a text name."""
    return [name for action in _ACTION.findall(text) for name in _expression_names(action, where)]


def _leaves(value, where: str) -> List[str]:
    """The variables named by every text held anywhere in a structure written in a task file."""
    if isinstance(value, str):
        return _text_names(value, where)
    if isinstance(value, dict):
        return [name for key, inner in value.items() for name in _leaves(key, where) + _leaves(inner, where)]
    if isinstance(value, list):
        return [name for inner in value for name in _leaves(inner, where)]
    return []


def _definition_names(value, where: str) -> List[str]:
    """The variables one variable or environment definition names, in every form the task runner accepts:
    plain text or another plain value, a list of them, `sh:`, `ref:` or `map:`. A form not among those is
    Unreadable, since what it names cannot be told."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return _leaves(value, where)
    if isinstance(value, list) and all(inner is None or isinstance(inner, (bool, int, float, str)) for inner in value):
        return _leaves(value, where)
    if isinstance(value, dict) and len(value) == 1:
        ((form, body),) = value.items()
        if form in _FORMS and isinstance(body, _FORMS[form]):
            return _expression_names(body, where) if form == "ref" else _leaves(body, where)
    raise Unreadable(f"{where} is written in a form the key cannot follow ({str(value)[:80]!r}), so what it "
                     "names cannot be told")


def _layers(task: dict) -> Dict[str, dict]:
    """The variables a task sees, by layer: its own, its file's include entry's, its file's and the root's."""
    scope = task.get("scope") or {}
    return {"task": task.get("vars") or {}, "include": (scope.get("include") or {}).get("vars") or {},
            "file": scope.get("vars") or {}, "root": (scope.get("root") or {}).get("vars") or {}}


def _environments(task: dict) -> Dict[str, dict]:
    """The environment a task's commands run with, by layer, each as written."""
    scope = task.get("scope") or {}
    return {"task": task.get("env") or {}, "file": scope.get("env") or {},
            "root": (scope.get("root") or {}).get("env") or {}}


def definitions(task: dict, name: str, seeds: Sequence[object]) -> Dict[str, Dict[str, object]]:
    """Every variable the written seeds name, followed through the definitions that name further ones, each
    with its definition in every layer as written (none when no layer defines it, as for the variables the task
    runner fills in). The environment, in every layer, is always followed."""
    layers = _layers(task)
    pending = [found for seed in seeds for found in _leaves(seed, f"{name}'s commands")]
    for layer, environment in _environments(task).items():
        for key, value in environment.items():
            pending += _definition_names(value, f"{name}'s {layer} environment {key}")
    held: Dict[str, Dict[str, object]] = {}
    while pending:
        variable = pending.pop()
        if variable in held:
            continue
        held[variable] = {layer: layers[layer][variable] for layer in _LAYERS if variable in layers[layer]}
        for layer, value in held[variable].items():
            pending += _definition_names(value, f"the {layer} variable {variable}, which {name} names,")
    return held


def written(task: dict, name: str, commands: Sequence[object], whole: bool) -> dict:
    """What a task's files say of how it runs a unit, as written: the task whole when the task is what runs,
    else the commands that run it, with its folder, its file's include entry, the environment in every layer
    and every variable those name."""
    scope = task.get("scope") or {}
    for refused in (scope.get("refused"), (scope.get("root") or {}).get("refused")):
        if refused:
            raise Unreadable(f"the task file of {name} cannot be keyed: {refused}")
    body = task.get("body")
    if not whole and isinstance(body, dict):
        unheld = sorted(str(key) for key in body if key not in ("cmds", "dir", "env", "vars", *unit_reads.TASK_NOTES))
        if unheld:
            raise Unreadable(f"{name} sets {', '.join(unheld)}, which the commands that run a unit of it leave "
                             "out, so how it runs cannot be told")
    seeds = [task.get("body")] if whole else [*commands, task.get("dir")]
    return {"file": task.get("file"), "task": task.get("body") if whole else list(commands),
            "dir": task.get("dir"), "include": scope.get("include"), "env": _environments(task),
            "vars": definitions(task, name, seeds)}


def _command_scripts(command: str, folder: str, root: str) -> List[str]:
    """The Python scripts one compiled command starts, as repository paths of files that exist; Unreadable when
    a script word cannot be resolved to one, since the unit would then run something the key does not hold."""
    start = folder
    leading = _LEADING_CD.match(command)
    if leading:
        start = os.path.normpath(os.path.join(start, leading.group(1)))
    found = []
    for word in _SCRIPT.findall(command):
        path = None
        for base in (start, root):
            candidate = os.path.normpath(os.path.join(base, word))
            if os.path.isfile(candidate) and os.path.commonpath([root, candidate]) == root:
                path = os.path.relpath(candidate, root).replace(os.sep, "/")
                break
        if path is None:
            raise Unreadable(f"the script {word} that the command `{command[:200]}` starts cannot be resolved to a "
                             "file of the repository")
        if path not in found:
            found.append(path)
    return found


def _run_indexes(unit: unit_reads.Unit, task: dict, runner: Optional[unit_reads.Runner]) -> Optional[List[int]]:
    """Which of the task's commands run this unit: its own command, or the one a command runner adds words to;
    None when the task itself is what runs, so all of it does."""
    commands = list(task.get("cmds") or [])
    if runner is not None and runner.run == "own-command" or runner is None and unit.command:
        if unit.command in commands:
            return [commands.index(unit.command)]
        return None
    if runner is not None and runner.run == "command":
        chosen = [index for index, command in enumerate(commands) if runner.command and runner.command in command]
        return chosen or None
    return None


def _task_entry(unit: unit_reads.Unit, name: str, catalogue: unit_reads.Catalogue, content: "Content",
                runner: Optional[unit_reads.Runner], compiler: Compiler) -> dict:
    """How one task runs a unit: what its files say, as written, and the commands as the task runner compiles
    them, with the scripts those start and the modules those import. When the task is what runs, every task
    its dry run shows running is held the same way."""
    task = catalogue.tasks.get(name)
    if not task:
        raise Unreadable(f"the task {name} that runs it is not defined by the task files")
    root = catalogue.root
    real = os.path.realpath(root)
    indexes = _run_indexes(unit, task, runner)
    # What the task file says is read before the task runner compiles it, so a definition the key cannot follow
    # is named as such rather than as whatever the task runner makes of it.
    own_written = written(task, name, (task.get("cmds") or []) if indexes is None
                          else [task["cmds"][index] for index in indexes], indexes is None)
    try:
        if indexes is None:
            dry = compiler.dry(name)
            compiler.commands(name)
            running = list(dict.fromkeys([name] + [task_name for task_name, _ in dry]))
            compiled = {task_name: [command for owner, command in dry if owner == task_name]
                        for task_name in running}
        else:
            own = compiler.commands(name)
            running, compiled = [name], {name: [own[index] for index in indexes]}
        folders = {task_name: compiler.folder(task_name) for task_name in running}
    except RunnerProblem as problem:
        raise Unreadable(f"how it is run cannot be compiled: {problem}") from None
    entry: Dict[str, object] = {}
    scripts: Set[str] = set()
    for task_name in running:
        definition = catalogue.tasks.get(task_name)
        if not definition:
            raise Unreadable(f"{name} runs the task {task_name}, which the task files do not define")
        whole = indexes is None
        commands = (definition.get("cmds") or []) if whole else [task["cmds"][index] for index in indexes]
        for command in compiled[task_name]:
            scripts.update(_command_scripts(command, folders[task_name], root))
        entry[task_name] = {
            "written": own_written if task_name == name else written(definition, task_name, commands, whole),
            # The checkout's own place is no part of how a unit runs, so sibling worktrees share their passes.
            "compiled": [command.replace(real, "{{ROOT}}").replace(root, "{{ROOT}}")
                         for command in compiled[task_name]]}
    paths = sorted(scripts)
    if paths:
        paths = sorted(set(paths) | set(unit_reads.import_closure(paths, root)))
    return {"tasks": entry, "scripts": [[path, content.working(path)] for path in paths]}


def _execution(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue, content: "Content",
               compiler: Compiler) -> dict:
    """Everything that decides how the round runs a unit besides what the unit reads: the runner its kind
    declares and the part of the task it is run by that runs it."""
    runner = catalogue.runner(unit)
    names = [unit.task] + ([runner.task] if runner is not None else [])
    return {"runner": dataclasses.asdict(runner) if runner is not None else None,
            "tasks": {name: _task_entry(unit, name, catalogue, content, runner, compiler)
                      for name in dict.fromkeys(name for name in names if name)}}


def _declaration(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue, products: Sequence[str],
                 content: "Content", compiler: Compiler) -> dict:
    own = dataclasses.asdict(unit.declaration) if unit.declaration else None
    by_name = {candidate.id: candidate for candidate in catalogue.units}
    return {
        # How the round runs this unit and each product it builds first.
        "execution": {name: _execution(candidate, catalogue, content, compiler)
                      for name, candidate in [(unit.id, unit)] + [(name, by_name[name]) for name in products
                                                                  if name in by_name]},
        **_declared(unit, catalogue, products, own)}


def _declared(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue, products: Sequence[str], own) -> dict:
    return {
        "unit": unit.id, "kind": unit.kind, "task": unit.task, "command": unit.command, "files": unit.files,
        "listing": unit.listing, "search": list(unit.search), "declaration": own,
        "products": {name: {"declaration": dataclasses.asdict(catalogue.products[name].declaration),
                            "files": catalogue.products[name].files, "build": catalogue.products[name].build}
                     for name in products if name in catalogue.products},
    }


@dataclasses.dataclass
class Keyed:
    key: str
    committed_changes: List[str]  # inputs read from the last commit whose working-tree content differs
    content: str = ""  # the key of everything but the tools
    tools: Dict[str, Optional[str]] = dataclasses.field(default_factory=dict)  # each tool's version, None when absent

    @property
    def absent(self) -> List[str]:
        return sorted(name for name, version in self.tools.items() if version is None)


def unit_key(unit: unit_reads.Unit, inputs: unit_reads.Inputs, catalogue: unit_reads.Catalogue, content: Content,
             selection: str, tools: Dict[str, dict], compiler: Compiler) -> Keyed:
    """The key of one unit's verdict over everything that can change it, and the committed inputs changed since."""
    entries, changes = [], []
    for path, committed in sorted(inputs.files.items()):
        working = path in inputs.working or not committed
        here = content.working(path) if working else None
        there = content.committed(path) if committed else None
        # A unit that reads a path only from the last commit has not verified an
        # uncommitted change to it; the round says so.
        if committed and not working and content.working(path) != there:
            changes.append(path)
        entries.append([path, here, there, path in content.tracked])
    body = {
        "declaration": _declaration(unit, catalogue, inputs.products, content, compiler),
        "inputs": entries,
        "selection": selection,
    }
    content_key = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    versions = {name: (tools[name].get("version") if tools[name].get("state") == "present" else None)
                for name in sorted(inputs.tools)}
    key = hashlib.sha256((content_key + json.dumps(versions, sort_keys=True)).encode()).hexdigest()
    return Keyed(key, changes, content_key, versions)


# --- Selection -------------------------------------------------------------------


@dataclasses.dataclass
class Choice:
    """What a round does with one unit, and the plain statement of why."""
    unit: unit_reads.Unit
    run: bool
    reason: str
    key: Optional[str] = None
    passed_at: Optional[datetime.datetime] = None
    committed_changes: List[str] = dataclasses.field(default_factory=list)
    inputs: Optional[unit_reads.Inputs] = None
    tools: List[dict] = dataclasses.field(default_factory=list)
    keyed: Optional["Keyed"] = None


@dataclasses.dataclass
class Selection:
    choices: List[Choice]
    store_problem: str = ""
    dropped: int = 0
    unreadable_declarations: List[dict] = dataclasses.field(default_factory=list)


def _refusal_for(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue) -> Optional[unit_reads.Refused]:
    for refusal in catalogue.refusals:
        if refusal.unit == unit.id:
            return refusal
    return None


def unattached_refusals(catalogue: unit_reads.Catalogue) -> List[dict]:
    """The refusals that name no discovered unit: a declaration file, rule or runner that cannot be read."""
    known = {unit.id for unit in catalogue.units}
    return [refusal.record() for refusal in catalogue.refusals if refusal.unit not in known]


def select(catalogue: unit_reads.Catalogue, tasks: Iterable[str], store: Optional[Store], fresh: bool = False,
           environment: Optional[Dict[str, str]] = None, compiler: Optional[Compiler] = None) -> Selection:
    """Whether each unit the tasks run runs in this round, and why. `store` None with fresh False means
    the store's place could not be found; the reason is then given in the store's stead. `compiler` compiles
    each task once for the round; one using the task runner found on the search path is made when none is given."""
    wanted = set(tasks)
    root = catalogue.root
    resolver = unit_reads.Resolver(catalogue)
    content = Content(root)
    if compiler is None:
        compiler = Compiler(shutil.which("task") or "task", root, catalogue)
    cache: Dict[str, dict] = {}
    selection = Selection([], unreadable_declarations=unattached_refusals(catalogue))
    store_problem = ""
    if store is None:
        store_problem = "the store of recorded passes could not be found"
        selection.store_problem = store_problem
    else:
        try:
            store.open()
        except Unreadable as error:
            store_problem = f"the store of recorded passes cannot be read: {error}"
            selection.store_problem = store_problem
    if fresh and not store_problem:
        store_problem = "the round was asked to disregard the recorded passes"
    try:
        digest: Optional[str] = selection_digest()
        digest_problem = ""
    except Unreadable as error:
        digest, digest_problem = None, str(error)
    for unit in catalogue.units:
        if unit.task not in wanted:
            continue
        if unit.declaration is None:
            refusal = _refusal_for(unit, catalogue)
            reason = (f"its declaration cannot be read ({refusal.entry}: {refusal.reason}), so what it reads is "
                      "unknown and it runs in every round until that is corrected") if refusal else (
                "it declares nothing it reads, so it runs in every round")
            selection.choices.append(Choice(unit, True, reason))
            continue
        try:
            inputs = resolver.unit(unit)
        except unit_reads.Refused as refusal:
            selection.choices.append(Choice(unit, True, f"its declaration is refused ({refusal.entry}: "
                                            f"{refusal.reason}), so what it reads is unknown and it runs in every "
                                            "round until that is corrected"))
            continue
        tools = [unit_reads.tool_version(name, root, environment, cache) for name in sorted(inputs.tools)]
        if digest is None:
            selection.choices.append(Choice(unit, True, f"the selection code cannot be read ({digest_problem}), "
                                            "so whether it changed cannot be told", inputs=inputs, tools=tools))
            continue
        try:
            keyed = unit_key(unit, inputs, catalogue, content, digest, {tool["name"]: tool for tool in tools},
                             compiler)
        except Unreadable as error:
            selection.choices.append(Choice(unit, True, f"what it reads or how it is run cannot be read ({error}), "
                                            "so whether it changed cannot be told", inputs=inputs, tools=tools))
            continue
        choice = Choice(unit, True, "", keyed.key, None, keyed.committed_changes, inputs, tools, keyed)
        if store_problem:
            choice.reason = store_problem
        else:
            try:
                if keyed.absent:
                    found = store.matching(keyed.content, {name: version for name, version in keyed.tools.items()
                                                           if version is not None})
                else:
                    found = store.lookup(keyed.key)
            except Unreadable as error:
                found = None
                choice.reason = f"its recorded pass cannot be read ({error})"
            if found is not None:
                age = store.clock() - found.passed_at
                if age <= AGE_LIMIT:
                    choice.run, choice.passed_at = False, found.passed_at
                    choice.reason = (f"a pass at {stamp(found.passed_at)} is recorded for exactly the content it "
                                     "reads now, and a pass is reused for seven days")
                    if keyed.absent:
                        choice.reason += (" (" + ", ".join(f"{name}, missing here, was at {found.tools.get(name)}"
                                                           for name in keyed.absent) + " when it passed)")
                else:
                    choice.reason = (f"the pass recorded for the content it reads now, at {stamp(found.passed_at)}, "
                                     f"is older than the seven-day limit ({age.days} days)")
            elif not choice.reason:
                choice.reason = "no pass is recorded for the content it reads now" + (
                    f" with the tools this machine has ({', '.join(keyed.absent)} missing)" if keyed.absent else "")
        selection.choices.append(choice)
    if store is not None and not selection.store_problem:
        try:
            selection.dropped = store.prune()
        except Unreadable as error:
            selection.store_problem = f"the store of recorded passes cannot be pruned: {error}"
    return selection


def current_key(choice: Choice, catalogue: unit_reads.Catalogue, compiler: Compiler) -> Optional[str]:
    """The key of a chosen unit as the working tree holds its inputs now, re-read from disk; None when it
    cannot be read. A round compares it with the key the selection computed before the unit ran."""
    if choice.keyed is None or choice.inputs is None:
        return None
    try:
        inputs = unit_reads.Resolver(catalogue).unit(choice.unit)
        tools = {tool["name"]: tool for tool in choice.tools}
        return unit_key(choice.unit, inputs, catalogue, Content(catalogue.root), selection_digest(), tools,
                        compiler).key
    except (Unreadable, unit_reads.Refused):
        return None


def _text(selection: Selection) -> str:
    lines = []
    if selection.store_problem:
        lines.append(f"STORE | {selection.store_problem}")
    for refusal in selection.unreadable_declarations:
        lines.append(f"REFUSED | {refusal['unit']} | {refusal['entry']} | {refusal['reason']}")
    for choice in selection.choices:
        lines.append(f"{'RUN' if choice.run else 'SKIP'} | {choice.unit.id} | {choice.reason}")
    lines.append(f"{sum(c.run for c in selection.choices)} unit(s) would run, "
                 f"{sum(not c.run for c in selection.choices)} would be skipped")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the repository root (default: here)")
    parser.add_argument("--fresh", action="store_true", help="disregard the recorded passes")
    parser.add_argument("--task", default=shutil.which("task") or "task", help="the task runner (default: on the path)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("tasks", nargs="*", help="the tasks whose units are judged (default: every unit's)")
    arguments = parser.parse_args(argv)
    catalogue = unit_reads.discover(arguments.root)
    tasks = arguments.tasks or sorted({unit.task for unit in catalogue.units if unit.task})
    try:
        store: Optional[Store] = Store(store_folder(catalogue.root))
    except Unreadable:
        store = None
    selection = select(catalogue, tasks, store, arguments.fresh,
                       compiler=Compiler(arguments.task, catalogue.root, catalogue))
    if arguments.format == "json":
        json.dump({"store_problem": selection.store_problem,
                   "refused": selection.unreadable_declarations,
                   "units": [{"id": c.unit.id, "run": c.run, "reason": c.reason, "key": c.key,
                              "passed_at": stamp(c.passed_at) if c.passed_at else None,
                              "committed_changes": c.committed_changes} for c in selection.choices]},
                  sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        print(_text(selection))
    return 0


if __name__ == "__main__":
    sys.exit(main())
