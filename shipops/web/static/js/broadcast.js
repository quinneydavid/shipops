// Broadcast overlay for the War Room: live scorebar, kill-feed, caster lower-third, big call-outs and a minimap.
// Events come from real project changes (stage, load, logins, PRs); caster lines are written from templates here
// (Vera's colour comes from the local model; both are voiced by Kokoro, see sound.js and tvrender.py).
import { icon } from "/static/js/icons.js";
const ICON = { deploy: "rocket", merge: "check", pr: "pr", attack: "alert", repelled: "shield", login: "key", new: "build", stage: "up", warm: "moon", weather: "storm", "ci-pass": "check", "ci-fail": "alert", harbour: "box" };
const fmtTok = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n || 0));
const nth = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
const MODEL = (p) => (p?.model ? `${p.harness === "opencode" ? "OpenCode" : "Claude"} on ${p.model}` : "the agents");
// lines that use the project's real numbers; {p} name, {n} nth event of this kind today, {tok} tokens, {agents}, {load}, {model}
const RICH = {
  pr: ["{p} with its {n} pull request today, {model} is on fire!", "Another PR from {p}, that's {n} today. {agentsN} grinding on it!"],
  deploy: ["{p} goes LIVE! {tok} tokens went into that one, and it landed clean!", "Deploy number {n} for {p} today, the convoy rolls in!"],
  attack: ["{p} is pinned at load {load}! {agentsN} fighting for the CPU in there!", "Load {load} at {p}, the raiders are pouring over the walls!"],
  commit: [],
  repelled: ["{p} is back under control, load is down and the base holds!", "Defence holds at {p}! {model} keeps building through it."],
  "ci-pass": ["Green across the board for {p}, those units are veterans now!"],
  "ci-fail": ["Red build at {p}! One unit down, back to the drawing board.", "CI fails for {p}, that's a casualty on the field."],
};
const CASTER = {
  attack: ["{p} IS UNDER ATTACK! The CPU is pinned, that base is taking a beating!", "Oh no, raiders all over {p}, the load is through the roof!"],
  repelled: ["And {p} holds! The attack is beaten off, what a defence!", "Reinforcements arrive and {p} is back under control!"],
  deploy: ["{p} goes LIVE! The convoy has landed, that's a clean deploy!", "There it is, {p} is deployed, the crowd goes wild!"],
  pr: ["{p} opens a pull request, the tank rolls out of the factory!", "New PR from {p}, this one looks dangerous!"],
  stage: ["{p} advances to {s}! Look at that build order!", "{p} moves into {s}, they are not slowing down!"],
  new: ["A new base! {p} breaks ground in the Build Yard!", "Fresh construction: {p} has entered the game!"],
  login: ["{p} has lost its uplink, someone needs to log in!", "Comms down at {p}, waiting on the commander!"],
  weather: ["Weather on the battlefield: {w}! This changes everything!", "And the conditions turn: {w} over the base!"],
  harbour: ["{p} image {t} arrives at the harbour.", "Ship alongside: {p} image {t} arrives at the harbour, the crane is on it."],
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
.bc-call{position:absolute;left:0;right:0;top:38%;text-align:center;z-index:4;pointer-events:none;opacity:0;transition:opacity .25s}
.bc-call div{display:inline-block;font:900 clamp(26px,5vw,56px) system-ui;letter-spacing:.06em;color:#fff;padding:10px 40px;background:linear-gradient(90deg,transparent,rgba(198,42,42,.92) 15%,rgba(198,42,42,.92) 85%,transparent);text-shadow:0 3px 0 #5a0d0d;transform:skewX(-8deg)}
.bc-call.good div{background:linear-gradient(90deg,transparent,rgba(31,122,77,.92) 15%,rgba(31,122,77,.92) 85%,transparent);text-shadow:0 3px 0 #0b3a22}
.bc-tick{position:absolute;left:0;right:0;bottom:0;height:20px;z-index:3;overflow:hidden;background:#0b1118;border-top:1px solid #2c3a4f;font:600 12px/20px system-ui;color:#c9d4e2;white-space:nowrap}
.bc-tick b{color:#ffc857;background:#c62a2a;color:#fff;padding:0 8px;position:absolute;left:0;top:0;bottom:0;z-index:1;letter-spacing:.1em;font-size:11px}
.bc-tick span{display:inline-block;padding-left:100%;animation:bc-scroll var(--dur,60s) linear infinite}.bc-tick i{font-style:normal;color:#5fe3cf;margin:0 10px}
@keyframes bc-scroll{to{transform:translateX(-100%)}}@media (prefers-reduced-motion:reduce){.bc-tick span{animation:none;padding-left:90px}}
.bc-mini{position:absolute;left:12px;bottom:30px;width:210px;height:150px;z-index:3;border:2px solid #2c3a4f;background:#0b1118;border-radius:4px}
@media (max-width:700px){.bc-tick{font-size:11px}.bc-feed{width:220px;top:132px}.bc-mini{display:none}.bc-top{top:50px;left:8px;right:8px;transform:none;font-size:10px;justify-content:center}.bc-top>div{padding:4px 6px}.bc-top .bc-wx,.bc-top .bc-stat:last-child{display:none}.bc-third .say{font-size:14px}.bc-third .who{font-size:11px;padding:10px}}`;

export function createBroadcast(el, { onFocus, zones, onSay, onLine }) {
  const style = document.createElement("style"); style.textContent = css; el.appendChild(style);
  const top = document.createElement("div"); top.className = "bc-top";
  top.innerHTML = `<div class="bc-live"><i></i>LIVE</div><div class="bc-clock">--:--</div><div class="bc-wx">--</div>
    <div class="bc-stat">DEPLOYS<b id="bc-dep">0</b></div><div class="bc-stat">PRs<b id="bc-pr">0</b></div>
    <div class="bc-stat">TOKENS<b id="bc-tok">0</b></div><div class="bc-stat">REPELLED<b id="bc-rep">0</b></div>`;
  const feed = document.createElement("div"); feed.className = "bc-feed";
  const third = document.createElement("div"); third.className = "bc-third"; third.innerHTML = `<div class="who">${icon("mic", 14)} ROOK</div><div class="say">Welcome to ShipOps Live!</div>`;
  const call = document.createElement("div"); call.className = "bc-call"; call.innerHTML = "<div></div>";
  const mini = document.createElement("canvas"); mini.className = "bc-mini"; mini.width = 420; mini.height = 300;
  const ticker = document.createElement("div"); ticker.className = "bc-tick"; ticker.innerHTML = "<b>NEWS</b><span></span>";
  el.append(top, feed, third, call, mini, ticker);
  let tickerAt = -1e9;
  // headlines from the real project list: stages, waiting items, busy bases, deploys; rebuilt every 45 s
  function headlines(projects) {
    const h = [];
    for (const p of projects) {
      const name = p.name.toUpperCase();
      if (p.waiting?.length) h.push(`${name} waits on the commander: ${p.waiting.join(", ")}`);
      if (p.busyness === "overloaded") h.push(`${name} under heavy load (${p.load ?? "?"})`);
      if (p.parked) h.push(`${name} is parked: code only, no VM yet`);
      else if (["Idea", "VM up", "Building"].includes(p.stage)) h.push(`${name} under construction, ${p.percent ?? 0}% done`);
      else if (p.stage === "PR open") h.push(`${name} has a pull request open (${p.percent}%)`);
      else if (p.stage === "Deployed" || p.stage === "Public") h.push(`${name} is live${p.stage === "Public" ? " and public" : ""}`);
      if (p.login_alert) h.push(`${name} lost its login mid-job`);
    }
    const tok = projects.reduce((a, x) => a + (x.tokens || 0), 0);
    h.push(`${fmtTok(tok)} tokens spent across ${projects.length} projects`);
    return h;
  }
  const tally = { dep: 0, pr: 0, rep: 0 }, today = new Map();   // "type|project" -> count
  let typing = null, callT = null, lastSay = performance.now(), idleK = 0;

  function say(line, who = "ROOK") {
    lastSay = performance.now(); onSay?.(line, who); third.querySelector(".who").innerHTML = `${icon("mic", 14)} ${who}`;
    third.querySelector(".who").style.background = who === "VERA" ? "#5fe3cf" : "#ffc857";
    const out = third.querySelector(".say"); clearInterval(typing); out.textContent = ""; let i = 0;
    typing = setInterval(() => { out.textContent = line.slice(0, ++i); if (i >= line.length) clearInterval(typing); }, 22);
  }
  const quiet = /[?&]quiet=1/.test(location.hash);   // ?quiet=1: no big call-outs (close-ups, screenshots)
  function callout(text, good) {
    if (quiet) return;
    call.className = "bc-call" + (good ? " good" : ""); call.firstChild.textContent = text; call.style.opacity = "1";
    clearTimeout(callT); callT = setTimeout(() => (call.style.opacity = "0"), 2600);
  }
  function event(e) {
    const item = document.createElement("div");
    item.className = `bc-item tone-${e.p?.owner_tone || "blue"} ${e.type === "attack" || e.type === "ci-fail" ? "attack" : ""}`;
    item.innerHTML = `<span style="display:flex">${icon(ICON[e.icon || e.type] || "dot")}</span><span>${e.text}</span><small>${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</small>`;
    feed.prepend(item); while (feed.children.length > 6) feed.lastChild.remove();
    setTimeout(() => { item.style.transition = "opacity 1s"; item.style.opacity = "0"; setTimeout(() => item.remove(), 1000); }, 25000);
    const key = `${e.type}|${e.project}`, n = (today.get(key) || 0) + 1; today.set(key, n);
    const p = e.p || {}, rich = (RICH[e.type] || []).filter((l) => (!l.includes("{load}") || p.load != null) && (!l.includes("{agents") || p.agents) && (!l.includes("{tok}") || p.tokens));
    const pool = rich.length && (Math.random() < 0.6 || !CASTER[e.type]) ? rich : CASTER[e.type];
    if (pool && !e.quiet) sayEvent(e, pick(pool).replace("{p}", e.project?.toUpperCase() || "").replace("{s}", (e.stage || "").toUpperCase()).replace("{w}", (e.weather || "").toUpperCase()).replace("{t}", e.tag || "")
      .replace("{n}", nth(n)).replace("{tok}", fmtTok(p.tokens)).replace("{agents}", p.agents || "").replace("{agentsN}", p.agents === 1 ? "One agent" : `${p.agents} agents`).replace("{load}", p.load ?? "").replace("{model}", MODEL(p)));
    if (e.type === "attack") callout(`BASE UNDER ATTACK · ${e.project.toUpperCase()}`);
    if (e.type === "deploy") { tally.dep++; callout(`${e.project.toUpperCase()} IS LIVE`, true); }
    if (e.type === "repelled") { tally.rep++; callout("ATTACK REPELLED", true); }
    if (e.type === "pr") tally.pr++;
    if (e.project && onFocus && e.focus !== false) onFocus(e.project);   // focus: false = the caller points the camera itself
    top.querySelector("#bc-dep").textContent = tally.dep; top.querySelector("#bc-pr").textContent = tally.pr; top.querySelector("#bc-rep").textContent = tally.rep;
  }
  function sayEvent(e, line) { say(line); onLine?.(e, line); }
  // between events the caster talks about the state of play, using the real numbers
  function idle(projects) {
    const live = projects.filter((p) => p.state !== "idea"), tok = projects.reduce((a, p) => a + (p.tokens || 0), 0);
    const top = [...projects].sort((a, b) => (b.tokens || 0) - (a.tokens || 0))[0], busy = projects.filter((p) => p.busyness === "busy" || p.busyness === "overloaded");
    const building = projects.filter((p) => !p.parked && ["Idea", "VM up", "Building"].includes(p.stage)), waiting = projects.flatMap((p) => (p.waiting || []).map((w) => [p.name, w]));
    const lines = [
      `${fmtTok(tok)} tokens spent across the map. ${top ? top.name.toUpperCase() + " leads with " + fmtTok(top.tokens) + "." : ""}`,
      busy.length ? `${busy.length} base${busy.length > 1 ? "s" : ""} working hard right now: ${busy.map((p) => p.name.toUpperCase()).join(", ")}.` : "All quiet on the field, the agents are resting.",
      building.length ? `${building.length} under construction. Watch the cranes at ${building.map((p) => p.name.toUpperCase()).slice(0, 3).join(", ")}.` : "No construction right now, every base is standing.",
      waiting.length ? `${waiting[0][0].toUpperCase()} is waiting on the commander: ${waiting[0][1]}.` : `${live.length} projects on the map and nothing waiting on you.`,
      weather?.kind === "storm" ? "Storm over the battlefield, the lamps are on." : null,
    ].filter(Boolean);
    say(lines[idleK++ % lines.length]);
  }
  let weather = null;
  function tick({ projects, weather: w, camera }) {
    weather = w; if (performance.now() - lastSay > 20000) idle(projects);
    if (performance.now() - tickerAt > 45000) { tickerAt = performance.now(); const h = headlines(projects), span = ticker.querySelector("span");
      span.innerHTML = h.map((x) => x.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]))).join("<i>·</i>"); span.style.setProperty("--dur", `${Math.max(30, h.join("").length / 7)}s`); }
    const tz = w?.tz || "UTC";
    top.querySelector(".bc-clock").textContent = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit" }).format(new Date()) + " SGT";
    const wx = icon({ clear: "sun", partly: "cloud", cloudy: "cloud", fog: "fog", drizzle: "rain", rain: "rain", storm: "storm", snow: "cloud" }[w?.kind] || "cloud", 14);
    top.querySelector(".bc-wx").innerHTML = `<span style="display:inline-flex;align-items:center;gap:6px">${wx} ${w?.temp != null ? Math.round(w.temp) + "°C" : ""}</span>`;
    top.querySelector("#bc-tok").textContent = (projects.reduce((a, p) => a + (p.tokens || 0), 0) / 1e6).toFixed(1) + "M";
    const x = mini.getContext("2d"); x.clearRect(0, 0, 420, 300); x.fillStyle = "#1d2a1c"; x.fillRect(0, 0, 420, 300);
    const sx = (v) => (v + 60) / 120 * 420, sz = (v) => (v + 40) / 80 * 300;
    x.fillStyle = "#1f4f66"; x.fillRect(sx(2), 0, sx(7) - sx(2), 300);
    for (const z of Object.values(zones)) { x.fillStyle = "#4a4d44"; x.fillRect(sx(z.x - z.w / 2), sz(z.z - z.d / 2), z.w / 120 * 420, z.d / 80 * 300); }
    for (const p of projects) { if (!p.pos) continue; x.fillStyle = p.busyness === "overloaded" ? "#ff4b3a" : p.owner_tone === "violet" ? "#b39bff" : "#5fe3cf";
      x.beginPath(); x.arc(sx(p.pos.x), sz(p.pos.z), 6, 0, 7); x.fill(); }
    if (camera) { x.strokeStyle = "#ffffff"; x.lineWidth = 2; x.strokeRect(sx(camera.x) - 40, sz(camera.z) - 28, 80, 56); }
  }
  return { event, tick, say };
}
