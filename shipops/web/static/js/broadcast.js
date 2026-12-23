// Broadcast overlay for the War Room: live scorebar, kill-feed, caster lower-third, big call-outs and a minimap.
// Events come from real project changes (stage, load, logins, PRs); caster lines are written from templates here
// (Vera's colour comes from the local model; both are voiced by Kokoro, see sound.js and tvrender.py).
import { agentShift } from "/static/js/operations.js";
import { confirmedLive, currentReadingEvent, exhaustedQuota, fieldReport, projectAtTime, urgent } from "/static/js/fielddesk.js";
import { icon } from "/static/js/icons.js";
import { esc } from "/static/js/panel.js";
const ICON = { deploy: "rocket", merge: "check", pr: "pr", attack: "alert", repelled: "shield", login: "key", new: "build", stage: "up", warm: "moon", weather: "storm", "ci-pass": "check", "ci-fail": "alert", harbour: "box", export: "box", sailed: "box" };
const fmtTok = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n || 0));
const MODEL = (p) => p?.model || "the agents";
const RICH = {
  attack: ["{p} reports load {load}. Machine contact on the perimeter."],
  "ci-fail": ["The build failed at {p}. The crew is checking the damage."],
  "ci-pass": ["Checks passed at {p}. The gate still needs clearance."],
};
const CASTER = {
  "login-restored": ["Login restored at {p}."],
  image: ["New image built for {p}. Watch the harbour."],
  merge: ["Merge confirmed at {p}."],
  release: ["Release tagged at {p}."],
  "release-live": ["Release live at {p}."],
  "release-deployed": ["Release deployed at {p}."],
  resize: ["The machine allocation at {p} has changed."],
  "golden-start": ["The armoury has started a golden image build."],
  "golden-ready": ["Golden image ready at the armoury."],
  "golden-failed": ["Golden image build failed at the armoury."],
  "tokens-low": ["{p} is running low on compute. Watch the reserve gauge."],
  "tokens-critical": ["We’re nearly out of tokens at {p}. Watch the reserve gauge."],
  "tokens-empty": ["{p} has hit its limit. Hold the harvesters."],
  "quota-reset": ["Fresh allocation confirmed for {p}."],
  "limit-cleared": ["Rate limit lifted at {p}."],
  "local-unavailable": ["The local GPU is unavailable at {p}."],
  "local-restored": ["The local GPU is available again at {p}."],
  budget: ["{p} has reached its spending limit."],
  attack: ["Heavy load at {p}. The perimeter is under pressure."],
  repelled: ["Load has eased at {p}. The machines are withdrawing."],
  deploy: ["{p} deployed. Convoy moving out."],
  live: ["{p} is live. Raise the flag."],
  pr: ["New pull request from {p}. Convoy headed to the Gate."],
  stage: ["{p} has moved to {s}."],
  new: ["New outpost on the map. Callsign {p}."],
  login: ["Supply link down at {p}. Commander needed."],
  "login-expiring": ["The supply link at {p} needs renewal."],
  needs: ["Command, {p} needs a decision. Check your dispatches."],
  "gate-refused": ["The Gate refused a request from {p}."],
  "scan-blocked": ["Inspection stopped a shipment from {p} at the Gate."],
  "vault-open": ["The vault opened for {p}."],
  harbour: ["An image for {p} has arrived at the harbour."],
  export: ["{p} has been published."],
  sailed: ["The shipment from {p} has left the harbour."],
};
const pick = (a) => a[Math.floor(Math.random() * a.length)];
const css = `
.bc-top{position:absolute;left:50%;top:10px;transform:translateX(-50%);display:flex;gap:0;font:600 13px system-ui;color:#fff;z-index:3;filter:drop-shadow(0 4px 10px rgba(0,0,0,.5))}
.bc-top>div{padding:7px 14px;background:linear-gradient(#1b2330,#10151d);border:1px solid #2c3a4f}
.bc-live{background:linear-gradient(#c62a2a,#8f1515)!important;letter-spacing:.12em}.bc-live i{display:inline-block;width:8px;height:8px;border-radius:50%;background:#fff;margin-right:6px;animation:bc-b 1s infinite}
.bc-stat b{color:#ffc857;font-size:15px;margin-left:6px}@keyframes bc-b{50%{opacity:.2}}
.bc-feed{position:absolute;right:12px;top:64px;width:330px;display:flex;flex-direction:column;gap:6px;z-index:3}
.bc-item{display:flex;gap:8px;align-items:center;padding:7px 10px;font:600 13px system-ui;color:#fff;background:rgba(12,16,22,.86);border-left:4px solid #2fb8a8;border-radius:3px;animation:bc-in .35s ease-out}
.bc-item.tone-violet{border-left-color:#8b6fd8}.bc-item.tone-gold{border-left-color:#d4a72c}.bc-item.tone-ok{border-left-color:#3fb950}.bc-item.attack{border-left-color:#ff4b3a}.bc-item small{color:#9fb0c4;font-weight:500;margin-left:auto}
@keyframes bc-in{from{transform:translateX(40px);opacity:0}}
.bc-third{position:absolute;left:50%;bottom:30px;transform:translateX(-50%);width:min(860px,90vw);display:flex;z-index:3;filter:drop-shadow(0 6px 14px rgba(0,0,0,.6))}
.bc-third .who{display:flex;align-items:center;gap:6px;background:#ffc857;color:#1a1206;font:800 13px system-ui;padding:12px 14px;letter-spacing:.08em;white-space:nowrap}
.bc-third .say{flex:1;background:linear-gradient(90deg,rgba(14,20,30,.95),rgba(14,20,30,.8));color:#fff;font:700 17px system-ui;padding:11px 16px;min-height:22px}
.bc-third.overheard .who small{font:700 .72em monospace;letter-spacing:.12em;border-left:1px solid #1a120680;padding-left:7px;margin-left:2px}
.bc-third.overheard .say{font-style:italic;color:#ffdce7;border-bottom:2px dashed #fda5c1;background:repeating-linear-gradient(0deg,rgba(253,165,193,.09) 0 1px,transparent 1px 4px),rgba(24,12,20,.94)}
.bc-call{position:absolute;left:0;right:0;top:38%;text-align:center;z-index:4;pointer-events:none;opacity:0;transition:opacity .25s}
.bc-call div{display:inline-block;font:900 clamp(26px,5vw,56px) system-ui;letter-spacing:.06em;color:#fff;padding:10px 40px;background:linear-gradient(90deg,transparent,rgba(198,42,42,.92) 15%,rgba(198,42,42,.92) 85%,transparent);text-shadow:0 3px 0 #5a0d0d;transform:skewX(-8deg)}
.bc-call.good div{background:linear-gradient(90deg,transparent,rgba(31,122,77,.92) 15%,rgba(31,122,77,.92) 85%,transparent);text-shadow:0 3px 0 #0b3a22}
.bc-tick{position:absolute;left:0;right:0;bottom:0;height:20px;z-index:3;overflow:hidden;background:#0b1118;border-top:1px solid #2c3a4f;font:600 12px/20px system-ui;color:#c9d4e2;white-space:nowrap}
.bc-tick b{color:#ffc857;background:#c62a2a;color:#fff;padding:0 8px;position:absolute;left:0;top:0;bottom:0;z-index:1;letter-spacing:.1em;font-size:11px}
.bc-tick span{display:inline-block;padding-left:100%;animation:bc-scroll var(--dur,60s) linear infinite}.bc-tick i{font-style:normal;color:#5fe3cf;margin:0 10px}
@keyframes bc-scroll{to{transform:translateX(-100%)}}@media (prefers-reduced-motion:reduce){.bc-tick span{animation:none;padding-left:90px}}
.bc-mini{position:absolute;left:12px;bottom:30px;width:210px;height:150px;z-index:3;border:2px solid #2c3a4f;background:#0b1118;border-radius:4px}
@media (min-width:701px) and (max-width:1340px){.bc-third{left:236px;right:12px;width:auto;transform:none}}
.bc-clock{white-space:nowrap}
.bc-top{font-family:system-ui;font-variant-numeric:tabular-nums;letter-spacing:.045em;white-space:nowrap}
.bc-top>div,.bc-third .say{background:rgba(8,18,22,.93);border-color:#33494d}
.bc-top .bc-live{background:#ab392d!important}
.bc-third .say{border-bottom:2px solid #627470}
.bc-mini{border-color:#536866;box-shadow:0 6px 18px #0005}
.wr-ride{position:absolute;top:64px;right:12px;z-index:4;width:330px;box-sizing:border-box;display:grid;grid-template-columns:auto minmax(0,1fr);gap:5px 12px;align-items:center;text-align:left;cursor:pointer;--signal:#88ddca;background:linear-gradient(110deg,#203437fa,#0b171cf7);border:1px solid #546967;border-left:4px solid var(--signal);color:#e9f2ef;padding:9px 12px;box-shadow:0 4px 14px #0004;font:600 13px/1.3 system-ui}
.wr-ride[hidden]{display:none}
.wr-ride:hover,.wr-ride:focus-visible{outline:2px solid #ffc857;outline-offset:1px}
.wr-ride[data-tone=stop]{--signal:#ff8976}
.wr-ride[data-tone=pending]{--signal:#9ed8fa}
.wr-ride[data-tone=low]{--signal:#ffbb4f}
.wr-ride small{font:700 11px monospace;text-transform:uppercase;letter-spacing:.08em;color:#c0d4ce}
.wr-ride b,.wr-ride strong{text-align:right;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wr-ride b{font-size:15px}.wr-ride b:after{content:" ↗";color:#acc3bc}
.wr-ride strong{color:var(--signal);font-size:12px}
.bc-feed:has(~ .wr-ride:not([hidden])){top:136px}
@media(max-width:700px){.wr-ride{top:88px;right:8px;width:calc(100% - 16px);gap:3px 6px;padding:7px;font-size:12px}.wr-ride:not([hidden])~.wr-console{top:150px;max-height:calc(100% - 282px)}}
@media(max-width:700px) and (max-height:460px){.wr-ride:not([hidden])~.wr-console{max-height:calc(100% - 190px)}}
.wr-console{position:absolute;left:16px;top:16px;z-index:3;width:min(310px,calc(100vw - 60px));padding:12px;color:#dae6df;background:linear-gradient(137deg,#1e3032fa,#0c181cf5 42%,#101e23fa);border:1px solid #576868;border-top:3px solid #e5ad55;box-shadow:0 8px 26px #03070859;max-height:calc(100% - 248px);overflow:auto;scrollbar-width:thin;scrollbar-color:#526468 transparent;font:13px system-ui}
.wr-console [hidden],.wr-console[hidden]{display:none!important}
.wr-console button{font:600 12px/1.25 system-ui;min-width:0;cursor:pointer;background:#1a2c31;color:#dce7e4;border:1px solid #33484b;border-radius:2px;padding:7px 6px}
.wr-console button:hover,.wr-console button:focus-visible{background:#28444c;border-color:#e5bb79;color:#fff}
.wr-console button:focus-visible{outline:2px solid #f3bf70;outline-offset:-2px}
.wr-console .wr-name{display:flex;align-items:center;gap:11px;padding:0 1px 12px;font:850 17px/1.1 system-ui;letter-spacing:.055em;color:#f2efdf}
.wr-name svg{width:30px;height:32px;flex-shrink:0}
.wr-name small{display:block;margin-top:5px;font:600 10px monospace;letter-spacing:.145em;color:#98bdb5}
.wr-console .wr-fold{padding:0;width:26px;height:26px;line-height:1;font-size:17px;margin-left:auto}
.wr-tools,.wr-tracks,.wr-alerts,.wr-contacts{display:flex;gap:4px;flex-wrap:wrap}
.wr-console .wr-tools button,.wr-tracks button,.wr-alerts button,.wr-contacts button{flex:auto}
.wr-console .wr-tools button{background:#0a171b;color:#bfcecb;font-size:11px;text-transform:capitalize}
.wr-console>a{display:block;margin:7px 0;font-size:11px}
.wr-console .wr-alerts button,.wr-console .wr-contacts button{border-color:#b6834e;background:#332a21;color:#ffd08a;margin-top:6px}
.wr-modes{display:flex;gap:1px;margin-top:10px;background:#0a1417}
.wr-console .wr-mode{display:flex;flex:1;align-items:center;justify-content:center;gap:5px;padding:10px 0;background:transparent;color:#a5bbb9;border:0;border-radius:0;border-bottom:2px solid #34474b;font-size:12px}
.wr-console .wr-mode[aria-pressed=true]{color:#ffd58b;background:#393126;border-bottom-color:#f9b758}
.wr-mode svg{flex-shrink:0}
.wr-console .wr-heading{display:flex;align-items:center;gap:10px;margin:14px 0 7px;font:600 10px/1.2 monospace;color:#92bcb6;letter-spacing:.16em;text-transform:uppercase}
.wr-heading:after{content:'';flex:1;height:1px;background:#324849}
.wr-positions{display:grid;grid-template-columns:1fr 1fr;gap:3px}
.wr-console .wr-positions button{text-align:left;padding:7px 5px 7px 10px;display:flex;align-items:center;gap:10px}
.wr-positions button:before{content:'';width:5px;height:5px;border:1px solid #7b9898;transform:rotate(45deg)}
.wr-positions button:hover:before,.wr-positions button:focus-visible:before{background:#ffcb73;border-color:#ffcb73}
.wr-console .wr-note{font:12px/1.5 system-ui;color:#aac0c0;margin:8px 0}
.wr-records{display:grid;grid-template-columns:minmax(0,1fr);gap:5px}
.wr-console .wr-record{--signal:#79dbc7;text-align:left;display:grid;grid-template-columns:minmax(0,1fr);gap:6px;padding:9px;border-left:2px solid var(--signal);font-variant-numeric:tabular-nums}
.wr-record[data-rank="0"]{border-left-color:#4d676c}
.wr-record[data-rank="1"]{--signal:#85deea}
.wr-standby,.wr-also{font-size:11px;line-height:1.4;white-space:normal}
.wr-standby{color:#99d9e4}
.wr-also{color:var(--signal)}
.wr-record[data-rank="2"]{--signal:#ffc565}
.wr-record[data-rank="3"],.wr-record[data-rank="4"]{--signal:#ff9480}
.wr-project{display:flex;justify-content:space-between;gap:7px;align-items:center}
.wr-project b{white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.wr-project strong{color:var(--signal);font-size:11px;flex-shrink:0}
.wr-window{--balance:#79dbc7;display:grid;grid-template-columns:1.6em minmax(16px,1fr) 5.1em 9em;align-items:center;gap:5px;font-size:11px;white-space:nowrap}
.wr-window[data-level="low"]{--balance:#ffc565}
.wr-window[data-level="critical"],.wr-window[data-level="empty"]{--balance:#ff9480}
.wr-period{color:#bcd1cd;font:700 11px monospace;text-transform:uppercase}
.wr-measure,.wr-reset{text-align:right}
.wr-measure{color:var(--balance)}
.wr-reset{color:#c8d8d6;font-weight:500}
.wr-window[data-level="empty"] .wr-gauge{background:repeating-linear-gradient(115deg,#7d463f 0 2px,#472c2a 2px 5px)}
.wr-usage{overflow-wrap:anywhere;font:12px/1.3 monospace;color:#bfd0cb}
.wr-haul{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:3px 7px;border-top:1px solid #30494b;padding-top:6px;font:600 11px/1.3 system-ui;text-align:right;color:#e0edeb}
.wr-haul b{color:#7fe9da}
.wr-haul[data-bay="local"] b{color:#94caff}
.wr-haul small{grid-column:1/-1;font-size:11px;color:#ffc565}
.wr-gauge{height:5px;background:#081316}
.wr-gauge i{display:block;height:100%;background:var(--balance)}
.wr-console.wr-folded{width:auto;padding:7px 9px}
.wr-console.wr-folded>:not(.wr-name),.wr-console.wr-folded .wr-name small{display:none!important}
.wr-console.wr-folded .wr-name{padding:0;font-size:12px;letter-spacing:.08em}
.wr-console.wr-folded .wr-name svg{width:18px;height:20px}
@media (max-width:1440px){.wr-console{top:58px}}
@media (max-width:1100px){.wr-console{max-height:calc(100% - 222px)}}
@media (max-width:700px),(max-height:620px){.wr-console{top:50px;left:8px;max-height:calc(100% - 236px);max-width:calc(100vw - 42px)}.bc-mini,.bc-feed{display:none}}
@media(max-width:700px){.wr-console{top:88px;z-index:4;max-height:calc(100% - 220px)}}
@media(max-height:460px){.wr-console{top:6px;max-height:calc(100% - 50px);z-index:4}}
@media(max-width:370px){.wr-mode svg{display:none}.wr-console .wr-name{font-size:14px}.wr-console .wr-positions button{font-size:11px;gap:5px}}
@media (max-width:970px){.bc-top>div{padding:6px 8px}.bc-feed{top:94px;width:205px}}

@media (max-width:700px){.bc-tick{font-size:11px}.bc-feed{width:220px;top:132px}.bc-mini{display:none}.bc-top{top:50px;left:8px;right:8px;transform:none;font-size:10px;justify-content:center}.bc-top>div{padding:4px 6px}.bc-top .bc-wx,.bc-top .bc-stat:last-child{display:none}.bc-third .say{font-size:14px}.bc-third .who{font-size:11px;padding:10px}}`;

export function createBroadcast(el, { onFocus, onSay, onLine, free = () => true }) {
  const style = document.createElement("style"); style.textContent = css; el.appendChild(style);
  const top = document.createElement("div"); top.className = "bc-top";
  top.innerHTML = `<div class="bc-live"><i></i>${window.__shipopsDemo ? "DEMO" : window.__shipopsLead ? "DELAYED" : "LIVE"}</div><div class="bc-clock">--:--</div><div class="bc-wx">--</div>
    <div class="bc-stat">DEPLOYS<b id="bc-dep">0</b></div><div class="bc-stat">PRs<b id="bc-pr">0</b></div>
    <div class="bc-stat">TOKENS<b id="bc-tok">—</b></div><div class="bc-stat">REPELLED<b id="bc-rep">0</b></div>`;
  const feed = document.createElement("div"); feed.className = "bc-feed";
  const third = document.createElement("div"); third.className = "bc-third"; third.innerHTML = `<div class="who">${icon("mic", 14)} ROOK</div><div class="say">The Token Wars · 2028  /  Frontline desk</div>`;
  const call = document.createElement("div"); call.className = "bc-call"; call.innerHTML = "<div></div>";
  const ticker = document.createElement("div"); ticker.className = "bc-tick"; ticker.innerHTML = "<b>NEWS</b><span></span>";
  el.append(top, feed, third, call, ticker);
  const span = ticker.querySelector("span"), counter = top.querySelector("#bc-tok");
  let previous = "";
  // Run only when the scene presents a snapshot or retires a reading.
  // The live header and scrolling news share one measured total.
  function refreshHeadlines(projects, checksFor) {
    const h = [];
    let tokens = null;
    for (const p of projects) {
      if (p.tokens != null) tokens = (tokens ?? 0) + p.tokens;
      const name = p.name.toUpperCase(), waiting = agentShift(p)?.waiting;
      if (waiting) h.push(`${name} · ${waiting} agent${waiting === 1 ? "" : "s"} awaiting input`);
      if (p.provider === "local") {
        if (p.local_available === false) h.push(`${name} · local GPU offline`);
      } else {
        if (p.rate_limited) h.push(`${name} · rate limited`);
        if (exhaustedQuota(p)) h.push(`${name} · quota empty`);
        else if (p.pressure === "critical" || p.pressure === "low") h.push(`${name} · quota ${p.pressure}`);
      }
      const pending = checksFor?.(p.name);
      if (pending) h.push(`${name} · checks pending · ${pending}`);
      if (p.dispatches?.length) h.push(`${name} · ${p.dispatches.length} open dispatches`);
      if (p.busyness === "overloaded") h.push(`${name} under heavy load (${p.load ?? "?"})`);
      if (p.parked) h.push(`${name} is parked: code only, no VM yet`);
      else if (["Idea", "VM up", "Building"].includes(p.stage)) h.push(`${name} under construction${p.percent == null ? "" : " · " + p.percent + "% done"}`);
      else if (p.stage === "PR open") h.push(`${name} has a pull request open`);
      else if (confirmedLive(p)) h.push(`${name} is live${p.stage === "Public" ? " and public" : ""}`);
      else if (p.stage === "Deployed") h.push(`${name} deployed`);
      else if (p.stage === "Public") h.push(`${name} is public`);
      if (p.release === "building") h.push(`${name} · building release images`);
      if (p.release === "built") h.push(`${name} · release images built`);
      if (p.pipeline?.live === "failed") h.push(`${name} · live check failed`);
      if (p.login === "wrong_auth" || p.login === "needs_login") h.push(`${name} · supply link cut`);
    }
    const total = tokens == null ? "—" : fmtTok(tokens);
    if (counter.textContent !== total) counter.textContent = total;
    if (tokens != null) h.push(`${total} recorded tokens`);
    const html = h.map(x => x.replace(/[&<>]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;"}[c]))).join("<i>·</i>");
    if (html === previous) return;
    previous = html;
    span.innerHTML = html;
    span.style.setProperty("--dur", `${Math.max(30, h.join("").length / 7)}s`);
  }
  const tally = { dep: 0, pr: 0, rep: 0 };
  let typing = null, callT = null, contact = null, lastSay = performance.now(), idleK = 0;
  const recentlyRead = new Map();

  // Recheck the displayed report on a poll or a reading deadline. The
  // timestamped event history is independent of the live caption and voice.
  // `shown` is the line in the caption bar. Its voice is never cut: a caption
  // whose reading is gone stays until the last word and leaves with it.
  let reading, shown = null, expired = false, stalled = false;
  function hide() {
    clearInterval(typing);
    reading = null;
    third.querySelector(".say").textContent = "";
    third.style.display = "none";
  }
  function stall() {
    clearInterval(typing);
    third.classList.remove("overheard");
    third.style.display = "";
    third.querySelector(".who").textContent = "RADIO";
    third.querySelector(".say").textContent = "Feed interrupted. Showing the last observation.";
  }
  function review(projectAt) {
    if (contact && !currentReadingEvent(contact, projectAt(contact.project))) clearCall();
    if (!reading) return;
    const p = projectAt(reading.name);
    if (p && reading.valid(p)) return;
    reading = null;
    if (shown?.withdraw?.()) expired = true;
    else hide();
  }
  // Ask for the air. The caption changes when the voice gets its turn.
  function say(line, who = "ROOK", source, how = {}) {
    const turn = { ...how, show: item => show(item, line, who, source, how), end(item) {
      if (item === shown) {
        shown = null;
        if (stalled) stall();
        else if (expired || how.overheard) hide();
      }
      how.end?.(item);
    } };
    return onSay ? onSay(line, who, source, turn) : show({}, line, who, source, how);
  }
  function show(item, line, who, source, how) {
    shown = item;
    expired = false;
    reading = source;
    third.style.display = "";
    third.classList.toggle("overheard", !!how.overheard);
    if (!how.overheard) lastSay = performance.now();
    third.querySelector(".who").innerHTML = `${icon("mic", 14)} ${who}${how.overheard ? " <small>INTERCEPTED</small>" : ""}`;
    third.querySelector(".who").style.background = who === "MACHINE" ? "#fda5c1" : who === "VERA" ? "#5fe3cf" : "#ffc857";
    const out = third.querySelector(".say"); clearInterval(typing); out.textContent = ""; let i = 0;
    typing = setInterval(() => { out.textContent = line.slice(0, ++i) + (how.overheard && i < line.length ? "▒" : ""); if (i >= line.length) clearInterval(typing); }, 22);
  }
  const quiet = /[?&]quiet=1/.test(location.hash);   // ?quiet=1: no big call-outs (close-ups, screenshots)
  function clearCall() {
    clearTimeout(callT);
    contact = null;
    call.style.opacity = "0";
  }
  function callout(text, good, source = null) {
    if (quiet) return;
    contact = source;
    call.className = "bc-call" + (good ? " good" : ""); call.firstChild.textContent = text; call.style.opacity = "1";
    clearTimeout(callT); callT = setTimeout(clearCall, 2600);
  }
  function event(e) {
    const item = document.createElement("div");
    item.className = `bc-item tone-${e.p?.owner_tone || "blue"} ${e.type === "attack" || e.type === "ci-fail" || e.type === "security-alert" ? "attack" : ""}`;
    item.innerHTML = `<span style="display:flex">${icon(ICON[e.icon || e.type] || "dot")}</span><span>${esc(e.text)}</span><small>${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</small>`;
    feed.prepend(item); while (feed.children.length > 6) feed.lastChild.remove();
    setTimeout(() => { item.style.transition = "opacity 1s"; item.style.opacity = "0"; setTimeout(() => item.remove(), 1000); }, 25000);
    const p = e.p || {}, rich = (RICH[e.type] || []).filter((l) => (!l.includes("{load}") || p.load != null) && (!l.includes("{agents") || p.agents) && (!l.includes("{tok}") || p.tokens));
    const pool = rich.length && (Math.random() < 0.6 || !CASTER[e.type]) ? rich : CASTER[e.type];
    if (!e.quiet && (e.type.startsWith("health-") || e.type === "security-alert") && e.text) say(e.text, "VERA", undefined, { rank: urgent(e.type) ? "alert" : "news" });
    let source;
    if (pool && !e.quiet) source = sayEvent(e, pick(pool).replace("{p}", e.project?.toUpperCase() || "").replace("{s}", (e.stage || "").toUpperCase()).replace("{w}", (e.weather || "").toUpperCase()).replace("{t}", e.tag || "")
      .replace("{tok}", fmtTok(p.tokens)).replace("{agents}", p.agents || "").replace("{agentsN}", p.agents === 1 ? "One agent" : `${p.agents} agents`).replace("{load}", p.load ?? "").replace("{model}", MODEL(p)));
    if (!e.quiet && e.type === "attack") callout(`BASE UNDER ATTACK · ${e.project.toUpperCase()}`, false, e);
    if (e.type === "deploy") { tally.dep++; if (!e.quiet) callout(`${e.project.toUpperCase()} DEPLOYED`, true); }
    if (!e.quiet && e.type === "live") callout(`${e.project.toUpperCase()} · LIVE CHECK PASSED`, true, e);
    if (e.type === "repelled") { tally.rep++; if (!e.quiet) callout("ATTACK REPELLED", true, e); }
    if (e.type === "pr") tally.pr++;
    if (!e.quiet && e.project && onFocus && e.focus !== false) onFocus(e.project, source);   // focus: false = the caller points the camera itself
    top.querySelector("#bc-dep").textContent = tally.dep; top.querySelector("#bc-pr").textContent = tally.pr; top.querySelector("#bc-rep").textContent = tally.rep;
  }
  function reportSource({type, project, p}, measured) {
    const supply = type.startsWith("tokens-") || type.startsWith("login") ||
      type === "limit-cleared" || type === "quota-reset" || type === "local-unavailable" || type === "local-restored";
    if (!p || !(supply || type === "live" || type === "release-live" || type === "attack" || type === "repelled" || type === "needs" ||
        (type === "pr" && measured))) return;
    // The severity alone misses a new balance, limiting window or reason
    // for a stop. Keep only the facts needed to verify the spoken line.
    const {provider, harness, load} = p;
    function valid(displayed) {
      // A reply can finish loading after a deadline but before the next
      // animation frame. Check the displayed board at the instant of use.
      const at = Date.now()/1000;
      const latest = projectAtTime(displayed, at);
      if (supply && (latest.provider !== provider || latest.harness !== harness)) return false;
      if (type === "needs" && !(latest.needs_count > 0)) return false;
      if (type === "attack" && !measured && latest.load !== load) return false;
      const event = {type, project, p:latest};
      return currentReadingEvent(event, latest, at, p) && fieldReport(event, at) === measured;
    }
    return {name:project, valid};
  }
  function sayEvent(e, line) {
    const report = e.type.startsWith("golden-") || e.type.startsWith("tokens-") ||
      e.type.startsWith("login-") || e.type === "quota-reset" || e.type === "resize" ||
      e.type === "local-unavailable" || e.type === "local-restored";
    const measured = fieldReport(e);
    const source = reportSource(e, measured);
    line = measured || line;
    const said = say(line, report ? "VERA" : "ROOK", source, { rank: urgent(e.type) ? "alert" : "news" });
    onLine?.(e, line, report, source, said);
    return source;
  }
  // Between events the caster talks about the state of play. Reuse the
  // same wording to check whether a specific claim is still supported.
  function idleLines(p) {
    const lines = [];
    const waiting = agentShift(p)?.waiting;
    if (waiting) lines.push(waiting === 1 ? `One agent at ${p.name} is waiting for your input.` :
      `${waiting} agents at ${p.name} are waiting for your input.`);
    else if (p.needs_count || p.prs_waiting) lines.push(`Commander, ${p.name} needs a human decision.`);
    else if (p.dispatches?.length) lines.push(`${p.name} has ${p.dispatches.length} open dispatches.`);
    if (p.busyness === "overloaded") lines.push(`${p.name} is under heavy load.`);
    if (p.pressure === "critical") lines.push(`Reserves critical at ${p.name}.`);
    return lines;
  }
  function idle(projects) {
    const lines = [];
    for (const p of projects) for (const text of idleLines(p)) lines.push({name:p.name, text});
    const now = performance.now();
    for (const [text, expiry] of recentlyRead) if (now >= expiry) recentlyRead.delete(text);
    for (let i = 0; i < lines.length; i++) {
      const {name, text} = lines[idleK++ % lines.length];
      if (recentlyRead.has(text)) continue;
      recentlyRead.set(text, now + 180000);
      say(text, "VERA", {name, valid:p => idleLines(p).includes(text)}, {rank:"reply"});
      break;
    }
  }
  function tick({ projects, weather: w, observed, stale = false, guided = false }) {
    if (stale) {
      clearCall();
      reading = null;
      stalled = true;
      top.querySelector(".bc-live").textContent = "STALE";
      if (!shown?.withdraw?.()) stall();
      refreshHeadlines([]);
      lastSay = performance.now();
      return;
    }
    const label = top.querySelector(".bc-live");
    stalled = false;
    if (label.textContent === "STALE") {
      label.textContent = window.__shipopsDemo ? "DEMO" : window.__shipopsLead ? "DELAYED" : "LIVE";
      if (third.querySelector(".who").textContent === "RADIO") third.querySelector(".say").textContent = "Feed restored";
    }
    if (!guided && performance.now() - lastSay > 20000 && free()) { lastSay = performance.now(); idle(projects); }
    const tz = w?.tz || "UTC";
    const stamp = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit",
      ...(observed ? { second: "2-digit" } : {}) }).format(new Date(observed || Date.now()));
    // The scene's monotonic heartbeat drives the STALE badge above.
    const prefix = observed ? "AS OF " : "";
    top.querySelector(".bc-clock").textContent = prefix + stamp + " " + tz;
    const wx = icon({ clear: "sun", partly: "cloud", cloudy: "cloud", fog: "fog", drizzle: "rain", rain: "rain", storm: "storm", snow: "cloud" }[w?.kind] || "cloud", 14);
    top.querySelector(".bc-wx").innerHTML = `<span style="display:inline-flex;align-items:center;gap:6px">${wx} ${w?.temp != null ? Math.round(w.temp) + "°C" : ""}</span>`;
  }
  // Past footage must never carry the live badge.
  function badge(recap) {
    const label = top.querySelector(".bc-live");
    if (label.textContent === "STALE") return;
    label.innerHTML = recap ? "RECAP" : "<i></i>" + (window.__shipopsDemo ? "DEMO" : window.__shipopsLead ? "DELAYED" : "LIVE");
    label.style.cssText = recap ? "background:#ffc857!important;color:#1a1206" : "";
  }
  // A voice without a caption is about to talk. Do not leave the last line under it.
  function clear() { if (!shown && !stalled) hide(); }
  return { event, tick, say, review, refreshHeadlines, badge, clear };
}
