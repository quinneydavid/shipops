// node tools/check_airtime.mjs. One voice at a time, and nobody is cut short.
// Two busy hours run through the real radio, desk, recap, mutter and sound
// modules, once for each way the War Room can make itself heard.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {registerHooks} from "node:module";
const root = new URL("../shipops/web", import.meta.url).href;
registerHooks({ resolve(spec, parent, next) { return next(spec.startsWith("/static/") ? root + spec : spec, parent); } });
const voices = JSON.parse(readFileSync(new URL(root+"/static/audio/voices.json")));
const seconds = new Map();
const lengthOf = name => {
  if (!seconds.has(name)) {
    const data = readFileSync(new URL(root+"/static/audio/"+name));
    // The unit replies are Opus, which always counts at 48 kHz.
    const rate = data.includes("OpusHead") ? 48000 : data.readUInt32LE(data.indexOf("vorbis")+11);
    seconds.set(name, Number(data.readBigUInt64LE(data.lastIndexOf("OggS")+6)) / rate);
    assert.ok(seconds.get(name) > 0 && seconds.get(name) < 40, name);
  }
  return seconds.get(name);
};
const MAX_WAIT = 12000, HOURS = 2;

// A clock that only moves when told to, with every timer on it.
let time = 0, serial = 0, jobs = [];
const at = (when, fn, every) => { const job = {when, fn, every, id:++serial}; jobs.push(job); return job; };
performance.now = () => time;
Date.now = () => 1766404800000 + time;
globalThis.setTimeout = (fn, ms = 0) => at(time+ms, fn);
globalThis.setInterval = (fn, ms) => at(time+ms, fn, ms);
globalThis.clearTimeout = globalThis.clearInterval = job => { if (job) { job.gone = true; jobs = jobs.filter(j => j !== job); } };
const settle = async () => { for (let i=0;i<12;i++) await null; };
async function run(until) {
  for (;;) {
    let next = null;
    for (const job of jobs) if (job.when <= until && (!next || job.when < next.when || (job.when === next.when && job.id < next.id))) next = job;
    if (!next) break;
    time = Math.max(time, next.when);
    if (next.every) next.when += next.every; else jobs.splice(jobs.indexOf(next), 1);
    next.fn();
    await settle();
  }
  time = until;
}
let seed = 9;
const random = Math.random = () => (seed = (Math.imul(seed,1664525)+1013904223) >>> 0) / 4294967296;

function el() {
  const parts = new Map(), node = {style:{setProperty(){}}, dataset:{}, children:[], className:"", innerHTML:"", textContent:"", hidden:false,
    classList:{add(){}, remove(){}, toggle(){}}, addEventListener(){}, setAttribute(){}, remove(){}, append(){}, appendChild(){},
    prepend(){}, querySelectorAll:() => [], firstChild:{style:{}}, lastChild:{remove(){}},
    querySelector(name) { if (!parts.has(name)) parts.set(name, el()); return parts.get(name); }};
  made.push(node);
  return node;
}
const made = [];
Object.assign(globalThis, {window:globalThis, document:{createElement:el, addEventListener(){}}, location:{hash:"",search:""}});
AbortSignal.timeout = () => undefined;

// Everything audible with words ends up here: when it began, when it was due
// to end and when it really did.
let spoken = [];
const air_ = (name, from, length) => { const v = {name, from, due:from+length, to:from+length}; spoken.push(v); return v; };
const param = () => ({value:0, cancelScheduledValues(){}, setValueAtTime(){}, linearRampToValueAtTime(){}, exponentialRampToValueAtTime(){}, setTargetAtTime(){}});
const WORDS = /^(ops|units|special|chatter|field|gateway)-/;
class AudioContext {
  sampleRate = 24000;
  get currentTime() { return time/1000; }
  createBuffer(_, n) { return {getChannelData:() => new Float32Array(n)}; }
  node() {
    return {connect(){}, gain:param(), Q:param(), frequency:param(), playbackRate:param(), threshold:param(), ratio:param(), pan:param(),
      addEventListener(_, fn) { this.done = [...(this.done || []), fn]; },
      start(t = 0, offset = 0, dur) {
        if (this.voice || this.loop) return;
        const from = Math.max(time, t*1000), length = (dur ?? (this.buffer?.duration ?? .2)/(this.playbackRate.value || 1))*1000;
        if (WORDS.test(this.buffer?.name)) this.voice = air_(this.buffer.name, from, length);
        this.job = at(from+length, () => { for (const fn of this.done || []) fn(); });
      },
      stop(t) { if (t !== undefined) return; if (this.voice && this.voice.due > time) this.voice.to = time; clearTimeout(this.job); }};
  }
  createGain() { return this.node(); } createOscillator() { return this.node(); } createDynamicsCompressor() { return this.node(); }
  createBiquadFilter() { return this.node(); } createWaveShaper() { return this.node(); } createBufferSource() { return this.node(); }
  createStereoPanner() { return this.node(); }
  async decodeAudioData(data) { return data; }
  resume() {}
}
window.AudioContext = AudioContext;
window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
const synth = window.speechSynthesis = {speaking:false, getVoices:() => [{lang:"en-GB",localService:true,name:"Daniel"}],
  cancel() { if (this.now && this.now.due > time) this.now.to = time; },
  speak(u) { const v = this.now = air_("browser", time, 400+u.text.length*65); at(v.due, () => u.onend()); }};
const gatewayLength = text => 600 + text.length*66;

const {createAirtime} = await import("/static/js/airtime.js");
const {createRadio} = await import("/static/js/frequency.js");
const {createSound} = await import("/static/js/sound.js");
const {createMutter, SCRIPT} = await import("/static/js/mutter.js");
const {createBroadcast} = await import("/static/js/broadcast.js");
const {createSegments} = await import("/static/js/recap.js");

// path: gateway (browser, or the TV's sound card), recordings (no gateway),
// mixer (the TV without a sound card).
async function busy(path) {
  time += 60000; jobs = []; spoken = []; made.length = 0;
  const begin = time;
  globalThis.fetch = async url => {
    if (url.startsWith("/api/tv/voice")) {
      await new Promise(r => at(time + 150 + random()*2500, r));
      if (path === "recordings") return {status:204, headers:{get:() => "none"}};
      const text = new URL(url, "https://war.example").searchParams.get("text");
      return {status:200, arrayBuffer:async () => ({name:"gateway-"+text, duration:gatewayLength(text)/1000})};
    }
    if (url.startsWith("/api/tv/colour")) {
      await new Promise(r => at(time + 300 + random()*6000, r));
      return {json:async () => ({line: random() < .8 ? "The crew is watching the gauges." : null})};
    }
    if (url.endsWith("voices.json")) return {json:async () => voices};
    const name = url.split("/").pop();
    return {arrayBuffer:async () => ({name, duration:lengthOf(name)})};
  };
  delete window.shipopsTvSay;
  if (path === "mixer") {
    // The page's side of tvrender.py: fetch, then append to what is still playing.
    let turn = 0, end = 0;
    window.shipopsTvSay = async (text, who) => {
      if (who === "HOLD") { turn++; return 0; }
      assert.notEqual(who, "STOP", "the page silenced the mixer");
      const mine = turn;
      await new Promise(r => at(time + 150 + random()*2500, r));
      if (mine !== turn || random() < .03) return 0;
      const from = Math.max(time, end), length = gatewayLength(text);
      end = from + length + 150;
      air_("mixer-"+text, from, length);
      return (from + length - time)/1000;
    };
  }
  const items = [], air = createAirtime({onWordless:() => bc.clear()});
  const ask = air.request;
  air.request = item => { item.asked = time; item.ahead = items.some(i => i.rank === "alert" && !["done","dropped"].includes(i.state)); items.push(item); return ask(item); };
  let fresh = true, calm = true;
  const names = ["Alpha","Bravo","Coast"], board = new Map(names.map(name => [name, {name, stage:"Building", dispatches:[{kind:"request"}]}]));
  const projectAt = name => board.get(name);
  const sound = createSound(air);
  const radio = createRadio({air, sound, say:(...a) => bc.say(...a), active:() => fresh, project:projectAt});
  const bc = createBroadcast(el(), {onSay:radio.transmit, onLine:radio.report, free:() => radio.quiet});
  const third = made.find(n => n.className === "bc-third"), who = third.querySelector(".who"), say = third.querySelector(".say");
  const segments = createSegments(el(), {on:true, say:bc.say, badge(){}, busy:() => radio.busy, review:() => bc.review(projectAt),
    has:name => board.has(name), board:() => [...board.values()], clear:() => calm && fresh});
  const second = () => Math.floor(Date.now()/1000);
  const mutter = createMutter({readLine:sound.readLine, say:bc.say, audible:() => sound.on || !!window.shipopsTvSay,
    calm:() => calm && fresh && !segments.active, quiet:() => radio.quiet, night:() => 0, squelch:() => sound.play("radio")});
  if (path !== "mixer") { sound.toggle(); await settle(); sound.cycleScore(); sound.cycleScore(); await settle(); }
  at(time+100, function frame() { air.tick(); at(time+100, frame); });
  let most = 0, checked = 0;
  // Two spells in three are busy, with a quarter of an hour's calm for the rest.
  const crowded = s => s % 2700 < 1800;
  for (let s=1;s<=HOURS*3600;s++) {
    const hectic = crowded(s), chance = p => hectic && random() < p;
    calm = !hectic || s % 2700 < 300;
    segments.sync(["attack","ci-fail","login"].map((type,i) => ({type, project:names[i], at:second()-9000+i*900})),
      {start:second()-5000, end:second()+5000, bases:names.map((project,i) => ({project,releases:i+1,merges:1}))}, "UTC");
    const report = type => {
      const project = names[Math.floor(random()*3)], p = board.get(project);
      segments.interrupt(time); mutter.interrupt(time);
      if (random() < .5) sound.announce(["attack","deploy","merge","ci-fail","login"][Math.floor(random()*5)]);
      bc.event({type, project, p, text:type, focus:false});
    };
    if (fresh) {
      if (chance(.03)) report(["ci-fail","budget","scan-blocked","gate-refused"][Math.floor(random()*4)]);
      if (chance(.06)) report(["deploy","merge","release","image","new"][Math.floor(random()*5)]);
      if (chance(.02)) bc.event({type:"health-failed", text:"Storage health check failed."});
      if (chance(.05)) sound.ack();
      if (chance(.02)) sound.intercept(2);
      if (chance(.05)) { const until = time + random()*20000; radio.arrive({name:"Alpha", why:"load", there:() => time < until}); }
      // Readings come and go under the lines that quote them.
      if (random() < .02) board.set("Bravo", {...board.get("Bravo"), dispatches:random() < .5 ? [] : [{},{}]});
      sound.setIntensity(hectic ? 1 : .05);
      segments.tick(time);
      mutter.tick(time);
      bc.review(projectAt);
      bc.tick({projects:[...board.values()], guided:segments.active});
    }
    if (s % 1700 === 1690) { fresh = false; radio.hold(); segments.interrupt(time); mutter.interrupt(time); sound.hold(); bc.tick({stale:true}); }
    if (s % 1700 === 60) fresh = true;
    await run(begin + s*1000);
    most = Math.max(most, air.waiting);
    // The bar shows the voice that is talking, or nothing under a voice without a caption.
    const live = air.live;
    if (live?.heard && live.caption) {
      assert.ok((say.textContent || time-live.startedAt < 100) && live.text.startsWith(say.textContent.replace("▒","")) && who.innerHTML.includes(live.who),
        `${path}: ${live.who} says "${live.text}" under "${say.textContent}"`);
      assert.notEqual(third.style.display, "none"); checked++;
    } else if (live?.heard && fresh) assert.equal(third.style.display, "none", path+": an old caption under another voice");
  }
  spoken.sort((a,b) => a.from-b.from);
  let gap = Infinity;
  for (let i=1;i<spoken.length;i++) {
    assert.ok(spoken[i].from >= spoken[i-1].to, `${path}: ${spoken[i].name} over ${spoken[i-1].name}`);
    gap = Math.min(gap, spoken[i].from-spoken[i-1].to);
  }
  for (const v of spoken) assert.equal(v.to, v.due, `${path}: ${v.name} was cut`);
  assert.ok(gap >= 200, `${path}: only ${gap} ms between voices`);
  assert.ok(most <= 8, `${path}: ${most} lines waiting`);
  const rank = r => items.filter(i => i.rank === r), heard = list => list.filter(i => i.heard);
  const waits = heard(rank("alert")).map(i => i.startedAt-i.asked), worst = Math.max(...waits);
  // The longest line on air, its pause, and no more: unless another alert was first.
  const direct = Math.max(...heard(rank("alert")).filter(i => !i.ahead).map(i => i.startedAt-i.asked));
  assert.ok(worst <= MAX_WAIT && direct <= 9000, `${path}: an alert waited ${direct} ms`);
  // An alert is only lost to three newer ones or to the stale limit.
  const lost = rank("alert").filter(i => i.state === "dropped").length;
  assert.ok(lost <= rank("alert").length*.05, `${path}: ${lost} of ${rank("alert").length} alerts dropped`);
  const mutters = new Set(Object.values(SCRIPT).flat(2).map(k => voices.lines[k][1]));
  const count = {alerts:waits.length, news:heard(rank("news")).length, replies:heard(rank("reply")).length, crew:heard(rank("crew")).length,
    machine:heard(rank("machine")).length, segments:heard(rank("segment")).length, mutters:heard(rank("mutter")).filter(i => mutters.has(i.text)).length,
    chatter:spoken.filter(v => v.name.startsWith("chatter-")).length};
  for (const [kind,n] of Object.entries(count)) if (!(path === "mixer" && (kind === "crew" || kind === "chatter"))) assert.ok(n > 0, `${path}: no ${kind}`);
  assert.ok(checked > 200);
  waits.sort((a,b) => a-b);
  console.log(`${path}: ${spoken.length} voices in ${HOURS} hours, none overlapped or cut, at least ${Math.round(gap)} ms apart. Alerts waited ${(waits[waits.length>>1]/1000).toFixed(1)} s in the middle, ${(direct/1000).toFixed(1)} s at most behind another kind of line and ${(worst/1000).toFixed(1)} s behind other alerts, ${lost} dropped. At most ${most} waiting.`, JSON.stringify(count));
}
for (const path of ["gateway","recordings","mixer"]) await busy(path);

// The order of a full desk, and the three ways a viewer can end a line.
{
  time += 60000; jobs = [];
  const air = createAirtime(), said = [], cuts = [];
  const line = (rank, extra = {}) => air.request({rank, caption:true, reading:3000, start(item) { said.push(rank); item.playing(2); },
    cut:() => cuts.push(rank), ...extra});
  const first = line("mutter", {wait:0});
  for (const rank of ["segment","machine","crew","reply","news","alert"]) line(rank);
  assert.equal(line("mutter", {wait:0}).state, "dropped", "a mutter queued");
  assert.ok(first.withdraw(), "a voice on air was withdrawn");
  await run(time+11900);
  assert.deepEqual(said, ["mutter","alert","news","reply","crew"]);
  await run(time+9000);
  assert.deepEqual(said.slice(5), [], "a stale line was spoken");
  // Five of a kind: the newest three stay.
  line("news"); const many = Array.from({length:5}, () => line("alert"));
  assert.deepEqual(many.map(i => i.state), ["dropped","dropped","waiting","waiting","waiting"]);
  // Its reading expires while it waits.
  let current = true;
  const waiting = line("crew", {valid:() => current});
  current = false; await run(time+2500);
  assert.equal(waiting.state, "dropped");
  // The feed stops: the voice finishes, nothing else starts.
  const live = air.live, before = said.length;
  air.hold(); await run(time+9000);
  assert.ok(live.state === "done" && said.length === before && !cuts.length);
  // A voice nobody has heard yet gives way to an alert. One on air does not.
  let cancelled = 0;
  const slow = line("machine", {start:item => item.expect(), cancel:() => cancelled++});
  const alert = line("alert");
  assert.ok(slow.state === "dropped" && cancelled === 1 && alert.heard);
  const drill = line("news", {group:"drill"});
  air.clear(item => item.group === "drill");
  assert.ok(drill.state === "dropped" && alert.state === "live" && !cuts.length);
  air.clear();
  assert.deepEqual(cuts, ["alert"]);
  // A gateway that never answers cannot hold the air for ever.
  line("news", {start:item => item.expect(), cancel(){}});
  await run(time+20100);
  assert.ok(air.free);
}
console.log("Rank order, stale and withdrawn lines, the waiting limit, holds and the viewer's stop passed.");
