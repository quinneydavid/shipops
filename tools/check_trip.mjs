import assert from "node:assert/strict";

function monitorTrip(panel) {
  const follow = {}, title = {}, status = {};
  const row = {hidden:true, querySelector: key => ({b:title, span:status, button:follow})[key]};
  const query = panel.querySelector.bind(panel);
  panel.querySelector = key => key === ".trip" ? row : key === ".trip button" ? follow : query(key);
  return {row,follow,title,status};
}

// Exercise the mounted inspector with the actual Bison, lifts and patrols.
export function checkTrip(game, room, project, panel, relay, advance, tv, watch) {
  const {harvesters, life, target, nodes} = room;
  const {row,follow,title,status} = monitorTrip(panel);
  const p = {...project, provider:"claude", harness:"claude", rate_limited:false, pressure:"normal", login:"ok"};
  const gpu = {...p, name:"onsite", provider:"local", local_available:true};
  const spend = name => ({type:"harvest",project:name,amount:37,id:"trip-"+name});
  const saved = JSON.stringify([p,gpu]);
  let now = Date.now()+1000, t = 0;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const poll = (base, events=[]) => {
    now++;
    game.update([base,gpu],events);
    if (relay) tick(4000);
  };
  const weather = {night:0,wet:true};
  function until(test) {
    for (let i=0; i<8000; i++) {
      if (test()) { tick(50); return; }
      harvesters.update(t+=.05,.05);
      life.update(t,.05,weather,6);
    }
    assert.fail("Timed out waiting for the Bison");
  }
  const inspect = base => room.openPanel(nodes.get(base.name));
  poll(p);
  inspect(p);
  assert.ok(row.hidden);
  poll(p,[spend(p.name),spend(gpu.name)]);
  const truck = harvesters.trip(p.name);
  const other = harvesters.trip(gpu.name);
  inspect(gpu);
  assert.ok(!row.hidden && follow.hidden);
  assert.equal(title.textContent,"Bison · Local GPU");
  if (!relay) assert.equal(status.textContent,"Awaiting dispatch");
  tick(50);
  assert.equal(status.textContent,"Shared road busy");
  assert.ok(follow.hidden);
  until(() => truck.leg==="harvest" && other.leg==="out");
  assert.equal(status.textContent,"Outbound");
  inspect(p);
  assert.equal(title.textContent,"Bison · Exchange");
  assert.equal(status.textContent,"Loading");
  assert.ok(!follow.hidden && harvesters.active===other);
  follow.onclick();
  assert.ok(panel.hidden);
  assert.equal(target.x,truck.m.g.position.x);
  assert.equal(target.z,truck.m.g.position.z);
  // Pick the truck via the scene raycaster. The inspector should leave
  // the camera here, even while the truck is many tiles from its base.
  mounted.updateMatrixWorld(true);
  room.cam.updateMatrixWorld(true);
  const spot = truck.m.g.position.clone();
  spot.y += .45;
  spot.project(room.cam);
  let hit;
  for (const dx of [0,30,-30,60,-60]) {
    hit = room.pickAt((spot.x+1)*960+dx,(1-spot.y)*540);
    if (hit?.kind==="bison") break;
  }
  assert.ok(hit?.kind==="bison" && hit.node===truck.node,"truck picking");
  room.openPanel(hit);
  const atDock = target.clone();
  tick(50);
  assert.ok(target.equals(atDock),"inspecting the Bison pulled the camera home");
  // Let the check expire without a fresh poll while the loader is stopped.
  const limit = {...p,rate_limited:true,pressure:"empty",limit_valid_until:now/1000+5};
  poll(limit);
  assert.equal(status.textContent,"Loading paused");
  const locked = truck.bay.frame;
  assert.match(panel.innerHTML,/Rate limit active/);
  tick(relay ? 1000 : 5000);
  assert.equal(truck.p.rate_limited,undefined);
  assert.equal(truck.bay.frame,locked);
  assert.equal(status.textContent,"Loading paused");
  assert.doesNotMatch(panel.innerHTML,/Rate limit active/);
  until(() => truck.leg==="cancel");
  assert.equal(status.textContent,"Cancelling pickup");
  until(() => truck.leg==="back");
  assert.equal(status.textContent,"Returning empty");
  assert.equal(truck.cargo,0);
  until(() => truck.leg==="idle");
  assert.ok(row.hidden && !harvesters.trip(p.name));
  poll(p,[spend(p.name)]); // replaying the old event cannot dispatch again
  assert.ok(row.hidden);
  inspect(gpu);
  until(() => other.leg==="back");
  assert.equal(status.textContent,"Returning with cargo");
  assert.equal(other.cargo,1);
  until(() => other.leg==="unload");
  assert.equal(status.textContent,"Unloading");
  until(() => other.leg==="idle");
  assert.ok(row.hidden);
  assert.equal(JSON.stringify([p,gpu]),saved);

  window.__shipopsPreview = false;
  inspect(p);
  poll(p,[{...spend(p.name),id:"trip-next"}]);
  until(() => truck.leg==="out");
  const click = follow.onclick;
  tick(45000);
  assert.ok(game.stale && !panel.innerHTML.includes('class="trip"'));
  click();
  assert.ok(!panel.hidden,"expired tracking action moved the camera");
  poll(p);
  assert.ok(!row.hidden && !follow.hidden);
  assert.equal(status.textContent,"Outbound");
  // The inspector follows the selected reservation as earlier customers
  // drop out or dispatch. Do not move the camera to another project's rig.
  const line = Array.from({length:10}, (_,i)=>({...p,name:"line-"+i}));
  const batch = (items,events=[]) => {
    now++;
    game.update([p,...items],events);
    tick(relay ? 4000 : 50);
  };
  batch(line,line.map(q=>spend(q.name)));
  inspect(line[9]);
  assert.equal(status.textContent,"10 of 10 · Bison in use");
  assert.ok(follow.hidden);
  follow.onclick();
  assert.ok(!panel.hidden);
  batch(line.map((q,i)=>i===0 ? {...q,rate_limited:true} : q));
  assert.equal(status.textContent,"9 of 9 · Bison in use");
  const body = truck.m.g;
  until(()=>harvesters.trip(line[1].name)?.leg==="raise");
  assert.equal(status.textContent,"8 of 8 · Bison in use");
  assert.ok(follow.hidden && body.userData.project===line[1].name);
  batch([line[9]]);
  assert.equal(status.textContent,"Lift rising");
  assert.ok(!follow.hidden && body.userData.project===line[9].name);
  assert.equal(harvesters.count,1);
  const rising = harvesters.trip(line[9].name);
  until(()=>rising.elapsed>=1);
  const height = body.position.y;
  batch([{...line[9],rate_limited:true,pressure:"empty"}]);
  assert.equal(status.textContent,"Lift paused");
  assert.ok(life.cars.every(c=>!Number.isFinite(c.stop)));
  batch([{...line[9],rate_limited:undefined,pressure:undefined}]);
  assert.equal(status.textContent,"Lift paused");
  assert.equal(body.position.y,height);
  assert.ok(!follow.hidden);
  until(()=>rising.leg==="lower");
  assert.equal(status.textContent,"Lift descending");
  assert.ok(!rising.cargo && !rising.bay.holder && body.position.y<height);
  batch([line[9]]);
  until(()=>!harvesters.active);
  assert.ok(row.hidden && !body.visible && !harvesters.trip(line[9].name));

  // Interrupt a real transfer, then restore power before the lift closes.
  // Only the gauge light changes. Its measured fill must remain untouched.
  const depot = {name:"depot",runs_on:"core",stage:"Deployed",state:"active",
    provider:"claude",harness:"claude",power:"ON",tokens:423};
  batch([depot],[spend(depot.name)]);
  inspect(depot);
  const arriving = harvesters.trip(depot.name);
  const site = nodes.get(depot.name).site;
  let gauge;
  site.group.traverse(o=>{if (o.material?.name==="Use") gauge=o.material;});
  until(()=>arriving.leg==="unload" && arriving.elapsed>1);
  assert.ok(gauge.emissiveIntensity>2);
  assert.equal(status.textContent,"Unloading");
  const fill = site.group.children.find(c=>c.visible).getObjectByName("Fill");
  const level = fill.scale.y;
  batch([{...depot,power:"OFF"}]);
  assert.equal(status.textContent,"Securing cargo");
  assert.match(panel.innerHTML,/chip cold">Power off/);
  assert.match(panel.innerHTML,/Project state<\/dt><dd>active/);
  assert.doesNotMatch(panel.innerHTML,/class="stage-label".*0%/);
  assert.equal(gauge.emissiveIntensity,0);
  assert.equal(fill.scale.y,level);
  until(()=>arriving.leg==="lower");
  assert.equal(status.textContent,"Lowering with cargo");
  assert.equal(arriving.cargo,1);
  batch([depot]);
  assert.equal(gauge.emissiveIntensity,2);
  until(()=>!harvesters.active);
  assert.ok(row.hidden && !arriving.cargo && !arriving.pending);
  assert.ok(life.cars.every(c=>!Number.isFinite(c.stop)));
  console.log("Inspector, cargo reversal, silo lighting and road release passed.");
  // Following replaces the inspector. Exercise the actual rig through
  // changing conditions without reopening the panel on each poll.
  if (tv) {
    assert.ok(!watch,"Bison controls leaked onto the broadcast");
    return;
  }
  assert.ok(watch?.hidden,"missing Bison follow readout");
  const [source,name,motion,supply] = watch.children;
  const rolling = {...depot, quota_at:Math.floor(now/1000), pressure:"low",
    quota:{five_hour:{used_percentage:40,resets_at:Math.floor(now/1000)+500},
      seven_day:{used_percentage:93.5,resets_at:Math.floor(now/1000)+400}}};
  batch([rolling],[{...spend(depot.name),id:"rolling"}]);
  until(()=>arriving.leg==="out");
  follow.onclick();
  assert.ok(!watch.hidden && panel.hidden);
  assert.equal(name.textContent,depot.name);
  assert.equal(source.textContent,"Bison / Exchange");
  assert.equal(motion.textContent,"Outbound");
  assert.equal(supply.textContent,"7d · 6.5% left");
  const halted = {...depot,rate_limited:true,pressure:"empty",limit_valid_until:now/1000+1};
  batch([halted]);
  assert.equal(motion.textContent,"Pickup on hold");
  assert.equal(supply.textContent,"Rate limited");
  tick(1100);
  assert.equal(motion.textContent,"Pickup on hold");
  assert.equal(supply.textContent,"Pending · Rate limit");
  batch([{...depot,rate_limited:false}]);
  assert.equal(supply.textContent,"");
  until(()=>arriving.leg==="back" && arriving.cargo);
  batch([{...depot,rate_limited:true,pressure:"empty"}]);
  assert.equal(motion.textContent,"Returning with cargo");
  assert.equal(supply.textContent,"Rate limited");
  watch.onclick();
  assert.ok(watch.hidden && !panel.hidden && panel.innerHTML.includes("<h2>depot</h2>"));
  follow.onclick();
  until(()=>!harvesters.active);
  assert.ok(watch.hidden && !name.textContent && !supply.textContent);
  batch([gpu],[{...spend(gpu.name),id:"onsite-watch"}]);
  inspect(gpu);
  until(()=>harvesters.trip(gpu.name).leg==="out");
  follow.onclick();
  assert.equal(source.textContent,"Bison / Local GPU");
  batch([{...gpu,local_available:false}]);
  assert.equal(supply.textContent,"Local GPU offline");
  batch([{...gpu,provider:"claude",harness:"claude"}]);
  assert.ok(watch.hidden && !name.textContent,"a retiring rig kept its old customer");
  watch.onclick();
  assert.ok(panel.hidden);
  until(()=>!harvesters.active);
  // A poll can withdraw the order before its truck is above the shutter.
  batch([depot],[{...spend(depot.name),id:"hidden-lift"}]);
  inspect(depot);
  follow.onclick();
  assert.ok(!watch.hidden && !harvesters.active.m.g.visible);
  now++;
  game.update([p]);
  assert.ok(watch.hidden && !name.textContent,"a withdrawn order lingered until the next frame");
  batch([depot],[{...spend(depot.name),id:"last-watch"}]);
  inspect(depot);
  follow.onclick();
  assert.ok(!watch.hidden);
  tick(45000);
  assert.ok(game.stale && watch.hidden && !name.textContent);
  watch.onclick();
  assert.ok(panel.hidden);
  console.log("Bison follow readout, pending checks, loaded return, reassignment and stale feed passed.");
}

// A second pickup must not take the single track while a rig is already
// waiting to come home. Run both exchange orders against the real lifts.
export function checkReturn(game, room, panel, relay, advance) {
  const {harvesters,nodes} = room;
  const core = {name:"Core",runs_on:"core",stage:"Building",state:"active",power:"ON",provider:"claude"};
  const local = {...core,name:"Local",provider:"local",local_available:true};
  const roster = [core,local], original = JSON.stringify(roster);
  const {row,follow,status} = monitorTrip(panel);
  let now = Date.now()+1000, frames = 0, event = 0;
  Date.now = () => now;
  room.speed(4);
  function step(ms=50) {
    now += ms;
    advance(ms);
    if (++frames%300 === 0) game.update(roster);
  }
  function spend(...names) {
    now++;
    game.update(roster,names.map(project=>({type:"harvest",project,id:"road-"+ ++event,amount:12})));
    step(relay ? 4000 : 50);
  }
  function until(test) {
    for (let i=0;i<2600;i++) {
      if (test()) return;
      step();
    }
    assert.fail("exchange traffic did not clear");
  }
  for (const [first,next] of [[local,core],[core,local]]) {
    spend(first.name);
    spend(next.name, first.name);
    const home = harvesters.trip(first.name), loaded = harvesters.trip(next.name);
    room.openPanel(nodes.get(next.name));
    until(()=>home.leg==="lower");
    assert.ok(loaded.cargo && loaded.leg==="reverse" && loaded.elapsed>=4);
    const pose = loaded.m.g.position.clone();
    const waiting = status.textContent;
    assert.ok(!loaded.bay.moving);
    until(()=>home.leg==="queued");
    // The local lift closes after the exchange has already stepped.
    // Its follow-up must show the outstanding return between frames.
    if (first===local) {
      room.openPanel(nodes.get(first.name));
      assert.equal(status.textContent,"Return has priority");
      assert.ok(follow.hidden);
      room.openPanel(nodes.get(next.name));
    }
    step();
    assert.equal(home.leg,"queued","empty pickup jumped a loaded return");
    assert.equal(loaded.leg,"back");
    assert.equal(loaded.cargo,1);
    assert.equal(waiting,"Waiting for road · loaded");
    assert.ok(harvesters.reservedJunctions && !home.m);
    assert.equal(status.textContent,"Returning with cargo");
    until(()=>loaded.m.g.position.distanceTo(pose)>1);
    until(()=>loaded.leg==="unload");
    assert.ok(!home.m && loaded.cargo>0);
    until(()=>home.leg==="raise");
    assert.ok(!loaded.m && !harvesters.trip(next.name));
    until(()=>!harvesters.trip(first.name));
    assert.equal(harvesters.reservedJunctions | harvesters.waitingJunctions,0);
  }
  // A shortage while docking must rewind the loader before claiming
  // the road. Hold the empty rig in place until the first lift closes.
  spend(local.name);
  spend(core.name,local.name);
  const home = harvesters.trip(local.name), empty = harvesters.trip(core.name);
  room.openPanel(nodes.get(core.name));
  until(()=>home.leg==="back" && empty.leg==="harvest" && empty.bay.frame>60);
  now++;
  game.update([{...core,pressure:"empty",rate_limited:true},local]);
  step(relay ? 4000 : 50);
  until(()=>empty.awaitingRoad);
  assert.equal(status.textContent,"Waiting for road · empty");
  assert.ok(!empty.cargo && !empty.bay.frame && !empty.bay.moving);
  assert.ok(empty.m.g.position.equals(empty.bay.approach));
  until(()=>home.leg==="queued");
  step();
  assert.equal(empty.leg,"back");
  assert.equal(status.textContent,"Returning empty");
  assert.equal(home.leg,"queued");
  until(()=>home.leg==="raise");
  assert.ok(!empty.m && !empty.awaitingRoad);
  until(()=>!harvesters.trip(local.name));
  assert.ok(!harvesters.active && !harvesters.trip(core.name));
  // A slow patrol is already committed to crossing the Bison route.
  // Keep the inspector open through both waits and the intervening pickup.
  function startPatrol() {
    for (const car of room.life.cars) { car.d=0; car.speed=0; car.wait=100; }
    const patrol = room.life.cars[7];
    patrol.wait = 0;
    patrol.d = 131;
    patrol.speed = patrol.max = .76;
  }
  startPatrol();
  spend(local.name);
  const truck = harvesters.trip(local.name);
  room.openPanel(nodes.get(local.name));
  until(()=>truck.leg==="out" && truck.i===2);
  step();
  assert.equal(status.textContent,"Waiting at crossing · empty");
  assert.equal(truck.mover.v,0);
  const stopped = truck.m.g.position.clone();
  let lamp;
  truck.m.g.traverseVisible(o=>{ if (/^Stop[ _]lamp/.test(o.material?.name)) lamp=o.material; });
  assert.ok(lamp);
  const braking = lamp.emissiveIntensity;
  now++;
  frames = 0;   // keep the regular poll, which reports the GPU as available, out of this step
  game.update([core,{...local,local_available:false}]);
  step(relay ? 4000 : 50);
  assert.equal(status.textContent,"Pickup on hold");
  assert.equal(lamp.emissiveIntensity,braking);
  now++;
  game.update(roster);
  step(relay ? 4000 : 50);
  assert.equal(status.textContent,"Waiting at crossing · empty");
  assert.ok(truck.m.g.position.equals(stopped) && !follow.hidden);
  until(()=>truck.m.g.position.distanceTo(stopped)>.15);
  assert.equal(status.textContent,"Outbound");
  assert.ok(lamp.emissiveIntensity<braking);
  until(()=>truck.leg==="back");
  startPatrol();
  until(()=>truck.i===1 && truck.m.g.position.z<13);
  assert.equal(status.textContent,"Returning with cargo");
  until(()=>truck.m.g.position.z<7.1 && truck.mover.v===0);
  assert.equal(status.textContent,"Waiting at crossing · loaded");
  assert.equal(lamp.emissiveIntensity,braking);
  assert.ok(truck.cargo && !follow.hidden);
  until(()=>truck.m.g.position.z<6.9);
  assert.equal(status.textContent,"Returning with cargo");
  assert.ok(lamp.emissiveIntensity<braking);
  assert.equal(truck.cargo,1);
  until(()=>!harvesters.active);
  assert.ok(row.hidden);
  // Core loses supply on the way out. A fresh spend during its recall
  // must queue behind Local, even if Local also refreshes its order.
  spend(core.name,local.name);
  const recalled = harvesters.trip(core.name), queued = harvesters.trip(local.name);
  until(()=>recalled.leg==="out" && recalled.m.g.position.distanceTo(recalled.home)>2);
  now++;
  game.update([{...core,rate_limited:true},local]);
  step(relay ? 4000 : 50);
  until(()=>recalled.recall && recalled.leg==="back");
  spend(core.name,local.name);
  assert.ok(recalled.pending && !queued.m);
  until(()=>recalled.leg==="queued");
  assert.ok(!recalled.m && !queued.m && recalled.shutter.scale.z===1);
  until(()=>!!harvesters.active);
  assert.equal(harvesters.active.p.name,local.name,"a new pickup jumped the older local order");
  assert.equal(recalled.leg,"queued");
  room.openPanel(nodes.get(core.name));
  assert.equal(status.textContent,"Shared road busy");
  assert.ok(follow.hidden);
  until(()=>recalled.leg==="raise");
  assert.equal(status.textContent,"Lift rising");
  assert.ok(!follow.hidden);
  assert.ok(queued.leg==="harvest" || queued.leg==="align");
  until(()=>!harvesters.active);
  assert.ok(!harvesters.trip(core.name) && !harvesters.trip(local.name));
  assert.equal(JSON.stringify(roster),original);
  console.log("Both exchanges clear loaded and cancelled returns before dispatching the empty follow-up.");
}

// A recovery and new usage can arrive in the same journal entry. Exercise
// both an unassigned order and a physical pickup interrupted on the lift.
export function checkBreaker(game, room, panel, relay, advance) {
  const {harvesters, nodes, life} = room;
  const {follow,status} = monitorTrip(panel);
  const base = {name:"Foundry",runs_on:"core",stage:"Building",percent:35,state:"active",
    power:"ON",agents:2,agents_waiting:0,provider:"claude",harness:"claude",login:"ok",rate_limited:false};
  const stopped = {...base,rate_limited:true,pressure:"empty"};
  const peer = {...base,name:"Relay"};
  const spend = (project,id) => ({project:project.name,id,type:"harvest",amount:7});
  const clear = id => ({project:base.name,id,type:"limit-cleared"});
  let now = Date.now()+1000;
  Date.now = () => now;
  function step(ms=50) { now += ms; advance(ms); }
  function frames(n) { for (let i=0; i<n; i++) step(); }
  function poll(project, events=[]) {
    game.update([project,peer],events);
    step(relay ? 4000 : 50);
  }
  // A delayed renderer can consume both observations before drawing a frame.
  function retrip(down, up, events) {
    game.update([down,peer],[]);
    now++;
    poll(up,events);
  }
  const trip = () => harvesters.trip(base.name);
  // A zone move during a recovery must transfer the actual lever stroke.
  // The new lift owns the queue, but cannot start before the breaker closes.
  const clicks = [];
  const cue = room.sound.cue;
  room.sound.cue = (kind, distance) => { if (kind === "breaker") clicks.push(distance); };
  poll(stopped);
  frames(25);
  poll(base,[spend(base,"transfer"),clear("move")]);
  frames(16);
  const prior = nodes.get(base.name);
  const engineer = prior.workers.children[1].userData;
  const elapsed = engineer.c.current.time;
  const queued = trip(), deadline = queued.pendingUntil;
  assert.ok(elapsed>.75 && elapsed<1 && queued.leg==="queued");
  poll({...base,runs_on:"edge"});
  const moved = nodes.get(base.name);
  assert.equal(moved.zone,"edge");
  assert.equal(trip().leg,"queued","zone move bypassed the breaker");
  assert.ok(trip()===queued && trip().pendingUntil===deadline && trip().zone==="edge");
  assert.ok(moved.crew.resetting && moved.crew.workers.parent===moved.g && moved.crew.consoles.parent===moved.g);
  assert.ok(moved.workers.children[1].userData===engineer && room.mixers.has(engineer.c.mixer));
  assert.ok(engineer.c.current.time>elapsed && engineer.c.current.time<elapsed+.1);
  const pos = moved.g.position;
  room.observe(pos.x,pos.y,pos.z,2,0);
  frames(13);
  assert.ok(moved.crew.resetting && !queued.m && !harvesters.reservedJunctions);
  assert.ok(engineer.panel.lever.rotation.x < -2,"lever failed to finish its stroke");
  frames(5);
  assert.equal(queued.leg,"raise");
  assert.equal(queued.home.x,room.world.gates.edge.x);
  assert.ok(clicks.length===1 && clicks[0]<.1,"breaker sound played at the old base or repeated");
  // The relay dish used to obscure the edge lift in Follow Bison.
  room.openPanel(moved);
  follow.onclick();
  room.cam.updateMatrixWorld(true);
  const dish = room.world.supportSites.find(g=>g.name==="Relay post").getObjectByName("Elevation");
  const centre = dish.getWorldPosition(room.target.clone()).project(room.cam);
  assert.ok(Math.abs(centre.x)>.45,"dish spans the lift at "+centre.x);
  // Removal before the truck is visible releases both the lift and crew.
  game.update([],[]);
  step(relay ? 4000 : 50);
  assert.ok(!room.mixers.has(engineer.c.mixer) && !trip() && !harvesters.active);

  poll(stopped);
  const n = nodes.get(base.name);
  room.openPanel(n);
  frames(24);
  // The login works throughout. The crane and drones are still down
  // until the breaker closes, even when no pickup is waiting.
  let alarm;
  n.site.group.traverse(o=>{ if (o.material?.name==="Alarm") alarm=o.material; });
  // A hover card must display the same literal labels as the inspector.
  room.showCard({...n,p:{...n.p,name:"R&D <West>",owner:"O'Neil & Co",
    harness:"A&B",model:'Model "B" <fast>'}},{x:10,y:10});
  assert.match(room.card.innerHTML,/R&amp;D &lt;West&gt;/);
  assert.match(room.card.innerHTML,/O&#39;Neil &amp; Co/);
  assert.match(room.card.innerHTML,/A&amp;B · Model &quot;B&quot; &lt;fast&gt;/);
  room.showCard(n,{x:10,y:10});
  poll(base,[clear("warmup")]);
  frames(30);
  assert.ok(n.crew.resetting && !trip());
  assert.match(panel.innerHTML,/Resetting breaker/);
  assert.match(panel.innerHTML,/Agent sessions<\/dt><dd>2/);
  assert.doesNotMatch(panel.innerHTML,/Agents working/);
  assert.match(room.card.innerHTML,/2 agent sessions.*Resetting breaker/s);
  assert.doesNotMatch(room.card.innerHTML,/ working/);
  assert.equal(n.workers.children[1].userData.panel.colour,0xff9216);
  assert.equal(alarm.emissiveIntensity,0,"base signalled ready during the reset");
  frames(10);
  assert.match(panel.innerHTML,/Agents working<\/dt><dd>2/);
  assert.doesNotMatch(panel.innerHTML,/Resetting breaker/);
  assert.match(room.card.innerHTML,/2 working/);
  assert.doesNotMatch(room.card.innerHTML,/Resetting breaker/);
  assert.equal(n.workers.children[1].userData.panel.colour,0x0ae6ae);
  assert.ok(alarm.emissiveIntensity>0 && alarm.emissive.getHex()===0x48ffcc);
  assert.ok(n.crew.mode==="reset" && !n.crew.resetting && clicks.length===2);
  // The previous breaker already closed, but its animation is still playing.
  retrip(stopped,base,[spend(base,"first"),clear("restore")]);
  assert.equal(n.crew.mode,"reset");
  assert.equal(trip().leg,"queued","truck rose before the engineer closed the breaker");
  const lead = n.workers.children[1].userData;
  assert.ok(n.crew.resetting && lead.c.current.time<.1 && lead.panel.lever.rotation.x===-.185);
  assert.equal(status.textContent,"Waiting for breaker");
  assert.ok(follow.hidden && !harvesters.active && !harvesters.reservedJunctions);
  frames(24);
  assert.equal(trip().m,null);
  assert.ok(n.workers.children[0].position.y < -.21);
  assert.ok(lead.panel.lever.rotation.x < -1 && clicks.length===2);
  assert.match(panel.innerHTML,/Resetting breaker/);
  frames(10);
  assert.doesNotMatch(panel.innerHTML,/Resetting breaker/);
  assert.equal(clicks.length,3,"the next stroke must click once");
  room.sound.cue = cue;
  const truck = trip();
  assert.equal(truck.leg,"raise");
  assert.equal(status.textContent,"Lift rising");
  assert.ok(!follow.hidden && !truck.pending);
  frames(17);
  const y = truck.m.g.position.y;
  poll(stopped);
  frames(110);
  assert.ok(truck.hold>5 && truck.hold<6);
  poll(base,[clear("again")]);
  frames(24);
  assert.equal(truck.leg,"raise","breaker time counted towards a cancellation");
  assert.equal(truck.m.g.position.y,y);
  assert.equal(status.textContent,"Waiting for breaker");
  assert.ok(!follow.hidden && life.cars.every(c=>!Number.isFinite(c.stop)));
  frames(12);
  assert.ok(truck.m.g.position.y>y && !truck.pending && !truck.recall);
  assert.equal(status.textContent,"Lift rising");

  // Advance road traffic on its own between observations.
  let t = 0;
  const weather = {night:0,wet:false};
  function until(done) {
    for (let i=0; i<8000; i++) {
      if (done()) return;
      harvesters.update(t+=.05,.05);
      life.update(t,.05,weather,6);
    }
    assert.fail("Bison failed to reach the next stop");
  }
  frames(30);
  until(()=>truck.leg==="harvest" && truck.bay.frame>60);
  function quota(used) {
    return {...base,quota_at:now/1000,pressure:used===100?"empty":"normal",
      quota:{five_hour:{used_percentage:used,resets_at:now/1000+300}}};
  }
  poll(quota(100));
  const {frame,angle} = truck.bay;
  poll(quota(3),[{type:"quota-reset",project:base.name,id:"refill"}]);
  frames(23);
  assert.equal(status.textContent,"Waiting for breaker");
  assert.ok(!truck.bay.moving && truck.bay.angle===angle && truck.bay.frame===frame);
  // Interrupt the next stroke before closure. A repeat healthy reading
  // during the new stroke must neither release nor restart the loader.
  retrip(quota(100),quota(3),[{type:"quota-reset",project:base.name,id:"next-refill"}]);
  frames(15);
  poll({...quota(3),agents:4});
  frames(8);
  const joining = n.workers.children[3].userData;
  assert.equal(joining.c.current.time,lead.c.current.time);
  assert.equal(joining.panel.lever.rotation.x,lead.panel.lever.rotation.x);
  assert.equal(status.textContent,"Waiting for breaker");
  assert.ok(!truck.bay.moving && truck.bay.angle===angle && truck.bay.frame===frame);
  frames(11);
  assert.ok(truck.bay.moving && truck.bay.frame>frame);
  until(()=>truck.leg==="reverse");
  poll(stopped);
  poll(base,[clear("loaded")]);
  assert.equal(status.textContent,"Leaving with cargo");
  assert.ok(truck.cargo && truck.bay.moving);
  frames(61);
  until(()=>truck.leg==="idle");
  assert.ok(!trip(),"recovery fabricated a second order");

  // The dispatch keeps the deadline of the original probe. It cannot
  // claim the lift if that observation expires during the reset.
  poll(stopped);
  const expires = now/1000 + (relay ? 4 : 0) + 1;
  poll(base,[{...spend(base,"expiring"),probe_at:expires-900},clear("short")]);
  assert.equal(trip().leg,"queued");
  frames(38);
  assert.ok(!trip() && !harvesters.active);

  // A peer sharing the same exchange can leave during this reset.
  poll(stopped);
  poll(base,[spend(base,"retry"),spend(peer,"ready"),clear("shared")]);
  assert.equal(trip().leg,"queued");
  assert.equal(status.textContent,"Waiting for breaker");
  assert.equal(harvesters.active,harvesters.trip(peer.name));
  assert.equal(harvesters.active.leg,"raise");
  assert.equal(harvesters.count,1);
  poll(stopped);
  assert.ok(!trip(),"renewed outage failed to cancel the queued pickup");
  poll(base,[clear("no-order")]);
  frames(40);
  assert.ok(!trip());
  // With no engineer on shift, only the other truck delays the pickup.
  poll({...stopped,agents:1});
  poll({...base,agents:1},[clear("solo"),spend(base,"solo-order")]);
  assert.equal(status.textContent,"Bison in use");
  assert.equal(n.crew.mode,"work");
  assert.equal(trip().bay.queue.length,1);
  console.log("Breaker timing, lift, exchange, loaded return, order expiry and shared dispatch passed.");
}

// Retain only the command tabs and supply cards in the scene's minimal DOM.
export function monitorSupply() {
  const board = {};
  const create = document.createElement;
  document.createElement = tag => {
    const el = create(tag);
    const append = el.append;
    el.append = function(...children) {
      append.apply(this,children);
      if (this.className === "wr-haul") this.children.push(...children);
      for (const child of children) {
        if (child.className !== "wr-records") continue;
        board.rows = child;
        Object.defineProperty(child,"textContent",{set() { this.children.length = 0; }});
        child.appendChild = item => child.children.push(item);
      }
    };
    el.setAttribute = (key,value) => {
      if (key === "data-mode") board[value] = el;
      if (key === "data-project") el.project = value;
      if (key === "data-rank") el.appendChild = item => el.children.push(item);
    };
    return el;
  };
  return board;
}

export function checkSupplyTrips(game,room,panel,relay,advance,board) {
  const {status,follow} = monitorTrip(panel);
  window.__shipopsPreview = false;
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = (ms=50) => { now+=ms; advance(ms); };
  const poll = (rows,events=[]) => {
    now++;
    game.update(rows,events);
    tick(relay ? 4000 : 50);
  };
  const p = {name:"Echo",stage:"Building",power:"ON",state:"active",runs_on:"core",
    provider:"claude",harness:"claude",probe_at:now/1000,tokens:7};
  const a = {...p,name:"Forge"}, b = {...p,name:"Relay"};
  const local = {...p,name:"Depot",provider:"local",local_available:true};
  const rows = [p,a,b,local];
  const spend = r => ({project:r.name,type:"harvest",amount:7,id:"first-"+r.name});
  const card = r => board.rows.children.find(item => item.project === r.name);
  const trip = r => card(r)?.children.find(child => child.className === "wr-haul" && !child.hidden);
  const label = r => trip(r)?.children[1].textContent;
  board.Supply.onclick();
  poll(rows);
  assert.ok(card(p) && !trip(p),"a total alone cannot dispatch a Bison");
  poll(rows,rows.map(spend));
  assert.equal(label(p),"Lift rising");
  assert.equal(trip(p).children[0].textContent,"Bison · Exchange");
  assert.equal(label(a),"1 of 2 · Bison in use");
  assert.equal(label(b),"2 of 2 · Bison in use");
  assert.equal(trip(local).children[0].textContent,"Bison · Local GPU");
  assert.equal(label(local),"Shared road busy");
  assert.ok(trip(p).children[2].hidden && trip(b).children[2].hidden);
  card(b).onclick();
  assert.ok(!panel.hidden && follow.hidden);
  assert.equal(status.textContent,label(b));
  const line = trip(p);
  let writes = 0;
  Object.defineProperty(line.children[1],"textContent",{set() { writes++; }});
  for (let i=0;i<10;i++) tick();
  assert.equal(writes,0);
  assert.equal(trip(p),line);
  poll(rows,[{...spend(p),id:"second"}]);
  assert.equal(trip(p).children[2].hidden,false);
  const blocked = [{...p,rate_limited:true},{...a,power:"OFF"},b,local];
  poll(blocked);
  assert.equal(label(p),"Lift paused");
  assert.ok(trip(p).children[2].hidden && !trip(a));
  assert.equal(label(b),"Bison in use");
  assert.equal(label(local),"Shared road busy");
  assert.equal(status.textContent,label(b));
  for (let i=0;i<200 && !label(b)?.includes("Lift");i++) tick();
  assert.equal(label(b),"Lift rising");
  assert.equal(status.textContent,label(b));
  assert.ok(!follow.hidden && !trip(p));
  assert.equal(label(local),"Shared road busy");
  const gap = [...blocked];
  gap[2] = {...b,tokens:undefined};
  poll(gap);
  assert.equal(label(b),"Lift rising");
  assert.ok(!card(b).children.some(child => child.className === "wr-usage"));
  board.Map.onclick();
  for (let i=0;i<45;i++) tick();
  board.Supply.onclick();
  assert.equal(label(b),"Outbound");
  assert.equal(status.textContent,label(b));
  tick(46000);
  assert.ok(game.stale && !board.rows.children.length);
  poll(gap);
  assert.equal(label(b),"Outbound");
  assert.equal(room.harvesters.trip(a.name),null);
  // Move both real rigs through the dock without changing the feed clock.
  // Once loaded, loss of supply cannot cancel cargo already coming home.
  const weather = {night:0,wet:false};
  let t = 0;
  function until(test) {
    for (let i=0;i<8000;i++) {
      if (test()) { tick(); return; }
      room.harvesters.update(t+=.05,.05);
      room.life.update(t,.05,weather,6);
    }
    assert.fail("Timed out waiting for the Bison");
  }
  const truck = room.harvesters.trip(b.name);
  until(() => truck.leg === "back");
  assert.equal(label(b),"Returning with cargo");
  poll([gap[0],gap[1],{...gap[2],rate_limited:true},local]);
  assert.equal(label(b),"Returning with cargo");
  assert.equal(status.textContent,label(b));
  poll(gap);
  until(() => truck.leg === "idle");
  assert.ok(!trip(b));
  assert.equal(card(b).children.find(c => c.className === "wr-standby").textContent,"Rate limit");
  poll([gap[0],gap[1],{...gap[2],rate_limited:false},local]);
  assert.ok(!card(b),"an explicit clear left an empty card after parking");
  poll([{...p,rate_limited:false},a,gap[2],local],[{...spend(b),id:"third"}]);
  assert.ok(trip(b));
  const last = room.harvesters.trip(b.name);
  until(() => last.leg === "idle");
  assert.ok(!card(b),"a finished trip with no other readings left an empty card");
  assert.ok(card(p) && card(local));
  console.log("Supply cards track queues, measured follow-ups, recall, loaded returns and feed expiry.");
}
