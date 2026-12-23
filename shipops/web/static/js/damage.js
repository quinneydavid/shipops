// Damage that lasts as long as its cause. Three readings mark a hall: failed
// CI, a failed live check and an overload attack. A hole burns only while its
// reading is still bad. An expired reading leaves the hole cold. A good one
// sends an engineer to close it, and nothing stays behind.
import * as THREE from "/static/vendor/three.module.min.js";
import { confirmedLive } from "/static/js/fielddesk.js";
import { baseOffline } from "/static/js/operations.js";
import { AISLE, BODY_Z, clearAir, createFootmen, face, FLOOR, flush, instances, LANE, plain, play, walk } from "/static/js/footmen.js";

const LIMIT = 256, WORK = 5, CLOSE = 1.4, PATIENCE = 25, OVERDUE = 75;
// true = bad, false = good, null = no answer. Neither a running check nor a
// missing reading repairs a wall.
const causes = {
  ci: p => p.ci === "failing" ? true : p.ci === "passing" ? false : null,
  live: p => p.pipeline?.live === "failed" ? true : confirmedLive(p) ? false : null,
  load: p => baseOffline(p) ? false : p.busyness === "overloaded" ? true : p.busyness ? false : null,
};
// Where each design takes a hit: metres from the hall centre, height and size.
// The overload lands on the right-hand wall, which is where the machines aim.
const SPOTS = {
  Hydro: { ci: [2.06, 2.5, .44], live: [-5, 2.95, .62], load: [3.2, 1.9, .95] },
  Command: { ci: [-4.36, 1.75, .9], live: [4.36, 1.75, 1], load: [2.9, 1.7, .9] },
  Archive: { ci: [-2.91, 2.75, .62], live: [5.83, 2.75, .64], load: [3, 2.2, 1.1] },
  Hangar: { ci: [-5.47, 1.35, .72], live: [5.47, 1.35, .8], load: [2.6, 1.6, .9] },
  Observatory: { ci: [1.18, 1.65, .85], live: [4.89, 1.75, 1.05], load: [2.9, 1.9, 1] },
};
const SIDE = Math.PI / 2;

export function createDamage(scene, models, { low, doors, puff, explode, gates, contact }) {
  const kit = models.damage?.scene, sites = new Map(), figures = [], spots = new Map();
  const men = createFootmen(scene, models.worker, { name: "Repair crew", size: .875, low, limit: 32, clips: ["idle", "walk", "work"] });
  const meshes = {};
  if (kit) for (const name of ["Soot", "Scorch", "Breach", "Ember", "Rubble"]) {
    const o = kit.getObjectByName(name), flat = name === "Soot" || name === "Scorch";
    const material = flat ? new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false,
      polygonOffset: name === "Scorch", polygonOffsetFactor: -2 }) :
      name === "Ember" ? new THREE.MeshBasicMaterial({ color: 0xff5a14, toneMapped: false }) : o.material;
    meshes[name] = instances(scene, o.geometry, material, LIMIT, "Damage", !flat && name !== "Ember" && !low);
  }

  // Lay each hole on the outermost surface it covers, on the design in use.
  const ray = new THREE.Raycaster();
  function spot(n, cause) {
    const key = n.role.model + cause;
    if (!spots.has(key)) {
      const [along, y, size] = SPOTS[n.role.model][cause], side = cause === "load", hall = plain(models, n.role.model);
      const from = new THREE.Vector3(), dir = new THREE.Vector3(side ? -1 : 0, 0, side ? 0 : -1);
      let out = 0;
      for (const [u, v] of [[0, 0], [-.6, 0], [.6, 0], [0, -.5], [0, .5]]) {
        from.set(side ? 12 : along + u * size, y + v * size, side ? along + u * size : 12);
        ray.set(from, dir);
        const hit = ray.intersectObject(hall, true)[0];
        if (hit) out = Math.max(out, side ? hit.point.x : hit.point.z);
      }
      spots.set(key, { x: side ? out : along, y, z: side ? along : out, size, side });
    }
    return spots.get(key);
  }

  function sync(nodes) {
    for (const [name, site] of sites) if (!nodes.has(name)) {
      for (const cause in site.marks) release(site.marks[cause]);
      sites.delete(name);
    }
    for (const [name, n] of nodes) {
      let site = sites.get(name);
      const first = !site;
      if (first) sites.set(name, site = { n, marks: {} });
      site.n = n;
      for (const cause in causes) {
        const bad = causes[cause](n.p), mark = site.marks[cause];
        if (mark?.man) mark.man.n = n;
        if (cause === "ci" && bad !== null) bad ? gates[n.zone]?.mark(name) : gates[n.zone]?.clear(name);
        if (mark) mark.burning = bad === true && !baseOffline(n.p);
        if (bad && !mark) {
          // An old failure is already on the wall when the page opens.
          // An assault marks the wall once a machine has reached the base.
          site.marks[cause] = { cause, burning: !baseOffline(n.p), left: 1, smoke: Math.random(), repair: 0,
            waiting: cause === "load" && !first, fresh: !first };
        } else if (bad && mark.repair) {
          mark.repair = 0;
          mark.left = 1;
          sendHome(mark);
        } else if (bad === false && mark && !mark.repair) {
          if (mark.waiting) delete site.marks[cause];
          else mark.repair = .001;
        }
      }
    }
  }
  function leave(f) {
    doors.yields(f);
    figures.splice(figures.indexOf(f), 1);
  }
  function release(mark) {
    if (mark.man) leave(mark.man);
    mark.man = null;
  }
  const laneOf = n => n.building ? LANE : AISLE;
  // The engineer leaves alone, so the wall can be marked again meanwhile.
  function sendHome(mark) {
    const f = mark.man;
    mark.man = null;
    if (!f) return;
    const d = doors.exit(f.n), lane = laneOf(f.n);
    if (Math.abs(f.z - d.inside) < .02) { leave(f); return; }   // not out of the door yet
    f.path = [...(f.x > 2.05 ? [[2.33, f.z], [2.33, lane]] : [[f.x, lane]]), [d.x, lane], [d.x, d.inside]];
    f.home = true;
  }

  const point = new THREE.Vector3();
  function place(n, x, y, z) { return point.set(x, y, z).multiplyScalar(n.g.scale.x).add(n.g.position); }
  function wall(n, at, lift = 0) {
    const s = n.body.scale;
    return place(n, at.x * s.x, FLOOR + (at.y + lift) * s.y, BODY_Z + at.z * s.z);
  }
  // The scorched ground is on the open apron, clear of the slab and its stripe.
  const mess = (n, at) => at.side ? [2.42, .92] : [at.x * n.body.scale.x, 1.29];

  function repair(site, mark, at, dt) {
    const n = site.n;
    mark.repair += dt;
    // A repair always ends, even if nobody can reach the wall.
    if (!men || mark.repair > OVERDUE || figures.length >= men.limit && !mark.man) { mark.left -= dt / CLOSE; return; }
    if (!mark.man) {
      // Nobody walks out under fire. The machines leave on the same reading.
      if (contact(n) && mark.repair < PATIENCE) return;
      const d = doors.exit(n), s = n.body.scale.x;
      if (!doors.free(n)) return;
      const side = at.side && !n.building, lane = laneOf(n);
      const goal = side ? [2.17, BODY_Z + at.z * s - .13] : [at.side ? 1.9 : at.x * s, LANE];
      mark.man = { n, x: d.x, y: FLOOR, z: d.inside, yaw: 0, t: 0, clip: "idle", once: false, work: 0,
        turn: at.side ? -SIDE : Math.PI, path: [[d.x, lane], ...(side ? [[2.33, lane], [2.33, goal[1]]] : [[goal[0], lane]]), goal] };
      mark.steps = mark.man.path.length;
      figures.push(mark.man);
    }
    const f = mark.man;
    if (f.path.length) {
      if (!doors.pass(f) || doors.hold(f) < 1 && f.path.length === mark.steps) { play(f, "idle"); return; }
      play(f, "walk");
      // Scaffold posts leave one track. Keep it until the work is done.
      if (walk(f, dt) && !n.building) doors.yields(f);
      return;
    }
    face(f, f.turn, dt);
    play(f, "work");
    f.work += dt;
    if (Math.random() < dt * 3 && f.work < WORK) puff(wall(n, at, -.4), 0xfff0a0, .12, .15);
    if (f.work > WORK - CLOSE) mark.left = Math.max(0, (WORK - f.work) / CLOSE);
  }

  const matrix = new THREE.Matrix4(), size = new THREE.Vector3(), turn = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0);
  const counts = {};
  function put(name, at, yaw, k) {
    if (!meshes[name] || counts[name] === LIMIT) return;
    turn.setFromAxisAngle(up, yaw);
    meshes[name].setMatrixAt(counts[name]++, matrix.compose(at, turn, typeof k === "number" ? size.setScalar(k) : k));
  }
  let clock = 0;
  function update(dt) {
    clock += dt;
    for (const name in meshes) counts[name] = 0;
    for (const site of sites.values()) {
      const n = site.n, s = n.g.scale.x;
      for (const cause in site.marks) {
        const mark = site.marks[cause], at = spot(n, cause);
        if (mark.waiting) {
          if (!contact(n, true)) continue;
          mark.waiting = false;
        }
        if (mark.fresh) {
          mark.fresh = false;
          if (mark.burning) explode(wall(n, at).clone(), .45);
        }
        if (mark.repair) {
          repair(site, mark, at, dt);
          if (mark.left <= 0) { sendHome(mark); delete site.marks[cause]; continue; }
        }
        const yaw = at.side ? SIDE : 0, left = mark.left;
        const [x, z] = mess(n, at);
        put("Scorch", place(n, x, .076, z), yaw, .27 * s * left);
        // A hall under construction has no finished wall. Only the ground shows it.
        if (n.frame) continue;
        const k = at.size * n.body.scale.x * s * left;
        put("Soot", wall(n, at), yaw, k);
        put("Breach", wall(n, at), yaw, k);
        const foot = { x: at.x + (at.side ? .24 : 0), y: .24, z: at.z + (at.side ? 0 : .24) };
        put("Rubble", wall(n, foot), yaw, n.body.scale.x * s * .8 * left);
        if (!mark.burning || mark.repair) continue;
        put("Ember", wall(n, at), yaw, k * (.93 + .07 * Math.sin(clock * 9 + x * 5)));
        if ((mark.smoke -= dt) <= 0) {
          mark.smoke = .4 + Math.random() * .4;
          const p = wall(n, at, .3 * at.size);
          at.side ? p.x += .12 * s : p.z += .12 * s;
          puff(p, 0x1d1917, .55 * s + .15, .8);
        }
      }
    }
    for (let i = figures.length - 1; i >= 0; i--) {
      const f = figures[i];
      f.t += dt;
      if (!f.home) continue;
      if (!f.n.g.parent) { leave(f); continue; }
      if (!doors.pass(f)) { play(f, "idle"); continue; }
      doors.hold(f);
      play(f, "walk");
      if (walk(f, dt)) leave(f);
    }
    for (const name in meshes) flush(meshes[name], counts[name]);
    clearAir(figures);
    men?.draw(figures);
  }
  return { sync, update, sites, figures };
}
