// Exercise both exported rigs using the same snapshots the War Room consumes.
import assert from "node:assert/strict";

export function checkArmoury(three, game, room, projects, tv) {
  const { armoury, workshops } = room;
  const press = armoury.g.getObjectByName("Press");
  const table = armoury.g.getObjectByName("Carousel");
  let lamp;
  armoury.g.traverse(o => { if (o.material?.name === "Press signal") lamp = o.material; });
  assert.ok(press && table && lamp);
  const bounds = new three.Box3().setFromObject(armoury.g);
  assert.ok(bounds.max.x < -28 && bounds.max.z < -6);
  for (const workshop of workshops.picks)
    assert.ok(!bounds.intersectsBox(new three.Box3().setFromObject(workshop)));
  const now = performance.now();
  function feed(rows, ...events) {
    game.update(projects, events, {}, Date.now(), [], {golden_images:rows});
  }
  const start = {id:"shift.1", type:"golden-start"};
  const ready = {id:"shift.2", type:"golden-ready"};
  const failed = {id:"shift.3", type:"golden-failed"};
  const top = press.position.y;
  const initial = table.quaternion.clone();
  feed([{state:"building"}, {state:"failed"}], start);
  assert.ok(armoury.active && armoury.focus);
  assert.equal(armoury.status, "Building");
  armoury.update(.43, now, 0, 5);
  assert.ok(press.position.y < top - .6);
  assert.ok(table.quaternion.angleTo(initial) < .01);
  const daytime = lamp.emissiveIntensity;
  armoury.update(.82, now, 1, 5);
  assert.ok(lamp.emissiveIntensity > daytime);
  assert.ok(press.position.y > top - .01);
  assert.ok(table.quaternion.angleTo(initial) > .5);
  armoury.update(0, now+6100, 1, 5);
  feed([{state:"testing"}], start);
  assert.equal(armoury.status, "Testing");
  assert.ok(armoury.active && !armoury.focus);
  feed([{state:"ready"}, {state:"failed"}], ready);
  assert.equal(armoury.status, "Ready");
  assert.ok(!armoury.active && armoury.focus);
  const parked = table.quaternion.clone();
  armoury.update(3, now, 1, 5);
  assert.ok(table.quaternion.angleTo(parked) < .01);
  feed([{state:"failed"}], failed);
  assert.equal(armoury.status, "Failed");
  assert.ok(!armoury.active && armoury.focus);
  feed(undefined, {id:"shift.4", type:"golden-start"});
  assert.equal(armoury.status, "Build started");
  assert.ok(!armoury.active);
  armoury.update(0, now+6100, 1, 5);
  assert.equal(armoury.status, "No reading");
  feed([{state:"building"}]);
  armoury.update(1, now+46000, 1, 5);
  assert.ok(!armoury.active && !armoury.focus);
  assert.equal(lamp.emissive.getHex(), 0);
  if (!tv) {
    room.openPanel(armoury);
    assert.ok(room.target.equals(armoury.center));
  }
  game.update(projects);
}
