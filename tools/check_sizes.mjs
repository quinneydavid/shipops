// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --sizes
import assert from "node:assert/strict";

// A truck must look like a truck beside a person, in every place both can be
// seen, and must keep that size while it drives. The second half follows
// full-size trucks around bases that have a standard plot for every project.
const site = (name, runs_on, i) => ({name,runs_on,stage:"Building",power:"ON",state:"active",busyness:"busy",percent:95,
  provider:"claude",harness:"claude",agents:8,agents_waiting:0,ci:"passing",pipeline:{live:"passed"},
  tier:["artillery","standard","scout"][i%3],commits_today:12,vcpu:32,memory_gib:64});
export const roster = ["core","edge","vm-only","yard"].flatMap(on => Array.from({length:8}, (_,i) => site(on+" "+i,on,i)));

export function checkSizes(T, mounted, zones, game, room, relay, advance, models, assets) {
  const {units,nodes,react,squads,world,cars,harvesters,harbour,baysOf,rallyOf} = room;
  let now = Date.now()+1000, id = 0;
  Date.now = () => now;
  room.speed(relay ? 8 : 4);
  const step = ms => { now += ms; advance(ms); };
  const v = new T.Vector3();
  const bounds = m => { m.updateWorldMatrix(true,true); return new T.Box3().setFromObject(m,true); };
  function solid(root) {
    const box = new T.Box3();
    root.updateWorldMatrix(true,true);
    root.traverseVisible(m => { if (m.isMesh && !m.material?.transparent) box.union(new T.Box3().setFromObject(m,true)); });
    return box;
  }
  // The real footprint of a turning truck. Its bounding box would claim the corners it never reaches.
  const local = new Map(), axes = [new T.Vector2(1,0), new T.Vector2(0,1)];
  function footprint(u) {
    if (!local.has(u)) {
      const yaw = u.m.rotation.y, at = u.m.position.clone();
      u.m.rotation.y = 0; u.m.position.set(0,0,0);
      const b = bounds(u.m), s = u.m.scale.x;
      local.set(u,[b.min.x/s,b.max.x/s,b.min.z/s,b.max.z/s]);
      u.m.rotation.y = yaw; u.m.position.copy(at); u.m.updateWorldMatrix(true,true);
    }
    const [x0,x1,z0,z1] = local.get(u), s = u.m.scale.x, sin = Math.sin(u.m.rotation.y), cos = Math.cos(u.m.rotation.y);
    const at = (x,z) => new T.Vector2(u.m.position.x+s*(x*cos+z*sin),u.m.position.z+s*(z*cos-x*sin));
    return {points:[at(x0,z0),at(x1,z0),at(x1,z1),at(x0,z1)], axes:[new T.Vector2(cos,-sin),new T.Vector2(sin,cos)]};
  }
  const ground = b => ({points:[new T.Vector2(b.min.x,b.min.z),new T.Vector2(b.max.x,b.min.z),
    new T.Vector2(b.max.x,b.max.z),new T.Vector2(b.min.x,b.max.z)], axes});
  const span = (o,a) => { const d = o.points.map(p=>p.dot(a)); return [Math.min(...d),Math.max(...d)]; };
  const touch = (a,b) => [...a.axes,...b.axes].every(axis => {
    const [p,q] = span(a,axis), [r,s] = span(b,axis);
    return q > r && s > p;
  });
  const event = (type,p,more) => ({id:"size-"+(++id),type,project:p.name,at:now/1000,...more});
  function poll(events = []) { game.update(roster,events); step(relay ? 4000 : 50); }
  poll();
  for (let i=0;i<24;i++) step(50);
  const all = [...nodes.values()];
  assert.ok(all.every(n => n.lot.scale > .5799), "a lot shrank");
  assert.ok(zones.north1, "no forward base");

  // --- sizes, read from the loaded scene. Figures stand on y = 0 in their models.
  const people = {}, vehicles = {};
  const tall = k => new T.Box3().setFromObject(assets[k].scene,true).max.y;
  const person = (name, height) => { people[name] = Math.max(people[name] || 0, height); };
  mounted.updateMatrixWorld(true);
  const lot = all[0].lot.scale, limbs = new Map(), matrix = new T.Matrix4();
  for (const kind of ["soldier","officer","worker"]) assets[kind].scene.traverse(o => { if (o.isMesh) limbs.set(o.geometry,kind); });
  mounted.traverseVisible(o => {
    const kind = o.isInstancedMesh && limbs.get(o.geometry);
    if (!kind) return;
    for (let i=0;i<o.count;i++) {
      o.getMatrixAt(i,matrix);
      person(kind+" ("+(o.name || o.parent.name || "crowd")+")",
        tall(kind)*v.setFromMatrixScale(matrix.premultiply(o.matrixWorld)).y);
    }
  });
  assert.ok(Object.keys(people).filter(k => k.startsWith("soldier")).length >= 2,"no soldiers at the bases or the front");
  for (const n of all) for (const w of n.workers.children) if (!w.userData.drone)
    person("engineer at a base",tall("worker")*w.children[0].getWorldScale(v).y);
  // These come out only for a reading. Their factors are SIZE in officers.js,
  // size in damage.js and the wall guards in assaults.js.
  person("staff officer",tall("officer")*assets.officer.scale*.82*lot);
  person("repair crew",tall("worker")*assets.worker.scale*.875*lot);
  const guard = +String(models.assaults).match(/models\.soldier\.scale \* (\.\d+)/)[1];
  person("soldier on the wall",tall("soldier")*assets.soldier.scale*guard);
  const tallest = Math.max(...Object.values(people));

  function vehicle(name, root, scale) {
    const rest = root.clone(true);
    rest.position.set(0,0,0); rest.rotation.set(0,0,0); rest.scale.setScalar(1); rest.traverse(o => { o.visible = true; });
    const size = solid(rest).getSize(new T.Vector3());
    const kind = size.z < 1.6 ? "jeep" : root.getObjectByName("Canvas") ? "truck" : root.getObjectByName("Turret") ? "armour" : "carrier";
    scale ??= root.getWorldScale(v).y;
    const key = name+", "+kind, old = vehicles[key];
    vehicles[key] = [Math.min(old?.[0] ?? Infinity,size.y*scale),Math.min(old?.[1] ?? Infinity,size.z*scale)];
  }
  const {ROAD_SCALE,vehicleScale,haulScale} = models.bays, rig = kind => models.models.VEHICLES[kind](0xffffff,{models:assets}).root;
  for (const kind of ["truck","apc","tank"]) {
    vehicle("parked at a base",rig(kind),vehicleScale(all[0].lot));
    vehicle("lift, road and column",rig(kind),ROAD_SCALE);
  }
  vehicle("harbour road",rig("truck"),haulScale({x:14,z:8},harbour.center));
  vehicle("under the crane",rig("truck"),haulScale(harbour.center,harbour.center));
  vehicle("build queue",rig("truck"),models.queues.TRUCK.scale/.30);   // drawn from the bare model, see truck() in models.js
  for (const car of cars) vehicle("patrol",car.g);
  for (const n of all) {
    const berth = n.stores?.group.children[0].children.find(o => !o.isMesh);
    if (berth) vehicle("stores bay",berth);
  }
  for (const group of [...world.motorPools,...world.supportSites]) for (const child of group.children)
    if (/^$/.test(child.name) && child.getObjectByName("Body")) vehicle("motor pool and sites",child,child.scale.y*.87*lot);
  const row = (name,h,l) => name.padEnd(36)+h.toFixed(3)+(l ? "  "+l.toFixed(3) : "");
  if (process.argv.includes("--list")) {
    for (const [k,h] of Object.entries(people)) console.log(row(k,h));
    for (const [k,[h,l]] of Object.entries(vehicles)) console.log(row(k,h,l));
  }
  for (const [name,[height,length]] of Object.entries(vehicles)) {
    const long = name.endsWith("jeep") ? 1.7 : name.startsWith("stores") ? 2.2 : 2.5;
    assert.ok(height >= tallest*1.4,name+" is the height of a person: "+height.toFixed(3)+" beside "+tallest.toFixed(3));
    assert.ok(length >= tallest*long,name+" is too short: "+length.toFixed(3)+" beside "+tallest.toFixed(3));
  }

  // --- room to drive. Boxes of everything that stands on a lot, people included.
  const fixed = [];
  for (const n of all) for (const part of n.g.children) {
    if (part === n.workers || !part.visible) continue;
    part.traverseVisible(m => {
      if (!m.isMesh || m.material?.transparent) return;
      const box = bounds(m);
      if (!box.isEmpty() && box.max.y > n.g.position.y+.12) fixed.push([n,n.p.name+" "+(m.name || m.parent.name),box]);
    });
  }
  const orders = [];
  for (const zone of Object.keys(zones)) {
    const list = all.filter(n => n.zone === zone).sort((a,b) => a.lot.z-b.lot.z || a.lot.x-b.lot.x);
    orders.push(...new Set([list[0],list.at(-1)]));
  }
  for (const n of orders) react("deploy",n.p);
  const busy = orders[1];
  react("image",busy.p); react("image",orders.at(-1).p);
  const trips = new Set(), carried = new Set(), sizes = new Map();
  let fastest = 0, frame = 1;
  if (process.argv.includes("--list")) return;
  for (;frame<=16000;frame++) {
    if (!(frame%300)) game.update(roster, frame === 1200 ? [event("harvest",orders[2].p,{amount:1})] : []);
    step(50);
    const seen = [], rig = harvesters.active?.m?.g, bison = rig?.visible && solid(rig);
    for (const u of units) {
      const last = sizes.get(u), scale = u.m.scale.x;
      if (last) fastest = Math.max(fastest,Math.abs(scale/last-1));
      sizes.set(u,scale);
      const parked = u.state === "rally", box = parked && u.box || bounds(u.m);
      u.box = parked ? box : null;
      const label = u.n.zone+" "+u.n.p.name+" bay "+u.slot+" "+u.state+" at "+frame;
      if (u.state === "unload") trips.add(u.convoy);
      if (u.cargo) carried.add(u);
      const foot = footprint(u), hits = b => box.intersectsBox(b) && touch(foot,ground(b));
      if (bison) assert.ok(!hits(bison),label+" touched a Bison");
      for (const [o,b,f] of seen) assert.ok(!box.intersectsBox(b) || !touch(foot,f),label+" touched "+o+" "+[...foot.points,...f.points].map(p=>p.toArray().map(k=>k.toFixed(2))).join(" "));
      seen.push([label,box,foot]);
      if (parked && last === scale && u.settled) continue;
      u.settled = parked;
      for (const [,what,b] of fixed) assert.ok(!hits(b),label+" touched "+what);
      for (const f of squads.figures) if (f.state !== "aboard" && f.unit !== u) {
        const half = .13*f.n.lot.scale;
        assert.ok(f.at.x+half < box.min.x || f.at.x-half > box.max.x || f.at.z+half < box.min.z || f.at.z-half > box.max.z,
          label+" touched a soldier of "+f.n.p.name);
      }
      for (const n of all) if (Math.abs(n.g.position.x-u.m.position.x)<4 && Math.abs(n.g.position.z-u.m.position.z)<4)
        for (const w of n.workers.children) assert.ok(!hits(solid(w)),label+" touched the crew of "+n.p.name);
    }
    if (trips.size===orders.length && carried.size>=2 && !harbour.status().jobs.length && units.every(u=>u.state==="rally")) break;
  }
  assert.equal(trips.size,orders.length,"a deployment never unloaded");
  assert.ok(units.every(u=>u.state==="rally"),"a truck never parked");
  assert.ok(carried.size>=2,"no pickup");
  for (const u of units) {
    assert.ok(u.slot<baysOf(u.n).count && u.m.position.distanceTo(rallyOf(u.n,u.slot))<.05);
    assert.equal(u.m.scale.x,ROAD_SCALE);
  }
  // Per second of scene time, which is a second on screen at normal speed. It was over 100% before.
  const rate = fastest/(.05*(relay ? 8 : 4))*100;
  assert.ok(rate<13,"a truck changed size by "+rate.toFixed(0)+"% in a second");
  console.log(`People up to ${tallest.toFixed(2)}, ${Object.keys(vehicles).length} vehicle uses. ${orders.length} deployments and ${carried.size} pickups cleared standard plots in ${frame} ticks. Fastest size change ${rate.toFixed(1)}% a second.`);
}
