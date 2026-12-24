"""The figures of the hardware protective chain that the firmware and the plant
model copy, held no looser than recorded. It needs no build and no emulator.
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, "..", "peripherals"))

import mains_plant  # noqa: E402

UNIT_READS = {
    "paths": [
        "firmware/params/load_draw.declaration",
        "firmware/src/control/control.h",
        "firmware/src/control/steam_control.h",
        "firmware/src/control/switch_on.c",
        "firmware/src/hw/stm32/hw_stm32.c",
    ],
    "tools": [
        "python",
    ],
}


def stated_once(path, pattern):
    """The one figure `pattern` captures on a line of a file under firmware/."""
    with open(os.path.join(FIRMWARE, path), encoding="utf-8") as handle:
        stated = re.findall(pattern, handle.read(), re.MULTILINE)
    if len(stated) != 1:
        raise AssertionError("%s is not stated once in %s" % (pattern, path))
    return float(stated[0])


def define(path, name):
    return stated_once(path, r"^#define %s (\d+(?:\.\d+)?)[fu]\b" % name)


class TheProtectiveChainsFiguresAreNotLoosened(unittest.TestCase):
    # SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C2: No threshold of the hardware protective chain is relaxed on the strength of the firmware's detection
    # SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS.C9: The target firmware's proof-of-life output holds its low phase for at least 150 us and its high phase for at least 50 us before each edge that follows. The test that pins the two phases to the main board's record asserts both figures and fails on a low phase of 100 us. The simulated machine's interlock accepts a pulse only at the phases the board's record states, so firmware that shortens the low phase loses load power there. The bring-up reading of the output is stated at the same two figures. Out of scope: the 10 ms refresh, the 100 ms removal interval and every other firmware change.
    def test_no_chain_figure_the_protective_chain_rests_on_is_loosened_by_the_firmware_or_the_plant(self):
        """No figure the hardware protective chain rests on is loosened by a copy
        of it in the firmware or the plant model, and the controller's own draw
        trip stays at or under its ceiling.

        The analysis at delivery (SOL-SIMULATED-MACHINE-FIRMWARE-FAULT-PATH-SEEN-WITHOUT-THE-HARDWARE-CHAIN.C2), taken
        over that branch's work from its merge-base 9af38667 with origin/main to
        its code head 046de09e; later commits on the branch changed only this
        docstring and graph files. The assertions below go on holding the
        current figures.

        C2 analysis, merge-base 9af38667 to head 046de09e.
        Records: `git diff --name-only 9af38667 046de09e -- hardware docs`
        is empty, so every recorded figure is the same before and after, and
        no record can cite the firmware's detection as a reason for a
        change.
        Chain figures (before = after): coffee thermostat 110 C, steam
        thermostat 200 C, pump thermostat 110 C, no thermal fuse seen, no
        steam-side relief documented (docs/sunbeam-em7000/reference-
        machine.md); interlock relay HF115F-I/005-1HS3A, contact 16 A at 250
        VAC, release 8 ms, operate 15 ms; proof-of-life edge spacing 12 ms
        (10 ms step + 2 ms); removal interval 100 ms, worst case 67.5 + 1.0
        + 10.0 + 8.0 = 86.5 ms, margin 13.5 ms (controller-board-design-
        constraints.md).
        Firmware and model copies (before -> after):
        CONTROL_PROTECTION_TRIP_C 107 -> 107;
        STEAM_CONTROL_PROTECTION_TRIP_C 195 -> 195; CONTROL_STEP_INTERVAL_MS
        10 -> 10; proof-of-life pulse 50/100 us -> 50/100 us (50/150 us
        since the main board's probe-input change lengthened its low phase,
        which the test below reads); plant HOLD_US
        80 ms -> 80 ms (the model's figure, inside the record's 100 ms, not
        a change to it); plant OPERATE_US 15 ms -> 15 ms. The 12 ms spacing
        holds on this branch's image
        (test_confirmed_load_power_is_kept_through_several_retry_intervals).
        Controller checks on a chain element: draw trip figure unchanged, 50
        mA before (switch-on only) and after (switch-on and in service;
        declared 50 <= ceiling 50, a higher value refused at build). The
        reading it is compared against did change, on the over-cycles
        reading only, from RMS about zero to RMS with the mean removed, as
        DEC-DRAW-WHILE-COMMANDED-OFF-DETECTED-IN-SERVICE chose. What that
        does, both ways:
        (a) Less sensitive to a half-wave draw. For peak Ip, RMS = Ip/2,
        mean = Ip/pi, mean-removed RMS = Ip x sqrt(1/4 - 1/pi^2) = 0.386 Ip,
        which is 0.386/0.5 = 0.77 of the RMS. With zero offset and the draw
        read alone, the switch-on step and the in-service watch need about
        50/0.77 = 65 mA of half-wave draw where they needed 50 mA. Over a 55
        mA idle current in phase with it, solving for a 50 mA step gives
        about 68 mA where it was 59 mA.
        (b) More sensitive with an uncalibrated offset off (up to 330 mA).
        The old step was the rise of sqrt(off^2 + reading^2) over the idle
        one. A 170 mA valve over 55 mA idle: in phase sqrt(330^2 + 225^2) -
        sqrt(330^2 + 55^2) = 399.4 - 334.6 = 65 mA; in quadrature sqrt(330^2
        + 55^2 + 170^2) - 334.6 = 375.2 - 334.6 = 41 mA. A 50 mA leak in
        phase: sqrt(330^2 + 105^2) - 334.6 = 346.3 - 334.6 = 12 mA. With the
        mean removed the offset cancels and the step is the one read with no
        offset (170 mA in phase for the valve, 50 mA for the leak).
        (c) The chain fault this increment exists for, a partly failed
        heater chain at 2.7 A half-wave, reads 2.7 x 0.77 = 2.08 A, about 41
        times the 50 mA trip.
        The decision accepted this trade. No chain figure (thermostat,
        relay, refresh, release, operate) changed. Zero-crossing lost-edge
        limit SWITCH_ON_EDGE_LOST_MS 25 -> 25. Neither check removes an
        element or delays an element's action: both only end the proof-of-
        life edges, and the interlock acts on the edges alone.
        Other changes under firmware/params: comments and dispositions in
        control.declaration and the new load_draw.declaration, none a chain
        figure.
        Chain elements: no element of the protective chain (the three
        thermostats, the interlock relay and its release path, the proof-of-
        life refresh) is removed or has its action delayed by this branch:
        hardware/ and docs/ are unchanged, and the firmware's new checks
        only ever end the proof-of-life edges sooner, never later. No record
        changed on this branch, so none cites the firmware's detection as a
        reason for a change.

        Recorded chain figures:

        - docs/sunbeam-em7000/reference-machine.md: coffee thermostat 110 C,
          steam thermostat 200 C, pump thermostat 110 C, no thermal fuse seen,
          no steam-side relief documented.
        - docs/sunbeam-em7000/controller-board-design-constraints.md: interlock
          relay HF115F-I/005-1HS3A, contact 16 A at 250 VAC, release 8 ms,
          operate 15 ms; proof-of-life edge spacing 12 ms (10 ms step + 2 ms);
          removal interval 100 ms, worst case 67.5 + 1.0 + 10.0 + 8.0 =
          86.5 ms, margin 13.5 ms.

        Copies in the firmware and the plant model, each asserted below:

        - firmware/src/control/control.h: thermostat copy 107 C, step
          interval 10 ms.
        - firmware/src/control/steam_control.h: thermostat copy 195 C.
        - firmware/src/hw/stm32/hw_stm32.c: proof-of-life pulse 50/150 us.
        - firmware/emulation/peripherals/mains_plant.py: hold 80 ms
          (the model's figure, inside the recorded 100 ms), operate 15 ms.
        - firmware/params/load_draw.declaration: draw trip 50 mA, at switch-on
          and in service.
        - firmware/src/control/switch_on.c: zero-crossing lost-edge limit
          25 ms.

        The draw trip is the controller's own check on a chain element. Its
        figure is unchanged, but the reading compared against it changed, on the
        over-cycles reading only, from RMS about zero to RMS with the mean
        removed:

        (a) Less sensitive to a half-wave draw. For peak Ip, RMS = Ip/2, mean =
        Ip/pi, mean-removed RMS = Ip x sqrt(1/4 - 1/pi^2) = 0.386 Ip, which is
        0.386/0.5 = 0.77 of the RMS. With zero offset and the draw read alone,
        the switch-on step and the in-service watch need about 50/0.77 = 65 mA
        of half-wave draw where they needed 50 mA. Over a 55 mA idle current in
        phase with it, solving for a 50 mA step gives about 68 mA where it was
        59 mA.

        (b) More sensitive with an uncalibrated offset off (up to 330 mA). The
        old step was the rise of sqrt(off^2 + reading^2) over the idle one. A
        170 mA valve over 55 mA idle: in phase sqrt(330^2 + 225^2) -
        sqrt(330^2 + 55^2) = 399.4 - 334.6 = 65 mA; in quadrature
        sqrt(330^2 + 55^2 + 170^2) - 334.6 = 375.2 - 334.6 = 41 mA. A 50 mA
        leak in phase: sqrt(330^2 + 105^2) - 334.6 = 346.3 - 334.6 = 12 mA.
        With the mean removed the offset cancels and the step is the one read
        with no offset (170 mA in phase for the valve, 50 mA for the leak).

        (c) The chain fault this check is for, a partly failed heater chain at
        2.7 A half-wave, reads 2.7 x 0.77 = 2.08 A, about 41 times the 50 mA
        trip.

        That trade was accepted by decision. Neither the draw trip nor the
        lost-edge check removes an element or delays an element's action: both
        only end the proof-of-life edges, and the interlock acts on the edges
        alone.
        """
        control = "src/control/control.h"
        port = "src/hw/stm32/hw_stm32.c"
        trip_ma = stated_once(
            "params/load_draw.declaration", r"^load-draw-trip = (\d+(?:\.\d+)?) milli-a\b")
        # A larger value of each of these is a looser one.
        ceilings = (
            ("coffee thermostat copy, C", define(control, "CONTROL_PROTECTION_TRIP_C"), 107),
            ("steam thermostat copy, C",
             define("src/control/steam_control.h", "STEAM_CONTROL_PROTECTION_TRIP_C"), 195),
            ("control step interval, ms", define(control, "CONTROL_STEP_INTERVAL_MS"), 10),
            ("plant proof-of-life hold, us", mains_plant.HOLD_US, 80000),
            ("plant relay operate, us", mains_plant.OPERATE_US, 15000),
            ("load-draw trip, mA", trip_ma, 50),
            ("zero-crossing lost-edge limit, ms",
             define("src/control/switch_on.c", "SWITCH_ON_EDGE_LOST_MS"), 25),
        )
        for figure, held, recorded in ceilings:
            with self.subTest(figure=figure):
                self.assertLessEqual(held, recorded)
        for name, recorded in (("PROOF_OF_LIFE_HIGH_US", 50), ("PROOF_OF_LIFE_LOW_US", 150)):
            with self.subTest(figure=name):
                self.assertEqual(define(port, name), recorded)


if __name__ == "__main__":
    unittest.main()
