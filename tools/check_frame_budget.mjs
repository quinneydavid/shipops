// Check the packed weather buffer and bounded effect recycling without a GPU.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

const base = new URL("../shipops/web/", import.meta.url);
registerHooks({ resolve(spec, parent, next) {
  if (spec === "three") spec = "/static/vendor/three.module.min.js";
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href,shortCircuit:true};
  return next(spec,parent);
}});
const T = await import("three");
globalThis.document = {
  createElement: () => ({getContext: () => ({
    createRadialGradient: () => ({addColorStop(){}}), fillRect(){}
  })})
};
const {createEnvironment} = await import("/static/js/env.js");
const {createFX} = await import("/static/js/fx.js");
const {remaining} = await import("/static/js/harvest.js");
assert.equal(remaining({quota:{}}),null);
assert.equal(remaining({quota:{day:{used_percentage:75},month:{used_percentage:22}}}),.25);
assert.equal(remaining({quota:{month:{used_percentage:0}}}),1);

const scene = new T.Scene();
scene.background = new T.Color();
scene.fog = new T.Fog();
const world = {pavement:[],clouds:[],pools:[],bulbM:{}};
const env = createEnvironment(scene,new T.DirectionalLight(),new T.HemisphereLight(),world,{low:true});
const rain = scene.children.find(o => o.isPoints && o.geometry.attributes.position.count === 5000);
const pos = rain.geometry.attributes.position;
assert.equal(pos.usage,T.DynamicDrawUsage);
const data = pos.array;
data.fill(10);
data[1] = .001; // Only the first drop should recycle.
const random = Math.random;
try {
  Math.random = () => .25;
  env.setOverride({kind:"drizzle",hour:14});
  env.update(0,.1);
  assert.equal(rain.geometry.drawRange.count,1750);
  assert.deepEqual(data.slice(0,3),new Float32Array([-30,40,-25]));
  const wind = env.wind();
  assert.deepEqual(data.slice(3,6),new Float32Array([10+wind.x*.6,8.6,10+wind.z*.6]));
  assert.equal(data[1750*3+1],10);
  env.setWeather({precip:10});
  env.setOverride({kind:"storm",hour:13});
  env.update(1,.1);
  assert.equal(rain.geometry.drawRange.count,5000);
  assert.equal(data[4999*3+1],Math.fround(7.2));
  const version = pos.version;
  env.setOverride({kind:"clear",hour:13});
  env.update(2,.1);
  assert.equal(pos.version,version);
  assert.equal(rain.visible,false);
  assert.equal(pos.array,data);
} finally { Math.random = random; }

const timers = [], schedule = globalThis.setTimeout;
try {
  globalThis.setTimeout = callback => timers.push(callback);
  const effects = new T.Scene(), fx = createFX(effects,()=>{},true);
  const from = new T.Vector3(), to = new T.Vector3(0,0,6);
  const first = type => effects.children.find(o => o[type]);
  fx.tracer(from,to,0xff9900);
  const tracer = first("isGroup"), muzzle = first("isSprite");
  const line = tracer.children[0];
  let disposals = 0;
  for (const resource of [line.geometry,muzzle.geometry,line.material,muzzle.material])
    resource.addEventListener("dispose",()=>disposals++);
  fx.update(.1);
  assert.equal(line.position.z,3);
  assert.equal(muzzle.parent,null);
  fx.update(.11);
  assert.equal(tracer.parent,null);
  timers.shift()();
  assert.equal(first("isSprite"),muzzle);
  assert.ok(muzzle.position.equals(to));
  fx.update(.09);
  // A second shot must reset the recycled transform, colour, size and fade.
  muzzle.material.opacity = .2;
  fx.tracer(to,from,0x33ffcc);
  assert.equal(first("isGroup"),tracer);
  assert.equal(first("isSprite"),muzzle);
  assert.equal(muzzle.material.opacity,1);
  assert.equal(muzzle.scale.x,.35);
  assert.equal(line.position.z,0);
  assert.equal(line.material.color.getHex(),0x33ffcc);
  timers.shift()();
  fx.update(.5);
  assert.equal(disposals,0);
  // Overflow must not hide simultaneous effects or destroy shared geometry.
  for (let i=0; i<50; i++) fx.tracer(from,to);
  assert.equal(effects.children.filter(o=>o.isGroup).length,50);
  assert.equal(new Set(effects.children.filter(o=>o.isGroup).map(o=>o.children[0].geometry)).size,1);
  while (timers.length) timers.shift()();
  fx.update(1);
  assert.ok(effects.children.every(o=>o.isLight));
  fx.flare(from);
  fx.update(1.2);
  assert.equal(effects.children.filter(o=>o.isSprite).length,14);
  fx.update(1);
  assert.ok(effects.children.every(o=>o.isLight));
} finally { globalThis.setTimeout = schedule; }
console.log("Weather buffer, quota windows, tracer reuse, simultaneous bursts and flare retirement passed.");
