// The Cortex flies a drone swarm over its own ground. The number in the air
// follows the measured token rate, the same reading that turns the Cortex.
// The rest wait on the roost above the Foundry. Without a reading all land.
import * as THREE from "/static/vendor/three.module.min.js";

export const DRONES = 48, FULL = 100000;      // tokens per minute with everything in the air
export const ROOST = [-3.9, 3.62, 2.7];       // on the Foundry's roof beams, relative to the slab
export const AIR = { y0: 7.4, y1: 10.9, r: 5.7 };
const LAYERS = 4, PER = DRONES / LAYERS, CLIMB = 7;

// Square root, so four times the tokens put twice the drones in the air.
export const airborne = rate => rate > 0 ? Math.min(DRONES, Math.ceil(DRONES * Math.sqrt(rate / FULL))) : 0;

export function createSwarm(scene, model, territory) {
  const g = new THREE.Group();
  g.name = "Drone swarm";
  g.position.set(territory.x, -.15, territory.z);
  const site = { g, drones: [], want: 0, sync, update };
  if (!model) return site;
  const rack = model.scene.getObjectByName("Roost").clone(true);
  rack.position.set(...ROOST);
  g.add(rack);
  const batches = [], pose = new THREE.Object3D(), spot = new THREE.Vector3(), last = new THREE.Vector3(), push = new THREE.Vector3();
  pose.rotation.order = "YXZ";
  let lamp;
  model.scene.getObjectByName("Drone").traverse(o => {
    if (!o.isMesh) return;
    if (o.material.name === "Drone lamp") lamp = o.material;
    const m = new THREE.InstancedMesh(o.geometry, o.material, DRONES);
    m.name = "Drone";
    m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    m.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 6, 0), 10);
    m.castShadow = m.receiveShadow = false;
    batches.push(m);
    g.add(m);
  });
  for (let i = 0; i < DRONES; i++) {
    // Neighbours on the rack fly in different layers. Within a layer every
    // drone keeps its own radius and angle, so two in orbit never meet.
    const layer = i % LAYERS, n = Math.floor(i / LAYERS), r = 3.3 * Math.sqrt((n + .7) / PER);
    site.drones.push({ layer, r, a: n * 2.39996, k: 0, yaw: 0, at: new THREE.Vector3(), dodge: new THREE.Vector3(),
      pad: new THREE.Vector3(ROOST[0] - 2.25 + .5 * Math.floor(i / 5), ROOST[1] + .33, ROOST[2] - 1.16 + .58 * (i % 5)) });
  }
  let clock = 0, moving = true;
  function sync(rate) { site.want = airborne(rate); }
  function orbit(d, out) {
    const a = d.a + clock * (.34 + .07 * d.layer) * (d.layer % 2 ? -1 : 1);
    return out.set(2.1 * Math.sin(clock * .19) + d.r * Math.cos(a),
      8 + .8 * d.layer + .22 * Math.sin(clock * .7 + d.layer), 1.4 * Math.cos(clock * .23) + d.r * Math.sin(a));
  }
  // Climbing and landing cross the swarm. Whoever comes close is pushed aside
  // smoothly, and the detour fades once the way is clear.
  function avoid(dt) {
    let transit = false;
    for (const d of site.drones) if (d.k > 0 && d.k < 1) transit = true;
    for (const d of site.drones) d.dodge.multiplyScalar(Math.max(0, 1 - dt * 1.2));
    if (!transit) return;
    for (let i = 0; i < DRONES; i++) for (let j = i + 1; j < DRONES; j++) {
      const a = site.drones[i], b = site.drones[j];
      if (!a.k && !b.k) continue;
      push.subVectors(a.at, b.at);
      const d = push.length();
      if (d >= 1.05) continue;
      push.multiplyScalar(dt * 7 * (1.05 - d) / Math.max(.05, d));
      a.dodge.add(push); b.dodge.sub(push);
    }
  }
  const ease = k => k * k * (3 - 2 * k);
  function update(dt) {
    if (site.want || moving) clock += dt;
    if (lamp) lamp.emissiveIntensity = site.want ? 2.6 : .05;
    if (!moving && !site.want) return;
    moving = false;
    avoid(dt);
    for (let i = 0; i < DRONES; i++) {
      const d = site.drones[i], up = i < site.want;
      last.copy(d.at);
      d.k = THREE.MathUtils.clamp(d.k + (up ? 1 : -1) * dt / CLIMB, 0, 1);
      // Straight up from the pad, then across. The way home is the same.
      const rise = ease(Math.min(1, d.k / .55)), over = ease(Math.max(0, (d.k - .45) / .55));
      orbit(d, spot);
      d.at.set(d.pad.x + (spot.x - d.pad.x) * over, d.pad.y + (spot.y - d.pad.y) * rise, d.pad.z + (spot.z - d.pad.z) * over).addScaledVector(d.dodge, rise);
      if (d.k > 0) moving = true;
      const dx = d.at.x - last.x, dz = d.at.z - last.z, fast = dt > 0 ? Math.hypot(dx, dz) / dt : 0;
      if (d.k === 0) d.yaw = 0;
      else if (fast > .15) {
        const turn = Math.atan2(dz, -dx) - d.yaw;
        d.yaw += Math.atan2(Math.sin(turn), Math.cos(turn)) * Math.min(1, dt * 4);
      }
      pose.position.copy(d.at);
      pose.rotation.set(0, d.yaw, d.k > 0 ? Math.min(.3, fast * .12) : 0);
      pose.updateMatrix();
      for (let j = 0; j < batches.length; j++) batches[j].setMatrixAt(i, pose.matrix);
    }
    for (let j = 0; j < batches.length; j++) batches[j].instanceMatrix.needsUpdate = true;
  }
  update(0);
  scene.add(g);
  return site;
}
