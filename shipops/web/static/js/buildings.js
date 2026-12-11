// War Room buildings, generated from code. Every facade is a canvas texture (window grid with frames, mullions,
// glass that reflects the sky, a few blinds) plus a matching emissive map, so single windows light up at night.
// Each builder returns the "lit" material; war3d drives its emissiveIntensity (cold = dark, active = bright).
import * as THREE from "/static/vendor/three.module.min.js";
import { mergeGeometries } from "/static/vendor/three-addons/utils/BufferGeometryUtils.js";

const mat = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.8, metalness: 0.1, ...extra });
const box = (w, h, d, m) => { const g = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); g.castShadow = g.receiveShadow = true; return g; };
const cyl = (r1, r2, h, m, seg = 24) => { const g = new THREE.Mesh(new THREE.CylinderGeometry(r1, r2, h, seg), m); g.castShadow = g.receiveShadow = true; return g; };
const hex = (c) => "#" + new THREE.Color(c).getHexString();
const shade = (c, k) => { const x = new THREE.Color(c); x.offsetHSL(0, 0, k); return x.getHex(); };

// --- textures ---------------------------------------------------------------------------------------------------
function noisy(x, w, h, base, amount, rng) {
  x.fillStyle = base; x.fillRect(0, 0, w, h);
  for (let i = 0; i < w * h / 18; i++) { const v = (rng() - 0.5) * amount; x.fillStyle = v > 0 ? `rgba(255,255,255,${v})` : `rgba(0,0,0,${-v})`; x.fillRect(rng() * w, rng() * h, 2, 2); }
}

// facade: style "office" (window grid) | "band" (ribbon windows) | "brick" (brick + small windows) | "panel" (no windows)
function facade(width, height, { color, style = "office", floors = 2, lit = 0.6, rng }) {
  const ppu = 96, W = Math.max(64, Math.round(width * ppu)), H = Math.max(64, Math.round(height * ppu));
  const c = document.createElement("canvas"), e = document.createElement("canvas"); c.width = e.width = W; c.height = e.height = H;
  const x = c.getContext("2d"), y = e.getContext("2d");
  y.fillStyle = "#000"; y.fillRect(0, 0, W, H);
  noisy(x, W, H, hex(color), 0.08, rng);
  if (style === "brick") {
    x.strokeStyle = "rgba(0,0,0,.18)"; x.lineWidth = 1;
    for (let r = 0, yy = 0; yy < H; r++, yy += 8) { x.beginPath(); x.moveTo(0, yy); x.lineTo(W, yy); x.stroke(); for (let xx = (r % 2) * 12; xx < W; xx += 24) { x.beginPath(); x.moveTo(xx, yy); x.lineTo(xx, yy + 8); x.stroke(); } }
  }
  if (style === "panel") {
    x.strokeStyle = "rgba(0,0,0,.25)"; for (let xx = 0; xx < W; xx += 48) { x.beginPath(); x.moveTo(xx, 0); x.lineTo(xx, H); x.stroke(); }
    for (let yy = 0; yy < H; yy += 64) { x.beginPath(); x.moveTo(0, yy); x.lineTo(W, yy); x.stroke(); }
    // louvres
    x.fillStyle = "rgba(0,0,0,.28)"; for (let yy = H * 0.25; yy < H * 0.75; yy += 7) x.fillRect(W * 0.1, yy, W * 0.8, 3);
  }
  const fh = H / floors;
  // floor slabs
  x.fillStyle = "rgba(255,255,255,.10)"; for (let f = 1; f < floors; f++) x.fillRect(0, Math.round(f * fh) - 2, W, 4);
  if (style !== "panel") {
    const cols = style === "band" ? 1 : Math.max(2, Math.round(width * (style === "brick" ? 1.6 : 2.2)));
    for (let f = 0; f < floors; f++) {
      const top = f * fh + fh * (style === "band" ? 0.28 : 0.22), wh = fh * (style === "band" ? 0.44 : 0.5);
      if (f === floors - 1 && style !== "band" && fh * floors > 220) continue;   // ground floor of tall ones = entrance level
      for (let i = 0; i < cols; i++) {
        const cw = (W - 24) / cols, left = 12 + i * cw + cw * (style === "band" ? 0.02 : 0.16), ww = cw * (style === "band" ? 0.96 : 0.68);
        // glass: sky gradient reflection
        const g = x.createLinearGradient(0, top, 0, top + wh); g.addColorStop(0, "#9fb8cc"); g.addColorStop(0.55, "#4d6578"); g.addColorStop(1, "#2a3a47");
        x.fillStyle = g; x.fillRect(left, top, ww, wh);
        x.fillStyle = "rgba(255,255,255,.18)"; x.beginPath(); x.moveTo(left, top + wh); x.lineTo(left + ww * 0.35, top); x.lineTo(left + ww * 0.5, top); x.lineTo(left + ww * 0.15, top + wh); x.fill();
        // frame + mullions
        x.strokeStyle = "#20262c"; x.lineWidth = 3; x.strokeRect(left, top, ww, wh);
        x.lineWidth = 2; const mull = style === "band" ? Math.max(2, Math.round(width * 3)) : 2;
        for (let m = 1; m < mull; m++) { x.beginPath(); x.moveTo(left + (ww * m) / mull, top); x.lineTo(left + (ww * m) / mull, top + wh); x.stroke(); }
        // blinds on some
        if (rng() < 0.2) { x.fillStyle = "rgba(230,220,200,.75)"; x.fillRect(left + 2, top + 2, ww - 4, wh * (0.3 + rng() * 0.4)); }
        // night: each pane (ribbon windows) or window is lit on its own, mostly warm, a few cool screens
        const panes = style === "band" ? mull : 1;
        for (let m = 0; m < panes; m++) if (rng() < lit) {
          const warm = rng() < 0.8, k = 0.55 + rng() * 0.45;
          y.fillStyle = warm ? `rgb(${255 * k | 0},${(195 + rng() * 30) * k | 0},${(115 + rng() * 40) * k | 0})` : `rgb(${150 * k | 0},${190 * k | 0},${235 * k | 0})`;
          y.fillRect(left + (ww * m) / panes + 2, top + 2, ww / panes - 4, wh - 4);
        }
      }
    }
  }
  // grime at the base
  const gr = x.createLinearGradient(0, H * 0.8, 0, H); gr.addColorStop(0, "rgba(0,0,0,0)"); gr.addColorStop(1, "rgba(0,0,0,.25)"); x.fillStyle = gr; x.fillRect(0, H * 0.8, W, H * 0.2);
  const map = new THREE.CanvasTexture(c), emissiveMap = new THREE.CanvasTexture(e);
  map.colorSpace = emissiveMap.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 4;
  return { map, emissiveMap };
}

function roofTex(rng) {
  const c = document.createElement("canvas"); c.width = c.height = 128; const x = c.getContext("2d");
  noisy(x, 128, 128, "#56595a", 0.14, rng);
  x.strokeStyle = "rgba(0,0,0,.2)"; for (let i = 0; i < 128; i += 32) { x.beginPath(); x.moveTo(i, 0); x.lineTo(i, 128); x.stroke(); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

function corrugated(color, rng) {
  const c = document.createElement("canvas"); c.width = 128; c.height = 64; const x = c.getContext("2d");
  noisy(x, 128, 64, hex(color), 0.06, rng);
  for (let i = 0; i < 128; i += 6) { x.fillStyle = "rgba(0,0,0,.22)"; x.fillRect(i, 0, 2, 64); x.fillStyle = "rgba(255,255,255,.1)"; x.fillRect(i + 3, 0, 1, 64); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}

// a box building with facades on all four sides, a gravel roof, parapet and plinth. Returns { mesh, lit }.
function block(w, h, d, { color, style, floors, lit, rng, trim = 0xc9ccc4 }) {
  const front = facade(w, h, { color, style, floors, lit, rng }), side = facade(d, h, { color, style, floors, lit, rng });
  const mk = (t) => new THREE.MeshStandardMaterial({ map: t.map, emissiveMap: t.emissiveMap, emissive: 0xffffff, emissiveIntensity: 1, roughness: 0.75, metalness: 0.1 });
  const fm = mk(front), sm = mk(side), roof = new THREE.MeshStandardMaterial({ map: roofTex(rng), roughness: 0.95 });
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), [sm, sm, roof, roof, fm, fm]); body.position.y = h / 2; body.castShadow = body.receiveShadow = true; g.add(body);
  const tm = mat(trim, { roughness: 0.6 });
  // parapet (four thin walls on the roof edge) + plinth
  for (const [pw, pd, px, pz] of [[w + 0.08, 0.08, 0, d / 2], [w + 0.08, 0.08, 0, -d / 2], [0.08, d, w / 2, 0], [0.08, d, -w / 2, 0]]) { const p = box(pw, 0.22, pd, tm); p.position.set(px, h + 0.1, pz); g.add(p); }
  const pl = box(w + 0.12, 0.16, d + 0.12, mat(shade(color, -0.12))); pl.position.y = 0.08; g.add(pl);
  // fm/sm are both driven together: keep sm in sync via onBeforeRender-free trick (shared intensity setter)
  const lit_ = fm; Object.defineProperty(sm, "emissiveIntensity", { get: () => lit_.emissiveIntensity, set: () => {} });
  return { group: g, lit: fm, body };
}

function entrance(g, x, z, w = 0.9, rng) {
  const door = box(w, 0.75, 0.05, mat(0x1d2a33, { metalness: 0.6, roughness: 0.25 })); door.position.set(x, 0.45, z + 0.03); g.add(door);
  const frame = box(w + 0.12, 0.08, 0.06, mat(0xa9a798)); frame.position.set(x, 0.86, z + 0.04); g.add(frame);
  const canopy = box(w + 0.5, 0.06, 0.55, mat(0x8c8f80)); canopy.position.set(x, 0.98, z + 0.3); g.add(canopy);
  for (const s of [-1, 1]) { const post = box(0.05, 0.92, 0.05, mat(0x545b50)); post.position.set(x + s * (w / 2 + 0.18), 0.5, z + 0.52); g.add(post); }
  const lamp = new THREE.Mesh(new THREE.BoxGeometry(w * 0.6, 0.03, 0.06), new THREE.MeshStandardMaterial({ color: 0x222, emissive: 0xfff2d0, emissiveIntensity: 1.5 }));
  lamp.position.set(x, 0.94, z + 0.45); g.add(lamp);
}

const STEEL = () => mat(0x6b7178, { metalness: 0.7, roughness: 0.4 });

export const BUILDERS = {
  factory(g, c, rng) {     // brick hall with a sawtooth north-light roof, loading dock, banded chimney
    const { group, lit } = block(3.4, 1.8, 2.6, { color: shade(c, -0.05), style: "brick", floors: 2, lit: 0.6, rng }); g.add(group);
    // sawtooth roof: one extruded profile (vertical glazed faces + slopes) across the hall
    const W = 3.4, D = 2.6, n = 4, tw = W / n, th = 0.55, prof = new THREE.Shape();
    prof.moveTo(-W / 2, 0);
    for (let i = 0; i < n; i++) { const x0 = -W / 2 + i * tw; prof.lineTo(x0, th); prof.lineTo(x0 + tw, 0); }
    prof.lineTo(-W / 2, 0);
    const roofGeo = new THREE.ExtrudeGeometry(prof, { depth: D, bevelEnabled: false }); roofGeo.translate(0, 0, -D / 2);
    const roofM = mat(0x8a8f94, { metalness: 0.45, roughness: 0.5 }), saw = new THREE.Mesh(roofGeo, roofM);
    saw.position.y = 1.8; saw.castShadow = saw.receiveShadow = true; g.add(saw);
    const glazing = new THREE.MeshStandardMaterial({ color: 0x9cc0d6, metalness: 0.85, roughness: 0.12, emissive: 0xffd28a, emissiveIntensity: 0 });
    for (let i = 0; i < n; i++) { const pane = new THREE.Mesh(new THREE.PlaneGeometry(D - 0.1, th - 0.08), glazing);
      pane.rotation.y = -Math.PI / 2; pane.position.set(-W / 2 + i * tw - 0.005, 1.8 + th / 2, 0); g.add(pane); }
    Object.defineProperty(glazing, "emissiveIntensity", { get: () => lit.emissiveIntensity * 0.6, set: () => {} });
    for (let i = 0; i < 2; i++) { const d = box(0.8, 0.85, 0.05, new THREE.MeshStandardMaterial({ map: corrugated(0xa9adb0, rng), metalness: 0.5, roughness: 0.5 })); d.position.set(-0.8 + i * 1.1, 0.5, 1.33); g.add(d); }
    const dock = box(2.4, 0.25, 0.5, mat(0x8a8d86)); dock.position.set(-0.25, 0.12, 1.55); g.add(dock);
    const ch = cyl(0.22, 0.3, 2.6, mat(0x7a5040)); ch.position.set(1.3, 2.3, -0.8); g.add(ch);
    for (const yy of [2.6, 3.3]) { const band = cyl(0.25, 0.25, 0.12, mat(0xd8d2c4)); band.position.set(1.3, yy, -0.8); g.add(band); }
    g.userData.smoke = new THREE.Vector3(1.3, 3.7, -0.8);
    return lit;
  },
  vault(g, c, rng) {       // data centre: windowless louvred panels, cooling units, secure door, fence
    const { group, lit } = block(3, 1.9, 3, { color: shade(c, -0.08), style: "panel", floors: 1, lit: 0, rng, trim: 0x9da2a0 }); g.add(group);
    for (let i = 0; i < 4; i++) { const cu = box(0.6, 0.35, 0.6, mat(0xb9bdbf)); cu.position.set(-1 + (i % 2) * 1.0, 2.15, -0.7 + Math.floor(i / 2) * 1.0); g.add(cu);
      const fan = cyl(0.22, 0.22, 0.03, mat(0x2d3135)); fan.position.set(cu.position.x, 2.34, cu.position.z); g.add(fan); }
    const door = box(0.8, 0.95, 0.06, mat(0x9aa1a6, { metalness: 0.8, roughness: 0.3 })); door.position.set(0, 0.55, 1.53); g.add(door);
    const strip = new THREE.Mesh(new THREE.BoxGeometry(2.8, 0.05, 0.02), new THREE.MeshStandardMaterial({ color: 0x062018, emissive: 0x3dffb0, emissiveIntensity: 0.9 }));
    strip.position.set(0, 1.55, 1.52); g.add(strip);
    return strip.material;
  },
  garage(g, c, rng) {      // workshop: three ribbed roll-up doors, office annex with windows
    const { group, lit } = block(2.6, 1.4, 2.6, { color: c, style: "panel", floors: 1, lit: 0, rng }); group.position.x = -0.5; g.add(group);
    const rib = corrugated(0xb8bcc0, rng); rib.repeat.set(1, 2);
    for (let i = 0; i < 2; i++) { const d = box(0.95, 1.0, 0.05, new THREE.MeshStandardMaterial({ map: rib, metalness: 0.5, roughness: 0.45 })); d.position.set(-1.1 + i * 1.15, 0.55, 1.33); g.add(d); }
    const office = block(1.2, 1.9, 1.8, { color: shade(c, 0.08), style: "office", floors: 2, lit: 0.7, rng }); office.group.position.set(1.4, 0, 0.2); g.add(office.group);
    entrance(g, 1.4, 1.1, 0.6, rng);
    return office.lit;
  },
  dome(g, c, rng) {        // greenhouse: glass dome with solid steel ribs over a concrete ring, planting inside
    const base = cyl(1.85, 1.95, 0.7, mat(shade(c, -0.05))); base.position.y = 0.35; g.add(base);
    // inside first (drawn before the glass): a soil bed, small trees and shrubs that show through the glass
    const soil = cyl(1.62, 1.62, 0.06, mat(0x4a3a28)); soil.position.y = 0.73; g.add(soil);
    const trunkM = mat(0x6b4a2e), leafM = [mat(0x3f7d3a), mat(0x5a9a42), mat(0x2f6b3f)];
    const trees = [[0, 0, 1.0], [-0.75, 0.35, 0.7], [0.7, -0.4, 0.75], [0.35, 0.8, 0.6], [-0.5, -0.75, 0.65]];
    for (const [x, z, h] of trees) {
      const t = cyl(0.04, 0.06, h * 0.55, trunkM, 6); t.position.set(x, 0.76 + h * 0.27, z); g.add(t);
      const crown = new THREE.Mesh(new THREE.IcosahedronGeometry(h * 0.32, 0), leafM[Math.floor(rng() * 3)]);
      crown.position.set(x, 0.76 + h * 0.62, z); crown.rotation.y = rng() * 3; crown.castShadow = true; g.add(crown);
    }
    for (let i = 0; i < 9; i++) {      // low shrubs around the edge
      const a = (i / 9) * Math.PI * 2 + rng() * 0.3, r = 1.2 + rng() * 0.25;
      const b = new THREE.Mesh(new THREE.IcosahedronGeometry(0.13 + rng() * 0.08, 0), leafM[i % 3]);
      b.position.set(Math.cos(a) * r, 0.84, Math.sin(a) * r); g.add(b);
    }
    // glass: clear and slightly green, no depth write so the planting stays visible from every angle
    const glass = new THREE.Mesh(new THREE.SphereGeometry(1.7, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2),
      // plain transparency: a transmissive material makes three render the whole scene one more time, for this one dome
      new THREE.MeshStandardMaterial({ color: 0xd8f0e4, transparent: true, opacity: 0.22, roughness: 0.05, metalness: 0.1,
        emissive: 0x2a5a3a, emissiveIntensity: 0.15, depthWrite: false, side: THREE.DoubleSide }));
    glass.position.y = 0.7; glass.renderOrder = 2; g.add(glass);
    // steel frame as real (thin) geometry: meridian ribs and horizontal rings, merged into one mesh
    const steel = mat(0xcfd2cc, { metalness: 0.6, roughness: 0.4 }), parts = [];
    for (let i = 0; i < 8; i++) {      // ribs: quarter circles from the ring to the top
      const rib = new THREE.TorusGeometry(1.72, 0.022, 4, 24, Math.PI / 2);
      rib.rotateY((i / 8) * Math.PI * 2); parts.push(rib);
    }
    for (const lat of [0.38, 0.8, 1.2]) {   // rings at three heights
      const ring = new THREE.TorusGeometry(Math.sqrt(Math.max(0, 1.72 * 1.72 - lat * lat)), 0.02, 4, 40);
      ring.rotateX(Math.PI / 2); ring.translate(0, lat, 0); parts.push(ring);
    }
    const frame = new THREE.Mesh(mergeGeometries(parts.map((p) => p.toNonIndexed())), steel);
    frame.position.y = 0.7; frame.castShadow = true; g.add(frame);
    entrance(g, 0, 1.85, 0.7, rng);
    return glass.material;
  },
  command(g, c, rng) {     // glass office tower: curtain wall, crown, antenna mast, dish
    const { group, lit } = block(2.4, 3.6, 2.4, { color: 0x3a4a58, style: "band", floors: 5, lit: 0.75, rng, trim: 0xdfe3e6 }); g.add(group);
    const crown = box(2.0, 0.35, 2.0, mat(0xdfe3e6)); crown.position.y = 3.95; g.add(crown);
    const mast = cyl(0.05, 0.05, 1.6, STEEL()); mast.position.set(0.6, 4.9, 0.6); g.add(mast);
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.07, 8, 6), new THREE.MeshStandardMaterial({ color: 0x300, emissive: 0xff3020, emissiveIntensity: 2 })); tip.position.set(0.6, 5.72, 0.6); g.add(tip);
    const dish = new THREE.Mesh(new THREE.SphereGeometry(0.55, 20, 10, 0, Math.PI * 2, 0, Math.PI / 3), mat(0xe8ecef, { side: THREE.DoubleSide })); dish.position.set(-0.5, 4.3, -0.4); dish.rotation.x = -0.8; g.add(dish); g.userData.spin = dish;
    entrance(g, 0, 1.2, 1.0, rng);
    return lit;
  },
  hangar(g, c, rng) {      // arched hangar with ribs and a big front door
    // half cylinder lying along z: theta PI/2..3PI/2 ends up as the upper half after rotating the axis onto z
    const shell = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.5, 3.6, 28, 1, true, Math.PI / 2, Math.PI), new THREE.MeshStandardMaterial({ map: corrugated(c, rng), metalness: 0.45, roughness: 0.5, side: THREE.DoubleSide }));
    shell.rotation.x = Math.PI / 2; shell.castShadow = shell.receiveShadow = true; g.add(shell);
    const back = new THREE.Mesh(new THREE.CircleGeometry(1.5, 24, 0, Math.PI), mat(shade(c, -0.1))); back.position.z = -1.8; back.rotation.y = Math.PI; g.add(back);
    for (let i = 0; i < 5; i++) { const rib = new THREE.Mesh(new THREE.TorusGeometry(1.52, 0.04, 6, 28, Math.PI), STEEL()); rib.position.z = -1.6 + i * 0.8; g.add(rib); }
    const door = new THREE.Mesh(new THREE.CircleGeometry(1.35, 24, 0, Math.PI), new THREE.MeshStandardMaterial({ map: corrugated(0x8a9096, rng), metalness: 0.5, roughness: 0.45 })); door.position.z = 1.81; g.add(door);
    const strip = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.05, 0.02), new THREE.MeshStandardMaterial({ color: 0x221a00, emissive: 0xffc860, emissiveIntensity: 1.2 })); strip.position.set(0, 1.25, 1.82); g.add(strip);
    return strip.material;
  },
  lab(g, c, rng) {         // stepped research building with glass bands and glowing process tubes
    const a = block(2.6, 1.5, 2.4, { color: shade(c, 0.06), style: "band", floors: 2, lit: 0.8, rng }); g.add(a.group);
    const b = block(1.6, 1.2, 1.6, { color: shade(c, 0.1), style: "band", floors: 1, lit: 0.8, rng }); b.group.position.set(-0.3, 1.5, -0.2); g.add(b.group);
    // process columns: steel vessels with a lit sight band (not glowing rods)
    const bandM = new THREE.MeshStandardMaterial({ color: 0x0c2a12, emissive: 0x6cff8a, emissiveIntensity: 0.9, roughness: 0.3 });
    for (const x of [-1.5, 1.5]) { const tube = cyl(0.17, 0.17, 2.1, mat(0x7c8474, { metalness: 0.5, roughness: 0.45 }), 14); tube.position.set(x, 1.05, 0.9); g.add(tube);
      const cap = cyl(0.06, 0.17, 0.16, mat(0x545b50, { metalness: 0.5 }), 14); cap.position.set(x, 2.18, 0.9); g.add(cap);
      for (const yy of [0.5, 1.7]) { const ring = cyl(0.185, 0.185, 0.05, mat(0x545b50, { metalness: 0.5 }), 14); ring.position.set(x, yy, 0.9); g.add(ring); }
      const band = cyl(0.176, 0.176, 0.16, bandM, 14); band.position.set(x, 1.1, 0.9); g.add(band); }
    entrance(g, 0.6, 1.2, 0.7, rng);
    Object.defineProperty(b.lit, "emissiveIntensity", { get: () => a.lit.emissiveIntensity, set: () => {} });
    return a.lit;
  },
  depot(g, c, rng) {       // shipping containers (corrugated, doors, ribs) and a small gantry
    const colors = [0x5d6b3c, 0x7a6e4c, 0x4a5a3a, 0x8a4a34, c, 0x6d7378];   // service colours: olive, sand, rust primer, grey
    for (let i = 0; i < 6; i++) {
      const t = corrugated(colors[i], rng); t.repeat.set(2, 1);
      const cont = box(1.4, 0.6, 0.62, new THREE.MeshStandardMaterial({ map: t, metalness: 0.35, roughness: 0.6 }));
      cont.position.set(-0.8 + (i % 2) * 1.55, 0.3 + Math.floor(i / 4) * 0.6, -0.9 + (i % 4 < 2 ? 0 : 0.75) + (i >= 4 ? 0.35 : 0)); g.add(cont);
    }
    for (const x of [-1.7, 1.7]) { const leg = box(0.1, 2.0, 0.1, mat(0xc0961f)); leg.position.set(x, 1.0, 0.9); g.add(leg); }
    const beam = box(3.5, 0.14, 0.14, mat(0xc0961f)); beam.position.set(0, 2.0, 0.9); g.add(beam);
    const hoist = box(0.3, 0.2, 0.24, mat(0x2c3034)); hoist.position.set(-0.6, 1.86, 0.9); g.add(hoist);
    const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.07, 8, 6), new THREE.MeshStandardMaterial({ color: 0x222, emissive: 0xffd28a, emissiveIntensity: 1.6 })); lamp.position.set(0, 1.9, 0.9); g.add(lamp);
    return lamp.material;
  },
  tower(g, c, rng) {       // round tower with ribbon windows and a cap
    const t = facade(Math.PI * 2 * 1.0, 4.4, { color: c, style: "band", floors: 6, lit: 0.6, rng });
    t.map.wrapS = t.emissiveMap.wrapS = THREE.RepeatWrapping;
    const m = new THREE.MeshStandardMaterial({ map: t.map, emissiveMap: t.emissiveMap, emissive: 0xffffff, emissiveIntensity: 1, roughness: 0.6, metalness: 0.15 });
    const body = cyl(1.0, 1.1, 4.4, m, 32); body.position.y = 2.2; g.add(body);
    // flush roof: a slim cornice ring and a parapet, not a lid wider than the tower
    const cornice = cyl(1.04, 1.04, 0.14, mat(0xc9ccc4), 32); cornice.position.y = 4.47; g.add(cornice);
    const roof = cyl(0.98, 0.98, 0.04, new THREE.MeshStandardMaterial({ map: roofTex(rng), roughness: 0.95 }), 32); roof.position.y = 4.55; g.add(roof);
    const plant = box(0.5, 0.3, 0.4, mat(0xa9aca2)); plant.position.set(0.2, 4.72, -0.1); g.add(plant);
    entrance(g, 0, 1.08, 0.7, rng);
    return m;
  },
};

// reflections for metal and glass: a neutral studio environment, kept subtle
export async function addEnvironment(renderer, scene) {
  try {
    const { RoomEnvironment } = await import("/static/vendor/three-addons/environments/RoomEnvironment.js");
    const pm = new THREE.PMREMGenerator(renderer);
    scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environmentIntensity = 0.22;
    pm.dispose();
  } catch (e) { console.warn("environment map unavailable", e); }
}

// --- site kit: construction site, tower crane, token silo, warning beacon, team flag ------------------------------
// Real geometry (merged per material), no wireframes or see-through stand-ins.
const Y = new THREE.Vector3(0, 1, 0);
const part = (geo, x = 0, y = 0, z = 0, ry = 0) => { if (ry) geo.rotateY(ry); geo.translate(x, y, z); return geo; };
const bx = (w, h, d, x, y, z, ry) => part(new THREE.BoxGeometry(w, h, d), x, y, z, ry);
// a square bar from a to b
function bar(a, b, t = 0.05) {
  const d = new THREE.Vector3().subVectors(b, a), len = d.length(), g = new THREE.BoxGeometry(t, len, t);
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(Y, d.normalize())); g.translate((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2); return g;
}
const V = (x, y, z) => new THREE.Vector3(x, y, z);
const solid = (geos, m, shadow = true) => { const mesh = new THREE.Mesh(mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g))), m); mesh.castShadow = shadow; mesh.receiveShadow = true; return mesh; };
// vertex-painted parts: many coloured pieces merge into one mesh with one shared material (few draw calls)
const _c = new THREE.Color();
function paint(geo, color, vary = 0) {
  const g = geo.index ? geo.toNonIndexed() : geo, n = g.attributes.position.count, a = new Float32Array(n * 3); _c.set(color);
  for (let i = 0; i < n; i += 3) { const k = 1 + (vary ? (Math.random() - 0.5) * vary : 0);   // per face, so facets read
    for (let j = 0; j < 3 && i + j < n; j++) a.set([_c.r * k, _c.g * k, _c.b * k], (i + j) * 3); }
  g.setAttribute("color", new THREE.BufferAttribute(a, 3)); return g;
}
const pb = (w, h, d, x, y, z, color, ry) => paint(bx(w, h, d, x, y, z, ry), color);
const pcyl = (r1, r2, h, x, y, z, color, seg = 10, axis = "y") => { const g = new THREE.CylinderGeometry(r1, r2, h, seg); if (axis === "x") g.rotateZ(Math.PI / 2); if (axis === "z") g.rotateX(Math.PI / 2); g.translate(x, y, z); return paint(g, color); };
const pbar = (a, b, t, color) => paint(bar(a, b, t), color);
// extrude a side profile [[z, y], ...] across the width (x), centred
function profile(pts, width, color) {
  const s = new THREE.Shape(); pts.forEach(([z, y], i) => (i ? s.lineTo(z, y) : s.moveTo(z, y))); s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: width, bevelEnabled: false }); g.rotateY(-Math.PI / 2); g.translate(width / 2, 0, 0); return paint(g, color);
}
const VC = { flat: new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.82, metalness: 0.08 }),
  smooth: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8, metalness: 0.1 }) };
const vcMesh = (geos, { smooth = false, shadow = true } = {}) => { const m = new THREE.Mesh(mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g))), smooth ? VC.smooth : VC.flat); m.castShadow = shadow; m.receiveShadow = true; return m; };
export const kit = { part, bx, bar, V, solid, paint, pb, pcyl, pbar, profile, vcMesh, VC, merge: (geos) => mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g))) };

const SITE = {
  tube: mat(0x8e959a, { metalness: 0.55, roughness: 0.45 }), plank: mat(0xa5855a, { roughness: 0.95 }), net: mat(0x4f6b45, { roughness: 1, side: THREE.DoubleSide }),
  crane: mat(0xd29a1c, { metalness: 0.3, roughness: 0.55 }), dark: mat(0x2c3034, { metalness: 0.4, roughness: 0.6 }), concrete: mat(0x9a9a92, { roughness: 0.95 }),
  brick: mat(0x9a5a42, { roughness: 0.95 }), sand: mat(0xc2a878, { roughness: 1 }), steel: mat(0x6b7178, { metalness: 0.7, roughness: 0.4 }),
};

// Scaffolding around a footprint (w x d), one mesh set per lift so it can follow the building as it rises.
// setHeight(h): show the lifts up to just above the current top of the walls.
export function scaffolding(w, d, fullH) {
  const g = new THREE.Group(), L = 0.8, lifts = Math.max(2, Math.ceil((fullH + 0.3) / L)), hw = w / 2 + 0.28, hd = d / 2 + 0.28;
  const ring = [];                          // standards around the perimeter, about one per unit
  const nx = Math.max(2, Math.round((2 * hw) / 1.0)), nz = Math.max(2, Math.round((2 * hd) / 1.0));
  for (let i = 0; i <= nx; i++) { ring.push([-hw + (2 * hw * i) / nx, hd]); }
  for (let i = 1; i <= nz; i++) { ring.push([hw, hd - (2 * hd * i) / nz]); }
  for (let i = 1; i <= nx; i++) { ring.push([hw - (2 * hw * i) / nx, -hd]); }
  for (let i = 1; i < nz; i++) { ring.push([-hw, -hd + (2 * hd * i) / nz]); }
  const levels = [];
  for (let k = 0; k < lifts; k++) {
    const y0 = k * L, y1 = y0 + L, tubes = [], planks = [], nets = [];
    ring.forEach(([x, z], i) => {
      const [x2, z2] = ring[(i + 1) % ring.length];
      tubes.push(bar(V(x, y0, z), V(x, y1 + (k === lifts - 1 ? 0.35 : 0), z), 0.06));          // standard
      tubes.push(bar(V(x, y1, z), V(x2, y1, z2), 0.045));                                     // ledger
      tubes.push(bar(V(x, y1 - 0.42, z), V(x2, y1 - 0.42, z2), 0.035));                       // guard rail
      if ((i + k) % 3 === 0) tubes.push(bar(V(x, y0, z), V(x2, y1, z2), 0.035));              // brace
      const mx = (x + x2) / 2, mz = (z + z2) / 2, len = Math.hypot(x2 - x, z2 - z), along = Math.abs(x2 - x) > Math.abs(z2 - z);
      const inx = -Math.sign(mx) * (along ? 0 : 0.14), inz = -Math.sign(mz) * (along ? 0.14 : 0);
      planks.push(bx(along ? len : 0.3, 0.04, along ? 0.3 : len, mx + inx, y1 - 0.75, mz + inz));   // deck boards on the inside
      if (k > 0 && (i * 7 + k * 3) % 6 === 0) nets.push(bx(along ? len - 0.08 : 0.012, L - 0.1, along ? 0.012 : len - 0.08, mx, y0 + L / 2, mz));   // debris netting on some bays
    });
    const lv = new THREE.Group(); lv.add(solid(tubes, SITE.tube), solid(planks, SITE.plank)); if (nets.length) lv.add(solid(nets, SITE.net));
    lv.userData.y0 = y0; g.add(lv); levels.push(lv);
  }
  return { group: g, setHeight(h) { for (const lv of levels) lv.visible = lv.userData.y0 < h + 0.25; } };
}

// materials waiting on the pad while a base is being built: brick pallets, a beam stack, a sand heap, a cable drum
export function siteMaterials(rng) {
  const g = new THREE.Group(), bricks = [], wood = [], steel = [];
  for (const [x, z] of [[-1.9, 1.75], [-1.25, 1.8]]) { wood.push(bx(0.5, 0.06, 0.4, x, 0.09, z)); for (let k = 0; k < 2 + Math.floor(rng() * 2); k++) bricks.push(bx(0.44, 0.14, 0.34, x, 0.19 + k * 0.145, z, (rng() - 0.5) * 0.08)); }
  for (let k = 0; k < 5; k++) steel.push(bx(1.5, 0.07, 0.07, 1.3, 0.1 + Math.floor(k / 3) * 0.075, 1.75 + (k % 3) * 0.09, 0.06));
  wood.push(bx(0.08, 0.06, 0.4, 0.8, 0.07, 1.84), bx(0.08, 0.06, 0.4, 1.8, 0.07, 1.84));
  g.add(solid(bricks, SITE.brick), solid(wood, SITE.plank), solid(steel, SITE.steel));
  const heap = new THREE.Mesh(new THREE.ConeGeometry(0.45, 0.34, 9), SITE.sand); heap.position.set(2.05, 0.2, 0.9); heap.castShadow = heap.receiveShadow = true; g.add(heap);
  const drum = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.24, 14), SITE.plank); drum.rotation.z = Math.PI / 2; drum.position.set(-2.1, 0.25, 0.7); drum.castShadow = true; g.add(drum);
  return g;
}

// Tower crane: lattice mast, slewing jib and counter-jib with ballast, apex with tie rods, cab, trolley and hook.
export function towerCrane(H = 6.4) {
  const g = new THREE.Group(), s = 0.19, mastG = [bx(0.9, 0.16, 0.9, 0, 0.08, 0)];
  for (const [x, z] of [[-s, -s], [s, -s], [s, s], [-s, s]]) mastG.push(bar(V(x, 0.1, z), V(x, H, z), 0.055));
  const bays = Math.round(H / 0.42);
  for (let k = 0; k < bays; k++) { const y0 = 0.16 + (k * (H - 0.16)) / bays, y1 = 0.16 + ((k + 1) * (H - 0.16)) / bays, f = k % 2 ? 1 : -1;
    mastG.push(bar(V(-s * f, y0, s), V(s * f, y1, s), 0.03), bar(V(s, y0, -s * f), V(s, y1, s * f), 0.03), bar(V(s * f, y0, -s), V(-s * f, y1, -s), 0.03), bar(V(-s, y0, s * f), V(-s, y1, -s * f), 0.03));
    mastG.push(bar(V(-s, y1, s), V(s, y1, s), 0.03), bar(V(s, y1, s), V(s, y1, -s), 0.03), bar(V(s, y1, -s), V(-s, y1, -s), 0.03), bar(V(-s, y1, -s), V(-s, y1, s), 0.03)); }
  g.add(solid(mastG, SITE.crane));
  const base = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.14, 1.3), SITE.concrete); base.position.y = 0.05; base.receiveShadow = true; g.add(base);
  const slew = new THREE.Group(); slew.position.y = H; g.add(slew);
  const JL = 4.9, CL = 1.6, top = 0.95, jibG = [bx(0.5, 0.12, 0.5, 0, 0.06, 0)];
  // jib: triangular truss (two bottom chords, one top chord), counter-jib: flat frame
  jibG.push(bar(V(0.2, 0.12, 0.13), V(JL, 0.12, 0.13), 0.05), bar(V(0.2, 0.12, -0.13), V(JL, 0.12, -0.13), 0.05), bar(V(0.2, 0.42, 0), V(JL - 0.3, 0.42, 0), 0.05));
  const nb = 12; for (let k = 0; k < nb; k++) { const x0 = 0.2 + (k * (JL - 0.5)) / nb, x1 = 0.2 + ((k + 1) * (JL - 0.5)) / nb, xm = (x0 + x1) / 2;
    jibG.push(bar(V(x0, 0.12, 0.13), V(xm, 0.42, 0), 0.026), bar(V(xm, 0.42, 0), V(x1, 0.12, 0.13), 0.026), bar(V(x0, 0.12, -0.13), V(xm, 0.42, 0), 0.026), bar(V(xm, 0.42, 0), V(x1, 0.12, -0.13), 0.026), bar(V(x0, 0.12, 0.13), V(x0, 0.12, -0.13), 0.026)); }
  jibG.push(bar(V(-CL, 0.12, 0.13), V(0, 0.12, 0.13), 0.05), bar(V(-CL, 0.12, -0.13), V(0, 0.12, -0.13), 0.05));
  for (let k = 0; k <= 4; k++) jibG.push(bar(V((-CL * k) / 4, 0.12, 0.13), V((-CL * k) / 4, 0.12, -0.13), 0.03));
  for (const z of [0.1, -0.1]) jibG.push(bar(V(0, 0.1, z), V(0, top, 0), 0.05));                 // apex (cat head)
  slew.add(solid(jibG, SITE.crane));
  slew.add(solid([bar(V(0, top, 0), V(JL * 0.62, 0.44, 0), 0.02), bar(V(0, top, 0), V(-CL + 0.15, 0.16, 0), 0.02)], SITE.dark, false));   // tie rods
  slew.add(solid([bx(0.5, 0.42, 0.44, -CL + 0.3, 0.0, 0), bx(0.2, 0.36, 0.44, -CL + 0.72, 0.0, 0)], SITE.concrete));                       // ballast
  slew.add(solid([bx(0.36, 0.34, 0.34, 0.28, -0.2, 0.3)], mat(0xd8d4c8, { roughness: 0.6 })));                                             // cab
  slew.add(solid([bx(0.3, 0.16, 0.02, 0.28, -0.14, 0.475), bx(0.02, 0.16, 0.26, 0.465, -0.14, 0.3)], mat(0x2d4250, { metalness: 0.8, roughness: 0.15 }), false));
  const trolley = new THREE.Group(); trolley.position.x = 3; slew.add(trolley);
  trolley.add(solid([bx(0.3, 0.07, 0.34, 0, 0.07, 0)], SITE.dark));
  const cable = new THREE.Mesh(new THREE.BoxGeometry(0.018, 1, 0.018), SITE.dark); trolley.add(cable);
  const hook = new THREE.Group(); trolley.add(hook);
  hook.add(solid([bx(0.14, 0.16, 0.1, 0, 0.0, 0)], SITE.crane));
  hook.add(solid([bar(V(0, -0.08, 0), V(0.3, -0.42, 0.22), 0.012), bar(V(0, -0.08, 0), V(-0.3, -0.42, 0.22), 0.012), bar(V(0, -0.08, 0), V(0.3, -0.42, -0.22), 0.012), bar(V(0, -0.08, 0), V(-0.3, -0.42, -0.22), 0.012)], SITE.dark, false));
  hook.add(solid([bx(0.7, 0.09, 0.5, 0, -0.47, 0), bx(0.62, 0.2, 0.42, 0, -0.33, 0)], SITE.concrete));
  const lampM = new THREE.MeshStandardMaterial({ color: 0x330000, emissive: 0xff3020, emissiveIntensity: 2 });
  const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.06, 6, 4), lampM); lamp.position.set(0, top + 0.06, 0); slew.add(lamp);
  const anim = (t) => {   // slew between the yard and the roof, trolley in and out, hook lifting and lowering
    slew.rotation.y = 0.9 + Math.sin(t * 0.25) * 1.1; trolley.position.x = 2.4 + Math.sin(t * 0.18) * 1.6;
    const drop = 2.6 + Math.sin(t * 0.4) * 1.9; cable.scale.y = drop; cable.position.y = -drop / 2; hook.position.y = -drop;
    lampM.emissiveIntensity = Math.sin(t * 3) > 0 ? 2.5 : 0.3; };
  return { group: g, anim };
}

// Token silo: a ribbed steel tank on a plinth with a ladder, a feed pipe and a sight glass on the camera side.
// `fill` is the lit column in the sight glass: scale.y 0..1 = how full (its base is the bottom of the glass).
export function tokenSilo(glow = 0xffb84a) {
  const g = new THREE.Group(), R = 0.46, H = 2.0, shellM = mat(0x7c8474, { metalness: 0.45, roughness: 0.5 }), trimM = mat(0x545b50, { metalness: 0.5, roughness: 0.5 });
  const cylG = (r1, r2, h, y, seg = 18) => part(new THREE.CylinderGeometry(r1, r2, h, seg), 0, y, 0);
  g.add(solid([cylG(R, R, H, 0.22 + H / 2), cylG(0.12, R, 0.3, 0.22 + H + 0.15), cylG(0.12, 0.12, 0.08, 0.22 + H + 0.34, 10)], shellM));
  const trim = [cylG(R + 0.1, R + 0.14, 0.22, 0.11, 8)];
  for (const y of [0.3, 0.95, 1.6, 2.18]) trim.push(cylG(R + 0.025, R + 0.025, 0.06, y));
  // ladder up the back-left, feed pipe down to the ground
  for (const dx of [-0.09, 0.09]) trim.push(bar(V(-R - 0.05, 0.22, dx), V(-R - 0.05, 2.3, dx), 0.025));
  for (let y = 0.4; y < 2.3; y += 0.22) trim.push(bar(V(-R - 0.05, y, -0.09), V(-R - 0.05, y, 0.09), 0.02));
  trim.push(bar(V(0, 2.5, 0), V(0, 2.72, 0), 0.07), bar(V(0, 2.72, 0), V(0, 2.72, -R - 0.14), 0.07), bar(V(0, 2.72, -R - 0.14), V(0, 0.1, -R - 0.14), 0.07));
  g.add(solid(trim, trimM));
  // sight glass: a dark recessed slot with the lit level column in it, turned to face the camera (+x +z)
  const gauge = new THREE.Group(); gauge.rotation.y = Math.PI / 4; g.add(gauge);
  const GH = 1.62, slot = new THREE.Mesh(new THREE.BoxGeometry(0.2, GH + 0.1, 0.05), mat(0x15181a, { roughness: 0.4, metalness: 0.3 })); slot.position.set(0, 0.36 + GH / 2, R); gauge.add(slot);
  gauge.add(solid([bx(0.03, GH + 0.14, 0.07, -0.115, 0.36 + GH / 2, R), bx(0.03, GH + 0.14, 0.07, 0.115, 0.36 + GH / 2, R), bx(0.26, 0.03, 0.07, 0, 0.3, R), bx(0.26, 0.03, 0.07, 0, 0.42 + GH, R)], trimM));
  const fillG = new THREE.BoxGeometry(0.13, GH, 0.03); fillG.translate(0, GH / 2, 0);
  const fill = new THREE.Mesh(fillG, new THREE.MeshStandardMaterial({ color: 0x1a1206, emissive: glow, emissiveIntensity: 1.5, roughness: 0.4 }));
  fill.position.set(0, 0.36, R + 0.022); gauge.add(fill);
  const ticks = []; for (let k = 1; k < 4; k++) ticks.push(bx(0.05, 0.012, 0.01, 0.075, 0.36 + (GH * k) / 4, R + 0.03));
  gauge.add(solid(ticks, mat(0xd8d4c8), false));
  return { group: g, fill };
}

// Warning beacon for a base that needs attention (login): a mast with a red lamp; war3d blinks `lampM`.
export function warningBeacon() {
  const g = new THREE.Group();
  g.add(solid([bx(0.22, 0.1, 0.22, 0, 0.05, 0), bar(V(0, 0.1, 0), V(0, 1.9, 0), 0.06), bx(0.16, 0.05, 0.16, 0, 1.92, 0)], SITE.dark));
  const lampM = new THREE.MeshStandardMaterial({ color: 0x5a0a06, emissive: 0xff3b2c, emissiveIntensity: 2.6, roughness: 0.3 });
  const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.16, 10), lampM); lamp.position.y = 2.03; g.add(lamp);
  const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.095, 0.095, 0.03, 10), SITE.dark); cap.position.y = 2.125; g.add(cap);
  return { group: g, lampM };
}

// Team flag on a pole (the owner's colour): replaces glowing stripes. wave(t) moves the cloth a little.
export function teamFlag(team) {
  const g = new THREE.Group();
  g.add(solid([bx(0.16, 0.08, 0.16, 0, 0.04, 0), bar(V(0, 0.08, 0), V(0, 2.5, 0), 0.04)], SITE.steel));
  const geo = new THREE.PlaneGeometry(0.78, 0.44, 6, 1); geo.translate(0.41, 0, 0);
  const cloth = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: team, roughness: 0.85, side: THREE.DoubleSide })); cloth.position.y = 2.24; cloth.castShadow = true; g.add(cloth);
  const p = geo.attributes.position, x0 = Float32Array.from(p.array);
  return { group: g, wave(t, wind = 1) { for (let i = 0; i < p.count; i++) { const x = x0[i * 3]; p.setZ(i, Math.sin(x * 7 - t * 5) * 0.06 * x * (0.5 + wind)); p.setY(i, x0[i * 3 + 1] - x * x * 0.12); } p.needsUpdate = true; } };
}
