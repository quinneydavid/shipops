// Exercise the portable scene without a browser. Three.js runs the world, loaders,
// mixers, camera and movement. Stub only the DOM, canvas and GPU-dependent work.
// The geometry census below is an estimate, not a frame-rate benchmark.
// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html [tv|relay]
import {checkArmoury} from "./check_armoury.mjs";
import {checkCrew, checkHandoff} from "./check_crew.mjs";
import {checkSupply} from "./check_supply.mjs";
import {checkLots} from "./check_lots.mjs";
import {checkPlacement,checkGrowth} from "./check_placement.mjs";
import vm from 'node:vm';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const relay = process.argv[3] === "relay";
const tv = relay || process.argv[3] === "tv";
const page=fs.readFileSync(process.argv[2],"utf8");
let seed = 77;
Math.random = () => (seed = (Math.imul(seed,1664525)+1013904223) >>> 0) / 4294967296;
const {imports}=JSON.parse(page.match(/<script type="importmap">(.*?)<\/script>/s)[1]);
const assets = JSON.parse(page.match(/window.warFiles=(.*?);window.__shipopsDemo/)[1]);
const projects=JSON.parse(page.match(/const projects = (.*?);/)[1]);
const mapTest = process.argv.includes("--minimap") ?
  (await import("./check_minimap.mjs")).monitorMap() : null;
function context(canvas){
  if (mapTest && canvas?.width === 420 && canvas.height === 300) return mapTest.capture(canvas);
  return new Proxy({
    putImageData(img,x,y) {
      // The two procedural river normal maps write whole canvases once.
      if (["--still","--water"].includes(process.argv[4]) && canvas && !x && !y &&
          img.data.length === canvas.width*canvas.height*4) canvas.pixels = img.data;
    },
    createImageData(w,h){return {data:new Uint8ClampedArray(w*h*4)}},getImageData(x,y,w,h){return this.createImageData(w,h)},createRadialGradient:()=>context(),createLinearGradient:()=>context(),measureText:()=>({width:30})},{get:(obj,p)=>obj[p] || (()=>{})});
}
let contactBanner, watch;
const controls=[], panels=[], tickerText={style:{setProperty(){}}};
const broadcastClock = {}, tokenCounter = {}, caption = {}, station = {style:{}};
function el(){
 return {style:{setProperty(){}}, getContext(){return context(this);}, clientWidth:1920,clientHeight:1080,
   classList:{add(){},remove(){},toggle(){}}, focus(){}, contains(){return false;}, addEventListener(){},prepend(){}, remove(){}, setAttribute(){}, appendChild(x){
     if (x.className==="wr-ride") watch=x;
     if (x.className==="pp") panels.push(x);
     if (x.textContent!==undefined) controls.push(x);
   }, append(...children){
     if (this.className==="wr-ride") this.children.push(...children);
     for (const child of children) if (child.className==="bc-call") contactBanner=child;
   },querySelector(selector){
     // Reflect the two in-place breaker edits in the inspector snapshot.
     if (this.className === "pp" && selector === ".breaker") return {
       remove:()=>{ this.innerHTML=this.innerHTML.replace(/<small class="breaker">.*?<\/small>/,""); }
     };
     if (this.className === "pp" && selector === ".agent-count") {
       const box = this;
       return {set innerHTML(value) {
         box.innerHTML=box.innerHTML.replace(/(<div class="agent-count">).*?(<\/div>)/,`$1${value}$2`);
       }};
     }
     if (this.className === "bc-top" && selector === ".bc-clock") return broadcastClock;
     if (this.className === "bc-top" && selector === "#bc-tok") return tokenCounter;
     if (this.className === "bc-third") return selector === ".say" ? caption : station;
     return this.className==="bc-tick" && selector==="span" ? tickerText : el();},querySelectorAll:()=>[],children:[], firstChild:{style:{}},getBoundingClientRect:()=>({left:0,top:0,width:1920,height:1080})};
}
let tm=0;
globalThis.self=globalThis; globalThis.matchMedia=()=>({matches:false});globalThis.createImageBitmap=async()=>({width:32,height:32,close(){}});
Object.assign(globalThis,{ProgressEvent:class{},document:{createElement:el,addEventListener(){}},window:globalThis,innerWidth:1920,innerHeight:1080,devicePixelRatio:1,location:{hash:'#/war?drill=1'+(tv?'&broadcast=1':'')+(process.argv.includes('--film')?'&quality=full':''),search:''},ResizeObserver:class{observe(){}},addEventListener(){},warFiles:assets,__shipopsDemo:true,__shipopsPreview:true});
globalThis.performance.now=()=>tm;
let resizeCount = 0;
globalThis.__shipopsTVFPS = 30;
globalThis.__shipopsLead = relay ? 4000 : 0;
globalThis.renderer = {
  domElement: el(), shadowMap: {}, info: {render:{triangles:0,calls:0}, reset(){}},
  setPixelRatio(){}, setSize(){resizeCount++;}, setAnimationLoop(fn){this.step=fn;}, render(){}
};
const mods=new Map();
const dynamic=async key=>{const m=mods.get(key); if(m.status==="unlinked") await m.link(resolve);await m.evaluate();return m;};
const resolve=key=>mods.get(key);
for (const [key,url] of Object.entries(imports)) {
 if(key==='three') continue;
 let code=Buffer.from(url.split(',')[1],'base64').toString();
 if(key==='war/js/war3d.js'){
   code=code.replace('new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: !direct, precision: "highp" })','globalThis.renderer')
   .replace('await createComposer(renderer, scene, cam, { low: lowQ, samples: film ? 4 : 0 })','({setSize(){},render(){},renderFrom(){},dropAO(){},bloom:{}})')
   .replace('await addEnvironment(renderer, scene);','globalThis.mounted=scene; globalThis.assets=models;')
   .replace('window.__warRoom = { react','window.__warRoom = { air,mutter,segments,squads,officers,damage,evening,recovery,doors,recruit,intake,ramp,mustering:()=>party,world,life,observe,rallyOf,baysOf,harvesters,card,showCard,slowBox,get focusedProject(){return focusName;},get heldBase(){return holdNode;},get worst(){return worst;},ruins,traffic,barracks,supply,armoury,territory,front,frontline,swarm,assaults,scouts,outage:blackout,radio,openPanel,target,raiders,cam,mixers,env,overview(){zoom=30;target.set(0,0,0);placeCam();},react');
 }
 mods.set(key,new vm.SourceTextModule(code,{identifier:key,importModuleDynamically:dynamic}));
}
mods.set('three',mods.get('war/vendor/three.module.min.js'));
const main=await dynamic('war/js/war3d.js');
const workshopLoads = [];
globalThis.warFiles = new Proxy(assets, {get(files,key) {
  if (typeof key === "string" && key.startsWith("workshop")) workshopLoads.push(key);
  return files[key];
}});
const supplyTest = process.argv.includes("--supply-trips") ?
  (await import("./check_trip.mjs")).monitorSupply() : null;
const fullSize = process.argv.includes("--sizes") ? await import("./check_sizes.mjs") : null;
const game=await main.namespace.start(el(), fullSize?.roster);
game.update(projects);game.setView({hour:15});
const {nodes, harvesters, raiders, cam, env, workshops} = __warRoom;
const {Frustum, Matrix4, Vector3} = mods.get("three").namespace;
assert.equal(nodes.size, projects.length);
if (process.argv.includes("--film")) {
  // Full quality on the TV: it holds at a steady rate and gives up effects, one at a time, only when it stays slow.
  const run = (seconds, ms) => { for (let t = 0; t < seconds * 1000; t += ms) renderer.step(tm += ms); return __shipopsTV.level; };
  const warned = [], warn = console.warn;
  console.warn = (...line) => warned.push(line.join(" "));
  assert.ok(__shipopsTV.film && __shipopsTV.direct);
  assert.equal(run(60, 1000 / 30), 2);
  assert.equal(run(4, 45), 2);            // a short slow spell
  assert.equal(run(30, 1000 / 30), 2);    // recovered: the count starts again
  assert.equal(warned.length, 0);
  assert.equal(run(20, 45), 1);           // contact shadows go first
  assert.equal(run(40, 1000 / 30), 1);
  assert.equal(run(20, 45), 0);           // then the rest
  assert.equal(run(40, 45), 0);
  assert.equal(warned.filter(line => line.includes("stepped down")).length, 2);
  console.warn = warn;
  console.log("Full-quality TV picture and its step-down passed.");
  process.exit(0);
}
if (mapTest) {
  mapTest.check(game,__warRoom,panels[0],tv,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--recall-clearance")) {
  const {checkRecallClearance} = await import("./check_clearance.mjs");
  checkRecallClearance(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--apron")) {
  const {checkApron} = await import("./check_clearance.mjs");
  checkApron(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--clearance")) {
  const {checkClearance} = await import("./check_clearance.mjs");
  checkClearance(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--refinery")) {
  const {checkRefinery} = await import("./check_crew.mjs");
  checkRefinery(game,__warRoom,caption,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--inspect-crew")) {
  const {checkInspectCrew} = await import("./check_crew.mjs");
  checkInspectCrew(game,__warRoom,panels[0],relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--crew-camera")) {
  const {checkCrewCamera} = await import("./check_crew.mjs");
  checkCrewCamera(game,__warRoom,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--contact")) {
  const {checkContact} = await import("./check_expiry.mjs");
  checkContact(game,__warRoom,contactBanner,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--territory")) {
  const {checkTerritory} = await import("./check_territory.mjs");
  checkTerritory(mods.get("three").namespace,game,__warRoom,mods.get("war/js/territory.js").namespace.TERRITORY,main.namespace.ZONES,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--realism")) {
  const {checkRealism} = await import("./check_realism.mjs");
  checkRealism(mods.get("three").namespace,game,__warRoom,mods.get("war/js/realism.js").namespace,mounted,tv,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--front")) {
  const {checkFront} = await import("./check_front.mjs");
  checkFront(mods.get("three").namespace,game,__warRoom,main.namespace.ZONES,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--growth")) {
  const {checkGrowth} = await import("./check_growth.mjs");
  await checkGrowth(mods.get("three").namespace,mods,main.namespace.start,el,ms=>renderer.step(tm+=ms),relay);
  process.exit(0);
}
if (process.argv.includes("--frontline")) {
  const {checkFrontline} = await import("./check_frontline.mjs");
  checkFrontline(mods.get("three").namespace,game,__warRoom,main.namespace.ZONES,tv,relay,ms=>renderer.step(tm+=ms),
    Object.fromEntries(["front","frontline","swarm","territory"].map(k => [k,mods.get(`war/js/${k}.js`).namespace])));
  process.exit(0);
}
if (process.argv.includes("--queues")) {
  const {checkQueues} = await import("./check_queues.mjs");
  checkQueues(mods.get("three").namespace, game, __warRoom, mods.get("war/js/queues.js").namespace, main.namespace.ZONES, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--recap")) {
  const {checkRecap} = await import("./check_recap.mjs");
  await checkRecap(game, __warRoom, {caption, station, ticker:tickerText, banner:contactBanner}, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--closeup")) {
  const {checkCloseup} = await import("./check_closeup.mjs");
  await checkCloseup(mods.get("three").namespace, game, __warRoom, mods.get("war/js/closeups.js").namespace, mounted, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--mutter")) {
  const {checkMutter} = await import("./check_mutter.mjs");
  await checkMutter(game, __warRoom, {caption, station}, main.namespace.ZONES, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--assaults")) {
  const {checkAssaults} = await import("./check_assaults.mjs");
  checkAssaults(mods.get("three").namespace, game, __warRoom, mods.get("war/js/assaults.js").namespace, mounted, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--outage")) {
  const {checkOutage} = await import("./check_outage.mjs");
  checkOutage(mods.get("three").namespace, game, __warRoom, mods.get("war/js/outage.js").namespace, mounted, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--evening")) {
  const {checkEvening} = await import("./check_evening.mjs");
  checkEvening(mods.get("three").namespace, game, __warRoom, mods.get("war/js/evening.js").namespace, mounted, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--budget")) {
  const {checkBudget} = await import("./check_budget.mjs");
  checkBudget(mods.get("three").namespace, game, __warRoom, projects, mounted, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--salvage")) {
  const {checkSalvage} = await import("./check_salvage.mjs");
  checkSalvage(mods.get("three").namespace, game, __warRoom, mods.get("war/js/salvage.js").namespace, mounted, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--water")) {
  const {checkWater} = await import("./check_water.mjs");
  checkWater(mods.get("three").namespace, mounted, __warRoom, game, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--sizes")) {
  fullSize.checkSizes(mods.get("three").namespace, mounted, main.namespace.ZONES, game, __warRoom, relay, ms => renderer.step(tm+=ms),
    {...Object.fromEntries(["models","bays","queues","barracks"].map(k => [k,mods.get(`war/js/${k}.js`).namespace])),
      assaults:Buffer.from(imports["war/js/assaults.js"].split(",")[1],"base64")}, globalThis.assets);
  process.exit(0);
}
if (process.argv.includes("--conveyor") || process.argv.includes("--drones")) {
  const {checkConveyor} = await import("./check_conveyor.mjs"), {checkDrones} = await import("./check_drones.mjs");
  const [check,own] = process.argv.includes("--drones") ? [checkDrones,"skywatch"] : [checkConveyor,"conveyor"];
  check(mods.get("three").namespace, game, __warRoom, mods.get(`war/js/${own}.js`).namespace, mods.get("war/js/queues.js").namespace, main.namespace.ZONES, tv, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--wire")) {
  const {checkWire} = await import("./check_wire.mjs");
  checkWire(mods.get("three").namespace, game, __warRoom, mods.get("war/js/wire.js").namespace, main.namespace.ZONES, mounted, caption, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--recruits")) {
  const {checkRecruits} = await import("./check_recruits.mjs");
  checkRecruits(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--export")) {
  const {checkExport} = await import("./check_export.mjs");
  checkExport(mods.get("three").namespace, game, {...__warRoom,tv}, {...mods.get("war/js/harbour.js").namespace, ...mods.get("war/js/models.js").namespace}, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--officers") || process.argv.includes("--damage")) {
  const {checkOfficers, checkDamage} = await import("./check_command_scenes.mjs");
  (process.argv.includes("--damage") ? checkDamage : checkOfficers)(mods.get("three").namespace, game, __warRoom, mounted, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--scouts")) {
  const {checkScouts} = await import("./check_scouts.mjs");
  checkScouts(game, __warRoom, relay, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--raids")) {
  const {checkRaids} = await import("./check_expiry.mjs");
  checkRaids(game,__warRoom,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--radio-freshness")) {
  const {checkRadioFreshness} = await import("./check_expiry.mjs");
  await checkRadioFreshness(__warRoom, game, caption, tickerText, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--site-hold")) {
  const {checkSiteHold} = await import("./check_crew.mjs");
  checkSiteHold(game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--frame")) {
  const {checkFrame} = await import("./check_frame.mjs");
  checkFrame(mods.get("three").namespace, game, __warRoom, mounted, main.namespace.ZONES,
    panels[0], relay, tv, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--bastions")) {
  const {checkBastions} = await import("./check_bastions.mjs");
  checkBastions(mods.get("three").namespace, game, __warRoom, mounted, main.namespace.ZONES,
    panels[0], relay, tv, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--perimeter")) {
  let now = Math.ceil(Date.now()/1000) + 1;
  Date.now = () => now*1000;
  const tick = frames => {
    for (let i = 0; i < frames; i++) { now += .05; renderer.step(tm += 50); }
  };
  const poll = (rows, events = []) => { game.update(rows, events); tick(relay ? 81 : 1); };
  const p = {name:"watch", state:"active", runs_on:"core", stage:"Deployed"};
  const part = name => activeGate("core").getObjectByName(name);
  const gate = __warRoom.world.defences.core;
  const baseline = { ...p, waf:{blocked:4, ended:now-310}, waf_valid_until:now+290 };
  poll([baseline]);
  tick(8);
  const home = part("Carriage").position.x;
  assert.equal(visor("core").emissiveIntensity, 0);
  const reading = { ...p, waf:{blocked:42, country:"FR", source:"firewallCustom", ended:now-10},
    waf_valid_until:now+590, cve:{open:3, critical:1, scanned:now-86383}, cve_valid_until:now+17 };
  const saved = JSON.stringify(reading);
  poll([reading]);
  tick(24);
  const node = nodes.get(p.name);
  assert.equal(node.paint.material.emissive.getHex(), 0xff4505);
  assert.ok(gate.servicing && !__warRoom.world.defences.edge.servicing);
  assert.notEqual(part("Carriage").position.x, home);
  assert.equal(part("Damage").visible, false);
  assert.equal(part("Arc").visible, false);
  assert.equal(visor("core").emissive.getHex(), 0x16dfff);
  assert.ok(visor("core").emissiveIntensity > 0);
  __warRoom.openPanel(node);
  const panel = panels[0];
  assert.match(panel.innerHTML, /WAF blocks · 5 min<\/dt><dd>≈ 42/);
  assert.match(panel.innerHTML, /Custom rules/);
  assert.match(panel.innerHTML, /Source IP country<\/dt><dd>FR/);
  assert.match(panel.innerHTML, /Critical CVEs<\/dt><dd>1/);
  tick(65);
  poll([reading]);
  tick(11);
  assert.equal(visor("core").emissiveIntensity, 0);
  now = reading.cve_valid_until;
  tick(22);
  assert.equal(part("Carriage").position.x, home);
  assert.equal(node.paint.material.emissive.getHex(), 0);
  assert.match(panel.innerHTML, /Awaiting scan/);
  assert.doesNotMatch(panel.innerHTML, /Critical CVEs/);
  assert.match(panel.innerHTML, /WAF blocks/);
  assert.equal(JSON.stringify(reading), saved);
  const cleared = {...p, cve:{open:0, scanned:now}, cve_valid_until:now+86400};
  const open = {...cleared, name:"sibling", cve:{open:1, scanned:now}};
  poll([open, cleared], [{type:"ci-fail",project:p.name}]);
  tick(26);
  assert.ok(gate.servicing && part("Damage").visible && part("Arc").visible);
  assert.match(panel.innerHTML, /Open CVEs<\/dt><dd>0/);
  assert.doesNotMatch(panel.innerHTML, /WAF blocks/);
  poll([cleared]);
  assert.ok(!gate.servicing && part("Damage").visible);
  const late = {...cleared, waf:reading.waf, waf_valid_until:now+(relay ? 2 : .5)};
  poll([late]);
  tick(12);
  assert.doesNotMatch(panel.innerHTML, /WAF blocks|Source IP country/);
  assert.equal(visor("core").emissiveIntensity, 0);
  process.exit(0);
}
if (process.argv.includes("--packager")) {
  const {checkPackager} = await import("./check_packager.mjs");
  checkPackager(mods.get("three").namespace, game, __warRoom, mounted, main.namespace.ZONES,
    controls.find(b=>b.textContent==="Image works"), panels[0], tickerText, tv, relay, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--standard")) {
  const {checkStandard} = await import("./check_standard.mjs");
  checkStandard(mods.get("three").namespace, game, __warRoom, tickerText, contactBanner,
    panels[0], relay, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--shipping")) {
  const {checkShipping} = await import("./check_delivery.mjs");
  checkShipping(game,__warRoom,relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--delivery")) {
  const {checkDelivery} = await import("./check_delivery.mjs");
  controls.find(b => b.textContent === "Outpost").onclick();
  checkDelivery(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--carrier-grade")) {
  const {checkCarrierGrade} = await import("./check_delivery.mjs");
  controls.find(b => b.textContent === "Outpost").onclick();
  checkCarrierGrade(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--aisle")) {
  const {checkAisle} = await import("./check_rally.mjs");
  checkAisle(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--rally")) {
  const {checkRally} = await import("./check_rally.mjs");
  controls.find(b => b.textContent === "Outpost").onclick();
  checkRally(mods.get("three").namespace, game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--selection")) {
  const {checkSelection} = await import("./check_selection.mjs");
  controls.find(b => b.textContent === "Outpost").onclick(); // Keep the director from choosing a new base.
  checkSelection(mods.get("three").namespace, game, __warRoom, projects[0], relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--slow-poll")) {
  const {checkSlowPoll} = await import("./check_heartbeat.mjs");
  await checkSlowPoll(game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--startup")) {
  const {checkStartup} = await import("./check_heartbeat.mjs");
  await checkStartup(game, __warRoom, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--heartbeat")) {
  const {checkHeartbeat} = await import("./check_heartbeat.mjs");
  await checkHeartbeat(game, __warRoom, broadcastClock, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--feed-hold")) {
  const {checkFeedHold} = await import("./check_expiry.mjs");
  checkFeedHold(game, __warRoom, projects[0], panels[0], controls, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--standby")) {
  const {checkStandby} = await import("./check_crew.mjs");
  checkStandby(game, __warRoom, projects[0], panels[0], controls, tickerText, ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--login")) {
  const {checkLoginHold} = await import("./check_supply.mjs");
  checkLoginHold(game, __warRoom, projects, panels[0], controls, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--hold-deadline")) {
  const {checkHoldDeadline} = await import("./check_expiry.mjs");
  checkHoldDeadline(__warRoom, game, panels[0], relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--standby-transfer")) {
  const {checkStandbyTransfer} = await import("./check_expiry.mjs");
  checkStandbyTransfer(__warRoom, game, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--dispatch-expiry")) {
  const {checkDispatchExpiry} = await import("./check_expiry.mjs");
  checkDispatchExpiry(__warRoom, game, projects[0], relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--probe")) {
  const {checkProbe} = await import("./check_expiry.mjs");
  checkProbe(__warRoom, game, projects[0], panels[0], controls, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--ticker")) {
  const {checkTicker} = await import("./check_expiry.mjs");
  checkTicker(game,tickerText,tokenCounter,relay,ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--warning-source")) {
  const {checkWarningSource} = await import("./check_expiry.mjs");
  checkWarningSource(__warRoom,game,tickerText,relay,ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--window-alerts")) {
  const {checkWindowAlerts} = await import("./check_expiry.mjs");
  checkWindowAlerts(__warRoom,game,panels[0],tickerText,relay,ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--expiry")) {
  const {checkExpiry} = await import("./check_expiry.mjs");
  checkExpiry(__warRoom, game, projects, panels[0], relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--withdrawal")) {
  const {checkWithdrawal} = await import("./check_recall.mjs");
  checkWithdrawal(game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--crossing-recall")) {
  const {checkCrossingRecall} = await import("./check_recall.mjs");
  checkCrossingRecall(__warRoom);
  process.exit(0);
}
if (process.argv.includes("--recall")) {
  const {checkRecall} = await import("./check_recall.mjs");
  checkRecall(mods.get("three").namespace, __warRoom);
  process.exit(0);
}
if (process.argv.includes("--bridge-queue")) {
  const {checkBridgeQueue} = await import("./check_traffic.mjs");
  checkBridgeQueue(game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--priority")) {
  const {checkPriority} = await import("./check_traffic.mjs");
  checkPriority(game, __warRoom, relay, ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--tracks")) {
  const {checkTracks} = await import("./check_traffic.mjs");
  checkTracks(__warRoom, tv);
  process.exit(0);
}
if (process.argv.includes("--suspension")) {
  const {checkSuspension} = await import("./check_traffic.mjs");
  checkSuspension(mods.get("three").namespace, __warRoom);
  process.exit(0);
}
if (process.argv.includes("--traffic")) {
  const {checkTraffic} = await import("./check_traffic.mjs");
  checkTraffic(__warRoom);
  process.exit(0);
}
if (process.argv.includes("--loaded-return")) {
  const {checkReturn} = await import("./check_trip.mjs");
  checkReturn(game,__warRoom,panels[0],relay,ms=>renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--breaker")) {
  const {checkBreaker} = await import("./check_trip.mjs");
  checkBreaker(game,__warRoom,panels[0],relay,ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (supplyTest) {
  const {checkSupplyTrips} = await import("./check_trip.mjs");
  checkSupplyTrips(game,__warRoom,panels[0],relay,ms => renderer.step(tm+=ms),supplyTest);
  process.exit(0);
}
if (process.argv.includes("--trip")) {
  const {checkTrip} = await import("./check_trip.mjs");
  checkTrip(game, __warRoom, projects[0], panels[0], relay, ms => renderer.step(tm+=ms), tv, watch);
  process.exit(0);
}
if (process.argv.includes("--dispatch")) {
  const initial = JSON.stringify(projects);
  const follow = controls.find(b => b.textContent === "Follow Bison");
  assert.ok(follow.hidden && !harvesters.active);
  game.rehearse("lift");
  const legs = new Set();
  const target = __warRoom.target;
  let error = 0;
  for (let frame=0;frame<9000;frame++) {
    renderer.step(tm+=1000/60);
    const h = harvesters.active;
    if (!h) {
      if (legs.has("lower")) break;
      continue;
    }
    assert.ok(!follow.hidden);
    legs.add(h.leg);
    if (h.leg === "out" || h.leg === "back") {
      const pos = h.m.g.position;
      error = Math.max(error,Math.hypot(target.x-pos.x,target.z-pos.z));
    }
  }
  for (const state of ["raise","out","harvest","reverse","back","unload","lower"]) assert.ok(legs.has(state),state);
  assert.ok(error < .5, "Bison camera drift " + error);
  assert.ok(follow.hidden && !harvesters.active);
  assert.equal(JSON.stringify(projects),initial);
  console.log("A full Bison dispatch left all observations unchanged. Maximum camera lag",error);
  process.exit(0);
}
if (process.argv.includes("--bulletins")) {
  const roles = [];
  const transmit = __warRoom.world.transmit;
  __warRoom.world.transmit = (role,seconds) => {
    assert.ok(seconds > 0);
    roles.push(role);
    return transmit(role,seconds);
  };
  const spoken = [], field = projects[0].name;
  __warRoom.sound.speak = (line, role) => spoken.push([line,role]);
  const batch = [{id:"a",type:"tokens-empty",project:field},
    {id:"b",type:"deploy",project:field},{id:"c",type:"needs",project:field}];
  const state = [{...projects[0],needs_count:2,rate_limited:true,pressure:"empty"}];
  game.update(state,batch);
  assert.deepEqual(spoken,[[field+" hit a rate limit. Hold the harvesters.","VERA"]]);
  game.update(state,batch);
  assert.equal(spoken.length,1);
  game.update(state,[{id:"d",type:"needs",project:field},{id:"e",type:"health-failed",system:"nas"}]);
  assert.equal(spoken.length,2);
  assert.equal(spoken[1][0],"Storage health check failed.");
  game.update(state,[{id:"f",type:"needs",project:field}],{},Date.now()-46000);
  assert.equal(spoken.length,2);
  // An idle correspondent can report a measured owner wait. No synthetic
  // request event, and an unchanged poll must respect the repeat cooldown.
  const waiting = [{...projects[0],agents:3,agents_waiting:2,busyness:"idle"}];
  game.update(waiting);
  renderer.step(tm+=21000);
  renderer.step(tm+=20);
  assert.deepEqual(spoken[2],["2 agents at "+field+" are waiting for your input.","VERA"]);
  game.update(waiting);
  renderer.step(tm+=21000);
  renderer.step(tm+=20);
  assert.equal(spoken.length,3);
  assert.deepEqual(roles,spoken.map(line=>line[1]));
  console.log("One field report per batch, replay suppression and stale muting passed.");
  process.exit(0);
}
if (process.argv[4] === "--still") {
  const [path, view, hour, ticks = "90", practice, clicks = "1"] = process.argv.slice(5);
  assert.ok(path && view && Number(hour) >= 0 && Number(hour) < 24);
  assert.ok(Number.isInteger(+ticks) && +ticks > 0 && +ticks <= 9000);
  game.setView({hour:+hour});
  if (practice === "on-air") assert.ok(__warRoom.world.transmit("VERA", 8));
  else if (practice) game.rehearse(practice);
  const button = controls.find(x => x.textContent === view);
  assert.ok(button, "Unknown camera " + view);
  if (view.startsWith("Track ")) {
    for (let i=0; i<600 && button.hidden; i++) renderer.step(tm+=1000/60);
    assert.ok(!button.hidden, "No contact in the demo");
  }
  assert.ok(Number.isInteger(+clicks) && +clicks > 0 && +clicks <= 64);
  for (let i=0; i<+clicks; i++) button.onclick();
  for (let i=0; i<+ticks; i++) renderer.step(tm+=1000/60);
  const {exportMap} = await import("./map_still.mjs");
  exportMap(mounted, cam, __warRoom.target, mods.get("three").namespace, path);
  process.exit(0);
}
if (process.argv.includes("--touchdown")) {
  const {checkTouchdown} = await import("./check_crew.mjs");
  checkTouchdown(mods.get("three").namespace,game,__warRoom,relay,ms => renderer.step(tm+=ms));
  process.exit(0);
}
if (process.argv.includes("--courier")) {
  const {checkCourier} = await import("./check_crew.mjs");
  checkCourier(game,__warRoom,tv,controls,ms => renderer.step(tm+=ms),globalThis.assets);
  process.exit(0);
}
if (process.argv.includes("--crew")) {
  const advance = () => renderer.step(tm+=1000/60);
  checkCrew(mods.get("three").namespace,game,__warRoom,projects,advance);
  checkHandoff(game,__warRoom,projects[0],controls,panels[0],advance);
  process.exit(0);
}
if (process.argv.includes("--approaches")) {
  const force = projects.map(p => ({...p, power:"ON", state:"active", busyness:"overloaded"}));
  const seen = new Set();
  let count = 0;
  // Machines leave the Foundry one by one at random moments. Give the last
  // of the four time to set out before the first wave is called off.
  for (let frame=0; frame<3300; frame++) {
    if (frame === 0 || frame === 1250) game.update(force);
    if (frame === 1200 || frame === 1800) game.update([]);
    renderer.step(tm+=1000/60);
    const lanes = new Set();
    for (const unit of raiders) {
      assert.ok(!lanes.has(unit.n.zone), "blocked approach " + unit.n.zone);
      lanes.add(unit.n.zone);
      seen.add(unit.n.zone);
      for (const other of raiders) if (unit !== other) {
        assert.ok(unit.r.position.distanceTo(other.r.position) > 2.6, "machine clearance");
      }
    }
    count = Math.max(count,lanes.size);
  }
  assert.ok(seen.size === 4 && count === 4 && !raiders.length);
  console.log("Simultaneous attacks on four ramps, withdrawal and re-entry passed.");
  process.exit(0);
}
if (process.argv.includes("--support")) {
  const {Box3} = mods.get("three").namespace;
  const button = controls.find(x => x.textContent === "Support sites");
  const sites = __warRoom.world.supportSites;
  const visible = sites.filter(g => g.visible);
  assert.ok(button && !button.hidden);
  assert.deepEqual([...new Set(visible.map(g => g.children[0].name))].sort(),
    ["bunker", "comms", "fuel", "supply", "tents"]);
  for (const site of visible) {
    button.onclick();
    assert.equal(button.title, site.name);
    if (!tv) {
      const spot = site.getWorldPosition(new Vector3());
      spot.y += .21*site.scale.x;
      cam.updateMatrixWorld();
      mounted.updateMatrixWorld(true);
      spot.project(cam);
      const pick = __warRoom.pickAt((spot.x+1)*960, (1-spot.y)*540);
      assert.equal(pick?.title, site.name);
      __warRoom.openPanel(pick);
      const info = panels[0].innerHTML;
      assert.ok(info.includes(site.name) && info.includes("Projects in this zone"));
      for (const n of nodes.values()) {
        assert.equal(info.includes('data-desk="project/'+n.p.name+'"'), n.zone === pick.zone);
      }
    }
    const [building, car] = site.children;
    site.updateWorldMatrix(true, true);
    const local = site.matrixWorld.clone().invert();
    const bounds = new Box3(), raised = new Box3(), lane = new Box3();
    for (const item of site.children) item.traverse(o => {
      const pos = o.geometry?.attributes.position;
      if (!pos) return;
      const matrix = local.clone().multiply(o.matrixWorld);
      for (let i=0; i<pos.count; i++) {
        const v = new Vector3().fromBufferAttribute(pos,i).applyMatrix4(matrix);
        bounds.expandByPoint(v);
        if (item === car) lane.expandByPoint(v);
        else if (v.y > .08) raised.expandByPoint(v);
      }
    });
    assert.ok(raised.max.y >= 1.9 && bounds.min.x >= -3.81 && bounds.max.x <= 3.81);
    assert.ok(bounds.min.z >= -3.01 && bounds.max.z <= 3.01);
    if (["fuel","supply","bunker"].includes(building.name)) {
      assert.ok(car && lane.min.x > raised.max.x + .12, site.name+" service lane");
    }
  }
  if (!tv) {
    window.__shipopsPreview = false;
    renderer.step(tm+=46000);
    assert.ok(panels[0].innerHTML.includes("Waiting for a fresh reading."));
    assert.ok(!panels[0].innerHTML.includes("data-desk="));
    game.update(projects);
    assert.ok(panels[0].innerHTML.includes("data-desk="));
    window.__shipopsPreview = true; // Resume untimed layout changes.
  }
  game.update([]);
  assert.ok(sites.some(g => g.visible));
  if (!tv) assert.ok(panels[0].innerHTML.includes("No projects in this zone."));
  game.update(["core","edge","lab-docker","yard"].flatMap(runs_on =>
    Array.from({length:24},(_,i)=>({...projects[0],stage:"Live",runs_on,name:runs_on+i}))));
  assert.ok(sites.every(g => !g.visible) && button.hidden);
  if (!tv) assert.ok(panels[0].hidden);
  game.update([]);
  assert.ok(!button.hidden);
  console.log("Support sites, vehicle clearance and project turnover passed.");
  process.exit(0);
}
if (process.argv.includes("--rehearsal")) {
  const state = JSON.stringify(projects);
  game.rehearse("runners");
  assert.equal(__warRoom.barracks.bays.get("linux").status, "Drill · Start light");
  for (const action of ["scan", "flight", "ship", "vault", "plant"]) game.rehearse(action);
  for (let i=0; i<64; i++) renderer.step(tm+=1000/60);
  assert.ok(__warRoom.supply.active);
  assert.equal(harvesters.count, 1);
  assert.equal(JSON.stringify(projects), state);
  for (let i=0; i<450; i++) renderer.step(tm+=1000/60);
  assert.ok(!__warRoom.supply.active);
  assert.ok(!__warRoom.barracks.bays.get("linux").cues.length);
  assert.equal(harvesters.plant.g.userData.project, harvesters.bays.claude.project?.name);
  console.log("Offline rehearsals drive the map without changing project records.");
  process.exit(0);
}
const {character} = mods.get("war/js/models.js").namespace;
for (const kind of ["soldier","worker","mech"]) {
  const rig = character(globalThis.assets, kind, 0x2fb8a8);
  assert.ok(rig);
  if (kind === "mech") assert.ok(rig.muzzle);
  for (const motion of ["idle","walk","work","carry","attack","hit","celebrate","retreat"]) {
    assert.ok(rig.actions[motion], kind + " lacks " + motion);
    rig.play(motion); rig.mixer.update(.35);
    assert.equal(rig.actions[motion].isRunning(),true);
  }
  assert.equal(rig.actions.Shoot_Small,rig.actions.attack);
  assert.equal(rig.actions.Interact,rig.actions.work);
}
for (const asset of ["worker","courier","robot","robotPC","exchange","bison","infrastructure","defence"]) {
  assert.ok(globalThis.assets[asset], asset);
  assert.equal(!!globalThis.assets[asset+"Hero"], !tv, asset);
}
assert.deepEqual(workshopLoads, [tv ? "workshop-low.glb" : "workshop.glb"]);
assert.ok(globalThis.assets.workshop.clips.length);
const {apple, windows} = workshops.bays;
function expectBay(bay, jobs = [], queued = null) {
  assert.equal(bay.known, queued !== null);
  assert.equal(bay.queued, queued);
  assert.deepEqual([...bay.jobs].sort((a,b) => a-b), jobs);
  assert.equal(bay.active, jobs.length > 0);
  assert.equal(bay.sparks.visible, bay.active);
}
expectBay(apple);
expectBay(windows);
const builders = [
  {kind:"apple", running:[19], queued:2},
  {kind:"windows", running:[], queued:3},
  {kind:"apple", running:[7], queued:4},
];
const position = bay => bay.torch.getWorldPosition(new Vector3());
function checkExpiry(receivedAt) {
  // Jump the browser clock, simulating a suspended tab with no further polls.
  // The relay displays its last snapshot four seconds behind the direct view.
  const deadline = receivedAt + 45000 + (relay ? 4000 : 0);
  renderer.step(tm = deadline - 500);
  expectBay(apple, [7,19], 6);
  renderer.step(tm = deadline + 500);
  expectBay(apple);
  expectBay(windows);
}
function census() {
  __warRoom.traffic?.(cam);
  cam.updateMatrixWorld();
  mounted.updateMatrixWorld();
  const frustum = new Frustum().setFromProjectionMatrix(new Matrix4().multiplyMatrices(
    cam.projectionMatrix,cam.matrixWorldInverse));
  let total = 0, calls = 0;
  mounted.traverseVisible(o => {
    if (!o.isMesh || (o.frustumCulled && !frustum.intersectsObject(o))) return;
    const geo = o.geometry, count = o.isInstancedMesh ? o.count : 1;
    const tris = count * (geo.index || geo.attributes.position).count/3;
    total += tris;
    calls += Array.isArray(o.material) ? geo.groups.length : 1;
  });
  return {total:Math.round(total),calls};
}
function activeGate(zone) {
  const where = __warRoom.world.defences[zone].roof;
  let rig;
  mounted.traverseVisible(o => {
    if (o.name === "Interlock" && o.getWorldPosition(new Vector3()).distanceTo(where) < 1) rig = o.parent;
  });
  assert.ok(rig,zone + " missing gate rig");
  return rig;
}
function visor(zone) {
  let lamp;
  activeGate(zone).traverse(o => { if(o.material?.name === "Interlock lamp") lamp = o.material; });
  return lamp;
}
function checkDefence() {
  const frames = count => { for(let i=0;i<count;i++) renderer.step(tm+=1000/60); };
  const board = ["alpha","beta","gamma"].map((name,i) =>
    ({name,state:"active",stage:"Building",runs_on:i===2?"edge":"core",ci:"running",busyness:"idle"}));
  const event = (type,project = "alpha") => ({type,project});
  const part = name => activeGate("core").getObjectByName(name);
  const cloth = name => nodes.get(name).flag.cloth;
  game.update(board,[event("scan-blocked","unknown"),event("release")]);
  frames(6);
  const lowered = cloth("alpha").position.y;
  assert.ok(lowered < 1 && !part("Damage").visible && !part("Arc").visible);
  assert.equal(visor("core").emissiveIntensity,0);
  const home = part("Carriage").position.x;
  board[0] = {...board[0],pipeline:{live:"passed"}};
  game.update(board,[event("gate-refused"),event("ci-fail"),event("live")]);
  frames(80);
  assert.ok(visor("core").emissiveIntensity > 0 && part("Cradle").rotation.x > 0);
  assert.equal(visor("core").emissive.getHex(),0xff2911);
  assert.equal(visor("edge").emissiveIntensity,0);
  assert.ok(part("Damage").visible && part("Arc").visible);
  assert.notEqual(part("Carriage").position.x,home);
  assert.ok(Math.abs(part("Ram").scale.y+part("Torch").position.y) < .001);
  assert.ok(cloth("alpha").position.y > lowered && cloth("beta").position.y === lowered);
  board[1] = {...board[1],release:"live"};
  game.update(board,[event("scan-blocked"), event("ci-fail","beta"), event("ci-pass"),
    event("release-live","beta")]);
  frames(50);
  assert.equal(visor("core").emissive.getHex(),0xff8b12);
  assert.ok(part("Damage").visible && cloth("beta").position.y > lowered);
  frames(800);   // the gate locks a second time when it catches the infiltrator
  assert.ok(part("Damage").visible && !part("Arc").visible);
  assert.equal(visor("core").emissiveIntensity,0);
  assert.equal(part("Carriage").position.x,home);
  assert.ok(cloth("beta").position.y > 2 && cloth("alpha").position.y > 2);
  game.update(board,[event("ci-pass","beta")]);
  frames(4);
  assert.ok(!part("Damage").visible);
  game.update(board,[event("ci-fail")]);
  frames(4);
  assert.ok(part("Damage").visible);
  game.update([]);
  frames(4);
  assert.ok(!part("Damage").visible);
}
function checkSite() {
  const {projectSite} = mods.get("war/js/buildings.js").namespace;
  const {Box3} = mods.get("three").namespace;
  const site = projectSite(globalThis.assets, "test");
  const other = projectSite(globalThis.assets, "other");
  const material = (root, name) => {
    let found;
    root.traverse(o => { if(o.material?.name === name) found = o.material; });
    return found;
  };
  const warning = {tokens:15, pressure:"low", harness:"opencode"};
  for (const [detail, root] of site.group.children.entries()) {
    const part = name => root.getObjectByName(name);
    const alarm = material(root,"Alarm");
    // The same harness can spend at either exchange. Only the provider
    // selects the blue local cache light.
    site.sync({...warning,provider:"api"},60,true);
    assert.equal(material(root,"Use").emissive.getHex(),0xffb84a);
    site.sync({...warning,provider:"local"},60,true);
    site.update(detail,true,.78,0,1);
    other.sync({login:"needs_login"},1,false);
    other.update(detail,false,0,0,1);
    assert.equal(alarm.emissive.getHex(),0xffae19);
    assert.equal(material(other.group,"Alarm").emissive.getHex(),0xff3b2c);
    assert.equal(material(root,"Use").emissive.getHex(),0x4da6e8);
    assert.equal(part("Fill").scale.y,.25);
    assert.ok(part("Lid").rotation.x < 0 && part("Lens").position.y > 1.9);
    assert.ok(part("Deck0").visible && !part("Deck2").visible);
    // Sample every tenth of a second through a full cycle. Use the actual
    // mesh vertices because the rotated jib's local box includes empty space.
    const hook = part("Hook"), cable = part("Cable"), crane = part("Crane");
    let low = Infinity, high = -Infinity;
    for (let k = 0; k <= 160; k++) {
      site.update(detail,true,2.22,k/10,.1);
      root.updateMatrixWorld(true);
      const swept = new Box3().setFromObject(crane,true);
      const deck = new Box3().setFromObject(part("Scaffold"),true);
      const load = new Box3().setFromObject(hook,true);
      assert.ok(swept.min.x > -3.8 && swept.max.x < 3.8 && swept.min.z > -2.9 && swept.max.z < 4.5);
      assert.ok(load.min.y > deck.max.y && part("Deck2").visible);
      assert.ok(Math.abs(hook.position.y + cable.scale.y) < .001);
      low = Math.min(low,load.min.y);
      high = Math.max(high,load.min.y);
    }
    assert.ok(high - low > .65);
    site.sync({},1,false);
    site.update(detail,false,0,16,1);
    assert.ok(!part("Fill").visible && !crane.visible && !part("Scaffold").visible);
    assert.ok(part("Lid").rotation.x > 1.5 && part("Lens").position.y < .45);
    assert.equal(alarm.emissiveIntensity,0);
    assert.equal(material(root,"Attention").emissiveIntensity,0);
  }
  site.dispose();
  other.dispose();
}
if (process.argv.includes("--convoys")) {
  const {checkConvoys} = await import("./check_convoys.mjs");
  checkConvoys(mods.get("three").namespace, mounted, main.namespace.ZONES, __warRoom, game, () => renderer.step(tm+=1000/60));
  process.exit(0);
}
if (process.argv.includes("--placement")) {
  const zones = main.namespace.ZONES;
  checkLots(zones, __warRoom.world.gates);
  for (const key of ["bridge","hall","watchtower","fir","apron","perimeter","motorPool"]) assert.ok(globalThis.assets[key],key);
  for (let i=0;i<6;i++) renderer.step(tm+=1000/60);
  for (const n of nodes.values()) {
    const spaces = Array.from({length:__warRoom.baysOf(n).count},(_,i)=>__warRoom.rallyOf(n,i).toArray().join(","));
    assert.ok(spaces.length >= 4);
    assert.equal(new Set(spaces).size,spaces.length);
  }
  checkPlacement(mods.get("three").namespace, mounted, zones, __warRoom);
  checkArmoury(mods.get("three").namespace, game, __warRoom, projects, tv);
  checkSupply(mods.get("three").namespace, game, __warRoom, projects, tv);
  const ruins = __warRoom.ruins;
  const { Box3, Raycaster } = mods.get("three").namespace;
  assert.equal(ruins.picks.length, 2);
  assert.ok(ruins.picks.every(mesh => !mesh.visible));
  const retired = Array.from({length: 51}, (_,i) => "retired-" + i);
  game.update(projects, [], {}, Date.now(), [], {retired});
  ruins.update(1, tm);
  mounted.updateMatrixWorld();
  assert.ok(ruins.picks.every(mesh => mesh.count === 48));
  const footprints = [];
  for (let i = 0; i < 48; i++) {
    const bounds = new Box3(), matrix = new Matrix4();
    for (const mesh of ruins.picks) {
      mesh.getMatrixAt(i, matrix);
      mesh.geometry.computeBoundingBox();
      bounds.union(mesh.geometry.boundingBox.clone().applyMatrix4(matrix));
    }
    // The terrace sits entirely north of the gates, traffic lanes, water and bays.
    assert.ok(bounds.max.z < -22 && bounds.max.x < -5);
    assert.ok(footprints.every(other => !other.intersectsBox(bounds)));
    footprints.push(bounds);
    const r = ruins.at(i);
    const ray = new Raycaster(new Vector3(r.x, 8, r.z), new Vector3(0, -1, 0));
    const hit = ray.intersectObjects(ruins.picks)[0];
    assert.equal(ruins.at(hit.instanceId).title, retired[i]);
  }
  if (!tv) {
    const selected = ruins.at(18);
    __warRoom.openPanel(selected);
    assert.equal(__warRoom.target.x, selected.x);
    assert.equal(__warRoom.target.z, selected.z);
  }
  assert.equal(ruins.find(retired[50]).title, retired[50]);
  assert.equal(ruins.picks[0].count, 3);
  game.update(projects);
  assert.ok(ruins.picks.every(mesh => !mesh.visible));
  for (const label of ["Outpost","Checkpoint","Flight deck"]) {
    controls.find(b => b.textContent === label).onclick();
    assert.ok(cam.position.toArray().every(Number.isFinite));
  }
  const pool = __warRoom.world.motorPools.find(g => g.visible);
  assert.ok(pool && pool.children.length === 6);
  controls.find(b => b.textContent === "Motor pool").onclick();
  const where = pool.getWorldPosition(new Vector3());
  assert.ok(cam.position.distanceTo(where) < 71);
  controls.find(b => b.textContent === "Project bases").onclick();
  for (let i=0;i<6;i++) renderer.step(tm+=1000/60);
  const first = nodes.values().next().value;
  assert.equal(first.body.children[tv ? 0 : 1].visible, true);
  checkSite();
  checkDefence();
  checkGrowth(mods.get("three").namespace,game,__warRoom,()=>renderer.step(tm+=1000/60));
  console.log("Gate events, CI repair, hoists, site animation and sweep, gate clearances, loaded map, rally spacing, retirement and 1–64 projects per zone passed.");
  process.exit(0);
}
const wide = census();
assert.equal(harvesters.count,0);
const drone = [...nodes.values()].flatMap(n => n.workers.children).find(w => w.userData.drone);
assert.ok(drone);
if (relay) {
  const observed = Date.now()+15000;
  const p = projects.find(x => x.state === "active" && x.harness === "claude");
  const change = projects.map(x => ({...x, prs_waiting:1}));
  const receivedAt = tm;
  const zone = nodes.get(p.name).zone;
  game.update(change,[{type:"harvest",project:p.name,amount:10},{type:"scan-blocked",project:p.name}],{},observed,builders,{retired:["old"]});
  const step = () => renderer.step(tm+=1000/60);
  for (let i=0; i<230; i++) step();
  assert.equal(harvesters.count,0);
  expectBay(apple);
  assert.equal(nodes.get(p.name).p.prs_waiting,p.prs_waiting);
  assert.equal(__warRoom.ruins.find("old"), null);
  assert.equal(visor(zone).emissiveIntensity,0);
  for (let i=0; i<20; i++) step();
  assert.equal(harvesters.count,1);
  assert.equal(__warRoom.ruins.find("old").title, "old");
  assert.ok(visor(zone).emissiveIntensity > 0);
  expectBay(apple, [7,19], 6);
  expectBay(windows, [], 3);
  assert.equal(nodes.get(p.name).p.prs_waiting,1);
  game.update(projects,[],{},observed-1);
  for (let i=0; i<250; i++) step();
  assert.equal(nodes.get(p.name).p.prs_waiting,1);
  expectBay(apple, [7,19], 6);
  checkExpiry(receivedAt);
  assert.equal(__warRoom.ruins.find("old"), null);
  assert.equal(game.stale, true);
  const next = observed + 60000;
  game.update(projects, [], {}, next);
  for (let i=0; i<255; i++) step();
  assert.equal(game.stale, false);
  console.log("Relay holds the snapshot and delivery together for four seconds and rejects stale polls.");
  process.exit(0);
}
game.loadingDemo();
const truck = [...harvesters._fleet()][0][1];
const active = projects.map(p => ({...p,busyness:"idle"}));
const step = () => renderer.step(tm+=1000/60);
let tracked = false, peak = wide.total, overview;
for (let f=0; f<4800; f++) {
  step();
  if (f===120) { game.setView({hour:22}); assert.equal(env.phase.night,1); }
  if (f===110 || f===235) {
    const fixtures = mounted.children.filter(o => o.isPointLight && o.name === "Work light" && !o.castShadow);
    assert.equal(fixtures.length, tv ? 2 : 4);
    assert.ok(fixtures.every(l => Number.isFinite(l.position.x + l.position.y + l.position.z)));
    assert.ok(fixtures.some(l => f===110 ? l.intensity === 0 : l.intensity > 0));
    const sun = mounted.children.find(o => o.isDirectionalLight);
    assert.ok(sun.shadow.camera.right >= 9 && sun.shadow.camera.right <= 64);
  }
  if (f===240) { game.setView({kind:"storm",hour:16}); assert.equal(env.weather.kind,"storm"); }
  if (f===520) assert.ok(harvesters.bays.claude.frame>170);
  if (f===640) assert.equal(truck.cargo,1);
  if (f>90 && !tracked && raiders.some(r => r.pc && !r.rise && !r.dying && !r.withdrawing)) {
    const unit = raiders.find(r => r.pc && !r.rise && !r.dying && !r.withdrawing);
    const original = unit.c, count = __warRoom.mixers.size;
    const click = name => controls.find(b => b.textContent === name).onclick();
    const phase = original.current.time / original.current.getClip().duration;
    const position = unit.r.position.clone();
    click("Track Magpie");
    assert.equal(unit.c.kind, tv ? "robotPC" : "robotPCHero");
    assert.ok(unit.r.position.equals(position));
    const gate = __warRoom.world.gates[unit.n.zone];
    const zone = main.namespace.ZONES[unit.n.zone];
    assert.ok((cam.position.z-position.z)*(gate.z-zone.z) > 0, "track from outside the gate");
    assert.ok(__warRoom.target.y > position.y);
    assert.ok(Math.abs(unit.c.current.time / unit.c.current.getClip().duration - phase) < 1e-6);
    assert.ok(__warRoom.mixers.has(unit.c.mixer));
    assert.equal(__warRoom.mixers.size, count);
    click("Outpost");
    assert.equal(unit.c, original);
    assert.ok(__warRoom.mixers.has(original.mixer) && original.current.isRunning());
    assert.equal(__warRoom.mixers.size, count);
    click("Track Magpie");
    tracked = true;
  }
  if (f===1080) {
    __warRoom.overview(); __warRoom.slim?.update(30);   // as the next picture draws it
    overview = census();
  }
  if (f===1100) game.update(active);
  if (f===1200) game.update(active.map(p => ({...p,pressure:"empty",prs_waiting:1})));
  if (f===1410) {
    assert.ok(drone.position.y < -.21);
    assert.match(nodes.get(active[0].name).decision,/approval/);
    game.update(active.map(p => ({...p,pressure:"normal",agents_waiting:0})));
  }
  if (f===1640) {
    assert.ok(drone.position.y>.35);
    assert.equal(nodes.get(active[0].name).decision,"");
  }
  if (f%240===0) peak = Math.max(peak,census().total);
}
const drawn = tv && __shipopsTV.frames;
// Traffic at the crossing can hold the truck for a good 20 seconds. It must still get home.
for (let f=0; f<1800 && truck.leg !== "idle"; f++) step();
assert.ok(tracked);
assert.equal(raiders.length,0);
assert.equal(truck.leg,"idle");
assert.equal(resizeCount,1);
if (tv) {
  assert.equal(drawn,2400);
  assert.ok(Math.max(overview.total, peak) < 300000);
}
game.update([]);
assert.equal(nodes.size,0);
assert.equal(harvesters.count,0);
console.log({tv,wide,overview,peak,resizeCount,draws:globalThis.__shipopsTV?.frames});
// Use an empty project list so unrelated activity cannot drive the workshops.
const observed = Date.now() + 15000;
const receivedAt = tm;
game.update([], [], {}, observed, builders);
expectBay(apple, [7,19], 6);
expectBay(windows, [], 3);
function checkMotion(working, waiting) {
  const start = position(working), rest = position(waiting);
  let travel = 0;
  for (let frame = 0; frame < 90; frame++) {
    step();
    travel = Math.max(travel, position(working).distanceTo(start));
    assert.ok(position(waiting).distanceTo(rest) < 1e-5, "inactive gantry moved");
  }
  assert.ok(travel > .01, "working gantry did not move");
}
checkMotion(apple, windows);
checkExpiry(receivedAt);
game.update([], [], {}, observed + 60000, [
  {kind:"apple", running:[], queued:0}, {kind:"windows", running:[30], queued:0},
]);
expectBay(apple, [], 0);
expectBay(windows, [30], 0);
checkMotion(windows, apple);
game.update([], [], {}, observed + 75000);
expectBay(apple);
expectBay(windows);
console.log("Delivery, pursuit, withdrawal, landing, human review, recovery and workshops passed.");
process.exit(0);
