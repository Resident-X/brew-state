// Where machine state comes from.
//
// StateSource (the only interface the viewer's panes depend on):
//
//   subscribe(callback) -> unsubscribe()
//
//   callback(frame) is called with each published machine state:
//     {
//       gauges:       { <id>: 0..1 },          fraction of each gauge's sweep
//       indicators:   { <id>: bool | 0..1 },   lit, or brightness
//       buzzer:       bool,                    sounding now
//       actuators:    { pump_coffee, pump_steam, heater_coffee, heater_steam: 0..1 drive level,
//                       valve_three_way, valve_two_way: bool }       commanded now
//       switches:     { steam, hot_water, tank_low: bool }   the dials' switches, the tank's reed
//       temperatures: { brew_outlet, steam_outlet: degrees C }  in the line: delivered water, steam
//                     { coffee, steam: degrees C }   each thermoblock's casing
//                     { milk: degrees C }            the wand sensor
//       flows:        { coffee, steam: ml/s }        metered, or estimated from pump drive
//       pressures:    { brew, steam: bar }           in the brew line and the steam line
//       confirms:     { heater_coffee, heater_steam: bool }  mains present at each element
//       currents:     { mains: amperes }
//       weights:      { drip_tray: grams }           only from a machine with that load cell
//       delivery:     { volume: ml, time: s }        the shot under way or just finished
//       machine:      { state: "off" | "heating" | "ready" | "brewing" | "steaming" |
//                       "hot_water" | "needs_you" | "fault" }
//       ready:        { coffee, steam: 0..1 }        warm-up progress of each side
//       quality:      { "<input name>": "measured" | "estimated" | "commanded" }
//                     how the machine knows each value, keyed as the manifest names
//                     inputs ("temperature.coffee", "actuator.pump_coffee", ...)
//     }
//
// Every part and every id is optional. A source publishes what its machine can
// know: what it measures, what it commands, what its own models estimate. It
// publishes nothing it cannot know (the true water level, where the wand points).
// What is missing reads as off or unknown, and the view shows nothing for it.
//
// A frame says nothing about where it came from. Whether a pane shows a
// simulated or the real machine is a property of the pane's connection
// (see createPaneConnection in twin-core.js), never of the stream.
//
// The real machine's state stream protocol is not specified yet, so this file
// ships no real source. It ships:
//   MockStateSource  - a scripted stand-in machine. NOT the firmware and NOT a
//                      physical simulation: plausible numbers for showing the viewer.
//   IdleStateSource  - publishes nothing (a pane with no stream connected).
//   LiveStateSource  - frames from a running machine's software over Server-Sent Events,
//                      with LivePanelInput to send it panel inputs.

import { checkFrame } from './twin-core.js';

/** A source that never publishes: the pane shows the machine at rest. */
export class IdleStateSource {
  constructor() {
    // Nothing is connected, so nothing but the machine at rest can be shown:
    // the only shipped source a real pane accepts.
    this.realMachine = true;
  }

  subscribe() {
    return () => {};
  }
}

// ---- the mock machine's rules (a stand-in, not the firmware) -----------------
//
// Power      The power key toggles it. Off: every actuator off, blocks cool to
//            ambient. Switching on refills the tank (nothing senses a refill).
// Heat       Each block's heater is driven in proportion to how far the block is
//            below its target (full drive 8 C or more below): coffee 93 C, steam
//            130 C. Blocks lose heat to ambient, and faster while water is pumped
//            through them, so the drive level rises during a shot. The machine
//            is "ready" once the coffee block has reached 90 C.
// Levels     Pumps and heaters publish a drive level 0..1; valves publish on or off.
// Three-way  The three-way valve is never closed. De-energised (off) it joins the
// valve      coffee block to the group; energised (on) it routes to the hot
//            water outlet instead.
// Brew       A cup or manual key, when ready: pump_coffee at 0.35 with
//            valve_three_way off for 2.5 s of pre-infusion, then at 0.7, for
//            11 s (16 s for two cups/manual). pressures.brew follows the brew
//            gauge and settles near 9 bar; flows.coffee settles near 2 ml/s.
//            Pressing a key again stops it. At the end the pump goes off and
//            valve_two_way opens the drain path for 1.2 s to release pressure,
//            and the buzzer sounds three times. Not ready: two beeps, no brew.
// Steam      The steam dial sets switches.steam; while it is on pump_steam runs
//            at about 0.3, pressures.steam rises to about 2.5 bar and the milk
//            gauge rises.
// Hot water  The hot water dial sets switches.hot_water; while it is on
//            pump_coffee runs at full drive with valve_three_way on, about 4 ml/s.
// Steam      (continued) temperatures.milk, the wand sensor, rises while steaming
//            and falls back to ambient after.
// Flow       flows.coffee, the flow meter's rate, starts 0.4 s after pump_coffee
//            and falls to zero with it.
// Tank       The mock keeps a private amount of water, which is never in a frame
//            (the machine has no level sensor). It falls while a pump runs. When
//            it runs out switches.tank_low goes true, the water indicator lights
//            and no pump runs: a brew in progress is abandoned with two beeps.
//            Switching the power on refills it.
// Quality    Every temperature, flow and switch is marked "measured" and every
//            actuator "commanded". The two pressures are marked "measured";
//            flows.steam is marked "estimated" (no meter on the steam side).
// In line    temperatures.brew_outlet follows the coffee block casing, a little
//            cooler, while water runs to the group or the hot water outlet, and
//            cools between; temperatures.steam_outlet rises toward the steam
//            block while steaming. flows.steam is about 0.6 ml/s while steaming.
// Mains      confirms follow the heater commands. currents.mains is a small
//            standby draw plus about 4.4 A per heater at full drive and a little
//            for each pump.
// Delivery   delivery.volume is the flow meter's total for the brew or hot water
//            under way, and delivery.time how long it has run. Both start from
//            zero with each one and hold their final figures afterwards.
// Faults     Only with the option demo: 'faults' (?script=faults), for looking at
// demo       the states a healthy mock never reaches. The machine switches itself
//            on and then cycles every 7 s through: as it is; out of water
//            (tank_low on, needs_you); a fault (machine.state "fault", with the
//            coffee heater commanded on and its mains confirmation off).
// State      machine.state: off; needs_you when out of water; brewing, steaming
//            or hot_water while doing that; heating until ready; otherwise ready.
//            The mock never faults. ready.coffee and ready.steam rise from 0 at
//            ambient to 1 at each side's ready temperature.
// Weight     Not published. With the option weight: true (?weight=1), for showing a
//            machine with a drip-tray load cell: weights.drip_tray starts at zero
//            with each brew, rises about 1 g per ml of flow and holds after.
// Script     With autoplay, the machine operates itself in a loop (power on,
//            brew when ready, steam, hot water, power off) until a panel input
//            arrives, which holds the script off for 45 s.

const AMBIENT_C = 22;
const TARGET_C = { coffee: 93, steam: 130 };
const READY_C = 90;
const BREW_TARGET = 0.6; // fraction of the brew gauge sweep the mock settles at
const WATER_FULL = 0.8; // private to the mock, never published
const WATER_LOW = 0.08;
const QUALITY = Object.freeze({
  'temperature.coffee': 'measured', 'temperature.steam': 'measured', 'temperature.milk': 'measured',
  'flow.coffee': 'measured', 'switch.steam': 'measured', 'switch.hot_water': 'measured', 'switch.tank_low': 'measured',
  'actuator.pump_coffee': 'commanded', 'actuator.pump_steam': 'commanded', 'actuator.valve_three_way': 'commanded',
  'actuator.valve_two_way': 'commanded', 'actuator.heater_coffee': 'commanded', 'actuator.heater_steam': 'commanded',
  'pressure.brew': 'measured', 'pressure.steam': 'measured',
  'temperature.brew_outlet': 'measured', 'temperature.steam_outlet': 'measured', 'flow.steam': 'estimated',
  'confirm.heater_coffee': 'measured', 'confirm.heater_steam': 'measured', 'current.mains': 'measured',
  'delivery.volume': 'measured',
});
const BREW_GAUGE_BAR = 15; // the brew gauge's full sweep, for the mock's pressure estimate
const RELEASE_S = 1.2;

const isPower = (id) => /power|on_?off|standby/i.test(id);
const isSteam = (id) => /steam/i.test(id);
const isWater = (id) => /water/i.test(id);
const isProgram = (id) => /prog|menu|set/i.test(id);

/**
 * MOCK. A scripted machine (rules above) published as state frames, with a
 * panel input object that feeds the script.
 *
 * It is told which gauge, indicator and control ids exist (taken from the
 * model manifest by whoever builds the pane) and assigns roles by id wording,
 * so it works with whatever the model names them.
 *
 *   new MockStateSource({ gauges: [...ids], indicators: [...ids], controls: [...ids], autoplay: true,
 *                         weight: false })   weight: also publish a drip-tray weight
 *   .start()            begin publishing at 30 Hz of wall time
 *   .advance(seconds)   step the script by hand (tests, or a custom clock)
 *   .panelInput         { press(controlId), turn(controlId, value) }
 */
export class MockStateSource {
  constructor({ gauges = [], indicators = [], controls = [], autoplay = true, weight = false, demo = null } = {}) {
    this._weight = !!weight;
    this._demo = demo === 'faults' ? 'faults' : null;
    this._subs = new Set();
    // Declares itself, so a pane connection labelled REAL MACHINE refuses it. The
    // frames it publishes carry no such mark.
    this.isMock = true;
    this._ids = { gauges: [...gauges], indicators: [...indicators], controls: [...controls] };
    const pick = (ids, pattern) => ids.filter((id) => pattern.test(id));
    this._brewGauges = pick(gauges, /brew|pump|group|press|bar/i);
    this._steamGauges = pick(gauges, /steam|milk|boiler|temp|thermo/i).filter((g) => !this._brewGauges.includes(g));
    if (this._brewGauges.length === 0 && gauges.length > 0) this._brewGauges = [gauges[0]];
    if (this._steamGauges.length === 0 && gauges.length > 1) {
      this._steamGauges = gauges.filter((g) => !this._brewGauges.includes(g));
    }
    this._autoplay = autoplay && !this._demo;
    this._script = { t: 0, step: 0 };
    this._holdOff = 0;
    this._timer = null;
    this.s = {
      t: 0, power: false, brew: null, brewPressure: 0, release: 0,
      steam: false, steamLevel: 0, water: false, beeps: [], knobs: {},
      temp: { coffee: AMBIENT_C, steam: AMBIENT_C, milk: AMBIENT_C }, heater: { coffee: 0, steam: 0 },
      flowRate: 0, steamBar: 0, pumpLevel: 0, outlet: { brew: AMBIENT_C, steam: AMBIENT_C }, steamFlow: 0, grams: 0, shot: { volume: 0, time: 0 },
      waterLeft: WATER_FULL, pumpCoffee: false, pumpSteam: false, pumpedFor: 0,
    };
    const self = this;
    this.panelInput = Object.freeze({
      press(controlId) { self._holdOff = 45; self._press(String(controlId)); },
      turn(controlId, value) { self._holdOff = 45; self._turn(String(controlId), Number(value)); },
    });
  }

  subscribe(callback) {
    this._subs.add(callback);
    callback(this.frame());
    return () => this._subs.delete(callback);
  }

  start(hz = 30) {
    if (this._timer) return this;
    let last = Date.now();
    this._timer = setInterval(() => {
      const now = Date.now();
      this.advance(Math.min(1, (now - last) / 1000));
      last = now;
    }, 1000 / hz);
    return this;
  }

  stop() {
    clearInterval(this._timer);
    this._timer = null;
  }

  // ---- panel inputs of the mock machine ----

  _setPower(on) {
    const s = this.s;
    s.power = on;
    if (on) s.waterLeft = WATER_FULL;
    else { s.brew = null; s.steam = false; s.water = false; s.release = 0; for (const id of Object.keys(s.knobs)) s.knobs[id] = 0; }
    this._beep(1);
  }

  _press(id) {
    const s = this.s;
    if (isPower(id)) { this._setPower(!s.power); return; }
    if (!s.power) return;
    if (isSteam(id)) { this._turn(id, s.steam ? 0 : 1); return; }
    if (isWater(id)) { this._turn(id, s.water ? 0 : 1); return; }
    if (isProgram(id)) { this._beep(1); return; }
    // any other key is a brew key: start a brew, or stop the one running
    if (s.brew) { this._endBrew(); return; }
    if (s.temp.coffee < READY_C || s.waterLeft <= WATER_LOW) { this._beep(2); return; }
    s.brew = { key: id, t: 0, duration: /double|two|2|manual/i.test(id) ? 16 : 11 };
    s.grams = 0;
    s.shot = { volume: 0, time: 0 };
  }

  _turn(id, value) {
    const s = this.s;
    const v = Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0));
    s.knobs[id] = v;
    if (isSteam(id)) s.steam = s.power && v > 0.3;
    else if (isWater(id)) {
      const was = s.water;
      s.water = s.power && v > 0.3;
      if (s.water && !was) s.shot = { volume: 0, time: 0 };
    }
  }

  _endBrew() {
    this.s.brew = null;
    this.s.release = RELEASE_S;
  }

  _beep(count) {
    const s = this.s;
    for (let i = 0; i < count; i++) s.beeps.push([s.t + i * 0.3, s.t + i * 0.3 + 0.15]);
  }

  // ---- the scripted cycle ----

  _runScript(dt) {
    if (!this._autoplay) return;
    if (this._holdOff > 0) { this._holdOff -= dt; this._script = { t: 0, step: 0 }; return; }
    const s = this.s;
    const sc = this._script;
    sc.t += dt;
    const c = this._ids.controls;
    const power = c.find(isPower);
    const steam = c.find(isSteam) || 'steam';
    const water = c.find(isWater) || 'hot_water';
    const brew = c.find((id) => !isPower(id) && !isSteam(id) && !isWater(id) && !isProgram(id)) || 'cup';
    const next = () => { sc.step += 1; sc.t = 0; };
    switch (sc.step) {
      case 0: if (sc.t > 1.5) { if (!s.power) this._press(power || 'power'); next(); } break;
      case 1: if (s.temp.coffee >= READY_C && sc.t > 2) next(); break;
      case 2: if (sc.t > 2.5) { this._press(brew); next(); } break;
      case 3: if (!s.brew && sc.t > 3) next(); break;
      case 4: if (sc.t > 2) { this._turn(steam, 1); next(); } break;
      case 5: if (sc.t > 8) { this._turn(steam, 0); next(); } break;
      case 6: if (sc.t > 2) { this._turn(water, 1); next(); } break;
      case 7: if (sc.t > 5) { this._turn(water, 0); next(); } break;
      case 8: if (sc.t > 5) { if (s.power) this._press(power || 'power'); next(); } break;
      default: if (sc.t > 6) { sc.step = 0; sc.t = 0; }
    }
  }

  /** Step the machine by dt seconds (in steps of at most 0.1 s) and publish one frame. */
  advance(dt) {
    let left = Number.isFinite(dt) && dt > 0 ? dt : 0;
    while (left > 1e-9) {
      const step = Math.min(0.1, left);
      this._step(step);
      left -= step;
    }
    const frame = this.frame();
    for (const cb of this._subs) cb(frame);
  }

  _step(dt) {
    const s = this.s;
    s.t += dt;
    if (this._demo && !s.power && s.t > 0.5) this._setPower(true);
    this._runScript(dt);
    const approach = (x, target, rate) => x + (target - x) * Math.min(1, rate * dt);

    // brew timing
    if (s.brew) {
      s.brew.t += dt;
      if (s.brew.t >= s.brew.duration) { this._endBrew(); this._beep(3); }
    }
    if (s.release > 0) s.release = Math.max(0, s.release - dt);

    // pumps, and the tank they draw from
    const dry = s.waterLeft <= WATER_LOW;
    if (dry && s.brew) { s.brew = null; s.release = 0; this._beep(2); }
    s.pumpCoffee = s.power && !dry && (!!s.brew || s.water);
    s.pumpSteam = s.power && !dry && s.steam;
    s.waterLeft = Math.max(0, s.waterLeft - dt * ((s.pumpCoffee ? 0.012 : 0) + (s.pumpSteam ? 0.004 : 0)));
    s.pumpedFor = s.pumpCoffee ? s.pumpedFor + dt : 0;
    s.temp.milk += ((s.pumpSteam ? 68 : AMBIENT_C) - s.temp.milk) * Math.min(1, (s.pumpSteam ? 0.12 : 0.05) * dt);

    // brew pressure
    if (s.brew && s.pumpCoffee) {
      const pre = s.brew.t < 2.5;
      const wobble = 0.012 * Math.sin(s.t * 23);
      s.brewPressure = approach(s.brewPressure, pre ? 0.14 : BREW_TARGET + wobble, pre ? 2.5 : 1.6);
    } else {
      s.brewPressure = approach(s.brewPressure, 0, 2.2);
    }

    // pump drive, measured flow and the steam pressure estimate
    s.pumpLevel = !s.pumpCoffee ? 0 : s.brew ? (s.brew.t < 2.5 ? 0.35 : 0.7) : 1;
    const flowing = s.pumpCoffee && s.pumpedFor >= 0.4;
    s.flowRate = approach(s.flowRate, !flowing ? 0 : s.brew ? (s.brew.t < 2.5 ? 0.8 : 2.0 + 0.1 * Math.sin(s.t * 5)) : 4.0, flowing ? 3 : 8);
    if (!flowing && s.flowRate < 0.05) s.flowRate = 0;
    s.steamBar = approach(s.steamBar, s.pumpSteam ? 2.5 + 0.15 * Math.sin(s.t * 7) : 0, 1.2);
    if (!s.pumpSteam && s.steamBar < 0.02) s.steamBar = 0;

    // in the line: delivered water and steam, the estimated steam flow, the weight in the tray
    s.outlet.brew = approach(s.outlet.brew, flowing ? s.temp.coffee - 2 : AMBIENT_C, flowing ? 1.6 : 0.06);
    s.outlet.steam = approach(s.outlet.steam, s.pumpSteam ? s.temp.steam - 5 : AMBIENT_C, s.pumpSteam ? 0.9 : 0.08);
    s.steamFlow = approach(s.steamFlow, s.pumpSteam ? 0.6 : 0, 2);
    if (!s.pumpSteam && s.steamFlow < 0.02) s.steamFlow = 0;
    if (s.brew) s.grams += s.flowRate * dt;
    if (s.pumpCoffee) { s.shot.volume += s.flowRate * dt; s.shot.time += dt; }

    // heaters and block temperatures
    for (const [id, drawn] of [['coffee', s.pumpCoffee], ['steam', s.pumpSteam]]) {
      const t = s.temp[id];
      s.heater[id] = s.power ? Math.max(0, Math.min(1, (TARGET_C[id] + 1 - t) / 8)) : 0;
      const heat = s.heater[id] * (id === 'coffee' ? 9 : 13);
      const loss = (t - AMBIENT_C) * (0.012 + (drawn ? 0.035 : 0));
      s.temp[id] = Math.max(AMBIENT_C, t + (heat - loss) * dt);
    }

    s.steamLevel = approach(s.steamLevel, s.pumpSteam ? 0.72 + 0.02 * Math.sin(s.t * 9) : 0, 0.9);
    s.beeps = s.beeps.filter(([, end]) => end > s.t);
  }

  _state(low) {
    const s = this.s;
    if (!s.power) return 'off';
    if (low) return 'needs_you';
    if (s.brew) return 'brewing';
    if (s.steam) return 'steaming';
    if (s.water) return 'hot_water';
    return s.temp.coffee < READY_C ? 'heating' : 'ready';
  }

  /** The current state as a published frame. */
  frame() {
    const s = this.s;
    const gauges = {};
    for (const id of this._ids.gauges) gauges[id] = 0;
    for (const id of this._brewGauges) gauges[id] = s.brewPressure;
    for (const id of this._steamGauges) gauges[id] = s.steamLevel;
    const heating = s.power && s.temp.coffee < READY_C;
    const blink = Math.floor(s.t * 2) % 2 === 0;
    const low = s.waterLeft <= WATER_LOW;
    const indicators = {};
    for (const id of this._ids.indicators) {
      let on;
      if (isPower(id)) on = s.power;
      else if (isWater(id) || /tank|empty|fill/i.test(id)) on = s.power && low;
      else if (/heat|ready|temp/i.test(id)) on = heating ? blink : s.power;
      else if (isSteam(id)) on = s.steam;
      else if (/descal|clean|fault|alarm/i.test(id)) on = false;
      else if (s.brew) on = id === s.brew.key || s.brew.key.includes(id) || id.includes(s.brew.key) ? blink : false;
      else on = heating ? blink : s.power;
      indicators[id] = on;
    }
    const demo = this._demo && s.power ? Math.floor(s.t / 7) % 3 : 0;
    const frame = {
      gauges,
      indicators,
      buzzer: s.beeps.some(([start, end]) => s.t >= start && s.t < end),
      actuators: {
        pump_coffee: s.pumpLevel,
        pump_steam: s.pumpSteam ? 0.3 : 0,
        valve_three_way: s.pumpCoffee && s.water && !s.brew,
        valve_two_way: s.power && s.release > 0,
        heater_coffee: Math.round(s.heater.coffee * 100) / 100,
        heater_steam: Math.round(s.heater.steam * 100) / 100,
      },
      switches: { steam: s.steam, hot_water: s.water, tank_low: low },
      temperatures: {
        brew_outlet: s.outlet.brew, steam_outlet: s.outlet.steam,
        coffee: s.temp.coffee, steam: s.temp.steam, milk: s.temp.milk,
      },
      flows: { coffee: s.flowRate, steam: s.steamFlow },
      pressures: { brew: s.brewPressure * BREW_GAUGE_BAR, steam: s.steamBar },
      confirms: { heater_coffee: s.heater.coffee > 0, heater_steam: s.heater.steam > 0 },
      currents: { mains: (s.power ? 0.06 : 0) + 4.4 * (s.heater.coffee + s.heater.steam) + 0.2 * s.pumpLevel + (s.pumpSteam ? 0.06 : 0) },
      ...(this._weight ? { weights: { drip_tray: s.grams } } : {}),
      delivery: { volume: s.shot.volume, time: s.shot.time },
      machine: { state: this._state(low) },
      ready: {
        coffee: Math.max(0, Math.min(1, (s.temp.coffee - AMBIENT_C) / (READY_C - AMBIENT_C))),
        steam: Math.max(0, Math.min(1, (s.temp.steam - AMBIENT_C) / (TARGET_C.steam - 5 - AMBIENT_C))),
      },
      quality: { ...QUALITY, ...(this._weight ? { 'weight.drip_tray': 'measured' } : {}) },
    };
    if (demo === 1) {
      frame.switches.tank_low = true;
      frame.machine.state = 'needs_you';
    } else if (demo === 2) {
      frame.machine.state = 'fault';
      frame.actuators.heater_coffee = 1;
      frame.confirms.heater_coffee = false;
    }
    return frame;
  }
}

// ---- live: the machine's software, running somewhere, publishing over HTTP ----
//
//   GET  <base>/state   Server-Sent Events; each event's data is one frame (JSON) as
//                       documented at the top of this file.
//   POST <base>/panel   {"control": "<id>", "action": "press" | "turn", "value": <number|bool>}
//
// What is on the other end (the firmware with its plant model on a laptop, say) is
// not this file's business, and nothing in a frame says.

const STALL_MS = 2000;

/**
 * Frames from `GET <base>/state` (Server-Sent Events).
 *
 *   status              'waiting' (no frame yet, or reconnecting), 'connected', 'stalled'
 *   onStatus(callback)  called with each new status; returns a function that stops it
 *
 * A frame that is not a frame is dropped. Keys that are not part of a frame are
 * ignored, with one console warning per key. If no good frame arrives for 2 s the
 * source delivers an empty frame, so a stalled stream leaves nothing stale on
 * screen. EventSource reconnects by itself.
 *
 * The second argument injects the environment (tests): { EventSource, setInterval,
 * clearInterval, now, warn }.
 */
export class LiveStateSource {
  constructor(base = '', env = {}) {
    this.url = `${String(base).replace(/\/+$/, '')}/state`;
    this._env = {
      EventSource: env.EventSource || globalThis.EventSource,
      setInterval: env.setInterval || ((f, ms) => setInterval(f, ms)),
      clearInterval: env.clearInterval || ((h) => clearInterval(h)),
      now: env.now || (() => Date.now()),
      warn: env.warn || ((m) => console.warn(m)),
    };
    this._subs = new Set();
    this._statusSubs = new Set();
    this._warned = new Set();
    this._es = null;
    this._timer = null;
    this._last = null; // time of the last good frame
    this.status = 'waiting';
    // What it reads is a simulated machine's stream (the host bridge), so a pane connection
    // labelled REAL MACHINE refuses it. The frames it delivers carry no such mark.
    this.simulationOnly = true;
  }

  subscribe(callback) {
    this._subs.add(callback);
    if (!this._es) this._open();
    return () => {
      this._subs.delete(callback);
      if (this._subs.size === 0) this.close();
    };
  }

  onStatus(callback) {
    this._statusSubs.add(callback);
    callback(this.status);
    return () => this._statusSubs.delete(callback);
  }

  close() {
    if (this._es) this._es.close();
    this._es = null;
    if (this._timer !== null) this._env.clearInterval(this._timer);
    this._timer = null;
  }

  _setStatus(status) {
    if (status === this.status) return;
    this.status = status;
    for (const cb of this._statusSubs) cb(status);
  }

  _publish(frame) {
    for (const cb of this._subs) cb(frame);
  }

  _open() {
    const es = new this._env.EventSource(this.url);
    this._es = es;
    es.onmessage = (event) => this._receive(event.data);
    es.onerror = () => {
      // the browser retries; until a frame arrives again there is nothing to show
      if (this.status === 'connected') { this._last = null; this._publish({}); }
      this._setStatus('waiting');
    };
    this._timer = this._env.setInterval(() => this._watch(), 250);
  }

  _receive(data) {
    let value;
    try {
      value = JSON.parse(data);
    } catch (e) {
      this._warnOnce('json', 'live state: an event that is not JSON was dropped');
      return;
    }
    const checked = checkFrame(value);
    if (!checked.ok) {
      this._warnOnce(`bad:${checked.error}`, `live state: a frame was dropped: ${checked.error}`);
      return;
    }
    for (const key of checked.unknown) this._warnOnce(`key:${key}`, `live state: unknown frame key "${key}" ignored`);
    this._last = this._env.now();
    this._setStatus('connected');
    this._publish(checked.frame);
  }

  _watch() {
    if (this._last === null || this.status !== 'connected') return;
    if (this._env.now() - this._last >= STALL_MS) {
      this._setStatus('stalled');
      this._publish({});
    }
  }

  _warnOnce(key, message) {
    if (this._warned.has(key)) return;
    this._warned.add(key);
    this._env.warn(message);
  }
}

/**
 * Panel inputs sent to `POST <base>/panel`. Only a pane of kind simulated may be
 * given one (createPaneConnection refuses any panel input for a real pane).
 */
export class LivePanelInput {
  constructor(base = '', env = {}) {
    this.url = `${String(base).replace(/\/+$/, '')}/panel`;
    this._fetch = env.fetch || ((...a) => fetch(...a));
    this._warn = env.warn || ((m) => console.warn(m));
  }

  press(controlId) {
    return this._post({ control: String(controlId), action: 'press', value: true });
  }

  turn(controlId, value) {
    return this._post({ control: String(controlId), action: 'turn', value });
  }

  _post(body) {
    return Promise.resolve(this._fetch(this.url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })).catch((e) => this._warn(`live panel: ${body.action} ${body.control} was not delivered: ${e && e.message ? e.message : e}`));
  }
}
