// One pane: a machine view, its always-visible SIMULATED / REAL MACHINE label,
// its look-inside controls and its buzzer marker.
//
// The label and whether panel controls act come from the pane's connection
// (twin-core.js createPaneConnection). The view below it is fed scenes computed
// from state frames and nothing else.

import { MachineView, loadModel } from './view.js';
import { activateControl, attachView, computeScene, figureNumber, nextShellMode } from './twin-core.js';

// ---- buzzer sound, shared by the panes; muted until the operator unmutes ----

const audio = { ctx: null, muted: true };

export function setMuted(muted) {
  audio.muted = muted;
  if (!muted && !audio.ctx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx) audio.ctx = new Ctx();
  }
  if (audio.ctx && !muted && audio.ctx.state === 'suspended') audio.ctx.resume();
}

function startBeep() {
  if (audio.muted || !audio.ctx) return null;
  const osc = audio.ctx.createOscillator();
  const gain = audio.ctx.createGain();
  osc.type = 'square';
  osc.frequency.value = 2400;
  gain.gain.value = 0.04;
  osc.connect(gain).connect(audio.ctx.destination);
  osc.start();
  return osc;
}

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

const PRESETS = [['front', 'Front'], ['panel', 'Panel'], ['inside', 'Inside'], ['operation', 'Operation'], ['boards', 'Boards']];

/**
 * Build a pane in `host`.
 * @param {HTMLElement} host
 * @param {object} connection  createPaneConnection() result
 * @param {object} bindings    parseManifest() result
 * @param {string} modelUrl
 */
export async function createPane(host, connection, bindings, modelUrl) {
  const root = el('section', `pane pane-${connection.kind}`);
  host.appendChild(root);

  // the label is created first and never removed, so it shows while loading and on failure too
  const badge = el('div', 'pane-badge');
  badge.append(el('span', 'pane-label', connection.label));
  const noteEl = el('span', 'pane-note', connection.note);
  if (connection.note) badge.append(noteEl);
  // a live source says whether its stream is connected, waiting or stalled
  if (typeof connection.source.onStatus === 'function') {
    if (!connection.note) badge.append(noteEl);
    connection.source.onStatus((status) => {
      noteEl.textContent = `${connection.note}${connection.note ? ' \u00b7 ' : ''}live: ${status}`;
      noteEl.dataset.live = status;
    });
  }
  const stage = el('div', 'pane-stage');
  const status = el('div', 'pane-status', 'Loading model…');
  const buzzer = el('div', 'buzzer', 'BUZZER');
  buzzer.title = 'Lit while the machine sounds its buzzer';
  const tip = el('div', 'tip');
  tip.hidden = true;
  const bar = el('div', 'pane-bar');
  root.append(stage, badge, buzzer, bar, status, tip);

  let model;
  try {
    model = await loadModel(modelUrl);
  } catch (e) {
    status.textContent = `Could not load ${modelUrl}. Build the model first (see twin/README.md).`;
    status.classList.add('error');
    return { root, view: null };
  }

  const showTip = (text, at, inactive) => {
    if (!text) { tip.hidden = true; return; }
    tip.textContent = text;
    tip.classList.toggle('inactive', !!inactive);
    const r = root.getBoundingClientRect();
    tip.style.left = `${Math.min(r.width - 240, Math.max(8, at[0] - r.left + 14))}px`;
    tip.style.top = `${at[1] - r.top + 16}px`;
    tip.hidden = false;
  };

  const knobOn = new Map(); // knob name -> its switch as last published
  const isControl = (b) => b && (b.kind === 'button' || b.kind === 'knob');

  const view = new MachineView(stage, model, bindings, {
    onHover(binding, at) {
      const canvas = view.renderer.domElement;
      if (isControl(binding)) {
        canvas.style.cursor = connection.controlsActive ? 'pointer' : 'not-allowed';
        showTip(
          connection.controlsActive
            ? `${binding.control}: click to ${binding.kind === 'knob' ? 'turn' : 'press'}`
            : `${binding.control}: inactive. This pane shows the real machine; its panel controls act on nothing.`,
          at, !connection.controlsActive,
        );
      } else if (binding && binding.label) {
        canvas.style.cursor = 'help';
        showTip(binding.label, at);
      } else {
        canvas.style.cursor = '';
        showTip(null);
      }
    },
    onPick(binding, at) {
      if (isControl(binding)) {
        // a knob is asked to go to the other position from the one its switch was last published in;
        // it then moves only if the state stream says the switch changed
        const value = binding.kind === 'knob' ? (knobOn.get(binding.name) ? 0 : 1) : undefined;
        // the press animation plays only when the input reached the pane's simulator
        if (activateControl(connection, binding, value)) view.animateControl(binding);
        else showTip(`${binding.control}: inactive. Panel controls act on nothing here.`, at, true);
      } else if (binding && binding.label) {
        showTip(binding.label, at);
      }
    },
  });

  // look-inside controls
  const shellBtn = el('button', 'btn', 'Casing: solid');
  shellBtn.title = 'Cycle the casing: solid, ghosted, hidden';
  const setShell = (mode) => {
    view.setShellMode(mode);
    shellBtn.textContent = `Casing: ${view.shellMode}`;
  };
  shellBtn.addEventListener('click', () => {
    if (view.isolated) { view.isolate(null); note.textContent = ''; }
    setShell(nextShellMode(view.shellMode));
  });
  bar.append(shellBtn);
  const explodeBtn = el('button', 'btn', 'Explode');
  explodeBtn.title = 'Slide the casing pieces apart';
  const setExploded = (on) => {
    note.textContent = '';
    view.setExploded(on);
    explodeBtn.textContent = view.exploded ? 'Assemble' : 'Explode';
    if (view.exploded && view.shellMode === 'hidden') setShell('solid');
    view.flyTo(view.exploded ? 'exploded' : 'front');
  };
  explodeBtn.addEventListener('click', () => setExploded(!view.exploded));
  bar.append(explodeBtn);
  // Boards: casing and lids hidden, then square on to each board in turn
  const show = (id, seconds) => {
    if (id === 'boards') {
      const board = view.nextBoard();
      if (!board) return;
      if (view.isolated) view.isolate(null);
      setShell('hidden');
      view.flyToBoard(board, seconds);
      note.textContent = board.binding.label;
      return;
    }
    note.textContent = '';
    if ((id === 'inside' || id === 'operation') && view.shellMode === 'solid') setShell('ghosted');
    setReadouts(id === 'inside' || id === 'operation');
    if ((id === 'front' || id === 'panel') && view.shellMode !== 'solid' && !view.exploded) setShell('solid');
    view.flyTo(id, seconds);
  };
  for (const [id, text] of PRESETS) {
    const b = el('button', 'btn', text);
    if (id === 'boards') b.title = 'Each click shows the next board';
    b.addEventListener('click', () => show(id));
    bar.append(b);
  }
  // Readouts: the published values beside the parts they belong to
  const readBtn = el('button', 'btn', 'Readouts: off');
  readBtn.title = 'Show the published values beside the parts';
  const layer = el('div', 'readouts');
  root.append(layer);
  let readoutsOn = false;
  const setReadouts = (on) => {
    readoutsOn = !!on;
    readBtn.textContent = `Readouts: ${readoutsOn ? 'on' : 'off'}`;
    layer.hidden = !readoutsOn;
  };
  readBtn.addEventListener('click', () => setReadouts(!readoutsOn));
  if (bindings.readouts.length > 0) bar.append(readBtn);
  setReadouts(false);
  const labels = new Map(); // readout name -> { box, body, key, shown }
  const leaders = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  leaders.setAttribute('class', 'leaders');
  layer.append(leaders);
  let headlineShowing = false;
  const showReadouts = (rows) => {
    for (const row of rows) {
      let lab = labels.get(row.name);
      if (!lab) {
        const box = el('div', 'readout');
        box.append(el('div', 'readout-title', row.label));
        const body = el('div', 'readout-body');
        box.append(body);
        layer.append(box);
        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        dot.setAttribute('r', '2.5');
        leaders.append(line, dot);
        lab = { box, body, line, dot, key: null, shown: false };
        labels.set(row.name, lab);
      }
      // Nothing published for this part: no label. A quantity the headline carries as its
      // own is not repeated in the scene while the headline is up.
      lab.shown = row.lines.length > 0 && !(row.owned && headlineShowing);
      const key = row.lines.map((l) => `${l.mark}|${l.caption}|${l.text}`).join('\n');
      if (key === lab.key) continue;
      lab.key = key;
      lab.body.replaceChildren(...row.lines.map((l) => {
        const line = el('div', `readout-line${l.mark ? ` is-${l.mark}` : ''}`);
        line.append(el('span', 'readout-value', l.text), el('span', 'readout-caption', l.caption));
        return line;
      }));
    }
  };
  // Each label stands off from its part, on the outer side, joined to it by a thin leader.
  const placeReadouts = () => {
    if (!readoutsOn || !view) return;
    const stripBox = strip.getBoundingClientRect();
    const rootBox = root.getBoundingClientRect();
    const headTop = head.hidden ? rootBox.height - 50 : head.offsetTop - 6;
    const mid = view.screenOfPoint(view.centre) || [rootBox.width / 2, rootBox.height / 2];
    const narrow = rootBox.width < 520;
    const off = narrow ? 26 : 64;
    const placed = [];
    for (const [name, lab] of labels) {
      const at = lab.shown && !view.isolated ? view.screenOf(name) : null;
      const hide = !at;
      lab.box.hidden = hide;
      lab.line.style.display = lab.dot.style.display = hide ? 'none' : '';
      if (hide) continue;
      const w = lab.box.offsetWidth;
      const h = lab.box.offsetHeight;
      const left = at[0] < mid[0];
      placed.push({ lab, at, w, h, left, x: left ? at[0] - off - w : at[0] + off, y: at[1] - h / 2 + (at[1] < mid[1] ? -14 : 14) });
    }
    // within each side, top to bottom, no label on another, none under the strip or the headline
    for (const side of [true, false]) {
      const col = placed.filter((p) => p.left === side).sort((a, b) => a.y - b.y);
      let floor = 56;
      for (const p of col) {
        p.x = Math.min(rootBox.width - p.w - 6, Math.max(6, p.x));
        if (p.x + p.w > stripBox.left - rootBox.left - 6) floor = Math.max(floor, stripBox.bottom - rootBox.top + 6);
        p.y = Math.max(floor, p.y);
        floor = p.y + p.h + 5;
      }
      // if the column ran into the headline, slide it back up
      const over = col.length ? col[col.length - 1].y + col[col.length - 1].h - headTop : 0;
      if (over > 0) {
        let ceil = headTop;
        for (let i = col.length - 1; i >= 0; i--) {
          col[i].y = Math.min(col[i].y, ceil - col[i].h);
          ceil = col[i].y - 5;
        }
      }
    }
    for (const p of placed) {
      p.lab.box.style.transform = `translate(${Math.round(p.x)}px, ${Math.round(p.y)}px)`;
      const ex = p.left ? p.x + p.w : p.x;
      const ey = Math.min(p.y + p.h - 6, Math.max(p.y + 6, p.at[1]));
      p.lab.line.setAttribute('x1', p.at[0]); p.lab.line.setAttribute('y1', p.at[1]);
      p.lab.line.setAttribute('x2', ex); p.lab.line.setAttribute('y2', ey);
      p.lab.dot.setAttribute('cx', p.at[0]); p.lab.dot.setAttribute('cy', p.at[1]);
    }
  };
  const note = el('span', 'bar-note');
  bar.append(note);

  // Status strip: the values the state source publishes, each under the mark the source
  // gave it. A value with no mark is listed as unmarked, never as measured.
  const strip = el('details', 'status-strip');
  strip.open = false; // engineering detail: out of the way until asked for
  strip.append(el('summary', '', 'Published state'));
  const GROUPS = [['measured', 'Measured'], ['estimated', 'Estimated'], ['commanded', 'Commanded'], ['none', 'Unmarked']];
  const groups = new Map();
  for (const [id, title] of GROUPS) {
    const box = el('div', `status-group status-${id}`);
    const empty = el('div', 'status-empty', 'none published');
    const grid = el('div', 'status-grid');
    box.append(el('div', 'status-title', title), empty, grid);
    strip.append(box);
    groups.set(id, { box, grid, empty });
  }
  root.append(strip);
  const cells = new Map();
  const showStatus = (rows) => {
    for (const row of rows) {
      let cell = cells.get(row.id);
      if (!cell) {
        cell = { k: el('span', 'status-key', row.label), v: el('span', 'status-value'), group: null, text: null, on: null, bar: null };
        cells.set(row.id, cell);
      }
      const group = row.mark || 'none';
      if (cell.group !== group) { cell.group = group; groups.get(group).grid.append(cell.k, cell.v); }
      const text = row.mark === 'estimated' ? `~${row.text} est.` : row.text;
      if (cell.text !== text) { cell.text = text; cell.v.textContent = text; }
      if (cell.on !== row.on) { cell.on = row.on; cell.v.classList.toggle('on', row.on); }
      if (cell.bar !== row.bar) {
        cell.bar = row.bar;
        cell.v.classList.toggle('has-bar', row.bar !== null);
        cell.v.style.setProperty('--bar', row.bar === null ? '0' : String(Math.round(row.bar * 100) / 100));
      }
    }
    const present = new Set(rows.map((r) => r.id));
    for (const [id, cell] of cells) {
      if (present.has(id)) continue;
      cell.k.remove();
      cell.v.remove();
      cells.delete(id);
    }
    for (const [id, g] of groups) {
      const n = g.grid.childElementCount;
      g.empty.hidden = n > 0;
      g.box.hidden = id === 'none' && n === 0;
    }
  };

  status.textContent = view.missing.length
    ? `Manifest names not found in the model: ${view.missing.join(', ')}`
    : '';
  status.classList.toggle('error', view.missing.length > 0);

  // the machine at rest until the first frame arrives
  // The operator headline: the machine's own display, built only from the frame.
  const head = el('div', 'headline');
  head.hidden = true;
  root.append(head);
  const hd = { key: null, figs: [], bars: [] };
  const figureEl = (fig, cls) => {
    const box = el('div', `hl-fig ${cls}`);
    const num = el('span', 'hl-num', figureNumber(fig));
    const val = el('div', 'hl-val');
    // an estimate is marked by a small tilde before the number, in the same colour family
    if (fig.mark === 'estimated') { box.classList.add('is-estimated'); val.append(el('span', 'hl-tilde', '~')); }
    val.append(num, el('span', 'hl-unit', fig.unit));
    box.append(val, el('div', 'hl-label', fig.label));
    hd.figs.push({ fig, num, shown: fig.value });
    return box;
  };
  const showHeadline = (h) => {
    // no published machine state: no headline at all
    headlineShowing = !!h;
    if (!h) { head.hidden = true; hd.key = null; if (view) view.setInset(0); return; }
    head.hidden = false;
    const figs = [h.big, h.beside, ...h.tier, ...h.small].filter(Boolean);
    const key = [h.state, h.notice, ...figs.map((x) => `${x.input}:${x.mark}:${x.value === null}`), h.progress.length].join('|');
    if (key !== hd.key) {
      // the layout changes only with the state or with what is published; numbers then update in place
      hd.key = key;
      hd.figs = [];
      hd.bars = [];
      head.className = `headline tone-${h.tone} state-${h.state}`;
      const top = el('div', 'hl-top');
      top.append(el('span', 'hl-dot'), el('span', 'hl-state', h.title));
      const body = el('div', 'hl-body');
      if (h.big) {
        const main = el('div', 'hl-main');
        main.append(figureEl(h.big, 'hl-big'));
        if (h.beside) main.append(figureEl(h.beside, 'hl-beside'));
        body.append(main);
      }
      if (h.tier.length || h.small.length) {
        const tier = el('div', 'hl-tier');
        for (const f of h.tier) tier.append(figureEl(f, 'hl-mid'));
        for (const f of h.small) tier.append(figureEl(f, 'hl-small'));
        body.append(tier);
      }
      if (h.progress.length) {
        const pr = el('div', 'hl-progress');
        for (const p of h.progress) {
          const row = el('div', 'hl-bar');
          const fill = el('div', 'hl-bar-fill');
          const track = el('div', 'hl-bar-track');
          track.append(fill);
          track.append(el('div', 'hl-bar-mark'));
          const pct = el('span', 'hl-bar-pct');
          row.append(el('span', 'hl-bar-label', p.label), track, pct);
          pr.append(row);
          hd.bars.push({ fill, pct, row });
        }
        body.append(pr);
      }
      head.replaceChildren(top, body);
      if (h.notice) head.append(el('div', 'hl-notice', h.notice));
      // the machine is framed above its display
      view.setInset(head.offsetHeight + (root.clientHeight - head.offsetTop - head.offsetHeight) - 30);
    } else {
      figs.forEach((fig, i) => { hd.figs[i].fig = fig; });
    }
    h.progress.forEach((p, i) => {
      // the fill shows from the first percent; at 100% the bar turns to its ready colour
      const bar = hd.bars[i];
      bar.fill.style.width = p.value === null ? '0' : `calc(10px + (100% - 10px) * ${p.value.toFixed(3)})`;
      bar.row.classList.toggle('is-ready', p.value !== null && p.value >= 1);
      bar.pct.textContent = p.value === null ? '\u2014' : p.value >= 1 ? 'Ready' : `${Math.round(p.value * 100)}%`;
    });
  };
  // numbers glide to each new value rather than jumping
  let lastTick = performance.now();
  const tickHeadline = () => {
    const now = performance.now();
    const k = Math.min(1, (now - lastTick) / 1000 * 7);
    lastTick = now;
    for (const x of hd.figs) {
      const target = x.fig.value;
      if (target === null) { x.shown = null; }
      else if (x.shown === null || x.shown === undefined || Math.abs(target - x.shown) < 0.5 * 10 ** -x.fig.decimals) x.shown = target;
      else x.shown += (target - x.shown) * k;
      const text = figureNumber(x.fig, x.shown);
      if (x.num.textContent !== text) x.num.textContent = text;
    }
  };

  const rest = computeScene(bindings, {});
  view.setScene(rest);
  showStatus(rest.status);
  showHeadline(rest.headline);
  showReadouts(rest.readouts);
  view.handlers.onFrame = () => { placeReadouts(); tickHeadline(); };

  // gauges, indicators and the buzzer follow the published state
  let beep = null;
  const stop = attachView(connection, bindings, {
    setScene(scene) {
      view.setScene(scene);
      for (const k of scene.knobs) knobOn.set(k.name, k.on === true);
      showStatus(scene.status);
      showHeadline(scene.headline);
      showReadouts(scene.readouts);
      buzzer.classList.toggle('on', scene.buzzer);
      if (scene.buzzer && !beep) beep = startBeep();
      else if (!scene.buzzer && beep) { beep.stop(); beep = null; }
    },
  });

  return { root, view, stop, setShell, setExploded, setReadouts, show };
}
