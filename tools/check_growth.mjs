// More projects open more bases. No building shrinks, and every new base joins the road.
import assert from "node:assert/strict";

export async function checkGrowth(T, mods, start, el, advance, relay) {
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const poll = (game,list,events) => {
    game.update(list.map(p => ({...p,probe_at:now/1000})),events);
    tick(relay ? 4050 : 50);
  };
  const zones = mods.get("war/js/war3d.js").namespace.ZONES;
  const {BASE_SCALE, FORWARD_CAPACITY} = mods.get("war/js/bases.js").namespace;
  const where = ["core","edge",null,"lab-docker"];
  const list = n => Array.from({length:n},(_,i) => ({name:"p"+i,runs_on:where[i%4],stage:"Live",state:"active",power:"ON",
    busyness:"light",load:1,login:"ok",ci:"passing",tokens:1000,probe_at:Date.now()/1000}));
  globalThis.__shipopsPreview = true;
  for (const [count, forward] of [[25,1],[45,2],[80,4]]) {
    const projects = list(count), game = await start(el(),projects), room = globalThis.__warRoom;
    const extra = Object.keys(zones).filter(key => zones[key].forward);
    assert.equal(extra.length,forward,count+" projects");
    poll(game,projects);
    const nodes = [...room.nodes.values()], held = {};
    assert.equal(nodes.length,count);
    for (const n of nodes) {
      held[n.zone] = (held[n.zone]||0)+1;
      assert.ok(Math.abs(n.lot.scale-BASE_SCALE) < .011,`${n.p.name} in ${n.zone} drawn at ${n.lot.scale} of ${count}`);
    }
    for (const key of extra) assert.ok(held[key] && held[key] <= FORWARD_CAPACITY,key+" holds "+held[key]);
    // Zones never touch, and each gate has a way to every other gate.
    const keys = Object.keys(zones);
    for (const a of keys) for (const b of keys) {
      if (a === b) continue;
      const p = zones[a], q = zones[b];
      assert.ok(Math.abs(p.x-q.x) >= (p.w+q.w)/2+1.2 || Math.abs(p.z-q.z) >= (p.d+q.d)/2+1.2,a+" touches "+b);
      const path = room.world.route(room.world.gates[a],room.world.gates[b]);
      assert.ok(path.length >= 6 && path.every(v => [v.x,v.y,v.z].every(Number.isFinite)));
      assert.ok(path.at(-1).distanceTo(room.world.gates[b]) < .01);
    }
    const {scale,left,top} = room.world.chart.frame;
    for (const q of Object.values(zones)) assert.ok(left+scale*(q.x-q.w/2) >= 0 && left+scale*(q.x+q.w/2) <= 420 &&
      top+scale*(q.z-q.d/2) >= 0 && top+scale*(q.z+q.d/2) <= 266,"base off the minimap");
    // Seats survive a new reading in another order, and one retirement moves nobody.
    const seat = () => new Map([...room.nodes.values()].map(n => [n.p.name,n.zone]));
    const before = seat();
    poll(game,[...projects].reverse());
    assert.deepEqual([...seat()].sort(),[...before].sort());
    poll(game,projects.slice(1));
    for (const [name,zone] of seat()) assert.equal(zone,before.get(name));
    assert.ok(!game.outgrown(projects) && (forward === 4 || game.outgrown(list(count+40))));
    if (count === 25) {
      // A Bison from the furthest base holds patrols beyond its own gate, then gets home.
      const n = [...room.nodes.values()].find(n => zones[n.zone].forward), bays = room.harvesters;
      poll(game,projects.slice(1),[{type:"harvest",project:n.p.name,amount:1,id:"growth"}]);
      let out = false, near = Infinity;
      for (let i=0;i<9000 && !(out && !bays.active);i++) {
        if (i % 300 === 299) poll(game,projects.slice(1));
        tick(50);
        const rig = bays.active?.m?.g;
        if (!rig || Math.abs(rig.position.x-zones[n.zone].x) < 1 && Math.abs(rig.position.z+2) > 2.4) continue;
        out = true;
        for (const car of room.cars) near = Math.min(near,car.g.position.distanceTo(rig.position));
      }
      assert.ok(out && !bays.active,`the Bison never finished its trip (${out}, ${bays.active?.leg}, ${bays.trip(n.p.name)?.leg}, stale ${game.stale})`);
      assert.ok(near > 2,`patrol came within ${near.toFixed(2)} of the Bison`);
    }
    game.leave();
  }
  console.log("One building size at 25, 45 and 80 projects.");
}
