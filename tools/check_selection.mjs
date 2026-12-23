import assert from "node:assert/strict";
import {LOT} from "../shipops/web/static/js/lots.js";

// Test the actual exported mesh in the running scene, including TV cuts.
export function checkSelection(T, game, room, project, relay, advance) {
  const {nodes, world, openPanel, showCard, card} = room;
  const marker = globalThis.assets.selection.scene;
  const at = {x:10,y:10};
  let now = Date.now()+1000;
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  function poll(projects) {
    now++;
    game.update(projects);
    tick(relay ? 4000 : 50);
  }
  function selected(n) {
    assert.ok(marker.parent === n.g && n.label.visible);
    assert.equal([...nodes.values()].filter(base=>base.label.visible).length,1);
    marker.updateWorldMatrix(true,true);
    const bounds = new T.Box3().setFromObject(marker,true);
    const {x,z,scale} = n.lot;
    const width = LOT.width*scale/2;
    assert.ok(bounds.min.x > x-width && bounds.max.x < x+width);
    assert.ok(bounds.min.z > z-LOT.rear*scale && bounds.max.z < z+(LOT.depth-LOT.rear)*scale);
    assert.ok(bounds.max.x-bounds.min.x > 7.6*scale && bounds.max.z-bounds.min.z > 7.4*scale);
    const gate = world.gates[n.zone].x;
    assert.ok(bounds.max.x < gate-LOT.lane || bounds.min.x > gate+LOT.lane);
    assert.ok(bounds.min.y > n.g.position.y+.055*scale && bounds.max.y < n.g.position.y+.1*scale);
    const ray = new T.Raycaster(new T.Vector3(bounds.min.x+.1*scale,10,bounds.min.z+scale),new T.Vector3(0,-1,0));
    assert.equal(ray.intersectObject(marker,true).length,0,"overlay intercepted a click");
  }
  function settle(n) {
    for (let i=0; i<55; i++) tick(50);
    const {cam, target} = room;
    cam.updateMatrixWorld(true);
    assert.ok((cam.position.y-target.y)/cam.position.distanceTo(target) > .75, "camera too low");
    const center = n.lot.z + (LOT.depth/2-LOT.rear)*n.lot.scale;
    assert.ok(Math.abs(target.z-center)<.001 && Math.abs(target.x-n.lot.x)<.001);
    const bounds = new T.Box3().setFromObject(marker,true).applyMatrix4(
      new T.Matrix4().multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse));
    assert.ok(bounds.min.x>-.63 && bounds.max.x<.63,"apron hidden behind console or inspector");
    assert.ok(bounds.min.y>-.9 && bounds.max.y<.9,"apron outside the broadcast safe area");
  }
  const board = ["core","edge","vm-only","yard"].map((runs_on,i)=>({
    ...project,stage:"Live",runs_on,name:"compound-"+i,
  }));
  poll(board);
  for (const n of nodes.values()) {
    showCard(n,at);
    selected(n);
  }
  showCard(room.supply.vault,at);
  assert.ok(!marker.parent && [...nodes.values()].every(n=>!n.label.visible));
  const first = nodes.get(board[0].name);
  openPanel(first);
  selected(first);
  settle(first);
  const old = first.lot;
  const extra = Array.from({length:23},(_,i)=>({...board[0],name:"neighbor-"+i}));
  poll([...board,...extra]);
  assert.ok(first.lot.scale < old.scale && first.lot.x !== old.x);
  selected(first);
  settle(first);
  const last = nodes.get(extra.at(-1).name);
  openPanel(last);
  selected(last);
  assert.ok(!first.label.visible,"previous project label survived a direct switch");
  poll(board);
  assert.ok(!marker.parent && !last.label.visible);
  showCard(first,at);
  poll(board.slice(1));
  assert.ok(!marker.parent && !first.label.visible && card.style.display==="none");

  window.__shipopsPreview = false;
  const edge = nodes.get(board[1].name);
  openPanel(edge);
  selected(edge);
  tick(50000);
  assert.ok(game.stale && !marker.parent && !edge.label.visible);
  openPanel(edge);
  assert.ok(!marker.parent);
  poll(board);
  selected(edge);
  console.log("Apron selection fits every zone and follows relayout, switch, retirement and recovery.");
}
