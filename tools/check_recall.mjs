import assert from "node:assert/strict";

// Drive the real patrols and Bison on wet roads. Inspect the visible meshes,
// including the fork tips, rather than measuring only the vehicle origin.
export function checkRecall(three, {life, harvesters}) {
  let t = 0;
  const weather = {night:0,wet:true};
  const box = new three.Box3(), part = new three.Box3();
  function bounds(root) {
    root.updateWorldMatrix(true,true);
    box.makeEmpty();
    root.traverseVisible(o => {
      if (!o.isMesh) return;
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
      box.union(part.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld));
    });
    return box;
  }
  function run(zone, dt, where) {
    const local = zone === "lab";
    const p = {name:zone,provider:local ? "local" : "claude"};
    const nodes = new Map([[zone,{p,zone}]]);
    const stop = local ? {local_available:false} : where === "bridge" ? {login:"needs_login"} : {rate_limited:true};
    const cleared = local ? {local_available:true} : {login:"ok",rate_limited:false};
    harvesters.sync([p],nodes,[{type:"harvest",project:zone,amount:1}]);
    let start = 0, truck, body, origin, reversed = false, lowered = false, extent = 0;
    const step = () => {
      t += dt;
      harvesters.update(t,dt);
      life.update(t,dt,weather);
    };
    for (let i=0; i*dt<360; i++) {
      step();
      const h = harvesters.active;
      if (!h) break;
      const g = h.m.g, {x,z} = g.position;
      origin ??= g.position.clone();
      if (!start && h.leg === "out" && (where === "lift" ||
          (where === "bridge" ? x < 4.5 && z < -1.9 : z > 10 && x < -26))) {
        start = t; truck = h; body = g;
        harvesters.sync([{...p,...stop}],nodes);
      }
      if (!start) continue;
      assert.equal(h.cargo,0);
      assert.ok(!h.bay.loading && h.leg !== "unload");
      if (h.leg === "lower") {
        lowered = true;
        assert.ok(Math.hypot(x-origin.x,z-origin.z)<.061,"missed the lift");
        continue;
      }
      if (h.leg !== "back") continue;
      if (!reversed) {
        assert.ok(t-start >= 6-1e-6);
        // Restored supply cannot undo a recall or launch another trip.
        harvesters.sync([{...p,...cleared}],nodes);
        reversed = true;
      }
      assert.ok(life.cars.every(c => c.g.position.distanceTo(g.position)>2.6),"patrol clearance");
      if (where !== "bridge" || x > 11) continue;
      const b = bounds(g);
      if (b.min.x > 9.2) continue;
      extent = Math.max(extent,b.max.z+2,-2-b.min.z);
      // The bridge is centred on z=-2. The inner truss faces are just
      // over 1.23 map units from centre (tools/blender/bridge.py).
      assert.ok(extent < 1.23,zone+" crossed a bridge rail at "+extent);
      if (x <= 9.2) assert.ok(Math.sin(g.rotation.y)<-.98,"Bison turned on the deck");
    }
    assert.ok(reversed && lowered && !harvesters.active,zone+" stalled at "+where);
    assert.ok(truck.shutter.scale.z === 1 && !body.visible && !truck.m);
    if (where === "bridge") {
      assert.ok(extent>0);
      console.log(zone,dt,"bridge clearance (map units)",(1.23-extent).toFixed(3));
    }
    step();
    assert.ok(!harvesters.active && life.cars.every(c=>!Number.isFinite(c.stop)));
    harvesters.sync([],new Map());
  }
  for (const dt of [1/30,.4]) {
    for (const zone of ["edge","lab"]) run(zone,dt,"bridge");
    run("core",dt,"track");
    run("yard",dt,"lift");
  }
  console.log("Empty recalls cleared the bridge, track and lift with no phantom delivery.");
}

// A compound changing under the truck must not move it to a different lift.
// Use real scene polls for project replacement and the delayed TV cut.
export function checkWithdrawal(game, {life, harvesters, nodes, world}, relay, advance) {
  const p = {name:"east", stage:"Deployed", runs_on:"edge", state:"active", power:"ON",
    provider:"claude", harness:"claude", tokens:42};
  const moved = {...p, runs_on:"core"};
  const weather = {night:0, wet:true};
  let now = Date.now()+1000, id = 0, t = 0;
  Date.now = () => now;
  function poll(rows, spend=false) {
    const events = spend ? [{type:"harvest",id:"move-"+(++id),amount:1,project:p.name,probe_at:now/1000}] : [];
    game.update(rows,events,{},now);
    const delay = relay ? 4000 : 50;
    now += delay;
    advance(delay);
  }
  function until(test) {
    for (let i=0;i<8000;i++) {
      if (test()) return;
      harvesters.update(t+=.05,.05);
      life.update(t,.05,weather);
    }
    assert.fail("Bison stalled during a project change");
  }
  const trip = () => harvesters.trip(p.name);
  const onBridge = h => h.leg==="out" && h.m.g.position.x<4.5 && h.m.g.position.z < -1.9;
  poll([p],true);
  const original = trip();
  until(()=>onBridge(original));
  poll([p],true);
  assert.ok(original.pending);
  const deadline = original.pendingUntil, body = original.m.g, start = body.position.clone();
  poll([moved]);
  assert.ok(body.parent && body.visible && body.position.distanceTo(start)<.1,"truck disappeared or jumped");
  assert.ok(!body.userData.project && !original.node && original.recall && !original.pending);
  const next = trip();
  assert.ok(next && next.leg==="queued" && !next.m && next.home.x===world.gates.core.x);
  assert.equal(next.pendingUntil,deadline,"moving extended the original spend");
  poll([moved]);
  assert.ok(trip()===next && harvesters.count===1);
  until(()=>{
    if (!original.m) return true;
    assert.ok(!next.m && !original.cargo && original.leg!=="unload");
    if (body.position.x < 9) {
      assert.ok(Math.sin(body.rotation.y)<-.98,"turned across the bridge");
      assert.ok(life.cars.every(c=>c.g.position.distanceTo(body.position)>2.6));
    }
    return false;
  });
  assert.ok(!body.visible && original.shutter.scale.z===1);
  until(()=>next.leg==="raise");
  assert.ok(next.m.g===body && body.position.x===world.gates.core.x);
  until(()=>next.leg==="harvest" && next.bay.frame>80);
  const frame = next.bay.frame;
  poll([]);
  assert.ok(!trip() && next.m?.g.visible && next.leg==="cancel" && next.bay.frame<frame);
  // Reappearance under the same name is a different project lifetime.
  poll([{...p,quota:{five_hour:{used_percentage:25}},quota_at:now/1000}],true);
  assert.equal(next.bay.project,null,"retracting loader identified the replacement");
  const replacement = trip();
  assert.ok(replacement.leg==="queued" && !replacement.m);
  until(()=>replacement.leg==="raise");
  assert.ok(!next.m && next.bay.frame===0 && replacement.m.g===body);
  until(()=>replacement.leg==="back" && body.position.x>3);
  assert.equal(replacement.cargo,1);
  let deliveries = 0;
  nodes.get(p.name).site.delivery = () => deliveries++;
  poll([]);
  assert.ok(!trip() && body.visible && !body.userData.project);
  poll([p]);
  nodes.get(p.name).site.delivery = () => deliveries++;
  until(()=>replacement.leg==="lower");
  assert.equal(replacement.cargo,1);
  until(()=>!harvesters.active);
  assert.equal(deliveries,0);
  assert.ok(!trip() && harvesters.count===0 && !body.parent && !body.visible);
  assert.ok(replacement.shutter.scale.z===1 && life.cars.every(c=>!Number.isFinite(c.stop)));
  console.log("Bridge withdrawal, original lift, measured follow-up, dock reversal and loaded retirement passed.");
}

// Patrols already inside the crossing have priority. A recalled truck
// may still reverse on either private approach without entering a lane.
export function checkCrossingRecall({life,harvesters,world}) {
  const {cars} = life, patrol = cars[7], weather = {night:0,wet:true};
  const speed = patrol.max;
  let t = 0;
  for (const dt of [1/30,.4]) for (const zone of Object.keys(world.gates)) {
    const local = zone === "lab" || zone === "yard";
    const p = {name:zone,provider:local ? "local" : "claude"};
    const stop = local ? {...p,local_available:false} : {...p,rate_limited:true};
    const clear = local ? {...p,local_available:true} : {...p,rate_limited:false};
    const nodes = new Map([[zone,{zone,p}]]);
    const order = () => {
      harvesters.sync([clear],nodes,[{type:"harvest",project:zone,amount:1}]);
      return harvesters.trip(zone);
    };
    function blockRoad() {
      for (const c of cars) { c.d=0; c.wait=180; c.speed=0; }
      patrol.wait=0;
      patrol.d=131;
      patrol.speed=patrol.max=.75;
    }
    function step() {
      harvesters.update(t+=dt,dt);
      life.update(t,dt,weather);
      const truck = harvesters.active;
      if (!truck) return;
      assert.ok(!truck.cargo && !truck.bay.loading && truck.leg!=="unload");
      assert.ok(patrol.g.position.distanceTo(truck.m.g.position)>2.6,zone+" crossed a patrol");
    }
    function until(test) {
      for (let i=0;i*dt<200;i++) {
        if (test()) return;
        step();
      }
      assert.fail(zone+" did not clear the road");
    }
    blockRoad();
    const h = order();
    until(()=>h.atCrossing);
    const start = h.m.g.position.clone();
    assert.ok(patrol.passing && h.i===2 && h.leg==="out");
    harvesters.sync([stop],nodes);
    step();
    assert.ok(cars.every(c=>!Number.isFinite(c.stop)),zone+" held patrols inside the gate");
    harvesters.sync([clear],nodes);
    step();
    assert.ok(h.atCrossing && h.m.g.position.equals(start),"resumed without clearance");
    harvesters.sync([stop],nodes);
    until(()=>h.recall);
    const at = t;
    until(()=>!harvesters.active);
    assert.ok(t-at<8 && h.shutter.scale.z===1,zone+" waited on traffic to retract inside gate");
    assert.ok(cars.every(c=>!Number.isFinite(c.stop)));

    // Allow a fresh order onto the road, then halt on the last spur
    // beyond the fork. A patrol arrives while the pickup is paused.
    const rig = order();
    until(()=>rig.leg==="out" && rig.i===2 && rig.m.g.position.distanceTo(start)>.6);
    harvesters.sync([stop],nodes);
    step();
    assert.ok(cars.every(c=>Number.isFinite(c.stop)),zone+" released traffic on the ramp");
    harvesters.sync([clear],nodes);
    until(()=>rig.leg==="out" && rig.m.g.position.z>17.5);
    harvesters.sync([stop],nodes);
    until(()=>rig.recall);
    blockRoad();
    until(()=>rig.atCrossing || !rig.m);
    assert.ok(rig.m && patrol.passing && patrol.d<patrol.exit);
    const pos = rig.m.g.position;
    assert.ok(Math.abs(pos.z-7)<.061 && Math.abs(pos.x+27)<.061,
      zone+" waited at the field instead of the crossing at "+pos.z);
    assert.ok(Math.cos(rig.m.g.rotation.y)>.99 && !rig.mover.v,"turned instead of backing");
    const waiting = pos.clone();
    until(()=>{
      assert.ok(pos.equals(waiting),"moved into a busy crossing");
      return patrol.d>=patrol.exit;
    });
    until(()=>!harvesters.active);
    step();
    assert.ok(cars.every(c=>!Number.isFinite(c.stop)) && rig.shutter.scale.z===1);
    harvesters.sync([],new Map());
  }
  patrol.max=speed;
  console.log("Gate hold, renewed clearance, empty recall to the stop line and patrol priority passed.");
}
