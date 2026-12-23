// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --recruits
import assert from "node:assert/strict";

// Soldiers and vehicles must come up the barracks lift, ride to their base
// and take posts that nothing else uses. Only a reading may move them.
export function checkRecruits(T, game, room, relay, advance) {
  const {nodes,units,squads,world,cars,ramp,rallyOf} = room;
  let now = Date.now() + 1000, roster = [], id = 0;
  Date.now = () => now;
  room.speed(relay ? 8 : 4);
  const {figures} = squads;
  const site = {stage:"Building",power:"ON",state:"active",busyness:"idle",percent:95};
  const core = {...site,name:"Core",runs_on:"core"}, edge = {...site,name:"Edge",runs_on:"edge"},
    lab = {...site,name:"Lab",runs_on:"vm-only"};
  const of = name => figures.filter(f => f.n.p.name === name && f.state !== "fall");
  const posted = name => of(name).filter(f => f.state === "post").length;
  function bounds(m) { m.updateWorldMatrix(true,true); return new T.Box3().setFromObject(m,true); }
  function step(ms = 50) {
    now += ms;
    advance(ms);
    const u = units.find(u => u.recruit);
    if (!u || u.state === "muster") return;
    for (const car of cars) if (u.m.position.distanceTo(car.g.position) < 1.25)
      assert.fail("a patrol drove through the reinforcements at " + u.m.position.toArray().map(v=>v.toFixed(1)));
    for (const other of units) if (other !== u && u.m.position.distanceTo(other.m.position) < 1.2 * u.n.lot.scale)
      assert.ok(!bounds(u.m).intersectsBox(bounds(other.m)),"reinforcements touched another vehicle");
  }
  function poll(projects, events = []) {
    roster = projects;
    game.update(roster, events.map(e => ({id:"recruit-"+(++id), at:now/1000, ...e})));
    step(relay ? 4000 : 50);
  }
  function until(test, reason) {
    for (let i=0;i<6000;i++) {
      if (test()) return;
      if (i && !(i%300)) game.update(roster);
      step();
    }
    assert.fail(reason + " " + JSON.stringify(units.map(u=>[u.n.p.name,u.kind,u.state])) + figures.map(f=>f.state));
  }

  // The page opens with the squads its readings call for. Nobody travels.
  poll([{...core,ci:"passing",pipeline:{live:"passed"}},edge,lab]);
  step();
  assert.equal(posted("Core"),4);
  assert.equal(figures.length,4);
  assert.equal(units.length,0,"an old reading sent a truck");

  // A pass brings one pair by road, in a truck that then parks at the base.
  poll([core,{...edge,ci:"passing"},lab],[{type:"ci-pass",project:"Edge"}]);
  assert.equal(posted("Core"),4,"a missing reading moved the squad");
  until(() => units.length === 1,"no truck on the lift");
  const truck = units[0], start = truck.m.position;
  assert.ok(Math.hypot(start.x-ramp.home.x,start.z-ramp.home.z) < .6,"truck did not start on the lift");
  assert.equal(of("Edge").length,2);
  until(() => of("Edge").every(f => f.state === "aboard"),"nobody boarded");
  assert.ok(Math.hypot(start.x-ramp.home.x,start.z-ramp.home.z) < .6,"truck left without them");
  until(() => truck.state === "rally","truck never arrived");
  assert.ok(start.distanceTo(rallyOf(truck.n,truck.slot)) < .06);
  until(() => posted("Edge") === 2,"soldiers never reached their posts");
  assert.ok(!room.mustering(),"lift still busy");
  assert.equal(ramp.shutter.scale.z,1,"lift left open");

  // Posts stay clear of the hall, crew, parked vehicles and each other.
  for (const f of figures) {
    const p = f.at, half = .13 * f.n.lot.scale;
    const box = new T.Box3(new T.Vector3(p.x-half,p.y+.05,p.z-half),new T.Vector3(p.x+half,p.y+.4,p.z+half));
    for (const u of units) assert.ok(!bounds(u.m).intersectsBox(box),"post under a truck");
    assert.ok(!bounds(f.n.body).intersectsBox(box),"post inside the hall");
    for (const w of f.n.workers.children) assert.ok(!bounds(w).intersectsBox(box),"post on a workstation");
    for (const g of figures) assert.ok(f===g || f.at.distanceTo(g.at) > .2 * f.n.lot.scale,"two soldiers share a post");
  }

  // The same reading again, a merge, and a deployment with no pair missing.
  poll([core,{...edge,ci:"passing"},lab]);
  for (let i=0;i<100;i++) step();
  assert.equal(units.length,1,"a repeated reading sent another truck");
  poll([core,{...edge,ci:"passing"},{...lab,pipeline:{live:"passed"}}],
    [{type:"merge",project:"Lab"},{type:"live",project:"Lab"},{type:"deploy",project:"Core"}]);
  until(() => units.some(u => u.kind === "apc" && u.state === "rally"),"no armour for the deployment");
  until(() => posted("Lab") === 2 && !room.intake.length && !room.mustering() && units.every(u => u.state === "rally"),"orders never finished");
  assert.equal(units.filter(u => u.kind === "apc").length,1);
  assert.equal(units.filter(u => u.n.p.name === "Lab").length,1,"two trucks for one merge and its soldiers");
  assert.equal(posted("Core"),4);

  // Only a failed reading costs soldiers, and only the pair it stands for.
  poll([{...core,ci:"failing",pipeline:{live:"passed"}},edge,lab],[{type:"ci-fail",project:"Core"}]);
  assert.equal(of("Core").length,2);
  assert.equal(posted("Edge"),2);
  until(() => figures.length === 6,"casualties never cleared");

  // A base that goes away takes its orders and its soldiers with it.
  poll([core,edge,{...lab,ci:"passing",pipeline:{live:"passed"}}],[{type:"ci-pass",project:"Lab"}]);
  until(() => units.some(u => u.state === "muster"),"second party never mustered");
  poll([core,edge]);
  assert.equal(of("Lab").length,0);
  until(() => !room.mustering() && units.every(u => u.n.p.name !== "Lab"),"stranded truck");
  assert.ok(world.gates.core);
  console.log("Recruits rode the lift, boarded, reached clear posts, and moved only for readings.");
}
