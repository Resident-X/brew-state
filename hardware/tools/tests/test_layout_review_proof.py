#!/usr/bin/env python3
"""The layout review proof command: one command that seeds, writes the review folder, runs the fanned-out form on the review kit's
command at two replicas and at three, and judges it against the recorded single-reviewer runs.

The kit's command runs over a stand-in for the agent command line, so no model and no KiCad is used, and the real agent command
line is never run. The seeded copy, its views and its seed list are synthetic stand-ins for what the seeding command writes,
placed where the proof command expects them; the baselines are synthetic runs of the same synthetic seed list.
"""

from __future__ import annotations

import dataclasses
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import layout_fixtures as fx  # noqa: E402
import layout_review_proof as lrp  # noqa: E402
import review_proof_harness as harness  # noqa: E402
import review_caller_layout  # noqa: E402
import review_seed  # noqa: E402
import test_review_caller_layout as layout_tests  # noqa: E402
from review_kit import caller as kit_caller  # noqa: E402
from review_kit import costmodel as kit_costmodel  # noqa: E402
from review_kit import executor as ex  # noqa: E402
from review_kit import proof, store  # noqa: E402
from review_kit import session as sess  # noqa: E402

kit_small = review_caller_layout.SMALL_MODEL
REPO = os.path.dirname(os.path.dirname(TOOLS))
SEEDS = [{"id": "S1", "item": "FLOOR-1"}, {"id": "S2", "item": "CLOCK-1"}, {"id": "S3", "item": "GROUND-1"}]
ALL_FAIL = {"FLOOR-1": "fail", "CLOCK-1": "fail", "GROUND-1": "fail"}
TREE = "d" * 40
PROMPT = "p" * 64
#: Added to the stand-in agent: the fork numbered by the scenario's fail_fork, counted over the test, reports tools the session was
#: not started with, so that one session fails and the sessions before it do not.
FAIL_FORK = """report = {}
if scenario.get("fail_fork") is not None:
    counter = os.environ["STUB_LOG"] + ".forks"
    forks = (int(open(counter).read()) if os.path.exists(counter) else 0) + 1
    open(counter, "w").write(str(forks))
    if forks == scenario["fail_fork"]:
        report["tools"] = ["Read", "Bash", "Edit", "StructuredOutput"]
"""
#: A reviewer's figures in the stand-in agent, and the same read from the scenario's cost and api_ms by model where it gives them,
#: so a recorded single run can be as dear and slow beside the small tier's as it is live.
STUB_FIGURES = 'structured={"tables": tables}, cost=0.03, api_ms=300'
PRICED_FIGURES = ('structured={"tables": tables}, cost=scenario.get("cost", {}).get(model, 0.03), '
                  'api_ms=scenario.get("api_ms", {}).get(model, 300)')
#: The mid-tier single reviewer priced as it is live beside the small tier.
PRICED = {"cost": {lrp.BASELINE_MODEL: 1.0}, "api_ms": {lrp.BASELINE_MODEL: 200000}}
#: The seeds hash of the twenty-one-seed group of the recorded layout baselines.
LAYOUT_21_SEEDS = "59e51fa8ca177df3b3f933505df203ee665a4bd4e4d700b7108c0e9d12556d06"
REPORT_LINES = [f"DESIGN | {review_seed.DESIGN}/x.kicad_pro | PASS", f"FIGURE | {review_seed.DESIGN}/x.kicad_pro | WORK-2 | 1.3",
                "RESULT | PASS"]


def single(run_id, found, wall=1000.0, cost=5.0):
    return proof.RunOutcome(run_id, proof.SINGLE, "tool", "seeded", tuple(found), (), {}, {s: ("single",) for s in found},
                            {s["id"]: ("single",) for s in SEEDS}, (proof.SessionRecord("single", wall, cost, 1, 1, 1),), wall, cost,
                            ("first_call_read",))


def baselines_file(path, runs=None, seeds=SEEDS, design=TREE, model=lrp.BASELINE_MODEL, pad=True):
    """A baselines file of synthetic single runs: one found two of the three seeds, the others all three. A group is padded to the
    runs a recording makes with copies of its last run, which leave the fewest found, the seeds every run found and the means as
    they were; with `pad` false the runs given are written as they are."""
    runs = list(runs) if runs is not None else [single("one", ["S1", "S2"]), single("two", ["S1", "S2", "S3"])]
    if pad and runs:
        last = runs[-1]
        runs += [dataclasses.replace(last, id=f"{last.id}-{number}") for number in range(len(runs) + 1, lrp.RECORDED_RUNS + 1)]
    key = proof.BaselineKey(proof.seed_list_hash(SEEDS), design, model, proof.SINGLE, PROMPT)
    if seeds is not SEEDS:
        key = proof.BaselineKey(proof.seed_list_hash(seeds), design, model, proof.SINGLE, PROMPT)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"version": proof.BASELINES_VERSION, "source": "synthetic", "seeds": seeds,
                   "baselines": [{"key": key.as_dict(), "runs": [run.as_dict() for run in runs]}]}, handle)
    return path


class Proofed(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="layout-proof-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.work = os.path.join(self.root, "work")
        self.source = fx.make_repo(os.path.join(self.root, "source"), design=review_seed.DESIGN)
        self.baselines = baselines_file(os.path.join(self.root, "baselines.json"))
        self.log = os.path.join(self.root, "agent.log")
        self.scenario_path = os.path.join(self.root, "scenario.json")
        self.program = os.path.join(self.root, "agent")
        fx.write(self.program, layout_tests.STUB.replace("    found = 0\n", '    found = len(tables["Findings"])\n')
                 .replace("report = {}\n", FAIL_FORK, 1).replace(STUB_FIGURES, PRICED_FIGURES, 1).replace("PYTHON", sys.executable, 1)
                 .replace("TOOLS", repr(TOOLS)))
        os.chmod(self.program, os.stat(self.program).st_mode | stat.S_IXUSR)
        for patch in (mock.patch.dict(os.environ, {ex.AGENT_ENV: self.program, "STUB_SCENARIO": self.scenario_path,
                                                   "STUB_LOG": self.log}),
                      mock.patch.object(kit_caller, "load", layout_tests.load_with_synthetic_couplings)):
            patch.start()
            self.addCleanup(patch.stop)
        self.scenario(verdicts=ALL_FAIL)

    def scenario(self, **values):
        fx.write(self.scenario_path, json.dumps(values))

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def seed(self, work, kicad, resvg):
        """What the seeding command leaves, synthetic: the kept work tree with a committed board, the folder it rendered into and
        the seed list."""
        inputs = fx.make_views(os.path.join(work, "inputs"))
        review = os.path.join(work, lrp.SEEDED)
        shutil.copytree(inputs["views"], os.path.join(review, review_seed.VIEWS))
        shutil.copytree(inputs["placement"], os.path.join(review, review_seed.PLACEMENT))
        fx.write(os.path.join(review, review_seed.REPORT), "\n".join(REPORT_LINES) + "\n")
        fx.write(os.path.join(work, lrp.SEEDS), json.dumps({"design": review_seed.DESIGN, "seeds": SEEDS}))
        return {"repository": self.source, "commit": fx.git(self.source, "rev-parse", "HEAD")}

    def go(self, *extra, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        status = lrp.main(["--work", self.work, *extra], out=out, err=err, seed_runner=kwargs.pop("seed_runner", self.seed),
                          baselines=kwargs.pop("baselines", self.baselines), tree=kwargs.pop("tree", lambda: TREE),
                          documents_repo=self.source, **kwargs)
        return status, out.getvalue(), err.getvalue()

    def record(self):
        with open(os.path.join(self.work, lrp.RECORD), encoding="utf-8") as handle:
            return json.load(handle)


class TheCommand(Proofed):
    def test_one_command_seeds_runs_both_rounds_on_the_kits_command_and_writes_the_kits_record(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go()
        self.assertEqual(status, 0, text + err)
        calls = self.calls()
        self.assertEqual(len(calls), (1 + 2 * 2) + (2 + 3 * 2), "a shared context and two groups of two replicas, then a second shared context for the small model and two groups of three")
        self.assertEqual(len([call for call in calls if call["resume"] is None]), 3,
                         "a shared context for the design loop, two for the pre-order round, and no single reviewer")
        models = [call["args"][call["args"].index("--model") + 1] for call in calls]
        self.assertEqual(sorted(set(models)), sorted({lrp.BASELINE_MODEL, kit_small}))
        self.assertEqual(models.count(lrp.BASELINE_MODEL), 1 + 2 * 2, "the pre-order round's mid-tier root and its first two replicas of each group")
        self.assertEqual(models.count(kit_small), (1 + 2 * 2) + (1 + 2), "the design loop's root and four forks, and the pre-order round's small-tier root and third replicas")
        record = self.record()
        self.assertEqual(record["verdict"]["status"], "pass")
        self.assertEqual(record["cost_multiple"], 1.25)
        self.assertEqual(record["layout"]["models"], {"design-loop": kit_small, "pre-order": lrp.BASELINE_MODEL})
        self.assertEqual(record["layout"]["baseline_model"], lrp.BASELINE_MODEL)
        self.assertEqual(record["layout"]["seeded_commit"], fx.git(self.source, "rev-parse", "HEAD"))
        self.assertEqual(record["seed_list_sha256"], proof.seed_list_hash(SEEDS))
        self.assertEqual([key["form"] for key in record["keys"]], [proof.SINGLE])
        self.assertEqual(len(record["single_runs"]), lrp.RECORDED_RUNS)
        self.assertEqual(record["fanned_runs"][0]["seeds_found"], ["S1", "S2", "S3"])
        for seed, who in record["seed_replicas"].items():
            self.assertEqual(len(next(iter(who.values()))), 2, f"{seed} is raised by both replicas")
        self.assertEqual({seed: len(who) for seed, who in record["pre_order"]["seed_replicas"].items()}, {"S1": 3, "S2": 3, "S3": 3})
        self.assertIn("PROOF | design loop on claude-haiku-5-5, pre-order on claude-sonnet-5-5 (third replica on the small tier) | baselines on claude-sonnet-5-5", text)
        self.assertIn("cost multiple 1.25", text)
        self.assertIn("CRITERION | PROOF pass", text)
        self.assertIn("PRE-ORDER | three replicas | seeds 3 of 3", text)
        self.assertTrue(text.splitlines()[-1].startswith("RESULT | WRITTEN"))
        with open(os.path.join(self.work, lrp.TEXT), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), [line for line in text.splitlines() if not line.startswith("RESULT")])
        as_json = io.StringIO()
        shutil.rmtree(self.work)
        os.remove(self.log)
        self.assertEqual(lrp.main(["--work", self.work, "--json", "--only", "design-loop"], out=as_json, err=io.StringIO(),
                                  seed_runner=self.seed, baselines=self.baselines, tree=lambda: TREE, documents_repo=self.source), 0)
        document = json.loads(as_json.getvalue())
        self.assertEqual((document["result"], document["record"]["verdict"]["status"]), ("WRITTEN", "pass"))

    def test_the_layout_facts_and_the_round_file_are_in_the_folder_the_runs_read_and_the_seeding_keeps_its_work_tree(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.go("--dry")
        folder = os.path.join(self.work, lrp.FOLDER)
        content = fx.round_file(folder)
        self.assertEqual((content["number"], content["kind"]), (1, "full"))
        self.assertEqual(content["commit"], fx.git(self.source, "rev-parse", "HEAD"))
        self.assertEqual(content["check"], REPORT_LINES[:2])
        self.assertEqual(content["views"], lrp.VIEW_COMMANDS)
        self.assertTrue(os.path.isfile(os.path.join(folder, "layout-facts.txt")))
        self.assertTrue(os.path.isfile(os.path.join(folder, review_seed.DESIGN, "board.kicad_pcb")))
        self.assertFalse(os.path.exists(os.path.join(folder, review_seed.DESIGN, "layout-review.md")))
        self.assertFalse(os.path.exists(os.path.join(folder, "seeds.json")))
        done = mock.Mock(returncode=0, stdout="SEEDS | 21 seeds | f\nKEPT | /kept/repository | abc123\nRESULT | WRITTEN | out\n", stderr="")
        with mock.patch.object(lrp.subprocess, "run", return_value=done) as run:
            kept = lrp.run_seed(self.work, "kicad", "resvg")
        self.assertEqual(kept, {"repository": "/kept/repository", "commit": "abc123"})
        argv = run.call_args[0][0]
        self.assertEqual(argv[argv.index("--keep-work-tree") + 1], os.path.join(self.work, lrp.KEPT_TREE))
        self.assertEqual(argv[argv.index("--seeds") + 1], os.path.join(self.work, lrp.SEEDS))
        for returncode, error in ((1, lrp.Refused), (2, lrp.board_check.CannotRun)):
            with mock.patch.object(lrp.subprocess, "run", return_value=mock.Mock(returncode=returncode, stdout="REFUSED | x", stderr="no kicad")):
                with self.assertRaises(error):
                    lrp.run_seed(self.work, "kicad", "resvg")
        with mock.patch.object(lrp.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="RESULT | WRITTEN", stderr="")):
            with self.assertRaises(lrp.Refused):
                lrp.run_seed(self.work, "kicad", "resvg")

    def test_a_folder_the_folder_command_refuses_stops_the_command_before_any_session(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        def bare(work, kicad, resvg):
            seeded = self.seed(work, kicad, resvg)
            os.remove(os.path.join(work, lrp.SEEDED, review_seed.REPORT))
            return seeded
        with self.assertRaises((lrp.Refused, OSError)):
            lrp.write_folder(self.work, bare(self.work, "k", "r"))
        self.assertEqual(self.calls(), [])

    def test_the_dry_mode_prints_each_plan_and_its_predicted_cost_and_time_and_starts_no_session(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go("--dry")
        self.assertEqual(status, 0, text + err)
        self.assertEqual(self.calls(), [], "the model is not called")
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.RECORD)))
        for name in ("design-loop", "pre-order"):
            self.assertFalse(os.path.exists(os.path.join(self.work, lrp.OUT_DIR, name)), "no run folder is made")
            self.assertRegex(text, rf"PLAN \| {name} \| \d replicas \| 2 groups \| \d forks")
            self.assertRegex(text, rf"PREDICTED \| {name} \| \$[0-9.]+ \| [0-9.]+ s \|")
        self.assertIn("PLAN | design-loop | 2 replicas | 2 groups | 4 forks", text)
        self.assertIn("PLAN | pre-order | 3 replicas | 2 groups | 6 forks", text)
        # SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C3: Over a synthetic declaration, the plan record and the report, in text and in JSON with the same content, give the shared documents' tokens, then for each group the root its sessions continue, and for each root the groups it serves, the number of images and the tokens its sessions hold in all, the budget it is held to and the margin; the predicted cost counts each root as written once; and a plan-only invocation writes the plan and the report, exits 0 and starts no session, or exits 1 with the refusal when a group is over the budget. Out of scope for this criterion: the prices.
        for name in ("design-loop", "pre-order"):
            self.assertRegex(text, rf"ROOT \| {name} \| root \| groups G1, G2 \| \d+ images \| \d+ tokens \| budget \d+")
            self.assertEqual(len(re.findall(rf"GROUP \| {name} \| G\d \| .* \| root root$", text, re.M)), 2)
        self.assertIn("COST MULTIPLE | 1.25 | design loop bounds: cost at most $6.25 (1.25 times the single mean $5.00), wall time at most 500 s "
                      "(half the single mean 1000 s)", text)
        self.assertRegex(text, r"BOUND \| design-loop \| 4 at once \| the layout caller's bound, the largest number of reviewers at once the live runs ran")
        self.assertRegex(text, r"BOUND \| pre-order \| 6 at once \| ")
        self.assertIn("figures recorded, not bounded", text)
        self.assertRegex(text, r"PREDICTED \| design-loop .*cost within its bound, time within its bound")
        self.assertTrue(text.splitlines()[-1].startswith("RESULT | PLANNED"))
        shutil.rmtree(self.work)
        status, text, err = self.go("--dry", "--json", "--only", "pre-order")
        self.assertEqual(status, 0, text + err)
        document = json.loads(text)
        self.assertEqual(list(document["plans"]), ["pre-order"])
        self.assertEqual(document["result"], "PLANNED")

    def test_no_folder_from_the_review_folders_parent_up_to_the_work_folder_holds_anything_but_the_review_folder(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go()
        self.assertEqual(status, 0, text + err)
        folder = os.path.join(self.work, lrp.FOLDER)
        self.assertEqual(os.path.dirname(os.path.dirname(folder)), self.work)
        seen = []
        above = os.path.dirname(folder)
        while above != self.work:
            self.assertEqual(os.listdir(above), [os.path.basename(folder) if not seen else os.path.basename(seen[-1])],
                             f"{above} lists only the folder below it")
            seen.append(above)
            above = os.path.dirname(above)
        self.assertEqual(seen, [os.path.join(self.work, lrp.REVIEW_TREE)])
        everything = [name for _, _, names in os.walk(os.path.join(self.work, lrp.REVIEW_TREE)) for name in names]
        for name in ("seeds.json", "proof-record.json", "record.json"):
            self.assertNotIn(name, everything)
        self.assertTrue(os.path.isfile(os.path.join(self.work, lrp.SEEDS)))
        self.assertTrue(os.path.isdir(os.path.join(self.work, lrp.SEEDED)))
        for name in ("design-loop", "pre-order"):
            self.assertTrue(store.holds_record(os.path.join(self.work, lrp.OUT_DIR, name)), name)
            self.assertFalse(os.path.exists(os.path.join(self.work, name)), "no output folder directly in the work folder")
        for call in self.calls():
            self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(folder), "every session starts in the review folder")

    def dry_with_mean_cost(self, divisor):
        """The dry output over baselines whose mean cost makes the design loop's cost bound the predicted cost times `divisor`."""
        status, text, err = self.go("--dry", "--json", "--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        predicted = json.loads(text)["plans"]["design-loop"]["predicted"]["cost_usd"]
        shutil.rmtree(self.work)
        mean = predicted * divisor / lrp.COST_MULTIPLE
        runs = [single("one", ["S1", "S2"], cost=mean), single("two", ["S1", "S2", "S3"], cost=mean)]
        status, text, err = self.go("--dry", "--only", "design-loop", baselines=baselines_file(os.path.join(self.root, f"d{divisor}.json"), runs))
        self.assertEqual(status, 0, text + err)
        shutil.rmtree(self.work)
        return text

    def near_bound_baselines(self, name, factor):
        """A baselines file whose mean cost makes the design loop's cost bound the design loop's measured cost times `factor`, the
        measured cost taken from a run over clearly looser baselines; the work folder is cleared again."""
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        measured = self.record()["fanned_runs"][0]["cost_usd"]
        shutil.rmtree(self.work)
        os.remove(self.log)
        mean = measured * factor / lrp.COST_MULTIPLE
        runs = [single("one", ["S1", "S2"], cost=mean), single("two", ["S1", "S2", "S3"], cost=mean)]
        return baselines_file(os.path.join(self.root, name), runs)

    def test_a_design_loop_run_within_a_tenth_of_a_bound_is_run_a_second_time_in_its_own_folder_and_both_are_judged(self):
        # SOL-HW-REVIEW-PROOFS-RUN-A-SECOND-FANNED-OUT-RUN.C1: When the first fanned-out run of a proof command is within ten per cent of a bound of the kit's pooled criterion, the command runs the fanned-out form a second time in its own output folder and judges both runs together, and never runs a third.
        baselines = self.near_bound_baselines("near.json", 1.05)
        status, text, err = self.go("--only", "design-loop", baselines=baselines)
        record = self.record()
        self.assertEqual(len(record["fanned_runs"]), 2, "the second run is in the record, and there is no third")
        self.assertEqual(len(record["layout"]["design_loop_runs"]), 2)
        self.assertEqual([run["id"] for run in record["fanned_runs"]], ["layout-fanned-2", "layout-fanned-2-run-2"])
        for folder in ("design-loop", "design-loop-2"):
            self.assertTrue(store.holds_record(os.path.join(self.work, lrp.OUT_DIR, folder)), folder)
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.OUT_DIR, "design-loop-3")))
        self.assertEqual(status, 0 if record["verdict"]["accepted"] else 1, "the exit status is the pooled verdict's")
        self.assertNotEqual(record["verdict"]["status"], "second-run-required")
        self.assertIn("ROUND | design-loop-2 |", text)
        self.assertEqual(len([call for call in self.calls() if call["resume"] is None]), 2, "one shared context for each run")
        status, text, err = self.go("--only", "design-loop", "--json", baselines=baselines)
        self.assertEqual(status, 1, "a work folder that already holds the record is refused, not run over")

    def test_a_design_loop_run_clearly_inside_every_bound_is_the_only_run(self):
        # SOL-HW-REVIEW-PROOFS-RUN-A-SECOND-FANNED-OUT-RUN.C1: When the first fanned-out run of a proof command is within ten per cent of a bound of the kit's pooled criterion, the command runs the fanned-out form a second time in its own output folder and judges both runs together, and never runs a third.
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        record = self.record()
        self.assertEqual(len(record["fanned_runs"]), 1)
        self.assertEqual(len(record["layout"]["design_loop_runs"]), 1)
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.OUT_DIR, "design-loop-2")))

    def test_the_dry_output_shows_the_second_run_line_with_the_cost_and_time_up_to_twice(self):
        # SOL-HW-REVIEW-PROOFS-RUN-A-SECOND-FANNED-OUT-RUN.C1: When the first fanned-out run of a proof command is within ten per cent of a bound of the kit's pooled criterion, the command runs the fanned-out form a second time in its own output folder and judges both runs together, and never runs a third.
        status, text, err = self.go("--dry", "--json")
        self.assertEqual(status, 0, text + err)
        document = json.loads(text)
        predicted = document["plans"]["design-loop"]["predicted"]
        line = next(each for each in document["lines"] if each.startswith("SECOND RUN | design-loop |"))
        self.assertIn(f"${2 * predicted['cost_usd']:.2f}", line)
        self.assertIn(f"{2 * predicted['wall_s']:.0f} s", line)
        self.assertFalse([each for each in document["lines"] if each.startswith("SECOND RUN | pre-order")])

    def test_the_dry_output_warns_when_the_prediction_is_over_a_bound_or_within_a_tenth_of_it(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        text = self.dry_with_mean_cost(0.8)
        self.assertRegex(text, r"PREDICTED \| design-loop .*cost over its bound")
        self.assertRegex(text, r"WARNING \| design-loop \| predicted cost \$[0-9.]+ against its bound \$[0-9.]+, over it or within 10% of it; "
                               r"a live run is likely to fail that bound or to need a second run")
        text = self.dry_with_mean_cost(1.05)
        self.assertRegex(text, r"PREDICTED \| design-loop .*cost within its bound")
        self.assertIn("WARNING | design-loop | predicted cost", text, "within a tenth below the bound is warned too")
        self.assertIn("a live run is likely to fail that bound or to need a second run", text)
        text = self.dry_with_mean_cost(1.25)
        self.assertNotIn("WARNING", text, "a prediction clear of the bound by more than a tenth is not warned")

    def test_the_dry_output_names_the_small_tier_replica_and_prices_each_model_at_its_own_prices(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go("--dry", "--json")
        self.assertEqual(status, 0, text + err)
        document = json.loads(text)
        self.assertEqual(document["plans"]["design-loop"]["contexts"], [], "two replicas of one model need no second root")
        pre_order = document["plans"]["pre-order"]
        self.assertEqual([context["model"] for context in pre_order["contexts"]], [kit_small])
        self.assertEqual([(context["root"], context["groups"]) for context in pre_order["contexts"]], [("root", ["G1", "G2"])],
                         "the one root of the two groups has one root for the small model")
        shutil.rmtree(self.work)
        status, text, err = self.go("--dry")
        self.assertIn(f"MODEL | design-loop | all 4 forks on {kit_small}", text)
        lines = [line for line in text.splitlines() if line.startswith("MODEL | pre-order")]
        self.assertEqual(len(lines), 1, text)
        self.assertIn(f"4 forks on {lrp.BASELINE_MODEL}, 2 on {kit_small} from a shared context of its own", lines[0])
        self.assertNotIn("SMALL TIER", text)
        self.assertNotIn("upper bound", text)

    def test_the_dry_prediction_of_the_small_tier_design_loop_is_below_the_bound_of_the_cost_multiple(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        recorded = [single("one", ["S1", "S2"], cost=2.839), single("two", ["S1", "S2", "S3"], cost=2.839)]
        status, text, err = self.go("--dry", "--json", baselines=baselines_file(os.path.join(self.root, "recorded.json"), recorded))
        self.assertEqual(status, 0, text + err)
        plans = json.loads(text)["plans"]
        bound = lrp.COST_MULTIPLE * 2.839
        small = plans["design-loop"]["predicted"]["cost_usd"]
        self.assertLess(small, bound)
        shutil.rmtree(self.work)
        status, text, err = self.go("--dry", "--json", "--design-model", lrp.BASELINE_MODEL,
                                    baselines=baselines_file(os.path.join(self.root, "again.json"), recorded))
        self.assertEqual(status, 0, text + err)
        self.assertGreater(json.loads(text)["plans"]["design-loop"]["predicted"]["cost_usd"], small * 2,
                           "the same design loop on the mid-tier is priced at the mid-tier's much higher prices")

    def test_the_dry_output_warns_when_a_model_has_no_price_and_names_it(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        with mock.patch.dict(kit_costmodel.WINDOW_TOKENS_BY_MODEL, {"claude-unlisted-9": 1_000_000}):
            status, text, err = self.go("--dry", "--only", "design-loop", "--design-model", "claude-unlisted-9")
        self.assertEqual(status, 0, text + err)
        shutil.rmtree(self.work)
        warnings = [line for line in text.splitlines() if line.startswith("WARNING | design-loop | the model")]
        self.assertEqual(len(warnings), 1, text)
        self.assertIn("'claude-unlisted-9'", warnings[0])
        self.assertIn("priced at the default", warnings[0])
        status, text, err = self.go("--dry")
        self.assertEqual(status, 0, text + err)
        self.assertNotIn("no entry in the price table", text, "the models the table holds are not warned")

    def test_a_flag_runs_only_one_of_the_two_rounds_and_the_pre_order_figures_alone_are_recorded_not_judged(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        self.assertEqual(len(self.calls()), 5)
        record = self.record()
        self.assertNotIn("pre_order", record)
        self.assertEqual(list(record["layout"]["rounds"]), ["design-loop"])
        shutil.rmtree(self.work)
        os.remove(self.log)
        status, text, err = self.go("--only", "pre-order")
        self.assertEqual(status, 0, text + err)
        self.assertEqual(len(self.calls()), 8)
        record = self.record()
        self.assertIsNone(record["verdict"], "no criterion is applied to the pre-order round")
        self.assertEqual(record["pre_order"]["seeds_found_count"], 3)
        self.assertIn("CRITERION | not judged", text)

    def test_the_cost_multiple_is_one_and_a_quarter_so_a_run_inside_it_passes_and_one_over_it_fails(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.go("--only", "design-loop")
        spent = self.record()["fanned_runs"][0]["cost_usd"]
        self.assertGreater(spent, 0)
        shutil.rmtree(self.work)
        mean = spent / 1.1
        runs = [single("one", ["S1", "S2"], cost=mean), single("two", ["S1", "S2", "S3"], cost=mean)]
        status, text, err = self.go("--only", "design-loop", baselines=baselines_file(os.path.join(self.root, "dear.json"), runs))
        self.assertEqual(status, 0, text + err)
        record = self.record()
        self.assertAlmostEqual(record["verdict"]["bounds"]["cost_usd"], 1.25 * mean)
        self.assertGreater(record["fanned_runs"][0]["cost_usd"], mean, "over the single mean, inside the multiple")
        cost = next(clause for clause in record["verdict"]["clauses"] if clause["clause"] == proof.COST)
        self.assertTrue(cost["ok"])
        shutil.rmtree(self.work)
        runs = [single("one", ["S1", "S2"], cost=spent / 1.4), single("two", ["S1", "S2", "S3"], cost=spent / 1.4)]
        status, text, err = self.go("--only", "design-loop", baselines=baselines_file(os.path.join(self.root, "dearer.json"), runs))
        self.assertEqual(status, 1, "a run over 1.25 times the single mean fails")
        self.assertIn("FAIL cost", text)
        self.assertTrue(text.splitlines()[-1].startswith("RESULT | FAILED"))

    def test_a_run_that_misses_a_seed_every_single_run_found_fails_the_criterion_and_the_record_is_still_written(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.scenario(verdicts={"FLOOR-1": "fail"})
        status, text, _ = self.go("--only", "design-loop")
        self.assertEqual(status, 1)
        record = self.record()
        self.assertEqual(record["verdict"]["status"], "fail")
        self.assertEqual(set(record["verdict"]["failed_clauses"]), {proof.SEEDS_FLOOR, proof.SEED_EVERY_SINGLE_FOUND})
        self.assertIn("FAIL seeds-floor", text)
        self.assertIn("FAIL seed-every-single-found", text)
        self.assertIn("RESULT | FAILED", text)

    def test_the_findings_that_match_no_seed_and_the_replicas_that_raised_each_seed_are_recorded(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        stray = {"Finding": 90, "Item": layout_tests.PLAN_ENTRY,"Raised by": "free pass", "Severity": "quality",
                 "What and where": "layer-F.Cu at (2, 2): a stray mark", "Rule": "no", "Added as": "", "Planning shortfall": "—",
                 "Closed by": ""}
        self.scenario(verdicts=ALL_FAIL, findings={"plan-and-free-pass": [stray]})
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        run = self.record()["fanned_runs"][0]
        self.assertEqual(len(run["unmatched"]), 2, "the stray finding once for each replica")
        self.assertTrue(all("a stray mark" in each for each in run["unmatched"]))
        self.assertIn("UNSEEDED | ", text)
        self.assertEqual(sorted(self.record()["layout"]["rounds"]["design-loop"]["merged_round_seeds_found"]), ["S1", "S2", "S3"])

    def test_a_seed_only_one_replica_raised_names_that_replica_and_still_counts_as_found(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.go("--only", "design-loop")
        output = os.path.join(self.work, lrp.OUT_DIR, "design-loop")
        record = store.read_record(output)
        lane = next(lane for lane in record["lanes"] if lane["replica"] == 2 and "area-GROUND" in lane["units"])
        attempt = lane["record"]["attempts"][lane["record"]["standing"]]
        attempt["tables"]["Findings"] = [row for row in attempt["tables"]["Findings"] if row["Item"] != "GROUND-1"]
        store.write_record(output, record)
        folder = os.path.join(self.work, lrp.FOLDER)
        outcome, _ = lrp.outcome_of("again", folder, output, SEEDS, "seeded")
        self.assertEqual(outcome.raised_by["S3"], (f"{lane['group']}.r1",))
        self.assertEqual(len(outcome.raised_by["S1"]), 2)
        self.assertEqual(outcome.seeds_found, ("S1", "S2", "S3"))
        self.assertEqual(outcome.judged_by["S3"], (f"{lane['group']}.r1", f"{lane['group']}.r2"))

    def test_a_run_that_cannot_be_judged_is_refused_naming_the_cause_and_writes_no_record(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.scenario(verdicts=ALL_FAIL, fork_tools=["Read"])
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 1, text + err)
        self.assertIn("REFUSED | design-loop:", text)
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.RECORD)))
        self.assertTrue(text.splitlines()[-1].startswith("RESULT | REFUSED"))

    def test_a_missing_agent_command_line_is_cannot_run_with_status_two(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        with mock.patch.dict(os.environ, {ex.AGENT_ENV: os.path.join(self.root, "no-such-agent")}):
            status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 2)
        self.assertIn("RESULT | CANNOT RUN", err)
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.RECORD)))

    def test_the_command_refuses_a_work_folder_that_is_not_new_a_bound_below_one_and_an_empty_model(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        os.makedirs(self.work)
        fx.write(os.path.join(self.work, "held.txt"), "held")
        status, text, _ = self.go()
        self.assertEqual(status, 1)
        self.assertIn("already holds files", text)
        os.remove(os.path.join(self.work, "held.txt"))
        status, text, _ = self.go("--bound", "0")
        self.assertEqual((status, "the bound 0 is below one" in text), (1, True))
        for flag in ("--design-model", "--pre-order-model"):
            status, text, _ = self.go(flag, " ")
            self.assertEqual((status, f"{flag} is empty" in text), (1, True))
        status, text, _ = self.go("--json", "--bound", "0")
        self.assertEqual(json.loads(text)["result"], "REFUSED")

        def refusing(work, kicad, resvg):
            raise lrp.Refused(["the seeding command did not write the seeded copy: nothing"])

        def missing(work, kicad, resvg):
            raise lrp.board_check.CannotRun("KiCad is not on the search path")
        status, text, _ = self.go(seed_runner=refusing)
        self.assertEqual(status, 1)
        self.assertIn("REFUSED | the seeding command did not write the seeded copy", text)
        status, _, err = self.go(seed_runner=missing)
        self.assertEqual(status, 2)
        self.assertIn("RESULT | CANNOT RUN | KiCad is not on the search path", err)
        inside = io.StringIO()
        self.assertEqual(lrp.main(["--work", os.path.join(REPO, "never-written")], out=inside, err=inside), 1)
        self.assertIn("is inside the repository", inside.getvalue())
        self.assertFalse(os.path.exists(os.path.join(REPO, "never-written")))
        self.assertEqual(self.calls(), [])


class TheBaselines(Proofed):
    def test_baselines_of_another_seed_list_design_or_model_are_refused_before_any_session(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        other = os.path.join(self.root, "other.json")
        cases = {"seed list": dict(seeds=SEEDS[:2]), "design": dict(design="e" * 40), "model": dict(model="claude-haiku-5-5")}
        for name, changed in cases.items():
            with self.subTest(name):
                baselines_file(other, **changed)
                with self.assertRaises(lrp.Refused) as caught:
                    lrp.baseline_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL)
                self.assertIn("holds no single-reviewer runs of this seed list, design and model", str(caught.exception))
                self.assertIn("they are not baselines for this run", str(caught.exception))
                self.assertIsNone(lrp.recorded_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL), "a list it could record is not refused")
        baselines_file(other, model=kit_small)
        with self.assertRaises(lrp.Refused) as caught:
            lrp.baseline_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL)
        self.assertIn(f"model is {kit_small} and this run's is {lrp.BASELINE_MODEL}", str(caught.exception))
        for name, content in (("unreadable", "{"), ("not a baselines file", json.dumps({"version": 0, "baselines": []}))):
            with self.subTest(name):
                shutil.rmtree(self.work, ignore_errors=True)
                fx.write(other, content)
                status, text, _ = self.go("--only", "design-loop", baselines=other)
                self.assertEqual(status, 1, text)
                self.assertIn("REFUSED | ", text)
                with open(other, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), content, "a file the kit cannot load is not added to")
        self.assertEqual(self.calls(), [], "no session was started")

    def test_the_baseline_key_holds_the_single_runs_model_so_a_small_tier_run_is_accepted_and_a_different_seed_list_is_not(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        record = self.record()
        self.assertEqual(record["layout"]["models"]["design-loop"], kit_small)
        self.assertEqual([key["model"] for key in record["keys"]], [lrp.BASELINE_MODEL], "the key holds the baselines' model")
        with self.assertRaises(lrp.Refused) as caught:
            lrp.baseline_runs(self.baselines, SEEDS[:2], TREE, lrp.BASELINE_MODEL)
        self.assertIn("holds no single-reviewer runs of this seed list", str(caught.exception))

    def test_the_five_recorded_runs_are_the_baselines_for_the_seed_list_and_design_the_proof_seeds(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9: After the change, the layout caller is a declaration with checks and a rendered record that runs on the review kit, the proof command runs the kit's proof harness and takes the five recorded single-reviewer runs as baselines, and a search of the repository's tools, tests, task runner and documents finds, outside the review kit's recorded-stream fixtures and the kit's tests that assert the retired parts are gone, no reference to the earlier driver's module, its setup rule, its restart on narration, its chunked document reading, its task entry or the tap shim; the earlier driver's and caller seam's tests and stub are gone, and the hardware notes' sections on them are replaced by the kit's. Out of scope: the schematic, production-files and critical-routing callers, which are changed by their own solutions.
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        loaded = proof.load_baselines(lrp.BASELINES)
        (key,) = [key for key in loaded.keys.values() if key.seeds == LAYOUT_21_SEEDS]
        runs = loaded.recorded(key)
        self.assertEqual(len(runs), 5)
        self.assertEqual((key.form, key.model, key.design), (proof.SINGLE, lrp.BASELINE_MODEL, lrp.design_key()))
        self.assertEqual(key.prompt, "ca90e542e3fc18fa114622aac0376f016c0dd74b386de98dedf9e9f7676f5c4e", "the prompt hash as recorded")
        self.assertEqual(round(proof.mean([run.cost_usd for run in runs]), 3), 2.839)
        self.assertEqual(round(proof.mean([run.wall_s for run in runs])), 862)
        self.assertEqual(sorted(run.found for run in runs), [19, 20, 21, 21, 21])
        seeds = review_seed.seed_list(review_seed.SEEDS)["seeds"]
        current = lrp.recorded_runs(lrp.BASELINES, seeds, lrp.design_key(), lrp.BASELINE_MODEL)
        self.assertIsNotNone(current, "the seeding script's current list resolves to a recorded key")
        self.assertEqual(lrp.baseline_runs(lrp.BASELINES, seeds, lrp.design_key(), lrp.BASELINE_MODEL), current)
        self.assertEqual(len(current[1]), lrp.RECORDED_RUNS)
        edited = [dict(seed, item="MFG-9") if seed["id"] == "S10" else seed for seed in seeds]
        with self.assertRaises(lrp.Refused):
            lrp.baseline_runs(lrp.BASELINES, edited, lrp.design_key(), lrp.BASELINE_MODEL)
        self.assertIsNone(lrp.recorded_runs(lrp.BASELINES, edited, lrp.design_key(), lrp.BASELINE_MODEL))


class TheRecording(Proofed):
    """The single runs the command records for a seed list that has none, over the stand-in agent command line."""

    def setUp(self):
        super().setUp()
        self.scenario(verdicts=ALL_FAIL, **PRICED)

    def other(self, **changed):
        """A baselines file whose one group is of another seed list, so the run's own list has no runs recorded."""
        return baselines_file(os.path.join(self.root, "other.json"), **(changed or {"seeds": SEEDS[:2]}))

    def single_calls(self):
        return [call for call in self.calls() if call["args"][call["args"].index("--model") + 1] == lrp.BASELINE_MODEL]

    def test_with_no_runs_recorded_for_the_list_five_single_runs_are_recorded_one_after_another_then_the_proof_runs(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        other = self.other()
        with open(other, encoding="utf-8") as handle:
            before = json.load(handle)
        status, text, err = self.go("--only", "design-loop", baselines=other)
        self.assertEqual(status, 0, text + err)
        calls = self.calls()
        models = [call["args"][call["args"].index("--model") + 1] for call in calls]
        self.assertEqual(models[:2 * lrp.RECORDED_RUNS], [lrp.BASELINE_MODEL] * 2 * lrp.RECORDED_RUNS,
                         "five single runs, each a shared context and one reviewer, on the mid-tier model, before any fanned-out session")
        rest = models[2 * lrp.RECORDED_RUNS:]
        self.assertTrue(rest and set(rest) == {kit_small} and len(rest) % (1 + 2 * 2) == 0,
                        "then the design loop's round or rounds, each a shared context and four forks on the small tier")
        self.assertEqual([call["resume"] is None for call in calls[:2 * lrp.RECORDED_RUNS]], [True, False] * lrp.RECORDED_RUNS,
                         "each run's reviewer follows its own shared context, so the runs are made one after another")
        for number in range(1, lrp.RECORDED_RUNS + 1):
            self.assertEqual(len(harness.saved(os.path.join(self.work, lrp.SINGLE_OUT, f"single-{number}", "streams"))), 2,
                             f"run {number}'s shared context and reviewer are kept in its own folder")
        with open(other, encoding="utf-8") as handle:
            after = json.load(handle)
        self.assertEqual({name: after[name] for name in ("version", "source", "seeds")},
                         {name: before[name] for name in ("version", "source", "seeds")}, "the head and its seed list are kept")
        self.assertEqual(after["baselines"][0], before["baselines"][0], "the group already in the file is kept")
        self.assertEqual(len(after["baselines"]), 2)
        added = after["baselines"][1]
        self.assertEqual(added["seeds"], [{"id": seed["id"], "item": seed["item"]} for seed in SEEDS])
        self.assertEqual(added["source"], lrp.BASELINE_SOURCE)
        self.assertEqual(added["key"]["seeds"], proof.seed_list_hash(SEEDS))
        self.assertEqual((added["key"]["design"], added["key"]["model"], added["key"]["form"]), (TREE, lrp.BASELINE_MODEL, proof.SINGLE))
        self.assertEqual([run["id"] for run in added["runs"]], [f"single-{number}" for number in range(1, 6)])
        key, runs = lrp.baseline_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL)
        self.assertEqual([run.id for run in runs], [f"single-{number}" for number in range(1, 6)], "the kit loads the runs recorded")
        self.assertEqual(self.record()["keys"][0]["id"], key.id)
        self.assertEqual(len(self.record()["single_runs"]), 5, "the proof is judged against the runs just recorded")
        lines = text.splitlines()
        self.assertEqual(lines[0], f"RECORDED SINGLE | 5 single runs recorded one after another in {other} under key {key.id}")
        self.assertEqual([line.split(" | ")[1] for line in lines[1:6]], [f"single-{number}" for number in range(1, 6)])
        self.assertRegex(lines[1], r"^RECORDED SINGLE \| single-1 \| \$\d+\.\d\d \| \d+ s$")
        self.assertTrue(lines[6].startswith("PROOF | "), "the recording is reported before the proof's own result")
        self.assertTrue(lines[-1].startswith("RESULT | WRITTEN"))
        shutil.rmtree(self.work)
        os.remove(self.log)
        again = baselines_file(os.path.join(self.root, "again.json"), seeds=SEEDS[:2])
        status, text, err = self.go("--only", "design-loop", "--json", baselines=again)
        self.assertEqual(status, 0, text + err)
        document = json.loads(text)
        recorded = document["recorded_singles"]
        key, runs = lrp.baseline_runs(again, SEEDS, TREE, lrp.BASELINE_MODEL)
        self.assertEqual((recorded["key"], recorded["count"]), (key.id, 5))
        self.assertEqual(recorded["runs"], [{"id": run.id, "cost_usd": run.cost_usd, "wall_s": run.wall_s} for run in runs])
        self.assertLess(list(document).index("recorded_singles"), list(document).index("record"))
        self.assertEqual(document["result"], "WRITTEN")
        self.assertEqual(document["lines"][0], f"RECORDED SINGLE | 5 single runs recorded one after another in {again} under key {key.id}")

    def test_an_absent_baselines_file_is_written_with_the_five_runs_as_its_first_group(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        absent = os.path.join(self.root, "new", "baselines.json")
        status, text, err = self.go("--only", "design-loop", baselines=absent)
        self.assertEqual(status, 0, text + err)
        with open(absent, encoding="utf-8") as handle:
            written = json.load(handle)
        self.assertEqual(written["seeds"], SEEDS)
        self.assertEqual(written["source"], lrp.BASELINE_SOURCE)
        self.assertEqual([len(group["runs"]) for group in written["baselines"]], [5])
        self.assertEqual(written["baselines"][0]["seeds"], SEEDS)

    def test_recording_a_group_leaves_the_twenty_one_seed_group_and_the_files_head_byte_for_byte(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        copy = os.path.join(self.root, "layout_single_runs.json")
        shutil.copyfile(lrp.BASELINES, copy)
        with open(copy, encoding="utf-8", newline="") as handle:
            before = handle.read()
        status, text, err = self.go("--only", "design-loop", baselines=copy)
        self.assertEqual(status, 0, text + err)
        with open(copy, encoding="utf-8", newline="") as handle:
            after = handle.read()
        kept = before[:before.rindex("\n ]\n}")]
        self.assertTrue(kept.rstrip().endswith("}"))
        self.assertTrue(after.startswith(kept + ",\n  {"), "the head and the twenty-one-seed group are the same text, the new group follows")
        loaded = proof.load_baselines(copy)
        (old,) = [key for key in loaded.keys.values() if key.seeds == LAYOUT_21_SEEDS]
        self.assertEqual(len(loaded.recorded(old)), 5)
        self.assertEqual(json.loads(after)["seeds"], json.loads(before)["seeds"], "the file's top-level list is the first group's")

    def test_a_recorded_list_starts_no_single_session_whatever_prompt_hash_it_records(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        with open(self.baselines, encoding="utf-8", newline="") as handle:
            before = handle.read()
        status, text, err = self.go("--only", "design-loop")
        self.assertEqual(status, 0, text + err)
        self.assertEqual(self.single_calls(), [], "no session on the mid-tier model: the single reviewer was not run")
        self.assertEqual(len(self.calls()), 1 + 2 * 2, "only the design loop's shared context and its four forks")
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.SINGLE_OUT)))
        self.assertNotIn("RECORDED SINGLE", text)
        prompt = harness.single_key(lrp.CALLER, lrp.TOOLS_DIR, os.path.join(self.work, lrp.FOLDER), os.path.join(self.root, "plan-only"),
                                    lrp.BASELINE_MODEL, SEEDS, TREE, dict(os.environ)).prompt
        self.assertNotEqual(prompt, PROMPT, "the recorded runs' prompt hash differs from the one this run would record")
        with open(self.baselines, encoding="utf-8", newline="") as handle:
            self.assertEqual(handle.read(), before)

    def test_a_run_that_fails_partway_writes_nothing_and_starts_no_fanned_out_run(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        for absent in (False, True):
            with self.subTest(absent=absent):
                shutil.rmtree(self.work, ignore_errors=True)
                for path in (self.log, self.log + ".forks"):
                    if os.path.exists(path):
                        os.remove(path)
                other = os.path.join(self.root, "absent.json") if absent else self.other()
                before = None
                if not absent:
                    with open(other, encoding="utf-8", newline="") as handle:
                        before = handle.read()
                self.scenario(verdicts=ALL_FAIL, fail_fork=3, **PRICED)
                status, text, err = self.go("--only", "design-loop", baselines=other)
                self.assertEqual(status, 1, text + err)
                self.assertIn("REFUSED | the single form's session failed (single-3 of 5)", text)
                self.assertIn("RESULT | REFUSED | the single runs were not recorded: nothing was written to", text)
                self.assertIn("no fanned-out run was started", text)
                self.assertNotIn("RECORDED SINGLE", text)
                self.assertEqual(len(self.calls()), 2 * 3, "the third run's reviewer failed and no session followed it")
                self.assertEqual(self.single_calls(), self.calls(), "no fanned-out session was started")
                self.assertFalse(os.path.exists(os.path.join(self.work, lrp.OUT_DIR, "design-loop")))
                self.assertFalse(os.path.exists(os.path.join(self.work, lrp.RECORD)))
                if absent:
                    self.assertFalse(os.path.exists(other), "no baselines file was written")
                else:
                    with open(other, encoding="utf-8", newline="") as handle:
                        self.assertEqual(handle.read(), before, "the baselines file is as it was")
        shutil.rmtree(self.work)
        os.remove(self.log + ".forks")
        other = self.other()
        status, text, err = self.go("--only", "design-loop", "--json", baselines=other)
        self.assertEqual(status, 1, text + err)
        document = json.loads(text)
        self.assertEqual(document["result"], "REFUSED")
        self.assertNotIn("recorded_singles", document)
        self.assertNotIn("record", document)
        self.assertEqual(len(document["refusals"]), 1)
        self.assertTrue(document["refusals"][0].startswith("the single form's session failed (single-3 of 5)"))
        self.assertIn("nothing was written", document["detail"])
        self.assertEqual(proof.load_baselines(other).recorded(proof.BaselineKey(proof.seed_list_hash(SEEDS), TREE, lrp.BASELINE_MODEL,
                                                                                proof.SINGLE, PROMPT)), [])

    def unchanged(self, path, before):
        if before is None:
            self.assertFalse(os.path.exists(path), "no baselines file was written")
        else:
            with open(path, encoding="utf-8", newline="") as handle:
                self.assertEqual(handle.read(), before, "the baselines file is as it was")

    def test_a_fanned_out_run_that_fails_after_the_recording_says_the_runs_were_recorded_and_what_then_failed(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        for form in ("text", "json"):
            for failure in ("refused", "cannot run"):
                with self.subTest(form=form, failure=failure):
                    shutil.rmtree(self.work, ignore_errors=True)
                    for path in (self.log, self.log + ".forks"):
                        if os.path.exists(path):
                            os.remove(path)
                    other = baselines_file(os.path.join(self.root, f"after-{form}-{failure.replace(' ', '-')}.json"), seeds=SEEDS[:2])
                    if failure == "refused":
                        self.scenario(verdicts=ALL_FAIL, fail_fork=lrp.RECORDED_RUNS + 1, **PRICED)
                        patch = mock.patch.object(lrp, "run_command", wraps=lrp.run_command)
                    else:
                        self.scenario(verdicts=ALL_FAIL, **PRICED)
                        patch = mock.patch.object(lrp, "run_command", return_value=(2, {"cannot_run": "the agent went away"}))
                    with patch:
                        status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=other)
                    self.assertEqual(status, 1 if failure == "refused" else 2, text + err)
                    key, runs = lrp.recorded_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL)
                    self.assertEqual(len(runs), lrp.RECORDED_RUNS, "the paid runs stay recorded")
                    then = "the fanned-out run was refused" if failure == "refused" else "the fanned-out run could not run: the agent went away"
                    detail = f"the single runs were recorded in {other}; then {then}"
                    self.assertFalse(os.path.exists(os.path.join(self.work, lrp.RECORD)))
                    if form == "json":
                        document = json.loads(text)
                        self.assertEqual(document["result"], "REFUSED" if failure == "refused" else "CANNOT RUN")
                        self.assertEqual(document["detail"], detail)
                        self.assertEqual((document["recorded_singles"]["key"], document["recorded_singles"]["count"]),
                                         (key.id, lrp.RECORDED_RUNS))
                        self.assertNotIn("nothing was run", text)
                    else:
                        verdict = (text if failure == "refused" else err).splitlines()[-1]
                        self.assertEqual(verdict, f"RESULT | {'REFUSED' if failure == 'refused' else 'CANNOT RUN'} | {detail}")
                        self.assertEqual(sum(line.startswith("RECORDED SINGLE | single-") for line in text.splitlines()), lrp.RECORDED_RUNS)
                        self.assertNotIn("nothing was run", text + err)

    def test_a_baselines_file_or_lock_that_cannot_be_written_is_refused_naming_it_and_the_folder_keeping_the_paid_runs(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        folder = os.path.join(self.root, "locked")
        os.makedirs(folder)
        other = baselines_file(os.path.join(folder, "baselines.json"), seeds=SEEDS[:2])
        with open(other, encoding="utf-8", newline="") as handle:
            before = handle.read()
        lock = f"{os.path.realpath(other)}.lock"
        self.addCleanup(os.chmod, folder, 0o755)
        for case in ("lock", "write"):
            for form in ("text", "json"):
                with self.subTest(case=case, form=form):
                    os.chmod(folder, 0o755)
                    shutil.rmtree(self.work, ignore_errors=True)
                    if os.path.exists(self.log):
                        os.remove(self.log)
                    if case == "lock" and os.path.exists(lock):
                        os.remove(lock)
                    if case == "write":
                        fx.write(lock, "")
                    os.chmod(folder, 0o555)
                    status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=other)
                    os.chmod(folder, 0o755)
                    self.assertEqual(status, 1, text + err)
                    self.assertNotIn("Traceback", text + err)
                    if form == "json":
                        document = json.loads(text)
                        refusals, detail = document["refusals"], document["detail"]
                        self.assertEqual(document["result"], "REFUSED")
                        self.assertNotIn("recorded_singles", document)
                    else:
                        refusals = [line[len("REFUSED | "):] for line in text.splitlines() if line.startswith("REFUSED | ")]
                        detail = text.splitlines()[-1].split(" | ", 2)[2]
                        self.assertNotIn("RECORDED SINGLE", text)
                    if case == "lock":
                        self.assertEqual(len(refusals), 1)
                        self.assertTrue(refusals[0].startswith(f"the lock {lock} on the baselines file {other} cannot be made"), refusals)
                        self.assertEqual(detail, "nothing was run")
                        self.assertEqual(self.calls(), [], "no session was started")
                    else:
                        self.assertTrue(refusals[0].startswith(f"the baselines file {other} cannot be written"), refusals)
                        self.assertEqual(refusals[-1], f"the {lrp.RECORDED_RUNS} single runs made and paid for are kept in "
                                                       f"{os.path.join(self.work, lrp.SINGLE_OUT)}")
                        self.assertIn(f"nothing was written to {other} and no fanned-out run was started", detail)
                        self.assertEqual(self.single_calls(), self.calls(), "no fanned-out session was started")
                        self.assertEqual(len(self.calls()), 2 * lrp.RECORDED_RUNS)
                        self.assertTrue(os.path.isdir(os.path.join(self.work, lrp.SINGLE_OUT, f"single-{lrp.RECORDED_RUNS}")))
                    self.unchanged(other, before)
                    self.assertEqual([name for name in os.listdir(folder) if name.startswith(".part-")], [], "no partial file is left")

    def test_an_agent_that_goes_away_partway_through_the_recording_is_cannot_run_and_writes_nothing(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        kept = self.program + ".kept"
        shutil.copy2(self.program, kept)
        for form in ("text", "json"):
            with self.subTest(form=form):
                shutil.rmtree(self.work, ignore_errors=True)
                if os.path.exists(self.log):
                    os.remove(self.log)
                shutil.copy2(kept, self.program)
                other = self.other()
                with open(other, encoding="utf-8", newline="") as handle:
                    before = handle.read()
                real, made = harness.single_outcome, []

                def then_gone(*args, **kwargs):
                    outcome = real(*args, **kwargs)
                    made.append(outcome.id)
                    if len(made) == 2:
                        os.remove(self.program)
                    return outcome

                with mock.patch.object(harness, "single_outcome", then_gone):
                    status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=other)
                self.assertEqual(status, 2, text + err)
                self.assertEqual(made, ["single-1", "single-2"])
                if form == "json":
                    document = json.loads(text)
                    self.assertEqual(document["result"], "CANNOT RUN")
                    self.assertNotIn("recorded_singles", document)
                    detail = document["detail"]
                else:
                    self.assertNotIn("RECORDED SINGLE", text)
                    detail = err.splitlines()[-1]
                    self.assertTrue(detail.startswith("RESULT | CANNOT RUN | "), err)
                self.assertIn("is not on the search path", detail)
                self.assertIn(f"the single runs were not recorded, nothing was written to {other}", detail)
                self.assertEqual(self.single_calls(), self.calls(), "no fanned-out session was started")
                self.unchanged(other, before)

    def test_a_file_error_during_a_recorded_run_is_refused_naming_the_run_and_the_folder_keeping_the_runs_before_it(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        for form in ("text", "json"):
            with self.subTest(form=form):
                shutil.rmtree(self.work, ignore_errors=True)
                if os.path.exists(self.log):
                    os.remove(self.log)
                other = self.other()
                with open(other, encoding="utf-8", newline="") as handle:
                    before = handle.read()
                real, made = harness.single_outcome, []

                def blocked_at_three(run, *args, **kwargs):
                    if len(made) == 2:
                        shutil.rmtree(run.streams_folder, ignore_errors=True)
                        fx.write(run.streams_folder, "not a folder")
                    outcome = real(run, *args, **kwargs)
                    made.append(outcome.id)
                    return outcome

                with mock.patch.object(harness, "single_outcome", blocked_at_three):
                    status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=other)
                self.assertEqual(status, 1, text + err)
                self.assertNotIn("Traceback", text + err)
                self.assertEqual(made, ["single-1", "single-2"])
                if form == "json":
                    document = json.loads(text)
                    self.assertEqual(document["result"], "REFUSED")
                    self.assertNotIn("recorded_singles", document)
                    refusals, detail = document["refusals"], document["detail"]
                else:
                    self.assertNotIn("RECORDED SINGLE", text)
                    refusals = [line[len("REFUSED | "):] for line in text.splitlines() if line.startswith("REFUSED | ")]
                    verdict = text.splitlines()[-1]
                    self.assertTrue(verdict.startswith("RESULT | REFUSED | "), text)
                    detail = verdict.split(" | ", 2)[2]
                self.assertEqual(len(refusals), 2, refusals)
                self.assertTrue(refusals[0].startswith(f"the single form's run (single-3 of {lrp.RECORDED_RUNS}) could not read or write "
                                                       "a file ("), refusals)
                self.assertIn(os.path.join(self.work, lrp.SINGLE_OUT, "single-3"), refusals[0])
                self.assertTrue(refusals[0].endswith(f"; nothing was written to {other}"), refusals)
                self.assertEqual(refusals[1], f"the 2 single runs made and paid for before it are kept in "
                                              f"{os.path.join(self.work, lrp.SINGLE_OUT)}")
                self.assertEqual(detail, f"the single runs were not recorded: nothing was written to {other} and no fanned-out run "
                                         "was started")
                self.assertEqual(self.single_calls(), self.calls(), "no fanned-out session was started")
                self.unchanged(other, before)

    def test_a_proof_record_that_cannot_be_written_after_the_recording_says_the_runs_were_recorded_and_what_failed(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        for name in (lrp.RECORD, lrp.TEXT):
            for form in ("text", "json"):
                with self.subTest(name=name, form=form):
                    shutil.rmtree(self.work, ignore_errors=True)
                    for path in (self.log, self.log + ".forks"):
                        if os.path.exists(path):
                            os.remove(path)
                    other = baselines_file(os.path.join(self.root, f"record-{name}-{form}.json"), seeds=SEEDS[:2])
                    blocked = os.path.join(self.work, name)
                    real = lrp.build

                    def build_then_block(*args, **kwargs):
                        os.makedirs(os.path.join(blocked, "in-the-way"))
                        return real(*args, **kwargs)

                    with mock.patch.object(lrp, "build", build_then_block):
                        status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=other)
                    self.assertEqual(status, 1, text + err)
                    self.assertNotIn("Traceback", text + err)
                    key, runs = lrp.recorded_runs(other, SEEDS, TREE, lrp.BASELINE_MODEL)
                    self.assertEqual(len(runs), lrp.RECORDED_RUNS, "the paid runs stay recorded")
                    if form == "json":
                        document = json.loads(text)
                        self.assertEqual(document["result"], "REFUSED")
                        self.assertEqual((document["recorded_singles"]["key"], document["recorded_singles"]["count"]),
                                         (key.id, lrp.RECORDED_RUNS))
                        refusals, detail = document["refusals"], document["detail"]
                    else:
                        self.assertEqual(sum(line.startswith("RECORDED SINGLE | single-") for line in text.splitlines()),
                                         lrp.RECORDED_RUNS)
                        refusals = [line[len("REFUSED | "):] for line in text.splitlines() if line.startswith("REFUSED | ")]
                        verdict = text.splitlines()[-1]
                        self.assertTrue(verdict.startswith("RESULT | REFUSED | "), text)
                        detail = verdict.split(" | ", 2)[2]
                    self.assertEqual(len(refusals), 1, refusals)
                    self.assertTrue(refusals[0].startswith("a file on the run's path could not be read or written ("), refusals)
                    self.assertIn(blocked, refusals[0])
                    self.assertTrue(detail.startswith(f"the single runs were recorded in {other}; then a file could not be read or "
                                                      "written ("), detail)
                    self.assertIn(blocked, detail)
                    self.assertNotIn("nothing was run", text + err)

    def test_a_group_for_the_list_with_fewer_runs_than_a_recording_makes_is_refused_before_any_session(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        for count in range(1, lrp.RECORDED_RUNS):
            for form in ("text", "json"):
                with self.subTest(count=count, form=form):
                    shutil.rmtree(self.work, ignore_errors=True)
                    partial = baselines_file(os.path.join(self.root, f"partial-{count}.json"),
                                             [single(f"r{number}", ["S1", "S2", "S3"]) for number in range(count)], pad=False)
                    with self.assertRaises(lrp.Refused) as refused:
                        lrp.recorded_runs(partial, SEEDS, TREE, lrp.BASELINE_MODEL)
                    runs = f"{count} run{'s' if count != 1 else ''}"
                    self.assertIn(f"with {runs}, fewer than the {lrp.RECORDED_RUNS} a recording makes", refused.exception.causes[0])
                    status, text, err = self.go("--only", "design-loop", *(["--json"] if form == "json" else []), baselines=partial)
                    self.assertEqual(status, 1, text + err)
                    if form == "json":
                        self.assertEqual(json.loads(text)["refusals"], refused.exception.causes)
                    else:
                        self.assertIn(f"REFUSED | {refused.exception.causes[0]}", text)
                    self.assertEqual(self.calls(), [], "the proof is not judged against a partial group and no run is recorded")
        whole = baselines_file(os.path.join(self.root, "whole.json"),
                               [single(f"r{number}", ["S1", "S2", "S3"]) for number in range(lrp.RECORDED_RUNS)], pad=False)
        self.assertEqual(len(lrp.recorded_runs(whole, SEEDS, TREE, lrp.BASELINE_MODEL)[1]), lrp.RECORDED_RUNS)

    def test_a_held_baseline_lock_is_refused_and_starts_no_session(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        other = self.other()
        with open(other, encoding="utf-8", newline="") as handle:
            before = handle.read()
        with harness.baseline_lock(other):
            status, text, err = self.go("--only", "design-loop", baselines=other)
        self.assertEqual(status, 1, text + err)
        self.assertIn(f"is held by another run of a proof command on the baselines file {other}", text)
        self.assertEqual(self.calls(), [])
        with open(other, encoding="utf-8", newline="") as handle:
            self.assertEqual(handle.read(), before)

    def test_a_group_for_the_list_with_no_runs_is_refused_before_any_session(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        other = self.other()
        with open(other, encoding="utf-8") as handle:
            held = json.load(handle)
        empty = proof.BaselineKey(proof.seed_list_hash(SEEDS), TREE, lrp.BASELINE_MODEL, proof.SINGLE, "q" * 64)
        held["baselines"].append({"key": empty.as_dict(), "runs": []})
        fx.write(other, json.dumps(held))
        status, text, err = self.go("--only", "design-loop", baselines=other)
        self.assertEqual(status, 1, text + err)
        self.assertIn(f"holds a group for this seed list, design and model ({empty.id}) with no runs", text)
        self.assertEqual(self.calls(), [])

    def test_the_dry_mode_on_a_list_with_no_recorded_runs_prints_one_line_with_five_times_the_one_run_prediction(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        other = self.other()
        with open(other, encoding="utf-8", newline="") as handle:
            before = handle.read()
        status, text, err = self.go("--dry", "--only", "design-loop", baselines=other)
        self.assertEqual(status, 0, text + err)
        self.assertEqual(self.calls(), [], "no session is started")
        self.assertFalse(os.path.exists(os.path.join(self.work, lrp.SINGLE_OUT)))
        folder = os.path.join(self.work, lrp.FOLDER)
        one = harness.single_plan_of(lrp.CALLER, lrp.TOOLS_DIR, folder, os.path.join(self.root, "plan-only"), lrp.BASELINE_MODEL,
                                     dict(os.environ))["predicted"]
        key = harness.single_key(lrp.CALLER, lrp.TOOLS_DIR, folder, os.path.join(self.root, "plan-only"), lrp.BASELINE_MODEL, SEEDS,
                                 TREE, dict(os.environ))
        single = [line for line in text.splitlines() if line.startswith("SINGLE | ")]
        self.assertEqual(len(single), 1, text)
        self.assertEqual(single[0], f"SINGLE | no single-reviewer runs are recorded for this seed list, design and model, so 5 single runs "
                                    f"would be recorded one after another on {lrp.BASELINE_MODEL} under key {key.id} before the "
                                    f"fanned-out runs | predicted ${5 * one['cost_usd']:.2f} | {5 * one['wall_s']:.0f} s | 5 times the "
                                    f"one-run prediction ${one['cost_usd']:.2f} and {one['wall_s']:.0f} s | the design loop's bounds "
                                    "below are from the one-run prediction")
        self.assertIn(f"design loop bounds: cost at most ${1.25 * one['cost_usd']:.2f} (1.25 times the single mean ${one['cost_usd']:.2f})",
                      text)
        self.assertTrue(text.splitlines()[-1].startswith("RESULT | PLANNED"))
        shutil.rmtree(self.work)
        status, text, err = self.go("--dry", "--only", "design-loop", "--json", baselines=other)
        self.assertEqual(status, 0, text + err)
        document = json.loads(text)
        recording = document["single_recording"]
        self.assertEqual((recording["runs"], recording["key"]), (5, key.id))
        self.assertAlmostEqual(recording["cost_usd"], 5 * one["cost_usd"], places=6)
        self.assertAlmostEqual(recording["wall_s"], 5 * one["wall_s"], places=3)
        self.assertEqual(len([line for line in document["lines"] if line.startswith("SINGLE | ")]), 1)
        with open(other, encoding="utf-8", newline="") as handle:
            self.assertEqual(handle.read(), before, "the dry mode writes nothing to the baselines file")
        shutil.rmtree(self.work)
        status, text, err = self.go("--dry", "--only", "design-loop", "--json")
        document = json.loads(text)
        self.assertNotIn("single_recording", document, "a recorded list has nothing to record")
        self.assertFalse([line for line in document["lines"] if line.startswith("SINGLE | ")])

    def test_the_help_says_when_the_single_runs_are_recorded_and_what_it_costs(self):
        # SOL-LAYOUT-REVIEW-PROOF-BASELINES-RECORDED-FOR-THE-22-SEED-LIST.C1: The layout review's blind proof can record single-reviewer runs for a seed list through its own command, five runs one after another on the mid-tier model, in the baselines file under that list's key, and refuses nothing it could have recorded; a run that fails partway writes nothing and starts no fanned-out run, the dry mode on a list with no recorded runs prints one line saying none are recorded, that five single runs would be recorded and their predicted cost and wall time, five times the one-run prediction, so that a reader can decide whether to spend, with the same facts in the --json document as a single_recording object, a run that records adds a recorded_singles object with the key, count and each run's figures, and a failed recording reports the failure with nothing written, and a list the recorded runs were not made for is still refused when it is run against them. The recording leaves the existing twenty-one-seed group byte for byte as it is, shown on its serialised text, adds a seeds list to the group it records and keeps the file's top-level list, and the lookup matches the seed list, design and model, not the prompt hash. The test that pins the recorded baselines to the seed list, test_layout_review_proof's, pins the twenty-one-seed figures under their seeds hash, resolves the current list to a recorded key and refuses an edited list, so the criteria SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9, SOL-HW-REVIEW-KIT-SESSIONS-HOLD-ONLY-THEIR-GROUP-IMAGES.C6 and SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS.C4 stay true when the list changes. The tests that assumed one recorded key, and the command's help, the task runner's description and the hardware notes' proof section that said the single reviewer is never run again, change with it. Out of scope, recording runs for a particular list, running the proof, and any file of the proof design.
        out = io.StringIO()
        with mock.patch("sys.stdout", out), self.assertRaises(SystemExit):
            lrp.main(["--help"])
        help_text = " ".join(out.getvalue().split())
        for text in (help_text, " ".join(lrp.__doc__.split())):
            for words in ("When no single-reviewer runs are recorded for the seed list, the design and the mid-tier model, the command "
                          "records them first", "runs the single reviewer five times, one after another, on the mid-tier model",
                          "as one group under the list's key", "costs five times the one-run prediction that --dry prints",
                          "A run that fails stops the recording, nothing is written and no fanned-out run starts",
                          "A seed list whose runs are recorded is not run again"):
                self.assertIn(words, text)
        self.assertNotIn("never run again", " ".join(lrp.__doc__.split()))


class TheStreamFigures(unittest.TestCase):
    """The figures the kit's telemetry does not count, read from saved streams."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="layout-proof-streams-")
        self.addCleanup(shutil.rmtree, self.folder, True)

    def save(self, label, uses=(), results=(), attempts=1, kind="ok"):
        """A saved session: its stream holds the tool uses (name, id) and the results (id, is_error), its meta the retries."""
        blocks = [{"type": "tool_use", "id": ident, "name": name, "input": {"url": "https://example.invalid/" + ident}}
                  for name, ident in uses]
        stream = ex.stream_text("s-" + label, blocks=blocks or None, text="done")
        for ident, is_error in results:
            stream += json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": ident, "is_error": is_error, "content": "x"}]}}) + "\n"
        number = len([n for n in os.listdir(self.folder) if n.endswith(".jsonl")]) + 1
        stem = os.path.join(self.folder, f"{number:04d}-{label}")
        with open(stem + ".jsonl", "w", encoding="utf-8") as handle:
            handle.write(stream)
        with open(stem + ".json", "w", encoding="utf-8") as handle:
            json.dump({"label": label, "key": label, "kind": kind, "attempts": attempts, "waits": []}, handle)

    def test_document_retrievals_and_the_failed_ones_are_counted_by_session_from_the_saved_streams(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.save("G1.r1", uses=[("WebFetch", "a"), ("WebFetch", "b"), ("Read", "c")], results=[("a", False), ("b", True), ("c", False)])
        self.save("G1.r2", uses=[("WebFetch", "d")], results=[("d", False)])
        self.save("G2.r1", uses=[("Read", "e")], results=[("e", False)])
        self.save("G3.r1", uses=[("WebFetch", "f")], results=[])
        self.save("root")
        found = lrp.retrievals(self.folder)
        self.assertEqual(found["G1.r1"], {"retrieved": 2, "failed": 1})
        self.assertEqual(found["G1.r2"], {"retrieved": 1, "failed": 0})
        self.assertEqual(found["G2.r1"], {"retrieved": 0, "failed": 0}, "a read of a file is not a retrieval")
        self.assertEqual(found["G3.r1"], {"retrieved": 1, "failed": 1}, "a retrieval with no result did not succeed")
        self.assertEqual(found["root"], {"retrieved": 0, "failed": 0})
        self.assertEqual(lrp.total(found, "retrieved"), 4)
        self.assertEqual(lrp.retrievals(os.path.join(self.folder, "nowhere")), {})

    def test_calls_refused_for_a_rate_limit_are_counted_from_the_executors_retries(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.save("first", attempts=1)
        self.save("retried", attempts=3)
        self.save("lost", attempts=2, kind=ex.RATE_LIMIT)
        self.assertEqual(lrp.refused_for_rate_limit(self.folder), 0 + 2 + 2)
        self.assertEqual(lrp.refused_for_rate_limit(os.path.join(self.folder, "nowhere")), 0)

    def test_the_executor_saves_the_retry_count_the_figure_is_read_from(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        limited = ex.Reply(is_error=True, api_error_status=429, text="Rate limit reached", exit_code=1)
        clock = mock.Mock(now=mock.Mock(return_value=0.0))
        call = sess.Call(sess.SessionSpec(("Read",), "/work", model=lrp.BASELINE_MODEL, system="s"), sess.user_message([sess.text_block("m")]),
                         label="u")
        out = os.path.join(self.folder, "saved")
        ex.StubExecutor(lambda made, number: [limited, limited, ex.Reply(text="ok")], clock=clock, out=out, check_start=False).run(call)
        self.assertEqual(lrp.refused_for_rate_limit(out), 2)
        lost = os.path.join(self.folder, "lost")
        ex.StubExecutor([limited], clock=clock, policy=ex.RetryPolicy(retries=1), out=lost, check_start=False).run(call)
        self.assertEqual(lrp.refused_for_rate_limit(lost), 2)


class TheMatching(unittest.TestCase):
    ANSWER = """## Round 1

- **Board judged**: the design files in this folder.

### Verdicts

| Item | Kind | Severity | Verdict | Rests on | Why |
|---|---|---|---|---|---|
| FLOOR-1 | judgement | function | fail | classes | Finding 1.1. |
| CLOCK-1 | judgement | function | pass | crop-U4 | Fine. |

### Plan and free pass

Compared the plan.

### Findings

| Finding | Raised by | Severity | What and where | Rule | Added as | Planning shortfall | Closed by |
|---|---|---|---|---|---|---|---|
| 1.1 | FLOOR-1 | function | classes at (1, 1): wrong | no | | — | |
| 1.2 | free pass | quality | layer-F.Cu at (2, 2): a stray mark | no | | — | |
"""

    def test_a_round_written_as_markdown_gives_its_verdicts_and_its_findings_raised_by(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        parsed = lrp.parsed_round(self.ANSWER)
        self.assertEqual(parsed["verdicts"], {"FLOOR-1": "fail", "CLOCK-1": "pass"})
        self.assertEqual(parsed["raised_by"], ["FLOOR-1", "free pass"])
        self.assertEqual(lrp.parsed_round(self.ANSWER.replace("## Round 1\n\n", ""))["raised_by"], ["FLOOR-1", "free pass"])
        self.assertEqual(lrp.parsed_round("nothing to read here"), {"verdicts": {}, "raised_by": []})

    def test_an_item_is_named_whole_and_a_seed_matches_the_finding_whose_raised_by_names_its_item(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C8: Run the fanned-out form of the layout review once on a seeded copy of the layout review proof design, from the review folder the folder command assembles with the design from the seeded copy's repository and commit kept by the seeding command's opt-in flag, in sessions with no record of the seeds, at the full group count with the groups running together with the design-loop round's two replicas, a full and a hunt framing, both on the small-tier model, and judge it against the recorded single-reviewer runs by the kit's pooled criterion, the baseline key giving the same seed list and design as the single runs and the model they ran on, which is the mid-tier, and not the model of the fanned-out run, with a cost multiple of 1.25: the seeds found are no fewer than the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single mean and the cost at most 1.25 times its mean. The record gives every seeded defect reported as a finding against the catalogue item that covers it, the findings that match no seed, the verdicts item by item with a difference explained, each session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that failed, any call refused for a rate limit, and the replicas that raised each seed; the layout caller's bound on groups at once is set from it. The pre-order round's three replicas, a full and a hunt framing on the mid-tier and the third on the small tier, are run once and their figures recorded and not bounded. The single reviewer is not run again. A seed not reported is closed where the gap lies, a catalogue amendment, a correction to the review step or to what it gives a reviewer, and the run repeated in a new session. The evidence names the exact model and the commit. Out of scope: the schematic, critical-routing and production-files proofs.
        self.assertTrue(lrp.names("FLOOR-1", "FLOOR-1"))
        self.assertTrue(lrp.names("FLOOR-1", "FLOOR-1, GROUND-1"))
        self.assertFalse(lrp.names("FLOOR-1", "FLOOR-10"))
        self.assertFalse(lrp.names("FLOOR-1", "XFLOOR-1"))
        self.assertFalse(lrp.names("FLOOR-1", "free pass"))
        self.assertTrue(lrp.matches(SEEDS[0], {"Raised by": "FLOOR-1 and GROUND-1"}))
        self.assertFalse(lrp.matches(SEEDS[0], {"Raised by": "GROUND-1", "What and where": "FLOOR-1 is mentioned here"}))
        self.assertFalse(lrp.matches(SEEDS[0], {}))


class TheCutover(unittest.TestCase):
    RETIRED = re.compile(r"review_fan_out|review_agent_tap|SETUP_RULE|SETUP-READ-COMPLETE|hw:review-fan-out|REVIEW_FAN_OUT")
    #: The recorded streams kept as the kit's evidence, which hold the retired setup token as the rejected examples.
    EVIDENCE = os.path.join("hardware", "tools", "tests", "fixtures", "review_streams")

    def hits(self):
        found = []
        here = os.path.abspath(__file__)
        for root in (os.path.join(REPO, "hardware"), os.path.join(REPO, "docs"), os.path.join(REPO, "Taskfile.yml")):
            walk = [(os.path.dirname(root), [], [os.path.basename(root)])] if os.path.isfile(root) else os.walk(root)
            for folder, folders, files in walk:
                folders[:] = [name for name in folders if name != "__pycache__"]
                for name in files:
                    path = os.path.join(folder, name)
                    relative = os.path.relpath(path, REPO)
                    if path == here or relative.startswith(self.EVIDENCE) or name.endswith((".png", ".jpg", ".pyc", ".step")):
                        continue
                    try:
                        with open(path, encoding="utf-8") as handle:
                            text = handle.read()
                    except (UnicodeDecodeError, OSError):
                        continue
                    found += [f"{relative}:{number}: {line.strip()[:100]}" for number, line in enumerate(text.splitlines(), 1)
                              if self.RETIRED.search(line)]
        return found

    def test_no_tool_test_task_or_document_names_the_earlier_driver_its_setup_rule_or_the_tap(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9: After the change, the layout caller is a declaration with checks and a rendered record that runs on the review kit, the proof command runs the kit's proof harness and takes the five recorded single-reviewer runs as baselines, and a search of the repository's tools, tests, task runner and documents finds, outside the review kit's recorded-stream fixtures and the kit's tests that assert the retired parts are gone, no reference to the earlier driver's module, its setup rule, its restart on narration, its chunked document reading, its task entry or the tap shim; the earlier driver's and caller seam's tests and stub are gone, and the hardware notes' sections on them are replaced by the kit's. Out of scope: the schematic, production-files and critical-routing callers, which are changed by their own solutions.
        self.assertEqual(self.hits(), [])

    def test_the_earlier_drivers_files_tests_stub_and_task_are_gone_and_the_notes_hold_the_kits_section(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9: After the change, the layout caller is a declaration with checks and a rendered record that runs on the review kit, the proof command runs the kit's proof harness and takes the five recorded single-reviewer runs as baselines, and a search of the repository's tools, tests, task runner and documents finds, outside the review kit's recorded-stream fixtures and the kit's tests that assert the retired parts are gone, no reference to the earlier driver's module, its setup rule, its restart on narration, its chunked document reading, its task entry or the tap shim; the earlier driver's and caller seam's tests and stub are gone, and the hardware notes' sections on them are replaced by the kit's. Out of scope: the schematic, production-files and critical-routing callers, which are changed by their own solutions.
        for relative in ("review_fan_out.py", "review_agent_tap.py", os.path.join("tests", "test_review_fan_out.py"),
                         os.path.join("tests", "review_fan_out_stub.py")):
            self.assertFalse(os.path.exists(os.path.join(TOOLS, relative)), relative)
        with open(os.path.join(REPO, "hardware", "README.md"), encoding="utf-8") as handle:
            notes = handle.read()
        self.assertNotIn("## The review fan-out command", notes)
        self.assertIn("## The review kit command", notes)
        with open(os.path.join(REPO, "Taskfile.yml"), encoding="utf-8") as handle:
            self.assertNotIn("  hw:review-fan-out:", handle.read())

    def test_the_search_catches_a_reference_it_is_looking_for(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9: After the change, the layout caller is a declaration with checks and a rendered record that runs on the review kit, the proof command runs the kit's proof harness and takes the five recorded single-reviewer runs as baselines, and a search of the repository's tools, tests, task runner and documents finds, outside the review kit's recorded-stream fixtures and the kit's tests that assert the retired parts are gone, no reference to the earlier driver's module, its setup rule, its restart on narration, its chunked document reading, its task entry or the tap shim; the earlier driver's and caller seam's tests and stub are gone, and the hardware notes' sections on them are replaced by the kit's. Out of scope: the schematic, production-files and critical-routing callers, which are changed by their own solutions.
        for text in ("import review_fan_out", "SETUP_RULE = 1", "SETUP-READ-COMPLETE", "task hw:review-fan-out", "exec review_agent_tap.py",
                     "REVIEW_FAN_OUT_AGENT"):
            self.assertTrue(self.RETIRED.search(text), text)
        self.assertFalse(self.RETIRED.search("task hw:review-run and review_run.py and the review kit"))

    def test_the_layout_caller_and_its_proof_run_on_the_kit_and_import_no_retired_module(self):
        # SOL-HW-REVIEW-FAN-OUT-LAYOUT.C9: After the change, the layout caller is a declaration with checks and a rendered record that runs on the review kit, the proof command runs the kit's proof harness and takes the five recorded single-reviewer runs as baselines, and a search of the repository's tools, tests, task runner and documents finds, outside the review kit's recorded-stream fixtures and the kit's tests that assert the retired parts are gone, no reference to the earlier driver's module, its setup rule, its restart on narration, its chunked document reading, its task entry or the tap shim; the earlier driver's and caller seam's tests and stub are gone, and the hardware notes' sections on them are replaced by the kit's. Out of scope: the schematic, production-files and critical-routing callers, which are changed by their own solutions.
        for name in ("review_caller_layout.py", "layout_review_proof.py"):
            with open(os.path.join(TOOLS, name), encoding="utf-8") as handle:
                source = handle.read()
            self.assertIsNone(self.RETIRED.search(source), name)
        self.assertTrue(hasattr(lrp.proof, "accept") and hasattr(lrp.proof, "build_record"))
        for retired in ("run_single", "run_fanned", "tapped", "tap_calls", "prove_fanned_only"):
            self.assertFalse(hasattr(lrp, retired), f"{retired} belonged to the setup-session proof")


if __name__ == "__main__":
    unittest.main()
