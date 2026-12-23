// Ambient life for the War Room: military traffic on the roads (patrol jeeps, supply and fuel trucks, an APC, now
// and then a tank; lamps on at night and in rain), a utility helicopter that flies out over each deploy and lands
// again, and birds over the valley by day.
import * as THREE from "/static/vendor/three.module.min.js";
import { bridgeRise, HELIPAD, TRACK_JUNCTION_X, TRACK_CLEAR_Z, eastReach } from "/static/js/world.js";
import { VEHICLES, vehicleLights, PAINT } from "/static/js/models.js";


// through routes: vehicles keep right and come in from off the map, cross the river by the bridge, take the yard road
// and the supply road, and drive off the map on the far side. No vehicle appears or vanishes in view.
const OFF = 118;   // past the forward bases and what the widest zoom shows
const CAR = .62;   // a patrol truck is shorter than a project hall
// The two lanes share bend centres, with different radii. Use distance
// along the arc for both steering and tyre rotation. No pivot in place.
function route(east) {
  const segs = [];
  let len = 0, x = east ? -OFF : OFF, z = east ? 2.55 : -1.55;
  let yaw = east ? Math.PI/2 : -Math.PI/2;
  function line(x1, z1) {
    const distance = Math.hypot(x1-x, z1-z);
    segs.push({ x0:x, z0:z, x1, z1, yaw, at:len, len:distance });
    x = x1; z = z1;
    len += distance;
  }
  function turn(radius) {
    const distance = Math.abs(radius)*Math.PI/2;
    const cx = x + radius*Math.cos(yaw), cz = z - radius*Math.sin(yaw);
    segs.push({ cx, cz, radius, yaw, at:len, len:distance });
    yaw += Math.sign(radius)*Math.PI/2;
    x = cx - radius*Math.cos(yaw); z = cz + radius*Math.sin(yaw);
    len += distance;
  }
  line(east ? -7.65 : -4.35, z);
  turn(1.2);
  line(x, east ? -.35 : 1.35);
  turn(-2.1);
  line(east ? OFF : -OFF, z);
  return {segs, len};
}
const ROUTES = [route(true), route(false)];

export function pointOn(car) {
  const {route, d, pose} = car;
  const {segs} = route;
  let i = 0;
  while (i < segs.length-1 && d > segs[i].at + segs[i].len) i++;
  const s = segs[i], along = Math.min(s.len, d - s.at);
  if (s.radius) {
    pose.yaw = s.yaw + along/s.radius;
    pose.x = s.cx - s.radius*Math.cos(pose.yaw);
    pose.z = s.cz + s.radius*Math.sin(pose.yaw);
  } else {
    pose.x = s.x0 + (s.x1 - s.x0) * along/s.len;
    pose.z = s.z0 + (s.z1 - s.z0) * along/s.len;
    pose.yaw = s.yaw;
  }
  pose.toTurn = s.len - along;
  pose.last = i === segs.length-1;
  pose.turning = !!s.radius;
  return pose;
}
// what drives around: [model, paint, top speed]
const FLEET = [["jeep", PAINT.olive, 2.5], ["truck", PAINT.olive, 1.8], ["jeep-gun", PAINT.sandD, 2.3], ["truck-crates", PAINT.oliveD, 1.7], ["apc", PAINT.olive, 1.5],
  ["truck-fuel", PAINT.olive, 1.6], ["jeep", PAINT.greyD, 2.6], ["tank", PAINT.olive, 1.0], ["truck", PAINT.sandD, 1.8],
  ["jeep", PAINT.sandD, 2.4], ["truck-crates", PAINT.olive, 1.7], ["apc", PAINT.sandD, 1.5], ["truck-fuel", PAINT.oliveD, 1.6], ["jeep-gun", PAINT.olive, 2.3]];
const UNIT_MARK = 0xb9b69a;   // stencil grey: ambient traffic belongs to no project

export function helicopter(models) {
  const g = models.helicopter.scene.clone(true);
  const body = g.getObjectByName("Body"), rotor = g.getObjectByName("Rotor");
  const tailRotor = g.getObjectByName("TailRotor"), strobe = g.getObjectByName("Strobe");
  // Only the optical effects are drawn separately from the airframe.
  const disc = new THREE.Mesh(new THREE.CircleGeometry(1.92, 28), new THREE.MeshBasicMaterial({ color: 0x15171a, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide })); disc.rotation.x = -Math.PI / 2; rotor.add(disc);
  const search = new THREE.Mesh(new THREE.ConeGeometry(1.2, 6, 16, 1, true), new THREE.MeshBasicMaterial({ color: 0xeaf2ff, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, fog: false }));
  search.position.set(0, -2.6, 0.6); body.add(search);
  return { g, body, rotor, tailRotor, strobe, search, disc };
}

// landing pad: octagonal slab, painted circle and H, edge lamps that come on at night
export function helipad(models) {
  const g = models.helipad.scene.clone(true);
  return { g, lampM: g.getObjectByName("PadLight").material };
}

function bird(model) {
  const g = new THREE.Group(), swift = model.scene.clone(true);
  // The flock yaw is radial. Face the tangent while keeping the two shoulder pivots local.
  swift.rotation.y = -Math.PI / 2;
  g.add(swift);
  return { g, l: swift.getObjectByName("WingL"), r: swift.getObjectByName("WingR") };
}

// light pool texture: two overlapping lamp throws, bright near the car, widening and fading ahead
let beamTexC = null;
function beamTex() {
  if (beamTexC) return beamTexC;
  const cv = document.createElement("canvas"); cv.width = 64; cv.height = 128; const x = cv.getContext("2d");
  for (const cx of [22, 42]) { x.save(); x.translate(cx, 0); x.scale(1, 2.4);   // canvas top = the car end of the plane
    const g = x.createRadialGradient(0, 0, 0, 0, 0, 34); g.addColorStop(0, "rgba(255,255,255,0.75)"); g.addColorStop(0.45, "rgba(255,255,255,0.32)"); g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g; x.beginPath(); x.arc(0, 0, 34, 0, Math.PI); x.fill(); x.restore(); }
  beamTexC = new THREE.CanvasTexture(cv); return beamTexC;
}

// Permanent road traffic uses a fixed loadout. On TV, draw matching opaque
// GLB parts together after the individual rigs have steered and spun their
// wheels. Keep transparent beams, unique parts and project vehicles separate.
export function batchTraffic(scene, cars) {
  const groups = new Map(), batches = [];
  const traffic = cars.map(car => {
    const entry = { root:car.g, parts:[], reach:car.rig.length + 4 };
    car.g.traverseVisible(part => {
      if (!part.isMesh || part.isSkinnedMesh || part.isInstancedMesh ||
          part.children.length || !part.material.isMeshStandardMaterial ||
          part.material.transparent || part.morphTargetInfluences) return;
      const key = [part.geometry.id, part.material.id, part.castShadow, part.receiveShadow].join("/");
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push({entry, part});
    });
    return entry;
  });
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    const source = group[0].part;
    const mesh = new THREE.InstancedMesh(source.geometry, source.material, group.length);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.castShadow = source.castShadow;
    mesh.receiveShadow = source.receiveShadow;
    // The car-level cull below tracks moving parts and allows for cast shadows.
    mesh.frustumCulled = false;
    mesh.visible = false;
    mesh.name = "Road traffic";
    for (const {entry, part} of group) {
      entry.parts.push({part, mesh});
      part.visible = false;
    }
    scene.add(mesh);
    batches.push(mesh);
  }
  const frustum = new THREE.Frustum(), vp = new THREE.Matrix4(), bounds = new THREE.Sphere();
  return camera => {
    camera.updateMatrixWorld();
    frustum.setFromProjectionMatrix(vp.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    for (let i=0; i<batches.length; i++) batches[i].count = 0;
    for (let i=0; i<traffic.length; i++) {
      const car = traffic[i];
      bounds.set(car.root.position, car.reach);
      if (!car.root.visible || !frustum.intersectsSphere(bounds)) continue;
      car.root.updateMatrixWorld();
      for (let j=0; j<car.parts.length; j++) {
        const slot = car.parts[j], mesh = slot.mesh;
        mesh.setMatrixAt(mesh.count++, slot.part.matrixWorld);
      }
    }
    for (let i=0; i<batches.length; i++) {
      const mesh = batches[i];
      mesh.visible = mesh.count > 0;
      if (mesh.visible) mesh.instanceMatrix.needsUpdate = true;
    }
  };
}

// The wide Bison occupies both lanes between its gate and the dirt track.
// Stop incoming traffic on the straights. Cars already committed to a turn
// or too close to brake drive through before the Bison enters the road.
const BRAKE = 4, CLEARANCE = 3.5;
function createCrossing(cars) {
  let limit, open = true;
  return function crossing(truck, traffic = 0) {
    // After the west turn only the track fork and the dock remain.
    // The local spur bends east again, well clear of both patrol lanes.
    if (truck?.leg === "out" && truck.i >= truck.path.length - 2 && truck.m.g.position.z > TRACK_CLEAR_Z) truck = null;
    // The column uses the centreline. Keep both approaches closed until
    // the last vehicle has left, including handoffs between consecutive trips.
    const eastEnd = eastReach(traffic) ?? truck?.home.x;
    if (eastEnd !== limit) {
      limit = eastEnd;
      open = limit == null;
      const west = OFF + TRACK_JUNCTION_X - CLEARANCE;
      const east = open ? 0 : OFF - limit - CLEARANCE;
      for (let i = 0; i < cars.length; i++) {
        const car = cars[i], forward = car.route === ROUTES[0];
        car.stop = open ? Infinity : (forward ? west : east);
        car.exit = car.route.len - (forward ? east : west);
        car.passing = car.d + car.speed*car.speed/(2*BRAKE) > car.stop;
      }
    }
    if (!open) {
      for (let i = 0; i < cars.length; i++) {
        const car = cars[i];
        if (car.passing && car.d < car.exit) return false;
      }
      open = true;
    }
    return open;
  };
}

export function createLife(scene, { groundAt, sound, models }) {
  function roadPose(c, p) {
    c.g.position.set(p.x, -.12 + bridgeRise(p.x, p.z), p.z);
    // All ambient vehicles cross east/west. Follow the grade between the axles.
    const dx = .32 * c.rig.length * Math.sin(p.yaw);
    const slope = bridgeRise(p.x - dx, p.z) - bridgeRise(p.x + dx, p.z);
    c.g.rotation.x = Math.atan2(slope, .64 * c.rig.length);
  }
  const cars = FLEET.map(([kind, color, max]) => {
    const rig = VEHICLES[kind](UNIT_MARK, { models, color }), g = rig.root; g.scale.setScalar(CAR); g.rotation.order = "YXZ";
    // headlights: a soft pool of light on the road ahead (not a solid beam in the air)
    const beam = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 2.6), new THREE.MeshBasicMaterial({ map: beamTex(), color: 0xfff0c8, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, fog: false }));
    beam.rotation.x = -Math.PI / 2; beam.position.set(0, 0.04, rig.length / 2 + 1.25); beam.renderOrder = 2; g.add(beam);
    scene.add(g); return { rig, g, beam, pose: {}, stop: Infinity, exit: 0, passing: false, top: max, gap: rig.length * CAR + 0.7 };
  });
  function place(c, first) {
    // first time: spread out along the routes; after that: wait a moment off the map, then drive in from the edge
    // Give each vehicle a distinct stretch of road at startup. Even the
    // longest truck starts well clear of the adjacent vehicles in its lane.
    const index = cars.indexOf(c), lanes = ROUTES.length;
    c.route = ROUTES[index % lanes];
    c.passing = false;
    const spacing = c.route.len / Math.ceil(cars.length / lanes);
    c.d = first ? (Math.floor(index / lanes) + .25 + Math.random() * .5) * spacing : 0;
    c.wait = first ? 0 : Math.random() * 14;
    c.speed = first ? c.top * 0.8 : 0; c.max = c.top * (0.85 + Math.random() * 0.3);
    const p = pointOn(c); c.g.rotation.y = p.yaw; roadPose(c, p);
  }
  for (const c of cars) place(c, true);

  // helicopter: parked on a pad next to the core base, flies out over each deploy
  const padAt = new THREE.Vector3(HELIPAD[0], 0, HELIPAD[1]); padAt.y = groundAt(padAt.x, padAt.z);
  const pad = helipad(models); pad.g.position.copy(padAt); scene.add(pad.g);
  const heli = helicopter(models); heli.g.position.copy(padAt).add(new THREE.Vector3(0, 0.15, 0)); heli.g.rotation.y = -0.8; heli.g.scale.setScalar(0.8); scene.add(heli.g);
  const H = { state: "parked", spin: 0, t: 0, target: new THREE.Vector3(), angle: 0, alt: 0 };

  const goal = new THREE.Vector3(), offset = new THREE.Vector3(), turn = new THREE.Quaternion(), up = new THREE.Vector3(0,1,0);
  const flocks = (models.swift ? [0, 1] : []).map((f) => { const birds = Array.from({ length: 6 }, (_, i) => { const b = bird(models.swift); scene.add(b.g); return { ...b, off: new THREE.Vector3((i % 2 ? 1 : -1) * Math.ceil(i / 2) * 0.5, Math.random() * 0.2, -Math.ceil(i / 2) * 0.5), ph: Math.random() * 6 }; });
    return { birds, cx: f ? 24 : -26, cz: f ? -2 : 14, r: 15 + f * 6, a: Math.random() * 6, y: 11 + f * 2, sp: 0.12 + f * 0.04 }; });

  const guests = [];
  return {
    cars, guests, crossing: createCrossing(cars),
    deploy(at) {
      if (H.state === "parked") { H.state = "spinup"; H.t = 0; }
      H.target.copy(at);
    },
    update(t, dt, { night, wet, mist = 0 }, zoom = 17) {
      const lights = Math.max(night, wet ? 0.7 : 0, mist * 0.7);
      vehicleLights.head.emissiveIntensity = 0.15 + lights * 1.6; vehicleLights.tail.emissiveIntensity = 0.3 + lights * 1.8; pad.lampM.emissiveIntensity = lights * 2.5;
      for (let i = 0; i < cars.length; i++) {
        const c = cars[i];
        if (c.wait > 0) { c.wait -= dt; continue; }
        const p0 = pointOn(c);
        let space = c.passing ? Infinity : c.stop - c.d;
        for (let j = 0; j < cars.length; j++) {
          const other = cars[j];
          if (other === c || other.route !== c.route || other.wait > 0) continue;
          const distance = other.d - c.d;
          if (distance > 0 || (distance === 0 && j < i))
            space = Math.min(space, distance - (c.gap + other.gap) * .5);
        }
        // A unit that leaves the map takes its place in the same lane.
        for (let j = 0; j < guests.length; j++) {
          const m = guests[j].m.position, a = c.g.position, ahead = (m.x - a.x) * Math.sign(Math.sin(p0.yaw));
          if (!guests[j].junctions && ahead > 0 && Math.abs(m.z - a.z) < .5) space = Math.min(space, ahead - c.gap);
        }
        space = Math.max(0,space);
        const corner = p0.turning || (!p0.last && p0.toTurn < 2.2) ? 0.45 : 1;
        const want = Math.min(c.max * (wet ? 0.7 : 1) * corner, Math.sqrt(2*BRAKE*space));
        c.speed += Math.max(-BRAKE * dt, Math.min(1.5 * dt, want - c.speed));
        // Even an accelerated rehearsal must stop short of the next bumper.
        if (c.speed * dt > space) c.speed = space / dt;
        c.d += c.speed * dt;
        if (c.d >= c.route.len) { place(c, false); continue; }
        const p = pointOn(c); roadPose(c, p);
        c.g.rotation.y = p.yaw;
        c.rig.update(dt, c.speed); c.beam.material.opacity = lights * 0.55;
      }
      // helicopter
      H.t += dt; const hg = heli.g, base = padAt.y + 0.15;
      if (H.state === "spinup") { H.spin = Math.min(1, H.spin + dt * 0.5); if (H.spin >= 1) { H.state = "climb"; H.t = 0; if (sound) sound.play("radio"); } }
      if (H.state === "climb") { H.alt = Math.min(6, H.alt + dt * 1.6); hg.position.y = base + H.alt; if (H.alt >= 6) { H.state = "fly"; H.t = 0; } }
      if (H.state === "fly" || H.state === "orbit" || H.state === "home") {
        if (H.state === "home") goal.copy(padAt).setY(base + 6);
        else {
          goal.copy(H.target); goal.y += 6;
          if (H.state === "orbit") {
            goal.x += Math.cos(H.angle) * 5;
            goal.z += Math.sin(H.angle) * 5;
          }
        }
        if (H.state === "orbit") { H.angle += dt * 0.5; if (H.t > 12) { H.state = "home"; H.t = 0; } }
        const d = goal.sub(hg.position), dist = d.length(), v = Math.min(4, dist * 1.2);
        if (dist > 0.05) { hg.position.addScaledVector(d.normalize(), v * dt); const yaw = Math.atan2(d.x, d.z); let dy = yaw - hg.rotation.y; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); hg.rotation.y += dy * Math.min(1, dt * 2); }
        heli.body.rotation.x = Math.min(0.25, v * 0.06);   // nose down when moving
        if (H.state === "fly" && dist < 5.5) { H.state = "orbit"; H.t = 0; H.angle = Math.atan2(hg.position.z - H.target.z, hg.position.x - H.target.x); }
        if (H.state === "home" && dist < 0.15) { H.state = "land"; }
      }
      if (H.state === "land") { heli.body.rotation.x *= 0.9; H.alt = Math.max(0, H.alt - dt * 1.4); hg.position.y = base + H.alt; if (H.alt <= 0) { H.state = "spindown"; } }
      if (H.state === "spindown") { H.spin = Math.max(0, H.spin - dt * 0.2); if (H.spin <= 0) H.state = "parked"; }   // parked = rotor at rest
      heli.rotor.rotation.y += dt * H.spin * 28; heli.tailRotor.rotation.x += dt * H.spin * 40;
      heli.disc.material.opacity = Math.max(0, H.spin - 0.55) * 0.3;
      heli.strobe.material.emissiveIntensity = H.alt > 0 && Math.sin(t * 8) > 0.7 ? 4 : 0;
      heli.search.material.opacity = H.alt > 2 ? night * 0.13 : 0;
      // At inspection distances the lens is below the high flight layer.
      // Keep the orbit clock moving so a return to the map is continuous.
      const showBirds = zoom >= 4 && night < .5 && !wet;
      for (let i = 0; i < flocks.length; i++) {
        const f = flocks[i];
        f.a += dt * f.sp;
        const cx = f.cx + Math.cos(f.a) * f.r, cz = f.cz + Math.sin(f.a) * f.r, heading = f.a + Math.PI / 2;
        turn.setFromAxisAngle(up, -heading + Math.PI / 2);
        for (let j = 0; j < f.birds.length; j++) {
          const b = f.birds[j];
          b.g.visible = showBirds;
          if (!showBirds) continue;
          const o = offset.copy(b.off).applyQuaternion(turn);
          b.g.position.set(cx + o.x, f.y + b.off.y + Math.sin(t * 0.8 + b.ph) * 0.3, cz + o.z); b.g.rotation.y = -heading + Math.PI;
          const flap = Math.sin(t * 9 + b.ph) * 0.6; b.l.rotation.z = flap; b.r.rotation.z = -flap; } }
    },
  };
}
