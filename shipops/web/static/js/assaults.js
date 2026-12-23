// Four machine operations beyond the raids on a single base. Each one follows
// its own reading: a failed cluster or storage check, a secret scan that
// blocked something, a cloud quota that runs low, a login about to expire.
// Machines set out only for a new event. The reading alone sends nobody, so
// opening the page never replays one. A reading that recovers or goes missing
// sends them home.
import * as THREE from "/static/vendor/three.module.min.js";
import { baseOffline } from "/static/js/operations.js";
import { bake } from "/static/js/squads.js";
import { character, Mover } from "/static/js/models.js";
import { MARCH } from "/static/js/territory.js";

// The floodlight masts carry the human grid into every base. Cluster apps
// run at Core and Edge. The yard and the depot live off shared storage.
export const GRID = { cluster: ["core", "edge"], nas: ["yard", "lab"] };
export const WAVE = 3;             // machines per base in one assault
// West of the token exchange, clear of the Bison track, the loading bay and
// the power station. At a critical reading the machines take the front line
// the soldiers give up.
export const GATHER = [[-36.9, 18], [-36, 16.7], [-35, 15.5]];
export const ADVANCE = [[-34.3, 17], [-33.8, 15.8], [-33.2, 14.6]];
export const FORWARD = [[-32.5, 15.7], [-32, 14.8], [-31.6, 13.9]];
export const FALLBACK = [[-29.7, 15.2], [-29.3, 14.2], [-28.9, 13.2]];
// Beside the supply vault, where every login link starts.
export const LOOKOUTS = [[-16.5, 26.6], [-18.6, 28.9]];
// From cover beside the ramp, round the end of its kerb and up along one edge.
// Measured from the gate: across, then outwards. Core has a street lamp on
// the right, so there it comes from the left.
export const CRAWL = [[1.6, 1.5], [1.4, 2.85], [.42, 2.75], [.42, 1]];
export const crawlSide = zone => zone === "core" ? -1 : 1;
const VAULT = [-20, 25.5], RATE = 20, PACE = .62, LENS = .4;   // the red lens tops the mast
const cloud = p => p.provider !== "local";
const claude = p => (!p.provider || p.provider === "claude") && (!p.harness || p.harness === "claude");
// The server grades quota with the lab's own thresholds, 20% and 5% by default.
const short = p => !baseOffline(p) && cloud(p) && (p.pressure === "low" || p.pressure === "critical" || p.pressure === "empty");
const spent = p => short(p) && p.pressure !== "low";
const expiring = p => !baseOffline(p) && claude(p) && p.login === "renew_soon";

export function createAssaults(scene, { models, mixers, zones, world, fxs, puff, low, groundFor, clear, foundryClear, onSneak }) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const parties = {
    tokens: { kind: "robotPC", size: 3, on: short, watched: new Set(), sent: 0, posts: GATHER, face: [-32, 17] },
    renewal: { kind: "robot", size: 2, on: expiring, watched: new Set(), sent: 0, posts: LOOKOUTS, face: VAULT },
  };
  const left = {}, hosts = new Map(), failed = new Set(), machines = [];
  let nodes = new Map(), systems = 0, sneak = null, retreat = false, clock = 0;

  // Red lenses on the floodlight masts, dark until a check fails.
  const masts = [];
  for (const [zone, q] of Object.entries(zones)) for (const s of [-1, 1])
    masts.push({ zone, at: new THREE.Vector3(q.x + s * (q.w / 2 - 1.1), (q.top ?? q.h) + 3.72, q.z - s * (q.d / 2 - 1.1)) });
  const lens = new THREE.InstancedMesh(new THREE.SphereGeometry(.1, 8, 5), new THREE.MeshBasicMaterial({ toneMapped: false }), masts.length);
  const pose = new THREE.Matrix4(), tone = new THREE.Color(), halos = [];
  lens.name = "Mast alarm";
  const map = (() => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const x = c.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(.1, "rgba(255,255,255,.42)"); g.addColorStop(.35, "rgba(255,255,255,.22)"); g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
  })();
  masts.forEach((m, i) => {
    lens.setMatrixAt(i, pose.makeTranslation(m.at.x, m.at.y + LENS, m.at.z));
    const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map, color: 0xff2414, transparent: true, depthWrite: false,
      fog: false, blending: THREE.AdditiveBlending }));
    halo.position.copy(m.at).y += LENS; halo.scale.setScalar(3.4); halo.visible = false;
    halos.push(halo); scene.add(halo);
  });
  lens.computeBoundingSphere();
  scene.add(lens);

  const down = zone => Object.entries(GRID).some(([key, list]) => failed.has(key) && list.includes(zone));
  const emergency = () => systems > 1;
  const alarmed = zone => down(zone) || emergency();
  function lamps() {
    masts.forEach((m, i) => {
      const on = halos[i].visible = alarmed(m.zone);
      halos[i].scale.setScalar(emergency() ? 5.6 : 3.4);   // must read across the whole map
      lens.setColorAt(i, tone.setHex(on ? 0xff3a22 : 0x2a0806));
    });
    lens.instanceColor.needsUpdate = true;
  }
  lamps();

  // The floodlight nearest the gate, which is what the assault shoots at.
  const lampOf = zone => masts.filter(m => m.zone === zone).reduce((a, b) =>
    a.at.distanceToSquared(world.gates[zone]) <= b.at.distanceToSquared(world.gates[zone]) ? a : b).at;

  // One base stands for each compound. Offline and parked bases draw nobody.
  function chooseHosts() {
    for (const zone of Object.keys(zones)) {
      const now = hosts.get(zone);
      if (now && nodes.get(now.p.name) === now && now.zone === zone && !baseOffline(now.p)) continue;
      hosts.delete(zone);
      // The one nearest the floodlight under attack, so its Sentinel stands close.
      let best = Infinity;
      for (const n of nodes.values()) {
        if (n.zone !== zone || baseOffline(n.p)) continue;
        const d = n.g.position.distanceToSquared(lampOf(zone));
        if (d < best) { best = d; hosts.set(zone, n); }
      }
    }
  }

  function sync(bases, events, health = {}) {
    nodes = bases;
    failed.clear();
    for (const key in GRID) if (health[key] === false) failed.add(key);
    systems = Object.values(health).filter(ok => ok === false).length;
    lamps();
    for (const e of events) {
      if (e.type === "health-failed" && failed.has(e.system)) for (const zone of GRID[e.system]) left[zone] = WAVE;
      const p = nodes.get(e.project)?.p;
      if (!p) continue;
      if (/^tokens-(low|critical|empty)$/.test(e.type) && short(p)) parties.tokens.watched.add(p.name);
      if (e.type === "login-expiring" && expiring(p)) parties.renewal.watched.add(p.name);
    }
  }
  // Runs on polls and whenever a displayed reading expires.
  function review(bases) {
    nodes = bases;
    chooseHosts();
    for (const zone in left) if (!down(zone)) left[zone] = 0;
    for (const party of Object.values(parties)) {
      for (const name of party.watched) if (!nodes.has(name) || !party.on(nodes.get(name).p)) party.watched.delete(name);
      if (party.watched.size) continue;
      party.sent = 0;
      for (const m of machines) if (m.party === party) leave(m);
    }
    retreat = [...nodes.values()].some(n => spent(n.p));
    for (const m of machines) if (m.party === parties.tokens && m.state === "post") m.state = "walk";
    order();
    if (sneak && !sneak.caught && (nodes.get(sneak.n.p.name) !== sneak.n || baseOffline(sneak.n.p))) dropSneak();
  }

  // --- parties that gather and watch. They never fire and never speak. ---
  const spot = m => m.party === parties.tokens && retreat && m.state !== "march" ? ADVANCE[m.i] : m.party.posts[m.i];
  const goal = new THREE.Vector3();
  function rig(kind) {
    const c = character(models, !low && models[kind + "Mid"] ? kind + "Mid" : kind, 0x9c60ed);
    if (c) { scene.add(c.root); mixers.add(c.mixer); }
    return c;
  }
  function discard(c) { scene.remove(c.root); mixers.delete(c.mixer); }
  function send(party) {
    const c = rig(models[party.kind] ? party.kind : party.kind === "robot" ? "robotPC" : "robot");
    const i = party.sent++;
    if (!c) return;
    const r = c.root, path = MARCH.map(([x, z]) => new THREE.Vector3(x, 0, z));
    r.position.copy(path.shift());
    r.rotation.y = Math.PI;
    r.position.y = groundFor(true, r.position) - 1.6;
    machines.push({ party, i, c, r, path, state: "march", depth: 1, mover: new Mover(r, { maxSpeed: 2.6, accel: 4, turn: 5, brake: .5 }) });
  }
  function leave(m) {
    if (m.state === "leave" || m.state === "sink") return;
    // Anything still on its way goes under where it stands.
    m.state = m.state === "walk" || m.state === "post" ? "leave" : "sink";
    m.mover.v = 0;
  }
  const bury = m => { m.r.position.y = groundFor(m.state === "march" || m.state === "dig" || !!m.path.length, m.r.position) - 1.6 * THREE.MathUtils.smoothstep(m.depth, 0, 1); };
  function step(m, dt) {
    const { r, c, party } = m;
    if (m.state === "sink" || m.state === "dig") {
      m.depth = Math.min(1, m.depth + dt * 1.6);
      bury(m);
      if (m.depth < 1) return true;
      if (m.state === "sink") { discard(c); return false; }
      // Under at the breach and up again beside the target, like every raid.
      const [x, z] = party.posts[m.i];
      r.position.set(x, 0, z);
      r.rotation.y = Math.atan2(party.face[0] - x, party.face[1] - z);
      m.state = "walk";
      bury(m);
      return true;
    }
    if (m.depth > 0) { m.depth = Math.max(0, m.depth - dt * 1.6); bury(m); return true; }
    if (m.state === "march") {
      if (m.mover.step(m.path[0], dt)) m.path.shift();
      c.play("Run", { speed: 2.1 });
      if (!m.path.length) m.state = "dig";
      r.position.y = groundFor(true, r.position);
      return true;
    }
    if (m.state === "leave") {
      const [x, z] = party.posts[m.i];
      if (m.mover.step(goal.set(x, 0, z), dt)) m.state = "sink";
      c.play("Run", { speed: 2.1 });
      r.position.y = world.heightAt(r.position.x, r.position.z);
      return true;
    }
    const [x, z] = spot(m);
    if (m.mover.step(goal.set(x, 0, z), dt)) {
      m.state = "post";
      r.rotation.y = Math.atan2(party.face[0] - x, party.face[1] - z);
      c.play("Idle");
    } else c.play("Run", { speed: 1.5 });
    r.position.y = world.heightAt(r.position.x, r.position.z);
    return true;
  }

  // --- the soldiers at the exchange: still, until the quota reading moves them ---
  const baked = models.soldier && bake(models.soldier), guards = [], limbs = [];
  if (baked) {
    for (const o of baked.limbs) {
      const mesh = new THREE.InstancedMesh(o.geometry, o.material, FORWARD.length);
      mesh.name = "Exchange guard";
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(-31.4, .4, 15), 5);
      mesh.castShadow = mesh.receiveShadow = !low;
      scene.add(mesh); limbs.push(mesh);
    }
    FORWARD.forEach(([x, z], i) => guards.push({ i, at: new THREE.Vector3(x, 0, z), yaw: 0, moving: false }));
  }
  let placed = false;
  function order() {
    for (const g of guards) {
      const [x, z] = (retreat ? FALLBACK : FORWARD)[g.i];
      // The first reading sets the scene. Later ones are walked.
      if (!placed) g.at.set(x, 0, z);
      g.moving = Math.hypot(g.at.x - x, g.at.z - z) > .02;
      if (!g.moving) face(g);
    }
    placed = true;
    drawGuards(0);
  }
  function face(g) {
    const [x, z] = (retreat ? ADVANCE : GATHER)[g.i];
    g.yaw = Math.atan2(x - g.at.x, z - g.at.z);
  }
  const turn = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), size = new THREE.Vector3(), base = new THREE.Matrix4();
  function drawGuards(dt) {
    if (!guards.length) return;
    for (const g of guards) {
      if (g.moving) {
        const [x, z] = (retreat ? FALLBACK : FORWARD)[g.i], dx = x - g.at.x, dz = z - g.at.z, d = Math.hypot(dx, dz), go = PACE * dt;
        g.yaw = Math.atan2(dx, dz);
        if (d <= go) { g.at.x = x; g.at.z = z; g.moving = false; face(g); }
        else { g.at.x += dx / d * go; g.at.z += dz / d * go; }
      }
      g.at.y = world.heightAt(g.at.x, g.at.z);
      const frames = baked.clips[g.moving ? "walk" : "idle"];
      const frame = frames[g.moving ? Math.floor((clock + g.i * .3) * RATE) % frames.length : 0];
      base.compose(g.at, turn.setFromAxisAngle(up, g.yaw), size.setScalar(models.soldier.scale * .52));
      limbs.forEach((mesh, j) => mesh.setMatrixAt(g.i, pose.multiplyMatrices(base, frame[j])));
    }
    for (const mesh of limbs) mesh.instanceMatrix.needsUpdate = true;
  }

  // --- the infiltrator: one low machine that never gets past the gate ---
  // The block is already confirmed when it appears, so it is always caught.
  function infiltrate(n) {
    if (sneak || baseOffline(n.p) || !models.robotPC || !world.defences[n.zone]) return false;
    sneak = { n, zone: n.zone, wait: 12, t: 0 };
    return true;
  }
  function dropSneak() { if (sneak?.c) discard(sneak.c); sneak = null; }
  function prowl(dt) {
    const s = sneak, gate = world.defences[s.zone], q = zones[s.zone];
    if (!s.c) {
      // Nobody crawls under a truck or past a machine in the gateway.
      if (!clear(s.zone)) { if ((s.wait -= dt) <= 0) sneak = null; return; }
      const c = s.c = rig("robotPC");
      if (!c) { sneak = null; return; }
      const out = q.z > 0 ? -1 : 1, line = q.z + out * q.d / 2, x = world.gates[s.zone].x;
      s.path = CRAWL.map(([a, b]) => new THREE.Vector3(x + a * crawlSide(s.zone), 0, line + out * b));
      c.root.position.copy(s.path.shift());
      c.root.rotation.y = Math.atan2(s.path[0].x - c.root.position.x, s.path[0].z - c.root.position.z);
      c.root.scale.y = .6;          // flat on its belly
      s.mover = new Mover(c.root, { maxSpeed: .8, accel: 3, turn: 5, brake: .2 });
      s.rise = 1;
      s.hide = .7;
    }
    const { c } = s, r = c.root;
    const y = world.heightAt(r.position.x, r.position.z);
    if (s.caught) {
      s.t += dt;
      while (s.shots < 4 && s.t > s.shots * .16) {
        const from = gate.roof.clone(), to = r.position.clone();
        from.x += (s.shots % 2 ? .3 : -.3); to.y += .2;
        fxs.tracer(from, to, 0xffc65a);
        s.shots++;
      }
      if (s.t > .6 && !s.fell) { s.fell = true; c.play("Death", { once: true, fade: .1 }); fxs.explode(r.position.clone(), .6); }
      if (s.t > 3.4) { puff(r.position.clone().setY(y + .3), 0x6a6a6a, 1, .5); dropSneak(); }
      return;
    }
    if (s.rise > 0) { s.rise = Math.max(0, s.rise - dt * 1.6); r.position.y = y - 1.1 * THREE.MathUtils.smoothstep(s.rise, 0, 1); return; }
    r.position.y = y;
    if (s.hide > 0) { s.hide -= dt; c.play("Idle"); return; }
    c.play("Run", { speed: 1.1 });
    if (s.path.length === 1 && !s.seen) { s.seen = true; onSneak(gate.roof); }
    if (!s.mover.step(s.path[0], dt)) return;
    s.path.shift();
    if (s.path.length === 1) s.hide = .5;   // one last look before the gate
    if (s.path.length) return;
    s.caught = true;
    s.shots = 0;
    c.play("Idle");
    gate.block("scan-blocked");
    fxs.flash(r.position.clone().setY(y + 1), 8, 0xfff0c8);
  }

  function update(dt) {
    clock += dt;
    for (const party of Object.values(parties)) {
      const want = party === parties.tokens ? party.size : Math.min(party.size, party.watched.size);
      if (party.watched.size && party.sent < want && foundryClear() &&
          !machines.some(m => m.party === party && m.i === party.sent)) send(party);
    }
    for (let i = machines.length - 1; i >= 0; i--) if (!step(machines[i], dt)) machines.splice(i, 1);
    if (guards.some(g => g.moving)) drawGuards(dt);
    if (sneak) prowl(dt);
    if (systems) {
      const glow = calm ? .8 : .55 + .4 * Math.sin(clock * 3.2);
      for (const halo of halos) if (halo.visible) halo.material.opacity = glow;
    }
  }
  // A stalled feed calls off everything that has not happened yet.
  function hold() {
    for (const zone in left) left[zone] = 0;
    dropSneak();
  }
  return {
    parties, machines, guards, masts, halos, hosts, left, sync, review, update, hold, infiltrate, down,
    get emergency() { return emergency(); }, get sneak() { return sneak; }, get retreat() { return retreat; },
    get count() { return machines.length; },
    besieged: n => left[n.zone] > 0 && hosts.get(n.zone) === n && down(n.zone),
    sent: n => { left[n.zone]--; },
    alert: n => emergency() && hosts.get(n.zone) === n,
    blocks: zone => !!sneak?.c && sneak.zone === zone,
    leaving: () => machines.some(m => m.state === "march" && Math.hypot(m.r.position.x - MARCH[0][0], m.r.position.z - MARCH[0][1]) < 5),
    lamp: lampOf,
  };
}
