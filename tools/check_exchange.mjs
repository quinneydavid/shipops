// Node 22.15+ can run the production Three.js modules without a GPU or a web server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
const base = new URL("../shipops/web/", import.meta.url);
registerHooks({ resolve(spec, parent, next) {
  if (spec === "three") spec = "/static/vendor/three.module.min.js";
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href, shortCircuit:true};
  return next(spec, parent);
}});
const THREE = await import("three");
const {GLTFLoader} = await import("/static/vendor/three-addons/loaders/GLTFLoader.js");
const {createHarvesters,remaining} = await import("/static/js/harvest.js");
const {tripStatus,createTripReadout} = await import("/static/js/operations.js");
const V = (x,z) => new THREE.Vector3(x,0,z);
const scene = new THREE.Scene(), loader = new GLTFLoader(), models = {};
for (const kind of ["exchange","bison","blackstart"]) {
  for (const [suffix,key] of [["-low",""],["-mid","Mid"],["","Hero"]]) {
    const bytes = readFileSync(new URL("static/models/"+kind+suffix+".glb",base));
    const gltf = await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),"");
    models[kind+key] = {scene:gltf.scene,clips:gltf.animations};
  }
}
const liftBytes = readFileSync(new URL("static/models/motor-lift-low.glb",base));
models.motorLift = await loader.parseAsync(liftBytes.buffer.slice(liftBytes.byteOffset,liftBytes.byteOffset+liftBytes.byteLength),"");
const world = {
  heightAt: () => 0, gates: {core:V(-15.5,-4), edge:V(14,-6)}, fields: {claude:V(-32,21.5),local:V(-26,26)},
  route(a,b) {
    const points = [V(-15.5,-3), V(-15.5,3), V(-27,3), V(-27,16.5)];
    if (b.equals(this.gates.core)) points.reverse();
    return [...points, b.clone()];
  }
};
let zoom = 6;
const room = createHarvesters(scene,world,{models,getZoom:()=>zoom});
const alpha = {name:"alpha",state:"active",harness:"claude",quota:{five_hour:{used_percentage:65}}};
const beta = {name:"beta",state:"active",harness:"claude"};
const projects = [alpha,beta], nodes = new Map(projects.map((p) => [p.name,{zone:"core"}]));
const spend = (p) => ({type:"harvest",project:p.name,amount:37});
room.sync(projects,nodes);
const bay = room.bays.claude;
assert.equal(room.depart(nodes.get(alpha.name)),null,"No offline dispatch from live view");
const lamps = new Set();
scene.traverse(o=>{if(o.material?.name==="LiftSignal") lamps.add(o.material);});
assert.equal(lamps.size,2);
const [core,edge] = lamps;
const idle = edge.emissive.getHex();
const arrivals = [];
nodes.get(alpha.name).site = {delivery:t=>arrivals.push(t)};
assert.equal(room.count,0);
assert.equal(bay.amount,.35);
assert.equal(remaining(beta),null);
room.sync(projects,nodes,[spend(alpha),spend(beta)]);
assert.equal(room.count,1);
const remoteBody = bay.rig.m.g;
let t=0;
const step=()=>room.update(t+=.05,.05);
const [first, second] = [...room._fleet()].map(([, h]) => h);
const waitFor=(fn)=>{for(let n=0;n<8000;n++){if(fn())return;step()}throw Error("timeout "+first.leg+" "+first.i)};
assert.ok(!remoteBody.visible && !first.m && !second.m);
waitFor(()=>remoteBody.visible);
assert.equal(remoteBody.userData.project,alpha.name);
assert.equal(first.leg,"raise");
assert.equal(room.active,first);
assert.notEqual(core.emissive.getHex(),idle);
assert.equal(edge.emissive.getHex(),idle);
assert.equal(first.shutter.name,"Shutter");
assert.ok(first.m.g.position.y < first.home.y-1.2 && first.shutter.scale.z < .01);
assert.equal(second.m,null);
waitFor(()=>first.leg==="harvest" && bay.frame>120);
assert.equal(bay.holder,first);
assert.equal(core.emissive.getHex(),idle);
assert.ok(bay.loading);
const plant = () => room.plant.g.children.find(o => o.visible);
const fork = () => plant().getObjectByName("Sled");
const recovery = () => plant().getObjectByName("RecoveryHead");
const rest = models.blackstartHero.scene.getObjectByName("RecoveryHead").position.y;
const stroke = recovery().position.y;
assert.ok(rest-stroke > .8,"receiving jaw did not lower");
const travel = fork().position.x;
assert.ok(travel > 15);
assert.ok(plant().getObjectByName("RecoveredBoard").visible);
function lampOf(root, circuit) {
  let lamp;
  root.traverseVisible(o=>{ if (o.material?.name.replace("_", " ")===circuit+" lamp") lamp=o.material; });
  assert.ok(lamp,"missing Blender "+circuit+" lamp");
  return lamp;
}
const stopLamp = root=>lampOf(root,"Stop");
const hazard = root=>lampOf(root,"Hazard");
const reversing = root=>lampOf(root,"Reverse");
const amber = hazard(first.m.g), white = reversing(first.m.g);
const dark = amber.emissiveIntensity;
const tail = stopLamp(first.m.g);
const running = tail.emissiveIntensity;
const templateLamp = stopLamp(models.bisonHero.scene);
const templateLevel = templateLamp.emissiveIntensity;
const paused=bay.frame;
room.sync([{...alpha,pressure:"empty"},beta],nodes);
for(let i=0;i<60;i++)step();
assert.equal(bay.frame,paused);
for (zoom of [6,17,28,6]) {
  step();
  assert.equal(recovery().position.y,stroke,"detail switch moved the suspended jaw");
  const jaw = new THREE.Box3().setFromObject(recovery(),true);
  const deck = room.plant.g.position.y + 3.065 * room.plant.g.scale.y;
  assert.ok(jaw.min.y > deck + .05,"jaw hit the strapped PCs below");
  assert.ok(!jaw.intersectsBox(new THREE.Box3().setFromObject(fork(),true)));
  assert.ok(stopLamp(first.m.g).emissiveIntensity > running,"supply pause did not light the brakes");
  assert.equal(templateLamp.emissiveIntensity,templateLevel,"changed the shared GLB");
  assert.equal(hazard(first.m.g),amber);
  assert.equal(reversing(first.m.g),white);
  assert.ok(amber.emissiveIntensity>dark && white.emissiveIntensity===dark);
  assert.notEqual(amber,hazard(models.bisonHero.scene));
}
assert.equal(fork().position.x,travel);
assert.equal(bay.amount,0);
room.sync([{...alpha,pressure:"normal"},beta],nodes);
waitFor(()=>bay.frame>200);
assert.equal(stopLamp(first.m.g).emissiveIntensity,running,"brake lamps stuck after supply recovery");
for (zoom of [6,17,28,6]) {
  step();
  assert.ok(fork().position.x < travel);
  const v=bay.g.children.find(o=>o.visible);
  const pack=v.getObjectByName("Cartridge");
  assert.ok(pack.visible && Math.abs(pack.position.z - (1.8 + (bay.frame-137) * 7.2435 / 70)) < .01 && pack.position.y > 4, JSON.stringify(pack.position));
  assert.equal(v.getObjectByName("Capacity").scale.x,.35);
}
waitFor(()=>first.leg==="reverse");
assert.equal(first.cargo,1);
assert.equal(bay.loading,false);
assert.equal(amber.emissiveIntensity,dark);
assert.equal(white.emissiveIntensity,dark);
waitFor(()=>first.elapsed>1.2);
assert.ok(white.emissiveIntensity>dark,"reversing off the loader");
waitFor(()=>first.leg==="back");
assert.equal(white.emissiveIntensity,dark,"loaded truck drives home facing forward");
assert.equal(bay.frame,0);
assert.equal(recovery().position.y,rest,"jaw did not retract after pickup");
waitFor(()=>first.leg==="lower");
assert.ok(first.m.g.visible && !second.m);
waitFor(()=>first.leg==="idle");
assert.ok(!remoteBody.visible && !first.m && first.shutter.scale.z === 1);
assert.equal(first.cargo,0);
assert.equal(arrivals.at(-1),1);
assert.ok(arrivals.some(t=>t>0 && t<1));
waitFor(()=>[...room._fleet()].every(([,h])=>h.leg==="idle"));
assert.equal(room.focus,null);
// A healthy quota is independent of a reported rate limit. The loader must
// stay paused if the limit reading drops out, even with a weekly balance.
room.sync(projects,nodes,[spend(alpha)]);
waitFor(()=>first.leg==="harvest" && bay.frame>84);
const lockedFrame = bay.frame;
room.sync([{...alpha,pressure:"empty",rate_limited:true},beta],nodes);
room.sync([{...alpha,pressure:"normal"},beta],nodes);
for (let i=0; i<30; i++) step();
assert.equal(bay.frame,lockedFrame);
room.sync([{...alpha,rate_limited:false},beta],nodes);
waitFor(()=>bay.frame>lockedFrame);
waitFor(()=>first.leg==="idle");
// A brief interruption stops the outbound truck. If it clears before
// recall, resume the same trip from rest without replaying the token delta.
room.sync(projects,nodes,[spend(alpha)]);
waitFor(()=>first.leg==="out" && first.mover.v>1.2);
const stoppedAt = first.m.g.position.clone();
room.sync([{...alpha,rate_limited:true},beta],nodes);
const pulse = new Set();
for(let i=0;i<60;i++) { step(); pulse.add(amber.emissiveIntensity); }
assert.ok(Math.min(...pulse)>dark && Math.max(...pulse)-Math.min(...pulse)>1.9);
assert.ok(first.m.g.position.equals(stoppedAt) && first.mover.v===0);
room.sync([{...alpha,rate_limited:false},beta],nodes);
step();
assert.equal(amber.emissiveIntensity,dark,"warning stuck after a brief hold");
assert.ok(first.leg==="out" && first.mover.v>0 && first.mover.v<=first.mover.accel*.05);
waitFor(()=>first.leg==="harvest");
waitFor(()=>first.leg==="idle");
assert.ok(!bay.holder && !bay.queue.length);
// One exhausted subscription must not strand other customers of this bay.
room.sync(projects,nodes,[spend(alpha),spend(beta)]);
waitFor(()=>first.leg==="harvest" && bay.frame>90);
room.sync([{...alpha,pressure:"empty"},beta],nodes);
room.sync([{...alpha,quota:undefined,rate_limited:false},beta],nodes);
waitFor(()=>first.leg==="cancel");
waitFor(()=>bay.holder?.p.name==="beta");
assert.equal(first.cargo,0);
waitFor(()=>[...room._fleet()].every(([,h])=>h.leg==="idle"));
assert.equal(bay.frame,0);
// A failed subscription login must hold the loader even if a token
// delta arrives in the same poll. The measured balance stays visible.
const disconnected = {...alpha,login:"needs_login"};
room.sync([disconnected,beta],nodes,[spend(alpha)]);
step();
assert.equal(first.leg,"idle","disconnected subscription dispatched a Bison");
assert.equal(bay.amount,.35);
room.sync([{...alpha,login:"renew_soon"},beta],nodes,[spend(alpha),spend(beta)]);
waitFor(()=>first.leg==="harvest" && bay.frame>84);
const interrupted = bay.frame;
room.sync([{...alpha,login:"wrong_auth"},beta],nodes);
room.sync([{...alpha,rate_limited:false,pressure:"normal"},beta],nodes);
for (let i=0; i<30; i++) step();
assert.equal(bay.frame,interrupted);
waitFor(()=>first.leg==="cancel");
waitFor(()=>bay.holder?.p.name==="beta");
assert.equal(first.cargo,0);
room.sync([{...alpha,login:"ok"},beta],nodes);
assert.ok(!first.pending && !bay.queue.length);
waitFor(()=>[...room._fleet()].every(([,h])=>h.leg==="idle"));
step();
assert.equal(bay.holder,null);
// A mixed observation during loading must not release a separate
// login hold, or leave a follow-up waiting when the loader reverses.
room.sync(projects,nodes,[spend(alpha),spend(beta)]);
waitFor(()=>first.leg==="harvest" && bay.frame>80);
const beforeOverlap = bay.frame;
room.sync([{...disconnected,rate_limited:true},beta],nodes);
room.sync([{...alpha,rate_limited:true},beta],nodes,[spend(alpha)]);
room.sync([{...alpha,rate_limited:false},beta],nodes);
for (let i=0;i<20;i++) step();
assert.equal(bay.frame,beforeOverlap);
assert.ok(first.blocked && !first.pending);
waitFor(()=>first.leg==="cancel");
waitFor(()=>bay.holder?.p.name==="beta");
assert.equal(first.cargo,0);
room.sync([{...alpha,login:"ok"},beta],nodes);
waitFor(()=>first.leg==="idle" && second.leg==="idle");
assert.ok(!bay.queue.length && !bay.holder);
// An inactive project must relinquish its reservation even if no other
// project has arrived yet. A later poll alone must not dispatch another trip.
for (const reason of [{power:"OFF"},{state:"cold"},{pressure:"empty"},{rate_limited:true}]) {
  room.sync(projects,nodes,[spend(alpha)]);
  waitFor(()=>first.leg==="harvest" && bay.frame>84);
  room.sync([{...alpha,...reason},beta],nodes);
  step();
  if (reason.power || reason.state) assert.equal(first.leg,"cancel");
  else assert.equal(first.leg,"harvest");
  waitFor(()=>!bay.holder);
  assert.equal(first.cargo,0);
  assert.equal(bay.frame,0);
  assert.equal(bay.loading,false);
  room.sync([{...alpha,...reason},beta],nodes,[spend(beta)]);
  waitFor(()=>bay.holder?.p.name==="beta");
  room.sync(projects,nodes);
  waitFor(()=>[...room._fleet()].every(([,h])=>h.leg==="idle"));
}
// An abandoned queue entry must not consume a slot or revive on power-up.
room.sync(projects,nodes,[spend(alpha),spend(beta)]);
waitFor(()=>first.leg==="out" && first.i>0);
room.sync([{...alpha,state:"cold"},{...beta,power:"OFF"}],nodes);
step();
assert.equal(first.leg,"back");
assert.equal(bay.queue.length,0);
room.sync(projects,nodes);
waitFor(()=>first.leg==="idle");
step();
assert.equal(bay.holder,null);
room.sync([],new Map());
const local = {...alpha,provider:"local",local_available:false,login:"needs_login"};
room.sync([local],nodes,[spend(local)]);
assert.equal(room.count,0);
room.sync([{...local,local_available:true}],nodes,[spend(local)]);
step();
assert.equal(room.bays.local.holder?.p.name,alpha.name);
assert.equal(fork().position.x,3.6);
waitFor(()=>room.bays.local.frame>72);
const localFrame = room.bays.local.frame;
room.sync([local],nodes);
room.sync([{...local,local_available:undefined}],nodes);
for (let i=0; i<30; i++) step();
assert.equal(room.bays.local.frame,localFrame);
room.sync([{...local,local_available:true}],nodes);
waitFor(()=>room.bays.local.frame>localFrame);
waitFor(()=>!room.bays.local.holder);
const loaded = room.active, deliveredBefore = arrivals.length;
assert.ok(loaded.cargo && loaded.leg==="back");
room.sync([],new Map());
assert.ok(loaded.m.g.visible && !room.trip(local.name) && !loaded.m.g.userData.project);
waitFor(()=>loaded.leg==="lower");
assert.equal(loaded.cargo,1,"discarded a load on the road");
waitFor(()=>!room.active);
assert.equal(arrivals.length,deliveredBefore,"credited a removed project");
assert.equal(room.count,0);
assert.equal(room.picks.length,3);
// The same gate serves both exchanges. A queue must never become a stack
// of parked vehicles, and a frozen outbound trip must free the shared road.
const pair = [alpha, {...beta, provider:"local", local_available:true}];
room.sync(pair,nodes,pair.map(spend));
const [remote, gpu] = [...room._fleet()].map(([, h]) => h);
const remoteRig = bay.rig.m.g, localRig = room.bays.local.rig.m.g;
let parallel = false;
waitFor(() => {
  if (remoteRig.visible && localRig.visible) {
    if (!parallel) for (const circuit of [stopLamp,hazard,reversing])
      assert.notEqual(circuit(remoteRig),circuit(localRig),"shared lamp material between trucks");
    parallel = true;
    assert.ok(remote.m.g.position.distanceTo(gpu.m.g.position)>2.6, "trucks too close");
  }
  return remote.leg==="idle" && gpu.leg==="idle";
});
assert.ok(parallel && !remoteRig.visible && !localRig.visible);
room.sync(pair,nodes,pair.map(spend));
waitFor(()=>remote.leg==="out" && remote.m.g.position.distanceTo(remote.home)>4);
room.sync([{...alpha,pressure:"empty"},pair[1]],nodes);
waitFor(()=>remote.recall && remote.leg==="back");
assert.ok(hazard(remoteRig).emissiveIntensity>dark && reversing(remoteRig).emissiveIntensity>dark);
waitFor(()=>remote.leg==="lower");
assert.equal(hazard(remoteRig).emissiveIntensity,dark);
assert.equal(reversing(remoteRig).emissiveIntensity,dark);
waitFor(()=>gpu.leg==="raise");
assert.equal(remote.leg,"idle");
assert.equal(remoteRig.visible,false);
waitFor(()=>gpu.m.g.visible);
room.sync([],new Map());
assert.ok(gpu.m.g.visible && gpu.leg==="lower");
waitFor(()=>!room.active);
assert.equal(gpu.shutter.scale.z,1);
assert.equal(core.emissive.getHex(),idle);
assert.equal(room.count,0);
console.log("Delivery, gate lifts, shared road, quota recovery, queue clearance, local GPU and retirement passed.");

// Queue age travels with the order across polls. A resetting crew cannot
// reserve the road for a younger order behind it at the same exchange.
const spare = {...alpha,name:"spare"};
const line = [alpha,spare,pair[1]];
const gates = new Map(line.map(p=>[p.name,{zone:p===pair[1]?"edge":"core",crew:{resetting:false}}]));
room.sync(line,gates,[spend(alpha)]);
room.sync(line,gates,[spend(pair[1])]);
room.sync(line,gates,line.map(spend));
gates.get(alpha.name).crew.resetting = true;
step();
assert.equal(room.active.p.name,beta.name);
assert.deepEqual(bay.queue.map(h=>h.p.name),[alpha.name,spare.name]);
gates.get(alpha.name).crew.resetting = false;
waitFor(()=>bay.holder);
assert.equal(bay.holder.p.name,alpha.name);
waitFor(()=>!room.active && !bay.queue.length);
room.sync([],new Map());

// Second in line, but first ready. Only the edge lift is occupied.
// Reading the reason must never reserve a junction or change the order.
gates.get(alpha.name).crew.resetting = true;
gates.get(spare.name).zone = "edge";
room.sync(line,gates,[spend(alpha),spend(spare)]);
const edgeOrder = room.trip(spare.name), coreOrder = room.trip(alpha.name);
const edgeOnly = edgeOrder.junctions & ~coreOrder.junctions;
assert.ok(edgeOnly);
room.update(t+=.05,.05,edgeOnly);
const detail = {}, read = createTripReadout({}, {title:{},detail});
read(edgeOrder);
assert.equal(detail.textContent,"2 of 2 · Lift occupied");
assert.equal(tripStatus(coreOrder),"Waiting for breaker");
assert.equal(room.waitingJunctions,edgeOnly);
gates.get(alpha.name).crew.resetting = false;
assert.equal(tripStatus(coreOrder),"Awaiting dispatch","wrong lift blocked the core route");
room.update(t+=.05,.05,edgeOrder.junctions & coreOrder.junctions);
read(edgeOrder);
assert.equal(detail.textContent,"2 of 2 · Junction occupied");
assert.deepEqual(bay.queue.map(h=>h.p.name),[alpha.name,spare.name]);
step();
assert.ok(room.active===coreOrder);
waitFor(()=>!room.active && !bay.queue.length);
room.sync([],new Map());
gates.get(spare.name).zone = "core";

// A busy lift must not block a ready trip from another gate. Preserve
// the request to clear the busy lift while granting the other route.
room.sync(line,gates,[spend(pair[1])]);
room.sync(line,gates,[spend(alpha)]);
const localLift = room.trip(beta.name).junctions & ~room.trip(alpha.name).junctions;
assert.ok(localLift);
const sharedJunction = room.trip(beta.name).junctions & room.trip(alpha.name).junctions;
assert.ok(sharedJunction);
room.update(t+=.05,.05,sharedJunction);
assert.ok(!room.active);
assert.equal(tripStatus(room.trip(beta.name)),"Junction occupied");
assert.equal(tripStatus(room.trip(alpha.name)),"Junction occupied");
room.update(t+=.05,.05,localLift);
assert.equal(tripStatus(room.trip(beta.name)),"Lift occupied");
assert.equal(room.active.p.name,alpha.name);
assert.equal(room.waitingJunctions,localLift);
assert.equal(room.trip(beta.name).leg,"queued");
step();
assert.equal(tripStatus(room.trip(beta.name)),"Shared road busy");
waitFor(()=>room.bays.local.holder);
assert.equal(tripStatus(room.trip(beta.name)),"Lift rising");
waitFor(()=>!room.active);
room.sync([],new Map());
console.log("Shared road preserves pickup order across exchanges, breaker resets and occupied lifts.");

// Every project spent tokens in the same poll. The last project uses
// local GPUs and must be able to reach its free bay while the first loads.
const burst = Array.from({length:12}, (_,i)=>({
  name:"burst-"+i,state:"active",provider:i===11?"local":"claude",login:"ok",
}));
const depots = new Map(burst.map(p=>[p.name,{zone:"core"}]));
room.sync(burst,depots,burst.map(spend));
assert.equal(burst.filter(p=>room.trip(p.name)).length,burst.length,"measured trips lost during burst");
assert.equal(room.count,2,"one physical Bison per exchange");
assert.equal(room.picks.length,5);
const rigs = [bay.rig.m.g, room.bays.local.rig.m.g];
const delivered = [];
for (const [name,node] of depots) node.site = {delivery:f=>{if(f===1)delivered.push(name);}};
const saved = JSON.stringify(burst);
const remoteNames = burst.slice(0,-1).map(p=>p.name);
const queue = () => bay.queue.map(h=>h.p.name);
assert.deepEqual(queue(),remoteNames);
assert.ok(bay.queue.every(h=>h.path===bay.queue[0].path && h.back===bay.queue[0].back));
assert.ok(rigs.every(g=>!g.visible));
// Repeated readings while queued coalesce, without changing service order.
room.sync([...burst].reverse(),depots,burst.map(spend));
assert.deepEqual(queue(),remoteNames);
step();
const firstJob = bay.holder;
assert.equal(firstJob.p.name,remoteNames[0]);
assert.equal(firstJob.m.g.userData.project,remoteNames[0]);
// Two more spends during the first trip request just one follow-up.
// It must take its place behind the other customers.
room.sync(burst,depots,[spend(burst[0])]);
room.sync(burst,depots,[spend(burst[0])]);
waitFor(()=>room.bays.local.holder?.leg==="raise");
assert.equal(bay.holder.leg,"harvest");
assert.equal(room.bays.local.holder.p.name,"burst-11");
assert.equal(room.bays.local.holder.m.g.userData.project,"burst-11");
for (const name of [...remoteNames,remoteNames[0]]) {
  waitFor(()=>bay.holder?.p.name===name);
  assert.ok(bay.holder.m.g===rigs[0]);
  assert.equal(rigs[0].userData.project,name);
  assert.ok(bay.queue.every(h=>!h.m && h.leg==="queued"));
  waitFor(()=>!bay.holder);
}
waitFor(()=>!room.active);
assert.deepEqual(delivered.filter(n=>n!=="burst-11"),[...remoteNames,remoteNames[0]]);
assert.equal(delivered.filter(n=>n==="burst-11").length,1);
assert.ok(rigs.every(g=>!g.visible && !g.userData.project));
assert.equal(JSON.stringify(burst),saved);
assert.equal(room.count,2);

// Cancel deep queue entries and retire the truck currently on the lift.
// No cancelled entry is allowed to become a new pickup on recovery.
room.sync(burst,depots,burst.map(spend));
waitFor(()=>rigs[0].visible);
const stopped = burst.map((p,i)=>({...p,...({
  2:{rate_limited:true},4:{power:"OFF"},6:{state:"cold"},8:{login:"needs_login"},
  9:{pressure:"empty"},10:{provider:"local"},11:{local_available:false}
})[i]}));
depots.delete(burst[0].name);
room.sync(stopped.slice(1),depots);
assert.ok(rigs[0].visible && firstJob.leg==="lower" && !rigs[0].userData.project);
assert.deepEqual(queue(),[1,3,5,7].map(i=>remoteNames[i]));
assert.equal(room.bays.local.queue.length,0);
room.sync(burst.slice(1),depots);
waitFor(()=>!firstJob.m);
assert.ok(!rigs[0].visible && firstJob.shutter.scale.z===1);
step();
assert.equal(bay.holder.p.name,remoteNames[1]);
assert.equal(rigs[0].userData.project,remoteNames[1]);
assert.deepEqual(queue(),[3,5,7].map(i=>remoteNames[i]));
assert.equal(room.bays.local.queue.length,0);
room.sync([],new Map());
assert.ok(rigs.every(g=>!g.parent && !g.visible));
assert.equal(room.count,0);
assert.equal(room.picks.length,3);
console.log("A 12-project burst shared two rigs, preserved order and cleared cancelled pickups.");

// Two providers can share an exchange. Neither a queued pickup nor a
// follow-up belongs to a new source. Recall the visible rig along the road.
room.sync(projects,nodes,projects.map(spend));
const outgoing = room.trip(alpha.name);
waitFor(()=>outgoing.leg==="out" && outgoing.i>0);
room.sync(projects,nodes,[spend(alpha)]);
assert.ok(outgoing.pending);
const switched = [{...alpha,provider:"openai",quota:undefined}, {...beta,harness:"codex"}];
room.sync(switched,nodes);
assert.ok(!room.trip(beta.name));
assert.ok(!room.trip(alpha.name));
assert.equal(bay.queue.length,0);
assert.equal(bay.amount,null);
assert.equal(outgoing.pending,false);
step();
assert.ok(outgoing.recall && outgoing.m.g.visible);
room.sync(switched,nodes,[spend(switched[0])]);
const replacement = room.trip(alpha.name);
assert.equal(replacement.leg,"queued");
waitFor(()=>replacement.leg==="raise");
assert.ok(!outgoing.m);
assert.ok(replacement.m.g===bay.rig.m.g);
assert.ok(room.trip(alpha.name)===replacement);
waitFor(()=>bay.frame>45);
// Switching to the local GPU during loading must unwind the dock and keep
// the new request, even if the viewer missed the first local reading.
const onGpu = {...local,local_available:true};
room.sync([onGpu],nodes,[spend(onGpu)]);
const next = room.trip(alpha.name);
assert.ok(next.bay===room.bays.local);
step();
assert.equal(replacement.leg,"cancel");
assert.ok(replacement.m.g.visible);
waitFor(()=>next.leg==="idle" && !bay.rig);
assert.equal(room.count,1);
assert.equal(bay.frame,0);
assert.ok(!room.trip(alpha.name));
room.sync([],new Map());
assert.equal(room.count,0);
// Reverse mid-lift without spawning another visible rig or orphaning
// a reservation when the project disappears during the return.
room.sync(projects,nodes,[spend(alpha)]);
const rising = room.trip(alpha.name);
waitFor(()=>rising.leg==="raise" && rising.elapsed>=1);
const height = rising.m.g.position.y;
room.sync(switched,nodes);
step();
assert.equal(rising.leg,"lower");
assert.ok(rising.m.g.visible && rising.m.g.position.y<height);
waitFor(()=>!bay.rig);
assert.equal(rising.shutter.scale.z,1);
room.sync(projects,nodes,[spend(alpha)]);
waitFor(()=>bay.holder?.leg==="out");
room.sync(switched,nodes,[spend(switched[0])]);
room.sync([],new Map());
assert.ok(room.active?.retiring && !bay.queue.length);
waitFor(()=>!room.active);
assert.ok(!bay.rig);
assert.equal(room.count,0);
console.log("Source changes cancel stale requests, reverse the loading arm and recall trucks without dropping fresh work.");

// A queued measurement keeps its position and original deadline when its
// project moves. The move alone must never restart the validity clock.
const third = {...beta,name:"third"};
const movedNodes = new Map([...nodes,[third.name,{zone:"core"}]]);
const stamp = Date.now()/1000;
const follow = {...spend(beta),probe_at:stamp};
room.sync([...projects,third],movedNodes,[spend(alpha),follow,spend(third)]);
const queued = room.trip(beta.name);
movedNodes.set(beta.name,{zone:"edge"});
room.sync([third,beta,alpha],movedNodes);
assert.ok(room.trip(beta.name)===queued && queued.home.x===world.gates.edge.x);
assert.equal(queued.pendingUntil,stamp+900);
assert.deepEqual(queue(),[alpha.name,beta.name,third.name]);
room.sync([],new Map());
assert.equal(room.count,0);

// A withdrawal in the middle of unloading cannot touch the disposed site.
room.sync(projects,nodes,[spend(alpha)]);
waitFor(()=>room.active?.leg==="unload" && room.active.elapsed>.5);
const beforeRemoval = arrivals.length;
room.sync([],new Map());
waitFor(()=>!room.active);
assert.equal(arrivals.length,beforeRemoval);
assert.equal(room.count,0);
console.log("Queued relocation and retirement during unloading passed.");

// A project can power-cycle between rendered frames. Even if the first
// good poll arrives immediately, the abandoned order must stay cancelled.
for (const phase of ["raise","out","harvest"]) {
  for (const stop of [{power:"OFF"},{state:"cold"}]) {
    room.sync(projects,nodes,[spend(alpha),spend(beta)]);
    const a = room.trip(alpha.name), b = room.trip(beta.name);
    waitFor(()=>a.leg===phase && (phase==="raise" ? a.elapsed>=1 : phase==="out" ? a.i>0 : bay.frame>70));
    const before = arrivals.length, body = a.m.g, height = body.position.y;
    room.sync(projects,nodes,[spend(alpha)]);
    assert.ok(a.pending);
    room.sync([{...alpha,...stop},beta],nodes);
    room.sync(projects,nodes);
    step();
    assert.equal(a.leg, {raise:"lower",out:"back",harvest:"cancel"}[phase]);
    assert.ok(!a.pending && !a.cargo && !b.m);
    if (phase==="raise") assert.ok(body.visible && body.position.y<height);
    waitFor(()=>a.leg==="idle");
    assert.ok(!body.visible && !bay.holder && a.shutter.scale.z===1);
    waitFor(()=>b.leg==="raise");
    assert.ok(b.m.g===body && !a.m && !bay.queue.length);
    waitFor(()=>b.leg==="idle");
    assert.equal(arrivals.length,before,"cancelled order credited a delivery");
    room.sync([],new Map());
  }
}

// Supply is lost while the hatch is opening. Reverse the hatch, then
// honour a new measurement received during descent once the lift is free.
room.sync(projects,nodes,[spend(alpha)]);
const early = room.trip(alpha.name);
waitFor(()=>early.leg==="raise" && early.elapsed>=.2);
const shutter = early.shutter.scale.z;
assert.ok(!early.m.g.visible && shutter>0 && shutter<1);
room.sync([{...alpha,login:"wrong_auth"},beta],nodes);
const started = t;
waitFor(()=>early.leg==="lower");
assert.ok(t-started >= 6-1e-6 && t-started < 6.06);
assert.equal(early.shutter.scale.z,shutter);
room.sync([{...alpha,login:"ok"},beta],nodes,[spend(alpha)]);
step();
assert.ok(early.shutter.scale.z>shutter && !early.m.g.visible && early.pending);
waitFor(()=>early.leg==="queued");
assert.ok(early.shutter.scale.z===1 && !early.m && bay.queue.length===1);
waitFor(()=>early.leg==="raise");
assert.ok(!early.recall && !early.pending && !early.hold);
room.sync([],new Map());
assert.equal(room.count,0);
console.log("Power-cycle cancellation, lift reversal, bay reuse and fresh spend during descent passed.");

// A full cartridge belongs on the truck until it is below the gate.
// Losing power even for one poll must not credit the restarted base.
for (const stage of ["reverse","back","unload"]) {
  for (const stop of [{power:"OFF"},{state:"cold"},{parked:true,state:"imported"}]) {
    room.sync(projects,nodes,[spend(alpha),spend(beta)]);
    const a = room.trip(alpha.name), b = room.trip(beta.name);
    waitFor(()=>a.leg===stage && (stage==="back" ? a.i>0 : a.elapsed>1));
    const body = a.m.g, cargo = a.cargo, calls = arrivals.length;
    room.sync(projects,nodes,[spend(alpha)]);
    assert.ok(a.pending);
    room.sync([{...alpha,...stop},beta],nodes);
    room.sync(projects,nodes);
    assert.ok(!a.pending && a.stow && !b.m);
    assert.equal(a.cargo,cargo,"power loss teleported the cartridge");
    if (stage==="unload") {
      assert.equal(a.leg,"secure");
      step();
      assert.ok(a.cargo>cargo && a.cargo<1);
    }
    waitFor(()=>a.leg==="lower");
    assert.ok(a.cargo===1 && !b.m && body.visible);
    waitFor(()=>a.leg==="idle");
    assert.ok(!body.visible && !a.stow && !a.cargo && a.shutter.scale.z===1);
    assert.equal(arrivals.length,calls,"offline silo received a delivery");
    waitFor(()=>b.leg==="out");
    assert.ok(b.m.g===body && !b.cargo && !b.stow);
    waitFor(()=>b.leg==="idle");
    assert.ok(!bay.queue.length && !room.active);
    room.sync([],new Map());
  }
}

// A supply stop affects future pickups. It cannot take away a completed load.
room.sync(projects,nodes,[spend(alpha)]);
const returning = room.trip(alpha.name);
waitFor(()=>returning.leg==="back");
const countBefore = arrivals.length;
room.sync([{...alpha,rate_limited:true},beta],nodes);
waitFor(()=>returning.leg==="idle");
assert.ok(arrivals.length>countBefore && arrivals.at(-1)===1);
room.sync([],new Map());

// A source change mid-unload must not call delivery(1) to reset the lamp.
room.sync(projects,nodes,[spend(alpha)]);
waitFor(()=>room.active?.leg==="unload" && room.active.elapsed>1);
const beforeSwitch = arrivals.length;
room.sync([onGpu,beta],nodes);
waitFor(()=>!room.active);
assert.equal(arrivals.length,beforeSwitch);
assert.equal(room.count,0);
console.log("Loaded returns, interrupted unloads, powered-down storage and clean rig reuse passed.");

// A real spend after restart is a separate trip, even on the same rig.
room.sync([onGpu],nodes,[spend(onGpu)]);
const restart = room.trip(onGpu.name);
waitFor(()=>restart.leg==="back");
const storedBefore = arrivals.length;
room.sync([{...onGpu,power:"OFF"}],nodes);
room.sync([onGpu],nodes,[spend(onGpu)]);
assert.ok(restart.stow && restart.pending);
waitFor(()=>restart.leg==="lower");
assert.equal(restart.cargo,1);
waitFor(()=>restart.leg==="raise");
assert.ok(!restart.stow && !restart.cargo && !restart.pending);
assert.equal(arrivals.length,storedBefore);
waitFor(()=>restart.leg==="idle");
assert.equal(arrivals.slice(storedBefore).filter(progress=>progress===1).length,1);
room.sync([],new Map());
assert.equal(room.count,0);
console.log("Fresh local spend after restart dispatched one separate pickup.");

// A second rig created with reduced motion enabled uses a steady roof bar.
globalThis.matchMedia = query => ({matches:query === "(prefers-reduced-motion: reduce)"});
room.sync(projects,nodes,[spend(alpha)]);
delete globalThis.matchMedia;
const calmTrip = room.trip(alpha.name);
waitFor(()=>calmTrip.leg==="out");
room.sync([{...alpha,pressure:"empty"},beta],nodes);
step();
const steady = hazard(calmTrip.m.g);
const lit = steady.emissiveIntensity;
assert.ok(lit>dark);
for (let i=0;i<30;i++) {
  step();
  assert.equal(steady.emissiveIntensity,lit);
}
room.sync([],new Map());
waitFor(()=>!room.active);
assert.equal(room.count,0);
console.log("Bison signals passed for holds, recalls, dock reversals, forward returns and reduced motion.");
