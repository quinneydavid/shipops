// A positive token delta dispatches a trip. Coalesce further readings while the hauler is on the road.
import * as THREE from "/static/vendor/three.module.min.js";
import { baseOffline } from "/static/js/operations.js";
import { probeDeadline } from "/static/js/fielddesk.js";
import { SupplyHold, pickupBlocked } from "/static/js/supply.js";
import { roadMask, LIFT_MASK, TRACK_JUNCTION_X, TRACK_CLEAR_Z } from "/static/js/world.js";
import { Mover, PAINT } from "/static/js/models.js";

const trackStop = new THREE.Vector3(TRACK_JUNCTION_X, 0, TRACK_CLEAR_Z);
const loadMats = new Map();   // one glowing-load material per resource colour
const loadMat = (glow) => loadMats.get(glow) || loadMats.set(glow, new THREE.MeshStandardMaterial({ color: new THREE.Color(glow).multiplyScalar(0.7), emissive: glow, emissiveIntensity: 0.4, roughness: 0.3, flatShading: true })).get(glow);

// Both GLBs are in metres. Only the outer transform converts metres to map units.
const SCALE = 0.29, FRAME_RATE = 24, LAST = 239;
const fieldOf = (p) => p.provider === "local" ? "local" : "claude";
const clamp = (k) => Math.min(1, Math.max(0, k));
const smooth = (k) => { k = clamp(k); return k * k * (3 - 2 * k); };

function levels(container, models, key, make) {
  let current;
  const far = make(models[key]);
  const mid = models[key + "Mid"] ? make(models[key + "Mid"]) : far;
  const near = models[key + "Hero"] ? make(models[key + "Hero"]) : mid;
  for (const v of new Set([near, mid, far])) {
    v.root.visible = false;
    container.add(v.root);
  }
  return (zoom) => {
    const v = zoom <= 10 ? near : zoom <= 21 ? mid : far;
    if (current !== v) {
      if (current) current.root.visible = false;
      current = v; v.root.visible = true;
    }
    return v;
  };
}

function tintCells(root, glow) {
  root.traverse((m) => { if (m.isMesh && /^Cell.status/.test(m.material.name)) m.material = loadMat(glow); });
}

// Dimensions in tools/blender/bison.py. Pitch the belts about their
// contact patches, leaving the steering and lift transforms untouched.
const AXLE = 1.61, ROLLER = .84, HUB = .66, TIP = 5.03;
function bogie(root, name) {
  const track = root.getObjectByName(name);
  const rollers = track.children.filter(o => o.userData.rollerRadius);
  let belt;
  track.traverse(o => { if (o.userData.shoePitch) belt = o; });
  return {track, rollers, belt, side:track.position.x*SCALE, axle:track.position.z, angle:0, height:0};
}

// The inner belt covers less ground on a bend. Keep distance on the rig
// so switching detail levels during a stop preserves every hub's angle.
function roll(b, distance, turn) {
  const travel = (distance - b.side * turn) / SCALE;
  for (let i=0; i<b.rollers.length; i++) {
    const hub = b.rollers[i];
    hub.rotation.x = travel / hub.userData.rollerRadius;
  }
  if (!b.belt) return;
  const links = travel / b.belt.userData.shoePitch;
  const phase = 2 * (links - Math.floor(links));
  const weights = b.belt.morphTargetInfluences;
  const keys = b.belt.morphTargetDictionary;
  weights[keys.HalfPitch] = 1 - Math.abs(phase - 1);
  weights[keys.FullPitch] = Math.max(0, phase - 1);
}

function rock(b, pitch, drop) {
  const angle = b.angle - pitch;
  b.track.rotation.x = angle;
  b.track.position.y = HUB*Math.cos(angle) - drop*Math.cos(pitch);
  b.track.position.z = b.axle + HUB*Math.sin(angle) + drop*Math.sin(pitch);
}

export function bisonModel(models, glow) {
  const g = new THREE.Group(), body = new THREE.Group();
  g.add(body); body.scale.setScalar(SCALE);
  // Share each circuit across the three detail levels of one truck.
  // Another exchange can be moving normally during this truck's recall.
  const lamps = {};
  const steady = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  const level = levels(body, models, "bison", (template) => {
    const root = template.scene.clone(true), cargo = root.getObjectByName("Cargo");
    tintCells(cargo, glow);
    root.traverse(o => {
      const circuit = /^(Stop|Hazard|Reverse)[ _]lamp/.exec(o.material?.name)?.[1];
      if (!circuit) return;
      lamps[circuit] ??= o.material.clone();
      o.material = lamps[circuit];
    });
    return { root, cargo, fork: root.getObjectByName("Carriage"),
      lf:bogie(root,"Left_front"), rf:bogie(root,"Right_front"),
      lr:bogie(root,"Left_rear"), rr:bogie(root,"Right_rear") };
  });

  let dx, dz;
  function road(world, distance, side = 0) {
    return world.heightAt(g.position.x + dx*distance + dz*side, g.position.z + dz*distance - dx*side);
  }
  function support(world, b, width) {
    const mid = b.axle*width, span = ROLLER*width;
    const a = road(world,mid+span,b.side), z = road(world,mid-span,b.side);
    b.angle = Math.atan2(z-a,2*span);
    // Bridge a dip on the two end rollers. Rest on the middle at a crest.
    b.height = Math.max((a+z)/2,road(world,mid,b.side));
  }
  function suspension(world, v) {
    const {lf,rf,lr,rr} = v;
    let pitch = 0, rise = 0, clearance = 0, front = 0, rear = 0;
    if (world) {
      dx = Math.sin(g.rotation.y);
      dz = Math.cos(g.rotation.y);
      const half = AXLE*SCALE;
      const slope = Math.atan2(road(world,-half)-road(world,half),2*half);
      // Project the wheelbase onto the grade. Each belt has its own
      // bearings where the ramp meets the sloping bridge approach.
      const width = Math.cos(slope)*SCALE;
      support(world,lf,width); support(world,rf,width);
      support(world,lr,width); support(world,rr,width);
      front = Math.max(lf.height,rf.height);
      rear = Math.max(lr.height,rr.height);
      pitch = Math.atan2(rear-front,2*AXLE*width);
      rise = (front+rear)/2 - g.position.y;
      // The forks reach the foot of the ramp before the front tracks.
      const sin = Math.sin(pitch), cos = Math.cos(pitch);
      const tip = (TIP*cos + HUB*sin)*SCALE;
      const bottom = g.position.y + rise + (HUB*cos - TIP*sin)*SCALE;
      const ground = Math.max(road(world,tip,.81*SCALE),road(world,tip,-.81*SCALE));
      clearance = Math.max(0,(ground+.04-bottom)/(SCALE*cos));
    } else {
      lf.height = rf.height = lr.height = rr.height = 0;
      lf.angle = rf.angle = lr.angle = rr.angle = 0;
    }
    body.rotation.x = pitch;
    body.position.y = rise;
    rock(lf,pitch,(front-lf.height)/SCALE); rock(rf,pitch,(front-rf.height)/SCALE);
    rock(lr,pitch,(rear-lr.height)/SCALE); rock(rr,pitch,(rear-rr.height)/SCALE);
    return clearance;
  }
  function signals(t, braking, warning, reversing) {
    if (lamps.Stop) lamps.Stop.emissiveIntensity = braking ? 5 : .14;
    if (lamps.Hazard) lamps.Hazard.emissiveIntensity = !warning ? .02 :
      steady ? 1.8 : 1.15 - 1.05 * Math.cos(t * 2 * Math.PI);
    if (lamps.Reverse) lamps.Reverse.emissiveIntensity = reversing ? 8 : .02;
  }
  let distance = 0, turn = 0;
  function drive(dx, dy, dz, yaw) {
    // Measure displacement after steering. Dock slides and recalls count,
    // but a vertical lift stroke or a new assignment at another gate cannot.
    if (dx || dz) {
      const forward = dx*Math.sin(g.rotation.y) + dz*Math.cos(g.rotation.y);
      distance += Math.sign(forward) * Math.hypot(forward, dy);
    }
    // Alignment can normalize the heading by a full turn at the dock.
    turn += Math.abs(yaw) > Math.PI ? Math.atan2(Math.sin(yaw), Math.cos(yaw)) : yaw;
  }
  function pose(zoom, lift, load, world = null) {
    const v = level(zoom);
    if (v.distance !== distance || v.turn !== turn) {
      roll(v.lf, distance, turn); roll(v.rf, distance, turn);
      roll(v.lr, distance, turn); roll(v.rr, distance, turn);
      v.distance = distance; v.turn = turn;
    }
    v.fork.position.y = lift + suspension(world,v);
    v.cargo.visible = load > 0;
    v.cargo.position.y = -.96 * (1 - load);
  }
  signals(0, false, false, false);
  pose(30, 0, 0);
  return { g, body, pose, drive, signals, dispose() { for (const lamp of Object.values(lamps)) lamp.dispose(); } };
}

// Per-project readings never sum across subscriptions. With no single account to
// display, the strip stays dark until the loading bay is serving a specific truck.
export function remaining(p) {
  if (p?.rate_limited || p?.pressure === "empty") return 0;
  if (!p?.quota) return null;
  let peak = -Infinity;
  for (const key in p.quota) {
    if (Object.hasOwn(p.quota, key)) peak = Math.max(peak, p.quota[key].used_percentage);
  }
  return peak === -Infinity ? null : clamp(1 - peak / 100);
}

function exchange(scene, world, models, key) {
  const glow = key === "local" ? 0x4da6e8 : 0xf2a93b;
  const g = new THREE.Group(), center = world.fields[key];
  const out = new THREE.Vector3(-27 - center.x, 0, 16.5 - center.z).normalize();
  g.position.set(center.x, world.heightAt(center.x, center.z), center.z);
  g.scale.setScalar(SCALE); g.rotation.y = Math.atan2(out.x, out.z);
  const approach = g.position.clone().addScaledVector(out, 12.8 * SCALE);
  const dock = g.position.clone().addScaledVector(out, 7.62 * SCALE);
  const level = models.exchange && levels(g, models, "exchange", (template) => {
    const root = template.scene.clone(true), mixer = new THREE.AnimationMixer(root);
    const pack = root.getObjectByName("Cartridge"), meter = root.getObjectByName("Capacity");
    const fans = [];
    root.traverse((o) => { if (/^Fan[_ ]\d+$/.test(o.name)) fans.push(o); });
    tintCells(root, glow);
    const actions = template.clips.map((clip) => {
      const action = mixer.clipAction(clip).setLoop(THREE.LoopOnce, 1);
      action.clampWhenFinished = true;
      return action.play();
    });
    return { root, mixer, pack, meter, fans, actions, time: -1 };
  });
  if (!level) {
    for (const x of [-3.3, 3.3]) {
      const rack = new THREE.Mesh(new THREE.BoxGeometry(2.4, 3, 5), new THREE.MeshStandardMaterial({ color: PAINT.olive }));
      rack.position.set(x, 1.5, 0); g.add(rack);
    }
  }
  scene.add(g);
  const bay = { key, g, glow, dock, approach, yaw: g.rotation.y + Math.PI, holder: null, queue: [], frame: 0,
    account: null, project: null, amount: null, angle: 0, loading: false, moving: false };
  bay.read = () => {
    // A replacement account cannot take credit for a retracting loader.
    bay.project = bay.holder ? (bay.holder.retiring ? null : bay.holder.p) : bay.account;
    bay.amount = remaining(bay.project);
    g.userData.project = bay.project?.name;
  };
  bay.draw = (zoom, dt) => {
    if (!level) return;
    const v = level(zoom);
    if (bay.frame !== v.time) {
      v.time = bay.frame;
      // Sampling explicitly also permits reversing the empty trolley after a handoff.
      for (let i = 0; i < v.actions.length; i++) v.actions[i].paused = false;
      v.mixer.setTime((1 + Math.min(LAST - .001, v.time)) / FRAME_RATE);
    }
    v.pack.visible = bay.loading;
    v.meter.visible = bay.amount > 0;
    v.meter.scale.x = bay.amount || 0;
    if (bay.moving) bay.angle += dt * 4;
    for (let i = 0; i < v.fans.length; i++) v.fans[i].rotation.y = bay.angle;
  };
  bay.draw(30, 0);
  return bay;
}

// The two carriages work opposite sides of a single exchange cycle. The
// extractor has no independent clock or counter and never draws from local GPUs.
function blackstart(scene, models, bay) {
  const g = new THREE.Group();
  g.name = "Blackstart";
  g.position.set(-40.6, -.15, 21.5);
  g.scale.setScalar(.34);
  scene.add(g);
  const level = models.blackstart && levels(g, models, "blackstart", template => {
    const root = template.scene.clone(true), fans = [], lamps = new Set();
    root.traverse(o => {
      if (o.name.startsWith("Impeller_") && !o.isMesh) fans.push(o);
      if (o.material?.emissive?.getHex()) lamps.add(o.material);
    });
    const head = root.getObjectByName("RecoveryHead");
    return {root, fans, head, rest:head?.position.y, lamps: Array.from(lamps),
      sled:root.getObjectByName("Sled"), board:root.getObjectByName("RecoveredBoard")};
  });
  function draw(zoom) {
    if (!level) return;
    const v = level(zoom);
    const active = bay.holder?.leg === "harvest" && !bay.holder.paused;
    const ratio = bay.holder?.leg === "harvest" || bay.holder?.leg === "cancel" ? bay.frame / LAST : 0;
    v.sled.position.x = 3.6 + 11.7 * (smooth(ratio / .48) - smooth((ratio - .56) / .44));
    // Check the receiving tray while the sled is away. Sample the rail
    // clock directly so pause, reversal and detail changes keep the pose.
    if (v.head) v.head.position.y = v.rest - .83 * (smooth((ratio-.16)/.25) - smooth((ratio-.62)/.24));
    v.board.visible = ratio >= .5 && ratio < .97;
    for (let i = 0; i < v.fans.length; i++) v.fans[i].rotation.y = bay.angle;
    for (let i = 0; i < v.lamps.length; i++) v.lamps[i].emissiveIntensity = active ? 1.65 : 0;
    g.userData.project = bay.project?.name;
  }
  draw(31);
  return {g, draw};
}

// Each compound stores its haulers below the gate apron. The hatch is flush
// with the road so the idle motor pool occupies no project or convoy space.
export function motorLift(scene, world, gate, model) {
  const home = gate.clone();
  home.y = world.heightAt(home.x, home.z);
  // Clone the signal once per compound. Sharing a material would light
  // every portal when just one lift starts moving.
  const apron = model?.scene.clone(true);
  let signal;
  if (apron) {
    apron.position.copy(home);
    apron.traverse(o => {
      o.castShadow = false;
      if (o.material?.name === "LiftSignal") o.material = signal ??= o.material.clone();
    });
    scene.add(apron);
  }
  const shutter = apron?.getObjectByName("Shutter") || new THREE.Group();
  function moving(active) {
    if (signal) {
      signal.emissive.setHex(active ? 0xff770f : 0x38ff93);
      signal.emissiveIntensity = active ? 3 : 1.8;
    }
  }
  moving(false);
  return {home, shutter, moving, routes:new Map()};
}

// Bridge and junction points set the road height, but a through truck
// should not brake at each one. Keep the gate, turn and docking points.
function throughRoute(path, zone) {
  // The lab turns immediately at the bottom of the ramp. Centre the
  // Bison on the 0.8-wide turning apron before it swings its rear belt
  // across the kerb (tools/blender/asphalt.py).
  if (zone === "lab") {
    const foot = path.find(p => p.x === 14 && Math.abs(p.z-5.6)<.001);
    if (foot) foot.z = 5.2;
  }
  return path.filter((p,i) => !i || i === path.length-1 ||
    p.z !== path[i-1].z || p.z !== path[i+1].z);
}

export function createHarvesters(scene, world, { models, crossing, getZoom = () => 17 }) {
  const trips = new Map();
  const lifts = new Map();
  for (const gate of Object.values(world.gates)) lifts.set(gate, motorLift(scene, world, gate, models.motorLift));
  const bays = { claude: exchange(scene, world, models, "claude"), local: exchange(scene, world, models, "local") };
  const plant = blackstart(scene, models, bays.claude);
  const picks = [bays.claude.g, bays.local.g, plant.g];
  const fixedPicks = picks.length;
  const accounts = [bays.claude, bays.local];
  const spent = new Map();
  // Both exchanges share a single dirt track. Reserve it through each road
  // leg, freeing it while the dock works so the other exchange can still load.
  let focus = null, road = null, occupied = 0, waiting = 0;
  function returnWaiting() {
    return bays.claude.holder?.awaitingRoad || bays.local.holder?.awaitingRoad;
  }
  // A bay is reserved until the return leg takes the shared road. The
  // road then stays reserved until the truck is below the lift. Thus each
  // exchange needs just one rig, regardless of how many projects spend.
  function request(p, node) {
    const bay = bays[fieldOf(p)];
    if (!bay.rig) {
      const m = bisonModel(models, bay.glow);
      m.g.visible = false;
      const mover = new Mover(m.g, {maxSpeed:1.5, accel:1.1, turn:2, brake:.8});
      bay.rig = {m, mover, trip:null, users:0};
      picks.push(m.g); scene.add(m.g);
    }
    bay.rig.users++;
    const h = {p, bay, m:null, mover:null, recall:false, awaitingRoad:false, atCrossing:false, leg:"idle", hold:0, pending:false,
      pendingUntil:Infinity, elapsed:0, cargo:0, stow:false, lift:0, blocked:false, i:0,
      // Read the current reservations without calling canDepart, which
      // closes junctions. A recalled rig stays in use after freeing its bay.
      get dispatchWait() {
        // An earlier order may be resetting. Each queued base has its
        // own lift and route, even when another pickup is first in line.
        if (this.leg !== "queued") return null;
        if (this.bay.rig?.trip) return "Bison in use";
        if (returnWaiting()) return "Return has priority";
        const traffic = occupied & this.junctions;
        if (traffic & LIFT_MASK) return "Lift occupied";
        if (road) return "Shared road busy";
        if (traffic) return "Junction occupied";
        return null;
      },
      get resetting() { return !!this.node?.crew?.resetting && (this.leg === "queued" || pickingUp(this)); },
      get paused() { return this.blocked || this.resetting; }};
    bindGate(h, node);
    trips.set(p.name, h);
    return h;
  }
  function bindGate(h, node) {
    const bay = h.bay;
    const {home, shutter, moving, routes} = lifts.get(world.gates[node.zone] || world.gates.core);
    // The waypoints are fixed. Each trip advances its own index.
    if (!routes.has(bay)) {
      const outbound = world.route(home, bay.approach);
      const path = throughRoute(outbound, node.zone);
      const back = throughRoute(world.route(bay.approach, home), node.zone);
      const exit = path.find(point => Math.hypot(point.x-home.x, point.z-home.z) > .1) || bay.approach;
      routes.set(bay, {path, back, junctions:roadMask(outbound, node.zone), yaw:Math.atan2(exit.x-home.x, exit.z-home.z)});
    }
    Object.assign(h, routes.get(bay), {node, zone:node.zone, home, shutter, moving, origin:home.clone(),
      supply:node.crew?.supply ?? h.supply ?? new SupplyHold()});
  }
  function assign(h) {
    const rig = h.bay.rig;
    rig.trip = h;
    h.m = rig.m;
    h.mover = rig.mover;
    h.mover.v = 0;
    h.m.g.userData.project = h.p.name;
  }
  function park(h) {
    h.m.g.visible = false;
    h.m.g.userData.project = null;
    h.bay.rig.trip = null;
    h.cargo = 0;
    h.stow = false;
    h.m = h.mover = null;
  }
  function release(h) {
    const b = h.bay;
    if (b.holder === h) {
      b.holder = null; b.frame = 0; b.loading = b.moving = false; b.read();
      if (focus === b) focus = null;
    }
  }
  function retire(h) {
    release(h);
    if (road === h) { road = null; h.shutter.scale.z = 1; h.moving(false); }
    const i = h.bay.queue.indexOf(h);
    if (i >= 0) h.bay.queue.splice(i, 1);
    if (h.m) park(h);
    if (!h.retiring) trips.delete(h.p.name);
    const rig = h.bay.rig;
    if (--rig.users === 0) {
      scene.remove(rig.m.g);
      rig.m.dispose();
      picks.splice(picks.indexOf(rig.m.g), 1);
      h.bay.rig = null;
    }
  }
  function pickingUp(h) {
    return h.leg === "raise" || h.leg === "out" || h.leg === "align" || h.leg === "harvest";
  }
  function cancelPickup(h) {
    h.atCrossing = false;
    h.hold = h.mover.v = 0;
    if (h.leg === "raise" || h.leg === "out") {
      // Keep the rig and lift reserved until the shutter closes. Reverse
      // from the current height or back down the completed road waypoints.
      release(h);
      h.recall = true;
      if (h.leg === "raise") {
        h.leg = "lower";
        h.elapsed = 2 - h.elapsed;
      } else h.leg = "back";
    } else {
      // Keep the bay until the loader has retracted.
      h.leg = "cancel";
    }
  }
  function cancelDelivery(h) {
    if (h.leg !== "unload" && !h.cargo) return;
    // Keep the cartridge on the truck until it is below the shutter.
    // A restart cannot redirect the same load back into the silo.
    h.stow = true;
    if (h.leg === "unload") h.leg = "secure";
  }
  // Drop the order immediately. A visible rig still owns its physical
  // route and lift until it has backed out and parked below the shutter.
  function withdraw(h) {
    if (!h.m || (h.leg === "raise" && !h.m.g.visible)) return retire(h);
    trips.delete(h.p.name);
    h.retiring = h.blocked = true;
    h.node = null;
    h.pending = false;
    h.m.g.userData.project = null;
    if (pickingUp(h)) cancelPickup(h);
    else cancelDelivery(h);
  }
  // Both bays draw from the same sequence. A refresh keeps its place,
  // but a follow-up joins the line only once its rig is back below the lift.
  let lastTicket = 0;
  function enqueue(h) {
    if (h.leg !== "idle" || h.blocked || !h.pending) return;
    h.ticket = ++lastTicket;
    h.leg = "queued"; h.bay.queue.push(h);
  }
  // Let vehicles already on the route finish. Close those junctions to
  // new departures while we wait, so a stream of deliveries cannot starve a trip.
  function canDepart(h) {
    if (road) return false;
    if (!(occupied & h.junctions)) return true;
    // A local column must let departing flatbeds clear its parking row
    // before it can reverse. Queue for the lift alone until it is clear,
    // then close the outside junctions to new traffic as usual.
    waiting |= (occupied & h.junctions & LIFT_MASK) || h.junctions;
    return false;
  }
  function returnFromBay(h) {
    h.awaitingRoad = !canDepart(h);
    if (h.awaitingRoad) return;
    road = h;
    release(h);
    h.leg = "back";
    h.i = 0;
  }
  function readyPickup(b) {
    if (b.holder) return null;
    // Keep the order and its original expiry through a breaker reset.
    // The next ready project can use this bay without reserving two rigs.
    for (let i = 0; i < b.queue.length; i++) {
      if (!b.queue[i].resetting) return b.queue[i];
    }
    return null;
  }
  function dispatch(h) {
    if (!h || !canDepart(h)) return;
    const b = h.bay, slot = b.queue.indexOf(h);
    b.queue.copyWithin(slot, slot+1);
    b.queue.pop();
    assign(h);
    road = b.holder = h; b.read(); h.pending = false; h.leg = "raise"; h.i = h.elapsed = 0;
    h.m.g.rotation.y = h.yaw;
    h.m.g.position.copy(h.home);
    // Centre the asymmetric Bison above the lift, including its forward forks.
    h.m.g.translateZ(-.18);
    h.origin.copy(h.m.g.position);
  }
  function sync(projects, nodes, events = []) {
    const now = Date.now() / 1000;
    let nextExpiry = Infinity;
    spent.clear();
    for (const event of events) if (event.type === "harvest" && event.amount > 0) spent.set(event.project, event);
    for (const h of trips.values()) if (!nodes.has(h.p.name)) withdraw(h);
    for (const p of projects) {
      const node = nodes.get(p.name);
      if (!node) continue;
      let h = trips.get(p.name);
      const blocked = pickupBlocked(p);
      if (h && (p.provider !== h.p.provider || p.harness !== h.p.harness)) {
        // A different source cannot inherit any order, even at the same bay.
        if (h.node === node && h.leg === "unload") node.site?.cancelDelivery?.();
        withdraw(h);
        h = null;
      } else if (h && h.node !== node) {
        // Keep queued work in place. A dispatched Bison must return to
        // its original lift. Only an unserved follow-up moves with the base.
        if (!h.m) bindGate(h, node);
        else {
          const deadline = h.pending ? h.pendingUntil : 0;
          withdraw(h);
          h = null;
          if (!blocked && now < deadline) {
            h = request(p, node);
            h.pending = true;
            h.pendingUntil = deadline;
          }
        }
      }
      if (!h && !blocked && spent.has(p.name)) h = request(p, node);
      if (!h) continue;
      h.p = p;
      // The scene has already evaluated the crew's hold for this poll.
      // Standalone exchanges without crews track the same checks locally.
      if (!h.node.crew?.supply) h.supply.update(p, spent.has(p.name));
      h.blocked = blocked || h.supply.held;
      // A restart between rendered frames must not revive a cancelled order.
      if (baseOffline(p)) {
        if (pickingUp(h)) cancelPickup(h);
        else cancelDelivery(h);
      }
      // A fresh board alone cannot extend a queued pickup or a follow-up.
      // Once dispatched, the active truck can complete its measured trip.
      const event = spent.get(p.name);
      if (event) {
        h.pending = true;
        h.pendingUntil = probeDeadline(event.probe_at ?? p.probe_at);
      }
      if (h.blocked || now >= h.pendingUntil) {
        h.pending = false;
        if (h.leg === "queued") {
          const slot = h.bay.queue.indexOf(h);
          if (slot >= 0) h.bay.queue.splice(slot, 1);
          h.leg = "idle";
        }
      }
      if (h.pending) nextExpiry = Math.min(nextExpiry, h.pendingUntil);
      enqueue(h);
    }
    for (const b of accounts) {
      b.account = null;
      for (const p of projects) {
        if (fieldOf(p) !== b.key || remaining(p) === null) continue;
        if (b.account) { b.account = null; break; }
        b.account = p;
      }
      b.read();
    }
    return nextExpiry;
  }

  function step(h, dt, cleared) {
    const b = h.bay, m = h.m, pos = m.g.position;
    h.atCrossing = false;
    // A brief supply gap freezes the entire pickup, including the lift.
    // Never interrupt a return or discard a cartridge already on board.
    if (h.paused && pickingUp(h)) {
      h.mover.v = 0;
      // Supply has already recovered during a reset. Do not spend
      // the last seconds of the recall timeout on the lever animation.
      h.hold = h.blocked ? h.hold + dt : 0;
      if (h.hold >= 6) cancelPickup(h);
      return; // Reacquire the crossing before a recalled truck moves.
    }
    h.hold = 0;
    if (h.leg === "raise" || h.leg === "lower") {
      const up = h.leg === "raise";
      if (!h.elapsed) h.moving(true);
      // A recalled truck already backed onto the lift on its way home.
      if (!up && !h.recall && h.elapsed < .36) m.g.translateZ(-.5 * Math.min(dt, .36 - h.elapsed));
      h.elapsed += dt;
      const k = up ? h.elapsed : 2 - h.elapsed;
      h.shutter.scale.z = Math.max(.001, 1 - smooth(Math.min(k,2-k) / .36));
      pos.y = h.home.y - 1.35 * (1 - smooth((k-.36) / 1.28));
      m.g.visible = k > .36;
      if (h.elapsed >= 2) {
        h.elapsed = 0;
        h.moving(false);
        if (up) h.leg = "out";
        else if (h.retiring) retire(h);
        else { road = null; park(h); h.leg = "idle"; h.recall = false; enqueue(h); }
      }
      return;
    }
    if (h.leg === "out" || h.leg === "back") {
      const fromField = h.leg === "back" && !h.recall;
      const path = fromField ? h.back : h.path;
      // Count from the exchange on either return. A recalled Bison
      // follows the outbound points backwards, including the field fork.
      const leg = h.recall ? path.length - 1 - h.i : h.i;
      if (!cleared && leg >= (h.leg === "back" ? 1 : 2)) {
        // Only show a wait once the truck has actually stopped. Never
        // turn back to the stop line if traffic changes after we pass it.
        if (h.leg === "back" && leg === 1 && pos.z > TRACK_CLEAR_Z) {
          const stopped = h.mover.step(trackStop, dt, h.recall);
          pos.y = world.heightAt(pos.x, pos.z);
          if (!stopped) return;
        }
        h.atCrossing = true;
        h.mover.v = 0;
        return;
      }
      const goal = h.recall ? (h.i ? path[h.i-1] : h.origin) : path[h.i];
      const arrived = h.mover.step(goal, dt, h.recall);
      pos.y = world.heightAt(pos.x, pos.z);
      if (!arrived) return;
      if (h.recall) {
        if (h.i > 0) { h.i--; return; }
      } else if (++h.i < path.length) return;
      h.mover.v = 0; h.elapsed = 0;
      if (h.leg === "back") {
        h.leg = h.cargo && !h.stow ? "unload" : "lower"; return;
      }
      road = null; h.leg = "align";
    }
    if (h.leg === "align") {
      const d = b.yaw - m.g.rotation.y, turn = Math.atan2(Math.sin(d), Math.cos(d));
      m.g.rotation.y += Math.max(-dt * 2, Math.min(dt * 2, turn));
      if (Math.abs(turn) > .01) return;
      m.g.rotation.y = b.yaw;
      h.leg = "harvest"; b.loading = true; focus = b;
    }
    h.elapsed += h.leg === "cancel" || h.leg === "secure" ? -dt : dt;
    if (h.leg === "cancel" && h.elapsed <= 0) {
      pos.copy(b.approach); h.lift = b.frame = 0;
      returnFromBay(h);
      return;
    }
    if (h.leg === "harvest" || h.leg === "cancel") {
      const f = b.frame = Math.min(LAST, h.elapsed * FRAME_RATE);
      pos.lerpVectors(b.approach, b.dock, smooth((f - 21) / 38));
      h.lift = -.22 * smooth(f / 21) + .615 * smooth((f - 59) / 36) - .395 * smooth((f - 95) / 42);
      if (f === LAST) {
        b.loading = false; h.cargo = 1; h.leg = "reverse"; h.elapsed = 0;
      }
    } else if (h.leg === "reverse") {
      b.frame = LAST * (1 - clamp(h.elapsed / 4));
      pos.lerpVectors(b.dock, b.approach, smooth((h.elapsed - 1) / 3));
      if (h.elapsed >= 4) returnFromBay(h);
    } else if (h.leg === "unload" || h.leg === "secure") {
      h.cargo = 1 - smooth(h.elapsed / 3);
      if (!h.stow) h.node.site?.delivery(clamp(h.elapsed / 3));
      if (h.stow ? h.elapsed <= 0 : h.elapsed >= 3) { h.leg = "lower"; h.elapsed = 0; }
    }
  }
  function needsCrossing(h) {
    if (h.leg === "raise") return !h.paused;
    if (h.leg !== "out" && h.leg !== "back") return false;
    if (!h.recall && (h.leg === "back" || !h.paused)) return true;
    // A paused departure or empty recall still inside the gate needs
    // only its lift. The first two outbound goals are the lift and gate.
    // At index 2 the truck may already be partway down the ramp.
    return h.i > 2 || (h.i === 2 &&
      h.home.distanceToSquared(h.m.g.position) > h.home.distanceToSquared(h.path[1]));
  }
  function update(t, dt, traffic = 0) {
    occupied = traffic;
    waiting = 0;
    // The last lift can close after the other bay has already stepped.
    // Keep that bay's turn across the frame boundary. A fresh pickup
    // can still leave while the other loader is working or retracting.
    if (!road && !returnWaiting()) {
      // A recall can free both bays at once. Try the oldest ready
      // order first, then the other route if traffic blocks its lift.
      const cloud = readyPickup(bays.claude), local = readyPickup(bays.local);
      const localFirst = local && (!cloud || local.ticket < cloud.ticket);
      dispatch(localFirst ? local : cloud);
      if (!road) dispatch(localFirst ? cloud : local);
    }
    const request = road && needsCrossing(road);
    const cleared = crossing ? crossing(request ? road : null, traffic) : true;
    const zoom = getZoom();
    for (let i = 0; i < accounts.length; i++) {
      const b = accounts[i], h = b.rig?.trip;
      if (!h) continue;
      const speed = h.mover.v, pos = h.m.g.position;
      const x = pos.x, y = pos.y, z = pos.z, yaw = h.m.g.rotation.y;
      step(h, dt, cleared || !request);
      if (b.holder === h) b.moving = !h.awaitingRoad &&
        ((!h.paused && h.leg === "harvest") || h.leg === "reverse" || h.leg === "cancel");
      if (h.m?.g.visible) {
        const braking = h.mover.v < speed || h.atCrossing || h.awaitingRoad || (h.paused && pickingUp(h));
        // A loaded return drives forward. Only the empty recall backs
        // down the road. At the dock the forks can retract in place.
        const backing = h.leg === "back" && h.recall;
        const reversing = backing || (h.leg === "reverse" && h.elapsed > 1 && h.elapsed < 4) ||
          (h.leg === "cancel" && b.frame > 21 && b.frame < 59);
        const warning = backing || h.leg === "cancel" || (h.blocked && pickingUp(h));
        h.m.drive(pos.x-x, pos.y-y, pos.z-z, h.m.g.rotation.y-yaw);
        h.m.signals(t, braking, warning, reversing);
        h.m.pose(zoom, h.lift, h.cargo, h.leg === "out" || h.leg === "back" ? world : null);
      }
    }
    bays.claude.draw(zoom, dt); bays.local.draw(zoom, dt); plant.draw(zoom);
    return cleared;
  }
  // Standalone showroom control. It does not create a usage event or alter any counter.
  function depart(node) {
    if (!globalThis.__shipopsPreview || pickupBlocked(node.p)) return null;
    const h = trips.get(node.p.name) || request(node.p, node);
    if (h.leg === "idle") {
      h.pending = true; h.pendingUntil = Infinity;
      enqueue(h);
    }
    return h;
  }
  function preview(node) {
    if (!globalThis.__shipopsPreview || pickupBlocked(node.p)) return null;
    const b = bays[fieldOf(node.p)];
    if (b.rig?.trip) return b;
    const h = trips.get(node.p.name) || request(node.p, node);
    if (h.leg !== "idle") return b;
    assign(h);
    b.holder = h; b.read(); h.m.g.position.copy(b.approach);
    h.m.g.visible = true; h.m.g.rotation.y = b.yaw; h.elapsed = 0; h.leg = "align";
    return b;
  }
  return { sync, update, picks, bays, plant, preview, depart,
    trip(name) {
      const h = trips.get(name);
      return h && h.leg !== "idle" ? h : null;
    },
    get reservedJunctions() { return road?.junctions ?? 0; },
    get waitingJunctions() { return waiting; },
    get active() { return road || bays.claude.holder || bays.local.holder; },
    get focus() { return focus; }, get count() { return picks.length - fixedPicks; },
    _fleet: () => trips.entries() };
}
