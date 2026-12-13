# The emulation tier

The target build writes an artefact. This directory runs that artefact — the
file itself, not a rebuild of it and not a re-expression of what it does — on an
emulated STM32H743, the controller the machine is built on, against models of the
peripherals the hardware seam drives, and asks four questions of it that no test
above the seam can reach. The first two are about addressing:

- does every sensor channel the seam declares have a peripheral behind it, and
  does each one read its own converter input rather than a neighbour's?
- does every output channel the seam declares reach an output of its own — a
  timer compare register for a pump, a port pin for a heater, which is a plain
  output on for any level above zero — so that no two commands land on the same
  output and none lands on nothing?

The second of those is the reason the tier exists. A comparison between a
control law and a plant model is taken above the addressing, so both sides of it
agree about a channel that was commanded and a channel that was written — even
when those are two different channels. Only something that watches the registers
can tell them apart.

The third is answered by the closed-loop run described below: does the
artefact's own control law, actuating and sensing through those same two models,
actually close the loop with the plant model those channels are addressed
against — not merely address it correctly, but move it, and read back what
moving it produced.

The fourth is answered by the side-by-side run, which puts the same commanded
draw through that loop and through the host tier's own loop: do the two plant
models compute the same numbers? The two tiers share the model's source but not
a build of it, and reach it by different routes — a direct call on one side, a
round trip through these register models on the other — so a shared source file
rules out a re-expression of the equations and says nothing about whether the two
agree.

## Running it

```
task fw:emulate:provision    # once per checkout, and again when the pins change
task fw:emulate
```

`fw:emulate` builds the target environment, hands the emulator the artefact that
build wrote, exercises every channel, runs the closed-loop check, and asserts
both. It is also part of `task fw:verify`, the complete verification run
nightly against main, which runs every unit unconditionally and checks every
unit's declaration of what it reads. A build round's gate, `task check:round`,
the only verification a change gets before it merges, runs each test module of
the suite as a verification unit of its own, only when what it reads changed
since it last passed on this machine: each module declares its reads in its own
`UNIT_READS`, the builds and simulation runs several modules share are products
declared in [`verification-units.yaml`](verification-units.yaml), built first,
and the round keys each unit on the content of what it reads, its declaration,
the gate's own code and its tools' versions
([`../tools/round_gate.py`](../tools/round_gate.py)). The passes are kept for
seven days in `.git/verification-passes`, shared by every worktree of the clone,
and `task check:round -- --fresh` disregards them. The same gate runs the board
units after the emulation tier, each design's check and each board tooling test
file only when what it reads changed since it last passed; the nightly runs them
all. Neither runs the check's seeded-fault proof, which stays on demand
([`../../hardware/README.md`](../../hardware/README.md)). `task check:round` is
the task this project declares for a build round, and there is no separate
pull-request gate; the nightly checks each unit's declaration by what the unit
is seen to read, by each build's compiler dependency output and by the host
tier's closed-tree run. A round that selects a board tooling test needs KiCad,
the rasteriser and a monospaced font for it.

To re-run a single exercise by hand without the suite, each run leaves a
complete emulator script beside the artefact:

```
.tooling/renode-*/…/renode --console --disable-xwt \
    firmware/.pio/build/stm32/emulation/emulation_check.resc
.tooling/renode-*/…/renode --console --disable-xwt \
    firmware/.pio/build/stm32/emulation/closed_loop.resc
```

Both scripts name absolute paths, and the converter channels the seam's table
wires, the length of the image and the models' directory are written into them, so each reproduces its run on its own. The emulator's own log of a run is beside its script, in
`emulation_check.log` or `closed_loop.log`. The closed-loop run additionally
needs `BREW_STATE_PLANT_LIBRARY`, `BREW_STATE_PLANT_PARAMETERS` and
`BREW_STATE_EMULATION_PERIPHERALS_DIR` set in its environment — see
`tools/run_closed_loop_check.py`, which sets all three before launching it.

## The simulated machine

```
task fw:emulate:provision    # once per checkout
task sim:run                 # add -- --format text to read it as text
```

One command builds the target environment and runs the artefact that build wrote, as it stands, in the emulator: no simulation build flag, patch or alternative source, and the image the emulator holds is compared with the file before its first instruction. The core runs free at real-time pace, the plant model is coupled through the converter and timer models and is advanced by simulated time (at each converter read and timer write, whenever it has otherwise fallen one 10 ms step behind, and at every `report` and the stop), and the mains measurement chip's model raises data-ready every 256 µs with samples of the simulated supply (`peripherals/mains_plant.py`): 230 V 50 Hz, its zero-crossing signal falling twice a cycle, and the aggregate neutral current, which is 0.055 A with every load off plus each heater element's current (from its declared power) while that element conducts. The load-power contact closes only while the firmware's proof-of-life output keeps rising and opens 80 ms after the last edge; a driven element conducts, and heats its casting, only through a closed contact, in whole half-cycles switched at the supply's zero crossings. The calibration store, the fault log and the start log start erased, as a new part's do, and nothing is retained between runs, though a `mains off` and `mains on` within a run keeps what the firmware wrote to flash: each start begins at simulated time zero and no clock or date is given to the firmware.

The emulated core executes 32 million instructions per second of simulated time (the part runs at 64 MHz) so that a laptop keeps pace; this tier says nothing about timing on the target. The pace tests hold simulated time to within 2 % of the wall clock on the builder's laptop; on a hosted runner, or on a laptop whose one-minute load average at the stop exceeds the processors the test judges against, they record the ratio and the load and report the run not judged, since such a run measures the other work, not the emulator. The free-running minute judges against the processor count; the power-on thread judges against the processors the emulator keeps pace on, which on a laptop with performance and efficiency cores is its performance cores (an emulator left only efficiency cores keeps about a quarter of real time).

The run exits zero after `stop` or the end of the commands, and non-zero, with an `error` line, when the build fails, a board record differs from what is modelled, the emulator cannot start or ends early, a peripheral model fails, the emulator does not answer a command within 120 s, or the plant refuses a step. Each run keeps its settings, the emulator's log and its console in a directory of its own, `firmware/.pio/build/stm32/emulation/simulated_machine-*`, so runs at the same time share none of them; the directory is removed when the run ends, and an `error` line carries what was logged.

### Commands

One command to a line on standard input, taking effect in the order received. Key names are the indication declaration's words: `PWR`, `MAN`, `ONE`, `TWO`, `PRG`.

| command | what it does |
| --- | --- |
| `press KEY` | holds the key down until released; any number may be held. Pressing a held key changes nothing |
| `release KEY` | lets the key up. Releasing a key that is not held changes nothing |
| `report` | writes a state line |
| `flash FILE` | writes the emulated flash bank 2 to FILE, from its base address 0x08100000 through the end of the start log, as a debug probe's read of the real board's bank 2 would give it, for the host decoder `firmware/tools/decode_fault_log.py` to read. A path with a space in it is refused |
| `stop` | ends the run and writes the stopped line; commands after it are not read |
| `inject NAME` | injects a failure into the simulated supply: `coffee-heater-open` or `steam-heater-open`, the element drawing and heating nothing, or `load-power-will-not-make`, the load-power contact held open although proof-of-life edges arrive, or `load-power-contact-welded`, the contact held closed whatever the proof-of-life output does, or `load-power-slow-to-close`, the contact taking 350 ms from the first proof-of-life edge to close, or `coffee-heater-switch-shorted` or `steam-heater-switch-shorted`, the element conducting whenever the contact is closed whatever its drive, or `pump-switch-shorted` or `valve-contact-stuck`, a pump's current of about 460 mA or a valve's of about 190 mA drawn whenever the contact is closed, or `mains-current-reading-absent`, the mains chip not answering, `mains-current-reading-stuck`, its converted codes frozen at the last one, or `mains-current-reading-out-of-range`, its codes clipped to the ends of its 24-bit word, or `heater-chain-partly-failed`, 2.7 A root-mean-square drawn on one half of each cycle whenever the contact is closed, or `load-leak` (2 A), `valve-drawing-weakly` (170 mA), `load-draw-above-trip` (60 mA) or `load-draw-below-trip` (40 mA), each drawn whenever the contact is closed, or `load-bypass-draw` (60 mA) or `load-bypass-draw-below-trip` (40 mA), each drawn whatever the contact's state, as a path that does not pass through the contact would draw it, or `mains-current-offset`, the mains chip's current codes carrying a constant 330 mA whatever the contact and loads do, or `zero-crossing-reference-lost`, the zero-crossing edges stopped while the supply's current and the panel keep running, or `zero-crossing-reference-held-high` or `zero-crossing-reference-held-low`, the zero-crossing input held at that level whatever the supply does (the last held level wins, replacing an earlier one or the lost reference, and clearing it lets the input follow the supply again), or `coffee-casting-temperature-not-established` or `steam-casting-temperature-not-established`, that casting's temperature reading unusable whatever the casting's temperature. Any other name is refused, listing these |
| `clear NAME` | removes an injected failure |
| `drive CHANNEL VALUE` | holds a channel that is fitted but not committed, or reserved, at a value; no sensor stands behind any of them and the firmware reads none, so it changes nothing the machine does. `wt1_data`, `wt1_clk`, `wt2_data`, `wt2_clk` (the load cells' lines) and `mains_pres_c`, `mains_pres_s` (the reserved mains-presence inputs) take 0 or 1, the level on the line. `spare_an2`, `curr1_an`, `curr2_an` (spare analogue inputs; the two current-sensing headers carry no plant current) take 0 to 4294967295, the converter's result for that input. `pt1_cs`, `pt2_cs` take 0 to 255, the byte the probe converter behind that select answers while it is selected. A line left analogue reads low whatever it is held at, as on the part. Any other channel or value is refused |
| `mains off` | removes the simulated supply: no current, no zero crossings and no heating, the controller stopped where it is and the panel dark; an injected failure keeps standing |
| `mains on` | restores the supply and starts the controller cold, from the image's vector table, in standby |

An empty line, an unknown command, a wrong number of words or an unknown key or failure name is answered with a refusal naming it and changes nothing. The commands are read from the runner's standard input only; nothing of them is reachable over the controller's own protocol.

A key is a line pulled up on the replacement main board: released it reads high, and pressed it reads low only while the shared anode rail is off. A pin given to a timer still reads its line. As on the part, only a pin the firmware has left analogue, which is how port E comes out of reset, reads low whatever the key does. A key's indicator is lit by the controller driving that key line low as a plain output, the low-water indicator by driving its line high, each only while the anode gate line is driven high as a plain output; the buzzer sounds while its line is driven high. Indicators and buzzer are decoded from the pins alone over a window of 10 ms.

### Lines

Each line of standard output is one JSON object with a `type`. With `--format text` the same content is written as a readable line.

- `started` — the image is about to run: `artefact` (the file the build wrote) and its `sha256`.
- `state` — in answer to `report`, and on every change of a decoded indicator or the buzzer:
  - `reason`: `report` or `change`
  - `sim_s`: simulated time in seconds since the image's first instruction; on a change, the time of the change
  - `wall_s`: seconds of the host's monotonic clock since the same moment
  - `keys_held`: the keys the commands are holding down
  - `indicators`: `PWR`, `MAN`, `ONE`, `TWO`, `PRG`, `LOW_WATER`, each true while lit, as decoded from the pins
  - `buzzer`: true while sounding, as decoded from the pins
  - `condition`: the condition of the indication table (`firmware/params/indication.declaration`) whose keys and rhythm the decoded indicators show, as the table words it (`checking-or-retrying`, `ready`, `load-power-not-confirmed` and so on), or null when they show none. It is decoded from the pins alone, not read from the firmware and not the simulator's truth, and it names no part. A rhythm is told from the lit and dark times the keys have been seen to keep, so a flash is named only after one lit and one dark stretch, and a key lit for longer than the slowest flash's lit time is steady
  - `simulator_truth`: the simulator's own figures, which the firmware does not see, with a `label` saying so: `brew_temperature_c`, `steam_temperature_c`, `brew_pressure_bar`, `steam_pressure_bar`, `supply_voltage_v_rms`, `load_power_contact_closed`, `coffee_heater_current_a_rms`, `steam_heater_current_a_rms`, `current_a_rms` (the aggregate neutral current), `proof_of_life_last_edge_s` (the simulated time of the last rising edge that refreshed the interlock, null before any), `proof_of_life_longest_gap_s` (the longest gap between refreshing edges in the latest run of them), `proof_of_life_shortest_high_s` and `proof_of_life_shortest_low_s` (the shortest high and low phase the proof-of-life output has shown in the whole run, null before one has ended), `contact_opened_s` (when the contact last opened, null if it never has), `contact_opened_by` (why it last opened: `proof-of-life-release`, `held-open-injection` or `mains-off`, mains off recorded before an injection and an injection before the release where they coincide; null if it never has, and clearing the `load-power-contact-welded` injection resets it and the time to null) and `injected` (the failures standing)
- `refusal` — `command` as received and the `reason`.
- `stopped` — `sim_s` and `wall_s` from the first instruction to the stop command, `pace` (their ratio), the host's `load_average` (1, 5 and 15 minutes), `plant_s` (how far the plant model has been advanced), `plant_steps_refused`, `plant_lag_s` (the longest the plant model was found behind simulated time during the run, taken each time before it was brought up to date, the stop's included), `mains_samples_raised` and `mains_samples_read` (the samples the chip's model signalled and those the firmware clocked out), and `mains_first_raised_periods` (the sample periods that had passed when the chip, once the firmware brought it up, first signalled one, so the rate is judged from then).
- `error` — `message`: why the run failed.

### Where its channels come from

Every pin and converter channel modelled is read from the main board's pin allocation and converter-input records and the heater wall board's pin allocation record (`tools/simulated_channels.py`), and the run is refused when a modelled channel is not one the records name, is wired otherwise, or sits where no model answers for it: the panel's lines on ports other than B and E, or data-ready or the zero-crossing input on a pin the machine wires to no interrupt. The key names are held in one table there, checked against the panel pin map in `docs/sunbeam-em7000/connector-pinouts.md`.

## What is here

| path | what it is |
| --- | --- |
| `platform/brew_state_stm32h743.repl.in` | the emulated machine, with the location of the Python models left to the runner to fill in; its interrupt controller is the emulator's own, with only the mains chip's data-ready and the zero-crossing lines wired through |
| `peripherals/panel.py`, `gpiob.py`, `gpioe.py` | the operator panel's lines on ports B and E: what the key lines read, and what the indicators and buzzer show |
| `tools/run_simulated_machine.py`, `scripts/simulated_machine.py` | the simulated machine: the runner and its command loop, and the emulator's side of it |
| `tools/simulated_channels.py` | every channel the simulated machine models, resolved from the boards' records, and the key name table |
| `peripherals/adc1.py` | the first converter, behind the seam's sensor channels, as a register model |
| `peripherals/adc12_common.py` | the control block the first two converters share, as plain storage |
| `peripherals/rcc.py` | the reset and clock controller: storage, with the ready flags and clock switch the vendor's code waits on |
| `peripherals/syscfg.py` | the system configuration block, where the analogue switch booster is enabled, as plain storage |
| `peripherals/tim1.py` | the timer behind the seam's pump outputs, as a register model |
| `peripherals/spi3.py` | the serial port the temperature converters and the mains measurement chip share, as a register model that notes the chip selects at each enable and can inject a mode fault or a configuration that does not hold, and that exchanges each byte the firmware sends with a model of the mains measurement chip behind its select, which the harness gives samples and can make stop answering |
| `peripherals/gpiod.py` | the port behind the seam's heater outputs, plain outputs, as a register model |
| `peripherals/dbgmcu.py` | the debug block's identity register, which the vendor's code and the seam ask the silicon revision of |
| `peripherals/mains_plant.py` | the supply side of the simulated machine: the mains and its zero crossing, the load-power contact following the proof of life, the two heater elements and the aggregate current |
| `peripherals/plant_bridge.py` | closes the loop between the converter and timer models and the plant model, over the closed-loop run's own environment variables |
| `scripts/emulation_check.resc.in` | the channel-addressing run, as the emulator is given it |
| `scripts/exercise.py` | what is done to the artefact once loaded, for the channel-addressing run; it observes and reports, and asserts nothing |
| `scripts/stray_stores.py` | makes the emulated core store where it has no business, so the checks on where accesses landed can be shown to report it |
| `scripts/converter_check.resc.in` | the converter run, as the emulator is given it |
| `scripts/converter_check.py` | drives the converter's calibration, repeat interval and faults, and reads each channel singly and back to back, on one silicon revision |
| `scripts/serial_bus_check.resc.in` | the serial port run, as the emulator is given it |
| `scripts/serial_bus_check.py` | brings the artefact up as it ships and once per injected fault of the serial port's setup, and reports the port's registers and what the seam answers |
| `scripts/closed_loop.resc.in` | the closed-loop run, as the emulator is given it |
| `scripts/closed_loop.py` | drives the artefact's own control path through a simulated draw, against the plant bridge |
| `tools/provision.py` | fetches the emulator and the register description, each pinned by digest, and refuses a runner a description that is not stored or has changed |
| `tools/run_emulation_check.py` | builds the target, renders the two templates, runs the channel-addressing check, gathers findings |
| `tools/run_converter_check.py` | the same, for the converter run; by hand, `python3 tools/run_converter_check.py Y` or `V` |
| `tools/converter_drift.py` | the drift detector: what one converter run saw the artefact apply to each channel, and the comparator holding that to the converter resolution and settling record |
| `scripts/mains_check.resc.in` | the mains channels run, as the emulator is given it, with the reset macro that restarts the image as a power cycle does |
| `scripts/mains_check.py` | gives the mains measurement chip its samples and drives its data-ready pin, reads both mains channels, writes the calibration through the artefact's own write function, resets the machine with it in flash, interrupts a write to read and to spoil its verification, interrupts a read with a whole write, silences the chip, fails the converter's start with a record in flash, and stops the serial port moving bytes with the chip running |
| `tools/run_mains_check.py` | decides that run's samples and writes, runs it, and builds the host build's own mains correction and root-mean-square into a library the suite calls to hold the artefact's figures to |
| `tools/run_serial_bus_check.py` | the same, for the serial port run; by hand, `python3 tools/run_serial_bus_check.py`, which exits 1 when the comparator finds anything |
| `tools/serial_bus_settings.py` | the comparator for the serial port: the judgement of output speed setting (Low alone passes), clock, mode, chip selects and a failed setup, and the datasheet's edge figures its speed findings quote |
| `scripts/indication_refusal.resc.in` | the indication refusal run, as the emulator is given it, started from reset |
| `scripts/indication_refusal.py` | writes the seeded byte into the carried indication table when given one, traps `control_init`, and reports whether the core reached it |
| `tools/run_indication_refusal.py` | starts the artefact as built and again with one byte of its indication table seeded so the loader refuses it |
| `tools/run_closed_loop_check.py` | the same, for the closed-loop check, plus building the plant model's shared library |
| `tools/run_cross_tier_check.py` | drives the closed-loop run's own draw through the host tier's loop as well, and compares the two plant trajectories interval by interval |
| `tools/build_plant_library.py` | compiles the plant model — `src/plant/common` and the thermoblock structure `env:stm32` links — to a host-native shared library the bridge calls through ctypes |
| `tools/register_map.py` | reads the models' own register offsets, and the part's, so the two can be compared |
| `tools/seam_channels.py` | reads the channels the seam enumerates, and the converter channels its table wires |
| `tools/pins.json` | the exact bytes of everything fetched |
| `tests/test_emulation_check.py` | what the channel-addressing findings have to say before they count as evidence |
| `tests/test_converter.py` | what the converter run on each silicon revision has to have shown, and that the drift detector fails for each kind of difference between the observed behaviour and the converter resolution and settling record |
| `tests/test_mains_channels.py` | what the mains run has to have shown: absent until a full window, the window's root-mean-square at 50 Hz and 60 Hz equal to the host build's figure, failed when the chip does not answer or the port stops moving bytes (and the data-ready interrupt taken off so it cannot hold the core again), and the stored gain and offset applied per sample, kept across a reset, taken into use only once a write verifies, never mixed with another write's within one reading, and carried by readings failed because the start failed |
| `tests/test_serial_bus.py` | what the serial port run has to have shown, and that the comparator fails each seeded wrong configuration |
| `tests/test_indication_refusal.py` | that the artefact as built reaches its control path from reset, and with a refused indication table halts in `main` before it |
| `tests/test_closed_loop.py` | what the closed-loop findings have to say before they count as evidence |
| `tests/test_cross_tier.py` | what the side-by-side findings have to say, and that the comparison fails on a divergence deliberately introduced |
| `tests/test_register_description.py` | that the register description is the pinned one of the part, and that a runner refuses it with one byte altered or not stored at all |
| `tests/test_selected_machine.py` | the machine description, models and harness held to the register description, and the converter model's behaviour, without running the emulator |

The models observe and record; the exercise observes and reports; only the suite
judges. Keeping those apart is deliberate — a component that both produces
evidence and decides whether it is good enough can stop producing the awkward
parts without anybody noticing.

## Why nothing here is committed except source

Two things the tier needs are fetched rather than carried, and `.tooling/` is
ignored by git:

**The emulator.** Renode, which `DEC-EMULATION-TIER-RENODE` commits this tier to.
MIT licensed, free, and distributed as a per-platform portable build of a couple
of hundred megabytes. Pinned by SHA-256 per platform in `tools/pins.json`, so a
fetch that produces different bytes fails at the fetch rather than showing up
later as a difference in a result.

**The register description.** ST's CMSIS-SVD file for the STM32H743
(`STM32H743x.svd`, the file for this part rather than the one for its family,
which declares registers the part does not have), redistributed by the cmsis-svd
project and pinned in `tools/pins.json` to a commit and a digest.
`task fw:emulate:provision` fetches it to `.tooling/svd/`. It is fetched rather
than committed because ST licenses it under its own end-user terms — free of
charge, but not the MIT terms this repository is under, and requiring every copy
to carry ST's notice. `provision.py` fetches that notice alongside the file and
puts it in the same directory. Carrying the file in the tree would mean this
repository redistributing it under terms it does not hold; fetching it by digest
gives the same reproducibility without that. The runners never fetch it: one that
is not stored, or a stored copy that no longer carries the pinned bytes, is
refused rather than fetched or silently fetched over, and provisioning stores it
again. The runners do fetch the emulator when it is not there.

## The machine

The description in `platform/` is written by hand and maps only what the firmware
brings up or the vendor's start-up code reaches, so that an access to anything
else lands on nothing and is reported. No clock is run: the part starts on its
64 MHz internal oscillator and the firmware leaves the system clock there. The
one clock the firmware does configure, the converter's from the board's crystal,
is held as register settings: the reset-and-clock model is this project's own,
because the emulator's does not keep the registers that select it, and the
converter model works the converter clock and acquisition time out from them.

One access of an ordinary run, the closed-loop run included, lands on nothing by
design. The vendor's converter
bring-up reads the second converter's control register to learn whether it is
enabled; nothing is mapped there, and the register description answers it with the
enable bit clear. Every other access that misses the machine, and every access to
a modelled peripheral at an offset the part declares no register at, fails the
suite.

## The windows in the models that are not the part's

The converter and timer models answer a few addresses at which the part declares
no register, and only the host side of the emulator is meant to touch them. An
access to one of them by the firmware is reported like any other undeclared one:

- **ADC1 `+0xD0`…** the converter channel number each model input is wired to,
  written by the emulator's script from the table the seam itself declares.
- **ADC1 `+0xE0`…** how many conversions each input has completed. A channel
  that sampled nothing is otherwise indistinguishable from one that sampled and
  got zero.
- **ADC1 `+0x50`…`+0x94`** the faults to inject (a calibration of either kind
  that never completes, a converter that will not be disabled, a conversion that
  never ends), and what the model saw: the calibrations done, conversions
  started before both, and the clock, acquisition time, boost field, booster and
  start requests of the conversions started, with a log of every start and its
  virtual time. They sit at offsets ADC1 declares no register at; `adc1.py` lists
  them.
- **RCC `+0x3F0`** a crystal that does not start, and **the debug block
  `+0x3F0`** the silicon revision the part reports.
- **ADC1 `+0x44`, `+0x48`, `+0x2C`** the figure a converter input with no
  sensor behind it answers, set by channel number, and how many conversions
  have been started on such an input.
- **GPIOD `+0x140`…** the level a port D line is held at from outside the
  controller.
- **SPI3 `+0x3C8`…`+0x3D8`** the two probe converters' select pins, the byte
  each answers while selected, and how many bytes have been exchanged with
  either; `spi3.py` lists them.
- **ADC1 `+0xF0`…** the conversion result to hand back for each converter
  input. Written before the artefact runs, so each channel gets a figure no
  other channel gets and a channel reading the wrong input is caught reporting
  somebody else's number. It is also how a channel is driven into each reading
  status the seam defines: a figure within the converter's 16-bit scale is a
  trustworthy value, one above it is a sample that came back unusable, which the
  seam answers as a failure. Absence needs no driving — it is the channel this
  board wires no input to.
- **TIM1 `+0x100`…** how many writes have reached each compare register, and
  **GPIOD `+0x100`…** how many writes have named each pin. A channel written the
  value it already held is otherwise indistinguishable from one that was never
  written — which is exactly what a mis-addressed channel looks like. Which
  compare register or pin backs each output channel is read from the seam's own
  output line table.

The suite checks against the manufacturer's description that none of these
windows covers a register the part actually declares, so a model can never shadow
real hardware.

## The closed loop

`closed_loop.py` calls the artefact's own `control_init`, `control_command_temperature`
and `control_step` directly by symbol, entering the compiled image exactly as
`exercise.py` enters `hw_sensor_read` and `hw_output_set` — the artefact is
executed, not interpreted, and every call reaches a symbol the target build
produced. `control_command_temperature` is unreached from `main()`'s own call
graph — nothing on the machine has been asked for a delivery yet — so
`tools/pio_retain_closed_loop_entry.py` keeps it in the linked artefact for
this one caller from outside it.

Each control interval, `tim1.py` reports the pump's compare-register write to
`plant_bridge.py`, which reads each heater's commanded level from the seam's
`output_commanded_permille[]` (a heater's pin says only on or off) and steps the plant model — `src/plant/common` and the
thermoblock structure, called through `ctypes` against the shared library
`tools/build_plant_library.py` compiles, not re-derived in Python — and
refreshes the converter counts `adc1.py` reads back. Simulated time between
steps is advanced by writing the HAL's own millisecond counter directly rather
than by free-running the core for the interval, which is also possible but
costs minutes rather than seconds for a run this tier's gate can afford.

Both harnesses are opt-in on the same environment variables: the
channel-addressing run configures neither, so `tim1.py` and `adc1.py` are the
same pure register models on that run they always were.

## The same draw, put to both tiers

`tools/run_cross_tier_check.py` takes the closed-loop run above and puts what it
commanded to the host tier's loop as well — the control logic linked against the
plant model through the simulated implementation of the hardware seam, in
`src/app/native/cross_tier_draw.c`, reached through the host executable
`env:native` already builds. Nothing about the draw is written down twice: the
target, the course of pump levels, the number of intervals and what the emulated
loop's clock actually did are read off that run and handed over, so the second
loop runs the first one's draw.

The draw is a temperature *and* a course of flow, and it has to be both. A
machine asked only for a temperature never moves water: the pump stays off, the
brew path's pressure stays where it came up, and the water on its way to the
group reaches the block by conduction alone — which leaves the control law
holding the heater at full scale for every interval of any draw short enough to
emulate. A loop at its limit throughout is one whose converter reading cannot
change what it commands next, so a comparison drawn across such a run compares
two open loops and the register round trip this tier exists to cover plays no
part in the result. The course is a shot's shape — nothing while the block comes
up, a ramp, a hold, a taper, then the machine standing — and the temperature it
asks for is below a brew temperature, deliberately: a cold thermoblock needs
something over a minute of simulated time to approach one, and a minute of this
loop is many thousands of intervals single-stepped through the core. What this
run has to be is a loop that is actually closing; it is not a claim about a
drinkable shot.

Two things have to be held level or the two loops are not running the same
experiment. The host tier has no converter, so it is handed the full scale of
the one the emulated loop reads through, taken from the hardware seam's own
source — a reading that skipped the converter would be a different input, not
the same one measured differently. And both loops discard what their bring-up
drove: switching a timer's compare outputs on is a compare write, and commanding
every output off is another, so both models would otherwise start the draw from
wherever bring-up left them rather than from where they came up. That the
discarded intervals moved nothing is asserted rather than assumed.

What the comparison then asks is only whether the model's four sensed quantities
agree at every interval, within a tolerance derived from what single precision
accumulates over a run of this length through two independently compiled copies
of the same source. It is deliberately not the band a delivery is held to: that
band says how far a drink may sit from what was asked for, which is three orders
of magnitude looser and would hide two models disagreeing about the machine by
an amount anyone could taste.

Two of the four quantities move under this draw and two do not, and which is
which is a fact about the machine rather than about the run. A brew draw commands
the brew heater and the pump, and there is no control entry point on this machine
that commands anything else: the steam mass moves only under its own heater's
duty and, with the wand shut as it is throughout, the steam path carries a
pressure only while the block holds liquid and that mass is above the
saturation temperature, so both steam quantities stand at what they came up at for every
interval of any draw. They are still compared, and the two loops still have to
agree about them — but a comparison of two figures neither loop moved is a
weaker statement than one of two figures both did, and the suite asserts they
stood still rather than leaving that to be discovered.

Timing is out of scope here and is held level for that reason rather than
compared. So is either tier's own peripheral-interaction defect coverage — the
criteria above already own it.

## What this tier does not answer

Whether the emulated peripherals behave in time as the real parts would is a
different question, carried by a different criterion — nothing here claims it.
The closed-loop run advances simulated time by writing the tick counter
directly rather than by executing real cycles, so nothing about the closed
loop's timing, either, claims anything about a real microcontroller's
electrical behaviour. The models answer which input was selected and which
register was written; they say nothing about how long a conversion takes or
what a converter would really have read.
