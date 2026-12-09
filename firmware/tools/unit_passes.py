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
import subprocess
import sys
import tempfile
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_reads  # noqa: E402

#: How long a recorded pass is reused.
AGE_LIMIT = datetime.timedelta(days=7)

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
        """Drop the records past the age limit; how many were dropped. Unreadable when the store cannot be read."""
        self.open()
        if not os.path.isdir(self.folder):
            return 0
        names = os.listdir(self.folder)
        dropped = 0
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                record = self._read(os.path.join(self.folder, name))
            except Unreadable:
                continue
            if self.clock() - record.passed_at > AGE_LIMIT:
                try:
                    os.remove(os.path.join(self.folder, name))
                    dropped += 1
                except FileNotFoundError:
                    pass
                except OSError as error:
                    raise Unreadable(f"a record past the age limit, {name}, cannot be removed "
                                     f"({error.strerror or error})") from None
        return dropped

    @staticmethod
    def _read(path: str) -> Pass:
        try:
            with open(path, encoding="utf-8") as handle:
                value = json.load(handle)
            return Pass(str(value["unit"]), str(value["key"]), parse_stamp(value["passed_at"]),
                        value.get("seconds"), value.get("content"), dict(value.get("tools") or {}))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Unreadable(f"the record {os.path.basename(path)} cannot be read "
                             f"({error.__class__.__name__}: {error})") from None

    def lookup(self, key: str) -> Optional[Pass]:
        """The pass recorded for a key, whatever its age, or None; Unreadable when its record cannot be read."""
        path = self._path(key)
        if not os.path.lexists(path):
            return None
        return self._read(path)

    def matching(self, content: str, present: Dict[str, Optional[str]]) -> Optional[Pass]:
        """The newest pass recorded for a content key whose tools agree with every tool present here."""
        best: Optional[Pass] = None
        try:
            names = os.listdir(self.folder) if os.path.isdir(self.folder) else []
        except OSError as error:
            raise Unreadable(f"the store {self.folder} cannot be listed ({error.strerror or error})") from None
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                found = self._read(os.path.join(self.folder, name))
            except Unreadable:
                continue
            if found.content == content and all(found.tools.get(tool) == version for tool, version in present.items()):
                if best is None or found.passed_at > best.passed_at:
                    best = found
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


_SCRIPT = re.compile(r"[^\s\"'=]+\.py\b")
_VARIABLE = re.compile(r"\{\{\s*\.(\w+)\s*\}\}")
_LEADING_CD = re.compile(r"^\s*cd\s+(\S+)\s*&&")


def _scope_variables(task: dict, root: str) -> Dict[str, object]:
    """The variables a task's commands can name, the task's own over its file's over the root file's, with the
    two folder variables the task runner fills in."""
    scope = task.get("scope") or {}
    found: Dict[str, object] = {}
    for layer in ((scope.get("root") or {}).get("vars") or {}, scope.get("vars") or {}, task.get("vars") or {}):
        found.update({str(key): value for key, value in layer.items()})
    found.update(ROOT_DIR=root, TASKFILE_DIR=root)
    return found


def _render(text: str, variables: Dict[str, object], used: Optional[Set[str]] = None, depth: int = 0) -> str:
    """The text with each plain variable it names filled in, those it cannot fill left written as they are."""
    def fill(match: re.Match) -> str:
        value = variables.get(match.group(1))
        if not isinstance(value, str) or depth > 8:
            return match.group(0)
        if used is not None:
            used.add(match.group(1))
        return _render(value, variables, used, depth + 1)
    return _VARIABLE.sub(fill, text)


def _command_scripts(command: str, folder: str, variables: Dict[str, object], root: str) -> List[str]:
    """The Python scripts one command starts, as repository paths of files that exist; Unreadable when a script
    word cannot be resolved to one, since the unit would then run something the key does not hold."""
    rendered = _render(command, variables)
    start = os.path.normpath(os.path.join(root, folder))
    leading = _LEADING_CD.match(rendered)
    if leading:
        start = os.path.normpath(os.path.join(start, leading.group(1)))
    found = []
    for word in _SCRIPT.findall(rendered):
        path = None
        if "{{" not in word:
            for base in (start, root):
                candidate = os.path.normpath(os.path.join(base, word))
                if os.path.isfile(candidate) and os.path.commonpath([root, candidate]) == root:
                    path = os.path.relpath(candidate, root).replace(os.sep, "/")
                    break
        if path is None:
            raise Unreadable(f"the script {word} that the command `{command}` starts cannot be resolved to a "
                             "file of the repository")
        if path not in found:
            found.append(path)
    return found


def _run_commands(unit: unit_reads.Unit, task: dict, runner: Optional[unit_reads.Runner]) -> List[str]:
    """The commands of the task that run this unit: its own command, the one command a command runner adds
    words to, or all of the task's commands when the task is what runs."""
    commands = list(task.get("cmds") or [])
    if runner is not None and runner.run == "own-command" or runner is None and unit.command:
        return [unit.command] if unit.command in commands else commands
    if runner is not None and runner.run == "command":
        return [command for command in commands if runner.command and runner.command in command] or commands
    return commands


def _task_entry(unit: unit_reads.Unit, name: str, catalogue: unit_reads.Catalogue, content: "Content",
                runner: Optional[unit_reads.Runner]) -> Optional[dict]:
    """What one task contributes to how a unit runs: its folder, the commands that run the unit, the
    environment, the variables those name and the scripts they start with the modules those import."""
    task = catalogue.tasks.get(name)
    if not task:
        return None
    commands = _run_commands(unit, task, runner)
    variables = _scope_variables(task, catalogue.root)
    used: Set[str] = set()
    texts = [str(task.get("dir") or "")] + commands + [str(value) for value in (task.get("env") or {}).values()]
    folder = _render(str(task.get("dir") or ""), variables, used)
    folder = os.path.relpath(folder, catalogue.root) if os.path.isabs(folder) else folder
    for text in texts:
        _render(text, variables, used)
    scripts = sorted({path for command in commands
                      for path in _command_scripts(command, folder, variables, catalogue.root)})
    if scripts:
        scripts = sorted(set(scripts) | set(unit_reads.import_closure(scripts, catalogue.root)))
    return {"file": task.get("file"), "dir": task.get("dir"), "cmds": commands, "env": task.get("env") or {},
            "deps": task.get("deps") or [], "vars": {key: variables[key] for key in sorted(used) if key in variables
                                                      and key not in ("ROOT_DIR", "TASKFILE_DIR")},
            "scripts": [[path, content.working(path)] for path in scripts]}


def _execution(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue, content: "Content") -> dict:
    """Everything that decides how the round runs a unit besides what the unit reads: the runner its kind
    declares and the part of the task it is run by that runs it."""
    runner = catalogue.runner(unit)
    names = [unit.task] + ([runner.task] if runner is not None else [])
    return {"runner": dataclasses.asdict(runner) if runner is not None else None,
            "tasks": {name: _task_entry(unit, name, catalogue, content, runner)
                      for name in dict.fromkeys(name for name in names if name)}}


def _declaration(unit: unit_reads.Unit, catalogue: unit_reads.Catalogue, products: Sequence[str],
                 content: "Content") -> dict:
    own = dataclasses.asdict(unit.declaration) if unit.declaration else None
    by_name = {candidate.id: candidate for candidate in catalogue.units}
    return {
        # How the round runs this unit and each product it builds first.
        "execution": {name: _execution(candidate, catalogue, content)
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
             selection: str, tools: Dict[str, dict]) -> Keyed:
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
        "declaration": _declaration(unit, catalogue, inputs.products, content),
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
           environment: Optional[Dict[str, str]] = None) -> Selection:
    """Whether each unit the tasks run runs in this round, and why. `store` None with fresh False means
    the store's place could not be found; the reason is then given in the store's stead."""
    wanted = set(tasks)
    root = catalogue.root
    resolver = unit_reads.Resolver(catalogue)
    content = Content(root)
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
            keyed = unit_key(unit, inputs, catalogue, content, digest, {tool["name"]: tool for tool in tools})
        except Unreadable as error:
            selection.choices.append(Choice(unit, True, f"the content it reads cannot be read ({error}), so "
                                            "whether it changed cannot be told", inputs=inputs, tools=tools))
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
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("tasks", nargs="*", help="the tasks whose units are judged (default: every unit's)")
    arguments = parser.parse_args(argv)
    catalogue = unit_reads.discover(arguments.root)
    tasks = arguments.tasks or sorted({unit.task for unit in catalogue.units if unit.task})
    try:
        store: Optional[Store] = Store(store_folder(catalogue.root))
    except Unreadable:
        store = None
    selection = select(catalogue, tasks, store, arguments.fresh)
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
