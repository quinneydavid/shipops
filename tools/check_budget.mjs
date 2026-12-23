// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --budget [--table]
import assert from "node:assert/strict";

const size = o => (o.geometry.index || o.geometry.attributes.position).count / 3 * (o.isInstancedMesh ? o.count : 1);

// Everything the camera draws, and what the sun's shadow map draws besides.
export function measure(T, room, scene, models, detail = false) {
  const {cam} = room;
  const source = new Map();
  if (detail) for (const [key, m] of Object.entries(models)) m.scene?.traverse(o => { if (o.isMesh && !source.has(o.geometry)) source.set(o.geometry, key); });
  room.traffic?.(cam); room.queues.draw(cam); room.slim?.survey(); room.slim?.update(cam.top);
  cam.updateMatrixWorld(); scene.updateMatrixWorld();
  const view = new T.Frustum().setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
  const sun = scene.children.find(o => o.isDirectionalLight), eye = sun.shadow.camera;
  sun.updateMatrixWorld(); sun.target.updateMatrixWorld(); sun.shadow.updateMatrices(sun);
  const light = new T.Frustum().setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(eye.projectionMatrix, eye.matrixWorldInverse));
  const out = {total: 0, calls: 0, shadow: 0, shadowCalls: 0, rows: new Map()};
  scene.traverseVisible(o => {
    if (!o.isMesh) return;
    const n = size(o), draws = Array.isArray(o.material) ? o.geometry.groups.length : 1;
    const seen = o.layers.test(cam.layers) && (!o.frustumCulled || view.intersectsObject(o));
    const cast = o.castShadow && o.layers.test(cam.layers) && (!o.frustumCulled || light.intersectsObject(o));
    if (seen) { out.total += n; out.calls += draws; }
    if (cast) { out.shadow += n; out.shadowCalls += draws; }
    if (!detail || (!seen && !cast)) return;
    const names = [];
    for (let p = o; p && p !== scene; p = p.parent) if (p.name) names.unshift(p.name);
    const key = `${source.get(o.geometry) || "-"} : ${names.slice(0, 2).join("/")} ${o.material.name || ""}`;
    const row = out.rows.get(key) || {n: 0, calls: 0, shadow: 0, count: 0};
    if (seen) { row.n += n; row.calls += draws; row.count += o.isInstancedMesh ? o.count : 1; }
    if (cast) row.shadow += n;
    out.rows.set(key, row);
  });
  out.total = Math.round(out.total); out.shadow = Math.round(out.shadow);
  return out;
}

// The most the TV may have to draw: an evening with everybody out, full lifts,
// scouts up and long queues, and then an outage with every kind of attack at once.
// A new feature that shows more belongs in this scene.
const LIMIT = 300000, USUAL = 270000;
export function checkBudget(T, game, room, projects, scene, tv, relay, advance) {
  const {slim, evening, conveyors, skywatch, queues, raiders, assaults, nodes, frontline} = room;
  if (!tv) { assert.equal(slim, null); console.log("Only the TV draws the lighter shapes."); return; }
  let now = Date.now() + 1000, id = 0, health = {cluster: true, nas: true}, roster = projects, waiting = 0, age = 0;
  Date.now = () => now;
  globalThis.__shipopsPreview = false;
  const passed = {apple: 40, windows: 12, linux: 300}, day = Math.floor(now / 864e5) * 86400;
  const table = process.argv.includes("--table"), models = globalThis.assets;
  const calm = projects.map(p => ({...p, stage: "Live", state: "active", power: "ON", parked: false, percent: 100, busyness: "idle",
    pipeline: {live: "passed"}, ci: "passing", agents: 8, agents_waiting: 8, login: "ok", login_alert: false, pressure: "normal"}));
  function post(events = []) {
    const line = from => Array.from({length: waiting}, (_, i) => from + i), none = {passed_total: 0, failed_total: 0};
    const row = {slots: 2, busy: 2, warm: 0, starting: 0, units: [], ...none};
    game.update(roster.map(p => ({...p, probe_at: now / 1000})), events.map(e => ({id: "budget-" + (++id), at: now / 1000, ...e})),
      {health, gpu_free: 100, gpu_valid_until: now / 1000 + 900}, now,
      ["apple", "windows"].map(kind => ({kind, running: [1, 2], queued: waiting, passed_total: passed[kind], failed_total: 0})),
      {pools: [{id: 0, platform: "macos", ...row, waiting: line(1000)}, {id: 1, platform: "windows", ...row, waiting: line(2000)},
        {id: 2, platform: "linux", max: 10, online: 4, busy: 4, queued: waiting, units: [], waiting: [], passed_total: passed.linux, failed_total: 0}],
        league: {start: day, rows: []}});
  }
  const step = (ms = 50) => { now += ms; age += ms; advance(ms); if (age > 10000) { age = 0; post(); } };
  const wait = (seconds, test) => { for (let i = 0; i < seconds * 20; i++) { if (test?.()) return true; step(); } return !test; };
  const send = events => { age = 0; post(events); if (relay) step(4000); step(); };
  const report = (name, m) => {
    console.log(name.padEnd(32), "triangles", m.total, "calls", m.calls, "shadow", m.shadow, "calls", m.shadowCalls);
    if (table) for (const [k, r] of [...m.rows].sort((a, b) => b[1].n - a[1].n).slice(0, 90))
      console.log("   ", String(Math.round(r.n)).padStart(7), String(r.calls).padStart(4), "x" + String(r.count).padEnd(5), "shadow", String(Math.round(r.shadow)).padStart(6), k);
  };
  const look = (x = 0, z = 0, zoom = 30) => { room.observe(x, 0, z, zoom, 0); return measure(T, room, scene, models, table); };
  const people = () => evening.camps.reduce((n, c) => n + c.people.length + !!c.medic + !!c.mechanic, 0);

  room.speed(4);
  game.setView({hour: 15}); send(); wait(8);
  const usual = look(); report("overview, sample board, day", usual);

  roster = calm; waiting = 60; send();
  for (let i = 0; i < 8 && !conveyors.lines.every(l => l.stack >= 5); i++) {
    for (const key in passed) passed[key] += i ? 1 : 5;
    send(); wait(30, () => conveyors.lines.every(l => !l.job && !l.waiting.length));
  }
  assert.ok(conveyors.lines.every(l => l.stack >= 5), "the lifts are not full: " + conveyors.lines.map(l => l.stack));
  game.setView({hour: 20});
  send(roster.flatMap(p => ["harvest", "image", "export", "deploy"].map(type => ({type, project: p.name, amount: 10, tag: "v1"}))));
  assert.ok(wait(120, () => people() >= 16 && queues.trucks.length > 140 && skywatch.drones.every(d => d.state === "patrol")),
    `the evening is not full: ${people()} people, ${queues.trucks.length} trucks, ${skywatch.drones.filter(d => d.state === "patrol").length} scouts`);
  const full = look(); report("overview, full evening", full);

  // Everything goes wrong at once.
  let worst = full, when = "before the attack", most = 0;
  const views = [["overview", 0, 0, 30], ["west", frontline.view.x, frontline.view.z, 22], ["just closer", 0, 0, 16.4], ["queues", 33, -40, 30]];
  for (const n of nodes.values()) views.push([n.p.name, n.g.position.x, n.g.position.z, 15]);
  const top = new Map();
  health = {cluster: false, nas: false};
  roster = calm.map(p => ({...p, ci: "failing", pressure: "critical", login: "renew_soon", busyness: "overloaded", load: 9}));
  send([{type: "health-failed", system: "cluster"}, {type: "health-failed", system: "nas"},
    ...roster.flatMap(p => ["ci-fail", "tokens-critical", "login-expiring", "scan-blocked"].map(type => ({type, project: p.name})))]);
  room.speed(1);
  for (let i = 0; i < 300; i++) {
    wait(.5);
    most = Math.max(most, raiders.length + assaults.count);
    for (const [name, x, z, zoom] of i % 10 ? views.slice(0, 1) : views) {
      const m = look(x, z, zoom);
      if (!(top.get(name)?.total > m.total)) top.set(name, m);
      if (name === "overview" && m.total > worst.total) { worst = m; when = `${raiders.length} machines at the bases, ${assaults.count} gathering, ${people()} people out`; }
    }
  }
  assert.ok(most >= 8, "a weak attack: " + most);
  report("overview, worst moment", worst); console.log("  ", when);
  for (const [name, m] of top) if (name !== "overview") report("  worst at " + name, {...m, rows: new Map()});

  // Lighter shapes are for the wide views only. Close by, every shape is its own again.
  look(); assert.ok(slim.wide);
  const changed = [...slim.shapes];
  assert.ok(changed.length > 100 && changed.every(([g, s]) => g.index === s.far.index && s.far.index.count < s.near.index?.count || !s.near.index));
  // No point leaves its shape, and a shape keeps its size.
  const box = new T.Box3(), was = new T.Box3(), a = new T.Vector3();
  for (const [g, s] of changed) {
    if (g.userData.plant) continue;
    was.setFromBufferAttribute(s.near.position); box.makeEmpty();
    if (s.ground) continue;
    for (let i = 0; i < s.far.index.count; i++) box.expandByPoint(a.fromBufferAttribute(s.far.position, s.far.index.getX(i)));
    assert.ok(was.containsBox(box) && box.min.distanceTo(was.min) < s.reach * 3 && box.max.distanceTo(was.max) < s.reach * 3, "a shape lost a piece");
  }
  look(0, 0, 10); assert.ok(!slim.wide && changed.every(([g, s]) => g.index === s.near.index && g.attributes.position === s.near.position));

  // The camera near the ground gets the full shapes from its first picture on, with the map view still wide.
  const {closeups} = room, whole = () => !slim.wide && [...slim.shapes].every(([g, s]) => !s || g.index === s.near.index && g.attributes.position === s.near.position);
  look(); advance(50); assert.ok(slim.wide);
  closeups.place([-13, .9, -1.2], [-15.5, .4, -5.5], 40); advance(50);
  assert.ok(closeups.active && whole(), "a close-up with light shapes");
  for (let i = 0; i < 200 && closeups.active; i++) { advance(50); assert.ok(!closeups.active || whole(), "a close-up with light shapes"); }

  assert.ok(usual.total <= USUAL, "the usual overview costs " + usual.total);
  assert.ok(full.total < LIMIT && worst.total < LIMIT, "the worst overview costs " + worst.total);
  for (const [name, m] of top) assert.ok(m.total < LIMIT, `the view at ${name} costs ${m.total}`);
  if (table) console.log(changed.length, "lighter shapes");
}
