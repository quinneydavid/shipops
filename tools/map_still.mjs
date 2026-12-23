// Capture the posed meshes, camera and lighting from an offline demo. No DOM
// overlays, live records, shader-only effects or real-time video are exported.
import fs from "node:fs";

export function exportMap(scene, cam, target, three, path) {
  const {Vector3, Color, Box3, Matrix4} = three;
  const pos = new Vector3(), color = new Color(), tint = new Color();
  const local = new Matrix4(), matrix = new Matrix4(), box = new Box3();
  const width = cam.right - cam.left;
  scene.updateMatrixWorld(true);
  const lights = scene.children.filter(o => o.isLight).map(o => ({
    type:o.type, color:o.color.toArray(), position:o.position.toArray(), intensity:o.intensity,
    range:o.distance, direction:o.target?.position.clone().sub(o.position).normalize().toArray()
  }));
  const camera = {width, position:cam.position.toArray(), target:target.toArray()};
  let faces = 0, river;
  function layer(tex, strength) {
    const {width, height, pixels} = tex.image;
    if (!pixels || pixels.length !== width*height*4) throw new Error("Missing river normal map");
    const x = tex.repeat.x / (box.max.x - box.min.x);
    const y = tex.repeat.y / (box.max.z - box.min.z);
    return {width, height, strength, scale:[x,y,1],
      offset:[tex.offset.x-box.min.x*x, tex.offset.y+box.max.z*y,0],
      pixels:Buffer.from(pixels).toString("base64")};
  }
  const fd = fs.openSync(path, "w");
  function collect(o) {
    if (!o.isMesh || !o.geometry.attributes.position) return;
    const geo = o.geometry, idx = geo.index;
    if (!geo.boundingBox) geo.computeBoundingBox();
    if (o.isSkinnedMesh) o.skeleton.update();
    const groups = Array.isArray(o.material) ? geo.groups : [{start:0, count:(idx || geo.attributes.position).count}];
    const instances = o.isInstancedMesh ? o.count : 1;
    for (let i = 0; i < instances; i++) {
      tint.setRGB(1,1,1);
      if (o.isInstancedMesh) {
        o.getMatrixAt(i,local);
        matrix.multiplyMatrices(o.matrixWorld,local);
        if (o.instanceColor) o.getColorAt(i,tint);
      } else matrix.copy(o.matrixWorld);
      box.copy(geo.boundingBox).applyMatrix4(matrix);
      if (box.min.x > target.x+width || box.max.x < target.x-width ||
          box.min.z > target.z+width || box.max.z < target.z-width || box.min.y > 18) continue;
      for (const group of groups) {
        const mat = Array.isArray(o.material) ? o.material[group.materialIndex] : o.material;
        if (!mat?.color || mat.opacity < .51 || !mat.depthWrite) continue;
        const buf = new Float32Array(11*group.count);
        const glow = mat.emissiveIntensity || 0;
        let n = 0;
        for (let j = group.start; j < group.start+group.count; j++) {
          const v = idx ? idx.getX(j) : j;
          o.getVertexPosition(v,pos).applyMatrix4(matrix);
          if (mat.vertexColors && geo.attributes.color) color.fromBufferAttribute(geo.attributes.color,v);
          else color.setRGB(1,1,1);
          color.multiply(mat.color).multiply(tint);
          // Canvas textures are unavailable in this headless scene harness.
          if (mat.map && mat.color.r > .92 && !geo.attributes.color) color.multiplyScalar(.28);
          buf[n++] = pos.x; buf[n++] = -pos.z; buf[n++] = pos.y;
          buf[n++] = color.r; buf[n++] = color.g; buf[n++] = color.b;
          buf[n++] = (mat.emissive?.r || 0)*glow;
          buf[n++] = (mat.emissive?.g || 0)*glow;
          buf[n++] = (mat.emissive?.b || 0)*glow;
          buf[n++] = mat.metalness ?? .05;
          buf[n++] = mat.roughness ?? .72;
        }
        if (mat.normalMap && mat.userData.chop && geo.type === "PlaneGeometry") {
          river = {first:faces, count:group.count/3,
            water:layer(mat.normalMap,mat.normalScale.x),
            coat:layer(mat.userData.chop,mat.normalScale.x)};
        }
        faces += group.count/3;
        fs.writeFileSync(fd, buf);
      }
    }
  }
  try { scene.traverseVisible(collect); } finally { fs.closeSync(fd); }
  fs.writeFileSync(path+".json", JSON.stringify({lights,camera,river}));
}
