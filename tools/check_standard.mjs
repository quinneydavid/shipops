import assert from "node:assert/strict";

export function checkStandard(T, game, room, ticker, callout, panel, relay, step) {
  const base = {name:"Watch", state:"active", power:"ON", stage:"Deployed", runs_on:"core"};
  let now = Date.now() + 1000;
  Date.now = () => now;
  const tick = count => { for (let i=0;i<count;i++) { now+=50; step(50); } };
  const poll = (live, release, events=[]) => {
    const p = {...base, release, pipeline:{live}};
    game.update([p, {...base,name:"Echo",power:"ON",pipeline:{live:"passed"}}], events);
    tick(relay ? 81 : 1);
  };
  const event = (id,type="live") => ({id,type,project:base.name});
  poll("pending","deployed");
  const site = room.nodes.get("Watch"), peer = room.nodes.get("Echo");
  const lamp = n => n.flag.group.getObjectByName("Beacon").material;
  assert.notEqual(lamp(site), lamp(peer));
  assert.equal(lamp(site).emissiveIntensity,0);
  assert.ok(lamp(peer).emissiveIntensity > 0);
  const y = () => site.flag.cloth.position.y;
  const low = y(), high = peer.flag.cloth.position.y;
  assert.ok(low < 1 && high > 2);
  assert.doesNotMatch(ticker.innerHTML,/WATCH is live/);
  room.openPanel(site);
  poll("passed","deployed");
  assert.equal(y(),high,"snapshot without an event must settle quietly");
  assert.match(ticker.innerHTML,/WATCH is live/);
  assert.match(panel.innerHTML,/Live check/);
  const stale = event("stale");
  poll("failed","live",[stale,event("old","release-live")]);
  tick(45);
  assert.equal(y(),low,"failed check must override an older live release");
  assert.equal(lamp(site).emissive.getHex(),0xff9818);
  assert.equal(lamp(peer).emissive.getHex(),0x45ffb6);
  assert.match(ticker.innerHTML,/WATCH · live check failed/);
  assert.doesNotMatch(ticker.innerHTML,/WATCH is live/);
  assert.notEqual(callout.style.opacity,"1");
  poll("passed","live",[stale]);
  assert.equal(y(),high,"stale event replayed");
  poll("running","live");
  tick(45);
  assert.equal(y(),low);
  const passed=event("passed");
  poll("passed","live",[passed]);
  tick(9);
  assert.ok(y()>low && y()<high,"hoist did not travel");
  assert.equal(callout.style.opacity,"1");
  poll("failed","live");
  assert.notEqual(callout.style.opacity,"1","superseded callout");
  tick(45);
  assert.equal(y(),low);
  poll("skipped","live",[event("fresh","release-live")]);
  tick(45);
  assert.equal(y(),high,"independent release confirmation");
  poll(undefined,undefined);
  tick(45);
  assert.equal(y(),low);
  assert.equal(peer.flag.cloth.position.y,high);
  // Sweep actual morphed vertices at the extremes of slack and tension.
  // Keep them inside the vacant strip between the scaffold and terminal.
  const banner = site.flag.cloth.getObjectByName("Swallowtail");
  const parts = banner.children;
  assert.equal(parts.length,2);
  const [a,b] = parts;
  let dye;
  for (const part of parts) if (part.material.name === "Guidon") dye = part.material;
  assert.equal(dye.color.getHex(),site.team);
  site.g.updateWorldMatrix(true,true);
  const local = site.g.matrixWorld.clone().invert();
  const point = new T.Vector3();
  for (const wind of [0, .5, 1, 3]) {
    for (let i=0;i<24;i++) {
      site.flag.wave(i*.05,wind,.05);
      assert.deepEqual(a.morphTargetInfluences, b.morphTargetInfluences);
      assert.ok(a.morphTargetInfluences.every(Number.isFinite));
      for (const m of parts) {
        const matrix = local.clone().multiply(m.matrixWorld);
        for (let j=0;j<m.geometry.attributes.position.count;j++) {
          m.getVertexPosition(j,point).applyMatrix4(matrix);
          assert.ok(point.x > -3.35 && point.x < -2.36);
          assert.ok(point.z > .99 && point.z < 1.25);
          assert.ok(point.y > .29);
        }
      }
    }
  }
  base.power = "OFF";
  poll("passed","live");
  assert.equal(lamp(site).emissiveIntensity,0);
  assert.ok(lamp(peer).emissiveIntensity > 0);
  let released = 0;
  for (const m of [dye,lamp(site)]) m.addEventListener("dispose",()=>released++);
  game.update([]);
  tick(relay ? 81 : 1);
  assert.equal(released,2);
  console.log("Live snapshots, interrupted hoist, failed checks, independent release and replay passed.");
}
