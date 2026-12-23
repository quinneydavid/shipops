"""Pool health (docs/plans/launcher.md, "Pool health"): launcher jobs that wait too long, and the pool canary,
become requests for the owner (their chat bot relays owner requests). Fixed ones close by themselves.

- Stuck: a pool job no VM has run for `launcher.stuck_minutes` (default 15). Work-repo jobs count from their first
  ask while the project VM keeps asking; lab-repo jobs from GitHub's created_at. A job that only waits for its turn
  (every slot of its pool is in use, or its VM is starting) is no alert until QUEUE_MAX, and VMs that cannot start
  are one alert per pool that says why.
- Capacity: each tart host's free space where its VMs live (alert under `launcher.min_free_gib`, default 60) and,
  once a day, `tart prune` of cached images not used for 14 days (local VMs and the template are never touched); a
  pool VM still alive 1 h past the job limit (cleanup failed, it holds a slot and disk) is an alert too.
- Canary (`launcher.canary: {repo, every_hours, max_minutes}`): ShipOps commits `.canary/trigger` to the canary
  repo (its workflow runs on push) after each release of ShipOps goes live and every `every_hours`; a failed run, or
  one still not finished after `max_minutes`, is an alert. Only needs contents: write (the App can't dispatch)."""
from __future__ import annotations

import base64
import calendar
import json
import time
from typing import Any, Callable

from . import launcher

OPEN = ("open", "taken", "waiting-owner")
STUCK_KEY = "pool-stuck:"
CANARY_KEY = "pool-canary"
QUEUE_MAX = 3600      # a job may wait this long for a slot or a starting VM; longer is an alert whatever the reason
CANARY_QUEUE_MAX = 4 * 3600
FAILED_WINDOW = 1800  # VM starts that failed this recently explain why a job waits
ASKING = 900          # a work-repo job whose VM asked within this many seconds is still wanted


def _minutes(settings) -> int:
    return int(settings.get("launcher.stuck_minutes") or 15)


def stuck_vm_jobs(reg, now: float, minutes: int) -> list[dict[str, Any]]:
    """Pure-ish: work-repo pool jobs (sent by project VMs) that are still asked for and never got a runner within
    `minutes` since the first ask after their last run."""
    by_job: dict[str, list[dict]] = {}
    for r in reg.runner_jobs():
        by_job.setdefault(str(r["job"]), []).append(r)
    out = []
    for job, rows in by_job.items():
        rows.sort(key=lambda r: float(r["created"] or 0))
        if any(r["state"] == "started" for r in rows):
            continue
        last_run = max((i for i, r in enumerate(rows) if r["state"] == "done"), default=-1)
        tries = rows[last_run + 1:]
        if not tries or now - float(tries[-1]["created"] or 0) > ASKING:
            continue
        age = now - float(tries[0]["created"] or now)
        if age >= minutes * 60:
            out.append({"job": job, "where": tries[-1]["project"], "pool": tries[-1]["pool"], "age_min": int(age // 60),
                        "failed_starts": sum(1 for r in tries if r["state"] == "expired")})
    return out


def stuck_lab_jobs(jobs: list[dict], now: float, minutes: int, taken: set[str]) -> list[dict[str, Any]]:
    """Pure: queued lab-repo jobs (ghsource.queued_jobs, with created_at) older than `minutes` and on no VM."""
    out = []
    for j in jobs:
        t = _ts(j.get("created_at"))
        if t and str(j["id"]) not in taken and now - t >= minutes * 60:
            out.append({"job": str(j["id"]), "where": j["repo"], "pool": ",".join(j.get("labels") or []),
                        "age_min": int((now - t) // 60), "failed_starts": 0})
    return out


def _ts(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return float(calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


def _last_launcher_line(reg, pool: str) -> str:
    for a in reg.audit_log(None, limit=300):
        if a["action"] == "launcher-log":
            d = json.loads(a.get("detail") or "{}")
            if d.get("pool") == pool or pool in (d.get("line") or ""):
                return (d.get("line") or "").strip()
    return ""


def failed_starts(reg, pool: str, now: float) -> list[str]:
    """Why VMs of the pool did not start in the last half hour, newest first."""
    out = []
    for a in reg.audit_log(None, limit=500):
        if now - float(a["ts"]) > FAILED_WINDOW:
            break
        if a["action"] == "vm-failed":
            d = json.loads(a.get("detail") or "{}")
            if d.get("pool") == pool:
                out.append(launcher.failure_reason(d.get("error") or "no reason given"))
    return out


def waits_its_turn(settings, reg, wanted: str) -> bool:
    """Is every slot of the job's pools in use, or is a VM for them starting right now?"""
    ps, vms = launcher.pools(settings), reg.vms(states=launcher.LIVE_STATES)
    names = launcher.pools_for(ps, launcher.sources(settings), wanted)
    return bool(names) and all(launcher.pool_full(ps, n, vms) or any(v["pool"] == n and v["state"] == "cloning" for v in vms)
                               for n in names)


def stuck_problems(reg, stuck: list[dict], settings=None, now: float | None = None) -> list[dict]:
    out, now = [], time.time() if now is None else now
    ps, srcs = launcher.pools(settings), launcher.sources(settings)
    down: dict[str, tuple[list, list]] = {}
    # A clean Mac encrypts its disk for an hour or more before it takes a job: its job waits, but nothing is stuck.
    busy = {v["pool"] for v in reg.vms(states=("cloning",)) if (v.get("info") or {}).get("encrypting")}
    for s in stuck:
        if any(x in busy or x.removeprefix("ci-") in busy for x in s["pool"].split(",")):
            continue
        if settings and s["age_min"] * 60 < QUEUE_MAX and waits_its_turn(settings, reg, s["pool"]):
            continue
        names = launcher.pools_for(ps, srcs, s["pool"])
        failed = {n: f for n in names if (f := failed_starts(reg, n, now))}
        if failed and s["age_min"] * 60 < QUEUE_MAX and reg.vms(pool=next(iter(failed)), states=("preparing", "running")):
            continue                        # no room for one more VM, but the job gets the slot of the one that runs
        if names and len(failed) == len(names):
            down.setdefault(names[0], (failed[names[0]], []))[1].append(s)
            continue
        last = _last_launcher_line(reg, s["pool"].split(",")[0])
        out.append({"key": STUCK_KEY + s["job"],
                    "what": f"Pool job stuck: {s['where']} job {s['job']} ({s['pool']}) has waited {s['age_min']} min without a VM"
                            + (f", {s['failed_starts']} failed starts" if s["failed_starts"] else ""),
                    "change": "see `shipops launcher` and `shipops launcher logs <vm>`"
                              + (f"; last launcher line: {last[:200]}" if last else "")})
    for pool, (why, jobs) in down.items():
        out.append({"key": f"{STUCK_KEY}pool:{pool}",
                    "what": f"Pool {pool} cannot start VMs: {why[0][:200]}",
                    "change": f"{len(why)} failed in the last {FAILED_WINDOW // 60} min; waiting: "
                              + ", ".join(f"{j['where']} job {j['job']} ({j['age_min']} min)" for j in jobs[:5])
                              + ". See `shipops capacity` (free memory) and `shipops launcher`"})
    return out


# --- capacity ------------------------------------------------------------------------------------------------------
DISK_CMD = 'df -k "${TART_HOME:-$HOME/.tart}" | tail -1 | awk \'{print $4}\''
PRUNE_CMD = "tart prune --entries=caches --older-than=14 2>&1 | tail -3"
OVERDUE = 7 * 3600    # the job limit (6 h) + 1 h for the sweep


def overdue_vms(reg, now: float) -> list[dict]:
    return [v for v in reg.vms(states=launcher.LIVE_STATES) if now - float(v["created"] or now) > OVERDUE]


def capacity(settings, reg, now: float, ssh: Callable | None = None, out: Callable = print) -> list[dict]:
    """Problems as [{key, what, change}]; prunes tart caches once a day."""
    from . import tartpool
    ssh = ssh or tartpool.ssh_host
    probs, min_free = [], float(settings.get("launcher.min_free_gib") or 60)
    pruned = _audit_last(reg, ("tart-pruned",))
    prune = not pruned or now - float(pruned["ts"]) > 86400
    for name, p in launcher.pools(settings).items():
        if p.get("provider") != "tart":
            continue
        for h in p.get("hosts") or []:
            try:
                if prune:
                    said = ssh(h, PRUNE_CMD).strip()
                    reg.audit("launcher", "tart-pruned", None, host=h["host"], said=said[:200])
                free = int(ssh(h, DISK_CMD).strip() or 0) / 1024 / 1024
            except Exception as exc:  # noqa: BLE001 - host down: the pool's own tick reports it
                out(f"poolwatch {name}: {h['host']} not readable: {str(exc)[:120]}")
                continue
            if free < min_free:
                probs.append({"key": f"pool-disk:{h['host']}", "what": f"Pool {name}: {h['host']} has {free:.0f} GiB free "
                              f"for VMs (alert under {min_free:.0f})",
                              "change": f"see what fills it (`tart list`, ~/tartpool, the template); `tart prune "
                                        f"--entries=caches --space-budget=<GiB>` as {h.get('user', 'launcher')} frees cached images"})
    for v in overdue_vms(reg, now):
        probs.append({"key": f"pool-overdue:{v['name']}", "what": f"Pool {v['pool']}: {v['name']} ({v['state']}) is "
                      f"{int((now - float(v['created'])) // 3600)} h old; the cleanup did not remove it",
                      "change": f"`shipops launcher logs {v['name']}`, then delete the VM on its host/Prism; the next sweep "
                                f"closes the record"})
    return probs


def alert(reg, probs: list[dict], prefixes: tuple[str, ...], why: str) -> list[str]:
    said, keys = [], {p["key"] for p in probs}
    for p in probs:
        rid, made = reg.request_add("shipops", "lab-change", p["what"], why=why, change=p["change"], for_whom="owner",
                                    source="launcher", key=p["key"])
        if made:
            said.append(f"poolwatch alert #{rid}: {p['what']}")
    for r in reg.requests(project="shipops", states=OPEN):
        k = r.get("key") or ""
        if k.startswith(prefixes) and k not in keys:
            reg.request_set(int(r["id"]), "done", note="fixed: the check passes again", by="launcher")
            said.append(f"poolwatch #{r['id']} closed: {k}")
    return said


# --- canary ------------------------------------------------------------------------------------------------------
def _audit_last(reg, actions: tuple[str, ...], project: str | None = None) -> dict | None:
    for a in reg.audit_log(project, limit=500):
        if a["action"] in actions:
            return {**a, "detail": json.loads(a.get("detail") or "{}")}
    return None


def canary_due(reg, every_h: float, now: float) -> str | None:
    """Pure-ish: why the canary should run now, or None."""
    last = _audit_last(reg, ("canary-triggered",))
    live = _audit_last(reg, ("release-live",), "shipops")
    if not last:
        return "first run"
    if live and float(live["ts"]) > float(last["ts"]):
        return f"release {live['detail'].get('version', '?')} is live"
    if now - float(last["ts"]) >= every_h * 3600:
        return f"every {every_h:g} h"
    return None


def trigger(gh, repo: str, reason: str, now: float) -> str:
    """Commit .canary/trigger; returns the commit sha (the canary run's head_sha)."""
    path = f"/repos/{repo}/contents/.canary/trigger"
    try:
        cur = gh.api("GET", path) or {}
    except Exception:  # noqa: BLE001 - not there yet
        cur = {}
    text = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))} {reason}\n"
    body = {"message": f"canary: {reason}", "content": base64.b64encode(text.encode()).decode()}
    if cur.get("sha"):
        body["sha"] = cur["sha"]
    return (gh.api("PUT", path, body) or {}).get("commit", {}).get("sha", "")


def verdict(run: dict | None, jobs: list[dict], age: float, max_min: int) -> tuple[str, str] | None:
    """Pure: ('ok'|'failed'|'stuck', text) for a canary run, or None while it may still finish."""
    if run and run.get("status") == "completed":
        bad = [f"{j['name']} {j.get('conclusion')}" for j in jobs if j.get("conclusion") not in ("success", "skipped")]
        if run.get("conclusion") == "success" and not bad:
            return "ok", "all jobs passed"
        return "failed", ", ".join(bad) or str(run.get("conclusion"))
    if age >= max_min * 60:
        waiting = [f"{j['name']} {j.get('status')}" for j in jobs if j.get("status") != "completed"]
        return "stuck", f"not finished after {int(age // 60)} min" + (f" ({', '.join(waiting)})" if waiting else "")
    return None


def canary_tick(settings, reg, gh_for: Callable[[str], Any], now: float, out: Callable = print) -> None:
    c = settings.get("launcher.canary") or {}
    repo = c.get("repo")
    if not repo:
        return
    gh = gh_for(repo.split("/")[0])
    last = _audit_last(reg, ("canary-triggered",))
    done = _audit_last(reg, ("canary-result",))
    if last and not (done and done["detail"].get("sha") == last["detail"].get("sha")):
        sha = last["detail"].get("sha", "")
        runs = (gh.api("GET", f"/repos/{repo}/actions/runs?head_sha={sha}&per_page=5") or {}).get("workflow_runs") or []
        run = runs[0] if runs else None
        jobs = ((gh.api("GET", f"/repos/{repo}/actions/runs/{run['id']}/jobs") or {}).get("jobs") or []) if run else []
        age = now - float(last["ts"])
        v = verdict(run, jobs, age, int(c.get("max_minutes") or 60))
        queued = [j for j in jobs if j.get("status") == "queued"]
        if v and v[0] == "stuck" and age < CANARY_QUEUE_MAX and queued and all(
                waits_its_turn(settings, reg, ",".join(j.get("labels") or [])) for j in queued) and all(
                j in queued or j.get("status") == "completed" for j in jobs):
            return                                             # real jobs hold the slots: the canary waits for its turn
        if not v:
            return                                             # still running: no new trigger on top of it
        state, text = v
        reason = last["detail"].get("reason", "")
        reg.audit("launcher", "canary-result", None, sha=sha, result=state, text=text[:300], reason=reason)
        out(f"poolwatch canary ({reason}): {state}: {text}")
        url = (run or {}).get("html_url") or f"https://github.com/{repo}/actions"
        if state == "ok":
            for r in reg.requests(project="shipops", states=OPEN):
                if r.get("key") == CANARY_KEY:
                    reg.request_set(int(r["id"]), "done", note=f"canary passed ({reason})", by="launcher")
        else:
            reg.request_add("shipops", "lab-change", f"Pool canary {state} ({reason}): {text[:200]}",
                            why="the launcher pools can't run a plain lab job end to end; real CI jobs fail the same way",
                            change=f"run: {url}; then `shipops launcher` and `shipops launcher logs <vm>`"
                                   + ("; this followed a ShipOps release: the previous version is one release back"
                                      if reason.startswith("release") else ""),
                            for_whom="owner", source="launcher", key=CANARY_KEY)
    why = canary_due(reg, float(c.get("every_hours") or 6), now)
    if why:
        sha = trigger(gh, repo, why, now)
        reg.audit("launcher", "canary-triggered", None, sha=sha, reason=why)
        out(f"poolwatch canary triggered ({why}) {sha[:9]}")


def tick(settings, reg, live: bool, gh_lab: Callable[[dict], Any], gh_for: Callable[[str], Any],
         now: float | None = None, out: Callable = print) -> None:
    """Each tick: stuck pool jobs -> owner alerts; the canary."""
    if not live:
        return
    from . import ghsource
    now = now or time.time()
    stuck = stuck_vm_jobs(reg, now, _minutes(settings))
    taken = {str(v["job"]) for v in reg.vms(states=launcher.LIVE_STATES) if v.get("job")}
    for sname, s in launcher.sources(settings).items():
        if s.get("type") != "github":
            continue
        try:
            stuck += stuck_lab_jobs(ghsource.queued_jobs(gh_lab(s), s), now, _minutes(settings), taken)
        except Exception as exc:  # noqa: BLE001 - one source must not stop the rest
            out(f"poolwatch {sname}: queued jobs not readable: {str(exc)[:160]}")
    for line in alert(reg, stuck_problems(reg, stuck, settings, now), (STUCK_KEY,),
                      "CI jobs on the launcher pools are not running; the project's checks stay pending"):
        out(line)
    try:
        for line in alert(reg, capacity(settings, reg, now, out=out), ("pool-disk:", "pool-overdue:"),
                          "pool VMs need disk and free slots; old ones crowd out new CI jobs"):
            out(line)
    except Exception as exc:  # noqa: BLE001
        out(f"poolwatch capacity skipped: {str(exc)[:160]}")
    try:
        canary_tick(settings, reg, gh_for, now, out=out)
    except Exception as exc:  # noqa: BLE001
        out(f"poolwatch canary skipped: {str(exc)[:160]}")
