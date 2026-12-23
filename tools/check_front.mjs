// The old front line keeps clear of everything that moves. It smokes only under a real threat.
import assert from "node:assert/strict";

export function checkFront(T, game, room, zones, relay, advance) {
  let now = Date.now()+1000;
  Date.now = () => now;
  globalThis.__shipopsPreview = false;   // a real feed, which can stall
  const {front, raiders, world} = room, base = {name:"Line",runs_on:"core",state:"active",power:"ON",load:1,busyness:"light",ci:"passing",login:"ok"};
  const field = front.layout.filter(p => !p.kind.startsWith("Ruin"));
  let nearest = Infinity;
  const tick = ms => {
    now+=ms; advance(ms);
    for (const a of raiders) for (const p of field) nearest = Math.min(nearest, Math.hypot(a.r.position.x-p.x,a.r.position.z-p.z)-p.r);
  };
  // One base in each zone, so every approach gets walked.
  const poll = (patch={},events=[]) => { game.update(["core","edge","lab-docker"].map(runs_on => ({...base,...patch,name:"Line "+runs_on,runs_on,probe_at:now/1000})),events); tick(relay ? 4000 : 50); };
  const smoking = () => front.smoke.some(m => m.s.visible && m.s.material.opacity > .35 && m.s.material.color.getHSL({}).l > .1);

  assert.ok(field.length > 80 && new Set(front.layout.map(p => p.kind)).size === 11,"missing battlefield props");
  for (const p of field) {
    for (const q of Object.values(zones)) assert.ok(Math.abs(p.x-q.x) > q.w/2 || Math.abs(p.z-q.z) > q.d/2,p.kind+" inside a base");
    for (const [x,z,w,d] of world.chart.roads)
      assert.ok(Math.max(Math.abs(p.x-x)-w/2,Math.abs(p.z-z)-d/2) > p.r,p.kind+" on a road");
    for (const track of world.chart.tracks) for (let i=1;i<track.length;i++) {
      const [a,b] = [track[i-1],track[i]], [dx,dz] = [b[0]-a[0],b[1]-a[1]];
      const t = Math.min(1,Math.max(0,((p.x-a[0])*dx+(p.z-a[1])*dz)/(dx*dx+dz*dz)));
      assert.ok(Math.hypot(p.x-a[0]-t*dx,p.z-a[1]-t*dz) > p.r+.9,p.kind+" on the track");
    }
    for (const o of field) assert.ok(o === p || Math.hypot(o.x-p.x,o.z-p.z) >= o.r+p.r,"overlapping "+p.kind+" and "+o.kind);
  }
  poll(); for (let i=0;i<40;i++) tick(50);
  assert.ok(!smoking() && !front.flashes.some(f => f.s.visible),"the front burned in a quiet lab");
  poll({load:9,busyness:"overloaded"});
  let fired = false, burned = false;
  for (let i=0;i<900;i++) { tick(50); burned ||= smoking(); fired ||= front.flashes.some(f => f.s.visible); if (i%200 === 199) poll({load:9,busyness:"overloaded"}); }
  assert.ok(burned && fired,"a real threat left the front quiet");
  assert.ok(raiders.length || nearest < Infinity,"no raider crossed the map");
  assert.ok(nearest > .1,`a raider walked through a wreck (${nearest.toFixed(2)})`);
  for (let i=0;i<20;i++) tick(5000);
  assert.ok(game.stale && !smoking() && !front.flashes.some(f => f.s.visible),"the front burned on a stalled feed");
  console.log(`Front line clear: ${field.length} props, nearest raider ${nearest.toFixed(2)}.`);
}
