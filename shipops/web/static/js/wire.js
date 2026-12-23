// The outer fence between the machines' ground and the bases. It follows the
// lab's own security products (tvsecurity.py): blocked traffic brings machines
// to the wire, refused logins bring one to the lock at its gate, and a serious
// alert opens the gate for one machine. No reading, no attacker, no lamp.
import * as THREE from "/static/vendor/three.module.min.js";
import { bake } from "/static/js/squads.js";
import { banner } from "/static/js/frontline.js";

export const KINDS = ["fence", "probes", "alerts"];
// The fence stands at x, from z0 to z1. Everything grows and parks around `ground`.
export const WIRE = { x: -40.4, z0: 5.6, z1: 14.6, gate: 10.1, gap: 1.5 };
export const GROUND = { x0: -43.6, x1: -36.9, z0: 4.9, z1: 15.1 };
export const wireDistance = (x, z) => Math.max(GROUND.x0 - x, x - GROUND.x1, GROUND.z0 - z, z - GROUND.z1);
export const DOOR = [[-52.9, 22.7], [-52.9, 12.6], [-46, 12.2]];      // out of the Foundry's aisle, like every machine
const POST = 1.25, HIGH = 1.15, CUE = 7, RATE = 20, SCALE = .46;
export const RIFLES = [7.1, 8.3, 11.9, 13.1], SLOTS = [6.5, 8.1, 12.1, 13.7], LOCKS = [9.75, 10.45];
const STAND = { machine: WIRE.x - 1.35, lock: WIRE.x - .5, human: WIRE.x + 2.05, inside: WIRE.x + 1.05 };
const PACE = .78, REST = 5, LAST = [14, 24], FALL = 1.1, SINK = 1.6;
export const FIGHTERS = SLOTS.length + LOCKS.length + 1;
const count = v => Number.isSafeInteger(v) && v >= 0;

// One machine for up to nine events in the window, one more for every further digit.
export const crowd = (n, most) => count(n) && n > 0 ? Math.min(most, 1 + Math.floor(Math.log10(n))) : 0;

export function readings(security, now) {
  const out = {};
  for (const kind of KINDS) {
    const r = security?.[kind];
    if (r && count(r.count) && r.valid_until > now) out[kind] = r;
  }
  return out;
}

const plural = (n, one, many) => n.toLocaleString("en") + " " + (n === 1 ? one : many);
export function wording(live) {
  const parts = [];
  if (live.alerts?.count) parts.push(plural(live.alerts.count, "serious alert", "serious alerts"));
  if (live.probes?.count) parts.push(plural(live.probes.count, "refused login", "refused logins"));
  if (live.fence?.count) parts.push(plural(live.fence.count, "block", "blocks"));
  return parts.join(" · ");
}

export function createWire(scene, models, { terrain, tracer, puff, low }) {
  const g = new THREE.Group(), figures = [];
  g.name = "Outer fence";
  const baked = models.soldier && models.robotPC && [bake(models.soldier), bake(models.robotPC)];
  const ready = !!(baked?.[0] && baked[1]);
  const center = new THREE.Vector3(WIRE.x - .6, .2, WIRE.gate);
  const site = { g, figures, ready, center, live: {}, open: 0, cue: 0, shots: 0, breaches: 0, alarm: false,
    get focus() { return ready && site.cue > 0; }, sync, update, chart };
  if (!ready) return site;

  // --- the fence --------------------------------------------------------------------------------------------------
  const pose = new THREE.Object3D(), matrix = new THREE.Matrix4();
  const steel = new THREE.MeshStandardMaterial({ color: 0x8b948c, roughness: .55, metalness: .35 });
  const lamp = new THREE.MeshStandardMaterial({ color: 0x16302c, emissive: 0x2fd0b2, emissiveIntensity: .05, roughness: .5 });
  const siren = new THREE.MeshStandardMaterial({ color: 0x3a1512, emissive: 0xff3a22, emissiveIntensity: .05, roughness: .5 });
  function fixed(geometry, material, places, shadow) {
    const m = new THREE.InstancedMesh(geometry, material, places.length);
    places.forEach(([x, y, z, turn = 0, sx = 1, sy = 1, sz = 1], i) => {
      pose.position.set(x, terrain(x, z) + y, z); pose.rotation.set(0, turn, 0); pose.scale.set(sx, sy, sz); pose.updateMatrix();
      m.setMatrixAt(i, pose.matrix);
    });
    m.castShadow = shadow && !low; m.receiveShadow = true; m.computeBoundingSphere();
    g.add(m);
    return m;
  }
  const posts = [], half = WIRE.gap / 2;
  for (const [a, b] of [[WIRE.z0, WIRE.gate - half], [WIRE.gate + half, WIRE.z1]]) {
    const n = Math.round((b - a) / POST);
    for (let i = 0; i <= n; i++) posts.push(a + (b - a) * i / n);
  }
  const bars = [];
  for (let i = 1; i < posts.length; i++) {
    const z = (posts[i] + posts[i - 1]) / 2, w = posts[i] - posts[i - 1];
    if (Math.abs(z - WIRE.gate) < .1) continue;                 // the gate
    for (const y of [.18, .42, .66, .9]) bars.push([WIRE.x, y, z, 0, 1, 1, w]);
  }
  const wire = new THREE.BoxGeometry(.035, .035, 1), post = new THREE.BoxGeometry(.08, HIGH + .3, .08).translate(0, HIGH / 2 - .15, 0);
  fixed(post, steel, posts.map(z => [WIRE.x, 0, z]), true).name = "Fence post";
  fixed(wire, steel, bars, false).name = "Fence wire";
  // One live line on top shows that the readings arrive.
  fixed(wire, lamp, bars.filter(b => b[1] === .9).map(([x, , z, t, a, b, w]) => [x, HIGH + .02, z, t, a, b, w]), false).name = "Live wire";
  fixed(new THREE.BoxGeometry(.13, .12, .13), siren, [WIRE.gate - half, WIRE.gate + half].map(z => [WIRE.x, HIGH + .21, z]), false).name = "Siren";
  fixed(new THREE.BoxGeometry(.12, .3, .2), lamp, [[WIRE.x - .1, .62, WIRE.gate - half]], false).name = "Lock";
  // The same walls and masts as on the front line.
  const kit = models.frontline?.scene;
  const prop = (name, places) => kit?.getObjectByName(name)?.traverse(o => {
    if (!o.isMesh) return;
    const lit = o.material.name.endsWith("lamp") ? lamp : o.material;
    fixed(o.geometry, lit, places, true).name = "Fence " + name;
  });
  prop("Works", [RIFLES[0] + RIFLES[1], RIFLES[2] + RIFLES[3]].map(z => [STAND.human - .62, 0, z / 2, 0, .8, .8, .8]));
  prop("Mast", [[STAND.human + .6, 0, WIRE.z0 + .5, Math.PI, .9, .9, .9], [STAND.human + .6, 0, WIRE.z1 - .5, Math.PI, .9, .9, .9]]);
  const leaf = new THREE.Group();
  for (const y of [.18, .42, .66, .9]) { const m = new THREE.Mesh(wire, steel); m.position.set(0, y, half); m.scale.z = WIRE.gap - .16; leaf.add(m); }
  for (const z of [.1, WIRE.gap - .1]) { const m = new THREE.Mesh(new THREE.BoxGeometry(.05, .85, .05), steel); m.position.set(0, .54, z); leaf.add(m); }
  leaf.name = "Fence gate";
  leaf.position.set(WIRE.x, terrain(WIRE.x, WIRE.gate - half), WIRE.gate - half);
  g.add(leaf);

  // --- the figures ------------------------------------------------------------------------------------------------
  const sphere = new THREE.Sphere(new THREE.Vector3(-46, 0, 13), 16);
  const sides = baked.map((b, k) => ({ baked: b, scale: k ? SCALE : models.soldier.scale * .52, batches: b.limbs.map(o => {
    const m = new THREE.InstancedMesh(o.geometry, o.material, k ? FIGHTERS : RIFLES.length);
    m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    m.boundingSphere = sphere; m.count = 0; m.castShadow = m.receiveShadow = !low; m.name = "Fence figure";
    g.add(m);
    return m;
  }) }));
  const stand = (f, x, z) => f.at.set(x, terrain(x, z), z);
  const guards = RIFLES.map((z, i) => {
    const f = { side: 0, state: "guard", at: new THREE.Vector3(), yaw: -Math.PI / 2, clip: "idle", t: i * .7, shotT: i * .3, tilt: 0, sunk: 0 };
    stand(f, STAND.human, z);
    return f;
  });
  const machine = (kind, x, z, i) => ({ side: 1, kind, x, z, i, state: "home", at: new THREE.Vector3(), yaw: Math.PI / 2, clip: "idle",
    t: i * .37, shotT: 1, path: [], rest: i * 2.4, left: 0, tilt: 0, sunk: 0, down: 0 });
  figures.push(...SLOTS.map((z, i) => machine("fence", STAND.machine, z, i)), ...LOCKS.map((z, i) => machine("probes", STAND.lock, z, i)),
    machine("alerts", STAND.inside, WIRE.gate, 0));
  const intruder = figures.at(-1);

  const route = f => [...DOOR, [STAND.machine - 1.2, f.z], ...(f.kind === "alerts" ? [[STAND.lock, f.z]] : []), [f.x, f.z]];
  function leave(f) {
    f.state = "walk"; f.path = route(f);
    const [x, z] = f.path.shift();
    stand(f, x, z); f.tilt = f.sunk = 0;
  }
  function arrive(f) {
    f.state = f.kind === "probes" ? "lock" : "fight";
    f.left = f.kind === "alerts" ? 6 : LAST[0] + Math.random() * (LAST[1] - LAST[0]);
    f.yaw = Math.PI / 2;
  }
  function retreat(f) { f.state = "back"; const all = route(f).slice(0, -1).reverse(); f.path = all.filter(([x]) => x <= f.at.x + .1); }
  function walk(f, dt) {
    const [x, z] = f.path[0], dx = x - f.at.x, dz = z - f.at.z, d = Math.hypot(dx, dz), step = PACE * dt;
    f.clip = "walk"; f.t += dt;
    if (d > .02) f.yaw = Math.atan2(dx, dz);
    if (d > step) stand(f, f.at.x + dx / d * step, f.at.z + dz / d * step);
    else { stand(f, x, z); f.path.shift(); }
    return !f.path.length;
  }

  // --- the readings -----------------------------------------------------------------------------------------------
  const want = { fence: 0, probes: 0, alerts: 0 };
  let sign = null, said = "", opened = false, newest = 0, clock = 0;
  function announce(text) {
    if (text === said) return;
    said = text;
    if (sign) { g.remove(sign); sign.material.map?.dispose(); sign.material.dispose(); sign = null; }
    if (!text) return;
    sign = banner(text, site.live.alerts?.count ? "#ff9b84" : "#ffd27a");
    sign.scale.multiplyScalar(.75);
    sign.position.set(WIRE.x, terrain(WIRE.x, WIRE.gate) + 3, WIRE.gate); sign.visible = false;
    g.add(sign);
  }
  function review(now) {
    site.live = readings(site.given, now);
    want.fence = crowd(site.live.fence?.count, SLOTS.length);
    want.probes = crowd(site.live.probes?.count, LOCKS.length);
    site.alarm = !!site.live.alerts?.count;
    announce(wording(site.live));
  }
  // Returns the number of serious alerts when a new window brings some.
  function sync(security, now = Date.now() / 1000) {
    const before = want.fence + want.probes;
    site.given = security;
    review(now);
    const alert = site.live.alerts;
    let fresh = 0;
    if (alert && alert.ended > newest) {
      newest = alert.ended;
      // What happened before the page opened sends nobody. A window counts once.
      if (opened && alert.count) { fresh = alert.count; want.alerts = 1; site.breaches++; site.cue = CUE; }
    }
    if (!opened) {
      // The fight is already on when the page opens during one.
      for (const f of figures) if (f.kind !== "alerts" && f.i < want[f.kind]) { stand(f, f.x, f.z); arrive(f); }
    } else if (!before && want.fence + want.probes) site.cue = CUE;
    opened = true;
    return fresh;
  }

  const from = new THREE.Vector3(), to = new THREE.Vector3();
  function fire(a, b, colour) {
    from.copy(a.at); from.y += .3; to.copy(b.at); to.y += .24 + Math.random() * .2; to.z += (Math.random() - .5) * .25;
    site.shots++;
    tracer(from, to, colour);
  }
  function spark(f) {
    from.copy(f.at); from.y += .3; to.set(WIRE.x, f.at.y + .3 + Math.random() * .6, f.at.z + (Math.random() - .5) * .8);
    site.shots++;
    tracer(from, to, 0xd08bff);
    puff(to, 0x9fd8ff, .16, .25);
  }
  function step(dt) {
    let nearest = null;
    for (const f of figures) {
      const wanted = f.kind === "alerts" ? want.alerts > 0 : f.i < want[f.kind];
      f.clip = "idle";
      if (f.state === "home") {
        f.rest = Math.max(0, f.rest - dt);
        if (wanted && !f.rest) leave(f);
      } else if (f.state === "walk") {
        // The intruder waits at the lock until the gate has swung open.
        if (f.kind === "alerts" && f.path.length === 1 && site.open < 1) f.yaw = Math.PI / 2;
        else if (!wanted && f.kind !== "alerts") retreat(f);
        else if (walk(f, dt)) { arrive(f); if (f.kind === "alerts") site.cue = Math.max(site.cue, 5); }
      } else if (f.state === "back") { if (!f.path.length || walk(f, dt)) { f.state = "home"; f.rest = REST; } }
      else if (f.state === "fall") {
        f.down += dt;
        f.tilt = Math.min(1, f.down / FALL) ** 2 * 1.45;
        f.sunk = Math.max(0, f.down - FALL - .6) / SINK;
        if (f.sunk >= 1) { f.state = "home"; f.rest = REST + 3 * Math.random(); f.tilt = f.sunk = 0; if (f.kind === "alerts") want.alerts = 0; }
      } else {
        f.t += dt; f.left -= dt; f.clip = f.state === "lock" ? "idle" : "attack";
        if ((f.shotT -= dt) <= 0) {
          f.shotT = 1 + Math.random() * 1.5;
          if (f.kind === "alerts") fire(f, guards[1 + (Math.random() < .5 ? 1 : 0)], 0xd08bff);
          else if (f.kind === "fence") spark(f);
          else { to.set(WIRE.x - .15, f.at.y + .75, WIRE.gate - half); puff(to, 0xff6a4a, .14, .3); }        // refused again
        }
        if (!wanted && f.kind !== "alerts") retreat(f);
        else if (f.left <= 0) { f.state = "fall"; f.down = 0; puff(f.at, 0x6b625a, .5, .8); }
        else if (!nearest || f.kind === "alerts") nearest = f;
      }
    }
    for (const f of guards) {
      const foe = nearest?.kind === "alerts" ? nearest
        : figures.filter(m => m.state === "fight" || m.state === "lock").sort((a, b) => Math.abs(a.at.z - f.at.z) - Math.abs(b.at.z - f.at.z))[0];
      f.clip = "idle";
      if (!foe) { f.yaw = -Math.PI / 2; continue; }
      f.t += dt; f.clip = "attack"; f.yaw = Math.atan2(foe.at.x - f.at.x, foe.at.z - f.at.z);
      if ((f.shotT -= dt) <= 0) { f.shotT = .9 + Math.random() * 1.4; fire(f, foe, 0xffe08a); }
    }
    const through = intruder.state !== "home" && intruder.state !== "fall" && intruder.path.length <= 1;
    site.open = THREE.MathUtils.clamp(site.open + (through ? 1 : -1) * dt / 1.2, 0, 1);
  }
  const base = new THREE.Matrix4(), up = new THREE.Euler(0, 0, 0, "YXZ"), turn = new THREE.Quaternion(), size = new THREE.Vector3(), spot = new THREE.Vector3();
  function draw() {
    const n = [0, 0];
    for (const list of [guards, figures]) for (const f of list) {
      if (f.state === "home") continue;
      const s = sides[f.side], frames = s.baked.clips[f.clip], frame = frames[Math.floor(f.t * RATE) % frames.length];
      spot.copy(f.at); spot.y -= .5 * f.sunk;
      base.compose(spot, turn.setFromEuler(up.set(-f.tilt, f.yaw, 0)), size.setScalar(s.scale));
      for (let j = 0; j < s.batches.length; j++) s.batches[j].setMatrixAt(n[f.side], matrix.multiplyMatrices(base, frame[j]));
      n[f.side]++;
    }
    sides.forEach((s, k) => { for (const m of s.batches) { m.count = n[k]; m.instanceMatrix.needsUpdate = true; } });
    leaf.rotation.y = site.open * 1.5;
  }
  function update(dt, night = 0, zoom = 17, now = Date.now() / 1000) {
    if (KINDS.some(k => site.live[k] && site.live[k].valid_until <= now)) review(now);
    clock += dt;
    site.cue = Math.max(0, site.cue - dt);
    for (let left = dt; left > 1e-6; left -= .05) step(Math.min(.05, left));
    const live = Object.keys(site.live).length > 0;
    lamp.emissiveIntensity = live ? 1 + 1.2 * night : .04;
    siren.emissiveIntensity = site.alarm ? 1.4 + 1.2 * Math.sin(clock * 3) : .04;       // a slow swell, never a strobe
    if (sign) sign.visible = zoom < 14;
    draw();
  }
  // On the supply map: teal while watched, red while an alert is current.
  function chart(c, east, south) {
    const x = east(WIRE.x);
    c.beginPath(); c.moveTo(x, south(WIRE.z0)); c.lineTo(x, south(WIRE.z1));
    c.strokeStyle = site.alarm ? "#ff5b45" : "#66ead1"; c.lineWidth = 5; c.globalAlpha = Object.keys(site.live).length ? 1 : .5;
    c.stroke();
    c.globalAlpha = 1;
  }
  draw();
  scene.add(g);
  return site;
}
