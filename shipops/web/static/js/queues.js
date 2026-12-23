// Waiting build work, drawn as trucks. Runner requests line up behind their own
// barracks bay. Jobs for the shared Mac and Windows builders line up beside the
// workshop that will run them. A truck drives in through the roller door when
// its request leaves the queue. The queue never uses the main road.
// A cancelled job never reaches the door: a machine drone dives on its truck.
import * as THREE from "/static/vendor/three.module.min.js";
import { BARRACKS, PLATFORMS, SCALE, cancelledOf, queueOf } from "/static/js/barracks.js";
import { WORKSHOP_PAD } from "/static/js/workshops.js";
import { PAINT, vehicleLights } from "/static/js/models.js";

// Keep these in step with tools/blender/queue_yard.py.
const REAR = -8.42, YARD = { w: 10, d: 71.2 }, BAY = 4.6 * SCALE, SIDE = .55;
const FLANK = 4.9, FLANK_END = -14.6;
export const ROWS = { barracks: 30, workshop: 30 };   // places on the ground in each lane
export const TRUCK = { scale: .186, length: 1.36, width: .5, pitch: 2.1 };
const TOP = -.118, WHEEL = TOP + .003, DIRT = -.133, TYRE = .55 * TRUCK.scale;
// Seconds: the dive, then the fire, then smoke that hides the wreck going.
export const STRIKE = { dive: 2.6, burn: 6, clear: 1.4, drones: 4, gap: .7 };
const LIMIT = 224, STEP = .05, BRAKE = 2.4, TURN = 1.1;
const FORK = REAR - YARD.d + .82, SPLIT = FORK + 5.2;
const TRUNK = [[33, -103], [33, FORK]], WORKS = [[-34.4, -103], [-34.4, -76]];
// The Windows file bends round the back of the armoury to its own flank.
const FILES = [[[-36.9, -71]], [[-32, -71], [-32, -20]]];
// Two service roads come in from beyond the north edge of the map. The world
// levels them, keeps trees off them and draws them like the other dirt tracks.
export const SERVICE_TRACKS = [TRUNK, WORKS,
  ...FILES.map((file, i) => [WORKS[1], ...file, [WORKSHOP_PAD.x + (i ? 1 : -1) * FLANK, FLANK_END + .4]])];
export const holdingDistance = (x, z) =>
  Math.max(Math.abs(x - BARRACKS.x) - YARD.w / 2, Math.abs(z - REAR + YARD.d / 2) - YARD.d / 2);
export const yardDistance = (x, z) => Math.min(holdingDistance(x, z),
  Math.max(Math.abs(Math.abs(x - WORKSHOP_PAD.x) - 4.42) - 1.15, Math.abs(z + 7.7) - 6.9));

export function serviceDistance(x, z) {
  let best = yardDistance(x, z);
  for (const track of SERVICE_TRACKS) for (let i = 1; i < track.length; i++) {
    const [ax, az] = track[i - 1], dx = track[i][0] - ax, dz = track[i][1] - az;
    const t = Math.min(1, Math.max(0, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)));
    best = Math.min(best, Math.hypot(x - ax - t * dx, z - az - t * dz) - 1.1);
  }
  return best;
}

const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
// Straight legs joined by arcs, so a truck always steers along its own path.
// A point is [x, z, radius].
export function rail(points) {
  const segs = [];
  let len = 0, [x, z] = points[0];
  const push = seg => { if (seg.len > 1e-6) { seg.at = len; len += seg.len; segs.push(seg); } };
  for (let i = 1; i < points.length; i++) {
    const [px, pz, r = 0] = points[i], yaw = Math.atan2(px - x, pz - z), leg = Math.hypot(px - x, pz - z);
    const next = points[i + 1];
    const bend = next ? wrap(Math.atan2(next[0] - px, next[1] - pz) - yaw) : 0;
    const cut = r * Math.tan(Math.abs(bend) / 2);
    push({ x, z, yaw, len: leg - cut });
    x = px - Math.sin(yaw) * cut; z = pz - Math.cos(yaw) * cut;
    if (!cut) continue;
    const turn = Math.sign(bend) * r;
    const cx = x + turn * Math.cos(yaw), cz = z - turn * Math.sin(yaw);
    push({ cx, cz, turn, yaw, len: r * Math.abs(bend) });
    x = cx - turn * Math.cos(yaw + bend); z = cz + turn * Math.sin(yaw + bend);
  }
  return { segs, len };
}
export function along(path, s, out) {
  const { segs } = path;
  let i = 0;
  while (i < segs.length - 1 && s > segs[i].at + segs[i].len) i++;
  const seg = segs[i], d = s - seg.at;
  if (seg.turn) {
    out.yaw = seg.yaw + d / seg.turn;
    out.x = seg.cx - seg.turn * Math.cos(out.yaw);
    out.z = seg.cz + seg.turn * Math.sin(out.yaw);
  } else {
    out.yaw = seg.yaw;
    out.x = seg.x + Math.sin(seg.yaw) * d;
    out.z = seg.z + Math.cos(seg.yaw) * d;
  }
  return out;
}
// Every lane runs south until its door, so the way along it follows from Z.
function reach(path, z) {
  let a = 0, b = path.len;
  const p = {};
  for (let i = 0; i < 40; i++) {
    const m = (a + b) / 2;
    if (along(path, m, p).z < z) a = m; else b = m;
  }
  return a;
}
const bends = (points, r) => points.map(([x, z]) => [x, z, r]);

// A sign that stays readable from the far overview.
function counter(colour) {
  const c = document.createElement("canvas"), g = c.getContext("2d");
  c.width = 512; c.height = 112;
  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthTest: false, transparent: true, fog: false }));
  sprite.renderOrder = 10;
  sprite.visible = false;
  const paint = "#" + colour.toString(16).padStart(6, "0");
  sprite.userData.write = (name, total) => {
    g.fillStyle = "#10150f"; g.fillRect(0, 0, 512, 112);
    g.fillStyle = paint; g.fillRect(0, 0, 512, 10); g.fillRect(0, 102, 512, 10);
    g.textBaseline = "middle";
    g.font = "bold 50px system-ui, sans-serif"; g.textAlign = "left"; g.fillText(name, 18, 58, total > 99 ? 300 : 370);
    g.font = "bold 78px system-ui, sans-serif"; g.textAlign = "right"; g.fillStyle = "#ffffff";
    g.fillText(total > 999 ? "999+" : String(total), 498, 60);
    map.needsUpdate = true;
  };
  return sprite;
}

// All trucks share one set of instanced parts. Hull, cover and stripe take a
// colour per truck. Wheels turn with the distance driven.
function convoy(root, model, low) {
  const parts = [], wheels = [], cargo = new THREE.Matrix4();
  model.scene.updateMatrixWorld(true);
  const inverse = model.scene.matrixWorld.clone().invert();
  let wheel = null;
  model.scene.traverse(o => {
    if (!o.isMesh) return;
    let hub = null;
    for (let p = o; p; p = p.parent) {
      if (p.name === "Crates" || p.name === "Fuel") return;
      if (/^Wheel[FMR][LR]$/.test(p.name)) hub = p;
    }
    if (hub) {
      wheels.push(cargo.clone().multiplyMatrices(inverse, hub.matrixWorld));
      wheel ??= o;
      return;
    }
    const cover = o.parent.name === "Canvas", name = o.material.name;
    const tint = cover ? "cover" : name === "Hull" ? "hull" : name === "Team" ? "stripe" : null;
    let material = name === "Headlamp" ? vehicleLights.head : name === "Taillamp" ? vehicleLights.tail : o.material;
    if (tint) { material = material.clone(); material.color.set(0xffffff); }
    parts.push({ mesh: batch(o.geometry, material, LIMIT), tint, lamp: /lamp$/.test(name), local: cargo.clone().multiplyMatrices(inverse, o.matrixWorld) });
  });
  const tyres = batch(wheel.geometry, wheel.material, LIMIT * wheels.length);
  if (low) tyres.castShadow = false;
  // Six round wheels are half of a truck's triangles. Far off, a block across
  // each axle stands in for a pair and the small lamps are left out.
  const near = wheels, axles = wheels.filter(m => m.elements[12] < 0);
  const round = wheel.geometry, block = new THREE.BoxGeometry(2.66, .98, .98).translate(1.12, 0, 0);
  block.setAttribute("color", new THREE.BufferAttribute(new Float32Array(72).fill(.03), 3));
  function batch(geometry, material, size) {
    const mesh = new THREE.InstancedMesh(geometry, material, size);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.frustumCulled = false;     // the trucks spread across the map
    mesh.count = 0;
    mesh.visible = false;
    mesh.userData.queue = true;
    root.add(mesh);
    return mesh;
  }
  let far = false, hubs = near;
  const base = new THREE.Matrix4(), m = new THREE.Matrix4(), roll = new THREE.Matrix4(), size = new THREE.Vector3().setScalar(TRUCK.scale);
  const spot = new THREE.Vector3(), turn = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0);
  return {
    parts, tyres,
    get perTruck() { return hubs.length; },
    distant(on) {
      if (on === far) return false;
      far = on;
      hubs = far ? axles : near;
      tyres.geometry = far ? block : round;
      return true;
    },
    paint(trucks) {
      for (const { mesh, tint } of parts) {
        if (!tint) continue;
        for (let i = 0; i < trucks.length; i++) mesh.setColorAt(i, trucks[i][tint]);
        if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      }
    },
    draw(trucks) {
      for (let i = 0; i < trucks.length; i++) {
        const v = trucks[i], p = v.pose;
        base.compose(spot.set(p.x, v.y, p.z), turn.setFromAxisAngle(up, p.yaw), size);
        for (let j = 0; j < parts.length; j++) parts[j].mesh.setMatrixAt(i, m.multiplyMatrices(base, parts[j].local));
        roll.makeRotationX(v.roll);
        for (let j = 0; j < hubs.length; j++)
          tyres.setMatrixAt(i * hubs.length + j, m.multiplyMatrices(base, hubs[j]).multiply(roll));
      }
      for (let j = 0; j <= parts.length; j++) {
        const mesh = parts[j]?.mesh || tyres;
        mesh.count = trucks.length * (mesh === tyres ? hubs.length : 1);
        mesh.visible = trucks.length > 0 && !(far && parts[j]?.lamp);
        mesh.instanceMatrix.needsUpdate = true;
      }
    },
  };
}

export function createQueues(scene, models, bulb, bays = {}, low = false, direct = false) {
  const idle = { picks: [], trucks: [], yards: [], drones: [], fx: null, sync() {}, update() {}, draw() {}, pick() { return null; } };
  if (!models.carrier || !models.queueYard || !models.barracks) return idle;
  const root = new THREE.Group(), kit = models.queueYard.scene, trucks = [], yards = [];
  const olive = new THREE.Color(PAINT.olive), grey = new THREE.Color(PAINT.grey);
  const plain = new THREE.Color(0xb9b69a), plainCover = new THREE.Color(0x9a9d9b).multiplyScalar(2);
  const paints = new Map(PLATFORMS.map(([key, , colour]) => [key, colour]));

  // The loader turns spaces in object names into underscores.
  function piece(name, colour, lamp) {
    const g = kit.getObjectByName(name).clone(true);
    g.traverse(o => {
      const from = o.material?.name;
      if (!from) return;
      if (from === "Bay lamp") { o.material = bulb; o.castShadow = false; }
      else if (from === "Queue signal" && lamp) o.material = lamp;
      else if (from === "Lane paint" || from.startsWith("Paint ")) {
        o.material = o.material.clone();
        o.material.color.setHex(colour ?? paints.get(from.slice(6)));
      }
    });
    root.add(g);
    return g;
  }
  function door(x, z, yaw, colour, lamp) {
    const g = piece("Portal", colour, lamp), curtain = piece("Shutter");
    g.position.set(x, -.12, z);
    g.rotation.y = curtain.rotation.y = yaw;
    curtain.position.set(x, .78, z);
    return { curtain, open: 0, wanted: false };
  }
  function createYard(rows) {
    const yard = { rows, lanes: [], trucks: [], turn: 0, opened: false, shared: 0, clear: 0 };
    yards.push(yard);
    return yard;
  }
  function addLane(yard, key, title, colour, spec) {
    const lamp = kit.getObjectByName("Portal") && new THREE.MeshStandardMaterial({ color: 0x252828, emissive: 0xff9a29, emissiveIntensity: 0 });
    const sign = counter(colour);
    sign.position.set(...spec.post);
    root.add(sign);
    const lane = { key, title, yard, sign, lamp, line: [], ids: [], unnamed: 0, total: null,
      paint: new THREE.Color(colour), cover: new THREE.Color(colour).multiplyScalar(2.2), ...spec };
    lane.stop = reach(lane.path, spec.head);
    lane.straight = reach(lane.path, spec.straight);
    const board = piece("Board", colour);
    board.position.set(spec.post[0], TOP, spec.post[2]);
    yard.lanes.push(lane);
    return lane;
  }

  // Behind the barracks: a waiting lane and a passing lane for each bay.
  const hall = createYard(ROWS.barracks);
  const paving = piece("Barracks_yard");
  paving.position.set(BARRACKS.x, TOP, REAR);
  const inside = REAR + 1.09, wall = REAR + .24;
  PLATFORMS.forEach(([key, title, colour], i) => {
    const x = BARRACKS.x + (i - 1) * BAY, trunk = bends(TRUNK, 2);
    const run = at => rail([...trunk, [at, SPLIT, 2], [at, inside]]);
    const lane = addLane(hall, key, title, colour, { path: run(x - SIDE), pass: run(x + SIDE), x: x - SIDE,
      head: REAR - 1.88, straight: SPLIT + .8, post: [Math.max(x - 1.61, BARRACKS.x - 4.55), 1.75, REAR - 1.6 - (2 - i) * 5.6] });
    lane.doors = [door(x - SIDE, wall, Math.PI, colour, lane.lamp), door(x + SIDE, wall, Math.PI, colour, lane.lamp)];
  });
  hall.shared = reach(hall.lanes[0].path, FORK - 1.6);
  hall.clear = reach(hall.lanes[0].path, SPLIT + .8);

  // Beside the workshops: one file on each outer flank. Builders report a
  // count, so the front truck is always the next to go.
  if (models.workshop && bays.apple && bays.windows) {
    const works = createYard(ROWS.workshop);
    for (const [key, side, title, paint] of [["apple", -1, "Mac builds", "macos"], ["windows", 1, "Windows builds", "windows"]]) {
      const colour = paints.get(paint), x = WORKSHOP_PAD.x + side * FLANK, trunk = bends([...WORKS, ...FILES[side < 0 ? 0 : 1]], 2);
      const lane = addLane(works, key, title, colour, { x, bay: bays[key], pass: null, head: -3.6, straight: -13.4,
        path: rail([...trunk, [x, FLANK_END + .4, 2], [x, -1.48, TURN], [WORKSHOP_PAD.x + side * 2.21, -1.48]]),
        post: [x - side * 1.2, 1.75, -12.4] });
      lane.doors = [door(WORKSHOP_PAD.x + side * 3.06, -1.48, side * Math.PI / 2, colour, lane.lamp)];
      const strip = piece("Workshop_yard", colour);
      strip.scale.x = side;
      strip.position.set(WORKSHOP_PAD.x, TOP, 0);
    }
    works.shared = reach(works.lanes[0].path, WORKS[1][1] - 1.6);
    works.clear = reach(works.lanes[0].path, -69.4);
  }
  const drive = convoy(root, models.carrier, low);
  scene.add(root);

  // The drones that dive on cancelled jobs. Each strikes one truck at a time.
  const char = new THREE.Color(0x14110f), drones = [], spot = new THREE.Vector3();
  const flyer = models.frontline?.scene.getObjectByName("Drone");
  for (let i = 0; flyer && i < STRIKE.drones; i++) {
    const g = flyer.clone(true);
    g.name = "Strike drone";
    g.scale.multiplyScalar(1.7);     // it has to be seen from the overview
    g.visible = false;
    g.rotation.order = "YXZ";
    g.traverse(o => {
      o.castShadow = o.receiveShadow = false;
      if (o.material?.name === "Drone lamp") { o.material = o.material.clone(); o.material.emissive.setHex(0xff2a12); o.material.emissiveIntensity = 3; }
    });
    root.add(g);
    drones.push({ g, prey: null });
  }
  let nextStrike = 0, repaint = false;
  let handle = null;
  function remove(v) {
    const { line, yard } = v.lane, at = line.indexOf(v);
    if (at >= 0) line.splice(at, 1);
    yard.trucks.splice(yard.trucks.indexOf(v), 1);
    if (!v.crew) trucks.splice(trucks.indexOf(v), 1);
    stirred = true;
  }
  function strike(dt) {
    nextStrike = Math.max(0, nextStrike - dt);
    for (let i = trucks.length - 1; i >= 0; i--) {
      const v = trucks[i];
      if (!v.hit) continue;
      if (v.hit.t === null) {
        const drone = drones.find(d => !d.prey);
        if (nextStrike > 0 || (drones.length && !drone)) continue;
        nextStrike = STRIKE.gap;
        v.hit.t = 0;
        if (drone) { drone.prey = v; v.hit.side = v.lane.x > 0 ? -1 : 1; }
        v.hit.drone = drone;
      }
      const before = v.hit.t, t = v.hit.t += dt, { drone } = v.hit;
      const { x, z } = v.pose;
      if (t < STRIKE.dive) {
        if (!drone) continue;
        // In from the open side, high up, then steeply down onto the cover.
        const left = 1 - t / STRIKE.dive, far = 11 * left, up = 8.5 * left ** 1.6;
        drone.g.position.set(x + v.hit.side * far * .55, .62 + up, z - far * .85);
        drone.g.rotation.set(0, Math.atan2(-.85, v.hit.side * .55), .25 + .5 * (1 - left));
        drone.g.visible = true;
        continue;
      }
      if (before < STRIKE.dive) {
        if (drone) { drone.g.visible = false; drone.prey = null; }
        v.burnt = true;
        v.hull = v.cover = v.stripe = char;
        repaint = stirred = true;
        handle.fx?.explode(spot.set(x, 0, z), 1.1);
      }
      // The wreck smoulders until the salvage crew has cut it up (salvage.js).
      if (before - STRIKE.dive >= STRIKE.burn && handle.hold?.(v)) {
        v.hit.t = before;
        if (!v.gone && (v.smoke = (v.smoke ?? 1) - dt) < 0) { v.smoke = 1.4; handle.fx?.puff(spot.set(x, .4, z), 0x26211e, .6, .8); }
        continue;
      }
      const old = before - STRIKE.dive, age = t - STRIKE.dive, cover = age > STRIKE.burn;
      const beat = cover ? .12 : .14;
      if (Math.floor(age / beat) !== Math.floor(old / beat)) {
        const s = (Math.random() - .5) * .8;
        spot.set(x + Math.sin(v.pose.yaw) * s, cover ? .3 : .42, z + Math.cos(v.pose.yaw) * s);
        handle.fx?.puff(spot, cover ? 0x4a4541 : Math.random() < .55 ? 0xff7a22 : 0x26211e, cover ? 1.7 : .8, cover ? .5 : 1.3);
      }
      if (age > STRIKE.burn + STRIKE.clear) remove(v);
    }
  }

  let shown = [], stirred = true, expires = Infinity, live = false;
  function enlist(lane, id, s) {
    const v = { lane, id, path: lane.path, s, v: 0, roll: 0, y: WHEEL, pose: {}, own: false, leaving: false, hit: null, burnt: false, door: 0,
      hull: id === null ? grey : olive, stripe: id === null ? plain : lane.paint,
      // A count without request numbers gets a plain cover, never an identity.
      cover: id === null && !lane.bay ? plainCover : lane.cover };
    along(v.path, s, v.pose);
    lane.line.push(v);
    lane.yard.trucks.push(v);
    trucks.push(v);
    stirred = true;
    return v;
  }
  function next(lane) {
    let unnamed = 0;
    for (const v of lane.line) if (v.id === null && !v.leaving) unnamed++;
    for (const id of lane.ids) if (!lane.line.some(v => v.id === id) && !lane.yard.trucks.some(v => v.lane === lane && v.id === id)) return id;
    return unnamed < lane.unnamed ? null : undefined;
  }
  // A missing reading leaves the line exactly as it stands.
  function read(lane, reading, cancelled) {
    lane.total = reading ? reading.total : null;
    if (!reading) return;
    // The first count is history. Only a rise after it is news.
    const { total } = cancelled, fresh = total !== null && lane.cancelled !== undefined ? Math.max(0, total - lane.cancelled) : 0;
    if (total !== null) lane.cancelled = total;
    // Started jobs go from the front, so a cancelled one is taken from the back.
    for (let i = lane.line.length - 1, n = fresh; i >= 0 && n > 0; i--) {
      const v = lane.line[i];
      if (v.id === null && !v.leaving) { v.leaving = true; v.hit = { t: null }; n--; }
    }
    const held = new Set(reading.ids), unnamed = Math.max(0, reading.total - held.size);
    let gone = lane.unnamed - unnamed - fresh;
    for (const v of lane.line) {
      if (v.hit || v.crew) continue;
      if (v.id !== null) {
        const going = !held.has(v.id);
        if (going && !v.leaving && !v.own && cancelled.ids.has(v.id)) v.hit = { t: null };
        v.leaving = going;
      }
      else if (!v.leaving && gone > 0) { v.leaving = true; gone--; }
    }
    lane.ids = [...held];
    lane.unnamed = unnamed;
    // The page opens on the queue as it is. Nobody drives in for old news.
    if (!lane.yard.opened) for (let id; lane.line.length < lane.yard.rows && (id = next(lane)) !== undefined;)
      enlist(lane, id, lane.stop - lane.line.length * TRUCK.pitch);
  }
  // A recovery truck joins from the road: down the passing lane, or in line
  // behind the wreck. It is no waiting job, so no count includes it.
  function tow(lane) {
    const { yard } = lane;
    if (!live || yard.trucks.some(v => v.crew || !v.own && v.s < TRUCK.pitch * 1.6)) return null;
    const v = { lane, id: "crew", crew: true, path: lane.pass || lane.path, s: 0, v: 3, roll: 0, y: DIRT, pose: {}, own: false, leaving: false, hit: null, door: lane.pass ? 1 : 0, back: false };
    along(v.path, 0, v.pose);
    if (!lane.pass) lane.line.push(v);
    yard.trucks.push(v);
    return v;
  }
  function show(lane) {
    const total = live ? lane.total : null;
    lane.lamp.emissiveIntensity = total ? 2.4 : 0;
    lane.sign.visible = total > 0;
    if (total > 0 && lane.written !== total) {
      lane.written = total;
      lane.sign.userData.write(lane.title, total);
    }
  }
  function sync(pools, expiry, now = performance.now()) {
    live = expiry > now;
    expires = live ? expiry : Infinity;
    for (const yard of yards) {
      let known = false;
      for (const lane of yard.lanes) {
        const count = lane.bay?.queued;
        const reading = !live ? null : !lane.bay ? queueOf(pools, lane.key) :
          Number.isSafeInteger(count) ? { ids: [], total: count } : null;
        read(lane, reading, lane.bay ? { ids: new Set(), total: lane.bay.cancelled ?? null } : cancelledOf(pools, lane.key));
        known ||= !!reading;
        show(lane);
      }
      yard.opened ||= known;
    }
    if (!direct) draw();
  }
  // Skip trucks outside the TV picture, and the whole upload while all stand.
  const frustum = new THREE.Frustum(), view = new THREE.Matrix4(), bounds = new THREE.Sphere(new THREE.Vector3(), 3.5);
  let list = [];
  function draw(cam) {
    if (cam) {
      cam.updateMatrixWorld();
      frustum.setFromProjectionMatrix(view.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
      if (drive.distant(cam.top > 14)) stirred = true;
    }
    list.length = 0;
    for (let i = 0; i < trucks.length; i++) {
      const v = trucks[i];
      bounds.center.set(v.pose.x, 0, v.pose.z);
      if (!v.gone && (!cam || frustum.intersectsSphere(bounds))) list.push(v);   // cut up, but its place is still taken
    }
    let same = list.length === shown.length;
    for (let i = 0; same && i < list.length; i++) same = list[i] === shown[i];
    if (same && !stirred) return;
    [shown, list] = [list, shown];
    if (!same || repaint) drive.paint(shown);
    repaint = false;
    drive.draw(shown);
    stirred = false;
  }

  // Pull out behind the truck ahead and pass it in the second lane.
  function pullOut(v) {
    const { x, z } = v.pose, bend = Math.PI / 3, wide = 2 * SIDE;
    const lead = TURN * Math.tan(bend / 2);
    v.path = rail([[x, z], [x, z + lead + .01, TURN], [x + wide, z + lead + .01 + wide / Math.tan(bend), TURN], [x + wide, inside]]);
    v.held = v.s;             // where the others still see it
    v.s = 0; v.own = true; v.door = 1;
    v.swing = 2 * TURN * Math.sin(bend) + .1;
  }
  const passing = v => v.own || (v.lane.pass && v.path === v.lane.pass);
  // Room in the passing lane, including for a truck that is still behind.
  function free(v) {
    for (const u of v.lane.yard.trucks) if (u !== v && u.lane === v.lane && passing(u) &&
      u.pose.z > v.pose.z - TRUCK.pitch * 1.7 && u.pose.z < v.pose.z + TRUCK.pitch) return false;
    return true;
  }
  function move(v, dt) {
    const { lane } = v, { yard } = lane, place = lane.line.indexOf(v);
    if (v.back) {                     // out again the way it came, with nobody behind
      v.v = Math.min(2.2, v.v + dt);
      v.s = Math.max(0, v.s - v.v * dt);
      along(v.path, v.s, v.pose);
      if (!v.s) remove(v);
      return;
    }
    const door = lane.doors[v.door], left = v.path.len - v.s;
    let room = Infinity, clearAhead = true;
    let top = !passing(v) ? 1.9 : left < 5 || (v.own && v.s < v.swing) ? 1.5 : 3;
    if (!v.own && v.s < yard.shared) top = Math.min(4.6, 1.9 + Math.sqrt(2 * BRAKE * (yard.shared - v.s)));
    if (place >= 0 && !v.own) {
      for (let i = 0; i < place; i++) if (!lane.line[i].leaving || lane.line[i].own || lane.line[i].hit) clearAhead = false;
      const ahead = lane.line[place - 1];
      if (ahead) room = (ahead.own ? ahead.held : ahead.s) - v.s - TRUCK.pitch;
      if (!v.leaving) room = Math.min(room, lane.stop - v.s);
      else if (!clearAhead && lane.pass) {
        if (v.s < yard.shared) {          // still on the service road: use the passing lane
          v.path = lane.pass; v.door = 1;
          lane.line.splice(place, 1);
          room = Infinity;
        } else if (!v.hit && v.s >= lane.straight && ahead && (ahead.own ? ahead.held : ahead.s) - v.s > TRUCK.pitch - .05 && free(v)) {
          pullOut(v);
          room = Infinity;
        }
      }
    }
    const through = !!lane.pass && v.path === lane.pass;
    if (v.own || through) for (const u of yard.trucks)
      if (u !== v && u.lane === lane && passing(u) && u.pose.z > v.pose.z) room = Math.min(room, u.pose.z - v.pose.z - TRUCK.pitch);
    // One file on the shared service road and through the fork.
    if (!v.own && v.s < yard.clear) for (const u of yard.trucks) {
      if (u !== v && !u.own && u.s < yard.clear && (u.s > v.s || (u.s === v.s && yard.trucks.indexOf(u) < yard.trucks.indexOf(v))))
        room = Math.min(room, u.s - v.s - TRUCK.pitch);
    }
    if (v.stop !== undefined) room = Math.min(room, v.stop - v.s);
    if (v.hit) { top = 0; if (!v.v) return; }      // pulls up where it is
    const going = !v.hit && (v.own || through || (v.leaving && clearAhead));
    if (going && left < 5) {
      door.wanted = true;
      const hold = left - 1.85;
      if (door.open < .95 && hold > -.05) room = Math.min(room, hold);
    }
    if (going) room = Math.min(room, left + 1);
    if (room < 1e-3) { v.v = 0; return; }
    const want = Math.min(top, Math.sqrt(2 * BRAKE * room));
    v.v += Math.max(-BRAKE * 1.6 * dt, Math.min(1.3 * dt, want - v.v));
    const step = Math.min(v.v * dt, room);
    v.s += step;
    stirred = true;
    v.roll = (v.roll + step / TYRE) % (2 * Math.PI);
    if (v.own && place >= 0 && v.s > v.swing) lane.line.splice(lane.line.indexOf(v), 1);
    along(v.path, Math.min(v.s, v.path.len), v.pose);
    const paved = yard === hall ? REAR - YARD.d : FLANK_END;
    v.y = DIRT + (WHEEL - DIRT) * THREE.MathUtils.smoothstep(v.pose.z, paved - 1, paved);
    if (v.s >= v.path.len) remove(v);
  }
  function advance(yard, dt) {
    for (const lane of yard.lanes) for (const d of lane.doors) d.wanted = false;
    for (let i = yard.trucks.length - 1; i >= 0; i--) move(yard.trucks[i], dt);
    for (const lane of yard.lanes) for (const d of lane.doors) {
      const open = Math.max(0, Math.min(1, d.open + (d.wanted ? dt : -dt) / .9));
      if (open === d.open) continue;
      d.open = open;
      d.curtain.scale.y = Math.max(.02, 1 - open);
    }
    // One truck at a time turns in from the edge of the map, lane by lane.
    if (trucks.length >= LIMIT || yard.trucks.some(v => v.back || !v.own && v.s < TRUCK.pitch * 1.6)) return;
    for (let i = 0; i < yard.lanes.length; i++) {
      const lane = yard.lanes[(yard.turn + i) % yard.lanes.length];
      if (lane.total === null || lane.line.length >= yard.rows || lane.line.some(v => v.crew)) continue;
      const id = next(lane);
      if (id === undefined) continue;
      enlist(lane, id, 0).v = 3;
      yard.turn = (yard.lanes.indexOf(lane) + 1) % yard.lanes.length;
      return;
    }
  }
  function update(dt, zoom, now = performance.now()) {
    if (live && now >= expires) {           // hold the picture, drop the claim
      live = false;
      for (const yard of yards) for (const lane of yard.lanes) show(lane);
    }
    const size = Math.min(4.4, Math.max(.9, zoom * .13));
    for (let i = 0; i < yards.length; i++) for (let j = 0; j < yards[i].lanes.length; j++) {
      const sign = yards[i].lanes[j].sign;
      if (sign.visible) { sign.scale.set(size * 2.4, size * .525, 1); sign.position.y = 1.35 + size * .3; }
    }
    if (!live || dt <= 0) return;
    for (let left = dt; left > 1e-6; left -= STEP)
    {
      const step = Math.min(STEP, left);
      for (let i = 0; i < yards.length; i++) advance(yards[i], step);
      strike(step);
    }
    if (!direct) draw();
  }
  function pick(part, instance) {
    const v = shown[part === drive.tyres ? Math.floor(instance / drive.perTruck) : instance];
    if (!v) return null;
    if (v.lane.bay) return v.lane.bay;
    const { title, key, total } = v.lane;
    return { platform: key, title: title + (v.id === null ? " · Queued job" : " · Request #" + v.id),
      status: v.hit ? "Cancelled" : v.leaving ? "Left the queue" : v.id === null ? `1 of ${total ?? "—"} · no request number` : "Waiting" };
  }
  handle = { fx: null, hold: null, tow, reach, clear: remove, sync, update, draw, pick, drones, get shown() { return shown; }, picks: drive.parts.map(p => p.mesh).concat(drive.tyres), trucks, yards, root };
  return handle;
}
