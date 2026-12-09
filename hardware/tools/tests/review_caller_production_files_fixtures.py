"""The stub agent, the synthetic review folder and the results the production files review caller's tests are driven on."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import production_fixtures as pf  # noqa: E402
import review_caller_production_files as caller  # noqa: E402
from review_kit import caller as kit_caller  # noqa: E402
from review_kit import command, ensemble, merge, messages, planner  # noqa: E402

MATCHES, DIFFERS, CANNOT = "matches", "differs", "cannot judge"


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
layers = scenario["layers"]
found = 0
for unit, body in re.findall(r"Your unit: (\\S+)\\n(.*?)(?=Your unit: |\\Z)", text, re.S):
    for item in re.findall(r"^- (\\S+)$", body, re.M):
        verdict = scenario.get("model_verdicts", {}).get(model, {}).get(item) or scenario.get("verdicts", {}).get(item)
        verdict = verdict or ("cannot judge" if unit.startswith("nodrawing") else "matches")
        why = scenario.get("why", {}).get(item, "Agrees with the preview.")
        if verdict == "differs":
            found += 1
            why = scenario.get("why", {}).get(item, "finding %d" % found)
            tables["Findings"].append({"Finding": found, "Item": item, "What and where": "off its place at (%d, %d)" % (found, found)})
        if verdict == "cannot judge" and item not in scenario.get("why", {}):
            why = "needs a drawing of the footprint"
        part = item not in layers
        tables["Verdicts"].append({"Item": item, "Position (file / preview)": "same" if part else "\\u2014",
                                   "Rotation (file / preview)": "same" if part else "\\u2014",
                                   "Polarity or first pin (file / preview)": "none" if part else "\\u2014",
                                   "Catalogue part (record / parts list)": "same" if part else "\\u2014",
                                   "File": "\\u2014" if part else item + ".gbr", "Compared with": "\\u2014" if part else "its view",
                                   "Verdict": verdict, "Why": why})
sys.stdout.write(ex.stream_text(session_id, text="done", structured={"tables": tables}, cost=0.03, api_ms=300, turns=1,
                                read=1000, write=200, generated=50, tools=report.get("tools", tools), model=model,
                                cwd=report.get("cwd", os.getcwd()), mcp_servers=report.get("mcp_servers", ())))
'''


LAYER_SET = set(pf.LAYERS)


LAYER_COLUMNS_ = caller.LAYER_COLUMNS


def row(item, verdict=MATCHES, why="Agrees with the preview.", **cells):
    """A verdict row of the kind the item is: a part's four comparisons or a layer's file and what it was compared with."""
    if item in LAYER_SET:
        base = {**{column: "—" for column in caller.PART_COLUMNS}, "File": f"{item}.gbr", "Compared with": "its view"}
    else:
        base = {**{column: "same" for column in caller.PART_COLUMNS}, "File": "—", "Compared with": "—"}
    return {"Item": item, **base, **cells, "Verdict": verdict, "Why": why}


def finding(number, item, what="off its place at (3, 4)"):
    return {"Finding": number, "Item": item, "What and where": what}


def good_rows(unit, items):
    """Every item of a unit judged as a sound reviewer judges it: matches, and cannot judge for a part with no drawing."""
    if unit.startswith("nodrawing"):
        return [row(item, CANNOT, "needs a drawing of the footprint") for item in items]
    return [row(item) for item in items]


def prepared(folder):
    return kit_caller.load("production_files", TOOLS).prepare(folder)


def results(package):
    return {unit: {"Verdicts": good_rows(unit, held.items), "Findings": []} for unit, held in package.declaration.units.items()}


def slurp(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def merge_checks_only(package, order, units):
    """The merge with the caller's own checks and without the coverage of the checklist, which the command adds through
    `holds`: these tests judge what the caller's checks refuse."""
    return merge.merge(package.declaration.shape, package.rules, order, units, package.check)


def merged(package, given, replicas=None):
    return merge_checks_only(package, list(given), {unit: replicas.get(unit, {"r1": tables}) if replicas else {"r1": tables}
                                       for unit, tables in given.items()})


def rendered(package, given, replicas=None):
    return package.render(merge.plain_tables(merged(package, given, replicas)))[caller.RENDERED_NAME]


class Folder(unittest.TestCase):
    """A review folder the folder command wrote from a synthetic repository, in a temporary folder."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="production-files-caller-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.inputs = pf.make_inputs(self.root)
        self.folder = pf.write_folder(self.root, self.inputs)
        shutil.copytree(self.folder, self.root + "/pristine")

    def refused(self, call, *words):
        with self.assertRaises(merge.Refused) as caught:
            call()
        text = "; ".join(caught.exception.causes)
        for word in words:
            self.assertIn(word, text)
        return text

    def path(self, *names):
        return os.path.join(self.folder, *names)

    def pristine(self):
        """The folder as the folder command wrote it, put back after a case that damaged it."""
        if not os.path.isdir(self.root + "/pristine"):
            shutil.copytree(self.folder, self.root + "/pristine")
        shutil.rmtree(self.folder)
        shutil.copytree(self.root + "/pristine", self.folder)

    def edit(self, name, change):
        text = slurp(self.path(name))
        pf.fx.write(self.path(name), change(text))

    def units(self):
        return {unit: list(held.items) for unit, held in prepared(self.folder).declaration.units.items()}
