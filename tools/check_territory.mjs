// The machines' ground follows measured readings and clears every road and base.
import assert from "node:assert/strict";

export function checkTerritory(T, game, room, TERRITORY, zones, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  globalThis.__shipopsPreview = false;   // a real feed, which can stall
  const tick = ms => { now+=ms; advance(ms); };
  const {territory:site, raiders, world} = room;
  const part = name => site.g.getObjectByName(name);
  const lit = name => { let on; site.g.traverse(o => { if (o.material?.name === name) on = o.material.emissiveIntensity > .3; }); return on; };
  const heap = () => [0,1,2,3,4,5].filter(i => part("HeapLight_"+i).children.some(o => o.material.name === "Heap light" && o.material.emissiveIntensity > 1)).length;
  const pose = () => [part("FoundryArm").rotation.y, part("CortexRing").rotation.y, part("DrumA").rotation.z];
  const moved = () => { const a = pose(); for (let i=0;i<7;i++) tick(50); return pose().map((v,i) => v !== a[i]); };
  const base = {name:"Foundry",runs_on:"core",state:"active",power:"ON",load:1,busyness:"light",ci:"passing",login:"ok"};
  function poll(patch={}, events=[], more=[]) {
    game.update([{...base,...patch},...more].map(p => ({...p,probe_at:now/1000})),events);
    tick(relay ? 4000 : 50);
  }
  poll();
  assert.deepEqual(moved(),[false,false,false],"a quiet lab ran the machines' plant");
  assert.ok(!lit("Foundry light") && !lit("Cortex light") && !lit("Stripper light") && heap() === 0);
  assert.ok(!site.focus);

  poll({tokens_per_minute:9000});
  assert.deepEqual(moved(),[false,true,false]);
  assert.ok(lit("Cortex light"));

  // An old failure keeps the shredder turning. Only a new one starts a raid.
  poll({ci:"failing"});
  assert.deepEqual(moved(),[false,false,true]);
  assert.ok(lit("Stripper light") && !lit("Foundry light") && !site.focus);
  poll({ci:"failing"},[{type:"ci-fail",project:base.name}]);
  assert.ok(site.focus && heap() === 1,"a new raid had no opening shot");
  assert.deepEqual(moved(),[true,false,true]);

  // A login lost before the page opened lights nothing. This one was good first.
  const ok = {...base,name:"Harbour"}, cut = {...ok,login:"needs_login"};
  poll({ci:"failing"},[],[ok]);
  poll({load:9,busyness:"overloaded"},[],[cut]);
  assert.equal(heap(),2);
  assert.ok(lit("Foundry light"));

  // Everything stops with the feed and restarts only on a fresh reading.
  for (let i=0;i<20;i++) tick(5000);
  assert.ok(game.stale,"the feed never went stale");
  assert.deepEqual(moved(),[false,false,false],"the plant ran on a stalled feed");
  poll();
  for (let i=0;i<600 && raiders.length;i++) { tick(50); if (i%200 === 199) poll(); }
  poll();
  assert.ok(!raiders.length && !site.focus && heap() === 0);
  assert.deepEqual(moved(),[false,false,false]);

  // The model stays on its levelled pad, clear of every base.
  site.g.updateMatrixWorld(true);
  const box = new T.Box3();
  site.g.traverse(o => { if (o.isMesh) box.union(new T.Box3().setFromObject(o)); });
  const {x,z,w,d} = TERRITORY;
  assert.ok(box.min.x >= x-w/2-.1 && box.max.x <= x+w/2+.1 && box.min.z >= z-d/2-.1 && box.max.z <= z+d/2+.1,"plant leaves its pad");
  for (const q of Object.values(zones)) assert.ok(Math.abs(q.x-x) > (q.w+w)/2 || Math.abs(q.z-z) > (q.d+d)/2);
  for (let i=-w/2;i<=w/2;i+=1.5) for (let j=-d/2;j<=d/2;j+=1.16)
    assert.ok(Math.abs(world.heightAt(x+i,z+j)-world.heightAt(x,z)) < .06,"uneven pad");
  console.log("Machine territory follows threats, failed checks and measured token use.");
}
