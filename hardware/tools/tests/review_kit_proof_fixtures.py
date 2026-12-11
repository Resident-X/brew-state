"""The synthetic runs of the review kit's proof harness, shared by its tests and the group tests."""

from __future__ import annotations
import os
import sys
TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from review_kit import catalogue, merge, messages, planner, proof, scheduler, telemetry  # noqa: E402

SEEDS = [{"id": f"S{n}", "item": f"item-{n}", "note": f"synthetic seed {n}"} for n in range(1, 8)]


def run(run_id, form=proof.SINGLE, found=7, wall=100.0, cost=1.0, verdicts=None, raised=None, judged=None, unmatched=()):
    """A synthetic run that found the first `found` seeds (or those named), with the given wall time and cost."""
    ids = list(found) if isinstance(found, (list, tuple)) else [s["id"] for s in SEEDS[:found]]
    who = {seed: tuple(raised[seed]) if raised else (proof.SINGLE_LABEL,) for seed in ids}
    return proof.RunOutcome(run_id, form, "tool-" + run_id, "seeded-" + run_id, tuple(ids), tuple(unmatched),
                            dict(verdicts or {}), who,
                            dict(judged) if judged else {s["id"]: (proof.SINGLE_LABEL,) for s in SEEDS},
                            (proof.SessionRecord("s-" + run_id, wall, cost, 10, 20, 30),), wall, cost)


def singles():
    """Three single runs: 5, 6 and 7 seeds found, mean wall 100 s, mean cost 2.0."""
    return [run("a", found=5, wall=80, cost=1.5), run("b", found=6, wall=100, cost=2.0), run("c", found=7, wall=120, cost=2.5)]


def figures(self, session, wall, cost, parent=None):
    return telemetry.SessionFigures(session, parent, cost, 1000, wall, 1, 1,
                                    {"cache_read": 100, "cache_write": 50, "fresh": 1, "generated": 7}, 40)
