// The renderer: one WebGL view of the machine model.
//
// It is given a loaded model, the manifest bindings and, over time, scenes
// computed from published state frames (twin-core.js computeScene). It is
// never given a pane connection, a state source or a label, so it has no way
// to know whether what it draws is a simulated or the real machine.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { buttonOffset, explodeOffset, SHELL_MODES } from './twin-core.js';

// The model's meshes are Draco-compressed (KHR_draco_mesh_compression). The decoder is
// fetched from beside the three.js addons the import map names, so one entry moves both.
const draco = new DRACOLoader();
draco.setDecoderPath(new URL('libs/draco/gltf/', import.meta.resolve('three/addons/')).href);
const loader = new GLTFLoader();
loader.setDRACOLoader(draco);

/** Load a GLB; every view loads its own copy so materials and poses stay per view. */
export function loadModel(url) {
  return new Promise((resolve, reject) => loader.load(url, (gltf) => resolve(gltf.scene), undefined, reject));
}

const _q = new THREE.Quaternion();
const _v = new THREE.Vector3();
const DEG = Math.PI / 180;
// which of an object's entries answers for it when it is picked, framed or owned
const PRIMARY = ['shell', 'button', 'knob', 'needle', 'indicator', 'board', 'internal'];
const MOVABLE = ['button', 'knob'];
const FLUID_COLOR = { water: [0.1, 0.45, 1.0], steam: [0.85, 0.92, 1.0], coffee: [0.8, 0.36, 0.08] };
// the beads that travel along a tube: saturated, drawn unlit so they read through a ghosted casing
const BEAD_COLOR = { water: [0.05, 0.55, 1.0], steam: [1.0, 1.0, 1.0], coffee: [1.0, 0.62, 0.08] };
const BEAD_WARM = [1.0, 0.42, 0.12];
const BEAD_DARK = [0.03, 0.05, 0.09];
// jets: [fill, dark rim] so that even white steam reads against the light backdrop
const JET_COLOR = {
  water: [[0.3, 0.68, 1.0], [0.04, 0.2, 0.5]],
  steam: [[0.96, 0.98, 1.0], [0.3, 0.37, 0.48]],
  coffee: [[0.5, 0.25, 0.06], [0.16, 0.07, 0.02]],
};
// heat ramp over 0..1 of a part's min_c..max_c: cool blue-grey, amber, glowing orange-red
const HEAT_RAMP = [[0, [0.3, 0.45, 0.75]], [0.2, [0.42, 0.5, 0.68]], [0.45, [1.0, 0.62, 0.1]], [0.75, [1.0, 0.32, 0.04]], [1, [1.0, 0.1, 0.02]]];
function heatColor(level, out) {
  let i = 1;
  while (i < HEAT_RAMP.length - 1 && level > HEAT_RAMP[i][0]) i++;
  const [a, ca] = HEAT_RAMP[i - 1];
  const [b, cb] = HEAT_RAMP[i];
  const k = Math.min(1, Math.max(0, (level - a) / (b - a)));
  return out.setRGB(ca[0] + (cb[0] - ca[0]) * k, ca[1] + (cb[1] - ca[1]) * k, ca[2] + (cb[2] - ca[2]) * k);
}
// pressure glow over 0..1 of max_bar: amber, turning to the gauge's red sector near the top
function pressureColor(level, out) {
  const k = Math.min(1, Math.max(0, (level - 0.55) / 0.3));
  return out.setRGB(1.0 + (0.95 - 1.0) * k, 0.72 + (0.08 - 0.72) * k, 0.15 + (0.04 - 0.15) * k);
}
const _c = new THREE.Color();
const WARM = new THREE.Color(...BEAD_WARM);
const _m = new THREE.Matrix4();
const _s = new THREE.Vector3();
const _qi = new THREE.Quaternion();
const FLOW_WAVE_M = 0.045; // length of one flow pulse along a tube
const LIT = 2.2; // emissive intensity of a fully lit indicator

/** A soft studio backdrop: light wall falling to a slightly darker floor and corners. */
function backdrop() {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const g = c.getContext('2d');
  const lin = g.createLinearGradient(0, 0, 0, 512);
  lin.addColorStop(0, '#cfd4da');
  lin.addColorStop(0.55, '#eef0f2');
  lin.addColorStop(1, '#c9ced5');
  g.fillStyle = lin;
  g.fillRect(0, 0, 512, 512);
  const rad = g.createRadialGradient(256, 300, 60, 256, 300, 380);
  rad.addColorStop(0, 'rgba(255,255,255,0.55)');
  rad.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = rad;
  g.fillRect(0, 0, 512, 512);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/**
 * The room the metal reflects: three.js's RoomEnvironment with dark cards stood
 * around it, so polished parts show dark and light bands instead of even white.
 */
function studio() {
  const room = new RoomEnvironment();
  const dark = new THREE.MeshBasicMaterial({ color: 0x050506 });
  const card = (w, h, d, x, y, z) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), dark);
    m.position.set(x, y, z);
    room.add(m);
  };
  card(0.4, 16, 9, -13.5, 8, 2); // left wall
  card(0.4, 16, 9, 12.5, 8, -3); // right wall
  card(5, 18, 0.4, -7, 9, 13.5); // behind the camera, either side of centre
  card(5, 18, 0.4, 7.5, 9, 13.5);
  card(7, 10, 0.4, 1, 5, -13.5); // back wall, low
  card(9, 0.4, 7, -4, 26, -4); // overhead
  return room;
}

/** The halo drawn over a lit indicator. */
function glowTexture() {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const g = c.getContext('2d');
  const rad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  rad.addColorStop(0, 'rgba(255,255,255,1)');
  rad.addColorStop(0.18, 'rgba(255,255,255,0.75)');
  rad.addColorStop(0.5, 'rgba(255,255,255,0.18)');
  rad.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = rad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

/** A ring with a soft inner glow; dashed, it marks what it shows as an estimate or as a warning. */
function ringTexture(dashed) {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 256;
  const g = c.getContext('2d');
  const rad = g.createRadialGradient(128, 128, 10, 128, 128, 120);
  rad.addColorStop(0, 'rgba(255,255,255,0.0)');
  rad.addColorStop(0.55, 'rgba(255,255,255,0.10)');
  rad.addColorStop(0.8, 'rgba(255,255,255,0.32)');
  rad.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = rad;
  g.fillRect(0, 0, 256, 256);
  g.strokeStyle = 'rgba(255,255,255,1)';
  g.lineWidth = 13;
  if (dashed) g.setLineDash([30, 17]);
  g.beginPath();
  g.arc(128, 128, 100, 0, Math.PI * 2);
  g.stroke();
  return new THREE.CanvasTexture(c);
}

/** A puff of steam: pale inside with a soft grey edge, so it reads on a light backdrop. */
function puffTexture() {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const g = c.getContext('2d');
  const rad = g.createRadialGradient(64, 64, 2, 64, 64, 62);
  rad.addColorStop(0, 'rgba(255,255,255,0.95)');
  rad.addColorStop(0.45, 'rgba(244,247,252,0.8)');
  rad.addColorStop(0.72, 'rgba(150,164,184,0.5)');
  rad.addColorStop(0.9, 'rgba(96,110,132,0.2)');
  rad.addColorStop(1, 'rgba(96,110,132,0)');
  g.fillStyle = rad;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** A dark blurred disc laid on the bench under the machine: the contact shadow. */
function contactShadow(width, depth) {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 256;
  const g = c.getContext('2d');
  const rad = g.createRadialGradient(128, 128, 20, 128, 128, 128);
  rad.addColorStop(0, 'rgba(0,0,0,0.55)');
  rad.addColorStop(0.55, 'rgba(0,0,0,0.28)');
  rad.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = rad;
  g.fillRect(0, 0, 256, 256);
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(width, depth),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, toneMapped: false }),
  );
  mesh.rotation.x = -Math.PI / 2;
  mesh.renderOrder = -1;
  return mesh;
}

export class MachineView {
  /**
   * @param {HTMLElement} container  element the canvas fills
   * @param {THREE.Object3D} model   a loaded machine.glb scene
   * @param {object} bindings        parseManifest() result
   * @param {object} handlers        { onHover(binding|null, point), onPick(binding, point) }
   */
  constructor(container, model, bindings, handlers = {}) {
    this.container = container;
    this.bindings = bindings;
    this.handlers = handlers;
    this.shellMode = 'solid';
    this.exploded = false;
    this._explode = 0;
    this.missing = [];

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.82;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(renderer.domElement);
    this.renderer = renderer;

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(studio(), 0.02).texture;
    scene.background = backdrop();
    this.scene = scene;
    scene.add(model);
    this.model = model;

    model.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(model);
    if (box.isEmpty()) box.set(new THREE.Vector3(-0.17, 0, -0.18), new THREE.Vector3(0.17, 0.42, 0.18));
    const floorY = box.min.y;
    this.box = box;
    this.size = box.getSize(new THREE.Vector3());
    this.centre = box.getCenter(new THREE.Vector3());

    this._index(model);
    // Frame every mesh that lies near the casing (portafilter, drip tray, wand, feet),
    // leaving out a stray far outlier so one loose wire cannot set the view.
    const casing = this._boxOf(['shell']);
    if (!casing.isEmpty()) {
      const reach = casing.clone().expandByVector(casing.getSize(new THREE.Vector3()).multiplyScalar(0.35));
      const framed = casing.clone();
      const mb = new THREE.Box3();
      model.traverse((o) => {
        if (!o.isMesh) return;
        mb.setFromObject(o);
        if (!mb.isEmpty() && reach.containsBox(mb)) framed.union(mb);
      });
      this.box = framed;
      this.size = framed.getSize(new THREE.Vector3());
      this.centre = framed.getCenter(new THREE.Vector3());
    }
    const { size, centre } = this;
    const span = Math.max(size.x, size.y, size.z);
    this.span = span;

    // key light with a soft shadow; the room environment does most of the work on the steel
    const key = new THREE.DirectionalLight(0xffffff, 1.3);
    key.position.set(centre.x - span * 0.9, this.box.max.y + span * 3, centre.z + span * 1.2);
    key.target.position.copy(centre);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.radius = 8;
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.002;
    const sc = key.shadow.camera;
    sc.left = sc.bottom = -span * 1.3;
    sc.right = sc.top = span * 1.3;
    sc.near = 0.05;
    sc.far = span * 8;
    scene.add(key, key.target);

    const ground = new THREE.Mesh(new THREE.CircleGeometry(span * 6, 64), new THREE.ShadowMaterial({ opacity: 0.16 }));
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = floorY - 0.0006;
    ground.receiveShadow = true;
    scene.add(ground);
    const contact = contactShadow(size.x * 1.7, size.z * 1.7);
    contact.position.set(centre.x, floorY - 0.0003, centre.z);
    scene.add(contact);

    const camera = new THREE.PerspectiveCamera(32, 1, span * 0.01, span * 60);
    this.camera = camera;
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = span * 0.1;
    controls.maxDistance = span * 8;
    controls.maxPolarAngle = Math.PI * 0.53;
    this.controls = controls;

    this._effects();

    // a halo over each indicator, shown as bright as the indicator is lit
    const glowMap = glowTexture();
    this.glows = [];
    for (const entry of this.nodes.values()) {
      if (entry.binding.kind !== 'indicator' || entry.meshes.length === 0) continue;
      const bb = new THREE.Box3().setFromObject(entry.node);
      const r = Math.max(bb.getSize(new THREE.Vector3()).length(), span * 0.006);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: glowMap, color: new THREE.Color(...entry.binding.color), transparent: true, opacity: 0,
        blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false,
      }));
      sprite.scale.setScalar(r * 1.3);
      sprite.visible = false;
      sprite.renderOrder = 20;
      scene.add(sprite);
      entry.glow = sprite;
      this.glows.push({ entry, sprite, lift: r * 0.35 });
    }

    this._fly = null;
    this._presses = new Map();
    this._boardTurn = -1;
    this.flyTo('front', 0);

    this._ray = new THREE.Raycaster();
    this._pointer = new THREE.Vector2();
    this._down = null;
    const el = renderer.domElement;
    el.addEventListener('pointermove', (e) => this._onMove(e));
    el.addEventListener('pointerleave', () => this._hover(null));
    el.addEventListener('pointerdown', (e) => { this._down = [e.clientX, e.clientY]; });
    el.addEventListener('pointerup', (e) => this._onUp(e));

    this._resize = new ResizeObserver(() => this.resize());
    this._resize.observe(container);
    this.resize();
    this._clock = new THREE.Clock();
    renderer.setAnimationLoop(() => this._frame());
  }

  // ---- model indexing ----

  _index(model) {
    const b = this.bindings;
    const byNode = new Map();
    model.traverse((o) => { if (o.name && !byNode.has(o.name)) byNode.set(o.name, o); });
    // manifest object name -> { node, binding (the primary entry), by: {kind: entry}, rest pose, meshes }
    this.nodes = new Map();
    const owner = new Map(); // Object3D -> primary binding
    for (const [name, list] of b.byName) {
      const node = byNode.get(list[0].nodeName) || byNode.get(name);
      if (!node) { this.missing.push(name); continue; }
      const by = {};
      for (const x of list) by[x.kind] = x;
      const binding = PRIMARY.map((k) => by[k]).find(Boolean) || list[0];
      owner.set(node, binding);
      this.nodes.set(name, {
        node, binding, by,
        restQ: node.quaternion.clone(),
        restP: node.position.clone(),
        restS: node.scale.clone(),
        meshes: [],
        press: 0, jitter: 0, flow: 0, flowGoal: 0, stream: 0, streamGoal: 0, levelShown: false,
      });
    }
    // every mesh belongs to the nearest manifest node above it
    this.pickable = [];
    model.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = true;
      o.receiveShadow = true;
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) m.envMapIntensity = 1.0;
      let p = o;
      while (p && !owner.has(p)) p = p.parent;
      if (!p) return;
      const binding = owner.get(p);
      const entry = this.nodes.get(binding.name);
      o.userData.owner = binding;
      o.userData.binding = binding;
      entry.meshes.push(o);
      // a jet of fluid is scenery: it casts no shadow and is never a hover or click target
      if (entry.by.stream) { o.castShadow = false; o.receiveShadow = false; o.visible = false; return; }
      // a legend or lamp set into a key or knob is part of it when picked
      for (let c = p; c; c = c.parent) {
        const e = owner.has(c) ? this.nodes.get(owner.get(c).name) : null;
        const kind = e && MOVABLE.find((k) => e.by[k]);
        if (kind) { o.userData.binding = e.by[kind]; break; }
      }
      this.pickable.push(o);
    });
    // a part that is lit, ghosted, heated or carries fluid gets its own materials
    this.flowing = [];
    this.streaming = [];
    this.movers = [];
    this.leveling = [];
    for (const entry of this.nodes.values()) {
      const { by } = entry;
      if (by.button || by.vibrate || by.shell) this.movers.push(entry);
      if (by.level) this.leveling.push(entry);
      if (by.stream) this.streaming.push(entry);
      if (!(by.indicator || by.shell || by.flow || by.heat || by.stream)) continue;
      if (by.flow) this.flowing.push(entry);
      entry.materials = [];
      for (const mesh of entry.meshes) {
        const own = (m) => {
          const c = m.clone();
          entry.materials.push(c);
          if (by.shell) c.userData.solid = { transparent: m.transparent, opacity: m.opacity, depthWrite: m.depthWrite };
          if (by.indicator) {
            c.userData.base = c.color.clone();
            c.emissive = new THREE.Color(...by.indicator.color);
            c.emissiveIntensity = 0;
          }
          if (by.heat) {
            c.userData.base = c.color.clone();
            c.emissive = new THREE.Color(0, 0, 0);
            c.emissiveIntensity = 0;
          }
          if (by.stream) {
            // a jet is drawn in its fluid's colour, unlit enough to read against the backdrop
            const [fill] = JET_COLOR[by.stream.fluid];
            c.userData.opacity = by.stream.fluid === 'steam' ? 0.82 : 0.9;
            c.color.setRGB(...fill);
            c.emissive = new THREE.Color(...fill);
            c.emissiveIntensity = by.stream.fluid === 'steam' ? 0.55 : 0.4;
            c.metalness = 0;
            c.roughness = 0.35;
            c.transparent = true;
            c.depthWrite = false;
            c.opacity = 0;
          }
          if (by.flow) this._flowMaterial(c, by.flow.fluid);
          return c;
        };
        if (by.flow) this._flowCoordinate(mesh.geometry);
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map(own) : own(mesh.material);
        if (by.stream) {
          // the dark rim: the same shape, slightly larger, drawn from the inside
          const rim = new THREE.Mesh(mesh.geometry, new THREE.MeshBasicMaterial({
            color: new THREE.Color(...JET_COLOR[by.stream.fluid][1]), side: THREE.BackSide,
            transparent: true, opacity: 0, depthWrite: false, toneMapped: false,
          }));
          rim.scale.setScalar(by.stream.fluid === 'steam' ? 1.1 : 1.35);
          rim.raycast = () => {};
          mesh.add(rim);
          (entry.rims = entry.rims || []).push(rim);
          mesh.geometry.computeBoundingBox();
          const gs = mesh.geometry.boundingBox.getSize(new THREE.Vector3());
          entry.along = gs.x >= gs.y && gs.x >= gs.z ? 0 : gs.y >= gs.z ? 1 : 2;
        }
      }
    }
    this.turning = [...this.nodes.values()].filter((e) => e.by.knob);
    for (const e of this.turning) { e.knobAngle = 0; e.knobGoal = 0; }
  }

  /** Give a tube's geometry the coordinate the flow pulse travels along: its long axis. */
  _flowCoordinate(geometry) {
    if (geometry.getAttribute('flowU')) return;
    const pos = geometry.getAttribute('position');
    geometry.computeBoundingBox();
    const size = geometry.boundingBox.getSize(new THREE.Vector3());
    const axis = size.x >= size.y && size.x >= size.z ? 'getX' : size.y >= size.z ? 'getY' : 'getZ';
    const u = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) u[i] = (pos[axis](i) * 2 * Math.PI) / FLOW_WAVE_M;
    geometry.setAttribute('flowU', new THREE.BufferAttribute(u, 1));
  }

  /** Add the travelling pulse to a tube's material; it adds nothing while uFlowAmt is 0. */
  _flowMaterial(material, fluid) {
    const uniforms = {
      uFlowColor: { value: new THREE.Color(...FLUID_COLOR[fluid]) },
      uFlowAmt: { value: 0 },
      uFlowT: { value: 0 },
    };
    material.userData.flow = uniforms;
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nattribute float flowU;\nvarying float vFlowU;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvFlowU = flowU;');
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform vec3 uFlowColor;\nuniform float uFlowAmt;\nuniform float uFlowT;\nvarying float vFlowU;')
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance += uFlowColor * uFlowAmt * (0.9 + 3.6 * pow(0.5 + 0.5 * sin(vFlowU - uFlowT), 4.0));');
    };
    material.customProgramCacheKey = () => 'twin-flow';
  }

  /** Build what shows operation: beads along each tube's path, heat halos, pressure rings. */
  _effects() {
    const { scene, span } = this;
    const unit = span / 0.42; // sizes below are for a machine of the modelled size
    const world = (entry) => new THREE.Box3().setFromObject(entry.node);

    // beads that travel each tube's centre line, with a dark rim so they read in a still
    const beadGeo = new THREE.SphereGeometry(1, 12, 8);
    const beadMat = (rgb, opacity) => new THREE.MeshBasicMaterial({
      color: new THREE.Color(...rgb), transparent: true, opacity, depthTest: false, depthWrite: false, toneMapped: false,
    });
    this.beaded = [];
    for (const entry of this.flowing) {
      const b = this.bindings.flows.find((x) => x.name === entry.binding.name && x.path);
      if (!b) continue;
      const pts = b.path.map((p) => new THREE.Vector3(...p));
      const cum = [0];
      for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + pts[i].distanceTo(pts[i - 1]));
      const length = cum[cum.length - 1];
      if (!(length > 1e-4)) continue;
      const max = Math.min(900, (Math.ceil(length / (0.0125 * unit)) + 3) * 2);
      const rim = new THREE.InstancedMesh(beadGeo, beadMat(BEAD_DARK, 0.6), max);
      const mesh = new THREE.InstancedMesh(beadGeo, beadMat(BEAD_COLOR[b.fluid], 1), max);
      rim.renderOrder = 14;
      mesh.renderOrder = 15;
      for (const m of [rim, mesh]) { m.frustumCulled = false; m.visible = false; m.raycast = () => {}; scene.add(m); }
      entry.beads = { mesh, rim, pts, cum, length, phase: 0, max, heatFrom: null };
      this.beaded.push(entry);
    }
    // water that has passed a hot block runs warm: follow the paths downstream from each heat part
    const heated = [...this.nodes.values()].filter((e) => e.by.heat);
    const near = 0.03 * unit;
    for (const e of this.beaded) {
      const start = e.beads.pts[0];
      const from = heated.find((h) => world(h).expandByScalar(0.012 * unit).containsPoint(start));
      if (from) e.beads.heatFrom = from;
    }
    for (let pass = 0; pass < 6; pass++) {
      for (const e of this.beaded) {
        if (e.beads.heatFrom) continue;
        const up = this.beaded.find((u) => u !== e && u.beads.heatFrom && u.beads.pts[u.beads.pts.length - 1].distanceTo(e.beads.pts[0]) < near);
        if (up) e.beads.heatFrom = up.beads.heatFrom;
      }
    }

    // a soft halo around a hot part
    const glowMap = glowTexture();
    this._ringMaps = { solid: ringTexture(false), dashed: ringTexture(true) };
    this.halos = [];
    for (const entry of heated) {
      const bb = world(entry);
      if (bb.isEmpty()) continue;
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: glowMap, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false,
      }));
      const size = bb.getSize(new THREE.Vector3());
      sprite.scale.set(Math.max(size.x, size.z) * 2.0, Math.max(size.y * 2.6, Math.max(size.x, size.z) * 1.3), 1);
      sprite.visible = false;
      sprite.renderOrder = 12;
      scene.add(sprite);
      // mains at the element: a second, whiter glow; command and mains disagreeing: a warning outline
      const live = sprite.clone();
      live.material = sprite.material.clone();
      live.material.color.setRGB(1.0, 0.85, 0.55);
      live.scale.copy(sprite.scale).multiplyScalar(0.62);
      const warn = new THREE.Sprite(new THREE.SpriteMaterial({
        map: this._ringMaps.dashed, color: 0xff1060, transparent: true, opacity: 0, depthTest: false, depthWrite: false, toneMapped: false,
      }));
      warn.scale.setScalar(size.length() * 1.15);
      for (const x of [live, warn]) { x.visible = false; x.renderOrder = 13; scene.add(x); }
      this.halos.push({ entry, sprite, live, warn, centre: bb.getCenter(new THREE.Vector3()), lift: size.length() * 0.35 });
    }

    // a billowing plume at each steam jet: the modelled jet marks where and which way, the puffs make it read
    const puffMap = puffTexture();
    this.plumes = [];
    for (const entry of this.streaming) {
      if (entry.by.stream.fluid !== 'steam' || entry.meshes.length === 0) continue;
      const mesh = entry.meshes[0];
      const local = mesh.geometry.boundingBox.getCenter(new THREE.Vector3());
      const puffs = [];
      for (let i = 0; i < 22; i++) {
        const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: puffMap, transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
        sprite.visible = false;
        sprite.renderOrder = 11;
        scene.add(sprite);
        puffs.push({ sprite, age: i / 22, seed: i * 2.399 });
      }
      this.plumes.push({ entry, mesh, local, puffs, origin: new THREE.Vector3(), dir: new THREE.Vector3() });
    }

    // a dashed ring around a part under (estimated) pressure
    const ringMap = this._ringMaps.solid;
    this.rings = [];
    for (const entry of this.nodes.values()) {
      if (!entry.by.pressure) continue;
      const bb = world(entry);
      const size = bb.isEmpty() ? 0.05 * unit : Math.max(bb.getSize(new THREE.Vector3()).length() * 0.75, 0.04 * unit);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: ringMap, transparent: true, opacity: 0, depthTest: false, depthWrite: false, toneMapped: false,
      }));
      sprite.visible = false;
      sprite.renderOrder = 16;
      scene.add(sprite);
      const centre = bb.isEmpty() ? entry.node.getWorldPosition(new THREE.Vector3()) : bb.getCenter(new THREE.Vector3());
      this.rings.push({ entry, sprite, size, centre });
    }
  }

  /** Where a world point is on screen, in container pixels; null when behind the camera. */
  screenOfPoint(point) {
    _v.copy(point).project(this.camera);
    if (_v.z > 1 || _v.z < -1) return null;
    return [(_v.x + 1) / 2 * this.container.clientWidth, (1 - _v.y) / 2 * this.container.clientHeight];
  }

  /** Whether a part at a point is in plain view of the camera, with no casing in front of it. */
  _outside(point, entry) {
    this._ray.set(this.camera.position, _v.copy(point).sub(this.camera.position).normalize());
    const limit = this.camera.position.distanceTo(point) - 0.01 * this.span;
    for (const h of this._ray.intersectObjects(this.pickable, false)) {
      if (h.distance >= limit) return true;
      if (!h.object.visible) continue;
      if (h.object.userData.owner === entry.binding) return true;
      if (h.object.userData.owner.kind === 'shell') return false;
    }
    return true;
  }

  /** Where a manifest object is on screen, in container pixels; null when behind the camera. */
  screenOf(name) {
    const e = this.nodes.get(name);
    if (!e) return null;
    e.node.getWorldPosition(_v).project(this.camera);
    if (_v.z > 1 || _v.z < -1) return null;
    return [(_v.x + 1) / 2 * this.container.clientWidth, (1 - _v.y) / 2 * this.container.clientHeight];
  }

  _boxOf(kinds) {
    const bb = new THREE.Box3();
    for (const entry of this.nodes.values()) if (kinds.some((k) => entry.by[k])) bb.expandByObject(entry.node);
    return bb;
  }

  // ---- state ----

  /** Draw a scene computed from a published frame (twin-core computeScene). */
  setScene(scene) {
    for (const n of scene.needles) this._rotate(n.name, n.axis, n.angleRad);
    // a knob turns to where its switch says it is; unpublished, it sits at its modelled rest
    for (const k of scene.knobs) {
      const e = this.nodes.get(k.name);
      if (e) e.knobGoal = k.angleRad === null ? 0 : k.angleRad;
    }
    for (const i of scene.indicators) {
      const entry = this.nodes.get(i.name);
      if (!entry) continue;
      for (const mesh of entry.meshes) {
        for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          m.emissiveIntensity = i.level * LIT;
          m.color.copy(m.userData.base).lerp(m.emissive, i.level * 0.8);
        }
      }
      if (entry.glow) {
        entry.glow.material.opacity = i.level * 0.3;
        entry.glow.visible = i.level > 0.01;
      }
    }
    // operation: what flows and how fast, what jets, how hot, what pressure, what shakes
    for (const f of scene.flows) {
      const e = this.nodes.get(f.name);
      if (!e) continue;
      e.flowGoal = f.active ? 1 : 0;
      if (!f.active) continue;
      e.flowLevel = f.level;
      e.flowFluid = f.fluid;
      // a tube fed two ways carries whichever fluid is running
      if (e.materials) for (const m of e.materials) m.userData.flow.uFlowColor.value.setRGB(...FLUID_COLOR[f.fluid]);
    }
    for (const f of scene.streams) {
      const e = this.nodes.get(f.name);
      if (!e) continue;
      e.streamGoal = f.active ? 1 : 0;
      if (f.active) { e.streamLevel = f.level; e.streamWarmth = f.warmth; }
    }
    for (const v of scene.vibrates) { const e = this.nodes.get(v.name); if (e) e.jitter = v.active ? v.amplitudeM : 0; }
    for (const h of scene.heats) {
      const e = this.nodes.get(h.name);
      if (!e) continue;
      e.heat = h.level; // null: no temperature published, so no tint at all
      e.heaterOn = h.confirmed === true ? (h.drive === null ? 1 : Math.max(h.drive, 0.15)) : 0;
      e.heaterMismatch = h.mismatch;
      if (e.materials) {
        for (const m of e.materials) {
          if (h.level === null) { m.emissiveIntensity = 0; m.color.copy(m.userData.base); continue; }
          heatColor(h.level, m.emissive);
          m.emissiveIntensity = 0.1 + 1.5 * Math.pow(h.level, 1.5);
          m.color.copy(m.userData.base).lerp(m.emissive, 0.45 * h.level);
        }
      }
    }
    for (const p of scene.pressures || []) {
      const e = this.nodes.get(p.name);
      if (e) { e.pressure = p.level; e.pressureEstimated = p.mark === 'estimated'; }
    }
    for (const l of scene.levels) {
      const e = this.nodes.get(l.name);
      if (!e) continue;
      // no published tank state, no water: the twin does not draw what it does not know
      e.levelShown = l.shown;
      e.node.scale.copy(e.restS);
      const i = l.axis.findIndex((c) => c !== 0);
      e.node.scale.setComponent(i, e.restS.getComponent(i) * l.scale);
    }
  }

  _rotate(name, axis, angle) {
    const entry = this.nodes.get(name);
    if (!entry) return;
    _q.setFromAxisAngle(_v.fromArray(axis), angle);
    entry.node.quaternion.copy(entry.restQ).multiply(_q);
  }

  /** Play a key press as the visible response to an input. A knob moves only when the state says so. */
  animateControl(binding) {
    if (binding.kind === 'button') this._presses.set(binding.name, 0.0001);
  }

  // ---- look inside ----

  setShellMode(mode) {
    if (!SHELL_MODES.includes(mode)) return;
    this.shellMode = mode;
    if (this.isolated) return; // applied when the isolated part is released
    for (const entry of this.nodes.values()) {
      if (entry.binding.kind !== 'shell') continue;
      for (const mesh of entry.meshes) {
        mesh.visible = mode !== 'hidden';
        mesh.castShadow = mode === 'solid';
        mesh.renderOrder = mode === 'ghosted' ? 10 : 0;
        for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          const solid = m.userData.solid;
          if (mode === 'ghosted') {
            m.transparent = true;
            m.opacity = Math.min(solid.opacity, 0.14);
            m.depthWrite = false;
          } else {
            m.transparent = solid.transparent;
            m.opacity = solid.opacity;
            m.depthWrite = solid.depthWrite;
          }
          m.needsUpdate = true;
        }
      }
    }
  }

  /** Exploded view: casing pieces slide outward from the centre, everything else stays. */
  setExploded(on) {
    this.exploded = !!on;
    if (!this._explodeDirs) {
      this._explodeDirs = true;
      const half = this.size.clone().multiplyScalar(0.5).toArray();
      for (const entry of this.nodes.values()) {
        if (entry.binding.kind !== 'shell') continue;
        const bb = new THREE.Box3().setFromObject(entry.node);
        if (bb.isEmpty()) continue;
        const rel = bb.getCenter(new THREE.Vector3()).sub(this.centre).toArray();
        const world = new THREE.Vector3().fromArray(explodeOffset(rel, half, this.size.toArray(), 0.55));
        // the slide is worked out in the model's frame and applied in the parent's
        const parent = entry.node.parent;
        const inv = new THREE.Matrix3().setFromMatrix4(parent.matrixWorld).invert();
        entry.explodeLocal = world.applyMatrix3(inv);
      }
    }
  }

  // ---- camera ----

  _fit(height, width) {
    const t = Math.tan((this.camera.fov * Math.PI) / 360);
    return Math.max(height / 2 / t, width / 2 / (t * (this.camera.aspect || 1))) * 1.25;
  }

  /** Show one manifest part alone, or with null bring everything back. */
  isolate(entry) {
    this.isolated = entry || null;
    // a board may face the bench, so an isolated part can be seen from below
    this.controls.maxPolarAngle = entry ? Math.PI : Math.PI * 0.53;
    this.model.traverse((o) => {
      if (o.isMesh) o.visible = !entry || o.userData.owner === entry.binding;
    });
    if (!entry) this.setShellMode(this.shellMode);
  }

  /** The board the Boards view shows next, cycling; null when the model has none. */
  nextBoard() {
    const boards = [...this.nodes.values()].filter((e) => e.binding.kind === 'board');
    if (boards.length === 0) return null;
    this._boardTurn = (this._boardTurn + 1) % boards.length;
    return boards[this._boardTurn];
  }

  /** Fly to look square at one board's face, from whichever side is not covered. */
  flyToBoard(entry, seconds = 0.9) {
    this.model.updateMatrixWorld(true);
    const bb = new THREE.Box3().setFromObject(entry.node);
    const s = bb.getSize(new THREE.Vector3());
    const target = bb.getCenter(new THREE.Vector3());
    const thin = s.x <= s.y && s.x <= s.z ? 'x' : s.z <= s.y ? 'z' : 'y';
    const height = thin === 'y' ? s.z : s.y;
    const width = thin === 'x' ? s.z : s.x;
    const wanted = Math.max(this._fit(height, width) * 1.05, this.span * 0.25);
    // look at the face with the most clear room in front of it (the other is the one
    // the board is mounted by), with everything but the board put out of sight
    const room = (sign) => {
      const out = new THREE.Vector3();
      out[thin] = sign;
      this._ray.set(target, out);
      for (const h of this._ray.intersectObjects(this.pickable, false)) {
        if (!h.object.visible) continue;
        const owner = h.object.userData.owner;
        if (owner === entry.binding) continue;
        if (owner.kind === 'shell' && this.shellMode !== 'solid') continue;
        return h.distance;
      }
      return Infinity;
    };
    const outward = target[thin] >= this.centre[thin] ? 1 : -1;
    const [a, b] = [room(outward), room(-outward)];
    const sign = b > a ? -outward : outward;
    const dist = wanted;
    this.isolate(entry);
    const dir = new THREE.Vector3(0, 0, 0);
    dir[thin] = sign;
    if (thin === 'y') dir.z = 0.02; // keep the view off the orbit pole
    this._go(target, target.clone().add(dir.normalize().multiplyScalar(dist)), seconds);
    this._preset = null;
  }

  /** Fly to a preset: front, panel, inside, exploded. The model's front faces +Z. */
  flyTo(preset, seconds = 0.9) {
    const { size, centre, box } = this;
    if (this.isolated) this.isolate(null);
    this._preset = preset;
    let target = centre.clone();
    let dir = new THREE.Vector3(0.38, 0.28, 1);
    // the whole machine inside the narrower of the two fields of view, with a 15% margin
    const half = Math.tan((this.camera.fov * Math.PI) / 360);
    const narrow = Math.atan(half * Math.min(1, this.camera.aspect || 1));
    let dist = (size.length() / 2 / Math.sin(narrow)) * 1.15 * 0.75;
    if (preset === 'panel') {
      const pb = this._boxOf(['button', 'needle']);
      if (!pb.isEmpty()) {
        const ps = pb.getSize(new THREE.Vector3());
        target = pb.getCenter(new THREE.Vector3());
        dist = this._fit(Math.max(ps.y * 1.6, size.y * 0.3), ps.x * 1.25);
      } else {
        target = new THREE.Vector3(centre.x, box.min.y + size.y * 0.72, box.max.z);
        dist = this._fit(size.y * 0.5, size.x * 0.95);
      }
      dir = new THREE.Vector3(0, 0.16, 1);
    } else if (preset === 'inside') {
      dir = new THREE.Vector3(-0.75, 0.75, 0.8);
      // same whole-machine fit as the front view, from the other shoulder
    } else if (preset === 'operation') {
      // the hydraulic path from tank to group and the steam path, from the front left shoulder
      const ob = this._boxOf(['flow', 'stream', 'heat', 'pressure']);
      if (!ob.isEmpty()) {
        target = ob.getCenter(new THREE.Vector3());
        dist = (ob.getSize(new THREE.Vector3()).length() / 2 / Math.sin(narrow)) * 0.98;
      }
      dir = new THREE.Vector3(-0.8, 0.62, 0.72);
    } else if (preset === 'exploded') {
      dir = new THREE.Vector3(0.7, 0.55, 1);
      dist = this._fit(size.y * 2.1, Math.hypot(size.x, size.z) * 2.1);
    }
    this._go(target, target.clone().add(dir.normalize().multiplyScalar(dist * (this._fitScale || 1))), seconds);
  }

  _go(target, position, seconds) {
    if (seconds <= 0) {
      this.camera.position.copy(position);
      this.controls.target.copy(target);
      this.controls.update();
      this._fly = null;
      return;
    }
    this._fly = {
      t: 0, seconds,
      p0: this.camera.position.clone(), p1: position,
      t0: this.controls.target.clone(), t1: target,
    };
  }

  resize() {
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this._applyInset();
    if (!this._touched && this._preset) this.flyTo(this._preset, 0);
  }

  /**
   * Keep the bottom `px` of the view clear (a display sits there): the picture is
   * shifted up by half of it and the presets fit the machine into what is left.
   */
  setInset(px) {
    const inset = Math.max(0, Math.round(px));
    if (inset === (this.inset || 0)) return;
    this.inset = inset;
    this._applyInset();
    if (!this._touched && this._preset) this.flyTo(this._preset, 0);
  }

  _applyInset() {
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    const inset = Math.min(this.inset || 0, h * 0.5);
    if (inset > 0) this.camera.setViewOffset(w, h, 0, inset / 2, w, h);
    else this.camera.clearViewOffset();
    this._fitScale = h / (h - inset);
    this.camera.updateProjectionMatrix();
  }

  // ---- picking ----

  _hit(e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    this._pointer.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this._ray.setFromCamera(this._pointer, this.camera);
    const hits = this._ray.intersectObjects(this.pickable, false);
    for (const h of hits) {
      if (!h.object.visible) continue;
      const binding = h.object.userData.binding;
      // solid casing hides what is behind it; ghosted or hidden casing never stands in the way
      if (h.object.userData.owner.kind === 'shell' && binding.kind === 'shell') {
        if (this.shellMode === 'solid') return null;
        continue;
      }
      // water, a needle or a lamp has nothing to say on hover: look past it
      if (!binding.label && !MOVABLE.includes(binding.kind)) continue;
      return binding;
    }
    return null;
  }

  _hover(binding, e) {
    if (this.handlers.onHover) this.handlers.onHover(binding, e ? [e.clientX, e.clientY] : null);
  }

  _onMove(e) {
    if (e.buttons) return;
    this._hover(this._hit(e), e);
  }

  _onUp(e) {
    const d = this._down;
    this._down = null;
    if (!d) return;
    if (Math.hypot(e.clientX - d[0], e.clientY - d[1]) > 5) { this._touched = true; return; }
    const binding = this._hit(e);
    if (binding && this.handlers.onPick) this.handlers.onPick(binding, [e.clientX, e.clientY]);
  }

  // ---- frame loop ----

  _frame() {
    const dt = Math.min(0.1, this._clock.getDelta());
    if (this._fly) {
      const f = this._fly;
      f.t = Math.min(1, f.t + dt / f.seconds);
      const k = f.t * f.t * (3 - 2 * f.t);
      this.camera.position.lerpVectors(f.p0, f.p1, k);
      this.controls.target.lerpVectors(f.t0, f.t1, k);
      if (f.t >= 1) this._fly = null;
    }
    for (const [name, t] of this._presses) {
      const entry = this.nodes.get(name);
      const nt = t + dt / 0.32;
      entry.press = nt >= 1 ? 0 : Math.sin(Math.PI * nt);
      if (nt >= 1) this._presses.delete(name);
      else this._presses.set(name, nt);
    }
    const goal = this.exploded ? 1 : 0;
    if (this._explode !== goal) {
      const step = dt / 0.7;
      this._explode = goal > this._explode ? Math.min(goal, this._explode + step) : Math.max(goal, this._explode - step);
    }
    const ek = this._explode * this._explode * (3 - 2 * this._explode);
    this._time = (this._time || 0) + dt;
    const T = this._time;
    // every part that can be displaced: key travel, a pump's shake, the exploded casing
    for (const entry of this.movers) {
      const p = entry.node.position.copy(entry.restP);
      if (entry.press) p.add(_v.fromArray(buttonOffset(entry.by.button, entry.press)));
      if (entry.explodeLocal && ek) p.addScaledVector(entry.explodeLocal, ek);
      if (entry.jitter) {
        const a = entry.jitter;
        p.x += a * Math.sin(T * 311.0);
        p.y += a * Math.sin(T * 283.0 + 1.3);
        p.z += a * Math.sin(T * 337.0 + 2.1);
      }
    }
    for (const entry of this.turning) {
      if (entry.knobAngle === entry.knobGoal) continue;
      const d = entry.knobGoal - entry.knobAngle;
      entry.knobAngle = Math.abs(d) < 0.002 ? entry.knobGoal : entry.knobAngle + d * Math.min(1, dt * 9);
      this._rotate(entry.binding.name, entry.by.knob.axis, entry.knobAngle);
    }
    // fluid in the tubes: the pulse fades in and out and keeps travelling while it shows
    for (const entry of this.flowing) {
      entry.flow += (entry.flowGoal - entry.flow) * Math.min(1, dt * 5);
      for (const m of entry.materials) {
        m.userData.flow.uFlowAmt.value = entry.flow < 0.004 ? 0 : entry.flow;
        m.userData.flow.uFlowT.value = T * 9;
      }
    }
    for (const entry of this.leveling) {
      const shown = entry.levelShown && !this.isolated;
      for (const mesh of entry.meshes) mesh.visible = shown;
    }
    const seeInside = this.shellMode !== 'solid' && !this.isolated;
    // beads along each tube: faster, larger and closer together as the published rate rises
    for (const entry of this.beaded) {
      const b = entry.beads;
      const shown = entry.flow > 0.03 && seeInside;
      b.mesh.visible = b.rim.visible = shown;
      if (!shown) continue;
      const L = entry.flowLevel === null || entry.flowLevel === undefined ? 0.45 : entry.flowLevel;
      // Beads sit at even distances along the tube's centre line and move at one speed for a
      // given rate; each is a drop with a smaller bead fused behind it, so its direction shows.
      const unit = this.span / 0.42;
      b.phase += dt * (0.03 + 0.26 * L) * unit;
      const gap = 0.0125 * unit;
      const r = (0.0026 + 0.0016 * L) * unit;
      const heat = b.heatFrom && b.heatFrom.heat ? b.heatFrom.heat : 0;
      _c.setRGB(...BEAD_COLOR[entry.flowFluid || entry.by.flow.fluid]);
      if (heat > 0.25 && (entry.flowFluid || entry.by.flow.fluid) !== 'steam') _c.lerp(WARM, Math.min(0.75, (heat - 0.25) * 1.3));
      b.mesh.material.color.copy(_c);
      b.mesh.material.opacity = entry.flow;
      b.rim.material.opacity = 0.6 * entry.flow;
      let n = 0;
      let seg = 1;
      for (let head = (b.phase % gap); head < b.length + r && n + 2 <= b.max; head += gap) {
        for (let t = 0; t < 2; t++) {
          const at = head - t * r * 0.95;
          if (at < 0 || at > b.length) continue;
          while (seg < b.cum.length - 1 && b.cum[seg] < at) seg++;
          while (seg > 1 && b.cum[seg - 1] > at) seg--;
          const k = (at - b.cum[seg - 1]) / Math.max(1e-9, b.cum[seg] - b.cum[seg - 1]);
          _v.lerpVectors(b.pts[seg - 1], b.pts[seg], k);
          const size = r * (t === 0 ? 1 : 0.6);
          _m.compose(_v, _qi, _s.setScalar(size));
          b.mesh.setMatrixAt(n, _m);
          _m.compose(_v, _qi, _s.setScalar(size * 1.35));
          b.rim.setMatrixAt(n, _m);
          n++;
        }
      }
      b.mesh.count = b.rim.count = n;
      b.mesh.instanceMatrix.needsUpdate = b.rim.instanceMatrix.needsUpdate = true;
    }
    // heat halos: nothing below warm, then growing and shimmering as the part nears its maximum
    for (const h of this.halos) {
      const level = h.entry.heat;
      const a = level === null || level === undefined ? 0 : Math.max(0, level - 0.4) / 0.6;
      h.sprite.visible = a > 0.02 && seeInside;
      const toCamera = _v.copy(this.camera.position).sub(h.centre).normalize().multiplyScalar(h.lift);
      if (h.sprite.visible) {
        heatColor(level, h.sprite.material.color);
        h.sprite.material.opacity = 0.55 * a * (0.86 + 0.14 * Math.sin(T * 5.3 + h.centre.x * 60) * Math.sin(T * 3.1));
        h.sprite.position.copy(h.centre).add(toCamera);
      }
      // the element is shown live only when its mains confirmation is published on
      const on = h.entry.heaterOn || 0;
      h.live.visible = on > 0 && seeInside;
      if (h.live.visible) {
        h.live.material.opacity = (0.25 + 0.5 * on) * (0.8 + 0.2 * Math.sin(T * 11));
        h.live.position.copy(h.centre).add(toCamera);
      }
      // commanded and confirmed disagree: a blinking outline
      h.warn.visible = !!h.entry.heaterMismatch && !this.isolated;
      if (h.warn.visible) {
        h.warn.material.opacity = Math.sin(T * 9) > -0.2 ? 0.95 : 0.15;
        h.warn.material.rotation = -T * 0.6;
        h.warn.position.copy(h.centre);
      }
    }
    // pressure rings: grow toward max_bar, pulse faster and redden near the top
    for (const g of this.rings) {
      const level = g.entry.pressure;
      // with the casing solid, a ring shows only round a part that is on the outside
      if (!seeInside && T - (g.checked || -1) > 0.3) { g.checked = T; g.outside = this._outside(g.centre, g.entry); }
      g.sprite.visible = level !== null && level !== undefined && level > 0.015 && !this.isolated && (seeInside || g.outside);
      if (!g.sprite.visible) continue;
      pressureColor(level, g.sprite.material.color);
      // dashed only when the machine itself marked the pressure an estimate
      g.sprite.material.map = g.entry.pressureEstimated ? this._ringMaps.dashed : this._ringMaps.solid;
      const beat = 1 + (0.03 + 0.07 * level) * Math.sin(T * (4 + 14 * level));
      g.sprite.scale.setScalar(g.size * (0.75 + 0.95 * level) * beat);
      g.sprite.material.opacity = 0.35 + 0.6 * level;
      g.sprite.material.rotation = T * 0.35;
      g.sprite.position.copy(g.centre);
    }
    // jets: shown only while active, thicker with their rate; a steam plume grows and billows
    for (const entry of this.streaming) {
      entry.stream += (entry.streamGoal - entry.stream) * Math.min(1, dt * 4);
      const shown = entry.stream > 0.02 && !this.isolated;
      const steam = entry.by.stream.fluid === 'steam';
      for (const mesh of entry.meshes) mesh.visible = shown;
      if (!shown) continue;
      const L = entry.streamLevel === null || entry.streamLevel === undefined ? 0.6 : entry.streamLevel;
      const flicker = 0.85 + 0.15 * Math.sin(T * (steam ? 6 : 19) + entry.restP.x * 40);
      // the in-line temperature, where published, warms the jet's colour
      const warm = entry.streamWarmth === null || entry.streamWarmth === undefined ? 0 : entry.streamWarmth;
      for (const m of entry.materials) {
        m.opacity = m.userData.opacity * entry.stream * flicker;
        if (!steam) {
          m.color.setRGB(...JET_COLOR[entry.by.stream.fluid][0]).lerp(WARM, 0.55 * warm);
          m.emissive.copy(m.color);
          m.emissiveIntensity = 0.4 + 0.6 * warm;
        } else {
          m.emissiveIntensity = 0.45 + 0.4 * warm;
        }
      }
      for (const rim of entry.rims || []) rim.material.opacity = (steam ? 0.5 : 0.7) * entry.stream;
      const wide = steam ? 0.75 + 0.6 * L + 0.1 * Math.sin(T * 2.3) * Math.sin(T * 3.7) : 0.55 + 1.1 * L + 0.04 * Math.sin(T * 23);
      const long = steam ? 0.7 + 0.45 * L + 0.07 * Math.sin(T * 3.1) : 1;
      _s.set(wide, wide, wide).setComponent(entry.along || 0, long);
      entry.node.scale.copy(entry.restS).multiply(_s);
    }
    // steam plumes: puffs leave the jet along its axis, slow, swell, drift up and fade
    for (const p of this.plumes) {
      const amount = p.entry.stream;
      const on = amount > 0.02 && !this.isolated;
      if (!on) { for (const q of p.puffs) q.sprite.visible = false; continue; }
      const L = p.entry.streamLevel === null || p.entry.streamLevel === undefined ? 0.55 : p.entry.streamLevel;
      const warm = p.entry.streamWarmth === null || p.entry.streamWarmth === undefined ? 0.5 : p.entry.streamWarmth;
      p.mesh.getWorldPosition(p.origin);
      p.dir.copy(p.local).applyMatrix4(p.mesh.matrixWorld).sub(p.origin);
      const tip = p.origin.clone().add(p.dir);
      if (p.dir.lengthSq() < 1e-10) p.dir.set(0, -1, 0);
      p.dir.normalize();
      const unit = this.span / 0.42;
      const reach = (0.1 + 0.14 * L) * unit;
      for (const q of p.puffs) {
        q.age += dt * (0.55 + 0.9 * L);
        if (q.age > 1) q.age -= 1;
        const a = q.age;
        const out = reach * (1 - Math.pow(1 - a, 2.2));
        const sway = 0.012 * unit * a * Math.sin(T * 2.1 + q.seed);
        q.sprite.position.copy(tip).addScaledVector(p.dir, out);
        q.sprite.position.y += (0.05 + 0.05 * warm) * unit * a * a;
        q.sprite.position.x += sway;
        q.sprite.position.z += 0.012 * unit * a * Math.cos(T * 1.7 + q.seed * 1.3);
        q.sprite.scale.setScalar((0.016 + (0.075 + 0.05 * L) * a) * unit);
        q.sprite.material.opacity = amount * (0.35 + 0.5 * L + 0.15 * warm) * Math.min(1, a * 8) * Math.pow(1 - a, 1.3);
        q.sprite.material.rotation = q.seed + a;
        q.sprite.visible = true;
      }
    }
    if (this.handlers.onFrame) this.handlers.onFrame();
    this.controls.update();
    // each halo sits just in front of its indicator, towards the camera, so the panel does not cut it
    for (const g of this.glows) {
      if (!g.sprite.visible) continue;
      g.entry.meshes[0].getWorldPosition(g.sprite.position);
      g.sprite.position.add(_v.copy(this.camera.position).sub(g.sprite.position).normalize().multiplyScalar(g.lift));
    }
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    this.renderer.setAnimationLoop(null);
    this._resize.disconnect();
    this.controls.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
