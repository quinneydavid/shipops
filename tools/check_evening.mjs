// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --evening
import assert from "node:assert/strict";

// People come out on a quiet evening because of measured readings, and only
// then. They use their own ground, and they are inside before a machine is near.
export function checkEvening(T, game, room, lib, mounted, tv, relay, advance) {
  const {nodes, evening, world, raiders, units, damage, officers} = room;
  const {offDuty, evening: open, late, SPOTS} = lib;
  let now = Date.now() + 1000, id = 0, roster = [];
  Date.now = () => now;
  room.speed(4);
  const step = (ms = 50) => { now += ms; advance(ms); };
  function poll(projects, events = [], health = {cluster: true, nas: true}) {
    roster = projects;
    health_ = health;
    game.update(roster, events.map(e => ({id: "evening-" + (++id), at: now / 1000, ...e})), {health});
    step(relay ? 4000 : 50);
  }
  let health_ = null;
  const outside = () => evening.camps.reduce((n, c) => n + c.people.length + !!c.medic, 0);
  const camp = zone => evening.camps.find(c => c.zone === zone);
  const crowd = c => c.people.length + !!c.medic;
  const all = () => evening.camps.flatMap(c => [...c.people, c.medic, c.mechanic].filter(Boolean).map(f => ({c, f, x: c.at.x + f.x * .58, z: c.at.z + f.z * .58})));

  // --- the reading ---
  const quiet = {name: "Core", runs_on: "core", stage: "Live", power: "ON", state: "active", busyness: "idle", percent: 100,
    pipeline: {live: "passed"}, ci: "passing", agents: 1, agents_waiting: 1, provider: "local"};
  assert.equal(offDuty(quiet), 2);
  assert.equal(offDuty({...quiet, ci: "running"}), 1);
  assert.equal(offDuty({...quiet, ci: undefined}, 2), 2, "a missing check sent somebody in");
  for (const no of [{busyness: "busy"}, {busyness: "overloaded"}, {agents: 2, agents_waiting: 1}, {ci: "failing"}, {pipeline: {live: "failed"}}, {power: "OFF"}, {parked: true}])
    assert.equal(offDuty({...quiet, ...no}), 0, JSON.stringify(no));
  assert.equal(offDuty({...quiet, busyness: undefined}), null);
  assert.equal(offDuty({...quiet, pipeline: undefined, stage: "Building", release: undefined}), null);
  assert.deepEqual([18, 18.5, 23, 2, 5.4, 5.5, 12].map(h => open(h * 60)), [false, true, true, true, true, false, false]);
  assert.deepEqual([20, 23.4, 23.5, 3].map(h => late(h * 60)), [false, false, true, true]);

  const many = (n, on, more = {}) => Array.from({length: n}, (_, i) => ({...quiet, name: on + i, runs_on: on, ...more}));
  const board = [...many(5, "core"), ...many(1, "edge", {agents: 0, agents_waiting: 0}), ...many(2, "yard"), ...many(2, "vm-only", {busyness: "busy"})];

  // --- by day nobody is out ---
  game.setView({hour: 15});
  poll(board);
  for (let i = 0; i < 60; i++) step();
  assert.equal(outside(), 0);
  assert.ok(evening.lamps.every(l => !l.flux));
  assert.equal(evening.camps.length, Object.keys(world.gates).length, "a compound has no camp");

  // --- the bodies: nothing overlaps, floats or leaves its ground ---
  const lanes = [];
  let closest = 9;
  function clear() {
    const list = all();
    for (let i = 0; i < list.length; i++) {
      const a = list[i], q = a.c, y = a.c.n.g.position.y + a.f.y * .58;
      assert.ok(Math.abs(y - q.at.y) < .03, "somebody floats " + y);
      assert.ok(Math.abs(a.z - q.at.z) < 1.9 && Math.abs(a.x - q.at.x) < 5, "somebody left the camp");
      for (let j = i + 1; j < list.length; j++) {
        const b = list[j];
        if (b.c !== a.c) continue;
        const home = f => Math.hypot(f.x - a.c.home.x, f.z - a.c.home.z) < .75;   // one behind the other in the doorway
        if (home(a) || home(b)) continue;
        const d = Math.hypot(a.x - b.x, a.z - b.z);
        if (d < closest) closest = d;
        assert.ok(d > .1, `two people in one place in ${a.c.zone}: ${a.f.slot}/${a.f.state} ${b.f.slot}/${b.f.state} ${d.toFixed(2)}`);
      }
    }
    for (const u of units) for (const c of evening.camps) if (u.state !== "rally")
      assert.ok(Math.abs(u.m.position.z - c.at.z) > .85 || Math.abs(u.m.position.x - c.at.x) > 2.1, `a ${u.kind} drove through the camp of ${c.zone}`);
  }
  const run = (seconds, test) => {
    for (let i = 0; i < seconds * 5; i++) {
      if (i && i % 300 === 0) game.update(roster, [], {health: health_});
      step();
      clear();
      if (test?.()) return true;
    }
    return !test;
  };

  // --- evening falls: they walk out, one by one, as many as were measured ---
  game.setView({hour: 20});
  step();
  assert.ok(outside() <= 3, "a crowd appeared in view");
  assert.ok(run(150, () => crowd(camp("core")) === 8 && camp("core").people.every(f => f.state === "at" && f.down === 1) && crowd(camp("yard")) === 4 && crowd(camp("edge")) === 2 && camp("core").mechanic?.state === "at"), "they never settled " + evening.camps.map(c => [c.zone, crowd(c), c.want]));
  assert.equal(crowd(camp("lab")), 0, "a busy base has people off duty");
  assert.ok(camp("core").medic && camp("core").mechanic && !camp("edge").mechanic, "the mechanic follows measured agents");
  assert.ok(camp("core").fireLamp.flux > 1 && camp("core").workLamp.flux > 1 && !camp("lab").fireLamp.flux);
  assert.ok(damage.figures.includes(camp("core").mechanic) && officers.figures.includes(camp("core").medic));
  // The medic does his round without walking into anybody.
  const rounds = new Set();
  run(90, () => { rounds.add(camp("core").medic.stop); return rounds.size === 4; });
  assert.equal(rounds.size, 4, "the medic stands still");

  // Everything a person stands or sits near is drawn at the right size.
  mounted.updateMatrixWorld(true);
  const box = new T.Box3();
  mounted.traverse(o => {
    if (o.name !== "Off duty" || !o.count) return;
    const m = new T.Matrix4(), b = new T.Box3();
    o.geometry.computeBoundingBox();
    for (let i = 0; i < o.count; i++) { o.getMatrixAt(i, m); box.union(b.copy(o.geometry.boundingBox).applyMatrix4(m)); }
  });
  const floors = evening.camps.filter(c => c.people.length).map(c => c.at.y);
  assert.ok(box.max.y - Math.max(...floors) < .47, "somebody is too tall " + (box.max.y - Math.max(...floors)));
  assert.ok(box.min.y > Math.min(...floors) - .03, "somebody sinks into the ground");

  // --- the guard change on the hour ---
  const pair = camp("core").people.filter(f => f.slot < 2);
  game.setView({hour: 21});
  assert.ok(run(60, () => pair.every(f => !camp("core").people.includes(f))), "nobody was relieved");
  assert.ok(run(60, () => crowd(camp("core")) === 8 && camp("core").people.every(f => f.state === "at")), "the relief never came");

  // --- missing readings change nothing ---
  const before = all().length;
  poll(board.map(({busyness, pipeline, ci, agents, agents_waiting, ...p}) => p));
  run(25);
  assert.equal(all().length, before, "a missing reading moved somebody");

  // One base starts work: exactly its people go in.
  poll(board.map((p, i) => i === 5 ? {...p, busyness: "busy"} : p));
  assert.ok(run(60, () => crowd(camp("edge")) === 0), "they stayed out while the base works");
  assert.equal(crowd(camp("core")), 8);

  // --- alarm: everybody runs in, before a machine is through the gate ---
  poll([{...board[0], ci: "failing"}, ...board.slice(1)], [{type: "ci-fail", project: board[0].name}]);
  let near = false;
  const seen = () => raiders.some(R => !R.march && !R.rise && Math.hypot(R.r.position.x - world.gates.core.x, R.r.position.z - world.gates.core.z) < 3);
  assert.ok(run(60, () => { near ||= seen(); return outside() === 0; }), "somebody stayed outside in an attack");
  assert.ok(!near, "a machine was at the gate before everybody was in");
  assert.ok(evening.camps.every(c => !c.mechanic && !c.burn && !c.work));
  assert.ok(run(400, () => raiders.some(R => R.arrived)), "no attack came");
  assert.equal(outside(), 0);
  // It is over: calm first, then they return.
  poll(board);
  assert.ok(run(300, () => !raiders.length), "the attack never ended");
  run(20);
  assert.equal(outside(), 0, "they came back too early");
  assert.ok(run(200, () => crowd(camp("core")) === 8), "nobody came back");

  // An outage is an alarm on its own.
  poll(board, [{type: "health-failed", system: "nas"}], {cluster: true, nas: false});
  assert.ok(run(30, () => outside() === 0), "somebody plays cards in an outage");
  poll(board, [{type: "health-restored", system: "nas"}]);
  assert.ok(run(600, () => crowd(camp("core")) === 8), "the evening never resumed");

  // --- late: only the watch at the fire ---
  game.setView({hour: 1});
  assert.ok(run(90, () => evening.camps.every(c => crowd(c) <= 3)), "too many people up at night");
  run(30);
  assert.equal(crowd(camp("core")), 3);
  game.setView({hour: 6});
  assert.ok(run(90, () => outside() === 0 && evening.camps.every(c => !c.mechanic)), "they never went in");
  run(4);
  assert.ok(evening.camps.every(c => !c.burn && !c.door) && evening.lamps.every(l => !l.flux), "a fire burns with nobody there");

  // --- the budget ---
  let triangles = 0;
  mounted.traverse(o => {
    if (!/^(Off duty|Evening camp|Camp doors)$/.test(o.name)) return;
    const size = (o.geometry.index || o.geometry.attributes.position).count / 3;
    triangles += size * (o.name === "Off duty" ? 24 : evening.camps.length);
  });
  mounted.traverse(o => { if (o.name === "Camp truck") o.traverseVisible(m => { if (m.isMesh) triangles += (m.geometry.index || m.geometry.attributes.position).count / 3; }); });
  assert.ok(triangles < (tv ? 34000 : 170000), "the camps cost " + triangles + " triangles");
  console.log(`evening: ${evening.camps.length} camps, ${SPOTS.length} stations, closest pair ${closest.toFixed(2)}, ${Math.round(triangles)} triangles with 24 people out`);
}
