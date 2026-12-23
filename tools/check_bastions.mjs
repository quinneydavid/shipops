import assert from "node:assert/strict";
import { checkPlacement } from "./check_placement.mjs";

export function checkBastions(T, game, room, mounted, zones, panel, relay, tv, step) {
  const {nodes} = room;
  const types = [
    ["command", "Command"], ["tower", "Command"], ["vault", "Archive"],
    ["dome", "Observatory"], ["lab", "Observatory"], ["garage", "Hangar"],
    ["hangar", "Hangar"], ["depot", "Hangar"], ["factory", "Hydro"], [undefined, "Hydro"],
  ];
  const board = types.map(([building], i) => ({
    name:"base"+i, building, stage:"Building", state:"active", power:"ON",
    percent:60, vcpu:32, memory_gib:64, runs_on:i<5 ? "core" : "edge",
  }));
  let now = Date.now()+1000;
  Date.now = () => now;
  const frames = n => { for (let i=0;i<n;i++) { now+=50; step(50); } };
  const poll = rows => { game.update(rows); frames(relay ? 81 : 1); };
  poll(board);
  frames(6);
  checkPlacement(T, mounted, zones, room);
  for (const [i, [, role]] of types.entries()) {
    const n = nodes.get(board[i].name);
    assert.equal(n.role.model, role);
    assert.equal(n.body.children.length, tv ? 1 : 2);
    for (const shell of n.body.children) {
      assert.equal(shell.position.length(), 0);
      if (role === "Hydro") continue;
      assert.equal(shell.name, role);
      const rotor = shell.getObjectByName(role+"Rotor");
      const start = rotor.quaternion.clone();
      frames(4);
      assert.ok(start.angleTo(rotor.quaternion) > .05, role+" drive stalled");
      let light = false;
      shell.traverse(m => { if (m.isMesh && m.material === n.lit) light = true; });
      assert.ok(light, role+" missing local lighting");
      // Check the full-size footprint at different phases of the mechanism.
      const box = new T.Box3();
      for (let k=0;k<16;k++) {
        shell.updateWorldMatrix(true, true);
        const inv = n.body.matrixWorld.clone().invert();
        shell.traverse(m => {
          if (m.isMesh) {
            m.geometry.computeBoundingBox();
            box.union(m.geometry.boundingBox.clone().applyMatrix4(inv.clone().multiply(m.matrixWorld)));
          }
        });
        frames(2);
      }
      assert.ok(box.min.x >= -7.001 && box.max.x <= 7.001 && box.min.z >= -5.001 && box.max.z <= 5.001);
      assert.ok(box.min.y >= -.001 && box.max.y <= 7.6);
    }
  }
  const station = nodes.get("base0"), {lot, crew, stores} = station;
  const rotor = station.body.children[0].getObjectByName("CommandRotor");
  assert.notEqual(station.lit, nodes.get("base1").lit);
  board[0] = {...board[0], power:"OFF", building:"tower"};
  poll(board);
  const paused = rotor.quaternion.clone();
  frames(12);
  assert.ok(paused.angleTo(rotor.quaternion) < .001);
  assert.equal(station.lit.emissiveIntensity, 0);
  assert.ok(nodes.get("base1").lit.emissiveIntensity > 0);
  assert.equal(station.body.children[0].getObjectByName("CommandRotor"), rotor);
  room.openPanel(station);
  assert.match(panel.innerHTML, /Command post/);
  board[0] = {...board[0], power:"ON", building:"vault"};
  poll(board);
  assert.match(panel.innerHTML, /Armoured archive/);
  const low = station.body.scale.y;
  frames(25);
  assert.ok(low < station.body.scale.y);
  assert.equal(station.body.children[0].name, "Archive");
  assert.equal(station.body.getObjectByName("CommandRotor"), undefined);
  assert.equal(nodes.get("base0"), station);
  assert.equal(station.lot, lot);
  assert.equal(station.crew, crew);
  assert.equal(station.stores, stores);
  assert.ok(station.lit.emissiveIntensity > 0);
  const height = station.body.scale.y;
  poll([...board].reverse());
  assert.equal(station.body.scale.y, height);
  console.log("All building assignments, powered pivots, lot clearance and a live refit passed.");
}
