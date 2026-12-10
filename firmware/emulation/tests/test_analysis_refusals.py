"""The stability, parameter-dominance and protection-margin analyses record a
corner as refused only when the control path refused it by name.

A draw that crashes, names no executable to run or stops without stating a
refusal is not a corner the machine declined to run, and the three analyses
stop on it. The draws are real ones, through the one host build, with the
process boundary replaced for the single corner under test so that what the
analysis does with a crash, a missing executable and an unnamed bring-up
failure is read off the analysis rather than off a stub standing in for it.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import run_casting_peak as casting  # noqa: E402
import run_cross_tier_check as cross_tier  # noqa: E402
import run_parameter_stability as stability  # noqa: E402
import run_parameter_sweep as sweep  # noqa: E402
import run_protection_margin as margin  # noqa: E402

NAMED = ("steam draw: the steam control path could not be brought up: parameter "
         "steam.initial_inventory_ml is refused (fault 8)\n")
NAMED_BREW = ("cross-tier draw: the control path could not be brought up: parameter "
              "steam.initial_inventory_ml is refused (fault 8)\n")
UNNAMED = "cross-tier draw: the control path could not be brought up\n"
SEGFAULT = "Segmentation fault\n"


def _done(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def _failing_where(matches, outcome):
    """A subprocess.run that gives `outcome` for a command `matches` picks out and
    runs every other command for real. `outcome` is a CompletedProcess or an
    exception to raise."""
    real = subprocess.run

    def run(command, *args, **keywords):
        if matches(command):
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return real(command, *args, **keywords)
    return run


def _description_is(name):
    return lambda command: os.path.basename(command[1]) == name


def _steam(command):
    return "--steam-draw" in command


def _brew(command):
    return "--steam-draw" not in command


def _both(*tests):
    return lambda command: all(test(command) for test in tests)


# What the analyses must not do with each of these, and the run's own words that
# the stop has to carry so a reader can tell what the draw did.
FAILURES = {
    "a crash": (_done(-11, stderr=SEGFAULT), "Segmentation fault"),
    "a missing executable": (FileNotFoundError(2, "No such file or directory", "missing"),
                             "No such file or directory"),
    "the unnamed bring-up failure": (_done(1, stderr=UNNAMED), "did not finish"),
    "a refusal line from a run that was killed": (_done(-6, stderr=NAMED_BREW), "did not finish"),
    "a refusal line from a run that exited cleanly": (_done(0, stderr=NAMED_BREW),
                                                     "did not finish"),
}


UNIT_READS = {
    "paths": [
        "docs/parameter-dominance.md",
        "docs/parameter-stability.md",
        "docs/protection-margin.md",
        "firmware/emulation/tools/",
    ],
    "products": [
        "build:native",
    ],
    "tools": [
        "python",
    ],
}


class TheSharedDefinitionOfARefusal(unittest.TestCase):
    """SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C2: one definition."""

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C2: The test of whether a failed draw is the control path's own named refusal exists once and is read by the stability, parameter-dominance, protection-margin and casting-peak analyses; none carries its own copy. A change to what the control path prints when it refuses a description reaches all four through that one definition. Out of scope: the wording of the refusal line itself.
    def test_every_analysis_reads_the_refusal_from_the_one_definition(self):
        self.assertIs(margin.cross_tier, cross_tier)
        self.assertIs(sweep.cross_tier, cross_tier)
        self.assertIs(stability.cross_tier, cross_tier)
        self.assertIs(casting.margin, margin)
        self.assertTrue(issubclass(margin.ControlPathRefused, cross_tier.ControlPathRefused))
        self.assertTrue(issubclass(sweep.SteamDrawRefused, cross_tier.ControlPathRefused))
        self.assertTrue(issubclass(sweep.SteamDrawRefused, sweep.SweepError))
        self.assertTrue(issubclass(margin.ControlPathRefused, margin.MarginError))
        # A refusal read by the margin reading, by the brew draw and by the steam
        # draw is the same class, from the same function.
        for completed in (_done(1, stderr=NAMED), _done(1, stderr=NAMED_BREW),
                          _done(1, stderr=NAMED.replace("steam draw", "protection margin record"))):
            self.assertIsNotNone(cross_tier.control_path_refusal(completed))

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C2: The test of whether a failed draw is the control path's own named refusal exists once and is read by the stability, parameter-dominance, protection-margin and casting-peak analyses; none carries its own copy. A change to what the control path prints when it refuses a description reaches all four through that one definition. Out of scope: the wording of the refusal line itself.
    def test_no_tool_carries_a_second_copy_of_the_test(self):
        carriers = []
        for name in sorted(os.listdir(TOOLS)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(TOOLS, name), encoding="utf-8") as handle:
                if re.search(r"could not be brought up|is refused \\\(fault", handle.read()):
                    carriers.append(name)
        self.assertEqual(["run_cross_tier_check.py"], carriers,
                         "a tool other than the shared definition matches the control path's "
                         "refusal line")
        for gone in ("REFUSAL_STATEMENT", "refusal_reason"):
            self.assertFalse(hasattr(cross_tier, gone))
        self.assertFalse(hasattr(margin, "REFUSAL_LINE"))

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C2: The test of whether a failed draw is the control path's own named refusal exists once and is read by the stability, parameter-dominance, protection-margin and casting-peak analyses; none carries its own copy. A change to what the control path prints when it refuses a description reaches all four through that one definition. Out of scope: the wording of the refusal line itself.
    def test_the_definition_takes_only_a_stated_bring_up_refusal_from_a_run_that_exited_positive(
            self):
        unnamed_variant = ("cross-tier draw: the control path could not be brought up: the "
                           "declared corners cannot all be run together, and no single "
                           "parameter is at fault (fault 8)\n")
        loader = ("host exercise: parameter description /tmp/wide.params refused: "
                  "brew.heater_power_w (fault 4, line 38)\n")
        for line in (NAMED, NAMED_BREW, unnamed_variant, loader):
            with self.subTest(line=line):
                self.assertEqual(line.strip(),
                                 cross_tier.control_path_refusal(_done(1, stderr=line)))
                for rejected in (_done(0, stderr=line), _done(-11, stderr=line)):
                    self.assertIsNone(cross_tier.control_path_refusal(rejected))
        for line in (UNNAMED, SEGFAULT, "",
                     "machine could not be initialised: parameter steam.x is refused (fault 8)\n"):
            with self.subTest(line=line):
                self.assertIsNone(cross_tier.control_path_refusal(_done(1, stderr=line)))


class AStabilityCornerThatCrashesStopsTheAnalysis(unittest.TestCase):
    COURSES = {sweep.BREW_SIDE: sweep.brew_course(), sweep.STEAM_SIDE: sweep.steam_course()}

    def _draw(self, outcome, where):
        with mock.patch.object(subprocess, "run", side_effect=_failing_where(where, outcome)):
            return stability._draw_each_side(
                "unused", "described.params", "limits", "declaration", 186.0,
                cross_tier.converter_scale(), self.COURSES, "probe", "declared.params")

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_draw_that_does_not_finish_without_a_named_refusal_stops_the_analysis(self):
        for what, (outcome, words) in FAILURES.items():
            for side, where in ((sweep.BREW_SIDE, _brew), (sweep.STEAM_SIDE, _steam)):
                with self.subTest(what=what, side=side):
                    # The side that is not under test ran, so the stop is the
                    # one the failing side caused.
                    other = "steam_draw" if side == sweep.BREW_SIDE else "brew_draw"
                    with mock.patch.object(sweep, other, return_value={"delivered": [1.0]}):
                        with self.assertRaises(stability.StabilityError) as stopped:
                            self._draw(outcome, where)
                    self.assertIn("the %s side of probe did not finish" % side,
                                  str(stopped.exception))
                    self.assertIn(words, str(stopped.exception))

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_corner_the_control_path_refuses_by_name_is_recorded_with_its_reason(self):
        ran = {"delivered": [1.0]}
        for side, outcome_line, other in ((sweep.BREW_SIDE, NAMED_BREW, "steam_draw"),
                                          (sweep.STEAM_SIDE, NAMED, "brew_draw")):
            with self.subTest(side=side):
                where = _brew if side == sweep.BREW_SIDE else _steam
                with mock.patch.object(sweep, other, return_value=ran):
                    runs, refused = self._draw(_done(1, stderr=outcome_line), where)
                self.assertEqual([side], list(refused))
                self.assertEqual(
                    "the %s draw was refused: %s" % (
                        "host" if side == sweep.BREW_SIDE else "steam", outcome_line.strip()),
                    refused[side])
                other_side = (sweep.STEAM_SIDE if side == sweep.BREW_SIDE else sweep.BREW_SIDE)
                self.assertEqual({other_side: ran}, runs)
                self.assertIsNotNone(cross_tier.control_path_refusal(
                    _done(1, stderr=refused[side].split(": ", 1)[1])))


class ASweptCornerThatCrashesStopsTheAnalysis(unittest.TestCase):
    NAME = "ambient_temperature_c"

    @classmethod
    def setUpClass(cls):
        cls.executable = sweep.build_host()
        cls.description, cls.limits = cross_tier.carried_declarations()
        cls.covered, cls.unweighed = sweep.swept_coefficients(cls.description)
        cls.one = [entry for entry in cls.covered if entry[0] == cls.NAME]
        assert cls.one

    def _run(self, outcome, where):
        with tempfile.TemporaryDirectory() as workspace:
            with mock.patch.object(sweep, "swept_coefficients",
                                   return_value=(self.one, [])):
                with mock.patch.object(subprocess, "run",
                                       side_effect=_failing_where(where, outcome)):
                    return sweep.run(executable=self.executable, workspace=workspace)

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_draw_that_does_not_finish_without_a_named_refusal_stops_the_analysis(self):
        for what, (outcome, words) in FAILURES.items():
            for side, test in ((sweep.BREW_SIDE, _brew), (sweep.STEAM_SIDE, _steam)):
                with self.subTest(what=what, side=side):
                    where = _both(_description_is("%s-low.params" % self.NAME), test)
                    with self.assertRaises(sweep.SweepError) as stopped:
                        self._run(outcome, where)
                    self.assertIn("%s side of %s at its low corner" % (side, self.NAME),
                                  str(stopped.exception))
                    self.assertIn(words, str(stopped.exception))

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_corner_the_control_path_refuses_by_name_is_recorded_and_the_run_carries_on(self):
        for side, line, test in ((sweep.BREW_SIDE, NAMED_BREW, _brew),
                                 (sweep.STEAM_SIDE, NAMED, _steam)):
            with self.subTest(side=side):
                where = _both(_description_is("%s-low.params" % self.NAME), test)
                found = self._run(_done(1, stderr=line), where)
                entry = found["swept"][0]
                self.assertEqual(
                    [("low", side, "the %s draw was refused: %s" % (
                        "host" if side == sweep.BREW_SIDE else "steam", line.strip()))],
                    entry["refused"])
                self.assertIn(side, entry["deviation"],
                              "the corner beside the refused one did not answer")


class AMarginCornerThatCrashesStopsTheAnalysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.executable = sweep.build_host()
        cls.description, cls.limits = cross_tier.carried_declarations()
        cls.real_record = staticmethod(margin.margin_record)

    def _trimmed(self, executable, description, limits, declaration=sweep.STEAM_CONTROL_DECLARATION):
        """The mapping read for real, held to the first corner on each side that
        produced a machine so that a run is a handful of draws."""
        found = self.real_record(executable, description, limits, declaration)
        if description == self.description:
            found = dict(found)
            for key in ("corners", "steam_corners"):
                found[key] = [corner for corner in found[key] if corner["ran"]][:1]
            self.kept = {key: found[key][0]["which"] for key in ("corners", "steam_corners")}
        return found

    def _run(self, outcome, where):
        with tempfile.TemporaryDirectory() as workspace:
            # How far the declared error would have to widen is a question of its
            # own, asked of other descriptions, and not what is under test here.
            with mock.patch.object(margin, "margin_record", side_effect=self._trimmed), \
                    mock.patch.object(margin, "widening_that_binds", return_value=None):
                # The corners are known only once the mapping is read, so the
                # failing draw is picked out by the prefix the corner's own
                # description carries, which is read back at the call.
                with mock.patch.object(
                        subprocess, "run",
                        side_effect=_failing_where(where, outcome)):
                    return margin.run(executable=self.executable, workspace=workspace)

    def _is_corner(self, command, key, kind):
        """A draw of the corner kept on this side, which is known only once the
        mapping has been read."""
        kept = getattr(self, "kept", None)
        return (kind(command) and kept is not None and os.path.basename(command[1]).startswith(
            "corner-%d-" % kept[key]))

    def _coffee_corner(self, command):
        return self._is_corner(command, "corners", _brew)

    def _steam_corner(self, command):
        return self._is_corner(command, "steam_corners", _steam)

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_draw_that_does_not_finish_without_a_named_refusal_stops_the_analysis(self):
        for what, (outcome, words) in FAILURES.items():
            for side, where in ((margin.COFFEE_SIDE, self._coffee_corner),
                                (margin.STEAM_SIDE, self._steam_corner)):
                with self.subTest(what=what, side=side):
                    with self.assertRaises(margin.MarginError) as stopped:
                        self._run(outcome, where)
                    self.assertNotIsInstance(stopped.exception, cross_tier.ControlPathRefused)
                    self.assertIn("the %s side's corner %d" % (side, self.kept[
                        "corners" if side == margin.COFFEE_SIDE else "steam_corners"]),
                        str(stopped.exception))
                    self.assertIn(words, str(stopped.exception))

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C1: In each of the stability, parameter-dominance and protection-margin analyses, a corner is recorded as refused only when the control path reports a refusal naming its reason; a draw that fails to finish any other way, including a crash and a missing executable, stops the analysis and names the corner and what the run did. The test drives each analysis with a corner whose draw crashes and asserts the stop, and with a corner the control path refuses by name and asserts it is still recorded as refused with its reason. Out of scope: how the control path decides to refuse a description, and the casting-peak analysis, which already draws this line.
    def test_a_corner_the_control_path_refuses_by_name_is_recorded_and_the_run_carries_on(self):
        for side, line, where in ((margin.COFFEE_SIDE, NAMED_BREW, self._coffee_corner),
                                  (margin.STEAM_SIDE, NAMED, self._steam_corner)):
            with self.subTest(side=side):
                found = self._run(_done(1, stderr=line), where)
                which = self.kept["corners" if side == margin.COFFEE_SIDE else "steam_corners"]
                refused = [(entry_side, corner["which"], why)
                           for entry_side, corner, why in found["refused"]]
                self.assertIn((side, which, "the %s draw was refused: %s" % (
                    "host" if side == margin.COFFEE_SIDE else "steam", line.strip())), refused)


class TheCommittedRecordsNameOnlyControlPathRefusals(unittest.TestCase):
    DOCS = os.path.abspath(os.path.join(HERE, "..", "..", "..", "docs"))
    RECORDS = ("parameter-stability.md", "parameter-dominance.md", "protection-margin.md")
    REASON = re.compile(r"the (?:host|steam) draw was refused: (?P<statement>.+?)(?=\. The machine"
                        r"|\s*\|\s*$|$)")

    # SOL-ANALYSIS-RECORDS-TELL-A-CRASH-FROM-A-REFUSAL.C3: The stability, parameter-dominance and protection-margin records, regenerated with the analyses of the first criterion, name as refused only corners whose draw the control path refused by name, each with its reason. Regeneration with those analyses either leaves the committed records byte-identical or stops on a corner that had been recorded as refused and was a crash, in which case the crash is corrected and the records regenerated in the same change. Out of scope: any figure of a corner that ran.
    def test_every_refused_corner_in_the_committed_records_is_a_named_control_path_refusal(self):
        for name in self.RECORDS:
            with open(os.path.join(self.DOCS, name), encoding="utf-8") as handle:
                lines = handle.read().splitlines()
            # A corner is named as refused wherever a record says one was; none
            # may say so with a draw that did not finish.
            said = [line for line in lines if "was refused" in line and "draw" in line]
            # The dominance record's loops are built from each corner, so some
            # are refused there; the records whose control is held at the
            # declared description may name none.
            if name == "parameter-dominance.md":
                self.assertTrue(said, "%s names no refused corner, so this check reads nothing "
                                      "from it" % name)
            for line in said:
                with self.subTest(record=name, line=line):
                    found = self.REASON.search(line)
                    self.assertIsNotNone(found, "a refused corner states no reason")
                    self.assertIsNotNone(cross_tier.control_path_refusal(
                        _done(1, stderr=found.group("statement"))))
                    self.assertNotIn("did not finish", line)
            self.assertFalse([line for line in lines if "draw did not finish" in line],
                             "%s records a draw that did not finish as a corner's outcome" % name)
