#!/usr/bin/env python3
"""The decision whether a night carries the last full pass or runs in full.

Driven with synthetic run histories and a stand-in for the GitHub tool, so every
answer is observed without a network or an account behind it. The names the
decision recognises are read from the nightly workflow as text and held equal
to what it declares, so the standard library is all this needs.
"""

from __future__ import annotations

import datetime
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

import nightly_carry  # noqa: E402
import workflow_declarations  # noqa: E402

TOOL = os.path.join(TOOLS, "nightly_carry.py")
NOW = datetime.datetime(2026, 11, 29, 3, 0, tzinfo=datetime.timezone.utc)
HEAD = "head0001"


UNIT_READS = {
    "paths": [".github/workflows/nightly-verify.yml"],
    "tools": ["python"],
}


def at(days: float, seconds: int = 0) -> str:
    """A time the given days and seconds before NOW, as the code host writes it."""
    moment = NOW - datetime.timedelta(days=days, seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def entry(run_id: int, sha: str, conclusion: str | None, created: str, status: str = "completed") -> dict:
    return {"databaseId": run_id, "headSha": sha, "conclusion": conclusion, "status": status,
            "createdAt": created, "url": f"https://example.test/runs/{run_id}"}


FULL = [{"name": nightly_carry.GATES_JOB, "conclusion": "success"},
        {"name": nightly_carry.CARRY_JOB, "conclusion": "skipped"}]
CARRIED = [{"name": nightly_carry.GATES_JOB, "conclusion": "skipped"},
           {"name": nightly_carry.CARRY_JOB, "conclusion": "success"}]
FAILED_GATES = [{"name": nightly_carry.GATES_JOB, "conclusion": "failure"}]


def jobs_by_run(table: dict):
    """A jobs lookup answering from a table, and failing the way an unreadable run does."""
    def lookup(run_id: int):
        if run_id not in table:
            raise nightly_carry.Unreadable(f"run {run_id} is not in the table")
        return table[run_id]
    return lookup


def decide(runs, jobs: dict, event: str = "schedule", head: str = HEAD, current: int | None = 99):
    return nightly_carry.decide(runs, head, event, NOW, current, jobs_by_run(jobs))


class TheDecisionCarriesOnlyAFreshPassOfTheSameHead(unittest.TestCase):
    def assertRuns(self, answer: dict, mention: str):
        self.assertEqual(answer["action"], "run", answer)
        self.assertIn(mention, answer["reason"])
        self.assertNotIn("carried_run", answer)

    def test_a_fresh_pass_of_the_same_head_is_carried_and_named(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        runs = [entry(10, HEAD, "success", at(1))]
        answer = decide(runs, {10: FULL})
        self.assertEqual(answer["action"], "skip")
        self.assertEqual((answer["carried_run"], answer["carried_commit"], answer["carried_url"],
                          answer["carried_at"]), ("10", HEAD, "https://example.test/runs/10", at(1)))
        self.assertIn("https://example.test/runs/10", answer["reason"])

    def test_a_pass_of_another_head_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        self.assertRuns(decide([entry(10, "other000", "success", at(1))], {10: FULL}), "other000")

    def test_a_pass_exactly_seven_days_old_is_carried_and_one_second_older_runs(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        self.assertEqual(decide([entry(10, HEAD, "success", at(7))], {10: FULL})["action"], "skip")
        self.assertRuns(decide([entry(10, HEAD, "success", at(7, 1))], {10: FULL}), "more than 7")

    def test_a_newest_completed_run_that_did_not_succeed_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        for conclusion in ("failure", "cancelled", "timed_out", "startup_failure", "skipped"):
            with self.subTest(conclusion=conclusion):
                runs = [entry(10, HEAD, "success", at(2)), entry(11, HEAD, conclusion, at(1))]
                self.assertRuns(decide(runs, {10: FULL, 11: FAILED_GATES}), conclusion)

    def test_a_history_with_no_completed_run_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        self.assertRuns(decide([], {}), "no earlier run")

    def test_the_current_run_and_runs_in_progress_are_not_history(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        runs = [entry(99, HEAD, None, at(0), "in_progress"), entry(98, HEAD, None, at(0), "queued"),
                entry(10, HEAD, "success", at(1))]
        self.assertEqual(decide(runs, {10: FULL})["action"], "skip")
        self.assertRuns(decide([entry(99, HEAD, None, at(0), "in_progress")], {}), "no earlier run")
        # Even the current run, if the history lists it as completed, is not an earlier pass.
        self.assertRuns(decide([entry(99, HEAD, "success", at(0))], {99: FULL}), "no earlier run")

    def test_a_history_with_successes_but_no_full_pass_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        runs = [entry(10, HEAD, "success", at(1)), entry(11, HEAD, "success", at(2))]
        self.assertRuns(decide(runs, {10: CARRIED, 11: FAILED_GATES}), "no full pass")

    def test_the_search_for_the_full_pass_is_bounded(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        count = nightly_carry.MAX_LOOKUPS + 3
        runs = [entry(100 + n, HEAD, "success", at(0.1 * (n + 1))) for n in range(count)]
        asked = []

        def lookup(run_id: int):
            asked.append(run_id)
            return CARRIED

        answer = nightly_carry.decide(runs, HEAD, "schedule", NOW, 99, lookup)
        self.assertRuns(answer, "no full pass")
        self.assertEqual(len(asked), nightly_carry.MAX_LOOKUPS)

    def test_a_manual_start_always_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        runs = [entry(10, HEAD, "success", at(1))]
        for event in ("workflow_dispatch", "push", "", None):
            with self.subTest(event=event):
                self.assertRuns(decide(runs, {10: FULL}, event=event), "by hand")

    def test_a_history_that_cannot_be_read_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        good = entry(10, HEAD, "success", at(1))
        without = lambda field, run=good: {key: value for key, value in run.items() if key != field}  # noqa: E731
        cases = {
            "not a list": ({"runs": []}, "list of runs"),
            "a run that is not an object": (["x"], "list of runs"),
            "no status": ([without("status")], "status"),
            "no conclusion": ([without("conclusion")], "conclusion"),
            "no commit": ([without("headSha")], "headSha"),
            "no id": ([without("databaseId")], "databaseId"),
            "a boolean id": ([dict(good, databaseId=True)], "databaseId"),
            "no link": ([without("url")], "url"),
            "no time": ([without("createdAt")], "createdAt"),
            "a time that is not one": ([dict(good, createdAt="yesterday")], "not a time"),
            "a time with no zone": ([dict(good, createdAt="2026-11-28T02:00:00")], "no time zone"),
        }
        for name, (runs, mention) in cases.items():
            with self.subTest(case=name):
                answer = decide(runs, {10: FULL})
                self.assertRuns(answer, mention)
                self.assertIn("could not be read", answer["reason"])

    def test_an_unreadable_job_list_or_head_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        runs = [entry(10, HEAD, "success", at(1))]
        self.assertRuns(decide(runs, {}), "run 10")
        self.assertRuns(decide(runs, {10: FULL}, head=""), "head commit")

    def test_a_pass_dated_after_now_runs_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        self.assertRuns(decide([entry(10, HEAD, "success", at(-1))], {10: FULL}), "dated after now")


class TheAgeThatCountsIsTheFullPassesOwn(unittest.TestCase):
    def test_a_chain_of_carried_nights_does_not_extend_the_seven_days(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C2: The age that counts is the original full pass's, so carried nights never extend the seven days
        runs = [entry(10, HEAD, "success", at(8)),
                entry(11, HEAD, "success", at(6)), entry(12, HEAD, "success", at(4)),
                entry(13, HEAD, "success", at(2)), entry(14, HEAD, "success", at(1))]
        table = {10: FULL, 11: CARRIED, 12: CARRIED, 13: CARRIED, 14: CARRIED}
        answer = decide(runs, table)
        self.assertEqual(answer["action"], "run")
        self.assertIn("https://example.test/runs/10", answer["reason"])
        self.assertNotIn("carried_run", answer)

    def test_a_chain_of_carried_nights_inside_the_seven_days_names_the_full_pass(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C2: The age that counts is the original full pass's, so carried nights never extend the seven days
        runs = [entry(10, HEAD, "success", at(6)), entry(11, HEAD, "success", at(4)),
                entry(12, HEAD, "success", at(1))]
        answer = decide(runs, {10: FULL, 11: CARRIED, 12: CARRIED})
        self.assertEqual((answer["action"], answer["carried_run"], answer["carried_at"]), ("skip", "10", at(6)))

    def test_a_full_pass_recorded_before_the_carry_job_existed_counts(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C2: The age that counts is the original full pass's, so carried nights never extend the seven days
        legacy = [{"name": nightly_carry.GATES_JOB, "conclusion": "success"}]
        self.assertEqual(nightly_carry.kind_of(legacy), "full")
        self.assertEqual(decide([entry(10, HEAD, "success", at(1))], {10: legacy})["action"], "skip")

    def test_the_kind_of_a_run_is_read_from_its_jobs_alone(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C2: The age that counts is the original full pass's, so carried nights never extend the seven days
        self.assertEqual(nightly_carry.kind_of(FULL), "full")
        self.assertEqual(nightly_carry.kind_of(CARRIED), "carried")
        self.assertEqual(nightly_carry.kind_of(FAILED_GATES), "other")
        self.assertEqual(nightly_carry.kind_of([]), "other")
        self.assertEqual(nightly_carry.kind_of([{"conclusion": "success"}, {"name": 3}]), "other")


class TheCommandAnswersInTheFormTheWorkflowAppends(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.directory = self._directory.name

    def gh(self, runs=None, jobs: dict | None = None, list_status: int = 0, delay: int = 0) -> str:
        self.stand_ins = getattr(self, "stand_ins", 0) + 1
        path = os.path.join(self.directory, f"gh{self.stand_ins}")
        cases = "".join(
            f"  {run_id}) printf '%s' {shlex.quote(json.dumps({'jobs': body}))};;\n"
            for run_id, body in (jobs or {}).items())
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                'if [ "$2" = view ]; then\n'
                f'case "$3" in\n{cases}  *) printf "not json"; exit 1;;\nesac\nexit 0\nfi\n'
                + (f"exec sleep {delay}\n" if delay else "")
                + f"printf '%s' {shlex.quote(json.dumps(runs if runs is not None else []))}\n"
                f"exit {list_status}\n")
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def run_tool(self, gh: str, event: str = "schedule", *extra: str) -> tuple[int, dict]:
        done = subprocess.run(
            [sys.executable, TOOL, "--workflow", "Nightly verification", "--branch", "main", "--head", HEAD,
             "--event", event, "--run-id", "99", "--now", NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "--gh", gh, *extra],
            capture_output=True, text=True, check=False)
        pairs = [line.split("=", 1) for line in done.stdout.splitlines()]
        return done.returncode, {name: value for name, value in pairs}

    def test_a_skip_prints_the_carried_run_one_name_value_line_each(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        code, answer = self.run_tool(self.gh([entry(10, HEAD, "success", at(1))], {10: FULL}))
        self.assertEqual(code, 0)
        self.assertEqual(answer["action"], "skip")
        self.assertEqual((answer["carried_run"], answer["carried_commit"]), ("10", HEAD))

    def test_the_tool_is_asked_for_main_and_the_named_workflow_only(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        log = os.path.join(self.directory, "argv.log")
        path = self.gh([])
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body.replace("#!/bin/sh\n", f'#!/bin/sh\necho "$@" >> {shlex.quote(log)}\n', 1))
        self.run_tool(path)
        with open(log, encoding="utf-8") as handle:
            asked = handle.read()
        self.assertIn("--workflow Nightly verification", asked)
        self.assertIn("--branch main", asked)

    def test_a_failing_missing_slow_or_malformed_tool_runs_in_full_and_exits_zero(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        cases = {
            "failing": (self.gh(list_status=4), (), "failed with exit status 4"),
            "missing": (os.path.join(self.directory, "no-such-gh"), (), "not installed"),
            "slow": (self.gh(delay=30), ("--timeout", "0.5"), "did not answer within 0.5"),
            "bad wait": (self.gh(), ("--timeout", "nan"), "finite number"),
            "not a list": (self.gh({"runs": 1}), (), "list of runs"),
        }
        for name, (gh, extra, mention) in cases.items():
            with self.subTest(case=name):
                code, answer = self.run_tool(gh, "schedule", *extra)
                self.assertEqual(code, 0)
                self.assertEqual(answer["action"], "run")
                self.assertIn(mention, answer["reason"])

    def test_unreadable_jobs_and_an_unreadable_clock_run_in_full(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C2: The age that counts is the original full pass's, so carried nights never extend the seven days
        code, answer = self.run_tool(self.gh([entry(10, HEAD, "success", at(1))], {}))
        self.assertEqual((code, answer["action"]), (0, "run"))
        code, answer = self.run_tool(self.gh([entry(10, HEAD, "success", at(1))], {10: FULL}), "schedule", "--now", "later")
        self.assertEqual((code, answer["action"]), (0, "run"))
        self.assertIn("the time now", answer["reason"])

    def test_a_manual_start_runs_in_full_without_reading_the_history(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C1: A scheduled run is carried only when main's head is the commit the last full pass verified and that pass is at most seven days old, and every other run runs in full
        code, answer = self.run_tool(self.gh([entry(10, HEAD, "success", at(1))], {10: FULL}), "workflow_dispatch")
        self.assertEqual((code, answer["action"]), (0, "run"))
        self.assertIn("by hand", answer["reason"])


class TheNamesTheDecisionRecognisesAreTheOnesTheWorkflowDeclares(unittest.TestCase):
    def jobs(self) -> dict[str, str]:
        """Each job id of the nightly workflow with the name it declares."""
        with open(os.path.join(workflow_declarations.WORKFLOWS, "nightly-verify.yml"), encoding="utf-8") as handle:
            declared = handle.read()
        found: dict[str, str] = {}
        current = None
        for indent, key, value in workflow_declarations.entries(declared):
            if indent == 2 and value == "":
                current = key
            elif indent == 4 and key == "name" and current is not None:
                found[current] = value
        return found

    def test_the_gates_and_carry_job_names_equal_the_workflow_declaration(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C3: The daily status reader reads a carried night as green with the carried pass's commit and says it was carried
        names = self.jobs()
        self.assertEqual(names.get("gates"), nightly_carry.GATES_JOB)
        self.assertEqual(names.get("carry"), nightly_carry.CARRY_JOB)


class TheWorkflowCarriesOnTheDecisionAndOnlyOnIt(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(workflow_declarations.WORKFLOWS, "nightly-verify.yml"), encoding="utf-8") as handle:
            self.declared = handle.read()

    def scripts_of(self, job: str) -> str:
        """One job's lines of the nightly, from its key to the next job's."""
        start = self.declared.index(f"\n  {job}:\n")
        following = [self.declared.find(f"\n  {other}:\n", start + 1)
                     for other in workflow_declarations.keys(self.declared, "jobs")]
        end = min([at for at in following if at > start], default=len(self.declared))
        return self.declared[start:end]

    def test_the_decision_is_asked_what_the_run_is_and_its_answer_reaches_the_step_outputs(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C4: The nightly workflow skips every heavy job on a carried night and still runs them when its decision job fails
        job = self.scripts_of("decide")
        (script,) = [" ".join(lines) for lines in workflow_declarations.scripts(job)]
        self.assertIn("firmware/tools/nightly_carry.py", script)
        for option, variable in (("--head", "HEAD_COMMIT"), ("--event", "EVENT"), ("--run-id", "RUN_ID"),
                                 ("--workflow", "WORKFLOW")):
            self.assertIn(f'{option} "${{{variable}}}"', script)
        self.assertIn('--branch main', script)
        self.assertIn('tee -a "${GITHUB_OUTPUT}"', script)
        # The values a run supplies reach the script through the environment,
        # never spliced into its text.
        self.assertNotIn("${{", script)
        for variable, source in (("EVENT", "github.event_name"), ("HEAD_COMMIT", "github.sha"),
                                 ("RUN_ID", "github.run_id"), ("WORKFLOW", "github.workflow")):
            self.assertIn(f"{variable}: ${{{{ {source} }}}}", job)
        for name in ("action", "reason", "carried_run", "carried_commit", "carried_url", "carried_at"):
            self.assertIn(f"{name}: ${{{{ steps.decision.outputs.{name} }}}}", job)

    def test_the_carry_job_writes_a_line_naming_the_pass_it_carries(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C4: The nightly workflow skips every heavy job on a carried night and still runs them when its decision job fails
        job = self.scripts_of("carry")
        (script,) = [" ".join(lines) for lines in workflow_declarations.scripts(job)]
        for variable in ("CARRIED_URL", "CARRIED_COMMIT", "CARRIED_AT", "REASON"):
            self.assertIn(f"${{{variable}}}", script)
            self.assertIn(f"{variable}: ${{{{ needs.decide.outputs.{variable.lower()} }}}}", job)
        self.assertIn("GITHUB_STEP_SUMMARY", script)
        self.assertNotIn("${{", script)

    def test_the_nightly_still_runs_on_a_schedule_and_by_hand(self):
        # SOL-NIGHTLY-VERIFY-CARRIES-AN-UNCHANGED-MAINS-EARLIER-PASS.C4: The nightly workflow skips every heavy job on a carried night and still runs them when its decision job fails
        self.assertEqual(["schedule", "workflow_dispatch"], workflow_declarations.keys(self.declared, "on"))
        self.assertIn('cron: "17 2 * * *"', self.declared)


if __name__ == "__main__":
    unittest.main()
