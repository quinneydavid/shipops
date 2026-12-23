"""The Runners page: the launcher's pools and VMs, its job sources, the shared builders and what they log.

Pure view of settings + registry. Resources are what each live VM was given (the pool's vm: cpu / ram_gib),
counted against the pool's slots; the log is the launcher's and the builders' recent audit events (job started /
finished, VM ready, errors), newest first. A builder job's own log comes from buildq.read_log.
"""
from __future__ import annotations

import json
import time
from typing import Any

LIVE = ("cloning", "warm", "preparing", "running")
LOG_ACTIONS = ("job-started", "job-finished", "launcher-log", "build-queued", "run-queued", "build-started", "build-finished")


def view(settings, reg, now: float | None = None) -> dict[str, Any]:
    from . import buildq, launcher
    now = now or time.time()
    vms = reg.vms(states=LIVE)
    results = reg.ci_results()
    pools = []
    for name, p in launcher.pools(settings).items():
        mine = [v for v in vms if v["pool"] == name]
        vm = p.get("vm") or {}
        cpu, ram = int(vm.get("cpu") or 0), float(vm.get("ram_gib") or 0)
        slots = launcher.slots(p)
        if p["provider"] == "arc":              # reported only; filled in by add_arc (GitHub)
            pools.append({"name": name, "provider": "arc", "platform": "linux", "arc": None})
            continue
        pools.append({"name": name, "provider": p["provider"], "platform": p.get("platform") or launcher.PLATFORM.get(p["provider"]) or "",
                      "slots": slots, "passed_total": results.get(name, {}).get("passed", 0),
                      "failed_total": results.get(name, {}).get("failed", 0), "warm_target": int(p.get("warm", 1)),
                      "busy": len([v for v in mine if v["state"] in ("preparing", "running")]),
                      "warm": len([v for v in mine if v["state"] == "warm"]),
                      "starting": len([v for v in mine if v["state"] == "cloning"]),
                      "cpu": {"used": cpu * len(mine), "max": cpu * slots},
                      "ram_gib": {"used": ram * len(mine), "max": ram * slots},
                      "template": p.get("template") if isinstance(p.get("template"), str) else (p.get("template") or {}).get("vm", "")})
    live = [{"id": v["id"], "pool": v["pool"], "name": v["name"], "state": v["state"], "source": v.get("source") or "",
             "job": v.get("job") or "", "repo": (v.get("info") or {}).get("repo", ""), "age_s": int(now - float(v["created"])),
             "ext_id": (v.get("info") or {}).get("ext_id", "")}
            for v in vms]
    sources = [{"name": n, "type": s["type"], "org": s.get("org") or s.get("repo") or "", "labels": s.get("labels") or [],
                "pools": s.get("pools") or [], "max_parallel": int(s.get("max_parallel", 1)),
                "running": len([v for v in vms if v.get("source") == n and v["state"] in ("preparing", "running")])}
               for n, s in launcher.sources(settings).items()]
    builders = []
    for name, b in buildq.builders(settings).items():
        recent = reg.jobs(builder=name, states=("done", "failed"), limit=5)
        # Read all active jobs in one snapshot. SQLite LIMIT -1 removes the history cutoff.
        active = reg.jobs(builder=name, states=("queued", "running"), limit=-1)
        ended = reg.job_counts(name)
        builders.append({"name": name, "kind": b["kind"],
                         "running": [_job(j, now) for j in active if j["state"] == "running"],
                         "queued": sum(j["state"] == "queued" for j in active),
                         "cancelled_total": ended.get("cancelled", 0),
                         "passed_total": ended.get("done", 0), "failed_total": ended.get("failed", 0),
                         "recent": [_job(j, now) for j in recent]})
    log = []
    for a in reg.audit_log(limit=400):
        if a["action"] in LOG_ACTIONS:
            try:
                d = json.loads(a["detail"] or "{}")
            except ValueError:
                d = {}
            log.append({"ts": a["ts"], "action": a["action"], "project": a.get("project") or "",
                        "text": d.get("line") or ", ".join(f"{k}={v}" for k, v in d.items() if v not in (None, ""))[:300]})
        if len(log) >= 60:
            break
    return {"pools": pools, "vms": live, "sources": sources, "builders": builders, "log": log, "now": now}


def add_arc(out: dict, arc: dict[str, dict]) -> None:
    """Pure: ARC pools' runners and queued jobs (ghsource.arc_report) onto their cards."""
    for p in out["pools"]:
        if p.get("provider") == "arc":
            p["arc"] = arc.get(p["name"])


def add_live(out: dict, stats: dict[str, dict]) -> None:
    """Pure: live CPU / memory use (Prism) on each VM and, per pool, the average over its VMs that report it."""
    for v in out["vms"]:
        st = stats.get(v.get("ext_id") or "") or {}
        v["cpu_pct"], v["mem_pct"] = st.get("cpu_pct"), st.get("mem_pct")
    for p in out["pools"]:
        if p.get("provider") == "arc":
            continue
        mine = [v for v in out["vms"] if v["pool"] == p["name"] and v.get("cpu_pct") is not None]
        p["live"] = {"cpu_pct": round(sum(v["cpu_pct"] for v in mine) / len(mine), 1),
                     "mem_pct": round(sum(v.get("mem_pct") or 0 for v in mine) / len(mine), 1), "vms": len(mine)} if mine else None


def _job(j: dict, now: float) -> dict[str, Any]:
    end = j.get("finished") or now
    start = j.get("started") or j["created"]
    return {"id": j["id"], "project": j["project"], "target": j["target"], "mode": j["mode"], "state": j["state"],
            "ref": j["refname"], "secs": int(end - start), "when": j.get("finished") or j.get("started") or j["created"],
            "result": j.get("result") or {}}


def log_line(reg, pool: str, line: str, last: dict[str, str]) -> None:
    """A launcher tick line kept for the page, once per change (a repeated 'skipped' every tick is logged once)."""
    if last.get(pool) == line:
        return
    last[pool] = line
    reg.audit("launcher", "launcher-log", None, pool=pool, line=line[:300])


# --- live host use of the shared builders (over the same SSH login builds use) -------------------------------------
HOST_STATS = {
    # macOS: CPU from top, memory from the page counts, disk of the data volume
    "apple": r"""top -l 2 -n 0 -s 1 | grep 'CPU usage' | tail -1
echo MEM $(sysctl -n hw.memsize) $(vm_stat | awk '/page size of/ {ps=$8} /Pages active/ {a=$3} /Pages wired/ {w=$4} /occupied by compressor/ {c=$5} END {gsub(/\./,"",a); gsub(/\./,"",w); gsub(/\./,"",c); printf "%.0f", (a+w+c)*ps}')
df -k /System/Volumes/Data 2>/dev/null | tail -1 | awk '{printf "DISK %.0f %.0f\n", $2*1024, $3*1024}'""",
    "windows": ("powershell -NoProfile -Command \"$c=(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average; "
                "$o=Get-CimInstance Win32_OperatingSystem; $d=Get-CimInstance Win32_LogicalDisk -Filter \\\"DeviceID='C:'\\\"; "
                "'CPU ' + $c; 'MEM ' + ($o.TotalVisibleMemorySize*1024) + ' ' + (($o.TotalVisibleMemorySize-$o.FreePhysicalMemory)*1024); "
                "'DISK ' + $d.Size + ' ' + ($d.Size-$d.FreeSpace)\""),
}


def parse_host_stats(text: str) -> dict[str, float]:
    """Pure: {cpu_pct, mem_used_gib, mem_total_gib, mem_pct, disk_used_gib, disk_total_gib, disk_pct} from HOST_STATS output."""
    import re
    out: dict[str, float] = {}
    gib = 1024 ** 3
    m = re.search(r"CPU usage:\s*([\d.]+)% user,\s*([\d.]+)% sys", text)
    if m:
        out["cpu_pct"] = round(float(m.group(1)) + float(m.group(2)), 1)
    m = re.search(r"^CPU (\d+(?:\.\d+)?)\s*$", text, re.M)
    if m:
        out["cpu_pct"] = round(float(m.group(1)), 1)
    m = re.search(r"^MEM (\d+) (\d+)", text, re.M)
    if m and int(m.group(1)):
        tot, used = int(m.group(1)), int(m.group(2))
        out.update(mem_total_gib=round(tot / gib, 1), mem_used_gib=round(used / gib, 1), mem_pct=round(100 * used / tot, 1))
    m = re.search(r"^DISK (\d+) (\d+)", text, re.M)
    if m and int(m.group(1)):
        tot, used = int(m.group(1)), int(m.group(2))
        out.update(disk_total_gib=round(tot / gib), disk_used_gib=round(used / gib), disk_pct=round(100 * used / tot, 1))
    return out


def builder_stats(settings, ssh=None) -> dict[str, dict]:
    """Each shared builder's live CPU / memory / disk (an unreachable one gets {error})."""
    from . import buildq
    ssh = ssh or buildq.ssh_run
    got = {}
    for name, b in buildq.builders(settings).items():
        cmd = HOST_STATS.get(b["kind"])
        if not cmd:
            continue
        try:
            got[name] = parse_host_stats(ssh(name, b, cmd, timeout=30))
        except Exception as exc:  # noqa: BLE001
            got[name] = {"error": str(exc)[:160]}
    return got
