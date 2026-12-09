"""The stub agent, the command runner, the synthetic review folder and the results the layout review caller's tests are driven on."""

from __future__ import annotations

import io
import json
import os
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
import review_caller_layout  # noqa: E402
from review_kit import caller as kit_caller  # noqa: E402
from review_kit import catalogue, command, costmodel, merge, messages, planner  # noqa: E402
from review_kit import executor as ex  # noqa: E402

PLAN_ENTRY = review_caller_layout.PLAN_ENTRY


ITEMS = {"area-FLOOR": ["FLOOR-1", "FLOOR-2"], "area-GROUND": ["GROUND-1"], "area-CLOCK": ["CLOCK-1"]}


#: The model the review runs on, whose declared window the budget is a fraction of.
REVIEW_MODEL = "claude-sonnet-5-5"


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
tables = {"Verdicts": [], "Plan and free pass": [], "Findings": []}
round_number = scenario.get("round", 1)
for unit, body in re.findall(r"Your unit: (\\S+)\\n(.*?)(?=Your unit: |\\Z)", text, re.S):
    found = 0
    for item in re.findall(r"^- ([A-Z]+-\\d+)$", body, re.M):
        verdict = scenario.get("model_verdicts", {}).get(model, {}).get(item) or scenario.get("verdicts", {}).get(item, "pass")
        why = scenario.get("why", {}).get(item, "Judged on the views.")
        if verdict == "fail":
            found += 1
            why = scenario.get("why", {}).get(item, f"finding {round_number}.{found}")
            tables["Findings"].append({"Finding": found, "Item": item, "Raised by": item, "Severity": "function",
                                       "What and where": f"layer-F.Cu at ({found}, {found}): off its place", "Rule": "no",
                                       "Added as": "", "Planning shortfall": "—", "Closed by": ""})
        tables["Verdicts"].append({"Item": item, "Kind": "judgement", "Severity": "function", "Verdict": verdict,
                                   "Rests on": "layer-F.Cu", "Why": why})
    tables["Findings"] += scenario.get("findings", {}).get(unit, [])
    if unit == "plan-and-free-pass":
        verdict = scenario.get("verdicts", {}).get("PLAN-AND-FREE-PASS", "pass")
        tables["Verdicts"].append({"Item": "PLAN-AND-FREE-PASS", "Kind": "comparison", "Severity": "—", "Verdict": verdict,
                                   "Rests on": "the plan", "Why": scenario.get("why", {}).get("PLAN-AND-FREE-PASS", "Compared.")})
        tables["Plan and free pass"] += [{"Note": note} for note in scenario.get("notes", ["Compared the plan with the layout."])]
sys.stdout.write(ex.stream_text(session_id, text="done", structured={"tables": tables}, cost=0.03, api_ms=300, turns=1,
                                read=1000, write=200, generated=50, tools=report.get("tools", tools), model=model,
                                cwd=report.get("cwd", os.getcwd()), mcp_servers=report.get("mcp_servers", ())))
'''


def verdict(item, outcome="pass", why="Judged on the views.", rests="layer-F.Cu", kind="judgement"):
    return {"Item": item, "Kind": kind, "Severity": "function", "Verdict": outcome, "Rests on": rests, "Why": why}


def finding(number, item, what="layer-F.Cu at (10, 10): a part is off its place", raised=None):
    return {"Finding": number, "Item": item, "Raised by": raised or item, "Severity": "function", "What and where": what,
            "Rule": "no", "Added as": "", "Planning shortfall": "—", "Closed by": ""}


def note(text):
    return {"Note": text}


def results(items=ITEMS, plan_notes=("Compared every region with the plan; the free pass found nothing else.",), **extra):
    """A synthetic result for every unit of a full round with no board items: every item passes."""
    found = {unit: {"Verdicts": [verdict(item) for item in ids]} for unit, ids in items.items()}
    found["plan-and-free-pass"] = {"Verdicts": [verdict(PLAN_ENTRY, kind="comparison")],
                                   "Plan and free pass": [note(text) for text in plan_notes]}
    for unit, tables in extra.items():
        found[unit.replace("_", "-")] = tables
    return found


#: The couplings the synthetic catalogue is planned with: its areas are not the real ones, so the pairs are the test's own.
SYNTHETIC_COUPLED = (("FLOOR", "GROUND"), ("CLOCK", "FLOOR"))


real_load = kit_caller.load


def load_with_synthetic_couplings(name, folder):
    """The caller as the kit loads it, its couplings those of the synthetic catalogue."""
    loaded = real_load(name, folder)
    loaded.module.COUPLED = SYNTHETIC_COUPLED
    return loaded


class Folder(unittest.TestCase):
    """A review folder the folder command wrote from a synthetic repository, in a temporary folder."""

    own = fx.OWN_NONE
    narrow = False
    number = 1
    method = fx.METHOD

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="layout-caller-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = self.write_folder(self.root)
        patched = mock.patch.object(kit_caller, "load", load_with_synthetic_couplings)
        patched.start()
        self.addCleanup(patched.stop)

    def write_folder(self, root, number=None, narrow=None, own=None, method=None, extra=None):
        repo = fx.make_repo(root, own if own is not None else self.own, method=method or self.method)
        inputs = fx.make_views(root)
        out = os.path.join(root, "review-folder")
        narrow = self.narrow if narrow is None else narrow
        status, text = fx.run_folder(fx.folder_argv(repo, out, inputs, number or self.number, "narrow" if narrow else "full",
                                                    extra=(fx.NARROW if narrow else []) + list(extra or ())))
        self.assertEqual(status, 0, text)
        return out

    def refused(self, call, *words):
        with self.assertRaises(merge.Refused) as caught:
            call()
        text = "; ".join(caught.exception.causes)
        for word in words:
            self.assertIn(word, text)
        return text

    def add_document(self, item="CLOCK-1", why="needs the datasheet of Y1: the pin spacing is not in the folder", name="vo-pins.txt",
                     source="manufacturer datasheet, package drawing", folder=None):
        document = os.path.join(self.root, name)
        fx.write(document, "Pin spacing: 2.54 mm\n")
        status, text = fx.run_folder(fx.add_document_argv(folder or self.folder, document, source, item, why))
        self.assertEqual(status, 0, text)

    def copy_of(self, name="broken"):
        folder = os.path.join(self.root, name)
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(self.folder, folder)
        return folder


class Command:
    """The kit's command run on a review folder with the layout caller, the stub playing the agent command line."""

    def __init__(self, case: Folder, folder: str = None, out: str = "out"):
        self.case, self.folder = case, folder or case.folder
        self.out = os.path.join(case.root, out)
        self.log = os.path.join(case.root, "agent.log")
        self.scenario_path = os.path.join(case.root, "scenario.json")
        self.program = os.path.join(case.root, "agent")
        fx.write(self.program, STUB.replace("PYTHON", sys.executable, 1).replace("TOOLS", repr(TOOLS)))
        os.chmod(self.program, os.stat(self.program).st_mode | stat.S_IXUSR)
        patcher = mock.patch.dict(os.environ, {ex.AGENT_ENV: self.program, "STUB_SCENARIO": self.scenario_path, "STUB_LOG": self.log})
        patcher.start()
        case.addCleanup(patcher.stop)

    def scenario(self, **values):
        fx.write(self.scenario_path, json.dumps(values))

    def go(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        model = [] if "--model" in extra else ["--model", REVIEW_MODEL]
        status = command.main(["--caller", "layout", "--callers", TOOLS, "--review", self.folder, "--out", self.out] + model + list(extra),
                              out, err, repo=os.path.join(self.case.root, "no-repository"))
        return status, out.getvalue(), err.getvalue()

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
