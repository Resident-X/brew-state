"""How hot each thermoblock's casting gets while the controller holds its heater,
and what the controller boards' figures record quotes of it.

The analysis itself is in emulation/tools/run_casting_peak.py, which runs the
shipped control path through warm-up, the hold, each delivery, the recovery
after it and a delivery started on the next interval, at every corner the
control path's own enumeration names. This suite is what judges the answer, and
what keeps the committed record, and the figures record that quotes it, from
drifting away from the method that produced it.

Questions that need only the method's own arithmetic are asked of synthetic
series and files, and cost nothing. The ones that ask what the control path
does run it once, on first use, and share the run.
"""

import copy
from unittest import mock
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
EMULATION_DIR = os.path.abspath(os.path.join(HERE, ".."))
FIRMWARE_DIR = os.path.abspath(os.path.join(EMULATION_DIR, ".."))
REPOSITORY_DIR = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))

sys.path.insert(0, os.path.join(EMULATION_DIR, "tools"))

import run_casting_peak as casting  # noqa: E402
import run_cross_tier_check as cross_tier  # noqa: E402
import run_parameter_sweep as sweep  # noqa: E402

#: The controller boards' figures record, which quotes the peaks, states the
#: proof-of-life removal interval as chosen and keeps its ceiling pending.
FIGURES_RECORD = os.path.join(REPOSITORY_DIR, "docs", "sunbeam-em7000",
                              "controller-board-design-constraints.md")

#: How far apart a committed peak and the one now produced may be and still be
#: the same figure. The byte-for-byte comparison of the committed record is what
#: refuses a stale one; the row-by-row comparisons that use this run beside it
#: and name the peak that differs. A tenth of a kelvin is the last digit the
#: record is written to.
FIGURE_TOLERANCE_C = 0.15

FINDINGS = None


def _findings():
    """The whole analysis, run on first use and shared."""
    global FINDINGS
    if FINDINGS is None:
        FINDINGS = casting.run_once()
    return FINDINGS


def _text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _committed_record():
    return _text(casting.REPORT_PATH)


def _printed(channel, series, kind="HOST trajectory"):
    """The lines an artefact prints for a casting series, one per control interval."""
    return "\n".join("%s interval=%d %s=%r" % (kind, at, channel, value)
                     for at, value in enumerate(series)) + "\n"


def _draw_of(channel, series_of, printed_channel=None, trim=0):
    """A synthetic draw that returns `series_of(course)` and prints it, or
    prints it as `printed_channel`, or prints fewer intervals than it parsed."""
    def draw(course):
        series = series_of(course)
        return {"channels": {channel: series},
                "stdout": _printed(printed_channel or channel, series[:len(series) - trim])}
    return draw


def _ready_milli(declaration):
    """The ready temperature a steam declaration file commands, in milli-degrees."""
    return casting.sweep._declared_figure(
        declaration, casting.sweep._declared_word(casting.sweep.STEAM_DECLARATION_HEADER,
                                                  casting.STEAM_READY_MACRO))


def _runs(side):
    return [run for run in _findings()["runs"] if run["side"] == side]


class ThePeakIsFoundAcrossEveryPhaseAndEveryCorner(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the highest casting temperature
    the plant model reaches while the controller holds a heater, found across
    every operating phase the controller commands and across the declared
    corners of the model's coefficients.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: found across every operating
    # phase the controller commands: warm-up from a cold machine, holding at it
    # with no draw until settled, each delivery that heater serves, recovery
    # after each delivery, and each delivery started back-to-back after each of
    # its deliveries. The phases partition the run, so no interval is left out
    # of the peak by belonging to none, and each run goes through them in order.
    def test_every_phase_is_run_for_each_thermoblock_and_the_phases_cover_every_interval(self):
        for side in (casting.COFFEE, casting.STEAM):
            for run in _runs(side):
                with self.subTest(side=side, kind=run["kind"], corner=run["corner"] and
                                  run["corner"]["which"]):
                    phases = run["phases"]
                    self.assertEqual(0, phases[0]["start"])
                    self.assertEqual(run["intervals"], phases[-1]["end"])
                    for before, after in zip(phases, phases[1:]):
                        self.assertEqual(before["end"], after["start"],
                                         "the phases leave an interval in none of them")
                    names = [phase["phase"] for phase in phases]
                    self.assertEqual(
                        [casting.WARM_UP, casting.HOLD], names[:2],
                        "a run begins cold and must come to rest before its first delivery")
                    expected = [casting.DELIVERY, casting.RECOVERY, casting.DELIVERY,
                                casting.BACK_TO_BACK, casting.RECOVERY_AFTER_BACK_TO_BACK]
                    self.assertEqual(expected * len(run["levels"]), names[2:])
                    for index, level in enumerate(run["levels"]):
                        block = phases[2 + index * len(expected):2 + (index + 1) * len(expected)]
                        for phase in block:
                            if phase["phase"] in (casting.DELIVERY, casting.BACK_TO_BACK):
                                self.assertEqual(level, phase["level"])
                            else:
                                self.assertEqual(0, phase["level"])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: each delivery that heater serves
    # (coffee and hot water on the coffee thermoblock, a steam draw on the steam
    # thermoblock), each heater on its own.
    def test_each_delivery_a_heater_serves_is_run_on_that_heater_alone(self):
        self.assertEqual({casting.COFFEE, casting.HOT_WATER},
                         {run["kind"] for run in _runs(casting.COFFEE)})
        self.assertEqual({casting.STEAM}, {run["kind"] for run in _runs(casting.STEAM)})
        self.assertEqual(set(casting.COFFEE_LEVELS),
                         {phase["level"] for run in _runs(casting.COFFEE)
                          for phase in run["phases"] if phase["phase"] == casting.DELIVERY})
        self.assertGreater(len(set(casting.COFFEE_LEVELS)), 1,
                           "a delivery at one pump level cannot show the recovery getting "
                           "hotter as the heater spends longer at its limit")

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the corners are the control
    # path's own enumeration: each end of each coefficient carrying a declared
    # error, run on its own, plus each stated joint corner.
    def test_the_corners_run_are_the_control_paths_own_enumeration(self):
        found = _findings()
        for side, enumerated in ((casting.COFFEE, found["shipped"]["corners"]),
                                 (casting.STEAM, found["shipped"]["steam_corners"])):
            ran = {corner["which"] for corner in enumerated if corner["ran"]}
            refused = {entry["corner"]["which"] for entry in found["refused_steam_machines"]
                       if side == casting.STEAM}
            self.assertEqual(ran - refused, {run["corner"]["which"] for run in _runs(side)
                                             if run["corner"] is not None},
                             "a corner the enumeration covers was neither run nor listed as "
                             "refused by the machine, or one it does not cover was run")
            self.assertEqual({corner["which"] for corner in enumerated}, ran,
                             "a corner the enumeration covers produced no machine, and the "
                             "record was written all the same")
            self.assertTrue(any(corner["joint"] for corner in enumerated),
                            "the enumeration carries no joint corner to run")
            self.assertEqual(len({run["kind"] for run in _runs(side)}),
                             len([run for run in _runs(side) if run["corner"] is None]),
                             "the machine at the declared coefficients is run once for each "
                             "delivery it serves, and not otherwise")

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the corners are the control path's own enumeration: a
    # corner that produced no machine stops the analysis, naming the corner,
    # rather than leaving the figure the worst over fewer corners than the
    # enumeration covers. Driven through run() with an enumeration holding one.
    def test_a_corner_that_cannot_run_stops_the_analysis_and_names_it(self):
        corner = {"which": 7, "ran": False, "joint": False, "end": "high",
                  "writes": ["brew.thermal_mass_j_per_k"], "factor": 1.1}
        shipped = {"target_c": 99.9, "steam_highest_c": 186.0, "corners": [corner],
                   "steam_corners": []}
        with mock.patch.object(casting.margin, "margin_record", return_value=shipped):
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(casting.CastingError) as caught:
                    casting.run(executable="unused", workspace=directory)
        self.assertIn("corner 7", str(caught.exception))
        self.assertIn("brew.thermal_mass_j_per_k", str(caught.exception))
        self.assertIn(casting.COFFEE, str(caught.exception))
        with self.assertRaises(casting.CastingError) as caught:
            casting.require_ran(casting.STEAM, corner)
        self.assertIn("steam", str(caught.exception))
        self.assertIn("corner 7", str(caught.exception))
        casting.require_ran(casting.STEAM, dict(corner, ran=True))

    def _steam_corner(self, which, end="low"):
        """A corner of the steam enumeration that produced a machine, over a
        coefficient the shipped description states."""
        return {"which": which, "ran": True, "joint": False, "end": end,
                "writes": ["steam.heater_power_w"], "factor": 0.9 if end == "low" else 1.1}

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: the casting peak analysis runs every enumerated steam corner whose machine the loader admits, at the ready target the declared description admits, with no per-corner control-side admission reading and no corner dropped for a control-path refusal of the corner's own description; a corner the machine itself refuses is reported as refused by the machine.
    def test_a_corner_the_machine_refuses_is_recorded_with_its_reason_and_the_run_continues(self):
        refused = self._steam_corner(11)
        kept = self._steam_corner(12, "high")
        reason = "parameter steam.initial_inventory_ml is refused (fault 8)"
        base = self._shipped([refused, kept])

        def refuse(written):
            if os.path.basename(written).startswith("corner-%d-" % refused["which"]):
                raise casting.sweep.SteamDrawRefused("refused", reason, None, True)

        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(casting.margin, "margin_record", return_value=base) as reading:
                found, asked = self._run_stubbed(directory, refuse)
            text = "\n".join(casting.refused_corner_lines(found))
        self.assertEqual(1, reading.call_count,
                         "the corner's own description was read for what the control admits")
        self.assertEqual([{"corner": refused, "reason": reason}], found["refused_steam_machines"])
        ran = {run["corner"]["which"] for run in found["runs"]
               if run["side"] == casting.STEAM and run["corner"] is not None}
        self.assertEqual({kept["which"]}, ran)
        self.assertEqual({186000}, {ready for _, ready, _ in asked},
                         "a corner was commanded at something other than the declared target")
        self.assertIn("**1 of the 2 steam corners were not run, because the machine itself "
                      "refuses them.**", text)
        self.assertIn(reason, text)
        self.assertIn("worst over the other 1 steam corners", text)
        self.assertNotIn("None of the", text)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: no corner dropped for a control-path refusal of the corner's own description
    def test_a_control_path_refusal_at_a_held_corner_stops_the_run(self):
        base = self._shipped([self._steam_corner(14)])

        def refuse(written):
            if os.path.basename(written).startswith("corner-"):
                raise casting.sweep.SteamDrawRefused("refused", "parameter x is refused (fault 8)")

        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(casting.margin, "margin_record", return_value=base):
                with self.assertRaises(casting.sweep.SteamDrawRefused):
                    self._run_stubbed(directory, refuse)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C2: no corner dropped for a control-path refusal of the corner's own description
    def test_a_corner_machine_the_loader_admits_is_recorded_as_excluding_none(self):
        base = self._shipped([self._steam_corner(13)])
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(casting.margin, "margin_record", return_value=base):
                found, _ = self._run_stubbed(directory)
            text = "\n".join(casting.refused_corner_lines(found))
        self.assertEqual([], found["refused_steam_machines"])
        self.assertEqual([], found["unfed_steam_corners"])
        self.assertEqual([], found["unsettled_steam_corners"])
        self.assertIn("None of the 1 steam corners was excluded", text)
        self.assertNotIn("Control finding", text)

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses, or that is never fed, is recorded as such rather than stopping the analysis.
    def test_a_held_corner_that_never_fed_or_never_settled_is_recorded_and_the_run_continues(self):
        unfed = self._steam_corner(15)
        unsettled = self._steam_corner(16, "high")
        base = self._shipped([unfed, unsettled])

        def feed(written):
            return 0 if os.path.basename(written).startswith("corner-%d-" % unfed["which"]) else 5

        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(casting.margin, "margin_record", return_value=base):
                found, _ = self._run_stubbed(
                    directory, feed=feed,
                    unsettled=lambda name: name.endswith("-%d" % unsettled["which"]))
            text = "\n".join(casting.refused_corner_lines(found))
        self.assertEqual([unfed], found["unfed_steam_corners"])
        self.assertEqual([unsettled], [e["corner"] for e in found["unsettled_steam_corners"]])
        self.assertIn("corner 15", text)
        self.assertIn("never fed", text)
        self.assertIn("did not settle", text)
        self.assertEqual({unfed["which"], unsettled["which"]},
                         {run["corner"]["which"] for run in found["runs"]
                          if run["side"] == casting.STEAM and run["corner"] is not None})

    # SOL-STEAM-ANALYSES-HOLD-THE-STEAM-CONTROL-AT-THE-DECLARED-DESCRIPTION.C4: A held corner that the machine itself refuses is recorded as such rather than stopping the analysis.
    def test_a_coffee_corner_the_machine_refuses_is_recorded_and_the_run_continues(self):
        refused, kept = ({"which": which, "ran": True, "joint": False, "end": end,
                          "writes": ["brew.thermal_mass_j_per_k"], "factor": factor}
                         for which, end, factor in ((21, "low", 0.9), (22, "high", 1.1)))
        base = dict(self._shipped([]), corners=[refused, kept])
        reason = "parameter brew.thermal_mass_j_per_k is refused (fault 8)"

        def refusing(by_machine, at):
            def refuse(written):
                if os.path.basename(written).startswith(at):
                    raise casting.cross_tier.ControlPathRefused("refused", reason, None,
                                                                by_machine)
            return refuse

        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(casting.margin, "margin_record", return_value=base):
                found, _ = self._run_stubbed(directory,
                                             refuse_brew=refusing(True, "corner-21-"))
                text = "\n".join(casting.refused_corner_lines(found))
                with self.assertRaises(casting.cross_tier.ControlPathRefused):
                    self._run_stubbed(directory, refuse_brew=refusing(False, "corner-21-"))
        self.assertEqual([{"corner": refused, "reason": reason}],
                         found["refused_coffee_machines"])
        self.assertEqual({kept["which"]},
                         {run["corner"]["which"] for run in found["runs"]
                          if run["side"] == casting.COFFEE and run["corner"] is not None})
        self.assertIn("**1 of the 2 coffee corners were not run, because the machine itself "
                      "refuses them.**", text)
        self.assertIn("worst over the other 1 coffee corners", text)
        self.assertIn(reason, text)

    def _shipped(self, steam_corners):
        return {"target_c": 99.9, "steam_highest_c": 186.0, "steam_ready_c": 180.0,
                "margin": {"sensing_error_c": 2.0}, "steam_margin": {"sensing_error_c": 2.0},
                "corners": [], "steam_corners": steam_corners}

    def _run_stubbed(self, workspace, refuse=None, feed=None, unsettled=None,
                     refuse_brew=None):
        """run() with every draw stubbed and the margin reading already patched
        by the caller. Comes back with the findings and, per steam draw, its
        machine, the ready temperature commanded and its control description."""
        asked = []

        def result():
            return {"series": [], "phases": [{"phase": casting.WARM_UP, "level": 0, "start": 0,
                                               "end": 10}], "hold_c": 90.0, "peak_c": 95.0,
                    "peak_at": 0, "lengthened": 1, "intervals": 10, "printed_peak_c": 95.0}

        def phased(draw, levels, hold, delivery, recovery, channel):
            found = draw([(100, 0)])
            if unsettled and unsettled(found["name"]):
                raise casting.Unsettled("a run still had not settled", result())
            return result()

        def brew(executable, written, limits, course, scale, name, control_description=None,
                 target_c=None):
            if refuse_brew:
                refuse_brew(written)
            return {"description": written, "control_description": control_description,
                    "name": name}

        def steam(executable, written, limits, ready, ambient, course, name,
                  control_description=None):
            if refuse:
                refuse(written)
            asked.append((written, _ready_milli(ready), control_description))
            series = [100.0] * len(course)
            return {"channels": {"steam-c": series},
                    "stdout": _printed("steam-c", series, "HOST steam-trajectory"),
                    "description": written, "control_description": control_description,
                    "name": name,
                    "trajectory": [{"interval": 0, "demand_milli_ml_per_s": 1000,
                                    "feed_permille": feed(written) if feed else 5}]}

        with mock.patch.object(casting, "run_phased", side_effect=phased), \
                mock.patch.object(casting.sweep, "brew_draw", side_effect=brew), \
                mock.patch.object(casting.sweep, "steam_draw", side_effect=steam):
            return casting.run(executable="unused", workspace=workspace), asked

    def _run_with_stubbed_draws(self, shipped, workspace):
        """run() end to end with the margin reading supplied and every draw
        stubbed, returning the channels the casting was read from."""
        channels = []
        base = self._shipped([])
        base.update(shipped)

        def noting(draw, levels, hold, delivery, recovery, channel):
            channels.append(channel)
            return phased(draw, levels, hold, delivery, recovery, channel)

        def phased(draw, levels, hold, delivery, recovery, channel):
            draw([(100, 0)])
            return {"series": [], "phases": [{"phase": casting.WARM_UP, "level": 0, "start": 0,
                                               "end": 10}], "hold_c": 90.0, "peak_c": 95.0,
                    "peak_at": 0, "lengthened": 1, "intervals": 10, "printed_peak_c": 95.0}

        def brew(executable, written, limits, course, scale, name, control_description=None,
                 target_c=None):
            return {"description": written, "control_description": control_description}

        def steam(executable, written, limits, ready, ambient, course, name,
                  control_description=None):
            series = [100.0] * len(course)
            return {"channels": {"steam-c": series},
                    "stdout": _printed("steam-c", series, "HOST steam-trajectory"),
                    "description": written, "control_description": control_description,
                    "trajectory": [{"interval": 0, "demand_milli_ml_per_s": 1000,
                                    "feed_permille": 5}]}

        with mock.patch.object(casting.margin, "margin_record", return_value=base), \
                mock.patch.object(casting, "run_phased", side_effect=noting), \
                mock.patch.object(casting.sweep, "brew_draw", side_effect=brew), \
                mock.patch.object(casting.sweep, "steam_draw", side_effect=steam):
            return channels, casting.run(executable="unused", workspace=workspace)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: each side reads its own casting channel: the coffee
    # path the brew channel and the steam path the steam one, derived from the
    # side and not passed as a free string at the call site; and the draw-length
    # runs read the steam channel too, or the stubbed draw has no such series.
    def test_each_side_reads_its_own_casting_channel(self):
        self.assertEqual({"coffee": "brew-c", "steam": "steam-c"}, casting.CASTING_CHANNEL)
        with tempfile.TemporaryDirectory() as directory:
            channels, found = self._run_with_stubbed_draws({}, directory)
        self.assertEqual(["brew-c", "brew-c", "steam-c"], channels)
        self.assertEqual(len(casting.STEAM_DRAW_SECONDS), len(found["steam_lengths"]))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the digests run() prints are exactly the inputs the
    # record lists, so a file read and not listed cannot go unpinned.
    def test_run_digests_exactly_the_listed_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            _, found = self._run_with_stubbed_draws({}, directory)
        self.assertEqual(set(casting.input_paths(found)), set(found["digests"]))
        self.assertEqual([key for _, key in casting.INPUTS],
                         [key for _, key in casting.INPUTS if found[key] in found["digests"]])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: an unrun corner in the steam enumeration stops run()
    # at the steam call site, naming the steam side.
    def test_an_unrun_steam_corner_stops_run(self):
        corner = {"which": 9, "ran": False, "joint": False, "end": "low",
                  "writes": ["steam.heater_power_w"], "factor": 0.9}
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(casting.CastingError) as caught:
                self._run_with_stubbed_draws({"steam_corners": [corner]}, directory)
        self.assertIn("steam", str(caught.exception))
        self.assertIn("corner 9", str(caught.exception))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the corners are run as machines,
    # not as labels. The coffee casting's thermal mass at its low end heats
    # faster under the same heater and runs further past the target; a run whose
    # corner machine was the declared one would report the same peak.
    def test_a_corner_is_run_as_the_machine_it_names(self):
        by_corner = {}
        for run in _runs(casting.COFFEE):
            if run["kind"] != casting.COFFEE:
                continue
            key = "nominal" if run["corner"] is None else (
                tuple(run["corner"]["writes"]), run["corner"]["end"])
            by_corner[key] = run
        low_mass = by_corner[(("brew.thermal_mass_j_per_k",), "low")]
        high_mass = by_corner[(("brew.thermal_mass_j_per_k",), "high")]
        nominal = by_corner["nominal"]
        self.assertGreater(low_mass["peak_c"], nominal["peak_c"] + 1.0)
        self.assertLess(high_mass["peak_c"], nominal["peak_c"] - 1.0)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the figure is the worst single
    # corner. It is one run's peak, and not a sum of what each corner adds to
    # the declared machine's.
    def test_the_figure_is_the_worst_single_corner_and_not_a_sum(self):
        for side in (casting.COFFEE, casting.STEAM):
            runs = _runs(side)
            figure = _findings()["figures"][side]
            self.assertEqual(max(run["peak_c"] for run in runs), figure["peak_c"])
            self.assertIn(figure["peak_c"], [run["peak_c"] for run in runs])
            nominal = next(run for run in runs if run["corner"] is None)
            additions = [run["peak_c"] - nominal["peak_c"] for run in runs
                         if run["kind"] == nominal["kind"] and run["peak_c"] > nominal["peak_c"]]
            self.assertGreater(len(additions), 1, "fewer than two corners add anything")
            self.assertLess(figure["peak_c"], nominal["peak_c"] + sum(additions),
                            "the figure is as large as every corner's addition summed")

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a worst corner is chosen by peak
    # whichever way the runs are ordered, and ties are broken by order.
    def test_the_worst_run_is_the_highest_wherever_it_falls(self):
        runs = [{"peak_c": peak, "at": at} for at, peak in enumerate((3.0, 9.0, 4.0, 9.0, 1.0))]
        self.assertEqual(1, casting.worst_run(runs)["at"])
        self.assertEqual(3, casting.worst_run(list(reversed(runs)))["at"])
        self.assertEqual(0, casting.worst_run(runs[:1])["at"])
        with self.assertRaises(casting.CastingError):
            casting.worst_run([])


class EachDeliveryIsCommandedAtTheHighestTargetTheControlPathAdmits(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: at the highest target its
    control path admits for each delivery it serves, read from the control
    path's own admission rather than chosen.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the coffee target is the one the
    # loop's own admission narrows to, and the loop does refuse a target above
    # it: a draw commanded at the boiling point it stops at is refused outright.
    def test_the_coffee_target_is_the_highest_the_loop_admits_and_nothing_above_it(self):
        found = _findings()
        executable, description, limits = found["executable"], found["description"], found["limits"]
        for run in _runs(casting.COFFEE):
            if run["kind"] == casting.COFFEE:
                self.assertEqual(found["shipped"]["target_c"], run["target_c"])
        scale = cross_tier.converter_scale()
        ceiling = found["shipped"]["target_c"]
        # A target the loop admits runs.
        sweep.brew_draw(executable, description, limits, [(sweep.INTERVAL_MS, 0)] * 10, scale,
                        "casting-peak-test-admitted", control_description=description,
                        target_c=ceiling)
        # The boiling point it stops just short of is refused before the draw
        # begins.
        self.assertLess(ceiling, 100.0)
        self.assertGreater(ceiling, 100.0 - 0.001)
        with self.assertRaises(cross_tier.CrossTierError):
            sweep.brew_draw(executable, description, limits, [(sweep.INTERVAL_MS, 0)] * 10,
                            scale, "casting-peak-test-refused", control_description=description,
                            target_c=100.0)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: hot water is served at the
    # drinking point, whose window the control path refuses a target at or above
    # the ceiling of. The target is read out of the declaration that states the
    # ceiling, so a replacement declaration moves it, and it is the number just
    # under the ceiling, which the loop's single-precision comparison admits.
    def test_the_hot_water_target_is_read_from_the_declared_drinking_ceiling(self):
        found = _findings()
        ceiling = casting.drinking_ceiling_c(found["tolerance"])
        target = found["coffee_targets"][casting.HOT_WATER]
        self.assertLess(target, ceiling)
        self.assertGreater(target, ceiling - 0.001)
        self.assertEqual(casting.float32_below(ceiling), target)
        for run in _runs(casting.COFFEE):
            if run["kind"] == casting.HOT_WATER:
                self.assertEqual(target, run["target_c"])

        with tempfile.TemporaryDirectory() as directory:
            elsewhere = os.path.join(directory, "tolerance.declaration")
            with open(found["tolerance"], encoding="utf-8") as handle:
                text = handle.read()
            replaced = re.sub(r"(drinking-temperature-ceiling\s*=\s*)\d+", r"\g<1>90000", text)
            self.assertNotEqual(text, replaced)
            with open(elsewhere, "w", encoding="utf-8") as handle:
                handle.write(replaced)
            moved = casting.targets_admitted(found["shipped"], elsewhere)
            self.assertEqual(casting.float32_below(90.0), moved[casting.HOT_WATER])
            self.assertEqual(found["shipped"]["target_c"], moved[casting.COFFEE])

    def test_the_largest_single_precision_number_below_a_figure_is_the_next_one_down(self):
        import struct
        for value in (96.0, 100.0, 90.0, 1.0):
            below = casting.float32_below(value)
            self.assertLess(below, value)
            self.assertEqual(value, struct.unpack("<f", struct.pack("<f", value))[0])
            self.assertEqual(
                struct.unpack("<I", struct.pack("<f", value))[0] - 1,
                struct.unpack("<I", struct.pack("<f", below))[0])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the steam target is the highest
    # ready temperature the steam loop comes up at, and the loop does not come up
    # above it. No machine is run at more than the machine at the declared
    # coefficients admits, since the shipped loop commands no more.
    def test_the_steam_target_is_the_highest_the_loop_comes_up_at_and_it_refuses_above(self):
        found = _findings()
        highest = found["shipped"]["steam_highest_c"]
        runs = _runs(casting.STEAM)
        nominal = next(run for run in runs if run["corner"] is None)
        self.assertEqual(highest, nominal["target_c"])
        self.assertTrue(all(run["target_c"] <= highest for run in runs))
        self.assertGreater(highest, found["shipped"]["steam_ready_c"],
                           "the highest target is no higher than the declared one, so the "
                           "run is not at the highest the loop admits")

        scale = [(sweep.INTERVAL_MS, 0)] * 10
        with tempfile.TemporaryDirectory() as directory:
            def drawn(ready_c):
                declaration = casting.declaration_with_ready_temperature(
                    found["declaration"], int(round(ready_c * 1000.0)),
                    os.path.join(directory, "steam-%d.declaration" % int(ready_c * 1000)))
                return sweep.steam_draw(found["executable"], found["description"],
                                        found["limits"], declaration, 20.0, scale,
                                        "casting-peak-test-steam")
            self.assertTrue(drawn(highest)["completed"])
            with self.assertRaises(sweep.SweepError):
                drawn(highest + 0.5)

    def test_a_declaration_without_a_ready_temperature_cannot_be_rewritten(self):
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "empty.declaration")
            with open(source, "w", encoding="utf-8") as handle:
                handle.write("# nothing declared here\n")
            with self.assertRaises(casting.CastingError):
                casting.declaration_with_ready_temperature(
                    source, 125000, os.path.join(directory, "out.declaration"))


class TheDeclaredSensingErrorIsAddedToTheCastingTheRunsReport(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: each loop's declared sensing
    error is then added to the casting temperature the runs report, as a
    simultaneous degradation, and the figure reported for each thermoblock is
    that sum, with the sensing error it carries stated beside it.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the figure is the peak plus the
    # sensing error the control path's own margin carries for that loop.
    def test_the_figure_is_the_peak_plus_each_loops_declared_sensing_error(self):
        found = _findings()
        carried = {casting.COFFEE: found["shipped"]["margin"]["sensing_error_c"],
                   casting.STEAM: found["shipped"]["steam_margin"]["sensing_error_c"]}
        for side in (casting.COFFEE, casting.STEAM):
            figure = found["figures"][side]
            self.assertGreater(carried[side], 0.0, "the loop declares no sensing error")
            self.assertEqual(carried[side], figure["sensing_error_c"])
            self.assertAlmostEqual(figure["peak_c"] + carried[side], figure["figure_c"], places=6)
            self.assertGreater(figure["figure_c"], max(run["peak_c"] for run in _runs(side)))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and the record states the
    # sensing error beside the figure it carries.
    def test_the_record_states_the_sensing_error_beside_the_figure(self):
        rows = {row[0]: row for row in casting.figure_rows(_committed_record())}
        found = _findings()
        for side, label in ((casting.COFFEE, "Coffee thermoblock"),
                            (casting.STEAM, "Steam thermoblock")):
            peak, sensing, total = (float(cell) for cell in rows[label][1:4])
            self.assertAlmostEqual(found["figures"][side]["sensing_error_c"], sensing, places=6)
            self.assertAlmostEqual(peak + sensing, total, places=6)


class ThePeakIsTakenOverEveryReportedCastingTemperature(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the peak is taken over every
    casting temperature the runs report, once per control interval, and a test
    fails if the extraction reports a peak lower than any of them.
    """

    def _short_drawn(self):
        """A coffee draw and a steam draw, kept with the artefact's own output."""
        found = _findings()
        course = [(sweep.INTERVAL_MS, 0)] * 6000
        coffee = sweep.brew_draw(found["executable"], found["description"], found["limits"],
                                 course, cross_tier.converter_scale(), "casting-peak-test-short",
                                 control_description=found["description"],
                                 target_c=found["coffee_targets"][casting.COFFEE])
        steam = sweep.steam_draw(found["executable"], found["description"], found["limits"],
                                 found["declaration"], 20.0, course + [(sweep.INTERVAL_MS, 1000)]
                                 * 500, "casting-peak-test-short-steam")
        return (("brew-c", coffee), ("steam-c", steam))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the extraction is held against
    # what the artefact printed, line by line, read independently of the parsing
    # the runs go through; and the same comparison fails for an extraction that
    # samples the series or reports its first interval.
    def test_the_extraction_is_not_lower_than_any_casting_temperature_reported(self):
        def agrees(extract, series, reported):
            self.assertEqual(len(reported), len(series))
            return extract(series)[0] >= max(reported)

        def sampled(series):
            # Every fiftieth interval, starting so that the hottest one is not
            # among them: a lattice fixed at zero would catch a peak that
            # happens to fall on a multiple of fifty, and the comparison would
            # then have no extraction that misses to be shown to notice.
            hottest = series.index(max(series))
            return casting.peak_of(series[(hottest + 1) % 50::50])

        def the_first(series):
            return series[0], 0

        for channel, drawn in self._short_drawn():
            with self.subTest(channel=channel):
                series = drawn["channels"][channel]
                reported = casting.reported_castings(drawn["stdout"], channel)
                self.assertTrue(agrees(casting.peak_of, series, reported))
                peak, at = casting.peak_of(series)
                self.assertEqual(max(reported), peak)
                self.assertEqual(peak, series[at])
                for broken in (sampled, the_first):
                    self.assertFalse(
                        agrees(broken, series, reported),
                        "a comparison of the extraction with what was reported does not notice "
                        "an extraction that misses intervals")

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and one that stops short of the
    # last interval, or starts after the first, is caught by the same comparison
    # when the hot interval is the one it drops.
    def test_an_extraction_that_drops_an_end_of_the_series_is_caught(self):
        def without_the_last(series):
            return casting.peak_of(series[:-1])

        def without_the_first(series):
            return casting.peak_of(series[1:])

        for at in (0, 9):
            series = [20.0] * 10
            series[at] = 140.0
            self.assertEqual((140.0, at), casting.peak_of(series))
            broken = without_the_last if at == 9 else without_the_first
            self.assertLess(broken(series)[0], max(series))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and the extraction finds a
    # single hot interval wherever in a series it falls, over a window or over
    # all of it.
    def test_a_single_hot_interval_is_found_wherever_it_falls(self):
        for length in (2, 7, 1000):
            for at in sorted({0, 1, length // 2, length - 1}):
                series = [20.0] * length
                series[at] = 99.5
                with self.subTest(length=length, at=at):
                    self.assertEqual((99.5, at), casting.peak_of(series))
                    self.assertEqual((99.5, at), casting.peak_of(series, max(0, at - 1),
                                                                  min(length, at + 2)))
        self.assertEqual((5.0, 2), casting.peak_of([5.0, 1.0, 5.0], 1, 3))
        self.assertEqual((5.0, 0), casting.peak_of([5.0, 5.0]))
        with self.assertRaises(casting.CastingError):
            casting.peak_of([1.0, 2.0], 2, 2)
        with self.assertRaises(casting.CastingError):
            casting.peak_of([])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the peak of every run that sets a figure was held,
    # by the generator, against what the artefact printed for that run: the
    # count of readings is the course's, and the peak is the hottest printed.
    def test_every_run_that_sets_a_figure_was_held_against_what_the_artefact_printed(self):
        found = _findings()
        for run in found["runs"]:
            with self.subTest(side=run["side"], kind=run["kind"],
                              corner=run["corner"] and run["corner"]["which"]):
                self.assertEqual(run["peak_c"], run["printed_peak_c"])
                self.assertGreater(run["intervals"], 0)
        for side in (casting.COFFEE, casting.STEAM):
            self.assertGreaterEqual(found["figures"][side]["peak_c"],
                                    max(run["printed_peak_c"] for run in _runs(side)))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a producer that reads the wrong channel, or whose
    # parsed series is trimmed, is refused by the generator's own run path and
    # not reported; the same producer unbroken is accepted.
    def test_a_run_whose_series_disagrees_with_what_was_printed_is_refused(self):
        def rising(course):
            return [20.0 + 0.001 * at for at in range(len(course))]

        def settled(course):
            return [100.0] * len(course)

        def run_of(draw):
            return casting.run_phased(draw, (300,), 1500, 200, 1200, "x")

        self.assertEqual(100.0, run_of(_draw_of("x", settled))["printed_peak_c"])
        broken = {
            "printed as another channel": _draw_of("x", settled, printed_channel="y"),
            "printed trimmed": _draw_of("x", settled, trim=1),
        }

        def hotter_than_parsed(course):
            series = settled(course)
            return {"channels": {"x": series},
                    "stdout": _printed("x", series[:-1] + [130.0])}

        def parsed_trimmed(course):
            series = settled(course)
            return {"channels": {"x": series[:-1]}, "stdout": _printed("x", series)}

        broken["parsed from another series"] = hotter_than_parsed
        broken["parsed trimmed"] = parsed_trimmed
        for name, draw in broken.items():
            with self.subTest(name):
                with self.assertRaises(casting.CastingError):
                    run_of(draw)
        with self.assertRaises(casting.CastingError) as caught:
            run_of(hotter_than_parsed)
        self.assertIn("below", str(caught.exception))
        self.assertEqual(100.0, run_of(_draw_of("x", settled))["peak_c"])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the steam draw-length figures are held against what
    # the artefact printed too, over the window they are taken from.
    def test_a_draw_length_peak_is_held_against_what_was_printed(self):
        series = [20.0] * 10
        series[3] = 50.0
        good = {"channels": {"s": series}, "stdout": _printed("s", series, "HOST steam-trajectory")}
        self.assertEqual((50.0, 3, 50.0), casting.held_against_reported(good, "s", 10, 2))
        hot_before = list(series)
        hot_before[1] = 80.0
        before = {"channels": {"s": series},
                  "stdout": _printed("s", hot_before, "HOST steam-trajectory")}
        self.assertEqual(50.0, casting.held_against_reported(before, "s", 10, 2)[0])
        hot_in = list(series)
        hot_in[5] = 80.0
        inside = {"channels": {"s": series},
                  "stdout": _printed("s", hot_in, "HOST steam-trajectory")}
        with self.assertRaises(casting.CastingError):
            casting.held_against_reported(inside, "s", 10, 2)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: every run's peak is the highest
    # of its phases', and the thermoblock's is the highest of its runs'.
    def test_a_runs_peak_is_the_highest_of_its_phases(self):
        for run in _findings()["runs"]:
            with self.subTest(side=run["side"], kind=run["kind"],
                              corner=run["corner"] and run["corner"]["which"]):
                self.assertEqual(max(phase["peak_c"] for phase in run["phases"]), run["peak_c"])
                phase = next(found for found in run["phases"]
                             if found["start"] <= run["peak_at"] < found["end"])
                self.assertEqual(phase["phase"], run["peak_phase"])
                self.assertEqual(run["peak_c"], phase["peak_c"])


class TheSteamPeakIsReportedAgainstHowLongTheWandIsHeldOpen(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the highest casting temperature
    the plant model reaches while the controller holds that heater is found
    across every operating phase the controller commands -- and a steam draw has
    no end of its own, so the length it was run for is reported with the figure.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the record gives the peak for
    # the draw every corner was run with and for longer ones, a longer draw never
    # reports a lower peak, and the claim it makes in words about what a longer
    # draw does is the one its own figures bear out, so the sentence cannot
    # outlive the behaviour.
    def test_the_record_says_of_a_longer_draw_what_its_figures_show(self):
        found = _findings()
        lengths = found["steam_lengths"]
        self.assertEqual(list(casting.STEAM_DRAW_SECONDS), [seconds for seconds, _ in lengths])
        peaks = [peak for _, peak in lengths]
        self.assertTrue(all(longer >= shorter for shorter, longer in zip(peaks, peaks[1:])),
                        "a longer draw reports a lower peak than a shorter one: %s" % peaks)
        nominal = next(run for run in _runs(casting.STEAM) if run["corner"] is None)
        draw = next(phase for phase in nominal["phases"] if phase["phase"] == casting.DELIVERY)
        self.assertAlmostEqual(peaks[0], draw["peak_c"], delta=FIGURE_TOLERANCE_C)
        text = casting.report_text(found)
        climbs = peaks[-1] > peaks[0] + casting.SETTLED_BAND_C
        self.assertEqual(climbs, "can climb higher, as the table shows" in text)
        self.assertEqual(not climbs, "does not climb higher than the longest of the lengths "
                                     "below" in text)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the sentence is stated from the
    # figures it describes, for a table that rises and for one that stays flat,
    # and a flat one is not taken to speak for the corners.
    def test_the_draw_length_sentence_follows_the_figures_it_describes(self):
        rising = casting.draw_length_sentence([(20, 186.0), (60, 190.0), (300, 216.0)])
        flat = casting.draw_length_sentence([(20, 186.0), (60, 186.0), (300, 186.0)])
        self.assertIn("can climb higher", rising)
        self.assertNotIn("does not climb higher", rising)
        self.assertIn("does not climb higher", flat)
        self.assertIn("no statement about them", flat)
        self.assertNotIn("can climb higher", flat)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and what the record gives is what
    # the method presently produces.
    def test_the_committed_draw_length_table_is_the_one_this_method_presently_produces(self):
        was = casting.length_rows(_committed_record())
        now = _findings()["steam_lengths"]
        self.assertEqual([str(seconds) for seconds, _ in now], [row[0] for row in was])
        for (seconds, peak), row in zip(now, was):
            self.assertAlmostEqual(peak, float(row[1]), delta=FIGURE_TOLERANCE_C)


class ASettledWindowIsOneThatHasComeToRest(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: warm-up from a cold machine to
    the commanded figure; holding at it with no draw until settled; and recovery
    after each delivery, continued until the casting has passed its
    post-delivery maximum and settled back to its holding value.
    """

    def _course(self, hold, delivery, recovery):
        return casting.course_of((300,), hold, delivery, recovery)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a run that rose past its holding
    # value and came back to it has settled, and its warm-up ends where it came
    # to rest for good.
    def test_a_run_that_overshoots_and_returns_has_settled_where_it_came_to_rest(self):
        tail = 50
        steps, windows = self._course(hold=400, delivery=100, recovery=300)
        series = [20.0 + 80.0 * min(1.0, at / 100.0) for at in range(400)]
        series[100:200] = [100.0 + 30.0 * (1.0 - (at - 100) / 100.0) for at in range(100, 200)]
        series[200:400] = [100.0] * 200
        for window in windows[1:]:
            length = window["end"] - window["start"]
            if window["phase"].startswith(casting.RECOVERY):
                series.extend([100.0 + 20.0 * max(0.0, 1.0 - at / 100.0) for at in range(length)])
            else:
                series.extend([60.0] * length)
        phases, problems, hold_c = casting.analyse(series, windows, band=0.25, tail=tail)
        self.assertEqual([], problems)
        self.assertAlmostEqual(100.0, hold_c)
        warm, hold = phases[0], phases[1]
        self.assertEqual(casting.WARM_UP, warm["phase"])
        self.assertEqual(casting.HOLD, hold["phase"])
        self.assertEqual(200, warm["end"])
        self.assertEqual(130.0, warm["peak_c"])
        self.assertEqual(100.0, hold["peak_c"])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a hold still moving at its end
    # has not settled, and the run is refused rather than reported over it.
    def test_a_hold_still_moving_at_its_end_is_not_settled(self):
        steps, windows = self._course(hold=400, delivery=100, recovery=300)
        series = [20.0 + 0.2 * at for at in range(windows[0]["end"])]
        for window in windows[1:]:
            series.extend([series[-1]] * (window["end"] - window["start"]))
        _, problems, _ = casting.analyse(series, windows, band=0.25, tail=50)
        self.assertTrue(any("come to rest" in problem for problem in problems), problems)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a recovery whose casting is
    # still rising at its end has not passed its post-delivery maximum, and one
    # that has passed it but not come back to the holding value has not settled
    # back to it. Neither is reported as a recovery.
    def test_a_recovery_that_has_not_passed_its_maximum_or_come_back_is_not_settled(self):
        steps, windows = self._course(hold=400, delivery=100, recovery=300)
        tail = 50

        def built(recovery_values):
            series = [100.0] * windows[0]["end"]
            for window in windows[1:]:
                length = window["end"] - window["start"]
                if window["phase"] == casting.RECOVERY:
                    series.extend(recovery_values(length))
                elif window["phase"].startswith(casting.RECOVERY):
                    series.extend([100.0] * length)
                else:
                    series.extend([60.0] * length)
            return series

        rising = built(lambda length: [100.0 + 0.1 * at for at in range(length)])
        _, problems, _ = casting.analyse(rising, windows, band=0.25, tail=tail)
        self.assertTrue(any("still rising" in problem for problem in problems), problems)

        high = built(lambda length: [105.0 - 0.0 * at for at in range(length)])
        _, problems, _ = casting.analyse(high, windows, band=0.25, tail=tail)
        self.assertTrue(any("not settled back" in problem for problem in problems), problems)

        settled = built(lambda length: [100.0 + 30.0 * max(0.0, 1.0 - at / 100.0)
                                        for at in range(length)])
        phases, problems, _ = casting.analyse(settled, windows, band=0.25, tail=tail)
        self.assertEqual([], problems)
        recovery = next(phase for phase in phases if phase["phase"] == casting.RECOVERY)
        self.assertEqual(130.0, recovery["peak_c"])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: each delivery is started on the
    # interval after the last one ends, and the course keeps every window of
    # every level in order.
    def test_the_second_delivery_follows_the_first_on_the_next_interval(self):
        steps, windows = casting.course_of((300, 1000), 400, 100, 300)
        self.assertEqual(len(steps), windows[-1]["end"])
        starts = [window for window in windows if window["phase"] == casting.DELIVERY]
        followers = [window for window in windows if window["phase"] == casting.BACK_TO_BACK]
        self.assertEqual(4, len(starts))
        self.assertEqual(2, len(followers))
        for follower in followers:
            lead = next(window for window in windows if window["end"] == follower["start"])
            self.assertEqual(casting.DELIVERY, lead["phase"])
            self.assertEqual(lead["level"], follower["level"])
        self.assertTrue(all(level == 0 for level in steps[:400]))
        for window in windows:
            if window["phase"].startswith(casting.RECOVERY):
                self.assertTrue(all(level == 0 for level in steps[window["start"]:window["end"]]))
            if window["phase"] in (casting.DELIVERY, casting.BACK_TO_BACK):
                self.assertTrue(all(level == window["level"]
                                    for level in steps[window["start"]:window["end"]]))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: a run that has not settled is
    # lengthened and run again, and refused if it still has not settled at the
    # longest, rather than reported over a recovery that had not finished.
    def test_an_unsettled_run_is_lengthened_and_then_refused(self):
        calls = []

        def never_settles(course):
            calls.append(len(course))
            series = [20.0 + 0.01 * at for at in range(len(course))]
            return {"channels": {"x": series}, "stdout": _printed("x", series)}
        with self.assertRaises(casting.CastingError):
            casting.run_phased(never_settles, (300,), 1500, 200, 1200, "x")
        self.assertEqual(len(casting.LENGTHENINGS), len(calls))
        self.assertTrue(all(longer > shorter for shorter, longer in zip(calls, calls[1:])))

        second = len(casting.course_of((300,), 1500 * 2, 200, 1200 * 2)[0])

        def settles_when_long(course):
            length = len(course)
            if length < second:
                series = [20.0 + 0.01 * at for at in range(length)]
            else:
                series = [100.0] * length
            return {"channels": {"x": series}, "stdout": _printed("x", series)}
        result = casting.run_phased(settles_when_long, (300,), 1500, 200, 1200, "x")
        self.assertEqual(2, result["lengthened"])
        self.assertEqual(100.0, result["peak_c"])


class TheGeneratedRecordIsCommittedAndKeptCurrent(unittest.TestCase):
    """SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the figure is reported with the
    phase and corner that produce it, graded inferred from the model, in a
    generated record that states the command regenerating it and prints the
    sha256 of each input it was generated from, and a test fails when that
    record is stale.
    """

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: reported with the phase and
    # corner that produce it, graded inferred, in a record that says it is
    # generated and states the command regenerating it.
    def test_the_committed_record_says_it_is_generated_and_carries_every_section(self):
        record = _committed_record()
        self.assertIn("run_casting_peak.py", record)
        self.assertIn("Do not edit by hand", record)
        self.assertIn(casting.REGENERATE_COMMAND, record)
        for heading in (casting.RUNS_HEADING, casting.FIGURES_HEADING, casting.PHASES_HEADING,
                        casting.CORNERS_HEADING):
            self.assertIn(heading, record)
        self.assertIn("inferred", record)
        rows = casting.figure_rows(record)
        self.assertEqual(["Coffee thermoblock", "Steam thermoblock"], [row[0] for row in rows])
        for row in rows:
            self.assertIn(row[4], casting.PHASES)
            self.assertRegex(row[5], r"^(nominal|\d+)$")

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: prints the sha256 of each input
    # it was generated from; and the record is stale when any of them has
    # changed, a comment included.
    def test_the_committed_record_prints_the_digest_of_each_input_as_it_stands(self):
        record = _committed_record()
        for path in casting.default_inputs():
            with self.subTest(path=path):
                self.assertIn(casting._relative(path), record)
                self.assertIn(sweep.digest_of(path), record,
                              "%s has changed since the record was taken. Re-run %s"
                              % (path, casting.REGENERATE_COMMAND))
        self.assertEqual([], casting.stale_inputs(record, casting.default_inputs()))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the committed record's table lists exactly the files
    # the method reads by default, each beside its own digest.
    def test_the_committed_record_lists_exactly_the_inputs_the_method_reads(self):
        record = _committed_record()
        self.assertEqual([(casting._relative(path), sweep.digest_of(path))
                          for path in casting.default_inputs()], casting.recorded_inputs(record))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the record is stale when any input has changed, a
    # comment included; each file is held to its own row of the record's table,
    # so the right digest in prose, or on another file's row, or a table listing
    # a different set of files than the method reads, is stale too.
    def test_a_stale_record_is_refused_however_the_digest_is_misplaced(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for name in ("a.params", "b.limits", "c.declaration"):
                paths.append(os.path.join(directory, name))
                with open(paths[-1], "w", encoding="utf-8") as handle:
                    handle.write("# %s\n" % name)

            def record_of(rows, prose=""):
                lines = [prose, casting.RUNS_HEADING, "", "| What | File | sha256 |", "|---|---|---|"]
                lines += ["| x | `%s` | `%s` |" % row for row in rows]
                lines += ["", "| Served | Target (C) | Where |", "|---|---|---|",
                          "| coffee | 99.9 | read |"]
                return "\n".join(lines) + "\n"

            def rows_of(chosen):
                return [(casting._relative(path), sweep.digest_of(path)) for path in chosen]

            self.assertEqual([], casting.stale_inputs(record_of(rows_of(paths)), paths))

            in_prose = record_of([(rel, "0" * 64) for rel, _ in rows_of(paths)],
                                 " ".join(sweep.digest_of(path) for path in paths))
            self.assertEqual(paths, casting.stale_inputs(in_prose, paths))

            swapped = rows_of(paths)
            swapped[0], swapped[1] = (swapped[0][0], swapped[1][1]), (swapped[1][0], swapped[0][1])
            self.assertEqual(paths[:2], casting.stale_inputs(record_of(swapped), paths))

            fewer = record_of(rows_of(paths[:2]))
            self.assertEqual(paths[2:], casting.stale_inputs(fewer, paths),
                             "an input the method reads that the record does not list is stale")

            extra = os.path.join(directory, "d.params")
            with open(extra, "w", encoding="utf-8") as handle:
                handle.write("# extra\n")
            more = record_of(rows_of(paths + [extra]))
            self.assertEqual([casting._relative(extra)], casting.stale_inputs(more, paths),
                             "a record listing a file the method does not read is stale")

            record = record_of(rows_of(paths))
            for path in paths:
                with self.subTest(path=os.path.basename(path)):
                    with open(path, "a", encoding="utf-8") as handle:
                        handle.write("# a comment changes nothing a run reads, and still\n")
                    self.assertEqual([path], casting.stale_inputs(record, paths))
                    os.truncate(path, 0)
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write("# %s\n" % os.path.basename(path))
                    self.assertEqual([], casting.stale_inputs(record, paths))

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the committed record is the one
    # this method presently produces: the figure, the phase and corner that
    # produce it, and every corner's peak, not only the headline.
    def test_the_committed_figures_are_the_ones_this_method_presently_produces(self):
        found = _findings()
        record = _committed_record()
        rows = {row[0]: row for row in casting.figure_rows(record)}
        for side, label in ((casting.COFFEE, "Coffee thermoblock"),
                            (casting.STEAM, "Steam thermoblock")):
            figure = found["figures"][side]
            row = rows[label]
            corner = figure["run"]["corner"]
            with self.subTest(side=side):
                self.assertAlmostEqual(figure["peak_c"], float(row[1]), delta=FIGURE_TOLERANCE_C,
                                       msg="the committed peak differs from the one this method "
                                           "now produces. Re-run %s" % casting.REGENERATE_COMMAND)
                self.assertAlmostEqual(figure["figure_c"], float(row[3]),
                                       delta=FIGURE_TOLERANCE_C)
                self.assertEqual(figure["run"]["peak_phase"], row[4])
                self.assertEqual("nominal" if corner is None else str(corner["which"]), row[5])
                self.assertEqual(figure["run"]["kind"], row[6])

    def test_the_committed_corner_table_is_the_one_this_method_presently_produces(self):
        found = _findings()
        was = casting.corner_rows(_committed_record())
        self.assertEqual(len(found["runs"]), len(was),
                         "the committed record covers a different set of runs. Re-run %s"
                         % casting.REGENERATE_COMMAND)
        for run, row in zip(found["runs"], was):
            corner = run["corner"]
            with self.subTest(side=run["side"], kind=run["kind"],
                              corner=corner and corner["which"]):
                self.assertEqual(("Coffee" if run["side"] == casting.COFFEE else "Steam",
                                  run["kind"],
                                  "nominal" if corner is None else str(corner["which"])),
                                 (row[0], row[1], row[3]))
                self.assertAlmostEqual(run["peak_c"], float(row[9]), delta=FIGURE_TOLERANCE_C)
                self.assertAlmostEqual(run["target_c"], float(row[2]), delta=FIGURE_TOLERANCE_C)
                self.assertEqual(run["peak_phase"], row[10])

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: and every phase is in the
    # per-phase table for each thermoblock.
    def test_the_committed_record_gives_the_hottest_of_every_phase_for_each_thermoblock(self):
        rows = casting.phase_rows(_committed_record())
        for label in ("Coffee thermoblock", "Steam thermoblock"):
            self.assertEqual(list(casting.PHASES),
                             [row[1] for row in rows if row[0] == label])
        for label in ("Coffee thermoblock", "Steam thermoblock"):
            figure = float(next(row for row in casting.figure_rows(_committed_record())
                                if row[0] == label)[1])
            self.assertAlmostEqual(figure, max(float(row[2]) for row in rows
                                               if row[0] == label and row[2] != casting.NOTHING),
                                   places=6)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: pointing the method at a
    # replacement description changes the record it writes, with nothing here
    # edited: the digest of the file it was run against is the one it prints.
    def test_the_record_a_run_writes_names_the_files_it_was_given(self):
        found = _findings()
        written = casting.report_text(found)
        for path in casting.input_paths(found):
            self.assertIn(sweep.digest_of(path), written)
        with tempfile.TemporaryDirectory() as directory:
            elsewhere = os.path.join(directory, "other.params")
            shutil.copyfile(found["description"], elsewhere)
            with open(elsewhere, "a", encoding="utf-8") as handle:
                handle.write("# a replacement\n")
            replaced = copy.copy(found)
            replaced["description"] = elsewhere
            replaced["digests"] = dict(found["digests"])
            replaced["digests"][elsewhere] = sweep.digest_of(elsewhere)
            text = casting.report_text(replaced)
            self.assertIn(sweep.digest_of(elsewhere), text)
            self.assertNotIn(sweep.digest_of(found["description"]), text)


#: How the figures record words each phase the peak can be reached in.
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


class TheGeneratedRecordStatesTheIntervalAsChosen(unittest.TestCase):
    # SOL-PROOF-OF-LIFE-INTERVAL-CHOSEN-RECORDED.C3: the generator's wording states
    # the interval as 100 ms, chosen, and the ceiling as derived from the peak
    # later, and a test holds the committed record to that wording.
    def test_the_committed_record_states_the_interval_as_chosen_and_the_ceiling_as_later(self):
        record = _committed_record()
        self.assertIn("The proof-of-life removal interval is 100 ms, chosen.", record)
        self.assertIn("The ceiling it must sit under, derived later from this record's peak",
                      record)
        self.assertIn("keeps the ceiling on the 100 ms interval pending", record)
        self.assertNotIn("keeps the interval pending", record)
        self.assertNotIn("The proof-of-life removal interval starts from", record)


class TheGeneratedRecordSaysWhatItsPeaksAre(unittest.TestCase):
    """The record is diagnostic: its peaks are those of the control as shipped."""

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the committed record opens with
    # the banner the generator writes, so a record read alone is not taken for a
    # board input.
    def test_the_committed_record_carries_the_generators_banner(self):
        record = _committed_record()
        self.assertIn(casting.BANNER, record)
        head = record.split("## ", 2)[0]
        self.assertIn("control as it shipped", head)
        self.assertIn("not a board input", head)
        self.assertIn("draw length", head)
        self.assertIn("DEL-CASTING-MARGIN-HELD-IN-EVERY-PHASE", head)
        self.assertIn("draw-length table below shows how it moves", head)
        self.assertNotIn("climbs higher", head)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the section on what the record
    # does not settle names the sibling solution that derives the ceiling from
    # the peak, and does not claim the figures record derives it.
    def test_the_record_names_where_the_ceiling_is_derived(self):
        for text in (_committed_record(), casting.report_text(_findings())):
            section = text.split("## What this does not settle", 1)[1]
            self.assertIn("SOL-PROOF-OF-LIFE-INTERVAL-DERIVED-FROM-HELD-CASTING-PEAK", section)
            self.assertIn("keeps the ceiling on the 100 ms interval pending", section)
            self.assertNotIn("is derived from it in the", section)

    # SOL-CASTING-PEAK-UNDER-CONTROL-DERIVED.C1: the banner comes from the
    # generator's template for any findings, so a regeneration cannot drop it.
    def test_the_generated_text_carries_the_banner(self):
        self.assertIn(casting.BANNER, casting.report_text(_findings()))


class TheCommittedRecordIsWhatTheToolWrites(unittest.TestCase):
    """The staleness comparison is exact. The plant's arithmetic is the project's own and
    no build fuses a multiply with an add, so the tool writes the same bytes on every
    supported host, and a record that differs from them in any digit is stale."""

    # SOL-HOST-ARITHMETIC-REPRODUCIBLE-ACROSS-HOSTS.C2: The committed analysis records regenerate to the same figures on every supported host
    def test_the_committed_record_is_byte_for_byte_what_the_tool_presently_writes(self):
        committed = _committed_record()
        produced = casting.report_text(_findings())
        if committed != produced:
            was, now = committed.splitlines(), produced.splitlines()
            at = next((i for i, pair in enumerate(zip(was, now)) if pair[0] != pair[1]),
                      min(len(was), len(now)))
            self.fail("the committed record is not the record this method now writes; the "
                      "first line that differs is %d:\ncommitted: %s\nwritten:   %s\nRe-run "
                      "firmware/emulation/tools/run_casting_peak.py"
                      % (at + 1, was[at] if at < len(was) else "(ends)",
                         now[at] if at < len(now) else "(ends)"))


if __name__ == "__main__":
    unittest.main()
