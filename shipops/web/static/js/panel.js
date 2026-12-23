// Read-only War Room inspection. All displayed records come from /api/tv/feed.
import { exhaustedQuota, loginCut, probeExpired, quotaPercent, quotaReadings } from "/static/js/fielddesk.js";
import { icon } from "/static/js/icons.js";
import { agentShift, baseOffline, buildingRole, constructionLabel, createDesk, createTripReadout, loginLabel } from "/static/js/operations.js";
const edgeSources = new Map([["firewallCustom", "Custom rules"], ["firewallManaged", "Managed rules"],
  ["ratelimit", "Rate limiting"], ["l7ddos", "HTTP DDoS protection"], ["botFight", "Bot protection"],
  ["bic", "Browser integrity"]]);
const STAGES = ["Idea", "VM up", "Building", "PR open", "Deployed", "Public"];   // same order as the API
const css = `
.pp{position:absolute;z-index:6;right:12px;top:64px;width:320px;max-height:calc(100% - 140px);overflow:auto;color:#e9eef5;font:13px/1.45 system-ui,sans-serif;
  background:rgba(10,14,20,.95);border:1px solid #2c3a4f;border-radius:8px;box-shadow:0 12px 30px rgba(0,0,0,.55);padding:14px 16px 16px;animation:pp-in .2s ease-out}
.pp[hidden]{display:none}@keyframes pp-in{from{transform:translateX(24px);opacity:0}}
.pp h2{margin:0;font:800 18px system-ui,sans-serif;letter-spacing:.01em;word-break:break-word}
.pp .close{display:grid;place-items:center;position:absolute;right:8px;top:8px;width:30px;height:30px;border-radius:6px;border:1px solid #2c3a4f;background:#141b25;color:#e9eef5;font-size:16px;cursor:pointer}
.pp .chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 4px}.pp .chip{font:700 11px system-ui;letter-spacing:.06em;text-transform:uppercase;padding:2px 7px;border-radius:999px;background:#1d2633;color:#b9c6d6}
.pp .chip.tone-blue{background:#123a37;color:#7fe9da}.pp .chip.tone-violet{background:#2a2148;color:#c9b8ff}.pp .chip.tone-gold{background:#3a2f12;color:#f2cc60}.pp .chip.tone-ok{background:#12351f;color:#7ee2a8}
.pp .chips .chip.active{display:inline-flex;width:auto;background:#173a1f;color:#8ff09a}.pp .chip.warm{background:#3a3115;color:#ffd77a}.pp .chip.cold{background:#1d2633;color:#98a6b8}.pp .chip.alert{background:#4a1714;color:#ffb0a6}
.pp .idea{color:#b9c6d6;margin:4px 0 10px}
.pp .stages{display:grid;grid-template-columns:repeat(6,1fr);gap:3px;margin:6px 0 2px}.pp .stages i{height:6px;border-radius:2px;background:#232d3a}.pp .stages i.done{background:#ffc857}.pp .stages i.now{background:linear-gradient(90deg,#ffc857 var(--pct),#232d3a var(--pct))}
.pp .stage-label{display:flex;justify-content:space-between;font-size:12px;color:#b9c6d6;margin-bottom:10px}.pp .stage-label b{color:#ffc857}
.pp dl{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;margin:0 0 12px}.pp dt{font:700 10px system-ui;letter-spacing:.08em;text-transform:uppercase;color:#7f8ea3}.pp dd{margin:0;font-variant-numeric:tabular-nums;font-weight:600}
.pp .meter{height:4px;border-radius:2px;background:#232d3a;margin-top:3px}.pp .meter i{display:block;height:100%;border-radius:2px;background:#5fe3cf}.pp .meter i.low{background:#ffc565}.pp .meter i.hot{background:#ff6b5a}
.pp .wait{background:#2a2412;border:1px solid #5a4a1a;border-radius:6px;padding:8px 10px;margin:0 0 12px;color:#ffe2a0}.pp .wait b{display:block;font:700 10px system-ui;letter-spacing:.08em;text-transform:uppercase;color:#ffc857;margin-bottom:2px}
.pp .standby{background:#11252e;border-color:#31505a;color:#c6e0e8}.pp .standby b{color:#85deea}
.pp :is(.trip,.shift):not([hidden]){display:flex;align-items:center;justify-content:space-between;gap:8px;margin:8px 0 10px;padding:8px 10px;border:1px solid #27514e;border-radius:6px;background:#0e2628}
.pp :is(.trip,.shift) b{display:block;color:#7fe9da;font:700 10px system-ui;text-transform:uppercase;letter-spacing:.08em;margin-bottom:2px}
.pp :is(.trip,.shift) button{border:1px solid #46706c;border-radius:5px;background:#18393b;color:#c1fff4;padding:7px 9px;font:600 12px system-ui;cursor:pointer}
.pp :is(.trip,.shift) button:hover{border-color:#7fe9da}.pp :is(.trip,.shift) button:focus-visible{outline:2px solid #ffc857;outline-offset:2px}
.pp .shift button{white-space:nowrap;min-width:86px}
.pp .shift small{display:none;color:#ffe2a0;font-size:12px}
.pp .shift small.breaker{display:block}
/* Keep the apron clear and preserve the prior console state on return. */
@media(max-width:1150px){
  .pp.crew-view ~ .wr-console{display:none}
  .pp.crew-view{left:auto;right:12px;top:52px;bottom:auto;width:min(320px,94vw);box-sizing:border-box;max-height:34%;padding:8px 10px}
  .pp.crew-view>:not(.close,h2,.shift){display:none}
  .pp.crew-view h2{white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
  .pp.crew-view .shift{margin-bottom:0}
  .pp.crew-view .shift small{display:block}
  .pp.crew-view .shift .breaker + small{display:none}
}
@media(max-width:700px){.pp.crew-view{left:50%;right:auto;top:82px;transform:translateX(-50%);border-radius:8px}}
.pp .acts{display:flex;flex-wrap:wrap;gap:6px}.pp .acts a{flex:1 1 auto;text-align:center;text-decoration:none;font:700 12px system-ui;padding:8px 10px;border-radius:6px;border:1px solid #2c3a4f;background:#141b25;color:#e9eef5}
.pp .acts a.main{background:#ffc857;border-color:#ffc857;color:#1a1206}.pp .acts a:focus-visible,.pp .close:focus-visible{outline:2px solid #ffc857;outline-offset:2px}
.pp .desk{overflow-wrap:anywhere}.pp .desk [role=group]{display:flex;gap:5px;flex-wrap:wrap;margin:12px 0}
.pp .desk button{padding:5px 8px;background:#162334;color:#dce6f2;border:1px solid #35465c;border-radius:5px;font:600 12px system-ui;cursor:pointer;overflow-wrap:anywhere;max-width:100%}
.pp .desk button[aria-pressed=true]{color:#122124;background:#7fe9da}.pp .desk button:hover{border-color:#7fe9da}.pp .desk button:focus-visible{outline:2px solid #ffc857;outline-offset:2px}
.pp .desk section{border-top:1px solid #2c3a4f;padding:9px 0 5px}.pp .desk h3{margin:0 0 8px;font-size:14px;color:#7fe9da}
.pp .desk p,.pp .desk dl{margin:6px 0}.pp .desk dt,.pp .desk .none{color:#a6b4c7}
.pp .none{color:#7f8ea3;font-size:12px}
@media (max-width:700px){.pp{background:#0a0e14;left:0;right:0;top:auto;bottom:0;width:auto;max-height:62%;border-radius:12px 12px 0 0;padding-bottom:calc(16px + env(safe-area-inset-bottom,0px));animation-name:pp-up}@keyframes pp-up{from{transform:translateY(30px);opacity:0}}}`;

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTok = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n || 0));
const when = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit", timeZoneName: "short" });
const ago = (ts) => { if (!ts) return "-"; const s = Date.now() / 1000 - ts; return s < 90 ? "just now" : s < 5400 ? Math.round(s / 60) + " min ago" : s < 129600 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago"; };

// Different counters may refer to the same request. Never add them together.
const reconnect = "Reconnect the subscription.";
export function decisionReason(p) {
  return reviewReason(p) || (loginCut(p) ? reconnect : "");
}

function reviewReason(p) {
  if (p.prs_waiting > 0) return "A pull request awaits the Commander’s approval.";
  if (p.dispatches?.some((d) => d.state === "waiting-owner")) return "A dispatch is waiting for its owner.";
  if (p.needs_count > 0) return "An item in Needs you is waiting for review.";
  const waiting = agentShift(p)?.waiting;
  if (!waiting) return "";
  return waiting === 1 ? "One agent is waiting for your input." : `${waiting} agents are waiting for your input.`;
}

export function createPanel(el, { onClose, onInspect, siteRoster, onRetired, onVault, onArmoury, tripFor, onFollow, onCrew }) {
  const style = document.createElement("style"); style.textContent = css; el.appendChild(style);
  const box = document.createElement("aside"); box.className = "pp"; box.hidden = true; box.setAttribute("aria-label", "Project"); el.appendChild(box);
  const desk = createDesk(ago);
  let current = null, section = null, retired = null, trigger = null, previous = null;
  let paintTrip, crewButton = null, crewView = false;
  function setCrewView(active) {
    crewView = active;
    box.classList.toggle("crew-view",active);
    if (crewButton) crewButton.textContent = active ? "View base" : "View crew";
  }
  function clearCrew() {
    crewButton = null;
    if (crewView) setCrewView(false);
  }
  // Keep the project selected. The camera applies the base angle on its
  // next live frame, leaving the last picture still during a feed hold.
  function returnToBase() {
    if (crewView) onCrew(current, false);
    clearCrew();
  }
  function refreshTrip() {
    if (current !== null && !box.hidden) paintTrip?.(tripFor(current));
  }
  function renderSite(group) {
    const site = group.userData.site;
    const projects = siteRoster(group);
    const roster = !projects ? "Waiting for a fresh reading." : !projects.length ? "No projects in this zone." :
      projects.map(p => `<p><button type="button" data-desk="project/${esc(p.name)}">${esc(p.name)}</button>
        ${[p.stage, p.busyness].filter(Boolean).map(esc).join(" · ")}</p>`).join("");
    return `<div class="desk"><div class="chips"><span class="chip">${esc(site.status)}</span></div>
      <h3>Projects in this zone</h3>${roster}</div>`;
  }
  function renderDesk(reset = false) {
    if (!section) return;
    const site = section.site;
    if (site && !site.visible) { close(); return; }
    const content = site ? renderSite(site) : desk.render(section, retired);
    if (!reset && content === previous) return;
    previous = content;
    const scroll = reset ? 0 : box.scrollTop;
    const key = reset ? section : document.activeElement?.dataset?.desk;
    const active = reset || box.contains(document.activeElement);
    box.innerHTML = `<button type="button" class="close" aria-label="Close">${icon("x")}</button>
      <h2>${site ? esc(site.name) : "Operations"}</h2>${content}`;
    const closeButton = box.querySelector(".close");
    closeButton.onclick = close;
    let focus = closeButton;
    for (const button of box.querySelectorAll("[data-desk]")) {
      const action = button.dataset.desk;
      if (action === key) focus = button;
      button.onclick = () => {
        const [target, name] = action.split("/");
        if (target === "armoury") { onArmoury?.(); return; }
        if (target === "vault") { onVault?.(); return; }
        if (target === "project") { onInspect(name); box.querySelector(".close").focus(); return; }
        section = target === "archive" || name ? "Retired" : target;
        retired = name;
        if (name) onRetired?.(name);
        renderDesk(true);
      };
    }
    if (active) focus.focus({ preventScroll: true });
    box.scrollTop = scroll;
  }
  function openDesk(button, name, initial = "Dispatches") {
    onClose?.();
    clearCrew();
    paintTrip = null;
    current = null;
    trigger = button;
    retired = name;
    section = name ? "Retired" : initial;
    box.setAttribute("aria-label", section.site?.name || "Operations");
    box.hidden = false;
    renderDesk(true);
  }
  function syncDesk(projects, events, environment, operations, expires) {
    desk.sync(projects, events, environment, operations, expires);
    desk.expire(performance.now());
    renderDesk();
  }
  function expireDesk(now) { if (desk.expire(now)) renderDesk(); }
  function agentCount(p, crew, shift) {
    return shift && !crew.held && !crew.resetting ?
      `<dt>Agents working</dt><dd>${shift.working}</dd>` :
      `<dt>Agent sessions</dt><dd>${esc(p.agents)}</dd>`;
  }
  // A breaker can close between polls. Leave the controls, focus and
  // scroll position intact while the readout changes under them.
  function finishReset(p, crew) {
    if (current !== p.name || box.hidden) return;
    box.querySelector(".breaker")?.remove();
    const count = box.querySelector(".agent-count");
    if (count) count.innerHTML = agentCount(p, crew, agentShift(p));
  }
  function render(p, crew) {
    const si = p.stage_index ?? STAGES.indexOf(p.stage), pct = p.percent ?? 0;
    const offline = baseOffline(p);
    const badge = p.power === "OFF" ? "Power off" : p.parked ? "Parked" : p.state;
    const historical = probeExpired(p, Date.now()/1000);
    const alert = p.busyness === "overloaded" ? "under attack" : p.login_alert ? "lost login mid-job" : null;
    const balances = quotaReadings(p, Date.now()/1000);
    const windows = balances.map(w => {
      return `<div><dt>${w.window === "five-hour" ? "5 hour" : "7 day"} quota</dt><dd>${esc(quotaPercent(w.remaining))} left${w.level ? " · " + esc(w.level) : ""}
        <div class="meter"><i class="${w.level === "low" ? "low" : w.level ? "hot" : ""}" style="width:${w.remaining}%"></i></div>
        <span class="none">Resets ${when(w.resets)}</span></dd></div>`;
    }).join("");
    const decision = reviewReason(p);
    const cut = loginCut(p);
    const pressure = p.provider === "local" ? (p.local_available === false ? "Local GPU offline" : "") :
      p.rate_limited ? (exhaustedQuota(p) ? "Rate limit active · Quota exhausted" : "Rate limit active") :
      { low: "Quota low", critical: "Quota critical", empty: "Quota exhausted" }[p.pressure];
    const field = (label, v) => v == null ? "" : `<div><dt>${label}</dt><dd>${esc(v)}</dd></div>`;
    const shift = agentShift(p);
    const staffed = shift && !historical && crew.workers.children.length > 0;
    const crewNotice = cut ? "Login required" : crew.standby ? "Awaiting checks" : pressure;
    const crewFocused = crewButton && document.activeElement === crewButton;
    if (!staffed) returnToBase();
    const mem = p.mem_pct, hotLoad = p.busyness === "overloaded";
    box.innerHTML = `<button class="close" aria-label="Close">${icon("x")}</button>
      <h2>${esc(p.name)}</h2>
      <div class="chips"><span class="chip tone-${esc(p.owner_tone || "blue")}">${esc(p.owner_label || p.owner)}</span><span class="chip ${offline ? "cold" : esc(p.state)}">${esc(badge)}</span>${alert ? `<span class="chip alert">${alert}</span>` : ""}
        ${p.cve?.open > 0 ? '<span class="chip warm">Maintenance</span>' : ""}</div>
      ${staffed ? `<div class="shift"><div><b>Service crew</b>
        ${p.agents} session${p.agents === 1 ? "" : "s"} · ${shift.waiting} waiting
        ${crew.resetting ? '<small class="breaker">Resetting breaker</small>' : ""}
        ${crewNotice ? `<small>${esc(crewNotice)}</small>` : ""}</div>
        <button type="button" class="crew-camera"></button></div>` : ""}
      <div class="trip" hidden><div><b></b><span aria-live="polite"></span></div>
        <button type="button" aria-label="Follow this Bison">${icon("map",14)} Follow</button></div>
      ${historical && !offline ? '<div class="wait"><b>VM reading expired</b>Waiting for a fresh check.</div>' : ""}
      ${cut ? `<div class="wait"><b>${p.login === "wrong_auth" ? "Wrong sign-in method" : "Supply link cut"}</b>${reconnect}</div>` : ""}
      ${crew.awaiting ? `<div class="wait standby"><b>${crew.standby ? "Crew on standby" : "Awaiting fresh checks"}</b>${crew.standby ? "Awaiting fresh checks<br>" : ""}${esc(crew.awaiting)}</div>` : ""}
      ${decision ? `<div class="wait"><b>Human input needed</b>${decision}</div>` : ""}
      ${pressure ? `<div class="wait"><b>${pressure}</b>${p.local_available ? "Local model available" : ""}</div>` : ""}
      <div class="stages" aria-hidden="true">${STAGES.map((s, i) => `<i class="${i < si ? "done" : i === si ? "now" : ""}" style="--pct:${pct}%"></i>`).join("")}</div>
      <div class="stage-label"><span>${esc(p.stage)}</span><b>${p.percent == null ? "" : pct + "%"}</b></div>
      <dl>
        ${field("Base design", buildingRole(p.building).label)}
        ${field("Construction", constructionLabel(p))}
        ${field("Image works", p.release === "building" ? "Building release images" :
          p.release === "built" ? "Build complete" : null)}
        ${field("Open CVEs", p.cve?.open ?? (p.cve_pending ? "Awaiting scan" : null))}
        ${field("Critical CVEs", p.cve?.critical)}
        ${field("Scan time", p.cve && when(p.cve.scanned))}
        ${field("WAF blocks · 5 min", p.waf && "≈ " + p.waf.blocked)}
        ${field("Window ended", p.waf && when(p.waf.ended))}
        ${field("Protection", edgeSources.get(p.waf?.source))}
        ${field("Source IP country", p.waf?.country)}
        <div><dt>Agent</dt><dd>${p.model ? `${esc(p.harness || "Model")} · ${esc(p.model)}` : "-"}</dd></div>
        ${p.agents == null ? "" : `<div class="agent-count">${agentCount(p, crew, shift)}</div>`}
        ${shift ? field("Agents awaiting input", shift.waiting) : ""}
        <div><dt>Load</dt><dd>${p.load ?? "-"} <span class="none">${esc(p.busyness || "")}</span><div class="meter"><i class="${hotLoad ? "hot" : ""}" style="width:${Math.min(100, (p.load || 0) * 10)}%"></i></div></dd></div>
        <div><dt>Memory</dt><dd>${mem != null ? mem + "%" : "-"}<div class="meter"><i class="${mem > 85 ? "hot" : ""}" style="width:${mem || 0}%"></i></div></dd></div>
        ${field("Compute source", p.provider === "local" ? "Local GPU" : p.provider)}
        ${field("Local GPU check", p.local_available == null ? null : p.local_available ? "Available" : "Unavailable")}
        ${field("Rate limit", p.rate_limited == null ? null : p.rate_limited ? "Active" : "Clear")}
        ${field("Tokens", p.tokens == null ? "—" : fmtTok(p.tokens))}
        ${field(historical ? "Last daily tokens" : "Today", p.tokens_today)}${field("Tokens/min", p.tokens_per_minute)}
        ${windows || field("Quota", "Unreported")}
        ${field("Quota reading", p.quota_at && ago(p.quota_at))}
        ${field("Spend (USD)", p.budget?.spend)}${field("Budget (USD)", p.budget?.max_budget)}
        ${field("Budget reset", p.budget?.resets_at && when(p.budget.resets_at))}
        ${field("Runs on", p.runs_on)}${field("Power", p.power)}
        ${badge !== p.state ? field("Project state", p.state) : ""}
        ${field("vCPU", p.vcpu)}${field("RAM (GiB)", p.memory_gib)}
        ${field("Login", loginLabel(p.login))}${field("Login expires", p.login_expires && when(p.login_expires))}
        ${field("Last probe", p.probe_at && ago(p.probe_at))}${field(historical ? "Last daily commits" : "Commits today", p.commits_today)}
        ${field("Awaiting PR approval", p.prs_waiting)}${field("Model tier", p.tier)}
        ${field("CI", p.ci)}${field("Release", p.release)}${field("Live check", p.pipeline?.live)}${field("Pending setup steps", p.needs_count)}
      </dl>
      ${(p.dispatches || []).map((d) => `<div class="wait">Dispatch #${d.id} · ${esc(d.state)} · ${ago(d.created)}</div>`).join("")}`;
    box.querySelector(".close").onclick = () => close();
    if (staffed) {
      const button = box.querySelector(".crew-camera");
      crewButton = button;
      setCrewView(crewView);
      button.onclick = () => {
        if (crewButton !== button || !onCrew(current, !crewView)) return;
        setCrewView(!crewView);
      };
      if (crewFocused) button.focus({preventScroll:true});
    } else if (crewFocused) box.querySelector(".close").focus({preventScroll:true});
    const row = box.querySelector(".trip");
    const follow = row.querySelector("button");
    follow.onclick = () => onFollow(current);
    paintTrip = createTripReadout(row, {title:row.querySelector("b"), detail:row.querySelector("span"), follow});
  }
  function openWorkshop(bay) {
    clearCrew();
    paintTrip = null;
    section = current = null;
    box.setAttribute("aria-label", bay.title);
    box.innerHTML = `<button class="close" aria-label="Close">${icon("x")}</button>
      <h2>${esc(bay.title)}</h2>
      <div class="chips"><span class="chip ${bay.active ? "active" : bay.queued ? "warm" : "cold"}">${bay.status}</span></div>
      ${bay.known ? `<dl><div><dt>Running</dt><dd>${bay.jobs.length}</dd></div>
        <div><dt>Queued</dt><dd>${bay.queued ?? "—"}</dd></div></dl>
        ${bay.jobs.map(id => `<div class="wait">Build #${id}</div>`).join("")}`
        : '<p class="none">Waiting for a current builder reading.</p>'}`;
    box.querySelector(".close").onclick = close;
    box.hidden = false;
  }
  function hold() {
    if (current === null || box.hidden) return;
    returnToBase();
    paintTrip = null;
    box.innerHTML = `<button class="close" aria-label="Close">${icon("x")}</button>
      <h2>${esc(current)}</h2>
      <div class="wait"><b>Feed interrupted</b>Map paused at the last observation. Waiting for a fresh reading.</div>`;
    box.querySelector(".close").onclick = close;
    box.scrollTop = 0;
  }
  function open(p, crew, stale = false) {
    clearCrew();
    section = null;
    box.setAttribute("aria-label", "Project");
    current = p.name;
    box.hidden = false;
    if (stale) hold();
    else { render(p, crew); refreshTrip(); }
  }
  function close() {
    if (box.hidden) return;
    box.hidden = true;
    clearCrew();
    paintTrip = null;
    section = current = null;
    trigger?.focus({ preventScroll: true });
    trigger = null;
    onClose?.();
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  return { open, openWorkshop, hold, refreshTrip, finishReset, close, openDesk,
    get crewView() { return crewView; },
    openVault() { openDesk(null, null, "Gate"); onVault?.(); },
    openArmoury() { openDesk(null, null, "Armoury"); onArmoury?.(); },
    openRetired(name) { openDesk(null, name); onRetired?.(name); }, syncDesk, expireDesk,
    openSite(site) { openDesk(null, null, {site}); },
    refreshSite() { if (section?.site) renderDesk(); },
    refreshProjects(projects) { desk.refreshProjects(projects); renderDesk(); },
    openRunners() { openDesk(null, null, "Runners"); },
    update(p, crew) {
      if (current !== p.name || box.hidden) return;
      const sc = box.scrollTop, active = document.activeElement;
      const restore = box.contains(active) && active !== crewButton;
      const follow = restore && active.matches(".trip button");
      render(p, crew);
      box.scrollTop = sc;
      // The crew button restores its own focus, including end of shift.
      if (restore) {
        if (follow) refreshTrip();
        const button = follow && box.querySelector(".trip button");
        (button && !button.hidden ? button : box.querySelector(".close")).focus({preventScroll:true});
      }
    },
    get current() { return current; } };
}
