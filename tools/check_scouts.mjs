// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --scouts
import assert from "node:assert/strict";

// A newly lost login brings one scout, which the guards see off at the gate.
// Then only the board at the base says so, exactly while the login is lost.
export function checkScouts(game, room, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  globalThis.__shipopsPreview = false;   // a real feed, which can stall
  const tick = ms => { now += ms; advance(ms); };
  const {scouts, raiders, nodes, world, radio, assaults} = room;
  const well = {name:"Foundry",runs_on:"core",state:"active",power:"ON",stage:"Building",load:1,busyness:"light",ci:"passing",login:"ok",provider:"claude"};
  const lost = p => ({...p,login:"needs_login"}), zones = ["core","edge","none","vm-only"];
  const ten = Array.from({length:10},(_,i) => ({...well,name:"Base"+i,runs_on:zones[i%4]}));
  const cut = ten.map(lost);
  let list = [], stamp = {};
  const send = next => { list = next; game.update(list.map(p => ({...p,probe_at:now/1000,...stamp})),[]); };
  const poll = (next = list) => { send(next); tick(relay ? 4000 : 50); };
  const seen = new Set();
  let spoken = [], visits = [];
  room.sound.speak = (line,who) => spoken.push([who,line]);
  const watch = () => { for (const r of raiders) seen.add(r); };
  function until(done, limit = 2400) {
    for (let i=0;i<limit;i++) {
      watch();
      if (done()) return true;
      if (i%200 === 199) poll(); else tick(50);
    }
    return !!done();
  }
  const settle = n => until(() => false,n);
  // Every board drawn, matched to its base by position.
  const M = scouts.boards.instanceMatrix.array;
  const signs = () => {
    assert.equal(scouts.boards.count,scouts.signs.length);
    assert.equal(scouts.posts.count,scouts.boards.count);
    assert.equal(scouts.boards.visible,scouts.boards.count > 0);
    return Array.from({length:scouts.boards.count},(_,i) => [...nodes.values()].reduce((a,b) => {
      const d = n => Math.hypot(n.g.position.x-M[i*16+12],n.g.position.z-M[i*16+14]);
      return d(a) < d(b) ? a : b; }).p.name).sort();
  };
  const quiet = () => !raiders.length && [...nodes.values()].every(n => !n.mech);

  // Ten logins are already lost when the page opens. Ten boards, no machine.
  poll(cut);
  assert.deepEqual(signs(),cut.map(p => p.name).sort());
  settle(1800);
  assert.ok(!seen.size && quiet(),"an old loss brought a scout");
  // The login check goes missing and comes back lost. That is no new loss.
  const blank = ten.map(({login,...p}) => p);
  poll(blank);
  assert.deepEqual(signs(),[],"a board without a reading");
  poll(cut); settle(400);
  assert.ok(!seen.size,"a missing check became a new loss");
  assert.equal(signs().length,10);
  // So does a feed that stalls, and the board goes when its own reading expires.
  poll(ten); settle(20);
  assert.deepEqual(signs(),[]);
  stamp = {login_valid_until:now/1000+70}; poll(cut.slice(0,1).concat(ten.slice(1)));
  for (let i=0;i<13;i++) tick(5000);
  assert.ok(game.stale && signs().length === 1);
  tick(9000);
  assert.deepEqual(signs(),[],"a stalled board outlived its reading");
  stamp = {};
  poll([well]); assert.ok(until(quiet)); seen.clear();
  for (let i=0;i<12;i++) tick(5000);
  assert.ok(game.stale);
  poll([lost(well)]); settle(600);
  assert.ok(!seen.size && signs().length === 1,"a reconnect brought a scout");

  // A new loss. Listen for the call and count the shots.
  poll([well]); settle(20);
  assert.deepEqual(signs(),[]);
  const arrive = radio.arrive;
  radio.arrive = v => { assert.ok(v.there(),"announced too early"); assert.deepEqual(spoken.at(-1),["ROOK","Contact at the gate, Core Base. Guards, open fire."],"the machine spoke first"); visits.push(v); };
  poll([lost(well)]);
  assert.deepEqual(signs(),[well.name]);
  const start = now;
  assert.ok(until(() => raiders.length,400),"no scout");
  const scout = raiders[0], n = nodes.get(well.name), {hp} = scout, gate = world.gates.core;
  assert.ok(scout.why === "login" && !scout.pc);
  assert.ok(until(() => scout.arrived || (assert.ok(scout.hp === hp && !n.mech && !visits.length,"seen too early"),false)),"it never came");
  assert.ok(Math.hypot(scout.r.position.x-gate.x,scout.r.position.z-gate.z) < 3,"it walked past the gate");
  assert.ok(until(() => n.mech,20),"no guard came out");
  assert.ok(until(() => visits.length,400),"no call from the field desk");
  assert.ok(until(() => scout.hp < hp,400),"nobody fired");
  assert.ok(until(() => !raiders.length),"it stayed");
  const visit = (now-start)/1000;
  assert.ok(visit < 90,`the visit took ${visit.toFixed(0)} s`);
  assert.equal(visits.length,1);
  assert.deepEqual([visits[0].name,visits[0].why,visits[0].there()],[well.name,"login",false]);
  assert.ok(until(quiet,600),"the guard stayed out");
  settle(2400);
  assert.ok(seen.size === 1 && quiet(),"more than one scout for one loss");
  assert.deepEqual(signs(),[well.name],"the board went while the login was lost");
  radio.arrive = arrive;

  // Another kind of lost is still the same loss. A good login takes the board
  // down, and losing it again is news.
  poll([{...well,login:"wrong_auth"}]); settle(300);
  assert.ok(seen.size === 1 && signs().length === 1);
  poll([{...well,login:"renew_soon"}]);
  assert.deepEqual(signs(),[]);
  poll([lost(well)]);
  assert.ok(until(() => raiders[0] && !raiders[0].rise,3000) && signs().length === 1);   // a recovery truck may still have to leave
  settle(60);
  // It comes back good while the scout is on its way.
  poll([well]);
  assert.ok(raiders[0].withdrawing && !signs().length);
  assert.ok(until(quiet)); settle(400);
  assert.equal(seen.size,2);

  // Out of reach of every guard it is driven off in the end.
  poll([lost(well)]);
  assert.ok(until(() => raiders[0]?.arrived));
  const tough = raiders[0];
  tough.hp = Infinity;
  assert.ok(until(() => tough.withdrawing,400) && until(quiet),"a scout that nobody hit stayed");
  settle(400);
  assert.equal(seen.size,3);

  // A failed check goes first. The scout turns back and does not return.
  poll([well]); settle(20); poll([lost(well)]);
  assert.ok(until(() => raiders[0] && !raiders[0].march && !raiders[0].rise));
  const early = raiders[0], other = {...well,name:"Harbour"};
  assert.ok(!early.arrived);
  poll([lost(well),other]);
  assert.ok(!early.withdrawing);
  const failing = {...other,ci:"failing"};
  list = [lost(well),failing];
  game.update(list.map(p => ({...p,probe_at:now/1000})),[{type:"ci-fail",project:other.name,id:"scouts-ci"}]);
  tick(relay ? 4000 : 50);
  assert.ok(early.withdrawing && !early.arrived,"a raid waited for a scout");
  assert.ok(until(() => raiders.some(r => r.why === "ci")));
  assert.ok(until(quiet)); settle(400);
  assert.equal([...seen].filter(r => r.why === "login").length,4,"the scout came back");

  // An offline base draws no scout, and neither does its return.
  poll([well]); settle(20); poll([{...lost(well),power:"OFF"}]); settle(300);
  poll([lost(well)]); settle(400);
  assert.equal([...seen].filter(r => r.why === "login").length,4,"a parked base drew a scout");
  // Ten at once: one each at most, one at a time at each gate.
  poll(ten); settle(20); seen.clear(); poll(cut);
  assert.ok(until(() => {
    for (const zone of ["core","edge","yard","lab"]) assert.ok(raiders.filter(r => r.n.zone === zone).length < 2);
    return quiet() && [...nodes.values()].every(b => !b.scout);
  },6000),"the queue never cleared");
  const names = [...seen].map(r => r.n.p.name);
  assert.equal(new Set(names).size,names.length);
  assert.ok(names.length >= 4 && [...seen].every(r => r.why === "login"),"scouts: "+names);
  assert.equal(signs().length,10);
  assert.ok(!assaults.count);
  console.log(`One scout for each new login loss, gone in ${visit.toFixed(0)} s. Boards follow the reading. Ten at once: ${names.length} scouts.`);
}
