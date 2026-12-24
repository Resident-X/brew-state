#!/usr/bin/env python3
"""The main board's surface-path record was made on the board file as committed.

The record lists the shortest surface paths with the part bodies counted. No gate makes it again, so a later move of a mains part would leave its distances standing for a board that no longer exists. It
names the sha256 of the board file it was made on; this holds that hash to the file. The separation basis lists, in its
barrier texts, every pair of nets that relies on a distance the owner accepted; this holds those lists to the record, so
none is left out, kept after it has gone, or given another distance. It reads text and bytes and measures nothing.
"""

from __future__ import annotations

import hashlib
import os
import re
import unittest

import yaml

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
FOLDER = os.path.join(REPOSITORY, "hardware", "sunbeam-em7000", "main-board")

UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/main-board/main-board.kicad_pcb",
        "hardware/sunbeam-em7000/main-board/surface-paths.md",
        "hardware/sunbeam-em7000/separation-basis.yaml",
    ],
    "tools": [
        "python",
    ],
}


def problem(record: str, board: bytes) -> str | None:
    """Why the record does not stand for this board file, or None when it does."""
    named = re.findall(r"on the board file with sha256 `([0-9a-f]{64})`", record)
    if len(named) != 1:
        return f"the record names {len(named)} board files it was made on, not one"
    if named[0] != hashlib.sha256(board).hexdigest():
        return "the record was made on another board file: run surface_paths.py again and correct the record"
    return None


END = r"((?:[A-Z]+\d+\.\w+|track or pour)(?: `[^`]+`)?)"
ROW = re.compile(rf"\| {END} \| {END} \| ([^|]+) \| ([\d.]+) \| ([^|]+) \| ([^|]+) \|")
LISTED = re.compile(r"([^;:]+?) to ([^;:]+?) (\d+\.\d\d) mm \(([^)]+)\)(?=[;.])")


def end_name(end: str) -> tuple[str, str]:
    """How the barrier texts write one end of a path, and the net it stands for (a pin on no net is a net of its own)."""
    place, _, net = end.partition(" `")
    net = net.rstrip("`")
    if place.startswith("track or pour"):
        return f"{net} copper", net
    part, pin = place.split(".")
    return f"{part} pin {pin}" + (f" ({net})" if net else ""), net or place


def recorded_pairs(record: str, relies) -> set[tuple[str, str, str, str]]:
    """The shortest recorded path of each pair of nets among the rows `relies` accepts, as the barrier texts write it."""
    section = record.split("## Mains to low voltage", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("| ")][2:]
    least: dict[tuple[str, str], tuple[float, tuple[str, str, str, str]]] = {}
    for line in lines:
        row = ROW.fullmatch(line)
        if row is None:
            raise ValueError(f"a row of the record cannot be read: {line}")
        start, finish, nominal, limits, bodies, accepted = row.groups()
        if not relies(start, finish, bodies.split(", "), accepted):
            continue
        (first, net_a), (second, net_b) = end_name(start), end_name(finish)
        if (net_a, net_b) not in least or float(limits) < least[net_a, net_b][0]:
            least[net_a, net_b] = (float(limits), (first, second, limits, nominal))
    return {entry for _, entry in least.values()}


def listed_pairs(text: str) -> set[tuple[str, str, str, str]]:
    """The pairs a barrier text lists after the words that open its list."""
    opening = re.findall(r"in brackets the same path at nominal size and place: ", text)
    if len(opening) != 1:
        raise ValueError(f"the barrier text opens {len(opening)} lists of pairs, not one")
    body = text.split(opening[0], 1)[1]
    listed = LISTED.findall(body[: body.index("). ") + 2])
    return {tuple(part.strip() for part in entry) for entry in listed}


def at_opto(start: str, finish: str, bodies: list[str], accepted: str) -> bool:
    return "5.06 mm (2026-12-23)" in accepted


def at_zero_crossing(start: str, finish: str, bodies: list[str], accepted: str) -> bool:
    ends_or_crosses = "U602" in bodies or start.startswith("U602.") or finish.startswith("U602.")
    return at_opto(start, finish, bodies, accepted) and ends_or_crosses


def at_steam_valve(start: str, finish: str, bodies: list[str], accepted: str) -> bool:
    return "at K741 (2026-12-24)" in accepted


BARRIERS = {"pump-drive": at_opto, "supply-timing-front-end": at_zero_crossing, "valve-switch": at_steam_valve}


class SurfacePathsRecord(unittest.TestCase):
    def test_the_record_was_made_on_the_committed_board_file(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: Every check and record that pins the
        # board file's content is regenerated in the same change and passes.
        with open(os.path.join(FOLDER, "surface-paths.md"), encoding="utf-8") as handle:
            record = handle.read()
        with open(os.path.join(FOLDER, "main-board.kicad_pcb"), "rb") as handle:
            board = handle.read()
        self.assertIsNone(problem(record, board))
        self.assertIn("another board file", problem(record, board + b"\n"))

    def test_a_record_that_names_no_board_file_or_two_is_refused(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C3: Every check and record that pins the
        # board file's content is regenerated in the same change and passes.
        line = f"on the board file with sha256 `{hashlib.sha256(b'board').hexdigest()}`"
        self.assertIsNone(problem(line, b"board"))
        self.assertIn("names 0", problem("made on the board file", b"board"))
        self.assertIn("names 2", problem(line + "\n" + line, b"board"))

    def test_the_barrier_texts_list_every_pair_that_relies_on_an_acceptance_with_its_distance(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: It lists each pair that relies on it
        # with its distance on the finished file. The paths that end on U602 or cross its body are stated the same way
        # in U602's own barrier text.
        with open(os.path.join(FOLDER, "surface-paths.md"), encoding="utf-8") as handle:
            record = handle.read()
        with open(os.path.join(os.path.dirname(FOLDER), "separation-basis.yaml"), encoding="utf-8") as handle:
            basis = yaml.safe_load(handle)
        texts = {entry["barrier"]: entry["formed_by"] for entry in basis["barrier_types"]}
        for barrier, relies in BARRIERS.items():
            with self.subTest(barrier=barrier):
                recorded = recorded_pairs(record, relies)
                self.assertGreater(len(recorded), 0)
                self.assertEqual(recorded, listed_pairs(texts[barrier]))

    def test_a_pair_left_out_changed_or_kept_too_long_is_seen(self):
        # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C5: It lists each pair that relies on it
        # with its distance on the finished file.
        accepted = "5.06 mm (2026-12-23)"
        record = (
            "## Mains to low voltage\n\n| From | To | Nominal | Limits | Bodies | Accepted |\n| --- | --- |\n"
            f"| U1.5 | track or pour `GND` | 8.48 | 7.48 | U1 | {accepted} |\n"
            f"| U1.6 `GATE` | U1.1 `LED` | 7.90 | 6.76 | U1 | {accepted} |\n"
            f"| track or pour `GATE` | U1.1 `LED` | 9.92 | 8.97 | U1 | {accepted} |\n"
            "| U9.1 `A` | U9.2 `B` | 7.64 | 7.61 | U9 | about 7.6 mm across U9 |\n\n## Between two mains nets\n"
        )
        opening = "in brackets the same path at nominal size and place: "
        first, second = "U1 pin 5 to GND copper 7.48 mm (8.48)", "U1 pin 6 (GATE) to U1 pin 1 (LED) 6.76 mm (7.90)"
        recorded = recorded_pairs(record, at_opto)
        self.assertEqual(recorded, listed_pairs(f"{opening}{first}; {second}. More words 1.00 mm (2.00)."))
        self.assertNotEqual(recorded, listed_pairs(f"{opening}{second}. More."))
        self.assertNotEqual(recorded, listed_pairs(f"{opening}{first.replace('7.48', '7.49')}; {second}. More."))
        self.assertNotEqual(recorded, listed_pairs(f"{opening}{first}; {second}; U2 pin 1 to GND copper 7.00 mm (8.00). More."))
        with self.assertRaises(ValueError):
            listed_pairs("no list here. More.")
        with self.assertRaises(ValueError):
            recorded_pairs(record.replace("| 8.48 | 7.48 |", "| 8.48 |"), at_opto)


if __name__ == "__main__":
    unittest.main()
