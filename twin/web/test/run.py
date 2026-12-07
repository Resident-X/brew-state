#!/usr/bin/env python3
"""Run the viewer's tests on Node's built-in test runner, after checking Node.js is there and new enough.

    python3 twin/web/test/run.py [--node PATH]      or `task twin:test:viewer`

Node.js is named by --node, else NODE, else node on PATH, and must be
tools.MIN_NODE or newer; otherwise a `CANNOT RUN | Node.js ...` line is written
to standard error and the exit status is 2. The test files are named one by one
(every *.test.js here), since Node 24 does not take a folder. The contract test
reads twin/model/common.py with this same Python, passed to it as PYTHON.
Exit status: 0 when every test passes, 1 when one fails or none ran, 2 when Node.js cannot run.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(WEB))

import tools  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the twin viewer's tests.")
    parser.add_argument("--node", default=os.environ.get("NODE", "node"), help="Node.js, 24 or newer")
    args = parser.parse_args(argv)
    try:
        version = tools.require_node(args.node)
    except tools.CannotRun as error:
        tools.stop(error)
        return 2
    files = sorted(os.path.join("test", f) for f in os.listdir(HERE) if f.endswith(".test.js"))
    if not files:
        print("run: no *.test.js file in twin/web/test", file=sys.stderr)
        return 1
    print(f"twin viewer tests on Node.js {version}: {', '.join(files)}", flush=True)
    done = subprocess.run([args.node, "--test", *files], cwd=WEB, env=dict(os.environ, PYTHON=sys.executable))
    return 0 if done.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
