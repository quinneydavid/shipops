// People who walk between a project's hall and its apron. Every figure of one
// kind shares a set of instanced meshes, so more bases add no draw calls.
// Positions are local to the project and follow it to a new lot.
import * as THREE from "/static/vendor/three.module.min.js";

const RATE = 20, PACE = .62, UP = new THREE.Vector3(0, 1, 0);
export const FLOOR = .045, BODY_Z = -.44;
// Two parallel tracks fit between the hall steps and the drones. Engineers
// work on the inner one and everybody walks past on the outer one.
export const LANE = 1.08, AISLE = 1.34;

// The way out of each hall, in metres from its centre.
const DOORS = { Hydro: -5.97, Command: -1.3, Archive: -4.37, Hangar: -.8, Observatory: -1.74 };
const DOOR = { width: 1.24, height: .72, step: .24 };

// Sample each clip once, then let every figure pick a frame.
function bake(model, names) {
  const rig = model.scene.clone(true), mixer = new THREE.AnimationMixer(rig), limbs = [], clips = {};
  rig.updateMatrixWorld(true);
  rig.traverse(o => { if (o.isMesh) limbs.push(o); });
  for (const name of names) {
    const clip = model.clips.find(c => c.name.split("|").pop() === name);
    if (!clip) return null;
    const count = Math.max(1, Math.round(clip.duration * RATE)), frames = [];
    mixer.stopAllAction();
    mixer.clipAction(clip).reset().play();
    for (let i = 0; i < count; i++) {
      mixer.setTime(Math.min(i / RATE, clip.duration - .001));
      rig.updateMatrixWorld(true);
      frames.push(limbs.map(o => o.matrixWorld.clone()));
    }
    clips[name] = frames;
  }
  mixer.stopAllAction();
  return { limbs, clips };
}

export function instances(scene, geometry, material, limit, name, shadow = false) {
  const mesh = new THREE.InstancedMesh(geometry, material, limit);
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  mesh.frustumCulled = false;
  mesh.castShadow = mesh.receiveShadow = shadow;
  mesh.count = 0;
  mesh.visible = false;
  mesh.name = name;
  scene.add(mesh);
  return mesh;
}
export function flush(mesh, count) {
  mesh.count = count;
  mesh.visible = count > 0;
  if (count) mesh.instanceMatrix.needsUpdate = true;
}

export function createFootmen(scene, model, { name, clips, size, low, limit = 48, load }) {
  const baked = model && bake(model, clips);
  if (!baked) return null;
  const meshes = baked.limbs.map(o => instances(scene, o.geometry, o.material, limit, name, !low));
  const height = model.scale * size;
  const base = new THREE.Matrix4(), pose = new THREE.Matrix4(), turn = new THREE.Quaternion(),
    at = new THREE.Vector3(), scale = new THREE.Vector3();
  return { height, limit,
    seconds: clip => baked.clips[clip].length / RATE,
    draw(figures) {
      let count = 0, loaded = 0;
      for (const f of figures) {
        if (count === limit) break;
        const frames = baked.clips[f.clip], k = Math.floor(f.t * RATE);
        const frame = frames[f.once ? Math.min(k, frames.length - 1) : k % frames.length];
        const s = f.n.g.scale.x;
        at.copy(f.n.g.position);
        at.x += f.x * s; at.y += f.y * s; at.z += f.z * s;
        base.compose(at, turn.setFromAxisAngle(UP, f.yaw), scale.setScalar(height * s));
        for (let i = 0; i < meshes.length; i++) {
          const carried = baked.limbs[i].name === load;
          if (carried && !f.loaded) continue;
          meshes[i].setMatrixAt(carried ? loaded : count, pose.multiplyMatrices(base, frame[i]));
        }
        if (f.loaded) loaded++;
        count++;
      }
      for (let i = 0; i < meshes.length; i++) flush(meshes[i], baked.limbs[i].name === load ? loaded : count);
    } };
}

const turnTo = (f, yaw, dt) => {
  const d = Math.atan2(Math.sin(yaw - f.yaw), Math.cos(yaw - f.yaw));
  f.yaw += THREE.MathUtils.clamp(d, -dt * 7, dt * 7);
};
export function play(f, clip, once = false) {
  if (f.clip === clip && f.once === once) return;
  f.clip = clip; f.once = once; f.t = 0;
}
// Follow the path at a walking pace for the size of the figure.
export function walk(f, dt) {
  let step = PACE * dt;
  while (f.path.length) {
    const [x, z] = f.path[0], dx = x - f.x, dz = z - f.z, d = Math.hypot(dx, dz);
    if (d > .001) turnTo(f, Math.atan2(dx, dz), dt);
    if (d > step) { f.x += dx / d * step; f.z += dz / d * step; break; }
    f.x = x; f.z = z; step -= d;
    f.path.shift();
  }
  ground(f);
  return !f.path.length;
}
export const face = turnTo;
// The hall stands on a low slab with one step down to the apron.
function ground(f) {
  const s = f.n.body.scale.x, inside = Math.min(7 * s - Math.abs(f.x), 5 * s - Math.abs(f.z - BODY_Z));
  f.y = FLOOR + DOOR.step * s * THREE.MathUtils.smoothstep(inside, -.04, .02);
}

export function createDoorways(scene, models, limit = 64) {
  const plane = new THREE.PlaneGeometry(1, 1).translate(0, .5, 0);
  const mesh = instances(scene, plane, new THREE.MeshBasicMaterial({ color: 0x07090a }), limit, "Doorways");
  const states = new Map(), walkers = new Map(), fronts = new Map(), ray = new THREE.Raycaster();
  const matrix = new THREE.Matrix4(), at = new THREE.Vector3(), size = new THREE.Vector3(), still = new THREE.Quaternion();
  // Find the real door face once per design. The hangar bay is always open.
  function front(n) {
    const role = n.role.model;
    if (!fronts.has(role)) {
      const x = DOORS[role] ?? 0, hall = plain(models, role);
      ray.set(at.set(x, 1.3, 12), new THREE.Vector3(0, 0, -1));
      const hit = ray.intersectObject(hall, true)[0];
      fronts.set(role, { x, z: hit ? hit.point.z : 4, open: role === "Hangar" });
    }
    return fronts.get(role);
  }
  function exit(n) {
    const d = front(n), s = n.body.scale.x, x = d.x * s, z = BODY_Z + d.z * s;
    // Start behind the closed door, or at the back of the open bay.
    return { x, inside: d.open ? BODY_Z - 3 * s : z - .2, front: z, open: d.open };
  }
  // One person at a time crosses the strip in front of each hall. Everybody
  // else stands clear of it, so nobody has to walk through anybody.
  function pass(f) {
    const name = f.n.p.name, walker = walkers.get(name);
    if (walker && walker !== f) return false;
    walkers.set(name, f);
    return true;
  }
  function yields(f) {
    for (const [name, walker] of walkers) if (walker === f) walkers.delete(name);
  }
  return { exit, pass, yields, free: n => !walkers.has(n.p.name),
    // A figure asks for its door each frame it stands near it.
    hold(f) {
      const d = exit(f.n);
      if (d.open || Math.abs(f.x - d.x) > .12 || f.z > d.front + .3) return 1;
      let state = states.get(f.n);
      if (!state) states.set(f.n, state = { open: 0 });
      state.held = true;
      return state.open;
    },
    update(dt) {
      let count = 0;
      for (const [n, state] of states) {
        state.open = THREE.MathUtils.clamp(state.open + (state.held ? dt : -dt) * 2.6, 0, 1);
        state.held = false;
        if (!state.open || !n.g.parent) { states.delete(n); continue; }
        // A steel frame has no wall to open yet.
        if (n.frame || count === limit) continue;
        const d = front(n), s = n.body.scale.x, g = n.g.scale.x;
        at.set(d.x * s, FLOOR + DOOR.step * s, BODY_Z + (d.z + .03) * s).multiplyScalar(g).add(n.g.position);
        size.set(DOOR.width * s * g, DOOR.height * state.open * g, 1);
        mesh.setMatrixAt(count++, matrix.compose(at, still, size));
      }
      flush(mesh, count);
    } };
}

// The finished hall of a design with its catalogue offset removed, in Blender
// metres. A base cannot supply it: during construction it holds a bare frame.
export function plain(models, role) {
  const hall = (models.bases.get(role) || models.bases.get("Hydro"))[0].scene.clone(true);
  hall.position.set(0, 0, 0);
  hall.updateMatrixWorld(true);
  return hall;
}

// The crew's drones hover at head height over the route to the table. They
// rise for anyone walking up to them (crew.js).
export function clearAir(figures) {
  for (const f of figures) if (f.path.length)
    for (const w of f.n.workers.children)
      if (w.userData.drone && Math.hypot(w.position.x - f.x, w.position.z - f.z) < .9) w.userData.above = .3;
}
