// War Room buildings, generated from code. Every facade is a canvas texture (window grid with frames, mullions,
// glass that reflects the sky, a few blinds) plus a matching emissive map, so single windows light up at night.
// Each builder returns the "lit" material; war3d drives its emissiveIntensity (cold = dark, active = bright).
import * as THREE from "/static/vendor/three.module.min.js";
import { supplyLamp } from "/static/js/supply.js";
import { baseOffline } from "/static/js/operations.js";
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

// Shared geometry helpers for the map.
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
const VC = { flat: new THREE.MeshStandardMaterial({ name: "Site kit", vertexColors: true, flatShading: true, roughness: 0.82, metalness: 0.08 }),
  smooth: new THREE.MeshStandardMaterial({ name: "Site kit", vertexColors: true, roughness: 0.8, metalness: 0.1 }) };
const vcMesh = (geos, { smooth = false, shadow = true } = {}) => { const m = new THREE.Mesh(mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g))), smooth ? VC.smooth : VC.flat); m.castShadow = shadow; m.receiveShadow = true; return m; };
export const kit = { part, bx, bar, V, solid, paint, pb, pcyl, pbar, profile, vcMesh, VC, merge: (geos) => mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g))) };

// Match the top of the ground floor and the highest fitting in Blender metres.
// The deck splits over the first roof, leaving the upper assemblies exposed.
const courses = {
  Hydro:[5.186,6.83], Archive:[5.26,6.06], Command:[3.32,7.42],
  Observatory:[2.90,7.36], Hangar:[3.11,7.40],
};

export function constructionFrame(models, body, lamp, role, initial) {
  const [floor, roof] = courses[role];
  const plane = new THREE.Plane(new THREE.Vector3(0,-1,0),0);
  const planes = [plane], materials = new Map(), originals = [];
  // Each site has one moving cut. Never change a material on the shared
  // catalogue. Layers exclude hidden roof geometry from the GTAO depth pass.
  body.traverse(o => {
    if (!o.isMesh) return;
    const source = o.material;
    let cut = materials.get(source);
    if (!cut) {
      cut = source === lamp ? lamp : source.clone();
      // A partially installed room is visible from inside and outside.
      if (cut !== lamp) cut.side = THREE.DoubleSide;
      cut.clippingPlanes = planes;
      cut.clipShadows = true;
      cut.needsUpdate = true;
      materials.set(source, cut);
    }
    originals.push({o, source, mask:o.layers.mask});
    o.layers.set(1);
    o.material = cut;
  });
  const variants = [];
  for (const model of [models.frame, models.frameHero]) {
    if (!model) continue;
    const root = model.scene.clone(true);
    const get = name => root.getObjectByName(name);
    variants.push({root, left:get("LeftDeck"), right:get("RightDeck"),
      posts:get("Columns"), top:get("Trusses")});
    root.visible = false;
    body.add(root);
  }
  let current, progress = initial;
  const smooth = THREE.MathUtils.smoothstep;
  return {
    plane, target:initial, height:0, shell:false,
    get progress() { return progress; },
    update(detail, dt, ground, scale) {
      const rig = variants[detail] || variants[0];
      if (rig !== current) {
        if (current) current.root.visible = false;
        current = rig;
      }
      // Interpolate only between reported positions, in either direction.
      // The first snapshot and a resumed stream never invent intervening work.
      progress += THREE.MathUtils.clamp(this.target - progress, -dt*36, dt*36);
      const poured = floor * smooth(progress, 27, 46);
      const cut = poured + (roof - floor) * smooth(progress, 50, 60);
      const width = 1 - smooth(progress, 46, 50);
      // Match the jack stroke to this design. As the deck advances, its
      // posts telescope into their shoes without lowering the upper chord.
      const reach = (floor - .35) * smooth(progress, 0, 27) * (1 - smooth(progress, 27, 46));
      const cap = smooth(reach, 0, 2.4);
      const rise = (reach - .79*cap)/4.2;
      rig.root.visible = width > 0;
      rig.left.position.y = rig.right.position.y = poured;
      rig.left.scale.x = rig.right.scale.x = width;
      rig.posts.visible = rig.top.visible = rise > 0;
      rig.posts.position.y = poured + .35;
      rig.posts.scale.y = rise;
      rig.top.position.y = rig.posts.position.y + 4.2*rise;
      rig.top.scale.y = cap;
      this.shell = cut > 0;
      // Keep the scaffold at its last lift while the shutters withdraw.
      this.height = Math.max(cut, rig.top.position.y + .79*cap);
      plane.constant = ground + cut*scale;
      return progress === 60;
    },
    dispose() {
      for (const rig of variants) body.remove(rig.root);
      for (const {o, source, mask} of originals) {
        o.material = source;
        o.layers.mask = mask;
      }
      for (const mat of materials.values()) if (mat !== lamp) mat.dispose();
      lamp.clippingPlanes = null;
      lamp.clipShadows = false;
      lamp.needsUpdate = true;
    },
  };
}

// The five Blender assemblies share the apron origin. Keep the per-project
// instruments independent, but share geometry, finishes and animation clips.
// Close-up and mid-distance views use the same clock and instrument state.
export function projectSite(models, name) {
  const group = new THREE.Group(), lamps = {}, variants = [];
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  const phase = hash % 997 / 997;
  let liftPhase = phase;
  for (const model of [models.infrastructure, models.infrastructureHero]) {
    if (!model) continue;
    const root = model.scene.clone(true);
    root.traverse(o => {
      const key = o.material?.name;
      if (key === "Alarm" || key === "Attention" || key === "Use" || key === "Obstacle") {
        o.material = lamps[key] ??= o.material.clone();
      }
    });
    const part = key => root.getObjectByName(key);
    const crane = part("Crane"), scaffold = part("Scaffold");
    const mixer = new THREE.AnimationMixer(crane);
    const clip = THREE.AnimationClip.findByName(model.clips, "lift");
    const lift = mixer.clipAction(clip).play();
    const lens = part("Lens"), mast = part("Mast"), fill = part("Fill"), lid = part("Lid");
    const height = lens.position.y - .408;
    const decks = [part("Deck0"), part("Deck1"), part("Deck2")];
    root.visible = crane.visible = scaffold.visible = fill.visible = false;
    group.add(root);
    variants.push({ root, crane, scaffold, decks, mixer, lift, duration: clip.duration,
      lens, mast, height, fill, lid });
  }

  let current, open = 0, raise = 0, warning = false, waiting = false, level = 0, offline = false;
  const clamp = THREE.MathUtils.clamp;
  return { group,
    sync(p, maximum, decision) {
      if (!variants.length) return;
      waiting = !!decision;
      const dark = baseOffline(p);
      if (dark !== offline) {
        offline = dark;
        lamps.Use.emissiveIntensity = dark ? 0 : 2;
      }
      const cut = p.login === "needs_login" || p.login === "wrong_auth";
      const signal = cut ? 0xff3b2c : supplyLamp(p);
      warning = !!signal || p.login === "renew_soon";
      lamps.Alarm.emissive.setHex(signal || 0xffae19);
      lamps.Alarm.color.setHex(0x441406);
      lamps.Use.emissive.setHex(p.provider === "local" ? 0x4da6e8 : 0xffb84a);
      lamps.Use.color.setHex(0x181a1b);
      level = p.tokens > 0 ? Math.max(.03, p.tokens / maximum) : 0;
    },
    delivery(progress) {
      if (lamps.Use && !offline) lamps.Use.emissiveIntensity = 2 + 2 * Math.sin(progress * Math.PI);
    },
    cancelDelivery() {
      if (lamps.Use) lamps.Use.emissiveIntensity = offline ? 0 : 2;
    },
    antenna(out) { (current || variants[0]).lens.getWorldPosition(out); },
    update(detail, building, height, t, dt, signal, halted = false) {
      if (signal != null) {
        warning = !!signal;
        if (signal) lamps.Alarm.emissive.setHex(signal);
      }
      const rig = variants[detail] || variants[0];
      if (!rig) return;
      if (current !== rig) {
        if (current) current.root.visible = false;
        current = rig;
        rig.root.visible = true;
      }
      const lifting = building && !offline && !halted;
      rig.crane.visible = rig.scaffold.visible = building;
      if (building) {
        // Both detail levels sample the same lift. Never catch up missed
        // time after a stop or a feed gap with a suspended load.
        if (lifting) liftPhase = (liftPhase + dt / rig.duration) % 1;
        if (rig.sample !== liftPhase) {
          rig.sample = liftPhase;
          rig.lift.time = liftPhase * rig.duration;
          rig.mixer.update(0);
        }
        lamps.Obstacle.emissiveIntensity = offline ? 0 : Math.sin((t + phase) * 3) > 0 ? 2.5 : .3;
        for (let k = 0; k < rig.decks.length; k++) {
          const deck = rig.decks[k];
          const rise = clamp((height + .25 - deck.position.y) * 4, 0, 1);
          deck.visible = rise > 0;
          if (rise) deck.scale.y = rise;
        }
      }
      rig.fill.visible = level > 0;
      if (level) rig.fill.scale.y = level;
      open = clamp(open + dt * (waiting ? 1.5 : -1.5), 0, 1);
      rig.lid.rotation.x = Math.PI / 2 - 1.85 * open * open * (3 - 2 * open);
      lamps.Attention.emissiveIntensity = open * (1.8 + .75 * Math.sin(3 * t));
      raise = clamp(raise + dt * (warning ? 1.6 : -1.6), 0, 1);
      rig.lens.position.y = .408 + rig.height * raise;
      rig.mast.scale.y = (rig.lens.position.y - rig.mast.position.y) / 1.69;
      lamps.Alarm.emissiveIntensity = warning ? (Math.sin(t * 6) > 0 ? 3.2 : .15) : 0;
      return lifting;
    },
    dispose() {
      for (const rig of variants) rig.mixer.stopAllAction();
      for (const lamp of Object.values(lamps)) lamp.dispose();
    },
  };
}

// Each gate serves one zone. Keep separate records of unresolved projects
// so a green build in another project cannot reset this wall.
export function gateDefence(models, portal, wallX) {
  const damaged = new Set(), lamps = {}, rigs = [];
  for (const model of [models.defence, models.defenceHero]) {
    if (!model) continue;
    const root = model.scene.clone(true);
    // The portal is built at half scale. Its accessories use map units.
    root.scale.setScalar(2);
    portal.add(root);
    root.traverse(o => {
      const key = o.material?.name;
      if (key === "Interlock lamp" || key === "Fault lens" || key === "Hot seam" || key === "Weld") {
        o.material = lamps[key] ??= o.material.clone();
      }
    });
    const part = name => root.getObjectByName(name);
    part("WallRail").position.x = wallX;
    const car = part("Carriage"), arc = part("Arc"), scar = part("Damage");
    arc.visible = scar.visible = root.visible = false;
    rigs.push({root, arc, scar, car, home:car.position.x, yaw:part("Traverse"),
      pitch:part("Cradle"), slide:part("Slide"), ram:part("Ram"), torch:part("Torch")});
  }
  if (!rigs.length) return null;
  const lamp = lamps["Interlock lamp"];
  lamp.color.setHex(0x320d07);
  lamp.emissiveIntensity = 0;
  // These points are static in world space. Place flashes on the real wall,
  // including for the two portals facing the opposite side of the map.
  const roof = portal.localToWorld(new THREE.Vector3(0, 6.16, .31));
  const fault = portal.localToWorld(new THREE.Vector3(2*wallX, 1.41, .64));
  let current, lock = 0, weld = 0, service = 0;
  const smooth = THREE.MathUtils.smoothstep;
  return {
    roof, fault, servicing:false,
    block(type) {
      if (type === "waf-blocked" && lock > 0) return;
      lock = 4;
      lamp.emissive.setHex(type === "waf-blocked" ? 0x16dfff : type === "scan-blocked" ? 0xff8b12 : 0xff2911);
    },
    fail(name) { damaged.add(name); weld = 7; },
    // An old failure shows the damage without repeating the response.
    mark(name) { damaged.add(name); },
    clear(name) {
      damaged.delete(name);
      if (!damaged.size) weld = 0;
    },
    update(t, dt, zoom, target) {
      const rig = rigs.length > 1 && zoom < 9 && target.distanceToSquared(roof) < 110 ? rigs[1] : rigs[0];
      if (rig !== current) {
        if (current) current.root.visible = false;
        current = rig;
        rig.root.visible = true;
      }
      lock = Math.max(0, lock - dt);
      const aimed = smooth(4-lock, 0, .38) * smooth(lock, 0, .65);
      rig.yaw.rotation.y = aimed * .54 * Math.sin(lock * 3);
      rig.pitch.rotation.x = aimed * .175;
      rig.slide.position.z = -.096 * aimed * Math.max(0, Math.sin(lock * 16));
      lamp.emissiveIntensity = aimed * (2.3 + 1.4 * Math.cos(lock * 16));

      // The weld is a finite response, never evidence the build has passed.
      // Leave the fault panel exposed until the feed reports recovery.
      weld = Math.max(0, weld - dt);
      rig.scar.visible = damaged.size > 0;
      const engaged = smooth(7-weld, 0, 1) * smooth(weld, 0, 1);
      // A scan finding sends the carriage on a slow inspection stroke.
      // Only a CI failure can expose the scar or strike a welding arc.
      const requested = this.servicing && !damaged.size ? 1 : 0;
      service += THREE.MathUtils.clamp(requested - service, -dt, dt);
      const inspection = service * (1 - engaged) * (.55 + .36 * Math.sin(t * .86));
      rig.car.position.x = rig.home * (1 - inspection) + engaged * (.219 * Math.cos(weld*2.36) - rig.home);
      rig.torch.position.y = -.174 - engaged * (.285 + .054 * Math.sin(weld*6.5));
      rig.ram.scale.y = -rig.torch.position.y;
      rig.arc.visible = engaged > .98;
      rig.arc.rotation.z = t * 8;
      lamps.Weld.emissiveIntensity = 4.8 + 2.8 * Math.sin(t * 37);
      lamps["Hot seam"].emissiveIntensity = .37 + 1.91 * engaged;
      lamps["Fault lens"].emissiveIntensity = 1.3 + Math.sin(t * 6);
    },
  };
}

// A live snapshot sets the initial height quietly. Only a live event can
// trigger a hoist. A later release dips the cloth before raising it again.
export function teamFlag(model, team, live) {
  const group = model?.scene.clone(true) || new THREE.Group();
  const cloth = group.getObjectByName("Carriage") || new THREE.Group();
  // Cloth geometry and normals stay on the GPU. Only the morph weights
  // and the two local materials belong to the project.
  let dye, lens;
  const folds = [];
  group.traverse(o => {
    if (o.material?.name === "Guidon") {
      dye = o.material = o.material.clone();
      dye.color.setHex(team);
    }
    if (o.material?.name === "Standard lens") lens = o.material = o.material.clone();
    if (o.morphTargetInfluences) {
      const {Swell, Roll, Slack} = o.morphTargetDictionary;
      folds.push({weights:o.morphTargetInfluences, Swell, Roll, Slack});
    }
  });
  cloth.position.y = live ? 2.24 : .75;
  let height = live ? 1 : 0, dip = 0, raising = false, lowering = false;
  return { group, cloth,
    dispose() { dye?.dispose(); lens?.dispose(); },
    sync(confirmed, p, ceremony) {
      if (lens) {
        const failed = p.pipeline?.live === "failed";
        const color = confirmed || ceremony ? 0x45ffb6 : failed ? 0xff9818 : 0x243136;
        lens.color.setHex(color);
        lens.emissive.setHex(color);
        lens.emissiveIntensity = baseOffline(p) || !(confirmed || ceremony || failed) ? 0 : 2;
      }
      if (ceremony) return;
      if (!confirmed) {
        raising = false;
        dip = 0;
        lowering = height > 0;
      } else if (!raising) {
        lowering = false;
        height = 1;
      }
    },
    hoist() {
      lowering = false;
      if (raising) return;
      dip = height > .99 ? .52 : 0;
      raising = true;
    },
    wave(t, wind, dt) {
      if (lowering) {
        height = Math.max(0, height - dt * .9);
        if (!height) lowering = false;
      } else if (dip > 0) {
        dip = Math.max(0, dip - dt);
        height = .36 + .64 * THREE.MathUtils.smoothstep(dip, 0, .52);
      } else if (raising) {
        height = Math.min(1, height + dt * .62);
        if (height === 1) raising = false;
      }
      cloth.position.y = .75 + 1.49 * height;
      const breeze = Math.min(1, wind);
      const phase = t*5.2 + group.parent.position.x*.46;
      const amplitude = .13 + .87*breeze;
      const swell = amplitude*Math.cos(phase), roll = -amplitude*Math.sin(phase);
      for (let i=0; i<folds.length; i++) {
        const {weights, Swell, Roll, Slack} = folds[i];
        weights[Swell] = swell;
        weights[Roll] = roll;
        weights[Slack] = 1 - .85*breeze;
      }
    },
  };
}

// The gantry is local to the project. The workpiece is part of the jig,
// never a cargo object. Only the registry event can send a ship to the dock.
export function createPackager(models, apron) {
  if (!models.packager) return null;
  const group = new THREE.Group(), variants = [];
  group.name = "Image works";
  group.position.set(0, .045, -2.54);
  group.scale.setScalar(.25);
  group.rotation.y = Math.PI;
  apron.add(group);
  let signal;
  for (const model of [models.packager, models.packagerHero]) {
    if (!model) continue;
    const root = model.scene.clone(true);
    root.traverse(o => {
      if (o.material?.name === "Packaging signal") o.material = signal ??= o.material.clone();
    });
    const mixer = new THREE.AnimationMixer(root);
    const clip = THREE.AnimationClip.findByName(model.clips, "work");
    mixer.clipAction(clip).play();
    root.visible = false;
    group.add(root);
    variants.push({root, mixer, shutter:root.getObjectByName("Shutter"), duration:clip.duration});
  }
  let current, running = false, open = false, phase = 0, travel = 0;
  return { group,
    sync(p) {
      group.visible = p.stage !== "Idea";
      running = !baseOffline(p) && p.release === "building";
      open = running || (!baseOffline(p) && p.release === "built");
      signal.emissive.setHex(running ? 0x68daff : 0x42ff9e);
      signal.emissiveIntensity = open ? 2 : 0;
    },
    update(detail, dt) {
      const rig = variants[detail] || variants[0];
      if (!group.visible) return;
      const changed = current !== rig;
      if (changed) {
        if (current) current.root.visible = false;
        current = rig;
        rig.root.visible = true;
      }
      travel = THREE.MathUtils.clamp(travel + (open ? dt : -dt)*1.4, 0, 1);
      rig.shutter.scale.y = 1 - .97*THREE.MathUtils.smoothstep(travel, 0, 1);
      // Freeze at the measured transition. A new poll, held TV frame or
      // camera cut must never start a cycle or advance an idle carriage.
      if (running) phase = (phase + dt) % rig.duration;
      if (changed || running) rig.mixer.setTime(phase);
    },
    dispose() {
      for (const rig of variants) rig.mixer.stopAllAction();
      signal.dispose();
    },
  };
}
