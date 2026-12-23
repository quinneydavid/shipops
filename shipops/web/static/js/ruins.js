// A cleared terrace north of the perimeter, away from roads and flight operations.
import * as THREE from "/static/vendor/three.module.min.js";

const X = -18, Z = -26.5, CAPACITY = 48;
export const ruinDistance = (x, z) => Math.max(Math.abs(x - X) - 12, Math.abs(z - Z) - 4);

// Page very large archives on selection to bound the worst-case TV geometry.
// The Operations list always includes every reported name.
export function createRuins(scene, model) {
  const picks = [], records = [], transform = new THREE.Object3D(), matrix = new THREE.Matrix4();
  let archive = [], page = 0, deadline = 0, lifting = false;
  model?.scene.updateMatrixWorld(true);
  model?.scene.traverse(part => {
    if (!part.isMesh) return;
    const mesh = new THREE.InstancedMesh(part.geometry, part.material, CAPACITY);
    mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(X, 0, Z), 14);
    mesh.userData.ruins = true;
    mesh.userData.transform = part.matrixWorld;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.count = 0;
    mesh.visible = false;
    picks.push(mesh);
    scene.add(mesh);
  });

  function place(dt) {
    lifting = false;
    for (let i = 0; i < records.length; i++) {
      const r = records[i];
      r.progress = Math.min(1, r.progress + dt * 1.2);
      if (r.progress < 1) lifting = true;
      transform.position.set(r.x, -.15 - 8 * r.scale * (1 - r.progress) ** 3, r.z);
      transform.rotation.y = r.angle;
      transform.scale.setScalar(r.scale);
      transform.updateMatrix();
      for (let j = 0; j < picks.length; j++) {
        const mesh = picks[j];
        mesh.setMatrixAt(i, matrix.multiplyMatrices(transform.matrix, mesh.userData.transform));
      }
    }
    for (let j = 0; j < picks.length; j++) {
      const mesh = picks[j];
      mesh.visible = records.length > 0;
      mesh.count = records.length;
      mesh.instanceMatrix.needsUpdate = true;
    }
  }

  function show(index) {
    page = Math.max(0, index);
    const names = archive.slice(page * CAPACITY, (page + 1) * CAPACITY);
    const dense = names.length > 12, columns = dense ? 12 : 6, pitch = dense ? 2 : 4;
    const previous = new Map(records.map(r => [r.title, r.progress]));
    records.length = 0;
    names.forEach((title, i) => {
      const row = Math.floor(i / columns), width = Math.min(columns, names.length - row * columns);
      const x = X + (i % columns - (width - 1) / 2) * pitch;
      const z = Z + (Math.ceil(names.length / columns) / 2 - row - .5) * pitch;
      records.push({ title, kind: "ruin", status: "Retired base", x, z, scale: pitch * .094,
        angle: .113 * Math.sin(4.3 * i), progress: previous.get(title) ?? 0 });
    });
    place(0);
  }

  function sync(retired, expires) {
    if (!picks.length) return;
    deadline = expires;
    const names = Array.isArray(retired) && expires > performance.now() ? retired : [];
    if (archive.length === names.length && names.every((n, i) => n === archive[i])) return;
    archive = names.slice();
    show(Math.min(page, Math.ceil(archive.length / CAPACITY) - 1));
  }
  function update(dt, now) {
    if (records.length && now >= deadline) {
      archive.length = records.length = page = 0;
      place(0);
    }
    else if (lifting) place(dt);
  }
  function find(name) {
    const i = archive.indexOf(name);
    if (i < 0) return null;
    if (Math.floor(i / CAPACITY) !== page) show(Math.floor(i / CAPACITY));
    return records[i % CAPACITY];
  }
  return { picks, sync, update, find, at: i => records[i], contains: r => records.includes(r) };
}
