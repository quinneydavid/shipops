// The harbour: every new image pushed to the registry arrives by ship. The ship sails up the river from off the map,
// waits its turn at the anchorage, berths at the quay, the container crane lifts the image container off (straight onto
// the waiting truck, or onto a set-down bay when the truck is not there yet), then the ship turns in the river and
// sails back off the map. One berth, a queue at the anchorage, a separate outbound lane: ships never overlap and never
// appear or vanish on screen. Trucks come from the project's base (war3d drives them on the roads and over the bridge),
// queue on the harbour road, take the container and drive it home. Everything is generated from code.
import * as THREE from "/static/vendor/three.module.min.js";
import { kit } from "/static/js/buildings.js";
import { HARBOUR as H } from "/static/js/world.js";

const { V, pb, pcyl, pbar, vcMesh, bx, paint } = kit;
const CZ = H.craneZ;
const OFF = 95;                                        // ships come and go this far down the river, like the road traffic
const LANE_IN = 6.4, LANE_OUT = 2.5, TURN_X = 4.5, DOCK_X = 6.62, SHIP_L = 2.7;   // SHIP_L = half the length
const CW = 0.5, CH = 0.5, CL = 1.16;                   // container
const IMG = V(0.27, 0.74, 0);                          // the image container on the ship: second tier, middle bay (bottom centre)
const DOCK_Z = CZ + IMG.z;                             // berthed facing upstream (yaw PI): local z -> world -z, under the crane
const ANCHOR_Z = 33.5, GAP = 6.8, CRUISE = 2.4;        // first waiting spot, spacing between ships, top speed
const TRAVEL_Y = 1.95, TROLLEY_Y = 3.0, PARK_X = 10.4; // spreader height when travelling (clears ship and stacks)
const APRON = [10.75, 11.35, 11.95];                   // set-down bays under the crane (x)
const BED = V(0, 0.455, -0.36);                        // the truck's bed (bottom centre of a container), truck frame
const STAND = V(9.75, H.y, CZ - BED.z);                // truck parked so its bed is under the crane
const SPOTS = [STAND, V(9.75, 0, 18.0), V(9.75, 0, 15.4), V(9.75, 0, 12.8), V(9.75, 0, 10.2)];   // queue on the harbour road
const ENTRY = V(9.75, 0, 8.0);                         // where trucks join the harbour queue (south of the lab junction)
// loaded trucks drive on round the stacks and leave on the other lane (no turning on the spot under the crane)
const EXIT = [[9.85, 26.7], [10.9, 27.85], [13.6, 27.8], [13.65, 21.2], [12.7, 20.25], [8.75, 20.25], [8.7, 8.0]];
const MAX_JOBS = 4, JAM_S = 180;                       // more than this, or the oldest job older than JAM_S: the caller falls back
const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const toward = (cur, want, sp, dt) => { const d = want - cur; if (Math.abs(d) < 0.004) return want;   // eases in over the last 0.4
  return cur + Math.sign(d) * Math.min(Math.abs(d), sp * dt * Math.min(1, 0.15 + Math.abs(d) / 0.4)); };

// a 20-foot box at map scale: ribbed sides, darker rails, door bars. Origin at the bottom centre, long side along z.
export function containerParts(color, detail = true) {
  const c = new THREE.Color(color), P = [pb(CW, CH, CL, 0, CH / 2, 0, color), pb(CW + 0.02, 0.04, CL + 0.02, 0, 0.02, 0, 0x3a3c3a), pb(CW + 0.02, 0.04, CL + 0.02, 0, CH - 0.02, 0, c.clone().multiplyScalar(0.72))];
  if (detail) { for (let k = -2; k <= 2; k++) P.push(pb(CW + 0.02, CH - 0.1, 0.03, 0, CH / 2, k * 0.22, c.clone().multiplyScalar(0.82)));
    P.push(pb(0.03, CH - 0.08, 0.03, -0.12, CH / 2, CL / 2 + 0.01, 0x2a2c2e), pb(0.03, CH - 0.08, 0.03, 0.12, CH / 2, CL / 2 + 0.01, 0x2a2c2e)); }
  return P;
}

// --- the ship: a small container feeder. Hull, superstructure and deck cargo are one painted mesh; forward is +z ------
function hullShape(inset = 0) {
  const w = 0.72 - inset, s = new THREE.Shape();
  [[-w + 0.06, -SHIP_L + inset], [w - 0.06, -SHIP_L + inset], [w, -SHIP_L + 0.4], [w, 1.75], [w * 0.68, 2.3 - inset], [0, SHIP_L - inset * 1.6], [-w * 0.68, 2.3 - inset], [-w, 1.75], [-w, -SHIP_L + 0.4]]
    .forEach(([x, z], i) => (i ? s.lineTo(x, z) : s.moveTo(x, z)));
  return s;
}
const slab = (shape, y0, h, color) => { const g = new THREE.ExtrudeGeometry(shape, { depth: h, bevelEnabled: false }); g.rotateX(Math.PI / 2); g.translate(0, y0 + h, 0); return paint(g, color); };
let hullGeo = null, winGeo = null, navGeo = null;
function shipHull() {   // shared by every ship (built once)
  if (hullGeo) return; const HULL = 0x38444c, WHITE = 0xe2dfd4, D = 0x2f3336;
  const bulwark = hullShape(); bulwark.holes.push(hullShape(0.05));
  const P = [slab(hullShape(), -0.34, 0.14, 0x7a2e24), slab(hullShape(), -0.2, 0.03, 0xcfcac0), slab(hullShape(), -0.17, 0.35, HULL), slab(hullShape(0.05), 0.18, 0.015, 0x5b6158), slab(bulwark, 0.18, 0.09, HULL),
    pb(1.2, 0.05, 3.7, 0, 0.215, 0, 0x4a5258),                                                               // hatch covers
    pb(1.26, 0.4, 0.82, 0, 0.395, -2.2, WHITE), pb(1.12, 0.34, 0.72, 0, 0.765, -2.24, WHITE), pb(1.0, 0.3, 0.42, 0, 1.085, -2.05, WHITE),   // accommodation + bridge
    pb(1.5, 0.05, 0.3, 0, 0.955, -1.98, WHITE), pb(1.06, 0.04, 0.48, 0, 1.255, -2.05, 0xbdb9ae), pb(0.012, 0.18, 0.3, -0.75, 1.07, -1.98, WHITE), pb(0.012, 0.18, 0.3, 0.75, 1.07, -1.98, WHITE),
    pb(0.3, 0.56, 0.28, 0, 1.215, -2.47, HULL), pb(0.31, 0.08, 0.29, 0, 1.33, -2.47, 0xd2a41c), pb(0.32, 0.04, 0.3, 0, 1.51, -2.47, 0x1c1d1e),   // funnel
    pcyl(0.018, 0.018, 0.5, 0, 1.5, -2.05, D, 5), pb(0.32, 0.03, 0.05, 0, 1.6, -2.05, D), pcyl(0.022, 0.022, 0.72, 0, 0.55, 2.12, D, 5),   // mast + radar, foremast
    pb(0.16, 0.12, 0.5, 0.7, 0.66, -2.35, 0xc8642a), pb(0.16, 0.12, 0.5, -0.7, 0.66, -2.35, 0xc8642a),        // lifeboats
    pcyl(0.04, 0.05, 0.08, 0.5, 0.24, 2.25, D, 6), pcyl(0.04, 0.05, 0.08, -0.5, 0.24, 2.25, D, 6), pcyl(0.04, 0.05, 0.08, 0.6, 0.24, -2.55, D, 6), pcyl(0.04, 0.05, 0.08, -0.6, 0.24, -2.55, D, 6)];
  hullGeo = kit.merge(P);
  // windows (lit at night with the lamps) and navigation lights (port red, starboard green, white mast and stern lights)
  const W = [bx(0.86, 0.11, 0.012, 0, 1.12, -1.835), bx(0.6, 0.1, 0.012, 0, 1.12, -2.265)];
  for (const s of [-1, 1]) { W.push(bx(0.012, 0.1, 0.3, s * 0.505, 1.12, -2.05)); for (let k = 0; k < 3; k++) W.push(bx(0.012, 0.08, 0.12, s * 0.635, 0.45, -2.45 + k * 0.25), bx(0.012, 0.08, 0.12, s * 0.565, 0.8, -2.45 + k * 0.22)); }
  winGeo = kit.merge(W);
  navGeo = kit.merge([paint(bx(0.05, 0.05, 0.05, 0.76, 1.03, -1.9), 0xff3020), paint(bx(0.05, 0.05, 0.05, -0.76, 1.03, -1.9), 0x30ff60),
    paint(bx(0.05, 0.05, 0.05, 0, 1.77, -2.05), 0xfff4d8), paint(bx(0.05, 0.05, 0.05, 0, 0.93, 2.12), 0xfff4d8), paint(bx(0.05, 0.05, 0.05, 0, 0.5, -2.71), 0xfff4d8)]);
}
// foam: a V from the bow and churned water behind the stern (canvas bottom = bow)
let wakeTex = null;
function wakeTexture() {
  if (wakeTex) return wakeTex; const c = document.createElement("canvas"); c.width = 64; c.height = 256; const x = c.getContext("2d");
  let s = 7; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 260; i++) { const t = r(), side = r() < 0.5 ? -1 : 1, y = 250 - t * 240, xx = 32 + side * (3 + t * 27) + (r() - 0.5) * 4;
    x.fillStyle = `rgba(255,255,255,${(0.6 - t * 0.45) * (0.5 + r() * 0.5)})`; x.beginPath(); x.ellipse(xx, y, 1 + r() * 2, 2 + r() * 4, 0, 0, 7); x.fill(); }
  for (let i = 0; i < 160; i++) { const t = r(); x.fillStyle = `rgba(255,255,255,${(0.55 - t * 0.5) * r()})`; x.beginPath(); x.ellipse(32 + (r() - 0.5) * (8 + t * 22), 150 - t * 145, 1 + r() * 3, 1 + r() * 3, 0, 0, 7); x.fill(); }
  wakeTex = new THREE.CanvasTexture(c); return wakeTex;
}
const CARGO = [0x8a4a32, 0x5d6b3c, 0xa8996c, 0x5a6e7a, 0x7a7d80, 0x6e3a2e, 0x4f5f52];

export function createHarbour(scene, world, { sound, calm = false, team, truck, loaded, docked, alive }) {
  shipHull();
  const navM = new THREE.MeshBasicMaterial({ vertexColors: true, fog: false });
  const wakeM = () => new THREE.MeshBasicMaterial({ map: wakeTexture(), transparent: true, opacity: 0, depthWrite: false });

  // --- container crane on rails: static gantry, a trolley on the boom, ropes and a spreader --------------------------
  const crane = new THREE.Group(); crane.position.set(0, 0, CZ); scene.add(crane);
  { const P = [], Y = H.y, [xw, xl] = H.legX, lz = H.legZ, top = 2.8, C = 0xd29a1c, CD = 0x9a7016, D = 0x2f3336;
    for (const x of [xw, xl]) { for (const z of [-lz, lz]) P.push(pb(0.22, top - Y, 0.22, x, (top + Y) / 2, z, C));
      P.push(pb(0.3, 0.2, 2 * lz + 0.7, x, Y + 0.16, 0, C), pb(0.34, 0.12, 0.5, x, Y + 0.06, -lz - 0.1, D), pb(0.34, 0.12, 0.5, x, Y + 0.06, lz + 0.1, D), pb(0.26, 0.24, 2 * lz + 0.26, x, top, 0, C)); }
    for (const z of [-lz, lz]) P.push(pb(xl - xw, 0.18, 0.18, (xw + xl) / 2, 1.95, z, CD));                                      // portal ties (trucks pass under)
    for (const z of [-0.42, 0.42]) P.push(pb(9.6, 0.22, 0.14, 9.1, TROLLEY_Y - 0.11, z, C));                                    // boom girders
    for (let x = 4.5; x < 13.8; x += 1.15) P.push(pb(0.06, 0.06, 0.84, x, TROLLEY_Y - 0.19, 0, CD));
    const apex = (z) => V(xl - 0.85, 4.75, z);
    for (const s of [-1, 1]) P.push(pbar(V(xl, top, s * lz), apex(s * 0.36), 0.12, C), pbar(V(xl - 1.7, TROLLEY_Y, s * 0.42), apex(s * 0.36), 0.1, C),
      pbar(apex(s * 0.36), V(4.4, TROLLEY_Y, s * 0.42), 0.035, D), pbar(apex(s * 0.36), V(13.8, TROLLEY_Y, s * 0.42), 0.035, D));   // A-frame, fore- and backstays
    P.push(pb(0.2, 0.12, 0.9, xl - 0.85, 4.78, 0, C), pb(1.0, 0.45, 0.95, 13.35, TROLLEY_Y + 0.225, 0, 0xd8d4c8), pb(1.04, 0.04, 0.99, 13.35, TROLLEY_Y + 0.47, 0, 0xa9aca2),
      pb(0.3, 0.3, 0.12, 4.42, TROLLEY_Y - 0.1, 0, C));                                                                         // apex beam, machinery house, boom tip
    crane.add(vcMesh(P));
    crane.add(new THREE.Mesh(kit.merge([6.0, 9.0, 11.6].flatMap((x) => [bx(0.16, 0.05, 0.12, x, TROLLEY_Y - 0.25, -0.3), bx(0.16, 0.05, 0.12, x, TROLLEY_Y - 0.25, 0.3)])), world.bulbM)); }
  const aviation = new THREE.Mesh(new THREE.SphereGeometry(0.06, 6, 4), new THREE.MeshStandardMaterial({ color: 0x330000, emissive: 0xff3020, emissiveIntensity: 2 }));
  aviation.position.set(H.legX[1] - 0.85, 4.9, 0); crane.add(aviation);
  const trolley = new THREE.Group(); trolley.position.x = PARK_X; crane.add(trolley);
  trolley.add(vcMesh([pb(0.56, 0.14, 1.0, 0, TROLLEY_Y + 0.07, 0, 0x2f3336), pb(0.4, 0.1, 0.62, 0, TROLLEY_Y - 0.02, 0, 0x9a7016),
    pbar(V(-0.1, TROLLEY_Y, 0.5), V(-0.1, TROLLEY_Y - 0.3, 0.68), 0.04, 0x2f3336), pb(0.36, 0.3, 0.32, -0.1, TROLLEY_Y - 0.46, 0.7, 0xd8d4c8),
    pb(0.3, 0.14, 0.012, -0.1, TROLLEY_Y - 0.42, 0.865, 0x23323c), pb(0.012, 0.14, 0.24, -0.285, TROLLEY_Y - 0.42, 0.7, 0x23323c)]));   // carriage, operator cab
  const ropes = vcMesh([-1, 1].flatMap((s) => [pb(0.015, 1, 0.015, s * 0.18, -0.5, 0.45, 0x1c1d1e), pb(0.015, 1, 0.015, s * 0.18, -0.5, -0.45, 0x1c1d1e)]), { shadow: false });
  ropes.position.y = TROLLEY_Y - 0.07; trolley.add(ropes);
  const spreader = new THREE.Group(); spreader.position.y = TRAVEL_Y; trolley.add(spreader);
  spreader.add(vcMesh([pb(CW + 0.06, 0.07, CL + 0.06, 0, 0.035, 0, 0x9a7016), pb(0.36, 0.1, 0.32, 0, 0.12, 0, 0x2f3336), pb(0.1, 0.05, 0.12, 0, 0.06, CL / 2 + 0.05, 0x2f3336), pb(0.1, 0.05, 0.12, 0, 0.06, -CL / 2 - 0.05, 0x2f3336)]));

  const ships = [], jobs = []; let tq = [], leaving = null, task = null, T = 0, nextId = 1;
  function makeShip(job) {
    const g = new THREE.Group(), body = new THREE.Group(); g.add(body);
    body.add(new THREE.Mesh(hullGeo, kit.VC.flat)); body.children[0].castShadow = body.children[0].receiveShadow = true;
    body.add(new THREE.Mesh(winGeo, world.windowM || world.bulbM)); body.add(new THREE.Mesh(navGeo, navM));
    // deck cargo: two rows of three bays, a few stacked two high; the image container goes on top of the middle bay
    let s = job.id * 9301 + 49297; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647), P = [];
    for (const z of [1.2, 0, -1.2]) for (const x of [-0.27, 0.27]) { P.push(...containerParts(CARGO[Math.floor(r() * CARGO.length)], false).map((q) => q.translate(x, 0.24, z)));
      if (!(x === IMG.x && z === IMG.z) && r() < 0.35) P.push(...containerParts(CARGO[Math.floor(r() * CARGO.length)], false).map((q) => q.translate(x, 0.74, z))); }
    const cargo = vcMesh(P); body.add(cargo);
    const c = job.container; c.position.copy(IMG); body.add(c);
    const wakeG = new THREE.PlaneGeometry(2.6, 7); wakeG.rotateX(-Math.PI / 2);
    const wake = new THREE.Mesh(wakeG, wakeM()); wake.position.set(0, -0.235, SHIP_L + 0.05 - 3.5); wake.renderOrder = 2; g.add(wake);
    g.position.set(LANE_IN, 0, OFF); g.rotation.y = Math.PI; scene.add(g);
    return { g, body, cargo, wake, job, state: "in", v: CRUISE, k: 0, ph: job.id * 1.7 };
  }

  // --- trucks: dispatch per job, queue at the stand in arrival order, hand over when loaded -------------------------
  function trucks() {
    for (const j of jobs) if (!j.loaded && (!j.truck || !alive(j.truck))) { tq = tq.filter((u) => u !== j.truck); j.truck = truck(j); }
    for (const j of jobs) { const u = j.truck;
      if (u && !j.loaded && !tq.includes(u) && u.atSpot && Math.hypot(u.m.position.x - ENTRY.x, u.m.position.z - ENTRY.z) < 0.6) { tq.push(u); u.convoy = null; } }
    const standFree = !leaving || !alive(leaving) || leaving.m.position.distanceTo(STAND) > 2.4;
    tq.forEach((u, i) => { const k = Math.min(SPOTS.length - 1, i + (standFree ? 0 : 1)); if (u.spot !== k) { u.spot = k; u.atSpot = false; u.path = [SPOTS[k].clone()]; } });
  }

  // --- ships: in along the inbound lane, anchorage queue, berth, turn, out along the outbound lane --------------------
  const lane = (s) => s.state !== "out";
  function sail(dt, t) {
    const busy = ships.some((s) => s.state === "berth" || s.state === "docked" || s.state === "unmoor" || s.state === "turn" || (s.state === "out" && s.g.position.x > 3.4));
    const waiting = ships.filter((s) => s.state === "in").sort((a, b) => a.job.id - b.job.id);
    if (!busy && waiting.length) waiting.shift().state = "berth";   // the berth is clear: next in line comes alongside
    for (let i = ships.length - 1; i >= 0; i--) { const s = ships[i], p = s.g.position;
      if (s.state === "in" || s.state === "berth") {
        let want = s.state === "berth" ? DOCK_Z : ANCHOR_Z + GAP * waiting.indexOf(s);
        for (const o of ships) if (o !== s && lane(o) && o.g.position.z < p.z) want = Math.max(want, o.g.position.z + GAP);   // room to the ship ahead
        const dist = p.z - want, vWant = dist > 0 ? Math.min(CRUISE, Math.sqrt(2 * 0.42 * dist) + 0.02) : 0;
        s.v = Math.max(0, s.v + Math.max(-0.9 * dt, Math.min(0.5 * dt, vWant - s.v))); p.z -= Math.min(s.v * dt, Math.max(0, dist));
        if (s.state === "berth") { p.x = LANE_IN + (DOCK_X - LANE_IN) * (1 - sstep(0, 4, dist));
          if (dist < 0.01 && s.v < 0.06) { s.state = "docked"; s.v = 0; p.set(DOCK_X, 0, DOCK_Z); sound?.play("horn"); docked?.(s.job); } }
      } else if (s.state === "docked") { if (s.job.lifted && (s.leave = (s.leave ?? 2.2) - dt) <= 0) { s.state = "unmoor"; s.k = 0; } }
      else if (s.state === "unmoor") { s.k = Math.min(1, s.k + dt / 3); p.x = DOCK_X + (TURN_X - DOCK_X) * sstep(0, 1, s.k); if (s.k >= 1) { s.state = "turn"; s.k = 0; } }
      else if (s.state === "turn") { s.k = Math.min(1, s.k + dt / 7); s.g.rotation.y = Math.PI * (1 + sstep(0, 1, s.k)); s.v = 0.4;   // swings round via west, clear of the quay
        if (s.k >= 1) { s.state = "out"; s.g.rotation.y = 0; s.v = 0; } }
      else if (s.state === "out") { s.v = Math.min(CRUISE, s.v + 0.35 * dt); p.z += s.v * dt; p.x = TURN_X + (LANE_OUT - TURN_X) * sstep(0, 5, p.z - DOCK_Z);
        if (p.z > OFF) { scene.remove(s.g); s.cargo.geometry.dispose(); s.wake.geometry.dispose(); s.wake.material.dispose(); ships.splice(i, 1); continue; } }   // far down the river now
      // afloat: a gentle bob and roll (not with reduced motion), foam with speed
      if (!calm) { s.body.position.y = Math.sin(t * 1.1 + s.ph) * 0.012; s.body.rotation.z = Math.sin(t * 0.8 + s.ph) * 0.012; s.body.rotation.x = Math.sin(t * 0.6 + s.ph) * 0.005; }
      s.wake.material.opacity = Math.min(1, s.v / CRUISE) * 0.6;
    }
  }

  // --- crane: one move at a time. Truck waiting at the stand comes first, then a ship's container to a free bay ------
  const freeBay = () => APRON.findIndex((_, i) => !jobs.some((j) => j.slot === i && (j.where === "apron" || j.where === "crane")));
  function pick() {
    const head = tq[0], stand = head && head.spot === 0 && head.atSpot ? head : null, ship = ships.find((s) => s.state === "docked" && s.job.where === "ship");
    if (stand && stand.job.where === "apron") return { job: stand.job, from: "apron", truck: stand };
    if (stand && ship && ship.job === stand.job) return { job: ship.job, from: "ship", truck: stand };
    const bay = ship ? freeBay() : -1; if (bay >= 0) { ship.job.slot = bay; return { job: ship.job, from: "ship", truck: null }; }
    return null;
  }
  const src = (k) => k.from === "ship" ? k.job.container.getWorldPosition(new THREE.Vector3()) : V(APRON[k.job.slot], H.y, CZ);
  const dst = (k) => k.truck ? k.truck.m.localToWorld(BED.clone()) : V(APRON[k.job.slot], H.y, CZ);
  function hoist(dt) {
    if (!task && !(task = pick())) { trolley.position.x = toward(trolley.position.x, PARK_X, 1.2, dt); spreader.position.y = toward(spreader.position.y, TRAVEL_Y, 0.85, dt); }
    else { const k = task, x = trolley.position, y = spreader.position, c = k.job.container;
      if (k.ph == null) { k.ph = 0; k.wait = 0; }
      if (k.ph === 0) { y.y = toward(y.y, TRAVEL_Y, 0.85, dt); if (y.y === TRAVEL_Y && (x.x = toward(x.x, src(k).x, 1.5, dt)) === src(k).x) k.ph = 1; }
      else if (k.ph === 1) { if ((y.y = toward(y.y, src(k).y + CH, 0.85, dt)) === src(k).y + CH) { k.ph = 2; k.wait = 0.5; } }
      else if (k.ph === 2) { if ((k.wait -= dt) <= 0) { spreader.attach(c); c.position.set(0, -CH, 0); c.rotation.set(0, 0, 0); k.job.where = "crane"; k.ph = 3; } }
      else if (k.ph === 3) { if ((y.y = toward(y.y, TRAVEL_Y, 0.85, dt)) === TRAVEL_Y) { if (k.from === "ship") k.job.lifted = true; k.ph = 4; } }
      else if (k.ph === 4) { const d = dst(k); if ((x.x = toward(x.x, d.x, 1.5, dt)) === d.x) k.ph = 5; }
      else if (k.ph === 5) { const d = dst(k); if ((y.y = toward(y.y, d.y + CH, 0.85, dt)) === d.y + CH) { k.ph = 6; k.wait = 0.5; } }
      else if (k.ph === 6) { if ((k.wait -= dt) <= 0) {
        if (k.truck) { k.truck.m.attach(c); c.position.copy(BED); c.rotation.set(0, 0, 0); k.job.where = "truck"; k.job.slot = null; k.job.loaded = true;
          tq = tq.filter((u) => u !== k.truck); leaving = k.truck; loaded(k.job, k.truck); }
        else { scene.attach(c); c.position.set(APRON[k.job.slot], H.y, CZ); c.rotation.set(0, 0, 0); k.job.where = "apron"; }
        k.ph = 7; } }
      else if (k.ph === 7) { if ((y.y = toward(y.y, TRAVEL_Y, 0.85, dt)) === TRAVEL_Y) task = null; } }
    const len = TROLLEY_Y - 0.07 - spreader.position.y - 0.17; ropes.scale.y = Math.max(0.05, len);
  }

  return {
    center: V(11.2, 0, 24.2), entry: ENTRY.clone(),
    exit: () => EXIT.map(([x, z]) => new THREE.Vector3(x, world.heightAt(x, z), z)),
    // a new image for project p (base node n): false when the harbour is full or jammed (the caller falls back)
    arrive(n, p, tag) {
      if (jobs.length >= MAX_JOBS || (jobs.length && T - jobs[0].t0 > JAM_S)) return false;
      const job = { id: nextId++, n, p, name: p.name, tag: String(tag || "latest"), t0: T, where: "ship", slot: null, loaded: false, lifted: false, truck: null };
      job.container = vcMesh(containerParts(team(p))); job.container.userData.cargo = job.name;
      job.ship = makeShip(job); ships.push(job.ship); jobs.push(job); return true;
    },
    update(t, dt, { lampsOn = 0 } = {}) {
      T += dt; navM.visible = lampsOn > 0.2; aviation.material.emissiveIntensity = Math.sin(t * 3) > 0 ? 2.5 : 0.3;
      trucks(); sail(dt, t); hoist(dt);
      for (let i = jobs.length - 1; i >= 0; i--) { const j = jobs[i]; if (j.loaded && j.ship.state === "out") jobs.splice(i, 1); }
    },
    status: () => ({ jobs: jobs.map((j) => ({ id: j.id, project: j.name, tag: j.tag, ship: j.ship.state, container: j.where, truck: j.truck ? (tq.includes(j.truck) ? `queue ${tq.indexOf(j.truck)}${j.truck.atSpot ? " (parked)" : ""}` : j.loaded ? "delivering" : "on the road") : null })),
      ships: ships.map((s) => ({ project: s.job.name, state: s.state, x: +s.g.position.x.toFixed(2), z: +s.g.position.z.toFixed(2) })), crane: task ? `move ${task.from} -> ${task.truck ? "truck" : "bay"} (step ${task.ph})` : "idle" }),
  };
}
