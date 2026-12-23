// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --frontline
import assert from "node:assert/strict";

// The line moves only for a week of finished checks, a skirmish lasts exactly
// as long as its merge conflict, and drones fly only on a token reading.
export function checkFrontline(T, game, room, zones, tv, relay, advance, {front:F, frontline:L, swarm:S, territory:M}) {
  let now = Date.now()+1000;
  Date.now = () => now;
  globalThis.__shipopsPreview = false;   // a real feed, which can stall
  const {frontline:line, swarm, world, life, squads} = room;
  assert.ok(line.ready && swarm.drones.length === S.DRONES,"missing models");
  const base = {runs_on:"core",state:"active",power:"ON",load:1,busyness:"light",ci:"passing",login:"ok"};
  let board = ["Alpha","Bravo","Coast","Delta","Eagle"].map(name => ({...base,name})), week;
  const send = () => game.update(board.map(p => ({...p,probe_at:now/1000})),[],week ? {ci_week:week} : {});
  let nearest = Infinity, polled = 0;
  function tick(ms = 50) {
    now += ms; polled += ms;
    advance(ms);
    if (polled > 10000) { polled = 0; send(); }
    for (const f of line.figures) {
      assert.ok(F.laneDistance(f.at.x,f.at.z) === 0,"a fighter left its lane");
      assert.ok(Math.abs(f.at.y-world.terrainAt(f.at.x,f.at.z)) < 1e-6,"a fighter floats");
      for (const o of line.figures) if (o !== f && o.row === f.row && o.side === f.side)
        nearest = Math.min(nearest,Math.hypot(o.at.x-f.at.x,o.at.z-f.at.z)/(f.side === "human" ? .3 : .8));
    }
    for (const row of line.rows) {
      const x = side => line.figures.filter(f => f.row === row && f.side === side).map(f => f.at.x);
      assert.ok(Math.min(...x("human")) - Math.max(...x("machine")) > 1.5,"the two sides walked through each other");
    }
  }
  const run = seconds => { for (let i=0;i<seconds*20;i++) tick(); };
  const poll = patch => { if (patch) board = patch; send(); polled = 0; tick(relay ? 4000 : 50); };
  const at = () => line.figures.flatMap(f => f.at.toArray());
  const patch = values => board.map(p => ({...p,prs_conflicted:values[p.name]}));

  // Every position on every line is clear of wrecks, roads, bases, plants and the march.
  const props = [[L.LAYOUT.works,0,1.3],[L.LAYOUT.mast,-.95,.36],[L.LAYOUT.scrap,0,1.3],[L.LAYOUT.spire,.9,.45],[0,0,1.3]];
  for (const row of line.rows) for (let step=0;step<F.STEPS;step++) for (const [dx,dz,r] of props) {
    const x = line.middle(row,step)+dx, z = row.z+dz;
    assert.ok(F.laneDistance(x-.4,z) === 0 && F.laneDistance(x+.4,z) === 0,"position outside its lane");
    for (const p of world.front) {
      const gap = Math.hypot(Math.max(0,Math.abs(p.x-x)-.4),Math.max(0,Math.abs(p.z-z)-r));
      assert.ok(gap > p.r,`${p.kind} inside a position`);
    }
    for (const [rx,rz,w,d] of world.chart.roads) assert.ok(Math.max(Math.abs(x-rx)-w/2,Math.abs(z-rz)-d/2) > r+1,"position on a road");
    for (const q of Object.values(zones)) assert.ok(Math.max(Math.abs(x-q.x)-q.w/2,Math.abs(z-q.z)-q.d/2) > 3,"position at a base");
    assert.ok(z+r < Math.min(...M.MARCH.map(p => p[1]))-3,"position on the machines' march");
  }
  const own = new Set(), spot = new T.Matrix4(), pos = new T.Vector3();
  line.g.traverse(o => own.add(o));
  globalThis.mounted.updateMatrixWorld(true);
  globalThis.mounted.traverse(o => {
    if (!o.isInstancedMesh || own.has(o) || o.name === "Squad") return;
    for (let i=0;i<o.count;i++) {
      o.getMatrixAt(i,spot); pos.setFromMatrixPosition(spot).applyMatrix4(o.matrixWorld);
      assert.ok(F.laneDistance(pos.x,pos.z) > 0,(o.name || "a plant")+" stands in a lane");
    }
  });

  // The trench and the cables stop at an old wreck instead of running through it.
  function ribbons() {
    let drawn = 0;
    line.g.traverse(o => {
      if (o.name !== "Line ribbon") return;
      const p = o.geometry.attributes.position;
      for (let i=0;i<p.count;i+=2) {
        const wide = p.getX(i+1)-p.getX(i), x = (p.getX(i)+p.getX(i+1))/2, z = p.getZ(i);
        if (wide < 1e-4) continue;
        drawn++;
        for (const w of world.front) assert.ok(Math.hypot(w.x-x,w.z-z) > w.r-.01,`the line runs through a ${w.kind}`);
      }
    });
    assert.ok(drawn > 90,`only ${drawn} pieces of the line are left`);
  }
  ribbons();

  // No reading: the line stays, unlit, and nobody moves or fires.
  poll(); const still = at(), turned = line.figures.map(f => f.t);
  run(20);
  assert.deepEqual(at(),still); assert.deepEqual(line.figures.map(f => f.t),turned);
  assert.ok(!line.lit && line.step === 2 && !line.shots && !line.focus);
  assert.ok(swarm.want === 0 && swarm.drones.every(d => d.k === 0));

  // The rule itself: more passes push west, and one result never makes it flap.
  assert.equal(L.lineFor({passed:9,failed:0}),4); assert.equal(L.lineFor({passed:0,failed:9}),0);
  assert.equal(L.lineFor({passed:5,failed:5}),2); assert.equal(L.lineFor({passed:0,failed:0}),null);
  for (const bad of [undefined,null,{},{passed:"9",failed:1},{passed:-1,failed:4}]) assert.equal(L.lineFor(bad,2),null);
  assert.equal(L.lineFor({passed:63,failed:37},2),2); assert.equal(L.lineFor({passed:66,failed:34},2),3);

  // A good week. One step at a time, slowly, with everybody walking.
  week = {passed:19,failed:1}; poll();
  assert.ok(line.lit && line.goal === 4);
  tick(); assert.ok(line.step === 3 && line.focus);
  run(20);
  assert.ok(line.rows.every(r => r.step === 3 && r.built === 1 && r.line === 3),"the first step never finished");
  assert.equal(line.step,3,"the line jumped two steps at once");
  run(35);
  assert.ok(line.rows.every(r => r.step === 4 && r.built === 1));
  ribbons();
  assert.equal(line.shots,0,"a quiet line fired");
  const west = at();
  week = undefined; poll(); run(5);
  assert.deepEqual(at(),west,"a missing reading moved the line"); assert.ok(!line.lit);

  // A bad week. Losing the reading halfway stops it at the next position.
  week = {passed:1,failed:19}; poll(); run(40);
  week = undefined; poll(); const kept = line.step; run(45);
  assert.ok(line.step === kept && kept > 0 && line.rows.every(r => r.step === kept && r.built === 1));
  ribbons();

  // Two conflicts, two skirmishes. They hold their fire until both sides are there.
  poll(patch({Alpha:1,Bravo:2,Coast:0}));
  assert.deepEqual(line.rows.map(r => r.contest).filter(Boolean).sort(),["Alpha","Bravo"]);
  assert.equal(line.shots,0); assert.ok(line.focus);
  run(12);
  const row = line.rows.find(r => r.contest === "Alpha"), gap = line.figures.filter(f => f.row === row).map(f => Math.abs(f.at.x-line.middle(row)));
  assert.ok(gap.every(d => d < 1.6) && row.stand === 1,"nobody contests the ground");
  assert.ok(line.shots > 10,"a skirmish without fire");
  const marks = [], c = new Proxy({arc:(x,y) => marks.push([x,y]),lineTo:(x,y) => marks.push([x,y])},{get:(o,k) => o[k] || (() => {})});
  const {scale,left,top} = world.chart.frame;
  line.chart(c,x => left+x*scale,z => top+z*scale);
  assert.equal(marks.length,10);
  for (const [x,y] of marks) assert.ok(x > 3 && x < 417 && y > 3 && y < 263,"front line off the minimap");
  // Unknown is not solved: they stay, but nobody fires.
  poll(patch({Bravo:2})); tick(); let shots = line.shots;
  run(1); assert.equal(row.contest,"Alpha");
  poll(patch({})); shots = line.shots; run(8);
  assert.ok(line.shots === shots && line.rows.filter(r => r.contest).length === 2,"an unknown state fired or ended a skirmish");
  // Solved, or gone from the board: both sides walk back.
  poll(patch({Alpha:0}).filter(p => p.name !== "Bravo")); run(12);
  assert.ok(line.rows.every(r => !r.contest && !r.stand) && line.shots === shots);
  assert.ok(line.figures.every(f => Math.abs(f.at.x-line.middle(f.row)) > 3));
  board.push({...base,name:"Bravo"});
  poll(patch({Alpha:1,Bravo:1,Coast:1,Delta:1,Eagle:1})); run(12);
  assert.equal(line.rows.filter(r => r.contest).length,4);
  // The line moves under a running skirmish, and nobody fires while it moves.
  week = {passed:19,failed:1}; poll(); tick();
  assert.equal(line.step,kept+1); run(6); shots = line.shots; run(1.5); assert.equal(line.shots,shots); run(20);
  assert.ok(line.shots > shots && nearest > 1,`fighters overlapped (${nearest.toFixed(2)})`);
  for (let i=0;i<20;i++) { now += 5000; advance(5000); }
  shots = line.shots; for (let i=0;i<60;i++) { now += 50; advance(50); }
  assert.ok(game.stale && line.shots === shots,"the line fired on a stalled feed");

  // The swarm follows the token rate over its own ground.
  week = undefined; poll(patch({}).map((p,i) => ({...p,tokens_per_minute:i ? undefined : 25000})));
  assert.equal(swarm.want,S.DRONES/2);
  let tight = Infinity, close = Infinity;
  const spread = () => { let d = Infinity; for (const a of swarm.drones) for (const b of swarm.drones) if (a !== b) d = Math.min(d,a.at.distanceTo(b.at)); return d; };
  for (let i=0;i<300;i++) { tick(); tight = Math.min(tight,spread()); }
  assert.equal(swarm.drones.filter(d => d.k === 1).length,S.DRONES/2);
  poll(board.map(p => ({...p,tokens_per_minute:90000})));
  for (let i=0;i<900;i++) {
    tick();
    if (i < 200) { tight = Math.min(tight,spread()); continue; }
    close = Math.min(close,spread());
    for (const {at:p} of swarm.drones) {
      assert.ok(Math.abs(p.x) < S.AIR.r && Math.abs(p.z) < S.AIR.r && p.y > S.AIR.y0 && p.y < S.AIR.y1,"a drone left its own airspace");
      assert.ok(M.TERRITORY.x+p.x < -44);
    }
  }
  assert.ok(close > .5,`drones collide in the swarm (${close.toFixed(2)})`);
  assert.ok(tight > .3,`drones collide on take-off (${tight.toFixed(2)})`);
  // The helicopter orbits bases at five units, so it stays east of this line.
  for (const q of Object.values(zones)) assert.ok(q.x-q.w/2-5.5 > M.TERRITORY.x+S.AIR.r+5,"swarm in helicopter airspace");
  poll(patch({}).map(({tokens_per_minute,...p}) => p)); run(9);
  assert.ok(swarm.want === 0 && swarm.drones.every(d => d.k === 0 && d.at.distanceTo(d.pad) < 1e-6),"drones fly without a reading");

  let triangles = 0;
  for (const g of [line.g,swarm.g]) g.traverse(m => { if (m.isMesh) triangles += (m.geometry.index?.count ?? m.geometry.attributes.position.count)/3*(m.count ?? 1); });
  if (tv) assert.ok(triangles < 24000,"front line over budget");
  console.log(`Front line, merge conflicts and drones follow their readings. ${Math.round(triangles)} triangles, drones ${close.toFixed(2)} apart, ${tight.toFixed(2)} on the climb.`);
}
