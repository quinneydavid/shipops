import assert from "node:assert/strict";
import { checkPlacement } from "./check_placement.mjs";

export function checkFrame(T, game, room, mounted, zones, panel, relay, tv, step) {
  const board = ["factory", "command", "garage", "vault", "dome", "command"].map((building,i) => ({
    name:"rig"+i, building, stage:"Building", state:"active", power:"ON",
    percent:i===5 ? 60 : 27, vcpu:32, memory_gib:64, runs_on:"core",
  }));
  let now = Date.now()+1000;
  Date.now = () => now;
  const frames = count => { for (let i=0;i<count;i++) { now+=50; step(50); } };
  const poll = () => { game.update(board); frames(relay ? 81 : 1); };
  const advance = percent => {
    for (let i=0;i<5;i++) board[i] = {...board[i], percent};
    poll();
    frames(36);
  };
  const rig = n => n.body.children.slice(n.fans.length).find(o => o.visible);
  const crane = n => n.site.group.children.find(o => o.visible).getObjectByName("Crane");
  poll();
  frames(6);
  checkPlacement(T, mounted, zones, room);
  const sites = board.map(p => room.nodes.get(p.name));
  const finished = sites.pop();
  const station = sites[1], {lot, crew, body} = station;
  const steel = rig(station);
  const heights = sites.map(n => n.frame.height);
  for (const n of sites) {
    assert.equal(n.frame.progress, 27);
    assert.ok(!n.frame.shell && rig(n).getObjectByName("Trusses").visible);
    assert.equal(n.body.children.length, tv ? 2 : 4);
    assert.equal(n.body.scale.x, n.body.scale.y);
    assert.equal(n.lit.clippingPlanes[0], n.frame.plane);
    assert.equal(n.lit.clipShadows, true);
  }
  assert.equal(new Set(sites.map(n => n.frame.plane)).size, 5);
  assert.equal(finished.lit.clippingPlanes, null);
  room.openPanel(station);
  assert.match(panel.innerHTML, /Steel frame/);
  advance(36);
  checkPlacement(T, mounted, zones, room);
  assert.match(panel.innerHTML, /Ground floor/);
  for (const [i,n] of sites.entries()) {
    assert.ok(n.frame.height >= heights[i] && n.frame.shell);
    for (const leaf of ["LeftDeck", "RightDeck"]) {
      const box = new T.Box3().setFromObject(rig(n).getObjectByName(leaf), true);
      assert.ok(Math.abs(box.min.y - n.frame.plane.constant) < .001, n.role.model+" deck off wall");
    }
    for (const shell of n.body.children.slice(0,n.fans.length)) {
      shell.traverse(o => {
        if (!o.isMesh) return;
        assert.equal(o.material.clippingPlanes[0], n.frame.plane);
        assert.equal(o.material.clipShadows, true);
      });
    }
  }
  const cut = station.frame.plane.constant;
  poll();
  frames(18);
  assert.equal(station.frame.plane.constant, cut);
  advance(10);
  assert.ok(!station.frame.shell && station.frame.height < heights[1]);
  advance(48);
  for (const n of sites) {
    assert.equal(rig(n).getObjectByName("LeftDeck").scale.x, .5);
    assert.equal(rig(n).getObjectByName("RightDeck").scale.x, .5);
  }
  advance(55);
  assert.match(panel.innerHTML, /Roof assembly/);
  assert.ok(!rig(station) && station.frame.shell);
  advance(60);
  assert.equal(steel.parent, null);
  for (const n of sites) {
    assert.equal(n.frame, null);
    assert.equal(n.lit.clippingPlanes, null);
    assert.ok(crane(n).visible);
    n.body.traverse(o => {
      if (!o.isMesh) return;
      assert.ok(o.layers.isEnabled(0));
      assert.equal(o.material.clippingPlanes, null);
    });
  }
  board[1] = {...board[1], stage:"Deployed", percent:90};
  poll();
  assert.ok(!crane(station).visible);
  assert.equal(station.lot, lot);
  assert.equal(station.crew, crew);
  assert.equal(station.body, body);
  assert.equal(finished.lit.clippingPlanes, null);
  console.log("Five building frames, deck contact, progress rollback and completion passed.");
}
