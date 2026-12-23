// The War Room world, generated from code: noise terrain (grass, dry grass, dirt, sand, rock by height, slope and
// use), a river with reeds and foam, worn roads with lamps and a truss bridge, a dirt track to the token fields,
// fortified base plateaus (retaining walls, reinforced perimeter, watchtowers, guarded gates), base dressing
// (motor pools, supply dumps, tents, fuel points, bunkers, comms), several tree species, rocks, grass, the two
// compute exchanges and drifting cloud shadows. Instanced or merged meshes keep it fast.
import * as THREE from "/static/vendor/three.module.min.js";
import { ARMOURY } from "/static/js/armoury.js";
import { VAULT } from "/static/js/supply.js";
import { ruinDistance } from "/static/js/ruins.js";
import { BARRACKS, MUSTER } from "/static/js/barracks.js";
import { TERRITORY } from "/static/js/territory.js";
import { frontDistance, laneDistance, layFront } from "/static/js/front.js";
import { WORKSHOP_PAD } from "/static/js/workshops.js";
import { conveyorDistance } from "/static/js/conveyor.js";
import { skywatchDistance } from "/static/js/skywatch.js";
import { wireDistance } from "/static/js/wire.js";
import { SERVICE_TRACKS, holdingDistance, yardDistance } from "/static/js/queues.js";
import { kit, gateDefence } from "/static/js/buildings.js";
import { VEHICLES, PAINT, lightsOff } from "/static/js/models.js";
import { BASE_SCALE } from "/static/js/bases.js";
import { ROAD_SCALE } from "/static/js/bays.js";

const { V, bx, pb, pcyl, vcMesh } = kit;
const RIVER_X = 4.5, WATERLINE = -.25;
// the harbour on the east bank south of the lab depot: a concrete quay (x0 = the quay wall at the water) with a
// container crane on rails across craneZ (legs at legX, +-legZ). harbour.js moves the ships, crane and trucks.
export const HARBOUR = { x0: 7.7, x1: 16.6, z0: 19.6, z1: 28.4, y: -0.1, craneZ: 23.4, legX: [8.0, 12.75], legZ: 1.1 };
const harbourDist = (x, z) => Math.hypot(Math.max(0, HARBOUR.x0 - x, x - HARBOUR.x1), Math.max(0, HARBOUR.z0 - z, z - HARBOUR.z1));

// --- value noise + fbm (deterministic) -------------------------------------------------------------------------
function hash(x, z) { const s = Math.sin(x * 127.1 + z * 311.7) * 43758.5453; return s - Math.floor(s); }
function vnoise(x, z) {
  const xi = Math.floor(x), zi = Math.floor(z), xf = x - xi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = zf * zf * (3 - 2 * zf);
  const a = hash(xi, zi), b = hash(xi + 1, zi), c = hash(xi, zi + 1), d = hash(xi + 1, zi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
export function fbm(x, z, oct = 5) { let f = 0, amp = 0.5, fr = 1; for (let i = 0; i < oct; i++) { f += amp * vnoise(x * fr, z * fr); fr *= 2; amp *= 0.5; } return f; }
const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

const mat = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.05, ...extra });
function inZone(zones, x, z, pad = 0) {
  for (const key in zones) {
    const q = zones[key];
    if (Math.abs(x - q.x) < q.w / 2 + pad && Math.abs(z - q.z) < q.d / 2 + pad) return true;
  }
  return false;
}

// --- canvas textures ------------------------------------------------------------------------------------------------
function canvasTex(w, h, draw) {
  const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
const lcg = (seed) => { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32); };
function speckle(x, w, h, n, rng, a) { for (let i = 0; i < n; i++) { const v = (rng() - 0.5) * 2 * a, s = 1 + rng() * 2; x.fillStyle = v > 0 ? `rgba(255,255,255,${v})` : `rgba(0,0,0,${-v})`; x.fillRect(rng() * w, rng() * h, s, s); } }
// soft blotches that wrap around the tile edges
function blotches(x, w, h, n, rng, a, rMin, rMax) {
  for (let i = 0; i < n; i++) { const cx = rng() * w, cy = rng() * h, r = rMin + rng() * (rMax - rMin), dark = rng() < 0.55, al = a * (0.4 + rng() * 0.6);
    for (const ox of [-w, 0, w]) for (const oy of [-h, 0, h]) { const g = x.createRadialGradient(cx + ox, cy + oy, 0, cx + ox, cy + oy, r);
      g.addColorStop(0, dark ? `rgba(0,0,0,${al})` : `rgba(255,255,255,${al})`); g.addColorStop(1, "rgba(0,0,0,0)"); x.fillStyle = g; x.fillRect(cx + ox - r, cy + oy - r, r * 2, r * 2); } }
}
// fine grain for the terrain: multiplies the vertex colours
const groundTex = () => canvasTex(256, 256, (x, w, h) => { const r = lcg(11); x.fillStyle = "#e6e6e6"; x.fillRect(0, 0, w, h); blotches(x, w, h, 40, r, 0.14, 14, 60); speckle(x, w, h, 9000, r, 0.16);
  for (let i = 0; i < 260; i++) { x.fillStyle = `rgba(40,34,24,${0.1 + r() * 0.2})`; x.beginPath(); x.arc(r() * w, r() * h, 0.6 + r() * 1.2, 0, 7); x.fill(); } });
// concrete: slabs with joints, stains, hairline cracks and patches (light, tinted by the material colour)
const concreteTex = (joints = true, seed = 3) => canvasTex(512, 512, (x, w, h) => { const r = lcg(seed); x.fillStyle = "#dcdcd6"; x.fillRect(0, 0, w, h);
  blotches(x, w, h, 26, r, 0.12, 30, 120); speckle(x, w, h, 16000, r, 0.1);
  if (joints) { for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) if (r() < 0.6) { x.fillStyle = `rgba(${r() < 0.5 ? "255,255,255" : "0,0,0"},${0.03 + r() * 0.05})`; x.fillRect(i * 256, j * 256, 256, 256); }
    x.strokeStyle = "rgba(20,20,18,.42)"; x.lineWidth = 2.5; for (const k of [0, 256]) { x.beginPath(); x.moveTo(k + 1, 0); x.lineTo(k + 1, h); x.moveTo(0, k + 1); x.lineTo(w, k + 1); x.stroke(); }
    x.strokeStyle = "rgba(255,255,255,.12)"; x.lineWidth = 1; for (const k of [0, 256]) { x.beginPath(); x.moveTo(k + 4, 0); x.lineTo(k + 4, h); x.moveTo(0, k + 4); x.lineTo(w, k + 4); x.stroke(); } }
  x.strokeStyle = "rgba(25,22,18,.4)"; x.lineWidth = 1;
  for (let i = 0; i < 7; i++) { let px = r() * w, py = r() * h, a = r() * 6.28; x.beginPath(); x.moveTo(px, py); for (let k = 0; k < 14; k++) { a += (r() - 0.5) * 1.1; px += Math.cos(a) * 9; py += Math.sin(a) * 9; x.lineTo(px, py); } x.stroke(); }
  for (let i = 0; i < 10; i++) { x.fillStyle = `rgba(30,24,16,${0.05 + r() * 0.08})`; x.beginPath(); x.ellipse(r() * w, r() * h, 8 + r() * 26, 5 + r() * 14, r() * 3, 0, 7); x.fill(); } });
// dirt track: two ruts on packed earth, soft transparent edges
const trackTex = () => { const t = canvasTex(64, 128, (x, w, h) => { const r = lcg(9); x.clearRect(0, 0, w, h);
  const g = x.createLinearGradient(0, 0, w, 0); g.addColorStop(0, "rgba(124,100,70,0)"); g.addColorStop(0.22, "rgba(124,100,70,.95)"); g.addColorStop(0.78, "rgba(124,100,70,.95)"); g.addColorStop(1, "rgba(124,100,70,0)"); x.fillStyle = g; x.fillRect(0, 0, w, h);
  for (const cx of [20, 44]) { const k = x.createLinearGradient(cx - 6, 0, cx + 6, 0); k.addColorStop(0, "rgba(70,54,38,0)"); k.addColorStop(0.5, "rgba(70,54,38,.7)"); k.addColorStop(1, "rgba(70,54,38,0)"); x.fillStyle = k; x.fillRect(cx - 6, 0, 12, h); }
  x.globalCompositeOperation = "source-atop"; speckle(x, w, h, 900, r, 0.14); }); return t; };
// tileable water normal map: long, low waves that repeat exactly across the tile. A steep or short wave turns its
// whole face to the sun at once and shows as a white speck, so tools/check_water.mjs limits both.
export function waterNormals(waves, slope, size = 128) {
  const c = document.createElement("canvas"); c.width = c.height = size; const x = c.getContext("2d"), img = x.createImageData(size, size);
  for (let j = 0; j < size; j++) for (let i = 0; i < size; i++) {
    let dx = 0, dy = 0;
    for (const [a, b, phase] of waves) {
      const k = Math.cos((i * a + j * b) / size * Math.PI * 2 + phase) / Math.hypot(a, b) / waves.length;
      dx += a * k; dy += b * k;
    }
    const n = new THREE.Vector3(-dx * slope, -dy * slope, 1).normalize(), k = (j * size + i) * 4;
    img.data[k] = (n.x * 0.5 + 0.5) * 255; img.data[k + 1] = (n.y * 0.5 + 0.5) * 255; img.data[k + 2] = (n.z * 0.5 + 0.5) * 255; img.data[k + 3] = 255;
  }
  x.putImageData(img, 0, 0); const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}
// [waves across the tile, waves along it, phase]
export const SWELL = { waves: [[1, 2, 0.5], [-1, 3, 1.7], [2, 3, 2.9], [-2, 5, 4.1], [3, 4, 0.3], [1, 6, 5.2]], slope: 0.55, repeat: [1, 20] };
export const CHOP = { waves: [[2, 3, 1.1], [-3, 4, 2.3], [1, 5, 0.7], [-2, 7, 3.9], [4, 5, 5.5]], slope: 0.4, repeat: [1.6, 26] };

// wind sway for instanced plants: bend grows with height above the root, phase by position, strength from the live wind
const sway = { uTime: { value: 0 }, uWind: { value: new THREE.Vector2(0.3, 0.1) } };
function addSway(material, amount, flutter = 0) {
  material.onBeforeCompile = (sh) => {
    sh.uniforms.uTime = sway.uTime; sh.uniforms.uWind = sway.uWind;
    sh.vertexShader = "uniform float uTime; uniform vec2 uWind;\n" + sh.vertexShader.replace("#include <begin_vertex>", `#include <begin_vertex>
      #ifdef USE_INSTANCING
        vec3 ip = vec3(instanceMatrix[3][0], instanceMatrix[3][1], instanceMatrix[3][2]);
      #else
        vec3 ip = vec3(0.0);
      #endif
      float bend = pow(max(0.0, position.y), 1.5) * ${amount.toFixed(3)};
      float gust = sin(uTime * 1.6 + ip.x * 0.35 + ip.z * 0.25) * 0.6 + sin(uTime * 3.7 + ip.x * 1.3) * 0.25 + 0.4;
      transformed.x += uWind.x * gust * bend; transformed.z += uWind.y * gust * bend;
      transformed.y += sin(uTime * 4.3 + position.x * 5.0 + position.z * 4.0 + ip.x) * ${flutter.toFixed(3)} * length(position.xz) * length(uWind);`);
  };
  material.customProgramCacheKey = () => "sway" + amount + "/" + flutter;
  return material;
}

// --- low-poly plant and rock geometry ------------------------------------------------------------------
const h3 = (x, y, z) => hash(Math.round(x * 31) + Math.round(y * 17) * 7.3, Math.round(z * 29) + Math.round(y * 13) * 3.1);
// push vertices in and out by a hash of their position, so the copies of a vertex on neighbouring faces stay together
function jitter(geo, amp, squashY = 1) { const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i), k = 1 + (h3(x, y, z) - 0.5) * 2 * amp; p.setXYZ(i, x * k, y * k * squashY, z * k); }
  return geo; }
const _a = new THREE.Color(), _b = new THREE.Color();
// colour by height (low..high), a little different per face
function shade(geo, low, high, vary = 0.1, rng = Math.random) {
  const g = geo.index ? geo.toNonIndexed() : geo, p = g.attributes.position, n = p.count, a = new Float32Array(n * 3); g.computeBoundingBox();
  const y0 = g.boundingBox.min.y, y1 = g.boundingBox.max.y || 1; _a.set(low); _b.set(high);
  for (let i = 0; i < n; i += 3) { const k = 1 + (rng() - 0.5) * 2 * vary, ym = (p.getY(i) + p.getY(Math.min(n - 1, i + 1)) + p.getY(Math.min(n - 1, i + 2))) / 3, t = (ym - y0) / (y1 - y0 || 1);
    for (let j = 0; j < 3 && i + j < n; j++) a.set([(_a.r + (_b.r - _a.r) * t) * k, (_a.g + (_b.g - _a.g) * t) * k, (_a.b + (_b.b - _a.b) * t) * k], (i + j) * 3); }
  g.setAttribute("color", new THREE.BufferAttribute(a, 3)); return g;
}
// For slim.js: grown things, and which of their faces nobody can see from above. The low
// sun's rays need no undersides either: a branch and a rock cast the same shadow with their tops.
const plant = (geo, below = -.85) => { geo.userData.plant = { below }; return geo; };
const at = (g, x, y, z) => { g.translate(x, y, z); return g; };

// one leaf / frond: a bent, tapering strip folded along its midrib. Built along +x, then turned and placed.
function frond(len, width, rise, droop, n = 5) {
  const pos = [], rib = [], L = [], R = [];
  for (let i = 0; i <= n; i++) { const t = i / n, x = len * t, y = rise * Math.sin(t * Math.PI * 0.55) - droop * t * t, w = width * Math.sin(Math.PI * Math.min(1, t * 0.9 + 0.1)) * (1 - t * 0.35);
    rib.push([x, y, 0]); L.push([x, y - w * 0.3, w / 2]); R.push([x, y - w * 0.3, -w / 2]); }
  const tri = (a, b, c) => pos.push(...a, ...b, ...c);
  for (let i = 0; i < n; i++) { tri(rib[i], L[i], L[i + 1]); tri(rib[i], L[i + 1], rib[i + 1]); tri(rib[i], rib[i + 1], R[i + 1]); tri(rib[i], R[i + 1], R[i]); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(new Float32Array((pos.length / 3) * 2), 2)); g.computeVertexNormals(); return g;
}
function shrubGeo(rng) {   // broad upright leaves from the ground (banana / ginger like)
  const P = []; for (let i = 0; i < 7; i++) { const f = frond(0.75 + rng() * 0.35, 0.3, 0.75 + rng() * 0.25, 0.25 + rng() * 0.2, 4); f.rotateY((i / 7) * Math.PI * 2 + rng() * 0.5);
    P.push(shade(f, 0x2c5226, i % 2 ? 0x6a9a40 : 0x558536, 0.12, rng)); }
  return kit.merge(P);
}
function bushGeo(rng) { const P = [[0, 0.24, 0, 0.36], [0.26, 0.2, 0.1, 0.27], [-0.2, 0.18, -0.16, 0.25]].map(([x, y, z, r], i) => { const b = jitter(new THREE.IcosahedronGeometry(r, i ? 0 : 1), 0.2, 0.8); b.rotateY(i * 2);
  return shade(at(b, x, y, z), 0x2c4a24, 0x5f8a3c, 0.14, rng); }); return kit.merge(P); }
function bladesGeo(rng, n, hMin, hMax, spread, heads = 0) {   // a clump of grass blades (or reeds with seed heads)
  const pos = [], col = [], lo = new THREE.Color(0x4a6030), hi = new THREE.Color(0x9aa85a);
  for (let i = 0; i < n; i++) { const a = rng() * 6.28, r = rng() * spread, x = Math.cos(a) * r, z = Math.sin(a) * r, h = hMin + rng() * (hMax - hMin), w = 0.035 + h * 0.05, d = rng() * 6.28, lx = Math.cos(d) * h * 0.3, lz = Math.sin(d) * h * 0.3, wx = -Math.sin(d) * w, wz = Math.cos(d) * w;
    pos.push(x - wx, 0, z - wz, x + wx, 0, z + wz, x + lx, h, z + lz); const k = 0.85 + rng() * 0.3; col.push(lo.r * k, lo.g * k, lo.b * k, lo.r * k, lo.g * k, lo.b * k, hi.r * k, hi.g * k, hi.b * k); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(new Float32Array(pos.length).map((_, i) => (i % 3 === 1 ? 1 : 0)), 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(new Float32Array((pos.length / 3) * 2), 2));
  if (!heads) return g;
  const P = [g]; for (let i = 0; i < heads; i++) { const x = (rng() - 0.5) * spread, z = (rng() - 0.5) * spread, h = hMax * (0.8 + rng() * 0.3); P.push(pcyl(0.012, 0.012, h, x, h / 2, z, 0x6a7a40, 3), pcyl(0.035, 0.035, 0.16, x, h, z, 0x5a4026, 4)); }
  return kit.merge(P);
}
function rockGeo(seed) { const g = jitter(new THREE.IcosahedronGeometry(0.5, 1), 0.11 + seed * 0.02, 0.78); g.scale(1 + seed * 0.12, 1, 1 - seed * 0.06); g.rotateY(seed * 2.1); return shade(g, 0x5a554e, 0x8c857a, 0.1, lcg(seed + 3)); }
// --- gates, ramps and the road network: nothing walks through a wall ---------------------------------------
// each base has one gate where its road arrives; a ramp runs from the gate down to the road (RAMP long)
const RAMP = 2.4, GW = 1.8;
const GATES = { core: { side: "+z", at: -15.5 }, yard: { side: "-z", at: -6 }, edge: { side: "+z", at: 14 }, lab: { side: "-z", at: 14 },
  north1: { side: "+z", at: 56 }, south1: { side: "-z", at: 56 }, north2: { side: "+z", at: 84 }, south2: { side: "-z", at: 84 } };
const sideDir = (side) => ({ "+z": [0, 1], "-z": [0, -1], "+x": [1, 0], "-x": [-1, 0] }[side]);
function gateLine(gate, z) { const [dx, dz] = sideDir(gate.side); return dx ? [z.x + dx * z.w / 2, gate.at] : [gate.at, z.z + dz * z.d / 2]; }
function gateOut(gate, z) { const [gx, gz] = gateLine(gate, z), [dx, dz] = sideDir(gate.side); return [gx + dx * RAMP, gz + dz * RAMP]; }
function gateIn(gate, z) { const [gx, gz] = gateLine(gate, z), [dx, dz] = sideDir(gate.side); return [gx - dx * 1.4, gz - dz * 1.4]; }
// outside junctions along the roads and over the bridge; edges are straight runs that stay off the plateaus.
// FIELD is the end of the dirt track at the token fields.
const NODES = { WEST: [-27, 3], CW: [-15.5, 3], YJ: [-6, 3], R1: [-6, -2], B0: [-0.5, -2], B1: [9.5, -2], L0: [10.7, -2], TURN: [10.7, 5.6], E1: [14, -2], L1: [9.2, 5.6], HARB: [9.2, 19.4], FIELD: [-27, 16.5], F1: [56, -2], F2: [84, -2], BAR: [MUSTER.x, -2] };
// One bit per road junction. Compute once when planning the route, before
// a through vehicle drops the straight-ahead points or a driver starts moving.
const junctions = Object.values(NODES);
// A local deployment crosses the motor lift without reaching an outside
// junction. Reserve just that compound's lift, leaving other roads open.
const liftBits = Object.fromEntries(Object.keys(GATES).map((zone, i) => [zone, 1 << (junctions.length + i)]));
export const LIFT_MASK = Object.values(liftBits).reduce((mask, bit) => mask | bit, 0);
export function roadMask(path, liftZone) {
  let mask = liftBits[liftZone] ?? 0;
  for (const point of path) {
    for (let i = 0; i < junctions.length; i++) {
      const node = junctions[i];
      if (point.x === node[0] && point.z === node[1]) mask |= 1 << i;
    }
  }
  return mask;
}
export const BRIDGE_MASK = (1 << junctions.indexOf(NODES.B0)) | (1 << junctions.indexOf(NODES.B1));
// Anything that needs the main road to itself: patrols pull up either side.
export const ROAD_MASK = BRIDGE_MASK | (1 << junctions.indexOf(NODES.BAR));
export const EAST_JUNCTION_X = NODES.E1[0];
// The furthest east a reserved route reaches, for holding oncoming traffic.
export function eastReach(mask) {
  let x = mask & BRIDGE_MASK ? EAST_JUNCTION_X : undefined;
  for (const node of [NODES.BAR, NODES.F1, NODES.F2]) if (mask & (1 << junctions.indexOf(node))) x = node[0];
  return x;
}
const gatesOf = zones => Object.entries(GATES).filter(([key]) => zones[key]);
export const TRACK_JUNCTION_X = NODES.WEST[0];
// Centre of a Bison stopped on the dirt track, clear of both patrol lanes.
export const TRACK_CLEAR_Z = NODES.WEST[1] + 4;
const EDGES = [["CW", "WEST"], ["CW", "YJ"], ["YJ", "R1"], ["R1", "B0"], ["B0", "B1"], ["B1", "L0"], ["L0", "E1"], ["L0", "TURN"], ["TURN", "L1"], ["L1", "HARB"], ["WEST", "FIELD"],
  ["gate:core", "CW"], ["gate:yard", "YJ"], ["gate:edge", "E1"], ["gate:lab", "TURN"],
  ["E1", "BAR"], ["BAR", "F1"], ["F1", "F2"], ["gate:north1", "F1"], ["gate:south1", "F1"], ["gate:north2", "F2"], ["gate:south2", "F2"]];
// Bridge and road heights in world coordinates. The east T-junction stays flat
// so the longest truck can clear the rails before turning toward the harbour.
export function bridgeRise(x, z) {
  if (x < -2.4 || x > 14 || z < -3.6 || z > 1.3) return 0;
  // Crossfall at the east gate. The inside shoulder lands on a sloping
  // bridge approach and must return to level at the foot of the ramp.
  if (z < -3.1 && x >= 13.1) return .32 * (1 - sstep(11.8, 14, x)) * sstep(-3.6, -3.1, z);
  if (z < -3.25) return 0;
  if (z > -.9 && x >= 9.5 && x <= 11.9) return .32 * (1 - sstep(-.9, 1.3, z));
  if (z > -.75) return 0;
  return .32 * (1 - sstep(0, 2.2, Math.max(-.2 - x, x - 11.8)));
}
// roads [x, z, w, d, bridge approach] stay off the plateaus (their cliffs reach 0.6 past the base edge)
const ROADS = [[-6, 2, 2.2, 8], [-3.6, -2, 6.8, 2.2, true], [12.35, -2, 6.3, 2.2, true], [10.7, 2.65, 2.2, 7.1, true], [-15.5, .275, 2.2, 9.05], [11.6, 5.6, 4.8, 1.6], [14, -3.35, 1.8, 1.2], [-15.95, 3, 22.1, 2.2], [9.2, 12.7, 2.2, 14.6],
  [67.75, -2, 104.5, 2.2], [-73.5, 3, 93, 2.2]];   // the main road runs on off the map both ways: traffic comes and goes there
const FIELDS = { claude: new THREE.Vector3(-32, 0, 21.5), local: new THREE.Vector3(-26, 0, 26) };
const FIELD_PAD = { x: -29.5, z: 23.4, r: 9.2 };
const TRACKS = [[[-27, 3], [-27, 16.5], [-30.4, 19.9]], [[-27, 16.5], [-26.3, 23.4]], ...SERVICE_TRACKS];   // dirt track: road end -> FIELD -> each field
export const HELIPAD = [-.8, -8.5];
const padClearance = (x, z) => Math.hypot(x - HELIPAD[0], z - HELIPAD[1]);
const segDist = (px, pz, ax, az, bx2, bz) => { const dx = bx2 - ax, dz = bz - az, t = Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / (dx * dx + dz * dz || 1))); return Math.hypot(px - ax - dx * t, pz - az - dz * t); };
// Queried by every mobile rig. Avoid allocating a reduce callback per
// height lookup and a destructuring iterator per road segment.
function roadDist(x, z) {
  let best = harbourDist(x, z);  // The quay counts as paved.
  for (let i = 0; i < ROADS.length && best > 0; i++) {
    const r = ROADS[i];
    const dx = Math.max(0, Math.abs(x-r[0]) - r[2]/2);
    const dz = Math.max(0, Math.abs(z-r[1]) - r[3]/2);
    if (dx < best && dz < best) best = Math.min(best, Math.hypot(dx,dz));
  }
  return best;
}
function trackDist(x, z) {
  let best = 99;
  for (let j = 0; j < TRACKS.length; j++) {
    const tr = TRACKS[j];
    for (let i = 1; i < tr.length; i++)
      best = Math.min(best, segDist(x, z, tr[i-1][0], tr[i-1][1], tr[i][0], tr[i][1]));
  }
  return best;
}
// how much the ground here is levelled for a road, the track, the fields or the helipad (0..1)
// Keep the generator feet, rail sleepers and far loading fork clear of trees.
const stationDistance = (x,z) => Math.max(Math.abs(x + 39) - 4.65, Math.abs(z - 21.5) - 2);
const territoryDist = (x, z) => Math.max(Math.abs(x - TERRITORY.x) - TERRITORY.w / 2, Math.abs(z - TERRITORY.z) - TERRITORY.d / 2);
const armouryDist = (x, z) => Math.max(Math.abs(x - ARMOURY.x) - 2.75, Math.abs(z - ARMOURY.z) - 1.95);
const levelled = (x, z) => Math.max(1 - sstep(.7, 6.5, holdingDistance(x, z)), 1 - sstep(1.25, 3.2, stationDistance(x,z)), 1 - sstep(1.22, 2.62, armouryDist(x, z)),
  1 - sstep(.9, 2.8, territoryDist(x, z)),
  1 - sstep(3.55, 5.1, Math.hypot(x - VAULT.x, z - VAULT.z)),
  1 - sstep(1.25, 3, ruinDistance(x, z)), 1 - sstep(.7, 2.4, padDist(x, z)), 1 - sstep(0.4, 2.4, roadDist(x, z)), 1 - sstep(1.0, 2.8, trackDist(x, z)), 1 - sstep(FIELD_PAD.r, FIELD_PAD.r + 4.5, Math.hypot(x - FIELD_PAD.x, z - FIELD_PAD.z)), 1 - sstep(2, 3.6, padClearance(x, z)));
const padDist = (x, z) => Math.min(yardDistance(x, z), conveyorDistance(x, z), skywatchDistance(x, z), wireDistance(x, z),
  Math.max(Math.abs(x - WORKSHOP_PAD.x) - 5, Math.abs(z - WORKSHOP_PAD.z) - 3),
  Math.max(Math.abs(x - BARRACKS.x) - BARRACKS.w / 2, Math.abs(z - BARRACKS.z) - BARRACKS.d / 2),
);

const CONC_D = 0x74746c;
const SUPPORT = {
  bunker: ["Shield bunker", "jeep", PAINT.oliveD],
  comms: ["Relay post"],
  tents: ["Field shelters"],
  supply: ["Supply yard", "truck-crates", PAINT.sandD],
  fuel: ["Fuel depot", "truck-fuel", PAINT.greyD],
};
// Supply kits occupy spare plots only. Moving a project can reclaim the land.
const DRESS = {core: ["motorpool","supply"], edge: ["bunker","comms"], yard: ["tents","motorpool"], lab: ["fuel","supply"],
  forward: ["bunker","tents","fuel","supply"]};

// The bridge abutments finish at z -3.6 and -.4. Each course has its own
// bank width and runs along local Z. Its low, wet edge faces the channel.
function crossingBanks(scene, source, pavement, low) {
  const courses = [
    // mesh, x, first z, last z, width scale, height scale
    ["Slate", .45, -5.51, -3.73, 1.48, 1.08],
    ["Gneiss", .39, -.27, 1.26, 1.32, 1.15],
    ["Shale", .53, 1.30, 2.62, 1.46, .94],
    ["Slate", .41, 2.66, 4.41, 1.28, 1.06],
    ["Gneiss", .27, 4.45, 5.96, 1.21, .83],
    ["Shale", 8.51, -5.19, -3.71, 1.52, 1.13],
    ["Slate", 8.48, -.28, 1.49, 1.45, 1.01],
    ["Gneiss", 8.59, 1.53, 3.02, 1.24, .84],
    ["Shale", 8.38, 3.06, 4.57, 1.18, .95],
  ];
  // Independent seed so adding shoreline detail never shifts a tree or lamp.
  const rng = lcg(462), placements = { Slate: [], Gneiss: [], Shale: [], Rush: [] };
  const batch = name => {
    const { geometry, material } = source.getObjectByName(name);
    const instances = new THREE.InstancedMesh(geometry, material, placements[name].length);
    instances.name = name;
    placements[name].forEach((matrix, i) => instances.setMatrixAt(i, matrix));
    instances.receiveShadow = true;
    instances.castShadow = !low && name !== "Rush";
    scene.add(instances);
    return material;
  };
  for (const [name, x, start, end, width, height] of courses) {
    const side = x < RIVER_X ? 1 : -1;
    const slope = new THREE.Matrix4().makeRotationY(side === 1 ? 0 : Math.PI);
    slope.scale(new THREE.Vector3(width, height, (end-start)/1.4));
    placements[name].push(slope.setPosition(x, WATERLINE, (start+end)/2));
    const count = 2 + Math.floor(rng()*3);
    for (let j = 0; j < count; j++) {
      const z = start + .35 + (j+rng()) * (end-start-.7)/count;
      const offset = .68*rng() - .33;
      const size = .67 + rng()*.39;
      const clump = new THREE.Matrix4().makeRotationY(rng()*2*Math.PI);
      clump.scale(new THREE.Vector3(size, size, size));
      placements.Rush.push(clump.setPosition(x + side*offset*width, WATERLINE+.12-offset*.26, z));
    }
  }
  pavement.push(batch("Slate"));  // The three stone batches share their rain response.
  batch("Gneiss");
  batch("Shale");
  addSway(batch("Rush"), .13, .015);
  const staff = source.getObjectByName("Rescue").clone();
  staff.position.set(1.56, WATERLINE, .48);
  staff.rotation.y = .44;
  scene.add(staff);
}

// Three mechanical presets for the real radio channels. Standby is fixed.
// Use simulation time so pausing the map also pauses the slew and lamp timer.
function fieldRelay(group, site) {
  const yaw = site.getObjectByName("Azimuth"), pitch = site.getObjectByName("Elevation");
  let lamps;
  site.traverse(obj => {
    if (obj.material?.name !== "On air") return;
    lamps ??= obj.material.clone();
    obj.material = lamps;
    obj.castShadow = false;
  });
  lamps.color.setHex(0x293637);
  let left = 0, heading = .26, tilt = -.28;
  function park() {
    left = 0;
    lamps.emissiveIntensity = 0;
    yaw.rotation.y = heading = .26;
    pitch.rotation.x = tilt = -.28;
  }
  park();
  return {
    transmit(who, seconds) {
      if (!group.visible || !Number.isFinite(seconds) || seconds <= 0) return false;
      switch (who) {
        case "ROOK": heading = .84; tilt = -.45; lamps.emissive.setHex(0xffb73c); break;
        case "VERA": heading = -.29; tilt = -.61; lamps.emissive.setHex(0x5fe3cf); break;
        case "MACHINE": heading = -.54; tilt = -.16; lamps.emissive.setHex(0xfda5c1); break;
        default: return false;
      }
      left = seconds;
      lamps.emissiveIntensity = 2.8;
      return true;
    },
    stop() { if (left > 0) { left = 0; lamps.emissiveIntensity = 0; heading = .26; tilt = -.28; } },
    vacate() { if (!group.visible) park(); },
    update(dt) {
      if (!group.visible || dt <= 0) return;
      if (left > 0 && (left -= dt) <= 1e-8) {
        left = 0;
        heading = .26;
        tilt = -.28;
        lamps.emissiveIntensity = 0;
      }
      yaw.rotation.y = THREE.MathUtils.damp(yaw.rotation.y, heading, 3.6, dt);
      pitch.rotation.x = THREE.MathUtils.damp(pitch.rotation.x, tilt, 4.2, dt);
    },
  };
}

export function buildWorld(scene, zones, { low = false, models = {}, bridge, checkpoint, watchtower, fir, perimeter } = {}) {
  const rng = lcg(12345), Q = low ? 0.55 : 1;
  const pavement = [];  // Road, concrete and quay surfaces that collect rain.

  const plateaus = Object.values(zones);
  // terrain: hills away from bases and river, flattened near them and levelled under roads, the track and the fields
  const W = 240, D = 200, geo = new THREE.PlaneGeometry(W, D, 220, 180); geo.rotateX(-Math.PI / 2);
  const pos = geo.attributes.position, colors = new Float32Array(pos.count * 3);
  const C = (h) => new THREE.Color(h), grass = C(0x5c7440), lush = C(0x496a35), dry = C(0x8f8850), straw = C(0xa59a5c), sand = C(0xc2ac7a), wet = C(0x8f7e5a),
    rock = C(0x7a736a), dirt = C(0x7d6446), mud = C(0x5c4a36), floor = C(0x43552f), stain = C(0x3b332c), c = new THREE.Color();
  const bank = (z) => (Math.abs(z + 2) < 4 ? 0 : (fbm(z * 0.13 + 4, 1.7, 3) - 0.45) * 1.5);      // the water's edge wanders a little (not at the bridge)
  const natural = (x, z) => {
    const river = Math.abs(x - RIVER_X), base = inZone(zones, x, z, 3) ? 0 : 1;
    let h = (fbm(x * 0.045, z * 0.045) - 0.45) * 7 + fbm(x * 0.2, z * 0.2, 3) * 0.6;
    h *= Math.min(1, Math.max(0, (river - 3.5 - bank(z)) / 8)) * base + (1 - base) * 0.05;
    return Math.max(h, -0.6);
  };
  const height = (x, z) => { const k = levelled(x, z), h = natural(x, z); return k > 0 && Math.abs(x - RIVER_X) > 3.3 ? h + (0.2 - h) * k : h; };
  const forest = (x, z) => fbm(x * 0.06 + 3, z * 0.06);
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), z = pos.getZ(i), h = height(x, z); pos.setY(i, h - 0.35);
    const river = Math.abs(x - RIVER_X) - bank(z), n = fbm(x * 0.12 + 7, z * 0.12, 3), n2 = fbm(x * 0.035 + 20, z * 0.035 + 9, 3), slope = Math.hypot(height(x + 0.6, z) - h, height(x, z + 0.6) - h) / 0.6;
    if (river < 3.9) c.copy(wet).lerp(sand, sstep(3.2, 3.9, river));
    else {
      c.copy(grass).lerp(lush, sstep(0.42, 0.6, n2)).lerp(dry, sstep(0.45, 0.75, n) * 0.85).lerp(straw, sstep(0.62, 0.8, fbm(x * 0.07 + 40, z * 0.07, 3)) * 0.6);
      c.lerp(floor, sstep(0.46, 0.56, forest(x, z)) * 0.55);                                   // darker under the woods
      c.lerp(dirt, Math.min(1, fbm(x * 0.3, z * 0.3, 2) * 0.22 + sstep(0.35, 0.8, slope) * 0.7));   // bare earth on slopes
      c.lerp(rock, sstep(2.4, 3.3, h + n) * 0.9);
      c.lerp(sand, (1 - sstep(3.9, 6.5, river)) * 0.8);
      const rd = roadDist(x, z), td = trackDist(x, z), fd = Math.hypot(x - FIELD_PAD.x, z - FIELD_PAD.z);
      c.lerp(dirt, (1 - sstep(0.0, 2.8, rd + (n - 0.5) * 2.2)) * 0.62).lerp(mud, (1 - sstep(0.0, 1.5, td)) * 0.6);   // ragged, worn shoulders
      c.lerp(dirt, (1 - sstep(FIELD_PAD.r - 3, FIELD_PAD.r + 2.5, fd)) * 0.85).lerp(stain, (1 - sstep(2, FIELD_PAD.r - 1, fd)) * 0.5);
      c.lerp(stain, .45 * (1 - sstep(-.7, 1.8, ruinDistance(x, z) + n)));
      c.lerp(mud, .95 * (1 - sstep(3, 9.5, frontDistance(x, z) + (n - .5) * 5)));                  // churned ground on the old front line
      if (inZone(zones, x, z, 2.2)) c.lerp(dirt, 0.5);                                         // trampled ground around the walls
    }
    colors.set([c.r, c.g, c.b], i * 3);
  }
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3)); geo.computeVertexNormals();
  const gTex = groundTex(); gTex.repeat.set(W / 7, D / 7);
  // Share the vertex attributes, including normals across seams. Give each
  // tile its own indices and tight bounds so Three can cull distant hills.
  const groundM = new THREE.MeshStandardMaterial({ name: "Terrain", vertexColors: true, map: gTex, roughness: .96 });
  const { widthSegments: nx, heightSegments: nz } = geo.parameters;
  const tile = 20, corner = new THREE.Vector3();
  for (let z = 0; z < nz; z += tile) for (let x = 0; x < nx; x += tile) {
    const patch = new THREE.BufferGeometry(), bounds = new THREE.Box3();
    for (const [name, attr] of Object.entries(geo.attributes)) patch.setAttribute(name, attr);
    const endX = Math.min(nx, x + tile), endZ = Math.min(nz, z + tile);
    const indices = [];
    for (let j = z; j <= endZ; j++) {
      for (let i = x; i <= endX; i++) bounds.expandByPoint(corner.fromBufferAttribute(pos, j * (nx + 1) + i));
      if (j < endZ) indices.push(...geo.index.array.subarray(6 * (j * nx + x), 6 * (j * nx + endX)));
    }
    patch.setIndex(indices);
    patch.boundingBox = bounds;
    patch.boundingSphere = bounds.getBoundingSphere(new THREE.Sphere());
    const ground = new THREE.Mesh(patch, groundM);
    ground.receiveShadow = true; scene.add(ground);
  }

  // river: wide, waving, with foam lines
  const riverGeo = new THREE.PlaneGeometry(9.6, 240, 1, 1); riverGeo.rotateX(-Math.PI / 2);
  const nA = waterNormals(SWELL.waves, SWELL.slope), nB = waterNormals(CHOP.waves, CHOP.slope); nA.repeat.set(...SWELL.repeat); nB.repeat.set(...CHOP.repeat);
  const riverM = new THREE.MeshStandardMaterial({ name: "Water", color: 0x1d4c57, roughness: 0.43, metalness: 0, transparent: true, opacity: 0.93,
    emissive: 0x062431, normalMap: nA, normalScale: new THREE.Vector2(1.4, 1.4) });
  // Two swells cross and slide over each other. One soft highlight, without the mirror coat that made it sparkle.
  const second = { value: new THREE.Vector4() };
  riverM.userData.chop = nB;
  riverM.onBeforeCompile = (sh) => {
    THREE.MeshStandardMaterial.prototype.onBeforeCompile.call(riverM, sh);   // the river's finish (realism.js)
    sh.uniforms.chopMap = { value: nB }; sh.uniforms.second = second;
    sh.fragmentShader = "uniform sampler2D chopMap; uniform vec4 second;\n" + sh.fragmentShader
      .replace("#include <color_fragment>", `#include <color_fragment>
        vec3 swell = texture2D(normalMap, vNormalMapUv).xyz + texture2D(chopMap, vNormalMapUv * second.xy + second.zw).xyz - 1.0;
        diffuseColor.rgb *= 1.0 + 2.2 * swell.y;`)
      .replace("#include <normal_fragment_maps>", "normal = normalize(tbn * vec3(swell.xy * normalScale, swell.z));");
  };
  const river = new THREE.Mesh(riverGeo, riverM); river.position.set(RIVER_X, WATERLINE, 0); river.receiveShadow = true; scene.add(river);
  // foam along both banks: a soft broken line that drifts with the current
  const foamTex = (() => { const cv = document.createElement("canvas"); cv.width = 64; cv.height = 256; const x = cv.getContext("2d");
    for (let i = 0; i < 220; i++) { x.fillStyle = `rgba(255,255,255,${0.2 + rng() * 0.5})`; x.beginPath(); x.ellipse(8 + rng() * 48 * rng(), rng() * 256, 1 + rng() * 4, 2 + rng() * 6, 0, 0, 7); x.fill(); }
    const t = new THREE.CanvasTexture(cv); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(1, 30); return t; })();
  [-1, 1].forEach((side) => { const f = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 240), new THREE.MeshBasicMaterial({ map: foamTex, transparent: true, opacity: 0.5, depthWrite: false }));
    f.rotation.x = -Math.PI / 2; if (side > 0) f.rotation.z = Math.PI; f.position.set(RIVER_X + side * 3.25, -0.235, 0); scene.add(f); });

  // The Blender kit owns the road footprint, paint and trench drains. Only
  // the grade depends on map height. Bend the shared templates once at load.
  const highway = models.asphalt?.scene.getObjectByName("Carriageway");
  const grade = models.asphalt?.scene.getObjectByName("Grade");
  function pave(template, rise) {
    const geo = template.geometry.clone(), p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const y = p.getY(i);
      // The edge skirt remains buried when its top climbs onto the bridge.
      if (y >= 0) p.setY(i, y + rise(p.getX(i), p.getZ(i)));
    }
    geo.computeVertexNormals();
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    const surface = new THREE.Mesh(geo, template.material);
    surface.name = template.name;
    surface.position.y = -.12;
    surface.receiveShadow = true;
    return surface;
  }
  if (highway) {
    if (highway.material.map) highway.material.map.anisotropy = 4;
    pavement.push(highway.material);  // The four ramps share the wet finish.
    scene.add(pave(highway, bridgeRise));
  }
  const ramps = gatesOf(zones).map(([key, g]) => {
    const q2 = zones[key], [gx, gz] = gateLine(g, q2), [dx, dz] = sideDir(g.side);
    return { q2, gx, gz, dx, dz };
  });
  const lampPos = [];
  const clearOfRamps = ([x,z]) => ramps.every(({gx,gz,dx,dz}) =>
    segDist(x,z,gx,gz,gx+dx*RAMP,gz+dz*RAMP) > GW/2 + .2);
  ROADS.forEach(([x, z, w, d, approach], i) => {
    // A gate spur runs along the ramp even when it is wider than long.
    // Place the first light on flat asphalt, beyond the foot of the ramp.
    const gate = ramps.find(r => r.gx === x && r.dz && Math.abs(z-r.gz) <= d/2 + RAMP);
    const along = !!gate || d > w, len = along ? d : w;
    const short = gate && len < 2;
    for (let slot = short ? 0 : -len / 2 + 1; slot < len / 2; slot += 4.4) {
      const k = gate && (short || (z+slot-gate.gz)*gate.dz < RAMP)
        ? gate.gz + gate.dz*(RAMP+.1) - z : slot;
      if (approach && bridgeRise(along ? x : x + k, along ? z + k : z) > 0) continue;
      if (Math.abs(along ? x : x + k) > 34) continue;   // lamps only near the bases, not along the long run-outs
      const a = [x + (along ? w / 2 + 0.4 : k), z + (along ? k : d / 2 + 0.4)], b = [x - (along ? w / 2 + 0.4 : -k), z - (along ? -k : d / 2 + 0.4)];
      const ok = (p) => clearOfRamps(p) && padDist(p[0], p[1]) > .5 && !inZone(zones, p[0], p[1], 0.9) && Math.abs(p[0] - RIVER_X) > 4.4 && harbourDist(p[0], p[1]) > 0.8 && ROADS.every(([rx, rz, rw, rd], j) => j === i || Math.abs(p[0] - rx) > rw / 2 + 0.2 || Math.abs(p[1] - rz) > rd / 2 + 0.2);
      // The third value turns the arm towards the road.
      if (short && ok(b)) lampPos.push([...b, 0]);
      else if (ok(a)) lampPos.push([...a, along ? Math.PI : Math.PI / 2]);
      else if (ok(b)) lampPos.push([...b, along ? 0 : -Math.PI / 2]);
    }
  });
  // dirt track to the fields: a ribbon over the levelled ground
  { const tt = trackTex(), P = [];
    for (const tr of TRACKS) for (let i = 1; i < tr.length; i++) { const [ax, az] = tr[i - 1], [bx2, bz] = tr[i], len = Math.hypot(bx2 - ax, bz - az), g = new THREE.PlaneGeometry(2.2, len + 1.2, 1, Math.ceil(len / 2)); g.rotateX(-Math.PI / 2);
      const uv = g.attributes.uv; for (let k = 0; k < uv.count; k++) uv.setY(k, uv.getY(k) * (len / 4)); g.rotateY(Math.atan2(bx2 - ax, bz - az)); g.translate((ax + bx2) / 2, -0.135, (az + bz) / 2); P.push(g); }
    const track = new THREE.Mesh(kit.merge(P), new THREE.MeshStandardMaterial({ map: tt, transparent: true, roughness: 1, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })); track.receiveShadow = true; scene.add(track); }

  if (bridge) {
    bridge.scene.position.set(RIVER_X, .05, -2);
    scene.add(bridge.scene);
    if (models.riprap) crossingBanks(scene, models.riprap.scene, pavement, low);
  }

  // street lamps: pole, arm and head in one instanced mesh, the lit lens in another; pools of light on the ground at night
  const bulbM = new THREE.MeshStandardMaterial({ color: 0x3a3320, emissive: 0xffd58a, emissiveIntensity: 2 });
  const windowM = new THREE.MeshStandardMaterial({ color: 0x2e3438, emissive: 0xffd9a0, emissiveIntensity: 0 });   // lit windows: softer than lamps
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), sv = new THREE.Vector3(), pv = new THREE.Vector3(), eul = new THREE.Euler();
  const mast = models.streetlight?.scene.getObjectByName("Mast");
  const lens = models.streetlight?.scene.getObjectByName("Lens");
  if (mast && lens) {
    const poles = new THREE.InstancedMesh(mast.geometry, mast.material, lampPos.length);
    const bulbs = new THREE.InstancedMesh(lens.geometry, bulbM, lampPos.length);
    lens.updateMatrix();
    lampPos.forEach(([x, z, ry], i) => {
      q.setFromEuler(eul.set(0, ry, 0));
      poles.setMatrixAt(i, m4.compose(pv.set(x, -.15, z), q, sv.set(1, 1, 1)));
      bulbs.setMatrixAt(i, m4.multiply(lens.matrix));
    });
    poles.castShadow = true;
    scene.add(poles, bulbs);
  } else lampPos.length = 0;  // No floating halo or light pool if the asset failed to load.
  const glowTex = (() => { const cv = document.createElement("canvas"); cv.width = cv.height = 64; const x = cv.getContext("2d"); const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, "rgba(255,213,138,.55)"); g.addColorStop(0.4, "rgba(255,213,138,.2)"); g.addColorStop(1, "rgba(255,213,138,0)"); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(cv); })();
  const glowM = (opacity) => new THREE.MeshBasicMaterial({ map: glowTex, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending, fog: false });
  const poolGeo = new THREE.PlaneGeometry(3.4, 3.4); poolGeo.rotateX(-Math.PI / 2);
  const pool = new THREE.InstancedMesh(poolGeo, glowM(1), lampPos.length);
  lampPos.forEach(([x, z, ry], i) => pool.setMatrixAt(i, m4.makeTranslation(x + Math.cos(ry) * 0.6, -0.1, z - Math.sin(ry) * 0.6)));
  scene.add(pool);
  // halos in mist: quads that face the (fixed) camera, around every lamp head
  const haloGeo = new THREE.PlaneGeometry(1, 1); haloGeo.lookAt(new THREE.Vector3(1, 1, 1));
  const haloPts = lampPos.map(([x, z, ry]) => [x + Math.cos(ry) * 0.56, 2.3, z - Math.sin(ry) * 0.56, 2.4]);

  // base plateaus: rock footing, concrete retaining wall, slab top, reinforced perimeter, watchtowers, gate
  const slabTex = concreteTex(true, 3), earthTex = concreteTex(false, 8), wallTex = concreteTex(true, 5);
  let radio;
  const footRocks = [], dressing = {}, motorPools = [], supportSites = [], defences = {}, circuits = {};
  const PARKED = ROAD_SCALE / (.87 * BASE_SCALE);   // road size on a vacant lot, see setLots
  const park = (group, kind, x, y, z, ry, color) => { const v = VEHICLES[kind](0xb9b69a, { models, color }); v.root.position.set(x, y, z); v.root.rotation.y = ry; v.root.scale.setScalar(PARKED); lightsOff(v.root); group.add(v.root); };
  for (const [key, z] of Object.entries(zones)) {
    const circuit = circuits[key] = bulbM.clone();   // a compound can lose its lamps in an outage (outage.js)
    const g = new THREE.Group(); g.position.set(z.x, 0, z.z); const top = z.h - 0.2, gate = GATES[key], P = [], lamps = [];
    const hh = z.h / 3;
    for (let i = 0; i < 2; i++) { const inset = i * 0.35; P.push(shade(at(new THREE.BoxGeometry(z.w + 1.2 - inset, hh, z.d + 1.2 - inset, 10, 1, 8), 0, -0.3 + hh * (i + 0.5), 0), i ? 0x625a50 : 0x544c44, i ? 0x6e665a : 0x625a50, 0.1, rng)); }
    const tex = (src, rx, ry) => { const t = src.clone(); t.needsUpdate = true; t.repeat.set(rx, ry); return t; };
    const rh = hh + 0.1, retaining = new THREE.BoxGeometry(z.w + .5, rh, z.d + .5, 5);
    if (gate) {
      // Recess the projecting retaining course at the portal. Otherwise its
      // top protrudes through the final 25 cm of the grade as a concrete step.
      const pos = retaining.attributes.position, half = (z.w + .5) / 2;
      const lane = gate.at - z.x, side = sideDir(gate.side)[1];
      const widths = [-half, lane-1.15, lane-1.05, lane+1.05, lane+1.15, half];
      for (let i = 0; i < pos.count; i++) {
        const col = Math.round((pos.getX(i) / half + 1) * 2.5);
        pos.setX(i, widths[col]);
        if ((col === 2 || col === 3) && side * pos.getZ(i) > 0) pos.setZ(i, side * z.d/2);
      }
      retaining.computeVertexNormals();
    }
    const retain = new THREE.Mesh(retaining, [0, 1, 2, 3, 4, 5].map((f) => mat(0x9a9a90, { name: "Retaining wall", map: tex(wallTex, (f < 2 ? z.d : z.w) / 4, rh / 4), roughness: 0.95 })));
    retain.position.y = z.h - 0.206 - rh / 2; retain.castShadow = retain.receiveShadow = true; g.add(retain);
    const slab = new THREE.Mesh(new THREE.PlaneGeometry(z.w, z.d), mat(new THREE.Color(z.color).multiplyScalar(1.55), { name: "Base slab", map: tex(key === "yard" ? earthTex : slabTex, z.w / 4, z.d / 4), roughness: 0.93 }));
    slab.rotation.x = -Math.PI / 2; slab.position.y = z.h - 0.2; slab.receiveShadow = true; g.add(slab);
    if (key !== "yard") pavement.push(slab.material);
    // boulders along the foot of the cliff
    for (let i = 0; i < Math.round((z.w + z.d) * 0.9 * Q); i++) { const s = Math.floor(rng() * 4), t = (rng() - 0.5), ox = s < 2 ? t * (z.w + 1) : (s === 2 ? -1 : 1) * (z.w / 2 + 0.7 + rng() * 0.3), oz = s < 2 ? (s ? 1 : -1) * (z.d / 2 + 0.7 + rng() * 0.3) : t * (z.d + 1);
      if (padClearance(z.x + ox, z.z + oz) > 2.4 && Math.abs(z.x + ox - RIVER_X) > 3.4 && roadDist(z.x + ox, z.z + oz) > 0.7 && !(gate && Math.abs((gate.side.endsWith("z") ? z.x + ox : z.z + oz) - gate.at) < 1.6)) footRocks.push([z.x + ox, z.z + oz, 0.35 + rng() * 0.7]); }
    const panels = [];
    // perimeter, built per side in a frame where the wall runs along x and "outside" is +z
    const sides = [["+z", z.w, 0, 0, z.d / 2], ["-z", z.w, Math.PI, 0, -z.d / 2], ["+x", z.d, Math.PI / 2, z.w / 2, 0], ["-x", z.d, -Math.PI / 2, -z.w / 2, 0]];
    for (const [side, len, ry, sx, sz] of sides) {
      const segs = [];
      const gl = gate && gate.side === side ? (side === "+z" ? gate.at - z.x : side === "-z" ? -(gate.at - z.x) : side === "+x" ? -(gate.at - z.z) : gate.at - z.z) : null;
      // The rotated tower footing reaches .772 along each wall below the
      // parapet. Leave a small joint instead of burying panels in the tower.
      const end = len / 2 - (watchtower ? .66 : .45);
      if (gl == null) segs.push([-end, end]);
      else if (checkpoint) {
        // The half-scale cabin and scanner extend 2.913 and 1.60 from
        // the ramp axis. Leave a joint at both ends of the portal too.
        const cabin = 2.95;
        segs.push([-end, gl - cabin], [gl + 1.64, end]);
        const portal = checkpoint.scene.clone(true);
        portal.name = "Checkpoint";
        portal.traverse(part => { if (part.material?.name === "Checkpoint light") part.material = circuit; });
        portal.scale.setScalar(.5);
        portal.rotation.y = ry;
        portal.position.set(sx + Math.cos(ry)*gl, top, sz - Math.sin(ry)*gl);
        g.add(portal);
        // Centre the maintenance rail on the last contiguous wall panel
        // beside the sentry cabin, using the same span as the instanced wall.
        const length = segs[0][1] - segs[0][0];
        const span = length / Math.max(1, Math.round(length / 2.5));
        defences[key] = gateDefence(models, portal, -cabin - span / 2);
      } else {
        // If the asset didn't load, close the perimeter up to the kerbs.
        segs.push([-end, gl - GW/2 - .14], [gl + GW/2 + .14, end]);
      }
      for (const [a,b] of segs) {
        const count = Math.max(1,Math.round((b-a)/2.5)), span = (b-a)/count;
        for (let k=0; k<count; k++) {
          const along = a + (k+.5)*span;
          q.setFromEuler(eul.set(0,ry,0));
          pv.set(sx+Math.cos(ry)*along,top,sz-Math.sin(ry)*along);
          panels.push(new THREE.Matrix4().compose(pv,q,sv.set(span/2.5,1,1)));
        }
      }
    }
    if (gate && grade) {
      const [x, z0] = gateOut(gate, z), [dx, dz] = sideDir(gate.side);
      const ramp = pave(grade, (_, distance) => (top + .12) * distance / RAMP);
      ramp.rotation.y = Math.atan2(-dx, -dz);
      ramp.position.x = x - z.x;
      ramp.position.z = z0 - z.z;
      ramp.castShadow = true;
      g.add(ramp);
    }
    // One batch per material per compound for frustum culling.
    perimeter?.scene.traverse(part => {
      if (!part.isMesh) return;
      const lamp = part.material.name === "Wall light";
      const batch = new THREE.InstancedMesh(part.geometry, lamp ? circuit : part.material, panels.length);
      panels.forEach((transform,index) => batch.setMatrixAt(index,transform));
      batch.castShadow = !lamp;
      batch.receiveShadow = true;
      g.add(batch);
    });
    // Gallery windows follow the same dusk circuit as the perimeter lamps.
    if (watchtower) for (const cx of [-1,1]) for (const cz of [-1,1]) {
      const tower = watchtower.scene.clone(true);
      tower.traverse(part => { if (part.material?.name === "Guard light") part.material = circuit; });
      tower.scale.set(.42, .58, .42);   // slim, with the gallery still above the parapet
      tower.position.set(cx*z.w/2, top, cz*z.d/2);
      tower.rotation.y = Math.atan2(cx,cz);
      g.add(tower);
    }
    dressing[key] = (DRESS[key] || DRESS.forward).map(name => {
      const group = new THREE.Group();
      if (name === "motorpool" && models.motorPool) {
        group.name = "Motor pool";
        const paving = models.motorPool.scene.clone(true);
        paving.traverse(o => { if (o.material?.name === "Bay lamp") o.material = circuit; });
        group.add(paving);
        motorPools.push(group);
        // Wheel stops sit behind the rear axle. Leave the lift and aisle clear.
        const fleet = ["truck", "truck-crates", "truck-fuel", "jeep"];
        fleet.forEach((kind, i) => park(group, kind, (i-1.5)*1.65, .026, -.71, 0,
          [PAINT.olive, PAINT.sandD, PAINT.greyD, PAINT.oliveD][i]));
        park(group, "jeep-gun", 1.98, .026, 1.99, Math.PI/2, PAINT.oliveD);
      } else if (name !== "motorpool" && (models.fieldworks || (name === "comms" && models.relay))) {
        const [label, vehicle, paint] = SUPPORT[name];
        group.name = label;
        // Keep the fixed mast as a fallback when the articulated kit is absent.
        const relay = name === "comms" && models.relay;
        const site = (relay || models.fieldworks).scene.getObjectByName(name).clone(true);
        if (relay) radio = fieldRelay(group, site);
        site.position.set(0,0,0);
        site.traverse(o => { if (o.material?.name === "Works lamp") o.material = circuit; });
        group.add(site);
        if (vehicle && models.carrier) park(group, vehicle, 2.48, .026, 0, 0, paint);
        supportSites.push(group);
      }
      if (group.children.length) {
        group.userData.site = { kind: "site", title: group.name, zone: key, status: z.label };
      }
      group.visible = false;
      g.add(group);
      return group;
    });
    // Keep the central lane continuous from the gate lift to the back wall.
    const lane = gate.at - z.x;
    for (const sign of [-1,1]) {
      P.push(pb(.065,.012,z.d-1.7,lane+sign*1.38,top+.014,0,0xc5963b));
      for (let i=0; i<z.d-2; i+=1.5)
        P.push(pb(.06,.012,.64,lane+sign*1.15,top+.014,i-z.d/2+1.35,0xd1c9a2));
    }
    // Outage.js draws the masts. This is the fallback without its model.
    if (!models.floodlight) for (const [cx, cz] of [[-1, 1], [1, -1]]) { const x = cx * (z.w / 2 - 1.1), zz = cz * (z.d / 2 - 1.1);   // two floodlight masts per base
      P.push(pcyl(0.05, 0.08, 3.6, x, top + 1.8, zz, 0x2f3336, 6), pb(0.5, 0.08, 0.12, x, top + 3.62, zz, 0x2f3336), pb(0.3, 0.2, 0.3, x, top + 0.1, zz, CONC_D)); lamps.push([x - 0.16, top + 3.55, zz], [x + 0.16, top + 3.55, zz]); haloPts.push([x + z.x, top + 3.6, zz + z.z, 3.2]); }
    const wall = vcMesh(P); g.add(wall);
    if (lamps.length) g.add(new THREE.Mesh(kit.merge(lamps.map(([x, y, zz]) => bx(0.14, 0.1, 0.14, x, y, zz))), circuit));
    scene.add(g); z.top = top;
  }
  // Quay and light heads share the Blender layout. Lamp pools stay on the weather circuit.
  const harbourPool = (() => {
    const H = HARBOUR, y = H.y, cx = (H.x0 + H.x1) / 2, cz = (H.z0 + H.z1) / 2;
    if (models.quay) {
      const quay = models.quay.scene;
      quay.traverse(part => {
        if (part.material?.name === "Window") part.material = windowM;
        else if (part.material?.name === "Bulb") part.material = bulbM;
        else if (part.material?.name === "Deck") {
          const t = slabTex.clone(); t.needsUpdate = true; t.repeat.set(2.225, 2.2);
          part.material.map = t;
          pavement.push(part.material);
        }
      });
      scene.add(quay);
    }
    const masts = [[7.95, 28.05], [16.3, 28.05], [16.3, 22.45], [7.95, 20.25]];
    const pools = [[10.4, H.craneZ, 1.5]];
    for (const [x, z] of masts) {
      const a = Math.atan2(cz - z, cx - x);
      pools.push([x + Math.cos(a) * 1.4, z + Math.sin(a) * 1.4, 1.6]);
      haloPts.push([x + Math.cos(a) * .22, y + 3.3, z + Math.sin(a) * .22, 3.2]);
    }
    const hp = new THREE.InstancedMesh(poolGeo, glowM(1), pools.length);
    pools.forEach(([x, z, s], i) => hp.setMatrixAt(i, m4.compose(pv.set(x, y + 0.02, z), q.identity(), sv.set(s, 1, s)))); scene.add(hp);
    return hp; })();

  const halo = new THREE.InstancedMesh(haloGeo, glowM(0), haloPts.length);
  haloPts.forEach(([x, y, z, s], i) => halo.setMatrixAt(i, m4.compose(pv.set(x, y, z), q.identity(), sv.set(s, s, s)))); halo.renderOrder = 3; halo.name = "Lamp halo"; scene.add(halo);

  // scatter helpers: keep things off bases, roads, the track, the fields and the river
  const open = (x, z, pad) => Math.abs(x - RIVER_X) > 4.6 + bank(z) && !inZone(zones, x, z, pad) && levelled(x, z) < 0.15;
  const front = layFront(lcg(2028), open, height, low);
  const clear = (x, z, pad) => open(x, z, pad) && frontDistance(x, z) > 5.5 && laneDistance(x, z) > pad && front.every(p => Math.hypot(p.x - x, p.z - z) > p.r + .45);
  const spots = (n, pad, test = () => true) => { const out = []; let guard = 0; n = Math.round(n * Q);
    while (out.length < n && guard++ < n * 30) { const x = (rng() - 0.5) * 150, z = (rng() - 0.5) * 120;
      if (!clear(x, z, pad) || !test(x, z)) continue; out.push([x, z, height(x, z) - 0.35]); }
    return out; };
  const tint = new THREE.Color();
  // instanced scatter of one geometry: list of [x, z, y], per-instance turn, size and a slight colour shift
  function scatter(geo, material, list, { sMin = 0.8, sMax = 1.4, sy = 0, tilt = 0, hue = 0.03, lum = 0.14, sink = 0, cast = true, mul = 1, name = "" } = {}) {
    const m = new THREE.InstancedMesh(geo.userData.plant ? geo : plant(geo), material, list.length); m.name = name;
    list.forEach(([x, z, y, sIn], i) => { const s = sIn || sMin + rng() * (sMax - sMin); q.setFromEuler(eul.set((rng() - 0.5) * tilt, rng() * 6.28, (rng() - 0.5) * tilt));
      m.setMatrixAt(i, m4.compose(pv.set(x, y - sink * s, z), q, sv.set(s, s * (1 + (rng() - 0.5) * sy), s)));
      m.setColorAt(i, tint.setRGB(1 + (rng() - 0.5) * hue * 4, 1 + (rng() - 0.5) * hue * 2, 1 - rng() * hue * 3).multiplyScalar((1 - lum / 2 + rng() * lum) * mul)); });
    if (!low || list.length < 16) {
      m.castShadow = cast; m.receiveShadow = true; scene.add(m); return;
    }
    // Split large scatter batches after generating the transforms, preserving
    // the exact seed sequence and appearance across camera moves.
    const groups = new Map();
    list.forEach(([x, z], i) => {
      const key = Math.floor((x + 75) / 38) + 8 * Math.floor((z + 60) / 30);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(i);
    });
    for (const indices of groups.values()) {
      const batch = new THREE.InstancedMesh(geo, material, indices.length); batch.name = name;
      indices.forEach((src, i) => {
        m.getMatrixAt(src, m4); batch.setMatrixAt(i, m4);
        m.getColorAt(src, tint); batch.setColorAt(i, tint);
      });
      batch.castShadow = cast; batch.receiveShadow = true; scene.add(batch);
    }
  }
  const plantM = (sw, fl, extra = {}) => addSway(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.9, metalness: 0, ...extra }), sw, fl);
  // Stagger the silhouettes of tall ridge trees and younger trees near water.
  const tree = fir?.scene.getObjectByProperty("isMesh", true);
  if (tree) {
    const needles = plantM(.016,.006,{side:THREE.DoubleSide});
    const forestEdge = spots(190, 2.5, (x,z) => forest(x,z) > .45);
    plant(tree.geometry, -.2);         // a branch is a folded leaf: its underside lies right below its top
    scatter(tree.geometry, needles, forestEdge, {sMin:.97, sMax:1.85, sy:.35, tilt:.07, sink:.11});
    const bankTrees = spots(68, 1.9, (x,z) => Math.abs(x-RIVER_X)<12 || inZone(zones,x,z,7));
    scatter(tree.geometry, needles, bankTrees, {sMin:.72,sMax:1.15,sy:.24,tilt:.1,sink:.09});
  }
  // undergrowth: broad-leaf shrubs at the edge of the woods and by the water, bushes everywhere
  const shrubM = plantM(0.05, 0.03, { side: THREE.DoubleSide });
  scatter(shrubGeo(lcg(8)), shrubM, spots(170, 1.4, (x, z) => { const f = forest(x, z); return (f > 0.42 && f < 0.52) || Math.abs(x - RIVER_X) < 8; }), { sMin: 0.6, sMax: 1.25, cast: !low });
  const bushM = plantM(0.03, 0);
  scatter(bushGeo(lcg(9)), bushM, spots(240, 1.2, (x, z) => natural(x, z) < 3), { sMin: 0.7, sMax: 1.6, sy: 0.3 });
  // rocks: boulders with pebbles around them, more on high ground; plus the ones at the foot of the cliffs
  const rockM = new THREE.MeshStandardMaterial({ name: "Boulder", vertexColors: true, flatShading: true, roughness: 0.95 });
  const boulders = spots(70, 1.5, (x, z) => rng() < 0.35 + natural(x, z) * 0.3), pebbles = [];
  for (const [x, z] of boulders) for (let k = 0; k < 3; k++) { const px = x + (rng() - 0.5) * 2.4, pz = z + (rng() - 0.5) * 2.4; if (clear(px, pz, 1.2)) pebbles.push([px, pz, height(px, pz) - 0.35, 0.18 + rng() * 0.3]); }
  const allRocks = [...boulders.map(([x, z, y]) => [x, z, y, 0.6 + rng() * rng() * 2.2]), ...pebbles, ...footRocks.map(([x, z, s]) => [x, z, Math.max(-0.3, height(x, z) - 0.35), s])];
  [rockGeo(1), rockGeo(2), rockGeo(3)].forEach((gq, k) => scatter(gq, rockM, allRocks.filter((_, i) => i % 3 === k), { sy: 0.35, tilt: 0.45, hue: 0.015, lum: 0.2, sink: 0.1 }));
  // grass clumps (denser at the edge of the woods), reeds along the water
  const grassM = addSway(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide }), 0.5, 0);
  scatter(bladesGeo(lcg(10), 9, 0.22, 0.5, 0.22), grassM, spots(low ? 1300 : 2000, 0.9, (x, z) => natural(x, z) < 2.6 && (rng() < 0.45 || forest(x, z) > 0.4)), { sMin: 0.7, sMax: 1.5, hue: 0.06, lum: 0.3, cast: false, name: "Grass" });
  const reedSpots = []; for (let i = 0; i < Math.round(260 * Q); i++) { const z = (rng() - 0.5) * 118, side = rng() < 0.5 ? -1 : 1, x = RIVER_X + side * (3.55 + bank(z) + rng() * 0.9);
    if (padClearance(x,z) > 2.45 && Math.abs(z + 2) > 2.6 && !inZone(zones, x, z, 0.9) && roadDist(x, z) > 0.5) reedSpots.push([x, z, Math.max(-0.3, height(x, z) - 0.35)]); }
  scatter(bladesGeo(lcg(12), 12, 0.55, 1.0, 0.3, 3), grassM, reedSpots, { sMin: 0.7, sMax: 1.2, hue: 0.04, lum: 0.2, cast: false, name: "Grass" });
  // a few wild flowers, small and pale
  const blooms = []; for (const [cx, cz] of spots(26, 1.5, (x, z) => natural(x, z) < 2 && forest(x, z) < 0.45)) for (let k = 0; k < 12; k++) { const a = rng() * 6.28, r = rng() * 1.2, x = cx + Math.cos(a) * r, z = cz + Math.sin(a) * r; if (clear(x, z, 1)) blooms.push([x, z, height(x, z) - 0.35 + 0.2]); }
  const bloomM = new THREE.InstancedMesh(new THREE.OctahedronGeometry(0.045, 0), addSway(new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.7 }), 0.4), blooms.length);
  const petals = [0xf1eedf, 0xe9d98a, 0xf1eedf, 0xd9c7e0].map((c2) => new THREE.Color(c2));
  blooms.forEach(([x, z, y], i) => { bloomM.setMatrixAt(i, m4.compose(pv.set(x, y, z), q.identity(), sv.setScalar(0.7 + rng() * 0.6))); bloomM.setColorAt(i, petals[Math.floor(rng() * petals.length)]); });
  scene.add(bloomM);

  // drifting cloud shadows
  const cloudTex = (() => { const cv = document.createElement("canvas"); cv.width = cv.height = 128; const x = cv.getContext("2d"); const g = x.createRadialGradient(64, 64, 10, 64, 64, 64); g.addColorStop(0, "rgba(0,0,0,.35)"); g.addColorStop(1, "rgba(0,0,0,0)"); x.fillStyle = g; x.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(cv); })();
  const clouds = [];
  for (let i = 0; i < 6; i++) { const cl = new THREE.Mesh(new THREE.PlaneGeometry(26 + rng() * 20, 16 + rng() * 10), new THREE.MeshBasicMaterial({ map: cloudTex, transparent: true, depthWrite: false, fog: false }));
    cl.rotation.x = -Math.PI / 2; cl.position.set((rng() - 0.5) * 140, 4.5, (rng() - 0.5) * 100); scene.add(cl); clouds.push(cl); }

  const mountedDefences = Object.values(defences).filter(Boolean);
  return {
    front, terrainAt: (x, z) => height(x, z) - .35,   // the drawn ground, which heightAt lifts to road level
    chart: {roads:ROADS, tracks:TRACKS, bridge:[NODES.B0,NODES.B1], river:RIVER_X, harbour:HARBOUR},
    bulbM, circuits, windowM, pools: [pool, harbourPool], clouds, fields: FIELDS, pavement,
    // ground height for things that drive across the map: plateau tops in bases, the bridge deck, roads, terrain
    gates: Object.fromEntries(gatesOf(zones).map(([k, g]) => { const [x, z] = gateIn(g, zones[k]); return [k, new THREE.Vector3(x, 0, z)]; })),
    // route between any two points: out through the start base's gate, along the road network, in through the
    // target base's gate. Returns waypoints (with ground height) ending at `to`.
    route(from, to) {
      const zoneOf = (p) => Object.keys(zones).find((k) => Math.abs(p.x - zones[k].x) < zones[k].w / 2 && Math.abs(p.z - zones[k].z) < zones[k].d / 2);
      const pts = { ...NODES }; for (const [k, g] of gatesOf(zones)) pts["gate:" + k] = gateOut(g, zones[k]);
      const adj = {}; for (const [a, b] of EDGES) if (pts[a] && pts[b]) { (adj[a] ||= []).push(b); (adj[b] ||= []).push(a); }
      const d2 = (a, p) => (a[0] - p.x) ** 2 + (a[1] - p.z) ** 2;
      const zf = zoneOf(from), zt = zoneOf(to);
      const start = zf ? "gate:" + zf : Object.keys(pts).sort((a, b) => d2(pts[a], from) - d2(pts[b], from))[0];
      const goal = zt ? "gate:" + zt : Object.keys(pts).sort((a, b) => d2(pts[a], to) - d2(pts[b], to))[0];
      const dist = { [start]: 0 }, prev = {}, todo = new Set(Object.keys(pts));
      while (todo.size) { const u = [...todo].reduce((a, b) => ((dist[a] ?? 1e9) < (dist[b] ?? 1e9) ? a : b)); todo.delete(u); if (u === goal) break;
        for (const v of adj[u] || []) { const nd = dist[u] + Math.hypot(pts[u][0] - pts[v][0], pts[u][1] - pts[v][1]); if (nd < (dist[v] ?? 1e9)) { dist[v] = nd; prev[v] = u; } } }
      const chain = []; for (let u = goal; u; u = prev[u]) { chain.unshift(u); if (u === start) break; }
      const out = [];
      if (zf) { out.push(gateIn(GATES[zf], zones[zf]), gateLine(GATES[zf], zones[zf])); }
      if (zf === zt && zf) return [to.clone()];              // same base: walk straight
      for (const n of chain) out.push(pts[n]);
      if (zt) { out.push(gateLine(GATES[zt], zones[zt]), gateIn(GATES[zt], zones[zt])); }
      const res = out.map(([x, z]) => new THREE.Vector3(x, this.heightAt(x, z), z)); res.push(to.clone()); return res;
    },
    // Wheel contact stays on the paved route. Skip procedural terrain noise
    // for each tread sample on ordinary level asphalt.
    heightAt(x, z, paved = false) {
      for (let i = 0; i < plateaus.length; i++) {
        const q2 = plateaus[i];
        if (Math.abs(x - q2.x) < q2.w / 2 && Math.abs(z - q2.z) < q2.d / 2) return q2.top ?? q2.h;
      }
      for (let i = 0; i < ramps.length; i++) {
        const { q2, gx, gz, dx, dz } = ramps[i];
        const u = (x - gx) * dx + (z - gz) * dz, v = dx ? z - gz : x - gx;
        if (u >= 0 && u <= RAMP && Math.abs(v) < 1.0) return (q2.top ?? q2.h) * (1 - u / RAMP) + -0.12 * (u / RAMP);
      }
      const lift = bridgeRise(x, z);
      if (lift > 0) return -.12 + lift;
      if (harbourDist(x, z) === 0) return HARBOUR.y;   // on the quay
      return paved ? -.12 : Math.max(-0.12, height(x, z) - 0.35);
    },
    setWind(w) { sway.uWind.value.set(w.x * 0.9, w.z * 0.9); },
    // mist 0..1 and how far the lamps are on: halos around the lamp heads, a little more light on the ground
    setMist(m, lampsOn) { halo.material.opacity = Math.min(1, m) * lampsOn * 0.3; halo.visible = halo.material.opacity > 0.01; pool.material.opacity = 0.75 + Math.min(1, m) * 0.25; },
    motorPools, supportSites, defences,
    stopTransmission() { radio?.stop(); },
    transmit(who, seconds) { return radio?.transmit(who, seconds) ?? false; },
    setLots(key, {lots, holders}) {
      const groups = dressing[key], zone = zones[key];
      let used = 0;
      for (let i=0; i<lots.length && used<groups.length; i++) {
        if (holders[i]) continue;
        const {x,z,scale} = lots[i], group = groups[used++];
        group.position.set(x-zone.x,zone.top,z-zone.z+.7*scale);
        group.scale.setScalar(scale*.87);
        group.visible = true;
      }
      while (used<groups.length) groups[used++].visible = false;
      if (key === "edge") radio?.vacate();
    },
    update(t, dt, zoom, target) {
      radio?.update(dt);
      for (let i = 0; i < mountedDefences.length; i++) mountedDefences[i].update(t, dt, zoom, target);
      sway.uTime.value = t;
      nA.offset.y -= dt * 0.012; nA.offset.x += dt * 0.002; nB.offset.y -= dt * 0.03; nB.offset.x -= dt * 0.004;   // the current
      for (const o of [nA.offset, nB.offset]) { o.x %= 1; o.y %= 1; }   // stays precise on a channel that runs for weeks
      second.value.set(nB.repeat.x / nA.repeat.x, nB.repeat.y / nA.repeat.y, 0, 0);
      second.value.z = nB.offset.x - nA.offset.x * second.value.x; second.value.w = nB.offset.y - nA.offset.y * second.value.y;
      foamTex.offset.y -= dt * 0.03;
      for (let i = 0; i < clouds.length; i++) {
        const p = clouds[i].position;
        p.x += dt * 1.2;
        if (p.x > 90) p.x = -90;
      }
    },
  };
}
