// Project panel for the War Room: tap a base to see the project and act on it (open the Claude/OpenCode session,
// the repo, PRs). Side panel on wide screens, bottom sheet on phones. Values come straight from /api/projects.
import { icon } from "/static/js/icons.js";
const STAGES = ["Idea", "VM up", "Building", "PR open", "Deployed", "Public"];   // same order as the API
const css = `
.pp{position:absolute;z-index:6;right:12px;top:64px;width:320px;max-height:calc(100% - 140px);overflow:auto;color:#e9eef5;font:13px/1.45 system-ui,sans-serif;
  background:rgba(10,14,20,.95);border:1px solid #2c3a4f;border-radius:8px;box-shadow:0 12px 30px rgba(0,0,0,.55);padding:14px 16px 16px;animation:pp-in .2s ease-out}
.pp[hidden]{display:none}@keyframes pp-in{from{transform:translateX(24px);opacity:0}}
.pp h2{margin:0;font:800 18px system-ui,sans-serif;letter-spacing:.01em;word-break:break-word}
.pp .close{display:grid;place-items:center;position:absolute;right:8px;top:8px;width:30px;height:30px;border-radius:6px;border:1px solid #2c3a4f;background:#141b25;color:#e9eef5;font-size:16px;cursor:pointer}
.pp .chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 4px}.pp .chip{font:700 11px system-ui;letter-spacing:.06em;text-transform:uppercase;padding:2px 7px;border-radius:999px;background:#1d2633;color:#b9c6d6}
.pp .chip.tone-blue{background:#123a37;color:#7fe9da}.pp .chip.tone-violet{background:#2a2148;color:#c9b8ff}.pp .chip.tone-gold{background:#3a2f12;color:#f2cc60}.pp .chip.tone-ok{background:#12351f;color:#7ee2a8}
.pp .chip.active{background:#173a1f;color:#8ff09a}.pp .chip.warm{background:#3a3115;color:#ffd77a}.pp .chip.cold{background:#1d2633;color:#98a6b8}.pp .chip.alert{background:#4a1714;color:#ffb0a6}
.pp .idea{color:#b9c6d6;margin:4px 0 10px}
.pp .stages{display:grid;grid-template-columns:repeat(6,1fr);gap:3px;margin:6px 0 2px}.pp .stages i{height:6px;border-radius:2px;background:#232d3a}.pp .stages i.done{background:#ffc857}.pp .stages i.now{background:linear-gradient(90deg,#ffc857 var(--pct),#232d3a var(--pct))}
.pp .stage-label{display:flex;justify-content:space-between;font-size:12px;color:#b9c6d6;margin-bottom:10px}.pp .stage-label b{color:#ffc857}
.pp dl{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;margin:0 0 12px}.pp dt{font:700 10px system-ui;letter-spacing:.08em;text-transform:uppercase;color:#7f8ea3}.pp dd{margin:0;font-variant-numeric:tabular-nums;font-weight:600}
.pp .meter{height:4px;border-radius:2px;background:#232d3a;margin-top:3px}.pp .meter i{display:block;height:100%;border-radius:2px;background:#5fe3cf}.pp .meter i.hot{background:#ff6b5a}
.pp .wait{background:#2a2412;border:1px solid #5a4a1a;border-radius:6px;padding:8px 10px;margin:0 0 12px;color:#ffe2a0}.pp .wait b{display:block;font:700 10px system-ui;letter-spacing:.08em;text-transform:uppercase;color:#ffc857;margin-bottom:2px}
.pp .acts{display:flex;flex-wrap:wrap;gap:6px}.pp .acts a{flex:1 1 auto;text-align:center;text-decoration:none;font:700 12px system-ui;padding:8px 10px;border-radius:6px;border:1px solid #2c3a4f;background:#141b25;color:#e9eef5}
.pp .acts a.main{background:#ffc857;border-color:#ffc857;color:#1a1206}.pp .acts a:focus-visible,.pp .close:focus-visible{outline:2px solid #ffc857;outline-offset:2px}
.pp .none{color:#7f8ea3;font-size:12px}
@media (max-width:700px){.pp{background:#0a0e14;left:0;right:0;top:auto;bottom:0;width:auto;max-height:62%;border-radius:12px 12px 0 0;padding-bottom:calc(16px + env(safe-area-inset-bottom,0px));animation-name:pp-up}@keyframes pp-up{from{transform:translateY(30px);opacity:0}}}`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTok = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n || 0));
const safeUrl = (u) => (/^https:\/\//.test(u || "") ? u : null);
const ago = (ts) => { if (!ts) return "-"; const s = Date.now() / 1000 - ts; return s < 90 ? "just now" : s < 5400 ? Math.round(s / 60) + " min ago" : s < 129600 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago"; };

export function createPanel(el, { onClose, detailHref }) {
  const style = document.createElement("style"); style.textContent = css; el.appendChild(style);
  const box = document.createElement("aside"); box.className = "pp"; box.hidden = true; box.setAttribute("aria-label", "Project"); el.appendChild(box);
  let current = null;
  function render(p) {
    const si = Math.max(0, p.stage_index ?? STAGES.indexOf(p.stage)), pct = Math.max(4, Math.min(100, p.percent || 0));
    const alert = p.busyness === "overloaded" ? "under attack" : p.login_alert ? "lost login mid-job" : null;
    const links = Object.entries(p.links || {}).map(([k, u]) => [k, safeUrl(u)]).filter(([, u]) => u);
    const repo = p.repo && /^[\w.-]+\/[\w.-]+$/.test(p.repo) ? `https://github.com/${p.repo}` : null;
    const session = safeUrl(p.session_url);
    const mem = p.mem_pct, hotLoad = p.busyness === "overloaded";
    box.innerHTML = `<button class="close" aria-label="Close">${icon("x")}</button>
      <h2>${esc(p.name)}</h2>
      <div class="chips"><span class="chip tone-${esc(p.owner_tone || "blue")}">${esc(p.owner_label || p.owner)}</span><span class="chip ${esc(p.state)}">${esc(p.state)}</span>${alert ? `<span class="chip alert">${alert}</span>` : ""}</div>
      ${p.idea ? `<p class="idea">${esc(p.idea)}</p>` : ""}
      <div class="stages" aria-hidden="true">${STAGES.map((s, i) => `<i class="${i < si ? "done" : i === si ? "now" : ""}" style="--pct:${pct}%"></i>`).join("")}</div>
      <div class="stage-label"><span>${esc(p.stage)}</span><b>${p.percent ?? 0}%</b></div>
      <dl>
        <div><dt>Agent</dt><dd>${p.model ? `${p.harness === "opencode" ? "OpenCode" : "Claude"} · ${esc(p.model)}` : "-"}</dd></div>
        <div><dt>Agents running</dt><dd>${p.agents ?? 0}</dd></div>
        <div><dt>Load</dt><dd>${p.load ?? "-"} <span class="none">${esc(p.busyness || "")}</span><div class="meter"><i class="${hotLoad ? "hot" : ""}" style="width:${Math.min(100, (p.load || 0) * 10)}%"></i></div></dd></div>
        <div><dt>Memory</dt><dd>${mem != null ? mem + "%" : "-"}<div class="meter"><i class="${mem > 85 ? "hot" : ""}" style="width:${mem || 0}%"></i></div></dd></div>
        <div><dt>Tokens</dt><dd>${fmtTok(p.tokens)}</dd></div>
        ${p.llm ? `<div><dt>Model spend</dt><dd>${Number(p.llm.spend || 0).toFixed(2)}${p.llm.max_budget ? ` / ${p.llm.max_budget}` : ""}<div class="meter"><i class="${p.llm.max_budget && p.llm.spend / p.llm.max_budget > 0.8 ? "hot" : ""}" style="width:${p.llm.max_budget ? Math.min(100, 100 * p.llm.spend / p.llm.max_budget) : 0}%"></i></div></dd></div>` : ""}
        <div><dt>Runs on</dt><dd>${esc(p.runs_on || "-")}</dd></div>
        <div><dt>Last activity</dt><dd>${ago(p.updated)}</dd></div>
        <div><dt>Commits today</dt><dd>${p.commits_today ?? 0}</dd></div>
      </dl>
      ${(p.drift || []).length ? `<div class="wait" style="background:#3a1512;border-color:#7a2a22;color:#ffc4bb"><b style="color:#ff8a7a">Setup problem</b>${p.drift.map(esc).join("<br>")}</div>` : ""}
      ${(p.waiting || []).length ? `<div class="wait"><b>Waiting on you</b>${p.waiting.map(esc).join("<br>")}</div>` : ""}
      <div class="acts">
        ${session ? `<a class="main" href="${esc(session)}" target="_blank" rel="noopener">Open session</a>` : ""}
        ${repo ? `<a href="${esc(repo)}" target="_blank" rel="noopener">Repo</a>` : ""}
        ${links.map(([k, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(k)}</a>`).join("")}
        ${detailHref ? `<a href="${esc(detailHref(p))}">Details</a>` : ""}
      </div>
      ${!session && !repo && !links.length ? `<p class="none">No session or repo yet.</p>` : ""}`;
    box.querySelector(".close").onclick = () => close();
  }
  function open(p) { current = p.name; render(p); box.hidden = false; }
  function close() { if (box.hidden) return; box.hidden = true; current = null; onClose?.(); }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  return { open, close, update(p) { if (current === p.name && !box.hidden) { const sc = box.scrollTop; render(p); box.scrollTop = sc; } }, get current() { return current; } };
}
