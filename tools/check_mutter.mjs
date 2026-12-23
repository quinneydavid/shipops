// node tools/check_mutter.mjs, and in the scene: check_scene.mjs Token-Wars.html tv --mutter
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";
import {createAirtime} from "../shipops/web/static/js/airtime.js";
import {SCRIPT, RHYTHM, createDeck, createMutter} from "../shipops/web/static/js/mutter.js";

const audio = new URL("../shipops/web/static/audio/", import.meta.url);
const {lines} = JSON.parse(readFileSync(new URL("voices.json", audio)));
const seeded = seed => () => (seed = (Math.imul(seed,1664525)+1013904223) >>> 0) / 4294967296;

function checkScript() {
  const parts = Object.values(SCRIPT).flat(2), texts = parts.map(key => lines[key]?.[1]);
  assert.deepEqual(parts.slice().sort(), Object.keys(lines).filter(k => k.startsWith("mutter")).sort());
  assert.equal(new Set(texts).size, parts.length);
  assert.equal(new Set(Object.values(SCRIPT).map(m => m.length)).size, 1, "every mood needs as many lines");
  for (const key of parts) {
    const [who, text] = lines[key];
    assert.equal(who, "MACHINE");
    assert.ok(text.split(/\s+/).length <= 13, text);
    // Nothing measured these lines. No figures, names, places to fill in or news words.
    assert.doesNotMatch(text, /\d|[{}<>$@/]|[A-Z]{2,}/, text);
    assert.doesNotMatch(text, /\b(release|deploy|merge|pull request|commit|build|check|login|quota|limit|cluster|storage|project|percent|today|yesterday)\w*\b/i, text);
  }
  // Heard at once and short: five seconds, or under eight with the pause of a two-part line.
  let bytes = 0;
  const seconds = key => {
    const data = readFileSync(new URL(`field-${key}.ogg`, audio));
    bytes += data.length;
    assert.equal(data.toString("ascii",0,4), "OggS");
    return Number(data.readBigUInt64LE(data.lastIndexOf("OggS")+6)) / 24000;
  };
  let longest = 0;
  for (const {keys} of Object.values(SCRIPT).flat().map(keys => ({keys}))) {
    const each = keys.map(seconds), total = each.reduce((a,b) => a+b) + (keys.length-1) * 2;
    for (const s of each) longest = Math.max(longest,s);
    assert.ok(Math.max(...each) < 5.5 && total < 8, `${keys} takes ${total.toFixed(1)} s`);
  }
  assert.ok(bytes / parts.length < 50000, "clips larger than the others");
  return {parts: parts.length, longest, bytes};
}

// Hours of a quiet board, one second at a time, through the real airtime.
async function hours(count, {night = false, seed = 5} = {}) {
  let time = 0;
  const keep = [performance.now, globalThis.setTimeout, globalThis.clearTimeout];
  performance.now = () => time;
  globalThis.setTimeout = () => 0; globalThis.clearTimeout = () => {};
  const state = {audible:true, calm:true}, said = [], air = createAirtime(), random = seeded(seed);
  const say = (text, who, source, how) => air.request({...how, who, text, caption:true, reading:3000,
    start(item) { said.push({at:time, text}); item.playing(3.5); }});
  const mutter = createMutter({readLine: async key => lines[key], say, audible:() => state.audible, calm:() => state.calm,
    quiet:() => air.free, night:() => night ? 1 : 0, random});
  const step = async seconds => {
    for (let i=0;i<seconds;i++) { time += 1000; air.tick(); mutter.tick(time); await null; await null; await null; }
  };
  try { return await count({state, said, air, mutter, step, get time() { return time; }}); }
  finally { [performance.now, globalThis.setTimeout, globalThis.clearTimeout] = keep; }
}
const firsts = Object.entries(SCRIPT).flatMap(([mood,takes]) => takes.map(keys => [lines[keys[0]][1], mood]));
const moodOf = new Map(firsts);

async function checkRhythm() {
  const rates = [];
  for (const night of [false,true]) await hours(async h => {
    await h.step(60);
    assert.equal(h.said.length, 0, "it spoke in the first minute");
    await h.step(8*3600);
    const opens = h.said.filter(s => moodOf.has(s.text)), gaps = opens.slice(1).map((s,i) => (s.at-opens[i].at)/1000);
    const most = night ? 450 : 300;
    assert.ok(Math.min(...gaps) >= (night ? 180 : 120) && Math.max(...gaps) <= most+15, `gaps ${Math.min(...gaps)}-${Math.max(...gaps)}`);
    assert.ok(new Set(gaps.map(g => Math.round(g/10))).size > 8, "it keeps a beat");
    for (let i=0;i+27<opens.length;i+=28) assert.equal(new Set(opens.slice(i,i+28).map(s => s.text)).size, 28, "a line came back early");
    for (let i=1;i<opens.length;i++) assert.notEqual(moodOf.get(opens[i].text), moodOf.get(opens[i-1].text), "one mood twice in a row");
    assert.ok(h.said.length > opens.length, "no second part was heard");
    rates.push(opens.length/8);
  }, {night});
  assert.ok(rates[0] > 14 && rates[0] < 20 && rates[1] < rates[0]*.8, String(rates));
  for (let seed=1;seed<200;seed++) {
    const deal = createDeck(seeded(seed)), cards = Array.from({length:84}, () => deal());
    for (let i=1;i<84;i++) assert.notEqual(cards[i].mood, cards[i-1].mood);
    for (let i=0;i<84;i+=28) assert.equal(new Set(cards.slice(i,i+28).map(c => c.keys[0])).size, 28);
  }
  return rates;
}

async function checkSilence() {
  await hours(async h => {
    for (const what of ["calm","audible"]) {     // an attack or a stale feed, and sound off
      h.state[what] = false;
      const before = h.said.length;
      await h.step(3*3600);
      assert.equal(h.said.length, before, "it spoke without " + what);
      h.state[what] = true;
      await h.step(4);
      assert.equal(h.said.length, before, "it spoke the moment things calmed down");
      await h.step(900);
      assert.ok(h.said.length > before);
    }
    // Others keep talking: it never queues and never takes the air.
    let refused = 0;
    const others = [];
    for (let i=0;i<3600;i++) {
      if (i%4 === 0) others.push(h.air.request({rank:"news", caption:true, start:item => item.playing(3.4)}));
      const before = h.said.length;
      await h.step(1);
      refused += h.said.length-before;
      assert.ok(h.air.waiting <= 2);
    }
    assert.equal(refused, 0, "it broke into a busy hour");
    assert.ok(others.slice(0,-1).every(o => o.state === "done"));
    // News arrives in the middle of a mutter. The sentence is finished, the
    // news is next, and a second part is dropped.
    await h.step(30);
    let cut = 0, paired = 0;
    for (let i=0;i<40;i++) {
      const before = h.said.length;
      while (h.said.length === before) await h.step(1);
      const live = h.air.live, second = Object.values(SCRIPT).flat().find(keys => lines[keys[0]][1] === live.text)?.[1];
      if (second) paired++;
      h.mutter.interrupt(h.time);
      const news = h.air.request({rank:"alert", caption:true, start:item => item.playing(4)});
      assert.equal(news.state, "waiting");
      await h.step(9);
      assert.equal(live.state, "done"); assert.equal(news.state, "done");
      assert.ok(news.startedAt - live.startedAt <= 4500);
      if (second && h.said.at(-1).text === lines[second][1]) cut++;
      await h.step(12);
    }
    assert.ok(paired > 3 && cut === 0, "a second part followed the news");
  });
}

// The real scene: who may set it off, and what a viewer sees.
export async function checkMutter(game, room, {caption, station}, zones, tv, relay, advance) {
  const {mutter, air, target, territory, raiders, env, sound} = room;
  const texts = new Set(Object.values(SCRIPT).flat(2).map(key => lines[key][1]));
  // Next year: the game has already started on the real clock, and its time must never run backwards.
  let now = Date.parse(new Date().getUTCFullYear() + 1 + "-12-22T14:32:00Z"), polled = 0, id = 0, stopped = false, extra = {};
  Date.now = () => now;
  globalThis.__shipopsPreview = false;
  const heard = [];
  globalThis.shipopsTvSay = async (line, who) => { if (line) heard.push({who, line}); return line ? 3 : 0; };
  sound.readLine = async key => lines[key];
  const base = {stage:"Building",power:"ON",state:"active",busyness:"idle",percent:95,ci:"passing",runs_on:"core",login:"ok"};
  const poll = (events = []) => game.update([{...base,name:"Alpha",...extra,probe_at:now/1000},{...base,name:"Bravo",runs_on:"edge",probe_at:now/1000}],
    events.map(e => ({id:"mutter-"+(++id),...e})), {tz:"Europe/Amsterdam"}, now);
  const step = async (seconds, until) => {
    for (let t=0;t<seconds*1000;t+=100) {
      if (!stopped && polled <= 0) { poll(); polled = 10000; }
      now += 100; polled -= 100; advance(100);
      if (t%500 === 0) await new Promise(r => setImmediate(r));
      if (until?.()) return true;
    }
    return false;
  };
  const ours = () => heard.filter(h => texts.has(h.line));
  now += 1000;
  await step(58);
  assert.equal(ours().length, 0, "it spoke in the first minute");
  let looked = 0, intercepted = 0;
  for (let i=0;i<8;i++) {
    const before = ours().length;
    assert.ok(await step(700, () => ours().length > before), "a quiet board stayed silent");
    await step(1.5);
    assert.match(station.innerHTML, /MACHINE <small>INTERCEPTED/); intercepted++;
    assert.equal(station.style.background, "#fda5c1");
    if (mutter.look) { await step(2.5); assert.ok(target.distanceTo(territory.center) < 3, "the camera missed the machines' ground"); looked++; }
    await step(12);
    assert.equal(caption.textContent, "", "a mutter stayed on screen after its voice");
    assert.ok(!mutter.look);
  }
  assert.ok(looked > 0 && looked < intercepted, `looked ${looked} times of ${intercepted}`);
  // Heavy load brings machines to the base. The muttering stops until it is over.
  extra = {busyness:"overloaded",load:9};
  poll([{type:"attack",project:"Alpha"}]); polled = 10000;
  await step(8);
  let before = ours().length;
  await step(900);
  assert.ok(raiders.length || room.worst, "no attack to be quiet for");
  assert.equal(ours().length, before, "it muttered during an attack");
  extra = {}; polled = 0;
  assert.ok(await step(1500, () => ours().length > before), "it never came back after the attack");
  // A stalled feed: silence, whatever is due.
  await step(12);
  stopped = true; await step(60); before = ours().length;
  assert.ok(game.stale);
  await step(900);
  assert.equal(ours().length, before, "it muttered on a stale feed");
  // No sound at all.
  stopped = false; polled = 0; delete globalThis.shipopsTvSay;
  const spoken = [];
  sound.speak = text => { spoken.push(text); return false; };
  await step(900);
  assert.ok(!spoken.some(text => texts.has(text)), "it muttered with the sound off");
  assert.ok(!air.busy || !texts.has(air.live?.text));
  console.log(`Muttering: ${intercepted} intercepts on a quiet board, ${looked} with a look at the machines' ground. Silent in an attack, on a stale feed and with sound off.`);
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const script = checkScript(), rates = await checkRhythm();
  await checkSilence();
  console.log(`${script.parts} mutter clips, longest ${script.longest.toFixed(1)} s, ${Math.round(script.bytes/1024)} KB. ${rates.map(r => r.toFixed(1)).join(" an hour by day, ")} at night. No repeats, no interruptions.`);
}
