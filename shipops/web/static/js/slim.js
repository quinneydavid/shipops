// Lighter shapes for the wide views on the TV.
//
// From high up a person is six pixels tall and a wheel is two. Here every shape
// gets a second list of triangles whose surface stays within a set distance of
// the real one, less than half a pixel in the overview. The switch is made on
// the shape itself, so everything that uses it changes at once: single parts,
// crowds, and whatever is built later. No draw call is added.
import * as THREE from "/static/vendor/three.module.min.js";

const SURVEY = 150;                    // frames between two looks for new shapes
const TURN = 4;                        // milliseconds for them in one frame
const FEW = 24;                        // smaller shapes are left alone

const intern = (map, key) => { let k = map.get(key); if (k === undefined) map.set(key, k = map.size); return k; };
const shade = v => Math.max(0, Math.min(255, Math.round(v * 200)));

// Edge collapses, cheapest first (quadric error). A corner only ever moves onto a
// neighbouring corner, so no new points appear. Returns null when little is won.
// textured: the picture on the surface may not slide. speckled: every face has a
// colour of its own, so a change of colour is no line to keep. below: faces that
// point down more than this go. crumb: a separate part smaller than this goes. field: open ground that keeps its rim, and its
// height, colour and slope at every old corner.
export function simplify(geometry, reach, { textured = false, speckled = false, below = -2, field = null, crumb = reach, keep = .72 } = {}) {
  const pos = geometry.attributes.position, colour = geometry.attributes.color, normal = geometry.attributes.normal, uv = textured ? geometry.attributes.uv : null;
  const source = geometry.index, corners = source ? source.count : pos.count, n = pos.count, faces = Math.floor(corners / 3);
  if (faces < FEW) return null;
  if (!geometry.boundingBox) geometry.computeBoundingBox();
  const { min, max } = geometry.boundingBox, unit = Math.max(max.x - min.x, max.y - min.y, max.z - min.z) / 60000 || 1;

  // Vertices at one place are one point. Equal finish at one place is one class.
  const used = new Uint8Array(n);         // tiles of the ground share one list of vertices
  for (let c = 0; c < corners; c++) used[source ? source.getX(c) : c] = 1;
  const points = new Map(), looks = new Map(), paints = new Map(), places = new Map(), point = new Int32Array(n), kind = new Int32Array(n), X = [];
  for (let i = 0; i < n; i++) if (used[i]) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i), key = (Math.round((x - min.x) / unit) * 65536 + Math.round((y - min.y) / unit)) * 65536 + Math.round((z - min.z) / unit);
    let p = points.get(key);
    if (p === undefined) { points.set(key, p = points.size); X.push(x, y, z); }
    point[i] = p;
    let k = p;
    if (normal) k = intern(looks, k * 2097152 + ((Math.round(normal.getX(i) * 50) + 50) * 101 + Math.round(normal.getY(i) * 50) + 50) * 101 + Math.round(normal.getZ(i) * 50) + 50);
    if (colour) k = intern(paints, k * 16777216 + ((shade(colour.getX(i)) * 256) + shade(colour.getY(i))) * 256 + shade(colour.getZ(i)));
    if (uv) k = intern(places, k * 16777216 + (Math.round(uv.getX(i) * 4096) & 4095) * 4096 + (Math.round(uv.getY(i) * 4096) & 4095));
    kind[i] = k;
  }
  const count = points.size, V = new Int32Array(faces * 3), C = new Int32Array(faces * 3), alive = new Uint8Array(faces), N = new Float64Array(faces * 3), area = new Float64Array(faces);
  const around = Array.from({ length: count }, () => []), Q = new Float64Array(count * 10), root = new Int32Array(count).map((_, i) => i);
  const find = p => { while (root[p] !== p) p = root[p] = root[root[p]]; return p; };
  const cross = new Float64Array(3);
  function face(a, b, c) {
    const ax = X[a * 3], ay = X[a * 3 + 1], az = X[a * 3 + 2], bx = X[b * 3] - ax, by = X[b * 3 + 1] - ay, bz = X[b * 3 + 2] - az, cx = X[c * 3] - ax, cy = X[c * 3 + 1] - ay, cz = X[c * 3 + 2] - az;
    const x = by * cz - bz * cy, y = bz * cx - bx * cz, z = bx * cy - by * cx, l = Math.hypot(x, y, z);
    cross[0] = x / l || 0; cross[1] = y / l || 0; cross[2] = z / l || 0;
    return l / 2;
  }
  function plane(p, x, y, z, d) {
    const o = p * 10;
    Q[o] += x * x; Q[o + 1] += x * y; Q[o + 2] += x * z; Q[o + 3] += x * d; Q[o + 4] += y * y; Q[o + 5] += y * z; Q[o + 6] += y * d; Q[o + 7] += z * z; Q[o + 8] += z * d; Q[o + 9] += d * d;
  }
  const edges = new Map();
  let left = 0;
  for (let f = 0; f < faces; f++) {
    for (let k = 0; k < 3; k++) { const i = source ? source.getX(f * 3 + k) : f * 3 + k; C[f * 3 + k] = i; V[f * 3 + k] = point[i]; }
    const a = V[f * 3], b = V[f * 3 + 1], c = V[f * 3 + 2];
    if (a === b || b === c || a === c) continue;
    area[f] = face(a, b, c); if (!area[f] || cross[1] < below) continue;
    alive[f] = 1; left++;
    N.set(cross, f * 3);
    const d = -(cross[0] * X[a * 3] + cross[1] * X[a * 3 + 1] + cross[2] * X[a * 3 + 2]);
    for (const p of [a, b, c]) { around[p].push(f); plane(p, cross[0], cross[1], cross[2], d); root[find(p)] = find(a); }
    for (let k = 0; k < 3; k++) {
      const s = V[f * 3 + k], t = V[f * 3 + (k + 1) % 3], key = Math.min(s, t) * count + Math.max(s, t);
      const e = edges.get(key);
      if (e) e.push(f * 3 + k); else edges.set(key, [f * 3 + k]);
    }
  }
  // Each separate part keeps most of its surface, or thin rods would melt away.
  const part = new Int32Array(count), whole = new Float64Array(count), now = new Float64Array(count);
  for (let p = 0; p < count; p++) part[p] = find(p);
  for (let f = 0; f < faces; f++) if (alive[f]) whole[part[V[f * 3]]] += area[f];
  now.set(whole);
  // It keeps its length and width too: a corner at one end stays there.
  const low = new Float64Array(count * 3).fill(Infinity), high = new Float64Array(count * 3).fill(-Infinity);
  for (let p = 0; p < count; p++) for (let k = 0; k < 3; k++) { const o = part[p] * 3 + k, v = X[p * 3 + k]; if (v < low[o]) low[o] = v; if (v > high[o]) high[o] = v; }
  function shrinks(a, b) {
    for (let k = 0; k < 3; k++) {
      const o = part[a] * 3 + k, v = X[a * 3 + k], w = X[b * 3 + k];
      if (v < low[o] + reach && w > low[o] + reach || v > high[o] - reach && w < high[o] - reach) return true;
    }
    return false;
  }
  // A rivet or a buckle smaller than half a pixel is not drawn at all.
  if (!field && !speckled) {
    const tiny = p => Math.hypot(high[p] - low[p], high[p + 1] - low[p + 1], high[p + 2] - low[p + 2]) < crumb;
    for (let f = 0; f < faces; f++) if (alive[f] && tiny(part[V[f * 3]] * 3)) { alive[f] = 0; left--; }
    for (let p = 0; p < count; p++) if (around[p].length && !alive[around[p][0]]) around[p] = [];
  }
  // Rims, and lines where the paint changes, hold their place.
  const locked = new Uint8Array(count);
  const paint = (i, j) => !speckled && Math.abs(colour.getX(i) - colour.getX(j)) + Math.abs(colour.getY(i) - colour.getY(j)) + Math.abs(colour.getZ(i) - colour.getZ(j)) > .03;
  const drift = (i, j) => (Math.abs(colour.getX(i) - colour.getX(j)) + Math.abs(colour.getY(i) - colour.getY(j)) + Math.abs(colour.getZ(i) - colour.getZ(j))) /
    (colour.getX(i) + colour.getY(i) + colour.getZ(i) + .01);
  for (const [key, list] of edges) {
    const s = Math.floor(key / count), t = key % count;
    let seam = list.length !== 2;
    if (!seam && (colour || uv)) {
      const [g, h] = list, gf = g - g % 3, hf = h - h % 3, at = (f, p) => C[f + (V[f] === p ? 0 : V[f + 1] === p ? 1 : 2)];
      if (colour) seam = paint(at(gf, s), at(hf, s)) || paint(at(gf, t), at(hf, t));
      if (uv && !seam) seam = [s, t].some(p => Math.abs(uv.getX(at(gf, p)) - uv.getX(at(hf, p))) + Math.abs(uv.getY(at(gf, p)) - uv.getY(at(hf, p))) > .002);
    }
    // The outline of a thin blade, where front and back meet.
    if (!seam) { const f = list[0] - list[0] % 3, g = list[1] - list[1] % 3; seam = N[f] * N[g] + N[f + 1] * N[g + 1] + N[f + 2] * N[g + 2] < -.3; }
    if (!seam) continue;
    if (field && list.length === 1) locked[s] = locked[t] = 1;
    const ex = X[t * 3] - X[s * 3], ey = X[t * 3 + 1] - X[s * 3 + 1], ez = X[t * 3 + 2] - X[s * 3 + 2];
    for (const c of list) {
      const f = Math.floor(c / 3) * 3;
      let x = ey * N[f + 2] - ez * N[f + 1], y = ez * N[f] - ex * N[f + 2], z = ex * N[f + 1] - ey * N[f];
      const l = Math.hypot(x, y, z); if (!l) continue;
      x /= l; y /= l; z /= l;
      const d = -(x * X[s * 3] + y * X[s * 3 + 1] + z * X[s * 3 + 2]);
      plane(s, x, y, z, d); plane(t, x, y, z, d);
    }
  }

  // --- a heap of possible moves, a onto b ---
  const cost = [], from = [], to = [], stamp = [], version = new Int32Array(count), limit = field ? Infinity : reach * reach;   // open ground is measured corner by corner below
  function swap(i, j) {
    let v = cost[i]; cost[i] = cost[j]; cost[j] = v; v = from[i]; from[i] = from[j]; from[j] = v;
    v = to[i]; to[i] = to[j]; to[j] = v; v = stamp[i]; stamp[i] = stamp[j]; stamp[j] = v;
  }
  function offer(a, b) {
    if (locked[a] || !field && shrinks(a, b)) return;
    const x = X[b * 3], y = X[b * 3 + 1], z = X[b * 3 + 2], o = a * 10, q = b * 10;
    const c = Math.max(0, x * x * (Q[o] + Q[q]) + 2 * x * y * (Q[o + 1] + Q[q + 1]) + 2 * x * z * (Q[o + 2] + Q[q + 2]) + 2 * x * (Q[o + 3] + Q[q + 3]) + y * y * (Q[o + 4] + Q[q + 4]) + 2 * y * z * (Q[o + 5] + Q[q + 5]) + 2 * y * (Q[o + 6] + Q[q + 6]) + z * z * (Q[o + 7] + Q[q + 7]) + 2 * z * (Q[o + 8] + Q[q + 8]) + (Q[o + 9] + Q[q + 9]));
    if (c > limit) return;
    // Equal cost: the shortest move first.
    let i = cost.length;
    cost.push(c + 1e-7 * ((X[a * 3] - x) ** 2 + (X[a * 3 + 1] - y) ** 2 + (X[a * 3 + 2] - z) ** 2)); from.push(a); to.push(b); stamp.push(version[a] + version[b] * 1048576);
    while (i) { const up = (i - 1) >> 1; if (cost[up] <= cost[i]) break; swap(i, up); i = up; }
  }
  function next() {
    const last = cost.length - 1; swap(0, last);
    const move = [from.pop(), to.pop(), stamp.pop()]; cost.pop();
    for (let i = 0; ;) { let k = 2 * i + 1; if (k >= last) break; if (k + 1 < last && cost[k + 1] < cost[k]) k++; if (cost[i] <= cost[k]) break; swap(i, k); i = k; }
    return move;
  }
  for (const key of edges.keys()) { const s = Math.floor(key / count), t = key % count; offer(s, t); offer(t, s); }
  // Which old corners lie under each triangle of open ground.
  const under = field && Array.from({ length: faces }, () => []), first = field && new Int32Array(count);
  if (field) for (let i = 0; i < n; i++) if (used[i]) first[point[i]] = i;
  function level(a, list, turned) {
    const samples = [a], found = [];
    for (const f of list) samples.push(...under[f]);
    for (const s of samples) {
      const x = X[s * 3], z = X[s * 3 + 2];
      let best = -1, most = -1e9, wa = 0, wb = 0, at = 0;
      for (let k = 0; k < turned.length; k += 5) {
        const i = turned[k] * 3, c = V[i] === a ? 0 : V[i + 1] === a ? 1 : 2, p = turned.to, q = V[i + (c + 1) % 3], r = V[i + (c + 2) % 3];
        const px = X[p * 3], pz = X[p * 3 + 2], ux = X[q * 3] - px, uz = X[q * 3 + 2] - pz, vx = X[r * 3] - px, vz = X[r * 3 + 2] - pz, d = ux * vz - uz * vx;
        const u = ((x - px) * vz - (z - pz) * vx) / d, v = (ux * (z - pz) - uz * (x - px)) / d, inside = Math.min(u, v, 1 - u - v);
        if (inside > most) { most = inside; best = k; wa = u; wb = v; at = [p, q, r]; }
      }
      if (best < 0 || most < -1e-4) return null;
      const [p, q, r] = at, w = 1 - wa - wb, i = first[s], j = first[p], k = first[q], l = first[r];
      const rise = X[p * 3 + 1] * w + X[q * 3 + 1] * wa + X[r * 3 + 1] * wb - X[s * 3 + 1];
      if (rise > field.rise || rise < -(X[s * 3 + 1] < field.shore ? field.rise : reach)) return null;
      let off = 0, all = 0, bend = 0;
      for (const get of ["getX", "getY", "getZ"]) {
        const real = colour[get](i);
        off += Math.abs(colour[get](j) * w + colour[get](k) * wa + colour[get](l) * wb - real); all += real;
        bend += (normal[get](j) * w + normal[get](k) * wa + normal[get](l) * wb - normal[get](i)) ** 2;
      }
      if (off > field.colour * all || bend > field.slope ** 2) return null;
      found.push(turned[best], s);
    }
    return found;
  }
  const gone = new Uint8Array(count), moved = new Int32Array(count).map((_, i) => i);
  while (cost.length) {
    const [a, b, mark] = next();
    if (gone[a] || gone[b] || mark !== version[a] + version[b] * 1048576) continue;
    const list = around[a];
    let loss = 0, ok = true;
    const map = new Map(), turned = [];
    for (const f of list) {
      const i = f * 3, at = V[i] === a ? 0 : V[i + 1] === a ? 1 : 2, o = V[i] === b ? 0 : V[i + 1] === b ? 1 : V[i + 2] === b ? 2 : -1;
      if (o >= 0) {
        // Paint that changes over the surface, such as wheel tracks on a road, stays.
        if (colour && !field && !speckled && drift(C[i + at], C[i + o]) > .03) { ok = false; break; }
        map.set(kind[C[i + at]], C[i + o]); loss += area[f]; continue;
      }
      const p = V[i + (at + 1) % 3], q = V[i + (at + 2) % 3], size = face(b, p, q);
      if (!(size > 1e-12) || cross[0] * N[i] + cross[1] * N[i + 1] + cross[2] * N[i + 2] < .35) { ok = false; break; }
      loss += area[f] - size; turned.push(f, size, cross[0], cross[1], cross[2]);
    }
    if (!ok) continue;
    if (uv) for (const f of list) { const i = f * 3, at = V[i] === a ? 0 : V[i + 1] === a ? 1 : 2; if (!map.has(kind[C[i + at]])) { ok = false; break; } }
    const home = part[a];
    if (!ok || now[home] - loss < keep * whole[home]) continue;
    turned.to = b;
    const rest = field && level(a, list, turned);
    if (field && !rest) continue;
    now[home] -= loss;
    if (field) { for (const f of list) under[f] = []; for (let k = 0; k < rest.length; k += 2) under[rest[k]].push(rest[k + 1]); }
    for (let k = 0; k < turned.length; k += 5) {
      const f = turned[k], i = f * 3, at = V[i] === a ? 0 : V[i + 1] === a ? 1 : 2;
      area[f] = turned[k + 1]; N[i] = turned[k + 2]; N[i + 1] = turned[k + 3]; N[i + 2] = turned[k + 4];
      V[i + at] = b;
      const same = map.get(kind[C[i + at]]);
      if (same !== undefined) C[i + at] = same;
      around[b].push(f);
    }
    for (const f of list) if (V[f * 3] === a || V[f * 3 + 1] === a || V[f * 3 + 2] === a) { alive[f] = 0; left--; }
    around[b] = around[b].filter(f => alive[f]);
    for (const f of around[b]) for (let k = 0; k < 3; k++) { const p = V[f * 3 + k]; if (p !== b && around[p].some(g => !alive[g])) around[p] = around[p].filter(g => alive[g]); }
    for (let k = 0; k < 10; k++) Q[b * 10 + k] += Q[a * 10 + k];
    gone[a] = 1; moved[a] = b; version[b]++;
    const seen = new Set();
    for (const f of around[b]) for (let k = 0; k < 3; k++) { const p = V[f * 3 + k]; if (p !== b && !seen.has(p)) { seen.add(p); offer(p, b); offer(b, p); } }
  }
  if (left > faces * .9) return null;
  const end = p => { while (moved[p] !== p) p = moved[p]; return p; };
  const at = new Float32Array(n * 3), index = new (n > 65535 ? Uint32Array : Uint16Array)(left * 3);
  for (let i = 0; i < n; i++) if (used[i]) { const p = end(point[i]); at[i * 3] = X[p * 3]; at[i * 3 + 1] = X[p * 3 + 1]; at[i * 3 + 2] = X[p * 3 + 2]; }
  let k = 0;
  for (let f = 0; f < faces; f++) if (alive[f]) for (let j = 0; j < 3; j++) index[k++] = C[f * 3 + j];
  return { position: new THREE.BufferAttribute(at, 3), index: new THREE.BufferAttribute(index, 1), faces, left };
}

const solid = m => m && !Array.isArray(m) && !m.transparent && !m.wireframe;
const size = new THREE.Vector3(), matrix = new THREE.Matrix4();
function largest(o) {
  let s = 0;
  const read = m => { size.setFromMatrixScale(m); s = Math.max(s, size.x, size.y, size.z); };
  if (!o.isInstancedMesh) read(o.matrixWorld);
  else for (let i = 0; i < o.count; i++) { o.getMatrixAt(i, matrix); read(matrix); }
  return s;
}

// WIDE : the light shapes show from this zoom on (half the height of the picture, in map units).
// REACH : how far a surface may move, in map units. A pixel is .083 in the overview at 720 lines.
export const WIDE = 16.5, REACH = .04;
// Buildings have thin plates on their walls and roofs. More than this puts the wrong one in front.
const FIXED = .015, SMALL = .5;
const ROAD = .004;                     // or the light on its crown changes along the whole map
const WILD = .06;                      // leaves and rocks, before each one gets its own size
// The ground carries roads, trenches and trees. It may sink a little under them but hardly rise,
// and it does neither at the water's edge, below the height `shore`.
export const GROUND = { reach: .04, rise: .012, shore: -.16, colour: .06, slope: .06 };

// Here the plates lie closer still.
const LAYERED = /^(Checkpoint|Service interlocks|Supply yard)$/;
const layered = o => { for (; o; o = o.parent) if (LAYERED.test(o.name)) return true; return false; };

export function createSlim(scene) {
  const shapes = new Map();          // geometry -> { near, far }
  const plain = new WeakSet();       // stays as it is
  const young = new WeakSet();       // seen once: a tracer or a spark is gone before its turn comes
  let wide = false, wait = 0;
  function add(o) {
    const g = o.geometry, m = o.material;
    const position = g.attributes.position;
    const ground = m.name === "Terrain";
    if (!solid(m) || layered(o) || o.isSkinnedMesh || g.groups.length > 1 || g.morphAttributes.position || !position || position.usage !== THREE.StaticDrawUsage ||
        g.drawRange.start || g.drawRange.count !== Infinity) { plain.add(g); return; }
    const scale = largest(o);
    if (!scale) return;              // an empty crowd: ask again later
    if (!g.boundingSphere) g.computeBoundingSphere();
    const reach = ground ? GROUND.reach : g.userData.plant ? WILD : (o.isInstancedMesh && !m.map || g.boundingSphere.radius * scale < SMALL ? REACH : m.name === "Rolled aggregate" ? ROAD : FIXED) / scale;
    const far = ground ? simplify(g, reach, { textured: true, field: GROUND }) :
      g.userData.plant ? simplify(g, reach, { speckled: true, below: g.userData.plant.below }) :
      simplify(g, reach, { textured: !!m.map, crumb: REACH / scale });
    if (!far) { plain.add(g); return; }
    const shape = { near: { position, index: g.index }, far, reach, scale, ground };
    shapes.set(g, shape);
    if (wide) wear(g, shape.far);
  }
  function wear(g, { position, index }) { g.setAttribute("position", position); g.setIndex(index); }
  // A new shape takes a few milliseconds, once. While the picture runs they take turns.
  function survey(limit = Infinity) {
    const start = performance.now();
    scene.updateMatrixWorld();
    scene.traverse(o => {
      const g = o.isMesh && o.geometry;
      if (!g || plain.has(g)) return;
      const shape = shapes.get(g);
      if (shape) {
        // A base that got more room is drawn larger: its shapes must be finer.
        if (o.isInstancedMesh || shape.ground || o.matrixWorld.getMaxScaleOnAxis() < shape.scale * 1.25) return;
        wear(g, shape.near); shapes.delete(g);
      }
      if (limit === TURN && !young.has(g)) young.add(g);
      else if (performance.now() - start < limit) add(o);
    });
    return performance.now() - start < limit;
  }
  return {
    shapes, survey,
    get wide() { return wide; },
    update(zoom) {
      if (--wait < 0) wait = survey(TURN) ? SURVEY : 0;
      const next = zoom >= WIDE;
      if (next !== wide) {
        wide = next;
        for (const [g, s] of shapes) wear(g, wide ? s.far : s.near);
      }
    },
  };
}
