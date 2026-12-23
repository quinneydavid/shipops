// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --clearance
import assert from "node:assert/strict";

// Follow the actual loaded meshes through every tick, including turns and
// unloading. A parking-only check misses shortcuts right through the hall.
export function checkClearance(T, game, room, relay, advance) {
  const {units,nodes,react,rallyOf} = room;
  const roster = [], orders = [];
  for (const runs_on of ["edge","core","vm-only","yard"]) {
    const sites = Array.from({length:9}, (_,i)=>({
      name:runs_on+" "+i, stage:"Building", runs_on, power:"ON", state:"active", busyness:"idle", percent:95,
    }));
    roster.push(...sites);
    // Opposite ends of the apron, and a second order for a parked group.
    orders.push(sites[7],sites[8]);
    if (runs_on==="core") orders.push(sites[0],sites[8]);
  }
  let now = Date.now()+1000;
  Date.now = () => now;
  room.speed(relay ? 8 : 4);
  game.update(roster);
  const step = ms=>{ now+=ms; advance(ms); };
  step(relay ? 4000 : 50);
  for (let i=0;i<24;i++) step(50);
  function bounds(m) {
    m.updateWorldMatrix(true,true);
    return new T.Box3().setFromObject(m,true);
  }
  const halls = roster.map(p=>bounds(nodes.get(p.name).body));
  assert.ok(halls.every(b=>!b.isEmpty()));
  for (const p of orders) react("deploy",p);
  const parked = new Map(), trips = new Map();
  for (let frame=1;frame<=15000;frame++) {
    if (!(frame%300)) game.update(roster);
    step(50);
    const boxes = [];
    for (const u of units) {
      const moving = u.state!=="rally";
      if (moving) parked.delete(u);
      const box = parked.get(u) || bounds(u.m);
      if (!moving) parked.set(u,box);
      assert.ok(!box.isEmpty());
      // Include a positive margin so contact also fails the check.
      const padded = box.clone().expandByScalar(.01*u.n.lot.scale);
      const label = u.n.p.name+" bay "+u.slot+" "+u.state+" frame "+frame;
      for (let i=0;i<halls.length;i++)
        assert.ok(!padded.intersectsBox(halls[i]),label+" crossed "+roster[i].name+" hall");
      for (const other of boxes)
        assert.ok(!padded.intersectsBox(other),label+" touched another truck");
      boxes.push(box);
      if (u.state==="unload") {
        if (!trips.has(u.convoy)) trips.set(u.convoy,new Set());
        trips.get(u.convoy).add(u);
      }
    }
    if (trips.size===orders.length && units.every(u=>u.state==="rally")) break;
  }
  assert.deepEqual([...trips.values()].map(group=>group.size),orders.map(()=>3));
  assert.equal(units.length,27,"repeat deployment did not reuse its carriers");
  for (const u of units) {
    assert.equal(u.state,"rally");
    assert.ok(u.m.position.distanceTo(rallyOf(u.n,u.slot))<.05*u.n.lot.scale);
  }
  console.log("Ten deployments cleared 36 halls and other trucks on departure, unloading and return.");
}

// Fill both rows before the harbour has had a tick to dispatch, or
// send pickups past a local deployment on the shared gate lane.
export function checkApron(T, game, room, relay, advance) {
  const {units,nodes,react,harbour,baysOf} = room;
  const depot = {name:"Depot",stage:"Building",runs_on:"core",power:"ON",state:"active",busyness:"idle",percent:95};
  const roster = [depot];
  let now = Date.now()+1000;
  Date.now = ()=>now;
  room.speed(relay ? 8 : 4);
  game.update(roster);
  const step = ms=>{ now+=ms; advance(ms); };
  step(relay ? 4000 : 50);
  if (!relay) react("deploy",depot);
  for (let i=0;i<(relay ? 16 : 4);i++) react("image",depot);
  const collected = new Set(), parked = new Map();
  for (let frame=1;frame<=8500;frame++) {
    if (!(frame%300)) game.update(roster);
    step(50);
    const boxes = [];
    for (const u of units) {
      if (u.cargo) collected.add(u);
      if (u.state!=="rally") parked.delete(u);
      u.m.updateWorldMatrix(true,true);
      const box = parked.get(u) || new T.Box3().setFromObject(u.m,true);
      if (u.state==="rally") parked.set(u,box);
      for (const [other,b] of boxes)
        assert.ok(!box.intersectsBox(b),u.state+" bay "+u.slot+" touched "+other.state+" bay "+other.slot+" at "+frame);
      boxes.push([u,box]);
    }
    if (units.every(u=>u.state==="rally") && !harbour.status().jobs.length) break;
  }
  assert.equal(collected.size,4);
  assert.equal(units.length,Math.min(relay ? 12 : 7,baysOf(nodes.get(depot.name)).count));
  assert.ok(units.every(u=>u.state==="rally" && !u.cargo));
  console.log("Four pickups cleared the gate lane, harbour queue and parking rows.");
}

// Exercise both orders of arrival at the same lift. A same-compound
// deployment never visits the outside road network.
export function checkRecallClearance(T, game, room, relay, advance) {
  const {units, nodes, react, harvesters, harbour} = room;
  const roster = Array.from({length:9}, (_,i)=>({
    name:"Echo"+i, stage:"Building", runs_on:"edge", state:"active", power:"ON",
    provider:"claude", harness:"claude", agents:i===6 || i===2 ? 8 : 0, agents_waiting:0,
    rate_limited:false, percent:95, vcpu:32, memory_gib:64,
  }));
  // Lot 6 opens beside the lift. Lot 2 needs two extra turns past the crew.
  const front = roster[6], outer = roster[2];
  const spend = p=>({type:"harvest",project:p.name,id:p.name,amount:1});
  let now = Date.now()+1000, frame = 0;
  Date.now = ()=>now;
  room.speed(4);
  function tick(ms=50) {
    now += ms;
    advance(ms);
    if (++frame % 300 === 0) game.update(roster);
  }
  function poll(events=[]) {
    game.update(roster,events);
    tick(relay ? 4000 : 50);
  }
  function solid(root) {
    // Skip selection rings. Include tools and animated parts in the clearance check.
    const box = new T.Box3();
    root.updateWorldMatrix(true,true);
    root.traverseVisible(m=>{
      if (m.isMesh && !m.material?.transparent) box.union(new T.Box3().setFromObject(m,true));
    });
    assert.ok(!box.isEmpty());
    return box;
  }
  function until(done, site, reason) {
    const n = nodes.get(site.name);
    assert.equal(n.workers.children.length,8);
    for (let i=0;i<3200;i++) {
      tick();
      const rig = harvesters.active?.m?.g;
      const bison = rig?.visible && solid(rig);
      const carriers = units.filter(u=>u.n===n).map(u=>solid(u.m).expandByScalar(.01*n.lot.scale));
      for (const box of carriers) {
        assert.ok(!bison || !box.intersectsBox(bison),"carrier crossed Bison at "+frame);
      }
      for (const worker of n.workers.children) {
        const box = solid(worker);
        const hit = carriers.findIndex(b=>b.intersectsBox(box));
        if (hit >= 0) {
          const u = units.filter(u=>u.n===n)[hit];
          assert.fail(u.state+" bay "+u.slot+" touched crew at "+frame);
        }
      }
      if (done()) return;
    }
    assert.fail(reason+" ("+harvesters.active?.leg+", "+units.map(u=>u.state).join(", ")+")");
  }

  poll([spend(front)]);
  const h = harvesters.trip(front.name);
  until(()=>h.leg==="out",front,"no departure");
  roster[6] = {...front,rate_limited:true,limit_valid_until:now/1000+6};
  poll();
  react("deploy",front);
  assert.equal(units.length,3);
  let recalled = false, lowered = false;
  const unloaded = new Set();
  until(()=>{
    if (h.leg!=="idle") assert.ok(units.every(u=>!u.admitted),"opened the lane during recall");
    if (h.recall) recalled = true;
    if (h.leg==="lower") lowered = true;
    assert.equal(h.cargo,0);
    for (const u of units) if (u.state==="unload") unloaded.add(u);
    return h.leg==="idle" && units.every(u=>u.state==="rally");
  },front,"recall or waiting deployment stalled");
  assert.ok(recalled && lowered && nodes.get(front.name).crew.awaiting);
  assert.equal(unloaded.size,3);

  // Reverse priority. The next Bison must let the column finish. A
  // simultaneous harbour request must not block the reverse parking turn.
  react("deploy",outer);
  tick();
  poll([spend(outer)]);
  const queued = harvesters.trip(outer.name);
  assert.equal(queued.leg,"queued");
  until(()=>units.some(u=>u.n.p.name===outer.name && u.state==="unload"),outer,"no unloading");
  react("image",outer);
  let loaded = false, collected = false;
  until(()=>{
    if (units.some(u=>u.localTrip)) assert.equal(queued.leg,"queued","lift opened under the column");
    loaded ||= queued.leg==="back" && queued.cargo===1;
    collected ||= units.some(u=>u.cargo);
    return loaded && collected && queued.leg==="idle" && !harbour.status().jobs.length &&
      units.every(u=>u.state==="rally");
  },outer,"deployment, pickup or flatbed stalled");
  assert.equal(harvesters.reservedJunctions | harvesters.waitingJunctions,0);
  console.log("Bison recall, local deployments, working crews and image pickup cleared the shared lift.");
}
