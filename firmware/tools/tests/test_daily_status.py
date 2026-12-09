#!/usr/bin/env python3
"""The daily status reader says what main's latest nightly verification concluded.

The GitHub command-line tool is a shell script that answers with the run history
it is given, or fails the way it is told to, so every verdict is observed
without a network or an account behind it. The declaration of the task and the
nightly workflow's name are read from the repository as text, so these need
nothing beyond the standard library.
"""

from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

from round_gate_fixtures import task_commands  # noqa: E402
import nightly_carry  # noqa: E402
import workflow_declarations  # noqa: E402

READER = os.path.join(TOOLS, "daily_status.py")
WORKFLOW = "Nightly verification"


UNIT_READS = {
    "paths": ["Taskfile.yml", ".github/workflows/nightly-verify.yml", "firmware/tools/daily_status.py"],
    "tools": ["python"],
}


def run(sha: str, conclusion: str | None, status: str, created: str) -> dict:
    return {"headSha": sha, "conclusion": conclusion, "status": status, "databaseId": identifier(sha),
            "createdAt": created, "url": f"https://example.test/runs/{sha}"}


def identifier(sha: str) -> int:
    """A run's id, stable for a name, so a test can say which run's jobs the stand-in answers for."""
    return 1000 + sum(ord(letter) * 31 ** place for place, letter in enumerate(sha)) % 100000


def jobs(*pairs: tuple[str, str]) -> str:
    return json.dumps({"jobs": [{"name": name, "conclusion": conclusion} for name, conclusion in pairs]})


FULL_PASS = jobs((nightly_carry.GATES_JOB, "success"), (nightly_carry.CARRY_JOB, "skipped"))
CARRIED_NIGHT = jobs((nightly_carry.GATES_JOB, "skipped"), (nightly_carry.CARRY_JOB, "success"))


def done(sha: str, conclusion: str, created: str) -> dict:
    return run(sha, conclusion, "completed", created)


class Reader:
    """Runs the reader against a stand-in for gh that prints a history or fails."""

    def __init__(self, directory: str):
        self.directory = directory
        self.argv_log = os.path.join(directory, "argv.log")

    def gh(self, stdout: str = "", status: int = 0, stderr: str = "", delay: int = 0,
           views: dict[int, str] | None = None, view_status: int = 0) -> str:
        """The stand-in: `run view` answers the jobs given for that run id, a full pass for any other."""
        path = os.path.join(self.directory, "gh")
        cases = "".join(f"  {run_id}) printf '%s' {shlex.quote(body)};;\n" for run_id, body in (views or {}).items())
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                f'echo "$@" >> {shlex.quote(self.argv_log)}\n'
                'if [ "$2" = view ]; then\n'
                f'  if [ {view_status} -ne 0 ]; then echo "gh: no such run" >&2; exit {view_status}; fi\n'
                f'  case "$3" in\n{cases}  *) printf \'%s\' {shlex.quote(FULL_PASS)};;\n  esac\n  exit 0\n'
                "fi\n"
                + (f"exec sleep {delay}\n" if delay else "")  # exec: no orphan keeps the pipes open after the kill
                + f"printf '%s' {shlex.quote(stdout)}\n"
                f"printf '%s' {shlex.quote(stderr)} >&2\n"
                f"exit {status}\n"
            )
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def read(self, gh: str, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, READER, "--workflow", WORKFLOW, "--branch", "main", "--gh", gh, *flags],
            capture_output=True, text=True, check=False,
        )

    def history(self, runs: list[dict], *flags: str) -> subprocess.CompletedProcess:
        return self.read(self.gh(json.dumps(runs)), *flags)


class TheReaderStatesTheLatestNightlyResult(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.reader = Reader(self._directory.name)

    def lines(self, outcome: subprocess.CompletedProcess) -> list[str]:
        return outcome.stdout.splitlines()

    def as_json(self, outcome: subprocess.CompletedProcess) -> dict:
        return json.loads(outcome.stdout)

    def assertUnknown(self, gh: str, mention: str = "", *flags: str):
        """Unknown in text and in JSON, each with a non-empty reason and a non-zero exit."""
        text = self.reader.read(gh, *flags)
        lines = self.lines(text)
        self.assertEqual(lines[0], "unknown")
        self.assertNotEqual(text.returncode, 0)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].startswith("reason: ") and lines[1][len("reason: "):].strip(), lines)
        self.assertIn(mention, lines[1])
        self.assertNotIn("green", text.stdout.replace("unknown", ""))
        structured = self.reader.read(gh, *flags, "--json")
        self.assertNotEqual(structured.returncode, 0)
        result = self.as_json(structured)
        self.assertEqual(result["verdict"], "unknown")
        self.assertTrue(result["reason"].strip())
        self.assertIn(mention, result["reason"])
        self.assertNotIn("commit", result)

    def assertRead(self, history: list[dict], verdict: str, commit: str | None = None):
        """A read verdict in text and in JSON, both exiting zero."""
        text = self.reader.history(history)
        self.assertEqual((text.returncode, self.lines(text)[0]), (0, verdict))
        structured = self.reader.history(history, "--json")
        self.assertEqual(structured.returncode, 0)
        result = self.as_json(structured)
        self.assertEqual(result["verdict"], verdict)
        if commit is not None:
            self.assertIn(f"commit: {commit}", text.stdout)
            self.assertEqual(result["commit"], commit)
        else:
            self.assertEqual(self.lines(text)[1], f"reason: {result['reason']}")
            self.assertEqual(result["reason"], "no run of the workflow has completed")

    def test_a_passing_run_is_green_with_its_commit_and_link(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        outcome = self.reader.history([done("aaa111", "success", "2026-10-15T02:00:00Z")])
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(self.lines(outcome), [
            "green", "conclusion: success", "commit: aaa111", "run: https://example.test/runs/aaa111"])
        as_json = self.as_json(self.reader.history([done("aaa111", "success", "2026-10-15T02:00:00Z")], "--json"))
        self.assertEqual(as_json, {"verdict": "green", "conclusion": "success", "commit": "aaa111",
                                   "url": "https://example.test/runs/aaa111"})

    def test_a_failing_run_is_red_and_still_exits_zero(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        history = [done("bbb222", "failure", "2026-10-15T02:00:00Z")]
        outcome = self.reader.history(history)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(self.lines(outcome)[0], "red")
        self.assertIn("conclusion: failure", outcome.stdout)
        self.assertIn("commit: bbb222", outcome.stdout)
        self.assertIn("run: https://example.test/runs/bbb222", outcome.stdout)
        as_json = self.as_json(self.reader.history(history, "--json"))
        self.assertEqual((as_json["verdict"], as_json["conclusion"], as_json["commit"]),
                         ("red", "failure", "bbb222"))

    def test_a_timed_out_or_unstarted_run_is_red_not_an_older_green(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        for conclusion in ("timed_out", "startup_failure", "action_required"):
            with self.subTest(conclusion=conclusion):
                history = [done("new", conclusion, "2026-10-15T02:00:00Z"),
                           done("old", "success", "2026-10-14T02:00:00Z")]
                self.assertRead(history, "red", "new")
                self.assertIn(f"conclusion: {conclusion}", self.reader.history(history).stdout)
                self.assertEqual(self.as_json(self.reader.history(history, "--json"))["conclusion"], conclusion)

    def test_no_runs_reads_as_none_and_exits_zero(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        self.assertRead([], "none")
        self.assertNotIn("commit", self.as_json(self.reader.history([], "--json")))

    def test_only_in_progress_runs_read_as_none(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        history = [run("p1", None, "in_progress", "2026-10-15T02:00:00Z"),
                   run("p2", None, "queued", "2026-10-14T02:00:00Z")]
        self.assertRead(history, "none")

    def test_only_passed_over_runs_read_as_none(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        history = [done("c1", "cancelled", "2026-10-15T02:00:00Z"),
                   done("c2", "skipped", "2026-10-14T02:00:00Z"),
                   done("c3", "neutral", "2026-10-13T02:00:00Z")]
        self.assertRead(history, "none")

    def test_a_newer_unfinished_or_passed_over_run_yields_to_an_older_completed_one(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        for newer in (run("new", None, "in_progress", "2026-10-16T02:00:00Z"),
                      done("new", "cancelled", "2026-10-16T02:00:00Z"),
                      done("new", "skipped", "2026-10-16T02:00:00Z"),
                      done("new", "neutral", "2026-10-16T02:00:00Z")):
            for older, verdict in (("failure", "red"), ("success", "green")):
                with self.subTest(newer=newer["conclusion"] or newer["status"], older=older):
                    # The order the tool lists them in does not decide: createdAt does.
                    history = [done("old", older, "2026-10-15T02:00:00Z"), newer]
                    self.assertRead(history, verdict, "old")

    def test_the_newest_completed_run_decides_over_an_older_one(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        history = [done("old", "success", "2026-10-14T02:00:00Z"),
                   done("new", "failure", "2026-10-15T02:00:00Z")]
        self.assertRead(history, "red", "new")

    def test_the_tool_is_asked_for_main_and_the_named_workflow_only(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        self.reader.history([])
        with open(self.reader.argv_log, encoding="utf-8") as handle:
            asked = handle.read().strip()
        self.assertIn(f"--workflow {WORKFLOW}", asked)
        self.assertIn("--branch main", asked)

    def test_a_failing_call_is_unknown_with_its_reason(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        gh = self.reader.gh(status=4, stderr="gh: To use GitHub CLI, run: gh auth login")
        self.assertUnknown(gh, "gh auth login")

    def test_a_missing_workflow_is_unknown_not_none(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        gh = self.reader.gh(status=1, stderr="could not find any workflows named Nightly verification")
        self.assertUnknown(gh, "could not find any workflows")

    def test_malformed_output_is_unknown(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        for text in ("not json at all", "", '{"conclusion": "success"}', '["success"]',
                     json.dumps([done("x", "", "2026-10-15T02:00:00Z")]),
                     json.dumps([{"status": "completed", "conclusion": "success", "createdAt": "2026-10-15T02:00:00Z"}])):
            with self.subTest(text=text):
                self.assertUnknown(self.reader.gh(stdout=text))

    def test_a_missing_tool_is_unknown_and_named(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        absent = os.path.join(self._directory.name, "no-such-gh")
        self.assertUnknown(absent, absent)

    def test_a_tool_that_cannot_be_executed_is_unknown_and_named(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        gh = self.reader.gh(stdout="[]")
        os.chmod(gh, 0o644)
        self.assertUnknown(gh, "could not be started")

    def test_a_tool_that_does_not_answer_in_time_is_unknown_and_names_the_wait(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        gh = self.reader.gh(stdout="[]", delay=30)
        self.assertUnknown(gh, "did not answer within 0.5 seconds", "--timeout", "0.5")

    def test_a_wait_that_is_not_a_positive_finite_number_is_unknown_with_a_verdict(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        gh = self.reader.gh(stdout="[]")
        for value in ("nan", "inf", "-inf", "1e999", "0", "-1"):
            with self.subTest(timeout=value):
                self.assertUnknown(gh, "finite number of seconds above zero", f"--timeout={value}")

    def test_a_run_of_the_wrong_shape_is_unknown_never_read_as_none_or_an_older_green(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: The daily status reader states main's latest nightly result and never reports a result it could not read
        older = done("old", "success", "2026-10-14T02:00:00Z")
        no_created = done("new", "failure", "2026-10-15T02:00:00Z")
        del no_created["createdAt"]
        no_status = done("new", "failure", "2026-10-15T02:00:00Z")
        del no_status["status"]
        cases = {
            "empty run": ([{}], "status"),
            "no createdAt on the newest, older green present": ([no_created, older], "createdAt"),
            "null createdAt": ([dict(no_created, createdAt=None), older], "createdAt"),
            "numeric createdAt": ([dict(no_created, createdAt=5), older], "createdAt"),
            "no status": ([no_status, older], "status"),
            "null status": ([run("new", "failure", None, "2026-10-15T02:00:00Z"), older], "status"),
            "completed with null conclusion": (
                [run("new", None, "completed", "2026-10-15T02:00:00Z"), older], "conclusion"),
        }
        for name, (history, field) in cases.items():
            with self.subTest(case=name):
                self.assertUnknown(self.reader.gh(stdout=json.dumps(history)), field)


def night(name: str, sha: str, created: str, conclusion: str = "success") -> dict:
    """A completed run named by `name`, verifying commit `sha`; two runs may verify one commit."""
    return {"headSha": sha, "conclusion": conclusion, "status": "completed", "databaseId": identifier(name),
            "createdAt": created, "url": f"https://example.test/runs/{name}"}


class TheReaderReadsACarriedNightAsThePassItCarried(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.reader = Reader(self._directory.name)

    def read(self, history: list[dict], views: dict[str, str], *flags: str, view_status: int = 0):
        stand_in = self.reader.gh(json.dumps(history), views={identifier(name): body for name, body in views.items()},
                                  view_status=view_status)
        return self.reader.read(stand_in, *flags)

    def test_a_carried_night_is_green_with_the_carried_commit_and_says_it_was_carried(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("full", "aaa111", "2026-11-26T02:00:00Z"), night("carry", "aaa111", "2026-11-27T02:00:00Z")]
        views = {"full": FULL_PASS, "carry": CARRIED_NIGHT}
        text = self.read(history, views)
        self.assertEqual(text.returncode, 0)
        self.assertEqual(text.stdout.splitlines(), [
            "green", "conclusion: success", "commit: aaa111", "run: https://example.test/runs/full",
            "carried: yes, by the night https://example.test/runs/carry, which ran no gate of its own"])
        as_json = json.loads(self.read(history, views, "--json").stdout)
        self.assertEqual(as_json, {
            "verdict": "green", "conclusion": "success", "commit": "aaa111",
            "url": "https://example.test/runs/full", "carried": True,
            "carried_by": "https://example.test/runs/carry"})

    def test_a_chain_of_carried_nights_reads_as_the_one_full_pass_beneath_it(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("old", "zzz000", "2026-11-20T02:00:00Z"), night("full", "aaa111", "2026-11-24T02:00:00Z"),
                   night("c1", "aaa111", "2026-11-25T02:00:00Z"), night("c2", "aaa111", "2026-11-26T02:00:00Z"),
                   night("c3", "aaa111", "2026-11-27T02:00:00Z")]
        views = {"old": FULL_PASS, "full": FULL_PASS, "c1": CARRIED_NIGHT, "c2": CARRIED_NIGHT, "c3": CARRIED_NIGHT}
        result = json.loads(self.read(history, views, "--json").stdout)
        self.assertEqual((result["verdict"], result["commit"], result["url"], result["carried_by"]),
                         ("green", "aaa111", "https://example.test/runs/full", "https://example.test/runs/c3"))

    def test_a_night_that_ran_in_full_prints_exactly_what_it_printed_before(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("full", "aaa111", "2026-11-27T02:00:00Z")]
        self.assertEqual(self.read(history, {"full": FULL_PASS}).stdout.splitlines(), [
            "green", "conclusion: success", "commit: aaa111", "run: https://example.test/runs/full"])
        self.assertNotIn("carried", self.read(history, {"full": FULL_PASS}, "--json").stdout)

    def test_a_carried_night_whose_pass_is_not_in_the_history_is_unknown_never_none_or_green(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        for name, history, views in (
            ("no older run", [night("carry", "aaa111", "2026-11-27T02:00:00Z")], {"carry": CARRIED_NIGHT}),
            ("only carried nights beneath",
             [night("c1", "aaa111", "2026-11-26T02:00:00Z"), night("c2", "aaa111", "2026-11-27T02:00:00Z")],
             {"c1": CARRIED_NIGHT, "c2": CARRIED_NIGHT}),
            ("older runs failed their gates",
             [night("bad", "aaa111", "2026-11-26T02:00:00Z"), night("carry", "aaa111", "2026-11-27T02:00:00Z")],
             {"bad": jobs((nightly_carry.GATES_JOB, "failure")), "carry": CARRIED_NIGHT}),
        ):
            with self.subTest(case=name):
                outcome = self.read(history, views)
                lines = outcome.stdout.splitlines()
                self.assertNotEqual(outcome.returncode, 0)
                self.assertEqual(lines[0], "unknown")
                self.assertIn("carried an earlier full pass", lines[1])
                self.assertNotIn("green", outcome.stdout.replace("unknown", ""))
                structured = json.loads(self.read(history, views, "--json").stdout)
                self.assertEqual(structured["verdict"], "unknown")

    def test_jobs_that_cannot_be_read_make_a_green_night_unknown(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("full", "aaa111", "2026-11-27T02:00:00Z")]
        failing = self.read(history, {}, view_status=1)
        self.assertEqual((failing.returncode != 0, failing.stdout.splitlines()[0]), (True, "unknown"))
        self.assertIn("failed with exit status 1", failing.stdout)
        stand_in = self.reader.gh(json.dumps(history), views={identifier("full"): "not json"})
        garbled = self.reader.read(stand_in)
        self.assertEqual(garbled.stdout.splitlines()[0], "unknown")
        wrong_shape = self.reader.read(self.reader.gh(json.dumps(history), views={identifier("full"): '{"jobs": 3}'}))
        self.assertEqual(wrong_shape.stdout.splitlines()[0], "unknown")

    def test_a_carried_pass_older_than_seven_days_or_on_another_commit_is_unknown_and_exactly_seven_days_is_green(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        views = {"full": FULL_PASS, "carry": CARRIED_NIGHT}
        cases = (
            ("exactly seven days", "2026-11-20T02:00:00Z", "aaa111", "green"),
            ("one second over seven days", "2026-11-20T01:59:59Z", "aaa111", "unknown"),
            ("another commit", "2026-11-26T02:00:00Z", "bbb222", "unknown"),
        )
        for name, pass_time, pass_sha, verdict in cases:
            with self.subTest(case=name):
                history = [night("full", pass_sha, pass_time), night("carry", "aaa111", "2026-11-27T02:00:00Z")]
                outcome = self.read(history, views)
                self.assertEqual(outcome.stdout.splitlines()[0], verdict)
                self.assertEqual(outcome.returncode == 0, verdict == "green")
        history = [night("full", "aaa111", "2026-11-20T01:59:59Z"), night("carry", "aaa111", "2026-11-27T02:00:00Z")]
        self.assertIn("more than 7", self.read(history, views).stdout)
        history = [night("full", "bbb222", "2026-11-26T02:00:00Z"), night("carry", "aaa111", "2026-11-27T02:00:00Z")]
        self.assertIn("verified bbb222", self.read(history, views).stdout)

    def test_a_time_with_no_zone_on_the_carried_pass_is_unknown(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("full", "aaa111", "2026-11-26T02:00:00"), night("carry", "aaa111", "2026-11-27T02:00:00Z")]
        outcome = self.read(history, {"full": FULL_PASS, "carry": CARRIED_NIGHT})
        self.assertEqual(outcome.stdout.splitlines()[0], "unknown")
        self.assertIn("no time zone", outcome.stdout)

    def test_a_red_night_is_not_resolved_through_its_jobs(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        history = [night("full", "aaa111", "2026-11-26T02:00:00Z"), night("bad", "aaa111", "2026-11-27T02:00:00Z", "failure")]
        outcome = self.read(history, {}, view_status=1)
        self.assertEqual((outcome.returncode, outcome.stdout.splitlines()[0]), (0, "red"))

    def test_the_job_names_the_reader_recognises_are_the_names_the_nightly_declares(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        with open(os.path.join(REPOSITORY, ".github", "workflows", "nightly-verify.yml"), encoding="utf-8") as handle:
            declared = handle.read()
        for job, name in (("gates", nightly_carry.GATES_JOB), ("carry", nightly_carry.CARRY_JOB)):
            self.assertEqual(workflow_declarations.find(declared, "jobs", job, "name")[0], name)


class TheTaskAsksForTheWorkflowTheNightlyDeclares(unittest.TestCase):
    def test_the_workflow_name_the_task_passes_equals_the_name_the_nightly_declares(self):
        # SOL-VERIFY-DAILY-STATUS-READ-FIRST.C1: A test also holds the workflow name the command asks for equal to the name the nightly workflow declares
        with open(os.path.join(REPOSITORY, "Taskfile.yml"), encoding="utf-8") as handle:
            commands = task_commands(handle.read(), "check:daily")
        self.assertEqual(len(commands), 1, "task check:daily must declare exactly one command (renamed or split?)")
        (command,) = commands
        words = shlex.split(command)
        self.assertIn("daily_status.py", " ".join(words))
        asked = words[words.index("--workflow") + 1]
        self.assertEqual(words[words.index("--branch") + 1], "main")
        with open(os.path.join(REPOSITORY, ".github", "workflows", "nightly-verify.yml"), encoding="utf-8") as handle:
            declared, _ = workflow_declarations.find(handle.read(), "name")
        self.assertEqual(asked, declared)


if __name__ == "__main__":
    unittest.main()
