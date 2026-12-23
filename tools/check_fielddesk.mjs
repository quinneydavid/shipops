import assert from "node:assert/strict";
import {createBulletins, currentReadingEvent, leadStory, fieldReport} from "../shipops/web/static/js/fielddesk.js";
const p = {name:"Delta", harness:"claude", pressure:"critical", quota_at:990,
  quota:{five_hour:{resets_at:1500,used_percentage:95},seven_day:{resets_at:4100,used_percentage:98}}};
const project = name => name === p.name ? p : null;
const event = (type, id) => ({type, project:p.name, p, id});
const critical = event("tokens-critical","4"), deploy = event("deploy","7"), health = {type:"health-failed",system:"nas",id:"9"};
for (const list of [[critical,deploy],[deploy,critical]]) {
  assert.equal(leadStory(list,project),critical);
  assert.equal(leadStory([...list,health],project),health);
}
assert.equal(leadStory([{...critical,project:"deleted"}, {...health,system:"unknown"},
  event("needs"),{...event("pr"),amount:0}, event("toString"),event("stage")],project),null);
const news = createBulletins();
assert.deepEqual(news([critical,critical,deploy]),[critical,deploy]);
assert.deepEqual(news([deploy,health]),[health]);
assert.deepEqual(news([deploy]),[]);
assert.equal(fieldReport(critical,1000),"Delta has 2 percent left on its seven-day allowance.");
// Prefer the five-hour balance on a tie, even if the weekly window arrived first.
const tie = {...p,quota:{seven_day:p.quota.seven_day,five_hour:{used_percentage:98,resets_at:1500}}};
assert.ok(!currentReadingEvent(critical,p,1000,tie));
assert.ok(currentReadingEvent(critical,{...tie,quota:{five_hour:tie.quota.five_hour}},1000,tie));
const refill = event("quota-reset");
const increased = {...p,quota:{...p.quota,seven_day:{...p.quota.seven_day,used_percentage:99}}};
assert.ok(currentReadingEvent(refill,increased,1000,p));
assert.ok(!currentReadingEvent(refill,{...p,quota:{five_hour:p.quota.five_hour}},1000,p));
assert.ok(!currentReadingEvent(refill,{...p,quota:{...p.quota,seven_day:{resets_at:4200,used_percentage:98}}},1000,p));
p.quota.seven_day.used_percentage=99.8;
assert.match(fieldReport(critical,1000), /less than one percent/);
p.quota.seven_day.resets_at=1000;
assert.match(fieldReport(critical,1000), /5 percent left on its five-hour/);
for (const at of [0,1500,2000]) assert.equal(fieldReport(critical,at),null);
p.provider="local";
assert.equal(fieldReport(critical,1000),null);
p.provider="claude"; p.rate_limited=true;
assert.match(fieldReport(event("tokens-empty"),1000), /rate limit/);
p.needs_count=1;
assert.match(fieldReport(event("needs")),/One item is waiting/);
p.agents=4; p.busyness="overloaded";
assert.match(fieldReport(event("attack")),/4 agents are on site/);
p.prs_open=3;
assert.match(fieldReport(event("pr")),/3 open pull requests/);
assert.equal(fieldReport({...event("needs"),project:"wrong"}),null);
console.log("Lead selection, replay suppression, human reports and quota freshness passed.");

for (const type of ["harvest", "commit"]) {
  const delta = {type,amount:3,probe_at:100};
  const latest = {probe_at:999};
  assert.ok(currentReadingEvent(delta,latest,999));
  assert.ok(!currentReadingEvent(delta,latest,1000));
  assert.ok(!currentReadingEvent({type},{probe_at:100},1000));
  assert.ok(currentReadingEvent({type},{},1000));
}
