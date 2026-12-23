// Two independent fabrication lines, driven only by the public builder snapshot.
import * as THREE from "/static/vendor/three.module.min.js";

export const WORKSHOP_PAD = { x: -32, z: -1.8 };
const SCALE = .68;

// Keep one dynamic buffer on the nozzle. Hot metal fans out and falls under gravity.
function spray() {
  const count = 16;
  const geo = new THREE.BufferGeometry();
  const pos = new THREE.BufferAttribute(new Float32Array(count * 6), 3);
  pos.setUsage(THREE.DynamicDrawUsage);
  geo.setAttribute("position", pos);
  const sparks = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({
    color: 0xffbe54, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  sparks.frustumCulled = false;
  sparks.visible = false;
  function advance(time) {
    for (let i = 0; i < count; i++) {
      const age = (time + .087 * i) % .32, angle = i * 2.4;
      const vx = 1.25 * Math.cos(angle), vz = .8 + Math.sin(angle), vy = 1.1 + (i % 5) * .24;
      for (let end = 0; end < 2; end++) {
        const t = Math.max(0, age - .032 * end);
        pos.setXYZ(2 * i + end, vx * t, vy * t - 4.905 * t * t, vz * t);
      }
    }
    pos.needsUpdate = true;
  }
  return { sparks, advance };
}

function line(scene, model, apron, kind, title, offset, label) {
  const g = model.scene.clone(true);
  // In proportion to a project hall. The front lip still meets the road.
  g.scale.setScalar(SCALE);
  g.position.set(WORKSHOP_PAD.x + offset * SCALE, -.12, WORKSHOP_PAD.z + 3.1 * (1 - SCALE));
  g.userData.workshop = kind;
  if (apron) {
    // The front lip meets the west road shoulder without entering the lane.
    const slab = apron.scene.clone(true);
    slab.scale.set(.63,1,.84);
    slab.position.y = -.045;
    g.add(slab);
  }
  const torch = g.getObjectByName("Torch");
  const { sparks, advance } = spray();
  torch.add(sparks);
  const mixer = new THREE.AnimationMixer(g);
  for (const clip of model.clips) mixer.clipAction(clip).play();
  const lamps = [];
  g.traverse(obj => {
    if (obj.material?.name === "Bay signal") {
      obj.material = obj.material.clone();
      lamps.push(obj.material);
    }
  });
  const sign = label(title, "#f4dfaa");
  sign.scale.set(3.5, .66, 1);
  sign.position.set(0, 3.6, 0);
  g.add(sign);
  scene.add(g);
  const bay = { g, kind, title, torch, sparks, jobs: [], queued: null, active: false, known: false,
    status: "No reading", sync, update };
  function sync(rows) {
    const matching = rows.filter(row => row.kind === kind && Array.isArray(row.running));
    bay.known = matching.length > 0;
    bay.jobs = matching.flatMap(row => row.running).filter(Number.isSafeInteger);
    bay.queued = bay.known && matching.every(row => Number.isSafeInteger(row.queued) && row.queued >= 0)
      ? matching.reduce((n, row) => n + row.queued, 0) : null;
    bay.cancelled = bay.known && matching.every(row => Number.isSafeInteger(row.cancelled_total))
      ? matching.reduce((n, row) => n + row.cancelled_total, 0) : null;
    bay.active = bay.jobs.length > 0;
    bay.status = !bay.known ? "No reading" : bay.active ? "Building" : bay.queued ? "Waiting" : "Idle";
    sparks.visible = bay.active;
    for (const lamp of lamps) {
      lamp.emissive.setHex(bay.active ? 0x68dbff : bay.queued ? 0xff9416 : 0x000000);
      lamp.emissiveIntensity = 2;
    }
  }
  function update(dt, zoom) {
    sign.visible = zoom < 9;
    if (!bay.active) return;
    mixer.update(dt);
    advance(mixer.time);
  }
  return bay;
}

export function createWorkshops(scene, model, apron, label) {
  const bays = model ? {
    apple: line(scene, model, apron, "apple", "Mac workshop", -2.4, label),
    windows: line(scene, model, apron, "windows", "Windows workshop", 2.4, label),
  } : {};
  const lines = Object.values(bays);
  let expires = Infinity, focus = null, until = 0;
  function sync(rows, events, deadline) {
    expires = rows.length ? deadline : Infinity;
    for (const bay of lines) {
      bay.sync(rows);
      if (events.some(e => e.type === "builder-start" && bay.jobs.includes(e.job))) {
        focus = bay;
        until = performance.now() + 7000;
      }
    }
  }
  function update(dt, zoom) {
    const now = performance.now(), expired = now >= expires;
    if (expired) sync([], [], Infinity);
    if (focus && (!focus.active || now >= until)) focus = null;
    for (let i = 0; i < lines.length; i++) lines[i].update(dt, zoom);
    return expired;
  }
  return { bays, picks: lines.map(b => b.g), sync, update, get focus() { return focus; } };
}
