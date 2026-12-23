// What is left after a fight. A machine that is shot down drags itself out of
// the traffic lane and stays there as a wreck. A truck burned by a drone stays
// in its queue. When the cause is over a recovery truck comes by road with two
// people. They cut the wreck up, the crane loads it and they drive off. A new
// attack sends them away. No wreck outlasts its limit, crew or not.
import * as THREE from "/static/vendor/three.module.min.js";
import { BASE_SCALE } from "/static/js/bases.js";
import { ROAD_SCALE } from "/static/js/bays.js";
import { PAINT, truck as makeTruckRig } from "/static/js/models.js";
import { face, FLOOR, play, walk } from "/static/js/footmen.js";
import { roadMask } from "/static/js/world.js";

export const SALVAGE = { stay: 300, calm: 8, cut: 5, perZone: 3, load: 4, far: 26, queueStay: 100 };
// Beside the gate lane, in map units: which side, then [across, inwards from
// the wall] of each place a machine can fall. A gate in a near wall hides the
// ground on its left, so there the right side comes first.
const GROUND = {
  yard: [1, -1].map(side => ({ side, falls: [[4.1, 1.7], [2.6, 1.7]] })),
  lab: [{ side: -1, falls: [[2, 3.2], [2, 1.8]], narrow: true }],
};
const NEAR = [{ side: 1, falls: [[4.1, 1.9], [2.6, 1.9]] }, { side: -1, falls: [[4.1, 1.7], [2.6, 1.7]] }];
const FAR = GROUND.yard;
const PARK = [1, 2.2], TURN = 4.3, PICK = [2, 1.9];
const ROADSIDE = -.118;                             // the paving of the queue yards
const M = .3 * ROAD_SCALE;                          // one metre of carrier.py on the map
const DECK = 1.52, PIN = 1.65, TIP = 5, MAST = .45, BUNDLE = .7, TOP = .66;
const BED = [[-.62, 0], [-2.1, 0], [-.62, .6], [-2.1, .6]];
const near = (v, goal, step) => v + THREE.MathUtils.clamp(goal - v, -step, step);
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

// A flatbed with a crane. It has the size of every other truck.
export function recoveryRig(models, team = 0xd2a41c) {
  const kit = models.recovery?.scene;
  if (!kit || !models.carrier) return null;
  const rig = makeTruckRig(team, { models, cargo: "flat", color: PAINT.sandD });
  const body = rig.root.getObjectByName("Body"), group = new THREE.Group(), part = name => {
    const g = kit.getObjectByName(name).clone(true); g.position.set(0, 0, 0); return g;
  };
  rig.root.name = "Recovery truck";
  group.add(part("Rack"));
  const table = new THREE.Group(), mast = part("Mast"), arm = new THREE.Group(), boom = part("Boom"), tip = part("Tip"), hook = part("Hook");
  table.position.set(0, DECK, MAST); arm.position.y = PIN;
  arm.add(boom, tip); table.add(mast, arm); group.add(table, hook);
  const cable = new THREE.Mesh(new THREE.CylinderGeometry(.03, .03, 1, 5).translate(0, -.5, 0), new THREE.MeshStandardMaterial({ color: 0x15171a, roughness: .6 }));
  group.add(cable); body.add(group);
  const lamps = [];
  group.traverse(o => { if (o.material?.name === "Beacon") { o.material = o.material.clone(); lamps.push(o.material); } });
  let yaw = Math.PI, reach = 2.7, drop = 3.9, clock = 0, job = null;
  const load = [], point = new THREE.Vector3();
  function pose() {
    table.rotation.y = yaw;
    arm.rotation.x = -Math.atan2(TIP - DECK - PIN, reach);
    const length = Math.hypot(reach, TIP - DECK - PIN);
    boom.scale.z = length; tip.position.z = length;
    const x = Math.sin(yaw) * reach, z = MAST + Math.cos(yaw) * reach;
    hook.position.set(x, drop, z);
    cable.position.set(x, TIP - .15, z); cable.scale.y = Math.max(.05, TIP - .15 - drop);
    if (job?.held) { job.bundle.position.set(x, drop - .46 - TOP, z); job.bundle.rotation.y = near(job.bundle.rotation.y, 0, .02); }
  }
  // Move towards a point above the ground or the bed. The hook only travels high.
  function over(x, z, low, dt) {
    const a = Math.atan2(x, z - MAST), r = Math.hypot(x, z - MAST);
    const off = Math.abs(wrap(a - yaw)) > .02 || Math.abs(r - reach) > .05;
    if (off && drop < 3.85) { drop = near(drop, 3.9, dt * 2.2); return false; }
    if (off) {
      yaw += THREE.MathUtils.clamp(wrap(a - yaw), -dt, dt); reach = near(reach, r, dt * 3);
      return false;
    }
    drop = near(drop, low, dt * 2);
    return Math.abs(drop - low) < .01;
  }
  pose();
  return { ...rig, load, get idle() { return !job; }, get stowed() { return !job && Math.abs(wrap(yaw - Math.PI)) < .03 && drop > 3.8; },
    lift(bundle) { job = { bundle, held: false }; },
    // Let go where it hangs. The caller puts the bundle back on the ground.
    abandon() { const b = job?.bundle; job = null; return b; },
    crane(dt, working) {
      clock += dt;
      for (const m of lamps) m.emissiveIntensity = working && clock % .9 < .35 ? 4 : .3;
      if (job && !job.held) {
        group.worldToLocal(point.copy(job.bundle.position));
        if (over(point.x, point.z, point.y + TOP + .46, dt)) {
          job.held = true;
          job.bundle.removeFromParent(); group.add(job.bundle);
          job.bundle.rotation.y = 0; job.bundle.scale.setScalar(BUNDLE);
        }
      } else if (job) {
        const [z, y] = BED[Math.min(load.length, BED.length - 1)];
        if (over(0, z, DECK + .04 + y + TOP + .46, dt)) { load.push(job.bundle); job = null; }
      } else over(0, -2.25, 3.9, dt);
      pose();
    } };
}

export function createSalvage(scene, models, { zones, world, low, puff, raiders, mixers, crew, contact, danger, more, open, queues }) {
  const wrecks = [], ready = !!(models.recovery && models.carrier && models.worker);
  const scrap = ready && models.recovery.scene.getObjectByName("Scrap");
  const calm = {}, spot = new THREE.Vector3();
  let look = 0, unit = null, shot = 0;                         // seconds left of the one look at each crew
  const sides = new Map();
  function layout(zone) {
    const gate = world.gates[zone], q = zones[zone], out = gate.z > q.z ? 1 : -1;
    return { gate, out, at: g => ([across, inward]) => new THREE.Vector3(gate.x + g.side * across, q.top ?? q.h, q.z + out * (q.d / 2 - inward)) };
  }
  const choices = zone => GROUND[zone] || (layout(zone).out > 0 ? NEAR : FAR);
  // Neither the wrecks nor the truck may stand on a plot or where trucks park.
  function fits(zone, g) {
    const at = layout(zone).at(g);
    return g.falls.every(f => open(zone, at(f), .55, .55, true)) && open(zone, at(PARK), .3, .75, false);
  }
  // Keep to one side while something lies there. Null when there is no room.
  const ground = zone => {
    let g = sides.get(zone);
    if (!g || !lying(zone).length && unit?.zone !== zone) { g = choices(zone).find(g => fits(zone, g)) || null; sides.set(zone, g); }
    const { gate, out, at } = layout(zone);
    return g && { ...g, gate, out, at: at(g) };
  };
  const lying = zone => wrecks.filter(w => w.zone === zone);

  // --- a machine that is hit: out of the lane first, then it falls ---
  function plan(R) {
    const zone = R.n.zone, g = ground(zone), p = R.r.position;
    if (!R.arrived || unit?.zone === zone || R.why === "grid" && more(zone) || lying(zone).length >= SALVAGE.perZone) return [];
    if (!g || Math.abs(p.x - g.gate.x) > 1.7) return [];                 // it stands clear of the lane already
    for (const fall of g.falls) {
      const to = g.at(fall), edge = new THREE.Vector3(g.gate.x + g.side * .5, to.y, to.z), path = [edge, to];
      if (Math.abs(p.x - edge.x) > .6) path.unshift(new THREE.Vector3(edge.x, to.y, p.z));
      const free = q => Math.hypot(q.x - to.x, q.z - to.z) > 1.35;
      if (wrecks.some(w => !free(w.at)) || raiders.some(o => o !== R && (o.fall ? !free(o.fall) : false))) continue;
      let from = p, length = 0, open = true;
      for (const q of path) {
        length += Math.hypot(q.x - from.x, q.z - from.z);
        for (const o of raiders) if (o !== R && open) {
          const dx = q.x - from.x, dz = q.z - from.z, t = THREE.MathUtils.clamp(((o.r.position.x - from.x) * dx + (o.r.position.z - from.z) * dz) / (dx * dx + dz * dz || 1), 0, 1);
          if (Math.hypot(o.r.position.x - from.x - t * dx, o.r.position.z - from.z - t * dz) < 1.15) open = false;
        }
        from = q;
      }
      if (!open || length > SALVAGE.far) continue;

      R.fall = to;
      return path;
    }
    return [];
  }
  // Returns true while the machine still drags itself along.
  function limp(R, dt) {
    if (!ready) return false;
    if (!R.limp) { R.limp = plan(R); R.mover.v = 0; R.mover.maxSpeed = 3; }
    if (!R.limp.length) return false;
    if (R.mover.step(R.limp[0], dt)) R.limp.shift();
    R.r.position.y = world.heightAt(R.r.position.x, R.r.position.z);
    R.c?.play("Run", { speed: 1.5 });
    R.trail = (R.trail || 0) - dt;
    if (R.trail <= 0) { R.trail = .16; puff(spot.copy(R.r.position).setY(R.r.position.y + .4), 0x1d1917, .5, .8); }
    return R.limp.length > 0;
  }
  const burnt = o => o.traverse(m => {
    if (m.isMesh && m.material?.color) m.material = tinted(m.material, m.material.vertexColors ? 0x6a5a50 : 0x332c28);
  });
  const tints = new Map();
  function tinted(material, colour) {
    if (!tints.has(material)) { const c = material.clone(); c.color.setHex(colour); if (c.emissive) c.emissiveIntensity = 0; tints.set(material, c); }
    return tints.get(material);
  }
  // Keep the fallen machine. False means it stands in traffic and must go.
  function keep(R) {
    const zone = R.n.zone, p = R.r.position;
    // The next machine of a column needs the same ground.
    if (!ready || !R.arrived || R.why === "grid" && more(zone) || lying(zone).length >= SALVAGE.perZone || !R.fall && Math.abs(p.x - world.gates[zone].x) <= 1.7) return false;
    if (!ground(zone) || wrecks.some(w => Math.hypot(w.at.x - p.x, w.at.z - p.z) < 1)) return false;
    burnt(R.r);
    R.r.name = "Machine wreck";
    R.r.userData.project = null;
    mixers.delete(R.c?.mixer);
    wrecks.push({ zone, n: R.n, o: R.r, at: p.clone(), y: R.r.scale.y, lean: Math.sin(p.x * 9) > 0 ? .26 : -.26, age: 0, cut: 0, smoke: 0, bundles: null });
    return true;
  }
  function drop(w) {                                 // gone, behind smoke
    for (const o of w.bundles || [w.o]) { puff(spot.copy(o.position).setY(w.at.y + .35), 0x4a4541, 1.2, .5); o.removeFromParent(); }
    const i = wrecks.indexOf(w);
    if (i >= 0) wrecks.splice(i, 1);
  }
  function bundle(at) {
    const g = scrap.clone(true);
    g.name = "Cut wreck"; g.position.copy(at); g.scale.setScalar(M * BUNDLE); g.rotation.y = at.x * 7 % 3;
    scene.add(g);
    return g;
  }

  // --- two people and a crane. The same crew works at a base and in a queue. ---
  function createTeam(rig, y) {
    const node = { g: { position: new THREE.Vector3(0, y - FLOOR * BASE_SCALE, 0), scale: { x: BASE_SCALE }, parent: scene },
      body: { scale: { x: .0001 } }, workers: { children: [] }, p: { name: "" } };
    const men = [], line = new THREE.Mesh(new THREE.CylinderGeometry(.007, .007, 1, 4).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x15171a }));
    line.visible = false; line.name = "Winch line"; scene.add(line);
    const unitOf = ([x, z]) => [x / BASE_SCALE, z / BASE_SCALE];
    const door = () => { const p = rig.root.position, a = rig.root.rotation.y; return [p.x + Math.sin(a) * .42, p.z + Math.cos(a) * .42]; };
    let phase = "idle", item = null, t = 0;
    function out() {
      for (let i = 0; i < 2; i++) {
        const [x, z] = unitOf(door());
        men.push({ n: node, x, y: FLOOR, z, yaw: rig.root.rotation.y, t: i, clip: "idle", once: false, path: [], wait: i * .7, inside: true });
        crew().push(men[i]);
      }
    }
    function send(to, run = false) { men.forEach((f, i) => { f.path = to(i).map(unitOf); f.run = run; }); }
    function moving(dt) {
      let busy = false;
      for (const f of men) {
        if (f.run) f.t += dt;                          // damage.js keeps the time
        if (f.wait > 0) { f.wait -= dt; busy = true; continue; }
        if (!f.path.length) continue;
        play(f, "walk"); walk(f, dt * (f.run ? 1.9 : 1)); f.y = FLOOR;
        if (f.path.length) busy = true; else play(f, "idle");
      }
      return busy;
    }
    function dismiss() { for (const f of men) { const i = crew().indexOf(f); if (i >= 0) crew().splice(i, 1); } men.length = 0; }
    const team = { men, get phase() { return phase; }, get item() { return item; }, get aboard() { return !men.length; },
      begin(next) { item = next; if (!men.length) out(); send(i => next.posts[i]); phase = "walk"; },
      // Everybody back in. Whatever hangs on the hook goes back on the ground.
      recall(run) {
        if (phase === "mount" || phase === "stow" || phase === "idle") return;
        const b = rig.abandon();
        if (b) { b.removeFromParent(); scene.add(b); b.position.copy(b.userData.from); b.scale.setScalar(M * BUNDLE); }
        line.visible = false;
        send(() => [door()], run); phase = "mount"; item = null;
      },
      dispose() { dismiss(); line.removeFromParent(); line.geometry.dispose(); line.material.dispose(); },
      step(dt) {
        rig.crane(dt, phase !== "idle");
        const busy = moving(dt);
        if (phase === "walk" && !busy) { phase = "cut"; t = 0; }
        else if (phase === "cut") {
          for (const f of men) { face(f, Math.atan2(item.at.x - f.x * BASE_SCALE, item.at.z - f.z * BASE_SCALE), dt); play(f, "work"); }
          if (Math.random() < dt * 5) puff(spot.set(item.at.x + (Math.random() - .5) * .4, y + .2 + Math.random() * .2, item.at.z + (Math.random() - .5) * .4), 0xfff0a0, .13, .15);
          if (item.work(dt)) {
            item.bundles = item.split(); phase = "clear"; t = 0;
            send(i => item.clear[i]);
          }
        } else if (phase === "clear" && !busy) { phase = item.bundles.length ? "winch" : "next"; }
        else if (phase === "winch") {
          const b = item.bundles[0], to = item.pick, d = to ? Math.hypot(to.x - b.position.x, to.z - b.position.z) : 0;
          if (to && d > .04) {
            const go = Math.min(d, dt * .7);
            b.position.x += (to.x - b.position.x) / d * go; b.position.z += (to.z - b.position.z) / d * go;
            const p = rig.root.position;
            line.visible = true;
            line.position.set((p.x + b.position.x) / 2, y + .19, (p.z + b.position.z) / 2);
            line.lookAt(b.position.x, y + .1, b.position.z); line.scale.z = Math.hypot(p.x - b.position.x, p.z - b.position.z);
          } else { line.visible = false; b.userData.from = b.position.clone(); rig.lift(b); phase = "hoist"; }
        } else if (phase === "hoist" && rig.idle) { item.bundles.shift(); phase = item.bundles.length ? "winch" : "next"; if (phase === "next") item.done(); }
        else if (phase === "mount" && !busy) { dismiss(); phase = "stow"; }
        else if (phase === "stow" && rig.stowed) phase = "idle";
      } };
    return team;
  }

  // --- at a base ---
  // The zone whose fight has been over for a while and still has a wreck.
  function next() {
    if (!ready || unit) return null;
    const w = wrecks.find(w => calm[w.zone] > SALVAGE.calm && w.age < SALVAGE.stay - 60);
    return w ? { zone: w.zone, n: w.n } : null;
  }
  function hire(call, u) { unit = { zone: call.zone, u, team: null, leave: null, done: false }; }
  function route(u) {
    const g = ground(unit.zone), stop = g.at(PARK), lane = across => new THREE.Vector3(g.gate.x + g.side * across, stop.y, 0);
    const swing = lane(.8), deep = lane(PARK[0]);
    swing.z = stop.z - g.out * .9; deep.z = stop.z - g.out * (TURN - PARK[1]);
    const path = [...world.route(u.m.position, swing), deep, stop];
    return { path, backing: stop, lift: roadMask([], unit.zone) };
  }
  // On its stand. It keeps the gate for itself until it has left again.
  function arrived() {
    const { zone, u } = unit, g = ground(zone), all = world.route(new THREE.Vector3(-27, 0, 3), g.at(PARK));
    unit.team = createTeam(u.rig, g.at(PARK).y);
    const junction = all.filter(p => roadMask([p])).at(-1);
    return roadMask([junction], zone);
  }
  function items(zone) {
    const g = ground(zone), p = unit.u.m.position;
    const w = lying(zone).filter(w => w.age < SALVAGE.stay).sort((a, b) => a.at.distanceTo(p) - b.at.distanceTo(p))[0];
    if (!w) return null;
    const by = -g.side, deep = -g.out, { x, z } = w.at, rest = [g.gate.x + g.side * 1.42, p.z + deep * .62];
    // Between the wall and the truck there is only room in front and behind.
    const posts = g.narrow ? [[[rest[0], z], [x + by * .1, z + deep * .78]], [[rest[0], z], [x + by * .5, z + deep * .5]]]
      : [[[x + by * .78, z]], [[x + by * .4, z + deep * .72]]];
    w.taken = true;
    return { at: w.at, posts, clear: [[rest], [[rest[0], rest[1] + deep * .3]]], pick: g.at(PICK),
      work(dt) { w.cut += dt; return w.cut >= SALVAGE.cut || !!w.bundles; },
      split() { if (!w.bundles) { puff(spot.copy(w.at).setY(w.at.y + .3), 0x4a4541, 1.1, .5); w.o.removeFromParent(); w.o = null; w.bundles = [bundle(w.at)]; } return w.bundles; },
      done() { const i = wrecks.indexOf(w); if (i >= 0) wrecks.splice(i, 1); } };
  }
  function release() { if (unit?.team) unit.team.dispose(); unit = null; }
  // The truck was sent away or is off the map.
  function serve(dt, leave) {
    if (!unit) return;
    const { team, zone, u } = unit, alarm = !(calm[zone] > 0);
    if (!u.m.parent) { release(); return; }
    if (!team) {
      if (!alarm || unit.gone) return;
      unit.turned = true;                            // not in the compound yet: turn away on the road
      const g = world.gates[zone], p = u.m.position;
      if (u.state === "march" && Math.hypot(p.x - g.x, p.z - g.z) > 9) { unit.gone = true; leave(u); }
      return;
    }
    team.step(dt);
    if (unit.gone) return;
    if (alarm || unit.turned) { unit.turned = true; team.recall(true); }
    else if (team.phase === "idle" || team.phase === "next") {
      const item = !unit.done && u.rig.load.length < SALVAGE.load && items(zone);
      if (item) { if (!unit.shown) { unit.shown = true; shot = 14; } team.begin(item); }
      else { unit.done = true; if (team.phase === "next") team.recall(false); }
    }
    if (team.phase === "idle" && (unit.done || unit.turned)) { unit.gone = true; leave(u, new THREE.Vector3(ground(zone).gate.x, u.m.position.y, u.m.position.z - ground(zone).out * 2.5)); }
  }

  // --- in the build queues (queues.js) ---
  const tows = new Map(), heaps = new Set();         // the crew of each yard, and wrecks already cut up
  const last = v => v.lane.line.slice(v.lane.line.indexOf(v) + 1).every(o => o.hit || o.crew);
  // In a lane without a way past, a wreck with work behind it cannot wait.
  function hold(v) {
    if (v.kept === undefined) {
      // One truck takes two of them. After a mass cancellation the rest burns out.
      let kept = 0;
      for (const o of v.lane.yard.trucks) if (o.kept !== undefined) kept++;
      if (kept >= SALVAGE.load / 2) return false;
      v.kept = 0;
    }
    const crew = tows.get(v.lane.yard);
    if (crew?.team.item?.wreck === v) return true;
    // Too late for a crew that has not even set out.
    if (v.kept > SALVAGE.queueStay - 40 && crew?.v.lane !== v.lane) return false;
    return v.kept < SALVAGE.queueStay + (v.taken ? 20 : 0) && (!!v.lane.pass || v.taken || last(v));
  }
  function targetFor(yard, v) {
    let best = null;
    for (const o of yard.trucks) if (o.kept !== undefined && o.lane === v.lane && o.pose.z > v.pose.z - .4 &&
      o.kept < SALVAGE.queueStay && (!best || o.pose.z < best.pose.z)) best = o;
    return best;
  }
  function task(o, p, beside) {
    const { x, z } = o.pose;
    o.taken = true;
    return { wreck: o, at: new THREE.Vector3(x, ROADSIDE, z), pick: beside ? null : new THREE.Vector3(x, ROADSIDE, p.z + 1.02),
      posts: [-1, 1].map(s => beside ? [[x + .56, z + s * .32]] : [[p.x + s * .42, p.z + .3], [x + s * .42, z - .1]]),
      clear: [-1, 1].map(s => beside ? [[x + .56, z + (s < 0 ? -.8 : -.55)]] : [[p.x + s * .44, p.z + .2]]),
      work(dt) { o.sawn = (o.sawn || 0) + dt; return !!o.bundles || o.sawn >= SALVAGE.cut; },
      split() {
        if (o.bundles) return o.bundles;
        for (const s of [-1, 1]) puff(spot.set(x, .25, z + s * .35), 0x4a4541, 1.2, .5);
        o.bundles = [-1, 1].map(s => bundle(spot.set(x, ROADSIDE + .003, z + s * .3)));
        o.gone = true;
        heaps.add(o);
        return o.bundles;
      },
      done() { heaps.delete(o); queues.clear(o); } };
  }
  function tow(dt) {
    for (const o of heaps) if (!queues.trucks.includes(o)) {      // it had to go
      for (const b of o.bundles) if (b.parent === scene) { puff(b.position, 0x4a4541, 1, .5); b.removeFromParent(); }
      heaps.delete(o);
    }
    for (const yard of queues.yards) {
      let job = tows.get(yard), fight = false;
      for (const v of yard.trucks) {
        if (v.kept !== undefined) v.kept += dt;
        else if (v.hit && v.hit.t !== null) fight = true;
      }
      if (!job) {
        const due = fight ? [] : yard.trucks.filter(v => v.kept > 2 && v.kept < SALVAGE.queueStay - 40 && (v.lane.pass || last(v)));
        const v = due.find(v => !last(v)) || due[0];       // first where work is waiting behind it
        const place = v && queues.tow(v.lane);
        if (!place) continue;
        const rig = recoveryRig(models);
        rig.root.scale.setScalar(ROAD_SCALE);
        scene.add(rig.root);
        tows.set(yard, job = { rig, v: place, s: 0, team: createTeam(rig, ROADSIDE) });
      }
      const { rig, v, team } = job, p = v.pose, beside = !!v.lane.pass;
      rig.root.position.set(p.x, v.y, p.z); rig.root.rotation.y = p.yaw;
      rig.update(dt, dt > 0 ? (v.s - job.s) / dt : 0, null, null);
      job.s = v.s;
      team.step(dt);
      if (!yard.trucks.includes(v)) {                // through the door, or back on the road
        team.dispose(); rig.root.removeFromParent(); tows.delete(yard);
        continue;
      }
      if (v.leaving || v.back) continue;
      if (fight) { if (!team.aboard) team.recall(true); continue; }
      if (team.phase !== "idle" && team.phase !== "next") continue;
      const o = rig.load.length + 2 > SALVAGE.load ? null : targetFor(yard, v);
      if (!o) {
        if (team.phase === "next") team.recall(false);
        else if (!rig.stowed) continue;
        else if (beside) { v.stop = undefined; v.leaving = true; }
        else if (!yard.trucks.some(u => u !== v && (u.lane === v.lane ? u.s < v.s : u.s < v.lane.yard.clear))) { v.v = 0; v.back = true; }
        continue;
      }
      const goal = queues.reach(v.path, o.pose.z - (beside ? .25 : 2.1));
      if (v.s < goal - .06) {                        // aboard while it moves
        if (team.aboard) v.stop = goal; else team.recall(false);
        continue;
      }
      if (v.v > .01) continue;
      v.stop = v.s;
      team.begin(task(o, p, beside));
    }
  }

  function update(dt, leave) {
    if (!ready) return;
    shot = Math.max(0, shot - dt);
    // New plots may need the ground.
    if ((look -= dt) < 0) {
      look = 2;
      for (const w of [...wrecks]) if (unit?.zone !== w.zone && !fits(w.zone, sides.get(w.zone))) drop(w);
    }
    for (const zone in zones) calm[zone] = contact(zone) || danger(zone) ? 0 : (calm[zone] || 0) + dt;
    for (let i = wrecks.length - 1; i >= 0; i--) {
      const w = wrecks[i];
      w.age += dt;
      if ((w.smoke -= dt) <= 0 && w.age < 45 && w.o) { w.smoke = .5 + w.age * .03; puff(spot.copy(w.at).setY(w.at.y + .35), 0x26211e, .5, .8); }
      if (w.o) {                                     // the legs give way, later the crew cuts it down
        const down = Math.min(1, w.age / .5), gone = Math.min(1, w.cut / SALVAGE.cut);
        w.o.scale.y = w.y * (1 - .5 * down) * (1 - .4 * gone);
        w.o.rotation.z = w.lean * down;
      }
      const working = unit?.team?.item && w.taken && unit.zone === w.zone;
      // A new machine may need the place.
      if (w.age > SALVAGE.stay && !working || raiders.some(R => !R.rise && !R.march && !R.dying && Math.hypot(R.r.position.x - w.at.x, R.r.position.z - w.at.z) < 1.15)) drop(w);
    }
    serve(dt, leave);
    tow(dt);
  }
  if (ready) queues.hold = hold;
  // No machine comes up the ramp while the truck is still on it.
  function blocks(zone) {
    if (unit?.zone !== zone || unit.u.state === "muster") return false;
    const g = world.gates[zone], p = unit.u.m.position;
    return unit.u.state === "service" || Math.hypot(p.x - g.x, p.z - g.z) < 11;
  }
  return { blocks, wrecks, tows, calm, ground, limp, keep, next, hire, route, arrived, release, update, heaps, ready,
    get unit() { return unit; },
    get focus() { return shot > 0 && unit?.team && !unit.gone && !unit.turned ? unit.team.item?.at || null : null; } };
}
