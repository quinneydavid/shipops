// One visible worker per measured agent session, up to four paired stations.
// All positions are local to the apron and move with the project.
import * as THREE from "/static/vendor/three.module.min.js";
import { SupplyHold, stoppage } from "/static/js/supply.js";
import { agentShift } from "/static/js/operations.js";
import { character } from "/static/js/models.js";

const QUICK = {speed:1.25}, URGENT = {speed:1.65}, NORMAL = {speed:1};
const RADIO = {fade:.17}, RESET = {fade:.11, once:true}, LAND = {fade:.18, once:true};
const BREAKER_CLOSE = 1.65;
// Keep the tool clear of the housing, even as its operator turns to
// raise the alarm. Only step up to the breaker for a reset.
const BREAKER_Z = 2.78, SERVICE_Z = BREAKER_Z + .16;
// The Blender land clip levels the hull and stows the clamp. The skids
// sit .262 m below its pivot and touch the apron strips at frame 19.
const PAD_HEIGHT = .060 - .045 - (.76 - .262)*.55;
function land(w, u, dt) {
  if (u.c.current !== u.c.actions.land) {
    u.startX = w.position.x;
    u.startY = w.position.y;
    u.startYaw = w.rotation.y;
  }
  const action = u.c.play("land", LAND);
  // Mixer updates follow the crew tick. Finish centring over the rails
  // before descending the last few centimetres. The fans coast to rest.
  const t = action.time + dt;
  const align = THREE.MathUtils.smoothstep(t, 0, .55);
  w.position.x = THREE.MathUtils.lerp(u.startX, u.station, align);
  w.rotation.y = THREE.MathUtils.lerp(u.startYaw, Math.PI, align);
  w.position.y = THREE.MathUtils.lerp(u.startY, PAD_HEIGHT, THREE.MathUtils.smoothstep(t, .15, .75));
}

const indications = new Map();
function indicator(colour) {
  if (!indications.has(colour)) indications.set(colour, new THREE.MeshStandardMaterial({
    name: "Supply status", color: colour || 0x263537, emissive: colour, emissiveIntensity: 1.65,
  }));
  return indications.get(colour);
}

// The drone and console share the same code and palette. Keep the
// drone's blue identification lamps on their original Blender material.
function signals(rig) {
  const lamps = [];
  rig.traverse(o => { if (o.material?.name === "Supply status") lamps.push(o); });
  return {lamps, colour:-1};
}

// The Blender exports share pivots and material slots. Swap only the
// geometry so a camera cut keeps the pose, team paint and live lamps.
function crewDetail(body, mid, near) {
  if (!mid && !near) return null;
  const meshes = [], levels = [[], [], []];
  body.traverse(o => {
    if (!o.isMesh) return;
    const medium = mid?.scene.getObjectByName(o.name)?.geometry ?? o.geometry;
    meshes.push(o);
    levels[0].push(o.geometry);
    levels[1].push(medium);
    levels[2].push(near?.scene.getObjectByName(o.name)?.geometry ?? medium);
  });
  let current = 0;
  return level => {
    if (current === level) return;
    current = level;
    for (let i=0; i<meshes.length; i++) meshes[i].geometry = levels[level][i];
  };
}

function station(models, consoles, x) {
  if (!models.interlock) return null;
  const rig = models.interlock.scene.clone(true);
  rig.position.set(x, 0, BREAKER_Z);
  rig.rotation.y = Math.PI;
  rig.scale.setScalar(models.worker.scale);
  const lever = rig.getObjectByName("Lever");
  lever.rotation.x = -.185;
  consoles.add(rig);
  return {rig, lever, ...signals(rig)};
}

export function createCrew(models, mixers, cue, supply = new SupplyHold()) {
  const workers = new THREE.Group(), consoles = new THREE.Group();
  workers.position.y = consoles.position.y = .045;
  consoles.name = "Service interlocks";
  let phase = "work", mode = "work", clock = 0, resetTime = 0, awaiting = "";
  let practice = null, decision = false, called = false, working = 0;
  function sync(p, needs, events, observed) {
    const shift = agentShift(p);
    const count = shift ? Math.min(8, p.agents) : 0;
    // Under the eight-rig cap, keep at least one waiting session visible.
    working = shift ? Math.min(shift.working, count - (shift.waiting ? 1 : 0)) : 0;
    while (workers.children.length < count) {
      const index = workers.children.length, drone = index % 2 === 0;
      const c = character(models, drone ? "courier" : "worker", p.owner_tone === "violet" ? 0xb39bff : 0xffd27a);
      if (!c) break;
      const w = c.root, x = -1.83 + Math.floor(index/2)*1.22;
      w.position.set(x, 0, drone ? 1.91 : SERVICE_Z);
      w.rotation.y = Math.PI;
      w.userData = {c, drone, project:p.name, station:x, direction:1, wait:index*.22,
        detail:crewDetail(w.children[0], drone ? models.courierMid : null, drone ? models.courierHero : models.workerHero),
        panel:drone ? signals(w) : station(models, consoles, x)};
      mixers.add(c.mixer);
      workers.add(w);
    }
    while (workers.children.length > count) {
      const w = workers.children[workers.children.length-1];
      mixers.delete(w.userData.c.mixer);
      if (w.userData.panel?.rig) consoles.remove(w.userData.panel.rig);
      workers.remove(w);
    }

    const current = stoppage(p);
    if (needs && !decision && mode === "work") clock = 0;
    decision = !!needs;
    const spent = events.some(e => e.project === p.name && e.type === "harvest" && e.amount > 0);
    const recovered = supply.update(p, spent, observed);
    const local = p.provider === "local";
    // Losing the report after a confirmed recovery withdraws the caption.
    // The engineer must still close the breaker before the lift can move.
    if (working < 2 || supply.held || supply.changed) resetTime = 0;
    if (recovered && working >= 2 && events.some(e => e.project === p.name &&
        (local ? e.type === "local-restored" : e.type === "quota-reset" || e.type === "limit-cleared"))) {
      // Two observations can arrive before the next frame. Start a full
      // stroke even when the renderer never left the previous reset.
      resetTime = 3;
      clock = 0;
    }
    phase = current ? "stop" : supply.held ? "unknown" :
      p.pressure === "critical" ? "signal" : p.pressure === "low" ? "low" : "work";
    // A stopped lift or crane still needs an explanation when the VM
    // reading expires, or every measured session is waiting on a human.
    awaiting = supply.held ? supply.pendingChecks(p) : "";
  }

  function update(dt, zoom = Infinity, focusX = 0, focusZ = 0) {
    const next = practice || (resetTime > 0 ? "reset" : phase);
    if (next !== mode) {
      mode = next;
      clock = 0;
      called = false;
      if (working && (mode === "signal" || (mode === "stop" && working === 1)))
        cue?.("warning");
    }
    // A looping gesture is still one call for this interruption or decision.
    if (workers.children.length < 2 || (mode === "work" && !decision)) called = false;
    const previous = clock;
    clock += dt;
    if (resetTime > 0) resetTime = Math.max(0, resetTime-dt);
    if (practice === "reset" && clock >= 3) practice = null;
    const halted = mode === "stop" || mode === "unknown" || (mode === "reset" && clock < BREAKER_CLOSE);
    const pace = mode === "signal" ? URGENT : mode === "low" ? QUICK : NORMAL;
    const handoff = !practice && working < workers.children.length;
    const caller = handoff ? working + (working % 2 === 0 ? 1 : 0) : 1;
    const colour = mode === "stop" ? 0xff2110 : mode === "signal" ? (clock % .92 < .64 ? 0xff7409 : 0x542000) :
      mode === "low" ? 0xe28200 : mode === "reset" ? (clock < BREAKER_CLOSE ? 0xff9216 : 0x0ae6ae) :
      mode === "unknown" ? 0 : (decision && !handoff) || mode === "radio" ? 0x56cdff : 0;
    for (let i=0; i<workers.children.length; i++) {
      const wk = workers.children[i], u = wk.userData;
      // Measure from the fixed station so a drone never changes detail
      // just because its rotors or landing skids moved across the boundary.
      if (u.detail) {
        const dx = focusX - u.station, dz = focusZ - wk.position.z;
        const dist2 = dx*dx + dz*dz;
        u.detail(zoom < 2.5 && dist2 < 4 ? 2 : zoom < 7 && dist2 < 36 ? 1 : 0);
      }
      const waiting = handoff && i >= working;
      const idle = waiting || halted;
      const panel = u.panel;
      const light = waiting ? 0x56cdff : colour;
      if (panel && panel.colour !== light) {
        panel.colour = light;
        const lamp = indicator(light);
        for (let j=0; j<panel.lamps.length; j++) panel.lamps[j].material = lamp;
      }
      if (u.drone) {
        if (idle) { land(wk, u, dt); continue; }
        // Somebody is walking underneath (footmen.js).
        const above = u.above > 0;
        if (above) u.above -= dt;
        wk.position.y = THREE.MathUtils.damp(wk.position.y, above ? .8 : .38, above ? 6 : 3, dt);
        if (u.wait > 0) { u.wait -= dt; u.c.play("Interact", NORMAL); continue; }
        const dx = u.station + .19 * u.direction - wk.position.x;
        const there = Math.abs(dx) <= .56 * dt * pace.speed;
        wk.position.x += there ? dx : .56 * dt * pace.speed * u.direction;
        wk.rotation.y = THREE.MathUtils.damp(wk.rotation.y, there ? Math.PI : Math.PI-u.direction*1.3, 8, dt);
        u.c.play(there ? "Interact" : "Walk", there ? NORMAL : pace);
        if (there) { u.direction *= -1; u.wait = 2 + Math.random()*4; }
        continue;
      }
      // A waiting engineer calls for input. Only an active engineer can
      // signal a shortage or operate the breaker when supply returns.
      const lead = i === 1 && !waiting;
      const radio = (lead && (mode === "radio" || (mode === "stop" && clock % 9 < 3.5))) ||
        (i === caller && decision && !practice && mode === "work" && clock % 13 < 3.5);
      const signal = lead && mode === "signal" && clock % 6 < 2.5;
      const face = signal || radio;
      wk.rotation.y = THREE.MathUtils.damp(wk.rotation.y, face ? 2.85 : Math.PI, 7, dt);
      let stance = SERVICE_Z;
      if (mode === "reset" && !waiting) {
        const act = u.c.play("reset", RESET);
        // play() reuses the active clip. Rewind it on a new stroke and
        // bring engineers joining mid-stroke up to the same point.
        if (act && (previous === 0 || act.time === 0)) {
          act.time = previous;
          act.paused = false;
        }
        // At full travel the lever is spring-loaded back to its rest stop.
        if (panel && act) {
          const t = act.time + dt;
          const reach = THREE.MathUtils.smoothstep(t, .35, .72) - THREE.MathUtils.smoothstep(t, 1.77, 2.17);
          stance = THREE.MathUtils.lerp(SERVICE_Z, BREAKER_Z, reach);
          if (lead && act.time < 1.5 && t >= 1.5) cue?.("breaker");
          panel.lever.rotation.x = -.185 - 1.875 * THREE.MathUtils.smoothstep(t,.75,1.5)
            * (1-THREE.MathUtils.smoothstep(t,1.72,2.22));
        }
      } else {
        if (panel) panel.lever.rotation.x = -.185;
        if (radio && !called) { called = true; cue?.("radio"); }
        if (signal || radio) u.c.play(signal ? "signal" : "radio", RADIO);
        else if (idle) u.c.play("idle", NORMAL);
        else u.c.play("Interact", pace);
      }
      // A shift change or renewed stop can interrupt the pull.
      wk.position.z += THREE.MathUtils.clamp(stance - wk.position.z, -dt, dt);
    }
    // Keep the site on the same breaker timing as the drones, including
    // when a stale probe removes the visible crew during a supply hold.
    return supply.held || halted;
  }
  return {workers, consoles, supply, sync, update, get mode() { return mode; },
    // A measured reset begins at sync, before the first animation step.
    // A rehearsal alone never delays a real order.
    get resetting() { return resetTime > 0 && (mode !== "reset" || clock < BREAKER_CLOSE); },
    // Only a measured working session can perform a supply response.
    get response() { return !working || practice ? null : resetTime > 0 ? "reset" : phase; },
    get held() { return supply.held; },
    get awaiting() { return awaiting; },
    get standby() { return working && phase === "unknown" ? awaiting : ""; },
    // Frame the handoff alongside a working station when one is available.
    get focusX() {
      const station = workers.children[working]?.userData.station;
      return station == null ? -1.20 : Math.max(-1.20, station - .61);
    },
    rehearse(action) { practice = action; clock = 0; } };
}
