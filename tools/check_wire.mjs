// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --wire
import assert from "node:assert/strict";

// The outer fence follows counts from the lab's own security products. It has
// no attacker without a reading, and a serious alert is told once per window.
export function checkWire(T, game, room, W, zones, mounted, caption, relay, advance) {
  const { wire, world } = room, { figures } = wire;
  globalThis.__shipopsPreview = false;
  let now = Date.now() + 1000, age = 0, security = {};
  Date.now = () => now;
  const site = { name: "Core", runs_on: "core", power: "ON", state: "active", busyness: "idle", ci: "passing", login: "ok" };
  const send = () => { game.update([{ ...site, probe_at: now / 1000 }], [], { security }, now); age = 0; };
  const row = (count, ended = now / 1000 - 130) => ({ count, ended, valid_until: ended + 600 });
  function run(seconds, each) {
    for (let i = 0; i < seconds * 20; i++) {
      now += 50; age += 50; advance(50);
      if (age > 10000) send();
      for (const f of figures) if (f.state !== "home") {
        assert.ok(Math.abs(f.at.y - world.terrainAt(f.at.x, f.at.z)) < 1e-6, "a machine floats");
        if (f.kind !== "alerts") assert.ok(f.at.x < W.WIRE.x - .3, "a machine without an alert is through the fence");
      }
      each?.();
    }
  }
  const at = (kind, ...states) => figures.filter(f => f.kind === kind && (!states.length ? f.state !== "home" : states.includes(f.state))).length;

  // --- the counts, without a scene
  assert.deepEqual([0, 1, 9, 10, 99, 100, 5000].map(n => W.crowd(n, 4)), [0, 1, 1, 2, 2, 3, 4]);
  assert.deepEqual([-1, 1.5, null, undefined, "7"].map(n => W.crowd(n, 4)), [0, 0, 0, 0, 0]);
  assert.deepEqual(W.readings({ fence: { count: 3, valid_until: 10 }, probes: { count: "3", valid_until: 99 }, other: { count: 1, valid_until: 99 } }, 10), {});
  assert.equal(W.wording({ alerts: { count: 1 }, probes: { count: 0 }, fence: { count: 1200 } }), "1 serious alert · 1,200 blocks");

  // --- the ground
  assert.ok(wire.ready, "missing models");
  const R = W.GROUND;
  for (const [x, z, w, d] of world.chart.roads) assert.ok(Math.max(R.x0 - x - w/2, x - w/2 - R.x1, R.z0 - z - d/2, z - d/2 - R.z1) > .3, "the fence stands on a road");
  for (const q of Object.values(zones)) assert.ok(Math.max(q.x - q.w/2 - R.x1, q.z - q.d/2 - R.z1, R.z0 - q.z - q.d/2) > 1, "the fence stands at a base");
  for (const p of world.front) assert.ok(W.wireDistance(p.x, p.z) > p.r, `${p.kind} at the fence`);
  const own = new Set(), spot = new T.Matrix4(), pos = new T.Vector3(), box = new T.Box3();
  wire.g.traverse(o => own.add(o));
  mounted.updateMatrixWorld(true);
  const found = new Set();
  mounted.traverse(o => {
    if (own.has(o) || !o.isMesh || o.name === "Squad") return;
    if (o.isInstancedMesh) for (let i = 0; i < o.count; i++) {
      o.getMatrixAt(i, spot); pos.setFromMatrixPosition(spot).applyMatrix4(o.matrixWorld);
      if (W.wireDistance(pos.x, pos.z) < 0 && pos.y > -5) found.add((o.name || "instance") + " " + pos.toArray().map(v => v.toFixed(1)));
    } else {
      box.setFromObject(o);
      if (box.max.x - box.min.x < 20 && box.max.z - box.min.z < 20 && box.max.x > R.x0 && box.min.x < R.x1 && box.max.z > R.z0 && box.min.z < R.z1)
        found.add((o.name || o.parent?.name || "mesh") + " " + box.min.toArray().map(v => v.toFixed(1)) + " to " + box.max.toArray().map(v => v.toFixed(1)));
    }
  });
  assert.deepEqual([...found].slice(0, 12), [], "something stands at the fence");

  // --- no reading: nobody comes, nobody shoots
  send(); run(20);
  assert.equal(at("fence") + at("probes") + at("alerts") + wire.shots, 0);

  // --- zero is a quiet window, and one that ran out is no reading
  security = { fence: row(0), probes: row(0), alerts: row(0) }; send(); run(10);
  assert.equal(at("fence") + at("probes") + at("alerts") + wire.shots, 0);

  // --- blocks bring machines to the wire, and only there
  security = { fence: row(40) }; send();
  assert.ok(relay || wire.cue > 0, "the camera misses the first attack");
  run(75);
  assert.equal(at("fence"), 2); assert.equal(at("probes") + at("alerts"), 0);
  assert.ok(wire.shots > 5, "nobody fires");
  const before = wire.breaches;

  // --- refused logins: one machine at the lock, and it stays outside
  security = { fence: row(0), probes: row(4) }; send(); run(75);
  assert.equal(at("fence", "fight", "lock"), 0, "a fight without blocks"); assert.equal(at("probes"), 1);
  assert.equal(wire.open, 0, "the gate opened for a refused login");

  // --- a serious alert opens the gate for one machine, once per window
  security = { alerts: row(3) }; send(); run(5);          // the relay shows a poll four seconds late
  assert.equal(wire.breaches, before + 1); assert.ok(wire.alarm);
  let opened = 0, inside = -Infinity;
  run(70, () => { opened = Math.max(opened, wire.open); if (figures.at(-1).state !== "home") inside = Math.max(inside, figures.at(-1).at.x); });
  assert.equal(opened, 1); assert.ok(Math.abs(inside - (W.WIRE.x + 1.05)) < .05, "the intruder got to " + inside);
  assert.equal(at("alerts"), 0, "the intruder still stands"); assert.equal(wire.open, 0);
  send(); run(20); assert.equal(wire.breaches, before + 1, "one window counted twice");
  security = { alerts: row(1) }; send(); run(5); assert.equal(wire.breaches, before + 2);

  // --- the reading ends without a new poll: everybody goes home
  security = { fence: row(500), probes: row(20), alerts: row(0) }; send(); run(75);
  assert.equal(at("fence"), 3); assert.equal(at("probes"), 2);
  security = {}; send(); run(60);
  assert.equal(at("fence") + at("probes") + at("alerts"), 0); assert.ok(!wire.alarm);
  const quiet = wire.shots; run(10); assert.equal(wire.shots, quiet);
  console.log("PASS outer fence: " + wire.breaches + " alerts, " + wire.shots + " shots");
}
