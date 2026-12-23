// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --rally
import assert from "node:assert/strict";

export function checkRally(T, game, room, relay, advance) {
  const {nodes, units, react, rallyOf, baysOf, world} = room;
  let now = Date.now() + 1000, roster;
  Date.now = () => now;
  const crossed = {march:new Set(),home:new Set()};
  let firstTrip = true, sawStop = false;
  function step(ms) {
    now += ms;
    advance(ms);
    if (!firstTrip) return;
    if (room.cars.every(c=>Number.isFinite(c.stop))) sawStop = true;
    for (const u of units) {
      const p = u.m.position;
      if (u.state==="home" && units.some(o=>o.state==="march"))
        assert.ok(p.z < world.gates.core.z - 1,"lead truck turned into the arriving column");
      if (p.x <= 0 || p.x >= 9 || Math.abs(p.z+2) > .2) continue;
      crossed[u.state].add(u);
      assert.ok(Math.abs(u.m.scale.x-.62)<1e-6,"deployment truck still at parking scale on the bridge");
      for (const car of room.cars)
        assert.ok(p.distanceTo(car.g.position)>2.6,"patrol met the column on the bridge");
      for (const other of units) if (u!==other)
        assert.ok(p.distanceTo(other.m.position)>=u.rig.length,"column closed up on the bridge");
    }
  }
  function poll(projects) {
    roster = projects;
    game.update(roster);
    step(relay ? 4000 : 50);
  }
  function until(test, reason) {
    for (let i=0; i<2400; i++) {
      if (test()) return;
      if (i && !(i % 300)) game.update(roster);
      step(50);
    }
    assert.fail(reason + " (" + units.map(u=>u.state).join(", ") + ")");
  }
  const depot = {name:"Depot", stage:"Building", runs_on:"vm-only", power:"ON", state:"active", busyness:"idle", percent:86};
  const extra = Array.from({length:8}, (_,i)=>({...depot,name:"Site "+i}));
  const parked = () => units.every(u => u.state === "rally");
  function checkBays(n) {
    assert.equal(units.length, 3);
    assert.equal(new Set(units.map(u=>u.slot)).size, 3);
    const boxes = [];
    for (const u of units) {
      assert.equal(u.n === n, true);
      const bay = rallyOf(n,u.slot);
      assert.ok(Math.hypot(u.m.position.x-bay.x,u.m.position.z-bay.z) < .05*n.lot.scale, "parked outside assigned bay");
      // Road size on a standard lot. Only a shrunk, overfull base has smaller ones.
      assert.ok(Math.abs(u.m.scale.x-(n.lot.scale > .5799 ? .62 : .42*n.lot.scale)) < .0001, "wrong carrier scale");
      const box = new T.Box3().setFromObject(u.m,true);
      assert.ok(boxes.every(b=>!b.intersectsBox(box)), "parked carriers overlap");
      boxes.push(box);
    }
  }

  room.speed(relay ? 8 : 4);
  poll([depot]);
  const lab = nodes.get(depot.name), old = lab.lot;
  react("deploy",depot);
  assert.equal(units.length,3);
  until(()=>units.every(u=>u.state === "home"),"deployment did not return");
  const roads = units.map(u=>u.path.slice(0,-2));
  assert.ok(roads.every(r=>r.length>2),"missed cross-compound return");
  poll([depot,...extra]);
  assert.ok(lab.lot.scale < old.scale);
  for (const [i,u] of units.entries()) {
    const bay = rallyOf(lab,u.slot);
    assert.ok(u.path.at(-1).equals(bay),"stale home waypoint");
    assert.equal(u.path.at(-2).x,world.gates.lab.x);
    assert.equal(u.path.at(-2).z,bay.z);
    assert.ok(roads[i].slice(1).every(pt=>u.path.includes(pt)),"restarted road approach");
  }
  until(parked,"failed to park after growth");
  checkBays(lab);
  firstTrip = false;
  room.speed(4);
  assert.ok(sawStop,"no patrol stop on a deployment");
  assert.equal(crossed.march.size,3);
  assert.equal(crossed.home.size,3);
  step(50);
  assert.ok(room.cars.every(c=>!Number.isFinite(c.stop)),"patrol lanes stayed closed");

  const core = {...depot,runs_on:"core"};
  poll([core,...extra]);
  assert.ok(units.every(u=>u.state==="home" && u.path.some(pt=>pt.x===world.gates.core.x)));
  until(parked,"failed to transfer to core");
  checkBays(nodes.get(depot.name));
  poll([{...depot,runs_on:"edge"},...extra]);
  assert.ok(units.every(u=>u.state==="home"));
  poll(extra);
  assert.ok(units.every(u=>u.state==="exit"),"retired fleet still has a parking order");
  until(()=>!units.length,"retired fleet stranded");

  // Four images fill the harbour. Further arrivals use the fallback trucks
  // while the deployment is still returning, without creating a third row.
  poll([core]);
  react("deploy",core);
  for (let i=0;i<4;i++) react("image",core);
  until(()=>units.some(u=>u.state==="home"),"no return during harbour traffic");
  assert.ok(units.some(u=>u.state==="quay"));
  const reserved = () => units.filter(u=>["home","rally","quay"].includes(u.state));
  assert.equal(new Set(reserved().map(u=>u.slot)).size, reserved().length);
  for (let i=0;i<14;i++) react("image",core);
  const spaces = reserved().map(u=>u.slot).sort((a,b)=>a-b);
  assert.deepEqual([...spaces],Array.from({length:baysOf(nodes.get(core.name)).count},(_,i)=>i));
  assert.ok(!units.some(u=>u.state==="exit"),"fallback replaced a truck before it could leave");
  const count = units.length;
  react("image",core);
  assert.equal(units.length,count,"overflow spawned on an occupied bay");
  poll([]);
  assert.ok(!units.some(u=>u.state==="rally" || u.state==="home"));
  // A burst before the first harbour tick can fill every bay. Let a truck
  // physically clear the apron before the waiting flatbed takes its place.
  until(()=>!units.length && !room.harbour.status().jobs.length,"harbour did not drain");
  poll([core]);
  for (let i=0;i<16;i++) react("image",core);
  assert.equal(reserved().length,baysOf(nodes.get(core.name)).count);
  step(50);
  const leaving = units.find(u=>u.state==="exit");
  assert.ok(leaving && !units.some(u=>u.state==="quay"));
  until(()=>units.some(u=>u.state==="quay"),"delayed flatbed never dispatched");
  assert.ok(leaving.m.position.distanceTo(leaving.goal) >= 2.5);
  console.log("Deployment return, growth, gate turns, parking, relocation, retirement and harbour reservations passed.");
}

// Two adjacent projects share a gate. Trucks for the outer lot must
// clear the inner row in both directions, even at accelerated playback.
export function checkAisle(T, game, room, relay, advance) {
  const {units,nodes,react,rallyOf} = room;
  const near = {name:"Inner",stage:"Building",runs_on:"vm-only",power:"ON",state:"active",busyness:"idle"};
  const far = {...near,name:"Outer"};
  const roster = [near,far];
  let now = Date.now()+1000;
  Date.now = () => now;
  room.speed(relay ? 8 : 4);
  game.update(roster);
  const delay = relay ? 4000 : 50;
  now += delay;
  advance(delay);
  const inner = nodes.get(near.name), outer = nodes.get(far.name);
  assert.equal(inner.lot.z,outer.lot.z);
  assert.ok(inner.lot.x<outer.lot.x);
  react("deploy",near);
  react("deploy",far);
  const arrivals = new Set(), departures = new Set();
  const boxes = Array.from({length:6},()=>new T.Box3());
  for (let frame=1;frame<4800;frame++) {
    now += 50;
    if (!(frame%300)) game.update(roster);
    advance(50);
    if (units.length!==6) continue;
    for (let i=0;i<units.length;i++) {
      const u = units[i], p = u.m.position;
      const box = boxes[i].makeEmpty();
      if (p.x<inner.lot.x-4*inner.lot.scale || p.z<inner.lot.z) continue;
      box.setFromObject(u.m,true);
      for (let k=0;k<i;k++)
        assert.ok(!box.intersectsBox(boxes[k]),"trucks overlap on the parking apron");
      if (u.n!==outer || Math.abs(p.x-inner.lot.x)>2*inner.lot.scale) continue;
      if (u.state==="march") departures.add(u);
      if (u.state==="home") arrivals.add(u);
    }
    if (units.every(u=>u.state==="rally")) break;
  }
  assert.equal(departures.size,3);
  assert.equal(arrivals.size,3);
  for (const u of units) {
    assert.equal(u.state,"rally");
    assert.ok(u.m.position.distanceTo(rallyOf(u.n,u.slot))<.05*u.n.lot.scale);
  }
  console.log("Six truck meshes cleared both parking rows on departure and return.");
}
