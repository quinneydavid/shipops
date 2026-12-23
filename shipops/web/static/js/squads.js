// Soldiers posted at project bases. A pair stands guard while the live check
// passes and a second pair while CI passes. A failed reading costs that pair.
// No reading changes nothing, so a gap in the feed never moves a soldier.
import * as THREE from "/static/vendor/three.module.min.js";
import { confirmedLive } from "/static/js/fielddesk.js";

// Lot coordinates clear of the hall, crew, stores, mech and parking rows.
export const POSTS = [[1.75, 2.25], [1.75, 2.68], [3.75, 2.2], [3.75, 2.68]];
const LANE = 3.04;                 // between the posts and the first parking row
const RATE = 20, LIMIT = 192, PACE = .62, RANGE = 9;
const CLIPS = { idle: "idle", walk: "walk", attack: "attack", fall: "hit" };
const pairs = [
  { on: p => confirmedLive(p), off: p => p.pipeline?.live === "failed" },
  { on: p => p.ci === "passing", off: p => p.ci === "failing" },
];

// Sample each clip once. Every soldier then picks a frame, so a full map
// costs the same draw calls as one figure and needs no animation mixers.
export function bake(model) {
  const rig = model.scene.clone(true), mixer = new THREE.AnimationMixer(rig), limbs = [];
  rig.updateMatrixWorld(true);
  rig.traverse(o => { if (o.isMesh) limbs.push(o); });
  const clips = {};
  for (const [key, name] of Object.entries(CLIPS)) {
    const clip = model.clips.find(c => c.name.split("|").pop() === name);
    if (!clip) return null;
    const count = Math.max(1, Math.round(clip.duration * RATE)), frames = [];
    mixer.stopAllAction();
    mixer.clipAction(clip).reset().play();
    for (let i = 0; i < count; i++) {
      mixer.setTime(Math.min(i / RATE, clip.duration - .001));
      rig.updateMatrixWorld(true);
      frames.push(limbs.map(o => o.matrixWorld.clone()));
    }
    clips[key] = frames;
  }
  mixer.stopAllAction();
  return { limbs, clips };
}

export function createSquads(scene, model, { low, colour, gates }) {
  const squads = new Map(), figures = [];
  const baked = model && bake(model);
  const batches = [];
  let rings = null;
  function batch(geometry, material, shadow) {
    const mesh = new THREE.InstancedMesh(geometry, material, LIMIT);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.frustumCulled = false;
    mesh.castShadow = shadow;
    mesh.receiveShadow = shadow;
    mesh.count = 0;
    mesh.visible = false;
    mesh.name = "Squad";
    scene.add(mesh);
    return mesh;
  }
  if (baked) {
    for (const limb of baked.limbs) batches.push(batch(limb.geometry, limb.material, !low));
    const ring = new THREE.RingGeometry(.2, .27, 16).rotateX(-Math.PI / 2);
    rings = batch(ring, new THREE.MeshBasicMaterial({ transparent: true, opacity: .8, depthWrite: false }), false);
  }
  const place = (n, [x, z], out = new THREE.Vector3()) => n.g.localToWorld(out.set(x, .045, z));
  const face = f => { const g = gates[f.n.zone]; f.yaw = Math.atan2(g.x - f.at.x, g.z - f.at.z); };

  function add(squad, post) {
    const f = { squad, n: squad.n, post, at: new THREE.Vector3(), yaw: 0, state: "post", clip: "idle",
      t: Math.random() * 3, path: [], unit: null, shotT: Math.random(), sink: 0, tint: new THREE.Color(colour(squad.n.p)) };
    figures.push(f);
    return f;
  }
  function drop(f) { figures.splice(figures.indexOf(f), 1); }
  const members = (squad, pair) => figures.filter(f => f.squad === squad && f.post >> 1 === pair && f.state !== "fall");
  function stand(f) {
    place(f.n, POSTS[f.post], f.at);
    face(f);
    f.path.length = 0;
    f.state = "post";
  }

  // Returns the bases that are waiting for soldiers.
  function sync(nodes) {
    const short = [];
    if (!baked) return short;
    for (const [name, squad] of squads) if (!nodes.has(name)) {
      for (const f of figures.filter(f => f.squad === squad)) drop(f);
      squads.delete(name);
    }
    for (const [name, n] of nodes) {
      let squad = squads.get(name);
      const first = !squad;
      if (first) squads.set(name, squad = { name, n, lot: n.lot });
      const moved = squad.n !== n || squad.lot !== n.lot;
      squad.n = n;
      squad.lot = n.lot;
      if (moved) for (const f of figures) if (f.squad === squad) {
        f.n = n;
        if (f.state === "post" || f.state === "walk") stand(f);
        else if (f.state === "fall") f.sink = 1;
      }
      for (let k = 0; k < pairs.length; k++) {
        const team = members(squad, k);
        if (pairs[k].off(n.p)) {
          for (const f of team) if (f.state === "post" || f.state === "walk") { f.state = "fall"; f.t = 0; }
        } else if (pairs[k].on(n.p) && !team.length) {
          if (first) for (const post of [2 * k, 2 * k + 1]) stand(add(squad, post));
          else if (!short.includes(n)) short.push(n);
        }
      }
    }
    return short;
  }

  // Line up the missing soldiers behind their vehicle on the barracks lift.
  function muster(unit, lift, tail) {
    const squad = squads.get(unit.n.p.name);
    if (!squad) return;
    let i = 0;
    for (let k = 0; k < pairs.length; k++) {
      if (!pairs[k].on(unit.n.p) || members(squad, k).length) continue;
      for (const post of [2 * k, 2 * k + 1]) {
        const f = add(squad, post);
        f.state = "lift";
        f.unit = unit;
        f.yaw = 0;
        f.at.set(lift.x + (i % 2 ? .2 : -.2), lift.y, tail - .3 - (i >> 1) * .36);
        i++;
      }
    }
  }
  const party = unit => figures.filter(f => f.unit === unit);
  function raise(unit, y) { for (const f of party(unit)) f.at.y = y; }
  function board(unit, tail) {
    party(unit).forEach((f, i) => {
      f.state = "board";
      f.wait = i * .45;
      f.path = [new THREE.Vector3(unit.m.position.x, f.at.y, tail + .16)];
    });
  }
  const boarded = unit => party(unit).every(f => f.state === "aboard");
  // Step down between the parked vehicles and the hall, then walk to the post.
  function arrive(unit) {
    party(unit).forEach((f, i) => {
      f.unit = null;
      if (unit.n !== f.n || pairs[f.post >> 1].off(f.n.p)) { drop(f); return; }
      const bay = f.n.g.worldToLocal(unit.m.position.clone());
      const post = POSTS[f.post];
      place(f.n, [bay.x, Math.max(LANE + .16, bay.z - .4 * unit.m.scale.x / f.n.lot.scale - .13)], f.at);
      f.state = "walk";
      f.wait = i * .6;
      f.path = [[bay.x, LANE], [post[0], LANE], post].map(q => place(f.n, q));
    });
  }
  function dismiss(unit) { for (const f of party(unit)) drop(f); }

  const matrix = new THREE.Matrix4(), base = new THREE.Matrix4(), turn = new THREE.Quaternion(),
    up = new THREE.Vector3(0, 1, 0), size = new THREE.Vector3(), at = new THREE.Vector3();
  function update(dt, foes, fire) {
    if (!baked) return;
    for (let i = figures.length - 1; i >= 0; i--) {
      const f = figures[i];
      f.t += dt;
      f.clip = "idle";
      if (f.state === "fall") {
        f.clip = "fall";
        if (f.t > 3) f.sink += dt;
        if (f.sink >= 1) drop(f);
        continue;
      }
      if (f.wait > 0) { f.wait -= dt; continue; }
      if (f.path.length) {
        const to = f.path[0], dx = to.x - f.at.x, dz = to.z - f.at.z, d = Math.hypot(dx, dz), step = PACE * dt;
        f.clip = "walk";
        if (d > .001) f.yaw = Math.atan2(dx, dz);
        if (f.state === "board" && d < .3) f.at.y += dt * .7;     // up the tailgate
        if (d > step) { f.at.x += dx / d * step; f.at.z += dz / d * step; continue; }
        f.at.x = to.x; f.at.z = to.z;
        f.path.shift();
        if (f.path.length) continue;
        if (f.state === "board") f.state = "aboard";
        else stand(f);
        continue;
      }
      if (f.state !== "post") continue;
      let foe = null, best = RANGE * RANGE;
      for (const R of foes) {
        const d = R.r.position.distanceToSquared(f.at);
        if (d < best) { best = d; foe = R; }
      }
      if (!foe) { if (f.engaged) { f.engaged = false; face(f); } continue; }
      f.engaged = true;
      f.clip = "attack";
      f.yaw = Math.atan2(foe.r.position.x - f.at.x, foe.r.position.z - f.at.z);
      if ((f.shotT -= dt) <= 0) { f.shotT = .7 + Math.random() * .9; fire(f, foe); }
    }
    draw();
  }
  function draw() {
    let count = 0;
    for (const f of figures) {
      if (f.state === "aboard" || count === LIMIT) continue;
      const frames = baked.clips[f.clip], k = Math.floor(f.t * RATE);
      const pose = frames[f.clip === "fall" ? Math.min(k, frames.length - 1) : k % frames.length];
      const s = model.scale * .72 * f.n.lot.scale;
      base.compose(at.copy(f.at).setY(f.at.y - f.sink * .4), turn.setFromAxisAngle(up, f.yaw), size.setScalar(s));
      for (let j = 0; j < batches.length; j++) batches[j].setMatrixAt(count, matrix.multiplyMatrices(base, pose[j]));
      base.makeScale(f.n.lot.scale * .72, 1, f.n.lot.scale * .72);
      base.setPosition(f.at.x, f.at.y + .012 - f.sink * .4, f.at.z);
      rings.setMatrixAt(count, base);
      rings.setColorAt(count, f.tint);
      count++;
    }
    for (const mesh of [...batches, rings]) {
      mesh.count = count;
      mesh.visible = count > 0;
      if (count) mesh.instanceMatrix.needsUpdate = true;
    }
    if (count) rings.instanceColor.needsUpdate = true;
  }
  return { sync, muster, raise, board, boarded, arrive, dismiss, update, figures, ready: !!baked };
}
