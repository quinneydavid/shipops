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

// Exercise the real GLB pivots and instance transforms, without WebGL or a feed connection.
const {BARRACKS, createBarracks, queueOf} = await import("/static/js/barracks.js");
const {buildWorld} = await import("/static/js/world.js");
const {ZONES} = await import("/static/js/war3d.js");
const {createDesk} = await import("/static/js/operations.js");

const loader = new GLTFLoader();
async function load(name) {
  const b = readFileSync(new URL("static/models/"+name+".glb",base));
  const m = await loader.parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.length), "");
  const size = new THREE.Box3().setFromObject(m.scene).getSize(new THREE.Vector3());
  return {scene:m.scene, clips:m.animations, scale:.8/size.y};
}
const scene = new THREE.Scene(), world = buildWorld(scene,structuredClone(ZONES),{low:true});
for (const {x,z,w,d} of [BARRACKS]) {
  for (let i=-w/2;i<w/2;i+=.25) for (let j=-d/2;j<d/2;j+=.25) {
    assert.equal(world.heightAt(x+i,z+j),BARRACKS.y,"uneven foundation");
  }
  assert.ok(z+d/2 < -3.1 && x-w/2 > ZONES.edge.x+ZONES.edge.w/2);
}
for (const low of [true,false]) {
  const models = { barracks:await load(low ? "barracks-low" : "barracks"),
    worker:await load(low ? "engineer-low" : "engineer-mid") };
  const yard = createBarracks(scene,models,() => new THREE.Group(),world.bulbM);
  const {figures,bays,picks} = yard;
  const batches = picks[0].children.filter(o => o.isInstancedMesh);
  function assertCount(n) {
    assert.equal(figures.length,n);
    for (const b of batches) assert.equal(b.count,n);
  }
  const report = [
    {id:0,platform:"linux",busy:99,online:100,queued:34},
    {id:1,platform:"windows",slots:3,busy:2,warm:1,starting:1,units:[],waiting:[]},
  ];
  yard.sync(report,100,0);
  assertCount(0);
  report.push({id:2,platform:"macos",
    units:[{id:7,state:"preparing"},{id:7,state:"preparing"},{id:6,state:"failed"},{id:-2,state:"running"}],
    waiting:[7,7,"PRIVATE",-1,1.5]});
  report.push({id:3,platform:"PRIVATE",units:[{id:1,state:"running"}]});
  yard.sync(report,100,0);
  // Only VMs get an engineer. The request is a truck behind the bay (queues.js).
  assertCount(1);
  assert.equal(yard.pick(batches[0],0).title,"macOS · VM #7");
  assert.equal(bays.get("macos").status,"1 VM · 1 queued request");
  assert.equal(bays.get("linux").status,"34 queued requests · Full list in Operations");
  const first = figures[0];
  const advance = () => { for(let i=0;i<90;i++) yard.update(1/30,4,12); };
  advance();
  assert.equal(first.z,.47);
  const reordered = [{id:0,platform:"macos",units:[{id:7,state:"running"}],waiting:[]}];
  yard.sync(reordered,100,12);
  assertCount(1);
  assert.equal(figures[0],first);
  assert.equal(first.z,.47,"a repeated reading restarted the walk");
  advance();
  assert.equal(first.z,1.29);
  const pose = batches.map(b => Array.from(b.instanceMatrix.array.slice(0,16)));
  yard.update(.18,4,20);
  assert.ok(batches.some((b,i) => pose[i].some((v,j) => v!==b.instanceMatrix.array[j])), "work rig frozen");
  assert.ok(yard.update(1/30,4,100));
  assertCount(0);
  assert.equal(bays.get("macos").signal.emissive.getHex(),0);
  yard.sync(reordered,100,105);
  assertCount(0);
  const long = [...bays.keys()].map((platform,id) => ({
    platform,id,units:Array.from({length:25},(_,i) => ({id:id*100+i,state:"running"})),
    waiting:Array.from({length:50},(_,i) => 1000+id*100+i),
  }));
  yard.sync(long,1000,106);
  advance();
  assertCount(18);
  const places = new Set(figures.map(u => u.x+","+u.z));
  assert.equal(places.size,18,"overlapping assignments");
  // The running pose reaches for the keyboard. Check the complete tool and
  // limb envelope against the upright screen and the two adjacent lanes.
  const part = new THREE.Matrix4(), bounds = new THREE.Box3();
  for (let tick=0; tick<26; tick++) {
    yard.update(.05,4,110+tick);
    bounds.makeEmpty();
    for (const batch of batches) {
      batch.getMatrixAt(0,part);
      batch.geometry.computeBoundingBox();
      bounds.union(batch.geometry.boundingBox.clone().applyMatrix4(part));
    }
    assert.ok(bounds.max.z < 1.635 && bounds.min.y > -.02);
    assert.ok(bounds.min.x > figures[0].x-.255 && bounds.max.x < figures[0].x+.255);
  }
  for (const bay of bays.values()) {
    assert.equal(yard.pick(bay.g),bay);
    assert.match(bay.status,/25 VMs · 50 queued requests · Full list/);
  }
  const desk = createDesk(String);
  desk.sync([],[],{},{pools:long},1000);
  assert.match(desk.render("Runners"),/VM #224/);
  assert.match(desk.render("Runners"),/#1249/);
  let tris = 0;
  picks[0].traverse(o => { if (o.isMesh) tris += o.geometry.index.count/3 * (o.isInstancedMesh?o.count:1); });
  if (low) assert.ok(tris < 31000 && batches.length <= 14);
  console.log({low,tris,crewDraws:batches.length});
  const empty = [{id:0, platform:"macos"}], mac = bays.get("macos");
  const jobs = ["ci-job-start","ci-job-end","ci-job-start","ci-job-end"].map((type,i) =>
    ({id:"run."+i, type, platform:"macos", unit:94}));
  yard.sync(empty,1000,148,jobs);
  yard.sync(empty,1000,149,jobs);
  assertCount(0);
  for (const word of ["started","finished","started","finished"]) {
    assert.equal(mac.status, "macOS · VM #94 · Job " + word);
    yard.update(1.61,4,149);
  }
  assert.equal(mac.status,"No individual records");
  assert.equal(mac.signal.emissive.getHex(),0);
  yard.sync(empty,1000,149,[{...jobs[0],id:"run.5"}]);
  assert.equal(yard.update(.1,4,1000),true);
  assert.equal(mac.cues.length,0);
  yard.sync(undefined,1000,150);
  assertCount(0);
  assert.ok([...bays.values()].every(b => b.status === "No reading"));
}
// Listed requests, a longer true total, a bare count, and no reading at all.
const rows = (...list) => queueOf(list.map((p,id) => ({id,platform:"macos",...p})),"macos");
assert.deepEqual(rows({slots:2,waiting:[4,4,9,-1,"x"]}),{ids:[4,9],total:2});
assert.deepEqual(rows({slots:2,waiting:[4],waiting_total:300},{queued:5,waiting:[]}),{ids:[4],total:305});
assert.deepEqual(rows({slots:2,waiting:[]}),{ids:[],total:0});
assert.deepEqual(rows({platform:"linux",waiting:[]}),{ids:[],total:0});
assert.equal(rows({waiting:[]}),null,"a failed reading became an empty queue");
assert.equal(queueOf(undefined,"macos"),null);
assert.equal(queueOf([],"macos"),null);
console.log("Runner identity, choreography, freshness, overflow and placement passed.");
