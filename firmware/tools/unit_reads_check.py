#!/usr/bin/env python3
"""Judge every verification unit's declaration against what the complete verification saw it read.

The build round runs only the units whose declared inputs changed, which is safe
only while each declaration is the whole of what its unit reads. The complete
verification runs every unit anyway, so it observes them as it does
(unit_observe) and this judges what it saw, last of its gates:

- Each Python unit's reads: the files it opened, the folders it listed and the
  repository paths it passed to the processes it started. A repository file read
  outside the unit's inputs fails, naming the unit and the file; a folder listed
  fails unless a declared folder or glob covers it or every file in it is an
  input. Reads outside the repository, of the interpreter and installed packages,
  of files git does not track (build output, caches) and of the temporary folders a
  unit creates are not judged. A Python script the repository tracks that a unit
  starts, directly or through another process, is the unit's own code: its reads
  are observed into the unit's record and judged as the unit's. Reads made inside
  any other tool a unit starts are not observed; the arguments it passes the tool,
  the program's own path among them, are. A repository script a unit starts
  where it cannot be observed (the hook or the observation variables left out of
  its environment, or -I, -E or -S) fails, naming the script and why, unless the
  interpreter is a tool's own (KiCad's Python) and the unit declares that tool.
- Each build, including the builds the emulation suite consumes, against the
  compiler's own dependency output: a repository file a translation unit depended
  on outside the build's inputs fails, naming the build and the file.
- A repository file the board check's one process read, outside the union of what the designs it checks declare,
  fails as a unit does; so does a product build's read outside that product's declared inputs, each build being
  observed into a log of its own named for the product.
- A declared unit whose task is not among the complete verification's gates fails, naming the unit and the task,
  unless the gate was left out on purpose (the verification records those as it starts); a gate left out
  skips its units silently. So does a unit a task that ran was asked to leave out
  by a selection of its own (the case runner's --only, which records each).
- A unit with no declaration fails, naming it; so does a declaration the reader
  refuses, and so does a declared unit of a kind the judge has no way to hold to
  what it reads, naming the kind.
- A check that observed nothing does not pass: discovery that finds no unit fails,
  and so does a unit whose task ran but whose observation records no read at all,
  or which was not observed, and a build whose task ran that left no dependency
  output.

It records each unit's measured duration, and each product's, in a durations file
(DURATIONS_FILE in the observation folder, or --durations), which the nightly
publishes as an artifact of its run under the fixed name DURATIONS_ARTIFACT, so a
reader looks it up by run id. The same file lists every unit whose own tests took
under ten seconds but whose run, setup included, took more than thirty
(slow_with_fast_tests), the units whose setup, not their checks, costs the time.

The observation folder is the one the complete verification names in
UNIT_OBSERVE_DIR (verify_gate), with the gates that ran in gates.jsonl. Run on its
own, with no such folder, it fails, since it would have nothing to judge.

Usage: unit_reads_check.py [--root DIR] [--observations DIR] [--durations FILE] [--format text|json]
Exit status: 0 when every unit passes, 1 when one fails or nothing was observed.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shlex
import subprocess
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_observe  # noqa: E402
import unit_products  # noqa: E402
import unit_reads  # noqa: E402

#: The name the nightly publishes the durations file under, as an artifact of its run.
DURATIONS_ARTIFACT = "unit-durations"
#: A unit whose own tests take less than this many seconds but whose run, setup included, takes more than
#: SLOW_RUN_SECONDS is slow for what it checks: its setup is what costs, and the record lists it.
FAST_TESTS_SECONDS = 10.0
SLOW_RUN_SECONDS = 30.0
#: The durations file's name in the observation folder.
DURATIONS_FILE = "unit-durations.json"
#: The file the complete verification lists the gates it ran in, one JSON object a line.
GATES_FILE = "gates.jsonl"

#: The kinds of unit whose reads are observed: a Python process of its own.
OBSERVED_KINDS = ("test-module", "check", "document-check", "frozen-pass", "viewer-test")
#: The kinds judged against the compiler's dependency output.
BUILD_KINDS = ("build",)
#: The kinds one process checks all of together: a single script log of the task's command, judged against
#: the union of the inputs of every unit of the kind that the task covers.
GROUP_KINDS = ("design", "host-run", "suite")
#: The kinds a group's one process runs a part of and observes into a log of the unit's own (unit_observe.observe_into):
#: judged against the unit's own declaration, and counted in the union its group's process is judged against.
IN_PROCESS_KINDS = ("orphans",)
#: Every kind the judge holds to what it reads. A declared unit of any other kind fails, naming its kind, so a kind
#: added later is never passed by being left out of the lists above.
JUDGED_KINDS = OBSERVED_KINDS + BUILD_KINDS + GROUP_KINDS + IN_PROCESS_KINDS

#: The variables a task's commands are written with that name a folder of the repository.
TASK_FOLDERS = {"ROOT_DIR": "", "FW_DIR": "firmware", "HW_DIR": "hardware"}


def tracked_files(root: str) -> Set[str]:
    """The files git tracks; a file it does not track is not a repository file the judge holds a unit to."""
    try:
        done = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, text=True, check=False)
    except OSError:
        done = None
    if done is not None and done.returncode == 0:
        return {path for path in done.stdout.split("\0") if path}
    return set(unit_reads.Files(root).working)


def read_log(path: str) -> Tuple[dict, List[dict]]:
    header, events = {}, []
    try:
        with open(path, encoding="utf-8") as handle:
            for number, line in enumerate(handle):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if number == 0 and "kind" in record:
                    header = record
                else:
                    events.append(record)
    except OSError:
        pass
    return header, events


# --- Coverage ----------------------------------------------------------------------


class Tracked(set):
    """The files git tracks, with each folder's own files and every folder holding one, worked out once."""

    def __init__(self, files: Iterable[str]):
        super().__init__(files)
        self.direct: Dict[str, List[str]] = {}
        self.folders: Set[str] = {""}
        for path in self:
            folder = os.path.dirname(path)
            self.direct.setdefault(folder, []).append(path)
            while folder and folder not in self.folders:
                self.folders.add(folder)
                folder = os.path.dirname(folder)


class Coverage:
    """What one unit may read: its inputs, and the folders and globs it declared."""

    def __init__(self, inputs: Iterable[str], entries: Iterable[str], tracked: Set[str],
                 tools: Iterable[str] = ()):
        self.inputs = set(inputs)
        self.tools = set(tools)
        self.folders = [entry for entry in entries if entry.endswith("/") and not unit_reads.is_glob(entry)]
        self.globs = [entry for entry in entries if unit_reads.is_glob(entry)]
        self.tracked = tracked if isinstance(tracked, Tracked) else Tracked(tracked)
        self._seen: Dict[str, bool] = {}

    def file(self, path: str) -> bool:
        return path in self.inputs

    def folder(self, folder: str) -> bool:
        """Whether listing a repository folder ("" for the top) stays within what the unit declared."""
        if folder not in self._seen:
            self._seen[folder] = self._folder(folder)
        return self._seen[folder]

    def _folder(self, folder: str) -> bool:
        prefix = folder + "/" if folder else ""
        if any(prefix.startswith(entry) for entry in self.folders):
            return True
        parts = folder.split("/") if folder else []
        # A glob names the files directly in its own directory (a "**" taking any depth): listing that folder is
        # within it, and listing a folder above it, which a file added there would change, is not.
        for entry in self.globs:
            if _directory_matches(entry.rstrip("/").split("/")[:-1], parts):
                return True
        direct = self.tracked.direct.get(folder, [])
        return bool(direct) and all(path in self.inputs for path in direct)


def _directory_matches(patterns: List[str], parts: List[str]) -> bool:
    """Whether a folder's components are exactly a glob's directory components, "**" standing for any number of them."""
    if not patterns:
        return not parts
    head, rest = patterns[0], patterns[1:]
    if head == "**":
        return any(_directory_matches(rest, parts[skipped:]) for skipped in range(len(parts) + 1))
    return bool(parts) and bool(unit_reads.glob_pattern(head).match(parts[0])) and _directory_matches(rest, parts[1:])


def _relative(path: str, root: str) -> Optional[str]:
    path = os.path.normpath(path)
    if path == root:
        return ""
    if not path.startswith(root + os.sep):
        return None
    return os.path.relpath(path, root).replace(os.sep, "/")


def _holds_tracked(folder: str, tracked: Set[str]) -> bool:
    if isinstance(tracked, Tracked):
        return folder in tracked.folders
    prefix = folder + "/" if folder else ""
    return any(path.startswith(prefix) for path in tracked)


def _candidates(argument: str, cwd: str, root: str, revisions: bool = False) -> List[Tuple[str, bool]]:
    """The repository paths one process argument may name: (absolute path, named from the top of the repository).
    Only git, for which revisions is set, reads a path out of a revision:path argument; any other program's
    colon, such as a task name's, names no path."""
    found = []
    pieces = {argument}
    if "=" in argument:
        pieces.add(argument.split("=", 1)[1])
    for piece in list(pieces):
        revision = re.match(r"^(?:HEAD|[0-9a-f]{7,40}|[A-Za-z0-9_./-]+)?:(?!/)(.+)$", piece)
        if revisions and revision and not os.path.isabs(piece):
            found.append((os.path.join(root, revision.group(1)), True))
        found.append((piece if os.path.isabs(piece) else os.path.join(cwd, piece), False))
    return found


SHELLS = ("sh", "bash", "dash", "zsh", "ksh")


def _substitutions(command: str) -> Tuple[str, List[str]]:
    """A shell string with each command substitution, `$(...)` (nested ones whole) and backticks, taken out and
    returned as strings of their own, which a shell runs as commands before the rest."""
    inner: List[str] = []
    kept, index = [], 0
    while index < len(command):
        if command.startswith("$(", index):
            depth, end = 1, index + 2
            while end < len(command) and depth:
                depth += {"(": 1, ")": -1}.get(command[end], 0)
                end += 1
            inner.append(command[index + 2:end - 1 if depth == 0 else end])
            kept.append(" ")
            index = end
        elif command[index] == "`":
            end = command.find("`", index + 1)
            end = len(command) if end < 0 else end
            inner.append(command[index + 1:end])
            kept.append(" ")
            index = end + 1
        else:
            kept.append(command[index])
            index += 1
    return "".join(kept), inner


def _shell_words(command: str) -> List[str]:
    """The words of a shell command string, its operators and redirections split off as words of their own, so
    `cat a > b` and `cat a >b` name a and b alike, and the words of each command substitution in it; an
    unbalanced quote splits on white space."""
    rest, inner = _substitutions(command)
    lexer = shlex.shlex(rest, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:
        words = rest.split()
    for text in inner:
        words += _shell_words(text)
    return words


def _words(argv: Sequence[str]) -> List[str]:
    """The words of a process's command line that may each name a path: its arguments, and, for a shell given a
    command string with -c, directly or through env, the words of that string (a shell inside it too, and its
    command substitutions), which are the arguments of the processes the shell starts."""
    if argv and os.path.basename(argv[0]) == "env":
        start = 1
        while start < len(argv):
            argument = argv[start]
            if argument in ("-S", "--split-string") and start + 1 < len(argv):
                return list(argv[:start + 1]) + _words(_shell_words(argv[start + 1]) + list(argv[start + 2:]))
            if argument in ("-u", "--unset", "-C", "--chdir") and start + 1 < len(argv):
                start += 2
            elif argument.startswith("-") or "=" in argument:
                start += 1
            else:
                break
        return list(argv[:start]) + _words(argv[start:])
    if argv and os.path.basename(argv[0]) in SHELLS:
        for index, argument in enumerate(argv[1:], 1):
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", argument) and index + 1 < len(argv):
                return list(argv[:index]) + _words(_shell_words(argv[index + 1])) + list(argv[index + 2:])
    return list(argv)


def interpret_events(events: List[dict], root: str, tracked: Set[str]) -> List[Tuple[str, str, str, str]]:
    """What a unit's observed events say it read, as (what, repository path, how, tool).

    The one reading of the events, shared by the judge, which holds each to the unit's inputs, and by the replay of
    merged pull requests, which asks which units read a changed file. what is "file" (a tracked file opened or passed
    to a process), "folder" (a folder holding tracked files listed, or passed to a process: its direct entries are
    what was read, not what lies below) or "unobserved" (a tracked script started out of the observer's sight, tool
    naming the tool whose own interpreter that is, if any). The observation hook's own files and folder are how a
    unit is watched, not something it declares, and are left out.
    """
    tracked = tracked if isinstance(tracked, Tracked) else Tracked(tracked)
    hook = _relative(unit_observe.HOOK_DIR, root)
    found: List[Tuple[str, str, str, str]] = []

    def hooks_own(relative: str) -> bool:
        return hook is not None and relative.startswith(hook + "/")

    def folder(relative: str, how: str) -> None:
        if relative == "" or relative == hook or not _holds_tracked(relative, tracked):
            return
        found.append(("folder", relative, how, ""))

    for event in events:
        if "open" in event:
            relative = _relative(event["open"], root)
            if relative in tracked and not hooks_own(relative):
                found.append(("file", relative, "opened", ""))
        elif "list" in event:
            relative = _relative(event["list"], root)
            if relative is not None:
                folder(relative, "listed")
        elif "unobserved" in event:
            script, why, tool = event["unobserved"]
            relative = _relative(script, root)
            if relative in tracked:
                found.append(("unobserved", relative, f"started out of the observer's sight: {why}", tool or ""))
        elif "spawn" in event:
            cwd, *argv = event["spawn"]
            git = bool(argv) and os.path.basename(argv[0]) == "git"
            how = f"passed to {os.path.basename(argv[0]) if argv else 'a process'}"
            for argument in _words(argv):
                for path, _top in _candidates(argument, cwd, root, git):
                    relative = _relative(path, root)
                    if relative is None:
                        continue
                    if relative in tracked:
                        if not hooks_own(relative):
                            found.append(("file", relative, how, ""))
                        break
                    if os.path.isdir(path):
                        folder(relative, how)
                        break
    return found


def judge_events(unit: str, events: List[dict], coverage: Coverage, root: str) -> List[dict]:
    """The reads outside a unit's inputs, each {"unit", "what", "path", "how"}."""
    failures: Dict[Tuple[str, str], dict] = {}

    def fail(what: str, path: str, how: str) -> None:
        failures.setdefault((what, path), {"unit": unit, "what": what, "path": path, "how": how})

    for what, relative, how, tool in interpret_events(events, root, coverage.tracked):
        if what == "file":
            if not coverage.file(relative):
                fail("file", relative, how)
        elif what == "folder":
            if not coverage.folder(relative):
                fail("folder", relative + "/", how)
        elif not (tool and tool in coverage.tools):
            fail("unobserved", relative, how)
    return list(failures.values())


def has_reads(events: List[dict]) -> bool:
    return any(key in event for event in events for key in ("open", "list", "spawn"))


# --- Builds ------------------------------------------------------------------------


def dependency_paths(folder: str) -> List[Tuple[str, str]]:
    """Every (dependency file, path) the compiler's dependency output in a build folder names, paths absolute.

    A relative path is read from the project folder the build ran in, the folder
    holding .pio, which is where the build system starts the compiler.
    """
    project = folder
    marker = os.sep + ".pio" + os.sep
    if marker in folder + os.sep:
        project = (folder + os.sep).split(marker, 1)[0]
    found = []
    for name in glob.glob(os.path.join(folder, "**", "*.d"), recursive=True):
        try:
            with open(name, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        text = text.replace("\\\n", " ")
        for line in text.splitlines():
            target, separator, rest = line.partition(": ")
            if not separator:
                if line.rstrip().endswith(":"):
                    continue
                target, separator, rest = line.partition(":")
            for token in re.split(r"(?<!\\)\s+", rest.strip()):
                token = token.replace("\\ ", " ")
                if token:
                    found.append((name, os.path.normpath(token if os.path.isabs(token) else os.path.join(project, token))))
    return found


def judge_build(unit: str, folder: str, coverage: Coverage, root: str) -> Tuple[List[dict], bool]:
    """The dependencies outside a build's inputs, and whether the folder held any dependency output."""
    paths = dependency_paths(folder)
    failures = {}
    for _name, path in paths:
        relative = _relative(path, root)
        if relative is not None and relative in coverage.tracked and not coverage.file(relative):
            failures.setdefault(relative, {"unit": unit, "what": "file", "path": relative,
                                           "how": "a dependency in the compiler's output"})
    return list(failures.values()), bool(paths)


# --- Matching a script's command to a unit ------------------------------------------


def _render(text: str, root: str) -> str:
    """A task's text with the folder variables written as the task file defines them: the root
    absolute, the others relative to it."""
    for name, folder in TASK_FOLDERS.items():
        text = text.replace("{{." + name + "}}", folder or root)
    return text


def _command_tokens(command: str) -> List[str]:
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
        tokens.pop(0)
    return [token for token in tokens if not re.match(r"^\d?>&?\d?$|^\d>&\d$", token)]


def command_matches(command: str, task_dir: Optional[str], argv: Sequence[str], cwd: str, root: str) -> bool:
    """Whether a process started with argv in cwd is the Python command a task runs."""
    tokens = _command_tokens(_render(command, root))
    folder = _render(task_dir or "{{.ROOT_DIR}}", root)
    folder = folder if os.path.isabs(folder) else os.path.join(root, folder)
    # A command that changes folder first, as `cd firmware && python3 tools/run.py`, runs its script from there.
    while len(tokens) > 3 and tokens[0] == "cd" and tokens[2] == "&&":
        folder = os.path.normpath(os.path.join(folder, tokens[1]))
        tokens = tokens[3:]
    if len(tokens) < 2 or not re.match(r"^python3?$", os.path.basename(tokens[0])):
        return False
    script = os.path.normpath(os.path.join(folder, tokens[1]))
    observed = list(argv[1:])
    while observed and observed[0].startswith("-") and observed[0] not in ("-m", "-c"):
        observed.pop(0)
    if not observed or os.path.normpath(os.path.join(cwd, observed[0])) != script:
        return False
    return _arguments_match(tokens[2:], observed[1:])


def _arguments_match(expected: List[str], observed: List[str]) -> bool:
    if not expected:
        return not observed
    head, rest = expected[0], expected[1:]
    if head == "{{.CLI_ARGS}}":
        return any(_arguments_match(rest, observed[index:]) for index in range(len(observed) + 1))
    if not observed:
        return False
    if "{{" in head or head == observed[0]:
        return _arguments_match(rest, observed[1:])
    return False


def build_environment(argv: Sequence[str]) -> Optional[str]:
    """The environment a build system's process was asked to build, from `run -e ENV`."""
    for index, part in enumerate(argv[:-2]):
        if part == "run" and argv[index + 1] in ("-e", "--environment"):
            return argv[index + 2]
    return None


# --- The judgement ----------------------------------------------------------------


def gates_ran(folder: str) -> Dict[str, int]:
    return {str(record.get("gate")): int(record.get("status", 1))
            for record in _lines(os.path.join(folder, GATES_FILE)) if not record.get("left_out")}


def gates_left_out(folder: str) -> Set[str]:
    """The declared gates the verification was asked to leave out, which it records as it starts."""
    return {str(record.get("gate")) for record in _lines(os.path.join(folder, GATES_FILE)) if record.get("left_out")}


class Collected:
    """The observed events of a complete verification, filed under the unit or process each belongs to."""

    def __init__(self):
        self.events: Dict[str, List[dict]] = {}
        self.launchers: Dict[str, Set[str]] = {}
        self.group_kinds: Dict[str, str] = {}
        self.group_tasks: List[str] = []


def collect_events(root: str, folder: str, catalogue, durations: Dict[str, float]) -> Collected:
    """File every observation log in a folder under what it observed, as the judge and the replay both read them.

    A unit's own log is filed under the unit; a script's log under the unit whose command it ran, else under its
    task's one process for a group kind, else, when a task runs its test modules through a launcher of their own,
    under that launcher. Each build's and unit's measured seconds are added to durations."""
    found = Collected()
    events = found.events
    for path in sorted(glob.glob(os.path.join(folder, "units", "*.jsonl"))):
        header, recorded = read_log(path)
        unit = header.get("unit") or ""
        relative = _relative(unit, root) if os.path.isabs(unit) else unit
        events.setdefault(relative or unit, []).extend(recorded)
    by_command = [unit for unit in catalogue.units if unit.command and unit.kind in OBSERVED_KINDS]
    group_kinds = found.group_kinds
    for unit in catalogue.units:
        if unit.kind in GROUP_KINDS and unit.task:
            group_kinds.setdefault(unit.task, unit.kind)
    found.group_tasks = group_tasks = sorted(group_kinds)
    launchers = found.launchers
    for path in sorted(glob.glob(os.path.join(folder, "scripts", "*.jsonl"))):
        header, recorded = read_log(path)
        argv, cwd = header.get("argv") or [], header.get("cwd") or root
        seconds = next((record["seconds"] for record in recorded if "seconds" in record), None)
        environment = build_environment(argv)
        if environment is not None and seconds is not None:
            durations[f"build:{environment}"] = durations.get(f"build:{environment}", 0.0) + seconds
            continue
        matched = False
        for unit in by_command:
            if command_matches(unit.command, catalogue.tasks.get(unit.task, {}).get("dir"), argv, cwd, root):
                events.setdefault(unit.id, []).extend(recorded)
                if seconds is not None:
                    durations[unit.id] = durations.get(unit.id, 0.0) + seconds
                matched = True
                break
        if matched:
            continue
        for task in group_tasks:
            definition = catalogue.tasks.get(task, {})
            if any(command_matches(command, definition.get("dir"), argv, cwd, root)
                   for command in definition.get("cmds", [])):
                # A task may run its test modules through a launcher of their own beside the group's one process.
                script = next((word for runner in catalogue.runners
                               if runner.kind == "test-module" and runner.task == task for word in argv
                               if os.path.basename(word) == runner.command), None)
                name = group_name(task, group_kinds[task])
                if script is not None:
                    # The launcher is itself the code every one of its units runs by.
                    name = launcher_name(task)
                    launchers.setdefault(task, set()).add(_relative(os.path.join(cwd, script), root))
                events.setdefault(name, []).extend(recorded)
                break
    return found


def judge(root: str, folder: str) -> dict:
    """The whole verdict, as a mapping; failures empty when every unit passes."""
    root = os.path.abspath(root)
    catalogue = unit_reads.discover(root)
    tracked = Tracked(tracked_files(root))
    resolver = unit_reads.Resolver(catalogue)
    failures: List[dict] = []
    for refusal in catalogue.refusals:
        failures.append({"unit": refusal.unit, "what": "refused", "path": refusal.entry, "how": refusal.reason})

    ran = gates_ran(folder)
    left_out = gates_left_out(folder)
    coverage: Dict[str, Coverage] = {}
    resolved: Dict[str, unit_reads.Inputs] = {}
    for unit in catalogue.units:
        if unit.declaration is None:
            if not any(item["unit"] == unit.id for item in failures):
                failures.append({"unit": unit.id, "what": "undeclared", "path": unit.source,
                                 "how": "the unit declares nothing it reads"})
            continue
        try:
            inputs = resolver.unit(unit)
        except unit_reads.Refused as refusal:
            failures.append({"unit": refusal.unit, "what": "refused", "path": refusal.entry, "how": refusal.reason})
            continue
        coverage[unit.id] = Coverage(inputs.files, inputs.entries, tracked, inputs.tools)
        resolved[unit.id] = inputs

    durations: Dict[str, float] = {}
    test_seconds: Dict[str, float] = {}
    collected = collect_events(root, folder, catalogue, durations)
    events, launchers = collected.events, collected.launchers
    group_tasks = collected.group_tasks
    group_kinds = collected.group_kinds
    for line in _lines(os.path.join(folder, "durations.jsonl")):
        unit = str(line.get("unit", ""))
        relative = _relative(unit, root) if os.path.isabs(unit) else unit
        durations[relative or unit] = durations.get(relative or unit, 0.0) + float(line.get("seconds", 0.0))
        if "test_seconds" in line:
            test_seconds[relative or unit] = test_seconds.get(relative or unit, 0.0) + float(line["test_seconds"])

    unselected = {_relative(str(line.get("unit", "")), root)
                  for line in _lines(os.path.join(folder, unit_observe.LEFT_OUT_FILE))}
    observed_any = False
    for unit in catalogue.units:
        if unit.id not in coverage:
            continue
        if unit.kind not in JUDGED_KINDS or (unit.kind in BUILD_KINDS and not unit.dependencies):
            why = ("it is a build that names no dependency output folder" if unit.kind in BUILD_KINDS
                   else f"no judgement holds a unit of the kind {unit.kind} to what it reads")
            failures.append({"unit": unit.id, "what": "not judged", "path": unit.kind,
                             "how": f"{why}, so its declaration is never compared with its reads"})
            continue
        task_ran = unit.task in ran
        if unit.task and not task_ran and unit.task not in left_out:
            failures.append({"unit": unit.id, "what": "not a gate", "path": unit.task,
                             "how": "its task is not a gate of the complete verification, so the unit is never "
                                    "run observed there, and was not left out on purpose"})
            continue
        if unit.kind in OBSERVED_KINDS + IN_PROCESS_KINDS:
            if unit.id in events:
                observed_any = True
                if not has_reads(events[unit.id]):
                    failures.append({"unit": unit.id, "what": "nothing observed", "path": "",
                                     "how": "the unit's observation records no read at all"})
                    continue
                failures += judge_events(unit.id, events[unit.id], coverage[unit.id], root)
            elif task_ran and unit.id not in unselected:
                failures.append({"unit": unit.id, "what": "not observed", "path": unit.task,
                                 "how": "its task ran in this verification but no observation of the unit was recorded"})
        elif unit.kind in BUILD_KINDS and unit.dependencies:
            found, any_output = judge_build(unit.id, os.path.join(root, unit.dependencies), coverage[unit.id], root)
            if any_output:
                observed_any = True
                failures += found
            elif task_ran:
                failures.append({"unit": unit.id, "what": "nothing observed", "path": unit.dependencies,
                                 "how": "its build ran in this verification but left no compiler dependency output"})
    for task in group_tasks:
        members = [unit for unit in catalogue.units if unit.task == task
                   and unit.kind in GROUP_KINDS + IN_PROCESS_KINDS and unit.id in coverage]
        if not members or task not in ran:
            continue
        name = group_name(task, group_kinds[task])
        files = set().union(*(resolved[unit.id].files for unit in members))
        entries = [entry for unit in members for entry in resolved[unit.id].entries]
        tools = set().union(*(resolved[unit.id].tools for unit in members))
        if name in events and has_reads(events[name]):
            observed_any = True
            failures += judge_events(name, events[name], Coverage(files, entries, tracked, tools), root)
        else:
            failures.append({"unit": name, "what": "not observed", "path": task,
                             "how": "its task ran in this verification but no observation of its process was recorded"})
    for task in group_tasks:
        name = launcher_name(task)
        members = [unit for unit in catalogue.units if unit.task == task and unit.kind == "test-module"
                   and unit.id in coverage]
        if name in events:
            files = launchers[task].union(*(resolved[unit.id].files for unit in members))
            entries = [entry for unit in members for entry in resolved[unit.id].entries]
            failures += judge_events(name, events[name], Coverage(files, entries, tracked), root)
    consumers = product_consumers(catalogue)
    for name, product in sorted(catalogue.products.items()):
        if product.build:
            log = events.get(unit_products.PRODUCT_UNIT + name)
            if log is not None and has_reads(log):
                observed_any = True
                try:
                    inputs = resolver.product(name, f"product {name}")
                except unit_reads.Refused:
                    inputs = None
                if inputs is not None:
                    failures += judge_events(f"product {name}", log,
                                             Coverage(inputs.files, inputs.entries, tracked, inputs.tools), root)
            elif any(task in ran for task in consumers.get(name, ())):
                failures.append({"unit": f"product {name}", "what": "not observed", "path": name,
                                 "how": "a task that consumes it ran in this verification but no observation of its "
                                        "build was recorded"})
        if not product.dependencies:
            continue
        folder_path = os.path.join(root, product.dependencies)
        consumed = any(task in ran for task in consumers.get(name, ()))
        try:
            inputs = resolver.product(name, f"product {name}")
        except unit_reads.Refused:
            continue
        found, any_output = (judge_build(f"product {name}", folder_path, Coverage(inputs.files, inputs.entries, tracked), root)
                             if os.path.isdir(folder_path) else ([], False))
        observed_any = observed_any or any_output
        failures += found
        if not any_output and consumed:
            failures.append({"unit": f"product {name}", "what": "nothing observed", "path": product.dependencies,
                             "how": "a task that consumes it ran in this verification but its build left no "
                                    "compiler dependency output"})

    if not catalogue.units:
        failures.append({"unit": "(discovery)", "what": "nothing observed", "path": "",
                         "how": "discovery found no verification unit"})
    elif not observed_any:
        failures.append({"unit": "(observation)", "what": "nothing observed", "path": folder,
                         "how": "no unit's reads were observed in this verification, so nothing was judged"})

    units = {unit.id: round(durations[unit.id], 3) for unit in catalogue.units if unit.id in durations}
    products = {name: round(durations[f"product:{name}"], 3) for name in catalogue.products
                if f"product:{name}" in durations}
    record = {
        "artifact": DURATIONS_ARTIFACT,
        "units": units,
        "products": products,
        "slow_with_fast_tests": sorted(
            name for name in units
            if name in test_seconds and test_seconds[name] < FAST_TESTS_SECONDS and units[name] > SLOW_RUN_SECONDS),
        "not_measured": sorted(unit.id for unit in catalogue.units if unit.id not in durations),
    }
    return {"failures": failures, "durations": record, "gates": ran, "units": len(catalogue.units)}


def group_name(task: str, kind: str = "design") -> str:
    """What the one process a task runs over every unit of a group kind is called in the verdict."""
    what = "host executable" if kind == "host-run" else kind
    return f"{task} (every {what} in one process)"


def launcher_name(task: str) -> str:
    return f"{task} (the test modules' launcher)"


def product_consumers(catalogue) -> Dict[str, Set[str]]:
    """The tasks of the units that consume each product, directly or through a product that does."""
    direct: Dict[str, Set[str]] = {name: set() for name in catalogue.products}
    for unit in catalogue.units:
        if unit.declaration is not None and unit.task:
            for name in unit.declaration.products:
                direct.setdefault(name, set()).add(unit.task)
    found: Dict[str, Set[str]] = {}

    def tasks(name: str, chain: Tuple[str, ...]) -> Set[str]:
        if name in found:
            return found[name]
        result = set(direct.get(name, ()))
        for other, product in catalogue.products.items():
            if name in product.declaration.products and other not in chain:
                result |= tasks(other, chain + (name,))
        found[name] = result
        return result

    return {name: tasks(name, ()) for name in catalogue.products}


def _lines(path: str) -> Iterable[dict]:
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


LABELS = {
    "file": "READ OUTSIDE ITS INPUTS",
    "folder": "LISTED OUTSIDE ITS INPUTS",
    "undeclared": "UNDECLARED",
    "refused": "REFUSED",
    "not observed": "NOT OBSERVED",
    "nothing observed": "NOTHING OBSERVED",
    "not a gate": "NOT A GATE",
    "not judged": "NOT JUDGED",
    "unobserved": "UNOBSERVED REPOSITORY SCRIPT",
}


def text(verdict: dict) -> str:
    lines = []
    for failure in verdict["failures"]:
        label = LABELS.get(failure["what"], failure["what"].upper())
        lines.append(f"{label} | {failure['unit']} | {failure['path']} | {failure['how']}")
    count = len(verdict["failures"])
    measured = len(verdict["durations"]["units"])
    if count:
        lines.append(f"UNIT READS FAILED: {count} finding(s) over {verdict['units']} unit(s); "
                     f"{measured} unit duration(s) recorded.")
    else:
        lines.append(f"UNIT READS PASSED: every one of {verdict['units']} unit(s) read only its declared inputs; "
                     f"{measured} unit duration(s) recorded.")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the repository root (default: here)")
    parser.add_argument("--observations", default=os.environ.get(unit_observe.OBSERVE_DIR),
                        help="the observation folder (default: UNIT_OBSERVE_DIR)")
    parser.add_argument("--durations", default=None,
                        help=f"where the durations file is written (default: {DURATIONS_FILE} in the observation folder)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    arguments = parser.parse_args(argv)
    if not arguments.observations or not os.path.isdir(arguments.observations):
        message = ("UNIT READS FAILED: no observation folder (UNIT_OBSERVE_DIR) was named, so there is nothing "
                   "to judge; this is the complete verification's last gate (task fw:verify), not a check run alone")
        if arguments.format == "json":
            json.dump({"failures": [{"unit": "(observation)", "what": "nothing observed", "path": "",
                                     "how": message}]}, sys.stdout)
            sys.stdout.write("\n")
        else:
            print(message)
        return 1
    verdict = judge(arguments.root, arguments.observations)
    destination = arguments.durations or os.path.join(arguments.observations, DURATIONS_FILE)
    with open(destination, "w", encoding="utf-8") as handle:
        json.dump(verdict["durations"], handle, indent=1, sort_keys=True)
        handle.write("\n")
    if arguments.format == "json":
        json.dump(verdict, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        print(text(verdict))
        print(f"Durations written to {destination}.")
    return 1 if verdict["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
