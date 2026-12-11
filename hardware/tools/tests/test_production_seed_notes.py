"""The ordering step's method, the hardware notes and the task definitions held to what the production seeding command does, with no KiCad export."""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import unittest


TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import production_files  # noqa: E402
import production_seed  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
METHOD = os.path.join(REPO, "docs", "board-design-method.md")
README = os.path.join(REPO, "hardware", "README.md")


UNIT_READS = {
    "paths": [
        ".github/workflows/nightly-verify.yml",
        "Taskfile.yml",
        "docs/board-design-method.md",
        "hardware/README.md",
        "taskfiles/hardware.yml",
    ],
    "tools": [
        "python",
    ],
}


def ordering_section():
    with open(METHOD, encoding="utf-8") as handle:
        found = re.search(r"^## Ordering[ \t]*\n(.*?)(?=^## |\Z)", handle.read(), re.M | re.S)
    return found.group(1) if found else ""


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        status = production_seed.main(argv)
    return status, out.getvalue().splitlines()

SEED_KINDS = ("a part rotated", "polarised part reversed", "first pin turned and a part moved",
              "number replaced", "replaced by another",
              "is missing content", "missing content, shifted and mirrored", "polarised surface-mount diode")


def seed_kinds_in(text):
    squeezed = re.sub(r"\s+", " ", text)
    return [phrase for phrase in SEED_KINDS if phrase in squeezed]


class TheMethodAndTheReadme(unittest.TestCase):
    """SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment."""

    def test_the_ordering_section_follows_the_layout_review_and_the_order_of_sections_names_it(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        with open(METHOD, encoding="utf-8") as handle:
            text = handle.read()
        headings = re.findall(r"(?m)^## (.+)$", text)
        self.assertEqual(headings[headings.index("Layout review") + 1], "Ordering")
        self.assertEqual(headings[headings.index("Ordering") + 1], "Layout review views")
        order = re.search(r"The sections after the tools, up to and including the ([^,]+), are carried out in the order they appear\.", text)
        self.assertIsNotNone(order)
        self.assertEqual(order.group(1), "ordering step")
        self.assertIn("the ordering step then checks the board's production files against the assembler's preview and on rendered layers "
                      "before the board is paid for", text)
        self.assertEqual(len(re.findall(r"(?m)^## Ordering$", text)), 1)

    def test_the_step_names_the_export_commands_the_seeding_command_runs(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        section = ordering_section()
        # The parts list is now written by the repository's own parts-list command, which takes one comment for each
        # catalogue number from the board's catalogue extract; the seeding command's parts list keeps the same columns from kicad-cli, the proof design having
        # no parts specification record to partition by.
        self.assertIn("production_files.py parts-list --schematic <schematic>.kicad_sch", section)
        for template, last in ((production_seed.POSITIONS_COMMAND, "--output"),
                               (production_seed.GERBERS_COMMAND, "--layers"), (production_seed.DRILL_COMMAND, "--output")):
            self.assertIn(" ".join(["kicad-cli"] + template[:template.index(last) + 1]), section)
        layers = production_seed.GERBERS_COMMAND[production_seed.GERBERS_COMMAND.index("--layers") + 1]
        self.assertEqual(layers, f"{production_seed.COPPER},F.Paste,B.Paste,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts")
        self.assertIn('--layers "<each copper layer>,F.Paste,B.Paste,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts"', section)
        self.assertIn("kicad-cli pcb export drill --output <work>/gerbers/ <board>.kicad_pcb", section)

    def test_the_step_and_the_prompt_name_the_footprint_drawings_as_an_input_of_the_rotation_and_first_pin_judgement(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        section = re.sub(r"\s+", " ", ordering_section())
        self.assertIn("hardware/tools/production_files.py footprints --board <board>.kicad_pcb --out <work>/footprints", section)
        self.assertIn("the drawing of every footprint the board carries at rotation 0 with the index that gives the rule for reading "
                      "a rotation against it (`production/footprints/`)", section)
        status, lines = run(["--print-prompt"])
        self.assertEqual(status, 0)
        self.assertIn("production/footprints/", " ".join(lines))

    def test_the_step_has_the_approver_count_the_records_rows_against_the_placement_files(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        squeezed = re.sub(r"\s+", " ", ordering_section())
        self.assertIn("Count the record's part rows against the placement file's rows: a record with fewer rows than the file has parts "
                      "is not complete and blocks the order", squeezed)

    def test_the_step_claims_only_that_the_converted_coordinates_agree_with_the_gerber_files(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        squeezed = re.sub(r"\s+", " ", ordering_section())
        self.assertIn("its origin and rotation are not carried into the placement file", squeezed)
        self.assertIn("the position of the assembler's footprint origin in the Gerber files' frame", squeezed)
        self.assertIn("is what its own preview shows in step 3 and step 4 checks", squeezed)
        self.assertIn("does not test the assembler's own reading of the placement file's coordinates, rotation or bottom-side parts", squeezed)
        self.assertNotIn("the Gerber files it is laid on", squeezed)
        with open(os.path.join(REPO, "hardware", "tools", "production_files.py"), encoding="utf-8") as handle:
            self.assertNotIn("the assembler lays", re.sub(r"\s+", " ", handle.read()))

    def test_the_step_names_the_proof_design_the_command_and_the_stand_in(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        section = ordering_section()
        self.assertIn("`hardware/proof/review-proof`", section)
        self.assertIn("task hw:production-seed -- --seeds <file> --out <folder>", section)
        self.assertIn("task hw:production-seed -- --print-prompt", section)
        self.assertIn("needs an account and an upload that a read-only session cannot hold", section)
        self.assertIn("rendered placement view", section)

    def test_the_ordering_step_compares_every_part_and_has_every_layer_looked_at_with_a_verdict_each(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C2: The method's ordering step has every rendered fabrication layer looked at before ordering
        section = ordering_section()
        for words in ("`production-files-check.md`",
                      "| Part | Position (file / preview) | Rotation (file / preview) | Polarity or first pin (file / preview) | "
                      "Catalogue part (record / parts list) | Verdict | Why |",
                      "| Layer | File | Compared with | Verdict | Why |",
                      "Give every row of the placement file a row in the record's parts table",
                      "A row that is not `matches` blocks the order, as does a layer not `matches`",
                      "or holds a row or layer not judged, is not ready to pay for",
                      "**Missing content**", "**Shifted content**", "**Mirrored content**",
                      "never plot the layers again from the board", "**Position**", "**Rotation**",
                      "**Polarity or first-pin orientation**", "**Catalogue part**",
                      "each copper layer, the front and back mask, the front and back legend, the outline and the drill file"):
            self.assertIn(words, section)

    def test_the_konnect_section_says_the_ordering_step_governs(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C1: The method's ordering step compares every placed part's position, rotation and polarity with the assembler's preview before payment
        with open(METHOD, encoding="utf-8") as handle:
            text = handle.read()
        section = re.search(r"^#### Konnect's skills, and where they conflict with this method[ \t]*\n(.*?)(?=^#### )", text, re.M | re.S).group(1)
        self.assertIn("Konnect's manufacture skill (`kicad-manufacture`)", section)
        self.assertIn("Where the skill's ordering steps differ from the ordering step, the ordering step governs.", section)

    def test_the_readme_describes_the_command_the_gerbonara_install_and_the_nightly_pin(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        with open(README, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("task hw:production-seed -- --seeds <file> --out <folder>", text)
        self.assertIn("task hw:production-seed -- --print-prompt", text)
        self.assertIn("gerbonara==1.6.3", text)
        self.assertIn("GERBONARA_PYTHON", text)
        proof = text[text.index("`hardware/proof/review-proof` proves"):]
        self.assertIn("task hw:production-seed", proof)
        with open(os.path.join(REPO, "taskfiles", "hardware.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        self.assertIn("hw:production-seed:", taskfile)
        self.assertIn('--gerbonara-python "{{.GERBONARA_PYTHON}}"', taskfile)
        self.assertEqual(taskfile.count('GERBONARA_PYTHON: "{{.GERBONARA_PYTHON}}"'), 2, "hw:test and hw:test:round pass it to the tests")
        with open(os.path.join(REPO, ".github", "workflows", "nightly-verify.yml"), encoding="utf-8") as handle:
            workflow = handle.read()
        self.assertIn('GERBONARA_VERSION: "1.6.3"', workflow)
        self.assertIn('-m pip install "gerbonara==${GERBONARA_VERSION}"', workflow)
        self.assertEqual(production_files.GERBONARA, "1.6.3")

    def test_the_seeding_command_is_in_no_gate(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        with open(os.path.join(REPO, "Taskfile.yml"), encoding="utf-8") as handle:
            taskfile = handle.read()
        for gate in re.findall(r"--gate (\S+)", taskfile) + re.findall(r"--(?:board|host|emulation) (\S+)", taskfile):
            self.assertNotEqual(gate, "hw:production-seed")


class TheDocumentsAFollowerReads(unittest.TestCase):
    """SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect."""

    def test_the_method_and_the_readme_say_the_files_are_seeded_without_saying_with_what(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        for path in (METHOD, README):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertEqual(seed_kinds_in(text), [], f"{os.path.basename(path)} lists the seeded defects")
        self.assertIn("seeds them with known defects", ordering_section())
        self.assertIn("seeds known defects into the placement file", open(README, encoding="utf-8").read())

    def test_the_prompt_says_nothing_of_the_seeded_defects(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        self.assertEqual(seed_kinds_in(production_seed.PROMPT), [])

    def test_the_check_for_seeded_kinds_catches_the_lists_it_was_written_against(self):
        # SOL-BOARD-PRODUCTION-FILES-CHECKED-BEFORE-PAYMENT.C3: Following the ordering step blind on seeded production files finds every seeded defect
        listed = ("the seeded placement file, with a part rotated, a polarised part reversed, an integrated circuit's first pin\nturned "
                  "and a part moved; in the parts list, a position's catalogue number replaced by another's; a layer is missing content")
        self.assertEqual(seed_kinds_in(listed), ["a part rotated", "polarised part reversed", "first pin turned and a part moved",
                                                  "number replaced", "replaced by another", "is missing content"])
        self.assertEqual(seed_kinds_in("A part reversed or with its first pin turned differs; so that a part moved across a bound fails"), [])
        self.assertEqual(seed_kinds_in("seeds them with known defects"), [])


if __name__ == "__main__":
    unittest.main()
