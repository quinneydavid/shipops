// The moving front line across the old battlefield. Its place follows a week
// of finished checks: more passed commits push it west, more failed ones east.
// A merge conflict sends one pair from each side onto the ground between them.
// Without a reading the line stays where it is, unlit, and nobody fires.
import * as THREE from "/static/vendor/three.module.min.js";
import { ROWS, STEPS, laneX } from "/static/js/front.js";
import { bake } from "/static/js/squads.js";

export const HUMAN = "#66ead1", MACHINE = "#c58bff";
// Offsets along a lane from the middle of the contested ground, +x is human.
export const LAYOUT = { works: 2.6, post: 3.2, mast: 4.2, scrap: -2.6, nest: -3.45, spire: -4.3, attack: 1.4, assault: -1.45, flank: .85 };
const DOWN = 3.5, BURIED = -3.6, HOLD = 30, CUE = 6, RATE = 20;
const PACE = { human: .62, machine: .7 }, FOLLOW = 1.9;
const FIRST = [1, 2, 0, 3];        // skirmishes fill the middle of the line first
const count = v => Number.isSafeInteger(v) && v >= 0;

// The share of passed commits picks one of five lines, west for a clean week.
// A small margin stops one more result from moving the line back and forth.
export function lineFor(week, now) {
  if (!week || !count(week.passed) || !count(week.failed) || week.passed + week.failed === 0) return null;
  const at = (STEPS - 1) * week.passed / (week.passed + week.failed);
  return now != null && Math.abs(at - now) < .6 ? now : Math.round(at);
}

// Wide enough for the longest project name, so nothing is cut off.
export function banner(text, colour = "#ffbb4f") {
  const c = document.createElement("canvas"), x = c.getContext("2d"), font = "bold 44px system-ui, sans-serif";
  x.font = font;
  const width = Math.ceil(x.measureText(text).width) + 40;
  c.width = width; c.height = 72;
  x.font = font; x.textAlign = "center"; x.textBaseline = "middle"; x.lineJoin = "round";
  x.lineWidth = 9; x.strokeStyle = "rgba(5,6,5,.85)"; x.strokeText(text, width / 2, 37);
  x.fillStyle = colour; x.fillText(text, width / 2, 37);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, transparent: true, fog: false }));
  s.scale.set(.0095 * width, .0095 * 72, 1); s.renderOrder = 10; s.visible = false; s.layers.set(1);
  return s;
}

export function createFrontline(scene, models, { terrain, wrecks, tracer, puff, low }) {
  const kit = models.frontline, g = new THREE.Group();
  g.name = "Front line";
  const squads = kit && models.soldier && models.robotPC && [bake(models.soldier), bake(models.robotPC)];
  const ready = !!(squads?.[0] && squads[1]);
  const center = new THREE.Vector3(laneX(-15.3, 2), -.4, -15.3);
  const rows = ROWS.map((z, i) => ({ i, z, step: 2, next: 2, wait: 0, built: 1, line: 2, contest: null, firing: false, stand: 0, sign: null }));
  const site = { g, rows, figures: [], center, view: new THREE.Vector3(-41, 0, -5), ready, shots: 0, step: 2, goal: 2, lit: false, hold: 0, cue: 0,
    get focus() { return ready && site.cue > 0; }, sync, update, chart, middle };
  function middle(row, step = row.step) { return laneX(row.z, step); }
  if (!ready) return site;

  const sphere = new THREE.Sphere(new THREE.Vector3(-50, 0, -15), 24), pose = new THREE.Object3D(), matrix = new THREE.Matrix4();
  pose.rotation.order = "YXZ";
  function instanced(geometry, material, n, shadow) {
    const m = new THREE.InstancedMesh(geometry, material, n);
    m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    m.boundingSphere = sphere;
    m.castShadow = shadow; m.receiveShadow = shadow;
    g.add(m);
    return m;
  }
  const lamps = {};
  function parts(name) {
    const out = [];
    kit.scene.getObjectByName(name).traverse(o => {
      if (!o.isMesh) return;
      if (o.material.name.endsWith("lamp")) lamps[o.material.name] = o.material;
      out.push(instanced(o.geometry, o.material, ROWS.length, !low));
      out.at(-1).name = name;
    });
    return out;
  }
  const props = Object.fromEntries(["Works", "Mast", "SearchHead", "Scrap", "Spire", "Contest"].map(k => [k, parts(k)]));
  function put(name, i) { pose.updateMatrix(); for (const m of props[name]) { m.setMatrixAt(i, pose.matrix); m.instanceMatrix.needsUpdate = true; } }
  function stand(name, row, x, z, turn, sunk) {
    // Dug into the high side, so no end hangs in the air on a slope.
    pose.position.set(x, Math.min(terrain(x, z - .9), terrain(x, z), terrain(x, z + .9)) + sunk, z);
    pose.rotation.set(0, turn, 0); pose.scale.setScalar(1);
    put(name, row.i);
  }

  // One searchlight per lane. Beams only show at night and only sweep on a reading.
  const glow = (opacity) => new THREE.MeshBasicMaterial({ color: 0xdcecff, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, fog: false, vertexColors: true });
  // Light thins out along the beam and towards the rim of the pool.
  function fade(geometry, light) {
    const p = geometry.attributes.position, colours = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) colours.fill(light(Math.hypot(p.getX(i), p.getY(i), p.getZ(i))), 3*i, 3*i + 3);
    return geometry.setAttribute("color", new THREE.BufferAttribute(colours, 3));
  }
  const beams = instanced(fade(new THREE.ConeGeometry(.15, 1, 12, 4, true).translate(0, -.5, 0).rotateZ(-Math.PI / 2), d => Math.max(0, 1 - d) ** 1.5 + .06), glow(0), ROWS.length, false);
  const pools = instanced(fade(new THREE.CircleGeometry(1, 18).rotateX(-Math.PI / 2), d => Math.max(0, 1 - d)), glow(0), ROWS.length, false);
  beams.name = "Search beam"; pools.name = "Search pool";

  // Dug earth and a machine cable join the positions, so the line reads from afar.
  const POINTS = 46, Z0 = ROWS[0] - 3.4, Z1 = ROWS.at(-1) + 3.4;
  function ribbon(width, material) {
    const index = [];
    for (let i = 0; i < POINTS - 1; i++) index.push(2*i, 2*i + 2, 2*i + 1, 2*i + 1, 2*i + 2, 2*i + 3);
    const geometry = new THREE.BufferGeometry().setIndex(index);
    geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(POINTS * 6), 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(POINTS * 6).map((_, i) => i % 3 === 1 ? 1 : 0), 3));
    geometry.boundingSphere = sphere;
    const mesh = new THREE.Mesh(geometry, material);
    mesh.receiveShadow = true; mesh.name = "Line ribbon";
    g.add(mesh);
    return { mesh, width };
  }
  const offset = { polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 };
  const trench = ribbon(.62, new THREE.MeshStandardMaterial({ color: 0x2b1f16, roughness: 1, ...offset }));
  const tape = ribbon(.12, new THREE.MeshStandardMaterial({ color: 0x3f8f80, emissive: 0x2fd0b2, emissiveIntensity: .1, roughness: .8, ...offset }));
  const cable = ribbon(.14, new THREE.MeshStandardMaterial({ color: 0x3a2154, emissive: 0x9b3bff, emissiveIntensity: .1, roughness: .6, ...offset }));
  function lineX(z, side) {
    const f = THREE.MathUtils.clamp((z - ROWS[0]) / (ROWS[1] - ROWS[0]), 0, ROWS.length - 1), i = Math.min(ROWS.length - 2, Math.floor(f)), k = f - i;
    const at = r => laneX(r.z, r.line);
    // Bow between the lanes, like ground that was dug under fire.
    return at(rows[i]) * (1 - k) + at(rows[i + 1]) * k + side + .35 * Math.sin(z * 1.9 + side);
  }
  // Nobody dug or laid cable through an old wreck: the ribbon tapers off and goes on behind it.
  const near = wrecks.filter(p => Math.abs(p.x - center.x) < 16 && p.z > Z0 - 4 && p.z < Z1 + 4);
  function room(x, z) {
    let k = 1;
    for (const p of near) k = Math.min(k, Math.max(0, (Math.hypot(p.x - x, p.z - z) - p.r) / .6));
    return k;
  }
  function draw(r, side) {
    const p = r.mesh.geometry.attributes.position;
    for (let i = 0; i < POINTS; i++) {
      const z = Z0 + (Z1 - Z0) * i / (POINTS - 1), x = lineX(z, side), wide = r.width * room(x, z);
      for (let k = 0; k < 2; k++) { const at = x + (k - .5) * wide; p.setXYZ(2*i + k, at, terrain(at, z) + .035, z); }
    }
    p.needsUpdate = true;
  }
  const trace = () => { draw(trench, LAYOUT.works + .95); draw(tape, LAYOUT.works - .55); draw(cable, LAYOUT.scrap + .6); };

  // Two defenders per side and lane. All of one side share the same meshes.
  const sides = ["human", "machine"].map((side, k) => {
    const model = k ? models.robotPC : models.soldier, baked = squads[k];
    return { side, baked, scale: k ? .46 : model.scale * .52, muzzle: k ? .3 : .27,
      batches: baked.limbs.map(o => Object.assign(instanced(o.geometry, k ? o.material : tinted(o.material), 2 * ROWS.length, !low), { name: "Line figure" })) };
  });
  function tinted(material) {
    if (material.name !== "Team") return material;
    const m = material.clone();
    m.color.set(HUMAN);
    return m;
  }
  const spot = (f, row = f.row) => {
    const at = middle(row, row.next), own = f.side === "human";
    f.goal.set(at + (row.contest ? (own ? LAYOUT.attack : LAYOUT.assault) : (own ? LAYOUT.post : LAYOUT.nest)), 0, row.z + (f.j ? 1 : -1) * LAYOUT.flank);
  };
  for (const row of rows) for (const side of ["human", "machine"]) for (let j = 0; j < 2; j++) {
    const f = { side, row, j, at: new THREE.Vector3(), goal: new THREE.Vector3(), path: [], wait: 0, yaw: 0, clip: "idle", t: j * .4 + row.i * .23, shotT: 1 };
    site.figures.push(f);
  }
  const pairs = rows.map(row => ["human", "machine"].map(side => site.figures.filter(f => f.row === row && f.side === side)));
  const face = f => { f.yaw = f.side === "human" ? -Math.PI / 2 : Math.PI / 2; };
  function settle(f) { spot(f); f.at.copy(f.goal).setY(terrain(f.goal.x, f.goal.z)); f.path.length = 0; f.wait = 0; face(f); }
  // Everybody walks through the gap in the works, one behind the other.
  function march(row) {
    for (const pair of pairs[row.i]) {
      for (const f of pair) spot(f);
      const ahead = Math.abs(pair[0].at.x - pair[0].goal.x) <= Math.abs(pair[1].at.x - pair[1].goal.x) ? 0 : 1;
      pair.forEach((f, j) => {
        f.path = [new THREE.Vector3(f.at.x, 0, row.z), new THREE.Vector3(f.goal.x, 0, row.z), f.goal];
        f.wait = j === ahead ? 0 : FOLLOW;
      });
    }
  }

  function clear(row) {
    if (row.sign) { g.remove(row.sign); row.sign.material.map?.dispose(); row.sign.material.dispose(); row.sign = null; }
    row.contest = null;
    row.firing = false;
  }
  function claim(row, name, still) {
    row.contest = name;
    row.sign = banner(name + " · merge conflict");
    g.add(row.sign);
    if (still) { row.stand = 1; for (const pair of pairs[row.i]) pair.forEach(settle); }
    else { march(row); site.cue = CUE; look(row); }
  }
  function look(row) { center.set(middle(row, row.next), -.4, row.z); }

  let started = false;
  function sync(week, projects) {
    const goal = lineFor(week, site.goal);
    site.lit = goal != null;
    // Without a reading no further step is due. A step already begun is finished.
    site.goal = goal ?? site.step;
    if (!started && goal != null) {
      site.step = goal;
      for (const row of rows) { row.step = row.next = row.line = goal; }
      for (const f of site.figures) settle(f);
      trace(); dirty = true;
    }
    const conflicts = new Map(projects.map(p => [p.name, p.prs_conflicted]));
    for (const row of rows) if (row.contest) {
      const n = conflicts.get(row.contest);
      // Unknown holds the ground and the fire. Zero, or a project that left, ends it.
      row.firing = count(n) && n > 0;
      if (!conflicts.has(row.contest) || n === 0) { clear(row); march(row); }
    }
    for (const [name, n] of conflicts) {
      if (!count(n) || !n || rows.some(r => r.contest === name)) continue;
      const free = FIRST.map(i => rows[i]).find(r => !r.contest);
      if (!free) break;
      claim(free, name, !started);
      free.firing = true;
    }
    started = true;
  }

  let dirty = true, clock = 0;
  for (const f of site.figures) settle(f);
  trace();
  const from = new THREE.Vector3(), to = new THREE.Vector3();
  function shoot(f, foe) {
    const own = f.side === "human";
    from.copy(f.at); from.y += own ? sides[0].muzzle : sides[1].muzzle;
    from.x += own ? -.3 : .36;
    to.copy(foe.at); to.y += .24 + Math.random() * .22; to.z += (Math.random() - .5) * .3;
    site.shots++;
    tracer(from, to, own ? 0xffe08a : 0xd08bff);
    if (Math.random() < .2) puff(to, 0x5c4c3a, .3, .4);
  }
  function walk(f, dt) {
    f.clip = "idle";
    if (f.wait > 0) { f.wait -= dt; return; }
    if (!f.path.length) return;
    const q = f.path[0], dx = q.x - f.at.x, dz = q.z - f.at.z, d = Math.hypot(dx, dz), step = PACE[f.side] * dt;
    f.clip = "walk";
    if (d > .02) f.yaw = Math.atan2(dx, dz);
    if (d > step) { f.at.x += dx / d * step; f.at.z += dz / d * step; }
    else { f.at.x = q.x; f.at.z = q.z; f.path.shift(); if (!f.path.length) face(f); }
    f.at.y = terrain(f.at.x, f.at.z);
  }
  function shift(dt) {
    site.hold = Math.max(0, site.hold - dt);
    if (site.goal !== site.step && !site.hold && rows.every(r => r.step === site.step && r.built === 1)) {
      site.step += Math.sign(site.goal - site.step);
      site.hold = HOLD; site.cue = CUE;
      rows.forEach((r, i) => { r.wait = i * 1.6; });
      look(rows[1]);
    }
    for (const row of rows) {
      if (row.next !== site.step && (row.wait -= dt) <= 0) { row.next = site.step; march(row); }
      if (row.next !== row.step) {                       // strike the old position, dig in at the new one
        row.built = Math.max(0, row.built - dt / DOWN);
        if (!row.built) row.step = row.next;
        dirty = true;
      } else if (row.built < 1) { row.built = Math.min(1, row.built + dt / DOWN); dirty = true; }
      if (row.line !== row.next) {
        const d = row.next - row.line;
        row.line = Math.abs(d) < dt / (2 * DOWN) ? row.next : row.line + Math.sign(d) * dt / (2 * DOWN);
        trace();
      }
      const want = row.contest && row.built === 1 && row.next === row.step ? 1 : 0;
      if (row.stand !== want) { row.stand = THREE.MathUtils.clamp(row.stand + Math.sign(want - row.stand) * dt / 1.2, 0, 1); dirty = true; }
    }
  }
  function place() {
    for (const row of rows) {
      const x = middle(row), sunk = BURIED * (1 - row.built) ** 1.5;
      stand("Works", row, x + LAYOUT.works, row.z, 0, sunk);
      stand("Mast", row, x + LAYOUT.mast, row.z - .95, Math.PI, sunk);
      stand("Scrap", row, x + LAYOUT.scrap, row.z, 0, sunk);
      stand("Spire", row, x + LAYOUT.spire, row.z + .9, 0, sunk);
      stand("Contest", row, x, row.z, 0, -2 * (1 - row.stand));
    }
    dirty = false;
  }
  function search(night) {
    const bright = site.lit ? night : 0;
    for (const row of rows) {
      const x = middle(row) + LAYOUT.mast, z = row.z - .95, sunk = BURIED * (1 - row.built) ** 1.5, y = Math.min(terrain(x, z - .9), terrain(x, z), terrain(x, z + .9)) + 1.995 + sunk;
      const tx = middle(row) - .6 + .9 * Math.sin(clock * .21 + row.i * 2.1), tz = row.z + 2.7 * Math.sin(clock * .33 + row.i * 1.7), ty = terrain(tx, tz);
      const dx = tx - x, dy = ty - y - .2, dz = tz - z, flat = Math.hypot(dx, dz), far = Math.hypot(flat, dy);
      pose.position.set(x, y, z); pose.scale.setScalar(1);
      pose.rotation.set(0, Math.atan2(dz, -dx), Math.atan2(-dy, flat));
      put("SearchHead", row.i);
      const on = row.built === 1 ? 1 : .001;
      pose.position.y += .2; pose.scale.set(far * on, far * on, far * on); pose.updateMatrix();
      beams.setMatrixAt(row.i, pose.matrix);
      pose.position.set(tx, ty + .05, tz); pose.rotation.set(0, 0, 0); pose.scale.setScalar(far * .15 * on); pose.updateMatrix();
      pools.setMatrixAt(row.i, pose.matrix);
    }
    beams.instanceMatrix.needsUpdate = pools.instanceMatrix.needsUpdate = true;
    beams.material.opacity = .05 * bright; pools.material.opacity = .14 * bright;
    beams.visible = pools.visible = bright > .02;
    lamps["Search lamp"].emissiveIntensity = site.lit ? .3 + 3 * night : .02;
    lamps["Machine lamp"].emissiveIntensity = site.lit ? 1.6 : .04;
    tape.mesh.material.emissiveIntensity = site.lit ? .06 + .3 * night : .02;
    cable.mesh.material.emissiveIntensity = site.lit ? .35 + .3 * night : .03;
  }
  const base = new THREE.Matrix4(), turn = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), size = new THREE.Vector3();
  function parade() {
    const n = [0, 0];
    for (const f of site.figures) {
      const k = f.side === "human" ? 0 : 1, { baked, batches, scale } = sides[k], frames = baked.clips[f.clip];
      const frame = frames[Math.floor(f.t * RATE) % frames.length];
      base.compose(f.at, turn.setFromAxisAngle(up, f.yaw), size.setScalar(scale));
      for (let j = 0; j < batches.length; j++) batches[j].setMatrixAt(n[k], matrix.multiplyMatrices(base, frame[j]));
      n[k]++;
    }
    for (const s of sides) for (const m of s.batches) m.instanceMatrix.needsUpdate = true;
  }
  function update(dt, night = 0, zoom = 17) {
    if (site.lit) clock += dt;
    site.cue = Math.max(0, site.cue - dt);
    shift(dt);
    let fighting = false;
    for (let i = 0; i < rows.length; i++) {
      const row = rows[i], ours = pairs[i][0], theirs = pairs[i][1];
      let there = true;
      for (let k = 0; k < 2; k++) for (let j = 0; j < 2; j++) { const f = pairs[i][k][j]; walk(f, dt); if (f.path.length) there = false; }
      const fire = there && row.firing && row.stand === 1;
      if (row.sign) {
        row.sign.visible = zoom < 14 && !!row.contest;
        row.sign.position.set(middle(row), terrain(middle(row), row.z) + 3.1, row.z);
      }
      for (let k = 0; k < 2; k++) for (let j = 0; j < 2; j++) {
        const f = pairs[i][k][j];
        // Only a reading keeps a figure moving. Everyone else stands still.
        if (f.clip === "walk" || fire) f.t += dt;
        if (!fire) continue;
        fighting = true;
        f.clip = "attack";
        if ((f.shotT -= dt) <= 0) { f.shotT = .8 + Math.random() * 1.3; shoot(f, (k ? ours : theirs)[j]); }
      }
    }
    if (lamps["Contest lamp"]) lamps["Contest lamp"].emissiveIntensity = fighting ? 2.4 : .3;
    if (dirty) place();
    search(night);
    parade();
  }
  // The same line on the supply map: teal for us, violet for the machines.
  function chart(c, east, south) {
    for (const [side, colour, width] of [[LAYOUT.works, HUMAN, 5], [LAYOUT.scrap, MACHINE, 4]]) {
      c.beginPath();
      for (const row of rows) c.lineTo(east(laneX(row.z, row.line) + side), south(row.z));
      c.strokeStyle = colour; c.lineWidth = width; c.globalAlpha = site.lit ? 1 : .5;
      c.stroke();
    }
    c.globalAlpha = 1;
    for (const row of rows) if (row.contest) {
      const x = east(middle(row)), y = south(row.z);
      c.beginPath(); c.arc(x, y, 6, 0, 2 * Math.PI);
      c.fillStyle = "#ffbb4f"; c.fill();
      c.strokeStyle = "#081719"; c.lineWidth = 3; c.stroke();
    }
  }
  scene.add(g);
  return site;
}
