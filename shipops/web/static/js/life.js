// Ambient life for the War Room: military traffic on the roads (patrol jeeps, supply and fuel trucks, an APC, now
// and then a tank; lamps on at night and in rain), a utility helicopter that flies out over each deploy and lands
// again, and birds over the valley by day.
import * as THREE from "/static/vendor/three.module.min.js";
import { kit } from "/static/js/buildings.js";
import { VEHICLES, vehicleLights, PAINT } from "/static/js/models.js";

const { V, pb, pcyl, pbar, profile, vcMesh, bx } = kit;
const BRIDGE = { x0: 0, x1: 9 };   // bridge deck spans the river around x = 4.5

// through routes: vehicles keep right and come in from off the map, cross the river by the bridge, take the yard road
// and the supply road, and drive off the map on the far side. No vehicle appears or vanishes in view.
const OFF = 95;   // well past what the widest zoom shows
const ROUTES = [
  [[-OFF, 2.55], [-6.45, 2.55], [-6.45, -2.45], [OFF, -2.45]],    // eastbound
  [[OFF, -1.55], [-5.55, -1.55], [-5.55, 3.45], [-OFF, 3.45]],    // westbound
].map((pts) => { const segs = []; let L = 0;
  for (let i = 1; i < pts.length; i++) { const [x0, z0] = pts[i - 1], [x1, z1] = pts[i], len = Math.hypot(x1 - x0, z1 - z0); segs.push({ x0, z0, x1, z1, len, at: L, yaw: Math.atan2(x1 - x0, z1 - z0) }); L += len; }
  return { segs, len: L }; });
const pointOn = (r, d) => { const s = r.segs.find((q) => d <= q.at + q.len) || r.segs[r.segs.length - 1], k = Math.min(1, (d - s.at) / s.len);
  return { x: s.x0 + (s.x1 - s.x0) * k, z: s.z0 + (s.z1 - s.z0) * k, yaw: s.yaw, toTurn: s.at + s.len - d, last: s === r.segs[r.segs.length - 1] }; };
// what drives around: [model, paint, top speed]
const FLEET = [["jeep", PAINT.olive, 2.5], ["truck", PAINT.olive, 1.8], ["jeep-gun", PAINT.sandD, 2.3], ["truck-crates", PAINT.oliveD, 1.7], ["apc", PAINT.olive, 1.5],
  ["truck-fuel", PAINT.olive, 1.6], ["jeep", PAINT.greyD, 2.6], ["tank", PAINT.olive, 1.0], ["truck", PAINT.sandD, 1.8],
  ["jeep", PAINT.sandD, 2.4], ["truck-crates", PAINT.olive, 1.7], ["apc", PAINT.sandD, 1.5], ["truck-fuel", PAINT.oliveD, 1.6], ["jeep-gun", PAINT.olive, 2.3]];
const UNIT_MARK = 0xb9b69a;   // stencil grey: ambient traffic belongs to no project

export function helicopter() {
  const g = new THREE.Group(), body = new THREE.Group(), o = PAINT.olive, od = PAINT.oliveD, d = PAINT.steel; g.add(body);
  const P = [profile([[-0.62, 0.34], [-0.7, 0.66], [-0.5, 0.98], [0.3, 0.98], [0.62, 0.8], [0.9, 0.52], [0.84, 0.34], [0.55, 0.24], [-0.4, 0.24]], 0.62, o),
    pb(0.4, 0.17, 0.74, 0, 1.06, -0.12, od), pcyl(0.05, 0.05, 0.12, -0.14, 1.06, -0.52, d, 6, "z"), pcyl(0.05, 0.05, 0.12, 0.14, 1.06, -0.52, d, 6, "z"),
    profile([[-2.25, 0.8], [-2.45, 1.38], [-2.28, 1.38], [-1.95, 0.8]], 0.05, o), pb(0.66, 0.03, 0.2, 0, 0.84, -1.85, o),
    pb(0.012, 0.3, 0.4, -0.315, 0.56, -0.2, od), pb(0.012, 0.3, 0.4, 0.315, 0.56, -0.2, od),
    pb(0.04, 0.04, 1.3, -0.36, 0.05, 0.05, d), pb(0.04, 0.04, 1.3, 0.36, 0.05, 0.05, d)];
  const boom = new THREE.CylinderGeometry(0.06, 0.15, 1.62, 7); boom.rotateX(-Math.PI / 2); boom.translate(0, 0.78, -1.45); P.push(kit.paint(boom, o));
  for (const x of [-1, 1]) for (const z of [0.42, -0.3]) P.push(pbar(V(x * 0.36, 0.05, z), V(x * 0.25, 0.27, z), 0.035, d));
  P.push(pcyl(0.04, 0.04, 0.2, 0, 1.22, -0.05, d, 6), pb(0.012, 0.1, 0.5, -0.317, 0.82, -0.2, UNIT_MARK), pb(0.012, 0.1, 0.5, 0.317, 0.82, -0.2, UNIT_MARK));
  body.add(vcMesh(P));
  const glassM = new THREE.MeshStandardMaterial({ color: 0x2c3e4a, metalness: 0.85, roughness: 0.14 });
  const ws = bx(0.5, 0.34, 0.014, 0, 0, 0); ws.rotateX(-0.72); ws.translate(0, 0.74, 0.7);
  const glass = new THREE.Mesh(kit.merge([ws, bx(0.012, 0.2, 0.28, -0.313, 0.72, 0.3), bx(0.012, 0.2, 0.28, 0.313, 0.72, 0.3), bx(0.4, 0.014, 0.2, 0, 0.42, 0.74)]), glassM); body.add(glass);
  const rotor = new THREE.Group(); rotor.position.set(0, 1.33, -0.05); body.add(rotor);
  const bladeM = new THREE.MeshStandardMaterial({ color: 0x1c1d1e, roughness: 0.7 });
  const blades = new THREE.Mesh(kit.merge([0, 1, 2, 3].map((i) => bx(0.12, 0.018, 2.35, 0, 0, 1.25, 0).rotateY((i * Math.PI) / 2)).concat([new THREE.CylinderGeometry(0.09, 0.09, 0.06, 8)])), bladeM); blades.castShadow = true; rotor.add(blades);
  // a faint disc when the rotor is at speed (the eye cannot follow the blades)
  const disc = new THREE.Mesh(new THREE.CircleGeometry(2.45, 28), new THREE.MeshBasicMaterial({ color: 0x15171a, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide })); disc.rotation.x = -Math.PI / 2; rotor.add(disc);
  const tailRotor = new THREE.Group(); tailRotor.position.set(0.09, 1.22, -2.33); body.add(tailRotor);
  tailRotor.add(new THREE.Mesh(kit.merge([bx(0.02, 0.62, 0.07, 0, 0, 0), bx(0.02, 0.07, 0.62, 0, 0, 0)]), bladeM));
  const strobe = new THREE.Mesh(new THREE.SphereGeometry(0.045, 6, 4), new THREE.MeshStandardMaterial({ color: 0x330000, emissive: 0xff3020, emissiveIntensity: 0 })); strobe.position.set(0, 0.2, -0.2); body.add(strobe);
  const search = new THREE.Mesh(new THREE.ConeGeometry(1.2, 6, 16, 1, true), new THREE.MeshBasicMaterial({ color: 0xeaf2ff, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, fog: false }));
  search.position.set(0, -2.6, 0.6); body.add(search);
  g.traverse((m) => { if (m.isMesh && m !== search && m !== disc) m.castShadow = true; });
  return { g, body, rotor, tailRotor, strobe, search, disc };
}

// landing pad: octagonal slab, painted circle and H, edge lamps that come on at night
export function helipad() {
  const g = new THREE.Group(), P = [pcyl(1.5, 1.6, 0.14, 0, 0.07, 0, 0x55584f, 8)];
  const ring = new THREE.RingGeometry(1.0, 1.1, 32); ring.rotateX(-Math.PI / 2); ring.translate(0, 0.146, 0); P.push(kit.paint(ring, 0xd9d4c2));
  P.push(pb(0.1, 0.012, 0.8, -0.26, 0.146, 0, 0xd9d4c2), pb(0.1, 0.012, 0.8, 0.26, 0.146, 0, 0xd9d4c2), pb(0.52, 0.012, 0.1, 0, 0.146, 0, 0xd9d4c2));
  const slab = vcMesh(P, { shadow: false }); g.add(slab);
  const lampM = new THREE.MeshStandardMaterial({ color: 0x33300a, emissive: 0xffe08a, emissiveIntensity: 0 });
  g.add(new THREE.Mesh(kit.merge(Array.from({ length: 8 }, (_, i) => bx(0.07, 0.05, 0.07, Math.cos((i + 0.5) * Math.PI / 4) * 1.38, 0.165, Math.sin((i + 0.5) * Math.PI / 4) * 1.38))), lampM));
  return { g, lampM };
}

function bird() {
  const g = new THREE.Group(), m = new THREE.MeshBasicMaterial({ color: 0x34363a, side: THREE.DoubleSide });
  const wing = () => { const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0.05, 0, 0, -0.07, 0.3, 0, -0.03], 3)); return new THREE.Mesh(geo, m); };
  const l = wing(), r = wing(); r.scale.x = -1; g.add(l, r);
  const body = new THREE.Mesh(new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute([0.025, 0, 0.1, -0.025, 0, 0.1, 0, 0, -0.14], 3)), m); g.add(body);
  return { g, l, r };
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

export function createLife(scene, { groundAt, sound }) {
  const laneY = (x) => (x > BRIDGE.x0 && x < BRIDGE.x1 ? 0.2 : -0.12);
  const cars = FLEET.map(([kind, color, max]) => {
    const rig = VEHICLES[kind](UNIT_MARK, { color }), g = rig.root; g.scale.setScalar(0.86);
    // headlights: a soft pool of light on the road ahead (not a solid beam in the air)
    const beam = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 2.6), new THREE.MeshBasicMaterial({ map: beamTex(), color: 0xfff0c8, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, fog: false }));
    beam.rotation.x = -Math.PI / 2; beam.position.set(0, 0.04, rig.length / 2 + 1.25); beam.renderOrder = 2; g.add(beam);
    scene.add(g); return { rig, g, beam, top: max, gap: rig.length * 0.86 + 0.7 };
  });
  function place(c, first) {
    // first time: spread out along the routes; after that: wait a moment off the map, then drive in from the edge
    c.route = ROUTES[cars.indexOf(c) % ROUTES.length];
    c.d = first ? Math.random() * c.route.len * 0.95 : 0; c.wait = first ? 0 : Math.random() * 14;
    c.speed = first ? c.top * 0.8 : c.top * 0.8; c.max = c.top * (0.85 + Math.random() * 0.3);
    const p = pointOn(c.route, c.d); c.g.rotation.y = p.yaw; c.g.position.set(p.x, laneY(p.x), p.z);
  }
  for (const c of cars) place(c, true);

  // helicopter: parked on a pad next to the core base, flies out over each deploy
  const padAt = new THREE.Vector3(-1.2, 0, -8.5); padAt.y = groundAt(padAt.x, padAt.z);
  const pad = helipad(); pad.g.position.copy(padAt); scene.add(pad.g);
  const heli = helicopter(); heli.g.position.copy(padAt).add(new THREE.Vector3(0, 0.15, 0)); heli.g.rotation.y = -0.8; heli.g.scale.setScalar(0.8); scene.add(heli.g);
  const H = { state: "parked", spin: 0, t: 0, target: null, angle: 0, alt: 0 };

  const flocks = [0, 1].map((f) => { const birds = Array.from({ length: 6 }, (_, i) => { const b = bird(); scene.add(b.g); return { ...b, off: new THREE.Vector3((i % 2 ? 1 : -1) * Math.ceil(i / 2) * 0.5, Math.random() * 0.2, -Math.ceil(i / 2) * 0.5), ph: Math.random() * 6 }; });
    return { birds, cx: f ? 24 : -26, cz: f ? -2 : 14, r: 15 + f * 6, a: Math.random() * 6, y: 11 + f * 2, sp: 0.12 + f * 0.04 }; });

  return {
    cars,
    deploy(at) { if (H.state === "parked") { H.state = "spinup"; H.t = 0; H.target = at.clone(); } else H.target = at.clone(); },
    update(t, dt, { night, wet, mist = 0 }) {
      const lights = Math.max(night, wet ? 0.7 : 0, mist * 0.7);
      vehicleLights.head.emissiveIntensity = 0.15 + lights * 1.6; vehicleLights.tail.emissiveIntensity = 0.3 + lights * 1.8; pad.lampM.emissiveIntensity = lights * 2.5;
      for (const c of cars) {
        if (c.wait > 0) { c.wait -= dt; continue; }
        const p0 = pointOn(c.route, c.d);
        const ahead = cars.some((o) => o !== c && o.route === c.route && o.wait <= 0 && o.d > c.d && o.d - c.d < c.gap + o.gap * 0.5)   // keep distance
          || (c.d < 1 && cars.some((o) => o !== c && o.route === c.route && o.wait <= 0 && o.d >= c.d && o.d - c.d < c.gap + o.gap));
        const corner = !p0.last && p0.toTurn < 2.2 ? 0.45 : 1;                                   // slow down for the turns
        const want = ahead ? 0 : c.max * (wet ? 0.7 : 1) * corner;
        c.speed += Math.max(-4 * dt, Math.min(1.5 * dt, want - c.speed));
        c.d += c.speed * dt;
        if (c.d >= c.route.len) { place(c, false); continue; }
        const p = pointOn(c.route, c.d); c.g.position.set(p.x, laneY(p.x), p.z);
        let dy = p.yaw - c.g.rotation.y; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); c.g.rotation.y += dy * Math.min(1, dt * 5);   // steer round the corner
        c.rig.update(dt, c.speed); c.beam.material.opacity = lights * 0.55;
      }
      // helicopter
      H.t += dt; const hg = heli.g, base = padAt.y + 0.15;
      if (H.state === "spinup") { H.spin = Math.min(1, H.spin + dt * 0.5); if (H.spin >= 1) { H.state = "climb"; H.t = 0; if (sound) sound.play("radio"); } }
      if (H.state === "climb") { H.alt = Math.min(6, H.alt + dt * 1.6); hg.position.y = base + H.alt; if (H.alt >= 6) { H.state = "fly"; H.t = 0; } }
      if (H.state === "fly" || H.state === "orbit" || H.state === "home") {
        const goal = H.state === "home" ? padAt.clone().setY(base + 6)
          : H.state === "orbit" ? H.target.clone().add(new THREE.Vector3(Math.cos(H.angle) * 5, 0, Math.sin(H.angle) * 5)).setY(H.target.y + 6) : H.target.clone().setY(H.target.y + 6);
        if (H.state === "orbit") { H.angle += dt * 0.5; if (H.t > 12) { H.state = "home"; H.t = 0; } }
        const d = goal.clone().sub(hg.position), dist = d.length(), v = Math.min(4, dist * 1.2);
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
      // birds circle by day, roost at night
      for (const f of flocks) { f.a += dt * f.sp; const cx = f.cx + Math.cos(f.a) * f.r, cz = f.cz + Math.sin(f.a) * f.r, heading = f.a + Math.PI / 2;
        for (const b of f.birds) { b.g.visible = night < 0.5 && !wet; const o = b.off.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), -heading + Math.PI / 2);
          b.g.position.set(cx + o.x, f.y + b.off.y + Math.sin(t * 0.8 + b.ph) * 0.3, cz + o.z); b.g.rotation.y = -heading + Math.PI;
          const flap = Math.sin(t * 9 + b.ph) * 0.6; b.l.rotation.z = flap; b.r.rotation.z = -flap; } }
    },
  };
}
