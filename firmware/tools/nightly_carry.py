#!/usr/bin/env python3
"""Decide whether a night's verification runs in full or carries the last full pass.

The nightly verification runs the complete verification against main on hosted
runners. Running it again over a commit it has already passed repeats a verdict
that is held, so a scheduled night ends early, reporting the earlier pass, when
nothing it could find has changed. This is the decision, kept out of the
workflow so it can be driven with synthetic histories.

A scheduled night is carried only when all of these hold:

  - the newest completed run of the workflow on main succeeded;
  - the newest full pass, the newest run whose gates job succeeded, verified the
    commit main's head is now;
  - that full pass began at most seven days ago.

Every other night runs in full: a different head, a pass older than seven days,
a newest completed run that failed or was cancelled, no full pass in the history
read, and a history that cannot be read or is of the wrong shape. A run started
by hand always runs in full. The decision fails towards running: nothing here
exits non-zero for a history it cannot read, it answers run and says why.

A carried night is a run that succeeded with its gates job skipped and its carry
job succeeded. It is not a full pass, so the age that counts is the original
pass's and a chain of carried nights cannot keep one pass in force past the
seven days.

The output is one `name=value` line per answer, the form the hosted workflow
appends to its step outputs: `action` (run or skip), `reason`, and for a skip
`carried_run`, `carried_commit`, `carried_url` and `carried_at`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import subprocess
import sys
from typing import Callable

#: The names the nightly workflow gives its gates job and its carry job. A test
#: holds them equal to what the workflow declares.
GATES_JOB = "Every gate but the sweep"
CARRY_JOB = "Carried from an earlier full pass"

#: The longest a full pass is carried.
MAX_AGE = datetime.timedelta(days=7)
#: How many runs' jobs are read, newest first, looking for the full pass.
MAX_LOOKUPS = 10
HISTORY = "50"
RUN_FIELDS = "databaseId,headSha,createdAt,conclusion,status,url"
TIMEOUT_SECONDS = 60


class Unreadable(Exception):
    """Something the decision needs could not be read; the message is the reason."""


def gh_json(gh: str, arguments: list[str], timeout: float = TIMEOUT_SECONDS):
    """The JSON the GitHub command-line tool prints for the arguments, or Unreadable."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise Unreadable(f"the wait for '{gh}' must be a finite number of seconds above zero, not {timeout:g}")
    try:
        done = subprocess.run(
            [gh, *arguments], check=False, capture_output=True, text=True, errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise Unreadable(f"the GitHub command-line tool '{gh}' is not installed or not on PATH") from None
    except OSError as error:
        raise Unreadable(f"the GitHub command-line tool '{gh}' could not be started ({error})") from None
    except subprocess.TimeoutExpired:
        raise Unreadable(f"'{gh} {' '.join(arguments[:2])}' did not answer within {timeout:g} seconds") from None
    if done.returncode != 0:
        detail = " ".join(done.stderr.split()) or "no message"
        raise Unreadable(f"'{gh} {' '.join(arguments[:2])}' failed with exit status {done.returncode} ({detail})")
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as error:
        raise Unreadable(f"'{gh} {' '.join(arguments[:2])}' wrote output that is not JSON ({error})") from None


def read_jobs(gh: str, run_id: int, timeout: float = TIMEOUT_SECONDS) -> list[dict]:
    """The jobs of one run as the command-line tool lists them."""
    answer = gh_json(gh, ["run", "view", str(run_id), "--json", "jobs"], timeout)
    jobs = answer.get("jobs") if isinstance(answer, dict) else None
    if not isinstance(jobs, list) or not all(isinstance(job, dict) for job in jobs):
        raise Unreadable(f"the jobs of run {run_id} are not a list of jobs")
    return jobs


def kind_of(jobs: list[dict]) -> str:
    """full, carried or other, for the jobs of a run that succeeded."""
    conclusions = {}
    for job in jobs:
        name = job.get("name")
        if isinstance(name, str):
            conclusions[name] = job.get("conclusion")
    if conclusions.get(GATES_JOB) == "success":
        return "full"
    if conclusions.get(CARRY_JOB) == "success":
        return "carried"
    return "other"


def parse_time(value) -> datetime.datetime:
    if not isinstance(value, str) or not value:
        raise Unreadable("a run carries no usable 'createdAt'")
    try:
        moment = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise Unreadable(f"a run's 'createdAt' ({value!r}) is not a time") from None
    if moment.tzinfo is None:
        raise Unreadable(f"a run's 'createdAt' ({value!r}) names no time zone")
    return moment


def completed(runs, current_run_id: int | None) -> list[dict]:
    """The completed runs, newest first, each checked to carry what the decision reads."""
    if not isinstance(runs, list) or not all(isinstance(run, dict) for run in runs):
        raise Unreadable("the run history is not a list of runs")
    kept = []
    for index, run in enumerate(runs):
        status = run.get("status")
        if not isinstance(status, str) or not status:
            raise Unreadable(f"run {index} carries no usable 'status'")
        if status != "completed" or run.get("databaseId") == current_run_id:
            continue
        for field, kind in (("conclusion", str), ("headSha", str), ("url", str), ("databaseId", int)):
            value = run.get(field)
            if not isinstance(value, kind) or isinstance(value, bool) or value == "":
                raise Unreadable(f"completed run {index} carries no usable '{field}'")
        parse_time(run.get("createdAt"))
        kept.append(run)
    return sorted(kept, key=lambda run: parse_time(run["createdAt"]), reverse=True)


def decide(runs, head: str, event: str, now: datetime.datetime,
           current_run_id: int | None, jobs_for: Callable[[int], list[dict]]) -> dict:
    """run or skip, with the reason; a skip also names the carried run."""
    if event != "schedule":
        return {"action": "run", "reason": f"started by hand ({event or 'no event named'}), which always runs in full"}
    try:
        if not isinstance(head, str) or not head:
            raise Unreadable("main's head commit was not given")
        history = completed(runs, current_run_id)
        if not history:
            return {"action": "run", "reason": "no earlier run of the workflow has completed"}
        newest = history[0]
        if newest["conclusion"] != "success":
            return {"action": "run",
                    "reason": f"the newest completed run, {newest['url']}, concluded {newest['conclusion']}"}
        passed = None
        looked = 0
        for run in history:
            if run["conclusion"] != "success":
                continue
            if looked == MAX_LOOKUPS:
                break
            looked += 1
            if kind_of(jobs_for(run["databaseId"])) == "full":
                passed = run
                break
        if passed is None:
            return {"action": "run", "reason": "no full pass is among the latest runs that succeeded"}
        if passed["headSha"] != head:
            return {"action": "run",
                    "reason": f"main is at {head}, not {passed['headSha']}, the commit the last full pass verified"}
        age = now - parse_time(passed["createdAt"])
        if age < datetime.timedelta(0):
            return {"action": "run", "reason": "the last full pass is dated after now, so its age cannot be trusted"}
        if age > MAX_AGE:
            return {"action": "run",
                    "reason": f"the last full pass, {passed['url']}, began {age.days} days ago, more than {MAX_AGE.days}"}
    except Unreadable as reason:
        return {"action": "run", "reason": f"the history could not be read ({reason}), so the night runs in full"}
    return {
        "action": "skip",
        "reason": f"main is unchanged since the full pass {passed['url']} began {age.days} days ago",
        "carried_run": str(passed["databaseId"]), "carried_commit": passed["headSha"],
        "carried_url": passed["url"], "carried_at": passed["createdAt"],
    }


def report(answer: dict) -> None:
    for name, value in answer.items():
        sys.stdout.write(f"{name}={' '.join(str(value).split())}\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workflow", required=True, help="the name the nightly workflow declares")
    parser.add_argument("--branch", required=True, help="the branch whose runs are read")
    parser.add_argument("--head", required=True, help="the commit main's head is at")
    parser.add_argument("--event", required=True, help="the event that started this run")
    parser.add_argument("--run-id", type=int, default=None, help="this run's own id, left out of the history")
    parser.add_argument("--now", default=None, help="the time now, RFC 3339 (default: the clock)")
    parser.add_argument("--gh", default="gh", help="the GitHub command-line tool (default: gh)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS,
                        help=f"seconds to wait for the tool to answer (default: {TIMEOUT_SECONDS})")
    arguments = parser.parse_args(argv)
    try:
        now = parse_time(arguments.now) if arguments.now else datetime.datetime.now(datetime.timezone.utc)
    except Unreadable as reason:
        report({"action": "run", "reason": f"the time now could not be read ({reason}), so the night runs in full"})
        return 0
    try:
        runs = gh_json(arguments.gh, ["run", "list", "--workflow", arguments.workflow, "--branch", arguments.branch,
                                      "--limit", HISTORY, "--json", RUN_FIELDS], arguments.timeout)
    except Unreadable as reason:
        runs = reason
    if isinstance(runs, Unreadable):
        report({"action": "run", "reason": f"the history could not be read ({runs}), so the night runs in full"})
        return 0
    report(decide(runs, arguments.head, arguments.event, now, arguments.run_id,
                  lambda run_id: read_jobs(arguments.gh, run_id, arguments.timeout)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
