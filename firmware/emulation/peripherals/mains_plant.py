# The supply side of the simulated machine: the mains and its zero-crossing
# signal, the load-power contact, the two heater elements and the aggregate
# neutral current.
#
# A plain module, like plant_bridge.py: the serial port's model takes the mains
# chip's samples from it, the plant bridge asks it which elements are heating,
# and the driving script wires it to the pins the boards' records name. It also
# imports under the host's Python, so it is tested without an emulator.
#
# It is advanced by the mains chip model's sample source, so the zero-crossing
# edges, the switching of the elements and the samples all stand on one clock
# and one phase.
#
# The contact follows the proof-of-life output as the main board's interlock
# does: rising edges keep it closed and nothing else does. A rising edge counts
# only if the low phase before it lasted at least 150 us and the high phase
# before that at least 50 us, the least the interlock's drive needs. It closes
# once edges have been arriving for the relay's operate time and opens a fixed
# hold after the last of them. Why it last opened is recorded with the time:
# mains off before an injection holding it open, and that before the release.
#
# Each element is switched at the supply's zero crossings, as the heater wall
# board's zero-cross switching does: what its drive pin is at a crossing decides
# the half-cycle that follows. It conducts only while the contact is closed and
# it is not injected open, and while no injection holds the contact open.

import math

COFFEE = 0
STEAM = 1

# What a named injection does to the plant. An injection is a name and its
# effect, and a further failure is a further entry of INJECTIONS carrying the
# effect it has: `element` is the heater element it leaves drawing and heating
# nothing, or None; `contact_open` holds the load-power contact open although
# the proof-of-life edges arrive; `contact_welded` holds it closed whatever the
# proof-of-life output does; `shorted` is the heater element whose switch has
# failed closed, which conducts whenever the contact is closed whatever its
# drive; `standing_amps` is a current drawn whenever the contact is closed;
# `bypass_amps` is a current drawn whatever the contact's state, as a path that
# does not pass through the contact would draw it;
# `slow_close` makes the contact take the plant's `slow_operate_us` to close;
# `chip_fault` is the bits of the mains chip model's fault word it sets, which
# spi3.py names; `zero_cross_lost` stops the zero-crossing edges while the
# supply's current and everything else keep running; `zero_cross_level` is a
# level the zero-crossing input is held at whatever the supply does, True for
# high and False for low; `casting_unestablished`
# is the heater whose casting temperature is made not established;
# `half_wave_amps` is a current drawn on one half of each cycle only, in phase
# with the supply, whenever the contact is closed; `offset_amps` is a constant
# the current channel's codes carry, whatever the contact or the loads do, and
# is not a current the supply carries.
CHIP_FAULT_SILENT = 1
CHIP_FAULT_FROZEN = 2
CHIP_FAULT_CLIPPED = 4


class Effect(object):
    def __init__(self, element=None, contact_open=False, contact_welded=False,
                 shorted=None, standing_amps=0.0, bypass_amps=0.0, slow_close=False, chip_fault=0,
                 zero_cross_lost=False, casting_unestablished=None, half_wave_amps=0.0,
                 offset_amps=0.0, zero_cross_level=None):
        self.element = element
        self.contact_open = contact_open
        self.contact_welded = contact_welded
        self.shorted = shorted
        self.standing_amps = standing_amps
        self.bypass_amps = bypass_amps
        self.slow_close = slow_close
        self.chip_fault = chip_fault
        self.zero_cross_lost = zero_cross_lost
        self.casting_unestablished = casting_unestablished
        self.half_wave_amps = half_wave_amps
        self.offset_amps = offset_amps
        self.zero_cross_level = zero_cross_level


# What a pump whose switch has failed closed and a valve whose contact is stuck
# draw from the supply at 230 V, root-mean-square: the estimates the load-power
# decision records, about 460 mA for the pump and about 190 mA for a valve coil.
PUMP_SHORTED_AMPS = 0.46
VALVE_STUCK_AMPS = 0.19
# The lowest current, root-mean-square, the heater chain's design records say a
# partly failed varistor path passes, which it conducts on one half of a cycle.
CHAIN_PARTLY_FAILED_AMPS = 2.7
# A leak and a valve drawing below its stated current, and a draw either side of
# the 50 mA trip; and the offset an uncalibrated current channel may carry.
LEAK_AMPS = 2.0
VALVE_WEAK_AMPS = 0.17
ABOVE_TRIP_AMPS = 0.06
BELOW_TRIP_AMPS = 0.04
CURRENT_OFFSET_AMPS = 0.33


INJECTIONS = {
    "coffee-heater-open": Effect(element=COFFEE),
    "steam-heater-open": Effect(element=STEAM),
    "load-power-will-not-make": Effect(contact_open=True),
    "load-power-contact-welded": Effect(contact_welded=True),
    "coffee-heater-switch-shorted": Effect(shorted=COFFEE),
    "steam-heater-switch-shorted": Effect(shorted=STEAM),
    "pump-switch-shorted": Effect(standing_amps=PUMP_SHORTED_AMPS),
    "valve-contact-stuck": Effect(standing_amps=VALVE_STUCK_AMPS),
    "heater-chain-partly-failed": Effect(half_wave_amps=CHAIN_PARTLY_FAILED_AMPS),
    "load-leak": Effect(standing_amps=LEAK_AMPS),
    "valve-drawing-weakly": Effect(standing_amps=VALVE_WEAK_AMPS),
    "load-draw-above-trip": Effect(standing_amps=ABOVE_TRIP_AMPS),
    "load-draw-below-trip": Effect(standing_amps=BELOW_TRIP_AMPS),
    "load-bypass-draw": Effect(bypass_amps=ABOVE_TRIP_AMPS),
    "load-bypass-draw-below-trip": Effect(bypass_amps=BELOW_TRIP_AMPS),
    "mains-current-offset": Effect(offset_amps=CURRENT_OFFSET_AMPS),
    "load-power-slow-to-close": Effect(slow_close=True),
    "mains-current-reading-absent": Effect(chip_fault=CHIP_FAULT_SILENT),
    "mains-current-reading-stuck": Effect(chip_fault=CHIP_FAULT_FROZEN),
    "mains-current-reading-out-of-range": Effect(chip_fault=CHIP_FAULT_CLIPPED),
    "zero-crossing-reference-lost": Effect(zero_cross_lost=True),
    "zero-crossing-reference-held-high": Effect(zero_cross_level=True),
    "zero-crossing-reference-held-low": Effect(zero_cross_level=False),
    "coffee-casting-temperature-not-established": Effect(casting_unestablished=COFFEE),
    "steam-casting-temperature-not-established": Effect(casting_unestablished=STEAM),
}

LOW_PHASE_MIN_US = 150
HIGH_PHASE_MIN_US = 50
# The relay's rated operate time, 15 ms at most (parts-specification.yaml).
OPERATE_US = 15000
# How long a contact injected slow to close takes, unless the harness sets
# another: from the first edge, after the post-close reading of a switch-on and
# before its confirming pulse ends.
SLOW_OPERATE_US = 350000
# From the last rising edge to the contact opening. The main board's circuit
# proof holds the interlock's removal to at most 100 ms; this stands inside it.
HOLD_US = 80000
# Why the contact last opened.
OPENED_BY_PROOF_OF_LIFE = "proof-of-life-release"
OPENED_BY_INJECTION = "held-open-injection"
OPENED_BY_MAINS_OFF = "mains-off"
# The zero-crossing signal falls this long after the true crossing, inside the
# 0.07 to 0.76 ms the main board's circuit proof gives its front end, and rises
# this long before the next.
FALL_AFTER_US = 200
RISE_BEFORE_US = 250
# Where the supply's sine stands at time zero, in radians.
PHASE = 1.3


class MainsPlant(object):
    """The supply, contact and elements. `amps` is each element's current at
    the supply, root-mean-square; `standing_amps` what is drawn whatever is
    switched."""

    def __init__(self, hertz, volts, standing_amps, amps, codes_per_volt=1.0,
                 codes_per_amp=1.0):
        self.hertz = float(hertz)
        self.volts = float(volts)
        self.standing_amps = float(standing_amps)
        self.amps = tuple(amps)
        self.codes_per_volt = codes_per_volt
        self.codes_per_amp = codes_per_amp
        self._radians_per_us = 2.0 * math.pi * self.hertz / 1000000.0
        self.drive = lambda element: False
        self.zero_cross = lambda level: None
        self.injected = set()
        self.slow_operate_us = SLOW_OPERATE_US
        # When the contact last closed.
        self.closed_us = None
        # Whether the supply is connected: with it removed nothing is drawn,
        # nothing heats and there are no zero crossings.
        self.mains = True

        self.contact_closed = False
        # When the contact last opened, and why.
        self.opened_us = None
        self.opened_by = None
        self.last_edge_us = None
        self.longest_gap_us = 0
        # The shortest phases the output has shown, refreshing or not.
        self.shortest_high_us = None
        self.shortest_low_us = None
        self._run_since = None
        self._edges = 0
        self._level = False
        self._rose_us = None
        self._fell_us = None
        self._high_us = None

        self.conducting = [False, False]
        # Each element's conducting stretches, as [start_us, half-cycles].
        self.stretches = [[], []]
        self._half = None
        self._zero_level = None

    # --- the contact ------------------------------------------------------

    def update(self, now_us):
        """Bring the contact up to `now_us`."""
        if self.holds_contact_welded():
            self.contact_closed = True
            return
        if self._run_since is None:
            return
        if self.contact_closed and self.holds_contact_open():
            self.contact_closed = False
            self._record_opening(now_us, OPENED_BY_INJECTION)
            self.conducting = [False, False]
        if now_us - self.last_edge_us >= HOLD_US:
            if self.contact_closed:
                self.contact_closed = False
                self._record_opening(self.last_edge_us + HOLD_US, OPENED_BY_PROOF_OF_LIFE)
                self.conducting = [False, False]
            self._run_since = None
        elif (not self.contact_closed and self._edges >= 2
              and not self.holds_contact_open()
              and now_us - self._run_since >= self.operate_us()):
            self.contact_closed = True
            self.closed_us = now_us

    def _record_opening(self, opened_us, cause):
        self.opened_us = opened_us
        self.opened_by = cause

    def operate_us(self):
        slow = any(INJECTIONS[name].slow_close for name in self.injected)
        return self.slow_operate_us if slow else OPERATE_US

    def proof_of_life(self, level, now_us):
        """The proof-of-life output is `level` from `now_us`."""
        self.update(now_us)
        if bool(level) == self._level:
            return
        self._level = bool(level)
        if not level:
            self._high_us = now_us - self._rose_us
            if self.shortest_high_us is None or self._high_us < self.shortest_high_us:
                self.shortest_high_us = self._high_us
            self._fell_us = now_us
            return
        if self._fell_us is not None:
            low = now_us - self._fell_us
            if self.shortest_low_us is None or low < self.shortest_low_us:
                self.shortest_low_us = low
        low_enough = self._fell_us is None or now_us - self._fell_us >= LOW_PHASE_MIN_US
        high_enough = self._high_us is None or self._high_us >= HIGH_PHASE_MIN_US
        self._rose_us = now_us
        if not (low_enough and high_enough):
            return
        if self._run_since is None:
            self._run_since = now_us
            self._edges = 0
            self.longest_gap_us = 0
        else:
            self.longest_gap_us = max(self.longest_gap_us, now_us - self.last_edge_us)
        self._edges += 1
        self.last_edge_us = now_us

    # --- the elements -----------------------------------------------------

    def inject(self, name, now_us=None):
        """The injection takes effect at `now_us`."""
        effect = INJECTIONS[name]
        if now_us is not None:
            # What fell due before the injection happened without it; what
            # falls due at the same moment is left to the injection.
            self.update(now_us - 1)
        if effect.zero_cross_level is not None:
            # The last held level wins, over an earlier one and over the lost
            # reference, so clearing it lets the input follow the supply again.
            self.injected -= {other for other in self.injected
                              if INJECTIONS[other].zero_cross_lost
                              or INJECTIONS[other].zero_cross_level is not None}
        self.injected.add(name)
        if effect.element is not None:
            self.conducting[effect.element] = False
        if effect.contact_welded:
            self.contact_closed = True

    def clear(self, name):
        if name not in INJECTIONS:
            raise KeyError(name)
        stood = name in self.injected
        self.injected.discard(name)
        if INJECTIONS[name].contact_welded and not self.holds_contact_welded():
            # The contact follows the proof-of-life output again from here. The
            # harness opened it, which is no recorded opening, and no earlier
            # cause may be read as this one's.
            if stood or self.contact_closed:
                self._record_opening(None, None)
            self.contact_closed = False

    def mains_off(self, now_us):
        """The supply is removed at `now_us`: the proof-of-life output is gone
        with the controller, and the contact stays closed only if welded."""
        was_closed = self.contact_closed
        # A release that fell due before now had opened the contact already.
        released = (self._run_since is not None
                    and now_us - self.last_edge_us > HOLD_US)
        self.proof_of_life(False, now_us)
        self.mains = False
        self.conducting = [False, False]
        self._run_since = None
        self._half = None
        self._zero_level = None
        self.contact_closed = self.holds_contact_welded()
        if was_closed and not self.contact_closed and not released:
            self._record_opening(now_us, OPENED_BY_MAINS_OFF)

    def mains_on(self):
        self.mains = True

    def is_open(self, element):
        return any(INJECTIONS[name].element == element for name in self.injected)

    def holds_contact_open(self):
        """Whether an injection keeps the contact from closing, edges or not."""
        return any(INJECTIONS[name].contact_open for name in self.injected)

    def holds_contact_welded(self):
        """Whether an injection keeps the contact closed, edges or not."""
        return any(INJECTIONS[name].contact_welded for name in self.injected)

    def is_shorted(self, element):
        """Whether the element's switch has failed closed."""
        return any(INJECTIONS[name].shorted == element for name in self.injected)

    def chip_fault_bits(self):
        """The mains chip faults the injections hold, as spi3.py's fault bits."""
        bits = 0
        for name in self.injected:
            bits |= INJECTIONS[name].chip_fault
        return bits

    def zero_cross_lost(self):
        """Whether an injection has stopped the zero-crossing edges."""
        return any(INJECTIONS[name].zero_cross_lost for name in self.injected)

    def held_zero_cross_level(self):
        """The level an injection holds the zero-crossing input at, or None."""
        for name in self.injected:
            if INJECTIONS[name].zero_cross_level is not None:
                return INJECTIONS[name].zero_cross_level
        return None

    def casting_unestablished(self, element):
        """Whether an injection makes the element's casting temperature not
        established."""
        return any(INJECTIONS[name].casting_unestablished == element
                   for name in self.injected)

    def failed_closed_amps(self):
        """What the loads whose switch has failed closed draw while the contact
        is closed, apart from the elements."""
        return sum(INJECTIONS[name].standing_amps for name in self.injected)

    def bypass_amps(self):
        """What is drawn from the supply whatever the contact's state."""
        return sum(INJECTIONS[name].bypass_amps for name in self.injected)

    def heats(self, element):
        """Whether a driven element heats its casting."""
        return self.mains and self.contact_closed and not self.is_open(element)

    def half_wave_amps(self):
        """The root-mean-square of what is drawn on one half of each cycle while
        the contact is closed."""
        return sum(INJECTIONS[name].half_wave_amps for name in self.injected)

    def offset_amps(self):
        """The constant the current channel's codes carry."""
        return sum(INJECTIONS[name].offset_amps for name in self.injected)

    def element_amps(self, element):
        return self.amps[element] if self.conducting[element] else 0.0

    def current_amps(self):
        """The aggregate neutral current, root-mean-square."""
        if not self.mains:
            return 0.0
        sine = self._sine_amps()
        half = self.half_wave_amps() if self.contact_closed else 0.0
        if not half:
            return sine
        # The half-wave current is in phase with the rest on the half it flows
        # in, so the two do not add as unrelated currents would.
        return math.sqrt(sine * sine + half * half + math.sqrt(2.0) * sine * half)

    def _sine_amps(self):
        """What is drawn on both halves of each cycle, root-mean-square."""
        failed = self.failed_closed_amps() if self.contact_closed else 0.0
        return (self.standing_amps + failed + self.bypass_amps() + self.element_amps(COFFEE)
                + self.element_amps(STEAM))

    # --- the supply, advanced sample by sample ----------------------------

    def sample(self, now_us):
        """Advance to `now_us`; the current and voltage channels' codes."""
        self.update(now_us)
        if not self.mains:
            return (0, 0)
        angle = self._radians_per_us * now_us + PHASE
        half = int(angle // math.pi)
        since = (angle - half * math.pi) / self._radians_per_us
        until = math.pi / self._radians_per_us - since
        if self._half is not None and half != self._half:
            self._switch(now_us - since)
        self._half = half
        level = since < FALL_AFTER_US or until <= RISE_BEFORE_US
        # A held level takes the signal's place. With the edges lost the pin
        # stays where it was, and the level is not taken as seen, so the first
        # edge after the injection is cleared comes when the signal next changes.
        held = self.held_zero_cross_level()
        if held is not None:
            level = held
        if level != self._zero_level and (held is not None or not self.zero_cross_lost()):
            self._zero_level = level
            self.zero_cross(level)
        wave = math.sqrt(2.0) * math.sin(angle)
        current = self._sine_amps() * wave + self.offset_amps()
        if self.contact_closed and wave > 0.0:
            # A half-wave current of root-mean-square I peaks at 2 I.
            current += math.sqrt(2.0) * self.half_wave_amps() * wave
        return (int(round(current * self.codes_per_amp)),
                int(round(self.volts * wave * self.codes_per_volt)))

    def _switch(self, crossing_us):
        for element in (COFFEE, STEAM):
            conducts = ((bool(self.drive(element)) or self.is_shorted(element))
                        and self.heats(element))
            if conducts:
                if not self.conducting[element]:
                    self.stretches[element].append([int(crossing_us), 0])
                self.stretches[element][-1][1] += 1
            self.conducting[element] = conducts


_attached = None


def attach(plant):
    global _attached
    _attached = plant
    return plant


def attached():
    return _attached
