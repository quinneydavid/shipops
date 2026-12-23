// Golden image press. The feed gives states without image names or job identifiers.
import * as THREE from "/static/vendor/three.module.min.js";
import { goldenStatus } from "/static/js/operations.js";

export const ARMOURY = { x: -32, z: -9 };
const cues = new Map([["golden-start", "Build started"], ["golden-ready", "Build finished"], ["golden-failed", "Failed"]]);
const colors = new Map([["Building", 0xffb235], ["Testing", 0x63daff], ["Ready", 0x5ff9af],
  ["Failed", 0xff3622], ["Build started", 0xffb235], ["Build finished", 0x5ff9af]]);

export function createArmoury(scene, model, label) {
  const g = model?.scene.clone(true) || new THREE.Group();
  g.position.set(ARMOURY.x, -.12, ARMOURY.z);
  g.scale.setScalar(.43);
  g.userData.armoury = true;
  const center = g.position.clone(); center.y += .95;
  const mixer = new THREE.AnimationMixer(g);
  for (const clip of model?.clips || []) mixer.clipAction(clip).play();
  let lamp;
  g.traverse(o => { if (o.material?.name === "Press signal") lamp = o.material; });
  scene.add(g);
  const signs = new Map();
  if (model) for (const status of colors.keys()) {
    const sign = label("Armoury · " + status, "#ffe4ba");
    sign.position.copy(center); sign.position.y += 1.95;
    sign.scale.set(4.65, .87, 1);
    sign.visible = false;
    signs.set(status, sign);
    scene.add(sign);
  }
  const seen = new Set();
  let deadline = 0, until = 0, reading = null, cue = null, sign = null;
  const bay = { g, center, kind: "armoury", title: "Golden image armoury", status: "No reading",
    active: false, focus: false, picks: model ? [g] : [], sync, update };

  function status() {
    if (sign) sign.visible = false;
    bay.status = reading || cue || "No reading";
    sign = signs.get(bay.status);
    if (lamp) lamp.emissive.setHex(colors.get(bay.status) || 0);
    // A start audit can predate a later completion by one poll. Only a current
    // building/testing record is evidence that the machinery is still running.
    bay.active = reading === "Building" || reading === "Testing";
    mixer.timeScale = reading === "Testing" ? .5 : 1;
    bay.focus = !!(cue && model);
  }
  function sync(rows, events, expires) {
    const now = performance.now();
    deadline = expires;
    reading = goldenStatus(rows);
    for (const event of events) {
      if (!event.id || !cues.has(event.type) || seen.has(event.id)) continue;
      seen.add(event.id);
      if (seen.size > 256) seen.delete(seen.values().next().value);
      cue = cues.get(event.type);
      until = now + 6000;
    }
    if (expires <= now) reading = cue = null;
    status();
  }
  function update(dt, now, night, zoom) {
    if (deadline && now >= deadline) { deadline = 0; reading = cue = null; status(); }
    else if (cue && now >= until) { cue = null; status(); }
    if (bay.active) mixer.update(dt);
    if (sign) sign.visible = zoom < 8;
    if (lamp) lamp.emissiveIntensity = (bay.active ? 2 + 3 * night : 1.1) +
      (bay.focus ? .8 + .7 * Math.cos(now * .006) : 0);
  }
  return bay;
}
