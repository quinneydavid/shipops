// The harbour: every new image pushed to the registry arrives by ship. The ship sails up the river from off the map,
// waits its turn at the anchorage, berths at the quay, the container crane lifts the image container off (straight onto
// the waiting truck, or onto a set-down bay when the truck is not there yet), then the ship turns in the river and
// sails back off the map. One berth, a queue at the anchorage, a separate outbound lane: ships never overlap and never
// appear or vanish on screen. Trucks come from the project's base (war3d drives them on the roads and over the bridge),
// queue on the harbour road, take the container and drive it home.
// Exports go the other way: a published project's truck brings a container, the crane puts it on an empty ship and the
// ship carries it down the river. Both share the berth, the crane, the bays and the truck queue. An export calls for its
// ship only once its truck has joined the queue, so every truck ahead of it belongs to a ship ahead of its own, and a
// loaded truck can always set down in a bay. That rules out a truck and a ship waiting for each other. The Blender source for the terminal is tools/blender/dockyard.py.
import * as THREE from "/static/vendor/three.module.min.js";
import { painted } from "/static/js/models.js";
import { HARBOUR as H } from "/static/js/world.js";

const V = (x,y,z) => new THREE.Vector3(x,y,z);
const CZ = H.craneZ;
const OFF = 95;                                        // ships come and go this far down the river, like the road traffic
const LANE_IN = 6.4, LANE_OUT = 2.5, TURN_X = 4.5, DOCK_X = 6.62, SHIP_L = 2.7;   // SHIP_L = half the length
const CH = 0.5;                   // container
const IMG = V(0.27, 0.74, 0);                          // the image container on the ship: second tier, middle bay (bottom centre)
const DOCK_Z = CZ + IMG.z;                             // berthed facing upstream (yaw PI): local z -> world -z, under the crane
const ANCHOR_Z = 33.5, GAP = 6.8, CRUISE = 2.4;        // first waiting spot, spacing between ships, top speed
const TRAVEL_Y = 1.95, PARK_X = 10.4; // spreader height when travelling (clears ship and stacks)
const APRON = [10.75, 11.35, 11.95];                   // set-down bays under the crane (x)
const STAND = V(9.75, H.y, CZ + .36);                // truck parked so its bed is under the crane
// Offset the first waiting bay to clear the swinging tail of the loaded truck.
const SPOTS = [STAND, V(9.91, 0, 16.0), V(9.75, 0, 13.5), V(9.75, 0, 11.0), V(9.75, 0, 8.5)];   // queue on the harbour road
const ENTRY = V(9.75, 0, 8.0);                         // where trucks join the harbour queue (south of the lab junction)
// loaded trucks drive on round the stacks and leave on the other lane (no turning on the spot under the crane)
const EXIT = [[9.75, 26.25], [10.85, 27.14], [12.65, 27.14], [13.55, 26.12], [13.55, 21.48],
  [12.7, 20.46], [9.62, 20.46], [9.01, 19.37], [8.8, 17.8], [8.7, 8.0]];
const MAX_JOBS = 4, JAM_S = 180;                       // more than this, or the oldest job older than JAM_S: the caller falls back
const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const toward = (cur, want, sp, dt) => { const d = want - cur; if (Math.abs(d) < 0.004) return want;   // eases in over the last 0.4
  return cur + Math.sign(d) * Math.min(Math.abs(d), sp * dt * Math.min(1, 0.15 + Math.abs(d) / 0.4)); };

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

export function createHarbour(scene, world, { models, sound, calm = false, team, truck, loaded, emptied, docked, lifting, sailed, alive }) {
  const center = V(10, 1, CZ);
  if (!models.gantry || !models.feeder || !models.container || !models.quay) {
    // Retain the existing supply truck fallback while a model is unavailable.
    return { center, arrive: () => false, send: () => false, update() {}, status: () => ({ jobs: [], ships: [], crane: "offline" }) };
  }
  function lights(part) {
    if (part.material?.name === "Window") part.material = world.windowM;
    if (part.material?.name === "Bulb") part.material = world.bulbM;
  }
  const crane = models.gantry.scene.clone(true);
  crane.position.z = CZ;
  crane.traverse(lights);
  scene.add(crane);
  const trolley = crane.getObjectByName("Trolley"), spreader = crane.getObjectByName("Spreader");
  const ropes = crane.getObjectByName("Ropes");
  let beacon;
  crane.traverse(part => { if (part.material?.name === "Beacon") beacon = part.material; });
  const wakeG = new THREE.PlaneGeometry(2.6, 7).rotateX(-Math.PI / 2);
  const ships = [], jobs = [], waiting = [], tq = [];
  let leaving = null, task = null, T = 0, nextId = 1;
  function stow(c, body) { body.add(c); c.position.copy(IMG); c.rotation.set(0, Math.PI, 0); }
  function makeShip(job) {
    const g = new THREE.Group(), body = models.feeder.scene.clone(true);
    body.traverse(lights);
    g.add(body);
    if (!job.out) stow(job.container, body);
    const wake = new THREE.Mesh(wakeG, new THREE.MeshBasicMaterial({
      map: wakeTexture(), transparent: true, opacity: 0, depthWrite: false,
    }));
    wake.position.set(0, -.235, SHIP_L + .05 - 3.5);
    wake.renderOrder = 2; g.add(wake);
    // A burst of push events may all arrive on the same frame.
    let z = OFF;
    for (const other of ships) if (other.state === "in" || other.state === "berth") {
      z = Math.max(z, other.g.position.z + GAP);
    }
    g.position.set(LANE_IN, 0, z); g.rotation.y = Math.PI; scene.add(g);
    return { g, body, wake, job, state: "in", v: CRUISE, k: 0, ph: job.id * 1.7 };
  }

  // An import needs a truck until it is on one, an export until the crane has its container.
  const wantsTruck = j => j.out ? j.where === "base" || j.where === "truck" : !j.loaded && j.where !== "truck";
  // An empty truck pulls away from the stand by the same loop as a loaded one.
  function release(job, u) {
    const index = tq.indexOf(u);
    if (index >= 0) tq.splice(index, 1);
    if (alive(u)) { leaving = u; emptied?.(job, u); }
  }
  // Only let the next truck cross the return road after the loaded one has passed.
  function trucks(dt) {
    for (const j of jobs) if (wantsTruck(j) && (!j.truck || !alive(j.truck))) {
      const index = tq.indexOf(j.truck);
      if (index >= 0) tq.splice(index, 1);
      if (j.out && j.where === "truck") { j.container.removeFromParent(); j.where = "base"; }   // lost with its truck
      j.truck = truck(j);
      if (j.out && j.truck) {
        const c = j.container;
        j.truck.rig.bed.add(c); c.position.set(0, 0, 0); c.rotation.set(0, 0, 0); j.where = "truck";
      }
    }
    for (const j of jobs) {
      const u = j.truck;
      if (u && !j.loaded && !tq.includes(u) && u.atSpot && Math.hypot(u.m.position.x - ENTRY.x, u.m.position.z - ENTRY.z) < .6) {
        tq.push(u); u.convoy = null;
        if (j.out && !j.ship) { j.t0 = T; j.ship = makeShip(j); ships.push(j.ship); }
      }
    }
    if (leaving && (!alive(leaving) || leaving.m.position.z < 17)) leaving = null;
    for (let i = 0; i < tq.length; i++) {
      const u = tq[i], k = i + (leaving ? 1 : 0);
      if (u.spot !== k) {
        u.spot = k; u.atSpot = u.parked = false; u.path = [SPOTS[k].clone()];
      }
      if (k || !u.atSpot || u.parked) continue;
      // Mover brakes within .06 of its mark. Settle precisely under the twist locks.
      const p = u.m.position, angle = u.m.rotation.y;
      p.lerp(STAND, Math.min(1, dt * 15));
      u.m.rotation.y = toward(Math.atan2(Math.sin(angle), Math.cos(angle)), 0, 2, dt);
      if (p.distanceToSquared(STAND) < 1e-6 && !u.m.rotation.y && !u.mover.v) {
        p.copy(STAND); u.parked = true;
      }
    }
  }

  // --- ships: in along the inbound lane, anchorage queue, berth, turn, out along the outbound lane --------------------
  const lane = (s) => s.state !== "out";
  function sail(dt, t) {
    let busy = false;
    waiting.length = 0;
    for (const s of ships) {
      if (s.state === "in") waiting.push(s);
      else if (s.state !== "out" || s.g.position.x > 3.4) busy = true;
    }
    if (!busy && waiting.length) waiting.shift().state = "berth";   // the berth is clear: next in line comes alongside
    for (let i = ships.length - 1; i >= 0; i--) { const s = ships[i], p = s.g.position;
      if (s.state === "in" || s.state === "berth") {
        let want = s.state === "berth" ? DOCK_Z : ANCHOR_Z + GAP * waiting.indexOf(s);
        for (const o of ships) if (o !== s && lane(o) && o.g.position.z < p.z) want = Math.max(want, o.g.position.z + GAP);   // room to the ship ahead
        const dist = p.z - want, vWant = dist > 0 ? Math.min(CRUISE, Math.sqrt(2 * 0.42 * dist) + 0.02) : 0;
        s.v = Math.max(0, s.v + Math.max(-0.9 * dt, Math.min(0.5 * dt, vWant - s.v))); p.z -= Math.min(s.v * dt, Math.max(0, dist));
        if (s.state === "berth") { p.x = LANE_IN + (DOCK_X - LANE_IN) * (1 - sstep(0, 4, dist));
          if (dist < 0.01 && s.v < 0.06) { s.state = "docked"; s.v = 0; p.set(DOCK_X, 0, DOCK_Z); sound?.play("horn"); if (!s.job.out) docked?.(s.job); } }
      } else if (s.state === "docked") { if (s.job.lifted && (s.leave = (s.leave ?? 2.2) - dt) <= 0) { s.state = "unmoor"; s.k = 0; if (s.job.out) { sound?.play("horn"); sailed?.(s.job); } } }
      else if (s.state === "unmoor") { s.k = Math.min(1, s.k + dt / 3); p.x = DOCK_X + (TURN_X - DOCK_X) * sstep(0, 1, s.k); if (s.k >= 1) { s.state = "turn"; s.k = 0; } }
      else if (s.state === "turn") { s.k = Math.min(1, s.k + dt / 7); s.g.rotation.y = Math.PI * (1 + sstep(0, 1, s.k)); s.v = 0.4;   // swings round via west, clear of the quay
        if (s.k >= 1) { s.state = "out"; s.g.rotation.y = 0; s.v = 0; } }
      else if (s.state === "out") { s.v = Math.min(CRUISE, s.v + 0.35 * dt); p.z += s.v * dt; p.x = TURN_X + (LANE_OUT - TURN_X) * sstep(0, 5, p.z - DOCK_Z);
        if (p.z > OFF) { scene.remove(s.g); s.wake.material.dispose(); ships.splice(i, 1); continue; } }   // far down the river now
      // afloat: a gentle bob and roll (not with reduced motion), foam with speed
      if (!calm) {
        const swell = sstep(0, 3, p.z - DOCK_Z);
        s.body.position.y = Math.sin(t * 1.1 + s.ph) * 0.012 * swell; s.body.rotation.z = Math.sin(t * 0.8 + s.ph) * 0.012 * swell; s.body.rotation.x = Math.sin(t * 0.6 + s.ph) * 0.005 * swell; }
      s.wake.material.opacity = Math.min(1, s.v / CRUISE) * 0.6;
    }
  }

  // --- crane: one move at a time. Truck waiting at the stand comes first, then a ship's container to a free bay ------
  function freeBay() {
    for (let i = 0; i < APRON.length; i++) {
      let taken = false;
      for (const job of jobs) if (job.slot === i) { taken = true; break; }
      if (!taken) return i;
    }
    return -1;
  }
  function pick() {
    const head = tq[0], stand = head && head.spot === 0 && head.parked ? head : null;
    let berth = null;
    for (const s of ships) if (s.state === "docked") berth = s;
    const ship = berth && !berth.job.out && berth.job.where === "ship" ? berth : null;     // still has its import aboard
    const empty = berth && berth.job.out && berth.job.where !== "ship" ? berth : null;     // still waits for its export
    if (stand && !stand.job.out && stand.job.where === "apron") return { job: stand.job, from: "apron", to: "truck", truck: stand };
    if (stand && ship && ship.job === stand.job) return { job: ship.job, from: "ship", to: "truck", truck: stand };
    if (stand && empty && empty.job === stand.job) return { job: stand.job, from: "truck", to: "ship", truck: stand };
    if (empty && empty.job.where === "apron") return { job: empty.job, from: "apron", to: "ship", truck: null };
    const bay = ship || stand?.job.out ? freeBay() : -1;
    if (ship && bay >= 0) { ship.job.slot = bay; return { job: ship.job, from: "ship", to: "bay", truck: null }; }
    // A loaded truck waits for its own ship only while it holds up nobody.
    if (bay >= 0 && stand.job.where === "truck" && (tq.length > 1 || ships.some(s => s !== stand.job.ship && s.state !== "out"))) {
      stand.job.slot = bay; return { job: stand.job, from: "truck", to: "bay", truck: stand };
    }
    // Only a truck lost on the way can put an export behind a truck whose ship is still behind the berth. Send that one
    // home empty. Its job calls another truck, which joins at the back.
    if (stand && empty && stand.job.where === "ship" && tq.indexOf(empty.job.truck) > 0) {
      stand.job.truck = null; release(stand.job, stand);
    }
    return null;
  }
  // The truck of this move is gone. Leave a box that was not picked up yet, or set the one on the hook down in a bay.
  function rescue(k) {
    if (k.ph < 3) { k.lost = true; k.ph = 7; if (k.from === "truck" && k.to === "bay") k.job.slot = null; return true; }
    if (k.to !== "truck" || k.ph > 6) return true;
    const bay = k.job.slot ?? freeBay();
    if (bay < 0) return false;
    k.job.slot = bay; k.to = "bay"; k.truck = null; k.ph = 3; dst.set(APRON[bay], H.y, CZ);
    return true;
  }
  const src = V(0,0,0), dst = V(0,0,0);
  function hoist(dt) {
    const x = trolley.position, y = spreader.position;
    if (!task && (task = pick())) {
      task.ph = 0;
      task.job.container.getWorldPosition(src);
      if (task.job.out) lifting?.(task.job);
      if (task.to === "truck") task.truck.rig.bed.getWorldPosition(dst);
      else if (task.to === "ship") { task.job.ship.g.updateWorldMatrix(true, true); task.job.ship.body.localToWorld(dst.copy(IMG)); }
      else dst.set(APRON[task.job.slot], H.y, CZ);
    }
    if (!task) {
      x.x = toward(x.x, PARK_X, 1.2, dt);
    } else if (!task.truck || alive(task.truck) || rescue(task)) {
      const k = task, c = k.job.container;
      switch (k.ph) {
        case 0:
          x.x = toward(x.x, src.x, 1.5, dt);
          if (x.x === src.x) k.ph++;
          break;
        case 1:
          y.y = toward(y.y, src.y + CH, .85, dt);
          if (y.y === src.y + CH) { k.ph++; k.wait = .5; }
          break;
        case 2:
          if ((k.wait -= dt) <= 0) {
            spreader.add(c); c.position.set(0, -CH, 0); c.rotation.set(0, 0, 0);
            k.job.where = "crane"; k.ph++;
          }
          break;
        case 3:
          y.y = toward(y.y, TRAVEL_Y, .85, dt);
          if (y.y === TRAVEL_Y) k.ph++;
          break;
        case 4:
          x.x = toward(x.x, dst.x, 1.5, dt);
          if (x.x === dst.x) {
            if (k.from === "ship") k.job.lifted = true;
            if (k.from === "truck") { release(k.job, k.truck); k.truck = null; }
            k.ph++;
          }
          break;
        case 5:
          y.y = toward(y.y, dst.y + CH, .85, dt);
          if (y.y === dst.y + CH) { k.ph++; k.wait = .5; }
          break;
        case 6:
          if ((k.wait -= dt) <= 0) {
            if (k.to === "truck") {
              k.truck.rig.bed.add(c); c.position.set(0, 0, 0);
              k.job.where = "truck"; k.job.slot = null;
            } else if (k.to === "ship") {
              stow(c, k.job.ship.body); k.job.where = "ship"; k.job.slot = null;
            } else {
              scene.add(c); c.position.copy(dst); k.job.where = "apron";
            }
            k.ph++;
          }
          break;
        case 7:
          y.y = toward(y.y, TRAVEL_Y, .85, dt);
          if (y.y === TRAVEL_Y) {
            if (k.lost) { task = null; break; }
            if (k.to === "truck") {
              k.job.loaded = true; tq.shift();
              if (alive(k.truck)) { leaving = k.truck; loaded(k.job, k.truck); }
            } else if (k.to === "ship") k.job.lifted = true;
            task = null;
          }
      }
    }
    ropes.scale.y = ropes.position.y - y.y - .132;
  }

  const full = () => jobs.length >= MAX_JOBS || jobs.some(j => T - j.t0 > JAM_S);
  function newJob(n, p, tag) {
    const container = models.container.scene.clone(true);
    container.userData.cargo = p.name;
    container.traverse(part => {
      if (part.material?.name === "ContainerPaint") part.material = painted(part.material, team(p));
    });
    return { id: nextId++, n, p, name: p.name, tag: String(tag || "latest"), t0: T, where: "ship", slot: null, loaded: false, lifted: false,
      truck: null, ship: null, container, out: false };
  }

  return {
    center, ships, entry: ENTRY.clone(),
    exit: () => EXIT.map(([x, z]) => new THREE.Vector3(x, world.heightAt(x, z), z)),
    // a new image for project p (base node n): false when the harbour is full or jammed (the caller falls back)
    arrive(n, p, tag) {
      if (full()) return false;
      const job = newJob(n, p, tag);
      job.ship = makeShip(job); ships.push(job.ship); jobs.push(job); return true;
    },
    // project p was published: false when the harbour is full or jammed (nothing is sent)
    send(n, p, tag) {
      if (full()) return false;
      // The clock for a jam starts when the truck reaches the harbour.
      jobs.push(Object.assign(newJob(n, p, tag), { out: true, where: "base", t0: Infinity })); return true;
    },
    update(t, dt) {
      T += dt; beacon.emissiveIntensity = Math.sin(t * 3) > 0 ? 2.5 : 0.3;
      trucks(dt); sail(dt, t); hoist(dt);
      for (let i = jobs.length - 1; i >= 0; i--) { const j = jobs[i]; if ((j.out ? j.lifted : j.loaded) && j.ship.state === "out") jobs.splice(i, 1); }
    },
    status: () => ({ jobs: jobs.map((j) => ({ id: j.id, project: j.name, tag: j.tag, export: j.out, ship: j.ship ? j.ship.state : "not called", container: j.where, truck: j.truck ? (tq.includes(j.truck) ? `queue ${tq.indexOf(j.truck)}${j.truck.atSpot ? " (parked)" : ""}` : j.loaded ? "delivering" : !wantsTruck(j) ? "leaving" : "on the road") : null })),
      ships: ships.map((s) => ({ project: s.job.name, state: s.state, x: +s.g.position.x.toFixed(2), z: +s.g.position.z.toFixed(2) })), crane: task ? `move ${task.from} -> ${task.to} (step ${task.ph})` : "idle" }),
  };
}
