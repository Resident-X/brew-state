#!/usr/bin/env python3
"""Prove the fanned-out layout review on a seeded copy of the layout review proof design, against the recorded single-reviewer runs.

The layout review proof seeds known defects into a copy of the proof design (review_seed.py) and has reviewers that did not
design the board follow the method's review step blind. This is the one command that does it for the fanned-out form: it
runs the seeding command with its opt-in flag that keeps the seeded copy's git work tree, writes the review folder with the
folder command from that work tree and its commit (the layout facts and the round file included, the method and the hardware
notes taken from this repository as the seeding command takes them), then runs the layout caller through the review kit's
command on the real agent command line, twice: with two replicas, the design loop's round, on the small-tier model, and with
three, the pre-order round's, the first two on the mid-tier model and the third on the small tier. The single-reviewer runs
recorded for the same seed list and design on the mid-tier model are the baselines whatever model the fanned-out run uses.

When no single-reviewer runs are recorded for the seed list, the design and the mid-tier model, the command records them first:
it runs the single reviewer five times, one after another, on the mid-tier model, each run in its own folder
<work>/out/single/single-1 to single-5, and adds the five runs to the baselines file as one group under the list's key, before
any fanned-out run starts. The recording costs five times the one-run prediction that --dry prints, in money and in wall time.
A run that fails stops the recording, nothing is written and no fanned-out run starts; a lock held on the baselines file by
another run of a proof command is refused. A seed list whose runs are recorded is not run again: its runs are read from the file.

    layout_review_proof.py --work <new folder outside the repository> [--kicad-cli ...] [--resvg ...]
                           [--design-model M] [--pre-order-model M] [--only design-loop|pre-order] [--bound N] [--dry] [--json]

The design loop's run is judged by the kit's pooled criterion with a cost multiple of 1.25: the seeds found are no fewer than
the fewest any recorded single run found, no seed every single run found is missed, the wall time is at most half the single
mean and the cost at most 1.25 times its mean. When the first design-loop run holds every clause but is within ten per cent of a
bound, the command runs the design loop a second time in its own folder, <work>/out/design-loop-2, and judges both runs
together; it never runs a third. The pre-order round's figures are recorded and not bounded. The record,
proof-record.json, and its text, proof-record.txt, are written in the work folder; they give every seed with the replicas
that raised it, the findings that match no seed, the verdicts item by item with the differences from the single runs, each
session's time, tokens read, written and generated, cost, first-call cache read and document retrievals with any that
failed, and the calls refused for a rate limit. A seed not reported is closed where the gap lies and the proof repeated.

The work folder keeps the review folder alone in <work>/review-tree/review, since a session starts there and can read the
folders above it; the seed list, the seeded copy and the kept work tree are under <work>/seed/, each round's output under
<work>/out/<round>/, and the record in <work>. A session that guesses a path two levels up can still read them.

The pre-order round's third replica runs on the layout caller's small-tier model with a root of its own for each root that serves a group with such a replica (one root more, when the groups' views fit one root);
the cost model prices each model's sessions at that model's own prices.

--dry prints, when no runs are recorded for the seed list, one SINGLE line saying so, that five single runs would be recorded and
their predicted cost and wall time, and takes the design loop's bounds from the one-run prediction; it prints each selected run's
model or models, plan (each group with the root its forks continue, each root with its groups, images, tokens and budget) and its predicted cost and time beside the bounds they would be held to (with a SECOND RUN line for the design loop, the cost and time up to twice, and a warning
when the design loop's prediction is over a bound or within a tenth of it), and starts no
session and calls no model; it still seeds the copy and writes the review folder. --only runs one of the two rounds.

The agent command line is the program named by REVIEW_KIT_AGENT (claude when it is unset), logged in. A run costs money:
the roots and a fork of a root for each group and replica, for each round.

Each cause is reported on one line beginning REFUSED, a RESULT line comes last, and the exit status is 0 when the criterion
holds (or, with --only pre-order, when the run completed and its figures are recorded), 1 when the command refuses, a run fails
or the criterion does not hold, and 2 when a tool or the agent command line is missing. --json
prints the same facts as one JSON document: on a dry run with no runs recorded, a single_recording object holds the runs that
would be recorded, the list's key and their predicted cost_usd and wall_s; a run that records holds a recorded_singles object,
before the proof's own record, with the key, the count and each run's id, cost_usd and wall_s.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS_DIR)

import board_check  # noqa: E402
import board_review_history  # noqa: E402
import review_folder  # noqa: E402
import review_proof_harness as harness  # noqa: E402
import review_seed  # noqa: E402
from review_kit import command, proof, store  # noqa: E402
from review_kit import costmodel as cost_model  # noqa: E402

REPO = review_seed.REPO
#: Where the work folder keeps each part, relative to it. A session starts in the review folder and can read the folders above
#: it, so the review folder lives alone in a folder of its own and the seed material and the output folders sit beside that
#: folder's parent, not in it.
SEED_DIR = "seed"
SEEDED = os.path.join(SEED_DIR, "seeded-review")
KEPT_TREE = os.path.join(SEED_DIR, "seeded-work")
SEEDS = os.path.join(SEED_DIR, "seeds.json")
REVIEW_TREE = "review-tree"
FOLDER = os.path.join(REVIEW_TREE, "review")
OUT_DIR = "out"
RECORD = "proof-record.json"
TEXT = "proof-record.txt"
BASELINES = os.path.join(TOOLS_DIR, "tests", "fixtures", "review_baselines", "layout_single_runs.json")
#: The folder, under the work folder, the recorded single runs are kept in, one folder inside it for each run.
SINGLE_OUT = os.path.join(OUT_DIR, "single")
#: The single-reviewer runs recorded for a seed list that has none, one after another.
RECORDED_RUNS = 5
#: The recorded source of a group of single runs this command adds to the baselines file.
BASELINE_SOURCE = ("Single-reviewer runs of the layout review proof on its seeded copy, recorded one after another by "
                   "layout_review_proof.py through the review kit's single form on the mid-tier model; wall time, cost and tokens "
                   "are the kit's figures for the sessions of each run.")
#: The mid-tier model of the recorded single-reviewer runs, which the baseline key holds and the pre-order round's first two
#: replicas run on.
BASELINE_MODEL = "claude-sonnet-5-5"
#: The small-tier model the design loop's two replicas run on.
DESIGN_MODEL = "claude-haiku-5-5"
PRE_ORDER_MODEL = BASELINE_MODEL
#: The cost multiple of the pooled criterion for a round of the design loop.
COST_MULTIPLE = 1.25
CALLER = "layout"
#: The two rounds the proof runs, by name: the replicas of each group and the folder the run is kept in.
ROUNDS: Tuple[Tuple[str, int], ...] = (("design-loop", 2), ("pre-order", 3))
#: The tool whose uses retrieve a published document.
RETRIEVAL_TOOL = "WebFetch"
#: The commands the views were rendered with, as the seeding command runs them, stated in the round's Views field.
VIEW_COMMANDS = [
    "task hw:views -- --board review-proof.kicad_pcb --project review-proof.kicad_pro " + " ".join(
        f"--class {name}" for name in review_seed.CLASSES) + " --out <review folder>/views, run from the design's folder",
    "task hw:placement -- --board review-proof.kicad_pcb --project review-proof.kicad_pro --out <review folder>/placement, "
    "run from the design's folder",
]


#: The refusal of the proof commands, the one class the shared harness raises.
Refused = harness.Refused


# --- The seeded copy and the folder -------------------------------------------------------------


def run_seed(work: str, kicad_cli: str, resvg: str) -> Dict[str, str]:
    """The seeding command, run with its flag that keeps the seeded copy's work tree; the work tree and the commit."""
    os.makedirs(os.path.join(work, SEED_DIR), exist_ok=True)
    command_line = [sys.executable, os.path.join(TOOLS_DIR, "review_seed.py"), "--seeds", os.path.join(work, SEEDS), "--out",
                    os.path.join(work, SEEDED), "--keep-work-tree", os.path.join(work, KEPT_TREE), "--kicad-cli", kicad_cli,
                    "--resvg", resvg]
    done = subprocess.run(command_line, capture_output=True, text=True)
    kept = [line.split(" | ") for line in done.stdout.splitlines() if line.startswith("KEPT | ")]
    if done.returncode == 2:
        raise board_check.CannotRun(f"the seeding command could not run: {board_check.clean((done.stderr or done.stdout).strip())}")
    if done.returncode != 0 or not kept:
        raise Refused([f"the seeding command did not write the seeded copy: {board_check.clean(done.stdout.strip())}"])
    return {"repository": kept[0][1], "commit": kept[0][2].strip()}


def check_lines(report: str) -> List[str]:
    """The lines of the pre-order check's report that a round states: the board's DESIGN line and every FIGURE and VIOLATION line."""
    with open(report, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle if review_folder.CHECK_LINE.match(line)]


def write_folder(work: str, seeded: Dict[str, str], documents_repo: Optional[str] = None) -> str:
    """The review folder, written by the folder command from the kept work tree's commit, with the views and the check's
    report the seeding command rendered, and the method and notes of this repository."""
    folder = os.path.join(work, FOLDER)
    os.makedirs(os.path.dirname(folder), exist_ok=True)
    report = os.path.join(work, SEEDED, review_seed.REPORT)
    argv = ["--repo", seeded["repository"], "--commit", seeded["commit"], "--design", review_seed.DESIGN, "--out", folder,
            "--views", os.path.join(work, SEEDED, review_seed.VIEWS),
            "--placement", os.path.join(work, SEEDED, review_seed.PLACEMENT), "--check-report", report,
            "--number", "1", "--kind", "full"] + (["--documents-repo", documents_repo] if documents_repo else [])
    for line in VIEW_COMMANDS:
        argv += ["--view-command", line]
    for line in check_lines(report):
        argv += ["--check-line", line]
    out = io.StringIO()
    status = review_folder.main(argv + ["--json"], out=out)
    written = json.loads(out.getvalue())
    if status != 0:
        raise Refused(written.get("refusals") or [written.get("detail", "the folder command failed")])
    return folder


# --- The baselines ------------------------------------------------------------------------------


def design_key(repo: str = REPO, ref: str = "HEAD", design: str = review_seed.DESIGN) -> str:
    """The key the baselines hold as the design: a hash of the files the layout review reads of the proof design, which are the
    ones its seeding gives a reviewer (KiCad's files, the library tables and its named records), so a change to a file the
    review does not read leaves every recorded baseline valid."""
    try:
        return review_seed.read_key(repo, ref, design, review_seed.given)
    except review_seed.Refused as error:
        raise Refused([str(error)])


def baseline_runs(path: str, seeds: Sequence[Mapping[str, Any]], design: str, model: str
                  ) -> Tuple[proof.BaselineKey, List[proof.RunOutcome]]:
    """The recorded single-reviewer runs whose key holds this seed list, design and model, with the key. The prompt hash is the
    one recorded. A file that holds none for them is refused, naming what differs, since runs of another seed list, design or
    model are not baselines for this one."""
    found = recorded_runs(path, seeds, design, model, absent_ok=False)
    if found is not None:
        return found
    keys = [key for key in proof.load_baselines(path).keys.values() if key.form == proof.SINGLE]
    wanted = {"seeds": proof.seed_list_hash(seeds), "design": design, "model": model}
    differs = "; ".join(f"the recorded runs' {name} is {getattr(keys[0], name) if keys else 'absent'} and this run's is {value}"
                        for name, value in wanted.items() if not keys or getattr(keys[0], name) != value)
    raise Refused([f"{path} holds no single-reviewer runs of this seed list, design and model ({differs}); they are not baselines for "
                   "this run, so change the run to match them or record runs for it"])


def recorded_runs(path: str, seeds: Sequence[Mapping[str, Any]], design: str, model: str, absent_ok: bool = True
                  ) -> Optional[Tuple[proof.BaselineKey, List[proof.RunOutcome]]]:
    """The key and the recorded single-reviewer runs whose key holds this seed list, design and model, whatever prompt hash it
    records, or None when the file holds none for them (or, with `absent_ok`, is absent). A file the kit cannot load is refused,
    and so is one that holds a group for them with fewer runs than a recording makes, none included, which is neither a whole
    recording nor free to be added to."""
    if absent_ok and not os.path.exists(path):
        return None
    try:
        loaded = proof.load_baselines(path)
        with open(path, encoding="utf-8") as handle:
            groups = json.load(handle)["baselines"]
        held = [proof.read_key(group["key"], path) for group in groups]
    except (proof.BaselineFileError, OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([str(error)])
    wanted = {"seeds": proof.seed_list_hash(seeds), "design": design, "model": model}

    def fits(key: proof.BaselineKey) -> bool:
        return key.form == proof.SINGLE and all(getattr(key, name) == value for name, value in wanted.items())

    for key, group in zip(held, groups):
        if not fits(key):
            continue
        count = len(group.get("runs") or [])
        if count < RECORDED_RUNS:
            runs = "no runs" if count == 0 else f"{count} run{'s' if count != 1 else ''}"
            raise Refused([f"the baselines file {path} holds a group for this seed list, design and model ({key}) with {runs}, fewer "
                           f"than the {RECORDED_RUNS} a recording makes; a partly written baseline is neither recorded nor added to, "
                           "so repair or move the file"])
        return key, loaded.recorded(key)
    return None


# --- Matching seeds to findings -----------------------------------------------------------------


def parsed_round(text: str) -> Dict[str, Any]:
    """The verdicts, by item, and the findings' Raised by cells of a round written as Markdown, with or without its heading."""
    if not board_review_history.round_numbers(text):
        text = "## Round 1\n\n" + text
    bodies = board_review_history.round_bodies(text)
    body = bodies[min(bodies)] if bodies else []
    parsed = board_review_history.Round(body)
    header, rows = parsed.verdicts
    verdicts = {row[0]: row[header.index("Verdict")] for row in rows} if "Verdict" in header else {}
    header, rows = parsed.findings
    raised = [dict(zip(header, row)).get("Raised by", "") for row in rows] if "Raised by" in header else []
    return {"verdicts": verdicts, "raised_by": raised}


def names(item: str, cell: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z0-9-]){re.escape(item)}(?![A-Za-z0-9-])", cell))


def matches(seed: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Whether a finding names the catalogue item that covers the seed, in its Raised by cell."""
    return names(seed["item"], str(row.get("Raised by", "")))


# --- The figures the kit's telemetry does not count -----------------------------------------------


saved = harness.saved
retrievals = harness.retrievals
refused_for_rate_limit = harness.refused_for_rate_limit


# --- One run of the fanned-out form ---------------------------------------------------------------


def run_command(folder: str, out: str, model: str, replicas: int, bound: Optional[int], environ: Mapping[str, str],
                main: Callable[..., int] = command.main) -> Tuple[int, Dict[str, Any]]:
    """The kit's command on the folder with the layout caller; its exit status and report. The sessions run together."""
    return harness.run_command(CALLER, TOOLS_DIR, folder, out, model, replicas, bound, environ, main)


def plan_of(folder: str, out: str, model: str, replicas: int, bound: Optional[int], environ: Mapping[str, str]) -> Dict[str, Any]:
    """The plan the command would run, with its predicted cost and time, made with no session and no model call."""
    return harness.plan_of(CALLER, TOOLS_DIR, folder, out, model, replicas, bound, environ)


def outcome_of(run_id: str, folder: str, out: str, seeds: Sequence[Mapping[str, Any]], seeded_commit: str,
               name: Optional[str] = None) -> Tuple[proof.RunOutcome, Dict[str, Any]]:
    """The saved run in the proof's shape, and the facts about it the kit does not count: the retrievals by session, the
    calls refused for a rate limit, and whether the merged round names the seeds the replicas' findings name. `name` is the round
    a refusal names."""
    return harness.outcome_of(CALLER, TOOLS_DIR, run_id, folder, out, seeds, seeded_commit, matches, parsed_round, names, name)


# --- The record and its text ----------------------------------------------------------------------


total = harness.total


def build(seeds: Sequence[Mapping[str, Any]], key: proof.BaselineKey, singles: Sequence[proof.RunOutcome],
          runs: Mapping[str, Sequence[Tuple[proof.RunOutcome, Dict[str, Any]]]], context: Mapping[str, Any]) -> Dict[str, Any]:
    """The kit's record of the proof over the design loop's fanned-out runs (one, or two when the first is within ten per cent of
    a bound), with the pre-order round's figures beside it, recorded and not bounded, and what each run's saved streams show."""
    design = runs.get("design-loop")
    if design:
        record = proof.build_record(seeds, singles, [run for run, _ in design], COST_MULTIPLE, [key])
    else:
        record = {"version": 1, "seeds": [seed["id"] for seed in seeds], "seed_list_sha256": proof.seed_list_hash(seeds),
                  "cost_multiple": COST_MULTIPLE, "keys": [dict(key.as_dict(), id=key.id)], "verdict": None,
                  "single_runs": [proof.run_report(run) for run in singles], "fanned_runs": [],
                  "single_means": {"wall_s": round(proof.mean([run.wall_s for run in singles]), 3),
                                   "cost_usd": round(proof.mean([run.cost_usd for run in singles]), 6)}}
    pre_order = runs.get("pre-order")
    if pre_order:
        record["pre_order"] = proof.run_report(pre_order[0][0])
        record["pre_order"]["seed_replicas"] = {seed["id"]: list(pre_order[0][0].raised_by.get(seed["id"], ())) for seed in seeds}
    record["layout"] = dict(context, rounds={name: made[0][1] for name, made in runs.items()},
                            design_loop_runs=[extra for _, extra in design or ()])
    return record


def lines_of(record: Mapping[str, Any]) -> List[str]:
    found = []
    layout = record["layout"]
    found.append(f"PROOF | design loop on {layout['models']['design-loop']}, pre-order on {layout['models']['pre-order']} (third "
                 f"replica on the small tier) | baselines on {layout['baseline_model']} | tool commit {layout['tool_commit']} | "
                 f"seeded copy commit {layout['seeded_commit']} | cost multiple {COST_MULTIPLE:g}")
    if record["verdict"] is not None:
        found += [f"CRITERION | {line}" for line in proof.record_lines(record)]
    else:
        found.append("CRITERION | not judged: the design loop's round was not run, so the pre-order round's figures are only recorded")
    rounds = list(layout["rounds"].items()) + [(f"design-loop-{number}", extra) for number, extra in
                                              enumerate(layout.get("design_loop_runs", ())[1:], 2)]
    for name, extra in rounds:
        found.append(f"ROUND | {name} | refused for a rate limit {extra['refused_for_a_rate_limit']} | retrievals "
                     f"{total(extra['retrievals'], 'retrieved')} failed {total(extra['retrievals'], 'failed')} | merged round "
                     f"{'written' if extra['merged'] else 'refused'} | seeds the merged round names "
                     f"{', '.join(extra['merged_round_seeds_found'] or []) or 'none'}")
        found += [f"RETRIEVALS | {name} | {label} | retrieved {entry['retrieved']} failed {entry['failed']}"
                  for label, entry in extra["retrievals"].items() if entry["retrieved"]]
    if record.get("pre_order"):
        run = record["pre_order"]
        found.append(f"PRE-ORDER | three replicas | seeds {run['seeds_found_count']} of {len(record['seeds'])} | {run['wall_s']:g} s | "
                     f"{run['cost_usd']:g} USD | {len(run['unmatched'])} findings matching no seed | recorded, not bounded")
    for seed in record["seeds"]:
        for name, replicas in record.get("seed_replicas", {}).get(seed, {}).items():
            found.append(f"SEED | {seed} | design loop {name} | raised by {', '.join(replicas) or 'none'}")
        if record.get("pre_order"):
            found.append(f"SEED | {seed} | pre-order | raised by {', '.join(record['pre_order']['seed_replicas'][seed]) or 'none'}")
    for run in record["fanned_runs"]:
        found += [f"UNSEEDED | {board_check.clean(each)}" for each in run["unmatched"]]
        found += [f"SESSION | {each['session']} | {each['wall_s']:g} s | read {each['tokens_read']} wrote {each['tokens_written']} "
                  f"generated {each['tokens_generated']} | {each['cost_usd']:g} USD | first call read {each['first_call_read']}"
                  for each in run["sessions"]]
    for run_id, differences in record.get("verdict_differences", {}).items():
        found += [f"VERDICT DIFFERENCE | {run_id} | {each['item']} | fanned {each['fanned']} | single {each['single']}"
                  for each in differences]
    found.append(f"BOUND | groups at once in the run {layout['bound']} | calls refused for a rate limit "
                 f"{sum(extra['refused_for_a_rate_limit'] for _, extra in rounds)}")
    return found


def small_tier(plan: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The forks a plan runs on a model other than the review's, and that model, none when every replica runs on the review's."""
    variants = plan["variants"]
    found = {}
    for context in plan.get("contexts", ()):
        count = sum(1 for group in plan["groups"] for replica in range(1, group["replicas"] + 1)
                    if variants[(replica - 1) % len(variants)] in context["variants"])
        found[context["model"]] = count
    return {"model": ", ".join(found), "forks": sum(found.values())} if found else None


def models_text(model: str, plan: Mapping[str, Any]) -> str:
    """The model or models a round's sessions run on: the round's own, and the small tier's forks from a shared context of
    its own for each root that serves a group with such a replica."""
    small = small_tier(plan)
    if not small:
        return f"all {plan['forks']} forks on {model}"
    return (f"{plan['forks'] - small['forks']} forks on {model}, {small['forks']} on {small['model']} from a shared context of its "
            "own (one root more for each root that holds a group with such a replica); each is priced at its model's prices")


#: Why the layout caller's bound is what it is, printed beside the plan's bound.
BOUND_BASIS = ("the layout caller's bound, the largest number of reviewers at once the live runs ran with no call refused for a rate limit "
               "(20 in the design loop, 30 in the pre-order round), and never more than the plan's forks")


def single_recording(key: proof.BaselineKey, single_plan: Mapping[str, Any]) -> Dict[str, Any]:
    """The single runs a run would record for a seed list that has none: their number, the list's key, and their predicted cost
    and wall time, the one-run prediction times the number, since the runs are made one after another."""
    predicted = single_plan["predicted"]
    return {"runs": RECORDED_RUNS, "key": key.id, "model": key.model, "cost_usd": round(RECORDED_RUNS * predicted["cost_usd"], 6),
            "wall_s": round(RECORDED_RUNS * predicted["wall_s"], 3),
            "one_run": {"cost_usd": predicted["cost_usd"], "wall_s": predicted["wall_s"]}}


def recording_line(recording: Mapping[str, Any]) -> str:
    return (f"SINGLE | no single-reviewer runs are recorded for this seed list, design and model, so {recording['runs']} single runs "
            f"would be recorded one after another on {recording['model']} under key {recording['key']} before the fanned-out runs | "
            f"predicted ${recording['cost_usd']:.2f} | {recording['wall_s']:.0f} s | {recording['runs']} times the one-run "
            f"prediction ${recording['one_run']['cost_usd']:.2f} and {recording['one_run']['wall_s']:.0f} s | the design loop's "
            "bounds below are from the one-run prediction")


def recorded_lines(recorded: Mapping[str, Any], path: str) -> List[str]:
    """The lines of a recording that was made: the key and the count, then each run's figures."""
    return ([f"RECORDED SINGLE | {recorded['count']} single runs recorded one after another in {path} under key {recorded['key']}"]
            + [f"RECORDED SINGLE | {run['id']} | ${run['cost_usd']:.2f} | {run['wall_s']:.0f} s" for run in recorded["runs"]])


def dry_lines(plans: Mapping[str, Mapping[str, Any]], singles: Sequence[proof.RunOutcome], models: Mapping[str, str],
              recording: Optional[Mapping[str, Any]] = None) -> List[str]:
    """The plan and predicted cost and time of each selected run, beside the bounds the design loop's run is held to. With no
    recorded runs, `recording` gives the single runs that would be recorded, and the bounds are taken from the one-run prediction."""
    if singles:
        mean_cost, mean_wall = proof.mean([run.cost_usd for run in singles]), proof.mean([run.wall_s for run in singles])
    else:
        mean_cost, mean_wall = recording["one_run"]["cost_usd"], recording["one_run"]["wall_s"]
    cost, wall = COST_MULTIPLE * mean_cost, proof.WALL_FRACTION * mean_wall
    found = ["DRY | no session is started and no model is called"] + ([] if singles else [recording_line(recording)])
    found.append(f"COST MULTIPLE | {COST_MULTIPLE:g} | design loop bounds: cost at most ${cost:.2f} ({COST_MULTIPLE:g} times the single "
                 f"mean ${mean_cost:.2f}), wall time at most {wall:.0f} s (half the single mean {mean_wall:.0f} s)")
    for name, plan in plans.items():
        replicas = dict(ROUNDS)[name]
        predicted = plan["predicted"]
        found.append(f"MODEL | {name} | {models_text(models[name], plan)}")
        found += [f"WARNING | {name} | {cost_model.unpriced_text(model)}" for model in cost_model.unpriced(
            [models[name]] + [context["model"] for context in plan.get("contexts", ())])]
        found.append(f"PLAN | {name} | {replicas} replicas | {len(plan['groups'])} groups | {plan['forks']} forks | "
                     f"bound {plan['bound']} | shared documents {plan['shared_tokens']} tokens | variants {', '.join(plan['variants'])}")
        found.append(f"BOUND | {name} | {plan['bound']} at once | {BOUND_BASIS}")
        found += [f"GROUP | {name} | {group['id']} | units {', '.join(group['units'])} | {group['replicas']} replicas | expected "
                  f"output {group['expected_output_tokens']} tokens | root {group['root']}" for group in plan["groups"]]
        found += [f"ROOT | {name} | {root['id']} | groups {', '.join(root['groups'])} | {root['images']} images | {root['tokens']} tokens | "
                  f"budget {root['budget'] if root['budget'] is not None else 'none'}" for root in plan["roots"]]
        found.append(f"PREDICTED | {name} | ${predicted['cost_usd']} | {predicted['wall_s']} s | " + (
            f"cost {'within' if predicted['cost_usd'] <= cost else 'over'} its bound, time {'within' if predicted['wall_s'] <= wall else 'over'} "
            "its bound" if name == "design-loop" else "figures recorded, not bounded"))
        if name == "design-loop":
            found.append(f"SECOND RUN | {name} | a second fanned-out run follows when the first is within {proof.NEAR:.0%} of a bound | "
                         f"with it the cost is up to ${2 * predicted['cost_usd']:.2f} and the time up to {2 * predicted['wall_s']:.0f} s")
            near = [f"{what} ${figure} against its bound ${limit:.2f}" if what == "cost" else f"{what} {figure} s against its bound {limit:.0f} s"
                    for what, figure, limit in (("cost", predicted["cost_usd"], cost), ("wall time", predicted["wall_s"], wall))
                    if figure > limit * (1 - proof.NEAR)]
            if near:
                found.append(f"WARNING | {name} | predicted " + " and ".join(near) + f", over it or within {proof.NEAR:.0%} of it; a live run "
                             "is likely to fail that bound or to need a second run")
    return found


# --- The command --------------------------------------------------------------------------------


tool_commit = harness.tool_commit


#: The paragraph of this text that says when the single runs are recorded, printed after the command's help.
RECORDING_HELP = " ".join(next(part for part in __doc__.split("\n\n") if part.startswith("When no single-reviewer runs")).split())


def refusals(work: str) -> List[str]:
    found = []
    if review_seed.inside(work, REPO):
        found.append(f"the work folder {work} is inside the repository; give a folder outside it")
    if os.path.isfile(work):
        found.append(f"the work folder {work} is a file; give a new or empty folder")
    elif os.path.isdir(work) and os.listdir(work):
        found.append(f"the work folder {work} already holds files; give a new or empty folder")
    return found


def main(argv: Optional[List[str]] = None, out=sys.stdout, err=sys.stderr, seed_runner=run_seed,
         environ: Optional[Mapping[str, str]] = None, baselines: str = BASELINES, tree: Callable[[], str] = design_key,
         main_command: Callable[..., int] = command.main, documents_repo: Optional[str] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=RECORDING_HELP)
    parser.add_argument("--work", required=True, help="a new folder outside the repository the run keeps everything in")
    parser.add_argument("--kicad-cli", default="kicad-cli", help="KiCad's command-line tool (default: kicad-cli on the search path)")
    parser.add_argument("--resvg", default="resvg", help="the resvg program the views are drawn with (default: resvg on the search path)")
    parser.add_argument("--design-model", default=DESIGN_MODEL, help=f"the full model id the design-loop round's replicas run on (default: {DESIGN_MODEL}, the small tier)")
    parser.add_argument("--pre-order-model", default=PRE_ORDER_MODEL, help=f"the full model id the pre-order round's first two replicas run on; the third runs on the layout caller's small-tier model (default: {PRE_ORDER_MODEL}, the mid-tier)")
    parser.add_argument("--only", choices=[name for name, _ in ROUNDS], default=None,
                        help="run one round: design-loop (two replicas) or pre-order (three); default both")
    parser.add_argument("--bound", type=int, default=None, help="the most sessions at once (default: every fork together)")
    parser.add_argument("--dry", action="store_true", help="print each run's plan and predicted cost and time and start no session")
    parser.add_argument("--json", action="store_true", help="print the result as one JSON document")
    args = parser.parse_args(argv)
    environ = dict(environ if environ is not None else os.environ)
    work = os.path.abspath(args.work)
    result: Dict[str, Any] = {"result": command.REFUSED, "refusals": [], "detail": "nothing was run", "lines": []}

    def finish(status: int) -> int:
        if args.json:
            json.dump(result, out, indent=1)
            out.write("\n")
        else:
            for line in result["lines"]:
                print(line, file=out)
            for why in result["refusals"]:
                print(f"REFUSED | {board_check.clean(why)}", file=out)
            print(f"RESULT | {result['result']} | {board_check.clean(result['detail'])}", file=err if status == 2 else out)
        return status

    recording_failed = False

    def after_recording(what: str) -> str:
        """The outcome detail of a run that fails after its single runs were recorded, so the verdict never hides the recording."""
        return f"the single runs were recorded in {baselines}; then {what}" if "recorded_singles" in result else what

    def flow() -> int:
        """The run after its arguments are read: its status, with the outcome set in the result. A file that cannot be read or
        written anywhere on its path raises OSError, which the caller reports as a refusal."""
        nonlocal recording_failed
        result["refusals"] = refusals(work)
        if args.bound is not None and args.bound < 1:
            result["refusals"].append(f"the bound {args.bound} is below one; give one or more sessions at once")
        for flag, value in (("--design-model", args.design_model), ("--pre-order-model", args.pre_order_model)):
            if not value.strip():
                result["refusals"].append(f"{flag} is empty; give a full model id")
        models = {"design-loop": args.design_model, "pre-order": args.pre_order_model}
        if result["refusals"]:
            return 1
        chosen = [(name, replicas) for name, replicas in ROUNDS if args.only in (None, name)]
        os.makedirs(work, exist_ok=True)
        seeded = seed_runner(work, args.kicad_cli, args.resvg)
        folder = write_folder(work, seeded, documents_repo)
        with open(os.path.join(work, SEEDS), encoding="utf-8") as handle:
            seeds = json.load(handle)["seeds"]
        design = tree()
        found = recorded_runs(baselines, seeds, design, BASELINE_MODEL)
        if args.dry:
            plans = {name: plan_of(folder, os.path.join(work, OUT_DIR, name), models[name], replicas, args.bound, environ)
                     for name, replicas in chosen}
            recording = None
            if found is None:
                single_out = os.path.join(work, SINGLE_OUT)
                recording = single_recording(
                    harness.single_key(CALLER, TOOLS_DIR, folder, single_out, BASELINE_MODEL, seeds, design, environ),
                    harness.single_plan_of(CALLER, TOOLS_DIR, folder, single_out, BASELINE_MODEL, environ))
                result["single_recording"] = recording
            result.update(result="PLANNED", refusals=[], lines=dry_lines(plans, found[1] if found else [], models, recording),
                          plans=plans, detail="no session was started and no model was called")
            return 0
        runs: Dict[str, List[Tuple[proof.RunOutcome, Dict[str, Any]]]] = {}
        os.makedirs(os.path.join(work, OUT_DIR), exist_ok=True)
        with harness.baseline_lock(baselines):
            found = recorded_runs(baselines, seeds, design, BASELINE_MODEL)
            if found is None:
                recording_failed = True
                key, singles = harness.run_single(CALLER, TOOLS_DIR, folder, os.path.join(work, SINGLE_OUT), BASELINE_MODEL, environ,
                                                  seeds, seeded["commit"], design, matches, baselines, BASELINE_SOURCE,
                                                  runs=RECORDED_RUNS)
                recording_failed = False
                result["recorded_singles"] = {"key": key.id, "count": len(singles), "path": baselines,
                                              "runs": [{"id": run.id, "cost_usd": run.cost_usd, "wall_s": run.wall_s} for run in singles]}
                result["lines"] = recorded_lines(result["recorded_singles"], baselines)
            else:
                key, singles = found

        def fan_out_of(name: str, replicas: int) -> Callable[[int], Tuple[proof.RunOutcome, Dict[str, Any]]]:
            def fan_out(index: int) -> Tuple[proof.RunOutcome, Dict[str, Any]]:
                run_id, output = harness.numbered(f"layout-fanned-{replicas}", os.path.join(work, OUT_DIR, name), index)
                status, report = run_command(folder, output, models[name], replicas, args.bound, environ, main_command)
                if report.get("cannot_run"):
                    raise board_check.CannotRun(report["cannot_run"])
                if not store.holds_record(output):
                    raise Refused([f"{name}: {why}" for why in report["refusals"]] or [f"{name}: the run wrote no record"])
                fanned, extra = outcome_of(run_id, folder, output, seeds, seeded["commit"], name)
                extra["command_report"] = {"result": report["result"], "detail": report["detail"],
                                           "refusals": report["refusals"], "bound": report["plan"]["bound"]}
                return fanned, extra
            return fan_out

        for name, replicas in chosen:
            once = fan_out_of(name, replicas)
            runs[name] = harness.fanned_runs(once, singles, COST_MULTIPLE) if name == "design-loop" else [once(1)]
        record = build(seeds, key, singles, runs, {"models": models, "baseline_model": key.model, "tool_commit": tool_commit(), "seeded_commit": seeded["commit"],
                                                     "work": work, "bound": next(iter(runs.values()))[0][1]["command_report"]["bound"]})
        store.atomic_write_json(os.path.join(work, RECORD), record)
        lines = lines_of(record)
        with open(os.path.join(work, TEXT), "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        lines = result["lines"] + lines
        held = record["verdict"] is None or record["verdict"]["accepted"]
        refused_merge = [name for name, made in runs.items() if not all(extra["merged"] for _, extra in made)]
        result.update(result="WRITTEN" if held else "FAILED", refusals=[], lines=lines, record=record,
                      detail=os.path.join(work, RECORD) if held else
                      after_recording(f"the criterion is {record['verdict']['status']}; the record is {os.path.join(work, RECORD)}"))
        if refused_merge:
            result["lines"].append(f"NOTE | the merge of {', '.join(refused_merge)} was refused, so no round was written; the seeds are "
                                   "judged from the replicas' findings")
        return 0 if held else 1

    try:
        status = flow()
    except (Refused, OSError) as error:
        failed = isinstance(error, OSError)
        result["refusals"] = [f"a file on the run's path could not be read or written ({error})"] if failed else error.causes
        if recording_failed:
            result["detail"] = (f"the single runs were not recorded: nothing was written to {baselines} and no fanned-out run was "
                                "started")
        elif "recorded_singles" in result:
            result["detail"] = after_recording(f"a file could not be read or written ({error})" if failed else
                                               "the fanned-out run was refused")
        return finish(1)
    except board_check.CannotRun as error:
        result.update(result=command.CANNOT_RUN, refusals=[], detail=str(error))
        if recording_failed:
            result["detail"] += f"; the single runs were not recorded, nothing was written to {baselines}"
        elif "recorded_singles" in result:
            result["detail"] = after_recording(f"the fanned-out run could not run: {error}")
        return finish(2)
    return finish(status)


if __name__ == "__main__":
    sys.exit(main())
