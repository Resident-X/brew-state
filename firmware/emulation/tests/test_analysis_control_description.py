"""Which description each analysis builds its control from, what each run says it
was, and what a held corner the control cannot carry is recorded as.

The draws are real ones, through the one host build. Each analysis is run with
its corner set cut down to a few corners, and the process boundary is watched
rather than replaced, so what is asserted is what the analysis actually asked of
the machine and what the machine actually printed back.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
REPOSITORY_DIR = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, TOOLS)

import run_casting_peak as casting  # noqa: E402
import run_cross_tier_check as cross_tier  # noqa: E402
import run_parameter_identifiability as identifiability  # noqa: E402
import run_parameter_stability as stability  # noqa: E402
import run_parameter_sweep as sweep  # noqa: E402
import run_protection_margin as margin  # noqa: E402

#: The coefficients the trimmed sweeps perturb: one the steam loop's own
#: superheat estimate reads, and the two elements the stability analysis's joint
#: corner moves together.
TRIMMED = ("steam.outlet_drop_k_s_per_ml",) + stability.MAINS_COUPLED
SIDES = (sweep.BREW_SIDE, sweep.STEAM_SIDE)
OPTION = "--control-description"


UNIT_READS = {
    "paths": [
        "docs/casting-peak.md",
        "docs/parameter-dominance.md",
        "docs/parameter-identifiability.md",
        "docs/parameter-stability.md",
        "docs/protection-margin.md",
    ],
    "products": [
        "build:native",
    ],
    "tools": [
        "python",
    ],
}


def setUpModule():
    global EXECUTABLE, DESCRIPTION, LIMITS
    EXECUTABLE = sweep.build_host()
    DESCRIPTION, LIMITS = cross_tier.carried_declarations()


def _watched(analysis):
    """Run an analysis, noting every draw it made: the side, the machine, the
    control description it asked for and what the run printed it used."""
    draws = []
    real = subprocess.run

    def run(command, *args, **keywords):
        completed = real(command, *args, **keywords)
        for flag, side in (("--cross-tier-draw", sweep.BREW_SIDE),
                           ("--steam-draw", sweep.STEAM_SIDE)):
            if flag in command:
                printed = [cross_tier.CONTROL_DESCRIPTION_LINE.match(line)
                           for line in completed.stdout.splitlines()]
                draws.append({
                    "side": side, "machine": command[1],
                    "asked": command[command.index(OPTION) + 1] if OPTION in command else None,
                    "printed": [found.group(1) for found in printed if found]})
        return completed

    with mock.patch.object(subprocess, "run", side_effect=run):
        return analysis(), draws


def _trimmed_coefficients():
    real = sweep.swept_coefficients

    def trimmed(description):
        covered, unweighed = real(description)
        return [entry for entry in covered if entry[0] in TRIMMED], unweighed
    return mock.patch.object(sweep, "swept_coefficients", side_effect=trimmed)


def _trimmed_mapping():
    """The margin reading cut to the steam corner the superheat estimate reads
    and one coffee corner."""
    real = margin.margin_record

    def trimmed(executable, description, limits, declaration=sweep.STEAM_CONTROL_DECLARATION):
        found = real(executable, description, limits, declaration)
        if description != DESCRIPTION:
            return found
        found = dict(found)
        found["corners"] = [corner for corner in found["corners"] if corner["ran"]][:1]
        found["steam_corners"] = [corner for corner in found["steam_corners"] if corner["ran"]
                                  and "steam.outlet_drop_k_s_per_ml" in corner["writes"]][:1]
        return found
    return mock.patch.object(margin, "margin_record", side_effect=trimmed)


def _committed(name):
    with open(os.path.join(REPOSITORY_DIR, "docs", name), encoding="utf-8") as handle:
        return handle.read()


class _Analyses(unittest.TestCase):
    """The trimmed analyses, each run once for the whole module."""

    _CACHE = {}

    @classmethod
    def of(cls, name):
        if name not in cls._CACHE:
            workspace = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(workspace.cleanup)
            keywords = {"executable": EXECUTABLE, "workspace": workspace.name}
            if name == "margin":
                with _trimmed_mapping(), \
                        mock.patch.object(margin, "widening_that_binds", return_value={
                            "coefficient": "none", "declared": 0.0, "widened_to": 0.0}):
                    cls._CACHE[name] = _watched(lambda: margin.run(**keywords))
            elif name == "stability":
                with _trimmed_coefficients():
                    cls._CACHE[name] = _watched(lambda: stability.run(**keywords))
            elif name == "casting":
                with _trimmed_mapping(), \
                        mock.patch.object(casting, "STEAM_DRAW_SECONDS",
                                          casting.STEAM_DRAW_SECONDS[:1]):
                    cls._CACHE[name] = _watched(lambda: casting.run(**keywords))
            elif name == "sweep":
                with _trimmed_coefficients():
                    cls._CACHE[name] = _watched(lambda: sweep.run(**keywords))
            elif name == "drifted":
                coupled, _ = cls.of("sweep")
                with _trimmed_coefficients():
                    cls._CACHE[name] = _watched(lambda: identifiability.drifted_sweep(coupled))
        return cls._CACHE[name]


class EachAnalysisBuildsItsControlFromTheDescriptionItsQuestionNeeds(_Analyses):

    def _assert_held(self, draws):
        for side in SIDES:
            with self.subTest(side=side):
                of_side = [draw for draw in draws if draw["side"] == side]
                self.assertTrue([d for d in of_side if d["machine"] != DESCRIPTION],
                                "no corner moved this side's machine, so nothing was established")
                for draw in of_side:
                    self.assertEqual([DESCRIPTION], draw["printed"],
                                     "the control of %s was built from something other than the "
                                     "declared description" % draw["machine"])
                    self.assertEqual(DESCRIPTION, draw["asked"] or draw["machine"])

    def _assert_coupled(self, draws):
        for side in SIDES:
            with self.subTest(side=side):
                of_side = [draw for draw in draws if draw["side"] == side]
                self.assertTrue([d for d in of_side if d["machine"] != DESCRIPTION])
                for draw in of_side:
                    self.assertIsNone(draw["asked"])
                    self.assertEqual([draw["machine"]], draw["printed"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: The protection margin, parameter stability and casting peak analyses hold both sides' control at the declared description at every corner while only the machine moves. The re-runs an analysis compares a corner against, such as its one-unit sensitivity runs, make the same control choice as that corner.
    def test_the_protection_margin_holds_both_sides_at_every_corner_and_re_run(self):
        found, draws = self.of("margin")
        self._assert_held(draws)
        self.assertTrue([d for d in draws if d["side"] == sweep.STEAM_SIDE
                         and "one-unit" in d["machine"]], "no steam re-run was made")
        self.assertEqual({side: sweep.HELD for side in SIDES}, found["control_sources"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: The protection margin, parameter stability and casting peak analyses hold both sides' control at the declared description at every corner while only the machine moves, the stability analysis's coffee side included. The re-runs an analysis compares a corner against make the same control choice as that corner.
    def test_the_stability_analysis_holds_both_sides_at_every_corner_joint_and_re_run(self):
        found, draws = self.of("stability")
        self._assert_held(draws)
        for side in SIDES:
            machines = [os.path.basename(d["machine"]) for d in draws if d["side"] == side]
            self.assertTrue([m for m in machines if m.startswith("joint-")])
            self.assertTrue([m for m in machines if m.startswith("one-unit-")])
        self.assertEqual({side: sweep.HELD for side in SIDES}, found["control_sources"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: The protection margin, parameter stability and casting peak analyses hold both sides' control at the declared description at every corner while only the machine moves; the casting peak analysis runs every enumerated steam corner whose machine the loader admits, at the ready target the declared description admits.
    def test_the_casting_peak_analysis_holds_both_sides_at_every_corner(self):
        found, draws = self.of("casting")
        self._assert_held(draws)
        self.assertEqual({side: sweep.HELD for side in SIDES}, found["control_sources"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: The parameter sweep's own reading and the identifiability analysis's built-differently reading build both sides' control from the corner, as they are designed to.
    def test_the_sweeps_own_reading_builds_both_sides_control_from_the_corner(self):
        found, draws = self.of("sweep")
        self._assert_coupled(draws)
        self.assertEqual({side: sweep.OWN for side in SIDES}, found["control_sources"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: The identifiability analysis's drifted reading holds both sides' control at the declared description.
    def test_the_drifted_reading_holds_both_sides_control(self):
        found, draws = self.of("drifted")
        self._assert_held(draws)
        self.assertEqual({side: sweep.HELD for side in SIDES}, found["control_sources"])


class EveryRecordStatesWhatItsRunsPrinted(_Analyses):

    def _statements(self, found, prefix=""):
        return {"%s%s" % (prefix, label): sweep.control_source_statement(
            found["control_sources"][side], found["control_description"]
            if "control_description" in found else found["description"])
                for side, label in zip(SIDES, sweep.CONTROL_SIDE_LABELS)}

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: Each analysis generator states, for each side, what its corners' control was built from by reading those lines rather than writing the claim in prose of its own, and a test fails when a committed record's statement for either side differs from what its runs printed. The statement appears in each committed record and in the findings each generator returns.
    def test_each_committed_record_states_what_its_runs_printed(self):
        for name, record, analysis in (("margin", "protection-margin.md", margin),
                                       ("stability", "parameter-stability.md", stability),
                                       ("casting", "casting-peak.md", casting),
                                       ("sweep", "parameter-dominance.md", sweep)):
            with self.subTest(record=record):
                found, _ = self.of(name)
                self.assertEqual(self._statements(found), sweep.control_source_rows(
                    _committed(record)))
                self.assertEqual(self._statements(found), sweep.control_source_rows(
                    analysis.report_text(found)))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: a test fails when a committed record's statement for either side differs from what its runs printed.
    def test_the_identifiability_record_states_what_each_reading_printed(self):
        coupled, _ = self.of("sweep")
        drifted, _ = self.of("drifted")
        expected = dict(self._statements(coupled, identifiability.BUILT_DIFFERENTLY + ", "))
        expected.update(self._statements(drifted, identifiability.DRIFTED + ", "))
        self.assertEqual(expected,
                         sweep.control_source_rows(_committed("parameter-identifiability.md")))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: by reading those lines rather than writing the claim in prose of its own
    def test_the_statement_is_taken_from_the_printed_lines_and_not_from_what_was_asked(self):
        sources = sweep.ControlSources("declared")
        sources.saw(sweep.BREW_SIDE, {"description": "corner", "control_description": "corner"})
        sources.saw(sweep.STEAM_SIDE, {"description": "corner", "control_description": "declared"})
        self.assertEqual({sweep.BREW_SIDE: sweep.OWN, sweep.STEAM_SIDE: sweep.HELD},
                         sources.sources())
        self.assertNotEqual(sweep.control_source_statement(sweep.OWN, "declared"),
                            sweep.control_source_statement(sweep.HELD, "declared"))
        sources.saw(sweep.STEAM_SIDE, {"description": "other", "control_description": "other"})
        with self.assertRaises(sweep.SweepError):
            sources.source_of(sweep.STEAM_SIDE)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: Each analysis generator states, for each side, what its corners' control was built from by reading those lines
    def test_runs_that_cannot_tell_a_held_control_from_a_coupled_one_are_not_stated(self):
        sources = sweep.ControlSources("declared")
        self.assertEqual(sweep.NOTHING_DRAWN, sources.source_of(sweep.BREW_SIDE))
        self.assertNotIn("held", sweep.control_source_statement(sweep.NOTHING_DRAWN, "declared"))
        sources.saw(sweep.BREW_SIDE, {"description": "declared", "control_description": "declared"})
        self.assertEqual(sweep.DECLARED_ONLY, sources.source_of(sweep.BREW_SIDE))
        statement = sweep.control_source_statement(sweep.DECLARED_ONLY, "declared")
        self.assertNotIn("held", statement)
        self.assertNotIn("each corner", statement)


class TheDrawsTakeAndStateAControlDescription(unittest.TestCase):

    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.course = cross_tier.write_course(
            sweep.steam_course(), os.path.join(self.workspace.name, "steam.txt"))
        self.brew_course = cross_tier.write_course(
            sweep.brew_course(), os.path.join(self.workspace.name, "brew.txt"))
        self.moved = cross_tier.description_with(
            "steam.outlet_drop_k_s_per_ml", "40.0",
            os.path.join(self.workspace.name, "moved.params"), source=DESCRIPTION)

    def _steam(self, *trailing, machine=None):
        ready = sweep.steam_ready_temperature_c(sweep.STEAM_CONTROL_DECLARATION)
        return subprocess.run(
            [EXECUTABLE, machine or DESCRIPTION, LIMITS, "--steam-draw",
             sweep.STEAM_CONTROL_DECLARATION, repr(float(ready)), self.course] + list(trailing),
            capture_output=True, text=True)

    def _stated(self, output, what):
        text = [line for line in output.splitlines()
                if line.startswith("HOST %s-control-description " % what)]
        objects = [json.loads(line.split(" ", 1)[1]) for line in output.splitlines()
                   if line.startswith('HOST-JSON {"what":"%s-control-description"' % what)]
        self.assertEqual(1, len(text))
        self.assertEqual(1, len(objects))
        named = cross_tier.CONTROL_DESCRIPTION_LINE.match(text[0]).group(1)
        self.assertEqual(named, objects[0]["path"], "the text and JSON forms disagree")
        return named

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C1: When the same description is named for both, its output is identical to the same build's run with the control description omitted, so every existing caller and the cross-tier comparison keep holding.
    def test_a_steam_draw_handed_the_same_description_twice_is_byte_for_byte_the_same(self):
        omitted = self._steam()
        named = self._steam(OPTION, DESCRIPTION)
        self.assertEqual(0, omitted.returncode, omitted.stderr)
        self.assertEqual(0, named.returncode, named.stderr)
        self.assertEqual(omitted.stdout, named.stdout)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C1: The host steam draw accepts one description for the simulated machine and one for the steam control path.
    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: The steam draw and the brew draw each print, as a host line, which description their control loop was built from.
    def test_a_steam_draw_builds_its_control_from_the_second_description_and_says_so(self):
        held = self._steam(OPTION, DESCRIPTION, machine=self.moved)
        coupled = self._steam(machine=self.moved)
        self.assertEqual(DESCRIPTION, self._stated(held.stdout, "steam"))
        self.assertEqual(self.moved, self._stated(coupled.stdout, "steam"))
        trajectory = [[line for line in run.stdout.splitlines()
                       if line.startswith("HOST steam-trajectory ")] for run in (held, coupled)]
        self.assertNotEqual(trajectory[0], trajectory[1],
                            "naming another control description changed nothing the loop did")

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: The steam draw and the brew draw each print, as a host line, which description their control loop was built from.
    def test_a_brew_draw_states_which_description_its_control_was_built_from(self):
        counts, milli = cross_tier.converter_scale()
        command = [EXECUTABLE, self.moved, LIMITS, "--cross-tier-draw", "93.0", str(counts),
                   str(milli), self.brew_course]
        for trailing, expected in (([], self.moved), ([OPTION, DESCRIPTION], DESCRIPTION)):
            with self.subTest(trailing=trailing):
                done = subprocess.run(command + trailing, capture_output=True, text=True)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(expected, self._stated(done.stdout, "brew"))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C1: A control description the loader refuses is refused by the run, naming it, and no run proceeds on a partial or default control description.
    def test_a_control_description_the_loader_refuses_stops_the_steam_draw_naming_it(self):
        broken = os.path.join(self.workspace.name, "broken.params")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("definitely.not.a.parameter = 1.0\n")
        for named in (broken, os.path.join(self.workspace.name, "absent.params")):
            with self.subTest(named=named):
                done = self._steam(OPTION, named)
                self.assertNotEqual(0, done.returncode)
                self.assertIn(named, done.stderr)
                self.assertNotIn("HOST ", done.stdout)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C1: no run proceeds on a partial or default control description
    def test_a_misspelt_or_unfinished_option_is_refused_rather_than_run_without_it(self):
        for trailing in ([OPTION], ["--control-descripton", DESCRIPTION],
                         [OPTION, DESCRIPTION, "extra"]):
            with self.subTest(trailing=trailing):
                done = self._steam(*trailing)
                self.assertEqual(2, done.returncode)
                self.assertNotIn("HOST ", done.stdout)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C3: reading those lines rather than writing the claim
    def test_a_draw_that_finishes_without_stating_its_control_is_not_read(self):
        done = subprocess.CompletedProcess([], 0, "HOST done\n", "")
        with self.assertRaises(cross_tier.CrossTierError):
            cross_tier.stated_control_description(
                sweep.parse_steam(done.stdout), done, "the steam draw")


def _never_feeding(machines):
    """subprocess.run with every steam draw of a machine whose file name starts
    with `machines` printing a trajectory on which the feed never engaged."""
    real = subprocess.run

    def run(command, *args, **keywords):
        completed = real(command, *args, **keywords)
        if "--steam-draw" in command and os.path.basename(command[1]).startswith(machines):
            completed.stdout = re.sub(r"(?m)^(HOST steam-trajectory .* feed=)\d+", r"\g<1>0",
                                      completed.stdout)
        return completed

    return mock.patch.object(subprocess, "run", side_effect=run)


class AHeldCornerTheControlCannotCarryIsRecorded(_Analyses):

    def _steam_run(self, block_c, feed):
        at = sweep.closed_loop.QUANTITY_KEYS.index("steam-c")
        quantities = [0.0] * len(sweep.closed_loop.QUANTITY_KEYS)
        quantities[at] = block_c
        return {"trajectory": [{"interval": 0, "demand_milli_ml_per_s": 1000,
                                "feed_permille": feed, "quantities": quantities}],
                "delivered": [1.0]}

    def _record(self, run):
        brew = {"trajectory": [], "delivered": [93.0] * 4}
        window = [0, 1, 2, 3]
        steam = dict(run, delivered=[1.0] * 4)
        return stability._corner_record(
            "steam.x", "low", {"steam.x": 1.0}, {sweep.BREW_SIDE: brew, sweep.STEAM_SIDE: steam},
            {sweep.BREW_SIDE: brew, sweep.STEAM_SIDE: steam},
            {side: window for side in SIDES}, {side: window for side in SIDES},
            {side: 1.0 for side in SIDES}, {side: 0.1 for side in SIDES}, 200.0, "written")

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A perturbed steam corner whose block crosses the protection temperature the steam grammar records is recorded as a finding with no settling verdict rather than stopping the analysis, and the corner's overall verdict reads as not settled, never as settled on its coffee side alone. A held corner that is never fed is recorded as such.
    def test_a_corner_past_the_protection_temperature_or_never_fed_is_not_settled(self):
        for run, expected in ((self._steam_run(200.0, 5), stability.PAST_PROTECTION),
                              (self._steam_run(150.0, 0), stability.NEVER_FED)):
            with self.subTest(expected=expected):
                record = self._record(run)
                self.assertEqual(stability.SETTLED,
                                 record["sides"][sweep.BREW_SIDE]["verdict"])
                self.assertNotIn(sweep.STEAM_SIDE, record["sides"])
                self.assertEqual(expected, stability._verdict_of(record))
                self.assertTrue(expected.startswith("not settled"))
                self.assertEqual(expected, stability._verdict_cell(record, sweep.STEAM_SIDE))
                self.assertEqual(
                    [(sweep.STEAM_SIDE, expected)],
                    [(side, found["verdict"])
                     for _, side, found in stability.unsettled({"corners": [record]})])
        self.assertEqual(stability.SETTLED,
                         stability._verdict_of(self._record(self._steam_run(199.0, 5))))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: is recorded as a finding with no settling verdict rather than stopping the analysis; the unperturbed reference crossing it still stops the run.
    def test_the_stability_record_reports_such_a_corner_as_a_control_finding(self):
        found, _ = self.of("stability")
        record = dict(found["corners"][0])
        record["sides"] = {sweep.BREW_SIDE: record["sides"][sweep.BREW_SIDE]}
        record["unjudged"] = {sweep.STEAM_SIDE: (stability.PAST_PROTECTION, "carried to 201 C")}
        record["verdict"] = stability._verdict_of(record)
        text = stability.report_text(dict(found, corners=[record] + found["corners"][1:],
                                          steam_block_peak_c=201.0))
        self.assertIn("Control finding: carried to 201 C", text)
        self.assertIn("Control finding: the hottest steam run's block reached 201.0 C", text)
        self.assertEqual(stability.PAST_PROTECTION,
                         stability.verdict_rows(text)[0]["steam_verdict"])
        with mock.patch.object(stability, "steam_block_peak_c", return_value=1000.0):
            with _trimmed_coefficients(), tempfile.TemporaryDirectory() as workspace:
                with self.assertRaises(stability.StabilityError) as stopped:
                    stability.run(executable=EXECUTABLE, workspace=workspace)
        self.assertIn("unperturbed", str(stopped.exception))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses, or that is never fed, is recorded as such rather than stopping the analysis.
    def test_the_protection_margin_records_a_held_corner_that_never_fed(self):
        real = margin.steam_verdict
        calls = []

        def never_fed(findings, course, floor, ceiling):
            calls.append(findings)
            if len(calls) == 1:
                raise sweep.NeverFed("never fed")
            return real(findings, course, floor, ceiling)

        with _trimmed_mapping(), tempfile.TemporaryDirectory() as workspace, \
                mock.patch.object(margin, "steam_verdict", side_effect=never_fed), \
                mock.patch.object(margin, "widening_that_binds", return_value={
                    "coefficient": "none", "declared": 0.0, "widened_to": 0.0}):
            found = margin.run(executable=EXECUTABLE, workspace=workspace)
        self.assertEqual([], found["steam_verdicts"])
        self.assertEqual([margin.STEAM_SIDE], [side for side, _, _ in found["refused"]])
        self.assertIn("never fed", found["refused"][0][2])
        self.assertIn("never fed", margin.report_text(found))

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses is recorded as such rather than stopping the analysis.
    def test_a_machine_refusal_is_told_apart_from_a_control_path_one(self):
        machine = ("steam draw: the machine could not be initialised: parameter steam.x is "
                   "refused (fault 8)\n")
        loader = ("host exercise: parameter description /w/machine.params refused: steam.x "
                  "(fault 4, line 3)\n")
        control = ("steam draw: the steam control path could not be brought up: parameter "
                   "steam.x is refused (fault 8)\n")
        command = ["draw", "/w/machine.params"]
        for line, by_machine in ((machine, True), (loader, True), (control, False),
                                 (loader.replace("/w/machine", "/w/control"), False)):
            with self.subTest(line=line):
                refusal = cross_tier.refusal_of(
                    subprocess.CompletedProcess(command, 1, "", line), "message")
                self.assertEqual(by_machine, refusal.by_machine)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses, or that is never fed, is recorded as such rather than stopping the analysis.
    def test_the_identifiability_record_names_what_the_drifted_reading_could_not_run(self):
        coupled, _ = self.of("sweep")
        held, _ = self.of("drifted")
        finding = identifiability.determine(coupled)
        identified = [record["coefficient"] for record in finding["determination"]
                      if record["in_scope"]
                      and record["verdict"] == identifiability.IDENTIFIABLE]
        gone = (identified or finding["scoped"])[0]
        one_end = next(entry["coefficient"] for entry in held["swept"]
                       if entry["coefficient"] != gone)
        swept = [dict(entry, reaches_outlet=True,
                      refused=[("high", sweep.STEAM_SIDE, "machine said no to high")])
                 if entry["coefficient"] == one_end else entry
                 for entry in held["swept"] if entry["coefficient"] != gone]
        drifted = dict(held, swept=swept, unweighed=held["unweighed"] + [
            (gone, sweep.REFUSED_BY_THE_MACHINE, "machine said no to both")])
        drifted_finding = identifiability.determine(drifted)
        text = identifiability.report_text(coupled, finding, drifted, drifted_finding)
        self.assertIn("- `%s`, high corner, steam side: machine said no to high" % one_end, text)
        self.assertIn("taken from its other end alone", text)
        self.assertIn("- `%s`: machine said no to both" % gone, text)
        self.assertIn("refused these coefficients at both ends", text)
        # Never run drifted, so not reported as something the drifted reading
        # looked at and found nothing of.
        self.assertNotIn(gone, [entry["coefficient"] for entry in
                                identifiability.hidden_by_drift(finding, drifted_finding)])
        self.assertNotIn("In scope only when the machine is built differently: `%s`" % gone, text)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses is recorded as such rather than stopping the analysis.
    def test_the_held_reading_records_a_coefficient_the_machine_refuses_at_both_ends(self):
        real = subprocess.run
        coupled, _ = self.of("sweep")
        refused = ("steam draw: the machine could not be initialised: parameter steam.x is "
                   "refused (fault 8)\n")

        def run(command, *args, **keywords):
            if "--steam-draw" in command and os.path.basename(command[1]).startswith(TRIMMED[0]):
                return subprocess.CompletedProcess(command, 1, "", refused)
            return real(command, *args, **keywords)

        with _trimmed_coefficients(), tempfile.TemporaryDirectory() as workspace, \
                mock.patch.object(subprocess, "run", side_effect=run):
            found = sweep.run(executable=EXECUTABLE, workspace=workspace,
                              control_description=coupled["description"])
        self.assertIn((TRIMMED[0], sweep.REFUSED_BY_THE_MACHINE),
                      [(name, condition) for name, condition, _ in found["unweighed"]])
        self.assertNotIn(TRIMMED[0], [entry["coefficient"] for entry in found["swept"]])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses, or that is never fed, is recorded as such rather than stopping the analysis.
    def test_a_held_sweep_corner_that_never_fed_reaches_both_records(self):
        coupled, _ = self.of("sweep")
        corner = "%s-high" % TRIMMED[0]
        with _trimmed_coefficients(), _never_feeding(corner), \
                tempfile.TemporaryDirectory() as workspace:
            held = identifiability.drifted_sweep(dict(coupled, workspace=workspace))
        self.assertEqual([(TRIMMED[0], "high")], sweep.never_fed_corners(held))
        dominance = sweep.report_text(held)
        self.assertIn("drew and never fed the block", dominance)
        self.assertIn("- `%s`, high corner\n" % TRIMMED[0], dominance)
        text = identifiability.report_text(coupled, identifiability.determine(coupled), held,
                                           identifiability.determine(held))
        self.assertIn("these steam corners drew and never fed the block: `%s` at its high corner, "
                      "%s." % (TRIMMED[0], identifiability.DRIFTED), text)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses, or that is never fed, is recorded as such rather than stopping the analysis.
    def test_a_margin_one_unit_re_run_that_never_feeds_is_a_changed_verdict(self):
        with _trimmed_mapping(), _never_feeding("one-unit-"), \
                tempfile.TemporaryDirectory() as workspace, \
                mock.patch.object(margin, "widening_that_binds", return_value={
                    "coefficient": "none", "declared": 0.0, "widened_to": 0.0}):
            found = margin.run(executable=EXECUTABLE, workspace=workspace)
        which = found["steam_verdicts"][0]["corner"]["which"]
        steam = found["sensitivity"]["steam"]
        self.assertEqual([(which, "above"), (which, "below")], steam["verdict_changes"])
        self.assertEqual(0, steam["compared"])

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A perturbed steam corner whose block crosses the protection temperature the steam grammar records is recorded as a finding with no settling verdict rather than stopping the analysis. A held corner that is never fed is recorded as such.
    def test_a_stability_one_unit_re_run_that_never_feeds_is_a_changed_verdict(self):
        name = TRIMMED[0]
        with _trimmed_coefficients(), _never_feeding("one-unit-%s-high-above" % name), \
                tempfile.TemporaryDirectory() as workspace:
            found = stability.run(executable=EXECUTABLE, workspace=workspace)
        self.assertIn((name, "high", "above"),
                      found["sensitivity"][sweep.STEAM_SIDE]["verdict_changes"])
        self.assertNotIn((name, "high", "below"),
                         found["sensitivity"][sweep.STEAM_SIDE]["verdict_changes"])


if __name__ == "__main__":
    unittest.main()
