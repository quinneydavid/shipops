// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --export
import assert from "node:assert/strict";

// A published project sends one container out by ship. First the terminal on its own, with trucks that turn up in every
// order, then the whole trip through the feed on the real roads.
export function checkExport(T, game, room, api, relay, advance) {
  const V = (x=0,y=0,z=0) => new T.Vector3(x,y,z);
  const H = {y:-.1, craneZ:23.4, z1:28.4, legX:[8,12.75]};

  // Where a container is and what holds it must always agree.
  function held(job, spreader, scene) {
    const parent = job.container.parent;
    if (job.where === "base") return assert.equal(parent,null,"container without a truck");
    const holder = {ship:job.ship?.body, crane:spreader, truck:job.truck?.rig.bed, apron:scene}[job.where];
    assert.ok(holder && parent === holder,"container left its " + job.where);
  }
  function apart(ships) {
    for (let i=0;i<ships.length;i++) for (let j=0;j<i;j++)
      assert.ok(Math.abs(ships[i].z-ships[j].z)>=5.4 || Math.abs(ships[i].x-ships[j].x)>1.55,"hull overlap");
  }

  // order: I = image arriving, E = export. late: seconds until each truck reaches the harbour. lose: kill one truck.
  // at: when each is asked for. All at once unless given.
  function terminal(order, late, lose, at) {
    const scene = new T.Scene(), jobs = new Set(), units = [], seen = new Set(), direct = new Set(), sent = [], sailed = [];
    let now = 0, lost = null, kept = 0, turned = 0;
    const label = order + " " + late + (lose ? " lost " + lose.join(" ") : "");
    const harbour = api.createHarbour(scene, room.world, {
      models:globalThis.assets, team:() => 0x15cccc, alive:u => !u.gone,
      truck(job) {
        jobs.add(job);
        if (now < late[job.id-1] || lost?.job === job && now < lost.at + 9) return null;
        // The road is single file: nobody else may stand at the entry.
        if (units.some(u => !u.gone && Math.hypot(u.m.position.x-9.75,u.m.position.z-8) < 3.2)) return null;
        const rig = api.truck(0x15cccc,{models:globalThis.assets,cargo:"flat"}), m = rig.root;
        m.position.copy(harbour.entry); scene.add(m);
        const u = {job,rig,m,mover:new api.Mover(m,{maxSpeed:2.6,accel:1.8,turn:2,brake:1.4}),atSpot:true,path:[harbour.entry]};
        units.push(u);
        return u;
      },
      loaded(job,u) { assert.ok(!job.out); kept++; u.leaving = true; u.path = harbour.exit(); },
      emptied(job,u) { if (!job.out) turned++; assert.ok(!u.rig.bed.children.some(c => c.userData.cargo)); u.leaving = true; u.path = harbour.exit(); },
      sailed(job) { assert.equal(job.container.parent,job.ship.body,"sailed without its container"); sailed.push(job.id); },
    });
    const spreader = scene.getObjectByName("Spreader"), dt = 1/20;
    const ask = (kind, i) => assert.ok(kind === "E" ? harbour.send({}, {name:"base-"+i}) : harbour.arrive({}, {name:"base-"+i}));
    if (!at) [...order].forEach(ask);
    if (order.length === 4 && !at) assert.ok(!harbour.send({}, {name:"over"}) && !harbour.arrive({}, {name:"over"}));
    let frame = 0;
    for (; frame<24000; frame++) {
      now = frame*dt;
      if (at) for (let i=0;i<order.length;i++) if (Math.round(at[i]/dt) === frame) ask(order[i],i);
      harbour.update(now,dt);
      const status = harbour.status();
      apart(status.ships);
      for (const job of jobs) {
        if (job.ship && job.out) seen.add(job.ship);
        const active = status.jobs.some(j => j.id === job.id);
        if (active && !(job.truck?.gone && job.where === "truck")) held(job,spreader,scene);
        const p = job.where === "base" || !active ? null : job.container.getWorldPosition(V());
        if (p && job.last) assert.ok(p.distanceTo(job.last)<.25,label+" container jumped");
        job.last = p;
        if (job.out && job.where === "crane" && status.crane.startsWith("move truck -> ship")) direct.add(job.id);
        if (job.ship?.state === "out" && job.out) assert.equal(job.container.parent,job.ship.body);
      }
      if (lose && !lost) {
        const job = [...jobs].find(j => j.id === lose[0]), u = job?.truck;
        const stage = lose[1], step = +/step (\d)/.exec(status.crane)?.[1];
        if (u && !u.gone && !u.leaving && (stage === "queue" ? harbour.status().jobs.find(j => j.id === job.id)?.truck?.startsWith("queue") :
            stage === "lock" ? u.parked && step === 1 && status.crane.includes("truck") : job.where === "crane" && status.crane.includes("truck"))) {
          u.gone = true; scene.remove(u.m); lost = {job, at:now};
          job.last = null;
        }
      }
      if (!(frame%20)) {
        const cargo = [];
        scene.traverse(o => { if (o.userData.cargo) cargo.push(o); });
        assert.equal(new Set(cargo.map(c => c.userData.cargo)).size,cargo.length,label+" duplicated container");
      }
      for (const u of units) {
        if (u.gone) continue;
        const reached = u.mover.step(u.path[0],dt), p = u.m.position;
        p.y = room.world.heightAt(p.x,p.z);
        u.rig.update(dt,u.mover.v);
        if (u.leaving && reached) { u.path.shift(); if (!u.path.length) { u.gone = true; scene.remove(u.m); continue; } }
        u.atSpot = !u.leaving && reached;
        for (const x of [-.4,.4]) for (const z of [-.99,0,1.21]) {
          const q = u.m.localToWorld(V(x,0,z));
          assert.ok(q.z<H.z1 && q.x<14.66 && q.x>8.1,label+" truck off lane "+q.toArray());
          for (const leg of H.legX) assert.ok(Math.abs(q.x-leg)>.17 || Math.abs(q.z-H.craneZ)>1.5,"gantry collision");
          if (Math.abs(q.z-H.craneZ)<.59) assert.ok(q.x<10.48 || q.x>12.22,"truck crosses set-down bays");
        }
        for (const v of units) if (u !== v && !v.gone)
          assert.ok(Math.abs(v.m.position.x-p.x)>.84 || Math.abs(v.m.position.z-p.z)>2.2,label+" trucks touch "+p.toArray()+" / "+v.m.position.toArray());
      }
      if (frame > 40 && !harbour.status().jobs.length && !harbour.status().ships.length && units.every(u => u.gone)) break;
    }
    const exports = [...order].flatMap((k,i) => k === "E" ? [i+1] : []);
    assert.ok(frame<24000,label+" never drained "+JSON.stringify(harbour.status()));
    assert.deepEqual([...sailed].sort(),exports,label+" exports that sailed");
    assert.equal(seen.size,exports.length,label+" one ship each");
    assert.equal(kept + (lost && !lost.job.out && kept < order.length-exports.length ? 1 : 0),order.length-exports.length,label+" images collected");
    if (lose) assert.ok(lost,label+" nothing was lost");
    return {direct, turned, seconds:frame*dt};
  }

  if (!relay) {
    const alone = terminal("E",[0]);
    assert.ok(alone.direct.has(1),"a lone export was not loaded straight onto its ship");
    const orders = Array.from({length:16},(_,i) => [8,4,2,1].map(b => i&b ? "E" : "I").join("")).filter(o => o.includes("E"));
    let runs = 1, longest = 0;
    for (const order of orders) for (const late of [[0,0,0,0],[21,14,7,0],[14,0,40,5]]) {
      longest = Math.max(longest,terminal(order,late).seconds); runs++;
    }
    // A replacement truck can end up behind trucks whose ships wait behind its own.
    let turned = 0;
    for (const order of ["EI","EII","EIE","EIEI"]) {
      const {turned:back} = terminal(order,[0,4,8,12],[1,"queue"],[0,2,4,6]);
      assert.ok(back,order+" got past without the way out"); turned += back; runs++;
    }
    for (const [order,id] of [["EIII",1],["EIEI",1],["IEIE",2],["IIEI",3],["EEII",2],["IEEI",1],["E",1]])
      for (const stage of ["queue","lock","hook"]) { turned += terminal(order,[0,9,18,27],[id,stage]).turned; runs++; }
    console.log(runs,"harbour bursts drained, the longest after",Math.round(longest),"s;",turned,"empty trucks sent round");
  }

  function drawn() {
    room.traffic?.(room.cam);
    room.cam.updateMatrixWorld(); mounted.updateMatrixWorld();
    const frustum = new T.Frustum().setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(room.cam.projectionMatrix,room.cam.matrixWorldInverse));
    let total = 0;
    mounted.traverseVisible(o => {
      if (!o.isMesh || o.frustumCulled && !frustum.intersectsObject(o)) return;
      total += (o.geometry.index || o.geometry.attributes.position).count/3 * (o.isInstancedMesh ? o.count : 1);
    });
    return total;
  }

  // The real scene, from the feed.
  const {harbour,nodes,units,rallyOf} = room;
  let now = Date.now()+1000, clock = 0;
  Date.now = () => now;
  room.speed(4);
  const site = {stage:"Building",power:"ON",state:"active",busyness:"idle",percent:95};
  const lab = {...site,name:"Lab",runs_on:"vm-only"}, core = {...site,name:"Core",runs_on:"core"}, edge = {...site,name:"Edge",runs_on:"edge"};
  const roster = [lab,core,edge];
  const event = (id,type,p) => ({id:"export-"+id,type,project:p.name});
  function step(ms=50) {
    now += ms; clock += ms; advance(ms);
    if (clock >= 15000) { clock = 0; game.update(roster); }
  }
  function until(test, reason, each) {
    for (let i=0;i<9000;i++) { if (test()) return; step(); each?.(); }
    assert.fail(reason+" "+JSON.stringify(harbour.status())+units.map(u => u.state));
  }
  const past = {recap:[{type:"export",project:"Lab",at:Math.floor(now/1000)-900}]};
  game.update(roster,[],{},now,[],past);
  step(relay ? 4000 : 50); step();
  for (let i=0;i<40;i++) step();
  assert.ok(!harbour.status().jobs.length && !units.length,"the page opened on an old publish and sent a ship");
  now += 100;
  game.update(roster,[{id:"export-no",type:"gate-refused",project:"Lab"}]);
  if (relay) step(4000);
  step();
  assert.equal(harbour.status().jobs.length,0,"a refused publish sent a ship");

  now += 100;
  game.update(roster,[event(1,"export",lab)]);
  if (relay) {
    for (let i=0;i<78;i++) step();
    assert.equal(harbour.status().jobs.length,0,"export ran ahead of the relay");
    for (let i=0;i<4;i++) step();
  } else step();
  assert.equal(harbour.status().jobs.length,1);
  now += 100;
  game.update(roster,[event(1,"export",lab)]);
  if (relay) step(4000);
  step();
  assert.equal(harbour.status().jobs.length,1,"the same publish sent two");
  const stages = new Set();
  let cargo, truck, biggest = 0;
  const boxes = () => { const out = []; mounted.traverse(o => { if (o.userData.cargo) out.push(o); }); return out; };
  until(() => units.length && !harbour.status().jobs.length && units.every(u => u.state === "rally"),"the export never finished",() => {
    assert.ok(units.length<=1 && harbour.status().ships.length<=1,"more than one truck or ship");
    const [job] = harbour.status().jobs, found = boxes();
    assert.ok(found.length<=1);
    if (job) stages.add(job.container);
    if (!units.length) return;
    truck ??= units[0];
    assert.equal(units[0],truck);
    if (!cargo) { cargo = found[0]; assert.equal(cargo.parent,truck.rig.bed,"the truck left its base empty"); }
    if (job) assert.equal(found[0],cargo);
    if (truck.state !== "rally" && truck.path?.[0] && Math.abs(truck.m.position.z-H.craneZ)<3.4 && truck.m.position.x>8)
      assert.ok(Math.abs(truck.m.scale.x-1)<.001,"truck changed size on the quay");
  });
  assert.deepEqual([...stages],["base","truck","crane","ship"].filter(s => stages.has(s)));
  for (const s of ["truck","crane","ship"]) assert.ok(stages.has(s),s+" missing");
  assert.ok(truck.m.position.distanceTo(rallyOf(nodes.get("Lab"),truck.slot))<.06,"empty truck missed its bay");
  assert.ok(!truck.freight && !truck.job);
  until(() => !harbour.status().ships.length,"the ship stayed on the map");
  assert.equal(boxes().length,0,"container left behind");

  // Arrivals and exports together on the real roads, and one export truck lost on the way.
  now += 100;
  game.update(roster,[event(2,"image",core),event(3,"export",edge),event(4,"image",lab),event(5,"export",core)]);
  if (relay) step(4000);
  step();
  assert.equal(harbour.status().jobs.length,4);
  now += 100;
  game.update(roster,[event(6,"export",lab)]);
  if (relay) step(4000);
  step();
  assert.equal(harbour.status().jobs.length,4,"a full harbour took another export");
  let killed = false, frames = 0;
  until(() => !harbour.status().jobs.length && units.every(u => u.state === "rally"),"mixed traffic never drained",() => {
    apart(harbour.status().ships);
    if (!killed) {
      const i = units.findIndex(u => u.freight && u.state === "quay" && !u.departure);
      if (i >= 0) { mounted.remove(units[i].m); units.splice(i,1); killed = true; }
    }
    if (!(frames++%200)) for (const view of ["harbour","overview"]) {
      if (view === "overview") room.overview(); else room.observe(10,1.23,23.4,5.1,1.12);
      biggest = Math.max(biggest,drawn());
    }
  });
  assert.ok(killed);
  if (room.tv) assert.ok(biggest<300000,"TV triangle budget "+biggest);
  console.log("One publish, one truck, one container and one ship. Mixed traffic drained. At most",Math.round(biggest),"triangles in view.");
  const state = JSON.stringify(roster);
  game.rehearse("export");
  step();
  assert.equal(harbour.status().jobs.length,1,"the rehearsal sent nothing");
  assert.equal(JSON.stringify(roster),state);
}
