import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { profile, simulateSweep, fitSweep, angstromAlpha, rng } from "./physics.js";

// ---- constants shared with the Python package and the CAD model -----------
const X1 = 0.020, X2 = 0.060;            // sensor positions, m
const ROD_Z = 45, ROD_R = 4, INSERT = 12; // CAD mm
const DRIVE = 8;                          // K, heater swing at the rod end
const PERIODS = [60, 90, 120, 180, 240, 360];
const HARMONICS = 15;
const SECONDS_PER_CYCLE = 4;              // animation speed
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = {
  alpha: 6.903e-5, rodLen: 238, gainPct: 0, noise: 0.02, period: 120, insulated: true, seed: 7,
};
const lossM = () => (state.insulated ? 3.0 : 8.0);
const rodModel = () => ({ alpha: state.alpha, m: lossM(), rodLength: state.rodLen / 1000, drive: DRIVE });

// ---- colour map: cold navy -> purple -> red -> orange -> pale yellow ----------
const STOPS = [[0, [27, 42, 74]], [0.25, [106, 44, 112]], [0.5, [217, 72, 43]],
               [0.72, [240, 137, 42]], [0.9, [255, 209, 102]], [1, [255, 244, 214]]];
function heatColor(u, out) {
  u = Math.min(1, Math.max(0, u));
  for (let i = 1; i < STOPS.length; i++) {
    if (u <= STOPS[i][0]) {
      const [u0, c0] = STOPS[i - 1], [u1, c1] = STOPS[i];
      const f = (u - u0) / (u1 - u0);
      out.setRGB(...c0.map((c, k) => (c + f * (c1[k] - c)) / 255), THREE.SRGBColorSpace);
      return out;
    }
  }
  return out;
}
document.getElementById("legendBar").style.background =
  `linear-gradient(90deg, ${STOPS.map(([u, c]) => `rgb(${c}) ${u * 100}%`).join(", ")})`;

// ---- harmonic cache: temperature(x, t) = dc(x) + sum_n A_n Re{-i th_n(x) e^{inwt}} ----
function buildCache(xs) {
  const rod = rodModel();
  const w0 = 2 * Math.PI / state.period;
  return xs.map((x) => {
    const dc = 0.5 * DRIVE * profile(x, 0, rod.alpha, rod.m, rod.rodLength).re;
    const terms = [];
    for (let n = 1; n <= HARMONICS; n += 2) {
      const th = profile(x, n * w0, rod.alpha, rod.m, rod.rodLength);
      const amp = DRIVE * 2 / (n * Math.PI);
      terms.push([n, amp * th.re, amp * th.im]);
    }
    return { dc, terms };
  });
}
function evalCache(entry, t) {
  const w0 = 2 * Math.PI / state.period;
  let T = entry.dc;
  for (const [n, a, b] of entry.terms) {
    const ph = n * w0 * t;
    T += a * Math.sin(ph) + b * Math.cos(ph);
  }
  return T;
}

// ---- 3D scene -----------------------------------------------------------------
const viewport = document.getElementById("viewport");
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
viewport.prepend(renderer.domElement);
const labels = new CSS2DRenderer();
labels.domElement.style.position = "absolute";
labels.domElement.style.inset = "0";
labels.domElement.style.pointerEvents = "none";
viewport.appendChild(labels.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 16 / 10, 1, 5000);
camera.position.set(-70, 190, 250);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(95, 25, -25);
controls.enableDamping = true;
controls.autoRotate = !reduceMotion;
controls.autoRotateSpeed = 0.35;
controls.minDistance = 80;
controls.maxDistance = 900;
controls.addEventListener("start", () => { controls.autoRotate = false; });

scene.add(new THREE.HemisphereLight(0xdfe8f5, 0x20242a, 1.1));
const sun = new THREE.DirectionalLight(0xffffff, 2.2);
sun.position.set(120, 320, 180);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -250, right: 250, top: 250, bottom: -250, near: 10, far: 900 });
sun.shadow.camera.updateProjectionMatrix();
sun.target.position.set(100, 0, -30);
scene.add(sun, sun.target);
const fill = new THREE.DirectionalLight(0x9fc4ff, 0.6);
fill.position.set(-200, 120, -200);
scene.add(fill);

const ground = new THREE.Mesh(new THREE.CircleGeometry(700, 64),
  new THREE.ShadowMaterial({ opacity: 0.35 }));
ground.rotation.x = -Math.PI / 2;
ground.position.y = -6.2;
ground.receiveShadow = true;
scene.add(ground);

// Animated rod, rebuilt when its length changes.
const ROD_RINGS = 180;
let rodMesh = null, ringX = [], ringCache = [];
const tmpColor = new THREE.Color();
function buildRod() {
  if (rodMesh) { scene.remove(rodMesh); rodMesh.geometry.dispose(); }
  const length = state.rodLen + INSERT;
  const geo = new THREE.CylinderGeometry(ROD_R, ROD_R, length, 40, ROD_RINGS, false);
  geo.rotateZ(-Math.PI / 2);                       // axis along +X
  geo.translate(-INSERT + length / 2, ROD_Z, 0);
  const count = geo.attributes.position.count;
  geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  rodMesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
    vertexColors: true, metalness: 0.25, roughness: 0.38 }));
  rodMesh.castShadow = true;
  scene.add(rodMesh);
  // one temperature per vertex x position (rings share x)
  const pos = geo.attributes.position;
  const uniqueX = [...new Set(Array.from({ length: count }, (_, i) => pos.getX(i).toFixed(3)))]
    .map(Number).sort((a, b) => a - b);
  ringX = uniqueX;
  rodMesh.userData.vertexRing = Array.from({ length: count }, (_, i) =>
    uniqueX.indexOf(Number(pos.getX(i).toFixed(3))));
  refreshCache();
}
function refreshCache() {
  ringCache = buildCache(ringX.map((xmm) => Math.max(0, xmm) / 1000));
  sensorCache = buildCache([X1, X2]);
}
let sensorCache = [];

const parts = {};
new GLTFLoader().load("./rig.gltf.json", (gltf) => {
  const root = gltf.scene;
  root.traverse((o) => {
    if (o.isMesh) {
      o.castShadow = true;
      o.receiveShadow = true;
      if (o.material) { o.material.metalness = Math.min(o.material.metalness ?? 0, 0.4); o.material.roughness = 0.6; }
    }
    for (const key of ["rod", "rod_support_1", "rod_support_2", "sensor_bead_1", "sensor_bead_2",
                       "heater_block", "heater_resistor", "esp32"]) {
      if (o.name === key && !parts[key]) parts[key] = o;
    }
  });
  if (parts.rod) parts.rod.visible = false;
  for (const k of ["heater_block", "sensor_bead_1", "sensor_bead_2"]) {
    parts[k]?.traverse((o) => { if (o.isMesh) { o.material = o.material.clone(); o.material.emissive = new THREE.Color(0); } });
  }
  parts.rod_support_1 && (parts.rod_support_1.userData.homeX = worldCenterX(parts.rod_support_1));
  parts.rod_support_2 && (parts.rod_support_2.userData.homeX = worldCenterX(parts.rod_support_2));
  scene.add(root);
  placeSupports();
}, undefined, () => {
  document.querySelector(".hint").textContent = "3D model could not load; the measurement still runs.";
});

function worldCenterX(obj) {
  const box = new THREE.Box3().setFromObject(obj);
  return (box.min.x + box.max.x) / 2;
}
function placeSupports() {
  // Supports sit beyond the second sensor; on a short rod they move in or are not needed.
  const plan = [["rod_support_1", Math.min(120, state.rodLen - 15), true],
                ["rod_support_2", Math.min(215, state.rodLen - 15), state.rodLen >= 230]];
  for (const [key, x, show] of plan) {
    const obj = parts[key];
    if (!obj) continue;
    obj.visible = show;
    const shift = x - worldCenterX(obj);
    obj.position.x += shift;            // the assembly root only rotates about X, so local x = world x
  }
}

function addLabel(text, x, y, z) {
  const div = document.createElement("div");
  div.className = "label3d";
  const [name, detail] = text.split(" · ");
  div.textContent = name;
  if (detail) {
    const extra = document.createElement("span");
    extra.className = "lx";
    extra.textContent = ` · ${detail}`;
    div.appendChild(extra);
  }
  const obj = new CSS2DObject(div);
  obj.position.set(x, y, z);
  scene.add(obj);
  return obj;
}
addLabel("Heater", -12, 72, 0);
addLabel("S1 · 20 mm", 20, 84, 0);
addLabel("S2 · 60 mm", 62, 66, 0);
addLabel("ESP32", 175, 22, -62);

const RIG_RADIUS = 150;   // mm, bounding sphere of the rig around the orbit target
function resize() {
  const w = viewport.clientWidth, h = viewport.clientHeight;
  renderer.setSize(w, h, false);
  labels.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  // Keep the whole rig in frame whatever the panel's shape: use the tighter of
  // the vertical and horizontal fields of view.
  const vfov = THREE.MathUtils.degToRad(camera.fov);
  const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const dist = RIG_RADIUS / Math.sin(Math.min(vfov, hfov) / 2);
  const dir = camera.position.clone().sub(controls.target).normalize();
  camera.position.copy(controls.target).addScaledVector(dir, dist);
}
new ResizeObserver(resize).observe(viewport);

// ---- live sensor chart ----------------------------------------------------------
const live = { buffer: [], lastSample: -Infinity };
const noiseRng = rng(99);
function sampleSensors(t) {
  const gain = 1 + state.gainPct / 100;
  const t1 = evalCache(sensorCache[0], t) + state.noise * noiseRng.normal();
  const t2 = gain * evalCache(sensorCache[1], t) + state.noise * noiseRng.normal();
  return [t1, t2];
}

function setupCanvas(canvas) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = canvas.clientWidth, h = Number(canvas.getAttribute("height"));
  if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.style.height = h + "px"; canvas.height = Math.round(h * dpr); }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

function drawLive(simT) {
  const canvas = document.getElementById("liveChart");
  const { ctx, w, h } = setupCanvas(canvas);
  const pad = { l: 38, r: 8, t: 8, b: 22 };
  const span = 2.5 * state.period;
  const t0 = simT - span;
  const pts = live.buffer.filter((p) => p[0] >= t0);
  const lo = 0, hi = DRIVE;
  const X = (t) => pad.l + (t - t0) / span * (w - pad.l - pad.r);
  const Y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b);
  ctx.font = `11px ${css("--mono")}`;
  ctx.fillStyle = css("--muted");
  ctx.strokeStyle = css("--line");
  ctx.lineWidth = 1;
  for (const v of [0, 2, 4, 6, 8]) {
    ctx.beginPath(); ctx.moveTo(pad.l, Y(v)); ctx.lineTo(w - pad.r, Y(v)); ctx.stroke();
    ctx.fillText(`${v} K`, 4, Y(v) + 4);
  }
  // heater on/off band
  ctx.fillStyle = "rgba(240,137,42,0.07)";
  const p = state.period;
  for (let c = Math.floor(t0 / p); c * p < simT; c++) {
    const a = Math.max(t0, c * p), b = Math.min(simT, c * p + p / 2);
    if (b > a) ctx.fillRect(X(a), pad.t, X(b) - X(a), h - pad.t - pad.b);
  }
  ctx.fillStyle = css("--muted");
  ctx.fillText("heater on", pad.l + 4, h - 6);
  ctx.textAlign = "right";
  ctx.fillText(`last ${Math.round(span)} s`, w - pad.r, h - 6);
  ctx.textAlign = "left";
  for (const [idx, color] of [[1, css("--heat")], [2, css("--cool")]]) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    pts.forEach((q, i) => (i ? ctx.lineTo(X(q[0]), Y(q[idx])) : ctx.moveTo(X(q[0]), Y(q[idx]))));
    ctx.stroke();
    const last = pts[pts.length - 1];
    if (last) { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(X(last[0]), Y(last[idx]), 3, 0, 7); ctx.fill(); }
  }
}

// ---- sweep and fit ------------------------------------------------------------
const fmtA = (a, d = 2) => `${(a * 1e5).toFixed(d)}`;
function pct(x) { return `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(Math.abs(x) < 0.01 ? 2 : 1)}%`; }
function median(v) { const s = [...v].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; }

function runSweep() {
  const rod = rodModel();
  const geoTrue = { x1: X1, x2: X2, rodLength: state.rodLen / 1000 };
  const points = simulateSweep(rod, geoTrue,
    { periods: PERIODS, cycles: 6, sampleRate: 10, noise: state.noise, gain2: 1 + state.gainPct / 100 },
    rng(state.seed));
  const L = X2 - X1;
  const textbook = points.map((p) => {
    const a = p.g.re, b = p.g.im;
    const alpha = a > 0 && b > 0 ? angstromAlpha(p.omega, L, a, b) : NaN;
    const std = alpha * p.sigma * Math.sqrt(1 / (a * a) + 1 / (b * b));
    return { f: p.frequency, alpha, std };
  });
  const lab = fitSweep(points, geoTrue, { fitGain: true });
  const naive = fitSweep(points, { x1: X1, x2: X2, rodLength: null }, { fitGain: false });
  render(textbook, lab, naive);
}

function render(textbook, lab, naive) {
  const truth = state.alpha;
  const good = textbook.filter((e) => isFinite(e.alpha)).map((e) => e.alpha);
  const tb = median(good);
  document.getElementById("tbAlpha").innerHTML = `${fmtA(tb)} <small>×10⁻⁵ m²/s</small>`;
  const tbErr = tb / truth - 1;
  const tbEl = document.getElementById("tbErr");
  tbEl.textContent = `${pct(tbErr)} vs true value`;
  tbEl.style.color = Math.abs(tbErr) > 0.02 ? css("--bad") : css("--good");
  const spread = (Math.max(...good) - Math.min(...good)) / tb;
  document.getElementById("tbSpread").textContent = `${(spread * 100).toFixed(spread < 0.1 ? 1 : 0)}%`;

  const ci = 1.96 * lab.alphaStd;
  const digits = ci * 1e5 < 0.01 ? 3 : 2;
  document.getElementById("labAlpha").innerHTML =
    `${fmtA(lab.alpha, digits)} <small>± ${fmtA(ci, digits)} ×10⁻⁵ m²/s (95%)</small>`;
  const labErr = lab.alpha / truth - 1;
  const labEl = document.getElementById("labErr");
  const covered = Math.abs(lab.alpha - truth) <= ci;
  labEl.textContent = `${pct(labErr)} vs true value · truth ${covered ? "inside" : "outside"} the 95% interval`;
  labEl.style.color = Math.abs(labErr) > 0.02 ? css("--bad") : css("--good");
  document.getElementById("labModel").textContent = `finite rod ${state.rodLen} mm + sensor gain`;
  document.getElementById("labChi").textContent = lab.reducedChi2.toFixed(2);
  document.getElementById("labGain").textContent = pct(Math.exp(lab.logGain) - 1);
  const pill = document.getElementById("labPill");
  pill.className = `pill ${lab.modelOk ? "good" : "bad"}`;
  pill.textContent = lab.modelOk ? "✓ Model consistent with data" : "✕ Model rejected by χ² check";
  const nchi = naive.reducedChi2;
  const nchiText = nchi > 1000 ? nchi.toExponential(1).replace("e+", "×10^") : nchi.toFixed(2);
  let naiveText;
  if (naive.modelOk) {
    naiveText = `The simple infinite-rod model also passes here (χ²/dof = ${nchiText}), so the textbook assumptions hold.`;
  } else if (Math.abs(tbErr) < 0.01) {
    naiveText = `The simple infinite-rod model fails its χ² check (χ²/dof = ${nchiText}). At this precision even the far end of a ${(state.rodLen / 10).toFixed(0)} cm rod is detectable, though here it moves the answer by less than 1%.`;
  } else {
    naiveText = `The simple infinite-rod model fails its χ² check (χ²/dof = ${nchiText}), so the software rejects it instead of reporting a wrong number.`;
  }
  document.getElementById("naiveLine").textContent = naiveText;
  drawSweep(textbook, lab, truth);
}

function drawSweep(textbook, lab, truth) {
  const canvas = document.getElementById("sweepChart");
  const { ctx, w, h } = setupCanvas(canvas);
  const pad = { l: 44, r: 10, t: 22, b: 34 };
  const fs = textbook.map((e) => e.f * 1000);
  const vals = textbook.filter((e) => isFinite(e.alpha)).flatMap((e) => [e.alpha - 1.96 * e.std, e.alpha + 1.96 * e.std]);
  vals.push(truth, lab.alpha);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const padY = (hi - lo) * 0.12 || truth * 0.05;
  lo = Math.max(0, lo - padY); hi += padY;
  const lx0 = Math.log(Math.min(...fs) * 0.8), lx1 = Math.log(Math.max(...fs) * 1.25);
  const X = (f) => pad.l + (Math.log(f) - lx0) / (lx1 - lx0) * (w - pad.l - pad.r);
  const Y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b);
  ctx.font = `11px ${css("--mono")}`;
  // grid and y labels
  const step = niceStep((hi - lo) * 1e5 / 4);
  ctx.strokeStyle = css("--line"); ctx.fillStyle = css("--muted"); ctx.lineWidth = 1;
  const first = Math.ceil(lo * 1e5 / step - 1e-9);
  for (let i = first; i * step <= hi * 1e5 + 1e-9; i++) {
    const v = i * step;
    const y = Y(v / 1e5);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.fillText(v.toFixed(Math.max(0, Math.ceil(-Math.log10(step) - 1e-9))), 4, y + 4);
  }
  ctx.textAlign = "center";
  fs.forEach((f) => ctx.fillText(f.toPrecision(3), X(f), h - 18));
  ctx.fillText("heater frequency (mHz)", (pad.l + w - pad.r) / 2, h - 3);
  ctx.textAlign = "left";
  ctx.fillText("α (×10⁻⁵ m²/s)", 4, 11);
  // fit band
  const ci = 1.96 * lab.alphaStd;
  ctx.fillStyle = "rgba(240,137,42,0.22)";
  ctx.fillRect(pad.l, Y(lab.alpha + ci), w - pad.l - pad.r, Math.max(1.5, Y(lab.alpha - ci) - Y(lab.alpha + ci)));
  ctx.strokeStyle = css("--heat"); ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(pad.l, Y(lab.alpha)); ctx.lineTo(w - pad.r, Y(lab.alpha)); ctx.stroke();
  // truth
  ctx.strokeStyle = css("--ink"); ctx.setLineDash([5, 4]); ctx.lineWidth = 1.2;
  ctx.beginPath(); ctx.moveTo(pad.l, Y(truth)); ctx.lineTo(w - pad.r, Y(truth)); ctx.stroke();
  ctx.setLineDash([]);
  // textbook points
  ctx.strokeStyle = css("--muted"); ctx.fillStyle = css("--muted");
  for (const e of textbook) {
    if (!isFinite(e.alpha)) continue;
    const x = X(e.f * 1000);
    ctx.beginPath(); ctx.moveTo(x, Y(e.alpha - 1.96 * e.std)); ctx.lineTo(x, Y(e.alpha + 1.96 * e.std)); ctx.stroke();
    ctx.beginPath(); ctx.arc(x, Y(e.alpha), 4, 0, 7); ctx.fill();
  }
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p;
  return 10 * p;
}

// ---- controls -------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
const SCENARIOS = {
  ideal: { rodLen: 238, gainPct: 0, noise: 0.02, insulated: true },
  short: { rodLen: 90, gainPct: 0, noise: 0.02, insulated: true },
  gain: { rodLen: 238, gainPct: 5, noise: 0.02, insulated: true },
  noisy: { rodLen: 238, gainPct: 0, noise: 0.1, insulated: true },
};
function syncOutputs() {
  $("alphaOut").textContent = `α = ${fmtA(state.alpha)} ×10⁻⁵ m²/s`;
  $("rodLenOut").textContent = `${state.rodLen} mm`;
  $("gainOut").textContent = `${state.gainPct >= 0 ? "+" : "−"}${Math.abs(state.gainPct).toFixed(1)}%`;
  $("noiseOut").textContent = `${state.noise.toFixed(2)} K rms`;
  $("periodOut").textContent = `${state.period} s`;
  $("periodChip").textContent = `period ${state.period} s`;
  const opts = [...$("material").options];
  const match = opts.find((o) => Math.abs(Number(o.value) / state.alpha - 1) < 1e-9);
  if (match) $("material").value = match.value;
  const sel = match || $("material").selectedOptions[0];
  if (sel) {
    const d = sel.dataset;
    $("matInfo").textContent = `α = k/(ρc) with k ${d.k} W/m·K, ρ ${d.rho} kg/m³, c ${d.c} J/kg·K ` +
      `(${d.src}). Best heater periods: ${d.periods}.`;
  }
  $("rodLen").value = state.rodLen;
  $("gain").value = state.gainPct;
  $("noise").value = state.noise;
  $("period").value = state.period;
  $("insulated").checked = state.insulated;
}
function markScenario(name) {
  document.querySelectorAll("[data-scenario]").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.scenario === name)));
}
function changed({ geometry = false, scenario = null } = {}) {
  markScenario(scenario);
  syncOutputs();
  if (geometry) { buildRod(); placeSupports(); } else refreshCache();
  live.buffer = [];
  runSweep();
}
document.querySelectorAll("[data-scenario]").forEach((b) => b.addEventListener("click", () => {
  Object.assign(state, SCENARIOS[b.dataset.scenario]);
  changed({ geometry: true, scenario: b.dataset.scenario });
}));
$("material").addEventListener("change", (e) => { state.alpha = Number(e.target.value); changed(); markScenario(null); });
$("rodLen").addEventListener("input", (e) => { state.rodLen = Number(e.target.value); changed({ geometry: true }); });
$("gain").addEventListener("input", (e) => { state.gainPct = Number(e.target.value); changed(); });
$("noise").addEventListener("input", (e) => { state.noise = Number(e.target.value); changed(); });
$("period").addEventListener("input", (e) => { state.period = Number(e.target.value); refreshCache(); live.buffer = []; syncOutputs(); });
$("insulated").addEventListener("change", (e) => { state.insulated = e.target.checked; changed(); });
$("rerun").addEventListener("click", () => { state.seed += 1; runSweep(); });

// ---- main loop ---------------------------------------------------------------------
let simT = 0, lastFrame = performance.now();
const beadColor = new THREE.Color();
function frame(now) {
  const dt = Math.min(0.1, (now - lastFrame) / 1000);
  lastFrame = now;
  simT += dt * state.period / SECONDS_PER_CYCLE;

  if (rodMesh) {
    const temps = ringCache.map((c) => evalCache(c, simT));
    const colors = rodMesh.geometry.attributes.color;
    const ring = rodMesh.userData.vertexRing;
    for (let i = 0; i < ring.length; i++) {
      heatColor(temps[ring[i]] / DRIVE, tmpColor);
      colors.setXYZ(i, tmpColor.r, tmpColor.g, tmpColor.b);
    }
    colors.needsUpdate = true;
  }
  const heaterOn = (simT % state.period) < state.period / 2;
  $("heaterChip").textContent = heaterOn ? "Heater ON" : "Heater OFF";
  $("heaterChip").classList.toggle("on", heaterOn);
  $("clockChip").textContent = `t = ${Math.floor(simT)} s`;
  parts.heater_block?.traverse((o) => { if (o.isMesh) o.material.emissive.setRGB(heaterOn ? 0.45 : 0.0, heaterOn ? 0.16 : 0, 0); });

  const step = state.period / 80;
  if (simT - live.lastSample >= step || live.buffer.length === 0) {
    const [t1, t2] = sampleSensors(simT);
    live.buffer.push([simT, t1, t2]);
    live.lastSample = simT;
    if (live.buffer.length > 400) live.buffer.splice(0, live.buffer.length - 400);
    $("t1").textContent = `${t1.toFixed(2)} K`;
    $("t2").textContent = `${t2.toFixed(2)} K`;
    for (const [key, v] of [["sensor_bead_1", t1], ["sensor_bead_2", t2]]) {
      heatColor(v / DRIVE, beadColor);
      parts[key]?.traverse((o) => { if (o.isMesh) o.material.emissive.copy(beadColor).multiplyScalar(0.8); });
    }
  }
  drawLive(simT);
  controls.update();
  renderer.render(scene, camera);
  labels.render(scene, camera);
  requestAnimationFrame(frame);
}

syncOutputs();
resize();
buildRod();
runSweep();
window.addEventListener("resize", () => runSweep());
requestAnimationFrame(frame);
