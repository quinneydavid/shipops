"""War Room observations. All public projections live in tv.py. Private revision markers stay here."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import stat
from collections import deque

from . import tv


NAS_TTL = 90
_NAS_LIMIT = 1024
_SUPPLY_LIMIT = 64 * 1024


def nas_health(path: str, now: float) -> bool | None:
    reading = nas_observation(path, now)
    return reading[1] if reading else None


def _monitor_report(path: str, limit: int, *, cache: dict | None = None) -> dict:
    """Read one bounded snapshot from a trusted local monitor directory."""
    if not isinstance(path, str) or not os.path.isabs(path):
        return {}
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
        return {}

    # Neither follow links nor block if the monitor path was replaced with a pipe.
    # The trusted producer publishes a small regular file by atomic replacement.
    def open_report(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    def unique(fields):
        record = dict(fields)
        if len(record) != len(fields):
            raise ValueError("ambiguous observation")
        return record

    def version(info):
        return (path, limit, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    try:
        with open(path, "rb", opener=open_report) as report:
            info = os.fstat(report.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
                return {}
            # One entry per source. Check the open descriptor even on a
            # hit so a removed file, link or pipe can never serve old data.
            stamp = version(info) if cache is not None else None
            if cache is not None:
                if stamp in cache:
                    return cache[stamp]
                cache.clear()
            data = report.read(limit + 1)
            if len(data) != info.st_size or (cache is not None and version(os.fstat(report.fileno())) != stamp):
                return {}
    except (OSError, ValueError):
        return {}
    try:
        reading = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        reading = {}
    if not isinstance(reading, dict):
        reading = {}
    if cache is not None:
        cache[stamp] = reading
    return reading


def nas_observation(path: str, now: float) -> tuple[float, bool | None] | None:
    """A private timestamp and the local monitor's result. An unknown result still supersedes old reports."""
    reading = _monitor_report(path, _NAS_LIMIT)
    if reading.keys() != {"observed_at", "status"}:
        return None
    at, status = reading["observed_at"], reading["status"]
    if not tv.number(at) or not 0 <= now - at <= NAS_TTL:
        return None
    if status in ("healthy", "unavailable", "unknown"):
        return at, None if status == "unknown" else status == "healthy"
    return None


def gpu_observation(path: str, now: float) -> tuple[float, int] | None:
    """When the local graphics card was measured and how much of it was free, in whole percent."""
    reading = _monitor_report(path, _NAS_LIMIT)
    if reading.keys() != {"observed_at", "free_percent"}:
        return None
    at, free = reading["observed_at"], reading["free_percent"]
    if not tv.number(at) or not 0 <= now - at < tv.GPU_TTL or not tv.number(free, 100):
        return None
    return at, int(free)


def supply_observations(path: str) -> dict:
    """Private records keyed by project. Resolve the source before accepting a reading."""
    return _monitor_report(path, _SUPPLY_LIMIT)


def _apply_supply_check(data, reading, created, now):
    if not isinstance(reading, dict):
        return
    provider, harness = data.get("provider"), data.get("harness")
    if provider not in tv.ENUMS["provider"] or harness not in tv.ENUMS["harness"]:
        return
    if reading.get("provider") != provider or reading.get("harness") != harness:
        return
    field, clock = ("local_available", "local_at") if provider == "local" else ("rate_limited", "limit_at")
    if reading.keys() != {"provider", "harness", "observed_at", field} or type(reading[field]) is not bool:
        return
    at = reading["observed_at"]
    if not tv.fresh(at, now) or (tv.number(created) and at < created):
        return
    # A repeat poll cannot renew an observation. Prefer the registry on a tie.
    if tv.fresh(data.get(clock), now) and data[clock] >= at:
        return
    data[field], data[clock] = reading[field], at


def thresholds(settings):
    low = settings.get("tv.quota_low") if settings else None
    critical = settings.get("tv.quota_critical") if settings else None
    low = tv.DEFAULT_THRESHOLDS[0] if low is None else low
    critical = tv.DEFAULT_THRESHOLDS[1] if critical is None else critical
    return (low, critical) if tv.number(low, 100) and tv.number(critical, low) else tv.DEFAULT_THRESHOLDS


VM_ACTIVITY = ("load", "mem_pct", "agents", "agents_waiting", "busyness", "tokens_per_minute")
VM_TOTALS = ("tokens", "tokens_today", "commits_today")
# Validity deadlines are derived from each check time with the same fixed TTL.
# Keep their order independently. A newer poll can contain an older check.
CHECK_FIELDS = {
    "probe_at": VM_ACTIVITY + VM_TOTALS + ("login_alert",),
    "login_valid_until": ("login", "login_alert", "login_expires"),
    "local_valid_until": ("local_available",),
    "limit_valid_until": ("rate_limited",),
    "cve_valid_until": ("cve",),
    "waf_valid_until": ("waf",),
}


def observe(row, view, settings, now, supply=None, *, waf=None, scan=None):
    x = row.get("extra") or {}
    data = dict(view)
    data["waf"] = waf
    created = tv.timestamp(row.get("created"))
    observed = scan.get("observed_at") if isinstance(scan, dict) else None
    data["cve"] = scan if tv.number(observed) and created is not None and observed >= created else None
    for key in ("agents", "agents_waiting", "commits_today", "busyness", "tokens_today", "probe_at",
                "tokens_per_minute", "memory_gib", "vcpu", "power", "prs_open", "provider"):
        data[key] = x.get(key)  # Never use dashboard display defaults as observations.
    for key, source in (("needs_count", "needs_pending"), ("prs_waiting", "prs_waiting")):
        if isinstance(x.get(source), list):
            data[key] = len(x[source])
    data["release"] = (x.get("release") or {}).get("state")
    # Separate clocks: a VM poll or an unrelated registry update cannot renew a
    # cached API limit, login or local-model check.
    stale = "probe_at" in x and not tv.fresh(x["probe_at"], now)
    offline = stale or x.get("power") == "OFF" or row.get("state") == "cold" or x.get("probe_ok") is False
    if stale and (not tv.number(x["probe_at"]) or x["probe_at"] > now):
        # A bad clock cannot establish a counter baseline or block the next probe.
        for key in ("probe_at", *VM_TOTALS):
            data.pop(key, None)
    if offline:
        for key in VM_ACTIVITY:
            data.pop(key, None)
    # An explicit project observation takes precedence. The model map only
    # classifies known aliases. Neither a harness nor an allow-list proves locality.
    model = row.get("model")
    if settings and tv.model_label(model) and data["provider"] is None:
        providers = settings.get("tv.model_providers")
        if isinstance(providers, dict) and providers.get(model) in tv.ENUMS["provider"]:
            data["provider"] = providers[model]
    subscription = row.get("harness") == "claude" and data["provider"] in (None, "claude")
    data["quota"] = x.get("quota") if subscription and not offline else None
    for key in ("rate_limited", "limit_at", "local_available", "local_at"):
        data[key] = x.get(key)
    _apply_supply_check(data, supply, row.get("created"), now)
    data["login_at"] = x.get("login_at")
    if not subscription or offline or not tv.fresh(x.get("login_at"), now) or x.get("login") not in (
            "needs_login", "wrong_auth", "renew_soon", "ok"):
        for key in ("login", "login_expires", "login_alert"):
            data.pop(key, None)
    elif not tv.fresh(x.get("probe_at"), now):
        data.pop("login_alert", None)
    if data.get("login") in ("needs_login", "wrong_auth", "renew_soon") and tv.login_idle(x, now):
        for key in ("login", "login_expires", "login_alert"):
            data.pop(key, None)
        data["login_idle"] = True
    if row.get("vm_ext_id") and not data.get("runs_on"):
        data["runs_on"] = "vm-only"
    tiers = settings.get("tv.model_tiers") if settings else None
    if isinstance(model, str) and isinstance(tiers, dict):
        data["tier"] = tiers.get(model)
    return tv.project(data, now, thresholds(settings))


def supply_key(p):
    # No shared subscription identity is provided. Never group by owner or model.
    return p.get("name"), p.get("harness"), p.get("provider")


def _expired_counter(record, observed):
    at = record.get("probe_at")
    return observed is not None and at is not None and not tv.fresh(at, observed)


def _without_quota(project):
    result = project.copy()
    for key in ("quota", "quota_at", "pressure"):
        result.pop(key, None)
    if result.get("rate_limited") is True:
        result["pressure"] = "empty"
    return result


def _ordered_checks(p, previous, quota_thresholds):
    """Keep ordering markers through a gap without publishing cached values."""
    retained = {}
    statuses = {}
    saved = previous.get("_check_values")
    if not isinstance(saved, dict):
        saved = {}
    for clock, fields in CHECK_FIELDS.items():
        at, prior = p.get(clock), previous.get(clock)
        reject = tv.number(prior) and (at is None or at < prior)
        # A status check has one answer per timestamp. A contradiction
        # disputes that timestamp (None), even if the first answer returns.
        # Keep only the status, never dependent fields such as login_alert.
        if clock != "probe_at" and (at is not None or reject):
            key = fields[0]
            last = saved.get(key, previous.get(key))
            if at is not None and at == prior and p.get(key) != last:
                reject = True
                last = None
            statuses[key] = last if reject else p.get(key)
        # Never count a second total from one probe as a new delta. An
        # older packet loses every field, a repeat only the changed counts.
        # Keep the first totals for comparison until a new probe or a gap.
        if clock == "probe_at" and at is not None and tv.number(prior) and at <= prior:
            for key in VM_TOTALS:
                if key in previous and (reject or (key in p and p[key] != previous[key])):
                    retained[key] = previous[key]
                    p.pop(key, None)
            if "tokens" in retained:
                p.pop("tokens_per_minute", None)
        if not reject:
            continue
        retained[clock] = prior
        # Removing an old limit must also undo its override of a newer quota.
        if clock == "limit_valid_until" and p.get("rate_limited"):
            p.pop("pressure", None)
            if p.get("quota"):
                p["pressure"] = tv.quota_pressure(p["quota"], quota_thresholds)
        p.pop(clock, None)
        for key in fields:
            p.pop(key, None)
    if statuses:
        retained["_check_values"] = statuses
    return retained


def _pickup_blocked(p):
    if p.get("power") == "OFF" or p.get("state") == "cold" or p.get("parked") is True:
        return True
    if p.get("provider") == "local":
        return p.get("local_available") is False
    return (p.get("rate_limited") is True or p.get("pressure") == "empty"
            or p.get("login") in ("needs_login", "wrong_auth"))


def _stop_clock(p):
    # A later VM poll can still carry an older counter. Compare against the
    # actual failed checks, never the time a dashboard happened to read them.
    stamps = []
    if p.get("provider") == "local":
        if p.get("local_available") is False and "local_valid_until" in p:
            stamps.append(p["local_valid_until"] - tv.READING_TTL)
    else:
        if p.get("login") in ("needs_login", "wrong_auth") and "login_valid_until" in p:
            stamps.append(p["login_valid_until"] - tv.READING_TTL)
        if p.get("rate_limited") is True and "limit_valid_until" in p:
            stamps.append(p["limit_valid_until"] - tv.READING_TTL)
        if "quota_at" in p and any(w["used_percentage"] == 100 for w in p.get("quota", {}).values()):
            stamps.append(p["quota_at"])
    return max(stamps, default=None)


def _new_spend(old, new):
    if "tokens" not in old or new.get("tokens", 0) <= old["tokens"]:
        return False
    return "_stop_at" not in old or new.get("probe_at", 0) > old["_stop_at"]


def _supply_holds(p, previous, prior_holds, observed):
    """Separate active failures from missing checks for viewers joining mid-stop."""
    checks = {}
    if p.get("provider") == "local":
        if "local_available" in p:
            checks["local_gpu"] = not p["local_available"]
    else:
        if "rate_limited" in p:
            checks["rate_limit"] = p["rate_limited"]
        if p.get("login") in ("needs_login", "wrong_auth", "ok", "renew_soon"):
            checks["login"] = p["login"] in ("needs_login", "wrong_auth")
        elif p.get("login_idle"):
            checks["login"] = False             # nobody waits for this login: an earlier stop ends without a story
        for key, window in p.get("quota", {}).items():
            checks[key] = window["used_percentage"] == 100

    pending = []
    if _pickup_blocked(p) or not _new_spend(previous, p):
        pending = [key for key in prior_holds if key not in checks]
    # A sibling window, VM probe or unrelated stop must never refresh the
    # missing window. Only another measured zero can extend its deadline.
    deadlines = {}
    saved = previous.get("_hold_until", {})
    for key in ("five_hour", "seven_day"):
        if checks.get(key) and "quota_at" in p:
            deadlines[key] = p["quota_at"] + tv.READING_TTL
        elif key in pending and observed is not None:
            until = saved.get(key) if isinstance(saved, dict) else None
            if not tv.number(until):
                # Older journals lack per-window clocks. Seed them once.
                until = previous.get("_stop_at", observed) + tv.READING_TTL
            if until <= observed:
                pending.remove(key)
            else:
                deadlines[key] = until
    return pending, pending + [key for key, failed in checks.items() if failed], deadlines


def _ordered_quota(p, previous, thresholds):
    """Compare the two provider windows independently at the latest sample time."""
    since, at = previous.get("quota_at"), p.get("quota_at")
    saved = previous.get("_quota_checks")
    if since is not None and (at is None or at < since):
        return _without_quota(p), since, saved if isinstance(saved, dict) else {}
    if at is None:
        return p, None, {}
    checks = saved.copy() if at == since and isinstance(saved, dict) else {}

    # A repeated sample may lose an expired window or add a missing one.
    # Only the provider values matter. A threshold change can relabel them.
    windows = p.get("quota", {})
    accepted = {}
    for key, window in windows.items():
        reading = [window["used_percentage"], window["resets_at"]]
        if key in checks and checks[key] != reading:
            checks[key] = None  # Neither version can settle this timestamp.
        else:
            checks[key] = reading
            accepted[key] = window
    if not accepted:
        return _without_quota(p), at, checks
    if len(accepted) != len(windows):
        p["quota"] = accepted
        if not p.get("rate_limited"):
            p["pressure"] = tv.quota_pressure(accepted, thresholds)
    return p, at, checks


def _supply_snapshot(p, previous, last, quota_thresholds, observed):
    """Return the public project, private comparison baseline and measured windows."""
    if supply_key(previous) != supply_key(p):
        # A model change cannot reset the independent project-level monitors.
        previous = {k: previous[k] for k in ("cve_valid_until", "waf_valid_until", "_check_values")
                    if k in previous and previous.get("name") == p.get("name")}
    p = p.copy()
    retained = _ordered_checks(p, previous, quota_thresholds)
    p, at, checks = _ordered_quota(p, previous, quota_thresholds)
    measured = p.get("quota", {})
    prior_holds = tv.supply_pending(previous.get("_holds"))
    cached = previous.get("quota_clear_until")
    # A disputed partial recovery can no longer release that window for
    # viewers who missed the original stop. Keep the other clearance intact.
    if isinstance(cached, dict):
        disputed = [key for key, value in checks.items() if value is None and key in cached]
        if disputed:
            prior_holds = tv.supply_pending(prior_holds + disputed)
            cached = {key: until for key, until in cached.items() if key not in disputed}
    # Record each check before hiding an incomplete balance. Otherwise two
    # exhausted windows can never recover on separate polls.
    pending, holds, deadlines = _supply_holds(p, previous, prior_holds, observed)
    still_blocked = "five_hour" in holds or "seven_day" in holds
    clear = tv.quota_clear_until(p, cached, prior_holds if still_blocked else (), observed)
    # The same decision that releases the crew must release the display.
    # A healthy sibling alone cannot clear a hold, but a newer unblocked
    # spend can. Never infer a percentage for the missing window.
    if measured and still_blocked and not any(w["used_percentage"] == 100 for w in measured.values()):
        p = _without_quota(p)
    # Carry the ordering marker and an unresolved limit through a
    # dropout for comparisons only. Never replay either on screen.
    baseline = {**p, **retained}
    if clear:
        baseline["quota_clear_until"] = clear
        # A live balance already carries its own deadline.
        missing = {key: until for key, until in clear.items() if key not in p.get("quota", {})}
        if missing:
            p["quota_clear_until"] = missing
    if holds:
        baseline["_holds"] = holds
    if deadlines:
        baseline["_hold_until"] = deadlines
    if pending:
        p["supply_pending"] = pending
        if until := tv.quota_hold_until(deadlines, pending, observed):
            p["quota_hold_until"] = until
    if at is not None:
        baseline["quota_at"] = at
        baseline["_quota_checks"] = checks
    stop = _stop_clock(p)
    if "_stop_at" in previous and (stop is None or previous["_stop_at"] > stop):
        stop = previous["_stop_at"]
    if stop is not None:
        baseline["_stop_at"] = stop
    if previous.get("rate_limited") is True and "rate_limited" not in p:
        if _pickup_blocked(p) or not _new_spend(previous, p):
            baseline["rate_limited"] = True
    return p, baseline, {**last, **measured}


def supply_changes(old, new):
    """Compare like readings only. Unknown supply is neither full nor recovered."""
    levels = ("normal", "low", "critical", "empty")
    before, after = old.get("quota", {}), new.get("quota", {})
    pressure, previous = new.get("pressure"), old.get("pressure")
    limited = new.get("rate_limited")
    # A confirmed rate limit can arrive without any subscription window at all.
    if limited is True:
        if (old.get("rate_limited") is not True and previous != "empty"
                and (previous is not None or old.get("rate_limited") is False)):
            yield "tokens-empty", None
        return
    if "quota_at" in new and new["quota_at"] < old.get("quota_at", 0):
        return
    if pressure in levels and previous in levels and levels.index(pressure) > levels.index(previous):
        yield "tokens-" + pressure, None
    if pressure == "empty" or any(w["used_percentage"] == 100 for w in after.values()):
        return
    if old.get("rate_limited") is True:
        if limited is not False or any(w["used_percentage"] == 100 and k not in after for k, w in before.items()):
            return
        yield "limit-cleared", None
    if not before or not after:
        return
    # A secondary window rolling over cannot refill a still-constrained field.
    peak = max(w["used_percentage"] for w in before.values())
    if max(w["used_percentage"] for w in after.values()) >= peak:
        return
    if all(k in after and after[k]["resets_at"] > w["resets_at"]
           for k, w in before.items() if w["used_percentage"] == peak):
        yield "quota-reset", None


# A local check may also describe spare capacity at a cloud project.
# Only changes to the active refinery warrant a supply report.
REFINERY_EVENTS = frozenset({"local-unavailable", "local-restored"})
SUPPLY_EVENTS = REFINERY_EVENTS | frozenset({
    "harvest", "tokens-low", "tokens-critical", "tokens-empty", "quota-reset",
    "limit-cleared", "login", "login-restored", "login-expiring",
})


def _pressure_source(p):
    """Identify the check the correspondents would name for a pressure alert."""
    if p.get("rate_limited"):
        return "rate_limit"
    windows = p.get("quota")
    if windows:
        # Match the TV's five-hour preference on a tie.
        key = max(windows, key=lambda k: (windows[k]["used_percentage"], k == "five_hour"))
        return key, windows[key]["resets_at"]
    return None


def _current_supply_report(kind, old, new):
    """A delayed viewer sees each report alongside the latest board."""
    if kind in REFINERY_EVENTS:
        return new.get("local_available") is (kind == "local-restored")
    if kind.startswith("login"):
        return new.get("login") is not None and new["login"] == old.get("login")
    if kind == "limit-cleared":
        return new.get("rate_limited") is False and new.get("pressure") != "empty"
    if kind == "quota-reset":
        # Usage can grow after a refill. A missing or replaced allocation
        # cannot inherit the earlier announcement or breaker animation.
        windows = new.get("quota", {})
        if not old.get("quota") or new.get("pressure") in (None, "empty"):
            return False
        return all(windows.get(k, {}).get("resets_at") == w["resets_at"] for k, w in old["quota"].items())
    if kind.startswith("tokens-"):
        return new.get("pressure") == kind.removeprefix("tokens-") and _pressure_source(new) == _pressure_source(old)
    return True


def changes(old, new):
    same_supply = supply_key(old) == supply_key(new)

    def changed(key):
        return key in old and key in new and old[key] != new[key]

    if same_supply and _new_spend(old, new):
        yield "harvest", new["tokens"] - old["tokens"]
    for key, kind in (("commits_today", "commit"), ("prs_open", "pr")):
        if changed(key) and new[key] > old[key]:
            yield kind, new[key] - old[key]
    if changed("stage"):
        yield "stage", None
    if changed("busyness"):
        if new["busyness"] == "overloaded":
            yield "attack", None
        elif old["busyness"] == "overloaded":
            yield "repelled", None
    if same_supply and changed("login"):
        kind = {"needs_login": "login", "wrong_auth": "login", "renew_soon": "login-expiring", "ok": "login-restored"}
        if new["login"] in kind and old["login"] not in ("unknown", "unreachable"):
            yield kind[new["login"]], None
    if changed("ci") and new["ci"] in ("passing", "failing"):
        yield "ci-pass" if new["ci"] == "passing" else "ci-fail", None
    if changed("vcpu") or changed("memory_gib"):
        yield "resize", None
    for key, event in (("power", "power"), ("release", "release-state"), ("needs_count", "needs"),
                       ("agents", "agents")):
        if changed(key):
            yield event, None
    if same_supply and new.get("provider") == "local" and "local_valid_until" in new:
        # A missing check keeps the earlier stop on hold. Only explicit
        # availability can announce a recovery, never spend or a new baseline.
        was_unavailable = old.get("local_available") is False or "local_gpu" in old.get("_holds", ())
        if new.get("local_available") is True and was_unavailable:
            yield "local-restored", None
        elif new.get("local_available") is False and old.get("local_available") is True:
            yield "local-unavailable", None
    elif changed("local_available"):
        yield "local-model", None
    a, b = old.get("pipeline", {}), new.get("pipeline", {})
    if b.get("pr") == "running" and a.get("pr") in ("passed", "pending", "skipped"):
        yield "pr", None
    if b.get("live") == "passed" and a.get("live") in ("running", "pending", "failed"):
        yield "live", None
    if same_supply:
        yield from supply_changes(old, new)
    a, b = old.get("budget", {}), new.get("budget", {})
    if a.get("max_budget") and b.get("max_budget") and "spend" in a and "spend" in b:
        if a["spend"] < a["max_budget"] <= b["spend"]:
            yield "budget", None


def deliveries(reg, names, tz, now):
    """Today's counts per project and the last day's delivery events, from the audit log the live events use.

    The log is complete while nobody watches, so a count needs no earlier poll. The version only tells
    two releases apart and stays here.
    """
    start, end = tv.local_day(now, tz)
    totals = {name: {"releases": set(), "merges": 0} for name in names}
    past = []
    # The literal list matches the registry's partial index audit_delivery.
    for row in reg.db.execute("SELECT rowid, ts, action, project, detail FROM audit "
                              "WHERE action IN ('merged', 'released', 'release-deployed', 'release-live') "
                              "AND ts >= ? AND ts <= ?", (min(start, now - tv.RECAP_WINDOW), now)):
        name, kind = row["project"], tv.DELIVERY_ACTIONS[row["action"]]
        if name not in totals:
            continue
        past.append((kind, name, row["ts"]))
        if row["ts"] < start:
            continue
        if kind == "merge":
            totals[name]["merges"] += 1
        elif kind != "release":
            # One version can report deployed and then live. Count it once.
            try:
                version = json.loads(row["detail"] or "{}").get("version")
            except (ValueError, AttributeError):
                version = None
            totals[name]["releases"].add(version if isinstance(version, str) else row["rowid"])
    bases = [{"project": name, "releases": len(t["releases"]), "merges": t["merges"]}
             for name, t in totals.items() if tv.slug(name)]
    return {"start": start, "end": end, "bases": bases}, past


class Journal:
    """One per dashboard. Callers serialize snapshots and resume within the bounded event history."""
    def __init__(self):
        # The last time each observed event happened, for the recap. A gap in
        # polling ends the replay window but cannot undo a past event.
        self.history = {}
        self.reset()

    def reset(self):
        self.epoch = secrets.token_hex(8)
        self.seq = 0
        self.events = deque(maxlen=256)
        self.event_times = deque(maxlen=self.events.maxlen)
        self.published_at = self.sampled_at = None
        self.previous = None
        self.markers = {}
        self.last_windows = {}
        self.audit_id = None
        self.health = {}
        self.nas_at = None
        self.units = None
        self.builders = None

    def poll(self, cursor, projects, pipelines, reg, environment, infra, retired, pool_platforms=None, nas_at=None,
             quota_thresholds=tv.DEFAULT_THRESHOLDS, observed=None, *, prior_clocks=None):
        prior = self.previous if self.previous is not None else (prior_clocks or {})
        board = {}
        current = []
        pending = {}

        def add(kind, name=None, amount=None, source=None):
            key = (kind, name, source)
            # A simultaneous pipeline transition can repeat the measured PR increase.
            if key not in pending or tv.count(amount):
                pending[key] = tv.event(kind, name, amount, source)

        windows = {}
        resumed = set()
        for p in projects:
            name = p["name"]
            # Compare new readings with the last measured windows across a gap.
            # A provider change or project removal discards that baseline.
            source = supply_key(p)
            last = self.last_windows.get(source, {})
            baseline = prior.get(name, {})
            # A retired zero cannot establish a refill when the next
            # measurement eventually arrives, even after continuous polls.
            deadlines = baseline.get("_hold_until")
            if last and isinstance(deadlines, dict) and observed is not None:
                last = {k: v for k, v in last.items()
                        if not tv.number(deadlines.get(k)) or deadlines[k] > observed}
            previous = baseline
            # Preserve historical totals on the board, but never compare
            # across a gap or clear a held limit from an expired counter.
            # With a fresh prior clock, _ordered_checks rejects older
            # samples and must keep the good counters across that rejection.
            if _expired_counter(previous, observed) or ("probe_at" not in previous and _expired_counter(p, observed)):
                previous = {k: v for k, v in previous.items() if k not in VM_TOTALS}
            p, board[name], windows[source] = _supply_snapshot(p, previous, last, quota_thresholds, observed)
            # During a backward clock step a previously accepted probe can
            # appear to be in the future. Keep its totals private until a
            # newer sample arrives, even if the VM omits the probe entirely.
            if ("probe_at" not in p and observed is not None and self.published_at is not None
                    and observed < baseline.get("probe_at", 0) <= self.published_at
                    and source == supply_key(baseline)):
                board[name].update({k: baseline[k] for k in VM_TOTALS if k in baseline})
            current.append(p)
            if self.previous is None:
                continue
            if name not in self.previous:
                add("new", name)
                continue
            if _pickup_blocked(previous) and not _pickup_blocked(p):
                resumed.add(name)
            # Once spend cleared a missing window, its old zero cannot
            # veto other windows' rollovers. Keep the original measurement
            # in last_windows to compare when that same window returns.
            if last:
                last = {key: w for key, w in last.items() if w["used_percentage"] != 100
                        or key in previous.get("_holds", ()) or key in p.get("quota", {})}
            for kind, amount in changes({**previous, "quota": last}, p):
                add(kind, name, amount, p.get("probe_at") if kind in tv.COUNTER_EVENTS else None)
        # A lagging viewer receives the latest board alongside older events.
        # Invalidate pickups and alerts from departed sources, even if a
        # project switches back. Keep their slots for cursors and cache times.
        departed = {key[0] for key in self.last_windows.keys() - windows.keys()}
        # A counter increase before or during a stop cannot become an
        # order on a clear board. New deltas are appended after this pass.
        # Withdraw reports before a later reading can make them appear
        # current again. Use public observations, never retained clocks or
        # hidden failure values from the comparison baseline.
        if self.events:
            readings = {p["name"]: p for p in current}
            for i, event in enumerate(self.events):
                if not event or event["type"] not in SUPPLY_EVENTS:
                    continue
                name, kind = event.get("project"), event["type"]
                if (name in departed or name not in readings or
                        (kind == "harvest" and name in resumed) or
                        not _current_supply_report(kind, prior.get(name, {}), readings[name])):
                    self.events[i] = None
        self.last_windows = windows
        for name, pipe in pipelines.items():
            for stage, key in (("image", "image_tag"), ("deploy", "revision")):
                marker = pipe.get(key)
                if pipe.get("stages", {}).get(stage) == "passed" and marker:
                    # Only equality matters. Never retain the private revision or image tag.
                    marker = hashlib.sha256(str(marker).encode()).hexdigest()
                    previous = self.markers.get((name, key))
                    if previous and previous != marker:
                        add(stage, name)
                    self.markers[name, key] = marker
        self.markers = {k: v for k, v in self.markers.items() if k[0] in board}
        # Atomic replacement prevents partial files but cannot guarantee delivery order.
        # Do not replay the previous value either. A late report is a gap in coverage.
        if nas_at is not None:
            if self.nas_at is not None and nas_at < self.nas_at:
                environment = {**environment, "health": {k: v for k, v in environment["health"].items() if k != "nas"}}
            else:
                self.nas_at = nas_at
        for key, ok in environment["health"].items():
            if key in self.health and self.health[key] != ok:
                add("health-restored" if ok else "health-failed", source=key)
        self.health = environment["health"]
        if infra is not None:
            units = {(p["id"], u["id"]) for p in infra["pools"] for u in p["units"] if u["state"] == "running"}
            builders = {j for b in infra["builders"] for j in b["running"]}
            for before, after, label in ((self.units, units, "runner"), (self.builders, builders, "builder")):
                if before is not None:
                    for value in after - before:
                        add(label + "-start", source=value)
                    for value in before - after:
                        add(label + "-end", source=value)
            self.units, self.builders = units, builders
        if reg is not None:
            if self.audit_id is None:
                self.audit_id = reg.db.execute("SELECT coalesce(max(rowid), 0) FROM audit").fetchone()[0]
            for row in reg.db.execute("SELECT rowid, actor, action, project, detail FROM audit WHERE rowid > ? ORDER BY rowid",
                                      (self.audit_id,)):
                self.audit_id = row["rowid"]
                action, name = row["action"], row["project"]
                if name is not None and name not in board and name not in retired:
                    continue
                if action in ("ci-job-started", "ci-job-finished"):
                    # Only the launcher has evidence of execution. Allocation,
                    # queue and cleanup records cannot mark a job started or done.
                    if row["actor"] != "launcher" or name is not None or not pool_platforms:
                        continue
                    try:
                        record = json.loads(row["detail"] or "{}")
                        if not tv.count(record["job"]) or not record["job"]:
                            continue
                        source = (pool_platforms[record["pool"]], record["unit"])
                        kind = "ci-job-start" if action == "ci-job-started" else "ci-job-end"
                        # More than one short job may run on a VM within this interval.
                        pending[kind, None, self.audit_id] = tv.event(kind, source=source)
                    except (ValueError, KeyError, TypeError):
                        continue
                elif action == "scan":
                    try:
                        findings = json.loads(row["detail"] or "{}").get("findings")
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if tv.count(findings) and findings:
                        add("scan-blocked", name, source=self.audit_id)
                elif action == "published":
                    # A publish can end with a pull request still waiting for its checks. Nothing went out then.
                    try:
                        sent = json.loads(row["detail"] or "{}").get("sent")
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if sent is True and name is not None:
                        add(tv.AUDIT_EVENTS[action], name, source=self.audit_id)
                elif action in tv.AUDIT_EVENTS:
                    add(tv.AUDIT_EVENTS[action], name, source=self.audit_id)
        self.previous = board
        for event in pending.values():
            self.seq += 1
            self.events.append({"id": f"{self.epoch}.{self.seq}", **event})
            if observed is not None and event["type"] in tv.RECAP_OBSERVED and "project" in event:
                self.history[event["type"], event["project"]] = int(observed)
        since = self.seq
        if cursor and cursor.startswith(self.epoch + "."):
            value = cursor[len(self.epoch) + 1:]
            if value.isascii() and value.isdigit() and len(value) <= 16 and self.seq - len(self.events) <= int(value) <= self.seq:
                since = int(value)
        events = list(self.events)[-(self.seq - since):] if since < self.seq else []
        events = [e for e in events if e is not None and not _expired_counter(e, observed)]
        return {"cursor": f"{self.epoch}.{self.seq}", "events": events,
                "projects": current, "environment": environment, "retired": retired, **(infra or {}),
                **self._past(reg, board, environment, observed)}

    def _past(self, reg, board, environment, observed):
        """The recap and today's delivery counts. Never events: they carry no ID and dispatch nothing."""
        if observed is None:
            return {}
        self.history = {(kind, name): at for (kind, name), at in self.history.items()
                        if name in board and observed - at < tv.RECAP_WINDOW}
        past = [(kind, name, at) for (kind, name), at in self.history.items()]
        out = {}
        if reg is not None:
            out["league"], delivered = deliveries(reg, board, environment.get("tz", "UTC"), observed)
            past += delivered
        latest = {}
        for row in past:
            if (beat := tv.recap(*row, observed)) and beat["at"] > latest.get(row[:2], {"at": -1})["at"]:
                latest[row[:2]] = beat
        out["recap"] = sorted(latest.values(), key=lambda b: (b["at"], b["project"], b["type"]))[-64:]
        return out
