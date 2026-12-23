// The coalition's scout drones. They fly while the measured local graphics
// card has room, and more of them the more of it is free. They patrol above
// the front line and come home when the card gets busy or the reading ends.
// In an attack they switch on their lamps and watch. They never change it.
import * as THREE from "/static/vendor/three.module.min.js";

export const SCOUTS = 6, PAIR = 2, BUSY = 10;               // under ten percent free there is no room
// The share is one sample every half minute and jumps about. The number of drones
// moves only when this many readings in a row ask for more, or for fewer. A
// drone that took off stays up for a while, unless the reading itself ends.
export const AGREE = 3, STAY = 120;
export const PAD = { x: -23.7, z: -1.35 };
export const pads = Array.from({ length: SCOUTS }, (_, i) => ({ x: PAD.x + (i % 2 ? .64 : -.64), z: PAD.z + 1.28 * (Math.floor(i / 2) - 1) }));
export const FLOOR = 4.6, LAYER = .5;                       // each one keeps its own height, so no two can meet
export const LOOP = { x: -50, z: -12.5, near: -5, rx: 6.5, rz: 9.5 };
const JOIN = [-39, 0], HOLD = [-28.6, .2], CLEAR = -26.6;   // over the road side of the workshops, clear of the strikes on the queue
export const SPAN = 1.25, SKID = .147 * SPAN;                // large enough to know from the overview
const TOP = .06, GROUND = -.1;
const FAST = 3.3, CLIMB = 1.2, PULL = 2.6, SPIN = 1.4, WATCH = 13;
export const skywatchDistance = (x, z) => Math.max(Math.abs(x - PAD.x - .35) - 1.8, Math.abs(z - PAD.z) - 2.1);

const percent = v => Number.isSafeInteger(v) && v >= 0 && v <= 100;
export const airborne = free => free < BUSY ? 0 : Math.ceil(SCOUTS * free / 100);

// How many may fly, and until when that is known. The newest check of the
// card decides whether it is there at all. Without a share a pair flies.
export function roomOn(projects, environment, at) {
  let newest = null;
  for (const p of projects) {
    const until = p.local_valid_until;
    if (typeof p.local_available !== "boolean" || !(until > at)) continue;
    if (!newest || until > newest.until) newest = { until, up: p.local_available };
    else if (until === newest.until && p.local_available !== newest.up) newest.up = null;   // two answers for one moment
  }
  const free = percent(environment?.gpu_free) && environment.gpu_valid_until > at ? environment.gpu_free : null;
  if (newest && !newest.up) return { want: 0, until: newest.until };
  if (free !== null) return { want: airborne(free), until: environment.gpu_valid_until, share: true };
  return newest ? { want: PAIR, until: newest.until } : { want: 0, until: Infinity };
}

// The new number of drones: as far as every recent reading agrees, no further.
export function steady(now, recent) {
  if (recent.length < AGREE) return now;
  return Math.min(Math.max(now, Math.min(...recent)), Math.max(...recent));
}

export function createSkywatch(scene, model, terrain) {
  const g = new THREE.Group(), drones = [];
  g.name = "Scout drones";
  const site = { g, drones, want: 0, recall: true, gate: null, alert: false, sync, update };
  if (!model) return site;
  const pad = model.scene.getObjectByName("Pad").clone(true);
  let edge = null;
  pad.position.set(PAD.x, GROUND, PAD.z);
  pad.traverse(o => { if (o.material?.name === "PadLight") edge = o.material = o.material.clone(); });
  g.add(pad);
  const pose = new THREE.Object3D(), local = new THREE.Matrix4(), matrix = new THREE.Matrix4(), none = new THREE.Matrix4().makeScale(0, 0, 0);
  pose.rotation.order = "YXZ";
  const sphere = new THREE.Sphere(new THREE.Vector3(-41, 3, -7), 30);
  function instanced(geometry, material, n) {
    const m = new THREE.InstancedMesh(geometry, material, n);
    m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    m.boundingSphere = sphere;
    m.castShadow = m.receiveShadow = false;
    g.add(m);
    return m;
  }
  const frame = [], lamps = [], blades = [], lit = {};
  model.scene.getObjectByName("Airframe").traverse(o => {
    if (!o.isMesh) return;
    const lamp = /lamp$/.test(o.material.name), material = lamp ? lit[o.material.name] = o.material.clone() : o.material;
    const m = instanced(o.geometry, material, SCOUTS);
    m.name = "Scout drone";
    (lamp ? lamps : frame).push(m);
  });
  model.scene.getObjectByName("Rotor").traverse(o => { if (o.isMesh) { const m = instanced(o.geometry, o.material, SCOUTS * 4); m.name = "Scout rotor"; blades.push(m); } });
  const hubs = [[-.27, .05, -.235], [.27, .05, -.235], [.27, .05, .235], [-.27, .05, .235]];
  // The lamp's beam thins out along its length. It only shows while they watch an attack.
  const cone = new THREE.ConeGeometry(.17, 1, 12, 3, true).translate(0, -.5, 0), at = cone.attributes.position, shade = new Float32Array(at.count * 3);
  for (let i = 0; i < at.count; i++) shade.fill(Math.max(0, 1 + at.getY(i)) ** 1.4 + .08, 3 * i, 3 * i + 3);
  cone.setAttribute("color", new THREE.BufferAttribute(shade, 3));
  const beams = instanced(cone, new THREE.MeshBasicMaterial({ color: 0xcfe9ff, transparent: true, opacity: 0, blending: THREE.AdditiveBlending,
    depthWrite: false, side: THREE.DoubleSide, fog: false, vertexColors: true }), SCOUTS);
  beams.name = "Scout beam";
  const all = [...frame, ...lamps, ...blades, beams];

  for (let i = 0; i < SCOUTS; i++) {
    const p = pads[i], home = GROUND + TOP + SKID;
    drones.push({ i, pad: p, home, state: "idle", at: new THREE.Vector3(p.x, home, p.z), v: new THREE.Vector3(), height: FLOOR + LAYER * i,
      yaw: -Math.PI / 2, pitch: 0, roll: 0, spin: 0, turn: i, flown: 0, aim: new THREE.Vector3() });
  }
  const recent = [];
  let measured = 0;
  let clock = 0, opened = false, until = Infinity, middle = LOOP.z, drawn = false;
  const goal = new THREE.Vector3(), pull = new THREE.Vector3(), down = new THREE.Vector3(0, -1, 0), beam = new THREE.Vector3(), turnTo = new THREE.Quaternion();
  function place(d, out) {
    const a = d.i * 2 * Math.PI / SCOUTS + clock * .16;
    return out.set(LOOP.x + LOOP.rx * Math.cos(a), d.height + .05 * Math.sin(clock * .8), middle + LOOP.rz * Math.sin(a));
  }
  function sync(projects, environment, now = Date.now() / 1000) {
    const room = roomOn(projects, environment, now);
    site.recall = !room.share;
    if (!room.share) { recent.length = 0; site.want = room.want; }
    else {
      // The feed repeats a reading until the next one. It counts once.
      if (room.until > measured) { measured = room.until; recent.push(room.want); if (recent.length > AGREE) recent.shift(); }
      site.want = opened ? steady(site.want, recent) : room.want;
    }
    until = room.until;
    // The page opens on the patrol as it is. Nobody takes off for old news.
    if (!opened) for (const d of drones) if (d.i < site.want) { d.state = "patrol"; d.spin = 1; d.flown = STAY; place(d, d.at); }
    opened = true;
  }
  const near = (d, x, z, r) => Math.hypot(d.at.x - x, d.at.z - z) < r;
  // One at a time over the pad. The others wait on the far side of it, each at its own height.
  function decide(d) {
    const up = d.i < site.want || (!site.recall && d.state !== "idle" && d.flown < STAY);
    if (d.state === "idle") { if (up && !site.gate) { site.gate = d; d.state = "climb"; d.flown = 0; } }
    else if (d.state === "climb") {
      if (!up && d.at.y < d.home + .02) { d.state = "land"; return; }
      if (d.at.y > d.height - .12) d.state = "out";
    } else if (d.state === "out") {
      if (site.gate === d && d.at.x < CLEAR) site.gate = null;
      if (site.gate === d) return;
      if (!up) d.state = "back"; else if (near(d, ...JOIN, 1.2)) d.state = "patrol";
    } else if (d.state === "patrol") { if (!up) d.state = "back"; }
    else if (d.state === "back") {
      if (d.at.x > JOIN[0] - .6) d.joined = true;
      if (up) { d.state = "out"; d.joined = false; }
      else if (d.joined && near(d, ...HOLD, .8) && !site.gate) { site.gate = d; d.state = "approach"; d.joined = false; }
    } else if (d.state === "approach") { if (near(d, d.pad.x, d.pad.z, .03) && Math.hypot(d.v.x, d.v.z) < .15) d.state = "land"; }
    else if (d.state === "land" && d.at.y <= d.home + 1e-4) {
      d.at.set(d.pad.x, d.home, d.pad.z); d.v.set(0, 0, 0);
      d.state = "idle"; site.gate = null;
    }
  }
  function aimFor(d) {
    if (d.state === "climb") goal.set(d.pad.x, d.height, d.pad.z);
    else if (d.state === "out") goal.set(JOIN[0], d.height, JOIN[1]);
    else if (d.state === "patrol") place(d, goal);
    else if (d.state === "back") { const [x, z] = d.joined ? HOLD : JOIN; goal.set(x, d.height, z); }
    else if (d.state === "approach") goal.set(d.pad.x, d.height, d.pad.z);
    else goal.set(d.pad.x, d.home, d.pad.z);
  }
  function fly(d, dt) {
    d.spin = THREE.MathUtils.clamp(d.spin + (d.state === "idle" ? -.5 : 1) * dt / SPIN, 0, 1);
    d.turn += dt * d.spin * 26;
    if (d.state === "idle" || (d.state === "climb" && d.spin < 1)) { d.pitch *= Math.max(0, 1 - 4 * dt); d.roll *= Math.max(0, 1 - 4 * dt); return; }
    aimFor(d);
    pull.subVectors(goal, d.at);
    const flat = Math.hypot(pull.x, pull.z), rise = pull.y;
    const pace = Math.min(FAST, flat * .9), lift = Math.min(CLIMB, Math.max(.12, Math.abs(rise) * 1.1));
    pull.set(flat ? pull.x / flat * pace : 0, 0, flat ? pull.z / flat * pace : 0).sub(d.v);
    pull.y = 0;
    if (pull.length() > PULL * dt) pull.setLength(PULL * dt);
    d.v.x += pull.x; d.v.z += pull.z;
    d.at.x += d.v.x * dt; d.at.z += d.v.z * dt;
    d.at.y += Math.sign(rise) * Math.min(Math.abs(rise), lift * dt);
    const speed = Math.hypot(d.v.x, d.v.z);
    let bank = 0;
    if (speed > .3 && d.state !== "land") {
      const delta = Math.atan2(d.v.x, d.v.z) - d.yaw, turn = Math.atan2(Math.sin(delta), Math.cos(delta));
      d.yaw += turn * Math.min(1, dt * 2.2);
      bank = -turn * .5;
    }
    const ease = Math.min(1, dt * 3);
    d.pitch += (Math.min(.24, speed * .07) - d.pitch) * ease;
    d.roll += (THREE.MathUtils.clamp(bank, -.3, .3) - d.roll) * ease;
  }
  function watch(d, foes) {
    let best = WATCH, foe = null;
    for (let i = 0; i < foes.length; i++) {
      const p = foes[i].r.position, far = Math.hypot(p.x - d.at.x, p.z - d.at.z);
      if (far < best) { best = far; foe = p; }
    }
    if (foe) goal.set(foe.x, foe.y + .4, foe.z);
    else { goal.set(d.at.x + 2.2 * Math.sin(d.yaw), 0, d.at.z + 2.2 * Math.cos(d.yaw)); goal.y = terrain(goal.x, goal.z); }
    return goal;
  }
  function draw(night, foes) {
    for (let i = 0; i < SCOUTS; i++) {
      const d = drones[i], flying = d.state !== "idle";
      pose.position.copy(d.at); pose.rotation.set(d.pitch, d.yaw, d.roll); pose.scale.setScalar(SPAN); pose.updateMatrix();
      for (let j = 0; j < frame.length; j++) frame[j].setMatrixAt(i, pose.matrix);
      for (let j = 0; j < lamps.length; j++) lamps[j].setMatrixAt(i, flying ? pose.matrix : none);
      for (let k = 0; k < 4; k++) {
        const [x, y, z] = hubs[k];
        local.makeRotationY((k % 2 ? 1 : -1) * d.turn + k).setPosition(x, y, z);
        matrix.multiplyMatrices(pose.matrix, local);
        for (let j = 0; j < blades.length; j++) blades[j].setMatrixAt(i * 4 + k, matrix);
      }
      if (site.alert && d.state === "patrol") {
        beam.set(0, -.09, .25).applyMatrix4(pose.matrix);
        pull.subVectors(watch(d, foes), beam);
        const length = pull.length();
        turnTo.setFromUnitVectors(down, d.aim.lerp(pull.divideScalar(length), .12).normalize());
        beams.setMatrixAt(i, matrix.compose(beam, turnTo, pose.scale.set(length, length, length)));
      } else { beams.setMatrixAt(i, none); d.aim.set(0, -1, 0); }
    }
    for (let j = 0; j < all.length; j++) all[j].instanceMatrix.needsUpdate = true;
    beams.visible = site.alert;
    beams.material.opacity = .05 + .1 * night;
  }
  function update(dt, night = 0, threat = false, foes = [], now = Date.now() / 1000) {
    if (now >= until) { site.want = 0; site.recall = true; recent.length = 0; until = Infinity; }
    let flying = false;
    for (let i = 0; i < SCOUTS; i++) if (drones[i].state !== "idle" || drones[i].spin > 0) flying = true;
    const active = flying || site.want > 0;
    if (edge) edge.emissiveIntensity = active ? 2.2 : .05;
    if (!active && drawn) return;
    site.alert = threat && flying;
    for (let left = dt; left > 1e-6; left -= .05) {
      const step = Math.min(.05, left);
      clock += step;
      // The patrol drifts south to the machines' road while an attack lasts.
      const to = site.alert ? LOOP.near : LOOP.z;
      middle += Math.max(-.6 * step, Math.min(.6 * step, to - middle));
      for (let i = 0; i < SCOUTS; i++) { drones[i].flown += step; decide(drones[i]); fly(drones[i], step); }
    }
    lit["Port lamp"].emissiveIntensity = lit["Starboard lamp"].emissiveIntensity = 2.6;
    lit["Tail lamp"].emissiveIntensity = Math.sin(clock * 4.2) > .75 ? 3 : .15;
    lit["Recon lamp"].emissiveIntensity = site.alert ? 3.2 : .2;
    draw(night, foes);
    drawn = true;
  }
  update(0);
  scene.add(g);
  return site;
}
