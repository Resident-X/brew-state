#!/usr/bin/env python3
"""Run the host tier in a tree holding only the union of the host units' declared inputs.

A build round skips a verification unit whose declared inputs did not change.
That is safe only while each declaration is the whole of what its unit reads: a
host unit that began reading a document, a board design or anything else outside
its inputs would then fail on main without the round that changed it ever
running it. This builds a temporary tree from the files git tracks among the
union of the inputs of every unit the host tier's tasks run (fw:build, fw:check,
fw:test, fw:run: each unit's own files, the repository modules they import, its
declared paths and the inputs of the products it names, as unit_reads reads
them), runs the host tier's tasks in it, and fails when any of them fails, so
such a read fails the complete verification at night. It is not part of the round.

The union is read from the units' own declarations, not restated, so there is
one declaration of each unit's reads. A host unit with no declaration, or one the
reader refuses, fails the run, naming it, since the union would then be short of
what the unit reads; a union that selects no tracked file builds a tree with
nothing in it, which would pass every host test for free, so it fails the run
too. With --path the tree holds the tracked files under the paths given instead,
an entry ending in "/" taking everything beneath it, and an entry that selects no
tracked file fails the run, naming it.

The tree is a git repository of its own: a tooling test runs git against the
tree it is in. The files are committed in it with a fixed identity and signing
off, given on the command line so no configuration of the real repository or of
the user is read or written.

Only files git tracks are copied, because the check runs against main at night.
A new file not yet committed is therefore absent from the tree until it is
committed; --include-untracked also takes the files git neither tracks nor
ignores, so a branch can be probed before it is committed. The number of files
copied is printed.

The tasks are named by the task runner, which hands them to this script, as it
does for the round gate and the complete verification.

The runs in the tree are not observed as the complete verification's own runs
are: the observation settings are taken out of their environment, so what they
read in a temporary tree never reaches the judgement of the declarations.

Usage: host_closure.py --task <executable> --host <task> [--host <task> ...]
                       [--path <path> ...] [--repo <dir>] [--include-untracked]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import task_gate
import unit_observe
import unit_reads

LABEL = "host closure"


#: The identity and settings the tree's one commit is made with, as options of
#: the command so nothing is read from or written to any configuration.
IDENTITY = "host-closure"
EMAIL = "host-closure@example.invalid"
COMMIT_OPTIONS = (
    "-c", f"user.name={IDENTITY}", "-c", f"user.email={EMAIL}",
    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
)


def covers(path: str, paths: tuple[str, ...]) -> bool:
    """Whether a repository path is one of the paths, an entry ending in "/" covering everything beneath it."""
    return any(path.startswith(entry) if entry.endswith("/") else path == entry for entry in paths)


def tracked_under(
    repo: str, paths: tuple[str, ...], include_untracked: bool = False
) -> tuple[list[str] | None, str]:
    """The files git tracks under the paths, or None and why they could not be listed.

    A path ending in "/" covers everything beneath it (covers);
    any other is one file. Each is handed to git as a literal path, so no
    character in it is read as a pattern. With include_untracked the files git
    neither tracks nor ignores are listed too.
    """
    specs = [f":(literal){path}" for path in paths]
    found: set[str] = set()
    for flags in (("--cached",), ("--others", "--exclude-standard")) if include_untracked else (("--cached",),):
        try:
            listed = subprocess.run(
                ["git", "-C", repo, "ls-files", *flags, "-z", "--", *specs],
                capture_output=True, text=True, check=False,
            )
        except OSError as error:
            return None, f"git could not be run ({error})"
        if listed.returncode != 0:
            return None, listed.stderr.strip() or "git ls-files failed"
        found.update(path for path in listed.stdout.split("\0") if path)
    return [path for path in sorted(found) if covers(path, paths)], ""


def make_repository(tree: str) -> str:
    """Make the tree a git repository holding its files in one commit; "" or why it could not be."""
    # An identity in the environment would outrank the options, so it is set there too.
    environment = {
        **os.environ,
        "GIT_AUTHOR_NAME": IDENTITY, "GIT_COMMITTER_NAME": IDENTITY,
        "GIT_AUTHOR_EMAIL": EMAIL, "GIT_COMMITTER_EMAIL": EMAIL,
    }
    for arguments in (("init", "-q"), ("add", "-A"), (*COMMIT_OPTIONS, "commit", "-q", "-m", "host closure")):
        try:
            done = subprocess.run(
                ["git", "-C", tree, *arguments], capture_output=True, text=True, check=False,
                env=environment,
            )
        except OSError as error:
            return f"git could not be run ({error})"
        if done.returncode != 0:
            what = "commit" if "commit" in arguments else arguments[0]
            return f"git {what} failed ({done.stderr.strip()})"
    return ""


def copy_into(repo: str, tree: str, files: list[str]) -> list[str]:
    """Copy the files into the tree, keeping their layout, and return those not in the working tree.

    A file git tracks but the working tree lacks has nothing to copy; it is
    named, not silently dropped, because the run then judges a smaller tree
    than the one declared.
    """
    absent = []
    for path in files:
        source = os.path.join(repo, path)
        if not os.path.lexists(source):
            absent.append(path)
            continue
        target = os.path.join(tree, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.islink(source):
            os.symlink(os.readlink(source), target)
        else:
            shutil.copy2(source, target)
    return absent


def declared_union(repo: str, host: list[str]) -> tuple[tuple[str, ...] | None, list[dict]]:
    """The union of the inputs of every unit the host tasks run, or None and the refusals that stop it."""
    catalogue = unit_reads.discover(repo)
    files, refusals = unit_reads.union(catalogue, host)
    if refusals:
        return None, refusals
    return tuple(files), []


def close(
    task: str, host: list[str], paths: tuple[str, ...] | None, repo: str, include_untracked: bool = False,
) -> int:
    """Run the host tasks in a tree of the tracked files under the paths, or among the
    union of the host units' declared inputs when no paths are given; return the exit status."""
    union = paths is None
    if union:
        paths, refusals = declared_union(repo, host)
        if paths is None:
            task_gate.say(
                f"HOST CLOSURE FAILED: the union of the host units' declared inputs cannot be read, "
                f"so the tree would be short of what a unit reads; {len(refusals)} declaration(s) "
                "missing or refused:"
            )
            for refusal in refusals:
                task_gate.say(f"    {refusal['unit']}: {refusal['entry']}: {refusal['reason']}")
            task_gate.say("Correct each unit's declaration (firmware/tools/unit_reads.py says where it lives).")
            return 1
        declared = f"the union of the host units' declared inputs ({len(paths)} file(s))"
        selection = f"{declared} selects"
    else:
        declared = ", ".join(paths)
        selection = f"the declared paths ({declared}) select"
    kind = "tracked or untracked" if include_untracked else "tracked"
    files, problem = tracked_under(repo, paths, include_untracked)
    if files is None:
        task_gate.say(
            f"HOST CLOSURE FAILED: the files git tracks among {declared} "
            f"could not be listed: {problem}"
        )
        return 1
    if not files:
        task_gate.say(
            f"HOST CLOSURE FAILED: {selection} no file git tracks "
            f"in {repo}, so a tree built from it holds nothing and could show nothing. A set "
            "that selects nothing fails the run rather than passing it."
        )
        return 1
    stale = [] if union else [path for path in paths if not any(covers(file, (path,)) for file in files)]
    if stale:
        task_gate.say(
            f"HOST CLOSURE FAILED: {len(stale)} declared path(s) select no file git "
            f"{'tracks or leaves untracked' if include_untracked else 'tracks'} in {repo}, so the "
            "declaration is stale and the tree built is not the one the round believes the tier reads:"
        )
        for path in stale:
            task_gate.say(f"    {path}")
        task_gate.say("Correct the paths given with --path: remove or rename each entry named above.")
        return 1
    with tempfile.TemporaryDirectory(prefix="host-closure-") as tree:
        absent = copy_into(repo, tree, files)
        task_gate.say(
            f"{LABEL}: copied {len(files) - len(absent)} {kind} file(s) among {declared} "
            f"into a tree at {tree}, and nothing else."
        )
        if absent:
            task_gate.say(
                f"HOST CLOSURE FAILED: {len(absent)} file(s) git tracks among {declared} "
                "are missing from the working tree, so the tree built is not the declared one:"
            )
            for path in absent:
                task_gate.say(f"    {path}")
            return 1
        problem = make_repository(tree)
        if problem:
            task_gate.say(f"HOST CLOSURE FAILED: the tree could not be made a git repository: {problem}")
            return 1
        environment = unit_observe.unobserved_environment(os.environ)
        for name in host:
            status = task_gate.run(task, name, tree, LABEL, "host tier, in the tree of declared inputs",
                                   env=environment)
            if status != 0:
                task_gate.say()
                if union:
                    advice = ("A task failing here that passes in the full tree has a unit that reads "
                              "something outside the union: either read only what is declared, or add "
                              "the path to the declaration of the unit that reads it, so the round runs "
                              "that unit when it changes.")
                else:
                    advice = ("A task failing here that passes in the full tree reads something outside "
                              "the paths given.")
                task_gate.say(
                    f"HOST CLOSURE FAILED: {name} failed (exit status {status}) in a tree holding "
                    f"only the {kind} files among {declared}. {advice}"
                )
                return 1
    task_gate.say()
    task_gate.say(
        f"HOST CLOSURE PASSED: {', '.join(host)} ran and passed in a tree holding only the "
        f"{len(files)} {kind} file(s) among {declared}."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", required=True, help="the task runner executable")
    parser.add_argument("--host", action="append", required=True, help="a host-tier task, in order")
    parser.add_argument(
        "--path", action="append", default=None,
        help="a path the tree is built from, in place of the union of the host units' declared inputs",
    )
    parser.add_argument("--repo", default=os.getcwd(), help="the repository root (default: here)")
    parser.add_argument(
        "--include-untracked", action="store_true",
        help="also copy the files git neither tracks nor ignores, to probe a branch before it is committed",
    )
    arguments = parser.parse_args(argv)
    paths = tuple(arguments.path) if arguments.path is not None else None
    return close(arguments.task, arguments.host, paths, arguments.repo, arguments.include_untracked)


if __name__ == "__main__":
    sys.exit(main())
