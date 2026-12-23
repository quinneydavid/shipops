// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --recap
import assert from "node:assert/strict";

// The recap shows real bases and past events. It may not touch the live
// scene, and any live lead story takes the screen and the microphone.
export async function checkRecap(game, room, {caption, station, banner}, tv, relay, advance) {
  const {segments,nodes,units,raiders,target,squads} = room;
  // Next year's 22 December: the game has already started on the real clock, and its time must never run backwards.
  const day = new Date().getUTCFullYear() + 1 + "-12-22T";
  let now = Date.parse(day+"12:02:00Z"), id = 0;
  Date.now = () => now;
  const voice = [];
  let length = .1;
  globalThis.shipopsTvSay = async (line, who) => { if (who === "HOLD") voice.push("HOLD"); else voice.push(who+": "+line); return length; };
  const base = {stage:"Building",power:"ON",state:"active",busyness:"idle",percent:95,ci:"passing",commits_today:4};
  const names = ["Core","Edge","Lab"], zones = ["core","edge","vm-only"];
  const roster = (extra = {}) => names.map((name,i) => ({...base,name,runs_on:zones[i],probe_at:now/1000-5,...(name === "Core" ? extra : {})}));
  const second = () => Math.floor(now/1000);
  const recap = ["attack","ci-fail","tokens-empty","login"].map((type,i) => ({type, project:names[i%3], at:second()-9000+i*900}));
  const league = {start:second()-50000, end:second()+36400, bases:names.map((project,i) => ({project,releases:i,merges:1}))};
  const step = async ms => {
    for (let t=0;t<ms;t+=50) { now += 50; advance(50); if (!(t%500)) await new Promise(r=>setImmediate(r)); }
  };
  const poll = (events = [], extra) => game.update(roster(extra), events.map(e => ({id:"recap-"+(++id),...e})), {tz:"Europe/Amsterdam"}, now, [], {recap,league});
  const wait = async (test, reason, limit = 90) => {
    for (let i=0;i<limit;i++) { if (test()) return; if (i%10 === 9) poll(); await step(1000); }
    assert.fail(reason+" "+JSON.stringify({voice, shot:segments.shot, caption:caption.textContent}));
  };
  now += 1000;
  poll(); await step(relay ? 4100 : 100);
  if (!tv) {
    for (let i=0;i<4;i++) { poll(); await step(10000); }
    assert.ok(!segments.active, "the desktop map ran a TV segment");
    console.log("The desktop map stays live. Recap and table belong to the TV channel.");
    return;
  }
  await wait(() => segments.active, "the recap never opened");
  assert.ok(voice.some(v => v.startsWith("ROOK: Previously")), "the opening line was not spoken");
  const seen = new Set(), start = {units:units.length, figures:squads.figures.length};
  let framed = 0;
  for (let i=0; i<90 && segments.active; i++) {
    if (i%10 === 9) poll();
    await step(500);
    assert.equal(raiders.length, 0, "a recalled event brought machines");
    assert.notEqual(banner.style.opacity, "1", "a recalled event raised a call-out");
    const shot = segments.shot && nodes.get(segments.shot);
    if (shot) { seen.add(segments.shot); if (target.distanceTo(shot.g.position) < 1) framed++; }
  }
  assert.ok(!segments.active, "the recap never ended");
  assert.ok(seen.size === 3 && framed > 5, "the camera missed the bases");
  assert.deepEqual([units.length,squads.figures.length], [start.units,start.figures], "a recalled event moved a unit");
  for (const word of ["perimeter","checks failed","usage limit","lost its login"])
    assert.ok(voice.some(v => v.includes(word)), word+" was not told");
  assert.ok(!voice.some(v => v.startsWith("MACHINE")));

  // The table airs at half past. A live story ends it, in relay as soon as the poll arrives.
  now = Date.parse(day+"12:30:05Z");
  league.start = second()-50000; league.end = second()+36400;
  poll(); await step(relay ? 4100 : 100);
  await wait(() => segments.active, "the table never aired");
  assert.ok(voice.at(-1).includes("LAB leads on 7 points"), voice.at(-1));
  assert.equal(segments.shot, null);
  // It is still talking when the story breaks: the sentence is finished, then the story is told.
  await step(17000); assert.ok(!segments.active);
  now = Date.parse(day+"13:30:05Z"); length = 9;
  poll(); await step(relay ? 4100 : 100);
  await wait(() => segments.active, "the table never came back");
  await step(500);
  voice.length = 0;
  await new Promise(r => setTimeout(r,80));   // The caption types on the real clock.
  const table = caption.textContent;
  poll([{type:"ci-fail",project:"Core"}], {ci:"failing"});
  assert.ok(!segments.active, "the table stayed over a live story");
  await step(relay ? 4100 : 100);
  assert.deepEqual(voice, [], "the narrator was cut off or talked over");
  assert.ok(table && caption.textContent.startsWith(table), "the caption left before the voice");
  await step(9500);
  assert.ok(voice.some(v => /^ROOK: .*CORE/.test(v)), "the live story was not reported");

  length = .1;
  // A stale feed ends a segment too, and nothing airs on a frozen picture.
  window.__shipopsPreview = false;   // The offline map has no feed to lose.
  now = Date.parse(day+"17:01:00Z");
  poll(); await step(relay ? 4100 : 100);
  await wait(() => segments.active, "the evening recap never opened");
  for (let i=0;i<60;i++) await step(1000);
  assert.ok(game.stale && !segments.active, "a segment ran on a stale feed");
  assert.equal(station.textContent, "RADIO");
  console.log("Recap framed real bases, moved nothing, and gave way to live news and a stale feed.");
}
