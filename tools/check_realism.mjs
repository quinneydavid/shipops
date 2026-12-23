// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --realism
import assert from "node:assert/strict";
import fs from "node:fs";

// Every name of a finish in every model must have been looked at. Colours that
// mean something stay as they were, and the switch gives the old picture back.
export function checkRealism(T, game, room, { finishOf, wearEdges }, scene, tv, advance) {
  const names = new Set(), folder = new URL("../shipops/web/static/models/", import.meta.url);
  for (const file of fs.readdirSync(folder)) {
    if (!file.endsWith(".glb")) continue;
    const b = fs.readFileSync(new URL(file, folder));
    for (const m of JSON.parse(b.subarray(20, 20 + b.readUInt32LE(12))).materials || []) names.add(m.name);
  }
  assert.ok(names.size > 150);
  assert.deepEqual([...names].filter(n => finishOf(n) === undefined), [], "finishes nobody has decided on");
  for (const n of names) if (/lamp|light|signal|IFF|status|lens|Team|Coalition|optics|beacon|alarm|glass|paint (mac|win|lin)/i.test(n) && !["Signal corps", "Signal yellow", "Floodlight"].includes(n))   // two paints and a mast
    assert.equal(finishOf(n), "none", n + " carries a meaning or a light");

  // The hook sits on the prototype, so a clone keeps its finish. It never adds a program.
  const compile = (m, shader = { uniforms: T.UniformsUtils.clone(T.ShaderLib.physical.uniforms) }) => { m.onBeforeCompile(shader); return shader.uniforms; };
  const live = new Map();
  const collect = () => scene.traverse(o => { for (const m of [o.material].flat()) if (m?.isMeshStandardMaterial) live.set(m.uuid, m); });
  collect();
  const keys = new Set(), kinds = new Map();
  for (const m of live.values()) {
    if (finishOf(m.name) === "water") {                            // the river adds its swell to the finish, so it is a program of its own
      const shader = { uniforms: T.UniformsUtils.clone(T.ShaderLib.physical.uniforms), fragmentShader: T.ShaderLib.physical.fragmentShader };
      const { finishA, lookNow } = compile(m, shader);
      assert.ok(finishA.value[0] < -1.5, "the river lost the reflections of its own");
      assert.equal(lookNow.value, room.realism.uniforms.look, "the river does not hear the switch");
      assert.ok(shader.fragmentShader.includes("vec3 swell") && shader.fragmentShader.includes("swell.xy * normalScale"), "the river lost its swell");
      kinds.set("water", (kinds.get("water") || 0) + 1);
      continue;
    }
    if (Object.hasOwn(m, "onBeforeCompile")) continue;            // plants sway in the wind with their own key
    keys.add(m.customProgramCacheKey());
    const u = compile(m), kind = finishOf(m.name), treated = kind && kind !== "none";
    assert.equal(u.finishA.value[0] >= 0, !!treated, m.name);
    kinds.set(kind, (kinds.get(kind) || 0) + 1);
    const copy = compile(m.clone());
    assert.equal(copy.finishA.value, u.finishA.value, m.name + " lost its finish in a clone");
    assert.equal(u.grainMap.value, room.realism.grain, "a second copy of the textures");
    assert.equal(u.landMap.value, room.realism.land);
    assert.equal(u.lookNow.value, room.realism.uniforms.look, "a material does not hear the switch");
    if (m.transparent || m.emissiveIntensity > 0 && m.emissive.getHex()) assert.ok(!treated, (m.name || "unnamed lamp") + " glows or is see-through");
  }
  assert.equal(keys.size, 1, "finishes ask for extra shader programs");
  for (const kind of ["concrete", "pavement", "asphalt", "earth", "paint", "metal", "cloth", "water", ...(tv ? [] : ["rubber"])])   // TV wheels are part of the vehicle's paint
    assert.ok(kinds.get(kind), "nothing in the scene shows " + kind);

  // Worn edges change neither the shape nor the triangle count. All twelve edges of a box wear, its diagonals do not.
  const box = new T.Mesh(new T.BoxGeometry(2, 1, 3), new T.MeshStandardMaterial({ name: "Hull" })), lamp = new T.Mesh(new T.BoxGeometry(), new T.MeshStandardMaterial({ name: "Headlamp" }));
  const plain = [box.geometry, lamp.geometry], group = new T.Group().add(box, lamp);
  wearEdges({ truck: { scene: group } });
  assert.equal(lamp.geometry, plain[1], "a lamp was given worn edges");
  const g = box.geometry, wear = g.attributes.wearEdge, at = (geo, i) => new T.Vector3().fromBufferAttribute(geo.attributes.position, geo.index.getX(i));
  assert.equal(g.index.count, plain[0].index.count);
  for (let i = 0; i < g.index.count; i++) assert.deepEqual(at(g, i), at(plain[0], i), "a worn shape moved");
  for (let f = 0; f < g.index.count; f += 3) {
    const sides = [0, 1, 2].map(e => T.DataUtils.fromHalfFloat(wear.array[(f + e) * 4 + e]));
    assert.equal(sides.filter(d => d > 8).length, 1, "a box face wears along " + sides);
  }

  // The shader text was really changed, once.
  const { fragmentShader: f, vertexShader: v } = T.ShaderLib.physical;
  assert.equal(f.split("finishA.x >= 0.0").length, 2);
  assert.equal(v.split("vFinishAt = ").length, 2);
  assert.equal(T.ShaderChunk.envmap_physical_pars_fragment.split("lookNow.y > 0.5").length, 3);

  // Colours and lamps are the same with the look on and off, by day, at night and in rain.
  const { realism } = room, { look, sky } = realism.uniforms;
  const colours = () => [...live.values()].map(m => [m.name, m.color.getHex(), m.emissive.getHex(), m.emissiveIntensity, m.roughness]);
  for (const view of [{ hour: 13 }, { hour: 22 }, { hour: 14, kind: "rain" }]) {
    game.setView(view);
    realism.set(1); for (let i = 0; i < 12; i++) advance(50);
    assert.ok(look[0] > 0 && look[1] === 1);
    assert.ok(sky.every(Number.isFinite) && sky[0] > 0 && Math.abs(Math.hypot(sky[12], sky[13], sky[14]) - 1) < 1e-5);
    const versions = [...live.values()].map(m => m.version), before = colours();
    realism.set(0);
    assert.deepEqual([look[0], look[1]], [0, 0], "the switch leaves something on");
    assert.deepEqual(colours(), before, "the look changed a colour");
    advance(50);
    assert.deepEqual([look[0], look[1]], [0, 0], "the look came back by itself");
    assert.deepEqual([...live.values()].map(m => m.version), versions, "a switch recompiles materials");
    realism.set(1);
  }
  assert.ok(look[2] > 0, "no water on the ground in rain");

  // A slow device loses the surfaces first, then the sky, and keeps running.
  const steps = [];
  let texture = realism.grain.version;
  realism.set(1);
  for (let i = 0; i < 1500 && steps.at(-1) !== 0; i++) { realism.update(room.env?.state || { night: 0 }, 12, .05); if (steps.at(-1) !== realism.steps) steps.push(realism.steps); }
  assert.deepEqual(steps, [2, 1, 0]);
  realism.set(1);
  for (let i = 0; i < 3000; i++) realism.update({ night: 0 }, 12, 1 / 30);
  assert.equal(realism.steps, 2, "stepped down at a steady 30 frames per second");
  assert.equal(realism.grain.version, texture, "textures were sent again");
  assert.ok(realism.bytes < (tv ? 3.2e6 : 7e6), "texture memory " + realism.bytes);
  collect();
  console.log(`Realism: ${names.size} finishes decided, ${[...kinds].map(([k, n]) => (k || "plain") + " " + n).join(", ")}, ${(realism.bytes / 1048576).toFixed(1)} MB of textures.`);
}
