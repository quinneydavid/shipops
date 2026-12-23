// ShipOps front end: Home (what needs you, what is running, the pipeline), Projects (sortable list), Sessions
// (the pinned list), project page, War Room. No build step; the War Room has its own sanitised feed.
import { icon } from "/static/js/icons.js";
const $app = document.getElementById("app");
const $war = document.getElementById("war");
let data = { projects: [], summary: { stages: [], waiting: [] } };
let war = null, lastOk = null, listSort = { key: "updated", dir: -1 }, listFilter = "all";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ago = (t) => { if (!t) return ""; const s = Date.now() / 1000 - t; return s < 90 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };
const fmtTok = (n) => (!n ? "0" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n));
const safeUrl = (u) => (/^https:\/\//.test(u || "") ? u : null);
const repoUrl = (p) => (p.repo && /^[\w.-]+\/[\w.-]+$/.test(p.repo) ? `https://github.com/${p.repo}` : null);
// "3 working · 1 waiting" (working = agents whose turn is still running; waiting = turn over, needs you)
function jsyaml(v, ind = "") {
  const sc = (x) => (x === null ? "null" : typeof x === "string" && /^[\w./@:+-][\w ./@:+-]*$/.test(x) && !/^(true|false|null|yes|no|on|off|\d[\d.]*)$/i.test(x) ? x : JSON.stringify(x));
  if (Array.isArray(v)) return v.map((x) => (x && typeof x === "object") ? `${ind}-\n${jsyaml(x, ind + "  ")}` : `${ind}- ${sc(x)}`).join("\n");
  if (v && typeof v === "object") return Object.entries(v).map(([k, x]) => (x && typeof x === "object" && Object.keys(x).length) ? `${ind}${k}:\n${jsyaml(x, ind + "  ")}` : `${ind}${k}: ${(x && typeof x === "object") ? (Array.isArray(x) ? "[]" : "{}") : sc(x)}`).join("\n");
  return ind + sc(v);
}

function agentsText(p) {
  const n = p.agents || 0, w = Math.min(p.agents_waiting || 0, n), k = n - w;
  if (!n) return "";
  return [k ? `${k} working` : "", w ? `${w} waiting` : ""].filter(Boolean).join(" · ");
}
const harness = (p) => (p.harness === "opencode" ? "OpenCode" : "Claude");

const ownerTag = (p) => p.owner ? `<span class="tag tone-${esc(p.owner_tone || "blue")}">${esc(p.owner_label || p.owner)}</span>` : "";
const dots = (...parts) => parts.filter((x) => x !== undefined && x !== null && x !== "").join(" · ");   // no empty " · · "
const modelTag = (p) => (p.model ? `<span class="tag">${harness(p)} · ${esc(p.model)}</span>` : "");
const loginTag = (p) => (!p.login || p.login === "ok" || p.login === "unknown" || (p.login_idle && p.login === "renew_soon") ? "" : `<span class="tag ${p.login_alert ? "bad" : p.login === "renew_soon" ? "warn" : ""}">${esc(p.login.replace(/_/g, " "))}</span>`);   // red only when lost mid-job
const busyTag = (p) => ({ busy: `<span class="tag warn">busy</span>`, overloaded: `<span class="tag bad">overloaded</span>` }[p.busyness] || "");
const driftTag = (p) => ((p.drift || []).length ? `<span class="tag bad" title="${esc(p.drift.join("; "))}">setup problem</span>` : "");
const hostTag = (p) => (p.runs_on === "OpenCode host" ? `<span class="tag">OpenCode host</span>` : "");
const pulse = (p) => `<span class="pulse ${p.state === "cold" ? "off" : p.busyness === "overloaded" ? "hot" : p.busyness === "busy" ? "busy" : p.state === "active" ? "" : "off"}" aria-hidden="true"></span>`;
const prog = (p) => p.parked ? `<div class="muted" style="font-size:12px">Parked: code only, no VM until the first change</div>` : `<div class="prog"><div class="track"><i style="width:${Math.max(2, p.percent || 0)}%"></i></div><span class="num">${p.percent || 0}%</span></div>`;
// the dashboard's own short sign-in link (/l/<code>, 30 min); the full Claude URL never reaches the page
// Log in to Claude on the project's VM, all from the page (phone too): start -> sign in at claude.com -> paste the code
const codeBox = (p) => `<span class="login-code" data-for="${esc(p.name)}"><input type="text" inputmode="text" autocomplete="one-time-code" placeholder="Paste the code from Claude" aria-label="Login code for ${esc(p.name)}"><button class="btn sm" data-login-code="${esc(p.name)}">Done</button></span>`;
const loginBtn = (p, cls = "") => (p.login_link && /^\/l\/[\w-]+$/.test(p.login_link)
  ? `<a class="btn ${cls}" href="${esc(p.login_link)}" target="_blank" rel="noopener noreferrer">${icon("key")}Log in</a>${codeBox(p)}`
  : p.can_login ? `<button class="btn ${cls}" data-login-start="${esc(p.name)}">${icon("key")}Log in to Claude</button>` : "");
// Open session: the link when the agent is running; otherwise start it (wakes the VM, resumes the last conversation)
const sessionBtn = (p, cls = "") => (p.can_session && (p.login === "ok" || p.login === "renew_soon")
  ? `<button class="btn ${cls}" data-session-start="${esc(p.name)}">Open session</button>`
  : safeUrl(p.session_url) ? `<a class="btn ${cls}" href="${esc(p.session_url)}" target="_blank" rel="noopener">Open session</a>` : "");
// --- pipeline (commit -> PR -> checks -> image -> deployed -> live) ----------------------------------------------
const STEP_ICON = { commit: "commit", pr: "pr", ci: "checklist", image: "box", deploy: "rocket", live: "globe" };
const STATE_ICON = { passed: "check", failed: "xcircle", running: "spin", pending: "pending", skipped: "skip" };
const STATE_WORD = { passed: "passed", failed: "failed", running: "running", pending: "waiting", skipped: "skipped" };
const fmtDur = (s) => (s == null || s < 0 ? "" : s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : s < 86400 ? `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m` : `${Math.round(s / 86400)}d`);
const pipeCls = (st) => ({ passed: "ok", failed: "bad", running: "run", pending: "warn" }[st] || "");
// compact badge for Home / Projects; nothing when the project has no pipeline
const pipeBadge = (p) => {
  const x = p.pipeline; if (!x || x.state === "skipped") return "";
  return `<span class="tag pipe-b ${pipeCls(x.state)}" title="Pipeline${x.sha ? " at " + esc(x.sha) : ""}: ${esc(x.label)}">${icon(STATE_ICON[x.state] || "dot", 12)}${esc(x.label)}</span>`;
};
function stepTime(s) {
  const now = Date.now() / 1000;
  if (s.state === "running") return s.started ? `${s.key === "pr" ? "open" : "running"} ${fmtDur(now - s.started)}` : "running";
  if (s.state === "pending") return s.since ? `waiting ${fmtDur(now - s.since)}` : "";
  if (s.started && s.finished && s.finished > s.started && s.key !== "commit") return `${fmtDur(s.finished - s.started)} · ${ago(s.finished)}`;
  if (s.finished) return ago(s.finished);
  if (s.state === "pending" && s.since) return `waiting ${fmtDur(now - s.since)}`;
  return "";
}
function pipelineCard(pipe, loading) {
  if (!pipe) return `<div class="card pipe"><div class="pipe-h"><h4>Pipeline</h4></div><p class="muted" style="margin:0">${loading ? "Checking GitHub, the registry and the cluster..." : "No pipeline for this project."}</p></div>`;
  const sha = pipe.sha ? pipe.sha.slice(0, 7) : "";
  const shaLink = sha && safeUrl(pipe.repo_url) ? `<a href="${esc(pipe.repo_url)}/commit/${esc(pipe.sha)}" target="_blank" rel="noopener"><code>${esc(sha)}</code></a>` : sha ? `<code>${esc(sha)}</code>` : "";
  return `<div class="card pipe" aria-label="Pipeline: ${esc(pipe.label)}"><div class="pipe-h"><h4>Pipeline</h4>
      <span class="tag pipe-b ${pipeCls(pipe.state)}">${icon(STATE_ICON[pipe.state] || "dot", 12)}${esc(pipe.label)}</span>
      <span class="dim">${dots(shaLink, pipe.updated ? "checked " + ago(pipe.updated) : "")}</span></div>
    <ol class="steps">${(pipe.stages || []).map((s) => {
      const name = `<span class="k">${icon(STEP_ICON[s.key] || "dot", 14)}${esc(s.label)}</span>`;
      return `<li class="step s-${esc(s.state)}" aria-label="${esc(s.label)}: ${STATE_WORD[s.state] || esc(s.state)}">
        <span class="node" title="${STATE_WORD[s.state] || ""}">${icon(STATE_ICON[s.state] || "dot", 20)}</span>
        <div class="body">${safeUrl(s.link) ? `<a class="name" href="${esc(s.link)}" target="_blank" rel="noopener">${name}</a>` : `<span class="name">${name}</span>`}
          <div class="det" title="${esc(s.detail)}">${esc(s.detail)}</div>
          ${s.note ? `<div class="note" title="${esc(s.note)}">${esc(s.note)}</div>` : ""}
          <div class="meta num">${esc(stepTime(s))}</div></div></li>`;
    }).join("")}</ol></div>`;
}
async function pipelineHtml(name) {
  try { const r = await fetch(`/api/pipeline/${encodeURIComponent(name)}`); if (!r.ok) return pipelineCard(null, false); const d = await r.json(); return pipelineCard(d.pipeline, d.loading); }
  catch (e) { return pipelineCard(null, false); }
}
const meter = (label, value, pct, cls = "") => `<div class="meter"><div class="l"><span>${label}</span><span class="num">${value}</span></div><div class="track"><i class="${cls}" style="width:${Math.min(100, Math.max(0, pct))}%"></i></div></div>`;

// --- Home -----------------------------------------------------------------------------------------------------
// Who a request is for: you, or the named operator and when they were last seen (not a bare "the operator").
function requestFor(r) {
  if (r.for_whom === "owner") return "for you";
  const op = data.operator;
  if (!op) return "for the lab operator";
  return `for ${op.name} (${op.status}${op.named ? "" : "; " + op.hint})`;
}

function needs() {
  const items = [];
  for (const p of data.projects) {
    for (const w of p.waiting || []) items.push({ p, ic: "clock", t: w, s: `${p.name} is waiting on you`, cls: "" });
    if (p.login_alert && !(p.waiting || []).some((w) => /login/i.test(w))) items.push({ p, ic: "key", t: `Log in to ${harness(p)} on ${p.name}`, s: "it logged out in the middle of a job", cls: "" });   // idle + logged out: asked when work starts
    for (const d of p.drift || []) items.push({ p, ic: "alert", t: `${p.name}: ${d}`, s: "setup problem on the OpenCode host", cls: "bad" });
    if (p.pipeline?.ci_failing) items.push({ p, ic: "xcircle", t: `Checks failing on ${p.name}: ${p.pipeline.ci_failing}`, s: `the pipeline stopped at checks${p.pipeline.sha ? " for " + p.pipeline.sha : ""}`, cls: "bad", link: safeUrl(p.pipeline.ci_link) });
    if (p.agents_waiting) items.push({ p, ic: "clock", t: `${p.agents_waiting} agent${p.agents_waiting === 1 ? "" : "s"} on ${p.name} waiting for you`, s: "the turn is over: reply or give the next step in the session", cls: "" });
    for (const n of p.needs_pending || []) items.push({ p, ic: n.how === "downtime" || n.how === "approve" ? "pulse" : "alert", t: `${p.name}: ${n.what}`,
      s: n.how === "downtime" ? "stops the VM for a moment; runs when you approve" : n.how === "approve" ? (n.note || "runs when you approve") : (n.note || "not automatic yet"), cls: "", approve: n.how === "downtime" || n.how === "approve" });
    for (const r of p.requests || []) items.push({ p, ic: r.for_whom === "owner" ? "clock" : "alert", t: `${p.name}: request #${r.id} ${r.what}`,
      s: `${r.kind}${r.state === "taken" ? `, being handled${r.by ? " by " + r.by : ""}` : ""} · ${requestFor(r)}${r.why ? " · " + r.why.slice(0, 120) : ""}`
        + (r.for_whom !== "owner" && r.state === "open" && r.change ? ` · to do it yourself: ${r.change.slice(0, 300)}` : ""), cls: "" });
    if (p.busyness === "overloaded") items.push({ p, ic: "pulse", t: `${p.name} is overloaded`, s: `load ${p.load ?? "?"}${p.agents ? `, ${p.agents} agent${p.agents === 1 ? "" : "s"}` : ""}`, cls: "bad" });
  }
  for (const c of data.system || []) items.push({ p: null, ic: "alert", t: `ShipOps check failing: ${c.name}`, s: c.fix || c.detail, cls: "bad", sys: true });
  return items;
}

function home() {
  const ps = data.projects, s = data.summary, n = needs();
  const active = ps.filter((p) => p.state === "active" || p.busyness === "busy" || p.busyness === "overloaded");
  const tok = ps.reduce((a, p) => a + (p.tokens || 0), 0), spend = ps.reduce((a, p) => a + (p.llm?.spend || 0), 0);
  const states = ["active", "warm", "cold"].map((k) => [k, ps.filter((p) => p.state === k).length]).filter(([, v]) => v);
  return `
  <div class="kpis">
    <div class="card kpi ${n.length ? "attn" : ""}"><div class="l">Needs you</div><div class="v num">${n.length}</div><div class="s">${n.length ? "see below" : "nothing waiting"}</div></div>
    <div class="card kpi"><div class="l">Working now</div><div class="v num">${active.length}</div><div class="s">${states.map(([k, v]) => `${v} ${k}`).join(" · ") || "no machines"}</div></div>
    <div class="card kpi"><div class="l">Live apps</div><div class="v num">${s.live ?? 0}</div><div class="s">of ${s.projects ?? ps.length} projects</div></div>
    <div class="card kpi"><div class="l">Tokens</div><div class="v num">${fmtTok(tok)}</div><div class="s">${spend ? `model spend ${spend.toFixed(2)}` : "across all projects"}</div></div>
  </div>
  ${n.length ? `<details class="needsbox" data-needs ${needsOpen() ? "open" : ""}><summary><h2 class="sec">Needs you <span class="count">${n.length}</span></h2></summary><div class="needs">${n.map((x) => `
    <div class="need ${x.cls}"><span class="ic">${icon(x.ic)}</span><div class="t"><b>${esc(x.t)}</b><span>${esc(x.s)}</span></div>
      ${x.sys ? `<a class="btn ghost sm" href="#/settings">Settings</a>` : `${x.ic === "key" || /login/i.test(x.t) ? loginBtn(x.p, "sm") : ""}${x.link ? `<a class="btn sm" href="${esc(x.link)}" target="_blank" rel="noopener">View check</a>` : ""}${x.approve ? `<button class="btn sm" data-approve="${esc(x.p.name)}">Approve</button>` : ""}${sessionBtn(x.p, "sm")}<a class="btn ghost sm" href="#/p/${encodeURIComponent(x.p.name)}">Details</a>`}</div>`).join("")}</div></details>` : ""}
  ${active.length ? `<h2 class="sec">Working now <span class="count">${active.length}</span></h2><div class="active">${active.map((p) => `
    <div class="card acard"><div class="h">${pulse(p)}<b><a href="#/p/${encodeURIComponent(p.name)}" style="color:inherit">${esc(p.name)}</a></b>${ownerTag(p)}</div>
      <div class="muted" style="font-size:13px">${dots(esc(p.stage), p.model ? `${harness(p)} · ${esc(p.model)}` : "", agentsText(p))}</div>
      ${prog(p)}
      <div class="meters">${meter("Load", p.load ?? "-", (p.load || 0) * 10, p.busyness === "overloaded" ? "hot" : p.busyness === "busy" ? "warm" : "")}
        ${meter("Memory", p.mem_pct != null ? p.mem_pct + "%" : "-", p.mem_pct || 0, p.mem_pct > 85 ? "hot" : "")}
        ${p.llm?.max_budget ? meter("Spend", `${(+p.llm.spend || 0).toFixed(1)}/${p.llm.max_budget}`, 100 * (+p.llm.spend || 0) / p.llm.max_budget, (+p.llm.spend || 0) / p.llm.max_budget > 0.8 ? "hot" : "") : meter("Tokens", fmtTok(p.tokens), Math.min(100, (p.tokens || 0) / 20000), "")}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">${sessionBtn(p, "sm")}<a class="btn ghost sm" href="#/p/${encodeURIComponent(p.name)}">Details</a></div></div>`).join("")}</div>` : ""}
  <h2 class="sec">Pipeline</h2>
  <div class="board">${(s.stages || []).map((stage, i) => {
    const col = ps.filter((p) => p.stage === stage);
    return `<section class="col s${i}" aria-label="${esc(stage)}"><h3><span class="dot"></span>${esc(stage)}<span class="n">${col.length}</span></h3>
      ${col.length ? col.map(pcard).join("") : `<div class="empty">nothing here</div>`}</section>`;
  }).join("")}</div>`;
}

function pcard(p) {
  return `<a class="pcard tone-${esc(p.owner_tone || "blue")}" href="#/p/${encodeURIComponent(p.name)}">
    <div class="h">${pulse(p)}<b>${esc(p.name)}</b></div>
    ${p.idea ? `<span class="idea">${esc(p.idea)}</span>` : ""}
    ${prog(p)}
    <div class="tags">${pipeBadge(p)}${ownerTag(p)}${modelTag(p)}${busyTag(p)}${loginTag(p)}${driftTag(p)}${hostTag(p)}</div>
    <div class="foot">${dots(esc(p.runs_on || ""), esc(p.state), ago(p.updated))}</div></a>`;
}

// --- Projects (sortable, filterable) -------------------------------------------------------------------------
function list() {
  const filters = [["all", "All"], ...(data.summary.owners || []).map((o) => [o.name, o.label]), ["active", "Working"], ["attention", "Needs you"]];
  let ps = data.projects.filter((p) => listFilter === "all" || p.owner === listFilter || (listFilter === "active" && p.state === "active")
    || (listFilter === "attention" && ((p.waiting || []).length || (p.drift || []).length || p.pipeline?.ci_failing || p.login_alert)));
  const k = listSort.key, d = listSort.dir;
  ps = [...ps].sort((a, b) => { const x = a[k] ?? "", y = b[k] ?? ""; return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * d; });
  const th = (key, label) => `<th data-sort="${key}" aria-sort="${listSort.key === key ? (d > 0 ? "ascending" : "descending") : "none"}" tabindex="0">${label}</th>`;
  return `<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:14px"><h1>Projects</h1><span class="muted">${data.projects.length} total</span></div>
  <div class="filters" role="group" aria-label="Filter">${filters.map(([v, l]) => `<button class="chip" data-filter="${v}" aria-pressed="${listFilter === v}">${l}</button>`).join("")}</div>
  <div class="card tablewrap"><table><thead><tr>${th("name", "Project")}${th("stage_index", "Stage")}${th("state", "Machine")}${th("model", "Agent")}${th("tokens", "Tokens")}${th("updated", "Updated")}<th></th></tr></thead><tbody>
  ${ps.map((p) => `<tr><td><a href="#/p/${encodeURIComponent(p.name)}"><b>${esc(p.name)}</b></a> ${ownerTag(p)}<div class="muted" style="font-size:12px">${esc(p.idea || "")}</div></td>
    <td style="min-width:150px">${esc(p.stage)}${prog(p)}${pipeBadge(p) ? `<div class="tags" style="margin-top:4px">${pipeBadge(p)}</div>` : ""}</td>
    <td><div style="display:flex;align-items:center;gap:6px">${pulse(p)}${esc(p.state)}</div><div class="tags" style="margin-top:4px">${busyTag(p)}${loginTag(p)}${driftTag(p)}</div><div class="dim" style="font-size:12px">${esc(p.runs_on || "")}</div></td>
    <td>${p.model ? `${harness(p)}<div class="muted" style="font-size:12px">${esc(p.model)}</div>` : "-"}</td>
    <td class="num">${fmtTok(p.tokens)}${p.llm ? `<div class="muted" style="font-size:12px">spend ${(+p.llm.spend || 0).toFixed(2)}</div>` : ""}</td>
    <td class="muted num">${ago(p.updated)}</td><td>${sessionBtn(p, "sm")}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">No projects match.</td></tr>`}
  </tbody></table></div>`;
}

// --- Sessions (the pinned list) ------------------------------------------------------------------------------
function sessions() {
  const ps = [...data.projects].sort((a, b) => (b.session_url ? 1 : 0) - (a.session_url ? 1 : 0) || (b.updated || 0) - (a.updated || 0));
  return `<h1>Sessions</h1><p class="muted" style="margin:6px 0 16px">Every project's agent session, newest first. Add this page to your home screen: it is your pinned list.</p>
  <div class="sessions">${ps.map((p) => `<div class="card srow">${pulse(p)}<div class="grow"><b>${esc(p.name)}</b> ${ownerTag(p)} ${loginTag(p)}
    <div class="muted" style="font-size:13px">${p.parked ? "Parked" : `${esc(p.stage)} · ${p.percent}%`} · ${harness(p)}${p.model ? " · " + esc(p.model) : ""} · ${ago(p.updated)}</div></div>
    ${sessionBtn(p) || `<span class="dim" style="font-size:12px">no session yet</span>`}</div>`).join("")}</div>`;
}

// --- Settings (read-only system view; edits go through the config file / its repo) -------------------------
let settingsCache = null, recheckAsked = false;
const openSections = new Set();   // folded sections stay as you left them across the 15 s refresh
function flatRows(obj, prefix = "") {
  const out = [];
  for (const [k, v] of Object.entries(obj || {})) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) out.push(...flatRows(v, key));
    else out.push([key, v]);
  }
  return out;
}
function settingValue(v) {
  if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "object" ? esc(JSON.stringify(x)) : esc(String(x)))).join(", ") : '<span class="dim">none</span>';
  if (v === null || v === undefined || v === "") return '<span class="dim">not set</span>';
  if (typeof v === "boolean") return v ? "on" : "off";
  const s = String(v);
  if (/^(vault|env|file):/.test(s)) return `<code>${esc(s)}</code> <span class="tag">reference</span>`;
  if (s === "(hidden)") return '<span class="dim">hidden</span>';
  if (/^TBD/i.test(s)) return `<span class="tag warn">${esc(s)}</span>`;
  return esc(s);
}
const when = (ts) => (ts ? (ts * 1000 > Date.now() ? "in " + ago(2 * Date.now() / 1000 - ts).replace(/ ago$/, "") : ago(ts)) : "-");
// schema-driven sections (publishing, AI models, TV, VM sizes, ...): one card each, Edit opens the form in place
let secEdit = null, secErr = "";
const shortVal = (v) => v == null || v === "" || (Array.isArray(v) && !v.length) ? '<span class="dim">not set</span>'
  : Array.isArray(v) ? esc(v.join(", ")) : typeof v === "object" ? esc(Object.entries(v).map(([k, r]) => `${k}: ${r.vcpu} vCPU / ${r.memory_gib} GiB / ${r.disk_gib} GiB`).join("; ")) : esc(String(v));
function fieldInput(f, v) {
  const id = `f-${f.path}`, val = v ?? "";
  if (f.type === "list" && f.options?.length) return f.options.map((o) => `<label class="pick"><input type="checkbox" data-sf="${esc(f.path)}" data-opt="${esc(o)}" ${(v || []).includes(o) ? "checked" : ""}> ${esc(o)}</label>`).join("");
  if (f.type === "yaml") return `<textarea id="${esc(id)}" rows="${Math.max(4, (v ? jsyaml(v).split("\n").length : 0) + 1)}" data-sf="${esc(f.path)}" data-yaml="1" spellcheck="false" style="font-family:var(--mono,monospace)" placeholder="YAML">${esc(v ? jsyaml(v) : "")}</textarea>`;
  if (f.type === "list" || f.type === "regexlist") return `<textarea id="${esc(id)}" rows="${Math.max(2, (v || []).length + 1)}" data-sf="${esc(f.path)}" placeholder="one per line">${esc((v || []).join("\n"))}</textarea>`;
  if (f.type === "choice") return `<select id="${esc(id)}" data-sf="${esc(f.path)}"><option value="">not set</option>${(f.options || []).map((o) => `<option ${o === String(val) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  if (f.type === "int" || f.type === "number") return `<input id="${esc(id)}" type="number" ${f.min != null ? `min="${f.min}"` : ""} step="${f.type === "int" ? 1 : "any"}" value="${esc(String(val))}" data-sf="${esc(f.path)}">`;
  if (f.type === "sizes") return `<table class="sizes"><tr><th></th><th>vCPU</th><th>Memory GiB</th><th>Disk GiB</th></tr>${["s", "m", "l"].map((k) => `<tr><th>${k}</th>${["vcpu", "memory_gib", "disk_gib"].map((x) => `<td><input type="number" min="1" data-sf="${esc(f.path)}" data-size="${k}" data-x="${x}" value="${esc(String((v || {})[k]?.[x] ?? ""))}" aria-label="${k} ${x}"></td>`).join("")}</tr>`).join("")}</table>`;
  const box = `<input id="${esc(id)}" value="${esc(String(val))}" data-sf="${esc(f.path)}" ${f.type === "ref" ? 'placeholder="vault:path#KEY, env:NAME or file:/path" spellcheck="false"' : ""} autocomplete="off">`;
  return f.pasteable ? box + `<input type="password" autocomplete="new-password" spellcheck="false" style="margin-top:6px" placeholder="or paste a new value (stored in the secret store, never shown)" data-sfsecret="${esc(f.path)}" aria-label="New value for ${esc(f.label)}">` : box;
}
function sectionCard(sec) {
  if (secEdit && secEdit.name === sec.name) return `<div class="card" id="sec-${esc(sec.name)}"><h4>${esc(sec.title)}</h4>
    ${sec.fields.map((f) => `<div class="fbox" style="border:0;padding:0"><div class="flab">${esc(f.label)}</div>${fieldInput(f, secEdit.values[f.path])}${f.help ? `<div class="dim" style="font-size:12px;margin-top:3px">${esc(f.help)}</div>` : ""}</div>`).join("")}
    ${secErr ? `<p class="ferr" role="alert">${esc(secErr)}</p>` : ""}
    <div class="frow" style="margin-top:12px"><button class="btn" data-sec-save="${esc(sec.name)}">Save</button><button class="btn ghost" data-sec-cancel>Cancel</button></div></div>`;
  return `<div class="card" id="sec-${esc(sec.name)}"><div style="display:flex;align-items:center;justify-content:space-between"><h4 style="margin:0">${esc(sec.title)}</h4><button class="btn ghost sm" data-sec-edit="${esc(sec.name)}">Edit</button></div>
    <div style="height:6px"></div>${sec.fields.map((f) => `<div class="kv"><span>${esc(f.label)}</span><span>${shortVal(f.value)}</span></div>`).join("")}</div>`;
}
function secRedraw(name) { const sec = (settingsCache?.sections || []).find((x) => x.name === name), c = document.getElementById(`sec-${name}`); if (sec && c && c.isConnected) c.outerHTML = sectionCard(sec); }

// GitHub: where repos live (owners -> private/public accounts), the App's installs, how repos are created, token expiry
const CREATE = { app: "by the ShipOps App", oauth: "by the App (authorized)", token: "with your token", gh: "with the gh login", manual: "after you add a token" };
const ghTokMsg = {};
let ghEdit = null, ghErr = "", ghTones = ["blue", "violet", "gold", "ok"];   // the GitHub form while editing
const TONE_NAME = { blue: "Blue", violet: "Violet", gold: "Gold", ok: "Green" };
function githubForm() {
  const e = ghEdit, accs = e.accounts.map((a) => a.name).filter(Boolean);
  const accRows = e.accounts.map((a, i) => `<div class="frow"><input aria-label="Account or organization" placeholder="github-name" value="${esc(a.name)}" data-gh="acc-name" data-i="${i}">
      <select aria-label="Kind" data-gh="acc-kind" data-i="${i}"><option value="org" ${a.kind === "org" ? "selected" : ""}>Organization</option><option value="user" ${a.kind === "user" ? "selected" : ""}>Personal account</option></select>
      ${a.kind === "org" ? `<select aria-label="Access" data-gh="acc-access" data-i="${i}"><option value="app" ${a.access !== "token" ? "selected" : ""}>ShipOps App</option><option value="token" ${a.access === "token" ? "selected" : ""}>Your token (no App)</option></select>` : ""}
      <button class="btn ghost sm" data-gh="acc-del" data-i="${i}" aria-label="Remove ${esc(a.name)}">Remove</button></div>`).join("");
  const pick = (o, i, vis) => accs.length ? accs.map((n) => { const on = (o[vis] || []).includes(n);
    return `<label class="pick"><input type="checkbox" data-gh="own-acc" data-i="${i}" data-vis="${vis}" value="${esc(n)}" ${on ? "checked" : ""}> ${esc(n)}
      ${on ? `<input type="radio" name="d-${i}-${vis}" data-gh="own-def" data-i="${i}" data-vis="${vis}" value="${esc(n)}" ${o[vis + "_default"] === n ? "checked" : ""} aria-label="Default"> <span class="dim">default</span>` : ""}</label>`; }).join("")
    : '<span class="dim">add an account first</span>';
  const ownRows = e.owners.map((o, i) => `<div class="fbox"><div class="frow"><input aria-label="Owner name" placeholder="owner (e.g. personal)" value="${esc(o.name)}" data-gh="own-name" data-i="${i}">
      <input aria-label="Label" placeholder="Label" value="${esc(o.label || "")}" data-gh="own-label" data-i="${i}">
      <select aria-label="Colour" data-gh="own-tone" data-i="${i}"><option value="">Colour</option>${ghTones.map((t) => `<option value="${t}" ${o.tone === t ? "selected" : ""}>${TONE_NAME[t] || t}</option>`).join("")}</select>
      <button class="btn ghost sm" data-gh="own-del" data-i="${i}">Remove</button></div>
      <div class="flab">Private repos go to</div><div class="picks">${pick(o, i, "private")}</div>
      <div class="flab">Public repos go to</div><div class="picks">${pick(o, i, "public")}</div></div>`).join("");
  return `<div class="card" id="ghcard"><h4>GitHub</h4>
    <div class="flab">Accounts and organizations</div>${accRows}<button class="btn ghost sm" data-gh="acc-add">Add account or organization</button>
    <div class="flab" style="margin-top:14px">Owners</div>${ownRows}<button class="btn ghost sm" data-gh="own-add">Add owner</button>
    <div class="frow" style="margin-top:14px"><span class="flab" style="margin:0">New projects belong to</span>
      <select data-gh="def-owner">${e.owners.filter((o) => o.name).map((o) => `<option value="${esc(o.name)}" ${e.default_owner === o.name ? "selected" : ""}>${esc(o.label || o.name)}</option>`).join("")}</select></div>
    ${ghErr ? `<p class="ferr" role="alert">${esc(ghErr)}</p>` : ""}
    <div class="frow" style="margin-top:12px"><button class="btn" data-gh="save">Save</button><button class="btn ghost" data-gh="cancel">Cancel</button></div>
    <p class="dim" style="font-size:12px;margin:8px 0 0">Tokens and keys are never entered here: use Create token / Install App.</p></div>`;
}
function githubCard(g) {
  if (!g) return "";
  if (ghEdit) return githubForm();
  const inst = (a) => a.access === "token" ? `<span class="tag">your token</span>` : a.installed === true ? `<span class="tag ok">App installed</span>`
    : a.installed === false ? `<span class="tag warn">App not installed</span>` : `<span class="tag">App not set up</span>`;
  const btns = (a) => (a.links || []).filter((l) => safeUrl(l.url)).map((l) => `<a class="btn sm ${l.kind === "ghost" ? "ghost" : ""}" href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a>`
    + (l.paste ? `<div class="frow" style="margin-top:6px"><input type="password" autocomplete="off" spellcheck="false" placeholder="paste the token (github_pat_...)" aria-label="Token for ${esc(a.account)}" data-tok="${esc(a.account)}">
      <button class="btn sm" data-gh="tok-save" data-acc="${esc(a.account)}">Save token</button></div>${ghTokMsg[a.account] ? `<div class="${ghTokMsg[a.account].ok ? "dim" : "ferr"}" style="font-size:12px">${esc(ghTokMsg[a.account].text)}</div>` : ""}` : "")).join(" ");
  const tok = (a) => a.kind !== "user" || !a.token_expires ? "" : ` · ${a.create === "oauth" ? "authorized" : "token"} ${a.token_expires === "never" ? "never expires" : "until " + esc(a.token_expires)}${a.token_days != null && a.token_days < 30 ? ' <span class="tag bad">renew</span>' : ""}`;
  return `<div class="card" id="ghcard"><div style="display:flex;align-items:center;justify-content:space-between"><h4 style="margin:0">GitHub</h4>${g.edit ? '<button class="btn ghost sm" data-gh="edit">Edit</button>' : ""}</div>
    <div style="height:8px"></div>
    ${g.app && g.app_slug ? "" : `<div style="margin:0 0 10px">${g.app_error ? `<p class="muted" style="margin:0 0 6px">App: ${esc(g.app_error)}</p>` : ""}<a class="btn sm" href="/setup/github-app">Create the ShipOps App</a></div>`}
    ${(g.accounts || []).map((a) => `<div class="kv"><span><b>${esc(a.account)}</b> <span class="dim">${a.kind === "user" ? "account" : "org"}</span><br><span class="dim">${esc((a.roles || []).join(", ") || "no owner")}</span></span>
      <span>${inst(a)}<br><span class="dim">repos created ${esc(CREATE[a.create] || a.create)}${tok(a)}</span>${btns(a) ? `<div style="margin-top:6px">${btns(a)}</div>` : ""}</span></div>`).join("")}</div>`;
}
let saverKeys = null;
const saverCard = (sk) => {
  const on = sk && sk.enabled, keys = ((sk && sk.keys) || []).filter((k) => !k.revoked);
  return `<div class="card" id="screensaver"><h4>War Room screensaver</h4>
      <p class="muted" style="margin:0 0 8px">The War Room as your laptop's screensaver (Hyprland / Omarchy). Falls back to the usual screensaver away from home.</p>
      <p style="margin:0 0 8px"><a class="btn" href="/screensaver/install.sh" download>Download installer</a></p>
      ${kvS("1. Install", `<code>bash ~/Downloads/shipops-screensaver-install.sh</code>`)}${on ? kvS("2. Sign-in", "none: the installer carries its own screensaver key") : kvS("2. Sign in once", `<code>shipops-screensaver setup</code>`)}
      ${kvS("Try it", `<code>shipops-screensaver</code>`)}${kvS("Remove", `<code>bash ~/Downloads/shipops-screensaver-install.sh --uninstall</code>`)}
      ${on ? `<p class="muted" style="margin:10px 0 4px">Screensaver keys: each download makes one. A key only shows the War Room (read-only); revoke one you no longer use.</p>
      ${keys.map((k) => `<div class="kv"><span><b>${esc(k.name)}</b><br><span class="dim">made ${ago(k.created)} · ${k.last_seen ? "last used " + ago(k.last_seen) : "not used yet"}</span></span>
        <span><button class="btn ghost sm" data-saver-revoke="${Number(k.id)}">Revoke</button></span></div>`).join("") || '<p class="muted" style="margin:0">No keys yet.</p>'}`
      : `<p class="muted" style="margin:10px 0 0">Set <b>Dashboard &gt; Screensaver address</b> to skip the sign-in: the installer then carries a screensaver key.</p>`}</div>`;
};
async function settingsPage() {
  try {
    const r = await fetch("/api/settings" + (recheckAsked ? "?recheck=1" : "")); recheckAsked = false;
    if (r.ok) settingsCache = await r.json();
    const k = await fetch("/api/screensaver/keys");
    if (k.ok) saverKeys = await k.json();
  } catch (e) { /* keep the last copy */ }
  const d = settingsCache;
  if (!d) return `<h1>Settings</h1><p class="muted">Loading...</p>`;
  const doc = d.doctor || {}, checks = doc.checks || [], bad = checks.filter((c) => !c.ok);
  const sections = Object.entries(d.settings || {});
  return `<div class="hero" style="margin-bottom:14px"><div class="t"><h1>Settings</h1>
      <p class="muted" style="margin:6px 0 0">What ShipOps runs with right now. Secrets are only shown as references (where they come from), never as values.</p></div>
    <div class="acts">${d.edit_url && safeUrl(d.edit_url) ? `<a class="btn" href="${esc(d.edit_url)}" target="_blank" rel="noopener">Edit</a>` : ""}</div></div>
  <div class="dgrid"><div>
    <div class="card"><div style="display:flex;align-items:center;justify-content:space-between;gap:10px"><h4 style="margin:0">Health</h4>
      <span class="dim" style="font-size:12px">${doc.running ? "checking..." : doc.at ? "checked " + ago(doc.at) : "not checked yet"}
      <button class="btn ghost sm" data-recheck ${doc.running ? "disabled" : ""} style="margin-left:8px">Re-check</button></span></div>
      ${checks.length ? `<p class="muted" style="margin:6px 0 10px">${checks.length - bad.length} of ${checks.length} checks OK</p>` : ""}
      <div class="checks">${bad.map((c) => `<div class="chk bad"><span class="ic">${icon("alert")}</span>
        <div><b>${esc(c.name)}</b><div class="muted">${esc(c.detail)}</div>${c.fix ? `<div class="fix">${esc(c.fix)}</div>` : ""}</div></div>`).join("")}
        ${checks.filter((c) => c.ok).map((c) => `<div class="chk-row" title="${esc(c.detail)}"><span class="ic">${icon("check")}</span><b>${esc(c.name)}</b><span class="muted">${esc(c.detail)}</span></div>`).join("")}
        ${checks.length ? "" : `<p class="muted" style="margin:0">${doc.running ? "Running the checks (Prism, SSH, Vault): a few seconds." : "No result yet."}</p>`}</div></div>
    ${(d.sections || []).length ? `<h2 class="sec">Edit settings</h2>${d.sections.map(sectionCard).join("")}` : ""}
    <h2 class="sec">Configuration</h2>
    ${sections.map(([sec, val]) => { const rows = typeof val === "object" && val && !Array.isArray(val) ? flatRows(val) : [[sec, val]];
      return `<details class="card cfg" data-sec="${esc(sec)}" ${openSections.has(sec) ? "open" : ""}><summary><b>${esc(sec)}</b><span class="dim">${rows.length} setting${rows.length === 1 ? "" : "s"}</span></summary>
        ${rows.map(([k, v]) => `<div class="kv"><span>${esc(k)}</span><span>${settingValue(v)}</span></div>`).join("")}</details>`; }).join("")}
  </div><div>
    ${githubCard(d.github)}
    ${saverCard(saverKeys)}
    <div class="card"><h4>Schedules</h4>${(d.timers || []).map((t) => `<div class="kv"><span>${esc(t.name)}</span><span>
      last ${t.last ? ago(t.last) : "never"}${t.result && t.result !== "success" ? ` <span class="tag bad">${esc(t.result)}</span>` : ""} · next ${when(t.next)}</span></div>`).join("") || '<p class="muted" style="margin:0">No timers found.</p>'}</div>
    <div class="card"><h4>Golden images</h4>${(d.images || []).map((i) => `<div class="kv"><span>${esc(i.name)}</span><span>
      ${esc(i.state)}${i.smoke_ok === false ? ' <span class="tag bad">smoke failed</span>' : ""} · ${ago(i.created)}</span></div>`).join("") || '<p class="muted" style="margin:0">None yet.</p>'}</div>
    <div class="card"><h4>About</h4>
      <div class="kv"><span>Version</span><span><code>${esc(d.version || "-")}</code></span></div>
      <div class="kv"><span>Settings file</span><span><code>${esc(d.path || "-")}</code></span></div>
      <div class="kv"><span>Edit</span><span>${d.edit_url ? "opens the config repo" : "edit the settings file (a config repo with PRs comes later)"}</span></div></div>
  </div></div>`;
}

// --- Project page --------------------------------------------------------------------------------------------
async function detail(name) {
  const [r, pipe] = await Promise.all([fetch(`/api/projects/${encodeURIComponent(name)}`), pipelineHtml(name)]);
  if (!r.ok) return `<p class="crumb"><a href="#/board">Home</a></p><h1>Unknown project</h1><p class="muted">${esc(name)} is not in ShipOps.</p>`;
  const p = await r.json(), st = data.summary.stages || [];
  const kv = (k, v) => (v ? `<div class="kv"><span>${esc(k)}</span><span>${v}</span></div>` : "");
  const links = Object.entries(p.links || {}).map(([k, u]) => [k, safeUrl(u)]).filter(([, u]) => u);
  const login = p.login ? `${esc(p.login.replace(/_/g, " "))}${p.login_expires ? " · until " + esc(String(p.login_expires).slice(0, 10)) : ""}` : "";
  return `<p class="crumb"><a href="#/board">Home</a> / <a href="#/list">Projects</a> / ${esc(p.name)}</p>
  <div class="hero"><div class="t"><div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">${pulse(p)}<h1>${esc(p.name)}</h1>${ownerTag(p)}<span class="tag gold">${esc(p.stage)}</span>${busyTag(p)}${loginTag(p)}</div>
      ${p.idea ? `<p class="idea">${esc(p.idea)}</p>` : ""}</div>
    <div class="acts">${loginBtn(p)}${sessionBtn(p)}${repoUrl(p) ? `<a class="btn ghost" href="${esc(repoUrl(p))}" target="_blank" rel="noopener">Repo</a>` : ""}
      ${links.map(([k, u]) => `<a class="btn ghost" href="${esc(u)}" target="_blank" rel="noopener">${esc(k)}</a>`).join("")}
      <a class="btn ghost" href="#/war">War Room</a></div></div>
  <div class="timeline" aria-label="Stage ${esc(p.stage)}, ${p.percent}% built">${st.map((s, i) => `<div class="st ${i < p.stage_index ? "done" : i === p.stage_index ? "now" : ""}" style="--pct:${Math.max(4, p.percent || 0)}%"><i></i><span>${esc(s)}</span></div>`).join("")}</div>
  <div id="pipe" data-name="${esc(p.name)}">${pipe}</div>
  <div id="ov" data-name="${esc(p.name)}"><div class="card"><h4>Status</h4><p class="muted" style="margin:0">Loading open PRs, release and requests...</p></div></div>
  <div class="dgrid"><div>
    ${(p.drift || []).length ? `<div class="box bad"><b class="k">Setup problem</b>${p.drift.map(esc).join("<br>")}</div>` : ""}
    ${(p.waiting || []).length ? `<div class="box gold"><b class="k">Waiting on you</b>${p.waiting.map(esc).join("<br>")}</div>` : ""}
    <div class="stats">
      <div class="card stat"><div class="l">Built</div><div class="v num">${p.percent || 0}%</div></div>
      <div class="card stat"><div class="l">Agents</div><div class="v num">${Math.max(0, (p.agents ?? 0) - (p.agents_waiting ?? 0))}<span class="unit"> working</span></div>
        ${p.agents_waiting ? `<div class="sub warn-t">${p.agents_waiting} waiting for you</div>` : `<div class="sub muted">none waiting</div>`}</div>
      <div class="card stat"><div class="l">Tokens</div><div class="v num">${fmtTok(p.tokens)}</div></div>
      <div class="card stat"><div class="l">${p.llm ? "Model spend" : "Commits today"}</div><div class="v num">${p.llm ? (+p.llm.spend || 0).toFixed(2) + (p.llm.max_budget ? `<span class="dim" style="font-size:14px"> / ${p.llm.max_budget}</span>` : "") : p.commits_today ?? 0}</div></div>
    </div>
    <div class="card"><h4>Machine</h4><div class="meters" style="grid-template-columns:repeat(2,minmax(0,1fr))">
      ${meter("Load", p.load ?? "-", (p.load || 0) * 10, p.busyness === "overloaded" ? "hot" : p.busyness === "busy" ? "warm" : "")}
      ${meter("Memory", p.mem_pct != null ? p.mem_pct + "%" : "-", p.mem_pct || 0, p.mem_pct > 85 ? "hot" : "")}</div></div>
    <div class="card"><h4>Activity</h4><div class="events">${(p.events || []).map((e) => `<div class="ev"><time>${new Date(e.ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</time>
      <div><span class="a">${esc(e.action.replace(/-/g, " "))}</span> <span class="who">by ${esc(e.actor)}</span></div></div>`).join("") || `<p class="muted" style="margin:0">No activity yet.</p>`}</div></div>
  </div><div>
    <div class="card"><h4>Details</h4>${kv("Owner", esc(p.owner))}${kv("Runs on", esc(p.runs_on))}${kv("Agent", `${harness(p)}${p.model ? " · " + esc(p.model) : ""}`)}
      ${kv("Repo", repoUrl(p) ? `<a href="${esc(repoUrl(p))}" target="_blank" rel="noopener">${esc(p.repo)}</a>` : esc(p.repo))}
      ${kv("Machine", `${esc(p.state)}${p.size ? " · size " + esc(p.size) : ""}${p.cluster ? " · cluster " + esc(p.cluster) : ""}`)}${kv("SSH", p.ip ? sshCmd(p) + ` <a class="dim" href="/api/projects/${encodeURIComponent(p.name)}/ssh-config" download>ssh config for your laptop</a>` : "")}
      ${kv("Login", login)}${kv("Access", esc(p.access))}${kv("Updated", ago(p.updated))}</div>
    ${p.llm ? `<div class="card"><h4>Model key</h4>${kv("Key", esc(p.llm.alias))}${kv("Allowed models", esc((p.llm.models || []).join(", ")))}
      ${kv("Spend", `${(+p.llm.spend || 0).toFixed(2)}${p.llm.max_budget ? " of " + p.llm.max_budget : ""}`)}${kv("Last used", esc(String(p.llm.last_used || "-").slice(0, 16).replace("T", " ")))}</div>` : ""}
  </div></div>`;
}

function ovCard(o) {
  if (!o) return `<div class="card"><h4>Status</h4><p class="muted" style="margin:0">Not available.</p></div>`;
  const ci = { passed: ["ok", "CI green"], failed: ["bad", "CI red"], running: ["gold", "CI running"], none: ["", "no CI"] };
  const prs = (o.prs || []).map((x) => `<div class="kv"><span><a href="${esc(safeUrl(x.url) || "#")}" target="_blank" rel="noopener">${esc(x.repo)}#${x.number}</a> ${esc(x.title)}</span>
    <span><span class="tag ${ci[x.ci][0]}">${ci[x.ci][1]}</span>${x.waiting_on_owner ? ` <code>merge ${x.number}</code>` : ""}</span></div>`).join("") || `<p class="muted" style="margin:0">No open PRs.</p>`;
  const rel = o.release ? `${esc(o.release.version)} (${esc(o.release.state)})` : "none tracked";
  const live = o.live?.versions?.length ? `${esc(o.live.versions.join(", "))} · ${esc(o.live.health || "")}` : esc(o.live?.error || "-");
  const reqs = (o.requests || []).map((r) => `<div class="kv"><span>#${r.id} ${esc(r.kind)}: ${esc(r.what)}<br><span class="dim">${esc(r.why || "")}</span></span>
    <span><button class="btn ghost" data-req="${r.id}" data-state="done">Done</button> <button class="btn ghost" data-req="${r.id}" data-state="rejected">Reject</button></span></div>`).join("");
  const pend = (o.needs_pending || []).map((n) => `<div class="kv"><span>${esc(n.what)}</span><span class="dim">${esc(n.how)}</span></div>`).join("");
  return `<div class="card"><h4>Status</h4><b class="k">Open PRs</b>${prs}
    ${kvS("Last release", rel)}${kvS("Running now", live)}
    ${pend ? `<b class="k">Needs pending</b>${pend}` : ""}
    ${reqs ? `<b class="k">Requests</b>${reqs}` : ""}</div>`;
}
async function ovHtml(name) {
  try { const r = await fetch(`/api/overview/${encodeURIComponent(name)}`); const d = await r.json(); return ovCard(d.overview); }
  catch (e) { return ovCard(null); }
}

const kvS = (k, v) => `<div class="kv"><span>${esc(k)}</span><span>${v}</span></div>`;   // settings rows (always shown)

// SSH: always with the VM user. A plain `ssh <name>` sends your own laptop username and is refused.
function sshCmd(p) {
  const cmd = `ssh ${p.ssh_user || "dev"}@${p.name}`;
  return `<span class="ssh"><code>${esc(cmd)}</code> <button class="btn-copy" data-copy="${esc(cmd)}" title="Copy">copy</button></span>`
    + `<span class="ssh-hint">user <b>${esc(p.ssh_user || "dev")}</b> (not your own username)</span>`;
}

// --- routing, refresh, theme -----------------------------------------------------------------------------------
// --- Builds: lab releases (tag -> build -> deploy PR -> live), under way first, then recent, and the VM images -----
const dur = (s) => (s == null ? "-" : s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`);
function steps(r, names) {
  return `<div class="bsteps" role="img" aria-label="${esc(r.failed ? `failed at ${r.failed_at || "?"}` : r.state)}">${names.map((n, i) => {
    const cls = r.failed && i === r.step ? "bad" : i < r.step || (!r.active && !r.failed) ? "done" : i === r.step && r.active ? "now" : "";
    return `<span class="bstep ${cls}">${esc(n)}</span>`; }).join("")}</div>`;
}
function buildImages(r) {
  return r.images.length ? r.images.map((i) => `<code title="${esc(i.digest)}">${esc(i.image)}</code>`).join(" ") : '<span class="dim">-</span>';
}
async function buildsPage() {
  let b;
  try { b = await (await fetch("/api/builds")).json(); } catch { return `<h1>Builds</h1><p class="muted">Could not load the builds just now.</p>`; }
  const s = b.summary || {};
  const active = b.active.map((r) => `<div class="card brow"><div class="h"><b><a href="#/p/${encodeURIComponent(r.project)}" style="color:inherit">${esc(r.project)}</a> ${esc(r.version)}</b>
      <span class="dim" style="font-size:12px">${esc(r.sha)} · started ${ago(r.started)} · ${dur(r.total_s)} so far</span></div>
      ${steps(r, b.steps)}
      <div class="muted" style="font-size:13px;margin-top:6px">${esc(r.waiting_on || r.state)}${r.buildruns.length ? ` · ${r.buildruns.map(esc).join(", ")}` : ""}${r.images.length ? ` · ${buildImages(r)}` : ""}</div>
      ${r.next ? `<div style="margin-top:8px"><span class="tag gold">say in the session: ${esc(r.next)}</span></div>` : ""}</div>`).join("");
  const recent = b.recent.map((r) => `<tr><td><a href="#/p/${encodeURIComponent(r.project)}"><b>${esc(r.project)}</b></a></td>
      <td><b>${esc(r.version)}</b><div class="dim" style="font-size:12px">${esc(r.sha)}</div></td>
      <td>${r.failed ? `<span class="tag bad">failed at ${esc(r.failed_at || "?")}</span>` : r.state === "live" ? `<span class="tag ok">live</span>` : `<span class="tag">${esc(r.state)}</span>`}
        ${r.error ? `<div class="muted" style="font-size:12px;max-width:420px;overflow-wrap:anywhere">${esc(r.error)}</div>` : ""}</td>
      <td>${buildImages(r)}</td><td class="num">${dur(r.build_s)}</td><td class="num">${dur(r.total_s)}</td><td class="muted num">${ago(r.started)}</td></tr>`).join("");
  const size = (n) => (n == null ? "" : n < 1e6 ? `${Math.round(n / 1e3)} kB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(2)} GB`);
  const vm = (b.vm || []).map((r) => `<tr><td><a href="#/p/${encodeURIComponent(r.project)}"><b>${esc(r.project)}</b></a></td>
      <td>${r.latest ? `<b>${esc(r.latest.tag)}</b><div class="dim" style="font-size:12px">${esc(r.latest.sha)} · ${esc(r.latest.subject || "")}</div>` : '<span class="dim">no tags</span>'}</td>
      <td class="muted num">${r.latest ? ago(r.latest.t) : ""}</td>
      <td style="font-size:12px">${r.earlier.length ? r.earlier.map((t) => `<span title="${esc(t.sha)} · ${esc(ago(t.t))}">${esc(t.tag)}</span>`).join(", ") : '<span class="dim">-</span>'}</td>
      <td style="font-size:12px">${r.artifacts.length ? r.artifacts.map((a) => `<div><code>${esc(a.name)}</code> <span class="dim">${esc(size(a.size))} · ${esc(ago(a.t))}</span></div>`).join("") : '<span class="dim">nothing in dist/</span>'}</td></tr>`).join("");
  const imgs = b.images.map((i) => `<tr><td><code>${esc(i.name)}</code></td><td>${esc(i.state)}</td>
      <td class="num">${i.critical ?? "-"} / ${i.high ?? "-"}</td><td>${i.smoke_ok ? '<span class="tag ok">passed</span>' : '<span class="tag">not yet</span>'}</td><td class="muted num">${ago(i.created)}</td></tr>`).join("");
  return `<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:6px"><h1>Builds</h1>${b.demo ? '<span class="tag gold">DEMO</span>' : ""}</div>
  <p class="muted" style="margin:0 0 16px">Lab releases: tag, build in the lab build service, deploy PR, live. ${s.under_way ? `${s.under_way} under way.` : "Nothing under way."}
    ${s.failed_recently ? `<b>${s.failed_recently} of the last 10 failed.</b>` : ""} ${s.last_ok ? `Last good: ${esc(s.last_ok.project)} ${esc(s.last_ok.version)}, ${ago(s.last_ok.ended)}.` : ""}</p>
  ${active ? `<h2>Under way</h2><div class="bactive">${active}</div>` : ""}
  <h2>Recent</h2>
  <div class="card tablewrap"><table><thead><tr><th>Project</th><th>Version</th><th>Result</th><th>Images</th><th>Build</th><th>Tag to live</th><th>When</th></tr></thead>
    <tbody>${recent || `<tr><td colspan="7" class="muted">No finished releases yet. A release starts when the owner says "release X.Y.Z" in a project's session.</td></tr>`}</tbody></table></div>
  ${vm ? `<h2>Built on their own VM</h2><p class="muted" style="margin:0 0 8px">Projects that build on their VM: the repo's release tags and the newest files in its dist/ folder, read every few minutes.</p>
  <div class="card tablewrap"><table><thead><tr><th>Project</th><th>Latest tag</th><th>Tagged</th><th>Earlier tags</th><th>Newest in dist/</th></tr></thead><tbody>${vm}</tbody></table></div>` : ""}
  ${imgs ? `<h2>VM golden images</h2><div class="card tablewrap"><table><thead><tr><th>Image</th><th>State</th><th>CVEs critical / high</th><th>Smoke test</th><th>Built</th></tr></thead><tbody>${imgs}</tbody></table></div>` : ""}`;
}

// --- Runners: launcher pools and VMs, job sources, shared builders, recent log -------------------------------------
async function runnersPage() {
  let r;
  try { r = await (await fetch("/api/runners")).json(); } catch { return `<h1>Runners</h1><p class="muted">Could not load the runners just now.</p>`; }
  const pct = (u, m) => (m ? (100 * u) / m : 0);
  const arcCard = (p) => { const a = p.arc; return `<div class="card"><div class="h"><b>${esc(p.name)}</b>
      <span class="dim" style="font-size:12px">Linux (Kubernetes) · scale set, reported only${a && a.org ? " · " + esc(a.org) : ""}</span></div>
      ${!a ? `<p class="muted">Not read yet.</p>` : a.error ? `<p class="muted">Not readable: ${esc(a.error)}</p>` : `
      <div class="meters" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        ${meter("Runners busy", `${a.busy} / ${a.max || "-"}`, a.max ? pct(a.busy, a.max) : 0, a.max && a.busy >= a.max ? "hot" : "")}
        ${meter("Idle", `${a.idle}`, 0)}
        ${meter("Jobs queued", `${a.queued}`, 0, a.queued ? "warm" : "")}</div>
      <div class="muted" style="font-size:13px;margin-top:6px">labels ${a.labels.map((l) => `<code>${esc(l)}</code>`).join(" ")}</div>`}</div>`; };
  const pools = r.pools.map((p) => p.provider === "arc" ? arcCard(p) : `<div class="card"><div class="h"><b>${esc(p.name)}</b>
      <span class="dim" style="font-size:12px">${esc(p.provider)}${p.platform ? " · " + esc(p.platform) : ""}${p.template ? " · template " + esc(String(p.template).slice(0, 24)) : ""}</span></div>
      <div class="meters" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        ${meter("VMs in use", `${p.busy} / ${p.slots}`, pct(p.busy, p.slots), p.busy >= p.slots ? "hot" : "")}
        ${meter("vCPU given", `${p.cpu.used} / ${p.cpu.max}`, pct(p.cpu.used, p.cpu.max))}
        ${meter("RAM given", `${p.ram_gib.used} / ${p.ram_gib.max} GiB`, pct(p.ram_gib.used, p.ram_gib.max))}</div>
      ${p.live ? `<div class="meters" style="grid-template-columns:repeat(2,minmax(0,1fr));margin-top:6px">
        ${meter("CPU used now", `${p.live.cpu_pct}%`, p.live.cpu_pct, p.live.cpu_pct > 85 ? "hot" : p.live.cpu_pct > 60 ? "warm" : "")}
        ${meter("Memory used now", `${p.live.mem_pct}%`, p.live.mem_pct, p.live.mem_pct > 90 ? "hot" : "")}</div>` : ""}
      <div class="muted" style="font-size:13px;margin-top:6px">${p.warm} warm (keeps ${p.warm_target}) · ${p.starting} starting${p.live ? ` · live use averaged over ${p.live.vms} VM(s), from Prism` : ""}</div></div>`).join("");
  const vms = r.vms.map((v) => `<tr><td><code>${esc(v.name)}</code></td><td>${esc(v.pool)}</td>
      <td><span class="tag ${v.state === "running" ? "gold" : v.state === "warm" ? "ok" : ""}">${esc(v.state)}</span></td>
      <td>${esc(v.repo || "-")}${v.job ? `<div class="dim" style="font-size:12px">job ${esc(v.job)}</div>` : ""}</td><td>${esc(v.source || "-")}</td>
      <td class="num">${v.cpu_pct == null ? '<span class="dim">-</span>' : `${v.cpu_pct}%`}</td><td class="num">${v.mem_pct == null ? '<span class="dim">-</span>' : `${v.mem_pct}%`}</td><td class="num">${dur(v.age_s)}</td></tr>`).join("");
  const sources = r.sources.map((s) => `<tr><td><b>${esc(s.name)}</b></td><td>${esc(s.org)}</td><td>${s.labels.map((l) => `<code>${esc(l)}</code>`).join(" ")}</td>
      <td>${s.pools.map(esc).join(", ")}</td><td class="num">${s.running} / ${s.max_parallel}</td></tr>`).join("");
  const job = (j) => `<div style="font-size:13px"><a href="#/runners/log/${j.id}">#${j.id}</a> ${esc(j.project)} ${esc(j.mode === "run" ? "run" : j.target)}
      <span class="tag ${j.state === "done" ? "ok" : j.state === "failed" ? "bad" : "gold"}">${esc(j.state)}</span> <span class="dim">${dur(j.secs)} · ${ago(j.when)}</span></div>`;
  const hostm = (h) => !h ? "" : h.error ? `<div class="muted" style="font-size:12px">use not readable: ${esc(h.error)}</div>` : `<div class="meters" style="grid-template-columns:repeat(3,minmax(0,1fr));margin:6px 0">
      ${h.cpu_pct != null ? meter("CPU", `${h.cpu_pct}%`, h.cpu_pct, h.cpu_pct > 85 ? "hot" : h.cpu_pct > 60 ? "warm" : "") : ""}
      ${h.mem_pct != null ? meter("Memory", `${h.mem_used_gib} / ${h.mem_total_gib} GiB`, h.mem_pct, h.mem_pct > 90 ? "hot" : "") : ""}
      ${h.disk_pct != null ? meter("Disk", `${h.disk_used_gib} / ${h.disk_total_gib} GiB`, h.disk_pct, h.disk_pct > 90 ? "hot" : h.disk_pct > 75 ? "warm" : "") : ""}</div>`;
  const builders = r.builders.map((b) => `<div class="card"><div class="h"><b>${esc(b.name)}</b><span class="dim" style="font-size:12px">${esc(b.kind)} · ${b.queued} queued</span></div>
      ${hostm(b.host)}
      ${b.running.length ? `<h4>Running</h4>${b.running.map(job).join("")}` : '<div class="muted" style="font-size:13px">Idle</div>'}
      ${b.recent.length ? `<h4 style="margin-top:8px">Recent</h4>${b.recent.map(job).join("")}` : ""}</div>`).join("");
  const log = r.log.map((l) => `<tr><td class="muted num" style="white-space:nowrap">${ago(l.ts)}</td><td>${esc(l.action)}</td><td>${esc(l.project)}</td>
      <td style="font-size:12px;overflow-wrap:anywhere">${esc(l.text)}</td></tr>`).join("");
  return `<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:6px"><h1>Runners</h1>${r.demo ? '<span class="tag gold">DEMO</span>' : ""}</div>
  <p class="muted" style="margin:0 0 16px">CI jobs and builds in throwaway VMs (launcher pools) and on the shared builders. Resources are what each live VM was given.</p>
  <h2>Pools</h2><div class="bactive">${pools || '<p class="muted">No pools set up (Settings: launcher.pools).</p>'}</div>
  <h2>Live VMs</h2><div class="card tablewrap"><table><thead><tr><th>VM</th><th>Pool</th><th>State</th><th>Job</th><th>Source</th><th>CPU</th><th>Memory</th><th>Age</th></tr></thead>
    <tbody>${vms || '<tr><td colspan="8" class="muted">No VMs right now.</td></tr>'}</tbody></table></div>
  <h2>Job sources</h2><div class="card tablewrap"><table><thead><tr><th>Source</th><th>Org / repo</th><th>Labels</th><th>Pools</th><th>Running</th></tr></thead>
    <tbody>${sources || '<tr><td colspan="5" class="muted">No job source: queued GitHub jobs are not picked up by the pools.</td></tr>'}</tbody></table></div>
  <h2>Shared builders</h2><div class="bactive">${builders || '<p class="muted">No builders.</p>'}</div>
  <h2>Log</h2><div class="card tablewrap"><table><thead><tr><th>When</th><th>What</th><th>Project</th><th>Detail</th></tr></thead>
    <tbody>${log || '<tr><td colspan="4" class="muted">Nothing yet.</td></tr>'}</tbody></table></div>`;
}
async function runnerLogPage(id) {
  let r;
  try { r = await (await fetch(`/api/runners/log/${id}`)).json(); } catch { r = { text: "Could not load the log." }; }
  return `<p><a href="#/runners">&larr; Runners</a></p><h1>Job #${esc(id)} ${r.state ? `<span class="tag">${esc(r.state)}</span>` : ""}</h1>
  <div class="card"><pre style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;max-height:70vh;overflow:auto">${esc(r.text || r.error || "(no log)")}</pre></div>`;
}

// "Needs you" open or folded: remembered per browser (default open)
function needsOpen() { try { return localStorage.getItem("needsOpen") !== "0"; } catch { return true; } }
document.addEventListener("toggle", (e) => {
  if (e.target.matches && e.target.matches("details[data-needs]")) { try { localStorage.setItem("needsOpen", e.target.open ? "1" : "0"); } catch {} }
}, true);

if (location.pathname === "/war" && !location.hash) history.replaceState(null, "", "#/war");
let feed = null, feedCursor = null, startingWar = false, generation = 0;
const inWar = () => location.hash.startsWith("#/war");
async function route() {
  const hash = location.hash || "#/board";
  document.querySelectorAll("[data-nav]").forEach((a) => {
    const on = hash.startsWith("#/" + a.dataset.nav) || (hash.startsWith("#/p/") && a.dataset.nav === "list");
    a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  const isWar = hash.startsWith("#/war"), broadcast = isWar && /[?&]broadcast=1/.test(hash);
  if (!isWar && !$war.hidden) war?.leave?.();
  $war.hidden = !isWar; $app.hidden = isWar;
  document.body.classList.toggle("broadcast", broadcast);   // #/war?broadcast=1: the TV renderer's view, no chrome
  tvButton(isWar && !broadcast);
  if (isWar) {
    // One route owns startup. Later polls replace the board it will hand
    // to the scene when the models are ready.
    if (!feed || startingWar) return;
    if (!war) {
      startingWar = true;
      try {
        const mod = await import("/static/js/war3d.js");
        war = await mod.start($war, feed.projects);
      } finally { startingWar = false; }
    }
    if (inWar() && feed) {
      if (war.outgrown?.(feed.projects)) return location.reload();
      war.update(feed.projects, feed.events, feed.environment, lastOk.wall, feed.builders, {
        poll: lastOk,
        pools: feed.pools, golden_images: feed.golden_images, retired: feed.retired,
        recap: feed.recap, league: feed.league,
      });
      feedCursor = feed.cursor;
      feed.events = [];
    }
    return;
  }
  const y = window.scrollY;
  if (hash.startsWith("#/list")) $app.innerHTML = list();
  else if (hash.startsWith("#/sessions")) $app.innerHTML = sessions();
  else if (hash.startsWith("#/builds")) $app.innerHTML = await buildsPage();
  else if (hash.startsWith("#/runners/log/")) $app.innerHTML = await runnerLogPage(hash.split("/").pop());
  else if (hash.startsWith("#/runners")) $app.innerHTML = await runnersPage();
  else if (hash.startsWith("#/settings")) $app.innerHTML = await settingsPage();
  else if (hash.startsWith("#/p/")) {
    $app.innerHTML = await detail(decodeURIComponent(hash.slice(4)));
    const ob = document.getElementById("ov");                               // status card: loaded after the page shows
    if (ob) ovHtml(ob.dataset.name).then((h) => { if (document.getElementById("ov") === ob) ob.innerHTML = h; });
  }
  else $app.innerHTML = home();
  window.scrollTo(0, y);
}

// ShipOps TV: the button shows on the War Room only when the dashboard has a stream configured (/api/tv)
let tv = null;
let tvConf;
function tvConfig() {
  return tvConf ??= fetch("/api/tv").then((r) => r.json()).catch(() => ({ enabled: false }));
}
async function tvButton(show) {
  const b = document.getElementById("tvbtn"), conf = show ? await tvConfig() : {};
  if (show && !inWar()) return;
  b.hidden = !(show && conf.enabled);
  if (b.hidden && tv?.isOpen()) tv.close();
}
document.getElementById("tvbtn").addEventListener("click", async () => {
  const conf = await tvConfig(); if (!conf.enabled) return;
  tv = tv || (await import("/static/js/tvplayer.js"));
  if (tv.isOpen()) tv.close(); else tv.open(conf.stream_url);
});

let ghPending = null;   // redraws batched into one: a blur (change) and a click can both ask for one in the same moment
function ghRedraw() {
  if (ghPending) return;
  ghPending = setTimeout(() => { ghPending = null; const c = document.getElementById("ghcard"); if (c && c.isConnected) c.outerHTML = githubCard(settingsCache?.github); }, 0);
}
$app.addEventListener("input", (e) => {
  const sx = e.target.closest("[data-sfsecret]");
  if (sx && secEdit) { secEdit.secrets = { ...(secEdit.secrets || {}), [sx.dataset.sfsecret]: sx.value }; return; }
  const sf = e.target.closest("[data-sf]");
  if (sf && secEdit) { const p = sf.dataset.sf;
    if (sf.dataset.size) { const v = secEdit.values[p] = { ...(secEdit.values[p] || {}) }; v[sf.dataset.size] = { ...(v[sf.dataset.size] || {}), [sf.dataset.x]: sf.value }; }
    else if (sf.dataset.opt) { const cur = new Set(secEdit.values[p] || []); sf.checked ? cur.add(sf.dataset.opt) : cur.delete(sf.dataset.opt); secEdit.values[p] = [...cur]; }
    else if (sf.dataset.yaml) secEdit.values[p] = sf.value;
    else if (sf.tagName === "TEXTAREA") secEdit.values[p] = sf.value.split("\n").map((x) => x.trim()).filter(Boolean);
    else secEdit.values[p] = sf.value;
    return; }
  const t = e.target.closest("[data-gh]"); if (!t || !ghEdit) return; const i = +t.dataset.i, k = t.dataset.gh;
  if (k === "acc-name") { const old = ghEdit.accounts[i].name; ghEdit.accounts[i].name = t.value.trim();
    for (const o of ghEdit.owners) for (const v of ["private", "public"]) { o[v] = (o[v] || []).map((n) => (n === old ? t.value.trim() : n)); if (o[v + "_default"] === old) o[v + "_default"] = t.value.trim(); } }
  else if (k === "own-name") { if (ghEdit.default_owner === ghEdit.owners[i].name) ghEdit.default_owner = t.value.trim(); ghEdit.owners[i].name = t.value.trim(); }
  else if (k === "own-label") ghEdit.owners[i].label = t.value;
});
$app.addEventListener("change", (e) => {
  const t = e.target.closest("[data-gh]"); if (!t || !ghEdit) return; const i = +t.dataset.i, k = t.dataset.gh, v = t.dataset.vis;
  if (k === "acc-kind") { ghEdit.accounts[i].kind = t.value; ghRedraw(); }
  else if (k === "acc-access") ghEdit.accounts[i].access = t.value;
  else if (k === "own-tone") ghEdit.owners[i].tone = t.value;
  else if (k === "def-owner") ghEdit.default_owner = t.value;
  else if (k === "own-acc") { const o = ghEdit.owners[i]; o[v] = (o[v] || []).filter((n) => n !== t.value); if (t.checked) o[v].push(t.value);
    if (!o[v].includes(o[v + "_default"])) o[v + "_default"] = o[v][0] || null; ghRedraw(); }
  else if (k === "own-def") ghEdit.owners[i][v + "_default"] = t.value;
  else if (k === "acc-name" || k === "own-name") ghRedraw();
});
$app.addEventListener("click", async (e) => {
  const cp = e.target.closest("[data-copy]");
  if (cp) {                                                                     // copy button (SSH command)
    try { await navigator.clipboard.writeText(cp.dataset.copy); cp.textContent = "copied"; }
    catch (err) { const r = document.createRange(); r.selectNodeContents(cp.previousElementSibling); getSelection().removeAllRanges(); getSelection().addRange(r); cp.textContent = "select + copy"; }
    setTimeout(() => { cp.textContent = "copy"; }, 1500); return;
  }
  const sr = e.target.closest("[data-saver-revoke]");
  if (sr && saverKeys) {                                                        // a screensaver key: revoke (that laptop stops showing it)
    if (!confirm("Revoke this screensaver key? That laptop's screensaver stops showing the War Room.")) return;
    sr.disabled = true;
    const r = await fetch(`/api/screensaver/keys/${Number(sr.dataset.saverRevoke)}/revoke`, { method: "POST", headers: { "X-ShipOps-Token": saverKeys.csrf } });
    if (!r.ok) { sr.disabled = false; alert((await r.json()).error || "refused"); return; }
    route(); return;
  }
  const rq = e.target.closest("[data-req]");
  if (rq) {                                                                     // a request: done / rejected (the VM is told)
    const note = rq.dataset.state === "rejected" ? prompt("Why is it rejected? (the project agent sees this)") : prompt("Note for the project agent (optional)") ;
    if (note === null || (rq.dataset.state === "rejected" && !note.trim())) return;
    rq.disabled = true;
    const r = await fetch(`/api/requests/${rq.dataset.req}`, { method: "POST", headers: { "Content-Type": "application/json", "X-ShipOps-Token": data.csrf }, body: JSON.stringify({ state: rq.dataset.state, note }) });
    if (!r.ok) { rq.disabled = false; alert((await r.json()).error || "refused"); return; }
    const ob = document.getElementById("ov"); if (ob) ob.innerHTML = await ovHtml(ob.dataset.name);
    return;
  }
  const g = e.target.closest("[data-gh]");
  if (g && g.tagName === "BUTTON" && g.dataset.gh === "tok-save") {            // paste a token: write-only, never shown again
    const acc = g.dataset.acc, box = [...document.querySelectorAll("input[data-tok]")].find((x) => x.dataset.tok === acc);
    if (!box || !box.value.trim()) return;
    g.disabled = true;
    try {
      const r = await fetch("/api/settings/github/token", { method: "POST", headers: { "Content-Type": "application/json", "X-ShipOps-Token": settingsCache.csrf },
        body: JSON.stringify({ account: acc, token: box.value.trim() }) });
      const out = await r.json().catch(() => ({}));
      box.value = "";
      ghTokMsg[acc] = { ok: r.ok, text: out.message || out.error || `HTTP ${r.status}` };
      if (r.ok) { route(); return; }
    } catch (err) { ghTokMsg[acc] = { ok: false, text: "could not reach ShipOps" }; }
    g.disabled = false; ghRedraw(); return;
  }
  if (g && (g.tagName === "BUTTON")) {
    const k = g.dataset.gh, i = +g.dataset.i;
    if (k === "edit") { ghEdit = JSON.parse(JSON.stringify(settingsCache.github.edit)); ghTones = settingsCache.github.tones || ghTones; ghErr = ""; }
    else if (k === "cancel") { ghEdit = null; ghErr = ""; }
    else if (k === "acc-add") ghEdit.accounts.push({ name: "", kind: "org" });
    else if (k === "acc-del") { const n = ghEdit.accounts[i].name; ghEdit.accounts.splice(i, 1);
      for (const o of ghEdit.owners) for (const v of ["private", "public"]) { o[v] = (o[v] || []).filter((x) => x !== n); if (o[v + "_default"] === n) o[v + "_default"] = o[v][0] || null; } }
    else if (k === "own-add") ghEdit.owners.push({ name: "", label: "", tone: "", private: [], public: [] });
    else if (k === "own-del") ghEdit.owners.splice(i, 1);
    else if (k === "save") {
      g.disabled = true;
      try {
        const r = await fetch("/api/settings/github", { method: "POST", headers: { "Content-Type": "application/json", "X-ShipOps-Token": settingsCache.csrf }, body: JSON.stringify(ghEdit) });
        const out = await r.json().catch(() => ({}));
        if (r.ok) { ghEdit = null; ghErr = ""; route(); return; }
        ghErr = out.error || `could not save (HTTP ${r.status})`;
      } catch (err) { ghErr = "could not reach ShipOps"; }
    }
    ghRedraw(); return;
  }
  const sessBtn = e.target.closest("[data-session-start]");
  if (sessBtn) {
    const name = sessBtn.dataset.sessionStart, win = window.open("", "_blank");
    sessBtn.disabled = true; sessBtn.textContent = "Starting (wakes the VM if it is off)...";
    try {
      const r = await fetch(`/api/projects/${encodeURIComponent(name)}/session`, { method: "POST", headers: { "X-ShipOps-Token": data.csrf } });
      const out = await r.json().catch(() => ({}));
      if (!out.link) throw new Error(out.error || "failed");
      if (win) win.location = out.link; else location.href = out.link;
      sessBtn.disabled = false; sessBtn.textContent = "Open session";
    } catch (err) { win?.close(); sessBtn.disabled = false; sessBtn.textContent = String(err.message || err).slice(0, 80); }
    return;
  }
  const ls = e.target.closest("[data-login-start]");
  if (ls) {
    const name = ls.dataset.loginStart, win = window.open("", "_blank");   // opened now: phones block windows opened later
    ls.disabled = true; ls.textContent = "Starting (wakes the VM if it is off)...";
    try {
      const r = await fetch(`/api/projects/${encodeURIComponent(name)}/login`, { method: "POST", headers: { "X-ShipOps-Token": data.csrf } });
      const out = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(out.error || "failed");
      if (out.already) { win?.close(); ls.textContent = "Already logged in"; return; }
      if (win) win.location = out.link; else location.href = out.link;
      ls.outerHTML = `<a class="btn" href="${esc(out.link)}" target="_blank" rel="noopener noreferrer">${icon("key")}Open sign-in again</a>${codeBox({ name })}`;
    } catch (err) { win?.close(); ls.disabled = false; ls.textContent = "Log in failed, try again"; ls.title = String(err.message || err); }
    return;
  }
  const lc = e.target.closest("[data-login-code]");
  if (lc) {
    const box = lc.closest(".login-code"), input = box.querySelector("input"), code = input.value.trim();
    if (!code) { input.focus(); return; }
    lc.disabled = true; lc.textContent = "Checking...";
    try {
      const r = await fetch(`/api/projects/${encodeURIComponent(lc.dataset.loginCode)}/login/code`, { method: "POST",
        headers: { "X-ShipOps-Token": data.csrf, "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
      const out = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(out.error || out.detail || out.state || "failed");
      box.outerHTML = `<span class="tag ok">Logged in</span>`;
    } catch (err) { lc.disabled = false; lc.textContent = "Done"; input.setCustomValidity(""); input.value = ""; input.placeholder = `Not accepted: ${String(err.message || err).slice(0, 60)}`; }
    return;
  }
  const ap = e.target.closest("[data-approve]");
  if (ap) { ap.disabled = true; ap.textContent = "Working...";
    try {
      const r = await fetch(`/api/projects/${encodeURIComponent(ap.dataset.approve)}/approve`, { method: "POST", headers: { "X-ShipOps-Token": data.csrf } });
      const out = await r.json().catch(() => ({}));
      ap.textContent = r.ok ? "Done" : "Failed"; if (!r.ok) ap.title = out.error || "";
    } catch (err) { ap.textContent = "Failed"; }
    setTimeout(refresh, 1500); return; }
  const se = e.target.closest("[data-sec-edit]");
  if (se) { const sec = settingsCache.sections.find((x) => x.name === se.dataset.secEdit); const prev = secEdit?.name;
    secEdit = { name: sec.name, values: Object.fromEntries(sec.fields.map((f) => [f.path, JSON.parse(JSON.stringify(f.value ?? null))])) }; secErr = "";
    if (prev) secRedraw(prev); secRedraw(sec.name); return; }
  if (e.target.closest("[data-sec-cancel]")) { const n = secEdit?.name; secEdit = null; secErr = ""; if (n) secRedraw(n); return; }
  const ss = e.target.closest("[data-sec-save]");
  if (ss && secEdit) { ss.disabled = true; const n = secEdit.name;
    try {
      const r = await fetch(`/api/settings/section/${encodeURIComponent(n)}`, { method: "POST", headers: { "Content-Type": "application/json", "X-ShipOps-Token": settingsCache.csrf }, body: JSON.stringify({ ...secEdit.values, ...(secEdit.secrets ? { __new_secrets__: secEdit.secrets } : {}) }) });
      const out = await r.json().catch(() => ({}));
      if (r.ok) { const i = settingsCache.sections.findIndex((x) => x.name === n); settingsCache.sections[i] = out.section; secEdit = null; secErr = ""; secRedraw(n); return; }
      secErr = out.error || `could not save (HTTP ${r.status})`;
    } catch (err) { secErr = "could not reach ShipOps"; }
    secRedraw(n); return; }
  if (e.target.closest("[data-recheck]")) { recheckAsked = true; route(); setTimeout(route, 8000); return; }
  const f = e.target.closest("[data-filter]"); if (f) { listFilter = f.dataset.filter; route(); return; }
  const th = e.target.closest("th[data-sort]");
  if (th) { const k = th.dataset.sort; listSort = { key: k, dir: listSort.key === k ? -listSort.dir : (k === "name" || k === "state" || k === "model" ? 1 : -1) }; route(); }
});
$app.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("th[data-sort]")) e.target.click(); });

const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : !matchMedia("(prefers-color-scheme: light)").matches; };
const themeIcon = () => { const b = document.getElementById("theme"); b.innerHTML = icon(isDark() ? "sun" : "moon"); b.setAttribute("aria-label", isDark() ? "Switch to light theme" : "Switch to dark theme"); };
document.getElementById("mark").innerHTML = icon("logo");
document.querySelectorAll("[data-icon]").forEach((e) => (e.innerHTML = icon(e.dataset.icon)));
themeIcon();
document.getElementById("theme").addEventListener("click", () => {
  const root = document.documentElement, dark = root.dataset.theme ? root.dataset.theme === "dark" : !matchMedia("(prefers-color-scheme: light)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("shipops-theme", root.dataset.theme); } catch (err) { /* private mode: fine */ }
  themeIcon();
});

const feedTimeout = 45000;
let activePoll = null;
function updateLive() {
  document.getElementById("live").classList.toggle("stale", !lastOk || performance.now() - lastOk.at >= feedTimeout);
}

async function refresh(navigate = false) {
  const room = inWar(), started = performance.now();
  // A slow TV poll can span multiple timer ticks. Don't supersede it on
  // every tick or all replies slower than the interval will be discarded.
  if (room && (activePoll || lastOk)) updateLive();
  if (activePoll) {
    if (room && !navigate && started - activePoll.started < feedTimeout) return;
    activePoll.controller.abort();
  }
  const poll = room ? {started, controller:new AbortController()} : null;
  activePoll = poll;
  const id = ++generation;
  const since = feedCursor ? "?since=" + encodeURIComponent(feedCursor) : "";
  try {
    const r = room ? await fetch("/api/tv/feed" + since, {signal:poll.controller.signal}) : await fetch("/api/projects");
    if (!r.ok) throw Error(r.status);
    const next = await r.json();
    if (id !== generation || room !== inWar() || !Array.isArray(next.projects)) return;
    if (room) {
      // A suspended tab may finish reading the body before the next tick.
      if (performance.now() - started >= feedTimeout) { updateLive(); return; }
      feed = next;
      // An empty baseline is safe to acknowledge immediately. Until the
      // scene consumes events, let the journal replay or withdraw them.
      if (!next.events?.length) feedCursor = next.cursor;
    } else data = next;
    // A failed refresh reuses the last successful delivery. The journal
    // cursor can stay unchanged across distinct polls of the same board.
    lastOk = {id, at: performance.now(), wall: Date.now()};
    document.getElementById("demo").hidden = !next.demo;
    window.__shipopsDemo = next.demo;
  } catch (e) { if (id !== generation || room !== inWar()) return; }
  finally { if (activePoll === poll) activePoll = null; }
  updateLive();
  if (navigate) route();
  else if (location.hash.startsWith("#/settings") && (ghEdit || secEdit || [...document.querySelectorAll("input[data-tok]")].some((x) => x.value || x === document.activeElement))) { /* editing or pasting: keep the page */ }
  else if (!location.hash.startsWith("#/p/") || !document.querySelector(".hero")) route();
  else if (document.getElementById("pipe")) {   // project page: only the pipeline and status cards are refreshed in place
    const box = document.getElementById("pipe"), html = await pipelineHtml(box.dataset.name);
    if (document.getElementById("pipe") === box) box.innerHTML = html;
    const ob = document.getElementById("ov");
    if (ob) { const oh = await ovHtml(ob.dataset.name); if (document.getElementById("ov") === ob) ob.innerHTML = oh; }
  }

}

document.addEventListener("toggle", (e) => { const d = e.target; if (d.matches?.("details.cfg")) d.open ? openSections.add(d.dataset.sec) : openSections.delete(d.dataset.sec); }, true);
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  feed = null;
  feedCursor = null;
  if (inWar()) { data = { projects: [], summary: { stages: [], waiting: [] } }; $app.replaceChildren(); route(); }
  refresh(true);
});
refresh();
setInterval(refresh, 15000);
