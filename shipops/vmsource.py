"""Launcher source `vm`: work-org repos (owners in git.vm_merge_owners) that ShipOps' GitHub App can't reach.

The project VM is the source: every minute its runner poller (/usr/local/bin/shipops-runner-poll, its own gh login)
lists the repo's queued jobs that ask for a pool label (ci-macos / ci-windows / ci-linux) and asks the gate
`runner-job <job> <label>`. When ShipOps has no live entry for that job it answers need + a neutral runner name; the VM
then mints a single-use JIT runner config for exactly that name and label (generate-jitconfig, the owner's own
account) and sends it on stdin. ShipOps keeps the config 0600 until a pool VM is ready, starts the runner there with
it, and destroys the VM when the runner has exited (it runs one job). No standing work credential reaches ShipOps;
in the repo the runner was registered by the owner and has a plain name.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any, Callable

JIT_TTL = 50 * 60            # an unused JIT config is dropped; the VM mints a new one on its next poll
JOB_TIMEOUT = 6 * 3600
PICKUP_TIMEOUT = 20 * 60     # the runner never connected / never took the job
def _ps(script: str) -> str:
    from .buildq import powershell
    return powershell(script)


LABELS = ("ci-macos", "ci-windows", "ci-linux")   # the platform labels; a pool's own `labels` (any ci-*) also work
LABEL_RE = re.compile(r"^ci-[a-z0-9][a-z0-9-]{0,40}$")


def pool_for(settings, label: str) -> str | None:
    """The pool that serves a label: a pool's own `labels`, else by platform (tart = macOS)."""
    from . import launcher
    for name, p in launcher.pools(settings).items():
        own = [x.lower() for x in p.get("labels") or []]
        plat = p.get("platform") or launcher.PLATFORM.get(p["provider"]) or ""
        if label in own or (not own and label == f"ci-{plat}"):
            return name
    return None


def _dir():
    from . import keys
    d = keys.key_dir() / "runner-jit"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _keep(jid: int, jit: str) -> None:
    fd = os.open(_dir() / str(jid), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(jit.strip())


def _take(jid: int) -> str | None:
    p = _dir() / str(jid)
    if not p.exists():
        return None
    try:
        return p.read_text().strip() or None
    finally:
        p.unlink(missing_ok=True)


def gate_runner_job(settings, reg, project: str, rest: list[str], stdin_text: str, now: float | None = None) -> dict[str, Any]:
    """Gate `runner-job <job id> <label>` (stdin empty: may I? / stdin = the JIT config)."""
    now = now or time.time()
    if rest == ["waiting"]:                    # this project's requests without a runner: the poller checks them
        return {"ok": True, "jobs": [r["job"] for r in reg.runner_jobs(states=("queued",), limit=1000) if r["project"] == project]}
    if len(rest) == 2 and rest[0].isdigit() and rest[1] == "cancelled":
        rid = reg.runner_job_cancel(project, rest[0])
        if rid:                                # no builder is started for it, and its config is thrown away
            _take(rid)
            reg.audit("gate", "runner-job-cancelled", project, job=rest[0])
        return {"ok": True, "cancelled": bool(rid)}
    if len(rest) != 2 or not rest[0].isdigit() or not LABEL_RE.match(rest[1]):
        return {"ok": False, "error": f"usage: runner-job <job id> <{'|'.join(LABELS)}|a pool's own ci-* label>"}
    job, label = rest
    pool = pool_for(settings, label)
    if not pool:
        return {"ok": False, "error": f"no pool serves {label}"}
    expire(reg, now)
    row = reg.runner_job(project, job)
    # A retry needs a new runner name: GitHub refuses a JIT config for a name that is still registered (the
    # runner of a failed try stays listed, offline), and the poller would then never send one.
    tries = reg.db.execute("SELECT COUNT(*) FROM runner_jobs WHERE project = ? AND job = ?", (project, job)).fetchone()[0]
    name = f"{label}-{job}" if not tries else f"{label}-{job}-{tries + 1}"
    jit = (stdin_text or "").strip()
    if not jit:
        if row and row["state"] in ("queued", "started"):
            return {"ok": True, "have": True, "state": row["state"]}
        return {"ok": True, "need": True, "name": name}
    if row and row["state"] in ("queued", "started"):
        return {"ok": True, "have": True, "state": row["state"]}
    if len(jit) > 20000:
        return {"ok": False, "error": "JIT config too long"}
    rid = reg.runner_job_add(project, job, label, pool, name)
    _keep(rid, jit)
    reg.audit("gate", "runner-job", project, job=job, label=label, pool=pool)
    return {"ok": True, "queued": True, "id": rid}


def expire(reg, now: float) -> None:
    for r in reg.runner_jobs(states=("queued",)):
        if now - r["created"] > JIT_TTL:
            _take(r["id"])
            reg.runner_job_set(r["id"], state="expired")


def demand(settings, reg) -> dict[str, int]:
    """Queued VM-sourced jobs per pool (the pools start VMs for them)."""
    out: dict[str, int] = {}
    for r in reg.runner_jobs(states=("queued",)):
        out[r["pool"]] = out.get(r["pool"], 0) + 1
    return out


# The runner updates itself on its first connect when the image's runner is older than GitHub's: Runner.Listener exits
# and run-helper starts the new one. So the helper and the worker count as alive too, and the VM goes only when
# everything has been gone for GONE_GRACE seconds.
# The posix pattern can't match its own shell's command line; Windows scripts go base64-encoded (same reason, and
# whatever the account's SSH shell is).
_PS_LOG = ("if (Test-Path C:\\r\\run.cmd) { cd C:\\r } else { cd C:\\actions-runner }\n"
           "Get-Content runner.log -Tail 15 -ErrorAction SilentlyContinue\n"
           "$l = Get-ChildItem _diag\\Runner_*.log -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1\n"
           "if ($l) { Get-Content $l.FullName -Tail 15 }\n")
RUNNER_ALIVE = {"posix": "pgrep -f '[R]unner.Listener|[R]unner.Worker|[r]un-helper' >/dev/null && echo ALIVE || echo GONE",
                "windows": _ps("if ((Get-Process Runner.Listener,Runner.Worker -ErrorAction SilentlyContinue) -or "
                               "(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and "
                               "$_.CommandLine -match 'run-helper|launcher\\.cmd' })) { 'ALIVE' } else { 'GONE' }")}
GONE_GRACE = 60
# GitHub gives a queued job to any idle runner with its labels, not to the runner made for it: when two jobs of one
# label queue together, a runner can end up with nothing to do (acme's macOS VM 72 sat idle 90 min, 17 Dec 2026). A
# runner that has never started a job (no Worker_*.log) IDLE_AFTER after it started is cleaned up and its slot freed;
# if its job still waits, the poller asks again and gets a new runner.
IDLE_AFTER = 30 * 60
RUNNER_WORKED = {"posix": "ls ~/actions-runner/_diag/Worker_*.log >/dev/null 2>&1 && echo WORKED || echo IDLE",
                 "windows": _ps("if ((Test-Path C:\\r\\_diag\\Worker_*.log) -or (Test-Path C:\\actions-runner\\_diag\\Worker_*.log)) "
                                "{ 'WORKED' } else { 'IDLE' }")}
ORPHAN_AFTER = 11 * 60     # a tick ends at 10 min: a VM 'preparing' longer than that has no tick handing it out
RUNNER_LOG = {"posix": "cd ~/actions-runner 2>/dev/null && tail -n 15 runner.log; tail -n 15 \"$(ls -t _diag/Runner_*.log 2>/dev/null | head -1)\" 2>/dev/null; true",   # no _diag yet: runner.log still counts
              "windows": _ps(_PS_LOG)}
DIAG = {"posix": RUNNER_LOG["posix"] + "; echo '-- processes'; ps -eo pid,etime,args | grep -i [r]unner | cut -c1-160",
        "windows": _ps(_PS_LOG + "'-- processes'\nGet-CimInstance Win32_Process | Where-Object { $_.Name -match 'Runner|cmd' } | "
                   "ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.CommandLine }\n'-- task'\n"
                   "schtasks /query /tn shipops-runner /v /fo list | Select-String 'Status|Last Result|Last Run'\n")}


def clean(p: dict) -> bool:
    """A clean macOS pool: FileVault on and the runner as a standard user, per job."""
    return p.get("provider") == "tart" and bool(p.get("filevault")) and bool(p.get("job_user"))


def clean_password(settings, pool_name: str, p: dict) -> str | None:
    """A clean pool's admin password, for FileVault; None for any other pool."""
    if not clean(p):
        return None
    from . import secretstore, tartpool
    return settings.secret(p.get("admin_password") or secretstore.ref(settings, tartpool.admin_password_name(pool_name)))


def start_runner(settings, pool_name: str, p: dict, v: dict, jit: str, vm_exec: Callable) -> str:
    """Start the pool's kind of runner in a VM, for jobs of either source; returns what the start command said."""
    from . import ghsource
    if p.get("platform") == "windows":
        return vm_exec(p, v, ghsource.start_runner_cmd_windows(p.get("runner_dir", "C:\\actions-runner"), jit, p.get("job_user", "job"))) or ""
    if clean(p):                            # FileVault on, a standard user on the desktop (tartpool.clean_start_cmd)
        from . import tartpool
        pw = clean_password(settings, pool_name, p)
        return vm_exec(p, v, tartpool.clean_start_cmd(p["job_user"], p.get("runner_dir", "~/actions-runner")),
                       input=tartpool.clean_start_input(pw, jit)) or ""
    return vm_exec(p, v, ghsource.start_runner_cmd(p.get("runner_dir", "~/actions-runner"), jit)) or ""


def check_cmd(table: dict, kind: str, p: dict) -> str:
    """RUNNER_ALIVE / RUNNER_WORKED / RUNNER_LOG / DIAG for this pool: a clean pool's runner lives in its job user's home, which
    the admin account reads with sudo."""
    cmd = table[kind]
    if kind == "posix" and clean(p):
        from . import tartpool
        d = tartpool.clean_runner_dir(p["job_user"])
        cmd = (cmd.replace("ls ~/actions-runner/_diag/Worker_*.log", f"sudo -n sh -c 'ls {d}/_diag/Worker_*.log'")
                  .replace("pgrep -f", "sudo -n pgrep -f")      # macOS hides other users' command lines
                  .replace("cd ~/actions-runner 2>/dev/null && tail -n 15 runner.log; tail -n 15 \"$(ls -t _diag/Runner_*.log 2>/dev/null | head -1)\" 2>/dev/null",
                           f"sudo -n sh -c 'cd {d} 2>/dev/null && tail -n 15 runner.log; tail -n 15 \"$(ls -t _diag/Runner_*.log 2>/dev/null | head -1)\" 2>/dev/null'"))
    return cmd


def tick(settings, reg, vm_exec: Callable, destroy: Callable, now: float | None = None, out: Callable = print) -> None:
    from . import ghsource, launcher
    now = now or time.time()
    ps = launcher.pools(settings)
    expire(reg, now)
    for r in reg.runner_jobs(states=("started",)):                      # finish
        v = next((x for x in reg.vms(states=launcher.LIVE_STATES) if x["id"] == r["vm"]), None)
        p = ps.get(r["pool"])
        if not v or not p:
            reg.runner_job_set(r["id"], state="done")
            continue
        kind = "windows" if p.get("platform") == "windows" else "posix"
        try:
            alive = "ALIVE" in vm_exec(p, v, check_cmd(RUNNER_ALIVE, kind, p))
        except Exception as exc:  # noqa: BLE001 - unknown counts as alive, but say so
            out(f"launcher  {r['pool']}: {v['name']}: runner check failed: {str(exc)[:120]}")
            alive = True
        age = now - float(r["started"] or now)
        # each tick is a new process, so "gone since" is kept on the VM's record, not in memory
        info = v.get("info") or {}
        if alive and age > IDLE_AFTER and not info.get("worked"):
            try:
                worked = "IDLE" not in vm_exec(p, v, check_cmd(RUNNER_WORKED, kind, p))
            except Exception:  # noqa: BLE001 - unknown: leave it
                worked = True
            if worked:
                reg.vm_set(v["id"], info={**info, "worked": True})
            else:
                try:
                    destroy(r["pool"], p, v)
                except Exception as exc:  # noqa: BLE001 - the sweep retries
                    out(f"launcher  {r['pool']}: cleanup of {v['name']} failed: {str(exc)[:120]}")
                reg.runner_job_set(r["id"], state="idle")
                reg.audit("launcher", "runner-idle", r["project"], source=f"vm:{r['project']}", vm=v["name"], job=r["job"])
                out(f"launcher  {r['pool']}: {v['name']}'s runner got no job in {int(age // 60)} min (another runner took "
                    f"{r['project']} job {r['job']}); destroyed, the slot is free")
                continue
        if alive:
            if info.get("gone_since"):
                reg.vm_set(v["id"], info={k: x for k, x in info.items() if k != "gone_since"})
        elif not info.get("gone_since"):
            reg.vm_set(v["id"], info={**info, "gone_since": now})
            continue
        elif now - float(info["gone_since"]) < GONE_GRACE:
            continue
        if not alive or age > JOB_TIMEOUT:
            try:                                        # the runner's last words, for the launcher log
                for line in (vm_exec(p, v, check_cmd(RUNNER_LOG, kind, p)) or "").splitlines()[-30:]:
                    if line.strip():
                        out(f"launcher  {r['pool']}: {v['name']} runner: {line.strip()[:200]}")
            except Exception:  # noqa: BLE001
                pass
            try:
                destroy(r["pool"], p, v)
            except Exception as exc:  # noqa: BLE001 - the sweep retries
                out(f"launcher  {r['pool']}: cleanup of {v['name']} failed: {str(exc)[:120]}")
            reg.runner_job_set(r["id"], state="done" if not alive else "timed-out")
            reg.audit("launcher", "job-finished", r["project"], source=f"vm:{r['project']}", vm=v["name"], job=r["job"])
            out(f"launcher  {r['pool']}: {r['project']} job {r['job']} {'done' if not alive else 'timed out'}; {v['name']} destroyed")
    for v in reg.vms(states=("preparing",)):                            # handed out by a tick that was killed
        p = ps.get(v["pool"])
        if not p or not str(v.get("source") or "").startswith("vm:") or now - float(v["updated"]) < ORPHAN_AFTER:
            continue
        kind = "windows" if p.get("platform") == "windows" else "posix"
        try:
            alive = "ALIVE" in vm_exec(p, v, check_cmd(RUNNER_ALIVE, kind, p))
        except Exception:  # noqa: BLE001
            alive = False
        rows = [x for x in reg.runner_jobs() if str(x["job"]) == str(v["job"])]
        if alive and rows:
            reg.vm_set(v["id"], state="running")
            reg.runner_job_set(rows[-1]["id"], state="started", vm=v["id"], started=now)
            out(f"launcher  {v['pool']}: {v['name']} was left preparing with a live runner; job {v['job']} adopted")
        else:
            try:
                destroy(v["pool"], p, v)
            except Exception:  # noqa: BLE001 - the sweep retries
                pass
            out(f"launcher  {v['pool']}: {v['name']} was left preparing without a runner; destroyed")
    for r in reg.runner_jobs(states=("queued",)):                       # assign
        p = ps.get(r["pool"])
        if not p:
            continue
        warm = [v for v in reg.vms(pool=r["pool"], states=("warm",))]
        if not warm:
            continue
        v = warm[-1]
        jit = _take(r["id"])
        if not jit:
            reg.runner_job_set(r["id"], state="expired")
            continue
        reg.vm_set(v["id"], state="preparing", source=f"vm:{r['project']}", job=r["job"])
        try:
            said = start_runner(settings, r["pool"], p, v, jit, vm_exec)
            if "STARTED" not in said:
                for line in said.splitlines()[-20:]:        # why, for the launcher log
                    if line.strip():
                        out(f"launcher  {r['pool']}: {v['name']} runner: {line.strip()[:200]}")
                raise RuntimeError("the runner did not start")
            reg.vm_set(v["id"], state="running")
            reg.runner_job_set(r["id"], state="started", vm=v["id"], started=now)
            reg.audit("launcher", "job-started", r["project"], source=f"vm:{r['project']}", vm=v["name"], job=r["job"])
            out(f"launcher  {r['pool']}: {r['project']} job {r['job']} on {v['name']}")
        except Exception as exc:  # noqa: BLE001 - a VM that got a config is never reused
            out(f"launcher  {r['pool']}: {r['project']} job {r['job']} could not start: {str(exc)[:120]}")
            reg.runner_job_set(r["id"], state="expired")      # the VM poller sends a fresh config
            try:
                destroy(r["pool"], p, v)
            except Exception:  # noqa: BLE001
                pass


POLLER = r'''#!/bin/sh
# shipops: this work repo's queued pool jobs -> single-use runner configs from this VM's gh login -> ShipOps' pools
repo="$(cat /etc/shipops/runner-repo 2>/dev/null)"; [ -n "$repo" ] || exit 0
command -v gh >/dev/null && gh auth status >/dev/null 2>&1 || exit 0
# newest runs unfiltered (?status= can leave out a queued run); an in_progress run's other jobs can still wait
gh api "repos/$repo/actions/runs?per_page=50" --jq '.workflow_runs[] | select(.status != "completed") | .id' 2>/dev/null | while read -r run; do
  gh api "repos/$repo/actions/runs/$run/jobs?per_page=100" --jq '.jobs[] | select(.status=="queued") | "\(.id) \(.labels | map(select(. != "self-hosted")) | join(","))"' 2>/dev/null
done | while read -r job label; do
  case "$label" in ci-*) ;; *) continue ;; esac   # ShipOps decides which pool (if any) serves it
  ans=$(printf '' | ssh -o BatchMode=yes shipops-gate runner-job "$job" "$label") || continue
  printf '%s' "$ans" | jq -e .need >/dev/null 2>&1 || continue
  name=$(printf '%s' "$ans" | jq -r .name)
  jit=$(gh api -X POST "repos/$repo/actions/runners/generate-jitconfig" -f name="$name" -F runner_group_id=1 \
        -f 'labels[]=self-hosted' -f "labels[]=$label" -f work_folder=_work --jq .encoded_jit_config 2>/dev/null) || continue
  [ -n "$jit" ] && printf '%s' "$jit" | ssh -o BatchMode=yes shipops-gate runner-job "$job" "$label" >/dev/null
done
# a waiting request whose job was cancelled: tell ShipOps, or it starts a builder for nothing
printf '' | ssh -o BatchMode=yes shipops-gate runner-job waiting 2>/dev/null | jq -r '.jobs[]?' 2>/dev/null | while read -r job; do
  end=$(gh api "repos/$repo/actions/jobs/$job" --jq 'select(.status=="completed") | .conclusion' 2>/dev/null </dev/null) || continue
  [ "$end" = cancelled ] && printf '' | ssh -o BatchMode=yes shipops-gate runner-job "$job" cancelled >/dev/null
done
exit 0
'''

# A systemd timer (every 30 s, as the VM's own user): cron is missing on some VM images, and a crontab line
# failed there without a word. The old crontab line is removed.
CRON = r"""u=$(id -un)
printf '%s\n' '[Unit]' 'Description=shipops runner poller' '[Service]' 'Type=oneshot' "User=$u" 'ExecStart=/usr/local/bin/shipops-runner-poll' \
  | sudo tee /etc/systemd/system/shipops-runner-poll.service >/dev/null
printf '%s\n' '[Unit]' 'Description=shipops runner poller' '[Timer]' 'OnBootSec=60' 'OnUnitActiveSec=30' 'AccuracySec=5' '[Install]' 'WantedBy=timers.target' \
  | sudo tee /etc/systemd/system/shipops-runner-poll.timer >/dev/null
sudo systemctl daemon-reload && sudo systemctl enable --now shipops-runner-poll.timer >/dev/null 2>&1
(crontab -l 2>/dev/null | grep -v shipops-runner-poll | crontab -) 2>/dev/null || true"""
CRON_OFF = r"""if [ -f /etc/systemd/system/shipops-runner-poll.timer ]; then sudo systemctl disable --now shipops-runner-poll.timer >/dev/null 2>&1; sudo rm -f /etc/systemd/system/shipops-runner-poll.timer /etc/systemd/system/shipops-runner-poll.service; sudo systemctl daemon-reload; fi; true"""
