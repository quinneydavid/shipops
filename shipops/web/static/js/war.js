// War Room: the live projects as an RTS map, rendered with PixiJS (WebGL). Sprites: Kenney "Sci-Fi RTS" (CC0).
// Everything you see comes from /api/projects: where a project runs = which base, stage = construction, busyness =
// smoke + workers (overloaded = base under attack), tokens = silo fill, login problems = a blinking alert.
import { Application, Assets, Container, Graphics, Sprite, Text, TilingSprite } from "/static/vendor/pixi.min.mjs";

const S = (n) => `/static/sprites/${n}.png`;
const KIND = { factory: "Structure_05", vault: "Structure_07", garage: "Structure_03", dome: "Structure_07",
  command: "Structure_01", hangar: "Structure_02", lab: "Structure_06", depot: "Structure_11", tower: "Structure_09" };
const ZONES = {            // world coordinates (px); the map is 2400 x 1500
  core: { x: 300, y: 260, w: 760, h: 480, label: "CORE BASE", hq: "Structure_01" },
  edge: { x: 1560, y: 220, w: 640, h: 460, label: "EDGE OUTPOST", hq: "Structure_04" },
  yard: { x: 420, y: 900, w: 820, h: 440, label: "BUILD YARD", hq: "Structure_02" },
  lab: { x: 1640, y: 960, w: 560, h: 380, label: "LAB DEPOT", hq: "Structure_11" },
};
const zoneFor = (p) => p.stage === "Idea" ? "yard" : p.runs_on === "core" ? "core" : p.runs_on === "edge" ? "edge"
  : p.runs_on === "lab-docker" ? "lab" : "yard";
const label = (t, size = 14, color = 0xE9EEDC) => new Text({ text: t, style: { fontFamily: "monospace", fontSize: size, fill: color, stroke: { color: 0x050605, width: 4 } } });

export async function start(el) {
  const app = new Application();
  await app.init({ resizeTo: el, background: 0x07090a, antialias: true });
  el.appendChild(app.canvas);
  const names = ["Tile_41", "Tile_42", "Tile_13", "Tile_15", "Tile_03", "Structure_01", "Structure_02", "Structure_03",
    "Structure_04", "Structure_05", "Structure_06", "Structure_07", "Structure_08", "Structure_09", "Structure_11",
    "Structure_13", "Environment_01", "Environment_02", "Environment_05", "Environment_07", "Environment_12",
    "Unit_01", "Unit_02", "Unit_07", "Unit_10", "Unit_21", "Unit_32"];
  const tex = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await Assets.load(S(n))])));

  const world = new Container();
  app.stage.addChild(world);
  const ground = new TilingSprite({ texture: tex.Tile_41, width: 2400, height: 1500 });
  ground.tileScale.set(0.5);
  world.addChild(ground);
  for (let y = 0; y < 1500; y += 64) { // river
    for (const x of [1300, 1364]) { const w = new Sprite(tex.Tile_13); w.position.set(x, y); w.scale.set(0.5); world.addChild(w); }
  }
  for (let i = 0; i < 40; i++) { // scenery
    const t = new Sprite(tex[i % 3 ? "Tile_42" : "Tile_15"]);
    t.position.set(((i * 397) % 2300), ((i * 613) % 1400)); t.scale.set(0.5); t.alpha = 0.9; world.addChild(t);
  }
  for (const [k, z] of Object.entries(ZONES)) { // zones: pad, label, HQ
    const pad = new Graphics().roundRect(z.x, z.y, z.w, z.h, 10).fill({ color: k === "yard" ? 0x4e4a3a : 0x55594a, alpha: 0.55 })
      .stroke({ color: k === "lab" ? 0x8b6fd8 : 0x8c8c7a, width: 4, alpha: 0.9 });
    world.addChild(pad);
    const l = label(z.label, 18, 0xffc857); l.position.set(z.x + 10, z.y - 28); world.addChild(l);
    const hq = new Sprite(tex[z.hq]); hq.anchor.set(0.5); hq.position.set(z.x + 90, z.y + 90); hq.scale.set(1.1); world.addChild(hq);
  }
  for (const [x, y, n] of [[150, 1150, "Environment_01"], [210, 1210, "Environment_02"], [120, 1260, "Environment_01"],
    [300, 1300, "Environment_05"], [350, 1260, "Environment_07"]]) { // token fields
    const c = new Sprite(tex[n]); c.anchor.set(0.5); c.position.set(x, y); world.addChild(c);
  }
  const fieldLbl = label("TOKEN FIELD", 16, 0xffc857); fieldLbl.position.set(90, 1080); world.addChild(fieldLbl);
  for (const [x, y] of [[1240, 330], [1240, 560]]) { const t = new Sprite(tex.Structure_13); t.anchor.set(0.5); t.position.set(x + 260, y); world.addChild(t); }

  const layer = new Container(); world.addChild(layer);
  const fx = new Container(); world.addChild(fx);
  const harvester = new Sprite(tex.Unit_10); harvester.anchor.set(0.5); harvester.scale.set(0.6); world.addChild(harvester);

  // camera: drag to pan, wheel to zoom, attract mode tours the busiest projects
  let drag = null, attract = true, tourI = 0, tourT = 0;
  world.scale.set(0.6);
  app.canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX - world.x, y: e.clientY - world.y }; attract = false; });
  window.addEventListener("pointerup", () => (drag = null));
  app.canvas.addEventListener("pointermove", (e) => { if (drag) world.position.set(e.clientX - drag.x, e.clientY - drag.y); });
  app.canvas.addEventListener("wheel", (e) => { e.preventDefault(); attract = false; const s = Math.min(1.6, Math.max(0.3, world.scale.x * (e.deltaY > 0 ? 0.9 : 1.1))); world.scale.set(s); }, { passive: false });
  const hud = document.createElement("div");
  hud.style.cssText = "position:absolute;left:12px;top:12px;font:12px monospace;color:#DCE3CC;background:rgba(5,6,5,.8);border:1px solid #5A6248;padding:8px 10px;border-radius:4px";
  hud.innerHTML = `<b style="color:#FFC857">WAR ROOM</b> · drag to pan · wheel to zoom · <button id="wr-attract" style="font:inherit">attract mode: on</button>`;
  el.style.position = "fixed"; el.appendChild(hud);
  hud.querySelector("#wr-attract").onclick = (ev) => { attract = !attract; ev.target.textContent = `attract mode: ${attract ? "on" : "off"}`; };

  const nodes = new Map(); // name -> {c, sprite, silo, siloBar, workers, alert, p, slot}
  const slots = { core: 0, edge: 0, yard: 0, lab: 0 };
  const place = (zone) => { const z = ZONES[zone], i = slots[zone]++; const cols = Math.max(1, Math.floor((z.w - 220) / 170));
    return { x: z.x + 230 + (i % cols) * 170, y: z.y + 90 + Math.floor(i / cols) * 170 }; };

  function build(p) {
    const zone = zoneFor(p), at = place(zone), c = new Container(); c.position.set(at.x, at.y);
    const sprite = new Sprite(tex[KIND[p.building] || "Structure_06"]); sprite.anchor.set(0.5); c.addChild(sprite);
    const silo = new Sprite(tex.Structure_08); silo.anchor.set(0.5); silo.scale.set(0.45); silo.position.set(62, 28); c.addChild(silo);
    const siloBar = new Graphics(); c.addChild(siloBar);
    const name = label(p.name, 13); name.anchor.set(0.5, 0); name.position.set(0, 52); c.addChild(name);
    const alert = label("!", 28, 0xff7a5c); alert.anchor.set(0.5); alert.position.set(-50, -50); c.addChild(alert);
    const workers = new Container(); c.addChild(workers);
    layer.addChild(c);
    return { c, sprite, silo, siloBar, alert, workers, zone, t0: performance.now() };
  }

  const maxTokens = () => Math.max(1, ...[...nodes.values()].map((n) => n.p.tokens || 0));
  function sync(projects) {
    const seen = new Set();
    for (const p of projects) {
      seen.add(p.name);
      let n = nodes.get(p.name);
      if (!n || n.zone !== zoneFor(p)) { if (n) layer.removeChild(n.c); n = build(p); nodes.set(p.name, n); }
      n.p = p;
      const want = p.busyness === "busy" ? Math.min(6, Math.max(2, p.agents || 2)) : p.busyness === "light" ? 1 : p.busyness === "overloaded" ? Math.min(8, Math.max(3, p.agents || 3)) : 0;
      while (n.workers.children.length < want) { const w = new Sprite(tex[p.owner_tone === "violet" ? "Unit_32" : "Unit_01"]); w.anchor.set(0.5); w.scale.set(0.45); n.workers.addChild(w); }
      while (n.workers.children.length > want) n.workers.removeChildAt(0);
    }
    for (const [name, n] of nodes) if (!seen.has(name)) { layer.removeChild(n.c); nodes.delete(name); }
  }

  const puffs = [];
  function puff(x, y, color, size) { const g = new Graphics().circle(0, 0, size).fill({ color, alpha: 0.6 }); g.position.set(x, y); fx.addChild(g); puffs.push({ g, life: 1 }); }
  const raiders = [];

  app.ticker.add((tk) => {
    const t = performance.now() / 1000, dt = tk.deltaTime / 60, mt = maxTokens();
    for (const n of nodes.values()) {
      const p = n.p, building = p.stage === "Idea" || p.stage === "VM up" || p.stage === "Building";
      n.sprite.alpha = p.state === "cold" ? 0.45 : p.state === "warm" ? 0.75 : 1;
      n.sprite.tint = p.state === "cold" ? 0x888888 : p.busyness === "overloaded" && Math.sin(t * 8) > 0 ? 0xff9a8a : 0xffffff;
      n.sprite.scale.set(building ? 0.75 + 0.25 * (p.percent / 60) : 1);
      const fill = (p.tokens || 0) / mt; n.siloBar.clear().rect(48, 46, 28, 5).fill(0x000000).rect(48, 46, 28 * fill, 5).fill(0xffc857);
      n.alert.visible = p.login_alert ? Math.sin(t * 6) > 0 : false;
      n.workers.children.forEach((w, i) => { const a = t * 1.6 + (i * Math.PI * 2) / Math.max(1, n.workers.children.length); w.position.set(Math.cos(a) * 58, Math.sin(a) * 34); });
      const rate = { idle: 0, light: 0.02, busy: 0.12, overloaded: 0.25 }[p.busyness] || 0;
      if (Math.random() < rate) puff(n.c.x + 18 - Math.random() * 36, n.c.y - 40, p.busyness === "overloaded" ? 0x553322 : 0x9a9a92, 6 + Math.random() * 6);
      if (building && p.state === "active" && Math.random() < 0.05) puff(n.c.x + (Math.random() - 0.5) * 60, n.c.y + (Math.random() - 0.5) * 40, 0xfff2b0, 2);
      if (p.busyness === "overloaded" && Math.random() < 0.02 && raiders.length < 12) {
        const r = new Sprite(tex.Unit_21); r.anchor.set(0.5); r.scale.set(0.55); r.position.set(n.c.x + 260, n.c.y - 120 + Math.random() * 240); fx.addChild(r); raiders.push({ r, target: n });
      }
    }
    for (let i = puffs.length - 1; i >= 0; i--) { const q = puffs[i]; q.life -= dt * 0.6; q.g.y -= 0.6; q.g.alpha = q.life * 0.6; q.g.scale.set(1 + (1 - q.life)); if (q.life <= 0) { fx.removeChild(q.g); puffs.splice(i, 1); } }
    for (let i = raiders.length - 1; i >= 0; i--) {
      const { r, target } = raiders[i], dx = target.c.x + 70 - r.x, dy = target.c.y - r.y, d = Math.hypot(dx, dy);
      r.rotation = Math.atan2(dy, dx) + Math.PI / 2;
      if (d > 8) r.position.set(r.x + (dx / d) * 1.4, r.y + (dy / d) * 1.4);
      if (target.p.busyness !== "overloaded" || d <= 8) { puff(r.x, r.y, 0xff8a2a, 10); fx.removeChild(r); raiders.splice(i, 1); }
    }
    const h = (t * 0.08) % 2, k = h < 1 ? h : 2 - h; // harvester shuttles token field <-> build yard
    harvester.position.set(220 + k * 520, 1200 - k * 180); harvester.rotation = h < 1 ? -1.2 : 1.9;
    if (attract && nodes.size) {
      tourT -= dt;
      const list = [...nodes.values()].sort((a, b) => ({ overloaded: 3, busy: 2, light: 1 }[b.p.busyness] || 0) - ({ overloaded: 3, busy: 2, light: 1 }[a.p.busyness] || 0));
      if (tourT <= 0) { tourI = (tourI + 1) % list.length; tourT = 8; }
      const f = list[tourI % list.length], s = world.scale.x;
      const tx = app.screen.width / 2 - f.c.x * s, ty = app.screen.height / 2 - f.c.y * s;
      world.position.set(world.x + (tx - world.x) * 0.03, world.y + (ty - world.y) * 0.03);
    }
    const sc = world.scale.x, minX = Math.min(0, app.screen.width - 2400 * sc), minY = Math.min(0, app.screen.height - 1500 * sc);
    world.position.set(Math.max(minX, Math.min(0, world.x)), Math.max(minY, Math.min(0, world.y)));   // never show the void
  });
  return { update: sync };
}
