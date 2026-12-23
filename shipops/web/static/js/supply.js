// A vault opening is a confirmed delivery. Authentication is a separate reading.
// A single map overlay traces the selected link so the terrain remains legible.
import * as THREE from "/static/vendor/three.module.min.js";
import { baseOffline } from "/static/js/operations.js";
import { loginCut, probeDeadline } from "/static/js/fielddesk.js";

export function stoppage(p) {
  if (p.provider === "local") return p.local_available === false ? "local" : null;
  if (loginCut(p)) return "login";
  if (p.rate_limited === true) return "limit";
  return p.pressure === "empty" ? "empty" : null;
}

// A pending check keeps work on hold without raising a fresh alarm.
export function supplyLamp(p) {
  if (stoppage(p)) return 0xff3b2c;
  if (p.pressure === "critical") return 0xff7409;
  return p.pressure === "low" ? 0xffae19 : 0;
}

export function pickupBlocked(p) {
  return !!stoppage(p) || !!p.supply_pending?.length || baseOffline(p);
}

// Remember when an exhausted window was measured, even if the next
// poll skips straight past its deadline. Older feeds can omit deadlines.
function quotaHold(p, observed, key, previous, now) {
  const window = p.quota?.[key];
  if (window) return window.used_percentage === 100 ? probeDeadline(p.quota_at) : 0;
  let until = previous;
  if (p.quota_clear_until?.[key] > now) until = 0;
  if (p.supply_pending?.includes(key)) until = p.quota_hold_until?.[key] ?? Infinity;
  if (observed?.quota?.[key]?.used_percentage === 100) until = probeDeadline(observed.quota_at);
  return until > now ? until : 0;
}

// Updated on polls and reading expiry. Login, limit, quota and GPU checks have
// separate clocks. Losing one reading never clears a different interruption.
export class SupplyHold {
  held = false;

  // A reset can remove the window from the displayed project before
  // its last measured zero ages out, including during the TV delay.
  get quotaDeadline() {
    return Math.min(this.shortUntil || Infinity, this.weeklyUntil || Infinity);
  }

  // A current stop can coexist with a different check that went
  // missing. Only list the unresolved readings, never the live alarms.
  pendingChecks(p) {
    const labels = [];
    if (this.login && !loginCut(p)) labels.push("Login");
    if (this.limit && p.rate_limited !== true) labels.push("Rate limit");
    if (this.local && p.local_available !== false) labels.push("Local GPU");
    if (this.shortUntil && !p.quota?.five_hour) labels.push("Five-hour quota");
    if (this.weeklyUntil && !p.quota?.seven_day) labels.push("Seven-day quota");
    if (this.empty && (!p.pressure || p.rate_limited)) labels.push("Quota");
    return labels.join(" · ");
  }

  update(p, spent, observed) {
    this.changed = this.provider !== p.provider || this.harness !== p.harness;
    this.provider = p.provider;
    this.harness = p.harness;
    const wasHeld = this.held && !this.changed;
    let quiet = false;
    // Spend during a stop cannot clear a different, missing check.
    if (this.changed || (spent && !pickupBlocked(p))) {
      this.login = this.limit = this.local = this.empty = false;
      this.shortUntil = this.weeklyUntil = 0;
    }
    // A new viewer may have missed the stop. These are unresolved checks,
    // never live alarms. Current readings below still resolve independently.
    const pending = p.supply_pending;
    if (Array.isArray(pending)) {
      if (p.provider === "local") {
        if (pending.includes("local_gpu")) this.local = true;
      } else {
        if (pending.includes("login")) this.login = true;
        if (pending.includes("rate_limit")) this.limit = true;
      }
    }
    // A stop can expire in transit or during the TV lead-in. Remember only
    // failed checks that were valid at observation. An expired all-clear
    // cannot resolve an earlier stop or trigger a recovery animation.
    if (observed) {
      if (observed.provider === "local") {
        if (observed.local_available === false) this.local = true;
      } else {
        if (loginCut(observed)) this.login = true;
        if (observed.rate_limited === true) this.limit = true;
      }
    }
    if (p.provider === "local") {
      if (p.local_available != null) this.local = !p.local_available;
    } else {
      if (loginCut(p)) this.login = true;
      else if (p.login === "ok" || p.login === "renew_soon") this.login = false;
      else if (p.login_idle && this.login) { this.login = false; quiet = true; }   // nobody waits for it: no recovery
      if (p.rate_limited != null) this.limit = p.rate_limited;
      const now = Date.now()/1000;
      this.shortUntil = quotaHold(p, observed, "five_hour", this.shortUntil, now);
      this.weeklyUntil = quotaHold(p, observed, "seven_day", this.weeklyUntil, now);
      // Pressure-only observations have no individual window to track.
      if (p.pressure && !p.rate_limited)
        this.empty = p.pressure === "empty" && !this.shortUntil && !this.weeklyUntil;
    }
    this.held = !!(this.login || this.local || this.limit || this.empty || this.shortUntil || this.weeklyUntil);
    return wasHeld && !this.held && !quiet;
  }
}

export const VAULT = { x: -20, z: 25.5 };
const LOST = 0xff3725, RENEW = 0xffb121, READY = 0x48ffcc;
const SEGMENTS = 64;
export function linkColor(login) {
  if (login === "needs_login" || login === "wrong_auth") return LOST;
  if (login === "renew_soon") return RENEW;
  return login === "ok" ? READY : 0;
}

export function createSupply(scene, model) {
  const g = model?.scene.clone(true) || new THREE.Group();
  g.position.set(VAULT.x, -.12, VAULT.z);
  g.rotation.y = .46;
  g.scale.setScalar(.385);
  g.userData.vault = true;
  scene.add(g);
  const mast = g.position.clone(); mast.y += 6.39 * g.scale.x;
  const center = g.position.clone(); center.y += .89;
  const mixer = new THREE.AnimationMixer(g);
  const actions = (model?.clips || []).map(clip => mixer.clipAction(clip).setLoop(THREE.LoopOnce, 1));
  const lamps = new Set();
  g.traverse(o => { if (o.material?.name === "Vault signal") lamps.add(o.material); });
  const vault = { g, center, kind: "vault", title: "Supply vault", status: "Unreported" };
  const seen = new Set();
  let remaining = 0, pending = 0, health, deadline = 0, notice = null, until = 0;
  const duration = Math.max(0, ...actions.map(a => a.getClip().duration));
  function lights() {
    vault.status = remaining ? "Delivery" : health === true ? "Healthy" : health === false ? "Check failed" : "Unreported";
    for (const m of lamps) {
      m.emissive.setHex(remaining ? RENEW : health === true ? READY : health === false ? LOST : 0);
      m.emissiveIntensity = remaining ? 4 : 1;
    }
  }
  function next() {
    if (!pending || !duration) return;
    for (const action of actions) action.reset().play();
    remaining = duration;
    pending--;
  }
  function clear() {
    mixer.stopAllAction();
    deadline = remaining = pending = until = 0;
    health = notice = null;
    lights();
  }
  function sync(events, environment, expires) {
    const now = performance.now();
    deadline = expires;
    health = environment.health?.vault;
    for (const event of events) {
      if (!event.id || seen.has(event.id)) continue;
      if (event.type !== "vault-open" && event.type !== "login" && event.type !== "login-expiring" && event.type !== "login-restored") continue;
      seen.add(event.id);
      if (seen.size > 256) seen.delete(seen.values().next().value);
      if (event.type === "vault-open") pending++;
      else { notice = event; until = now + 7000; }
    }
    if (deadline <= now) { clear(); return; }
    if (!remaining) next();
    lights();
  }

  const geometry = new THREE.BufferGeometry();
  const vertices = new THREE.BufferAttribute(new Float32Array(SEGMENTS * 6), 3);
  vertices.setUsage(THREE.DynamicDrawUsage);
  geometry.setAttribute("position", vertices);
  const line = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({
    transparent: true, depthWrite: false, toneMapped: false,
  }));
  line.frustumCulled = false;
  line.visible = false;
  scene.add(line);
  const tip = new THREE.Vector3();
  const view = { line, vault, picks: model ? [g] : [], active: false, fresh: false, notice: null, sync, update };
  function update(dt, now, nodes, selected) {
    if (deadline && deadline <= now) clear();
    if (remaining) {
      mixer.update(dt);
      remaining = Math.max(0, remaining - dt);
      if (!remaining) { mixer.stopAllAction(); next(); lights(); }
    }
    view.fresh = deadline > now;
    view.active = remaining > 0;
    const reported = until > now && notice ? nodes.get(notice.project) : null;
    const expected = notice?.type === "login" ? LOST : notice?.type === "login-expiring" ? RENEW : READY;
    view.notice = reported && linkColor(reported.p.login) === expected ? reported : null;
    const n = selected || view.notice;
    const color = view.fresh && n?.p ? linkColor(n.p.login) : 0;
    line.visible = !!(color && model && (color !== READY || selected || notice?.type === "login-restored"));
    if (!line.visible) return;
    // Red ends stay disconnected. Amber dashes move slowly, teal reaches the mast.
    n.site.antenna(tip);
    const lift = Math.min(8, 2 + mast.distanceTo(tip) * .12);
    line.material.color.setHex(color);
    line.material.opacity = color === LOST ? .61 + .32 * Math.sin(now * .007) : .85;
    const phase = color === LOST ? 0 : (now * (color === RENEW ? .002 : .006)) % 1;
    let index = 0;
    for (let i = 0; i < SEGMENTS; i++) {
      if (color === LOST && i > 18 && i < SEGMENTS - 19) continue;
      for (let side = 0; side < 2; side++) {
        const u = Math.min(1, (i + phase + side * .69) / SEGMENTS);
        vertices.setXYZ(index++, mast.x + (tip.x - mast.x) * u,
          mast.y + (tip.y - mast.y) * u + lift * 4 * u * (1-u), mast.z + (tip.z - mast.z) * u);
      }
    }
    vertices.needsUpdate = true;
    geometry.setDrawRange(0, index);
  }
  if (globalThis.__shipopsPreview) view.rehearse = () => {
    if (remaining) return;
    pending = 1; next(); lights();
  };
  return view;
}
