// Animated characters (CC0 Quaternius models in /static/models) and vehicles that move like vehicles.
// Characters: loaded once, cloned per unit with their own skeleton + mixer; animations cross-fade.
// Movers: velocity with acceleration, braking near the goal and a limited turn rate (no instant snapping).
import * as THREE from "/static/vendor/three.module.min.js";
import { GLTFLoader } from "/static/vendor/three-addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "/static/vendor/three-addons/utils/SkeletonUtils.js";
import { kit } from "/static/js/buildings.js";

const FILES = { soldier: "soldier.glb", worker: "worker.glb", robot: "robot-enemy.glb", mech: "mech.glb" };
const HEIGHT = { soldier: 0.85, worker: 0.8, robot: 0.9, mech: 1.5 };
const LIFT = { robot: 1.5, mech: 1.4 };   // these two have very dark albedo
const TONE = { robot: new THREE.Color(0x5a4c44), mech: new THREE.Color(0x56603c) };

export async function loadModels() {
  const loader = new GLTFLoader(), out = {};
  await Promise.all(Object.entries(FILES).map(async ([k, f]) => {
    try {
      const g = await loader.loadAsync(`/static/models/${f}`);
      const box = new THREE.Box3().setFromObject(g.scene), h = box.max.y - box.min.y || 1;
      g.scene.traverse((m) => { if (!m.isMesh) return; m.castShadow = true; m.receiveShadow = false;
        // no environment map in this scene, so metallic surfaces render black: make them matte and lift the colour
        for (const mt of [].concat(m.material)) { mt.metalness = 0; mt.roughness = Math.max(0.6, mt.roughness ?? 0.8); if (mt.color) mt.color.multiplyScalar(LIFT[k] || 1.25); if (k === "robot" && mt.emissive) { mt.emissive.setHex(0x140404); }
          // field paint: raiders in rusty gunmetal, the guard mech in olive drab (bright toy colours pulled most of the way in)
          if (mt.color && TONE[k]) { const hsl = mt.color.getHSL({}), red = hsl.s > 0.6 && (hsl.h < 0.04 || hsl.h > 0.96); if (!red) mt.color.lerp(TONE[k], hsl.l > 0.75 ? 0.8 : 0.6); } } });
      out[k] = { scene: g.scene, clips: g.animations, scale: HEIGHT[k] / h };
    } catch (e) { console.warn("model failed", f, e); }
  }));
  return out;
}

export function character(models, kind, team) {
  const m = models[kind]; if (!m) return null;
  const root = new THREE.Group(), body = SkeletonUtils.clone(m.scene); body.scale.setScalar(m.scale); root.add(body);
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.16, 0.22, 20), new THREE.MeshBasicMaterial({ color: team, transparent: true, opacity: 0.85, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; root.add(ring);
  const mixer = new THREE.AnimationMixer(body), actions = {};
  for (const c of m.clips) actions[c.name.split("|").pop()] = mixer.clipAction(c);
  let current = null;
  function play(name, { fade = 0.25, once = false, speed = 1 } = {}) {
    const a = actions[name] || actions[name.replace("_Gun", "")] || actions.Idle; if (!a || a === current) return a;
    a.reset(); a.setEffectiveTimeScale(speed); a.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, Infinity); a.clampWhenFinished = once;
    a.fadeIn(fade).play(); if (current) current.fadeOut(fade); current = a; return a;
  }
  play(actions.Idle_Gun ? "Idle_Gun" : "Idle", { fade: 0 });
  return { root, mixer, play, actions, kind };
}

// steering mover: accelerates, turns at a limited rate, brakes before the goal
export class Mover {
  constructor(obj, { maxSpeed = 2, accel = 2.5, turn = 3.5, brake = 1.2 } = {}) { Object.assign(this, { obj, maxSpeed, accel, turn, brake }); this.v = 0; }
  step(goal, dt) {
    const p = this.obj.position, d = new THREE.Vector3(goal.x - p.x, 0, goal.z - p.z), dist = d.length();
    if (dist < 0.06) { this.v = Math.max(0, this.v - this.accel * 2 * dt); return true; }
    const want = Math.atan2(d.x, d.z); let diff = want - this.obj.rotation.y;
    diff = Math.atan2(Math.sin(diff), Math.cos(diff));
    this.obj.rotation.y += Math.max(-this.turn * dt, Math.min(this.turn * dt, diff));
    const target = Math.min(this.maxSpeed, dist / this.brake) * Math.max(0.2, Math.cos(diff));
    this.v += Math.max(-this.accel * dt, Math.min(this.accel * dt, target - this.v));
    p.x += Math.sin(this.obj.rotation.y) * this.v * dt; p.z += Math.cos(this.obj.rotation.y) * this.v * dt;
    return false;
  }
}

// --- military vehicles ---------------------------------------------------------------------------------------------
// Olive / sand / grey paint, the owner's colour only as a small painted marking. Each vehicle is a handful of draw
// calls: one vertex-painted body, instanced wheels, shared glass and lamp materials. Forward is +z.
const { V, pb, pcyl, pbar, profile, vcMesh, paint, bx } = kit;
export const PAINT = { olive: 0x566238, oliveD: 0x434d2c, oliveL: 0x66724a, sand: 0xa8996c, sandD: 0x8a7d58, grey: 0x6d7378, greyD: 0x4a4f54, canvas: 0x6e6a48, canvasL: 0x857f5a,
  steel: 0x2e3236, rubber: 0x18191a, wood: 0x8a6e48, crate: 0x5d6b3c, hazard: 0xd2a41c };
const glassM = new THREE.MeshStandardMaterial({ color: 0x2c3e4a, metalness: 0.85, roughness: 0.14 });
// lamps of every vehicle share two materials: life.js turns them up at night and in rain
export const vehicleLights = { head: new THREE.MeshStandardMaterial({ color: 0xcfcfc8, emissive: 0xfff2c8, emissiveIntensity: 0.15 }),
  tail: new THREE.MeshStandardMaterial({ color: 0x3a0806, emissive: 0xff2a1a, emissiveIntensity: 0.3 }) };
// parked vehicles: lamps off (dull lens, no glow)
export const vehicleLightsOff = { head: new THREE.MeshStandardMaterial({ color: 0x8a8a84, roughness: 0.35, metalness: 0.3 }),
  tail: new THREE.MeshStandardMaterial({ color: 0x3a0f0c, roughness: 0.4 }) };
export function lightsOff(root) { root.traverse((m) => { if (m.material === vehicleLights.head) m.material = vehicleLightsOff.head; else if (m.material === vehicleLights.tail) m.material = vehicleLightsOff.tail; }); }
const plain = (geos, m) => { const mesh = new THREE.Mesh(kit.merge(geos), m); mesh.castShadow = true; return mesh; };

// wheels: one instanced mesh per vehicle; the hub has a spoke bar so the turning shows
export function wheelSet(spots, r, w, hub = PAINT.oliveD) {
  const geo = kit.merge([pcyl(r, r, w, 0, 0, 0, PAINT.rubber, 12, "x"), pcyl(r * 0.55, r * 0.55, w + 0.02, 0, 0, 0, hub, 8, "x"), pb(w + 0.03, r * 0.95, r * 0.26, 0, 0, 0, PAINT.steel)]);
  const mesh = new THREE.InstancedMesh(geo, kit.VC.flat, spots.length), m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), X = new THREE.Vector3(1, 0, 0), one = new THREE.Vector3(1, 1, 1), p = new THREE.Vector3();
  mesh.castShadow = true; let a = 0;
  const put = () => { q.setFromAxisAngle(X, a); spots.forEach(([x, z], i) => mesh.setMatrixAt(i, m4.compose(p.set(x, r, z), q, one))); mesh.instanceMatrix.needsUpdate = true; };
  put();
  return { mesh, roll(dist) { if (!dist) return; a += dist / r; put(); } };
}
const lamps = (g, heads, tails) => {
  if (heads.length) g.add(plain(heads.map(([x, y, z, s = 0.09]) => bx(s, s * 0.7, 0.025, x, y, z)), vehicleLights.head));
  if (tails.length) g.add(plain(tails.map(([x, y, z]) => bx(0.08, 0.045, 0.025, x, y, z)), vehicleLights.tail));
};
const bob = (body, speed, k = 0.012) => { body.position.y = Math.sin(performance.now() / 110) * k * Math.min(1, speed); body.rotation.x = -Math.min(0.04, speed * 0.008); };

// light utility vehicle: open tub, folding windscreen, roll bar, spare wheel, jerry can, whip antenna; optional gun
export function jeep(team, { gun = false, color = PAINT.olive } = {}) {
  const g = new THREE.Group(), body = new THREE.Group(), o = color, d = PAINT.steel; g.add(body);
  const P = [pb(0.6, 0.17, 1.22, 0, 0.31, 0, o), pb(0.56, 0.13, 0.44, 0, 0.455, 0.38, o), pb(0.46, 0.1, 0.03, 0, 0.44, 0.615, d), pb(0.68, 0.06, 0.07, 0, 0.26, 0.66, d),
    pb(0.68, 0.06, 0.06, 0, 0.26, -0.64, d), pb(0.11, 0.035, 0.36, -0.315, 0.39, 0.42, o), pb(0.11, 0.035, 0.36, 0.315, 0.39, 0.42, o),
    pb(0.035, 0.15, 0.56, -0.283, 0.47, -0.32, o), pb(0.035, 0.15, 0.56, 0.283, 0.47, -0.32, o), pb(0.6, 0.15, 0.035, 0, 0.47, -0.595, o),
    pb(0.035, 0.26, 0.035, -0.27, 0.64, 0.17, o), pb(0.035, 0.26, 0.035, 0.27, 0.64, 0.17, o), pb(0.575, 0.035, 0.035, 0, 0.77, 0.17, o), pb(0.575, 0.04, 0.035, 0, 0.53, 0.17, o),
    pb(0.2, 0.07, 0.22, -0.145, 0.43, -0.08, PAINT.canvas), pb(0.2, 0.07, 0.22, 0.145, 0.43, -0.08, PAINT.canvas), pb(0.2, 0.2, 0.05, -0.145, 0.53, -0.2, PAINT.canvas), pb(0.2, 0.2, 0.05, 0.145, 0.53, -0.2, PAINT.canvas),
    pb(0.05, 0.05, 0.02, -0.08, 0.5, 0.12, d), pcyl(0.07, 0.07, 0.02, -0.14, 0.56, 0.1, d, 8, "z"),
    pbar(V(-0.27, 0.4, -0.3), V(-0.27, 0.8, -0.3), 0.035, d), pbar(V(0.27, 0.4, -0.3), V(0.27, 0.8, -0.3), 0.035, d), pbar(V(-0.27, 0.8, -0.3), V(0.27, 0.8, -0.3), 0.035, d),
    pcyl(0.14, 0.14, 0.09, 0, 0.5, -0.66, PAINT.rubber, 10, "z"), pcyl(0.07, 0.07, 0.1, 0, 0.5, -0.665, PAINT.oliveD, 8, "z"),
    pb(0.1, 0.17, 0.06, 0.21, 0.47, -0.645, PAINT.oliveD), pbar(V(-0.25, 0.5, -0.56), V(-0.27, 1.18, -0.62), 0.012, d),
    pb(0.012, 0.11, 0.22, -0.302, 0.33, -0.3, team), pb(0.012, 0.11, 0.22, 0.302, 0.33, -0.3, team)];
  if (gun) P.push(pbar(V(0, 0.4, -0.38), V(0, 0.84, -0.38), 0.04, d), pb(0.07, 0.07, 0.3, 0, 0.87, -0.3, d), pcyl(0.013, 0.013, 0.26, 0, 0.88, -0.02, d, 6, "z"), pb(0.1, 0.09, 0.08, 0.07, 0.84, -0.36, PAINT.oliveD));
  body.add(vcMesh(P)); body.add(plain([bx(0.5, 0.18, 0.012, 0, 0.65, 0.17)], glassM));
  lamps(body, [[-0.19, 0.44, 0.633], [0.19, 0.44, 0.633]], [[-0.24, 0.42, -0.617], [0.24, 0.42, -0.617]]);
  const wh = wheelSet([[-0.31, 0.42], [0.31, 0.42], [-0.31, -0.4], [0.31, -0.4]], 0.15, 0.12, PAINT.oliveD); g.add(wh.mesh);
  return { root: g, length: 1.35, update(dt, speed) { wh.roll(speed * dt); bob(body, speed, 0.014); } };
}

// 6x6 cargo truck. cargo: "canvas" (tilt over hoops), "crates" (strapped ammunition crates), "fuel" (tank) or "flat" (empty bed)
export function truck(team, { cargo = "canvas", color = PAINT.olive } = {}) {
  const g = new THREE.Group(), body = new THREE.Group(), o = color, d = PAINT.steel, od = PAINT.oliveD; g.add(body);
  const P = [pb(0.46, 0.09, 1.95, 0, 0.3, -0.02, d), pb(0.7, 0.44, 0.5, 0, 0.63, 0.58, o), pb(0.66, 0.03, 0.46, 0, 0.865, 0.57, od), pb(0.62, 0.25, 0.32, 0, 0.5, 0.97, o),
    pb(0.5, 0.17, 0.03, 0, 0.5, 1.135, d), pb(0.76, 0.08, 0.08, 0, 0.3, 1.15, d), pb(0.14, 0.04, 0.34, -0.36, 0.4, 0.75, od), pb(0.14, 0.04, 0.34, 0.36, 0.4, 0.75, od),
    pb(0.78, 0.07, 1.22, 0, 0.42, -0.36, od), pb(0.04, 0.17, 1.22, -0.39, 0.54, -0.36, o), pb(0.04, 0.17, 1.22, 0.39, 0.54, -0.36, o), pb(0.78, 0.17, 0.04, 0, 0.54, 0.25, o), pb(0.78, 0.17, 0.04, 0, 0.54, -0.97, o),
    pb(0.16, 0.035, 0.84, -0.36, 0.385, -0.5, d), pb(0.16, 0.035, 0.84, 0.36, 0.385, -0.5, d),
    pcyl(0.03, 0.03, 0.42, 0.37, 0.72, 0.3, d, 6), pcyl(0.15, 0.15, 0.1, -0.2, 0.3, -0.02, PAINT.rubber, 10, "x"),
    pb(0.012, 0.16, 0.24, -0.352, 0.56, 0.58, team), pb(0.012, 0.16, 0.24, 0.352, 0.56, 0.58, team)];
  if (cargo === "canvas") {
    const arch = new THREE.CylinderGeometry(0.385, 0.385, 1.2, 9, 1, false, Math.PI / 2, Math.PI); arch.rotateX(Math.PI / 2); arch.scale(1, 0.62, 1); arch.translate(0, 0.86, -0.36);
    P.push(paint(arch, PAINT.canvas, 0.08), pb(0.77, 0.25, 1.2, 0, 0.74, -0.36, PAINT.canvas), pb(0.79, 0.03, 0.03, 0, 0.64, -0.36, PAINT.canvasL));
    for (const z of [0.1, -0.36, -0.82]) P.push(pb(0.8, 0.02, 0.035, 0, 0.75, z, PAINT.sandD));
  } else if (cargo === "crates") {
    for (const [x, y, z, w, h, l] of [[-0.17, 0.6, -0.05, 0.34, 0.26, 0.5], [0.18, 0.58, -0.08, 0.3, 0.22, 0.44], [0, 0.6, -0.62, 0.6, 0.26, 0.5], [0.02, 0.83, -0.6, 0.34, 0.18, 0.4]]) {
      P.push(pb(w, h, l, x, y, z, PAINT.crate), pb(w + 0.01, 0.025, l + 0.01, x, y + h * 0.28, z, PAINT.oliveD), pb(w + 0.01, 0.025, l + 0.01, x, y - h * 0.28, z, PAINT.oliveD)); }
    P.push(pb(0.8, 0.02, 0.03, 0, 0.74, -0.3, d));
  } else if (cargo === "flat") {
    // empty bed: the harbour crane sets a container on it
  } else {
    P.push(pcyl(0.31, 0.31, 1.12, 0, 0.76, -0.36, PAINT.sandD, 12, "z"), pcyl(0.325, 0.325, 0.05, 0, 0.76, -0.02, od, 12, "z"), pcyl(0.325, 0.325, 0.05, 0, 0.76, -0.7, od, 12, "z"),
      pcyl(0.07, 0.07, 0.07, 0, 1.08, -0.36, d, 8), pb(0.5, 0.1, 1.0, 0, 0.5, -0.36, d), pb(0.012, 0.1, 0.34, -0.312, 0.78, -0.36, PAINT.hazard), pb(0.012, 0.1, 0.34, 0.312, 0.78, -0.36, PAINT.hazard));
  }
  body.add(vcMesh(P));
  body.add(plain([bx(0.6, 0.17, 0.012, 0, 0.72, 0.836), bx(0.012, 0.15, 0.26, -0.353, 0.73, 0.6), bx(0.012, 0.15, 0.26, 0.353, 0.73, 0.6)], glassM));
  lamps(body, [[-0.24, 0.5, 1.152], [0.24, 0.5, 1.152]], [[-0.3, 0.44, -0.995], [0.3, 0.44, -0.995]]);
  const wh = wheelSet([[-0.34, 0.76], [0.34, 0.76], [-0.34, -0.28], [0.34, -0.28], [-0.34, -0.7], [0.34, -0.7]], 0.165, 0.14); g.add(wh.mesh);
  return { root: g, length: 2.2, update(dt, speed) { wh.roll(speed * dt); bob(body, speed, 0.015); } };
}

// 8x8 armoured personnel carrier: angular hull, small turret with an autocannon, stowage, hatches
export function apc(team, { color = PAINT.olive } = {}) {
  const g = new THREE.Group(), body = new THREE.Group(), o = color, d = PAINT.steel, od = PAINT.oliveD; g.add(body);
  const P = [profile([[-0.95, 0.3], [-0.95, 0.66], [-0.82, 0.8], [0.3, 0.8], [0.92, 0.56], [0.95, 0.4], [0.78, 0.26], [-0.8, 0.26]], 0.66, o),
    profile([[-0.9, 0.42], [-0.9, 0.6], [0.5, 0.6], [0.8, 0.5], [0.8, 0.42]], 0.84, od),                                   // sponsons over the wheels
    pb(0.2, 0.03, 0.2, -0.16, 0.815, -0.5, od), pb(0.2, 0.03, 0.2, 0.16, 0.815, -0.5, od), pcyl(0.1, 0.1, 0.03, 0.17, 0.815, 0.12, od, 8),
    pb(0.12, 0.1, 0.4, -0.42, 0.66, -0.4, PAINT.oliveL), pb(0.12, 0.1, 0.3, 0.42, 0.66, -0.5, PAINT.oliveL), pb(0.1, 0.06, 0.5, 0.42, 0.64, 0.05, PAINT.wood),
    pb(0.3, 0.3, 0.02, 0, 0.5, -0.955, od), pbar(V(-0.26, 0.8, -0.8), V(-0.3, 1.5, -0.86), 0.012, d),
    pb(0.012, 0.09, 0.3, -0.422, 0.51, -0.62, team), pb(0.012, 0.09, 0.3, 0.422, 0.51, -0.62, team)];
  body.add(vcMesh(P));
  const tur = new THREE.Group(); tur.position.set(0, 0.8, -0.08); body.add(tur);
  const tg = new THREE.CylinderGeometry(0.2, 0.26, 0.16, 6); tg.translate(0, 0.08, 0);
  tur.add(vcMesh([paint(tg, o), pb(0.1, 0.09, 0.14, 0, 0.09, 0.24, od), pcyl(0.02, 0.02, 0.62, 0, 0.09, 0.6, d, 6, "z"), pcyl(0.03, 0.03, 0.08, 0, 0.09, 0.9, d, 6, "z"),
    pb(0.05, 0.05, 0.09, -0.2, 0.1, 0.1, d), pb(0.05, 0.05, 0.09, 0.2, 0.1, 0.1, d), pcyl(0.07, 0.07, 0.03, -0.06, 0.17, -0.06, od, 8)]));
  lamps(body, [[-0.25, 0.5, 0.935, 0.07], [0.25, 0.5, 0.935, 0.07]], [[-0.27, 0.6, -0.962], [0.27, 0.6, -0.962]]);
  const wh = wheelSet([-0.62, -0.22, 0.22, 0.62].flatMap((z) => [[-0.38, z], [0.38, z]]), 0.17, 0.13); g.add(wh.mesh);
  return { root: g, length: 2.0, update(dt, speed, aimWorld) { wh.roll(speed * dt); bob(body, speed, 0.008);
    if (aimWorld) { const l = g.worldToLocal(aimWorld.clone()), want = Math.atan2(l.x, l.z); let dd = want - tur.rotation.y; dd = Math.atan2(Math.sin(dd), Math.cos(dd)); tur.rotation.y += Math.max(-2 * dt, Math.min(2 * dt, dd)); } } };
}

// main battle tank: sloped hull, track units with skirts and road wheels, rolling treads (scrolling texture),
// a turret that tracks a target and a gun that recoils when it fires
function treadTexture() { const c = document.createElement("canvas"); c.width = 32; c.height = 64; const x = c.getContext("2d");
  x.fillStyle = "#1c1c1c"; x.fillRect(0, 0, 32, 64); x.fillStyle = "#3a3a3a"; for (let i = 0; i < 64; i += 8) x.fillRect(0, i, 32, 4);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(1, 3); t.colorSpace = THREE.SRGBColorSpace; return t; }
export function tank(team, { color = PAINT.olive } = {}) {
  const g = new THREE.Group(), tex = treadTexture(), o = color, d = PAINT.steel, od = PAINT.oliveD;
  const hullG = [profile([[-0.74, 0.24], [-0.74, 0.5], [-0.6, 0.56], [0.28, 0.56], [0.78, 0.38], [0.74, 0.22]], 0.66, o),
    pb(1.12, 0.035, 1.5, 0, 0.385, -0.02, od),                                                         // track guards
    pb(0.03, 0.15, 1.24, -0.56, 0.3, -0.04, o), pb(0.03, 0.15, 1.24, 0.56, 0.3, -0.04, o),             // side skirts
    pb(0.2, 0.1, 0.4, -0.44, 0.45, -0.42, PAINT.oliveL), pb(0.2, 0.1, 0.3, 0.44, 0.45, -0.46, PAINT.oliveL), pb(0.5, 0.12, 0.1, 0, 0.5, -0.76, od),
    pcyl(0.035, 0.035, 0.5, 0.2, 0.6, -0.66, PAINT.wood, 6, "x"), pb(0.56, 0.03, 0.28, 0, 0.575, -0.5, d)];
  for (const sx of [-1, 1]) { for (let i = 0; i < 5; i++) hullG.push(pcyl(0.105, 0.105, 0.2, sx * 0.47, 0.115, -0.56 + i * 0.28, od, 8, "x"));
    hullG.push(pcyl(0.09, 0.09, 0.2, sx * 0.47, 0.2, 0.7, d, 8, "x"), pcyl(0.09, 0.09, 0.2, sx * 0.47, 0.2, -0.72, d, 8, "x")); }
  const hull = vcMesh(hullG); g.add(hull);
  const treadM = new THREE.MeshStandardMaterial({ map: tex, color: 0x9a9a9a, roughness: 0.95, metalness: 0 });
  const treads = plain([-0.47, 0.47].map((x) => bx(0.2, 0.27, 1.52, x, 0.145, -0.02)), treadM); g.add(treads);
  const turret = new THREE.Group(); turret.position.set(0, 0.56, -0.08); g.add(turret);
  const tg = new THREE.CylinderGeometry(0.3, 0.38, 0.22, 8); tg.rotateY(Math.PI / 8); tg.scale(1, 1, 1.22); tg.translate(0, 0.11, 0);
  turret.add(vcMesh([paint(tg, o), pb(0.52, 0.17, 0.3, 0, 0.11, -0.5, o), pb(0.54, 0.07, 0.24, 0, 0.12, -0.5, team), pb(0.26, 0.17, 0.16, 0, 0.11, 0.42, od),
    pcyl(0.11, 0.11, 0.06, -0.13, 0.25, -0.1, od, 8), pcyl(0.08, 0.08, 0.03, 0.14, 0.235, -0.04, od, 8), pb(0.05, 0.06, 0.24, -0.13, 0.33, 0.02, d), pcyl(0.012, 0.012, 0.2, -0.13, 0.34, 0.22, d, 5, "z"),
    pbar(V(0.22, 0.2, -0.52), V(0.25, 0.95, -0.6), 0.012, d), pb(0.07, 0.05, 0.1, -0.3, 0.14, 0.2, d), pb(0.07, 0.05, 0.1, 0.3, 0.14, 0.2, d)]));
  const barrel = vcMesh([pcyl(0.038, 0.045, 0.95, 0, 0, 0.47, od, 8, "z"), pcyl(0.058, 0.058, 0.18, 0, 0, 0.5, od, 8, "z"), pcyl(0.055, 0.055, 0.12, 0, 0, 0.94, d, 8, "z")], { smooth: true });
  barrel.position.set(0, 0.12, 0.48); turret.add(barrel);
  lamps(g, [[-0.26, 0.47, 0.672, 0.07], [0.26, 0.47, 0.672, 0.07]], [[-0.26, 0.44, -0.745], [0.26, 0.44, -0.745]]);
  let recoil = 0;
  return { root: g, length: 1.9, update(dt, speed, aimWorld) {
    tex.offset.y -= speed * dt * 1.6;
    if (aimWorld) { const local = g.worldToLocal(aimWorld.clone()); const want = Math.atan2(local.x, local.z); let dd = want - turret.rotation.y; dd = Math.atan2(Math.sin(dd), Math.cos(dd)); turret.rotation.y += Math.max(-2 * dt, Math.min(2 * dt, dd)); }
    recoil = Math.max(0, recoil - dt * 3); barrel.position.z = 0.48 - recoil * 0.18; hull.position.y = Math.sin(performance.now() / 90) * 0.008 * Math.min(1, speed);
  }, fire() { recoil = 1; return turret.localToWorld(new THREE.Vector3(0, 0.12, 1.5)); } };
}

// any of the above by name, parked or driving
export const VEHICLES = { jeep, "jeep-gun": (t, o) => jeep(t, { ...o, gun: true }), truck, "truck-crates": (t, o) => truck(t, { ...o, cargo: "crates" }), "truck-fuel": (t, o) => truck(t, { ...o, cargo: "fuel" }), apc, tank };
