"""The stub agent, the caller script and the case base the review kit command's tests are driven on."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from unittest import mock


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import review_kit_fixtures as fx  # noqa: E402
from review_kit import catalogue, command, costmodel, decl, ensemble, messages, planner, scheduler, store  # noqa: E402
from review_kit import executor as ex  # noqa: E402


class Case(unittest.TestCase):
    """A stand-in agent program, a caller, a review folder and an output folder, and the command run over them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.callers = os.path.join(self.base, "callers")
        os.makedirs(self.callers)
        self.review = fx.review_folder(os.path.join(self.base, "review"))
        self.out = os.path.join(self.base, "out")
        self.repo = os.path.join(self.base, "repo")
        os.makedirs(self.repo)
        self.log = os.path.join(self.base, "agent.log")
        self.scenario_path = os.path.join(self.base, "scenario.json")
        self.program = os.path.join(self.base, "agent")
        with open(self.program, "w", encoding="utf-8") as handle:
            handle.write(STUB.replace("PYTHON", sys.executable, 1).replace("TOOLS", repr(TOOLS)))
        os.chmod(self.program, 0o755)
        self.scenario()
        self.write_caller()
        values = {ex.AGENT_ENV: self.program, "STUB_SCENARIO": self.scenario_path, "STUB_LOG": self.log}
        patcher = mock.patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("STUB_RENDER", None)

    def scenario(self, **values):
        with open(self.scenario_path, "w", encoding="utf-8") as handle:
            json.dump(values, handle)

    def write_caller(self, extra="", declaration=None, name="demo"):
        with open(os.path.join(self.callers, f"review_caller_{name}.py"), "w", encoding="utf-8") as handle:
            handle.write(CALLER.format(declaration=json.dumps(declaration or fx.declaration_dict()), extra=textwrap.dedent(extra)))

    def run_command(self, *extra, out=None, review=None, caller="demo", fmt="text", repo=None, skip=()):
        argv = ["--caller", caller, "--callers", self.callers, "--review", review or self.review, "--out", out or self.out]
        argv = [a for a in argv if a not in skip]
        argv += ["--format", fmt] + list(extra)
        stdout, stderr = io.StringIO(), io.StringIO()
        status = command.main(argv, stdout, stderr, repo=repo or self.repo)
        return status, stdout.getvalue(), stderr.getvalue()

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def record(self, out=None):
        return store.read_record(out or self.out)

    def lines(self, text, prefix):
        return [line for line in text.splitlines() if line.startswith(prefix)]

    def refused(self, code, *extra, status=1, stream="out", **kwargs):
        got, out, err = self.run_command(*extra, **kwargs)
        self.assertEqual(got, status, out + err)
        text = out if stream == "out" else err
        cause, action = command.CAUSES[code]
        line = next((line for line in text.splitlines() if line.startswith(("REFUSED", "CANNOT RUN")) and cause in line), None)
        self.assertIsNotNone(line, f"no REFUSED line holds {cause!r}:\n{text}")
        self.assertIn(action, line, "the line says what to do")
        return text


STUB = '''#!PYTHON
import json, os, re, sys, uuid
sys.path.insert(0, TOOLS)

from review_kit import executor as ex
args = sys.argv[1:]
with open(os.environ["STUB_SCENARIO"], encoding="utf-8") as handle:
    scenario = json.load(handle)
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": scenario.get("logged_in", True)}))
    sys.exit(0)
if args == ["--version"]:
    print("9.9.9 (stub)")
    if scenario.get("vanish"):
        os.unlink(sys.argv[0])
    sys.exit(0)
stdin = sys.stdin.read()


def flag(name):
    return args[args.index(name) + 1] if name in args else None


tools = flag("--tools").split(",") + (["StructuredOutput"] if "--json-schema" in args else [])
model = flag("--model") or "stub-model"
resume = flag("--resume")
session_id = "stub-" + uuid.uuid4().hex[:8]
text = " ".join(block.get("text", "") for block in json.loads(stdin)["message"]["content"] if block.get("type") == "text")
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"args": args, "cwd": os.getcwd(), "session": session_id, "resume": resume,
                             "fork": "--fork-session" in args, "model": model, "text": text}) + "\\n")
mcp = [{"name": "extra", "status": "connected"}] if scenario.get("mcp") else []
if resume is None and scenario.get("root_error"):
    sys.stdout.write(ex.stream_text(session_id, text="the service failed", is_error=True, api_error_status=500, tools=tools,
                                    model=model, cwd=os.getcwd()))
    sys.exit(1)
if resume is None:
    stream = ex.stream_text(session_id, text=scenario.get("ack", "ACK"), cost=0.01, api_ms=100, turns=1, read=0, write=1000,
                            generated=2, tools=tools, model=model, cwd=os.getcwd(), mcp_servers=mcp)
    sys.stdout.write(stream)
    sys.exit(0)
if scenario.get("login_lost"):
    sys.stdout.write(ex.stream_text(session_id, text="Not logged in", is_error=True, api_error_status=401, tools=tools,
                                    model=model, cwd=os.getcwd()))
    sys.exit(1)
items = []
for held in re.findall(r"Judge these items of [^\\n]*:\\n((?:- [^\\n]*\\n?)+)", text):
    items += [line[2:] for line in held.splitlines() if line.startswith("- ")]
if any(f"items of {area}:" in text for area in scenario.get("bad_areas", [])):
    structured, said = None, "I found nothing worth tabulating."
else:
    verdicts = scenario.get("verdicts", {})
    rows = [{"Item": item, "Verdict": verdicts.get(item, "pass"), "Note": ""} for item in items]
    found = [{"No": 1 + number, "Item": row["Item"], "Detail": "seen"} for number, row in
             enumerate(r for r in rows if r["Verdict"] == "fail")]
    structured, said = {"tables": {"Verdicts": rows, "Findings": found}}, "done"
sys.stdout.write(ex.stream_text(session_id, text=said, structured=structured, cost=0.03, api_ms=300, turns=1, read=scenario.get("fork_read", 1000),
                                write=200, generated=50, tools=tools, model=model, cwd=os.getcwd()))
'''


CALLER = '''
import json, os
declaration = json.loads({declaration!r})


def checks(tables):
    return [f"item {{row['Item']}} is judged twice" for row in tables["Verdicts"]["rows"]
            if [r["Item"] for r in tables["Verdicts"]["rows"]].count(row["Item"]) > 1]


def render(review_folder, tables):
    names = os.environ.get("STUB_RENDER", "summary.md").split(",")
    body = "\\n".join(f"{{row['Item']}}: {{row['Verdict']}}" for row in tables["Verdicts"]["rows"]) + "\\n"
    return {{name: body for name in names if name}}
{extra}'''
