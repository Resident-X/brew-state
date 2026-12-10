#!/usr/bin/env python3
"""No amended figure of the earlier signal study reappears in a live file of the repository.

`hardware/sunbeam-em7000/main-board/signal-study/citers.md` lists every place that restated a figure of the earlier study,
found by figure, and the exact text each amended place held. This test reads that record: every old text it lists as
amended must stand in no tracked file outside the dated records it names. The comparison folds the forms a writer uses
for the same figure (u or µ for micro, a hyphen or an en or em dash, x or × for a ratio, any run of white space), so a
figure retyped in another form is still found. A synthetic repository shows the test fails on a reintroduced figure.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
CITERS = "hardware/sunbeam-em7000/main-board/signal-study/citers.md"

AMENDED_HEADING = "## Amended"
DATED_HEADING = "## Dated records"
ALWAYS_EXEMPT = ("specs/",)


UNIT_READS = {
    "paths": [
        "*",
        ".claude/skills/repo-board-design/SKILL.md",
        ".claude/skills/start-work/SKILL.md",
        ".githooks/pre-push",
        ".github/workflows/*",
        ".staircase/*",
        "docs/*",
        "docs/staging-from-wall-board-session/*",
        "docs/staging-from-wall-board-session/brew-state-artifact/*",
        "docs/staging-from-wall-board-session/wall-board-layout-scripts/*",
        "docs/sunbeam-em7000/*",
        "docs/sunbeam-em7000/controller-design/*",
        "docs/sunbeam-em7000/controller-design/_carry-forward/*",
        "docs/sunbeam-em7000/photos/*",
        "docs/sunbeam-em7000/tables/*",
        "docs/sunbeam-em7000/templates/*",
        "firmware/*",
        "firmware/boards/*",
        "firmware/emulation/README.md",
        "firmware/emulation/peripherals/*",
        "firmware/emulation/platform/brew_state_stm32h743.repl.in",
        "firmware/emulation/scripts/*",
        "firmware/emulation/tests/*",
        "firmware/emulation/tools/*",
        "firmware/include/*",
        "firmware/params/*",
        "firmware/src/app/native/*",
        "firmware/src/app/stm32/*",
        "firmware/src/control/*",
        "firmware/src/delivery/*",
        "firmware/src/estimator/*",
        "firmware/src/hw/common/*",
        "firmware/src/hw/sim/*",
        "firmware/src/hw/stm32/*",
        "firmware/src/hw/stm32_actuation_incomplete/hw_stm32_actuation_incomplete.c",
        "firmware/src/panel/*",
        "firmware/src/plant/boiler/*",
        "firmware/src/plant/common/*",
        "firmware/src/plant/correction_read_only_fixture/*",
        "firmware/src/plant/fixture/*",
        "firmware/src/plant/flow_fixture/*",
        "firmware/src/plant/outlet_only_fixture/*",
        "firmware/src/plant/thermoblock/*",
        "firmware/src/plant/write_discarding_fixture/*",
        "firmware/test/test_control/test_control.c",
        "firmware/test/test_control_flow_fixture/test_control_flow_fixture.c",
        "firmware/test/test_control_narrow/test_control_narrow.c",
        "firmware/test/test_converter_scaling/test_converter_scaling.c",
        "firmware/test/test_estimator/test_estimator.c",
        "firmware/test/test_estimator_correction_read_only_fixture/test_estimator_correction_read_only_fixture.c",
        "firmware/test/test_estimator_outlet_only_fixture/test_estimator_outlet_only_fixture.c",
        "firmware/test/test_estimator_write_discarding_fixture/test_estimator_write_discarding_fixture.c",
        "firmware/test/test_host_report/test_host_report.c",
        "firmware/test/test_indication/test_indication.c",
        "firmware/test/test_mains_calibration/test_mains_calibration.c",
        "firmware/test/test_plant/test_plant.c",
        "firmware/test/test_plant_boiler/test_plant_boiler.c",
        "firmware/test/test_plant_narrow/test_plant_narrow.c",
        "firmware/test/test_steam_control/test_steam_control.c",
        "firmware/test/test_switch_on/test_switch_on.c",
        "firmware/tools/*",
        "firmware/tools/record_tests/test_real_machine_record.py",
        "firmware/tools/seeded/indication_entries_alike.declaration",
        "firmware/tools/tests/*",
        "hardware/README.md",
        "hardware/proof/circuit-review-proof/*",
        "hardware/proof/gate-proof/*",
        "hardware/proof/gate-proof/proof.pretty/*",
        "hardware/proof/manufacturer-limits.yaml",
        "hardware/proof/method-proof/*",
        "hardware/proof/method-proof/circuit-proof/*",
        "hardware/proof/method-proof/method-proof.pretty/TestPoint_Pad_D1.0mm.kicad_mod",
        "hardware/proof/record-keys-proof/*",
        "hardware/proof/record-keys-proof/proof.pretty/*",
        "hardware/proof/review-proof/*",
        "hardware/proof/review-proof/review-proof.pretty/QFN-20-1EP_4x4mm_P0.5mm_EP2.6x2.6mm.kicad_mod",
        "hardware/sunbeam-em7000/*",
        "hardware/sunbeam-em7000/heater-wall-board/*",
        "hardware/sunbeam-em7000/heater-wall-board/Connector_heater-wall-board.pretty/JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical_EdgeSilk.kicad_mod",
        "hardware/sunbeam-em7000/heater-wall-board/case/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/board-model/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/out/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/renders/directions/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/renders/lit/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/slice/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/tests/*",
        "hardware/sunbeam-em7000/heater-wall-board/circuit-proof/*",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.pretty/*",
        "hardware/sunbeam-em7000/heater-wall-board/sheets/*",
        "hardware/sunbeam-em7000/heater-wall-board/spec-tools/*",
        "hardware/sunbeam-em7000/main-board/*",
        "hardware/sunbeam-em7000/main-board/bring-up/*",
        "hardware/sunbeam-em7000/main-board/circuit-proof/*",
        "hardware/sunbeam-em7000/main-board/circuit-proof/rejected-single-inverter/*",
        "hardware/sunbeam-em7000/main-board/layout-chain/*",
        "hardware/sunbeam-em7000/main-board/main-board.pretty/*",
        "hardware/sunbeam-em7000/main-board/sheets/*",
        "hardware/sunbeam-em7000/main-board/signal-study/*",
        "hardware/sunbeam-em7000/main-board/signal-study/decks/*",
        "hardware/sunbeam-em7000/main-board/signal-study/fd/cap2d.c",
        "hardware/sunbeam-em7000/main-board/spec-tools/*",
        "hardware/tools/*",
        "hardware/tools/review_kit/*",
        "hardware/tools/tests/*",
        "hardware/tools/tests/fixtures/board_check_kicad_test_ids.txt",
        "hardware/tools/tests/fixtures/divided_test_ids/*",
        "hardware/tools/tests/fixtures/review_answers/answers.json",
        "hardware/tools/tests/fixtures/review_baselines/*",
        "hardware/tools/tests/fixtures/review_streams/*",
        "hardware/tools/tests/fixtures/review_streams/layout_run/*",
        "hardware/tools/tests/fixtures/review_streams/probes/*",
        "hardware/tools/tests/fixtures/review_streams/validation/*",
        "thoughts/*",
        "twin/*",
        "twin/bridge/*",
        "twin/model/*",
        "twin/model/tests/*",
        "twin/web/*",
        "twin/web/test/*",
        "firmware/tools/unit_observe_hook/sitecustomize.py",
        "hardware/cad-environment.txt",
    ],
    "products": [
        "unit-declarations",
    ],
    "tools": [
        "git",
        "python",
    ],
}


def fold(text: str) -> str:
    """The text with the forms of one figure made equal: micro sign, dashes, multiplication sign and white space."""
    text = text.replace("µ", "u").replace("μ", "u").replace("–", "-").replace("—", "-").replace("×", "x")
    return re.sub(r"\s+", " ", text)


def section(record: str, heading: str) -> str:
    start = record.find(heading)
    if start < 0:
        raise ValueError(f"the citers record has no section headed {heading!r}")
    following = record.find("\n## ", start + len(heading))
    return record[start:following if following >= 0 else len(record)]


def amended_literals(record: str) -> list:
    """Every old text the record's amended table lists, unescaped, in table order."""
    literals = []
    for line in section(record, AMENDED_HEADING).splitlines():
        if not line.startswith("| `") and not line.startswith("| "):
            continue
        cells = re.split(r"(?<!\\)\|", line)
        if len(cells) < 4 or cells[1].strip() in ("File:line", "---") or set(cells[1].strip()) <= {"-"}:
            continue
        literals += [m.replace("\\|", "|") for m in re.findall(r"`((?:[^`\\]|\\.)+)`", cells[2])]
    if not literals:
        raise ValueError("the citers record's amended table lists no old text")
    return literals


def dated_paths(record: str) -> list:
    return re.findall(r"^- `([^`]+)`", section(record, DATED_HEADING), flags=re.M)


def stale_citers(root: str, files: list, record_path: str) -> list:
    """(file, line number, old text) for each amended old text standing in a live file."""
    with open(os.path.join(root, record_path), encoding="utf-8") as handle:
        record = handle.read()
    literals = [(old, fold(old)) for old in amended_literals(record)]
    exempt = tuple(dated_paths(record)) + ALWAYS_EXEMPT
    found = []
    for path in files:
        if path == record_path or path.startswith(exempt):
            continue
        try:
            with open(os.path.join(root, path), encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(lines, 1):
            folded = fold(line)
            found += [(path, number, old) for old, key in literals if key in folded]
    return found


RECORD = """# Citers

## Amended (a)

| File:line | Old | New | Amended in |
|---|---|---|---|
| `doc/live.md:3` | `pickup 7.7 / 8.8 uV` ; `TST margin 9.1-9.9x` | new | this change |
| `doc/table.md:1` | `\\| Yes \\| TS9 as Q2 \\|` | new | this change |

## Dated records (b), left as written

- `doc/review.md`
- `records/`

## Every hit
"""


class SyntheticRepository:
    def __init__(self, files: dict):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name
        self.files = dict(files)
        self.files.setdefault("citers.md", RECORD)
        for path, text in self.files.items():
            full = os.path.join(self.root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as handle:
                handle.write(text)

    def stale(self):
        return stale_citers(self.root, sorted(self.files), "citers.md")

    def close(self):
        self.dir.cleanup()


class StaleCitersTest(unittest.TestCase):
    def repository(self, files):
        repository = SyntheticRepository(files)
        self.addCleanup(repository.close)
        return repository

    def test_a_reintroduced_old_figure_in_a_live_file_fails_naming_file_line_and_figure(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        repository = self.repository({"doc/live.md": "intro\n\nTS9: pickup 7.7 / 8.8 uV vs the step\n",
                                      "doc/other.md": "nothing here\n"})
        self.assertEqual([("doc/live.md", 3, "pickup 7.7 / 8.8 uV")], repository.stale())

    def test_the_same_figure_in_another_written_form_is_still_found(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        repository = self.repository({"a.md": "pickup 7.7 /  8.8 \u00b5V\n", "b.yaml": "x: TST margin 9.1\u20139.9\u00d7\n",
                                      "c.md": "| P | Yes | TS9 as Q2 | open |\n"})
        self.assertEqual([("a.md", 1, "pickup 7.7 / 8.8 uV"), ("b.yaml", 1, "TST margin 9.1-9.9x"),
                          ("c.md", 1, "| Yes | TS9 as Q2 |")], repository.stale())

    def test_a_dated_record_and_the_citers_record_itself_may_keep_the_old_figure(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        repository = self.repository({"doc/review.md": "round 3: pickup 7.7 / 8.8 uV\n",
                                      "records/2026/sign-off.md": "TST margin 9.1-9.9x\n",
                                      "specs/.events/log.jsonl": "pickup 7.7 / 8.8 uV\n",
                                      "doc/live.md": "crosstalk 10.3 to 15.5 uV\n"})
        self.assertEqual([], repository.stale())

    def test_a_record_with_no_amended_text_or_no_dated_section_is_refused(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        empty_table = RECORD.split("| `doc/live.md:3`")[0] + "\n## Dated records\n\n- `doc/review.md`\n"
        for name, record in (("empty table", empty_table), ("no dated section", RECORD.split("## Dated records")[0])):
            with self.subTest(name):
                repository = self.repository({"citers.md": record, "doc/live.md": "pickup 7.7 / 8.8 uV\n"})
                with self.assertRaises(ValueError):
                    repository.stale()

    def test_no_amended_figure_of_the_earlier_study_stands_in_a_live_file_of_this_repository(self):
        # SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED.C2: Each limit or figure a live graph node or repository file takes from the signal study, including the firmware's SPI3 limits and the bring-up readings' limits, agrees with the redone study's figures for the ordered board, or the node or file stating it has been amended, or its criterion superseded, to agree; and a limit that changed is carried to the firmware or the board by a leaf that holds the order. Left as written, and outside this agreement: the nodes of finished solutions and their evidence, and dated records (review records, sign-off records and change lists), each of which states what stood when it was written.
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPOSITORY, capture_output=True, text=True)
        self.assertEqual(0, listed.returncode, listed.stderr)
        files = [p for p in listed.stdout.split("\0") if p and os.path.isfile(os.path.join(REPOSITORY, p))]
        self.assertIn(CITERS, files)
        with open(os.path.join(REPOSITORY, CITERS), encoding="utf-8") as handle:
            self.assertGreaterEqual(len(amended_literals(handle.read())), 40)
        self.assertEqual([], stale_citers(REPOSITORY, files, CITERS))


if __name__ == "__main__":
    unittest.main()
