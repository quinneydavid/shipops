// One spoken lead per feed poll. Events retain their independent animations,
// inspection records and tally. Equal priorities favour the later observation.
const priority = new Map([
  ["health-failed", 100], ["security-alert", 95], ["tokens-empty", 95], ["local-unavailable", 95], ["login", 95], ["budget", 95],
  ["attack", 90], ["scan-blocked", 90], ["gate-refused", 90],
  ["tokens-critical", 85], ["ci-fail", 85], ["golden-failed", 85],
  ["needs", 80], ["login-expiring", 75], ["tokens-low", 75],
  ["health-restored", 70], ["limit-cleared", 70], ["local-restored", 70], ["quota-reset", 70],
  ["login-restored", 70], ["repelled", 70], ["release-live", 65], ["live", 65],
  ["merge", 60], ["release", 60], ["release-deployed", 60], ["deploy", 60], ["export", 60],
  ["pr", 50], ["ci-pass", 50], ["image", 50], ["golden-ready", 50],
  ["golden-start", 40], ["vault-open", 40], ["new", 40], ["stage", 30], ["resize", 30],
]);
export const systems = new Map([["cluster","Cluster"], ["nas","Storage"], ["gate","Gate"], ["vault","Vault"]]);

// Outages, supply stops, attacks and failures speak before other reports.
export const urgent = type => (priority.get(type) ?? 0) >= 85;

function eligible(e, project) {
  if (!priority.has(e?.type)) return false;
  if (e.type.startsWith("health-")) return systems.has(e.system);
  if (e.type.startsWith("golden-")) return true;
  const p = project(e.project);
  if (!p) return false;
  if (e.type === "needs") return p.needs_count > 0;
  if (e.type === "pr" && e.amount !== undefined) return Number.isSafeInteger(e.amount) && e.amount > 0;
  if (e.type === "stage") return !!p.stage;
  return true;
}

export function leadStory(events, project) {
  let lead = null, score = -1;
  for (const e of events) {
    if (!eligible(e, project)) continue;
    const weight = priority.get(e.type);
    if (weight >= score) { lead = e; score = weight; }
  }
  return lead;
}

export function createBulletins() {
  const received = new Set();
  return events => events.filter(e => {
    // Production records have an opaque cursor ID. Local animation tests
    // can pass explicit events without IDs.
    if (!e?.id) return true;
    if (received.has(e.id)) return false;
    received.add(e.id);
    if (received.size > 256) received.delete(received.values().next().value);
    return true;
  });
}

// Mirror the VM-dependent fields in tvfeed.observe. Keep the last probe
// timestamp and cumulative totals available for historical inspection.
const VM_FIELDS = ["load", "mem_pct", "agents", "agents_waiting", "busyness", "tokens_per_minute"];
const TTL = 900;

export function probeDeadline(stamp) {
  return Number.isFinite(stamp) ? stamp + TTL : Infinity;
}

export function probeExpired(p, at) {
  return at >= probeDeadline(p.probe_at);
}

// Use wall time, even in slow motion or when the TV holds a frame for a cut.
// Only the next deadline is checked by the render loop.
export function readingDeadline(p) {
  // Even a probe with only historical counters needs one transition
  // so open views stop labelling its daily counts as current.
  const probe = p.vmExpired ? Infinity : probeDeadline(p.probe_at);
  return Math.min(probe, p.login_valid_until ?? Infinity,
    p.quota_hold_until?.five_hour ?? Infinity, p.quota_hold_until?.seven_day ?? Infinity,
    p.waf_valid_until ?? Infinity, p.cve_valid_until ?? Infinity,
    p.limit_valid_until ?? Infinity, p.local_valid_until ?? Infinity,
    p.quota && Number.isFinite(p.quota_at) ? p.quota_at + TTL : Infinity,
    p.quota?.five_hour?.resets_at ?? Infinity, p.quota?.seven_day?.resets_at ?? Infinity);
}

export function projectAtTime(p, at) {
  if (at < readingDeadline(p)) return p;
  const view = {...p};
  const holds = p.quota_hold_until;
  if (holds && (at >= holds.five_hour || at >= holds.seven_day)) {
    view.quota_hold_until = {...holds};
    if (at >= holds.five_hour) delete view.quota_hold_until.five_hour;
    if (at >= holds.seven_day) delete view.quota_hold_until.seven_day;
    view.supply_pending = p.supply_pending?.filter(key => !(at >= holds[key]));
  }
  if (at >= p.waf_valid_until) {
    delete view.waf;
    delete view.waf_valid_until;
  }
  if (at >= p.cve_valid_until) {
    delete view.cve;
    delete view.cve_valid_until;
    view.cve_pending = true;
  }
  if (at >= p.limit_valid_until) {
    delete view.rate_limited;
    delete view.limit_valid_until;
    if (p.rate_limited) delete view.pressure;
  }
  if (at >= p.local_valid_until) {
    delete view.local_available;
    delete view.local_valid_until;
  }
  const expired = probeExpired(p, at);
  if (expired || at >= p.login_valid_until) {
    delete view.login;
    delete view.login_expires;
    delete view.login_alert;
    delete view.login_valid_until;
  }
  if (expired) {
    view.vmExpired = true;
    for (const key of VM_FIELDS) delete view[key];
    delete view.quota;
    delete view.quota_at;
    delete view.pressure;
  } else if (p.quota) {
    const quota = {};
    let peak = -1, live = -1, level;
    for (const [key, w] of Object.entries(p.quota)) {
      peak = Math.max(peak,w.used_percentage);
      if (at < w.resets_at && at < p.quota_at + TTL) {
        quota[key] = w;
        if (w.used_percentage > live) {
          live = w.used_percentage;
          level = w.level;
        }
      } else view.quotaPartial = true;
    }
    // An expired exhausted window still requires a fresh check. Otherwise
    // use only the surviving window's server classification. Older feeds
    // without levels cannot transfer a warning across different balances.
    if (live < 0 || (peak === 100 && live < 100)) {
      delete view.quota;
      delete view.quota_at;
      delete view.pressure;
    } else {
      view.quota = quota;
      if (live === 100) view.pressure = "empty";
      else if (level === "low" || level === "critical" || level === "normal") view.pressure = level;
      else if (live !== peak) delete view.pressure;
    }
  }
  if (view.rate_limited) view.pressure = "empty";
  return view;
}

// Only the Claude subscription is checked by the VM login probe. An
// expiring session still works, and a missing observation proves nothing.
export function loginCut(p) {
  return (p?.login === "needs_login" || p?.login === "wrong_auth") &&
    (!p.provider || p.provider === "claude") && (!p.harness || p.harness === "claude");
}

// A route or a deployment alone cannot confirm that the service answers.
// Where there is no probe, the release controller can confirm its own rollout.
export function confirmedLive(p) {
  const check = p.pipeline?.live;
  if (check && check !== "skipped") return check === "passed";
  return p.release === "live" || p.stage === "live";
}

// Match tvfeed._pressure_source, including its five-hour tie break. An
// expired limit or allocation cannot hand its story to another warning.
function pressureWindow(p) {
  if (p.rate_limited) return null;
  const short = p.quota?.five_hour, weekly = p.quota?.seven_day;
  if (short && (!weekly || short.used_percentage >= weekly.used_percentage)) return "five_hour";
  return weekly ? "seven_day" : null;
}

function sameWarning(origin, p) {
  if (origin === p) return true;
  if (!origin || !!origin.rate_limited !== !!p.rate_limited) return false;
  const key = pressureWindow(origin);
  return key === pressureWindow(p) && (!key || origin.quota[key].resets_at === p.quota[key].resets_at);
}

export function currentReadingEvent(e, p, at, origin = p) {
  if (e.type === "live") return p?.pipeline?.live === "passed";
  if (e.type === "release-live") return !!p && (!p.release || p.release === "live") &&
    (!p.pipeline?.live || p.pipeline.live === "skipped" || p.pipeline.live === "passed");
  // The board can be newer than a replayed counter delta. Older feeds
  // without an event timestamp still carry the project's probe time.
  if (e.type === "harvest" || e.type === "commit")
    return !!p && !probeExpired(e, at) && !probeExpired(p, at);
  if (e.type === "attack") return p?.busyness === "overloaded";
  if (e.type === "repelled") return !!p?.busyness && p.busyness !== "overloaded";
  if (e.type === "local-unavailable" || e.type === "local-restored")
    return p?.provider === "local" && p.local_available === (e.type === "local-restored") &&
      Number.isFinite(p.local_valid_until) && (at ?? Date.now()/1000) < p.local_valid_until;
  if (e.type === "login") return loginCut(p);
  if (e.type === "login-expiring") return p?.login === "renew_soon";
  if (e.type === "login-restored") return p?.login === "ok";
  if (e.type.startsWith("tokens-")) return !!p && p.pressure === e.type.slice(7) && sameWarning(origin, p);
  // A surviving warning says nothing about which window actually reset.
  if (e.type === "quota-reset") {
    if (!origin?.quota || !p?.quota || p.quotaPartial || !p.pressure || p.rate_limited || p.pressure === "empty") return false;
    for (const key in origin.quota) {
      if (p.quota[key]?.resets_at !== origin.quota[key].resets_at) return false;
    }
    return true;
  }
  if (e.type === "limit-cleared") return p?.rate_limited === false && p.pressure !== "empty";
  return true;
}

// Never infer time to exhaustion from throughput. A reset belongs to one
// quota window. It cannot establish when the other window will recover.
export function quotaReadings(p, at) {
  if (p.provider && p.provider !== "claude" || p.harness && p.harness !== "claude") return [];
  p = projectAtTime(p, at);
  if (!Number.isFinite(p.quota_at) || p.quota_at > at) return [];
  const windows = [];
  for (const [key, title] of [["five_hour","five-hour"],["seven_day","seven-day"]]) {
    const reading = p.quota?.[key];
    if (!Number.isSafeInteger(reading?.resets_at)) continue;
    const used = reading.used_percentage;
    if (!Number.isFinite(used) || used < 0 || used > 100) continue;
    const row = {window:title, remaining:100-used, resets:reading.resets_at, expires:p.quota_at+TTL};
    if (reading.level === "low" || reading.level === "critical") row.level = reading.level;
    windows.push(row);
  }
  // Legacy observations classify only the tightest window.
  const limiting = tightest(windows);
  for (const w of windows) {
    if (w.remaining === 0) w.level = "empty";
    else if (!w.level && w.remaining === limiting.remaining && (p.pressure === "critical" || p.pressure === "low"))
      w.level = p.pressure;
  }
  return windows;
}

export function tightest(windows) {
  return windows.reduce((min,w) => !min || w.remaining < min.remaining ? w : min, null);
}

export function quotaPercent(remaining) {
  if (remaining > 0 && remaining < .01) return "<0.01%";
  if (remaining < 100 && remaining > 99.99) return ">99.99%";
  return +remaining.toFixed(2) + "%";
}

// A rate limit forces pressure to empty even with a positive balance.
export function exhaustedQuota(p) {
  return p?.provider !== "local" && (p?.quota?.five_hour?.used_percentage === 100 ||
    p?.quota?.seven_day?.used_percentage === 100 || (p?.pressure === "empty" && !p.rate_limited));
}

export function reserve(p, at) {
  const reading = tightest(quotaReadings(p, at));
  if (!reading) return null;
  const remaining = reading.remaining;
  const amount = remaining === 0 ? "no quota" : remaining < 1 ? "less than one percent" :
    Number.isInteger(remaining) ? remaining+" percent" : "about "+Math.round(remaining)+" percent";
  return {...reading, amount};
}

export function fieldReport(e, at = Date.now()/1000) {
  const p = e.p;
  if (!p || !/^[a-z0-9][a-z0-9_-]{0,62}$/i.test(p.name) || p.name !== e.project) return null;
  const name = p.name;
  if (e.type === "tokens-empty" && p.rate_limited === true)
    return name + " hit a rate limit. Hold the harvesters.";
  if (e.type === "tokens-low" || e.type === "tokens-critical" || e.type === "tokens-empty") {
    const r = reserve(p, at);
    if (r && p.pressure === e.type.slice(7) && (r.remaining === 0) === (p.pressure === "empty"))
      return name + " has " + r.amount + " left on its " + r.window + " allowance.";
  }
  if (e.type === "needs" && Number.isSafeInteger(p.needs_count) && p.needs_count > 0)
    return "Command, " + name + " needs your attention. " + (p.needs_count === 1 ?
      "One item is waiting." : p.needs_count + " items are waiting.");
  if (e.type === "attack" && p.busyness === "overloaded" && Number.isSafeInteger(p.agents) && p.agents > 0)
    return name + " is overloaded. " + (p.agents === 1 ? "One agent is" : p.agents + " agents are") + " on site.";
  if (e.type === "pr" && Number.isSafeInteger(p.prs_open) && p.prs_open > 0)
    return "A convoy's headed to the gate. " + name + " has " + p.prs_open +
      (p.prs_open === 1 ? " open pull request." : " open pull requests.");
  return null;
}
