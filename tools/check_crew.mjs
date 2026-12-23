import assert from "node:assert/strict";

// Run against the actual character, action, lamp and panel GLBs at both
// quality levels. Keep the injected readings out of all published demo data.
export function checkCrew(three, game, room, projects, tick) {
  const {Vector3, Box3} = three;
  const project = {...projects[0], provider:"claude", agents:8, agents_waiting:0, pressure:"normal",
    stage:"Building", percent:84, vcpu:32, memory_gib:64};
  const local = {...projects[1], provider:"local", local_available:true, agents:2, agents_waiting:0};
  const update = (patch, event) => game.update([{...project,...patch},local],
    event ? [{type:event,project:project.name}] : []);
  const advance = n => { for (let i=0; i<n; i++) tick(); };
  update({});
  advance(45);
  const n = room.nodes.get(project.name);
  const {workers, consoles} = n.crew;
  assert.equal(workers.children.length,8);
  assert.equal(consoles.children.length,4);
  const [drone, engineer] = workers.children;
  const {panel, c} = engineer.userData;
  assert.ok(panel.lamps.length > 0);
  // Ignore transparent selection rings. Measure the actual animated meshes,
  // including the tool that used to cross the housing when a signal ended.
  const hand = engineer.getObjectByName("LeftForearm");
  const solid = (root, skip=null) => {
    const box = new Box3();
    root.traverseVisible(m => {
      if (m.isMesh && !m.material?.transparent && m.parent !== skip)
        box.union(new Box3().setFromObject(m,true));
    });
    assert.ok(!box.isEmpty());
    return box;
  };
  const checkOperator = () => {
    n.g.updateWorldMatrix(true,true);
    // Only the gloved arm may enter the lever envelope during a pull.
    const pull = c.current===c.actions.reset && c.current.time>=.45 && c.current.time<=1.9;
    const person = solid(engineer,pull ? hand : null);
    const interlock = solid(pull ? panel.rig.getObjectByName("Interlock") : panel.rig);
    assert.ok(person.min.z > interlock.max.z, "engineer crosses console during "+n.crew.mode+" at "+c.current.time);
    // The glove reaches over the enclosure. Its bounds may overlap the
    // overall box, so test against individual faces of the housing.
    if (pull) {
      const arm = solid(hand);
      const faces = (root,box) => {
        const list = [];
        root.traverseVisible(m => {
          if (!m.isMesh) return;
          const {index,attributes:{position}} = m.geometry;
          const vertex = i => new Vector3().fromBufferAttribute(position,index ? index.getX(i) : i).applyMatrix4(m.matrixWorld);
          for (let i=0; i<(index || position).count; i+=3) {
            const tri = new three.Triangle(vertex(i),vertex(i+1),vertex(i+2));
            if (box.intersectsTriangle(tri)) list.push(tri);
          }
        });
        return list;
      };
      if (arm.intersectsBox(interlock)) {
        const housing = faces(panel.rig.getObjectByName("Interlock"),arm);
        const ray = new three.Ray(), point = new Vector3();
        const edge = (a,b,t) => {
          ray.origin.copy(a);
          ray.direction.subVectors(b,a).normalize();
          return ray.intersectTriangle(t.a,t.b,t.c,false,point) && point.distanceTo(a) <= b.distanceTo(a);
        };
        const crosses = (u,v) => edge(u.a,u.b,v) || edge(u.b,u.c,v) || edge(u.c,u.a,v);
        for (const u of faces(hand,interlock)) {
          assert.ok(!housing.some(v=>crosses(u,v)||crosses(v,u)), "glove crosses housing at "+c.current.time);
        }
      }
    }
    assert.ok(person.max.z < n.g.position.z+3.05*n.g.scale.z, "engineer enters rally lane");
  };
  const inspect = () => {
    n.g.updateWorldMatrix(true,true);
    const hall = solid(n.body);
    const fixtures = n.site.group.children.find(g=>g.visible).children.filter(g=>g.visible).map(g=>solid(g));
    let previous = null;
    for (let i=0; i<workers.children.length; i+=2) {
      const air = new Box3().setFromObject(workers.children[i],true);
      const consoleBox = new Box3().setFromObject(consoles.children[i/2],true);
      assert.ok(air.max.z < consoleBox.min.z, "rotor/console clearance "+(consoleBox.min.z-air.max.z));
      const person = solid(workers.children[i+1]);
      assert.ok(air.max.z < person.min.z, "rotor/engineer clearance");
      const pair = air.union(person).union(consoleBox);
      if (previous) assert.ok(previous.max.x < pair.min.x, "neighbouring stations overlap");
      assert.ok(pair.min.z > hall.max.z, "crew crosses server hall");
      assert.ok(fixtures.every(box=>!pair.intersectsBox(box)), "crew crosses site equipment");
      previous = pair;
    }
  };
  inspect();
  // Inspect the closest pair at full detail through the radio call,
  // landing and reset. Both inside rotors move toward the same gap.
  const apron = n.g.localToWorld(new Vector3(-1.22,.55,2.42));
  room.observe(apron.x,apron.y,apron.z,n.g.scale.x,.41);
  advance(3);
  const inner = [workers.children[0],workers.children[2]];
  for (const [j,w] of inner.entries()) {
    w.position.x = w.userData.station + (j ? -.19 : .19);
    w.rotation.y = Math.PI + (j ? -1 : 1)*.79;
  }
  inspect();
  for (const w of inner) { w.position.x = w.userData.station; w.rotation.y = Math.PI; }
  // Exercise a complete signal and the turn back to work, with both
  // actions blended. The closest approach happens after the gesture.
  n.crew.rehearse("signal");
  for (let frame=0; frame<220; frame++) {
    tick();
    checkOperator();
    if (frame%20===0) inspect();
  }
  n.crew.rehearse(null);
  const cues = [];
  room.sound.cue = (name,distance) => {
    assert.ok(Number.isFinite(distance) && distance >= 0);
    cues.push(name);
  };
  // A completed turn must not make the engineer and drone disappear.
  // The other six workers keep their active rigs and the same mixers.
  const original = workers.children.slice();
  update({agents_waiting:2,prs_waiting:0,needs_count:0,dispatches:[]});
  advance(120);
  assert.equal(workers.children.length,8);
  assert.match(n.decision,/2 agents.*input/);
  const waiting = workers.children[7].userData;
  assert.equal(waiting.c.current, waiting.c.actions.radio);
  assert.equal(waiting.panel.colour,0x56cdff);
  assert.equal(c.current,c.actions.work);
  assert.equal(panel.colour,0);
  assert.ok(workers.children[6].position.y < -.21 && drone.position.y > .3);
  inspect();
  update({agents_waiting:2});
  advance(805);
  assert.deepEqual(cues,["radio"]);
  update({agents_waiting:0});
  advance(100);
  for (let i=0; i<8; i++) assert.equal(workers.children[i], original[i]);
  assert.equal(waiting.c.current,waiting.c.actions.work);
  assert.ok(workers.children[6].position.y>.3);
  assert.equal(waiting.panel.colour,0);
  cues.length = 0;
  // If a shortage affects the working pair, the waiting pair must
  // neither call in a second alarm nor reach for the reset lever.
  update({agents_waiting:2,pressure:"empty"});
  advance(100);
  assert.equal(waiting.c.current,waiting.c.actions.idle);
  assert.equal(waiting.panel.colour,0x56cdff);
  assert.equal(panel.colour,0xff2110);
  update({agents_waiting:2,pressure:"normal",quota:{five_hour:{used_percentage:5}}},"quota-reset");
  advance(82);
  assert.ok(c.current===c.actions.reset);
  assert.equal(waiting.c.current,waiting.c.actions.idle);
  assert.equal(waiting.panel.lever.rotation.x,-.185);
  assert.ok(workers.children[6].position.y < -.21);
  update({agents_waiting:0});
  advance(115);
  assert.deepEqual(cues,["radio","breaker"]);
  cues.length = 0;
  update({pressure:"low"});
  advance(10);
  assert.equal(c.current.timeScale,1.25);
  update({pressure:"critical"});
  advance(42);
  assert.equal(c.current,c.actions.signal);
  assert.equal(workers.children[3].userData.c.current.timeScale,1.65);
  update({pressure:"empty",rate_limited:true});
  advance(96);
  assert.equal(c.current,c.actions.radio);
  assert.ok(drone.position.y < -.21);
  inspect();
  assert.ok(room.nodes.get(local.name).workers.children[0].position.y > .3);
  update({rate_limited:true},"quota-reset");
  advance(4);
  assert.equal(n.crew.mode,"stop");
  update({pressure:undefined});
  advance(20);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(panel.colour,0);
  assert.ok(drone.position.y < -.21);
  update({rate_limited:false},"limit-cleared");
  let gap=0, samples=0;
  for (let i=0; i<195; i++) {
    if (i===52) update({rate_limited:false},"limit-cleared");
    tick();
    checkOperator();
    if (c.current === c.actions.reset && c.current.time >= .75 && c.current.time <= 1.5) {
      const grip=panel.lever.localToWorld(new Vector3(0,.261,0));
      const glove=hand.localToWorld(new Vector3(0,-.321,0));
      gap=Math.max(gap,glove.distanceTo(grip)/(n.g.scale.x*panel.rig.scale.x));
      samples++;
      assert.ok(drone.position.y < -.21);
    }
  }
  assert.ok(samples >= 18 && gap < .045, "glove misses lever by "+gap+" m over "+samples+" samples");
  assert.deepEqual(cues,["warning","radio","breaker"]);
  assert.equal(n.crew.mode,"work");
  assert.ok(drone.position.y > .3);
  update({prs_waiting:1});
  advance(13);
  assert.equal(c.current,c.actions.radio);
  update({prs_waiting:1});
  advance(810);
  assert.deepEqual(cues,["warning","radio","breaker","radio"]);
  // A cleared API limit cannot restore an exhausted quota. Keep the stop
  // across shift changes, even if no workers remain during the missing poll.
  update({pressure:"empty",rate_limited:true,quota:{five_hour:{used_percentage:100}}});
  advance(5);
  update({pressure:undefined,quota:undefined,rate_limited:false},"limit-cleared");
  advance(100);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(panel.colour,0);
  assert.ok(drone.position.y < -.21);
  update({power:"OFF",pressure:undefined,quota:undefined});
  assert.ok(!workers.children.length && !consoles.children.length && !room.mixers.has(c.mixer));
  update({agents:3,agents_waiting:3,pressure:undefined,quota:undefined});
  assert.equal(workers.children.length,3);
  advance(100);
  assert.equal(workers.children[1].userData.c.current,workers.children[1].userData.c.actions.idle);
  assert.ok(workers.children[0].position.y < -.21);
  assert.equal(n.crew.mode,"unknown");
  update({pressure:undefined,quota:undefined});
  advance(5);
  assert.equal(n.crew.mode,"unknown");
  // A paused browser can outlive the journal. Remember which window
  // stopped this crew even if the next feed has only its sibling.
  update({pressure:"normal",quota:{seven_day:{used_percentage:23}}});
  advance(5);
  assert.equal(n.crew.mode,"unknown");
  update({pressure:"normal",quota:{five_hour:{used_percentage:3}}},"quota-reset");
  advance(5);
  assert.equal(n.crew.mode,"reset");
  advance(195);
  assert.equal(n.crew.mode,"work");
  update({rate_limited:true,pressure:"empty"});
  update({pressure:"normal"});
  advance(5);
  assert.equal(n.crew.mode,"unknown");
  update({provider:"local",local_available:true});
  advance(5);
  assert.equal(n.crew.mode,"work");
  const before = JSON.stringify(n.p);
  for (const action of ["signal","stop","radio","reset","resume"]) {
    game.rehearse(action);
    advance(5);
    assert.equal(n.crew.mode,action === "resume" ? "work" : action);
    assert.equal(JSON.stringify(n.p),before);
  }
  console.log("Crew signal, dropout, independent local GPU, restart and clearance passed. Max grip gap in metres",gap);
}

export function checkHandoff(game, room, project, controls, panel, tick) {
  const update = patch => {
    game.update([{...project,agents:12,agents_waiting:2,needs_count:0,prs_waiting:0,
      dispatches:[],pressure:"normal",...patch}]);
    for (let i=0; i<95; i++) tick();
  };
  const orders = controls.find(c=>c.textContent.startsWith("Needs you"));
  update({});
  const n = room.nodes.get(project.name);
  assert.equal(orders.textContent,"Needs you · 1");
  assert.ok(!orders.hidden);
  assert.equal(n.workers.children.length,8);
  assert.equal(n.workers.children[7].userData.panel.colour,0x56cdff);
  orders.onclick();
  assert.match(panel.innerHTML,/Agents working<\/dt><dd>10/);
  assert.match(panel.innerHTML,/Agents awaiting input<\/dt><dd>2/);
  update({prs_waiting:1,needs_count:2});
  assert.equal(orders.textContent,"Needs you · 1");
  assert.match(n.decision,/approval/);
  update({agents:1,agents_waiting:1});
  assert.match(n.decision,/One agent is waiting/);
  assert.ok(n.workers.children[0].position.y < -.21);
  assert.ok(!controls.find(c=>c.textContent==="Service crew").hidden);
  update({agents:1,agents_waiting:0});
  assert.ok(orders.hidden && n.workers.children[0].position.y>.3);
  update({agents:1,agents_waiting:undefined});
  assert.ok(orders.hidden && !n.workers.children.length);
  assert.doesNotMatch(panel.innerHTML,/Agents working|Agents awaiting input/);
  console.log("Visible cap, exact inspector counts, owner decisions, single drone and missing split passed.");
}

// A VM session count survives an independent supply check going missing.
// The apron, inspector, stationary hover card and ticker must agree.
export function checkStandby(game, room, project, panel, controls, ticker, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const order = controls.find(b => b.textContent.startsWith("Needs you"));
  const base = {...project, provider:"claude", harness:"claude", login:undefined,
    agents:6,agents_waiting:0,needs_count:0,prs_waiting:0,dispatches:[],busyness:"light",
    pressure:"normal",quota_at:now,quota:{five_hour:{used_percentage:35,resets_at:now+600}}};
  const spoken = [];
  room.sound.speak = text => spoken.push(text);
  const poll = (patch,events=[]) => {
    const p = {...base,...patch}, saved=JSON.stringify(p);
    game.update([p],events);
    now += 4;
    advance(4000);
    assert.equal(JSON.stringify(p),saved);
  };
  poll({rate_limited:true,pressure:"empty"});
  const n = room.nodes.get(base.name);
  room.openPanel(n);
  room.showCard(n,{x:10,y:10});
  assert.doesNotMatch(panel.innerHTML,/Agents working/);
  assert.match(panel.innerHTML,/Rate limit active/);
  assert.match(panel.innerHTML,/65% left/);
  assert.match(ticker.innerHTML,/rate limited/);
  assert.doesNotMatch(ticker.innerHTML,/quota empty/);
  // With pressure forced to empty, a changing balance must refresh the
  // ticker even when the rate limit and the crew status stay unchanged.
  poll({rate_limited:true,pressure:"empty",quota:{five_hour:{used_percentage:100,resets_at:now+100}}});
  assert.match(ticker.innerHTML,/rate limited/);
  assert.match(ticker.innerHTML,/quota empty/);
  assert.match(panel.innerHTML,/Rate limit active · Quota exhausted/);
  assert.match(room.card.innerHTML,/Rate limited · Quota exhausted/);
  assert.equal(n.crew.awaiting,"");
  poll({rate_limited:true,pressure:"empty",quota:{five_hour:{used_percentage:99.998,resets_at:now+100}}});
  assert.match(ticker.innerHTML,/rate limited/);
  assert.doesNotMatch(ticker.innerHTML,/quota empty/);
  assert.match(panel.innerHTML,/&lt;0.01% left/);
  assert.doesNotMatch(panel.innerHTML,/Quota exhausted/);
  poll({pressure:"empty",quota:{five_hour:{used_percentage:100,resets_at:now+100}}});
  assert.match(ticker.innerHTML,/quota empty/);
  assert.doesNotMatch(ticker.innerHTML,/rate limited/);
  assert.match(panel.innerHTML,/Quota exhausted/);
  poll({login:"needs_login",rate_limited:true,pressure:"empty"});
  poll({});
  assert.equal(n.crew.mode,"unknown");
  assert.ok(order.hidden);
  assert.match(panel.innerHTML,/Crew on standby/);
  assert.match(panel.innerHTML,/Login · Rate limit/);
  assert.match(panel.innerHTML,/Agent sessions<\/dt><dd>6/);
  assert.doesNotMatch(panel.innerHTML,/Agents working|Supply link cut|Rate limit active/);
  assert.match(room.card.innerHTML,/Crew on standby/);
  assert.doesNotMatch(room.card.innerHTML,/ working/);
  assert.doesNotMatch(ticker.innerHTML,/rate limited|quota empty|supply link cut/);
  poll({login:"ok",agents_waiting:2});
  // A healthy authentication link cannot give the whole base an
  // all-clear while a separate rate-limit check is still missing.
  let alarm;
  n.site.group.traverse(o=>{ if (o.material?.name==="Alarm") alarm = o.material; });
  assert.ok(room.supply.line.visible && room.supply.line.material.color.getHex()===0x48ffcc);
  assert.equal(alarm.emissiveIntensity,0,"standby flashed a green base beacon");
  assert.match(ticker.innerHTML,/checks pending · Rate limit/);
  assert.doesNotMatch(ticker.innerHTML,/checks pending · Login/);
  assert.match(room.card.innerHTML,/Crew on standby<br>Pending · Rate limit/);
  assert.match(panel.innerHTML,/Agents awaiting input<\/dt><dd>2/);
  assert.ok(!order.hidden && order.textContent==="Needs you · 1");
  assert.match(panel.innerHTML,/Crew on standby/);
  assert.doesNotMatch(panel.innerHTML,/Login · Rate limit/);
  poll({rate_limited:false,login:"ok"});
  assert.equal(n.crew.mode,"work");
  assert.match(panel.innerHTML,/Agents working<\/dt><dd>6/);
  assert.match(room.card.innerHTML,/6 working/);
  assert.ok(alarm.emissiveIntensity > 0 && alarm.emissive.getHex()===0x48ffcc);
  assert.doesNotMatch(ticker.innerHTML,/checks pending/);
  assert.doesNotMatch(room.card.innerHTML,/Rate limit/);
  assert.doesNotMatch(panel.innerHTML,/Crew on standby/);
  poll({provider:"local",local_available:false,quota:undefined,pressure:undefined});
  assert.match(panel.innerHTML,/Local GPU offline/);
  assert.match(ticker.innerHTML,/local GPU offline/);
  poll({provider:"local",quota:undefined,pressure:undefined});
  assert.match(panel.innerHTML,/Crew on standby/);
  assert.doesNotMatch(ticker.innerHTML,/local GPU offline/);
  assert.equal(n.crew.standby,"Local GPU");
  assert.match(ticker.innerHTML,/checks pending · Local GPU/);
  assert.match(room.card.innerHTML,/Crew on standby.*Local GPU/s);
  poll({provider:"local",agents:undefined,agents_waiting:undefined,quota:undefined});
  assert.doesNotMatch(panel.innerHTML,/Crew on standby|Agents working/);
  assert.match(panel.innerHTML,/Awaiting fresh checks<\/b>Local GPU/);
  assert.match(room.card.innerHTML,/Awaiting supply checks/);
  assert.equal(n.crew.standby,"");
  poll({});
  assert.match(panel.innerHTML,/Agents working/);
  assert.ok(order.hidden && !room.harvesters.active && !spoken.length);
  // Clearing a five-hour window cannot clear an exhausted weekly window.
  poll({pressure:"empty",quota:{seven_day:{used_percentage:100,resets_at:now+600}}});
  poll({});
  assert.equal(n.crew.standby,"Seven-day quota");
  assert.match(panel.innerHTML,/65% left/);
  assert.doesNotMatch(panel.innerHTML,/Agents working|Quota exhausted/);
  poll({agents_waiting:6});
  assert.equal(n.crew.standby,"");
  assert.match(panel.innerHTML,/6 agents are waiting for your input/);
  assert.match(panel.innerHTML,/Awaiting fresh checks<\/b>Seven-day quota/);
  assert.doesNotMatch(panel.innerHTML,/Crew on standby/);
  poll({quota:{seven_day:{used_percentage:4,resets_at:now+1000}}});
  assert.equal(n.crew.standby,"");
  assert.match(panel.innerHTML,/Agents working/);
  // A fresh feed can outlive both the VM probe and the rate limit.
  // The missing weekly check still explains the hold without any rigs.
  poll({probe_at:now-894,rate_limited:true,pressure:"empty",limit_valid_until:now+6,
    supply_pending:["seven_day"]});
  assert.match(panel.innerHTML,/Rate limit active/);
  now += 3;
  advance(3000);
  assert.ok(n.crew.held && !n.workers.children.length && !n.quotaLamp);
  assert.equal(n.crew.awaiting,"Rate limit · Seven-day quota");
  assert.match(ticker.innerHTML,/checks pending · Rate limit · Seven-day quota/);
  assert.match(room.card.innerHTML,/Awaiting supply checks.*Rate limit · Seven-day quota/s);
  assert.equal(n.crew.standby,"");
  assert.match(panel.innerHTML,/VM reading expired/);
  assert.match(panel.innerHTML,/Awaiting fresh checks<\/b>Rate limit · Seven-day quota/);
  assert.doesNotMatch(panel.innerHTML,/Crew on standby|Rate limit active|Agents working/);
  assert.match(room.card.innerHTML,/Awaiting supply checks/);
  assert.doesNotMatch(ticker.innerHTML,/rate limited|quota empty/);
  poll({agents:undefined,agents_waiting:undefined,rate_limited:false,supply_pending:["seven_day"]});
  assert.equal(n.crew.awaiting,"Seven-day quota");
  assert.match(panel.innerHTML,/Awaiting fresh checks<\/b>Seven-day quota/);
  poll({quota:{seven_day:{used_percentage:40,resets_at:now+1000}}});
  assert.ok(!n.crew.held && !n.crew.awaiting);
  assert.doesNotMatch(room.card.innerHTML,/Awaiting supply checks/);
  assert.doesNotMatch(panel.innerHTML,/Awaiting fresh checks/);
  assert.ok(!room.harvesters.trip(base.name));
  // A positive counter alongside an active limit cannot certify a
  // different check. Clearing the limit must leave the login on hold.
  const spend = id => ({type:"harvest", project:base.name, amount:7, id:"overlap-"+id});
  poll({login:"needs_login",rate_limited:true,pressure:"empty"});
  poll({rate_limited:true,pressure:"empty"},[spend(1)]);
  assert.equal(n.crew.mode,"stop");
  assert.equal(n.crew.awaiting,"Login");
  assert.match(ticker.innerHTML,/checks pending · Login/);
  assert.match(ticker.innerHTML,/rate limited/);
  assert.match(room.card.innerHTML,/Rate limited.*Awaiting supply checks.*Login/s);
  assert.equal(alarm.emissive.getHex(),0xff3b2c);
  assert.equal(n.crew.standby,"");
  assert.match(panel.innerHTML,/Awaiting fresh checks<\/b>Login/);
  assert.doesNotMatch(panel.innerHTML,/Supply link cut|Crew on standby/);
  poll({rate_limited:false},[{type:"limit-cleared",project:base.name,id:"clear"}]);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(n.crew.standby,"Login");
  assert.match(panel.innerHTML,/Crew on standby/);
  assert.doesNotMatch(panel.innerHTML,/Agents working/);
  assert.ok(!room.harvesters.trip(base.name));
  poll({login:"ok"});
  assert.equal(n.crew.mode,"work");
  assert.ok(!room.harvesters.trip(base.name));
  // Expiry during a TV cut cannot turn a stopped observation into an order.
  poll({pressure:"empty",quota:{seven_day:{used_percentage:100,resets_at:now+600}}});
  poll({pressure:"empty",rate_limited:true,limit_valid_until:now+2},[spend(2)]);
  poll({rate_limited:false});
  assert.equal(n.crew.standby,"Seven-day quota");
  assert.ok(!room.harvesters.trip(base.name));
  poll({},[spend(3)]);
  assert.equal(n.crew.mode,"work");
  assert.ok(room.harvesters.trip(base.name));
  console.log("Grounded crew, overlapping supply checks, measured handoffs, hover and ticker passed.");
}

// Check the actual Blender hoist, including its cable and moving carriage.
// A supply hold belongs to one project and outlives the warning's deadline.
export function checkSiteHold(game, room, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const step = (ms=50) => { now += ms; advance(ms); };
  const frames = count => { for (let i=0; i<count; i++) step(); };
  const base = {name:"Foundry",stage:"Building",percent:35,runs_on:"core",
    power:"ON",state:"active",agents:4,agents_waiting:0,provider:"claude",harness:"claude"};
  const local = {...base,name:"Refinery",provider:"local",local_available:true};
  function poll(patch, type) {
    game.update([{...base,...patch},local],type ? [{type,project:base.name}] : []);
    step(relay ? 4000 : 50);
  }
  function pose(n) {
    const root = n.site.group.children.find(r=>r.visible);
    const part = name => root.getObjectByName(name);
    assert.ok(part("Crane").visible && part("Scaffold").visible);
    const hook = part("Hook").position.y;
    assert.ok(Math.abs(hook+part("Cable").scale.y)<.001);
    return [hook,part("Trolley").position.x,part("Slew").rotation.y];
  }
  poll({pressure:"low"});
  const site = room.nodes.get(base.name), other = room.nodes.get(local.name);
  let alarm;
  site.site.group.traverse(o=>{ if (o.material?.name==="Alarm") alarm = o.material; });
  assert.equal(alarm.emissive.getHex(),0xffae19);
  const start = pose(site);
  frames(25);
  assert.notDeepEqual(pose(site),start,"low quota stopped work");
  poll({pressure:"critical"});
  assert.equal(alarm.emissive.getHex(),0xff7409);
  const critical = pose(site);
  frames(25);
  assert.notDeepEqual(pose(site),critical,"critical quota stopped work");
  poll({pressure:"empty",rate_limited:true,limit_valid_until:now/1000+8});
  assert.equal(site.crew.mode,"stop");
  assert.equal(alarm.emissive.getHex(),0xff3b2c);
  const stopped = pose(site), independent = pose(other);
  frames(36);
  assert.deepEqual(pose(site),stopped,"crane kept working through a rate limit");
  assert.notDeepEqual(pose(other),independent,"cloud shortage stopped the local site");
  room.observe(site.g.position.x,1,site.g.position.z,5,0);
  frames(5);
  assert.deepEqual(pose(site),stopped,"detail change moved a suspended load");
  step(8000);
  frames(20);
  assert.equal(site.crew.mode,"unknown");
  assert.equal(site.quotaLamp,0);
  assert.equal(alarm.emissiveIntensity,0);
  assert.deepEqual(pose(site),stopped,"expired warning restarted the crane");
  poll({rate_limited:false},"limit-cleared");
  assert.equal(site.crew.mode,"reset");
  frames(25);
  assert.deepEqual(pose(site),stopped,"site restarted before the breaker closed");
  frames(30);
  assert.notDeepEqual(pose(site),stopped,"confirmed recovery failed to resume work");
  poll({power:"OFF"});
  const dark = pose(site);
  frames(30);
  assert.deepEqual(pose(site),dark,"unpowered crane kept lifting");
  poll({power:"ON",agents:undefined,agents_waiting:undefined,supply_pending:["five_hour"]});
  frames(20);
  assert.equal(site.workers.children.length,0);
  assert.deepEqual(pose(site),dark,"pending check lost on restart");
  poll({quota_at:now/1000,quota:{five_hour:{used_percentage:35,resets_at:now/1000+300}},pressure:"normal"});
  frames(30);
  assert.notDeepEqual(pose(site),dark,"fresh quota did not release the site");
  // A stale feed freezes the frame. The first live tick must advance
  // by a single step, with no jump through the elapsed wall time.
  if (relay) {
    const before = pose(site);
    step(51000);
    assert.ok(game.stale);
    assert.deepEqual(pose(site),before);
    poll({pressure:"normal"});
    const live = pose(site);
    assert.ok(!game.stale && live.every((v,i)=>Math.abs(v-before[i])<.05));
  }
  console.log("Hoist, crew, independent supply, expiry, breaker and power holds passed.");
}

// A lone agent has no engineer's console. Read its actual deck lamps
// through the mounted scene, including the TV version with batched meshes.
export function checkCourier(game, room, tv, controls, advance, models) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const base = {name:"Apron",runs_on:"core",state:"active",power:"ON",provider:"claude",
    harness:"claude",agents:1,agents_waiting:0,pressure:"normal"};
  const local = {...base,name:"Refinery",provider:"local",local_available:true,pressure:undefined};
  function poll(patch) {
    const p = {...base,...patch}, saved = JSON.stringify(p);
    game.update([p,local]);
    now += 4;
    advance(4000);
    assert.equal(JSON.stringify(p),saved);
  }
  function lamp(worker,name) {
    let found;
    worker.traverseVisible(o=>{ if (o.material?.name === name) found = o.material; });
    assert.ok(found,worker.userData.c.kind+" missing "+name);
    return found;
  }
  const colour = worker => lamp(worker,"Supply status").emissive.getHex();
  room.observe(0,0,0,12,0);
  poll({});
  const n = room.nodes.get(base.name);
  const drone = n.workers.children[0], neighbour = room.nodes.get(local.name).workers.children[0];
  // Compare each part with the actual Blender export. A material or
  // pivot mismatch could put a warning light on the wrong surface.
  function parts(body) {
    const list = [];
    body.traverseVisible(o => {
      if (o.isMesh) list.push([o.parent.name, o.material.name, o.geometry.uuid]);
    });
    return list;
  }
  function expectDetail(rig, model) {
    assert.deepEqual(parts(rig.children[0]),parts(models[model].scene),model);
  }
  const original = drone.userData.c, mixer = original.mixer;
  const near = tv ? "courier" : "courierHero", worker = tv ? "worker" : "workerHero";
  expectDetail(drone,"courier");
  const inspect = controls.find(b=>b.textContent==="Service crew");
  inspect.onclick();
  const aim = n.g.worldToLocal(room.target.clone());
  assert.ok(Math.abs(aim.x-drone.position.x)<.01 && Math.abs(aim.z-drone.position.z)<.01,
    "single crew camera missed the landing station");
  advance(50);
  expectDetail(drone,near);
  expectDetail(neighbour,"courier");
  const iff = lamp(drone,"Bound IFF").emissive.getHex();
  assert.ok(iff);
  assert.equal(colour(drone),0);
  poll({pressure:"low"});
  assert.equal(colour(drone),0xe28200);
  poll({pressure:"critical"});
  assert.equal(colour(drone),0xff7409);
  poll({rate_limited:true,pressure:"empty",limit_valid_until:now+6});
  assert.equal(colour(drone),0xff2110);
  assert.equal(colour(neighbour),0);
  assert.equal(lamp(drone,"Bound IFF").emissive.getHex(),iff);
  now += 3;
  advance(3000);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(colour(drone),0);
  poll({agents_waiting:1,supply_pending:["rate_limit"]});
  assert.equal(colour(drone),0x56cdff);
  poll({rate_limited:false});
  assert.equal(colour(drone),0);
  assert.equal(n.workers.children[0],drone);
  // An active pair has a supply stop. The third session needs human
  // input, with no corresponding engineer to carry its blue lamp.
  poll({agents:3,agents_waiting:1,pressure:"empty",rate_limited:true});
  const [,engineer,waiting] = n.workers.children;
  assert.equal(colour(drone),0xff2110);
  assert.equal(engineer.userData.panel.colour,colour(drone));
  const {c} = engineer.userData, action = c.current;
  const crewSize = room.mixers.size;
  expectDetail(engineer,worker);
  expectDetail(waiting,near);
  room.overview();
  advance(50);
  expectDetail(drone,"courier");
  expectDetail(engineer,"worker");
  assert.equal(colour(drone),0xff2110);
  assert.equal(colour(waiting),0x56cdff);
  const point = n.g.position, scale = n.g.scale.x;
  room.observe(point.x-1.22*scale,point.y+.55*scale,point.z+2.42*scale,4*scale,.41);
  advance(50);
  expectDetail(drone,tv ? "courier" : "courierMid");
  room.observe(point.x-1.22*scale,point.y+.55*scale,point.z+2.42*scale,scale,.41);
  const time = action.time;
  advance(50);
  expectDetail(drone,near);
  expectDetail(engineer,worker);
  assert.equal(drone.userData.c,original);
  assert.equal(original.mixer,mixer);
  assert.equal(c.current,action);
  assert.ok(action.time > time,"zoom restarted the engineer gesture");
  assert.equal(room.mixers.size,crewSize);
  assert.equal(colour(drone),0xff2110);
  assert.equal(colour(waiting),0x56cdff);
  assert.equal(colour(neighbour),0);
  poll({agents_waiting:undefined});
  assert.equal(n.workers.children.length,0);
  poll({agents_waiting:1,rate_limited:false});
  const close = n.workers.children[0];
  expectDetail(close,near);
  assert.equal(colour(close),0x56cdff);
  assert.equal(lamp(close,"Bound IFF").emissive.getHex(),iff);
  poll({rate_limited:false});
  assert.equal(colour(close),0);
  assert.equal(colour(neighbour),0);
  poll({agents:2,rate_limited:true,pressure:"empty"});
  inspect.onclick(); // Refinery
  advance(50);
  expectDetail(close,"courier");
  expectDetail(neighbour,near);
  inspect.onclick(); // Apron
  advance(50);
  const pair = n.g.worldToLocal(room.target.clone());
  assert.ok(Math.abs(pair.x-close.userData.station)<.01 && pair.z>close.position.z &&
    pair.z<n.workers.children[1].position.z,"centre the camera between the engineer and Courier");
  expectDetail(close,near);
  expectDetail(n.workers.children[1],worker);
  assert.equal(colour(close),0xff2110);
  console.log("Crew detail follows the camera through supply stops, expiry and handoffs.");
}

// Let the automatic camera pick its own target. The view must reach the
// active station in time to see the signal and the breaker close.
export function checkCrewCamera(game, room, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now+=ms; advance(ms); };
  const frames = n => { for (let i=0;i<n;i++) tick(50); };
  const base = {name:"Foundry",provider:"claude",harness:"claude",state:"active",power:"ON",
    agents:2,agents_waiting:0,runs_on:"core",busyness:"busy"};
  const limit = {pressure:"empty",rate_limited:true};
  const critical = {pressure:"critical"};
  const delay = relay ? 4000 : 0;
  const {cam, nodes, target} = room;
  function poll(patch, type, peers=[]) {
    const p = {...base,probe_at:now/1000,...patch};
    game.update([p,...peers],type ? [{project:p.name,type}] : []);
    tick(delay || 50);
  }
  function close(mode) {
    const n = nodes.get(base.name), scale = n.g.scale.x;
    assert.equal(n.crew.mode,mode);
    assert.ok(cam.top <= scale,"missed the "+mode+" close-up");
    assert.ok(Math.abs(target.x-n.g.position.x+1.83*scale)<.7*scale,"framed a waiting station");
    assert.ok(Math.abs(target.z-n.g.position.z-2.36*scale)<.5*scale);
    assert.notEqual(room.card.style.display,"block");
  }
  poll({pressure:"normal"});
  poll({...critical,agents:8,agents_waiting:2},"tokens-critical");
  close("signal");
  frames(26);
  close("signal");
  poll({...limit,limit_valid_until:(now+delay)/1000+1},"tokens-empty");
  close("stop");
  tick(1050);
  assert.ok(cam.top > 2,"expired stop still has the camera");
  assert.equal(nodes.get(base.name).crew.mode,"unknown");
  poll({rate_limited:false},"limit-cleared");
  close("reset");
  frames(25);
  close("reset");
  frames(45);
  assert.ok(cam.top > 2,"breaker shot outlasted the reset");

  poll({...critical,agents_waiting:2},"tokens-critical");
  assert.ok(cam.top > 2,"waiting crew staged a signal");
  poll(critical);
  assert.ok(cam.top > 2,"silent poll started a shot");
  poll({...limit,agents:1},"tokens-empty");
  close("stop");
  poll({agents:1,rate_limited:false},"limit-cleared");
  assert.ok(cam.top > 2,"lone drone staged a breaker reset");
  poll({...critical,probe_at:(now+delay)/1000-899},"tokens-critical");
  close("signal");
  tick(1100);
  assert.ok(cam.top > 2,"empty apron kept the camera");
  const atCut = (now+delay)/1000;
  poll({...critical,quota_at:now/1000,quota:{
    five_hour:{used_percentage:99,resets_at:atCut+1,level:"critical"},
    seven_day:{used_percentage:98,resets_at:atCut+90,level:"critical"}}},"tokens-critical");
  close("signal");
  tick(1100);
  assert.equal(nodes.get(base.name).crew.mode,"signal","surviving window lost its signal");
  assert.ok(cam.top > 2,"replacement window inherited the old crew shot");
  poll(critical,"tokens-critical");
  close("signal");
  tick(4600);
  assert.ok(cam.top > 2,"camera never returned to the map");
  const quota = used_percentage => ({quota_at:now/1000,
    quota:{five_hour:{used_percentage,resets_at:now/1000+300}}});
  poll({...quota(100),pressure:"empty"},"tokens-empty");
  close("stop");
  const refill = {...quota(12),pressure:"normal"};
  poll(refill,"quota-reset");
  close("reset");
  const original = nodes.get(base.name).crew;
  poll({...refill,runs_on:"edge"});
  close("reset");
  assert.ok(nodes.get(base.name).crew === original,"camera lost the moving crew");
  poll({...limit,provider:"openai",harness:"codex"});
  assert.notEqual(nodes.get(base.name).crew,original,"new source inherited the old operator");
  assert.ok(cam.top > 2,"provider change kept the old reset");
  poll(limit,"tokens-empty");
  close("stop");
  poll({...limit,provider:"openai",harness:"codex"});
  assert.ok(cam.top > 2,"new provider inherited the stop shot");
  if (relay) {
    poll({rate_limited:false});
    poll({...limit,limit_valid_until:now/1000+2},"tokens-empty");
    assert.ok(cam.top > 2,"expired reading triggered a delayed cut");
    poll({rate_limited:false});
  }
  poll(limit,"tokens-empty",[{...base,name:"Harbour",busyness:"overloaded",load:9}]);
  assert.ok(cam.top > 2 && room.heldBase,"shot displaced an attack");
  poll(limit);
  frames(130);
  assert.ok(cam.top > 2,"late shot after combat");
  poll(critical,"tokens-critical");
  assert.equal(nodes.get(base.name).crew.mode,"unknown");
  assert.ok(cam.top > 2,"unresolved rate limit staged a signal");
  poll({...critical,rate_limited:false},"tokens-critical");
  close("signal");
  room.observe(1,0,2,4,.2);
  poll(limit,"tokens-empty");
  frames(6);
  assert.equal(cam.top,4);
  assert.equal(target.x,1);
  assert.equal(target.z,2);
  console.log("Automatic crew shots, interrupted readings, combat and manual camera passed.");
}

// Measure the loaded Blender meshes in apron coordinates. A frozen
// hover can look like a landing even with the clamp below the skids.
export function checkTouchdown(three, game, room, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const step = (ms=50) => { now += ms; advance(ms); };
  const base = {name:"Foundry",runs_on:"core",state:"active",power:"ON",stage:"Building",
    provider:"claude",harness:"claude",agents:8,agents_waiting:0,rate_limited:false,tokens:425};
  function poll(patch,events=[]) {
    game.update([{...base,...patch}],events);
    step(relay ? 4000 : 50);
  }
  poll({});
  const n = room.nodes.get(base.name), drones = n.workers.children.filter(w=>w.userData.drone);
  assert.equal(drones.length,4);
  const k = n.g.scale.x, point = n.g.position;
  const view = distance => room.observe(point.x-1.22*k,point.y+.34*k,point.z+1.91*k,distance*k,.43);
  const height = obj => (new three.Box3().setFromObject(obj,true).min.y-point.y)/k;
  const apron = n.g.getObjectByName("Service_apron");
  const ray = new three.Raycaster();
  ray.ray.direction.set(0,-1,0);
  function checkParked(drone) {
    const {station,c} = drone.userData;
    n.g.updateWorldMatrix(true,true);
    const skid = height(drone.getObjectByName("Courier_hull"));
    assert.ok(Math.abs(skid-.060)<.0001,"skids missed the contact strips at "+skid);
    assert.ok(height(drone.getObjectByName("Clamp"))>skid+.01,"clamp below the chassis");
    assert.ok(Math.abs(drone.position.x-station)<.0001 && Math.abs(drone.rotation.y-Math.PI)<.0001);
    assert.ok(c.current===c.actions.land && c.current.paused,"landing action did not settle");
    // Trace the actual front, middle and rear of both Blender skids
    // against the installed apron, including the copper end contacts.
    const hull = drone.getObjectByName("Courier");
    for (const x of [-.16,.16]) for (const z of [-.26,0,.26]) {
      hull.localToWorld(ray.ray.origin.set(x,-.262,z));
      ray.ray.origin.y += .1*k;
      const hit = ray.intersectObject(apron,true)[0];
      assert.ok(hit && Math.abs(hit.distance/k-.1)<.0001,"skid missed the apron rail");
    }
  }
  view(1);
  for (let i=0;i<60;i++) step();
  // Catch a moving drone over the edge of its pad. A human wait and
  // a measured limit use different lamps but the same safe landing.
  const first = drones[0], last = drones[3];
  first.position.x = first.userData.station + .14;
  first.rotation.y = Math.PI-.9;
  poll({pressure:"empty",rate_limited:true,agents_waiting:2});
  assert.equal(first.userData.panel.colour,0xff2110);
  assert.equal(last.userData.panel.colour,0x56cdff);
  for (let i=0;i<30;i++) {
    step();
    n.g.updateWorldMatrix(true,true);
    for (const drone of drones) assert.ok(height(drone)>.0599,"drone entered the pad");
  }
  drones.forEach(checkParked);
  const rotor = first.getObjectByName("Impeller0"), stopped = rotor.quaternion.clone();
  poll({rate_limited:undefined,supply_pending:["rate_limit"],agents_waiting:2});
  assert.equal(n.crew.mode,"unknown");
  assert.equal(first.userData.panel.colour,0);
  for (const zoom of [4,12,1]) {
    view(zoom);
    step();
    drones.forEach(checkParked);
    assert.ok(rotor.quaternion.equals(stopped),"rotor restarted while waiting");
  }
  poll({agents_waiting:2},[{type:"limit-cleared",project:base.name,id:"touchdown-1"}]);
  for (let i=0;i<26;i++) step();
  drones.forEach(checkParked);
  for (let i=0;i<42;i++) step();
  assert.ok(first.position.y>.3 && !rotor.quaternion.equals(stopped));
  checkParked(last);
  assert.ok(!room.harvesters.trip(base.name));
  // Interrupt takeoff with a second stop. Check the clamp even during
  // the transition between actions, then keep the same rig at rest.
  poll({agents_waiting:0});
  step();
  poll({rate_limited:true,pressure:"empty"});
  for (let i=0;i<25;i++) {
    step();
    n.g.updateWorldMatrix(true,true);
    assert.ok(height(last)>.0599,"aborted takeoff pushed the clamp through the pad");
  }
  drones.forEach(checkParked);
  console.log("Four Courier landings, clamp clearance, quiet standby, breaker and selective restart passed.");
}

// A local GPU is independent of the subscription fields. Drive the same
// feed transitions through the director, radio, breaker and motor lift.
export function checkRefinery(game, room, caption, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now+=ms; advance(ms); };
  const frames = n => { for (let i=0; i<n; i++) tick(50); };
  const delay = relay ? 4000 : 50;
  const {cam, nodes, harvesters, sound} = room;
  const lines = [], timers = new Set();
  globalThis.setInterval = fn => { timers.add(fn); return fn; };
  globalThis.clearInterval = fn => timers.delete(fn);
  const type = () => { for (let i=0;i<128;i++) for (const fn of timers) fn(); };
  let cuts = 0;
  Object.defineProperty(sound, "on", {value:true});
  sound.speak = (line,who) => lines.push([line,who]);
  sound.cutSpeech = () => cuts++;
  const local = {name:"Forge",provider:"local",harness:"opencode",power:"ON",
    stage:"Building",state:"active",agents:2,agents_waiting:0,runs_on:"core"};
  const cloud = {...local,name:"Cloud",provider:"claude",harness:"claude",pressure:"normal"};
  function poll(available, type, patch={}, extra=[]) {
    const p = {...local,probe_at:now/1000,local_available:available,...patch};
    if (available!=null) p.local_valid_until ??= now/1000+900;
    game.update([p,cloud],type ? [{type,project:p.name},...extra] : []);
    tick(delay);
  }
  poll(true);
  const n = nodes.get("Forge"), crew = n.crew;
  const close = mode => {
    assert.equal(crew.mode,mode);
    assert.ok(cam.top<=n.g.scale.x,"missed refinery "+mode);
    assert.equal(nodes.get("Cloud").crew.mode,"work");
  };
  poll(false,"local-unavailable",{local_valid_until:(now+delay)/1000+2});
  close("stop");
  type();
  assert.equal(caption.textContent,lines.at(-1)[0]);
  assert.match(lines.at(-1)[0],/local GPU.*unavailable/i);
  assert.equal(lines.at(-1)[1],"VERA");
  frames(28);
  assert.ok(n.workers.children[0].position.y<-.21);
  tick(750);
  assert.equal(crew.mode,"unknown");
  assert.equal(crew.awaiting,"Local GPU");
  assert.equal(caption.textContent,"");
  assert.equal(cuts,0);
  assert.ok(cam.top>2);
  poll(true,"local-restored");
  close("reset");
  assert.match(lines.at(-1)[0],/local GPU.*available again/i);
  assert.equal(lines.at(-1)[1],"VERA");
  assert.ok(!harvesters.trip("Forge"),"a recovery fabricated usage");
  frames(66);
  assert.equal(crew.mode,"work");
  const count = lines.length;
  poll(false,"local-unavailable",{provider:"claude",harness:"claude"});
  assert.equal(crew.mode,"work");
  poll(true,"local-unavailable");
  poll(true,"local-model");
  assert.equal(lines.length,count,"alternate model or superseded check went on air");
  if (relay) {
    poll(false,"local-unavailable",{local_valid_until:now/1000+2});
    assert.equal(crew.mode,"unknown");
    assert.ok(cam.top>2);
    assert.equal(lines.length,count,"expired local check survived the TV delay");
  }
  poll(false,"local-unavailable");
  close("stop");
  // The announced reading expires before the lever reaches the switch.
  // Stop claiming a live recovery, but keep the queued lift interlocked.
  poll(true,"local-restored",{local_valid_until:(now+delay)/1000+.5},
    [{type:"harvest",project:"Forge",amount:3,probe_at:now/1000}]);
  close("reset");
  const trip = harvesters.trip("Forge");
  type();
  assert.match(caption.textContent,/available again/);
  frames(24);
  assert.equal(caption.textContent,"");
  assert.ok(cam.top>2);
  assert.equal(trip.leg,"queued");
  assert.ok(!trip.m && crew.resetting);
  frames(12);
  assert.equal(trip.leg,"raise");
  assert.ok(!crew.resetting);
  console.log("Local GPU stop, expiry, recovery, radio and breaker-gated pickup passed.");
}

// Pin one project's apron through a stop, a reset and a human handoff.
// No camera action may manufacture an event or revive an expired shift.
export function checkInspectCrew(game,room,panel,relay,advance) {
  window.__shipopsPreview = false;
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = (ms=50) => { now+=ms; advance(ms); };
  const delay = relay ? 4000 : 50;
  const {cam, nodes, target, openPanel} = room;
  const panelQuery = panel.querySelector.bind(panel);
  let button;
  panel.querySelector = selector => {
    if (selector !== ".crew-camera") return panelQuery(selector);
    return button = {focus() { document.activeElement = this; }};
  };
  const base = {name:"Foundry",state:"active",power:"ON",runs_on:"core",provider:"claude",harness:"claude",
    agents:8,agents_waiting:2,stage:"Building",percent:34};
  const peer = {...base,name:"Relay",agents:2,agents_waiting:0};
  function poll(patch={},events=[],others=[]) {
    now++;
    const p = {...base,probe_at:now/1000,...patch};
    game.update([peer,p,...others],events);
    tick(delay);
    return nodes.get(base.name);
  }
  function framed(n, x) {
    assert.equal(button.textContent,"View base");
    assert.ok(!panel.hidden && !n.label.visible && cam.top <= n.g.scale.x);
    const local = n.g.worldToLocal(target.clone());
    assert.ok(Math.abs(local.x-x)<.01 && local.z>1.8 && local.z<2.5,
      "wrong station "+local.x+" for "+x);
  }
  function wide(n) {
    for (let i=0;i<50;i++) tick();
    assert.ok(n.label.visible && cam.top > n.g.scale.x && !panel.hidden);
  }
  const n = poll();
  openPanel(n);
  assert.match(panel.innerHTML,/class="crew-camera"/);
  assert.match(panel.innerHTML,/8 sessions · 2 waiting/);
  assert.equal(button.textContent,"View crew");
  button.onclick();
  tick();
  assert.ok(n.crew.focusX>0);
  framed(n,n.crew.focusX);
  button.focus();
  const oldButton = button;
  poll({pressure:"critical"});
  assert.match(panel.innerHTML,/<small>Quota critical<\/small>/);
  assert.equal(document.activeElement,button);
  oldButton.onclick();
  framed(n,-1.20);
  const extra = Array.from({length:18},(_,i)=>({...peer,name:"peer-"+i}));
  const oldScale = n.g.scale.x;
  poll({rate_limited:true,pressure:"empty"},[],extra);
  assert.ok(n.g.scale.x < oldScale);
  framed(n,-1.20);
  assert.equal(n.crew.mode,"stop");
  poll({rate_limited:false},[{type:"limit-cleared",project:n.p.name}]);
  assert.equal(n.crew.mode,"reset");
  framed(n,-1.20);
  assert.match(panel.innerHTML,/Resetting breaker/);
  assert.match(panel.innerHTML,/Agents awaiting input<\/dt><dd>2/);
  assert.equal(document.activeElement,button);
  const duringReset = button;
  for (let i=0;i<64;i++) tick();
  assert.equal(button,duringReset,"closing the breaker rebuilt the focused controls");
  assert.equal(document.activeElement,button);
  assert.equal(button.textContent,"View base");
  assert.doesNotMatch(panel.innerHTML,/Resetting breaker/);
  assert.match(panel.innerHTML,/Agents working<\/dt><dd>6/);
  framed(n,n.crew.focusX);
  assert.equal(room.harvesters.trip(n.p.name),null);
  button.onclick();
  wide(n);
  assert.equal(button.textContent,"View crew");
  // A click can land between a reading deadline and the next render.
  poll({probe_at:(now+delay)/1000-899});
  button.onclick();
  assert.equal(button.textContent,"View base");
  now+=1000;
  button.onclick();
  assert.equal(button.textContent,"View crew","probe expiry trapped the camera before the next frame");
  assert.ok(n.label.visible);
  button.onclick();
  assert.equal(button.textContent,"View crew","an expired crew could be selected again");
  wide(n);

  // A control can still be on screen as the last worker leaves.
  poll();
  button.onclick();
  const workers = n.workers.children.slice();
  n.workers.clear();
  button.onclick();
  assert.equal(button.textContent,"View crew","the last worker leaving blocked View base");
  button.onclick();
  assert.equal(button.textContent,"View crew");
  n.workers.add(...workers);
  const angle = () => Math.atan2(cam.position.z-target.z,cam.position.x-target.x);
  tick();
  const baseAngle = angle();
  wide(n);

  // A zero count is a valid reading. It ends the close-up on its own.
  button.onclick();
  tick();
  framed(n,n.crew.focusX);
  const departed = button;
  poll({agents:0,agents_waiting:0});
  assert.equal(n.workers.children.length,0);
  assert.doesNotMatch(panel.innerHTML,/class="crew-camera"/);
  departed.onclick();
  assert.ok(Math.abs(angle()-baseAngle)<.001,"automatic exit left the camera facing the vacant station");
  wide(n);
  poll();
  assert.equal(button.textContent,"View crew");
  wide(n);

  poll({agents:1,agents_waiting:1});
  button.onclick();
  tick();
  framed(n,n.workers.children[0].userData.station);
  poll({probe_at:(now+delay)/1000-899,agents:2,agents_waiting:0});
  const former = button;
  tick(1100);
  assert.doesNotMatch(panel.innerHTML,/class="crew-camera"/);
  former.onclick();
  wide(n);
  poll();
  assert.equal(button.textContent,"View crew");
  button.onclick();
  poll({power:"OFF"});
  assert.doesNotMatch(panel.innerHTML,/class="crew-camera"/);
  wide(n);
  poll({agents_waiting:undefined});
  assert.doesNotMatch(panel.innerHTML,/class="crew-camera"/);
  poll();
  // Free camera leaves yaw untouched by the auto director. Keep the last
  // picture through the outage, then resume as if View base was clicked.
  room.observe(0,1,0,6,0);
  openPanel(n);
  button.onclick();
  tick();
  framed(n,n.crew.focusX);
  const stale = button, eye = cam.position.clone(), centre = target.clone();
  tick(50000);
  assert.ok(game.stale && panel.innerHTML.includes("Feed interrupted"));
  stale.onclick();
  tick();
  assert.ok(cam.position.equals(eye) && target.equals(centre) && !n.label.visible);
  poll();
  assert.equal(button.textContent,"View crew");
  assert.ok(Math.abs(angle()-(Math.PI/4+.24))<.001,"feed recovery kept the crew angle");
  wide(n);
  button.onclick();
  openPanel(nodes.get(peer.name));
  assert.equal(button.textContent,"View crew");
  wide(nodes.get(peer.name));
  assert.ok(Math.abs(angle()-(Math.PI/4+.24))<.001,"another base kept the crew angle");
  poll({},[{type:"harvest",project:n.p.name,id:"trip",amount:5}]);
  const truck = room.harvesters.trip(n.p.name);
  for (let i=0;i<200 && truck.leg!=="out";i++) tick();
  assert.equal(truck.leg,"out");
  openPanel({kind:"bison",node:n});
  const road = target.clone();
  tick();
  assert.ok(target.equals(road),"inspecting a truck left the road without a click");
  button.onclick();
  tick();
  framed(n,n.crew.focusX);
  button.onclick();
  wide(n);
  console.log("Project crew view follows the selected shift, handoff, breaker and reading deadlines.");
}
