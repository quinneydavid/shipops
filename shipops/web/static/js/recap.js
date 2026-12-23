// Two broadcast segments for the TV channel: "Previously on The Token Wars" and the daily league table.
// Both only tell what the feed already measured. They never enter the event feed, so nothing here can
// raise an alarm, move a unit or change a counter. A live lead story ends either of them after the sentence on air.
import { esc } from "/static/js/panel.js";

// One family tells one story per base: only its latest event airs. Higher weights air first.
const BEATS = new Map([
  ["attack", ["load", 90, "{p} came under heavy load, with machines at the perimeter."]],
  ["repelled", ["load", 85, "the load eased at {p} and the machines withdrew."]],
  ["tokens-empty", ["supply", 84, "{p} ran into its usage limit."]],
  ["limit-cleared", ["supply", 70, "the rate limit lifted at {p}."]],
  ["login", ["login", 82, "{p} lost its login."]],
  ["login-restored", ["login", 70, "the login came back at {p}."]],
  ["release-live", ["release", 80, "{p} put a release live."]],
  ["live", ["release", 78, "{p} passed its live check."]],
  ["export", ["export", 77, "{p} was published."]],
  ["release-deployed", ["release", 76, "{p} deployed a release."]],
  ["deploy", ["release", 74, "{p} deployed. A convoy moved out."]],
  ["release", ["release", 60, "{p} tagged a release."]],
  ["ci-fail", ["checks", 75, "checks failed at {p}."]],
  ["ci-pass", ["checks", 58, "checks passed at {p}."]],
  ["merge", ["merge", 55, "the Gate cleared a merge for {p}."]],
]);
const count = v => Number.isSafeInteger(v) && v >= 0;
const DAY = 86400, SETTLED = 600;   // Younger than ten minutes is still news, not history.
const RECAP_HOURS = [8, 13, 18, 22], LEAGUE_MINUTE = 30, SLOT_MINUTES = 10;
export const LEAGUE_ROWS = 6;

const formats = new Map();
export function localTime(at, tz) {
  let f = formats.get(tz);
  if (!f) formats.set(tz, f = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hourCycle: "h23", weekday: "short",
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }));
  const parts = Object.fromEntries(f.formatToParts(at * 1000).map(p => [p.type, p.value]));
  return { hour: +parts.hour, minute: +parts.minute, clock: `${parts.hour}:${parts.minute}`,
    date: `${parts.weekday} ${parts.day} ${parts.month}`, day: `${parts.year} ${parts.month} ${parts.day}` };
}

function when(then, now) {
  const part = then.hour < 6 ? "night" : then.hour < 12 ? "morning" : then.hour < 18 ? "afternoon" : "evening";
  if (then.day !== now.day) return part === "night" ? "Early yesterday" : "Yesterday " + part;
  return part === "night" ? "Overnight" : "This " + part;
}

// Three or four settled events, oldest first. Fewer than three is not a story.
export function recapBeats(history, has, at, tz) {
  const latest = new Map();
  for (const e of Array.isArray(history) ? history : []) {
    const beat = BEATS.get(e?.type);
    if (!beat || !count(e.at) || at - e.at < SETTLED || at - e.at >= DAY || !has(e.project)) continue;
    const key = beat[0] + " " + e.project, last = latest.get(key);
    if (!last || e.at > last.at || (e.at === last.at && beat[1] > last.weight))
      latest.set(key, { project: e.project, at: e.at, weight: beat[1], text: beat[2] });
  }
  const chosen = [], perBase = new Map();
  for (const b of [...latest.values()].sort((a, b) => b.weight - a.weight || b.at - a.at)) {
    if ((perBase.get(b.project) || 0) >= 2) continue;
    perBase.set(b.project, (perBase.get(b.project) || 0) + 1);
    if (chosen.push(b) === 4) break;
  }
  if (chosen.length < 3) return [];
  chosen.sort((a, b) => a.at - b.at);
  const now = localTime(at, tz);
  let before;
  return chosen.map((b, i) => {
    const time = localTime(b.at, tz), phase = when(time, now);
    const opening = phase === before ? "Then" : phase + ",";
    before = phase;
    return { project: b.project, stamp: (time.day === now.day ? "Today " : "Yesterday ") + time.clock,
      who: i % 2 ? "ROOK" : "VERA", line: opening + " " + b.text.replace("{p}", b.project.toUpperCase()) };
  });
}

// Three points for a release that reached the lab, one for a merge. Both come
// from the same log for every base. Commits only split bases level on points, and
// only when every one of them has a current reading. Otherwise they share the place.
export function leagueTable(league, projects, at) {
  if (!league || !count(league.start) || !count(league.end) || at < league.start || at >= league.end ||
      !Array.isArray(league.bases)) return null;
  const board = new Map(projects.map(p => [p.name, p]));
  const rows = [];
  for (const { project, releases, merges } of league.bases) {
    const p = board.get(project);
    if (!p || !count(releases) || !count(merges)) continue;
    // Yesterday's probe says nothing about today, and an expired one nothing about now.
    const read = count(p.commits_today) && !p.vmExpired && p.probe_at >= league.start && at - p.probe_at < 900;
    const commits = read ? p.commits_today : null, points = releases * 3 + merges;
    if (points || commits) rows.push({ project, tone: p.owner_tone, releases, merges, commits, points });
  }
  if (rows.length < 2) return null;
  rows.sort((a, b) => b.points - a.points || (b.commits ?? -1) - (a.commits ?? -1) || a.project.localeCompare(b.project));
  for (let i = 0; i < rows.length;) {
    let end = i;
    while (end < rows.length && rows[end].points === rows[i].points) end++;
    const level = rows.slice(i, end), split = level.every(r => r.commits !== null);
    for (const r of level) {
      r.rank = i + 1 + (split ? level.filter(o => o.commits > r.commits).length : 0);
      r.shared = level.some(o => o !== r && (!split || o.commits === r.commits));
    }
    i = end;
  }
  return rows;
}

export function leagueLine(rows) {
  const top = rows.filter(r => r.rank === 1), n = top[0].points;
  const score = n + (n === 1 ? " point" : " points"), names = top.map(r => r.project.toUpperCase());
  if (top.length > 2) return `Today's league table. ${top.length} bases share the lead on ${score}.`;
  if (top.length === 2) return `Today's league table. ${names[0]} and ${names[1]} share the lead on ${score}.`;
  return `Today's league table. ${names[0]} leads on ${score}.`;
}

const css = `
.rc{position:absolute;inset:0;z-index:2;pointer-events:none;box-shadow:inset 0 0 22vh 6vh #1a0f02d9;background:rgba(96,62,16,.2)}
.rc.rc-tail{box-shadow:none;background:none}
.rc[hidden],.lg[hidden]{display:none}
.rc-tag{position:absolute;left:50%;top:7.4vh;transform:translateX(-50%);display:flex;white-space:nowrap;font:800 max(15px,2.7vh)/1 system-ui;filter:drop-shadow(0 4px 10px #0008)}
.rc-tag b{background:#ffc857;color:#1a1206;padding:1.2vh 2vh;letter-spacing:.1em}
.rc-tag span{background:rgba(8,18,22,.95);color:#fff;padding:1.2vh 2vh;border:1px solid #33494d;border-left:0;font-variant-numeric:tabular-nums}
.lg{position:absolute;left:50%;top:8vh;transform:translateX(-50%);z-index:5;pointer-events:none;box-sizing:border-box;width:min(108vh,94vw);background:#081216;border:1px solid #33494d;border-bottom:3px solid #627470;color:#fff;font:700 min(3.3vh,3vw)/1 system-ui;font-variant-numeric:tabular-nums;filter:drop-shadow(0 .8vh 2vh #000a)}
.lg-head{display:flex;justify-content:space-between;align-items:center;background:#ffc857;color:#1a1206;padding:1.5vh 2.4vh;font-weight:850;letter-spacing:.05em}
.lg-head small{font-size:.68em;font-weight:700;letter-spacing:0}
.lg table{width:100%;border-collapse:collapse;table-layout:fixed}
.lg th{font-size:.64em;line-height:1.25;font-weight:700;color:#c0d4ce;padding:1.3vh .6vh;letter-spacing:.04em}
.lg td{padding:1.55vh .6vh;text-align:center;border-top:1px solid #33494d}
.lg th:first-child,.lg td:first-child{width:9vh}
.lg th:nth-child(2),.lg td:nth-child(2){width:37%;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lg td:first-child{border-left:.7vh solid #2fb8a8}.lg .tone-violet td:first-child{border-left-color:#8b6fd8}.lg .tone-gold td:first-child{border-left-color:#d4a72c}.lg .tone-ok td:first-child{border-left-color:#3fb950}
.lg td:last-child{color:#ffc857;font-size:1.2em;font-weight:850}
.lg .none{font-size:.62em;color:#9fb0c4;font-weight:600}
.lg-foot{display:flex;justify-content:space-between;gap:2vh;padding:1.5vh 2.4vh;border-top:1px solid #33494d;font-size:.64em;line-height:1.25;color:#c9d4e2;font-weight:600}
`;

export function leagueHtml(rows, at, tz) {
  const now = localTime(at, tz), rest = rows.length - LEAGUE_ROWS;
  const body = rows.slice(0, LEAGUE_ROWS).map(r => `<tr class="tone-${esc(r.tone || "blue")}"><td>${r.rank}${r.shared ? "=" : ""}</td><td>${esc(r.project.toUpperCase())}</td><td>${r.releases}</td><td>${r.merges}</td><td${r.commits === null ? ' class="none">no reading' : ">" + r.commits}</td><td>${r.points}</td></tr>`).join("");
  return `<div class="lg-head"><span>LEAGUE TABLE · TODAY</span><small>${now.date} · ${now.clock}</small></div>
    <table><thead><tr><th></th><th>BASE</th><th>RELEASES<br>3 points</th><th>MERGES<br>1 point</th><th>COMMITS<br>split a tie</th><th>POINTS</th></tr></thead><tbody>${body}</tbody></table>
    <div class="lg-foot"><span>Counted since midnight.${rows.slice(0, LEAGUE_ROWS).some(r => r.shared) ? " = is a shared place." : ""}</span><span>${rest > 0 ? `+${rest} more ${rest === 1 ? "base" : "bases"}` : ""}</span></div>`;
}

// on: only the TV channel airs segments. clear(): nothing live needs the screen.
// say/busy: the presenters' ordinary speech path. review(): withdraw our caption and voice.
export function createSegments(el, { on, say, busy, review, badge, has, board, clear }) {
  let history, league, tz = "UTC", script = null, said, step = -1, spokenAt = 0, table = false, calmAt = 0, firstTick = 0;
  let recapSlot = "", leagueSlot = "", opened = false;
  const strip = document.createElement("div"), sheet = document.createElement("div");
  if (on) {
    const style = document.createElement("style"); style.textContent = css;
    strip.className = "rc"; sheet.className = "lg";
    el.append(style, strip, sheet);
  }
  strip.hidden = sheet.hidden = true;

  function stop() {
    if (!script) return;
    script = null; step = -1; table = false;
    sheet.hidden = true;
    badge(false);
    review();   // Our lines are no longer valid. One still being spoken is finished, then its caption goes.
    // Until then the tag stays with the voice, off the live picture's colours.
    const talking = !strip.hidden && said?.state === "live";
    strip.className = talking ? "rc rc-tail" : "rc";
    strip.hidden = !talking;
  }
  function next(now) {
    if (++step >= script.length) return stop();
    const mine = script, { project, line, who, stamp } = script[step];
    if (!table) strip.innerHTML = `<div class="rc-tag"><b>PREVIOUSLY</b><span>${stamp ? esc(stamp) + " · " + esc(project.toUpperCase()) : "ON THE TOKEN WARS"}</span></div>`;
    spokenAt = now;
    said = say(line, who, { name: project, valid: () => script === mine }, { rank: "segment",
      end: () => { if (!script) { strip.hidden = true; strip.className = "rc"; } } });
  }
  function start(lines, now) {
    script = lines; step = -1;
    next(now);
  }
  function openRecap(at, now) {
    const beats = recapBeats(history, has, at, tz);
    if (!beats.length) return false;
    badge(true);
    strip.className = "rc";
    strip.hidden = false;
    start([{ project: beats[0].project, who: "ROOK", line: "Previously, on The Token Wars." }, ...beats,
      { project: beats.at(-1).project, who: beats.length % 2 ? "ROOK" : "VERA", line: "That was the story so far. Now, back to the front line." }], now);
    return true;
  }
  function openLeague(at, now) {
    const rows = leagueTable(league, board(), at);
    if (!rows) return;
    table = true;
    sheet.innerHTML = leagueHtml(rows, at, tz);
    sheet.hidden = false;
    start([{ project: rows[0].project, who: "VERA", line: leagueLine(rows) }], now);
  }
  return {
    sync(past, counts, zone) { history = past; league = counts; tz = zone || "UTC"; },
    // A lead story: off the air at once, and leave it twenty seconds.
    interrupt(now = performance.now()) { calmAt = now + 20000; stop(); },
    get active() { return !!script; },
    // The base the camera should show. The table keeps the ordinary tour behind it.
    get shot() { return script && !table ? script[step].project : null; },
    tick(now = performance.now(), at = Date.now() / 1000) {
      if (!on) return;
      firstTick ||= now;
      if (script) {
        const spent = now - spokenAt, least = table ? 16000 : 3500;
        if (!clear() || !has(script[step].project) || (table && at >= league?.end)) stop();
        else if (spent >= least && (!busy() || spent >= 20000)) next(now);
        return;
      }
      if (now < calmAt || now - firstTick < 8000 || !clear() || busy()) return;
      const t = localTime(at, tz), hour = t.day + " " + t.hour;
      // The first quiet moment after the channel comes on, within five minutes.
      if (!opened) {
        opened = true;
        if (now - firstTick < 300000 && openRecap(at, now)) { recapSlot = hour; return; }
      }
      if (RECAP_HOURS.includes(t.hour) && t.minute < SLOT_MINUTES && recapSlot !== hour) {
        recapSlot = hour;
        if (openRecap(at, now)) return;
      }
      if (t.minute >= LEAGUE_MINUTE && t.minute < LEAGUE_MINUTE + SLOT_MINUTES && leagueSlot !== hour) {
        leagueSlot = hour;
        openLeague(at, now);
      }
    },
  };
}
