#!/usr/bin/env python3
"""The latest nightly verification result for main, read before any work is offered.

The nightly workflow runs the complete verification against main with nobody
watching, so its conclusion is the report. This reads the workflow's run
history through the GitHub command-line tool (`gh`, signed in with `gh auth
login`) and says what the latest completed run concluded.

The first line of output is a fixed verdict word, so a caller can branch on it
without parsing the rest:

  green    the latest completed run succeeded
  red      it concluded anything else, a timed-out run or one that never started included
  none     no run has completed (a fork or a new repository)
  unknown  the history could not be read, with the reason on the next line

Runs that were cancelled, skipped or neutral, and runs still in progress, say
nothing about main and are passed over in favour of an older completed run.

A night that carried an earlier full pass (nightly_carry.py) succeeded without
running a gate. It reads as green with the commit and link of the full pass it
carried, and says it was carried and by which run. A carried night whose full
pass cannot be found in the history read, or whose jobs cannot be read, is
unknown: it is never read as none or as a green that was not established.
The exit status is zero whenever a result was read, red and none included, and
non-zero only for unknown, so a red result is told from an unreadable one by
the verdict word and never by the status. Nothing here reports green for a
history it could not read.

With --durations it reads instead the per-unit durations file that the last
nightly that ran in full published, the artifact named unit-durations, fetched
by that run's id, and prints it as one JSON object: the run's id and link and
each unit's and product's measured seconds. A carried night ran no gate and
published none, so it is passed over for the full pass before it, as is a night
whose gates job did not run. A build round reads this to say how much time a
skipped unit saved. When the file cannot be read it prints why on standard error
and exits non-zero; it never makes up a duration.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile

import nightly_carry
import task_gate

PASSED_OVER = ("cancelled", "skipped", "neutral")
FIELDS = "conclusion,status,headSha,url,createdAt,databaseId"
HISTORY = "50"
TIMEOUT_SECONDS = 60


Unreadable = nightly_carry.Unreadable


def read_runs(gh: str, workflow: str, branch: str, timeout: float = TIMEOUT_SECONDS) -> list[dict]:
    if not math.isfinite(timeout) or timeout <= 0:
        raise Unreadable(f"the wait for '{gh}' must be a finite number of seconds above zero, not {timeout:g}")
    command = [gh, "run", "list", "--workflow", workflow, "--branch", branch,
               "--limit", HISTORY, "--json", FIELDS]
    try:
        done = subprocess.run(
            command, check=False, capture_output=True, text=True, errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise Unreadable(f"the GitHub command-line tool '{gh}' is not installed or not on PATH") from None
    except OSError as error:
        raise Unreadable(f"the GitHub command-line tool '{gh}' could not be started ({error})") from None
    except subprocess.TimeoutExpired:
        raise Unreadable(f"'{gh} run list' did not answer within {timeout:g} seconds") from None
    if done.returncode != 0:
        detail = " ".join(done.stderr.split()) or "no message"
        raise Unreadable(
            f"'{gh} run list' failed with exit status {done.returncode} ({detail}); "
            f"check that gh is signed in (gh auth status) and that workflow '{workflow}' exists"
        )
    try:
        runs = json.loads(done.stdout)
    except json.JSONDecodeError as error:
        raise Unreadable(f"'{gh} run list' wrote output that is not JSON ({error})") from None
    if not isinstance(runs, list) or not all(isinstance(run, dict) for run in runs):
        raise Unreadable(f"'{gh} run list' wrote JSON that is not a list of runs")
    return runs


def classify(runs: list[dict]) -> dict:
    """The verdict for a run history, newest first by creation time."""
    for index, run in enumerate(runs):
        for field in ("status", "createdAt"):
            value = run.get(field)
            if not isinstance(value, str) or not value:
                raise Unreadable(f"run {index} carries no usable '{field}'")
    ordered = sorted(runs, key=lambda run: run["createdAt"], reverse=True)
    for run in ordered:
        if run.get("status") != "completed":
            continue
        conclusion = run.get("conclusion")
        if not isinstance(conclusion, str) or not conclusion:
            raise Unreadable("a completed run carries no conclusion")
        if conclusion in PASSED_OVER:
            continue
        commit, url = run.get("headSha"), run.get("url")
        if not isinstance(commit, str) or not isinstance(url, str) or not commit or not url:
            raise Unreadable("the latest completed run carries no commit or link")
        return {
            "verdict": "green" if conclusion == "success" else "red",
            "conclusion": conclusion, "commit": commit, "url": url, "id": run.get("databaseId"),
            "created": run["createdAt"],
        }
    return {"verdict": "none", "reason": "no run of the workflow has completed"}


def carried(result: dict, runs: list[dict], gh: str, timeout: float) -> dict:
    """The result a green night stands for: its own, or the full pass it carried.

    A night is read as carried from its jobs. The pass it carried is the newest
    older run that succeeded and ran its gates, the one the decision tool
    judged the night against.
    """
    night = result.get("id")
    if isinstance(night, bool) or not isinstance(night, int):
        raise Unreadable("the latest completed run carries no usable 'databaseId'")
    if nightly_carry.kind_of(nightly_carry.read_jobs(gh, night, timeout)) != "carried":
        return result
    older = sorted((run for run in runs if run.get("status") == "completed" and run.get("conclusion") == "success"
                    and run.get("databaseId") != night
                    and nightly_carry.parse_time(run["createdAt"]) < nightly_carry.parse_time(result["created"])),
                   key=lambda run: nightly_carry.parse_time(run["createdAt"]), reverse=True)
    for run in older[:nightly_carry.MAX_LOOKUPS]:
        identifier = run.get("databaseId")
        if isinstance(identifier, bool) or not isinstance(identifier, int):
            raise Unreadable("a run that succeeded carries no usable 'databaseId'")
        if nightly_carry.kind_of(nightly_carry.read_jobs(gh, identifier, timeout)) == "full":
            commit, url = run.get("headSha"), run.get("url")
            if not isinstance(commit, str) or not isinstance(url, str) or not commit or not url:
                raise Unreadable("the full pass a night carried carries no commit or link")
            if commit != result["commit"]:
                raise Unreadable(
                    f"the night {result['url']} verified {result['commit']} but the full pass it carried, "
                    f"{url}, verified {commit}")
            age = nightly_carry.parse_time(result["created"]) - nightly_carry.parse_time(run["createdAt"])
            if age > nightly_carry.MAX_AGE:
                raise Unreadable(
                    f"the night {result['url']} carried the full pass {url}, which began {age.days} days "
                    f"before it, more than {nightly_carry.MAX_AGE.days}")
            return {"verdict": "green", "conclusion": "success", "commit": commit, "url": url,
                    "carried": True, "carried_by": result["url"]}
    raise Unreadable(
        f"the night {result['url']} carried an earlier full pass, which is not among the latest "
        f"runs that succeeded"
    )


#: The name the nightly publishes the per-unit durations file under (unit_reads_check.DURATIONS_ARTIFACT).
DURATIONS_ARTIFACT = "unit-durations"
#: The file's name inside the artifact.
DURATIONS_FILE = "unit-durations.json"
#: What the gates job concluded on a night that ran its gates, passing or not.
RAN_GATES = ("success", "failure")


def ran_in_full(gh: str, run_id: int, timeout: float) -> bool:
    """Whether a night ran its gates: its gates job concluded, passing or failing, rather than being skipped."""
    for job in nightly_carry.read_jobs(gh, run_id, timeout):
        if job.get("name") == nightly_carry.GATES_JOB:
            return job.get("conclusion") in RAN_GATES
    return False


def read_durations(gh: str, workflow: str, branch: str, timeout: float = TIMEOUT_SECONDS) -> dict:
    """The per-unit durations the last nightly that ran in full published, fetched by its run id.

    {"run", "url", "units", "products"}; raises Unreadable, saying why, when they cannot be read.
    """
    runs = read_runs(gh, workflow, branch, timeout)
    completed = sorted((run for run in runs if run.get("status") == "completed"
                        and run.get("conclusion") not in PASSED_OVER and isinstance(run.get("createdAt"), str)),
                       key=lambda run: run["createdAt"], reverse=True)
    for run in completed[:nightly_carry.MAX_LOOKUPS]:
        identifier = run.get("databaseId")
        if isinstance(identifier, bool) or not isinstance(identifier, int):
            raise Unreadable("a completed run carries no usable 'databaseId'")
        if not ran_in_full(gh, identifier, timeout):
            continue
        with tempfile.TemporaryDirectory(prefix="unit-durations-") as folder:
            command = [gh, "run", "download", str(identifier), "--name", DURATIONS_ARTIFACT, "--dir", folder]
            try:
                done = subprocess.run(command, check=False, capture_output=True, text=True, errors="replace",
                                      timeout=timeout)
            except (OSError, subprocess.SubprocessError) as error:
                raise Unreadable(f"'{gh} run download' could not be run ({error.__class__.__name__})") from None
            if done.returncode != 0:
                detail = " ".join(done.stderr.split()) or "no message"
                raise Unreadable(f"the {DURATIONS_ARTIFACT} artifact of run {identifier} could not be fetched "
                                 f"('{gh} run download' exited {done.returncode}: {detail})")
            try:
                with open(os.path.join(folder, DURATIONS_FILE), encoding="utf-8") as handle:
                    record = json.load(handle)
            except (OSError, ValueError) as error:
                raise Unreadable(f"the {DURATIONS_ARTIFACT} artifact of run {identifier} holds no readable "
                                 f"{DURATIONS_FILE} ({error.__class__.__name__})") from None
        units, products = (record or {}).get("units"), (record or {}).get("products", {})
        if not isinstance(units, dict) or not isinstance(products, dict) or not all(
                isinstance(value, (int, float)) and not isinstance(value, bool)
                for value in list(units.values()) + list(products.values())):
            raise Unreadable(f"the {DURATIONS_FILE} of run {identifier} does not give each unit's seconds as a number")
        return {"run": identifier, "url": run.get("url"), "units": units, "products": products}
    raise Unreadable(f"none of the latest {min(len(completed), nightly_carry.MAX_LOOKUPS)} completed nightly runs "
                     "ran its gates in full, so no durations file was published")


def report(result: dict, as_json: bool) -> None:
    result = {name: value for name, value in result.items() if name not in ("id", "created")}
    if as_json:
        task_gate.say(json.dumps(result))
        return
    task_gate.say(result["verdict"])
    if "reason" in result:
        task_gate.say(f"reason: {result['reason']}")
    else:
        task_gate.say(f"conclusion: {result['conclusion']}")
        task_gate.say(f"commit: {result['commit']}")
        task_gate.say(f"run: {result['url']}")
        if result.get("carried"):
            task_gate.say(f"carried: yes, by the night {result['carried_by']}, which ran no gate of its own")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workflow", required=True, help="the name the nightly workflow declares")
    parser.add_argument("--branch", required=True, help="the branch whose runs are read")
    parser.add_argument("--gh", default="gh", help="the GitHub command-line tool (default: gh)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS,
                        help=f"seconds to wait for the tool to answer (default: {TIMEOUT_SECONDS})")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    parser.add_argument("--durations", action="store_true",
                        help="print, as JSON, the per-unit durations the last nightly that ran in full published")
    arguments = parser.parse_args(argv)
    if arguments.durations:
        try:
            durations = read_durations(arguments.gh, arguments.workflow, arguments.branch, arguments.timeout)
        except Unreadable as reason:
            sys.stderr.write(f"daily_status: the durations cannot be read: {reason}\n")
            return 1
        task_gate.say(json.dumps(durations, sort_keys=True))
        return 0
    try:
        runs = read_runs(arguments.gh, arguments.workflow, arguments.branch, arguments.timeout)
        result = classify(runs)
        if result["verdict"] == "green":
            result = carried(result, runs, arguments.gh, arguments.timeout)
    except Unreadable as reason:
        report({"verdict": "unknown", "reason": str(reason)}, arguments.json)
        return 1
    report(result, arguments.json)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
