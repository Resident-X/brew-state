"""The text the records state beside the main board's 5 V selector JP301 is the text the committed board carries on its silkscreen."""
from __future__ import annotations

import math
import os
import re
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_geometry  # noqa: E402
import sexpr  # noqa: E402

REPO = os.path.dirname(os.path.dirname(TOOLS))
BOARD_FOLDER = os.path.join(REPO, "hardware", "sunbeam-em7000", "main-board")
BOARD = os.path.join(BOARD_FOLDER, "main-board.kicad_pcb")
#: The folders searched for a record stating the legend, and the kinds of file that are records.
SEARCHED = (os.path.join(REPO, "hardware"), os.path.join(REPO, "docs"))
RECORD_SUFFIXES = (".md", ".yaml", ".yml", ".txt")
#: The legend's own wording, one pattern for each of its lines and one for the warning it carries.
LEGEND = re.compile(r"1-2 MODULE|2-3 USB ONLY|MAINS OFF")
#: The statement a record makes of a board that carries no text beside the selector.
NONE_STATEMENT = re.compile(r"the board carries no text stating the positions beside JP301", re.IGNORECASE)
#: The statement a record makes of the texts printed beside the selector: the side, then each text with the pin it stands beside.
PRINTED_STATEMENT = re.compile(r"the (back|front) carries (\w+) beside pin (\d) and (\w+) beside pin (\d) of JP301", re.IGNORECASE)
#: Which position powers the board from mains, as every record naming the text states it.
POSITIONS_STATEMENT = "pins 1-2 the module (powered from mains), pins 2-3 the cable only (mains off)"
#: How far from a pin's centre a text's own point may stand and still be read as beside it, mm.
BESIDE = 3.0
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


def printed_beside(board_path, reference="JP301"):
    """{(side, pin): text} for each free silkscreen text whose nearest pad on its own side of the board is a pin of `reference`, within
    BESIDE of it. A text that is the name of a net of the board labels that net's test point and is left out."""
    with open(board_path, encoding="utf-8") as handle:
        layout = sexpr.parse_one(handle.read())
    pads, nets = [], set()
    for footprint in sexpr.children(layout, "footprint"):
        for pad, centre in zip(sexpr.children(footprint, "pad"), board_geometry.pad_centres(footprint)):
            pads.append((board_geometry.reference(footprint), str(pad[1]), {str(layer) for layer in sexpr.child(pad, "layers")[1:]}, centre))
            nets.update(str(net[-1]).rsplit("/", 1)[-1] for net in sexpr.children(pad, "net"))
    found = {}
    for node in sexpr.children(layout, "gr_text"):
        side, copper = {"B.SilkS": ("back", "B.Cu"), "F.SilkS": ("front", "F.Cu")}.get(str(sexpr.child(node, "layer")[1]), (None, None))
        near = [(name, number, centre) for name, number, layers, centre in pads if layers & {"*.Cu", copper}]
        if side is None or not near or str(node[1]) in nets:
            continue
        at = board_geometry.xy(sexpr.child(node, "at"), "a silkscreen text")
        distance, owner, pin = min((math.dist(at, centre), name, number) for name, number, centre in near)
        if owner == reference and distance <= BESIDE:
            found[(side, pin)] = str(node[1])
    return found


def records(folders):
    """(path, text) for every record under `folders`, its line breaks and runs of spaces read as one space."""
    for folder in folders:
        for where, _, names in os.walk(folder):
            for name in names:
                if name.endswith(RECORD_SUFFIXES):
                    path = os.path.join(where, name)
                    with open(path, encoding="utf-8", errors="replace") as handle:
                        yield path, " ".join(handle.read().split())


def stated_legends(folders):
    """(path, phrase) for every record under `folders` stating a phrase of the legend."""
    return [(path, phrase) for path, text in records(folders) for phrase in LEGEND.findall(text)]


def stated_prints(text):
    """Each statement `text` makes of what is printed beside the selector, in the form `printed_beside` gives."""
    return [{(side.lower(), pin_a): text_a, (side.lower(), pin_b): text_b} for side, text_a, pin_a, text_b, pin_b in PRINTED_STATEMENT.findall(text)]


def wrong_prints(folders, board_path):
    """The records whose statement of what is printed beside the selector, or that nothing is, is not what the board prints there."""
    printed = printed_beside(board_path)
    return sorted({path for path, text in records(folders)
                   if (printed and NONE_STATEMENT.search(text)) or any(stated != printed for stated in stated_prints(text))})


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
        self.assertEqual([], carried, "the board now draws the full legend: the records must state it exactly instead of saying it names no mains position")
        printed = printed_beside(BOARD)
        self.assertEqual({("back", "1"): "MOD", ("back", "3"): "USB"}, printed)
        for name in RECORDS_NAMING_THE_TEXT:
            with open(os.path.join(BOARD_FOLDER, name), encoding="utf-8") as handle:
                text = " ".join(handle.read().split())
            self.assertEqual([printed], stated_prints(text), f"{name} does not state what the board prints beside JP301")
            self.assertIn("no text saying which of the two is powered from mains", text, name)
            self.assertIn(POSITIONS_STATEMENT, text, name)
        with open(BOARD, encoding="utf-8") as handle:
            nets = {pad.number: pad.net for pad in board_geometry.pads(sexpr.parse_one(handle.read())) if pad.reference == "JP301"}
        self.assertEqual({"1": "+5V_MOD", "2": "+5V", "3": "USB_VBUS_F"}, {pin: net.rsplit("/", 1)[-1] for pin, net in nets.items()},
                         "the pins no longer carry the module, the rail and the cable the statement gives them")

    def test_no_record_states_legend_text_the_board_lacks(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.assertEqual([], [(os.path.relpath(path, REPO), phrase) for path, phrase in unbacked(SEARCHED, BOARD)])
        self.assertEqual([], [os.path.relpath(path, REPO) for path in wrong_prints(SEARCHED, BOARD)])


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

    def selector_board(self, *texts):
        """A synthetic board with a three-pin JP301 turned a quarter turn, pins at (10, 10), (12.54, 10) and (15.08, 10), and `texts` as (text, layer, x, y)."""
        self.write(self.board, '(kicad_pcb (footprint "H" (layer "F.Cu") (at 10 10 90) (property "Reference" "JP301" (at 0 0 0))'
                   + "".join(f' (pad "{n + 1}" thru_hole circle (at 0 {n * 2.54}) (layers "*.Cu"))' for n in range(3)) + ")"
                   + '(footprint "TP" (layer "B.Cu") (at 12.54 13) (property "Reference" "TP1" (at 0 0 0)) (pad "1" smd circle (at 0 0) (layers "B.Cu") (net "/Sheet/STEP")))'
                   + '(footprint "C" (layer "F.Cu") (at 10 12.5) (property "Reference" "C1" (at 0 0 0)) (pad "1" smd circle (at 0 0) (layers "F.Cu")))'
                   + "".join(f' (gr_text "{text}" (at {x} {y} 0) (layer "{layer}"))' for text, layer, x, y in texts) + ")\n")

    def judged(self, statement):
        record = os.path.join(self.folder, "notes.md")
        self.write(record, statement)
        return wrong_prints([os.path.join(self.tmp.name, "hardware")], self.board) == [record]

    def test_a_statement_of_the_printed_positions_is_held_to_the_pins_the_texts_stand_beside(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.selector_board(("MOD", "B.SilkS", 10, 12), ("USB", "B.SilkS", 15.08, 8), ("FAR", "B.SilkS", 40, 40), ("TP1", "B.SilkS", 12.54, 12), ("STEP", "B.SilkS", 12.54, 11), ("FAB", "F.Fab", 12.54, 10))
        self.assertEqual({("back", "1"): "MOD", ("back", "3"): "USB"}, printed_beside(self.board))
        self.assertFalse(self.judged("The back carries nothing here; the back carries MOD beside pin 1\n   and USB beside pin 3 of JP301."))
        self.assertTrue(self.judged("the back carries USB beside pin 1 and MOD beside pin 3 of JP301"), "the two positions swapped")
        self.assertTrue(self.judged("The back carries USB beside pin 1 and MOD beside pin 3 of JP301"), "the swapped statement opening a sentence")
        self.assertTrue(self.judged("the front carries MOD beside pin 1 and USB beside pin 3 of JP301"), "the wrong side")
        self.assertTrue(self.judged("The board carries no text stating the positions beside JP301."), "a record denying the text the board prints")

    def test_a_board_that_prints_nothing_beside_the_selector_backs_only_the_statement_that_it_prints_none(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.selector_board(("MOD", "B.SilkS", 10, 13.1), ("USB", "F.Fab", 15.08, 8))
        self.assertEqual({}, printed_beside(self.board), "a text beyond the reach of a pin, or off the silkscreen, was read as beside it")
        self.assertFalse(self.judged("the board carries no text stating the positions beside JP301"))
        self.assertTrue(self.judged("the back carries MOD beside pin 1 and USB beside pin 3 of JP301"))

    def test_an_empty_folder_and_an_empty_board_find_nothing(self):
        # SOL-MAIN-BOARD-SILKSCREEN-BESIDE-THE-5-V-SELECTOR-STATES-ITS-POSITIONS-OR-THE-RECORDS-SAY-NONE.C2: Every record of the main board or the machine records that states the text beside JP301 states it exactly as the committed board carries it, or states that the board carries none, and a search of those folders for the legend text finds no record stating text the board lacks. Out of scope is any record that does not name the text beside JP301.

        self.write(self.board, "(kicad_pcb)\n")
        self.assertEqual([], unbacked([self.folder], self.board))
        self.assertEqual([], wrong_prints([self.folder], self.board))


if __name__ == "__main__":
    unittest.main()
