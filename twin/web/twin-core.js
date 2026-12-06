// Pure logic of the machine twin viewer: no DOM, no WebGL, no timers.
//
//   manifest            -> bindings          (parseManifest)
//   bindings + frame    -> what to draw      (computeScene)
//   pane connection     -> label, controls   (createPaneConnection, attachView)
//
// A "frame" is one published machine state:
//   { gauges: {<id>: 0..1}, indicators: {<id>: bool | 0..1}, buzzer: bool,
//     actuators: {<id>: bool | 0..1}, switches: {<id>: bool},
//     temperatures: {<id>: degrees C}, flows: {<id>: ml/s}, pressures: {<id>: bar},
//     weights: {<id>: grams}, currents: {<id>: amperes}, confirms: {<id>: bool},
//     delivery: {volume: ml, time: s}, machine: {state: '<what it is doing>'}, ready: {<side>: 0..1},
//     quality: {<input name>: 'measured' | 'estimated' | 'commanded'}
//   }
// The view shows only what the machine publishes: what it measures, commands or
// estimates. A part whose input is absent shows nothing that asserts a state.
// Every part is optional: a machine may publish less than a simulator does, and
// what is missing reads as off or unknown. Nothing here, and nothing in the
// renderer, reads anything else from a frame.

export const KINDS = [
  'needle', 'button', 'knob', 'indicator', 'shell', 'internal', 'board',
  'flow', 'stream', 'heat', 'vibrate', 'level', 'pressure', 'readout',
];
export const FLUIDS = ['water', 'steam', 'coffee'];
// manifest input namespace -> the part of the frame it reads
export const INPUT_GROUPS = Object.freeze({
  gauge: 'gauges', indicator: 'indicators', actuator: 'actuators',
  switch: 'switches', temperature: 'temperatures', flow: 'flows', pressure: 'pressures',
  weight: 'weights', current: 'currents', confirm: 'confirms',
  delivery: 'delivery', machine: 'machine', ready: 'ready',
});
export const QUALITIES = ['measured', 'estimated', 'commanded'];
export const MACHINE_STATES = ['off', 'heating', 'ready', 'brewing', 'steaming', 'hot_water', 'needs_you', 'fault'];
export const SHELL_MODES = ['solid', 'ghosted', 'hidden'];
export const PANE_LABELS = Object.freeze({ simulated: 'SIMULATED', real: 'REAL MACHINE' });

const DEG = Math.PI / 180;
const AXES = {
  x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1],
  '+x': [1, 0, 0], '+y': [0, 1, 0], '+z': [0, 0, 1],
  '-x': [-1, 0, 0], '-y': [0, -1, 0], '-z': [0, 0, -1],
};

export class ManifestError extends Error {
  constructor(message) {
    super(message);
    this.name = 'ManifestError';
  }
}

/** Unit vector for a manifest axis name ("x", "y", "z", optionally signed). */
export function axisVector(axis) {
  const v = typeof axis === 'string' ? AXES[axis.toLowerCase()] : undefined;
  if (!v) throw new ManifestError(`axis must be one of x, y, z (optionally signed), got ${JSON.stringify(axis)}`);
  return v.slice();
}

/**
 * The name a glTF loader gives a node: three.js replaces whitespace with "_"
 * and drops the characters [ ] . : / so "needle.001" loads as "needle001".
 */
export function sanitizeNodeName(name) {
  return String(name).replace(/\s/g, '_').replace(/[\[\]\.:\/]/g, '');
}

function isNum(v) {
  return typeof v === 'number' && Number.isFinite(v);
}

function inputId(entry, prefix, where) {
  const input = entry.input;
  if (typeof input !== 'string' || !input.startsWith(prefix + '.') || input.length <= prefix.length + 1) {
    throw new ManifestError(`${where}: "input" must be "${prefix}.<id>", got ${JSON.stringify(input)}`);
  }
  return input.slice(prefix.length + 1);
}

function controlId(entry, where) {
  if (typeof entry.control !== 'string' || entry.control === '') {
    throw new ManifestError(`${where}: "control" must be a non-empty control id, got ${JSON.stringify(entry.control)}`);
  }
  return entry.control;
}

function range(entry, where) {
  if (!isNum(entry.min_deg) || !isNum(entry.max_deg)) {
    throw new ManifestError(`${where}: "min_deg" and "max_deg" must be numbers, got ${JSON.stringify(entry.min_deg)} and ${JSON.stringify(entry.max_deg)}`);
  }
  return { minDeg: entry.min_deg, maxDeg: entry.max_deg };
}

function axisOf(entry, where) {
  try {
    return axisVector(entry.axis);
  } catch (e) {
    throw new ManifestError(`${where}: ${e.message}`);
  }
}

function labelOf(entry, where) {
  if (typeof entry.label !== 'string' || entry.label.trim() === '') {
    throw new ManifestError(`${where}: "label" must be a non-empty string`);
  }
  return entry.label;
}

function inputName(value, where, field) {
  const dot = typeof value === 'string' ? value.indexOf('.') : -1;
  if (dot < 1 || dot === value.length - 1 || !Object.prototype.hasOwnProperty.call(INPUT_GROUPS, value.slice(0, dot))) {
    throw new ManifestError(`${where}: ${field} must name a state input (${Object.keys(INPUT_GROUPS).join('.<id>, ')}.<id>), got ${JSON.stringify(value)}`);
  }
  return value;
}

function whenOf(entry, where) {
  if (!Array.isArray(entry.when) || entry.when.length === 0) {
    throw new ManifestError(`${where}: "when" must be a non-empty list of state inputs`);
  }
  return entry.when.map((w) => inputName(w, where, '"when" entry'));
}

function unlessOf(entry, where) {
  if (entry.unless === undefined) return [];
  if (!Array.isArray(entry.unless)) throw new ManifestError(`${where}: "unless" must be a list of state inputs when given`);
  return entry.unless.map((w) => inputName(w, where, '"unless" entry'));
}

function fluidOf(entry, where) {
  if (!FLUIDS.includes(entry.fluid)) {
    throw new ManifestError(`${where}: "fluid" must be one of ${FLUIDS.join(', ')}, got ${JSON.stringify(entry.fluid)}`);
  }
  return entry.fluid;
}

function numberOf(entry, field, where, test, what) {
  if (!isNum(entry[field]) || !test(entry[field])) {
    throw new ManifestError(`${where}: "${field}" must be ${what}, got ${JSON.stringify(entry[field])}`);
  }
  return entry[field];
}

function rateOf(entry, where) {
  if (entry.rate === undefined) {
    if (entry.rate_max !== undefined) throw new ManifestError(`${where}: "rate_max" is given without a "rate" input`);
    return { rate: null, rateMax: null };
  }
  return {
    rate: inputName(entry.rate, where, '"rate"'),
    rateMax: numberOf(entry, 'rate_max', where, (v) => v > 0, 'a number above 0 (the rate shown at full strength)'),
  };
}

function pathOf(entry, where) {
  if (entry.path === undefined) return null;
  const ok = Array.isArray(entry.path) && entry.path.length >= 2
    && entry.path.every((p) => Array.isArray(p) && p.length === 3 && p.every(isNum));
  if (!ok) throw new ManifestError(`${where}: "path" must be a list of at least two [x, y, z] points`);
  return entry.path.map((p) => p.slice());
}

const SEVERAL = ['flow', 'stream', 'vibrate'];
const GROUP_OF = {
  needle: 'needles', button: 'buttons', knob: 'knobs', indicator: 'indicators', shell: 'shells',
  internal: 'labelled', board: 'labelled', flow: 'flows', stream: 'streams', heat: 'heats',
  vibrate: 'vibrates', level: 'levels', pressure: 'pressureParts', readout: 'readouts',
};

/**
 * Validate a manifest ({nodes: [...]}, or the bare array) and return bindings
 * grouped by kind. One object may carry several entries of different kinds;
 * `byName` maps an object name to all of its bindings and `all` lists every
 * binding. Throws ManifestError naming the entry and the fault.
 */
export function parseManifest(manifest) {
  const nodes = Array.isArray(manifest) ? manifest : manifest && manifest.nodes;
  if (!Array.isArray(nodes)) {
    throw new ManifestError('manifest must be {"nodes": [...]} or an array of node entries');
  }
  const out = { all: [], byName: new Map() };
  for (const g of new Set(Object.values(GROUP_OF))) out[g] = [];
  const seen = new Set();
  nodes.forEach((entry, i) => {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
      throw new ManifestError(`manifest node ${i}: must be an object`);
    }
    if (typeof entry.name !== 'string' || entry.name === '') {
      throw new ManifestError(`manifest node ${i}: "name" must be a non-empty string`);
    }
    const where = `manifest node ${i} ("${entry.name}")`;
    const base = { name: entry.name, nodeName: sanitizeNodeName(entry.name), kind: entry.kind };
    let b;
    switch (entry.kind) {
      case 'needle':
        b = { ...base, input: inputId(entry, 'gauge', where), axis: axisOf(entry, where), ...range(entry, where) };
        break;
      case 'knob':
        // the machine senses a knob only through its microswitch: that input places it
        b = {
          ...base, control: controlId(entry, where), input: inputName(entry.input, where, '"input"'),
          axis: axisOf(entry, where), ...range(entry, where),
        };
        break;
      case 'button':
        if (!isNum(entry.travel_m) || entry.travel_m < 0) {
          throw new ManifestError(`${where}: "travel_m" must be a non-negative number, got ${JSON.stringify(entry.travel_m)}`);
        }
        if (entry.press_dir !== undefined && entry.press_dir !== 1 && entry.press_dir !== -1) {
          throw new ManifestError(`${where}: "press_dir" must be 1 or -1 when given, got ${JSON.stringify(entry.press_dir)}`);
        }
        b = {
          ...base, control: controlId(entry, where), axis: axisOf(entry, where), travelM: entry.travel_m,
          pressDir: entry.press_dir === undefined ? -1 : entry.press_dir,
        };
        break;
      case 'indicator': {
        const c = entry.color;
        if (!Array.isArray(c) || c.length !== 3 || !c.every((x) => isNum(x) && x >= 0 && x <= 1)) {
          throw new ManifestError(`${where}: "color" must be [r, g, b] with each in 0..1, got ${JSON.stringify(c)}`);
        }
        b = { ...base, input: inputId(entry, 'indicator', where), color: c.slice() };
        break;
      }
      case 'shell':
        b = base;
        break;
      case 'internal':
      case 'board':
        b = { ...base, label: labelOf(entry, where) };
        break;
      case 'flow':
      case 'stream':
        b = {
          ...base, when: whenOf(entry, where), unless: unlessOf(entry, where), fluid: fluidOf(entry, where),
          ...rateOf(entry, where), path: pathOf(entry, where),
        };
        break;
      case 'pressure': {
        const input = inputName(entry.input, where, '"input"');
        if (!input.startsWith('pressure.')) throw new ManifestError(`${where}: "input" must be "pressure.<id>", got ${JSON.stringify(entry.input)}`);
        b = { ...base, input, maxBar: numberOf(entry, 'max_bar', where, (v) => v > 0, 'a number above 0') };
        break;
      }
      case 'readout':
        if (!Array.isArray(entry.inputs) || entry.inputs.length === 0) {
          throw new ManifestError(`${where}: "inputs" must be a non-empty list of state inputs`);
        }
        b = { ...base, inputs: entry.inputs.map((x) => inputName(x, where, '"inputs" entry')), label: labelOf(entry, where) };
        break;
      case 'heat': {
        const input = inputName(entry.input, where, '"input"');
        if (!input.startsWith('temperature.')) throw new ManifestError(`${where}: "input" must be "temperature.<id>", got ${JSON.stringify(entry.input)}`);
        const minC = numberOf(entry, 'min_c', where, () => true, 'a number');
        const maxC = numberOf(entry, 'max_c', where, (v) => v > minC, 'a number above "min_c"');
        b = { ...base, input, minC, maxC };
        break;
      }
      case 'vibrate':
        b = { ...base, when: whenOf(entry, where), unless: unlessOf(entry, where), amplitudeM: numberOf(entry, 'amplitude_m', where, (v) => v >= 0, 'a non-negative number') };
        break;
      case 'level': {
        const input = inputName(entry.input, where, '"input"');
        if (!input.startsWith('switch.')) throw new ManifestError(`${where}: "input" must be "switch.<id>" (a low-level switch), got ${JSON.stringify(entry.input)}`);
        b = {
          ...base, input, axis: axisOf(entry, where),
          lowScale: numberOf(entry, 'low_scale', where, (v) => v > 0 && v <= 1, 'a number above 0 and at most 1'),
        };
        break;
      }
      default:
        throw new ManifestError(`${where}: unknown kind ${JSON.stringify(entry.kind)} (expected one of ${KINDS.join(', ')})`);
    }
    const key = `${entry.kind}\n${entry.name}`;
    // an object may carry several flow, stream or vibrate entries (one per way it can be
    // active); of every other kind it has at most one
    if (seen.has(key) && !SEVERAL.includes(entry.kind)) {
      throw new ManifestError(`${where}: a second "${entry.kind}" entry for the same object`);
    }
    seen.add(key);
    Object.freeze(b);
    out[GROUP_OF[entry.kind]].push(b);
    out.all.push(b);
    if (!out.byName.has(entry.name)) out.byName.set(entry.name, []);
    out.byName.get(entry.name).push(b);
  });
  return out;
}

/** The published value a manifest input names ("actuator.pump_coffee"), or undefined. */
export function readInput(frame, input) {
  const dot = typeof input === 'string' ? input.indexOf('.') : -1;
  if (dot < 1 || !frame || typeof frame !== 'object') return undefined;
  const group = INPUT_GROUPS[input.slice(0, dot)];
  const part = group && Object.prototype.hasOwnProperty.call(INPUT_GROUPS, input.slice(0, dot)) ? frame[group] : undefined;
  if (!part || typeof part !== 'object') return undefined;
  const id = input.slice(dot + 1);
  return Object.prototype.hasOwnProperty.call(part, id) ? part[id] : undefined;
}

/** Whether a published input is on: true, or a finite number other than zero. Missing is off. */
export function inputOn(frame, input) {
  const v = readInput(frame, input);
  return v === true || (isNum(v) && v !== 0);
}

/**
 * Whether an entry is active: every input its "when" lists is on, and every
 * input its "unless" lists is off. A missing input is off on both sides.
 */
export function whenActive(binding, frame) {
  return binding.when.every((input) => inputOn(frame, input))
    && !(binding.unless || []).some((input) => inputOn(frame, input));
}

/**
 * One row per object for a kind it may carry several entries of: the object is
 * active when any of its entries is, and takes the active entry's properties.
 */
function anyActive(list, frame, props) {
  const rows = new Map();
  for (const b of list) {
    const active = whenActive(b, frame);
    const row = rows.get(b.name);
    if (!row) rows.set(b.name, { name: b.name, ...props(b), active });
    else if (active && !row.active) Object.assign(row, props(b), { active });
  }
  return [...rows.values()];
}

/**
 * How strongly an active flow or stream entry is drawn, 0..1, from its "rate"
 * input: the published rate over rate_max, clamped. A boolean true is full.
 * Null when the entry names no rate, or its rate is not published: the entry
 * is then drawn as running, with nothing said about how fast.
 */
export function rateLevel(binding, frame) {
  if (!binding.rate) return null;
  const v = readInput(frame, binding.rate);
  if (v === true) return 1;
  if (v === false) return 0;
  if (!isNum(v)) return null;
  return unitValue(v / binding.rateMax);
}

/**
 * How a pressure part glows: level 0..1 of max_bar, the published pressure and
 * the mark the source gave it (the view styles the glow as an estimate only when
 * the source marked it one). Level and bar are null when unpublished.
 */
export function pressureState(binding, frame) {
  const v = readInput(frame, binding.input);
  if (!isNum(v)) return { level: null, bar: null, mark: null };
  return { level: unitValue(v / binding.maxBar), bar: v, mark: markOf(frame, binding.input) };
}

/** The mark frame.quality gives an input, or null when it gives none of the three. */
export function markOf(frame, input) {
  const q = frame && typeof frame === 'object' && frame.quality && typeof frame.quality === 'object' ? frame.quality : {};
  const m = Object.prototype.hasOwnProperty.call(q, input) ? q[input] : undefined;
  return QUALITIES.includes(m) ? m : null;
}

/**
 * A heat part's heater, by the naming the inputs share: the part reading
 * temperature.<id> is heated by actuator.heater_<id>, and confirm.heater_<id>
 * says whether mains is present at that element. Returns the commanded drive
 * (0..1, null when unpublished), the confirmation (true, false, or null when
 * unpublished) and whether the two disagree: commanded on with no mains at
 * the element, or mains at the element with nothing commanded. That mismatch
 * is what the machine's protection watches for.
 */
export function heaterState(binding, frame) {
  const id = binding.input.slice(binding.input.indexOf('.') + 1);
  const d = readInput(frame, `actuator.heater_${id}`);
  const c = readInput(frame, `confirm.heater_${id}`);
  const drive = d === true ? 1 : d === false ? 0 : isNum(d) ? unitValue(d) : null;
  const confirmed = c === true || c === false ? c : isNum(c) ? c !== 0 : null;
  return { drive, confirmed, mismatch: drive !== null && confirmed !== null && (drive > 0) !== confirmed };
}

// The in-line temperature that belongs to each fluid's jet, and the span it is shown over.
const JET_TEMPERATURE = {
  coffee: ['temperature.brew_outlet', 20, 100], water: ['temperature.brew_outlet', 20, 100],
  steam: ['temperature.steam_outlet', 90, 160],
};

/** How warm a jet is drawn, 0..1, from its fluid's in-line temperature; null when unpublished. */
export function jetWarmth(fluid, frame) {
  const [input, lo, hi] = JET_TEMPERATURE[fluid] || [];
  const t = input ? readInput(frame, input) : undefined;
  return isNum(t) ? unitValue((t - lo) / (hi - lo)) : null;
}

// Actuators that are a switch, not a drive level.
const ON_OFF = ['actuator.valve_three_way', 'actuator.valve_two_way'];

/**
 * A published value as text with its unit, by the kind of input; null when
 * the value is not published (or not a value at all).
 */
export function formatValue(input, v) {
  const group = typeof input === 'string' ? input.slice(0, input.indexOf('.')) : '';
  if (v === true || v === false) return v ? 'on' : 'off';
  if (!isNum(v)) return null;
  switch (group) {
    case 'temperature': return `${Math.round(v)} \u00b0C`;
    case 'pressure': return `${v.toFixed(1)} bar`;
    case 'flow': return `${v.toFixed(1)} ml/s`;
    case 'weight': return `${v.toFixed(1)} g`;
    case 'current': return `${v.toFixed(1)} A`;
    case 'confirm': return v !== 0 ? 'on' : 'off';
    case 'delivery': return input === 'delivery.time' ? `${Math.round(v)} s` : `${Math.round(v)} ml`;
    case 'switch': return v !== 0 ? 'on' : 'off';
    case 'actuator':
      if (ON_OFF.includes(input)) return v !== 0 ? 'on' : 'off';
      return `${Math.round(unitValue(v) * 100)}%`;
    default: return `${Math.round(unitValue(v) * 100)}%`;
  }
}

// What each quantity is called beside its value, so no value sits under another's name.
const CAPTIONS = {
  'temperature.brew_outlet': 'brew water', 'temperature.steam_outlet': 'steam', 'temperature.coffee': 'casing',
  'temperature.steam': 'casing', 'temperature.milk': 'milk', 'pressure.brew': 'pressure', 'pressure.steam': 'pressure',
  'flow.coffee': 'flow', 'flow.steam': 'flow', 'delivery.volume': 'dispensed', 'delivery.time': 'time',
  'weight.drip_tray': 'weight', 'switch.tank_low': 'tank low', 'current.mains': 'mains',
  'actuator.pump_coffee': 'drive', 'actuator.pump_steam': 'drive', 'actuator.heater_coffee': 'heater',
  'actuator.heater_steam': 'heater',
};

/** The short name of a quantity, shown beside its value. */
export function captionOf(input) {
  if (Object.prototype.hasOwnProperty.call(CAPTIONS, input)) return CAPTIONS[input];
  return String(input).slice(String(input).indexOf('.') + 1).replace(/_/g, ' ');
}

// The quantities the operator headline carries as its own: a readout led by one of these
// would only repeat the headline.
export const HEADLINE_OWNS = ['delivery.volume', 'temperature.milk', 'switch.tank_low'];

/**
 * A readout's lines: one per input that is published, each with its own
 * caption and unit; an estimate is prefixed with a tilde. No line for an
 * unpublished input. The readout stands for its first input: when that one is
 * not published there are no lines at all, so the label never shows some
 * other quantity under the part's name.
 */
export function readoutLines(binding, frame) {
  if (formatValue(binding.inputs[0], readInput(frame, binding.inputs[0])) === null) return [];
  const lines = [];
  for (const input of binding.inputs) {
    const text = formatValue(input, readInput(frame, input));
    if (text === null) continue;
    const mark = markOf(frame, input);
    lines.push({ input, caption: captionOf(input), text: mark === 'estimated' ? `~${text}` : text, mark });
  }
  return lines;
}

/** Heat 0..1 of a heat entry: 0 at or below min_c, 1 at or above max_c; null when unpublished. */
export function heatLevel(binding, frame) {
  const t = readInput(frame, binding.input);
  if (!isNum(t)) return null;
  return unitValue((t - binding.minC) / (binding.maxC - binding.minC));
}

/**
 * How a level entry's water is drawn, from its low-level switch: at modelled
 * size while the switch is off, at low_scale while it is on, and not at all
 * while the switch is not published (the twin does not know, so shows no water).
 */
export function levelState(binding, frame) {
  const v = readInput(frame, binding.input);
  if (v !== true && v !== false && !isNum(v)) return { shown: false, scale: 1 };
  return { shown: true, scale: v === true || (isNum(v) && v !== 0) ? binding.lowScale : 1 };
}

/** Clamp a published 0..1 value; anything that is not a finite number is null. */
export function unitValue(v) {
  if (!isNum(v)) return null;
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/** Needle angle in degrees for a frame: rests at min_deg when its gauge is absent. */
export function needleAngleDeg(binding, frame) {
  const v = unitValue(frame && frame.gauges ? frame.gauges[binding.input] : undefined);
  return binding.minDeg + (binding.maxDeg - binding.minDeg) * (v === null ? 0 : v);
}

/**
 * Where a knob is drawn, from its switch input: at max_deg while the switch is
 * on, at min_deg while it is off, and at its modelled rest (angleDeg null)
 * while the switch is not published.
 */
export function knobState(binding, frame) {
  const v = readInput(frame, binding.input);
  if (v !== true && v !== false && !isNum(v)) return { on: null, angleDeg: null };
  const on = v === true || (isNum(v) && v !== 0);
  return { on, angleDeg: on ? binding.maxDeg : binding.minDeg };
}

/** Indicator brightness 0..1 for a frame: true/false or a level; dark when absent. */
export function indicatorLevel(binding, frame) {
  const v = frame && frame.indicators ? frame.indicators[binding.input] : undefined;
  if (v === true) return 1;
  const u = unitValue(v);
  return u === null ? 0 : u;
}

/**
 * Local translation of a button pressed by amount 0..1: along its axis in the
 * sense "press_dir" gives (default -1, against the axis, into the panel).
 */
export function buttonOffset(binding, amount) {
  const a = unitValue(amount) || 0;
  return binding.axis.map((c) => c * binding.pressDir * binding.travelM * a + 0);
}

/**
 * Everything the renderer draws from one frame. The result is a function of
 * the bindings and the frame alone.
 */
export function computeScene(bindings, frame) {
  const f = frame && typeof frame === 'object' ? frame : {};
  const knobs = bindings.knobs.map((b) => {
    const k = knobState(b, f);
    return { name: b.name, axis: b.axis, on: k.on, angleRad: k.angleDeg === null ? null : k.angleDeg * DEG };
  });
  return {
    needles: bindings.needles.map((b) => ({ name: b.name, axis: b.axis, angleRad: needleAngleDeg(b, f) * DEG })),
    knobs,
    indicators: bindings.indicators.map((b) => ({ name: b.name, color: b.color, level: indicatorLevel(b, f) })),
    flows: anyActive(bindings.flows, f, (b) => ({ fluid: b.fluid, level: rateLevel(b, f) })),
    streams: anyActive(bindings.streams, f, (b) => ({ fluid: b.fluid, level: rateLevel(b, f) }))
      .map((row) => ({ ...row, warmth: jetWarmth(row.fluid, f) })),
    pressures: bindings.pressureParts.map((b) => ({ name: b.name, ...pressureState(b, f) })),
    readouts: bindings.readouts.map((b) => ({
      name: b.name, label: b.label, lines: readoutLines(b, f), owned: HEADLINE_OWNS.includes(b.inputs[0]),
    })),
    heats: bindings.heats.map((b) => ({ name: b.name, level: heatLevel(b, f), ...heaterState(b, f) })),
    vibrates: anyActive(bindings.vibrates, f, (b) => ({ amplitudeM: b.amplitudeM })),
    levels: bindings.levels.map((b) => ({ name: b.name, axis: b.axis, ...levelState(b, f) })),
    status: publishedStatus(f),
    headline: headline(f),
    buzzer: f.buzzer === true,
  };
}

// The values the status strip lists, in order: [input name, label].
export const STATUS_ROWS = [
  ['temperature.brew_outlet', 'Brew water (in line)'],
  ['pressure.brew', 'Brew pressure (in line)'],
  ['temperature.steam_outlet', 'Steam (in line)'],
  ['pressure.steam', 'Steam pressure (in line)'],
  ['temperature.coffee', 'Coffee block casing'],
  ['temperature.steam', 'Steam block casing'],
  ['temperature.milk', 'Milk (wand)'],
  ['flow.coffee', 'Coffee flow'],
  ['flow.steam', 'Steam flow'],
  ['weight.drip_tray', 'Drip tray weight', 'optional'],
  ['current.mains', 'Mains current', 'bar', 10],
  ['confirm.heater_coffee', 'Coffee heater mains'],
  ['confirm.heater_steam', 'Steam heater mains'],
  ['switch.steam', 'Steam switch'],
  ['switch.hot_water', 'Hot water switch'],
  ['switch.tank_low', 'Tank low'],
  ['actuator.pump_coffee', 'Coffee pump'],
  ['actuator.pump_steam', 'Steam pump'],
  ['actuator.valve_three_way', 'Three-way valve'],
  ['actuator.valve_two_way', 'Two-way valve'],
  ['actuator.heater_coffee', 'Coffee heater'],
  ['actuator.heater_steam', 'Steam heater'],
];
export const NOT_PUBLISHED = '—';

/**
 * The status strip's rows for a frame: what the source published, with its
 * unit, a dash for each value it did not, and for each published value the
 * mark the source gave it in frame.quality: 'measured', 'estimated' or
 * 'commanded'. A value the source did not mark has mark null: it is never
 * presented as measured. A row may carry `bar`, 0..1, to draw beside the number.
 */
export function publishedStatus(frame) {
  const f = frame && typeof frame === 'object' ? frame : {};
  const rows = [];
  for (const [id, label, form, full] of STATUS_ROWS) {
    const v = readInput(f, id);
    const shown = formatValue(id, v);
    const published = shown !== null;
    // a value the machine may not have at all (a sensor fitted later) has no row until it is published
    if (!published && form === 'optional') continue;
    rows.push({
      id, label, text: published ? shown : NOT_PUBLISHED, on: published && (v === true || (isNum(v) && v !== 0)),
      published, mark: published ? markOf(f, id) : null,
      bar: published && form === 'bar' && isNum(v) ? unitValue(v / full) : null,
    });
  }
  return rows;
}

export function nextShellMode(mode) {
  const i = SHELL_MODES.indexOf(mode);
  return SHELL_MODES[(i + 1) % SHELL_MODES.length];
}

/**
 * The connection a pane is built from. The rule lives here:
 *   simulated: has a panelInput ({press(controlId), turn(controlId, value)}).
 *   real:      has none. Passing one is refused, so no code path from the
 *              viewer to a real machine's panel can exist.
 *              A real pane accepts only a source that itself declares, as an
 *              own property, that it carries a real machine's state
 *              (realMachine === true). Anything else is refused, including a
 *              source that declares itself a mock (isMock) or a simulated
 *              machine's stream (simulationOnly), a wrapper around either,
 *              and a subclass of either: what is labelled REAL MACHINE is
 *              never a stand-in or a simulation.
 * The label comes from "kind" and from nothing else.
 */
export function createPaneConnection(config) {
  if (!config || typeof config !== 'object') throw new TypeError('pane connection: a config object is required');
  const { kind, source } = config;
  if (!(kind in PANE_LABELS) || !Object.prototype.hasOwnProperty.call(PANE_LABELS, kind)) {
    throw new TypeError(`pane connection: kind must be "simulated" or "real", got ${JSON.stringify(kind)}`);
  }
  if (!source || typeof source.subscribe !== 'function') {
    throw new TypeError('pane connection: source must be a StateSource (subscribe(callback))');
  }
  if (kind === 'real' && source.isMock === true) {
    throw new TypeError('pane connection: a real machine pane must not be fed by a mock state source');
  }
  if (kind === 'real' && source.simulationOnly === true) {
    throw new TypeError("pane connection: a real machine pane must not be fed by a simulated machine's stream");
  }
  if (kind === 'real' && !(Object.prototype.hasOwnProperty.call(source, 'realMachine') && source.realMachine === true)) {
    throw new TypeError('pane connection: a real machine pane accepts only a source that declares it carries a real machine\'s state (realMachine)');
  }
  const conn = { kind, label: PANE_LABELS[kind], source, note: typeof config.note === 'string' ? config.note : '' };
  if (kind === 'real') {
    if ('panelInput' in config && config.panelInput != null) {
      throw new TypeError('pane connection: a real machine pane must not be given a panelInput; its panel controls act on nothing');
    }
    conn.controlsActive = false;
  } else {
    const p = config.panelInput;
    if (!p || typeof p.press !== 'function' || typeof p.turn !== 'function') {
      throw new TypeError('pane connection: a simulated pane needs a panelInput with press(controlId) and turn(controlId, value)');
    }
    conn.panelInput = p;
    conn.controlsActive = true;
  }
  return Object.freeze(conn);
}

/**
 * Operate a panel control through a pane connection. Returns true when the
 * input was delivered to the pane's simulator, false when it acted on nothing.
 */
export function activateControl(connection, binding, value) {
  if (!connection || connection.kind !== 'simulated' || !connection.panelInput) return false;
  if (!binding || (binding.kind !== 'button' && binding.kind !== 'knob')) return false;
  if (binding.kind === 'knob') {
    const v = unitValue(value);
    if (v === null) return false;
    connection.panelInput.turn(binding.control, v);
  } else {
    connection.panelInput.press(binding.control);
  }
  return true;
}

/**
 * Feed a view from a connection's state source. The view receives only
 * computeScene(bindings, frame): never the connection, its kind or its label.
 * Returns a function that stops the feed.
 */
export function attachView(connection, bindings, view) {
  const stop = connection.source.subscribe((frame) => view.setScene(computeScene(bindings, frame)));
  return typeof stop === 'function' ? stop : () => {};
}

/**
 * Which panes the page shows, from its URL parameters (a URLSearchParams or
 * anything with get()). "panes" is a comma list of kinds, so two simulated
 * machines can stand side by side; "pane" is one kind. The default is a
 * simulated pane beside the real machine's. Unknown kinds are an error, never
 * a silent substitution of one kind for the other.
 */
export function paneKinds(params) {
  const list = params.get('panes');
  const one = params.get('pane');
  const kinds = list ? list.split(',').map((k) => k.trim()).filter(Boolean) : one ? [one.trim()] : ['simulated', 'real'];
  if (kinds.length === 0 || kinds.length > 4) throw new TypeError('panes: give one to four pane kinds');
  for (const k of kinds) {
    if (!Object.prototype.hasOwnProperty.call(PANE_LABELS, k)) {
      throw new TypeError(`panes: kind must be "simulated" or "real", got ${JSON.stringify(k)}`);
    }
  }
  return kinds;
}

/**
 * How far a casing piece slides in the exploded view: along the one axis on
 * which its centre sits furthest out from the machine's centre (relative to
 * the machine's half size), by factor x the machine's size on that axis.
 * A piece centred on the machine does not move.
 */
export function explodeOffset(rel, half, size, factor) {
  let axis = -1;
  let best = 0.15;
  for (let i = 0; i < 3; i++) {
    const r = half[i] > 0 ? Math.abs(rel[i]) / half[i] : 0;
    if (r > best) { best = r; axis = i; }
  }
  const out = [0, 0, 0];
  if (axis >= 0) out[axis] = Math.sign(rel[axis]) * size[axis] * factor;
  return out;
}

// ---- the operator's headline: what someone making coffee watches ----

const UNITS = {
  'delivery.volume': ['ml', 0], 'delivery.time': ['s', 0], pressure: ['bar', 1], temperature: ['°C', 0], flow: ['ml/s', 1],
};

function figure(frame, input, label) {
  const v = readInput(frame, input);
  const value = isNum(v) ? v : null;
  const [unit, decimals] = UNITS[input] || UNITS[input.slice(0, input.indexOf('.'))];
  return { input, label, value, unit, decimals, mark: value === null ? null : markOf(frame, input) };
}

/** A headline figure's number as text, to its decimals; a dash when unpublished. */
export function figureNumber(fig, value = fig.value) {
  return value === null || value === undefined ? NOT_PUBLISHED : value.toFixed(fig.decimals);
}

/** A headline figure as text: its number, with a tilde when the machine marked it an estimate. */
export function figureText(fig, value = fig.value) {
  const n = figureNumber(fig, value);
  return n !== NOT_PUBLISHED && fig.mark === 'estimated' ? `~${n}` : n;
}

/**
 * The operator headline for a frame, or null when the machine does not publish
 * what it is doing (machine.state absent or not a state): then the headline
 * shows nothing at all rather than a guess.
 *
 *   { state, title, tone: 'quiet' | 'calm' | 'active' | 'alert' | 'fault',
 *     big, beside,        the largest figure and the one beside it (or null)
 *     tier: [...],        the next tier of figures
 *     small: [...],       minor figures
 *     progress: [...],    warm-up: [{ input, label, value: 0..1 | null }]
 *     notice }            a line that must not be missed, or null
 *
 * A figure is { input, label, value, unit, decimals, mark }; value is null when
 * that input is not published (shown as a dash). After a shot the machine keeps
 * publishing its volume and time, and "ready" shows them as the last shot.
 */
export function headline(frame) {
  const state = readInput(frame, 'machine.state');
  if (!MACHINE_STATES.includes(state)) return null;
  const f = frame;
  const h = { state, title: '', tone: 'calm', big: null, beside: null, tier: [], small: [], progress: [], notice: null };
  switch (state) {
    case 'brewing':
      h.title = 'Brewing';
      h.tone = 'active';
      h.big = figure(f, 'delivery.volume', 'Shot dispensed');
      h.beside = figure(f, 'delivery.time', 'Time');
      h.tier = [figure(f, 'pressure.brew', 'Pressure'), figure(f, 'temperature.brew_outlet', 'Temperature')];
      h.small = [figure(f, 'flow.coffee', 'Flow')];
      break;
    case 'steaming':
      h.title = 'Steaming';
      h.tone = 'active';
      h.big = figure(f, 'temperature.milk', 'Milk');
      h.tier = [figure(f, 'pressure.steam', 'Steam pressure'), figure(f, 'temperature.steam_outlet', 'Steam')];
      h.small = [figure(f, 'flow.steam', 'Flow')];
      break;
    case 'hot_water':
      h.title = 'Hot water';
      h.tone = 'active';
      h.big = figure(f, 'delivery.volume', 'Dispensed');
      h.beside = figure(f, 'delivery.time', 'Time');
      h.tier = [figure(f, 'temperature.brew_outlet', 'Temperature')];
      h.small = [figure(f, 'flow.coffee', 'Flow')];
      break;
    case 'heating':
      h.title = 'Heating';
      h.progress = [['ready.coffee', 'Coffee'], ['ready.steam', 'Steam']].map(([input, label]) => {
        const v = readInput(f, input);
        return { input, label, value: isNum(v) ? unitValue(v) : null };
      });
      break;
    case 'ready': {
      h.title = 'Ready';
      // the finished shot's figures hold for as long as the machine goes on publishing them
      const time = readInput(f, 'delivery.time');
      if (isNum(time) && time > 0) {
        h.big = figure(f, 'delivery.volume', 'Last shot');
        h.beside = figure(f, 'delivery.time', 'Time');
      }
      break;
    }
    case 'off':
      h.title = 'Off';
      h.tone = 'quiet';
      break;
    case 'needs_you':
      h.title = 'Needs you';
      h.tone = 'alert';
      break;
    default:
      h.title = 'Fault';
      h.tone = 'fault';
  }
  if (inputOn(f, 'switch.tank_low')) h.notice = 'Tank low: refill the water tank';
  return h;
}

// ---- frames from outside: shape check for a live state stream ----

export const FRAME_PARTS = Object.freeze({
  gauges: 'number', indicators: 'value', actuators: 'value', switches: 'value',
  temperatures: 'number', flows: 'value', pressures: 'number', weights: 'number', currents: 'number',
  confirms: 'value', delivery: 'number', ready: 'number', machine: 'state', quality: 'mark',
});

/**
 * Check one frame received from a live stream. Returns
 *   { ok: true, frame, unknown: [top-level keys that are not part of a frame] }
 * with `frame` holding only the documented parts, or
 *   { ok: false, error }
 * for something that is not a frame: not an object, a part that is not an
 * object, or a value of the wrong type. Every part is optional.
 */
export function checkFrame(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return { ok: false, error: 'a frame must be a JSON object' };
  const frame = {};
  const unknown = [];
  for (const [key, part] of Object.entries(value)) {
    if (key === 'buzzer') {
      if (typeof part !== 'boolean') return { ok: false, error: '"buzzer" must be true or false' };
      frame.buzzer = part;
      continue;
    }
    if (!Object.prototype.hasOwnProperty.call(FRAME_PARTS, key)) { unknown.push(key); continue; }
    if (!part || typeof part !== 'object' || Array.isArray(part)) return { ok: false, error: `"${key}" must be an object of id to value` };
    const kind = FRAME_PARTS[key];
    for (const [id, v] of Object.entries(part)) {
      const good = kind === 'mark' ? QUALITIES.includes(v)
        : kind === 'state' ? (id === 'state' && MACHINE_STATES.includes(v))
        : kind === 'number' ? isNum(v)
          : isNum(v) || v === true || v === false;
      if (!good) return { ok: false, error: `"${key}.${id}" has a value of the wrong kind: ${JSON.stringify(v)}` };
    }
    frame[key] = { ...part };
  }
  return { ok: true, frame, unknown };
}
