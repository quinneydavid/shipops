// Original Blender rigs. Wheels and body pivots move independently on the road.
// Characters: loaded once, cloned per unit with their own pivots and mixer; animations cross-fade.
// Movers: velocity with acceleration, braking near the goal and a limited turn rate (no instant snapping).
import * as THREE from "/static/vendor/three.module.min.js";
import { GLTFLoader } from "/static/vendor/three-addons/loaders/GLTFLoader.js";
import { kit } from "/static/js/buildings.js";

const FILES = { robot: "spindle-low.glb", robotPC: "magpie-low.glb", courier: "courier-low.glb" };
const HEIGHT = { soldier: .85, officer: .85, worker: .80, mech: 1.5 };

// glTF splits each rigid component into meshes by material. Combine opaque
// siblings once in the TV templates. Animated pivots and lamps stay independent.
function batchMetal(root, clips) {
  const fixed = [], identity = new THREE.Matrix4(), targets = new Set();
  for (const clip of clips) for (const track of clip.tracks) targets.add(track.name.split(".")[0]);
  root.traverse((parent) => {
    const pieces = parent.children.filter((o) => {
      if (!o.isMesh || o.children.length || o.isSkinnedMesh || targets.has(o.name)) return false;
      const m = o.material;
      if (!m.isMeshStandardMaterial || m.transparent || m.map || m.emissive.getHex() || /^(Cell|Supply).status/.test(m.name)) return false;
      o.updateMatrix();
      return o.matrix.equals(identity) && !o.geometry.attributes.color;
    });
    if (pieces.length > 1) fixed.push([parent,pieces]);
  });
  for (const [parent,pieces] of fixed) {
    const parts = pieces.map((o) => kit.paint(o.geometry.clone(),o.material.color));
    const merged = kit.vcMesh(parts);
    parent.remove(...pieces);
    parent.add(merged);
  }
}

export async function loadModels(low = false) {
  const loader = new GLTFLoader(), out = {};
  const files = { ...FILES, fieldworks: low ? "fieldworks-low.glb" : "fieldworks.glb",
    selection: low ? "selection-low.glb" : "selection.glb",
    motorLift: low ? "motor-lift-low.glb" : "motor-lift.glb",
    relay: low ? "relay-low.glb" : "relay.glb",
    motorPool: low ? "motor-pool-low.glb" : "motor-pool.glb",
    soldier: low ? "guard-low.glb" : "guard-mid.glb",
    officer: low ? "officer-low.glb" : "officer-mid.glb",
    fieldtable: low ? "fieldtable-low.glb" : "fieldtable.glb",
    damage: low ? "damage-low.glb" : "damage.glb",
    floodlight: low ? "floodlight-low.glb" : "floodlight.glb",
    camp: low ? "camp-low.glb" : "camp.glb",
    recovery: low ? "recovery-low.glb" : "recovery.glb",
    interlock: low ? "interlock-low.glb" : "interlock.glb",
    worker: low ? "engineer-low.glb" : "engineer-mid.glb",
    mech: low ? "sentinel-low.glb" : "sentinel-mid.glb",
    helicopter: low ? "helicopter-low.glb" : "helicopter-mid.glb",
    helipad: low ? "helipad-low.glb" : "helipad-mid.glb",
    tank: low ? "tank-low.glb" : "tank-mid.glb",
    apc: low ? "apc-low.glb" : "apc-mid.glb",
    rover: low ? "rover-low.glb" : "rover-mid.glb",
    supply: low ? "supply-low.glb" : "supply-mid.glb",
    carrier: low ? "carrier-low.glb" : "carrier-mid.glb",
    infrastructure: low ? "infrastructure-low.glb" : "infrastructure-mid.glb",
    packager: "packager-low.glb",
    standard: low ? "standard-low.glb" : "standard.glb",
    frame: low ? "frame-low.glb" : "frame-mid.glb",
    bastions: low ? "bastions-low.glb" : "bastions-mid.glb",
    hall: low ? "hall-low.glb" : "hall-mid.glb",
    apron: low ? "apron-low.glb" : "apron.glb", fir: low ? "fir-low.glb" : "fir-mid.glb",
    perimeter: low ? "perimeter-low.glb" : "perimeter-mid.glb",
    watchtower: low ? "watchtower-low.glb" : "watchtower-mid.glb",
    armoury: low ? "armoury-low.glb" : "armoury-mid.glb",
    vault: low ? "vault-low.glb" : "vault-mid.glb",
    ruin: low ? "ruin-low.glb" : "ruin-mid.glb",
    defence: low ? "defence-low.glb" : "defence-mid.glb",
    checkpoint: low ? "checkpoint-low.glb" : "checkpoint-mid.glb",
    blackstart: "blackstart-low.glb",
    battlefield: low ? "battlefield-low.glb" : "battlefield.glb",
    frontline: low ? "frontline-low.glb" : "frontline.glb",
    territory: low ? "territory-low.glb" : "territory.glb",
    quay: low ? "quay-low.glb" : "quay.glb",
    gantry: low ? "gantry-low.glb" : "gantry.glb",
    feeder: low ? "feeder-low.glb" : "feeder.glb",
    container: low ? "container-low.glb" : "container.glb",
    asphalt: "asphalt.glb",
    riprap: low ? "riprap-low.glb" : "riprap.glb",
    streetlight: low ? "streetlight-low.glb" : "streetlight-mid.glb",
    swift: low ? "swift-low.glb" : "swift-mid.glb",
    bridge: low ? "bridge-low.glb" : "bridge.glb",
    barracks: low ? "barracks-low.glb" : "barracks.glb",
    queueYard: low ? "queue-yard-low.glb" : "queue-yard.glb",
    conveyor: low ? "conveyor-low.glb" : "conveyor.glb", recon: low ? "recon-low.glb" : "recon.glb",
    workshop: low ? "workshop-low.glb" : "workshop.glb", bison: "bison-low.glb", exchange: "exchange-low.glb" };
  if (!low) Object.assign(files, { workerHero: "engineer.glb", defenceHero: "defence.glb", blackstartHero: "blackstart.glb", blackstartMid: "blackstart-mid.glb", infrastructureHero: "infrastructure.glb", hallHero: "hall.glb", bastionsHero: "bastions.glb", frameHero: "frame.glb", packagerHero: "packager.glb", bisonMid: "bison-mid.glb", bisonHero: "bison.glb", exchangeMid: "exchange-mid.glb", exchangeHero: "exchange.glb", robotMid: "spindle-mid.glb", robotHero: "spindle.glb", robotPCMid: "magpie-mid.glb", robotPCHero: "magpie.glb", courierMid: "courier-mid.glb", courierHero: "courier.glb" });
  await Promise.all(Object.entries(files).map(async ([k, f]) => {
    try {
      const g = await loader.loadAsync(`/static/models/${f}`);
      if (low && (k.startsWith("robot") || k.startsWith("courier"))) batchMetal(g.scene, g.animations);
      g.scene.traverse(m => { if (m.isMesh) m.castShadow = m.receiveShadow = true; });
      const scale = HEIGHT[k] ? HEIGHT[k] / new THREE.Box3().setFromObject(g.scene).getSize(new THREE.Vector3()).y : 1;
      out[k] = { scene: g.scene, clips: g.animations, scale };
    } catch (e) { console.warn("model failed", f, e); }
  }));
  // Each catalogue costs one load. Split its Blender scene action once so
  // a command post never binds animation tracks from a neighbouring model.
  out.bases = new Map([["Hydro", [out.hall, out.hallHero].filter(Boolean)]]);
  for (const catalogue of [out.bastions, out.bastionsHero]) {
    if (!catalogue) continue;
    for (const root of catalogue.scene.children) {
      const clips = [];
      for (const clip of catalogue.clips) {
        const tracks = clip.tracks.filter(t => t.name === root.name + "Rotor.quaternion");
        if (tracks.length) clips.push(new THREE.AnimationClip(clip.name, clip.duration, tracks));
      }
      const variants = out.bases.get(root.name) || [];
      variants.push({scene:root, clips});
      out.bases.set(root.name, variants);
    }
  }
  return out;
}

export function character(models, kind, team) {
  const m = models[kind]; if (!m) return null;
  const root = new THREE.Group(), drone = kind.startsWith("courier"), machine = drone || kind.startsWith("robot");
  const body = m.scene.clone(true);
  body.scale.setScalar(drone ? .55 : machine ? .46 : m.scale);
  root.add(body);
  if (!machine) {
    body.traverse(o => { if (o.material?.name === "Team") o.material = painted(o.material, team); });
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.16, 0.22, 20), new THREE.MeshBasicMaterial({ color: team, transparent: true, opacity: 0.85, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; root.add(ring);
  }
  const mixer = new THREE.AnimationMixer(body), actions = {};
  for (const c of m.clips) actions[c.name.split("|").pop()] = mixer.clipAction(c);
  // All original rigs use the same eight Blender action names. The event
  // handlers also distinguish a guard aiming from a worker operating a rack.
  Object.assign(actions, { Idle: actions.idle, Run: actions.walk, Walk: actions.walk,
    Shoot: actions.attack, Shoot_Small: actions.attack, Interact: actions.work,
    Idle_Gun: actions.idle, Idle_Gun_Shoot: actions.attack, Idle_Gun_Pointing: actions.carry,
    Death: actions.hit });
  let current = null;
  function play(name, { fade = 0.25, once = false, speed = 1 } = {}) {
    const a = actions[name] || actions[name.replace("_Gun", "")] || actions.Idle; if (!a) return;
    if (a === current) { if (a.timeScale !== speed) a.setEffectiveTimeScale(speed); return a; }
    a.reset(); a.setEffectiveTimeScale(speed); a.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, Infinity); a.clampWhenFinished = once;
    a.fadeIn(fade).play(); if (current) current.fadeOut(fade); current = a; return a;
  }
  play(actions.Idle_Gun ? "Idle_Gun" : "Idle", { fade: 0 });
  return { root, mixer, play, actions, kind, get current() { return current; }, muzzle: body.getObjectByName("Muzzle") };
}

// steering mover: accelerates, turns at a limited rate, brakes before the goal
export class Mover {
  constructor(obj, { maxSpeed = 2, accel = 2.5, turn = 3.5, brake = 1.2 } = {}) { Object.assign(this, { obj, maxSpeed, accel, turn, brake }); this.v = 0; }
  step(goal, dt, reverse = false, tolerance = .06, align = false) {
    const p = this.obj.position, dx = goal.x - p.x, dz = goal.z - p.z, dist = Math.hypot(dx, dz);
    if (dist < tolerance) { this.v = Math.max(0, this.v - this.accel * 2 * dt); return true; }
    // In reverse steer the tail toward the goal. Keep v as a speed so
    // acceleration and braking limits apply in both directions.
    const want = reverse ? Math.atan2(-dx, -dz) : Math.atan2(dx, dz);
    let diff = want - this.obj.rotation.y;
    diff = Math.atan2(Math.sin(diff), Math.cos(diff));
    this.obj.rotation.y += Math.max(-this.turn * dt, Math.min(this.turn * dt, diff));
    // Do not cut the corner into the crew stations. Align inside the
    // service aisle before accelerating along a narrow parking row.
    const alignment = Math.cos(diff);
    const target = align && alignment < .98 ? 0 : Math.min(this.maxSpeed, dist / this.brake) * Math.max(0.2, alignment);
    this.v += Math.max(-this.accel * dt, Math.min(this.accel * dt, target - this.v));
    const distance = (reverse ? -this.v : this.v) * dt;
    p.x += Math.sin(this.obj.rotation.y) * distance; p.z += Math.cos(this.obj.rotation.y) * distance;
    return false;
  }
}

// --- military vehicles ---------------------------------------------------------------------------------------------
// All vehicles face +Z. Owner accents, lenses and paint share materials.
export const PAINT = { olive: 0x566238, oliveD: 0x434d2c, oliveL: 0x66724a, sand: 0xa8996c, sandD: 0x8a7d58, grey: 0x6d7378, greyD: 0x4a4f54, canvas: 0x6e6a48, canvasL: 0x857f5a,
  steel: 0x2e3236, rubber: 0x18191a, wood: 0x8a6e48, crate: 0x5d6b3c, hazard: 0xd2a41c };
// lamps of every vehicle share two materials: life.js turns them up at night and in rain
export const vehicleLights = { head: new THREE.MeshStandardMaterial({ color: 0xcfcfc8, emissive: 0xfff2c8, emissiveIntensity: 0.15 }),
  tail: new THREE.MeshStandardMaterial({ color: 0x3a0806, emissive: 0xff2a1a, emissiveIntensity: 0.3 }) };
// parked vehicles: lamps off (dull lens, no glow)
export const vehicleLightsOff = { head: new THREE.MeshStandardMaterial({ color: 0x8a8a84, roughness: 0.35, metalness: 0.3 }),
  tail: new THREE.MeshStandardMaterial({ color: 0x3a0f0c, roughness: 0.4 }) };
export function lightsOff(root) { root.traverse((m) => { if (m.material === vehicleLights.head) m.material = vehicleLightsOff.head; else if (m.material === vehicleLights.tail) m.material = vehicleLightsOff.tail; }); }
const bob = (body, speed, k = 0.012) => { body.position.y = Math.sin(performance.now() / 110) * k * Math.min(1, speed); body.rotation.x = -Math.min(0.04, speed * 0.008); };

// The road, parking and harbour rigs share geometry. Cache just the two
// painted materials per colour. The head and tail lenses use the weather circuit.
const paintCache = new WeakMap();
export function painted(material, color) {
  let variants = paintCache.get(material);
  if (!variants) paintCache.set(material, variants = new Map());
  if (!variants.has(color)) {
    const finish = material.clone();
    finish.color.set(color);
    variants.set(color, finish);
  }
  return variants.get(color);
}

// The contact moves off centre on a slope. Probe the lower tyre arc
// up to 30 degrees either side of vertical, refining only the uphill side.
function tyreSupport(road, x, z, dx, dz, r) {
  const mid = road(x,z), ax = dx*r*.5, az = dz*r*.5;
  const fore = road(x+ax,z+az), aft = road(x-ax,z-az);
  if (mid >= fore && mid >= aft) return mid + r;
  const sign = fore > aft ? 1 : -1;
  return Math.max(mid + r, Math.max(fore,aft) + r*Math.sqrt(.75),
    road(x+sign*ax*.5,z+sign*az*.5) + r*Math.sqrt(1 - .25*.25));
}

// The Mule's wheel pivots are siblings of Body. Keep the steering root level
// for routes and pitch the cab, bed and attached load together around it.
function carrierSuspension(root, body, wheels, scale) {
  const hubs = wheels.map(({position}) => ({position, y:position.y, z:position.z}));
  const front = Math.max(...hubs.map(h => h.z)), rear = Math.min(...hubs.map(h => h.z));
  let active = false;
  return function settle(road) {
    if (!road) {
      if (!active) return;
      for (let i = 0; i < hubs.length; i++) {
        const {position, y, z} = hubs[i];
        position.y = y;
        position.z = z;
      }
      active = false;
      return;
    }
    active = true;
    const p = root.position, s = scale * root.scale.x;
    const dx = Math.sin(root.rotation.y), dz = Math.cos(root.rotation.y);
    const nose = road(p.x + dx*front*s, p.z + dz*front*s);
    const tail = road(p.x + dx*rear*s, p.z + dz*rear*s);
    const pitch = Math.atan2(tail - nose, (front - rear)*s);
    const sin = Math.sin(pitch), cos = Math.cos(pitch);
    let min = Infinity, max = -Infinity;
    for (let i = 0; i < hubs.length; i++) {
      const {position, y, z:restZ} = hubs[i];
      position.z = restZ*cos + y*sin;
      const x = p.x + (dx*position.z + dz*position.x)*s;
      const z = p.z + (dz*position.z - dx*position.x)*s;
      // The hub height at rest is the tyre radius in the Blender rig.
      position.y = (tyreSupport(road, x, z, dx, dz, y*s) - p.y)/s;
      const travel = position.y - (y*cos - restZ*sin);
      min = Math.min(min, travel);
      max = Math.max(max, travel);
    }
    // Balance the suspension travel across the axles at a change of grade.
    body.position.y += (min + max)/2;
    body.rotation.x += pitch;
  };
}

function transport(model, team, color, scale, length, radius, cargo, gun) {
  const root = new THREE.Group();
  const chassis = model.scene.clone(true);
  root.add(chassis);
  chassis.scale.setScalar(scale);
  const wheels = [], body = chassis.getObjectByName("Body");
  chassis.traverse(part => {
    if (/^Wheel(?:[FMR][LR]|[LR]\d+)$/.test(part.name)) wheels.push(part);
    if (part.name === "Gun" && gun !== undefined) part.visible = gun;
    if (["Canvas","Crates","Fuel"].includes(part.name)) {
      part.visible = part.name.toLowerCase() === cargo;
      part.scale.setScalar(1);
    }
    const m = part.material;
    switch (m?.name) {
      case "RoverPaint": case "Hull": part.material = painted(m, color); break;
      case "RoverTeam": case "Team": part.material = painted(m, team); break;
      case "RoverHead": case "Headlamp": part.material = vehicleLights.head; break;
      case "RoverTail": case "Taillamp": part.material = vehicleLights.tail; break;
    }
  });
  // Keep the cargo in map units while inheriting the suspension of the moving flatbed.
  const bed = cargo === "flat" ? new THREE.Group() : null;
  if (bed) {
    bed.name = "Flatbed";
    bed.position.set(0, .455 / scale, -.36 / scale);
    bed.scale.setScalar(1 / scale);
    body.add(bed);
  }
  const turret = chassis.getObjectByName("Turret");
  const muzzle = chassis.getObjectByName("Muzzle"), aim = new THREE.Vector3();
  const barrel = turret?.getObjectByName("Gun"), rest = barrel?.position.z;
  let recoil = 0;
  const settle = cargo ? carrierSuspension(root, body, wheels, scale) : null;
  return { root, bed, length, update(dt, speed, target, road) {
    const angle = speed * dt / (radius * root.scale.x);
    for (let i = 0; i < wheels.length; i++) wheels[i].rotation.x += angle;
    bob(body, speed, .012 / scale);
    if (settle) settle(road);
    if (turret && target) {
      root.worldToLocal(aim.copy(target));
      const delta = Math.atan2(aim.x, aim.z) - turret.rotation.y;
      turret.rotation.y += THREE.MathUtils.clamp(Math.atan2(Math.sin(delta), Math.cos(delta)), -dt*2, dt*2);
    }
    if (barrel) {
      recoil = Math.max(0, recoil - dt * 3);
      barrel.position.z = rest - recoil * .18;
    }
  }, fire() {
    recoil = 1;
    return muzzle.getWorldPosition(new THREE.Vector3());
  }};
}

export function jeep(team, { models, gun = false, color = PAINT.olive }) {
  return transport(models.rover, team, color, 1, 1.35, .15, null, gun);
}

export function truck(team, { models, cargo = "canvas", color = PAINT.olive }) {
  return transport(models.carrier, team, color, .30, 2.2, .165, cargo, false);
}

export function apc(team, { models, color = PAINT.olive }) {
  return transport(models.apc, team, color, 1, 2, .17);
}

export function tank(team, { models, color = PAINT.olive }) {
  return transport(models.tank, team, color, 1, 1.9, .105);
}

// any of the above by name, parked or driving
export const VEHICLES = { jeep, "jeep-gun": (t, o) => jeep(t, { ...o, gun: true }), truck, "truck-crates": (t, o) => truck(t, { ...o, cargo: "crates" }), "truck-fuel": (t, o) => truck(t, { ...o, cargo: "fuel" }), apc, tank };
