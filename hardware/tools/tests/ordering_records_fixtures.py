"""The controller pin table and pin allocation records, read for the ordering and firmware drive tests."""

from __future__ import annotations

import os
import re
import sys
import yaml

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

#: What each need is judged by in the pin table's function text.
NEED_PATTERNS = {"timer output": r"TIM\d+_CH\d", "plain output": r"^GPIO output", "plain input": r"^GPIO input", "plain GPIO line": r"^GPIO\b",
                 "converter input": r"ADC", "timer-capture or edge-capable input": r"TIM\d+_CH\d|EXTI",
                 "serial bus pins": r"USART\d_|I2C\d_|SPI\d_|OTG_FS|SWDIO|SWCLK"}


def pin_table():
    found = {}
    with open(os.path.join(MACHINE, "main-board", "controller-pin-table.md"), encoding="utf-8") as handle:
        for line in handle:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) >= 7 and re.match(r"\d+$", cells[0]):
                found[cells[1]] = cells[3]
    return found


def allocation(board: str):
    with open(os.path.join(MACHINE, board, "pin-allocation.yaml"), encoding="utf-8") as handle:
        return yaml.safe_load(handle)["channels"]


MACHINE = os.path.join(os.path.dirname(TOOLS), "sunbeam-em7000")
