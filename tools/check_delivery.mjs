// Exercise the live crane, queue, road graph and Blender rigs in the portable scene.
import assert from "node:assert/strict";

export function checkDelivery(T, game, room, relay, advance) {
  const {nodes, units, react, harbour, rallyOf, world} = room;
  let now = Date.now()+1000, roster;
  Date.now = () => now;
  const step = ms => { now += ms; advance(ms); };
  function poll(projects) {
    roster = projects;
    game.update(projects);
    step(relay ? 4000 : 50);
  }
  function until(test, reason) {
    for (let i=0; i<2000; i++) {
      if (test()) return;
      if (i && !(i%300)) game.update(roster);
      step(50);
    }
    assert.fail(reason + " (" + units.map(u=>u.state).join(", ") + ")");
  }
  const depot = {name:"Depot",stage:"Building",runs_on:"vm-only",power:"ON",state:"active",
    busyness:"idle",percent:86,agents:8,agents_waiting:0};
  const extra = Array.from({length:8},(_,i)=>({...depot,name:"Site-"+i,agents:0}));
  const loaded = () => units.find(u=>u.cargo && u.state!=="exit");
  function fetchImage() {
    react("image",depot);
    until(()=>loaded(),"failed to load");
    const u = loaded();
    assert.ok(u.cargo.parent === u.rig.bed && u.m.scale.x === 1,"wrong crane pickup");
    return u;
  }
  function inBay(u) {
    const n = nodes.get(depot.name);
    const bay = rallyOf(n,u.slot);
    assert.ok(u.m.position.distanceTo(bay)<.05*n.lot.scale,"unloaded outside current bay");
    assert.ok(Math.abs(u.m.scale.x-.42*n.lot.scale)<.0001,"road scale on apron");
    assert.equal(n.workers.children.length,8);
    checkClearance(u);
  }
  function checkClearance(u) {
    const box = new T.Box3().setFromObject(u.m,true);
    for (const other of nodes.values()) {
      other.g.updateWorldMatrix(true,true);
      for (const group of [other.body,other.workers,other.crew.consoles])
        assert.ok(!box.intersectsBox(new T.Box3().setFromObject(group,true)),"carrier crosses hall or crew");
    }
  }

  room.speed(4);
  poll([depot]);
  const first = fetchImage();
  const waypoints = first.path.slice(1,-2);
  poll([depot,...extra]);
  assert.ok(first.path.at(-1).equals(rallyOf(first.n,first.slot)),"stale image destination");
  assert.ok(waypoints.every(pt=>first.path.includes(pt)),"restarted port loop or road");
  until(()=>first.path.length===2,"no gate approach");
  room.speed(1);
  until(()=>{
    assert.ok(first.cargo.parent===first.rig.bed);
    checkClearance(first);
    return first.state==="unload";
  },"no image arrival");
  room.speed(4);
  inBay(first);
  const cargo = first.cargo;
  until(()=>first.state==="rally","failed to unpack");
  assert.ok(!cargo.parent && !first.job);
  inBay(first);

  const second = fetchImage();
  assert.notEqual(second.slot,first.slot);
  const loop = harbour.exit();
  until(()=>second.path[0].equals(loop[3]),"did not drive around stacks");
  poll([{...depot,runs_on:"core"},...extra]);
  assert.ok(second.path[0].equals(loop[3]),"lost next quay turn");
  assert.ok(second.path.some(pt=>pt.x===world.gates.core.x),"missing new gate");
  until(()=>second.path.length===1 && second.m.position.distanceTo(second.goal)<1,"missed final row");
  const neighbours = extra.map(p=>({...p,runs_on:"core"}));
  poll([{...depot,runs_on:"core"},...extra,...neighbours.map(p=>({...p,name:"Core-"+p.name}))]);
  assert.equal(second.path[0].x,world.gates.core.x,"cut diagonally across a new lot");
  until(()=>second.state==="unload","failed to reroute");
  inBay(second);
  assert.ok(!new T.Box3().setFromObject(first.m,true).intersectsBox(new T.Box3().setFromObject(second.m,true)));

  poll([depot,...extra]);
  until(()=>units.every(u=>u.state==="rally"),"relocated fleet stranded");
  const last = fetchImage();
  poll(extra);
  assert.equal(last.state,"exit");
  assert.ok(loop.slice(1).every(pt=>last.path.some(p=>p.equals(pt))),"retirement cut through stacks");
  poll([depot,...extra]);
  until(()=>!units.length,"retired truck never left");
  assert.ok(last.cargo?.parent === last.rig.bed,"retired shipment unloaded at a replacement project");
  console.log("Image bay, crew clearance, harbour loop, transfer and retirement passed.");
}

// Measure contact on the rendered Blender pivots, including the loaded return.
export function checkCarrierGrade(T, game, room, relay, advance) {
  const {units,react,world} = room;
  const core = {name:"Core",runs_on:"core",stage:"Building",state:"active",power:"ON",busyness:"idle"};
  const lab = {...core,name:"Lab",runs_on:"vm-only"};
  const east = {...core,name:"East",runs_on:"edge"};
  const roster = [core,lab,east];
  let now = Date.now()+1000, frames = 0;
  Date.now = () => now;
  room.speed(2);
  function step(ms=50) {
    now += ms;
    advance(ms);
    if (++frames%300===0) game.update(roster);
  }
  game.update(roster);
  step(relay ? 4000 : 50);
  react("deploy",lab);
  step();
  react("image",core);
  step();
  react("image",east);
  const wheels = new Map(), coverage = new Set();
  const hub = new T.Vector3(), forward = new T.Vector3();
  let worst = 0, reason = "", lowest = Infinity;
  for (let i=0;i<8000;i++) {
    step();
    for (const u of units) {
      if (!wheels.has(u)) {
        const pivots = [];
        u.m.traverse(w => { if (/^Wheel[FMR][LR]$/.test(w.name)) pivots.push(w); });
        assert.equal(pivots.length,6);
        wheels.set(u,pivots);
      }
      const p = u.m.position;
      const bridge = p.x>-2.4 && p.x<14 && Math.abs(p.z+2)<.3;
      const ramp = (Math.abs(p.x-14)<.15 && (p.z<-3.5 && p.z>-6.2 || p.z>5.5 && p.z<8.1))
        || (Math.abs(p.x+15.5)<.15 && p.z<-2.3 && p.z>-4.9);
      if (!bridge && !ramp) continue;
      u.m.updateWorldMatrix(true,true);
      const r = .165*u.m.scale.x, dx = Math.sin(u.m.rotation.y), dz = Math.cos(u.m.rotation.y);
      for (const w of wheels.get(u)) {
        hub.setFromMatrixPosition(w.matrixWorld);
        // Find the nearest point on the tyre, which is off centre on an incline.
        let gap = Infinity;
        for (let k=-4;k<=4;k++) {
          const a=k*.16, along=r*Math.sin(a);
          gap = Math.min(gap,hub.y-r*Math.cos(a)-world.heightAt(hub.x+dx*along,hub.z+dz*along));
        }
        if (Math.abs(gap)>Math.abs(worst)) {
          worst=gap;
          reason=[u.n.p.name,u.state,w.name,p.x,p.z].join(" ");
        }
      }
      const body = u.m.getObjectByName("Body");
      // Bottom edges of the backbone and bumpers in tools/blender/carrier.py.
      for (const [z,y,half] of [[3.93,.82,1.275],[3.26,.74,.78],[0,.74,.78],[-3.26,.74,.78]]) {
        for (const x of [-half,half]) {
          hub.set(x,y,z).applyMatrix4(body.matrixWorld);
          lowest = Math.min(lowest,hub.y-world.heightAt(hub.x,hub.z));
        }
      }
      const leg = u.cargo ? "loaded" : u.state;
      if (u.cargo) assert.ok(u.cargo.parent===u.rig.bed && u.cargo.position.lengthSq()===0);
      forward.set(0,0,1).transformDirection((u.cargo || body).matrixWorld);
      const rise = world.heightAt(p.x+dx*.45,p.z+dz*.45)-world.heightAt(p.x-dx*.45,p.z-dz*.45);
      if (Math.abs(rise)>(ramp ? .3 : .12)) {
        assert.ok(forward.y*rise>0,leg+" pitched against the grade");
        coverage.add((ramp?"ramp ":"bridge ")+leg);
      }
    }
    if (units.length===5 && units.every(u=>u.state==="rally")) break;
  }
  assert.ok(lowest>0,"chassis buried "+lowest);
  assert.ok(Math.abs(worst)<.012,"tyre clearance "+worst+" at "+reason);
  for (const leg of ["march","home","quay","loaded"]) {
    assert.ok(coverage.has("ramp "+leg),leg+" missed ramp");
    assert.ok(coverage.has("bridge "+leg),leg+" missed bridge");
  }
  assert.equal(units.length,5);
  assert.ok(units.every(u=>u.state==="rally" && !u.cargo));
  step();
  for (const pivots of wheels.values()) for (const w of pivots) {
    assert.ok(Math.abs(w.position.y-.55)<1e-6,"suspension stuck in parking row");
    assert.ok(Math.abs(w.rotation.x)>1,"wheel never turned");
  }
  console.log("Carrier grade passed. Worst tyre error",Math.abs(worst),"minimum chassis clearance",lowest);
}

// Use the feed entry point rather than triggering the animation by hand.
// A release record, a registry image, a deployment and a live check are
// independent observations, even when a replay includes earlier events.
export function checkShipping(game, room, relay, advance) {
  const {harbour,nodes,units,rallyOf} = room;
  let now = Date.now()+1000;
  Date.now = ()=>now;
  room.speed(relay ? 8 : 4);
  const p = {name:"Foundry",runs_on:"vm-only",stage:"Building",state:"active",power:"ON",busyness:"idle"};
  const event = type=>({id:"shipment-"+type,type,project:p.name});
  const step = ms=>{now+=ms; advance(ms);};
  function poll(release,events=[]) {
    game.update([{...p,release}],events.map(event));
    step(relay ? 4000 : 50);
  }
  poll("building");
  const base = nodes.get(p.name), flag = base.flag.cloth.position;
  const lowered = flag.y;
  poll("built",["release-state"]);
  assert.equal(harbour.status().jobs.length,0);
  assert.equal(units.length,0);
  poll("built",["image"]);
  poll("built",["image"]);
  assert.equal(harbour.status().jobs.length,1,"duplicate ship on replay");
  const transfers = new Set();
  let cargo, truck;
  for (let i=0;i<4000;i++) {
    if (i && i%300===0) poll("built");
    step(50);
    const job = harbour.status().jobs[0];
    if (job) transfers.add(job.container);
    assert.equal(units.length,1);
    const u = units[0];
    if (u.cargo) {
      truck ??= u;
      cargo ??= u.cargo;
      assert.ok(u===truck && u.cargo===cargo && cargo.parent===u.rig.bed);
      assert.equal(cargo.userData.cargo,p.name);
    }
    if (u.state==="rally") break;
  }
  for (const stage of ["ship","crane","truck"]) assert.ok(transfers.has(stage),stage+" missing");
  assert.ok(truck && truck.state==="rally" && !cargo.parent);
  assert.ok(truck.m.position.distanceTo(rallyOf(base,truck.slot)) < .05*base.lot.scale);
  poll("deployed",["release-deployed"]);
  assert.equal(units.length,1);
  assert.equal(flag.y,lowered,"unverified release raised the flag");
  poll("deployed",["deploy"]);
  poll("deployed",["deploy"]);
  assert.equal(units.length,3);
  assert.ok(units.every(u=>u.state==="march"));
  assert.equal(flag.y,lowered);
  poll("live",["release-live"]);
  for (let i=0;i<30;i++) step(50);
  assert.ok(flag.y>lowered);
  assert.equal(nodes.size,1);
  assert.ok(nodes.get(p.name)===base);
  console.log("One shipment, one deployment, verified flag and stable project through feed replays.");
}
