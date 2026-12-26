"""The switch-on thread in the simulated machine: the target artefact, a press of
the power key at its pin, the checks on the simulated supply and ready, and the
interlock opening when the control loop stops.

The simulated supply and the runner's commands are also held without an
emulator, where every case of them can be put.
"""

import filecmp
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, HERE)

import decode_fault_log as decoder  # noqa: E402
import mains_plant  # noqa: E402
import provision  # noqa: E402
import register_map  # noqa: E402
import run_emulation_check as base  # noqa: E402
import run_simulated_machine as runner  # noqa: E402
import simulated_channels as channels  # noqa: E402
import simulated_machine_rig as rig  # noqa: E402

SAMPLE_US = 256
HALF_US = 10000


UNIT_READS = {
    "paths": [
        "firmware/",
        "firmware/emulation/peripherals/",
        "firmware/emulation/scripts/",
        "firmware/emulation/platform/brew_state_stm32h743.repl.in",
        "firmware/emulation/tools/pins.json",
        "docs/sunbeam-em7000/connector-pinouts.md",
        "hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml",
        "hardware/sunbeam-em7000/main-board/controller-input-map.yaml",
        "hardware/sunbeam-em7000/main-board/pin-allocation.yaml",
    ],
    "products": [
        "build:stm32",
    ],
    "tools": [
        "python",
    ],
}


def setUpModule():
    provision.ensure(quiet=True)
    rig.ARTEFACT.update(base.build_target())


def plant(**given):
    figures = dict(hertz=50.0, volts=230.0, standing_amps=0.055, amps=(4.364, 4.894))
    figures.update(given)
    return mains_plant.MainsPlant(**figures)


class Bench(object):
    """The simulated supply stepped sample by sample, as the mains chip's model
    steps it, with the proof of life and the heater drives given by hand."""

    def __init__(self, **given):
        self.supply = plant(**given)
        self.driven = [False, False]
        self.supply.drive = lambda element: self.driven[element]
        self.edges = []
        self.supply.zero_cross = lambda level: self.edges.append((self.now, level))
        self.now = 0
        self.alive = False
        self.samples = []

    def run(self, micros):
        end = self.now + micros
        while self.now + SAMPLE_US <= end:
            self.now += SAMPLE_US
            if self.alive:
                # A rise about every 10 ms, low for 1 ms of it.
                phase = self.now % HALF_US
                self.supply.proof_of_life(phase >= 1000, self.now)
            self.samples.append((self.now,) + self.supply.sample(self.now))


class TheSupplyFollowsTheBoards(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: the load-power contact following the proof-of-life output and held only by pulses whose high phase is at least 50 us and low phase at least 100 us
    # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C9: The target firmware's proof-of-life output holds its low phase for at least 150 us and its high phase for at least 50 us before each edge that follows. The test that pins the two phases to the main board's record asserts both figures and fails on a low phase of 100 us. The simulated machine's interlock accepts a pulse only at the phases the board's record states, so firmware that shortens the low phase loses load power there. The bring-up reading of the output is stated at the same two figures. Out of scope: the 10 ms refresh, the 100 ms removal interval and every other firmware change.
    def test_only_pulses_of_the_interlocks_phases_hold_the_contact(self):
        def closes(high_us, low_us):
            supply = plant()
            now = 0
            for _ in range(2000):
                supply.proof_of_life(True, now)
                now += high_us
                supply.proof_of_life(False, now)
                now += low_us
                if now > 200000:
                    break
            supply.update(now)
            return supply.contact_closed

        self.assertTrue(closes(50, 9950))
        self.assertTrue(closes(9900, 150))
        self.assertFalse(closes(49, 9950))
        self.assertFalse(closes(9900, 149))
        self.assertFalse(closes(9900, 100))
        self.assertFalse(closes(9900, 99))

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C3: the plant's load-power contact is closed only while the proof-of-life output receives rising edges, and opens within 100 ms of the last edge
    def test_the_contact_opens_within_100_ms_of_the_last_edge_and_a_level_holds_nothing(self):
        for held_high in (True, False):
            with self.subTest(held_high=held_high):
                supply = plant()
                for edge in range(0, 100000, 10000):
                    supply.proof_of_life(False, edge - 1000)
                    supply.proof_of_life(True, edge)
                last = 90000
                if not held_high:
                    supply.proof_of_life(False, last + 5000)
                supply.update(last + 50000)
                self.assertTrue(supply.contact_closed)
                supply.update(last + 100000)
                self.assertFalse(supply.contact_closed)
                self.assertLessEqual(supply.opened_us - last, 100000)
                self.assertEqual(supply.last_edge_us, last)
                self.assertEqual(supply.longest_gap_us, 10000)

        supply = plant()
        supply.proof_of_life(True, 0)
        supply.update(40000)
        self.assertFalse(supply.contact_closed, "one edge closed it")

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: the current of each of the two heater elements while it is driven and the contact is closed, conducted in whole half-cycles that start and stop at the supply zero crossing after the drive pin changes
    def test_an_element_conducts_whole_half_cycles_from_the_crossing_after_its_drive(self):
        bench = Bench()
        bench.alive = True
        bench.run(100000)
        crossing = lambda k: (k * math.pi - mains_plant.PHASE) / (2 * math.pi * 50.0) * 1e6
        started = bench.now
        bench.driven[0] = True
        bench.run(55000)
        bench.driven[0] = False
        stopped = bench.now
        bench.run(40000)

        ((start, halves),) = bench.supply.stretches[0]
        k = math.ceil((started * 2 * math.pi * 50.0 / 1e6 + mains_plant.PHASE) / math.pi)
        self.assertAlmostEqual(start, crossing(k), delta=2)
        last = math.ceil((stopped * 2 * math.pi * 50.0 / 1e6 + mains_plant.PHASE) / math.pi)
        self.assertEqual(halves, last - k)
        for at, current, _ in bench.samples:
            drawing = abs(current) > 1  # codes per amp is one here
            if start + SAMPLE_US < at < crossing(last) and abs(math.sin(
                    2 * math.pi * 50.0 * at / 1e6 + mains_plant.PHASE)) > 0.5:
                self.assertTrue(drawing, at)
            if at < start or at > crossing(last) + SAMPLE_US:
                self.assertFalse(drawing, at)
        self.assertEqual(bench.supply.stretches[1], [])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: the current of each of the two heater elements while it is driven and the contact is closed, and the aggregate neutral current
    def test_the_aggregate_is_what_is_conducting_and_nothing_flows_without_the_contact(self):
        bench = Bench()
        bench.driven = [True, True]
        bench.run(100000)
        self.assertEqual(bench.supply.current_amps(), 0.055)
        self.assertFalse(bench.supply.heats(0))
        bench.alive = True
        bench.run(100000)
        self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + 4.364 + 4.894)
        self.assertTrue(bench.supply.heats(0) and bench.supply.heats(1))
        bench.alive = False
        bench.run(100000)
        self.assertEqual(bench.supply.current_amps(), 0.055)

        for name, effect in sorted(mains_plant.INJECTIONS.items()):
            element = effect.element
            if element is None:
                continue
            with self.subTest(injected=name):
                bench = Bench()
                bench.alive = True
                bench.driven = [True, True]
                bench.supply.inject(name)
                bench.run(100000)
                self.assertEqual(bench.supply.element_amps(element), 0.0)
                self.assertFalse(bench.supply.heats(element))
                self.assertGreater(bench.supply.element_amps(1 - element), 4.0)
                bench.supply.clear(name)
                bench.run(20000)
                self.assertGreater(bench.supply.element_amps(element), 4.0)

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    def test_a_contact_that_will_not_make_stays_open_while_edges_arrive_and_closes_when_cleared(self):
        self.assertTrue(mains_plant.INJECTIONS["load-power-will-not-make"].contact_open)
        bench = Bench()
        bench.driven = [True, True]
        bench.supply.inject("load-power-will-not-make")
        bench.alive = True
        bench.run(300000)
        self.assertFalse(bench.supply.contact_closed)
        self.assertFalse(bench.supply.heats(0) or bench.supply.heats(1))
        self.assertEqual(bench.supply.current_amps(), 0.055)
        self.assertGreater(bench.supply.last_edge_us, bench.now - 20000)
        self.assertEqual(bench.supply.injected, {"load-power-will-not-make"})

        bench.supply.clear("load-power-will-not-make")
        bench.run(40000)
        self.assertTrue(bench.supply.contact_closed)
        self.assertGreater(bench.supply.current_amps(), 8.0)

        # Injected while it is closed, it opens at once and the elements stop.
        bench.supply.inject("load-power-will-not-make")
        bench.run(40000)
        self.assertFalse(bench.supply.contact_closed)
        self.assertEqual(bench.supply.current_amps(), 0.055)
        self.assertIsNotNone(bench.supply.opened_us)

        # Together with a heater injected open it takes the heater's effect too.
        bench.supply.inject("coffee-heater-open")
        bench.supply.clear("load-power-will-not-make")
        bench.run(40000)
        self.assertTrue(bench.supply.contact_closed)
        self.assertFalse(bench.supply.heats(0))
        self.assertTrue(bench.supply.heats(1))

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    def test_a_welded_contact_stays_closed_whatever_the_proof_of_life_does_until_cleared(self):
        name = "load-power-contact-welded"
        self.assertTrue(mains_plant.INJECTIONS[name].contact_welded)
        bench = Bench()
        bench.driven = [True, False]
        bench.supply.inject(name)
        # Cleared before any proof of life has been seen, it opens at once.
        quick = Bench()
        quick.supply.inject(name)
        quick.run(40000)
        self.assertTrue(quick.supply.contact_closed)
        quick.supply.clear(name)
        quick.run(40000)
        self.assertFalse(quick.supply.contact_closed)

        # No proof of life at all: the contact is closed and the driven element draws.
        bench.run(100000)
        self.assertTrue(bench.supply.contact_closed)
        self.assertTrue(bench.supply.heats(0))
        self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + 4.364)
        self.assertIsNone(bench.supply.last_edge_us)
        # Edges arriving, then none for far longer than the interlock holds.
        bench.alive = True
        bench.run(100000)
        bench.alive = False
        bench.run(500000)
        self.assertTrue(bench.supply.contact_closed)
        self.assertIsNone(bench.supply.opened_us)
        self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + 4.364)
        self.assertEqual(bench.supply.injected, {name})

        # Cleared with no proof of life, the contact is open and nothing draws.
        bench.supply.clear(name)
        bench.run(40000)
        self.assertFalse(bench.supply.contact_closed)
        self.assertFalse(bench.supply.heats(0))
        self.assertEqual(bench.supply.current_amps(), 0.055)
        self.assertEqual(bench.supply.injected, set())

        # Cleared with the edges arriving, the contact stays as the edges hold it,
        # and opens as an ordinary contact does once they stop.
        bench.alive = True
        bench.run(100000)
        self.assertTrue(bench.supply.contact_closed)
        bench.supply.inject(name)
        bench.supply.clear(name)
        bench.run(20000)
        self.assertTrue(bench.supply.contact_closed)
        bench.alive = False
        bench.run(200000)
        self.assertFalse(bench.supply.contact_closed)
        self.assertEqual(bench.supply.current_amps(), 0.055)

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    def test_mains_off_stops_the_supply_and_mains_on_restores_it_with_the_injection_standing(self):
        name = "load-power-contact-welded"
        bench = Bench()
        bench.driven = [True, True]
        bench.supply.inject(name)
        bench.run(100000)
        self.assertGreater(bench.supply.current_amps(), 9.0)
        edges = len(bench.edges)
        self.assertGreater(edges, 0)

        bench.supply.mains_off(bench.now)
        taken = len(bench.samples)
        bench.run(200000)
        self.assertEqual(len(bench.edges), edges)
        self.assertEqual({(i, v) for _, i, v in bench.samples[taken:]}, {(0, 0)})
        self.assertEqual(bench.supply.current_amps(), 0.0)
        self.assertFalse(bench.supply.heats(0) or bench.supply.heats(1))
        self.assertEqual(bench.supply.element_amps(0) + bench.supply.element_amps(1), 0.0)
        # The injection stands, and the contact is still welded.
        self.assertEqual(bench.supply.injected, {name})
        self.assertTrue(bench.supply.contact_closed)

        bench.supply.mains_on()
        bench.run(100000)
        self.assertGreater(len(bench.edges), edges)
        self.assertGreater(bench.supply.current_amps(), 9.0)
        self.assertTrue(bench.supply.contact_closed)
        self.assertEqual(bench.supply.injected, {name})

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    def test_mains_off_opens_a_contact_the_proof_of_life_held_and_it_stays_open(self):
        bench = Bench()
        bench.alive = True
        bench.driven = [True, False]
        bench.run(100000)
        self.assertTrue(bench.supply.contact_closed)
        bench.alive = False
        bench.supply.mains_off(bench.now)
        self.assertFalse(bench.supply.contact_closed)
        bench.run(100000)
        bench.supply.mains_on()
        bench.run(100000)
        self.assertFalse(bench.supply.contact_closed)
        self.assertEqual(bench.supply.current_amps(), 0.055)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: The plant gains the supply voltage and zero crossing; the zero-crossing input is driven by the plant as two falling edges per supply cycle
    def test_the_zero_crossing_falls_twice_a_cycle_just_after_each_crossing(self):
        for hertz in (50.0, 60.0):
            with self.subTest(hertz=hertz):
                bench = Bench(hertz=hertz, codes_per_volt=1000.0)
                bench.run(1000000)
                falls = [at for at, level in bench.edges if not level][1:]
                self.assertAlmostEqual(len(falls), 2 * hertz, delta=2)
                for at in falls:
                    angle = 2 * math.pi * hertz * at / 1e6 + mains_plant.PHASE
                    late = (angle % math.pi) / (2 * math.pi * hertz) * 1e6
                    self.assertTrue(70 <= late <= 760, late)
                volts = [v for _, _, v in bench.samples]
                rms = math.sqrt(sum(v * v for v in volts) / len(volts)) / 1000.0
                self.assertAlmostEqual(rms, 230.0, delta=3.0)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: every one of these channels is the one the boards' pin records name
    def test_each_element_draws_what_its_declared_power_gives(self):
        coffee, steam = runner.element_amps()
        self.assertAlmostEqual(coffee, 230.0 / 52.7, delta=0.01)
        self.assertAlmostEqual(steam, 230.0 / 47.0, delta=0.01)
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        path = os.path.join(directory, "tst.params")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("brew.heater_power_w = 529.0 ~ 0.1 @estimated synthetic\n")
        with self.assertRaisesRegex(runner.SimulationFailed, "steam.heater_power_w"):
            runner.element_amps(path)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: every one of these channels is the one the boards' pin records name
    def test_the_supply_is_wired_to_the_pins_the_records_name(self):
        wiring = channels.wiring()
        values = runner.settings(wiring, provision.ensure(quiet=True)["svd"])
        self.assertEqual(values["PROOF_OF_LIFE_PIN"], ("C", 7))
        self.assertEqual(values["ZERO_CROSS_PIN"], ("A", 10))
        self.assertEqual(values["HEATER_PINS"], [("D", 11), ("D", 12)])
        moved = [dict(e) for e in wiring]
        for entry in moved:
            if entry["channel"] == "zc_in":
                entry["pin"] = ("A", 3)
            if entry["channel"] == "pol_out":
                entry["pin"] = ("C", 9)
        self.assertEqual(runner.settings(moved, provision.ensure(quiet=True)["svd"])
                         ["PROOF_OF_LIFE_PIN"], ("C", 9))
        faults = channels.wiring_faults(moved)
        self.assertTrue(any("zc_in" in f for f in faults), faults)
        self.assertTrue(any("pol_out" in f for f in faults), faults)


class TheFailedClosedLoadsDrawOnlyWhileTheContactIsClosed(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C2: Each of coffee-heater switch shorted, steam-heater switch shorted, pump switch shorted and valve contact stuck, injected from outside the firmware by the runner's text command, is caught at switch-on and shown on the simulated panel as a load drawing while commanded off. A shorted coffee-heater switch is reported as a load drawing while commanded off, not as load power not confirmed. Out of scope: an open pump or valve, which nothing in this thread can observe, and the full pump and valve plant, which the confirmation-while-running increment owns.
    def test_a_shorted_switch_or_stuck_contact_draws_with_the_contact_closed_whatever_the_drive(self):
        expected = {"coffee-heater-switch-shorted": 4.364, "steam-heater-switch-shorted": 4.894,
                    "pump-switch-shorted": mains_plant.PUMP_SHORTED_AMPS,
                    "valve-contact-stuck": mains_plant.VALVE_STUCK_AMPS}
        self.assertEqual(mains_plant.PUMP_SHORTED_AMPS, 0.46)
        self.assertEqual(mains_plant.VALVE_STUCK_AMPS, 0.19)
        for name, amps in sorted(expected.items()):
            with self.subTest(injected=name):
                bench = Bench()
                bench.supply.inject(name)
                # Contact open: nothing draws, whatever is injected and driven.
                bench.run(100000)
                self.assertFalse(bench.supply.contact_closed)
                self.assertEqual(bench.supply.current_amps(), 0.055)
                # Contact made, every drive off: the failed load draws.
                bench.alive = True
                bench.run(100000)
                self.assertTrue(bench.supply.contact_closed)
                self.assertEqual(bench.driven, [False, False])
                self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + amps)
                # Contact lost again: it stops with the contact, not with a drive.
                bench.alive = False
                bench.run(150000)
                self.assertFalse(bench.supply.contact_closed)
                self.assertEqual(bench.supply.current_amps(), 0.055)
                # Cleared, nothing draws with the contact closed.
                bench.supply.clear(name)
                bench.alive = True
                bench.run(100000)
                self.assertTrue(bench.supply.contact_closed)
                self.assertAlmostEqual(bench.supply.current_amps(), 0.055)

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C2: Each of coffee-heater switch shorted, steam-heater switch shorted, pump switch shorted and valve contact stuck, injected from outside the firmware by the runner's text command, is caught at switch-on and shown on the simulated panel as a load drawing while commanded off. A shorted coffee-heater switch is reported as a load drawing while commanded off, not as load power not confirmed. Out of scope: an open pump or valve, which nothing in this thread can observe, and the full pump and valve plant, which the confirmation-while-running increment owns.
    def test_a_shorted_heater_heats_its_casting_and_a_shorted_pump_does_not(self):
        bench = Bench()
        bench.supply.inject("steam-heater-switch-shorted")
        self.assertTrue(bench.supply.is_shorted(mains_plant.STEAM))
        self.assertFalse(bench.supply.is_shorted(mains_plant.COFFEE))
        bench.alive = True
        bench.run(100000)
        self.assertTrue(bench.supply.heats(mains_plant.STEAM))
        self.assertEqual(bench.supply.element_amps(mains_plant.COFFEE), 0.0)
        self.assertGreater(bench.supply.element_amps(mains_plant.STEAM), 4.0)
        # Even an open element does not conduct behind a short.
        bench.supply.inject("steam-heater-open")
        bench.run(40000)
        self.assertEqual(bench.supply.element_amps(mains_plant.STEAM), 0.0)

        pump = Bench()
        pump.supply.inject("pump-switch-shorted")
        pump.alive = True
        pump.run(100000)
        self.assertFalse(pump.supply.is_shorted(mains_plant.COFFEE))
        self.assertFalse(pump.supply.is_shorted(mains_plant.STEAM))
        self.assertEqual(pump.supply.stretches, [[], []])

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C3: An injected slow-closing contact, closing after a delay the test states that places the close after the post-close reading and before the confirming pulse ends, together with a shorted pump switch, and separately together with a shorted steam-heater switch, is caught as a load drawing while commanded off and load power is not kept. The test states both bounds from simulated times stamped at the end of the post-close reading, at the close and at the end of the confirming pulse, rather than from assumed delays, and steps simulated time to each. Out of scope: a contact that never closes, which the retry leaf covers.
    def test_a_slow_closing_contact_closes_at_the_stated_delay_and_a_normal_one_in_15_ms(self):
        def closes_after(slow, delay_us=None):
            bench = Bench()
            if slow:
                bench.supply.inject("load-power-slow-to-close")
                if delay_us is not None:
                    bench.supply.slow_operate_us = delay_us
            bench.alive = True
            start = None
            while not bench.supply.contact_closed and bench.now < 1000000:
                bench.run(SAMPLE_US)
                if start is None and bench.supply._run_since is not None:
                    start = bench.supply._run_since
            return bench.supply.closed_us - start

        self.assertLess(closes_after(False), mains_plant.OPERATE_US + 2 * HALF_US)
        self.assertGreaterEqual(closes_after(False), mains_plant.OPERATE_US)
        self.assertGreaterEqual(closes_after(True), mains_plant.SLOW_OPERATE_US)
        self.assertLess(closes_after(True), mains_plant.SLOW_OPERATE_US + 2 * HALF_US)
        self.assertGreaterEqual(closes_after(True, 123456), 123456)
        self.assertLess(closes_after(True, 123456), 123456 + 2 * HALF_US)

        # Cleared, the contact is quick again.
        bench = Bench()
        bench.supply.inject("load-power-slow-to-close")
        bench.supply.clear("load-power-slow-to-close")
        self.assertEqual(bench.supply.operate_us(), mains_plant.OPERATE_US)


class ThePlantRecordsWhyTheContactOpened(unittest.TestCase):

    @staticmethod
    def fed(supply, until=90000):
        """Proof-of-life edges every 10 ms from zero to `until`: the contact is
        closed and the last edge is at `until`."""
        for edge in range(0, until + 1, 10000):
            supply.proof_of_life(False, edge - 1000)
            supply.proof_of_life(True, edge)
        return until

    def assert_record(self, supply, opened_us, opened_by):
        self.assertEqual((supply.opened_us, supply.opened_by), (opened_us, opened_by))

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_nothing_is_recorded_until_the_contact_has_opened(self):
        supply = plant()
        self.assert_record(supply, None, None)
        supply.inject("load-power-will-not-make")
        last = self.fed(supply)
        supply.update(last + 200000)
        supply.mains_off(last + 300000)
        self.assertFalse(supply.contact_closed)
        self.assert_record(supply, None, None)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_the_release_is_recorded_when_the_edges_cease_and_kept_over_a_re_close(self):
        supply = plant()
        last = self.fed(supply)
        self.assertTrue(supply.contact_closed)
        self.assert_record(supply, None, None)
        supply.update(last + 200000)
        released = (last + mains_plant.HOLD_US, mains_plant.OPENED_BY_PROOF_OF_LIFE)
        self.assert_record(supply, *released)
        for edge in range(400000, 500001, 10000):
            supply.proof_of_life(False, edge - 1000)
            supply.proof_of_life(True, edge)
        self.assertTrue(supply.contact_closed)
        self.assert_record(supply, *released)
        supply.update(700000)
        self.assert_record(supply, 500000 + mains_plant.HOLD_US,
                           mains_plant.OPENED_BY_PROOF_OF_LIFE)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_an_injection_holding_it_open_is_recorded_and_later_causes_change_nothing(self):
        supply = plant()
        last = self.fed(supply)
        supply.inject("load-power-will-not-make")
        supply.update(last + 1000)
        held = (last + 1000, mains_plant.OPENED_BY_INJECTION)
        self.assert_record(supply, *held)
        supply.update(last + 200000)
        self.assert_record(supply, *held)
        supply.mains_off(last + 300000)
        self.assert_record(supply, *held)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_mains_off_is_recorded_as_such(self):
        supply = plant()
        last = self.fed(supply)
        supply.mains_off(last + 5000)
        off = (last + 5000, mains_plant.OPENED_BY_MAINS_OFF)
        self.assert_record(supply, *off)
        supply.update(last + 200000)
        self.assert_record(supply, *off)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_an_injection_held_as_the_edges_cease_is_recorded_before_the_release(self):
        supply = plant()
        last = self.fed(supply)
        supply.inject("load-power-will-not-make")
        supply.update(last + mains_plant.HOLD_US)
        self.assert_record(supply, last + mains_plant.HOLD_US, mains_plant.OPENED_BY_INJECTION)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_mains_off_as_the_edges_cease_is_recorded_before_the_release_and_the_injection(self):
        for injected in (False, True):
            with self.subTest(injected=injected):
                supply = plant()
                last = self.fed(supply)
                if injected:
                    supply.inject("load-power-will-not-make")
                supply.mains_off(last + mains_plant.HOLD_US)
                self.assert_record(supply, last + mains_plant.HOLD_US,
                                   mains_plant.OPENED_BY_MAINS_OFF)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_mains_off_after_the_release_fell_due_leaves_the_release_recorded(self):
        supply = plant()
        last = self.fed(supply)
        supply.mains_off(last + mains_plant.HOLD_US + 1)
        self.assert_record(supply, last + mains_plant.HOLD_US,
                           mains_plant.OPENED_BY_PROOF_OF_LIFE)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_an_injection_after_the_release_fell_due_leaves_the_release_recorded(self):
        for then_mains_off in (False, True):
            with self.subTest(then_mains_off=then_mains_off):
                supply = plant()
                last = self.fed(supply)
                supply.inject("load-power-will-not-make", 600000)
                if then_mains_off:
                    supply.mains_off(600000)
                else:
                    supply.update(600000)
                self.assertFalse(supply.contact_closed)
                self.assert_record(supply, last + mains_plant.HOLD_US,
                                   mains_plant.OPENED_BY_PROOF_OF_LIFE)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_an_injection_made_as_the_edges_cease_is_recorded_before_the_release(self):
        supply = plant()
        last = self.fed(supply)
        supply.inject("load-power-will-not-make", last + mains_plant.HOLD_US)
        supply.update(last + mains_plant.HOLD_US)
        self.assert_record(supply, last + mains_plant.HOLD_US, mains_plant.OPENED_BY_INJECTION)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_clearing_no_weld_with_the_contact_closed_opens_it_and_resets_the_record(self):
        supply = plant()
        last = self.fed(supply)
        supply.update(last + 200000)
        for edge in range(400000, 500001, 10000):
            supply.proof_of_life(False, edge - 1000)
            supply.proof_of_life(True, edge)
        self.assertTrue(supply.contact_closed)
        self.assertEqual(supply.opened_by, mains_plant.OPENED_BY_PROOF_OF_LIFE)
        supply.clear("load-power-contact-welded")
        self.assertFalse(supply.contact_closed)
        self.assert_record(supply, None, None)

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C3: The plant records why the load-power contact opened and the status line shows it in text and JSON
    def test_clearing_a_weld_resets_the_record_and_clearing_none_leaves_it(self):
        name = "load-power-contact-welded"
        supply = plant()
        last = self.fed(supply)
        supply.update(last + 200000)
        released = (last + mains_plant.HOLD_US, mains_plant.OPENED_BY_PROOF_OF_LIFE)
        # No weld stands, so there is nothing to clear.
        supply.clear(name)
        self.assert_record(supply, *released)
        supply.inject(name)
        supply.update(last + 300000)
        self.assert_record(supply, *released)
        supply.mains_off(last + 400000)
        self.assertTrue(supply.contact_closed)
        self.assert_record(supply, *released)
        supply.clear(name)
        self.assertFalse(supply.contact_closed)
        self.assert_record(supply, None, None)


class NoModelRemovesAShortedHeatersPower(unittest.TestCase):
    """The supply and the plant model coupled as the simulated machine couples
    them, with the proof of life held up by hand."""

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C1: No element of the hardware protective chain in the models acts before the firmware
    def test_a_shorted_heater_keeps_conducting_past_its_casting_thermostat_temperature(self):
        module = rig.plant_environment(self)
        for name, element, quantity, thermostat_c in (
                ("coffee-heater-switch-shorted", mains_plant.COFFEE,
                 module.PLANT_QUANTITY_BREW_TEMPERATURE_C, 110.0),
                ("steam-heater-switch-shorted", mains_plant.STEAM,
                 module.PLANT_QUANTITY_STEAM_TEMPERATURE_C, 200.0)):
            with self.subTest(injected=name):
                bench = Bench()
                bench.alive = True
                bench.supply.inject(name)
                bridge = module.PlantBridge()
                bridge.attach_commanded_levels(lambda: [0, 0, 0, 0])
                bridge.attach_heater_gate(bench.supply.heats, bench.supply.is_shorted)
                bridge.run_free(lambda: bench.now)
                bench.run(200000)
                temperature = bridge.quantity(quantity)
                self.assertLess(temperature, thermostat_c)
                past = None
                # Well past the thermostat, so a cut-out at or near it shows.
                while temperature < thermostat_c + 20.0:
                    self.assertLess(bench.now, 1200000000, "the casting stopped at %.1f C"
                                    % temperature)
                    bench.samples.clear()
                    bench.run(1000000)
                    bridge.catch_up()
                    temperature = bridge.quantity(quantity)
                    self.assertTrue(bench.supply.contact_closed, temperature)
                    self.assertGreater(bench.supply.element_amps(element), 4.0, temperature)
                    self.assertEqual(bench.supply.element_amps(1 - element), 0.0)
                    if past is None and temperature > thermostat_c:
                        past = bench.now
                self.assertIsNotNone(past)
                self.assertGreater(bench.now, past)
                self.assertEqual(bridge.refused_steps, 0)


class TheSupplyCarriesTheNewInjections(unittest.TestCase):

    @staticmethod
    def currents(bench, cycles=10):
        """The current channel's codes over whole cycles of the 50 Hz supply."""
        bench.samples.clear()
        bench.run(cycles * 20000)
        return [current for _, current, _ in bench.samples]

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C3: Every load fed through load power that draws while commanded off is found in service and raises the existing condition
    def test_a_partly_failed_chain_passes_2_7_a_rms_on_one_half_of_each_cycle_only(self):
        bench = Bench(standing_amps=0.0, codes_per_amp=1000.0)
        bench.supply.inject("heater-chain-partly-failed")
        # Contact open: nothing passes.
        self.assertEqual(set(self.currents(bench)), {0})
        bench.alive = True
        bench.run(100000)
        self.assertTrue(bench.supply.contact_closed)
        codes = self.currents(bench)
        self.assertEqual(min(codes), 0)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in codes) / len(codes)), 2700, delta=40)
        self.assertAlmostEqual(bench.supply.current_amps(), 2.7)
        bench.supply.clear("heater-chain-partly-failed")
        self.assertEqual(set(self.currents(bench)), {0})

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
    def test_the_offset_shifts_every_current_code_and_is_not_a_current_the_supply_carries(self):
        bench = Bench(codes_per_amp=1000.0)
        bench.supply.inject("mains-current-offset")
        codes = self.currents(bench)
        self.assertAlmostEqual(sum(codes) / len(codes), 330, delta=3)
        self.assertEqual(bench.supply.current_amps(), 0.055)
        bench.supply.mains_off(bench.now)
        self.assertEqual(set(self.currents(bench)), {0})
        bench.supply.mains_on()
        bench.supply.clear("mains-current-offset")
        codes = self.currents(bench)
        self.assertAlmostEqual(sum(codes) / len(codes), 0, delta=3)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C3: Every load fed through load power that draws while commanded off is found in service and raises the existing condition
    def test_each_injected_draw_states_what_it_draws_with_the_contact_closed(self):
        for name, amps in (("load-leak", 2.0), ("valve-drawing-weakly", 0.17),
                           ("load-draw-above-trip", 0.06), ("load-draw-below-trip", 0.04)):
            with self.subTest(injected=name):
                bench = Bench()
                bench.supply.inject(name)
                bench.run(100000)
                self.assertEqual(bench.supply.current_amps(), 0.055)
                bench.alive = True
                bench.run(100000)
                self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + amps)

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C2: A load-power contact found welded by the switch-on weld check is recorded and not latched: after a controller reset without removal of mains the machine drops to standby with load power removed, no key clears the weld indication while it shows, and the next switch-on's weld check finds it again. The welded-or-bypass outcome of a draw found in service is latched: it survives a controller reset and a loss of mains, shows the contact-welded indication again at start with load power not commanded, is not left by the power key, and is released only by holding PRG for 2 s, after which the next switch-on runs its full checks. Emulation tests inject a weld at switch-on, reset, and press the power key; and inject in service a bypass path, a draw that flows whatever the contact's state and is added to the failure-injection path, take it through a controller reset and through a mains removal with flash retained, and show it still latched until PRG is held. Out of scope: detecting a weld that appears after switch-on while every load is off.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    def test_a_bypass_draw_flows_whatever_the_contacts_state_and_a_closed_only_draw_does_not(self):
        for name, amps in (("load-bypass-draw", 0.06), ("load-bypass-draw-below-trip", 0.04)):
            with self.subTest(injected=name):
                bench = Bench()
                bench.supply.inject(name)
                bench.run(100000)
                # The contact open, as it is without proof of life: the bypass
                # alone draws, where a failed-closed load draws nothing.
                self.assertFalse(bench.supply.contact_closed)
                self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + amps)
                bench.alive = True
                bench.run(100000)
                self.assertTrue(bench.supply.contact_closed)
                self.assertAlmostEqual(bench.supply.current_amps(), 0.055 + amps)
                bench.supply.clear(name)
                self.assertEqual(bench.supply.current_amps(), 0.055)
        bench = Bench()
        bench.supply.inject("load-draw-above-trip")
        bench.run(100000)
        self.assertEqual(bench.supply.current_amps(), 0.055)


class TheSupplyHoldsTheReadingFaults(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_each_reading_fault_names_the_chip_fault_it_sets_and_clears_with_it(self):
        spi3 = os.path.join(base.PERIPHERALS, "spi3.py")
        with open(spi3, encoding="utf-8") as handle:
            source = handle.read()
        bits = {name: int(value) for name, value in
                re.findall(r"^    CHIP_FAULT_(SILENT|FROZEN|CLIPPED) = ([0-9]+)$", source, re.M)}
        self.assertEqual(bits, {"SILENT": mains_plant.CHIP_FAULT_SILENT,
                                "FROZEN": mains_plant.CHIP_FAULT_FROZEN,
                                "CLIPPED": mains_plant.CHIP_FAULT_CLIPPED})
        supply = plant()
        self.assertEqual(supply.chip_fault_bits(), 0)
        for name, bit in (("mains-current-reading-absent", mains_plant.CHIP_FAULT_SILENT),
                          ("mains-current-reading-stuck", mains_plant.CHIP_FAULT_FROZEN),
                          ("mains-current-reading-out-of-range", mains_plant.CHIP_FAULT_CLIPPED)):
            with self.subTest(injected=name):
                supply.inject(name)
                self.assertEqual(supply.chip_fault_bits(), bit)
                supply.clear(name)
                self.assertEqual(supply.chip_fault_bits(), 0)
        supply.inject("mains-current-reading-stuck")
        supply.inject("mains-current-reading-absent")
        self.assertEqual(supply.chip_fault_bits(), 3)

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_a_lost_zero_crossing_reference_stops_the_edges_while_the_current_runs_on(self):
        bench = Bench()
        bench.alive = True
        bench.driven = [True, False]
        bench.run(200000)
        self.assertGreater(len(bench.edges), 10)
        self.assertGreater(bench.supply.current_amps(), 4.0)

        bench.supply.inject("zero-crossing-reference-lost")
        self.assertTrue(bench.supply.zero_cross_lost())
        kept = len(bench.edges)
        bench.run(200000)
        self.assertEqual(len(bench.edges), kept)
        # The supply itself carries on: its current, and its samples' swing.
        self.assertGreater(bench.supply.current_amps(), 4.0)
        swing = max(abs(sample[1]) for sample in bench.samples[-500:])
        self.assertGreater(swing, 0)
        self.assertEqual(bench.supply.injected, {"zero-crossing-reference-lost"})

        bench.supply.clear("zero-crossing-reference-lost")
        bench.run(100000)
        self.assertGreater(len(bench.edges), kept + 4)

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_a_casting_made_unestablished_is_made_unusable_to_the_converter_and_not_hot(self):
        supply = plant()
        for name, element in (("coffee-casting-temperature-not-established", mains_plant.COFFEE),
                              ("steam-casting-temperature-not-established", mains_plant.STEAM)):
            self.assertFalse(supply.casting_unestablished(element))
            supply.inject(name)
            self.assertTrue(supply.casting_unestablished(element))
            self.assertFalse(supply.casting_unestablished(1 - element))
            self.assertIsNone(mains_plant.INJECTIONS[name].element)
            supply.clear(name)
            self.assertFalse(supply.casting_unestablished(element))

        module = rig.plant_environment(self)
        bridge = module.PlantBridge()
        unusable = set()
        bridge.attach_unusable_inputs(lambda converter_input: converter_input in unusable)
        bridge.run_free(lambda: 0)
        usual = dict(bridge.injected_counts)
        temperature = bridge.quantity(module.PLANT_QUANTITY_BREW_TEMPERATURE_C)

        unusable.add(0)
        bridge.on_converter_read()
        self.assertGreater(bridge.injected_counts[0], module.ADC_FULL_SCALE_COUNTS)
        self.assertEqual(bridge.injected_counts[1], usual[1])
        # The casting is as warm as it was: the reading is what is unusable.
        self.assertEqual(bridge.quantity(module.PLANT_QUANTITY_BREW_TEMPERATURE_C), temperature)
        self.assertLessEqual(usual[0], module.ADC_FULL_SCALE_COUNTS)
        unusable.clear()
        bridge.on_converter_read()
        self.assertEqual(bridge.injected_counts, usual)


class TheSupplyHoldsTheZeroCrossingInput(unittest.TestCase):

    HELD = (("zero-crossing-reference-held-high", True),
            ("zero-crossing-reference-held-low", False))

    def running(self):
        bench = Bench()
        bench.alive = True
        bench.driven = [True, False]
        bench.run(200000)
        self.assertGreater(len(bench.edges), 10)
        return bench

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_a_held_level_stays_whatever_the_supply_does_until_cleared(self):
        for name, level in self.HELD:
            with self.subTest(injected=name):
                bench = self.running()
                kept = len(bench.edges)
                was = bench.edges[-1][1]
                bench.supply.inject(name)
                bench.run(200000)
                # At most the one change that takes the pin to the held level.
                self.assertEqual([seen for _, seen in bench.edges[kept:]],
                                 [] if was == level else [level])
                self.assertIs(bench.edges[-1][1], level)
                # The supply itself carries on.
                self.assertGreater(bench.supply.current_amps(), 4.0)
                self.assertGreater(max(sample[1] for sample in bench.samples[-100:]), 0)

                bench.supply.clear(name)
                kept = len(bench.edges)
                bench.run(200000)
                self.assertGreater(len(bench.edges), kept + 20)
                self.assertEqual(bench.supply.injected, set())

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_the_last_held_level_wins_over_an_earlier_hold_and_the_lost_reference(self):
        bench = self.running()
        bench.supply.inject("zero-crossing-reference-lost")
        for name, level in self.HELD + self.HELD:
            bench.supply.inject(name)
            bench.run(100000)
            self.assertEqual(bench.supply.injected, {name})
            self.assertIs(bench.supply.held_zero_cross_level(), level)
            self.assertIs(bench.edges[-1][1], level)

        # Clearing the one replaced changes nothing; clearing the one standing
        # lets the pin follow the supply again.
        bench.supply.clear("zero-crossing-reference-held-high")
        self.assertIs(bench.supply.held_zero_cross_level(), False)
        bench.supply.clear("zero-crossing-reference-held-low")
        self.assertIsNone(bench.supply.held_zero_cross_level())
        kept = len(bench.edges)
        bench.run(200000)
        self.assertGreater(len(bench.edges), kept + 20)

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_a_held_level_is_driven_again_once_mains_returns(self):
        for name, level in self.HELD:
            with self.subTest(injected=name):
                bench = self.running()
                bench.supply.inject(name)
                bench.run(100000)
                bench.supply.mains_off(bench.now)
                bench.run(100000)
                kept = len(bench.edges)
                bench.supply.mains_on()
                bench.run(100000)
                # The controller's pin is reset with it, so it is driven anew,
                # once, and held.
                self.assertEqual([seen for _, seen in bench.edges[kept:]], [level])


class TheFirmwareDrivesTheRecordsPins(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: every one of these channels is the one the boards' pin records name
    def test_the_seams_pins_for_the_new_lines_are_the_records(self):
        path = os.path.join(channels.FIRMWARE_DIR, "src", "hw", "stm32", "hw_stm32.c")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()

        def pins(name):
            declared = re.search(r"\b%s(?:\[\w+\])? = (\{.*?\});" % name, source, re.S)
            self.assertIsNotNone(declared, name)
            return [(port, int(pin)) for port, pin in
                    re.findall(r"GPIO([A-K]), GPIO_PIN_([0-9]+)", declared.group(1))]

        records = channels.Records()
        for name, recorded in (
                ("proof_of_life_pin", ["pol_out"]), ("zero_cross_pin", ["zc_in"]),
                ("panel_key_pin", [channel for _, channel in channels.KEY_NAMES]),
                ("anode_gate_pin", ["anode_gate"]), ("buzzer_pin", ["buzzer"])):
            self.assertEqual(pins(name), [records.pin(channel) for channel in recorded], name)


class TheRunnersFailureCommands(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: The runner accepts the inject and clear text commands for coffee heater open and steam heater open, and refuses an unknown failure name, listing the names it accepts
    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_inject_and_clear_take_every_registered_failure_and_refuse_any_other_by_listing_them(self):
        names = sorted(mains_plant.INJECTIONS)
        self.assertEqual(names, ["coffee-casting-temperature-not-established",
                                 "coffee-heater-open", "coffee-heater-switch-shorted",
                                 "heater-chain-partly-failed", "load-bypass-draw",
                                 "load-bypass-draw-below-trip", "load-draw-above-trip",
                                 "load-draw-below-trip", "load-leak",
                                 "load-power-contact-welded", "load-power-slow-to-close",
                                 "load-power-will-not-make", "mains-current-offset",
                                 "mains-current-reading-absent",
                                 "mains-current-reading-out-of-range",
                                 "mains-current-reading-stuck", "pump-switch-shorted",
                                 "steam-casting-temperature-not-established",
                                 "steam-heater-open", "steam-heater-switch-shorted",
                                 "valve-contact-stuck", "valve-drawing-weakly",
                                 "zero-crossing-reference-held-high",
                                 "zero-crossing-reference-held-low",
                                 "zero-crossing-reference-lost"])
        loop = runner.CommandLoop(rig.KEYS)
        for command in ("inject", "clear"):
            for name in names:
                self.assertEqual(loop.handle("%s %s" % (command, name)),
                                 "%s %s" % (command, name))
            for line in (command, command + " pump-open", command + " coffee-heater-open x"):
                with self.subTest(line=line):
                    with self.assertRaises(runner.Refused) as refused:
                        loop.handle(line)
                    self.assertIn(" ".join(names), str(refused.exception))

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    def test_mains_off_and_on_are_accepted_and_anything_else_after_mains_is_refused(self):
        loop = runner.CommandLoop(rig.KEYS)
        self.assertEqual(loop.handle("mains off"), "mains off")
        self.assertEqual(loop.handle("  mains   on "), "mains on")
        for line in ("mains", "mains up", "mains on off", "mains OFF", "mains off now"):
            with self.subTest(line=line):
                with self.assertRaises(runner.Refused) as refused:
                    loop.handle(line)
                self.assertIn("mains takes on or off", str(refused.exception))

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: refuses an unknown failure name, listing the names it accepts, in both the JSON and the text output
    def test_a_refusal_lists_the_failures_in_both_outputs(self):
        for text in (False, True):
            status, lines, machine = rig.converse_with(b"inject welded\n", text=text)
            self.assertEqual(status, 0)
            self.assertEqual(machine.sent, ["start", "stop"])
            self.assertIn(" ".join(sorted(mains_plant.INJECTIONS)), lines[1])
            self.assertIn("welded", lines[1])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: The runner accepts the inject and clear text commands; injection is never reachable over the controller's protocol
    def test_the_commands_reach_the_supply_through_the_emulators_side(self):
        seen = []

        def scenario(emulator):
            for line in ("inject coffee-heater-open", "inject steam-heater-open",
                         "inject load-power-will-not-make", "clear coffee-heater-open",
                         "clear load-power-will-not-make", "report"):
                emulator.command(line)
            seen.append(sorted(emulator.names["supply"].injected))
            emulator.command("stop")

        module = rig.plant_environment(self)
        emulator = rig.ControllerRig(module.PlantBridge(), scenario)
        self.assertEqual(seen, [["steam-heater-open"]])
        self.assertEqual(emulator.message("state")[0]["injected"], "steam-heater-open")
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            declared = [line.lower() for line in handle.read().splitlines() if "@ sysbus" in line]
        self.assertFalse([line for line in declared if "uart" in line or "usb" in line])

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_the_held_levels_are_laptop_commands_that_reach_the_supply(self):
        seen = []

        def scenario(emulator):
            for line in ("inject zero-crossing-reference-held-high", "report",
                         "inject zero-crossing-reference-held-low", "report",
                         "clear zero-crossing-reference-held-low", "report"):
                emulator.command(line)
                if line == "report":
                    seen.append(sorted(emulator.names["supply"].injected))
            emulator.command("stop")

        module = rig.plant_environment(self)
        rig.ControllerRig(module.PlantBridge(), scenario)
        self.assertEqual(seen, [["zero-crossing-reference-held-high"],
                                ["zero-crossing-reference-held-low"], []])
        with open(base.PLATFORM_TEMPLATE, encoding="utf-8") as handle:
            declared = [line.lower() for line in handle.read().splitlines() if "@ sysbus" in line]
        # No port the controller has could carry one of them to it.
        self.assertFalse([line for line in declared if "uart" in line or "usb" in line])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C4: the casting's heat is that of an element the contact powers
    def test_a_driven_element_without_power_heats_nothing(self):
        module = rig.plant_environment(self)
        for powered, warms in ((False, False), (True, True)):
            bridge = module.PlantBridge()
            clock = [0]
            bridge.attach_commanded_levels(lambda: [1000, 0, 0, 0])
            bridge.attach_heater_gate(lambda channel: powered)
            bridge.run_free(lambda: clock[0])
            cold = bridge.quantity(module.PLANT_QUANTITY_BREW_TEMPERATURE_C)
            for step in (10000, 5000000):
                clock[0] = step
                bridge.catch_up()
            self.assertEqual(
                bridge.quantity(module.PLANT_QUANTITY_BREW_TEMPERATURE_C) > cold + 1.0, warms)


#: A stand-in for the emulator's side that watches the supply and the firmware's
#: readings, halts the control loop and resets the controller on cue, and then
#: runs the shipped script unchanged.
WATCH = '''
import sys
sys.path.insert(0, r"%(peripherals)s")
import mains_plant
from Antmicro.Renode.Core import EmulationManager
from Antmicro.Renode.Time import ClockEntry
from System.Threading import Thread, ThreadStart

WATCH_MACHINE = monitor.Machine
WATCH_BUS = WATCH_MACHINE.SystemBus
WATCH_CPU = WATCH_MACHINE["sysbus.cpu"]
WATCH_STEP = WATCH_BUS.GetSymbolAddress("switch_on_step")
WATCH_STEP_CODE = WATCH_BUS.ReadWord(WATCH_STEP)
WATCH = {"done": 0, "armed": False, "first_edge": None, "pins": False, "wrapped": False}
CROSSINGS = []
#: The zero-crossing pin's level, sampled each tick once asked for, and when it
#: was last driven low, which is the edge the firmware counts.
PINS = []
FALLS = []
READINGS = []
VALUES = []
PENDING = [None]
#: Actions armed on the release of load power, and the readings judged since.
ARMED = []
JUDGED = [0]


def watch_now():
    # The plant stamps its edges after bringing the running core's time up to
    # date; a stamp taken from a hook on the core without doing the same lags
    # it by up to a quantum.
    found, current = WATCH_BUS.TryGetCurrentCPU()
    if found:
        current.SyncTime()
    return int(WATCH_MACHINE.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds)


switch = mains_plant.MainsPlant._switch


def watched_switch(self, crossing_us):
    switch(self, crossing_us)
    CROSSINGS.append("%%d %%d %%d %%d %%d %%d %%d" %% (
        crossing_us, self.drive(0), self.drive(1), self.contact_closed,
        self.conducting[0], self.conducting[1], self.last_edge_us is not None))


mains_plant.MainsPlant._switch = watched_switch

edge = mains_plant.MainsPlant.proof_of_life


def watched_edge(self, level, now_us):
    edge(self, level, now_us)
    if level and WATCH["first_edge"] is None:
        WATCH["first_edge"] = now_us


mains_plant.MainsPlant.proof_of_life = watched_edge


def released_for_us():
    """How long since the last proof-of-life edge, or -1 with none yet."""
    last = mains_plant.attached().last_edge_us
    return -1 if last is None else watch_now() - last


def perform(entry):
    """Do an armed action, and say when it was done."""
    ARMED.remove(entry)
    kind, figure, action = entry
    if action[0] in ("inject", "clear"):
        getattr(mains_plant.attached(), action[0])(action[1])
    elif action[0] == "reset":
        # Asked as from outside, for the thread that applies resets to pick up.
        with open(r"%(cue)s", "a") as handle:
            handle.write("reset\\n")
    else:
        import panel
        getattr(panel.get(), action[0])(action[1])
    with open(r"%(ack)s", "a") as handle:
        handle.write("did %%s %%d %%s %%d %%d\\n" %% (kind, figure, " ".join(action),
                                                  watch_now(), released_for_us()))


def watched_reading(cpu, address):
    # A reading taken this long after the last edge is one judging a draw.
    if released_for_us() > 100000:
        JUDGED[0] += 1
        for entry in [e for e in ARMED if e[0] == "judged" and e[1] == JUDGED[0]]:
            perform(entry)
    READINGS.append("%%d %%d" %% (watch_now(), cpu.GetRegisterUnsafe(2).RawValue))
    # The fifth argument, on the stack: where the reading is to be written.
    PENDING[0] = WATCH_BUS.ReadDoubleWord(cpu.GetRegisterUnsafe(13).RawValue)


WATCH_CPU.AddHook(WATCH_BUS.GetSymbolAddress("mains_rms_about_mean_milli"),
                  watched_reading)


def watched_value(cpu, address):
    value = WATCH_BUS.ReadDoubleWord(PENDING[0])
    VALUES.append("%%d %%d" %% (cpu.GetRegisterUnsafe(0).RawValue & 1,
                              value - (1 << 32) if value >> 31 else value))


def call_site(caller, callee):
    """Where `caller` resumes after calling `callee`: the instruction after the
    branch-with-link to it."""
    start = WATCH_BUS.GetSymbolAddress(caller)
    target = WATCH_BUS.GetSymbolAddress(callee)
    for at in range(start, start + 0x400, 2):
        first, second = WATCH_BUS.ReadWord(at), WATCH_BUS.ReadWord(at + 2)
        if first & 0xF800 != 0xF000 or second & 0xD000 != 0xD000:
            continue
        sign = (first >> 10) & 1
        offset = ((sign << 24) | ((1 ^ ((second >> 13) & 1) ^ sign) << 23)
                  | ((1 ^ ((second >> 11) & 1) ^ sign) << 22) | ((first & 0x3FF) << 12)
                  | ((second & 0x7FF) << 1)) - (sign << 25)
        if at + 4 + offset == target:
            return at + 4
    raise ValueError("%%s does not call %%s" %% (caller, callee))


# The value of each reading the confirmation takes, as the call returns it.
WATCH_CPU.AddHook(call_site("hw_mains_current_over_cycles", "mains_rms_about_mean_milli"),
                  watched_value)


def reset_controller():
    WATCH_BUS.WriteWord(WATCH_STEP, WATCH_STEP_CODE)
    for port in ("gpioPortA", "gpioPortC"):
        WATCH_MACHINE["sysbus." + port].Reset()
    for address, value in ((0x58020C00, 0xFFFFFFFF), (0x58020C14, 0),
                           (0x58020400, 0xFFFFFEBF), (0x58020414, 0),
                           (0x58021000, 0xFFFFFFFF), (0x58021014, 0)):
        WATCH_BUS.WriteDoubleWord(address, value)
    WATCH_MACHINE["sysbus.nvic"].Reset()
    WATCH_CPU.Reset()
    WATCH_CPU.VectorTableOffset = 0x08000000


def watch_falls():
    supply = mains_plant.attached()
    drive = supply.zero_cross

    def driven(level):
        if not level:
            FALLS.append(watch_now())
        drive(level)

    supply.zero_cross = driven
    WATCH["wrapped"] = True


def watch():
    if not WATCH["wrapped"]:
        watch_falls()
    if WATCH["pins"]:
        PINS.append("%%d %%d" %% (watch_now(), (WATCH_BUS.ReadDoubleWord(0x58020010) >> 10) & 1))
    try:
        with open(r"%(cue)s") as handle:
            cues = handle.read().split("\\n")[:-1]
    except IOError:
        cues = []
    for cue in cues[WATCH["done"]:]:
        if cue == "halt":
            WATCH_BUS.WriteWord(WATCH_STEP, 0xE7FE)
        elif cue == "halt-in-pulse":
            WATCH["armed"] = True
        elif cue == "reset":
            continue
        elif cue.startswith("when ") or cue.startswith("judged "):
            words = cue.split()
            if words[0] == "judged":
                JUDGED[0] = 0
            ARMED.append((words[0], int(words[1]), tuple(words[2:])))
        elif cue.startswith("slow-close "):
            mains_plant.attached().slow_operate_us = int(cue.split()[1])
        elif cue == "pins":
            del PINS[:]
            del CROSSINGS[:]
            WATCH["pins"] = True
        elif cue == "edges":
            with open(r"%(dump)s", "w") as handle:
                handle.write(str(WATCH_BUS.ReadDoubleWord(
                    WATCH_BUS.GetSymbolAddress("zero_cross_edges"))))
        elif cue.startswith("peek "):
            with open(r"%(dump)s", "w") as handle:
                handle.write(" ".join(str(WATCH_BUS.ReadDoubleWord(int(a)))
                                      for a in cue.split()[1:]))
        elif cue.startswith("poke "):
            symbol, offset, value = cue.split()[1:]
            WATCH_BUS.WriteDoubleWord(WATCH_BUS.GetSymbolAddress(symbol) + int(offset),
                                      int(value))
        elif cue == "outputs":
            commanded = WATCH_BUS.GetSymbolAddress("output_commanded_permille")
            with open(r"%(dump)s", "w") as handle:
                handle.write(" ".join(str(WATCH_BUS.ReadWord(commanded + 2 * index))
                                      for index in range(4)))
        elif cue == "levels":
            import panel
            with open(r"%(dump)s", "w") as handle:
                handle.write(" ".join("%%s%%d=%%d" %% (port, pin, level) for (port, pin), level
                                      in sorted(panel.get().external.items())))
        elif cue == "dump":
            with open(r"%(dump)s", "w") as handle:
                handle.write("\\n".join(["first %%s" %% WATCH["first_edge"],
                                        "closed %%s" %% mains_plant.attached().closed_us]
                    + ["crossing " + c for c in CROSSINGS]
                    + ["reading " + r for r in READINGS]
                    + ["pin " + p for p in PINS]
                    + ["fall %%d" %% f for f in FALLS]
                    + ["value " + v for v in VALUES]) + "\\n")
            del CROSSINGS[:]
            del READINGS[:]
            del VALUES[:]
            del PINS[:]
            del FALLS[:]
            WATCH["pins"] = False
            WATCH["first_edge"] = None
        with open(r"%(ack)s", "a") as handle:
            handle.write(cue + "\\n")
    WATCH["done"] = len(cues)
    supply = mains_plant.attached()
    for entry in [e for e in ARMED if e[0] == "when" and released_for_us() >= 1000 * e[1]]:
        perform(entry)
    if (WATCH["armed"] and supply.contact_closed and (supply.conducting[0]
                                                     or supply.conducting[1])):
        WATCH["armed"] = False
        WATCH_BUS.WriteWord(WATCH_STEP, 0xE7FE)
        with open(r"%(ack)s", "a") as handle:
            handle.write("halted %%d %%d %%d\\n" %% (watch_now(), supply.drive(0), supply.drive(1)))


# A reset is applied from outside the emulation's own thread, with it paused.
def watch_for_resets():
    done = 0
    while True:
        try:
            with open(r"%(cue)s") as handle:
                asked = handle.read().split("\\n")[:-1].count("reset")
        except IOError:
            asked = 0
        if asked > done:
            emulation = EmulationManager.Instance.CurrentEmulation
            emulation.PauseAll()
            reset_controller()
            emulation.StartAll()
            done += 1
            with open(r"%(ack)s", "a") as handle:
                handle.write("reset\\n")
        Thread.Sleep(50)


resetter = Thread(ThreadStart(watch_for_resets))
resetter.IsBackground = True
resetter.Start()

WATCH_MACHINE.ClockSource.AddClockEntry(ClockEntry(2000, 1000000, watch, WATCH_CPU, "watch"))
monitor.Parse(r"include @%(controller)s")
'''


#: Run ahead of the watching stand-in: as main is entered, control_init is made
#: to return false at once (movs r0, #0; bx lr), as it does for a description it
#: refuses. The image is patched only once the runner has checked it.
REFUSE = '''
REFUSE_BUS = monitor.Machine.SystemBus


def refuse_control(cpu, address):
    entry = REFUSE_BUS.GetSymbolAddress("control_init")
    REFUSE_BUS.WriteWord(entry, 0x2000)
    REFUSE_BUS.WriteWord(entry + 2, 0x4770)
    with open(r"%(refused)s", "a") as handle:
        handle.write("refused\\n")


monitor.Machine["sysbus.cpu"].AddHook(REFUSE_BUS.GetSymbolAddress("main"), refuse_control)
'''


class Machine(object):
    """The runner on the target artefact, or on another build's, with the watching
    stand-in. The image run is held to be the file that build wrote.

    The test's cleanup ends the emulator however the test ends. A machine that
    is done with before its test is, one of several cases or one of two in turn,
    is also held in a `with` block, so that no more than one emulator runs."""

    def __init__(self, test, refuse_control=False, artefact=None):
        artefact = artefact or rig.ARTEFACT
        directory = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, directory, True)
        self.cue = os.path.join(directory, "cue")
        self.ack = os.path.join(directory, "ack")
        self.dumped = os.path.join(directory, "dump")
        self.refused = os.path.join(directory, "refused")
        script = os.path.join(directory, "watch.py")
        with open(script, "w", encoding="utf-8") as handle:
            if refuse_control:
                handle.write(REFUSE % {"refused": self.refused})
            handle.write(WATCH % {"peripherals": base.PERIPHERALS, "cue": self.cue,
                                  "ack": self.ack, "dump": self.dumped,
                                  "controller": runner.CONTROLLER})
        self.session = rig.Session(test, factory=lambda a, e: runner.SimulatedMachine(
            a, e, controller=script), artefact=artefact)
        started = self.session.output.next_of("started")
        test.assertEqual((started["artefact"], started["sha256"]),
                         (artefact["path"], base.digest_of(artefact["path"])))
        self.test = test

    def __enter__(self):
        return self

    def __exit__(self, *failure):
        self.session.close()

    def report(self):
        self.session.send("report")
        record = self.session.output.next_of("state")
        while record["reason"] != "report":
            record = self.session.output.next_of("state")
        return record

    def after(self, sim_s):
        """The report once `sim_s` more of simulated time has passed."""
        record = self.report()
        end = record["sim_s"] + sim_s
        deadline = time.monotonic() + 600
        while record["sim_s"] < end:
            if time.monotonic() > deadline:
                raise AssertionError("simulated time reached only %.3f s" % record["sim_s"])
            time.sleep(min(0.5, max(0.01, end - record["sim_s"])))
            record = self.report()
        return record

    def acknowledged(self, start, timeout=120):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if os.path.exists(self.ack):
                with open(self.ack, encoding="utf-8") as handle:
                    found = [line for line in handle.read().split("\n")[:-1]
                             if line.startswith(start)]
                if found:
                    return found
            self.report()
            time.sleep(0.1)
        raise AssertionError("the stand-in never answered %s" % start)

    def cue_in(self, cue):
        before = len(self.acknowledged(cue)) if self._seen(cue) else 0
        with open(self.cue, "a", encoding="utf-8") as handle:
            handle.write(cue + "\n")
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if self._seen(cue) > before:
                return
            self.report()
            time.sleep(0.1)
        raise AssertionError("the stand-in never took %s" % cue)

    def _seen(self, cue):
        if not os.path.exists(self.ack):
            return 0
        with open(self.ack, encoding="utf-8") as handle:
            return handle.read().split("\n")[:-1].count(cue)

    def dump(self):
        self.cue_in("dump")
        with open(self.dumped, encoding="utf-8") as handle:
            lines = [line.split() for line in handle.read().split("\n") if line]
        first = None if lines[0][1] == "None" else int(lines[0][1])
        closed = [line for line in lines if line[0] == "closed"]
        self.closed_us = None if not closed or closed[0][1] == "None" else int(closed[0][1])
        crossings = [[int(v) for v in line[1:]] for line in lines if line[0] == "crossing"]
        self.values = [[int(v) for v in line[1:]] for line in lines if line[0] == "value"]
        readings = [[int(v) for v in line[1:]] for line in lines if line[0] == "reading"]
        self.pins = [[int(v) for v in line[1:]] for line in lines if line[0] == "pin"]
        self.falls = [int(line[1]) for line in lines if line[0] == "fall"]
        return first, crossings, readings

    def peek(self, addresses):
        self.cue_in("peek " + " ".join(str(a) for a in addresses))
        with open(self.dumped, encoding="utf-8") as handle:
            return [int(v) for v in handle.read().split()]

    def edges_counted(self):
        """The zero-crossing edges the firmware has counted."""
        self.cue_in("edges")
        with open(self.dumped, encoding="utf-8") as handle:
            return int(handle.read())

    def commanded(self):
        """The level each of the four load outputs is commanded to."""
        self.cue_in("outputs")
        with open(self.dumped, encoding="utf-8") as handle:
            return [int(v) for v in handle.read().split()]

    def levels(self):
        """The levels the panel ports' lines are being held at from outside."""
        self.cue_in("levels")
        with open(self.dumped, encoding="utf-8") as handle:
            return dict((name, int(level)) for name, level in
                        (part.split("=") for part in handle.read().split()))

    def tap(self, key="PWR"):
        """Press and release a key, held for longer than its contacts bounce."""
        self.session.send("press " + key)
        self.after(0.06)
        self.session.send("release " + key)

    def lines(self):
        return [json.loads(line) for line in self.session.output.all]


def hold_service_key(machine, seconds=2.4):
    """PRG pressed, held for `seconds` of simulated time and released."""
    machine.session.send("press PRG")
    record = machine.after(seconds)
    machine.session.send("release PRG")
    return record


def drive_pulses(crossings):
    """Each stretch of crossings that found a drive pin high, as (element,
    crossings counted, contact closed throughout, proof of life seen)."""
    pulses = []
    for element in (0, 1):
        run = []
        for crossing in crossings + [[0] * 7]:
            if crossing[1 + element]:
                run.append(crossing)
            elif run:
                pulses.append((run[0][0], element, len(run), all(c[3] for c in run),
                               run[0][6]))
                run = []
    return [pulse[1:] for pulse in sorted(pulses)]


class TheSimulatedMachineSwitchesOn(unittest.TestCase):

    def assert_standby(self, record):
        truth = record["simulator_truth"]
        self.assertEqual([n for n, on in record["indicators"].items() if on], [])
        self.assertFalse(record["buzzer"])
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)

    def assert_ready(self, record):
        truth = record["simulator_truth"]
        self.assertEqual([n for n, on in record["indicators"].items() if on], ["PWR"])
        self.assertTrue(truth["load_power_contact_closed"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["current_a_rms"], 0.055)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C3: The firmware commands load power only by producing those edges from completed control steps, one rising edge per completed pass of the machine step in the main loop and at least one every 12 ms, the output raised at the end of one pass and lowered at the start of the next with each high phase at least 50 µs and each low phase at least 100 µs, as the main board's interlock drive needs
    # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C9: The target firmware's proof-of-life output holds its low phase for at least 150 us and its high phase for at least 50 us before each edge that follows. The test that pins the two phases to the main board's record asserts both figures and fails on a low phase of 100 us. The simulated machine's interlock accepts a pulse only at the phases the board's record states, so firmware that shortens the low phase loses load power there. The bring-up reading of the output is stated at the same two figures. Out of scope: the 10 ms refresh, the 100 ms removal interval and every other firmware change.
    def test_each_proof_of_life_phase_from_the_press_to_ready_is_long_enough(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        record = machine.after(2.5)
        truth = record["simulator_truth"]
        self.assertGreaterEqual(truth["proof_of_life_shortest_high_s"], 50e-6)
        self.assertGreaterEqual(truth["proof_of_life_shortest_low_s"], 150e-6)
        self.assert_ready(record)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: with no key pressed after it comes up, the firmware image stays in standby: no proof-of-life edges, every load commanded off, every indicator and the buzzer off; a press and release of the power key runs the switch-on sequence in order
    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater for five whole mains cycles; the aggregate mains current is read over the last four cycles; a test holds both to simulated time at the plant's supply frequency
    def test_standby_is_held_until_the_press_which_runs_the_checks_to_ready(self):
        machine = Machine(self)
        # Three seconds of simulated time with nothing pressed: several times as
        # long as the whole sequence takes, so a sequence begun unasked would show.
        record = machine.after(3.0)
        self.assert_standby(record)
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        first, crossings, readings = machine.dump()
        self.assertIsNone(first)
        self.assertEqual(readings, [])
        self.assertEqual(drive_pulses(crossings), [])
        self.assertEqual([r for r in machine.lines() if r.get("reason") == "change"], [])

        machine.tap()
        record = machine.after(2.5)
        self.assert_ready(record)
        self.assertFalse(record["buzzer"])
        self.assertLessEqual(record["simulator_truth"]["proof_of_life_longest_gap_s"], 0.012)

        changes = [r for r in machine.lines() if r.get("reason") == "change"]
        sounding = [r for r in changes if r["buzzer"]]
        self.assertTrue(sounding, "the ready sound was never heard")
        ready_at = sounding[0]["sim_s"]
        self.assertTrue(all(r["indicators"]["PWR"] for r in sounding))
        self.assertTrue(sounding[0]["simulator_truth"]["load_power_contact_closed"])
        # Before ready: PWR alone, flashing slowly, which is the checking entry.
        before = [r for r in changes if r["sim_s"] < ready_at - 0.005]
        self.assertTrue(before[0]["indicators"]["PWR"])
        self.assertTrue(any(not r["indicators"]["PWR"] for r in before))
        self.assertFalse(any(r["buzzer"] for r in before))
        self.assertAlmostEqual(before[1]["sim_s"] - before[0]["sim_s"], 0.5, delta=0.03)

        first, crossings, readings = machine.dump()
        # Each heater with the contact open, coffee first, then coffee again
        # with load power commanded, each ten half-cycles: five whole cycles.
        self.assertEqual(drive_pulses(crossings),
                         [(0, 10, False, 0), (1, 10, False, 0), (0, 10, True, 1)])
        self.assertEqual(sum(c[4] for c in crossings), 10)
        self.assertEqual(sum(c[5] for c in crossings), 0)
        # Eight readings to ready, the last the repeat all-off reading after
        # the confirming draw, and then one for each window watched while ready;
        # each of the samples of four cycles of the 50 Hz supply, 80 ms of 256 us
        # samples, taken just after a crossing.
        self.assertGreater(len(readings), 8 + 5)
        for (before, _), (after, _) in zip(readings[8:], readings[9:]):
            self.assertAlmostEqual(after - before, 80000, delta=2000)
        for at, count in readings:
            self.assertAlmostEqual(count * SAMPLE_US, 80000, delta=2 * SAMPLE_US)
            since = ((2 * math.pi * 50.0 * at / 1e6 + mains_plant.PHASE) % math.pi) \
                / (2 * math.pi * 50.0) * 1e6
            self.assertLess(since, 3000, at)
        # Load power is commanded after the contact-open readings, and the
        # post-close reading's four cycles lie after the 200 ms settle.
        self.assertGreater(first, readings[4][0] - 1000)
        self.assertLess(first, readings[4][0] + 12000)
        self.assertGreaterEqual(readings[5][0] - 80000, first + 200000)

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: A controller reset returns the machine to standby, never to a point inside the sequence. A power key already held when the controller comes up or is reset is not a press until it has been released and pressed again
    def test_a_reset_returns_to_standby_and_a_held_key_is_not_a_press(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        record = machine.after(0.15)
        self.assertEqual(record["simulator_truth"]["load_power_contact_closed"], False)
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        self.assertTrue(any(r["indicators"]["PWR"] for r in machine.lines()
                            if r.get("reason") == "change"), "the checks had not begun")
        machine.dump()

        # Reset part-way through the checks, with the power key held.
        machine.session.send("press PWR")
        machine.cue_in("reset")
        machine.after(0.3)
        machine.dump()
        record = machine.after(2.0)
        self.assert_standby(record)
        first, crossings, readings = machine.dump()
        self.assertIsNone(first)
        self.assertEqual(readings, [])
        self.assertEqual(drive_pulses(crossings), [])

        machine.session.send("release PWR")
        self.assert_standby(machine.after(0.5))
        machine.tap()
        self.assert_ready(machine.after(2.5))

        # And from ready.
        machine.cue_in("reset")
        record = machine.after(0.5)
        self.assert_standby(record)
        self.assertLessEqual(record["simulator_truth"]["contact_opened_s"]
                             - record["simulator_truth"]["proof_of_life_last_edge_s"], 0.1)
        later = machine.after(1.0)
        self.assert_standby(later)
        self.assertEqual(later["simulator_truth"]["proof_of_life_last_edge_s"],
                         record["simulator_truth"]["proof_of_life_last_edge_s"])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater for five whole mains cycles starting at a supply zero crossing, with every other load off, and the aggregate mains current is read over the last four cycles, ending at a zero crossing, by the same reading operation that takes the all-off readings. Cycles are counted from the zero-crossing edges the main board presents, two falling edges per mains cycle as its supply-timing front end records, so a whole cycle is two counted edges; they are never assumed from a nominal supply frequency, and a test holds the five-cycle pulse and the four-cycle reading to simulated time at the plant's supply frequency. A rise of at least 1.0 A over the post-close all-off reading of equal length, taken after load power is commanded and has settled, is a confirming draw. The heaters pulsed with the contact open are pulsed first to confirm, the coffee heater first and the steam heater only where the coffee heater does not draw, and only their draw confirms; a heater is pulsed only where its casting temperature is established (its reading carries a valid status) and below the existing protection trip point for that thermoblock; a heater not pulsed with the contact open is pulsed, if at all, only after none of those draws, and its draw never confirms (that later pulse and the outcome it gives are delivered by the cannot-run leaf). With the coffee heater injected open, load power is still confirmed by the steam heater where it was pulsed with the contact open. Where no pulsed heater gives a confirming draw (both heaters injected open), load power is released and the ready entry is never shown. A confirmed run ends with the ready entry shown on the indicator and buzzer pins: switched on, checks passed and load power confirmed with every load off, with no thermal claim. Out of scope: what follows when no heater draws, which the retry leaf delivers, and the cases where the checks cannot run.
    def test_a_refused_control_description_never_starts_the_switch_on(self):
        machine = Machine(self, refuse_control=True)
        machine.after(0.5)
        self.assertTrue(os.path.exists(machine.refused), "control_init was not made to refuse")
        machine.tap()
        record = machine.after(2.5)
        self.assert_standby(record)
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        first, crossings, readings = machine.dump()
        self.assertIsNone(first)
        self.assertEqual(readings, [])
        self.assertEqual(drive_pulses(crossings), [])
        self.assertEqual([r for r in machine.lines() if r.get("reason") == "change"], [])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: With the coffee heater injected open, load power is still confirmed by the steam heater. Where no pulsed heater gives a confirming draw (both heaters injected open), load power is released and the ready entry is never shown
    def test_the_injected_heaters_are_confirmed_by_the_other_or_never_ready(self):
        machine = Machine(self)
        machine.session.send("inject coffee-heater-open")
        machine.after(0.5)
        machine.tap()
        record = machine.after(2.5)
        self.assert_ready(record)
        self.assertEqual(record["simulator_truth"]["injected"], ["coffee-heater-open"])
        _, crossings, _ = machine.dump()
        self.assertEqual([p[0] for p in drive_pulses(crossings)], [0, 1, 0, 1])
        self.assertEqual(sum(c[4] for c in crossings), 0)
        self.assertEqual(sum(c[5] for c in crossings), 10)

        machine.session.send("inject steam-heater-open")
        machine.cue_in("reset")
        machine.after(0.5)
        machine.dump()
        heard = len(machine.lines())
        machine.tap()
        record = machine.after(3.0)
        _, crossings, _ = machine.dump()
        self.assertEqual([p[0] for p in drive_pulses(crossings)], [0, 1, 0, 1])
        self.assertTrue(any(c[3] for c in crossings), "load power was never commanded")
        self.assertEqual(sum(c[4] + c[5] for c in crossings), 0)
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        self.assertLessEqual(record["simulator_truth"]["contact_opened_s"]
                             - record["simulator_truth"]["proof_of_life_last_edge_s"], 0.1)
        states = [r for r in machine.lines()[heard:] if r["type"] == "state"]
        self.assertFalse(any(r["buzzer"] for r in states), "the ready sound was heard")
        # The indicator goes on flashing, so ready's steady light is never shown.
        self.assertTrue(any(not r["indicators"]["PWR"] for r in states
                            if r["sim_s"] > record["sim_s"] - 1.2))

        machine.session.send("clear coffee-heater-open", "clear steam-heater-open")
        machine.cue_in("reset")
        machine.after(0.5)
        machine.tap()
        record = machine.after(2.5)
        self.assert_ready(record)
        self.assertEqual(record["simulator_truth"]["injected"], [])

    # SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C3: Halting the firmware's control loop from the emulator side opens the contact within 100 ms of the last edge, and no heater draws after it, both with load power confirmed and with the loop halted during a confirming pulse while a heater drive pin is high
    def test_halting_the_loop_opens_the_contact_confirmed_and_during_a_pulse(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        self.assert_ready(machine.after(2.5))

        machine.cue_in("halt")
        record = machine.after(0.5)
        truth = record["simulator_truth"]
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertLessEqual(truth["contact_opened_s"] - truth["proof_of_life_last_edge_s"], 0.1)
        later = machine.after(0.5)["simulator_truth"]
        self.assertEqual(later["proof_of_life_last_edge_s"], truth["proof_of_life_last_edge_s"])

        machine.cue_in("reset")
        machine.after(0.5)
        machine.dump()
        machine.cue_in("halt-in-pulse")
        machine.tap()
        halted = machine.acknowledged("halted")[0].split()
        self.assertIn("1", halted[2:], "no drive pin was high at the halt")
        record = machine.after(1.0)
        truth = record["simulator_truth"]
        # The halt is written between quanta, so the core may have run up to one
        # quantum past the instant stamped before the write takes hold.
        self.assertLessEqual(truth["proof_of_life_last_edge_s"],
                             int(halted[1]) / 1e6 + float(runner.GLOBAL_QUANTUM_S))
        self.assertLessEqual(truth["contact_opened_s"] - truth["proof_of_life_last_edge_s"], 0.1)
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["current_a_rms"], 0.055)
        _, crossings, _ = machine.dump()
        opened = truth["contact_opened_s"] * 1e6
        after = [c for c in crossings if c[0] > opened]
        self.assertGreater(len(after), 20)
        self.assertTrue(all(c[1] or c[2] for c in after), "the drive pin did not stay high")
        self.assertEqual(sum(c[4] + c[5] for c in after), 0)


class AWeldedContactIsFoundAndLatched(unittest.TestCase):

    LIT = {"PWR", "MAN", "ONE", "TWO", "PRG"}

    def assert_dark_standby(self, record):
        self.assertEqual([n for n, on in record["indicators"].items() if on], [])
        self.assertFalse(record["buzzer"])
        self.assertIsNone(record["condition"])

    def assert_ready(self, record):
        truth = record["simulator_truth"]
        self.assertEqual([n for n, on in record["indicators"].items() if on], ["PWR"])
        self.assertEqual(record["condition"], "ready")
        self.assertTrue(truth["load_power_contact_closed"])
        self.assertEqual(truth["current_a_rms"], 0.055)

    def welded_machine(self):
        machine = Machine(self)
        machine.session.send("inject load-power-contact-welded")
        machine.after(0.5)
        return machine

    def assert_found(self, machine):
        """The state a weld found at switch-on leaves, and that only the one coffee
        pulse, with the contact never commanded, was run to find it."""
        record = machine.after(3.0)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], "contact-welded")
        self.assertTrue(truth["load_power_contact_closed"])
        self.assertEqual(truth["injected"], ["load-power-contact-welded"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        first, crossings, readings = machine.dump()
        self.assertIsNone(first)
        self.assertEqual(drive_pulses(crossings), [(0, 10, True, 0)])
        self.assertEqual(sum(c[4] for c in crossings), 10)
        self.assertEqual(sum(c[5] for c in crossings), 0)
        return record

    @staticmethod
    def changes_after(machine, sim_s):
        return [r for r in machine.lines()
                if r.get("reason") == "change" and r["sim_s"] > sim_s]

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    def test_an_injected_weld_is_caught_before_load_power_and_shown_as_disconnect(self):
        machine = self.welded_machine()
        machine.tap()
        record = machine.after(0.5)
        self.assertEqual(record["simulator_truth"]["injected"], ["load-power-contact-welded"])
        self.assert_found(machine)
        started = record["sim_s"]
        # Nothing ever produced a proof-of-life edge, however long it stands.
        record = machine.after(30.0)
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        self.assertEqual(record["condition"], "contact-welded")
        self.assertTrue(record["simulator_truth"]["load_power_contact_closed"])

        changes = self.changes_after(machine, started)
        # All five keys, flashing fast: each lit for 125 ms and dark for 125 ms.
        self.assertTrue(any({n for n, on in r["indicators"].items() if on} == self.LIT
                            for r in changes))
        lit = [r["sim_s"] for i, r in enumerate(changes)
               if r["indicators"]["PWR"] and (i == 0 or not changes[i - 1]["indicators"]["PWR"])]
        self.assertGreater(len(lit), 20)
        self.assertAlmostEqual(lit[11] - lit[10], 0.25, delta=0.03)
        # The disconnect sound, repeating: beeps keep coming a minute on.
        beeps = [r["sim_s"] for i, r in enumerate(changes)
                 if r["buzzer"] and (i == 0 or not changes[i - 1]["buzzer"])]
        self.assertGreater(len(beeps), 10)
        assert_flashing_to(self, changes, "contact-welded", record["sim_s"])
        assert_sounding_to(self, changes, "contact-welded", record["sim_s"])

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    def test_a_power_press_silences_the_sound_only_and_the_service_key_does_nothing(self):
        machine = self.welded_machine()
        machine.tap()
        self.assert_found(machine)

        machine.tap("PRG")
        record = machine.after(2.0)
        self.assertEqual(record["condition"], "contact-welded")
        assert_sounding_to(self, self.changes_after(machine, record["sim_s"] - 1.5),
                           "contact-welded", record["sim_s"])

        machine.tap("PWR")
        silenced = machine.after(0.5)["sim_s"]
        record = machine.after(5.0)
        self.assertEqual(record["condition"], "contact-welded")
        after = self.changes_after(machine, silenced)
        self.assertTrue(after and not any(r["buzzer"] for r in after))
        self.assertTrue(any(r["indicators"]["PWR"] for r in after))
        self.assertTrue(any(not r["indicators"]["PWR"] for r in after))
        assert_flashing_to(self, after, "contact-welded", record["sim_s"])
        machine.tap("PWR")
        record = machine.after(10.0)
        self.assertEqual(record["condition"], "contact-welded")
        assert_flashing_to(self, self.changes_after(machine, silenced), "contact-welded",
                           record["sim_s"])
        self.assertFalse([r for r in self.changes_after(machine, silenced) if r["buzzer"]])
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        self.assertTrue(record["simulator_truth"]["load_power_contact_closed"])

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    def test_a_reset_drops_to_standby_and_the_next_press_finds_the_weld_again(self):
        machine = self.welded_machine()
        machine.tap()
        self.assert_found(machine)
        machine.tap("PWR")
        machine.after(1.0)

        machine.cue_in("reset")
        record = machine.after(2.0)
        self.assert_dark_standby(record)
        truth = record["simulator_truth"]
        self.assertIsNone(truth["proof_of_life_last_edge_s"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["injected"], ["load-power-contact-welded"])
        first, crossings, readings = machine.dump()
        self.assertEqual(drive_pulses(crossings), [])

        machine.tap()
        record = machine.after(0.5)
        self.assert_found(machine)
        # The disconnect sounds afresh: the silencing did not survive the reset.
        later = machine.after(2.0)["sim_s"]
        assert_sounding_to(self, self.changes_after(machine, later - 2.5), "contact-welded",
                           later)

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    def test_removing_and_restoring_mains_darkens_the_panel_and_the_weld_is_found_again(self):
        machine = self.welded_machine()
        machine.tap()
        self.assert_found(machine)

        machine.session.send("mains off")
        record = machine.after(2.0)
        self.assert_dark_standby(record)
        truth = record["simulator_truth"]
        self.assertEqual(truth["current_a_rms"], 0.0)
        self.assertEqual(truth["injected"], ["load-power-contact-welded"])
        self.assertEqual(self.changes_after(machine, record["sim_s"] - 1.0), [])
        # A press with no supply does nothing.
        machine.tap()
        record = machine.after(2.0)
        self.assert_dark_standby(record)
        self.assertEqual(record["simulator_truth"]["current_a_rms"], 0.0)
        first, crossings, readings = machine.dump()
        self.assertEqual(drive_pulses(crossings), [])

        machine.session.send("mains on")
        record = machine.after(2.0)
        self.assert_dark_standby(record)
        self.assertEqual(record["simulator_truth"]["injected"], ["load-power-contact-welded"])
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        machine.tap()
        machine.after(0.5)
        self.assert_found(machine)

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
    def test_clearing_the_injection_lets_the_next_switch_on_run_to_ready(self):
        machine = self.welded_machine()
        machine.tap()
        self.assert_found(machine)

        machine.session.send("clear load-power-contact-welded")
        record = machine.after(1.0)
        self.assertEqual(record["simulator_truth"]["injected"], [])
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        # The latch holds until mains is removed: a press only silences.
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])

        machine.session.send("mains off")
        machine.after(1.0)
        machine.session.send("mains on")
        self.assert_dark_standby(machine.after(2.0))
        machine.tap()
        self.assert_ready(machine.after(3.0))


    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    def test_a_controller_reset_also_ends_the_latch_and_the_next_press_runs_to_ready(self):
        machine = self.welded_machine()
        machine.tap()
        self.assert_found(machine)

        machine.session.send("clear load-power-contact-welded")
        record = machine.after(1.0)
        self.assertEqual(record["simulator_truth"]["injected"], [])
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        # The weld is gone from the plant but the latch lives in the controller.
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])

        machine.cue_in("reset")
        self.assert_dark_standby(machine.after(2.0))
        machine.tap()
        self.assert_ready(machine.after(3.0))

    # SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
    def test_a_weld_injected_in_the_retry_wait_is_found_by_the_retry_and_latched(self):
        machine = Machine(self)
        machine.session.send("inject load-power-will-not-make")
        machine.after(0.5)
        machine.tap()
        record = machine.after(0.5)
        deadline = record["sim_s"] + 60.0
        while record["condition"] != "checking-or-retrying":
            self.assertLess(record["sim_s"], deadline, "the retrying entry never showed")
            record = machine.after(0.5)
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "checking-or-retrying")
        last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
        self.assertIsNotNone(last_edge)

        # The weld appears during the wait.
        machine.session.send("clear load-power-will-not-make")
        machine.session.send("inject load-power-contact-welded")
        record = machine.after(40.0)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], "contact-welded")
        self.assertEqual(truth["injected"], ["load-power-contact-welded"])
        self.assertTrue(truth["load_power_contact_closed"])
        self.assertEqual(truth["proof_of_life_last_edge_s"], last_edge)
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        first, crossings, readings = machine.dump()
        found = drive_pulses(crossings)
        self.assertEqual(found[-1][:3], (0, 10, True))

        # No further attempt over a further retry interval, and no load power report.
        record = machine.after(40.0)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], "contact-welded")
        self.assertEqual(truth["proof_of_life_last_edge_s"], last_edge)
        first, crossings, readings = machine.dump()
        self.assertEqual(drive_pulses(crossings), [])


class UnconfirmedLoadPowerIsRetriedAndReported(unittest.TestCase):

    def assert_ready(self, record):
        truth = record["simulator_truth"]
        self.assertEqual([n for n, on in record["indicators"].items() if on], ["PWR"])
        self.assertEqual(record["condition"], "ready")
        self.assertTrue(truth["load_power_contact_closed"])
        self.assertEqual(truth["current_a_rms"], 0.055)

    @staticmethod
    def attempts(samples):
        """(release, first sighting) of each attempt after the first, from the
        reports' proof-of-life truth: an attempt is the proof-of-life edges coming
        back after at least 10 s without them. The release is the last edge before
        the stall; the sighting is the report that first showed the edges back."""
        found = []
        previous = None
        for sim_s, last_edge_s in samples:
            if last_edge_s is None:
                continue
            if previous is not None and last_edge_s != previous and sim_s - previous > 10.0:
                found.append((previous, sim_s))
            previous = last_edge_s
        return found

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C1: Every switch-on run ends with the panel showing ready or held off, told apart on the power indicator
    def test_a_contact_that_will_not_make_is_retried_about_every_30_s_and_reported_after_10_minutes(self):
        machine = Machine(self)
        machine.session.send("inject load-power-will-not-make")
        machine.after(0.5)
        machine.tap()
        samples = []
        conditions = []
        record = machine.after(0.5)
        # 10 minutes from the first release, the attempt then running, and a minute
        # of the machine left alone after the report.
        deadline = None
        while deadline is None or record["sim_s"] < deadline:
            record = machine.after(0.5)
            truth = record["simulator_truth"]
            samples.append((record["sim_s"], truth["proof_of_life_last_edge_s"]))
            conditions.append((record["sim_s"], record["condition"]))
            self.assertFalse(truth["load_power_contact_closed"])
            self.assertEqual(truth["injected"], ["load-power-will-not-make"])
            self.assertEqual(truth["current_a_rms"], 0.055)
            if deadline is None and record["sim_s"] > 5.0:
                first_release = self.attempts_first_release(samples)
                if first_release is not None:
                    deadline = first_release + 600.0 + 60.0
        first_release = self.attempts_first_release(samples)

        # The retrying entry while waiting, from the pins: PWR flashing slowly.
        waiting = [c for at, c in conditions if first_release + 3.0 < at < first_release + 25.0]
        self.assertTrue(waiting)
        self.assertEqual(set(waiting), {"checking-or-retrying"})

        # An attempt about every 30 s from each release: the 30 s, the 0.55 s the
        # sequence takes before its first edge, and a reporting step of under a
        # second and a half.
        attempts = self.attempts(samples)
        self.assertGreaterEqual(len(attempts), 18)
        self.assertLessEqual(len(attempts), 20)
        for release, seen in attempts:
            self.assertGreaterEqual(seen - release, 30.0)
            self.assertLessEqual(seen - release, 33.0)

        # The fault: the first sound the buzzer makes, which the retrying entry
        # never makes, 600 s after the first release or at the end of the attempt
        # then running, which takes under 3 s.
        lines = [r for r in machine.lines() if r.get("reason") == "change"]
        sounding = [r for r in lines if r["buzzer"]]
        self.assertTrue(sounding, "the needs-you sound was never heard")
        reported = sounding[0]["sim_s"]
        self.assertGreaterEqual(reported - first_release, 600.0)
        self.assertLessEqual(reported - first_release, 603.0)
        # Three beeps, one every 250 ms, each lit for 125 ms (and the 10 ms window).
        beeps = [start for start, _ in assert_finite_sound(self, lines, 3, record["sim_s"])]
        self.assertAlmostEqual(beeps[1] - beeps[0], 0.25, delta=0.04)
        self.assertAlmostEqual(beeps[2] - beeps[1], 0.25, delta=0.04)

        # From then on the entry reads load power not confirmed, the key flashing
        # fast, and nothing more is attempted: no proof-of-life edge, contact open.
        later = [c for at, c in conditions if at > reported + 3.0]
        self.assertTrue(later)
        self.assertEqual(set(later), {"load-power-not-confirmed"})
        after = [r for r in lines if r["sim_s"] > reported + 1.0]
        pwr = [r for r in after if r["indicators"]["PWR"]]
        self.assertTrue(pwr and any(not r["indicators"]["PWR"] for r in after))
        self.assertAlmostEqual(after[1]["sim_s"] - after[0]["sim_s"], 0.125, delta=0.03)
        assert_flashing_to(self, after, "load-power-not-confirmed", record["sim_s"])
        released = [last for at, last in samples if at > reported + 1.0]
        self.assertEqual(len(set(released)), 1)

    @staticmethod
    def attempts_first_release(samples):
        """The last proof-of-life edge before the first stall of 5 s: the first
        release for want of a draw."""
        previous = None
        for sim_s, last_edge_s in samples:
            if last_edge_s is None:
                continue
            if previous is not None and sim_s - last_edge_s > 5.0:
                return last_edge_s
            previous = last_edge_s
        return None

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C3: The runner's inject command for load power will not make, given from outside the firmware, holds the plant's contact open although proof-of-life edges arrive. The firmware's confirmation sees no heater draw, releases load power, shows the retrying entry and, after about 10 minutes, the load power not confirmed entry, all observed on the simulated panel's pins; no injected state is visible to the firmware other than through the aggregate mains current. The runner's state line carries the documented condition field, labelled as decoded from the pins and not as simulator truth, reading the checking or retrying condition while waiting and load power not confirmed after the ten minutes. Clearing the injection lets the next retry confirm and end in ready. The injection is not reachable over the controller's protocol. Out of scope: the other named injections, which the sibling leaves add.
    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
    def test_clearing_the_injection_lets_the_next_retry_confirm_and_end_in_ready(self):
        machine = Machine(self)
        machine.session.send("inject load-power-will-not-make")
        machine.after(0.5)
        machine.tap()
        record = machine.after(6.0)
        truth = record["simulator_truth"]
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertIsNotNone(truth["proof_of_life_last_edge_s"])
        self.assertEqual(record["condition"], "checking-or-retrying")
        self.assertFalse(record["buzzer"])

        machine.session.send("clear load-power-will-not-make")
        record = machine.after(2.0)
        self.assertEqual(record["simulator_truth"]["injected"], [])
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        self.assertEqual(record["condition"], "checking-or-retrying")

        # The retry is 30 s after the release, a little over 2 s after the press.
        record = machine.after(34.0)
        self.assert_ready(record)
        self.assertEqual(record["simulator_truth"]["injected"], [])
        changes = [r for r in machine.lines() if r.get("reason") == "change"]
        found = assert_finite_sound(self, changes, declared_showing()["ready"][2][0],
                                    record["sim_s"])
        self.assertGreater(found[0][0], 30.0)

    # SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C1: On the first attempt and on every retry, proof-of-life edges begin only while every load output (both heaters, the pump and the valve) is commanded off. Once load power is confirmed it is kept available while the machine is switched on: over a duration the test states, long enough to span several of the retry intervals that would have run had load power been released, in ready no gap between proof-of-life edges exceeds 12 ms and the contact never opens, so load power is not switched for each use. Out of scope: running loads in service, which later increments deliver, and removal of load power by a fault or the power key, which the sibling leaves verify.
    def test_confirmed_load_power_is_kept_through_several_retry_intervals(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        self.assert_ready(machine.after(2.5))
        # More than three retry intervals of the 30 s a release would have cost.
        record = machine.after(100.0)
        truth = record["simulator_truth"]
        self.assert_ready(record)
        self.assertIsNone(truth["contact_opened_s"])
        self.assertLessEqual(truth["proof_of_life_longest_gap_s"], 0.012)
        self.assertGreater(truth["proof_of_life_last_edge_s"], record["sim_s"] - 0.05)
        self.assertEqual(truth["injected"], [])



class ALoadDrawingWhileCommandedOffIsFoundAtSwitchOn(unittest.TestCase):

    LIT = {"PWR", "PRG"}

    def switched_on(self, *injections, slow_close_us=None):
        machine = Machine(self)
        for name in injections:
            machine.session.send("inject " + name)
        if slow_close_us is not None:
            machine.cue_in("slow-close %d" % slow_close_us)
        machine.after(0.5)
        machine.tap()
        return machine

    def assert_found(self, machine, injected):
        """The load-draws state the pins show once the checks have run: load power
        released with the contact open, no load driven, and PWR and PRG flashing
        with the fault sound, never the not-confirmed entry."""
        record = machine.after(4.0)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], "load-draws-while-off")
        self.assertEqual(truth["injected"], sorted(injected))
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["current_a_rms"], 0.055)
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        # Nothing keeps coming: no proof-of-life edge a few seconds on.
        last_edge = truth["proof_of_life_last_edge_s"]
        record = machine.after(10.0)
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertEqual(record["condition"], "load-draws-while-off")
        lit = {n for n, on in record["indicators"].items() if on}
        self.assertTrue(lit <= self.LIT)
        return record

    def assert_pins(self, machine, since_s):
        until = machine.report()["sim_s"]
        changes = [r for r in machine.lines()
                   if r.get("reason") == "change" and r["sim_s"] > since_s]
        self.assertTrue(any({n for n, on in r["indicators"].items() if on} == self.LIT
                            for r in changes))
        # The fault sound, two beeps once, and the keys still flashing after it.
        assert_finite_sound(self, changes, 2, until)
        assert_flashing_to(self, changes, "load-draws-while-off", until)

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C2: Each of coffee-heater switch shorted, steam-heater switch shorted, pump switch shorted and valve contact stuck, injected from outside the firmware by the runner's text command, is caught at switch-on and shown on the simulated panel as a load drawing while commanded off. A shorted coffee-heater switch is reported as a load drawing while commanded off, not as load power not confirmed. Out of scope: an open pump or valve, which nothing in this thread can observe, and the full pump and valve plant, which the confirmation-while-running increment owns.
    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
    def test_each_failed_closed_load_is_caught_at_switch_on_and_shown_as_a_load_drawing(self):
        for name in ("coffee-heater-switch-shorted", "steam-heater-switch-shorted",
                     "pump-switch-shorted", "valve-contact-stuck"):
            with self.subTest(injected=name):
                with self.switched_on(name) as machine:
                    started = machine.report()["sim_s"]
                    self.assert_found(machine, [name])
                    self.assert_pins(machine, started)
                    # No load ever ran behind the closed contact for long: the
                    # heaters were never pulsed with load power to confirm it once
                    # the short was seen, and nothing conducts now.
                    first, crossings, readings = machine.dump()
                    self.assertIsNotNone(first)
                    self.assertEqual(crossings[-1][4:6], [0, 0])

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C2: Each of coffee-heater switch shorted, steam-heater switch shorted, pump switch shorted and valve contact stuck, injected from outside the firmware by the runner's text command, is caught at switch-on and shown on the simulated panel as a load drawing while commanded off. A shorted coffee-heater switch is reported as a load drawing while commanded off, not as load power not confirmed. Out of scope: an open pump or valve, which nothing in this thread can observe, and the full pump and valve plant, which the confirmation-while-running increment owns.
    def test_a_shorted_coffee_heater_is_found_by_the_post_close_reading_before_any_confirming_pulse(self):
        machine = self.switched_on("coffee-heater-switch-shorted")
        self.assert_found(machine, ["coffee-heater-switch-shorted"])
        first, crossings, readings = machine.dump()
        # Only the two open pulses, then the post-close reading found it: six
        # readings in all, and no pulse was begun with the contact commanded.
        pulses = drive_pulses(crossings)
        self.assertEqual(pulses, [(0, 10, False, 0), (1, 10, False, 0)])
        self.assertEqual(len(readings), 6)

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
    def test_a_reset_drops_to_standby_the_next_press_finds_it_again_and_a_cleared_failure_runs_to_ready(self):
        machine = self.switched_on("pump-switch-shorted")
        self.assert_found(machine, ["pump-switch-shorted"])
        machine.cue_in("reset")
        record = machine.after(2.0)
        # The fault comes back at start until PRG is held.
        self.assertEqual(record["condition"], "load-draws-while-off")
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])
        machine.tap()
        self.assert_found(machine, ["pump-switch-shorted"])

        machine.session.send("clear pump-switch-shorted")
        machine.cue_in("reset")
        machine.after(1.0)
        hold_service_key(machine)
        machine.after(0.4)
        machine.tap()
        record = machine.after(4.0)
        self.assertEqual(record["condition"], "ready")
        self.assertTrue(record["simulator_truth"]["load_power_contact_closed"])
        self.assertEqual(record["simulator_truth"]["current_a_rms"], 0.055)

    def calibrated_delay_us(self):
        """A close delay in the gap between the post-close reading and the end
        of the confirming pulse, taken from the simulated times a normal switch-on
        stamps: the all-off reading after load power, and the end of the pulse
        that confirms it, both from the first proof-of-life edge."""
        with self.switched_on() as machine:
            machine.after(4.0)
            first, crossings, readings = machine.dump()
            post_close_us = readings[5][0]
            pulse_end_us = self.pulse_end_us(crossings, post_close_us)
            self.assertLess(post_close_us, pulse_end_us)
            self.assertGreater(pulse_end_us - post_close_us, 50000)
            return (post_close_us + pulse_end_us) // 2 - first

    @staticmethod
    def pulse_end_us(crossings, after_us):
        """When the confirming pulse ends: the half-cycle after the last crossing
        that found a heater drive high past `after_us`."""
        driven = [c[0] for c in crossings if (c[1] or c[2]) and c[0] > after_us]
        return driven[-1] + HALF_US

    def assert_close_between(self, machine, bounds_after):
        """Both bounds as the run stamped them: the end of the post-close
        reading, the close, the end of the confirming pulse."""
        first, crossings, readings = machine.dump()
        post_close_us = readings[5][0]
        pulse_end_us = self.pulse_end_us(crossings, post_close_us - 1)
        closed_us = machine.closed_us
        self.assertIsNotNone(closed_us)
        self.assertLess(post_close_us, closed_us)
        self.assertLess(closed_us, pulse_end_us)

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C3: An injected slow-closing contact, closing after a delay the test states that places the close after the post-close reading and before the confirming pulse ends, together with a shorted pump switch, and separately together with a shorted steam-heater switch, is caught as a load drawing while commanded off and load power is not kept. The test states both bounds from simulated times stamped at the end of the post-close reading, at the close and at the end of the confirming pulse, rather than from assumed delays, and steps simulated time to each. Out of scope: a contact that never closes, which the retry leaf covers.
    def test_a_late_closing_contact_with_a_short_behind_it_is_caught_and_load_power_is_not_kept(self):
        delay_us = self.calibrated_delay_us()
        for shorted in ("pump-switch-shorted", "steam-heater-switch-shorted"):
            with self.subTest(shorted=shorted):
                machine = self.switched_on("load-power-slow-to-close", shorted,
                                           slow_close_us=delay_us)
                started = machine.report()["sim_s"]
                self.assert_found(machine, ["load-power-slow-to-close", shorted])
                self.assert_close_between(machine, delay_us)
                self.assert_pins(machine, started)
                truth = machine.report()["simulator_truth"]
                self.assertFalse(truth["load_power_contact_closed"])

    # SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C3: An injected slow-closing contact, closing after a delay the test states that places the close after the post-close reading and before the confirming pulse ends, together with a shorted pump switch, and separately together with a shorted steam-heater switch, is caught as a load drawing while commanded off and load power is not kept. The test states both bounds from simulated times stamped at the end of the post-close reading, at the close and at the end of the confirming pulse, rather than from assumed delays, and steps simulated time to each. Out of scope: a contact that never closes, which the retry leaf covers.
    def test_a_late_closing_contact_with_nothing_behind_it_is_not_a_load_drawing(self):
        delay_us = self.calibrated_delay_us()
        with self.switched_on("load-power-slow-to-close", slow_close_us=delay_us) as machine:
            record = machine.after(8.0)
            truth = record["simulator_truth"]
            self.assertEqual(record["condition"], "ready")
            self.assertTrue(truth["load_power_contact_closed"])
            self.assertEqual(truth["current_a_rms"], 0.055)
            self.assertEqual(truth["injected"], ["load-power-slow-to-close"])


class ChecksThatCannotRunHoldLoadPowerOff(unittest.TestCase):

    LIT = {"PWR", "MAN"}

    @staticmethod
    def started(machine):
        machine.after(0.5)
        machine.tap()

    @staticmethod
    def once_load_power_is_commanded(machine):
        """The report that first shows the contact closed, which only the proof-of-life
        edges of a commanded load power bring about: the weld check is over and the
        confirming pulses are not yet begun. The caller acts on the next command."""
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            record = machine.report()
            if record["simulator_truth"]["load_power_contact_closed"]:
                return record
        raise AssertionError("load power was never commanded")

    def assert_cannot_run(self, machine, injected):
        """The state the pins show once the checks cannot run: load power released
        with the contact open, no load driven, PWR and MAN flashing with the sound the
        table declares, and nothing retried however long it is left."""
        record = machine.after(4.0)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], "checks-cannot-run")
        self.assertEqual(truth["injected"], sorted(injected))
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["current_a_rms"], 0.055)
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        last_edge = truth["proof_of_life_last_edge_s"]
        # Well past the 30 s a retry would come after.
        record = machine.after(40.0)
        self.assertEqual(record["condition"], "checks-cannot-run")
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        lit = {n for n, on in record["indicators"].items() if on}
        self.assertTrue(lit <= self.LIT)
        changes = [r for r in machine.lines() if r.get("reason") == "change"]
        self.assertTrue(any({n for n, on in r["indicators"].items() if on} == self.LIT
                            for r in changes))
        assert_finite_sound(self, changes, declared_showing()["checks-cannot-run"][2][0],
                            record["sim_s"])
        assert_flashing_to(self, changes, "checks-cannot-run", record["sim_s"])
        first, crossings, readings = machine.dump()
        self.assertEqual(crossings[-1][4:6], [0, 0])
        return first, crossings, readings

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_both_castings_not_established_holds_load_power_off_with_no_heater_run(self):
        machine = Machine(self)
        machine.session.send("inject coffee-casting-temperature-not-established")
        machine.session.send("inject steam-casting-temperature-not-established")
        self.started(machine)
        first, crossings, readings = self.assert_cannot_run(
            machine, ["coffee-casting-temperature-not-established",
                      "steam-casting-temperature-not-established"])
        # No heater was ever pulsed and load power was never commanded.
        self.assertIsNone(first)
        self.assertEqual(drive_pulses(crossings), [])

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_one_casting_not_established_is_not_pulsed_and_the_other_runs_to_ready(self):
        for name, pulsed in (("coffee-casting-temperature-not-established", 1),
                             ("steam-casting-temperature-not-established", 0)):
            with self.subTest(injected=name):
                with Machine(self) as machine:
                    machine.session.send("inject " + name)
                    self.started(machine)
                    record = machine.after(4.0)
                    self.assertEqual(record["condition"], "ready")
                    first, crossings, readings = machine.dump()
                    self.assertEqual({pulse[0] for pulse in drive_pulses(crossings)}, {pulsed})

    def reading_fault_before_load_power(self, name):
        machine = Machine(self)
        machine.session.send("inject " + name)
        machine.after(0.5)
        machine.tap()
        first, crossings, readings = self.assert_cannot_run(machine, [name])
        # Not one proof-of-life edge, and no heater ran at all.
        self.assertIsNone(first)
        self.assertEqual(drive_pulses(crossings), [])

    def reading_fault_after_load_power(self, name):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        record = self.once_load_power_is_commanded(machine)
        self.assertIsNotNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        machine.session.send("inject " + name)
        first, crossings, readings = self.assert_cannot_run(machine, [name])
        # Load power had been commanded, and only the weld check's pulses ran.
        self.assertIsNotNone(first)
        self.assertEqual(drive_pulses(crossings), [(0, 10, False, 0), (1, 10, False, 0)])

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_absent_before_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_before_load_power("mains-current-reading-absent")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_absent_after_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_after_load_power("mains-current-reading-absent")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_stuck_before_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_before_load_power("mains-current-reading-stuck")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_stuck_after_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_after_load_power("mains-current-reading-stuck")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_out_of_range_before_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_before_load_power("mains-current-reading-out-of-range")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_out_of_range_after_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_after_load_power("mains-current-reading-out-of-range")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_zero_crossing_lost_before_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_before_load_power("zero-crossing-reference-lost")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_zero_crossing_lost_after_load_power_is_commanded_holds_it_off_and_runs_no_heater_beyond_the_check(self):
        self.reading_fault_after_load_power("zero-crossing-reference-lost")

    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
    # SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C2: Each of these, injected by the runner's text command, ends with load power not kept, no heater run beyond the check's pulses and the checks-cannot-run entry on the pins as that condition's entry in the indication table declares: coffee and steam casting temperatures both not established, the injection making each casting temperature not established rather than merely high; mains current reading absent; mains current reading stuck; mains current reading out of range; zero-crossing reference lost, injected by a command that stops the zero-crossing edges while the supply's current and the panel keep running, which this leaf provides; each of the reading faults both before load power is commanded and after it, where load power is then released. The case of only an unchecked heater drawing is reached with the steam heater injected open and the coffee casting temperature withheld until after the weld check: the withholding injection is cleared at a point between the weld check and confirmation that the test states, and the test steps simulated time to that point. Out of scope: the casting temperatures' own estimation, which the estimator owns, and faults in other sensors.
    def test_only_an_unchecked_heater_drawing_ends_in_checks_cannot_run_and_is_not_retried(self):
        machine = Machine(self)
        machine.session.send("inject steam-heater-open")
        machine.session.send("inject coffee-casting-temperature-not-established")
        machine.after(0.5)
        machine.tap()
        # The stated point: load power has just been commanded, so the weld check, which
        # pulsed the steam heater alone, is over and confirmation has not begun.
        record = self.once_load_power_is_commanded(machine)
        self.assertIsNotNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        machine.session.send("clear coffee-casting-temperature-not-established")
        first, crossings, readings = self.assert_cannot_run(
            machine, ["steam-heater-open"])
        pulses = drive_pulses(crossings)
        # The steam heater with the contact open, the steam heater to confirm, which
        # drew nothing, and then the coffee heater, never pulsed open, which did.
        self.assertEqual(pulses, [(1, 10, False, 0), (1, 10, True, 1), (0, 10, True, 1)])


def retry_interval_s():
    """The firmware's wait before it tries unconfirmed load power again."""
    path = os.path.join(base.FIRMWARE_DIR, "src", "control", "switch_on.h")
    with open(path, encoding="utf-8") as handle:
        return int(re.search(r"#define SWITCH_ON_RETRY_INTERVAL_MS (\d+)u",
                             handle.read()).group(1)) / 1000.0


class InService(unittest.TestCase):
    """A machine switched on to ready, and what is asserted of one that then
    releases load power."""

    def did(self, machine, cue):
        """The simulated time, and the time since the last proof-of-life edge, at
        which the armed `cue` was done."""
        line = machine.acknowledged("did " + cue + " ")[-1].split()
        return int(line[-2]) / 1e6, int(line[-1]) / 1e6

    def in_service(self, *before, artefact=None):
        """Switched on to ready with load power kept, `before` injected first."""
        machine = Machine(self, artefact=artefact)
        for name in before:
            machine.session.send("inject " + name)
        machine.after(0.5)
        self.switch_on(machine)
        return machine

    #: Simulated time after a fault is first shown by which its settle and judged
    #: windows are over: the 200 ms settle, three 80 ms windows and a margin.
    JUDGED_S = 0.8

    def until_shown(self, machine, condition, within_s=2.5):
        """The first report showing `condition`, which must come within
        `within_s` of simulated time."""
        record = machine.report()
        end = record["sim_s"] + within_s
        deadline = time.monotonic() + 600
        while record["condition"] != condition:
            self.assertLess(record["sim_s"], end, "%s was never shown" % condition)
            self.assertLess(time.monotonic(), deadline, "simulated time stalled")
            time.sleep(0.1)
            record = machine.report()
        return record

    def found(self, machine, condition):
        """The report once `condition` is shown and any judgement of it is over."""
        self.until_shown(machine, condition)
        return machine.after(self.JUDGED_S)

    def switch_on(self, machine):
        """From standby, the power key pressed and ready reached and heard out."""
        machine.tap()
        self.until_shown(machine, "ready")
        self.assert_kept(machine.after(0.5))

    def back_to_ready(self, machine, *injected):
        """The next case on the same machine: `injected` cleared and the controller
        reset, the fault that comes back at start acknowledged, then switched on
        again."""
        for name in injected:
            machine.session.send("clear " + name)
        machine.cue_in("reset")
        record = machine.after(0.4)
        if record["condition"] is not None:
            self.assertIn(record["condition"], ("load-draws-while-off", "contact-welded"))
            hold_service_key(machine)
            record = machine.after(0.4)
        self.assertIsNone(record["condition"])
        self.assertEqual(set(injected) & set(record["simulator_truth"]["injected"]), set())
        self.switch_on(machine)

    def assert_kept(self, record):
        self.assertEqual(record["condition"], "ready")
        self.assertTrue(record["simulator_truth"]["load_power_contact_closed"])

    def assert_supply_withdrawn(self, machine, record, condition):
        """The condition shown on the decoded pins, no proof-of-life edge from
        here on, the contact open and every load commanded off."""
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], condition)
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        last_edge = truth["proof_of_life_last_edge_s"]
        later = machine.after(0.5)
        self.assertEqual(later["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertFalse(later["simulator_truth"]["load_power_contact_closed"])


class AShortedHeaterIsSeenByTheFirmwareAlone(InService):

    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C1: No element of the hardware protective chain in the models acts before the firmware
    def test_the_contact_opens_only_after_the_edges_cease_by_the_proof_of_life_release(self):
        machine = self.in_service()
        before = machine.report()
        self.assert_kept(before)
        machine.session.send("inject coffee-heater-switch-shorted")
        truth = machine.after(2.5)["simulator_truth"]
        last_edge = truth["proof_of_life_last_edge_s"]
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertGreater(last_edge, before["sim_s"])
        self.assertGreater(truth["contact_opened_s"], last_edge)
        self.assertEqual(truth["contact_opened_by"], mains_plant.OPENED_BY_PROOF_OF_LIFE)
        later = machine.after(0.5)["simulator_truth"]
        self.assertEqual(later["proof_of_life_last_edge_s"], last_edge)


class ADrawWhileCommandedOffIsFoundInService(InService):

    def inject_and_find(self, machine, name):
        injected_at = machine.report()["sim_s"]
        machine.session.send("inject " + name)
        record = self.found(machine, "load-draws-while-off")
        self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
        self.assertGreater(record["simulator_truth"]["proof_of_life_last_edge_s"], injected_at)
        self.assertLess(record["simulator_truth"]["proof_of_life_last_edge_s"], injected_at + 0.6)
        return injected_at

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C3: Every load fed through load power that draws while commanded off is found in service and raises the existing condition
    def test_each_failure_injected_in_service_is_found_and_shown_as_a_load_drawing(self):
        machine = self.in_service()
        for name in ("coffee-heater-switch-shorted", "steam-heater-switch-shorted",
                     "pump-switch-shorted", "valve-contact-stuck", "heater-chain-partly-failed",
                     "load-draw-above-trip"):
            with self.subTest(injected=name):
                injected_at = self.inject_and_find(machine, name)
                until = machine.after(max(0.0, injected_at + 4.0
                                          - machine.report()["sim_s"]))["sim_s"]
                changes = [r for r in machine.lines()
                           if r.get("reason") == "change" and r["sim_s"] > injected_at]
                self.assertTrue(any({n for n, on in r["indicators"].items() if on}
                                    == {"PWR", "PRG"} for r in changes))
                self.assertTrue({n for r in changes for n, on in r["indicators"].items() if on}
                                <= {"PWR", "PRG"})
                assert_finite_sound(self, changes, declared_showing()["load-draws-while-off"][2][0],
                                    until)
                assert_flashing_to(self, changes, "load-draws-while-off", until)
                self.back_to_ready(machine, name)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C3: Every load fed through load power that draws while commanded off is found in service and raises the existing condition
    def test_only_the_service_key_held_two_seconds_gives_service_back(self):
        machine = self.in_service()
        self.inject_and_find(machine, "pump-switch-shorted")
        machine.session.send("clear pump-switch-shorted")
        # The failure gone and the power key pressed: still held off.
        machine.tap()
        record = machine.after(5.0)
        self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
        machine.session.send("press PRG")
        machine.after(2.5)
        machine.session.send("release PRG")
        record = machine.after(0.5)
        self.assertIsNone(record["condition"])
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        machine.tap()
        self.assert_kept(machine.after(2.5))

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_steady_40_ma_is_not_a_draw_and_60_ma_is(self):
        machine = self.in_service()
        machine.session.send("inject load-draw-below-trip")
        record = machine.after(6.0)
        self.assert_kept(record)
        self.assertEqual(record["simulator_truth"]["current_a_rms"], 0.095)
        machine.session.send("clear load-draw-below-trip")
        self.inject_and_find(machine, "load-draw-above-trip")

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
    def test_uncalibrated_with_a_330_ma_offset_each_failed_path_is_still_found(self):
        # The simulated machine's calibration store starts erased, so the
        # channel is uncalibrated.
        machine = self.in_service("mains-current-offset")
        for name in ("heater-chain-partly-failed", "load-leak", "valve-drawing-weakly",
                     "load-draw-above-trip"):
            with self.subTest(injected=name):
                # The offset alone is not a draw.
                self.assert_kept(machine.after(3.0))
                self.inject_and_find(machine, name)
                self.back_to_ready(machine, name)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
    def test_uncalibrated_with_an_offset_a_stuck_valve_is_still_found_at_switch_on(self):
        for name in ("valve-contact-stuck", "load-draw-above-trip"):
            with self.subTest(injected=name):
                with Machine(self) as machine:
                    machine.session.send("inject mains-current-offset")
                    machine.session.send("inject " + name)
                    machine.after(0.5)
                    machine.tap()
                    self.assert_supply_withdrawn(machine, machine.after(4.0), "load-draws-while-off")

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C4: A mains current reading that is not valid while load power is kept releases it and raises the checks-cannot-run condition
    def test_a_reading_not_valid_in_service_releases_load_power_and_cannot_run(self):
        entry = declared_showing()["checks-cannot-run"]
        machine = self.in_service()
        for name in ("mains-current-reading-absent", "mains-current-reading-out-of-range",
                     "mains-current-reading-stuck"):
            with self.subTest(injected=name):
                injected_at = machine.report()["sim_s"]
                machine.session.send("inject " + name)
                record = machine.after(2.5)
                self.assert_supply_withdrawn(machine, record, "checks-cannot-run")
                self.assertLess(record["simulator_truth"]["proof_of_life_last_edge_s"],
                                injected_at + 0.6)
                changes = [r for r in machine.lines()
                           if r.get("reason") == "change" and r["sim_s"] > injected_at + 0.2]
                lit = {n for r in changes for n, on in r["indicators"].items() if on}
                self.assertEqual(lit, set(entry[0]))
                self.assertEqual(set(entry[0]), {"PWR", "MAN"})
                self.back_to_ready(machine, name)

    def variant(self, trip):
        """A copy of the firmware tree with the declared trip, and no other
        file, changed: its directory."""
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        copy = os.path.join(directory, "firmware")
        shutil.copytree(base.FIRMWARE_DIR, copy,
                        ignore=shutil.ignore_patterns(".pio", "__pycache__"))
        path = os.path.join(copy, "params", "load_draw.declaration")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual(text.count("load-draw-trip = 50 milli-a"), 1)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace("load-draw-trip = 50 milli-a",
                                      "load-draw-trip = %d milli-a" % trip))
        return copy

    @staticmethod
    def build(copy):
        return subprocess.run([base.DEFAULT_PIO, "run", "-e", base.TARGET_ENVIRONMENT],
                              cwd=copy, capture_output=True, text=True, timeout=600)

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_lower_declared_trip_moves_the_detection_point_in_service_and_at_switch_on(self):
        copy = self.variant(30)
        built = self.build(copy)
        self.assertEqual(built.returncode, 0, built.stdout[-4000:] + built.stderr[-4000:])
        path = os.path.join(copy, os.path.relpath(base.TARGET_ARTEFACT, base.FIRMWARE_DIR))
        variant = {"path": path, "sha256": base.digest_of(path), "rebuilt": True}
        self.assertNotEqual(variant["sha256"], base.digest_of(base.TARGET_ARTEFACT))

        # 40 mA, which the shipped trip lets by (see the test above and the
        # switch-on outcomes): found in service, and found by the switch-on
        # check against the contact-open reading.
        with self.in_service(artefact=variant) as machine:
            self.inject_and_find(machine, "load-draw-below-trip")
        machine = Machine(self, artefact=variant)
        machine.session.send("inject load-draw-below-trip")
        machine.after(0.5)
        machine.tap()
        self.assert_supply_withdrawn(machine, machine.after(4.0), "load-draws-while-off")

    # SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
    def test_a_build_with_a_declared_trip_above_50_ma_fails(self):
        built = self.build(self.variant(51))
        self.assertNotEqual(built.returncode, 0)
        self.assertIn("a trip of 51 milli-a is above the 50 milli-a",
                      built.stdout + built.stderr)


class EverySwitchOnEndsReadyOrHeldOff(unittest.TestCase):

    # What each switch-on ends in, with no injection and with each named one.
    # A contact that will not make is the one left out: it takes ten minutes to
    # end, and the retry class's own test runs it to load power not confirmed.
    OUTCOMES = {
        None: "ready",
        "coffee-heater-open": "ready",
        "steam-heater-open": "ready",
        "load-power-slow-to-close": "ready",
        "coffee-casting-temperature-not-established": "ready",
        "steam-casting-temperature-not-established": "ready",
        "load-power-contact-welded": "contact-welded",
        "coffee-heater-switch-shorted": "load-draws-while-off",
        "steam-heater-switch-shorted": "load-draws-while-off",
        "pump-switch-shorted": "load-draws-while-off",
        "valve-contact-stuck": "load-draws-while-off",
        "heater-chain-partly-failed": "load-draws-while-off",
        "load-leak": "load-draws-while-off",
        "valve-drawing-weakly": "load-draws-while-off",
        "load-draw-above-trip": "load-draws-while-off",
        "load-draw-below-trip": "ready",
        "load-bypass-draw": "ready",
        "load-bypass-draw-below-trip": "ready",
        "mains-current-offset": "ready",
        "mains-current-reading-absent": "checks-cannot-run",
        "mains-current-reading-stuck": "checks-cannot-run",
        "mains-current-reading-out-of-range": "checks-cannot-run",
        "zero-crossing-reference-lost": "checks-cannot-run",
        "zero-crossing-reference-held-high": "checks-cannot-run",
        "zero-crossing-reference-held-low": "checks-cannot-run",
    }

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C1: Every switch-on run ends with the panel showing ready or held off, told apart on the power indicator
    def test_every_switch_on_ends_ready_or_held_off_and_the_power_indicator_tells_them_apart(self):
        self.assertEqual(set(self.OUTCOMES) - {None} | {"load-power-will-not-make"},
                         set(mains_plant.INJECTIONS))
        entries, rhythms = runner.read_indication_table()
        assert_held_off_told_apart(self, entries, rhythms)
        for injected, expected in self.OUTCOMES.items():
            with self.subTest(injected=injected):
                with Machine(self) as machine:
                    if injected is not None:
                        machine.session.send("inject " + injected)
                    machine.after(0.5)
                    machine.tap()
                    record = machine.after(5.0)
                    since = record["sim_s"]
                    last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
                    record = machine.after(2.0)
                    truth = record["simulator_truth"]
                    self.assertEqual(record["condition"], expected)

                    # Load power is kept only in ready. A welded contact stays
                    # closed whatever is commanded, and is never commanded.
                    if expected == "ready":
                        self.assertTrue(truth["load_power_contact_closed"])
                        self.assertGreater(truth["proof_of_life_last_edge_s"], last_edge)
                    else:
                        self.assertEqual(truth["proof_of_life_last_edge_s"], last_edge)
                        self.assertEqual(truth["load_power_contact_closed"],
                                         expected == "contact-welded")

                    keys, rhythm = entries[expected]
                    on_s, off_s = rhythms[rhythm]
                    changes = [r for r in machine.lines()
                               if r.get("reason") == "change" and r["sim_s"] > since]
                    power = [r["indicators"]["PWR"] for r in changes]
                    if off_s == 0:
                        self.assertTrue(record["indicators"]["PWR"])
                        self.assertNotIn(False, power)
                    else:
                        self.assertIn(True, power)
                        self.assertIn(False, power)
                        rises = [r["sim_s"] for i, r in enumerate(changes)
                                 if r["indicators"]["PWR"] and i and not power[i - 1]]
                        self.assertAlmostEqual(rises[-1] - rises[-2], on_s + off_s, delta=0.03)
                        assert_goes_on(self, stretches(up_to(changes, record["sim_s"]),
                                                       lambda r: r["indicators"]["PWR"]),
                                       on_s, off_s, record["sim_s"])
                        self.assertEqual({n for r in changes
                                          for n, on in r["indicators"].items() if on}, set(keys))


class TheKeysLeaveEachOutcome(unittest.TestCase):

    def assert_standby(self, machine):
        """Standby as the panel and the supply show it, with load power removed
        and staying removed: the last proof-of-life edge."""
        record = machine.after(0.5)
        truth = record["simulator_truth"]
        self.assertEqual([n for n, on in record["indicators"].items() if on], [])
        self.assertFalse(record["buzzer"])
        self.assertIsNone(record["condition"])
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(truth["coffee_heater_current_a_rms"], 0.0)
        self.assertEqual(truth["steam_heater_current_a_rms"], 0.0)
        last_edge = truth["proof_of_life_last_edge_s"]
        # A contact that never closed never opened.
        if truth["contact_opened_s"] is not None:
            self.assertLessEqual(truth["contact_opened_s"] - last_edge, 0.1)
        later = machine.after(1.0)
        self.assertEqual(later["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertEqual([r for r in machine.lines() if r.get("reason") == "change"
                          and r["sim_s"] > record["sim_s"]], [])
        return last_edge

    def assert_ready(self, machine):
        record = machine.after(2.5)
        self.assertEqual(record["condition"], "ready")
        self.assertTrue(record["simulator_truth"]["load_power_contact_closed"])

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    def test_the_power_key_returns_ready_to_standby_and_the_next_press_checks_for_a_weld_first(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        self.assert_ready(machine)
        machine.tap()
        last_edge = self.assert_standby(machine)
        machine.session.send("inject load-power-contact-welded")
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    def test_the_power_key_during_the_checks_returns_to_standby_and_the_next_press_runs_to_ready(self):
        machine = Machine(self)
        machine.after(0.5)
        machine.tap()
        # Part-way through the checks, with the release long enough to be one.
        machine.after(0.1)
        machine.tap()
        self.assert_standby(machine)
        self.assertEqual([r for r in machine.lines()
                          if r.get("reason") == "change" and r["buzzer"]], [],
                         "ready was reached before the second press")
        machine.dump()
        machine.tap()
        self.assert_ready(machine)
        _, crossings, _ = machine.dump()
        self.assertEqual([pulse[:3] for pulse in drive_pulses(crossings)],
                         [(0, 10, False), (1, 10, False), (0, 10, True)])

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    def test_the_power_key_while_retrying_returns_to_standby_and_cancels_the_retries(self):
        machine = Machine(self)
        machine.session.send("inject load-power-will-not-make")
        machine.after(0.5)
        machine.tap()
        record = machine.after(6.0)
        self.assertEqual(record["condition"], "checking-or-retrying")
        machine.tap()
        last_edge = self.assert_standby(machine)
        # Well past the 30 s the next attempt was due after.
        record = machine.after(40.0)
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertIsNone(record["condition"])
        machine.session.send("clear load-power-will-not-make")
        machine.tap()
        self.assert_ready(machine)

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    def test_the_power_key_returns_checks_that_cannot_run_to_standby(self):
        machine = Machine(self)
        machine.session.send("inject zero-crossing-reference-lost")
        machine.after(0.5)
        machine.tap()
        self.assertEqual(machine.after(4.0)["condition"], "checks-cannot-run")
        machine.tap()
        self.assert_standby(machine)
        machine.session.send("clear zero-crossing-reference-lost")
        machine.tap()
        self.assert_ready(machine)

    def hold_service_key(self, machine, seconds):
        """PRG held for `seconds` of simulated time and released, and the most
        simulated time the hold can have taken."""
        before = machine.report()["sim_s"]
        machine.session.send("press PRG")
        machine.after(seconds)
        machine.session.send("release PRG")
        return machine.report()["sim_s"] - before

    def assert_load_draws(self, machine, wait=0.5):
        record = machine.after(wait)
        self.assertEqual(record["condition"], "load-draws-while-off")
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
    def test_only_the_service_key_held_two_seconds_leaves_a_load_drawing(self):
        machine = Machine(self)
        machine.session.send("inject pump-switch-shorted")
        machine.after(0.5)
        machine.tap()
        self.assert_load_draws(machine, 4.0)
        machine.tap()
        self.assert_load_draws(machine, 1.0)
        self.assertLess(self.hold_service_key(machine, 1.0), 2.0)
        self.assert_load_draws(machine, 1.5)

        # Acknowledged while still held.
        machine.session.send("press PRG")
        machine.after(2.5)
        self.assert_standby(machine)
        machine.session.send("release PRG")
        self.assert_standby(machine)

        # The next press runs the whole sequence, which finds the draw again.
        machine.dump()
        machine.tap()
        self.assert_load_draws(machine, 4.0)
        _, crossings, _ = machine.dump()
        self.assertEqual([pulse[:3] for pulse in drive_pulses(crossings)],
                         [(0, 10, False), (1, 10, False)])

        machine.session.send("press PRG")
        machine.after(2.5)
        machine.session.send("release PRG")
        self.assert_standby(machine)
        machine.session.send("clear pump-switch-shorted")
        machine.tap()
        self.assert_ready(machine)

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
    def test_a_service_key_already_held_when_the_load_drawing_appears_must_be_released(self):
        machine = Machine(self)
        machine.session.send("inject pump-switch-shorted")
        machine.after(0.5)
        machine.session.send("press PRG")
        machine.after(0.5)
        machine.tap()
        self.assert_load_draws(machine, 6.0)
        machine.session.send("release PRG")
        self.assert_load_draws(machine)
        machine.session.send("press PRG")
        machine.after(2.5)
        self.assert_standby(machine)

    # SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
    def test_the_service_key_held_does_not_acknowledge_a_welded_contact(self):
        machine = Machine(self)
        machine.session.send("inject load-power-contact-welded")
        machine.after(0.5)
        machine.tap()
        self.assertEqual(machine.after(3.0)["condition"], "contact-welded")
        self.hold_service_key(machine, 4.0)
        record = machine.after(1.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])


def declared_showing(path=runner.INDICATION_TABLE):
    """{condition: (lit keys, (on_s, off_s), sound)} of an indication table, the
    sound as (beeps, on_s, off_s, repeating), or None for no sound."""
    entries, rhythms = runner.read_indication_table(path)
    with open(path, encoding="utf-8") as handle:
        fields = dict((name.strip(), value.strip()) for name, _, value in
                      (line.partition("=") for line in handle
                       if "=" in line and not line.lstrip().startswith("#")))

    def figure(name):
        return int(fields[name].split()[0])

    shown = {}
    for condition, (keys, rhythm) in entries.items():
        name = fields["entry.%s.sound" % condition]
        sound = None if name == "none" else (
            figure("sound.%s.beeps" % name), figure("sound.%s.on" % name) / 1000.0,
            figure("sound.%s.off" % name) / 1000.0,
            fields["sound.%s.repeat" % name] == "repeating")
        shown[condition] = (keys, rhythms[rhythm], sound)
    return shown


#: The panel shows a signal for up to its decode window after the pin stops, and
#: the renderer acts once a pass: a lit or sounding stretch is read that much
#: long, a dark or silent one that much short.
WINDOW_S = 0.01
SHOWN_TOLERANCE_S = 0.025
#: How far apart the lines a single pass writes can be seen to change.
SKEW_S = 0.002


def stretches(changes, on):
    """(start, end) of every stretch of the state lines that `on` holds for, the
    last with end None if it still held at the last line."""
    found, started = [], None
    for record in changes:
        if on(record):
            if started is None:
                started = record["sim_s"]
        elif started is not None:
            found.append((started, record["sim_s"]))
            started = None
    if started is not None:
        found.append((started, None))
    return found


def buzzer_on(record):
    return record["buzzer"]


def any_lit(record):
    return any(record["indicators"].values())


def up_to(changes, until):
    return [r for r in changes if r["sim_s"] <= until]


def assert_finite_sound(test, changes, count, until):
    """`count` beeps up to `until`, and the buzzer off at the end of them."""
    found = stretches(up_to(changes, until), buzzer_on)
    test.assertEqual(len(found), count, found)
    if found:
        test.assertIsNotNone(found[-1][1], "the buzzer was left on")
    return found


def assert_goes_on(test, found, on_s, off_s, until):
    """A flash or a repeating sound, as the stretches it was on, was still
    keeping its timings at `until`: neither left on nor stopped."""
    test.assertTrue(found, "never on")
    start, end = found[-1]
    if end is None:
        test.assertLessEqual(until - start, on_s + WINDOW_S + SHOWN_TOLERANCE_S, "left on")
    else:
        test.assertLessEqual(until - end, off_s - WINDOW_S + SHOWN_TOLERANCE_S, "stopped")


def assert_flashing_to(test, changes, condition, until):
    """The keys of `condition`'s entry were still flashing on its timings."""
    on_s, off_s = declared_showing()[condition][1]
    assert_goes_on(test, stretches(up_to(changes, until), any_lit), on_s, off_s, until)


def assert_sounding_to(test, changes, condition, until):
    """The repeating sound of `condition`'s entry was still going."""
    _, on_s, off_s, repeating = declared_showing()[condition][2]
    test.assertTrue(repeating)
    assert_goes_on(test, stretches(up_to(changes, until), buzzer_on), on_s, off_s, until)


def power_pattern(entries, rhythms, condition):
    """What the power indicator does under `condition`'s entry: dark, steady or
    its flash timing."""
    keys, rhythm = entries[condition]
    if "PWR" not in keys:
        return "dark"
    on_s, off_s = rhythms[rhythm]
    return "steady" if off_s == 0 else (on_s, off_s)


def assert_held_off_told_apart(test, entries, rhythms):
    ready = power_pattern(entries, rhythms, "ready")
    for condition in entries:
        if condition != "ready":
            test.assertNotEqual(power_pattern(entries, rhythms, condition), ready, condition)


class ShownOnThePins(unittest.TestCase):
    """What an outcome's entry declares, held against the changes the pins made."""

    def changes(self, machine):
        return [r for r in machine.lines() if r.get("reason") == "change"]

    @staticmethod
    def settled(changes):
        """The changes, with those a few milliseconds apart taken as the one
        they make: a pass writes its keys' lines one after another."""
        return [r for r, after in zip(changes, changes[1:] + [None])
                if after is None or after["sim_s"] - r["sim_s"] > SKEW_S]

    def assert_lights(self, changes, entry, since, until):
        """From `since` to `until`, exactly the entry's keys are lit, together, on
        its on and off timings."""
        keys, (on_s, off_s), _ = entry
        changes = self.settled(changes)
        window = [r for r in changes if since <= r["sim_s"] <= until]
        before = [r for r in changes if r["sim_s"] < since]
        lit = set(n for n, on in before[-1]["indicators"].items() if on) if before else set()
        for record in window:
            now = set(n for n, on in record["indicators"].items() if on)
            self.assertIn(now, (set(), set(keys)), record["sim_s"])
        if off_s == 0:
            self.assertEqual(lit, set(keys))
            self.assertEqual([set(n for n, on in r["indicators"].items() if on)
                              for r in window if set(n for n, on in r["indicators"].items() if on)
                              != set(keys)], [])
            return
        edges = []
        previous = lit
        for record in window:
            now = set(n for n, on in record["indicators"].items() if on)
            if now != previous:
                edges.append((record["sim_s"], bool(now)))
                previous = now
        self.assertGreaterEqual(len(edges), 6, "too few flashes to judge")
        for (start, rose), (end, _) in zip(edges, edges[1:]):
            expected = on_s + WINDOW_S if rose else off_s - WINDOW_S
            self.assertAlmostEqual(end - start, expected, delta=SHOWN_TOLERANCE_S, msg=start)
        assert_goes_on(self, stretches(up_to(changes, until), any_lit), on_s, off_s, until)

    def assert_sound(self, changes, entry, until):
        """Every beep of the whole run to `until` is the entry's, as many as it
        declares; a finite sound ends silent and a repeating one is still going."""
        sound = entry[2]
        if sound is None:
            assert_finite_sound(self, changes, 0, until)
            return
        count, on_s, off_s, repeating = sound
        if repeating:
            found = stretches(up_to(changes, until), buzzer_on)
            self.assertGreaterEqual(len(found), 8)
            assert_goes_on(self, found, on_s, off_s, until)
        else:
            found = assert_finite_sound(self, changes, count, until)
        for start, end in found:
            if end is not None:
                self.assertAlmostEqual(end - start, on_s + WINDOW_S, delta=SHOWN_TOLERANCE_S,
                                       msg=start)
        for (_, end), (start, _) in zip(found, found[1:]):
            self.assertAlmostEqual(start - end, off_s - WINDOW_S, delta=SHOWN_TOLERANCE_S, msg=end)


def port_base(port):
    return 0x58020000 + 0x400 * (ord(port) - ord("A"))


class Unsensed(object):
    """Drives every channel with no sensor behind it to changing figures, each
    mains-presence input through both levels, and reads back from the emulator's
    side what the firmware did with any of their pins and inputs."""

    def __init__(self, test, machine):
        self.test = test
        self.machine = machine
        self.records = channels.Records()
        self.turn = 0
        self.levels_sent = {}
        self.seen_levels = {}

    def drive(self):
        self.turn += 1
        values = {}
        for index, channel in enumerate(channels.LOAD_CELL_LINES):
            values[channel] = (self.turn + index) % 2
        values["mains_pres_c"] = self.turn % 2
        values["mains_pres_s"] = (self.turn + 1) % 2
        for index, channel in enumerate(channels.PROBE_SELECTS):
            values[channel] = (self.turn * 37 + index * 101) % 256
        for index, channel in enumerate(channels.SPARE_ANALOGUE):
            values[channel] = (self.turn * 12347 + index * 999983) % 65536
        for channel, value in values.items():
            self.machine.session.send("drive %s %d" % (channel, value))
            self.levels_sent.setdefault(channel, set()).add(value)
        self.last = values

    def run_until(self, sim_s, step):
        record = self.machine.report()
        while record["sim_s"] < sim_s:
            self.drive()
            record = self.machine.after(step)
            self.assert_pins_at_rest()
        return record

    def assert_pins_at_rest(self):
        """The dial pins and every unsensed line, as the firmware has them now."""
        dials = [self.records.pin(c) for c in
                 ("gauge_step1", "gauge_step2", "gauge_dir1", "gauge_dir2", "gauge_rst")]
        selects = channels.PROBE_SELECTS
        names = (channels.LOAD_CELL_LINES + channels.MAINS_PRESENCE_LINES
                 + channels.SPARE_ANALOGUE + selects)
        pins = [self.records.pin(c) for c in names]
        addresses = [port_base(port) + offset for port, _ in pins for offset in (0, 0x14)]
        addresses += [port_base(port) for port, _ in dials]
        values = self.machine.peek(addresses)
        for index, (channel, (port, pin)) in enumerate(zip(names, pins)):
            mode = values[2 * index] >> (2 * pin) & 3
            output = values[2 * index + 1] >> pin & 1
            if channel in selects:
                # Held deselected: a plain output, high.
                self.test.assertEqual((mode, output), (1, 1), channel)
            else:
                # Left analogue, as the part's reset leaves it.
                self.test.assertEqual((mode, output), (3, 0), channel)
        for value, (port, pin) in zip(values[2 * len(pins):], dials):
            self.test.assertEqual(value >> (2 * pin) & 3, 3, "P%s%d is driven" % (port, pin))

    def assert_untouched(self):
        """Both levels reached each mains-presence line, and the firmware has
        configured and used none of the pins or inputs."""
        for channel in channels.MAINS_PRESENCE_LINES + channels.LOAD_CELL_LINES:
            self.test.assertEqual(self.levels_sent[channel], {0, 1}, channel)
        held = self.machine.levels()
        for channel in channels.MAINS_PRESENCE_LINES:
            port, pin = self.records.pin(channel)
            self.test.assertEqual(held["%s%d" % (port, pin)], self.last[channel], channel)
        svd = provision.ensure(quiet=True)["svd"]
        adc = register_map.peripheral_map(svd, "ADC1")[0]
        spi = register_map.peripheral_map(svd, "SPI3")[0]
        converter = register_map.model_constants("adc1")
        serial = register_map.model_constants("spi3")
        port_model = register_map.model_constants("gpiod")
        self.assert_pins_at_rest()
        selects = channels.PROBE_SELECTS
        addresses = [adc + converter["SPARE_READS"], spi + serial["PROBE_BYTES"]]
        addresses += [spi + serial["PROBE_VALUE_BASE"] + 4 * i for i in range(len(selects))]
        cells = [c for c in channels.LOAD_CELL_LINES if self.records.pin(c)[0] == "D"]
        addresses += [port_base("D") + port_model["EXTERNAL_BASE"] + 4 * self.records.pin(c)[1]
                      for c in cells]
        rest = self.machine.peek(addresses)
        self.test.assertEqual(rest[:2], [0, 0], "a spare input or probe converter was read")
        self.test.assertEqual(rest[2:2 + len(selects)], [self.last[c] for c in selects])
        self.test.assertEqual(rest[2 + len(selects):], [self.last[c] for c in cells])
        self.assert_spares_hold(adc, converter)

    def assert_spares_hold(self, adc, converter):
        """The model holds, for each spare converter input, the figure last
        sent. It answers for one channel at a time, the one last selected, so
        each is sent again and read back."""
        numbers = {e["channel"]: e["converter_channel"] for e in channels.wiring()
                   if e["channel"] in channels.SPARE_ANALOGUE}
        for channel in channels.SPARE_ANALOGUE:
            self.machine.session.send("drive %s %d" % (channel, self.last[channel]))
            self.machine.report()
            held = self.machine.peek([adc + converter["SPARE_SELECT"],
                                      adc + converter["SPARE_VALUE"]])
            self.test.assertEqual(held, [numbers[channel], self.last[channel]], channel)


class EveryOutcomeShownFromTheTableWithTheUnsensedChannelsDriven(ShownOnThePins):
    """Each of the six switch-on outcomes, once, with every channel that has no
    sensor behind it driven to changing figures throughout and each
    mains-presence input toggled: what the pins show is the outcome's entry, the
    outcome is the one that injection gives, and every reading the confirmation
    takes is the aggregate mains current."""

    #: What the aggregate neutral current is with every load off, with the coffee
    #: element conducting, and with a shorted pump switch, in milliamps.
    IDLE, COFFEE, PUMP = 55, 55 + 4364, 55 + 460

    def run_outcome(self, expected, injected, until, window, step=0.1, late_step=None):
        """Switch on with `injected` and drive to `until` seconds, then hold the
        pins to `expected`'s entry over the last `window` seconds."""
        machine = Machine(self)
        machine.after(0.5)
        if injected is not None:
            machine.session.send("inject " + injected)
            machine.after(0.1)
        unsensed = Unsensed(self, machine)
        unsensed.drive()
        machine.tap()
        record = unsensed.run_until(min(until, 6.0), step)
        if late_step:
            record = unsensed.run_until(until, late_step)
        record = unsensed.run_until(record["sim_s"] + window, step)
        end = record["sim_s"]
        self.assertEqual(record["condition"], expected)

        entry = declared_showing()[expected]
        records = [r for r in machine.lines() if r.get("type") == "state"]
        self.assertTrue(set(r["condition"] for r in records)
                        <= {None, "checking-or-retrying", expected},
                        sorted(set(str(r["condition"]) for r in records)))
        changes = self.changes(machine)
        lit = set(n for r in changes for n, on in r["indicators"].items() if on)
        self.assertTrue(lit <= set(entry[0]) | {"PWR"}, sorted(lit))
        self.assert_lights(changes, entry, end - window, end - WINDOW_S)
        self.assert_sound(changes, entry, end)
        unsensed.assert_untouched()
        machine.dump()
        return machine.values

    def assert_readings(self, values, expected):
        """The confirmation took these readings of the aggregate current, in
        milliamps, and every one was good."""
        self.assertEqual([ok for ok, _ in values], [1] * len(expected), values)
        for (_, value), figure in zip(values, expected):
            self.assertAlmostEqual(value, figure, delta=max(5, figure // 50), msg=values)

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_ready_is_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("ready", None, 4.0, 4.0)
        # The eight to ready, then the idle current window after window.
        self.assertGreater(len(values), 8)
        self.assert_readings(values, [self.IDLE] * 6 + [self.COFFEE, self.IDLE]
                             + [self.IDLE] * (len(values) - 8))

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_checking_or_retrying_is_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("checking-or-retrying", "load-power-will-not-make", 6.0, 6.0)
        self.assert_readings(values, [self.IDLE] * 8)

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_checks_that_cannot_run_are_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("checks-cannot-run", "mains-current-reading-out-of-range",
                                  5.0, 4.0)
        # The clipped window is refused before any value is worked from it.
        self.assertEqual(values, [])

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_load_drawing_is_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("load-draws-while-off", "pump-switch-shorted", 5.0, 4.0)
        self.assert_readings(values, [self.IDLE] * 5 + [self.PUMP])

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_a_welded_contact_is_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("contact-welded", "load-power-contact-welded", 5.0, 4.0)
        self.assert_readings(values, [self.IDLE, self.COFFEE])

    # About eleven minutes of simulated time, at real-time pace.
    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C2: A reserved mains-presence input is never read as a confirmation of power
    # SOL-SIMULATED-MACHINE-MODELS-ONLY-THE-SENSING-THE-BOARDS-PROVIDE.C3: Every sensing channel fitted on the boards but not committed is present in the models and reports absent
    def test_load_power_not_confirmed_is_shown_as_declared_with_the_unsensed_channels_driven(self):
        values = self.run_outcome("load-power-not-confirmed", "load-power-will-not-make",
                                  620.0, 4.0, late_step=5.0)
        self.assertGreater(len(values), 8 * 10)
        self.assertEqual(len(values) % 8, 0)
        self.assert_readings(values, [self.IDLE] * len(values))


class ADrawFoundInServiceIsReleasedAndJudged(InService, ShownOnThePins):

    SHORTED = "coffee-heater-switch-shorted"
    #: The mains current the switch-on reads with load power open, and the trip.
    BASELINE_MA = 55
    TRIP_MA = 50

    def judged_values(self, machine, last_edge_s):
        """The readings taken once load power had long been released, as the
        machine's mA, those that gave none left out."""
        _, _, readings = machine.dump()
        self.assertEqual(len(machine.values), len(readings))
        return [value for (at_us, _), (valid, value) in zip(readings, machine.values)
                if at_us / 1e6 > last_edge_s + 0.15 and valid]

    def assert_latched_and_acknowledged(self, machine, last_edge):
        """The load drawing held at the panel, left by the service key."""
        machine.session.send("press PRG")
        # Held past the 2 s that acknowledges.
        machine.after(2.2)
        machine.session.send("release PRG")
        record = machine.after(0.5)
        self.assertIsNone(record["condition"])
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C1: A detected draw stops the proof of life so the contact opens, and it stays open until acknowledged
    def test_a_shorted_coffee_heater_opens_the_contact_in_time_and_it_stays_open_past_the_first_retry(self):
        machine = self.in_service()
        machine.cue_in("when 0 inject " + self.SHORTED)
        onset, _ = self.did(machine, "when 0 inject " + self.SHORTED)
        truth = self.found(machine, "load-draws-while-off")["simulator_truth"]
        last_edge = truth["proof_of_life_last_edge_s"]
        opened = truth["contact_opened_s"]
        self.assertGreater(last_edge, onset)
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertLessEqual(opened - last_edge, 0.1)
        # Four windows of 80 ms, one control step and the release.
        self.assertLessEqual(opened - onset, 4 * 0.08 + 0.01 + 0.1)

        machine.session.send("clear " + self.SHORTED)
        machine.tap()
        # Past the first retry that unconfirmed load power would make. The ten
        # minutes and every later retry are held on the host's simulated clock,
        # in test/test_switch_on.
        record = machine.after(last_edge + retry_interval_s() + 3.0
                               - machine.report()["sim_s"])
        self.assertEqual(record["condition"], "load-draws-while-off")
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
        self.assertEqual(record["simulator_truth"]["injected"], [])
        self.assert_latched_and_acknowledged(machine, last_edge)
        self.switch_on(machine)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C2: Power is removed from every load that depends on load power, not only the one drawing
    def test_each_draw_in_service_leaves_every_load_off_with_no_load_energised(self):
        machine = self.in_service()
        for name in ("coffee-heater-switch-shorted", "steam-heater-switch-shorted",
                     "pump-switch-shorted", "valve-contact-stuck"):
            with self.subTest(injected=name):
                machine.dump()
                machine.session.send("inject " + name)
                record = self.found(machine, "load-draws-while-off")
                self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
                truth = record["simulator_truth"]
                # The idle controller alone is drawing.
                self.assertEqual(truth["current_a_rms"], 0.055)
                _, crossings, _ = machine.dump()
                released = [c for c in crossings
                            if c[0] / 1e6 > truth["proof_of_life_last_edge_s"]]
                self.assertTrue(released)
                self.assertEqual([c for c in released if c[1] or c[2]], [])
                self.back_to_ready(machine, name)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
    def test_a_shorted_heater_alone_ends_latched_and_with_the_contact_welded_ends_welded(self):
        machine = self.in_service()
        for name in ("coffee-heater-switch-shorted", "steam-heater-switch-shorted"):
            for welded in (False, True):
                with self.subTest(injected=name, welded=welded):
                    if welded:
                        machine.session.send("inject load-power-contact-welded")
                        self.assert_kept(machine.after(1.0))
                    machine.session.send("inject " + name)
                    expected = "contact-welded" if welded else "load-draws-while-off"
                    record = self.found(machine, expected)
                    last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
                    self.assertEqual(record["condition"], expected)
                    if not welded:
                        self.assert_latched_and_acknowledged(machine, last_edge)
                        machine.session.send("clear " + name)
                        self.switch_on(machine)
                        continue
                    keys = declared_showing()["contact-welded"][0]
                    self.assertEqual(keys, {"PWR", "MAN", "ONE", "TWO", "PRG"})
                    until = machine.after(1.0)["sim_s"]
                    changes = [r for r in self.changes(machine) if r["sim_s"] > record["sim_s"]]
                    self.assertEqual({n for r in changes
                                      for n, on in r["indicators"].items() if on}, set(keys))
                    assert_flashing_to(self, changes, "contact-welded", until)
                    assert_sounding_to(self, changes, "contact-welded", until)
                    self.assertEqual(machine.report()["simulator_truth"]
                                     ["proof_of_life_last_edge_s"], last_edge)
                    self.back_to_ready(machine, name, "load-power-contact-welded")

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
    def test_a_persisting_draw_that_stops_after_one_or_two_judged_windows_ends_latched(self):
        for judged in (1, 2):
            with self.subTest(judged=judged):
                with self.in_service() as machine:
                    machine.session.send("inject load-power-contact-welded")
                    machine.dump()
                    cue = "judged %d clear pump-switch-shorted" % judged
                    machine.cue_in(cue)
                    machine.session.send("inject pump-switch-shorted")
                    record = machine.after(2.5)
                    self.did(machine, cue)
                    self.assertEqual(record["condition"], "load-draws-while-off")
                    last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
                    values = self.judged_values(machine, last_edge)
                    self.assertEqual([v - self.BASELINE_MA >= self.TRIP_MA for v in values],
                                     [True] * judged + [False] * (3 - judged), values)
                    self.assert_latched_and_acknowledged(machine, last_edge)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
    def test_welded_or_bypass_is_left_by_no_key_nor_by_a_lost_reference_or_reading(self):
        machine = self.in_service()
        machine.session.send("inject load-power-contact-welded")
        machine.session.send("inject " + self.SHORTED)
        record = machine.after(2.5)
        self.assertEqual(record["condition"], "contact-welded")
        last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]

        def still_shown(record):
            self.assertEqual(record["condition"], "contact-welded")
            self.assertEqual(record["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
            changes = [r for r in self.changes(machine) if r["sim_s"] > record["sim_s"] - 1.0
                       and r["sim_s"] <= record["sim_s"]]
            self.assertEqual({n for r in changes for n, on in r["indicators"].items() if on},
                             set(declared_showing()["contact-welded"][0]))
            assert_flashing_to(self, changes, "contact-welded", record["sim_s"])

        machine.session.send("press PRG")
        machine.after(2.5)
        machine.session.send("release PRG")
        record = machine.after(1.5)
        still_shown(record)
        self.assertTrue([r for r in self.changes(machine)
                         if r["sim_s"] > record["sim_s"] - 0.5 and r["buzzer"]])

        machine.tap()
        silenced = machine.after(0.3)["sim_s"]
        record = machine.after(1.5)
        still_shown(record)
        self.assertFalse(record["buzzer"])
        self.assertEqual([r for r in self.changes(machine)
                          if r["sim_s"] > silenced and r["buzzer"]], [])

        for loss in ("zero-crossing-reference-lost", "mains-current-reading-absent"):
            with self.subTest(lost=loss):
                machine.session.send("inject " + loss)
                still_shown(machine.after(1.5))
                machine.session.send("clear " + loss)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
    def test_the_load_drawing_is_shown_throughout_the_settle_and_each_judged_window(self):
        entry = declared_showing()["load-draws-while-off"]
        machine = self.in_service()
        machine.dump()
        machine.cue_in("when 0 inject " + self.SHORTED)
        onset, _ = self.did(machine, "when 0 inject " + self.SHORTED)
        record = machine.after(2.0)
        until = record["sim_s"]
        _, _, readings = machine.dump()
        last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
        windows = [at_us / 1e6 for at_us, _ in readings if at_us / 1e6 > last_edge + 0.15]
        self.assertEqual(len(windows), 3, windows)

        changes = self.changes(machine)
        shown_at = next(r["sim_s"] for r in changes
                        if r["sim_s"] > onset and r["indicators"]["PRG"])
        self.assertLess(shown_at, last_edge + 0.03)
        since = [r for r in changes if r["sim_s"] >= shown_at]
        # Its keys and rhythm and its sound, unbroken from the detection through
        # the settle, the windows and after.
        self.assert_lights(changes, entry, shown_at + SKEW_S, until)
        self.assert_sound(since, entry, until)

        samples = [("settle", shown_at + 0.06)] + [
            ("window %d" % (index + 1), end - 0.04) for index, end in enumerate(windows)]
        self.assertGreater(samples[1][1], samples[0][1])
        for label, at_s in samples:
            with self.subTest(sample=label):
                state = [r for r in changes if r["sim_s"] <= at_s][-1]
                lit = {n for n, on in state["indicators"].items() if on}
                self.assertIn(lit, (set(), set(entry[0])))
                # The fault sound's first beep, which no waiting state has.
                self.assertTrue(state["buzzer"])
        self.assertEqual({n for n, on in [r for r in changes if r["sim_s"] <= shown_at + 0.06]
                          [-1]["indicators"].items() if on}, {"PWR", "PRG"})
        decoded = {r["condition"] for r in since if r["sim_s"] > shown_at + 0.4}
        self.assertEqual(decoded, {"load-draws-while-off"})

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
    def test_a_power_press_and_a_service_hold_in_the_settle_or_judgement_change_nothing(self):
        machine = self.in_service()
        #: Milliseconds after the last edge: in the settle, and in the judgement.
        for phase, at_ms in (("settle", 60), ("judgement", 260)):
            with self.subTest(key="PWR", during=phase):
                press, release = "when %d press PWR" % at_ms, "when %d release PWR" % (at_ms + 80)
                machine.cue_in(press)
                machine.cue_in(release)
                machine.session.send("inject " + self.SHORTED)
                record = self.found(machine, "load-draws-while-off")
                self.assertLess(self.did(machine, press)[1], (at_ms + 20) / 1000.0)
                self.did(machine, release)
                self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
                self.back_to_ready(machine, self.SHORTED)

            with self.subTest(key="PRG", during=phase):
                press = "when %d press PRG" % at_ms
                machine.cue_in(press)
                machine.session.send("inject " + self.SHORTED)
                # Held for longer than the 2 s that acknowledges.
                record = machine.after(3.5)
                self.assertLess(self.did(machine, press)[1], (at_ms + 20) / 1000.0)
                self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
                machine.session.send("release PRG")
                self.assert_supply_withdrawn(machine, machine.after(0.5), "load-draws-while-off")
                self.back_to_ready(machine, self.SHORTED)

    def lost_during(self, phase, at_ms):
        """Each reference or reading lost `at_ms` after the last edge, during
        `phase`, one case after another on one machine."""
        machine = self.in_service()
        for loss in ("zero-crossing-reference-lost", "mains-current-reading-absent",
                     "mains-current-reading-out-of-range", "mains-current-reading-stuck"):
            with self.subTest(lost=loss, during=phase):
                machine.dump()
                # `did` reads the last answer to this cue, this case's own.
                cue = "when %d inject %s" % (at_ms, loss)
                machine.cue_in(cue)
                machine.session.send("inject " + self.SHORTED)
                record = self.found(machine, "load-draws-while-off")
                self.assertLess(self.did(machine, cue)[1], (at_ms + 20) / 1000.0)
                self.assert_supply_withdrawn(machine, record, "load-draws-while-off")
                last_edge = record["simulator_truth"]["proof_of_life_last_edge_s"]
                # The loss cut the judgement short.
                self.assertLess(len(self.judged_values(machine, last_edge)), 3)
                # Ended, not stalled: the service key now acknowledges it.
                self.assert_latched_and_acknowledged(machine, last_edge)
                machine.session.send("clear " + loss)
                machine.session.send("clear " + self.SHORTED)
                self.switch_on(machine)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
    def test_a_reference_or_reading_lost_in_the_settle_ends_latched(self):
        self.lost_during("settle", 60)

    # SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
    def test_a_reference_or_reading_lost_in_the_judgement_ends_latched(self):
        self.lost_during("judgement", 240)


class TheZeroCrossingInputIsHeld(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C1: The zero-crossing reference can be injected held high and, separately, held low
    def test_the_pin_the_firmware_reads_stays_at_the_held_level_while_the_supply_crosses(self):
        machine = Machine(self)
        machine.after(0.5)

        def over_a_second():
            before = machine.edges_counted()
            machine.cue_in("pins")
            machine.after(1.0)
            counted = machine.edges_counted() - before
            _, crossings, _ = machine.dump()
            self.assertGreater(len(machine.pins), 100)
            # The plant goes on crossing, a hundred times a second.
            self.assertGreaterEqual(len(crossings), 90)
            return set(level for _, level in machine.pins), counted

        for name, level in TheSupplyHoldsTheZeroCrossingInput.HELD:
            with self.subTest(injected=name):
                machine.session.send("inject " + name)
                record = machine.after(0.1)
                self.assertEqual(record["simulator_truth"]["injected"], [name])
                levels, counted = over_a_second()
                self.assertEqual(levels, {int(level)})
                self.assertEqual(counted, 0)

                machine.session.send("clear " + name)
                machine.after(0.1)
                levels, counted = over_a_second()
                self.assertEqual(levels, {0, 1})
                self.assertGreaterEqual(counted, 90)


class AReferenceHeldWhileLoadPowerIsKept(InService, ShownOnThePins):

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
    def test_a_held_reference_releases_load_power_in_time_and_is_left_by_the_power_key_only(self):
        entry = declared_showing()["checks-cannot-run"]
        self.assertEqual(set(entry[0]), {"PWR", "MAN"})
        # Each case ends in ready, where the next begins.
        machine = self.in_service()
        for name, _ in TheSupplyHoldsTheZeroCrossingInput.HELD:
            with self.subTest(injected=name):
                injected_at = machine.report()["sim_s"]
                machine.session.send("inject " + name)
                record = machine.after(2.5)
                self.assert_supply_withdrawn(machine, record, "checks-cannot-run")
                truth = record["simulator_truth"]
                self.assertEqual(truth["injected"], [name])

                machine.dump()
                # The last edge the firmware could see, one the hold itself
                # made included.
                last_seen = max(machine.falls) / 1e6
                last_edge = truth["proof_of_life_last_edge_s"]
                opened = truth["contact_opened_s"]
                self.assertGreater(last_edge, injected_at)
                # Kept for the 25 ms, and no longer than a control step more.
                self.assertGreaterEqual(last_edge - last_seen, 0.015)
                self.assertLessEqual(last_edge - last_seen, 0.025 + 0.010)
                self.assertLessEqual(opened - last_edge, 0.1)
                self.assertLessEqual(opened - last_seen, 0.135)

                until = machine.after(1.0)["sim_s"]
                changes = [r for r in machine.lines()
                           if r.get("reason") == "change" and r["sim_s"] > injected_at]
                self.assert_lights(changes, entry, injected_at + 0.3, until)
                self.assert_sound(changes, entry, until)

                machine.session.send("press PRG")
                machine.after(2.5)
                machine.session.send("release PRG")
                held = machine.after(0.5)
                self.assert_supply_withdrawn(machine, held, "checks-cannot-run")
                self.assertEqual(held["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)

                machine.tap()
                standby = machine.after(0.5)
                self.assertIsNone(standby["condition"])
                self.assertEqual([n for n, on in standby["indicators"].items() if on], [])
                self.assertFalse(standby["simulator_truth"]["load_power_contact_closed"])
                self.assertEqual(machine.commanded(), [0, 0, 0, 0])

                since = standby["sim_s"]
                machine.tap()
                again = machine.after(2.5)
                self.assert_supply_withdrawn(machine, again, "checks-cannot-run")
                self.assertEqual(again["simulator_truth"]["proof_of_life_last_edge_s"], last_edge)
                self.assertNotIn("ready", [r["condition"] for r in machine.lines()
                                           if r.get("type") == "state" and r["sim_s"] > since])

                # With the reference back, the next press runs to ready.
                machine.session.send("clear " + name)
                machine.tap()
                machine.after(0.5)
                machine.tap()
                self.assert_kept(machine.after(2.5))

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
    def test_the_text_state_line_names_the_held_reference_and_the_condition(self):
        session = rig.Session(self, text=True)

        def report():
            session.send("report")
            while True:
                line = session.output.queue.get(timeout=90)
                self.assertFalse(line.startswith("error"), line)
                if line.startswith("report at "):
                    return line

        def after(sim_s):
            def at(line):
                return float(line.split()[2])

            line = report()
            end = at(line) + sim_s
            deadline = time.monotonic() + 600
            while at(line) < end:
                self.assertLess(time.monotonic(), deadline, "simulated time stalled")
                time.sleep(min(0.5, max(0.01, end - at(line))))
                line = report()
            return line

        def tap():
            session.send("press PWR")
            after(0.06)
            session.send("release PWR")

        after(0.5)
        for name, _ in TheSupplyHoldsTheZeroCrossingInput.HELD:
            with self.subTest(injected=name):
                tap()
                ready = after(2.0)
                self.assertIn("condition ready |", ready)
                self.assertTrue(ready.endswith("injected none"), ready)

                session.send("inject " + name)
                line = after(2.5)
                self.assertIn("condition checks-cannot-run |", line)
                self.assertIn("contact open", line)
                self.assertTrue(line.endswith("injected " + name), line)
                # The power key gives standby back, for the next case.
                session.send("clear " + name)
                tap()
                after(0.5)
        self.assertEqual(session.finish(), 0)


class EveryInServiceFaultReachesTheSameSafeState(InService):

    DRAWS = "load-draws-while-off"
    LOST = "checks-cannot-run"
    #: Each fault injected while load power is kept, and the condition it raises.
    FAULTS = (
        (("coffee-heater-switch-shorted",), DRAWS),
        (("steam-heater-switch-shorted",), DRAWS),
        (("pump-switch-shorted",), DRAWS),
        (("valve-contact-stuck",), DRAWS),
        (("pump-switch-shorted", "valve-contact-stuck"), DRAWS),
        (("heater-chain-partly-failed",), DRAWS),
        (("zero-crossing-reference-held-high",), LOST),
        (("zero-crossing-reference-held-low",), LOST),
    )

    # SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C3: Each of the named in-service faults releases load power with every load off without being diagnosed
    def test_each_fault_injected_in_service_ends_with_the_same_outputs_whatever_its_cause(self):
        outputs = {}
        machine = self.in_service()
        for names, condition in self.FAULTS:
            with self.subTest(injected=names):
                machine.dump()
                injected_at = machine.report()["sim_s"]
                machine.session.send(*["inject " + name for name in names])
                record = self.found(machine, condition)
                self.assert_supply_withdrawn(machine, record, condition)
                truth = record["simulator_truth"]
                self.assertEqual(truth["injected"], sorted(names))
                last_edge = truth["proof_of_life_last_edge_s"]
                self.assertGreater(last_edge, injected_at)
                self.assertLess(last_edge, injected_at + 0.6)
                _, crossings, _ = machine.dump()
                released = [c for c in crossings if c[0] / 1e6 > last_edge]
                self.assertTrue(released)
                later = machine.after(0.5)["simulator_truth"]
                outputs[names] = (
                    later["proof_of_life_last_edge_s"] == last_edge,
                    later["load_power_contact_closed"],
                    tuple(machine.commanded()),
                    any(c[1] or c[2] for c in released))
                self.back_to_ready(machine, *names)
        self.assertEqual(outputs, dict((names, (True, False, (0, 0, 0, 0), False))
                                       for names, _ in self.FAULTS))


class AnEntryChangedInTheTableAloneChangesWhatThePinsShow(ShownOnThePins):

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C1: The six switch-on outcomes show their declared lights and sounds on the emulated pins
    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C2: The highest-ranked active condition owns the panel, and a changed table entry changes what is shown with no code change
    def test_an_image_built_with_the_ready_entry_changed_shows_the_changed_lights_and_sound(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        copy = os.path.join(directory, "firmware")
        shutil.copytree(base.FIRMWARE_DIR, copy,
                        ignore=shutil.ignore_patterns(".pio", "__pycache__"))
        table = os.path.join(copy, "params", "indication.declaration")
        with open(table, encoding="utf-8") as handle:
            text = handle.read()
        for old, new in (("entry.ready.keys = PWR\n", "entry.ready.keys = ONE\n"),
                         ("entry.ready.sound = ready\n", "entry.ready.sound = fault\n")):
            self.assertEqual(text.count(old), 1)
            text = text.replace(old, new)
        with open(table, "w", encoding="utf-8") as handle:
            handle.write(text)
        # The table is the one file that differs from the tree the target was built from.
        differing = []
        for folder, _, names in os.walk(copy):
            for name in names:
                there = os.path.join(folder, name)
                here = os.path.join(base.FIRMWARE_DIR, os.path.relpath(there, copy))
                if not filecmp.cmp(here, there, shallow=False):
                    differing.append(os.path.relpath(there, copy))
        self.assertEqual(differing, [os.path.join("params", "indication.declaration")])

        built = subprocess.run([base.DEFAULT_PIO, "run", "-e", base.TARGET_ENVIRONMENT],
                               cwd=copy, capture_output=True, text=True, timeout=600)
        self.assertEqual(built.returncode, 0, built.stdout[-4000:] + built.stderr[-4000:])
        path = os.path.join(copy, os.path.relpath(base.TARGET_ARTEFACT, base.FIRMWARE_DIR))
        variant = {"path": path, "sha256": base.digest_of(path), "rebuilt": True}
        self.assertNotEqual(variant["sha256"], base.digest_of(base.TARGET_ARTEFACT))

        # The fixture holds the image run to be that build's own output.
        machine = Machine(self, artefact=variant)
        machine.after(0.5)
        machine.tap()
        record = machine.after(2.5)
        end = machine.after(4.0)["sim_s"]
        changed, shipped = declared_showing(table)["ready"], declared_showing()["ready"]
        self.assertNotEqual(changed, shipped)
        self.assertEqual([n for n, on in record["indicators"].items() if on], ["ONE"])
        changes = self.changes(machine)
        self.assert_lights(changes, changed, end - 4.0, end - WINDOW_S)
        self.assert_sound(changes, changed, end)


class LatchHelpers(InService):
    """What the latch's tests share: no test of its own."""

    DRAWS = ("load-draws-while-off", {"PWR", "PRG"})
    WELDED = ("contact-welded", {"PWR", "MAN", "ONE", "TWO", "PRG"})

    def assert_latched(self, machine, condition, lit, last_edge=None, seconds=1.5):
        """`condition` shown on the decoded pins, and only `lit` keys ever lit,
        with load power not commanded since `last_edge`, the plant's last
        proof-of-life edge before the restart, if there was one."""
        start = machine.report()
        record = machine.after(seconds)
        truth = record["simulator_truth"]
        self.assertEqual(record["condition"], condition)
        self.assertIn(truth["proof_of_life_last_edge_s"], (None, last_edge))
        self.assertFalse(truth["load_power_contact_closed"])
        self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        changes = [r for r in machine.lines()
                   if r.get("reason") == "change" and r["sim_s"] > start["sim_s"]]
        self.assertEqual({n for r in changes for n, on in r["indicators"].items() if on},
                         set(lit))
        return record

    @staticmethod
    def reset(machine):
        machine.cue_in("reset")

    @staticmethod
    def lose_mains(machine):
        machine.session.send("mains off")
        machine.after(1.0)
        machine.session.send("mains on")

    def comes_back(self, machine, restart, shown):
        """The restart, and the fault shown after it however the power key is
        pressed and PRG is held short of 2 s."""
        last_edge = machine.report()["simulator_truth"]["proof_of_life_last_edge_s"]
        restart(machine)
        machine.after(1.0)
        record = self.assert_latched(machine, *shown, last_edge=last_edge)
        machine.tap()
        self.assert_latched(machine, *shown, last_edge=last_edge)
        hold_service_key(machine, 1.4)
        self.assert_latched(machine, *shown, last_edge=last_edge)
        return record

    def acknowledge(self, machine):
        """PRG held 2 s: standby, and the next press runs the checks to ready."""
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])
        self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        machine.tap()
        self.until_shown(machine, "ready", within_s=6.0)

    def fault_log(self, machine):
        """Both logs as the runner's flash command writes them, decoded."""
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        path = os.path.join(directory, "bank2.bin")
        machine.session.send("flash " + path)
        deadline = time.monotonic() + 120
        while not (os.path.exists(path) and os.path.getsize(path) == decoder.IMAGE_BYTES):
            self.assertLess(time.monotonic(), deadline, "the flash command wrote no image")
            machine.report()
            time.sleep(0.2)
        machine.report()
        with open(path, "rb") as handle:
            return decoder.decode_image(handle.read())

    def assert_latched_in_run(self, machine, condition, lit):
        """The same, in the run that found it: shown, load power off."""
        start = machine.report()
        record = machine.after(1.0)
        self.assertEqual(record["condition"], condition)
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        changes = [r for r in machine.lines()
                   if r.get("reason") == "change" and r["sim_s"] > start["sim_s"]]
        self.assertEqual({n for r in changes for n, on in r["indicators"].items() if on},
                         set(lit))
        return record


class ALatchedFaultComesBackAtStart(LatchHelpers):

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
    def test_a_load_drawing_found_at_switch_on_comes_back_after_a_reset_and_a_loss_of_mains(self):
        machine = Machine(self)
        machine.session.send("inject load-draw-above-trip")
        machine.after(0.5)
        machine.tap()
        self.assert_supply_withdrawn(machine, machine.after(4.0), "load-draws-while-off")
        # Its cause going away releases nothing, over either restart.
        machine.session.send("clear load-draw-above-trip")
        for restart in (self.reset, self.lose_mains):
            record = self.comes_back(machine, restart, self.DRAWS)
            self.assertEqual(record["simulator_truth"]["injected"], [])
        self.acknowledge(machine)
        # Once acknowledged it is gone at the next start, and the log holds the
        # fault once and its acknowledgement.
        machine.cue_in("reset")
        self.assertIsNone(machine.after(1.0)["condition"])
        kinds = [(e["kind"], e["condition"]) for e in self.fault_log(machine)["fault_log"]]
        self.assertEqual(kinds, [("fault", "load-draws-while-off"),
                                 ("acknowledgement", "load-draws-while-off")])

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
    def test_a_load_drawing_found_in_service_and_a_corrupted_newest_entry_come_back_at_start(self):
        machine = self.in_service()
        machine.session.send("inject load-draw-above-trip")
        self.found(machine, "load-draws-while-off")
        machine.session.send("clear load-draw-above-trip")
        self.comes_back(machine, self.reset, self.DRAWS)
        self.comes_back(machine, self.lose_mains, self.DRAWS)
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])

        # The acknowledgement is the newest entry: spoilt, it does not verify and
        # the machine comes up showing a load drawing while commanded off.
        machine.cue_in("reset")
        self.assertIsNone(machine.after(1.0)["condition"])
        fault_log = self.fault_log(machine)["fault_log"]
        self.assertEqual([e["kind"] for e in fault_log], ["fault", "acknowledgement"])
        machine.cue_in("poke __fault_log_start %d 0" % (fault_log[1]["slot"] * 32 + 20))
        self.assertFalse(self.fault_log(machine)["fault_log"][1]["verifies"])
        self.comes_back(machine, self.reset, self.DRAWS)
        self.comes_back(machine, self.lose_mains, self.DRAWS)
        self.acknowledge(machine)

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C2: A load-power contact found welded by the switch-on weld check is recorded and not latched: after a controller reset without removal of mains the machine drops to standby with load power removed, no key clears the weld indication while it shows, and the next switch-on's weld check finds it again. The welded-or-bypass outcome of a draw found in service is latched: it survives a controller reset and a loss of mains, shows the contact-welded indication again at start with load power not commanded, is not left by the power key, and is released only by holding PRG for 2 s, after which the next switch-on runs its full checks. Emulation tests inject a weld at switch-on, reset, and press the power key; and inject in service a bypass path, a draw that flows whatever the contact's state and is added to the failure-injection path, take it through a controller reset and through a mains removal with flash retained, and show it still latched until PRG is held. Out of scope: detecting a weld that appears after switch-on while every load is off.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
    def test_a_weld_found_by_the_switch_on_check_is_not_latched_and_is_found_again(self):
        machine = Machine(self)
        machine.session.send("inject load-power-contact-welded")
        machine.after(0.5)
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        # No key clears the indication while it shows.
        hold_service_key(machine)
        machine.tap()
        record = machine.after(0.5)
        self.assertEqual(record["condition"], "contact-welded")
        changes = [r for r in machine.lines()
                   if r.get("reason") == "change" and r["sim_s"] > record["sim_s"] - 2.0]
        self.assertEqual({n for r in changes for n, on in r["indicators"].items() if on},
                         set(self.WELDED[1]))
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])

        # A controller reset drops to standby, load power removed, and the next
        # switch-on's check finds it again.
        machine.cue_in("reset")
        record = machine.after(1.5)
        self.assertIsNone(record["condition"])
        self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])
        machine.tap()
        self.assertEqual(machine.after(3.0)["condition"], "contact-welded")

        # With the injection cleared, a controller reset and then a loss of
        # mains each come up unlatched, in standby, and the next switch-on passes.
        machine.session.send("clear load-power-contact-welded")
        for restart in (self.reset, self.lose_mains):
            restart(machine)
            record = machine.after(2.0)
            self.assertIsNone(record["condition"])
            self.assertEqual(record["simulator_truth"]["injected"], [])
            self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        machine.tap()
        self.until_shown(machine, "ready", within_s=6.0)

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C2: A load-power contact found welded by the switch-on weld check is recorded and not latched: after a controller reset without removal of mains the machine drops to standby with load power removed, no key clears the weld indication while it shows, and the next switch-on's weld check finds it again. The welded-or-bypass outcome of a draw found in service is latched: it survives a controller reset and a loss of mains, shows the contact-welded indication again at start with load power not commanded, is not left by the power key, and is released only by holding PRG for 2 s, after which the next switch-on runs its full checks. Emulation tests inject a weld at switch-on, reset, and press the power key; and inject in service a bypass path, a draw that flows whatever the contact's state and is added to the failure-injection path, take it through a controller reset and through a mains removal with flash retained, and show it still latched until PRG is held. Out of scope: detecting a weld that appears after switch-on while every load is off.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
    def test_a_bypass_found_in_service_stays_latched_through_a_reset_and_a_loss_of_mains(self):
        machine = self.in_service()
        machine.session.send("inject load-bypass-draw")
        # The draw persists with the contact open, so the three judged windows end
        # in the welded-or-bypass outcome; the draw fault shows only in the settle
        # and judgement before it, and is not the settled outcome.
        self.found(machine, "contact-welded")
        record = machine.after(0.5)
        self.assertEqual(record["condition"], "contact-welded")
        # Before a restart no key releases it, PRG held 2 s included.
        hold_service_key(machine)
        record = self.assert_latched_in_run(machine, *self.WELDED)

        machine.session.send("clear load-bypass-draw")
        for restart in (self.reset, self.lose_mains):
            self.comes_back(machine, restart, self.WELDED)
        self.acknowledge(machine)
        faults = self.fault_log(machine)["fault_log"]
        self.assertEqual([(e["kind"], e["condition"]) for e in faults],
                         [("fault", "load-draws-while-off"),
                          ("fault", "welded-or-bypass"),
                          ("acknowledgement", "welded-or-bypass")])


class ASwitchOnOverTheStoredBaselineIsRefusedAndLatched(LatchHelpers):

    def refused(self, machine):
        """A press with the bypass drawing: refused with the disconnect
        indication, load power never commanded, and a welded-or-bypass record
        found at switch-on of the reading over the stored baseline."""
        last_edge = machine.report()["simulator_truth"]["proof_of_life_last_edge_s"]
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertIn(record["simulator_truth"]["proof_of_life_last_edge_s"], (None, last_edge))
        self.assertFalse(record["simulator_truth"]["load_power_contact_closed"])
        self.assertEqual(machine.commanded(), [0, 0, 0, 0])
        faults = self.fault_log(machine)["fault_log"]
        newest = faults[-1]
        self.assertEqual((newest["kind"], newest["condition"], newest["found"]),
                         ("fault", "welded-or-bypass", "at switch-on"))
        self.assertAlmostEqual(newest["measured_ma"] - newest["baseline_ma"], 60, delta=3)
        return faults

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
    def test_a_bypass_present_at_switch_on_is_refused_and_stays_latched_through_a_reset_and_a_loss_of_mains(self):
        machine = self.in_service()
        machine.cue_in("reset")
        self.assertIsNone(machine.after(0.5)["condition"])
        machine.session.send("inject load-bypass-draw")
        machine.after(0.5)
        faults = self.refused(machine)
        stored = [e for e in self.fault_log(machine)["start_log"] if e["kind"] == "baseline"]
        self.assertEqual(len(stored), 1)

        # PRG held 2 s on the refusal itself: the indication stays, nothing is
        # acknowledged, load power is not commanded and the stored baseline is as
        # it was.
        hold_service_key(machine)
        self.assert_latched_in_run(machine, *self.WELDED)
        after = self.fault_log(machine)
        self.assertEqual(after["fault_log"], faults)
        self.assertEqual([e for e in after["start_log"] if e["kind"] == "baseline"], stored)

        # The injection cleared, a controller reset and then a loss of mains with
        # the flash kept each come up still latched, until PRG is held.
        machine.session.send("clear load-bypass-draw")
        for restart in (self.reset, self.lose_mains):
            record = self.comes_back(machine, restart, self.WELDED)
            self.assertEqual(record["simulator_truth"]["injected"], [])
        self.acknowledge(machine)

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    def test_a_reset_during_the_in_service_judgement_of_a_bypass_then_prg_held_and_the_power_key_is_refused(self):
        machine = self.in_service()
        # Reset 100 ms after the last proof-of-life edge: inside the settle that
        # follows the draw being found in service, before any judgement.
        cue = "when 100 reset"
        machine.cue_in(cue)
        machine.session.send("inject load-bypass-draw")
        machine.after(0.5)
        self.assertLess(self.did(machine, cue)[1], 0.12)
        self.assert_latched(machine, *self.DRAWS,
                            last_edge=machine.report()["simulator_truth"]
                            ["proof_of_life_last_edge_s"])
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])
        faults = self.refused(machine)
        self.assertEqual([(e["kind"], e["condition"]) for e in faults],
                         [("fault", "load-draws-while-off"),
                          ("acknowledgement", "load-draws-while-off"),
                          ("fault", "welded-or-bypass")])

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
    def test_a_refusal_through_a_reset_and_with_the_newest_baseline_corrupted_is_refused_again(self):
        machine = self.in_service()
        machine.cue_in("reset")
        self.assertIsNone(machine.after(0.5)["condition"])
        machine.session.send("inject load-bypass-draw")
        machine.after(0.5)
        self.refused(machine)

        # A controller reset during the in-service judgement and one after the
        # refusal both leave it latched; PRG held 2 s releases it and the press
        # after it is refused again while the bypass stands.
        machine.cue_in("reset")
        machine.after(0.5)
        self.assert_latched(machine, *self.WELDED,
                            last_edge=machine.report()["simulator_truth"]
                            ["proof_of_life_last_edge_s"])
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])
        faults = self.refused(machine)
        self.assertEqual([e["kind"] for e in faults],
                         ["fault", "acknowledgement", "fault"])

        # A second accepted baseline, once the bypass is gone and the refusal
        # acknowledged; with that newest one spoilt, the refusal stands against
        # the one before it.
        machine.session.send("clear load-bypass-draw")
        machine.cue_in("reset")
        machine.after(0.5)
        hold_service_key(machine)
        self.assertIsNone(machine.after(0.4)["condition"])
        machine.tap()
        self.until_shown(machine, "ready", within_s=6.0)
        machine.after(1.0)
        baselines = [e for e in self.fault_log(machine)["start_log"] if e["kind"] == "baseline"]
        self.assertEqual(len(baselines), 2)
        self.assertEqual(baselines[-1]["sector"], 0)
        machine.cue_in("poke __start_log_start %d 0" % (baselines[-1]["slot"] * 32 + 24))
        machine.cue_in("reset")
        machine.after(0.5)
        machine.session.send("inject load-bypass-draw")
        machine.after(0.5)
        self.refused(machine)

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    def test_a_switch_on_within_the_trip_of_the_stored_baseline_and_a_first_start_with_a_bypass_switch_on(self):
        # No stored baseline and no declared ceiling: no comparison is made.
        with Machine(self) as machine:
            machine.session.send("inject load-bypass-draw")
            machine.after(0.5)
            machine.tap()
            self.until_shown(machine, "ready", within_s=6.0)

        # A reading 40 mA over the stored baseline, within the trip, switches on.
        machine = self.in_service()
        machine.cue_in("reset")
        machine.after(0.5)
        machine.session.send("inject load-bypass-draw-below-trip")
        machine.after(0.5)
        machine.tap()
        self.until_shown(machine, "ready", within_s=6.0)


class ADeclaredBringUpCeilingRefusesAReadingAtOrAboveIt(LatchHelpers):

    CEILING_MA = 90

    def ceiling_build(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        copy = os.path.join(directory, "firmware")
        shutil.copytree(base.FIRMWARE_DIR, copy,
                        ignore=shutil.ignore_patterns(".pio", "__pycache__"))
        path = os.path.join(copy, "params", "load_draw.declaration")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("load-draw-ceiling = %d milli-a @estimated Set at bring-up for this "
                         "test.\n" % self.CEILING_MA)
        built = subprocess.run([base.DEFAULT_PIO, "run", "-e", base.TARGET_ENVIRONMENT],
                               cwd=copy, capture_output=True, text=True, timeout=600)
        self.assertEqual(built.returncode, 0, built.stdout[-4000:] + built.stderr[-4000:])
        built_path = os.path.join(copy, os.path.relpath(base.TARGET_ARTEFACT, base.FIRMWARE_DIR))
        variant = {"path": built_path, "sha256": base.digest_of(built_path), "rebuilt": True}
        self.assertNotEqual(variant["sha256"], base.digest_of(base.TARGET_ARTEFACT))
        return variant

    # SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
    def test_a_reading_at_or_above_a_declared_ceiling_is_refused_with_or_without_a_stored_baseline(self):
        artefact = self.ceiling_build()

        # With no stored baseline, 95 mA is at or above the ceiling.
        with Machine(self, artefact=artefact) as machine:
            machine.session.send("inject load-bypass-draw-below-trip")
            machine.after(0.5)
            machine.tap()
            record = machine.after(3.0)
            self.assertEqual(record["condition"], "contact-welded")
            self.assertIsNone(record["simulator_truth"]["proof_of_life_last_edge_s"])

        # With an accepted baseline the same reading is under the trip over it
        # and is still refused at the ceiling; the machine switched on without it.
        with Machine(self, artefact=artefact) as machine:
            machine.after(0.5)
            machine.tap()
            self.until_shown(machine, "ready", within_s=6.0)
            machine.after(0.5)
            machine.cue_in("reset")
            machine.after(0.5)
            machine.session.send("inject load-bypass-draw-below-trip")
            machine.after(0.3)
            faults = self.refused_below_trip(machine)
            self.assertEqual(faults[-1]["condition"], "welded-or-bypass")

    def refused_below_trip(self, machine):
        last_edge = machine.report()["simulator_truth"]["proof_of_life_last_edge_s"]
        machine.tap()
        record = machine.after(3.0)
        self.assertEqual(record["condition"], "contact-welded")
        self.assertIn(record["simulator_truth"]["proof_of_life_last_edge_s"], (None, last_edge))
        faults = self.fault_log(machine)["fault_log"]
        self.assertEqual(faults[-1]["found"], "at switch-on")
        self.assertLess(faults[-1]["measured_ma"] - faults[-1]["baseline_ma"], 50)
        self.assertGreaterEqual(faults[-1]["measured_ma"], self.CEILING_MA)
        return faults



class ThePowerOnThreadKeepsPace(unittest.TestCase):

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C3: Simulated time stays within 2 % of wall-clock time over the whole power-on thread on the builder's laptop
    def test_a_press_to_ready_and_a_minute_beyond_keeps_within_two_percent(self):
        # The runner as it ships, with no stand-in watching the machine.
        session = rig.Session(self)
        session.output.next_of("started")
        rig.wait_for_sim(session.send, session.output, 0.5)
        session.send("press PWR")
        rig.wait_for_sim(session.send, session.output, 0.7)
        session.send("release PWR")
        record = rig.wait_for_sim(session.send, session.output, 0.8)
        while record["condition"] != "ready":
            self.assertLess(record["sim_s"], 10.0, "never ready")
            record = rig.wait_for_sim(session.send, session.output, record["sim_s"] + 0.5)
        ready_at = record["sim_s"]
        while record["sim_s"] < ready_at + 60.0:
            time.sleep(1.0)
            record = rig.wait_for_sim(session.send, session.output, 0.0)
        self.assertEqual(record["condition"], "ready")
        session.send("stop")
        stopped = session.output.next_of("stopped")
        self.assertEqual(session.finish(), 0)
        self.assertGreaterEqual(stopped["sim_s"], ready_at + 60.0)
        self.assertEqual(stopped["plant_steps_refused"], 0)
        rig.judge_pace(self, stopped, os.environ, processors=rig.pace_processors())

    # SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C3: Simulated time stays within 2 % of wall-clock time over the whole power-on thread on the builder's laptop
    def test_the_load_a_run_is_judged_at_is_the_count_of_cores_the_emulator_keeps_pace_on(self):
        # Counts no computer running this has, so neither answer can be the
        # other's by chance.
        fewer, more = os.cpu_count() + 1, os.cpu_count() + 2
        # A laptop with performance and efficiency cores: its performance cores.
        split = {"hw.nperflevels": 2, "hw.perflevel0.physicalcpu": fewer}
        self.assertEqual(rig.pace_processors(split.get), fewer)
        # One kind of core, or nothing the platform reports: the processor count.
        self.assertEqual(rig.pace_processors({"hw.nperflevels": 1,
                                              "hw.perflevel0.physicalcpu": more}.get),
                         os.cpu_count())
        self.assertEqual(rig.pace_processors(lambda name: None), os.cpu_count())
        processors = rig.pace_processors({"hw.nperflevels": 2,
                                          "hw.perflevel0.physicalcpu": 4}.get)

        def loaded(sim, load):
            return {"sim_s": sim, "wall_s": 100.0, "load_average": [load, load, load]}
        said = io.StringIO()
        # Above the performance cores, a slow run is recorded, with the load and
        # the count, and not judged, though it is below the processor count.
        with self.assertRaises(unittest.SkipTest) as skipped:
            rig.judge_pace(self, loaded(62.0, 8.4), {}, said, processors=processors)
        self.assertIn("8.40", str(skipped.exception))
        self.assertIn(" 4 ", str(skipped.exception))
        self.assertIn("ratio 0.62000", said.getvalue())
        # At or below them a miss fails and the figure is not relaxed.
        with self.assertRaises(AssertionError):
            rig.judge_pace(self, loaded(97.9, 4.0), {}, said, processors=processors)
        rig.judge_pace(self, loaded(98.5, 4.0), {}, said, processors=processors)


if __name__ == "__main__":
    unittest.main()
