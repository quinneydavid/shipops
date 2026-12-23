// Test speech timing independently of browser audio services or a lab connection.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createAirtime} from "../shipops/web/static/js/airtime.js";
import {createRadio} from "../shipops/web/static/js/frequency.js";

const {lines} = JSON.parse(readFileSync(new URL("../shipops/web/static/audio/voices.json",import.meta.url)));
let time = 1000, timers = [], fresh = true, project = {}, fetches = 0;
const heard = [], captions = [], external = [];
globalThis.window = globalThis;
globalThis.performance = {now:()=>time};
globalThis.setTimeout = (cb,delay) => { const t = {cb,at:time+delay}; timers.push(t); return t; };
globalThis.clearTimeout = token => { timers = timers.filter(t => t !== token); };
globalThis.fetch = async () => { fetches++; return {json:async()=>({line:"The crew is on standby."})}; };
const settle = () => new Promise(resolve => setImmediate(resolve));
async function pass(ms) {
  await settle();
  for (const end = time+ms;;) {
    const next = timers.filter(t => t.at <= end).sort((a,b) => a.at-b.at)[0];
    if (!next) { time = end; return; }
    clearTimeout(next);
    time = Math.max(time,next.at);
    next.cb();
    await settle();
  }
}
// Each voice takes three seconds.
let length = 3, cuts = 0;
const sound = {
  on:true, readLine:async key => lines[key], cutSpeech(){ cuts++; }, dropSpeech(){},
  speak(text,who,item) { heard.push([who,text]); if (length) item.playing(length); return true; },
};
const air = createAirtime();
function say(line,who,source,how={}){
  return radio.transmit(line,who,source,{...how,show:()=>captions.push([who,line])});
}
const radio = createRadio({air,sound,say,active:()=>fresh,project:()=>project});
function report(type, human="ROOK", source){
  const line = "Report on the current reading.";
  radio.report({project:"example",type},line,human==="VERA",source,say(line,human,source,{rank:"news"}));
}
radio.drill("check");
await pass(100);
assert.equal(heard.length,0,"live map must not rehearse");
window.__shipopsPreview = true;
radio.drill("check");
await pass(2900);
assert.equal(heard.length,1,"the second voice did not wait for the first");
await pass(9000);
assert.deepEqual(heard,[lines.rook,lines.vera,lines.intercept]);
assert.deepEqual(heard,captions);
radio.drill("signal");
await pass(100);
radio.drill("resume");
assert.equal(cuts,1,"ending a drill ends its line");
await pass(9000);
assert.equal(heard.length,4);
assert.equal(fetches,0);
window.__shipopsPreview = false;
await pass(61000);
// No machine, no machine voice, whatever the news is.
for (const [type,state] of [["ci-fail",{ci:"failing"}],["attack",{busyness:"overloaded"}],["needs",{needs_count:1}],
  ["tokens-empty",{rate_limited:true}],["tokens-critical",{pressure:"critical"}],["gate-refused",{}],["quota-reset",{pressure:"normal"}]]) {
  project=state;
  report(type,"VERA");
  await pass(61000);
  assert.ok(heard.at(-1)[0] !== "MACHINE" && !air.busy,type+" woke a machine");
}
// One in position speaks for its own reason, after the reporter.
let there = true;
const visit = why => radio.arrive({name:"example",why,there:()=>there});
const last = () => heard.at(-1);
const takes = key => [key,key+"b",key+"c"].map(k => lines[k][1]);
for (const [why,state,keys] of [["load",{},["contact"]],["ci",{},["failed"]],["login",{},["intercept","refused"]],["grid",{},["intercept"]],
  ["load",{rate_limited:true},["contact","empty"]],["load",{pressure:"critical"},["contact","critical"]],
  ["ci",{needs_count:1},["failed","approval"]],["tokens",{pressure:"critical"},["critical"]],
  ["tokens",{pressure:"empty"},["empty"]]]) {
  project=state;
  visit(why);
  await pass(61000);
  assert.equal(last()[0],"MACHINE");
  assert.ok(keys.flatMap(takes).includes(last()[1]),why+" said "+last()[1]);
}
visit("load"); await pass(30000);
const quiet = heard.length;
visit("load"); await pass(5000);
assert.equal(heard.length,quiet,"cooldown");
await pass(61000);
say("Report on the current reading.","ROOK");
visit("load"); await pass(3300);
assert.equal(last()[0],"ROOK","machine talked over the report");
await pass(200);
assert.equal(last()[0],"MACHINE");
// News no longer cuts a machine off. It speaks next.
await pass(1000);
say("Report on the current reading.","ROOK");
await pass(1500);
assert.equal(last()[0],"MACHINE");
await pass(1000);
assert.equal(last()[0],"ROOK");
assert.equal(cuts,1,"a started line was cut");
// It leaves, falls or waits too long: the line is dropped.
for (const drop of [() => { there=false; }, () => { fresh=false; }, () => radio.hold(), null]) {
  await pass(61000);
  length = drop ? 5 : 13;
  say("Report on the current reading.","ROOK");
  await pass(50);
  visit("load");
  await pass(50);
  const before=heard.length;
  drop?.();
  await pass(14000);
  assert.equal(heard.length,before,"a machine spoke after its moment");
  there=fresh=true;
}
length = 3;
project={};
report("deploy");
assert.ok(!radio.quiet,"a reply is still on its way");
await pass(4000);
assert.deepEqual(heard.at(-1),["VERA","The crew is on standby."]);
assert.equal(fetches,1);
await pass(5000);
assert.ok(radio.quiet);
let resolveColour;
const fetchColour=globalThis.fetch;
globalThis.fetch=()=>new Promise(resolve=>{resolveColour=resolve;});
report("deploy");
await pass(12100);
resolveColour({json:async()=>({line:"Late reply"})});
await pass(5000);
assert.equal(heard.at(-1)[0],"ROOK","late field commentary aired after its deadline");
globalThis.fetch=fetchColour;
// The TV mixer answers once it has the voice. Nobody starts before that.
let ready;
window.shipopsTvSay = async (line,who) => {
  external.push([who,line]);
  if (who === "ROOK") return new Promise(resolve => {ready=resolve;});
  return who === "HOLD" ? 0 : 3;
};
await pass(61000);
const count=heard.length;
say("Report on the current reading.","ROOK");
visit("load");
await pass(5000);
assert.equal(external.length,1,"reply waits for slow GPU");
ready(4);
await pass(4300);
assert.equal(external.length,1,"report still playing");
await pass(200);
assert.equal(external.at(-1)[0],"MACHINE");
radio.hold();
await pass(5000);
assert.equal(external.length,2,"a hold silenced a voice on air");
assert.equal(heard.length,count,"no duplicate Web Audio for a kiosk mixer");
// A voice still being fetched when the feed stops is dropped. The viewer's stop is heard at once.
say("Report on the current reading.","ROOK");
radio.hold();
assert.deepEqual(external.at(-1),["HOLD",""]);
ready(4); await pass(100);
assert.ok(!air.busy);
say("Report on the current reading.","VERA");
await pass(100);
radio.stop();
assert.deepEqual(external.at(-1),["STOP",""]);
// A late TV acknowledgement cannot relight the relay after a hold.
let pending, duration, role, decoded;
const relay = createRadio({
  air:createAirtime(), project:()=>null,
  sound:{cutSpeech(){},speak:(text,who,item)=>{ decoded=item.playing; return true; }},
  onAir:(who,seconds)=>{ role=who; duration=seconds; },
  offAir:()=>{ role=null; },
});
window.shipopsTvSay = async text => text && new Promise(resolve=>{pending=resolve;});
relay.transmit("Checking the link.","VERA");
relay.hold();
pending(5);
await settle();
assert.equal(role,null);
delete window.shipopsTvSay;
relay.transmit("Checking the link.","ROOK");
assert.equal(role,"ROOK");
decoded(4.1);
assert.equal(duration,4.1);
relay.stop();
decoded(5);
assert.equal(role,null);
console.log("Separate human reports, machine replies, TV routing, timing, relevance and cooldown passed.");

// Each situation has three reviewed takes. They rotate and then start over.
{
  const said = [], sound = {on:true, readLine:async key => lines[key], cutSpeech() {}, speak() {}};
  window.__shipopsPreview = true;
  const radio = createRadio({air:createAirtime(), sound, say:line => said.push(line), active:() => true, project:() => null});
  for (let i=0;i<4;i++) { radio.drill("intercept"); await settle(); }
  assert.deepEqual(said,["intercept","interceptb","interceptc","intercept"].map(key => lines[key][1]));
  for (const key of ["critical","empty","refill","approval","failed","contact","refused"])
    for (const take of ["","b","c"]) assert.equal(lines[key+take]?.[0],"MACHINE",key+take);
  radio.stop();
}
