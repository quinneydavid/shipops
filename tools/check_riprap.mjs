// Load both Blender kits against the actual bridge, road and water surfaces.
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
const {buildWorld, HARBOUR} = await import("/static/js/world.js");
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

for (const low of [true,false]) {
  const suffix = low ? "-low" : "";
  const scene = new T.Scene(), bridge = await asset("bridge"+suffix);
  const models = {riprap:await asset("riprap"+suffix), asphalt:await asset("asphalt")};
  const world = buildWorld(scene,structuredClone(ZONES),{low,bridge,models});
  scene.updateMatrixWorld(true);
  const bounds = new T.Box3().setFromObject(bridge.scene);
  const water = scene.children.find(o => o.material?.name === "Water");
  assert.ok(water);
  const road = scene.getObjectByName("Carriageway").geometry;
  const paving = [];
  function triangles(g, matrix, visit) {
    const point = i => new T.Vector3().fromBufferAttribute(g.attributes.position,g.index.getX(i)).applyMatrix4(matrix);
    for (let i=0; i<g.index.count; i+=3) visit(new T.Triangle(point(i),point(i+1),point(i+2)));
  }
  triangles(road,scene.getObjectByName("Carriageway").matrixWorld, t => paving.push(t));
  let faces = 0;
  const beds = [];
  for (const name of ["Slate","Gneiss","Shale","Rush","Rescue"]) {
    const obj = scene.getObjectByName(name);
    assert.ok(obj?.geometry.attributes.color,name);
    assert.equal(!!obj.isInstancedMesh,name!=="Rescue");
    const stone = !["Rescue","Rush"].includes(name);
    if (stone) assert.ok(world.pavement.includes(obj.material));
    for (let i=0; i<(obj.count ?? 1); i++) {
      const matrix = new T.Matrix4();
      if (obj.isInstancedMesh) obj.getMatrixAt(i,matrix);
      matrix.premultiply(obj.matrixWorld);
      const b = new T.Box3();
      triangles(obj.geometry,matrix,t => {
        faces++;
        for (const p of [t.a,t.b,t.c]) b.expandByPoint(p);
        for (const y of [water.position.y,water.position.y+.015]) {
          assert.ok([t.a,t.b,t.c].some(p => Math.abs(p.y-y)>.0001),name+" coplanar with water");
        }
      });
      assert.ok(!b.intersectsBox(bounds),name+" inside bridge");
      assert.ok(b.max.z < HARBOUR.z0-3,name+" obstructs basin");
      assert.ok(b.max.x < 2.0 || b.min.x > 7.0,name+" blocks channel");
      assert.ok(!paving.some(t => b.intersectsTriangle(t)),name+" in road");
      if (stone) {
        assert.ok(b.min.y < water.position.y && b.max.y > water.position.y);
        assert.ok(!beds.some(other => b.intersectsBox(other)),name+" overlaps next bed");
        beds.push(b);
      }
    }
  }
  assert.equal(beds.length,9);
  assert.ok(faces < (low ? 5000 : 12000));
  console.log({low,faces,beds:beds.length});
}
