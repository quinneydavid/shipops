// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --water
import assert from "node:assert/strict";

// The river must not glitter. This shades the loaded material on the CPU with
// the scene's own sun, camera and wave textures, through a day and in rain, and
// looks for near-white points and for points that flash between two frames.
// It leaves out the sky reflection and bloom. Only a browser shows those.
const LIMIT = {white:.001, flash:.001, change:.8};   // share of the river, share per frame, mean step of 255
const POINT = .06;   // world units: a little finer than a pixel in the normal view

export function checkWater(T, mounted, room, game, advance) {
  const {env,cam,target} = room;
  let river;
  mounted.traverse(o => { if (o.material?.name === "Water") river = o; });
  assert.ok(river,"no river");
  const m = river.material, chop = m.userData.chop || m.clearcoatNormalMap, box = new T.Box3().setFromObject(river);
  for (const map of [m.normalMap,chop]) assert.ok(map.image.pixels?.length === map.image.width*map.image.height*4,"missing wave texture");
  const sample = (map, u, v, out) => {
    const {width:w,height:h,pixels:p} = map.image;
    u = u*map.repeat.x + map.offset.x; v = v*map.repeat.y + map.offset.y;
    // Canvas rows run down, v runs up.
    const x = (u-Math.floor(u))*w-.5, y = (1-(v-Math.floor(v)))*h-.5, i = Math.floor(x), j = Math.floor(y);
    out.set(0,0,0);
    for (let b=0;b<2;b++) for (let a=0;a<2;a++) {
      const k = (((j+b+h)%h)*w + (i+a+w)%w)*4, f = (a ? x-i : 1-x+i)*(b ? y-j : 1-y+j);
      out.x += p[k]/255*f; out.y += p[k+1]/255*f; out.z += p[k+2]/255*f;
    }
    return out.multiplyScalar(2).subScalar(1);
  };
  const sun = mounted.children.find(o => o.isDirectionalLight), hemi = mounted.children.find(o => o.isHemisphereLight);
  const L = new T.Vector3(), V = new T.Vector3(), H = new T.Vector3(), a = new T.Vector3(), b = new T.Vector3(), n = new T.Vector3();
  const lobe = (N, rough, f0) => {
    const nl = Math.max(0,N.dot(L)), nv = Math.max(1e-4,N.dot(V)), nh = Math.max(0,N.dot(H)), a2 = Math.max(rough,.0525)**4;
    const D = a2/(Math.PI*(nh*nh*(a2-1)+1)**2), F = f0+(1-f0)*(1-V.dot(H))**5;
    return nl*D*F*.5/(nl*Math.sqrt(a2+(1-a2)*nv*nv)+nv*Math.sqrt(a2+(1-a2)*nl*nl)+1e-6);
  };
  const film = x => { x /= .6; return T.MathUtils.clamp((x*(x+.0245786)-.000090537)/(x*(.983729*x+.432951)+.238081),0,1); };   // ACES
  const luma = c => .2126*c.r+.7152*c.g+.0722*c.b, water = luma(m.color);
  function shade() {
    const out = [];
    L.copy(sun.position).sub(sun.target.position).normalize();
    V.copy(cam.position).sub(target).normalize();
    H.copy(L).add(V).normalize();
    const power = sun.intensity*luma(sun.color), sky = hemi.intensity*luma(hemi.color)/Math.PI;
    for (let z=-12;z<12;z+=POINT) for (let x=box.min.x;x<box.max.x;x+=POINT) {
      const u = (x-box.min.x)/(box.max.x-box.min.x), v = (box.max.z-z)/(box.max.z-box.min.z);
      sample(m.normalMap,u,v,a); sample(chop,u,v,b);
      let light;
      if (m.clearcoat) {
        n.set(a.x*m.normalScale.x,a.z,-a.y*m.normalScale.y).normalize();
        light = lobe(n,m.roughness,.04)+water*Math.max(0,n.dot(L))/Math.PI;
        n.set(b.x*m.clearcoatNormalScale.x,b.z,-b.y*m.clearcoatNormalScale.y).normalize();
        light += m.clearcoat*lobe(n,m.clearcoatRoughness,.04);
      } else {
        n.set((a.x+b.x)*.5*m.normalScale.x,(a.z+b.z)*.5,-(a.y+b.y)*.5*m.normalScale.y).normalize();
        light = lobe(n,m.roughness,.04)+water*Math.max(0,n.dot(L))/Math.PI;
      }
      out.push(255*film(light*power+water*sky)**(1/2.2));
    }
    return out;
  }
  const rows = [];
  for (const kind of ["clear","rain"]) for (const hour of [7.5,9,11,13,15,17,18.6,22]) {
    game.setView({kind,hour});
    for (let i=0;i<4;i++) advance(1000/30);
    const first = shade();
    advance(1000/30);
    const next = shade();
    let white = 0, flash = 0, change = 0;
    for (let i=0;i<next.length;i++) {
      const d = Math.abs(next[i]-first[i]);
      if (next[i] >= 200) white++;
      if (d > 25) flash++;
      change += d;
    }
    const sorted = next.slice().sort((x,y) => x-y);
    rows.push({kind,hour,white:white/next.length,flash:flash/next.length,change:change/next.length,
      spread:sorted[Math.floor(.95*sorted.length)]-sorted[Math.floor(.05*sorted.length)]});
  }
  if (process.argv.includes("--list")) for (const r of rows)
    console.log(r.kind,r.hour,"near white",(100*r.white).toFixed(2)+"%","flash",(100*r.flash).toFixed(2)+"%","change",r.change.toFixed(2),"spread",r.spread.toFixed(0));
  for (const r of rows) for (const key of ["white","flash","change"])
    assert.ok(r[key] <= LIMIT[key],`${r.kind} at ${r.hour}: river ${key} ${r[key].toFixed(4)}, limit ${LIMIT[key]}`);
  const worst = key => Math.max(...rows.map(r => r[key]));
  assert.ok(rows.some(r => r.kind === "clear" && r.spread > 4),"the river is flat, its swell no longer shows");
  console.log(`River through a day and in rain: near white ${(100*worst("white")).toFixed(2)}%, flashing ${(100*worst("flash")).toFixed(2)}%, mean change ${worst("change").toFixed(2)} of 255 a frame.`);
}
