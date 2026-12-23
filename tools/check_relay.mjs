// Exercise both field relay rigs in actual edge lots without a browser.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";

const base = new URL("../shipops/web/", import.meta.url);
registerHooks({ resolve(spec, parent, next) {
  if (spec === "three") spec = "/static/vendor/three.module.min.js";
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href,shortCircuit:true};
  return next(spec,parent);
}});
const T = await import("three");
const {GLTFLoader} = await import("/static/vendor/three-addons/loaders/GLTFLoader.js");
const {buildWorld} = await import("/static/js/world.js");
globalThis.self = globalThis;
globalThis.createImageBitmap = async () => ({width:128,height:128,close(){}});
const context = () => new Proxy({
  createImageData: (w,h) => ({data:new Uint8ClampedArray(w*h*4)}),
  createRadialGradient: () => context(), createLinearGradient: () => context(),
}, {get: (t,k) => t[k] ?? (() => {})});
globalThis.document = {createElement: () => ({getContext:context})};
const {ZONES} = await import("/static/js/war3d.js");

const loader = new GLTFLoader();
async function asset(name) {
  const b = readFileSync(new URL("static/models/"+name+".glb",base));
  return loader.parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.length),"");
}

const {allocateLots} = await import("/static/js/lots.js");
for (const low of [true,false]) {
  const suffix = low ? "-low" : "";
  const scene = new T.Scene(), zones = structuredClone(ZONES);
  const models = {relay:await asset("relay"+suffix),fieldworks:await asset("fieldworks"+suffix)};
  const world = buildWorld(scene,zones,{low,models});
  const edge = world.gates.edge;
  const site = world.supportSites.find(o => o.name === "Relay post");
  const yaw = site.getObjectByName("Azimuth"), dish = site.getObjectByName("Elevation");
  assert.equal(site.children[0].name,"comms");
  assert.equal(dish.parent,yaw);
  assert.ok(!site.visible && !world.transmit("ROOK",4));
  const lamps = new Set();
  let triangles = 0;
  site.traverse(o => {
    if (!o.isMesh) return;
    triangles += o.geometry.index.count/3;
    if (o.material.name === "On air") lamps.add(o.material);
  });
  assert.equal(lamps.size,1);
  const [lamp] = lamps;
  assert.ok(triangles <= (low ? 1000 : 10000));
  const lots = allocateLots(zones.edge,edge.x,["demo"],null,3);
  world.setLots("edge",lots);
  assert.ok(site.visible);
  const idle = [yaw.rotation.y,dish.rotation.x];
  const advance = dt => world.update(0,dt,5,edge);
  const bounds = () => {
    site.updateWorldMatrix(true,true);
    const local = site.matrixWorld.clone().invert(), box = new T.Box3();
    const head = new T.Box3(), point = new T.Vector3();
    site.traverse(o => {
      if (!o.isMesh) return;
      const pos = o.geometry.attributes.position, m = local.clone().multiply(o.matrixWorld);
      for (let i=0; i<pos.count; i++) {
        point.fromBufferAttribute(pos,i).applyMatrix4(m);
        box.expandByPoint(point);
        if (o.parent === dish) head.expandByPoint(point);
      }
    });
    assert.ok(box.min.x>=-3.81 && box.max.x<=3.81 && box.min.z>=-3.01 && box.max.z<=3.01);
    assert.ok(head.min.y>2.22 && head.max.x<.17, "dish inside cabin or ventilation deck");
    const floor = new T.Box3().setFromObject(site,true);
    assert.ok(floor.min.x>=edge.x+1.55 || floor.max.x<=edge.x-1.55);
    assert.ok(Math.abs(floor.min.y-zones.edge.top)<1e-5);
  };
  bounds();
  for (const time of [0,-1,NaN,Infinity]) assert.equal(world.transmit("ROOK",time),false);
  assert.equal(world.transmit("UNKNOWN",2),false);
  assert.equal(lamp.emissiveIntensity,0);
  const hues = new Set();
  for (const who of ["ROOK","MACHINE","VERA"]) {
    const before = yaw.rotation.y;
    assert.ok(world.transmit(who,1));
    assert.ok(lamp.emissiveIntensity>0);
    hues.add(lamp.emissive.getHex());
    advance(0);
    assert.equal(yaw.rotation.y,before);
    for (let i=0; i<19; i++) { advance(.05); bounds(); }
    assert.ok(Math.abs(yaw.rotation.y-before)>.14 && Math.abs(dish.rotation.x-idle[1])>.08);
    assert.ok(lamp.emissiveIntensity>0);
  }
  assert.equal(hues.size,3);
  advance(.05);
  assert.equal(lamp.emissiveIntensity,0);
  advance(5);
  assert.ok(Math.abs(yaw.rotation.y-idle[0])<1e-6 && Math.abs(dish.rotation.x-idle[1])<1e-6);
  world.transmit("VERA",4);
  advance(.4);
  world.stopTransmission();
  assert.equal(lamp.emissiveIntensity,0);
  world.transmit("ROOK",4);
  advance(.4);
  world.setLots("edge",{...lots, holders:lots.lots.map((_,i)=>String(i))});
  assert.ok(!site.visible && !world.transmit("VERA",1));
  world.setLots("edge",lots);
  assert.deepEqual([yaw.rotation.y,dish.rotation.x],idle);
  assert.equal(lamp.emissiveIntensity,0);
  console.log({low,triangles,channels:hues.size});
}
