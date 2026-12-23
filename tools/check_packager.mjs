import assert from "node:assert/strict";
import {checkPlacement} from "./check_placement.mjs";

export function checkPackager(T, game, room, scene, zones, button, panel, ticker, tv, relay, step) {
  let now = Date.now()+1000;
  Date.now = ()=>now;
  window.__shipopsPreview = false;
  const tick = count=>{ for(let i=0;i<count;i++){ now+=50; step(50); } };
  const p = {name:"Foundry",state:"active",stage:"Building",building:"factory",percent:46,
    power:"ON",runs_on:"core",vcpu:32,agents:4,login:"ok"};
  const peer = {...p,name:"Depot",stage:"Public",release:"tagged"};
  function poll(release, patch={}) {
    game.update([peer,{...p,release,...patch}]);
    tick(relay ? 81 : 1);
  }
  poll("building");
  const n = room.nodes.get(p.name), other = room.nodes.get(peer.name);
  const current = site => site.packager.group.children.find(g=>g.visible);
  const head = site => current(site).getObjectByName("Head").position.x;
  const shutter = () => current(n).getObjectByName("Shutter").scale.y;
  const lamp = site => {
    let lens;
    current(site).traverse(o=>{if (o.material?.name==="Packaging signal") lens=o.material;});
    return lens;
  };
  assert.ok(!button.hidden);
  assert.ok(ticker.innerHTML.includes("FOUNDRY · building release images"));
  button.onclick();
  tick(22);
  assert.ok(shutter()<.05);
  assert.equal(current(n),n.packager.group.children[tv ? 0 : 1]);
  assert.notEqual(lamp(n),lamp(other));
  assert.ok(lamp(n).emissiveIntensity > 0 && !lamp(other).emissiveIntensity);
  const home = head(other);
  checkPlacement(T, scene, zones, room);
  // Ray-test the lower lip against the real perimeter, including instances.
  // A camera that merely centres on the bay can still look through a wall.
  room.cam.updateMatrixWorld(true);
  const lip = n.packager.group.localToWorld(new T.Vector3(0,.2,1.08)).project(room.cam);
  assert.ok(Math.abs(lip.x) < .9 && Math.abs(lip.y) < .9);
  const ray = new T.Raycaster(), opaque = [];
  ray.setFromCamera(lip,room.cam);
  scene.traverseVisible(o => { if (o.isMesh && !o.material.transparent) opaque.push(o); });
  const hit = ray.intersectObjects(opaque,false)[0];
  assert.ok(hit && current(n).getObjectById(hit.object.id), "packaging bay occluded");
  assert.ok(room.pickAt(960,540) === n, "camera does not inspect the selected project");
  const seen = new T.Box3(), bounds = new T.Box3();
  let min=Infinity, max=-Infinity;
  for (let i=0;i<88;i++) {
    if (i===40) poll("building");
    tick(1);
    n.g.updateWorldMatrix(true,true);
    const inv = n.g.matrixWorld.clone().invert();
    const machine = current(n);
    machine.traverseVisible(m=>{
      if (!m.isMesh) return;
      m.geometry.computeBoundingBox();
      bounds.copy(m.geometry.boundingBox).applyMatrix4(inv.clone().multiply(m.matrixWorld));
      seen.union(bounds);
    });
    min=Math.min(min,head(n)); max=Math.max(max,head(n));
    assert.equal(head(other),home);
  }
  assert.ok(min < -2 && max > 2);
  assert.ok(seen.min.x > -1.08 && seen.max.x < 1.08);
  assert.ok(seen.min.z > -2.85 && seen.max.z < -2.22);
  assert.ok(seen.min.y > .044 && seen.max.y < 1);
  room.openPanel(n);
  assert.match(panel.innerHTML,/Building release images/);
  poll("built");
  const parked = head(n);
  tick(25);
  assert.equal(parked,head(n));
  assert.match(panel.innerHTML,/Build complete/);
  assert.ok(shutter()<.05 && lamp(n).emissive.getHex()===0x42ff9e);
  for (const state of ["failed","stuck","pr-open","merged","deployed","live",undefined]) {
    poll(state);
    tick(18);
    assert.ok(!lamp(n).emissiveIntensity && shutter()===1);
    assert.equal(head(n),parked);
  }
  poll("building",{power:"OFF"});
  tick(20);
  assert.equal(head(n),parked);
  assert.equal(room.harbour.status().jobs.length,0);
  // Going live earns a pair of guards and their truck. No image was delivered.
  assert.ok(room.units.length<=1 && room.units.every(u=>u.kind==="truck" && !u.cargo && !u.job));
  assert.equal(room.squads.figures.length,2);
  poll("building");
  tick(25);
  assert.notEqual(head(n),parked);
  now+=50000; step(50000);
  assert.ok(game.stale && button.hidden);
  const frozen = head(n);
  tick(20);
  assert.equal(head(n),frozen);
  poll("building");
  tick(8);
  assert.notEqual(head(n),frozen);
  assert.equal(room.harbour.status().jobs.length,0);
  assert.ok(room.units.length<=1 && room.units.every(u=>!u.cargo && !u.job));
  console.log("Packaging head, shutter, swept bounds, missing and stale readings, no duplicate cargo passed.");
}
