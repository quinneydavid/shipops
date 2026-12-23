// A quiet evening. The guards of a base whose live check passes and whose
// agent is idle come off watch when it gets late: they stand round the fire,
// play cards, clean a rifle, cook. An idle agent session puts one engineer at
// the truck. The number outside is a count of measured guard pairs, and the
// hour is the lab's own. Any contact or outage sends everybody back to the
// tower before a machine is near. A missing reading moves nobody.
import * as THREE from "/static/vendor/three.module.min.js";
import { confirmedLive } from "/static/js/fielddesk.js";
import { agentShift, baseOffline } from "/static/js/operations.js";
import { BASE_SCALE } from "/static/js/bases.js";
import { ROAD_SCALE } from "/static/js/bays.js";
import { lightsOff, PAINT, VEHICLES } from "/static/js/models.js";
import { face, FLOOR, flush, instances, play, walk } from "/static/js/footmen.js";

// Minutes of the local day. After LATE only the watch at the fire stays up.
export const HOURS = { from: 18 * 60 + 30, late: 23 * 60 + 30, until: 5 * 60 + 30 };
export const CREW = 8, NIGHT = 3, CALM = 40;      // people per camp, after LATE, quiet seconds before they return
const PACE = .62, GAP = 1.1, RUN = 2.1, RATE = 12, LIMIT = 64, SIZE = .72, DOOR = [.27, .47], DEPTH = 1.1, AISLE = 3.1;
const SIT = .42;                                   // metres back onto the seat

// Stations in metres from the centre of the camp, in the order they fill. `at`
// is where a person stands before sitting down, `via` the way in from the
// aisle. They match the seats and the fire in tools/blender/camp.py.
export const SPOTS = [
  { pose: "warm", at: [-2.78, -.5], yaw: Math.PI / 2, fire: true },
  { pose: "sit", at: [-.75, -.4], yaw: -Math.PI / 2, seat: true, fire: true },
  { pose: "rifle", at: [6.3, -.48], yaw: 0, seat: true, armed: true },
  { pose: "cook", at: [-6.3, -1.75], yaw: 0, via: [[-4.15, AISLE], [-4.15, -1.75]] },
  { pose: "cards", at: [1.75, -.3], yaw: Math.PI / 2, seat: true, pair: true },
  { pose: "cards", at: [3.45, -.3], yaw: -Math.PI / 2, seat: true, pair: true },
  { pose: "warm", at: [-1.6, .85], yaw: Math.PI, fire: true },
  { pose: "medic" },                               // walks from group to group
];
const ROUND = [-5.2, -2.2, 2.6, 6.2], BESIDE = 2.1;   // clear of the aisle
// Every camp lies along the wall at the back of the picture. `side` is the
// corner tower the people live in, `reach` the camp and `truck` from there.
const PLACES = {
  edge: { side: -1, reach: 2.95, truck: [2.5, 2.95] },
  lab: { side: 1, reach: 3.7, truck: [6.4, DEPTH] },
};
const PLACE = { side: -1, reach: 3.65, truck: [6.2, DEPTH] };

// How many people one base has off duty: one for each pair on guard, which is
// one pair for the live check and one for CI. Null without an answer.
export function offDuty(p, before = null) {
  if (baseOffline(p) || p.pipeline?.live === "failed" || p.ci === "failing") return 0;
  if (p.busyness && p.busyness !== "idle" || agentShift(p)?.working > 0) return 0;
  if (!p.busyness || !confirmedLive(p)) return null;
  return p.ci === "passing" ? 2 : before ?? 1;
}
export const evening = now => now >= HOURS.from || now < HOURS.until;
export const late = now => now >= HOURS.late || now < HOURS.until;

// Poses for the shared guard rig, sampled once. Angles in radians, all about
// the joints of tools/blender/personnel.py.
const { sin, PI } = Math;
const seated = { hips: .52, thigh: -1.42, shin: 1.36, chest: .16 };
const POSES = {
  warm: [4, t => ({ chest: .1, head: [.22, .22 * sin(PI * t / 2)], left: [-.95 + .05 * sin(PI * t * 1.5), .12], leftFore: -.42,
    right: [-.95 - .05 * sin(PI * t * 1.5), -.12], rightFore: -.42 })],
  sit: [6, t => ({ ...seated, chest: .3, head: [.05, .3 * sin(PI * t / 3)], left: [-.62, .1], leftFore: -.75,
    right: [-.62, -.1], rightFore: -.75 })],
  rifle: [2, t => ({ ...seated, chest: .3, head: [.42, -.1], left: [-.72, .42 + .22 * sin(PI * t)], leftFore: -1.02 - .12 * sin(PI * t),
    right: [-.5, .1], rightFore: -1.02, tool: [.1, -1.25, 0] })],
  cook: [3, t => ({ chest: .22, head: [.34, .1 * sin(PI * t / 1.5)], left: [-.5, .1], leftFore: -.9,
    right: [-.86 + .07 * sin(PI * t * 4 / 3), -.1 + .12 * sin(PI * t * 4 / 3 + 1.5)], rightFore: -.75 })],
  cards: [6, t => { const deal = Math.max(0, sin(PI * t / 1.5)) * (t < 1.5 ? 1 : 0);
    return { ...seated, chest: .24 + .12 * deal, head: [.3 - .3 * Math.max(0, sin(PI * (t - 3) / 1.5)) * (t > 3 && t < 4.5 ? 1 : 0), 0],
      left: [-.52, .28], leftFore: -1.3, right: [-.55 - .5 * deal, -.18], rightFore: -1.25 + .75 * deal }; }],
};
function bake(model) {
  const rig = model.scene.clone(true), mixer = new THREE.AnimationMixer(rig), limbs = [], clips = {}, enter = {};
  rig.traverse(o => { if (o.isMesh) limbs.push(o); });
  const frame = () => { rig.updateMatrixWorld(true); return limbs.map(o => o.matrixWorld.clone()); };
  for (const name of ["idle", "walk"]) {
    const clip = model.clips.find(c => c.name.split("|").pop() === name);
    if (!clip) return null;
    mixer.stopAllAction();
    mixer.clipAction(clip).reset().play();
    clips[name] = Array.from({ length: Math.round(clip.duration * 20) }, (_, i) => {
      mixer.setTime(Math.min(i / 20, clip.duration - .001));
      return frame();
    });
  }
  mixer.stopAllAction();
  mixer.clipAction(model.clips.find(c => c.name.split("|").pop() === "idle")).reset().play();
  mixer.setTime(0);
  const joints = {};
  for (const name of ["Pelvis", "Chest", "Head", "Tool", ...["Left", "Right"].flatMap(s => ["Arm", "Forearm", "Thigh", "Shin", "Boot"].map(k => s + k))]) {
    const o = rig.getObjectByName(name);
    if (!o) return null;
    joints[name] = { o, turn: o.quaternion.clone(), y: o.position.y };
  }
  mixer.stopAllAction();
  const turn = new THREE.Quaternion(), angle = new THREE.Euler();
  function set(name, x, y, z, k) {
    const { o, turn: rest } = joints[name];
    o.quaternion.copy(rest).slerp(turn.setFromEuler(angle.set(x, y, z)), k);
  }
  function pose(p, k = 1) {
    for (const j of Object.values(joints)) { j.o.quaternion.copy(j.turn); j.o.position.y = j.y; }
    if (p.hips) {
      joints.Pelvis.o.position.y = THREE.MathUtils.lerp(joints.Pelvis.y, p.hips, k);
      for (const [s, out] of [["Left", -.1], ["Right", .1]]) {
        set(s + "Thigh", p.thigh, 0, out, k); set(s + "Shin", p.shin, 0, 0, k); set(s + "Boot", -p.thigh - p.shin, 0, 0, k);
      }
    }
    set("Chest", p.chest, 0, 0, k);
    set("Head", p.head[0], p.head[1], 0, k);
    set("LeftArm", p.left[0], 0, p.left[1], k); set("LeftForearm", p.leftFore, 0, 0, k);
    set("RightArm", p.right[0], 0, p.right[1], k); set("RightForearm", p.rightFore, 0, 0, k);
    if (p.tool) set("Tool", ...p.tool, k);
    return frame();
  }
  for (const [name, [seconds, at]] of Object.entries(POSES)) {
    clips[name] = Array.from({ length: seconds * RATE }, (_, i) => pose(at(i / RATE)));
    enter[name] = Array.from({ length: 9 }, (_, i) => pose(at(0), i / 8));
  }
  return { limbs, clips, enter };
}

function glowMap() {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const x = c.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, "rgba(255,255,255,.75)"); g.addColorStop(.3, "rgba(255,255,255,.26)"); g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
}

export function createEvening(scene, models, { zones, low, puff, clock: hour, alert, engineers, officers }) {
  const kit = models.camp?.scene, baked = models.soldier && bake(models.soldier), camps = [], duty = new Map();
  const none = { camps, lamps: [], update() {}, sync() {}, focus: null };
  if (!kit || !baked) return none;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const height = models.soldier.scale * SIZE, metre = height * BASE_SCALE;   // one metre on the map
  const map = glowMap(), lamps = [];
  const glow = (colour, size) => {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map, color: colour, transparent: true, depthWrite: false, fog: false, blending: THREE.AdditiveBlending }));
    s.scale.setScalar(size); s.visible = false; scene.add(s); return s;
  };
  for (const [zone, q] of Object.entries(zones)) {
    const { side, reach, truck } = PLACES[zone] || PLACE, top = q.top ?? q.h, wall = q.z - q.d / 2;
    const home = new THREE.Vector3(q.x + side * q.w / 2, top, wall), into = -side;
    const at = new THREE.Vector3(home.x + into * reach, top, wall + DEPTH), rig = new THREE.Vector3(home.x + into * truck[0], top, wall + truck[1]);
    // Figures use the shared walkers, so each camp poses as a base without a hall.
    const n = { g: { position: new THREE.Vector3(at.x, top - FLOOR * BASE_SCALE, at.z), scale: { x: BASE_SCALE }, parent: scene },
      body: { scale: { x: .0001 } }, workers: { children: [] }, p: { name: "" } };
    const lamp = (x, y, z, color, range) => { const l = { x, y, z, color, flux: 0, range, project: null, score: Infinity, selected: false }; lamps.push(l); return l; };
    const fire = [at.x - 1.6 * metre, at.z - .4 * metre];
    const camp = { zone, n, home, into, at, truck: rig, people: [], mechanic: null, medic: null, want: 0, hands: 0, stood: false, wait: 0, door: 0,
      burn: 0, work: 0, relief: 0, fresh: 0, shot: 0, seen: false, fire, flame: glow(0xff7a26, 1.5), beam: glow(0xffd394, .8),
      fireLamp: lamp(fire[0], top + .42, fire[1] + .1, 0xff8a3c, 3.4) };
    if (models.carrier) {
      const v = VEHICLES.truck(0xb9b69a, { models, color: PAINT.oliveD });
      v.root.position.copy(rig); v.root.rotation.y = -into * Math.PI / 2; v.root.scale.setScalar(ROAD_SCALE);
      lightsOff(v.root); v.root.name = "Camp truck"; scene.add(v.root);
      camp.stand = [rig.x - into * 1.0, rig.z + .02];
      camp.tripod = [rig.x - into * .98, rig.z - .32];
      camp.workLamp = lamp(camp.tripod[0], top + .5, camp.tripod[1] + .1, 0xffd9a0, 2.6);
      camp.beam.position.set(camp.tripod[0] + into * .04, top + .34, camp.tripod[1]);
    }
    camp.flame.position.set(fire[0], top + .24, fire[1]);
    camps.push(camp);
  }

  // --- the furniture: always there, lit only while somebody uses it ---
  const part = (name, material) => {
    const o = kit.getObjectByName(name + "_body") || kit.getObjectByName(name + "_lamp");
    const mesh = instances(scene, o.geometry, material || o.material, camps.length, "Evening camp", !low && !material);
    return mesh;
  };
  const glowing = () => new THREE.MeshBasicMaterial({ toneMapped: false });
  const site = part("Camp"), ember = part("Ember", glowing()), flame = part("Flame", glowing());
  const stand = part("Worklight"), bulb = instances(scene, kit.getObjectByName("Worklight_lamp").geometry, glowing(), camps.length, "Evening camp");
  const spot = new THREE.Object3D(), tone = new THREE.Color(), COLD = new THREE.Color(0x15100d), HOT = new THREE.Color(0xff6a18), LIT = new THREE.Color(0xffe0a8), OFF = new THREE.Color(0x4a4842);
  camps.forEach((c, i) => {
    spot.position.copy(c.at); spot.rotation.set(0, 0, 0); spot.scale.setScalar(metre); spot.updateMatrix();
    site.setMatrixAt(i, spot.matrix); ember.setMatrixAt(i, spot.matrix); ember.setColorAt(i, COLD);
    if (!c.tripod) { spot.scale.setScalar(.0001); spot.updateMatrix(); }
    else { spot.position.set(c.tripod[0], c.at.y, c.tripod[1]); spot.rotation.y = c.into > 0 ? 0 : Math.PI; spot.updateMatrix(); }
    stand.setMatrixAt(i, spot.matrix); bulb.setMatrixAt(i, spot.matrix); bulb.setColorAt(i, OFF);
  });
  for (const mesh of [site, ember, stand, bulb]) flush(mesh, camps.length);
  const doors = instances(scene, new THREE.PlaneGeometry(1, 1).translate(0, .5, 0), new THREE.MeshBasicMaterial({ color: 0x07090a, side: THREE.DoubleSide }), camps.length, "Camp doors");
  const meshes = baked.limbs.map(o => instances(scene, o.geometry, o.material, LIMIT, "Off duty", !low));

  // --- the way between the tower and a station, in the units of the walkers ---
  const local = (c, x, z) => [(x - c.at.x) / BASE_SCALE, (z - c.at.z) / BASE_SCALE];
  const metres = ([x, z]) => [x * metre / BASE_SCALE, z * metre / BASE_SCALE];
  const doorstep = c => [local(c, c.home.x + c.into * .5, c.home.z + .5), local(c, c.home.x + c.into * (c.zone === "edge" ? .7 : 1.8), c.home.z + (c.zone === "edge" ? 1.69 : .62))];
  const tower = c => local(c, c.home.x, c.home.z);
  function wayTo(c, s) {
    const via = s.via || [[s.at[0], AISLE]];
    const near = metres([c.into > 0 ? -8.9 : 7.9, AISLE]);
    return [...doorstep(c), near, ...via.map(metres), metres(s.at)];
  }
  function wayToTruck(c) {
    const [x, z] = c.stand, aisle = c.at.z + AISLE * metre;
    return [...doorstep(c), metres([c.into > 0 ? -8.9 : 7.9, AISLE]), local(c, x - c.into * .1, aisle), local(c, x, z)];
  }
  const back = (c, way) => [...way.slice(0, -1).reverse(), tower(c)];
  // Turn round wherever somebody is, along the points already passed.
  function goHome(c, f, run) {
    if (f.state === "in") { f.run ||= run; return; }
    const done = f.way.length - f.path.length;
    f.path = f.state === "out" ? [...f.way.slice(0, done).reverse(), tower(c)] : back(c, f.way);
    f.state = "in"; f.run = run;
  }
  // They all share the last stretch. Whoever has the shortest way goes first,
  // and the others leave so that they arrive one behind the other.
  function homeward(c, list, run) {
    const pace = PACE * (run ? RUN : 1), gap = run ? .34 : .8;
    const due = f => {
      let [x, z] = [f.x, f.z], far = f.down / (run ? 3 : 1.6);
      for (const [px, pz] of f.path) { far += Math.hypot(px - x, pz - z) / pace; [x, z] = [px, pz]; }
      return far;
    };
    let last = -1;
    if (!run) for (const f of [...c.people, c.medic, c.mechanic]) if (f?.state === "in" && !list.includes(f)) last = Math.max(last, f.wait + due(f));
    for (const f of list) { goHome(c, f, run); f.far = due(f); }
    for (const f of list.sort((a, b) => a.far - b.far)) { last = Math.max(f.far, last + gap); f.wait = last - f.far; }
  }
  function recruit(c, way, ready, clip) {
    const [x, z] = ready ? way.at(-1) : tower(c);
    return { n: c.n, x, y: FLOOR, z, yaw: 0, t: camps.indexOf(c) * 1.3 + c.people.length * .7, clip: clip || "walk", once: false,
      path: ready ? [] : way.map(p => [...p]), way, state: ready ? "at" : "out", down: ready ? 1 : 0, wait: 0, run: false, loaded: false };
  }

  let nodes = new Map(), known = false, clock = 0, quiet = CALM, lastHour = null;
  function sync(list) {
    nodes = list;
    for (const name of duty.keys()) if (!nodes.has(name)) duty.delete(name);
    for (const c of camps) c.want = c.hands = 0;
    for (const [name, n] of nodes) {
      const was = duty.get(name), men = offDuty(n.p, was?.men ?? null);
      const now = men === null ? was || { men: 0, idle: 0 } : { men, idle: men ? agentShift(n.p)?.waiting ?? n.p.agents ?? was?.idle ?? 0 : 0 };
      duty.set(name, now);
      const c = camps.find(c => c.zone === n.zone);
      if (c) { c.want += now.men; c.hands += now.idle; }
    }
  }

  function step(c, f, dt) {
    if (f !== c.mechanic) f.t += dt;                   // damage.js keeps the time of the engineers
    // Hand on what is left of a step, so a slow frame keeps the order.
    if (f.wait > 0) { f.wait -= dt; if (f.wait > 0) return true; dt = -f.wait; f.wait = 0; }
    if (f.state === "in" && f.down > 0) {              // stand up first
      const pace = f.run ? 3 : 1.6, left = f.down - dt * pace;
      f.down = Math.max(0, left);
      if (left >= 0) return true;
      dt = -left / pace;
    }
    if (f.path.length) {
      if (f.state === "out" && Math.hypot(f.x - tower(c)[0], f.z - tower(c)[1]) < .1 && c.door < 1) return true;
      f.clip = "walk"; f.once = false;
      if (f.run) f.t += dt * (RUN - 1);
      walk(f, dt * (f.run ? RUN : 1));
      f.y = FLOOR;
      return true;
    }
    if (f.state === "in") return false;
    f.state = "at";
    return true;
  }
  const leaving = c => c.people.some(f => f.state === "in") || c.mechanic?.state === "in" || c.medic?.state === "in";
  const walking = c => c.people.some(f => f.path.length);

  function medic(c, dt) {
    const f = c.medic;
    if (f.state === "in" || f.wait > 0) { play(f, f.wait > 0 ? "idle" : "walk"); return step(c, f, dt); }
    f.t += dt;
    if (f.path.length) {
      // One lane along the camp: let the others pass first.
      const out = f.state === "out";
      if (!out && walking(c) || out && Math.hypot(f.x - tower(c)[0], f.z - tower(c)[1]) < .1 && c.door < 1) { play(f, "idle"); return true; }
      play(f, "walk"); walk(f, dt); f.y = FLOOR;
      if (!f.path.length) { f.state = "at"; f.pause = 6; }
      return true;
    }
    face(f, Math.PI, dt);
    play(f, "watch");
    if ((f.pause -= dt) > 0) return true;
    f.stop += f.turn;
    if (f.stop === 0 || f.stop === ROUND.length - 1) f.turn *= -1;
    f.path = [metres([ROUND[f.stop], BESIDE])];
    // The way home is along the same lane.
    f.way = [...doorstep(c), metres([c.into > 0 ? -8.9 : 7.9, AISLE]), metres([ROUND[f.stop], BESIDE])];
    return true;
  }
  const enlist = (list, f) => { list().push(f); return f; };
  const discharge = (list, f) => { const i = list().indexOf(f); if (i >= 0) list().splice(i, 1); };

  function run(c, dt, open, danger, instant) {
    const cap = open ? late(hour()) ? NIGHT : CREW : 0;
    const want = danger ? 0 : Math.min(cap, c.want), busy = i => c.people.some(f => f.slot === i);
    // Cards take two. An odd one out goes to the fire instead.
    const slots = [];
    for (let i = 0; i < SPOTS.length && slots.length < want; i++) {
      if (SPOTS[i].pair && !SPOTS[i - 1].pair && want - slots.length < 2) { i++; continue; }
      slots.push(i);
    }
    const mend = !danger && open && !late(hour()) && c.want > 0 && c.hands > 0 && c.stand;
    if (danger && !c.fled) {
      c.fled = true;
      homeward(c, [...c.people, c.medic, c.mechanic].filter(Boolean), true);
      if (c.burn) for (let i = 0; i < 3; i++) puff(spot.position.set(c.fire[0], c.at.y + .22 + i * .08, c.fire[1]), 0xb9b7b0, .3, .7);
    }
    if (!danger) c.fled = false;
    c.wait = Math.max(0, c.wait - dt);
    if (instant) {
      for (const i of slots) if (i < 7) c.people.push({ ...recruit(c, wayTo(c, SPOTS[i]), true, SPOTS[i].pose), slot: i, yaw: SPOTS[i].yaw });
    } else if (!danger) {
      // Whoever is still on the way out turns round first. The others wait for that.
      const off = c.people.filter(f => f.state !== "in" && !slots.includes(f.slot)), turning = off.filter(f => f.state === "out");
      if (c.medic && c.medic.state !== "in" && !slots.includes(7)) (c.medic.state === "out" ? turning : off).push(c.medic);
      if (c.mechanic && c.mechanic.state !== "in" && !mend) (c.mechanic.state === "out" ? turning : off).push(c.mechanic);
      const coming = [...c.people, c.medic, c.mechanic].some(f => f?.state === "out");
      if (turning.length) homeward(c, turning, false);
      else if (off.length && !coming) homeward(c, off, false);
      if (!c.wait && !leaving(c)) for (const i of slots) if (i < 7 && !busy(i)) {
        c.people.push({ ...recruit(c, wayTo(c, SPOTS[i])), slot: i, armed: c.fresh > 0 && i < 2 });
        if (i < 2) c.fresh--;
        c.wait = GAP;
        break;
      }
    }
    if (slots.includes(7) && !c.medic && (instant || !c.wait && !leaving(c) && !walking(c))) {
      const at = metres([ROUND[0], BESIDE]);
      c.medic = enlist(officers, { ...recruit(c, [...doorstep(c), metres([c.into > 0 ? -8.9 : 7.9, AISLE]), at], instant), clip: "idle", loaded: true, stop: 0, turn: 1, pause: 4 });
      c.wait = GAP;
    }
    if (mend && !c.mechanic && (instant || !c.wait && !leaving(c))) {
      c.mechanic = enlist(engineers, { ...recruit(c, wayToTruck(c), instant), clip: "idle" });
      if (instant) c.mechanic.yaw = c.into * Math.PI / 2;
      c.wait = GAP;
    }

    // On the hour the two at the fire are relieved: they go in with their
    // rifles and the next two come out along the wall.
    if (c.relief && !danger) {
      const pair = c.people.filter(f => f.slot < 2 && f.state === "at");
      if (!leaving(c) && !c.people.some(f => f.state === "out")) {
        for (const f of pair) f.armed = true;
        homeward(c, pair, false);
        c.relief = 0; c.fresh = 2;
      }
    }

    let near = false;
    const [tx, tz] = tower(c), close = f => Math.hypot(f.x - tx, f.z - tz) < 1.1;
    for (let i = c.people.length - 1; i >= 0; i--) {
      const f = c.people[i], s = SPOTS[f.slot];
      if (!step(c, f, dt)) { c.people.splice(i, 1); continue; }
      near ||= close(f);
      if (f.state !== "at") continue;
      face(f, s.yaw, dt);
      if (Math.cos(f.yaw - s.yaw) > .97) f.down = Math.min(1, f.down + dt * 1.6);
      if (f.down < 1) f.clip = "idle"; else if (f.clip !== s.pose) f.clip = s.pose;
    }
    if (c.medic) { if (!medic(c, dt)) { discharge(officers, c.medic); c.medic = null; } else near ||= close(c.medic); }
    if (c.mechanic) {
      const f = c.mechanic;
      play(f, f.state === "at" ? "work" : f.wait > 0 ? "idle" : "walk");
      if (!step(c, f, dt)) { discharge(engineers, f); c.mechanic = null; }
      else { near ||= close(f); if (f.state === "at") { face(f, c.into * Math.PI / 2, dt); play(f, "work"); } }
    }
    c.door = THREE.MathUtils.clamp(c.door + (near ? dt : -dt) * 2.6, 0, 1);
    const tended = c.people.some(f => SPOTS[f.slot].fire && f.state === "at");
    c.burn = THREE.MathUtils.clamp(c.burn + (tended || c.burn && !danger && c.people.length ? dt * .8 : -dt * (danger ? 4 : .8)), 0, 1);
    c.work = c.mechanic?.state === "at" ? 1 : 0;
    if (instant && c.people.length) { c.burn = 1; c.seen = true; }
    // One short look when an evening begins.
    if (!c.people.length) c.seen = false;
    else if (!c.seen && !danger && c.people.filter(f => f.state === "at").length >= Math.min(3, want)) { c.seen = true; c.shot = 10; }
    c.shot = danger ? 0 : Math.max(0, c.shot - dt);
  }

  const at = new THREE.Vector3(), turn = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), size = new THREE.Vector3(), base = new THREE.Matrix4(), pose = new THREE.Matrix4();
  const tool = baked.limbs.findIndex(o => o.name === "ToolKit");
  let shown = false;
  function draw() {
    let count = 0, armed = 0, flames = 0, open = 0;
    camps.forEach((c, i) => {
      for (const f of c.people) {
        if (count === LIMIT) break;
        const s = SPOTS[f.slot], frames = baked.clips[f.clip];
        const frame = f.down > 0 && f.down < 1 ? baked.enter[s.pose][Math.round(f.down * 8)] :
          frames[Math.floor(f.t * (f.clip === "walk" || f.clip === "idle" ? 20 : RATE)) % frames.length];
        const sit = s.seat ? SIT * metre * THREE.MathUtils.smoothstep(f.down, 0, 1) : 0;
        at.set(c.at.x + f.x * BASE_SCALE - Math.sin(f.yaw) * sit, c.n.g.position.y + f.y * BASE_SCALE, c.at.z + f.z * BASE_SCALE - Math.cos(f.yaw) * sit);
        base.compose(at, turn.setFromAxisAngle(up, f.yaw), size.setScalar(metre));
        const gun = s.armed || f.armed && f.down < .5;
        for (let j = 0; j < meshes.length; j++) if (j !== tool || gun) meshes[j].setMatrixAt(j === tool ? armed : count, pose.multiplyMatrices(base, frame[j]));
        if (gun) armed++;
        count++;
      }
      const flick = calm ? 1 : .86 + .1 * sin(clock * 11 + i * 2) + .07 * sin(clock * 17.3 + i);
      ember.setColorAt(i, tone.copy(COLD).lerp(HOT, c.burn * (.75 + .25 * flick)));
      bulb.setColorAt(i, c.work ? LIT : OFF);
      c.fireLamp.flux = c.burn * 3.4 * flick;
      if (c.workLamp) c.workLamp.flux = c.work * 2.6;
      c.flame.visible = c.burn > 0; c.flame.material.opacity = c.burn * .5 * flick;
      c.beam.visible = c.work > 0; c.beam.material.opacity = .55;
      if (c.burn > 0) {
        spot.position.set(c.fire[0], c.at.y + .84 * metre, c.fire[1]); spot.rotation.set(0, calm ? 0 : clock * 1.7 + i, 0);
        spot.scale.set(metre, metre * Math.max(.01, c.burn * (.8 + .5 * flick)), metre); spot.updateMatrix();
        flame.setMatrixAt(flames, spot.matrix); flame.setColorAt(flames++, tone.setHex(0xff8a2a));
      }
      if (c.door > 0) {
        spot.position.set(c.home.x + c.into * .305, c.at.y, c.home.z + .305); spot.rotation.set(0, c.into * Math.PI / 4, 0);
        spot.scale.set(DOOR[0], DOOR[1] * c.door, 1); spot.updateMatrix();
        doors.setMatrixAt(open++, spot.matrix);
      }
    });
    for (let j = 0; j < meshes.length; j++) flush(meshes[j], j === tool ? armed : count);
    flush(flame, flames); flush(doors, open);
    ember.instanceColor.needsUpdate = bulb.instanceColor.needsUpdate = true;
    if (flames) flame.instanceColor.needsUpdate = true;
    return count + flames + open > 0 || camps.some(c => c.mechanic || c.medic);
  }

  const focus = { at: new THREE.Vector3(), zoom: 2.5 };
  function update(dt) {
    if (!nodes.size) return;
    clock += dt;
    const now = hour(), open = evening(now), danger = alert();
    quiet = danger ? 0 : Math.min(CALM, quiet + dt);
    const hush = quiet < CALM, turnOf = Math.floor(now / 60);
    if (lastHour !== null && turnOf !== lastHour && open) for (const c of camps) if (c.people.length > 1) c.relief = 1;
    lastHour = turnOf;
    if (!open && !shown) { known = true; return; }      // a day costs nothing
    for (const c of camps) run(c, dt, open, danger || hush && !c.people.length, !known && !danger);
    known = true;
    shown = draw();
  }
  return { camps, lamps, sync, update,
    get focus() {
      for (const c of camps) if (c.shot > 0) { focus.at.set(c.at.x + .1, c.at.y + .2, c.at.z + .1); return focus; }
      return null;
    } };
}
