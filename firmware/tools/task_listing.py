#!/usr/bin/env python3
"""List every task the task runner reports at a base commit and at a head, with its description and its commands,
and say for each whether it was added, lost, renamed, changed or left unchanged.

Usage: task_listing.py --base <commit> [--head <commit>] [--repo <folder>] [--task <task runner>]

Each side is read from a snapshot of the commit's tracked files (the head defaults to the working tree): the names,
descriptions, summaries and aliases of `task --list-all --json`, the commands `task --dry <name>` compiles for
each task, and the tasks each calls (`- task: x`, with its vars) and depends on (`deps:`), read from its definition, so a variable an included task uses is compared as it resolves. A task whose commands cannot be compiled
is listed with the reason, on either side, and counts as changed when the two sides differ. The report names every
task with what each side holds, so a reader can check "unchanged" from the record itself. The exit status is 0 when
no task was added, lost, renamed or changed, and 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Sequence

_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
_DRY_LINE = re.compile(r"^task: \[([^\]]+)\] ?(.*)$")


def _run(arguments: Sequence[str], folder: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(arguments), cwd=folder, capture_output=True, text=True, errors="replace", check=False)


def commands_of(task: str, folder: str, name: str) -> List[str]:
    """The task's own commands as `task --dry` compiles them, a command written over several lines kept whole; a
    single entry naming why when they cannot be compiled."""
    done = _run([task, "--dry", name], folder)
    if done.returncode != 0:
        return [f"CANNOT COMPILE (exit status {done.returncode}): "
                + " ".join(_ESCAPE.sub("", done.stderr).split())[:300]]
    entries: List[List[str]] = []
    for stream in (done.stderr, done.stdout):
        current: Optional[List[str]] = None
        for line in stream.splitlines():
            plain = _ESCAPE.sub("", line)
            found = _DRY_LINE.match(plain)
            if found:
                current = [found.group(1), found.group(2)]
                entries.append(current)
            elif current is not None:
                current[1] += "\n" + plain
    return [command.rstrip("\n") for owner, command in entries if owner == name]


def _rooted(text: str, folder: str) -> str:
    for spelling in sorted({folder, os.path.realpath(folder)}, key=len, reverse=True):
        text = text.replace(spelling, "<root>")
    return text


def definitions(folder: str, relative: str = "Taskfile.yml", prefix: str = "", seen: tuple = ()) -> Dict[str, dict]:
    """Every task's own definition in a task file and the files it includes, by the name the task runner lists it
    under: an included file's tasks are prefixed with the include's name unless it is flattened."""
    import yaml  # noqa: PLC0415 - only the record needs it

    path = os.path.join(folder, relative)
    if path in seen or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        document = yaml.safe_load(handle) or {}
    found = {prefix + str(name): body or {} for name, body in (document.get("tasks") or {}).items()}
    for name, include in (document.get("includes") or {}).items():
        target = include if isinstance(include, str) else (include or {}).get("taskfile")
        if not target:
            continue
        flat = isinstance(include, dict) and bool(include.get("flatten"))
        inner = os.path.normpath(os.path.join(os.path.dirname(relative), str(target)))
        if os.path.isdir(os.path.join(folder, inner)):
            inner = os.path.join(inner, "Taskfile.yml")
        found.update(definitions(folder, inner, prefix if flat else f"{prefix}{name}:", seen + (path,)))
    return found


def _call(entry) -> str:
    """A called task or dependency as written: its name, its variables when it passes any, and the list it is
    called for each item of."""
    if isinstance(entry, str):
        return entry
    name = str(entry.get("task", ""))
    variables = entry.get("vars")
    each = entry.get("for")
    return (name + (f" (vars: {json.dumps(variables, sort_keys=True, default=str)})" if variables else "")
            + (f" (for: {json.dumps(each, sort_keys=True, default=str)})" if each else ""))


def calls_of(definition: dict) -> Dict[str, List[str]]:
    """The tasks a definition calls from its commands and the tasks it depends on, as written, and the tasks it
    calls when it ends (`defer`)."""
    commands = definition.get("cmds") or []
    deferred = [entry.get("defer") for entry in commands if isinstance(entry, dict) and "defer" in entry]
    return {"calls": [_call(entry) for entry in commands if isinstance(entry, dict) and "task" in entry],
            "deps": [_call(entry) for entry in definition.get("deps") or []],
            "defers": [_call(entry) for entry in deferred if isinstance(entry, dict) and "task" in entry]}


def snapshot(task: str, folder: str) -> Dict[str, dict]:
    """Every task of the folder's task file: description, summary, aliases and compiled commands, by name. The
    folder's own path, which the task runner writes into a command, is replaced by <root> so two folders compare."""
    done = _run([task, "--list-all", "--json"], folder)
    if done.returncode != 0:
        raise SystemExit(f"task_listing: CANNOT RUN | the task runner could not list the tasks in {folder} "
                         f"(exit status {done.returncode}): {' '.join(done.stderr.split())[:300]}")
    listed = json.loads(done.stdout)["tasks"]
    written = definitions(folder)
    return {entry["name"]: {"desc": entry.get("desc", ""), "summary": entry.get("summary", ""),
                            "aliases": sorted(entry.get("aliases") or []),
                            "commands": [_rooted(command, folder) for command in commands_of(task, folder, entry["name"])],
                            **calls_of(written.get(entry["name"], {}))}
            for entry in listed}


def compare(base: Dict[str, dict], head: Dict[str, dict]) -> Dict[str, dict]:
    """Each task's verdict: unchanged, changed, added, lost, or renamed (a lost and an added task whose
    description, summary, aliases and commands are identical)."""
    answer: Dict[str, dict] = {}
    lost = {name for name in base if name not in head}
    added = {name for name in head if name not in base}
    renamed: Dict[str, str] = {}
    for old in sorted(lost):
        for new in sorted(added - set(renamed.values())):
            if base[old] == head[new]:
                renamed[old] = new
                break
    for name in sorted(set(base) | set(head)):
        if name in renamed:
            answer[name] = {"verdict": "renamed", "to": renamed[name], "base": base[name], "head": None}
        elif name in renamed.values():
            old = next(key for key, value in renamed.items() if value == name)
            answer[name] = {"verdict": "renamed", "from": old, "base": None, "head": head[name]}
        elif name in lost:
            answer[name] = {"verdict": "lost", "base": base[name], "head": None}
        elif name in added:
            answer[name] = {"verdict": "added", "base": None, "head": head[name]}
        else:
            answer[name] = {"verdict": "unchanged" if base[name] == head[name] else "changed",
                            "base": base[name], "head": head[name]}
    return answer


def _side(label: str, task: Optional[dict]) -> List[str]:
    if task is None:
        return [f"    {label}: absent"]
    lines = [f"    {label} description: {task['desc'] or '(none)'}"]
    if task["summary"]:
        lines.append(f"    {label} summary: {task['summary']}")
    if task["aliases"]:
        lines.append(f"    {label} aliases: {', '.join(task['aliases'])}")
    for number, command in enumerate(task["commands"], 1):
        first, *rest = command.split("\n")
        lines.append(f"    {label} command {number}: {first}")
        lines += [f"        {more}" for more in rest]
    if not task["commands"]:
        lines.append(f"    {label} commands: (none)")
    for call in task["calls"]:
        lines.append(f"    {label} calls task: {call}")
    for dep in task["deps"]:
        lines.append(f"    {label} depends on: {dep}")
    for deferred in task.get("defers", []):
        lines.append(f"    {label} defers task: {deferred}")
    return lines


def report(answer: Dict[str, dict]) -> str:
    """The record: a count line, then every task with its description and commands on each side."""
    counts = {kind: sum(1 for item in answer.values() if item["verdict"] == kind)
              for kind in ("unchanged", "changed", "added", "lost", "renamed")}
    lines = [f"{len(answer)} task(s) listed; unchanged {counts['unchanged']}, changed {counts['changed']}, "
             f"added {counts['added']}, lost {counts['lost']}, renamed {counts['renamed']}."]
    for name, item in answer.items():
        detail = ""
        if item["verdict"] == "renamed":
            detail = f" (to {item['to']})" if "to" in item else f" (from {item['from']})"
        lines.append(f"{name}: {item['verdict'].upper()}{detail}")
        lines += _side("base", item["base"])
        lines += _side("head", item["head"])
    return "\n".join(lines)


def untouched(answer: Dict[str, dict]) -> bool:
    return all(item["verdict"] == "unchanged" for item in answer.values())


def _checkout(repo: str, commit: str, folder: str) -> None:
    archive = subprocess.run(["git", "-C", repo, "archive", commit], capture_output=True, check=False)
    if archive.returncode != 0:
        raise SystemExit(f"task_listing: CANNOT RUN | git archive {commit} failed: {archive.stderr.decode().strip()}")
    subprocess.run(["tar", "-x", "-C", folder], input=archive.stdout, check=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the commit the tasks are read at on the base side")
    parser.add_argument("--head", help="the commit the tasks are read at on the head side (default: the working tree)")
    parser.add_argument("--repo", default=os.getcwd(), help="the repository (default: here)")
    parser.add_argument("--task", default=shutil.which("task") or "task", help="the task runner executable")
    arguments = parser.parse_args(argv)
    repo = os.path.abspath(arguments.repo)
    with tempfile.TemporaryDirectory() as scratch:
        base_folder = os.path.join(scratch, "base")
        os.mkdir(base_folder)
        _checkout(repo, arguments.base, base_folder)
        head_folder = repo
        if arguments.head:
            head_folder = os.path.join(scratch, "head")
            os.mkdir(head_folder)
            _checkout(repo, arguments.head, head_folder)
        answer = compare(snapshot(arguments.task, base_folder), snapshot(arguments.task, head_folder))
    print(report(answer))
    return 0 if untouched(answer) else 1


if __name__ == "__main__":
    sys.exit(main())
