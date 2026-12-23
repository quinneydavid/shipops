// Test the download's director without a renderer, speech service or feed.
import assert from "node:assert/strict";
import {createFieldTour} from "../shipops/web/static/js/tour.js";

let now = 0, timer, ended = 0, release;
globalThis.window = globalThis;
globalThis.performance = {now:()=>now};
globalThis.setTimeout = (fn, delay) => timer = {fn, at:now+delay};
globalThis.clearTimeout = t => { if (t === timer) timer = null; };
async function tick() {
  const {at,fn} = timer;
  now = at; timer = null; fn();
  await new Promise(resolve=>setImmediate(resolve));
}
const heard = [], seen = [], stopped = [];
const radio = {busy:false, stop:group => stopped.push(group)};
const sound = {on:true,
  readLine: async key => ["ROOK", key]};
const tour = createFieldTour({sound, radio,
  shots:[["base","Base",()=>{}], ["relay","Relay",()=>false], ["gate","Gate",()=>{}]],
  paint:i=>seen.push(i), say:text=>heard.push(text), finish:()=>ended++});
await tour.go(0);
assert.equal(stopped.length,0);
window.__shipopsPreview = true;
await tour.go(0);
radio.busy = true;
await tick(); await tick();
assert.deepEqual(heard,["base"]);
radio.busy = false;
await tick(); await tick();
assert.deepEqual(heard,["base","gate"]);
await tour.go(1); // Back skips an unavailable plot in the same direction.
assert.deepEqual(seen,[0,2,0]);
await tour.go(2);
await tick(); await tick();
assert.equal(tour.active,false);
assert.equal(ended,1);
sound.readLine = () => new Promise(resolve=>{release=resolve;});
const pending = tour.go(0);
tour.stop();
release(["VERA","late reply"]);
await pending;
assert.equal(timer,null);
assert.equal(heard.at(-1),"gate");
sound.readLine = async key => ["VERA",key];
await tour.go(0);
sound.on=false;
await tick();
assert.equal(ended,3);
// Only the guide's own lines and a drill may be ended by its buttons.
assert.deepEqual([...new Set(stopped)].sort(),["drill","tour"]);
assert.equal(timer,null);
console.log("Tour guard, timing, navigation, late replies and mute passed");
