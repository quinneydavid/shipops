// A VM is a provisioned runner, not proof of a CI job. Only individually
// identified VMs get a figure. Waiting requests are the trucks in queues.js.
// The Operations desk shows uncapped totals.
import * as THREE from "/static/vendor/three.module.min.js";

import { jobReport } from "/static/js/operations.js";

export const BARRACKS = { x: 33, z: -6.9, y: -.12, w: 13.8, d: 7.55 };
// Recruits ride up here with their vehicle, on the yard west of the bays.
export const MUSTER = { x: BARRACKS.x - 5.9, z: BARRACKS.z + 2 };
export const PLATFORMS = [
  ["macos", "macOS", 0x6cdebd],
  ["windows", "Windows", 0x77bbff],
  ["linux", "Linux", 0xffc660],
];
export const SCALE = .7;
const LANES = 6;
const capacity = PLATFORMS.length * LANES;
const valid = id => Number.isSafeInteger(id) && id >= 0;
const target = state => state === "preparing" ? .47 : 1.29;

// What one platform has waiting: listed request IDs and the true total. Null
// means no reading, which is different from an empty queue.
export function queueOf(pools, platform) {
  if (!Array.isArray(pools) || !pools.length) return null;
  const ids = new Set();
  let total = 0;
  for (const p of pools) {
    if (!valid(p?.id) || p.platform !== platform) continue;
    const listed = new Set(Array.isArray(p.waiting) ? p.waiting.filter(valid) : []);
    const counts = [p.queued, p.waiting_total].filter(valid);
    // A VM pool reports its slots and lists its requests. Others need a count.
    if (!listed.size && !counts.length && !(valid(p.slots) && Array.isArray(p.waiting))) return null;
    for (const id of listed) ids.add(id);
    total += Math.max(listed.size, ...counts);
  }
  return { ids: [...ids], total: Math.max(total, ids.size) };
}

// What was cancelled while it waited: request IDs, or a running count for the
// pools that only report a count.
export function cancelledOf(pools, platform) {
  const ids = new Set();
  let total = null;
  for (const p of Array.isArray(pools) ? pools : []) {
    if (!valid(p?.id) || p.platform !== platform) continue;
    for (const id of Array.isArray(p.cancelled) ? p.cancelled : []) if (valid(id)) ids.add(id);
    if (valid(p.cancelled_total)) total = (total || 0) + p.cancelled_total;
  }
  return { ids, total };
}

// Sample a pair of phases for each action. Every engineer uses those same
// limb transforms, so additional figures cost no extra draw calls or mixers.
function crew(root, model) {
  const parts = [], poses = [];
  for (const action of ["idle", "walk", "work"]) {
    const clip = model.clips.find(c => c.name.split("|").pop() === action);
    for (const offset of [0, .43]) {
      const rig = model.scene.clone(true), mixer = new THREE.AnimationMixer(rig), limbs = [];
      rig.traverse(o => {
        if (!o.isMesh) return;
        limbs.push(o);
        if (poses.length) return;
        const batch = new THREE.InstancedMesh(o.geometry, o.material, capacity);
        batch.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
        batch.userData.barracksCrew = true;
        batch.boundingSphere = new THREE.Sphere(new THREE.Vector3(0,.5,1.45), 7.65);
        batch.castShadow = batch.receiveShadow = true;
        batch.count = 0;
        root.add(batch);
        parts.push(batch);
      });
      mixer.clipAction(clip).play();
      mixer.setTime(offset);
      poses.push({rig, mixer, limbs});
    }
  }
  const local = new THREE.Matrix4(), matrix = new THREE.Matrix4();
  const scale = model.scale * .79;
  function draw(figures, dt) {
    for (let i = 0; i < parts.length; i++) parts[i].count = figures.length;
    if (!figures.length) return;
    for (let i = 0; i < poses.length; i++) {
      const pose = poses[i];
      pose.mixer.update(dt * (i < 2 ? .48 : i < 4 ? 1.55 : .82));
      pose.rig.updateMatrixWorld();
    }
    for (let i = 0; i < figures.length; i++) {
      const u = figures[i], dest = target(u.state);
      const step = Math.min(Math.abs(dest - u.z), dt * .74);
      if (step) u.z += Math.sign(dest - u.z) * step;
      const walking = Math.abs(dest - u.z) > .001;
      const phase = (walking ? 2 : u.state === "running" ? 4 : 0) + (u.id % 2);
      const dir = walking && u.z > dest ? -scale : scale;
      local.makeScale(dir, scale, dir);
      local.setPosition(u.x, 0, u.z);
      const limbs = poses[phase].limbs;
      for (let j = 0; j < parts.length; j++) {
        matrix.multiplyMatrices(local, limbs[j].matrixWorld);
        parts[j].setMatrixAt(i, matrix);
      }
    }
    for (let i = 0; i < parts.length; i++) parts[i].instanceMatrix.needsUpdate = true;
  }
  return draw;
}

export function createBarracks(scene, models, label, bulb) {
  const seen = new Set(), bays = new Map(), figures = [], picks = [];
  if (!models.barracks || !models.worker) return { picks, sync() {}, update() {} };
  const root = new THREE.Group();
  // In proportion to a project hall, with the parade ground still on the road.
  root.scale.setScalar(SCALE);
  root.position.set(BARRACKS.x, BARRACKS.y, BARRACKS.z + BARRACKS.d / 2 * (1 - SCALE));
  scene.add(root);
  picks.push(root);
  const draw = crew(root, models.worker);
  for (const [platform, title, paint] of PLATFORMS) {
    const g = models.barracks.scene.clone(true);
    g.position.x = (bays.size - 1) * 4.6;
    g.userData.barracks = platform;
    root.add(g);
    const sign = label(title + " barracks", "#f5e9c8");
    sign.scale.set(3.89,.73,1);
    sign.position.set(0,2.63,-.3);
    g.add(sign);
    const bay = { platform, title, g, sign, status:"No reading", base:"No reading", rows:[], cues:[], time:0, color:0 };
    g.traverse(o => {
      if (o.material?.name === "Bay lamp") o.material = bulb;
      else if (o.material?.name === "Platform") {
        o.material = o.material.clone();
        o.material.color.setHex(paint);
      } else if (o.material?.name === "Signal") {
        bay.signal = o.material = o.material.clone();
        o.material.color.setHex(0x252828);
      }
    });
    bay.strength = bay.signal.emissiveIntensity;
    bays.set(platform, bay);
  }
  let deadline = Infinity;
  // Flash reports in arrival order, even when a whole job ran between
  // snapshots. A report never fabricates a live worker or changes capacity.
  function light(bay) {
    const cue = bay.cues[0];
    bay.status = cue ? cue.title : bay.base;
    bay.signal.emissive.setHex(cue ? (cue.start ? 0x29eaff : 0xffbd42) : bay.color);
    bay.signal.emissiveIntensity = cue ? 3 : bay.strength;
  }
  function sync(pools, expires, now = performance.now(), events = []) {
    const current = Array.isArray(pools) && expires > now;
    deadline = current ? expires : Infinity;
    figures.length = 0;
    for (const bay of bays.values()) {
      const rows = current ? pools.filter(p => valid(p?.id) && p.platform === bay.platform) : [];
      const vms = new Map(), queued = current && queueOf(pools, bay.platform)?.total || 0;
      for (const p of rows) {
        // Pool indices are only valid for the current snapshot.
        if (Array.isArray(p.units)) for (const u of p.units) {
          if (valid(u?.id) && (u.state === "running" || u.state === "preparing")) vms.set(u.id, u.state);
        }
      }
      // Keep each existing figure in its own lane across polls and pool reordering.
      bay.rows = bay.rows.filter(u => vms.has(u.id));
      const assigned = new Set(), lanes = new Set();
      for (const u of bay.rows) {
        assigned.add(u.id); lanes.add(u.lane);
        u.status = u.state = vms.get(u.id);
      }
      for (const [id, state] of vms) {
        if (lanes.size === LANES) break;
        if (assigned.has(id)) continue;
        let lane = 0;
        while (lanes.has(lane)) lane++;
        lanes.add(lane);
        bay.rows.push({ platform:bay.platform, title:bay.title + " · VM #" + id, id, status:state, state, lane,
          x:bay.g.position.x + (lane - 2.5) * .511, z:-.12 });
      }
      figures.push(...bay.rows);
      const activity = vms.size || queued;
      const readings = [];
      if (vms.size) readings.push(vms.size + (vms.size === 1 ? " VM" : " VMs"));
      if (queued) readings.push(queued + (queued === 1 ? " queued request" : " queued requests"));
      bay.base = !rows.length ? "No reading" : !activity ? "No individual records" : readings.join(" · ");
      if (vms.size > LANES || queued > LANES) bay.base += " · Full list in Operations";
      bay.color = queued ? 0xff9a29 : vms.size ? 0x32d7c9 : 0;
      if (!rows.length) { bay.time = 0; bay.cues.length = 0; }
      else for (const event of events) {
        if (event?.platform !== bay.platform || seen.has(event.id)) continue;
        const cue = jobReport(event);
        if (!cue) continue;
        seen.add(event.id);
        if (seen.size > 256) seen.delete(seen.values().next().value);
        if (bay.cues.length < 12) bay.cues.push(cue);
      }
      light(bay);
    }
    draw(figures, 0);
  }
  const all = [...bays.values()];
  function rehearse() {
    for (const bay of all) {
      bay.time = 0;
      bay.cues.length = 0;
      bay.cues.push({start:true,title:"Drill · Start light"}, {start:false,title:"Drill · Finish light"});
      light(bay);
    }
  }
  function update(dt, zoom, now = performance.now()) {
    const stale = now >= deadline;
    if (stale) sync(null, 0, now);
    else if (figures.length) draw(figures, dt);
    for (let i = 0; i < all.length; i++) {
      const bay = all[i];
      bay.sign.visible = zoom < 10;
      if (!bay.cues.length) continue;
      bay.time += dt;
      if (bay.time >= 1.6) {
        bay.time = 0;
        bay.cues.shift();
        light(bay);
      } else bay.signal.emissiveIntensity = 3.5 * Math.min(1, (1.6 - bay.time) * 2);
    }
    return stale;
  }
  function pick(obj, instance) {
    return obj.userData.barracksCrew ? figures[instance] : bays.get(obj.userData.barracks);
  }
  return { sync, update, picks, pick, figures, bays, rehearse };
}
