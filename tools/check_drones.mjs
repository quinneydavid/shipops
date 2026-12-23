// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --drones
import assert from "node:assert/strict";

// The scouts fly for free room on the measured graphics card and for nothing
// else. They keep off everything that stands or flies, and always land.
export function checkDrones(T, game, room, { SCOUTS, PAIR, PAD, STAY, AGREE, SPAN, SKID, pads, airborne, roomOn, steady, skywatchDistance }, { yardDistance, serviceDistance }, zones, tv, relay, advance) {
  const { skywatch, swarm, world } = room, { drones } = skywatch;
  globalThis.__shipopsPreview = false;
  let lost = 0, waiting = 6, closeHeli = Infinity, closeStrike = Infinity, events = [];
  let now = Date.now() + 1000, age = 0, free = null, until = 0, local, localUntil = 0, sick = false;
  Date.now = () => now;
  const site = { name: "Core", runs_on: "core", stage: "Building", power: "ON", state: "active", busyness: "idle", percent: 95, tokens_per_minute: 90000 };
  function post() {
    const p = { ...site, probe_at: now / 1000, ...(sick ? { busyness: "overloaded" } : {}) };
    if (local !== undefined) Object.assign(p, { local_available: local, local_valid_until: localUntil });
    game.update([p], events, free === null ? {} : { gpu_free: free, gpu_valid_until: until }, now,
      ["apple", "windows"].map(kind => ({ kind, running: [], queued: waiting, cancelled_total: lost })));
    events = [];
  }
  const up = () => drones.filter(d => d.state !== "idle").length, states = () => drones.map(d => d.state + " " + d.at.toArray().map(v => v.toFixed(1))).join(" | ");

  // --- the reading, without a scene ---------------------------------------------------------------------------------
  assert.deepEqual([0, 9, 10, 17, 34, 50, 84, 100].map(airborne), [0, 0, 1, 2, 3, 3, 6, 6]);
  const want = (projects, env = {}) => roomOn(projects, env, 100).want;
  assert.equal(want([]), 0);
  assert.equal(want([], { gpu_free: 100, gpu_valid_until: 100 }), 0, "an expired share counted");
  assert.equal(want([], { gpu_free: 101, gpu_valid_until: 200 }), 0);
  assert.equal(want([], { gpu_free: 100, gpu_valid_until: 200 }), SCOUTS);
  assert.equal(want([{ local_available: true, local_valid_until: 200 }]), PAIR);
  assert.equal(want([{ local_available: true, local_valid_until: 99 }]), 0);
  assert.equal(want([{ local_available: true, local_valid_until: 200 }, { local_available: false, local_valid_until: 200 }]), 0, "two answers for one moment");
  assert.equal(want([{ local_available: false, local_valid_until: 200 }], { gpu_free: 100, gpu_valid_until: 200 }), 0, "flew for a card that is gone");

  // --- where the pad stands -----------------------------------------------------------------------------------------
  assert.equal(drones.length, SCOUTS);
  skywatch.g.updateMatrixWorld(true);
  const base = new T.Box3().setFromObject(skywatch.g.children[0], true), at = new T.Vector3(), inst = new T.Matrix4();
  for (let x = base.min.x; x <= base.max.x + .01; x += (base.max.x - base.min.x) / 10) for (let z = base.min.z; z <= base.max.z + .01; z += (base.max.z - base.min.z) / 12) {
    const where = `pad at ${x.toFixed(1)},${z.toFixed(1)} `;
    assert.ok(Math.abs(world.heightAt(x, z) + .12) < .02, where + "on uneven ground " + world.heightAt(x, z));
    assert.ok(yardDistance(x, z) > .5 && serviceDistance(x, z) > .5, where + "in a truck yard or lane");
    for (const [rx, rz, w, d] of world.chart.roads) assert.ok(Math.max(Math.abs(x - rx) - w / 2, Math.abs(z - rz) - d / 2) > .5, where + "on a road");
    for (const [key, q] of Object.entries(zones)) assert.ok(Math.max(Math.abs(x - q.x) - q.w / 2, Math.abs(z - q.z) - q.d / 2) > .5, where + "at the foot of " + key);
  }
  assert.ok(base.min.y < -.12, "the pad floats");
  for (const p of pads) assert.ok(p.x - .52 > base.min.x && p.z - .52 > base.min.z && p.z + .52 < base.max.z, "a place off the pad");
  globalThis.mounted.traverse(o => {
    if (!o.isInstancedMesh || !o.instanceColor || o.userData.queue || !o.visible) return;
    for (let i = 0; i < o.count; i++) { o.getMatrixAt(i, inst); at.setFromMatrixPosition(inst); assert.ok(skywatchDistance(at.x, at.z) > .1, "scenery on the pad at " + at.toArray()); }
  });

  // --- what they must keep away from --------------------------------------------------------------------------------
  // The tallest solid thing over every half metre of the flying ground, from the real triangles.
  const X0 = -62, X1 = -19, Z0 = -28, Z1 = 12, CELL = .5, W = Math.round((X1 - X0) / CELL), H = Math.round((Z1 - Z0) / CELL), tall = new Float32Array(W * H).fill(-9), named = [];
  const a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), full = new T.Matrix4();
  const mine = new Set(); skywatch.g.traverse(o => mine.add(o));
  const moving = new Set(); swarm.g.traverse(o => moving.add(o));
  function raise(o, matrix) {
    const pos = o.geometry.attributes.position, index = o.geometry.index, n = (index || pos).count;
    for (let i = 0; i + 2 < n; i += 3) {
      [a, b, c].forEach((v, k) => v.fromBufferAttribute(pos, index ? index.getX(i + k) : i + k).applyMatrix4(matrix));
      const top = Math.max(a.y, b.y, c.y);
      if (top < 1.5) continue;
      const x0 = Math.max(0, Math.floor((Math.min(a.x, b.x, c.x) - X0) / CELL)), x1 = Math.min(W - 1, Math.floor((Math.max(a.x, b.x, c.x) - X0) / CELL));
      const z0 = Math.max(0, Math.floor((Math.min(a.z, b.z, c.z) - Z0) / CELL)), z1 = Math.min(H - 1, Math.floor((Math.max(a.z, b.z, c.z) - Z0) / CELL));
      if (x1 - x0 > 60 || z1 - z0 > 60) continue;           // sky, clouds and light over the whole map
      for (let z = z0; z <= z1; z++) for (let x = x0; x <= x1; x++) if (top > tall[z * W + x]) { tall[z * W + x] = top; named[z * W + x] = o.name || o.parent?.name; }
    }
  }
  globalThis.mounted.updateMatrixWorld(true);
  globalThis.mounted.traverseVisible(o => {
    const m = Array.isArray(o.material) ? o.material[0] : o.material;
    if (!o.isMesh || o.isSkinnedMesh || mine.has(o) || moving.has(o) || !m || m.transparent || !o.geometry.attributes.position) return;
    if (o.isInstancedMesh) for (let i = 0; i < o.count; i++) { o.getMatrixAt(i, inst); raise(o, full.multiplyMatrices(o.matrixWorld, inst)); }
    else raise(o, o.matrixWorld);
  });
  // Everything else that flies here: the helicopter and the drones that dive on cancelled jobs.
  const strikes = [];
  let heli = null;
  globalThis.mounted.traverse(o => { if (o.name === "Strike drone") strikes.push(o); if (o.name === "TailRotor") heli = o.parent; });
  assert.ok(heli && strikes.length, "missing aircraft");
  const other = new T.Vector3();
  let closest = Infinity, lowest = Infinity, apart = Infinity;
  const wide = .46 * SPAN;
  function inspect() {
    const aloft = drones.filter(d => d.state !== "idle");
    let climbing = 0;
    heli.getWorldPosition(other);
    if (other.y > 1.5) for (const d of aloft) closeHeli = Math.min(closeHeli, other.distanceTo(d.at));
    for (const s of strikes) if (s.visible) { s.getWorldPosition(other); for (const d of aloft) closeStrike = Math.min(closeStrike, other.distanceTo(d.at)); }
    assert.ok(closeHeli > 2.6, "flew into the helicopter: " + states());
    assert.ok(closeStrike > 1, "flew into a strike drone: " + states());
    for (const d of aloft) {
      const { x, y, z } = d.at, onPad = Math.abs(x - PAD.x) < 1.5 && Math.abs(z - PAD.z) < 2.2;
      if (onPad) climbing++;
      if (!onPad) assert.ok(y > d.height - .2, `drone ${d.i} low at ${d.at.toArray().map(v => v.toFixed(1))} ${d.state}`);
      assert.ok(x > X0 + 1 && x < X1 - 1 && z > Z0 + 1 && z < Z1 - 1, "off the map at " + d.at.toArray());
      let top = -9, what;
      for (let dz = -1; dz <= 1; dz++) for (let dx = -1; dx <= 1; dx++) {
        const k = Math.floor((z + dz * wide - Z0) / CELL) * W + Math.floor((x + dx * wide - X0) / CELL);
        if (tall[k] > top) { top = tall[k]; what = named[k]; }
      }
      const room = y - SKID - top;
      if (top > 0) lowest = Math.min(lowest, room);
      assert.ok(room > .3, `drone ${d.i} ${d.state} ${room.toFixed(2)} above ${what} at ${x.toFixed(1)},${z.toFixed(1)}`);
      for (const s of swarm.drones) closest = Math.min(closest, s.at.distanceTo(at.set(x - swarm.g.position.x, y - swarm.g.position.y, z - swarm.g.position.z)));
      for (const q of drones) if (q !== d) {
        const flat = Math.hypot(q.at.x - x, q.at.z - z), high = Math.abs(q.at.y - y);
        if (flat < 1.16) { assert.ok(high > .3, `drones ${d.i} and ${q.i} touch: ${states()}`); apart = Math.min(apart, high); }
      }
    }
    assert.ok(climbing <= 1, "two drones over the pad: " + states());
    assert.ok(closest > 3, "flew into the machines' swarm");
  }
  function step(ms = 50) { now += ms; age += ms; advance(ms); inspect(); if (age >= 10000) { age = 0; post(); } }
  function poll() { age = 0; now += 1; post(); if (relay) step(4000); step(50); }
  const wait = seconds => { for (let i = 0; i < seconds * 20; i++) step(); };
  function eventually(test, reason, seconds = 240) { for (let i = 0; i < seconds * 20; i++) { if (test()) return i / 20; step(); } assert.fail(reason + ": " + states()); }
  const soon = s => now / 1000 + s;
  // The feed repeats each reading. Only a new measurement counts as another one.
  const share = (v, n = AGREE) => { for (let i = 0; i < n; i++) { free = v; until = soon(9e5); poll(); poll(); } };
  const home = () => drones.every((d, i) => d.state === "idle" && Math.abs(d.at.x - pads[i].x) + Math.abs(d.at.z - pads[i].z) < 1e-6 && Math.abs(d.at.y - d.home) < 1e-6);

  // No reading, no flight.
  poll(); wait(3);
  assert.ok(home() && !skywatch.want, "flew without a reading");
  assert.ok(skywatch.g.visible);
  // The skids stand on the painted deck.
  const deck = new T.Raycaster(new T.Vector3(pads[0].x, 2, pads[0].z), new T.Vector3(0, -1, 0)).intersectObject(skywatch.g.children[0], true)[0].point.y;
  assert.ok(Math.abs(drones[0].home - SKID - deck) < .012, "skids off the deck by " + (drones[0].home - SKID - deck));

  // Half the card is free: three take off, one after the other.
  share(50, 1); poll(); poll(); assert.equal(skywatch.want, 0, "one reading sent them up");
  share(50, 2);
  assert.equal(skywatch.want, 3);
  assert.ok(up() <= 1, "they all left at once");
  events = [{ id: "scout-live-1", type: "deploy", project: "Core", at: now / 1000 }]; lost = 2; waiting = 4; poll();
  const out = eventually(() => drones.filter(d => d.state === "patrol").length === 3, "never reached the patrol");
  wait(45);
  assert.equal(up(), 3);
  share(100); eventually(() => drones.every(d => d.state === "patrol"), "the rest never came");
  wait(50);                                                 // a whole round of the patrol
  assert.equal(up(), SCOUTS);

  // A missing share and a repeat of the reading change nothing by themselves.
  const lamps = [];
  skywatch.g.traverse(o => { if (o.name === "Scout beam") lamps.push(o); });
  assert.ok(!lamps[0].visible, "searching without an attack");
  // An attack: they switch on their lamps and stay up. The attack runs the same either way.
  sick = true; poll(); wait(25);
  assert.ok(room.territory?.threats !== 0 && skywatch.alert && lamps[0].visible, "no lamps in an attack");
  assert.equal(up(), SCOUTS, "an attack brought a scout down");
  assert.ok(room.raiders.every(r => r.hp === undefined || r.hp > 0));
  sick = false; poll(); eventually(() => !skywatch.alert, "lamps stayed on after the attack", 90);
  wait(20);

  // The card fills up a little, then altogether. They come home one by one.
  share(30); eventually(() => up() === 2 && drones.slice(0, 2).every(d => d.state === "patrol"), "too many stayed up");
  share(4); assert.equal(skywatch.want, 0);
  events = [{ id: "scout-live-2", type: "deploy", project: "Core", at: now / 1000 }]; lost = 4; waiting = 2; poll();
  const back = eventually(home, "never landed", 400);
  wait(3); assert.ok(home());
  assert.ok(drones.every(d => d.spin === 0), "rotors still turn on the pad");

  // A changed mind in the air, both ways.
  share(100); eventually(() => drones[1].state === "climb", "no second take-off");
  wait(1.5); until = now / 1000; poll(); eventually(home, "a stopped take-off never landed");
  share(100); eventually(() => up() >= 4, "no take-off"); until = now / 1000; poll();
  eventually(() => drones.some(d => d.state === "approach"), "nobody came back");
  share(100); eventually(() => drones.every(d => d.state === "patrol"), "turned back and got stuck");

  // Live samples jump about. The number of drones does not, and nobody turns back.
  assert.equal(steady(3, [6, 2]), 3); assert.equal(steady(3, [6, 2, 6]), 3);
  assert.equal(steady(0, [6, 4, 5]), 4); assert.equal(steady(6, [1, 3, 2]), 3);
  let changes = 0, was = drones.map(d => d.state !== "idle");
  const watchFor = seconds => { for (let i = 0; i < seconds * 20; i++) { step(); drones.forEach((d, k) => { const is = d.state !== "idle"; if (is !== was[k]) changes++; was[k] = is; }); } };
  for (const v of [95, 20, 90, 5, 100, 0, 88, 35, 97, 12, 91, 60]) { share(v, 1); watchFor(28); }
  assert.equal(changes, 0, "drones came and went with every sample"); assert.equal(up(), SCOUTS);
  share(0); eventually(home, "a busy card kept them up");
  for (const v of [95, 0, 90, 5, 100, 0, 88, 3]) { share(v, 1); wait(28); assert.ok(home(), "one good sample sent a drone up"); }
  // Whoever took off stays up for the shortest flight, also when the card fills up at once.
  share(20); eventually(() => drones[0].state === "climb" || drones[0].state === "out", "no take-off");
  const left = now; share(0); assert.equal(skywatch.want, 0);
  eventually(() => drones[0].state === "back", "never turned back");
  assert.ok((now - left) / 1000 > STAY - 25, "a flight of only " + (now - left) / 1000 + " s");
  eventually(home, "never landed after a short flight");
  share(100); eventually(() => drones.every(d => d.state === "patrol"), "no patrol");

  // The reading runs out between two polls. No new poll is needed to call them home.
  until = soon(12); poll(); wait(6); assert.equal(skywatch.want, SCOUTS);
  wait(8); assert.equal(skywatch.want, 0, "flew on for an expired reading");
  eventually(home, "never landed after the reading ran out");

  // Only yes or no is known: a pair. A no beats an old share.
  free = null; local = true; localUntil = soon(9e5); poll(); assert.equal(skywatch.want, PAIR);
  eventually(() => drones.filter(d => d.state === "patrol").length === PAIR, "the pair never flew");
  local = false; localUntil = soon(9e5); share(100, 1); assert.equal(skywatch.want, 0);
  eventually(home, "flew for a card that is gone");

  assert.ok(Number.isFinite(closeHeli) && Number.isFinite(closeStrike), "nothing else flew: " + [closeHeli, closeStrike]);
  let triangles = 0, draws = 0;
  skywatch.g.traverse(m => { if (!m.isMesh) return; triangles += (m.geometry.index?.count ?? m.geometry.attributes.position.count) / 3 * (m.count ?? 1); draws++; });
  if (tv) assert.ok(triangles < 5500, "scout drones over budget: " + triangles);
  console.log(`Scout drones: three on patrol in ${out.toFixed(0)} s, all home in ${back.toFixed(0)} s. ${lowest.toFixed(2)} above anything, ${apart.toFixed(2)} apart in height, ${closest.toFixed(1)} from the swarm, ${closeHeli.toFixed(1)} from the helicopter, ${closeStrike.toFixed(1)} from a strike. ${Math.round(triangles)} triangles in ${draws} draws.`);
}
