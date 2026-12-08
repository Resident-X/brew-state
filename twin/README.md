# Machine twin

A 3D model of the espresso machine, viewed in a browser, whose gauges, indicators and buzzer follow a published machine state. It can show a simulated machine and the real machine side by side.

- `model/` builds the model with Blender and writes it, with a manifest of its moving and labelled parts, into `web/assets/`.
- `web/` is the viewer: static files, ES modules, no build step.
- `bridge/` drives the viewer from the firmware's own control, estimator and plant sources built for the host (see the last section).
- `tools.py` finds the tools below and holds them to their minimum versions.

## Tools

| Tool | Minimum | Needed for | Named by |
| --- | --- | --- | --- |
| Blender | 5.3 | building the model and its tests | `BLENDER` (default `blender`; on macOS usually `/Applications/Blender.app/Contents/MacOS/Blender`) |
| KiCad (`kicad-cli`) with its stock 3D model library at the same version | 10.0 | exporting the boards and the model tests | `KICAD_CLI` (default `kicad-cli`; `hardware/README.md` gives its usual place on each system) |
| Node.js | 24 | the viewer's tests | `NODE` (default `node`) |
| PlatformIO and the C compiler the firmware's host environment uses | as the firmware's host tier | building the bridge and its tests | `PIO` |
| Python | 3.9 | every command here | `python3` |
| git | | finding the board designs | |

These minimums are the releases the twin was verified on. A missing tool, or one older than its minimum, stops the command with a line beginning `CANNOT RUN |` naming it, and exit status 2. The model, the board exports and the manifest are generated files and are not tracked (`twin/.gitignore`).

## Build the model

```sh
# 1. Export the controller boards from their committed designs to web/assets/boards/
task twin:boards        # python3 twin/model/export_boards.py --kicad-cli "$KICAD_CLI"

# 2. Build the machine and write web/assets/machine.glb and web/assets/manifest.json
task twin:build         # python3 twin/model/build.py --blender "$BLENDER"
```

**The boards.** `export_boards.py` takes every board design git tracks under `hardware/sunbeam-em7000/` (a `.kicad_pro` with its `.kicad_pcb` beside it), so a board joins the twin by being committed. Each is exported with KiCad's own command-line 3D export (`kicad-cli pcb export glb`) to `<board>.glb`, and beside it `<board>.json` records the layout file's path and sha256, the outline read from its Edge.Cuts layer, the command, the `kicad-cli` version, the export file's own sha256 (`glb_sha256`) and the listed models the board uses (`absent_library_models`). Nothing is added from outside the design and KiCad's own library. A 3D model the design names that KiCad cannot find fails that board's export, naming the part and the model, and leaves no export of it. The one exception is a model KiCad's own library does not hold although its stock footprints name it: four are listed by name in `ABSENT_FROM_KICAD_LIBRARY` (`Fuse.3dshapes/Fuse_1812_4532Metric.step`, `Fuse.3dshapes/Fuse_Schurter_UMT250.step`, `Fuse.3dshapes/Fuse_Littelfuse-NANO2-451_453.step` and `Oscillator.3dshapes/Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm.step`), and the build refuses a record naming any other, each counts only when the design names it under KiCad's 3D model library (its path variable, or the library folder that variable resolves to), and the export prints each one it allowed. The same file name under the project's own folder, or anywhere else, still fails. `kicad-cli` is found and version-checked by the board check's own routine. `--out DIR` writes elsewhere, `--root REPO` exports another repository's designs, `--no-copper` leaves out tracks and zones.

**The model.** `build.py` is one command: from plain Python it finds Blender, checks its version and runs itself in Blender headless from a clean start (`blender -b --factory-startup -P twin/model/build.py -- ...` does the same directly). It loads the part modules in order, `exterior` (the outside), `panel` (the panel and its fittings), `internals` (the parts inside the casing) and `boards` (the controller boards), all sharing the conventions in `model/common.py`, and writes one Draco-compressed binary glTF file and the manifest. The board exports are imported into `machine.glb`, so the viewer loads one model file. The front badge carries the project's name and the back panel the Staircase mark, from the repository's own artwork; no maker's name is on the model.

The build fails, exiting 1 and naming the module at fault, and leaves no `machine.glb` or `manifest.json` behind, when:

- a module fails to load or build;
- a part or tube any module other than `exterior` and `panel` builds leaves the body's volumes, which the build checks itself once all modules have built, so a module need not call the check (the volumes come from `exterior` alone);
- a manifest entry is of a kind, or names an input or a control, outside the contract;
- a manifest name has no object in the scene;
- a board design git tracks has no export or record, its layout file differs from the one exported, the export file is not the one its record describes (`glb_sha256`), its imported body differs from the recorded outline by more than 0.5 mm, or the twin has no mounted position for it. Each of these names the board and `task twin:boards`.

The main board sits on its enclosure's bosses by its mounting holes, as the machine record gives them. Where the record gives no position (where the enclosure and the heater wall board sit in the body, and every part inside the casing) the position is an estimate, marked as one in the module. Options: `--out DIR`, `--boards DIR` (default `DIR/boards`), `--root REPO` (the repository whose tracked designs the boards are checked against), `--render` for review renders, `--only exterior,panel` to build some modules (refused without an explicit `--out`, so a partial model never lands in the default folder), `--extra DIR` to add the modules in a folder (the tests use it to seed failures).

## Serve and open the viewer

Browsers do not load ES modules from `file://`, so serve the folder:

```sh
cd twin/web && python3 -m http.server 8000
```

Open `http://localhost:8000/`. Any static file server works.

URL parameters:

| Parameter | Effect |
| --- | --- |
| `?pane=simulated` or `?pane=real` | One pane instead of two side by side |
| `?panes=simulated,simulated` | The panes to show, in order. Two simulated panes, each with its own scripted stand-in, show the layout with both sides moving. |
| `?explode=1` | Start with the casing exploded |
| `?view=front\|panel\|inside\|operation\|boards` | Starting camera view |
| `?casing=solid\|ghosted\|hidden` | Starting casing mode |
| `?assets=<dir>` | Folder holding `machine.glb` and `manifest.json` (default `assets`) |
| `?source=live` (and `&live=<base-url>`) | The simulated pane shows a running simulated machine over HTTP instead of the scripted stand-in (see below) |
| `?weight=1` | The stand-in also publishes a drip-tray weight |
| `?readouts=1` or `0` | Start with the value readouts on or off |
| `?script=faults` | The stand-in cycles through out-of-water, a fault and a heater whose mains confirmation contradicts its command, so those displays can be looked at |
| `?script=off` | The stand-in waits for panel input instead of running its cycle unprompted |

In a pane: drag to orbit, scroll to zoom, right-drag to pan. **Casing** cycles the casing solid, ghosted, hidden. **Explode** slides the casing pieces apart. **Front / Panel / Inside / Operation** fly the camera (**Inside** and **Operation** ghost the casing and turn the readouts on; **Operation** frames the water path from tank to group and the steam path); **Boards** shows each board in turn by itself, square on; any other view brings the machine back. Hovering a part inside shows its name. The buzzer marker lights while the buzzer sounds; **Buzzer sound** in the top bar turns the beep on (off to begin with).

### Offline use

The viewer's rendering library is loaded from the network: it imports three.js r170 (MIT licence) from the jsDelivr CDN through the import map in `web/index.html`. `machine.glb` is exported with Draco mesh compression (`KHR_draco_mesh_compression`), so the viewer also fetches the Draco decoder from the same pinned three.js version, at `examples/jsm/libs/draco/gltf/` under the import map's `three/addons/` entry.

To run without a network, vendor three.js beside the viewer (from the `three` npm package: `build/three.module.js` and the `examples/jsm/` folder, which includes `libs/draco/gltf/`, with their licences) and point the two import map entries at the local copies. The decoder path follows the `three/addons/` entry, so nothing else needs changing, and nothing else is fetched from outside.

## What is real and what is a stand-in

- **The model** is drawn by the scripts in `model/`, to nominal outside dimensions until measured ones are recorded; the boards are the committed KiCad layouts.
- **The default state stream is a scripted stand-in.** `web/state-source.js` defines the `StateSource` interface the viewer depends on and ships `MockStateSource`, the scripted stand-in machine (heat-up, ready, a brew, steam, hot water, off) with plausible numbers. It is not the firmware and not a physical simulation, and the pane it feeds says so ("scripted stand-in, not the firmware"). `?source=live` replaces it with `LiveStateSource`, which shows what the host bridge publishes (see the last section).
- **The simulated pane** is fed by that stand-in, and its keys and knobs feed the stand-in's panel inputs (power toggles, a cup key starts or stops the scripted brew, the steam knob turns steam on).
- **The real-machine pane** has no state stream connected and shows the machine at rest, until the increment that specifies the display-link protocol supplies a source that reads the machine's published state. It is never fed by the stand-in or by the bridge: `createPaneConnection` accepts for a pane labelled REAL MACHINE only a source that itself declares, as an own property, that it carries a real machine's state (`realMachine === true`); the idle source is the only shipped one that does. A source without the declaration, a wrapper around or a subclass of the stand-in or the live source, is refused with an error naming the pane.

## Rules the viewer's structure keeps

- **Fed only by published state.** A pane subscribes to one `StateSource`; each frame is turned into needle angles, indicator levels and the buzzer by a pure function (`computeScene` in `web/twin-core.js`). The renderer (`web/view.js`) draws that and nothing else.
- **The renderer cannot tell simulated from real.** It is never given the connection, its kind or its label, and a state frame carries no such mark.
- **The label comes from the connection.** A pane is built from `createPaneConnection({kind, source, panelInput})`. `kind` (`'simulated'` or `'real'`) alone sets the always-visible **SIMULATED** or **REAL MACHINE** label, which is drawn before the model loads and stays on a load failure.
- **A real pane's panel controls act on nothing.** A real connection has no `panelInput` at all, and `createPaneConnection` refuses one. Clicking a key there calls nothing; hovering says the control is inactive. No code path leads from the viewer to a real machine's panel, so the viewer cannot start a delivery or a routine on one.

### The interfaces a later increment implements

**State source.** An object with `subscribe(callback)`: it calls `callback(frame)` with each state frame (below) as the machine publishes it, and returns a function that stops the calls. That is all the viewer asks of it. The protocol increment supplies one that reads the machine's published state over the display link and passes it as `source` of the real connection in `web/main.js`; nothing else changes. Optionally `onStatus(callback)` reports `'connected'`, `'waiting'` or `'stalled'`, shown under the pane's label. A source must deliver an empty frame `{}` when its stream stalls, so nothing stale stays on screen, as `LiveStateSource` does after 2 s.

**Panel input.** An object with `press(controlId)` and `turn(controlId, value)` (a knob's `value` is 0..1): the control ids are the manifest's `control` names. Only a simulated pane is given one; `createPaneConnection` refuses a simulated pane without one and a real pane with one. The panel increment supplies one that delivers each press and turn to the simulated machine's panel inputs where a physical press would arrive. Until then the simulated pane's panel input is the stand-in's own, or, with `?source=live`, `LivePanelInput`, which posts to the bridge.

### State frame

The twin shows only what the machine publishes: what it measures, what it commands and what its own models estimate. It shows nothing the machine cannot know (the true water level, where the steam wand points, whether the portafilter is fitted); such parts stay at their modelled rest in every pane. A simulated pane shows no richer state than a real machine could publish. The view may exaggerate how a published quantity looks, so that pressure, temperature and flow read at a glance; it never shows one that is not published.

```js
{
  machine:      { state },                   // "off" | "heating" | "ready" | "brewing" | "steaming" |
                                             // "hot_water" | "needs_you" | "fault"
  delivery:     { volume, time },            // ml and s of the shot under way or just finished
  ready:        { coffee, steam },           // 0..1 warm-up progress of each side
  temperatures: { brew_outlet, steam_outlet, // degrees C in the line: delivered water, steam
                  coffee, steam,             // each thermoblock's casing
                  milk },                    // the wand sensor
  pressures:    { brew, steam },             // bar, in the brew line and the steam line
  flows:        { coffee, steam },           // ml/s: metered, or estimated from pump drive
  switches:     { steam, hot_water, tank_low },        // dial microswitches, tank reed
  confirms:     { heater_coffee, heater_steam },       // mains present at each element
  currents:     { mains },                   // amperes
  weights:      { drip_tray },               // grams; only a machine fitted with that load cell
  actuators:    { pump_coffee, pump_steam, heater_coffee, heater_steam,   // drive level 0..1
                  valve_three_way, valve_two_way },                       // on or off
  gauges:       { brew: 0.6, ... },          // id -> 0..1 of that panel gauge's sweep
  indicators:   { power: true, ... },        // id -> lit (bool) or brightness 0..1
  buzzer:       false,
  quality:      { "temperature.coffee": "measured", "flow.steam": "estimated", ... }
}
```

These fifteen keys are the whole frame. Every part and every id is optional. A manifest input such as `actuator.pump_coffee` reads `frame.actuators.pump_coffee`; the namespaces are `machine`, `delivery`, `ready`, `temperature`, `pressure`, `flow`, `switch`, `confirm`, `current`, `weight`, `actuator`, `gauge` and `indicator`. There is no knob position in a frame: the machine senses a knob only through its microswitch.

### Every input, with its class

The inputs a manifest entry may name, written once as `CONTRACT` in `model/common.py` and copied by the build into `manifest.json` as `contract`. This is the list of what the twin needs the display-link protocol to carry for each part to follow the machine. A test holds the viewer's kinds and input names to it.

| Class | Meaning | Inputs |
| --- | --- | --- |
| measured | what the machine's sensors report | `temperature.brew_outlet`, `temperature.steam_outlet` (in the line, °C); `pressure.brew`, `pressure.steam` (in the line, bar); `temperature.coffee`, `temperature.steam` (each thermoblock's casing, °C); `temperature.milk` (the wand's sensor, °C); `flow.coffee` (flow meter, ml/s); `switch.steam`, `switch.hot_water` (knob microswitches); `switch.tank_low` (tank reed); `confirm.heater_coffee`, `confirm.heater_steam` (mains at each element); `current.mains` (A) |
| delivery | what the machine reports of a delivery and of itself | `delivery.volume` (ml), `delivery.time` (s), `machine.state`, `ready.coffee`, `ready.steam` (0..1) |
| anticipated | sensing not yet fitted, shown only when published | `weight.drip_tray` (g) |
| commanded | what the controller drives its outputs to | `actuator.pump_coffee`, `actuator.pump_steam`, `actuator.heater_coffee`, `actuator.heater_steam` (0..1), `actuator.valve_three_way`, `actuator.valve_two_way` (on or off) |
| estimated | worked out by the machine's own model | `flow.steam` (ml/s, from the steam pump's drive) |
| driven | the firmware's own outputs to the panel | `gauge.brew`, `gauge.milk` (0..1 of the sweep); `indicator.power`, `indicator.one_cup`, `indicator.two_cup`, `indicator.manual`, `indicator.program`, `indicator.water` |

The panel controls a `button` or `knob` entry may name are `power`, `one_cup`, `two_cup`, `manual`, `program`, `steam` and `hot_water`. What each input means on the wire is the protocol increment's to settle.

**Nothing is shown without a published value.** When an input is absent the part shows nothing that asserts a state: a needle rests, a knob sits at its modelled rest, an indicator is dark, a flow or jet is off, nothing glows, nothing shakes, a readout has no line, and the tank water is not drawn at all. Malformed values are treated as absent and never throw.

**Measured, commanded, estimated.** `quality` maps an input name to `"measured"`, `"commanded"` or `"estimated"`: how the machine knows that value. The view shows the mark the machine gives and assigns none of its own. An estimate carries a small tilde wherever it appears, quiet enough that a display full of estimates stays calm; a value with no mark is never shown as measured.

`valve_three_way` is never closed: off, it joins the coffee block to the group; on, it routes to the hot water outlet. `valve_two_way` on means the drain path is open.

### What a pane shows

- **The headline**, the machine's own display, at the foot of the pane. It is built from the frame alone and leads with what an operator watches. Brewing: shot dispensed (ml) largest, time beside it, then brew pressure and in-line temperature, flow small. Steaming: milk temperature largest, then steam pressure and steam temperature. Hot water: volume, time and temperature. Heating: a progress bar for each side. Ready: a calm ready state, with the last shot's volume and time for as long as the machine goes on publishing them. Needs you and Fault are unmistakable, and a tank-low notice shows in any state. A figure that is not published shows a dash. With no `machine.state` published there is no headline at all.
- **In the model**: beads travel each tube's path in the direction of flow, faster, larger and closer together as the rate rises, and warmer in colour downstream of a hot block. Heat parts run from cool blue-grey through amber to glowing orange-red, with a halo when hot. A heater element shows live only when its mains confirmation is published on; a command and a confirmation that disagree draw a blinking outline. A ring grows, pulses and reddens with a published pressure (dashed only if the machine marked it an estimate). Jets thicken with their rate and warm with the in-line temperature; steam billows from the wand.
- **Readouts** beside the parts (Operation and Inside views, or the Readouts button), at the manifest's `readout` anchors, each joined to its part by a leader. Every value has its own caption ("9.0 bar pressure", "89 °C brew water"), so none sits under another quantity's name. A readout stands for its first input and is not shown when that one is unpublished. One led by a quantity the headline carries as its own (shot volume, milk temperature, tank low) is left out while the headline is showing.
- **Published state**, collapsed by default: every value under Measured, Estimated, Commanded or Unmarked, a dash for what is not published. A drip-tray weight has a row only when it is published.

### The scripted stand-in's rules

`MockStateSource` is the scripted stand-in, not the firmware. It publishes nothing a real machine could not, and a test holds its frames to the documented keys. Its rules are in a comment above the class in `web/state-source.js`:

- **Power** toggles on the power key. Off, every actuator is off and the blocks cool. Switching on refills the stand-in's water.
- **Heat:** each heater is driven in proportion to how far its block is below target (coffee 93 °C, steam 130 °C). The machine is ready once the coffee block casing reaches 90 °C; `ready.coffee` and `ready.steam` rise to 1 as each side warms.
- **Brew:** a cup or manual key, when ready, runs `pump_coffee` with `valve_three_way` off for 11 s (16 s for two cups or manual): 2.5 s of pre-infusion, then about 9 bar and 2 ml/s. At the end `valve_two_way` opens for 1.2 s and the buzzer sounds three times.
- **Delivery:** `delivery.volume` is the flow total and `delivery.time` the running time of the brew or hot water under way; both start from zero and hold afterwards.
- **Steam:** the steam dial sets `switches.steam`; `pump_steam` runs, steam pressure rises to about 2.5 bar, the steam and milk temperatures rise, and `flows.steam` (marked estimated) is about 0.6 ml/s.
- **Hot water:** the hot water dial sets `switches.hot_water`; `pump_coffee` runs at full drive with `valve_three_way` on, about 4 ml/s.
- **Mains:** `confirms` follow the heater commands; `currents.mains` steps with the heaters and pumps.
- **Tank:** a private amount of water that is never in a frame. When it runs out `switches.tank_low` goes true, the state is `needs_you` and no pump runs.
- **Weight:** not published, unless `?weight=1` asks for a drip-tray load cell to be shown.
- **Faults demo:** only with `?script=faults`; the ordinary stand-in never faults.
- **Script:** unless `?script=off`, it operates itself in a loop until a panel input arrives, which holds the script off for 45 s.

### Driving the twin from running software

`?source=live` makes the **simulated** pane show a machine whose software is running somewhere (the firmware with its plant model on a laptop, through the bridge below) instead of the scripted stand-in:

| Endpoint | What it carries |
| --- | --- |
| `GET <base>/state` | Server-Sent Events; each event's `data` is one frame as above, as JSON |
| `POST <base>/panel` | `{"control": "<id>", "action": "press" \| "turn", "value": <number or bool>}` as JSON |

`<base>` is the page's own origin, or `&live=<base-url>`. `LiveStateSource` drops anything that is not a frame, ignores keys that are not part of a frame (one console warning per key), and if no frame arrives for 2 s delivers an empty frame, so a stalled stream leaves nothing stale on screen. The pane's sub-label reads "live from the simulated machine" with the stream's status: connected, waiting or stalled. The real-machine pane is not fed by this: nothing reachable that way is a real machine.

## Manifest contract

`manifest.json` is `{"nodes": [...]}`. Each entry names one object in `machine.glb` and says what the viewer does with it:

| `kind` | Other fields | Viewer behaviour |
| --- | --- | --- |
| `needle` | `input: "gauge.<id>"`, `axis`, `min_deg`, `max_deg` | Rotates about its local axis: `min_deg` at 0, `max_deg` at 1 |
| `button` | `control: "<id>"`, `axis`, `travel_m`, optional `press_dir` (1 or -1, default -1) | Clickable; travels `travel_m` along its axis when pressed |
| `knob` | `control: "<id>"`, `input: "switch.<id>"`, `axis`, `min_deg`, `max_deg` | Drawn at `max_deg` while its switch is on, `min_deg` while off, modelled rest while unpublished. Clickable in a simulated pane: the click is a panel input, and the knob moves only when the published switch changes. |
| `indicator` | `input: "indicator.<id>"`, `color: [r, g, b]` | Its material's emission is raised in that colour when lit. Give it its own material. |
| `shell` | | Casing: ghosted or hidden to look inside |
| `flow` | `when`, optional `unless`, `fluid` (`water`, `steam`, `coffee`), optional `rate` + `rate_max`, optional `path` | A tube: beads in the fluid's colour travel along `path` (its centre line in glTF world coordinates, in the direction of flow) while active, faster and denser as the `rate` input nears `rate_max`. Without a path the tube brightens instead. |
| `stream` | `when`, optional `unless`, `fluid`, optional `rate` + `rate_max` | A jet, modelled at full size: shown only while active, thicker with its rate, never a hover or click target |
| `heat` | `input: "temperature.<id>"`, `min_c`, `max_c` | Coloured over `min_c`..`max_c`. Its heater is taken by name: `actuator.heater_<id>` and `confirm.heater_<id>`. |
| `vibrate` | `when`, optional `unless`, `amplitude_m` | Shakes by that amplitude while active |
| `level` | `input: "switch.<id>"` (a low-level switch), `axis`, `low_scale` | Water: modelled size while the switch is off, `low_scale` along its axis while on, hidden while unpublished |
| `pressure` | `input: "pressure.<id>"`, `max_bar` | A ring round the part grows, pulses and reddens toward `max_bar` |
| `readout` | `inputs: [...]`, `label` | An anchor where the published values of those inputs are shown beside the part |
| `internal` | `label` | Shows its label on hover |
| `board` | `label` | Shows its label on hover; the Boards view frames these |

- `axis` is `x`, `y` or `z` in the node's **glTF-local** frame (Blender's local Z becomes glTF local Y on export). A sign prefix is accepted.
- An animated node's origin is its pivot. Several nodes may share an input (two lamps on one indicator) or a control.
- One object may carry several entries (a tube is both `internal` and `flow`). It may carry several `flow`, `stream` or `vibrate` entries, and is then active when any of them is; of every other kind it has at most one.
- `when` lists state inputs that must all be on (true, or a number other than zero); `unless` lists inputs that must all be off. A missing input is off.
- Meshes under a node belong to it, down to the next manifest node. A lamp or legend parented to a key still clicks as that key.
- The model is in metres, Y up after export, standing on y = 0 with its front facing +Z.
- Names are matched as a glTF loader spells them: three.js drops `.`, `:`, `/`, `[`, `]` and turns spaces into `_`. Unique names without those characters avoid surprises.
- Extra fields are ignored. A malformed entry or an unknown `kind` stops the viewer with a message naming the entry. A manifest name with no object in the model is listed in the pane.
- `manifest.json` also carries `contract`, the contract the build checked every entry against (see "Every input, with its class").

## Tests

```sh
task twin:test:model    # the model build and the board export, on synthetic boards (Blender, KiCad)
task twin:test:viewer   # the viewer's pure logic on Node's built-in runner (Node.js)
task twin:test:bridge   # the bridge, including one built from the firmware's host sources (PlatformIO)
```

- **Model** (`model/tests/`, Python standard library): run the shipped commands as subprocesses into temporary folders, on synthetic board designs written by the board tooling's own fixtures into a temporary git repository; the repository's real designs are never read.
- **Viewer** (`web/test/`): the pure logic (`web/twin-core.js`, `web/state-source.js`), with no dependencies. `python3 twin/web/test/run.py --node PATH` checks Node's version and runs every `*.test.js`; the contract test reads `model/common.py` with Python. The rendering itself is checked by eye.
- **Bridge** (`bridge/test_bridge.py`, `bridge/test_bridge_build.py`): frame conversion, the keys a frame may carry, the marks, the panel mapping and an end-to-end run against a stand-in simulation process, and a run of the bridge built from the firmware's host sources whose served frames must carry only documented keys.

The build round runs each of the three when the branch changes a path it reads, and the nightly runs all three (see the project instructions' account of the gates).

## Driving the twin from the host simulation

**Provisional.** This drives the twin from the firmware's own control logic, estimator and plant model running on a laptop, so the viewer can be exercised against real control behaviour before the real wire protocol exists. It runs the firmware's **host build**, the sources compiled for the laptop, and not the target firmware image under emulation. The line format between the simulation and the server, the panel mapping and the choice of what is published are stand-ins until the protocol increment specifies how the firmware publishes its state and receives panel input. Nothing under `firmware/` is changed.

### What it is

- `bridge/bridge.c` is a small C program. It links the sources the firmware's `native` PlatformIO environment compiles (the file list and flags come from PlatformIO's compilation database, not a copy), and runs the brew control law, the steam control law and the estimator against the thermoblock plant model through the simulated hardware seam, at the firmware's 10 ms control step. It prints one JSON line of state about 20 times per simulated second, paced to real time, and reads commands on stdin.
- `bridge/serve.py` (Python 3 standard library only) starts it, turns each line into a frame, serves `GET /state` (Server-Sent Events, any number of browsers) and `POST /panel`, and serves `twin/web/` on the same port.

### Build and run

```sh
python3 twin/bridge/build.py          # needs PlatformIO (PIO=/path/to/pio, else pio on PATH or ~/.platformio/penv/bin/pio) and a C compiler
python3 twin/bridge/serve.py --warm 300
```

Open the URL it prints, `http://localhost:8140/?source=live` (`--port N`, `0` for a free port). Without PlatformIO, `build.py` stops with a `CANNOT RUN |` line. The machine starts powered off; `--on` starts it powered on from cold, and `--warm SECONDS` starts it powered on after that many simulated seconds run unpaced (about 300 reaches the settled brew and steam setpoints; a cold start takes minutes of real time). `--speed X` runs the simulation at X times real time. Ctrl-C stops the server and the simulation. If the simulation exits the server stops (exit status 3). Tests: `task twin:test:bridge`.

### Panel mapping

The firmware has no panel inputs yet, so this mapping is the **bridge's own** stand-in for them, and the panel increment replaces it with the firmware's own panel inputs. A cup key, or the hot water knob, asks the firmware's control law for a delivery course at a rate and duration the bridge fixes, and a second press or closing the knob ends it; the power key brings the firmware's control paths up or down; the steam knob sets the firmware's knob switch input. The control law still admits or refuses the course and commands every actuator.

| Panel input | Simulation command |
| --- | --- |
| press `power` | `power_on`, or `power_off` while powered |
| press `one_cup`, `two_cup` or `manual` | `brew_start`, or `brew_stop` while a brew runs |
| press `program` | none (accepted, nothing modelled) |
| turn `steam` on / off | `steam_on` / `steam_off` (wand open: the steam knob contact reads set and 1 ml/s is demanded of the steam side, which makes no more than the feed the steam control commands, and none on a draw it does not feed) |
| turn `hot_water` on / off | `hot_water_on` / `hot_water_off` |

An unknown control answers 404, a malformed body or a wrong action 400, a dead simulation 503. Cup count and manual hold are not modelled, so all three brew keys run the same course. A brew is a delivery course the control law admits or refuses on its own terms: a ramp to 1.5 ml/s held for 25 s (`--brew-rate`, `--hot-water-rate` on the bridge). A rate of 2 ml/s is refused by the law as beyond the heater's authority at the 93 C target, and the refusal is printed. The machine must be powered on. Stopping replaces the running course with one that ends at once, since the control path has no abort.

### What is published, and how it is marked

| Frame input | Source in the simulation | Quality |
| --- | --- | --- |
| `temperature.coffee`, `temperature.steam` | the thermoblock casing temperatures as the law reads them through the seam | measured |
| `temperature.brew_outlet` | the estimator's reconstruction of the water leaving the block (the seam has no in-line probe channel) | estimated |
| `pressure.brew`, `pressure.steam` | the plant pressures as the seam presents them to the law (ideal sensor, no noise or lag) | measured |
| `flow.coffee` | the rate the plant works out from the pump's drive, fed to the seam's flow channel (no meter model) | estimated |
| `switch.steam` | the steam knob contact the steam law reads | measured |
| `switch.hot_water` | the knob state the bridge applied from its own press handling (no firmware channel reads it), so the bridge's own and not a sensor reading | estimated |
| `actuator.pump_coffee`, `pump_steam`, `heater_coffee`, `heater_steam` | the levels the laws wrote to the output channels, 0..1 | commanded |

The operator's headline group is the **bridge's own**: worked out by the bridge, not held by the firmware, and published marked `estimated`; this is provisional until the delivery and panel work publish them. The simulation line carries it under `derived` so that is visible:

| Frame input | How it is worked out |
| --- | --- |
| `delivery.volume` | the seam's flow integrated by the bridge while a delivery course runs, from the command that started it. The firmware tracks no delivered volume (its end-by-volume condition is not implemented), and the flow itself is the rate worked out from the pump's drive, not a meter reading |
| `delivery.time` | seconds the bridge counted while the course ran; the firmware's own elapsed count restarts with each course, so a stop would read as zero. Both hold their last value after the shot ends, until the next one starts, and are absent before the first |
| `machine.state` | from the control paths' own state (the fault latch, a delivery running, the steam law's drawing flag) and from the commands the bridge issued (power, brew or hot-water point): `off`, `heating`, `ready`, `brewing`, `steaming`, `hot_water`, `fault`. `needs_you` is never published: no tank-low or similar condition is modelled |
| `ready.coffee`, `ready.steam` | the firmware holds ready thresholds but no progress measure or ready flag. The bridge reports how far the estimator's brew outlet temperature (coffee) and the measured steam casing temperature (steam) have come, from their value at power-on, towards the firmware's thresholds: the brew target less its declared temperature band, and the steam declaration's ready temperature. `heating` becomes `ready` when both reach 1. Absent while powered off |

Omitted, because the simulation has no sensed or estimated value for it: `temperature.milk`, `temperature.steam_outlet` (the steam law estimates superheat, not a temperature), `flow.steam`, `weight.drip_tray` (no load cell is fitted), `current.mains`, `confirm.*`, `switch.tank_low`, the two valve actuators (the control path has no valve outputs), all gauges, indicators and the buzzer (the firmware does not model its panel outputs yet). Plant truth that no instrument reports (the true outlet temperature, steam draw rate, superheat) is carried in the simulation line under `truth` for diagnosis and is never read into a frame. A field that is missing or malformed in a line is left out of the frame and its quality entry, never filled.

### Hardware in the loop

Replaced: the simulation process (`bridge.c` and its plant model), by something that reads the real board's published state and sends panel input to it, with the plant simulated against the board's outputs. Kept: the frame, `GET /state`, `POST /panel`, the static serving, and the viewer. Only the frame conversion in `serve.py` and the command mapping change with the real protocol.
