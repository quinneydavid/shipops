// The desk consumes the same sanitised snapshot as the scene. It has no API of its own.
const sections = ["Dispatches", "Runners", "Armoury", "Gate", "Retired"];
const reports = new Map([
  ["dispatch", ["Dispatches", "Dispatch received"]], ["filed", ["Dispatches", "Dispatch filed"]],
  ["golden-start", ["Armoury", "Image build started"]], ["golden-ready", ["Armoury", "Image build finished"]],
  ["golden-failed", ["Armoury", "Image build failed"]], ["retired", ["Retired", "Base retired"]],
  ["gate-refused", ["Gate", "Gate refused an operation"]], ["scan-blocked", ["Gate", "Scan blocked an operation"]],
  ["merge", ["Gate", "Pull request merged"]], ["approval", ["Gate", "Infrastructure approval recorded"]],
  ["login", ["Gate", "Login lost"]], ["login-expiring", ["Gate", "Login expiring"]],
  ["login-restored", ["Gate", "Login restored"]],
  ["vault-open", ["Gate", "Vault delivery recorded"]],
]);
const count = n => Number.isSafeInteger(n) && n >= 0;
// A building is the project's visual identity. Only the feed chooses its
// kind. The shared facilities and their operational status remain separate.
const roles = [
  ["Command", "Command post", ["command", "tower"]],
  ["Archive", "Armoured archive", ["vault"]],
  ["Hangar", "Vehicle hangar", ["garage", "hangar", "depot"]],
  ["Observatory", "Sensor station", ["dome", "lab"]],
  ["Hydro", "Compute hall", ["factory"]],
];
const buildings = new Map();
for (const [model, label, kinds] of roles) {
  const role = {model, label};
  for (const kind of kinds) buildings.set(kind, role);
}
export function buildingRole(kind) {
  return buildings.get(kind) ?? buildings.get("factory");
}

// Visual phases subdivide ShipOps' existing 0–60 construction range.
// Missing readings cannot establish a completed frame or a new checklist event.
export function constructionPercent(p) {
  if (p.parked || !["Idea", "VM up", "Building"].includes(p.stage)) return null;
  return Math.min(60, Math.max(0, p.percent ?? 0));
}

export function constructionLabel(p) {
  const percent = constructionPercent(p);
  if (percent == null) return null;
  if (!percent) return "Foundation";
  if (percent <= 27) return "Steel frame";
  if (percent < 46) return "Ground floor";
  if (percent < 50) return "Deck removal";
  if (percent < 60) return "Roof assembly";
  return "Full height";
}

export function baseOffline(p) {
  return p.power === "OFF" || p.state === "cold" || p.parked === true;
}

// A waiting session is part of the total. Never infer zero waiting from
// a missing check or turn inconsistent counts into a request for the owner.
export function agentShift(p) {
  if (!p || baseOffline(p) ||
      !count(p.agents) || !count(p.agents_waiting) || p.agents_waiting > p.agents) return null;
  return {working:p.agents - p.agents_waiting, waiting:p.agents_waiting};
}

const slug = name => typeof name === "string" && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}$/.test(name);
const note = text => `<p class="none">${text}</p>`;
const button = (key, text, state = "") => `<button type="button" data-desk="${key}" ${state}>${text}</button>`;
const card = (title, content) => `<section><h3>${title}</h3>${content}</section>`;
const base = p => button("project/" + p.name, p.name);
const field = (label, n) => count(n) ? `<div><dt>${label}</dt><dd>${n}</dd></div>` : "";
const records = (rows, render, empty) => !Array.isArray(rows) ? note("No current reading.") :
  rows.map(render).join("") || note(empty);
const states = new Map([["waiting-owner", "Waiting for owner"], ["open", "Open"], ["taken", "Taken"]]);
const platforms = new Map([["linux", "Linux"], ["macos", "macOS"], ["windows", "Windows"]]);
// Use only the launcher evidence projected by tv.event. Never display a job
// title, project name, runner label or arbitrary event text here.
export function jobReport(event) {
  const start = event?.type === "ci-job-start";
  if ((!start && event?.type !== "ci-job-end") || !platforms.has(event.platform) ||
      !count(event.unit) || event.unit === 0 || typeof event.id !== "string" || !event.id) return null;
  const title = platforms.get(event.platform) + " · VM #" + event.unit +
    (start ? " · Job started" : " · Job finished");
  return { start, title };
}

const images = new Map([["building", "Building"], ["testing", "Testing"], ["ready", "Ready"], ["failed", "Failed"]]);

// The registry returns the newest image first. A current shift takes precedence
// over terminal records still retained for rollback.
export function goldenStatus(rows) {
  if (!Array.isArray(rows)) return null;
  const row = rows.find(r => r.state === "building" || r.state === "testing") ||
    rows.find(r => images.has(r.state));
  return images.get(row?.state) || null;
}

function dispatches(projects, ago) {
  // Requests, the Needs you total and open approvals may overlap. Keep them separate.
  return projects.map(p => {
    const items = (p.dispatches || []).filter(d => count(d.id) && states.has(d.state)).sort((a, b) => a.created - b.created);
    const waiting = agentShift(p)?.waiting;
    if (!items.length && !(p.needs_count > 0 || p.prs_waiting > 0 || waiting > 0)) return "";
    const counts = field("Needs you", p.needs_count) + field("PR approvals pending", p.prs_waiting) +
      field("Agents awaiting input", waiting);
    return card(base(p), (counts ? `<dl>${counts}</dl>` : "") + items.map(d => {
      const age = d.created > 0 && Number.isFinite(d.created) ? " · " + ago(d.created) : "";
      return `<p class="${d.state === "waiting-owner" ? "wait" : ""}">#${d.id} · ${states.get(d.state)}${age}</p>`;
    }).join(""));
  }).join("") || note("No pending dispatches or decisions reported.");
}

function queueAge(p) {
  const seconds = p.oldest_queued_age_s;
  if (!count(seconds) || !count(p.queued) || !p.queued) return "";
  const minutes = Math.floor(seconds / 60);
  const duration = minutes >= 60 ? Math.floor(minutes / 60) + "h " + minutes%60 + "m" :
    minutes ? minutes + "m " + seconds%60 + "s" : seconds + "s";
  return `<div><dt>Oldest queued job age</dt><dd>${duration}</dd></div>`;
}

function pool(p) {
  if (!platforms.has(p.platform) || !count(p.id)) return "";
  // Managed pools count VMs, including those preparing. Scale sets report runner and job totals.
  const metrics = count(p.slots)
    ? field("VM slots", p.slots) + field("Busy VMs", p.busy) + field("Warm VMs", p.warm) + field("Starting VMs", p.starting)
    : field("Online runners", p.online) + field("Busy runners", p.busy) + field("Runner limit", p.max) +
      field("Queued jobs", p.queued) + field("Confirmed jobs running", p.confirmed_running) + queueAge(p);
  const units = (p.units || []).filter(u => count(u.id) && ["running", "preparing"].includes(u.state));
  const queue = (p.waiting || []).filter(count);
  const partial = count(p.waiting_total) && p.waiting_total > queue.length;
  return card(`${platforms.get(p.platform)} · Pool ${p.id}`,
    (metrics ? `<dl>${metrics}</dl>` : note("No capacity reading.")) +
    units.map(u => `<p>VM #${u.id} · ${u.state}</p>`).join("") +
    (partial ? `<p class="wait">${p.waiting_total} queued VM requests · ${queue.length} listed</p>` : "") +
    (queue.length ? `<p class="wait">Queued requests · #${queue.join(", #")}</p>` : ""));
}

const login = new Map([["needs_login", "Sign in required"], ["wrong_auth", "Wrong sign-in method"],
  ["renew_soon", "Renew soon"], ["unreachable", "Check unreachable"]]);
export function loginLabel(status) {
  return login.get(status) ?? (status === "ok" ? "Connected" : status);
}

const SECURITY = [["alerts", "Serious alerts"], ["probes", "Refused logins"], ["fence", "Firewall blocks"]];
function security(readings) {
  const now = Date.now() / 1000, rows = SECURITY.filter(([k]) => count(readings?.[k]?.count) && readings[k].valid_until > now);
  return rows.length ? note("Security events · 5 min") + "<dl>" + rows.map(([k, title]) => field(title, readings[k].count)).join("") + "</dl>" : "";
}

function gate(projects, health, unassigned, readings) {
  const status = (label, ok) => `<div><dt>${label}</dt><dd>${ok === true ? "Healthy" : ok === false ? "Check failed" : "Unreported"}</dd></div>`;
  return `<dl>${status("Gate", health?.gate)}${status("Vault", health?.vault)}</dl>` +
    (count(unassigned) ? note("Unassigned WAF blocks · 5 min · ≈ " + unassigned) : "") +
    security(readings) +
    button("vault", "View vault") +
    projects.filter(p => login.has(p.login) || (count(p.prs_waiting) && p.prs_waiting)).map(p =>
      card(base(p), (login.has(p.login) ? `<p>Login · ${login.get(p.login)}</p>` : "") +
        `<dl>${field("PR approvals pending", p.prs_waiting)}</dl>`)).join("");
}

export function createDesk(ago) {
  let snapshot = null;
  const recent = [], seen = new Set();
  function refreshProjects(projects) {
    if (snapshot) snapshot.projects = projects.filter(p => slug(p.name));
  }
  function sync(projects, events, environment, operations, expires) {
    snapshot = {health:environment.health, operations, expires,
      unassigned:environment.unassigned_blocks, until:environment.unassigned_valid_until, security:environment.security};
    refreshProjects(projects);
    for (const event of events) {
      if (!event?.id || seen.has(event.id)) continue;
      const job = jobReport(event);
      if (!job && !reports.has(event.type)) continue;
      seen.add(event.id);
      if (seen.size > 256) seen.delete(seen.values().next().value);
      if (job) recent.unshift({ section:"Runners", title:job.title, name:"" });
      else {
        const [section, title] = reports.get(event.type);
        recent.unshift({ section, title, name: slug(event.project) ? event.project : "" });
      }
      if (recent.length > 32) recent.pop();
    }
  }
  function expire(now) {
    if (!snapshot) return false;
    if (now < snapshot.expires) {
      const late = SECURITY.find(([k]) => snapshot.security?.[k] && !(Date.now()/1000 < snapshot.security[k].valid_until));
      if (late) { const { [late[0]]: gone, ...rest } = snapshot.security; snapshot.security = rest; return true; }
      if (snapshot.unassigned == null || !(Date.now()/1000 >= snapshot.until)) return false;
      delete snapshot.unassigned;
      return true;
    }
    snapshot = null;
    return true;
  }
  function render(section, name) {
    const nav = sections.map(s => button(s, s, `aria-pressed="${s === section}"`)).join("");
    let body = note("Waiting for a current feed reading.");
    const archive = snapshot?.operations.retired;
    const selected = slug(name) && archive?.includes(name) ? name : null;
    if (snapshot) {
      const { projects, health, operations } = snapshot;
      switch (section) {
        case "Dispatches": body = dispatches(projects, ago); break;
        case "Runners":
          body = note("Each barracks shows up to six identified VMs at the workstations. Trucks in the yard behind it are queued requests, one truck each, up to thirty per platform. The sign gives the total. Cyan flashes mark job starts. Gold marks a finish of any outcome.") +
            records(operations.pools, pool, "No runner pools reported.");
          break;
        case "Armoury": {
          const state = goldenStatus(operations.golden_images);
          const tone = state === "Failed" ? "alert" : state === "Ready" ? "tone-ok" : "warm";
          body = button("armoury", "View armoury") + (state ?
            `<div class="chips"><span class="chip ${tone}">${state}</span></div>` : "") +
            "<h3>Golden images</h3>" + records(operations.golden_images, image => {
              if (!images.has(image.state)) return "";
              const age = Number.isFinite(image.created) && image.created > 0 ? " · created " + ago(image.created) : "";
              return `<p>${images.get(image.state)}${age}</p>`;
            }, "No golden images reported.");
          break;
        }
        case "Gate": body = gate(projects, health, snapshot.unassigned, snapshot.security); break;
        case "Retired":
          body = selected ? card(selected, "<p>Retired base</p>" + button("archive", "All retired bases")) :
            records(archive, n => slug(n) ? `<p>${button("retired/" + n, n)}</p>` : "", "No retired bases reported.");
          break;
      }
    }
    const log = recent.filter(r => r.section === section && (!selected || r.name === selected))
      .map(r => `<p>${r.title}${r.name ? " · " + r.name : ""}</p>`).join("");
    return `<div class="desk"><div role="group" aria-label="Operations sections">${nav}</div>${body}` +
      (log ? card("Recent reports this session", log) : "") + "</div>";
  }
  return { sync, refreshProjects, expire, render };
}

const awaitingDispatch = "Awaiting dispatch";

// Describe the visible trip. A trip can cover several readings, so it
// cannot tell us the quantity carried or how many tokens are left.
export function tripStatus(h) {
  if (h.resetting) return "Waiting for breaker";
  if (h.atCrossing && !(h.leg === "out" && h.blocked))
    return h.cargo ? "Waiting at crossing · loaded" : "Waiting at crossing · empty";
  if (h.awaitingRoad) return h.cargo ? "Waiting for road · loaded" : "Waiting for road · empty";
  switch (h.leg) {
    case "queued": return h.dispatchWait || awaitingDispatch;
    case "raise": return h.blocked ? "Lift paused" : "Lift rising";
    case "out": return h.blocked ? "Pickup on hold" : "Outbound";
    case "align": return h.blocked ? "Pickup on hold" : "Docking";
    case "harvest": return h.blocked ? "Loading paused" : "Loading";
    case "cancel": return "Cancelling pickup";
    case "reverse": return h.stow ? "Returning to lift" : "Leaving with cargo";
    case "back": return h.stow ? "Returning to lift" : h.cargo ? "Returning with cargo" : "Returning empty";
    case "unload": return "Unloading";
    case "secure": return "Securing cargo";
    case "lower": return h.stow ? "Lowering with cargo" : "Lift descending";
  }
}

// Both views bind once per snapshot. Between polls the scene can dispatch,
// pause or park a truck. Leave focus and text alone on unchanged frames.
export function createTripReadout(row, {title, detail, follow, next}) {
  let shownStatus, shownQueueSize, shownPending, slot;
  return h => {
    const status = h && tripStatus(h);
    const queued = h?.leg === "queued";
    const waiting = queued && !h.resetting ? h.bay.queue.length : 0;
    const pending = !!h?.pending && !queued;
    // A departure and an arrival can leave the queue length unchanged.
    if (status === shownStatus && waiting === shownQueueSize && pending === shownPending &&
        (waiting < 2 || h.bay.queue[slot] === h)) return;
    shownStatus = status;
    shownQueueSize = waiting;
    shownPending = pending;
    row.hidden = !h;
    if (!h) return;
    title.textContent = h.bay.key === "local" ? "Bison · Local GPU" : "Bison · Exchange";
    if (waiting > 1) {
      slot = h.bay.queue.indexOf(h);
      detail.textContent = status === awaitingDispatch ? `Queue position ${slot+1} of ${waiting}` :
        `${slot+1} of ${waiting} · ${status}`;
    } else detail.textContent = status;
    if (follow) follow.hidden = queued;
    if (next) next.hidden = !pending;
  };
}
