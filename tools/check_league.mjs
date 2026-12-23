// Run with node tools/check_league.mjs.
// The recap script, the league table and the rules for airing them, without a scene.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
const root = new URL("../shipops/web", import.meta.url).href;
registerHooks({ resolve(spec, parent, next) {
  return next(spec.startsWith("/static/") ? root + spec : spec, parent);
} });
const made = [];
globalThis.document = {createElement(){ const e = {className:"", innerHTML:"", hidden:false}; made.push(e); return e; }};
const {createSegments, leagueHtml, leagueLine, leagueTable, localTime, recapBeats} = await import("/static/js/recap.js");

const tz = "Europe/Amsterdam", at = Date.parse("2026-12-22T12:02:00Z")/1000; // 13:02 local
const has = name => name !== "gone";
const e = (type, project, ago) => ({type, project, at:Math.floor(at-ago)});

// The script: settled, known, recent events, oldest first, one per family and two per base.
const past = [e("ci-fail","alpha",50000), e("attack","beta",30000), e("repelled","beta",25000), e("merge","alpha",9000),
  e("release-deployed","alpha",7300), e("release-live","alpha",7200), e("login","gone",7000), e("tokens-empty","gamma",300),
  e("attack","delta",90000), e("scan-blocked","delta",8000), e("limit-cleared","delta",20000)];
const beats = recapBeats(past, has, at, tz);
assert.deepEqual(beats.map(b => [b.project,b.who,b.line,b.stamp]), [
  ["alpha","VERA","Yesterday evening, checks failed at ALPHA.","Yesterday 23:08"],
  ["beta","ROOK","This morning, the load eased at BETA and the machines withdrew.","Today 06:05"],
  ["delta","VERA","Then the rate limit lifted at DELTA.","Today 07:28"],
  ["alpha","ROOK","Then ALPHA put a release live.","Today 11:02"],
]);
assert.deepEqual(recapBeats(past.slice(0,2), has, at, tz), [], "two events made a recap");
for (const bad of [undefined, {}, [null, {type:"attack"}, {type:"toString",project:"a",at:1}]]) assert.deepEqual(recapBeats(bad,has,at,tz),[]);

// The table: points from the log, commits only to split a tie, no reading is never a zero.
const day = {start:at-13*3600-120, end:at+11*3600-120};
const p = (name, commits, probe = at-60) => ({name, owner_tone:"gold", ...(commits === undefined ? {} : {commits_today:commits}), probe_at:probe});
const b = (project, releases, merges) => ({project, releases, merges});
const league = {...day, bases:[b("alpha",1,1), b("beta",0,4), b("gamma",2,0), b("delta",0,1), b("echo",0,1), b("quiet",0,0), b("left",9,9)]};
let board = [p("alpha",3), p("beta",8), p("gamma",0), p("delta"), p("echo",5), p("quiet",0)];
const table = () => leagueTable(league, board, at)?.map(r => [r.rank, r.shared, r.project, r.commits, r.points]);
assert.deepEqual(table(), [[1,false,"gamma",0,6],[2,false,"beta",8,4],[3,false,"alpha",3,4],
  [4,true,"echo",5,1],[4,true,"delta",null,1]]);
board[1] = p("beta",3);
assert.deepEqual(table().slice(1,3).map(r=>r.slice(0,2)), [[2,true],[2,true]]);
// A probe from before midnight or older than fifteen minutes is no reading.
board[2] = p("gamma",40,day.start-1);
assert.equal(table()[0][3], null);
board[2] = p("gamma",40,at-900);
assert.equal(table()[0][3], null);
board[2] = {...p("gamma",40), vmExpired:true};
assert.equal(table()[0][3], null);
const rows = leagueTable(league, board, at), html = leagueHtml(rows, at, tz);
assert.match(html, /class="none">no reading</);
assert.match(html, /<td>4=<\/td><td>ECHO/);
assert.match(html, /Tue 22 Dec · 13:02/);
assert.equal(leagueLine(rows), "Today's league table. GAMMA leads on 6 points.");
assert.equal(leagueLine([{rank:1,points:1,project:"a"},{rank:1,points:1,project:"b"}]), "Today's league table. A and B share the lead on 1 point.");
assert.doesNotMatch(leagueHtml([{...rows[0], project:"<img>"}, rows[1]], at, tz), /<img>/i);
// The day ends at local midnight, on the second.
assert.ok(leagueTable(league, board, day.end-1) && !leagueTable(league, board, day.end) && !leagueTable(league, board, day.start-1));
assert.equal(leagueTable({...league, bases:[b("alpha",1,0)]}, board, at), null, "one base is not a league");
assert.equal(leagueTable(undefined, board, at), null);
assert.equal(leagueTable({...league, bases:[b("alpha",-1,0), b("beta","2",0), b("gamma",1.5,0)]}, board, at), null);
assert.equal(localTime(day.start, tz).clock, "00:00");

// On air: opened once, closed by news, only at set times, and never off the TV channel.
function studio(on = true) {
  const s = {said:[], reviews:0, badge:false, busy:false, clear:true, now:1000, at};
  s.air = createSegments({append(){}}, {on, say:(line,who,source)=>{ s.said.push([who,line]); s.source=source; }, busy:()=>s.busy,
    review:()=>{ s.reviews++; }, badge:v=>{ s.badge=v; }, has, board:()=>board, clear:()=>s.clear});
  [s.strip, s.sheet] = made.splice(-(on ? 3 : 2)).filter(x => x.className !== "" || !on);
  s.air.sync(past, league, tz);
  s.run = seconds => { for (let i=0;i<seconds;i++) { s.now += 1000; s.at++; s.air.tick(s.now, s.at); } };
  return s;
}
let s = studio();
s.run(8);
assert.ok(!s.air.active, "the recap did not let the channel settle");
s.run(2);
assert.deepEqual(s.said, [["ROOK","Previously, on The Token Wars."]]);
assert.ok(s.badge && s.air.shot === "alpha" && !s.strip.hidden && s.sheet.hidden);
s.busy = true; s.run(10);
assert.equal(s.said.length, 1, "a presenter talked over the other");
s.busy = false; s.run(1);
assert.equal(s.said[1][1], beats[0].line);
assert.match(s.strip.innerHTML, /PREVIOUSLY.*Yesterday 23:08 · ALPHA/);
const source = s.source;
assert.ok(source.valid());
s.air.interrupt(s.now);
assert.ok(!s.air.active && s.air.shot === null && !s.badge && s.strip.hidden && !source.valid() && s.reviews === 1);
s.run(600);
assert.equal(s.said.length, 2, "an interrupted recap came back");

s = studio(); s.run(60);
assert.deepEqual(s.said.map(x=>x[0]), ["ROOK","VERA","ROOK","VERA","ROOK","VERA"]);
assert.ok(!s.air.active && !s.badge);
// The table waits for half past, airs once, and leaves for a live story.
s.at = at + 27*60; s.run(5);
assert.equal(s.said.length, 6);
s.at = at + 28*60; s.run(2);
assert.match(s.said[6][1], /league table/);
assert.ok(!s.sheet.hidden && s.strip.hidden && s.air.shot === null && !s.badge);
s.run(20);
assert.ok(s.sheet.hidden && !s.air.active);
s.run(200);
assert.equal(s.said.length, 7);
s = studio(); s.at = at + 3600; s.clear = false; s.run(400); s.clear = true; s.run(30);
assert.equal(s.said.length, 0, "a late start ran the opening recap");
s = studio(); s.air.sync(past.slice(0,2), league, tz); s.run(60);
assert.equal(s.said.length, 0);
s = studio(false); s.run(3600);
assert.equal(s.said.length, 0, "a desktop viewer got the TV segments");
console.log("Recap script, league table, ties, missing readings, day boundary and airing rules passed.");
