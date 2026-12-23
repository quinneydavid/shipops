// Exercise the dashboard poller against the running Three.js scene. Only
// the page chrome, HTTP responses and clocks are supplied by this check.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

async function dashboard(start, read, badge=()=>{}) {
  let refresh;
  const element = {addEventListener(){}, setAttribute(){}, classList:{
    toggle(name,value) { if (name==="stale") badge(value); }
  }};
  const page = vm.createContext({
    Date, performance, AbortController, window:{addEventListener(){}}, matchMedia:()=>({matches:false}),
    location:{hash:"#/war?broadcast=1",pathname:"/war"},
    document:{documentElement:{dataset:{}},body:element,getElementById:()=>element,
      querySelectorAll:()=>[],addEventListener(){}},
    setInterval(fn,ms) { if (ms===15000) refresh=fn; },
    async fetch(path, options) {
      assert.ok(path.startsWith("/api/tv/feed"));
      const row = read(new URL(path,"https://tv.example").searchParams.get("since"),options?.signal);
      return {ok:!!row, json:async()=>row};
    }
  });
  const scene = new vm.SyntheticModule(["start"],function(){this.setExport("start",start);},{context:page});
  await scene.link(()=>{});
  await scene.evaluate();
  const source = name=>fs.readFileSync(new URL("../shipops/web/static/js/"+name,import.meta.url),"utf8");
  const app = new vm.SourceTextModule(source("app.js"),{context:page,importModuleDynamically:async key=>{
    assert.equal(key,"/static/js/war3d.js");
    return scene;
  }});
  await app.link(()=>new vm.SourceTextModule(source("icons.js"),{context:page}));
  await app.evaluate();
  await new Promise(resolve=>setImmediate(resolve));
  return refresh;
}

export async function checkHeartbeat(game, room, broadcastClock, relay, advance) {
  window.__shipopsPreview = false;
  const project = {name:"Foundry", runs_on:"core", stage:"Building", state:"active", power:"ON",
    provider:"claude", harness:"claude", agents:4, agents_waiting:0, rate_limited:false};
  const stopped = {...project, pressure:"empty", rate_limited:true};
  let now = Date.now()+1000, stale, response = project;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const refresh = await dashboard(()=>game, ()=>response && ({projects:[response],events:[],cursor:"same"}),
    value=>{stale=value;});
  tick(4000);
  const n = room.nodes.get(project.name);
  assert.equal(n.crew.mode,"work");
  // One new, successful poll after a wall clock correction. The journal
  // cursor need not advance when the underlying board changes.
  tick(11000);
  now -= 30000;
  response = stopped;
  await refresh();
  if (relay) {
    tick(3900);
    assert.equal(n.crew.mode,"work","the TV revealed the shortage before its cut");
    tick(100);
  } else tick(4000);
  assert.equal(n.crew.mode,"stop","the wall clock hid a new rate limit");
  assert.ok(n.crew.held && !game.stale && !stale);
  // Failed polls must keep the original heartbeat, even while the wall
  // clock moves in either direction. The TV still has its four-second lead.
  response = null;
  now += 120000;
  await refresh();
  assert.equal(stale,false,"a forward adjustment aged the dashboard immediately");
  tick(2000);
  assert.match(broadcastClock.textContent,/^AS OF /,"dashboard and broadcast disagree about freshness");
  now -= 150000;
  tick(38900);
  await refresh();
  assert.ok(!game.stale && !stale);
  tick(100);
  await refresh();
  assert.equal(stale,true);
  if (relay) {
    assert.equal(game.stale,false);
    tick(4000);
  }
  assert.equal(game.stale,true,"a failed poll renewed the scene");
  response = project;
  await refresh();
  tick(4000);
  assert.ok(!game.stale && !stale && !n.crew.held);
  console.log("Live dashboard polls, corrected wall time, TV lead, stale retries and recovery passed.");
}

// The scene can take several polls to load its Blender assets. The journal
// may withdraw earlier events, so only its latest reply is authoritative.
export async function checkStartup(game, room, advance) {
  window.__shipopsPreview = false;
  const base = {name:"Foundry", runs_on:"core", stage:"Building", state:"active", power:"ON",
    provider:"claude", harness:"claude", agents:2, agents_waiting:0, tokens:20};
  const peer = {...base,name:"Relay"};
  const spent = [{...base,tokens:27},{...peer,tokens:27,probe_at:Date.now()/1000-870}];
  const spend = (p,id) => ({type:"harvest",project:p.name,amount:7,id,probe_at:p.probe_at});
  const cursors = [], batches = [];
  let finish, starts = 0, now = Date.now()+1000;
  Date.now = () => now;
  const loading = new Promise(resolve=>{finish=resolve;});
  const refresh = await dashboard(()=>{ starts++; return loading; }, since=>{
    cursors.push(since);
    if (cursors.length===1) return {cursor:"j.0",projects:[base,peer],events:[]};
    if (cursors.length===2) return {cursor:"j.2",projects:spent,events:[spend(spent[0],"j.1"),spend(spent[1],"j.2")]};
    if (cursors.length===3) return null; // a failed retry while still loading
    // The peer's original probe expired during loading. A newer limit on
    // that base must still reach the crew with the current board.
    const events = since==="j.0" ? [spend(base,"j.1")] : [];
    if (since!=="j.3") events.push({type:"tokens-empty",project:peer.name,id:"j.3"});
    const limited = {...spent[1],probe_at:now/1000,rate_limited:true,pressure:"empty"};
    return {cursor:"j.3",projects:[spent[0],limited],events};
  });
  for (let i=0; i<3; i++) {
    now += 15000;
    advance(15000);
    await refresh();
  }
  finish({update(...args) {
    batches.push(args[1].map(e=>e.id));
    game.update(...args);
  }});
  await new Promise(resolve=>setImmediate(resolve));
  advance(4000);
  assert.equal(starts,1);
  assert.equal(room.nodes.get(base.name).p.tokens,27);
  assert.equal(room.harvesters.trip(base.name)?.leg,"raise","first visible board lost the measured pickup");
  assert.ok(!room.harvesters.trip(peer.name),"the loader revived a withdrawn order");
  assert.equal(room.nodes.get(peer.name).crew.mode,"stop");
  assert.deepEqual(batches,[["j.1","j.3"]],"loading handed off more than one board");
  await refresh();
  assert.deepEqual(cursors,[null,"j.0","j.0","j.0","j.3"]);
  assert.deepEqual(batches,[["j.1","j.3"],[]]);
  console.log("Delayed scene start, failed poll, journal withdrawal and one measured pickup passed.");
}

// A response may cross a timer tick, or finish despite being cancelled.
// Hold the body open so this also covers the time spent reading JSON.
export async function checkSlowPoll(game, room, relay, advance) {
  window.__shipopsPreview = false;
  let now = Date.now()+1000, stale;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const p = {name:"Foundry",runs_on:"core",state:"active",power:"ON",stage:"Building",
    provider:"claude",harness:"claude",agents:4,agents_waiting:0,rate_limited:false,tokens:20};
  const board = (cursor,project,events=[]) => ({cursor,projects:[project],events});
  const stop = board("j.1",{...p,rate_limited:true,pressure:"empty"},
    [{id:"j.1",type:"tokens-empty",project:p.name}]);
  const calls = [];
  const refresh = await dashboard(()=>game,(since,signal)=>new Promise(resolve=>{
    calls.push({since,signal,resolve});
    if (calls.length===1) resolve(board("j.0",p));
  }),value=>{stale=value;});
  tick(15000);
  const n = room.nodes.get(p.name);
  assert.equal(n.crew.mode,"work");
  const slow = refresh();
  tick(15000);
  refresh();
  tick(1000);
  calls[1].resolve(stop);
  await slow;
  if (relay) {
    tick(3900);
    assert.equal(n.crew.mode,"work");
    tick(100);
  } else tick(4000);
  assert.equal(n.crew.mode,"stop","a 16-second poll lost a real shortage at the timer tick");
  assert.equal(calls.length,2);
  assert.equal(calls[1].since,"j.0");

  // Nothing answers the next request. Keep the board stale until a new
  // response arrives, then ignore the abandoned request finishing late.
  tick(10000);
  const hung = refresh();
  for (let i=0;i<2;i++) { tick(15000); await refresh(); }
  assert.ok(!stale && !game.stale && calls.length===3);
  tick(15000);
  const replacement = refresh();
  assert.ok(stale && game.stale && calls[2].signal.aborted);
  assert.deepEqual(calls.slice(2).map(c=>c.since),["j.1","j.1"]);
  calls[3].resolve(board("j.2",p,[{id:"j.2",type:"limit-cleared",project:p.name}]));
  await replacement;
  tick(4000);
  assert.ok(!game.stale && !stale && !n.crew.held);
  calls[2].resolve(stop);
  await hung;
  tick(4000);
  assert.ok(!n.crew.held,"a late response rewound the recovered crew");

  // A sleeping tab may receive the reply before its next timer callback.
  const expired = refresh();
  tick(45000);
  calls[4].resolve(stop);
  await expired;
  tick(4000);
  assert.ok(stale && game.stale && !n.crew.held);
  const next = refresh();
  assert.equal(calls[5].since,"j.2","an expired response moved the cursor");
  calls[5].resolve(board("j.3",p));
  await next;
  tick(4000);
  assert.ok(!game.stale && !stale);

  // Navigation must start immediately. The old request may finish while
  // its replacement is still loading and must not release the new slot.
  const old = refresh();
  const navigating = refresh(true);
  assert.ok(calls[6].signal.aborted);
  calls[6].resolve(stop);
  await old;
  tick(15000);
  refresh();
  assert.equal(calls.length,8);
  assert.ok(!calls[7].signal.aborted && !n.crew.held);
  calls[7].resolve(board("j.4",{...p,tokens:30}));
  await navigating;
  tick(4000);
  assert.equal(n.p.tokens,30);
  assert.ok(!n.crew.held && !game.stale);
  console.log("Slow poll, stale board, bounded retry, late body, navigation and recovery passed.");
}
