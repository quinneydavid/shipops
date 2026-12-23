// The old front line. Wrecks and ruins are scenery and never move. Smoke and
// distant gunfire appear only while a base has a current, measured threat.
import * as THREE from "/static/vendor/three.module.min.js";
import { MARCH } from "/static/js/territory.js";
import { serviceDistance } from "/static/js/queues.js";

const A = [-47, -30], B = [-60, 7];
export function frontDistance(x, z) {
  const dx = B[0] - A[0], dz = B[1] - A[1];
  const t = Math.min(1, Math.max(0, ((x - A[0]) * dx + (z - A[1]) * dz) / (dx * dx + dz * dz)));
  return Math.hypot(x - A[0] - t * dx, z - A[1] - t * dz);
}
// The moving front line runs in four lanes across this ground (frontline.js).
// Everything still keeps out of them, so a new position never stands in a wreck.
export const ROWS = [-24.2, -18.2, -12.2, -6.4], STEPS = 5, PITCH = 3.6;
const LANE = { half: 1.35, reach: 12.1 };
export const laneX = (z, step) => -49.5 - (z + 15.3) * .25 + PITCH * ((STEPS - 1) / 2 - step);
export function laneDistance(x, z) {
  let best = Infinity;
  for (let i = 0; i < ROWS.length; i++) {
    const dx = Math.max(0, Math.abs(x - laneX(ROWS[i], (STEPS - 1) / 2)) - LANE.reach), dz = Math.max(0, Math.abs(z - ROWS[i]) - LANE.half);
    best = Math.min(best, Math.hypot(dx, dz));
  }
  return best;
}
// Machines walk from the Foundry to the breach beside the road.
function marchDistance(x, z) {
  let best = Infinity;
  for (let i = 1; i < MARCH.length; i++) {
    const [ax, az] = MARCH[i - 1], dx = MARCH[i][0] - ax, dz = MARCH[i][1] - az;
    const t = Math.min(1, Math.max(0, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)));
    best = Math.min(best, Math.hypot(x - ax - t * dx, z - az - t * dz));
  }
  return best;
}
// kind: [on the line, strays elsewhere, clearance, smallest, largest]
const PROPS = {
  WreckTank: [5, 2, 1.7, .95, 1.1], Trench: [7, 0, 2, 1, 1.05], Pylon: [2, 1, 3.2, 1, 1.15],
  WreckSpindle: [7, 4, 1.4, .9, 1.25], Crater: [17, 15, 1.9, .55, 1.25],
  TankTrap: [22, 8, .8, .9, 1.2], BurntTree: [24, 14, .8, .7, 1.3],
  BurntCar: [3, 4, 1.1, 1, 1],
};
const CITY = ["RuinTower", "RuinBlock", "RuinStub"];

// Chosen before the plants, so nothing grows through a wreck.
export function layFront(rng, clear, height, low) {
  const out = [];
  const free = (x, z, r) => out.every(p => Math.hypot(p.x - x, p.z - z) > p.r + r);
  for (const [kind, [line, strays, r, min, max]] of Object.entries(PROPS)) {
    let placed = 0;
    const want = [line, Math.round(strays * (low ? .6 : 1))];
    for (let part = 0; part < 2; part++) for (let i = placed = 0; placed < want[part] && i < want[part] * 200; i++) {
      const t = rng(), spread = (rng() + rng() - 1) * 9;
      const x = part ? (rng() - .5) * 140 : A[0] + (B[0] - A[0]) * t + spread;
      const z = part ? (rng() - .5) * 112 : A[1] + (B[1] - A[1]) * t + spread * .35;
      const size = min + rng() * (max - min), turn = kind === "Trench" ? -1.24 + (rng() - .5) * .4 : rng() * 6.28;
      const h = height(x, z), reach = r * size;
      // Reject a slope that would leave one end hanging in the air.
      const flat = [[reach, 0], [-reach, 0], [0, reach], [0, -reach]].every(([a, b]) => Math.abs(height(x + a, z + b) - h) < .32);
      if (!flat || laneDistance(x, z) < reach + .1 || marchDistance(x, z) < reach + .8 || !clear(x, z, reach + 1.2) || serviceDistance(x, z) < reach + .2 || !free(x, z, reach)) continue;
      out.push({ kind, x, y: h - .37, z, r: reach, size, turn });
      placed++;
    }
  }
  // A dead city along the north and west edges, outside every patrol and flight.
  for (let i = 0; i < 24; i++) {
    const north = i < 14, x = north ? -84 + i * 11 : -88 - rng() * 14, z = north ? -70 - rng() * 15 : -54 + (i - 14) * 11;
    const kind = CITY[i % 3], size = .9 + rng() * .5;
    const turn = Math.floor(rng() * 4) * Math.PI / 2 + (rng() - .5) * .3;
    // The service roads to the build queues run through the gaps.
    if (serviceDistance(x, z) > 5 * size + .5) out.push({ kind, x, y: height(x, z) - .75, z, r: 5 * size, size, turn });
  }
  return out;
}

function softTexture() {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const x = c.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(.4, "rgba(255,255,255,.45)"); g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g; x.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

export function createFront(scene, model, layout, low) {
  const g = new THREE.Group(), pose = new THREE.Object3D();
  g.name = "Old front line";
  scene.add(g);
  const front = { g, layout: model ? layout : [], heat: 0, smoke: [], flashes: [], sync, update };
  if (!model) return front;
  for (const kind of [...Object.keys(PROPS), ...CITY]) {
    const list = layout.filter(p => p.kind === kind), part = model.scene.getObjectByName(kind);
    if (!list.length || !part) continue;
    const mesh = new THREE.InstancedMesh(part.geometry, part.material, list.length);
    mesh.name = kind;
    list.forEach((p, i) => {
      pose.position.set(p.x, p.y, p.z); pose.rotation.y = p.turn; pose.scale.setScalar(p.size); pose.updateMatrix();
      mesh.setMatrixAt(i, pose.matrix);
    });
    mesh.castShadow = !CITY.includes(kind); mesh.receiveShadow = true;
    mesh.computeBoundingSphere();
    g.add(mesh);
  }
  const map = softTexture(), calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sprite = options => {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map, transparent: true, opacity: 0, depthWrite: false, ...options }));
    s.layers.set(1); s.visible = false; g.add(s);
    return s;
  };
  const { smoke, flashes } = front, puffs = low ? 4 : 7;
  for (const p of layout.filter(p => p.kind === "WreckTank").slice(0, 5)) for (let i = 0; i < puffs; i++)
    smoke.push({ s: sprite({ color: 0x77716b }), p, k: i / puffs });
  layout.filter(p => CITY.includes(p.kind)).forEach((p, i) => {
    if (i % 4 === 0) flashes.push({ s: sprite({ color: 0xffa65a, blending: THREE.AdditiveBlending, fog: false }), p, wait: 1 + i * .37, t: 0 });
  });
  let threats = 0;
  function sync(n) { threats = n; if (!n) front.heat = 0; }
  function update(dt) {
    front.heat += ((threats ? Math.min(1, .4 + threats * .2) : 0) - front.heat) * Math.min(1, dt);
    const on = threats > 0;
    for (const m of smoke) {
      m.s.visible = on;
      if (!on) continue;
      m.k = (m.k + dt * .09) % 1;
      m.s.position.set(m.p.x + m.k * 2.6, m.p.y + .7 + m.k * 6.5, m.p.z - m.k * .8);
      m.s.scale.setScalar(1.1 + m.k * 3.6);
      m.s.material.opacity = .85 * front.heat * Math.sin(Math.PI * m.k);
    }
    // One slow swell per gun, several seconds apart. Never a strobe.
    for (const f of flashes) {
      if (on && !calm && f.t <= 0 && (f.wait -= dt) <= 0) { f.t = .9; f.wait = (4 + Math.random() * 7) / Math.max(.4, front.heat); }
      f.t = on ? Math.max(0, f.t - dt) : 0;
      f.s.visible = f.t > 0;
      if (!f.s.visible) continue;
      f.s.position.set(f.p.x, f.p.y + 4, f.p.z - 4);
      f.s.scale.setScalar(15);
      f.s.material.opacity = .55 * Math.sin(Math.PI * f.t / .9);
    }
  }
  return front;
}
