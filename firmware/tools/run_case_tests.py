#!/usr/bin/env python3
"""Run the printed case's test files, one at a time, each as a verification unit.

The case's tests are pytest tests that need the case's CAD environment, the
pinned one `task hw:cad` provisions, and each test file starts a pool of up to
four processes of its own for the negative controls. So the files are run one
after another, never side by side, each in a pytest process of its own from the
case folder, and each is observed as one unit (unit_observe) when the run is
started with UNIT_OBSERVE_DIR: what it reads is logged and its measured duration
is recorded beside it.

Before any file runs, the environment is read back: the interpreter must be the
pinned Python and every pinned package at exactly its pinned version (the pin file
is hardware/cad-environment.txt, read by unit_reads.cad_pins). An interpreter
that is missing, or an environment at another version, writes a line beginning
`CANNOT RUN |` naming the environment to the error output and exits 2, so a
round or a nightly that reaches it stops naming the tool and never skips the file.

The tests marked heavy are left out unless --heavy is given. A file that runs no
test fails, as does a count that cannot be read and a file with any test skipped,
and with --heavy a file with any test deselected.

A line is printed as each file finishes, the output of every file that did not
pass follows, and the closing line gives the totals. With --only MODULE, once for
each file, only the files named run (by file name without its suffix); a name the
folder does not hold fails the run before any file runs.

Usage: run_case_tests.py --python CAD_PYTHON [--tests DIR] [--root DIR] [--heavy]
                         [--only MODULE ...]
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_observe  # noqa: E402
import unit_reads  # noqa: E402

#: The start of the line that reports a tool the run needs is missing or at another version.
MISSING_TOOL = "CANNOT RUN |"

LABEL = "run_case_tests"

#: Seconds one test file may run: the default run is about five minutes in all, and with the heavy tests the six files
#: measured 250 minutes on the hosted runner, the longest 122, so each bound is well over the longest a file takes.
FILE_SECONDS = 3600
HEAVY_FILE_SECONDS = 4 * 3600

#: What the interpreter under test prints: its Python's major.minor and each named package's installed version.
READ_BACK = (
    "import json, sys\n"
    "from importlib.metadata import PackageNotFoundError, version\n"
    "found = {}\n"
    "for name in sys.argv[1:]:\n"
    "    try:\n"
    "        found[name] = version(name)\n"
    "    except PackageNotFoundError:\n"
    "        found[name] = None\n"
    "print(json.dumps({'python': '%d.%d' % sys.version_info[:2], 'packages': found}))\n"
)


def clean_environment(base: dict) -> dict:
    """The caller's environment without what would change which tests pytest runs: every PYTEST_ variable and
    CASE_HEAVY, and with no plugin loaded just for being installed. The heavy tests are only ever this runner's
    own --heavy flag."""
    kept = {name: value for name, value in base.items() if not name.startswith("PYTEST_") and name != "CASE_HEAVY"}
    kept["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return kept


#: pytest's final summary line, with or without the rules -q drops: counts, then the time.
SUMMARY = re.compile(r"^=*\s*((?:\d+ \w+(?:, )?)+(?: \([^)]*\))?|no tests ran) in ([\d.]+)s\b", re.MULTILINE)


def summary_counts(output: str) -> tuple[dict, float | None]:
    """The counts and the seconds of pytest's final summary line alone; a line a test printed is not read."""
    found = SUMMARY.findall(output)
    if not found:
        return {}, None
    counts = {word: int(number) for number, word in re.findall(r"(\d+) (\w+)", found[-1][0])}
    return counts, float(found[-1][1])


def environment_problems(interpreter: str, pins: list[tuple[str, str]]) -> list[str]:
    """What is wrong with the CAD environment against its pins, one plain statement each; empty when it is as pinned."""
    if not os.access(interpreter, os.X_OK):
        return [f"no CAD environment at {interpreter} (task hw:cad creates it)"]
    packages = [name for name, _ in pins if name != "python"]
    try:
        done = subprocess.run([interpreter, "-c", READ_BACK, *packages], capture_output=True, text=True,
                              check=False, timeout=120, env=clean_environment(dict(os.environ)))
        found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 and done.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        found = None
    if not isinstance(found, dict):
        return [f"the CAD environment at {interpreter} could not be asked its versions"]
    problems = []
    wanted = dict(pins)
    if found.get("python") != wanted["python"]:
        problems.append(f"the CAD environment's Python is {found.get('python')}, not the pinned {wanted['python']}")
    for name in packages:
        installed = (found.get("packages") or {}).get(name)
        if installed != wanted[name]:
            problems.append(f"{name} is {installed or 'not installed'} in the CAD environment, not the pinned "
                            f"{wanted[name]}")
    return problems


def discover(directory: str) -> list[str]:
    """The case's test modules by name, in a fixed order."""
    return sorted(os.path.basename(path)[: -len(".py")] for path in glob.glob(os.path.join(directory, "test_case*.py")))


def run_module(module: str, directory: str, interpreter: str, heavy: bool) -> dict:
    started = time.monotonic()
    unit = os.path.join(directory, module + ".py")
    command = [interpreter, "-m", "pytest", "-p", "no:cacheprovider", "-q", unit]
    if heavy:
        command.append("--heavy")
    environment = unit_observe.unit_environment(clean_environment(dict(os.environ)), unit)
    try:
        done = subprocess.run(command, cwd=os.path.dirname(directory), capture_output=True, text=True, check=False,
                              env=environment, timeout=HEAVY_FILE_SECONDS if heavy else FILE_SECONDS)
        status, output, reported = done.returncode, done.stdout + done.stderr, done.stdout
    except subprocess.TimeoutExpired as error:
        partial = error.stdout.decode(errors="replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        reported = partial
        status, output = 1, f"{partial}\nthe file did not finish within {error.timeout:.0f} s and was stopped\n"
    except OSError as error:
        status, output, reported = 1, f"could not start: {error}\n", ""
    counts, timed = summary_counts(reported)
    extra = {"test_seconds": timed} if timed is not None else {}
    unit_observe.record_duration(unit, time.monotonic() - started, environment.get(unit_observe.OBSERVE_DIR), **extra)
    return {"module": module, "status": status, "tests": counts.get("passed", 0),
            "skipped": counts.get("skipped", 0), "heavy": heavy, "deselected": counts.get("deselected", 0),
            "seconds": time.monotonic() - started, "output": output}


def passed(result: dict) -> bool:
    left_out = result.get("deselected", 0) if result.get("heavy") else 0
    return result["status"] == 0 and result["tests"] > 0 and result.get("skipped", 0) == 0 and left_out == 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python", required=True, help="the CAD environment's interpreter")
    parser.add_argument("--tests", default="tests", help="the folder holding the case's test files, from the case folder")
    parser.add_argument("--root", default=os.getcwd(), help="the repository root, where the pin file is read")
    parser.add_argument("--heavy", action="store_true", help="also run the tests marked heavy")
    parser.add_argument("--only", action="append", default=[], metavar="MODULE",
                        help="run only this file, named by its file name without .py (repeatable)")
    arguments = parser.parse_args(argv)

    directory = os.path.abspath(arguments.tests)
    modules = discover(directory)
    if not modules:
        print(f"{LABEL}: FAILED: no case test file found in {directory}", file=sys.stderr)
        return 1
    if arguments.only:
        unknown = sorted(set(arguments.only) - set(modules))
        if unknown:
            print(f"{LABEL}: FAILED: no case test file {', '.join(unknown)} in {directory}", file=sys.stderr)
            return 1
        for module in modules:
            if module not in arguments.only:
                unit_observe.record_left_out(os.path.join(directory, module + ".py"),
                                             os.environ.get(unit_observe.OBSERVE_DIR))
        modules = [module for module in modules if module in arguments.only]

    try:
        pins = unit_reads.cad_pins(os.path.abspath(arguments.root))
    except (OSError, ValueError) as error:
        print(f"{MISSING_TOOL} the CAD environment's pin file cannot be read ({error})", file=sys.stderr)
        return 2
    problems = environment_problems(arguments.python, pins)
    if problems:
        for problem in problems:
            print(f"{MISSING_TOOL} {problem}. Run task hw:cad.", file=sys.stderr, flush=True)
        return 2

    started = time.monotonic()
    results = []
    for module in modules:
        result = run_module(module, directory, arguments.python, arguments.heavy)
        results.append(result)
        verdict = "ok" if passed(result) else "FAILED"
        print(f"{verdict:6} {result['module']}: {result['tests']} tests in {result['seconds']:.1f}s", flush=True)
    failed = [result for result in results if not passed(result)]
    for result in failed:
        print(f"\n--- {result['module']} (exit {result['status']}, {result['tests']} tests) ---")
        print(result["output"] or "(no output)")
        if result["tests"] == 0:
            print("the file ran no test")
        if result["skipped"]:
            print(f"the file skipped {result['skipped']} test(s); a skipped test is a failure here")
        if result["heavy"] and result["deselected"]:
            print(f"the file deselected {result['deselected']} test(s) though the heavy tests were asked for; "
                  "none may be left out")
    total = sum(result["tests"] for result in results)
    summary = (f"{len(results)} files, {total} tests, {len(failed)} failed, {time.monotonic() - started:.1f}s, one file at "
               f"a time, heavy tests {'included' if arguments.heavy else 'left out'}")
    if failed:
        print(f"{LABEL}: FAILED: {summary}: " + ", ".join(result["module"] for result in failed))
        return 1
    print(f"{LABEL}: PASSED: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
