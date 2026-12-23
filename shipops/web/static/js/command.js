// Only consume the displayed TV snapshot. Never combine subscription balances
// across projects, or treat a passed reset time as evidence of a refill.
import { agentShift, baseOffline, createTripReadout, tripStatus } from "/static/js/operations.js";
import { icon } from "/static/js/icons.js";
import { loginCut, quotaReadings, tightest, quotaPercent, projectAtTime, readingDeadline } from "/static/js/fielddesk.js";

const number = n => n.toLocaleString("en-US");
const measures = n => Number.isSafeInteger(n) && n >= 0;

// Confirmed stops can overlap. Missing checks are tracked separately by
// the crew so a lost reading never turns into a new alarm.
export function supplyStops(p, exhausted) {
  const reasons = [];
  if (loginCut(p)) reasons.push(p.login === "wrong_auth" ? "Wrong sign-in method" : "Login required");
  if (p.provider === "local") {
    if (p.local_available === false) reasons.push("Local GPU offline");
  } else {
    if (p.rate_limited === true) reasons.push("Rate limited");
    if (exhausted) reasons.push("Quota exhausted");
  }
  return reasons;
}

export function supplyRows(projects, at, checksFor, tripFor) {
  const rows = [];
  for (const raw of projects) {
    const p = projectAtTime(raw,at);
    const local = p.provider === "local";
    const windows = quotaReadings(p, at);
    const window = tightest(windows);
    const reasons = supplyStops(p, window?.remaining === 0);
    let reason = reasons.shift() || "", rank = reason ? 4 : 0;
    if (!reason) {
      if (window && p.pressure === "critical") { reason = "Critical"; rank = 3; }
      else if (window && p.pressure === "low") { reason = "Low quota"; rank = 2; }
      else if (!local && p.login === "renew_soon") { reason = "Renew login"; rank = 2; }
      else if (local && p.local_available === true) reason = "Local GPU online";
    }
    // A clock can expire just before the scene catches up on its frame.
    const awaiting = p === raw ? checksFor?.(p.name) || "" : "";
    const standby = rank < 4 && agentShift(p)?.working ? awaiting : "";
    if (awaiting && !reason) {
      reason = standby ? "Crew on standby" : "Checks pending";
      rank = 1;
    }
    const usage = [];
    if (measures(p.tokens_today)) usage.push(p.vmExpired ?
      "Last daily total · "+number(p.tokens_today) : number(p.tokens_today)+" today");
    else if (measures(p.tokens)) usage.push(number(p.tokens)+" recorded");
    if (measures(p.tokens_per_minute)) usage.push(number(p.tokens_per_minute)+"/min");
    if (!usage.length && !window && !reason && !tripFor?.(p.name)) continue;
    rows.push({name:p.name, rank, reason, additionalReasons:reasons, usage:usage.join(" · "), window, windows,
      awaiting, standby, expired:!!p.vmExpired && !baseOffline(p)});
  }
  return rows.sort((a,b) => b.rank - a.rank ||
    (a.window?.remaining ?? 101) - (b.window?.remaining ?? 101) || a.name.localeCompare(b.name));
}

function node(tag, cls, text) {
  const out = document.createElement(tag);
  out.className = cls;
  if (text !== undefined) out.textContent = text;
  return out;
}

// Tracking closes the inspector. Keep the vehicle's movement separate from
// the project's supply reading: a loaded return can drive through a shortage.
export function createBisonWatch(el, inspect) {
  const card = node("button","wr-ride");
  card.type = "button";
  card.hidden = true;
  const source = node("small",""), project = node("b",""), motion = node("span",""), supply = node("strong","");
  card.append(source,project,motion,supply);
  el.appendChild(card);
  card.onclick = inspect;
  let last;
  function step(truck) {
    const status = tripStatus(truck);
    if (status === last) return;
    last = status;
    motion.textContent = status;
  }
  function clear() {
    if (card.hidden) return;
    card.hidden = true;
    last = null;
    card.title = project.textContent = supply.textContent = motion.textContent = "";
  }
  function sync(truck) {
    // A withdrawal below the shutter parks the rig immediately. A visible
    // recall keeps the rig but drops its project until it reaches the lift.
    if (!truck.node || (truck.leg !== "queued" && truck.bay.rig?.trip !== truck)) {
      clear();
      return;
    }
    const p = truck.p;
    const row = supplyRows([p], Date.now()/1000, () => truck.node.crew.awaiting)[0];
    const w = row?.window;
    let label = "", tone = "";
    if (baseOffline(p)) label = p.power === "OFF" ? "Power off" : "Base offline";
    else if (row?.rank === 4) { label = row.reason; tone = "stop"; }
    else if (row?.awaiting) { label = "Pending · " + row.awaiting; tone = "pending"; }
    else if (w) {
      label = (w.window === "five-hour" ? "5h" : "7d") + " · " + quotaPercent(w.remaining) + " left";
      if (w.level) tone = "low";
    } else if (row?.reason) label = row.reason;
    source.textContent = truck.bay.key === "local" ? "Bison / Local GPU" : "Bison / Exchange";
    project.textContent = p.name;
    supply.textContent = label;
    card.title = "Inspect " + p.name + (label ? " · " + label : "");
    card.setAttribute("data-tone",tone);
    step(truck);
    card.hidden = false;
  }
  return {sync,step,clear};
}

function card(row, inspect, at) {
  const item = node("button","wr-record");
  item.setAttribute("data-rank",row.rank);
  item.onclick = () => inspect(row.name);
  const title = node("span","wr-project");
  title.append(node("b","",row.name),node("strong","",row.reason));
  item.appendChild(title);
  if (row.additionalReasons.length) item.appendChild(node("span","wr-also",row.additionalReasons.join(" · ")));
  for (const w of row.windows) {
    const mins = Math.ceil((w.resets-at)/60);
    const reset = mins < 60 ? mins+"m" : Math.floor(mins/60)+"h" + (mins%60 ? " "+mins%60+"m" : "");
    const line = node("span","wr-window");
    const pct = quotaPercent(w.remaining);
    line.title = w.window+" quota · "+pct+" left · resets in "+reset;
    const gauge = node("span","wr-gauge"), fill = node("i","");
    fill.style.width = w.remaining+"%";
    gauge.appendChild(fill);
    if (w.level) line.setAttribute("data-level",w.level);
    line.append(node("span","wr-period",w.window === "five-hour" ? "5h" : "7d"),
      gauge, node("span","wr-measure",pct), node("span","wr-reset","Reset in "+reset));
    item.appendChild(line);
  }
  if (row.awaiting) item.appendChild(node("span","wr-standby",
    row.rank === 1 && !row.standby ? row.awaiting : "Awaiting checks · "+row.awaiting));
  if (row.expired) item.appendChild(node("span","wr-standby","VM reading expired"));
  if (row.usage) item.appendChild(node("span","wr-usage",row.usage));
  return item;
}

export function createCommand(hud, inspect, preview, checksFor, tripFor) {
  const board = node("div","wr-board");
  const strip = node("div","wr-modes");
  strip.setAttribute("role","group");
  strip.setAttribute("aria-label","Command views");
  const tabs = new Map();
  const pages = new Map();
  const alerts = node("div","wr-alerts");
  const tools = hud.querySelector(".wr-tools");
  const rows = node("div","wr-records");
  const note = node("p","wr-note");
  const trips = [];
  let projects = [], deadline = 0, clock, current;
  function refresh() {
    clearTimeout(clock);
    trips.length = 0;
    if (current !== "Supply") return;
    const stale = performance.now() >= deadline;
    const at = Date.now()/1000;
    const entries = stale ? [] : supplyRows(projects, at, checksFor, tripFor);
    const focused = document.activeElement;
    const was = focused && rows.contains(focused) ? focused.getAttribute("data-project") : null;
    rows.textContent = "";
    note.textContent = stale ? "Awaiting a fresh reading." : !entries.length ? "No supply readings reported." :
      entries.some(r => r.window) ? "Quota remaining by window. Select a base to inspect it." :
      "Select a base to inspect it. No current quota windows reported.";
    for (const row of entries) {
      const item = card(row,inspect,at);
      const h = tripFor?.(row.name);
      if (h) {
        const line = node("span","wr-haul");
        const title = node("b",""), detail = node("span","");
        const next = node("small","","Next pickup pending");
        line.setAttribute("data-bay",h.bay.key);
        line.append(title,detail,next);
        item.appendChild(line);
        const paint = createTripReadout(line,{title,detail,next});
        paint(h);
        trips.push({name:row.name, paint, tripOnly:!row.usage && !row.window && !row.reason});
      }
      item.setAttribute("data-project",row.name);
      rows.appendChild(item);
      if (row.name === was) item.focus({preventScroll:true});
    }
    if (stale) return;
    let next = Math.min(15000,deadline-performance.now());
    let reading = Infinity;
    for (const p of projects) reading = Math.min(reading, readingDeadline(projectAtTime(p,at)));
    if (!Number.isFinite(deadline) && !Number.isFinite(reading)) return;
    next = Math.min(next,1000*(reading-at));
    clock = setTimeout(refresh, Math.max(1,Math.ceil(next)));
  }
  function refreshTrips() {
    for (let i = trips.length - 1; i >= 0; i--) {
      const entry = trips[i];
      const h = tripFor(entry.name);
      // Rebuild only if the entire card has to go away when the truck parks.
      if (!h && entry.tripOnly) { refresh(); return; }
      entry.paint(h);
      if (!h) {
        trips[i] = trips[trips.length - 1];
        trips.pop();
      }
    }
  }
  function show(name) {
    current = name;
    for (const [key, page] of pages) {
      page.hidden = key !== name;
      tabs.get(key).setAttribute("aria-pressed",String(key === name));
    }
    refresh();
  }
  function page(name, glyph) {
    const tab = node("button","wr-mode");
    tab.innerHTML = icon(glyph,16) + name;
    tab.onclick = () => show(name);
    tab.setAttribute("data-mode",name);
    strip.appendChild(tab);
    tabs.set(name,tab);
    const body = node("div","wr-page");
    body.setAttribute("data-page",name);
    body.setAttribute("aria-label",name);
    board.appendChild(body);
    pages.set(name,body);
    return body;
  }
  board.append(alerts,strip);
  const map = page("Map","map"), supply = page("Supply","box"), radio = page("Radio","mic");
  if (preview && document.querySelector?.("#practice")) page("Drills","play");
  function group(parent, name, cls) {
    const body = node("div",cls);
    parent.append(node("h3","wr-heading",name),body);
    return body;
  }
  const territory = group(map,"Positions","wr-positions");
  const production = group(map,"Production & support","wr-positions");
  const contacts = node("div","wr-contacts");
  map.prepend(contacts);
  supply.append(node("h3","wr-heading","Token supply"),note,rows);
  const audio = group(radio,"Soundtrack","wr-tracks");
  const check = preview && group(radio,"Test transmissions","wr-tracks");
  radio.appendChild(node("p","wr-note","Enable sound for field reports, music and nearby vehicles. Reports take priority over music."));
  const region = new Set(["Outpost","Crossing","Riverbank","Checkpoint","Harbour","Flight deck","Exchange","Power station"]);
  function add(b) {
    const name = b.textContent;
    const dest = name === "Operations" ? tools :
      name === "Needs you" || !name ? alerts :
      name.startsWith("Track ") || name === "Follow Bison" ? contacts : name.startsWith("Music") ? audio :
      name === "Radio check" || name === "Hear intercept" ? check :
      region.has(name) ? territory : production;
    dest.appendChild(b);
  }
  hud.appendChild(board);
  show("Map");
  return {add, show, refreshTrips, sync(snapshot, expires) {
    projects = snapshot;
    deadline = expires;
    refresh();
  }, stop() { clearTimeout(clock); trips.length = 0; projects = []; deadline = 0; }};
}
