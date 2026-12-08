#!/usr/bin/env python3
"""The parts of a review's proof command that do not depend on the review: the figures the kit does not count, one run of the
fanned-out form on the kit's command, the plan it would run, the saved run in the proof's shape, and the runs of the single form,
one or several one after another, recorded as one group of a baseline file.

A review's proof command seeds a copy of its proof design, writes the review folder, and runs its caller through the review kit's
command; what differs from one review to the next is the seeding, the folder, the caller's name, how a finding names a seed, and
how the merged round is read. This module takes those as arguments, so the layout review's proof and the schematic review's are
thin commands over one set of functions.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import io
import json
import os
import subprocess
import sys
import types
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple, Union

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS_DIR)

import board_check  # noqa: E402
import review_seed  # noqa: E402
from review_kit import caller as kit_caller  # noqa: E402
from review_kit import command, ensemble, proof, scheduler, store, streams  # noqa: E402
from review_kit import executor as ex  # noqa: E402

REPO = review_seed.REPO
#: The tool whose uses retrieve a published document.
RETRIEVAL_TOOL = "WebFetch"
#: The key of a baselines file and the version it is read with.
SINGLE_RUN_ID = "single-1"


class Refused(Exception):
    def __init__(self, causes: Sequence[str]):
        super().__init__("; ".join(causes))
        self.causes = list(causes)


# --- The figures the kit's telemetry does not count -----------------------------------------------


def saved(folder: str) -> List[Tuple[Dict[str, Any], str]]:
    """Every session the executor saved in a streams folder, oldest first: its meta record and its stream as printed."""
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(ex.META_SUFFIX):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            meta = json.load(handle)
        with open(os.path.join(folder, name[:-len(ex.META_SUFFIX)] + ex.STREAM_SUFFIX), encoding="utf-8", newline="") as handle:
            found.append((meta, handle.read()))
    return found


def retrievals(folder: str) -> Dict[str, Dict[str, int]]:
    """The documents each session retrieved and how many retrievals failed, by session label, from the saved streams. A
    retrieval failed when its result is an error or the stream holds no result for it."""
    found: Dict[str, Dict[str, int]] = {}
    for meta, text in saved(folder):
        stream = streams.read_stream(text)
        entry = found.setdefault(meta.get("label") or meta.get("key", "")[:12], {"retrieved": 0, "failed": 0})
        for call in stream.calls:
            for use in call.tool_uses:
                if use.get("name") != RETRIEVAL_TOOL:
                    continue
                entry["retrieved"] += 1
                result = stream.tool_results.get(use.get("id") or "")
                if result is None or result.get("is_error") is True:
                    entry["failed"] += 1
    return found


def refused_for_rate_limit(folder: str) -> int:
    """The calls the service refused for a rate limit: each call the executor started again was refused once for each start
    beyond its first, and a call that ended refused was refused on its last start too."""
    total = 0
    for meta, _ in saved(folder):
        attempts = meta.get("attempts", 1)
        total += attempts - 1 + (1 if meta.get("kind") == ex.RATE_LIMIT else 0)
    return total


def total(figure: Mapping[str, Mapping[str, int]], name: str) -> int:
    return sum(entry[name] for entry in figure.values())


def tool_commit() -> str:
    done = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else "unknown"


# --- One run of the fanned-out form ---------------------------------------------------------------


def run_command(caller: str, callers: str, folder: str, out: str, model: str, replicas: int, bound: Optional[int],
                environ: Mapping[str, str], main: Callable[..., int] = command.main) -> Tuple[int, Dict[str, Any]]:
    """The kit's command on the folder with the caller; its exit status and report. The sessions run together."""
    argv = ["--caller", caller, "--callers", callers, "--review", folder, "--out", out, "--replicas", str(replicas),
            "--model", model, "--format", "json"] + (["--bound", str(bound)] if bound is not None else [])
    printed, error = io.StringIO(), io.StringIO()
    status = main(argv, printed, error, environ)
    try:
        report = json.loads(printed.getvalue())
    except ValueError:
        report = {"result": command.REFUSED, "refusals": [f"the command printed no report: {error.getvalue().strip()[:300]}"],
                  "cannot_run": None, "detail": "nothing was run"}
    return status, report


def plan_of(caller: str, callers: str, folder: str, out: str, model: str, replicas: int, bound: Optional[int],
            environ: Mapping[str, str]) -> Dict[str, Any]:
    """The plan the command would run, with its predicted cost and time, made with no session and no model call."""
    args = argparse.Namespace(caller=caller, callers=callers, review=folder, out=out, bound=None if bound is None else str(bound),
                              replicas=str(replicas), model=model, rerun=[], plan_only=False, format="text")
    run = command.Run(args, folder, out, command.REPO)
    try:
        run.settle(environ)
        run.build_plan(ex.agent_program(environ))
    except command.Refusal as error:
        raise Refused(error.causes)
    return run.report["plan"]


#: Runs the fanned-out form once as the numbered run (1, then 2) and gives its outcome and the facts about it the kit does not count.
RunOnce = Callable[[int], Tuple[proof.RunOutcome, Dict[str, Any]]]


def numbered(run_id: str, output: str, index: int) -> Tuple[str, str]:
    """The id and the output folder of the fanned-out run with this number: the first keeps the name given, a later one is named
    beside it, so no two runs share an id or overwrite one another's output."""
    return (run_id, output) if index == 1 else (f"{run_id}-run-{index}", f"{output}-{index}")


def fanned_runs(run_once: RunOnce, singles: Sequence[proof.RunOutcome], cost_multiple: float) -> List[Tuple[proof.RunOutcome, Dict[str, Any]]]:
    """The fanned-out runs a proof is judged over: one, or two when the first holds every clause but is within ten per cent of a
    bound, which is when the kit's criterion requires a second run. It is never more than two. A run that fails raises as it does
    from `run_once`, so the proof stops there."""
    runs = [run_once(1)]
    if proof.accept(singles, [runs[0][0]], cost_multiple).second_run_required:
        runs.append(run_once(2))
    return runs


#: Reads a lane's tables and gives rows, shaped as the findings table's, that a seed may be matched against beside the findings.
ExtraRows = Callable[[Mapping[str, Any]], Sequence[Mapping[str, Any]]]


def widened(lanes: Sequence[Any], findings_table: str, extra_rows: ExtraRows) -> List[Any]:
    """The lanes with each one's findings table holding the rows `extra_rows` gives for its tables after its own findings, so a
    seed is raised by a row the replica judged without raising a finding for it. The lanes given are not changed."""
    found = []
    for lane in lanes:
        tables = lane.unit_record.standing.tables or {}
        rows = list(tables.get(findings_table, [])) + [dict(row) for row in extra_rows(tables)]
        found.append(types.SimpleNamespace(group=lane.group, replica=lane.replica, units=lane.units, failure=lane.failure,
                                           unit_record=types.SimpleNamespace(
                                               standing=types.SimpleNamespace(tables={**tables, findings_table: rows}))))
    return found


def outcome_of(caller: str, callers: str, run_id: str, folder: str, out: str, seeds: Sequence[Mapping[str, Any]],
               seeded_commit: str, matches: proof.Match, parse_round: Callable[[str], Mapping[str, Any]],
               names: Callable[[str, str], bool], name: Optional[str] = None,
               extra_rows: Optional[ExtraRows] = None) -> Tuple[proof.RunOutcome, Dict[str, Any]]:
    """The saved run in the proof's shape, and the facts about it the kit does not count: the retrievals by session, the calls
    refused for a rate limit, and whether the merged round names the seeds the replicas' findings name. `name` is the round a
    refusal names; `parse_round` reads a rendered round into its `raised_by` cells and `names(item, cell)` says whether a cell names
    an item. `extra_rows`, when given, is read as `widened` reads it, so a row of a verdict table that raises no finding can name
    a seed."""
    name = name or run_id
    record = store.read_record(out)
    failed = [lane["failure"] for lane in record["lanes"] if lane["failure"] is not None]
    if failed:
        raise Refused([f"{name}: group {each['group']} replica {each['replica']} failed: {'; '.join(each['problems'])}; "
                       f"the run is kept in {out}" for each in failed])
    figures, problems = command.figures_of_run(os.path.join(out, command.STREAMS_FOLDER), set())
    if problems:
        raise Refused([f"{name}: {problem}" for problem in problems])
    prepared = kit_caller.load(caller, callers).prepare(folder)
    lanes = []
    for lane in record["lanes"]:
        entry = lane["record"]
        tables = entry["attempts"][entry["standing"]]["tables"] if entry["standing"] is not None else {}
        lanes.append(types.SimpleNamespace(group=lane["group"], replica=lane["replica"], units=tuple(lane["units"]),
                                           unit_record=types.SimpleNamespace(standing=types.SimpleNamespace(tables=tables)),
                                           failure=None))
    if extra_rows is not None:
        lanes = widened(lanes, prepared.declaration.shape.findings.table, extra_rows)
    declaration = prepared.declaration
    formed = proof.FormPlan(proof.FANNED, declaration, None, types.SimpleNamespace(tool_commit=record["plan"]["tool_commit"]))
    outcome = proof.outcome_from_run(run_id, formed, scheduler.RunResult({}, lanes, False), figures, seeds, matches,
                                     seeded_commit=seeded_commit, rules=prepared.rules)
    streams_folder = os.path.join(out, command.STREAMS_FOLDER)
    rendered = [file for file in record.get("rendered", []) if file.endswith(".md")]
    merged_round = None
    if rendered:
        with open(os.path.join(out, rendered[0]), encoding="utf-8") as handle:
            merged_round = parse_round(handle.read())
    merged_found = ([seed["id"] for seed in seeds if any(names(seed["item"], cell) for cell in merged_round["raised_by"])]
                    if merged_round else None)
    return outcome, {"retrievals": retrievals(streams_folder), "refused_for_a_rate_limit": refused_for_rate_limit(streams_folder),
                     "merged_round_seeds_found": merged_found, "merged": record["merged"] is not None}


# --- One run of the single form, recorded as a baseline ---------------------------------------------


def single_plan(run: "command.Run", environ: Mapping[str, str]) -> proof.FormPlan:
    """The single form of the review a settled run holds: one unit with every item, no shared context, run once."""
    program = ex.require_agent(environ)
    declaration = run.prepared.declaration
    shaped = proof.one_unit(declaration, needs=False)
    prompt_for = lambda units, variant: ensemble.variant_prompt(shaped, units, ensemble.Variant("single"), run.prepared.unit_text)
    return proof.form_plan(proof.SINGLE, declaration, run.catalogue, run.spec, bound=1, cli_version=command.agent_version(program),
                           tool_commit=command.tool_commit(run.repo), prompt_for=prompt_for)


def settled_run(caller: str, callers: str, folder: str, out: str, model: str, environ: Mapping[str, str]) -> "command.Run":
    args = argparse.Namespace(caller=caller, callers=callers, review=folder, out=out, bound=None, replicas="1", model=model,
                              rerun=[], plan_only=False, format="text")
    run = command.Run(args, folder, out, command.REPO)
    try:
        run.settle(environ)
    except command.Refusal as error:
        raise Refused(error.causes)
    return run


def single_plan_of(caller: str, callers: str, folder: str, out: str, model: str, environ: Mapping[str, str]) -> Dict[str, Any]:
    """The plan the single form would run, with its predicted cost and time, made with no session and no model call."""
    run = settled_run(caller, callers, folder, out, model, environ)
    try:
        formed = single_plan(run, environ)
    except ex.CannotRun as error:
        raise board_check.CannotRun(str(error))
    return command.plan_summary(formed.plan, 1)


def baseline_key(seeds: Sequence[Mapping[str, Any]], design: str, model: str, formed: proof.FormPlan) -> proof.BaselineKey:
    """What a baseline run of the single form is for: the seed list, the design, the model and the prompt the session was given,
    named by the hash of its message."""
    group = formed.plan.nodes[-1]
    return proof.BaselineKey(proof.seed_list_hash(seeds), design, model, proof.SINGLE, group.message_sha)


def write_baseline(path: str, source: str, seeds: Sequence[Mapping[str, Any]], key: proof.BaselineKey,
                   outcomes: Sequence[proof.RunOutcome]) -> None:
    """The baselines file with one group of runs added for the key, holding every outcome given in order: the file whole or not at
    all. A file that already holds runs under the key is refused, since a recorded baseline is not run again; one that holds other
    keys keeps them, and its head and every group already in it are written as they were read. The group added holds the id and
    item of each seed of its list, which the key's hash identifies and the kit's loader does not read, and, in a file that already
    holds groups, the source of its runs, so the head stays the first group's."""
    if not outcomes:
        raise Refused([f"no single runs were given to record in the baselines file {path}; a group with no runs is not written"])
    group: Dict[str, Any] = {"key": key.as_dict(), "seeds": [{"id": seed["id"], "item": seed["item"]} for seed in seeds]}
    held: Dict[str, Any] = {"version": proof.BASELINES_VERSION, "source": source, "seeds": list(seeds), "baselines": []}
    if os.path.exists(path):
        try:
            loaded = proof.load_baselines(path)
            with open(path, encoding="utf-8") as handle:
                held = json.load(handle)
        except (proof.BaselineFileError, OSError, ValueError) as error:
            raise Refused([f"the baselines file {path} cannot be added to ({error}); move it away, or give another file"])
        if loaded.recorded(key) or any(group.get("key") == key.as_dict() for group in held.get("baselines", [])):
            raise Refused([f"the baselines file {path} already holds single runs under this key; a recorded baseline is not run again"])
        group["source"] = source
    group["runs"] = [outcome.as_dict() for outcome in outcomes]
    held["baselines"] = list(held["baselines"]) + [group]
    try:
        store.atomic_write_json(path, held)
    except OSError as error:
        raise Refused([f"the baselines file {path} cannot be written ({error}); it is as it was"])


def run_single(caller: str, callers: str, folder: str, out: str, model: str, environ: Mapping[str, str],
               seeds: Sequence[Mapping[str, Any]], seeded_commit: str, design: str, matches: proof.Match, path: str,
               source: str, run_id: str = SINGLE_RUN_ID, extra_rows: Optional[ExtraRows] = None, runs: int = 1
               ) -> Tuple[proof.BaselineKey, Union[proof.RunOutcome, List[proof.RunOutcome]]]:
    """Run the kit's single form on the real executor, once or `runs` times one after another, as the proof's baseline, and write
    the runs as one group of a baseline file.

    The form is one unit holding every item of the review, with no shared context, run on `model` in one session through the
    kit's own plan and scheduler. The runs are written to `path` under the key of the seed list, the design, the model and the
    prompt; an output folder that already holds a record, or a baselines file that already holds the key, is refused. With one run
    the output folder is `out`, the run's id is `run_id` and the key and the outcome are returned. With more, run k is kept in the
    folder single-k inside `out` with the id single-k, and the key and the outcomes in order are returned. A run that fails stops
    the runs after it and nothing is written, so a group is recorded whole or not at all."""
    if runs < 1:
        raise Refused([f"the single form is run {runs} times; give one or more runs"])
    planned = [(run_id, out)] if runs == 1 else [(f"single-{index}", os.path.join(out, f"single-{index}"))
                                                 for index in range(1, runs + 1)]
    key: Optional[proof.BaselineKey] = None
    outcomes: List[proof.RunOutcome] = []
    for this_id, this_out in planned:
        which = "" if runs == 1 else f" ({this_id} of {runs})"
        try:
            run = settled_run(caller, callers, folder, this_out, model, environ)
            try:
                formed = single_plan(run, environ)
            except ex.CannotRun as error:
                raise board_check.CannotRun(str(error))
            this_key = baseline_key(seeds, design, model, formed)
            if key is None:
                key = this_key
                if os.path.exists(path):
                    try:
                        if proof.load_baselines(path).recorded(key):
                            raise Refused([f"the baselines file {path} already holds single runs under this key; a recorded baseline "
                                           "is not run again"])
                    except proof.BaselineFileError as error:
                        raise Refused([str(error)])
            elif this_key != key:
                raise Refused([f"the single form's run{which} would be recorded under the key {this_key}, not the key {key} of the "
                               "runs before it; nothing was written"])
            outcomes.append(single_outcome(run, formed, environ, seeds, seeded_commit, matches, this_id, extra_rows, which))
        except OSError as error:
            made = len(outcomes)
            raise Refused([f"the single form's run{which} could not read or write a file ({error}); nothing was written to {path}",
                           f"the {made} single run{'s' if made != 1 else ''} made and paid for before it are kept in {out}"])
    assert key is not None
    try:
        write_baseline(path, source, seeds, key, outcomes)
    except Refused as error:
        raise Refused(error.causes + [f"the {len(outcomes)} single run{'s' if len(outcomes) != 1 else ''} made and paid for are kept "
                                      f"in {out}"])
    return (key, outcomes[0]) if runs == 1 else (key, outcomes)


def single_outcome(run: "command.Run", formed: proof.FormPlan, environ: Mapping[str, str], seeds: Sequence[Mapping[str, Any]],
                   seeded_commit: str, matches: proof.Match, run_id: str, extra_rows: Optional[ExtraRows],
                   which: str = "") -> proof.RunOutcome:
    """One session of the single form on a settled run, on the real executor, in the proof's shape. `which` names the run among
    several in a refusal."""
    clock = ex.SystemClock()
    try:
        program = ex.require_agent(environ)
    except ex.CannotRun as error:
        raise board_check.CannotRun(str(error))
    executor = ex.ClaudeCliExecutor(program=program, environ=dict(environ), clock=clock, out=run.streams_folder)
    rules = run.prepared.rules
    runner = scheduler.Scheduler(executor, clock, cannot_judge=rules.cannot_judge, fail=rules.fail,
                                 retrieval=kit_caller.RETRIEVAL_TOOL in run.prepared.tools)
    before = command.saved_names(run.streams_folder)
    prompt_for = lambda units, variant: ensemble.variant_prompt(formed.declaration, units, ensemble.Variant("single"),
                                                                run.prepared.unit_text)
    try:
        result = proof.run_form(runner, formed, run.spec, prompt_for, rules.round_label)
    except ex.CannotRun as error:
        raise board_check.CannotRun(str(error))
    except (scheduler.RootFailed, ex.StartReportFailed) as error:
        raise Refused([f"the single form's run failed{which}: {error}"])
    failures = [lane.failure for lane in result.lanes if lane.failure is not None]
    if failures:
        raise Refused([f"the single form's session failed{which}: {'; '.join(each['problems'])}" for each in failures])
    figures, problems = command.figures_of_run(run.streams_folder, before)
    if problems:
        raise Refused([f"the single form's {problem}{which}" for problem in problems])
    if extra_rows is not None:
        result = types.SimpleNamespace(lanes=widened(result.lanes, formed.declaration.shape.findings.table, extra_rows))
    return proof.outcome_from_run(run_id, formed, result, figures, seeds, matches, seeded_commit=seeded_commit, rules=run.prepared.rules)


# --- The guard a proof command holds before it pays for a single run --------------------------------


def single_key(caller: str, callers: str, folder: str, out: str, model: str, seeds: Sequence[Mapping[str, Any]], design: str,
               environ: Mapping[str, str]) -> proof.BaselineKey:
    """The key the single form would be recorded under: the seed list, the design, the model and the prompt it would be given."""
    run = settled_run(caller, callers, folder, out, model, environ)
    try:
        formed = single_plan(run, environ)
    except ex.CannotRun as error:
        raise board_check.CannotRun(str(error))
    return baseline_key(seeds, design, model, formed)


def recorded_under(path: str, key: proof.BaselineKey) -> Optional[List[proof.RunOutcome]]:
    """The single runs recorded under exactly this key, None when the file is absent or holds nothing under the key. A file the
    kit cannot load is refused, and so is one that holds the key with no runs, which is neither recorded nor free to be added to."""
    if not os.path.exists(path):
        return None
    try:
        loaded = proof.load_baselines(path)
        with open(path, encoding="utf-8") as handle:
            groups = json.load(handle)["baselines"]
        empty = [number for number, group in enumerate(groups, 1)
                 if proof.read_key(group["key"], path).id == key.id and not group["runs"]]
    except (proof.BaselineFileError, OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([str(error)])
    if empty and not loaded.recorded(key):
        raise Refused([f"the baselines file {path} holds this key ({key}) with no runs; a partly written baseline is neither "
                       "recorded nor added to, so repair or move the file"])
    return loaded.recorded(key) or None


@contextlib.contextmanager
def baseline_lock(path: str) -> Iterator[None]:
    """An exclusive advisory lock on a file beside the baselines file, held across reading the guard, running the single form and
    writing the baseline, so two invocations cannot both pay for one key and a write cannot drop another's. A lock already held is
    refused naming it, not waited for."""
    lock = f"{os.path.realpath(path)}.lock"
    try:
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        handle = open(lock, "a", encoding="utf-8")
    except OSError as error:
        raise Refused([f"the lock {lock} on the baselines file {path} cannot be made ({error}); nothing was run"])
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused([f"the lock {lock} is held by another run of a proof command on the baselines file {path}; wait for it "
                           "to finish"])
        except OSError as error:
            raise Refused([f"the lock {lock} on the baselines file {path} cannot be taken ({error}); nothing was run"])
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
