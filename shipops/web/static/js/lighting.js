// Keep light count fixed. Adding/removing lights at dusk would recompile every
// standard material, including on the TV. Only the sun casts shadows.
import * as THREE from "/static/vendor/three.module.min.js";

// `extra` are lamps that somebody lights and puts out (evening.js).
export function createLighting(scene, sun, world, zones, workshop, lean, extra = () => []) {
  const lamps = [], fixed = [], sources = [];
  const east = new THREE.Vector3(), up = new THREE.Vector3(), ray = new THREE.Vector3();
  const origin = new THREE.Vector3();
  for (let i = 0; i < (lean ? 2 : 4); i++) {
    const light = new THREE.PointLight(0xffba73, 0, 5, 2);
    light.name = "Work light";
    scene.add(light);
    lamps.push({light, source: null});
  }
  function lamp(x, y, z, color, flux, range, project = null) {
    return {x, y, z, color, flux, range, project, score: Infinity, selected: false};
  }
  for (const [key, zone] of Object.entries(zones)) {
    const sign = zone.z > 0 ? -1 : 1;
    fixed.push(lamp(world.gates[key].x, zone.h + 1.55, zone.z + sign * (zone.d / 2 + .72),
      0xffbc78, 9, 5.7));
  }
  fixed.push(lamp(9.7, 3.45, 23.4, 0xffbd79, 29, 7.3),
    lamp(7.95, 3.05, 27.1, 0x9bdcff, 14, 6.1),
    lamp(workshop.x, 2.32, workshop.z + 1.4, 0xffb967, 16, 6.2));
  for (const site of Object.values(world.fields)) {
    fixed.push(lamp(site.x, site.y + 2.15, site.z + 1.65, 0x77dcff, 9, 5.6));
  }

  function sync(nodes) {
    sources.length = 0; sources.push(...fixed, ...extra());
    for (const node of nodes.values()) {
      const {x,y,z} = node.g.position, s = node.g.scale.x;
      // Follow plot compaction while retaining each fixture's identity.
      const l = node.porch ??= lamp(x, y, z, 0xffcb88, 0, 0, node);
      l.x = x; l.y = y + 1.38*s; l.z = z + 1.36*s;
      l.flux = 4.8*s*s; l.range = 3.75*s;
      sources.push(l);
    }
    for (const slot of lamps) {
      if (slot.source && !sources.includes(slot.source)) {
        slot.light.intensity = 0; slot.source = null;
      }
    }
  }

  function shadow(target, zoom, aspect) {
    const camera = sun.shadow.camera;
    // Quantise coverage, then lock the target to whole texels in light space.
    // The direction set by env.update is an offset from the camera target.
    const span = Math.min(64, Math.max(9, Math.ceil(zoom * Math.max(2.25, aspect + .55))));
    if (camera.right !== span) {
      camera.left = camera.bottom = -span;
      camera.top = camera.right = span;
      camera.updateProjectionMatrix();
    }
    const step = 2 * span / sun.shadow.mapSize.x;
    ray.copy(sun.position).normalize();
    east.set(ray.z, 0, -ray.x).normalize();
    up.crossVectors(ray, east);
    const x = target.dot(east), y = target.dot(up);
    origin.copy(target).addScaledVector(east, Math.round(x / step) * step - x)
      .addScaledVector(up, Math.round(y / step) * step - y);
    sun.position.add(origin);
    sun.target.position.copy(origin);
    sun.target.updateMatrixWorld();
  }

  function update(target, zoom, aspect, state, time, dt) {
    shadow(target, zoom, aspect);
    // The computer room and gate are on backup power in a confirmed outage.
    // A slow voltage sag keeps text legible even during a storm.
    const grid = state.wet ? .73 + .14*Math.sin(time * 2.1) + .09*Math.sin(time * 5.3) : 1;
    const amount = grid * state.lampsOn;
    scene.environmentIntensity = (.065 + .285 * (1 - state.night)) * (state.wet ? .76 : 1);
    for (let i = 0; i < sources.length; i++) {
      const l = sources[i];
      l.selected = false;
      l.score = (target.x - l.x)**2 + (target.z - l.z)**2;
      if (!l.flux) l.score = Infinity;
      const p = l.project?.p;
      if (p && (p.power === "OFF" || p.parked || p.state === "cold")) l.score = Infinity;
    }
    for (let i = 0; i < lamps.length; i++) {
      const slot = lamps[i], light = slot.light;
      let best = null, score = Infinity;
      for (let j = 0; j < sources.length; j++) {
        const l = sources[j];
        const rank = l.score * (l === slot.source ? .79 : 1);
        if (!l.selected && rank < score) { best = l; score = rank; }
      }
      if (best) best.selected = true;
      if (best !== slot.source) {
        light.intensity *= Math.exp(-24*dt);
        if (light.intensity > .04 && slot.source?.score !== Infinity) continue;
        slot.source = best; light.intensity = 0;
      }
      if (!best) continue;
      light.color.setHex(best.color);
      light.position.set(best.x, best.y, best.z);
      light.distance = best.range;
      const level = best.project?.p.state === "warm" ? .3 : 1;
      light.intensity = THREE.MathUtils.damp(light.intensity, amount * best.flux * level, 11, dt);
    }
    return grid;
  }
  return { sync, update };
}
