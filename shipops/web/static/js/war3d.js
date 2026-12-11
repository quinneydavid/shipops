// War Room 3D: an isometric world rendered with three.js. Every building is generated from code (one design per
// type, parameters per project), so the look is ours and each project can be unique. Same data as before:
// runs_on = base, stage/percent = construction, busyness = smoke + workers (overloaded = under attack),
// tokens = silo fill, login problems = a blinking beacon, cold/warm = lights off/dim.
import * as THREE from "/static/vendor/three.module.min.js";
import { buildWorld, addDetails, slotPos } from "/static/js/world.js";
import { BUILDERS, addEnvironment, scaffolding, siteMaterials, towerCrane, tokenSilo, warningBeacon, teamFlag } from "/static/js/buildings.js";
import { createEnvironment } from "/static/js/env.js";
import { createBroadcast } from "/static/js/broadcast.js";
import { createSound } from "/static/js/sound.js";
import { createComposer, createFX } from "/static/js/fx.js";
import { createLife } from "/static/js/life.js";
import { createPanel } from "/static/js/panel.js";
import { createHarvesters } from "/static/js/harvest.js";
import { createHarbour } from "/static/js/harbour.js";
import { loadModels, character, Mover, tank as makeTankRig, truck as makeTruckRig, PAINT } from "/static/js/models.js";

const TONE = { blue: 0x2fb8a8, violet: 0x8b6fd8, gold: 0xd4a72c, ok: 0x3fb950 };      // owner tone (settings) -> team colour
const TEAM = new Proxy({}, { get: (_, owner) => TONE[toneOf[owner]] ?? TONE.blue });
const toneOf = {};                                                                       // owner -> tone, from the project list
export const ZONES = {
  core: { x: -14, z: -10, w: 22, d: 14, h: 1.2, color: 0x6f7365, label: "CORE BASE" },
  edge: { x: 16, z: -12, w: 16, d: 12, h: 1.6, color: 0x6a6e60, label: "EDGE OUTPOST" },
  yard: { x: -8, z: 12, w: 22, d: 12, h: 0.6, color: 0x7a6a4c, label: "BUILD YARD" },
  lab: { x: 18, z: 13, w: 14, d: 10, h: 0.9, color: 0x626a70, label: "LAB DEPOT" },
};
const zoneFor = (p) => p.stage === "Idea" ? "yard" : p.runs_on === "core" ? "core" : p.runs_on === "edge" ? "edge"
  : p.runs_on === "lab-docker" ? "lab" : "yard";
const rnd = (seed) => { let s = 0; for (const c of seed) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32); };

function mat(color, extra = {}) { return new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0.15, ...extra }); }
function box(w, h, d, m) { const g = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); g.castShadow = g.receiveShadow = true; return g; }
function cyl(r1, r2, h, m, seg = 24) { const g = new THREE.Mesh(new THREE.CylinderGeometry(r1, r2, h, seg), m); g.castShadow = g.receiveShadow = true; return g; }

function textSprite(text, color = "#E9EEDC") {
  const c = document.createElement("canvas"), x = c.getContext("2d"); c.width = 512; c.height = 96;
  x.font = "bold 44px system-ui, sans-serif"; x.textAlign = "center"; x.textBaseline = "middle";
  x.lineWidth = 10; x.strokeStyle = "rgba(5,6,5,.85)"; x.strokeText(text, 256, 48); x.fillStyle = color; x.fillText(text, 256, 48);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, transparent: true, fog: false }));
  s.scale.set(5.6, 1.05, 1); s.renderOrder = 10; return s;
}

const puffTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
  const g = x.createRadialGradient(32, 32, 2, 32, 32, 30); g.addColorStop(0, "rgba(255,255,255,.9)"); g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();

// --- units: soldiers (commits), tanks (PRs), trucks (deploy convoys) -------------------------------------------
function makeSoldier(team) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.13, 0.28, 4, 8), mat(team)); body.position.y = 0.32; g.add(body);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.11, 10, 8), mat(0xe8c9a0)); head.position.y = 0.62; g.add(head);
  const helm = new THREE.Mesh(new THREE.SphereGeometry(0.12, 10, 6, 0, Math.PI * 2, 0, Math.PI / 2), mat(0x3d4a2e)); helm.position.y = 0.64; g.add(helm);
  const gun = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.05, 0.36), mat(0x222222)); gun.position.set(0.12, 0.36, 0.1); g.add(gun);
  g.traverse((m) => (m.castShadow = true)); return g;
}

export async function start(el) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.outputColorSpace = THREE.SRGBColorSpace;
  el.appendChild(renderer.domElement);
  const models = await loadModels(), mixers = new Set();
  const scene = new THREE.Scene();
  // see-through things go on layer 1 the moment they are added (kept out of the AO pass, see fx.js)
  const seeThrough = (o) => o.isSprite || o.isPoints || o.isLine || (o.material && !Array.isArray(o.material) && o.material.transparent);
  const addRaw = scene.add.bind(scene);
  scene.add = (...objs) => { for (const o of objs) o.traverse((c) => { if (seeThrough(c)) c.layers.set(1); }); return addRaw(...objs); };
  scene.background = new THREE.Color(0x9fb4c4); scene.fog = new THREE.Fog(0x9fb4c4, 70, 150);

  let post = null;
  let zoom = 17; const target = new THREE.Vector3(0, 0, 0);
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 500); cam.layers.enable(1);   // layer 1 = see-through effects (kept out of AO)
  let yaw = 0;   // free camera rotation around the target (0 = the usual corner view)
  const camDir = () => ({ c: Math.cos(Math.PI / 4 + yaw), s: Math.sin(Math.PI / 4 + yaw) });
  const placeCam = () => { const a = el.clientWidth / Math.max(1, el.clientHeight); cam.left = -zoom * a; cam.right = zoom * a; cam.top = zoom; cam.bottom = -zoom;
    const d = camDir(); cam.position.copy(target).add(new THREE.Vector3(56.57 * d.c, 40, 56.57 * d.s)); cam.lookAt(target); cam.updateProjectionMatrix(); renderer.setSize(el.clientWidth, el.clientHeight); post?.setSize(el.clientWidth, el.clientHeight); };
  const lowQ = new URLSearchParams(location.search).get("quality") === "low" || Math.min(innerWidth, innerHeight) < 500;
  post = await createComposer(renderer, scene, cam, { low: lowQ });
  new ResizeObserver(placeCam).observe(el); placeCam();

  const hemi = new THREE.HemisphereLight(0xcfe3ff, 0x3a2a1a, 0.9); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffe2b8, 2.2); sun.position.set(30, 50, 18); sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, { left: -45, right: 45, top: 45, bottom: -45, far: 140 }); scene.add(sun);

  const world = buildWorld(scene, ZONES, { low: lowQ });
  await addEnvironment(renderer, scene);
  for (const [key, z] of Object.entries(ZONES)) {
    const l = textSprite(z.label, "#FFC857"); l.position.set(z.x - z.w / 2 + 4, z.h + 1.6, z.z + z.d / 2 - 0.6); l.scale.set(8, 1.5, 1); l.visible = false; scene.add(l);
  }
  const fieldL = textSprite("TOKEN FIELD", "#FFC857"); fieldL.position.set(-30, 3.2, 17); fieldL.scale.set(7, 1.3, 1); fieldL.visible = false; scene.add(fieldL);

  const nodes = new Map(), slots = {}, fx = [];
  // building lots are handed out in order; the yard dressing on a lot (see world.js) makes way for the building
  const place = (zone) => { const z = ZONES[zone], i = (slots[zone] = (slots[zone] || 0) + 1) - 1, [x, zz] = slotPos(z, i);
    world.setSlots(zone, slots[zone]); return new THREE.Vector3(x, z.top, zz); };

  function build(p) {
    const zone = zoneFor(p), g = new THREE.Group(), rng = rnd(p.name), base = new THREE.Color().setHSL(0.08 + rng() * 0.1, 0.12, 0.42 + rng() * 0.15);
    // the building and everything on it live in one group that grows from the ground up while it is being built
    // (scaling parts one by one left roofs, crowns and parapets floating at full height)
    const body = new THREE.Group(); g.add(body);
    const lit = (BUILDERS[p.building] || BUILDERS["lab"])(body, base.getHex(), rng);
    // footprint and full height of the finished building (before the pad and yard details are added)
    const bb = new THREE.Box3().setFromObject(body), size = bb.getSize(new THREE.Vector3()), mid = bb.getCenter(new THREE.Vector3());
    const fullH = Math.min(5.4, size.y), team = TEAM[p.owner] || TEAM.personal;
    const anim = addDetails(body, p.building, rng, team);
    // owner: a flag by the pad and a painted line on it (paint, not light)
    const paint = box(2.88, 0.012, 0.1, new THREE.MeshStandardMaterial({ color: team, roughness: 0.9 })); paint.castShadow = false; paint.position.set(0, 0.067, 1.62); g.add(paint);
    const flag = teamFlag(team); flag.group.position.set(-2.25, 0.04, 1.95); g.add(flag.group);
    // token silo: steel tank, the lit column in its sight glass is the fill (amber = Claude, blue = OpenCode)
    const silo = tokenSilo(p.harness === "opencode" ? 0x4da6e8 : 0xffb84a); silo.group.position.set(2.4, 0.04, -1.2); g.add(silo.group);
    const fill = silo.fill;
    const label = textSprite(p.name); label.position.set(0, 5.6, 0); label.visible = false; g.add(label);
    const beacon = warningBeacon(); beacon.group.position.set(2.25, 0.04, 1.95); beacon.group.visible = false; g.add(beacon.group);
    // while it is being built: scaffolding that follows the walls up, materials on the pad, a tower crane
    const scaffold = scaffolding(Math.min(4.3, size.x), Math.min(3.7, size.z), fullH); scaffold.group.position.set(mid.x, 0.04, mid.z); g.add(scaffold.group);
    const site = siteMaterials(rng); g.add(site);
    const crane = towerCrane(Math.max(4.4, fullH + 1.7)); crane.group.position.set(-2.75, 0, -2.2); g.add(crane.group);
    const workers = new THREE.Group(); g.add(workers);
    g.position.copy(place(zone)); g.scale.setScalar(1.35); scene.add(g);
    g.traverse((m) => (m.userData.project = p.name));
    return { g, body, zone, lit, fill, beacon, scaffold, site, flag, fullH, workers, anim, label, crane, smokeAt: body.userData.smoke || new THREE.Vector3(0, 3.6, 0) };
  }

  const maxTok = () => Math.max(1, ...[...nodes.values()].map((n) => n.p.tokens || 0));
  const env = createEnvironment(scene, sun, hemi, world, { low: lowQ }); env.attach(el);
  const params = new URLSearchParams((location.hash.split("?")[1]) || "");
  const closeUp = params.get("focus");   // ?focus=<project> : director off, camera close on that base (demos, checks)
  const camAt = (params.get("at") || "").split(",").map(Number);   // ?at=x,z&zoom=n : director off, camera fixed there (checks)
  if (params.get("weather") || params.get("hour")) env.setOverride({ kind: params.get("weather"), hour: params.get("hour") != null ? +params.get("hour") : null });
  const loadWeather = () => fetch("/api/weather").then((r) => r.json()).then((w) => env.setWeather(w)).catch(() => {});
  loadWeather(); setInterval(loadWeather, 600000);
  let focusName = null, focusT = 0;
  let holdNode = null, holdLinger = 0;   // the main action (a base under attack): the camera stays on it, like live esports
  // action cam: after a big moment the camera moves in tight and the world runs in slow motion for a few seconds
  let slowT = 0, slowAt = null, lastSlow = -99;
  const qual = { stage: 0, frames: 0, time: 0, level: 2 };
  const slowBox = document.createElement("div"); slowBox.hidden = true;
  slowBox.innerHTML = `<div style="position:absolute;right:16px;top:calc(7vh + 10px);font:800 13px system-ui;letter-spacing:.14em;color:#fff;background:#c62a2a;padding:5px 10px;border-radius:3px;display:flex;align-items:center;gap:7px"><span style="width:8px;height:8px;border-radius:50%;background:#fff"></span>SLOW MOTION</div>`;
  slowBox.style.cssText = "position:absolute;inset:0;pointer-events:none;z-index:2;box-sizing:border-box;border-top:7vh solid #000;border-bottom:7vh solid #000";
  el.appendChild(slowBox);
  const camFixed = camAt.length === 2 && camAt.every(Number.isFinite);   // ?at= also keeps the action cam out (checks)
  function actionCam(at) { const now = performance.now() / 1000; if (now - lastSlow < 25 || pinned || camFixed) return;
    if (holdNode && holdNode.g.position.distanceTo(at) > 6) return;      /* an attack is on: no cutaways elsewhere */ lastSlow = now; slowAt = at.clone(); slowT = 4.5; }
  const bc = createBroadcast(el, { zones: ZONES, onSay: (line, who) => { try { sound.speak(line, who); } catch { /* sound not ready yet */ }
      window.shipopsTvSay?.(line, who)?.catch?.(() => {}); },   // the TV renderer speaks it into the stream
    // Vera (local model, checked on the server) adds colour after Rook's call; silent when the model is busy or off
    onLine: (e, said) => { if (window.__shipopsPreview || !e.project) return;
      fetch(`/api/tv/colour?type=${encodeURIComponent(e.type)}&project=${encodeURIComponent(e.project)}&said=${encodeURIComponent(said)}`)
        .then((r) => r.json()).then((j) => { if (j.line) setTimeout(() => bc.say(j.line, "VERA"), 3200); }).catch(() => {}); }, onFocus: (name) => { if (nodes.has(name)) { focusName = name; focusT = 10; punch = 1; } } });
  let punch = 0;

  // hover highlight + info card (names are hidden until hovered; the director "hovers" with a simulated cursor)
  const ring = new THREE.Mesh(new THREE.TorusGeometry(3.4, 0.08, 8, 48), new THREE.MeshBasicMaterial({ color: 0x7fe35c, transparent: true, opacity: 0.9, fog: false }));
  ring.rotation.x = -Math.PI / 2; ring.visible = false; scene.add(ring);
  const card = document.createElement("div");
  card.style.cssText = "position:absolute;z-index:3;pointer-events:none;display:none;min-width:190px;font:12px system-ui;color:#e9eef5;background:rgba(10,14,20,.92);border:1px solid #7fe35c;border-radius:6px;padding:8px 10px;box-shadow:0 6px 18px rgba(0,0,0,.5)";
  const cursor = document.createElement("div");
  cursor.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 2l7 19 2.5-7.5L20 11z" fill="#fff" stroke="#000" stroke-width="1.5"/></svg>`;
  cursor.style.cssText = "position:absolute;z-index:4;pointer-events:none;display:none;transition:left .9s cubic-bezier(.2,.8,.2,1),top .9s cubic-bezier(.2,.8,.2,1)";
  el.append(card, cursor);
  let pinned = null;   // base whose panel is open: the camera holds on it and the director pauses
  const panel = createPanel(el, { onClose: () => { pinned = null; clearHover(); }, detailHref: window.__shipopsPreview ? null : (p) => `#/p/${encodeURIComponent(p.name)}` });
  function openPanel(n) { sound.ack(n.p.busyness === "overloaded"); pinned = n; panel.open(n.p); card.style.display = "none"; ring.visible = true; ring.position.set(n.g.position.x, n.g.position.y + 0.15, n.g.position.z); n.label.visible = true; }
  let hovered = null;
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  const screenOf = (v) => { const q = v.clone().project(cam); return { x: (q.x + 1) / 2 * el.clientWidth, y: (1 - q.y) / 2 * el.clientHeight }; };
  function showCard(n, at) {
    const p = n.p, load = p.load != null ? `${p.load} · ${p.busyness}` : p.busyness;
    card.innerHTML = `<b style="font-size:14px">${p.name}</b> <span style="color:${p.owner_tone === "violet" ? "#b39bff" : p.owner_tone === "gold" ? "#f2cc60" : p.owner_tone === "ok" ? "#7ee2a8" : "#5fe3cf"}">${p.owner_label || p.owner}</span><br>
      ${p.parked ? "Parked · code only" : `${p.stage} · <b style="color:#ffc857">${p.percent}%</b>`}<br>load ${load}${p.agents ? ` · ${p.agents} agent${p.agents === 1 ? "" : "s"}` : ""}<br>
      ${p.model ? `${p.harness === "opencode" ? "OpenCode" : "Claude"} · ${p.model}` : ""}${p.login_alert ? `<br><span style="color:#ff8a7a">login lost mid-job</span>` : ""}`;
    card.style.display = "block"; card.style.left = `${Math.min(el.clientWidth - 220, at.x + 18)}px`; card.style.top = `${Math.max(60, at.y - 20)}px`;
    ring.visible = true; ring.position.set(n.g.position.x, n.g.position.y + 0.15, n.g.position.z); n.label.visible = true;
  }
  function clearHover() { card.style.display = "none"; ring.visible = false; nodes.forEach((n) => (n.label.visible = false)); }
  function pickAt(clientX, clientY) {
    const r = renderer.domElement.getBoundingClientRect(); ndc.set(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, cam); const hit = ray.intersectObjects([...nodes.values()].map((n) => n.g), true).find((h) => h.object.userData.project);
    return hit ? nodes.get(hit.object.userData.project) : null;
  }

  // events from real changes -> kill-feed, caster, call-outs, director
  const prev = new Map(); let prevWeather = null, booted = false;
  function sfx(type) { sound.play({ commit: "ready", pr: "cannon", "ci-fail": "explosion", "ci-pass": "ready", attack: "alarm", repelled: "fanfare", deploy: "fanfare", image: "ready", new: "radio", login: "radio", weather: "radio" }[type]);
    const ops = { "ci-fail": "ci-fail", "ci-pass": "ci-pass", attack: "attack", repelled: "repelled", deploy: "deploy", image: "image",
      new: "new", pr: "pr", merge: "merge", release: "release", login: "login", "tokens-low": "tokens-low", budget: "budget" }[type]
      || (type === "weather" ? "storm" : null);
    if (ops) sound.announce(ops);
    if (type === "attack") battleT = 25; if (type === "deploy") battleT = Math.max(battleT, 10);
    }
  function emit(type, p, extra = {}) { sfx(type, p); react(type, p, extra); if (type === "commit" || type.startsWith("ci-")) { if (type !== "commit") bc.event({ type, icon: type === "ci-fail" ? "attack" : "merge", project: p?.name, owner: p?.owner, p, text: `${p?.name} · ${extra.what}` }); return; } bc.event({ type, project: p?.name, owner: p?.owner, p, ...extra, text: extra.text || `${p ? p.name + " · " : ""}${extra.what || type}` }); }
  function diff(projects) {
    for (const p of projects) { const o = prev.get(p.name);
      if (booted && !o) emit("new", p, { what: "broke ground" });
      if (o) {
        if (o.stage !== p.stage) emit(p.stage === "Deployed" || p.stage === "Public" ? "deploy" : p.stage === "PR open" ? "pr" : "stage", p, { stage: p.stage, what: p.stage === "Deployed" ? "is LIVE" : p.stage === "PR open" ? "opened a PR" : `advanced to ${p.stage}` });
        if (o.busyness !== "overloaded" && p.busyness === "overloaded") emit("attack", p, { what: "under attack (CPU pinned)" });
        if (o.busyness === "overloaded" && p.busyness !== "overloaded") emit("repelled", p, { what: "attack repelled" });
        if (!o.login_alert && p.login_alert) emit("login", p, { what: "lost its login mid-job" });
        for (let c = o.commits || 0; c < Math.min((p.commits_today || 0), (o.commits || 0) + 5); c++) emit("commit", p, { what: "commit" });
        const ciNews = o.ci !== p.ci && (o.ci != null || o.piped || !p.pipeline);   // not when the pipeline first loads
        if (ciNews && p.ci === "failing") emit("ci-fail", p, { what: "CI failed, a unit is lost" });
        if (ciNews && p.ci === "passing") emit("ci-pass", p, { what: "CI green, veterans!" });
        // live pipeline (/api/projects .pipeline): a new image = a ship to the harbour, a new deployed revision = the convoy
        const pp = p.pipeline || {}, ps = pp.stages || {};
        if (o.piped && ps.image === "passed" && pp.image_tag && o.imageTag !== pp.image_tag) emit("image", p, { icon: "up", what: `image ${pp.image_tag} built`, tag: pp.image_tag });
        if (ps.deploy === "passed" && pp.revision && o.revision && o.revision !== pp.revision && o.stage === p.stage) emit("deploy", p, { what: "deployed" });
      }
      prev.set(p.name, { stage: p.stage, busyness: p.busyness, login_alert: p.login_alert, commits: p.commits_today || 0, ci: p.ci, piped: !!p.pipeline,
        imageTag: p.pipeline?.stages?.image === "passed" ? p.pipeline.image_tag : o?.imageTag ?? null,
        revision: p.pipeline?.stages?.deploy === "passed" ? p.pipeline.revision : o?.revision ?? null }); }
    booted = true;
  }
  if (window.__shipopsDemo) {  // demo: replay a believable stream of events so the show has something to call
    const script = [["commit", "gt8", "commit"], ["commit", "shipops-dashboard", "commit"], ["attack", "wheel-forge", "under attack (CPU pinned)"],
      ["commit", "gt8", "commit"], ["pr", "gt8", "opened PR #742"], ["ci-pass", "gt8", "CI green, veterans!"], ["commit", "wheel-forge", "commit"],
      ["repelled", "wheel-forge", "attack repelled"], ["commit", "shipops-dashboard", "commit"], ["ci-fail", "shipops-dashboard", "CI failed, a unit is lost"],
      ["pr", "shipops-dashboard", "opened PR #4"], ["image", "shipops-dashboard", "image 0.4.2 built"], ["deploy", "gt8", "is LIVE (0.1.0)"], ["new", "pantry-scan", "broke ground"]];
    let k = 0; setInterval(() => { const [type, name, what] = script[k++ % script.length]; const p = nodes.get(name)?.p; if (p) emit(type, p, { what, stage: "PR OPEN", tag: what.split(" ")[1] }); }, 4500);
  }

  function update(projects) {
    for (const p of projects) if (p.owner) toneOf[p.owner] = p.owner_tone;   // team colours follow the owner's tone (settings)
    const seen = new Set();
    for (const p of projects) { seen.add(p.name); let n = nodes.get(p.name);
      if (!n || n.zone !== zoneFor(p)) { if (n) scene.remove(n.g); n = build(p); nodes.set(p.name, n); }
      n.p = p; panel.update(p);
      const want = { light: 1, busy: Math.min(6, Math.max(2, p.agents || 2)), overloaded: Math.min(8, Math.max(3, p.agents || 3)) }[p.busyness] || 0;
      while (n.workers.children.length < want) { const c = character(models, "worker", p.owner_tone === "violet" ? 0xb39bff : 0xffd27a);
        const w = c ? c.root : new THREE.Mesh(new THREE.CapsuleGeometry(0.16, 0.3, 4, 8), mat(0xffd27a));
        w.position.set((Math.random() - 0.5) * 5, 0, 2 + Math.random()); w.userData = { c, mover: new Mover(w, { maxSpeed: 1.1, accel: 2, turn: 4, brake: 0.6 }), job: null, wait: Math.random() * 2 };
        if (c) mixers.add(c.mixer); n.workers.add(w); }
      while (n.workers.children.length > want) { const w = n.workers.children[0]; if (w.userData.c) mixers.delete(w.userData.c.mixer); n.workers.remove(w); } }
    for (const [k, n] of nodes) if (!seen.has(k)) { scene.remove(n.g); if (n.mech) { scene.remove(n.mech.c.root); mixers.delete(n.mech.c.mixer); } nodes.delete(k); }
    diff(projects);
    harvesters.sync(projects, nodes);
  }

  function puff(at, color, size, rise = 1.2) { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: puffTex, color, transparent: true, depthWrite: false, opacity: 0.7 })); s.position.copy(at); s.scale.setScalar(size); scene.add(s); fx.push({ s, life: 1, rise }); }
  const raiders = [];
  const fxs = createFX(scene, puff);
  fxs.onExplode = (at, size) => { const d = Math.hypot(at.x - target.x, at.z - target.z); if (d < 14) shake = Math.min(0.9, shake + size * 0.35 * (1 - d / 14)); };
  const hitFoe = (R, dmg) => { if (!R || R.dying) return; R.hp -= dmg; if (R.hp <= 0) R.hit = true; };
  const sound = createSound(); let battleT = 0;
  const downRay = new THREE.Raycaster(); downRay.camera = cam;
  const groundAt = (x, z) => { downRay.set(new THREE.Vector3(x, 40, z), new THREE.Vector3(0, -1, 0)); const hit = downRay.intersectObjects(scene.children, true).find((h) => h.object.isMesh && !h.object.isSprite); return hit ? hit.point.y : 0; };
  const life = createLife(scene, { groundAt, sound });
  const harvesters = createHarvesters(scene, world, { team: (p) => TEAM[p.owner] || TEAM.personal, puff });
  let shake = 0;
  const units = [];      // {m, n, kind, state: 'rally'|'march'|'die', path, life}
  // keep a point inside a base's walls (pad = distance from the wall)
  const inside = (zoneKey, v, pad = 1.0) => { const q = ZONES[zoneKey]; if (!q) return v;
    v.x = Math.max(q.x - q.w / 2 + pad, Math.min(q.x + q.w / 2 - pad, v.x)); v.z = Math.max(q.z - q.d / 2 + pad, Math.min(q.z + q.d / 2 - pad, v.z)); return v; };
  const rallyOf = (n, i) => inside(n.zone, n.g.position.clone().add(new THREE.Vector3(-3.6 + (i % 4) * 0.8, 0, 3.4 + Math.floor(i / 4) * 0.8)));
  function spawn(n, kind, { cargo } = {}) {
    if ((kind === "tank" || kind === "truck") && Math.random() < 0.35) sound.ack(kind === "tank" && Math.random() < 0.3);
    const mine = units.filter((u) => u.n === n && u.state === "rally");
    if (mine.length >= 12) sendOff(mine[0]);   // a full base sends its oldest unit away down the road (never vanishes)
    const team = TEAM[n.p.owner] || TEAM.personal;
    const c = kind === "soldier" ? character(models, "soldier", team) : null;
    const rig = kind === "tank" ? makeTankRig(team) : kind === "truck" ? makeTruckRig(team, { cargo: cargo || (units.length % 2 ? "crates" : "canvas"), color: units.length % 3 === 2 ? PAINT.sandD : PAINT.olive }) : null;
    const m = c ? c.root : rig ? rig.root : makeSoldier(team);
    if (c) mixers.add(c.mixer);
    m.position.copy(n.g.position).add(new THREE.Vector3(0, 0, 2.2)); m.rotation.y = Math.PI * 0.75; scene.add(m);
    const slot = units.filter((u) => u.n === n).length;
    const mover = new Mover(m, kind === "soldier" ? { maxSpeed: 1.8, accel: 5, turn: 7, brake: 0.4 } : kind === "tank" ? { maxSpeed: 1.6, accel: 1.2, turn: 1.4, brake: 1.6 } : { maxSpeed: 2.6, accel: 1.8, turn: 2, brake: 1.4 });
    const u = { m, n, kind, c, rig, mover, state: "rally", goal: rallyOf(n, slot), path: null, life: 1, badge: null, shotT: 2 + Math.random() * 4 }; units.push(u);
    if (Math.random() < 0.5) puff(m.position.clone().add(new THREE.Vector3(0, 0.5, 0)), 0xd8d0c0, 0.5, 0.4);
    return u;
  }
  // leaving the map: along the road network to the nearer map edge, removed once far out of view
  function sendOff(u) { const east = u.m.position.x > 4.5; u.state = "exit"; u.path = world.route(u.m.position, new THREE.Vector3(east ? 95 : -95, 0, east ? -2 : 3)); }
  // after a delivery: drive back home and fall in again, or leave the map if home is gone or full
  function sendHome(u) {
    const slot = units.filter((x) => x.n === u.n && (x.state === "rally" || x.state === "home")).length;   // own parking spot each
    if (nodes.get(u.n.p.name) !== u.n || slot >= 12) return sendOff(u);
    u.state = "home"; u.path = world.route(u.m.position, rallyOf(u.n, slot));
  }
  // the harbour (harbour.js): a ship brings each new image; a truck from the project's base fetches it from the quay.
  // Trucks are ordinary units: state "quay" = driving to / waiting in the harbour queue (the harbour sets the spot).
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let harbourT = 0;
  const harbour = createHarbour(scene, world, { sound, calm, team: (p) => TEAM[p.owner] || TEAM.personal, alive: (u) => units.includes(u),
    truck: (job) => { const u = spawn(nodes.get(job.name) || job.n, "truck", { cargo: "flat" });
      Object.assign(u, { state: "quay", job, convoy: "harbour", order: job.id, path: world.route(u.m.position, harbour.entry) }); return u; },
    loaded: (job, u) => { const n = nodes.get(job.name); u.cargo = job.container; u.convoy = null;
      if (!n) return sendOff(u);   // the project left the map meanwhile
      const out = harbour.exit(); u.n = n; u.state = "march";
      u.path = [...out, ...world.route(out[out.length - 1], inside(n.zone, n.g.position.clone().add(new THREE.Vector3(1.6, 0, 3.3))))]; },
    docked: (job) => { harbourT = 8; bc.event({ type: "harbour", project: job.name, owner: job.p.owner, p: job.p, tag: job.tag, focus: false, text: `${job.name} · image ${job.tag} arrives at the harbour` }); } });
  // a delivered container is unpacked at the base when the truck heads home
  const dropCargo = (u) => { if (!u.cargo) return; puff(u.cargo.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, 0.4, 0)), 0xd8d0c0, 0.9, 0.4);
    u.cargo.removeFromParent(); u.cargo.geometry.dispose(); u.cargo = null; };
  let convoyN = 0;
  function attackMove(n) {
    const destKey = n.p.runs_on === "edge" ? "edge" : "core", dest = ZONES[destKey];
    for (let k = 0; k < 3; k++) spawn(n, "truck");
    // out through this base's gate, along the roads (and over the bridge), in through the target base's gate
    units.filter((u) => u.n === n && u.state === "rally").forEach((u, i) => {
      const to = inside(destKey, new THREE.Vector3(dest.x + (i % 4) - 1.5, dest.top || 1, dest.z + Math.floor(i / 4) - 1));
      u.state = "march"; u.path = world.route(u.m.position, to); u.delay = i * 1.6; u.convoy = convoyN; u.order = i; }); convoyN++;   // leave one after another, not stacked
  }
  function ciFail(n) { const u = units.find((x) => x.n === n && x.state === "rally"); if (u) { u.state = "die"; u.life = u.c ? 2.2 : 0.6; if (u.c) u.c.play("Death", { once: true, fade: 0.1 }); else puff(u.m.position.clone().add(new THREE.Vector3(0, 0.6, 0)), 0xff8a2a, 1.6, 0.6); } }
  function ciPass(n) { units.filter((x) => x.n === n && x.state === "rally" && !x.badge).slice(-2).forEach((u) => {
    u.badge = new THREE.Mesh(new THREE.OctahedronGeometry(0.1), new THREE.MeshStandardMaterial({ color: 0x0a3, emissive: 0x7fe35c, emissiveIntensity: 2 }));
    u.badge.position.y = 1.05; u.m.add(u.badge); }); }
  function react(type, p, extra = {}) {
    const n = p && nodes.get(p.name); if (!n) return;
    if (type === "commit") spawn(n, "soldier");
    if (type === "pr") spawn(n, "tank");
    if (type === "image" && !harbour.arrive(n, p, extra.tag)) spawn(n, "truck");   // image pushed: a ship to the harbour (harbour full or jammed: a supply truck, as before)
    if (type === "ci-pass") ciPass(n);
    if (type === "ci-fail") { ciFail(n); actionCam(n.g.position); }
    if (type === "repelled") actionCam(n.g.position);
    if (type === "attack") setTimeout(() => actionCam(n.g.position.clone().add(new THREE.Vector3(3, 0, 1))), 5000);
    if (type === "deploy") { attackMove(n); const dz = ZONES[n.p.runs_on === "edge" ? "edge" : "core"]; life.deploy(new THREE.Vector3(dz.x, dz.top || 1, dz.z)); }
  }

  // ?drill=1: visual checks fire events by hand. image(name, tag) = a real image event (ship, crane, truck);
  // speed(k) runs the world k times faster (software rendering is slow); harbour.status() = queue, ships, crane
  let drillSpeed = 1;
  if (params.get("drill")) window.__warRoom = { react, units, nodes, sound, cars: life.cars, harbour,
    image: (name, tag) => { const p = (name ? nodes.get(name) : [...nodes.values()][0])?.p; if (!p) return false; emit("image", p, { icon: "up", what: `image ${tag || "drill"} built`, tag: tag || "drill" }); return p.name; },
    speed: (k) => (drillSpeed = Math.max(0.1, Math.min(8, +k || 1))) };
  let drag = null, attract = true, tourI = -1, tourT = 0, moved = false;
  if (camAt.length === 2 && camAt.every(Number.isFinite)) { attract = false; target.set(camAt[0], 0, camAt[1]); zoom = +(params.get("zoom") || 17); placeCam(); }
  const setFree = (free) => { attract = !free; const b = hud?.querySelector("#wr-attract"); if (b) b.textContent = free ? "Camera: free (back to auto)" : "Camera: auto"; };
  const pan = (dx, dy) => { const d = camDir(); target.x -= d.s * dx + d.c * dy; target.z -= -d.c * dx + d.s * dy; placeCam(); };
  renderer.domElement.addEventListener("contextmenu", (e) => e.preventDefault());
  renderer.domElement.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, rot: e.button === 2 || e.shiftKey }; moved = false; });
  window.addEventListener("pointerup", (e) => {
    const was = drag; drag = null;
    if (!was || moved || e.target !== renderer.domElement) return;   // a tap, not a drag
    const n = pickAt(e.clientX, e.clientY); if (n) openPanel(n); else panel.close(); });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (drag) { const dx = (e.clientX - drag.x) * zoom / el.clientHeight * 2, dy = (e.clientY - drag.y) * zoom / el.clientHeight * 2;
      if (Math.abs(dx) + Math.abs(dy) > 0.05) { moved = true; if (attract) setFree(true); }
      if (drag.rot) { yaw -= (e.clientX - drag.x) * 0.006; placeCam(); } else pan(dx, dy);       // right-drag / shift-drag rotates
      drag = { x: e.clientX, y: e.clientY, rot: drag.rot }; return; }
    const n = pickAt(e.clientX, e.clientY); hovered = n; cursor.style.display = "none";
    if (pinned) return; if (n) { clearHover(); const r = renderer.domElement.getBoundingClientRect(); showCard(n, { x: e.clientX - r.left, y: e.clientY - r.top }); } else if (!focusName) clearHover();
  });
  renderer.domElement.addEventListener("wheel", (e) => { e.preventDefault(); if (attract) setFree(true); zoom = Math.min(55, Math.max(6, zoom * (e.deltaY > 0 ? 1.1 : 0.9))); placeCam(); }, { passive: false });
  const keys = new Set();          // free camera: WASD / arrows move, Q/E rotate, +/- zoom (Escape: back to auto)
  window.addEventListener("keydown", (e) => {
    if (!location.hash.startsWith("#/war") || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.key === "Escape") { setFree(false); return; }
    const k = e.key.toLowerCase();
    if (["w", "a", "s", "d", "q", "e", "arrowup", "arrowdown", "arrowleft", "arrowright", "+", "-", "="].includes(k)) { keys.add(k); if (attract) setFree(true); e.preventDefault(); }
  });
  window.addEventListener("keyup", (e) => keys.delete(e.key.toLowerCase()));
  const freeKeys = (dt) => {
    if (!keys.size) return;
    const sp = zoom * 1.2 * dt, h = (keys.has("d") || keys.has("arrowright") ? 1 : 0) - (keys.has("a") || keys.has("arrowleft") ? 1 : 0);
    const v = (keys.has("s") || keys.has("arrowdown") ? 1 : 0) - (keys.has("w") || keys.has("arrowup") ? 1 : 0);
    if (h || v) pan(-h * sp, -v * sp);
    if (keys.has("q")) { yaw += 1.2 * dt; placeCam(); }
    if (keys.has("e")) { yaw -= 1.2 * dt; placeCam(); }
    if (keys.has("+") || keys.has("=")) { zoom = Math.max(6, zoom * (1 - dt)); placeCam(); }
    if (keys.has("-")) { zoom = Math.min(55, zoom * (1 + dt)); placeCam(); }
  };
  const hud = document.createElement("div");
  hud.style.cssText = "position:absolute;left:12px;top:12px;font:12px system-ui;color:#DCE3CC;background:rgba(5,6,5,.75);border:1px solid #5A6248;padding:6px 10px;border-radius:6px;z-index:3";
  hud.innerHTML = `<button id="wr-attract" title="Auto: the director follows the action. Free: drag to move, right-drag or Q/E to rotate, scroll or +/- to zoom, WASD/arrows to move, Esc for auto.">${attract ? "Camera: auto" : "Camera: free (back to auto)"}</button> <button id="wr-sound">sound: off</button> <a href="/#/settings" onclick="setTimeout(()=>document.getElementById('screensaver')?.scrollIntoView(),400)" style="color:inherit;margin-left:6px" title="Use the War Room as your screensaver">screensaver</a>`;
  el.style.position = "fixed"; el.appendChild(hud);
  const saver = params.get("saver") === "1";   // laptop screensaver: stays interactive, ends only from its Close button
  if (params.get("broadcast") === "1" && !saver) hud.hidden = true;   // the TV renderer's view: no controls on screen
  if (saver) {
    const close = document.createElement("button");
    close.textContent = "Close"; close.title = "Close the screensaver";
    close.style.cssText = "position:absolute;right:12px;top:12px;z-index:5;font:13px system-ui;padding:6px 14px;color:#DCE3CC;background:rgba(5,6,5,.8);border:1px solid #5A6248;border-radius:6px;cursor:pointer";
    close.onclick = () => {   // a --app window may close itself; if the browser refuses, say how
      window.close();
      setTimeout(() => { close.textContent = "Close the window: Super+W or Alt+F4"; }, 400);
    };
    el.appendChild(close);
  }
  hud.querySelector("#wr-sound").onclick = (ev) => { ev.target.textContent = `sound: ${sound.toggle() ? "on" : "off"}`; };
  if (params.get("broadcast") === "1" && params.get("sound") === "1") hud.querySelector("#wr-sound").click();   // TV renderer with a sound card
  hud.querySelector("#wr-attract").onclick = () => setFree(attract);

  const clock = new THREE.Clock(); let bcLast = 0, frameN = 0;
  const stats = params.get("stats") != null; if (stats) renderer.info.autoReset = false;   // ?stats : draw calls / triangles per frame in window.__wr (checks)
  renderer.setAnimationLoop(() => {
    if (stats) { window.__wr = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures, low: lowQ }; renderer.info.reset(); }
    const rdt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime, mt = maxTok();
    slowT = Math.max(0, slowT - rdt); const dt = (slowT > 0 ? rdt * 0.3 : rdt) * drillSpeed; slowBox.hidden = slowT <= 0;
    // auto quality: measure the first seconds, drop bloom / resolution / soft shadows on slow devices
    if (qual.stage < 2) { qual.frames++; qual.time += rdt;
      if (qual.time > 6) { const fps = qual.frames / qual.time; qual.frames = 0; qual.time = 0; qual.stage++;
        if (fps < 28 && qual.level === 2) { qual.level = 1; post.dropAO(); post.bloom.enabled = false; renderer.setPixelRatio(1); placeCam(); }
        else if (fps < 20 && qual.level === 1) { qual.level = 0; renderer.shadowMap.type = THREE.BasicShadowMap; sun.shadow.mapSize.set(1024, 1024); sun.shadow.map?.dispose(); sun.shadow.map = null; } } }
    world.update(t, dt);
    const envState = env.update(t, dt, []), wind = env.wind(); world.setWind(wind); world.setNight(Math.max(envState.night, envState.lampsOn * 0.6));
    scene.environmentIntensity = 0.06 + 0.18 * (1 - envState.night);
    { const ext = Math.max(14, Math.min(48, zoom * 1.9)), sc = sun.shadow.camera;
      sun.position.add(target); sun.target.position.copy(target); sun.target.updateMatrixWorld();
      if (sc.right !== ext) { sc.left = -ext; sc.right = ext; sc.top = ext; sc.bottom = -ext; sc.updateProjectionMatrix(); } }
    const w = env.weather; if (prevWeather && prevWeather !== w.kind && ["rain", "storm", "fog"].includes(w.kind)) emit("weather", null, { weather: w.kind, text: `weather: ${w.kind}` }); prevWeather = w.kind;
    for (const n of nodes.values()) {
      const p = n.p, building = !p.parked && ["Idea", "VM up", "Building"].includes(p.stage);   // parked = finished, dark
      n.body.scale.y = building ? 0.35 + 0.65 * Math.min(1, p.percent / 60) : 1;
      n.anim(t); n.flag.wave(t, wind.length());
      n.scaffold.group.visible = n.site.visible = n.crane.group.visible = building;
      if (building) { n.scaffold.setHeight(n.fullH * n.body.scale.y); n.crane.anim(t); }
      const glow = 0.04 + envState.lampsOn * 0.85;   // windows light up at dusk, at night and in storms
      n.lit.emissiveIntensity = p.state === "cold" || p.parked ? 0 : p.state === "warm" ? 0.3 * glow : glow;
      n.fill.scale.y = Math.max(0.03, (p.tokens || 0) / mt);
      n.beacon.group.visible = !!p.login_alert; n.beacon.lampM.emissiveIntensity = Math.sin(t * 6) > 0 ? 3.2 : 0.15;
      n.workers.children.forEach((wk) => { const u = wk.userData;   // walk to a job spot, work there (hammer/interact), pick the next
        if (!u.job) { const a = Math.random() * Math.PI * 2; u.job = new THREE.Vector3(Math.cos(a) * 3.1, 0, Math.sin(a) * 2.7); }
        if (u.wait > 0) { u.wait -= dt; if (u.wait <= 0) u.job = null; return; }
        const there = u.mover.step(u.job, dt);
        if (u.c) u.c.play(there ? "Interact" : "Walk", { speed: there ? 1 : 0.8 + u.mover.v * 0.6 });
        if (there) { u.wait = 2 + Math.random() * 4; if (Math.random() < 0.3) puff(n.g.position.clone().add(wk.position).add(new THREE.Vector3(0, 0.5, 0)), 0xfff0a0, 0.2, 0.2); } });
      const rate = { light: 0.03, busy: 0.18, overloaded: 0.35 }[p.busyness] || 0;
      if (Math.random() < rate) puff(n.g.position.clone().add(n.smokeAt), p.busyness === "overloaded" ? 0x3a2a22 : 0xb8b8b0, 0.9 + Math.random());
      if (building && p.state === "active" && Math.random() < 0.08) puff(n.g.position.clone().add(new THREE.Vector3((Math.random() - 0.5) * 3, 1 + Math.random() * 2, 1.8)), 0xfff0a0, 0.25, 0.2);
      if (p.busyness === "overloaded" && Math.random() < 0.025 && raiders.length < 14) {
        const c = character(models, "robot", 0xff3a2a), r = c ? c.root : new THREE.Mesh(new THREE.ConeGeometry(0.35, 0.9, 4), mat(0x8a1a12));
        // raiders come up the road and in through the gate (never through a wall), then take a spot by the building
        const spot = inside(n.zone, n.g.position.clone().add(new THREE.Vector3(3.2 + Math.random() * 1.5, 0, (Math.random() - 0.5) * 4)));
        const entry = world.route(new THREE.Vector3(-24 + Math.random() * 4, 0, 3), spot);   // from the road network west of the bases
        const path = entry.slice(Math.max(0, entry.length - 5));                             // join a few junctions before the gate
        r.position.copy(path[0]); r.position.y = world.heightAt(r.position.x, r.position.z); scene.add(r); if (c) mixers.add(c.mixer);
        raiders.push({ r, n, c, spot, path: path.slice(1), mover: new Mover(r, { maxSpeed: 2.6, accel: 4, turn: 5, brake: 0.5 }), dying: 0, shotT: Math.random(), hp: 3 });
      }
      // a heavy mech walks out to guard the base while it is under attack, then walks back in
      if (p.busyness === "overloaded" && !n.mech && models.mech) { const c = character(models, "mech", TEAM[p.owner] || TEAM.personal);
        c.root.position.copy(n.g.position).add(new THREE.Vector3(0.6, 0, 2.6)); c.root.rotation.y = 1.2; scene.add(c.root); mixers.add(c.mixer);
        n.mech = { c, mover: new Mover(c.root, { maxSpeed: 1.1, accel: 1.4, turn: 2, brake: 0.8 }), guard: n.g.position.clone().add(new THREE.Vector3(3.3, 0, 1.4)), fireT: 0 }; }
      if (n.mech) { const M = n.mech, live = raiders.filter((R) => R.n === n && !R.dying), leaving = p.busyness !== "overloaded" && !live.length;
        const there = M.mover.step(leaving ? n.g.position.clone().add(new THREE.Vector3(0.6, 0, 2.6)) : M.guard, dt); M.c.root.position.y = n.g.position.y;
        let foe = null, best = 8; for (const R of live) { const d = R.r.position.distanceTo(M.c.root.position); if (d < best) { best = d; foe = R; } }
        if (!there) M.c.play("Walk", { speed: 0.6 + M.mover.v * 0.5 });
        else if (foe && !leaving) { const to = foe.r.position.clone().sub(M.c.root.position); M.c.root.rotation.y = Math.atan2(to.x, to.z); M.c.play("Shoot_Small");
          M.fireT -= dt; if (M.fireT <= 0) { M.fireT = 0.22; fxs.tracer(M.c.root.position.clone().add(new THREE.Vector3(0, 0.95, 0)).addScaledVector(to.setY(0).normalize(), 0.45), foe.r.position.clone().add(new THREE.Vector3(0, 0.45, 0)), 0x9fe0ff); if (Math.random() < 0.4) hitFoe(foe, 1); } }
        else M.c.play("Idle");
        if (leaving && there) { scene.remove(M.c.root); mixers.delete(M.c.mixer); n.mech = null; } }
    }
    for (let i = fx.length - 1; i >= 0; i--) { const f = fx[i]; f.life -= dt * 0.55; f.s.position.y += dt * f.rise; f.s.position.addScaledVector(wind, dt * 1.5); f.s.material.opacity = Math.max(0, f.life * 0.7); f.s.scale.multiplyScalar(1 + dt * 0.5); if (f.life <= 0) { scene.remove(f.s); fx.splice(i, 1); } }
    for (let i = raiders.length - 1; i >= 0; i--) { const R = raiders[i], { r, n, c } = R;
      if (R.dying > 0) { R.dying -= dt; if (R.dying <= 0) { puff(r.position.clone().add(new THREE.Vector3(0, 0.4, 0)), 0x6a6a6a, 1.2, 0.5); scene.remove(r); if (c) mixers.delete(c.mixer); raiders.splice(i, 1); } continue; }
      if (!R.path || !R.path.length) r.position.y += ((n.g.position.y) - r.position.y) * Math.min(1, dt * 3);
      if (n.p.busyness !== "overloaded" || R.hit) { R.dying = 1.8; if (c) c.play("Death", { once: true, fade: 0.1 }); fxs.explode(r.position.clone(), 0.8); if (Math.random() < 0.5) sound.play("explosion"); continue; }
      let there = false;
      if (R.path && R.path.length) { if (R.mover.step(R.path[0], dt)) R.path.shift(); r.position.y = world.heightAt(r.position.x, r.position.z); }
      else there = R.mover.step(R.spot, dt);
      if (!there) { if (c) c.play("Run", { speed: 1.1 }); }
      else { const to = n.g.position.clone().sub(r.position); r.rotation.y = Math.atan2(to.x, to.z); if (c) c.play("Shoot");
        R.shotT -= dt; if (R.shotT <= 0) { R.shotT = 0.5 + Math.random() * 0.7; const hit = n.g.position.clone().add(new THREE.Vector3(1 + Math.random(), 0.8 + Math.random() * 2, (Math.random() - 0.5) * 2));
          fxs.tracer(r.position.clone().add(new THREE.Vector3(0, 0.5, 0)), hit, 0xff5a3a); if (Math.random() < 0.3) puff(hit, 0x4a3a30, 0.6, 0.4); } } }
    battleT = Math.max(0, battleT - dt);
    const busyAny = [...nodes.values()].some((n) => n.p.busyness === "overloaded");
    sound.setIntensity(battleT > 0 || busyAny ? 0.9 : [...nodes.values()].some((n) => n.p.busyness === "busy") ? 0.35 : 0.05);
    for (const n of nodes.values()) if (n.body.userData.spin) n.body.userData.spin.rotation.z = t;
    const remove = (i) => { const u = units[i]; scene.remove(u.m); if (u.c) mixers.delete(u.c.mixer); units.splice(i, 1); };
    for (let i = units.length - 1; i >= 0; i--) { const u = units[i];
      if (u.state === "die") { u.life -= dt; if (!u.c) { u.m.rotation.z += dt * 4; u.m.position.y -= dt * 0.3; }
        if (u.life <= 0) { if (u.c) puff(u.m.position.clone().add(new THREE.Vector3(0, 0.3, 0)), 0x9a9a90, 0.8, 0.3); remove(i); } continue; }
      if (u.state === "unload") { u.wait -= dt; if (u.wait <= 0) { dropCargo(u); sendHome(u); } }
      const onRoad = u.state === "march" || u.state === "home" || u.state === "exit" || u.state === "quay";
      const held = (onRoad && u.delay > 0 && (u.delay -= dt) > 0)                               // waiting its turn to leave
        || (onRoad && u.convoy != null && units.some((o) => o !== u && o.convoy === u.convoy && o.order < u.order && (o.state === u.state || o.state === "unload")
          && o.m.position.distanceTo(u.m.position) < 2.2));                                           // keep a truck length to the one in front
      const goal = held ? u.m.position : onRoad ? u.path[0] : u.goal;
      const arrived = u.mover.step(goal, dt);
      const groundY = world.heightAt(u.m.position.x, u.m.position.z);                         // plateau, ramp, road, bridge
      u.m.position.y += (groundY - u.m.position.y) * Math.min(1, dt * 6);
      // nearest raider in range: soldiers shoot, tanks turn the turret and fire
      let foe = null, best = 9; for (const R of raiders) { if (R.dying) continue; const dd = R.r.position.distanceTo(u.m.position); if (dd < best) { best = dd; foe = R; } }
      if (u.c) {
        if (!arrived) u.c.play("Run", { speed: 0.7 + u.mover.v * 0.35 });
        else if (foe) { const to = foe.r.position.clone().sub(u.m.position); u.m.rotation.y = Math.atan2(to.x, to.z); u.c.play("Idle_Gun_Shoot");
          u.fireT = (u.fireT ?? Math.random()) - dt; if (u.fireT <= 0) { u.fireT = 0.35 + Math.random() * 0.4; const fwd = to.clone().setY(0).normalize();
            fxs.tracer(u.m.position.clone().add(new THREE.Vector3(0, 0.5, 0)).addScaledVector(fwd, 0.3), foe.r.position.clone().add(new THREE.Vector3(0, 0.45, 0))); if (Math.random() < 0.3) hitFoe(foe, 1); } }
        else { u.shotT -= dt; u.c.play(u.shotT < 0 && u.shotT > -1.2 ? "Idle_Gun_Pointing" : "Idle_Gun"); if (u.shotT < -1.2) u.shotT = 4 + Math.random() * 6; }
      }
      if (u.rig) { u.rig.update(dt, u.mover.v, foe ? foe.r.position.clone().add(new THREE.Vector3(0, 0.5, 0)) : null);
        if (u.kind === "tank" && foe && arrived) { u.shotT -= dt; if (u.shotT <= 0) { u.shotT = 2.5 + Math.random() * 2; const muzzle = u.rig.fire(); puff(muzzle, 0xd8d0c0, 0.8, 0.3); sound.play("cannon"); const R = foe; fxs.shell(muzzle, foe.r.position.clone(), () => hitFoe(R, 3)); } }
        if (u.mover.v > 0.4 && Math.random() < dt * 6) puff(u.m.position.clone().add(new THREE.Vector3(0, 0.15, 0)), 0xb8a888, 0.45, 0.15); }   // dust
      const parked = u.state === "quay" && u.path.length === 1; u.atSpot = parked && arrived && !held;   // harbour queue: hold at the spot
      if (arrived && onRoad && !held && !parked) { u.path.shift(); if (!u.path.length) {
        if (u.state === "exit") { remove(i); continue; }                                            // far off the map now
        if (u.state === "home") { u.state = "rally"; u.goal = u.m.position.clone(); u.path = null; continue; }
        if (u.kind === "truck") { if (!u.n.slowDone) { u.n.slowDone = true; actionCam(u.m.position); setTimeout(() => (u.n.slowDone = false), 15000); } }
        if (u.kind === "truck") fxs.flare(u.m.position.clone().add(new THREE.Vector3(0, 0.8, 0)), [0x7fe35c, 0xffc857, 0x5fe3cf][i % 3]);
        puff(u.m.position.clone().add(new THREE.Vector3(0, 0.6, 0)), 0x7fe35c, 0.7, 0.6);
        u.state = "unload"; u.goal = u.m.position.clone(); u.path = null; u.wait = 2.5 + Math.random() * 2; } } }   // delivered: unload, then head home
    for (const m of mixers) m.update(dt);
    if (!attract) freeKeys(rdt); else if (Math.abs(yaw) > 0.001) { yaw += (0 - yaw) * Math.min(1, rdt * 1.5); placeCam(); }
    if (slowT > 0 && slowAt && !pinned) { target.lerp(slowAt, 0.08); zoom += (8 - zoom) * 0.08; placeCam(); }
    else if (pinned && nodes.has(pinned.p.name)) { target.lerp(pinned.g.position, 0.06); zoom += (12 - zoom) * 0.05; placeCam(); }
    else if (closeUp && nodes.has(closeUp)) { if (attract) { attract = false; hud.querySelector("#wr-attract").textContent = "Camera: free (back to auto)"; } target.lerp(nodes.get(closeUp).g.position, 0.2); zoom += (+(params.get("zoom") || 6) - zoom) * 0.2; placeCam(); }
    // director: cut to the latest event (simulated cursor hovers it), otherwise tour the busiest bases
    harbourT = Math.max(0, harbourT - dt);
    // the main action wins: while a base is under attack the director holds on it (another attack takes over only when
    // clearly worse), lingers a few seconds after it ends, then goes back to its tour
    const attacked = [...nodes.values()].filter((n) => n.p.busyness === "overloaded");
    if (attacked.length) {
      const worst = attacked.sort((a, b) => (b.p.load || 0) - (a.p.load || 0))[0];
      if (!holdNode || !attacked.includes(holdNode) || (worst.p.load || 0) > (holdNode.p.load || 0) * 1.5) holdNode = worst;
      holdLinger = 6;
    } else if (holdNode) { holdLinger -= dt; if (holdLinger <= 0) holdNode = null; }
    if (attract && holdNode && !pinned && slowT <= 0) {
      target.lerp(holdNode.g.position, 0.05); zoom += (9 - zoom) * 0.04; placeCam();
      if (!hovered) { const sp = screenOf(holdNode.g.position.clone().add(new THREE.Vector3(0, 2, 0)));
        cursor.style.display = "block"; cursor.style.left = `${sp.x}px`; cursor.style.top = `${sp.y}px`; clearHover(); showCard(holdNode, sp); }
    } else if (attract && harbourT > 0 && !pinned && slowT <= 0) {   // a ship has berthed: look at the harbour for a few seconds
      cursor.style.display = "none"; clearHover(); target.lerp(harbour.center, 0.04); zoom += (11 - zoom) * 0.03; placeCam();
    } else if (attract && nodes.size && !pinned && slowT <= 0) {
      let f = null;
      if (focusName && focusT > 0 && nodes.has(focusName)) { focusT -= dt; f = nodes.get(focusName); if (focusT <= 0) { focusName = null; cursor.style.display = "none"; clearHover(); } }
      else { tourT -= dt; const list = [...nodes.values()].sort((a, b) => ({ overloaded: 3, busy: 2, light: 1 }[b.p.busyness] || 0) - ({ overloaded: 3, busy: 2, light: 1 }[a.p.busyness] || 0));
        if (tourT <= 0) { tourI = (tourI + 1) % (list.length + 1); tourT = 8; } f = tourI === list.length ? null : list[tourI % list.length]; }
      const goal = f ? f.g.position : new THREE.Vector3(0, 0, 0), goalZoom = f ? (focusName ? 11 : 15) : 30;
      target.lerp(goal, focusName ? 0.05 : 0.02); punch = Math.max(0, punch - dt * 1.5); zoom += (goalZoom - punch * 4 - zoom) * 0.03; placeCam();
      if (f && !hovered) { const sp = screenOf(f.g.position.clone().add(new THREE.Vector3(0, 2, 0)));
        cursor.style.display = "block"; cursor.style.left = `${sp.x}px`; cursor.style.top = `${sp.y}px`; clearHover(); showCard(f, sp); }
      else if (!f && !hovered) { cursor.style.display = "none"; clearHover(); }
    }
    if (performance.now() - bcLast > 1000) { bcLast = performance.now();
      bc.tick({ projects: [...nodes.values()].map((n) => ({ ...n.p, pos: n.g.position })), weather: env.weather, camera: target }); }
    fxs.update(dt);
    if ((frameN++ % 120) === 0) scene.traverse((o) => { if (seeThrough(o)) o.layers.set(1); });   // children added to groups later
    harvesters.update(t, dt);
    harbour.update(t, dt, { lampsOn: envState.lampsOn });
    life.update(t, dt, { night: envState.night, wet: ["rain", "storm", "drizzle"].includes(env.weather.kind), mist: envState.mist });
    const camHome = cam.position.clone(); shake = Math.max(0, shake - dt * 1.8);
    if (shake > 0) { cam.position.add(new THREE.Vector3((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake)); cam.updateMatrixWorld(); }
    post.render(envState.night, Math.max(0, Math.min(1, (22 - zoom) / 14)));
    if (shake > 0) { cam.position.copy(camHome); cam.updateMatrixWorld(); }
  });
  return { update, setView: (o) => env.setOverride(o) };   // e.g. { hour: 21 } or { kind: "storm" }
}
