// Node 22.15+ can run the production Three.js modules without a GPU or a web server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
const base = new URL("../shipops/web/", import.meta.url);
registerHooks({ resolve(spec, parent, next) {
  if (spec === "three") spec = "/static/vendor/three.module.min.js";
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href, shortCircuit:true};
  return next(spec, parent);
}});
const THREE = await import("three");
const {GLTFLoader} = await import("/static/vendor/three-addons/loaders/GLTFLoader.js");
// Stub the terrain texture canvas. Use the actual map geometry and GLB loader.
const context = () => new Proxy({
  createImageData: (w,h) => ({data: new Uint8ClampedArray(w*h*4)}),
  getImageData(x,y,w,h) { return this.createImageData(w,h); },
  createRadialGradient: () => context(), createLinearGradient: () => context(),
}, {get: (target,key) => target[key] ?? (() => {})});
globalThis.document = {createElement: () => ({getContext: context})};

const {createHarbour} = await import("/static/js/harbour.js");
const {truck, Mover} = await import("/static/js/models.js");
const {buildWorld, HARBOUR: H} = await import("/static/js/world.js");
const {ZONES} = await import("/static/js/war3d.js");
const loader = new GLTFLoader();
const V = (x=0,y=0,z=0) => new THREE.Vector3(x,y,z);
const models = {};
for (const suffix of ["", "-mid", "-low"]) {
  for (const name of ["feeder","container","quay","gantry","carrier"]) {
    const bytes = readFileSync(new URL("static/models/"+name+suffix+".glb",base));
    const model = await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset+bytes.length), "");
    models[name] = model;
    let triangles = 0;
    model.scene.traverse(o => { if (o.isMesh) triangles += o.geometry.index.count / 3; });
    if (name !== "carrier") {
      console.log(name + suffix, triangles);
      if (suffix === "-low") assert.ok(triangles < 2500);
    }
  }
  const cargo = new THREE.Box3().setFromObject(models.container.scene);
  assert.ok(cargo.min.y > -.001 && Math.abs(cargo.max.y - .5) < .001);
  assert.ok(cargo.max.x < .27 && cargo.max.z < .6);
  for (const name of ["Trolley","Spreader","Ropes"]) assert.ok(models.gantry.scene.getObjectByName(name));
}

// Submit four simultaneous pushes. Trucks reach the terminal in reverse
// order, forcing three boxes to be staged before the last can go direct.
const scene = new THREE.Scene();
const world = buildWorld(scene, structuredClone(ZONES), {low:true, models:{quay:models.quay}});
const jobs = [], units = [], staged = new Set(), loaded = [], docked = [];
let now = 0;
const harbour = createHarbour(scene, world, {
  models, team: () => 0x15cccc, alive: u => !u.gone,
  truck(job) {
    if (!jobs.includes(job)) jobs.push(job);
    if (now < (4-job.id)*7) return null;
    const rig = truck(0x15cccc,{models,cargo:"flat"}), m = rig.root;
    m.position.copy(harbour.entry);
    scene.add(m);
    const mover = new Mover(m,{maxSpeed:2.6,accel:1.8,turn:2,brake:1.4});
    const u = {job, rig, m, mover, atSpot:true, path:[harbour.entry]};
    units.push(u);
    return u;
  },
  docked(job) { docked.push(job.id); },
  loaded(job,u) {
    assert.equal(job.container.parent,u.rig.bed);
    assert.ok(job.container.getWorldPosition(V()).distanceTo(V(9.75,H.y+.455,H.craneZ)) < .001);
    assert.ok(scene.getObjectByName("Spreader").position.y > 1.9);
    loaded.push(job.id);
    u.path = harbour.exit();
  },
});
for (let i = 1; i <= 4; i++) assert.ok(harbour.arrive({}, {name:"build-"+i}, "v1"));
assert.equal(harbour.arrive({}, {name:"overflow"}),false);
const dt = 1/30;
for (let frame=0; frame<15000; frame++) {
  now = dt*frame;
  harbour.update(now,dt);
  for (const job of jobs) {
    const p = job.container.getWorldPosition(V());
    if (job.where === "apron") {
      staged.add(job.id);
      assert.ok(Math.abs(p.y-H.y) < .001);
    }
    if (job.previous) assert.ok(p.distanceTo(job.previous) < .2, "container teleported");
    job.previous = p;
    assert.ok(job.container.getWorldScale(V()).distanceTo(V(1,1,1)) < .0001);
  }
  const ships = harbour.status().ships;
  for (let i=0;i<ships.length;i++) for (let j=0;j<i;j++) {
    assert.ok(Math.abs(ships[i].z-ships[j].z)>=5.4 || Math.abs(ships[i].x-ships[j].x)>1.55, "hull overlap");
  }
  for (const u of units) {
    if (u.gone) continue;
    const reached = u.mover.step(u.path[0],dt);
    const p = u.m.position;
    p.y = world.heightAt(p.x,p.z);
    u.rig.update(dt,u.mover.v);
    if (u.job.loaded && reached) {
      u.path.shift();
      if (!u.path.length) u.gone = true;
    }
    u.atSpot = !u.job.loaded && reached;
    // Sample the swept rectangular vehicle envelope, including both bumpers.
    for (const x of [-.4,.4]) for (const z of [-.99,0,1.21]) {
      const q = u.m.localToWorld(V(x,0,z));
      assert.ok(q.z < H.z1 && q.x < 14.66 && q.x > 8.1, "truck off lane "+q.toArray());
      for (const leg of H.legX) assert.ok(Math.abs(q.x-leg) > .17 || Math.abs(q.z-H.craneZ)>1.5, "gantry collision");
      if (Math.abs(q.z-H.craneZ)<.59) assert.ok(q.x < 10.48 || q.x > 12.22, "truck crosses set-down bays");
    }
    for (const v of units) if (u !== v && !v.gone) {
      assert.ok(Math.abs(v.m.position.x-p.x)>.84 || Math.abs(v.m.position.z-p.z)>2.2, "queue collision "+p.toArray()+" vs "+v.m.position.toArray());
    }
  }
  if (units.length===4 && units.every(u => u.gone) && !ships.length) break;
}
assert.deepEqual(docked,[1,2,3,4]);
assert.deepEqual([...staged],[1,2,3]);
assert.deepEqual(loaded,[4,3,2,1]);
assert.deepEqual(harbour.status(),{jobs:[],ships:[],crane:"idle"});
console.log("Four simultaneous arrivals, reverse loading, vehicle clearance and cargo continuity passed");
