import assert from "node:assert/strict";
import {registerHooks} from "node:module";
const base = new URL("../shipops/web/",import.meta.url);
registerHooks({resolve(spec,context,next){
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href,shortCircuit:true};
  return next(spec,context);
}});
const {supplyRows} = await import("/static/js/command.js");
const project = {name:"delta",harness:"claude",quota_at:900,pressure:"critical",
  quota:{five_hour:{used_percentage:70,resets_at:1250},
    seven_day:{used_percentage:98.5,resets_at:1300}}};
const rows = supplyRows([
  {name:"alpha",tokens:0,tokens_today:0,tokens_per_minute:0},
  {name:"bravo",tokens:23000},
  {name:"charlie",rate_limited:true},
  project, {...project,name:"foxtrot",provider:"local",local_available:false},
  {name:"empty"},{name:"echo",login:"renew_soon"},
],1000);
assert.deepEqual(rows.map(r=>r.name),["charlie","foxtrot","delta","echo","alpha","bravo"]);
assert.equal(rows[0].reason,"Rate limited");
assert.equal(rows[1].window,null);
assert.equal(rows[1].reason,"Local GPU offline");
assert.equal(rows[2].window.remaining,1.5);
assert.equal(rows[2].window.resets,1300);
assert.equal(rows[2].reason,"Critical");
assert.equal(rows[4].usage,"0 today · 0/min");
assert.equal(rows[5].usage,"23,000 recorded");
assert.equal(rows[5].window,null);
assert.deepEqual(supplyRows([project],1300),[]);
const dry = {...project,pressure:"empty",quota:{...project.quota,five_hour:{used_percentage:100,resets_at:1250}}};
assert.equal(supplyRows([dry],1249)[0].reason,"Quota exhausted");
assert.deepEqual(supplyRows([dry],1250),[]);
assert.equal(supplyRows([{...dry,rate_limited:true}],1250)[0].reason,"Rate limited");
assert.deepEqual(supplyRows([{...project,quota_at:10}],1000),[]);
assert.deepEqual(supplyRows([{...project,quota_at:1010}],1000),[]);
assert.deepEqual(supplyRows([{...project,provider:"openai"}],1000),[]);
assert.deepEqual(supplyRows([{...project,provider:"local",rate_limited:true}],1000),[]);
assert.equal(supplyRows([project,{...project,name:"beta"}],1000).length,2);
// A surviving balance gets its own value. It must not inherit a warning
// calculated for the window that just expired under custom thresholds.
const partial = {...project,quota:{five_hour:{used_percentage:96,resets_at:1100},
  seven_day:{used_percentage:33,resets_at:1200}}};
assert.equal(supplyRows([partial],1099)[0].reason,"Critical");
assert.equal(supplyRows([partial],1100)[0].window.remaining,67);
assert.equal(supplyRows([partial],1100)[0].reason,"");
assert.deepEqual(supplyRows([{name:"alpha",rate_limited:true,limit_valid_until:1000}],1000),[]);
assert.deepEqual(supplyRows([{name:"alpha",provider:"local",local_available:false,local_valid_until:1000}],1000),[]);
assert.deepEqual(supplyRows([{name:"echo",login:"renew_soon",login_valid_until:1000}],1000),[]);
const aged = {...project,probe_at:100,tokens_per_minute:300};
assert.deepEqual(supplyRows([aged],1000),[]);
const blocked = supplyRows([{...aged,rate_limited:true,limit_valid_until:1100}],1000)[0];
assert.equal(blocked.reason,"Rate limited");
assert.equal(blocked.window,null);
const cut = {...project,login:"needs_login",login_valid_until:1100};
const row = supplyRows([cut],1000)[0];
assert.equal(row.reason,"Login required");
assert.equal(row.rank,4);
assert.equal(row.window.remaining,1.5);
assert.equal(supplyRows([cut],1100)[0].reason,"Critical");
assert.equal(supplyRows([{...cut,login:"wrong_auth"}],1000)[0].reason,"Wrong sign-in method");
assert.deepEqual(supplyRows([{...cut,provider:"local"},{...cut,harness:"opencode"}],1000),[]);
// A suspended station remains discoverable even without a balance.
const standby = name => name === "delta" ? "Login · Rate limit" : "";
const crew = {name:"delta",agents:2,agents_waiting:0,probe_at:100};
const paused = supplyRows([{name:"beta",tokens:120},crew,{name:"gamma",rate_limited:true}],999,standby);
assert.deepEqual(paused.map(r=>r.name),["gamma","delta","beta"]);
assert.equal(paused[1].reason,"Crew on standby");
assert.equal(paused[1].standby,"Login · Rate limit");
assert.equal(paused[1].window,null);
// A project can be held even with no confirmed working shift or balance.
for (const patch of [{agents:undefined}, {agents_waiting:undefined}, {agents:0},
    {agents_waiting:2}, {power:"OFF"}, {state:"cold"}, {parked:true}]) {
  const [held] = supplyRows([{...crew,...patch}],999,standby);
  assert.equal(held.reason,"Checks pending");
  assert.equal(held.rank,1);
  assert.equal(held.awaiting,"Login · Rate limit");
  assert.equal(held.standby,"");
  assert.equal(held.usage,"");
  assert.equal(held.window,null);
}
const [limited] = supplyRows([{name:"delta",rate_limited:true}],999,()=>"Login");
assert.equal(limited.reason,"Rate limited");
assert.equal(limited.awaiting,"Login");
assert.equal(limited.standby,"");
assert.deepEqual(supplyRows([{name:"delta"}],999),[]);
assert.deepEqual(supplyRows([crew],1000,standby),[]);
assert.equal(supplyRows([project],1000,standby)[0].reason,"Critical");
assert.equal(supplyRows([cut],1000,standby)[0].standby,"");
console.log("Supply priority, window expiry, provider isolation and missing versus measured zero passed.");

// An actionable login can coincide with a rate limit and two depleted
// windows. Neither reset is a promise that the other checks will clear.
const multiple = {...cut,rate_limited:true,pressure:"empty",limit_valid_until:1300,
  quota:{five_hour:{used_percentage:100,resets_at:1100},seven_day:{used_percentage:100,resets_at:4000}}};
const saved = JSON.stringify(multiple);
const [blockedRow] = supplyRows([multiple],1000);
assert.equal(blockedRow.reason,"Login required");
assert.deepEqual(blockedRow.additionalReasons,["Rate limited","Quota exhausted"]);
assert.deepEqual(blockedRow.windows.map(w=>[w.window,w.remaining,w.resets]),
  [["five-hour",0,1100],["seven-day",0,4000]]);
assert.equal(blockedRow.awaiting,"");
const [partialRow] = supplyRows([multiple],1100,standby);
assert.equal(partialRow.reason,"Rate limited");
assert.deepEqual(partialRow.additionalReasons,["Quota exhausted"]);
assert.equal(partialRow.windows.length,1);
assert.equal(partialRow.window.window,"seven-day");
assert.equal(partialRow.awaiting,"","do not combine a newly aged row with a previous crew");
const {projectAtTime, quotaPercent} = await import("/static/js/fielddesk.js");
const [waiting] = supplyRows([projectAtTime(multiple,1100)],1100,()=>"Login · Five-hour quota");
assert.equal(waiting.awaiting,"Login · Five-hour quota");
assert.equal(waiting.reason,"Rate limited");
assert.equal(supplyRows([multiple],1300)[0].reason,"Quota exhausted");
assert.equal(JSON.stringify(multiple),saved);
assert.deepEqual(rows[2].windows.map(w=>w.level),[undefined,"critical"]);
assert.deepEqual(blockedRow.windows.map(w=>w.level),["empty","empty"]);
assert.equal(rows[2].windows[0].remaining,30);
assert.equal(rows[2].windows[1].remaining,1.5);
assert.equal(rows[2].window,rows[2].windows[1]);
assert.deepEqual(supplyRows([{...project,rate_limited:true,pressure:"empty"}],1000)[0].additionalReasons,[]);
assert.deepEqual(supplyRows([{...multiple,provider:"local",local_available:false}],1000)[0].windows,[]);
assert.deepEqual([0,.002,.01,23.125,99.999,100].map(quotaPercent),
  ["0%","<0.01%","0.01%","23.13%",">99.99%","100%"]);
console.log("All active stops, paired windows, distinct reset clocks and tiny balances passed.");

// Use the configured, server-derived level for each row. These reserves
// would have different classifications under the default thresholds.
const classified = {...partial,quota:{
  five_hour:{used_percentage:91,resets_at:1100,level:"critical"},
  seven_day:{used_percentage:74.5,resets_at:1200,level:"low"}}};
const snapshot = JSON.stringify(classified);
assert.deepEqual(supplyRows([classified],1099)[0].windows.map(w=>w.level),["critical","low"]);
const [weekly] = supplyRows([classified],1100);
assert.equal(weekly.reason,"Low quota");
assert.equal(weekly.window.remaining,25.5);
assert.equal(weekly.windows.length,1);
assert.equal(weekly.window.level,"low");
assert.deepEqual(supplyRows([classified],1200),[]);
assert.equal(JSON.stringify(classified),snapshot);
const masked = {...classified,pressure:"empty",rate_limited:true,limit_valid_until:1110};
assert.equal(supplyRows([masked],1100)[0].reason,"Rate limited");
assert.equal(supplyRows([masked],1100)[0].window.level,"low");
assert.equal(supplyRows([masked],1110)[0].reason,"Low quota");
assert.deepEqual(supplyRows([{...classified,pressure:"empty",quota:{...classified.quota,
  five_hour:{used_percentage:100,resets_at:1100,level:"empty"}}}],1100),[]);
console.log("Quota warnings follow each live window through expiry and rate limits.");

// Daily counters outlive their VM reading, including zero. An independent
// check may remain actionable when the last reported day is historical.
const totals = {name:"Foundry",probe_at:100,tokens:300,tokens_today:0};
assert.equal(supplyRows([totals],999)[0].usage,"0 today");
const past = supplyRows([totals],1000)[0];
assert.equal(past.usage,"Last daily total · 0");
assert.ok(past.expired);
assert.equal(past.rank,0);
const currentLimit = {...totals,rate_limited:true,limit_valid_until:1200};
const [limitedPast] = supplyRows([currentLimit],1001);
assert.equal(limitedPast.reason,"Rate limited");
assert.equal(limitedPast.rank,4);
assert.ok(limitedPast.expired);
assert.equal(limitedPast.usage,past.usage);
assert.equal(supplyRows([{...totals,tokens_today:undefined}],1000)[0].usage,"300 recorded");
const [dark] = supplyRows([{...totals,power:"OFF"}],1000);
assert.ok(!dark.expired);
assert.equal(dark.usage,past.usage);
assert.equal(supplyRows([{...totals,probe_at:1000}],1001)[0].usage,"0 today");
console.log("Historical daily counts, zero, power state and independent limit passed.");
