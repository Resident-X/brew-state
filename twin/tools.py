"""The tools the twin's commands and tests need, found and held to the versions the twin was verified on.

Plain Python 3.9 or newer, standard library only. Each check returns the tool's
version string or raises CannotRun with an account of what is missing and how
to get it; `stop()` prints that account as every board command prints it,
`CANNOT RUN | ...` at the start of a line of standard error, so that whoever
reads the run, a build round's gate included, can tell a missing tool from a
failing check.

KiCad is found and checked by the board check's own routine
(hardware/tools/board_check.py, `require_kicad`), so the twin needs the KiCad
version every other board task needs.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
HARDWARE_TOOLS = os.path.join(REPO, "hardware", "tools")

#: The oldest releases the twin has been verified on. Lower one only after a run on the older release.
MIN_BLENDER = (5, 3)
MIN_NODE = (24, 0)


class CannotRun(Exception):
    """A tool the command needs is missing or older than its minimum."""


def _version(text, pattern):
    found = re.search(pattern, text or "")
    return (int(found.group(1)), int(found.group(2))) if found else None


def _ask(argv):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)
    return done, ""


def require_blender(blender):
    """Blender at MIN_BLENDER or newer; its version line."""
    how = (f"Install Blender {MIN_BLENDER[0]}.{MIN_BLENDER[1]} or newer from https://www.blender.org/download/ and run "
           "the task with BLENDER=/path/to/blender when it is not on PATH (on macOS it is usually "
           "/Applications/Blender.app/Contents/MacOS/Blender).")
    done, problem = _ask([blender, "--factory-startup", "--version"])
    if done is None:
        raise CannotRun(f"Blender was not found or could not be run at '{blender}' ({problem}). {how}")
    line = next((x for x in done.stdout.splitlines() if x.startswith("Blender ")), "")
    found = _version(line, r"^Blender (\d+)\.(\d+)")
    if done.returncode != 0 or found is None:
        raise CannotRun(f"'{blender}' did not report a Blender version (exit {done.returncode}: "
                        f"{(done.stdout + done.stderr).strip()[:200]}). {how}")
    if found < MIN_BLENDER:
        raise CannotRun(f"Blender at '{blender}' is {line.strip()}, older than the "
                        f"{MIN_BLENDER[0]}.{MIN_BLENDER[1]} the twin's model build was verified on. {how}")
    return line.strip()


def require_node(node):
    """Node.js at MIN_NODE or newer; its version string."""
    how = (f"Install Node.js {MIN_NODE[0]} or newer from https://nodejs.org/ and run the task with "
           "NODE=/path/to/node when it is not on PATH.")
    done, problem = _ask([node, "--version"])
    if done is None:
        raise CannotRun(f"Node.js was not found or could not be run at '{node}' ({problem}). {how}")
    found = _version(done.stdout.strip(), r"^v(\d+)\.(\d+)")
    if done.returncode != 0 or found is None:
        raise CannotRun(f"'{node}' did not report a Node.js version (exit {done.returncode}: "
                        f"{(done.stdout + done.stderr).strip()[:200]}). {how}")
    if found < MIN_NODE:
        raise CannotRun(f"Node.js at '{node}' is {done.stdout.strip()}, older than the "
                        f"{MIN_NODE[0]} the twin's viewer tests were verified on. {how}")
    return done.stdout.strip()


def require_kicad(kicad_cli):
    """KiCad's command-line tool, found and version-checked by the board check's own routine; its version."""
    if HARDWARE_TOOLS not in sys.path:
        sys.path.insert(0, HARDWARE_TOOLS)
    import board_check

    try:
        return board_check.require_kicad(kicad_cli)
    except board_check.CannotRun as error:
        raise CannotRun(board_check.clean(str(error))) from error


def stop(error):
    """Print a CannotRun as a `CANNOT RUN | ...` line on standard error."""
    print(f"CANNOT RUN | {' '.join(str(error).split())}", file=sys.stderr, flush=True)
