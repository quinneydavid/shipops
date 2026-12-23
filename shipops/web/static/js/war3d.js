// ShipOps War Room. Place Blender assemblies from the sanitised feed.
// Static geometry is shared. Each project controls its own lights and moving parts.
import * as THREE from "/static/vendor/three.module.min.js";
import { createWorkshops, WORKSHOP_PAD } from "/static/js/workshops.js";
import { BASE_SCALE, capacity, createSeats, forwardNeeded, homeFor, openForward, overflow } from "/static/js/bases.js";
import { createArmoury } from "/static/js/armoury.js";
import { MARCH, marchHeight, TERRITORY, createTerritory } from "/static/js/territory.js";
import { createFront } from "/static/js/front.js";
import { createAssaults, WAVE } from "/static/js/assaults.js";
import { createOutage } from "/static/js/outage.js";
import { createFrontline } from "/static/js/frontline.js";
import { createSwarm } from "/static/js/swarm.js";
import { createSupply, linkColor, pickupBlocked, stoppage, supplyLamp } from "/static/js/supply.js";
import { createRuins } from "/static/js/ruins.js";
import { allocateLots, LOT } from "/static/js/lots.js";
import { bayAt, bayPlan, haulScale, ROAD_SCALE, vehicleScale } from "/static/js/bays.js";
import { buildWorld, HELIPAD, TRACK_JUNCTION_X, roadMask, BRIDGE_MASK, ROAD_MASK } from "/static/js/world.js";
import { createLighting } from "/static/js/lighting.js";
import { createRealism, wearEdges } from "/static/js/realism.js";
import { addEnvironment, constructionFrame, createPackager, projectSite, teamFlag } from "/static/js/buildings.js";
import { createEnvironment } from "/static/js/env.js";
import { alarm, createScouts, SCOUT } from "/static/js/scouts.js";
import { confirmedLive, createBulletins, currentReadingEvent, exhaustedQuota, leadStory, loginCut, probeExpired, projectAtTime, readingDeadline, systems } from "/static/js/fielddesk.js";
import { createBisonWatch, createCommand, supplyStops } from "/static/js/command.js";
import { createCloseups } from "/static/js/closeups.js";
import { createFieldCamera } from "/static/js/fieldcam.js";
import { createFieldTour } from "/static/js/tour.js";
import { createSegments } from "/static/js/recap.js";
import { createRadio } from "/static/js/frequency.js";
import { createMinimap } from "/static/js/minimap.js";
import { createBroadcast } from "/static/js/broadcast.js";
import { createAirtime } from "/static/js/airtime.js";
import { createMutter } from "/static/js/mutter.js";
import { createSound } from "/static/js/sound.js";
import { createComposer, createFX } from "/static/js/fx.js";
import { createLife, batchTraffic } from "/static/js/life.js";
import { createCrew } from "/static/js/crew.js";
import { agentShift, baseOffline, buildingRole, constructionPercent } from "/static/js/operations.js";
import { createPanel, decisionReason, esc } from "/static/js/panel.js";
import { createHarvesters, motorLift } from "/static/js/harvest.js";
import { BARRACKS, MUSTER, createBarracks } from "/static/js/barracks.js";
import { createQueues } from "/static/js/queues.js";
import { createConveyors } from "/static/js/conveyor.js";
import { PAD, createSkywatch } from "/static/js/skywatch.js";
import { createWire } from "/static/js/wire.js";
import { createSlim } from "/static/js/slim.js";
import { createSquads } from "/static/js/squads.js";
import { createDoorways } from "/static/js/footmen.js";
import { createOfficers } from "/static/js/officers.js";
import { createDamage } from "/static/js/damage.js";
import { createEvening } from "/static/js/evening.js";
import { createSalvage, recoveryRig } from "/static/js/salvage.js";
import { createStores, createConvoys } from "/static/js/convoys.js";
import { createHarbour } from "/static/js/harbour.js";
import { loadModels, character, Mover, tank as makeTankRig, apc as makeApcRig, truck as makeTruckRig, PAINT } from "/static/js/models.js";

const TONE = { blue: 0x2fb8a8, violet: 0x8b6fd8, gold: 0xd4a72c, ok: 0x3fb950 };      // owner tone (settings) -> team colour
const TEAM = new Proxy({}, { get: (_, owner) => TONE[toneOf[owner]] ?? TONE.blue });
const toneOf = {};                                                                       // owner -> tone, from the project list
const GATE_X = { core: -15.5, edge: 14, yard: -6, lab: 14 };
export const ZONES = {
  core: { x: -14, z: -11.75, w: 22, d: 14, h: 1.2, color: 0x6f7365, label: "CORE BASE" },
  edge: { x: 16.5, z: -19, w: 17, d: 26, h: 1.6, color: 0x6a6e60, label: "EDGE OUTPOST" },
  yard: { x: -8, z: 13.5, w: 22, d: 12, h: 0.6, color: 0x7a6a4c, label: "BUILD YARD" },
  lab: { x: 23.5, z: 13, w: 25, d: 10, h: 0.9, color: 0x626a70, label: "LAB DEPOT" },
};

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

// --- units: ground crew and deployment traffic -------------------------------------------
function makeSoldier(team) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.13, 0.28, 4, 8), mat(team)); body.position.y = 0.32; g.add(body);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.11, 10, 8), mat(0xe8c9a0)); head.position.y = 0.62; g.add(head);
  const helm = new THREE.Mesh(new THREE.SphereGeometry(0.12, 10, 6, 0, Math.PI * 2, 0, Math.PI / 2), mat(0x3d4a2e)); helm.position.y = 0.64; g.add(helm);
  const gun = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.05, 0.36), mat(0x222222)); gun.position.set(0.12, 0.36, 0.1); g.add(gun);
  g.traverse((m) => (m.castShadow = true)); return g;
}

export async function start(el, projects = []) {
  // Open the forward bases before the ground is shaped around them.
  const room = Object.fromEntries(Object.entries(GATE_X).map(([key, x]) => [key, capacity(ZONES[key], x)]));
  const built = openForward(ZONES, overflow(projects, room)), assign = createSeats(ZONES, room);
  let seats = new Map();
  const zoneFor = p => seats.get(p.name)?.zone || homeFor(p);
  const params = new URLSearchParams(location.hash.split("?")[1]);
  const direct = params.get("broadcast") === "1" && params.get("saver") !== "1";
  // The TV at full quality: a GPU that can carry the desktop picture draws it for the encoder too.
  const film = direct && params.get("quality") === "full";
  const lowQ = !film && params.get("broadcast") === "1" || new URLSearchParams(location.search).get("quality") === "low" || Math.min(innerWidth, innerHeight) < 500;
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: !direct, precision: "highp" });
  renderer.setPixelRatio(Math.min(lowQ ? 1 : 2, window.devicePixelRatio));
  renderer.localClippingEnabled = true;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.outputColorSpace = THREE.SRGBColorSpace;
  el.appendChild(renderer.domElement);
  const models = await loadModels(lowQ), mixers = new Set();
  if (params.get("look") !== "plain") wearEdges(models);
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
  let tracking = null, originalRig = null, hauler = null;
  // A close-up looks through a lens of its own (closeups.js). The map camera keeps its place meanwhile.
  // Detail, shadows, lamps and sound follow whichever of the two is on screen.
  let closeups = null;
  const eye = { get cam() { return closeups?.active ? closeups.lens : cam; }, get target() { return closeups?.active ? closeups.target : target; },
    get zoom() { return closeups?.active ? closeups.zoom : zoom; } };
  let viewW = 0, viewH = 0, apronView = 0, worksView = false;
  const placeCam = () => {
    const w = el.clientWidth, h = el.clientHeight, a = w / Math.max(1, h);
    cam.left = -zoom * a; cam.right = zoom * a; cam.top = zoom; cam.bottom = -zoom;
    const angle = Math.PI / 4 + yaw;
    // Keep camera distance stable as the lens drops to see inside a loading bay.
    let tilt = .49 + .125 * THREE.MathUtils.smoothstep(zoom, 3, 12);
    // The packaging bay faces the rear perimeter. Look over the wall.
    if (worksView) tilt = .79;
    tilt += (.91 - tilt) * apronView;
    if (tracking) {
      const gate = world.gates[tracking.n.zone];
      const distance = Math.hypot(gate.x - target.x, gate.z - target.z);
      tilt = 1.2 - .64 * THREE.MathUtils.smoothstep(distance, 1, 4.4);
    }
    const radius = 69.28 * Math.cos(tilt);
    cam.position.set(radius * Math.cos(angle), 69.28 * Math.sin(tilt), radius * Math.sin(angle)).add(target);
    cam.lookAt(target); cam.updateProjectionMatrix();
    // Moving the camera must never resize the WebGL drawing buffer or the AO targets.
    if (viewW !== w || viewH !== h) {
      viewW = w; viewH = h;
      renderer.setSize(w, h); post?.setSize(w, h);
    }
  };
  // The kiosk renders straight to the drawing buffer. Keep native edges and text
  // instead of running the scene through bloom and tilt-shift before encoding.
  // At full quality it takes both, with the blur kept to the frame edge.
  if (!direct || film) post = await createComposer(renderer, scene, cam, { low: lowQ, samples: film ? 4 : 0 });
  new ResizeObserver(placeCam).observe(el); placeCam();

  const hemi = new THREE.HemisphereLight(0xcfe3ff, 0x3a2a1a, 0.9); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffe2b8, 2.2); sun.position.set(30, 50, 18); sun.castShadow = true;
  const shadowSize = direct && !film ? 1024 : 2048;
  sun.shadow.mapSize.set(shadowSize, shadowSize); Object.assign(sun.shadow.camera, { left: -45, right: 45, top: 45, bottom: -45, far: 140 }); scene.add(sun);

  const world = buildWorld(scene, ZONES, { low: lowQ, models, bridge: models.bridge,
    checkpoint: models.checkpoint, watchtower: models.watchtower, fir: models.fir, perimeter: models.perimeter });
  // All aprons share the same concrete and paint, including the rain response.
  models.apron?.scene.traverse(o => { if (o.isMesh) world.pavement.push(o.material); });
  const armoury = createArmoury(scene, models.armoury, textSprite);
  const territory = createTerritory(scene, models.territory, textSprite);
  const front = createFront(scene, models.battlefield, world.front, lowQ);
  const supply = createSupply(scene, models.vault);
  const ruins = createRuins(scene, models.ruin);
  const barracks = createBarracks(scene, models, textSprite, world.bulbM);
  const workshops = createWorkshops(scene, models.workshop, models.apron, textSprite);
  const queues = createQueues(scene, models, world.bulbM, workshops.bays, lowQ, direct);
  const conveyors = createConveyors(scene, models.conveyor, world.bulbM, textSprite, (...at) => puff(...at));
  await addEnvironment(renderer, scene);
  for (const [key, z] of Object.entries(ZONES)) {
    const l = textSprite(z.label, "#FFC857"); l.position.set(z.x - z.w / 2 + 4, z.h + 1.6, z.z + z.d / 2 - 0.6); l.scale.set(8, 1.5, 1); l.visible = false; scene.add(l);
  }


  const nodes = new Map(), plots = {}, fx = [];
  function layout(projects) {
    const places = new Map();
    seats = assign(projects);
    for (const [key, zone] of Object.entries(ZONES)) {
      const names = projects.filter(p => zoneFor(p) === key).map(p => p.name);
      // Keep room for services on sparse sites. Projects always get first choice.
      const plan = plots[key] = allocateLots(zone, world.gates[key].x, names, plots[key], zone.forward ? 8 : 3, BASE_SCALE);
      world.setLots(key, plan);
      plan.holders.forEach((name,i) => { if (name) places.set(name, plan.lots[i]); });
    }
    relayButton.hidden = !world.supportSites.some(g => g.visible && g.name === "Relay post");
    supportButton.hidden = !world.supportSites.some(g => g.visible);
    motorButton.hidden = !world.motorPools.some(g => g.visible);
    return places;
  }

  function fitBuilding(n, kind) {
    const role = buildingRole(kind);
    if (n.role === role) return;
    // A project.yaml edit only refits the structure. Keep the apron, crew,
    // delivery reservations and inspection target on their existing lot.
    n.frame?.dispose();
    n.frame = null;
    n.refit = n.role ? .05 : 1;
    n.role = role;
    for (const mixer of n.fans) mixer.stopAllAction();
    n.fans.length = 0;
    n.body.clear();
    for (const model of models.bases.get(role.model) || models.bases.get("Hydro")) {
      const shell = model.scene.clone(true);
      shell.position.set(0, 0, 0);
      shell.traverse(o => { if (o.material?.name === "Hall light") o.material = n.lit; });
      const mixer = new THREE.AnimationMixer(shell);
      for (const clip of model.clips) mixer.clipAction(clip).play();
      n.fans.push(mixer);
      n.body.add(shell);
      shell.visible = n.fans.length === 1;
    }
  }

  function build(p, previous) {
    const zone = zoneFor(p), g = new THREE.Group(), body = new THREE.Group();
    const team = TEAM[p.owner] || TONE.blue;
    const lit = new THREE.MeshStandardMaterial({ color: 0xbb7533, emissive: 0xff9a35 });
    const fans = [];
    body.position.set(0,.045,-.44);
    body.scale.setScalar(.29);
    g.add(body);
    const paint = box(2.1,.012,.085, new THREE.MeshStandardMaterial({ color: team }));
    paint.position.set(0,.065,1.48); paint.castShadow = false; g.add(paint);
    const live = confirmedLive(p);
    const flag = teamFlag(models.standard, team, live); flag.group.position.set(-3.42,.045,1.12); g.add(flag.group);
    const site = projectSite(models, p.name); g.add(site.group);
    const label = textSprite(p.name); label.position.set(0,3.75,0); label.visible = false; g.add(label);
    const fullH = 2.22;
    // A zone move can interrupt a breaker stroke before the new lift is safe.
    // Keep the animated rigs together and spatialise cues at their current base.
    const transfer = previous && previous.p.provider === p.provider && previous.p.harness === p.harness;
    const crew = transfer ? previous.crew :
      createCrew(models, mixers, name => sound.cue(name, eye.target.distanceTo(crew.workers.parent.position)));
    const workers = crew.workers;
    if (transfer) for (const w of workers.children) mixers.add(w.userData.c.mixer);
    g.add(workers);
    if (models.apron) g.add(models.apron.scene.clone(true));
    const stores = createStores(models, team);
    if (stores) g.add(stores.group);
    g.add(crew.consoles);
    const packager = createPackager(models, g);
    scene.add(g);
    g.userData.project = p.name;
    return { g, body, zone, lit, fans, site, flag, packager, fullH, workers, crew, stores, paint, team,
      lastBlock: previous?.lastBlock, scanSeen: previous?.scanSeen,
      label, smokeAt: new THREE.Vector3(0, 2.12, -.44) };
  }

  let mt = 1, urgency = 0;
  const env = createEnvironment(scene, sun, hemi, world, { low: lowQ });
  const lighting = createLighting(scene, sun, world, ZONES, WORKSHOP_PAD, lowQ, () => evening.lamps);
  const realism = createRealism({ scene, sun, hemi, world, low: lowQ, level: params.get("look") === "plain" ? 0 : 1 });   // ?look=plain : flat colours, studio light
  const slim = lowQ ? createSlim(scene) : null;   // lighter shapes in the wide views
  const closeUp = params.get("focus");   // ?focus=<project> : director off, camera close on that base (demos, checks)
  const camAt = (params.get("at") || "").split(",").map(Number);   // ?at=x,z&zoom=n : director off, camera fixed there (checks)
  if ((window.__shipopsDemo || window.__shipopsPreview) && (params.get("weather") || params.get("hour"))) env.setOverride({ kind: params.get("weather"), hour: params.get("hour") != null ? +params.get("hour") : null });
  let focusName = null, focusSource = null, focusT = 0, crewShot = null;
  let holdNode = null, holdLinger = 0;   // the main action (a base under attack): the camera stays on it, like live esports
  // action cam: after a big moment the camera moves in tight and the world runs in slow motion for a few seconds
  let slowT = 0, slowAt = null, lastSlow = -99, slowContact = null;
  const qual = { stage: 0, frames: 0, time: 0, level: 2 };
  const slowBox = document.createElement("div"); slowBox.hidden = true;
  slowBox.innerHTML = `<div style="position:absolute;right:16px;top:calc(7vh + 10px);font:800 13px system-ui;letter-spacing:.14em;color:#fff;background:#c62a2a;padding:5px 10px;border-radius:3px;display:flex;align-items:center;gap:7px"><span style="width:8px;height:8px;border-radius:50%;background:#fff"></span>SLOW MOTION</div>`;
  slowBox.style.cssText = "position:absolute;inset:0;pointer-events:none;z-index:2;box-sizing:border-box;border-top:7vh solid #000;border-bottom:7vh solid #000";
  el.appendChild(slowBox);
  const camFixed = camAt.length === 2 && camAt.every(Number.isFinite);   // ?at= also keeps the action cam out (checks)
  function actionCam(at, contact = null) {
    const now = performance.now() / 1000;
    if (now - lastSlow < 25 || pinned || camFixed || (contact && !attract)) return;
    if (holdNode && holdNode.g.position.distanceTo(at) > 6) return;
    lastSlow = now;
    slowAt = at.clone();
    slowT = 4.5;
    slowContact = contact;
  }
  function endContactShot() {
    if (!slowContact) return;
    slowContact = null;
    slowT = 0;
    slowBox.hidden = true;
  }
  let freshUntil = 0, onHold = false, guide = null;
  const air = createAirtime({ onWordless: () => bc.clear() });
  const sound = createSound(air);
  const radio = createRadio({ air,
    onAir: (who, seconds) => world.transmit(who, seconds),
    offAir: () => world.stopTransmission(),
    sound, say: (line, who, source, how) => bc.say(line, who, source, how),
    active: () => !el.hidden && performance.now() < freshUntil && !onHold,
    project: name => nodes.get(name)?.p,
  });
  const bc = createBroadcast(el, { onSay: radio.transmit, onLine: radio.report,
    free: () => radio.quiet,
    onFocus: (name, source) => {
      if (!nodes.has(name)) return;
      focusName = name;
      focusSource = source;
      focusT = 10;
      punch = 1;
    } });
  // The recap and the league table wait for a quiet board and never hold up live news.
  const segments = createSegments(el, { on: direct, say: bc.say, badge: bc.badge, busy: () => radio.busy,
    review: () => bc.review(projectAt), has: name => nodes.has(name), board: () => displayed,
    clear: () => attract && !pinned && !worst && !holdNode && !raiders.length &&
      !crewShot && !blackout.focus && slowT <= 0 &&
      !supply.active && !guide?.active && !onHold });
  // The enemy mutters on its own ground while nothing is happening at a base.
  const mutter = createMutter({ readLine: sound.readLine, say: bc.say, squelch: () => sound.play("radio"),
    audible: () => sound.on || !!window.shipopsTvSay, quiet: () => radio.quiet, night: () => env.phase.night,
    calm: () => !el.hidden && !onHold && performance.now() < freshUntil && !worst && !holdNode && slowT <= 0 && !supply.active &&
      !segments.active && !guide?.active && !assaults.count && !raiders.some(R => R.why !== "login" || !R.arrived) });
  let punch = 0, outputShot = false;
  function endFocus() {
    focusName = focusSource = null;
    focusT = punch = 0;
    if (!pinned) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
    }
  }

  // hover highlight + info card (names are hidden until hovered; the director "hovers" with a simulated cursor)
  // One overlay follows the selected apron through every change of lot.
  // Keep its vertex colours readable at night without lighting nearby units.
  const selection = models.selection?.scene;
  selection?.traverse(o => {
    if (!o.isMesh) return;
    o.material = new THREE.MeshBasicMaterial({ vertexColors:true, toneMapped:false, fog:false });
    o.castShadow = o.receiveShadow = false;
    o.raycast = () => {};
  });
  const card = document.createElement("div");
  card.style.cssText = "position:absolute;z-index:3;pointer-events:none;display:none;width:190px;overflow-wrap:anywhere;font:12px system-ui;color:#e9eef5;background:rgba(10,14,20,.92);border:1px solid #67ffdb;border-radius:6px;padding:8px 10px;box-shadow:0 6px 18px rgba(0,0,0,.5)";
  const cursor = document.createElement("div");
  cursor.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 2l7 19 2.5-7.5L20 11z" fill="#fff" stroke="#000" stroke-width="1.5"/></svg>`;
  cursor.style.cssText = "position:absolute;z-index:4;pointer-events:none;display:none;transition:left .9s cubic-bezier(.2,.8,.2,1),top .9s cubic-bezier(.2,.8,.2,1)";
  el.append(card, cursor);
  let pinned = null, inspectingTruck = false;   // Pause the director while inspecting a project.
  const panel = createPanel(el, {
    onClose: () => { pinned = null; clearHover(); },
    tripFor: name => harvesters.trip(name),
    onCrew: (name, active) => {
      if (pinned?.p?.name !== name) return false;
      // A reading can expire between drawing the button and clicking it.
      if (active && (!pinned.workers.children.length || feedExpired() ||
          probeExpired(pinned.p, Date.now()/1000))) return false;
      inspectingTruck = false;
      if (active) {
        apronView = 0;
        highlight(null);
        inspectCrew(pinned);
      } else {
        yaw = .24;
        highlight(feedExpired() ? null : pinned);
      }
      return true;
    },
    onFollow: name => {
      const truck = harvesters.trip(name);
      if (truck && truck.leg !== "queued" && !feedExpired()) followBison(truck);
    },
    onArmoury: () => {
      clearHover(); setFree(true); slowT = 0;
      target.copy(armoury.center);
      zoom = 3.7; yaw = .47; placeCam();
    },
    onVault: () => {
      clearHover(); setFree(true); slowT = 0;
      target.copy(supply.vault.center);
      zoom = 3.1; yaw = -.046; placeCam();
    },
    onRetired: name => {
      const r = ruins.find(name);
      if (!r) return;
      clearHover(); setFree(true); slowT = 0;
      target.set(r.x, r.scale * 3.4, r.z);
      zoom = r.scale * Math.max(6.4, 7 * el.clientHeight / Math.max(1, el.clientWidth));
      yaw = r.angle - .41; placeCam();
    },
    siteRoster: group => {
      if (feedExpired()) return null;
      const zone = group.userData.site.zone;
      return [...nodes.values()].filter(n => n.zone === zone).map(n => n.p);
    },
    onInspect: name => { const node = nodes.get(name); if (node) openPanel(node); },
  });
  function openPanel(hit) {
    stopTracking();
    closeups?.interrupt();
    inspectingTruck = hit.kind === "bison";
    const n = inspectingTruck ? hit.node : hit;
    if (n.kind === "site") {
      setFree(true);
      panel.openSite(n.group);
      return;
    }
    if (n.kind === "armoury") { panel.openArmoury(); return; }
    if (n.kind === "vault") { panel.openVault(); return; }
    if (n.kind === "ruin") { panel.openRetired(n.title); return; }
    if (n.platform) {
      clearHover(); setFree(true);
      panel.openRunners();
      return;
    }
    if (n.kind) {
      clearHover(); if (!feedExpired()) sound.ack(); pinned = n;
      panel.openWorkshop(n);
      return;
    }
    const stale = feedExpired();
    if (!stale) {
      if (raiders.some(R => R.n === n && inPosition(R))) sound.intercept(target.distanceTo(n.g.position));
      else sound.ack();
    }
    pinned = n;
    // Leave the crew's angle behind. A Bison keeps its own road view.
    if (panel.crewView && !inspectingTruck) yaw = .24;
    panel.open(n.p, n.crew, stale);
    // Selecting a vehicle should leave the exchange or road in view.
    if (inspectingTruck) { clearHover(); setFree(true); return; }
    card.style.display = "none";
    highlight(stale ? null : n);
  }
  let hovered = null, lastCard = null, labelled = null;
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  ray.layers.enable(1);
  const screenOf = (v) => {
    cardPoint.copy(v); cardPoint.y += 2; cardPoint.project(cam);
    cardPoint.x = (cardPoint.x + 1) / 2 * el.clientWidth;
    cardPoint.y = (1 - cardPoint.y) / 2 * el.clientHeight;
    return cardPoint;
  };
  function updateCard(n) {
    if (lastCard !== n.p) {
      lastCard = n.p;
      const p = n.p, load = p.load != null ? `${p.load} · ${p.busyness ?? ""}` : p.busyness ?? "—";
      const activity = p.vmExpired && !baseOffline(p) ? "VM reading expired" : "load " + load;
      const shift = agentShift(p);
      const stops = supplyStops(p, exhaustedQuota(p)).join(" · ");
      const hold = n.crew.resetting ? "Resetting breaker" : n.crew.awaiting ? (n.crew.standby ? "Crew on standby<br>Pending · " :
        "Awaiting supply checks<br>") + esc(n.crew.awaiting) : "";
      const staff = shift && !n.crew.held && !n.crew.resetting ? `${shift.working} working · ${shift.waiting} waiting` :
        p.agents != null ? `${p.agents} agent session${p.agents === 1 ? "" : "s"}` : "";
      card.innerHTML = `<b style="font-size:14px">${esc(p.name)}</b> <span style="color:${p.owner_tone === "violet" ? "#b39bff" : p.owner_tone === "gold" ? "#f2cc60" : p.owner_tone === "ok" ? "#7ee2a8" : "#5fe3cf"}">${esc(p.owner || "")}</span><br>
        ${p.parked ? "Parked · code only" : `${esc(p.stage || "Stage unknown")}${p.percent == null ? "" : ' · <b style="color:#ffc857">' + esc(p.percent) + '%</b>'}`}<br>${esc(activity)}<br>${staff ? esc(staff) + "<br>" : ""}
        ${p.cve?.open > 0 ? "Maintenance · open CVEs " + esc(p.cve.open) + "<br>" : ""}${p.ci === "failing" ? '<b style="color:#ff8976">CI failed</b><br>' : ""}${stops ? `<b style="color:#ff8976">${esc(stops)}</b><br>` : ""}${hold ? `<span style="color:#9ed8fa">${hold}</span><br>` : ""}${n.decision ? "Human input needed<br>" : ""}${p.model ? `${esc(p.harness || "Model")} · ${esc(p.model)}` : ""}${p.login_alert ? `<br><span style="color:#ff8a7a">login lost mid-job</span>` : ""}`;
    }
  }
  function highlight(n) {
    if (labelled === n) return;
    if (labelled) labelled.label.visible = false;
    labelled = n;
    if (n) {
      n.label.visible = true;
      if (selection) n.g.add(selection);
    } else selection?.removeFromParent();
  }
  function showCard(n, at) {
    if (feedExpired()) { clearHover(); return; }
    if (n.kind || n.platform) {
      highlight(null);
      lastCard = null;
      card.textContent = n.title + " · " + n.status;
      card.style.display = "block";
      card.style.left = Math.max(0, Math.min(el.clientWidth - 220, at.x + 18)) + "px";
      card.style.top = Math.max(60, at.y - 20) + "px";
      return;
    }
    highlight(n);
    updateCard(n);
    card.style.display = "block"; card.style.left = `${Math.min(el.clientWidth - 220, at.x + 18)}px`; card.style.top = `${Math.max(60, at.y - 20)}px`;
  }
  function clearHover() { card.style.display = "none"; highlight(null); }
  function pickAt(clientX, clientY) {
    const r = renderer.domElement.getBoundingClientRect(); ndc.set(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, eye.cam);
    const targets = [...harvesters.picks, ...workshops.picks, ...armoury.picks, ...supply.picks, ...ruins.picks, ...barracks.picks, ...queues.picks, ...convoys.picks, ...world.supportSites, ...world.motorPools];
    for (const r of raiders) targets.push(r.r);
    nodes.forEach((n) => targets.push(n.g));
    for (const hit of ray.intersectObjects(targets, true)) {
      const cut = hit.object.material?.clippingPlanes?.[0];
      if (cut ? cut.distanceToPoint(hit.point) < 0 : !hit.object.layers.isEnabled(0)) continue;
      let root = null, visible = true;
      for (let o = hit.object; o; o = o.parent) {
        if (!o.visible) { visible = false; break; }
        if (o.userData.site) return { ...o.userData.site, group: o };
        if (o.userData.armoury) return armoury;
        if (o.userData.vault) return supply.vault;
        if (o.userData.ruins) return ruins.at(hit.instanceId);
        if (o.userData.barracks || o.userData.barracksCrew) return barracks.pick(o, hit.instanceId);
        if (o.userData.queue) return queues.pick(o, hit.instanceId);
        if (o.userData.workshop) return workshops.bays[o.userData.workshop];
        if (o.userData.project) root = o;
      }
      if (!visible || !root) continue;
      const node = nodes.get(root.userData.project);
      if (!node) continue;
      if (harvesters.trip(node.p.name)?.m?.g === root) return {kind:"bison", node};
      return node;
    }
    return null;
  }

  // events from real changes -> kill-feed, caster, call-outs, director
  const news = {
    attack: "under attack", repelled: "load eased", "ci-pass": "CI passed", "ci-fail": "CI failed",
    "tokens-low": "quota low", "tokens-critical": "quota critical", "tokens-empty": "limit reached",
    "local-unavailable": "local GPU unavailable", "local-restored": "local GPU available again",
    needs: "commander needed", "quota-reset": "quota refreshed", "limit-cleared": "limit cleared", "login-expiring": "login expiring",
    "login-restored": "login restored", login: "login lost", "gate-refused": "Gate refused an operation",
    "scan-blocked": "scan reported findings", "vault-open": "vault delivery", new: "new base",
    image: "image built", pr: "pull request opened", merge: "merged", deploy: "deployed", live: "live check passed",
    "release-deployed": "release deployed", release: "release tagged", "release-live": "release live", export: "published", budget: "budget exhausted", resize: "VM resized",
  };
  function spatial(name, point) {
    if (!sound.on || !name) return;
    if (!point) { sound.play(name); return; }
    const { cam, target, zoom } = eye, x = point.x - target.x, z = point.z - target.z;
    const pan = (x * cam.matrixWorld.elements[0] + z * cam.matrixWorld.elements[2]) / Math.max(3, zoom);
    sound.play(name, Math.hypot(x, z), pan);
  }
  function sfx(type, p, quiet) { spatial({ commit: "ready", pr: "radio", "ci-fail": "explosion", "ci-pass": "ready", attack: "alarm", repelled: "fanfare", deploy: "fanfare", image: "ready", new: "radio", login: "radio", weather: "radio" }[type], nodes.get(p?.name)?.g.position);
    const ops = { "ci-fail": "ci-fail", "ci-pass": "ci-pass", attack: "attack", repelled: "repelled", deploy: "deploy", image: "image",
      new: "new", pr: "pr", merge: "merge", release: "release", login: "login", "tokens-low": "tokens-low", budget: "budget" }[type]
      || (type === "weather" ? "storm" : null);
    if (ops && !quiet) sound.announce(ops);
    if (type === "deploy") deployT = 10;
    }
  function emit(type, p, extra = {}) {
    sfx(type, p, extra.quiet);
    react(type, p, extra);
    if (type === "commit") return;
    const icon = type === "ci-fail" ? "attack" : type === "ci-pass" ? "merge" : extra.icon;
    bc.event({ type, icon, project:p?.name, owner:p?.owner, p, ...extra,
      text:extra.text || `${p ? p.name + " · " : ""}${extra.what || type}` });
  }
  const newEvents = createBulletins();
  const projectAt = name => nodes.get(name)?.p;
  const checksFor = name => nodes.get(name)?.crew.awaiting;
  const tour = [], priority = { overloaded: 3, busy: 2, light: 1 };
  let worst = null;
  function removeBase(n) {
    if (hovered === n) hovered = null;
    if (labelled === n) { clearHover(); cursor.style.display = "none"; lastCard = null; }
    convoys.remove(n);
    scene.remove(n.g);
    n.frame?.dispose();
    n.site.dispose();
    n.flag.dispose();
    n.packager?.dispose();
    n.lit.dispose();
    for (const mixer of n.fans) mixer.stopAllAction();
    world.defences[n.zone]?.clear(n.p.name);
    for (const w of n.workers.children) if (w.userData.c) mixers.delete(w.userData.c.mixer);
    if (n.mech) { scene.remove(n.mech.c.root); mixers.delete(n.mech.c.mixer); }
    if (holdNode === n) holdNode = null;
    if (pinned === n) panel.close();
  }
  // Only the TV worker can request a lead-in. Queue whole sanitised polls so a
  // new total cannot spoil the action, and play sound and commentary on the cut.
  const lead = direct && window.__shipopsLead === 4000 ? 4000 : 0;
  const heartbeatMs = 45000;
  function feedExpired(now = performance.now()) {
    return now >= freshUntil && (!window.__shipopsPreview || lead > 0);
  }
  // Match the event against both the board that received it and the one
  // the viewer will see. Use the same test for the lead-in and the cut.
  function readingEvents(events, original, displayed, at) {
    const index = new Map(original.map((p,i) => [p.name,i]));
    const project = name => displayed[index.get(name)];
    const valid = events.filter(e => {
      const i = index.get(e.project);
      return currentReadingEvent(e, displayed[i], at, original[i]);
    });
    return {valid, project};
  }
  const pending = [];
  let received = 0, lastPoll = 0, shown = 0;
  function update(projects, events = [], environment = {}, observed = Date.now(), builders = [], operations = {}) {
    // A wall clock correction can put a new poll before the last one.
    // Only live dashboard deliveries have a request ID and monotonic receipt
    // time. Keep timestamp ordering for callers supplying snapshots directly.
    const poll = operations.poll, now = performance.now();
    const age = Math.max(0, poll ? now - poll.at : Date.now() - observed);
    const repeated = poll ? poll.id <= lastPoll : observed <= received;
    if ((!window.__shipopsPreview || lead) && (repeated || age >= heartbeatMs)) return;
    const expires = now + heartbeatMs + (shown ? lead : 0) - age;
    if (poll) lastPoll = poll.id;
    received = observed;
    // A measured increase during a stop stays in the total. Reject that
    // pickup before the TV delay can age the stop out of the displayed view.
    if (events.some(e => e.type === "harvest")) {
      const blocked = new Set();
      for (const p of projects) if (pickupBlocked(p)) blocked.add(p.name);
      if (blocked.size) events = events.filter(e => e.type !== "harvest" || !blocked.has(e.project));
    }
    if (!lead || !shown) {
      shown = observed;
      present(projects, events, environment, builders, operations, expires);
      return;
    }
    // Do not move the camera to a warning that expires before the cut.
    const atCut = (Date.now() + lead)/1000;
    const incoming = projects.map(p => projectAtTime(p,atCut));
    const {valid, project} = readingEvents(events, projects, incoming, atCut);
    const story = leadStory(valid, project);
    if (story) { segments.interrupt(now); mutter.interrupt(now); closeups.interrupt(); }
    const cue = story || valid.find(e =>
      nodes.has(e.project) && (e.type === "harvest" || e.type === "commit"));
    pending.push({ projects, events, environment, builders, operations, expires, observed, due: now + lead, target: cue?.project });
  }
  let displayed = [], nextReading = Infinity;
  function syncStation(n, p, events, observed) {
    fitBuilding(n, p.building);
    const reading = constructionPercent(p);
    n.building = reading != null && p.stage !== "Idea";
    const course = reading ?? 60;
    if (n.frame) n.frame.target = course;
    else if (course < 60 && (models.frame || models.frameHero)) {
      n.frame = constructionFrame(models, n.body, n.lit, n.role.model, course);
    }
    const showing = n.p && lastCard === n.p && card.style.display === "block";
    // On first sight establish a baseline. Repeated snapshots, an unrelated
    // expiry or moving a station to a different zone cannot restart a volley.
    if (p.waf?.blocked > 0 && p.waf_valid_until > (n.lastBlock ?? 0)) {
      if (n.p) world.defences[n.zone]?.block("waf-blocked");
      n.lastBlock = p.waf_valid_until;
    }
    if (p.cve || p.cve_pending) n.scanSeen = true;
    if (n.scanSeen && !p.cve && !p.cve_pending) p = {...p, cve_pending:true};
    const maintenance = p.cve?.open > 0;
    n.paint.material.color.setHex(maintenance ? 0x321303 : n.team);
    n.paint.material.emissive.setHex(maintenance ? (p.cve.critical ? 0xff4505 : 0xffab06) : 0);
    // Keep the illuminated strip inside the gap before the four landing pads.
    n.paint.scale.z = maintenance ? 2 : 1;
    // Let the event take the hoist from its current height. Snapshots with
    // no new event establish the position without replaying a ceremony.
    const ceremony = events.some(e => e.project === p.name && (e.type === "live" || e.type === "release-live"));
    n.flag.sync(confirmedLive(p), p, ceremony);
    n.p = p; n.decision = decisionReason(p);
    n.crew.sync(p, n.decision, events, observed);
    panel.update(p, n.crew);
    if (showing) { lastCard = null; updateCard(n); }
    n.site.sync(p, mt, n.decision);
    n.packager?.sync(p);
    n.link = linkColor(p.login);
    n.quotaLamp = supplyLamp(p);
  }
  function syncReadings(projects, events) {
    // Rebuild these views when an observation expires as well as on polls.
    if (pinned?.p && !inspectingTruck && !panel.crewView) highlight(pinned);
    bc.review(projectAt);
    // A later caption can replace the one that started this camera shot.
    // Check the shot's own reading on polls and expiry, never per frame.
    if (focusName) {
      const project = projectAt(focusName);
      if (!project || (focusSource && !focusSource.valid(project))) endFocus();
    }
    reviewContacts();
    officers.sync(nodes); damage.sync(nodes);
    skywatch.sync(projects, surroundings);
    bc.refreshHeadlines(projects, checksFor);
    tour.length = 0; worst = null;
    for (const gate of Object.values(world.defences)) if (gate) gate.servicing = false;
    nextReading = Infinity;
    for (const n of nodes.values()) {
      nextReading = Math.min(nextReading, n.crew.supply.quotaDeadline);
      tour.push(n);
      const gate = world.defences[n.zone];
      if (gate && n.p.cve?.open > 0) gate.servicing = true;
      if (!underAttack(n.p)) n.attackAt = 0;
      else if (!worst || (n.p.load || 0) > (worst.p.load || 0)) worst = n;
    }
    tour.sort((a, b) => (priority[b.p.busyness] || 0) - (priority[a.p.busyness] || 0));
    worksButton.hidden = !projects.some(p => p.release && nodes.get(p.name).packager?.group.visible);
    crewButton.hidden = !projects.some(p => nodes.get(p.name).workers.children.length);
    pendingOrders = projects.filter((p) => nodes.get(p.name).decision);
    orders.hidden = !pendingOrders.length;
    orders.textContent = "Needs you · " + pendingOrders.length;
    displayed = projects;
    minimap.sync();
    urgency = 0;
    for (const p of projects) {
      nextReading = Math.min(nextReading, readingDeadline(p));
      urgency = Math.max(urgency, { low: 0.42, critical: 0.78, empty: 0.15 }[p.pressure] || 0);
    }
    nextReading = Math.min(nextReading, harvesters.sync(projects, nodes, events));
    if (hauler) watch?.sync(hauler);
    panel.refreshTrip();
    const low = projects.filter((p) => stoppage(p) || p.pressure === "critical");
    warning.hidden = !low.length;
    warning.textContent = low.length === 1 ? low[0].name + (stoppage(low[0]) ? " · supply halted" : " · quota critical") :
      low.length + " supply alerts · view all";
    command.sync(projects, window.__shipopsPreview && !lead ? Infinity : freshUntil);
    warning.onclick = () => { if (low.length === 1) openPanel(nodes.get(low[0].name)); else command.show("Supply"); };
  }
  function expireReadings(at) {
    // Retire only the affected indicators. Do not replay a poll, extend
    // the 45-second heartbeat, or send the same order a second time.
    const projects = displayed.map(p => projectAtTime(p, at));
    const events = [];
    for (let i=0; i<projects.length; i++) {
      const p = projects[i], n = nodes.get(p.name);
      if (p !== displayed[i] || at >= n.crew.supply.quotaDeadline) syncStation(n, p, events);
    }
    if (!direct) panel.refreshProjects(projects);
    syncReadings(projects, events);
  }
  function present(projects, events, environment, builders, operations, expires) {
    freshUntil = expires;
    // The panel and buttons resume here, even when rendering is suspended.
    if (onHold) { onHold = false; bcLast = -Infinity; }
    const at = Date.now()/1000;
    const receivedProjects = projects;
    projects = projects.map(p => projectAtTime(p,at));
    events = expires <= performance.now() ? [] : newEvents(events);
    if (events.length) events = readingEvents(events, receivedProjects, projects, at).valid;
    armoury.sync(operations.golden_images, events, expires);
    supply.sync(events, environment, expires);
    ruins.sync(operations.retired, expires);
    barracks.sync(operations?.pools, expires, performance.now(), events);
    if (hovered?.platform || hovered?.kind === "site") { clearHover(); hovered = null; }
    workshops.sync(expires > performance.now() ? builders : [], events, expires);
    queues.sync(operations?.pools, expires);
    conveyors.sync(builders, operations?.pools, operations?.league?.start, expires);
    surroundings = environment;
    if (pinned?.kind) panel.openWorkshop(pinned);
    mt = 1;
    const outage = environment.health?.cluster === false || environment.health?.nas === false;
    env.setWeather({ tz: environment.tz || "UTC", kind: outage ? "storm" : "partly" });
    for (const p of projects) {
      mt = Math.max(mt, p.tokens || 0);
    }
    for (const p of projects) if (p.owner) toneOf[p.owner] = p.owner_tone;   // team colours follow the owner's tone (settings)
    const places = layout(projects);
    const seen = new Set();
    for (const [i, p] of projects.entries()) {
      seen.add(p.name);
      let n = nodes.get(p.name);
      const previous = n;
      if (!n || n.zone !== zoneFor(p)) {
        if (n) removeBase(n);
        n = build(p, previous);
        nodes.set(p.name, n);
        if (crewShot && crewShot.n === previous && n.crew === previous.crew) crewShot.n = n;
      }
      const lot = places.get(p.name);
      n.g.position.set(lot.x, ZONES[n.zone].top, lot.z);
      n.g.scale.setScalar(lot.scale);
      if (n.lot !== lot) {
        n.lot = lot;
        if (previous) moveFleet(previous, n);
      }
      const capacity = Math.max(p.vcpu || 0, (p.memory_gib || 0) / 2);
      n.size = capacity ? Math.min(.29, .22 + .02 * Math.log2(1 + capacity)) : .29;
      // Only project the older snapshot when something actually aged out.
      // The board, inspector and casters always see the current view.
      const raw = receivedProjects[i];
      syncStation(n, p, events, raw === p ? undefined : projectAtTime(raw, shown/1000));
    }
    for (const [k, n] of nodes) if (!seen.has(k)) {
      for (const u of units) if (u.n === n && hasBay(u)) {
        if (u.state === "unload") unpack(u);
        sendOff(u);
      }
      removeBase(n);
      nodes.delete(k);
    }
    if (!direct) panel.syncDesk(projects, events, environment, operations, expires);
    evening.sync(nodes);
    lighting.sync(nodes);
    assaults.sync(nodes, events, environment.health);
    blackout.sync(events, environment.health);
    syncReadings(projects, events);
    convoys.sync(nodes, events);
    for (const n of squads.sync(nodes)) recruit(n, "canvas");
    segments.sync(operations.recap, operations.league, environment.tz);
    frontline.sync(environment.ci_week, projects);
    const alerts = wire.sync(environment.security);
    if (alerts) bc.event({type: "security-alert", quiet: !!leadStory(events, projectAt), text: (alerts === 1 ? "A serious security alert." : alerts + " serious security alerts.") + " Intruder at the outer fence."});
    const leadEvent = leadStory(events, projectAt);
    if (leadEvent) { segments.interrupt(); mutter.interrupt(); closeups.interrupt(); }
    if (leadEvent) directCrew(leadEvent);
    for (const e of events) {
      const quiet = e !== leadEvent;
      if (e.type === "health-failed" || e.type === "health-restored") {
        const system = systems.get(e.system);
        if (system) bc.event({type: e.type, quiet, text: system + (e.type === "health-failed" ? " health check failed." : " health check restored.")});
        continue;
      }
      if (e.type === "golden-start" || e.type === "golden-ready" || e.type === "golden-failed") {
        bc.event({type: e.type, quiet, text: "Golden image · " + e.type.slice(7)});
        continue;
      }
      const p = nodes.get(e.project)?.p;
      if (!p || e.type === "harvest") continue;
      if (e.type === "needs" && !(p.needs_count > 0)) continue;
      if (e.type === "pr" && e.amount !== undefined && !(Number.isSafeInteger(e.amount) && e.amount > 0)) continue;
      if (e.type === "merge") recruit(nodes.get(e.project), "crates");
      if (e.type === "deploy") recruit(nodes.get(e.project), "apc");
      if (e.type === "commit") {
        if (Number.isSafeInteger(e.amount) && e.amount > 0) emit("commit", p);
      } else if (Object.hasOwn(news, e.type) || (e.type === "stage" && p.stage)) {
        // Contact and the crew have their own shots. Do not queue a second
        // ten-second camera hold behind them after the reading disappears.
        const focus = e.type !== "attack" && e.type !== "repelled" && !crewShot &&
          e.type !== "local-unavailable" && e.type !== "local-restored";
        emit(e.type, p, { quiet, focus, what: news[e.type] || p.stage, stage: p.stage });
      }
    }
  }

  const scratch = new THREE.Vector3(), shot = new THREE.Vector3();
  // A hard cap bounds smoke draw calls and prevents material churn on a busy TV.
  for (let i = 0; i < (direct && !film ? 44 : 88); i++) {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({map:realism.smoke || puffTex, transparent:true, depthWrite:false}));
    s.visible = false;
    scene.add(s);
    fx.push({s, life:0, rise:0});
  }
  let nextPuff = 0;
  function puff(at, color, size, rise = 1.2) {
    const f = fx[nextPuff], s = f.s;
    nextPuff = (nextPuff + 1) % fx.length;
    s.visible = true;
    s.material.color.setHex(color); s.material.opacity = .7;
    s.position.copy(at); s.scale.setScalar(size); s.material.rotation = Math.sin(nextPuff * 2.4) * .7;
    f.life = 1; f.rise = rise;
  }
  const raiders = [];
  let nextMagpie = true;
  // Through the gate and in position: the only time a machine talks.
  const lift = new THREE.Vector3();
  const inPosition = R => !!R.arrived && !R.withdrawing && !R.dying && !R.hit;
  function underAttack(p) { return p.busyness === "overloaded" && !baseOffline(p); }
  // Four measured causes bring machines to a base. Overload is an assault
  // for as long as it lasts. A failed check brings one short raid on the
  // gate. Tokens running low or out bring one on the token lift, which is
  // where the Bisons deliver. A newly lost login brings one scout, which the
  // guards see off at the gate (scouts.js).
  // The defenders hold their fire until a machine is in position. It then
  // lasts long enough to shoot back and finish a sentence.
  const ARMOUR_HP = 18;
  const SABOTEURS = 2, RANK = { login: 1, tokens: 2, ci: 3, load: 4, grid: 5 };
  const tokensShort = p => p.provider !== "local" && (p.rate_limited === true || p.pressure === "critical" || p.pressure === "empty");
  function contactCause(n) {
    if (assaults.besieged(n)) return "grid";
    if (underAttack(n.p)) return "load";
    if (n.raid > 0) return "ci";
    if (n.heist > 0) return "tokens";
    return n.scout > 0 ? "login" : null;
  }
  function stillCurrent(why, p) {
    if (why === "load") return underAttack(p);
    if (why === "grid") return !baseOffline(p) && assaults.down(zoneFor(p));
    return !baseOffline(p) && (why === "ci" ? p.ci === "failing" : why === "tokens" ? tokensShort(p) : loginCut(p));
  }
  // Each gate admits one machine at a time. The most serious cause in the
  // zone goes first, and a scout gives up its place to a raid or an assault.
  function outranked(why, zone) {
    for (const n of nodes.values()) if (n.zone === zone && RANK[contactCause(n)] > RANK[why]) return true;
    return false;
  }
  // Report the front line to the machines' own ground.
  function briefTerritory() {
    let threats = 0, failing = false, rate = 0;
    for (const n of nodes.values()) {
      if (contactCause(n)) threats++;
      if (stillCurrent("ci", n.p)) failing = true;
      if (n.p.tokens_per_minute > 0) rate += n.p.tokens_per_minute;
    }
    territory.sync({ threats, failing, rate });
    swarm.sync(rate);
    front.sync(threats);
  }
  function withdraw(r) {
    r.withdrawing = true;
    r.hold = r.lag || 0;
    r.mover.v = 0;
    r.mover.maxSpeed = 2.6;
    r.exit.splice(0, r.path.length);
    if (r.rise || r.march) {
      r.sink = r.rise || r.dig || 0;
      r.rise = 0;
      r.exit.length = 0;
    }
    r.c.play("retreat", { speed: 1.8 });
  }
  // A scout is nobody's business until it has been seen at the gate.
  const spotted = R => R.why === "login" && !!R.arrived && !R.dying && !R.withdrawing;
  function scoutSeen(n) {
    for (let i = 0; i < raiders.length; i++) if (raiders[i].n === n && spotted(raiders[i])) return true;
    return false;
  }
  function reviewContacts() {
    assaults.review(nodes);
    scouts.review(nodes);
    for (const n of nodes.values()) {
      if (n.raid && !stillCurrent("ci", n.p)) n.raid = 0;
      if (n.heist && !stillCurrent("tokens", n.p)) n.heist = 0;
    }
    // Withdraw on the displayed reading, before a defender can fire
    // or a partially emerged machine can finish climbing onto the road.
    for (const r of raiders) {
      if (r.withdrawing || r.dying || r.limp?.length || (nodes.get(r.n.p.name) === r.n &&
          stillCurrent(r.why, r.n.p) && !(r.why === "login" && outranked("login", r.n.zone)))) continue;
      withdraw(r);
    }
    if (slowContact && !currentReadingEvent(slowContact, projectAt(slowContact.project))) endContactShot();
    if (holdNode && (!holdNode.p.busyness || baseOffline(holdNode.p))) holdNode = null;
    briefTerritory();
  }
  // The four final approaches are independent one-lane ramps. A fallen or
  // retreating chassis still occupies its approach until it leaves the scene.
  function approachClear(zone) {
    for (let i = 0; i < raiders.length; i++) if (raiders[i].n.zone === zone) return false;
    return !assaults.blocks(zone);
  }
  const groundFor = (march, p) => march ? marchHeight(p.x, p.z, world.heightAt(p.x, p.z)) : world.heightAt(p.x, p.z);
  // The Foundry sends machines out one behind the other.
  function foundryClear() {
    for (const R of raiders) if (R.march && Math.hypot(R.r.position.x-MARCH[0][0], R.r.position.z-MARCH[0][1]) < 5) return false;
    return !assaults.leaving();
  }
  const fxs = createFX(scene, puff, lowQ);
  queues.fx = { puff, explode(at, size) { fxs.explode(at.clone(), size); spatial("explosion", at.clone()); } };
  fxs.onExplode = (at, size) => { if (closeups?.active) { const near = Math.hypot(at.x - eye.target.x, at.z - eye.target.z); if (near < 9) closeups.jolt(size * (1 - near / 9)); }
    const d = Math.hypot(at.x - target.x, at.z - target.z); if (d < 14) shake = Math.min(0.9, shake + size * 0.35 * (1 - d / 14)); };
  // Outages, a caught infiltrator, low tokens and expiring logins (assaults.js).
  const assaults = createAssaults(scene, { models, mixers, zones: ZONES, world, fxs, puff, low: lowQ, groundFor, foundryClear,
    clear: zone => approachClear(zone) && !gateBusy(zone), onSneak: at => { if (attract) actionCam(at); } });
  const scouts = createScouts(scene, { low: lowQ });
  const blackout = createOutage(scene, { models, zones: ZONES, world, assaults, raiders, fxs, puff, label: textSprite, low: lowQ || direct, crew: () => damage.figures });
  function gateBusy(zone) {
    const gate = world.gates[zone], near = m => Math.hypot(m.position.x - gate.x, m.position.z - gate.z) < 7;
    for (const u of units) if (u.state !== "rally" && near(u.m)) return true;
    for (const [, h] of harvesters._fleet()) if (h.m?.g.visible && near(h.m.g)) return true;
    return false;
  }
  const hitFoe = (R, dmg) => { if (!R || R.dying) return; R.hp -= dmg; if (R.hp <= 0) R.hit = true; };
  const frontline = createFrontline(scene, models, { terrain: world.terrainAt, wrecks: world.front, tracer: fxs.tracer, puff, low: lowQ });
  const swarm = createSwarm(scene, models.frontline, TERRITORY);
  const skywatch = createSkywatch(scene, models.recon, world.terrainAt);
  const wire = createWire(scene, models, { terrain: world.terrainAt, tracer: fxs.tracer, puff, low: lowQ });
  let surroundings = {};
  let deployT = 0;
  const targets = [];
  function engaged() {
    targets.length = 0;
    for (const R of raiders) if (R.arrived && !R.rise && !R.dying && !R.withdrawing) targets.push(R);
    return targets;
  }
  function guardShot(f, foe) {
    const from = f.at.clone(), to = foe.r.position.clone();
    from.y += .3; to.y += .45;
    fxs.tracer(from, to);
    if (Math.random() < .2) hitFoe(foe, 1);
  }
  const downRay = new THREE.Raycaster(); downRay.camera = cam;
  const groundAt = (x, z) => { downRay.set(new THREE.Vector3(x, 40, z), new THREE.Vector3(0, -1, 0)); const hit = downRay.intersectObjects(scene.children, true).find((h) => h.object.isMesh && !h.object.isSprite); return hit ? hit.point.y : 0; };
  const life = createLife(scene, { groundAt, sound, models });
  const traffic = direct ? batchTraffic(scene, life.cars) : null;
  const convoys = createConvoys(scene, world, ZONES, models, p => TEAM[p.owner] || TONE.blue);
  const harvesters = createHarvesters(scene, world, { models, crossing: life.crossing, getZoom: () => eye.zoom });
  const minimap = createMinimap(el, {world, frontline, wire, zones:ZONES, nodes, bays:harvesters.bays, eye,
    select: direct ? null : hit => {
      if (feedExpired()) return;
      if (hit.bay) followBison(hit);
      else openPanel(hit);
    },
  });
  let shake = 0;
  const remove = (i) => { const u = units[i]; if (u.service) life.guests.splice(life.guests.indexOf(u) >>> 0, 1); scene.remove(u.m); if (u.c) mixers.delete(u.c.mixer); units.splice(i, 1); };
  let bridgeClear = false;
  const units = [];      // {m, n, kind, state: 'rally'|'march'|'home'|'exit', path, life}
  // keep a point inside a base's walls (pad = distance from the wall)
  const inside = (zoneKey, v, pad = 1.0) => { const q = ZONES[zoneKey]; if (!q) return v;
    v.x = Math.max(q.x - q.w / 2 + pad, Math.min(q.x + q.w / 2 - pad, v.x)); v.z = Math.max(q.z - q.d / 2 + pad, Math.min(q.z + q.d / 2 - pad, v.z)); return v; };
  // Fill each row from the far end so the next arrival can turn off the gate lane.
  const sideOf = n => Math.sign(n.lot.x - world.gates[n.zone].x);
  const baysOf = n => bayPlan(n.lot, plots[n.zone].lots, world.gates[n.zone].x);
  const rallyOf = (n, i) => n.g.localToWorld(bayAt(baysOf(n), i, sideOf(n)));
  const parkedScale = (n, rig) => rig ? vehicleScale(n.lot) : n.lot.scale * .72;
  const roadHeightAt = (x, z) => world.heightAt(x, z, true);
  // Flatbeds and deploying trucks keep their reservations for the round trip.
  const hasBay = u => u.state === "rally" || u.state === "home" || (u.state === "unload" && !!u.cargo);
  function freeSlot(n) {
    let slot = 0;
    while (units.some(u => u.n === n && u.slot === slot &&
      (hasBay(u) || u.state === "muster" || u.state === "quay" || u.section))) slot++;
    return slot;
  }
  function spawn(n, kind, { cargo, recruit } = {}) {
    const slot = freeSlot(n), { count } = baysOf(n);
    if (slot >= count) {
      // Only a real pickup can displace a parked truck. Empty the
      // gate-end bay and retry once the departing carrier is clear.
      if (cargo === "flat") {
        const parked = units.find(u => u.n === n && u.state === "rally" && u.slot === count - 1);
        if (parked) sendOff(parked);
      }
      return null;
    }
    if (kind !== "soldier" && Math.random() < 0.35) sound.ack(kind === "tank" && Math.random() < 0.3);
    const team = TEAM[n.p.owner] || TEAM.personal;
    const c = kind === "soldier" ? character(models, "soldier", team) : null;
    const rig = kind === "tank" ? makeTankRig(team, { models }) : kind === "apc" ? makeApcRig(team, { models }) : kind === "truck" ? makeTruckRig(team, { models, cargo: cargo || (units.length % 2 ? "crates" : "canvas"), color: units.length % 3 === 2 ? PAINT.sandD : PAINT.olive }) : null;
    const m = c ? c.root : rig ? rig.root : makeSoldier(team);
    if (c) mixers.add(c.mixer);
    m.position.copy(rallyOf(n, slot));
    m.rotation.y = -sideOf(n) * Math.PI / 2;
    m.scale.setScalar(parkedScale(n, rig));
    scene.add(m);
    const mover = new Mover(m, kind === "soldier" ? { maxSpeed: 1.8, accel: 5, turn: 7, brake: 0.4 } : kind === "tank" ? { maxSpeed: 1.6, accel: 1.2, turn: 1.4, brake: 1.6 } : { maxSpeed: 2.6, accel: 1.8, turn: 2, brake: 1.4 });
    const u = { m, n, kind, c, rig, mover, slot, junctions: 0, bridgeTicket: 0, admitted: false, state: "rally", goal: rallyOf(n, slot), path: null, life: 1, badge: null, shotT: 2 + Math.random() * 4 }; units.push(u);
    if (!recruit && Math.random() < 0.5) puff(m.position.clone().add(new THREE.Vector3(0, 0.5, 0)), 0xd8d0c0, 0.5, 0.4);
    return u;
  }
  // Everyone on the bridge uses its centreline. Give a staggered column
  // one turn per leg. A later pickup can join a harbour convoy only if
  // nobody else is waiting behind it. Loaded flatbeds return individually.
  let lastTicket = 0;
  // Reinforcements join from beside the main road, so they queue for it too.
  const needsRoad = u => u.junctions & (u.recruit || u.service ? ROAD_MASK : BRIDGE_MASK);
  const roadBusy = u => units.some(o => o !== u && o.admitted && o.junctions & u.junctions);
  function bridgeTicket(u) {
    if (!needsRoad(u)) return 0;
    if (u.bridgeTicket) return u.bridgeTicket;
    if (u.convoy != null) {
      for (let i = 0; i < units.length; i++) {
        const other = units[i];
        if (!other.bridgeTicket || other.convoy !== u.convoy || other.state !== u.state) continue;
        if (u.state !== "quay" || other.bridgeTicket === lastTicket) return other.bridgeTicket;
      }
    }
    return ++lastTicket;
  }
  // Derive the queue from live routes so retiring or rerouting a truck
  // cannot leave a stale request. Snapshot once before moving any units.
  function nextCrossing() {
    let next = Infinity;
    for (let i = 0; i < units.length; i++) {
      const ticket = units[i].bridgeTicket;
      if (ticket && ticket < next) next = ticket;
    }
    return next;
  }
  // Keep the reservation through a mid-road reroute. A new trip starts
  // from a parked vehicle and waits there if a Bison needs the same road.
  function drive(u, path) {
    u.path = path;
    u.junctions = roadMask(path, u.localTrip ? u.n.zone : null);
    u.bridgeTicket = bridgeTicket(u);
    u.firstWaypoint = u.admitted ? null : path[0];
  }
  function convoyHeld(u, gap) {
    for (let i = 0; i < units.length; i++) {
      const other = units[i];
      if (other.convoy !== u.convoy) continue;
      // A short local lane is single file. Empty the row nearest first
      // and reverse the order on the return, filling the deepest bay first.
      if (u.localTrip) {
        if (other.state === u.state && other.order < u.order) return true;
        continue;
      }
      if (other.order >= u.order) continue;
      if (other.state === u.state &&
          other.m.position.distanceToSquared(u.m.position) < gap * gap) return true;
    }
    return false;
  }
  // A new destination cannot shortcut the one-way loop around the stacks.
  // Keep just the untraversed part, even after a second move or retirement.
  function onward(u, to) {
    const end = u.quayExit ? u.path.indexOf(u.quayExit) : -1;
    if (end < 0) return world.route(u.m.position, to);
    return u.path.slice(0, end + 1).concat(world.route(u.quayExit, to));
  }
  // Access an outer lot via the aisle behind both parking rows. Turning
  // directly from the gate into that row would drive through the inner lot.
  function bayApproach(n, bay) {
    const gate = world.gates[n.zone].x, side = sideOf(n);
    const turn = bay.clone().setX(gate);
    const {x,z,scale} = n.lot;
    const outer = plots[n.zone].lots.some(lot => lot.z === z &&
      side * (lot.x - gate) > 0 && side * (x - lot.x) > 0);
    if (!outer) return [turn];
    const aisle = z + baysOf(n).aisle * scale;
    const edge = x - side * LOT.width * scale / 2;
    turn.z = aisle;
    return [turn, turn.clone().setX(edge), bay.clone().setX(edge)];
  }
  function rowExit(u) {
    if (u.departure) return u.path.slice(0, u.path.indexOf(u.departure) + 1);
    if (u.state === "rally") return bayApproach(u.n, u.m.position).reverse();
    if (u.state === "home") {
      // Backtrack only the turns already made on the old apron.
      const passed = u.approach.length + 1 - u.path.length;
      if (passed > 0) return u.approach.slice(0, passed).reverse();
    }
    return null;
  }
  function leaveRow(u, turns) {
    u.departure = turns.at(-1);
    u.path.unshift(...turns);
    // Beside another row there is no room to turn round. A truck that stands
    // nose in backs out of its bay and turns at the end of the row.
    const p = u.m.position, yaw = u.m.rotation.y, dx = turns[0].x - p.x, dz = turns[0].z - p.z;
    u.backing = baysOf(u.n).turn && dx * Math.sin(yaw) + dz * Math.cos(yaw) < -.9 * Math.hypot(dx, dz) ? turns[0] : null;
  }
  function sendOff(u) {
    const east = u.m.position.x > 4.5;
    const departure = rowExit(u);
    if (u.recruit) { squads.dismiss(u); u.recruit = false; }
    u.section = null;
    u.localTrip = false;
    u.state = "exit";
    drive(u, onward(u, new THREE.Vector3(east ? 95 : -95, 0, east ? -2 : 3)));
    if (departure) leaveRow(u, departure);
  }
  // Return to the reserved bay, or leave the map if home is gone.
  function sendHome(u) {
    if (nodes.get(u.n.p.name) !== u.n) return sendOff(u);
    if (u.localTrip) fillRow(u);   // the others choose at the gate
    routeHome(u);
  }
  // Bays fill from the far end. Whoever reaches the gate first takes the deepest
  // free one and leaves its own to a truck still on the road, so nobody has to
  // drive through a parked truck.
  function fillRow(u) {
    for (let slot = 0; slot < u.slot; slot++) {
      const holder = units.find(o => o !== u && o.n === u.n && o.slot === slot && o.state !== "exit");
      if (holder && hasBay(holder) && (holder.state !== "home" || holder.placed)) continue;
      if (holder) {
        holder.slot = u.slot;
        if (holder.state === "home") retarget(holder);
      }
      u.slot = slot;
      return;
    }
  }
  // Same gate. Keep every remaining bridge, ramp and gate waypoint.
  function retarget(u) {
    u.goal.copy(rallyOf(u.n, u.slot));
    if (u.state !== "home") return;
    const turns = bayApproach(u.n, u.goal);
    u.path.splice(-1 - u.approach.length, u.approach.length, ...turns);
    u.approach = turns;
  }
  function routeHome(u) {
    u.state = "home";
    drive(u, onward(u, rallyOf(u.n, u.slot)));
    u.goal = u.path.at(-1);
    u.approach = bayApproach(u.n, u.goal);
    u.path.splice(-1, 0, ...u.approach);
    u.placed = u.localTrip;   // a shuttle never left the base
  }
  function moveFleet(previous, n) {
    for (const u of units) {
      if (u.n !== previous || u.state === "exit") continue;
      if (!hasBay(u)) { u.n = n; continue; }
      if (u.state === "unload") unpack(u);
      // A truck already past the turn must leave by its old row before
      // taking the gate lane to the new row or another compound.
      const departure = rowExit(u);
      u.n = n;
      if (u.slot >= baysOf(n).count) {   // fewer bays on the new lot
        sendOff(u);
        continue;
      }
      if (previous !== n || (departure && u.state === "home")) {
        routeHome(u);
        if (departure) leaveRow(u, departure);
      } else {
        retarget(u);
      }
    }
  }
  // the harbour (harbour.js): a ship brings each new image; a truck from the project's base fetches it from the quay.
  // Trucks are ordinary units: state "quay" = driving to / waiting in the harbour queue (the harbour sets the spot).
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let harbourT = 0;
  const harbour = createHarbour(scene, world, { models, sound, calm, team: (p) => TEAM[p.owner] || TEAM.personal, alive: (u) => units.includes(u),
    truck: (job) => {
      const n = nodes.get(job.name) || job.n;
      // Keep the row clear until the departing vehicle has reached the
      // gate lane. A returning carrier has priority over another launch.
      for (const other of units) {
        if (other.n !== n) continue;
        if (other.state === "home" || other.departure || other.recruit) return null;
        if ((other.state === "exit" || other.state === "quay") &&
            other.m.position.distanceToSquared(other.goal) < 6.25) return null;
      }
      if (shuttling(n)) return null;
      const u = spawn(n, "truck", { cargo: "flat" });
      if (!u) return null;
      Object.assign(u, { state: "quay", job, convoy: "harbour", order: job.id });
      if (job.out) u.freight = true;
      drive(u, world.route(u.m.position, harbour.entry));
      leaveRow(u, bayApproach(n, u.goal).reverse());
      return u;
    },
    loaded: (job, u) => {
      u.cargo = job.container;
      u.convoy = null;
      u.path = harbour.exit();
      u.quayExit = u.path.at(-1);
      if (nodes.get(job.name) !== u.n) sendOff(u);
      else sendHome(u);
    },
    // An export truck goes home empty by the same loop. It keeps its road size until it parks.
    emptied: (job, u) => {
      u.freight = true;
      u.convoy = u.job = null;
      u.path = harbour.exit();
      u.quayExit = u.path.at(-1);
      if (nodes.get(job.name) !== u.n) sendOff(u);
      else sendHome(u);
    },
    lifting: () => { harbourT = 8; },
    sailed: (job) => { harbourT = 8; if (window.__shipopsPreview && job.tag === "rehearsal") return; bc.event({ type: "sailed", project: job.name, owner: job.p.owner, p: job.p, focus: false, text: `${job.name} · export ship sails` }); },
    docked: (job) => { if (window.__shipopsPreview && job.tag === "rehearsal") return; harbourT = 8; bc.event({ type: "harbour", project: job.name, owner: job.p.owner, p: job.p, tag: job.tag, focus: false, text: `${job.name} · image arrives at the harbour` }); } });
  // The truck is already in its reserved space when the container comes off.
  function unpack(u) {
    puff(u.cargo.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, .4, 0)), 0xd8d0c0, .9, .4);
    u.cargo.removeFromParent();
    u.cargo = u.job = u.approach = null;
    u.state = "rally";
  }
  // Deployments share the gate lane and unloading apron. Stage the next
  // order only after the returning trucks have cleared their parking row.
  // Image traffic still gets its own turn between the two road legs.
  const deployments = [];
  let convoyN = 0, deployed = null;
  function dispatchDeployment() {
    for (let i = 0; i < deployments.length;) {
      const n = deployments[i];
      // Reinforcements on their way in still need the parking row.
      if (nodes.get(n.p.name) === n && reinforcing(n)) { i++; continue; }
      const known = nodes.get(n.p.name) === n;
      if (known && n.zone === (n.p.runs_on === "edge" ? "edge" : "core") && laneBusy(n.zone)) { i++; continue; }
      deployments.splice(i, 1);
      if (!known) continue;
      deployed = convoyN;
      attackMove(n);
      return;
    }
    deployed = null;
  }
  function deploy(n) {
    deployments.push(n);
    if (deployed === null) dispatchDeployment();
  }
  function attackMove(n) {
    const destKey = n.p.runs_on === "edge" ? "edge" : "core", dest = ZONES[destKey];
    // One section fits on the unloading lane. Reuse parked carriers
    // before adding trucks, keeping other image traffic in its own bays.
    const column = units.filter(u => u.n === n && u.state === "rally");
    while (column.length < 3) {
      const truck = spawn(n, "truck");
      if (!truck) break;
      column.push(truck);
    }
    // Leave from the gate end first. All departures, even local ones,
    // must follow the parking row and service aisle to the gate lane.
    const room = 2.4 * parkedScale(n, true);   // for a full turn on the spot
    column.sort((a,b) => b.slot - a.slot);
    if (column.length > 3) column.length = 3;
    const local = n.zone === destKey;
    const gate = world.gates[destKey];
    let direction;
    column.forEach((u, i) => {
      const turns = bayApproach(n, u.m.position).reverse();
      // Local shuttles reverse down the longer half of the centre lane.
      // Visiting trucks fill the outside stops first so the last arrival
      // has a clear exit down the middle, away from the harbour turn.
      if (!i) direction = local && turns.at(-1).z < dest.z ? 1 : -1;
      // The opposite side of the gate lane leaves the centreline free
      // for flatbeds even while local carriers are stationary.
      const lateral = local ? -sideOf(n) * 1.15 : (i === 0 ? -.90 : i === 1 ? .90 : 0);
      const along = dest.d/2 - 2 - (local ? i * Math.max(1.35 * n.lot.scale, room) : i === 2 ? Math.max(1.25, room) : 0);
      const to = new THREE.Vector3(gate.x + lateral, dest.top, dest.z + direction * along);
      u.state = "march"; u.delay = i * 1.6; u.convoy = convoyN; u.order = i;
      u.section = column; u.localTrip = local;
      drive(u, world.route(u.m.position, to));
      leaveRow(u, turns);
    });
    convoyN++;
  }
  // Local shuttles unload across the lane from their own plot and back up to
  // return. Trucks of the plots on that side wait for them, and they for those.
  const shuttling = n => units.some(o => o.localTrip && o.n.zone === n.zone &&
    (o.state === "home" || (o.state === "march" || o.state === "unload") && o.n !== n && sideOf(o.n) !== sideOf(n)));
  function laneBusy(zone, section) {
    const gate = world.gates[zone], q = ZONES[zone];
    return units.some(o => (!section || o.section !== section) && o.state !== "rally" && o.state !== "unload" && o.state !== "muster" &&
      (o.departure && o.n.zone === zone ||
        Math.abs(o.m.position.x - gate.x) < 2.4 && Math.abs(o.m.position.z - q.z) < q.d / 2 + 2));
  }
  // Nobody turns into an arriving truck. Send the tail back first,
  // into the deepest reserved space, once the entire lane has unloaded.
  function returnSection(section) {
    for (const u of section) {
      if (u.section === section && (u.state !== "unload" || u.wait > 0)) return;
    }
    for (const other of units) {
      if (other.n === section[0].n && other.state === "quay" &&
          (other.departure || other.path[0] === other.firstWaypoint)) return;
    }
    if (section[0].localTrip && laneBusy(section[0].n.zone, section)) return;
    for (const u of section.sort((a,b) => a.slot - b.slot)) {
      if (u.section !== section) continue;
      sendHome(u);
      u.order = u.slot;
    }
  }
  // New soldiers and vehicles come up the barracks lift, one party at a time.
  // The truck uses the same road turns and parking rows as every other one.
  const squads = createSquads(scene, models.soldier, { low: lowQ, gates: world.gates, colour: p => TEAM[p.owner] || TEAM.personal });
  const ramp = models.barracks && models.motorLift && squads.ready
    ? motorLift(scene, world, new THREE.Vector3(MUSTER.x, 0, MUSTER.z), models.motorLift) : null;
  // The commander's table and lasting damage. Both follow readings only.
  const doors = createDoorways(scene, models), officers = createOfficers(scene, models, { low: lowQ, doors });
  const damage = createDamage(scene, models, { low: lowQ, doors, puff, explode: fxs.explode, gates: world.defences,
    contact: (n, inside) => raiders.some(R => R.n === n && R.why !== "login" && (!inside || R.arrived)) });
  // Off duty people by the fire, and the crews that clear wrecks (evening.js, salvage.js).
  const evening = createEvening(scene, models, { zones: ZONES, low: lowQ, puff, clock: () => env.phase.now, alert: disturbed, engineers: () => damage.figures, officers: () => officers.figures });
  const recovery = createSalvage(scene, models, { zones: ZONES, world, low: lowQ, puff, raiders, mixers, queues, crew: () => damage.figures,
    contact: zone => { for (const R of raiders) if (R.n.zone === zone) return true; for (const n of nodes.values()) if (n.zone === zone && contactCause(n)) return true; return false; },
    more: zone => assaults.left[zone] > 0,
    // Is this rectangle clear of every plot and bay, and of the rows that lead there?
    open(zone, p, w, d, rows) {
      const hit = (x0, x1, z0, z1) => p.x + w > x0 && p.x - w < x1 && p.z + d > z0 && p.z - d < z1;
      for (const n of nodes.values()) {
        if (n.zone !== zone || !n.lot) continue;
        const { x, z, scale } = n.lot, a = LOT.width * scale / 2, b = LOT.depth * scale / 2;
        if (hit(x - a, x + a, z - b, z + b)) return false;
        for (let i = 0; i < baysOf(n).count; i++) {
          const bay = rallyOf(n, i), turns = rows ? bayApproach(n, bay) : [];
          for (let j = 0; j <= turns.length; j++) {
            const from = turns[j] || bay, to = turns[j + 1] || bay;
            if (hit(Math.min(from.x, to.x) - .3, Math.max(from.x, to.x) + .3, Math.min(from.z, to.z) - .25, Math.max(from.z, to.z) + .25)) return false;
          }
        }
      }
      return true;
    },
    danger: zone => assaults.down(zone) || (blackout.grids.get(zone)?.state ?? "on") !== "on" });
  function disturbed() {
    if (raiders.length || assaults.count) return true;
    for (const n of nodes.values()) if (contactCause(n)) return true;
    for (const zone in ZONES) if (assaults.down(zone)) return true;
    for (const g of blackout.grids.values()) if (g.state !== "on") return true;
    return false;
  }
  // The recovery truck comes up the barracks lift like every other vehicle.
  function sendRecovery() {
    const call = recovery.next();
    if (!call || deployments.length || deployed !== null || gateBusy(call.zone) || units.some(u => u.n.zone === call.zone && u.state !== "rally")) return;
    const rig = recoveryRig(models), m = rig.root;
    m.scale.setScalar(ROAD_SCALE);
    m.position.set(ramp.home.x, ramp.home.y - 1.3, ramp.home.z + .5);
    scene.add(m);
    const u = { m, n: call.n, kind: "truck", c: null, rig, mover: new Mover(m, { maxSpeed: 2.4, accel: 1.6, turn: 2, brake: 1.4 }), slot: -1, service: true,
      junctions: 0, bridgeTicket: 0, admitted: false, state: "muster", goal: m.position.clone(), path: null, life: 1, badge: null, shotT: 0 };
    units.push(u);
    recovery.hire(call, u);
    party = { u, t: 0 };
    ramp.moving(true);
  }
  function startRecovery(u) {
    const { path, backing, lift } = recovery.route(u);
    u.state = "march";
    drive(u, path);
    u.junctions |= lift;
    u.backing = backing;
    u.firstWaypoint = null;
  }
  function behindPatrol(p, x) {
    for (const c of life.cars) {
      const q = c.g.position, ahead = (q.x - p.x) * Math.sign(x - p.x);
      if (c.g.visible && ahead > 0 && ahead < 1.9 && Math.abs(q.z - p.z) < .4) return true;
    }
    return false;
  }
  function endRecovery(u, via) {
    const held = via ? 0 : u.junctions;   // on the road it keeps what it has
    if (via) u.admitted = false;
    u.backing = null;
    sendOff(u);
    // Past the last junction it keeps to its own lane, in line with the patrols.
    const east = u.path.at(-1).x > 0, open = p => east ? p.x > MUSTER.x + 2.5 : p.x < TRACK_JUNCTION_X - 1;
    const at = u.path.findIndex(open), start = u.path[at].clone().setX(east ? Math.max(MUSTER.x, u.m.position.x) + 3 : Math.min(TRACK_JUNCTION_X, u.m.position.x) - 3);
    u.path.splice(at, 0, start);
    for (const p of u.path.slice(at)) p.z += east ? -.45 : .45;      // they drive on the left
    // The patrols wait until it is there.
    // It is in its lane before the forward junctions, so those stay open.
    u.junctions = (roadMask(u.path.slice(0, at)) | BRIDGE_MASK | held) & ~roadMask(u.path.slice(at).map(p => ({ x: p.x, z: -2 })));
    u.bridgeTicket = bridgeTicket(u);
    life.guests.push(u);
    if (via) u.path.unshift(via);
  }
  const intake = [];
  let party = null, shut = 1;
  const reinforcing = n => units.some(u => u.n === n && u.recruit);
  function recruit(n, kind) {
    if (!ramp || intake.length >= 8 || intake.some(o => o.name === n.p.name && o.kind === kind)) return;
    // A transport already ordered or on the lift brings the soldiers along.
    if (kind === "canvas" && (intake.some(o => o.name === n.p.name) || reinforcing(n))) return;
    const waiting = intake.find(o => o.name === n.p.name && o.kind === "canvas");
    if (waiting) waiting.kind = kind;
    else intake.push({ name: n.p.name, kind });
  }
  function nextParty() {
    for (let i = 0; i < intake.length; i++) {
      const { name, kind } = intake[i], n = nodes.get(name);
      if (!n) { intake.splice(i--, 1); continue; }
      if (deployments.includes(n) || units.some(u => u.n === n && (u.state !== "rally" || u.section))) continue;
      // Stay in the front row, where the soldiers can step out by the hall.
      if (freeSlot(n) >= baysOf(n).front) {
        sendOff(units.filter(u => u.n === n).sort((a, b) => b.slot - a.slot)[0]);
        continue;
      }
      intake.splice(i, 1);
      const u = spawn(n, kind === "apc" ? "apc" : "truck", { cargo: kind, recruit: true });
      if (!u) return;
      const half = u.rig.length * ROAD_SCALE / 2;
      u.recruit = true;
      u.state = "muster";
      u.m.scale.setScalar(ROAD_SCALE);
      u.m.position.set(ramp.home.x, ramp.home.y - 1.3, ramp.home.z + .5);
      u.m.rotation.y = 0;
      party = { u, t: 0, tail: ramp.home.z + .5 - half, boarding: false };
      squads.muster(u, ramp.home, party.tail);
      squads.raise(u, ramp.home.y - 1.3);
      ramp.moving(true);
      if (attract) actionCam(ramp.home);
      return;
    }
  }
  function muster(dt) {
    if (!ramp) return;
    if (!party) {
      shut = Math.min(1, shut + dt);
      if (shut === 1) nextParty();
      if (shut === 1 && !party) sendRecovery();
    } else {
      const { u } = party, top = ramp.home.y + .036;
      party.t += dt;
      if (u.state === "muster") {
        shut = party.t < 3 ? Math.max(0, 1 - party.t) : Math.min(1, party.t - 3);
        const y = top - 1.3 * (1 - THREE.MathUtils.smoothstep(party.t, 1, 3));
        u.m.position.y = y;
        if (u.service) { if (party.t > 4) startRecovery(u); }
        else if (party.t < 3) squads.raise(u, y);
        else if (party.t >= 4 && !party.boarding) { squads.raise(u, top); squads.board(u, party.tail); party.boarding = true; }
        else if (party.boarding && squads.boarded(u)) {
          sendHome(u);
          u.firstWaypoint = null;   // already at road size
        }
      } else if (!units.includes(u) || u.m.position.distanceToSquared(ramp.home) > 4) {
        ramp.moving(false);
        party = null;
      }
    }
    ramp.shutter.scale.z = Math.max(.001, shut);
  }
  function ciPass(n) { units.filter((x) => x.n === n && x.state === "rally" && !x.badge).slice(-2).forEach((u) => {
    u.badge = new THREE.Mesh(new THREE.OctahedronGeometry(0.1), new THREE.MeshStandardMaterial({ color: 0x0a3, emissive: 0x7fe35c, emissiveIntensity: 2 }));
    u.badge.name = "CI badge"; u.badge.position.y = 1.05; u.m.add(u.badge); }); }
  function react(type, p, extra = {}) {
    const n = p && nodes.get(p.name); if (!n) return;
    if (type === "image" && !harbour.arrive(n, p, extra.tag) && !reinforcing(n)) spawn(n, "truck");
    if (type === "export") harbour.send(n, p, extra.tag);   // a full harbour sends nothing
    const gate = world.defences[n.zone];
    if (type === "ci-pass") {
      gate?.clear(p.name);
      ciPass(n);
    }
    if (type === "ci-fail" && gate) {
      gate.fail(p.name);
      fxs.flare(gate.fault, 0xff341a);
      if (attract) actionCam(gate.fault);
    }
    if (type === "ci-fail" && stillCurrent("ci", n.p)) { n.raid = SABOTEURS; reviewContacts(); }
    // Projects on one account run short together. Their base has one lift, so
    // it gets one raid.
    if ((type === "tokens-critical" || type === "tokens-empty") && stillCurrent("tokens", n.p) &&
        ![...nodes.values()].some(o => o.zone === n.zone && o.heist > 0) && !raiders.some(r => r.why === "tokens" && r.n.zone === n.zone)) {
      n.heist = SABOTEURS; reviewContacts();
    }
    if ((type === "gate-refused" || type === "scan-blocked") && gate) {
      gate.block(type);
      fxs.flash(gate.roof, 7, type === "scan-blocked" ? 0xff8b12 : 0xff2911);
      // The camera waits for the machine that the gate is about to catch.
      const caught = type === "scan-blocked" && assaults.infiltrate(n);
      if (attract && !caught) actionCam(gate.roof);
    }
    if (type === "live" || type === "release-live") n.flag.hoist();
    if (type === "repelled") actionCam(n.g.position, {type,project:p.name});
    if (type === "attack" && attract) n.attackAt = performance.now() + 5000;
    if (type === "deploy") { deploy(n); const dz = ZONES[n.p.runs_on === "edge" ? "edge" : "core"]; life.deploy(new THREE.Vector3(dz.x, dz.top || 1, dz.z)); }
  }

  // ?drill=1: visual checks fire events by hand. image(name, tag) = a real image event (ship, crane, truck);
  // speed(k) runs the world k times faster (software rendering is slow); harbour.status() = queue, ships, crane
  let drillSpeed = 1;
  if ((window.__shipopsDemo || window.__shipopsPreview) && params.get("drill")) window.__warRoom = { react, slim, wire, get closeups() { return closeups; }, get field() { return field; }, realism, frontline, swarm, conveyors, skywatch, queues, barracks, observe, target, cam, pickAt, openPanel, workshops, convoys, units, nodes, sound, cars: life.cars, harbour,
    image: (name, tag) => { const p = (name ? nodes.get(name) : [...nodes.values()][0])?.p; if (!p) return false; emit("image", p, { icon: "up", what: `image ${tag || "drill"} built`, tag: tag || "drill" }); return p.name; },
    publish: (name) => { const p = (name ? nodes.get(name) : [...nodes.values()][0])?.p; if (!p) return false; emit("export", p, { what: "published" }); return p.name; },
    speed: (k) => (drillSpeed = Math.max(0.1, Math.min(8, +k || 1))) };
  let drag = null, attract = true, tourI = -1, tourT = 0, west = false, moved = false;
  if (camAt.length === 2 && camAt.every(Number.isFinite)) { attract = false; target.set(camAt[0], 0, camAt[1]); zoom = +(params.get("zoom") || 17); placeCam(); }
  const setFree = (free) => {
    worksView = false;
    stopTracking();
    closeups?.interrupt();
    if (free) {
      crewShot = null;
      endContactShot();
      for (const n of nodes.values()) n.attackAt = 0;
    }
    attract = !free;
    const b = hud?.querySelector("#wr-attract");
    if (b) b.textContent = free ? "Free camera" : "Auto camera";
  };
  const pan = (dx, dy) => { const a = Math.PI / 4 + yaw, s = Math.sin(a), c = Math.cos(a); target.x -= s * dx + c * dy; target.z -= -c * dx + s * dy; placeCam(); };
  renderer.domElement.addEventListener("contextmenu", (e) => e.preventDefault());
  renderer.domElement.addEventListener("pointerdown", (e) => { if (closeups.active) closeups.interrupt(); drag = { x: e.clientX, y: e.clientY, rot: e.button === 2 || e.shiftKey }; moved = false; });
  window.addEventListener("pointerup", (e) => {
    const was = drag; drag = null;
    if (!was || moved || e.target !== renderer.domElement) return;   // a tap, not a drag
    const n = pickAt(e.clientX, e.clientY); if (n) openPanel(n); else panel.close(); });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (drag) { stopTracking(); const dx = (e.clientX - drag.x) * zoom / el.clientHeight * 2, dy = (e.clientY - drag.y) * zoom / el.clientHeight * 2;
      if (Math.abs(dx) + Math.abs(dy) > 0.05) { moved = true; if (attract) setFree(true); }
      if (drag.rot) { yaw -= (e.clientX - drag.x) * 0.006; placeCam(); } else pan(dx, dy);       // right-drag / shift-drag rotates
      drag = { x: e.clientX, y: e.clientY, rot: drag.rot }; return; }
    const hit = pickAt(e.clientX, e.clientY);
    const n = hit?.kind === "bison" ? hit.node : hit;
    hovered = n; cursor.style.display = "none";
    if (pinned) return; if (n) { const r = renderer.domElement.getBoundingClientRect(); showCard(n, { x: e.clientX - r.left, y: e.clientY - r.top }); } else if (!focusName) clearHover();
  });
  renderer.domElement.addEventListener("wheel", (e) => { e.preventDefault(); if (closeups.active) closeups.interrupt(); if (attract) setFree(true); zoom = Math.min(55, Math.max(.34, zoom * (e.deltaY > 0 ? 1.1 : 0.9))); placeCam(); }, { passive: false });
  const keys = new Set();          // free camera: WASD / arrows move, Q/E rotate, +/- zoom (Escape: back to auto)
  window.addEventListener("keydown", (e) => {
    if ((!window.__shipopsPreview && !location.hash.startsWith("#/war")) || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.key === "Escape") { setFree(false); return; }
    const k = e.key.toLowerCase();
    if (k === "h" && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !hud.hidden) {
      foldControls(!folded);
      return;
    }
    if (["w", "a", "s", "d", "q", "e", "arrowup", "arrowdown", "arrowleft", "arrowright", "+", "-", "="].includes(k)) { keys.add(k); if (closeups.active) closeups.interrupt(); if (attract) setFree(true); e.preventDefault(); }
  });
  window.addEventListener("keyup", (e) => keys.delete(e.key.toLowerCase()));
  const freeKeys = (dt) => {
    if (!keys.size) return;
    const sp = zoom * 1.2 * dt, h = (keys.has("d") || keys.has("arrowright") ? 1 : 0) - (keys.has("a") || keys.has("arrowleft") ? 1 : 0);
    const v = (keys.has("s") || keys.has("arrowdown") ? 1 : 0) - (keys.has("w") || keys.has("arrowup") ? 1 : 0);
    if (h || v) pan(-h * sp, -v * sp);
    if (keys.has("q")) { yaw += 1.2 * dt; placeCam(); }
    if (keys.has("e")) { yaw -= 1.2 * dt; placeCam(); }
    if (keys.has("+") || keys.has("=")) { zoom = Math.max(.34, zoom * (1 - dt)); placeCam(); }
    if (keys.has("-")) { zoom = Math.min(55, zoom * (1 + dt)); placeCam(); }
  };
  const hud = document.createElement("div");
  hud.className = "wr-console";
  hud.innerHTML = `<div class="wr-name"><svg viewBox="0 0 32 34" aria-hidden="true"><path fill="#f9ba55" d="M1 0h30v6H1zM4 9h24v6H4zM7 18h18v7l-9 8-9-8z"/><path fill="#0e1c1f" d="M13 4h6v19h-6z"/></svg><div>THE TOKEN WARS<small>2028 &nbsp; / &nbsp; HUMAN COMMAND</small></div><button type="button" class="wr-fold" aria-label="Hide controls" aria-expanded="true" title="Hide controls (H)">−</button></div><div class="wr-tools"><button id="wr-attract" title="Auto: the director follows the action. Free: drag to move, right-drag or Q/E to rotate, scroll or +/- to zoom, WASD/arrows to move, Esc for auto.">${attract ? "Auto camera" : "Free camera"}</button> <button id="wr-sound">sound: off</button></div><div class="wr-preview"></div><a href="/#/settings" onclick="setTimeout(()=>document.getElementById('screensaver')?.scrollIntoView(),400)" style="color:inherit;margin-left:6px" title="Use the War Room as your screensaver">screensaver</a>`;
  if (window.__shipopsPreview) hud.querySelector("a")?.remove();
  const fold = hud.querySelector(".wr-fold");
  let folded = false;
  function foldControls(hide) {
    folded = hide;
    hud.classList.toggle("wr-folded", hide);
    const label = hide ? "Show controls" : "Hide controls";
    fold.setAttribute("aria-label", label);
    fold.setAttribute("aria-expanded", String(!hide));
    fold.title = label + " (H)";
    fold.textContent = hide ? "+" : "−";
  }
  fold.onclick = () => foldControls(!folded);
  if (el.clientWidth < 720 || el.clientHeight < 520) foldControls(true);
  const command = createCommand(hud, name => {
    const n = nodes.get(name);
    if (n) { observe(n.g.position.x, n.g.position.y + 1, n.g.position.z, 5.5, .24); openPanel(n); }
  }, window.__shipopsPreview, checksFor, name => harvesters.trip(name));
  let pendingOrders = [], orderIndex = 0;
  const control = (label, action) => {
    const b = document.createElement("button"); b.textContent = label;
    b.onclick = action; command.add(b); return b;
  };
  function observe(x, y, z, distance, angle) {
    panel.close(); clearHover(); setFree(true); slowT = 0;
    aim(x, y, z, distance, angle);
  }
  function aim(x, y, z, distance, angle) {
    target.set(x, y, z);
    zoom = distance; yaw = angle; placeCam();
  }
  const outpost = () => observe(ZONES.core.x, 1.2, ZONES.core.z + .6,
    Math.max(7.9, 13.6 * el.clientHeight / Math.max(1, el.clientWidth)), .49);
  control("Outpost", outpost);
  const observeCrossing = () => observe(4.5, .23, -1.52,
    Math.max(3.78, 6.65 * el.clientHeight / Math.max(1, el.clientWidth)), .39);
  control("Crossing", observeCrossing);
  control("Riverbank", () => observe(1.54, -.06, .4,
    Math.max(1.7, 2.5 * el.clientHeight / Math.max(1, el.clientWidth)), .5));
  const observeGate = () => observe(world.gates.core.x, 1.78, ZONES.core.z + ZONES.core.d/2, 3.05, .51);
  control("Checkpoint", observeGate);
  function observeLift(zone = "core") {
    const gate = world.gates[zone];
    // Look past the edge relay dish to keep the lift and shutter visible.
    const angle = zone === "edge" ? -2.69 : zone === "core" ? -1.55 : 1.59;
    observe(gate.x, world.heightAt(gate.x, gate.z) + .36, gate.z,
      Math.max(2.05, 2.3 * el.clientHeight / Math.max(1, el.clientWidth)), angle);
  }
  control("Motor lift", () => observeLift());
  const watch = direct ? null : createBisonWatch(el, () => {
    if (hauler?.node && hauler.bay.rig?.trip === hauler && !feedExpired()) openPanel(hauler.node);
  });
  function followBison(truck) {
    if (!truck || feedExpired()) return;
    if (truck.leg === "queued" || truck.leg === "raise" || truck.leg === "lower") observeLift(truck.zone);
    else {
      const pos = truck.m.g.position;
      observe(pos.x, pos.y + .36, pos.z, Math.max(2.05, 2.3 * el.clientHeight / Math.max(1, el.clientWidth)), .46);
    }
    hauler = truck;
    watch?.sync(truck);
  }
  const convoyCam = control("Follow Bison", () => followBison(harvesters.active));
  convoyCam.hidden = true;
  control("Harbour", () => observe(10, 1.23, 23.4, 5.1, 1.12));
  control("Flight deck", () => observe(HELIPAD[0], .61, HELIPAD[1], 2.66, -.82));
  function lookAtBay(bay) {
    panel.close(); clearHover(); setFree(true);
    target.lerpVectors(bay.g.position, bay.dock, .6);
    target.y += .8; zoom = 3.4;
    yaw = bay.g.rotation.y + .26; placeCam();
  }
  control("Exchange", () => lookAtBay(harvesters.bays.claude));
  control("Power station", () => observe(-39.4, 1.03, 21.5, 3.45, .4));
  if (models.battlefield) control("Front line", () => observe(-50, -.4, -15,
    Math.max(8, 13 * el.clientHeight / Math.max(1, el.clientWidth)), .4));
  if (models.territory) control("Machine territory", () => observe(TERRITORY.x, 1.4, TERRITORY.z,
    Math.max(7.2, 11.5 * el.clientHeight / Math.max(1, el.clientWidth)), .35));
  control("Local GPU", () => lookAtBay(harvesters.bays.local));
  if (workshops.picks.length) control("Workshops", () => {
    panel.close(); clearHover(); setFree(true);
    target.set(WORKSHOP_PAD.x, 1.25, WORKSHOP_PAD.z);
    zoom = 4.1; yaw = .54; placeCam();
  });
  let output = 0;
  if (models.conveyor) control("Finished builds", () => {
    const line = conveyors.lines[output++ % conveyors.lines.length];
    observe(line.center.x, line.center.y, line.center.z, Math.max(2.5, 3.6 * el.clientHeight / Math.max(1, el.clientWidth)), line.view);
  });
  if (models.recon) control("Scout drones", () => observe(PAD.x, .6, PAD.z, Math.max(3, 5 * el.clientHeight / Math.max(1, el.clientWidth)), .1));
  const observeBarracks = () => observe(BARRACKS.x, .83, BARRACKS.z,
    Math.max(5.1, 8.6 * el.clientHeight / Math.max(1, el.clientWidth)), -.59);
  if (barracks.picks.length) control("Barracks", observeBarracks);
  control("Close-up", () => closeups.show());
  if (queues.picks.length) control("Build queue", () => observe(BARRACKS.x, .4, BARRACKS.z - 16,
    Math.max(7, 13 * el.clientHeight / Math.max(1, el.clientWidth)), -.3));
  const motorButton = control("Motor pool", () => {
    const pool = world.motorPools.find(g => g.visible);
    if (!pool) return;
    panel.close(); clearHover(); setFree(true);
    pool.getWorldPosition(target);
    target.y += .48 * pool.scale.x;
    zoom = Math.max(1.9, 3.2 * pool.scale.x); yaw = -.47; placeCam();
  });
  const observeRelay = () => {
    const site = world.supportSites.find(g => g.visible && g.name === "Relay post");
    if (!site) return false;
    const point = site.getWorldPosition(new THREE.Vector3()), scale = site.scale.x;
    observe(point.x, point.y + 2.74*scale, point.z,
      Math.max(4.75, 5.45*el.clientHeight/Math.max(1,el.clientWidth))*scale, .26);
  };
  const relayButton = control("Radio relay", observeRelay);
  let supportIndex = 0;
  const supportButton = control("Support sites", () => {
    const visible = world.supportSites.filter(g => g.visible);
    if (!visible.length) return;
    const site = visible[supportIndex++ % visible.length];
    const point = site.getWorldPosition(new THREE.Vector3());
    const mast = site.children[0].name === "comms";
    const scale = site.scale.x;
    supportButton.title = site.name;
    if (mast) return observeRelay();
    observe(point.x, point.y + .76*scale, point.z,
      Math.max(3.44, 5.45*el.clientHeight/Math.max(1,el.clientWidth))*scale, .26);
  });
  // Cut straight to the active station so the short signal or breaker
  // movement is visible. Never queue a gesture behind another story.
  function directCrew(e) {
    const n = nodes.get(e.project);
    const response = e.type === "tokens-critical" ? "signal" :
      e.type === "tokens-empty" || e.type === "local-unavailable" ? "stop" :
      e.type === "limit-cleared" || e.type === "quota-reset" || e.type === "local-restored" ? "reset" : null;
    if (!response || !attract || pinned || closeUp || worst || holdNode || slowT > 0 ||
        !n?.workers.children.length || n.crew.response !== response) {
      endCrewShot();
      return;
    }
    endFocus();
    crewShot = {n, event:e, response, origin:n.p,
      until:performance.now()+4500, framed:!!crewShot?.framed};
  }
  function endCrewShot() {
    if (!crewShot) return;
    // Widen before the director pans off the apron to another base.
    if (crewShot.framed && attract && !pinned) { zoom = 10; yaw = 0; placeCam(); }
    crewShot = null;
  }
  function crewCurrent(now) {
    const {n, event, response, origin, until} = crewShot;
    return now < until && nodes.get(event.project) === n && n.crew.response === response &&
      n.p.provider === origin.provider && n.p.harness === origin.harness && currentReadingEvent(event,n.p,undefined,origin);
  }
  function inspectCrew(n) {
    // Show the lead operator while signalling or pulling the breaker.
    // Otherwise favour the handoff between working and waiting sessions.
    const response = n.crew.response;
    const lead = response === "signal" || response === "stop" || response === "reset";
    // The compact inspector leaves the full width free. Otherwise keep
    // both stations between the command board and the open project record.
    const width = el.clientWidth;
    const safeWidth = width <= 1150 ? width : Math.min(width, (width - 2*370)/.63);
    frameCrew(n, aim, lead ? -1.20 : n.crew.focusX, false, safeWidth);
  }
  function observeCrew(n, drill = false) {
    frameCrew(n, observe, drill ? -1.20 : n.crew.focusX, drill);
  }
  function frameCrew(n, frame, x, drill = false, width = el.clientWidth) {
    const aspect = el.clientHeight / Math.max(1,width);
    const scale = n.g.scale.x, point = n.g.position;
    // A single session has no console. Frame the landing station with
    // room for the drone to take off as soon as the owner responds.
    if (!drill && n.workers.children.length === 1) {
      const drone = n.workers.children[0];
      frame(point.x + drone.userData.station*scale, point.y + .51*scale, point.z + drone.position.z*scale,
        Math.max(.74, 1.05*aspect)*scale, .61);
      return;
    }
    // View a lone pair across the apron so the engineer and console
    // don't obscure the grounded Courier or its status lights.
    if (!drill && n.workers.children.length === 2) {
      frame(point.x + n.workers.children[0].userData.station*scale, point.y + .50*scale, point.z + 2.36*scale,
        Math.max(.84, 1.32*aspect)*scale, -.22);
      return;
    }
    frame(point.x + x*scale, point.y + .55*scale, point.z + 2.42*scale,
      Math.max(.98, 1.7*aspect)*scale, x > -.1 ? 1.16 : .41);
  }
  let crewIndex = 0;
  const crewButton = control("Service crew", () => {
    const sites = [...nodes.values()].filter(n => n.workers.children.length);
    if (sites.length) observeCrew(sites[crewIndex++ % sites.length]);
  });
  let worksIndex = 0;
  const worksButton = control("Image works", () => {
    const sites = [...nodes.values()].filter(n => n.packager?.group.visible && n.p.release);
    if (!sites.length) return;
    sites.sort((a,b) => Number(b.p.release === "building") - Number(a.p.release === "building"));
    const n = sites[worksIndex++ % sites.length], scale = n.g.scale.x;
    const pos = n.packager.group.getWorldPosition(new THREE.Vector3());
    panel.close(); clearHover(); setFree(true); slowT = 0;
    worksView = true;
    aim(pos.x, pos.y+.44*scale, pos.z,
      Math.max(.88, 1.44*el.clientHeight/Math.max(1,el.clientWidth))*scale, -2.57);
  });
  worksButton.hidden = true;
  let baseIndex = 0;
  control("Project bases", () => {
    if (!nodes.size) return;
    panel.close(); clearHover(); setFree(true);
    const hall = [...nodes.values()][baseIndex++ % nodes.size];
    target.copy(hall.g.position);
    target.y += hall.g.scale.x;
    target.z += .64 * hall.g.scale.x;
    zoom = Math.max(2.6, 3.38 * hall.g.scale.x); yaw = .50; placeCam();
  });
  // Keep the mover, pick target and world transform. Only the tracked body
  // changes detail. Match the current action phase, even partway through a stride.
  function changeRig(unit, next) {
    const old = unit.c, action = old.current;
    next.mixer.stopAllAction();
    const clip = action.getClip();
    const pose = next.play(clip.name.split("|").pop(), {
      speed: action.timeScale, once: action.loop === THREE.LoopOnce, fade: 0,
    });
    pose.reset().play();
    pose.time = action.time * pose.getClip().duration / clip.duration;
    next.mixer.update(0);
    unit.r.remove(old.mixer.getRoot());
    unit.r.add(next.mixer.getRoot());
    mixers.delete(old.mixer);
    mixers.add(next.mixer);
    unit.c = next;
  }
  function stopTracking() {
    if (hauler) watch?.clear();
    hauler = null;
    if (originalRig && tracking.r.parent) changeRig(tracking, originalRig);
    tracking = originalRig = null;
  }
  function track(label, pc) {
    const button = control(label, () => {
      const threat = raiders.find((r) => r.pc === pc && !r.rise && !r.dying && !r.withdrawing);
      if (!threat) return;
      panel.close(); clearHover(); setFree(true);
      const kind = pc ? "robotPCHero" : "robotHero";
      if (models[kind] && threat.c && threat.c.kind !== kind) {
        originalRig = threat.c;
        changeRig(threat, character(models, kind, 0x9c60ed));
      }
      tracking = threat;
      zoom = (pc ? .98 : 2.05) * Math.max(1, el.clientHeight / Math.max(1, el.clientWidth));
      // Look in from the approach road so the perimeter is behind the contact.
      const zone = ZONES[threat.n.zone];
      yaw = (world.gates[threat.n.zone].z < zone.z ? -1.96 : 1.18) - Math.PI/4;
      target.copy(threat.r.position);
      target.y += pc ? .31 : .65;
      placeCam();
      if (inPosition(threat)) sound.intercept(0);
    });
    button.hidden = true;
    return button;
  }
  const contact = track("Track Spindle", false);
  const salvage = track("Track Magpie", true);
  salvage.title = "Small machine carrying a salvaged desktop GPU";
  const orders = control("Needs you", () => {
    if (pendingOrders.length) openPanel(nodes.get(pendingOrders[orderIndex++ % pendingOrders.length].name));
  });
  orders.hidden = true;
  if (!direct) control("Operations", e => { stopTracking(); panel.openDesk(e.currentTarget); });
  const warning = control("", null);
  warning.hidden = true;
  warning.style.cssText = "color:#ffce75;max-width:260px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis";
  const musicButton = control("Music · Shortwave", () => {
    musicButton.textContent = "Music · " + sound.cycleScore();
  });
  if (window.__shipopsPreview) {
    const audition = action => {
      if (!sound.on) sound.toggle();
      hud.querySelector("#wr-sound").textContent = "sound: on";
      radio.drill(action);
    };
    control("Radio check", () => audition("check"));
    control("Hear intercept", () => audition("intercept"));
  }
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
  hud.querySelector("#wr-sound").onclick = (ev) => { radio.stop(); ev.target.textContent = `sound: ${sound.toggle() ? "on" : "off"}`; };
  if (params.get("broadcast") === "1" && params.get("sound") === "1") hud.querySelector("#wr-sound").click();   // TV renderer with a sound card
  hud.querySelector("#wr-attract").onclick = () => setFree(attract);

  const camHome = new THREE.Vector3(), origin = new THREE.Vector3(), sunward = new THREE.Vector3(), cardPoint = new THREE.Vector3();
  const clock = new THREE.Clock(); let bcLast = 0, frameN = 0;
  const stats = params.get("stats") != null; if (stats) renderer.info.autoReset = false;   // ?stats : draw calls / triangles per frame in window.__wr (checks)
  const tv = { frames: 0, direct, film, level: film ? 2 : 0, peakTriangles: 0, peakCalls: 0 };
  // Several passes make one full-quality picture. Count them together.
  if (film) renderer.info.autoReset = false;
  // Too slow for the broadcast twice in a row: drop the contact shadows, then all passes. Never the frame rate.
  let judged = 0, judgedFrom = 0, judgedFrames = 0, slowSpells = 0;
  function judge(now) {
    if (!judged) { judged = now + 8000; judgedFrames = -1; return; }        // loading and first shaders
    if (now < judged) return;
    if (judgedFrames >= 0) {
      const wanted = Math.min(30, window.__shipopsTVFPS || 30), fps = (tv.frames - judgedFrames) * 1000 / (now - judgedFrom);
      slowSpells = fps < wanted * .93 ? slowSpells + 1 : 0;
      if (slowSpells === 2 && tv.level) {
        slowSpells = 0; tv.level--;
        if (tv.level) post.dropAO(); else post.bloom.enabled = false;
        console.warn(`War Room: ${fps.toFixed(1)} fps at full quality, stepped down to level ${tv.level}`);
      }
    }
    judged = now + 8000; judgedFrom = now; judgedFrames = tv.frames;
  }
  function draw(night, focus) {
    if (!direct) { if (closeups.active) post.renderFrom(closeups.lens, night); else post.render(night, focus); return; }
    traffic(eye.cam);
    queues.draw(eye.cam);
    slim?.update(eye.zoom);
    if (film && !stats) renderer.info.reset();
    if (!tv.level) renderer.render(scene, eye.cam);
    else if (closeups.active) post.renderFrom(closeups.lens, night);
    else post.render(night, 0);
    tv.frames++;
    if (film) judge(performance.now());
    tv.peakTriangles = Math.max(tv.peakTriangles, renderer.info.render.triangles);
    tv.peakCalls = Math.max(tv.peakCalls, renderer.info.render.calls);
  }
  if (direct) window.__shipopsTV = tv;

  // --- close-ups (closeups.js): what may take the screen from one, and when the board is quiet ---
  const field = createFieldCamera(scene, { sun });
  function urgent(s, manual) {
    if (s?.kind === "place") return "";      // the pictures for the checks
    if (onHold) return "old feed";
    if (pinned) return "pinned";
    if (worst || holdNode) return "alert";
    if (slowT > 0) return "action";
    if (pending.some(p => p.target)) return "news";
    if (blackout.focus && s?.kind !== "engineer") return "outage";
    if (raiders.length && s?.kind !== "guards" && s?.kind !== "machines") return "contact";
    if (manual) return "";
    if (!attract || hauler || tracking || closeUp || crewShot || focusName) return "camera in use";
    if (segments.active || guide?.active) return "programme";
    if (supply.active || supply.notice || armoury.focus || officers.focus) return "story";
    if (evening.focus && s?.kind !== "evening" || recovery.focus && s?.kind !== "salvage" || conveyors.focus && s?.kind !== "output") return "story";
    return territory.focus && s?.kind !== "machines" ? "story" : "";
  }
  closeups = createCloseups(scene, el, { field, world, zones: ZONES, nodes, units, raiders, cars: life.cars, harbour, harvesters, squads, assaults,
    outage: blackout, damage, officers, frontline, queues, convoys, evening, recovery, conveyors, skywatch,
    // The TV shows them unless its address says closeups=0. Elsewhere only the button does, or closeups=1.
    on: params.get("closeups") === "1" || direct && params.get("closeups") !== "0",
    aspect: () => viewW / Math.max(1, viewH), busy: urgent,
    quiet: () => !raiders.length && !assaults.count && !assaults.emergency && !frontline.focus && !wire.focus && !workshops.focus && !harvesters.focus?.moving && !convoys.focus && harbourT <= 0 && !mutter.look });
  slim?.survey();
  let warmed = false;
  const interval = direct && window.__shipopsTVFPS > 0 ? 1000 / window.__shipopsTVFPS : 0;
  let nextDraw = 0;
  renderer.setAnimationLoop((timestamp) => {
    if (interval) {
      if (timestamp + 1 < nextDraw) return;
      // Use absolute deadlines so fractional vsync intervals do not accumulate drift.
      if (!nextDraw || timestamp - nextDraw >= interval) nextDraw = timestamp;
      nextDraw += interval;
    }
    if (stats) { window.__wr = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures, programs: renderer.info.programs?.length, low: lowQ }; renderer.info.reset(); }
    const rdt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime;
    slowT = Math.max(0, slowT - rdt); const dt = (slowT > 0 ? rdt * 0.3 : rdt) * drillSpeed; slowBox.hidden = slowT <= 0;
    // auto quality: measure the first seconds, drop bloom / resolution / soft shadows on slow devices
    if (!direct && qual.stage < 2) { qual.frames++; qual.time += rdt;
      if (qual.time > 6) { const fps = qual.frames / qual.time; qual.frames = 0; qual.time = 0; qual.stage++;
        if (fps < 28 && qual.level === 2) { qual.level = 1; post.dropAO(); post.bloom.enabled = false; renderer.setPixelRatio(1); viewW = 0; placeCam(); }
        else if (fps < 20 && qual.level === 1) { qual.level = 0; renderer.shadowMap.type = THREE.BasicShadowMap; sun.shadow.mapSize.set(1024, 1024); sun.shadow.map?.dispose(); sun.shadow.map = null; } } }
    while (pending.length && pending[0].due <= performance.now()) {
      const sample = pending.shift();
      if (sample.expires <= performance.now()) continue; // Slept through the cut.
      shown = sample.observed;
      present(sample.projects, sample.events, sample.environment, sample.builders, sample.operations, sample.expires);
    }
    const now = performance.now();
    air.tick();
    if (nextReading !== Infinity && !feedExpired(now)) {
      const at = Date.now()/1000;
      if (at >= nextReading) expireReadings(at);
    }
    const { zoom: near, target: spot } = eye;   // of the picture on screen, for detail, shadows and lamps
    supply.update(dt, now, nodes, pinned || hovered);
    ruins.update(dt, now);
    if (hovered?.kind === "ruin" && !ruins.contains(hovered)) { hovered = null; clearHover(); }
    if (!direct) panel.expireDesk(now);
    if (barracks.update(dt, near) && hovered?.platform) { clearHover(); hovered = null; }
    queues.update(dt, near);
    if (workshops.update(dt, near) && pinned?.kind) panel.openWorkshop(pinned);
    // A stalled stream must not keep producing new attacks or running yesterday's
    // assembly line. Hold the last picture, keep the free camera usable, and let
    // a new poll resume without fabricating a recovery event.
    if (feedExpired(now)) {
      armoury.update(0, now, env.phase.night, zoom);
      if (!onHold) {
        segments.interrupt(now); closeups.interrupt();
        onHold = true; radio.hold(); mutter.interrupt(now); endFocus();
        stopTracking();
        clearHover(); hovered = lastCard = null;
        cursor.style.display = "none";
        orders.hidden = warning.hidden = crewButton.hidden = true;
        worksButton.hidden = convoyCam.hidden = contact.hidden = salvage.hidden = true;
        command.sync([], 0);
        panel.hold();
        panel.refreshSite();
        sound.hold();
        minimap.hold();
        bc.tick({stale:true});
        for (const n of nodes.values()) n.attackAt = 0;
        holdNode = slowContact = null;
        // No gun flash or lit forge may hang in the frozen picture.
        assaults.hold(); scouts.hold();
        territory.sync({ threats: 0, failing: false, rate: 0 }); territory.update(0, zoom, 0);
        front.sync(0); front.update(0);
        if (crewShot) crewShot.until = 0; // Keep the frozen frame until the feed resumes.
        slowT = 0; slowBox.hidden = true;
      }
      scouts.expire(Date.now()/1000);
      freeKeys(rdt);
      draw(env.phase.night, 0);
      return;
    }
    convoys.update(dt);
    world.update(t, dt, near, spot);
    const envState = env.update(t, dt), wind = env.wind(); world.setWind(wind);
    const grid = lighting.update(spot, near, viewW / Math.max(1, viewH), envState, t, closeups.cut ? 1 : dt);   // a cut finds the lamps lit
    realism.update(envState, near, rdt);
    armoury.update(dt, now, envState.night, near);
    assaults.update(dt); scouts.update(dt, near); blackout.update(dt, envState.lampsOn, near);
    territory.update(dt, near, raiders.length + assaults.count);
    front.update(dt);
    frontline.update(dt, envState.night, near); wire.update(dt, envState.night, near); swarm.update(dt);
    conveyors.update(dt, near); skywatch.update(dt, envState.night, territory.threats > 0, raiders);
    for (const n of nodes.values()) {
      const p = n.p, building = n.building;
      const scale = n.g.scale.x;
      const size = THREE.MathUtils.damp(n.body.scale.x,n.size,2,dt);
      if (n.refit < 1) n.refit = Math.min(1, n.refit + dt);
      n.body.scale.set(size, size*THREE.MathUtils.smoothstep(n.refit, 0, 1), size);
      n.flag.wave(t, wind.length(), dt);
      if (p.cve?.open > 0) n.paint.material.emissiveIntensity = 1.8 + .6 * Math.sin(t * 3);
      const power = baseOffline(p) ? 0 : p.state === "warm" ? .3 : 1;
      n.lit.emissiveIntensity = power * grid * (1.7 + 1.8 * envState.lampsOn);
      const detail = n.fans.length > 1 && near < 9 && spot.distanceToSquared(n.g.position) < 90 ? 1 : 0;
      if (n.frame && n.frame.update(detail, dt, n.g.position.y + n.body.position.y*scale, n.body.scale.y*scale)) {
        n.frame.dispose();
        n.frame = null;
      }
      const height = n.frame ? n.frame.height*n.body.scale.y : n.fullH;
      for (let i=0; i<n.fans.length; i++) {
        n.body.children[i].visible = i === detail && (!n.frame || n.frame.shell);
        if (power && !n.frame) n.fans[i].update(dt * power);
      }
      const resetting = n.crew.resetting;
      const halted = n.crew.update(dt, near / scale,
        (spot.x - n.g.position.x) / scale, (spot.z - n.g.position.z) / scale);
      // The lift resumes between polls. Refresh the selected crew and a
      // stationary pointer on the same frame, even without a pending truck.
      if (resetting && !n.crew.resetting) {
        if (pinned === n) panel.finishReset(p, n.crew);
        if (lastCard === p && card.style.display === "block") { lastCard = null; updateCard(n); }
      }
      // The vault link confirms authentication. The base stays quiet
      // during standby and until the crew closes the breaker.
      const showLink = !halted && (n === supply.notice || n === pinned || n === hovered);
      const login = p.login !== "ok" || showLink ? n.link : 0;
      const lamp = n.quotaLamp === 0xff3b2c || (p.login === "ok" && n.quotaLamp) ? n.quotaLamp : login || n.quotaLamp;
      const lifting = n.site.update(detail, building, height, t, dt, supply.fresh ? lamp : 0,
        halted || p.stage === "VM up" || !p.percent);
      n.stores?.update(dt);
      n.packager?.update(detail, dt);
      const rate = power ? (p.busyness === "overloaded" ? .35 : p.busyness === "busy" ? .18 : p.busyness === "light" ? .03 : 0) : 0;
      if (Math.random() < rate) puff(n.g.localToWorld(scratch.copy(n.smokeAt)), p.busyness === "overloaded" ? 0x3a2a22 : 0xb8b8b0, 0.9 + Math.random());
      if (lifting && p.state === "active" && Math.random() < 0.08) puff(n.g.localToWorld(scratch.set((Math.random() - 0.5) * 3, height, 1.32)), 0xfff0a0, 0.25, 0.2);
      const attacked = underAttack(p);
      if (n.attackAt && now >= n.attackAt) {
        n.attackAt = 0;
        if (attacked) {
          scratch.copy(n.g.position); scratch.x += 3; scratch.z += 1;
          actionCam(scratch, {type:"attack",project:p.name});
        }
      }
      const cause = contactCause(n);
      if (cause && !recovery.blocks(n.zone) && (approachClear(n.zone) || (cause === "grid" && blackout.column(n.zone))) && foundryClear() && !outranked(cause, n.zone) && Math.random() < 1 - Math.exp(-1.52*dt)) {
        // Salvaged Magpies sabotage and a lone Spindle scouts. An overload
        // alternates both. The design says nothing about the actual model,
        // hardware or reason behind a reading.
        // A column to the mast is a Magpie, a Spindle and a Magpie, so the wide ones never follow each other.
        const place = WAVE - assaults.left[n.zone];
        const pc = !!models.robotPC && (!models.robot || (cause === "load" ? nextMagpie : cause === "grid" ? place % 2 === 0 : cause !== "login"));
        if (cause === "load") nextMagpie = !pc;
        const kind = pc ? "robotPC" : "robot";
        const detail = models[kind+"Hero"] && zoom <= 6 && raiders.length === 0 ? kind+"Hero"
          : models[kind+"Mid"] && zoom <= 16 ? kind+"Mid" : kind;
        const c = character(models, detail, 0x9c60ed);
        if (!c) continue;
        const r = c.root;
        // raiders come up the road and in through the gate (never through a wall), then take a spot by the building
        const lane = world.gates[n.zone];
        const bank = n.g.position.x < lane.x ? -1 : 1;
        // An outage sends a column to the mast. Its last machine is the first one out again.
        const row = cause === "grid" && blackout.post(n.zone, place, n.g.position.y);
        const spot = row ? row.spot : inside(n.zone, new THREE.Vector3(lane.x + bank*.92, n.g.position.y, cause === "tokens" || cause === "login" ? lane.z + Math.sign(ZONES[n.zone].z - lane.z)*2.4 : n.g.position.z + Math.random()*2-1));
        const entry = world.route(new THREE.Vector3(-27, 0, 3), spot);
        const path = entry.slice(Math.max(0, entry.length - 5));                             // join a few junctions before the gate
        if (row) path.splice(-1, 0, row.turn);
        const march = models.territory ? MARCH.map(([x, z]) => new THREE.Vector3(x, 0, z)) : null;
        const from = march || path;
        r.position.copy(from[0]);
        r.rotation.y = Math.atan2(from[1].x-from[0].x, from[1].z-from[0].z);
        r.position.y = groundFor(!!march, r.position) - 1.6;
        scene.add(r);
        mixers.add(c.mixer);
        r.userData.project = n.p.name;
        if (cause === "ci") n.raid--;
        if (cause === "tokens") n.heist--;
        if (cause === "grid") assaults.sent(n);
        if (cause === "login") n.scout = 0;   // one for each loss
        raiders.push({ r, n, c, pc, spot, why: cause, rise: 1, lag: row ? (WAVE - 1 - place) * 3 : 0, start: path[0], march: march?.slice(1), exit: path.slice().reverse(), path: path.slice(1), mover: new Mover(r, { maxSpeed: 2.6, accel: 4, turn: 5, brake: 0.5 }), dying: 0, shotT: Math.random(), hp: cause === "login" ? SCOUT.hp : ARMOUR_HP });
      }
      // a heavy mech walks out to guard the base while machines threaten it, then walks back in.
      // Nobody expects a scout: the mech comes out when it has been seen.
      const guarded = (!!cause && cause !== "login") || scoutSeen(n) || assaults.alert(n);
      if (guarded && !n.mech && models.mech) { const c = character(models, "mech", TEAM[p.owner] || TEAM.personal);
        const home = n.g.localToWorld(new THREE.Vector3(2.75,.055,2.58));
        c.root.position.copy(home); c.root.scale.setScalar(.75*n.g.scale.x);
        c.root.rotation.y = 1.2; scene.add(c.root); mixers.add(c.mixer);
        n.mech = { c, mover: new Mover(c.root, { maxSpeed: 1.1, accel: 1.4, turn: 2, brake: 0.8 }), home, guard: n.g.localToWorld(new THREE.Vector3(3.25,.055,.32)), fireT: 0 }; }
      if (n.mech) {
        const M = n.mech;
        let foe = null, best = 64, leaving = !guarded;
        for (let i = 0; i < raiders.length; i++) {
          const R = raiders[i];
          if (R.n !== n || (R.why === "login" && !R.arrived) || R.rise || R.dying || R.withdrawing) continue;
          leaving = false;
          if (!R.arrived) continue;   // on guard, holding fire
          // The mast or the gate can be at the far end of the compound.
          const d = R.r.position.distanceToSquared(M.c.root.position) * (R.why === "grid" || R.why === "login" ? .06 : 1);
          if (d < best) { best = d; foe = R; }
        }
        const there = M.mover.step(leaving ? M.home : M.guard, dt);
        if (!there) M.c.play("Walk", { speed: 0.6 + M.mover.v * 0.5 });
        else if (foe && !leaving) { const to = scratch.copy(foe.r.position).sub(M.c.root.position); M.c.root.rotation.y = Math.atan2(to.x, to.z); M.c.play("Shoot_Small");
          M.fireT -= dt; if (M.fireT <= 0) { M.fireT = 0.22; fxs.tracer(M.c.muzzle.getWorldPosition(new THREE.Vector3()), foe.r.position.clone().add(new THREE.Vector3(0, 0.45, 0)), 0x9fe0ff); if (Math.random() < 0.4) hitFoe(foe, 1); } }
        else M.c.play("Idle");
        if (leaving && there) { scene.remove(M.c.root); mixers.delete(M.c.mixer); n.mech = null; } }
    }
    for (let i = fx.length - 1; i >= 0; i--) { const f = fx[i]; if (f.life <= 0) continue; f.life -= dt * 0.55; f.s.position.y += dt * f.rise; f.s.position.addScaledVector(wind, dt * 1.5); f.s.material.opacity = Math.max(0, f.life * 0.7); f.s.scale.multiplyScalar(1 + dt * 0.5); if (f.life <= 0) { f.s.visible = false; } }
    for (let i = raiders.length - 1; i >= 0; i--) { const R = raiders[i], { r, n, c } = R;
      if (R.rise > 0) {
        R.rise = Math.max(0, R.rise - dt*1.6);
        r.position.y = groundFor(R.march, r.position) - 1.6*THREE.MathUtils.smoothstep(R.rise,0,1);
        continue;
      }
      if (R.march && !R.withdrawing) {
        if (R.march.length) {
          if (R.mover.step(R.march[0], dt)) R.march.shift();
          r.position.y = groundFor(true, r.position);
          c.play("Run", { speed: 2.1 });
          continue;
        }
        // Under at the breach, then up again on the approach to the gate.
        R.dig = (R.dig || 0) + dt*1.6;
        r.position.y = groundFor(true, r.position) - 1.6*THREE.MathUtils.smoothstep(R.dig,0,1);
        if (R.dig < 1) continue;
        R.march = null;
        r.position.copy(R.start);
        r.rotation.y = Math.atan2(R.path[0].x-r.position.x, R.path[0].z-r.position.z);
        r.position.y -= 1.6;
        R.mover.v = 0;
        R.rise = 1;
        continue;
      }
      if (R.dying > 0) { R.dying -= dt; if (R.dying <= 0 && recovery.keep(R)) { raiders.splice(i, 1); continue; } if (R.dying <= 0) { puff(r.position.clone().add(new THREE.Vector3(0, 0.4, 0)), 0x6a6a6a, 1.2, 0.5); scene.remove(r); if (c) mixers.delete(c.mixer); raiders.splice(i, 1); } continue; }
      if (!R.path || !R.path.length) r.position.y += ((n.g.position.y) - r.position.y) * Math.min(1, dt * 3);
      if (R.withdrawing) {
        if (R.hold > 0) { R.hold -= dt; continue; }
        if (R.exit.length && R.mover.step(R.exit[0], dt, true)) R.exit.shift();
        r.position.y = groundFor(R.march, r.position);
        if (!R.exit.length) {
          R.sink = (R.sink || 0) + dt * 1.6;
          r.position.y -= 1.6 * THREE.MathUtils.smoothstep(R.sink,0,1);
          if (R.sink >= 1) { scene.remove(r); if (c) mixers.delete(c.mixer); raiders.splice(i, 1); }
        }
        continue;
      }
      if (R.hit && recovery.limp(R, dt)) continue;
      if (R.hit) { R.dying = 1.8; if (c) c.play("Death", { once: true, fade: 0.1 }); fxs.explode(r.position.clone(), 0.8); if (Math.random() < 0.5) spatial("explosion", r.position); continue; }
      let there = false;
      const creeping = R.why === "login" && R.path.length > 0;
      if (creeping) R.mover.maxSpeed = SCOUT.creep;
      if (R.path.length) {
        if (R.mover.step(R.path[0], dt)) {
          R.path.shift();
          // Turn on the centreline instead of walking into the kerb.
          const goal = R.path[0] || R.spot;
          const turn = Math.atan2(goal.x-r.position.x, goal.z-r.position.z) - r.rotation.y;
          if (Math.cos(turn) < .65) R.mover.v = 0;
        }
        r.position.y = world.heightAt(r.position.x, r.position.z);
      }
      else there = R.mover.step(R.spot, dt);
      if (!there) { if (c) c.play("Run", { speed: creeping ? 1 : 2.1 }); }
      else {
        if (!R.arrived) {
          R.arrived = true;
          R.unheard = true;
          if (R.why === "login") { R.shotT = 1.2; R.seen = 0; if (attract) actionCam(r.position); }
        }
        // The field desk calls a scout out as soon as the channel is free. The machine answers after it.
        if (R.unheard && (R.why !== "login" || !radio.busy)) {
          R.unheard = false;
          if (R.why === "login") bc.say(alarm(ZONES[n.zone].label), "ROOK", { name: n.p.name, valid: loginCut });
          radio.arrive({ name: n.p.name, why: R.why, there: () => raiders.includes(R) && inPosition(R) && stillCurrent(R.why, n.p) });
        }
        // Whatever the guards miss runs for it. Nothing stays in the base.
        if (R.why === "login" && (R.seen += dt) > SCOUT.stay) { withdraw(R); continue; }
        const fault = R.why === "grid" ? assaults.lamp(n.zone) : R.why === "ci" ? world.defences[n.zone]?.fault : R.why === "tokens" && lift.copy(world.gates[n.zone]).setY(r.position.y + .15)
          || R.why === "login" && n.mech && lift.copy(n.mech.c.root.position).setY(n.mech.c.root.position.y + .55);
        const to = scratch.copy(fault || n.g.position).sub(r.position); r.rotation.y = Math.atan2(to.x, to.z);
        if (c) c.play("Shoot");
        // Saboteurs shoot at the gate, where a failed check already shows.
        // Token raiders shoot at the lift.
        const bore = R.why === "grid" && blackout.aim(R, fault);
        R.shotT -= dt; if (R.shotT <= 0) { R.shotT = (bore ? .28 : .5) + Math.random() * (bore ? .4 : .7); const hit = fault ? fault.clone() : n.g.position.clone().add(new THREE.Vector3(1 + Math.random(), 0.8 + Math.random() * 2, (Math.random() - 0.5) * 2));
          fxs.tracer(bore ? bore.clone() : r.position.clone().add(new THREE.Vector3(0, 0.5, 0)), hit, 0xba7aff); if (bore) blackout.hit(n.zone); else if (Math.random() < 0.3) puff(hit, 0x4a3a30, 0.6, 0.4); } } }
    deployT = Math.max(0, deployT - dt);
    // Only deployments have a timed cue. Contact follows the current load.
    sound.setIntensity(Math.max(urgency, deployT > 0 || worst ? 0.9 : tour[0]?.p.busyness === "busy" ? 0.35 : 0.05));
    const reserved = harvesters.reservedJunctions;
    const closed = reserved | harvesters.waitingJunctions;
    const next = nextCrossing();
    let occupied = 0, deploying = false, joining = 0;
    for (const u of units) if ((u.recruit || u.service) && u.admitted) joining |= u.junctions;
    for (let i = units.length - 1; i >= 0; i--) { const u = units[i];
      if (u.state === "muster") continue;
      if (u.state === "unload" && (u.wait -= dt) <= 0) {
        if (u.cargo) unpack(u);
        else returnSection(u.section);
      }
      if (deployed !== null && u.convoy === deployed && u.state !== "rally" && u.state !== "exit") deploying = true;
      // The first and last interior waypoints bound the full-size road leg.
      // Compact the column again before turning into the parking rows.
      // The container stays attached to the bed through both transitions.
      const crossing = needsRoad(u);
      const column = crossing && (u.state === "march" || (u.state === "home" && !u.cargo && !u.freight));
      const parkingRow = u.state === "home" && u.path.length <= u.approach.length + 1;
      const onApron = !u.service && (!!u.departure || parkingRow || (column
        ? u.path[0] === u.firstWaypoint || (u.state === "march" && u.path.length === 1)
        : hasBay(u) && (!(u.cargo || u.freight) || u.state === "unload")));
      if (onApron || column || u.state === "quay" || u.cargo || u.freight) {
        const scale = onApron ? parkedScale(u.n, u.rig) :
          u.cargo || u.freight || u.state === "quay" ? haulScale(u.m.position, harbour.center) : ROAD_SCALE;
        if (u.m.scale.x !== scale) u.m.scale.setScalar(Math.abs(u.m.scale.x-scale) < .0001
          ? scale : THREE.MathUtils.lerp(u.m.scale.x, scale, Math.min(1, dt * 5)));
      }
      const onRoad = u.state === "march" || u.state === "home" || u.state === "exit" || u.state === "quay";
      // Admit a whole column together, including its staggered starts.
      // Existing traffic keeps moving until it reaches the far apron or quay.
      const waiting = u.state === "service" ? 0 : (crossing && u.bridgeTicket !== next) || (u.junctions & (u.admitted ? reserved : closed)) ||
        (!u.admitted && (u.recruit || u.service ? roadBusy(u) : u.junctions & joining));
      if (u.junctions && !waiting) {
        u.admitted = true;
        occupied |= u.junctions;
      }
      // Leave room for the next step even at accelerated preview speeds.
      const gap = u.state === "quay" ? 2.65 + u.mover.maxSpeed * dt
        : (column ? u.rig.length : 2.2) + u.mover.maxSpeed * dt;
      if (u.state === "home" && !u.placed && u.path.length <= u.approach.length + 3) {
        fillRow(u);
        retarget(u);
        u.placed = true;
      }
      const gateway = !u.localTrip && u.state === "home" && u.path.length === u.approach.length + 3 &&   // foot of the ramp
        shuttling(u.n);
      const held = waiting || gateway || (crossing && !bridgeClear) || (onRoad && u.delay > 0 && (u.delay -= dt) > 0)
        || (onRoad && u.convoy != null && convoyHeld(u, gap)) || (u.service && u.state === "exit" && !u.junctions && behindPatrol(u.m.position, u.path[0].x));
      const goal = held ? u.m.position : onRoad ? u.path[0] : u.goal;
      const parking = onApron && !held && (goal === u.goal || parkingRow || u.departure);
      const reversing = u.localTrip && u.state === "home" || !!u.backing && goal === u.backing;
      // A reverse approach or an outer lot's extra aisle turns can swing
      // the carrier across the workstations. Preserve the straight-in pull
      // for flatbeds that will need room to turn out of a packed second row.
      const align = parkingRow && (reversing || u.approach.length > 1) ||
        (parkingRow || !!u.departure) && baysOf(u.n).turn;
      const arrived = u.mover.step(goal, dt, reversing, parking ? .04 * u.n.lot.scale : .06, align);
      const carrier = onRoad && !parking && u.kind !== "soldier";
      const pos = u.m.position;
      if (carrier) pos.y = roadHeightAt(pos.x, pos.z);
      else {
        const groundY = parking ? goal.y : world.heightAt(pos.x, pos.z);
        pos.y += (groundY - pos.y) * Math.min(1, dt * 6);
      }
      // nearest raider in range: soldiers shoot, tanks turn the turret and fire
      let foe = null, best = 9; for (const R of raiders) { if (!R.arrived || R.rise || R.dying || R.withdrawing) continue; const dd = R.r.position.distanceTo(u.m.position); if (dd < best) { best = dd; foe = R; } }
      if (u.c) {
        if (!arrived) u.c.play("Run", { speed: 0.7 + u.mover.v * 0.35 });
        else if (foe) { const to = scratch.copy(foe.r.position).sub(u.m.position); u.m.rotation.y = Math.atan2(to.x, to.z); u.c.play("Idle_Gun_Shoot");
          u.fireT = (u.fireT ?? Math.random()) - dt; if (u.fireT <= 0) { u.fireT = 0.35 + Math.random() * 0.4; const fwd = to.clone().setY(0).normalize();
            fxs.tracer(u.m.position.clone().add(new THREE.Vector3(0, 0.5, 0)).addScaledVector(fwd, 0.3), foe.r.position.clone().add(new THREE.Vector3(0, 0.45, 0))); if (Math.random() < 0.3) hitFoe(foe, 1); } }
        else { u.shotT -= dt; u.c.play(u.shotT < 0 && u.shotT > -1.2 ? "Idle_Gun_Pointing" : "Idle_Gun"); if (u.shotT < -1.2) u.shotT = 4 + Math.random() * 6; }
      }
      if (u.rig) {
        u.rig.update(dt, u.mover.v, foe ? shot.copy(foe.r.position).setY(foe.r.position.y + .5) : null,
          carrier ? roadHeightAt : null);
        if (u.kind !== "truck" && foe && arrived) { u.shotT -= dt; if (u.shotT <= 0) { u.shotT = 2.5 + Math.random() * 2; const muzzle = u.rig.fire(); puff(muzzle, 0xd8d0c0, 0.8, 0.3); spatial("cannon", u.m.position); const R = foe; fxs.shell(muzzle, foe.r.position.clone(), () => hitFoe(R, 3)); } }
        if (u.mover.v > 0.4 && Math.random() < dt * 6) puff(scratch.copy(u.m.position).setY(u.m.position.y + .15), 0xb8a888, 0.45, 0.15); }   // dust
      const parked = u.state === "quay" && u.path.length === 1; u.atSpot = parked && arrived && !held;   // harbour queue: hold at the spot
      // A truck leaving east is out of everyone's way past the barracks.
      if (u.state === "exit" && ((u.service || !(u.junctions & BRIDGE_MASK)) && pos.x > MUSTER.x + 2.5 || u.service && pos.x < TRACK_JUNCTION_X - 2.5)) {
        u.admitted = false;
        u.junctions = u.bridgeTicket = 0;
      }
      if (!arrived || !onRoad || held) continue;
      // The local unloading stops border the lift. Keep the section's
      // turn through unloading and the reverse trip back into its bays.
      if (u.path.length === 1 && !((u.localTrip || u.service) && u.state === "march")) {
        u.admitted = false;
        u.junctions = u.bridgeTicket = 0;
      }
      if (parked) continue;
      const reached = u.path.shift();
      if (reached === u.quayExit) u.quayExit = null;
      if (reached === u.departure) u.departure = null;
      if (reached === u.backing) u.backing = null;
      if (u.path.length) continue;
      if (u.state === "exit") { remove(i); continue; }
      if (u.state === "home" && !u.cargo) {
        u.section = null;
        u.localTrip = u.freight = false;
        u.state = "rally";
        u.path = u.approach = null;
        if (u.recruit) { u.recruit = false; squads.arrive(u); }
        continue;
      }
      if (u.service) {                    // on its stand: it keeps the gate, not the road
        u.state = "service"; u.goal = u.m.position.clone(); u.path = null;
        u.junctions = recovery.arrived(); u.bridgeTicket = 0;
        continue;
      }
      if (u.kind === "truck") {
        if (!u.n.slowDone) {
          const base = u.n;
          base.slowDone = true;
          actionCam(u.m.position);
          setTimeout(() => (base.slowDone = false), 15000);
        }
        fxs.flare(u.m.position.clone().add(new THREE.Vector3(0, .8, 0)), [0x7fe35c, 0xffc857, 0x5fe3cf][i % 3]);
      }
      puff(u.m.position.clone().add(new THREE.Vector3(0, .6, 0)), 0x7fe35c, .7, .6);
      u.state = "unload";
      if (!u.cargo) u.goal = u.m.position.clone();
      u.path = null;
      u.wait = 2.5 + Math.random() * 2;
    }
    for (const m of mixers) m.update(dt);
    let hasPC = false, hasRack = false;
    for (const r of raiders) if (!r.rise && !r.dying && !r.withdrawing) {
      if (r.pc) hasPC = true;
      else hasRack = true;
    }
    if (deployed === null ? deployments.length : !deploying) dispatchDeployment();
    muster(dt);
    squads.update(dt, engaged(), guardShot);
    evening.update(dt); recovery.update(dt, endRecovery);
    officers.update(dt); damage.update(dt); doors.update(dt);
    const cleared = harvesters.update(t, dt, occupied);
    bridgeClear = !!(occupied & ROAD_MASK) && cleared;
    command.refreshTrips();
    if (pinned) panel.refreshTrip();
    if (convoyCam.hidden === !!harvesters.active) convoyCam.hidden = !convoyCam.hidden;
    if (hauler) {
      if (keys.size || !hauler.m?.g.parent || hauler.leg === "idle" || hauler.leg === "queued") stopTracking();
      else {
        if (hauler.node) watch?.step(hauler);
        const onLift = hauler.leg === "raise" || hauler.leg === "lower";
        scratch.copy(onLift ? hauler.home : hauler.m.g.position);
        scratch.y += .36;
        target.lerp(scratch, 1 - Math.exp(-9 * rdt));
        placeCam();
      }
    }
    if (contact.hidden === hasRack) contact.hidden = !hasRack;
    if (salvage.hidden === hasPC) salvage.hidden = !hasPC;
    if (tracking) {
      if (tracking.dying || tracking.withdrawing || keys.size) stopTracking();
      else {
        scratch.copy(tracking.r.position);
        scratch.y += tracking.pc ? .31 : .65;
        target.lerp(scratch, .18);
        placeCam();
      }
    }
    // Look over the perimeter when inspecting a base. Leave the road
    // view alone when the same project is opened from a Bison.
    const atBase = pinned?.p && !inspectingTruck && !panel.crewView ? 1 : 0;
    // The director looks over it as well while a mast is under attack.
    const over = atBase || (attract && !pinned && blackout.focus?.over) || 0;
    if (apronView !== over) {
      apronView += (over - apronView) * (1 - Math.exp(-6 * rdt));
      if (Math.abs(apronView - over) < .001) apronView = over;
      if (!atBase) placeCam();
    }
    if (!attract) freeKeys(rdt); else if (!crewShot && !panel.crewView && Math.abs(yaw) > 0.001) { yaw += (0 - yaw) * Math.min(1, rdt * 1.5); placeCam(); }
    if (slowT > 0 && slowAt && !pinned && !hauler) { target.lerp(slowAt, 0.08); zoom += (8 - zoom) * 0.08; placeCam(); }
    else if (pinned?.kind) {
      target.lerp(pinned.g.position, .08); zoom += (4.2 - zoom) * .07; placeCam();
    }
    else if (panel.crewView) inspectCrew(pinned);
    else if (atBase) {
      const scale = pinned.g.scale.x;
      scratch.copy(pinned.g.position);
      scratch.z += (LOT.depth / 2 - LOT.rear) * scale;
      scratch.y += .55 * scale;
      const distance = Math.max(2.2, 5.85 * scale * Math.max(1, viewH / Math.max(1, viewW)));
      const blend = 1 - Math.exp(-4 * rdt);
      target.lerp(scratch, blend);
      zoom += (distance - zoom) * blend;
      placeCam();
    }
    else if (!pinned && !hauler && closeUp && nodes.has(closeUp)) { if (attract) { attract = false; hud.querySelector("#wr-attract").textContent = "Free camera"; } target.lerp(nodes.get(closeUp).g.position, 0.2); zoom += (+(params.get("zoom") || 6) - zoom) * 0.2; placeCam(); }
    // director: cut to the latest event (simulated cursor hovers it), otherwise tour the busiest bases
    harbourT = Math.max(0, harbourT - dt);
    // the main action wins: while a base is under attack the director holds on it (another attack takes over only when
    // clearly worse), lingers a few seconds after it ends, then goes back to its tour
    if (worst) {
      if (holdNode?.p.busyness !== "overloaded" || (worst.p.load || 0) > (holdNode.p.load || 0) * 1.5) holdNode = worst;
      holdLinger = 6;
    } else if (holdNode) { holdLinger -= dt; if (holdLinger <= 0) holdNode = null; }
    const cue = pending.length && nodes.get(pending[0].target);
    if (crewShot && (!attract || pinned || cue || holdNode || slowT > 0 || supply.active ||
        supply.notice || !crewCurrent(now))) endCrewShot();
    if (outputShot) { outputShot = false; if (attract && !pinned) { zoom = 10; yaw = 0; } }
    const recalled = segments.shot && nodes.get(segments.shot);
    if (recalled && attract && !pinned && slowT <= 0) {
      cursor.style.display = "none"; clearHover();
      const blend = 1 - Math.exp(-2.4 * rdt);
      target.lerp(recalled.g.position, blend); zoom += (8 - zoom) * blend; placeCam();
    } else if (attract && blackout.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none"; clearHover();
      const blend = 1 - Math.exp(-3 * rdt), { at, zoom: near } = blackout.focus;
      target.lerp(at, blend); zoom += (near - zoom) * blend; placeCam();
    } else if (cue && attract && !pinned && slowT <= 0) {
      cursor.style.display = "none"; clearHover();
      const blend = 1 - Math.exp(-1.6 * rdt);
      target.lerp(cue.g.position, blend); zoom += (10 - zoom) * blend; placeCam();
    } else if (attract && holdNode && !pinned && slowT <= 0) {
      target.lerp(holdNode.g.position, 0.05); zoom += (9 - zoom) * 0.04; placeCam();
      if (!hovered) { const sp = screenOf(holdNode.g.position);
        cursor.style.display = "block"; cursor.style.left = `${sp.x}px`; cursor.style.top = `${sp.y}px`; showCard(holdNode, sp); }
    } else if (attract && (supply.active || supply.notice) && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-4 * rdt);
      target.lerp(supply.active ? supply.vault.center : supply.notice.g.position, blend);
      zoom += ((supply.active ? 3.5 : 6.2) - zoom) * blend; placeCam();
    } else if (crewShot) {
      // The first pair handles the breaker, even with a handoff farther down the row.
      frameCrew(crewShot.n, aim, -1.20);
      crewShot.framed = true;
    } else if (attract && armoury.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(armoury.center, blend);
      zoom += (4.1 - zoom) * blend; placeCam();
    } else if (attract && territory.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(territory.center, blend);
      zoom += (8 - zoom) * blend; placeCam();
    } else if (attract && officers.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(officers.focus.at, blend);
      zoom += (officers.focus.zoom - zoom) * blend; placeCam();
    } else if (attract && (evening.focus || recovery.focus) && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(evening.focus?.at || recovery.focus, blend);
      zoom += ((evening.focus?.zoom || 3.2) - zoom) * blend; placeCam();
    } else if (attract && frontline.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(frontline.center, blend);
      zoom += (8 - zoom) * blend; placeCam();
    } else if (attract && wire.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-3 * rdt);
      target.lerp(wire.center, blend);
      zoom += (6 - zoom) * blend; placeCam();
    } else if (attract && workshops.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      target.lerp(workshops.focus.g.position, .07); zoom += (4.8 - zoom) * .05; placeCam();
    } else if (attract && conveyors.focus && !pinned && slowT <= 0) {
      // Cut to the open side of the line. The hall hides it from the usual corner.
      cursor.style.display = "none"; clearHover();
      ({ zoom, yaw } = conveyors.focus); target.copy(conveyors.focus.center); outputShot = true; placeCam();
    } else if (attract && harbourT > 0 && !pinned && slowT <= 0) {   // a ship has berthed: look at the harbour for a few seconds
      cursor.style.display = "none"; clearHover(); target.lerp(harbour.center, 0.04); zoom += (11 - zoom) * 0.03; placeCam();
    } else if (attract && harvesters.focus?.moving && !pinned && slowT <= 0) {
      const bay = harvesters.focus;
      cursor.style.display = "none"; clearHover();
      target.lerp(bay.dock, .06); zoom += (4.8 - zoom) * .05; placeCam();
    } else if (attract && convoys.focus && !pinned && slowT <= 0) {
      cursor.style.display = "none"; clearHover();
      target.lerp(convoys.focus.position, .065); zoom += (4.6 - zoom) * .05; placeCam();
    } else if (attract && mutter.look && !focusName && !pinned && slowT <= 0) {
      cursor.style.display = "none";
      if (!hovered) clearHover();
      const blend = 1 - Math.exp(-2.4 * rdt);
      target.lerp(territory.center, blend); zoom += (9 - zoom) * blend; placeCam();
    } else if (attract && nodes.size && !pinned && slowT <= 0) {
      let f = null;
      if (focusName && focusT > 0 && nodes.has(focusName)) {
        focusT -= dt;
        f = nodes.get(focusName);
        if (focusT <= 0) endFocus();
      }
      else { tourT -= dt; const list = tour;
        if (tourT <= 0) { tourI = (tourI + 1) % (list.length + 1); tourT = 8; if (tourI === list.length) west = frontline.lit && !west; } f = tourI === list.length ? null : list[tourI % list.length]; }
      // Every other wide shot looks west, over the front line and the machines' ground.
      const goal = f ? f.g.position : west ? frontline.view : origin, goalZoom = f ? (focusName ? 11 : 15) : west ? 22 : 30;
      target.lerp(goal, focusName ? 0.05 : 0.02); punch = Math.max(0, punch - dt * 1.5); zoom += (goalZoom - punch * 4 - zoom) * 0.03; placeCam();
      if (f && !hovered) { const sp = screenOf(f.g.position);
        cursor.style.display = "block"; cursor.style.left = `${sp.x}px`; cursor.style.top = `${sp.y}px`; showCard(f, sp); }
      else if (!f && !hovered) { cursor.style.display = "none"; clearHover(); }
    }
    // The map camera above goes on by itself, so a close-up can end at any moment.
    closeups.update(rdt, sunward.copy(sun.position).sub(sun.target.position));
    if (closeups.active && !pinned) { cursor.style.display = "none"; clearHover(); }
    minimap.draw(now);
    if (performance.now() - bcLast > 1000) { bcLast = performance.now();
      segments.tick(now);
      mutter.tick(now);
      bc.tick({ projects: displayed, weather: env.weather, observed: shown, guided:guide?.active || segments.active }); }
    fxs.update(dt);
    if ((frameN++ % 120) === 0) scene.traverse((o) => { if (seeThrough(o)) o.layers.set(1); });   // children added to groups later
    harbour.update(t, dt, envState);
    life.update(t, dt, envState, closeups.active ? 17 : zoom);   // birds fly over a close-up
    shake = Math.max(0, shake - dt * 1.8);
    if (closeups.active) {
      // Near the ground most of the picture is unlit at night: open the lens a little.
      const exposure = renderer.toneMappingExposure;
      renderer.toneMappingExposure = exposure * (1 + (closeups.shot.subject.lit ? .15 : .8) * envState.night);
      field.begin(envState, wind, rdt);
      draw(envState.night, 0);
      field.end();
      renderer.toneMappingExposure = exposure;
      return;
    }
    if (shake > 0) { camHome.copy(cam.position); cam.position.x += (Math.random() - .5) * shake; cam.position.y += (Math.random() - .5) * shake; cam.position.z += (Math.random() - .5) * shake; cam.updateMatrixWorld(); }
    draw(envState.night, Math.max(0, Math.min(1, (22 - zoom) / 14)));
    if (shake > 0) { cam.position.copy(camHome); cam.updateMatrixWorld(); }
    // The first quiet moment builds the shaders of the field camera, not its first cut.
    if (!warmed && t > 4) { warmed = true; field.warm(renderer, !direct || film ? post.composer?.renderTarget1 : null); }
  });
  function leave() {
    segments.interrupt();
    closeups.interrupt();
    command.stop();
    guide?.stop();
    stopTracking();
    radio.stop();
    if (sound.on) {
      sound.toggle();
      hud.querySelector("#wr-sound").textContent = "sound: off";
    }
  }
  const api = { update, leave,
    // The ground is shaped once. More projects than it can seat need a fresh map.
    outgrown: list => forwardNeeded(overflow(list, room)) > built,
    get stale() { return onHold; }, setView: (o) => env.setOverride(o) };
  if (window.__shipopsPreview) {
    api.outpost = outpost;
    api.fieldTour = (paint, finish) => {
      const shots = [
        ["tourbase", "Human outpost", outpost],
        ["tourcrew", "Service apron", () => {
          const site = tour.find(n => n.workers.children.length >= 2);
          if (!site) return false;
          observeCrew(site);
        }],
        ["tourbison", "Compute exchange", () => api.loadingDemo()],
        ["tourlocal", "Local refinery", () => lookAtBay(harvesters.bays.local)],
        ["tourgates", "The Gate", observeGate],
        ["tourcrossing", "River crossing", observeCrossing],
        ["tourharbour", "Freight terminal", () => api.rehearse("ship")],
        ["tourrelay", "Field relay", observeRelay],
        ["tourplant", "Machine plant", () => api.rehearse("plant")],
        ["tourreply", "Intercept", () => observe(-39.4, 1.03, 21.5, 2.94, .52)],
      ];
      let wasFolded;
      guide = createFieldTour({sound, radio, shots, say:bc.say, paint, finish() {
        foldControls(wasFolded);
        finish();
      }});
      return {
        start() {
          if (!sound.on) sound.toggle();
          hud.querySelector("#wr-sound").textContent = "sound: on";
          wasFolded = folded;
          foldControls(true);
          guide.go(0);
        },
        stop:guide.stop, step:delta => guide.go(guide.index + delta),
      };
    };
    // Isolated animation controls for the downloadable showroom. Rehearsals
    // never enter the journal, caster queue, scoreboard or any backend API.
    api.rehearse = action => {
      if (action === "runners" && barracks.picks.length) {
        observeBarracks();
        barracks.rehearse();
        return;
      }
      if (["signal","stop","reset","radio","resume"].includes(action)) {
        const site = [...nodes.values()].find(n => n.workers.children.length >= 2);
        if (site) {
          radio.drill(action);
          site.crew.rehearse(action === "resume" ? null : action);
          observeCrew(site, action !== "resume");
        }
        return;
      }
      const n = tour.find(base => base.zone === "core" && base.p.state === "active");
      if (!n) return;
      if (action === "lift") {
        followBison(harvesters.depart(n));
      } else if (action === "plant") {
        harvesters.preview(n);
        observe(-39.4, 1.03, 21.5, 3.45, .4);
      } else if (action === "ship") {
        observe(10, 1.23, 23.4, 5.1, 1.12);
        harbour.arrive(n, n.p, "rehearsal");
      } else if (action === "export") {
        observe(10, 1.23, 23.4, 5.1, 1.12);
        harbour.send(n, n.p, "rehearsal");
      } else if (action === "vault") {
        const at = supply.vault.center;
        observe(at.x, at.y, at.z, 3.1, -.046);
        supply.rehearse();
      } else if (action === "scan") {
        observe(world.gates.core.x, 1.78, ZONES.core.z + ZONES.core.d/2, 3.05, .51);
        world.defences.core.block("scan-blocked");
      } else if (action === "flight") {
        observe(HELIPAD[0], .61, HELIPAD[1], 3.1, -.82);
        life.deploy(n.g.position);
      }
    };
  }
  if (window.__shipopsPreview) api.loadingDemo = () => {
    const n = [...nodes.values()].find((n) => n.p.harness === "claude" && n.p.state === "active" && n.p.power !== "OFF");
    if (!n) return;
    const bay = harvesters.preview(n); if (bay) lookAtBay(bay);
  };
  return api;   // e.g. { hour: 21 } or { kind: "storm" }
}
