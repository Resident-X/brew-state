"""What the controller boards' figures record quotes of the casting peak, and what
it states of the proof-of-life removal interval.

The record is compared with the committed casting-peak record as text: neither
needs a simulation, so this suite starts none. The analysis that writes the
committed record, and the suite that runs it, are in test_casting_peak.py.
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
EMULATION_DIR = os.path.abspath(os.path.join(HERE, ".."))
FIRMWARE_DIR = os.path.abspath(os.path.join(EMULATION_DIR, ".."))
REPOSITORY_DIR = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))

sys.path.insert(0, os.path.join(EMULATION_DIR, "tools"))

import run_casting_peak as casting  # noqa: E402
from casting_peak_record import committed_record as _committed_record  # noqa: E402
from casting_peak_record import text as _text  # noqa: E402

UNIT_READS = {
    "paths": [
        "docs/casting-peak.md",
        "docs/sunbeam-em7000/controller-board-design-constraints.md",
        "docs/sunbeam-em7000/controller-board-function-forms.md",
        "docs/sunbeam-em7000/controller-board-division.md",
    ],
    "tools": ["python"],
}

#: The controller boards' figures record, which quotes the peaks, states the
#: proof-of-life removal interval as chosen and keeps its ceiling pending.
FIGURES_RECORD = os.path.join(REPOSITORY_DIR, "docs", "sunbeam-em7000",
                              "controller-board-design-constraints.md")


PHASE_WORDS = {casting.WARM_UP: "Warm-up", casting.HOLD: "Hold", casting.DELIVERY: "draw",
               casting.RECOVERY: "Recovery", casting.BACK_TO_BACK: "Back-to-back",
               casting.RECOVERY_AFTER_BACK_TO_BACK: "Recovery after back-to-back"}


def _disagreements(figures_text, record_text):
    """Every thermoblock whose peak, or the phase, corner, target and coefficient
    it comes from, the figures record quotes differently from the generated
    record's."""
    quoted = casting.quoted_peaks(figures_text)
    origins = casting.quoted_origins(figures_text)
    generated = {row[0]: row for row in casting.figure_rows(record_text)}
    corners = casting.corner_rows(record_text)
    differing = []
    for side, label in ((casting.COFFEE, "Coffee thermoblock"),
                        (casting.STEAM, "Steam thermoblock")):
        if side not in quoted:
            differing.append((side, "the figures record quotes no peak"))
            continue
        row = generated[label]
        if quoted[side] != tuple(row[1:4]):
            differing.append((side, "quotes %s where the record gives %s"
                              % (quoted[side], tuple(row[1:4]))))
            continue
        origin = origins.get(side, "")
        phase, corner, served, coefficient, end = row[4:9]
        target = next((found[2] for found in corners
                       if found[0] == label.split()[0] and found[1] == served
                       and found[3] == corner), None)
        expected = [PHASE_WORDS[phase], "%s °C" % target,
                    "at the machine's declared coefficients" if corner == "nominal"
                    else "corner %s of the enumeration" % corner]
        if corner != "nominal":
            expected += ["`%s` at its %s end" % (coefficient, end)]
        missing = [word for word in expected if word not in origin]
        if missing:
            differing.append((side, "does not say %s where it comes from" % missing))
    return differing


class TheFiguresRecordQuotesThePeakTheGeneratedRecordGives(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a test fails if the peak the
    figures record quotes for either thermoblock differs from the generated
    record's.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the peak, the sensing error
    # carried and their sum, for both thermoblocks.
    def test_the_figures_record_quotes_the_peak_the_generated_record_gives(self):
        self.assertEqual([], _disagreements(_text(FIGURES_RECORD), _committed_record()))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and the comparison notices a
    # quote that has drifted, a quote removed, and a record that has moved on.
    def test_a_quote_that_differs_or_is_missing_is_noticed(self):
        figures = _text(FIGURES_RECORD)
        record = _committed_record()
        quoted = casting.quoted_peaks(figures)
        for side in (casting.COFFEE, casting.STEAM):
            peak = quoted[side][0]
            drifted = figures.replace("| %s | %s |" % (peak, quoted[side][1]),
                                      "| %s | %s |" % ("%.1f" % (float(peak) + 0.1),
                                                       quoted[side][1]), 1)
            self.assertNotEqual(figures, drifted)
            self.assertEqual([side], [found[0] for found in _disagreements(drifted, record)])

        removed = "\n".join(line for line in figures.splitlines()
                            if not line.startswith("| Steam thermoblock | " + quoted[casting.STEAM][0]))
        self.assertEqual([casting.STEAM], [found[0] for found in _disagreements(removed, record)])

        moved = record.replace("| Coffee thermoblock | %s |" % quoted[casting.COFFEE][0],
                               "| Coffee thermoblock | %.1f |" % (float(quoted[casting.COFFEE][0])
                                                                    + 1.0), 1)
        self.assertNotEqual(record, moved)
        self.assertEqual([casting.COFFEE], [found[0] for found in _disagreements(figures, moved)])


    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and a worst corner that has moved while the peak
    # stayed put is noticed: the phase, the corner, the target served at and the
    # coefficient and end the figures record names are each held to the record's.
    def test_a_moved_origin_with_an_unchanged_peak_is_noticed(self):
        figures = _text(FIGURES_RECORD)
        record = _committed_record()
        origins = casting.quoted_origins(figures)
        generated = {row[0]: row for row in casting.figure_rows(record)}
        for side, label in ((casting.COFFEE, "Coffee thermoblock"),
                            (casting.STEAM, "Steam thermoblock")):
            row = generated[label]
            origin = origins[side]
            drifts = {
                "phase": origin.replace(PHASE_WORDS[row[4]], "Recovery", 1),
                "corner": origin.replace("corner %s " % row[5], "corner 999 ", 1),
                "target": re.sub(r"\d+\.\d °C", "1.5 °C", origin, count=1),
                "end": origin.replace(" end)", " sideways end)", 1).replace(
                    "at its %s end" % row[8], "at its middle end", 1),
            }
            for what, drifted in drifts.items():
                with self.subTest(side=side, drift=what):
                    self.assertNotEqual(origin, drifted)
                    moved = figures.replace(origin, drifted, 1)
                    self.assertEqual([side], [found[0] for found in _disagreements(moved, record)])


SIBLING = "SOL-PROOF-OF-LIFE-INTERVAL-DERIVED-FROM-HELD-CASTING-PEAK"
INTERVAL_DECISION = "DEC-PROOF-OF-LIFE-INTERVAL-BOUNDED-BY-FIRST-PROTECTIVE-TRIP"
TIME_FIGURE = re.compile(
    r"-?\d+(?:\.\d+)? ?(?:milliseconds?|seconds?|minutes?|ms|sec|min|s)\b", re.IGNORECASE)


class DuplicatedRow(Exception):
    pass


def _row_starting(text, prefix):
    """The one row opening with prefix, as its cells, or None when there is none.
    A second row with the same opening cell is refused, so a row added beside the
    real one cannot stand in for it or hide behind it."""
    found = [line for line in text.splitlines() if line.startswith(prefix)]
    if len(found) > 1:
        raise DuplicatedRow(prefix.strip(" |"))
    if not found:
        return None
    return [cell.strip() for cell in found[0].strip().strip("|").split("|")]


def _interval_row(text):
    """The figures record's row for the proof-of-life removal interval, as its
    cells, or None when there is no such row."""
    return _row_starting(text, "| Proof-of-life removal interval | ")


FUNCTION_FORMS_RECORD = os.path.join(os.path.dirname(FIGURES_RECORD), "controller-board-function-forms.md")
DIVISION_RECORD = os.path.join(os.path.dirname(FIGURES_RECORD), "controller-board-division.md")
UNSETTLED_VOCABULARY = re.compile(
    r"pending|not chosen|is derived|to be derived|awaits derivation|does not choose"
    r"|design task's|unsettled|not yet fixed")
DISOWNED_INTERVAL = re.compile(r"does not choose[^.;]*interval")
SENTENCE_END = re.compile(r"(?<=[.!?])(?:\*\*)?\s+(?=[A-Z*`(])")


def _prose_problems(text):
    """A bounded backstop, not a judge of meaning: the structural marks (the
    interval row, the ceiling row, the register and the heater-switch row) are the
    authority for the interval being chosen. This refuses any sentence about the
    interval that carries a word from a fixed vocabulary (pending, not chosen,
    is/to be derived, awaits derivation, does not choose, design task's,
    unsettled, not yet fixed), unless that same sentence is about the ceiling or
    the mechanism. A sentence that says the record does not choose the interval
    is refused whatever else it names. Sentences are split on sentence ends and
    table cells after hard wraps are joined; synonyms outside the vocabulary are
    not caught."""
    problems = []
    joined = re.sub(r"(?<=\S)\n(?=[^\s|#\-*0-9])", " ", text)
    for line in joined.splitlines():
        for cell in line.split("|"):
            for sentence in SENTENCE_END.split(cell):
                lowered = sentence.lower()
                if "interval" not in lowered:
                    continue
                about = "ceiling" in lowered or "mechanism" in lowered
                if DISOWNED_INTERVAL.search(lowered) or (
                        UNSETTLED_VOCABULARY.search(lowered) and not about):
                    problems.append("a sentence leaves the interval unsettled: %s"
                                    % sentence.strip()[:80])
    return problems


def _record_prose_problems():
    return [problem for path in (FIGURES_RECORD, FUNCTION_FORMS_RECORD, DIVISION_RECORD)
            for problem in _prose_problems(_text(path))]


def _interval_problems(figures_text):
    """Every way the figures record fails to state the interval as chosen at
    100 ms with its source, to name the ceiling and keep it pending against the
    work that derives it, or presents a derived time as the interval. A row the
    check resolves by its first cell that appears twice is refused."""
    try:
        return _interval_checks(figures_text)
    except DuplicatedRow as duplicated:
        return ["the figures record holds a second row for: %s" % duplicated]


def _interval_checks(figures_text):
    problems = []
    row = _interval_row(figures_text)
    if row is None:
        return ["the figures record has no row for the interval"]
    if not row[1].startswith("**100 ms, chosen"):
        problems.append("the interval's value cell does not hold 100 ms, chosen")
    if INTERVAL_DECISION not in row[1]:
        problems.append("the interval does not cite %s" % INTERVAL_DECISION)
    if "last valid proof of life" not in row[1] or "contact opening" not in row[1]:
        problems.append("the interval row does not give its definition")
    if "pending" in " ".join(row).lower():
        problems.append("the interval row carries a pending mark")
    for figure in TIME_FIGURE.findall(" ".join(row)):
        if figure != "100 ms":
            problems.append("the interval row states another time figure, %s" % figure)
    ceiling = _row_starting(figures_text, "| Ceiling on the proof-of-life removal interval | ")
    if ceiling is None:
        problems.append("the figures record does not name the ceiling")
    else:
        if not ceiling[1].startswith("**Pending**"):
            problems.append("the ceiling is not marked pending")
        if SIBLING not in ceiling[1]:
            problems.append("the ceiling is not pending against %s" % SIBLING)
        if TIME_FIGURE.search(ceiling[1]):
            problems.append("the pending ceiling states a time")
    for trip, start in re.findall(r"(?m)^- (?:Coffee|Steam): .*?\(([0-9.]+) − ([0-9.]+)\) K",
                                  figures_text):
        if float(start) > float(trip):
            problems.append("the record works a time from a start above the trip point")
    register_row = _row_starting(figures_text,
                                 "| Ceiling on the proof-of-life removal interval (")
    if register_row is None or SIBLING not in " ".join(register_row):
        problems.append("the pending-marks register does not list the ceiling against %s"
                        % SIBLING)
    problems.extend(_prose_problems(figures_text))
    heater = _row_starting(figures_text, "| Both heater switches | ")
    if heater is None:
        problems.append("the figures record has no row for the heater switches")
    elif ("100 ms, chosen" not in heater[1] or "pending" in " ".join(heater).lower()):
        problems.append("the heater-switch row does not hold the interval as 100 ms, chosen")
    register = figures_text.split("### Pending marks", 1)[-1]
    if any(line.startswith("| Proof-of-life removal interval | ") and "pending" in line.lower()
           for line in register.splitlines()):
        problems.append("the pending-marks register lists the interval itself as pending")
    return problems


class TheFiguresRecordStatesTheChosenIntervalAndKeepsItsCeilingPending(unittest.TestCase):
    """The interval is chosen at 100 ms; the ceiling it must sit under is derived
    by the sibling solution once the control holds the casting, so the figures
    record keeps the ceiling pending until then.
    """

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: The check on the casting-peak
    # record requires the figures record to state the chosen interval and name the
    # ceiling, and refuses a record that marks the interval pending or states a
    # derived time as the interval.
    def test_the_committed_figures_record_states_the_chosen_interval(self):
        figures = _text(FIGURES_RECORD)
        self.assertEqual([], _interval_problems(figures))
        self.assertEqual([], _record_prose_problems())
        row = _interval_row(figures)
        self.assertTrue(row[1].startswith("**100 ms, chosen"))
        self.assertIn(INTERVAL_DECISION, row[1])

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: the check notices each way the
    # record could stop saying so.
    def test_the_check_notices_a_pending_derived_or_lost_interval(self):
        figures = _text(FIGURES_RECORD)
        row = next(line for line in figures.splitlines()
                   if line.startswith("| Proof-of-life removal interval | "))
        ceiling = next(line for line in figures.splitlines()
                       if line.startswith("| Ceiling on the proof-of-life removal interval | "))
        mutations = {
            "the interval marked pending again": figures.replace(
                row, row.replace("**100 ms, chosen.**", "**Pending**", 1), 1),
            "a pending mark added to the row": figures.replace(
                row, row.replace("It must sit", "Pending. It must sit", 1), 1),
            "a derived time in seconds as the interval": figures.replace(
                row, row.replace("100 ms", "8.2 s", 1), 1),
            "another time figure beside 100 ms": figures.replace(
                row, row.replace("It must sit", "(or 250 ms) It must sit", 1), 1),
            "100 ms changed to another figure": figures.replace(
                row, row.replace("**100 ms, chosen.**", "**200 ms, chosen.**", 1), 1),
            "the decision's id removed": figures.replace(
                row, row.replace(INTERVAL_DECISION, "DEC-OTHER", 1), 1),
            "the definition removed": figures.replace(
                row, row.replace("last valid proof of life", "last command", 1), 1),
            "the ceiling's pending mark lost": figures.replace(
                ceiling, ceiling.replace("**Pending**", "**Derived**", 1), 1),
            "the sibling named no longer in the ceiling row": figures.replace(
                ceiling, ceiling.replace(SIBLING, "SOL-OTHER"), 1),
            "the ceiling row removed": figures.replace(ceiling, "", 1),
            "the interval row removed": figures.replace(row, "", 1),
            "the arithmetic shown": figures + "\n- Coffee: 192 J/K × (107 − 158.8) K = −9946 J; "
                                             "−9946 J / 1215 W = −8.2 s.\n",
            "the register entry for the ceiling removed": "\n".join(
                line for line in figures.splitlines()
                if not line.startswith("| Ceiling on the proof-of-life removal interval (")),
            "the register marking the interval pending": figures.replace(
                "| Ceiling on the proof-of-life removal interval (",
                "| Proof-of-life removal interval | Pending | " + SIBLING
                + " |\n| Ceiling on the proof-of-life removal interval (", 1),
        }
        for name, mutated in mutations.items():
            with self.subTest(mutation=name):
                self.assertNotEqual(figures, mutated)
                self.assertTrue(_interval_problems(mutated),
                                "the check does not notice %s" % name)

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: The check on the casting-peak
    # record requires the figures record to state the chosen interval and name the
    # ceiling, and refuses a record that marks the interval pending or states a
    # derived time as the interval: a second row of any kind the check reads, added
    # beside the real one, is refused.
    def test_a_duplicated_structural_row_is_refused(self):
        figures = _text(FIGURES_RECORD)
        self.assertEqual([], _interval_problems(figures))
        lines = figures.splitlines()
        probe = "| Proof-of-life removal interval | **Pending** — derived from the peak. | — | x | y |"
        prefixes = ("| Proof-of-life removal interval | ",
                    "| Ceiling on the proof-of-life removal interval | ",
                    "| Ceiling on the proof-of-life removal interval (",
                    "| Both heater switches | ")
        copies = {"the reviewer's probe row": figures + "\n" + probe + "\n"}
        for prefix in prefixes:
            real = next(line for line in lines if line.startswith(prefix))
            copies[prefix.strip(" |")] = figures.replace(real, real + "\n" + real, 1)
        for name, mutated in copies.items():
            with self.subTest(duplicate=name):
                self.assertNotEqual(figures, mutated)
                self.assertTrue(any("second row" in problem
                                    for problem in _interval_problems(mutated)),
                                "the check does not refuse a second row: %s" % name)

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: a sentence anywhere in the
    # record that ties the interval to a pending mark is refused unless it is about
    # the ceiling or the mechanism, and the heater-switch row holds the interval
    # as chosen.
    def test_the_check_refuses_prose_and_the_heater_row_that_mark_the_interval_pending(self):
        figures = _text(FIGURES_RECORD)
        self.assertEqual([], _interval_problems(figures))
        heater = next(line for line in figures.splitlines()
                      if line.startswith("| Both heater switches | "))
        prose = ("The interval within which it must act is pending in the figures record.")
        paragraph = next(line for line in figures.splitlines()
                         if line.startswith("**Removing heater power when the controller stops.**"))
        mutations = {
            "the interlock paragraph saying the interval is pending": figures.replace(
                paragraph, paragraph.replace(
                    "is chosen, 100 ms, with the ceiling it must sit under pending in",
                    "is pending in", 1), 1),
            "a new sentence saying the interval is pending": figures + "\n" + prose + "\n",
            "the heater row reverted to pending": figures.replace(
                heater, heater.replace("(100 ms, chosen)", "(pending)", 1), 1),
            "the heater row losing the chosen interval": figures.replace(
                heater, heater.replace("(100 ms, chosen)", "", 1), 1),
            "the heater row removed": figures.replace(heater, "", 1),
        }
        for name, mutated in mutations.items():
            with self.subTest(mutation=name):
                self.assertNotEqual(figures, mutated)
                self.assertTrue(_interval_problems(mutated),
                                "the check does not notice %s" % name)
        about_ceiling = figures + "\nThe ceiling on the interval is pending.\n"
        about_mechanism = figures + "\nThe interval's mechanism is pending.\n"
        self.assertEqual([], _interval_problems(about_ceiling))
        self.assertEqual([], _interval_problems(about_mechanism))

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: The check on the casting-peak
    # record requires the figures record to state the chosen interval and name the
    # ceiling, and refuses a record that marks the interval pending or states a
    # derived time as the interval.
    def test_the_prose_guard_refuses_each_sentence_that_leaves_the_interval_unsettled(self):
        self.assertEqual([], _record_prose_problems())
        figures = _text(FIGURES_RECORD)
        division = _text(DIVISION_RECORD)
        paragraph = next(line for line in figures.splitlines()
                         if line.startswith("**Removing heater power when the controller stops.**"))
        long_paragraph = paragraph + (
            " The ceiling is derived from the held casting peak by the sibling work. "
            "The interval is pending while the work goes on." " The removal interval is not yet fixed.")
        mutations = {
            "the pending sentence in a paragraph that names the ceiling elsewhere": (
                figures, figures.replace(paragraph, long_paragraph, 1)),
            "the interval derived, not chosen": (
                figures, figures + "\nThe removal interval is derived, not chosen.\n"),
            "the interval to be derived": (
                figures, figures + "\nThe removal interval is to be derived later.\n"),
            "the interval awaiting derivation": (
                figures, figures + "\nThe removal interval awaits derivation.\n"),
            "the interval handed to the design task": (
                figures, figures + "\nThe removal interval is the design task's.\n"),
            "the interval unsettled": (
                figures, figures + "\nThe removal interval is unsettled.\n"),
            "the division's line 143 shape": (
                division, division.replace(
                    "and does not choose that drive's parts. It does not choose how the wall board",
                    "and does not choose that drive's parts or its removal interval. "
                    "It does not choose how the wall board", 1)),
            "the division's line 604 shape": (
                division, division.replace(
                    "The circuit that decides when is *The drive*, below, to the removal "
                    "interval of 100 ms, chosen, whose arithmetic is in",
                    "The circuit that decides when, and the removal interval, are the design "
                    "task's, whose arithmetic is in", 1)),
        }
        for name, (original, mutated) in mutations.items():
            with self.subTest(mutation=name):
                self.assertNotEqual(original, mutated)
                self.assertTrue(_prose_problems(mutated),
                                "the guard does not notice %s" % name)
        forms = _text(FUNCTION_FORMS_RECORD)
        self.assertTrue(_prose_problems(forms + "\nThe removal interval is not yet fixed.\n"))
        for about in ("The ceiling on the interval is pending.",
                      "The interval's mechanism is pending.",
                      "The mechanism is the design task's, to the removal interval."):
            with self.subTest(accepted=about):
                self.assertEqual([], _prose_problems(figures + "\n" + about + "\n"))

    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: the interval row states no
    # other time figure, however its unit is spelled.
    def test_the_check_refuses_other_time_figures_in_any_spelling(self):
        figures = _text(FIGURES_RECORD)
        row = next(line for line in figures.splitlines()
                   if line.startswith("| Proof-of-life removal interval | "))
        for spelled in ("0.1 seconds", "100 milliseconds", "8 min", "2 sec", "0.5 s", "3 minutes"):
            with self.subTest(figure=spelled):
                mutated = figures.replace(row, row.replace("It must sit", spelled + " It must sit", 1), 1)
                self.assertNotEqual(figures, mutated)
                self.assertTrue(_interval_problems(mutated),
                                "the check does not notice %s" % spelled)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the finding the figures record
    # states reads the generated record's own peaks, for both thermoblocks and the
    # steam draw length.
    def test_the_finding_states_the_peaks_the_generated_record_gives(self):
        figures = _text(FIGURES_RECORD)
        record = _committed_record()
        generated = {row[0]: row for row in casting.figure_rows(record)}
        finding = next(line for line in figures.splitlines()
                       if line.startswith("**Finding: no ceiling can yet be taken"))
        for label in ("Coffee thermoblock", "Steam thermoblock"):
            for figure in generated[label][1:4]:
                self.assertIn("%s °C" % figure, finding)
        self.assertIn("DEL-CASTING-MARGIN-HELD-IN-EVERY-PHASE", finding)
        self.assertIn("20-second", finding)
        self.assertIn("Nothing in this finding is a board figure", finding)
        lengths = [float(peak) for _, peak in casting.length_rows(record)]
        self.assertIn("does not climb higher" if lengths[-1] <= lengths[0] + casting.SETTLED_BAND_C
                      else "can climb higher", finding)
        for seconds, peak in casting.length_rows(record):
            if seconds in ("20", "300"):
                self.assertIn("%s °C" % peak, finding)
        steam_row = next(line for line in figures.splitlines()
                         if line.startswith("| Steam thermoblock | " + generated["Steam thermoblock"][1]))
        self.assertIn("20-second steam draw", steam_row)

        drifted = finding.replace("%s °C" % generated["Steam thermoblock"][1],
                                  "%.1f °C" % (float(generated["Steam thermoblock"][1]) + 0.1), 1)
        self.assertNotEqual(finding, drifted)
        self.assertNotIn("%s °C" % generated["Steam thermoblock"][1], drifted)
