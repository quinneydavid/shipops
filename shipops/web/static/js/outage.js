// What a cluster or storage outage does to a compound. The machines go for the
// floodlight mast that feeds it: the lights fail, the lamps burst under fire
// and the whole perimeter goes dark, under a sign that names the system.
// The state follows the health reading. Only a new event plays the attack, so
// a page opened later shows the dark compound at once. A missing reading
// changes no lamp. A good one sends an engineer, who lights it again.
import * as THREE from "/static/vendor/three.module.min.js";
import { GRID, WAVE } from "/static/js/assaults.js";
import { systems } from "/static/js/fielddesk.js";
import { face, FLOOR, play, walk } from "/static/js/footmen.js";

// Where the machines stand, in the order they arrive so nobody has to pass, and the turn
// between the gate and that row. They keep to the strip in front of the lots.
export const POSTS = {
  core: { turn: [-15.5, -7.1], at: [[-21.2, -6.15], [-19.6, -6.15], [-18, -6.15]] },
  edge: { turn: [13.1, -7.9], at: [[13.1, -11.9], [13.1, -10.2], [13.1, -8.5]] },
  yard: { turn: [-5.2, 9.35], at: [[-.9, 8.5], [-2.6, 8.85], [-4.25, 9]] },
  lab: { turn: [13.1, 10], at: [[13.1, 14.6], [13.1, 12.9], [13.1, 11.2]] },
};
export const HITS = 9;             // tracers on the lamps before they burst
export const SHOT = { intro: 5, attack: 34, after: 5, repair: 2.5, zoom: 4.6, over: .7 };
const PIVOT = 3.72, WORK = 5, PATIENCE = 25, GIVE_UP = 90, DRIPS = 40, DOOR = [.36, .74];
const systemOf = zone => Object.keys(GRID).find(key => GRID[key].includes(zone));

export function createOutage(scene, { models, zones, world, assaults, raiders, fxs, puff, label, low, crew }) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const kit = models.floodlight?.scene, masts = assaults.masts, grids = new Map();
  const pose = new THREE.Object3D(), tone = new THREE.Color(), point = new THREE.Vector3();
  const GLASS = new THREE.Color(0x4a4842), DEAD = new THREE.Color(0x0b0a09), LIT = new THREE.Color(0xffe2ad), WARM = new THREE.Color(0xffd08a);
  let clock = 0, shot = null, dirty = true, lit = -1;

  for (const zone of Object.values(GRID).flat()) {
    const lamp = assaults.lamp(zone), mast = masts.find(m => m.at === lamp), top = zones[zone].top ?? zones[zone].h;
    // The watchtower in the same corner is where the engineer comes from.
    const s = Math.sign(mast.at.x - zones[zone].x), q = zones[zone];
    const tower = { g: { position: new THREE.Vector3(q.x + s * q.w / 2, top - FLOOR, q.z - s * q.d / 2), scale: { x: 1 }, parent: scene },
      body: { scale: { x: .0001 } }, workers: { children: [] }, p: { name: "" } };
    grids.set(zone, { zone, key: systemOf(zone), mast, top, tower, state: "on", power: 1, tilt: 0, broken: false,
      down: false, hits: 0, t: 0, smoke: 0, spit: 0, shown: false, man: null, door: 0, sign: null });
  }
  const gridOf = m => { const g = grids.get(m.zone); return g?.mast === m ? g : null; };
  const powerOf = zone => grids.get(zone)?.power ?? 1;

  // --- masts, lamp frames and switchgear, one instanced mesh for each part ---
  function part(name, material) {
    const o = kit?.getObjectByName(name.replace(" ", "_"));   // as the loader spells it
    if (!o) return null;
    const mesh = new THREE.InstancedMesh(o.geometry, material || o.material, masts.length);
    mesh.name = name;
    mesh.castShadow = !low && !material; mesh.receiveShadow = !material;
    mesh.frustumCulled = false;
    scene.add(mesh);
    return mesh;
  }
  const body = part("Floodmast body"), head = part("Floodhead body"), gear = part("Switchgear body");
  const lamps = part("Floodhead lamp", new THREE.MeshBasicMaterial({ toneMapped: false }));
  const glowTex = (() => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const x = c.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, "rgba(255,255,255,.6)"); g.addColorStop(.35, "rgba(255,255,255,.26)"); g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
  })();
  function light(geometry, name) {
    if (!kit) return null;
    const mesh = new THREE.InstancedMesh(geometry, new THREE.MeshBasicMaterial({ map: glowTex, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, fog: false }), masts.length);
    mesh.name = name; mesh.frustumCulled = false; mesh.visible = false;
    scene.add(mesh);
    return mesh;
  }
  const pools = light(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), "Floodlight pool");
  const halos = light(new THREE.PlaneGeometry(1, 1).lookAt(new THREE.Vector3(1, 1, 1)), "Floodlight glow");
  // Lamps on the west masts shine along +X, on the east ones along +Z.
  masts.forEach((m, i) => {
    const s = m.at.x < zones[m.zone].x ? -1 : 1, y = m.at.y - PIVOT;
    m.yaw = s < 0 ? 0 : -Math.PI / 2;
    const stand = (mesh, x, h, z, yaw, k = 1) => {
      if (!mesh) return;
      pose.position.set(x, y + h, z); pose.rotation.set(0, yaw, 0); pose.scale.setScalar(k); pose.updateMatrix();
      mesh.setMatrixAt(i, pose.matrix);
    };
    stand(body, m.at.x, 0, m.at.z, m.yaw);
    stand(gear, m.at.x + s * .2, 0, m.at.z + s * .78, m.yaw);
    stand(pools, m.at.x - s * 1.6, .09, m.at.z + s * 1.6, 0, 5.3);
    stand(halos, m.at.x + .35, PIVOT + .3, m.at.z + .35, 0, 3.6);
  });
  const doors = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1).translate(0, .5, 0), new THREE.MeshBasicMaterial({ color: 0x07090a }), grids.size);
  doors.name = "Tower doors"; doors.frustumCulled = false; doors.visible = false;
  scene.add(doors);

  function paint(lampsOn) {
    if (!dirty && Math.abs(lampsOn - lit) < .004) return;
    dirty = false; lit = lampsOn;
    masts.forEach((m, i) => {
      const g = gridOf(m), power = powerOf(m.zone), sag = g?.tilt || 0;
      if (head) {
        // One side of the yoke gives way: the frame swings down and hangs.
        pose.position.set(m.at.x, m.at.y - .16 * sag, m.at.z);
        pose.rotation.set(0, m.yaw, 0);
        pose.rotateX(.62 * sag); pose.rotateZ(-.24 - .62 * sag);
        pose.scale.setScalar(1); pose.updateMatrix();
        head.setMatrixAt(i, pose.matrix); lamps.setMatrixAt(i, pose.matrix);
        lamps.setColorAt(i, tone.copy(GLASS).lerp(LIT, lampsOn).lerp(DEAD, 1 - power));
        pools.setColorAt(i, tone.copy(WARM).multiplyScalar(lampsOn * power * .8));
        halos.setColorAt(i, tone.copy(WARM).multiplyScalar(lampsOn * power));
      }
    });
    if (!head) return;
    head.instanceMatrix.needsUpdate = lamps.instanceMatrix.needsUpdate = true;
    lamps.instanceColor.needsUpdate = pools.instanceColor.needsUpdate = halos.instanceColor.needsUpdate = true;
    pools.visible = halos.visible = lampsOn > .02;
  }

  // --- sparks: a fixed set of glowing drops that fall to the slab ---
  const drops = Array.from({ length: DRIPS }, () => ({ at: new THREE.Vector3(), v: new THREE.Vector3(), life: 0, floor: 0 }));
  const drip = new THREE.InstancedMesh(new THREE.BoxGeometry(.05, .05, .05), new THREE.MeshBasicMaterial({ color: 0xffc46a, toneMapped: false, fog: false }), DRIPS);
  drip.name = "Outage sparks"; drip.frustumCulled = false; drip.visible = false;
  scene.add(drip);
  let next = 0;
  function sparks(at, floor, count, force = 1) {
    if (calm) return;
    for (let i = 0; i < count; i++) {
      const d = drops[next]; next = (next + 1) % DRIPS;
      d.at.copy(at); d.floor = floor + .03; d.life = 1.1 + Math.random() * .5;
      d.v.set((Math.random() - .5) * 3 * force, (.6 + Math.random() * 2) * force, (Math.random() - .5) * 3 * force);
    }
  }
  function fall(dt) {
    let live = false;
    drops.forEach((d, i) => {
      if (d.life > 0) {
        d.life -= dt; live = true;
        d.v.y -= 7 * dt; d.at.addScaledVector(d.v, dt);
        if (d.at.y < d.floor) { d.at.y = d.floor; d.v.multiplyScalar(.3); d.v.y = Math.abs(d.v.y); }
      }
      pose.position.copy(d.at); pose.rotation.set(0, 0, 0); pose.scale.setScalar(Math.max(.0001, Math.min(1, d.life * 1.6))); pose.updateMatrix();
      drip.setMatrixAt(i, pose.matrix);
    });
    if (live || drip.visible) drip.instanceMatrix.needsUpdate = true;
    drip.visible = live;
  }

  // --- the reading ---
  function sync(events, health = {}) {
    for (const g of grids.values()) {
      const reading = health[g.key], fresh = events.some(e => e.type === "health-failed" && e.system === g.key);
      g.down = reading === false;
      if (g.down) {
        if (g.state === "on") {
          g.shown = false; g.hits = 0; g.t = 0;
          if (fresh) { g.state = "failing"; if (!shot) shot = { g, left: SHOT.intro }; }
          // It was already down when we looked. Show the result, not the fight.
          else { g.state = "out"; g.power = 0; g.tilt = 1; g.broken = true; }
        } else if (g.state === "mend") { g.state = "out"; g.power = 0; g.t = 0; }   // the engineer walks back in
      } else if (g.state === "failing") g.state = "on";
      else if (reading === true && g.state === "out") { g.state = "mend"; g.t = 0; }
      if (g.down && !g.sign) {
        g.word = systems.get(g.key) + " down";
        g.sign = label(g.word, "#ff2c12");
        g.sign.material.toneMapped = false;
        g.sign.layers.set(1);
        scene.add(g.sign);
      }
      if (g.sign) g.sign.visible = g.down;
    }
    dirty = true;
  }

  const inZone = (R, g) => R.why === "grid" && R.n.zone === g.zone && !R.withdrawing;
  // The lamps go out under fire, or quietly if no machine ever comes.
  function cut(g, burst) {
    g.state = "out"; g.t = 0; g.power = 0; g.broken = burst; g.smoke = 0; g.spit = 1.5;
    if (!burst) return;
    fxs.flash(g.mast.at, 26, 0xffd9a0);
    sparks(g.mast.at, g.top, 26, 1.3);
    for (let i = 0; i < 3; i++) puff(point.copy(g.mast.at).setY(g.mast.at.y + .2 * i), 0x2a2522, .7 + .3 * i, .8);
  }
  function hit(zone) {
    const g = grids.get(zone);
    if (!g) return;
    sparks(g.mast.at, g.top, 4, .8);
    if (g.state === "failing" && ++g.hits >= HITS) cut(g, true);
  }

  // --- the engineer, drawn with the hall repair crew ---
  function retire(g) {
    if (!g.man) return;
    const list = crew(), i = list.indexOf(g.man);
    if (i >= 0) list.splice(i, 1);
    g.man = null;
  }
  function mend(g, dt) {
    g.t += dt;
    if (!g.broken) return true;
    if (!models.worker) { g.tilt = Math.max(0, g.tilt - dt); return !g.tilt; }
    if (!g.man) {
      // Nobody climbs out under fire. The machines leave on the same reading.
      if (g.t < PATIENCE && raiders.some(R => R.why === "grid" && R.n.zone === g.zone)) return false;
      const s = Math.sign(g.mast.at.x - zones[g.zone].x);
      g.man = { n: g.tower, x: 0, y: FLOOR, z: 0, yaw: Math.atan2(-s, s), t: 0, clip: "idle", once: false, work: 0, path: [], leaving: true };
      crew().push(g.man);
      if (!shot) shot = { g, left: 20 };
    }
    const f = g.man;
    if (f.leaving) {
      const s = Math.sign(g.mast.at.x - zones[g.zone].x);
      f.leaving = false; f.work = 0; f.path = [[-s * .74, s * .74]];
    }
    if (f.path.length) {
      if (Math.hypot(f.x, f.z) < .4 && g.door < 1) { play(f, "idle"); return false; }
      play(f, "walk"); walk(f, dt);
      return false;
    }
    face(f, Math.atan2(g.mast.at.x - g.tower.g.position.x - f.x, g.mast.at.z - g.tower.g.position.z - f.z), dt);
    play(f, "work");
    f.work += dt;
    if (Math.random() < dt * 3 && f.work < WORK - 1.5) puff(point.copy(g.mast.at).setY(g.top + .6), 0xfff0a0, .12, .15);
    if (f.work > WORK - 1.5) g.tilt = Math.max(0, g.tilt - dt / 1.2);
    return f.work > WORK && !g.tilt;
  }
  function home(g, dt) {
    const f = g.man;
    if (!f.leaving) { f.leaving = true; f.path = [[0, 0]]; }
    play(f, "walk");
    if (walk(f, dt)) retire(g);
  }

  function step(g, dt) {
    const before = g.power + g.tilt * 2;
    if (g.state === "failing") {
      g.t += dt;
      g.power = calm ? .5 : .62 + .38 * Math.sign(Math.sin(clock * 11) + Math.sin(clock * 17.3) + .5) * (Math.sin(clock * 2.3) > -.4 ? 1 : .2);
      const coming = assaults.left[g.zone] > 0 && assaults.hosts.has(g.zone) || raiders.some(R => inZone(R, g));
      if (!coming && g.t > SHOT.intro || g.t > GIVE_UP) cut(g, coming);
    } else if (g.state === "out") {
      g.power = 0;
      if (g.broken) g.tilt = Math.min(1, g.tilt + dt * 2.6);
      if (g.down && g.broken) {
        const s = Math.sign(g.mast.at.x - zones[g.zone].x);
        if ((g.smoke -= dt) <= 0) {
          g.smoke = .45 + Math.random() * .35;
          puff(point.set(g.mast.at.x + s * .2, g.top + .95, g.mast.at.z + s * .78), 0x57504a, .55, .9);
        }
        if ((g.spit -= dt) <= 0) { g.spit = 1.6 + Math.random() * 2.6; sparks(g.mast.at, g.top, 6, .7); }
      }
    } else if (g.state === "mend") {
      if (mend(g, dt)) { g.state = "on"; g.t = 0; g.broken = false; g.power = .05; }
    } else if (g.power < 1) {
      // The lamps strike, drop once and settle.
      g.t += dt;
      g.power = g.t > 1.4 ? 1 : calm ? g.t / 1.4 : g.t < .25 ? .8 : g.t < .6 ? .15 : .55 + .3 * g.t;
    }
    if (g.man && g.state !== "mend") home(g, dt);
    const near = g.man && Math.hypot(g.man.x, g.man.z) < .6;
    g.door = THREE.MathUtils.clamp(g.door + (near ? dt : -dt) * 2.6, 0, 1);
    if (g.power + g.tilt * 2 !== before) dirty = true;
  }
  function direct(dt) {
    for (const g of grids.values()) {
      if (g.shown || g.state !== "failing" || !raiders.some(R => inZone(R, g) && !R.march && !R.rise)) continue;
      if (shot?.attack) continue;
      g.shown = true;
      shot = { g, left: SHOT.attack, attack: true };
    }
    if (!shot) return;
    const { g } = shot;
    shot.left -= dt;
    if (shot.attack && !shot.done && g.state !== "failing") { shot.done = true; shot.left = Math.min(shot.left, SHOT.after); }
    if (!shot.attack && !shot.done && g.state === "on" && g.power === 1) { shot.done = true; shot.left = Math.min(shot.left, SHOT.repair); }
    if (shot.left <= 0) shot = null;
  }
  const focus = { at: new THREE.Vector3(), zoom: SHOT.zoom, over: SHOT.over };
  function update(dt, lampsOn, zoom) {
    clock += dt;
    let i = 0, open = false;
    for (const g of grids.values()) {
      step(g, dt);
      const s = Math.sign(g.mast.at.x - zones[g.zone].x), t = g.tower.g.position;
      pose.position.set(t.x - s * .3, g.top, t.z + s * .3); pose.rotation.set(0, Math.atan2(-s, s), 0);
      pose.scale.set(DOOR[0], Math.max(.0001, DOOR[1] * g.door), 1); pose.updateMatrix();
      doors.setMatrixAt(i++, pose.matrix);
      open ||= g.door > 0;
      if (g.sign?.visible) {
        const k = THREE.MathUtils.clamp(zoom / 7, .8, 3);
        g.sign.position.set(g.mast.at.x, g.mast.at.y + .6 + .7 * k, g.mast.at.z);
        g.sign.scale.set(6 * k, 1.125 * k, 1);
      }
    }
    if (open || doors.visible) doors.instanceMatrix.needsUpdate = true;
    doors.visible = open;
    // The perimeter lamps hang on the same circuit as the masts.
    for (const zone in world.circuits) world.circuits[zone].emissiveIntensity = world.bulbM.emissiveIntensity * powerOf(zone);
    paint(lampsOn);
    fall(dt);
    direct(dt);
  }
  paint(0);

  // --- for the machines (war3d.js) ---
  const bore = new THREE.Vector3();
  return { grids, masts, sync, update, hit, sparks: drops,
    get focus() {
      if (!shot) return null;
      const { mast, zone, top } = shot.g, [x, z] = POSTS[zone].at[1];
      focus.at.set((mast.at.x + x) / 2, top + 1.95, (mast.at.z + z) / 2);
      return focus;
    },
    // The next free post in the row, and the way to it from the gate.
    post(zone, i, y) {
      const { turn, at } = POSTS[zone], [x, z] = at[Math.min(WAVE - 1, Math.max(0, i))];
      return { spot: new THREE.Vector3(x, y, z), turn: new THREE.Vector3(turn[0], y, turn[1]) };
    },
    // One column may share the approach. Everybody else still waits for it.
    column: zone => raiders.every(R => R.n.zone !== zone || (R.why === "grid" && !R.withdrawing && !R.dying && !R.hit)),
    // Raise the gun to the lamps and return the end of the barrel.
    aim(R, to) {
      const gun = R.gun ??= R.r.getObjectByName("Slide");
      if (!gun) return bore.copy(R.r.position).setY(R.r.position.y + .5);
      const p = R.r.position;
      gun.rotation.x = -Math.min(1, Math.atan2(to.y - p.y - .5, Math.hypot(to.x - p.x, to.z - p.z)));
      gun.updateWorldMatrix(true, false);
      return gun.localToWorld(bore.set(0, 0, 1.05));
    } };
}
