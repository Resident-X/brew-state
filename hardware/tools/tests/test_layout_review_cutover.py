"""The scan of the hardware and documentation folders for the retired fan-out driver, and the notes and task definitions held to the layout review caller's cutover."""

from __future__ import annotations

import os
import re
import sys
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import layout_review_proof as lrp  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


UNIT_READS = {
    "paths": [
        "hardware/",
        "docs/",
        "Taskfile.yml",
        "taskfiles/",
    ],
    "tools": [
        "python",
    ],
}


class TheCutover(unittest.TestCase):
    RETIRED = re.compile(r"review_fan_out|review_agent_tap|SETUP_RULE|SETUP-READ-COMPLETE|hw:review-fan-out|REVIEW_FAN_OUT")
    #: The recorded streams kept as the kit's evidence, which hold the retired setup token as the rejected examples.
    EVIDENCE = os.path.join("hardware", "tools", "tests", "fixtures", "review_streams")

    def hits(self):
        found = []
        here = os.path.abspath(__file__)
        for root in (os.path.join(REPO, "hardware"), os.path.join(REPO, "docs"), os.path.join(REPO, "Taskfile.yml"),
                     os.path.join(REPO, "taskfiles")):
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
        with open(os.path.join(REPO, "taskfiles", "hardware.yml"), encoding="utf-8") as handle:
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
