// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --conveyor
import assert from "node:assert/strict";

// A measured result puts one piece on the belt. Nothing else moves it, and no
// piece passes through the belt, the crane, the stack, a road or a queue.
export function checkConveyor(T, game, room, { SITES, SIZE, STACK, BURST, conveyorDistance, resultsOf }, { yardDistance, serviceDistance }, zones, tv, relay, advance) {
  const { conveyors, world } = room, { lines } = conveyors, by = key => lines.find(l => l.key === key);
  const DAY = 86400;
  globalThis.__shipopsPreview = false;                      // a real feed, which can stall
  let now = Date.now() + 1000, day = Math.floor(now / 1000 / DAY) * DAY, age = 0, most = 0;
  Date.now = () => now;
  const totals = { apple: [40, 5], windows: [12, 3], linux: [300, 20] };
  let hide = null;
  const row = ([passed_total, failed_total], key) => key === hide ? {} : { passed_total, failed_total };
  function post() {
    game.update([], [], {}, now, ["apple", "windows"].map(kind => ({ kind, running: [], queued: 0, ...row(totals[kind], kind) })),
      { pools: [{ platform: "linux", busy: 0, idle: 1, ...row(totals.linux, "linux") }], league: { start: day, rows: [] } });
  }
  assert.equal(lines.length, 3);
  assert.deepEqual(SITES.map(s => s.key), ["macos", "windows", "linux"]);

  // --- where they stand ---------------------------------------------------------------------------------------------
  globalThis.mounted.updateMatrixWorld(true);
  const solid = [];
  for (const [name, list] of [["armoury", room.armoury.picks], ["ruin", room.ruins.picks]])
    for (const o of list) solid.push([name, new T.Box3().setFromObject(o, true)]);
  const p = new T.Vector3(), boxes = [];
  for (const line of lines) {
    line.g.updateMatrixWorld(true);
    boxes.push(new T.Box3().setFromPoints([[-SIZE.half, 0], [SIZE.half, SIZE.length]].map(([x, z]) => line.g.localToWorld(new T.Vector3(x, 0, z)))));
    for (let x = -SIZE.half; x <= SIZE.half + .01; x += SIZE.half / 4) for (let z = .1; z <= SIZE.length; z += .25) {
      line.g.localToWorld(p.set(x, 0, z));
      const where = `${line.key} line at ${p.x.toFixed(1)},${p.z.toFixed(1)} `;
      assert.ok(conveyorDistance(p.x, p.z) < .01, where + "outside its own ground");
      assert.ok(Math.abs(world.heightAt(p.x, p.z) + .12) < .012, where + "on uneven ground " + world.heightAt(p.x, p.z));
      assert.ok(yardDistance(p.x, p.z) > .1, where + "in a truck bay");
      assert.ok(serviceDistance(p.x, p.z) > .1, where + "in the way of the queue");
      for (const [rx, rz, w, d] of world.chart.roads) assert.ok(Math.max(Math.abs(p.x - rx) - w / 2, Math.abs(p.z - rz) - d / 2) > .5, where + "on a road");
      for (const [key, q] of Object.entries(zones)) assert.ok(Math.max(Math.abs(p.x - q.x) - q.w / 2, Math.abs(p.z - q.z) - q.d / 2) > .5, where + "at the foot of " + key);
      assert.ok(Math.hypot(p.x - room.ramp.home.x, p.z - room.ramp.home.z) > 2.4, where + "over the recruits' lift");
      for (const [name, b] of solid) assert.ok(p.x < b.min.x || p.x > b.max.x || p.z < b.min.z || p.z > b.max.z, where + "in the " + name);
    }
    // Everything drawn stays inside that ground, and the tunnel meets its wall.
    const all = new T.Box3();
    line.g.traverse(o => { if (o.isMesh && !o.isInstancedMesh && o.parent.visible) all.union(new T.Box3().setFromObject(o, true)); });
    line.g.worldToLocal(p.copy(all.min)); const a = p.clone(); line.g.worldToLocal(p.copy(all.max));
    assert.ok(Math.max(Math.abs(a.x), Math.abs(p.x)) < SIZE.half + .01, line.key + " wider than its ground");
    assert.ok(Math.max(a.z, p.z) < SIZE.length + .01, line.key + " longer than its ground");
    assert.ok(all.min.y < -.115 && all.min.y > -.16, line.key + " floats or is buried: " + all.min.y);
    const ray = new T.Raycaster(line.g.localToWorld(new T.Vector3(0, .6, 5)), new T.Vector3(0, 0, -1).transformDirection(line.g.matrixWorld));
    ray.camera = room.cam;
    const hall = line.key === "linux" ? room.barracks.picks : room.workshops.picks;
    const wall = ray.intersectObjects(hall, true).find(h => h.object.isMesh && !h.object.isSprite);
    const gap = wall.distance - 5;
    assert.ok(gap > -.05 && gap < .3, `${line.key} tunnel does not meet its wall: ${gap.toFixed(3)}`);
  }
  for (const a of boxes) for (const b of boxes) assert.ok(a === b || !a.intersectsBox(b), "two lines overlap");
  const inst = new T.Matrix4();
  globalThis.mounted.traverse(o => {
    if (!o.isInstancedMesh || !o.instanceColor || o.userData.queue || !o.visible) return;
    for (let i = 0; i < o.count; i++) {
      o.getMatrixAt(i, inst); p.setFromMatrixPosition(inst);
      assert.ok(conveyorDistance(p.x, p.z) > .15, "scenery on a line at " + p.toArray());
    }
  });

  // --- every frame --------------------------------------------------------------------------------------------------
  const PIECE = .3, HALF = .18, before = new Map(lines.map(l => [l, l.belt]));
  function inspect() {
    for (const line of lines) {
      assert.ok(line.stack <= STACK && line.waiting.length <= BURST, "limit passed");
      most = Math.max(most, line.stack);
      const moved = line.belt !== before.get(line);
      assert.ok(!moved || line.job, line.key + " belt ran empty");
      before.set(line, line.belt);
      const [good, bad] = line.batches;
      assert.equal(good[0].count, line.stack + (line.job?.good ? 1 : 0));
      assert.equal(bad[0].count, (line.job && !line.job.good ? 1 : 0) + (line.sinking ? 1 : 0));
      if (!line.job) { assert.equal(line.lamp.emissiveIntensity > 0, !!line.lift); continue; }
      const j = line.job;
      assert.ok(!line.lift, "a piece came out while the lift was away");
      if (j.z < .7) assert.ok(line.open === 1 || j.z - HALF < .5, "a piece went through the closed door");
      if (j.z > .35 && j.z < .65) assert.ok(line.open > .95, "door on a piece");
      if (Math.abs(j.x) < .3 && j.z < 2.06 + HALF) assert.ok(j.y > .399, "a piece sank into the belt");
      // Clear of everything that already stands on the lift, and of the posts.
      if (j.leg === "carry" && j.y < .06 + 2 * PIECE - .001) good[0].getMatrixAt(0, inst);
      for (let i = 0; i < line.stack; i++) {
        good[0].getMatrixAt(i, inst); p.setFromMatrixPosition(inst);
        const own = j.good && i === line.stack;
        assert.ok(own || Math.abs(p.x - j.x) > 2 * HALF - .005 || Math.abs(p.z - j.z) > 2 * HALF - .005 || Math.abs(p.y - j.y) > PIECE - .005, "two pieces in one place");
      }
      assert.ok(Math.abs(j.x) + HALF < 1.16, "a piece hit a post");
      if (j.leg === "carry") assert.ok(Math.abs(line.x - j.x) + Math.abs(line.z - j.z) + Math.abs(line.y - PIECE - j.y) < 1e-6, "a piece left the grab");
      assert.ok(line.y + .14 < 1.45 - .01, "grab in the crane");
    }
  }
  function step(ms = 50) { now += ms; age += ms; advance(ms); inspect(); if (age >= 10000) { age = 0; post(); } }
  function poll() { age = 0; now += 1; post(); if (relay) step(4000); step(50); }
  const wait = seconds => { for (let i = 0; i < seconds * 20; i++) step(); };
  function until(test, reason, seconds = 200) { for (let i = 0; i < seconds * 20; i++) { if (test()) return i / 20; step(); } assert.fail(reason); }
  const still = reason => lines.forEach(l => assert.ok(!l.job && !l.waiting.length && !l.sinking && !l.lift, reason + ": " + l.key));
  const idle = () => lines.every(l => !l.job && !l.waiting.length && !l.sinking && !l.lift && l.y === 1.17 && l.x === 0);
  const add = (kind, passed, failed = 0) => { totals[kind] = [totals[kind][0] + passed, totals[kind][1] + failed]; };

  // Opening the page replays nothing, however much was built before.
  poll(); wait(5);
  still("opening the page replayed a result");
  assert.ok(lines.every(l => !l.stack && !l.scrap && !l.rig.heap.visible), "the page opened with old pieces");
  poll(); wait(1); still("the same totals moved a line");

  // One of each. The right piece from the right hall, onto the lift or into the skip.
  add("apple", 1); poll();
  assert.ok(by("macos").job?.good && !by("windows").job && !by("linux").job, "wrong line");
  const seconds = until(() => by("macos").stack === 1, "a good piece was never stacked");
  assert.ok(seconds > 4 && seconds < 20, "a piece takes " + seconds + " s");
  wait(3);
  add("windows", 0, 1); poll();
  assert.ok(by("windows").job && !by("windows").job.good);
  assert.equal(by("windows").lamp.emissive.getHex(), 0xff2a12, "a failure shows no red lamp");
  until(() => by("windows").scrapped === 1, "a failed piece never reached the skip");
  until(() => !by("windows").sinking, "a scorched piece never settled");
  wait(3);
  assert.ok(by("windows").rig.heap.visible && by("windows").scrap === 1 && !by("windows").stack);
  add("linux", 1); poll(); until(() => by("linux").stack === 1, "no Linux piece");
  const shapes = new Set(lines.flatMap(l => l.batches.map(b => b[0].geometry.uuid)));
  assert.equal(shapes.size, 6, "two pieces share a shape");

  // A missing total, a restart of the counters and a gap in the readings are no results.
  until(idle, "lines never rested");
  hide = "linux"; add("linux", 2); poll(); wait(2); still("a missing total built something");
  assert.equal(resultsOf("linux", null, [], [{ platform: "linux", passed_total: 4 }]), null);
  assert.equal(resultsOf("macos", "apple", [{ kind: "apple", passed_total: 4, failed_total: 0 }, { kind: "apple" }], []), null);
  assert.equal(resultsOf("windows", "windows", [{ kind: "windows", passed_total: -1, failed_total: 0 }], []), null);
  wait(45); hide = null; poll(); wait(2); still("results from before a long gap were replayed");
  totals.linux = [1, 0]; poll(); wait(2); still("a restarted counter built something");
  // The feed itself stalls. The picture holds, and the first reading after it is a new start.
  add("apple", 3);
  now += 60000; advance(60000); poll(); wait(2); still("results from before a stall were replayed");

  // A burst takes turns, up to the limit. Both kinds show.
  const mac = by("macos"), out = mac.out, scrapped = mac.scrapped;
  add("apple", 40, 2); poll();
  assert.ok(mac.waiting.length + (mac.job ? 1 : 0) <= BURST);
  until(idle, "the burst never ended", 200);
  assert.equal(mac.out - out + mac.scrapped - scrapped, BURST);
  assert.equal(mac.scrapped - scrapped, 2, "failures were lost in the burst");

  // The stack has one largest size. A full lift goes down before the next piece comes.
  add("apple", 6); poll(); until(idle, "stuck");
  let sank = false;
  add("apple", 5); poll();
  until(() => { if (mac.lift) { sank = true; assert.equal(mac.lift.leg === "down" ? mac.stack : STACK, STACK, "lift left early"); } return idle(); }, "stuck at the full stack", 300);
  assert.ok(sank, "the full stack never left");
  assert.equal(most, STACK);
  assert.ok(mac.stack > 0 && mac.stack < STACK);
  assert.equal(mac.scrap, 2, "the lift emptied the skip");

  // A new day clears the ground. The league table's day decides, not this clock.
  const kept = by("linux").stack, held = mac.stack;
  assert.ok(kept === 1);
  poll(); wait(3); assert.equal(mac.stack, held);
  day += DAY; poll();
  assert.ok(mac.lift && by("linux").lift, "a new day left the stack");
  until(() => idle() && lines.every(l => !l.stack && !l.scrap && !l.rig.heap.visible), "the new day never cleared the lines");
  // The scrap stays inside the skip, however full.
  for (const line of lines) {
    const heap = line.rig.heap, box = new T.Box3(), v = new T.Vector3();
    heap.traverse(o => { if (o.isMesh) for (let i = 0; i < o.geometry.attributes.position.count; i++) box.expandByPoint(v.fromBufferAttribute(o.geometry.attributes.position, i)); });
    assert.ok(Math.max(-box.min.x, box.max.x) < .2 && Math.max(-box.min.z, box.max.z) < .275, line.key + " scrap through the side of the skip");
  }
  day -= DAY; add("linux", 1); poll(); until(() => by("linux").stack === 1, "no piece after the new day");
  wait(3); assert.equal(by("linux").stack, 1, "an older day cleared the stack");

  let triangles = 0, draws = 0;
  for (const line of lines) line.g.traverseVisible(m => {
    if (!m.isMesh) return;
    triangles += (m.geometry.index?.count ?? m.geometry.attributes.position.count) / 3 * (m.count ?? 1); draws++;
  });
  let full = triangles;
  for (const line of lines) for (const m of line.batches[0]) full += (STACK - line.stack) * m.geometry.index.count / 3;
  if (tv) assert.ok(full < 9000, "conveyors over budget: " + full);
  console.log(`Conveyors: one piece in ${seconds.toFixed(1)} s, at most ${most} stacked. ${Math.round(full)} triangles with every lift full, ${draws} draws.`);
}
