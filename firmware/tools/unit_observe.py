"""Observing what each verification unit reads while it runs, and how long it takes.

The nightly judges each unit's declaration (unit_reads) against what the unit was
seen to read, and observing is kept cheap by doing it in the runs the complete
verification makes anyway rather than in a second run of every unit.

A verification that observes names a folder in UNIT_OBSERVE_DIR and puts the
folder of this module's sitecustomize first on PYTHONPATH for every task it runs
(observed_environment). From then on:

- A runner that starts a unit in a process of its own (run_tool_tests) names that
  process's log in UNIT_OBSERVE_LOG and the unit in UNIT_OBSERVE_UNIT, and records
  the unit's duration (record_duration).
- A Python script a task starts directly, such as a build-time check or the build
  system itself, is observed as a script: its log is kept under scripts/ with the
  command it was started with, so the judge can tell which unit it was.
- Every process an observed process starts is marked in UNIT_OBSERVE_INNER with
  the observed process's log. A Python process among them whose script is a file
  the repository tracks is repository code the unit runs, so it is observed too,
  its reads appended to that same log and judged as the unit's own; so are the
  repository scripts it starts in turn. Any other process is a tool and is not
  observed: reads made inside a tool a unit starts are not the unit's, and only
  the arguments the unit passes the tool are recorded.
- A repository script started out of sight, with an environment that lacks the
  hook folder on PYTHONPATH or the observation variables, or by an interpreter
  given -I, -E or -S, is recorded as unobserved, with why, and with the tool
  whose own interpreter runs it when it is one (KiCad's, as KICAD_PYTHON names
  it): the judge fails the unit unless it declares that tool.
- A unit that gives a process an observation folder of its own (observing
  inside observing) hands on its log in UNIT_OBSERVE_OUTER, so a script of this
  repository started that way records its reads there as well.

What is recorded, through Python's audit hooks, is every file opened, every
folder listed other than by the import system filling its own caches or by the
test runner discovering the unit in its suite's folder or the standard library's metadata finder listing the import path, and every
process started with its arguments and working folder. Paths are recorded as
absolute paths, each once, in the order first seen.
"""

from __future__ import annotations

import atexit
import hashlib
import importlib
import json
import os
import shlex
import shutil
import sys
import time
from typing import Optional

#: The folder a verification keeps its observations in.
OBSERVE_DIR = "UNIT_OBSERVE_DIR"
#: The log a runner names for the one unit a process runs.
OBSERVE_LOG = "UNIT_OBSERVE_LOG"
#: The unit a runner names beside its log.
OBSERVE_UNIT = "UNIT_OBSERVE_UNIT"
#: Set in every process an observed process starts, to the log its reads are recorded in: a repository script among
#: them is observed into that log, and any other process is not observed.
OBSERVE_INNER = "UNIT_OBSERVE_INNER"
#: The repository whose tracked scripts are observed when an observed process starts them; this module's own
#: repository when unset.
OBSERVE_ROOT = "UNIT_OBSERVE_ROOT"
#: The log of the observed process that gave another an observation of its own, to which a script of this repository
#: started that way records its reads as well.
OBSERVE_OUTER = "UNIT_OBSERVE_OUTER"

#: The repository this module belongs to.
REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: The folder holding the sitecustomize that starts observing.
HOOK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unit_observe_hook")

#: The events recorded, by the name Python audits them under.
OPEN_EVENTS = ("open",)
LIST_EVENTS = ("os.listdir", "os.scandir")
SPAWN_EVENTS = ("subprocess.Popen", "os.posix_spawn", "os.spawn", "os.exec", "os.system")

#: Where the import system's own frames come from, whose folder listings fill its caches.
IMPORT_FRAMES = ("<frozen importlib._bootstrap_external>", "<frozen importlib._bootstrap>")

#: The test runners' own discovery, which lists the suite's folder to find the unit,
#: not a read the unit makes: unittest's loader and pytest's collection.
RUNNER_FRAMES = (os.path.join("unittest", "loader.py"), os.sep + "_pytest" + os.sep)


#: The standard library's metadata finder, which lists every folder of the import path (the folder a script is in
#: among them) when an installed package asks which distributions exist. Only this module of the import package is
#: exempt: a unit listing a folder through any other part of it, such as importlib.resources, is still recorded.
#: It is a package from Python 3.10 and a single module before.
IMPORTLIB_METADATA = os.path.join(os.path.dirname(importlib.__file__), "metadata")


def _listed_by_machinery(filename: str) -> bool:
    return (filename in IMPORT_FRAMES or filename.endswith(RUNNER_FRAMES[0]) or RUNNER_FRAMES[1] in filename
            or filename.startswith(IMPORTLIB_METADATA + os.sep) or filename == IMPORTLIB_METADATA + ".py")


def observed_environment(base: dict, folder: str, root: Optional[str] = None) -> dict:
    """The environment a task runs in when its units are observed into the folder; root names the repository
    whose tracked scripts are observed when an observed process starts them, this module's own by default."""
    environment = dict(base)
    environment[OBSERVE_DIR] = folder
    if root is not None:
        environment[OBSERVE_ROOT] = os.path.abspath(root)
    _hand_on(environment)
    environment.pop(OBSERVE_LOG, None)
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = HOOK_DIR + (os.pathsep + existing if existing else "")
    return environment


def _hand_on(environment: dict) -> None:
    """Take the starter's log out of OBSERVE_INNER, keeping it as the outer one."""
    inner = environment.pop(OBSERVE_INNER, None)
    if inner:
        environment[OBSERVE_OUTER] = inner


def unobserved_environment(base: dict) -> dict:
    """The environment with every trace of observing removed, for runs that are not to be observed."""
    environment = {key: value for key, value in base.items()
                   if key not in (OBSERVE_DIR, OBSERVE_LOG, OBSERVE_UNIT, OBSERVE_INNER, OBSERVE_ROOT,
                                 OBSERVE_OUTER)}
    path = [part for part in environment.get("PYTHONPATH", "").split(os.pathsep)
            if part and os.path.abspath(part) != HOOK_DIR]
    if path:
        environment["PYTHONPATH"] = os.pathsep.join(path)
    else:
        environment.pop("PYTHONPATH", None)
    return environment


def unit_log(folder: str, unit: str) -> str:
    """The log a runner names for a unit, in the folder's units/ folder."""
    name = hashlib.sha1(unit.encode("utf-8")).hexdigest()[:16]
    return os.path.join(folder, "units", f"{name}.jsonl")


def unit_environment(base: dict, unit: str) -> dict:
    """The environment a runner starts one unit's process in, when its base asks for observing."""
    folder = base.get(OBSERVE_DIR)
    if not folder:
        return dict(base)
    environment = dict(base)
    environment[OBSERVE_LOG] = unit_log(folder, unit)
    environment[OBSERVE_UNIT] = unit
    if observed_as_script():
        # A task's own launcher starts units that answer for themselves: their reads are not the launcher's.
        environment.pop(OBSERVE_INNER, None)
    _hand_on(environment)
    existing = [part for part in environment.get("PYTHONPATH", "").split(os.pathsep) if part]
    if HOOK_DIR not in existing:
        environment["PYTHONPATH"] = os.pathsep.join([HOOK_DIR] + existing)
    os.makedirs(os.path.dirname(environment[OBSERVE_LOG]), exist_ok=True)
    return environment


#: The observation folder's file naming each unit a run's own selection left out of a task that ran.
LEFT_OUT_FILE = "units-left-out.jsonl"


def record_left_out(unit: str, folder: Optional[str]) -> None:
    """Record that a task was asked to leave this unit out, when observing, so the judge does not expect its reads."""
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, LEFT_OUT_FILE), "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"unit": os.path.abspath(unit)}) + "\n")


def record_duration(unit: str, seconds: float, folder: str | None = None, **extra) -> None:
    """Append one unit's or product's measured duration to the folder's durations.jsonl, when observing."""
    folder = folder or os.environ.get(OBSERVE_DIR)
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    line = json.dumps({"unit": unit, "seconds": round(float(seconds), 3), **extra}) + "\n"
    with open(os.path.join(folder, "durations.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(line)


class _Appender:
    """Appends whole lines to a log another process writes too: each line one write, so lines never interleave."""

    def __init__(self, path: str):
        self.descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)

    def write(self, text: str) -> None:
        os.write(self.descriptor, text.encode("utf-8"))

    def close(self) -> None:
        os.close(self.descriptor)


class _Observer:
    def __init__(self, path: str, header: Optional[dict], also: Optional[str] = None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.path = path
        self.handle = _Appender(path)
        self.also = _Appender(also) if also else None
        self.seen = set()
        self.busy = False
        self.started = time.monotonic()
        self.child = header is None
        self.kind = "child" if header is None else header.get("kind")
        # KiCad's interpreter as this process was given it, which a test may afterwards hide from the environment.
        self.kicad = os.environ.get("KICAD_PYTHON")
        if header is not None:
            self.write(header)

    def write(self, record: dict) -> None:
        self.handle.write(json.dumps(record) + "\n")

    def event(self, record: dict) -> None:
        """One read, recorded here and in the outer log when there is one."""
        self.write(record)
        if self.also is not None:
            self.also.write(json.dumps(record) + "\n")

    def note(self, kind: str, value) -> None:
        key = (kind, value if not isinstance(value, list) else tuple(value))
        if key in self.seen:
            return
        self.seen.add(key)
        self.event({kind: value})

    def hook(self, event: str, arguments) -> None:
        if self.busy:
            return
        if event in OPEN_EVENTS:
            path = arguments[0] if arguments else None
            if isinstance(path, (str, bytes, os.PathLike)):
                self._guarded(self._path, "open", path)
        elif event in LIST_EVENTS:
            frame = sys._getframe(1)
            if frame is not None and _listed_by_machinery(frame.f_code.co_filename):
                return
            path = arguments[0] if arguments else "."
            if path is None:
                path = "."
            if isinstance(path, (str, bytes, os.PathLike)):
                self._guarded(self._path, "list", path)
        elif event in SPAWN_EVENTS:
            self._guarded(self._spawn, event, arguments)

    def _guarded(self, function, *arguments) -> None:
        self.busy = True
        try:
            function(*arguments)
        except Exception:  # noqa: BLE001 - an observer never breaks the unit it watches
            pass
        finally:
            self.busy = False

    def _path(self, kind: str, path) -> None:
        path = os.fsdecode(path)
        self.note(kind, os.path.abspath(path))

    def _spawn(self, event: str, arguments) -> None:
        cwd = os.getcwd()
        noted: list = []
        if event == "subprocess.Popen":
            _executable, argv, given_cwd, _env = arguments
            if isinstance(argv, (str, bytes)):
                argv = shlex.split(os.fsdecode(argv))
            cwd = os.fsdecode(given_cwd) if given_cwd else cwd
        elif event == "os.system":
            argv = shlex.split(os.fsdecode(arguments[0]))
            noted = ["/bin/sh", "-c", os.fsdecode(arguments[0])]  # the shell reads the string, as the judge does
        else:
            argv = arguments[1]
        argv = [os.fsdecode(part) if isinstance(part, (bytes, os.PathLike)) else str(part) for part in argv or []]
        self.note("spawn", [os.path.abspath(cwd)] + (noted if event == "os.system" else argv))
        if event == "subprocess.Popen":
            environment = arguments[3]
        elif event in ("os.posix_spawn", "os.exec"):
            environment = arguments[2]
        elif event == "os.spawn":
            argv, environment = [os.fsdecode(part) for part in arguments[2]], arguments[3]
        else:
            environment = None
        self._unseen(argv, os.path.abspath(cwd), environment)

    def _unseen(self, argv: list, cwd: str, environment) -> None:
        """Record a repository script this spawn starts where its reads cannot be observed."""
        if not argv:
            return
        script, options = script_argument(argv), ""
        if script is not None:
            options = interpreter_options(argv)
        elif argv[0].endswith(".py"):
            script = argv[0]
        else:
            return
        # Relative to the folder the child starts in, which need not be this process's.
        script = os.path.join(cwd, script)
        why = unseen_because(options, os.environ if environment is None else environment)
        if why is None:
            return
        relative = repository_file(script, os.environ.get(OBSERVE_ROOT) or REPOSITORY)
        if relative is None:
            return
        script = os.path.join(os.path.realpath(os.environ.get(OBSERVE_ROOT) or REPOSITORY), relative)
        self.event({"unobserved": [script, why, tool_interpreter(argv[0], os.environ.get("KICAD_PYTHON"), self.kicad)]})

    def finish(self) -> None:
        self.busy = True
        try:
            if not self.child:
                # A repository script observed into its starter's log adds reads to it, not a duration.
                self.write({"seconds": round(time.monotonic() - self.started, 3)})
            self.handle.close()
        except Exception:  # noqa: BLE001
            pass


_OBSERVER = None


def observed_as_script() -> bool:
    """Whether this process is observed as a script a task started directly, rather than as a unit a runner
    started, a repository script another observed process started, or not at all."""
    return _OBSERVER is not None and _OBSERVER.kind == "script"


def start(path: str, header: Optional[dict], also: Optional[str] = None) -> None:
    """Observe this process's reads into the log at path, from now until it exits; with no header, as a
    repository script appending to the log of the observed process that started it."""
    global _OBSERVER
    if _OBSERVER is not None:
        return
    _OBSERVER = _Observer(path, header, also)
    atexit.register(_OBSERVER.finish)
    sys.addaudithook(_OBSERVER.hook)


class _Redirect:
    """Sends the running observer's record to another log for a while, then back."""

    def __init__(self, path: str, header: dict):
        self.path, self.header, self.saved = path, header, None

    def __enter__(self):
        observer = _OBSERVER
        if observer is None:
            return self
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.saved = (observer.handle, observer.seen, os.environ.get(OBSERVE_INNER))
        observer.handle = _Appender(self.path)
        observer.seen = set()
        observer.write(self.header)
        # A repository script started while the block runs is the redirected unit's, not the process's.
        os.environ[OBSERVE_INNER] = self.path
        return self

    def __exit__(self, *_exc):
        observer = _OBSERVER
        if observer is None or self.saved is None:
            return False
        observer.busy = True
        try:
            observer.write({"seconds": 0.0})
            observer.handle.close()
        finally:
            observer.handle, observer.seen, inner = self.saved
            if inner is None:
                os.environ.pop(OBSERVE_INNER, None)
            else:
                os.environ[OBSERVE_INNER] = inner
            observer.busy = False
        return False


def observe_into(folder: Optional[str], unit: str) -> _Redirect:
    """Record what this already-observed process reads, while the block runs, as the unit's own.

    The record goes to the log the unit would have had as a process of its own
    (unit_log), so one process that builds several products shares its work and
    each product's reads are still judged against that product's declaration.
    Nothing happens when this process is not observed or no folder is named.
    """
    if not folder or _OBSERVER is None:
        return _Redirect("", {})
    return _Redirect(unit_log(folder, unit), {"kind": "unit", "unit": unit, "argv": [], "cwd": os.getcwd(),
                                              "pid": os.getpid()})


#: The interpreter options that take the next argument as their value.
_VALUED_OPTIONS = ("-W", "-X", "--check-hash-based-pycs")


def script_argument(argv: list) -> Optional[str]:
    """The script argument of a Python interpreter's command line, as written, or None when the command is not a
    Python interpreter running a script file (a module, a command, standard input, or another program)."""
    if not argv or not os.path.basename(str(argv[0])).lower().startswith("python"):
        return None
    index = 1
    while index < len(argv):
        part = str(argv[index])
        if part in ("-c", "-m", "-") or (part.startswith("-") and part[1:2] in ("c", "m") and len(part) > 2
                                          and not part.startswith("--")):
            return None
        if part == "--":
            index += 1
            break
        if part.startswith("-"):
            index += 2 if part in _VALUED_OPTIONS else 1
            continue
        break
    if index >= len(argv):
        return None
    return str(argv[index])


def script_of(argv: list) -> Optional[str]:
    """The script a Python interpreter's command line runs, as an absolute path, or None."""
    script = script_argument(argv)
    return None if script is None else os.path.abspath(script)


def interpreter_options(argv: list) -> str:
    """The letters among -I, -E and -S a Python command line gives before its script."""
    found = ""
    skip = False
    for part in map(str, argv[1:]):
        if skip:
            skip = False
            continue
        if part == "--" or not part.startswith("-") or part == "-":
            break
        if part.startswith("--"):
            skip = part in _VALUED_OPTIONS
            continue
        for index, letter in enumerate(part[1:], 1):
            if letter in "WX":
                skip = index == len(part) - 1
                break
            if letter in "IES" and letter not in found:
                found += letter
    return found


def unseen_because(options: str, environment) -> Optional[str]:
    """Why a Python child with these interpreter options and this environment would not be observed, or None."""
    if options:
        return f"its interpreter is given {', '.join('-' + letter for letter in options)}, which keeps the hook out"
    environment = {os.fsdecode(key): os.fsdecode(value) for key, value in environment.items()}
    path = [os.path.abspath(part) for part in environment.get("PYTHONPATH", "").split(os.pathsep) if part]
    if HOOK_DIR not in path:
        return "its environment's PYTHONPATH lacks the observer's hook folder"
    root = os.environ.get(OBSERVE_ROOT)
    if (environment.get(OBSERVE_LOG)
            or environment.get(OBSERVE_INNER) and (not root or environment.get(OBSERVE_ROOT) == root)
            or environment.get(OBSERVE_OUTER) and environment.get(OBSERVE_DIR)):
        return None
    return f"its environment lacks {OBSERVE_INNER}, or {OBSERVE_ROOT} as its starter holds it"


def tool_interpreter(program: str, *named: Optional[str]) -> str:
    """The tool whose own interpreter the program is ("kicad" for KiCad's Python), or ""."""
    found = os.path.realpath(shutil.which(program) or program)
    return "kicad" if any(path and os.path.realpath(path) == found for path in named) else ""


def repository_script(argv: list, root: str) -> Optional[str]:
    """The script argv runs, as a path in the repository at root, when it is a file the repository tracks."""
    return repository_file(script_of(argv), root)


def repository_file(script: Optional[str], root: str) -> Optional[str]:
    """The file as a path in the repository at root, when the repository tracks it."""
    root = os.path.realpath(root)
    if script is None or not os.path.isfile(script):
        return None
    real = os.path.realpath(script)
    if not real.startswith(root + os.sep):
        return None
    relative = os.path.relpath(real, root)
    import subprocess  # noqa: PLC0415 - only a started repository script pays for it
    try:
        done = subprocess.run(["git", "-C", root, "ls-files", "--error-unmatch", "--", relative],
                              capture_output=True, check=False, env=unobserved_environment(dict(os.environ)))
    except OSError:
        return None
    return relative.replace(os.sep, "/") if done.returncode == 0 else None


def start_if_asked() -> None:
    """Start observing when a runner named this process's log, or a task started this script directly, or an
    observed process started this repository script.

    Every process this one starts is marked with the log its reads go to. Of those,
    a Python process whose script the repository tracks is observed into that log;
    any other is a tool and is not observed.
    """
    log = os.environ.pop(OBSERVE_LOG, None)
    unit = os.environ.pop(OBSERVE_UNIT, None)
    folder = os.environ.get(OBSERVE_DIR)
    inner = os.environ.get(OBSERVE_INNER)
    if not log and not folder and not inner:
        return
    # An interpreter older than 3.10 keeps no command line of its own: its script and arguments, after itself.
    argv = list(getattr(sys, "orig_argv", None) or [sys.executable] + list(sys.argv))
    if not log and inner:
        # Started inside an observed process: a repository script is that process's code, a tool is not.
        if not os.path.isabs(inner) or not os.path.isfile(inner):
            return
        if repository_script(argv, os.environ.get(OBSERVE_ROOT) or REPOSITORY) is None:
            return
        start(inner, None, _outer(argv))
        return
    header = {"argv": argv, "cwd": os.getcwd(), "pid": os.getpid()}
    if log:
        path, header = log, {"kind": "unit", "unit": unit, **header}
    else:
        path, header = os.path.join(folder, "scripts", f"{os.getpid()}-{time.time_ns()}.jsonl"), \
            {"kind": "script", **header}
    os.environ[OBSERVE_INNER] = os.path.abspath(path)
    start(path, header, _outer(argv))


def _outer(argv: list) -> Optional[str]:
    """The outer log this process records to as well: when one was handed on and its script is this repository's."""
    outer = os.environ.get(OBSERVE_OUTER)
    if not outer or not os.path.isfile(outer) or repository_script(argv, REPOSITORY) is None:
        return None
    return outer
