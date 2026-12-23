// Run with node tools/check_sound.mjs. Simulate the WebAudio clock and late TTS responses.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createAirtime} from "../shipops/web/static/js/airtime.js";

const file = path => readFileSync(new URL("../shipops/web/static/" + path, import.meta.url));
const voices = JSON.parse(file("audio/voices.json"));
const extra = [...voices.undertow];
assert.ok(extra.reduce((total, name) => total + file("audio/" + name).length, 0) < 550000);
for (const name of [...voices.machine, ...voices.score, ...extra]) {
  const data = file("audio/" + name);
  assert.equal(data.toString("ascii", 0, 4), "OggS");
  const samples = data.readBigUInt64LE(data.lastIndexOf("OggS")+6);
  if (voices.score.includes(name)) assert.equal(samples, 480000n);
  if (voices.undertow.includes(name)) assert.equal(samples, 768000n);
  // One plain passing remark, short enough for a camera cut.
  if (voices.machine.includes(name)) assert.ok(samples > 24000n && samples < 96000n, name);
}
let crewBytes = 0;
for (const [name, frames] of [["radio", 11040n], ["breaker", 23520n], ["warning", 20160n]]) {
  const data = file("audio/" + voices.crew[name]);
  crewBytes += data.length;
  assert.equal(data.toString("ascii", 0, 4), "OggS");
  const header = data.indexOf("vorbis");
  assert.ok(header > 0);
  assert.equal(data[header + 10], 1);
  assert.equal(data.readUInt32LE(header + 11), 24000);
  assert.equal(data.readBigUInt64LE(data.lastIndexOf("OggS") + 6), frames);
}
assert.ok(crewBytes < 24000);

const {createSound} = await import("data:text/javascript;base64," + file("js/sound.js").toString("base64"));
const sources = [], pans = [], spoken = [];
function param() {
  return { value: 0, cancelScheduledValues() {}, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {},
    setTargetAtTime(v) { this.target = v; } };
}
function node() {
  return { connect(out) { this.out = out; }, gain: param(), Q: param(), frequency: param(), playbackRate: param(),
    threshold: param(), ratio: param(), start(t) { this.startTime = t; sources.push(this); },
    stop() { this.stopped = true; this.ended?.(); }, addEventListener(_, handler) { this.ended = handler; } };
}
let context;
const decoded = [];
class AudioContext {
  constructor() { context = this; }
  sampleRate = 24000;
  createBuffer(_, frames) { return {getChannelData: () => new Float32Array(frames)}; }
  currentTime = 1;
  createGain = node;
  createOscillator = node;
  createDynamicsCompressor = node;
  createBiquadFilter = node;
  createWaveShaper = node;
  createBufferSource = node;
  createStereoPanner() { const n = node(); n.pan = param(); pans.push(n); return n; }
  async decodeAudioData(name) { decoded.push(name); return {name, duration: 2}; }
  resume() {}
}
globalThis.window = globalThis;
window.AudioContext = AudioContext;
window.SpeechSynthesisUtterance = class {};
window.speechSynthesis = { getVoices: () => [{lang:"en", localService:false}], cancel() {}, speak(x) { spoken.push(x); }};
let finish;
globalThis.fetch = async url => url.includes("/api/tv/voice") ? new Promise(resolve => { finish = resolve; })
  : { json: async () => voices, arrayBuffer: async () => url.split("/").pop() };

// The page clock and the audio clock run together.
let elapsed = 0;
performance.now = () => elapsed*1000;
const air = createAirtime();
const pass = seconds => { elapsed += seconds; context.currentTime += seconds; air.tick(); };
const sound = createSound(air);
sound.cue("radio");
assert.equal(context, undefined);
sound.intercept(0);
assert.equal(sources.length, 0);
await sound.audition();
const [bed, stress, intercept] = sources;
assert.deepEqual(sources.map(s => s.buffer.name), [...voices.score, voices.machine[0]]);
assert.equal(bed.startTime, stress.startTime);
assert.ok(bed.loop && stress.loop);
assert.equal(stress.out.gain.target, 0);
sound.setIntensity(1);
assert.ok(stress.out.gain.target > 0);
sound.intercept(0);
assert.equal(sources.length, 3);
sound.play("ready", 55, 1);
assert.equal(sources.length, 3);
sound.play("ready", 8, -.6);
assert.equal(pans[0].pan.value, -.6);
assert.ok(sources[3].out.out.gain.value < .6);
assert.ok(voices.undertow.every(f => !decoded.includes(f)));
assert.equal(sound.cycleScore(), "Undertow");
await new Promise(resolve => setImmediate(resolve));
const [depth, turbine] = sources.slice(-2);
assert.deepEqual([depth.buffer.name, turbine.buffer.name], voices.undertow);
assert.ok(depth.loop && turbine.loop && bed.stopped && stress.stopped);
assert.equal(depth.startTime, turbine.startTime);
assert.ok(turbine.out.gain.target > 0);
pass(6.1);
const before = sources.length;
sound.intercept(33);
assert.equal(sources.length, before);
sound.intercept(3);
assert.equal(sources.at(-1).buffer.name, voices.machine[1]);
assert.ok(sources.at(-1).out.gain.value < intercept.out.gain.value);
pass(6.1);
sound.intercept(0);
assert.equal(sources.at(-1).buffer.name, voices.machine[2]);
assert.equal(sound.cycleScore(), "Breakbeat");
assert.ok(depth.stopped && turbine.stopped);
assert.equal(sound.cycleScore(), "Off");
assert.equal(sound.cycleScore(), "Shortwave");
assert.deepEqual(sources.slice(-2).map(s => s.buffer.name), voices.score);
const switches = sources.length;
assert.equal(sound.cycleScore(), "Undertow");
sound.speak("radio", "ROOK");
sound.toggle();
assert.ok([bed, stress, intercept].every(s => s.stopped));
await new Promise(resolve => setImmediate(resolve));
assert.equal(sources.length, switches);
finish({ status: 200, arrayBuffer: async () => "late" });
await sound.audition();
await new Promise(resolve => setImmediate(resolve));
assert.ok(!sources.some(s => s.buffer?.name === "late"));
window.__shipopsPreview = true;
sound.speak("local only");
await new Promise(resolve => setImmediate(resolve));
assert.deepEqual(spoken, []);
assert.ok(voices.undertow.every(f => decoded.filter(name => name === f).length === 1));
assert.equal(sources.filter(s => voices.machine.includes(s.buffer?.name)).length, 4);
const beforeCrew = sources.length;
for (const d of [-1, NaN, 33]) sound.cue("warning", d);
sound.cue("unrecognised", 1);
assert.equal(sources.length, beforeCrew);
for (const name of ["radio", "breaker", "warning"]) {
  const file = voices.crew[name];
  sound.cue(name);
  sound.cue(name, 2);
  assert.equal(sources.at(-1).buffer.name, file);
  assert.equal(decoded.filter(x => x === file).length, 1);
}
assert.equal(sources.length, beforeCrew + 3);
const near = sources.at(-1);
context.currentTime += 7;
sound.cue("warning");
assert.equal(sources.at(-1), near);
context.currentTime += 1;
sound.cue("warning", 12);
const far = sources.at(-1);
assert.ok(far.out.gain.value < near.out.gain.value);
sound.hold();
assert.ok(far.stopped);
sound.cue("breaker");
const contact = sources.at(-1);
assert.equal(contact.buffer.name, voices.crew.breaker);
sound.toggle();
assert.ok(contact.stopped);
context.currentTime += 10;
sound.cue("radio");
assert.equal(sources.at(-1), contact);
console.log("Shortwave and Undertow stems, score switching, radio rotation, crew cues, camera mix, mute and delayed speech passed.");

// A controller without an installed browser voice can still play scripted
// lines from the download. Real reports always try the gateway first.
const voiceRequests = [];
const flush = () => new Promise(resolve => setImmediate(resolve));
globalThis.fetch = async url => {
  if (url.startsWith("/api/")) {
    voiceRequests.push(new URL(url,"https://war.example").searchParams);
    return {status:200,arrayBuffer:async()=>"gpu"};
  }
  return {json:async()=>voices,arrayBuffer:async()=>url.split("/").pop()};
};
sound.toggle();
const [machine,reply] = await sound.readLine("empty");
sound.speak(reply,machine);
await flush();
assert.equal(sources.at(-1).buffer.name,"field-empty.ogg");
assert.equal(voiceRequests.length,0);
const intercepted = sources.at(-1);
window.__shipopsPreview = false;
sound.speak("We have a release at Atlas.","ROOK");
await flush();
assert.ok(!intercepted.stopped,"a report cut a voice off");
assert.equal(sources.at(-1).buffer.name,"gpu");
assert.ok(sources.at(-1).startTime >= intercepted.startTime+2,"two voices at once");
// A stalled feed lets the voice finish. Leaving a drill or the page does not.
sound.hold();
assert.ok(!intercepted.stopped && !sources.at(-1).stopped);
sound.cutSpeech();
assert.ok(intercepted.stopped && sources.at(-1).stopped);
sound.speak(reply,machine);
await flush();
assert.equal(sources.at(-1).buffer.name,"gpu");
assert.deepEqual(voiceRequests.map(q=>q.get("who")),["ROOK","MACHINE"]);
assert.equal(voiceRequests.at(-1).get("text"),reply);
sound.hold();
globalThis.fetch = async url => url.startsWith("/api/") ?
  {status:204,headers:{get:()=>"none"}} : {arrayBuffer:async()=>url.split("/").pop()};
sound.speak(reply,machine);
await flush();
assert.equal(sources.at(-1).buffer.name,"field-empty.ogg");
sound.toggle();
assert.ok(sources.at(-1).stopped);
// Unit replies and the base computer share the same air.
sound.toggle();
await flush();
pass(60);
const calls = () => sources.filter(s => /^(units|ops)-/.test(s.buffer?.name));
const earlier = calls().length;
sound.ack();
sound.announce("deploy");
assert.equal(calls().length,earlier+1,"the base computer talked over a unit");
pass(2.2); assert.equal(calls().length,earlier+1);
pass(.4); air.tick(); assert.equal(calls().length,earlier+2);
sound.ack();
assert.equal(calls().length,earlier+2);
sound.announce("merge"); pass(8.1);
sound.toggle();
assert.ok(!air.busy);
console.log("Gateway first, matched offline audio, one voice at a time and the viewer's stop passed.");
