#!/usr/bin/env python3
"""The build round's gate: each verification unit whose inputs changed since it last
passed, and the mutants on the plant lines the branch changes.

A build round runs one gate, and it is the only verification a change gets
before it merges; there is no separate pull-request gate. A build round's gate
worker finds it as the task the project declares for a build round
(check:round).

What it runs is chosen unit by unit. A verification unit is the smallest piece
of verification that runs in a process of its own and gives its own verdict: a
test file, a build, a build-time check, a firmware unit-test suite, a host
executable's run, the pre-order check of one board design, the frozen-pass
check, the component-document check and the like. Every unit declares what it
reads (unit_reads), and the round runs each unit whose inputs changed since it
last passed on this machine (unit_passes): it keys each unit on the content of
everything it reads, whether git tracks each of those files, the list of them,
its declaration, this selection code and the versions of the tools it names,
and skips it only when a pass younger than seven days is recorded for that key.
The passes are kept in one store under git's common directory
(.git/verification-passes in the main checkout), shared by every worktree of the
clone and by no other machine; a pass is recorded only after the unit passes in
a round, and records older than seven days are dropped. `task check:round --
--fresh` disregards the store and runs every unit. A machine with no recorded
pass, a fresh clone, runs every unit in its first round, so a branch touching
one tier needs none of another tier's tools only once a pass is recorded.

The round fails closed. When the store cannot be read every unit runs; a unit
whose declaration cannot be read, names a path that does not exist or a product
that is unknown, or that declares nothing, runs in every round and is named
with the reason; a unit whose content cannot be read runs. None of these fails
the round. When a tier's declaration file itself cannot be read, so that its
units cannot even be found, the round runs every tier's tasks whole and says
why. The gate keeps no list of paths of its own: what it selects comes from the
declarations alone.

The units are run tier by tier, in order, and a tier with no selected unit is
not started: the host tier (the builds, the build-time checks, the firmware's
unit-test suites and tooling tests, and the host executables under the
sanitizers, the only tier that catches memory and undefined-behaviour defects),
the component-document group (the check that the generated component documents
match what regeneration gives, and the tests over the real machine record), the
emulation tier, the board tier (the frozen-pass check first, which needs git and
Python only, so it reports even when KiCad is missing; then the pre-order check
of each selected design, one design at a time; then the board tooling's test
files, without those that run the seeded-fault proof, which stays on demand) and
the twin tier (one unit per test file, and the viewer's tests). Each tier's units
are run by the runner each unit's kind declares in its tier's declaration file,
told exactly which units to run, so a new kind of unit brings its runner and
this gate does not change. A product a selected unit consumes, such as a build
whose output a check reads, is built first, even when its own build unit is
skipped. A failing unit stops the round at the end of its run, and the later
units, tiers and the sweep are reported as not reached. A KiCad design file in
the working tree that git does not track fails the round in the board tier,
naming it, since the board check finds only the designs git tracks. A selected
unit that needs a tool the machine lacks, or has too old, stops the round naming
the tool; a round that selects no unit needing a tool runs without it. The board
tooling's tests the round can run need KiCad, the rasteriser and a monospaced
font.

After the tiers, the round runs the mutation sweep restricted to the mutants on
the lines the branch changes in the sweep's population, so new plant
arithmetic meets mutation testing before it merges rather than at the next
nightly run. It never runs the full sweep: that runs nightly against main, with
the rest of the complete verification, which runs every unit and checks every
declaration against what each unit is seen to read, against each build's
dependency output and by the host tier's closed-tree run. Which files are in the
sweep's population is the sweep's own derivation from the tree, so this script
hands it every changed line and the sweep keeps the ones it draws mutants from. A
branch that changes no line there runs no sweep and does not need the mutation
toolchain. A branch that does, on a host without the toolchain, fails the round.

The changed lines are measured from the branch's merge-base with the
remote-tracking main, against the working tree, so uncommitted edits and new
files not yet committed count as much as commits do. Measuring from main's tip
instead would charge the branch with everything main gained since it branched.
The remote-tracking main is taken as the repository holds it, not fetched. The
base is named by its full reference, which a local branch cannot shadow. A
changed line is a line on the new side of a zero-context diff from that
merge-base to the working tree, and every line of a new file not yet committed.
A file counts as changed when it has any hunk at all, one that only deletes
lines and a file deleted outright included. The diff options and environment
that shape a hunk are pinned; a content filter a repository declares in its
gitattributes is the repository's own and is applied, and this repository
declares none for the sweep's sources. When the changed lines cannot be told,
the sweep step fails the round after the tiers, saying why and what to do: it
cannot clear the change as touching no plant line, and the round never runs the
full sweep in place of the restricted one. A path whose own lines alone cannot
be read is handed to the sweep as such, and fails the round only when it is in
the sweep's population.

The selection is a cost measure, not a trust boundary. It does not defend
against whoever rewrites the declarations, hooks or references of the tree it
runs in. A change that escapes it meets the reviews before it merges and the
nightly complete verification after.

The closing lines come after the sweep and state the whole verdict, each a plain
statement that can be read on its own: for each tier, every unit that ran and
whether it passed, every unit skipped with the time of the pass it relied on and
the time it saved (from the per-unit durations file the last nightly that ran in
full published, fetched by run id, or why that time is unknown), and every unit
not reached; a unit that reads a file from the last commit and not the working
tree is said to have verified the committed version of a file the working tree
changes; and whether the sweep ran, was skipped, was not reached or could not
run. The exit status is the verdict.

Usage: round_gate.py --task <executable> --host <task> ... --docs <task> ...
                     --emulation <task> ... --board <task> ... --twin <task> ...
                     --sweep <task> [--fresh] [--repo <dir>]
                     [--gh <gh>] [--workflow <name>] [--branch <branch>]
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import daily_status  # noqa: E402
import task_gate  # noqa: E402
import unit_passes  # noqa: E402
import unit_reads  # noqa: E402


#: The remote whose main a round is measured against, and the branch on it that
#: is main.
REMOTE = "origin"
MAIN = "main"

#: The remote-tracking branch a round is measured against, as written in what
#: the gate says.
BASE_REF = f"{REMOTE}/{MAIN}"

#: The tiers, in the order the round runs them, each with the option that hands
#: it its tasks and how the closing lines name it.
TIERS = (
    ("host", "--host", "host tier"),
    ("docs", "--docs", "component-document group"),
    ("emulation", "--emulation", "emulation tier"),
    ("board", "--board", "board tier"),
    ("twin", "--twin", "twin tier"),
)

#: The nightly workflow whose durations file says how long each unit takes.
WORKFLOW = "Nightly verification"

#: The three files that make a board design. One of these in the working tree
#: that git does not track is a design the check would not see.
DESIGN_SUFFIXES = (".kicad_pro", ".kicad_sch", ".kicad_pcb")

#: What every tool writes, first on a line of its standard error, when a tool it
#: needs is missing or too old, followed by the tool and where to get it.
MISSING_TOOL = "CANNOT RUN |"

#: The line the shared test runner writes for each module that passed.
MODULE_PASSED = re.compile(r"^ok\s+(\S+): ")

LABEL = "round gate"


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
    sweep step then fails the round. `unreadable` maps each changed path whose own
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


# --- Running the units --------------------------------------------------------------


def _say(line: str = "") -> None:
    task_gate.say(line)


class RunnerProblem(Exception):
    """A unit's runner cannot be put together; the message says why."""


class Compiler:
    """The task runner's own compilation of a task's commands and the folder each task runs in."""

    def __init__(self, task: str, repo: str, catalogue: unit_reads.Catalogue):
        self.task, self.repo, self.catalogue = task, repo, catalogue
        self._compiled: dict[str, list[str]] = {}
        self._variables: dict[str, str] | None = None

    def commands(self, name: str) -> list[str]:
        """The task's commands as the task runner compiles them (`task --dry`), in order."""
        if name not in self._compiled:
            try:
                done = subprocess.run([self.task, "--dry", name], cwd=self.repo, capture_output=True, text=True,
                                      errors="replace", check=False)
            except OSError as error:
                raise RunnerProblem(f"the task runner could not be started to compile {name} ({error})") from None
            if done.returncode != 0:
                raise RunnerProblem(f"the task runner could not compile {name} (exit status {done.returncode}: "
                                    f"{' '.join(done.stderr.split())[:300]})")
            prefix = f"task: [{name}] "
            lines = [task_gate.ESCAPE.sub("", line) for line in (done.stdout + done.stderr).splitlines()]
            compiled = [line[len(prefix):] for line in lines if line.startswith(prefix)]
            declared = self.catalogue.tasks.get(name, {}).get("cmds", [])
            if len(compiled) != len(declared):
                raise RunnerProblem(f"the task runner compiled {len(compiled)} command(s) of {name}, which declares "
                                    f"{len(declared)}, so its commands cannot be told apart")
            self._compiled[name] = compiled
        return self._compiled[name]

    def variables(self) -> dict[str, str]:
        """The root task file's variables that are plain text, which a task's folder may be written with."""
        if self._variables is None:
            import yaml  # noqa: PLC0415 - the reader has already needed it

            try:
                with open(os.path.join(self.repo, "Taskfile.yml"), encoding="utf-8") as handle:
                    found = (yaml.safe_load(handle) or {}).get("vars") or {}
            except (OSError, yaml.YAMLError) as error:
                raise RunnerProblem(f"the task file cannot be read ({error})") from None
            plain = {str(key): value for key, value in found.items() if isinstance(value, str) and "{{" not in value}
            plain.update(ROOT_DIR=self.repo, TASKFILE_DIR=self.repo, USER_WORKING_DIR=self.repo)
            self._variables = plain
        return self._variables

    def folder(self, name: str) -> str:
        """The folder a task's commands run in."""
        written = self.catalogue.tasks.get(name, {}).get("dir") or ""
        variables = self.variables()

        def fill(match: re.Match) -> str:
            if match.group(1) not in variables:
                raise RunnerProblem(f"{name} runs in {written!r}, which names a variable that is not plain text "
                                    f"({match.group(1)})")
            return variables[match.group(1)]

        resolved = re.sub(r"\{\{\s*\.(\w+)\s*\}\}", fill, written)
        return os.path.normpath(os.path.join(self.repo, resolved)) if resolved else self.repo

    def plan(self, runner: unit_reads.Runner, units: list[unit_reads.Unit]) -> tuple[list[str], str | None]:
        """What to start for the units: the arguments, and the folder when run by the shell (None: through the task)."""
        words = [word for unit in units for word in runner.words(unit)]
        if runner.run == "task":
            return [self.task, runner.task, *(["--"] + words if words else [])], None
        compiled = self.commands(runner.task)
        declared = self.catalogue.tasks[runner.task]["cmds"]
        if runner.run == "own-command":
            (unit,) = units
            if unit.command not in declared:
                raise RunnerProblem(f"{unit.id} was discovered from a command {runner.task} no longer declares")
            line = compiled[declared.index(unit.command)]
        else:
            (index,) = [position for position, command in enumerate(declared) if runner.command in command]
            line = compiled[index]
        return ["sh", "-c", line + "".join(" " + shlex.quote(word) for word in words)], self.folder(runner.task)


@dataclass
class Run:
    status: int
    passed: set[str]
    missing: list[str]
    seconds: float


def start(arguments: list[str], folder: str | None, repo: str, units: list[unit_reads.Unit],
          module_names: dict[str, str]) -> Run:
    """Start one run of one or more units, passing its output on as it arrives; what came of it."""
    started = time.monotonic()
    try:
        process = subprocess.Popen(arguments, cwd=folder or repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, errors="replace")
    except OSError as error:
        _say(f"{LABEL}: could not start {' '.join(arguments[:3])} ({error})")
        return Run(127, set(), [], time.monotonic() - started)
    missing: list[str] = []
    reported: set[str] = set()
    import threading  # noqa: PLC0415

    def errors() -> None:
        for line in process.stderr:
            sys.stderr.write(line)
            sys.stderr.flush()
            plain = task_gate.ESCAPE.sub("", line)
            if plain.startswith(MISSING_TOOL):
                missing.append(plain.strip())

    reader = threading.Thread(target=errors)
    reader.start()
    for line in process.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        found = MODULE_PASSED.match(task_gate.ESCAPE.sub("", line))
        if found and found.group(1) in module_names:
            reported.add(module_names[found.group(1)])
    status = process.wait()
    reader.join()
    passed = {unit.id for unit in units} if status == 0 else reported
    return Run(status, passed, missing, time.monotonic() - started)


# --- The round's record of each unit ------------------------------------------------


@dataclass
class Outcome:
    """What the round did with one unit."""

    choice: unit_passes.Choice
    tier: str
    state: str = "selected"  # selected, passed, failed, could-not-run, skipped
    status: int | None = None
    detail: str = ""


def _tier_name(tier: str) -> str:
    return next(name for key, _, name in TIERS if key == tier)


@dataclass
class Durations:
    """The per-unit durations the last full nightly published, read once and only when a unit is skipped."""

    gh: str
    workflow: str
    branch: str
    _answer: dict | None = None
    _problem: str = ""
    _read: bool = False

    def read(self) -> None:
        if not self._read:
            self._read = True
            try:
                self._answer = daily_status.read_durations(self.gh, self.workflow, self.branch)
            except daily_status.Unreadable as reason:
                self._problem = str(reason)

    def saved(self, unit: str) -> str:
        self.read()
        if self._answer is None:
            return f"the time this saved is unknown, because the nightly's durations could not be read ({self._problem})"
        seconds = self._answer["units"].get(unit)
        run = f"run {self._answer['run']}"
        if seconds is None:
            return f"the time this saved is unknown, because the last nightly that ran in full ({run}) recorded no " \
                   "duration for this unit"
        return f"this saved about {seconds:.1f} s, the time the last nightly that ran in full ({run}) measured for it"

    def total(self, units: list[str]) -> str:
        if self._answer is None:
            return ""
        known = [self._answer["units"][unit] for unit in units if unit in self._answer["units"]]
        return f", about {sum(known):.0f} s saved by the {len(known)} whose time the nightly measured" if known else ""


def statement(outcome: Outcome, durations: Durations) -> list[str]:
    """The closing lines of one unit, each readable on its own."""
    unit, choice = outcome.choice.unit.id, outcome.choice
    where = f"in the {_tier_name(outcome.tier)}"
    lines = []
    if outcome.state == "passed":
        lines.append(f"{unit} ({where}) RAN and PASSED; it ran because {choice.reason}.")
    elif outcome.state == "failed":
        lines.append(f"{unit} ({where}) RAN and FAILED (exit status {outcome.status}); it ran because "
                     f"{choice.reason}. Its output above says what failed.")
    elif outcome.state == "could-not-run":
        lines.append(f"{unit} ({where}) COULD NOT RUN, so it neither passed nor failed: {outcome.detail}")
    elif outcome.state == "skipped":
        lines.append(f"{unit} ({where}) was SKIPPED, because {choice.reason}; {durations.saved(unit)}.")
    else:
        lines.append(f"{unit} ({where}) was NOT REACHED, so it neither passed nor failed; it was selected to run "
                     f"because {choice.reason}.")
    for path in choice.committed_changes:
        lines.append(f"{unit} reads {path} from the last commit, so it verified the committed version of {path}, "
                     "not the uncommitted change the working tree holds.")
    return lines


# --- The round ------------------------------------------------------------------------


def untracked_designs(change: "Change") -> list[str]:
    return sorted(path for path in change.untracked if path.endswith(DESIGN_SUFFIXES))


def _unit_tiers(tiers: dict[str, list[str]]) -> dict[str, str]:
    return {task: tier for tier, tasks in tiers.items() for task in tasks}


def gate(task: str, tiers: dict[str, list[str]], sweep: str, repo: str, fresh: bool = False,
         gh: str = "gh", workflow: str = WORKFLOW, branch: str = MAIN) -> int:
    """Run the round, print what it did and why, and return its exit status."""
    repo = os.path.abspath(repo)
    change = changed(repo)
    top = change.root or repo
    catalogue = unit_reads.discover(top)
    durations = Durations(gh, workflow, branch)
    by_task = _unit_tiers(tiers)
    unattached = unit_passes.unattached_refusals(catalogue)
    if unattached:
        return whole_round(task, tiers, sweep, top, change, unattached)
    try:
        store = unit_passes.Store(unit_passes.store_folder(top))
        store_place = store.folder
    except unit_passes.Unreadable as error:
        store, store_place = None, f"nowhere ({error})"
    selection = unit_passes.select(catalogue, by_task, store, fresh)
    outcomes = [Outcome(choice, by_task[choice.unit.task]) for choice in selection.choices]
    for outcome in outcomes:
        if not outcome.choice.run:
            outcome.state = "skipped"
    selected = [outcome for outcome in outcomes if outcome.choice.run]
    _say(f"{LABEL}: each verification unit runs only when no pass is recorded for the content it reads; passes are "
         f"kept for seven days in {store_place}, shared by every worktree of this clone "
         "(task check:round -- --fresh disregards them).")
    if selection.store_problem:
        _say(f"{LABEL}: {selection.store_problem}, so every unit runs.")
    if selection.dropped:
        _say(f"{LABEL}: {selection.dropped} recorded pass(es) older than seven days were dropped from the store.")
    for tier, _, name in TIERS:
        mine = [outcome for outcome in outcomes if outcome.tier == tier]
        chosen = [outcome for outcome in mine if outcome.choice.run]
        _say(f"{LABEL}: the {name} runs {len(chosen)} of its {len(mine)} unit(s)"
             + ("." if chosen or not mine else ", so it will not be started."))

    compiler = Compiler(task, top, catalogue)
    built: set[str] = set()
    failure = ""
    designs = untracked_designs(change)
    for tier, _, name in TIERS:
        mine = [outcome for outcome in outcomes if outcome.tier == tier and outcome.choice.run]
        untracked = designs if tier == "board" else []
        if not mine and not untracked:
            continue
        _say(f"{LABEL}: running the {name}: {len(mine)} unit(s)")
        failure = run_units(mine, compiler, store, top, built, outcomes, untracked, tiers.get(tier, []))
        if failure:
            break

    if failure:
        outcome_sweep = None
    else:
        outcome_sweep = sweep_step(task, sweep, top, change)
    return close(outcomes, failure, outcome_sweep, durations, catalogue, selection, built)


def run_units(mine: list[Outcome], compiler: Compiler, store, top: str, built: set[str],
              outcomes: list[Outcome], designs: list[str] = (), tasks: list[str] = ()) -> str:
    """Run a tier's selected units in the order its tasks were handed over, each runner's units together,
    the products each group consumes built first; "" or why the round stops.

    `designs` are KiCad design files git does not track: they stop the round before the first unit that
    needs KiCad, and at the end of the tier when none does, so a unit needing only git and Python, such as
    the frozen-pass check, still reports first.
    """
    every = {outcome.choice.unit.id: outcome.choice.unit for outcome in outcomes}
    order = {name: index for index, name in enumerate(dict.fromkeys(list(tasks) + [o.choice.unit.task for o in mine]))}
    groups: list[tuple[unit_reads.Runner | None, list[Outcome]]] = []
    for outcome in sorted(mine, key=lambda o: order[o.choice.unit.task]):
        runner = compiler.catalogue.runner(outcome.choice.unit)
        if runner is not None and not runner.alone and groups and groups[-1][0] is runner:
            groups[-1][1].append(outcome)
        else:
            groups.append((runner, [outcome]))
    for runner, members in groups:
        units = [member.choice.unit for member in members]
        if designs and any(tool.get("name") == "kicad" for member in members for tool in member.choice.tools):
            return untracked_failure(designs)
        absent = {tool["name"]: tool.get("why", "absent") for member in members for tool in member.choice.tools
                  if tool.get("state") != "present"}
        if absent:
            for member in members:
                member.state = "could-not-run"
                member.detail = ("a tool it needs is missing: " + "; ".join(f"{name} ({why})" for name, why in
                                                                            sorted(absent.items()))
                                 + ". The round does not skip it for that. Install the tool named, then run the "
                                 "round again.")
            return (f"{', '.join(unit.id for unit in units)} need(s) a tool this machine lacks: "
                    + ", ".join(sorted(absent)))
        if runner is None:
            for member in members:
                member.state, member.detail = "could-not-run", (
                    f"no runner is declared for {member.choice.unit.kind} units of {member.choice.unit.task} in "
                    "any tier's declaration file, so the round cannot run it alone.")
            return f"no runner is declared for {units[0].kind} units of {units[0].task}"
        problem = build_products(members, compiler, top, built, every)
        if problem:
            return problem
        try:
            arguments, folder = compiler.plan(runner, units)
        except RunnerProblem as error:
            for member in members:
                member.state, member.detail = "could-not-run", f"its runner could not be put together: {error}."
            return f"the runner of {units[0].id} could not be put together: {error}"
        _say(f"{LABEL}: running {', '.join(unit.id for unit in units)}")
        modules = {os.path.splitext(os.path.basename(unit.files[0]))[0]: unit.id for unit in units if unit.files}
        run = start(arguments, folder, top, units, modules)
        for member in members:
            unit = member.choice.unit
            if unit.id in run.passed:
                member.state = "passed"
                if unit.kind == "build":
                    built.add(unit.id)
                if store is not None and member.choice.keyed is not None:
                    try:
                        store.record(unit.id, member.choice.key, run.seconds, member.choice.keyed.content,
                                     member.choice.keyed.tools)
                    except OSError as error:
                        _say(f"{LABEL}: the pass of {unit.id} could not be recorded ({error}); it runs again "
                             "next round")
            elif run.missing:
                member.state, member.status = "could-not-run", run.status
                member.detail = ("a tool it needs is missing or too old, as its runner said: " + " ".join(run.missing)
                                 + " The round does not skip it for that. Install the tool named, then run the "
                                 "round again.")
            else:
                member.state, member.status = "failed", run.status
        if run.status != 0:
            if run.missing:
                return "a tool a selected unit needs is missing or too old: " + " ".join(run.missing)
            failed = [member.choice.unit.id for member in members if member.state == "failed"]
            return f"{', '.join(failed) or units[0].id} failed (exit status {run.status})"
    if designs:
        return untracked_failure(designs)
    return ""


def untracked_failure(designs: list[str]) -> str:
    return (f"the working tree holds {len(designs)} KiCad design file(s) git does not track: "
            + ", ".join(designs) + ". The board check finds only the designs git tracks, so it would pass without "
            "seeing them; track each with git add, then run the round again")


def build_products(members: list[Outcome], compiler: Compiler, top: str, built: set[str],
                   every: dict[str, unit_reads.Unit]) -> str:
    """Build the builds the units consume that this round has not built, even when their own unit was skipped."""
    own = {member.choice.unit.id for member in members}
    wanted: list[str] = []
    for member in members:
        for product in (member.choice.inputs.products if member.choice.inputs else []):
            if (product in every and every[product].kind == "build" and product not in built
                    and product not in own and product not in wanted):
                wanted.append(product)
    for product in wanted:
        unit = every[product]
        runner = compiler.catalogue.runner(unit)
        consumers = [m.choice.unit.id for m in members if m.choice.inputs and product in m.choice.inputs.products]
        _say(f"{LABEL}: building the product {product}, which {', '.join(consumers[:3])}"
             + (f" and {len(consumers) - 3} more" if len(consumers) > 3 else "") + " consume(s)")
        try:
            if runner is None:
                raise RunnerProblem(f"no runner is declared for {unit.kind} units of {unit.task}")
            arguments, folder = compiler.plan(runner, [unit])
        except RunnerProblem as problem:
            return f"the product {product} could not be built: {problem}"
        run = start(arguments, folder, top, [unit], {})
        if run.status != 0:
            return f"the product {product} could not be built (exit status {run.status})"
        built.add(product)
    return ""


def close(outcomes: list[Outcome], failure: str, sweep: "Sweep | None", durations: Durations,
          catalogue: unit_reads.Catalogue, selection: unit_passes.Selection, built: set[str]) -> int:
    """The closing lines, after the sweep: the verdict, each tier's units and the sweep; the exit status."""
    failed = bool(failure) or (sweep is not None and sweep.failed)
    ran = [o for o in outcomes if o.state == "passed"]
    skipped = [o for o in outcomes if o.state == "skipped"]
    unreached = [o for o in outcomes if o.state == "selected"]
    if skipped:
        durations.read()
    _say()
    counts = (f"{len(ran)} unit(s) ran and passed, {len(skipped)} were skipped"
              + (durations.total([o.choice.unit.id for o in skipped]) if skipped else "")
              + (f", {len(unreached)} were not reached" if unreached else ""))
    if failure:
        _say(f"ROUND GATE FAILED: {failure}. {counts}.")
    elif sweep is not None and sweep.failed:
        _say(f"ROUND GATE FAILED: {sweep.verdict}. {counts}.")
    else:
        _say(f"ROUND GATE PASSED: {counts}, and {sweep.verdict}.")
    for tier, _, name in TIERS:
        mine = [o for o in outcomes if o.tier == tier]
        if not mine:
            continue
        if not any(o.choice.run for o in mine):
            _say(f"The {name} was not started: none of its {len(mine)} unit(s) was selected.")
        for outcome in mine:
            for line in statement(outcome, durations):
                _say(line)
    for product in sorted(built - {o.choice.unit.id for o in ran}):
        _say(f"{product} was built as a product a selected unit consumes, though its own build unit was skipped.")
    for refusal in selection.unreadable_declarations:
        _say(f"The declaration {refusal['unit']} ({refusal['entry']}) cannot be read: {refusal['reason']}.")
    if sweep is None:
        _say(NOT_REACHED)
    else:
        _say(sweep.detail)
    return 1 if failed else 0


def whole_round(task: str, tiers: dict[str, list[str]], sweep: str, top: str, change: "Change",
                unattached: list[dict]) -> int:
    """A round whose units cannot all be found: every tier's tasks run whole, in order, saying why."""
    _say(f"{LABEL}: a declaration cannot be read, so the units it declares cannot be found and the round runs every "
         "tier's tasks whole rather than skipping any:")
    for refusal in unattached:
        _say(f"    {refusal['unit']} ({refusal['entry']}): {refusal['reason']}")
    done: list[str] = []
    designs = untracked_designs(change)
    for tier, _, name in TIERS:
        if tier == "board" and designs:
            _say()
            _say(f"ROUND GATE FAILED: {untracked_failure(designs)}. It ran whole because a declaration cannot be read.")
            if done:
                _say(f"These tasks ran whole and passed first: {', '.join(done)}.")
            _say(NOT_REACHED)
            return 1
        for name_of_task in tiers.get(tier, []):
            status, missing = task_gate.run_noting(task, name_of_task, top, LABEL, name, MISSING_TOOL)
            if status != 0:
                _say()
                _say(f"ROUND GATE FAILED: {name_of_task} of the {name} "
                     + ("COULD NOT RUN, because a tool it needs is missing or too old: " + " ".join(missing)
                        if missing else f"failed (exit status {status})")
                     + ". It ran whole because a declaration cannot be read.")
                if done:
                    _say(f"These tasks ran whole and passed first: {', '.join(done)}.")
                _say(NOT_REACHED)
                return 1
            done.append(name_of_task)
    outcome = sweep_step(task, sweep, top, change)
    _say()
    if outcome.failed:
        _say(f"ROUND GATE FAILED: {outcome.verdict}. Every tier's tasks ran whole and passed: {', '.join(done)}.")
    else:
        _say(f"ROUND GATE PASSED: every tier's tasks ran whole and passed ({', '.join(done)}), because a "
             f"declaration cannot be read, and {outcome.verdict}.")
    _say(outcome.detail)
    return 1 if outcome.failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", required=True, help="the task runner executable")
    for key, option, name in TIERS:
        parser.add_argument(option, dest=key, action="append", default=[],
                            help=f"a task whose units the {name} runs, in order (repeatable)")
    parser.add_argument("--sweep", required=True,
                        help="the mutation sweep's task, run restricted to the lines the branch changes")
    parser.add_argument("--repo", default=os.getcwd(), help="the repository root (default: here)")
    parser.add_argument("--fresh", action="store_true", help="disregard the recorded passes and run every unit")
    parser.add_argument("--gh", default="gh", help="the GitHub command-line tool the nightly's durations are read with")
    parser.add_argument("--workflow", default=WORKFLOW, help="the nightly workflow whose durations are read")
    parser.add_argument("--branch", default=MAIN, help="the branch whose nightly durations are read")
    arguments = parser.parse_args(argv)
    tiers = {key: getattr(arguments, key) for key, _, _ in TIERS}
    if not any(tiers.values()):
        parser.error("no tier was handed a task")
    return gate(arguments.task, tiers, arguments.sweep, arguments.repo, arguments.fresh,
                arguments.gh, arguments.workflow, arguments.branch)


if __name__ == "__main__":
    sys.exit(main())
