import assert from "node:assert/strict";

// Time here advances independently of animation speed and simulated game time.
export function checkExpiry(room, game, projects, panel, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const p = {...projects[0], provider:"claude", harness:"claude", agents:2, agents_waiting:0,
    pressure:"empty", rate_limited:true, limit_valid_until:now+7,
    local_available:true, local_valid_until:now+9, quota_at:now-890,
    quota:{five_hour:{used_percentage:100,resets_at:now+5},seven_day:{used_percentage:20,resets_at:now+90}}};
  const saved = JSON.stringify(p);
  const spoken = [];
  room.sound.speak = text => spoken.push(text);
  game.update([p]);
  tick(relay ? 4 : 1);
  const n = room.nodes.get(p.name);
  room.openPanel(n);
  assert.ok(panel.innerHTML.includes("5 hour quota"));
  assert.equal(n.crew.mode,"stop");
  assert.equal(room.harvesters.bays.claude.amount,0);
  tick(relay ? 1 : 4);
  assert.ok(!n.p.quota && !panel.innerHTML.includes("<dt>5 hour quota</dt>"),"expired five-hour quota still visible");
  assert.equal(n.p.rate_limited,true);
  assert.equal(n.crew.mode,"stop");
  assert.equal(n.crew.awaiting,"Five-hour quota");
  assert.match(panel.innerHTML,/Awaiting fresh checks/);
  assert.match(panel.innerHTML,/Rate limit active/);
  assert.doesNotMatch(panel.innerHTML,/Quota exhausted|Crew on standby/);
  tick(3);
  assert.equal(n.p.rate_limited,undefined);
  assert.equal(n.p.local_available,true);
  assert.equal(n.p.pressure,undefined);
  assert.equal(n.crew.mode,"unknown");
  assert.match(panel.innerHTML,/Crew on standby/);
  assert.match(panel.innerHTML,/Rate limit · Five-hour quota/);
  assert.doesNotMatch(panel.innerHTML,/Rate limit active|Agents working/);
  assert.equal(n.quotaLamp,0);
  assert.equal(room.harvesters.bays.claude.amount,null);
  tick(3);
  assert.ok(!panel.innerHTML.includes("Local GPU check"));
  assert.equal(JSON.stringify(p),saved);
  assert.equal(spoken.length,0);
  assert.equal(game.stale,false);
  // A quota alert may expire in the four-second TV queue. It must not
  // suppress another current story, or appear in the exchange or panel.
  const critical = {...p, rate_limited:undefined, pressure:"critical", quota_at:now-898,
    quota:{five_hour:{used_percentage:98,resets_at:now+100}}, needs_count:1};
  const batch = [{type:"tokens-critical",project:p.name,id:"a"},{type:"needs",project:p.name,id:"b"}];
  game.update([critical],batch);
  tick(4);
  if (relay) {
    assert.equal(spoken.length,1);
    assert.match(spoken[0],/needs your attention/);
  }
  assert.equal(n.p.quota,undefined);
  assert.equal(room.harvesters.bays.claude.amount,null);
  assert.ok(!panel.innerHTML.includes("Quota critical"));
  const fresh = {...critical, quota_at:now,pressure:"normal",
    quota:{five_hour:{used_percentage:10,resets_at:now+500}},rate_limited:false,limit_valid_until:now+100};
  game.update([fresh]);
  tick(4);
  assert.equal(n.crew.mode,"work");
  assert.doesNotMatch(panel.innerHTML,/Crew on standby/);
  assert.equal(room.harvesters.bays.claude.amount,.9);
  assert.equal(room.harvesters.count,0);
  assert.ok(panel.innerHTML.includes("90% left"));
  if (relay) {
    // The window reported as reset can itself expire before the cut.
    // Its sibling still has a balance but cannot justify a recovery line.
    const next = {...fresh, quota:{five_hour:{used_percentage:20,resets_at:now+2},
      seven_day:{used_percentage:15,resets_at:now+10}}};
    game.update([next],[{type:"quota-reset",id:"c",project:p.name}]);
    tick(4);
    assert.equal(spoken.length,1);
    assert.equal(n.p.pressure,undefined);
    assert.equal(room.harvesters.bays.claude.amount,.85);
    tick(6);
    assert.equal(n.p.quota,undefined);
    tick(38);
    assert.equal(game.stale,false);
    tick(1);
    assert.equal(game.stale,true,"expiry must not renew the heartbeat");
  }
  console.log("Deadlines cleared the crew, panel, exchange and radio independently. Fresh data restored the balance.");
}

// An otherwise healthy feed can outlive one VM probe or login check.
export function checkProbe(room, game, project, panel, controls, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const spoken = [];
  room.sound.speak = text => spoken.push(text);
  const order = controls.find(c => c.textContent.startsWith("Needs you"));
  const crew = controls.find(c => c.textContent === "Service crew");
  const p = {...project, provider:"claude",harness:"claude",agents:4,agents_waiting:2,probe_at:now-892,
    busyness:"overloaded",load:5,mem_pct:85,tokens:425,tokens_per_minute:41,
    login:"needs_login",login_expires:now+3600,login_valid_until:now+5,login_alert:true,
    local_available:true,local_valid_until:now+500,rate_limited:false,limit_valid_until:now+70,
    quota:{five_hour:{used_percentage:70,resets_at:now+400}},quota_at:now,pressure:"normal",
    prs_waiting:0,needs_count:0,dispatches:[]};
  const saved = JSON.stringify(p);
  game.update([p]);
  tick(4);
  const n = room.nodes.get(p.name);
  room.openPanel(n);
  assert.equal(n.workers.children.length,4);
  assert.ok(!crew.hidden && !order.hidden && n.link);
  assert.equal(room.worst,n);
  tick(2);
  assert.ok(!n.link && !room.supply.line.visible,"expired login link still active");
  assert.ok(!n.p.login && !n.p.login_alert && !n.p.login_expires);
  assert.ok(!order.hidden && n.p.load === 5 && n.p.quota);
  assert.match(panel.innerHTML,/Agents awaiting input/);
  tick(3);
  for (const key of ["agents","agents_waiting","busyness","load","mem_pct","tokens_per_minute","quota","pressure"])
    assert.equal(n.p[key],undefined,key);
  assert.equal(n.p.tokens,425);
  assert.equal(n.p.local_available,true);
  assert.equal(n.p.rate_limited,false);
  assert.equal(n.p.probe_at,p.probe_at);
  assert.ok(!n.workers.children.length && crew.hidden && order.hidden && !room.worst);
  assert.match(panel.innerHTML,/VM reading expired/);
  assert.doesNotMatch(panel.innerHTML,/Agents awaiting input|Human input needed|under attack/);
  assert.equal(room.harvesters.bays.claude.amount,null);
  assert.equal(JSON.stringify(p),saved);
  assert.equal(spoken.length,0);
  const after = n.p;
  tick(1);
  assert.equal(n.p,after,"a retired reading was reprocessed every frame");

  // A separate approval must remain actionable when the agent wait expires.
  const pending = {...p,probe_at:now-894,prs_waiting:1,login_valid_until:now+30};
  game.update([pending]);
  tick(4);
  assert.ok(n.link && n.p.agents_waiting === 2);
  tick(3);
  assert.ok(!n.link && !n.p.agents && !order.hidden);
  assert.match(n.decision,/approval/);
  assert.equal(order.textContent,"Needs you · 1");

  // An old alarm cannot crowd out a current request during the TV delay.
  if (relay) {
    const untilCut = {...p,probe_at:now-898,login_valid_until:now+2,needs_count:1};
    game.update([untilCut],[{type:"login",project:p.name,id:"l"},{type:"attack",project:p.name,id:"a"},
      {type:"needs",project:p.name,id:"n"}]);
    tick(4);
    assert.equal(spoken.length,1);
    assert.match(spoken[0],/needs your attention/);
    assert.ok(!room.worst && !n.p.agents && !n.link);
  }
  game.update([{...p,probe_at:now,busyness:"light",agents_waiting:0,login:"ok",
    login_valid_until:now+300,login_alert:false}]);
  tick(4);
  assert.ok(n.link && order.hidden && n.workers.children.length === 4);
  assert.doesNotMatch(panel.innerHTML,/VM reading expired/);
  assert.equal(spoken.length,relay ? 1 : 0);

  // A probe can report only counters. Keep the historical values, and
  // refresh already open views even if no live activity needs clearing.
  const counters = {name:"Foundry",state:"active",runs_on:"core",power:"ON",
    probe_at:now-895,tokens:425,tokens_today:72,commits_today:0};
  const snapshot = JSON.stringify(counters);
  game.update([counters]);
  tick(4);
  const site = room.nodes.get(counters.name);
  room.openPanel(site);
  room.showCard(site,{x:10,y:10});
  assert.match(panel.innerHTML,/<dt>Today<\/dt><dd>72/);
  assert.match(panel.innerHTML,/<dt>Commits today<\/dt><dd>0/);
  tick(1);
  assert.match(panel.innerHTML,/VM reading expired/,"open inspector missed a counter-only deadline");
  assert.match(room.card.innerHTML,/VM reading expired/);
  assert.match(panel.innerHTML,/<dt>Last daily tokens<\/dt><dd>72/);
  assert.match(panel.innerHTML,/<dt>Last daily commits<\/dt><dd>0/);
  assert.doesNotMatch(panel.innerHTML,/today/i);
  assert.equal(site.p.tokens,425);
  assert.equal(JSON.stringify(counters),snapshot);
  const historical = site.p;
  tick(1);
  assert.equal(site.p,historical,"historical totals retriggered expiry");
  assert.ok(!room.harvesters.active && !game.stale);
  game.update([{...counters,probe_at:now}]);
  tick(4);
  assert.doesNotMatch(panel.innerHTML,/VM reading expired|Last daily/);
  assert.doesNotMatch(room.card.innerHTML,/VM reading expired/);
  assert.match(panel.innerHTML,/<dt>Today<\/dt><dd>72/);
  if (relay) {
    game.update([{...counters,probe_at:now-898}]);
    tick(4);
    assert.match(panel.innerHTML,/VM reading expired/);
    assert.doesNotMatch(panel.innerHTML,/today/i);
  }
  assert.ok(!room.harvesters.active);
  console.log("VM and login expiry, active approval, fresh return and delayed report passed.");
}

// Switch the portable scene to live heartbeat rules. A failed dashboard
// refresh reuses both the previous projects and their observation timestamp.
export function checkFeedHold(game, room, project, panel, controls, relay, advance) {
  window.__shipopsPreview = false;
  const stamp = Date.now()+1000;
  let now = stamp;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const p = {...project, provider:"claude", harness:"claude", agents:4, agents_waiting:1,
    pressure:"empty", rate_limited:true, prs_waiting:1, busyness:"overloaded", load:4, login:"ok"};
  game.update([p]);
  tick(4000);
  const n = room.nodes.get(p.name);
  room.openPanel(n);
  const actions = ["Needs you","Service crew","supply halted"].map(label =>
    controls.find(b => b.textContent.includes(label)));
  assert.ok(actions.every(b => b && !b.hidden));
  tick(40900 + (relay ? 4000 : 0));
  room.showCard(n, {x:10,y:10});
  assert.equal(room.card.style.display,"block");
  assert.match(panel.innerHTML,/Rate limit active/);
  assert.equal(game.stale,false);
  const checkHold = () => {
    assert.equal(game.stale,true);
    assert.ok(!panel.hidden && panel.innerHTML.includes(p.name));
    assert.match(panel.innerHTML,/Feed interrupted/);
    assert.doesNotMatch(panel.innerHTML,/Agent sessions|Agents working|PR approval|Rate limit active|under attack|Human input/);
    assert.equal(room.card.style.display,"none");
    assert.ok(actions.every(b => b.hidden));
  };
  tick(100);
  checkHold();
  game.update([p],[],{},stamp);
  tick(100);
  checkHold();
  let responses = 0;
  room.sound.ack = room.sound.intercept = () => responses++;
  room.openPanel(n);
  room.showCard(n, {x:10,y:10});
  checkHold();
  assert.equal(responses,0);
  assert.equal(n.p.rate_limited,true,"the held snapshot should remain intact");

  // Even a newer observation can already be too old on arrival.
  const fresh = {...p, agents_waiting:0, prs_waiting:0, pressure:"normal", rate_limited:false, busyness:"light"};
  game.update([fresh],[],{},now-45000);
  tick(4000);
  checkHold();
  assert.equal(n.p.rate_limited,true);
  game.update([fresh]);
  if (relay) { tick(3900); checkHold(); }
  tick(100);
  assert.equal(game.stale,false);
  assert.match(panel.innerHTML,/Agents working/);
  assert.doesNotMatch(panel.innerHTML,/Feed interrupted|Rate limit active|under attack/);
  assert.equal(actions[1].hidden,false);
  game.update([p],[],{},now-4001);
  tick(4000);
  assert.equal(n.p.rate_limited,false,"a late response rewound the base");
  if (relay) {
    game.update([p]);
    tick(50000); // page slept through the scheduled TV cut
    checkHold();
    assert.equal(n.p.rate_limited,false,"expired queue entry replaced the last picture");
  } else {
    tick(45000);
    checkHold();
    // A live poll can restore the panel before the next animation frame.
    // Even if that frame is delayed a full heartbeat, hide it again.
    game.update([p]);
    assert.match(panel.innerHTML,/Rate limit active/);
    tick(45000);
    checkHold();
  }
  game.update([]);
  tick(4000);
  assert.equal(game.stale,false);
  assert.ok(panel.hidden,"removed project remained selected after recovery");
  console.log("Verified feed expiry, cached retries, quiet reinspection and recovery");
}

// The queue belongs to the spend that requested a pickup. Neither a later
// board nor the relay delay can extend that spend's validity.
export function checkDispatchExpiry(room, game, project, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const {harvesters, nodes} = room;
  const a = {...project, name:"north", provider:"claude", harness:"claude", state:"active", power:"ON",
    agents:2, agents_waiting:0, probe_at:now, login:"ok", rate_limited:false, pressure:"normal"};
  const b = {...a, name:"south"};
  let seq = 0;
  const spend = (p, expires) => ({type:"harvest", project:p.name, id:"pickup-"+(++seq),
    amount:7, probe_at:expires-900});
  const poll = (events=[], left=a, right=b) => {
    game.update([left,right],events);
    tick(relay ? 4 : 1);
  };
  poll([],a,{...b,rate_limited:true,pressure:"empty"});
  // A stale replay must not lift a crew's hold after a missing check.
  const gap = {...b,rate_limited:undefined,pressure:undefined};
  poll([spend(b,now+(relay ? 2 : 0))],a,gap);
  assert.ok(nodes.get(b.name).crew.held);
  assert.ok(!harvesters.trip(b.name));
  const deadline = now+12;
  poll([spend(a,now+100),spend(b,deadline)],a,gap);
  const active = harvesters.trip(a.name);
  assert.ok(active?.m && harvesters.trip(b.name)?.leg==="queued");
  assert.ok(!nodes.get(b.name).crew.held);
  // An extra order on the road is distinct from the active trip.
  poll([spend(a,deadline)],{...a,probe_at:now},{...b,probe_at:now});
  assert.ok(active.pending && harvesters.trip(b.name));
  tick(deadline-now);
  assert.ok(!active.pending && !harvesters.trip(b.name));
  assert.ok(harvesters.trip(a.name)===active && !active.recall);
  assert.equal(active.bay.queue.length,0);
  // Coalescing a newer spend extends only that project's pending order.
  const end = now+12;
  poll([spend(a,end),spend(b,end)]);
  poll([spend(b,end+10)]);
  tick(end-now);
  assert.ok(!active.pending && harvesters.trip(b.name)?.leg==="queued");
  tick(10);
  assert.ok(!harvesters.trip(b.name));
  assert.equal(active.bay.queue.length,0);
  console.log("Expired deltas stay quiet, later probes preserve holds, and only fresh work remains queued.");
}

// The scene may first display a stop after its own deadline, even though
// the poll itself is still current. Exercise transit time and the TV cut.
export function checkStandbyTransfer(room, game, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+2, id = 0;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const {nodes,harvesters} = room;
  const p = {name:"Depot",provider:"claude",harness:"claude",state:"active",stage:"Building",
    runs_on:"core",power:"ON",agents:4,agents_waiting:0,busyness:"light",probe_at:now,tokens:42};
  const crew = () => nodes.get(p.name).crew;
  const spend = () => ({type:"harvest",id:"spend-"+(++id),project:p.name,amount:3,probe_at:now});
  const spoken = [];
  room.sound.speak = line => spoken.push(line);
  function poll(rows,events=[],delay=0) {
    const saved = JSON.stringify(rows), observed = Date.now();
    if (delay && !relay) tick(delay);
    game.update(rows,events,{},observed);
    tick(relay ? 4 : 1);
    assert.equal(JSON.stringify(rows),saved);
  }

  const idle = {...p,agents:0,probe_at:now};
  const deadline = now+8;
  // The joiner missed both stops. One expires between frames and the
  // other while the next board is in transit. Neither starts a pickup.
  const waiting = {...idle,supply_pending:["five_hour","seven_day"],
    quota_hold_until:{five_hour:deadline,seven_day:deadline+2}};
  poll([waiting]);
  assert.equal(crew().awaiting,"Five-hour quota · Seven-day quota");
  tick(deadline-now);
  assert.equal(crew().awaiting,"Seven-day quota");
  poll([waiting],[],3);
  assert.equal(crew().awaiting,"");
  assert.ok(!crew().held && !crew().resetting && !harvesters.active);
  assert.equal(harvesters.bays.claude.amount,null);
  assert.equal(spoken.length,0);
  poll([{...p,probe_at:now}]);
  assert.equal(crew().mode,"work");
  assert.ok(!harvesters.trip(p.name)?.pending && !harvesters.active);
  poll([]);

  // First board after a reload. There is no stop event or previous crew.
  const gap = {...p,supply_pending:["rate_limit","seven_day"]};
  poll([gap]);
  assert.equal(crew().mode,"unknown");
  assert.equal(crew().standby,"Rate limit · Seven-day quota");
  assert.ok(!nodes.get(p.name).quotaLamp && !nodes.get(p.name).link);
  assert.equal(harvesters.bays.claude.amount,null);
  assert.equal(spoken.length,0,"pending checks caused a new radio alarm");
  poll([gap],[spend()]);
  assert.equal(crew().mode,"unknown","replayed spend bypassed the journal hold");
  assert.ok(!harvesters.trip(p.name)?.pending && !harvesters.active);
  poll([{...p,rate_limited:false,supply_pending:["seven_day"]}]);
  assert.equal(crew().standby,"Seven-day quota");
  poll([{...p,quota_at:now,pressure:"normal",quota:{seven_day:{used_percentage:4,resets_at:now+600}}}]);
  assert.equal(crew().mode,"work");
  assert.ok(!harvesters.active,"recovery created an unmeasured pickup");
  poll([]);

  // Two exhausted windows can recover separately. The first check can
  // clear its own hold but must never display a balance or start a trip.
  const empty = {used_percentage:100,resets_at:now+500};
  const dry = {...p,pressure:"empty",quota_at:now,quota:{five_hour:empty,seven_day:empty}};
  poll([dry]);
  const partial = {...p,supply_pending:["seven_day"],quota_clear_until:{five_hour:now+60}};
  poll([partial]);
  assert.equal(crew().standby,"Seven-day quota");
  assert.equal(harvesters.bays.claude.amount,null);
  assert.ok(!harvesters.active && !nodes.get(p.name).quotaLamp);
  const restored = {...p,pressure:"normal",quota_at:now,
    quota:{seven_day:{used_percentage:12,resets_at:now+600}}};
  poll([restored]);
  assert.equal(crew().mode,"work");
  assert.ok(!harvesters.active,"independent refills created an unmeasured trip");

  // A viewer can miss the partial poll. A deadline that expires before
  // presentation must not clear the other hold, even on the relay.
  poll([dry]);
  const other = {...restored,quota:{five_hour:{used_percentage:8,resets_at:now+600}}};
  poll([{...other,quota_clear_until:{seven_day:now+2}}],[],3);
  assert.equal(crew().standby,"Seven-day quota");
  poll([{...other,quota_clear_until:{seven_day:now+60}}]);
  assert.equal(crew().mode,"work");
  assert.ok(!harvesters.active);
  poll([]);

  poll([p]);
  const stopped = {...p,rate_limited:true,pressure:"empty",limit_valid_until:now+30,
    quota_at:now,quota:{seven_day:{used_percentage:100,resets_at:now+30}}};
  poll([stopped]);
  assert.equal(crew().mode,"stop");
  const moved = {...p,runs_on:"edge"};
  poll([moved]);
  assert.equal(crew().standby,"Rate limit · Seven-day quota","a move cleared the stop");
  poll([{...moved,rate_limited:false}]);
  assert.equal(crew().standby,"Seven-day quota");
  poll([{...moved,provider:"local",local_available:true}]);
  assert.equal(crew().mode,"work","new provider inherited a hold");

  poll([p],[spend()]);
  for (let i=0;i<80 && harvesters.active?.leg!=="out";i++) tick(.05);
  const truck = harvesters.trip(p.name);
  assert.equal(truck?.leg,"out");
  poll([p],[spend()]);
  assert.ok(truck.pending);
  spoken.length = 0;
  const short = {...p,rate_limited:true,pressure:"empty",limit_valid_until:now+2,
    login:"needs_login",login_valid_until:now+2,quota_at:now,
    quota:{five_hour:{used_percentage:100,resets_at:now+2}}};
  const alarms = ["tokens-empty","login"].map(type=>({type,id:"old-"+type,project:p.name}));
  poll([short],[...alarms,spend()],3);
  assert.equal(crew().mode,"unknown");
  assert.equal(crew().standby,"Login · Rate limit · Five-hour quota");
  assert.ok(!nodes.get(p.name).quotaLamp && !nodes.get(p.name).link);
  assert.equal(harvesters.bays.claude.amount,null);
  assert.ok(truck.blocked && !truck.pending,"missed stop left a pickup moving or queued");
  assert.equal(spoken.length,0,"expired alarm reached the radio");
  poll([{...p,login:"ok",rate_limited:false}]);
  assert.equal(crew().standby,"Five-hour quota");
  assert.ok(truck.blocked);
  poll([p],[spend()]);
  assert.equal(crew().mode,"work");
  assert.ok(!truck.blocked && truck.pending);

  const local = {...p,provider:"local"};
  poll([{...local,local_available:false,local_valid_until:now+2}],[],3);
  assert.equal(crew().standby,"Local GPU");
  poll([{...local,local_available:true,local_valid_until:now+2}],[],3);
  assert.equal(crew().standby,"Local GPU","expired recovery restarted work");
  poll([]);
  poll([{...local,local_available:false,local_valid_until:now-1}]);
  assert.equal(crew().mode,"work","a retired project or already stale check created a hold");
  poll([]);
  poll([{...local,supply_pending:["local_gpu"]}]);
  assert.equal(crew().standby,"Local GPU");
  poll([{...p,supply_pending:["login","five_hour"]}]);
  assert.equal(crew().standby,"Login · Five-hour quota");
  poll([p],[spend()]);
  assert.equal(crew().mode,"work");
  console.log("Standby survives reloads, moves, transit and delayed cuts. Independent hold expiry passed.");
}

// Let the caption finish typing independently of the feed and render clocks.
export async function checkRadioFreshness(room, game, caption, ticker, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+1, cuts = 0;
  Date.now = () => now * 1000;
  const typed = new Set(), spoken = [];
  globalThis.setInterval = fn => { typed.add(fn); return fn; };
  globalThis.clearInterval = fn => typed.delete(fn);
  const type = () => { for (let i=0; i<256; i++) for (const fn of typed) fn(); };
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  room.sound.speak = line => spoken.push(line);
  Object.defineProperty(room.sound, "on", {value:true});
  room.sound.cutSpeech = () => cuts++;
  const base = {name:"Foundry", provider:"claude", harness:"claude", stage:"Building", power:"ON"};
  const send = (attrs, event) => {
    game.update(attrs ? [{...base,...attrs}] : [], event ? [{type:event,project:base.name}] : []);
    tick(4);
  };
  const quota = used => ({pressure:"critical",quota_at:now,
    quota:{five_hour:{used_percentage:used,resets_at:now+90}}});

  send({...quota(97),quota_at:now-876});
  tick(17);
  type();
  assert.match(caption.textContent,/Reserves critical/);
  tick(3);
  type();
  assert.doesNotMatch(ticker.innerHTML,/critical/);
  assert.equal(caption.textContent,"","expired idle report still on screen");
  assert.equal(spoken.length,1,"retiring a reading invented a new report");

  const active = quota(97);
  send(active,"tokens-critical");
  type();
  assert.match(caption.textContent,/3 percent/);
  send({...active,quota_at:now,agents:3});
  assert.match(caption.textContent,/3 percent/,"same balance interrupted");
  assert.equal(room.focusedProject,base.name,"an unrelated update dropped the camera");
  send({...quota(98),quota:{five_hour:{...active.quota.five_hour,used_percentage:98}}});
  assert.equal(caption.textContent,"","stale amount within the same warning level");

  // Same percentage and window length, but a different allocation.
  send(quota(98),"tokens-critical");
  type();
  assert.match(caption.textContent,/2 percent/);
  send(quota(98));
  type();
  assert.equal(caption.textContent,"","old warning survived a replacement allocation");
  assert.equal(room.focusedProject,null,"replacement allocation retained the old camera shot");

  // The supplying window and the rate limit can expire independently.
  const external = [];
  window.shipopsTvSay = (text,who) => { external.push([text,who]); return new Promise(()=>{}); };
  send({pressure:"empty",rate_limited:true,limit_valid_until:now+6,quota_at:now,
    quota:{five_hour:{used_percentage:100,resets_at:now+40}}},"tokens-empty");
  assert.match(external[0][0],/rate limit/);
  tick(2);
  assert.equal(room.nodes.get(base.name).p.pressure,"empty");
  assert.deepEqual(external.slice(1),[["","HOLD"]],"late TV voice still queued");
  type();
  assert.equal(caption.textContent,"","interrupted typing came back");
  // One that is already being heard is finished, under its own caption.
  external.length = 0;
  window.shipopsTvSay = async (text,who) => { external.push([text,who]); return 6; };
  const later = quota(98);
  send(later,"tokens-critical");
  await new Promise(resolve=>setImmediate(resolve));
  send({...later,quota:{five_hour:{...later.quota.five_hour,used_percentage:99}}});
  type();
  assert.match(caption.textContent,/2 percent/,"the caption left before the voice");
  assert.equal(room.focusedProject,null);
  tick(3);
  assert.equal(caption.textContent,"","an old warning outlived its voice");
  assert.equal(external.length,1,"a started line was withdrawn");
  delete window.shipopsTvSay;

  send({agents:3,agents_waiting:2,probe_at:now-876});
  tick(17);
  type();
  assert.match(caption.textContent,/2 agents/);
  tick(3);
  assert.equal(caption.textContent,"");
  send({dispatches:[{kind:"request"}]});
  tick(17);
  type();
  assert.match(caption.textContent,/open dispatches/);
  send({});
  assert.doesNotMatch(ticker.innerHTML,/open dispatches/);
  assert.equal(caption.textContent,"");

  send(quota(98),"tokens-critical");
  send(null);
  type();
  assert.equal(caption.textContent,"");
  assert.doesNotMatch(ticker.innerHTML,/FOUNDRY/);

  send(quota(98),"tokens-critical");
  send({},"deploy");
  type();
  assert.match(caption.textContent,/deployed/);
  send({});
  assert.match(caption.textContent,/deployed/);
  // A machine is at the base and starts loading its line.
  // The limit expires while the renderer is between frames. A measured
  // empty quota remains, so checking just the severity would still pass.
  const timers = new Set();
  globalThis.setTimeout = (fn,ms) => {
    if (ms >= 2700 && ms < 12000) timers.add(fn);
    return fn;
  };
  globalThis.clearTimeout = fn => timers.delete(fn);
  let finish;
  room.sound.readLine = () => new Promise(resolve=>{ finish=resolve; });
  send({pressure:"empty",rate_limited:true,limit_valid_until:now+9,quota_at:now,
    quota:{five_hour:{used_percentage:100,resets_at:now+90}}},"tokens-empty");
  type();
  assert.equal(room.focusedProject,base.name);
  assert.match(caption.textContent,/rate limit/);
  const reports = spoken.length;
  tick(4);
  let there = true;
  room.radio.arrive({name:base.name,why:"load",there:()=>there});
  assert.ok(finish);
  there = false;
  finish(["MACHINE","Late reply"]);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(spoken.length,reports,"a machine spoke after leaving");
  now++;
  tick(1);
  type();
  assert.equal(caption.textContent,"");
  assert.equal(room.focusedProject,null,"expired reading kept the camera");
  assert.match(ticker.innerHTML,/quota empty/);
  assert.doesNotMatch(ticker.innerHTML,/rate limited/);
  assert.ok(!room.harvesters.active);

  // A dropped line does not consume the machine's cooldown. Keep the
  // original shot through the line, then discard it on a feed hold.
  room.sound.readLine = async () => ["MACHINE","Current reply"];
  send(quota(98),"tokens-critical");
  tick(4);
  room.radio.arrive({name:base.name,why:"load",there:()=>true});
  await new Promise(resolve=>setImmediate(resolve));
  type();
  assert.equal(caption.textContent,"Current reply");
  assert.equal(room.focusedProject,base.name);
  window.__shipopsPreview = false;
  tick(51);
  assert.ok(game.stale);
  assert.equal(room.focusedProject,null,"stale camera shot carried across a feed hold");
  send({});
  assert.ok(!game.stale && !room.focusedProject);
  assert.equal(cuts,0,"a voice was cut");
  console.log("Live captions, measured balances, worker expiry, interrupted typing and TV voice cancellation passed.");
}

// The configured thresholds are 25.5% low and 9% critical. The client
// receives classifications, never settings or a forecast of the refill.
export function checkWindowAlerts(room, game, panel, ticker, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now * 1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const spoken = [];
  room.sound.speak = text => spoken.push(text);
  const base = {name:"Depot",provider:"claude",harness:"claude",power:"ON",stage:"Building",
    agents:3,agents_waiting:1,tokens:240,pressure:"critical"};
  const reading = (short,weekly) => ({...base,quota_at:now,quota:{
    five_hour:{used_percentage:98,resets_at:now+short,level:"critical"},
    seven_day:{used_percentage:74.5,resets_at:now+weekly,level:"low"}}});
  const p = reading(6,10), saved = JSON.stringify(p);
  game.update([p]);
  tick(4);
  const n = room.nodes.get(base.name);
  room.openPanel(n);
  assert.equal(n.crew.mode,"signal");
  assert.match(panel.innerHTML,/Quota critical/);
  assert.match(panel.innerHTML,/2% left · critical/);
  assert.match(panel.innerHTML,/25.5% left · low\s*<div class="meter"><i class="low"/);
  tick(2);
  assert.equal(n.p.pressure,"low","weekly warning lost with the five-hour reading");
  assert.equal(n.crew.mode,"low");
  assert.equal(n.workers.children[0].userData.panel.colour,0xe28200);
  assert.equal(n.workers.children[2].userData.panel.colour,0x56cdff);
  assert.equal(n.quotaLamp,0xffae19);
  assert.match(panel.innerHTML,/Quota low/);
  assert.match(panel.innerHTML,/25.5% left/);
  assert.doesNotMatch(panel.innerHTML,/5 hour quota|Quota critical/);
  assert.match(ticker.innerHTML,/quota low/);
  tick(4);
  assert.equal(n.crew.mode,"work");
  assert.equal(n.quotaLamp,0);
  assert.equal(room.harvesters.bays.claude.amount,null);
  assert.doesNotMatch(panel.innerHTML,/Quota low|7 day quota/);
  assert.equal(JSON.stringify(p),saved);

  // Losing the larger window between polls must not silence another
  // critical reading. In relay mode the first deadline precedes the cut.
  const both = reading(10,2);
  both.quota.seven_day = {used_percentage:99,resets_at:now+2,level:"critical"};
  game.update([both],relay ? [{type:"quota-reset",project:base.name}] : []);
  tick(4);
  assert.equal(n.crew.mode,"signal");
  assert.match(panel.innerHTML,/Quota critical/);
  assert.match(panel.innerHTML,/2% left/);
  assert.doesNotMatch(panel.innerHTML,/7 day quota/);
  assert.equal(spoken.length,0,"a partial reading announced a refill");
  assert.equal(room.harvesters.count,0);

  // A missing exhausted window is still a hold, even with a classified sibling.
  const stopped = reading(5,30);
  stopped.quota.five_hour = {used_percentage:100,resets_at:now+5,level:"empty"};
  stopped.pressure = "empty";
  game.update([stopped]);
  tick(4);
  assert.equal(n.crew.mode,"stop");
  tick(1);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(n.crew.awaiting,"Five-hour quota");
  assert.ok(!n.p.quota && !n.p.pressure);
  assert.equal(room.harvesters.bays.claude.amount,null);
  assert.equal(room.harvesters.count,0);
  console.log("Live quota windows retain their own warning, and expiry cannot prove a refill.");
}

// The header and ticker must describe the same displayed snapshot. The
// relay's next poll may have arrived without being visible to viewers.
export function checkTicker(game, ticker, counter, relay, advance) {
  window.__shipopsPreview = false;
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const base = {name:"Depot",state:"active",stage:"Building",percent:35,power:"ON"};
  const poll = (patch, ms=4000) => {
    game.update([{...base,...patch}]);
    tick(ms);
  };
  poll({tokens:40});
  assert.equal(counter.textContent,"40");
  assert.match(ticker.innerHTML,/40 recorded tokens/);
  poll({tokens:47},3900);
  if (relay) {
    assert.equal(counter.textContent,"40");
    assert.match(ticker.innerHTML,/40 recorded tokens/);
    tick(100);
  }
  assert.equal(counter.textContent,"47");
  assert.match(ticker.innerHTML,/47 recorded tokens/);
  assert.doesNotMatch(ticker.innerHTML,/40 recorded tokens/);

  let html = ticker.innerHTML, writes = 0;
  Object.defineProperty(ticker,"innerHTML",{get:()=>html,set:v=>{html=v;writes++;}});
  poll({tokens:47});
  assert.equal(writes,0,"unchanged news rewrote the moving ticker");
  const delay = relay ? 4000 : 50;
  poll({tokens:47,percent:70},delay);
  assert.match(html,/construction · 70%/);
  assert.doesNotMatch(html,/35%/);
  poll({tokens:47,stage:"Deployed"},delay);
  assert.match(html,/DEPOT deployed/);
  assert.doesNotMatch(html,/DEPOT is live/);
  assert.doesNotMatch(html,/construction/);
  poll({tokens:47,parked:true},delay);
  assert.match(html,/DEPOT is parked/);
  poll({tokens:0},delay);
  assert.equal(counter.textContent,"0");
  assert.match(html,/0 recorded tokens/);
  poll({},delay);
  assert.equal(counter.textContent,"—");
  assert.doesNotMatch(html,/recorded tokens/);

  // The ticker follows the displayed crew's deadlines, including a
  // missing window that expires between snapshots and a separate hold.
  poll({provider:"claude",supply_pending:["login","five_hour"],
    quota_hold_until:{five_hour:now/1000+5}},delay);
  assert.match(html,/DEPOT · checks pending · Login · Five-hour quota/);
  tick(5000);
  assert.match(html,/DEPOT · checks pending · Login/);
  assert.doesNotMatch(html,/Five-hour quota|supply link cut|quota empty/);
  const rows = [{...base,provider:"claude",tokens:10},{name:"Dock",tokens:5}];
  game.update(rows);
  tick(delay);
  assert.match(html,/DEPOT · checks pending · Login/);
  assert.doesNotMatch(html,/DOCK · checks pending/);
  assert.match(html,/15 recorded tokens/);
  assert.equal(counter.textContent,"15");
  tick(45000);
  assert.ok(game.stale);
  assert.equal(counter.textContent,"—");
  assert.equal(html,"");
  game.update([{...rows[0],login:"ok"},rows[1]]);
  tick(delay);
  assert.doesNotMatch(html,/checks pending/);
  assert.match(html,/15 recorded tokens/);
  assert.equal(counter.textContent,"15");
  game.update([]);
  tick(delay);
  assert.equal(counter.textContent,"—");
  assert.equal(html,"");
  console.log("Token totals, project headlines, relay delay, quiet refresh and stale recovery passed.");
}

// The action camera, mix and withdrawing units follow the displayed
// observation, even when the relay or a slow frame crosses the deadline.
export function checkContact(game,room,banner,relay,advance) {
  let now = Date.now()+1000, intensity;
  Date.now = () => now;
  const tick = ms => { now+=ms; advance(ms); };
  const frames = n => { for (let i=0;i<n;i++) tick(50); };
  const {sound,raiders,nodes,slowBox} = room;
  sound.setIntensity = v => { intensity = v; };
  const base = {name:"Foundry",runs_on:"core",state:"active",power:"ON",load:9,busyness:"overloaded"};
  const attack = {type:"attack",project:base.name};
  function poll(seconds, list=[attack], patch={}) {
    game.update([{...base,...patch,probe_at:now/1000-900+seconds+(relay?4:0)}],list);
    tick(relay ? 4000 : 50);
  }
  poll(2);
  assert.equal(banner.style.opacity,"1");
  assert.equal(intensity,.9);
  assert.ok(room.heldBase);
  tick(2000);
  assert.equal(banner.style.opacity,"0","expired attack still covers the scene");
  assert.equal(intensity,.05,"combat score outlived the probe");
  assert.equal(room.heldBase,null);
  assert.ok(!room.worst && slowBox.hidden);
  tick(3100);
  assert.ok(slowBox.hidden,"queued attack cut ran after expiry");
  poll(7);
  frames(102);
  assert.ok(!slowBox.hidden,"current overload missed its delayed shot");
  assert.ok(raiders.length);
  const unit=raiders[0];
  assert.ok(!unit.rise && !unit.withdrawing && !unit.dying);
  tick(2000);
  assert.ok(slowBox.hidden,"active slow motion outlived its evidence");
  assert.ok(unit.withdrawing && !room.heldBase);
  assert.equal(intensity,.05);
  assert.equal(nodes.get(base.name).p.busyness,undefined);
  frames(180);
  assert.equal(raiders.length,0,"retreat never cleared the ramp");

  // Lose the target during emergence. The chassis must sink back at
  // the same point, with no claim that the defenders won the fight.
  poll(12);
  for (let i=0; !raiders.length && i<160; i++) tick(50);
  const emerging = raiders[0];
  assert.ok(emerging?.rise);
  frames(4);
  const point = emerging.r.position.clone();
  tick(12000);
  assert.ok(emerging.withdrawing && emerging.r.position.y < point.y);
  assert.equal(emerging.r.position.x,point.x);
  assert.equal(emerging.r.position.z,point.z);
  assert.equal(banner.style.opacity,"0");
  assert.doesNotMatch(banner.firstChild.textContent,/REPELLED/);
  frames(10);
  assert.ok(!raiders.length && !room.mixers.has(emerging.c.mixer));

  // A second front still drives the music and director when the first
  // disappears. A confirmed easing may show a repelled call of its own.
  const other = {...base,name:"Refinery",runs_on:"edge",load:4};
  const stamp = now/1000 + (relay?4:0);
  game.update([{...base,probe_at:stamp-899},{...other,probe_at:now/1000}],[attack]);
  tick(relay?4000:50);
  assert.equal(room.heldBase.p.name,base.name);
  tick(1100);
  assert.equal(room.heldBase.p.name,other.name);
  assert.equal(banner.style.opacity,"0");
  assert.equal(intensity,.9);
  game.update([{...other,busyness:"light",load:1,probe_at:now/1000}],
    [{type:"repelled",project:other.name}]);
  tick(relay?4000:50);
  assert.equal(banner.style.opacity,"1");
  assert.match(banner.firstChild.textContent,/REPELLED/);
  assert.equal(intensity,.05);
  game.update([{...other,busyness:undefined,load:undefined,pressure:"critical"}]);
  tick(relay?4000:50);
  assert.equal(banner.style.opacity,"0");
  assert.ok(slowBox.hidden && !room.heldBase);
  assert.equal(intensity,.78,"lost contact silenced a current shortage");
  // An auto shot may not seize control after a viewer chooses an angle.
  poll(30);
  room.observe(0,0,0,4,.5);
  tick(5500);
  assert.ok(slowBox.hidden);
  assert.equal(room.target.x,0);
  assert.equal(room.target.z,0);
  console.log("Contact expiry released the banner, director, score and approach.");
}

// The reset removes the live window before the hold on that reading expires.
// No poll, new event or unrelated deadline should be needed to wake the crew.
export function checkHoldDeadline(room, game, panel, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+2;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const {nodes,harvesters} = room;
  const spoken = [];
  room.sound.speak = line => spoken.push(line);
  const start = now;
  const p = {name:"Depot",provider:"claude",harness:"claude",state:"active",stage:"Building",
    runs_on:"core",power:"ON",agents:4,agents_waiting:0,busyness:"light",probe_at:start,tokens:42,
    pressure:"empty",quota_at:start-888,quota:{
      five_hour:{used_percentage:100,resets_at:start+6,level:"empty"},
      seven_day:{used_percentage:30,resets_at:start+500,level:"normal"}}};
  // This second site loses its weekly reading before the board arrives.
  // Its independent rate limit must still need confirmation afterwards.
  const other = {...p,name:"Yard",rate_limited:true,limit_valid_until:start+7,
    quota_at:start-885,quota:{seven_day:{used_percentage:100,resets_at:start+2,level:"empty"}}};
  const rows = [p,other], saved = JSON.stringify(rows);
  if (!relay) tick(3);
  game.update(rows,[],{},start*1000);
  tick(relay ? 4 : 1);
  const n = nodes.get(p.name), yard = nodes.get(other.name);
  room.openPanel(n);
  assert.equal(n.crew.mode,"stop");
  assert.equal(yard.crew.awaiting,"Seven-day quota");
  tick(2);
  assert.equal(n.crew.standby,"Five-hour quota");
  assert.match(panel.innerHTML,/Crew on standby/);
  tick(5);
  assert.equal(n.crew.mode,"unknown");
  assert.equal(yard.crew.awaiting,"Rate limit · Seven-day quota");
  tick(1);
  assert.equal(n.crew.awaiting,"","expired five-hour hold survived its deadline");
  assert.equal(n.crew.mode,"work");
  assert.doesNotMatch(panel.innerHTML,/Crew on standby|Awaiting fresh checks|Quota exhausted/);
  assert.ok(!n.p.quota && !n.p.pressure && !n.quotaLamp && !n.crew.resetting);
  assert.equal(yard.crew.standby,"Rate limit · Seven-day quota");
  tick(3);
  assert.equal(yard.crew.standby,"Rate limit");
  assert.ok(yard.crew.held && !yard.crew.resetting);
  assert.equal(harvesters.bays.claude.amount,null);
  assert.ok(!harvesters.active && !harvesters.trip(p.name)?.pending && !game.stale);
  assert.equal(spoken.length,0);
  assert.equal(JSON.stringify(rows),saved);
  console.log("Window holds expire independently after reset or transit without reporting a refill.");
}

// Even when the severity stays the same, a delayed warning belongs to
// one check. The surviving balance still controls the crew and the lamp.
export function checkWarningSource(room, game, ticker, relay, advance) {
  let now = Math.ceil(Date.now()/1000)+2;
  Date.now = () => now*1000;
  const tick = seconds => { now += seconds; advance(seconds*1000); };
  const spoken = [];
  room.sound.speak = line => spoken.push(line);
  Object.defineProperty(room.sound,"on",{value:true});
  const base = {name:"Depot",provider:"claude",harness:"claude",state:"active",stage:"Building",
    runs_on:"core",power:"ON",agents:3,agents_waiting:0,probe_at:now,tokens:42};
  function send(p, types) {
    const observed = Date.now(), saved = JSON.stringify(p);
    if (!relay) tick(3);
    game.update([p],types.map(type=>({type,project:p.name})),{},observed);
    tick(relay ? 4 : 1);
    assert.equal(JSON.stringify(p),saved);
  }
  const quota = (used,ttl) => ({used_percentage:used,resets_at:now+ttl,level:used===100?"empty":"critical"});
  send({...base,pressure:"critical",quota_at:now,needs_count:1,
    quota:{five_hour:quota(99,2),seven_day:quota(98,30)}},["tokens-critical","needs"]);
  const n = room.nodes.get(base.name);
  assert.equal(n.crew.mode,"signal");
  assert.equal(n.p.quota.seven_day.used_percentage,98);
  assert.match(ticker.innerHTML,/quota critical/);
  assert.equal(spoken.length,1);
  assert.match(spoken[0],/needs your attention/,"expired warning displaced a current story");

  // The limit lapses before the cut while an exhausted quota is still live.
  send({...base,pressure:"empty",rate_limited:true,limit_valid_until:now+2,
    quota_at:now,quota:{five_hour:quota(100,90)}},["tokens-empty"]);
  assert.equal(n.crew.mode,"stop");
  assert.equal(n.crew.awaiting,"Rate limit");
  assert.match(ticker.innerHTML,/quota empty/);
  assert.equal(spoken.length,1,"the rate-limit warning became a quota alarm");

  // Losing the non-limiting window cannot silence a real warning.
  send({...base,rate_limited:false,pressure:"critical",quota_at:now,
    quota:{five_hour:quota(99,90),seven_day:quota(98,2)}},["tokens-critical"]);
  assert.match(spoken.at(-1),/1 percent left on its five-hour/);
  assert.equal(spoken.length,2);
  assert.ok(!room.harvesters.active && !n.crew.resetting);
  console.log("The caster kept the live warning on its original source through transit and delayed TV.");
}

// A failed check, a lost login and an overload each bring their own contact.
// Every machine leaves with the reading that brought it.
export function checkRaids(game,room,relay,advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now+=ms; advance(ms); };
  const {raiders,nodes,world} = room;
  const well = {name:"Foundry",runs_on:"core",state:"active",power:"ON",stage:"live",load:1,busyness:"light",ci:"passing",login:"ok"};
  let list = [well];
  function poll(next = list, events = []) {
    list = next;
    game.update(list.map(p => ({...p,probe_at:now/1000})),events);
    tick(relay ? 4000 : 50);
  }
  // Keep the reading fresh while the scene plays.
  function until(done, limit = 2400) {
    for (let i=0;i<limit;i++) {
      if (done()) return true;
      if (i%200 === 199) poll(); else tick(50);
    }
    return !!done();
  }
  const settle = n => until(() => false, n);
  const seen = new Set(), fail = {type:"ci-fail",project:well.name};
  const broken = {...well,ci:"failing"}, cut = {...well,login:"needs_login"};
  poll();
  settle(200);
  assert.equal(raiders.length,0,"a healthy base drew machines");

  // A page opened during a long failure shows the damage but no new raid.
  poll([broken]);
  settle(300);
  assert.equal(raiders.length,0,"an old failure started a raid");

  // Listen in: only a machine that is through the gate may talk.
  const visits = [], arrive = room.radio.arrive;
  room.radio.arrive = v => { assert.ok(v.there(),"announced before it arrived"); visits.push(v); };
  let prowls = 0;
  room.sound.intercept = () => prowls++;
  poll([broken],[fail]);
  until(() => raiders.length);
  assert.equal(visits.length + prowls,0,"a machine talked on the approach");
  const first = raiders[0], armour = first.hp;
  // It sets out from the Foundry and surfaces at the gate, never in between.
  const foundry = {x:-52.9,z:22.7}, at = first.r.position;
  assert.ok(Math.hypot(at.x-foundry.x,at.z-foundry.z) < 1,"a machine did not leave from its own base");
  let previous = at.clone(), jumps = 0;
  assert.ok(until(() => {
    if (Math.hypot(at.x-previous.x,at.z-previous.z) > 1) {
      jumps++;
      assert.ok(at.y < world.heightAt(at.x,at.z)-1,"a machine jumped in plain sight");
    }
    previous.copy(at);
    return !first.march && !first.rise;
  }),"the march never reached the gate");
  assert.equal(jumps,1);
  // A soldier may answer in the very step it arrives, never in one before.
  assert.ok(until(() => first.arrived || (assert.equal(first.hp,armour,"shot before it reached its position"), false)),"it never took its position");
  const stand = now;
  assert.ok(until(() => first.dying) && now-stand > 3000,`the fight lasted ${now-stand} ms`);
  assert.equal(visits.length,1);
  assert.ok(until(() => { for (const r of raiders) seen.add(r); seen.add(first); return seen.size === 2 && !raiders.length; }),
    "the raid did not end: "+seen.size+" machines");
  for (const r of seen) assert.ok(r.why === "ci" && r.pc,"wrong raiding party");
  assert.deepEqual(visits.map(v => [v.name,v.why]),[[well.name,"ci"],[well.name,"ci"]]);
  assert.ok(visits.every(v => !v.there()) && !prowls,"a fallen machine kept talking");
  room.radio.arrive = arrive;
  assert.ok(until(() => !nodes.get(well.name).mech),"the defender never went home");
  settle(600);
  assert.ok(seen.size === 2 && !raiders.length,"a red build kept fighting");

  // Fixing the build ends the raid, including the machine still to come.
  poll([broken],[fail]);
  assert.ok(until(() => raiders.length));
  poll([well],[{type:"ci-pass",project:well.name}]);
  assert.ok(raiders.every(r => r.withdrawing || r.dying));
  assert.ok(until(() => !raiders.length));
  settle(300);
  assert.equal(raiders.length,0,"a fixed build was raided");

  // A new login loss brings one scout. The guards see it off, and nobody
  // comes back while the login stays lost. check_scouts.mjs has the rest.
  poll([cut]);
  assert.ok(until(() => raiders.length && raiders[0].arrived));
  const scout = raiders[0], {hp} = scout;
  assert.ok(scout.why === "login" && !scout.pc);
  assert.ok(until(() => scout.hp < hp,400),"the guards let a scout stand");
  assert.ok(until(() => !raiders.length && !nodes.get(well.name).mech),"the scout stayed");
  settle(600);
  assert.equal(raiders.length,0,"a lost login kept bringing scouts");

  // An assault elsewhere in the zone takes the gate from the scout.
  const other = {...well,name:"Harbour",load:9,busyness:"overloaded"};
  poll([well]); settle(20); poll([cut]);
  assert.ok(until(() => raiders.length && !raiders[0].rise));
  settle(60);
  const early = raiders[0];
  assert.ok(early.why === "login" && !early.arrived);
  poll([cut,other]);
  assert.ok(early.withdrawing,"a scout blocked an assault");
  assert.ok(until(() => raiders.some(r => r.why === "load" && r.n.p.name === other.name)));
  assert.ok(raiders.filter(r => r !== early).every(r => r.why === "load"));
  poll([cut,{...other,load:1,busyness:"light"}]);
  assert.ok(until(() => !raiders.length));
  settle(600);
  assert.equal(raiders.length,0,"the scout returned for an old loss");
  poll([well]);

  // Tokens running out bring one raid on the lift for the whole base.
  const short = {...well,provider:"claude",pressure:"critical"}, second = {...short,name:"Harbour"};
  const warn = p => ({type:"tokens-critical",project:p.name});
  poll([short,second]);
  settle(200);
  assert.equal(raiders.length,0,"an old shortage started a raid");
  poll([short,second],[warn(short),warn(second)]);
  const thieves = new Set(), gate = world.gates.core;
  assert.ok(until(() => { for (const r of raiders) thieves.add(r); return thieves.size === 2 && !raiders.length; }),
    "the token raid did not end: "+thieves.size+" machines");
  for (const r of thieves) {
    assert.ok(r.why === "tokens" && r.pc && r.arrived,"wrong token raiders");
    const away = Math.hypot(r.spot.x-gate.x,r.spot.z-gate.z);
    assert.ok(away > 1.5 && away < 4,"not at the lift: "+away);
  }
  settle(400);
  assert.equal(raiders.length,0,"a shortage kept bringing machines");
  // A refill sends them home. A local model has no tokens to steal.
  poll([short],[warn(short)]);
  assert.ok(until(() => raiders.length));
  poll([{...short,pressure:"normal"}],[{type:"quota-reset",project:well.name}]);
  assert.ok(raiders.every(r => r.withdrawing || r.dying) && until(() => !raiders.length));
  poll([{...short,provider:"local"}],[warn(short)]);
  settle(300);
  assert.equal(raiders.length,0,"machines raided a local model for tokens");
  poll([well]);
  settle(100);

  // A powered-off base has nothing to scout or sabotage.
  poll([{...broken,login:"needs_login",power:"OFF"}],[fail]);
  settle(300);
  assert.equal(raiders.length,0,"machines attacked an offline base");
  assert.ok(world.defences.core);
  console.log("Sabotage raids, token raids, login scouts and assaults follow their own readings.");
}
