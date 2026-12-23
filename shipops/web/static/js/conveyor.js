// What a finished build leaves behind. Each platform has a short conveyor at
// the hall that does its work: Mac and Windows behind their workshops, Linux
// beside its barracks bay. A job that passed sends out one piece and a crane
// stacks it. A failed one sends a scorched piece to the scrap skip. Only a
// rise in the measured totals counts, so opening the page replays nothing.
import * as THREE from "/static/vendor/three.module.min.js";
import { WORKSHOP_PAD } from "/static/js/workshops.js";
import { BARRACKS, PLATFORMS } from "/static/js/barracks.js";

// Keep these in step with tools/blender/conveyor.py. Z runs out of the wall.
const BELT = .4, MOUTH = .5, PICK = 1.8, RAIL = 1.45, LIFT = 3, PLATE = .06, BIN = { x: .84, z: 1.72 };
const PIECE = .3, GAP = .42, LEAF = .045, HALF = .68;
export const SIZE = { half: 1.36, length: 3.85 };          // what one line covers on the ground
export const STACK = 12, BURST = 6;                         // pieces on the lift, results waiting their turn
const MEMORY = 45000;                                       // an older total says nothing about now
const HIGH = 1.17, REST = { x: 0, z: 1.95 };                // top of a carried piece, and where the crane waits
const SPEED = { belt: .42, hoist: .75, crane: .8, lift: .3 }, SUNK = -.8;
const SHOT = 240;                                           // seconds between two camera visits
export const SITES = [
  { key: "macos", builder: "apple", title: "Mac", x: WORKSHOP_PAD.x - 1.632, z: -2.34, yaw: Math.PI, view: 2.7 },
  { key: "windows", builder: "windows", title: "Windows", x: WORKSHOP_PAD.x + 1.632, z: -2.34, yaw: Math.PI, view: 2.7 },
  { key: "linux", builder: null, title: "Linux", x: 37.85, z: BARRACKS.z, yaw: Math.PI / 2, view: .1 },
];
// Distance from the ground the lines stand on. The world levels it and keeps plants off.
export function conveyorDistance(x, z) {
  let best = Infinity;
  for (let i = 0; i < SITES.length; i++) {
    const s = SITES[i], sin = Math.round(Math.sin(s.yaw)), cos = Math.round(Math.cos(s.yaw));
    const dx = x - s.x, dz = z - s.z, side = dx * cos - dz * sin, out = dx * sin + dz * cos;
    best = Math.min(best, Math.max(Math.abs(side) - SIZE.half, Math.abs(out - SIZE.length / 2) - SIZE.length / 2));
  }
  return best;
}

const count = v => Number.isSafeInteger(v) && v >= 0;
// All jobs of one platform that passed and failed so far. A source without
// both totals makes the sum unknown, which is different from zero.
export function resultsOf(key, builder, builders, pools) {
  const rows = [...(Array.isArray(builders) ? builders : []).filter(b => builder && b?.kind === builder),
    ...(Array.isArray(pools) ? pools : []).filter(p => p?.platform === key)];
  if (!rows.length || !rows.every(r => count(r.passed_total) && count(r.failed_total))) return null;
  return { passed: rows.reduce((n, r) => n + r.passed_total, 0), failed: rows.reduce((n, r) => n + r.failed_total, 0), sources: rows.length };
}

export function createConveyors(scene, model, bulb, label, puff = () => {}) {
  const lines = [], site = { lines, day: null, sync, update, get focus() { return shot; } };
  let shot = null, rested = SHOT;
  if (!model) return site;
  const part = name => model.scene.getObjectByName(name.replaceAll(" ", "_"));
  const pose = new THREE.Object3D();

  function build(spec) {
    const g = new THREE.Group(), colour = PLATFORMS.find(p => p[0] === spec.key)[2];
    g.name = "Conveyor " + spec.key;
    g.position.set(spec.x, -.12, spec.z);
    g.rotation.y = spec.yaw;
    const lamp = new THREE.MeshStandardMaterial({ color: 0x252828, emissive: 0xff9a29, emissiveIntensity: 0 });
    const add = (name, parent = g) => {
      const o = part(name).clone(true);
      o.position.set(0, 0, 0);
      o.traverse(m => {
        if (m.material?.name === "Conveyor lamp") m.material = lamp;
        else if (m.material?.name === "Bay lamp") { m.material = bulb; m.castShadow = false; }
        else if (m.material?.name === "Platform") { m.material = m.material.clone(); m.material.color.setHex(colour); }
      });
      parent.add(o);
      return o;
    };
    add("Line");
    const rig = { door: add("Door"), cleats: add("Cleats"), bridge: add("Bridge"), plate: add("Plate"), heap: add("Heap"),
      leaves: [add("Leaf"), add("Leaf")] };
    rig.trolley = add("Trolley", rig.bridge);
    rig.rope = add("Rope", rig.trolley);
    rig.grab = add("Grab", rig.trolley);
    rig.door.position.set(0, .86, MOUTH - .02);
    rig.leaves.forEach((leaf, i) => { leaf.position.set(i ? HALF : -HALF, LEAF, LIFT); leaf.rotation.y = i ? Math.PI : 0; leaf.scale.x = .001; leaf.visible = false; });
    // The scorched piece keeps its own shape, so a failure reads without colour.
    const batches = ["Good ", "Bad "].map((word, k) => {
      const meshes = [];
      part(word + spec.key).traverse(o => {
        if (!o.isMesh) return;
        const m = new THREE.InstancedMesh(o.geometry, o.material, k ? 2 : STACK + 1);
        m.name = word + spec.key;
        m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
        m.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, .4, 2), 2.6);
        m.castShadow = m.receiveShadow = true;
        m.count = 0;
        g.add(m);
        meshes.push(m);
      });
      return meshes;
    });
    const sign = label("Finished builds · " + spec.title, "#f4dfaa");
    sign.scale.set(2.3, .433, 1);
    sign.position.set(0, 1.95, LIFT - .4);
    sign.visible = false;
    g.add(sign);
    scene.add(g);
    g.updateMatrixWorld(true);
    const center = g.localToWorld(new THREE.Vector3(0, .55, 2.1));
    return { ...spec, g, rig, lamp, sign, batches, center, last: null, waiting: [], job: null, stack: 0, scrap: 0, heap: 0, sinking: null,
      lift: null, plate: PLATE, clear: false, belt: 0, open: 0, x: REST.x, z: REST.z, y: HIGH, out: 0, scrapped: 0, moved: true };
  }
  for (const spec of SITES) lines.push(build(spec));

  function read(line, reading, now) {
    if (!reading) return;                                    // unknown changes nothing
    const { last } = line;
    line.last = { ...reading, at: now };
    if (!last || last.sources !== reading.sources || now - last.at > MEMORY ||
      reading.passed < last.passed || reading.failed < last.failed) return;   // a new baseline
    let good = reading.passed - last.passed, bad = reading.failed - last.failed;
    // A burst takes turns. Past the limit the rest is left out, never both kinds of one.
    while (good + bad > 0 && line.waiting.length < BURST) {
      if (bad > 0) { line.waiting.push(false); bad--; }
      if (good > 0 && line.waiting.length < BURST) { line.waiting.push(true); good--; }
    }
  }
  // `day` is the first second of the lab's local day, from the league table.
  function sync(builders, pools, day, expires, now = performance.now()) {
    if (!(expires > now)) return;
    for (const line of lines) read(line, resultsOf(line.key, line.builder, builders, pools), now);
    if (!count(day)) return;
    if (site.day !== null && day > site.day) for (const line of lines) line.clear = line.stack > 0 || line.scrap > 0;
    site.day = Math.max(day, site.day ?? 0);
  }

  const toward = (from, to, step) => from + Math.max(-step, Math.min(step, to - from));
  function crane(line, x, z, y, dt) {
    // Up first, then across, then down. Nothing is dragged over the stack.
    const there = Math.abs(line.x - x) < 1e-4 && Math.abs(line.z - z) < 1e-4;
    if (!there && line.y < HIGH - 1e-4) line.y = toward(line.y, HIGH, SPEED.hoist * dt);
    else if (!there) { line.x = toward(line.x, x, SPEED.crane * dt); line.z = toward(line.z, z, SPEED.crane * dt); }
    else line.y = toward(line.y, y, SPEED.hoist * dt);
    return there && Math.abs(line.y - y) < 1e-4;
  }
  const slot = i => ({ x: (i % 3 - 1) * GAP, z: LIFT + (Math.floor(i / 3) % 2 - .5) * GAP, y: PIECE * Math.floor(i / 6) });
  function work(line, dt) {
    const { job } = line;
    if (job.leg === "belt") {
      const mouth = job.z < MOUTH + .3;
      line.open = toward(line.open, mouth ? 1 : 0, dt / .7);
      crane(line, 0, PICK, HIGH, dt);
      if (mouth && line.open < 1) return;
      const step = Math.min(SPEED.belt * dt, PICK - job.z);
      job.z += step;
      line.belt = (line.belt + step) % .16;
      if (job.z >= PICK - 1e-6) job.leg = "take";
    } else if (job.leg === "take") {
      if (crane(line, 0, PICK, BELT + PIECE, dt)) job.leg = "carry";
    } else if (job.leg === "carry") {
      const to = job.good ? slot(line.stack) : { ...BIN, y: .4 };
      const down = crane(line, to.x, to.z, (job.good ? PLATE : 0) + to.y + PIECE, dt);
      Object.assign(job, { x: line.x, y: line.y - PIECE, z: line.z });
      if (!down) return;
      if (job.good) { line.stack++; line.out++; }
      else {
        line.scrapped++;
        line.sinking = { y: job.y, v: 0 };
        puff(line.g.localToWorld(pose.position.set(BIN.x, .6, BIN.z)), 0x2b2725, .5, .5);
      }
      line.job = null;
    }
  }
  // The goods lift takes a full stack down, or whatever stands there at the
  // start of a new day. The shaft closes before the plate comes back empty.
  function lower(line, dt) {
    const { lift } = line;
    if (lift.leg === "down") {
      if ((line.plate = toward(line.plate, SUNK, SPEED.lift * dt)) === SUNK) lift.leg = "shut";
    } else if (lift.leg === "shut") {
      if ((lift.shut = toward(lift.shut, 1, dt)) === 1) { line.stack = 0; lift.leg = "open"; }
    } else if (lift.leg === "open") {
      if ((lift.shut = toward(lift.shut, 0, dt)) === 0) lift.leg = "up";
    } else if ((line.plate = toward(line.plate, PLATE, SPEED.lift * dt)) === PLATE) line.lift = null;
    line.rig.leaves.forEach(leaf => { leaf.visible = lift.shut > 0; leaf.scale.x = Math.max(.001, lift.shut); });
  }
  function draw(line) {
    const { rig, job, sinking } = line, [good, bad] = line.batches;
    let n = 0, m = 0;
    const put = (meshes, i, x, y, z) => {
      pose.position.set(x, y, z); pose.updateMatrix();
      for (let j = 0; j < meshes.length; j++) meshes[j].setMatrixAt(i, pose.matrix);
    };
    for (; n < line.stack; n++) { const s = slot(n); put(good, n, s.x, line.plate + s.y, s.z); }
    if (job) { if (job.good) put(good, n++, job.x, job.y, job.z); else put(bad, m++, job.x, job.y, job.z); }
    if (sinking) put(bad, m++, BIN.x, sinking.y, BIN.z);
    for (let j = 0; j < good.length; j++) { good[j].count = n; good[j].visible = n > 0; good[j].instanceMatrix.needsUpdate = true; }
    for (let j = 0; j < bad.length; j++) { bad[j].count = m; bad[j].visible = m > 0; bad[j].instanceMatrix.needsUpdate = true; }
    rig.door.scale.y = Math.max(.03, 1 - line.open);
    rig.cleats.position.set(0, BELT, line.belt);
    rig.plate.position.set(0, line.plate, LIFT);
    rig.heap.visible = line.heap > 0;
    rig.heap.position.set(BIN.x, .22 + .03 * line.heap, BIN.z);
    rig.bridge.position.set(0, RAIL, line.z);
    rig.trolley.position.x = line.x;
    rig.grab.position.y = line.y - RAIL;
    rig.rope.position.y = .12;
    rig.rope.scale.y = RAIL + .12 - line.y - .13;
  }
  function step(line, dt) {
    if (!line.job && !line.lift) {
      if (line.clear || (line.stack >= STACK && line.waiting[0])) {
        // Only a new day empties the skip. The scrap in it goes down slowly.
        if (line.clear) line.scrap = 0;
        line.clear = false;
        if (line.stack) line.lift = { leg: "down", shut: 0 };
      } else if (line.waiting.length) {
        const good = line.waiting.shift();
        line.job = { good, leg: "belt", x: 0, y: BELT, z: .24 };
        if (rested >= SHOT && !shot) { shot = { line, center: line.center, yaw: line.view, zoom: 3.1 }; rested = 0; }
      }
    }
    if (line.job) work(line, dt);
    else {
      line.open = toward(line.open, 0, dt / .7);
      crane(line, REST.x, REST.z, HIGH, dt);
      if (line.lift) lower(line, dt);
    }
    // A scorched piece drops onto the heap and settles into it.
    if (line.sinking) {
      const s = line.sinking, top = .16 + .03 * line.heap;
      if (s.y > top) { s.v += 4.9 * dt; s.y = Math.max(top, s.y - s.v * dt); if (s.y === top) line.scrap = Math.min(BURST, line.scrap + 1); }
      else if ((s.y -= .05 * dt) < top - PIECE) line.sinking = null;
    }
    line.heap = toward(line.heap, line.scrap, .5 * dt);
  }
  const busy = line => line.job || line.lift || line.sinking || line.waiting.length || line.clear || line.open > 0 || line.heap !== line.scrap ||
    line.x !== REST.x || line.z !== REST.z || line.y !== HIGH;
  function update(dt, zoom) {
    rested += dt;
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      line.sign.visible = zoom < 8;
      if (dt > 0 && busy(line)) {
        for (let left = dt; left > 1e-6; left -= .05) step(line, Math.min(.05, left));
        line.moved = true;
      }
      line.lamp.emissive.setHex(line.job && !line.job.good ? 0xff2a12 : 0xff9a29);
      line.lamp.emissiveIntensity = line.job || line.lift ? 2.6 : 0;
      if (line.moved) draw(line);
      line.moved = false;
    }
    if (shot && !shot.line.job && !shot.line.waiting.length) shot = null;
    else if (shot && rested > 30) shot = null;
  }
  update(0, 99);
  return site;
}
