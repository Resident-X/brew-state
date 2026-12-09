#!/usr/bin/env python3
"""The build round's gate: each tier only for a change that can move it, and the mutants
on the plant lines the branch changes.

A build round runs one gate, and it is the only verification a change gets
before it merges. The complete verification takes far longer than most changes
deserve, and most of that time is spent asking questions a given change cannot
have moved. So the round runs the host tier -- every build, every build-time
check, every host test and every host executable under the sanitizers, the only
tier that catches memory and undefined-behaviour defects -- in full, but only
when the branch touches something the host tier reads, and runs the emulation
tier only when the branch touches something the emulation reads. A branch that
changes only documents, the requirement graph or a board design runs neither.

The board tier runs the pre-order board check and the tests of the board tooling
without the tests that run the seeded-fault proof, which stays on demand. It
runs only when the branch changes a board design, anything a board design
reads, the board tooling, the shared tool test runner its tests run through,
the round gate's own code or the task runner's definition file, and a branch that changes none of those does not need KiCad,
the rasteriser or the font the tooling tests draw with. It is judged on the
changed paths alone: it runs when those cannot be told, or when the files the
designs read cannot be listed, and not on unknown changed lines, which only
emulation also runs on. A KiCad design file in the working tree that git does
not track counts as a change to a board design, and fails the round naming it,
since the check finds only the designs git tracks and must not pass one it
cannot see. A missing or too-old tool stops the round naming the tool, rather
than skipping the tier. The tier runs after the host and emulation tiers and
before the sweep.

First in the board tier runs the frozen-pass check, a unit of its own with its
own reads (FROZEN_READS, the history command's tests and every tracked layout
plan): it refuses a change to a critical routing pass its router has run after,
needs git and Python and no KiCad, so a missing KiCad cannot hide its verdict,
and is judged on the changed paths alone, running when they cannot be told. The
task runner hands it over among the board tasks, and the gate knows it by name
(FROZEN_PASS_TASK).

The twin tier runs after the board tier and before the sweep, as three units
each selected on the changed paths alone by what it reads: the tests of the
machine twin's model build (TWIN_MODEL_READS, with every KiCad file and every
file a board design reads, since the build exports the board designs), the
tests of its viewer (TWIN_VIEWER_READS) and the tests of its host bridge
(TWIN_BRIDGE_READS, the firmware tree among them, since the bridge is built from
the firmware's host sources). A branch that selects none of them needs no
Blender, KiCad or JavaScript runtime for them. Each runs when the changed paths
cannot be told, and a selected unit whose tool is missing or too old stops the
round naming the tool, as the board tier does.

After those, the round runs the mutation sweep restricted to the mutants on the
lines the branch changes in the sweep's population, so new plant arithmetic
meets mutation testing before it merges rather than at the next nightly run. It
never runs the full sweep: that runs nightly against main, with the rest of the
complete verification. Which files are in the population is the sweep's own
derivation from the tree, so this script hands it every changed line and the
sweep keeps the ones it draws mutants from. A branch that changes no line there
runs no sweep and does not need the mutation toolchain. A branch that does, on
a host without the toolchain, fails the round. The sweep is not reached when an
earlier tier fails.

What the round runs is named by the task runner, which hands the tasks to this
script, so the commands behind each tier exist in one place and the round and
the complete verification cannot drift apart. What decides whether emulation
runs is declared here, once: EMULATION_READS. So is what decides whether the
host tier runs: HOST_READS, the firmware tree, the task definition file, the
workflow declarations and the few other files its tests open, which the complete
verification holds to being the whole of what the tier reads by running the tier
in a tree holding only those paths. So is what decides whether the board tier runs on a path alone: BOARD_READS, the kinds of KiCad file and the
files a board design is listed as reading, which the board tooling lists
through a task of its own.

What changed is measured from the branch's merge-base with the remote-tracking
main, against the working tree, so uncommitted edits and new files not yet
committed count as much as commits do. Measuring from main's tip instead would
charge the branch with everything main gained since it branched. The
remote-tracking main is taken as the repository holds it, not fetched. A copy
left behind by the remote can mis-measure a branch, so it is kept rare by
branching from a freshly fetched main rather than checked for here. The base is named by its full reference, which a local
branch cannot shadow. When the base cannot be resolved, or the changed paths or
the changed lines cannot be read, or the lines of a changed C source or header
cannot, the gate cannot tell what changed, and it runs the emulation tier rather
than guessing that nothing did. The host tier is judged on the changed paths alone
and, when those cannot be told, it runs as well.

The changed lines come from the same measurement: a changed line is a line on
the new side of a zero-context diff from that merge-base to the working tree,
and every line of a new file not yet committed. A file counts as changed when it
has any hunk at all, one that only deletes lines and a file deleted outright
included, because the sweep's judgements about a file are tied to its lines and
a deletion moves or removes them. The diff options and environment that shape
a hunk are pinned; a content filter a repository declares in its gitattributes
is the repository's own and is applied, and this repository declares none for
the sweep's sources. When those
lines cannot be told, the emulation tier still runs as it does for any change the
gate cannot measure, the host tier is judged by the paths, which are still known,
and the sweep step then fails the round, saying
why and what to do: it cannot clear the change as touching no plant line, and
the round never runs the full sweep in place of the restricted one. A path whose
own lines alone cannot be read is handed to the sweep as such, and fails the
round only when it is in the sweep's population; a document no sweep draws from
going unread does not.

The selection is a cost measure, not a trust boundary. It guards its
measurement against git state that is unusually configured; it does not
defend against whoever rewrites the hooks, configuration or references of
the tree it runs in, who controls the gate itself. A change that escapes the
selection meets the reviews before it merges and the nightly complete
verification after.

Beside the tiers the round has one unit of the host group that is not a host
tier task: the check that the machine's generated component documents match
what regeneration gives, and, as the task's second command, the tests over the
real machine record (firmware/tools/record_tests), which fw:test does not run.
It runs after the host tier, only when a changed path is one the generator lists
as read, through a task of its own, or is one DOCS_SELECTION adds (the round
gate's selection code, the task definition file, the tests' folder, the test
runner, CLAUDE.md and firmware/README.md, which those tests open), and runs
when what changed or that listing cannot be told.

Everything it decides is printed as a plain statement -- which tiers ran, which
was skipped and why, the paths it judged by, whether the sweep ran, was skipped,
was not reached or could not run, and when it ran how many changed lines it
covered and whether it found a problem or could not look -- so whoever reads the
output can report the gate's verdict without knowing how the tasks are laid out.
The closing lines come after the sweep, so they state the whole round's verdict.
The exit status is the verdict.

Usage: round_gate.py --task <executable> --host <task> [--host <task> ...]
                     --emulation <task> [--emulation <task> ...]
                     --board <task> [--board <task> ...] --board-reads <task>
                     --sweep <task> [--docs <task> --docs-reads <task>]
                     [--twin-model <task> --twin-viewer <task> --twin-bridge <task>]
                     [--repo <dir>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Callable

import task_gate


#: The remote whose main a round is measured against, and the branch on it that
#: is main.
REMOTE = "origin"
MAIN = "main"

#: The remote-tracking branch a round is measured against, as written in what
#: the gate says.
BASE_REF = f"{REMOTE}/{MAIN}"

#: Every path the emulation tier reads, from the repository root. An entry
#: ending in "/" covers everything beneath it. The firmware tree is taken whole
#: -- sources, headers, parameter descriptions and declarations, the build
#: configuration, the tooling the build and the suite load, and the suite -- so
#: a change that reaches emulated behaviour without touching a source still
#: meets the tier. The records under docs/ are here because the emulation suite
#: fails when one goes stale against the inputs it pins, and the Taskfile
#: because it is what runs the suite. The controller boards' figures record is
#: here beside the casting-peak record it quotes, because the suite fails when
#: the peaks it quotes differ from that record's. The converter resolution and
#: settling record is here because the suite holds the converter settings the
#: artefact applies to it. The main board's pin allocation record is here
#: because the run puts the mains measurement chip on the pins it names. The
#: simulated machine takes every pin and converter channel it models from that
#: record, the main board's converter-input record and the heater wall board's
#: pin allocation record, and holds its key names to the panel pin map of the
#: machine's connector pinout record.
EMULATION_READS = (
    "firmware/",
    "docs/casting-peak.md",
    "docs/sunbeam-em7000/controller-board-design-constraints.md",
    "docs/sunbeam-em7000/converter-resolution-and-settling.json",
    "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
    "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
    "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
    "docs/sunbeam-em7000/connector-pinouts.md",
    "docs/protection-margin.md",
    "docs/parameter-dominance.md",
    "docs/parameter-identifiability.md",
    "docs/parameter-stability.md",
    "Taskfile.yml",
)


#: Every path the host tier reads, from the repository root. An entry ending in
#: "/" covers everything beneath it. The firmware tree is taken whole: the
#: sources, headers and parameter descriptions the host builds and runs, the
#: build configuration, the tooling and the tests of that tooling the tier
#: discovers and runs. The Taskfile is what names and runs every host task, and
#: the workflow declarations are read by the firmware tooling's own tests, which
#: check that the nightly runs the complete verification and that the hosted jobs
#: agree with the Taskfile, so a change to either can fail the tier. The few
#: other files are each one the tooling's tests open, named singly so that a
#: board design change does not pay for the host tier: the project instructions
#: and the hardware notes, whose text the tests check against the gate's
#: behaviour; the board check and the rasteriser's code and the board tooling
#: test they read the minimum tool versions and class names from; and
#: .gitattributes, which a test asks git about for the sweep's sources; and the
#: converter resolution and settling record with the board files it is computed
#: from, which its staleness test regenerates it from. The
#: complete verification holds this to being the whole of what the tier reads,
#: by running the tier in a git repository of the tracked files under these paths
#: and nothing else.
HOST_READS = (
    "firmware/",
    "Taskfile.yml",
    ".github/workflows/",
    "CLAUDE.md",
    ".gitattributes",
    "hardware/README.md",
    "hardware/tools/board_check.py",
    "hardware/tools/board_views.py",
    "hardware/tools/tests/board_kicad_fixtures.py",
    "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
    "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
    "hardware/sunbeam-em7000/main-board/parts-specification.yaml",
    "hardware/sunbeam-em7000/main-board/circuit-proof/C_gen_sheets.py",
    "hardware/sunbeam-em7000/main-board/circuit-proof/C_front_end_constants.py",
    "docs/sunbeam-em7000/converter-resolution-and-settling.md",
    "docs/sunbeam-em7000/converter-resolution-and-settling.json",
)

#: Every path the board tier reads that is not a KiCad file wherever it sits: the
#: hardware tree, which holds the designs and the tooling that checks them, the
#: shared test runner the tooling's tests run through, the round gate's own code, and the task runner's definition file, taken whole as
#: the emulation tier takes it. The board tooling's own files are under the
#: hardware tree, so they need no entry of their own.
BOARD_READS = (
    "hardware/",
    "firmware/tools/run_tool_tests.py",
    "firmware/tools/round_gate.py",
    "firmware/tools/task_gate.py",
    "Taskfile.yml",
)

#: The board task that is the frozen-pass check: it is selected by its own reads,
#: not the board tier's, and runs before the other board tasks.
FROZEN_PASS_TASK = "hw:frozen-passes"

#: How the round names that check.
FROZEN_UNIT = "frozen-pass check"

#: Every path the frozen-pass check reads on its name, beside every tracked
#: layout plan and the history command's test files (FROZEN_TESTS): the history
#: command, the tooling modules it imports, directly or through one it imports,
#: its tests' fixtures, the round gate's selection code and the task runner's
#: definition file.
FROZEN_READS = (
    "hardware/tools/board_history.py",
    "hardware/tools/board_check.py",
    "hardware/tools/board_geometry.py",
    "hardware/tools/board_placement.py",
    "hardware/tools/board_views.py",
    "hardware/tools/kicad_cache.py",
    "hardware/tools/locked_copper.py",
    "hardware/tools/sexpr.py",
    "hardware/tools/tests/board_history_fixtures.py",
    "hardware/tools/tests/board_fixtures.py",
    "firmware/tools/round_gate.py",
    "firmware/tools/task_gate.py",
    "Taskfile.yml",
)

#: The history command's test files.
FROZEN_TESTS = re.compile(r"hardware/tools/tests/test_board_history_[^/]*\.py")

#: The name of a board's layout plan, wherever it sits.
LAYOUT_PLAN = "layout-plan.md"

#: The files every twin unit's selection reads beside its own: the round gate's
#: selection code and the task runner's definition file, which names and runs the
#: unit, as the board tier takes them.
TWIN_GATE_FILES = (
    "firmware/tools/round_gate.py",
    "firmware/tools/task_gate.py",
    "Taskfile.yml",
)

#: Each unit's reads are the repository files its tests open, taken from the
#: tests and what they import: nothing the tests do not open, nothing they open
#: left out.
#:
#: Every path the twin's model unit (the tests of the model build) reads on its
#: name: the model's scripts and the shared tool-version checks; the machine's
#: hardware folder, which holds the board designs the build exports, the heater
#: wall board's printed case meshes it imports and the logo artwork the outside
#: module embosses; the board tooling it locates and version-checks KiCad with
#: and reads each outline through, the board fixtures and the project file its
#: synthetic designs are built from; the twin's ignore file, which a test holds
#: to keeping the generated model untracked; the twin's readme, which a test holds to the code, and the test runner it runs
#: through. Every
#: KiCad file wherever it sits, and every file the board designs are listed as
#: reading, count too (TwinUnit.boards), as they do for the board tier.
TWIN_MODEL_READS = (
    "twin/model/",
    "twin/tools.py",
    "twin/.gitignore",
    "twin/README.md",
    "hardware/sunbeam-em7000/",
    "hardware/tools/board_check.py",
    "hardware/tools/board_geometry.py",
    "hardware/tools/kicad_cache.py",
    "hardware/tools/sexpr.py",
    "hardware/tools/tests/board_fixtures.py",
    "hardware/proof/gate-proof/gate-proof.kicad_pro",
    "firmware/tools/run_tool_tests.py",
) + TWIN_GATE_FILES

#: Every path the twin's viewer unit reads: the viewer, its tests and their
#: runner, the model's shared conventions, whose manifest contract the viewer is
#: tested against, and the shared tool-version checks.
TWIN_VIEWER_READS = (
    "twin/web/",
    "twin/model/common.py",
    "twin/tools.py",
) + TWIN_GATE_FILES

#: Every path the twin's bridge unit reads: the bridge and its tests; the
#: model's shared conventions, whose manifest contract the bridge's tests hold
#: its input names to; and the firmware tree taken whole, since the bridge is
#: built from the firmware's host compilation database, which reaches the
#: sources, headers, parameter declarations, build configuration and the build
#: scripts under the firmware's tooling, and the tests run through the firmware
#: tooling's runner. A firmware-only branch so selects this unit, which needs
#: PlatformIO as the host tier does, and no other twin unit. The bridge finds
#: PlatformIO itself and imports nothing from the twin's tool-version checks.
TWIN_BRIDGE_READS = (
    "twin/bridge/",
    "twin/model/common.py",
    "firmware/",
) + TWIN_GATE_FILES


@dataclass(frozen=True)
class TwinUnit:
    """One unit of the twin tier: its key, how the round names it, what it reads,
    and whether every KiCad file and every file a board design reads count as read."""

    key: str
    title: str
    reads: tuple[str, ...]
    boards: bool = False


#: The twin tier's units, in the order the round runs them.
TWIN_UNITS = (
    TwinUnit("model", "twin model unit", TWIN_MODEL_READS, True),
    TwinUnit("viewer", "twin viewer unit", TWIN_VIEWER_READS),
    TwinUnit("bridge", "twin bridge unit", TWIN_BRIDGE_READS),
)

#: The paths that run the component document check by name, beside the paths the
#: generator lists as read: the round gate's selection code and the task
#: definition file, and what the check's second command, the tests over the real
#: machine record, opens or runs besides what the generator reads: their folder,
#: the test runner that starts them, and the project instructions and the
#: firmware notes the tests read. They are what the tests read rather than what
#: the generator reads, and they are held here, not in HOST_READS, which the
#: tests do not make grow.
DOCS_SELECTION = (
    "firmware/tools/round_gate.py",
    "firmware/tools/task_gate.py",
    "Taskfile.yml",
    "firmware/tools/record_tests/",
    "firmware/tools/run_tool_tests.py",
    "CLAUDE.md",
    "firmware/README.md",
)

#: A file KiCad writes, wherever it sits: a project, a schematic, a layout, a
#: rules file, a symbol library, a footprint file and the like. A deleted one is
#: caught by its name as much as an added one.
KICAD_FILE = re.compile(r"\.kicad_[a-z]+$")

#: The files beside a design that are not KiCad's by name but that a design is
#: held to or reads its libraries from.
BOARD_FILE_NAMES = ("sym-lib-table", "fp-lib-table", "separation-basis.yaml", "pin-allocation.yaml",
                    "controller-part.yaml", "parts-specification.yaml", "catalogue-extract.yaml")

#: The three files that make a board design. One of these in the working tree
#: that git does not track is a design the check would not see.
DESIGN_SUFFIXES = (".kicad_pro", ".kicad_sch", ".kicad_pcb")

#: What the board tooling prints for a folder it lists as read whole, written
#: at the top of the repository.
WHOLE_REPOSITORY = "./"


def reads(path: str, triggers: tuple[str, ...] = EMULATION_READS) -> bool:
    """Whether a tier reads the path, a repository-relative one: the emulation tier unless told which."""
    return any(
        path.startswith(entry) if entry.endswith("/") else path == entry
        for entry in triggers
    )


def reads_board(path: str) -> bool:
    """Whether the board tier reads the path on its name alone, a repository-relative one."""
    name = path.rsplit("/", 1)[-1]
    return (
        reads(path, BOARD_READS)
        or KICAD_FILE.search(name) is not None
        or name in BOARD_FILE_NAMES
    )


def reads_frozen(path: str, untracked: list[str]) -> bool:
    """Whether the frozen-pass check reads the path, a repository-relative one. A layout plan git does not track holds
    no pass the check could judge."""
    return (
        reads(path, FROZEN_READS)
        or FROZEN_TESTS.fullmatch(path) is not None
        or (path.rsplit("/", 1)[-1] == LAYOUT_PLAN and path not in untracked)
    )


def reads_twin(path: str, unit: TwinUnit) -> bool:
    """Whether a twin unit reads the path on its name alone, a repository-relative one."""
    name = path.rsplit("/", 1)[-1]
    return reads(path, unit.reads) or (
        unit.boards and (KICAD_FILE.search(name) is not None or name in BOARD_FILE_NAMES)
    )


def reads_listed(path: str, listed: list[str]) -> bool:
    """Whether a path is one the board tooling lists a board design as reading.

    An entry ending in "/" is a folder read whole, the repository's top level
    written as WHOLE_REPOSITORY; any other entry is one file.
    """
    return any(
        True if entry == WHOLE_REPOSITORY
        else path.startswith(entry) if entry.endswith("/")
        else path == entry
        for entry in listed
    )


@dataclass
class Change:
    """What the branch changes since its merge-base, or why that is unknown.

    `paths` is None exactly when what changed could not be told, and `problem`
    then says why. `head` and `base` are the commits measured between, as far
    as they were resolved.

    `lines` maps every changed path whose lines could be read to the new-side
    lines it changes, an empty list for a path whose hunks only delete. It is
    None when the changed lines could not be told at all, and `lines_problem`
    then says why; the paths can be known while the lines are not, and the
    change then counts as one the gate cannot tell, which runs the emulation
    tier whatever the paths are. `unreadable` maps each changed path whose own
    lines alone could not be read to why: whether that leaves a line of the
    sweep's population untold is the sweep's to say, since the population is
    its derivation. `root` is the repository's top level the paths are relative
    to. `untracked` is the files git does not track, known whether or not the changed
    paths could be told.
    """

    head: str | None
    base: str | None
    paths: list[str] | None
    problem: str = ""
    lines: dict[str, list[int]] | None = None
    lines_problem: str = ""
    root: str | None = None
    unreadable: dict[str, str] = field(default_factory=dict)
    untracked: list[str] = field(default_factory=list)

    @property
    def lines_unknown_because(self) -> str:
        """Why the changed lines could not be told, or "" when they were."""
        if self.paths is None:
            return self.problem
        return self.lines_problem if self.lines is None else ""


@dataclass
class Scope:
    """Whether the emulation tier runs, and the statement of why."""

    run_emulation: bool
    reason: str
    judged: list[str] = field(default_factory=list)


@dataclass
class BoardScope:
    """Whether the board tier runs, and the statement of why.

    `untracked` is the KiCad design files git does not track, which fail the
    round instead of the tier running.
    """

    run: bool
    reason: str
    judged: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)

    @property
    def would(self) -> str:
        """What the tier would have done had the round reached it, as a verb phrase."""
        if self.untracked:
            return "failed the round"
        return "run" if self.run else "been skipped"


#: What every diff the change is measured by asks git for, so the paths come out
#: whole and from the top level whatever the user's or the repository's
#: configuration would make of them: no relative paths, no renames, no
#: external diff program.
PATH_DIFF = ("--no-relative", "--no-renames", "--no-ext-diff")

#: What the diff the changed lines are read from asks for besides, each against
#: a setting that would otherwise move or hide a hunk: no context and no
#: context joining hunks (diff.interHunkContext), git's default algorithm and
#: hunk placement (diff.algorithm, diff.indentHeuristic), the content itself
#: rather than a conversion of it (textconv) or a "binary files differ" in place
#: of its hunks (a -diff attribute), and no colour before a hunk's header. A
#: content filter the repository declares in its gitattributes is not a diff
#: option and is applied; this repository declares none for the sweep's sources.
LINE_DIFF = PATH_DIFF + (
    "-U0", "--inter-hunk-context=0", "--diff-algorithm=myers", "--indent-heuristic",
    "--no-textconv", "--text", "--no-color",
)

#: Settings of the environment that reshape a diff whatever its command line
#: says -- GIT_DIFF_OPTS overrides -U itself -- and are dropped before git runs.
RESHAPING_ENVIRONMENT = ("GIT_DIFF_OPTS",)


def _git(repo: str, *arguments: str, text: bool = True) -> subprocess.CompletedProcess:
    environment = {
        name: value for name, value in os.environ.items() if name not in RESHAPING_ENVIRONMENT
    }
    return subprocess.run(
        ["git", "-C", repo, *arguments],
        capture_output=True, text=text, check=False, env=environment,
    )


def _split(output: str) -> list[str]:
    return [path for path in output.split("\0") if path]


def changed(repo: str, remote: str = REMOTE, main: str = MAIN) -> Change:
    """The paths the branch changes since its merge-base with the remote's main.

    The remote's main is read from the repository's remote-tracking reference,
    by its full name. The comparison is from the merge-base to the working tree, which takes in staged
    and unstaged edits, and new files git is not told to ignore are added to it.
    Renames are reported as a deletion and an addition, so a file moved out of a
    tree counts against the tree it left as well as the one it entered.
    """
    try:
        return _measure(repo, remote, main)
    except OSError as error:
        return Change(None, None, None, f"git could not be run ({error})")


def _untracked(repo: str) -> tuple[list[str], str]:
    """The files git does not track and is not told to ignore, and "" or why they could not be listed.

    This is read on its own, ahead of any measurement from a merge-base, so that
    a change the gate cannot tell still has its untracked files known.
    """
    try:
        listed = _git(
            repo, "ls-files", "--others", "--exclude-standard", "--full-name", "-z", "--", ":/"
        )
    except OSError as error:
        return [], f"git could not be run ({error})"
    if listed.returncode != 0:
        return [], listed.stderr.strip() or "git ls-files failed"
    return sorted(set(_split(listed.stdout))), ""


def _measure(repo: str, remote: str, main: str) -> Change:
    tracking = f"refs/remotes/{remote}/{main}"
    named = f"{remote}/{main}"

    new, new_problem = _untracked(repo)
    resolved = _git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if resolved.returncode != 0:
        return Change(
            None, None, None, "HEAD could not be resolved to a commit", untracked=new
        )
    head = resolved.stdout.strip()

    if _git(repo, "rev-parse", "--verify", "--quiet", f"{tracking}^{{commit}}").returncode != 0:
        return Change(
            head, None, None,
            f"there is no remote-tracking {named} ({tracking}) to measure from",
            untracked=new,
        )

    merge_base = _git(repo, "merge-base", head, tracking)
    if merge_base.returncode != 0:
        detail = merge_base.stderr.strip() or "no common ancestor"
        return Change(
            head, None, None, f"the merge-base of HEAD with {named} could not be resolved ({detail})",
            untracked=new,
        )
    base = merge_base.stdout.strip()

    diff = _git(repo, "diff", "--name-only", *PATH_DIFF, "-z", base)
    if diff.returncode != 0:
        return Change(
            head, base, None,
            f"the paths changed since {base} could not be read ({diff.stderr.strip()})",
            untracked=new,
        )
    if new_problem:
        return Change(
            head, base, None,
            f"the files not yet committed could not be read ({new_problem})",
        )
    tracked = _split(diff.stdout)
    change = Change(head, base, sorted(set(tracked) | set(new)), untracked=sorted(set(new)))
    try:
        change.root, change.lines, change.unreadable = _lines(repo, base, tracked, new)
    except LinesUnknown as error:
        change.lines_problem = str(error)
    return change


class LinesUnknown(Exception):
    """The lines a branch changes could not be told."""


#: A zero-context hunk's header: where it starts on the new side, and how many
#: lines it covers there, one when the count is left out.
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _lines(
    repo: str, base: str, tracked: list[str], new: list[str]
) -> tuple[str, dict[str, list[int]], dict[str, str]]:
    """The top level, the new-side lines each changed path changes, and the paths unread.

    A tracked path's lines are read from its own zero-context diff from the
    base to the working tree, named as a literal path from the top level so no
    character in it is read as a pattern, with the options and environment that
    shape a hunk pinned by LINE_DIFF and RESHAPING_ENVIRONMENT; a content filter
    the repository declares in its gitattributes is applied, as git applies it.
    Only the hunk headers are read, which say where each hunk sits on the new
    side and how long it is there; a hunk that only deletes has no length there
    and contributes no line, though its path still counts as changed. A new
    file's lines are all of them. A path whose own lines cannot be read is set
    apart with why, rather than leaving every other path's lines untold.
    """
    top = _git(repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        raise LinesUnknown(
            f"the repository's top level could not be resolved ({top.stderr.strip()})"
        )
    root = top.stdout.strip()

    lines: dict[str, list[int]] = {}
    unreadable: dict[str, str] = {}
    for path in tracked:
        # Read as bytes: the hunks carry the file's own content, which need not
        # be in any one encoding, and only the headers are read.
        diff = _git(repo, "diff", *LINE_DIFF, base, "--", f":(top,literal){path}", text=False)
        if diff.returncode != 0:
            unreadable[path] = (
                f"the lines {path} changes since {base} could not be read "
                f"({diff.stderr.decode(errors='replace').strip()})"
            )
            continue
        changed: list[int] = []
        for line in diff.stdout.decode(errors="replace").splitlines():
            hunk = _HUNK.match(line)
            if hunk:
                start = int(hunk.group(1))
                count = 1 if hunk.group(2) is None else int(hunk.group(2))
                changed.extend(range(start, start + count))
        lines[path] = sorted(set(changed))
    for path in new:
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            lines[path] = []
            continue
        try:
            with open(full, "rb") as handle:
                content = handle.read()
        except OSError as error:
            unreadable[path] = f"the new file {path} could not be read ({error})"
            continue
        count = content.count(b"\n") + (1 if content and not content.endswith(b"\n") else 0)
        lines[path] = list(range(1, count + 1))
    return root, lines, unreadable


#: What the sweep draws mutants from: C sources and headers. A path of any other
#: kind is never in its population, so its lines going unread leaves no line of
#: the population untold; which of these a given one is in, the sweep decides.
SWEPT_SUFFIXES = (".c", ".h")


def could_be_swept(path: str) -> bool:
    """Whether a path is of a kind the sweep's population can hold."""
    return path.endswith(SWEPT_SUFFIXES)


def unread_sources(change: Change) -> list[str]:
    """The changed paths of a kind the sweep draws from whose lines could not be read."""
    return sorted(path for path in change.unreadable if could_be_swept(path))


def scope(change: Change, base_ref: str = BASE_REF) -> Scope:
    """Whether the emulation tier runs for the change, and why."""
    at = f"HEAD {change.head}" if change.head else "HEAD"
    unknown = change.lines_unknown_because
    if unknown:
        return Scope(
            True,
            f"could not tell what changed at {at}: {unknown}. "
            "Running the emulation tier rather than skipping it.",
        )
    untold = unread_sources(change)
    if untold:
        return Scope(
            True,
            f"could not tell which lines {len(untold)} changed source(s) change at {at}, so "
            "whether the branch changes a line in the sweep's population cannot be told yet. "
            "Running the emulation tier rather than skipping it:",
            [f"{path}: {change.unreadable[path]}" for path in untold],
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads(path)]
    if read:
        return Scope(
            True,
            f"the branch changes {len(read)} path(s) the emulation tier reads, {against}:",
            read,
        )
    if not change.paths:
        return Scope(False, f"the branch changes nothing, {against}.")
    return Scope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the emulation tier reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


@dataclass
class HostScope:
    """Whether the host tier runs, and the statement of why."""

    run: bool
    reason: str
    judged: list[str] = field(default_factory=list)

    @property
    def would(self) -> str:
        """What the tier would have done had the round reached it, as a verb phrase."""
        return "run" if self.run else "been skipped"


def host_scope(change: Change, base_ref: str = BASE_REF) -> HostScope:
    """Whether the host tier runs for the change, and why.

    The tier is judged on the changed paths alone, as the board tier is, so
    changed lines that cannot be told do not make it run; changed paths that
    cannot be told do, rather than the tier being skipped on a guess.
    """
    at = f"HEAD {change.head}" if change.head else "HEAD"
    if change.paths is None:
        return HostScope(
            True,
            f"could not tell what changed at {at}: {change.problem}. "
            "Running the host tier rather than skipping it.",
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads(path, HOST_READS)]
    if read:
        return HostScope(
            True, f"the branch changes {len(read)} path(s) the host tier reads, {against}:", read
        )
    if not change.paths:
        return HostScope(False, f"the branch changes nothing, {against}.")
    return HostScope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the host tier reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


def board_scope(
    change: Change,
    listing: Callable[[], tuple[list[str] | None, str]],
    base_ref: str = BASE_REF,
) -> BoardScope:
    """Whether the board tier runs for the change, and why.

    The tier is judged on the changed paths alone, so unknown changed lines do
    not make it run; unknown changed paths do. The files the designs read are
    listed only when no changed path is already one the tier reads by its name,
    and when that listing fails the tier runs rather than being skipped on a
    guess. `listing` returns the entries and "" or None and why it failed.
    """
    at = f"HEAD {change.head}" if change.head else "HEAD"
    untracked = [path for path in change.untracked if path.endswith(DESIGN_SUFFIXES)]
    if untracked:
        measured = (
            f"measured from merge-base {change.base} with {base_ref} to {at} and the working tree"
            if change.paths is not None
            else f"whether or not what changed can be told ({change.problem})"
        )
        return BoardScope(
            True,
            f"the working tree holds {len(untracked)} KiCad design file(s) that git does not "
            f"track, {measured}. The board check finds only the designs git tracks, so it would "
            "pass without seeing them:",
            untracked,
            untracked,
        )
    if change.paths is None:
        return BoardScope(
            True,
            f"could not tell what changed at {at}: {change.problem}. "
            "Running the board tier rather than skipping it.",
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads_board(path)]
    if read:
        return BoardScope(
            True, f"the branch changes {len(read)} path(s) the board tier reads, {against}:", read
        )
    if not change.paths:
        return BoardScope(False, f"the branch changes nothing, {against}.")
    listed, problem = listing()
    if listed is None:
        return BoardScope(
            True,
            f"could not list the files the board designs read at {at} ({problem}), so whether a "
            "changed path is one of them cannot be told. Running the board tier rather than "
            "skipping it.",
        )
    read = [path for path in change.paths if reads_listed(path, listed)]
    if read:
        return BoardScope(
            True,
            f"the branch changes {len(read)} path(s) a board design reads, {against}:",
            read,
        )
    return BoardScope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the board tier reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


@dataclass
class FrozenScope:
    """Whether the frozen-pass check runs, and the statement of why."""

    run: bool
    reason: str
    judged: list[str] = field(default_factory=list)

    @property
    def would(self) -> str:
        """What the check would have done had the round reached it, as a verb phrase."""
        return "run" if self.run else "been skipped"


def frozen_scope(change: Change, base_ref: str = BASE_REF) -> FrozenScope:
    """Whether the frozen-pass check runs for the change, and why: judged on the changed paths alone, and run when
    they cannot be told."""
    at = f"HEAD {change.head}" if change.head else "HEAD"
    if change.paths is None:
        return FrozenScope(
            True,
            f"could not tell what changed at {at}: {change.problem}. "
            f"Running the {FROZEN_UNIT} rather than skipping it.",
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads_frozen(path, change.untracked)]
    if read:
        return FrozenScope(
            True, f"the branch changes {len(read)} path(s) the {FROZEN_UNIT} reads, {against}:", read
        )
    if not change.paths:
        return FrozenScope(False, f"the branch changes nothing, {against}.")
    return FrozenScope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the {FROZEN_UNIT} reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


@dataclass
class DocsScope:
    """Whether the component document check runs, and the statement of why."""

    run: bool
    reason: str
    judged: list[str] = field(default_factory=list)

    @property
    def would(self) -> str:
        """What the check would have done had the round reached it, as a verb phrase."""
        return "run" if self.run else "been skipped"


def docs_scope(
    change: Change,
    listing: Callable[[], tuple[list[str] | None, str]],
    base_ref: str = BASE_REF,
) -> DocsScope:
    """Whether the component document check runs for the change, and why.

    It is judged on the changed paths alone, as the board tier is. The files the
    generator reads are listed only when no changed path is one that runs the
    check by name, and when that listing fails or names no file the
    check runs.
    """
    at = f"HEAD {change.head}" if change.head else "HEAD"
    if change.paths is None:
        return DocsScope(
            True,
            f"could not tell what changed at {at}: {change.problem}. "
            "Running the check rather than skipping it.",
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads(path, DOCS_SELECTION)]
    if read:
        return DocsScope(
            True, f"the branch changes {len(read)} path(s) that select the check, {against}:", read
        )
    if not change.paths:
        return DocsScope(False, f"the branch changes nothing, {against}.")
    listed, problem = listing()
    if listed is not None and not listed:
        listed, problem = None, "the listing succeeded and named no file"
    if listed is None:
        return DocsScope(
            True,
            f"could not list the files the document generator reads at {at} ({problem}), so "
            "whether a changed path is one of them cannot be told. Running the check rather than "
            "skipping it.",
        )
    read = [path for path in change.paths if reads_listed(path, listed)]
    if read:
        return DocsScope(
            True,
            f"the branch changes {len(read)} path(s) the document generator reads, {against}:",
            read,
        )
    return DocsScope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the document generator reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


@dataclass
class TwinScope:
    """Whether one twin unit runs, and the statement of why."""

    run: bool
    reason: str
    judged: list[str] = field(default_factory=list)

    @property
    def would(self) -> str:
        """What the unit would have done had the round reached it, as a verb phrase."""
        return "run" if self.run else "been skipped"


def twin_scope(
    change: Change,
    unit: TwinUnit,
    listing: Callable[[], tuple[list[str] | None, str]],
    base_ref: str = BASE_REF,
) -> TwinScope:
    """Whether a twin unit runs for the change, and why.

    It is judged on the changed paths alone, as the board tier is: unknown
    changed paths run it and unknown changed lines do not. For the model unit,
    which exports the board designs, the files the designs read are listed, as
    the board tier lists them, only when no changed path is already one it reads
    by name, and when that listing fails it runs rather than being skipped on a
    guess.
    """
    at = f"HEAD {change.head}" if change.head else "HEAD"
    if change.paths is None:
        return TwinScope(
            True,
            f"could not tell what changed at {at}: {change.problem}. "
            f"Running the {unit.title} rather than skipping it.",
        )
    against = (
        f"measured from merge-base {change.base} with {base_ref} "
        f"to {at} and the working tree"
    )
    read = [path for path in change.paths if reads_twin(path, unit)]
    if read:
        return TwinScope(
            True, f"the branch changes {len(read)} path(s) the {unit.title} reads, {against}:", read
        )
    if not change.paths:
        return TwinScope(False, f"the branch changes nothing, {against}.")
    if unit.boards:
        listed, problem = listing()
        if listed is None:
            return TwinScope(
                True,
                f"could not list the files the board designs read at {at} ({problem}), so whether "
                f"a changed path is one of them cannot be told. Running the {unit.title} rather "
                "than skipping it.",
            )
        read = [path for path in change.paths if reads_listed(path, listed)]
        if read:
            return TwinScope(
                True,
                f"the branch changes {len(read)} path(s) a board design reads, which the "
                f"{unit.title} exports, {against}:",
                read,
            )
    return TwinScope(
        False,
        f"none of the {len(change.paths)} changed path(s) is one the {unit.title} reads, "
        f"{against}. Changed paths judged:",
        list(change.paths),
    )


#: How the closing lines name the check.
DOCS_UNIT = "component document check, a unit of the host group,"


def _docs_passed(chosen: DocsScope | None, name: str | None) -> None:
    """The closing statement of a check the round got past: it ran and passed, or was skipped."""
    if chosen is None:
        return
    if chosen.run:
        _statement(f"The {DOCS_UNIT} ran and passed ({name}), because", chosen)
    else:
        _statement(f"The {DOCS_UNIT} was correctly SKIPPED, because", chosen)


LABEL = "round gate"


def _say(line: str = "") -> None:
    task_gate.say(line)


def _statement(heading: str, chosen: Scope) -> None:
    _say(f"{heading} {chosen.reason}")
    for path in chosen.judged:
        _say(f"    {path}")


def _run(task: str, name: str, tier: str, repo: str) -> int:
    return task_gate.run(task, name, repo, LABEL, f"{tier} tier")


#: What every board tool writes, first on a line of its standard error, when a
#: tool it needs is missing or too old, followed by the tool and where to get it.
MISSING_TOOL = "CANNOT RUN |"


def list_reads(task: str, name: str, repo: str) -> tuple[list[str] | None, str]:
    """The files the board designs read, as the board tooling lists them, or why it could not.

    The listing is one entry per line of the task's standard output. A task that
    fails, or cannot be started, leaves the files unlisted.
    """
    status, output = task_gate.capture(task, name, repo, LABEL)
    if status != 0:
        return None, f"{name} exited with status {status}"
    return [line.strip() for line in output.splitlines() if line.strip()], ""


def _tiers(host: list[str], ran_host: bool, emulation: list[str], ran_emulation: bool,
           board: list[str], ran_board: bool, twin: list[str] | None = None) -> str:
    """The clause saying which tiers ran and passed, and the tasks each ran.

    `twin` is the twin tier's tasks that ran and passed, or None when the round
    was given no twin tier.
    """
    parts = []
    if ran_host:
        parts.append(("host", host))
    if ran_emulation:
        parts.append(("emulation", emulation))
    if ran_board:
        parts.append(("board", board))
    if twin:
        parts.append(("twin", twin))
    if not parts:
        if twin is not None:
            return "no tier ran, the host, emulation, board and twin tiers each having been skipped"
        return "no tier ran, the host, emulation and board tiers each having been skipped"
    if len(parts) == 1:
        kind, tasks = parts[0]
        return f"the {kind} tier ran and passed ({', '.join(tasks)})"
    named = [f"the {kind} tier ({', '.join(tasks)})" for kind, tasks in parts]
    if len(named) == 2:
        return f"{named[0]} and {named[1]} both ran and passed"
    return f"{', '.join(named[:-1])} and {named[-1]} all ran and passed"


#: What the sweep's restricted mode writes back for the round to read: the
#: outcome it reached, settled by the sweep from its own exit status. The exit
#: status the round sees cannot say it: a sweep that found nothing to sweep and
#: one that swept and passed both exit 0, and the task runner between the two
#: need not pass a failing status through unchanged.
PASSED = "passed"
SKIPPED = "skipped"
FOUND = "found-a-problem"
NOT_LOOKED = "could-not-look"

#: What to do about a change whose lines the round cannot tell.
UNMEASURABLE_REMEDY = (
    f"To let the round measure the change, fetch the remote's main (git fetch {REMOTE} {MAIN}) "
    f"so the remote-tracking {BASE_REF} exists and shares history with this branch, and make "
    "sure git can read the working tree; then run the round again. The round runs neither a "
    "restricted nor the full sweep in place of a change it cannot measure."
)

NOT_REACHED = "The mutation sweep was NOT REACHED, so it neither passed nor failed."

#: Where the sweep is told, through the environment, that the round asked for
#: it and where its account goes. The sweep refuses to start without the
#: changed lines when this is set, rather than run the full sweep.
ROUND_ACCOUNT_VARIABLE = "MULL_SWEEP_ROUND_ACCOUNT"


@dataclass
class Sweep:
    """What the sweep step concluded: whether it fails the round, and how to say so.

    `verdict` is the clause the closing verdict line carries, and `detail` the
    statement after it.
    """

    failed: bool
    verdict: str
    detail: str


def _covered(account: dict) -> str:
    lines, files = account.get("lines"), account.get("files")
    if isinstance(lines, int) and isinstance(files, int):
        return f" of the {lines} changed plant line(s) in {files} file(s)"
    return ""


def read_account(path: str) -> dict | None:
    """The account the sweep wrote, or None when it wrote none that can be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            account = json.load(handle)
    except (OSError, ValueError):
        return None
    return account if isinstance(account, dict) else None


def concluded(status: int, account: dict | None) -> Sweep:
    """What the sweep step concluded from the account the sweep wrote and its exit status.

    The sweep's own distinction between finding a problem and being unable to
    look is kept, and the two are worded apart so neither is reported as the
    other. The exit status is held to the account: a pass needs both, and an
    account that is missing, or that disagrees with the status, is a sweep the
    round cannot read, which fails it.
    """
    account = account or {}
    outcome = account.get("outcome")
    detail = str(account.get("detail") or "").strip()
    if status == 0 and outcome == SKIPPED:
        return Sweep(
            False,
            "the mutation sweep was correctly SKIPPED, because the branch changes no line in the "
            "sweep's population",
            "The mutation sweep was correctly SKIPPED: " + (detail or "no changed line is in it."),
        )
    if status == 0 and outcome == PASSED:
        return Sweep(
            False,
            f"the mutation sweep{_covered(account)} ran and passed",
            "The mutation sweep ran and passed: " + (detail or "every survivor is accounted for."),
        )
    if status != 0 and outcome == FOUND:
        if account.get("state") == "ran":
            return Sweep(
                True,
                f"the mutation sweep{_covered(account)} FOUND A PROBLEM (exit status {status})",
                (
                    "This is a finding, not a failure to look: the sweep's report above names each "
                    "unreviewed survivor, gap or stranded judgement. " + detail
                ).strip(),
            )
        return Sweep(
            True,
            f"the mutation sweep FOUND A PROBLEM before drawing any mutant (exit status {status})",
            "This is a finding, not a failure to look: the sweep's output above says what it "
            "found in the population it derives.",
        )
    if status != 0 and outcome == NOT_LOOKED:
        if account.get("lines_unknown"):
            return Sweep(
                True,
                f"the mutation sweep COULD NOT RUN (exit status {status}), because the round could "
                "not tell which plant lines the branch changes",
                detail or "Its output above names the source whose lines could not be read.",
            )
        if account.get("toolchain_missing"):
            return Sweep(
                True,
                f"the mutation sweep COULD NOT RUN (exit status {status}): the branch changes lines "
                "in the sweep's population and the mutation toolchain the sweep needs is MISSING "
                "on this host",
                "The sweep could not look, so it neither passed nor found a problem. "
                + (detail or "Its output above says which tool was not found."),
            )
        return Sweep(
            True,
            f"the mutation sweep COULD NOT LOOK (exit status {status}), so it neither passed nor "
            "found a problem",
            detail or "Its output above says why.",
        )
    return Sweep(
        True,
        f"the mutation sweep COULD NOT RUN: it exited with status {status} and left no account the "
        "round can read of whether it swept, skipped or found a problem",
        "This is the sweep being unable to look, not a finding. Its output above is all there is.",
    )


def write_changed_lines(path: str, change: Change) -> None:
    """Write the changed lines where the sweep's restricted mode reads them.

    The top level is given with them because the paths are relative to it and
    the sweep runs from its own project directory below it. The paths whose
    lines could not be read go with them, so the sweep -- whose population it
    is -- can refuse to run when one of them is in it.
    """
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(
            {"root": change.root, "base": change.base, "head": change.head, "files": change.lines,
             "unreadable": change.unreadable},
            handle, sort_keys=True,
        )


def sweep_step(task: str, name: str, repo: str, change: Change) -> Sweep:
    """Run the sweep over the lines the branch changes, or fail when they cannot be told."""
    unknown = change.lines_unknown_because
    if unknown:
        _say(
            f"round gate: NOT running {name} (mutation sweep): the round could not tell which "
            f"plant lines the branch changes ({unknown})"
        )
        return Sweep(
            True,
            "the mutation sweep COULD NOT RUN, because the round could not tell which plant lines "
            "the branch changes",
            f"Cause: {unknown}. {UNMEASURABLE_REMEDY}",
        )
    with tempfile.TemporaryDirectory() as handover:
        changed_lines = os.path.join(handover, "changed-lines.json")
        account_path = os.path.join(handover, "sweep-account.json")
        write_changed_lines(changed_lines, change)
        lines = sum(len(changed) for changed in change.lines.values())
        _say(
            f"round gate: running {name} (mutation sweep) over the {lines} changed line(s) in "
            f"{len(change.lines)} changed path(s); the sweep keeps the ones in its population"
        )
        # The account's place goes in the environment as well as the
        # arguments: the arguments reach the sweep only if its task forwards
        # them, and the environment reaches it regardless, so a restriction lost
        # on the way is refused by the sweep rather than run as the full sweep.
        status = task_gate.invoke(
            task, name, repo, LABEL,
            ("--", "--changed-lines", changed_lines, "--changed-lines-result", account_path),
            env={**os.environ, ROUND_ACCOUNT_VARIABLE: account_path},
        )
        account = read_account(account_path)
    _say(f"round gate: {name} exited with status {status}")
    return concluded(status, account)


def gate(
    task: str, host: list[str], emulation: list[str], board: list[str], board_reads: str,
    sweep: str, repo: str, docs: str | None = None, docs_reads: str | None = None,
    twin: dict[str, str] | None = None,
) -> int:
    """Run the round, print what it did and why, and return its exit status.

    `twin` maps each twin unit's key to its task; None gives the round no twin tier.
    """
    change = changed(repo)
    chosen = scope(change)
    chosen_host = host_scope(change)
    # The files the board designs read are listed at most once, for the board
    # tier and the twin's model unit alike.
    listed: list[tuple[list[str] | None, str]] = []

    def board_listing() -> tuple[list[str] | None, str]:
        if not listed:
            listed.append(list_reads(task, board_reads, repo))
        return listed[0]

    chosen_board = board_scope(change, board_listing)
    frozen = FROZEN_PASS_TASK if FROZEN_PASS_TASK in board else None
    kicad = [name for name in board if name != FROZEN_PASS_TASK]
    chosen_frozen = frozen_scope(change) if frozen else None
    frozen_runs = chosen_frozen is not None and chosen_frozen.run
    # What the board tier runs when all of it passes.
    ran_board = ([frozen] if frozen_runs else []) + (kicad if chosen_board.run else [])
    board_skipped = (
        "The board tier's other units were correctly SKIPPED, because" if frozen_runs
        else "The board tier was correctly SKIPPED, because"
    )

    def frozen_not_reached(after: str) -> None:
        """The frozen-pass check, stated as not reached and what it would have done had `after` passed."""
        if chosen_frozen is not None:
            _statement(
                f"The {FROZEN_UNIT} ({frozen}) was NOT REACHED, so it neither passed nor failed. Had "
                f"{after} passed, it would have {chosen_frozen.would}, because",
                chosen_frozen,
            )

    def frozen_passed() -> None:
        """The closing statement of a check the round got past: it ran and passed, or was skipped."""
        if frozen_runs:
            _statement(f"The {FROZEN_UNIT} ran and passed ({frozen}), because", chosen_frozen)
        elif chosen_frozen is not None:
            _statement(f"The {FROZEN_UNIT} was correctly SKIPPED, because", chosen_frozen)

    chosen_twin = [
        (unit, twin[unit.key], twin_scope(change, unit, board_listing)) for unit in TWIN_UNITS
    ] if twin else []

    def twin_not_reached(after: str) -> None:
        """Each twin unit, stated as not reached and what it would have done had `after` passed."""
        for unit, name, chosen_unit in chosen_twin:
            _statement(
                f"The {unit.title} ({name}) was NOT REACHED, so it neither passed nor failed. Had "
                f"{after} passed, it would have {chosen_unit.would}, because",
                chosen_unit,
            )

    chosen_docs = (
        docs_scope(change, lambda: list_reads(task, docs_reads, repo)) if docs else None
    )
    _say(
        "round gate: the host tier runs only for a change to something it reads, the firmware "
        "tree, the task definition file, the workflow declarations or the few other files its "
        "tests open; the emulation tier runs "
        "only for a change it reads; the board tier runs only for a change to a board design, "
        "anything one reads, the board check or the round gate itself; then the mutation sweep "
        "runs over the mutants on the plant lines the branch changes, and never over the full "
        "population. Each of them runs anyway when the round cannot tell what changed."
    )
    _statement(
        "round gate: host tier WILL RUN, because" if chosen_host.run
        else "round gate: host tier WILL BE SKIPPED, because",
        chosen_host,
    )
    _statement(
        "round gate: emulation tier WILL RUN, because" if chosen.run_emulation
        else "round gate: emulation tier WILL BE SKIPPED, because",
        chosen,
    )
    _statement(
        "round gate: board tier WILL FAIL THE ROUND, because" if chosen_board.untracked
        else "round gate: board tier WILL RUN, because" if chosen_board.run
        else "round gate: board tier WILL BE SKIPPED, because",
        chosen_board,
    )
    if chosen_frozen is not None:
        _statement(
            f"round gate: {FROZEN_UNIT} ({frozen}), first in the board tier and needing no KiCad, "
            + ("WILL RUN, because" if chosen_frozen.run else "WILL BE SKIPPED, because"),
            chosen_frozen,
        )
    if chosen_twin:
        _say(
            "round gate: after the board tier, the twin tier's three units, the tests of the model "
            "build, of the viewer and of the bridge, each run only for a change to a path that unit "
            "reads, and anyway when the round cannot tell what changed."
        )
    for unit, name, chosen_unit in chosen_twin:
        _statement(
            f"round gate: {unit.title} ({name}) WILL RUN, because" if chosen_unit.run
            else f"round gate: {unit.title} ({name}) WILL BE SKIPPED, because",
            chosen_unit,
        )
    if chosen_docs is not None:
        _statement(
            f"round gate: {DOCS_UNIT} WILL RUN, because" if chosen_docs.run
            else f"round gate: {DOCS_UNIT} WILL BE SKIPPED, because",
            chosen_docs,
        )
    if change.lines_unknown_because:
        _say(
            "round gate: the round cannot tell which plant lines the branch changes "
            f"({change.lines_unknown_because}). The emulation tier still runs, and the "
            "sweep step will then FAIL the round."
        )
    elif unread_sources(change):
        _say(
            "round gate: the lines of a changed source could not be read. The emulation "
            "tier still runs, and the sweep then FAILS the round if that source is in its "
            "population."
        )

    for name in host if chosen_host.run else []:
        status = _run(task, name, "host", repo)
        if status != 0:
            _say()
            _say(f"ROUND GATE FAILED: the host tier failed at {name} (exit status {status}).")
            _statement(
                "The gate stopped there. The emulation tier was NOT REACHED, so it neither passed "
                "nor failed. Had the host tier passed, it would have "
                + ("run, because" if chosen.run_emulation else "been skipped, because"),
                chosen,
            )
            _statement(
                "The board tier was NOT REACHED, so it neither passed nor failed. Had the host "
                f"tier passed, it would have {chosen_board.would}, because",
                chosen_board,
            )
            frozen_not_reached("the host tier")
            if chosen_docs is not None:
                _statement(
                    f"The {DOCS_UNIT} was NOT REACHED, so it neither passed nor failed. Had the "
                    f"host tier passed, it would have {chosen_docs.would}, because",
                    chosen_docs,
                )
            twin_not_reached("the host tier")
            _say(NOT_REACHED)
            return 1

    if chosen_docs is not None and chosen_docs.run:
        status, missing = task_gate.run_noting(
            task, docs, repo, LABEL, "host group", MISSING_TOOL
        )
        if status != 0:
            _say()
            if missing:
                _say(
                    f"ROUND GATE FAILED: the {DOCS_UNIT} COULD NOT RUN at {docs} (exit status "
                    f"{status}), because a tool it needs is missing or too old. The round does "
                    "not skip it for that, and it neither passed nor found a problem. The tool, "
                    "as the task named it:"
                )
                for line in missing:
                    _say(f"    {line}")
                _say("Install the tool named above, then run the round again.")
            else:
                _say(
                    f"ROUND GATE FAILED: the {DOCS_UNIT} failed at {docs} (exit status {status}). "
                    "The task's output above names each document, source and the command that "
                    "regenerates it; a failing test over the real machine record instead shows as "
                    "a test failure on standard error."
                )
            if chosen_host.run:
                _say(f"The host tier ran and passed ({', '.join(host)}).")
            else:
                _statement("The host tier was correctly SKIPPED, because", chosen_host)
            _statement(f"The {DOCS_UNIT} ran because", chosen_docs)
            _statement(
                "The emulation tier was NOT REACHED, so it neither passed nor failed. Had the "
                "check passed, it would have "
                + ("run, because" if chosen.run_emulation else "been skipped, because"),
                chosen,
            )
            _statement(
                "The board tier was NOT REACHED, so it neither passed nor failed. Had the "
                f"check passed, it would have {chosen_board.would}, because",
                chosen_board,
            )
            frozen_not_reached("the check")
            twin_not_reached("the check")
            _say(NOT_REACHED)
            return 1

    if chosen.run_emulation:
        for name in emulation:
            status = _run(task, name, "emulation", repo)
            if status != 0:
                _say()
                _say(
                    f"ROUND GATE FAILED: the emulation tier failed at {name} (exit status {status})."
                )
                if chosen_host.run:
                    _say(f"The host tier ran and passed ({', '.join(host)}).")
                else:
                    _statement("The host tier was correctly SKIPPED, because", chosen_host)
                _statement(
                    "The board tier was NOT REACHED, so it neither passed nor failed. Had the "
                    f"emulation tier passed, it would have {chosen_board.would}, because",
                    chosen_board,
                )
                frozen_not_reached("the emulation tier")
                twin_not_reached("the emulation tier")
                _docs_passed(chosen_docs, docs)
                _say(NOT_REACHED)
                return 1

    if frozen_runs:
        status, missing = task_gate.run_noting(
            task, frozen, repo, LABEL, "board tier", MISSING_TOOL
        )
        if status != 0:
            _say()
            if missing:
                _say(
                    f"ROUND GATE FAILED: the board tier COULD NOT RUN at {frozen} (exit status "
                    f"{status}), because a tool it needs is missing or too old. The round does "
                    "not skip the tier for that, and the tier neither passed nor found a "
                    "problem. The tool, as the task named it:"
                )
                for line in missing:
                    _say(f"    {line}")
                _say("Install the tool named above, then run the round again.")
            else:
                _say(
                    f"ROUND GATE FAILED: the board tier failed at {frozen} (exit status {status}). "
                    "The task's output above names each routed pass changed, or why the passes "
                    "could not be judged."
                )
            if chosen_host.run or chosen.run_emulation:
                before = _tiers(host, chosen_host.run, emulation, chosen.run_emulation, board, False)
                _say(before[0].upper() + before[1:] + ".")
            if not chosen_host.run:
                _statement("The host tier was correctly SKIPPED, because", chosen_host)
            if not chosen.run_emulation:
                _statement("The emulation tier was correctly SKIPPED, because", chosen)
            _statement(f"The {FROZEN_UNIT} ran because", chosen_frozen)
            _statement(
                f"The board tier's other units ({', '.join(kicad)}) were NOT REACHED, so they "
                f"neither passed nor failed. Had the {FROZEN_UNIT} passed, they would have "
                f"{chosen_board.would}, because",
                chosen_board,
            )
            twin_not_reached("the board tier")
            _docs_passed(chosen_docs, docs)
            _say(NOT_REACHED)
            return 1

    if chosen_board.untracked:
        before = _tiers(host, chosen_host.run, emulation, chosen.run_emulation, board, False)
        _say()
        _say(
            f"ROUND GATE FAILED: the board tier did not run the board check, because the working "
            f"tree holds {len(chosen_board.untracked)} KiCad design file(s) that git does not track."
        )
        _say(
            "The board check finds only the designs git tracks, so it would have passed without "
            "seeing them. Track each file named below with git add, then run the round again:"
        )
        for path in chosen_board.untracked:
            _say(f"    {path}")
        _say(before[0].upper() + before[1:] + ".")
        if not chosen_host.run:
            _statement("The host tier was correctly SKIPPED, because", chosen_host)
        if not chosen.run_emulation:
            _statement("The emulation tier was correctly SKIPPED, because", chosen)
        frozen_passed()
        twin_not_reached("the board tier")
        _docs_passed(chosen_docs, docs)
        _say(NOT_REACHED)
        return 1

    if chosen_board.run:
        for name in kicad:
            status, missing = task_gate.run_noting(
                task, name, repo, LABEL, "board tier", MISSING_TOOL
            )
            if status != 0:
                before = _tiers(host, chosen_host.run, emulation, chosen.run_emulation, board, False)
                _say()
                if missing:
                    _say(
                        f"ROUND GATE FAILED: the board tier COULD NOT RUN at {name} (exit status "
                        f"{status}), because a tool it needs is missing or too old. The round does "
                        "not skip the tier for that, and the tier neither passed nor found a "
                        "problem. The tool, as the task named it:"
                    )
                    for line in missing:
                        _say(f"    {line}")
                    _say("Install the tool named above, then run the round again.")
                else:
                    _say(
                        f"ROUND GATE FAILED: the board tier failed at {name} (exit status "
                        f"{status}). This is a finding, not a failure to look: the task's output "
                        "above names each violation or failing test."
                    )
                _say(before[0].upper() + before[1:] + ".")
                if not chosen_host.run:
                    _statement("The host tier was correctly SKIPPED, because", chosen_host)
                if not chosen.run_emulation:
                    _statement("The emulation tier was correctly SKIPPED, because", chosen)
                _statement("The board tier ran because", chosen_board)
                frozen_passed()
                twin_not_reached("the board tier")
                _docs_passed(chosen_docs, docs)
                _say(NOT_REACHED)
                return 1

    ran_twin: list[str] | None = [] if chosen_twin else None
    for index, (unit, name, chosen_unit) in enumerate(chosen_twin):
        if not chosen_unit.run:
            continue
        status, missing = task_gate.run_noting(
            task, name, repo, LABEL, "twin tier", MISSING_TOOL
        )
        if status != 0:
            before = _tiers(host, chosen_host.run, emulation, chosen.run_emulation, ran_board,
                            bool(ran_board), ran_twin)
            _say()
            if missing:
                _say(
                    f"ROUND GATE FAILED: the twin tier COULD NOT RUN at {name} (exit status "
                    f"{status}), because a tool the {unit.title} needs is missing or too old. The "
                    "round does not skip the unit for that, and the unit neither passed nor found "
                    "a problem. The tool, as the task named it:"
                )
                for line in missing:
                    _say(f"    {line}")
                _say("Install the tool named above, then run the round again.")
            else:
                _say(
                    f"ROUND GATE FAILED: the twin tier failed at {name} (exit status {status}). "
                    "This is a finding, not a failure to look: the task's output above names each "
                    "failing test."
                )
            _say(before[0].upper() + before[1:] + ".")
            if not chosen_host.run:
                _statement("The host tier was correctly SKIPPED, because", chosen_host)
            if not chosen.run_emulation:
                _statement("The emulation tier was correctly SKIPPED, because", chosen)
            if not chosen_board.run:
                _statement(board_skipped, chosen_board)
            frozen_passed()
            for earlier_unit, _, earlier in chosen_twin[:index]:
                if not earlier.run:
                    _statement(f"The {earlier_unit.title} was correctly SKIPPED, because", earlier)
            _statement(f"The {unit.title} ran because", chosen_unit)
            for later_unit, later_name, later in chosen_twin[index + 1:]:
                _statement(
                    f"The {later_unit.title} ({later_name}) was NOT REACHED, so it neither passed "
                    f"nor failed. Had the {unit.title} passed, it would have {later.would}, because",
                    later,
                )
            _docs_passed(chosen_docs, docs)
            _say(NOT_REACHED)
            return 1
        ran_twin.append(name)

    outcome = sweep_step(task, sweep, repo, change)

    _say()
    tiers = _tiers(host, chosen_host.run, emulation, chosen.run_emulation, ran_board, bool(ran_board),
                   ran_twin)
    if outcome.failed:
        _say(f"ROUND GATE FAILED: {outcome.verdict}.")
        _say(tiers[0].upper() + tiers[1:] + ".")
    else:
        _say(f"ROUND GATE PASSED: {tiers}, and {outcome.verdict}.")
    if chosen_host.run:
        _statement("The host tier ran because", chosen_host)
    else:
        _statement("The host tier was correctly SKIPPED, because", chosen_host)
    if chosen.run_emulation:
        _statement("The emulation tier ran because", chosen)
    else:
        _statement("The emulation tier was correctly SKIPPED, because", chosen)
    if chosen_board.run:
        _statement("The board tier ran because", chosen_board)
    else:
        _statement(board_skipped, chosen_board)
    frozen_passed()
    for unit, name, chosen_unit in chosen_twin:
        if chosen_unit.run:
            _statement(f"The {unit.title} ran and passed ({name}), because", chosen_unit)
        else:
            _statement(f"The {unit.title} was correctly SKIPPED, because", chosen_unit)
    _docs_passed(chosen_docs, docs)
    _say(outcome.detail)
    return 1 if outcome.failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", required=True, help="the task runner executable")
    parser.add_argument("--host", action="append", required=True, help="a host-tier task, in order")
    parser.add_argument("--emulation", action="append", required=True, help="an emulation-tier task, in order")
    parser.add_argument(
        "--board", action="append", required=True,
        help="a board-tier task, in order: the frozen-pass check, the board check, then the tests of the board tooling",
    )
    parser.add_argument(
        "--board-reads", required=True,
        help="the task that lists, one per line, the files the board designs read",
    )
    parser.add_argument(
        "--sweep", required=True,
        help="the mutation sweep's task, run restricted to the lines the branch changes",
    )
    parser.add_argument("--repo", default=os.getcwd(), help="the repository root (default: here)")
    parser.add_argument("--docs", help="the task that checks the generated component documents")
    parser.add_argument(
        "--docs-reads", help="the task that lists, one per line, the files the document generator reads"
    )
    for unit in TWIN_UNITS:
        parser.add_argument(
            f"--twin-{unit.key}", dest=f"twin_{unit.key}",
            help=f"the task the {unit.title} runs (the three twin options are given together)",
        )
    arguments = parser.parse_args(argv)
    if (arguments.docs is None) != (arguments.docs_reads is None):
        parser.error("--docs and --docs-reads are given together or not at all")
    twin = {unit.key: getattr(arguments, f"twin_{unit.key}") for unit in TWIN_UNITS}
    given = [key for key, name in twin.items() if name is not None]
    if given and len(given) != len(TWIN_UNITS):
        parser.error(", ".join(f"--twin-{unit.key}" for unit in TWIN_UNITS)
                     + " are given together or not at all")
    return gate(
        arguments.task, arguments.host, arguments.emulation, arguments.board,
        arguments.board_reads, arguments.sweep, arguments.repo,
        arguments.docs, arguments.docs_reads, twin if given else None,
    )


if __name__ == "__main__":
    sys.exit(main())
