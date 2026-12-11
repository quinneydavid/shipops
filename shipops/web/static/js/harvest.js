// Harvesters: one per project with a running agent session. Each drives from its base to the token field (amber =
// Claude subscription, blue = local GPU / API models via OpenCode), harvests with a spinning collector drum while
// the crystal cluster it works on is worn down (it regrows), drives back along the roads and over the bridge, and
// unloads into the project's token silo. Driving uses the same steering as the other vehicles; height follows the
// ground. The machine is an engineer-corps hauler: sand paint, hazard-striped drum guard, amber work lamp.
import * as THREE from "/static/vendor/three.module.min.js";
import { kit } from "/static/js/buildings.js";
import { Mover, wheelSet, vehicleLights, PAINT } from "/static/js/models.js";

const { V, pb, pcyl, pbar, vcMesh, bx } = kit;
const loadMats = new Map();   // one glowing-load material per resource colour
const loadMat = (glow) => loadMats.get(glow) || loadMats.set(glow, new THREE.MeshStandardMaterial({ color: new THREE.Color(glow).multiplyScalar(0.7), emissive: glow, emissiveIntensity: 0.4, roughness: 0.3, flatShading: true })).get(glow);

export function harvesterModel(team, glow) {
  const g = new THREE.Group(), body = new THREE.Group(), s = PAINT.sand, sd = PAINT.sandD, d = PAINT.steel; g.add(body);
  const P = [pb(0.84, 0.16, 1.86, 0, 0.34, -0.06, d),
    // open hopper: floor, four walls with ribs and a rim, so the load inside shows
    pb(0.9, 0.05, 1.04, 0, 0.44, -0.3, sd), pb(0.9, 0.44, 0.05, 0, 0.66, 0.2, s), pb(0.9, 0.44, 0.05, 0, 0.66, -0.8, s), pb(0.05, 0.44, 1.04, -0.43, 0.66, -0.3, s), pb(0.05, 0.44, 1.04, 0.43, 0.66, -0.3, s),
    pb(0.96, 0.04, 0.07, 0, 0.89, 0.2, sd), pb(0.96, 0.04, 0.07, 0, 0.89, -0.8, sd), pb(0.07, 0.04, 1.1, -0.44, 0.89, -0.3, sd), pb(0.07, 0.04, 1.1, 0.44, 0.89, -0.3, sd),
    // armoured cab with a roof rack, exhaust stack, tool box
    pb(0.72, 0.4, 0.44, 0, 0.64, 0.5, s), pb(0.76, 0.04, 0.5, 0, 0.86, 0.5, sd), pb(0.6, 0.06, 0.2, 0, 0.45, 0.78, sd), pcyl(0.035, 0.035, 0.5, -0.3, 0.98, 0.26, d, 6), pb(0.2, 0.14, 0.3, 0.33, 0.46, 0.5, d),
    pb(0.012, 0.14, 0.22, -0.362, 0.6, 0.5, team), pb(0.012, 0.14, 0.22, 0.362, 0.6, 0.5, team),
    // arms and the guard over the drum, hazard striped
    pb(0.06, 0.07, 0.56, -0.5, 0.38, 0.92, d), pb(0.06, 0.07, 0.56, 0.5, 0.38, 0.92, d), pb(1.06, 0.05, 0.16, 0, 0.56, 1.12, d)];
  for (const z of [-0.68, -0.49, -0.3, -0.11, 0.08]) P.push(pb(0.02, 0.4, 0.035, -0.458, 0.66, z, sd), pb(0.02, 0.4, 0.035, 0.458, 0.66, z, sd));
  for (let i = 0; i < 8; i++) P.push(pb(0.132, 0.07, 0.02, -0.462 + i * 0.132, 0.585, 1.205, i % 2 ? PAINT.hazard : 0x1c1c1c));
  body.add(vcMesh(P));
  body.add(new THREE.Mesh(kit.merge([bx(0.6, 0.13, 0.012, 0, 0.71, 0.724), bx(0.012, 0.13, 0.24, -0.363, 0.73, 0.52), bx(0.012, 0.13, 0.24, 0.363, 0.73, 0.52)]), new THREE.MeshStandardMaterial({ color: 0x2c3e4a, metalness: 0.85, roughness: 0.14 })));
  body.add(new THREE.Mesh(kit.merge([bx(0.09, 0.06, 0.02, -0.26, 0.5, 0.885), bx(0.09, 0.06, 0.02, 0.26, 0.5, 0.885)]), vehicleLights.head));
  // the load: a heap of rough crystal chunks that rises in the hopper (scale.y 0..1, base on the hopper floor)
  const chunks = []; let seed = 7; const r = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 16; i++) { const c = new THREE.IcosahedronGeometry(0.13 + r() * 0.09, 0); c.rotateX(r() * 3); c.rotateY(r() * 3); c.translate((r() - 0.5) * 0.6, 0.12 + r() * 0.32, (r() - 0.5) * 0.76); chunks.push(c); }
  const load = new THREE.Mesh(kit.merge(chunks), loadMat(glow)); load.position.set(0, 0.46, -0.3); load.scale.y = 0.05; body.add(load);
  // collector drum on the arms at the front
  const drum = new THREE.Group(); drum.position.set(0, 0.3, 1.14); body.add(drum);
  const D = [pcyl(0.17, 0.17, 0.94, 0, 0, 0, PAINT.greyD, 10, "x")];
  for (let i = 0; i < 6; i++) { const a = (i / 6) * Math.PI * 2, t = bx(0.9, 0.05, 0.09, 0, 0, 0.19); t.rotateX(a); D.push(kit.paint(t, 0x9aa0a6)); }
  drum.add(vcMesh(D));
  const wh = wheelSet([-0.62, 0, 0.56].flatMap((z) => [[-0.46, z], [0.46, z]]), 0.18, 0.15, PAINT.sandD); g.add(wh.mesh);
  const beacon = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.05, 0.07, 8), new THREE.MeshStandardMaterial({ color: 0x332000, emissive: 0xffa020, emissiveIntensity: 0 })); beacon.position.set(0.24, 0.915, 0.5); body.add(beacon);
  return { g, body, drum, load, beacon, roll: wh.roll, setLoad(k) { load.scale.y = Math.max(0.05, Math.min(1, k)); load.visible = k > 0.06; } };
}

export function createHarvesters(scene, world, { team, puff }) {
  const fleet = new Map();   // project name -> harvester
  const target = (h) => h.leg === "out" ? h.path[h.i] : h.back[h.i];
  const fieldOf = (p) => (p.harness === "opencode" ? "local" : "claude");
  const spotIn = (key) => world.fields[key].clone().add(new THREE.Vector3((Math.random() - 0.5) * 2.2, 0, (Math.random() - 0.5) * 2.2));   // the working area inside the ring of crystals
  function spawn(p, node) {
    const glow = p.harness === "opencode" ? 0x4da6e8 : 0xf2a93b, m = harvesterModel(team(p), glow);
    const spot = spotIn(fieldOf(p));
    // home = just inside the base's gate; every trip is planned by the world (gate, ramp, roads, bridge): no walls
    const home = (world.gates[node.zone] || world.gates.core).clone();
    m.g.position.set(home.x, world.heightAt(home.x, home.z), home.z);
    scene.add(m.g);
    // a small sideways lane per harvester and a staggered start, so two from one base don't drive on top of each other
    const lane = new THREE.Vector3((fleet.size % 3 - 1) * 0.45, 0, ((fleet.size + 1) % 2 - 0.5) * 0.45);
    const plan = (a, b) => world.route(a, b).map((w, i, all) => (i < all.length - 1 ? w.clone().add(lane) : w));
    const h = { p, node, m, glow, mover: new Mover(m.g, { maxSpeed: 1.5, accel: 1.1, turn: 1.6, brake: 1.2 }), leg: "unload",
                path: plan(home, spot), back: plan(spot, home), i: 0, work: 1 + fleet.size * 7, home, spot, plan, cargo: 0.05 };
    fleet.set(p.name, h);
  }
  function retire(name) { const h = fleet.get(name); if (!h) return; scene.remove(h.m.g); fleet.delete(name); }

  return {
    sync(projects, nodes) {
      const want = new Set(projects.filter((p) => p.state === "active" && (p.agents || 0) > 0 && nodes.has(p.name)).slice(0, 8).map((p) => p.name));
      for (const name of [...fleet.keys()]) if (!want.has(name)) retire(name);
      for (const p of projects) if (want.has(p.name) && !fleet.has(p.name)) spawn(p, nodes.get(p.name));
    },
    update(t, dt) {
      for (const h of fleet.values()) {
        const { m } = h;
        if (h.leg === "harvest" || h.leg === "unload") {
          h.work -= dt; m.drum.rotation.x += dt * (h.leg === "harvest" ? 9 : 0);
          m.beacon.material.emissiveIntensity = Math.sin(t * 8) > 0 ? 3 : 0.2;
          if (h.leg === "harvest") {
            h.cargo = Math.min(1, h.cargo + dt * 0.12); m.setLoad(h.cargo);
            const cr = h.crystal; if (cr) cr.userData.level = Math.max(0.25, (cr.userData.level ?? 1) - dt * 0.085);   // worn down while it is worked
            if (Math.random() < dt * 3) puff(m.g.position.clone().add(new THREE.Vector3(0, 0.3, 0)).addScaledVector(new THREE.Vector3(Math.sin(m.g.rotation.y), 0, Math.cos(m.g.rotation.y)), 1.2), Math.random() < 0.5 ? h.glow : 0xb8a888, 0.3, 0.3);
            if (h.work <= 0) { h.leg = "back"; h.i = 0; }
          } else {
            h.cargo = Math.max(0.05, h.cargo - dt * 0.4); m.setLoad(h.cargo);
            if (h.node.fill) h.node.fill.material.emissiveIntensity = 1.5 + Math.sin(t * 10) * 0.8;
            if (h.work <= 0) { if (h.node.fill) h.node.fill.material.emissiveIntensity = 1.5; h.leg = "out"; h.i = 0;
              h.spot = spotIn(fieldOf(h.p));
              h.path = h.plan(h.home, h.spot); h.back = h.plan(h.spot, h.home); }
          }
          continue;
        }
        m.beacon.material.emissiveIntensity = 0;
        const goal = target(h), arrived = h.mover.step(goal, dt);
        m.g.position.y += (world.heightAt(m.g.position.x, m.g.position.z) - m.g.position.y) * Math.min(1, dt * 4);
        m.roll(h.mover.v * dt);
        m.body.position.y = Math.sin(t * 9) * 0.01 * Math.min(1, h.mover.v);
        if (h.mover.v > 0.5 && Math.random() < dt * 4) puff(m.g.position.clone().add(new THREE.Vector3(0, 0.1, 0)), 0xb8a888, 0.4, 0.12);
        if (arrived) {
          h.i++;
          const list = h.leg === "out" ? h.path : h.back;
          if (h.i >= list.length) {
            if (h.leg === "out") {   // at the field: face the nearest crystal cluster of the right colour and start harvesting
              const want = fieldOf(h.p);
              h.crystal = world.crystals.filter((c) => c.userData.field === want).sort((a, b) => a.position.distanceTo(m.g.position) - b.position.distanceTo(m.g.position))[0];
              if (h.crystal) m.g.rotation.y = Math.atan2(h.crystal.position.x - m.g.position.x, h.crystal.position.z - m.g.position.z);
              h.leg = "harvest"; h.work = 7 + Math.random() * 3;
            } else { h.leg = "unload"; h.work = 3; }
          }
        }
      }
      // clusters regrow slowly (the world draws them at their level)
      for (const c of world.crystals) if ((c.userData.level ?? 1) < 1) c.userData.level = Math.min(1, c.userData.level + dt * 0.012);
    },
    get count() { return fleet.size; },
    _fleet: () => fleet.entries(),   // for the simulation check page
  };
}
