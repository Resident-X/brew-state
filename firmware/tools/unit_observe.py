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
- Every process an observed process starts is marked in UNIT_OBSERVE_INNER and is
  not observed: reads made inside a tool a unit starts are not the unit's, and only
  the arguments the unit passes the tool are recorded.

What is recorded, through Python's audit hooks, is every file opened, every
folder listed other than by the import system filling its own caches or by the
test runner discovering the unit in its suite's folder, and every
process started with its arguments and working folder. Paths are recorded as
absolute paths, each once, in the order first seen.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shlex
import sys
import time
from typing import Optional

#: The folder a verification keeps its observations in.
OBSERVE_DIR = "UNIT_OBSERVE_DIR"
#: The log a runner names for the one unit a process runs.
OBSERVE_LOG = "UNIT_OBSERVE_LOG"
#: The unit a runner names beside its log.
OBSERVE_UNIT = "UNIT_OBSERVE_UNIT"
#: Set in every process an observed process starts, so it is not observed in turn.
OBSERVE_INNER = "UNIT_OBSERVE_INNER"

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


def _listed_by_machinery(filename: str) -> bool:
    return filename in IMPORT_FRAMES or filename.endswith(RUNNER_FRAMES[0]) or RUNNER_FRAMES[1] in filename


def observed_environment(base: dict, folder: str) -> dict:
    """The environment a task runs in when its units are observed into the folder."""
    environment = dict(base)
    environment[OBSERVE_DIR] = folder
    environment.pop(OBSERVE_INNER, None)
    environment.pop(OBSERVE_LOG, None)
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = HOOK_DIR + (os.pathsep + existing if existing else "")
    return environment


def unobserved_environment(base: dict) -> dict:
    """The environment with every trace of observing removed, for runs that are not to be observed."""
    environment = {key: value for key, value in base.items()
                   if key not in (OBSERVE_DIR, OBSERVE_LOG, OBSERVE_UNIT, OBSERVE_INNER)}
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
    environment.pop(OBSERVE_INNER, None)
    existing = [part for part in environment.get("PYTHONPATH", "").split(os.pathsep) if part]
    if HOOK_DIR not in existing:
        environment["PYTHONPATH"] = os.pathsep.join([HOOK_DIR] + existing)
    os.makedirs(os.path.dirname(environment[OBSERVE_LOG]), exist_ok=True)
    return environment


def record_duration(unit: str, seconds: float, folder: str | None = None, **extra) -> None:
    """Append one unit's or product's measured duration to the folder's durations.jsonl, when observing."""
    folder = folder or os.environ.get(OBSERVE_DIR)
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    line = json.dumps({"unit": unit, "seconds": round(float(seconds), 3), **extra}) + "\n"
    with open(os.path.join(folder, "durations.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(line)


class _Observer:
    def __init__(self, path: str, header: dict):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.handle = open(path, "a", encoding="utf-8", buffering=1)
        self.seen = set()
        self.busy = False
        self.started = time.monotonic()
        self.write(header)

    def write(self, record: dict) -> None:
        self.handle.write(json.dumps(record) + "\n")

    def note(self, kind: str, value) -> None:
        key = (kind, value if not isinstance(value, list) else tuple(value))
        if key in self.seen:
            return
        self.seen.add(key)
        self.write({kind: value})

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
        if event == "subprocess.Popen":
            _executable, argv, given_cwd, _env = arguments
            if isinstance(argv, (str, bytes)):
                argv = shlex.split(os.fsdecode(argv))
            cwd = os.fsdecode(given_cwd) if given_cwd else cwd
        elif event == "os.system":
            argv = shlex.split(os.fsdecode(arguments[0]))
        else:
            argv = arguments[1]
        argv = [os.fsdecode(part) if isinstance(part, (bytes, os.PathLike)) else str(part) for part in argv or []]
        self.note("spawn", [os.path.abspath(cwd)] + argv)

    def finish(self) -> None:
        self.busy = True
        try:
            self.write({"seconds": round(time.monotonic() - self.started, 3)})
            self.handle.close()
        except Exception:  # noqa: BLE001
            pass


_OBSERVER = None


def start(path: str, header: dict) -> None:
    """Observe this process's reads into the log at path, from now until it exits."""
    global _OBSERVER
    if _OBSERVER is not None:
        return
    _OBSERVER = _Observer(path, header)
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
        self.saved = (observer.handle, observer.seen)
        observer.handle = open(self.path, "a", encoding="utf-8", buffering=1)
        observer.seen = set()
        observer.write(self.header)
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
            observer.handle, observer.seen = self.saved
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


def start_if_asked() -> None:
    """Start observing when a runner named this process's log, or a task started this script directly.

    Either way every process this one starts is marked as started inside an
    observed one, and is not observed itself.
    """
    log = os.environ.pop(OBSERVE_LOG, None)
    unit = os.environ.pop(OBSERVE_UNIT, None)
    folder = os.environ.get(OBSERVE_DIR)
    inner = os.environ.get(OBSERVE_INNER)
    if not log and (not folder or inner):
        return
    os.environ[OBSERVE_INNER] = "1"
    argv = list(getattr(sys, "orig_argv", sys.argv))
    header = {"argv": argv, "cwd": os.getcwd(), "pid": os.getpid()}
    if log:
        start(log, {"kind": "unit", "unit": unit, **header})
    else:
        start(os.path.join(folder, "scripts", f"{os.getpid()}-{time.time_ns()}.jsonl"), {"kind": "script", **header})
