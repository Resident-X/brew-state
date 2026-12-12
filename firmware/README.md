# Firmware

The control logic, the hardware seam that separates it from the target, and the
plant-model seam that separates the equations of the machine from everything
that uses them.

## Why the hardware seam exists

The control logic has to be exercised before any hardware exists, and the
analysis that catches memory errors and undefined behaviour runs on a host
rather than on a microcontroller. Both need the control logic to build and run
with the target absent. So every peripheral operation the control logic uses is
declared once, in vendor-neutral terms, in `include/hw_interface.h`, and two
implementations satisfy it: a simulated one for the host and an STM32 HAL-backed
one for the target.

Which implementation a build gets follows from which environment is built. It is
not a run-time choice, and no source file under `src/control` differs between the
two builds. That is what keeps an indirect call out of the control path.

## Why the plant-model seam exists

Two machines of the same architecture differ only in their numbers. Two machines
of different architectures differ in their equations, and no set of numbers
bridges that. So the split is drawn there: parameters are data the machine
carries, and structure is code behind a named interface. Adopting a machine of
the same architecture is then measurement work rather than development work, and
supporting a different architecture is implementing `include/plant_model.h`
rather than negotiating with everything that consumes the model.

Which structure a build gets follows from which directory under `src/plant/` it
compiles and puts on the include path — again a build-time fact, decided by
`DEC-MODEL-STRUCTURE-AT-BUILD-TIME` rather than by anything read while the
software runs. A build compiling the plant model must name exactly one; naming
none or naming two stops the build rather than letting a default or the linker
choose. Controlling a machine with another architecture's dynamics has no
obvious symptom until the machine is well outside where it should be, so it is
made unreachable rather than merely unlikely.

The `fixture` structure describes no machine. It exists because the checks that
keep one structure out of another's artefact, and that refuse a two-structure
build, both pass unconditionally with only one structure in the tree — and a
check that cannot fail is not a check.

The `boiler` structure is what makes the paragraph above a demonstration rather
than an intention. It is a different architecture, not the same equations with
different numbers: one heated vessel serves both the brew path and the steam
path, where the reference machine has two masses heated independently. So both
temperature quantities are answered from the one vessel state, steam pressure
follows that same state above saturation, and the machine's second heating
channel goes unanswered — a structure of a given architecture answers the
channels its machine has, and the vocabulary belongs to the machine rather than
to the structure. A structure of the same architecture with different numbers
would have exercised only the parameter path, which the two descriptions under
`params/` already cover and which is the weaker claim.

Adding it edited nothing already in the tree. No existing structure, neither
seam header, the shared parameter loader, none of the check tools, no gate
invocation and no existing test suite changed to admit it; what it cost is its
own directory, its own two descriptions, its own suite, three environment
entries here, two lines and one further argument in the repository's task file,
and this documentation. That list is the claim, and the change-set that
introduced it is where the claim is checked.

Whether the `thermoblock` structure's equations describe any real machine is a
question that needs a real machine, and so is the same question about `boiler` —
with the difference that nobody on this project owns a machine of that
architecture, so `boiler` is unverified as a final state rather than as a gap
somebody here is expected to close. What is established by both is that the
numbers are replaceable, the equations are replaceable, and neither is reachable
except through the seam.

## Where a value in a description came from

The design is reasoned against a description of the machine long before the
machine has been measured, and the values in such a description are not all the
same kind of fact. Some are read off a document, some are estimated because
nothing states them, and later some will be measured on the bench. An estimate
that cannot be told apart from a measurement is the more dangerous of the two,
because it is trusted like the measurement it resembles.

So a description that claims a real machine records, against each value and in
the same file, how that figure was arrived at and what it was arrived at from:

```
brew.heater_power_w = 1000.0 ~ 0.25 @document Coffee thermoblock element, read off the circuit diagram on p.24 of the service manual.
```

An annotation runs to the end of its line, so that is one line however far it
wraps on screen. A continuation line carries no `=` and is refused.

The kinds — `document`, `estimated`, `measured` — are declared once, in
`include/plant_origin.h`, so a further one is a deliberate edit there rather than
a word somebody typed into a description. Keeping the account beside the value
rather than in a table next to it is what stops the two drifting apart: an
estimate that has lost its provenance is trusted like the measurement it
resembles, and nothing about a bare number reveals that its account has gone.

A description that claims no machine at all says so, with `@describes-no-machine`
on a line of its own, and that statement is what exempts it from accounting for
its values — a number chosen because it differs from another has no origin to
record. The exemption follows what a description claims rather than which
structure it belongs to, so a machine-describing structure may still ship
descriptions that claim nothing about one.

The loader refuses a malformed annotation rather than skipping it, and
`check_parameter_origins.py` fails the build on a value with no account behind
it. A convention that depends on remembering is not a discipline: provenance
decays under time pressure, adding one more coefficient, and the failure leaves
no trace at the point of use.

## How wrong a value is assumed to be

The figure after the `~` is the error the design is entitled to assume for the
value before it, as a fraction of that value: `1000.0 ~ 0.25` says the machine's
real figure is assumed to lie within a quarter either side of a thousand. It is
assumed rather than measured, like everything else in a description of a machine
that has not been on a bench, and the marker is declared once in
`include/plant_budget.h`.

The order of the two annotations is fixed — value, then error, then origin —
because an origin's account is free text running to the end of the line and
would otherwise swallow whatever followed it.

It is carried beside the value for the same reason the origin is: a margin held
against an unstated uncertainty cannot be checked by anyone, including its author
later, and cannot be revisited when identification lands better or worse than it
was sized for. `check_assumed_error.py` fails the build on a coefficient with no
figure against it, in every description that claims a machine.

This is the one annotation the running program keeps.
`plant_parameter_budget_load()` reads a description for it and
`plant_parameter_budget_for()` answers for one coefficient by name, both through
the seam, so a consumer reasoning about how wrong the model may be never names a
structure. A coefficient the description carried no figure for reads back as
undeclared rather than as an error of zero: "the description says this is exact"
and "the description says nothing about this" demand opposite responses.

## What a wrong model is not permitted to take away

The model will be wrong, and the useful question is what still holds when it is.
`params/robustness.declaration` names each behaviour the design commits to and
classifies it as one of three words declared in `include/plant_robustness.h`:
`invariant` for what must hold however wrong the model turns out to be —
refusing what cannot be delivered, reaching a safe state, respecting the supply
budget, surrendering accumulated intent at the actuator limit — `bounded` for
what holds across the error the description declares and is not claimed beyond
it, such as stability and the margin protecting a trip point, and `degrading`
for what is permitted to get worse as the model does, such as how tightly a
setpoint is held.

The middle class earns its place: a guarantee that holds whatever the model says
and a guarantee that holds provided the model is within the declared error are
different promises, and a later verification checks the first by making the
model arbitrarily wrong and the second by sweeping the declared range.

It is data rather than a paragraph because a paragraph cannot be diffed when a
behaviour is added and cannot fail a build when one arrives unclassified.
`check_robustness_declaration.py` refuses a behaviour with no class, with two,
with a word the header does not declare, a behaviour named twice, and a class
nothing falls into. Whether a loop actually holds an invariant behaviour across
the declared range of model error is the robustness verification's question;
there is no loop yet.

## How far a structure has been verified

Cheap to add is not the same as supported. Every structure here compiles, links
and passes the seam's tests without any of that establishing that its equations
describe the machine they claim — that is settled on a bench, and nowhere else.
So each structure declares how far it has been taken, in its own header, and
`check_support_status.py` fails the build on a structure that declares nothing,
declares something outside the vocabulary, or claims verification with nothing
cited behind it. The vocabulary is declared once, in `include/plant_support.h`.

| Structure | Support status | Evidence |
| --- | --- | --- |
| `thermoblock` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `fixture` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `flow_fixture` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `boiler` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `outlet_only_fixture` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `correction_read_only_fixture` | `PLANT_SUPPORT_UNVERIFIED` | — |
| `write_discarding_fixture` | `PLANT_SUPPORT_UNVERIFIED` | — |

The line is drawn at verification against real hardware and at nothing else. In
particular it is **not** drawn at whose machine a structure describes: the
`thermoblock` structure describes the architecture this project's own machine is
built on, and that is a statement about what its equations are for rather than
evidence that anyone has run them against one. Nobody has. There is no machine
on the bench yet, so every structure in the tree is unverified and says so in the
same words — which is what lets an adopter comparing two of them compare like
with like, rather than reading the author's structure as the tested one.

A structure becomes `PLANT_SUPPORT_HARDWARE_VERIFIED` by being run against
hardware of its architecture and citing what was run, in
`PLANT_STRUCTURE_SUPPORT_EVIDENCE` and in the table above. Support status is the
field most likely to be set optimistically, because setting it costs nothing at
the moment of writing and its consequences land on somebody else's machine much
later. Requiring the citation is what makes the optimistic setting the one that
fails a check rather than the one that ships.

## Layout

| Path | What it holds |
| --- | --- |
| `include/hw_interface.h` | The hardware seam. Free functions, no vendor type, compiles freestanding. |
| `include/plant_model.h` | The plant-model seam. Free functions, no structure named, no equation. |
| `include/machine_actuation.h` | The machine's actuation channels and the scale their levels are on, declared once for both seams. Owned by neither. |
| `include/plant_types.h` | The vocabulary the plant seam is expressed in: quantities, actuation, parameter and step faults. |
| `include/plant_support.h` | The one place the support-status vocabulary is declared. Names no structure. |
| `include/plant_origin.h` | The one place the origin vocabulary is declared — how a value in a description was arrived at, and how a description says it claims no machine. Names no structure. |
| `include/plant_budget.h` | The one place the marker introducing a value's assumed error is declared, and what that figure means. Names no structure. |
| `include/plant_robustness.h` | The one place the three classes a declared behaviour is put in are declared — what a wrong model may take away, what it may take away only beyond the declared error, and what it may not. Names no structure, and names no control law. |
| `src/control/` | The control logic. Reaches hardware only through the seam. Identical in both builds. |
| `src/hw/sim/` | The simulated implementation, and the controls tests use to stand readings up. |
| `src/hw/stm32/` | The STM32 HAL-backed implementation. Naming vendor symbols is its job; the one exception is the conversion from a converter count to the value the seam reports, which names none so that the host can compile it. |
| `boards/` | The target's board definition, carried because the installed platform has none for the selected part and package. |
| `src/plant/common/` | Reads a parameter record from a description. One parser, every structure. Not a structure itself. |
| `src/plant/thermoblock/` | The machine-describing structure: two heated masses, pump-driven brew pressure, and a flash-generator steam side whose pressure is the restriction's drop for the steam made while the wand is open, and saturation of the casting, read no higher than the casting ceiling, while it is shut over held liquid. |
| `src/plant/fixture/` | A structure that models nothing, so the exclusivity and two-structure checks have a second subject. Answers no pump channel and keeps no state the estimator reconstructs, on purpose -- see `src/plant/flow_fixture/` for the structure that exists because of that. |
| `src/plant/flow_fixture/` | A third structure that models nothing, alongside `fixture`. Answers a pump channel and one accumulator under both names the estimator reaches it by -- the state it reconstructs and the state its correction writes -- so `control_init` can come up against it and stay corrected once up, and a real admission can be asked of `control_command_delivery_reporting` -- which `fixture`'s own narrowness rules out. |
| `src/plant/boiler/` | A structure of a different architecture: one heated vessel serving both paths, so both temperature quantities follow one heater and the machine's second heating channel goes unanswered. |
| `src/plant/outlet_only_fixture/` | A third structure that models nothing, alongside `fixture` and `flow_fixture`. Answers the state `estimator_init`'s reachability check probes and refuses the different state the estimator's per-step correction writes toward for the identical reconstructed value -- the one pairing shape a structure can be admitted on one name of and silently never corrected against, which `SOL-ADMISSION-PROVES-FULL-PAIRING`'s widened admission check exists to refuse instead. |
| `src/plant/correction_read_only_fixture/` | A structure that models nothing, alongside `fixture`, `flow_fixture` and `outlet_only_fixture`. Answers a *read* of both names the estimator reaches its one reconstructed value by -- the state the reconstruction is held as and the state its correction is applied through -- and refuses the *write* the correction ends with. That is the one pairing shape a structure could still be admitted on after `SOL-ADMISSION-PROVES-FULL-PAIRING` widened the admission check, because that check only ever read; `SOL-ADMISSION-PROVES-CORRECTION-WRITABLE` is what refuses it instead. |
| `src/plant/write_discarding_fixture/` | A structure that models nothing, alongside `fixture`, `flow_fixture`, `outlet_only_fixture` and `correction_read_only_fixture`. Answers a read and a write of both names the estimator reaches its one reconstructed value by, and keeps something other than the value written -- by a coefficient, none of the writes, or all but the first, or all of them. That is the one shape a structure could still be admitted on after `SOL-ADMISSION-PROVES-CORRECTION-WRITABLE`, because that check only proved the write accepted; `SOL-ADMISSION-PROVES-CORRECTION-TAKEN` is what refuses it instead. |
| `params/` | Parameter descriptions, and the statement of what each represents. Read at run time. The host builds open the one they are given; the target has no filesystem to open one from, so its build compiles the description it declares into the artefact and the entry point reads those bytes back through the same loader. Each is named for the structure it describes — `<structure>.params`, or `<structure>-<variant>.params` where a structure ships several — which is how the task that runs the host artefacts knows what to run each against. A description no structure claims is reported rather than left unrun. A description that claims a real machine accounts for every value it carries and is accompanied by `<structure>.md`, which says what those quantities are and how they relate. |
| `params/robustness.declaration` | The behaviours the design commits to, each classified as one that must survive an arbitrarily wrong model or one permitted to degrade with it. Carried with the descriptions because it is the other half of the same design input: a declared range of model error says nothing without a statement of which behaviours are not allowed to depend on it. |
| `src/app/native/` | Host entry point: drives the control path and the model, including their error paths, and exits. |
| `src/app/stm32/` | Target entry point: brings the peripherals up, turns the description the artefact carries into a parameter record, brings the control path up, then runs the switch-on step: standby until the power key is pressed, then the checks on the mains current, ending ready. It also holds the one translation unit that compiles the description the build generates. |
| `test/test_control/` | The control logic exercised against the simulated implementation. |
| `test/test_converter_scaling/` | The target implementation's count-to-value conversion, driven on the host: full scale yields the quantity it did on the narrower converter, and mid-scale one within one of that converter's counts of it. |
| `test/test_plant/` | The plant model exercised through the seam, naming no structure symbol. |
| `test/test_plant_narrow/` | The seam driven against a structure answering fewer actuation channels than the machine has — the refusal of a command with nowhere to land, which a structure answering everything cannot exercise. |
| `test/test_plant_boiler/` | The single-boiler structure exercised through the seam, asserting what holds of that architecture whatever its coefficients are. |
| `test/test_estimator_outlet_only_fixture/` | `estimator_init` asked directly for the admission a structure answering only the reconstruction-target state is refused by -- the one case no other suite's structure can drive. |
| `test/test_estimator_correction_read_only_fixture/` | `estimator_init` asked directly for the admission a structure answering a read of the correction-target state and refusing its write is refused by -- the one case no other suite's structure can drive. |
| `test/test_estimator_write_discarding_fixture/` | `estimator_init` asked directly for the admission a structure that accepts the write of the correction-target state and does not keep it is refused by -- the one case no other suite's structure can drive. |
| `tools/` | The checks that make the seam's properties build failures rather than review notes, and the build steps that render the carried description and keep the model's operations in the artefact. |

The control logic behind the seam is a minimal path that reads a sensor,
consults the clock and drives an output. What this establishes is separability,
not control performance — the control law, the state estimator and the plant
model are separate units of work.

## Building

PlatformIO is the build system. It installs into its own virtual environment
rather than onto `PATH`:

```sh
curl -fsSL -o get-platformio.py \
  https://raw.githubusercontent.com/platformio/platformio-core-installer/master/get-platformio.py
python3 get-platformio.py
```

The host environment needs only a system C compiler: GCC or clang, whichever the
host defaults to, and the strict warning settings hold under both. The target
environment downloads the ARM GCC toolchain and the STM32Cube framework on its
first build; after that both build offline.

Everything runs from the repository root through the task runner:

```sh
task check:round   # a build round's gate: each verification unit whose inputs changed since it last passed, then the sweep of the changed plant lines; task check:round -- --fresh runs every unit
task check:daily  # the latest nightly verification of main: green, red, none or unknown, then the commit and the run's link, and whether the night carried an earlier full pass (needs gh, signed in)
task fw:verify     # the complete verification, run nightly: every environment, check, test and host build, the emulation tier, the board check and its tooling tests, the arithmetic sweep, the placement and critical routing history of every board that records a placement
task fw:build      # the environments only
task fw:check      # the build-time checks only
task fw:test       # the control-logic and plant-model tests, and the tests covering the checks
task fw:run        # every host executable, against the descriptions its structure ships
task fw:emulate    # the target build's own artefact, executed against models of the peripherals it drives
task docs:check    # the generated component documents against regenerated output, then the real machine record's tests; task docs:regenerate rewrites the documents
```

The emulation tier (`task fw:emulate`, and `check:round` and `fw:verify` when they run it) needs the emulator and the pinned register description first: run `task fw:emulate:provision` once in a fresh checkout. The runners refuse a missing or changed description and name that task; only provisioning fetches.

Verification runs at two cadences. A build round runs `check:round` once, the
task this project declares for a build round, and it is the only verification a
change gets before it merges; there is no separate pull-request gate. It runs
each verification unit whose inputs changed since it last passed on this
machine. A unit is the smallest piece of verification that runs in a process of
its own: a build, a build-time check, a firmware unit-test suite, a test file of
the tooling, a host executable's run under the sanitizers, an emulation test
module, the pre-order check of one board design and the like. Each declares
what it reads, in its tier's `verification-units.yaml` or, for a test module, in
its own `UNIT_READS`, and [`tools/unit_reads.py`](tools/unit_reads.py) reads the
declarations, following each module's imports and the products it consumes.
[`tools/unit_passes.py`](tools/unit_passes.py) keys each unit on the content of
every file it reads as the working tree holds it (uncommitted edits and new
files that are not ignored included), whether git tracks each, the list of
them, its declaration, the round gate's own selection code and the versions of
the tools it names, and the round runs the unit unless a pass younger than
seven days is recorded for that key. A pass is recorded only after the unit
passes. The passes are kept in `.git/verification-passes` (under the clone's
common git directory, so every worktree of the clone shares them; they never
leave the machine) and dropped after seven days; `task check:round -- --fresh`
disregards them and runs every unit. A unit whose declaration cannot be read,
names a missing path or an unknown product, or declares nothing runs in every
round and is named; an unreadable store runs every unit. The gate keeps no list
of paths of its own.

The units run tier by tier, each through the runner its kind declares in its
tier's declaration file, told exactly which units to run: the host tier (the
builds of `task fw:build`, the build-time checks of `task fw:check`, the
firmware's unit-test suites through `tools/run_host_tests.py --suite` and the
tooling's test files through `tools/run_tool_tests.py --only`, both of `task
fw:test`, and the host executables through `tools/run_host_artefacts.py
--environment`, of `task fw:run`), the component documents (below), the
emulation tier (the test modules of `task fw:emulate`), the board tier (the
frozen-pass check, then the pre-order check one design at a time, then the
board tooling's test files, which need KiCad, the rasteriser and a monospaced
font, without those that run the seeded-fault proof, which stays on demand;
[`../hardware/README.md`](../hardware/README.md) gives its account) and the twin tier (one unit per test file). A product a
selected unit consumes, such as a build whose output a check reads, is built
first, even when its own build unit is skipped. A tier with no selected unit is
not started. A first round on a machine with no recorded pass runs every unit
and needs every tool; once passes are recorded a round needs only the tools of
the units it selects, and a selected unit whose tool is missing or too old stops
the round naming the tool. The complete verification holds every unit to what
it declares it reads: `task fw:host-closure` runs the host tier in a closed
tree, a git repository holding only the tracked files among the union of the
host units' declared inputs (`--include-untracked` to the tool also takes new files not yet
committed, for a probe before commit), and `task fw:unit-reads` judges each
unit's declaration against what it was seen to read and each build's compiler
dependency output, so a unit that starts reading anything else fails at night
rather than being skipped by a round. The selection saves time; it is not a
trust boundary against whoever controls the tree it runs in, and a change that
escapes it meets the reviews before it merges and the nightly complete
verification after.

After the tiers the round runs the mutation sweep restricted to the mutants on
the lines the branch changes in the sweep's population, and never the full
sweep. What changed is measured from the branch's merge-base with `origin/main`,
against the working tree, so uncommitted edits and new files count.
`origin/main` is the repository's own remote-tracking copy, not fetched. A
changed line is a line on the new side of a zero-context diff from that
merge-base to the working tree, and every line of a new file not yet committed;
a file with any hunk counts as changed, one that only deletes lines or is
deleted outright included. The diff options and environment that shape a hunk
are pinned; a content filter a repository declares in its gitattributes is the
repository's own and is applied, and this repository declares none for the
sweep's sources. A line the mutation tool's own changed-lines mode takes in
beyond those is run but not drawn. Which files are in the population is the
sweep's own derivation from the tree, as for the full sweep. Everything a
changed file now carries is listed without running it, and only the mutants on
changed lines are run, so a one-line change does not run the hundreds of
mutants its file carries; a changed file whose mutants are missing rather than
absent fails the round as a sweep that could not look. A survivor on a changed
line is judged against `mutation_triage.yaml` as the full sweep judges it, and
every judgement about a changed file is checked against everything that file
now carries, so a judgement stranded by moved or deleted lines fails the round
rather than the next night. A branch changing no line in the population runs no
sweep and does not need the mutation toolchain; one that does needs LLVM 19 and
the matching Mull package, and fails the round on a host without them. When the
gate cannot tell which lines changed, as when there is no remote-tracking
`origin/main`, the tiers still run, and the round then fails, naming the cause
and what to do: it cannot clear the change as touching no plant line, and it
does not run the full sweep instead. A file whose own lines alone cannot be read
fails the round that way only when it is in the sweep's population. A branch
that edits only the triage record, or removes a test that killed mutants on
plant lines the branch does not change, changes no line the sweep is restricted
to, so what that does to the sweep is looked at only by the nightly.

A failing unit stops the round, and the units after it and the sweep are not
reached. The closing lines, printed after the sweep, state the whole round's
verdict, each a plain statement that can be read on its own: for each tier,
every unit that ran and whether it passed, every unit skipped with the time of
the pass it relied on and the time it saved, read from the per-unit durations
file (`unit-durations`) of the last nightly that ran in full, fetched by run id
(`tools/daily_status.py --durations`), or why that time is unknown, and every
unit not reached; a unit that reads a file from the last commit and so verified
the committed version of a file the working tree changes is named with the
file; and whether the sweep ran, was skipped because no changed line is in its
population, or could not run, with how many changed lines it covered and whether
it found a problem or could not look. Its exit status is the verdict.

The component document check (`task docs:check`) is a unit of its own in the
round, between the host and emulation tiers, run when anything the document
generator lists as read changed since it last passed (`task docs:reads`, which
holds every path the documents cite as well as every file they are drawn from,
the tables of the machine's folder under `tables/` among them, the register of
dated records (`tables/dated-records.yaml`) and the note templates under
`templates/`). Each test file over the real machine record
(`firmware/tools/record_tests`, run through `run_tool_tests.py --tests` after the
check of the documents) is a unit of its own beside it, selected by what it
declares it reads; those tests are not host-tier tests and `fw:test` does not
discover them. Their output goes to standard error, so `task docs:check --
--format json` still prints one JSON document. It needs PyYAML.

The complete verification, `fw:verify`, runs nightly against `main` and runs
every unit, whatever passes are recorded: the component document check, the host
tier, the emulation tier and the board check and its tooling tests, all
unconditionally, the full sweep of the plant model's arithmetic, then the circuit proof check (`sim:circuit-proof`, which holds each board's simulation decks to its schematic's values and to their committed results with ngspice 47 built on the runner; the round never runs it), then the signal study check (`sim:signal-study`, which holds each board's signal study to the board files its manifest pins and, with ngspice 47 and a C compiler, to its committed figures; the round holds only the pinned hashes, in the board tooling's tests), and, after it, the placement and critical routing history of every board whose tracked layout plan holds a placement section (`hw:history:all`, which needs the whole history and refuses a shallow clone; the round never runs it). It stays the single declaration of every gate, and
the round hands the task runner the same tasks rather than copies of their
commands. Unlike the round it does not stop at a failure: every gate runs to
completion, the run fails naming every gate that failed, and its closing lines
name every gate that ran and every gate left out. A gate can be left out by
name, and a name that is not one of its gates is refused:

```sh
task fw:verify -- --leave-out fw:sweep   # every gate but the sweep; the closing lines say it was left out
```

`.github/workflows/nightly-verify.yml` runs it on hosted runners every night on a
changed `main` and at least weekly (below), and on manual dispatch, installing KiCad, the rasteriser and a monospaced font
first for the board gates, and leaving the sweep out of that job and running it as the
sharded sweep workflow in the same run instead. The night fails if any gate or
any shard does, and its run history is the record of what `main` last verified.

A night that would repeat a verdict already held ends early. A first job
(`firmware/tools/nightly_carry.py`) reads the workflow's own run history, and a
scheduled night is carried, not run, only when the newest completed run
succeeded, `main`'s head is the commit the newest full pass (a run whose gates
job succeeded) verified, and that pass began at most seven days ago. The night
then skips every other job, and a job of its own names the pass it carried.
Every other night runs in full: a changed `main`, a pass more than seven days
old, a newest run that failed or was cancelled, no earlier full pass, and a
history that cannot be read. A run started by hand always runs in full. The
seven days exist because some checks change their answer with no change to
`main`: a record's age is judged against the date, and the tools a hosted runner
installs drift. A carried night is not a full pass, so the age that counts is
the original pass's. `task check:daily` reads a carried night as green with the
commit and link of the full pass it carried and says it was carried; a carried
night whose pass it cannot find is unknown.

The nightly builds the host tier with each compiler a supported host defaults
to, chosen by no setting: the job running the gates is on Ubuntu and builds with
GCC, and a second job on a macOS arm64 image runs `task fw:build` alone and
builds with Apple clang. The strict warning settings in `platformio.ini` treat a
conversion as a failure, and the two compilers do not reject the same ones, so a
narrowing one accepts fails that night instead of reaching a contributor on the
other platform. A build round compiles with whatever the machine it runs on
provides, so it needs no second compiler installed. The host-tier unit tests
also compile every source of the project's own under those settings with each
GCC and each clang found on the machine running them, and report a family the
machine lacks as skipped, with the reason, not as passed.

The emulation tier needs an emulator and the vendor's register description,
neither of which is committed. They are fetched, pinned by digest, into
`.tooling` by:

```sh
task fw:emulate:provision
```

Run it once in a checkout before `fw:emulate`: the tier never fetches the register
description itself and refuses to run without the pinned one. It does fetch the
emulator if that is not there. What the tier establishes, how the
peripheral models are written, and why a run is only evidence about the artefact
the target build wrote are all in [`emulation/README.md`](emulation/README.md).

Two more run on demand, in neither the round gate nor the nightly complete
verification: the board check's seeded-fault proof, `task hw:prove`, with the
tests that need it in the full `task hw:test`
([`../hardware/README.md`](../hardware/README.md)), and the property breaks:

```sh
task fw:mutate                    # break each guarded property, require its check to notice
task fw:mutate -- -k header       # only the mutations whose name matches
task fw:mutate -- --list          # name them without running
```

It edits sources in place and restores them, so it refuses to start when those
files have uncommitted changes, and it verifies the restore before reporting.

Three things make its answers mean something. Each command is run once before
anything is broken, because a command that already fails would make every
mutation under it look caught. A mutation counts as caught only when its command
reports having *found the problem* — these checks exit 1 for that and 2 for
being unable to look, and treating the second as a catch would be this tool
committing the failure it exists to detect. And because editing the build file
makes the build system discard every linked artefact, the artefacts are re-made
during the run and again at the end, so neither the next mutation nor the
next round or nightly run is left inspecting something that is no longer there.

It overlaps the tool tests under `tools/tests/` on purpose but does not replace
them: those drive each check against synthetic broken subjects in the host
tier, which both cadences run, where this drives the real checks against the
real sources end to end, which is what catches a check that is correct in
isolation and mis-wired in the build.

It is out of both cadences because it answers a question — are these checks
real — that does not change between commits the way the checks' own results do.
Run it when a check is added or reworked.

The second sweeps the plant model's arithmetic instead of the checks. It is the
last gate of `fw:verify` but the board history gate, as well as being runnable alone, so the complete
verification that runs nightly asks not only whether the checks pass but whether
the tests would notice the model being wrong. A build round's gate runs it only
restricted to the lines the branch changes, described above, and never in full:
the full population is the longest step by far, and most of it cannot have been
moved by a given branch:

```sh
task fw:sweep                     # alter every comparison and operator, require a test to notice
task fw:sweep -- --survivors-only # list what survived without judging it
```

The round's restricted sweep refuses `--survivors-only`, and every other flag
of the full sweep's own, beside the changed lines it is handed, so no flag
forwarded to it turns a run that judged nothing into a pass.

Where `fw:mutate` breaks named properties one at a time, this generates the
class those names are drawn from. Every comparison, arithmetic operator and
increment in the sources every structure shares, and in the equations of every
structure declaring that they describe a machine, is altered in turn and the
suite is run against each alteration. That population is read out of the tree
rather than listed anywhere: a structure joins it by declaring
`PLANT_STRUCTURE_MACHINE_CLAIM` as `PLANT_DESCRIBES_A_MACHINE` in its own header,
and `mull_sweep.py` refuses to run if a list reappears in `mull.yml` to override
it. The two answer different
questions, and the difference is the point: a list of specific defects that are
caught establishes exactly the members of the list, and says nothing about the
defects nobody thought to write down.

It needs LLVM 19 and the matching Mull package, which the rest of the round
gate and of the complete verification do not -- the round needs them only when
the branch changes a line in the population -- so the environments it compiles — `native_mutation`,
`native_fixture_mutation` and `native_boiler_mutation` — declare
`custom_mutation_sweep` in `platformio.ini`
and are left alone by the gates covering every host build. Those gates say so
when they skip one rather than passing over it silently. Both environments are
swept because a mutant counts as caught when *any* suite kills it: the sources
under `src/plant/common` are compiled into both structures' runners, and the
refusal of a command on an unanswered channel can only be triggered against the
fixture, which answers one channel of three.

The sweep is the one host build compiled without the sanitizers, deliberately.
A mutant that makes the program read out of bounds is stopped by
AddressSanitizer whether or not a test asserts anything, and counting that as
caught would credit the suite with noticing something the analysis noticed. The
question here is what the tests catch, so it is asked with nothing else
watching.

A mutant no test kills is not a defect until somebody has decided it could be
one. Some cannot change what the program does at all — a comparison at a
boundary where both branches give the same value — and writing a test to kill
one would mean asserting something untrue to move a number. So every survivor
is accounted for by hand in `mutation_triage.yaml`, as `equivalent`, as a real
`gap`, or as `analysis` for one whose only effect is a read or write outside
something, which no assertion can see and the sanitized build aborts on. The
sweep fails on a survivor nobody has judged, and reports it as an unreviewed
count rather than as a defect count, because which of the two it is is exactly
what has not been decided. It fails on a gap left standing, and on a judgement
about a mutant it no longer finds — the code that judgement was made about has
changed, so it has to be made again rather than carried forward.

Its first run found six real gaps and they were closed by tests, not recorded:
indented lines, a final line with no newline after it, the two refusals that
quote a line, the declared bounds being admissible values rather than the first
refused ones, and a value token longer than the loader can hold.

`.github/workflows/mutation-sweep.yml` runs it on hosted runners, sharded across
them, when the nightly verification calls it and when somebody starts it by
hand. Nothing in the toolchain discovery names a Homebrew path, but a
verification tool is only portable once it has run somewhere other than the
machine it was written on.

Set `PIO=/path/to/pio` if PlatformIO lives somewhere other than
`~/.platformio/penv/bin/pio`, and `MULL_CLANG`, `MULL_IR_FRONTEND` or
`MULL_RUNNER` if the mutation toolchain is somewhere the sweep does not look.

## What the checks enforce

Each is a standalone script, so the same check runs from the build and from the
task runner. Six of them also run automatically inside every `pio run`.

| Check | What it fails on |
| --- | --- |
| `check_header_neutral.py` | The seam header names a vendor symbol, or does not compile standalone against a freestanding compiler with no vendor include path. Runs inside every build. |
| `check_encapsulation.py` | A file under `src/control` reaches a HAL function, a CMSIS symbol, a peripheral instance, a device header, an include the check cannot resolve, a peripheral address, or assembly. Runs inside every build. |
| `check_sanitizers.py` | A source of this project's own reaches a host artefact without the sanitizers, or without the strict warning settings in an environment that could scope them to this project's sources, or the executable links no sanitizer runtime — failures that otherwise pass silently. Covers every host environment the build declares. |
| `check_direct_calls.py` | A seam call in a linked executable is indirect, or a seam operation the control logic references is reached by no direct call at all. Covers every host artefact the build declares. |
| `check_control_identical.py` | A control translation unit does not preprocess identically in both environments — which is how an environment-defined macro reaching the control logic is caught. |
| `check_plant_header.py` | A seam header names a structure, reaches into a structure's record, carries a function definition, or fails to compile standalone against *every* structure in turn. Run over `plant_model.h`, and over `plant_types.h`, `plant_support.h`, `plant_machine_claim.h`, `plant_origin.h`, `plant_budget.h`, `plant_robustness.h` and `machine_actuation.h` under `--vocabulary-only`, which drops only the requirement to declare an operation. Inspecting one and not the others would let the uninspected one clear itself. Runs inside every build. |
| `check_plant_encapsulation.py` | Anything outside `src/plant/` includes a structure's own header or names a field or function a structure owns. Runs inside every build. |
| `check_structure_selection.py` | A build that compiles the plant model names no structure, or names more than one. Runs inside every build, before anything is compiled. |
| `check_structure_exclusive.py` | A linked artefact is missing the structure it was built for, or carries a symbol belonging to another one — or a structure in the tree is built by no environment at all, and so is checked by nothing. Covers every structure. |
| `check_selection_refused.py` | A deliberately misconfigured environment — naming no structure, naming two, or mapping an actuation channel table short of the vocabulary it maps — builds anyway, leaves an artefact behind, or stops for a reason other than the one it declares. |
| `check_parameters_are_data.py` | One unchanged artefact run against two descriptions differing in a single coefficient produces the same trajectory twice, which is what a compiled-in coefficient does. |
| `check_actuation_declaration.py` | A structure declares no set of actuation channels, declares more than one, declares an empty one, or names a channel the machine's shared vocabulary does not carry. Runs inside every build, over every structure in the tree rather than the one the build selected. |
| `check_parameter_origins.py` | A description that claims a real machine carries a value with no origin, an origin of a kind the vocabulary does not declare, or a kind with no account behind it; a coefficient the structure requires is absent from it; or its statement of what it represents has fallen behind the coefficients and quantities it has to name. Also fails a vocabulary that no longer separates an estimate from a measurement, and a tree in which every description exempts itself, since that inspects nothing. Runs inside every build, over every description in the tree rather than the one the build runs against. |
| `check_assumed_error.py` | A description that claims a real machine carries a value with no assumed error against it, or one that is not a figure a value could be out by — absent after its marker, unreadable, negative or not finite. Also fails a vocabulary whose marker is the one that already introduces an origin, since an account runs to the end of the line and would swallow every figure, and a tree in which every description exempts itself, since that inspects nothing. Runs inside every build, over every description in the tree. |
| `check_robustness_declaration.py` | A behaviour the design commits to carries no class, carries two, or carries a word the vocabulary does not declare; a behaviour is declared twice; a class has nothing in it, which is a declaration that drew no line; or the artefact is absent or empty. Reads the classes out of `plant_robustness.h` rather than restating them. |
| `check_machine_claim.py` | A structure declares nothing about whether its equations describe a machine, declares it more than once, or declares something outside the vocabulary. Also fails a vocabulary that has grown a distinction beyond that one, and a tree in which no structure describes a machine at all, since the mutation sweep would then draw its mutants from an empty population. Runs inside every build, over every structure in the tree rather than the one the build selected. |
| `check_support_status.py` | A structure declares no support status, declares one outside the vocabulary, claims hardware verification without citing it, or is documented with a status its own header does not claim. Also fails a vocabulary that has grown a distinction beyond whether hardware has verified the structure. Runs inside every build, over every structure in the tree rather than the one the build selected. |
| `check_pin_assignment.py` | The firmware's channel-to-pin assignment differs from a pin allocation record: a channel the firmware assigns that no record entry names, a record entry naming a channel the firmware does not assign, a channel on a different pin than the record names, a channel named twice, or two channels on one pin; a record that cannot be parsed, repeats a key, names no channel, or has an entry naming a channel without a usable `controller_pin`; or firmware in which no pin table is found. `fw:check` runs it against the main board's pin allocation record (`hardware/sunbeam-em7000/main-board/pin-allocation.yaml`); its tests run in `fw:test`. |
| `check_sensor_assignment.py` | The firmware's sensor-channel-to-pin assignment differs from a pin allocation record, through the controller's converter-input map: a channel the firmware assigns that no record entry names, a record entry naming a channel the firmware does not assign or states as wired to no input, a channel whose converter input resolves to a different pin than the record names, a converter input the map does not list, a channel or converter input named twice, or two channels on one pin; a map or record that cannot be parsed, repeats a key or lists nothing to compare; or firmware in which no converter-channel table is found. `fw:check` runs it against the main board's pin allocation record and converter-input map (`hardware/sunbeam-em7000/main-board/pin-allocation.yaml` and `controller-input-map.yaml` beside it); its tests run in `fw:test`. |

`check_pin_assignment.py` compares the firmware with whichever pin allocation
record it is given, so a board and the code that drives it cannot disagree about
which output is which:

```
python3 tools/check_pin_assignment.py --firmware <source> --include-dir <dir> --record <pin-allocation.yaml>
```

It reads the output line table out of the
firmware source, the positional array of lines in the order of the channel
vocabulary's enumerators. Each entry states its own port, pin and drive form (a
timer channel such as `OUTPUT_DRIVE_TIM1_CH2`, or a plain output), so channels
on different ports and driven in different ways are each read where they are
stated. It writes each pin as the port letter then number, as in `PC6`. It
matches each channel to the record entry whose `firmware_channel` names it, and
compares the port, pin and drive form with the entry's `controller_pin` and
`firmware_drive` (a timer channel written `TIMn_CHm`, or the word `output`). It
takes no part in the rest of the record, which the board check holds. It also
refuses a different timer or channel, an alternate function naming a different
timer, a timer field disagreeing with the drive form, a channel named twice, a
shared pin, a table shorter or longer than the enumeration, and an entry whose
port, pin or drive cannot be read. Each failure names the channel and both
sides where both exist. Exit status is 0 when the assignment matches, 1 when it
does not, 2 when the check could not inspect its input. It covers the output channels; `check_sensor_assignment.py` covers the sensor
channels. It needs PyYAML (`pip install pyyaml`, or the `python3-yaml` package), as the mutation sweep does: without it the check exits 2 and says it
could not inspect, which is not a pass, and its tests require PyYAML rather than
skip. Its tests use synthetic firmware, vocabulary and records only.

`check_sensor_assignment.py` is the sensor half of that comparison:

```
python3 tools/check_sensor_assignment.py --firmware <source> --include-dir <dir> --record <pin-allocation.yaml> --map <controller-input-map.yaml>
```

A sensor channel is held on a converter input, which names a controller pin
only through a map specific to the controller. It reads the firmware's
converter-channel table, the positional array of converter inputs in the order
of the sensor channel enumeration, resolves each input through the map's
`inputs` list (`converter_input` as the firmware names it, `controller_pin`
written as the record writes a pin), and compares the result with the record
entries that carry a `firmware_sensor` key, leaving every other entry to the
checks that own it. It also reads the firmware's `sensor_adc_channel[]` and
`sensor_input_pin[]` tables, and fails when the pin the firmware states for a
channel differs from the map's, when a pin is stated for a channel wired to no
input, or when none is stated for a channel that has one. A channel the firmware states as wired to no input is not an
assignment, so a record entry naming a pin for it fails. It uses the output pin
check's strict reader, exit statuses (0 matches, 1 mismatch, 2 could not
inspect) and PyYAML requirement, and its tests use synthetic firmware, maps and
records only.

`check_store_sector.py` holds the linked target image to where its
non-volatile store is:

```
python3 tools/check_store_sector.py --elf .pio/build/stm32/firmware.elf
```

The hardware seam keeps its records in flash sectors the linker script
`boards/stm32h743vit6_image_in_bank1.ld` holds back from the image, in the bank
no part of the image is in, so erasing one never stalls the code the control step
runs from: the mains channels' calibration record in one 128 Kbyte sector, the
fault log in two and the start log in two. The fault log and the start log are
append-only logs of 32-byte entries (`src/hw/common/fault_log.c`), a sector of
a log erased only when the other is full and only with load power released,
started and polled over later passes. The builder reads them without the firmware
source: `tools/decode_fault_log.py --help` gives the base address, the regions'
offsets and an example read of the real board's bank 2 with a free tool, and the
simulated machine's runner writes the same image with its `flash` command. The
check reads each region's bounds from the image's own symbols, fails when any
region is not the sectors it should be, or the regions overlap or lie in more
than one bank, fails when any allocated section or any
loadable segment, by run or by load address, lies in that bank, and fails when
the image does not carry the calibration write function the builder calls over
the debug probe. Exit status is 0 when the image passes, 1 when it does not, 2
when the file is not an ELF image it can read; its tests use synthetic images.

The plant model's invariants are additionally exercised across the range each
coefficient declares admissible, rather than at the one nominal value. The
bounds are discovered through the seam by offering a description and seeing
whether it is accepted, so the test cannot drift from what the structure
declares and does not have to name a structure symbol to read them. That test is
what found an initial state which was not an equilibrium of the structure's own
equations — invisible at the nominal ambient, which sits below saturation.

Each check fails rather than passes when it cannot find what it is meant to
inspect. A check that inspects nothing must not report success. The
encapsulation checks apply the same rule to file kinds: they inspect every file
under their subject except a listed set they know a build never compiles, so a
C++ or assembly source dropped into a directory the build filter takes
wholesale cannot walk past them.

The plant checks carry that further, because several of them can only fail if
there is something to fail against. `check_plant_header.py` refuses a tree with
fewer than two structures, since compiling against one cannot distinguish a
neutral header from one written for that structure.
`check_structure_exclusive.py` refuses a tree with fewer than two, and refuses
one where two structures declare the same names — in either case there is
nothing to exclude, and it would pass whatever the artefact contained.
`check_structure_selection.py` treats a source filter it could not resolve as an
error rather than as "this build compiles no plant source".

What a structure owns is read out of the structures themselves rather than
listed in the tools: `structure_symbols.py` derives each structure's fields and
declarations from its own header, so a structure that gains a coefficient does
not need a check to be updated to keep covering it.

## What the gates cover, and how they know

A gate handed the name of what it covers checks what somebody remembered to
name, and a green build looks identical either way. So the gates whose subjects
are a set that grows with the tree discover them instead. `build_environments.py`
reads `platformio.ini` — resolving `extends` and `${section.option}` the way the
build system does — and answers which environments produce a host artefact,
which link this project's own entry point, which run tests, and which structure
each one selects. `run_host_artefacts.py` and `run_host_tests.py` use the same
answers to run what was built, since a sanitizer reports nothing until the code
runs and tests that never ran leave nothing behind to notice. `run_host_tests.py` also requires every
structure in the tree to have an environment running tests against it, and every
suite in the test directory to be one some environment would run: with more than
one test environment, one of them quietly ceasing to run — or a suite no
environment's `test_filter` takes in — is invisible in a count of what passed.
The matching requirement for artefacts is `check_structure_exclusive.py`'s,
which reports a structure no environment builds one for.

Properties a gate must not guess at are declared in `platformio.ini` beside the
environment they describe, with the reason as the value: `custom_must_not_build`
on the configurations required to be refused, which cannot also be required to
build cleanly; `custom_strict_flags_exemption` on the environment that compiles
the test runner's generated support file through the same path as this project's
sources, and so cannot scope the warning settings to ours alone; and
`custom_embedded_description` on a build for a board, naming the description its
artefact carries compiled in. The exemption is honoured only on an environment
that really does compile foreign sources that way, so it cannot become a way of
turning the settings off where they could be kept.

A configuration required to be refused may also declare
`custom_must_not_build_marker`, naming what its own refusal has to print. More
than one check can stop a build, and a marker-blind gate would keep passing
after the check an environment exists to exercise stopped running at all —
`check_selection_refused.py` reads each environment's own marker rather than
one shared string. An environment naming none is read as expecting
`check_structure_selection`, which is what every misconfigured environment
declared before this option existed.

Four gates keep their named subjects, because there the names are the content of
the check rather than a list to forget: the two plant-header checks (one header
is a seam, the other a vocabulary, and the obligations differ),
`check_control_identical.py` (comparing that pair is what it compares),
`check_selection_refused.py` (a forgotten name there fails loudly rather than
quietly), and `check_parameters_are_data.py` (it needs two descriptions
differing in a single coefficient before it can conclude anything).

Every discovering gate fails when it discovers nothing — no structure, no
artefact, no environment — because a gate covering an empty set reports success
in exactly the way a gate nobody ran does.

## Showing that every unit's declaration holds

Each verification unit declares what it reads, and the build round selects units
by those declarations, so a declaration that leaves out a read is a defect the
round cannot see. The complete verification holds them (`task fw:unit-reads`, the
last gate of `task fw:verify`, judging what the gates before it saw each unit
read); this is how a change to the declarations, or a new unit, is shown to pass
before it merges. There is no wait for `main`: the nightly workflow is started by
hand against the branch.

1. Push the branch, then start the workflow on it, from the repository's Actions
   page ("Run workflow", choosing the branch) or with
   `gh workflow run nightly-verify.yml --ref <branch>`. A run started this way
   records everything below; a scheduled night, which has no base to compare with,
   records what steps 2 and 3 describe and says it has no base for step 4.
2. The run passes only when the gates job passes: no unit without a declaration,
   no repository file read outside a unit's inputs, no build whose compiler
   dependency output names a file outside its declaration, no repository script
   started where it cannot be observed (its environment without the observer's
   hook or variables, or `-I`, `-E` or `-S`, unless a tool's own interpreter runs
   it for a unit declaring that tool), and no failure of the closed-tree run of
   the host tier. A failure names the unit and the file; fix
   the declaration (or the unit), not the check, and start the run again.
3. The `unit-durations` artifact of the run, looked up by run id, holds each
   unit's and each product's measured duration. Its `slow_with_fast_tests` list,
   every unit whose own tests took under ten seconds but whose run, setup
   included, took more than thirty, must be empty; a unit named there has setup
   that belongs in a product (`firmware/tools/unit_products.py`).
4. The `test-identifiers` artifact holds the record that restructuring removed no
   test: the identifiers each suite held at the branch's merge-base with
   `origin/main` and on the branch, with every difference a move naming the old
   identifier and the new (`firmware/tools/suite_identifiers.py`; the moves are
   in `firmware/tools/test-identifier-moves.txt`). It must read `"ok": true`.
   The same record can be taken by hand, which loads every test module of both
   trees: `python3 firmware/tools/suite_identifiers.py record --base
   "$(git merge-base HEAD origin/main)"`.
5. The reads the board tier's path selection used to miss are each declared by
   the units that read them: `python3 firmware/tools/unit_reads.py` lists every
   unit's inputs, and
   `python3 firmware/tools/unit_reads.py | awk '/^UNIT/{u=$3} $1=="<path>"{print u}'`
   names the units declaring one path, for the board design method, the
   manufacturer record, the nightly workflow declaration, the folders the cutover
   check walks, the four records the board check reads by name (derating policy,
   pin limits, board rules and manufacturer limits) and the designs the
   proof-design tests read from the last commit (listed with the mark
   `read from the last commit`). The run's observed reads confirm that no unit
   reads one it has not declared.

## What the machine carries

A host build opens the description it is exercised against; the machine has no
filesystem to open one from. So the description travels inside the artefact:
the build renders `params/thermoblock.params` into the build directory as an
array of bytes, one translation unit under `src/app/stm32/` compiles it, and the
entry point hands those bytes to the plant seam's own loader. There is no
second parser, and a description that loader refuses leaves the machine without
a model rather than running on defaults.

Rendering the bytes from the file is not an argument that they are the right
bytes. Three things can put a description into an artefact that nobody verified
— a build naming a different one, a rendering left behind by an incremental
build, and a variant sitting in `params/` beside the intended one — and none of
them has a symptom on the machine, because predictions that stop matching
observation look exactly like a machine that has drifted. So the rendered bytes
are compared against the description the host tier is pinned to through
`REFERENCE_DESCRIPTION_PATH`, before anything is compiled, and the build stops
when they differ.

The artefact is then read after linking, which is a separate question from all
of the above. The linker discards what nothing reaches, and nothing on the
machine drives the model yet — the estimator that will hold an instance of it is
a later unit of work. An artefact the equations were dropped from passes every
check made before it exists: the build succeeds, the description is still
carried, and the maths those equations call into stops being needed, so a
toolchain that could never have resolved it is not asked and appears to have
answered. The operations `include/plant_model.h` declares are therefore named to
the linker as wanted, read out of that header rather than listed anywhere, and
`check_target_carries_model.py` establishes they survived.

## The target controller

The target environment names the controller the machine is built on: the
STM32H743VIT6, an Arm Cortex-M7 in the 100-lead LQFP package with 2 Mbyte of
flash. The installed platform carries no definition of the bare part in that
package, so the project carries its own, `boards/genericSTM32H743VIT6.json`;
nothing outside this tree is needed to build the target. The seam's
implementation converts at the part's 16 bits, and the arithmetic from a count
to the value the control logic receives sits in a file naming no vendor symbol,
so the host tests drive it. The build asks for no hardware floating point. The
converter is clocked from the board's 8 MHz crystal, calibrated for offset and
linearity during initialisation, and sampled with the settings the converter
resolution and settling record states; a read of a channel sooner than the
record's repeat interval is reported as failed.
A drift detector in the emulation tier (`emulation/tools/converter_drift.py`)
compares the record with what the target binary is observed to apply on each
silicon revision: the converter clock, booster, boost mode, sample times, what
one read converts and how soon each channel may be converted again. It reads
behaviour, not how the source is worded. `tools/check_converter_settings.py`,
run in `fw:test`, keeps what needs no binary: every converter channel's pin has
a record entry, and the record states values the part supports. The seam also
sets up SPI3, the serial port the two temperature converters and the mains
measurement chip share, and sends nothing on it: a mode 1 master with 8-bit
frames, its three chip selects driven high before it is enabled, every pin at the
lowest output speed with the high-speed-at-low-voltage option off, and its kernel
clock the 8 MHz crystal divided by 4, so 2 MHz. The routed board's signal study
asks for SCK and MOSI at the Low output speed, which it grades on the controller
maker's IBIS model, and a clock of 4 MHz or lower. A comparator in
the emulation tier (`emulation/tools/serial_bus_settings.py`) reads the speed,
option, kernel clock and prescaler registers the target binary leaves, and fails
any output speed on SCK or MOSI but Low, the option on, a clock above 4 MHz or
one it cannot work out. A finding on the speed quotes the datasheet's published
maximum rise and fall time for the setting found (DS12110 Rev 11, Tables 53 and
150, 10 pF row, 2.7 to 3.6 V) as context; no edge time is a limit.
`tools/check_serial_bus_settings.py`, run in `fw:test`, holds the
cited figures, the crystal the build declares and the pins the comparator reads
to their sources. The system and bus clocks are left at the device's reset
configuration until the board is brought up. Retargeting touches `src/hw/stm32/`, the build configuration, the
board definition in `boards/` where the installed platform has none for the
part, the core `tools/check_plant_arithmetic.py` requires of every plant object
of a target build, and the emulation tier in `emulation/`: the machine
description, the peripheral models, the register description pinned in
`tools/pins.json`, and the scripts. It touches no control logic, which is the
seam's own property.
