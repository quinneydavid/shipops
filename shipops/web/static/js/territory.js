// The machines' own ground. Each building follows one measured reading and
// stands still without it. Nothing here claims a real intruder or a real model.
import * as THREE from "/static/vendor/three.module.min.js";

export const TERRITORY = { x: -53, z: 20, w: 15, d: 11.6 };
// Every machine leaves by the Foundry's aisle and crosses to a breach beside
// the road. It goes under there and surfaces at its target's gate, so no
// attack ever walks through road traffic.
export const MARCH = [[-52.9, 22.7], [-52.9, 12.6], [-46, 5.8]];
const SLAB = -.05;
export const marchHeight = (x, z, ground) =>
  Math.abs(x - TERRITORY.x) < TERRITORY.w/2 && Math.abs(z - TERRITORY.z) < TERRITORY.d/2 ? Math.max(ground, SLAB) : ground;
const SIGNS = [["Foundry", -3.9, 4.5, 2.7], ["Heap", -3.9, 3.5, -2.9], ["Cortex", 3.8, 7.3, -2.5], ["Stripper", 3.8, 3.7, 2.9]];
const LAMPS = ["Foundry light", "Cortex light", "Stripper light"];
const CUE = 5;

export function createTerritory(scene, model, label) {
  const g = model?.scene.clone(true) || new THREE.Group();
  g.name = "Machine territory";
  g.position.set(TERRITORY.x, -.15, TERRITORY.z);
  scene.add(g);
  const center = new THREE.Vector3(TERRITORY.x, 1.4, TERRITORY.z);
  const node = name => g.getObjectByName(name);
  const arm = node("FoundryArm"), press = node("FoundryPress"), ring = node("CortexRing"), drums = [node("DrumA"), node("DrumB")];
  const rest = press?.position.y, lamps = {}, heap = [];
  g.traverse(o => { if (LAMPS.includes(o.material?.name)) lamps[o.material.name] = o.material; });
  for (let i = 0; node("HeapLight_" + i); i++) node("HeapLight_" + i).traverse(o => {
    if (o.material?.name === "Heap light") heap[i] = o.material = o.material.clone();
  });
  const signs = model ? SIGNS.map(([name, x, y, z]) => {
    const sign = label("The " + name, "#d9b8ff");
    sign.position.set(x, y, z);
    sign.scale.set(3.3, .62, 1);
    sign.visible = false;
    g.add(sign);
    return sign;
  }) : [];
  let clock = 0, cue = 0;
  const site = { g, center, threats: 0, failing: false, rate: 0, get focus() { return !!model && cue > 0; }, sync, update };

  // threats = bases with a current cause, failing = CI is red somewhere,
  // rate = measured tokens per minute over every fresh reading.
  function sync({ threats, failing, rate }) {
    if (threats > site.threats) cue = CUE;
    if (!threats) cue = 0;
    Object.assign(site, { threats, failing, rate });
  }
  function glow(name, on, level = 2.2) { if (lamps[name]) lamps[name].emissiveIntensity = on ? level : .04; }
  function update(dt, zoom, machines) {
    if (!model) return;
    cue = Math.max(0, cue - dt);
    const building = site.threats > 0 || machines > 0;
    if (building) {
      clock += dt;
      arm.rotation.y = .55 * Math.sin(clock * 1.1);
      press.position.y = rest - .5 * Math.max(0, Math.sin(clock * 2.2)) ** 3;
    }
    if (site.failing) for (let i = 0; i < 2; i++) drums[i].rotation.z += (i ? 1 : -1) * dt * 2.4;
    // Five orders of magnitude, so a quiet agent and a busy lab both show.
    const pace = site.rate > 0 ? Math.min(1, Math.log10(1 + site.rate) / 5) : 0;
    ring.rotation.y += dt * pace * 1.5;
    glow("Foundry light", building);
    glow("Stripper light", site.failing);
    glow("Cortex light", pace > 0, .5 + 2.2 * pace);
    for (let i = 0; i < heap.length; i++) heap[i].emissiveIntensity = i < site.threats ? 3 : .04;
    for (let i = 0; i < signs.length; i++) signs[i].visible = zoom < 11;
  }
  return site;
}
