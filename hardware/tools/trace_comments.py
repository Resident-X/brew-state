#!/usr/bin/env python3
"""The trace comments of the review tooling's tests, checked against the criteria they cite.

A trace comment is a line `# <ID>.C<n>: <text>` above the test that verifies the criterion, the text being the criterion's text.
The check reads the text from the requirement graph's own files (`specs/**/<ID>.req.yaml`, read as YAML) and not through the
requirement engine, which the hosted nightly runner does not have. Text is compared with every run of white space as one space.

    trace_comments.py check [--tests <folder>] [--specs <folder>] [file ...]
    trace_comments.py write [--tests <folder>] [--specs <folder>] [file ...]

`check` prints one `FAIL` line for each comment whose text differs from its criterion's or whose criterion does not exist or is
not active, naming the file, the test and the criterion, and exits 1 when it printed any, 0 when it did not. `write` rewrites each
comment whose text differs to the criterion's full text, on the one line, and prints a `FAIL` line, exiting 1, for a comment it
cannot rewrite because its criterion does not exist or is not active. With no file named, the files are the review tooling's
tests: those of the layout caller, the review folder command, the layout review proof and the review kit.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import os
import re
import sys
from typing import Dict, List, Optional, Sequence, Tuple

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(TOOLS_DIR))
TESTS = os.path.join(TOOLS_DIR, "tests")
SPECS = os.path.join(REPO, "specs")
#: The test files whose trace comments are checked, by name in the tests folder.
FILES = ("test_review_caller_layout.py", "test_review_folder.py", "test_layout_review_proof.py", "test_review_kit_*.py")
#: A trace comment: an indented `# ` line holding a criterion id, a colon and the text.
COMMENT = re.compile(r"^(?P<lead>\s*# )(?P<id>[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\.C\d+): (?P<text>.*)$")
#: The status a criterion must hold for a comment to cite it.
ACTIVE = "active"


def collapse(text: str) -> str:
    return " ".join(str(text).split())


def default_files(tests: str = TESTS) -> List[str]:
    return sorted(os.path.join(tests, name) for name in os.listdir(tests) if any(fnmatch.fnmatch(name, pattern) for pattern in FILES))


def test_names(source: str) -> Dict[int, str]:
    """The function each line of `source` is in, the innermost one, by line number; a line in none is not in the map."""
    found: Dict[int, str] = {}
    spans: List[Tuple[int, int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            spans.append((node.lineno, node.end_lineno or node.lineno, node.name))
    # The outer functions first, so that an inner one's lines overwrite them.
    for first, last, name in sorted(spans, key=lambda span: (span[0], -span[1])):
        for line in range(first, last + 1):
            found[line] = name
    return found


def comments(path: str) -> List[Tuple[int, str, str, str]]:
    """Each trace comment of the file: its line number, the criterion id, the text it holds and the test it stands in."""
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    names = test_names(source)
    found = []
    for number, line in enumerate(source.split("\n"), 1):
        match = COMMENT.match(line)
        if match:
            found.append((number, match.group("id"), match.group("text"), names.get(number, "<module>")))
    return found


class Graph:
    """The criteria of a requirement graph's files, found by the file name `<ID>.req.yaml` and read when first cited."""

    def __init__(self, specs: str = SPECS):
        self.specs = specs
        self.paths: Dict[str, str] = {}
        for directory, _, names in os.walk(specs):
            for name in names:
                if name.endswith(".req.yaml"):
                    self.paths[name[:-len(".req.yaml")]] = os.path.join(directory, name)
        self.read: Dict[str, Optional[Tuple[str, str]]] = {}

    def criterion(self, identifier: str) -> Optional[Tuple[str, str]]:
        """The status and the text of the criterion, or None when the graph holds no file for it or the file holds no text."""
        if identifier not in self.read:
            self.read[identifier] = self.load(identifier)
        return self.read[identifier]

    def load(self, identifier: str) -> Optional[Tuple[str, str]]:
        import yaml
        path = self.paths.get(identifier)
        if path is None:
            return None
        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            return None
        return str(data.get("status")), data["text"]


def problem(path: str, number: int, test: str, identifier: str, what: str) -> str:
    return f"FAIL | {os.path.relpath(path, REPO)}:{number} | {test} | {identifier} | {what}"


def judge(path: str, graph: Graph) -> List[Tuple[str, Optional[Tuple[int, str, str]]]]:
    """Each comment of the file that is wrong: the problem line and, when the comment can be rewritten, its line number,
    the id and the text to give it."""
    found: List[Tuple[str, Optional[Tuple[int, str, str]]]] = []
    for number, identifier, text, test in comments(path):
        held = graph.criterion(identifier)
        if held is None:
            found.append((problem(path, number, test, identifier, "the requirement graph holds no such criterion"), None))
        elif held[0] != ACTIVE:
            found.append((problem(path, number, test, identifier, f"the criterion is {held[0]}, not {ACTIVE}"), None))
        elif collapse(text) != collapse(held[1]):
            found.append((problem(path, number, test, identifier, "the comment's text is not the criterion's current text"),
                          (number, identifier, collapse(held[1]))))
    return found


def check(files: Sequence[str], specs: str = SPECS) -> List[str]:
    graph = Graph(specs)
    return [line for path in files for line, _ in judge(path, graph)]


def write(files: Sequence[str], specs: str = SPECS) -> Tuple[int, List[str]]:
    """Rewrite every comment of the files whose text differs; the number rewritten and the problems that remain."""
    graph = Graph(specs)
    rewritten = 0
    remaining: List[str] = []
    for path in files:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        for line, fix in judge(path, graph):
            if fix is None:
                remaining.append(line)
                continue
            number, identifier, text = fix
            lead = COMMENT.match(lines[number - 1]).group("lead")
            lines[number - 1] = f"{lead}{identifier}: {text}"
            rewritten += 1
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines))
    return rewritten, remaining


def main(argv: Optional[Sequence[str]] = None, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("mode", choices=("check", "write"))
    parser.add_argument("files", nargs="*", help="the test files (default: the review tooling's tests)")
    parser.add_argument("--tests", default=TESTS, help="the folder of the default test files")
    parser.add_argument("--specs", default=SPECS, help="the requirement graph's folder")
    args = parser.parse_args(argv)
    files = args.files or default_files(args.tests)
    if not files:
        print("FAIL | no test file to check", file=out)
        return 1
    if args.mode == "check":
        problems = check(files, args.specs)
    else:
        rewritten, problems = write(files, args.specs)
        print(f"WRITTEN | {rewritten} comments", file=out)
    for line in problems:
        print(line, file=out)
    print(f"RESULT | {'FAIL' if problems else 'PASS'} | {len(files)} files", file=out)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
