#!/usr/bin/env python3
"""The placement and critical routing history check: a board's layout plan read against the repository's history.

The placement section and the critical routing section of a board's
layout-plan.md each say they were written before something happened to the
board: the placement before its first track, each pass of the critical routing
before the router ran. Neither is taken on its word. This command finds those
moments in the history of the board file itself, reading every version of it
reachable from HEAD, and judges each section as it stood in the commit before:

- The first track, a commit whose board carries a straight track, an arc, a
  via or a copper pour while no commit before it does. A pour is a zone on a
  copper layer that is not a rule area, an unfilled outline included; a rule
  area, a zone carrying a keepout, carries no net and is no copper, and a zone
  on a layer that is no copper is no pour. Copper in the root
  commit, first appearing on two separate lines of history, and first
  appearing in a merge commit, fail. While no commit carries any, the
  placement section is judged as it stands at HEAD.
- The first placement, the first commit whose board holds a footprint, found
  from the history alone and never from the placement section, and the plan
  in the commit before it. A footprint in the root commit, footprints first
  appearing on two separate lines of history or in a merge commit, a first
  placement that does not come before the commit the placement section is
  judged in, and no readable floorplan in the commit before it, fail.
- The plan, the floorplan in the commit the placement section is judged in,
  held to the floorplan in the commit before the first placement, comparing
  the set of region names, each region's bounds and each region's parts; no
  other text in the table is compared, the only difference allowed being a
  reference appended to a region's parts, with no bound changed and no
  reference removed or moved between regions, which the
  floorplan lists in each commit just before its footprint first appears on
  the board, that commit coming after the commit before the first placement.
  The floorplan is read as the commit before the first copper holds it, so a
  part appended only after that copper is not compared, while one appended
  before it and placed after it is still held to the plan in each commit
  just before its footprint first appears.
- The placement section, in the commit before the first track, holding at
  least two candidates and as it is now. Each candidate's commit is in the
  history, comes before the first track, holds the board, places its parts
  differently from every other candidate, by reference, position, angle and
  side and not by the bytes of the board file, and is named by its Renders;
  its recorded totals and parts outside are the measures recomputed from that
  commit's board, against the floorplan of the commit the section is judged in
  with the references the plan appended removed where the candidate's board
  does not hold them, with the placement view's own arithmetic
  (board_placement.py); its verdict table has one row for every placement
  item, each verdict pass, fail or not applicable, a not applicable only for
  an item the plan marks no; and the chosen candidate has no part outside and
  every footprint where the first track's commit holds it.
- The critical routing section's passes, numbered from 1 and only ever
  appended. Each pass's Board judged commit is on HEAD's line of history, the
  first holding critical copper and all of it locked, a later one following
  the previous pass's router commit with no unlocked copper added or changed
  between, a merge bringing it from another line among them. A pass's router
  commit is the first after its Board judged commit that adds or changes an
  unlocked track, arc or via, since the router's copper is never locked and
  every critical item is; that copper first appearing on two lines of
  history, or in a merge commit, fails. The pass is judged as it stood in the
  commit before the router's, and only the last pass may have none, when it
  is judged at HEAD; with --routed the router has run, and a last pass with
  none fails too. Every checklist item of the commit the pass is judged in
  appears in it exactly once, as a verdict row or in its list of items
  bearing on no critical net, and every fail has a later verdict with a
  commit putting it right before the router ran.

The board is read in each commit at the path it has there. Its history is the
chain of paths from the board's path at HEAD backward through the renames git
detects at its default similarity, judged for each commit against each parent;
it begins at the commit that adds the chain's file, a file deleted and added at
one path in one commit being the same board, and a commit before it, off the
chain, or not descending from it, as an earlier design's commits a merge brings
in at the same path are not, holds no board, so an earlier design that used the same folder name is not
the board's history. A commit whose lines of history give the board two paths
fails. The layout plan is read in the folder the board is in at that commit,
and its own renames are never followed. A pass differing from its state before
the router only by the board's folder name at that commit, written as its
present name, is unchanged; no other difference is excused. The practice
catalogue is read as it stood in the commit before the router's.

A commit a record cites that a squash, rebase or force-push left out of the
history is reported as not in it, so the check fails closed on a rewritten
branch. It needs git and Python only. It reads the board and its layout plan as
HEAD holds them, and refuses a board or plan that differs from HEAD, a shallow
clone, and a board it cannot read.

    board_history.py --board B.kicad_pcb [--routed] [--json]
    board_history.py --all [--json]
    board_history.py --frozen [--json]

With --frozen, run from inside the repository, the command judges one thing, and
runs on a working tree that differs from the last commit: no critical routing
pass whose router has run is changed or removed, committed or not. What is frozen
is read from the plan's history: each pass any commit of it holds is taken with
the router commit found from the pass as the commit that first recorded it gave
it, a record whose Board judged names no commit holding the board giving nothing
to find one from, a router counting only when it comes after the commit that
recorded that value and the values recorded next being tried otherwise, and, when
there is a router commit, the pass in the working tree
is held to the pass in the commit before it, the board's folder name excused as
above. The boards judged are those of every layout-plan.md the last commit holds a
`## Placement` heading in, and every other board whose plan's history holds a
routed pass. A routed pass missing from the working tree fails, and so does a
board with one whose board file, plan or placement heading is gone; a board
removed whole, its board file and plan both gone, is retired and does not fail. A
pass with no router copper after it, a new pass among them, does not fail; one
whose router cannot be told, its router copper first on more than one line of
history or in a merge commit, is held as routed to its text before every such
commit, and stays held after any later router. A board
file deleted and added again, or replaced by a board of another name, is a new
board whose predecessor's passes are not held to it. The working tree's plan is read in the folder git detects the board
renamed to, if any. A shallow clone, a repository with no commit, no board to
judge, and a plan with a placement heading beside no board or two are refused. A
board or working plan that cannot be read, or whose lines of history give it two
paths, fails; an earlier version of a plan that cannot be read records nothing.

With --all, run from inside the repository, the command judges in plain mode and
in routed mode the board of every layout-plan.md the repository tracks that holds
a `## Placement` heading, so a board that adds such a plan is judged without
another edit, and exits with the worst status; it refuses when it finds none.

Every check is one line, CHECK | <check> | PASS or FAIL | <detail>, a result
line comes last, and the exit status is the verdict: 0 when every check
passes, 1 when any fails, 2 when the command is refused. With --json the same
verdicts are printed as one JSON document. With --routed, a board on which
the router has not been shown to run, with no critical routing section or a
last pass with no router commit, fails rather than passing as router not yet
run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import board_placement  # noqa: E402
import locked_copper  # noqa: E402
import sexpr  # noqa: E402
from board_check import CannotRun, clean  # noqa: E402
from board_geometry import Unreadable  # noqa: E402

#: The design method, from the repository's root, whose catalogue gives the checklist.
METHOD = "docs/board-design-method.md"
#: The kinds of copper a pass holds locked and whose unlocked appearance is the router's commit; a zone is not one.
#: The first-copper search also counts a pour (carries_copper), which this set must not, or an unlocked non-critical
#: pour would be read as the router's commit.
TRACKS = ("track", "arc", "via")

#: What the plan compare covers, in these words wherever the compare is described: the guide, the task, the method and
#: this command's own report.
PLAN_COMPARED = "the set of region names, each region's bounds and each region's parts; no other text in the table is compared"
PLACEMENT = "Placement"
CRITICAL = "Critical routing"
CANDIDATE = re.compile(r"### Candidate (\d+)")
PASS = re.compile(r"### Pass (\d+)")
COMMIT = re.compile(r"\b[0-9a-f]{7,40}\b")
CATALOGUE_ITEM = re.compile(r"^#### ([A-Z]+-\d+)\. ", re.M)
#: The method's layout practice catalogue, from its heading to the next second-level heading. The circuit practice
#: catalogue beside it uses the same item form, and its items are the schematic review's, never the layout checklist's.
LAYOUT_CATALOGUE = re.compile(r"^## Layout practice catalogue[ \t]*\n(.*?)(?=^## |\Z)", re.M | re.S)
JUDGED_ON = re.compile(r"^- \*\*Judged on:\*\* (.*)$", re.M)
#: An item a pass lists as bearing on no critical net, with its reason: - `ITEM`: why.
LISTED = re.compile(r"^[-*]\s+`?([A-Z]+-\d+)`?:\s*\S")
#: The measures lines a candidate records: the totals and every part outside.
MEASURED = ("LENGTH | ", "CROSSINGS | ", "OUTSIDE | ")
#: One verdict of a verdict cell, and the commit it was reached at.
STEP = re.compile(r"(pass|fail|not applicable|cannot judge)(?: at ([0-9a-f]{7,40}))?")

PLACEMENT_TABLE = ["Item", "Verdict", "Rests on", "Why"]
CRITICAL_TABLE = ["Item", "Kind", "Severity", "Verdict", "Rests on", "Why"]


def field(name: str):
    return re.compile(r"^(?:[-*]\s+)?\*\*" + re.escape(name) + r"\*\*:?\s*(.*)$")


# --- The repository's history ---------------------------------------------------------


class History:
    """The commits reachable from `head`, HEAD unless given, and the files they hold, read through git."""

    def __init__(self, git: str, root: str, work: str, board: Optional[str] = None, plan: Optional[str] = None,
                 head: str = "HEAD"):
        self.git, self.root, self.work = git, root, work
        self.layouts: Dict[str, list] = {}
        listed = self.run("rev-list", "--topo-order", "--reverse", "--parents", head).split("\n")
        self.order = [line.split()[0] for line in listed if line]
        self.parents = {line.split()[0]: line.split()[1:] for line in listed if line}
        self.board, self.plan = board, plan
        #: The board's path in each commit that holds it, which `blobs`, `text`, `file`, `layout` and `copper` read in
        #: place of the path they are given; None reads every path as given. A commit off the chain holds no board.
        self.paths: Optional[Dict[str, str]] = None
        #: Each commit whose parents, or the commits after it, give the board more than one path, with the paths.
        self.conflicts: Dict[str, List[str]] = {}
        if board is not None:
            self.paths, self.conflicts = self.follow(board)

    def follow(self, board: str) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
        """The board's path in every commit it is in: the chain of paths from `board` as HEAD holds it, backward through
        the renames git detects at its default similarity, judged for each commit against each parent, the rename
        destination being the path the later commit holds. The chain ends at the commit that adds the file, and a
        commit where the parent holds the path as well is the same board changed in place, a deletion and an addition
        at the path in one commit included. Commits before the end and commits off the chain hold no board."""
        suffix = os.path.splitext(board)[1]
        wanted: Dict[str, set] = {self.order[-1]: {board}}
        paths: Dict[str, str] = {}
        conflicts: Dict[str, List[str]] = {}
        starts: List[str] = []
        for commit in reversed(self.order):
            found = wanted.get(commit)
            if not found:
                continue
            path = sorted(found)[0]
            paths[commit] = path
            if len(found) > 1:
                conflicts[commit] = sorted(found)
            parents = self.parents[commit]
            held = self.raw_blobs(parents, path)
            given = set()
            for parent in parents:
                source = path if held[parent] is not None else self.renamed_from(parent, commit, path, suffix)
                if source is not None:
                    wanted.setdefault(parent, set()).add(source)
                    given.add(source)
            if len(given) > 1:
                conflicts[commit] = sorted(given | set(conflicts.get(commit, [])))
            if not given:
                starts.append(commit)
        # A merge can bring an earlier design in at the board's own path, as a parent holding a file there. The board is
        # what descends from where it was added: of the commits that add it, those another one's descendants do not
        # reach, and the earlier design's commits are not their descendants.
        latest = [start for start in starts
                  if not any(other != start and self.is_ancestor(start, other) for other in starts)]
        kept = set()
        for start in latest:
            kept.add(start)
            kept.update(self.ancestry(start, self.order[-1]))
        return ({commit: path for commit, path in paths.items() if commit in kept},
                {commit: found for commit, found in conflicts.items() if commit in kept})

    def renamed_from(self, parent: str, commit: str, path: str, suffix: str) -> Optional[str]:
        """The path `parent` holds the file `commit` holds at `path` at, when git detects `commit` renames it there."""
        found = renames(self.run("diff-tree", "-r", "-M", "--name-status", "-z", "--no-commit-id", parent, commit,
                                 "--", f"*{suffix}"))
        return next((old for old, new in found if new == path), None)

    def moved_to(self, path: str) -> str:
        """Where the working tree holds the file HEAD holds at `path`: the path git detects it renamed to, staged or
        not, and `path` itself when it detects none."""
        found = renames(self.run("diff-index", "-r", "-M", "--name-status", "-z", "HEAD", "--",
                                 f"*{os.path.splitext(path)[1]}"))
        return next((new for old, new in found if old == path), path)

    def locate(self, commit: str, path: str) -> Optional[str]:
        """The path `commit` holds what `path` names at, None where it holds none. The board is read at the path the
        chain gives it, and the layout plan at the folder that board is in, the plan's own renames never followed; a
        commit with no board holds the plan in the folder of the board's first commit."""
        if self.paths is None:
            return path
        if path == self.board:
            return self.paths.get(commit)
        if path == self.plan:
            board = self.paths.get(commit)
            if board is None:
                board = next(self.paths[held] for held in self.order if held in self.paths)
            return os.path.join(os.path.dirname(board), os.path.basename(self.plan))
        return path

    def folder(self, commit: str) -> Optional[str]:
        """The name of the folder the board is in at `commit`, None where it holds no board."""
        where = self.locate(commit, self.board) if self.board is not None else None
        return os.path.basename(os.path.dirname(where)) if where else None

    def run(self, *args: str, stdin: Optional[str] = None) -> str:
        result = subprocess.run([self.git, "-C", self.root, *args], input=stdin, capture_output=True, text=True)
        if result.returncode != 0:
            raise CannotRun(f"git {' '.join(args[:3])} failed in {self.root}: {result.stderr.strip()}")
        return result.stdout

    def resolve(self, name: str) -> Optional[str]:
        result = subprocess.run([self.git, "-C", self.root, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"],
                                capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    def is_ancestor(self, older: str, newer: str) -> bool:
        return subprocess.run([self.git, "-C", self.root, "merge-base", "--is-ancestor", older, newer],
                              capture_output=True).returncode == 0

    def ancestry(self, older: str, newer: str) -> List[str]:
        """The commits after `older` and up to `newer` that descend from `older`, oldest first."""
        return [line for line in self.run("rev-list", "--topo-order", "--reverse", "--ancestry-path",
                                          f"{older}..{newer}").split() if line]

    def raw_blobs(self, commits: Sequence[str], path: str) -> Dict[str, Optional[str]]:
        """The object each commit holds at exactly `path`, or None where it holds none."""
        if not commits:
            return {}
        out = self.run("cat-file", "--batch-check=%(objectname) %(objecttype)",
                       stdin="".join(f"{commit}:{path}\n" for commit in commits)).splitlines()
        return {commit: (line.split()[0] if line.endswith(" blob") else None) for commit, line in zip(commits, out)}

    def blobs(self, commits: Sequence[str], path: str) -> Dict[str, Optional[str]]:
        """The object each commit holds at `path`, or None where it holds none."""
        where = {commit: self.locate(commit, path) for commit in commits}
        found: Dict[str, Optional[str]] = {commit: None for commit in commits}
        asked = [commit for commit in commits if where[commit] is not None]
        if asked:
            out = self.run("cat-file", "--batch-check=%(objectname) %(objecttype)",
                           stdin="".join(f"{commit}:{where[commit]}\n" for commit in asked)).splitlines()
            found.update({commit: (line.split()[0] if line.endswith(" blob") else None)
                          for commit, line in zip(asked, out)})
        return found

    def text(self, commit: str, path: str) -> Optional[str]:
        where = self.locate(commit, path)
        if where is None:
            return None
        result = subprocess.run([self.git, "-C", self.root, "cat-file", "blob", f"{commit}:{where}"], capture_output=True)
        if result.returncode != 0:
            return None
        try:
            return result.stdout.decode("utf-8")
        except UnicodeDecodeError as error:
            raise Unreadable(f"{path} at {commit} is not UTF-8 text ({error})") from error

    def file(self, commit: str, path: str) -> Optional[str]:
        """A file as `commit` holds it, written into the work folder; its path there, or None when it holds none."""
        text = self.text(commit, path)
        if text is None:
            return None
        local = os.path.join(self.work, commit, self.locate(commit, path) or path)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "w", encoding="utf-8") as handle:
            handle.write(text)
        return local

    def layout(self, commit: str, path: str) -> list:
        """The board as `commit` holds it; Unreadable when it holds none or it cannot be read."""
        blob = self.blobs([commit], path)[commit]
        if blob is None:
            raise Unreadable(f"{commit} holds no {path}")
        if blob not in self.layouts:
            self.layouts[blob] = locked_copper.read_layout(self.file(commit, path))
        return self.layouts[blob]

    def copper(self, commit: str, path: str) -> List[dict]:
        return locked_copper.copper(self.layout(commit, path), f"{path} at {commit}")


def renames(listed: str) -> List[Tuple[str, str]]:
    """Each rename, as (old, new), of a NUL-separated `--name-status` listing."""
    tokens = listed.split("\0")
    found, index = [], 0
    while index < len(tokens) and tokens[index]:
        status = tokens[index]
        width = 3 if status[0] in "RC" else 2
        names = tokens[index + 1:index + width]
        if status[0] == "R" and len(names) == 2:
            found.append((names[0], names[1]))
        index += width
    return found


def tracks(items: List[dict]) -> List[dict]:
    return [item for item in items if item["kind"] in TRACKS]


def on_copper(node: list) -> bool:
    """Whether the zone is drawn on a copper layer, one whose name ends in `.Cu`, as `(layer ...)` or `(layers ...)`."""
    names = []
    for key in ("layer", "layers"):
        found = sexpr.child(node, key)
        names += [str(name) for name in found[1:]] if found else []
    return any(name.endswith(".Cu") for name in names)


def pours(layout: list) -> List[list]:
    """The zones the board carries at its top level that are copper: every zone on a copper layer but a rule area, a
    zone carrying a keepout, which carries no net. A zone on a layer that is no copper, silkscreen or mask for one, is
    no pour. An unfilled outline is a pour too, since the outline is what a designer draws."""
    return [node for node in layout[1:] if sexpr.head(node) == "zone" and sexpr.child(node, "keepout") is None
            and on_copper(node)]


def references(layout: list) -> set:
    """The reference of every footprint on the board."""
    return {board_geometry.reference(node).strip() for node in sexpr.children(layout, "footprint")}


def unlocked(items: List[dict]) -> Counter:
    """The unlocked tracks, arcs and vias, each by all it is read by, counted."""
    return Counter(json.dumps(item, sort_keys=True) for item in tracks(items) if not item["locked"])


def short(commit: str) -> str:
    return commit[:12]


# --- Reading the layout plan and the method --------------------------------------------------


def section(text: Optional[str], heading: str) -> Optional[List[str]]:
    """The non-blank lines of the `## heading` section, its heading among them, up to the next `## ` heading; a heading
    given twice brings both sections' lines, each heading among them."""
    if text is None:
        return None
    found, inside = None, False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.rstrip() == f"## {heading}"
            if inside and found is None:
                found = []
        if inside and line.strip():
            found.append(line.rstrip())
    return found


def subsections(lines: List[str], pattern) -> Tuple[List[str], List[Tuple[int, List[str]]], List[str]]:
    """The lines before the first `### ` heading, each subsection `pattern` heads as (number, lines), and every other
    `### ` heading."""
    before, found, other = [], [], []
    for line in lines[1:]:
        if line.startswith("### "):
            match = pattern.fullmatch(line.strip())
            if match:
                found.append((int(match.group(1)), [line]))
                continue
            other.append(line)
        (found[-1][1] if found else before).append(line)
    return before, found, other


def table(lines: List[str], header: List[str]) -> Tuple[Optional[int], List[List[str]], List[str]]:
    """The table `header` heads in `lines`: the index of its header line, its rows, and every way it cannot be read."""
    for index, line in enumerate(lines):
        if line.strip().startswith("|") and board_placement.cells(line) == header:
            separator = board_placement.cells(lines[index + 1]) if index + 1 < len(lines) else []
            if len(separator) != len(header) or not all(re.fullmatch(r":?-+:?", cell) for cell in separator):
                return index, [], ["its verdict table has no separator row of dashes under its header"]
            rows, faults = [], []
            for row in lines[index + 2:]:
                if not row.strip().startswith("|"):
                    break
                cells = board_placement.cells(row)
                if len(cells) != len(header):
                    faults.append(f"its verdict table row '{clean(row)}' has {len(cells)} cells where its header has "
                                  f"{len(header)}")
                else:
                    rows.append(cells)
            return index, rows, faults
    return None, [], [f"it holds no verdict table headed | {' | '.join(header)} |"]


def catalogue(text: Optional[str]) -> Dict[str, str]:
    """Each layout catalogue item of the method, by identifier, with its Judged on line."""
    section = LAYOUT_CATALOGUE.search(text) if text is not None else None
    if section is None:
        return {}
    text = section.group(1)
    marks = list(CATALOGUE_ITEM.finditer(text))
    found = {}
    for index, mark in enumerate(marks):
        body = text[mark.end():marks[index + 1].start() if index + 1 < len(marks) else len(text)]
        judged = JUDGED_ON.search(body)
        found[mark.group(1)] = judged.group(1) if judged else ""
    return found


def plan_rows(text: Optional[str], header: Sequence[str]) -> List[Dict[str, str]]:
    """The rows of the layout plan's table whose header begins with `header`, each by column name."""
    lines = (text or "").splitlines()
    for index, line in enumerate(lines):
        if line.strip().startswith("|") and board_placement.cells(line)[:len(header)] == list(header):
            names = board_placement.cells(line)
            rows = []
            for row in lines[index + 2:]:
                if not row.strip().startswith("|"):
                    break
                rows.append(dict(zip(names, board_placement.cells(row))))
            return rows
    return []


def own_items(text: Optional[str]) -> Dict[str, str]:
    """The board's own items, by identifier, with their Judged on cell; none for the table's one `none` row."""
    return {row["Item"]: row.get("Judged on", "") for row in plan_rows(text, ["Item", "Applies when"])
            if row.get("Item") and row["Item"].lower() != "none"}


def fields(lines: List[str], names: Sequence[str]) -> Dict[str, Tuple[int, str]]:
    """Each named field's first line in `lines`: (its index, its value)."""
    found = {}
    for name in names:
        pattern = field(name)
        for index, line in enumerate(lines):
            match = pattern.match(line.strip())
            if match:
                found[name] = (index, match.group(1).strip())
                break
    return found


def cited(value: str) -> Optional[str]:
    match = COMMIT.search(value.replace("`", ""))
    return match.group(0) if match else None


def steps(cell: str) -> Optional[List[Tuple[str, Optional[str]]]]:
    """A verdict cell's verdicts in order, each with the commit it was reached at, or None when it cannot be read."""
    found = []
    for part in re.split(r",\s*then\s+", cell.replace("`", "").strip().lower()):
        match = STEP.fullmatch(part.strip())
        if not match:
            return None
        found.append((match.group(1), match.group(2)))
    return found


# --- The checks --------------------------------------------------------------------------


class Report:
    """Every check's verdict, in the order judged."""

    def __init__(self):
        self.checks: List[dict] = []
        self.notes: List[str] = []

    def add(self, name: str, faults: List[str], passed: str) -> bool:
        for fault in faults:
            self.checks.append({"check": name, "verdict": "FAIL", "detail": fault})
        if not faults:
            self.checks.append({"check": name, "verdict": "PASS", "detail": passed})
        return not faults

    def failed(self) -> int:
        return sum(1 for check in self.checks if check["verdict"] == "FAIL")


def first_holding(history: History, commits: List[str], holds) -> List[str]:
    """The commits of `commits`, oldest first, for which `holds` is true while it is for none of their parents among
    them: where it first appears on each line of history."""
    ever: Dict[str, bool] = {}
    firsts = []
    for commit in commits:
        here = holds(commit)
        before = any(ever.get(parent, False) for parent in history.parents[commit])
        ever[commit] = here or before
        if here and not before:
            firsts.append(commit)
    return firsts


def first_track(history: History, board: str, report: Report) -> Tuple[bool, Optional[str]]:
    """Whether any commit's board carries copper, a track, arc, via or pour, and the first commit to carry it when it
    can be told."""
    blobs = history.blobs(history.order, board)
    carries: Dict[str, bool] = {}
    faults = []

    def holds(commit: str) -> bool:
        blob = blobs[commit]
        if blob is not None and blob not in carries:
            try:
                layout = history.layout(commit, board)
                carries[blob] = bool(tracks(locked_copper.copper(layout, f"{board} at {commit}")) or pours(layout))
            except Unreadable as error:
                faults.append(f"the board at {short(commit)} cannot be read, so whether it carries copper cannot be "
                              f"told: {error}")
                carries[blob] = False
        return blob is not None and carries[blob]

    firsts = first_holding(history, history.order, holds)
    for commit in firsts:
        if not history.parents[commit]:
            faults.append(f"the root commit {short(commit)} carries a track, arc, via or pour, so nothing was "
                          "committed before the first track")
        elif len(history.parents[commit]) > 1:
            faults.append(f"a track, arc, via or pour first appears in the merge commit {short(commit)}, which none of "
                          f"its {len(history.parents[commit])} parents carries, so there is no one commit before the "
                          "first track")
    if len(firsts) > 1:
        faults.append(f"a track, arc, via or pour first appears on {len(firsts)} separate lines of history, at "
                      f"{', '.join(short(commit) for commit in firsts)}, so there is no one first track before which "
                      "the placement was recorded")
    if not firsts:
        report.add("first track", faults, "no commit carries a track, arc, via or pour yet, so the placement section is "
                                          "judged as it stands at HEAD")
        return False, None
    if report.add("first track", faults, f"{short(firsts[0])} is the first commit carrying a track, arc, via or pour, "
                                         "and the placement section is judged as it stood in the commit before it"):
        return True, firsts[0]
    return True, None


def first_placement(history: History, board: str, at: str, report: Report) -> Optional[str]:
    """The commit before the first commit whose board holds a footprint, the commit the plan is judged in, found from
    the history alone; None, with the reasons reported, when there is no one such commit."""
    blobs = history.blobs(history.order, board)
    held: Dict[str, bool] = {}

    def holds(commit: str) -> bool:
        blob = blobs[commit]
        if blob is not None and blob not in held:
            try:
                held[blob] = bool(sexpr.children(history.layout(commit, board), "footprint"))
            except Unreadable:
                held[blob] = False  # first track has already reported a board version that cannot be read
        return blob is not None and held[blob]

    firsts = first_holding(history, history.order, holds)
    faults = []
    for commit in firsts:
        if not history.parents[commit]:
            faults.append(f"the root commit {short(commit)} already holds a footprint, so no plan was committed before "
                          "the first placement")
        elif len(history.parents[commit]) > 1:
            faults.append(f"a footprint first appears in the merge commit {short(commit)}, which none of its "
                          f"{len(history.parents[commit])} parents holds, so there is no one commit before the first "
                          "placement to judge the plan in")
    if len(firsts) > 1:
        faults.append(f"a footprint first appears on {len(firsts)} separate lines of history, at "
                      f"{', '.join(short(commit) for commit in firsts)}, so there is no one first placement before "
                      "which the plan was committed")
    if not firsts:
        faults.append("no commit's board holds a footprint, so there is no placement for the plan to have come before")
    anchor = history.parents[firsts[0]][0] if len(firsts) == 1 and len(history.parents[firsts[0]]) == 1 else None
    if anchor is not None and not history.is_ancestor(anchor, at):
        faults.append(f"the commit before the first placement, {short(anchor)}, is not an ancestor of {short(at)}, the "
                      "commit the placement section is judged in, so the plan was not committed before it")
    if report.add("first placement", faults, f"{short(firsts[0]) if firsts else '?'} is the first commit whose board "
                                             "holds a footprint, and the plan is judged as it stood in the commit "
                                             "before it" + (f", {short(anchor)}" if anchor else "")):
        return anchor
    return None


def read_plan(history: History, commit: str, plan: str) -> List[dict]:
    """The floorplan of the layout plan as `commit` holds it; Unreadable when it holds none or it cannot be read."""
    local = history.file(commit, plan)
    if local is None:
        raise Unreadable(f"{plan} is not in the commit {short(commit)}")
    return board_placement.floorplan(local)


def bounds_key(region: dict):
    return None if region["bounds"] is None else sorted(tuple(rectangle) for rectangle in region["bounds"])


def plan_changes(then: List[dict], now: List[dict]) -> Tuple[List[str], Dict[str, List[str]]]:
    """How the floorplan `now` differs from `then` other than by references appended to a region's parts: every such
    difference, and the references it appends, each with the regions it is appended to."""
    faults, appended = [], {}
    names_then, names_now = [region["name"] for region in then], [region["name"] for region in now]
    if sorted(names_then) != sorted(names_now):
        faults.append(f"the floorplan's set of region names is {', '.join(names_now) or 'none'} where the plan before "
                      f"placement has {', '.join(names_then) or 'none'}")
    before = {region["name"]: region for region in then}
    listed = {part for region in then for part in region["parts"]}
    for region in now:
        was = before.get(region["name"])
        if was is None:
            continue
        if bounds_key(was) != bounds_key(region):
            faults.append(f"the region '{region['name']}' has the bounds {board_placement.bounds_text(region)} where "
                          f"the plan before placement gives {board_placement.bounds_text(was)}")
        faults += [f"{part} is listed in the region '{region['name']}' in the plan before placement and not now"
                   for part in was["parts"] if part not in region["parts"]]
        for part in region["parts"]:
            if part in was["parts"]:
                continue
            if part in listed:
                holders = [other["name"] for other in then if part in other["parts"]]
                faults.append(f"{part} is listed in the region '{region['name']}', where the plan before placement "
                              f"lists it only in {', '.join(repr(name) for name in holders)}: a reference is not moved "
                              "between regions")
            else:
                appended.setdefault(part, []).append(region["name"])
    return faults, appended


def first_commits(history: History, path: str, holds_in) -> List[str]:
    """Where `holds_in`, true of the file `path` as a commit holds it, first becomes true on each line of history."""
    blobs = history.blobs(history.order, path)
    seen: Dict[str, bool] = {}

    def holds(commit: str) -> bool:
        blob = blobs[commit]
        if blob is not None and blob not in seen:
            try:
                seen[blob] = holds_in(commit)
            except Unreadable:
                seen[blob] = False  # a version that cannot be read lists and holds nothing
        return blob is not None and seen[blob]

    return first_holding(history, history.order, holds)


def amended_in(history: History, plan: str, anchor: str, commit: str, part: str) -> bool:
    """Whether `commit` descends from `anchor` and the floorplan it holds lists `part` in a region."""
    if not history.is_ancestor(anchor, commit):
        return False
    try:
        return any(part in region["parts"] for region in read_plan(history, commit, plan))
    except Unreadable:
        return False


def judge_plan(history: History, board: str, plan: str, anchor: Optional[str], at: str, where: str,
               regions: Optional[List[dict]], unread: Optional[Unreadable], report: Report) -> Dict[str, List[str]]:
    """The floorplan in the commit the placement section is judged in, held to the one in the commit before the first
    placement; the references it appends to a region's parts, each with its regions. Without the commit before the
    first placement there is nothing to hold it to and no reference is taken as appended."""
    if anchor is None:
        return {}
    faults, appended, placed = [], {}, []
    try:
        then = read_plan(history, anchor, plan)
    except Unreadable as error:
        then = None
        faults.append(f"{plan} in the commit before the first placement ({short(anchor)}) holds no readable floorplan, "
                      f"so the plan was not committed before placement: {error}")
    if regions is None:
        faults.append(f"the floorplan in {where} cannot be read, so it cannot be held to the plan before placement: "
                      f"{unread}")
    if then is not None and regions is not None:
        faults, appended = plan_changes(then, regions)
        for part in sorted(appended):
            holders = first_commits(history, board, lambda commit, part=part: part in references(
                history.layout(commit, board)))
            if holders:
                placed.append(part)
            for holder in holders:
                parents = history.parents[holder]
                unlisted = [parent for parent in parents if not amended_in(history, plan, anchor, parent, part)]
                if unlisted or not parents:
                    faults.append(f"{part} is appended to the parts of {', '.join(repr(n) for n in appended[part])} "
                                  f"and its footprint first appears on the board at {short(holder)}, but the plan "
                                  f"does not list it, after the commit before the first placement ({short(anchor)}), "
                                  f"in {', '.join(short(parent) for parent in unlisted) or 'a commit before it'}: the "
                                  "amendment is committed after that commit and before the part is placed, and the "
                                  "plan keeps it until then")
    waiting = sorted(set(appended) - set(placed))
    if not appended:
        added = ""
    elif not waiting:
        added = f", with {', '.join(sorted(appended))} appended to its parts, each committed before its footprint first " \
                "appears on the board"
    elif not placed:
        added = f", with {', '.join(sorted(appended))} appended to its parts, none placed yet"
    else:
        added = f", with {', '.join(sorted(appended))} appended to its parts, {', '.join(sorted(placed))} committed " \
                f"before its footprint first appears on the board and {', '.join(waiting)} not placed yet"
    report.add("plan before placement", faults,
               f"the floorplan in {where} agrees with the one in the commit before the first placement "
               f"({short(anchor)}) in {PLAN_COMPARED}{added}")
    return appended


def turn_text(angle: float) -> str:
    """A turn as text, taken into [0, 360) degrees so that a turn and the same turn written another way read alike."""
    turned = angle % 360
    return f"{0.0 if turned >= 360 else turned:g}"


def coordinate_text(value: float) -> str:
    """A coordinate as text, with negative zero read as zero."""
    return f"{value + 0.0:g}"


def parts_placed(layout: list) -> Dict[str, Tuple[str, str]]:
    """Each footprint's reference, with its position, angle and side as text."""
    found = {}
    for name, node in board_placement.footprints(layout).items():
        x, y, angle = board_geometry.placement(node, f"the footprint {name}")
        side = sexpr.child(node, "layer")
        found[name] = (f"({coordinate_text(x)}, {coordinate_text(y)}) at {turn_text(angle)} degrees",
                       str(side[1]) if side and len(side) > 1 else "?")
    return found


def judge_placement(history: History, board: str, plan: str, first: Optional[str], report: Report) -> None:
    at = history.parents[first][0] if first else history.order[-1]
    where = f"the commit before the first track ({short(at)})" if first else f"HEAD ({short(at)})"
    try:
        regions, unread = read_plan(history, at, plan), None
    except Unreadable as error:
        regions, unread = None, error
    appended = judge_plan(history, board, plan, first_placement(history, board, at, report), at, where, regions, unread,
                          report)
    then = section(history.text(at, plan), PLACEMENT)
    now = section(history.text(history.order[-1], plan), PLACEMENT)
    faults = []
    if then is None:
        faults.append(f"{plan} in {where} holds no `## {PLACEMENT}` section, so the placement was not recorded "
                      + ("before the first track" if first else "yet"))
    else:
        _, candidates, other = subsections(then, CANDIDATE)
        if not candidates:
            faults.append(f"the `## {PLACEMENT}` section in {where} holds no `### Candidate` heading")
        if then != now:
            faults.append(f"the `## {PLACEMENT}` section now differs from the one in {where}"
                          + (f", first at '{clean(difference(then, now))}'" if now else ", which is now gone")
                          + "; the section is not changed after the first track")
        faults += [f"the section holds the heading '{clean(line)}', which is no `### Candidate <n>`" for line in other]
        if then.count(f"## {PLACEMENT}") > 1:
            faults.append(f"{plan} in {where} gives the heading `## {PLACEMENT}` {then.count(f'## {PLACEMENT}')} times")
    report.add("placement section", faults, f"the section in {where} holds its candidates and is the section now")
    if then is None:
        return
    _, candidates, _ = subsections(then, CANDIDATE)
    method = history.text(at, METHOD)
    plan_text = history.text(at, plan)
    listed = catalogue(method)
    own = own_items(plan_text)
    items = {item for item, judged in list(listed.items()) + list(own.items()) if "`placement`" in judged}
    report.add("placement items", [] if items else [
        f"{METHOD} and {plan} in {where} name no item whose Judged on names `placement`"
        + ("" if method is not None else f"; {where} holds no {METHOD}") + ", so the verdicts have nothing to be judged "
        "against"], f"{len(items)} placement items, from {METHOD} and {plan} in {where}")
    applies = {row.get("Item"): row.get("Applies", "").strip().lower() for row in plan_rows(plan_text, ["Item", "Applies"])}

    numbers = [number for number, _ in candidates]
    faults = [f"the section records {len(candidates)} candidate{'s' if len(candidates) != 1 else ''}, where a placement "
              "is chosen from at least two"] if len(candidates) < 2 else []
    faults += [f"candidate {number} is recorded {count} times" for number, count in Counter(numbers).items() if count > 1]
    report.add("candidates", faults, f"{len(candidates)} candidates")

    blobs, outside, placements = {}, {}, {}
    for number, lines in candidates:
        name = f"candidate {number}"
        given = fields(lines, ["Commit", "Renders", "Measures"])
        commit = resolved = None
        faults = []
        if "Commit" not in given or cited(given["Commit"][1]) is None:
            faults.append(f"{name} names no commit in a **Commit** field")
        else:
            commit = cited(given["Commit"][1])
            resolved = history.resolve(commit)
            if resolved is None:
                faults.append(f"{name}'s commit {commit} is not in this repository: a squash, rebase or force-push "
                              "leaves the commits a record cites out of its history")
            elif not history.is_ancestor(resolved, history.order[-1]):
                faults.append(f"{name}'s commit {commit} is not in this repository's history from HEAD: a squash, "
                              "rebase or force-push left it off the branch's line of history")
            elif first and (resolved == first or not history.is_ancestor(resolved, first)):
                faults.append(f"{name}'s commit {commit} does not come before the first track, {short(first)}: "
                              + ("it is the first track's commit" if resolved == first else "it is not an ancestor of it"))
            elif history.blobs([resolved], board)[resolved] is None:
                faults.append(f"{name}'s commit {commit} does not hold the board {board}")
            else:
                blobs[number] = history.blobs([resolved], board)[resolved]
        if "Renders" not in given:
            faults.append(f"{name} has no **Renders** field giving the commands that render it from its commit")
        elif commit is not None:
            end = given["Measures"][0] if "Measures" in given and given["Measures"][0] > given["Renders"][0] else len(lines)
            if commit not in "\n".join(lines[given["Renders"][0]:end]):
                faults.append(f"{name}'s **Renders** does not name its own commit, {commit}, so its view was not "
                              "rendered from it")
        report.add(f"{name} commit", faults, f"{commit} comes before the first track, holds the board and is named by "
                                             "its Renders" if first else f"{commit} is on HEAD's line of history, holds "
                                             "the board and is named by its Renders")

        faults = []
        recorded = []
        if "Measures" not in given:
            faults.append(f"{name} has no **Measures** field")
        else:
            header, _, _ = table(lines, PLACEMENT_TABLE)
            end = header if header is not None and header > given["Measures"][0] else len(lines)
            for line in lines[given["Measures"][0]:end]:
                text = line.strip().strip("`").strip()
                text = re.sub(r"^(?:[-*]\s+)?\*\*Measures\*\*:?\s*", "", text).strip("`").strip()
                if text.startswith(MEASURED):
                    recorded.append(board_placement.clean_line(text))
        if number in blobs:
            try:
                if regions is None:
                    raise Unreadable(f"the floorplan of {plan} in {where} cannot be read: {unread}")
                layout = history.layout(resolved, board)
                held = references(layout)
                measured = board_placement.measured_placement(board, plan, layout, [
                    dict(region, parts=[part for part in region["parts"] if part in held or part not in appended])
                    for region in regions])
                placements[number] = parts_placed(layout)
                outside[number] = measured["outside"]
                expected = [line for line in board_placement.measure_lines(measured) if line.startswith(MEASURED)]
                missing = sorted((Counter(expected) - Counter(recorded)).elements())
                extra = sorted((Counter(recorded) - Counter(expected)).elements())
                faults += [f"{name} does not record '{line}', which its commit measures against the floorplan in "
                           f"{where}" for line in missing]
                faults += [f"{name} records '{line}', which its commit does not measure against the floorplan in "
                           f"{where}" for line in extra]
            except Unreadable as error:
                faults.append(f"{name} cannot be measured from its commit: {error}")
        elif "Measures" in given:
            faults.append(f"{name}'s measures cannot be recomputed without a commit holding the board")
        report.add(f"{name} measures", faults, f"its totals and parts outside are those its commit measures against "
                                               f"the floorplan in {where}")

        _, rows, faults = table(lines, PLACEMENT_TABLE)
        faults = [f"{name}: {fault}" for fault in faults]
        counted = Counter(row[0].strip("`") for row in rows)
        faults += [f"{name}'s verdict table has no row for the placement item {item}" for item in sorted(items - set(counted))]
        faults += [f"{name}'s verdict table has {count} rows for {item}" for item, count in sorted(counted.items())
                   if count > 1 and item in items]
        faults += [f"{name}'s verdict table names {item}, which is no placement item" for item in sorted(set(counted) - items)]
        for row in rows:
            verdict = row[1].replace("`", "").strip().lower()
            if verdict not in ("pass", "fail", "not applicable"):
                faults.append(f"{name} gives {row[0]} the verdict '{row[1]}', not pass, fail or not applicable")
            elif verdict == "not applicable" and applies.get(row[0].strip("`")) != "no":
                faults.append(f"{name} gives {row[0]} not applicable, and the plan table does not mark it no")
        report.add(f"{name} verdicts", faults, f"one verdict for each of the {len(items)} placement items")

    seen: Dict[tuple, int] = {}
    faults = []
    for number, placed in placements.items():
        key = tuple(sorted(placed.items()))
        if key in seen:
            faults.append(f"candidates {seen[key]} and {number} place every part alike, by reference, position, angle "
                          "and side, so they are one placement")
        seen.setdefault(key, number)
    report.add("distinct candidates", faults, "no two candidates place their parts alike")

    chosen_field = fields(then, ["Chosen"]).get("Chosen")
    chosen = re.match(r"`?(?:candidate\s+)?(\d+)", chosen_field[1], re.I) if chosen_field else None
    faults, chosen_commit = [], None
    if chosen is None:
        faults.append("the section names no chosen candidate in a **Chosen** field")
    elif int(chosen.group(1)) not in numbers:
        faults.append(f"the chosen candidate, {chosen.group(1)}, is not one the section records")
    else:
        number = int(chosen.group(1))
        if number not in outside:
            faults.append(f"the chosen candidate {number} could not be measured, so it is not shown to leave no part "
                          "outside its regions")
        else:
            faults += [f"the chosen candidate {number} leaves {part['reference']} outside its regions"
                       for part in outside[number]]
        lines = dict(candidates)[number]
        commit = cited(fields(lines, ["Commit"]).get("Commit", (0, ""))[1])
        chosen_commit = history.resolve(commit) if commit and number in blobs else None
    report.add("chosen", faults, f"candidate {chosen.group(1) if chosen else '?'} is recorded and leaves no part outside")

    faults = []
    against = first or history.order[-1]
    if chosen_commit is not None:
        try:
            was, now_placed = parts_placed(history.layout(chosen_commit, board)), parts_placed(history.layout(against, board))
            for name in sorted(set(was) | set(now_placed), key=board_placement.board_views.natural):
                if name not in now_placed:
                    faults.append(f"{name} is on the board in the chosen candidate and not at {short(against)}")
                elif name not in was:
                    faults.append(f"{name} is on the board at {short(against)} and not in the chosen candidate")
                elif was[name] != now_placed[name]:
                    faults.append(f"{name} is at {' on '.join(was[name])} in the chosen candidate, and at "
                                  f"{' on '.join(now_placed[name])} at {short(against)}")
        except Unreadable as error:
            faults.append(f"the parts cannot be compared: {error}")
    elif chosen is not None:
        faults.append("the chosen candidate has no commit holding the board to compare the parts with")
    else:
        faults.append("no candidate is chosen, so no placement is shown to be the board's")
    report.add("parts at first track" if first else "parts at HEAD", faults,
               f"every footprint at {short(against)} is where the chosen candidate put it")


def in_present_folder(lines: List[str], was: Optional[str], now: Optional[str]) -> List[str]:
    """`lines` with the board's folder name at the judged commit, `was`, written as its present name, `now`, wherever it
    stands as a whole name; nothing else is changed, so no number is tolerated."""
    if not was or not now or was == now:
        return lines
    name = re.compile(r"(?<![\w.-])" + re.escape(was) + r"(?![\w.-])")
    return [name.sub(now, line) for line in lines]


def difference(old: List[str], new: List[str]) -> str:
    """The first line of `new` that `old` does not hold in its place, or the first line one holds beyond the other."""
    for was, now in zip(old, new):
        if was != now:
            return now
    longer = new if len(new) > len(old) else old
    return longer[min(len(old), len(new))] if len(old) != len(new) else ""


def board_judged(history: History, name: str, given: Dict[str, Tuple[int, str]]) -> Tuple[Optional[str], List[str]]:
    """The commit a pass's Board judged field cites, when it is on HEAD's line of history, and why not when it is
    not."""
    if "Board judged" not in given or cited(given["Board judged"][1]) is None:
        return None, [f"{name} names no commit in a **Board judged** field"]
    commit = cited(given["Board judged"][1])
    judged = history.resolve(commit)
    if judged is None:
        return None, [f"{name}'s Board judged commit {commit} is not in this repository: a squash, rebase or "
                      "force-push leaves the commits a record cites out of its history"]
    if not history.is_ancestor(judged, history.order[-1]):
        return None, [f"{name}'s Board judged commit {commit} is not in this repository's history from HEAD: "
                      "it is on another branch, or a squash, rebase or force-push left it off this one"]
    return judged, []


def router_commits(history: History, board: str, judged: str) -> List[str]:
    """Where unlocked copper the Board judged commit does not hold first appears after it, on each line of history: the
    router's commit when there is one."""
    base = unlocked(history.copper(judged, board))
    after = history.ancestry(judged, history.order[-1])
    blobs = history.blobs(after, board)
    added: Dict[str, bool] = {}

    def holds(commit: str) -> bool:
        # One reading for each version of the board; a commit holding none is read, and refused, as it is.
        blob = blobs[commit]
        if blob is None or blob not in added:
            added[blob] = bool(unlocked(history.copper(commit, board)) - base)
        return added[blob]

    return first_holding(history, after, holds)


def before_router(history: History, plan: str, number: int, text: List[str], router: str,
                  folder: Optional[str], stood: Optional[str] = None) -> List[str]:
    """How pass `number`, now reading `text` for a board in the folder named `folder`, differs from the pass in the
    commit before its router commit, or in `stood` when that is given."""
    name, stood = f"pass {number}", stood or history.parents[router][0]
    then = dict(subsections(section(history.text(stood, plan), CRITICAL) or [""], PASS)[1])
    if number not in then:
        return [f"{name} is not in {plan} in the commit before the router's, {short(router)}^, so it was not recorded "
                "before the router ran"]
    stood_text = in_present_folder(then[number], history.folder(stood), folder)
    if stood_text != text:
        return [f"{name} now differs from the pass in the commit before the router's, {short(router)}^, first at "
                f"'{clean(difference(stood_text, text))}'"]
    return []


def judge_critical(history: History, board: str, plan: str, tracked: bool, routed: bool, report: Report) -> None:
    head = history.order[-1]
    lines = section(history.text(head, plan), CRITICAL)
    if lines is None:
        if tracked:
            report.add("critical routing section", [
                f"the board carries copper, a track, arc, via or pour, and {plan} holds no `## {CRITICAL}` section; "
                "the critical routing is judged and recorded before the router runs"], "")
        elif routed:
            report.add("critical routing section", [
                f"--routed says the router has run, and no commit carries a track, arc, via or pour and {plan} holds no "
                f"`## {CRITICAL}` section"], "")
        return
    before, passes, other = subsections(lines, PASS)
    faults = [f"the section holds '{clean(line)}' before its first `### Pass` heading" for line in before]
    faults += [f"the section holds the heading '{clean(line)}', which is no `### Pass <n>`" for line in other]
    if lines.count(f"## {CRITICAL}") > 1:
        faults.append(f"{plan} gives the heading `## {CRITICAL}` {lines.count(f'## {CRITICAL}')} times")
    numbers = [number for number, _ in passes]
    if not passes:
        faults.append("the section holds no `### Pass <n>` heading")
    elif numbers != list(range(1, len(numbers) + 1)):
        faults.append(f"the passes are numbered {', '.join(str(n) for n in numbers)}, not from 1 in order; a pass is "
                      "only ever appended, never removed or renumbered")
    report.add("critical routing section", faults, f"{len(passes)} pass{'es' if len(passes) != 1 else ''}, numbered "
                                                   "from 1")
    router: Optional[str] = None
    for index, (number, text) in enumerate(passes):
        name = f"pass {number}"
        last = index == len(passes) - 1
        given = fields(text, ["Board judged", "Views"])
        judged, faults = board_judged(history, name, given)
        if "Views" not in given:
            faults.append(f"{name} has no **Views** field giving the commands that rendered its views")
        if judged is not None and index == 0:
            try:
                held = tracks(history.copper(judged, board))
                if not held:
                    faults.append(f"{name}'s Board judged commit {short(judged)} holds no track, arc or via")
                loose = [item for item in held if not item["locked"]]
                if loose:
                    faults.append(f"{name}'s Board judged commit {short(judged)} holds {len(loose)} unlocked tracks, "
                                  "arcs or vias, so its critical routing was not locked or the router had run")
            except Unreadable as error:
                faults.append(f"{name}'s Board judged commit cannot be read: {error}")
        if judged is not None and index > 0:
            if router is None:
                faults.append(f"{name} follows a pass whose router commit is not found")
            elif judged == router or not history.is_ancestor(router, judged):
                faults.append(f"{name}'s Board judged commit {short(judged)} does not follow pass {number - 1}'s router "
                              f"commit {short(router)}")
            else:
                try:
                    between = history.ancestry(router, judged)
                    line = set(between) | {router}
                    for commit in between:
                        added = unlocked(history.copper(commit, board)) - sum(
                            (unlocked(history.copper(parent, board)) for parent in history.parents[commit]
                             if parent in line), Counter())
                        if added:
                            faults.append(f"{short(commit)}, between pass {number - 1}'s router commit and {name}'s "
                                          f"Board judged commit, adds or changes {sum(added.values())} unlocked "
                                          "tracks, arcs or vias: the router ran again before the pass was judged")
                except Unreadable as error:
                    faults.append(f"the board between the passes cannot be read: {error}")
        report.add(f"{name} board judged", faults, f"{short(judged) if judged else '?'} is on HEAD's line of history "
                                                   + ("and holds critical copper, all of it locked" if index == 0 else
                                                      "and follows the previous pass's router commit with no unlocked "
                                                      "copper added between"))
        router = None
        faults, routers = [], []
        if judged is not None:
            try:
                routers = router_commits(history, board, judged)
            except Unreadable as error:
                faults.append(f"the board after {name}'s Board judged commit cannot be read: {error}")
        if len(routers) > 1:
            faults.append(f"the router's copper first appears on {len(routers)} separate lines of history after "
                          f"{name}'s Board judged commit, at {', '.join(short(commit) for commit in routers)}, so there "
                          "is no one router commit before which the pass was recorded")
        elif routers:
            router = routers[0]
            if len(history.parents[router]) > 1:
                faults.append(f"the router's copper first appears after {name}'s Board judged commit in the merge "
                              f"commit {short(router)}, joining {len(history.parents[router])} lines of history, so "
                              "there is no one commit before the router's to judge the pass in")
        stood = history.parents[router][0] if router is not None and not faults else head
        if not routers and not faults and judged is not None:
            if last and not routed:
                report.notes.append("router not yet run")
                report.add(f"{name} before router", [], "router not yet run: no commit after the Board judged commit "
                                                        "adds unlocked copper, so the pass is judged as it stands at HEAD")
            elif last:
                report.add(f"{name} before router", [f"--routed says the router has run, and no commit after {name}'s "
                                                     "Board judged commit adds unlocked copper: the router's copper is "
                                                     "not committed, or is locked"], "")
            else:
                report.add(f"{name} before router", [f"{name} has no router commit after its Board judged commit, and "
                                                     "only the last pass may have none"], "")
        elif router is not None and not faults:
            faults = before_router(history, plan, number, text, router, history.folder(head))
            report.add(f"{name} before router", faults, f"the pass is as it stood before the router's commit "
                                                        f"{short(router)}")
        else:
            report.add(f"{name} before router", faults or [f"{name}'s router commit cannot be found without its Board "
                                                           "judged commit"], "")
        judge_verdicts(history, plan, name, text, judged, router, stood, report)


def judge_verdicts(history: History, plan: str, name: str, text: List[str], judged: Optional[str],
                   router: Optional[str], stood: str, report: Report) -> None:
    head = history.order[-1]
    _, rows, faults = table(text, CRITICAL_TABLE)
    faults = [f"{name}: {fault}" for fault in faults]
    checklist = set(catalogue(history.text(stood, METHOD))) | set(own_items(history.text(stood, plan)))
    if not checklist:
        faults.append(f"{METHOD} and {plan} at {short(stood)} name no checklist item, so the pass has nothing to be "
                      "judged against")
    counted = Counter(row[0].strip("`") for row in rows)
    counted.update(match.group(1) for match in (LISTED.match(line.strip()) for line in text) if match)
    faults += [f"{name} neither judges {item} nor lists it as bearing on no critical net"
               for item in sorted(checklist - set(counted))]
    faults += [f"{name} gives {item} {count} times, in its table and its list together" for item, count in
               sorted(counted.items()) if count > 1 and item in checklist]
    faults += [f"{name} names {item}, which is no checklist item" for item in sorted(set(counted) - checklist)]
    for row in rows:
        found = steps(row[3])
        if found is None:
            faults.append(f"{name} gives {row[0]} the verdict '{row[3]}', not pass, fail, not applicable or cannot "
                          "judge, each later verdict written ', then <verdict> at <commit>'")
            continue
        for position, (verdict, _) in enumerate(found):
            after = found[position + 1] if position + 1 < len(found) else None
            if verdict == "fail" and (after is None or after[1] is None):
                faults.append(f"{name}'s fail for {row[0]} has no later verdict with the commit that put it right")
            elif verdict == "cannot judge" and after is None:
                faults.append(f"{name}'s cannot judge for {row[0]} has no later verdict")
        for verdict, commit in found[1:]:
            if commit is None:
                continue
            resolved = history.resolve(commit)
            if resolved is None or not history.is_ancestor(resolved, head):
                faults.append(f"{name} cites {commit} for {row[0]}, which is not in this repository's history from HEAD")
            elif judged is not None and (resolved == judged or not history.is_ancestor(judged, resolved)):
                faults.append(f"{name} cites {commit} for {row[0]}, which does not come after its Board judged commit")
            elif router is not None and (resolved == router or not history.is_ancestor(resolved, router)):
                faults.append(f"{name} cites {commit} for {row[0]}, which does not come before the router's commit "
                              f"{short(router)}")
    report.add(f"{name} verdicts", faults, f"every one of the {len(checklist)} checklist items at {short(stood)} judged "
                                           "or listed once, every fail put right before the router")


# --- The frozen passes ----------------------------------------------------------------------

#: What every refused change says to do instead.
APPEND = "a re-route is recorded by appending the next pass, never by editing a routed one"


def passes_of(text: Optional[str]) -> List[Tuple[int, List[str]]]:
    """Each critical routing pass of a layout plan, as (number, lines)."""
    return subsections(section(text, CRITICAL) or [""], PASS)[1]


def working_text(root: str, path: str) -> Optional[str]:
    """The file the working tree holds at `path`, None when it holds none."""
    try:
        with open(os.path.join(root, path), encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise Unreadable(f"the working tree's {path} cannot be read ({error})") from error


def recorded_routers(history: History, board: str, plan: str) -> Tuple[Dict[int, List[str]], Dict[int, List[str]]]:
    """Every critical routing pass any commit of the plan's history holds, by number, with its router commits: none
    when no router has run after it. The history read is that of the commits holding the board. A pass's router is
    found from its Board judged field as the commit that first recorded it gave it, on each line of history, a record
    whose field names no commit holding this board giving nothing to find it from. A router counts only when it comes
    after the commit that recorded the field's value; when none of the first values has such a router, the values
    recorded next are tried; so no edit after the router moves it. Beside them, by number, the commits where a router
    may have run that the history command cannot take for one router commit: copper first appearing on more than one
    line of history after the record, or in a merge commit. Such a pass has no router it can be compared before, and
    is held as routed, and stays so: no later value or router moves it."""
    commits = [commit for commit in history.order if commit in history.paths]
    blobs = history.blobs(commits, plan)
    versions: Dict[str, List[Tuple[int, List[str]]]] = {}
    judged_by: Dict[str, Optional[str]] = {}
    records: Dict[str, Dict[int, set]] = {}
    numbers = set()
    for commit in commits:
        blob = blobs[commit]
        if blob is None:
            continue
        if blob not in versions:
            try:
                versions[blob] = passes_of(history.text(commit, plan))
            except Unreadable:
                versions[blob] = []  # a version that cannot be read records nothing
        for number, text in versions[blob]:
            numbers.add(number)
            given = fields(text, ["Board judged"])
            value = given["Board judged"][1] if given else ""
            if value not in judged_by:
                judged, _ = board_judged(history, f"pass {number}", given)
                judged_by[value] = judged if judged in history.paths else None
            if judged_by[value] is not None:
                records.setdefault(commit, {}).setdefault(number, set()).add(judged_by[value])
    after: Dict[str, List[str]] = {}
    found = {}
    undecided: Dict[int, List[str]] = {}
    for number in sorted(numbers):
        routers: List[str] = []
        tried: set = set()
        while not routers and number not in undecided:
            untried = {commit: held[number] - tried for commit, held in records.items() if number in held}
            firsts = first_holding(history, history.order, lambda commit: bool(untried.get(commit)))
            if not firsts:
                break
            for commit in firsts:
                for judged in sorted(untried[commit]):
                    tried.add(judged)
                    if judged not in after:
                        after[judged] = router_commits(history, board, judged)
                    run = [router for router in after[judged]
                           if router != commit and history.is_ancestor(commit, router)]
                    if len(run) == 1 and len(history.parents[run[0]]) == 1:
                        if run[0] not in routers:
                            routers.append(run[0])
                    elif run:
                        undecided.setdefault(number, []).extend(
                            router for router in run if router not in undecided.get(number, []))
        found[number] = routers
    return found, undecided


def judge_frozen(history: History, board: str, plan: str, report: Report) -> bool:
    """Every critical routing pass the plan's history or the working tree holds: one whose router has run is held, as
    the working tree has it, to the pass in the commit before the router's. A board with such a pass also keeps its
    board file, its plan and the plan's placement heading, unless its board file and plan are both gone, when it is
    retired and nothing of it is held. Whether the history holds such a pass."""
    now_board = history.moved_to(board)
    now_plan = os.path.join(os.path.dirname(now_board), os.path.basename(plan))
    held, undecided = recorded_routers(history, board, plan)
    working = working_text(history.root, now_plan)
    now = passes_of(working)
    routed = [number for number, routers in held.items() if routers or number in undecided]
    if routed:
        gone = []
        there = os.path.isfile(os.path.join(history.root, now_board))
        if not there and working is None:
            report.add("retired", [], f"{now_board} and {now_plan} are both gone, so the board is retired")
            return True
        if not there:
            gone.append(f"the board file {now_board} is gone")
        if working is None:
            gone.append(f"{now_plan} is gone")
        elif not any(line.rstrip() == f"## {PLACEMENT}" for line in working.splitlines()):
            gone.append(f"{now_plan} holds no `## {PLACEMENT}` heading")
        if gone:
            which = ", ".join(str(number) for number in routed)
            report.add("frozen plan", [f"{now_board}: {why} while the history holds routed pass {which}; {APPEND}"
                                       for why in gone], "")
    numbers = sorted(set(held) | {number for number, _ in now})
    if not numbers:
        report.add("frozen passes", [], f"{now_plan} holds no critical routing pass")
    for number in numbers:
        name = f"pass {number}"
        routers = held.get(number, [])
        if number in undecided:
            copies = [text for found, text in now if found == number]
            missing = "" if copies else f"{name} is missing from the working tree's {now_plan}: "
            candidates = undecided[number] + [r for r in routers if r not in undecided[number]]
            why = (f"the router's copper first appears on {len(candidates)} separate lines of history, at "
                   f"{', '.join(short(c) for c in candidates)}" if len(candidates) > 1 else
                   f"the router's copper first appears in the merge commit {short(candidates[0])}")
            faults, compared = [], False
            for candidate in candidates:
                for parent in history.parents[candidate]:
                    if number not in dict(passes_of(history.text(parent, plan))):
                        continue
                    compared = True
                    for text in copies or [[]]:
                        faults += before_router(history, plan, number, text, candidate,
                                                os.path.basename(os.path.dirname(now_board)), parent)
            if not compared:
                faults.append(f"{name} is in no commit before those where its router may have run")
            faults = list(dict.fromkeys(faults))
            report.add(f"{name} frozen", [
                f"{now_board}: {missing}{fault}; the router of {name} cannot be told from history ({why}), so the "
                f"pass is held as routed; {APPEND}" for fault in faults],
                f"the pass is as it stood before each commit where its router may have run, "
                f"{', '.join(short(c) for c in candidates)}")
            continue
        if not routers:
            report.add(f"{name} frozen", [], f"no one router commit follows {name} as it was first recorded, so it is "
                                             "not frozen")
            continue
        copies = [text for found, text in now if found == number]
        missing = "" if copies else f"{name} is missing from the working tree's {now_plan}: "
        faults = []
        for router in routers:
            for text in copies or [[]]:
                faults += before_router(history, plan, number, text, router,
                                        os.path.basename(os.path.dirname(now_board)))
        report.add(f"{name} frozen", [f"{now_board}: {missing}{fault}; {APPEND}" for fault in faults],
                   f"the pass is as it stood before the router's commit {', '.join(short(r) for r in routers)}")
    return bool(routed)


# --- Running it -----------------------------------------------------------------------------


def repository_refusals(git: str, root: str) -> List[Tuple[str, str]]:
    """Why the repository's history cannot be judged at all: a shallow clone, or no commit."""
    shallow = subprocess.run([git, "-C", root, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    if shallow.stdout.strip() == "true":
        return [(root, "the repository is a shallow clone, which lacks the commits the records cite and the first "
                       "track's; fetch its whole history (git fetch --unshallow)")]
    if shallow.stdout.strip() != "false":
        return [(root, "git could not say whether the repository is a shallow clone (git 2.15 or newer can)")]
    if subprocess.run([git, "-C", root, "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True).returncode:
        return [(root, "the repository has no commit")]
    return []


def refusals(git: str, board: str) -> Tuple[Optional[str], List[Tuple[str, str]]]:
    """The top of the work tree, and every reason the history cannot be judged."""
    try:
        board_check.require_python()
        root = os.path.realpath(board_check.require_git(git, os.path.dirname(os.path.abspath(board))))
    except CannotRun as error:
        return None, [("git", str(error))]
    unjudgeable = repository_refusals(git, root)
    if unjudgeable:
        return root, unjudgeable
    rel = os.path.relpath(os.path.realpath(board), root)
    repository = board_check.Repository(root, board_check.tracked_files(git, root), git)
    found = []
    for path in (rel, os.path.join(os.path.dirname(rel), board_placement.PLAN)):
        why = repository.uncommitted(path)
        if why is not None:
            found.append((path, f"{why}; the history is judged as HEAD holds the board and its plan, so commit them"))
    if not found:
        try:
            locked_copper.read_layout(board)
        except Unreadable as error:
            found.append((rel, str(error)))
    return root, found


def judge(git: str, board: str, routed: bool = False) -> Tuple[str, Report, List[Tuple[str, str]]]:
    """The board's path from the repository's root, the verdicts, and every refusal."""
    if not os.path.isfile(board):
        return board, Report(), [(board, "there is no board file here to judge")]
    root, refused = refusals(git, board)
    report = Report()
    if refused:
        return board, report, refused
    rel = os.path.relpath(os.path.realpath(board), root)
    plan = os.path.join(os.path.dirname(rel), board_placement.PLAN)
    with tempfile.TemporaryDirectory(prefix="board-history-") as work:
        try:
            history = History(git, root, work, rel, plan)
            if history.conflicts:
                report.add("board path", [f"the lines of history through {short(commit)} give the board the paths "
                                          f"{' and '.join(paths)}, so there is no one board whose history can be "
                                          "judged" for commit, paths in sorted(history.conflicts.items())], "")
                return rel, report, []
            tracked, first = first_track(history, rel, report)
            if tracked and first is None:
                return rel, report, []
            if not tracked:
                report.notes.append("before first track")
            judge_placement(history, rel, plan, first, report)
            judge_critical(history, rel, plan, tracked, routed, report)
        except CannotRun as error:
            return rel, Report(), [(root, str(error))]
        except Unreadable as error:
            report.add("history", [str(error)], "")
    return rel, report, []


def verdict(report: Report, refused: List[Tuple[str, str]]) -> Tuple[str, int, str]:
    """The result word, the exit status and the detail of one judged board."""
    if refused:
        return "REFUSED", 2, "the history was not judged"
    if report.failed():
        return "FAIL", 1, f"{report.failed()} of {len(report.checks)} checks failed"
    return "PASS", 0, f"all {len(report.checks)} checks passed"


def with_placement(git: str, root: str, commit: Optional[str] = None) -> Tuple[List[str], List[Tuple[str, str]]]:
    """The board of every layout plan the repository tracks that holds a `## Placement` heading, as paths from the
    root, and why a plan that holds one names no board: the one tracked `.kicad_pcb` file in the plan's own folder. The
    files and the plans' text are the working tree's, or with `commit` those that commit holds."""
    listing = ["ls-files", "-z"] if commit is None else ["ls-tree", "-r", "-z", "--name-only", commit]
    tracked = subprocess.run([git, "-C", root, *listing], capture_output=True, text=True, check=True)
    files = [name for name in tracked.stdout.split("\0") if name]
    boards, unresolved = [], []
    for name in sorted(files):
        if os.path.basename(name) != board_placement.PLAN:
            continue
        try:
            if commit is None:
                with open(os.path.join(root, name), encoding="utf-8") as handle:
                    text = handle.read()
            else:
                text = subprocess.run([git, "-C", root, "cat-file", "blob", f"{commit}:{name}"], capture_output=True,
                                      check=True).stdout.decode("utf-8")
            holds = any(line.rstrip() == f"## {PLACEMENT}" for line in text.splitlines())
        except (OSError, UnicodeDecodeError):
            holds = False
        if not holds:
            continue
        folder = os.path.dirname(name)
        found = [other for other in files if other.endswith(".kicad_pcb") and os.path.dirname(other) == folder]
        if len(found) == 1:
            boards.append(found[0])
        else:
            unresolved.append((name, f"holds a `## {PLACEMENT}` heading and the folder tracks {len(found)} .kicad_pcb "
                                     "files, not the one board the history is judged for"))
    return boards, unresolved


def run_all(git: str) -> Tuple[int, str, str, List[dict]]:
    """Every board whose tracked layout plan holds a placement section, judged in plain mode and in routed mode, from the
    work tree this runs in: the worst exit status, 2 when no such board is found or one cannot be judged, its result
    word, its detail and every run."""
    try:
        root = os.path.realpath(board_check.require_git(git, os.getcwd()))
        boards, unresolved = with_placement(git, root)
    except CannotRun as error:
        boards, unresolved, root = [], [("git", str(error))], os.getcwd()
    runs = unjudged_runs(root, boards, unresolved)
    for board in boards:
        for routed in (False, True):
            judged, report, refused = judge(git, os.path.join(root, board), routed)
            runs.append(board_run(board, "routed" if routed else "plain", report, refused))
    return overall(runs)


def history_paths(git: str, root: str, spec: str) -> List[str]:
    """Every path matching `spec` that any commit of HEAD's history changes."""
    listed = subprocess.run([git, "-C", root, "log", "--full-history", "--no-renames", "--format=", "--name-only", "-z",
                             "HEAD", "--", spec], capture_output=True, text=True, check=True).stdout
    return sorted({name.lstrip("\n") for name in listed.split("\0") if name.strip()})


def plans_with_passes(git: str, root: str) -> List[str]:
    """Every layout plan path any commit has given a critical routing pass heading."""
    found = []
    for plan in history_paths(git, root, f":(glob)**/{board_placement.PLAN}"):
        if subprocess.run([git, "-C", root, "log", "--full-history", "-1", "--format=%H", "-S### Pass ", "HEAD", "--",
                           plan], capture_output=True, text=True, check=True).stdout.strip():
            found.append(plan)
    return found


def frozen_board(git: str, root: str, board: str, head: str = "HEAD") -> Tuple[dict, bool, set]:
    """One board's frozen passes, its history read from `head`: its run, whether the run must be reported (its history
    holds a routed pass, or it could not be judged), and the folders its history has had it in."""
    report, refused, routed, folders = Report(), [], False, {os.path.dirname(board)}
    plan = os.path.join(os.path.dirname(board), board_placement.PLAN)
    with tempfile.TemporaryDirectory(prefix="board-history-") as work:
        try:
            history = History(git, root, work, board, plan, head)
            folders |= {os.path.dirname(path) for path in history.paths.values()}
            if history.conflicts:
                report.add("board path", [f"{board}: the lines of history through {short(commit)} give the board "
                                          f"the paths {' and '.join(paths)}" for commit, paths in
                                          sorted(history.conflicts.items())], "")
            else:
                routed = judge_frozen(history, board, plan, report)
        except CannotRun as error:
            report, refused = Report(), [(root, str(error))]
        except Unreadable as error:
            report.add("history", [f"{board}: {error}"], "")
    return board_run(board, "frozen", report, refused), bool(routed or refused or report.failed()), folders


def run_frozen(git: str) -> Tuple[int, str, str, List[dict]]:
    """The frozen passes of every board whose layout plan the last commit holds a placement section in, and of every
    other board whose plan's history holds a routed pass, its plan, heading or board file since removed or not; judged
    from the work tree this runs in, uncommitted changes and all. The returns are those of run_all."""
    runs, unresolved, root = [], [], os.getcwd()
    try:
        board_check.require_python()
        root = os.path.realpath(board_check.require_git(git, os.getcwd()))
        refused = repository_refusals(git, root)
        if refused:
            return overall([board_run("-", "frozen", Report(), refused)])
        placed, unresolved = with_placement(git, root, "HEAD")
        tracked = subprocess.run([git, "-C", root, "ls-tree", "-r", "-z", "--name-only", "HEAD"], capture_output=True,
                                 text=True, check=True).stdout.split("\0")
        folders = {os.path.dirname(plan) for plan in plans_with_passes(git, root)}
        covered = set()
        others = [name for name in tracked if name.endswith(".kicad_pcb") and os.path.dirname(name) in folders]
        for board in placed + sorted(set(others) - set(placed)):
            run, report_it, held = frozen_board(git, root, board)
            covered |= held
            if board in placed or report_it:
                runs.append(run)
        # A folder no board's history reaches any longer: its board is gone, and is read as it was last committed.
        for folder in sorted(folders):
            if folder in covered:
                continue
            for board in history_paths(git, root, f":(glob){os.path.join(folder, '*.kicad_pcb')}"):
                last = subprocess.run([git, "-C", root, "log", "--full-history", "-1", "--format=%H",
                                       "--diff-filter=AMT", "--no-renames", "HEAD", "--", board], capture_output=True,
                                      text=True, check=True).stdout.strip()
                if not last:
                    continue
                run, report_it, held = frozen_board(git, root, board, last)
                covered |= held
                if report_it:
                    runs.append(run)
    except CannotRun as error:
        runs, unresolved = [], [("git", str(error))]
    return overall(unjudged_runs(root, [run["board"] for run in runs], unresolved) + runs)


def board_run(board: str, mode: str, report: Report, refused: List[Tuple[str, str]]) -> dict:
    result, status, detail = verdict(report, refused)
    return {"board": board, "mode": mode, "result": result, "detail": "; ".join([detail] + report.notes),
            "checks": report.checks, "status": status,
            "refusals": [{"what": what, "why": why} for what, why in refused]}


def unjudged_runs(root: str, boards: List[str], unresolved: List[Tuple[str, str]]) -> List[dict]:
    """A refused run for each plan that names no board, and one when there is no board at all."""
    runs = []
    for what, why in unresolved:
        runs.append({"board": what, "mode": "-", "result": "REFUSED", "detail": why, "checks": [],
                     "refusals": [{"what": what, "why": why}], "status": 2})
    if not boards and not unresolved:
        runs.append({"board": "-", "mode": "-", "result": "REFUSED", "checks": [], "status": 2,
                     "detail": f"no tracked {board_placement.PLAN} holds a `## {PLACEMENT}` heading, so there is no board "
                               "whose history is judged",
                     "refusals": [{"what": root, "why": f"no tracked {board_placement.PLAN} holds a `## {PLACEMENT}` "
                                                        "heading"}]})
    return runs


def overall(runs: List[dict]) -> Tuple[int, str, str, List[dict]]:
    """The worst exit status of `runs`, its result word, its detail and the runs."""
    status = max(run["status"] for run in runs)
    result = {0: "PASS", 1: "FAIL", 2: "REFUSED"}[status]
    detail = f"{len(runs)} run{'s' if len(runs) != 1 else ''}, {sum(1 for run in runs if run['status'] == 0)} passed"
    return status, result, detail, runs


def main(argv: Optional[List[str]] = None, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--git", default="git", help="git (default: git on the search path)")
    parser.add_argument("--board", help="the layout file (.kicad_pcb), with its layout-plan.md beside it")
    parser.add_argument("--all", action="store_true",
                        help="judge, in plain mode and in routed mode, the board of every layout-plan.md the repository "
                             "this runs in tracks that holds a `## Placement` heading, instead of one --board")
    parser.add_argument("--frozen", action="store_true",
                        help="judge only that no critical routing pass whose router has run is changed or removed in the "
                             "working tree, for every board with a placement section at the last commit; uncommitted "
                             "changes are judged, not refused")
    parser.add_argument("--routed", action="store_true",
                        help="the router has run: a last pass with no router commit, or no critical routing section, "
                             "fails")
    parser.add_argument("--json", action="store_true", help="print the verdicts as one JSON document")
    args = parser.parse_args(argv)
    if (args.all + args.frozen + (args.board is not None) != 1) or ((args.all or args.frozen) and args.routed):
        parser.error("give --board for one board, or --all, which judges both modes, alone, or --frozen alone")
    if args.all or args.frozen:
        status, result, detail, runs = (run_all if args.all else run_frozen)(args.git)
        if args.json:
            json.dump({"result": result, "detail": detail, "runs": [
                {key: value for key, value in run.items() if key != "status"} for run in runs]}, out, indent=1)
            out.write("\n")
            return status
        for run in runs:
            print(f"BOARD | {clean(run['board'])} | {run['mode']} | {run['result']} | {clean(run['detail'])}", file=out)
            for what_why in run["refusals"]:
                print(f"REFUSED | {clean(what_why['what'])} | {clean(what_why['why'])}", file=out)
            for check in run["checks"]:
                if check["verdict"] != "PASS":
                    print(f"CHECK | {clean(check['check'])} | {check['verdict']} | {clean(check['detail'])}", file=out)
        print(f"RESULT | {result} | {clean(detail)}", file=out)
        return status
    board, report, refused = judge(args.git, args.board, args.routed)
    result, status, detail = verdict(report, refused)
    detail = "; ".join([detail] + report.notes)
    if args.json:
        json.dump({"board": board, "result": result, "detail": detail, "checks": report.checks,
                   "refusals": [{"what": what, "why": why} for what, why in refused]}, out, indent=1)
        out.write("\n")
        return status
    for what, why in refused:
        print(f"REFUSED | {clean(what)} | {clean(why)}", file=out)
    for check in report.checks:
        print(f"CHECK | {clean(check['check'])} | {check['verdict']} | {clean(check['detail'])}", file=out)
    print(f"RESULT | {result} | {clean(detail)}", file=out)
    return status


if __name__ == "__main__":
    sys.exit(main())
