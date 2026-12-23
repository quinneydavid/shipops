import assert from "node:assert/strict";

// Step the real road network, motor lifts, loaders and both patrol lanes.
// Inputs stay inside this offline simulation and never enter the TV feed.
export function checkTraffic({life, harvesters, world}) {
  let elapsed = 0;
  const {cars} = life;
  const weather = {night:0, wet:false};
  function step(dt) {
    elapsed += dt;
    harvesters.update(elapsed,dt);
    life.update(elapsed,dt,weather);
    for (const car of cars) {
      if (car.wait > 0 || !car.d) continue;
      for (const other of cars) {
        if (car.route !== other.route || other.d <= car.d) continue;
        assert.ok(other.d-car.d >= (car.gap + other.gap)*.5 - .01,"queue overlap");
      }
    }
  }
  for (const zone of Object.keys(world.gates)) {
    weather.wet = zone === "edge" || zone === "yard";
    const p = {name:zone,provider:zone === "lab" ? "local" : "claude"};
    const nodes = new Map([[zone,{zone,p}]]);
    harvesters.sync([p],nodes,[{type:"harvest",project:zone,amount:1}]);
    // A paused lift gives the patrol lanes back. Exercise reacquisition
    // on both bridge approaches with the real cars still in motion.
    if (zone==="edge" || zone==="lab") {
      const local = p.provider==="local";
      for (let i=0; i<36; i++) step(1/30);
      const h = harvesters.active, height = h.m.g.position.y;
      assert.ok(h.leg==="raise" && h.m.g.visible && cars.every(c=>Number.isFinite(c.stop)));
      const stop = local ? {local_available:false} : {pressure:"empty",rate_limited:true};
      harvesters.sync([{...p,...stop}],nodes);
      for (let i=0; i<90; i++) step(1/30);
      assert.ok(cars.every(c=>!Number.isFinite(c.stop)));
      assert.equal(h.m.g.position.y,height);
      const clear = local ? {local_available:true} : {rate_limited:false};
      harvesters.sync([{...p,...clear}],nodes);
      step(1/30);
      assert.ok(cars.every(c=>Number.isFinite(c.stop)));
      assert.ok(h.m.g.position.y>height && !h.hold && !h.pending);
    }
    const start = elapsed;
    let nearest = Infinity, crossed = false;
    const legs = new Set();
    let onTrack = false, atDock = false;
    do {
      step(1/30);
      const h = harvesters.active;
      if (!h) break;
      legs.add(h.leg);
      if (!h.m.g.visible) continue;
      const pos = h.m.g.position;
      if (h.leg === "out") {
        if (pos.x < -26 && pos.z > 8) onTrack = true;
        if (onTrack) {
          assert.ok(cars.every(c=>!Number.isFinite(c.stop)),zone+" patrols stopped again on the field track");
          if (pos.z>18) atDock = true;
        }
      }
      if (pos.x > 0 && pos.x < 9 && Math.abs(pos.z+2)<.1) crossed = true;
      for (const car of cars) {
        const gap = Math.hypot(car.g.position.x-pos.x,car.g.position.z-pos.z);
        nearest = Math.min(nearest,gap);
      }
    } while (elapsed-start < 360);
    console.log(zone,"travel seconds",(elapsed-start).toFixed(1),"nearest patrol",nearest.toFixed(3));
    assert.ok(!harvesters.active && legs.has("unload") && legs.has("lower"),zone+" stalled");
    assert.ok(atDock,zone+" missed the field approach");
    assert.equal(crossed,zone==="edge" || zone==="lab");
    assert.ok(nearest>2.6,zone+" traffic entered Bison clearance");
    harvesters.sync([],new Map());
  }

  // Start a slow westbound patrol just inside its stop line while
  // the loaded rig is leaving the local exchange. It has right of way.
  for (const dt of [1/30, .4]) {
    const p = {name:"onsite",provider:"local"};
    const nodes = new Map([[p.name,{p,zone:"core"}]]);
    harvesters.sync([p],nodes,[{type:"harvest",project:p.name,amount:1}]);
    const truck = harvesters.trip(p.name), patrol = cars[7], priorSpeed = patrol.max;
    for (let i=0;i<5000 && truck.leg!=="back";i++) step(dt);
    assert.ok(truck.leg==="back" && truck.cargo===1);
    for (const c of cars) { c.d=0; c.wait=90; c.speed=0; }
    patrol.wait=0;
    patrol.d=131;
    patrol.speed=patrol.max=1;
    weather.wet=true;
    let stopped=false, crossed=false;
    for (let i=0;i<5000 && harvesters.active;i++) {
      step(dt);
      if (truck.leg!=="back") continue;
      const pos = truck.m.g.position;
      if (patrol.d < patrol.exit) {
        assert.ok(patrol.passing && pos.z>=6.9,"truck entered the turn ahead of a patrol");
        if (pos.z<7.1 && truck.mover.v===0) stopped=true;
      } else if (pos.z<6.9) crossed=true;
      assert.ok(pos.distanceTo(patrol.g.position)>2.6);
    }
    assert.ok(stopped,"return stopped at the fork instead of approaching the junction");
    assert.ok(crossed && !harvesters.active,"return failed to clear the track");
    patrol.max=priorSpeed;
    weather.wet=false;
    harvesters.sync([],new Map());
  }

  // Cancel after the dirt track has reopened. Both approaches must stop
  // again for the return. No load, invented delivery or stranded traffic.
  const p = {name:"abort",provider:"claude"}, node = {p,zone:"core"};
  const nodes = new Map([[p.name,node]]), spend = [{type:"harvest",project:p.name,amount:1}];
  harvesters.sync([p],nodes,spend);
  let cancelled = false, held = false;
  for (let i=0; i<5400; i++) {
    step(.05);
    const h = harvesters.active;
    if (!h) break;
    if (h.leg==="out" && h.m.g.position.z>10 && !cancelled) {
      assert.ok(cars.every(c=>!Number.isFinite(c.stop)));
      harvesters.sync([{...p,power:"OFF"}],nodes);
      cancelled = true;
    }
    if (h.leg==="back") {
      assert.equal(h.cargo,0);
      if (cars.some(c=>Number.isFinite(c.stop))) held = true;
      assert.ok(cars.every(c=>c.g.position.distanceTo(h.m.g.position)>2.6));
    }
  }
  assert.ok(cancelled && held && !harvesters.active);
  assert.ok(cars.every(c=>!Number.isFinite(c.stop)));

  // A project disappearing during the initial road closure frees both lanes.
  harvesters.sync([p],nodes,spend);
  step(.05);
  assert.ok(cars.every(c=>Number.isFinite(c.stop)));
  harvesters.sync([],new Map());
  step(.05);
  assert.ok(cars.every(c=>!Number.isFinite(c.stop)));
  // Two cars arrive at the field turn together. The lead vehicle is
  // already inside braking distance. Let it through, stop its follower
  // and keep that space free even under the preview's 8x time control.
  const [lead,,follower] = cars;
  for (const c of cars) { c.d = 0; c.wait = 60; c.speed = 0; }
  lead.wait = follower.wait = 0;
  lead.d = 87.3;
  follower.d = 83;
  lead.speed = follower.speed = 2;
  weather.wet = false;
  harvesters.sync([p],nodes,spend);
  step(.4);
  assert.ok(lead.passing && !follower.passing);
  const line = follower.stop;
  let stopped = false, resumed = false;
  for (let i=0; i<200; i++) {
    step(.4);
    if (follower.d === line && follower.speed === 0) stopped = true;
    if (stopped && follower.d>line) { resumed = true; break; }
  }
  assert.ok(stopped && resumed);
  harvesters.sync([],new Map());
  console.log("Traffic clears after cancellation, retirement and a close approach at 8x.");
}

// Put a deployment and a harbour pickup on the Bison's actual road.
// Check positions as well as order, including the handoff at each end.
export function checkPriority(game, room, relay, advance) {
  const {units, react, harvesters, world} = room;
  const core = {name:"Core",runs_on:"core",stage:"Building",state:"active",power:"ON",provider:"claude",busyness:"idle"};
  const east = {...core,name:"East",runs_on:"edge"};
  const lab = {...core,name:"Lab",runs_on:"vm-only"};
  const roster = [core,east,lab];
  const trip = () => harvesters.trip(east.name);
  let now = Date.now()+1000, frame = 0, orders = 0;
  Date.now = () => now;
  room.speed(4);
  function step(ms = 50) {
    now += ms;
    advance(ms);
    if (++frame % 300 === 0) game.update(roster);
    const pos = trip()?.m?.g.position;
    if (pos && pos.x > 0 && pos.x < 9 && Math.abs(pos.z+2)<.3) {
      for (const u of units)
        assert.ok(pos.distanceTo(u.m.position)>2.2, "Bison meets a truck on the bridge");
    }
  }
  function spend() {
    game.update(roster,[{type:"harvest",project:east.name,amount:1,id:"pickup"+ ++orders}]);
    step(relay ? 4000 : 50);
  }
  function until(test, reason) {
    for (let i=0; i<3000; i++) {
      if (test()) return;
      step();
    }
    assert.fail(reason+" ("+trip()?.leg+", "+units.map(u=>u.state).join(", ")+")");
  }
  spend();
  until(()=>trip()?.leg==="back" && trip().m.g.position.z<14,"no loaded return");
  react("deploy",lab);
  assert.equal(units.length,3);
  const parked = units.map(u=>u.m.position.clone());
  until(()=>trip()?.m?.g.position.x>5,"return missed the bridge");
  for (const [i,u] of units.entries()) {
    const p = u.m.position;
    assert.equal(p.x,parked[i].x);
    assert.equal(p.z,parked[i].z);
  }
  until(()=>units[0].m.position.x<8,"deployment never released");
  assert.ok(!trip());
  spend();
  assert.equal(trip()?.leg,"queued","lift opened in front of the column");
  until(()=>trip()?.leg==="raise","a returning column starved the pickup");
  assert.ok(units.every(u=>u.state!=="march"),"lift opened before the last vehicle cleared");
  until(()=>trip()?.leg==="harvest","second pickup never reached the dock");

  // Let the returning column clear before testing the flatbed in isolation.
  until(()=>!trip() && units.every(u=>u.state==="rally"),"returning column stalled");
  spend();
  until(()=>trip()?.leg==="harvest","third pickup never reached the dock");
  // The road is free during loading. The loaded Bison waits at the exchange
  // until the flatbed reaches the quay, then the flatbed waits to come home.
  react("image",core);
  until(()=>trip()?.leg==="reverse" && trip().elapsed>5,"Bison did not wait for the flatbed");
  const carrier = units.find(u=>u.state==="quay");
  assert.ok(carrier && carrier.m.position.x<9);
  assert.equal(trip().cargo,1);
  until(()=>trip()?.leg==="back","harbour queue held the road");
  assert.ok(carrier.m.position.z>7 && carrier.m.position.x>9);
  until(()=>!trip() && units.every(u=>u.state==="rally"),"traffic failed to drain");
  assert.equal(units.length,4);
  assert.equal(harvesters.reservedJunctions | harvesters.waitingJunctions,0);

  // A core pickup stays west of the bridge. An unrelated lab flatbed
  // can still reach the quay while the Bison has the western road.
  game.update(roster,[{type:"harvest",project:core.name,amount:1,id:"west"}]);
  step(relay ? 4000 : 50);
  until(()=>harvesters.trip(core.name)?.leg==="out","no western pickup");
  react("image",lab);
  until(()=>units.some(u=>u.state==="quay" && u.m.position.z<world.gates.lab.z),"unrelated lane closed");
  assert.equal(harvesters.trip(core.name)?.leg,"out");
  console.log("Loaded Bison, staggered column and harbour flatbed share the bridge and return to base.");
}

// Reproduce conflicting dispatches on both legs of the bridge. Run with
// the flatbed first on the delayed feed and the column first elsewhere.
export function checkBridgeQueue(game, room, relay, advance) {
  const {units,react,cars} = room;
  const core = {name:"Core",runs_on:"core",stage:"Building",state:"active",power:"ON",busyness:"idle"};
  const lab = {...core,name:"Lab",runs_on:"vm-only"};
  const removed = {...lab,name:"Old depot"};
  const roster = [core,lab,removed];
  let now = Date.now()+1000, frames = 0;
  Date.now = () => now;
  room.speed(relay ? 8 : 4);
  function step(ms=50) {
    now += ms;
    advance(ms);
    if (++frames%300===0) game.update(roster);
  }
  game.update(roster);
  step(relay ? 4000 : 50);
  react(relay ? "image" : "deploy",relay ? core : lab);
  step();
  react(relay ? "deploy" : "image",relay ? lab : core);
  step();
  assert.equal(units.length,4);
  const flatbed = units.find(u=>u.n.p.name===core.name);
  const column = units.filter(u=>u!==flatbed);
  const outbound = new Set(), inbound = new Set(), legs = [];
  for (let i=0;i<4500;i++) {
    step();
    for (const u of units) {
      const p = u.m.position;
      if (p.x<0 || p.x>9 || Math.abs(p.z+2)>.2) continue;
      const leg = u===flatbed ? (u.cargo ? "loaded" : "pickup") : u.state;
      if (legs.at(-1)!==leg) legs.push(leg);
      if (u!==flatbed) (u.state==="march" ? outbound : inbound).add(u);
      for (const other of units) if (other!==u)
        assert.ok(p.distanceTo(other.m.position)>=u.rig.length,"bridge overlap");
    }
    for (const u of column)
      assert.ok(flatbed.m.position.distanceTo(u.m.position)>2.2,"flatbed met the column on the approaches");
    if (units.every(u=>u.state==="rally")) break;
  }
  assert.deepEqual(legs,relay ? ["pickup","march","loaded","home"] : ["march","pickup","home","loaded"]);
  assert.equal(outbound.size,3);
  assert.equal(inbound.size,3);
  assert.ok(units.every(u=>u.state==="rally") && !flatbed.cargo);

  // Repeated deployments use the same apron. Retiring and restoring a
  // queued project must not launch the old order at the replacement.
  step();
  room.speed(8);
  react("deploy",lab);
  react("deploy",removed);
  react("deploy",lab);
  const first = column[0].convoy;
  const waves = new Set();
  game.update([core,lab]);
  step(relay ? 4000 : 50);
  game.update(roster);
  step(relay ? 4000 : 50);
  for (let i=0;i<5000;i++) {
    step();
    let active = null;
    for (const u of units) {
      assert.notEqual(u.n.p.name,removed.name,"retired deployment replayed");
      if (u.state==="rally") continue;
      if (active===null) active = u.convoy;
      assert.equal(u.convoy,active,"second deployment reused occupied unloading spaces");
      waves.add(active);
    }
    if (waves.size===2 && active===null) break;
  }
  assert.equal(waves.size,2);
  assert.ok(waves.has(first));
  assert.ok(units.every(u=>u.state==="rally"));
  step();
  assert.ok(cars.every(c=>!Number.isFinite(c.stop)),"patrol traffic never resumed");
  console.log("Opposing bridge traffic, loaded returns, repeat deployments and retired orders passed.");
}

// Check track contact on the actual Blender pivots, including the road
// beneath the forks. The route origin alone always follows the road.
export function checkSuspension(three, {world,harvesters,life,observe}) {
  const point = new three.Vector3();
  function gap(part,x,y,z) {
    point.set(x,y,z).applyMatrix4(part.matrixWorld);
    return point.y - world.heightAt(point.x,point.z);
  }
  let time = 0;
  const weather = {night:0,wet:false};
  for (const dt of [1/30,.05,.4]) for (const zone of Object.keys(world.gates)) {
    const p = {name:zone,provider:zone === "lab" ? "local" : "claude"};
    const nodes = new Map([[zone,{p,zone}]]);
    harvesters.sync([p],nodes,[{type:"harvest",project:zone,amount:1}]);
    const truck = harvesters.trip(zone);
    let lift = 0, down = false, up = false, lost = 0, buried = 0, fork = Infinity;
    for (let i=0;i*dt<360;i++) {
      if (!(i%12)) observe(0,0,0,[5,15,30][i/12%3],0);
      harvesters.update(time+=dt,dt);
      life.update(time,dt,weather);
      if (truck.leg==="idle") break;
      if (!truck.m) continue;
      const {body} = truck.m;
      if (truck.leg!=="out" && truck.leg!=="back") {
        assert.equal(body.rotation.x,0,"pitch carried into "+truck.leg);
        assert.equal(body.position.y,0);
        continue;
      }
      body.updateWorldMatrix(true,true);
      const root = body.children.find(c=>c.visible);
      const carriage = root.getObjectByName("Carriage");
      const tracks = carriage.parent.children.filter(c=>/^(Right|Left)[ _]/.test(c.name));
      assert.equal(tracks.length,4);
      for (const track of tracks) {
        const contact = Math.min(gap(track,0,-.66,-.84),gap(track,0,-.66,0),gap(track,0,-.66,.84));
        lost = Math.max(lost,contact);
        buried = Math.min(buried,contact);
      }
      lift = Math.max(lift,carriage.position.y);
      for (const side of [-.81,.81]) fork = Math.min(fork,gap(carriage,side,.66,5.03));
      if (truck.leg==="out" && body.rotation.x>.14) down = true;
      if (truck.leg==="back" && truck.cargo && body.rotation.x<-.14) up = true;
    }
    console.log(zone,dt,{lost,buried,fork,lift});
    assert.ok(lost<.02 && buried>-.02,zone+" lost tread contact");
    assert.ok(fork>.02 && lift<1.25,zone+" fork left the guide or struck the road");
    assert.ok(down && up && truck.leg==="idle",zone+" did not finish both grades");
    harvesters.sync([],new Map());
  }

  // Lose the subscription with the edge rig straddling the drain.
  // Freeze the pose across detail changes and then reverse up the grade.
  const p = {name:"East",provider:"claude"};
  const nodes = new Map([[p.name,{p,zone:"edge"}]]);
  harvesters.sync([p],nodes,[{type:"harvest",project:p.name,amount:1}]);
  const h = harvesters.trip(p.name);
  let stopped = null, reversing = false;
  for (let i=0;i<7200 && h.leg!=="idle";i++) {
    observe(0,0,0,i%2 ? 5 : 30,0);
    harvesters.update(time+=.05,.05);
    life.update(time,.05,weather);
    if (!h.m) continue;
    const {body,g} = h.m;
    const carriage = body.children.find(c=>c.visible).getObjectByName("Carriage");
    if (!stopped && h.leg==="out" && carriage.position.y>.5) {
      stopped = {at:g.position.clone(),pitch:body.rotation.x, lift:carriage.position.y};
      harvesters.sync([{...p,rate_limited:true,pressure:"empty"}],nodes);
    }
    if (!stopped) continue;
    if (h.leg==="out") {
      assert.ok(g.position.equals(stopped.at));
      assert.equal(body.rotation.x,stopped.pitch);
      assert.equal(carriage.position.y,stopped.lift);
    } else if (h.leg==="back") {
      assert.ok(h.recall && !h.cargo && g.position.z<=stopped.at.z);
      if (g.position.y>stopped.at.y+.15 && body.rotation.x>.4) reversing = true;
    }
  }
  assert.ok(reversing && h.leg==="idle","recall failed to climb back to the lift");
  console.log("Track contact, fork clearance, cargo return and a paused recall passed.");
}

// Measure the rendered pivots, including detail changes during a stop.
// Turning right advances the left track farther than the right one.
export function checkTracks({harvesters,life,observe}, tv) {
  const p = {name:"Haul",provider:"claude"};
  const nodes = new Map([[p.name,{p,zone:"edge"}]]);
  const weather = {night:0,wet:true}, seen = new Set();
  let t = 0, frames = 0;
  const close = (a,b,what) => assert.ok(Math.abs(a-b)<1e-5,what+" "+a+" vs "+b);
  for (const recall of [true,false]) {
    harvesters.sync([p],nodes,[{type:"harvest",project:p.name,amount:1}]);
    const h = harvesters.trip(p.name);
    let last, stopped = false;
    for (let i=0;i<8000 && h.leg!=="idle";i++) {
      observe(0,0,0,[5,15,30][i%3],0);
      harvesters.update(t+=.05,.05);
      life.update(t,.05,weather);
      if (!h.m?.g.visible) continue;
      const {body,g} = h.m;
      const root = body.children.find(o=>o.visible);
      const tracks = root.getObjectByName("Carriage").parent.children.filter(o=>/^(Left|Right)_/.test(o.name));
      assert.equal(tracks.length,4);
      const now = {pos:g.position.clone(),yaw:g.rotation.y};
      for (const track of tracks) {
        const side = track.position.x < 0 ? "left" : "right";
        const hubs = track.children.filter(o=>o.userData.rollerRadius);
        assert.equal(hubs.length,tv || i%3===2 ? 2 : 4);
        for (const hub of hubs) {
          const travel = hub.rotation.x * hub.userData.rollerRadius;
          now[side] ??= travel;
          close(travel,now[side],"rollers disagree on "+side);
        }
        let belt;
        track.traverse(o=>{ if (o.userData.shoePitch) belt = o; });
        if (hubs.length===2) { assert.ok(!belt); continue; }
        seen.add(i%3===0 ? "near" : "middle");
        const links = now[side]/belt.userData.shoePitch;
        const [half,full] = belt.morphTargetInfluences;
        close(half/2+full,links-Math.floor(links),"shoe phase");
        assert.ok(half>=0 && full>=0 && half+full<=1);
      }
      if (last) {
        const yaw = now.yaw-last.yaw, turn = Math.atan2(Math.sin(yaw),Math.cos(yaw));
        const l = now.left-last.left, r = now.right-last.right;
        close(l-r,2*1.37*turn,"turn");
        if (Math.abs(turn)>.02) seen.add("bend");
        if (Math.abs(turn)<1e-6) {
          const x = now.pos.x-last.pos.x, z = now.pos.z-last.pos.z;
          const forward = x*Math.sin(now.yaw)+z*Math.cos(now.yaw);
          const distance = Math.hypot(x,z) < 1e-8 ? 0 : Math.sign(forward)*now.pos.distanceTo(last.pos);
          close((l+r)*.5*body.scale.x,distance,h.leg+" wheel travel");
          if (h.leg==="back" && h.recall && l<-.01) seen.add("reverse");
          if (h.leg==="back" && h.cargo && l>.01) seen.add("loaded");
          if (h.leg==="reverse" && l<-.01) seen.add("dock");
        }
        if (h.hold>0) { close(l,0,"left slipped"); close(r,0,"right slipped"); frames++; }
      }
      last = now;
      if (recall && !stopped && h.leg==="out" && g.position.x<2) {
        stopped = true;
        harvesters.sync([{...p,rate_limited:true,pressure:"empty"}],nodes);
      }
    }
    assert.equal(h.leg,"idle");
    if (recall) harvesters.sync([{...p,rate_limited:false}],nodes);
  }
  assert.ok(frames>100);
  for (const leg of ["bend","reverse","loaded","dock",...(tv ? [] : ["near","middle"])]) assert.ok(seen.has(leg),leg);
  console.log("Bison tracks held on the bridge, reversed under recall and rolled home loaded.");
}
