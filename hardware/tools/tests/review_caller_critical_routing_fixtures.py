"""The stub agent, the synthetic review folder and the results the critical routing review caller's tests are driven on."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import layout_fixtures as fx  # noqa: E402
from review_kit import caller as kit_caller  # noqa: E402
from review_kit import catalogue, command, ensemble, merge, messages, planner  # noqa: E402

ITEMS = {"area-FLOOR": ["FLOOR-1", "FLOOR-2"], "area-GROUND": ["GROUND-1"], "area-CLOCK": ["CLOCK-1"]}

#: The couplings the synthetic catalogue is planned with: its areas are not the real ones, so the pairs are the test's own.
SYNTHETIC_COUPLED = (("FLOOR", "GROUND"), ("CLOCK", "FLOOR"))

real_load = kit_caller.load


def verdict(item, outcome="pass", why="Judged on the views.", rests="layer-F.Cu", kind="judgement"):
    return {"Item": item, "Kind": kind, "Severity": "function", "Verdict": outcome, "Rests on": rests, "Why": why}


def unbearing(item, why="No critical net's copper decides it."):
    return verdict(item, NOT_BEARING, why, "—")


def finding(number, item, what="layer-F.Cu at (10, 10): a track is thin"):
    return {"Finding": number, "Item": item, "What and where": what}


STUB = '''#!PYTHON
import json, os, re, sys, uuid
sys.path.insert(0, TOOLS)

from review_kit import executor as ex
args = sys.argv[1:]
with open(os.environ["STUB_SCENARIO"], encoding="utf-8") as handle:
    scenario = json.load(handle)
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True}))
    sys.exit(0)
if args == ["--version"]:
    print("9.9.9 (stub)")
    sys.exit(0)
stdin = sys.stdin.read()


def flag(name):
    return args[args.index(name) + 1] if name in args else None


tools = flag("--tools").split(",") + (["StructuredOutput"] if "--json-schema" in args else [])
model = flag("--model") or "stub-model"
resume = flag("--resume")
session_id = "stub-" + uuid.uuid4().hex[:8]
text = " ".join(block.get("text", "") for block in json.loads(stdin)["message"]["content"] if block.get("type") == "text")
units = re.findall(r"Your unit: (\\S+)", text)
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"args": args, "tools": flag("--tools"), "cwd": os.getcwd(), "session": session_id, "resume": resume,
                             "fork": "--fork-session" in args, "units": units, "prompt": text}) + "\\n")
if resume is None:
    sys.stdout.write(ex.stream_text(session_id, text="ACK", cost=0.01, api_ms=100, turns=1, read=0, write=1000, generated=2,
                                    tools=tools, model=model, cwd=os.getcwd()))
    sys.exit(0)
report = {}
if scenario.get("fork_tools") is not None:
    report["tools"] = scenario["fork_tools"]
if scenario.get("fork_mcp"):
    report["mcp_servers"] = [{"name": "extra", "status": "connected"}]
if scenario.get("fork_cwd"):
    report["cwd"] = scenario["fork_cwd"]
tables = {"Verdicts": [], "Findings": []}
for unit, body in re.findall(r"Your unit: (\\S+)\\n(.*?)(?=Your unit: |\\Z)", text, re.S):
    found = 0
    for item in re.findall(r"^- ([A-Z]+-\\d+)$", body, re.M):
        verdict = scenario.get("model_verdicts", {}).get(model, {}).get(item) or scenario.get("verdicts", {}).get(item, "pass")
        why = scenario.get("why", {}).get(item, "Judged on the views.")
        rests = "layer-F.Cu"
        if verdict == "fail":
            found += 1
            why = scenario.get("why", {}).get(item, f"finding {found}")
            tables["Findings"].append({"Finding": found, "Item": item, "What and where": f"layer-F.Cu at ({found}, {found}): off its place"})
        if verdict == "bears on no critical net":
            rests = "\\u2014"
            why = scenario.get("why", {}).get(item, "No critical net's copper decides it.")
        tables["Verdicts"].append({"Item": item, "Kind": "judgement", "Severity": "function", "Verdict": verdict,
                                   "Rests on": rests, "Why": why})
sys.stdout.write(ex.stream_text(session_id, text="done", structured={"tables": tables}, cost=0.03, api_ms=300, turns=1,
                                read=1000, write=200, generated=50, tools=report.get("tools", tools), model=model,
                                cwd=report.get("cwd", os.getcwd()), mcp_servers=report.get("mcp_servers", ())))
'''


def results(items=ITEMS):
    """A synthetic result for every unit of a pass with no board items: every item passes."""
    return {unit: {"Verdicts": [verdict(item) for item in ids], "Findings": []} for unit, ids in items.items()}


def load_with_synthetic_couplings(name, folder):
    """The caller as the kit loads it, its couplings those of the synthetic catalogue."""
    loaded = real_load(name, folder)
    loaded.module.COUPLED = SYNTHETIC_COUPLED
    return loaded


class Folder(unittest.TestCase):
    """A review folder the folder command wrote from a synthetic repository, in a temporary folder."""

    own = fx.OWN_NONE
    number = 1
    method = fx.METHOD_ROUTING

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="critical-routing-caller-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = self.write_folder(self.root)
        patched = mock.patch.object(kit_caller, "load", load_with_synthetic_couplings)
        patched.start()
        self.addCleanup(patched.stop)

    def write_folder(self, root, number=None, own=None, method=None, placement=False, extra=None):
        return fx.write_critical_folder(root, own if own is not None else self.own, number or self.number, placement,
                                        method or self.method, extra)

    def refused(self, call, *words):
        with self.assertRaises(merge.Refused) as caught:
            call()
        text = "; ".join(caught.exception.causes)
        for word in words:
            self.assertIn(word, text)
        return text

    def copy_of(self, name="broken"):
        folder = os.path.join(self.root, name)
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(self.folder, folder)
        return folder

    def add_view(self, item="CLOCK-1", why="needs crop-Y1: no crop of the crystal", name="crop-Y1.svg", folder=None):
        view = os.path.join(self.root, name)
        fx.write(view, "<svg/>")
        status, text = fx.run_folder(["--add-view", folder or self.folder, "--view", view, "--view-command",
                                      "kicad-cli pcb export svg crop", "--cannot-judge-item", item, "--cannot-judge-why", why])
        self.assertEqual(status, 0, text)

    def add_document(self, item="CLOCK-1", why="needs the datasheet of Y1: the pin spacing is not in the folder", name="y1-pins.txt"):
        document = os.path.join(self.root, name)
        fx.write(document, "Pin spacing: 2.54 mm\n")
        status, text = fx.run_folder(fx.add_document_argv(self.folder, document, "manufacturer datasheet", item, why))
        self.assertEqual(status, 0, text)


NOT_BEARING = "bears on no critical net"
