# What the emulator is told to do with the artefact once it has loaded it.
#
# It runs inside Renode's own interpreter, so it can reach the emulated core's
# registers and the peripheral models' state directly. Every line it prints
# beginning "EMU " is a finding; the runner outside reads them and is the thing
# that decides whether they are the right findings. Nothing is asserted here --
# an observer that also judges can quietly stop observing the awkward cases.
#
# The artefact is executed, not interpreted. The core is brought from reset
# through the image's own startup code, and every call below enters the compiled
# artefact at a symbol the target build produced, with the arguments in the
# registers the procedure call standard puts them in, and returns to an address
# in tightly-coupled data memory that the artefact never branches to of its own accord.
# Reaching a channel therefore means the artefact's own instructions reached it.


from Antmicro.Renode.Peripherals.CPU import RegisterValue

machine = monitor.Machine
bus = machine.SystemBus
cpu = machine["sysbus.cpu"]

# Data tightly-coupled memory, which this firmware's linker script leaves empty. The
# trap is where a called function is told to return to; the scratch is where a
# function returning a structure is told to put it.
CALL_TRAP = 0x20000100
CALL_SCRATCH = 0x20000200

# The flash whose loaded contents are reported back, so that what ran can be
# compared against the artefact on disk rather than taken on trust. How far the
# artefact reaches is IMAGE_LENGTH, which the emulator script defines.
IMAGE_BASE = 0x08000000

ADC1_BASE = 0x40022000
ADC1_INJECT = ADC1_BASE + 0xF0
ADC1_CONVERSIONS = ADC1_BASE + 0xE0

# The serial port the mains measurement chip is on; the runner names the chip's
# pins to the port's model through its windows.
SPI3_BASE = 0x40003C00
TIM1_BASE = 0x40010000
TIM1_CCR1 = TIM1_BASE + 0x34
TIM1_WRITES = TIM1_BASE + 0x100

GPIOD_BASE = 0x58020C00
GPIOD_ODR = GPIOD_BASE + 0x14
GPIOD_WRITES = GPIOD_BASE + 0x100
GPIO_PINS = 16

# How many channels of each kind the seam declares. This script runs inside the
# emulator's own interpreter and cannot read the headers, so the numbers are
# written here -- and the suite outside asserts them against the enumerations in
# hw_interface.h and machine_actuation.h, so a channel added to either without a
# line here is a failure rather than a channel the run quietly skips.
SENSOR_CHANNEL_COUNT = 8
OUTPUT_CHANNEL_COUNT = 4
CONVERTER_INPUTS = 4

# The modelled timer's compare channels. Which output channel each one backs,
# and which output channel is a plain output on which pin, is not written here:
# this script reports the whole modelled state of the timer and the port, and
# the suite outside reads each channel's own part of it through the seam's
# output line table.
COMPARE_CHANNELS = 4

# The output channel driven at no level, the least level and full scale to show
# a plain output's pin is on for any level but none. The suite holds it to being
# a plain output in the seam's table.
PLAIN_OUTPUT_CHANNEL = 0
PLAIN_OUTPUT_LEVELS = [0, 1, 1000]

# The channel driven into reporting a failed sample, and the conversion result
# its input is put into to do it. Sensor channel n is read through converter
# input n, so the one number selects both.
#
# A count above the converter's own full scale is a sample that came back and
# cannot be trusted, which is the seam's failed reading rather than its absent
# one -- an input is fitted and did answer; the answer is unusable. It is the
# failure this run produces. A conversion that never completes is the other, which
# the converter check beside this run drives, with the core running freely so the
# seam's wait against the tick ends.
FAILING_SENSOR_CHANNEL = 0

# Long enough after one read of a channel that the seam samples it again.
REPEAT_INTERVAL_PASSED_MS = 10

# Long enough after the start that the mains measurement chip, given no samples
# in this run, is past its start allowance: its two channels then read failed as
# overdue, whatever time the start itself happened to take.
MAINS_START_ALLOWANCE_PASSED_MS = 1000
UNUSABLE_COUNTS = 65536

# The largest figure the converter's 16-bit data can hold.
FULL_SCALE_COUNTS = UNUSABLE_COUNTS - 1

# One step budget for every call. It is far above what any of these functions
# takes and is here so that a call that never returns is reported as such
# rather than hanging the run. hw_stm32_init is the dearest call: it reads the
# four fault-log sectors before any interrupt is enabled, 6,105,390
# instructions on the target build, so the budget is four times that, rounded up.
STEP_BUDGET = 25000000


def fnv1a64(data):
    digest = 0xCBF29CE484222325
    for byte in data:
        digest = ((digest ^ (byte & 0xFF)) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return digest


def call(name, args):
    return call_at(bus.GetSymbolAddress(name), name, args)


def call_at(address, name, args):
    for index in range(len(args)):
        cpu.SetRegister(index, RegisterValue.Create(args[index], 32))
    cpu.LR = RegisterValue.Create(CALL_TRAP | 1, 32)
    cpu.PC = RegisterValue.Create(address, 32)
    taken = 0
    while cpu.PC.RawValue != CALL_TRAP and taken < STEP_BUDGET:
        cpu.Step(1)
        taken += 1
    if cpu.PC.RawValue != CALL_TRAP:
        raise Exception("%s did not return within %d instructions" % (name, STEP_BUDGET))
    return cpu.GetRegister(0).RawValue


# What a reading's calibration word is set to before each read, so a read that
# left it alone is not taken for one that reported "not applicable".
CALIBRATION_UNWRITTEN = 0xA5A5A5A5


def read_sensor(channel):
    """The status and figure the seam reports for one channel."""
    status, value, _ = read_sensor_marked(channel)
    return status, value


def read_sensor_marked(channel):
    """The status, figure and calibration state the seam reports for one channel."""
    bus.WriteDoubleWord(CALL_SCRATCH, 0)
    bus.WriteDoubleWord(CALL_SCRATCH + 4, 0)
    bus.WriteDoubleWord(CALL_SCRATCH + 8, CALIBRATION_UNWRITTEN)
    call("hw_sensor_read", [CALL_SCRATCH, channel])
    status = bus.ReadDoubleWord(CALL_SCRATCH)
    value = bus.ReadDoubleWord(CALL_SCRATCH + 4)
    if value >= 0x80000000:
        value -= 0x100000000
    # The calibration state is a byte-wide enumeration on the target; the rest of
    # its word is padding the copy may fill with anything.
    return status, value, bus.ReadDoubleWord(CALL_SCRATCH + 8) & 0xFF


def advance_tick(milliseconds):
    """Let the seam's millisecond counter pass an interval without the core
    running through it."""
    address = bus.GetSymbolAddress("uwTick")
    bus.WriteDoubleWord(address, bus.ReadDoubleWord(address) + milliseconds)


def read_sensor_later(channel):
    """The channel read again once its repeat interval has passed."""
    advance_tick(REPEAT_INTERVAL_PASSED_MS)
    return read_sensor(channel)


def compare_values():
    return [bus.ReadDoubleWord(TIM1_CCR1 + 4 * i) for i in range(COMPARE_CHANNELS)]


def compare_writes():
    return [bus.ReadDoubleWord(TIM1_WRITES + 4 * i) for i in range(COMPARE_CHANNELS)]


def pin_writes():
    return [bus.ReadDoubleWord(GPIOD_WRITES + 4 * i) for i in range(GPIO_PINS)]


def report_outputs(label, level, accepted):
    print("EMU output %s %d %d %s %s %d %s" % (
        label, level, accepted,
        ",".join([str(v) for v in compare_values()]),
        ",".join([str(v) for v in compare_writes()]),
        bus.ReadDoubleWord(GPIOD_ODR),
        ",".join([str(v) for v in pin_writes()])))


# The image as the emulator holds it, before a single instruction has run.
print("EMU image %d %d %d" % (
    IMAGE_BASE, IMAGE_LENGTH, fnv1a64(bus.ReadBytes(IMAGE_BASE, IMAGE_LENGTH))))

# The conversion result each converter input hands back. Distinct, so that a
# channel reading the wrong input reports another channel's figure rather than
# the same figure by coincidence.
INJECTED = [1234, 2345, 3456, 500]
for index in range(CONVERTER_INPUTS):
    bus.WriteDoubleWord(ADC1_INJECT + 4 * index, INJECTED[index])
    print("EMU injected %d %d" % (index, INJECTED[index]))

main_address = bus.GetSymbolAddress("main")
machine.Start()
machine.Pause()
startup_steps = 0
while cpu.PC.RawValue != main_address and startup_steps < STEP_BUDGET:
    cpu.Step(1)
    startup_steps += 1
if cpu.PC.RawValue != main_address:
    raise Exception("the artefact's startup code did not reach main")
print("EMU startup %d" % startup_steps)

print("EMU init %d" % call("hw_stm32_init", []))
report_outputs("after-init", 0, 1)

# Every sensor channel the seam declares, including the ones this board wires no
# converter input to, and one past the end of the set.
advance_tick(MAINS_START_ALLOWANCE_PASSED_MS)
for channel in range(SENSOR_CHANNEL_COUNT + 1):
    status, value, calibration = read_sensor_marked(channel)
    print("EMU sensor %d %d %d %d" % (channel, status, value, calibration))

for index in range(CONVERTER_INPUTS):
    print("EMU conversions %d %d" % (index, bus.ReadDoubleWord(ADC1_CONVERSIONS + 4 * index)))

# The third reading status: a channel that is fitted, was sampled, and whose
# sample cannot be trusted. One input is put into handing back a count outside
# the converter's scale, and the channel behind it is read again. It happens
# after the counts above are reported so that the extra conversion it starts is
# not mistaken for a channel sampled twice, and the input is put back afterwards
# -- read once more, so that the failure is shown to have been this model's
# doing rather than something broken about the channel.
bus.WriteDoubleWord(ADC1_INJECT + 4 * FAILING_SENSOR_CHANNEL, UNUSABLE_COUNTS)
advance_tick(REPEAT_INTERVAL_PASSED_MS)
status, value, calibration = read_sensor_marked(FAILING_SENSOR_CHANNEL)
print("EMU failed %d %d %d %d" % (FAILING_SENSOR_CHANNEL, status, value, calibration))
bus.WriteDoubleWord(ADC1_INJECT + 4 * FAILING_SENSOR_CHANNEL, INJECTED[FAILING_SENSOR_CHANNEL])
status, value = read_sensor_later(FAILING_SENSOR_CHANNEL)
print("EMU restored %d %d %d" % (FAILING_SENSOR_CHANNEL, status, value))

# The converter's whole range: the largest figure a 16-bit conversion can
# produce is a trustworthy reading of the seam's full scale, one count below the
# first figure that is not.
bus.WriteDoubleWord(ADC1_INJECT + 4 * FAILING_SENSOR_CHANNEL, FULL_SCALE_COUNTS)
status, value = read_sensor_later(FAILING_SENSOR_CHANNEL)
print("EMU full_scale %d %d %d" % (FAILING_SENSOR_CHANNEL, status, value))
bus.WriteDoubleWord(ADC1_INJECT + 4 * FAILING_SENSOR_CHANNEL, INJECTED[FAILING_SENSOR_CHANNEL])

# Every output channel the seam declares, one at a time, each at a level no
# other channel is given, with the whole modelled compare state reported after
# each command.
LEVELS = [137, 429, 651, 908]
for channel in range(OUTPUT_CHANNEL_COUNT):
    accepted = call("hw_output_set", [channel, LEVELS[channel]])
    report_outputs(str(channel), LEVELS[channel], accepted)

# A channel past the end of the set, and a level past full scale. Both are
# refusals the seam promises, and a refusal that moved an output would be a
# command reaching a channel nobody addressed.
print("EMU refusal channel %d" % call("hw_output_set", [OUTPUT_CHANNEL_COUNT, 500]))
report_outputs("after-refused-channel", 500, 0)
print("EMU refusal level %d" % call("hw_output_set", [0, 1001]))
report_outputs("after-refused-level", 1001, 0)

# SOL-STM32-INTERRUPT-VECTORS-DEFINED. Whether SysTick_Handler calls
# HAL_IncTick, read directly rather than inferred from some other HAL
# timeout's behaviour: the modelled ADC completes every conversion it is
# asked for, so hw_sensor_read's own poll never actually waits on the tick,
# and a check that leaned on it would not be evidence about SysTick at all.
TICK_STEP_BUDGET = 5000000

tick_before = call("HAL_GetTick", [])
taken = 0
while call("HAL_GetTick", []) == tick_before and taken < TICK_STEP_BUDGET:
    cpu.Step(1)
    taken += 1
    # An interrupt taken in that step is run to its return before the image is
    # called again: a call made from inside a handler would leave the handler
    # active for good, and with it every interrupt of its priority or below --
    # the tick's own among them.
    while cpu.PC.RawValue not in (CALL_TRAP, CALL_TRAP + 2) and taken < TICK_STEP_BUDGET:
        cpu.Step(1)
        taken += 1
tick_after = call("HAL_GetTick", [])
print("EMU tick %d %d %d" % (tick_before, tick_after, taken))

# A plain output at no level, at the least level and at full scale: its pin is
# off at zero and on for any level above it. Commanded after the tick is read,
# so the tick's wait above runs as it did before these commands existed: the
# wait single-steps the core between calls, and a SysTick taken during such a
# step rather than inside a call is left unfinished by the next call.
for level in PLAIN_OUTPUT_LEVELS:
    accepted = call("hw_output_set", [PLAIN_OUTPUT_CHANNEL, level])
    report_outputs("plain-%d" % level, level, accepted)

# Every vector this build does not otherwise give a purposeful handler is
# wired to a shared trap that records itself before halting, rather than left
# on the vendor startup file's silent Default_Handler. WWDG's is exercised
# here because nothing in this seam ever enables or services it, so pending it
# through the NVIC directly is a command reaching a vector by no route this
# firmware would ever take on its own.
NVIC_BASE = 0xE000E000
NVIC_ISER0 = NVIC_BASE + 0x100
NVIC_ISPR0 = NVIC_BASE + 0x200
WWDG_IRQ_NUMBER = 0
FAULT_STEP_BUDGET = 2000000

marker_address = bus.GetSymbolAddress("hw_stm32_unhandled_vector_marker")
print("EMU fault-marker-before %d" % bus.ReadDoubleWord(marker_address))

bus.WriteDoubleWord(NVIC_ISER0, 1 << WWDG_IRQ_NUMBER)
bus.WriteDoubleWord(NVIC_ISPR0, 1 << WWDG_IRQ_NUMBER)
taken = 0
while bus.ReadDoubleWord(marker_address) == 0 and taken < FAULT_STEP_BUDGET:
    cpu.Step(1)
    taken += 1
print("EMU fault-marker-after %d %d" % (bus.ReadDoubleWord(marker_address), taken))

# The vendor's own silent default -- the loop every vector fell into before
# this solution -- is linked as a strong symbol and cannot be shadowed by
# redefining its name; it can only be left unreferenced by overriding every
# alias that pointed at it. If any vector still pointed there, the linker
# would keep the symbol live. Its absence from the linked image is therefore
# evidence about every vector at once, not just the one exercised above.
try:
    bus.GetSymbolAddress("Default_Handler")
    default_handler_present = 1
except Exception:
    default_handler_present = 0
print("EMU default-handler-present %d" % default_handler_present)

print("EMU done")
