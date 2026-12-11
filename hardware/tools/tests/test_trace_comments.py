#!/usr/bin/env python3
"""The trace-comment check of the review tooling's tests, over synthetic test files and a synthetic requirement graph.

The check reads the graph's files and no engine, so the tests build a small graph of generic criteria in a temporary folder and
judge made-up test files against it; one test judges the delivered files against the repository's own graph.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import trace_comments  # noqa: E402

CURRENT = "Over a synthetic input, the tool refuses a stale input and names it.\n\nOut of scope: nothing."


UNIT_READS = {
    "paths": [
        "specs/",
        "hardware/tools/tests/*",
    ],
    "tools": [
        "python",
    ],
}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def slurp(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class Case(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="trace-comments-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.specs = os.path.join(self.root, "specs")
        self.criterion("SOL-TEST-001.C1", CURRENT)
        self.criterion("SOL-TEST-001.C2", "A second synthetic criterion.", status="deprecated")
        self.criterion("SOL-TEST-001.C3", "A third synthetic criterion.", status="superseded")

    def criterion(self, identifier, text, status="active"):
        body = "\n".join("  " + line if line else "" for line in text.split("\n"))
        write(os.path.join(self.specs, "requirements", identifier + ".req.yaml"),
              f"id: {identifier}\ntype: criterion\nstatus: {status}\ntext: |-\n{body}\nlinks: []\n")

    def make_file(self, body, name="test_synthetic.py"):
        path = os.path.join(self.root, "tests", name)
        write(path, body)
        return path

    def run_cli(self, *argv):
        out = io.StringIO()
        status = trace_comments.main(list(argv) + ["--specs", self.specs], out=out)
        return status, out.getvalue()


class TheCheck(Case):
    def test_an_abbreviated_text_an_older_text_and_an_unknown_criterion_each_fail_naming_the_file_the_test_and_the_criterion(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        path = self.make_file(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_abbreviated(self):\n        # SOL-TEST-001.C1: Over a synthetic input, the tool refuses\n        pass\n\n"
            "    def test_older(self):\n        # SOL-TEST-001.C1: Over a synthetic input, the tool refuses a stale input.\n        pass\n\n"
            "    def test_unknown(self):\n        # SOL-TEST-009.C1: Over a synthetic input, the tool refuses a stale input and names it.\n        pass\n")
        problems = trace_comments.check([path], self.specs)
        self.assertEqual(len(problems), 3, problems)
        for test, identifier, words in (("test_abbreviated", "SOL-TEST-001.C1", "not the criterion's current text"),
                                         ("test_older", "SOL-TEST-001.C1", "not the criterion's current text"),
                                         ("test_unknown", "SOL-TEST-009.C1", "holds no such criterion")):
            line = next(line for line in problems if f"| {test} |" in line)
            self.assertIn("test_synthetic.py", line)
            self.assertIn(f"| {identifier} |", line)
            self.assertIn(words, line)
        status, text = self.run_cli("check", path)
        self.assertEqual(status, 1, text)
        self.assertEqual([line for line in text.splitlines() if line.startswith("FAIL")], problems)
        self.assertIn("RESULT | FAIL", text)

    def test_a_deprecated_or_a_superseded_criterion_fails_like_a_missing_one(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        path = self.make_file(
            "def test_deprecated():\n    # SOL-TEST-001.C2: A second synthetic criterion.\n    pass\n\n\n"
            "def test_superseded():\n    # SOL-TEST-001.C3: A third synthetic criterion.\n    pass\n")
        problems = trace_comments.check([path], self.specs)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("the criterion is deprecated, not active", problems[0])
        self.assertIn("| test_deprecated | SOL-TEST-001.C2 |", problems[0])
        self.assertIn("the criterion is superseded, not active", problems[1])

    def test_a_comment_with_the_current_text_passes_whatever_its_white_space_and_a_line_that_is_no_trace_comment_is_ignored(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        path = self.make_file(
            "def test_current():\n    # SOL-TEST-001.C1: Over a synthetic input,   the tool refuses a stale input and names it. Out of scope: nothing.\n"
            "    # a remark that cites SOL-TEST-001.C1: nothing\n    x = 'SOL-TEST-001.C1: not a comment'\n")
        self.assertEqual(trace_comments.check([path], self.specs), [])
        status, text = self.run_cli("check", path)
        self.assertEqual(status, 0, text)
        self.assertIn("RESULT | PASS", text)

    def test_a_comment_in_a_nested_function_or_outside_any_function_is_named_by_where_it_stands(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        path = self.make_file(
            "# SOL-TEST-001.C1: stale at module level\n\ndef test_outer():\n    # SOL-TEST-001.C1: stale in the outer test\n"
            "    def helper():\n        # SOL-TEST-001.C1: stale in the helper\n        pass\n    return helper\n")
        names = sorted(line.split(" | ")[2] for line in trace_comments.check([path], self.specs))
        self.assertEqual(names, ["<module>", "helper", "test_outer"])

    def test_the_default_files_are_the_review_tooling_tests_and_no_others(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        folder = os.path.join(self.root, "tests")
        names = ["test_review_caller_layout.py", "test_review_folder.py", "test_layout_review_proof.py", "test_review_kit_merge.py",
                 "test_review_callers_budget.py", "test_review_caller_critical_routing.py", "test_trace_comments.py"]
        for name in names:
            write(os.path.join(folder, name), "")
        held = [os.path.basename(path) for path in trace_comments.default_files(folder)]
        self.assertEqual(sorted(held), sorted(["test_review_caller_layout.py", "test_review_folder.py", "test_layout_review_proof.py",
                                               "test_review_kit_merge.py"]))

    def test_the_files_as_delivered_pass_over_the_repositorys_graph(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        files = trace_comments.default_files()
        self.assertTrue(any(path.endswith("test_review_caller_layout.py") for path in files))
        self.assertTrue(any(os.path.basename(path).startswith("test_review_kit_") for path in files))
        self.assertEqual(trace_comments.check(files), [])


class TheWrite(Case):
    def test_write_rewrites_a_stale_comment_to_the_full_text_on_one_line_and_leaves_the_rest_of_the_file_alone(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        body = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                "        # SOL-TEST-001.C1: Over a synthetic input, the tool refuses\n        self.assertTrue(True)\n")
        path = self.make_file(body)
        status, text = self.run_cli("write", path)
        self.assertEqual(status, 0, text)
        self.assertEqual(slurp(path), body.replace("Over a synthetic input, the tool refuses", " ".join(CURRENT.split())))
        self.assertEqual(trace_comments.check([path], self.specs), [])
        status, text = self.run_cli("check", path)
        self.assertEqual(status, 0, text)

    def test_write_names_a_comment_it_cannot_rewrite_and_leaves_it(self):
        # SOL-REVIEW-TRACE-COMMENTS-CARRY-CURRENT-TEXT.C1: Over the test files test_review_caller_layout.py, test_review_folder.py, test_layout_review_proof.py and test_review_kit_*.py, every trace comment citing a criterion carries the text of that criterion as the requirement graph's file for it holds it now, compared with whitespace collapsed, whichever solution the criterion belongs to, and the check fails, naming the file, test and criterion, on a synthetic test file whose comment holds an abbreviated text, an older text, or a criterion id that does not exist or names a deprecated or superseded criterion. Over the same synthetic file, the write mode rewrites the stale comment to the criterion's full text on one line, changes no other line of the file, leaves a comment whose criterion does not exist or is not active unrewritten and names it, and the check passes on the file it rewrote. The check reads the graph's files and needs no requirement engine. The check is a test of the board tooling's test set, so it runs in the nightly and in every build round that runs the board tier. It passes over the files as delivered. Out of scope: test files outside that set.
        body = "def test_a():\n    # SOL-TEST-009.C1: gone\n    # SOL-TEST-001.C2: old\n    pass\n"
        path = self.make_file(body)
        rewritten, remaining = trace_comments.write([path], self.specs)
        self.assertEqual(rewritten, 0)
        self.assertEqual(len(remaining), 2, remaining)
        self.assertEqual(slurp(path), body)
        self.assertEqual(self.run_cli("write", path)[0], 1)


if __name__ == "__main__":
    unittest.main()
