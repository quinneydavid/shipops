// The commander's table. When a project needs its owner, a staff officer
// carries a red dispatch case from the hall to an empty chair and waits there.
// Once every reading that raised the question says it is settled, the officer
// salutes and takes the case back in. No reading moves nobody.
import * as THREE from "/static/vendor/three.module.min.js";
import { loginCut } from "/static/js/fielddesk.js";
import { agentShift, baseOffline } from "/static/js/operations.js";
import { AISLE, clearAir, createFootmen, face, flush, FLOOR, instances, play, walk } from "/static/js/footmen.js";

// Left of the crew, in front of the dispatch console. Lot coordinates.
export const TABLE = { x: -2.95, z: 2.28 };
const SIZE = .82, CASES = 3, DROP = 20 / 24, LIMIT = 96;
const STEPS = 5;                     // waypoints from the door to the table
const known = n => Number.isSafeInteger(n) && n >= 0;

// Each source is a count, zero for settled, or null without a reading.
// Several can describe one request, so they are never added together.
function sources(p) {
  const login = loginCut(p) ? 1 : p.login === "ok" || p.login === "renew_soon" ? 0 : null;
  return [known(p.prs_waiting) ? p.prs_waiting : null,
    (p.dispatches || []).filter(d => d.state === "waiting-owner").length,
    known(p.needs_count) ? p.needs_count : null,
    // No session can wait at a base that is known to be switched off.
    baseOffline(p) ? 0 : agentShift(p)?.waiting ?? null, login];
}
export function decide(p, raised) {
  const now = sources(p);
  let most = 0;
  now.forEach((v, i) => {
    if (v > 0) { raised.add(i); most = Math.max(most, v); }
    else if (v === 0) raised.delete(i);
  });
  return most ? Math.min(CASES, most) : raised.size ? null : 0;
}

export function createOfficers(scene, models, { low, doors }) {
  const kit = models.fieldtable?.scene;
  const men = createFootmen(scene, models.officer, { name: "Staff officer", size: SIZE, low, limit: 32, load: "ToolKit",
    clips: ["idle", "walk", "set", "watch", "salute"] });
  const posts = new Map(), figures = [];
  if (!kit || !men) return { sync() {}, update() {}, posts, figures, focus: null };
  const part = (name, limit) => {
    const o = kit.getObjectByName(name);
    return instances(scene, o.geometry, o.material, limit, "Command table", !low);
  };
  const tables = part("Table", LIMIT), cases = part("Case", 32 * CASES), lamps = part("Lamp", LIMIT);
  // The lamp keeps its colour at night. Only its own instance colour changes.
  lamps.material = new THREE.MeshBasicMaterial({ toneMapped: false });
  lamps.castShadow = false;
  const LIT = new THREE.Color(0xffa31a), DARK = new THREE.Color(0x1b1712);
  let clock = 0;

  const outward = n => {
    const d = doors.exit(n);
    return [[d.x, AISLE], [-1.98, AISLE], [-2.27, 1.62], [-2.27, 2.16], [TABLE.x, TABLE.z]];
  };
  const inward = n => {
    const d = doors.exit(n);
    return [...outward(n).slice(0, -1).reverse(), [d.x, d.inside]];
  };
  function enlist(post) {
    const d = doors.exit(post.n);
    const f = { n: post.n, x: d.x, y: FLOOR, z: d.inside, yaw: 0, t: 0, clip: "idle", once: false, path: [], loaded: false };
    figures.push(f);
    return f;
  }
  function depart(post, loaded) {
    post.man ??= enlist(post);
    post.man.loaded = loaded;
    post.man.path = outward(post.n);
    post.state = "bring";
  }
  // Turn round on the same path. Nobody cuts across the crew's stations.
  function recall(post) {
    const out = outward(post.n), left = post.man.path.length;
    post.man.path = [...out.slice(0, out.length - left).reverse(), [doors.exit(post.n).x, doors.exit(post.n).inside]];
    post.state = "home";
  }
  function dismiss(post) {
    if (!post.man) return;
    doors.yields(post.man);
    figures.splice(figures.indexOf(post.man), 1);
    post.man = null;
  }

  function sync(nodes) {
    for (const [name, post] of posts) if (!nodes.has(name)) { dismiss(post); posts.delete(name); }
    for (const [name, n] of nodes) {
      let post = posts.get(name);
      const first = !post;
      if (first) posts.set(name, post = { n, raised: new Set(), want: 0, placed: 0, state: "away", man: null, open: false, shot: 0 });
      post.n = n;
      if (post.man) post.man.n = n;
      const want = decide(n.p, post.raised);
      post.open = want > 0;
      if (want === null) continue;
      // The page can open on a question that is hours old. The officer is
      // already at the table, and nobody walks for it.
      if (first && want) {
        const man = post.man = enlist(post);
        man.x = TABLE.x; man.z = TABLE.z;
        post.placed = want;
        post.state = "wait";
        man.t = (posts.size * 1.7) % 5;
      }
      if (want > post.want && !first) post.shot = 14;
      if (!want) post.shot = 0;
      post.want = want;
    }
  }

  function step(post, dt) {
    const f = post.man, { want } = post;
    if (post.shot > 0) post.shot -= dt;
    if (!f) {
      if (want > post.placed) depart(post, true);
      return;
    }
    f.t += dt;
    if (post.state === "bring") {
      if (!want && f.loaded) { recall(post); return; }
      if (!doors.pass(f) || doors.hold(f) < 1 && f.path.length === STEPS) { play(f, "idle"); return; }
      play(f, "walk");
      if (!walk(f, dt)) return;
      doors.yields(f);
      if (f.loaded) { post.state = "set"; play(f, "set", true); }
      else post.state = "wait";
    } else if (post.state === "set" || post.state === "collect") {
      face(f, 0, dt);
      // The case changes hands at the bottom of the swing.
      if (f.t >= DROP && f.loaded === (post.state === "set")) {
        f.loaded = !f.loaded;
        post.placed = f.loaded ? Math.min(want, post.placed) : Math.max(1, want);
      }
      if (f.t < men.seconds("set")) return;
      if (post.state === "set") post.state = "wait";
      else { f.path = inward(post.n); post.state = "home"; }
      play(f, "idle");
    } else if (post.state === "wait") {
      face(f, 0, dt);
      if (want < post.placed) {
        // Settled in full: salute first. One of several: just collect it.
        if (!want && f.clip !== "salute") play(f, "salute", true);
        if (want || f.t >= men.seconds("salute")) { post.state = "collect"; play(f, "set", true); }
      } else if (want > post.placed) {
        f.path = inward(post.n);
        post.state = "home";
      } else if (f.clip === "watch" ? f.t >= men.seconds("watch") : f.clip !== "idle" || f.t >= 5) {
        play(f, f.clip === "idle" && post.open ? "watch" : "idle", f.clip === "idle" && post.open);
      }
    } else if (post.state === "home") {
      if (!doors.pass(f)) { play(f, "idle"); return; }
      doors.hold(f);
      play(f, "walk");
      if (!walk(f, dt)) return;
      if (want > post.placed) depart(post, true);
      else if (post.placed) depart(post, false);
      else { dismiss(post); post.state = "away"; }
    }
  }

  const matrix = new THREE.Matrix4(), at = new THREE.Vector3(), size = new THREE.Vector3(), turn = new THREE.Quaternion();
  function furnish() {
    let count = 0, stood = 0;
    for (const post of posts.values()) {
      if (count === LIMIT) break;
      const g = post.n.g, s = g.scale.x, unit = men.height * s;
      at.set(TABLE.x, FLOOR, TABLE.z).multiplyScalar(s).add(g.position);
      matrix.compose(at, turn, size.setScalar(unit));
      tables.setMatrixAt(count, matrix);
      lamps.setMatrixAt(count, matrix);
      lamps.setColorAt(count++, post.open && post.placed && clock % 1.6 < 1.1 ? LIT : DARK);
      for (let i = 0; i < post.placed && stood < cases.instanceMatrix.count; i++) {
        // On the map sheet, .76 m up, where the officer lets go.
        matrix.compose(shift(post, .24 - i * .2, .77, .56), turn, size);
        cases.setMatrixAt(stood++, matrix);
      }
    }
    flush(tables, count); flush(lamps, count); flush(cases, stood);
    if (count) lamps.instanceColor.needsUpdate = true;
  }
  function shift(post, x, y, z) {
    const g = post.n.g, k = men.height;
    return at.set(TABLE.x + x * k, FLOOR + y * k, TABLE.z + z * k).multiplyScalar(g.scale.x).add(g.position);
  }
  const focus = { at: new THREE.Vector3(), zoom: 3 };
  return { sync, posts, figures,
    update(dt) {
      clock += dt;
      for (const post of posts.values()) step(post, dt);
      clearAir(figures);
      men.draw(figures);
      furnish();
    },
    // A new question gets one short shot, from the hall to the table.
    get focus() {
      for (const post of posts.values()) if (post.shot > 0 && post.man) {
        focus.zoom = Math.max(1.7, 3 * post.n.g.scale.x);
        focus.at.copy(shift(post, .6, .6, .2));
        return focus;
      }
      return null;
    } };
}
