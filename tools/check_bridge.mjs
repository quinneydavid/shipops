// Node 22.15+ can run the production Three.js modules without a GPU or a web server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
const base = new URL("../shipops/web/", import.meta.url);
registerHooks({ resolve(spec, parent, next) {
  if (spec === "three") spec = "/static/vendor/three.module.min.js";
  if (spec.startsWith("/static/")) return {url:new URL(spec.slice(1),base).href, shortCircuit:true};
  return next(spec, parent);
}});
const THREE = await import("three");
const {GLTFLoader} = await import("/static/vendor/three-addons/loaders/GLTFLoader.js");
// Stub the terrain texture canvas. Use the actual map geometry and GLB loader.
const context = () => new Proxy({
  createImageData: (w,h) => ({data: new Uint8ClampedArray(w*h*4)}),
  getImageData(x,y,w,h) { return this.createImageData(w,h); },
  createRadialGradient: () => context(), createLinearGradient: () => context(),
}, {get: (target,key) => target[key] ?? (() => {})});
globalThis.document = {createElement: () => ({getContext: context})};

const {buildWorld} = await import("/static/js/world.js");
const {batchTraffic, createLife, pointOn} = await import("/static/js/life.js");
const {ZONES} = await import("/static/js/war3d.js");

globalThis.self = globalThis;
// Texture decoding needs a browser. All geometry and vertex colours come from the GLB.
globalThis.createImageBitmap = async () => ({width:128,height:128,close(){}});
const loader = new GLTFLoader();
const paving = readFileSync(new URL("static/models/asphalt.glb",base));
const asphalt = await loader.parseAsync(paving.buffer.slice(paving.byteOffset, paving.byteOffset+paving.length), "");
for (const [suffix, budget] of [["",15000], ["-mid",4000], ["-low",1000]]) {
  const bytes = readFileSync(new URL("static/models/bridge"+suffix+".glb",base));
  const bridge = await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset+bytes.length), "");
  const scene = new THREE.Scene();
  const world = buildWorld(scene, structuredClone(ZONES), {low: suffix === "-low", bridge, models:{asphalt}});
  scene.updateMatrixWorld();
  const bounds = new THREE.Box3().setFromObject(bridge.scene);
  assert.ok(Math.abs(bounds.min.x + .2) < .0001 && Math.abs(bounds.max.x - 9.2) < .0001);
  let triangles = 0, meshes = 0;
  bridge.scene.traverse(o => {
    if (!o.isMesh) return;
    meshes++;
    const {position, color} = o.geometry.attributes;
    assert.ok(color);
    triangles += o.geometry.index.count/3;
    for (let i=0; i<position.count; i++) {
      if (position.getY(i) > .16) assert.ok(Math.abs(position.getZ(i)) > 1.23);
    }
  });
  assert.ok(triangles < budget);
  if (suffix) assert.equal(meshes,1);

  // Sample both lanes and every approach. Heights must track the rendered surface
  // within a centimetre, with no step at the boundaries or the T-junction.
  const roads = scene.children.filter(o => o.name === "Carriageway");
  assert.equal(roads.length,1);
  assert.ok(roads[0].material.map && roads[0].geometry.attributes.color);
  const ray = new THREE.Raycaster();
  ray.ray.direction.set(0,-1,0);
  function traverse(x,z,dx,dz,count) {
    let prev = world.heightAt(x,z);
    for (let i=0; i<=count; i++, x+=dx, z+=dz) {
      const y = world.heightAt(x,z);
      assert.ok(Math.abs(y-prev)<.012, "height step at "+[x,z]);
      prev = y;
      ray.ray.origin.set(x,3,z);
      const surface = ray.intersectObjects([bridge.scene,...roads],true)[0]?.point.y;
      assert.ok(Math.abs(surface-y)<.011, "wheel/deck gap "+[x,z,surface,y]);
      if (x>-.2 && x<9.2) assert.equal(y,.2);
    }
  }
  for (const lane of [-2.45,-2,-1.55]) traverse(-2.417,lane,.05,0,330);
  traverse(10.7,-2.017,0,.05,72);
  if (!suffix) {
    const grades = [];
    scene.traverse(o => { if (o.name === "Grade") grades.push(o); });
    assert.equal(grades.length,4);
    assert.ok(grades.every(g => g.material === roads[0].material));
    assert.ok(world.pavement.includes(roads[0].material));
    const courses = grades.flatMap(g => g.parent.children.filter(o => o.geometry?.type === "BoxGeometry"));
    const paving = [...roads,...grades,...courses];
    function flush(x,z) {
      ray.ray.origin.set(x,3,z);
      const hits = ray.intersectObjects(paving,false);
      assert.equal(hits.length,1, "missing or overlapping pavement at "+[x,z]);
      assert.ok(Math.abs(hits[0].point.y-world.heightAt(x,z)) < .006,
        "wheel/paving gap "+[x,z,hits[0].point.y,world.heightAt(x,z)]);
    }
    // Probe off-centre so the ray doesn't hit both triangles of a shared edge.
    // Check the full turning apron, drain and grade, including the far side of
    // the lab entrance that previously landed half on dirt.
    for (const [name,gate] of Object.entries(world.gates)) {
      const sign = Math.sign(gate.z-ZONES[name].z);
      for (const lateral of [-.753,-.357,.126,.306,.793])
        for (let u=-.232;u<2.4;u+=.0573)
          flush(gate.x+lateral,gate.z+sign*(3.8-u));
    }
    for (const [x,z] of [[-15.5,3],[-6,3],[-6,-2],[10.7,-2],[14,-2],[10.7,5.6],[9.2,5.6]]) {
      for (const dx of [-.543,.073,.581]) for (const dz of [-.187,.013,.376]) flush(x+dx,z+dz);
    }
  }
  const route = world.route(world.gates.core,world.gates.lab);
  const turn = route.find((v,i) => v.x>9 && route[i+1]?.z>v.z);
  assert.ok(turn.x-9.2 > 1.1, "turn must clear the last truss");
  const models = {};
  for (const kind of ["rover","carrier","tank","apc","helicopter","helipad"]) {
    const data = readFileSync(new URL("static/models/"+kind+suffix+".glb",base));
    models[kind] = await loader.parseAsync(data.buffer.slice(data.byteOffset, data.byteOffset+data.length), "");
  }
  // Exercise every loadout at each detail level, including the crane's empty bed.
  const {tank, apc, truck, jeep, vehicleLights, lightsOff} = await import("/static/js/models.js");
  const rigs = ["canvas","crates","fuel","flat"].map(cargo => truck(0x2fb8a8, {models, cargo}));
  rigs.push(jeep(0x2fb8a8,{models}),jeep(0x2fb8a8,{models,gun:true}));
  const visibleHeads = rig => {
    let heads = 0;
    rig.root.traverseVisible(m => { if (m.material === vehicleLights.head) heads++; });
    return heads;
  };
  for (let i=0; i<rigs.length; i++) {
    const rig = rigs[i], wheels = [];
    assert.ok(visibleHeads(rig));
    rig.root.scale.setScalar(.86);
    rig.root.traverseVisible(part => { if (/^Wheel[FMR][LR]$/.test(part.name)) wheels.push(part); });
    assert.equal(wheels.length,i < 4 ? 6 : 4);
    rig.update(1, .86 * (i < 4 ? .165 : .15));
    for (const wheel of wheels) assert.ok(Math.abs(wheel.rotation.x-1)<1e-6);
    if (i < 4) {
      for (const [j,name] of ["Canvas","Crates","Fuel"].entries()) {
        const module = rig.root.getObjectByName(name);
        assert.equal(module.visible, i === j);
        if (module.visible) assert.equal(module.scale.x, 1);
      }
    } else assert.equal(rig.root.getObjectByName("Gun").visible,i === 5);
    lightsOff(rig.root);
    assert.equal(visibleHeads(rig),0);
  }
  for (const make of [tank, apc]) {
    const rig = make(0x2fb8a8, {models}), root = rig.root;
    const turret = root.getObjectByName("Turret"), barrel = root.getObjectByName("Gun");
    const rest = barrel.position.z;
    assert.equal(barrel.visible, true);
    rig.update(.2, 1, new THREE.Vector3(5,0,1));
    assert.ok(turret.rotation.y > 0 && turret.rotation.y <= .4);
    if (make === tank) {
      assert.ok(rig.fire().z > 1);
      rig.update(.05,0);
      assert.ok(barrel.position.z < rest);
      rig.update(.4,0);
      assert.equal(barrel.position.z,rest);
    }
  }
  const life = createLife(scene,{models, groundAt:(x,z)=>world.heightAt(x,z)});
  const rotor = scene.getObjectByName("Rotor");
  const deck = scene.getObjectByName("PadLight");
  assert.ok(rotor && deck);
  const origin = rotor.getWorldPosition(new THREE.Vector3());
  const radius = new THREE.Box3().setFromObject(rotor).max.x - origin.x;
  assert.ok(origin.x - radius > ZONES.core.x + ZONES.core.w/2);
  for (const car of life.cars) {
    for (const other of life.cars) {
      if (car === other || car.route !== other.route) continue;
      assert.ok(Math.abs(car.d - other.d) > car.gap + other.gap);
    }
  }
  // Exercise a deployment after checking initial spacing.
  life.deploy(new THREE.Vector3(-14,1,-10));
  for (let frame=0; frame<150; frame++) life.update(frame/30,1/30,{night:1,wet:false});
  assert.ok(rotor.rotation.y > 2 && deck.material.emissiveIntensity > 0);
  assert.ok(rotor.getWorldPosition(new THREE.Vector3()).y > origin.y+3);
  // Sweep the full envelope of the longest road vehicle through both bends.
  // These include the extra 60 cm around each plateau and the two ramp kerbs.
  if (!suffix) for (const {route} of life.cars.slice(0,2)) {
    const car = {route, pose:{}};
    let last;
    for (car.d=0; car.d<route.len; car.d+=.05) {
      const {x,z,yaw} = pointOn(car);
      if (last) {
        assert.ok(Math.hypot(last.x-x,last.z-z) <= .05001, "route jump");
        assert.ok(Math.abs(yaw-last.yaw) < .043, "steering jump");
      }
      last = {x,z,yaw};
      const c = Math.abs(Math.cos(yaw)), s = Math.abs(Math.sin(yaw));
      const rx = .45*c + 1.08*s, rz = .45*s + 1.08*c;
      for (const [name,zone] of Object.entries(ZONES)) {
        assert.ok(Math.abs(x-zone.x) > zone.w/2+.6+rx || Math.abs(z-zone.z) > zone.d/2+.6+rz,
          name+" retaining wall intersects traffic at "+[x,z]);
        const g = world.gates[name], sign = Math.sign(g.z-zone.z);
        const mid = zone.z + sign*(zone.d/2+1.2);
        assert.ok(Math.abs(x-g.x) > 1.04+rx || Math.abs(z-mid) > 1.2+rz, name+" ramp in road");
      }
    }
  }
  // Place each vehicle on its real eastbound or westbound lane.
  for (const x of [-1.3, 4.5, 12.9]) {
    for (const car of life.cars) {
      const seg = car.route.segs.find(s => s.x0 > 0 || s.x1 > 0);
      car.wait = 0;  // restart vehicles that exited during the flight test
      car.d = seg.at + Math.abs(x-seg.x0);
      car.g.rotation.y = seg.yaw; // teleport both position and heading onto the test lane
    }
    life.update(0,0,{night:0,wet:false});
    for (const {g} of life.cars) {
      const p = g.position;
      assert.ok(Math.abs(p.x-x)<1e-5 && Math.abs(p.y-world.heightAt(p.x,p.z))<1e-5);
      assert.equal(Math.sign(g.rotation.x), Math.sign(x-4.5)*Math.sign(g.rotation.y) || 0);
    }
  }
  if (suffix === "-low") {
    // Check against the original GLB meshes at the same poses, including
    // materials, wheel turns, suspension, paint, lamps and hidden loadouts.
    const original = [], matrix = new THREE.Matrix4();
    for (const c of life.cars) c.g.traverseVisible(o => { if (o.isMesh) original.push(o); });
    const before = original.length, collect = batchTraffic(scene,life.cars);
    const batches = scene.children.filter(o => o.name === "Road traffic");
    const camera = new THREE.OrthographicCamera(-150,150,150,-150,.1,500);
    camera.position.set(0,100,1);
    camera.lookAt(0,0,0);
    for (const dt of [0,.1,.4]) {
      life.update(2,dt,{night:.75,wet:true});
      collect(camera);
      const pending = new Set(original.filter(o => !o.visible));
      assert.ok(before-pending.size+batches.length < before * .65);
      for (const mesh of batches) {
        assert.ok(mesh.visible);
        for (let i=0; i<mesh.count; i++) {
          mesh.getMatrixAt(i,matrix);
          const match = [...pending].find(part => part.geometry === mesh.geometry && part.material === mesh.material &&
            part.castShadow === mesh.castShadow && part.receiveShadow === mesh.receiveShadow &&
            part.matrixWorld.elements.every((n,j) => Math.abs(n-matrix.elements[j]) < .00001));
          assert.ok(match,"missing or duplicate road part");
          pending.delete(match);
        }
      }
      assert.equal(pending.size,0);
    }
    assert.ok(life.cars.every(c => c.beam.visible));
    camera.position.x += 800;
    collect(camera);
    assert.ok(batches.every(mesh => !mesh.visible && mesh.count === 0));
    console.log("TV traffic", {before, after:original.filter(o => o.visible).length+batches.length});
  }
  console.log("Bridge"+suffix, {triangles,meshes}, "lane, ramp and junction checks passed.");
}
