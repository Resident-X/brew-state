"""The text the records state beside the main board's 5 V selector JP301 is the text the committed board carries on its silkscreen."""
from __future__ import annotations

import os
import re
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(TOOLS))
BOARD_FOLDER = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
BOARD = os.path.join(BOARD_FOLDER, "main-board.kicad_pcb")
#: The folders searched for a record stating the legend, and the kinds of file that are records.
SEARCHED = (os.path.join(REPO, "hardware"), os.path.join(REPO, "docs"))
RECORD_SUFFIXES = (".md", ".yaml", ".yml", ".txt")
#: The legend's own wording, one pattern for each of its lines and one for the warning it carries.
LEGEND = re.compile(r"1-2 MODULE|2-3 USB ONLY|MAINS OFF")
#: The statement the records make while the board carries no such text.
NONE_STATEMENT = "the board carries no text stating the positions beside JP301"
RECORDS_NAMING_THE_TEXT = (
    "bring-up-provision.md",
    "schematic-spec.yaml",
    os.path.join("sheets", "30-logic-supply.yaml"),
    os.path.join("bring-up", "B.yaml"),
    "circuit-verdicts.md",
)
SILK_TEXT = re.compile(r'\((?:gr_text|fp_text \w+) "([^"]*)"\s*\(at [^)]*\)\s*(?:\(unlocked \w+\)\s*)?\(layer "([FB]\.SilkS)"')


UNIT_READS = {
    "paths": [
        "hardware/",
        "docs/",
    ],
    "tools": [
        "python",
    ],
}


def silk_texts(board_path):
    """Every text the board draws on a silkscreen layer, free or in a footprint."""
    with open(board_path, encoding="utf-8") as handle:
        return [text for text, _ in SILK_TEXT.findall(handle.read())]


def stated_legends(folders):
    """(path, phrase) for every record under `folders` stating a phrase of the legend."""
    found = []
    for folder in folders:
        for where, _, names in os.walk(folder):
            for name in names:
                if not name.endswith(RECORD_SUFFIXES):
                    continue
                path = os.path.join(where, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    found.extend((path, phrase) for phrase in LEGEND.findall(handle.read()))
    return found


def unbacked(folders, board_path):
    """The records stating a legend phrase that no text of the board's silkscreen carries."""
    texts = silk_texts(board_path)
    return sorted({(path, phrase) for path, phrase in stated_legends(folders) if not any(phrase in text for text in texts)})


class TheBoardAndTheRecordsAgreeOnTheTextBesideJP301(unittest.TestCase):
    def test_the_board_draws_its_silkscreen_texts_so_the_reader_finds_them(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C1: The silkscreen of the committed main board beside the 5 V source selector JP301 states its two positions, pins 1 and 2 as the module and pins 2 and 3 as the cable, and which of them is powered from mains, and the pre-order check's silkscreen rules pass on it; or, where the board carries no such text, no record states that it does. Out of scope is any silkscreen other than that beside JP301 and any copper, mask or drill change.
        texts = silk_texts(BOARD)
        self.assertIn("BREW STATE", texts, "the reader misses a text the board certainly carries")
        self.assertGreater(len(texts), 20)

    def test_the_board_carries_no_legend_and_every_record_naming_the_text_says_so(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C1: The silkscreen of the committed main board beside the 5 V source selector JP301 states its two positions, pins 1 and 2 as the module and pins 2 and 3 as the cable, and which of them is powered from mains, and the pre-order check's silkscreen rules pass on it; or, where the board carries no such text, no record states that it does. Out of scope is any silkscreen other than that beside JP301 and any copper, mask or drill change.
        carried = [text for text in silk_texts(BOARD) if LEGEND.search(text) or "MODULE" in text.upper()]
        self.assertEqual([], carried, "the board now draws the legend: the records must state it exactly instead of stating none")
        for name in RECORDS_NAMING_THE_TEXT:
            with open(os.path.join(BOARD_FOLDER, name), encoding="utf-8") as handle:
                self.assertIn(NONE_STATEMENT, handle.read(), f"{name} does not say the board carries no text beside JP301")

    def test_no_record_states_legend_text_the_board_lacks(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.assertEqual([], [(os.path.relpath(path, REPO), phrase) for path, phrase in unbacked(SEARCHED, BOARD)])


class TheSearchFindsARecordStatingTextTheBoardLacks(unittest.TestCase):
    """Synthetic boards and records: the search must catch a stale statement and pass an honest one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, "hardware", "nested")
        os.makedirs(self.folder)
        self.board = os.path.join(self.tmp.name, "board.kicad_pcb")

    def write(self, path, text):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def board_with(self, *texts):
        self.write(self.board, "(kicad_pcb\n" + "".join(
            f'\t(gr_text "{text}"\n\t\t(at 1 2 0)\n\t\t(layer "{layer}")\n\t\t(uuid "x")\n\t)\n' for text, layer in texts) + ")\n")

    def test_a_record_stating_a_legend_the_board_lacks_is_found_in_a_nested_folder(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.board_with(("TITLE", "F.SilkS"))
        record = os.path.join(self.folder, "bring-up.md")
        self.write(record, "Silkscreen beside JP301: 1-2 MODULE (MAINS), 2-3 USB ONLY (MAINS OFF).")
        self.assertEqual([(record, "1-2 MODULE"), (record, "2-3 USB ONLY"), (record, "MAINS OFF")],
                         unbacked([os.path.join(self.tmp.name, "hardware")], self.board))

    def test_a_record_stating_a_legend_the_board_carries_is_not_found(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.board_with(("1-2 MODULE (MAINS)", "F.SilkS"), ("2-3 USB ONLY (MAINS OFF)", "F.SilkS"))
        self.write(os.path.join(self.folder, "bring-up.yaml"), "x: '1-2 MODULE (MAINS), 2-3 USB ONLY (MAINS OFF)'")
        self.assertEqual([], unbacked([os.path.join(self.tmp.name, "hardware")], self.board))

    def test_a_legend_on_a_layer_that_is_not_silkscreen_does_not_back_a_record(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.board_with(("1-2 MODULE (MAINS)", "F.Fab"), ("2-3 USB ONLY (MAINS OFF)", "F.Cu"))
        self.assertEqual([], silk_texts(self.board))
        record = os.path.join(self.folder, "notes.txt")
        self.write(record, "reads 2-3 USB ONLY")
        self.assertEqual([(record, "2-3 USB ONLY")], unbacked([os.path.join(self.tmp.name, "hardware")], self.board))

    def test_a_record_that_does_not_name_the_legend_and_a_file_that_is_not_a_record_are_left_alone(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.board_with(("TITLE", "F.SilkS"))
        self.write(os.path.join(self.folder, "other.md"), "JP301 pin 1 is the module side. The board carries no text stating the positions beside JP301.")
        self.write(os.path.join(self.folder, "script.py"), "MAINS OFF")
        self.assertEqual([], unbacked([os.path.join(self.tmp.name, "hardware")], self.board))

    def test_an_empty_folder_and_an_empty_board_find_nothing(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.write(self.board, "(kicad_pcb)\n")
        self.assertEqual([], unbacked([self.folder], self.board))


if __name__ == "__main__":
    unittest.main()
