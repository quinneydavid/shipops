// Run with node tools/check_operations.mjs.
import assert from "node:assert/strict";
import { agentShift, createDesk, createTripReadout } from "../shipops/web/static/js/operations.js";

const desk = createDesk(t => "timestamp " + t);
const events = ["vault-open", "approval", "gate-refused", "scan-blocked", "filed", "retired"].map((type, i) =>
  ({ type, id: "cursor." + i, project: "alpha", text: "PRIVATE" }));
events.push({ id: "cursor.99", type: "PRIVATE", project: "<script>" });
events.push({id:"j1", type:"ci-job-start", platform:"macos", unit:13, project:"PRIVATE"},
  {id:"j2", type:"ci-job-end", platform:"macos", unit:13, text:"PRIVATE"},
  {id:"j3", type:"ci-job-end", platform:"PRIVATE", unit:15},
  {id:"j4", type:"ci-job-start", platform:"linux", unit:"<script>"});
const projects = [{ name: "alpha", login: "renew_soon", needs_count: 1, prs_waiting: 1, dispatches: [
  { id: 25, state: "taken", created: 3, text: "PRIVATE" },
  { id: 13, state: "waiting-owner", created: 1 },
] }];
const operations = {
  pools: [
    { id: 0, platform: "macos", slots: 3, busy: 1, warm: 0, starting: 1, name: "PRIVATE",
      units: [{ id: 12, state: "preparing" }], waiting: [23], waiting_total:205 },
    { id: 1, platform: "linux", online: 4, queued: 5, confirmed_running:2, oldest_queued_age_s:3902 },
    { id: 2, platform: "windows" },
  ],
  golden_images: [{ state: "testing", created: 1 }, { state: "PRIVATE" }],
  retired: ["gamma", "beta", "<script>"],
};
const env = { health: { gate: true, vault: false } };
for (let i = 0; i < 2; i++) desk.sync(projects, events, env, operations, 90);
const requests = desk.render("Dispatches");
assert.match(requests, /project\/alpha/);
assert.match(requests, /#13 · Waiting for owner · timestamp 1.*#25 · Taken.*Dispatch filed/);
assert.match(requests, /Needs you<\/dt><dd>1.*PR approvals pending<\/dt><dd>1/);
const runners = desk.render("Runners");
assert.match(runners, /Confirmed jobs running<\/dt><dd>2/);
assert.match(runners, /Oldest queued job age<\/dt><dd>1h 5m/);
assert.match(runners, /205 queued VM requests · 1 listed/);
assert.match(runners, /macOS · Pool 0.*Busy VMs.*Warm VMs<\/dt><dd>0.*VM #12 · preparing.*Queued requests · #23/);
assert.match(runners, /Linux · Pool 1.*Online runners.*Queued jobs<\/dt><dd>5/);
assert.match(runners, /macOS · VM #13 · Job finished.*macOS · VM #13 · Job started/);
assert.equal(runners.match(/Job (finished|started)/g).length, 2);
assert.match(runners, /Windows · Pool 2.*No capacity reading/);
assert.match(desk.render("Armoury"), /View armoury.*Testing.*Golden images.*Testing · created timestamp 1/);
assert.match(desk.render("Retired", "beta"), /<h3>beta<\/h3>.*Retired base/);
assert.doesNotMatch(desk.render("Retired", "unknown"), /Retired base/);
const gate = desk.render("Gate");
assert.match(gate, /Gate<\/dt><dd>Healthy.*Vault<\/dt><dd>Check failed/);
assert.match(gate, /View vault.*Login · Renew soon/);
assert.match(gate, /Scan blocked.*Gate refused.*approval recorded/);
assert.equal(gate.match(/Vault delivery/g).length, 1);
for (const section of ["Dispatches", "Runners", "Armoury", "Gate", "Retired"])
  assert.doesNotMatch(desk.render(section), /<script>|PRIVATE|cursor\./);
assert.equal(desk.expire(89), false);
assert.equal(desk.expire(90), true);
assert.equal(desk.expire(91), false);
assert.doesNotMatch(desk.render("Runners"), /VM #12/);
assert.match(desk.render("Gate"), /Waiting for a current feed reading.*Recent reports this session/);
desk.sync([], [], {}, { pools: [] }, 200);
assert.match(desk.render("Runners"), /No runner pools reported/);
assert.match(desk.render("Armoury"), /No current reading/);
assert.doesNotMatch(desk.render("Dispatches"), /#13/);
const mixed = {name:"delta", agents:6, agents_waiting:2};
assert.deepEqual(agentShift(mixed),{working:4,waiting:2});
assert.deepEqual(agentShift({...mixed,agents_waiting:0}),{working:6,waiting:0});
desk.sync([mixed],[],{}, {},300);
assert.match(desk.render("Dispatches"),/project\/delta.*Agents awaiting input<\/dt><dd>2/);
for (const patch of [{power:"OFF"},{state:"cold"},{parked:true},{agents:undefined},
    {agents_waiting:undefined},{agents_waiting:7},{agents_waiting:-1},{agents_waiting:true}]) {
  const unavailable = {...mixed,...patch};
  assert.equal(agentShift(unavailable),null);
  desk.sync([unavailable],[],{}, {},300);
  assert.doesNotMatch(desk.render("Dispatches"),/project\/delta/);
}
// A probe can age out between polls. Keep independent approvals, history
// and the original timeout, even if another check expires afterwards.
desk.sync([{...mixed,login:"needs_login",prs_waiting:1}],
  [{id:"expired-login",type:"login",project:"delta"}],{}, {},400);
assert.match(desk.render("Gate"),/Sign in required/);
assert.match(desk.render("Dispatches"),/Agents awaiting input/);
desk.refreshProjects([{name:"delta",prs_waiting:1}]);
assert.doesNotMatch(desk.render("Gate"),/Sign in required/);
assert.doesNotMatch(desk.render("Dispatches"),/Agents awaiting input/);
assert.match(desk.render("Gate"),/PR approvals pending<\/dt><dd>1/);
assert.equal(desk.render("Gate").match(/Login lost/g).length,1);
assert.equal(desk.expire(400),true);
desk.refreshProjects([mixed]);
assert.match(desk.render("Dispatches"),/Waiting for a current feed reading/);
console.log("Operations desk records, overlap, history and expiry passed.");

const perimeter = createDesk(() => "");
perimeter.sync([], [], {unassigned_blocks:7,unassigned_valid_until:Date.now()/1000-1}, {}, 100);
assert.match(perimeter.render("Gate"), /Unassigned WAF blocks · 5 min · ≈ 7/);
assert.ok(perimeter.expire(90));
assert.doesNotMatch(perimeter.render("Gate"), /Unassigned/);
assert.match(perimeter.render("Gate"), /View vault/);

// A pickup and a new arrival can leave a different position at the same depth.
const detail = {}, paint = createTripReadout({}, {title:{}, detail});
const bay = {key:"local",queue:[]};
const order = {bay,leg:"queued",dispatchWait:"Shared road busy"};
bay.queue.push({},order);
paint(order);
assert.equal(detail.textContent,"2 of 2 · Shared road busy");
bay.queue.shift();
bay.queue.push({});
paint(order);
assert.equal(detail.textContent,"1 of 2 · Shared road busy");
order.dispatchWait = null;
paint(order);
assert.equal(detail.textContent,"Queue position 1 of 2");
