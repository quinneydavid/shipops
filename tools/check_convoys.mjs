// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --convoys
import assert from "node:assert/strict";
import {checkPlacement} from "./check_placement.mjs";

export function checkConvoys(T, mounted, zones, room, game, step) {
  const {nodes, convoys, world} = room;
  const frames = count => { for(let i=0;i<count;i++) step(); };
  const projects = [
    {name:"alpha",tier:"artillery",runs_on:"core",commits_today:3},
    {name:"bravo",tier:"standard",runs_on:"edge"},
    {name:"charlie",tier:"scout",runs_on:"lab-docker"},
    {name:"delta",model:"unknown",runs_on:"core",stage:"Idea"},
    {name:"echo",runs_on:"core"},
  ].map(p => ({state:"active",stage:"Building",percent:60,busyness:"idle",agents:8,...p}));
  const {core,edge,yard,lab} = convoys.lanes;
  const event = (type,project,amount) => ({type,project,amount});
  const stocks = key => nodes.get(key).stores;
  game.update(projects);
  frames(120);
  assert.equal(stocks("alpha").cases.count,3);
  assert.equal(stocks("delta").cases.count,0);
  assert.equal(stocks("delta").kind,null);
  assert.equal(stocks("alpha").kind,"tank");
  assert.equal(stocks("bravo").kind,"apc");
  assert.equal(stocks("charlie").kind,"jeep-gun");
  assert.ok(convoys.picks.every(g => !g.visible));
  checkPlacement(T,mounted,zones,room);
  projects[0].commits_today = 6;
  game.update(projects,[event("commit","alpha",3),event("commit","bravo",2),
    event("commit","delta"),event("pr","missing"),event("pr","echo",0)]);
  frames(120);
  assert.ok(convoys.picks.every(g => !g.visible));
  assert.equal(stocks("alpha").cases.count,6);
  assert.equal(stocks("bravo").cases.count,2);
  assert.equal(stocks("delta").cases.count,0);
  game.update(projects,projects.map(p => event("pr",p.name)));
  frames(6);
  assert.equal(core.current.kind,"tank");
  assert.equal(edge.current.kind,"apc");
  assert.equal(lab.current.kind,"jeep-gun");
  assert.equal(yard.current.kind,null);
  assert.equal(yard.current.escort.root.getObjectByName("Gun").visible,false);
  assert.equal(core.queue.length,1);
  assert.equal(room.units.length,0);
  const swept = new T.Box3(), v = new T.Vector3();
  function box(root) {
    swept.makeEmpty();
    root.traverseVisible(o => {
      if (o.isMesh) swept.union(new T.Box3().setFromObject(o,true));
    });
    return swept;
  }
  const arrived = new Set();
  for (let k=0;k<1300;k++) {
    step();
    if (k%12) continue;
    for (const [key,lane] of Object.entries(convoys.lanes)) {
      if (!lane.group.visible) continue;
      const gate = world.gates[key], zone = zones[key];
      const front = zone.z+Math.sign(gate.z-zone.z)*zone.d/2;
      lane.group.updateMatrixWorld(true);
      const {escort,carrier,n} = lane.current;
      const lead = box(escort.root).clone(), trail = box(carrier.root);
      assert.ok(!lead.intersectsBox(trail), "column overlap");
      for (const bounds of [lead,trail]) {
        assert.ok(bounds.min.x > gate.x+.75 && bounds.max.x < gate.x+1.55, key + " lift lane");
        assert.ok(bounds.min.z > zone.z-zone.d/2+.79 && bounds.max.z < zone.z+zone.d/2-.79, key + " end clearance");
      }
      if (Math.abs(front-escort.root.getWorldPosition(v).z) < 1.95) arrived.add(n.p.name);
    }
    if (k===480) {
      assert.ok(core.group.visible && !core.signal.visible);
      game.update(projects,[event("ci-pass","alpha"),event("merge","bravo")]);
      frames(4);
      assert.equal(core.current.status,"ci-pass");
      assert.equal(edge.current.status,"merge");
      assert.equal(yard.current.status,null);
    }
  }
  assert.deepEqual([...arrived].sort(),["alpha","bravo","charlie","delta"]);
  assert.equal(core.current.n.p.name,"echo");
  assert.equal(core.current.status,null);
  assert.equal(core.queue.length,0);
  projects[0].commits_today=0;
  delete projects[0].tier;
  game.update(projects);
  frames(120);
  assert.equal(stocks("alpha").cases.count,0);
  assert.equal(stocks("alpha").kind,null);
  game.update([]);
  assert.ok(convoys.picks.every(g => !g.visible));
  assert.ok(!core.current && !core.queue.length);
  console.log("Case counts, tier assignments, four-zone convoy clearance, CI, merge and retirement passed.");
}
