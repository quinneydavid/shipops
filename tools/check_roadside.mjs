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

const {buildWorld} = await import("/static/js/world.js");
const {createLife} = await import("/static/js/life.js");
const {ZONES} = await import("/static/js/war3d.js");

const loader = new GLTFLoader();
async function load(name) {
  const b = readFileSync(new URL("static/models/"+name+".glb",base));
  return loader.parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.length),"");
}
const vector = () => new THREE.Vector3();
const testNear = (a,b) => assert.ok(a.distanceTo(b)<1e-5, a.toArray()+" != "+b.toArray());
// Expected centres of the light pools on the asphalt.
const throws = [[-6.9,-1],[-5.1,3.4],[-6,-2.9],[14.6,-1.1],[11.6,4.5],[-14.6,-2.25],[-14.6,1.15],
  [13.3,-3.5],[-26,3.9],[-21.6,3.9],[-17.2,3.9],[-12.8,3.9],[-8.4,3.9],[16.5,-1.1],[20.9,-1.1],
  [25.3,-1.1],[29.7,-1.1],[-31,3.9]];
const models = {};
for (const name of ["rover","carrier","tank","apc","helicopter","helipad"]) {
  models[name] = await load(name+"-low");
}
for (const [suffix,budget] of [["",800],["-mid",400],["-low",150]]) {
  const scene = new THREE.Scene();
  models.streetlight = await load("streetlight"+suffix);
  models.swift = await load("swift"+suffix);
  let triangles=0;
  for (const m of [models.streetlight, models.swift]) {
    m.scene.traverse(o => { if (o.isMesh) triangles += o.geometry.index.count/3; });
  }
  assert.ok(triangles <= budget);
  const world = buildWorld(scene,structuredClone(ZONES),{low:suffix==="-low", models});
  const {streetlight} = models, mast = streetlight.scene.getObjectByName("Mast");
  const lens = streetlight.scene.getObjectByName("Lens");
  const poles = scene.children.find(o=>o.geometry===mast.geometry);
  const bulbs = scene.children.find(o=>o.geometry===lens.geometry);
  const halo = scene.children.find(o=>o.isInstancedMesh && o.renderOrder===3);
  const pool = world.pools[0];
  for (const o of [poles,bulbs,pool]) {
    assert.ok(o.isInstancedMesh);
    assert.equal(o.count,throws.length);
  }
  assert.equal(bulbs.material,world.bulbM);
  const pos = mast.geometry.attributes.position, p = vector();
  for (let i=0; i<pos.count; i++) {
    p.fromBufferAttribute(pos,i);
    assert.ok(p.y>=0 && Math.abs(p.z)<=.081);
    if (p.y<2.25) assert.ok(Math.abs(p.x)<=.081,"post encroaches on road");
  }
  for (let i=0; i<throws.length; i++) {
    const [x,z] = throws[i], a = new THREE.Matrix4(), b = new THREE.Matrix4();
    poles.getMatrixAt(i,a);
    const post = vector().setFromMatrixPosition(a);
    for (const [name,gate] of Object.entries(world.gates)) {
      // From the inside lift to the foot of the ramp, including its kerbs.
      const along = (post.z-gate.z)*Math.sign(gate.z-ZONES[name].z);
      assert.ok(along<0 || along>4 || Math.abs(post.x-gate.x)>1.1,
        "streetlight blocks "+name+" gate at "+post.toArray());
    }
    bulbs.getMatrixAt(i,b);
    const centre = vector().setFromMatrixPosition(b);
    testNear(centre,vector().set(.56,2.46,0).applyMatrix4(a));
    assert.ok(Math.abs(centre.y-2.31)<1e-5);
    pool.getMatrixAt(i,b);
    testNear(vector().setFromMatrixPosition(b),vector().set(x,-.1,z));
    assert.ok(world.heightAt(x,z)<-.1,"lamp pool buried at "+[x,z]);
    testNear(vector().setFromMatrixPosition(b),vector().set(.6,.05,0).applyMatrix4(a));
    halo.getMatrixAt(i,b);
    testNear(vector().setFromMatrixPosition(b),centre.setY(2.3));
  }
  const life = createLife(scene,{models,groundAt:(x,z)=>world.heightAt(x,z)});
  const birds = scene.children.filter(o => o.getObjectByName("WingL"));
  assert.equal(birds.length,12);
  const [leader] = birds;
  const wing = leader.getObjectByName("WingL"), opposite = leader.getObjectByName("WingR");
  testNear(wing.position,vector().set(.019,.007,0));
  testNear(opposite.position,vector().set(-.019,.007,0));
  const day = {night:0,wet:false};
  life.update(0,.03,day);
  const origin = leader.position.clone(), turn = wing.rotation.z;
  const axis = leader.getObjectByName("Swift").getWorldDirection(vector());
  life.update(.17,.17,day);
  const motion = leader.position.clone().sub(origin);
  assert.ok(axis.dot(motion.setY(0).normalize())>.999,"bird is flying sideways");
  assert.ok(birds.every(b => b.visible));
  assert.ok(Math.abs(wing.rotation.z-turn)>.0001 || Math.abs(wing.rotation.z)>.3);
  assert.equal(wing.rotation.z,-opposite.rotation.z);
  life.update(.34,.17,{night:1,wet:false});
  assert.ok(birds.every(b=>!b.visible));
  life.update(.51,.17,{night:0,wet:true});
  assert.ok(birds.every(b=>!b.visible));
  life.update(.68,.17,day);
  assert.ok(birds.every(b=>b.visible));
  life.update(.85,.17,day,1);
  assert.ok(birds.every(b=>!b.visible), "swifts obscure service crew");
  life.update(1.02,.17,day,10);
  assert.ok(birds.every(b=>b.visible), "swifts missing on return to overview");
  console.log({suffix, triangles, lamps:pool.count, birds:birds.length});
}
console.log("Lamp placement and clearance, weather and wing pivots passed.");
