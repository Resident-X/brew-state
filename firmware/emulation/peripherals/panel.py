# The operator panel's lines as the replacement main board wires them, and what
# they show.
#
# Two ports carry them (GPIOB: the anode gate and the buzzer; GPIOE: the five key
# lines and the low-water drive), and what one port reads depends on what the
# other drives, so their register state is held here, in a plain module both port
# models import, on the terms plant_bridge.py is shared by the converter and the
# timer. gpiob.py and gpioe.py are the two PythonPeripheral scripts. This module
# also imports under the host's Python, so the decoding is tested without an
# emulator.
#
# The levels are the board's operator panel and indicators sheet's:
#
#   * a key line is pulled up, so a released key reads high -- to an input, an
#     output not driving it or a pin given to a timer: as on the part, only a pin
#     left analogue (as every port E pin is at reset) has its input buffer off
#     and reads low;
#   * a pressed key reads low only while the shared anode rail is off, and high
#     while it is on, the pessimistic choice for a line the board leaves between
#     levels;
#   * a key's indicator is lit by driving that line low, the low-water indicator
#     by driving its line high;
#   * the rail is on while the anode gate line is driven high as a plain output;
#   * the buzzer sounds while its line is driven high.
#
# "Driven" is a pin in general-purpose output mode: a pin in alternate-function
# mode (a timer's) drives nothing here, and an open-drain output drives low only.
#
# Every state a pin can be in is the result of a register write, so the signals
# are evaluated at every write and a combination that held for any length of time
# is seen. What is reported is whether each combination held at some point in the
# last window of WINDOW_US, so a rail or a buzzer driven as a waveform reads as
# one lit or sounding period, not one change per edge.
#
# Register offsets are those of the STM32H743's GPIO ports.

MODER = 0x00
OTYPER = 0x04
IDR = 0x10
ODR = 0x14
BSRR = 0x18

PINS = 16

# The port's reset values that are not zero: B comes out of reset with its debug
# pins in alternate function and every other pin analogue, E all analogue.
MODER_RESET = {"B": 0xFFFFFEBF, "E": 0xFFFFFFFF}

# The ports these lines are modelled on.
PORTS = tuple(sorted(MODER_RESET))

MODE_OUTPUT = 1
MODE_ANALOGUE = 3

# The decode window, in microseconds: at most ten milliseconds, and far under the
# 125 ms half-period of the fastest declared flash.
WINDOW_US = 10000

LOW_WATER = "LOW_WATER"
BUZZER = "BUZZER"


class Panel(object):
    """The two ports' registers, the keys held, and what the pins show."""

    def __init__(self, window_us=WINDOW_US):
        self.window_us = window_us
        self.registers = {}
        self.keys = {}       # name -> (port, pin)
        self.signals = {}    # signal name -> (port, pin, level driven)
        self.rail = None     # (port, pin)
        self.held = set()
        self.external = {}   # (port, pin) -> level a line is held at from outside
        self.listener = None
        self._driven = {}    # signal -> the condition holds now
        self._ended = {}     # signal -> when it last stopped holding
        self._shown = {}     # signal -> as last decoded

    def configure(self, keys, low_water, anode, buzzer):
        """Wire the panel: `keys` is {name: (port, pin)}, the others (port, pin)."""
        self.keys = dict(keys)
        self.rail = tuple(anode)
        self.signals = dict((name, (pin[0], pin[1], 0)) for name, pin in self.keys.items())
        self.signals[LOW_WATER] = (low_water[0], low_water[1], 1)
        self.signals[BUZZER] = (buzzer[0], buzzer[1], 1)
        self._driven = dict((name, False) for name in self.signals)
        self._ended = {}
        self._shown = dict(self._driven)

    # --- registers -------------------------------------------------------

    def _register(self, port, offset):
        default = MODER_RESET.get(port, 0) if offset == MODER else 0
        return self.registers.get((port, offset), default)

    def _mode(self, port, pin):
        return (self._register(port, MODER) >> (2 * pin)) & 3

    def _drives(self, port, pin, level):
        if self._mode(port, pin) != MODE_OUTPUT:
            return False
        if ((self._register(port, ODR) >> pin) & 1) != level:
            return False
        return not (level == 1 and (self._register(port, OTYPER) >> pin) & 1)

    def rail_on(self):
        return self.rail is not None and self._drives(self.rail[0], self.rail[1], 1)

    def input_data(self, port):
        """What the port's input data register reads: the level on each line."""
        value = 0
        key_pins = dict((pin, name) for name, (p, pin) in self.keys.items() if p == port)
        for pin in range(PINS):
            if self._drives(port, pin, 0):
                continue
            if self._drives(port, pin, 1):
                level = 1
            elif pin in key_pins and self._mode(port, pin) != MODE_ANALOGUE:
                level = 0 if key_pins[pin] in self.held and not self.rail_on() else 1
            elif (port, pin) in self.external and self._mode(port, pin) != MODE_ANALOGUE:
                level = self.external[(port, pin)]
            else:
                level = 0
            value |= level << pin
        return value

    def read(self, port, offset):
        if offset == IDR:
            return self.input_data(port)
        if offset == BSRR:
            return 0
        return self._register(port, offset)

    def write(self, port, offset, value, now_us):
        if offset == IDR:
            return
        self.poll(now_us)
        if offset == BSRR:
            output = self._register(port, ODR)
            output = (output & ~((value >> 16) & 0xFFFF)) | (value & 0xFFFF)
            self.registers[(port, ODR)] = output & 0xFFFF
        else:
            self.registers[(port, offset)] = value
        self._evaluate(now_us)
        self.poll(now_us)

    # --- keys ------------------------------------------------------------

    def press(self, name):
        if name not in self.keys:
            raise KeyError(name)
        self.held.add(name)

    def release(self, name):
        if name not in self.keys:
            raise KeyError(name)
        self.held.discard(name)

    def drive_line(self, port, pin, level):
        """Hold a line that is no key's at a level from outside the controller."""
        self.external[(port, pin)] = 1 if level else 0

    # --- decoding --------------------------------------------------------

    def _evaluate(self, now_us):
        rail = self.rail_on()
        for name, (port, pin, level) in self.signals.items():
            holds = self._drives(port, pin, level) and (name == BUZZER or rail)
            if self._driven[name] and not holds:
                self._ended[name] = now_us
            self._driven[name] = holds

    def shows(self, name, now_us):
        """Whether the signal held at some point in the window ending now."""
        if self._driven.get(name):
            return True
        ended = self._ended.get(name)
        return ended is not None and now_us - ended < self.window_us

    def decoded(self):
        """{signal: shown} as of the last evaluation or poll."""
        return dict(self._shown)

    def poll(self, now_us):
        """Bring the decoded state up to `now_us`, telling the listener of every
        change with the time it happened, oldest first."""
        changes = []
        for name in self.signals:
            shown = self.shows(name, now_us)
            if shown == self._shown[name]:
                continue
            at = now_us if shown else min(now_us, self._ended[name] + self.window_us)
            changes.append((at, name, shown))
        changes.sort()
        index = 0
        while index < len(changes):
            at = changes[index][0]
            while index < len(changes) and changes[index][0] == at:
                self._shown[changes[index][1]] = changes[index][2]
                index += 1
            if self.listener is not None:
                self.listener(at, self.decoded())


_panel = None


def get():
    global _panel
    if _panel is None:
        _panel = Panel()
    return _panel
