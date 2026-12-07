#!/usr/bin/env python3
"""Build the closed-loop host bridge (PROVISIONAL, see twin/README.md).

The firmware's own host environment is the source of truth for which files are
compiled and with which flags: PlatformIO is asked for its compilation database
for the `native` environment, every entry except the host exercise's own entry
point (src/app/) is compiled here with exactly those flags, and bridge.c is
compiled with them too and linked with them.  Nothing under firmware/ is edited;
PlatformIO writes its usual ignored build files there.

Usage: python3 build.py [--out DIR] [--verbose]   (default: twin/bridge/build)
Environment: PIO names the PlatformIO executable (default: pio on PATH, then
~/.platformio/penv/bin/pio). Without PlatformIO it stops with a `CANNOT RUN | ...`
line on standard error and exit status 2.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIRMWARE = os.path.join(ROOT, "firmware")
ENVIRONMENT = "native"


def find_pio():
    for candidate in (os.path.expandvars(os.environ.get("PIO", "")), shutil.which("pio"),
                      os.path.expanduser("~/.platformio/penv/bin/pio")):
        if candidate and os.path.exists(candidate):
            return candidate
    print("CANNOT RUN | PlatformIO was not found (PIO, pio on PATH or ~/.platformio/penv/bin/pio): the bridge is "
          "built from the firmware's own host environment, so install PlatformIO as the firmware's host tier needs "
          "it and set PIO=/path/to/pio when it is elsewhere", file=sys.stderr, flush=True)
    sys.exit(2)


def flags_of(command):
    """The compiler and its flags from one compile command, without output, -c or the source."""
    words = shlex.split(command)
    compiler, rest = words[0], words[1:]
    kept, i = [], 0
    while i < len(rest):
        if rest[i] == "-o":
            i += 2
        elif rest[i] == "-c" or not rest[i].startswith("-"):
            i += 1
        else:
            kept.append(rest[i])
            i += 1
    return compiler, kept


VERBOSE = False


def run(argv, cwd):
    """Run quietly; show the command and its output only when asked or when it fails."""
    if VERBOSE:
        print("+", " ".join(shlex.quote(a) for a in argv), flush=True)
    done = subprocess.run(argv, cwd=cwd, capture_output=not VERBOSE, text=True)
    if done.returncode != 0:
        sys.stderr.write("build: failed: " + " ".join(shlex.quote(a) for a in argv) + "\n")
        sys.stderr.write((done.stdout or "") + (done.stderr or ""))
        sys.exit(done.returncode)


def main():
    parser = argparse.ArgumentParser()
    global VERBOSE
    parser.add_argument("--out", default=os.path.join(HERE, "build"))
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    VERBOSE = args.verbose
    out = os.path.abspath(args.out)

    run([find_pio(), "run", "-e", ENVIRONMENT, "-t", "compiledb"], FIRMWARE)
    with open(os.path.join(FIRMWARE, "compile_commands.json")) as handle:
        entries = json.load(handle)

    os.makedirs(out, exist_ok=True)
    objects, compiler, flags = [], None, None
    for entry in entries:
        if entry["file"].startswith("src/app/"):
            continue
        compiler, flags = flags_of(entry.get("command") or shlex.join(entry["arguments"]))
        obj = os.path.join(out, entry["file"].replace("/", "_") + ".o")
        run([compiler, "-c", *flags, "-o", obj, entry["file"]], entry["directory"])
        objects.append(obj)
    if not objects:
        sys.exit("build: the compilation database held no source to build")

    # The bridge is ours, not the firmware's: it takes the firmware's flags and
    # include paths but is not held to its -Werror.
    bridge_flags = [f for f in flags if f != "-Werror"]
    bridge_obj = os.path.join(out, "bridge.o")
    run([compiler, "-c", *bridge_flags, "-o", bridge_obj, os.path.join(HERE, "bridge.c")], FIRMWARE)
    sanitize = [f for f in flags if f.startswith(("-fsanitize", "-fno-sanitize"))]
    run([compiler, *sanitize, "-o", os.path.join(out, "bridge"), bridge_obj, *objects, "-lm"],
        FIRMWARE)
    print("built", os.path.join(out, "bridge"))


if __name__ == "__main__":
    main()
