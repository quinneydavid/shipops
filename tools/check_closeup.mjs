// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --closeup
import assert from "node:assert/strict";

// A close-up shows only what a reading put on the map, or still scenery on a quiet board. It never stands in a wall
// or a truck, never looks at something hidden, gives the screen back at once for news, and changes nothing.
export function checkCloseup(T, game, room, api, scene, tv, relay, advance) {
  const c = room.closeups, {units, raiders, squads, outage, harbour, harvesters, assaults, nodes, cam, target, field, world} = room;
  const {SHOT, PAN, crosses} = api, V = (...a) => new T.Vector3(...a);
  let now = Date.now()+1000, id = 0, frames = 0, planned = 0, worstTurn = 0;
  Date.now = () => now;
  const well = {state:"active",power:"ON",stage:"Building",load:1,busyness:"light",login:"ok",provider:"claude",ci:"passing",pipeline:{live:"passed"}};
  let all = [{...well,name:"Core",runs_on:"core"},{...well,name:"Edge",runs_on:"edge"},{...well,name:"Yard",runs_on:"none"},{...well,name:"Lab",runs_on:"vm-only"}];
  let health = {cluster:true,nas:true,gate:true,vault:true};
  const seen = {}, ends = {}, places = new Set(), fwd = V(), old = V(), box = new T.Box3(), ray = new T.Raycaster();
  let shot = null;

  // Boxes of the moving things are checked against the models themselves, not against the planner's own idea of them.
  function solidNear(at, r) {
    for (const o of [...units.map(u => u.m), ...raiders.map(R => R.r), ...assaults.machines.map(m => m.r), ...room.cars.filter(c => c.g.visible).map(c => c.g), ...harbour.ships.map(s => s.g)]) {
      if (!o.visible || o.position.distanceTo(at) > 6) continue;
      o.updateWorldMatrix(true,true);
      if (box.setFromObject(o,true).distanceToPoint(at) < r) return o;
    }
  }
  // Everything the lens has in its picture, drawn once more for the shadows where it casts one.
  let most = 0;
  const frustum = new T.Frustum(), view = new T.Matrix4(), ball = new T.Sphere();
  function triangles(lens) {
    scene.updateMatrixWorld();
    frustum.setFromProjectionMatrix(view.multiplyMatrices(lens.projectionMatrix,lens.matrixWorldInverse));
    let sum = 0;
    scene.traverseVisible(o => {
      if (!(o.isMesh || o.isLine || o.isPoints) || !o.geometry?.attributes.position) return;
      const g = o.geometry, n = Math.min(g.index?.count ?? g.attributes.position.count, g.drawRange.count)/3*(o.isInstancedMesh ? o.count : 1);
      if (!g.boundingSphere) g.computeBoundingSphere();
      ball.copy(o.boundingSphere || g.boundingSphere).applyMatrix4(o.matrixWorld);
      const inside = !o.frustumCulled || frustum.intersectsSphere(ball), near = !o.frustumCulled || ball.center.distanceTo(c.target) < ball.radius+14;
      sum += n*((o.isMesh && inside ? 1 : 0)+(o.isMesh && o.castShadow && near ? 1 : 0));
    });
    return sum;
  }
  // The planner has a box round each of the newer moving things, where its model really is.
  const boxed = new Set();
  function known() {
    c.movers();
    const own = new Map(c.boxes().map(b => [b.owner,b]));
    const has = (kind,owner,x,z) => {
      const b = own.get(owner);
      assert.ok(b && Math.hypot(b.x-x,b.z-z) < .3,"no box round the "+kind);
      boxed.add(kind);
    };
    for (const d of room.skywatch.drones) has("drone",d,d.at.x,d.at.z);
    for (const w of room.recovery.wrecks) has("wreck",w,w.at.x,w.at.z);
    for (const e of room.evening.camps) for (const f of e.people) has("camper",f,e.at.x+f.x*.58,e.at.z+f.z*.58);
    for (const l of room.conveyors.lines) { const p = l.rig.bridge.getWorldPosition(V()); has("crane",l,p.x,p.z); }
    for (const u of units) if (u.service) has("recovery truck",u,u.m.position.x,u.m.position.z);
  }
  function look() {
    known();
    if (!c.active) { if (shot) { const k = shot.subject.kind+" "+c.last; ends[k] = (ends[k]||0)+1; shot = null; } return; }
    const {lens} = c, s = c.shot.subject;
    lens.getWorldDirection(fwd);
    if (shot !== c.shot) {
      shot = c.shot; seen[s.kind] = (seen[s.kind]||0)+1; places.add(shot.from.toArray().map(v => v.toFixed(1)).join());
      // At the cut a line to the subject must be free, measured by the real meshes.
      const at = shot.plan.sight[0][0], d = at.clone().sub(lens.position), reach = d.length() - shot.plan.spare;
      if (reach > .2) {
        ray.set(lens.position,d.normalize()); ray.far = reach; ray.near = .02; ray.camera = lens;
        scene.updateMatrixWorld();                       // a ship that has just been made still stands at the origin
        const solid = []; scene.traverseVisible(o => { if (o.isMesh && c.keep(o) && o.layers.isEnabled(0) && !(Array.isArray(o.material) ? o.material[0] : o.material).transparent) solid.push(o); });
        for (let o of ray.intersectObjects(solid,false).map(h => h.object)) {
          let up = o; while (up && c.keep(up)) up = up.parent;
          assert.ok(up,"the "+s.kind+" is behind "+[o.name,o.parent?.name,o.parent?.parent?.name,o.getWorldPosition(V()).toArray().map(v => +v.toFixed(1)),"seen from",lens.position.toArray().map(v => +v.toFixed(1)),s.key]);
        }
      }
      assert.ok(lens.position.y > world.heightAt(lens.position.x,lens.position.z)+.15,"the camera is in the ground");
    } else {
      const turn = fwd.angleTo(old);
      worstTurn = Math.max(worstTurn,turn/.05);
      assert.ok(turn < (PAN+.12)*.05*1.5,"the camera swung: "+turn/.05);
      assert.ok(shot.t <= shot.seconds+.1 && shot.t <= SHOT.most+1,"a shot without an end");
    }
    old.copy(fwd);
    frames++;
    if (frames%20 === 1) { const n = triangles(lens); most = Math.max(most,n); assert.ok(n < 300000 || !(tv || relay),"too many triangles in a "+s.kind+" shot: "+Math.round(n)); }
    if (frames%4 === 0) { const o = solidNear(lens.position,.12); assert.ok(!o,s.kind+": the camera is inside something"); }
    // Only what a reading made may be on screen.
    const real = {convoy:() => [...units,...[...harvesters._fleet()].map(([,h]) => h)], machines:() => [...raiders,...assaults.machines], guards:() => raiders,
      engineer:() => [...outage.grids.values()].map(g => g.man).filter(Boolean), ship:() => harbour.ships,
      salvage:() => [room.recovery.unit?.u,...[...room.recovery.tows.values()].map(j => j.rig)], output:() => room.conveyors.lines.filter(l => l.job),
      drone:() => room.skywatch.drones.filter(d => d.state !== "idle" || d.spin), evening:() => room.evening.camps.flatMap(c => c.people)}[s.kind];
    if (real) assert.ok(s.owners.some(o => real().includes(o)) || !s.alive(),"nobody asked for this "+s.kind);
    else assert.ok(s.kind === "still" && !raiders.length && !assaults.count,"scenery while something happens: "+s.kind);
  }
  let env = {}, built = null;
  function poll(events = []) {
    game.update(all.map(p => ({...p,probe_at:now/1000})),events.map(e => ({id:"closeup-"+(++id),...e})),
      {health,...(env.gpu_free === undefined ? {} : {gpu_free:env.gpu_free,gpu_valid_until:now/1000+60})},now,
      built ? ["apple","windows"].map(kind => ({kind,running:[],queued:0,passed_total:built[kind],failed_total:0})) : []);
  }
  function tick(ms = 50) { now += ms; advance(ms); look(); }
  let since = 0;
  function run(seconds, force = false, stop) {
    for (let i=0;i<seconds*20;i++) {
      if (++since%200 === 0) poll();
      tick();
      if (stop?.()) return true;
      if (force && !c.active && !c.planning && i%6 === 0) { if (c.show(typeof force === "string" ? force : undefined)) planned++; }
    }
    return false;
  }
  const change = (name, patch) => { all = all.map(p => p.name === name ? {...p,...patch} : p); };

  // The geometry of the box test itself.
  const b = {x:0,y:0,z:0,yaw:Math.PI/4,l:1,w:.2,h:1};
  assert.ok(crosses(b,V(-2,.5,0),V(2,.5,0)) && !crosses(b,V(-2,2,0),V(2,2,0)) && crosses(b,V(.6,.5,.6),V(.6,.5,.6)) && !crosses(b,V(.6,.5,-.6),V(.6,.5,-.6)));

  // Around every drawn frame of a shot the scene must come back exactly as it was.
  const {begin, end} = field; let kept = null, drawn = 0;
  // (Road traffic is sorted out again for every picture, for the camera that takes it.)
  const all3d = () => { const list = ["fog "+[scene.fog.near,scene.fog.far,scene.fog.color.getHex()],"map camera "+[...cam.position.toArray(),cam.zoom,cam.top]];
    scene.traverse(o => { if (o !== field.sky && o !== field.rain && !o.name.startsWith("Road traffic")) list.push([o.name||o.type,o.parent?.name,o.id,o.visible,o.layers.mask,...o.position.toArray(),...o.quaternion.toArray(),...o.scale.toArray()].join()); }); return list; };
  field.begin = (...a) => { if (drawn++%40 === 0) kept = all3d(); return begin(...a); };
  field.end = (...a) => { const r = end(...a); if (kept) { const wrong = all3d().filter((v,i) => v !== kept[i]); assert.ok(!wrong.length,"a close-up changed the scene: "+wrong.length+" "+wrong.slice(0,3).join(" | ")); } kept = null; return r; };

  // Off unless the TV shows the map. The hand still works everywhere.
  poll(); run(5);
  const before = {fog:[scene.fog.near,scene.fog.far,scene.fog.color.getHex()]};
  if (!tv && !relay) { run(150); assert.ok(!Object.keys(seen).length,"the desktop started a close-up by itself"); }
  assert.ok(run(60,"still",() => c.active),"no scenery on a quiet board");
  // Nothing in the scene or in the map camera is changed by it.
  assert.equal(field.sky.visible,false,"the sky stayed in the map view");
  c.interrupt(); tick();
  assert.ok(!c.active && !field.sky.visible && !field.rain.visible);
  assert.deepEqual([scene.fog.near,scene.fog.far,scene.fog.color.getHex()],before.fog,"the haze of the lens stayed");
  poll();

  // Every kind of news in turn, with a shot asked for all the time.
  for (const pair of [["Core","Lab"],["Edge","Yard"],["Lab","Core"]]) if (!seen.convoy) { poll(pair.map(project => ({type:"merge",project}))); run(70,"convoy"); }
  poll([{type:"export",project:"Core"}]); run(400,"ship",() => seen.ship && !c.active);
  change("Edge",{ci:"failing"}); poll([{type:"ci-fail",project:"Edge"}]); run(60,"guards");
  change("Edge",{ci:"passing"}); poll([{type:"ci-pass",project:"Edge"}]); run(60,"convoy");
  health = {...health,cluster:false}; poll([{type:"health-failed",system:"cluster"}]); run(60,"guards");
  health = {...health,cluster:true}; poll([{type:"health-ok",system:"cluster"}]); run(60,"engineer");
  change("Core",{pressure:"low"}); poll([{type:"tokens-low",project:"Core"}]); run(120,"machines",() => seen.machines && !c.active);
  change("Core",{pressure:"normal"}); poll([{type:"quota-reset",project:"Core"}]); run(60);
  // A piece on a belt, a scout drone, a wreck and a quiet evening, each from its own reading.
  built = {apple:10,windows:4}; poll(); run(3); built = {apple:11,windows:4}; poll(); run(30,"output",() => seen.output && !c.active);
  built = {apple:11,windows:5}; poll(); run(30,"output"); built = null;
  env = {gpu_free:5}; for (let i=0;i<3;i++) { poll(); run(2); }
  env = {gpu_free:90}; for (let i=0;i<4;i++) { poll(); run(2,"drone"); } run(40,"drone",() => seen.drone && !c.active);
  env = {};
  for (let i=0;i<3 && !seen.salvage;i++) {
    change("Edge",{ci:"failing"}); poll([{type:"ci-fail",project:"Edge"}]);
    run(120,false,() => { for (const R of raiders) if (R.arrived) R.hit = true; return room.recovery.wrecks.some(w => w.zone === "edge"); });
    change("Edge",{ci:"passing"}); poll([{type:"ci-pass",project:"Edge"}]);
    room.speed(4); run(150,false,() => room.recovery.unit?.team?.phase === "walk"); room.speed(1);
    run(60,"salvage");
    assert.ok(i < 2 || seen.salvage,"no recovery crew on screen: "+JSON.stringify([room.recovery.wrecks.map(w => [w.zone,w.age]),room.recovery.unit?.zone,room.recovery.unit?.team?.phase,raiders.length]));
  }
  const day = all; game.setView({hour:21}); all = all.map(p => ({...p,busyness:"idle",stage:"Live",agents:1,agents_waiting:1}));
  poll(); run(200,"evening",() => seen.evening && !c.active);
  game.setView({hour:13}); all = day; poll(); run(60);
  for (const kind of ["drone","wreck","camper","crane","recovery truck"]) assert.ok(boxed.has(kind),"never had to know a "+kind);
  for (const kind of ["output","drone","salvage","evening","convoy","ship","machines","guards","engineer","still"]) assert.ok(seen[kind],"never a shot of: "+kind+" "+JSON.stringify([ends,c.faults]));
  assert.ok(!ends["convoy too close"] && !ends["still hidden"],"a planned shot met an obstacle: "+JSON.stringify(ends));

  // The TV starts them by itself, with room between them. A page without a camera of its own does not.
  if (tv) {
    const starts = [], why = {}; let on = false;
    for (let i=0;i<20*400;i++) { if (++since%200 === 0) poll(); tick(); why[c.idle] = (why[c.idle]||0)+1; if (c.active && !on) { starts.push(now); if (c.shot.subject.kind === "still" && starts.length > 1) assert.ok(now-starts.at(-2) > SHOT.still*1000,"scenery too often"); } on = c.active; }
    assert.ok(starts.length > 1,"the TV never cut to the field camera "+JSON.stringify([why,c.clock,c.off]));
    for (let i=1;i<starts.length;i++) assert.ok(starts[i]-starts[i-1] > SHOT.gap*1000,"close-ups back to back");
  }

  // News, an alert, a pinned view and an old feed each take the screen in the same frame.
  const again = why => assert.ok(run(400,"still",() => c.active),"no shot to end by "+why+" "+c.last+JSON.stringify(c.faults));
  again("news"); poll([{type:"merge",project:"Yard"}]);
  if (relay) { for (let i=0;i<90 && c.active;i++) tick(); } else tick();
  assert.ok(!c.active,"a story waited for a close-up");
  run(90);
  again("a pin"); room.openPanel(nodes.get("Yard")); tick(); assert.ok(!c.active,"a close-up over a pinned base");
  c.show("still"); run(3); assert.ok(!c.active,"a close-up started over a pinned base");
  const whole = all; all = all.filter(p => p.name !== "Yard"); poll(); run(6); all = whole; poll(); run(20);   // it lets go of the pin
  if (relay) {   // only there does a preview page let its feed grow old
    // A subject can also drive out of its picture first. Then the next shot has to show it.
    let last = null;
    for (let i=0;i<6 && !(last?.t > 5);i++) {
      if (last) { poll(); run(20); }
      again("an old feed"); c.shot.seconds = 1e4; last = shot; shot = null;
      for (let i=0;i<20*70 && c.active;i++) { now += 50; advance(50); }
      assert.ok(!c.active && last.t < 60 && c.last !== "done","a close-up went on over an old feed: "+last.t+" "+c.last);
    }
    assert.ok(last.t > 5,"no shot lasted until the feed was old: "+last.t+" "+c.last);
    for (let i=0;i<200;i++) { now += 50; advance(50); }
    assert.ok(!c.active,"a close-up of an old feed"); poll(); run(60);
  }
  again("an alert"); change("Lab",{busyness:"overloaded",load:9}); poll(); for (let i=0;i<(relay?90:2) && c.active;i++) tick();
  assert.ok(!c.active,"an alert waited for a close-up");
  change("Lab",{busyness:"light",load:1}); poll(); run(60);

  // Many places, tested again with the real meshes and rays that see both sides.
  const {lines} = c, solids = [], sides = new Map(), ground = world.chart.roads;
  scene.updateMatrixWorld();
  const still = o => { for (; o; o = o.parent) if (!c.keep(o)) return false; return true; };
  scene.traverseVisible(o => { if (o.isMesh && still(o) && o.layers.isEnabled(0) && !(Array.isArray(o.material) ? o.material[0] : o.material).transparent) solids.push(o); });
  for (const o of solids) for (const m of [o.material].flat()) if (!sides.has(m)) { sides.set(m,m.side); m.side = T.DoubleSide; }
  let seed = 5, tried = 0, passed = 0;
  const random = () => (seed = (Math.imul(seed,1664525)+1013904223)>>>0)/4294967296;
  const spots = [...ground.map(([x,z]) => V(x,0,z)),...Object.values(world.gates).map(g => V(g.x,0,g.z)),V(-50,0,-15),V(-50,0,18),V(8,0,22),V(32,0,-8),...room.conveyors.lines.map(l => l.center.clone().setY(0)),V(-23.7,0,-1.4),...room.evening.camps.map(e => e.at.clone().setY(0))];
  const feel = [];
  for (const x of [-1,0,1]) for (const y of [-1,0,1]) for (const z of [-1,0,1]) if (x||y||z) feel.push(V(x,y,z).normalize());
  const free = (from,to) => { const d = to.clone().sub(from); ray.near = 0; ray.far = d.length(); ray.set(from,d.normalize()); return !ray.intersectObjects(solids,false).length; };
  for (const at of spots) {
    c.survey(at); while (!lines.step());
    c.movers();
    for (let i=0,n=0;i<40 && n<3;i++) {
      const a = random()*6.283, r = 1.5+random()*4, from = V(at.x+Math.sin(a)*r,0,at.z+Math.cos(a)*r), to = V(at.x+random()-.5,0,at.z+random()-.5);
      to.y = world.heightAt(to.x,to.z,true)+.4;
      const plan = {fov:36,pos:from,height:.3+random()*.5,push:V(),seconds:6,spare:0,sight:[[to,0]]};
      tried++;
      if (c.fault(plan,{owners:[],aim:o => o.copy(to)})) continue;
      passed++; n++;
      assert.ok(free(from,to),"a wall between "+from.toArray()+" and "+to.toArray());
      for (const f of feel) assert.ok(free(from,from.clone().addScaledVector(f,.24)),"a wall next to the camera at "+from.toArray());
      assert.ok(!onRoad(from),"a camera on the road at "+from.toArray());
    }
  }
  function onRoad(p) { return ground.some(([x,z,w,d]) => Math.abs(p.x-x) < w/2 && Math.abs(p.z-z) < d/2); }
  for (const [m,side] of sides) m.side = side;
  assert.ok(passed > 40,"too few places to judge: "+passed+" of "+tried);

  // A device that cannot keep up twice in a row gets no more.
  if (tv) {
    for (let k=0;k<2;k++) { again("slow frames"); c.shot.manual = false; while (c.active) { c.shot.frames = 0; tick(); } }
    assert.ok(c.off,"a slow device kept its close-ups");
  }
  console.log("Close-ups showed only what happened, from "+places.size+" clear places ("+passed+" of "+tried+" random ones held up), and gave the screen back at once.");
  console.log("Most triangles in a shot: "+Math.round(most)+".",JSON.stringify(seen),JSON.stringify(ends));
}
