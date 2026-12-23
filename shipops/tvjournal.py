"""Short-lived, restart-safe cache of public observations for the War Room."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import tv, tvfeed


# Match the game client’s stale-frame cutoff. A long outage starts a new front.
TTL = 45
CLOCK_TTL = max(TTL, tvfeed.NAS_TTL, tv.READING_TTL)
# Only fields used for comparisons. No request summaries, owner labels,
# raw pipeline observations, audit details, private project records or URLs.
SUPPLY_CLOCKS = ("name", "harness", "provider", "_stop_at", "_holds", "quota_at", "quota_clear_until",
                 "_quota_checks", "_check_values", "_hold_until", *tvfeed.CHECK_FIELDS)
# Replay checks need the windows visible on the last board. last_windows
# also contains older readings retained across gaps for delta comparisons.
BASELINE = (*SUPPLY_CLOCKS, "state", *tvfeed.VM_TOTALS, "prs_open", "stage",
            "busyness", "login", "ci", "vcpu", "memory_gib", "power", "parked", "release", "needs_count",
            "agents", "local_available", "pipeline", "budget", "quota", "pressure", "rate_limited")


class Behind(Exception):
    """A faster worker published a more recent observation."""


def snapshot(journal):
    sampled = journal.sampled_at
    return json.dumps({
        "version": 1, "epoch": journal.epoch, "sequence": journal.seq,
        # Only needed while the replay clock is pinned after a backward step.
        **({"sampled": sampled} if sampled is not None else {}),
        "events": list(zip(journal.event_times, journal.events, strict=True)),
        "projects": [{k: p[k] for k in BASELINE if k in p} for p in journal.previous.values()],
        "windows": list(journal.last_windows.items()), "markers": list(journal.markers.items()),
        "audit_id": journal.audit_id, "health": journal.health, "nas_at": journal.nas_at,
        "units": sorted(journal.units) if journal.units is not None else None,
        "builders": sorted(journal.builders) if journal.builders is not None else None,
        "history": [[kind, name, at] for (kind, name), at in journal.history.items()],
    }, separators=(",", ":"), allow_nan=False)


def history(raw, now):
    """Past events outlive the replay window. Rebuild each through the public whitelist, or drop it."""
    try:
        rows = json.loads(raw).get("history", [])
        return {(beat["type"], beat["project"]): beat["at"] for kind, name, at in rows
                if kind in tv.RECAP_OBSERVED and (beat := tv.recap(kind, name, at, now))}
    except (TypeError, ValueError, AttributeError, RecursionError):
        return {}


def restore(raw, published):
    saved = json.loads(raw)
    if saved["version"] != 1 or not re.fullmatch("[a-f0-9]{16}", saved["epoch"]):
        raise ValueError("invalid TV cache version or epoch")
    j = tvfeed.Journal()
    j.published_at = published
    j.sampled_at = saved.get("sampled")
    if j.sampled_at is not None and (not tv.number(j.sampled_at) or j.sampled_at > published):
        raise ValueError("invalid sample timestamp")
    nas_at = saved.get("nas_at")
    if tv.number(nas_at) and nas_at <= published:
        j.nas_at = nas_at
    j.epoch, j.seq = saved["epoch"], saved["sequence"]
    events = saved["events"]
    if not tv.count(j.seq) or len(events) > min(j.seq, j.events.maxlen):
        raise ValueError("invalid sequence")
    times = j.event_times
    for seq, (stamp, event) in enumerate(events, j.seq - len(events) + 1):
        if not tv.number(stamp) or stamp > published or (times and stamp < times[-1]):
            raise ValueError("invalid event timestamp")
        if published - stamp <= TTL:
            # Rebuild every replay through the same whitelist as a new event.
            # A retired source leaves an empty slot until the cursor expires.
            j.events.append(None if event is None else {"id": f"{j.epoch}.{seq}", **tv.replay(event)})
            times.append(stamp)
    j.previous = {}
    for p in saved["projects"]:
        if "_stop_at" in p and not tv.number(p["_stop_at"], published):
            raise ValueError("invalid supply stop timestamp")
        if "quota" in p:
            windows = p["quota"]
            if not isinstance(windows, dict) or any(
                    key not in ("five_hour", "seven_day") or not isinstance(w, dict)
                    or not tv.number(w.get("used_percentage"), 100) or not tv.count(w.get("resets_at"))
                    for key, w in windows.items()):
                raise ValueError("invalid displayed quota")
        deadlines = p.get("_hold_until", {})
        if not isinstance(deadlines, dict) or any(
                k not in ("five_hour", "seven_day") or not tv.number(v, published + tv.READING_TTL)
                for k, v in deadlines.items()):
            raise ValueError("invalid quota hold deadline")
        j.previous[p["name"]] = p
    j.last_windows = {tuple(k): v for k, v in saved["windows"]}
    j.markers = {tuple(k): v for k, v in saved["markers"]}
    j.audit_id, j.health = saved["audit_id"], saved["health"]
    if not tv.count(j.audit_id):
        raise ValueError("invalid audit position")
    if saved["units"] is not None:
        j.units = {tuple(pair) for pair in saved["units"]}
    if saved["builders"] is not None:
        j.builders = set(saved["builders"])
    return j


def _advance(j, observed, args):
    """Apply the same replay window on disk and on a read-only installation."""
    last = j.published_at
    now = observed
    prior_clocks = {}
    if last is not None and not -TTL <= observed - last <= CLOCK_TTL:
        j.reset()
    elif last is not None and observed - last > TTL:
        # Preserve unresolved supply checks and ordering, never compare
        # counters or repeat audit events across a gap in observation.
        prior_clocks = {name: {k: p[k] for k in SUPPLY_CLOCKS if k in p}
                        for name, p in j.previous.items()}
        nas_at = j.nas_at
        j.reset()
        j.nas_at = nas_at
    elif last is not None and observed < last:
        # Pin replay time through a clock correction. The original time
        # in args still governs the freshness of the individual checks.
        sampled = last if j.sampled_at is None else j.sampled_at
        wall = time.time()
        if observed > wall or observed < sampled <= wall:
            raise Behind
        now = last
    if j.nas_at is not None and now - j.nas_at > tvfeed.NAS_TTL:
        j.nas_at = None
    while j.event_times and now - j.event_times[0] > TTL:
        j.event_times.popleft()
        j.events.popleft()
    before = j.seq
    feed = j.poll(*args, prior_clocks=prior_clocks)
    j.event_times.extend([now] * min(j.events.maxlen, j.seq - before))
    j.published_at = now
    j.sampled_at = observed if observed < now else None
    return feed


def _ci_week(db, observed, projects, pipelines):
    """Remember how each commit's checks ended, for one week, and count them.

    The pipeline cache only knows the current commit. A rerun replaces the
    result of its commit. Only a digest of the commit is stored."""
    db.execute("CREATE TABLE IF NOT EXISTS ci_results (id TEXT PRIMARY KEY, project TEXT NOT NULL, "
               "passed INTEGER NOT NULL, ended REAL NOT NULL)")
    since = observed - tv.CI_WEEK
    for name, pipe in pipelines.items():
        result, ended, sha = (pipe.get("stages") or {}).get("ci"), pipe.get("ci_finished"), pipe.get("sha")
        if result not in ("passed", "failed") or not sha or not tv.number(ended, observed) or ended <= since:
            continue
        key = hashlib.sha256(json.dumps([name, sha]).encode()).hexdigest()
        db.execute("INSERT INTO ci_results VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET passed=excluded.passed, "
                   "ended=excluded.ended WHERE excluded.ended >= ended AND "
                   "(excluded.passed != passed OR excluded.ended != ended)", (key, name, result == "passed", ended))
    db.execute("DELETE FROM ci_results WHERE ended <= ?", (since,))
    # A retired project leaves the board and takes its results with it.
    names = {p["name"] for p in projects}
    totals = [0, 0]
    for name, passed, n in db.execute("SELECT project, passed, count(*) FROM ci_results WHERE ended <= ? "
                                      "GROUP BY project, passed", (observed,)):
        if name in names:
            totals[passed] += n
    return tv.ci_week(totals[1], totals[0])


def _publish(db, observed, args, results=None):
    """`results`: a separate, durable home for the week of check results when the replay cache is on another disk."""
    db.execute("CREATE TABLE IF NOT EXISTS replay (id INTEGER PRIMARY KEY CHECK(id=1), "
               "observed REAL NOT NULL, state TEXT NOT NULL)")
    with db:
        # Only the bounded comparisons and local audit read are serialized.
        # Collectors and remote API calls have already finished.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT observed, state FROM replay WHERE id=1").fetchone()
        j = tvfeed.Journal()
        if row and -TTL <= observed - row[0] <= CLOCK_TTL:
            try:
                j = restore(row[1], row[0])
            except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
                # Unknown cache formats are expendable. Never pass a stored
                # object directly to the client, even on recovery.
                pass
        if row:
            j.history = history(row[1], max(observed, row[0]))
        feed = _advance(j, observed, args)
        state = snapshot(j)
        if row and state == row[1]:
            db.execute("UPDATE replay SET observed=? WHERE id=1", (j.published_at,))
        else:
            db.execute("INSERT OR REPLACE INTO replay VALUES (1, ?, ?)", (j.published_at, state))
        if results is None:
            return _with_week(feed, _ci_week(db, observed, args[1], args[2]))
    # The durable file can be on the storage that failed. A write there would hang, and the feed with it.
    if args[4]["health"].get("nas") is False:
        return feed
    try:
        with closing(sqlite3.connect(results, timeout=1)) as durable, durable:
            return _with_week(feed, _ci_week(durable, observed, args[1], args[2]))
    except sqlite3.DatabaseError:
        return feed             # already published: only the week is unknown


def _with_week(feed, week):
    return {**feed, "environment": {**feed["environment"], "ci_week": week}} if week else feed


def publish(fallback, observed, cursor, projects, pipelines, reg, environment, infra, retired, pool_platforms=None,
            nas_at=None, quota_thresholds=tv.DEFAULT_THRESHOLDS):
    args = (cursor, projects, pipelines, reg, environment, infra, retired, pool_platforms, nas_at, quota_thresholds, observed)
    if reg is None:
        return _advance(fallback, observed, args)
    # This disposable sidecar keeps GETs away from the registry's write
    # lock. A read-only installation can still serve a process-local feed.
    path = results = reg.path.with_name(reg.path.name + ".tv-cache")
    # Every poll writes the replay cache. On a local disk the feed can keep
    # running while the registry's own storage hangs. A lost cache only
    # costs the replay window and the recap's observed events.
    local = os.environ.get("SHIPOPS_TV_REPLAY_DIR")
    if local and os.path.isabs(local):
        path = Path(local) / path.name
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    except OSError:
        return _advance(fallback, observed, args)
    else:
        os.close(fd)
    try:
        with closing(sqlite3.connect(path, timeout=1)) as db:
            return _publish(db, observed, args, None if path == results else results)
    except sqlite3.DatabaseError as exc:
        if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Behind from exc
        return _advance(fallback, observed, args)
