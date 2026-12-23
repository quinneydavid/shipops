// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --officers (or --damage)
import assert from "node:assert/strict";

const site = {stage:"Deployed",percent:95,power:"ON",state:"active",busyness:"idle",login:"ok",agents:4,agents_waiting:0};
function stage(game, relay, advance) {
  let now = Date.now() + 1000, roster = [], last = now;
  Date.now = () => now;
  const each = [];
  function step(ms = 50) {
    if (now - last > 9000) { last = now; game.update(roster); }
    now += ms;
    advance(ms);
    for (const test of each) test();
  }
  function poll(projects, events = []) {
    roster = projects; last = now;
    game.update(roster, events);
    step();
    // The relay shows a reading four seconds after it arrives.
    if (relay) for (let i=0;i<81;i++) step();
  }
  function run(seconds) { for (let i=0;i<seconds*20;i++) step(); }
  function until(test, reason, seconds = 60) {
    for (let i=0;i<seconds*20;i++) { if (test()) return i/20; step(); }
    assert.fail(reason);
  }
  return {poll,run,until,step,each};
}
const count = (scene, name) => scene.children.filter(o => o.name === name && o.visible).length;

// Solid parts of a base near a walking figure, sampled from the triangles.
function solids(T, n) {
  n.g.updateWorldMatrix(true,true);
  const inverse = n.g.matrixWorld.clone().invert(), points = [], v = [0,1,2].map(() => new T.Vector3());
  const visit = o => {
    if (!o.visible) return;
    if (o.isMesh && o.geometry.attributes.position) {
      const {position} = o.geometry.attributes, index = o.geometry.index, matrix = inverse.clone().multiply(o.matrixWorld);
      for (let i=0;i<(index || position).count;i+=3) {
        v.forEach((p,k) => p.fromBufferAttribute(position,index ? index.getX(i+k) : i+k).applyMatrix4(matrix));
        for (let a=0;a<=8;a++) for (let b=0;b<=8-a;b++) {
          const c = 8-a-b, at = k => (v[0][k]*a+v[1][k]*b+v[2][k]*c)/8;
          if (at("y") > .16 && at("y") < .66) points.push([at("x"),at("z")]);
        }
      }
    }
    o.children.forEach(visit);
  };
  for (const part of [n.body,n.site.group,n.crew.consoles,n.stores?.group,n.flag.group,n.packager?.group]) if (part) visit(part);
  return points;
}
// The gap between a walking figure and the nearest drone part at body height.
function droneGap(T, n, f) {
  let gap = Infinity;
  const inverse = n.g.matrixWorld.clone().invert(), v = new T.Vector3(), matrix = new T.Matrix4();
  for (const w of n.workers.children) {
    if (!w.userData.drone || Math.hypot(w.position.x-f.x,w.position.z-f.z) > 1) continue;
    w.updateWorldMatrix(true,true);
    w.traverseVisible(o => {
      if (!o.isMesh) return;
      matrix.multiplyMatrices(inverse,o.matrixWorld);
      const {position} = o.geometry.attributes;
      for (let i=0;i<position.count;i+=3) {
        v.fromBufferAttribute(position,i);
        if (o.isSkinnedMesh) o.applyBoneTransform(i,v);
        v.applyMatrix4(matrix);
        if (v.y < .78) gap = Math.min(gap,Math.hypot(v.x-f.x,v.z-f.z));
      }
    });
  }
  return gap;
}
const touches = (points, f, radius) => points.some(([x,z]) => Math.hypot(x-f.x,z-f.z) < radius);

// On the apron, and not between the posts of the door itself.
const clearOfDoor = (doors, f) => f.z > 1.03 && (f.z > 1.14 || Math.abs(f.x-doors.exit(f.n).x) > .15);

export function checkOfficers(T, game, room, scene, relay, advance) {
  const {officers,nodes,squads,doors} = room, {posts,figures} = officers;
  const outside = f => clearOfDoor(doors,f);
  const {poll,run,until,each} = stage(game,relay,advance);
  room.speed(1);
  const rows = (core, extra = {}) => [{...site,name:"Core",runs_on:"core",building:"command",prs_waiting:0,needs_count:0,...core},
    {...site,name:"Edge",runs_on:"edge",building:"garage",...extra},{...site,name:"Frame",runs_on:"core",stage:"Building",percent:30,building:"factory"}];
  const post = name => posts.get(name), man = name => post(name)?.man;

  // The page opens during an old question. The officer is already waiting.
  poll(rows({needs_count:1}));
  assert.equal(post("Core").state,"wait");
  assert.equal(post("Core").placed,1);
  assert.equal(figures.length,1);
  assert.equal(officers.focus,null,"an old question took the camera");
  const {x,z} = man("Core");
  run(12);
  assert.deepEqual([man("Core").x,man("Core").z],[x,z],"the officer left without an answer");
  // A lost reading is no answer. The lamp stops and the officer stays.
  poll(rows({needs_count:undefined}));
  run(8);
  assert.equal(post("Core").state,"wait");
  assert.equal(post("Core").open,false);
  assert.equal(man("Core").clip,"idle");

  // Answered: salute, collect the case, walk in, gone.
  const seen = new Set();
  each.push(() => { if (man("Core")) seen.add(man("Core").clip); });
  poll(rows({}));
  until(() => !man("Core"),"the officer never went back in",30);
  for (const clip of ["salute","set","walk"]) assert.ok(seen.has(clip),clip);
  assert.equal(post("Core").placed,0,"a case stayed behind");
  run(10);
  assert.equal(figures.length,0,"somebody moved without a question");

  // A new question. Follow the whole walk and test it against the base.
  const clear = new Map(["Core","Edge","Frame"].map(name => [name,solids(T,nodes.get(name))]));
  let walked = 0;
  each.push(() => {
    for (const f of figures) {
      const people = [...nodes.get(f.n.p.name).workers.children.map(w => ({x:w.position.x,z:w.position.z,r:.17})),
        ...squads.figures.filter(s => s.n === f.n).map(s => ({...f.n.g.worldToLocal(s.at.clone()),r:.1}))];
      if (outside(f)) {
        walked++;
        assert.ok(!touches(clear.get(f.n.p.name),f,.085),`officer clipped ${f.n.p.name} at ${f.x.toFixed(2)},${f.z.toFixed(2)}`);
        for (const p of people) assert.ok(Math.hypot(p.x-f.x,p.z-f.z) > p.r+.08,"officer walked into somebody");
        if (walked % 3 === 0) {
          const gap = droneGap(T,f.n,f);
          assert.ok(gap > .1,`officer met a drone at ${f.x.toFixed(2)},${f.z.toFixed(2)}: ${gap.toFixed(2)}`);
        }
      }
    }
  });
  const waiting = rows({prs_waiting:1},{agents_waiting:1});
  waiting[2].agents_waiting = 1;
  poll(waiting);
  assert.ok(officers.focus,"a new question had no shot");
  until(() => ["Core","Edge","Frame"].every(name => post(name).state === "wait"),"nobody reached the table");
  assert.ok(walked > 100);
  assert.ok([...posts.values()].every(p => p.placed === 1));
  // Counters can overlap, so two sources are still one case. A second item is another trip.
  poll(rows({prs_waiting:1,needs_count:1}));
  run(2);
  assert.equal(post("Core").placed,1);
  assert.equal(post("Core").state,"wait");
  poll(rows({prs_waiting:1,needs_count:2}));
  until(() => post("Core").placed === 2,"the second case never came");
  poll(rows({needs_count:1}));
  until(() => post("Core").placed === 1 && post("Core").state === "wait","one answer did not remove one case");
  until(() => !man("Edge") && !man("Frame"),"a settled base kept its officer");

  // Agents stop waiting when their base is switched off.
  poll(rows({needs_count:1},{agents_waiting:2}));
  until(() => post("Edge").placed === 2,"no case for the agents");
  poll(rows({needs_count:1},{agents:undefined,agents_waiting:undefined,power:"OFF"}));
  until(() => !man("Edge"),"an officer waited at a dark base");

  // Answered while the officer is still on the way: turn round.
  poll(rows({needs_count:1},{prs_waiting:1}));
  until(() => man("Edge")?.path.length === 3,"no second walk");
  poll(rows({needs_count:1},{prs_waiting:0}));
  until(() => !man("Edge"),"the officer did not turn back",20);
  assert.equal(post("Edge").placed,0);

  // The table stands clear of the parking row, posts and the crew.
  const box = new T.Box3(), m = new T.Matrix4(), g = nodes.get("Core").g;
  for (const mesh of scene.children.filter(o => o.name === "Command table" && o.count > 2)) {
    mesh.geometry.computeBoundingBox();
    mesh.getMatrixAt(0,m);
    box.union(mesh.geometry.boundingBox.clone().applyMatrix4(m));
  }
  const near = g.worldToLocal(box.min.clone()), far = g.worldToLocal(box.max.clone());
  assert.ok(near.x > -3.8 && far.x < -2.2 && near.z > 2.15 && far.z < 2.98,"table out of its place " + near.z + " " + far.z);
  assert.ok(count(scene,"Staff officer") <= 14 && count(scene,"Command table") === 3);

  // A base that goes away takes its officer along.
  poll(rows({needs_count:1}).slice(1));
  assert.equal(figures.length,0);
  assert.equal(posts.size,2);
  console.log("Officers waited, walked clear routes, and left only for measured answers.");
}

export function checkDamage(T, game, room, scene, relay, advance) {
  const {damage,nodes,world,raiders,doors} = room, {sites,figures} = damage;
  const outside = f => clearOfDoor(doors,f);
  const {poll,run,until,each} = stage(game,relay,advance);
  room.speed(1);
  const kinds = ["command","vault","garage","dome","factory"];
  const rows = extra => kinds.map((building,i) => ({...site,name:"P"+i,building,runs_on:i < 3 ? "core" : "edge",...extra}));
  const good = {ci:"passing",pipeline:{live:"passed"}}, bad = {ci:"failing",pipeline:{live:"failed"}};
  const marks = name => sites.get(name).marks;
  const total = () => [...sites.values()].reduce((sum,s) => sum + Object.keys(s.marks).length,0);
  const scar = zone => { let on = false; world.defences[zone].fault && scene.traverse(o => { if (o.name === "Damage" && o.parent?.name === "WallRail" && o.visible && o.parent.parent.visible) on = true; }); return on; };

  // Building sites come first. Measuring their frames once put every later
  // hole of that design in the middle of the finished hall.
  poll(rows({...bad,busyness:"overloaded",stage:"Building",percent:30}).map(p => ({...p,name:"Site"+p.name})));
  run(.5);

  // Old failures are on the wall as soon as the page opens. Nobody repairs them.
  poll(rows({...bad,busyness:"overloaded"}));
  assert.equal(total(),15);
  assert.ok([...sites.values()].every(s => Object.values(s.marks).every(m => m.burning && m.left === 1)));
  run(.2);
  assert.ok(scar("core"),"the gate hides an old failure");
  assert.equal(count(scene,"Damage"),5);
  // Every hole lies on an outer wall of its own hall, off the ground.
  const at = new T.Vector3(), matrix = new T.Matrix4();
  for (const mesh of scene.children.filter(o => o.name === "Damage" && o.visible)) {
    assert.equal(mesh.count,15);
    const places = Array.from({length:15},(_,i) => { mesh.getMatrixAt(i,matrix); return at.setFromMatrixPosition(matrix).clone(); });
    for (const n of nodes.values()) {
      const s = n.g.scale.x*n.body.scale.x;
      const near = places.map(p => p.clone().sub(n.g.position).divideScalar(s)).filter(p => Math.abs(p.x) < 13 && Math.abs(p.z) < 16);
      assert.equal(near.length,3,n.p.name);
      if (near.some(p => p.y < 1)) continue;             // scorch and loose plates
      assert.equal(near.filter(p => p.z+.44/n.body.scale.x > 3.6).length,2,"front hole inside "+n.role.model);
      assert.equal(near.filter(p => p.x > 6.3).length,1,"side hole inside "+n.role.model);
    }
  }
  poll(rows(bad));
  assert.equal(total(),15,"a repeated reading changed the damage");

  // An expired reading keeps the hole and puts out the fire.
  poll(rows({}));
  run(20);
  assert.ok(kinds.every((_,i) => marks("P"+i).ci && marks("P"+i).live),"a lost reading repaired a wall");
  assert.ok([...sites.values()].every(s => !s.marks.ci.burning && !s.marks.live.burning));
  assert.equal(raiders.length,0);

  // Recovery: engineers walk clear routes, close every hole and leave.
  const clear = new Map(rows({}).map(p => [p.name,solids(T,nodes.get(p.name))]));
  const worked = new Set();
  each.push(() => {
    for (const f of figures) {
      if (f.clip === "work") worked.add(f.n.p.name);
      if (outside(f)) assert.ok(!touches(clear.get(f.n.p.name),f,.07),`engineer clipped ${f.n.p.name} at ${f.x.toFixed(2)},${f.z.toFixed(2)}`);
      for (const o of figures) if (o !== f && o.n === f.n && outside(f) && outside(o))
        assert.ok(Math.hypot(o.x-f.x,o.z-f.z) > .15,"two engineers met on "+f.n.p.name);
      if (outside(f)) assert.ok(droneGap(T,f.n,f) > .1,`engineer met a drone at ${f.x.toFixed(2)},${f.z.toFixed(2)}`);
    }
  });
  poll(rows(good));
  assert.ok(total() > 0,"damage vanished without a repair");
  const seconds = until(() => !total() && !figures.length,"damage outlived its cause",110);
  assert.equal(worked.size,5,"no engineer worked at " + [...sites.keys()].filter(k => !worked.has(k)));
  run(.2);
  assert.equal(count(scene,"Damage"),0);
  assert.equal(count(scene,"Repair crew"),0);
  assert.ok(!scar("core") && !scar("edge"));
  run(30);
  assert.equal(total(),0);

  // A new failure during the repair sends the engineer in and burns again.
  poll(rows(good).map((p,i) => i ? p : {...p,ci:"failing"}));
  assert.ok(marks("P0").ci.burning);
  assert.equal(total(),1);
  poll(rows(good));
  until(() => figures.some(f => f.clip === "work"),"no repair");
  poll(rows(good).map((p,i) => i ? p : {...p,ci:"failing"}));
  assert.ok(marks("P0").ci.burning && marks("P0").ci.left === 1);
  until(() => !figures.length,"the engineer stayed in the fire",20);
  // Power off: the reading stands but nothing burns.
  poll(rows(good).map((p,i) => i ? p : {...p,ci:"failing",power:"OFF"}));
  assert.ok(marks("P0").ci && !marks("P0").ci.burning);
  poll(rows(good));
  until(() => !total(),"old hole stayed",110);
  until(() => !figures.length,"crew stayed",30);

  // An assault marks the wall only once a machine is at the base.
  poll(rows(good).map((p,i) => i ? p : {...p,busyness:"overloaded",load:9}));
  assert.ok(marks("P0").load.waiting);
  until(() => raiders.some(r => r.arrived),"no assault",120);
  run(.2);
  assert.ok(!marks("P0").load.waiting && marks("P0").load.burning);
  poll(rows(good));
  until(() => !total() && !figures.length,"assault damage stayed",120);

  // Removing a base removes its damage. A half-built hall shows only the ground.
  poll([{...site,name:"Shell",runs_on:"core",stage:"Building",percent:30,...bad}]);
  run(.2);
  clear.set("Shell",solids(T,nodes.get("Shell")));
  assert.equal(total(),2);
  assert.equal(count(scene,"Damage"),1);
  poll([{...site,name:"Shell",runs_on:"core",stage:"Building",percent:30,...good}]);
  until(() => !total() && !figures.length,"site damage stayed",110);
  poll([]);
  assert.equal(sites.size,0);
  console.log("Damage matched its readings and was repaired. All five halls took",seconds.toFixed(0),"s.");
}
