// Exercise the live allocator with repeated retirements and more projects
// than the original map could hold. No Three.js or browser required.
import assert from "node:assert/strict";
import { allocateLots, LOT } from "../shipops/web/static/js/lots.js";

export function checkLots(zones, gates) {
  for (const [key, zone] of Object.entries(zones)) {
    const gate = gates[key].x;
    let plan;
    function simulate(names) {
      // Match the live plan, including the service plots on sparse bases.
      plan = allocateLots(zone, gate, names, plan, 3);
      const { holders, lots } = plan;
      assert.deepEqual(holders.filter(Boolean).sort(), [...names].sort());
      assert.ok(lots.length >= Math.max(holders.length, 3), key);
      for (let i=0; i<lots.length; i++) {
        const {x,z,scale} = lots[i], half = LOT.width*scale/2;
        assert.ok(Number.isFinite(scale) && scale > 0);
        assert.ok(Math.abs(x-zone.x)+half <= zone.w/2-LOT.inset+1e-6);
        assert.ok(Math.abs(x-gate)-half >= LOT.lane-1e-6);
        assert.ok(z-LOT.rear*scale >= zone.z-zone.d/2+LOT.inset-1e-6);
        assert.ok(z+(LOT.depth-LOT.rear)*scale <= zone.z+zone.d/2-LOT.inset+1e-6);
        for (let j=0; j<i; j++)
          assert.ok(Math.abs(x-lots[j].x) >= half*2-1e-6 || Math.abs(z-lots[j].z) >= LOT.depth*scale-1e-6);
      }
    }
    simulate(["alpha","beta","gamma"]);
    const first = plan.lots;
    for (let n=0;n<50;n++) {
      simulate(["gamma","alpha"]);
      simulate(["new"+n,"alpha","gamma"]);
      assert.equal(plan.lots,first);
      assert.deepEqual(plan.holders,["alpha","new"+n,"gamma"]);
    }
    simulate([]);
    for (let n=1;n<=64;n++) simulate(Array.from({length:n},(_,i)=>"p"+i));
  }
}
