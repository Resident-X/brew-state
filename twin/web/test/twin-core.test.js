import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import {
  ManifestError, activateControl, attachView, buttonOffset, computeScene, createPaneConnection,
  HEADLINE_OWNS, INPUT_GROUPS, KINDS, STATUS_ROWS, captionOf, checkFrame, explodeOffset, figureNumber, figureText, formatValue, headline, heatLevel, heaterState, jetWarmth, inputOn, knobState, levelState, pressureState, rateLevel, readoutLines, publishedStatus, readInput, whenActive, indicatorLevel, needleAngleDeg, nextShellMode, paneKinds, parseManifest, sanitizeNodeName,
} from '../twin-core.js';
import { IdleStateSource, LivePanelInput, LiveStateSource, MockStateSource } from '../state-source.js';

// Synthetic fixtures only: none of these names exist in the real model.
const FIXTURE = {
  nodes: [
    { name: 'TST-needle-a', kind: 'needle', input: 'gauge.tst_a', axis: 'y', min_deg: 0, max_deg: -270 },
    { name: 'TST-needle-b', kind: 'needle', input: 'gauge.tst_b', axis: 'z', min_deg: 30, max_deg: 130 },
    { name: 'TST-key-1', kind: 'button', control: 'tst_key', axis: 'z', travel_m: 0.002 },
    { name: 'TST-knob-1', kind: 'knob', control: 'tst_knob', input: 'switch.tst_dial', axis: 'y', min_deg: 15, max_deg: 90 },
    { name: 'TST-lamp-1', kind: 'indicator', input: 'indicator.tst_lamp', color: [1, 0.5, 0] },
    { name: 'TST-case', kind: 'shell' },
    { name: 'TST-part', kind: 'internal', label: 'Test part' },
    { name: 'TST.board.001', kind: 'board', label: 'Test board' },
  ],
};
const bindings = () => parseManifest(FIXTURE);
// the documented frame: a mock frame has exactly these parts and ids
// (`weights` is part of the frame too, but the default mock does not publish it)
const FRAME_KEYS = ['actuators', 'buzzer', 'confirms', 'currents', 'delivery', 'flows', 'gauges', 'indicators', 'machine', 'pressures', 'quality', 'ready', 'switches', 'temperatures'];
const deg = (rad) => (rad * 180) / Math.PI;
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);

function manualSource() {
  const subs = new Set();
  return {
    realMachine: true,
    subscribe(cb) { subs.add(cb); return () => subs.delete(cb); },
    publish(frame) { for (const cb of subs) cb(frame); },
    count: () => subs.size,
  };
}
function recordingPanel() {
  const calls = [];
  return { calls, press: (id) => calls.push(['press', id]), turn: (id, v) => calls.push(['turn', id, v]) };
}
function recordingView() {
  const scenes = [];
  const args = [];
  return { scenes, args, setScene(...a) { args.push(a); scenes.push(a[0]); } };
}

test('needle angle at min, max and mid of the published gauge value', function needleAngleFollowsTheGaugeValue() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const [a, b] = bindings().needles;
  close(needleAngleDeg(a, { gauges: { tst_a: 0 } }), 0);
  close(needleAngleDeg(a, { gauges: { tst_a: 1 } }), -270);
  close(needleAngleDeg(a, { gauges: { tst_a: 0.5 } }), -135);
  close(needleAngleDeg(b, { gauges: { tst_b: 0 } }), 30);
  close(needleAngleDeg(b, { gauges: { tst_b: 1 } }), 130);
  close(needleAngleDeg(b, { gauges: { tst_b: 0.25 } }), 55);
});

test('needle clamps out-of-range values and rests at min for missing or non-numeric ones', function needleClampsAndRestsWhenAbsent() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const [a, b] = bindings().needles;
  close(needleAngleDeg(a, { gauges: { tst_a: 1.7 } }), -270);
  close(needleAngleDeg(a, { gauges: { tst_a: -0.4 } }), 0);
  close(needleAngleDeg(b, { gauges: { tst_b: Infinity } }), 30);
  close(needleAngleDeg(b, { gauges: { tst_b: NaN } }), 30);
  close(needleAngleDeg(b, { gauges: { tst_b: '0.5' } }), 30);
  close(needleAngleDeg(b, { gauges: {} }), 30);
  close(needleAngleDeg(b, {}), 30);
  close(needleAngleDeg(b, undefined), 30);
  // each needle reads its own gauge, not a neighbour's
  close(needleAngleDeg(b, { gauges: { tst_a: 1 } }), 30);
});

test('indicator level follows booleans and levels, dark when absent or malformed', function indicatorLevelFollowsTheFrame() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const [lamp] = bindings().indicators;
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: true } }), 1);
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: false } }), 0);
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: 0.4 } }), 0.4);
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: 3 } }), 1);
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: -1 } }), 0);
  assert.equal(indicatorLevel(lamp, { indicators: { tst_lamp: 'on' } }), 0);
  assert.equal(indicatorLevel(lamp, { indicators: { other: true } }), 0);
  assert.equal(indicatorLevel(lamp, {}), 0);
});

test('a frame maps to needle rotations, indicator levels, knob positions and the buzzer', function frameMapsToTheScene() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const scene = computeScene(bindings(), {
    gauges: { tst_a: 1 / 3, tst_b: 1 }, indicators: { tst_lamp: true }, buzzer: true, switches: { tst_dial: true },
  });
  assert.deepEqual(scene.needles.map((n) => n.name), ['TST-needle-a', 'TST-needle-b']);
  close(deg(scene.needles[0].angleRad), -90);
  assert.deepEqual(scene.needles[0].axis, [0, 1, 0]);
  close(deg(scene.needles[1].angleRad), 130);
  assert.deepEqual(scene.needles[1].axis, [0, 0, 1]);
  assert.deepEqual(scene.indicators, [{ name: 'TST-lamp-1', color: [1, 0.5, 0], level: 1 }]);
  assert.equal(scene.knobs.length, 1);
  close(deg(scene.knobs[0].angleRad), 90);
  assert.equal(scene.knobs[0].on, true);
  assert.equal(scene.buzzer, true);
});

test('an empty, null or partial frame draws the machine at rest with the buzzer silent', function emptyFrameDrawsTheMachineAtRest() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  for (const frame of [{}, null, undefined, { gauges: null, indicators: null }, { buzzer: 'yes' }, { buzzer: 1 }]) {
    const scene = computeScene(bindings(), frame);
    close(deg(scene.needles[0].angleRad), 0);
    close(deg(scene.needles[1].angleRad), 30);
    assert.equal(scene.indicators[0].level, 0);
    assert.deepEqual(scene.knobs, [{ name: 'TST-knob-1', axis: [0, 1, 0], on: null, angleRad: null }]);
    assert.equal(scene.buzzer, false);
  }
});

test('the drawn scene is a function of the published frame alone', function sceneIsAFunctionOfTheFrameAlone() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const b = bindings();
  const frame = { gauges: { tst_a: 0.2, tst_b: 0.9 }, indicators: { tst_lamp: 0.5 }, buzzer: false };
  const first = computeScene(b, frame);
  // fields that are not part of the published state change nothing
  const noisy = computeScene(b, { ...frame, simulated: true, kind: 'real', needles: [{ angleRad: 9 }], label: 'x' });
  assert.deepEqual(noisy, first);
  // nothing is remembered between frames
  computeScene(b, { gauges: { tst_a: 1, tst_b: 1 }, indicators: { tst_lamp: true }, buzzer: true });
  assert.deepEqual(computeScene(b, frame), first);
  // and a different published value does change it
  assert.notDeepEqual(computeScene(b, { ...frame, gauges: { tst_a: 0.3, tst_b: 0.9 } }), first);
});

test('a view draws nothing until its source publishes, then exactly one scene per frame, and stops when detached', function viewDrawsOneScenePerFrame() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const b = bindings();
  const source = manualSource();
  const view = recordingView();
  const stop = attachView(createPaneConnection({ kind: 'real', source }), b, view);
  assert.equal(view.scenes.length, 0);
  const f1 = { gauges: { tst_a: 1 }, indicators: {}, buzzer: false };
  const f2 = { gauges: { tst_a: 0 }, indicators: { tst_lamp: true }, buzzer: true };
  source.publish(f1);
  source.publish(f2);
  assert.deepEqual(view.scenes, [computeScene(b, f1), computeScene(b, f2)]);
  stop();
  assert.equal(source.count(), 0);
  source.publish(f1);
  assert.equal(view.scenes.length, 2);
  // a source that publishes nothing draws nothing
  const idle = recordingView();
  attachView(createPaneConnection({ kind: 'real', source: new IdleStateSource() }), b, idle);
  assert.equal(idle.scenes.length, 0);
});

test('a simulated and a real connection publishing the same frames drive the view identically', function simulatedAndRealConnectionsDriveTheViewIdentically() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const b = bindings();
  const frames = [
    { gauges: { tst_a: 0.1 }, indicators: { tst_lamp: false }, buzzer: false },
    { gauges: { tst_a: 0.8, tst_b: 0.4 }, indicators: { tst_lamp: true }, buzzer: true, switches: { tst_dial: true } },
  ];
  const seen = {};
  for (const kind of ['simulated', 'real']) {
    const source = manualSource();
    const view = recordingView();
    const config = kind === 'simulated' ? { kind, source, panelInput: recordingPanel() } : { kind, source };
    attachView(createPaneConnection(config), b, view);
    frames.forEach((f) => source.publish(f));
    seen[kind] = view;
  }
  assert.deepEqual(seen.simulated.args, seen.real.args);
  // the view is handed the scene and nothing else: no connection, kind or label reaches it
  for (const args of seen.real.args) {
    assert.equal(args.length, 1);
    assert.deepEqual(Object.keys(args[0]).sort(), ['buzzer', 'flows', 'headline', 'heats', 'indicators', 'knobs', 'levels', 'needles', 'pressures', 'readouts', 'status', 'streams', 'vibrates']);
    assert.doesNotMatch(JSON.stringify(args[0]), /simulated|real|REAL MACHINE|SIMULATED/);
  }
});

test('the mock source publishes plain state frames that carry no mark of being simulated', function mockFramesCarryNoMarkOfSimulation() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = new MockStateSource({ gauges: ['tst_brew', 'tst_steam'], indicators: ['tst_power'], controls: ['tst_power', 'tst_cup'] });
  const frames = [];
  mock.subscribe((f) => frames.push(f));
  for (let i = 0; i < 400; i++) mock.advance(0.1);
  assert.ok(frames.length > 400);
  for (const f of frames) {
    assert.deepEqual(Object.keys(f).sort(), FRAME_KEYS);
    assert.equal(typeof f.buzzer, 'boolean');
    for (const v of Object.values(f.gauges)) assert.ok(v >= 0 && v <= 1);
    assert.doesNotMatch(JSON.stringify(f), /mock|simulat/i);
    assert.equal('isMock' in f, false);
  }
});

test('a real pane given a panel input is refused', function realPaneGivenAPanelInputIsRefused() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const source = manualSource();
  assert.throws(
    () => createPaneConnection({ kind: 'real', source, panelInput: recordingPanel() }),
    /real machine pane must not be given a panelInput/,
  );
  const real = createPaneConnection({ kind: 'real', source });
  assert.equal('panelInput' in real, false);
  assert.equal(real.controlsActive, false);
  // and one cannot be attached afterwards
  assert.ok(Object.isFrozen(real));
  assert.throws(() => { 'use strict'; real.panelInput = recordingPanel(); }, TypeError);
});

test('operating every key and knob of a real pane delivers no input anywhere', function realPaneControlsDeliverNothing() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const b = bindings();
  const real = createPaneConnection({ kind: 'real', source: manualSource() });
  for (const control of [...b.buttons, ...b.knobs]) {
    assert.equal(activateControl(real, control, 1), false);
  }
  // even a forged object that claims to be real and carries a panel input is not acted on
  const panel = recordingPanel();
  const forged = { kind: 'real', panelInput: panel, controlsActive: true };
  for (const control of [...b.buttons, ...b.knobs]) {
    assert.equal(activateControl(forged, control, 1), false);
  }
  assert.deepEqual(panel.calls, []);
});

test('a pane labelled real machine refuses a mock state source', function realPaneRefusesTheStandIn() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const mock = new MockStateSource({ gauges: ['tst_a'], indicators: [], controls: ['tst_key'], autoplay: false });
  assert.throws(() => createPaneConnection({ kind: 'real', source: mock }), /must not be fed by a mock state source/);
  assert.throws(() => createPaneConnection({ kind: 'real', source: mock, note: 'development' }), /mock state source/);
  // the same mock is what a simulated pane is built from
  const sim = createPaneConnection({ kind: 'simulated', source: mock, panelInput: mock.panelInput });
  assert.equal(sim.label, 'SIMULATED');
  // the idle source, which declares it carries a real machine's state, is accepted
  assert.equal(createPaneConnection({ kind: 'real', source: new IdleStateSource() }).label, 'REAL MACHINE');
});

test('a real pane accepts only a source that declares it carries a real machine, however the source is built', function realPaneIsOptIn() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const mock = new MockStateSource({ gauges: ['tst_a'], indicators: [], controls: ['tst_key'], autoplay: false });
  const refused = /accepts only a source that declares/;
  // neither flag, nor the declaration
  assert.throws(() => createPaneConnection({ kind: 'real', source: { subscribe() { return () => {}; } } }), refused);
  // the declaration must be true, and must be the source's own
  assert.throws(() => createPaneConnection({ kind: 'real', source: { realMachine: 'yes', subscribe() { return () => {}; } } }), refused);
  const inherited = Object.create({ realMachine: true });
  inherited.subscribe = () => () => {};
  assert.throws(() => createPaneConnection({ kind: 'real', source: inherited }), refused);
  // a wrapper forwarding subscribe to the stand-in
  const wrapper = { subscribe: (cb) => mock.subscribe(cb) };
  assert.throws(() => createPaneConnection({ kind: 'real', source: wrapper }), refused);
  // a subclass of the stand-in, and one of the live source
  class Sub extends MockStateSource {}
  const sub = new Sub({ gauges: [], indicators: [], controls: [], autoplay: false });
  assert.throws(() => createPaneConnection({ kind: 'real', source: sub }), /mock|accepts only/);
  class LiveSub extends LiveStateSource {}
  assert.throws(() => createPaneConnection({ kind: 'real', source: new LiveSub('', fakeStream()) }), /simulated machine's stream|accepts only/);
  // the refusal names the pane kind
  assert.throws(() => createPaneConnection({ kind: 'real', source: wrapper }), /real machine pane/);
  // the idle source declares it and is accepted; the stand-in and the live source never declare it
  assert.equal(new IdleStateSource().realMachine, true);
  assert.equal(Object.prototype.hasOwnProperty.call(mock, 'realMachine'), false);
  assert.equal(createPaneConnection({ kind: 'real', source: new IdleStateSource() }).kind, 'real');
  // a simulated pane is not held to the declaration
  assert.equal(createPaneConnection({ kind: 'simulated', source: wrapper, panelInput: recordingPanel() }).label, 'SIMULATED');
});

test('the page shows a simulated pane beside the real one by default, and two simulated panes on request', function pageShowsLabelledPanesSideBySide() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const q = (text) => new URLSearchParams(text);
  assert.deepEqual(paneKinds(q('')), ['simulated', 'real']);
  assert.deepEqual(paneKinds(q('pane=real')), ['real']);
  assert.deepEqual(paneKinds(q('pane=simulated')), ['simulated']);
  assert.deepEqual(paneKinds(q('panes=simulated,simulated')), ['simulated', 'simulated']);
  assert.deepEqual(paneKinds(q('panes=real, simulated')), ['real', 'simulated']);
  // a misspelt kind is an error, not a pane of the other kind
  for (const bad of ['pane=Real', 'pane=mock', 'panes=simulated,rael', 'panes=simulated,toString', 'panes=,', 'panes=real,real,real,real,real']) {
    assert.throws(() => paneKinds(q(bad)), /panes: /, bad);
  }
  // two simulated panes each get their own machine: operating one leaves the other alone
  const make = () => new MockStateSource({ gauges: ['tst_a'], indicators: ['tst_power'], controls: ['tst_power'], autoplay: false });
  const [m1, m2] = [make(), make()];
  const c1 = createPaneConnection({ kind: 'simulated', source: m1, panelInput: m1.panelInput });
  const c2 = createPaneConnection({ kind: 'simulated', source: m2, panelInput: m2.panelInput });
  assert.equal(c1.label, 'SIMULATED');
  assert.equal(c2.label, 'SIMULATED');
  activateControl(c1, { kind: 'button', control: 'tst_power' });
  assert.equal(m1.frame().indicators.tst_power, true);
  assert.equal(m2.frame().indicators.tst_power, false);
});

test('a casing piece slides out along the axis it sits furthest out on, and a centred piece stays', function casingPieceSlidesOutAlongItsAxis() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
  const half = [0.1, 0.2, 0.15];
  const size = [0.2, 0.4, 0.3];
  assert.deepEqual(explodeOffset([-0.1, 0.01, 0], half, size, 0.5), [-0.1, 0, 0]);
  assert.deepEqual(explodeOffset([0.01, 0.2, 0.02], half, size, 0.5), [0, 0.2, 0]);
  assert.deepEqual(explodeOffset([0.02, -0.05, -0.15], half, size, 0.5), [0, 0, -0.15]);
  // relative to the machine's proportions, not the largest raw distance
  assert.deepEqual(explodeOffset([0.09, 0.1, 0], half, size, 1), [0.2, 0, 0]);
  assert.deepEqual(explodeOffset([0.005, 0.01, -0.01], half, size, 0.5), [0, 0, 0]);
  assert.deepEqual(explodeOffset([0, 0, 0], [0, 0, 0], size, 0.5), [0, 0, 0]);
});

test('a simulated pane delivers a key press and a knob turn to its own panel input', function simulatedPaneDeliversPressesToItsPanelInput() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const b = bindings();
  const panel = recordingPanel();
  const other = recordingPanel();
  const sim = createPaneConnection({ kind: 'simulated', source: manualSource(), panelInput: panel });
  createPaneConnection({ kind: 'simulated', source: manualSource(), panelInput: other });
  assert.equal(sim.controlsActive, true);
  assert.equal(activateControl(sim, b.buttons[0]), true);
  assert.equal(activateControl(sim, b.knobs[0], 0.75), true);
  assert.equal(activateControl(sim, b.knobs[0], 7), true);
  assert.deepEqual(panel.calls, [['press', 'tst_key'], ['turn', 'tst_knob', 0.75], ['turn', 'tst_knob', 1]]);
  assert.deepEqual(other.calls, []);
  // a part that is not a control, or a knob turn with no position, is not an input
  assert.equal(activateControl(sim, b.labelled[0]), false);
  assert.equal(activateControl(sim, b.knobs[0], undefined), false);
  assert.equal(activateControl(sim, null), false);
  assert.equal(panel.calls.length, 3);
});

test('a simulated pane without a usable panel input, or any pane without a source, is refused', function paneWithoutUsableInputsIsRefused() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const source = manualSource();
  assert.throws(() => createPaneConnection({ kind: 'simulated', source }), /needs a panelInput/);
  assert.throws(() => createPaneConnection({ kind: 'simulated', source, panelInput: { press() {} } }), /needs a panelInput/);
  assert.throws(() => createPaneConnection({ kind: 'real' }), /source must be a StateSource/);
  assert.throws(() => createPaneConnection({ kind: 'simulated', source: {}, panelInput: recordingPanel() }), /source must be a StateSource/);
  assert.throws(() => createPaneConnection(null), /config object is required/);
});

test('the pane label comes from the connection kind and every connection has one', function paneLabelComesFromTheConnectionKind() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const source = manualSource();
  assert.equal(createPaneConnection({ kind: 'real', source }).label, 'REAL MACHINE');
  assert.equal(createPaneConnection({ kind: 'simulated', source, panelInput: recordingPanel() }).label, 'SIMULATED');
  // no connection can exist without a known kind, so none can exist without a label
  for (const kind of [undefined, null, '', 'Real', 'REAL', 'sim', 'toString', 'constructor', 1]) {
    assert.throws(() => createPaneConnection({ kind, source, panelInput: recordingPanel() }), /kind must be "simulated" or "real"/);
  }
  // a caller cannot supply or override the label
  const c = createPaneConnection({ kind: 'real', source, label: 'SIMULATED' });
  assert.equal(c.label, 'REAL MACHINE');
  assert.throws(() => { 'use strict'; c.label = 'SIMULATED'; }, TypeError);
});

test('the label does not change with anything the state stream publishes', function labelDoesNotChangeWithTheStream() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const source = manualSource();
  const real = createPaneConnection({ kind: 'real', source });
  attachView(real, bindings(), recordingView());
  source.publish({ kind: 'simulated', label: 'SIMULATED', simulated: true, gauges: {}, indicators: {}, buzzer: false });
  assert.equal(real.label, 'REAL MACHINE');
  assert.equal(real.kind, 'real');
  assert.equal(real.controlsActive, false);
});

test('a well-formed manifest becomes bindings grouped by kind', function wellFormedManifestBecomesBindings() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
  const b = bindings();
  assert.deepEqual(b.needles.map((n) => [n.input, n.minDeg, n.maxDeg]), [['tst_a', 0, -270], ['tst_b', 30, 130]]);
  assert.deepEqual(b.buttons.map((n) => [n.control, n.travelM, n.axis]), [['tst_key', 0.002, [0, 0, 1]]]);
  assert.deepEqual(b.knobs.map((n) => n.control), ['tst_knob']);
  assert.deepEqual(b.indicators.map((n) => n.input), ['tst_lamp']);
  assert.deepEqual(b.shells.map((n) => n.name), ['TST-case']);
  assert.deepEqual(b.labelled.map((n) => [n.kind, n.label]), [['internal', 'Test part'], ['board', 'Test board']]);
  assert.equal(b.byName.size, 8);
  assert.equal(b.all.length, 8);
  // the bare array form is accepted too, and names are matched as a glTF loader spells them
  assert.equal(parseManifest(FIXTURE.nodes).byName.size, 8);
  assert.equal(b.byName.get('TST.board.001')[0].nodeName, 'TSTboard001');
  assert.equal(sanitizeNodeName('a b[1]:c/d.e'), 'a_b1cde');
  assert.deepEqual(parseManifest({ nodes: [] }).needles, []);
});

test('malformed manifest entries are rejected with an error naming the entry and the fault', function malformedManifestEntriesAreRejected() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
  const bad = (entry, pattern) => {
    assert.throws(() => parseManifest({ nodes: [FIXTURE.nodes[0], entry] }), (e) => {
      assert.ok(e instanceof ManifestError, `expected ManifestError, got ${e}`);
      assert.match(e.message, /manifest node 1/);
      assert.match(e.message, pattern);
      return true;
    });
  };
  bad({ name: 'TST-x', kind: 'needle', input: 'gauge.q', axis: 'y', min_deg: 0 }, /"TST-x".*min_deg.*max_deg/);
  bad({ name: 'TST-x', kind: 'needle', input: 'gauge.q', axis: 'y', min_deg: '0', max_deg: 90 }, /min_deg/);
  bad({ name: 'TST-x', kind: 'needle', input: 'gauge.q', axis: 'w', min_deg: 0, max_deg: 90 }, /axis/);
  bad({ name: 'TST-x', kind: 'needle', input: 'gauge.q', min_deg: 0, max_deg: 90 }, /axis/);
  bad({ name: 'TST-x', kind: 'needle', input: 'indicator.q', axis: 'y', min_deg: 0, max_deg: 90 }, /"gauge\.<id>"/);
  bad({ name: 'TST-x', kind: 'needle', input: 'gauge.', axis: 'y', min_deg: 0, max_deg: 90 }, /"gauge\.<id>"/);
  bad({ name: 'TST-x', kind: 'needle', axis: 'y', min_deg: 0, max_deg: 90 }, /input/);
  bad({ name: 'TST-x', kind: 'button', axis: 'z', travel_m: 0.002 }, /control/);
  bad({ name: 'TST-x', kind: 'button', control: 'k', axis: 'z' }, /travel_m/);
  bad({ name: 'TST-x', kind: 'button', control: 'k', axis: 'z', travel_m: -1 }, /travel_m/);
  bad({ name: 'TST-x', kind: 'button', control: 'k', axis: 'z', travel_m: 0.001, press_dir: 0 }, /press_dir/);
  bad({ name: 'TST-x', kind: 'knob', control: '', input: 'switch.k', axis: 'y', min_deg: 0, max_deg: 90 }, /control/);
  bad({ name: 'TST-x', kind: 'knob', control: 'k', input: 'switch.k', axis: 'y', min_deg: 0, max_deg: NaN }, /max_deg/);
  bad({ name: 'TST-x', kind: 'knob', control: 'k', axis: 'y', min_deg: 0, max_deg: 90 }, /"input" must name a state input/);
  bad({ name: 'TST-x', kind: 'knob', control: 'k', input: 'k', axis: 'y', min_deg: 0, max_deg: 90 }, /"input" must name a state input/);
  bad({ name: 'TST-x', kind: 'knob', control: 'k', input: 'control.k', axis: 'y', min_deg: 0, max_deg: 90 }, /state input/);
  bad({ name: 'TST-x', kind: 'indicator', input: 'indicator.q', color: [1, 0] }, /color/);
  bad({ name: 'TST-x', kind: 'indicator', input: 'indicator.q', color: [1, 0, 2] }, /color/);
  bad({ name: 'TST-x', kind: 'indicator', input: 'gauge.q', color: [1, 0, 0] }, /"indicator\.<id>"/);
  bad({ name: 'TST-x', kind: 'internal' }, /label/);
  bad({ name: 'TST-x', kind: 'board', label: '  ' }, /label/);
  bad({ name: 'TST-x', kind: 'gizmo' }, /unknown kind "gizmo"/);
  bad({ name: 'TST-x' }, /unknown kind/);
  bad({ kind: 'shell' }, /"name"/);
  bad({ name: 'TST-needle-a', kind: 'needle', input: 'gauge.q', axis: 'y', min_deg: 0, max_deg: 9 }, /second "needle" entry for the same object/);
  bad({ name: 'TST-x', kind: 'flow', when: ['actuator.p'], fluid: 'oil' }, /fluid/);
  bad({ name: 'TST-x', kind: 'flow', when: [], fluid: 'water' }, /"when" must be a non-empty list/);
  bad({ name: 'TST-x', kind: 'flow', fluid: 'water' }, /"when"/);
  bad({ name: 'TST-x', kind: 'stream', when: ['pump_coffee'], fluid: 'coffee' }, /"when" entry must name a state input/);
  bad({ name: 'TST-x', kind: 'stream', when: ['motor.p'], fluid: 'coffee' }, /state input/);
  bad({ name: 'TST-x', kind: 'heat', input: 'gauge.q', min_c: 20, max_c: 150 }, /"temperature\.<id>"/);
  bad({ name: 'TST-x', kind: 'heat', input: 'temperature.q', min_c: 150, max_c: 150 }, /max_c/);
  bad({ name: 'TST-x', kind: 'heat', input: 'temperature.q', max_c: 150 }, /min_c/);
  bad({ name: 'TST-x', kind: 'vibrate', when: ['actuator.p'], amplitude_m: -1 }, /amplitude_m/);
  bad({ name: 'TST-x', kind: 'level', input: 'switch.q', axis: 'y', low_scale: 0 }, /low_scale/);
  bad({ name: 'TST-x', kind: 'level', input: 'switch.q', axis: 'y' }, /low_scale/);
  bad({ name: 'TST-x', kind: 'level', input: 'temperature.q', axis: 'y', low_scale: 0.1 }, /"switch\.<id>"/);
  bad({ name: 'TST-x', kind: 'level', input: 'level.q', axis: 'y', low_scale: 0.1 }, /state input/);
  bad({ name: 'TST-x', kind: 'level', input: 'switch.q', low_scale: 0.1 }, /axis/);
  bad({ name: 'TST-x', kind: 'flow', when: ['level.tank'], fluid: 'water' }, /state input/);
  bad({ name: 'TST-x', kind: 'flow', when: ['actuator.p'], unless: 'actuator.v', fluid: 'water' }, /"unless" must be a list/);
  bad({ name: 'TST-x', kind: 'flow', when: ['actuator.p'], unless: ['valve'], fluid: 'water' }, /"unless" entry must name a state input/);
  bad(null, /must be an object/);
  bad('TST-x', /must be an object/);
  for (const m of [null, undefined, {}, { nodes: 'x' }, 'x', 3]) {
    assert.throws(() => parseManifest(m), /manifest must be/);
  }
});

test('a pressed key travels into the panel by its travel and returns to rest', function pressedKeyTravelsAndReturns() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C6: A pane's label and whether its controls act come from its connection, and a real pane has no panel input
  const [key] = bindings().buttons;
  assert.deepEqual(buttonOffset(key, 0), [0, 0, 0]);
  assert.deepEqual(buttonOffset(key, 1), [0, 0, -0.002]);
  assert.deepEqual(buttonOffset(key, 0.5), [0, 0, -0.001]);
  assert.deepEqual(buttonOffset(key, 4), [0, 0, -0.002]);
  assert.deepEqual(buttonOffset(key, undefined), [0, 0, 0]);
  // the manifest may state the press sense along the axis
  const out = parseManifest([{ name: 'TST-key-2', kind: 'button', control: 'k', axis: 'y', travel_m: 0.003, press_dir: 1 }]).buttons[0];
  assert.deepEqual(buttonOffset(out, 1), [0, 0.003, 0]);
  const into = parseManifest([{ name: 'TST-key-3', kind: 'button', control: 'k', axis: 'y', travel_m: 0.003, press_dir: -1 }]).buttons[0];
  assert.deepEqual(buttonOffset(into, 1), [0, -0.003, 0]);
});

test('the casing cycles solid, ghosted, hidden and back', function casingCyclesThroughItsModes() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
  assert.equal(nextShellMode('solid'), 'ghosted');
  assert.equal(nextShellMode('ghosted'), 'hidden');
  assert.equal(nextShellMode('hidden'), 'solid');
  assert.equal(nextShellMode('nonsense'), 'solid');
});

test('the mock cycle heats, brews with pressure rising on the brew gauge, and sounds the buzzer', function standInCycleHeatsBrewsAndSoundsTheBuzzer() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = new MockStateSource({
    gauges: ['tst_brew_pressure', 'tst_steam'], indicators: ['tst_power'], controls: ['tst_power', 'tst_cup'], autoplay: false,
  });
  assert.equal(mock.frame().indicators.tst_power, false);
  // a brew key does nothing while the machine is off
  mock.panelInput.press('tst_cup');
  mock.advance(3);
  assert.equal(mock.frame().gauges.tst_brew_pressure, 0);
  mock.panelInput.press('tst_power');
  for (let i = 0; i < 300; i++) mock.advance(0.1);
  assert.equal(mock.frame().indicators.tst_power, true);
  mock.panelInput.press('tst_cup');
  let peak = 0;
  let buzzed = false;
  for (let i = 0; i < 200; i++) {
    mock.advance(0.1);
    const f = mock.frame();
    peak = Math.max(peak, f.gauges.tst_brew_pressure);
    buzzed = buzzed || f.buzzer;
  }
  assert.ok(peak > 0.5 && peak <= 1, `brew gauge peaked at ${peak}`);
  assert.ok(buzzed, 'the buzzer sounds at the end of the brew');
  assert.ok(mock.frame().gauges.tst_brew_pressure < 0.05, 'pressure falls after the brew');
});

// ---- operation mirrored from published state, and parts moved by hand ----

const OPERATION = {
  nodes: [
    { name: 'TST-tube', kind: 'internal', label: 'Test tube' },
    { name: 'TST-tube', kind: 'flow', when: ['actuator.tst_pump', 'actuator.tst_valve'], fluid: 'water' },
    { name: 'TST-tube', kind: 'heat', input: 'temperature.tst_block', min_c: 20, max_c: 150 },
    { name: 'TST-jet', kind: 'stream', when: ['actuator.tst_pump', 'switch.tst_dial'], fluid: 'steam' },
    { name: 'TST-pump', kind: 'internal', label: 'Test pump' },
    { name: 'TST-pump', kind: 'vibrate', when: ['actuator.tst_pump'], amplitude_m: 0.0004 },
    { name: 'TST-water', kind: 'level', input: 'switch.tst_low', axis: 'y', low_scale: 0.12 },
    { name: 'TST-spout', kind: 'stream', when: ['flow.tst_meter'], fluid: 'coffee', rate: 'flow.tst_meter', rate_max: 4 },
    { name: 'TST-group', kind: 'pressure', input: 'pressure.tst_brew', max_bar: 12 },
    { name: 'TST-anchor', kind: 'readout', inputs: ['temperature.tst_block', 'pressure.tst_brew', 'flow.tst_meter', 'actuator.tst_pump'], label: 'Test block' },
  ],
};
const operation = () => parseManifest(OPERATION);

test('a "when" entry is active only while every input it lists is on', function whenEntryIsActiveOnlyWhileEveryInputIsOn() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [flow] = operation().flows;
  assert.equal(whenActive(flow, { actuators: { tst_pump: true, tst_valve: true } }), true);
  assert.equal(whenActive(flow, { actuators: { tst_pump: 1, tst_valve: 0.4 } }), true);
  assert.equal(whenActive(flow, { actuators: { tst_pump: true, tst_valve: false } }), false);
  assert.equal(whenActive(flow, { actuators: { tst_pump: 0, tst_valve: true } }), false);
  // an input the source does not publish is off, and nothing throws
  assert.equal(whenActive(flow, { actuators: { tst_pump: true } }), false);
  assert.equal(whenActive(flow, { actuators: {} }), false);
  assert.equal(whenActive(flow, {}), false);
  assert.equal(whenActive(flow, null), false);
  assert.equal(whenActive(flow, { actuators: null }), false);
  // values that are not a published on are off
  for (const v of ['on', NaN, null, undefined, {}, Infinity]) {
    assert.equal(whenActive(flow, { actuators: { tst_pump: v, tst_valve: true } }), false, String(v));
  }
  // each namespace reads its own part of the frame
  assert.equal(readInput({ switches: { tst_dial: true } }, 'switch.tst_dial'), true);
  assert.equal(readInput({ actuators: { tst_dial: true } }, 'switch.tst_dial'), undefined);
  assert.equal(readInput({ temperatures: { a: 93 } }, 'temperature.a'), 93);
  assert.equal(readInput({ flows: { a: 0.5 } }, 'flow.a'), 0.5);
  assert.equal(readInput({ levels: { a: 0.5 } }, 'level.a'), undefined, 'the machine publishes no level');
  assert.equal(readInput({ gauges: { a: 0.2 } }, 'gauge.a'), 0.2);
  assert.equal(readInput({ indicators: { a: true } }, 'indicator.a'), true);
  assert.equal(readInput({ constructor: { a: 1 } }, 'constructor.a'), undefined);
  assert.equal(inputOn({ flows: { a: 0 } }, 'flow.a'), false);
  assert.equal(inputOn({ flows: { a: true } }, 'flow.a'), true);
});

test('an "unless" input that is on switches the entry off; off or missing leaves it active', function unlessInputSwitchesTheEntryOff() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const b = parseManifest([
    { name: 'TST-group', kind: 'flow', when: ['actuator.tst_pump'], unless: ['actuator.tst_valve'], fluid: 'coffee' },
    { name: 'TST-outlet', kind: 'flow', when: ['actuator.tst_pump', 'actuator.tst_valve'], fluid: 'water' },
    { name: 'TST-both', kind: 'stream', when: ['actuator.tst_pump'], unless: ['actuator.tst_valve', 'switch.tst_dial'], fluid: 'coffee' },
  ]);
  const [group, outlet] = b.flows;
  const [both] = b.streams;
  assert.deepEqual(group.unless, ['actuator.tst_valve']);
  assert.deepEqual(outlet.unless, []);
  const fr = (pump, valve, dial) => ({ actuators: { tst_pump: pump, tst_valve: valve }, switches: { tst_dial: dial } });
  assert.equal(whenActive(group, fr(true, true)), false);
  assert.equal(whenActive(group, fr(true, false)), true);
  assert.equal(whenActive(group, fr(true, 0)), true);
  assert.equal(whenActive(group, { actuators: { tst_pump: true } }), true, 'a missing unless input is off');
  assert.equal(whenActive(group, fr(false, false)), false, 'unless does not make up for a when that is off');
  assert.equal(whenActive(group, {}), false);
  // the same two inputs send the water one way or the other, never both
  for (const valve of [true, false]) {
    assert.equal(whenActive(group, fr(true, valve)), !valve);
    assert.equal(whenActive(outlet, fr(true, valve)), valve);
  }
  // every unless input must be off
  assert.equal(whenActive(both, fr(true, false, false)), true);
  assert.equal(whenActive(both, fr(true, false, true)), false);
  assert.equal(whenActive(both, fr(true, true, false)), false);
});

test('an object with two entries of one kind is active when either is', function twoEntriesOfOneKindAreActiveWhenEitherIs() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const b = parseManifest([
    { name: 'TST-tee', kind: 'flow', when: ['actuator.tst_pump_a'], fluid: 'water' },
    { name: 'TST-tee', kind: 'flow', when: ['actuator.tst_pump_b'], fluid: 'steam' },
    { name: 'TST-tee', kind: 'internal', label: 'Test tee' },
    { name: 'TST-other', kind: 'flow', when: ['actuator.tst_pump_b'], fluid: 'water' },
  ]);
  assert.equal(b.flows.length, 3);
  const flows = (actuators) => computeScene(b, { actuators }).flows;
  assert.deepEqual(flows({}), [{ name: 'TST-tee', fluid: 'water', level: null, active: false }, { name: 'TST-other', fluid: 'water', level: null, active: false }]);
  assert.deepEqual(flows({ tst_pump_a: true })[0], { name: 'TST-tee', fluid: 'water', level: null, active: true });
  assert.deepEqual(flows({ tst_pump_b: true })[0], { name: 'TST-tee', fluid: 'steam', level: null, active: true });
  assert.deepEqual(flows({ tst_pump_a: true, tst_pump_b: true })[0], { name: 'TST-tee', fluid: 'water', level: null, active: true });
  assert.equal(flows({ tst_pump_a: true })[1].active, false);
  // one row per object, however many entries it has
  assert.equal(flows({}).length, 2);
});

test('heat runs from 0 at min_c to 1 at max_c and is absent when unpublished', function heatRunsBetweenItsBounds() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [heat] = operation().heats;
  const at = (c) => heatLevel(heat, { temperatures: { tst_block: c } });
  assert.equal(at(20), 0);
  assert.equal(at(150), 1);
  close(at(85), 0.5);
  assert.equal(at(-5), 0);
  assert.equal(at(400), 1);
  // unpublished is not the same as cold: there is then no tint at all
  assert.equal(heatLevel(heat, { temperatures: {} }), null);
  assert.equal(heatLevel(heat, {}), null);
  assert.equal(heatLevel(heat, { temperatures: { tst_block: '93' } }), null);
  assert.equal(heatLevel(heat, { temperatures: { tst_other: 150 } }), null);
});

test('tank water is drawn full while tank-low is off, low while it is on, and not at all when unpublished', function tankWaterFollowsTheTankLowSwitch() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [level] = operation().levels;
  assert.deepEqual(levelState(level, { switches: { tst_low: false } }), { shown: true, scale: 1 });
  assert.deepEqual(levelState(level, { switches: { tst_low: true } }), { shown: true, scale: 0.12 });
  assert.deepEqual(levelState(level, { switches: { tst_low: 0 } }), { shown: true, scale: 1 });
  assert.deepEqual(levelState(level, { switches: { tst_low: 1 } }), { shown: true, scale: 0.12 });
  // no published tank state: no water is shown, whatever else the frame carries
  for (const frame of [{}, null, { switches: {} }, { switches: { tst_other: true } }, { switches: { tst_low: 'low' } },
    { switches: { tst_low: null } }, { indicators: { water: true } }, { levels: { tank: 0.5 } }]) {
    assert.equal(levelState(level, frame).shown, false, JSON.stringify(frame));
  }
  const scene = (frame) => computeScene(operation(), frame).levels;
  assert.deepEqual(scene({}), [{ name: 'TST-water', axis: [0, 1, 0], shown: false, scale: 1 }]);
  assert.deepEqual(scene({ switches: { tst_low: true } }), [{ name: 'TST-water', axis: [0, 1, 0], shown: true, scale: 0.12 }]);
});

test('with its input absent, every kind of part shows nothing that asserts a state', function absentInputAssertsNothingForEveryKind() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  const b = parseManifest([...FIXTURE.nodes, ...OPERATION.nodes]);
  // a frame that publishes plenty, but none of the inputs these parts are bound to
  const unrelated = {
    gauges: { other: 1 }, indicators: { other: true }, actuators: { other: true }, switches: { other: true },
    temperatures: { other: 150 }, flows: { other: true }, pressures: { other: 9 }, controls: { tst_knob: 1 }, buzzer: false,
    quality: { 'temperature.tst_block': 'measured' },
  };
  for (const frame of [{}, null, undefined, unrelated]) {
    const scene = computeScene(b, frame);
    for (const n of scene.needles) close(deg(n.angleRad), b.needles.find((x) => x.name === n.name).minDeg);
    assert.ok(scene.knobs.length > 0 && scene.knobs.every((k) => k.angleRad === null && k.on === null));
    assert.ok(scene.indicators.every((i) => i.level === 0));
    assert.ok(scene.flows.length > 0 && scene.flows.every((f) => f.active === false));
    assert.ok(scene.streams.length > 0 && scene.streams.every((f) => f.active === false));
    assert.ok(scene.heats.length > 0 && scene.heats.every((h) => h.level === null));
    assert.ok(scene.pressures.length > 0 && scene.pressures.every((x) => x.level === null && x.bar === null));
    assert.ok(scene.readouts.length > 0 && scene.readouts.every((x) => x.lines.length === 0));
    assert.ok(scene.vibrates.length > 0 && scene.vibrates.every((v) => v.active === false));
    assert.ok(scene.levels.length > 0 && scene.levels.every((l) => l.shown === false));
    assert.equal(scene.buzzer, false);
    assert.ok(scene.status.every((r) => r.published === false && r.mark === null && r.text === '\u2014'));
    assert.equal(scene.headline, null);
  }
});

test('one object carries several entries and each is driven by its own input', function eachEntryOfAnObjectFollowsItsOwnInput() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const b = operation();
  assert.deepEqual(b.byName.get('TST-tube').map((x) => x.kind), ['internal', 'flow', 'heat']);
  assert.equal(b.all.length, 10);
  assert.equal(b.byName.size, 7);
  const scene = computeScene(b, {
    actuators: { tst_pump: true, tst_valve: true }, temperatures: { tst_block: 150 }, switches: { tst_low: false },
  });
  assert.deepEqual(scene.flows, [{ name: 'TST-tube', fluid: 'water', level: null, active: true }]);
  assert.deepEqual(scene.heats, [{ name: 'TST-tube', level: 1, drive: null, confirmed: null, mismatch: false }]);
  assert.deepEqual(scene.streams, [{ name: 'TST-jet', fluid: 'steam', level: null, active: false, warmth: null }, { name: 'TST-spout', fluid: 'coffee', level: null, active: false, warmth: null }]);
  // a jet bound to the flow meter shows only while the meter turns, whatever the pump is told
  assert.equal(computeScene(b, { actuators: { tst_pump: true } }).streams[1].active, false);
  assert.equal(computeScene(b, { flows: { tst_meter: true } }).streams[1].active, true);
  assert.deepEqual(scene.vibrates, [{ name: 'TST-pump', amplitudeM: 0.0004, active: true }]);
  assert.deepEqual(scene.levels, [{ name: 'TST-water', axis: [0, 1, 0], shown: true, scale: 1 }]);
  // the tube's heat goes while its flow stays: the two entries are independent
  const cold = computeScene(b, { actuators: { tst_pump: true, tst_valve: true } });
  assert.equal(cold.flows[0].active, true);
  assert.equal(cold.heats[0].level, null);
  // nothing published: everything rests
  const rest = computeScene(b, {});
  assert.equal(rest.flows[0].active, false);
  assert.equal(rest.streams[0].active, false);
  assert.equal(rest.vibrates[0].active, false);
  assert.equal(rest.levels[0].shown, false);
});

test('the status strip shows what was published, its mark, and a dash for what was not', function statusStripShowsMarksAndDashes() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  const rows = (frame) => Object.fromEntries(publishedStatus(frame).map((r) => [r.id, r]));
  const text = (frame) => Object.fromEntries(publishedStatus(frame).map((r) => [r.id, r.text]));
  const frame = {
    actuators: { pump_coffee: 0.7, pump_steam: 0, valve_three_way: true, valve_two_way: false, heater_coffee: 0.4, heater_steam: false },
    switches: { steam: true, hot_water: false, tank_low: false }, temperatures: { coffee: 92.6, steam: 130.2, milk: 41 },
    flows: { coffee: 2.06 }, pressures: { brew: 9.04 },
    quality: {
      'temperature.coffee': 'measured', 'temperature.steam': 'estimated', 'actuator.pump_coffee': 'commanded',
      'switch.steam': 'Measured', 'flow.coffee': 'guessed', 'switch.tank_low': true, 'pressure.brew': 'measured',
    },
  };
  assert.deepEqual(text(frame), {
    'temperature.brew_outlet': '\u2014', 'pressure.brew': '9.0 bar', 'temperature.steam_outlet': '\u2014', 'pressure.steam': '\u2014',
    'temperature.coffee': '93 \u00b0C', 'temperature.steam': '130 \u00b0C', 'temperature.milk': '41 \u00b0C',
    'flow.coffee': '2.1 ml/s', 'flow.steam': '\u2014', 'current.mains': '\u2014',
    'confirm.heater_coffee': '\u2014', 'confirm.heater_steam': '\u2014',
    'switch.steam': 'on', 'switch.hot_water': 'off', 'switch.tank_low': 'off',
    'actuator.pump_coffee': '70%', 'actuator.pump_steam': '0%', 'actuator.valve_three_way': 'on',
    'actuator.valve_two_way': 'off', 'actuator.heater_coffee': '40%', 'actuator.heater_steam': 'off',
  });
  // a sensor the machine may not have gets a row only when it is published
  assert.equal('weight.drip_tray' in text(frame), false);
  assert.equal(text({ weights: { drip_tray: 36.42 } })['weight.drip_tray'], '36.4 g');
  // mains current carries a bar as well as its number
  const amps = rows({ currents: { mains: 4.5 }, confirms: { heater_coffee: true } });
  assert.deepEqual([amps['current.mains'].text, amps['current.mains'].bar], ['4.5 A', 0.45]);
  assert.equal(amps['confirm.heater_coffee'].text, 'on');
  assert.equal(rows({ currents: { mains: 25 } })['current.mains'].bar, 1);
  assert.equal(rows({})['current.mains'].bar, null);
  assert.equal(rows(frame)['pressure.brew'].mark, 'measured');
  assert.equal(rows(frame)['flow.coffee'].on, true);
  assert.equal(rows(frame)['actuator.pump_steam'].on, false);
  // marks pass through exactly as published
  const r = rows(frame);
  assert.equal(r['temperature.coffee'].mark, 'measured');
  assert.equal(r['temperature.steam'].mark, 'estimated');
  assert.equal(r['actuator.pump_coffee'].mark, 'commanded');
  // a value with no mark, or a mark that is not one of the three, is unmarked: never measured
  for (const id of ['temperature.milk', 'switch.hot_water', 'actuator.pump_steam', 'switch.steam', 'flow.coffee', 'switch.tank_low']) {
    assert.equal(r[id].published, true, id);
    assert.equal(r[id].mark, null, id);
  }
  assert.ok(publishedStatus({ ...frame, quality: undefined }).every((x) => x.mark === null));
  assert.ok(publishedStatus({ ...frame, quality: 'measured' }).every((x) => x.mark === null));
  // a mark on a value that was not published marks nothing
  const lone = rows({ quality: { 'temperature.coffee': 'measured' } })['temperature.coffee'];
  assert.deepEqual([lone.published, lone.mark, lone.text], [false, null, '\u2014']);
  // nothing published, as in a real pane with no stream: every value is a dash
  for (const f of [{}, null, undefined, { actuators: null }]) {
    assert.deepEqual([...new Set(Object.values(text(f)))], ['\u2014']);
  }
  // a source that publishes less: only what it sent is shown
  const less = text({ actuators: { pump_coffee: false }, temperatures: { coffee: 'hot' }, levels: { tank: 0.4 } });
  assert.equal(less['actuator.pump_coffee'], 'off');
  assert.equal(text({ actuators: { pump_coffee: 0 } })['actuator.pump_coffee'], '0%');
  assert.equal(less['temperature.coffee'], '\u2014');
  assert.equal('levels.tank' in less || 'level.tank' in less, false, 'no tank level row exists');
  // the strip is part of the scene computed from the frame
  assert.deepEqual(computeScene(operation(), frame).status, publishedStatus(frame));
});

test('the scene computed from a frame is the same whatever kind of connection delivers it', function sceneIsTheSameWhateverTheConnection() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const b = operation();
  const frames = [
    {},
    { actuators: { tst_pump: true, tst_valve: true }, switches: { tst_dial: true, tst_low: true }, temperatures: { tst_block: 93 }, flows: { tst_meter: true }, quality: { 'temperature.coffee': 'measured' } },
    { actuators: { tst_pump: false }, temperatures: { tst_block: 130 } },
  ];
  const seen = {};
  for (const kind of ['simulated', 'real']) {
    const source = manualSource();
    const view = recordingView();
    const config = kind === 'simulated' ? { kind, source, panelInput: recordingPanel() } : { kind, source };
    attachView(createPaneConnection(config), b, view);
    frames.forEach((f) => source.publish(f));
    seen[kind] = view.scenes;
  }
  assert.deepEqual(seen.simulated, seen.real);
  assert.equal(seen.real.length, 3);
  assert.equal(seen.real[1].flows[0].active, true);
  assert.doesNotMatch(JSON.stringify(seen.real), /simulated|real|REAL MACHINE|SIMULATED/);
});

test('pose and slide entries are refused: the twin has no hand-moved parts', function poseAndSlideEntriesAreRefused() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  for (const entry of [
    { name: 'TST-wand', kind: 'pose', control: 'tst_wand', axis: 'y', min_deg: -40, max_deg: 60, rest_deg: 10 },
    { name: 'TST-drawer', kind: 'slide', control: 'tst_drawer', axis: 'z', travel_m: 0.12 },
  ]) {
    assert.throws(() => parseManifest([entry]), (e) => {
      assert.ok(e instanceof ManifestError);
      assert.match(e.message, new RegExp(`"${entry.name}".*unknown kind "${entry.kind}"`));
      return true;
    });
  }
  // and nothing but a key or a knob is ever an input
  const sim = createPaneConnection({ kind: 'simulated', source: manualSource(), panelInput: recordingPanel() });
  for (const part of operation().all) assert.equal(activateControl(sim, part, 1), false);
  assert.deepEqual(sim.panelInput.calls, []);
});

function mockMachine() {
  return new MockStateSource({
    gauges: ['tst_brew_pressure', 'tst_milk'], indicators: ['tst_power', 'tst_water'],
    controls: ['tst_power', 'tst_cup', 'tst_steam', 'tst_hot_water'], autoplay: false,
  });
}
function run(mock, seconds, each) {
  for (let i = 0; i < seconds * 10; i++) { mock.advance(0.1); if (each) each(mock.frame()); }
}

test('the mock heats both blocks to their targets and holds them at part drive', function standInHeatsBothBlocks() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = mockMachine();
  let f = mock.frame();
  assert.deepEqual(f.actuators, { pump_coffee: 0, pump_steam: 0, valve_three_way: false, valve_two_way: false, heater_coffee: 0, heater_steam: 0 });
  assert.deepEqual(f.pressures, { brew: 0, steam: 0 });
  assert.equal(f.flows.coffee, 0);
  assert.equal(f.temperatures.coffee, 22);
  mock.panelInput.press('tst_power');
  mock.advance(0.1);
  f = mock.frame();
  assert.equal(f.actuators.heater_coffee, 1);
  assert.equal(f.actuators.heater_steam, 1);
  run(mock, 60);
  run(mock, 120, (x) => {
    assert.ok(x.temperatures.coffee > 89 && x.temperatures.coffee < 96, `coffee ${x.temperatures.coffee}`);
    assert.ok(x.temperatures.steam > 126 && x.temperatures.steam < 134, `steam ${x.temperatures.steam}`);
    // holding temperature takes part drive, not full and not none
    assert.ok(x.actuators.heater_coffee > 0.02 && x.actuators.heater_coffee < 0.5, `duty ${x.actuators.heater_coffee}`);
  });
  mock.panelInput.press('tst_power');
  run(mock, 30);
  f = mock.frame();
  assert.equal(f.actuators.heater_coffee, 0);
  assert.ok(f.temperatures.coffee < 90);
});

test('a mock brew runs the pump and three-way valve, then releases through the two-way valve', function standInBrewRunsPumpAndValves() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = mockMachine();
  mock.panelInput.press('tst_power');
  run(mock, 60);
  mock.panelInput.press('tst_cup');
  mock.advance(0.1);
  let f = mock.frame();
  assert.ok(f.actuators.pump_coffee > 0 && f.actuators.pump_coffee < 0.5, 'pre-infusion runs the pump gently');
  assert.equal(f.actuators.valve_three_way, false, 'de-energised, the three-way valve joins the block to the group');
  assert.equal(f.actuators.valve_two_way, false);
  assert.equal(f.flows.coffee, 0, 'the flow meter starts a moment after the pump');
  run(mock, 8);
  f = mock.frame();
  assert.ok(f.gauges.tst_brew_pressure > 0.5);
  assert.ok(f.flows.coffee > 1.7 && f.flows.coffee < 2.3, `flow ${f.flows.coffee} ml/s`);
  assert.ok(f.pressures.brew > 8 && f.pressures.brew < 10, `brew pressure ${f.pressures.brew} bar`);
  assert.equal(f.quality['pressure.brew'], 'measured');
  assert.ok(f.temperatures.brew_outlet > 85 && f.temperatures.brew_outlet < f.temperatures.coffee, `brew water ${f.temperatures.brew_outlet}`);
  assert.equal(f.actuators.pump_coffee, 0.7);
  let released = 0;
  run(mock, 6, (x) => {
    if (x.actuators.valve_two_way) {
      released += 1;
      assert.equal(x.actuators.pump_coffee, 0);
      assert.equal(x.actuators.valve_three_way, false);
    }
  });
  assert.ok(released >= 8 && released <= 14, `two-way valve open for ${released} ticks`);
  f = mock.frame();
  assert.deepEqual([f.actuators.pump_coffee, f.actuators.valve_three_way, f.actuators.valve_two_way, f.flows.coffee], [0, false, false, 0]);
  assert.ok(f.pressures.brew < 0.5);
});

test('the mock steam and hot water dials set their switches and run the right pump', function standInDialsSetTheirSwitches() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = mockMachine();
  mock.panelInput.turn('tst_steam', 1);
  mock.advance(0.1);
  assert.equal(mock.frame().switches.steam, false, 'nothing runs while the machine is off');
  mock.panelInput.press('tst_power');
  run(mock, 60);
  mock.panelInput.turn('tst_steam', 1);
  mock.advance(0.1);
  let f = mock.frame();
  assert.equal(f.switches.steam, true);
  assert.ok(f.actuators.pump_steam > 0);
  assert.equal(f.actuators.pump_coffee, 0);
  const milk = f.temperatures.milk;
  run(mock, 15);
  assert.ok(mock.frame().temperatures.milk > milk + 10, 'the wand sensor warms while steaming');
  assert.ok(mock.frame().pressures.steam > 2 && mock.frame().pressures.steam < 3);
  mock.panelInput.turn('tst_steam', 0);
  mock.panelInput.turn('tst_hot_water', 1);
  mock.advance(0.1);
  f = mock.frame();
  assert.equal(f.switches.steam, false);
  assert.equal(f.actuators.pump_steam, 0);
  assert.equal(f.switches.hot_water, true);
  assert.equal(f.actuators.pump_coffee, 1);
  assert.equal(f.actuators.valve_three_way, true, 'energised, the three-way valve routes to the hot water outlet');
});

test('the mock runs out of water: tank-low goes true, the water indicator lights and no pump runs', function standInRunsOutOfWater() {

  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = mockMachine();
  mock.panelInput.press('tst_power');
  run(mock, 60);
  assert.equal(mock.frame().indicators.tst_water, false);
  assert.equal(mock.frame().switches.tank_low, false);
  mock.panelInput.turn('tst_hot_water', 1);
  run(mock, 120);
  let f = mock.frame();
  assert.equal(f.switches.tank_low, true);
  assert.equal(f.indicators.tst_water, true);
  assert.equal(f.switches.hot_water, true);
  assert.equal(f.actuators.pump_coffee, 0);
  assert.equal(f.flows.coffee, 0);
  mock.panelInput.turn('tst_hot_water', 0);
  mock.panelInput.press('tst_cup');
  run(mock, 2);
  f = mock.frame();
  assert.equal(f.actuators.pump_coffee, 0);
  assert.equal(f.gauges.tst_brew_pressure < 0.05, true);
});

test('the mock never publishes a key outside the documented frame, at any point in its cycle', function standInPublishesOnlyTheDocumentedFrame() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  const mock = new MockStateSource({
    gauges: ['tst_brew_pressure', 'tst_milk'], indicators: ['tst_power', 'tst_water'],
    controls: ['tst_power', 'tst_cup', 'tst_steam', 'tst_hot_water'], autoplay: true,
  });
  const expected = {
    actuators: ['heater_coffee', 'heater_steam', 'pump_coffee', 'pump_steam', 'valve_three_way', 'valve_two_way'],
    switches: ['hot_water', 'steam', 'tank_low'],
    temperatures: ['brew_outlet', 'coffee', 'milk', 'steam', 'steam_outlet'],
    flows: ['coffee', 'steam'],
    pressures: ['brew', 'steam'],
    confirms: ['heater_coffee', 'heater_steam'],
    currents: ['mains'],
    delivery: ['time', 'volume'],
    machine: ['state'],
    ready: ['coffee', 'steam'],
    gauges: ['tst_brew_pressure', 'tst_milk'],
    indicators: ['tst_power', 'tst_water'],
    quality: [
      'actuator.heater_coffee', 'actuator.heater_steam', 'actuator.pump_coffee', 'actuator.pump_steam',
      'actuator.valve_three_way', 'actuator.valve_two_way', 'confirm.heater_coffee', 'confirm.heater_steam',
      'current.mains', 'delivery.volume', 'flow.coffee', 'flow.steam', 'pressure.brew', 'pressure.steam',
      'switch.hot_water', 'switch.steam', 'switch.tank_low', 'temperature.brew_outlet', 'temperature.coffee',
      'temperature.milk', 'temperature.steam', 'temperature.steam_outlet',
    ],
  };
  let lowSeen = false;
  const check = (f) => {
    assert.deepEqual(Object.keys(f).sort(), FRAME_KEYS);
    for (const [part, ids] of Object.entries(expected)) assert.deepEqual(Object.keys(f[part]).sort(), ids, part);
    // the mock's private water quantity is nowhere in a frame: only the reed's on or off
    assert.equal(typeof f.switches.tank_low, 'boolean');
    assert.doesNotMatch(JSON.stringify(f), /level|water_?left|litre|tank":|controls|knob|weight|drip|gram/i);
    assert.equal('weights' in f, false, 'the default mock has no load cell');
    for (const [id, mark] of Object.entries(f.quality)) {
      assert.equal(mark, id.startsWith('actuator.') ? 'commanded' : id === 'flow.steam' ? 'estimated' : 'measured', id);
    }
    // what the mock publishes is a frame a live stream would accept, with nothing left over
    {
      const checked = checkFrame(JSON.parse(JSON.stringify(f)));
      assert.equal(checked.ok, true, checked.error);
      assert.deepEqual(checked.unknown, []);
    }
    lowSeen = lowSeen || f.switches.tank_low;
  };
  mock.subscribe(check);
  for (let i = 0; i < 3000; i++) mock.advance(0.1);
  // and with the water run out
  const dry = mockMachine();
  dry.subscribe(check);
  dry.panelInput.press('tst_power');
  dry.panelInput.turn('tst_hot_water', 1);
  for (let i = 0; i < 1500; i++) dry.advance(0.1);
  assert.equal(lowSeen, true);
});

test('a knob is drawn where its switch says: max when on, min when off, modelled rest when unpublished', function knobIsDrawnWhereItsSwitchSays() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  const [knob] = bindings().knobs;
  assert.equal(knob.input, 'switch.tst_dial');
  assert.deepEqual(knobState(knob, { switches: { tst_dial: true } }), { on: true, angleDeg: 90 });
  assert.deepEqual(knobState(knob, { switches: { tst_dial: false } }), { on: false, angleDeg: 15 });
  assert.deepEqual(knobState(knob, { switches: { tst_dial: 1 } }), { on: true, angleDeg: 90 });
  assert.deepEqual(knobState(knob, { switches: { tst_dial: 0 } }), { on: false, angleDeg: 15 });
  // the machine cannot sense a knob's position: a published position is not read, and with no
  // switch published the knob is not placed at all
  for (const frame of [{}, null, { switches: {} }, { switches: { tst_other: true } }, { switches: { tst_dial: 'on' } },
    { controls: { tst_knob: 1 } }, { controls: { tst_dial: 1 } }, { actuators: { tst_dial: true } }]) {
    assert.deepEqual(knobState(knob, frame), { on: null, angleDeg: null }, JSON.stringify(frame));
  }
  const scene = (frame) => computeScene(bindings(), frame).knobs[0];
  close(deg(scene({ switches: { tst_dial: false } }).angleRad), 15);
  assert.equal(scene({ controls: { tst_knob: 0.5 } }).angleRad, null);
});

test('turning a knob in a simulated pane moves it only through the switch the machine then publishes', function knobMovesOnlyThroughThePublishedSwitch() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C7: The viewer shows nothing for a quantity the machine does not publish and marks each value it does show
  const b = parseManifest([
    { name: 'TST-knob-s', kind: 'knob', control: 'tst_steam', input: 'switch.steam', axis: 'y', min_deg: 0, max_deg: 90 },
  ]);
  const mock = new MockStateSource({ gauges: [], indicators: ['tst_power'], controls: ['tst_power', 'tst_steam'], autoplay: false });
  const sim = createPaneConnection({ kind: 'simulated', source: mock, panelInput: mock.panelInput });
  const view = recordingView();
  attachView(sim, b, view);
  const last = () => view.scenes[view.scenes.length - 1].knobs[0];
  // machine off: the turn is delivered, the switch stays off, so the knob stays at min
  assert.equal(activateControl(sim, b.knobs[0], 1), true);
  mock.advance(0.1);
  assert.equal(last().on, false);
  close(deg(last().angleRad), 0);
  mock.panelInput.press('tst_power');
  assert.equal(activateControl(sim, b.knobs[0], 1), true);
  mock.advance(0.1);
  assert.equal(last().on, true);
  close(deg(last().angleRad), 90);
  // a real pane: nothing is delivered and the knob is wherever the stream says, here nowhere
  const real = createPaneConnection({ kind: 'real', source: new IdleStateSource() });
  assert.equal(activateControl(real, b.knobs[0], 1), false);
  assert.equal(computeScene(b, {}).knobs[0].angleRad, null);
});

// ---- emphasis: rate, pressure, readouts ----

test('a flow or stream is drawn in proportion to its published rate, full at rate_max', function flowAndStreamFollowTheirRate() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const b = parseManifest([
    { name: 'TST-pipe', kind: 'flow', when: ['actuator.tst_pump'], fluid: 'water', rate: 'flow.tst_meter', rate_max: 4,
      path: [[0, 0, 0], [0, 0.1, 0], [0.05, 0.1, 0]] },
    { name: 'TST-plain', kind: 'flow', when: ['actuator.tst_pump'], fluid: 'water' },
    { name: 'TST-plume', kind: 'stream', when: ['switch.tst_dial'], fluid: 'steam', rate: 'actuator.tst_pump', rate_max: 1 },
  ]);
  const [pipe, plain] = b.flows;
  assert.deepEqual(pipe.path, [[0, 0, 0], [0, 0.1, 0], [0.05, 0.1, 0]]);
  assert.equal(plain.path, null);
  const at = (v) => rateLevel(pipe, { flows: { tst_meter: v } });
  assert.equal(at(0), 0);
  assert.equal(at(2), 0.5);
  assert.equal(at(4), 1);
  assert.equal(at(9), 1);
  assert.equal(at(-1), 0);
  assert.equal(at(true), 1);
  assert.equal(at(false), 0);
  // rate not published: the entry may still run, with nothing said about how fast
  assert.equal(rateLevel(pipe, {}), null);
  assert.equal(rateLevel(pipe, { flows: {} }), null);
  assert.equal(at('fast'), null);
  // an entry that names no rate has none, whatever is published
  assert.equal(rateLevel(plain, { flows: { tst_meter: 4 } }), null);
  const scene = computeScene(b, { actuators: { tst_pump: 0.5 }, switches: { tst_dial: true }, flows: { tst_meter: 1 } });
  assert.deepEqual(scene.flows, [
    { name: 'TST-pipe', fluid: 'water', level: 0.25, active: true },
    { name: 'TST-plain', fluid: 'water', level: null, active: true },
  ]);
  assert.deepEqual(scene.streams, [{ name: 'TST-plume', fluid: 'steam', level: 0.5, active: true, warmth: null }]);
  // malformed rate and path are refused
  for (const [extra, pattern] of [
    [{ rate: 'flow.m' }, /rate_max/], [{ rate: 'flow.m', rate_max: 0 }, /rate_max/], [{ rate_max: 4 }, /without a "rate"/],
    [{ rate: 'meter', rate_max: 4 }, /"rate" must name a state input/], [{ path: [[0, 0, 0]] }, /"path"/],
    [{ path: [[0, 0, 0], [0, 1]] }, /"path"/], [{ path: 'along' }, /"path"/],
  ]) {
    assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'flow', when: ['actuator.p'], fluid: 'water', ...extra }]), pattern);
  }
});

test('a pressure part glows in proportion to the published pressure, and not at all when unpublished', function pressurePartGlowsWithThePublishedPressure() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [group] = operation().pressureParts;
  const at = (bar, quality) => pressureState(group, { pressures: { tst_brew: bar }, quality });
  assert.deepEqual(at(0), { level: 0, bar: 0, mark: null });
  assert.deepEqual(at(6), { level: 0.5, bar: 6, mark: null });
  assert.deepEqual(at(12), { level: 1, bar: 12, mark: null });
  assert.equal(at(30).level, 1);
  assert.equal(at(-2).level, 0);
  // the view assigns no mark of its own: a pressure is styled as an estimate only when the source says so
  assert.equal(at(9, { 'pressure.tst_brew': 'measured' }).mark, 'measured');
  assert.equal(at(9, { 'pressure.tst_brew': 'estimated' }).mark, 'estimated');
  assert.equal(at(9, { 'pressure.tst_other': 'estimated' }).mark, null);
  for (const frame of [{}, null, { pressures: {} }, { pressures: { tst_other: 9 } }, { pressures: { tst_brew: 'high' } }, { gauges: { tst_brew: 0.6 } }]) {
    assert.deepEqual(pressureState(group, frame), { level: null, bar: null, mark: null });
  }
  assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'pressure', input: 'gauge.q', max_bar: 12 }]), /"pressure\.<id>"/);
  assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'pressure', input: 'pressure.q', max_bar: 0 }]), /max_bar/);
});

test('a readout lists each published value under its own caption, marks estimates, and vanishes without its first input', function readoutListsPublishedValues() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [anchor] = operation().readouts;
  const frame = {
    temperatures: { tst_block: 92.6 }, pressures: { tst_brew: 9.04 }, flows: { tst_meter: 2.06 }, actuators: { tst_pump: 0.7 },
    quality: { 'temperature.tst_block': 'measured', 'pressure.tst_brew': 'estimated', 'actuator.tst_pump': 'commanded' },
  };
  // a measured pressure reads plainly; the same value marked an estimate gets the tilde
  assert.equal(readoutLines(anchor, { ...frame, quality: { 'pressure.tst_brew': 'measured' } })[1].text, '9.0 bar');
  assert.deepEqual(readoutLines(anchor, frame), [
    { input: 'temperature.tst_block', caption: 'tst block', text: '93 °C', mark: 'measured' },
    { input: 'pressure.tst_brew', caption: 'tst brew', text: '~9.0 bar', mark: 'estimated' },
    { input: 'flow.tst_meter', caption: 'tst meter', text: '2.1 ml/s', mark: null },
    { input: 'actuator.tst_pump', caption: 'tst pump', text: '70%', mark: 'commanded' },
  ]);
  // an unpublished later input has no line
  assert.deepEqual(readoutLines(anchor, { temperatures: { tst_block: 40 } }).map((l) => l.input), ['temperature.tst_block']);
  // the readout stands for its first input: without it there is no label, whatever else is published,
  // so a steam pressure is never shown under a label that says milk
  const milk = parseManifest([{ name: 'TST-milk', kind: 'readout', inputs: ['temperature.milk', 'pressure.steam'], label: 'Milk' }]).readouts[0];
  assert.deepEqual(readoutLines(milk, { pressures: { steam: 2.3 } }), []);
  assert.deepEqual(readoutLines(milk, { pressures: { steam: 2.3 }, temperatures: { milk: 48 } }).map((l) => `${l.caption} ${l.text}`), ['milk 48 °C', 'pressure 2.3 bar']);
  for (const f of [{}, null, { pressures: { tst_brew: 9 } }, { temperatures: { tst_other: 90 } }, { temperatures: { tst_block: 'hot' } }, { quality: { 'temperature.tst_block': 'measured' } }]) {
    assert.deepEqual(readoutLines(anchor, f), []);
  }
  // each known quantity has its own short caption
  assert.deepEqual(['temperature.brew_outlet', 'temperature.coffee', 'pressure.brew', 'flow.steam', 'delivery.volume', 'actuator.pump_coffee', 'actuator.heater_steam'].map(captionOf),
    ['brew water', 'casing', 'pressure', 'flow', 'dispensed', 'drive', 'heater']);
  assert.deepEqual(computeScene(operation(), {}).readouts, [{ name: 'TST-anchor', label: 'Test block', lines: [], owned: false }]);
  assert.equal(computeScene(operation(), frame).readouts[0].lines.length, 4);
  // a readout led by a quantity the headline carries is marked as the headline's own
  const owned = parseManifest([
    { name: 'TST-shot', kind: 'readout', inputs: ['delivery.volume', 'pressure.brew'], label: 'Shot' },
    { name: 'TST-group', kind: 'readout', inputs: ['pressure.brew', 'delivery.volume'], label: 'Group' },
    { name: 'TST-milk', kind: 'readout', inputs: ['temperature.milk'], label: 'Milk' },
    { name: 'TST-tank', kind: 'readout', inputs: ['switch.tank_low'], label: 'Tank' },
  ]);
  assert.deepEqual(computeScene(owned, {}).readouts.map((r) => r.owned), [true, false, true, true]);
  // units by kind of input
  assert.equal(formatValue('switch.x', true), 'on');
  assert.equal(formatValue('actuator.valve_three_way', 1), 'on');
  assert.equal(formatValue('actuator.heater_coffee', 0.256), '26%');
  assert.equal(formatValue('flow.coffee', 0), '0.0 ml/s');
  assert.equal(formatValue('temperature.x', undefined), null);
  // a headline number and its estimate mark are separate, so the mark can be drawn quietly
  const fig = { value: 15.96, decimals: 0, mark: 'estimated' };
  assert.deepEqual([figureNumber(fig), figureText(fig), figureNumber({ ...fig, value: null }), figureText({ ...fig, value: null })], ['16', '~16', '—', '—']);
  assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'readout', inputs: [], label: 'x' }]), /"inputs"/);
  assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'readout', inputs: ['temp'], label: 'x' }]), /state input/);
  assert.throws(() => parseManifest([{ name: 'TST-x', kind: 'readout', inputs: ['temperature.a'] }]), /label/);
});

test('the fault demonstration shows needs-you, a fault and a contradicted heater, and only when asked for', function standInFaultDemonstration() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const demo = new MockStateSource({ gauges: [], indicators: [], controls: [], demo: 'faults' });
  const seen = new Set();
  let mismatch = false;
  const heat = parseManifest([{ name: 'TST-block', kind: 'heat', input: 'temperature.coffee', min_c: 20, max_c: 110 }]);
  for (let i = 0; i < 300; i++) {
    demo.advance(0.1);
    const f = demo.frame();
    seen.add(f.machine.state);
    assert.equal(checkFrame(JSON.parse(JSON.stringify(f))).ok, true);
    assert.deepEqual(Object.keys(f).sort(), FRAME_KEYS);
    if (f.machine.state === 'needs_you') assert.equal(headline(f).notice, 'Tank low: refill the water tank');
    if (f.machine.state === 'fault') {
      assert.equal(headline(f).tone, 'fault');
      assert.equal(computeScene(heat, f).heats[0].mismatch, true);
      mismatch = true;
    }
  }
  assert.ok(seen.has('needs_you') && seen.has('fault') && mismatch, [...seen].join(','));
  // the ordinary mock never reaches a fault
  const plain = mockMachine();
  plain.panelInput.press('tst_power');
  run(plain, 60, (f) => { assert.notEqual(f.machine.state, 'fault'); assert.equal(f.confirms.heater_coffee, f.actuators.heater_coffee > 0); });
});

// ---- live state stream ----

test('a live frame is accepted when well formed, cleaned of unknown keys, and refused when malformed', function liveFrameIsCheckedAndCleaned() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
  const good = {
    gauges: { brew: 0.6 }, indicators: { power: true, heat: 0.5 }, buzzer: false,
    actuators: { pump_coffee: 0.7, valve_three_way: false }, switches: { steam: true },
    temperatures: { coffee: 93.2 }, flows: { coffee: 2 }, pressures: { brew: 9 },
    quality: { 'temperature.coffee': 'measured', 'pressure.brew': 'estimated' },
  };
  assert.deepEqual(checkFrame(good), { ok: true, frame: good, unknown: [] });
  assert.deepEqual(checkFrame({}), { ok: true, frame: {}, unknown: [] });
  // unknown keys are reported and left out: nothing outside the documented frame reaches the view
  const extra = checkFrame({ ...good, levels: { tank: 0.5 }, controls: { steam: 1 }, simulated: true });
  assert.equal(extra.ok, true);
  assert.deepEqual(extra.unknown, ['levels', 'controls', 'simulated']);
  assert.deepEqual(extra.frame, good);
  for (const bad of [null, undefined, 3, 'frame', [], [good],
    { gauges: [0.5] }, { gauges: null }, { gauges: 'x' }, { gauges: { brew: '0.6' } }, { gauges: { brew: true } },
    { temperatures: { coffee: null } }, { temperatures: { coffee: NaN } }, { pressures: { brew: true } },
    { actuators: { pump_coffee: 'on' } }, { switches: { steam: {} } }, { buzzer: 1 }, { buzzer: 'true' },
    { quality: { 'temperature.coffee': 'guess' } }, { quality: { 'temperature.coffee': true } }]) {
    const r = checkFrame(bad);
    assert.equal(r.ok, false, JSON.stringify(bad));
    assert.equal(typeof r.error, 'string');
  }
});

function fakeStream() {
  const env = { t: 0, timers: [], warnings: [], opened: [] };
  env.now = () => env.t;
  env.setInterval = (fn, ms) => { env.timers.push({ fn, ms, next: env.t + ms }); return env.timers.length; };
  env.clearInterval = (h) => { if (env.timers[h - 1]) env.timers[h - 1].dead = true; };
  env.warn = (m) => env.warnings.push(m);
  env.EventSource = class { constructor(url) { this.url = url; this.closed = false; env.opened.push(this); } close() { this.closed = true; } };
  env.advance = (ms) => {
    const end = env.t + ms;
    for (;;) {
      const due = env.timers.filter((x) => !x.dead && x.next <= end).sort((a, b) => a.next - b.next)[0];
      if (!due) break;
      env.t = due.next; due.next += due.ms; due.fn();
    }
    env.t = end;
  };
  env.send = (frame) => env.opened[env.opened.length - 1].onmessage({ data: typeof frame === 'string' ? frame : JSON.stringify(frame) });
  return env;
}

test('a live source delivers good frames, drops bad ones and warns once about an unknown key', function liveSourceDeliversGoodFramesAndDropsBadOnes() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
  const env = fakeStream();
  const source = new LiveStateSource('http://tst.invalid:9/', env);
  const frames = [];
  const statuses = [];
  source.onStatus((x) => statuses.push(x));
  assert.equal(env.opened.length, 0, 'nothing is opened until a pane subscribes');
  const stop = source.subscribe((f) => frames.push(f));
  assert.equal(env.opened[0].url, 'http://tst.invalid:9/state');
  assert.deepEqual(frames, [], 'no frame is invented before one arrives');
  assert.equal(source.isMock, undefined);
  env.send({ temperatures: { coffee: 93 }, quality: { 'temperature.coffee': 'measured' } });
  env.send({ temperatures: { coffee: 94 }, levels: { tank: 0.4 }, firmware: 'x' });
  env.send({ temperatures: { coffee: 95 }, levels: { tank: 0.3 } });
  assert.deepEqual(frames, [
    { temperatures: { coffee: 93 }, quality: { 'temperature.coffee': 'measured' } },
    { temperatures: { coffee: 94 } }, { temperatures: { coffee: 95 } },
  ]);
  assert.deepEqual(env.warnings, ['live state: unknown frame key "levels" ignored', 'live state: unknown frame key "firmware" ignored']);
  env.send('not json');
  env.send({ temperatures: { coffee: 'hot' } });
  env.send([1, 2]);
  assert.equal(frames.length, 3, 'malformed events are dropped');
  assert.equal(env.warnings.length, 5);
  assert.deepEqual(statuses, ['waiting', 'connected']);
  stop();
  assert.equal(env.opened[0].closed, true);
});

test('a live stream that stalls for two seconds clears the scene instead of leaving stale state', function liveStreamStallClearsAndRecovers() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
  const env = fakeStream();
  const source = new LiveStateSource('', env);
  const b = operation();
  const view = recordingView();
  const sim = createPaneConnection({ kind: 'simulated', source, panelInput: new LivePanelInput('', { fetch: async () => ({}) }) });
  attachView(sim, b, view);
  const statuses = [];
  source.onStatus((x) => statuses.push(x));
  const running = { machine: { state: 'brewing' }, actuators: { tst_pump: 1, tst_valve: true }, temperatures: { tst_block: 93 }, pressures: { tst_brew: 9 }, switches: { tst_low: false } };
  env.send(running);
  const last = () => view.scenes[view.scenes.length - 1];
  assert.equal(last().flows[0].active, true);
  assert.equal(last().headline.state, 'brewing');
  assert.equal(last().levels[0].shown, true);
  // frames keep arriving: nothing is cleared
  for (let i = 0; i < 20; i++) { env.advance(500); env.send(running); }
  assert.equal(view.scenes.length, 21);
  assert.equal(source.status, 'connected');
  // then they stop
  env.advance(1900);
  assert.equal(view.scenes.length, 21, 'not yet two seconds');
  env.advance(200);
  assert.equal(source.status, 'stalled');
  assert.equal(view.scenes.length, 22, 'one clearing frame, not one per tick');
  assert.deepEqual(last(), computeScene(b, {}));
  assert.equal(last().flows[0].active, false);
  assert.equal(last().heats[0].level, null);
  assert.equal(last().pressures[0].level, null);
  assert.equal(last().levels[0].shown, false);
  assert.ok(last().status.every((r) => !r.published));
  assert.equal(last().headline, null, 'no headline is left standing on a stalled stream');
  assert.equal(sim.label, 'SIMULATED', 'the pane keeps its label');
  env.advance(10000);
  assert.equal(view.scenes.length, 22);
  // the stream comes back
  env.send(running);
  assert.equal(source.status, 'connected');
  assert.equal(last().flows[0].active, true);
  assert.equal(last().headline.state, 'brewing', 'the next frame ends the condition and is drawn');
  // a dropped connection clears at once and waits
  env.opened[0].onerror();
  assert.equal(source.status, 'waiting');
  assert.deepEqual(last(), computeScene(b, {}));
  assert.deepEqual(statuses, ['waiting', 'connected', 'stalled', 'connected', 'waiting']);
});

test('a live panel input posts presses and turns, and a real pane cannot be given one', function livePanelInputPostsPressesAndTurns() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
  const posts = [];
  const panel = new LivePanelInput('http://tst.invalid:9', { fetch: async (url, init) => { posts.push([url, init.method, init.headers['Content-Type'], JSON.parse(init.body)]); return {}; } });
  const env = fakeStream();
  assert.throws(
    () => createPaneConnection({ kind: 'real', source: manualSource(), panelInput: panel }),
    /real machine pane must not be given a panelInput/,
  );
  assert.equal(posts.length, 0);
  const sim = createPaneConnection({ kind: 'simulated', source: new LiveStateSource('', env), panelInput: panel });
  const b = bindings();
  assert.equal(activateControl(sim, b.buttons[0]), true);
  assert.equal(activateControl(sim, b.knobs[0], 1), true);
  assert.deepEqual(posts, [
    ['http://tst.invalid:9/panel', 'POST', 'application/json', { control: 'tst_key', action: 'press', value: true }],
    ['http://tst.invalid:9/panel', 'POST', 'application/json', { control: 'tst_knob', action: 'turn', value: 1 }],
  ]);
  // the live source reads a simulated machine's stream: it is selected for a simulated pane and never for a real one
  assert.throws(() => createPaneConnection({ kind: 'real', source: new LiveStateSource('', env) }), /must not be fed by a simulated machine's stream/);
  // and a real pane, whatever feeds it, delivers nothing
  const real = createPaneConnection({ kind: 'real', source: manualSource() });
  assert.equal(activateControl(real, b.buttons[0]), false);
  assert.equal(posts.length, 2);
});

test('a live source and the mock drive the view identically for the same frames', function liveSourceAndStandInDriveTheViewIdentically() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const b = operation();
  const mock = mockMachine();
  const frames = [];
  mock.subscribe((f) => frames.push(JSON.parse(JSON.stringify(f))));
  mock.panelInput.press('tst_power');
  for (let i = 0; i < 50; i++) mock.advance(0.5);
  const env = fakeStream();
  const view = recordingView();
  attachView(createPaneConnection({ kind: 'simulated', source: new LiveStateSource('', env), panelInput: recordingPanel() }), b, view);
  for (const f of frames) env.send(f);
  assert.deepEqual(view.scenes, frames.map((f) => computeScene(b, f)));
  assert.doesNotMatch(JSON.stringify(view.scenes), /mock|simulat|live/i);
});

test('a heater is shown live only on its mains confirmation, and a command the mains contradicts is flagged', function heaterIsLiveOnlyOnItsMainsConfirmation() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  const [heat] = operation().heats; // reads temperature.tst_block, so actuator.heater_tst_block and confirm.heater_tst_block
  const st = (actuators, confirms) => heaterState(heat, { actuators, confirms });
  assert.deepEqual(st({ heater_tst_block: 0.6 }, { heater_tst_block: true }), { drive: 0.6, confirmed: true, mismatch: false });
  assert.deepEqual(st({ heater_tst_block: 0 }, { heater_tst_block: false }), { drive: 0, confirmed: false, mismatch: false });
  // commanded on, no mains at the element
  assert.deepEqual(st({ heater_tst_block: 1 }, { heater_tst_block: false }), { drive: 1, confirmed: false, mismatch: true });
  // mains at the element, nothing commanded
  assert.deepEqual(st({ heater_tst_block: 0 }, { heater_tst_block: true }), { drive: 0, confirmed: true, mismatch: true });
  assert.equal(st({ heater_tst_block: true }, { heater_tst_block: true }).drive, 1);
  // either side unpublished: nothing is confirmed and nothing is flagged
  assert.deepEqual(st({ heater_tst_block: 1 }, {}), { drive: 1, confirmed: null, mismatch: false });
  assert.deepEqual(st({}, { heater_tst_block: true }), { drive: null, confirmed: true, mismatch: false });
  assert.deepEqual(heaterState(heat, {}), { drive: null, confirmed: null, mismatch: false });
  // another heater's inputs do not count
  assert.deepEqual(st({ heater_other: 1 }, { heater_other: false }), { drive: null, confirmed: null, mismatch: false });
  const row = computeScene(operation(), { temperatures: { tst_block: 85 }, actuators: { heater_tst_block: 1 }, confirms: { heater_tst_block: false } }).heats[0];
  assert.deepEqual(row, { name: 'TST-tube', level: 0.5, drive: 1, confirmed: false, mismatch: true });
});

test('a jet is warmed by its in-line temperature when published, and by nothing otherwise', function jetIsWarmedByItsInLineTemperature() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C8: The viewer shows flow, streams, heat, pressure, readouts, vibration and the tank's low state from the published inputs the manifest names
  assert.equal(jetWarmth('coffee', { temperatures: { brew_outlet: 20 } }), 0);
  assert.equal(jetWarmth('coffee', { temperatures: { brew_outlet: 60 } }), 0.5);
  assert.equal(jetWarmth('coffee', { temperatures: { brew_outlet: 100 } }), 1);
  assert.equal(jetWarmth('water', { temperatures: { brew_outlet: 140 } }), 1);
  assert.equal(jetWarmth('steam', { temperatures: { steam_outlet: 125 } }), 0.5);
  // the casing temperature is not the temperature in the line
  assert.equal(jetWarmth('coffee', { temperatures: { coffee: 93, steam_outlet: 120 } }), null);
  assert.equal(jetWarmth('steam', { temperatures: { steam: 130, brew_outlet: 90 } }), null);
  assert.equal(jetWarmth('coffee', {}), null);
  const b = operation();
  const spout = (frame) => computeScene(b, frame).streams.find((x) => x.name === 'TST-spout');
  assert.equal(spout({ flows: { tst_meter: 2 }, temperatures: { brew_outlet: 92 } }).warmth, 0.9);
  assert.equal(spout({ flows: { tst_meter: 2 } }).warmth, null);
});

test('the mock publishes the in-line values, mains confirmation and current, and a weight only when asked', function standInPublishesInLineValuesAndWeightOnRequest() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C5: The renderer draws only from state frames delivered through one state-source interface
  const mock = mockMachine();
  let f = mock.frame();
  assert.equal(f.currents.mains, 0);
  assert.deepEqual(f.confirms, { heater_coffee: false, heater_steam: false });
  mock.panelInput.press('tst_power');
  mock.advance(0.1);
  f = mock.frame();
  assert.deepEqual(f.confirms, { heater_coffee: true, heater_steam: true });
  assert.ok(f.currents.mains > 8.5 && f.currents.mains < 9.2, `both heaters at full drive draw ${f.currents.mains} A`);
  run(mock, 90);
  f = mock.frame();
  assert.ok(f.currents.mains < 1.5, `holding temperature draws ${f.currents.mains} A`);
  assert.equal(f.confirms.heater_coffee, f.actuators.heater_coffee > 0);
  assert.ok(f.temperatures.steam_outlet < 40 && f.flows.steam === 0);
  mock.panelInput.turn('tst_steam', 1);
  run(mock, 12);
  f = mock.frame();
  assert.ok(f.temperatures.steam_outlet > 110, `steam in the line ${f.temperatures.steam_outlet}`);
  assert.ok(f.flows.steam > 0.5 && f.flows.steam < 0.7);
  assert.equal(f.quality['flow.steam'], 'estimated');
  assert.equal(f.quality['flow.coffee'], 'measured');
  assert.equal('weights' in f, false);
  // with the load-cell option: zero at the start of a brew, about a gram per millilitre, holding after
  const scale = new MockStateSource({ gauges: ['tst_brew_pressure'], indicators: [], controls: ['tst_power', 'tst_cup'], autoplay: false, weight: true });
  scale.panelInput.press('tst_power');
  run(scale, 60);
  assert.equal(scale.frame().weights.drip_tray, 0);
  assert.equal(scale.frame().quality['weight.drip_tray'], 'measured');
  scale.panelInput.press('tst_cup');
  let poured = 0;
  let last = 0;
  run(scale, 11, (x) => { poured += x.flows.coffee * 0.1; assert.ok(x.weights.drip_tray >= last); last = x.weights.drip_tray; });
  assert.ok(last > 12 && last < 24, `shot weight ${last} g`);
  assert.ok(Math.abs(last - poured) < 1, `weight ${last} g against ${poured} ml poured`);
  run(scale, 10);
  assert.ok(Math.abs(scale.frame().weights.drip_tray - last) < 0.3, 'the weight holds after the shot');
  assert.equal(checkFrame(JSON.parse(JSON.stringify(scale.frame()))).ok, true);
});

// ---- the operator headline ----

const SHOT = {
  machine: { state: 'brewing' }, delivery: { volume: 23.6, time: 17.4 }, pressures: { brew: 9.04 },
  temperatures: { brew_outlet: 91.6, milk: 22, steam_outlet: 24 }, flows: { coffee: 2.04 },
  quality: { 'delivery.volume': 'measured', 'pressure.brew': 'measured', 'flow.coffee': 'estimated' },
};
const texts = (h) => [h.big, h.beside, ...h.tier, ...h.small].filter(Boolean).map((x) => `${x.label} ${figureText(x)} ${x.unit}`);

test('while brewing the headline leads with the shot dispensed, then time, pressure and temperature', function brewingHeadlineLeadsWithTheShot() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const h = headline(SHOT);
  assert.equal(h.state, 'brewing');
  assert.equal(h.title, 'Brewing');
  assert.equal(h.tone, 'active');
  assert.deepEqual(texts(h), ['Shot dispensed 24 ml', 'Time 17 s', 'Pressure 9.0 bar', 'Temperature 92 \u00b0C', 'Flow ~2.0 ml/s']);
  assert.equal(h.big.input, 'delivery.volume');
  assert.equal(h.beside.input, 'delivery.time');
  // the temperature is the one in the line, not a casing temperature
  assert.equal(h.tier[1].input, 'temperature.brew_outlet');
  // an estimate keeps its mark; a measured or unmarked figure gets no tilde
  assert.equal(h.small[0].mark, 'estimated');
  assert.equal(figureText(h.tier[0]), '9.0');
  assert.equal(figureText(headline({ ...SHOT, quality: {} }).small[0]), '2.0');
  assert.equal(h.notice, null);
  // the headline is part of the scene computed from the frame
  assert.deepEqual(computeScene(operation(), SHOT).headline, h);
});

test('a headline figure the machine does not publish shows as a dash', function unpublishedHeadlineFigureIsADash() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const h = headline({ machine: { state: 'brewing' }, delivery: { volume: 12 }, temperatures: { coffee: 93 } });
  assert.deepEqual(texts(h), ['Shot dispensed 12 ml', 'Time \u2014 s', 'Pressure \u2014 bar', 'Temperature \u2014 \u00b0C', 'Flow \u2014 ml/s']);
  assert.ok([h.beside, ...h.tier, ...h.small].every((x) => x.value === null && x.mark === null));
  const bare = headline({ machine: { state: 'steaming' } });
  assert.deepEqual(texts(bare), ['Milk \u2014 \u00b0C', 'Steam pressure \u2014 bar', 'Steam \u2014 \u00b0C', 'Flow \u2014 ml/s']);
  // a mark on an unpublished value marks nothing
  assert.equal(headline({ machine: { state: 'brewing' }, quality: { 'flow.coffee': 'estimated' } }).small[0].mark, null);
});

test('with no published machine state the headline shows nothing at all', function noMachineStateMeansNoHeadline() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const { machine, ...rest } = SHOT;
  for (const frame of [{}, null, undefined, rest, { ...rest, machine: {} }, { ...rest, machine: { state: 'espresso' } },
    { ...rest, machine: { state: 3 } }, { ...rest, machine: 'brewing' }, { ...rest, indicators: { power: true }, actuators: { pump_coffee: 1 } }]) {
    assert.equal(headline(frame), null, JSON.stringify(frame));
  }
  assert.equal(computeScene(operation(), rest).headline, null);
});

test('each machine state has its own headline', function eachMachineStateHasItsOwnHeadline() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const base = {
    delivery: { volume: 180, time: 42 }, pressures: { brew: 0.2, steam: 2.4 }, flows: { coffee: 4.1, steam: 0.6 },
    temperatures: { brew_outlet: 88, milk: 58.4, steam_outlet: 124 }, ready: { coffee: 0.62, steam: 0.4 },
    quality: { 'flow.steam': 'estimated' },
  };
  const at = (state, extra = {}) => headline({ ...base, ...extra, machine: { state } });
  const steam = at('steaming');
  assert.equal(steam.title, 'Steaming');
  assert.deepEqual(texts(steam), ['Milk 58 \u00b0C', 'Steam pressure 2.4 bar', 'Steam 124 \u00b0C', 'Flow ~0.6 ml/s']);
  const water = at('hot_water');
  assert.deepEqual(texts(water), ['Dispensed 180 ml', 'Time 42 s', 'Temperature 88 \u00b0C', 'Flow 4.1 ml/s']);
  const heating = at('heating');
  assert.equal(heating.title, 'Heating');
  assert.equal(heating.big, null);
  assert.deepEqual(heating.progress, [{ input: 'ready.coffee', label: 'Coffee', value: 0.62 }, { input: 'ready.steam', label: 'Steam', value: 0.4 }]);
  assert.deepEqual(at('heating', { ready: { coffee: 1.4 } }).progress.map((p) => p.value), [1, null]);
  assert.deepEqual([at('off').title, at('off').tone, at('off').big], ['Off', 'quiet', null]);
  assert.deepEqual([at('needs_you').title, at('needs_you').tone], ['Needs you', 'alert']);
  assert.deepEqual([at('fault').title, at('fault').tone], ['Fault', 'fault']);
  assert.equal(at('fault').big, null);
  // tank low is a notice in any state, and absent or off it is not there
  assert.equal(at('ready', { switches: { tank_low: true } }).notice, 'Tank low: refill the water tank');
  assert.equal(at('needs_you', { switches: { tank_low: true } }).notice, 'Tank low: refill the water tank');
  assert.equal(at('ready', { switches: { tank_low: false } }).notice, null);
  assert.equal(at('ready').notice, null);
});

test('after a shot the headline holds its figures for as long as the machine publishes them', function headlineHoldsTheFinishedShot() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const done = headline({ machine: { state: 'ready' }, delivery: { volume: 36.2, time: 27.8 }, pressures: { brew: 0 } });
  assert.equal(done.title, 'Ready');
  assert.equal(done.tone, 'calm');
  assert.deepEqual(texts(done), ['Last shot 36 ml', 'Time 28 s']);
  // ready with no shot yet, or with no delivery published: a calm ready and no figures
  for (const frame of [{ machine: { state: 'ready' } }, { machine: { state: 'ready' }, delivery: { volume: 0, time: 0 } }]) {
    const h = headline(frame);
    assert.deepEqual([h.title, h.big, h.beside, h.tier.length], ['Ready', null, null, 0]);
  }
  // the mock: figures count up through the shot, then hold through ready
  const mock = mockMachine();
  mock.panelInput.press('tst_power');
  assert.equal(headline(mock.frame()).state, 'heating');
  let lastReady = 0;
  run(mock, 20, (f) => { assert.ok(f.ready.coffee >= lastReady - 1e-9); lastReady = f.ready.coffee; });
  run(mock, 40);
  assert.equal(headline(mock.frame()).state, 'ready');
  assert.equal(mock.frame().ready.coffee, 1);
  assert.equal(headline(mock.frame()).big, null);
  mock.panelInput.press('tst_cup');
  let volume = 0;
  let poured = 0;
  run(mock, 10.5, (f) => {
    assert.equal(f.machine.state, 'brewing');
    assert.ok(f.delivery.volume >= volume);
    volume = f.delivery.volume;
    poured += f.flows.coffee * 0.1;
  });
  assert.ok(Math.abs(volume - poured) < 0.6, `volume ${volume} ml against ${poured} ml of flow`);
  assert.ok(Math.abs(mock.frame().delivery.time - 10.5) < 0.2);
  run(mock, 8);
  const held = headline(mock.frame());
  assert.equal(held.state, 'ready');
  assert.equal(held.big.label, 'Last shot');
  assert.ok(held.big.value >= volume && held.big.value < volume + 2, `held ${held.big.value} after ${volume}`);
  assert.ok(Math.abs(held.beside.value - 11) < 0.3);
  // the next delivery starts from zero
  mock.panelInput.turn('tst_hot_water', 1);
  mock.advance(0.1);
  assert.equal(mock.frame().machine.state, 'hot_water');
  assert.ok(mock.frame().delivery.volume < 1 && mock.frame().delivery.time < 0.3);
  mock.panelInput.turn('tst_hot_water', 0);
  mock.panelInput.turn('tst_steam', 1);
  mock.advance(0.1);
  assert.equal(mock.frame().machine.state, 'steaming');
  // out of water: needs you, with the tank notice
  const dry = mockMachine();
  dry.panelInput.press('tst_power');
  dry.panelInput.turn('tst_hot_water', 1);
  run(dry, 150);
  const h = headline(dry.frame());
  assert.deepEqual([h.state, h.tone, h.notice], ['needs_you', 'alert', 'Tank low: refill the water tank']);
});

test('a live frame may carry delivery, readiness and the machine state, and a state that is not one is refused', function liveFrameMayCarryDeliveryAndState() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
  const good = { machine: { state: 'brewing' }, delivery: { volume: 12.5, time: 6 }, ready: { coffee: 1, steam: 0.8 }, weights: { drip_tray: 11 }, currents: { mains: 4.4 }, confirms: { heater_coffee: true } };
  assert.deepEqual(checkFrame(good), { ok: true, frame: good, unknown: [] });
  for (const bad of [{ machine: { state: 'espresso' } }, { machine: { state: true } }, { machine: { mode: 'ready' } }, { machine: 'ready' },
    { delivery: { volume: '12' } }, { ready: { coffee: true } }, { weights: { drip_tray: null } }, { confirms: { heater_coffee: 'yes' } }]) {
    assert.equal(checkFrame(bad).ok, false, JSON.stringify(bad));
  }
});

// ---- the manifest contract, written once in the model's conventions ----

// common.CONTRACT as the model's own file holds it, read without Blender
function modelContract() {
  const common = fileURLToPath(new URL('../../model/common.py', import.meta.url));
  const read = 'import ast, json, sys\n'
    + 'tree = ast.parse(open(sys.argv[1], encoding="utf-8").read())\n'
    + 'found = [n.value for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "CONTRACT" for t in n.targets)]\n'
    + 'print(json.dumps(ast.literal_eval(found[0])))\n';
  return JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-c', read, common], { encoding: 'utf8' }));
}
const inputsOf = (frame) => {
  const groupOf = Object.fromEntries(Object.entries(INPUT_GROUPS).map(([ns, group]) => [group, ns]));
  const names = [];
  for (const [group, part] of Object.entries(frame)) {
    if (group === 'quality' || group === 'buzzer') continue;
    for (const id of Object.keys(part)) names.push(`${groupOf[group]}.${id}`);
  }
  return names;
};

test("the viewer's kinds and input names are the model contract's", function viewerHoldsToTheManifestContract() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C4: The manifest names every part the viewer moves or lights, with the input that drives it
  const contract = modelContract();
  assert.deepEqual([...KINDS].sort(), [...contract.kinds].sort());
  const inputs = Object.keys(contract.inputs);
  assert.deepEqual(Object.keys(INPUT_GROUPS).sort(), [...new Set(inputs.map((x) => x.split('.')[0]))].sort());
  // every input the viewer names is one the contract lists
  const full = {
    delivery: { volume: 1, time: 1 }, ready: { coffee: 0.5, steam: 0.5 }, pressures: { brew: 1, steam: 1 },
    temperatures: { brew_outlet: 1, steam_outlet: 1, milk: 1 }, flows: { coffee: 1, steam: 1 }, switches: { tank_low: true },
  };
  const named = new Set([...STATUS_ROWS.map(([id]) => id), ...HEADLINE_OWNS]);
  for (const state of ['off', 'heating', 'ready', 'brewing', 'steaming', 'hot_water', 'needs_you', 'fault']) {
    const h = headline({ ...full, machine: { state } });
    for (const fig of [h.big, h.beside, ...h.tier, ...h.small, ...h.progress].filter(Boolean)) named.add(fig.input);
  }
  for (const name of named) assert.ok(name in contract.inputs, `the viewer names ${name}, which the contract does not list`);
  // and every published quantity the contract lists, other than the panel's own outputs, has a place in the viewer
  for (const name of inputs.filter((x) => !/^(gauge|indicator|machine)\./.test(x))) {
    assert.ok(named.has(name), `the contract lists ${name}, which the viewer shows nowhere`);
  }
  // the scripted stand-in publishes only inputs the contract lists, with every option it has on
  const ids = (ns) => inputs.filter((x) => x.startsWith(`${ns}.`)).map((x) => x.slice(ns.length + 1));
  for (const demo of [null, 'faults']) {
    const mock = new MockStateSource({ gauges: ids('gauge'), indicators: ids('indicator'), controls: contract.controls, autoplay: !demo, weight: true, demo });
    mock.panelInput.press('power');
    for (let i = 0; i < 3000; i++) {
      if (i === 900) mock.panelInput.press('one_cup');
      if (i === 1300) mock.panelInput.turn('steam', 1);
      if (i === 1500) mock.panelInput.turn('steam', 0);
      mock.advance(0.1);
      for (const name of inputsOf(mock.frame())) assert.ok(name in contract.inputs, `the stand-in publishes ${name}`);
    }
  }
});

test('the headline leaves the workings to the list, and the buzzer and the drip tray to the pane', function headlineLeavesTheWorkingsToTheList() {
  // SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C12: Each pane's headline shows what an operator watches, from the published state alone
  const busy = {
    delivery: { volume: 20, time: 12 }, pressures: { brew: 9, steam: 2 }, flows: { coffee: 2, steam: 0.5 }, ready: { coffee: 0.5, steam: 0.5 },
    temperatures: { brew_outlet: 92, steam_outlet: 120, coffee: 95, steam: 140, milk: 50 }, currents: { mains: 8 },
    actuators: { pump_coffee: 0.8, pump_steam: 1, heater_coffee: 0.6, heater_steam: 1, valve_three_way: true, valve_two_way: true },
    weights: { drip_tray: 18 }, buzzer: true,
  };
  const workings = /^(actuator\.|current\.|weight\.)|^temperature\.(coffee|steam)$/;
  for (const state of ['off', 'heating', 'ready', 'brewing', 'steaming', 'hot_water', 'needs_you', 'fault']) {
    const h = headline({ ...busy, machine: { state } });
    for (const fig of [h.big, h.beside, ...h.tier, ...h.small, ...h.progress].filter(Boolean)) {
      assert.ok(!workings.test(fig.input), `${state}: ${fig.input} is in the headline`);
    }
  }
  // they are in the list of published values instead, and the drip tray only once it is published
  const rows = publishedStatus(busy).map((r) => r.id);
  for (const id of ['actuator.pump_coffee', 'actuator.valve_two_way', 'actuator.heater_steam', 'temperature.coffee', 'current.mains', 'weight.drip_tray']) {
    assert.ok(rows.includes(id), id);
  }
  assert.ok(!publishedStatus({ ...busy, weights: {} }).map((r) => r.id).includes('weight.drip_tray'));
  // the buzzer marker is lit exactly while the machine publishes the buzzer sounding
  assert.equal(computeScene(operation(), { ...busy, machine: { state: 'brewing' } }).buzzer, true);
  assert.equal(computeScene(operation(), { ...busy, buzzer: false }).buzzer, false);
  const { buzzer, ...quiet } = busy;
  assert.equal(computeScene(operation(), quiet).buzzer, false);
});

