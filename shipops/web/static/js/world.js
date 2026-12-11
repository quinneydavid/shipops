// The War Room world, generated from code: noise terrain (grass, dry grass, dirt, sand, rock by height, slope and
// use), a river with reeds and foam, worn roads with lamps and a truss bridge, a dirt track to the token fields,
// fortified base plateaus (retaining walls, perimeter wall with wire, watchtowers, guarded gates), base dressing
// (motor pools, supply dumps, tents, fuel points, bunkers, comms), several tree species, rocks, grass, the two
// token crystal fields and drifting cloud shadows. Instanced or merged meshes keep it fast.
import * as THREE from "/static/vendor/three.module.min.js";
import { kit } from "/static/js/buildings.js";
import { VEHICLES, PAINT, lightsOff } from "/static/js/models.js";

const { V, bx, pb, pcyl, pbar, paint, profile, vcMesh } = kit;
const RIVER_X = 4.5;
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
const inZone = (zones, x, z, pad = 0) => Object.values(zones).some((q) => Math.abs(x - q.x) < q.w / 2 + pad && Math.abs(z - q.z) < q.d / 2 + pad);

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
// road: worn asphalt, dusty edges, lighter wheel tracks, a faded broken centre line. along = "v" or "u" (run direction)
const roadTex = (along) => canvasTex(along === "v" ? 128 : 256, along === "v" ? 256 : 128, (x, w, h) => { const r = lcg(5);
  if (along === "u") { x.translate(w, 0); x.rotate(Math.PI / 2); } const W = 128, L = 256;
  x.fillStyle = "#4f4b45"; x.fillRect(0, 0, W, L); speckle(x, W, L, 5000, r, 0.1); blotches(x, W, L, 14, r, 0.1, 10, 40);
  for (const cx of [24, 46, 82, 104]) { const g = x.createLinearGradient(cx - 9, 0, cx + 9, 0); g.addColorStop(0, "rgba(160,150,130,0)"); g.addColorStop(0.5, "rgba(160,150,130,.2)"); g.addColorStop(1, "rgba(160,150,130,0)"); x.fillStyle = g; x.fillRect(cx - 9, 0, 18, L); }
  for (const [x0, x1] of [[0, 12], [128, 116]]) { const g = x.createLinearGradient(x0, 0, x1, 0); g.addColorStop(0, "rgba(150,128,92,.75)"); g.addColorStop(1, "rgba(150,128,92,0)"); x.fillStyle = g; x.fillRect(Math.min(x0, x1), 0, 12, L); }
  x.fillStyle = "rgba(214,204,170,.5)"; for (let y = 10; y < L; y += 64) x.fillRect(62.5, y, 3, 30);
  x.strokeStyle = "rgba(20,18,16,.35)"; x.lineWidth = 1; for (let i = 0; i < 5; i++) { let px = r() * W, py = r() * L; x.beginPath(); x.moveTo(px, py); for (let k = 0; k < 8; k++) { px += (r() - 0.5) * 16; py += (r() - 0.5) * 16; x.lineTo(px, py); } x.stroke(); } });
// dirt track: two ruts on packed earth, soft transparent edges
const trackTex = () => { const t = canvasTex(64, 128, (x, w, h) => { const r = lcg(9); x.clearRect(0, 0, w, h);
  const g = x.createLinearGradient(0, 0, w, 0); g.addColorStop(0, "rgba(124,100,70,0)"); g.addColorStop(0.22, "rgba(124,100,70,.95)"); g.addColorStop(0.78, "rgba(124,100,70,.95)"); g.addColorStop(1, "rgba(124,100,70,0)"); x.fillStyle = g; x.fillRect(0, 0, w, h);
  for (const cx of [20, 44]) { const k = x.createLinearGradient(cx - 6, 0, cx + 6, 0); k.addColorStop(0, "rgba(70,54,38,0)"); k.addColorStop(0.5, "rgba(70,54,38,.7)"); k.addColorStop(1, "rgba(70,54,38,0)"); x.fillStyle = k; x.fillRect(cx - 6, 0, 12, h); }
  x.globalCompositeOperation = "source-atop"; speckle(x, w, h, 900, r, 0.14); }); return t; };
// resource field ground: stained, cracked earth with veins of the resource showing through. Returns colour + glow maps.
function fieldTex(rgb, seed) {
  const cracks = [], r0 = lcg(seed);
  for (let i = 0; i < 30; i++) { let a = r0() * 6.28, px = 128 + Math.cos(a) * 14 * r0(), py = 128 + Math.sin(a) * 14 * r0(); const pts = [[px, py]]; const n = 5 + Math.floor(r0() * 7);
    for (let k = 0; k < n; k++) { a += (r0() - 0.5) * 1.4; px += Math.cos(a) * (5 + r0() * 6); py += Math.sin(a) * (5 + r0() * 6); pts.push([px, py]); } cracks.push({ pts, vein: r0() < 0.4 }); }
  const stroke = (x, pts) => { x.beginPath(); pts.forEach(([a, b], i) => (i ? x.lineTo(a, b) : x.moveTo(a, b))); x.stroke(); };
  const edge = (x) => { x.globalCompositeOperation = "destination-in"; const g = x.createRadialGradient(128, 128, 60, 128, 128, 126); g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(0.7, "rgba(0,0,0,.8)"); g.addColorStop(1, "rgba(0,0,0,0)"); x.fillStyle = g; x.fillRect(0, 0, 256, 256); };
  const map = canvasTex(256, 256, (x, w, h) => { const r = lcg(seed + 1); x.fillStyle = "#4a4038"; x.fillRect(0, 0, w, h); blotches(x, w, h, 30, r, 0.3, 12, 46); speckle(x, w, h, 6000, r, 0.16);
    const g = x.createRadialGradient(128, 128, 10, 128, 128, 110); g.addColorStop(0, `rgba(${rgb},.22)`); g.addColorStop(1, `rgba(${rgb},0)`); x.fillStyle = g; x.fillRect(0, 0, w, h);
    x.lineCap = "round"; for (const c of cracks) { x.strokeStyle = "rgba(14,11,9,.85)"; x.lineWidth = c.vein ? 3.2 : 1.6; stroke(x, c.pts); if (c.vein) { x.strokeStyle = `rgba(${rgb},.9)`; x.lineWidth = 1.2; stroke(x, c.pts); } }
    edge(x); });
  const glow = canvasTex(256, 256, (x, w, h) => { x.fillStyle = "#000"; x.fillRect(0, 0, w, h); x.lineCap = "round"; x.shadowColor = `rgb(${rgb})`; x.shadowBlur = 5;
    for (const c of cracks) if (c.vein) { x.strokeStyle = `rgba(${rgb},.9)`; x.lineWidth = 1.4; stroke(x, c.pts); } });
  map.wrapS = map.wrapT = glow.wrapS = glow.wrapT = THREE.ClampToEdgeWrapping; return { map, glow };
}

// tileable water normal map: a sum of waves that repeat exactly across the tile, turned into normals
function waterNormals(size = 128, seed = 1) {
  const c = document.createElement("canvas"); c.width = c.height = size; const x = c.getContext("2d"), img = x.createImageData(size, size);
  const waves = [[1, 2, 0.5], [3, 1, 1.7], [2, 5, 2.9], [5, 3, 4.1], [7, 2, 0.3], [4, 7, 5.2]].map(([a, b, p]) => [a, b * seed, p]);
  const h = (u, v) => waves.reduce((s, [a, b, p], i) => s + Math.sin((u * a + v * b) * Math.PI * 2 + p) / (i + 1.5), 0);
  for (let j = 0; j < size; j++) for (let i = 0; i < size; i++) {
    const u = i / size, v = j / size, e = 1 / size, dx = (h(u + e, v) - h(u - e, v)) * 3, dy = (h(u, v + e) - h(u, v - e)) * 3;
    const n = new THREE.Vector3(-dx, -dy, 1).normalize(), k = (j * size + i) * 4;
    img.data[k] = (n.x * 0.5 + 0.5) * 255; img.data[k + 1] = (n.y * 0.5 + 0.5) * 255; img.data[k + 2] = (n.z * 0.5 + 0.5) * 255; img.data[k + 3] = 255;
  }
  x.putImageData(img, 0, 0); const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}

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

// --- low-poly plant, rock and crystal geometry ------------------------------------------------------------------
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
const at = (g, x, y, z) => { g.translate(x, y, z); return g; };

function coniferGeo(rng) {   // layered tiers with ragged, drooping skirts
  const P = [shade(at(new THREE.CylinderGeometry(0.06, 0.13, 0.9, 6), 0, 0.45, 0), 0x3d2c1e, 0x54402c, 0.1, rng)];
  for (let i = 0; i < 4; i++) { const r = 0.82 - i * 0.18, h = 0.95 - i * 0.1, c = new THREE.ConeGeometry(r, h, 8, 1), p = c.attributes.position;
    for (let k = 0; k < p.count; k++) if (p.getY(k) < 0) { const a = Math.atan2(p.getZ(k), p.getX(k)), j = hash(Math.round(a * 4) + i * 9.1, i * 3.7), s = 0.8 + j * 0.34; p.setXYZ(k, p.getX(k) * s, p.getY(k) - j * 0.2, p.getZ(k) * s); }
    c.rotateY(i * 0.5); P.push(shade(at(c, 0, 0.75 + i * 0.5 + h / 2 - 0.3, 0), [0x25422a, 0x2b4a2d, 0x325431, 0x3a5e36][i], [0x35572f, 0x3d6235, 0x476e3a, 0x55803f][i], 0.12, rng)); }
  return kit.merge(P);
}
function broadleafGeo(rng, wide = 1) {   // short trunk, a few limbs, a clustered crown
  const P = [shade(at(new THREE.CylinderGeometry(0.08, 0.15, 1.2, 6), 0, 0.6, 0), 0x40301f, 0x5a4630, 0.1, rng),
    shade(kit.bar(V(0, 0.9, 0), V(0.42 * wide, 1.45, 0.12), 0.07), 0x4a3824, 0x4a3824, 0.1, rng), shade(kit.bar(V(0, 0.8, 0), V(-0.36 * wide, 1.4, -0.2), 0.07), 0x4a3824, 0x4a3824, 0.1, rng)];
  const blobs = [[0, 1.85, 0, 0.62], [0.52 * wide, 1.62, 0.16, 0.5], [-0.46 * wide, 1.58, -0.24, 0.52], [0.08, 1.6, 0.52 * wide, 0.46], [-0.1, 1.66, -0.5 * wide, 0.44], [0.1, 2.22, -0.04, 0.42]];
  blobs.forEach(([x, y, z, r], i) => { const b = jitter(new THREE.IcosahedronGeometry(r, 1), 0.16, 0.8); b.rotateY(i * 1.3);
    P.push(shade(at(b, x, y, z), [0x2f5226, 0x355a28, 0x2c4d27][i % 3], [0x5d8a3a, 0x6b9440, 0x557f38][i % 3], 0.13, rng)); });
  return kit.merge(P);
}
// one leaf / frond: a bent, tapering strip folded along its midrib. Built along +x, then turned and placed.
function frond(len, width, rise, droop, n = 5) {
  const pos = [], rib = [], L = [], R = [];
  for (let i = 0; i <= n; i++) { const t = i / n, x = len * t, y = rise * Math.sin(t * Math.PI * 0.55) - droop * t * t, w = width * Math.sin(Math.PI * Math.min(1, t * 0.9 + 0.1)) * (1 - t * 0.35);
    rib.push([x, y, 0]); L.push([x, y - w * 0.3, w / 2]); R.push([x, y - w * 0.3, -w / 2]); }
  const tri = (a, b, c) => pos.push(...a, ...b, ...c);
  for (let i = 0; i < n; i++) { tri(rib[i], L[i], L[i + 1]); tri(rib[i], L[i + 1], rib[i + 1]); tri(rib[i], rib[i + 1], R[i + 1]); tri(rib[i], R[i + 1], R[i]); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(new Float32Array((pos.length / 3) * 2), 2)); g.computeVertexNormals(); return g;
}
function palmGeo(rng, tall = 1) {   // leaning ringed trunk, a crown of drooping fronds, a few nuts
  const P = [], H = 2.3 * tall, lean = 0.45; let px = 0, py = 0;
  for (let i = 0; i < 6; i++) { const t0 = i / 6, t1 = (i + 1) / 6, x1 = lean * t1 * t1, y1 = H * t1;
    P.push(shade(kit.bar(V(px, py, 0), V(x1, y1 + 0.02, 0), 0.17 - t0 * 0.06), i % 2 ? 0x6e5e46 : 0x7d6c50, i % 2 ? 0x7d6c50 : 0x8a7858, 0.08, rng)); px = x1; py = y1; }
  for (let i = 0; i < 9; i++) { const f = frond(1.25 + rng() * 0.35, 0.34, 0.5 - (i % 3) * 0.16, 0.75 + (i % 3) * 0.3); f.rotateY((i / 9) * Math.PI * 2 + rng() * 0.3);
    P.push(shade(at(f, lean, H, 0), 0x2f5a2a, i % 2 ? 0x5f8f3c : 0x4c7a34, 0.12, rng)); }
  for (let i = 0; i < 3; i++) P.push(shade(at(new THREE.IcosahedronGeometry(0.07, 0), lean + Math.cos(i * 2.1) * 0.1, H - 0.1, Math.sin(i * 2.1) * 0.1), 0x4a3a22, 0x5c4a2c, 0.1, rng));
  return kit.merge(P);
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
// a crystal: six-sided column with a pointed tip, base darker than the tip
function crystalGeo(h, r, low, high, rng, broken = false) {
  const col = at(new THREE.CylinderGeometry(r * (broken ? 0.8 : 0.62), r, h * (broken ? 1 : 0.7), 6, 1), 0, (h * (broken ? 1 : 0.7)) / 2, 0), P = [col];
  if (!broken) P.push(at(new THREE.ConeGeometry(r * 0.62, h * 0.3, 6, 1), 0, h * 0.7 + h * 0.15, 0));
  else { const p = col.attributes.position; for (let i = 0; i < p.count; i++) if (p.getY(i) > h * 0.5) p.setY(i, p.getY(i) + p.getX(i) * 0.7); }   // snapped off at an angle
  const g = kit.merge(P); g.scale(1, 1, 0.8 + rng() * 0.3); return shade(g, low, high, 0.1, rng);
}

// --- gates, ramps and the road network: nothing walks through a wall ---------------------------------------
// each base has one gate where its road arrives; a ramp runs from the gate down to the road (RAMP long)
const RAMP = 2.4, GW = 1.8;
const GATES = { core: { side: "+z", at: -15.5 }, yard: { side: "-z", at: -6 }, edge: { side: "+z", at: 14 }, lab: { side: "-z", at: 14 } };
const sideDir = (side) => ({ "+z": [0, 1], "-z": [0, -1], "+x": [1, 0], "-x": [-1, 0] }[side]);
function gateLine(gate, z) { const [dx, dz] = sideDir(gate.side); return dx ? [z.x + dx * z.w / 2, gate.at] : [gate.at, z.z + dz * z.d / 2]; }
function gateOut(gate, z) { const [gx, gz] = gateLine(gate, z), [dx, dz] = sideDir(gate.side); return [gx + dx * RAMP, gz + dz * RAMP]; }
function gateIn(gate, z) { const [gx, gz] = gateLine(gate, z), [dx, dz] = sideDir(gate.side); return [gx - dx * 1.4, gz - dz * 1.4]; }
// outside junctions along the roads and over the bridge; edges are straight runs that stay off the plateaus.
// FIELD is the end of the dirt track at the token fields.
const NODES = { WEST: [-24, 3], CW: [-15.5, 3], YJ: [-6, 3], R1: [-6, -2], B0: [-0.5, -2], B1: [9.5, -2], L0: [9.2, -2], E1: [14, -2], L1: [9.2, 6.2], HARB: [9.2, 19.4], FIELD: [-27, 16.5] };
const EDGES = [["CW", "WEST"], ["CW", "YJ"], ["YJ", "R1"], ["R1", "B0"], ["B0", "B1"], ["B1", "L0"], ["L0", "E1"], ["L0", "L1"], ["L1", "HARB"], ["WEST", "FIELD"],
  ["gate:core", "CW"], ["gate:core", "R1"], ["gate:yard", "YJ"], ["gate:edge", "E1"], ["gate:lab", "L1"]];
// roads [x, z, w, d] stay off the plateaus (their cliffs reach 0.6 past the base edge)
const ROADS = [[-6, 1.5, 2.2, 7], [-2.5, -2, 9, 2.2], [11, -2, 9, 2.2], [9.2, 2.1, 2.2, 8.2], [-15.5, 1.15, 2.2, 7.3], [11.6, 6.2, 4.8, 1.6], [-15.95, 3, 22.1, 2.2], [9.2, 12.7, 2.2, 14.6],
  [67.75, -2, 104.5, 2.2], [-73.5, 3, 93, 2.2]];   // the main road runs on off the map both ways: traffic comes and goes there
const FIELDS = { claude: new THREE.Vector3(-32, 0, 21.5), local: new THREE.Vector3(-26, 0, 26) };
const FIELD_PAD = { x: -29.5, z: 23.4, r: 9.2 };
const TRACKS = [[[-27, 3], [-27, 16.5], [-30.4, 19.9]], [[-27, 16.5], [-26.3, 23.4]]];   // dirt track: road end -> FIELD -> each field
const HELIPAD = [-1.2, -8.5];
const segDist = (px, pz, ax, az, bx2, bz) => { const dx = bx2 - ax, dz = bz - az, t = Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / (dx * dx + dz * dz || 1))); return Math.hypot(px - ax - dx * t, pz - az - dz * t); };
const roadDist = (x, z) => ROADS.reduce((m, [rx, rz, w, d]) => Math.min(m, Math.hypot(Math.max(0, Math.abs(x - rx) - w / 2), Math.max(0, Math.abs(z - rz) - d / 2))), harbourDist(x, z));   // the quay counts as paved
const trackDist = (x, z) => TRACKS.reduce((m, tr) => { for (let i = 1; i < tr.length; i++) m = Math.min(m, segDist(x, z, tr[i - 1][0], tr[i - 1][1], tr[i][0], tr[i][1])); return m; }, 99);
// how much the ground here is levelled for a road, the track, the fields or the helipad (0..1)
const levelled = (x, z) => Math.max(1 - sstep(0.4, 2.4, roadDist(x, z)), 1 - sstep(1.0, 2.8, trackDist(x, z)), 1 - sstep(FIELD_PAD.r, FIELD_PAD.r + 4.5, Math.hypot(x - FIELD_PAD.x, z - FIELD_PAD.z)), 1 - sstep(2, 3.6, Math.hypot(x - HELIPAD[0], z - HELIPAD[1])));

// where building number i of a base stands (shared with war3d) and how many fit inside the walls
export function slotPos(z, i) { const cols = Math.max(1, Math.floor((z.w - 2) / 7)); return [z.x - z.w / 2 + 4.5 + (i % cols) * 7, z.z - z.d / 2 + 4 + Math.floor(i / cols) * 6.5]; }

// --- base dressing kits: painted geometry lists in a local frame (y = 0 is the base floor) ------------------------
const CONC = 0x8d8d84, CONC_D = 0x74746c, BAG = 0xa89668;
const barrel = (x, z, color = PAINT.oliveD, y = 0) => [pcyl(0.14, 0.14, 0.42, x, y + 0.21, z, color, 8), pcyl(0.146, 0.146, 0.03, x, y + 0.13, z, PAINT.steel, 8), pcyl(0.146, 0.146, 0.03, x, y + 0.31, z, PAINT.steel, 8)];
const crate = (x, y, z, w, h, d, color = PAINT.crate, ry = 0) => [pb(w, h, d, x, y + h / 2, z, color, ry), pb(w + 0.02, 0.03, d + 0.02, x, y + h * 0.22, z, PAINT.oliveD, ry), pb(w + 0.02, 0.03, d + 0.02, x, y + h * 0.78, z, PAINT.oliveD, ry)];
// a wall of sandbags from (x0,z0) to (x1,z1), `rows` high
function sandbags(x0, z0, x1, z1, rows = 3, rng = Math.random) {
  const out = [], len = Math.hypot(x1 - x0, z1 - z0), n = Math.max(1, Math.round(len / 0.36)), ry = -Math.atan2(z1 - z0, x1 - x0);
  for (let r = 0; r < rows; r++) for (let i = 0; i < n - (r % 2); i++) { const t = (i + 0.5 + (r % 2) * 0.5) / n, k = 0.88 + rng() * 0.24;
    const g = new THREE.BoxGeometry(0.35, 0.13, 0.22, 2, 1, 1), p = g.attributes.position; for (let v = 0; v < p.count; v++) if (Math.abs(p.getX(v)) > 0.1) p.setY(v, p.getY(v) * 0.6);   // pinched ends
    g.rotateY(ry + (rng() - 0.5) * 0.12); g.translate(x0 + (x1 - x0) * t, 0.065 + r * 0.125, z0 + (z1 - z0) * t); out.push(paint(g, new THREE.Color(BAG).multiplyScalar(k))); }
  return out;
}
const jersey = (x, z, ry = 0) => { const g = profile([[-0.2, 0], [-0.2, 0.08], [-0.07, 0.24], [-0.05, 0.52], [0.05, 0.52], [0.07, 0.24], [0.2, 0.08], [0.2, 0]], 1.1, CONC); g.rotateY(ry); g.translate(x, 0, z); return g; };
const tent = (x, z, ry = 0, w = 1.1, len = 1.7) => { const out = [profile([[-w / 2, 0], [-w / 2, 0.22], [0, 0.78], [w / 2, 0.22], [w / 2, 0]], len, PAINT.canvas), pb(len + 0.06, 0.03, 0.05, 0, 0.785, 0, PAINT.canvasL),
  pb(0.02, 0.5, 0.3, len / 2 + 0.006, 0.25, 0, 0x3c3b28), pb(len * 0.9, 0.02, w * 0.9, 0, 0.012, 0, PAINT.wood)];
  for (const g of out) { g.rotateY(ry); g.translate(x, 0, z); } return out; };
const paintLine = (x, z, w, d, color = 0xc9c2a2) => pb(w, 0.012, d, x, 0.008, z, color);
function latticeMast(x, z, H, color = 0x8a8f8a) {   // three-legged mast with bracing, a red lamp goes on top
  const out = [], r0 = 0.3, r1 = 0.09, leg = (i, y) => { const a = (i * Math.PI * 2) / 3, r = r0 + (r1 - r0) * (y / H); return V(x + Math.cos(a) * r, y, z + Math.sin(a) * r); };
  for (let i = 0; i < 3; i++) out.push(pbar(leg(i, 0), leg(i, H), 0.045, color));
  const n = Math.round(H / 0.6); for (let k = 0; k < n; k++) { const y0 = (k * H) / n, y1 = ((k + 1) * H) / n; for (let i = 0; i < 3; i++) out.push(pbar(leg(i, y0), leg((i + 1) % 3, y1), 0.025, color), pbar(leg(i, y1), leg((i + 1) % 3, y1), 0.025, color)); }
  out.push(pb(0.7, 0.1, 0.7, x, 0.05, z, CONC_D), pcyl(0.02, 0.02, 0.8, x, H + 0.4, z, PAINT.steel, 5));
  return out;
}
// a dish: shallow bowl with a darker inside and a feed on a strut, tipped up and turned to ry
const dish = (x, y, z, r, ry) => { const g = kit.merge([pcyl(r, r * 0.3, r * 0.34, 0, 0, 0, 0xa4a8a2, 12), pcyl(r * 0.86, r * 0.86, 0.02, 0, r * 0.172, 0, 0x7d8280, 12), pcyl(0.015, 0.015, r * 0.7, 0, r * 0.5, 0, 0x2e3236, 4), pb(0.06, 0.06, 0.06, 0, r * 0.86, 0, 0x2e3236)]);
  g.rotateX(Math.PI / 2 - 0.5); g.rotateY(ry); g.translate(x, y, z); return g; };
const KITS = {
  // parked vehicles in marked bays, a fuel bowser, drums, a tyre stack
  motorpool(rng) { const P = [], cars = [];
    for (let i = 0; i <= 4; i++) P.push(paintLine(-2.5 + i * 1.25, -0.6, 0.06, 2.6)); P.push(paintLine(0, -1.9, 5.06, 0.06));
    ["truck", "truck-crates", "apc", "jeep"].forEach((k, i) => { if (rng() < 0.85) cars.push([k, -1.875 + i * 1.25, -0.75 + (rng() - 0.5) * 0.2, (rng() - 0.5) * 0.08, i === 2 ? PAINT.olive : rng() < 0.3 ? PAINT.sandD : PAINT.olive]); });
    cars.push(["jeep-gun", 1.4, 1.55, Math.PI / 2 + 0.1, PAINT.oliveD]);
    P.push(...barrel(-2.5, 1.2), ...barrel(-2.2, 1.35, PAINT.sandD), ...barrel(-2.42, 1.55), ...crate(-1.5, 0, 1.5, 0.6, 0.34, 0.4, PAINT.crate, 0.2));
    for (let k = 0; k < 3; k++) P.push(pcyl(0.17, 0.17, 0.11, -0.5, 0.055 + k * 0.11, 1.6, PAINT.rubber, 10));
    return { P, cars }; },
  // crates and pallets under a camouflage net, drums, ammunition boxes
  supply(rng) { const P = [];
    for (const [x, z] of [[-1.7, -1.1], [-0.6, -1.2], [-1.6, 0.1]]) { P.push(pb(0.9, 0.07, 0.8, x, 0.035, z, PAINT.wood)); const n = 1 + Math.floor(rng() * 3);
      for (let k = 0; k < n; k++) P.push(...crate(x + (rng() - 0.5) * 0.12, 0.07 + k * 0.33, z + (rng() - 0.5) * 0.1, 0.72 - k * 0.1, 0.32, 0.6 - k * 0.06, k % 2 ? 0x6e6240 : PAINT.crate, (rng() - 0.5) * 0.2)); }
    for (let i = 0; i < 7; i++) P.push(...barrel(0.7 + (i % 4) * 0.32, -1.5 + Math.floor(i / 4) * 0.32, i % 3 ? PAINT.oliveD : 0x6a5a40));
    P.push(...crate(1.9, 0, 0.6, 1.0, 0.3, 0.4, 0x5f6a44, 0.3), ...crate(1.85, 0.3, 0.62, 0.8, 0.26, 0.36, 0x6e6240, 0.2), ...crate(0.6, 0, 1.3, 0.5, 0.26, 0.36, PAINT.crate, -0.3));
    // camouflage net on poles over the pallets
    const nx = 6, nz = 5, net = new THREE.PlaneGeometry(3.3, 2.8, nx, nz); net.rotateX(-Math.PI / 2); const p = net.attributes.position;
    for (let i = 0; i < p.count; i++) { const eu = Math.abs(p.getX(i) / 1.65) > 0.99, ev = Math.abs(p.getZ(i) / 1.4) > 0.99; p.setY(i, eu && ev ? 1.3 : eu || ev ? 0.98 - rng() * 0.2 : 1.32 - rng() * 0.16); }   // pinned at the poles, sagging between
    const ng = net.toNonIndexed(), cols = [0x4c5a34, 0x5c6a3c, 0x6b6440, 0x3d4a2c].map((c) => new THREE.Color(c)), ca = new Float32Array(ng.attributes.position.count * 3);
    for (let i = 0; i < ng.attributes.position.count; i += 3) { const c = cols[Math.floor(rng() * cols.length)]; for (let j = 0; j < 3; j++) ca.set([c.r, c.g, c.b], (i + j) * 3); }
    ng.setAttribute("color", new THREE.BufferAttribute(ca, 3)); ng.translate(-1.15, 0, -0.55); P.push(ng);
    for (const [x, z] of [[-2.8, -1.95], [0.5, -1.95], [-2.8, 0.85], [0.5, 0.85]]) P.push(pcyl(0.03, 0.03, 1.3, x, 0.65, z, PAINT.steel, 5));
    return { P, cars: [["truck-crates", 1.9, -0.9, Math.PI, PAINT.olive]], double: true }; },
  // a row of ridge tents on duckboards, a mess table, a water bowser, a fire drum
  tents(rng) { const P = [...tent(-1.9, -0.9, Math.PI / 2), ...tent(-0.5, -0.9, Math.PI / 2), ...tent(0.9, -0.9, Math.PI / 2), ...tent(-1.2, 1.3, 0, 1.3, 2.2)];
    P.push(pb(1.2, 0.04, 0.5, 1.4, 0.42, 1.2, PAINT.wood), pb(0.06, 0.4, 0.4, 0.9, 0.2, 1.2, PAINT.wood), pb(0.06, 0.4, 0.4, 1.9, 0.2, 1.2, PAINT.wood), pb(1.2, 0.04, 0.16, 1.4, 0.24, 0.82, PAINT.wood), pb(1.2, 0.04, 0.16, 1.4, 0.24, 1.58, PAINT.wood));
    P.push(...barrel(2.4, 0.2, 0x4a4a46), pcyl(0.34, 0.34, 0.9, 2.3, 0.5, -1.0, PAINT.sandD, 10, "z"), pb(0.5, 0.14, 0.7, 2.3, 0.07, -1.0, PAINT.steel));
    for (let i = 0; i < 5; i++) P.push(pb(0.5, 0.025, 0.2, -1.9 + i * 0.7, 0.012, 0.2, PAINT.wood));
    return { P, cars: [] }; },
  // two fuel tanks in a bunded enclosure with pipework and a pump, drums outside
  fuel(rng) { const P = [];
    for (const z of [-0.75, 0.55]) { P.push(pcyl(0.46, 0.46, 2.3, -0.4, 0.66, z, PAINT.sandD, 12, "x"), pcyl(0.475, 0.475, 0.06, -1.1, 0.66, z, PAINT.oliveD, 12, "x"), pcyl(0.475, 0.475, 0.06, 0.3, 0.66, z, PAINT.oliveD, 12, "x"),
      pb(0.14, 0.3, 0.8, -1.2, 0.15, z, CONC_D), pb(0.14, 0.3, 0.8, 0.4, 0.15, z, CONC_D), pcyl(0.08, 0.08, 0.12, -0.4, 1.16, z, PAINT.steel, 8), pb(0.012, 0.16, 0.5, 0.76, 0.66, z, PAINT.hazard)); }
    P.push(pb(3.3, 0.22, 0.12, -0.4, 0.11, -1.5, CONC), pb(3.3, 0.22, 0.12, -0.4, 0.11, 1.3, CONC), pb(0.12, 0.22, 2.9, -2.05, 0.11, -0.1, CONC), pb(0.12, 0.22, 2.9, 1.25, 0.11, -0.1, CONC));
    P.push(pcyl(0.035, 0.035, 1.5, 0.95, 0.3, -0.1, PAINT.steel, 6, "z"), pb(0.3, 0.6, 0.3, 1.8, 0.3, -0.1, PAINT.olive), pb(0.32, 0.04, 0.32, 1.8, 0.62, -0.1, PAINT.steel), pbar(V(0.95, 0.3, -0.1), V(1.8, 0.3, -0.1), 0.05, PAINT.steel));
    for (let i = 0; i < 5; i++) P.push(...barrel(1.7 + (i % 3) * 0.31, 1.2 + Math.floor(i / 3) * 0.31, i % 2 ? PAINT.oliveD : 0x7a3a2a));
    return { P, cars: [["truck-fuel", 2.4, -1.35, Math.PI / 2, PAINT.olive]] }; },
  // a low concrete bunker with a firing slit behind sandbags, ammunition crates, a whip antenna
  bunker(rng) { const P = [profile([[-1.15, 0], [-0.95, 0.78], [0.95, 0.78], [1.15, 0]], 2.0, CONC_D), pb(2.06, 0.1, 2.0, 0, 0.83, 0, CONC), pb(1.3, 0.14, 0.03, 0, 0.52, 1.0, 0x16181a), pb(0.03, 0.14, 1.1, 1.06, 0.52, 0, 0x16181a),
      pb(0.5, 0.6, 0.06, -0.4, 0.3, -1.06, PAINT.steel), pbar(V(0.7, 0.88, -0.6), V(0.74, 2.2, -0.64), 0.02, PAINT.steel)];
    P.push(...sandbags(-1.5, 1.5, 1.5, 1.5, 3, rng), ...sandbags(1.55, 1.45, 1.55, -0.8, 3, rng), ...sandbags(-1.55, 1.45, -1.55, 0.2, 2, rng));
    P.push(...crate(-2.1, 0, -0.9, 0.7, 0.28, 0.4, PAINT.crate, 0.1), ...crate(-2.1, 0.28, -0.92, 0.6, 0.24, 0.36, 0x6e6240, -0.1), ...barrel(-2.2, -0.2), ...barrel(-1.9, -0.25, PAINT.sandD));
    return { P, cars: [["jeep", 2.4, -1.0, 0.3, PAINT.olive]] }; },
  // signals: equipment shelter, generator, a dish on a mount, cable drums and a tall lattice mast
  comms(rng) { const P = [pb(1.7, 0.95, 1.0, -0.6, 0.55, -0.9, PAINT.olive), pb(1.74, 0.05, 1.04, -0.6, 1.05, -0.9, PAINT.oliveD), pb(1.7, 0.08, 1.0, -0.6, 0.04, -0.9, PAINT.steel), pb(0.5, 0.7, 0.02, -1.0, 0.5, -0.39, PAINT.oliveD)];
    for (let i = 0; i < 6; i++) P.push(pb(0.03, 0.9, 0.02, -1.35 + i * 0.3, 0.55, -0.395, PAINT.oliveD));
    P.push(pb(0.8, 0.5, 0.5, 1.0, 0.3, -1.0, PAINT.sandD), pb(0.84, 0.04, 0.54, 1.0, 0.57, -1.0, PAINT.steel), pcyl(0.03, 0.03, 0.4, 1.3, 0.75, -1.0, PAINT.steel, 5));
    P.push(pcyl(0.05, 0.07, 0.8, -1.9, 0.4, 0.8, PAINT.steel, 6), dish(-1.9, 1.0, 0.8, 0.5, 2.5));
    P.push(pcyl(0.24, 0.24, 0.3, 1.6, 0.24, 0.9, PAINT.wood, 10, "x"), pcyl(0.2, 0.2, 0.26, 1.2, 0.2, 1.3, PAINT.wood, 10, "x"), ...crate(0.2, 0, 1.2, 0.6, 0.3, 0.4, PAINT.crate, 0.4));
    P.push(...latticeMast(0.1, 0.1, 5.2), dish(0.25, 4.2, 0.0, 0.28, 1.9), dish(0.0, 3.5, 0.0, 0.24, -2.2), pb(0.28, 0.5, 0.06, 0.1, 4.7, 0.16, 0xa4a8a2));
    return { P, cars: [], lamp: [0.1, 6.05, 0.1] }; },
};
// what stands where: fixed = always there (local x, z from the base centre); slots = on building lot i while it is free
const DRESS = {
  core: { fixed: [["tents", 7.4, -3.5], ["fuel", 6.9, 3.2]], slots: ["motorpool", "supply", "bunker", null] },
  edge: { fixed: [["comms", 4.7, 3.4]], slots: ["bunker", "motorpool"] },
  yard: { fixed: [["motorpool", 7.3, -2.6], ["supply", -6.0, 3.4], ["tents", 1.2, 3.1]], slots: ["tents", "supply"] },
  lab: { fixed: [["comms", 3.9, -1.7], ["fuel", -3.2, 2.6, 0.62]], slots: ["motorpool"] },
};

export function buildWorld(scene, zones, { low = false } = {}) {
  const rng = lcg(12345), Q = low ? 0.55 : 1;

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
      if (inZone(zones, x, z, 2.2)) c.lerp(dirt, 0.5);                                         // trampled ground around the walls
    }
    colors.set([c.r, c.g, c.b], i * 3);
  }
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3)); geo.computeVertexNormals();
  const gTex = groundTex(); gTex.repeat.set(W / 7, D / 7);
  const ground = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, map: gTex, roughness: 0.96, metalness: 0 }));
  ground.receiveShadow = true; scene.add(ground);

  // river: wide, waving, with foam lines
  const riverGeo = new THREE.PlaneGeometry(9.6, 240, 1, 1); riverGeo.rotateX(-Math.PI / 2);
  const nA = waterNormals(128, 1), nB = waterNormals(128, 2); nA.repeat.set(3, 60); nB.repeat.set(4.5, 90);
  const riverM = new THREE.MeshPhysicalMaterial({ color: 0x21586a, roughness: 0.14, metalness: 0.05, transparent: true, opacity: 0.93,
    emissive: 0x062431, normalMap: nA, normalScale: new THREE.Vector2(0.55, 0.55), clearcoat: 1, clearcoatRoughness: 0.05,
    clearcoatNormalMap: nB, clearcoatNormalScale: new THREE.Vector2(0.4, 0.4) });
  const river = new THREE.Mesh(riverGeo, riverM); river.position.set(RIVER_X, -0.25, 0); river.receiveShadow = true; scene.add(river);
  // foam along both banks: a soft broken line that drifts with the current
  const foamTex = (() => { const cv = document.createElement("canvas"); cv.width = 64; cv.height = 256; const x = cv.getContext("2d");
    for (let i = 0; i < 220; i++) { x.fillStyle = `rgba(255,255,255,${0.2 + rng() * 0.5})`; x.beginPath(); x.ellipse(8 + rng() * 48 * rng(), rng() * 256, 1 + rng() * 4, 2 + rng() * 6, 0, 0, 7); x.fill(); }
    const t = new THREE.CanvasTexture(cv); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(1, 30); return t; })();
  [-1, 1].forEach((side) => { const f = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 240), new THREE.MeshBasicMaterial({ map: foamTex, transparent: true, opacity: 0.5, depthWrite: false }));
    f.rotation.x = -Math.PI / 2; if (side > 0) f.rotation.z = Math.PI; f.position.set(RIVER_X + side * 3.25, -0.235, 0); scene.add(f); });

  // roads: worn asphalt slabs; lamps on whichever side is clear of the bases
  const roadSide = mat(0x4a4640, { roughness: 1 }), rtV = roadTex("v"), rtU = roadTex("u"), lampPos = [];
  ROADS.forEach(([x, z, w, d], i) => {
    const along = d > w, len = along ? d : w, t = (along ? rtV : rtU).clone(); t.needsUpdate = true; if (along) t.repeat.set(1, len / 4.4); else t.repeat.set(len / 4.4, 1);
    const top = new THREE.MeshStandardMaterial({ map: t, roughness: 0.95 });
    const r = new THREE.Mesh(new THREE.BoxGeometry(w, 0.12, d), [roadSide, roadSide, top, roadSide, roadSide, roadSide]); r.position.set(x, -0.18 + i * 0.003, z); r.receiveShadow = true; scene.add(r);
    for (let k = -len / 2 + 1; k < len / 2; k += 4.4) {
      if (Math.abs(along ? x : x + k) > 34) continue;   // lamps only near the bases, not along the long run-outs
      const a = [x + (along ? w / 2 + 0.4 : k), z + (along ? k : d / 2 + 0.4)], b = [x - (along ? w / 2 + 0.4 : -k), z - (along ? -k : d / 2 + 0.4)];
      const ok = (p) => !inZone(zones, p[0], p[1], 0.9) && Math.abs(p[0] - RIVER_X) > 4.4 && harbourDist(p[0], p[1]) > 0.8 && ROADS.every(([rx, rz, rw, rd], j) => j === i || Math.abs(p[0] - rx) > rw / 2 + 0.2 || Math.abs(p[1] - rz) > rd / 2 + 0.2);
      if (ok(a)) lampPos.push([...a, along ? Math.PI : Math.PI / 2]); else if (ok(b)) lampPos.push([...b, along ? 0 : -Math.PI / 2]);   // third value: turn the arm towards the road
    }
  });
  // dirt track to the fields: a ribbon over the levelled ground
  { const tt = trackTex(), P = [];
    for (const tr of TRACKS) for (let i = 1; i < tr.length; i++) { const [ax, az] = tr[i - 1], [bx2, bz] = tr[i], len = Math.hypot(bx2 - ax, bz - az), g = new THREE.PlaneGeometry(2.2, len + 1.2, 1, Math.ceil(len / 2)); g.rotateX(-Math.PI / 2);
      const uv = g.attributes.uv; for (let k = 0; k < uv.count; k++) uv.setY(k, uv.getY(k) * (len / 4)); g.rotateY(Math.atan2(bx2 - ax, bz - az)); g.translate((ax + bx2) / 2, -0.135, (az + bz) / 2); P.push(g); }
    const track = new THREE.Mesh(kit.merge(P), new THREE.MeshStandardMaterial({ map: tt, transparent: true, roughness: 1, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })); track.receiveShadow = true; scene.add(track); }

  // bridge: timber deck on steel stringers, side trusses, concrete piers and abutments
  { const P = [], ST = 0x5d6456, STD = 0x474d42;
    for (let i = 0; i < 31; i++) P.push(pb(0.29, 0.07, 2.5, -4.5 + i * 0.3, 0.115, 0, [0x7a6646, 0x6e5c40, 0x84704e][i % 3]));
    for (const z of [-0.9, 0, 0.9]) P.push(pb(9.3, 0.16, 0.14, 0, 0, z, STD));
    for (const z of [-1.3, 1.3]) { P.push(pb(9.4, 0.1, 0.12, 0, 0.14, z, ST), pb(9.4, 0.1, 0.12, 0, 1.0, z, ST));
      for (let k = 0; k <= 6; k++) { const x = -4.65 + k * 1.55; P.push(pb(0.1, 0.86, 0.1, x, 0.57, z, ST)); if (k < 6) P.push(pbar(V(x, 0.16, z), V(x + 1.55, 0.98, z), 0.06, STD), pbar(V(x, 0.98, z), V(x + 1.55, 0.16, z), 0.06, STD)); }
      P.push(pb(9.2, 0.1, 0.06, 0, 0.2, z * 0.92, 0x8a8a80)); }
    for (const x of [-1.6, 1.6]) P.push(pb(0.7, 0.9, 2.9, x, -0.5, 0, CONC), pb(0.9, 0.14, 3.1, x, -0.07, 0, CONC_D));
    for (const x of [-4.75, 4.75]) P.push(pb(0.9, 0.7, 3.2, x, -0.3, 0, CONC));
    const bridge = vcMesh(P); bridge.position.set(RIVER_X, 0.05, -2); scene.add(bridge); }

  // street lamps: pole, arm and head in one instanced mesh, the lit lens in another; pools of light on the ground at night
  const bulbM = new THREE.MeshStandardMaterial({ color: 0x3a3320, emissive: 0xffd58a, emissiveIntensity: 2 });
  const windowM = new THREE.MeshStandardMaterial({ color: 0x2e3438, emissive: 0xffd9a0, emissiveIntensity: 0 });   // lit windows: softer than lamps
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), sv = new THREE.Vector3(), pv = new THREE.Vector3(), eul = new THREE.Euler();
  const lampGeo = kit.merge([pcyl(0.04, 0.065, 2.4, 0, 1.2, 0, 0x2f3336, 6), pb(0.16, 0.18, 0.16, 0, 0.09, 0, 0x3a3e40), pbar(V(0, 2.36, 0), V(0.5, 2.5, 0), 0.05, 0x2f3336), pb(0.34, 0.06, 0.16, 0.56, 2.5, 0, 0x2f3336)]);
  const poles = new THREE.InstancedMesh(lampGeo, kit.VC.flat, lampPos.length), bulbs = new THREE.InstancedMesh(new THREE.BoxGeometry(0.26, 0.03, 0.11), bulbM, lampPos.length);
  lampPos.forEach(([x, z, ry], i) => { q.setFromEuler(eul.set(0, ry, 0)); poles.setMatrixAt(i, m4.compose(pv.set(x, -0.15, z), q, sv.set(1, 1, 1)));
    bulbs.setMatrixAt(i, m4.compose(pv.set(x + Math.cos(ry) * 0.56, 2.31, z - Math.sin(ry) * 0.56), q, sv.set(1, 1, 1))); });
  poles.castShadow = true; scene.add(poles, bulbs);
  const glowTex = (() => { const cv = document.createElement("canvas"); cv.width = cv.height = 64; const x = cv.getContext("2d"); const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, "rgba(255,213,138,.55)"); g.addColorStop(0.4, "rgba(255,213,138,.2)"); g.addColorStop(1, "rgba(255,213,138,0)"); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(cv); })();
  const glowM = (opacity) => new THREE.MeshBasicMaterial({ map: glowTex, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending, fog: false });
  const poolGeo = new THREE.PlaneGeometry(3.4, 3.4); poolGeo.rotateX(-Math.PI / 2);
  const pool = new THREE.InstancedMesh(poolGeo, glowM(1), lampPos.length);
  lampPos.forEach(([x, z, ry], i) => pool.setMatrixAt(i, m4.makeTranslation(x + Math.cos(ry) * 0.6, -0.1, z - Math.sin(ry) * 0.6)));
  scene.add(pool);
  // halos in mist: quads that face the (fixed) camera, around every lamp head
  const haloGeo = new THREE.PlaneGeometry(1, 1); haloGeo.lookAt(new THREE.Vector3(1, 1, 1));
  const haloPts = lampPos.map(([x, z, ry]) => [x + Math.cos(ry) * 0.56, 2.3, z - Math.sin(ry) * 0.56, 2.4]);

  // base plateaus: rock footing, concrete retaining wall, slab top, perimeter wall with wire, watchtowers, gate
  const slabTex = concreteTex(true, 3), earthTex = concreteTex(false, 8), wallTex = concreteTex(true, 5);
  const statusM = { ok: new THREE.MeshStandardMaterial({ color: 0x0a2a08, emissive: 0x7fe35c, emissiveIntensity: 1.6 }), alert: new THREE.MeshStandardMaterial({ color: 0x300a04, emissive: 0xff5a3c, emissiveIntensity: 1.8 }) };
  const redM = new THREE.MeshStandardMaterial({ color: 0x330000, emissive: 0xff3020, emissiveIntensity: 2 });
  const footRocks = [], dressing = {}, parked = [];
  const park = (group, kind, x, y, z, ry, color) => { const v = VEHICLES[kind](0xb9b69a, { color }); v.root.position.set(x, y, z); v.root.rotation.y = ry; v.root.scale.setScalar(0.92); lightsOff(v.root); group.add(v.root); parked.push(v); };
  for (const [key, z] of Object.entries(zones)) {
    const g = new THREE.Group(); g.position.set(z.x, 0, z.z); const top = z.h - 0.2, gate = GATES[key], P = [], lamps = [], status = [], reds = [];
    const hh = z.h / 3, wallC = key === "lab" ? 0x7c8088 : 0x86887c, wallD = key === "lab" ? 0x666a72 : 0x6e7066;
    for (let i = 0; i < 2; i++) { const inset = i * 0.35; P.push(shade(at(new THREE.BoxGeometry(z.w + 1.2 - inset, hh, z.d + 1.2 - inset, 10, 1, 8), 0, -0.3 + hh * (i + 0.5), 0), i ? 0x625a50 : 0x544c44, i ? 0x6e665a : 0x625a50, 0.1, rng)); }
    const tex = (src, rx, ry) => { const t = src.clone(); t.needsUpdate = true; t.repeat.set(rx, ry); return t; };
    const rh = hh + 0.1, retain = new THREE.Mesh(new THREE.BoxGeometry(z.w + 0.5, rh, z.d + 0.5), [0, 1, 2, 3, 4, 5].map((f) => mat(0x9a9a90, { map: tex(wallTex, (f < 2 ? z.d : z.w) / 4, rh / 4), roughness: 0.95 })));
    retain.position.y = z.h - 0.206 - rh / 2; retain.castShadow = retain.receiveShadow = true; g.add(retain);
    const slab = new THREE.Mesh(new THREE.PlaneGeometry(z.w, z.d), mat(new THREE.Color(z.color).multiplyScalar(1.55), { map: tex(key === "yard" ? earthTex : slabTex, z.w / 4, z.d / 4), roughness: 0.93 }));
    slab.rotation.x = -Math.PI / 2; slab.position.y = z.h - 0.2; slab.receiveShadow = true; g.add(slab);
    // boulders along the foot of the cliff
    for (let i = 0; i < Math.round((z.w + z.d) * 0.9 * Q); i++) { const s = Math.floor(rng() * 4), t = (rng() - 0.5), ox = s < 2 ? t * (z.w + 1) : (s === 2 ? -1 : 1) * (z.w / 2 + 0.7 + rng() * 0.3), oz = s < 2 ? (s ? 1 : -1) * (z.d / 2 + 0.7 + rng() * 0.3) : t * (z.d + 1);
      if (Math.abs(z.x + ox - RIVER_X) > 3.4 && roadDist(z.x + ox, z.z + oz) > 0.7 && !(gate && Math.abs((gate.side.endsWith("z") ? z.x + ox : z.z + oz) - gate.at) < 1.6)) footRocks.push([z.x + ox, z.z + oz, 0.35 + rng() * 0.7]); }
    // perimeter, built per side in a frame where the wall runs along x and "outside" is +z
    const sides = [["+z", z.w, 0, 0, z.d / 2], ["-z", z.w, Math.PI, 0, -z.d / 2], ["+x", z.d, Math.PI / 2, z.w / 2, 0], ["-x", z.d, -Math.PI / 2, -z.w / 2, 0]];
    for (const [side, len, ry, sx, sz] of sides) {
      const S = [], wh = 0.72, segs = [];
      const gl = gate && gate.side === side ? (side === "+z" ? gate.at - z.x : side === "-z" ? -(gate.at - z.x) : side === "+x" ? -(gate.at - z.z) : gate.at - z.z) : null;
      if (gl != null) segs.push([-len / 2 + 0.45, gl - GW / 2 - 0.25], [gl + GW / 2 + 0.25, len / 2 - 0.45]); else segs.push([-len / 2 + 0.45, len / 2 - 0.45]);
      for (const [a, b] of segs) { if (b - a < 0.1) continue; const cx = (a + b) / 2, L = b - a;
        S.push(pb(L, wh, 0.26, cx, wh / 2, 0, wallC), pb(L, 0.07, 0.36, cx, wh + 0.035, 0, wallD), pb(L, 0.12, 0.32, cx, 0.06, 0, wallD));
        const n = Math.max(1, Math.round(L / 2.4)); for (let k = 0; k <= n; k++) { const x = a + (L * k) / n; S.push(pb(0.3, wh + 0.1, 0.42, x, (wh + 0.1) / 2, 0, wallD));
          S.push(pbar(V(x, wh + 0.05, 0), V(x, wh + 0.36, 0.2), 0.04, 0x33363a)); }                                   // wire brackets lean outwards
        S.push(pb(L, 0.025, 0.025, cx, wh + 0.33, 0.185, 0x2a2c2e), pb(L, 0.025, 0.025, cx, wh + 0.21, 0.105, 0x2a2c2e)); }
      if (gl != null) {   // gate: lamp posts, a raised boom, guard hut and sandbags inside, barriers outside
        for (const s of [-1, 1]) { const x = gl + s * (GW / 2 + 0.25); S.push(pb(0.5, 1.5, 0.5, x, 0.75, 0, wallD), pb(0.6, 0.08, 0.6, x, 1.54, 0, wallC), pb(0.16, 0.12, 0.16, x, 1.64, 0, 0x2f3336)); lamps.push([x, 1.74, 0, side, len, ry, sx, sz]); }
        const bxp = gl - GW / 2 - 0.02; S.push(pb(0.16, 0.9, 0.16, bxp, 0.45, 0.42, 0x2f3336));
        for (let k = 0; k < 6; k++) S.push(pbar(V(bxp + 0.02 + k * 0.1, 0.86 + k * 0.3, 0.42), V(bxp + 0.12 + k * 0.1, 1.16 + k * 0.3, 0.42), 0.07, k % 2 ? 0xc23a2a : 0xe6e2d6));
        const hs = gl + GW / 2 + 2.3 > len / 2 - 0.8 ? -1 : 1, hx = gl + hs * (GW / 2 + 1.25), bg = gl - hs * (GW / 2 + 0.3);   // hut on the roomier side, sandbags opposite
        S.push(pb(0.9, 1.0, 0.8, hx, 0.5, -0.85, PAINT.olive), pb(1.06, 0.07, 0.96, hx, 1.035, -0.85, PAINT.oliveD), pb(0.5, 0.3, 0.02, hx, 0.68, -0.44, 0x1c2428), pb(0.02, 0.3, 0.4, hx - hs * 0.455, 0.68, -0.85, 0x1c2428));
        S.push(...sandbags(bg, -0.5, bg - hs * 1.6, -0.5, 3, rng), ...sandbags(bg - hs * 0.05, -0.55, bg - hs * 0.05, -1.5, 3, rng));
        S.push(jersey(gl - GW / 2 - 0.9, RAMP + 0.5, 0.2), jersey(gl + GW / 2 + 0.9, RAMP + 0.3, -0.25));
        S[S.length - 1].translate(0, -top - 0.14, 0); S[S.length - 2].translate(0, -top - 0.14, 0);                  // these two stand on the road below
      }
      for (const s of S) { s.rotateY(ry); s.translate(sx, top, sz); P.push(s); }
    }
    for (const l of lamps) { const [x, y, , , , ry, sx, sz] = l, p = new THREE.Vector3(x, y, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), ry); l.length = 0; l.push(p.x + sx, top + y, p.z + sz); }
    if (gate) {   // ramp from the road up through the cliffs to the gate: a wedge, solid underneath, with kerbs
      const len = RAMP, prof = new THREE.Shape();
      prof.moveTo(0, -0.15); prof.lineTo(len, -0.15); prof.lineTo(len, top); prof.lineTo(len - 0.05, top); prof.lineTo(0, -0.1); prof.lineTo(0, -0.15);
      const rg = new THREE.ExtrudeGeometry(prof, { depth: GW, bevelEnabled: false }); rg.translate(-len, 0, -GW / 2);
      const kerbs = [-1, 1].map((s) => { const k = new THREE.Shape(); k.moveTo(0, -0.15); k.lineTo(len, -0.15); k.lineTo(len, top + 0.12); k.lineTo(0, 0.02); const e = new THREE.ExtrudeGeometry(k, { depth: 0.14, bevelEnabled: false }); e.translate(-len, 0, s * (GW / 2 + 0.07) - 0.07); return paint(e, wallD); });
      const [gx, gz] = gateLine(gate, z), [dx, dz] = sideDir(gate.side);
      for (const r of [paint(rg, 0x8c8c82), ...kerbs]) { r.rotateY(Math.atan2(dz, -dx)); r.translate(gx - z.x, 0, gz - z.z); P.push(r); }   // local -x -> outward
    }
    // corner watchtowers: concrete base, railed platform under a roof, a searchlight and a status lamp
    for (const [cx, cz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { const x = cx * z.w / 2, zz = cz * z.d / 2, T = [];
      T.push(pb(1.0, 1.25, 1.0, 0, 0.625, 0, wallC), pb(1.1, 0.14, 1.1, 0, 0.07, 0, wallD), pb(1.36, 0.1, 1.36, 0, 1.3, 0, wallD));
      for (const [px, pz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) T.push(pb(0.09, 1.0, 0.09, px * 0.6, 1.85, pz * 0.6, 0x3a3e40));
      for (const [w, d, px, pz] of [[1.29, 0.07, 0, 0.61], [1.29, 0.07, 0, -0.61], [0.07, 1.29, 0.61, 0], [0.07, 1.29, -0.61, 0]]) T.push(pb(w, 0.4, d, px, 1.55, pz, PAINT.oliveD));
      const roof = new THREE.ConeGeometry(1.12, 0.34, 4, 1); roof.rotateY(Math.PI / 4); T.push(paint(at(roof, 0, 2.52, 0), 0x4a5040), pb(1.6, 0.05, 1.6, 0, 2.35, 0, 0x3e4438));
      T.push(pb(0.2, 0.18, 0.2, cx * 0.5, 1.84, cz * 0.5, 0x2f3336), pbar(V(-cx * 0.62, 0.1, -cz * 0.3), V(-cx * 0.62, 1.3, -cz * 0.3), 0.04, 0x3a3e40));
      for (const t of T) { t.translate(x, top, zz); P.push(t); }
      status.push(bx(0.12, 0.12, 0.12, x, top + 2.76, zz)); lamps.push([x + cx * 0.61, top + 1.84, zz + cz * 0.61]);
    }
    // fixed dressing and floodlights
    const D = DRESS[key] || { fixed: [], slots: [] };
    const addKit = (name, lx, lz, into, scale = 1) => { const k = KITS[name](rng), grp = new THREE.Group(); grp.position.set(lx, top, lz); grp.scale.setScalar(scale); grp.add(vcMesh(k.P));
      for (const [kind, x, vz, ry, color] of k.cars) park(grp, kind, x, 0, vz, ry, color); if (k.lamp) reds.push(bx(0.14, 0.14, 0.14, lx + k.lamp[0] * scale, top + k.lamp[1] * scale, lz + k.lamp[2] * scale)); into.add(grp); return grp; };
    for (const [name, lx, lz, sc] of D.fixed) addKit(name, lx, lz, g, sc || 1);
    dressing[key] = D.slots.map((name, i) => { if (!name) return null; const [wx, wz] = slotPos(z, i); if (wz - z.z + 2.5 > z.d / 2 - 0.5) return null; const grp = addKit(name, wx - z.x, wz - z.z, g); return grp; });
    // painted lot corners where buildings go
    for (let i = 0; i < 4; i++) { const [wx, wz] = slotPos(z, i), lx = wx - z.x, lz = wz - z.z; if (lz + 2.9 > z.d / 2 - 0.3 || lx + 3.3 > z.w / 2) continue;
      for (const [cx, cz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) P.push(pb(0.7, 0.012, 0.07, lx + cx * 2.95, top + 0.008, lz + cz * 2.85, 0xb9a54a), pb(0.07, 0.012, 0.7, lx + cx * 3.26, top + 0.008, lz + cz * 2.54, 0xb9a54a)); }
    for (const [cx, cz] of [[-1, 1], [1, -1]]) { const x = cx * (z.w / 2 - 1.1), zz = cz * (z.d / 2 - 1.1);   // two floodlight masts per base
      P.push(pcyl(0.05, 0.08, 3.6, x, top + 1.8, zz, 0x2f3336, 6), pb(0.5, 0.08, 0.12, x, top + 3.62, zz, 0x2f3336), pb(0.3, 0.2, 0.3, x, top + 0.1, zz, CONC_D)); lamps.push([x - 0.16, top + 3.55, zz], [x + 0.16, top + 3.55, zz]); haloPts.push([x + z.x, top + 3.6, zz + z.z, 3.2]); }
    const wall = vcMesh(P); g.add(wall);
    g.add(new THREE.Mesh(kit.merge(lamps.map(([x, y, zz]) => bx(0.14, 0.1, 0.14, x, y, zz))), bulbM));
    g.add(new THREE.Mesh(kit.merge(status), key === "edge" ? statusM.alert : statusM.ok)); if (reds.length) g.add(new THREE.Mesh(kit.merge(reds), redM));
    scene.add(g); z.top = top;
  }
  // harbour: concrete quay with fenders, bollards and crane rails, lane paint, container stacks, a harbour office and
  // light masts. One painted mesh, one textured deck top, one mesh of lamp lenses (they share the street lamp material,
  // so they come on with the other lamps). The crane, ships and trucks are in harbour.js.
  const harbourPool = (() => { const H = HARBOUR, w = H.x1 - H.x0, d = H.z1 - H.z0, cx = (H.x0 + H.x1) / 2, cz = (H.z0 + H.z1) / 2, y = H.y, hr = lcg(77);
    const P = [pb(w, 0.65, d, cx, y - 0.327, cz, 0x86887c), pb(0.24, 0.06, d, H.x0 + 0.12, y + 0.03, cz, 0x9c9c92), pb(0.05, 0.012, d - 0.4, H.x0 + 0.36, y + 0.006, cz, PAINT.hazard),
      pb(w, 0.08, 0.14, cx, y + 0.04, H.z1 - 0.07, CONC), pb(0.14, 0.08, d, H.x1 - 0.07, y + 0.04, cz, CONC)], L = [];
    for (const z of [20.3, 21.7, 23.4, 25.1, 26.6, 27.9]) P.push(pb(0.12, 0.32, 0.46, H.x0 - 0.06, y - 0.2, z, PAINT.rubber));                 // fenders on the quay wall
    for (const z of [20.0, 21.2, 25.7, 26.9, 28.05]) P.push(pcyl(0.07, 0.09, 0.16, H.x0 + 0.3, y + 0.08, z, 0x2f3336, 8), pcyl(0.1, 0.1, 0.04, H.x0 + 0.3, y + 0.17, z, 0x2f3336, 8));   // bollards
    for (const x of H.legX) P.push(pb(0.08, 0.02, d, x, y + 0.01, cz, 0x55595c));                                                              // crane rails
    for (const x of [9.15, 10.35]) P.push(pb(0.05, 0.01, 7.4, x, y + 0.006, 23.3, PAINT.hazard));                                              // truck lane under the crane
    for (const x of [10.75, 11.35, 11.95]) P.push(pb(0.03, 0.01, 1.3, x - 0.29, y + 0.006, H.craneZ, 0xd9d4c2), pb(0.03, 0.01, 1.3, x + 0.29, y + 0.006, H.craneZ, 0xd9d4c2),
      pb(0.6, 0.01, 0.03, x, y + 0.006, H.craneZ - 0.64, 0xd9d4c2), pb(0.6, 0.01, 0.03, x, y + 0.006, H.craneZ + 0.64, 0xd9d4c2));                // set-down bays
    // stacked containers (ribbed sides, darker rails top and bottom)
    const CC = [0x8a4a32, 0x5d6b3c, 0xa8996c, 0x5a6e7a, 0x7a7d80, 0x6e3a2e, 0x4f5f52];
    const box = (x, yb, z, c) => { P.push(pb(0.5, 0.5, 1.16, x, yb + 0.25, z, c), pb(0.52, 0.04, 1.18, x, yb + 0.02, z, 0x3a3c3a), pb(0.52, 0.04, 1.18, x, yb + 0.48, z, new THREE.Color(c).multiplyScalar(0.75)));
      for (let k = -2; k <= 2; k++) P.push(pb(0.52, 0.4, 0.03, x, yb + 0.25, z + k * 0.22, new THREE.Color(c).multiplyScalar(0.85))); };
    for (const [x, z] of [[11.3, 25.45], [11.9, 25.45], [11.3, 26.65], [11.9, 26.65], [14.75, 23.7], [15.35, 23.7], [15.95, 23.7], [14.75, 24.9], [15.35, 24.9], [15.95, 24.9], [14.75, 26.1], [15.35, 26.1], [15.95, 26.1], [15.35, 27.3], [15.95, 27.3]]) {
      const n = 1 + Math.floor(hr() * (x > 14 ? 3 : 2)); for (let k = 0; k < n; k++) box(x, y + k * 0.5, z, CC[Math.floor(hr() * CC.length)]); }
    // harbour office: two floors, flat roof with a parapet, plant and an aerial; lit windows on the sides the camera sees
    P.push(pb(1.7, 0.72, 1.6, 15.35, y + 0.36, 20.8, 0xc9c7bc), pb(1.76, 0.06, 1.66, 15.35, y + 0.75, 20.8, 0x8f8f86), pb(1.3, 0.56, 1.24, 15.2, y + 1.06, 20.72, 0xd4d2c6),
      pb(1.36, 0.06, 1.3, 15.2, y + 1.37, 20.72, 0x8f8f86), pb(0.36, 0.2, 0.3, 15.45, y + 1.5, 20.5, 0xa9aca2), pcyl(0.015, 0.015, 0.9, 14.75, y + 1.85, 20.4, PAINT.steel, 4),
      pb(0.34, 0.46, 0.03, 14.9, y + 0.23, 21.615, 0x3a3e40), pb(0.6, 0.04, 0.34, 14.9, y + 0.5, 21.75, 0x8f8f86), pb(1.76, 0.1, 0.02, 15.35, y + 0.66, 21.615, 0x2f6f8a));
    const W = [];
    for (const x of [15.45, 15.85]) W.push(bx(0.28, 0.2, 0.02, x, y + 0.42, 21.615));
    for (const z of [20.3, 20.8, 21.3]) W.push(bx(0.02, 0.2, 0.3, 16.215, y + 0.42, z));
    W.push(bx(1.1, 0.2, 0.02, 15.2, y + 1.08, 21.35), bx(0.02, 0.2, 1.0, 15.855, y + 1.08, 20.72));
    scene.add(new THREE.Mesh(kit.merge(W), windowM));
    // light masts at the corners, heads turned towards the quay
    const masts = [[7.95, 28.05], [16.3, 28.05], [16.3, 22.45], [7.95, 21.0]], pools = [[10.4, H.craneZ, 1.5]];
    for (const [x, z] of masts) { const a = Math.atan2(cz - z, cx - x), hx = x + Math.cos(a) * 0.22, hz = z + Math.sin(a) * 0.22;
      P.push(pb(0.3, 0.14, 0.3, x, y + 0.07, z, CONC_D), pcyl(0.045, 0.07, 3.3, x, y + 1.65, z, 0x2f3336, 6), pb(0.5, 0.06, 0.14, hx, y + 3.32, hz, 0x2f3336, -a));
      for (const s of [-1, 1]) L.push(bx(0.16, 0.06, 0.12, hx - Math.sin(a) * s * 0.14, y + 3.27, hz + Math.cos(a) * s * 0.14, -a));
      pools.push([x + Math.cos(a) * 1.4, z + Math.sin(a) * 1.4, 1.6]); haloPts.push([hx, y + 3.3, hz, 3.2]); }
    // a lifebuoy on a post at the quay edge
    const ring = new THREE.TorusGeometry(0.13, 0.035, 6, 14); ring.rotateY(Math.PI / 2); ring.translate(H.x0 + 0.42, y + 0.42, 22.0); P.push(paint(ring, 0xc8642a), pb(0.05, 0.55, 0.05, H.x0 + 0.46, y + 0.27, 22.0, 0x5a5e60));
    const harbour = vcMesh(P); scene.add(harbour);
    const top = new THREE.Mesh(new THREE.PlaneGeometry(w, d), mat(0xb9b9ae, { map: (() => { const t = slabTex.clone(); t.needsUpdate = true; t.repeat.set(w / 4, d / 4); return t; })(), roughness: 0.93 }));
    top.rotation.x = -Math.PI / 2; top.position.set(cx, y + 0.002, cz); top.receiveShadow = true; scene.add(top);
    scene.add(new THREE.Mesh(kit.merge(L), bulbM));
    const hp = new THREE.InstancedMesh(poolGeo, glowM(1), pools.length);
    pools.forEach(([x, z, s], i) => hp.setMatrixAt(i, m4.compose(pv.set(x, y + 0.02, z), q.identity(), sv.set(s, 1, s)))); scene.add(hp);
    return hp; })();

  const halo = new THREE.InstancedMesh(haloGeo, glowM(0), haloPts.length);
  haloPts.forEach(([x, y, z, s], i) => halo.setMatrixAt(i, m4.compose(pv.set(x, y, z), q.identity(), sv.set(s, s, s)))); halo.renderOrder = 3; scene.add(halo);

  // scatter helpers: keep things off bases, roads, the track, the fields and the river
  const clear = (x, z, pad) => Math.abs(x - RIVER_X) > 4.6 + bank(z) && !inZone(zones, x, z, pad) && levelled(x, z) < 0.15;
  const spots = (n, pad, test = () => true) => { const out = []; let guard = 0; n = Math.round(n * Q);
    while (out.length < n && guard++ < n * 30) { const x = (rng() - 0.5) * 150, z = (rng() - 0.5) * 120;
      if (!clear(x, z, pad) || !test(x, z)) continue; out.push([x, z, height(x, z) - 0.35]); }
    return out; };
  const tint = new THREE.Color();
  // instanced scatter of one geometry: list of [x, z, y], per-instance turn, size and a slight colour shift
  function scatter(geo, material, list, { sMin = 0.8, sMax = 1.4, sy = 0, tilt = 0, hue = 0.03, lum = 0.14, sink = 0, cast = true, mul = 1 } = {}) {
    const m = new THREE.InstancedMesh(geo, material, list.length);
    list.forEach(([x, z, y, sIn], i) => { const s = sIn || sMin + rng() * (sMax - sMin); q.setFromEuler(eul.set((rng() - 0.5) * tilt, rng() * 6.28, (rng() - 0.5) * tilt));
      m.setMatrixAt(i, m4.compose(pv.set(x, y - sink * s, z), q, sv.set(s, s * (1 + (rng() - 0.5) * sy), s)));
      m.setColorAt(i, tint.setRGB(1 + (rng() - 0.5) * hue * 4, 1 + (rng() - 0.5) * hue * 2, 1 - rng() * hue * 3).multiplyScalar((1 - lum / 2 + rng() * lum) * mul)); });
    m.castShadow = cast; m.receiveShadow = true; scene.add(m); return m;
  }
  const plantM = (sw, fl, extra = {}) => addSway(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.9, metalness: 0, ...extra }), sw, fl);
  // trees: conifers on the hills, broadleaf woods in the lowland, palms by the water and around the bases
  const inWood = (x, z) => forest(x, z) > 0.48;
  const conifers = spots(95, 2.4, (x, z) => inWood(x, z) && natural(x, z) > 0.9), coniferM = plantM(0.022, 0);
  [coniferGeo(lcg(1)), coniferGeo(lcg(2))].forEach((gq, k) => scatter(gq, coniferM, conifers.filter((_, i) => i % 2 === k), { sMin: 0.95, sMax: 1.9, sy: 0.25, tilt: 0.06 }));
  const leafy = spots(110, 2.6, (x, z) => (inWood(x, z) && natural(x, z) <= 1.1) || (forest(x + 30, z) > 0.6 && rng() < 0.5)), leafM = plantM(0.014, 0.01);
  [broadleafGeo(lcg(3), 1), broadleafGeo(lcg(4), 1.25), broadleafGeo(lcg(5), 0.85)].forEach((gq, k) => scatter(gq, leafM, leafy.filter((_, i) => i % 3 === k), { sMin: 0.85, sMax: 1.7, sy: 0.2, tilt: 0.05 }));
  const palmSpots = spots(60, 1.8, (x, z) => { const r = Math.abs(x - RIVER_X); return (r < 10 && rng() < 0.6) || (inZone(zones, x, z, 6) && rng() < 0.35) || rng() < 0.04; }), palmM = plantM(0.03, 0.03, { side: THREE.DoubleSide });
  [palmGeo(lcg(6), 1), palmGeo(lcg(7), 0.8)].forEach((gq, k) => scatter(gq, palmM, palmSpots.filter((_, i) => i % 2 === k), { sMin: 0.8, sMax: 1.3, sy: 0.2, tilt: 0.1 }));
  // undergrowth: broad-leaf shrubs at the edge of the woods and by the water, bushes everywhere
  const shrubM = plantM(0.05, 0.03, { side: THREE.DoubleSide });
  scatter(shrubGeo(lcg(8)), shrubM, spots(170, 1.4, (x, z) => { const f = forest(x, z); return (f > 0.42 && f < 0.52) || Math.abs(x - RIVER_X) < 8; }), { sMin: 0.6, sMax: 1.25, cast: !low });
  const bushM = plantM(0.03, 0);
  scatter(bushGeo(lcg(9)), bushM, spots(240, 1.2, (x, z) => natural(x, z) < 3), { sMin: 0.7, sMax: 1.6, sy: 0.3 });
  // rocks: boulders with pebbles around them, more on high ground; plus the ones at the foot of the cliffs
  const rockM = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.95 });
  const boulders = spots(70, 1.5, (x, z) => rng() < 0.35 + natural(x, z) * 0.3), pebbles = [];
  for (const [x, z] of boulders) for (let k = 0; k < 3; k++) { const px = x + (rng() - 0.5) * 2.4, pz = z + (rng() - 0.5) * 2.4; if (clear(px, pz, 1.2)) pebbles.push([px, pz, height(px, pz) - 0.35, 0.18 + rng() * 0.3]); }
  const allRocks = [...boulders.map(([x, z, y]) => [x, z, y, 0.6 + rng() * rng() * 2.2]), ...pebbles, ...footRocks.map(([x, z, s]) => [x, z, Math.max(-0.3, height(x, z) - 0.35), s])];
  [rockGeo(1), rockGeo(2), rockGeo(3)].forEach((gq, k) => scatter(gq, rockM, allRocks.filter((_, i) => i % 3 === k), { sy: 0.35, tilt: 0.45, hue: 0.015, lum: 0.2, sink: 0.1 }));
  // grass clumps (denser at the edge of the woods), reeds along the water
  const grassM = addSway(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide }), 0.5, 0);
  scatter(bladesGeo(lcg(10), 9, 0.22, 0.5, 0.22), grassM, spots(low ? 1300 : 2000, 0.9, (x, z) => natural(x, z) < 2.6 && (rng() < 0.45 || forest(x, z) > 0.4)), { sMin: 0.7, sMax: 1.5, hue: 0.06, lum: 0.3, cast: false });
  const reedSpots = []; for (let i = 0; i < Math.round(260 * Q); i++) { const z = (rng() - 0.5) * 118, side = rng() < 0.5 ? -1 : 1, x = RIVER_X + side * (3.55 + bank(z) + rng() * 0.9);
    if (Math.abs(z + 2) > 2.6 && !inZone(zones, x, z, 0.9) && roadDist(x, z) > 0.5) reedSpots.push([x, z, Math.max(-0.3, height(x, z) - 0.35)]); }
  scatter(bladesGeo(lcg(12), 12, 0.55, 1.0, 0.3, 3), grassM, reedSpots, { sMin: 0.7, sMax: 1.2, hue: 0.04, lum: 0.2, cast: false });
  // a few wild flowers, small and pale
  const blooms = []; for (const [cx, cz] of spots(26, 1.5, (x, z) => natural(x, z) < 2 && forest(x, z) < 0.45)) for (let k = 0; k < 12; k++) { const a = rng() * 6.28, r = rng() * 1.2, x = cx + Math.cos(a) * r, z = cz + Math.sin(a) * r; if (clear(x, z, 1)) blooms.push([x, z, height(x, z) - 0.35 + 0.2]); }
  const bloomM = new THREE.InstancedMesh(new THREE.OctahedronGeometry(0.045, 0), addSway(new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.7 }), 0.4), blooms.length);
  const petals = [0xf1eedf, 0xe9d98a, 0xf1eedf, 0xd9c7e0].map((c2) => new THREE.Color(c2));
  blooms.forEach(([x, z, y], i) => { bloomM.setMatrixAt(i, m4.compose(pv.set(x, y, z), q.identity(), sv.setScalar(0.7 + rng() * 0.6))); bloomM.setColorAt(i, petals[Math.floor(rng() * petals.length)]); });
  scene.add(bloomM);

  // token fields: clusters of faceted crystals growing from cracked, stained ground. Amber = Claude, blue = local /
  // API models. Each field is a horseshoe of clusters around a working area, open towards the track.
  const RES = { claude: { low: 0x9a4f0c, high: 0xffc45a, glow: 0xf2a93b, rgb: "255,176,70", n: 9, r: 3.3, pad: 5.6 }, local: { low: 0x134e7c, high: 0x8fd2ff, glow: 0x4da6e8, rgb: "96,178,240", n: 6, r: 2.6, pad: 4.4 } };
  const crystals = [], crystalM = {}, veinM = {};
  for (const [key, R] of Object.entries(RES)) {
    const f = FIELDS[key], gy = -0.15, open = Math.atan2(NODES.FIELD[1] - f.z, NODES.FIELD[0] - f.x), cr = lcg(key === "claude" ? 31 : 47);
    const tx = fieldTex(R.rgb, key === "claude" ? 5 : 9);
    veinM[key] = new THREE.MeshStandardMaterial({ map: tx.map, emissiveMap: tx.glow, emissive: 0xffffff, emissiveIntensity: 0.5, transparent: true, roughness: 1, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3 });
    const patch = new THREE.Mesh(new THREE.PlaneGeometry(R.pad * 2, R.pad * 2), veinM[key]); patch.rotation.x = -Math.PI / 2; patch.position.set(f.x, gy + 0.02, f.z); patch.receiveShadow = true; scene.add(patch);
    crystalM[key] = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.22, metalness: 0.05, emissive: R.glow, emissiveIntensity: 0.3 });
    const loose = [], rubble = [];
    for (let i = 0; i < R.n; i++) {
      const a = open + (0.42 + (1.16 * i) / (R.n - 1)) * Math.PI + (cr() - 0.5) * 0.2, rad = R.r * (0.9 + cr() * 0.3), cx = f.x + Math.cos(a) * rad, cz = f.z + Math.sin(a) * rad, big = 0.75 + cr() * 0.6;
      const grp = new THREE.Group(); grp.position.set(cx, gy, cz); grp.userData = { field: key, level: i % 4 === 3 ? 0.45 + cr() * 0.2 : 1 };
      // the standing crystals (worn down by harvesting) and what always stays: stumps, small growth, rubble
      const crownG = [], baseG = [], n = 4 + Math.floor(cr() * 3);
      for (let k = 0; k < n; k++) { const main = k === 0, h = main ? (1.5 + cr() * 0.9) * big : (0.6 + cr() * 0.8) * big, r = main ? 0.26 * big : (0.11 + cr() * 0.1) * big, g2 = crystalGeo(h, r, R.low, R.high, cr), ta = cr() * 6.28, tl = main ? cr() * 0.14 : 0.25 + cr() * 0.5;
        g2.rotateY(cr() * 3); g2.rotateZ(tl); g2.rotateY(ta); g2.translate(main ? 0 : Math.cos(ta) * -0.22 * big, -0.05, main ? 0 : Math.sin(ta) * 0.22 * big); crownG.push(g2); }
      for (let k = 0; k < 4; k++) { const g2 = crystalGeo(0.16 + cr() * 0.3, 0.08 + cr() * 0.08, R.low, R.high, cr, k < 2), ta = cr() * 6.28, d = 0.35 + cr() * 0.45; g2.rotateZ(cr() * 0.5); g2.rotateY(ta); g2.translate(Math.cos(ta) * d * big, -0.02, Math.sin(ta) * d * big); baseG.push(g2); }
      const crown = new THREE.Mesh(kit.merge(crownG), crystalM[key]); crown.castShadow = true; grp.add(crown); grp.add(new THREE.Mesh(kit.merge(baseG), crystalM[key]));
      grp.userData.crown = crown; scene.add(grp); crystals.push(grp);
      for (let k = 0; k < 3; k++) rubble.push([cx + (cr() - 0.5) * 1.3 * big, cz + (cr() - 0.5) * 1.3 * big, gy, 0.22 + cr() * 0.32]);
    }
    // young growth and broken shards scattered over the patch, outside the working area
    for (let i = 0; i < (key === "claude" ? 46 : 30); i++) { const a = cr() * 6.28, rad = (0.55 + cr() * 0.5) * R.pad, d = Math.abs(Math.atan2(Math.sin(a - open), Math.cos(a - open)));
      if (d < 0.5 || rad < R.r - 0.9) continue; const lying = cr() < 0.4, g2 = crystalGeo(0.14 + cr() * (lying ? 0.3 : 0.5), 0.045 + cr() * 0.07, R.low, R.high, cr);
      if (lying) g2.rotateZ(Math.PI / 2 - 0.1); else g2.rotateZ((cr() - 0.5) * 0.7); g2.rotateY(cr() * 6.28); g2.translate(f.x + Math.cos(a) * rad, gy + (lying ? 0.05 : -0.02), f.z + Math.sin(a) * rad); loose.push(g2); }
    const shards = new THREE.Mesh(kit.merge(loose), crystalM[key]); shards.castShadow = true; scene.add(shards);
    scatter(rockGeo(2), rockM, rubble, { sy: 0.4, tilt: 1, hue: 0.01, lum: 0.1, sink: 0.1, mul: 0.6 });   // dark broken rock around the clusters
  }

  // drifting cloud shadows
  const cloudTex = (() => { const cv = document.createElement("canvas"); cv.width = cv.height = 128; const x = cv.getContext("2d"); const g = x.createRadialGradient(64, 64, 10, 64, 64, 64); g.addColorStop(0, "rgba(0,0,0,.35)"); g.addColorStop(1, "rgba(0,0,0,0)"); x.fillStyle = g; x.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(cv); })();
  const clouds = [];
  for (let i = 0; i < 6; i++) { const cl = new THREE.Mesh(new THREE.PlaneGeometry(26 + rng() * 20, 16 + rng() * 10), new THREE.MeshBasicMaterial({ map: cloudTex, transparent: true, depthWrite: false, fog: false }));
    cl.rotation.x = -Math.PI / 2; cl.position.set((rng() - 0.5) * 140, 4.5, (rng() - 0.5) * 100); scene.add(cl); clouds.push(cl); }

  let night = 0;
  return {
    bulbM, windowM, pools: [pool, harbourPool], clouds, crystals, fields: FIELDS,
    // ground height for things that drive across the map: plateau tops in bases, the bridge deck, roads, terrain
    gates: Object.fromEntries(Object.entries(GATES).map(([k, g]) => { const [x, z] = gateIn(g, zones[k]); return [k, new THREE.Vector3(x, 0, z)]; })),
    // route between any two points: out through the start base's gate, along the road network, in through the
    // target base's gate. Returns waypoints (with ground height) ending at `to`.
    route(from, to) {
      const zoneOf = (p) => Object.keys(zones).find((k) => Math.abs(p.x - zones[k].x) < zones[k].w / 2 && Math.abs(p.z - zones[k].z) < zones[k].d / 2);
      const pts = { ...NODES }; for (const [k, g] of Object.entries(GATES)) pts["gate:" + k] = gateOut(g, zones[k]);
      const adj = {}; for (const [a, b] of EDGES) { (adj[a] ||= []).push(b); (adj[b] ||= []).push(a); }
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
    heightAt(x, z) {
      for (const q2 of Object.values(zones)) if (Math.abs(x - q2.x) < q2.w / 2 && Math.abs(z - q2.z) < q2.d / 2) return q2.top ?? q2.h;
      for (const [k, g] of Object.entries(GATES)) {     // on a ramp: rise linearly from the road to the gate
        const q2 = zones[k], [gx, gz] = gateLine(g, q2), [dx, dz] = sideDir(g.side), u = (x - gx) * dx + (z - gz) * dz, v = dx ? z - gz : x - gx;
        if (u >= 0 && u <= RAMP && Math.abs(v) < 1.0) return (q2.top ?? q2.h) * (1 - u / RAMP) + -0.12 * (u / RAMP);
      }
      if (x > RIVER_X - 4.5 && x < RIVER_X + 4.5 && Math.abs(z + 2) < 1.3) return 0.2;
      if (harbourDist(x, z) === 0) return HARBOUR.y;   // on the quay
      return Math.max(-0.12, height(x, z) - 0.35);
    },
    setWind(w) { sway.uWind.value.set(w.x * 0.9, w.z * 0.9); },
    // mist 0..1 and how far the lamps are on: halos around the lamp heads, a little more light on the ground
    setMist(m, lampsOn) { halo.material.opacity = Math.min(1, m) * lampsOn * 0.3; halo.visible = halo.material.opacity > 0.01; pool.material.opacity = 0.75 + Math.min(1, m) * 0.25; },
    setNight(n) { night = n; },
    // lots in use: the dressing on lot i makes way once a building stands there
    setSlots(zoneKey, used) { (dressing[zoneKey] || []).forEach((grp, i) => { if (grp) grp.visible = i >= used; }); },
    update(t, dt) {
      sway.uTime.value = t;
      nA.offset.y -= dt * 0.02; nA.offset.x += dt * 0.004; nB.offset.y -= dt * 0.035; nB.offset.x -= dt * 0.006;   // the current
      foamTex.offset.y -= dt * 0.03;
      // crystals glow a little by day and clearly at night, with a slow shimmer; worn clusters stand lower
      const glow = 0.26 + night * 1.0 + Math.sin(t * 1.3) * 0.05;
      for (const k of Object.keys(crystalM)) { crystalM[k].emissiveIntensity = glow; veinM[k].emissiveIntensity = 0.35 + night * 1.3 + Math.sin(t * 0.9 + 1) * 0.1; }
      for (const cgrp of crystals) { const l = cgrp.userData.level ?? 1, s = cgrp.userData.crown.scale; if (Math.abs(s.y - (0.2 + 0.8 * l)) > 0.002) s.set(0.55 + 0.45 * l, 0.2 + 0.8 * l, 0.55 + 0.45 * l); }
      redM.emissiveIntensity = Math.sin(t * 2.2) > 0.2 ? 2.4 : 0.25;
      clouds.forEach((cl) => { cl.position.x += dt * 1.2; if (cl.position.x > 90) cl.position.x = -90; });
    },
  };
}

// --- building details -----------------------------------------------------------------------------------------
const padTex = concreteTex(true, 13);
export function addDetails(g, kind, rng, team) {
  const anim = [];
  const pad = new THREE.Mesh(new THREE.BoxGeometry(4.8, 0.08, 4.2), mat(0xa9aba0, { roughness: 0.9, map: padTex })); pad.position.y = 0.02; pad.receiveShadow = true; g.add(pad);
  const marks = []; for (let i = -2; i <= 2; i++) marks.push(pb(0.4, 0.012, 0.1, i * 0.9, 0.066, 2.0, 0xb99a2e));
  // roof heights of the buildings in buildings.js; rooftop units only where the roof is flat and free
  const roofY = { factory: 1.8, vault: 1.9, garage: 1.4, dome: 0.9, command: 4.12, hangar: 1.5, lab: 2.7, depot: 1.4, tower: 4.9 }[kind] || 2;
  const front = { factory: 1.3, vault: 1.5, garage: 1.3, dome: 1.95, command: 1.2, hangar: 1.82, lab: 1.2, depot: 1.0, tower: 1.1 }[kind] || 1.3;
  if (["garage", "lab", "command"].includes(kind)) {
    for (let i = 0; i < 2 + Math.floor(rng() * 2); i++) { const ac = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.3, 0.4), mat(0xa9aca2)); ac.position.set(-0.8 + i * 0.7, roofY + 0.15, -0.6 + rng() * 0.6); ac.castShadow = true; g.add(ac);
      const fan = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.14, 0.02, 10), mat(0x3a3d40)); fan.position.set(ac.position.x, roofY + 0.31, ac.position.z); g.add(fan); anim.push((t) => (fan.rotation.y = t * 8)); }
    marks.push(pcyl(0.07, 0.07, roofY, -1.45, roofY / 2, -1.1, 0x6e6a5c, 8));
  }
  // name board over the entrance: a dark plate with a thin lit strip in the owner's colour
  const sx = kind === "garage" ? -0.5 : 0, sy = Math.min(roofY, 2.4) - 0.3;
  marks.push(pb(1.0, 0.24, 0.05, sx, sy, front + 0.035, 0x22272b));
  const strip = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.05, 0.02), new THREE.MeshStandardMaterial({ color: team, emissive: team, emissiveIntensity: 0.55 })); strip.position.set(sx, sy - 0.05, front + 0.065); g.add(strip);
  if (kind === "factory") {
    marks.push(pb(0.6, 0.15, 3.4, -2.1, 0.25, 0.2, 0x2f3133), pb(0.66, 0.05, 3.44, -2.1, 0.15, 0.2, 0x4a4f54));
    for (let i = 0; i < 4; i++) { const cr = vcMesh(crate(0, 0, 0, 0.36, 0.28, 0.34, [PAINT.crate, 0x6e6240, PAINT.sandD, PAINT.crate][i])); cr.position.set(-2.1, 0.33, 0); g.add(cr);
      anim.push((t) => { cr.position.z = -1.5 + ((t * 0.6 + i * 0.85) % 3.4); }); }
  }
  if (kind === "garage") { const v = VEHICLES.jeep(team); v.root.position.set(1.9, 0.06, 1.9); v.root.rotation.y = 0.4; v.root.scale.setScalar(0.8); g.add(v.root); }
  if (kind === "vault") { const v = VEHICLES.apc(team); v.root.position.set(-1.75, 0.06, 1.8); v.root.rotation.y = Math.PI / 2; v.root.scale.setScalar(0.72); g.add(v.root); }
  if (kind === "dome") for (let i = 0; i < 6; i++) { const s = shade(shrubGeo(lcg(i + 20)), 0x2c5226, 0x62923c, 0.1, lcg(i)); s.scale(0.55, 0.6, 0.55); s.translate(Math.cos(i) * 0.8, 0.72, Math.sin(i) * 0.8); marks.push(s); }
  g.add(vcMesh(marks));
  return (t) => anim.forEach((f) => f(t));
}
