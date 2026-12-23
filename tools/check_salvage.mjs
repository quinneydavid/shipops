// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --salvage
import assert from "node:assert/strict";

// Wrecks lie beside the lane until a crew has come by road, cut them up and
// driven them away. A new attack sends the crew off. No wreck stays for ever.
export function checkSalvage(T, game, room, lib, mounted, tv, relay, advance) {
  const {recovery, raiders, units, world, damage, ramp, harvesters, queues, cars} = room;
  const {SALVAGE} = lib;
  let now = Date.now() + 1000, id = 0, roster = [], queue = {};
  Date.now = () => now;
  room.speed(4);
  assert.ok(recovery.ready && ramp);
  const step = (ms = 50) => { now += ms; advance(ms); };
  const post = (events = []) => game.update(roster, events.map(e => ({id: "salvage-" + (++id), at: now / 1000, ...e})), {health: {cluster: true, nas: true}}, now, queue.builders || [], queue.pools ? {pools: queue.pools} : {});
  function poll(projects, events) { roster = projects; post(events); step(relay ? 4000 : 50); }
  const box = o => { o.updateWorldMatrix(true, true); return new T.Box3().setFromObject(o, true); };
  const men = () => damage.figures.filter(f => f.n.p.name === "" ).map(f => ({f, x: f.n.g.position.x + f.x * .58, z: f.n.g.position.z + f.z * .58}));
  const truck = () => units.find(u => u.service);
  let closest = 9;
  function look() {
    const u = truck();
    if (u) {
      assert.ok(Math.abs(u.m.scale.x - .62) < 1e-6, "the recovery truck changed size");
      for (const o of units) if (o !== u && o.m.position.distanceTo(u.m.position) < 1.6)
        assert.ok(!box(o.m).intersectsBox(box(u.m)), "the recovery truck touched another vehicle");
      for (const c of cars) assert.ok(Math.abs(c.g.position.z - u.m.position.z) > .6 || Math.abs(c.g.position.x - u.m.position.x) > 1.15, "a patrol drove through the recovery truck " + JSON.stringify([c.g.position, u.m.position, u.state, u.admitted, u.junctions, u.path?.length]));
      for (const [, h] of harvesters._fleet()) if (h.m?.g.visible)
        assert.ok(h.m.g.position.distanceTo(u.m.position) > .9, "a Bison drove through the recovery truck");
      for (const R of raiders) assert.ok(R.r.position.distanceTo(u.m.position) > .9, "a machine stands in the recovery truck " + state() + JSON.stringify(R.r.position));
    }
    const crew = men();
    for (const m of crew) {
      if (u && m.f.path.length === 0) {
        const p = u.m.position, a = u.m.rotation.y, dx = m.x - p.x, dz = m.z - p.z, along = dx * Math.sin(a) + dz * Math.cos(a), across = dx * Math.cos(a) - dz * Math.sin(a);
        assert.ok(Math.abs(across) > .27 || Math.abs(along) > .7 || m.f.inside && Math.hypot(dx, dz) < .5, "somebody stands in the truck");
      }
      for (const o of crew) if (o !== m && !m.f.path.length && !o.f.path.length && m.f.wait <= 0 && o.f.wait <= 0) {
        const d = Math.hypot(m.x - o.x, m.z - o.z);
        closest = Math.min(closest, d);
        assert.ok(d > .15 || m.f.home || !u, "two people in one place " + d.toFixed(2));
      }
    }
    for (const w of recovery.wrecks) {
      const g = world.gates[w.zone];
      assert.ok(Math.abs(w.at.x - g.x) > 1.65, "a wreck lies in the lane");
      assert.ok(w.age < SALVAGE.stay + 60, "a wreck outlasted its limit");
      for (const o of recovery.wrecks) assert.ok(o === w || o.at.distanceTo(w.at) > .95, "two wrecks on one place");
      for (const o of units) if (o !== u) assert.ok(o.m.position.distanceTo(w.at) > .8, "a vehicle drove through a wreck");
    }
  }
  function run(seconds, test) {
    for (let i = 0; i < seconds * 5; i++) {
      if (i && i % 300 === 0) post();
      step(); look();
      if (test?.()) return true;
    }
    return !test;
  }
  const state = () => JSON.stringify({unit: recovery.unit && [recovery.unit.zone, recovery.unit.u.state, recovery.unit.team?.phase, recovery.unit.u.m.position.toArray().map(v => +v.toFixed(1)), recovery.unit.u.path?.length],
    wrecks: recovery.wrecks.map(w => [w.zone, +w.age.toFixed(), w.cut]), raiders: raiders.map(R => [R.n.zone, R.why, !!R.arrived, R.dying, R.limp?.length]), units: units.map(u => [u.n.p.name, u.state]), cars: cars.map(c => [+c.g.position.x.toFixed(1), c.g.position.z, +c.speed.toFixed(1), c.stop, c.passing, c.wait > 0])});
  const must = (seconds, test, reason) => assert.ok(run(seconds, test), reason + " " + state());

  const site = {stage: "Building", power: "ON", state: "active", busyness: "idle", percent: 95, provider: "local", ci: "passing"};
  const base = (name, runs_on, more) => ({...site, name, runs_on, ...more});
  const zones = {core: "core", edge: "edge", yard: "yard", lab: "vm-only"};
  const all = more => Object.entries(zones).map(([zone, on]) => base(zone, on, more?.[zone]));
  game.setView({hour: 15});
  poll(all());
  run(5);
  assert.equal(recovery.wrecks.length, 0);
  assert.equal(recovery.next(), null, "a crew without a wreck");

  // Fight one raid. `spare` machines are left alone.
  function raid(zone, kills) {
    poll(all({[zone]: {ci: "failing"}}), [{type: "ci-fail", project: zone}]);
    let hits = 0;
    const known = new Set();
    must(500, () => {
      for (const R of raiders) if (R.arrived && !R.hit && hits < kills) { R.hit = true; hits++; known.add(R); }
      for (const R of known) if (R.dying > 0 && R.fall) assert.ok(R.r.position.distanceTo(R.fall) < .4, "it fell short of its place");
      return hits === kills && ![...known].some(R => raiders.includes(R));
    }, "the raid on " + zone + " never ended");
  }

  // The picture must show them: a gate in a near wall hides its left side.
  for (const zone of ["core", "edge"]) assert.equal(recovery.ground(zone).side, 1, zone + " hides its wrecks");
  let budget = 0;
  for (const zone of Object.keys(zones)) {
    const old = raiders.length;
    raid(zone, 2);
    const lying = recovery.wrecks.filter(w => w.zone === zone);
    assert.equal(lying.length, 2, "wrecks at " + zone + " " + old + state());
    for (const w of lying) {
      assert.ok(w.o.parent, "the wreck is gone");
      assert.ok(Math.abs(w.at.y - world.heightAt(w.at.x, w.at.z)) < .05, "a wreck floats");
    }
    must(30, () => truck(), "no crew was sent to " + zone);
    const u = truck();
    assert.ok(Math.hypot(u.m.position.x - ramp.home.x, u.m.position.z - ramp.home.z) < .6, "the crew did not start on the lift");
    must(240, () => u.state === "service", "the crew never arrived at " + zone);
    assert.ok(Math.abs(u.m.position.x - world.gates[zone].x) > .8, "the crew stopped in the lane");
    must(60, () => recovery.unit.team.phase === "cut", "nobody works at " + zone);
    assert.equal(men().length, 2);
    assert.ok(room.recovery.focus);
    u.m.traverseVisible(m => { if (m.isMesh) budget += (m.geometry.index || m.geometry.attributes.position).count / 3; });
    must(200, () => recovery.wrecks.length === 0 && u.state === "exit", "the wrecks were not cleared at " + zone);
    assert.equal(u.rig.load.length, 2, "the scrap is not on the truck");
    for (const b of u.rig.load) {
      const at = b.getWorldPosition(new T.Vector3());
      assert.ok(at.distanceTo(u.m.position) < .75 && at.y - u.m.position.y > .2, "the scrap hangs beside the truck");
    }
    assert.equal(men().length, 0, "somebody was left behind");
    must(300, () => !units.includes(u), "the truck never left the map");
    assert.equal(recovery.unit, null);
    poll(all());
  }
  budget /= Object.keys(zones).length;

  // --- a new attack while they work ---
  raid("core", 2);
  must(300, () => truck()?.state === "service" && recovery.unit.team.phase === "cut", "no crew for the second round");
  const first = truck(), left = recovery.wrecks.length;
  poll(all({core: {ci: "failing"}}), [{type: "ci-fail", project: "core"}]);
  must(40, () => first.state === "exit", "the crew stayed in an attack");
  assert.equal(men().length, 0);
  assert.equal(recovery.wrecks.length, left, "a wreck vanished with the crew");
  // This time a reading ends it. The rest is fetched afterwards.
  poll(all());
  must(300, () => !raiders.length && !units.includes(first), "the second attack never ended");
  must(400, () => recovery.wrecks.length === 0, "nobody came back for the rest");
  must(300, () => !recovery.unit, "the last crew stayed");

  // --- no crew at all: a wreck still has an end ---
  raid("edge", 1);
  const lift = recovery.wrecks[0];
  lift.age = SALVAGE.stay - 30;
  run(20);
  assert.ok(!recovery.unit, "a crew left for a wreck that is about to go");
  must(20, () => !recovery.wrecks.length, "the wreck outlasted its limit");
  assert.ok(!lift.o.parent);

  // --- a stale feed freezes everything in place ---
  raid("yard", 1);
  must(300, () => truck()?.state === "march" && truck().m.position.distanceTo(ramp.home) > 4, "no crew on the road");
  if (relay) {                             // the other two modes keep running in a preview
    for (let i = 0; i < 40; i++) { now += 5000; advance(5000); }
    assert.ok(game.stale);
    const stood = truck().m.position.clone(), lying = recovery.wrecks.length;
    for (let i = 0; i < 40; i++) { now += 500; advance(500); }
    assert.ok(truck().m.position.distanceTo(stood) < 1e-6 && recovery.wrecks.length === lying, "a crew drove on an expired reading");
    post(); step(4000);
  }
  // An attack while they are still on the road turns them away.
  const early = truck();
  poll(all({yard: {ci: "failing"}}), [{type: "ci-fail", project: "yard"}]);
  must(10, () => early.state === "exit", "the crew drove into the attack");
  poll(all());
  must(900, () => !recovery.wrecks.length && !recovery.unit, "the crew never finished");

  // --- full compounds: another side, or none, but never on a plot or a row ---
  const sides = [];
  for (const n of [3, 5, 8]) {
    poll(["core", "edge", "yard", "vm-only"].flatMap(on => Array.from({length: n}, (_, i) => base(on + i, on))));
    run(3);
    sides.push(n + ": " + Object.keys(world.gates).map(zone => {
      const g = recovery.ground(zone);
      for (const fall of g?.falls || []) {
        const p = g.at(fall);
        for (const {n: {lot}} of [...room.nodes.values()].filter(n => n.zone === zone).map(n => ({n})))
          assert.ok(Math.abs(p.x - lot.x) > 4 * lot.scale + .5 || Math.abs(p.z - lot.z) > 3.9 * lot.scale + .5, "a wreck on a plot in " + zone);
      }
      return zone + (g ? g.side > 0 ? " right" : " left" : " none");
    }).join(", "));
  }
  poll(all()); run(3);

  // --- burned trucks in the build queues ---
  const hall = queues.yards[0], works = queues.yards[1], gone = [];
  const vm = (platform, waiting) => ({id: platform === "macos" ? 0 : 1, platform, slots: 2, busy: 2, warm: 0, starting: 0, units: [], waiting, cancelled: gone});
  const jobs = (apple, cancelled) => [{kind: "apple", running: [1], queued: apple, cancelled_total: cancelled}, {kind: "windows", running: [], queued: 0, cancelled_total: 0}];
  queue = {pools: [vm("macos", [1, 2, 3, 4]), vm("windows", [5])], builders: jobs(4, 0)};
  poll(all()); run(3);
  gone.push(2, 3);
  queue = {pools: [vm("macos", [1, 4]), vm("windows", [5])], builders: jobs(3, 1)};
  post(); step(relay ? 4000 : 50);
  const burned = [...hall.trucks, ...works.trucks].filter(v => v.hit);
  assert.equal(burned.length, 3);
  const places = burned.map(v => ({...v.pose}));
  must(60, () => burned.every(v => v.burnt), "no strike");
  run(12);
  assert.ok(burned.every((v, i) => queues.trucks.includes(v) && Math.hypot(v.pose.x - places[i].x, v.pose.z - places[i].z) < .01), "a wreck went before the crew came");
  must(60, () => recovery.tows.size === 2, "no crew for the queues");
  const crews = [...recovery.tows.values()];
  for (const {v} of crews) assert.ok(!queues.trucks.includes(v), "the crew is counted as a job");
  const touch = () => { for (const {v, rig} of recovery.tows.values()) for (const o of queues.trucks)
    assert.ok(Math.abs(o.pose.x - v.pose.x) > .55 || Math.abs(o.pose.z - v.pose.z) > 1.4 || o.pose.z < -80, "the crew drove into a queued truck " + JSON.stringify([o.pose, v.pose]));
    queues.draw(tv ? room.cam : undefined);
    for (const w of recovery.heaps) assert.ok(!queues.shown.includes(w), "a truck is drawn on top of its own scrap");
    for (const w of recovery.heaps) for (const o of queues.trucks) assert.ok(o === w || o.lane !== w.lane || Math.abs(o.pose.z - w.pose.z) > 1.5 || o.pose.x !== w.pose.x, "a truck drove onto the scrap"); };
  must(150, () => { touch(); return burned.every(v => !queues.trucks.includes(v)); }, "the burned trucks were not cut up " + JSON.stringify(crews.map(c => [c.v.lane.key, c.v.s, c.v.stop, c.team.phase, c.rig.load.length])));
  must(150, () => { touch(); return !recovery.tows.size && !recovery.heaps.size; }, "the crews never left " + JSON.stringify([...recovery.tows.values()].map(c => [c.v.lane.key, c.v.s, c.v.stop, c.v.leaving, c.v.back, c.team.phase, c.rig.load.length])));
  assert.deepEqual(crews.map(c => c.rig.load.length).sort(), [2, 4]);
  let scraps = 0;
  mounted.traverse(o => { if (o.name === "Cut wreck" || o.name === "Winch line" || o.name === "Recovery truck" || o.name === "Machine wreck") scraps++; });
  assert.equal(scraps, 0, "something was left on the map");
  assert.deepEqual(hall.lanes[0].line.map(v => v.id), [1, 4]);
  assert.ok(budget < (tv ? 1500 : 4000), "a recovery truck costs " + budget + " triangles");
  console.log(`salvage: ${Object.keys(zones).length} compounds and 2 queues cleared, closest pair ${closest.toFixed(2)}, ${Math.round(budget)} triangles a truck\n${sides.join("\n")}`);
}
