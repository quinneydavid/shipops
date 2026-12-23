"""Launcher source `github`: queued workflow jobs -> a warm VM with a single-use JIT runner -> destroy (phase 1 part 3).

Each tick, for each github source (an org or one repo, its own GitHub App):
  1. queued jobs: the installation's repos with queued runs; their queued jobs whose `runs-on` labels are all served
     by this source (public repos are skipped unless `public_repos: true`);
  2. per job (within the source's `max_parallel` and a free warm VM in one of its pools): a JIT runner config for
     exactly one job (generate-jitconfig, labels = the job's), started in the VM as the job account; the VM record
     gets the source and the job;
  3. running VMs: when the job is completed (or the runner never picked a job within the timeout), the VM is
     destroyed and a leftover runner registration with the VM's name is removed.
The App needs: Self-hosted runners read & write (org) and Actions read + Metadata read (repos).
"""
from __future__ import annotations

import base64
import shlex
import time
from typing import Any, Callable

from . import github as ghmod, launcher

JOB_TIMEOUT = 6 * 3600
PICKUP_TIMEOUT = 15 * 60


def client(settings, s: dict):
    app = s.get("app") or {"id": settings.require("git.app_id"), "key": settings.require("git.app_private_key")}  # ShipOps' own App
    owner = s.get("org") or s["repo"].split("/")[0]
    return ghmod.GitHub(str(settings.secret(app["id"]) if str(app["id"]).startswith(("vault:", "env:", "file:")) else app["id"]),
                        settings.secret(app["key"]), owner)


def serves(s: dict, job_labels: list[str]) -> bool:
    """Pure: the job's labels are all this source's (self-hosted is implied)."""
    want = {x.lower() for x in job_labels} - {"self-hosted"}
    return bool(want) and want <= {x.lower() for x in s.get("labels") or []}


def _open_run_jobs(gh, s, *, strict=False):
    """Read the existing bounded workflow pages once for queue and execution observations."""
    def page(path, key):
        rows = (gh.api("GET", path) or {}).get(key)
        # A repository without a runs listing contributes no runs. Keep
        # strict checks on the installation and on jobs for a listed run.
        if key == "workflow_runs" and rows is None:
            return []
        if strict and not isinstance(rows, list):
            raise ValueError("missing Actions page")
        return rows or []

    if s.get("repo"):
        repos = [{"name": s["repo"].split("/")[1], "private": True, "full_name": s["repo"]}]
    else:
        repos = page("/installation/repositories?per_page=100", "repositories")
    for r in repos:
        if not r.get("private", True) and not s.get("public_repos"):
            continue
        full = r.get("full_name") or f"{gh.org}/{r['name']}"
        # A run with a finished job can still have queued jobs. The status filter misses some of these.
        for run in page(f"/repos/{full}/actions/runs?per_page=50", "workflow_runs"):
            if run.get("status") in ("completed", None):
                continue
            for job in page(f"/repos/{full}/actions/runs/{run['id']}/jobs?per_page=100", "jobs"):
                yield full, run["id"], job


def queued_jobs(gh, s: dict) -> list[dict[str, Any]]:
    """Jobs this launcher serves, excluding jobs that have already started."""
    return [{"id": j["id"], "repo": full, "labels": j.get("labels") or [], "run_id": run_id,
             "created_at": j.get("created_at")}
            for full, run_id, j in _open_run_jobs(gh, s)
            if j.get("status") == "queued" and serves(s, j.get("labels") or [])]


def jit_config(gh, s: dict, name: str, labels: list[str]) -> str:
    path = f"/repos/{s['repo']}/actions/runners/generate-jitconfig" if s.get("repo") else \
        f"/orgs/{s['org']}/actions/runners/generate-jitconfig"
    body = {"name": name, "runner_group_id": int(s.get("runner_group_id", 1)),
            "labels": sorted({x for x in labels if x.lower() != "self-hosted"} | {"self-hosted"}), "work_folder": "_work"}
    return gh.api("POST", path, body)["encoded_jit_config"]


def start_runner_cmd(runner_dir: str, jit: str) -> str:
    """Pure: start the runner detached with the JIT config (written to a 0600 file first; never on the command line
    of a long-lived process)."""
    b64 = base64.b64encode(jit.encode()).decode()
    d = shlex.quote(runner_dir) if not runner_dir.startswith("~") else runner_dir
    return (f"umask 077; printf %s {b64} | base64 -d > {d}/.jit && cd {d} && "
            f"nohup sh -c './run.sh --jitconfig \"$(cat .jit)\"; rm -f .jit' > runner.log 2>&1 < /dev/null & echo STARTED")


WIN_ROOT = "C:\\r"


def start_runner_cmd_windows(runner_dir: str, jit: str, job_user: str = "job") -> str:
    """Pure: on a Windows VM, as the admin account over SSH: the JIT config into a file, a small launcher.cmd that
    reads it, deletes it and starts the runner, then a one-off task that runs launcher.cmd as `job_user`, an
    administrator with its own profile, like GitHub's runneradmin. The config never appears on a command line or in
    the task definition.

    As a password task ("whether logged on or not"), not in the account's desktop: in the clones its auto-logon shell
    exits seconds after sign-in and an /it task never runs (VMs 27, 31-33, 17 Dec 2026). The password is random, made
    on the VM for this one start and never leaves it; the VM is deleted after its job. Not as SYSTEM: its profile is
    under C:\WINDOWS\system32 (32-bit NSIS/WiX are redirected there), and a SYSTEM process started with an empty
    environment cannot create an AppContainer profile (0x80070003; a user can), which acme's sandbox does."""
    from .buildq import powershell
    b64 = base64.b64encode(jit.encode()).decode()
    src = runner_dir.replace("'", "''")
    user = job_user.replace("'", "''")
    # cmd's `set /p` reads at most 1023 characters and a JIT config is longer, so PowerShell reads the file.
    # Git\bin (bash.exe, sh.exe) for `shell: bash` steps; templates before homelab-infra #294 only have Git\cmd.
    # The runner runs from the real folder C:\r (WIN_ROOT; the template's runner folder is moved there, a rename),
    # so jobs run in C:\r\_work\<repo>\<repo> like GitHub's D:\a\...: 32-bit tools (NSIS) stop at 260 characters
    # and acme's installer hit 263 from C:\actions-runner\_work. Not a junction: node resolves it to the long path
    # and Vite's html-proxy then misses its own modules (acme, 17 Dec).
    bat = ("@echo off\r\ncd /d \"%~dp0\"\r\nset \"PATH=%PATH%;C:\\Program Files\\Git\\bin\"\r\n"
           "powershell -NoProfile -ExecutionPolicy Bypass -Command "
           "\"$j = (Get-Content -Raw .jit).Trim(); Remove-Item .jit; & .\\run.cmd --jitconfig $j\" > runner.log 2>&1\r\n")
    bat64 = base64.b64encode(bat.encode()).decode()
    return powershell(
        f"$src = '{src}'; $d = '{WIN_ROOT}'; $u = '{user}'\n"
        f"if (-not (Test-Path \"$d\\run.cmd\")) {{\n"
        f"  if (Test-Path $d) {{ cmd /c rmdir $d }}\n"          # a junction left by 0.3.53
        f"  Move-Item $src $d\n"
        f"}}\n"
        f"Add-MpPreference -ExclusionPath $d -ErrorAction SilentlyContinue\n"
        f"[IO.File]::WriteAllText(\"$d\\.jit\", [Text.Encoding]::ASCII.GetString([Convert]::FromBase64String('{b64}')))\n"
        f"[IO.File]::WriteAllText(\"$d\\launcher.cmd\", [Text.Encoding]::ASCII.GetString([Convert]::FromBase64String('{bat64}')))\n"
        # an administrator (also what grants it batch logon), with a one-time password for the task
        f"if (-not (Get-LocalGroupMember Administrators | Where-Object Name -like \"*\\$u\")) {{ Add-LocalGroupMember Administrators $u }}\n"
        f"$b = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)\n"
        f"$pw = 'Jr#' + [Convert]::ToBase64String($b)\n"
        f"Set-LocalUser $u -Password (ConvertTo-SecureString $pw -AsPlainText -Force)\n"
        f"$null = schtasks /create /tn shipops-runner /tr ('\"' + $d + '\\launcher.cmd\"') /sc once /st 23:59 /ru $u /rp $pw /rl highest /f 2>&1\n"
        f"$ok = $LASTEXITCODE; Remove-Variable pw, b\n"
        f"if ($ok -ne 0) {{ 'start failed: task'; exit }}\n"
        # schtasks /run says yes also when the task can't run; launcher.cmd deletes .jit once it really started.
        # Right after a clone boots (SSH answers = warm) a run can be dropped although it says yes: ask again, up to
        # 3 times (a dropped first run, then a working one 6 s later, was seen on a fresh clone 17 Dec 2026).
        f"for ($n = 0; $n -lt 3 -and (Test-Path \"$d\\.jit\"); $n++) {{\n"
        f"  $null = schtasks /run /tn shipops-runner 2>&1; if ($LASTEXITCODE -ne 0) {{ 'start failed: run'; exit }}\n"
        f"  for ($i = 0; $i -lt 12 -and (Test-Path \"$d\\.jit\"); $i++) {{ Start-Sleep 2 }}\n"
        f"}}\n"
        f"if (Test-Path \"$d\\.jit\") {{ Remove-Item \"$d\\.jit\"; 'start failed: the task did not run'; exit }}\n"
        f"'STARTED'\n")


def remove_runner(gh, s: dict, name: str) -> None:
    base = f"/repos/{s['repo']}" if s.get("repo") else f"/orgs/{s['org']}"
    rs = (gh.api("GET", f"{base}/actions/runners?per_page=100") or {}).get("runners") or []
    for r in rs:
        if r.get("name") == name:
            gh.api("DELETE", f"{base}/actions/runners/{r['id']}")


def runner_names(gh, s: dict) -> dict[str, bool] | None:
    """The source's registered runners as name -> busy, or None when GitHub can't be read."""
    base = f"/repos/{s['repo']}" if s.get("repo") else f"/orgs/{s['org']}"
    try:
        rs = (gh.api("GET", f"{base}/actions/runners?per_page=100") or {}).get("runners") or []
        return {r.get("name"): bool(r.get("busy")) for r in rs}
    except Exception:  # noqa: BLE001
        return None


RUNNER_GONE_AFTER = 5 * 60   # a JIT runner registers within a minute; after this, not being listed means it ended


def _ts(iso: str | None) -> float | None:
    """Pure: a GitHub timestamp (2026-12-18T03:10:00Z) as epoch seconds, or None."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp() if iso else None
    except ValueError:
        return None


def _executed(job: dict) -> bool:
    """A skipped or cancelled job can have a start timestamp without ever running."""
    if job.get("conclusion") == "skipped":
        return False
    if job["status"] == "in_progress":
        return True
    if job.get("conclusion") in ("success", "failure", "timed_out", "neutral") and _ts(job.get("started_at")) is not None:
        return True
    # A job cancelled mid-run may still have completed a step before the first poll.
    return any(isinstance(step, dict) and step.get("status") == "completed"
               and step.get("conclusion") in ("success", "failure", "timed_out")
               and _ts(step.get("started_at")) is not None for step in job.get("steps") or [])


def _result(job: dict) -> str | None:
    """Pure: "passed" or "failed" for a job that ran to its end. Cancelled, skipped and neutral jobs have no result."""
    if job.get("status") != "completed" or _ts(job.get("started_at")) is None:
        return None
    return {"success": "passed", "failure": "failed", "timed_out": "failed"}.get(job.get("conclusion"))


def _observe_job(reg, job_id: str, job: dict, mine: list[dict]) -> None:
    """Observe the job returned by Actions, using the runner it actually picked in this source."""
    jid, status = job.get("id"), job.get("status")
    if type(jid) is not int or jid <= 0 or str(jid) != job_id or status not in ("in_progress", "completed"):
        return
    name = job.get("runner_name")
    matches = [v for v in mine if name and v["name"] == name]
    if len(matches) != 1:
        return
    vm = matches[0]
    # Cleanup can take several ticks, especially when the runner picked up
    # another job. Only enter a write transaction for a possible transition.
    last = reg.ci_job_action(jid, vm["pool"], vm["id"])
    completed = status == "completed"
    if last == "ci-job-finished" or (last and not completed):
        return
    started = _executed(job)
    if started or last:
        reg.observe_ci_job(jid, vm["pool"], vm["id"], started=started, completed=completed,
                           result=_result(job))


def tick(settings, reg, vm_exec: Callable[[dict, dict, str], str], destroy: Callable[[str, dict, dict], None],
         now: float | None = None, out: Callable = print, gh_for: Callable | None = None) -> None:
    """Assign queued jobs to warm VMs and finish completed ones. vm_exec(pool, vm, cmd) runs a command in the VM;
    destroy(pool_name, pool, vm) removes it."""
    now = now if now is not None else time.time()
    ps = launcher.pools(settings)
    for sname, s in launcher.sources(settings).items():
        if s["type"] != "github":
            continue
        try:
            gh = gh_for(s) if gh_for else client(settings, s)
        except Exception as exc:  # noqa: BLE001
            out(f"launcher  {sname}: no GitHub access: {str(exc)[:120]}")
            continue
        mine = [v for v in reg.vms(states=("running", "preparing")) if v.get("source") == sname]
        names = runner_names(gh, s) if mine else set()
        for v in mine:                                              # finish
            info = v.get("info") or {}
            try:
                job = gh.api("GET", f"/repos/{info.get('repo', '')}/actions/jobs/{v['job']}") or {}
                done = job.get("status") == "completed"
            except Exception:  # noqa: BLE001
                done = False
            else:
                try:
                    _observe_job(reg, v["job"], job, mine)
                except Exception:  # noqa: BLE001 - telemetry must never block runner cleanup
                    out(f"launcher  {sname}: could not record CI job observation")
            age = now - float(info.get("started", v["updated"]))
            # a JIT runner takes whichever matching job GitHub hands it, not always the one it was made for; it ends
            # after that one job and GitHub drops it: then the VM is done even if "its" job still waits (the job
            # is then free for a new VM)
            ended = names is not None and v["name"] not in names and age > RUNNER_GONE_AFTER and v["state"] == "running"
            # "its" job done elsewhere while this runner is busy with another job: keep the VM until that one ends
            # (destroying it killed a satmux signing trial mid-archive, 19 Dec 2026)
            busy = bool(names and names.get(v["name"]))
            if (done and not busy) or ended or age > JOB_TIMEOUT:
                p = ps.get(v["pool"])
                try:
                    if p:
                        destroy(v["pool"], p, v)
                    remove_runner(gh, s, v["name"])
                except Exception as exc:  # noqa: BLE001 - the sweep retries
                    out(f"launcher  {sname}: cleanup of {v['name']} failed: {str(exc)[:120]}")
                reg.audit("launcher", "job-finished", None, source=sname, vm=v["name"], job=v["job"],
                          result=(why := "done" if done else "runner ended" if ended else "timed out"))
                out(f"launcher  {sname}: job {v['job']} {why}; {v['name']} destroyed")
        running = len([v for v in reg.vms(states=("running", "preparing")) if v.get("source") == sname])
        try:
            jobs = queued_jobs(gh, s)
        except Exception as exc:  # noqa: BLE001
            out(f"launcher  {sname}: queued jobs not readable: {str(exc)[:120]}")
            continue
        taken = {v["job"] for v in reg.vms(states=launcher.LIVE_STATES) if v.get("job")}
        for j in jobs:                                              # assign
            if str(j["id"]) in taken or running >= int(s.get("max_parallel", 1)):
                continue
            # oldest job first across both kinds of source: a warm VM stays back only for work repos' jobs (sent by
            # their project VMs, vmsource) that were queued before this one, so neither side can starve the other
            since = _ts(j.get("created_at"))
            held: dict[str, int] = {}
            for r in reg.runner_jobs(states=("queued",)):
                if since is None or float(r.get("created") or 0) < since:
                    held[r["pool"]] = held.get(r["pool"], 0) + 1
            warm = []
            for pool_name in (s.get("pools") or list(ps)):
                mine = [v for v in reg.vms(pool=pool_name, states=("warm",))]
                warm += mine[: max(0, len(mine) - held.get(pool_name, 0))]
            if not warm:
                break
            v = warm[-1]                                            # oldest warm VM first (vms() is newest first)
            p = ps[v["pool"]]
            reg.vm_set(v["id"], state="preparing", source=sname, job=str(j["id"]),
                       info={**(v.get("info") or {}), "repo": j["repo"], "started": now})
            try:
                cfg = jit_config(gh, s, v["name"], j["labels"])
                from . import vmsource
                said = vmsource.start_runner(settings, v["pool"], p, v, cfg, vm_exec)
                if "STARTED" not in said:
                    for line in said.splitlines()[-20:]:        # why, for the launcher log
                        if line.strip():
                            out(f"launcher  {v['pool']}: {v['name']} runner: {line.strip()[:200]}")
                    raise launcher_error("the runner did not start")
                reg.vm_set(v["id"], state="running")
                reg.audit("launcher", "job-started", None, source=sname, vm=v["name"], job=j["id"], repo=j["repo"])
                out(f"launcher  {sname}: job {j['id']} ({j['repo']}) on {v['name']}")
                running += 1
                taken.add(str(j["id"]))
            except Exception as exc:  # noqa: BLE001 - never reuse a VM that got a config: destroy it
                out(f"launcher  {sname}: job {j['id']} could not start on {v['name']}: {str(exc)[:120]}")
                try:
                    destroy(v["pool"], p, v)
                    remove_runner(gh, s, v["name"])
                except Exception:  # noqa: BLE001
                    pass


def demand(settings, reg, now: float | None = None, out: Callable = print, gh_for: Callable | None = None) -> dict[str, int]:
    """Queued jobs each source serves that no VM has yet, counted on the source's first pool: the pools then start
    that many VMs (on demand, also with `warm: 0`). Errors count as no demand (tick reports them)."""
    ps = launcher.pools(settings)
    taken = {v["job"] for v in reg.vms(states=launcher.LIVE_STATES) if v.get("job")}
    want: dict[str, int] = {}
    for sname, s in launcher.sources(settings).items():
        if s["type"] != "github":
            continue
        pools_ = [p for p in (s.get("pools") or list(ps)) if p in ps]
        if not pools_:
            continue
        try:
            gh = gh_for(s) if gh_for else client(settings, s)
            n = len([j for j in queued_jobs(gh, s) if str(j["id"]) not in taken])
        except Exception as exc:  # noqa: BLE001 - no demand from this source, but say why
            out(f"launcher  {sname}: queued jobs not readable: {str(exc)[:160]}")
            continue
        ready = len([v for v in reg.vms(states=("warm", "cloning")) if v["pool"] in pools_])
        if n > ready:
            want[pools_[0]] = want.get(pools_[0], 0) + min(n, int(s.get("max_parallel", 1)))
    return want


def arc_labels(p: dict) -> list[str]:
    """Pure: the labels an ARC pool's runners carry (`labels`, else the scale set's name, as ARC registers them)."""
    return [str(x) for x in (p.get("labels") or [p.get("scale_set")]) if x]


def arc_counts(p: dict, runners: list[dict], queued: int) -> dict[str, Any]:
    """Pure: an ARC pool's runners now (online, busy / idle) and the jobs queued for its labels."""
    want = {x.lower() for x in arc_labels(p)}
    mine = [r for r in runners if want & {str(lb.get("name", "")).lower() for lb in r.get("labels") or []}]
    online = [r for r in mine if r.get("status") == "online"]
    busy = len([r for r in online if r.get("busy")])
    return {"labels": arc_labels(p), "max": p.get("max"), "online": len(online), "busy": busy,
            "idle": len(online) - busy, "queued": queued}


def _count_cancelled(gh, observed: dict, past: dict) -> int:
    """How many jobs were cancelled while they waited, since `past` began. A job that waited at the last reading and
    no longer waits or runs is read once more (10 a time): did it end as cancelled, without running?"""
    waits = {k for k, r in observed.items() if r and r[0] == "queued"}
    unsure = {k for k, r in observed.items() if r is None or r[0] == "in_progress"}
    for repo, jid in sorted(past.get("waits", set()) - waits - unsure)[:10]:
        try:
            job = gh.api("GET", f"/repos/{repo}/actions/jobs/{jid}")
            if job.get("status") == "completed" and job.get("conclusion") == "cancelled" and not _executed(job):
                past["cancelled"] = past.get("cancelled", 0) + 1
            elif result := _result(job):         # it ran and ended between two readings
                past[result] = past.get(result, 0) + 1
        except Exception:  # noqa: BLE001 - unknown is not cancelled
            pass
    past["waits"] = waits
    return past.get("cancelled", 0)


def _count_results(gh, observed: dict, past: dict) -> dict[str, int]:
    """How many jobs passed and failed since `past` began. A job that ran at the last reading and no longer waits or
    runs is read once (10 a time). A job that could not be read, or was never seen, is not counted."""
    runs = {k for k, r in observed.items() if r and r[0] == "in_progress"}
    unsure = {k for k, r in observed.items() if r is None or r[0] == "queued"}
    for repo, jid in sorted(past.get("runs", set()) - runs - unsure)[:10]:
        try:
            if result := _result(gh.api("GET", f"/repos/{repo}/actions/jobs/{jid}")):
                past[result] = past.get(result, 0) + 1
        except Exception:  # noqa: BLE001 - unknown is neither passed nor failed
            pass
    past["runs"] = runs
    return {"passed_total": past.get("passed", 0), "failed_total": past.get("failed", 0)}


def _arc_jobs(gh, source, runners, past: dict | None = None):
    """Join Actions job and runner observations in memory. Only return numeric evidence."""
    from datetime import datetime

    labels = {label.lower() for label in source["labels"]}
    busy = {}
    for runner in runners:
        rid = runner.get("id")
        if type(rid) is not int or rid <= 0:
            continue
        name = runner.get("name")
        matched = labels.intersection(str(lb.get("name", "")).lower() for lb in runner.get("labels") or [])
        if (rid not in busy and matched and runner.get("status") == "online" and runner.get("busy") is True
                and isinstance(name, str) and name):
            busy[rid] = name
        else:
            busy[rid] = None  # Missing or ambiguous runner identity cannot confirm execution.

    # Collapse repeated observations. If pages disagree about a job, omit it.
    observed = {}
    for repo, _, job in _open_run_jobs(gh, source, strict=True):
        jid, status = job.get("id"), job.get("status")
        if type(jid) is not int or jid <= 0 or not serves(source, job.get("labels") or []):
            continue
        key = (repo, jid)
        reading = (status, job.get("runner_id"), job.get("runner_name"), job.get("created_at"))
        if observed.setdefault(key, reading) != reading:
            observed[key] = None

    queued, active = [], {}
    for reading in observed.values():
        if reading is None:
            continue
        status, rid, name, created = reading
        if status == "queued":
            queued.append(created)
        elif status == "in_progress" and type(rid) is int and busy.get(rid) and busy[rid] == name:
            active[rid] = active.get(rid, 0) + 1

    result = {"queued": len(queued)}
    if past is not None:
        result["cancelled_total"] = _count_cancelled(gh, observed, past)
        result.update(_count_results(gh, observed, past))
    confirmed = sum(assignments == 1 for assignments in active.values())
    if confirmed:
        result["confirmed_running"] = confirmed
    # Job creation can precede scheduling. It establishes age only, never an exact wait.
    if queued:
        now = time.time()
        try:
            times = [datetime.fromisoformat(t) for t in queued]
            if all(t.tzinfo and 0 < t.timestamp() <= now for t in times):
                result["oldest_queued_age_s"] = int(now - min(times).timestamp())
        except (TypeError, ValueError, OSError, OverflowError):
            pass
    return result


def arc_report(settings, gh_for: Callable | None = None, history: dict | None = None) -> dict[str, dict[str, Any]]:
    """Read-only: per ARC pool (an actions-runner-controller scale set ShipOps does not manage), its runners and
    queued jobs from GitHub. The org is the pool's `org`, else the first github source's; the client is that
    source's App (else ShipOps' own). Errors are reported per pool. `history` (kept by the caller between readings)
    adds how many waiting jobs were cancelled."""
    srcs = [s for s in launcher.sources(settings).values() if s["type"] == "github" and s.get("org")]
    out: dict[str, dict[str, Any]] = {}
    for name, p in launcher.pools(settings).items():
        if p["provider"] != "arc":
            continue
        org = p.get("org") or (srcs[0]["org"] if srcs else None)
        if not org:
            out[name] = {"labels": arc_labels(p), "max": p.get("max"), "error": "no org (give the pool org:)"}
            continue
        src = next((s for s in srcs if s["org"] == org), {"type": "github", "org": org})
        try:
            gh = gh_for(src) if gh_for else client(settings, src)
            runners = (gh.api("GET", f"/orgs/{org}/actions/runners?per_page=100") or {}).get("runners")
            if not isinstance(runners, list):
                raise ValueError("missing runner page")
            jobs = _arc_jobs(gh, {**src, "labels": arc_labels(p), "public_repos": True}, runners,
                             None if history is None else history.setdefault(name, {}))
            out[name] = {**arc_counts(p, runners, jobs["queued"]), **jobs, "org": org}
        except Exception as exc:  # noqa: BLE001 - one pool must not blank the others
            out[name] = {"labels": arc_labels(p), "max": p.get("max"), "org": org, "error": str(exc)[:160]}
    return out


def launcher_error(msg: str) -> Exception:
    return RuntimeError(msg)
