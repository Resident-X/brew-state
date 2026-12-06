// Page wiring: read the manifest, build the pane connections, create the panes.
//
// URL parameters:
//   ?pane=simulated | real   one pane instead of the two side by side
//   ?panes=simulated,simulated   the panes to show, in order; each simulated pane has its
//                            own mock machine (two simulated panes show the layout moving)
//   ?assets=<dir>            where machine.glb and manifest.json are (default "assets")
//   ?casing=solid | ghosted | hidden   starting casing mode
//   ?view=front | panel | inside | operation | boards   starting camera view
//   ?explode=1               start with the casing exploded
//   ?source=live             the simulated pane shows a running simulated machine instead of the
//                            mock: state from GET <base>/state (Server-Sent Events), panel inputs
//                            to POST <base>/panel; <base> is this page's origin, or &live=<base-url>
//   ?readouts=1 | 0          start with the value readouts on or off
//   ?weight=1                the mock also publishes a drip-tray weight (a load cell the machine may get later)
//   ?script=faults           the mock cycles through out-of-water, fault and a heater whose mains
//                            confirmation contradicts its command, so those displays can be looked at
//   ?script=off              the mock machine waits for panel input instead of cycling by itself

import { createPaneConnection, paneKinds, parseManifest } from './twin-core.js';
import { IdleStateSource, LivePanelInput, LiveStateSource, MockStateSource } from './state-source.js';
import { createPane, setMuted } from './pane.js';

const params = new URLSearchParams(location.search);
const assets = (params.get('assets') || 'assets').replace(/\/+$/, '');
const host = document.getElementById('panes');
const banner = document.getElementById('banner');

function fail(message) {
  banner.textContent = message;
  banner.hidden = false;
}

function mockFor(bindings, autoplay) {
  const uniq = (xs) => [...new Set(xs)];
  return new MockStateSource({
    gauges: uniq(bindings.needles.map((b) => b.input)),
    indicators: uniq(bindings.indicators.map((b) => b.input)),
    controls: uniq([...bindings.buttons, ...bindings.knobs].map((b) => b.control)),
    autoplay,
    weight: params.get('weight') === '1',
    demo: params.get('script') === 'faults' ? 'faults' : null,
  }).start();
}

function connections(bindings) {
  const made = {
    simulated() {
      // ?source=live: the machine's software, running elsewhere, publishes the state and takes
      // the panel inputs. Only this pane: nothing reachable here is a real machine.
      if (params.get('source') === 'live') {
        const base = (params.get('live') || '').replace(/\/+$/, '');
        return createPaneConnection({
          kind: 'simulated',
          source: new LiveStateSource(base),
          panelInput: new LivePanelInput(base),
          note: 'live from the simulated machine',
        });
      }
      const mock = mockFor(bindings, params.get('script') !== 'off');
      return createPaneConnection({
        kind: 'simulated',
        source: mock,
        panelInput: mock.panelInput,
        note: 'scripted stand-in, not the firmware',
      });
    },
    real() {
      // No panelInput is passed, and createPaneConnection would refuse one, as it
      // would refuse a mock source. Until a real state stream exists nothing is connected.
      return createPaneConnection({
        kind: 'real',
        source: new IdleStateSource(),
        note: 'no state stream connected',
      });
    },
  };
  return paneKinds(params).map((k) => made[k]());
}

async function main() {
  let bindings;
  try {
    const res = await fetch(`${assets}/manifest.json`, { cache: 'no-cache' });
    if (!res.ok) throw new Error(`${assets}/manifest.json: HTTP ${res.status}. Build the model first (see twin/README.md).`);
    bindings = parseManifest(await res.json());
  } catch (e) {
    fail(e.message);
    bindings = parseManifest({ nodes: [] });
  }
  let conns;
  try {
    conns = connections(bindings);
  } catch (e) {
    fail(e.message);
    return;
  }
  host.classList.toggle('single', conns.length === 1);
  const panes = await Promise.all(conns.map((c) => createPane(host, c, bindings, `${assets}/machine.glb`)));
  for (const pane of panes) {
    if (!pane.view) continue;
    if (params.get('casing')) pane.setShell(params.get('casing'));
    if (params.get('explode')) pane.setExploded(true);
    if (params.get('view')) pane.show(params.get('view'), 0);
    if (params.get('readouts')) pane.setReadouts(params.get('readouts') !== '0');
  }
  window.twin = { panes, bindings }; // for poking at from the console

  // On a narrow screen two panes side by side or stacked leave no room for either machine, so
  // each pane takes the whole width and these tabs (shown only at that width) move between them.
  if (conns.length > 1) {
    const tabs = document.createElement('nav');
    tabs.className = 'pane-tabs';
    const paneEls = [...host.children];
    const buttons = conns.map((c, i) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `pane-tab pane-tab-${c.kind}`;
      b.textContent = c.kind === 'real' ? 'Real machine' : 'Simulated';
      b.addEventListener('click', () => host.scrollTo({ left: paneEls[i].offsetLeft, behavior: 'smooth' }));
      tabs.append(b);
      return b;
    });
    const mark = () => {
      const at = Math.round(host.scrollLeft / Math.max(1, host.clientWidth));
      buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(i === at)));
    };
    host.addEventListener('scroll', mark, { passive: true });
    mark();
    host.before(tabs);
  }

  const mute = document.getElementById('mute');
  const show = (muted) => {
    mute.textContent = muted ? 'Buzzer sound: off' : 'Buzzer sound: on';
    mute.setAttribute('aria-pressed', String(!muted));
  };
  let muted = true;
  show(muted);
  mute.addEventListener('click', () => {
    muted = !muted;
    setMuted(muted);
    show(muted);
  });
}

main().catch((e) => fail(String(e && e.message ? e.message : e)));
