"""What the casting-peak suites read of the committed record, shared by the suite that
runs the analysis and the suite that holds the figures record to the record."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EMULATION_DIR = os.path.abspath(os.path.join(HERE, ".."))

sys.path.insert(0, os.path.join(EMULATION_DIR, "tools"))

import run_casting_peak as casting  # noqa: E402


def text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def committed_record():
    return text(casting.REPORT_PATH)
