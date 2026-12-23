// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --queues
import assert from "node:assert/strict";

// Waiting build work lines up as trucks. They come and go off the map edge and
// through the doors only, and never touch each other, a road or a building.
export function checkQueues(T, game, room, { TRUCK, ROWS, along, yardDistance, serviceDistance }, zones, tv, relay, advance) {
  const { queues, world, ramp, barracks, workshops, cars, units } = room, { trucks, yards } = queues, [hall, works] = yards;
  globalThis.__shipopsPreview = false;                    // a real feed, which can stall
  let now = Date.now() + 1000, pools, builders, nearest = Infinity, moved = 0;
  Date.now = () => now;
  const lane = key => [...hall.lanes, ...works.lanes].find(l => l.key === key);
  const ids = key => lane(key).line.map(v => v.id);

  // Nothing solid stands in the way. Sample every path along the whole length.
  const solid = [];
  room.nodes.forEach(n => solid.push(["project base", new T.Box3().setFromObject(n.g, true)]));
  for (const site of [...room.armoury.picks, ...room.ruins.picks]) solid.push(["site", new T.Box3().setFromObject(site, true)]);
  const half = TRUCK.width / 2, long = TRUCK.length / 2;
  const corners = p => [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(([a, b]) => [
    p.x + b * long * Math.sin(p.yaw) + a * half * Math.cos(p.yaw), p.z + b * long * Math.cos(p.yaw) - a * half * Math.sin(p.yaw)]);
  for (const l of [...hall.lanes, ...works.lanes]) for (const path of [l.path, l.pass]) if (path) {
    let last = null;
    for (let s = 0; s < path.len; s += .1) {
      const p = along(path, s, {});
      if (last) {
        assert.ok(Math.hypot(p.x - last.x, p.z - last.z) < .101, "gap in a path");
        assert.ok(Math.abs(p.yaw - last.yaw) < .1, "a truck turns on the spot");
      }
      last = { ...p };
      for (const [x, z] of corners(p)) {
        for (const [key, q] of Object.entries(zones))
          assert.ok(Math.max(Math.abs(x - q.x) - q.w / 2, Math.abs(z - q.z) - q.d / 2) > .9, l.title + " path at the foot of " + key);
        for (const [rx, rz, w, d] of world.chart.roads)
          assert.ok(Math.max(Math.abs(x - rx) - w / 2, Math.abs(z - rz) - d / 2) > .5, l.title + " path on a road");
        assert.ok(Math.hypot(x - ramp.home.x, z - ramp.home.z) > 2.2, l.title + " path over the recruits' lift");
        for (const [name, b] of solid) assert.ok(x < b.min.x || x > b.max.x || z < b.min.z || z > b.max.z, l.title + " path through a " + name);
        if (Math.abs(z) < 99) assert.ok(world.heightAt(x, z) < -.115, "uneven ground under a truck at " + [x, z]);
      }
    }
  }
  for (const p of room.front.layout) assert.ok(serviceDistance(p.x, p.z) > p.r, p.kind + " stands on the way to the queue");
  // Trees, rocks and other scatter stay off the paths and the yards.
  const inst = new T.Matrix4(), at = new T.Vector3();
  let scattered = 0;
  globalThis.mounted.traverse(o => {
    if (!o.isInstancedMesh || !o.instanceColor || o.userData.queue || !o.visible) return;
    for (let i = 0; i < o.count; i++) {
      o.getMatrixAt(i, inst); at.setFromMatrixPosition(inst); scattered++;
      if (yardDistance(at.x, at.z) < .2) assert.fail("scenery in the yard at " + at.toArray());
      for (const l of [...hall.lanes, ...works.lanes]) {
        if (Math.abs(at.x - l.x) > 12 || at.z > 0) continue;
        for (let s = 0; s < l.path.len; s += .5) {
          const p = along(l.path, s, {});
          assert.ok(Math.hypot(p.x - at.x, p.z - at.z) > .6, "scenery on a service road at " + at.toArray().map(v => v.toFixed(1)));
        }
      }
    }
  });
  assert.ok(scattered > 500);

  const seen = new Map();
  function apart(a, b) {
    // Separating axes of two oriented boxes on the ground.
    const A = corners(a.pose), B = corners(b.pose);
    let gap = -Infinity;
    for (const yaw of [a.pose.yaw, b.pose.yaw]) for (const [ax, az] of [[Math.sin(yaw), Math.cos(yaw)], [Math.cos(yaw), -Math.sin(yaw)]]) {
      const pa = A.map(([x, z]) => x * ax + z * az), pb = B.map(([x, z]) => x * ax + z * az);
      gap = Math.max(gap, Math.min(...pa) - Math.max(...pb), Math.min(...pb) - Math.max(...pa));
    }
    return gap;
  }
  function inspect(ms, opening) {
    for (const [v, p] of seen) {
      if (!trucks.includes(v)) {
        assert.ok(v.path.len - p.s < .5 || v.burnt, "a truck vanished in view");
        seen.delete(v);
      }
    }
    for (const v of trucks) {
      const before = seen.get(v);
      if (!before) assert.ok(opening || v.pose.z < -98, "a truck popped in at " + v.pose.z);
      else {
        const d = Math.hypot(v.pose.x - before.x, v.pose.z - before.z);
        assert.ok(d <= 5 * ms / 1000 + 1e-6, "a truck jumped " + d);
        moved += d;
      }
      seen.set(v, { x: v.pose.x, z: v.pose.z, s: v.s });
      for (const u of trucks) if (u !== v) {
        const gap = Math.hypot(u.pose.x - v.pose.x, u.pose.z - v.pose.z) > 3 ? 1 : apart(u, v);
        nearest = Math.min(nearest, gap);
        assert.ok(gap > .04, `two trucks touch (${gap.toFixed(3)}) at ` + [v.pose.x, v.pose.z, v.own, u.pose.x, u.pose.z, u.own].join());
      }
      // The roller door is up before a bumper reaches it.
      const left = v.path.len - v.s;
      if (left < 1.5) assert.ok(v.lane.doors[v.door].open > .9, "a truck drove through a closed door");
    }
  }
  const post = (events = []) => { game.update([], events, {}, now, builders, { pools }); };
  let age = 0;
  function step(ms = 100, opening = false) {
    now += ms; age += ms; advance(ms); inspect(ms, opening);
    if (age > 20000) { age = 0; post(); }
  }
  function poll(next, jobs = builders, opening = false) {
    pools = next; builders = jobs; age = 0; now += 1; post();
    if (relay) step(4000, opening);
    step(50, opening);
  }
  const wait = seconds => { for (let i = 0; i < seconds * 10; i++) step(); };
  function until(test, reason, seconds = 200) {
    for (let i = 0; i < seconds * 10; i++) { if (test()) return; step(); }
    assert.fail(reason + " " + JSON.stringify(trucks.map(v => [v.lane.key, v.id, +v.s.toFixed(1), v.leaving, v.own, v.path === v.lane.pass]).filter((r, i, all) => all.some(q => q[0] === r[0] && q[3]))) + JSON.stringify([hall.shared, hall.clear, ...hall.lanes.map(l => [l.stop, l.doors.map(d => d.open)])]));
  }
  const vm = (platform, waiting, more = {}) => ({ id: 0, platform, slots: 2, busy: 2, warm: 0, starting: 0, units: [], waiting, ...more });
  const list = (...rows) => rows.map((r, id) => ({ ...r, id }));
  const arc = (queued, busy = 4) => ({ platform: "linux", max: 10, online: busy, busy, queued, units: [], waiting: [] });
  const jobs = (apple, windows) => [{ kind: "apple", running: [1], queued: apple }, { kind: "windows", running: [], queued: windows }];
  const settled = key => lane(key).line.every((v, i) => !v.leaving && Math.abs(v.s - lane(key).stop + i * TRUCK.pitch) < .1);

  // No reading shows no queue. The first reading shows it standing there.
  poll(undefined, []);
  assert.equal(trucks.length, 0);
  assert.ok(!hall.opened);
  poll(list(vm("macos", [7, 9, 12]), vm("windows", [3]), arc(34)), jobs(2, 0), true);
  room.observe(33, 0, -40, 45, 0); step(50); queues.draw(room.cam);
  assert.deepEqual(ids("macos"), [7, 9, 12]);
  assert.deepEqual(ids("windows"), [3], "queue at the wrong bay");
  assert.equal(lane("linux").line.length, ROWS.barracks);
  assert.ok(lane("linux").line.every(v => v.id === null), "a bare count was given an identity");
  assert.equal(lane("linux").total, 34);
  assert.equal(lane("apple").line.length, 2);
  assert.equal(lane("windows").sign.visible && lane("linux").sign.visible && lane("apple").sign.visible, true);
  assert.equal(works.lanes[1].line.length, 0);
  for (const key of ["macos", "windows", "linux", "apple"]) assert.ok(settled(key), "an old queue drove in");
  const tyres = queues.picks[queues.picks.length - 1];
  assert.equal(queues.pick(queues.picks[0], queues.shown.findIndex(v => v.id === 9)).title, "macOS · Request #9");
  assert.equal(queues.pick(tyres, tyres.count / queues.shown.length * (queues.shown.findIndex(v => v.id === 3) + 1) - 1).title, "Windows · Request #3");
  assert.match(queues.pick(queues.picks[0], queues.shown.findIndex(v => v.lane.key === "linux")).status, /1 of 34 · no request number/);
  assert.equal(queues.pick(queues.picks[0], queues.shown.findIndex(v => v.lane.key === "apple")), workshops.bays.apple);
  assert.ok(barracks.figures.every(f => f.state !== "waiting"), "a request is shown twice");

  // The same reading, in another order, moves nothing.
  const held = [...lane("macos").line], still = moved;
  poll(list(arc(34), vm("windows", [3]), vm("macos", [12, 7, 9])));
  wait(5);
  assert.deepEqual(lane("macos").line, held, "a request changed trucks");
  assert.equal(moved, still, "a repeated reading moved a truck");

  // The front request starts. Its truck enters and the rest close up.
  poll(list(vm("macos", [9, 12]), vm("windows", [3]), arc(34)));
  until(() => !trucks.includes(held[0]), "the front truck never entered");
  until(() => settled("macos"), "the line did not close up", 30);
  assert.deepEqual(lane("macos").line, held.slice(1));
  assert.ok(lane("macos").doors[0].open === 0 || (wait(2), lane("macos").doors[0].open === 0), "door left open");

  // A request from the middle passes the others without touching them.
  poll(list(vm("macos", [9, 12, 20, 21, 22]), vm("windows", [3]), arc(34)));
  until(() => ids("macos").length === 5 && settled("macos"), "new requests never arrived");
  assert.deepEqual(ids("macos"), [9, 12, 20, 21, 22]);
  const front = lane("macos").line[0], middle = lane("macos").line[2];
  poll(list(vm("macos", [9, 12, 21]), vm("windows", [3]), arc(34)));
  until(() => middle.own, "the middle truck never pulled out");
  until(() => ids("macos").length === 3 && settled("macos") && !trucks.includes(middle), "the line never recovered");
  assert.equal(lane("macos").line[0], front);
  assert.deepEqual(ids("macos"), [9, 12, 21]);

  // A long queue shows a full lane and the true total. The next one drives up.
  const many = Array.from({ length: 40 }, (_, i) => 100 + i);
  poll(list(vm("macos", [9, 12, 21]), vm("windows", [3, ...many], { waiting_total: 260 }), arc(31)), jobs(44, 3));
  until(() => ids("windows").length === ROWS.barracks && settled("windows") && settled("linux") && settled("windows"), "a long queue never filled");
  assert.equal(lane("windows").total, 260);
  assert.equal(lane("linux").total, 31);
  assert.equal(lane("linux").line.length, ROWS.barracks);
  until(() => lane("apple").line.length === ROWS.workshop && works.lanes[1].line.length === 3 && works.lanes.every(l => l.line.every(v => Math.abs(v.v) < .01)), "builder jobs never lined up");
  assert.equal(lane("apple").total, 44);

  // A request that starts while its truck is still on the road drives straight in.
  poll(list(vm("macos", [9, 12, 21, 40]), vm("windows", [3, ...many], { waiting_total: 260 }), arc(31)));
  until(() => ids("macos").includes(40), "no arrival");
  const late = trucks.find(v => v.id === 40);
  wait(3);
  poll(list(vm("macos", [9, 12, 21]), vm("windows", [3, ...many], { waiting_total: 260 }), arc(31)));
  until(() => !trucks.includes(late), "the late truck never entered");
  assert.deepEqual(ids("macos"), [9, 12, 21]);

  // Missing, failed or expired readings change nothing.
  const all = [...trucks], place = moved;
  poll([], []);
  poll(undefined, []);
  poll(list(vm("macos", [9, 12, 21]), vm("windows", [3, ...many], { waiting_total: 260 }), { platform: "linux", units: [], waiting: [] }), []);
  wait(4);
  assert.deepEqual(trucks, all, "a missing reading moved the queue");
  assert.ok(!lane("linux").sign.visible && !lane("apple").sign.visible && lane("macos").sign.visible, "a sign without a reading");
  for (let i = 0; i < 12; i++) { now += 5000; advance(5000); }
  assert.ok(game.stale);
  assert.deepEqual(trucks, all);
  assert.ok(hall.lanes.every(l => !l.sign.visible));
  inspect(60000);
  assert.equal(moved, place);

  // A cancelled job never reaches the door. A drone burns its truck, the wreck
  // goes and the line closes up. An old cancellation is not acted out.
  const gone = [77], booms = [], { fx } = queues;
  queues.fx = { puff() {}, explode: at => booms.push(at.clone()) };
  const off = (macos, more = {}) => list(vm("macos", macos, { cancelled: gone }), vm("windows", [3, ...many]), { ...arc(31), cancelled_total: 5, ...more });
  poll(off([9, 12, 21]), jobs(44, 3).map(b => ({ ...b, cancelled_total: 2 })));
  until(() => hall.lanes.every(l => settled(l.key)) && settled("apple") && settled("windows"), "no rest before the strike");
  assert.ok(trucks.every(v => !v.hit), "an old cancellation was acted out");
  const doomed = lane("macos").line.find(v => v.id === 12), last = lane("macos").line.find(v => v.id === 21), spotted = { ...doomed.pose };
  gone.push(12);
  poll(off([9, 21], { cancelled_total: 6, queued: 30 }), jobs(43, 3).map((b, i) => ({ ...b, cancelled_total: 3 - i })));
  assert.equal(trucks.filter(v => v.hit).length, 3, "a cancelled job was not struck");
  assert.equal(queues.pick(queues.picks[0], queues.shown.indexOf(doomed)).status, "Cancelled");
  until(() => queues.drones.some(d => d.prey === doomed && d.g.visible), "no drone came");
  let drop = Infinity;
  until(() => { const d = queues.drones.find(d => d.prey === doomed);
    if (d) { assert.ok(d.g.position.y <= drop + 1e-6, "the drone climbed"); drop = d.g.position.y; } return doomed.burnt; }, "the drone missed");
  assert.ok(drop < 1.2, "it blew up out of reach " + drop);
  assert.ok(booms.some(at => Math.hypot(at.x - spotted.x, at.z - spotted.z) < .1));
  assert.ok(last.s < lane("macos").stop - TRUCK.pitch * 1.9, "a truck drove into the wreck");
  until(() => ["macos", "linux", "apple"].every(settled), "the line never closed up", 400);   // the crew clears the wreck first (salvage.js)
  assert.deepEqual(ids("macos"), [9, 21]);
  assert.equal(booms.length, 3);
  assert.ok(queues.drones.every(d => !d.prey && !d.g.visible));
  // More drones than there are is a queue of its own. A started job just goes.
  gone.push(...many.slice(2, 12));
  poll(list(vm("macos", [21], { cancelled: gone }), vm("windows", [3, ...many.slice(0, 2), ...many.slice(12)], { cancelled: gone }), { ...arc(30), cancelled_total: 6 }), jobs(43, 3).map((b, i) => ({ ...b, cancelled_total: 3 - i })));
  assert.equal(trucks.filter(v => v.hit).length, 10);
  assert.ok(!trucks.find(v => v.id === 9).hit, "a started job was attacked");
  until(() => settled("windows") && settled("macos"), "ten strikes never ended", 400);
  assert.equal(booms.length, 13);
  queues.fx = fx;

  // Heavy churn in every lane at once, with random starts anywhere in line.
  let seed = 5, serial = 1000;
  const random = n => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) % n;
  const line = { macos: [21], windows: [3, ...many.slice(0, 2), ...many.slice(12)] };
  let linux = 30, a = 43, w = 3, lost = 6;
  const state = () => list(vm("macos", [...line.macos], { cancelled: gone }), vm("windows", [...line.windows], { cancelled: gone }), { ...arc(linux), cancelled_total: lost });
  poll(state(), jobs(a, w));
  for (let turn = 0; turn < 60; turn++) {
    for (const q of Object.values(line)) {
      for (let i = random(4); i--;) gone.push(...q.splice(random(q.length), 1).filter(() => !random(3)));
      for (let i = random(4); i--;) q.push(++serial);
    }
    if (linux && !random(3)) { linux--; lost++; }
    linux = Math.max(0, linux + random(7) - 3); a = Math.max(0, a + random(5) - 2); w = Math.max(0, w + random(5) - 2);
    poll(state(), jobs(a, w));
    wait(random(12));
  }
  const done = key => settled(key) && ids(key).length === Math.min(ROWS.barracks, line[key].length) && ids(key).every(id => line[key].includes(id));
  until(() => done("macos") && done("windows") && settled("linux") && lane("linux").line.length === Math.min(ROWS.barracks, linux) &&
    lane("apple").line.length === Math.min(ROWS.workshop, a) && works.lanes[1].line.length === Math.min(ROWS.workshop, w), "the queues never settled", 240);

  // Every lane full at once: 150 trucks, none touching, still cheap on TV.
  const fill = (key, from) => [...line[key], ...Array.from({ length: 60 }, (_, i) => from + i)];
  poll(list(vm("macos", fill("macos", 5000)), vm("windows", fill("windows", 6000)), arc(80)), jobs(70, 70));
  const every = [...hall.lanes, ...works.lanes];
  until(() => every.every(l => settled(l.key) && l.line.length === l.yard.rows), "the lanes never filled", 500);
  assert.equal(trucks.length, 3 * ROWS.barracks + 2 * ROWS.workshop);
  assert.ok(every.every(l => l.total > l.yard.rows && l.sign.visible));
  const count = cam => {
    queues.draw(cam); room.traffic?.(cam);
    cam.updateMatrixWorld(); globalThis.mounted.updateMatrixWorld();
    const frustum = new T.Frustum().setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    let total = 0, queue = 0;
    globalThis.mounted.traverseVisible(o => {
      if (!o.isMesh || (o.frustumCulled && !frustum.intersectsObject(o))) return;
      const n = (o.geometry.index || o.geometry.attributes.position).count / 3 * (o.isInstancedMesh ? o.count : 1);
      total += n; if (o.userData.queue) queue += n;
    });
    return { total: Math.round(total), queue, trucks: queues.shown.length };
  };
  const views = {};
  for (const [name, ...view] of [["overview", 0, 0, 0, 30, 0], ["yard", 33, 0, -40, 30, 0], ["widest", 0, 0, -20, 55, 0]]) {
    room.observe(...view);
    views[name] = count(room.cam);
    // The TV camera never goes beyond zoom 30. Only a hand on the wheel reaches the widest view.
    if (tv) assert.ok(views[name].total < (name === "widest" ? 330000 : 300000) && views[name].queue < 45000, name + " over budget " + JSON.stringify(views[name]));
  }
  console.log("Full lanes", JSON.stringify(views), queues.picks.length, "draws");

  // Everything starts. The yard empties through the doors.
  poll(list(vm("macos", []), vm("windows", []), arc(0)), jobs(0, 0));
  until(() => !trucks.length, "trucks left behind", 300);
  assert.ok(yards.every(y => y.lanes.every(l => !l.sign.visible && !l.line.length)));
  room.observe(33, 0, -14, 5, 0); queues.draw(room.cam);       // the close, round wheels
  let tris = 0;
  queues.root.traverseVisible(o => { if (o.isMesh && !o.isInstancedMesh) tris += o.geometry.index.count / 3; });
  const truck = queues.picks.reduce((n, m) => n + m.geometry.index.count / 3 * (m === tyres ? 6 : 1), 0);
  if (tv) assert.ok(tris < 3500 && truck < 500, `TV budget ${tris} + ${truck}`);
  console.log(`Queues lined up, closed up, passed and entered. Nearest trucks ${nearest.toFixed(2)}. Yard ${tris} triangles, ${truck} per truck.`);
}
