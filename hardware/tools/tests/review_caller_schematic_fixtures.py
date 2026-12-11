"""The stub agent, the synthetic review folder and the results the schematic review caller's tests are driven on."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import schematic_fixtures as sfx  # noqa: E402
from review_kit import command, merge, messages, planner  # noqa: E402

GRANT = "Read,Glob,Grep,WebFetch"


SMALL = "claude-haiku-5-5"


UNITS = {"area-PINV": ["PINV-1", "PINV-2"], "area-STRAP": ["STRAP-1"], "area-DERATE": ["DERATE-1", "DERATE-2"],
         "free-pass": ["FREE-PASS"]}


#: What each item of the synthetic catalogue selects on the synthetic schematic: PINV-1 every net, DERATE-1 every part and DERATE-2
#: every sheet; the others select nothing.
SELECTS = {"PINV-1": sfx.NETS, "DERATE-1": sfx.PARTS, "DERATE-2": sfx.SHEETS}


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
found = 0
for unit, body in re.findall(r"Your unit: (\\S+)\\n(.*?)(?=Your unit: |\\Z)", text, re.S):
    for item in re.findall(r"^- ([A-Z]+-\\d+|FREE-PASS)$", body, re.M):
        cells = scenario.get("pairs", {}).get(item, ["none"])
        for cell in cells:
            verdict = (scenario.get("model_verdicts", {}).get(model, {}).get(item + "|" + cell)
                       or scenario.get("verdicts", {}).get(item + "|" + cell) or scenario.get("verdicts", {}).get(item)
                       or ("not applicable" if cell == "none" and item != "FREE-PASS" else "pass"))
            why = scenario.get("why", {}).get(item, "Judged on the schematic.")
            if verdict == "fail":
                found += 1
                why = f"finding 1.{found}"
                tables["Findings"].append({"Finding": found, "Item": item, "Raised by": item, "Severity": "function",
                                           "What and where": f"sheet board, net {cell}: out of its rating", "Closed by": ""})
            tables["Verdicts"].append({"Item": item, "Net or part": cell, "Verdict": verdict, "Rests on": "sheet board, MCU datasheet",
                                       "Why": why})
fetch = scenario.get("fetch") or []
uses = [{"type": "tool_use", "id": "f%d" % number, "name": "WebFetch", "input": {"url": "https://example.invalid/%d" % number}}
        for number in range(len(fetch))] or None
sys.stdout.write(ex.stream_text(session_id, text="done", structured={"tables": tables}, blocks=uses,
                                cost=scenario.get("cost", {}).get(model, 0.03), api_ms=scenario.get("api_ms", {}).get(model, 300), turns=1,
                                read=1000, write=200, generated=50, tools=report.get("tools", tools), model=model,
                                cwd=report.get("cwd", os.getcwd()), mcp_servers=report.get("mcp_servers", ())))
for number, failed in enumerate(fetch):
    sys.stdout.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "f%d" % number, "is_error": bool(failed), "content": "x"}]}}) + "\\n")
'''


def verdict(item, cell, outcome="pass", why="Judged on the schematic.", rests="sheet board, net /IN"):
    return {"Item": item, "Net or part": cell, "Verdict": outcome, "Rests on": rests, "Why": why}


def finding(number, item, what="sheet board, net /IN: a pin above its rating", severity="function", raised=None, closed=""):
    return {"Finding": number, "Item": item, "Raised by": raised or ("free pass" if item == "FREE-PASS" else item),
            "Severity": severity, "What and where": what, "Closed by": closed}


def rows_of(item, cells=None, outcome="pass"):
    """The rows an item gives on what it selects on the synthetic schematic, `none` for an item that selects nothing."""
    cells = SELECTS.get(item, ["none"]) if cells is None else cells
    return [verdict(item, cell, "not applicable" if cell == "none" and item != "FREE-PASS" else outcome,
                    "It does not apply." if cell == "none" else "Judged on the schematic.") for cell in cells]


def results(units=UNITS):
    """A synthetic result for every unit of a round: every item passes on every net, part and sheet it selects."""
    return {unit: {"Verdicts": [row for item in items for row in rows_of(item)], "Findings": []} for unit, items in units.items()}


class Folder(unittest.TestCase):
    """A review folder the folder command wrote from a synthetic repository, in a temporary folder."""

    number = 1
    record = sfx.RECORD

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="schematic-caller-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = sfx.write_review_folder(self.root, self.number, self.record)

    def refused(self, call, *words):
        with self.assertRaises(merge.Refused) as caught:
            call()
        text = "; ".join(caught.exception.causes)
        for word in words:
            self.assertIn(word, text)
        return text

    def path(self, name):
        return os.path.join(self.folder, name)

    def add_document(self, item="STRAP-1", why="needs the datasheet of U1: the strap levels are not in the folder",
                     name="u1-strap.txt", target=None):
        document = os.path.join(self.root, name)
        sfx.write(document, "Strap high: at least 2.0 V\n")
        status, text = sfx.run_folder(sfx.add_document_argv(self.folder, document, "manufacturer datasheet", item, why, target))
        self.assertEqual(status, 0, text)

    def add_view(self, item="STRAP-1", why="needs the sheet Power: its drawing is blurred", name="power-large.svg", target=None):
        view = os.path.join(self.root, name)
        sfx.write(view, "<svg/>")
        status, text = sfx.run_folder(sfx.add_view_argv(self.folder, view, item, why, target))
        self.assertEqual(status, 0, text)
