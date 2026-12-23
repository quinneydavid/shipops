// Can a camera stand here, and what does it see? All solid triangles around one
// place go into a coarse grid once, a slice per frame. After that a line of
// sight or the room around a lens costs microseconds. Walls count from both sides.
import * as THREE from "/static/vendor/three.module.min.js";

const CELL = .5, LOW = -2, HIGH = 7, LAYERS = (HIGH - LOW) / CELL, SLICE = 2500;   // triangles read per frame

export function createSightlines(reach = 11) {
  const side = Math.ceil(2 * reach / CELL), cells = side * side * LAYERS;
  const head = new Int32Array(cells).fill(-1), stamp = new Int32Array(1 << 18);
  let tris = new Float32Array(9 << 14), count = 0, next = new Int32Array(1 << 17), item = new Int32Array(1 << 17), links = 0, mark = 0;
  let x0 = 0, z0 = 0, work = null, done = true;
  const m = new THREE.Matrix4(), p = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()], ball = new THREE.Sphere(), centre = new THREE.Vector3();
  const grow = (a, n) => { const b = new a.constructor(n); b.set(a); return b; };
  const clampCell = (v, n) => Math.max(0, Math.min(n - 1, v));

  function add() {
    let ax = Infinity, ay = Infinity, az = Infinity, bx = -Infinity, by = -Infinity, bz = -Infinity;
    for (let i = 0; i < 3; i++) {
      const v = p[i];
      ax = Math.min(ax, v.x); bx = Math.max(bx, v.x); ay = Math.min(ay, v.y); by = Math.max(by, v.y); az = Math.min(az, v.z); bz = Math.max(bz, v.z);
    }
    const X = 2 * reach;
    if (bx < x0 || ax > x0 + X || bz < z0 || az > z0 + X || by < LOW || ay > HIGH || count === stamp.length) return;
    if (tris.length < count * 9 + 9) tris = grow(tris, tris.length * 2);
    for (let i = 0; i < 3; i++) { tris[count * 9 + i * 3] = p[i].x; tris[count * 9 + i * 3 + 1] = p[i].y; tris[count * 9 + i * 3 + 2] = p[i].z; }
    // The plane of a large face misses most of the cells in its bounds.
    const ux = p[1].x - p[0].x, uy = p[1].y - p[0].y, uz = p[1].z - p[0].z, wx = p[2].x - p[0].x, wy = p[2].y - p[0].y, wz = p[2].z - p[0].z;
    const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx, d = nx * p[0].x + ny * p[0].y + nz * p[0].z;
    const half = (Math.abs(nx) + Math.abs(ny) + Math.abs(nz)) * CELL * .5 * 1.001;
    const i0 = clampCell(Math.floor((ax - x0) / CELL), side), i1 = clampCell(Math.floor((bx - x0) / CELL), side);
    const j0 = clampCell(Math.floor((ay - LOW) / CELL), LAYERS), j1 = clampCell(Math.floor((by - LOW) / CELL), LAYERS);
    const k0 = clampCell(Math.floor((az - z0) / CELL), side), k1 = clampCell(Math.floor((bz - z0) / CELL), side);
    for (let k = k0; k <= k1; k++) for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const off = nx * (x0 + (i + .5) * CELL) + ny * (LOW + (j + .5) * CELL) + nz * (z0 + (k + .5) * CELL) - d;
      if (Math.abs(off) > half) continue;
      const c = (k * side + i) * LAYERS + j;
      if (links === next.length) { next = grow(next, links * 2); item = grow(item, links * 2); }
      item[links] = count; next[links] = head[c]; head[c] = links++;
    }
    count++;
  }

  // Everything solid that stands still, one mesh after the other.
  function* read(scene, keep) {
    const list = [];
    (function walk(o) {
      if (!o.visible || !keep(o)) return;
      if (o.isMesh && o.layers.isEnabled(0) && !(Array.isArray(o.material) ? o.material[0] : o.material).transparent) list.push(o);
      for (const child of o.children) walk(child);
    })(scene);
    yield;
    let budget = SLICE;
    const far = reach * 1.45;
    for (const o of list) {
      const g = o.geometry, pos = g.attributes.position, index = g.index, n = index ? index.count : pos.count;
      if (!g.boundingSphere) g.computeBoundingSphere();
      for (let i = 0, all = o.isInstancedMesh ? o.count : 1; i < all; i++) {
        if (o.isInstancedMesh) { o.getMatrixAt(i, m); m.premultiply(o.matrixWorld); } else m.copy(o.matrixWorld);
        ball.copy(g.boundingSphere).applyMatrix4(m);
        if (--budget < 0) { yield; budget = SLICE; }
        if (Math.hypot(ball.center.x - centre.x, ball.center.z - centre.z) > ball.radius + far) continue;
        for (let t = Math.max(0, g.drawRange.start), end = Math.min(n, g.drawRange.start + g.drawRange.count); t < end; t += 3) {
          for (let v = 0; v < 3; v++) p[v].fromBufferAttribute(pos, index ? index.getX(t + v) : t + v).applyMatrix4(m);
          add();
          if (--budget < 0) { yield; budget = SLICE; }
        }
      }
    }
  }

  function begin(scene, at, keep) {
    head.fill(-1); stamp.fill(0); count = links = mark = 0; done = false;
    centre.copy(at); x0 = at.x - reach; z0 = at.z - reach;
    work = read(scene, keep);
  }
  function step() {
    if (!done && work.next().done) { done = true; work = null; }
    return done;
  }

  // The first solid thing between two points, as a share of the way. 1 = nothing.
  function sight(from, to) {
    const dx = to.x - from.x, dy = to.y - from.y, dz = to.z - from.z, len = Math.hypot(dx, dy, dz);
    mark++;
    let best = 1;
    const ox = (from.x - x0) / CELL, oy = (from.y - LOW) / CELL, oz = (from.z - z0) / CELL, sx = dx / CELL, sy = dy / CELL, sz = dz / CELL;
    let i = Math.floor(ox), j = Math.floor(oy), k = Math.floor(oz);
    const ti = sx ? Math.abs(1 / sx) : Infinity, tj = sy ? Math.abs(1 / sy) : Infinity, tk = sz ? Math.abs(1 / sz) : Infinity;
    let ni = sx > 0 ? (i + 1 - ox) * ti : sx < 0 ? (ox - i) * ti : Infinity;
    let nj = sy > 0 ? (j + 1 - oy) * tj : sy < 0 ? (oy - j) * tj : Infinity;
    let nk = sz > 0 ? (k + 1 - oz) * tk : sz < 0 ? (oz - k) * tk : Infinity;
    for (let guard = 0, t = 0; guard < 400 && t <= best; guard++) {
      if (i >= 0 && i < side && k >= 0 && k < side && j >= 0 && j < LAYERS)
        for (let l = head[(k * side + i) * LAYERS + j]; l >= 0; l = next[l]) {
          const f = item[l];
          if (stamp[f] === mark) continue;
          stamp[f] = mark;
          const a = f * 9, ax = tris[a], ay = tris[a + 1], az = tris[a + 2];
          const ex = tris[a + 3] - ax, ey = tris[a + 4] - ay, ez = tris[a + 5] - az, fx = tris[a + 6] - ax, fy = tris[a + 7] - ay, fz = tris[a + 8] - az;
          const hx = dy * fz - dz * fy, hy = dz * fx - dx * fz, hz = dx * fy - dy * fx, det = ex * hx + ey * hy + ez * hz;
          if (Math.abs(det) < 1e-12) continue;
          const qx = from.x - ax, qy = from.y - ay, qz = from.z - az, u = (qx * hx + qy * hy + qz * hz) / det;
          if (u < -1e-6 || u > 1 + 1e-6) continue;
          const rx = qy * ez - qz * ey, ry = qz * ex - qx * ez, rz = qx * ey - qy * ex, w = (dx * rx + dy * ry + dz * rz) / det;
          if (w < -1e-6 || u + w > 1 + 1e-6) continue;
          const s = (fx * rx + fy * ry + fz * rz) / det;
          if (s >= 0 && s < best) best = s;
        }
      if (ni <= nj && ni <= nk) { t = ni; ni += ti; i += Math.sign(sx); }
      else if (nj <= nk) { t = nj; nj += tj; j += Math.sign(sy); }
      else { t = nk; nk += tk; k += Math.sign(sz); }
      if (t === Infinity) break;
    }
    return len ? best : 1;
  }

  // Nothing solid within r of the point.
  const face = new THREE.Triangle(), spot = new THREE.Vector3();
  function roomy(at, r) {
    mark++;
    for (let k = Math.floor((at.z - r - z0) / CELL); k <= Math.floor((at.z + r - z0) / CELL); k++)
      for (let j = Math.floor((at.y - r - LOW) / CELL); j <= Math.floor((at.y + r - LOW) / CELL); j++)
        for (let i = Math.floor((at.x - r - x0) / CELL); i <= Math.floor((at.x + r - x0) / CELL); i++) {
          if (i < 0 || k < 0 || i >= side || k >= side) return false;      // unknown ground
          if (j < 0 || j >= LAYERS) continue;
          for (let l = head[(k * side + i) * LAYERS + j]; l >= 0; l = next[l]) {
            const f = item[l];
            if (stamp[f] === mark) continue;
            stamp[f] = mark;
            face.a.fromArray(tris, f * 9); face.b.fromArray(tris, f * 9 + 3); face.c.fromArray(tris, f * 9 + 6);
            face.closestPointToPoint(at, spot);
            if (spot.distanceToSquared(at) < r * r) return false;
          }
        }
    return true;
  }
  const covers = p => Math.abs(p.x - x0 - reach) < reach && Math.abs(p.z - z0 - reach) < reach;   // read at all
  return { begin, step, sight, roomy, covers, get ready() { return done; }, get triangles() { return count; } };
}
