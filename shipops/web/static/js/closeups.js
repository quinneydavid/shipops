// Short ground-level shots for the TV director. A shot shows something that is
// happening now because of a reading, or still scenery on a quiet board. It is
// planned first: many places are tried, and the cut only comes when the lens
// stands clear of everything and sees its subject for the whole shot. If no
// place is good, there is no shot. Nothing in the scene moves for the camera.
import * as THREE from "/static/vendor/three.module.min.js";
import { createSightlines } from "/static/js/sightlines.js";
import { BASE_SCALE } from "/static/js/bases.js";
import { conveyorDistance } from "/static/js/conveyor.js";
import { SPOTS } from "/static/js/evening.js";
import { skywatchDistance, SPAN } from "/static/js/skywatch.js";
import { wireDistance } from "/static/js/wire.js";
import { GATHER, ADVANCE, LOOKOUTS } from "/static/js/assaults.js";

export const SHOT = { least: 5, most: 9, gap: 24, still: 70, first: 25, story: 20, again: 100 };   // seconds
export const PAN = .42;                    // the fastest turn of the lens, radians a second
const ROOM = .25, BERTH = .45, STEP = 14, LIFT = -.07;   // space around the lens: walls, moving things. Places tried per frame. The captions need the lower edge.
const RIVER = { x: 4.5, half: 4.15 };
const UP = new THREE.Vector3(0, 1, 0), v3 = (x, y, z) => new THREE.Vector3(x, y, z);
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

// Does the straight line a-b pass through a standing box? grow widens it.
const la = v3(), lb = v3();
export function crosses(b, from, to, grow = 0) {
  const s = Math.sin(b.yaw), c = Math.cos(b.yaw);
  for (const [p, q] of [[from, la], [to, lb]]) {
    const x = p.x - b.x, z = p.z - b.z;
    q.set(x * c - z * s, p.y - b.y, x * s + z * c);
  }
  let t0 = 0, t1 = 1;
  for (const [o, d, lo, hi] of [[la.x, lb.x - la.x, -b.w - grow, b.w + grow], [la.z, lb.z - la.z, -b.l - grow, b.l + grow], [la.y, lb.y - la.y, -grow, b.h + grow]]) {
    if (Math.abs(d) < 1e-9) { if (o < lo || o > hi) return false; continue; }
    const a = (lo - o) / d, e = (hi - o) / d;
    t0 = Math.max(t0, Math.min(a, e)); t1 = Math.min(t1, Math.max(a, e));
    if (t0 > t1) return false;
  }
  return true;
}

export function createCloseups(scene, el, { on, field, world, zones, nodes, units, raiders, cars, harbour, harvesters, squads, assaults,
  outage, damage, officers, frontline, queues, convoys, evening, recovery, conveyors, skywatch, busy, quiet, aspect }) {
  const { lens } = field, target = v3(), at = v3(), centre = v3(), tmp = v3();
  let cut = false, shot = null, plan = null, ready = SHOT.first, clock = 0, slow = 0, pace = 0, tickAt = performance.now(), off = false, jolt = 0, turn = 0;
  const faults = {};                       // for the checks: why places were refused
  let last = "";                           // why the last shot or search ended
  const seen = new Map();                  // subject -> when it was last on screen
  let seed = 77;                           // its own numbers: the scene's sequence stays as it was
  const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;

  const tag = document.createElement("div");
  tag.className = "wr-field"; tag.hidden = true;
  tag.style.cssText = "position:absolute;left:16px;top:16px;z-index:3;pointer-events:none;display:flex;font:700 max(12px,1.9vh)/1 system-ui;letter-spacing:.05em;color:#fff;filter:drop-shadow(0 3px 8px #0008)";
  tag.innerHTML = `<b style="background:#ffc857;color:#1a1206;padding:.8em 1em;letter-spacing:.1em">FIELD CAMERA</b><span style="background:rgba(8,18,22,.93);padding:.8em 1em;border:1px solid #33494d;border-left:0"></span>`;
  // The counters step aside: they would lie over the picture (broadcast.js).
  const style = document.createElement("style");
  style.textContent = ".wr-lens .bc-stat,.wr-lens .bc-wx{display:none!important}.wr-lens .bc-top{left:auto!important;right:12px!important;top:16px!important;bottom:auto!important;transform:none!important}";
  el.append(style, tag);
  const words = tag.querySelector("span");

  // --- everything that moves, as standing boxes ---
  const boxes = [];
  let used = 0;
  function box(x, y, z, yaw, l, w, h, owner) {
    const b = boxes[used] ||= {};
    used++;
    b.x = x; b.y = y; b.z = z; b.yaw = yaw; b.l = l; b.w = w; b.h = h; b.owner = owner;
  }
  const person = (p, owner) => box(p.x, p.y, p.z, 0, .14, .14, .48, owner);
  const machine = (r, owner) => box(r.position.x, r.position.y, r.position.z, r.rotation.y, .36, .34, .85, owner);
  function movers() {
    used = 0;
    for (const c of cars) if (c.g.visible) box(c.g.position.x, c.g.position.y, c.g.position.z, c.g.rotation.y, c.rig.length * .33, .34, .72, c);
    for (const u of units) {
      const s = u.m.scale.x;
      // The crane of the recovery truck reaches out over the wreck.
      if (u.service) box(u.m.position.x, u.m.position.y, u.m.position.z, u.m.rotation.y, .95, .8, 1.15, u);
      else if (u.rig) box(u.m.position.x, u.m.position.y, u.m.position.z, u.m.rotation.y, u.rig.length * s * .55, .52 * s, 1.15 * s, u);
      else person(u.m.position, u);
    }
    for (const [, h] of harvesters._fleet()) if (h.m?.g.visible) box(h.m.g.position.x, h.m.g.position.y, h.m.g.position.z, h.m.g.rotation.y, 1.95, .92, 1.35, h);
    for (const R of raiders) machine(R.r, R);
    for (const m of assaults.machines) machine(m.r, m);
    if (assaults.sneak?.c) machine(assaults.sneak.c.root, assaults.sneak);
    for (const s of harbour.ships || []) box(s.g.position.x, s.g.position.y - .3, s.g.position.z, s.g.rotation.y, 2.8, .72, 1.9, s);
    for (const v of queues.trucks || []) box(v.pose.x, v.y, v.pose.z, v.pose.yaw || 0, .72, .28, .55, v);
    for (const f of squads.figures) if (f.state !== "aboard") person(f.at, f);
    for (const g of assaults.guards || []) person(g.at, g);
    for (const f of frontline.figures) person(f.at, f);
    for (const list of [damage.figures, officers.figures]) for (const f of list) {
      const s = f.n.g.scale.x, p = f.n.g.position;
      box(p.x + f.x * s, p.y + f.y * s, p.z + f.z * s, 0, .14, .14, .5, f);
    }
    for (const n of nodes.values()) if (n.mech) box(n.mech.c.root.position.x, n.mech.c.root.position.y, n.mech.c.root.position.z, 0, .4, .4, 1.1, n.mech);
    for (const { rig } of recovery.tows?.values() || []) box(rig.root.position.x, rig.root.position.y, rig.root.position.z, rig.root.rotation.y, .95, .8, 1.15, rig);
    for (const w of recovery.wrecks || []) box(w.at.x, w.at.y, w.at.z, 0, .6, .6, .6, w);
    for (const c of evening.camps) for (const f of c.people) box(c.at.x + f.x * BASE_SCALE, c.at.y, c.at.z + f.z * BASE_SCALE, 0, .12, .12, .36, f);
    for (const d of skywatch.drones) box(d.at.x, d.at.y - .15 * SPAN, d.at.z, d.yaw, .5 * SPAN, .5 * SPAN, .3 * SPAN, d);
    for (const line of conveyors.lines) {          // the crane on its rails, and what hangs on it
      const a = line.g.rotation.y, z = line.z;
      box(line.g.position.x + Math.sin(a) * z, line.g.position.y + .4, line.g.position.z + Math.cos(a) * z, a, .3, 1.3, 1.4, line);
    }
    for (const lane of Object.values(convoys.lanes || {})) if (lane.group.visible)
      box(lane.group.position.x, lane.group.position.y, lane.group.position.z, 0, 2.4, .6, .8, lane);
    return used;
  }
  const mine = (s, owner) => s.owners.includes(owner);
  function touched(p, s = null, room = BERTH) {
    for (let i = 0; i < used; i++) if (crosses(boxes[i], p, p, s && mine(s, boxes[i].owner) ? room * .8 : room)) return true;
    return false;
  }
  function screened(from, to, s) {
    for (let i = 0; i < used; i++) if (!mine(s, boxes[i].owner) && crosses(boxes[i], from, to)) return true;
    return false;
  }

  // --- everything that stands (sightlines.js) ---
  const lines = createSightlines(), skip = new Set();
  const CROWD = /^(Squad|Fence figure|Road traffic|Exchange guard|Line figure|Repair crew|Staff officer|Doorways|Drone|Grass|Off duty|Camp doors|Scout (drone|rotor|beam)|Machine wreck|Cut wreck|Winch line|Recovery truck)$/;   // boxes above, or too thin to matter
  const keep = o => !skip.has(o) && !CROWD.test(o.name) && !o.userData.queue && !o.userData.barracksCrew;
  function survey(centre) {
    skip.clear();
    for (const c of cars) skip.add(c.g);
    for (const u of units) skip.add(u.m);
    for (const R of raiders) skip.add(R.r);
    for (const m of assaults.machines) skip.add(m.r);
    for (const s of harbour.ships || []) skip.add(s.g);
    for (const [, h] of harvesters._fleet()) if (h.m) skip.add(h.m.g);
    for (const n of nodes.values()) if (n.mech) skip.add(n.mech.c.root);
    for (const line of conveyors.lines) { skip.add(line.rig.bridge); for (const m of line.batches.flat()) skip.add(m); }
    lines.begin(scene, centre, keep);
  }
  // Is something solid in the way, up to spare short of the end?
  const wall = (from, to, spare = 0) => lines.sight(from, to) * from.distanceTo(to) < from.distanceTo(to) - spare - 1e-4;

  // --- where a camera may stand ---
  const roads = world.chart.roads;
  function onRoad(x, z) {
    for (const [rx, rz, w, d] of roads) if (Math.abs(x - rx) < w / 2 + .3 && Math.abs(z - rz) < d / 2 + .3) return true;
    return false;
  }
  const surfacing = [...GATHER, ...ADVANCE, ...LOOKOUTS];     // a machine may come up out of the ground here
  function stand(p, height) {                // on the ground there, or nowhere
    if (Math.abs(p.x - RIVER.x) < RIVER.half || Math.abs(p.x) > 100 || Math.abs(p.z) > 80 || onRoad(p.x, p.z) ||
      conveyorDistance(p.x, p.z) < .25 || skywatchDistance(p.x, p.z) < .4 || wireDistance(p.x, p.z) < .4 ||
      surfacing.some(([x, z]) => Math.hypot(p.x - x, p.z - z) < 1.2)) return false;
    p.y = world.heightAt(p.x, p.z) + height;
    return true;
  }
  // A post or a wall right in front of the lens fills the picture, also when the subject is free beside it.
  function cluttered(from, to, fov) {
    const yaw = Math.atan2(to.x - from.x, to.z - from.z), pitch = Math.atan2(to.y - from.y, Math.hypot(to.x - from.x, to.z - from.z));
    const tall = fov * Math.PI / 360, wide = Math.atan(Math.tan(tall) * aspect()), near = Math.min(2.6, from.distanceTo(to) * .55);
    let blocked = 0;
    for (let i = -8; i <= 8; i++) for (const j of [-.1, .4, .9]) {
      const a = yaw + wide * i / 8, b = pitch + tall * j, k = Math.cos(b) * near;
      tmp.set(from.x + Math.sin(a) * k, from.y + Math.sin(b) * near, from.z + Math.cos(a) * k);
      if (lines.sight(from, tmp) < 1) blocked++;
    }
    return blocked > 2;                      // of 51
  }
  // Why this place will not do. Empty = it is good.
  function fault(c, s) {
    if (!c.placed && !stand(c.pos, c.height)) return "ground";
    const end = c.end = c.pos.clone().addScaledVector(c.push, c.seconds);
    if (touched(c.pos, s) || touched(end, s)) return "traffic";
    if (!lines.roomy(c.pos, ROOM) || !lines.roomy(end, ROOM) || !lines.roomy(tmp.copy(c.pos).lerp(end, .5), ROOM)) return "tight";
    for (const [p, when] of c.sight) {
      const from = when > .5 ? end : c.pos;
      if (!lines.covers(from) || !lines.covers(p)) return "unknown";
      if (screened(from, p, s)) return "screened";
      if (wall(from, p, c.spare)) return "wall";
    }
    if (cluttered(c.pos, s.aim(wish) || wish, c.fov) || c.pass && cluttered(c.pos, c.sight[c.sight.length - 1][0], c.fov)) return "clutter";
    return "";
  }

  // --- subjects ---
  // Something on a straight run of road. The camera waits ahead at the verge, lets
  // it come and turns a little with it as it goes by.
  const cruise = m => m.v > .75 * m.maxSpeed ? m.v : 0;      // up to speed, so its arrival can be foretold
  function passing(kind, key, body, owners, words, path, speed, length, alive) {
    const p = body.position, yaw = body.rotation.y, fx = Math.sin(yaw), fz = Math.cos(yaw);
    let run = 0, x = p.x, z = p.z;
    for (const q of path) {
      const dx = q.x - x, dz = q.z - z, d = Math.hypot(dx, dz);
      if (d > .05 && (dx * fx + dz * fz) / d < .995) break;
      run += d; x = q.x; z = q.z;
    }
    if (speed < .5 || run < speed * 4.4) return null;
    const x0 = p.x, z0 = p.z, whole = run;
    // The ground is read while it drives on, so the area lies ahead and the places are worked out again afterwards.
    return { kind, key, owners, words, alive, moving: true, middle: v3(x0 + fx * (speed * 2 + 8), 0, z0 + fz * (speed * 2 + 8)), plans() {
      const out = [], run = whole - ((p.x - x0) * fx + (p.z - z0) * fz);
      function add(ahead, side, off, height, seconds, score, looks) {
        const pos = v3(p.x + fx * ahead - fz * side * off, 0, p.z + fz * ahead + fx * side * off), sight = [];
        for (const k of looks) { const x = p.x + fx * k, z = p.z + fz * k; sight.push([v3(x, world.heightAt(x, z, true) + .32, z), 0]); }
        out.push({ pos, height, fov: 32, push: v3(0, 0, 0), spare: length * .55, sight, seconds, pass: { fx, fz },
          score: score - Math.abs(off - 1.9) * 1.5 - Math.abs(height - .42) * 2 + light(pos, looks.length > 12 ? p : { x: p.x + fx * run, z: p.z + fz * run }) + random() * .5 });
      }
      for (const side of [-1, 1]) for (const off of [1.6, 1.95, 2.4, 3, 3.7]) for (const height of [.34, .55, .9]) {
        // It comes up the road and goes by.
        for (const t of [6, 5.2, 4.4]) { const d = speed * t; if (d < run && d < 20) add(d, side, off, height, t + 1.6, 3 + t * .2, Array.from({ length: 14 }, (_, i) => d * i / 14)); }
        // It has just gone by and drives away.
        if (run > speed * 5) add(-.4, side, off, height, 5.5, 1, Array.from({ length: 12 }, (_, i) => 1.2 + speed * i * .42));
      }
      return out;
    }, aim: o => o.set(p.x, p.y + length * .2, p.z) };
  }
  // Light from the side or behind the camera shows the surfaces.
  let sunX = .5, sunZ = .5;
  function light(from, to) {
    const x = to.x - from.x, z = to.z - from.z, d = Math.hypot(x, z) || 1;
    return -.7 * (x * sunX + z * sunZ) / d;
  }
  // Something that stays about where it is. Try a ring of places around it.
  function around({ centre, points, turns, distances, heights, fov = 32, push = .05, seconds = 7, spare = .3, face = 0, lean = 0 }) {      // lean: how far off straight on it looks best
    const out = [];
    for (const a of turns) for (const d of distances) for (const height of heights) {
      const x = Math.sin(face + a), z = Math.cos(face + a), pos = v3(centre.x + x * d, 0, centre.z + z * d);
      out.push({ pos, height, fov, seconds, spare, push: v3(-x, 0, -z).multiplyScalar(push), sight: points.flatMap(p => [[p, 0], [p, 1]]),
        score: light(pos, centre) - Math.abs(Math.abs(a) - lean) * (lean ? .9 : .35) + random() * .5 });
    }
    return out;
  }
  const mean = list => list.reduce((a, p) => a.add(p), v3()).divideScalar(list.length);
  const arc = (from, to, n) => Array.from({ length: n }, (_, i) => from + (to - from) * i / (n - 1));
  const chest = (p, h = .3) => v3(p.x, p.y + h, p.z);

  function live() {
    const list = [];
    // Guards who are firing at a machine right now.
    for (const f of squads.figures) {
      if (!f.engaged || f.state !== "post") continue;
      const foe = raiders.filter(R => R.arrived && !R.rise && !R.dying && !R.withdrawing).sort((a, b) => a.r.position.distanceToSquared(f.at) - b.r.position.distanceToSquared(f.at))[0];
      if (!foe || list.some(s => s.owners.includes(foe))) continue;
      const mates = squads.figures.filter(o => o.squad === f.squad && o.engaged), us = mean(mates.map(o => o.at)), them = foe.r.position;
      list.push({ kind: "guards", key: "guards " + f.n.p.name, rank: 5, owners: [foe, ...mates], words: "Guards open fire · " + zones[f.n.zone].label,
        alive: () => raiders.includes(foe) && !foe.dying && !foe.withdrawing && f.engaged,
        aim: o => o.copy(us).lerp(foe.r.position, .45).setY(us.y + .34),
        plans: () => around({ centre: us, face: Math.atan2(us.x - them.x, us.z - them.z), points: [...mates.map(o => chest(o.at, .36)), ...[-.2, 0, .2].map(k => v3(them.x + k * (them.z - us.z) / them.distanceTo(us), them.y + .4, them.z - k * (them.x - us.x) / them.distanceTo(us)))],
          turns: arc(-1.25, 1.25, 11), distances: [1.3, 1.6, 2, 2.6], heights: [.34, .46, .58], fov: 38, seconds: 7 }) });
    }
    // The engineer at a floodlight mast after an outage has cleared.
    for (const g of outage.grids.values()) if (g.state === "mend" && g.man?.clip === "work" && g.man.work < 2) {
      const s = Math.sign(g.mast.at.x - zones[g.zone].x), foot = v3(g.mast.at.x, g.top, g.mast.at.z), t = g.tower.g.position;
      const post = v3(t.x + g.man.x, g.top, t.z + g.man.z);
      list.push({ kind: "engineer", key: "engineer " + g.zone, rank: 4, owners: [g.man], words: "Engineer at the floodlight · " + zones[g.zone].label,
        alive: () => g.man?.clip === "work",
        aim: o => o.copy(post).lerp(foot, .15).setY(g.top + .42),
        plans: () => around({ centre: post.clone().lerp(foot, .5), face: Math.atan2(-s, s), points: [.1, .2, .3, .4].flatMap(h => [0, .09, -.09].map(k => chest(post, h).add(v3(k, 0, k * s)))),
          turns: arc(-2, 2, 21), distances: [1.2, 1.5, 1.8, 2.2, 2.7], heights: [.28, .42, .6], fov: 36, seconds: 7, push: .03, spare: .1 }) });
    }
    // A ship on the river with a container.
    for (const s of harbour.ships || []) {
      const p = s.g.position, away = s.state === "out" && p.z < 40, home = s.state === "turn" && s.k > .15;
      if (!s.job.out || !(away || home)) continue;
      list.push({ kind: "ship", key: "ship " + s.job.id, rank: 3, owners: [s], words: "Export ship leaves the harbour",
        alive: () => harbour.ships.includes(s) && p.z < 48, aim: o => o.set(p.x, .55, p.z),
        plans: () => {
          const ahead = away ? 4 : 1.5, c = v3(p.x, 0, p.z + ahead);
          return around({ centre: c, points: [v3(p.x, .7, p.z), v3(p.x, .6, p.z + ahead)], turns: arc(-Math.PI, Math.PI, 19).slice(1), distances: [3.6, 4.4, 5.4, 6.6], heights: [.5, .8, 1.2],
            fov: 38, seconds: 8, push: 0, spare: 2.8 });
        } });
    }
    // Machines that stand watching a target, or cross from their own ground.
    for (const party of Object.values(assaults.parties)) {
      const pack = assaults.machines.filter(m => m.party === party && m.state === "post" && m.depth <= 0);
      if (pack.length < 2) continue;
      // The two that stand closest together. The middle of a wide ring is only grass.
      let pair = null, gap = Infinity;
      for (const a of pack) for (const b of pack) if (a !== b && a.r.position.distanceTo(b.r.position) < gap) { gap = a.r.position.distanceTo(b.r.position); pair = [a, b]; }
      const c = mean(pair.map(m => m.r.position)), face = pair[0].r.rotation.y, back = Math.max(0, gap - 1.2);
      list.push({ kind: "machines", key: "party " + party.kind, rank: 3, owners: pack, words: party.kind === "robot" ? "Machines watch the vault" : "Machines gather at the exchange",
        alive: () => pack.every(m => assaults.machines.includes(m) && m.state === "post"), aim: o => o.copy(c).setY(c.y + .42),
        plans: () => around({ centre: c, face, points: pair.map(m => chest(m.r.position, .5)), turns: arc(-1.6, 1.6, 17), distances: [2.2, 2.8, 3.5].map(d => d + back), heights: [.24, .4], fov: 36, seconds: 7 }) });
    }
    for (const m of [...raiders.filter(R => R.march?.length && !R.rise), ...assaults.machines.filter(m => m.state === "march" && m.depth <= 0)]) {
      const s = passing("machines", "march", m.r, [m], "Machines leave the Foundry", m.march || m.path, cruise(m.mover), 1, () => (raiders.includes(m) || assaults.machines.includes(m)) && !!(m.march || m.path)?.length);
      if (s) list.push(Object.assign(s, { rank: 4 }));
    }
    // A project's truck or a Bison on the road.
    for (const u of units) {
      if (!u.rig || !u.admitted || u.departure || !["march", "home", "quay", "exit"].includes(u.state) || !u.path?.length) continue;
      const s = passing("convoy", u.convoy != null ? "convoy " + u.convoy : "truck " + u.n.p.name + u.slot, u.m, [u, ...units.filter(o => o !== u && o.section && o.section === u.section)],
        u.cargo || u.freight ? "Container on the road" : u.recruit ? "Reinforcements on the road" : "Convoy on the road", u.path, cruise(u.mover), u.rig.length * u.m.scale.x, () => units.includes(u));
      if (s) list.push(Object.assign(s, { rank: 2 }));
    }
    for (const [, h] of harvesters._fleet()) {
      if (!h.m?.g.visible || h.recall || h.paused || (h.leg !== "out" && h.leg !== "back")) continue;
      const path = (h.leg === "back" ? h.back : h.path).slice(h.i);
      const s = passing("convoy", "bison " + h.p.name, h.m.g, [h], h.cargo ? "Bison brings compute home" : "Bison on a supply run", path, cruise(h.mover), 2.6, () => !!h.m?.g.visible);
      if (s) list.push(Object.assign(s, { rank: 2 }));
    }
    // The crew that cuts up a wreck, at a base or in a build queue, and its crane.
    const crews = [recovery.unit?.team && !recovery.unit.gone && !recovery.unit.turned && { team: recovery.unit.team, body: recovery.unit.u.m, owner: recovery.unit.u },
      ...[...recovery.tows?.values() || []].map(j => ({ team: j.team, body: j.rig.root, owner: j.rig }))];
    for (const c of crews) {
      const item = c && c.team.item;
      if (!item || !["cut", "winch", "hoist"].includes(c.team.phase)) continue;
      const wreck = item.at, y = wreck.y, phase = c.team.phase, load = item.pick || item.bundles?.[0]?.position || wreck, mid = phase === "cut" ? wreck.clone() : v3(load.x, y, load.z).lerp(c.body.position, .4), owners = [c.owner, ...(phase === "cut" ? c.team.men : []), ...recovery.wrecks.filter(w => w.at.distanceTo(wreck) < .1), ...(item.wreck ? [item.wreck] : [])];
      const people = c.team.men.map(f => v3(f.x * BASE_SCALE, y, f.z * BASE_SCALE));
      list.push({ kind: "salvage", key: "salvage " + (phase === "cut" ? "cut" : "load"), rank: 3, owners, words: phase === "cut" ? "Recovery crew cuts up a wreck" : "Recovery crew loads a wreck",
        alive: () => c.team.item === item && !["mount", "stow", "idle"].includes(c.team.phase), aim: o => o.copy(mid).setY(y + (phase === "cut" ? .3 : .48)),
        // Side on: to the two men at a wreck, or to the truck and its load. So nothing of it hides the rest.
        plans: () => around({ centre: mid, face: (phase !== "cut" ? Math.atan2(c.body.position.x - load.x, c.body.position.z - load.z) : people.length > 1 ? Math.atan2(people[1].x - people[0].x, people[1].z - people[0].z) : 0) + Math.PI / 2, points: phase === "cut" ? [chest(wreck, .22), ...people.map(p => chest(p, .3))]
            : [.12, .4, .7].map(h => chest(load, h)).concat(chest(c.body.position, .6)), turns: [...arc(-.6, .6, 9), ...arc(Math.PI - .6, Math.PI + .6, 9)],
          distances: phase === "cut" ? [1.7, 2, 2.4, 2.8] : [2, 2.4, 2.9, 3.5], heights: [.24, .36, .5], fov: 38, seconds: phase === "cut" ? 5 : 7, push: .03, spare: .3 }) });
    }
    // A piece that a finished build put on the belt, until the crane has set it down.
    for (const line of conveyors.lines) {
      const job = line.job;
      if (!job || job.leg !== "belt" || job.z > 1) continue;
      const world3 = (x, h, z) => { const a = line.g.rotation.y; return v3(line.g.position.x + x * Math.cos(a) + z * Math.sin(a), line.g.position.y + h, line.g.position.z - x * Math.sin(a) + z * Math.cos(a)); };
      const middle = world3(0, .62, 1.9);
      list.push({ kind: "output", key: "output " + line.key, rank: 3, owners: [line], again: 300, loose: true,   // posts and the crane pass in front of the piece
         words: (job.good ? "Finished build · " : "Failed build · ") + line.title,
        alive: () => line.job === job, aim: o => o.copy(world3(0, .55, .9)).lerp(world3(job.x, job.y, Math.max(.9, job.z)), .7),
        plans: () => around({ centre: middle, face: line.g.rotation.y, points: [world3(0, .55, .75), world3(0, .55, 1.7), world3(0, 1, 1.8), world3(-.3, 1, 2.8), world3(0, .3, 3)], lean: .6, turns: arc(-1.2, 0, 13),   // the scrap skip stands on the other side
          distances: [2.4, 2.9, 3.5, 4.2],
          heights: [.45, .7, 1], fov: 38, seconds: 8, push: .03, spare: .35 }) });
    }
    // A scout drone that takes off or comes home, from beside the pad.
    for (const d of skywatch.drones) {
      const up = d.state === "climb" && d.at.y < d.home + 1.5, down = d.state === "land" && d.at.y > d.home + 2.4;
      if (!up && !down) continue;
      const foot = v3(d.pad.x, d.home, d.pad.z);
      list.push({ kind: "drone", key: "drone " + (up ? "up" : "down"), rank: 2, owners: [d], again: 240, words: up ? "Scout drone takes off" : "Scout drone comes home",
        alive: () => skywatch.drones.includes(d) && (up ? d.state === "climb" || d.state === "out" : d.state === "land" || d.state === "idle" && d.spin > .1), aim: o => o.copy(d.at),
        plans: () => around({ centre: foot, points: [chest(foot, .1), chest(foot, 1.5), chest(foot, 3.5)], turns: arc(-Math.PI, Math.PI, 25).slice(1), distances: [3, 3.7, 4.5, 5.5], heights: [.3, .45], fov: 40,
          seconds: 7, push: 0, spare: .7 }) });
    }
    // People off duty round the fire, on an evening their readings call quiet.
    for (const c of evening.camps) {
      const men = c.people.filter(f => f.state === "at" && f.down >= 1), round = men.filter(f => SPOTS[f.slot].fire);
      if (c.burn < 1 || round.length < 2) continue;
      const at = f => v3(c.at.x + f.x * BASE_SCALE, c.at.y, c.at.z + f.z * BASE_SCALE), fire = v3(c.fire[0], c.at.y, c.fire[1]);
      list.push({ kind: "evening", key: "evening " + c.zone, rank: 1, owners: round, again: 600, lit: true,   // by its own fire
         words: "Quiet evening · " + zones[c.zone].label,
        alive: () => c.burn > .5 && round.every(f => c.people.includes(f) && f.state === "at"), aim: o => o.copy(fire).setY(fire.y + .24),
        plans: () => around({ centre: fire, points: round.flatMap(f => [chest(at(f), .16), chest(at(f), .24)]), turns: arc(-1.4, 1.4, 21), distances: [1.1, 1.4, 1.8, 2.3], heights: [.24, .34, .5],
          fov: 36, seconds: 8, push: .04, spare: .12 }) });
    }
    const now = clock;
    return list.filter(s => !(now - (seen.get(s.key) ?? -Infinity) < (s.again || SHOT.again))).sort((a, b) => b.rank - a.rank);
  }

  // Still scenery for a quiet board: from here, looking there. Words say where, never that something happens.
  const VIEWS = [
    ["Front line", [-46, .42, -8], [-52, .3, -14], 40], ["Front line", [-47.6, .5, -21.5], [-50.5, .35, -12], 38],
    ["River bridge", [-2.6, .45, -.4], [6, .75, -2.2], 38],
  ];
  const stills = () => VIEWS.map(([where, from, to, fov], i) => ({ kind: "still", key: "still " + i, rank: 0, owners: [], words: where, alive: () => true,
    aim: o => o.set(...to), plans: () => [0, .5, -.5, 1, -1].flatMap(dx => [0, .6, -.6].map(dz => ({
      pos: v3(from[0] + dx, 0, from[2] + dz), height: from[1], fov, seconds: 7, spare: 1.5, sight: [[v3(...to), 0], [v3(...to), 1]],
      push: v3(to[0] - from[0], 0, to[2] - from[2]).normalize().multiplyScalar(.045), score: -Math.abs(dx) - Math.abs(dz) }))) }))
    .filter(s => !(clock - (seen.get(s.key) ?? -Infinity) < SHOT.again * 3)).sort((a, b) => (seen.get(a.key) ?? -1) - (seen.get(b.key) ?? -1));

  // --- running a shot ---
  const quat = new THREE.Quaternion(), wish = v3();
  let yaw = 0, pitch = 0, hiddenFor = 0;
  function angles(from, to) {
    const x = to.x - from.x, y = to.y - from.y, z = to.z - from.z;
    return [Math.atan2(-x, -z), Math.atan2(y, Math.hypot(x, z))];
  }
  function start(s, c, manual = false) {
    shot = { subject: s, plan: c, t: 0, frames: 0, time: 0, manual, seconds: c.seconds, from: c.pos.clone(), a: random() * 6, b: random() * 6 };
    seen.set(s.key, clock);
    if (seen.size > 64) seen.delete(seen.keys().next().value);
    field.gather();
    lens.fov = c.fov; field.fit(aspect()); lens.updateProjectionMatrix();
    s.aim(wish); [yaw, pitch] = angles(c.pos, wish);
    pitch += LIFT;
    hiddenFor = 0; jolt = 0; cut = true;
    words.textContent = s.words; tag.hidden = false; el.classList.add("wr-lens");
    pose(0);
  }
  function pose(dt) {
    const { subject: s, plan: c } = shot;
    lens.position.copy(shot.from).addScaledVector(c.push, shot.t);
    s.aim(wish);
    const [y, p] = angles(lens.position, wish);
    // Ease towards the subject, never faster than a steady hand.
    const k = 1 - Math.exp(-3.2 * dt), most = PAN * dt;
    yaw += THREE.MathUtils.clamp(wrap(y - yaw) * k, -most, most);
    pitch += THREE.MathUtils.clamp((p + LIFT - pitch) * k, -most, most);
    jolt = Math.max(0, jolt - dt * 1.6);
    const t = shot.t, shake = jolt * .012;
    const sway = .0032 * Math.sin(t * .83 + shot.a) + .0016 * Math.sin(t * 2.07 + shot.b) + shake * Math.sin(t * 31);
    const nod = .0026 * Math.sin(t * .71 + shot.b) + .0014 * Math.sin(t * 1.83 + shot.a) + shake * Math.sin(t * 37 + 1);
    lens.quaternion.setFromAxisAngle(UP, yaw + sway).multiply(quat.setFromAxisAngle(at.set(1, 0, 0), pitch + nod));
    lens.updateMatrixWorld();
    lens.getWorldDirection(at);
    target.copy(lens.position).addScaledVector(at, Math.min(4, lens.position.distanceTo(wish)));
  }
  function stop(now = false, why = "interrupted") {
    if (!shot) return;
    last = why;
    const { frames, time, manual, subject } = shot;
    shot = null; tag.hidden = true; cut = true; el.classList.remove("wr-lens");
    ready = clock + (now ? SHOT.story : subject.rank ? SHOT.gap : SHOT.gap * 1.5);
    // Twice in a row clearly slower than the map view on this device: no more close-ups.
    if (time > 2 && !manual) {
      const rate = frames / time;
      slow = rate < 12 || pace && rate < .7 * pace ? slow + 1 : 0;
      if (slow > 1) off = true;
    }
  }
  function lost(dt) {
    const { subject: s, plan: c } = shot;
    if (!s.alive()) return "over";
    movers();
    if (touched(lens.position, s, .3)) return "too close";     // before anything can reach the lens
    s.aim(wish);
    if (c.pass) {
      // It has gone by and is leaving the picture.
      const past = (wish.x - lens.position.x) * c.pass.fx + (wish.z - lens.position.z) * c.pass.fz;
      const [y] = angles(lens.position, wish), half = Math.atan(Math.tan(lens.fov * Math.PI / 360) * lens.aspect);
      if (past > -.2 && Math.abs(wrap(y - yaw)) > half * .8) return "passed";
    }
    // Traffic may pass in front of scenery. A subject must stay in sight.
    if (s.loose) return "";
    hiddenFor = s.rank && screened(lens.position, wish, s) || wall(lens.position, wish, c.spare) ? hiddenFor + dt : 0;
    return hiddenFor > .3 ? "hidden" : "";
  }
  function seek(list, manual = false) { plan = { list, manual, s: null, tries: null, i: 0 }; }
  function search() {
    for (let n = 0; n < STEP; n++) {
      if (!plan.tries) {
        plan.s = plan.list.shift();
        if (!plan.s) { plan = null; last = "no place"; ready = Math.max(ready, clock + 3); return; }
        plan.tries = plan.s.plans().sort((a, b) => b.score - a.score); plan.i = 0;
        // The middle of what matters: the subject and the places tried.
        if (plan.s.middle) centre.copy(plan.s.middle);
        else {
          centre.set(0, 0, 0);
          for (const c of plan.tries) centre.add(c.pos);
          centre.divideScalar(Math.max(1, plan.tries.length)).add(plan.s.aim(wish) || wish).multiplyScalar(.5);
        }
        plan.fresh = !plan.s.moving;
        survey(centre);
      }
      if (!lines.step()) return;
      if (!plan.fresh) { plan.fresh = true; plan.tries = plan.s.plans().sort((a, b) => b.score - a.score); }
      if (!plan.s.alive()) { plan.s = plan.tries = null; continue; }
      const c = plan.tries[plan.i++];
      if (!c) { plan.tries = null; continue; }
      const why = fault(c, plan.s);
      faults[plan.s.kind + " " + why] = (faults[plan.s.kind + " " + why] || 0) + 1;
      if (!why) {
        const { s, manual } = plan;
        plan = null;
        return start(s, c, manual);
      }
    }
  }
  function update(dt, sun) {
    clock += dt;
    // Real time between pictures: dt has a ceiling.
    const now = performance.now(), gone = Math.min(2, (now - tickAt) / 1000);
    tickAt = now;
    if (!shot && gone > 0) pace = pace ? pace + (1 / gone - pace) * .02 : 1 / gone;
    if (off && !shot && !plan) return;
    if (sun) { const d = Math.hypot(sun.x, sun.z) || 1; sunX = sun.x / d; sunZ = sun.z / d; }
    if (shot) {
      const news = busy(shot.subject, shot.manual);
      if (news) return stop(true, news);
      shot.t += dt; shot.time += gone; shot.frames++;
      const why = shot.t >= shot.seconds ? "done" : lost(dt);
      if (why) return stop(false, why);
      pose(dt);
      return;
    }
    if (plan) {
      const next = plan.s || plan.list[0], news = next && busy(next, plan.manual);
      if (news) {
        faults[next.kind + " busy: " + news] = (faults[next.kind + " busy: " + news] || 0) + 1;
        // Another subject may still be allowed.
        if (plan.s) plan.s = plan.tries = null; else plan.list.shift();
        if (!plan.list.length) { plan = null; last = news; ready = Math.max(ready, clock + 2); }
        return;
      }
      movers();
      return search();
    }
    if (!on || clock < ready || (turn = (turn + dt)) < .5) return;
    turn = 0;
    const list = live().filter(s => !busy(s));
    if (list.length) return seek(list);
    if (quiet() && clock > ready + SHOT.still - SHOT.gap) seek(stills());
  }
  return { update, stills, live,
    get active() { return !!shot; }, get shot() { return shot; }, get target() { return target; }, get planning() { return !!plan; },
    get zoom() { return 4; }, get cut() { const c = cut; cut = false; return c; }, get lens() { return lens; }, get off() { return off; }, get idle() { const s = stills()[0]; return (s ? busy(s) || (quiet() ? "free" : "not quiet") : "all seen") + (clock < ready ? " waits" : ""); }, get last() { return last; }, get clock() { return clock; },
    // News, an alert or the owner's hand: the screen goes back at once.
    interrupt() { plan = null; ready = Math.max(ready, clock + SHOT.story); stop(true); },
    jolt(k) { jolt = Math.min(1, jolt + k); },
    show(kind) {
      if (shot) return stop();
      const list = [...live(), ...stills()].filter(s => !kind || s.kind === kind || s.key === kind);
      if (list.length) seek(list, true);
      return list.length;
    },
    // For the checks and pictures: a fixed view of anything.
    place(pos, to, fov = 36) {
      const s = { kind: "place", key: "place", owners: [], words: "Test", alive: () => true, aim: o => o.set(...to) };
      start(s, { pos: v3(...pos), push: v3(), fov, seconds: 1e9, spare: 1e9 }, true);
    },
    survey, lines, keep, movers, fault, faults, start, boxes: () => boxes.slice(0, used) };
}
