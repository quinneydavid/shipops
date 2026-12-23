"""The launcher: CI jobs and ShipOps builds in fresh VMs or pods, destroyed afterwards (docs/plans/launcher.md).

Phase 1, part 1: the settings (pools and sources), the VM records and `shipops launcher status`. Providers (tart,
nutanix) and sources (github, shipops) come in the next parts.

  launcher:
    pools:
      macos: {provider: tart, hosts: [{host, user, max_vms: 2}], template, vm: {cpu, ram_gib}, warm: 1,
              cache_root, network: bridged}
    sources:
      personal: {type: github, org, app: {id, installation, key}, labels: [ci-macos], max_parallel: 2,
                 priority: 10, public_repos: false, pools: [macos]}
"""
from __future__ import annotations

import re
import time
from typing import Any

PROVIDERS = ("tart", "nutanix", "arc")
PLATFORM = {"tart": "macos", "nutanix": None, "arc": "linux"}
SOURCE_TYPES = ("github", "shipops")
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
LABEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.:-]{1,253}$")
USER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
TART_MAX_VMS = 2                       # Apple's licence: at most two macOS VMs per Mac
VM_STATES = ("cloning", "warm", "preparing", "running", "held", "destroying", "gone", "failed")
LIVE_STATES = ("cloning", "warm", "preparing", "running", "held", "destroying")


def check_pools(raw: Any) -> list[str]:
    """Pure: problems in Settings > Launcher > Pools."""
    if raw in (None, {}):
        return []
    if not isinstance(raw, dict):
        return ["launcher.pools: a mapping of name -> {provider, ...}"]
    probs = []
    for name, p in raw.items():
        where = f"pool {name}"
        if not NAME_RE.match(str(name)):
            probs.append(f"{where}: lowercase letters, digits and '-'")
            continue
        if not isinstance(p, dict) or p.get("provider") not in PROVIDERS:
            probs.append(f"{where}: provider is one of {', '.join(PROVIDERS)}")
            continue
        warm = p.get("warm", 1 if p["provider"] != "arc" else 0)
        if not isinstance(warm, int) or warm < 0:
            probs.append(f"{where}: warm is a whole number (0 = none)")
        if p["provider"] == "tart":
            hosts = p.get("hosts")
            if not isinstance(hosts, list) or not hosts:
                probs.append(f"{where}: hosts: [{{host, user, max_vms}}]")
            else:
                for h in hosts:
                    if not isinstance(h, dict) or not HOST_RE.match(str(h.get("host") or "")) \
                            or not USER_RE.match(str(h.get("user") or "")):
                        probs.append(f"{where}: each host needs host and user")
                    elif not 1 <= int(h.get("max_vms", TART_MAX_VMS)) <= TART_MAX_VMS:
                        probs.append(f"{where}: max_vms 1-{TART_MAX_VMS} per Mac (Apple's licence)")
                    elif h.get("macs") is not None and (not isinstance(h["macs"], list) or not all(
                            re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", str(m)) for m in h["macs"])):
                        probs.append(f"{where}: macs: [aa:bb:cc:dd:ee:ff, ...] (lowercase), one per fixed slot")
            if not str(p.get("template") or "").strip():
                probs.append(f"{where}: template (a tart image, e.g. ghcr.io/cirruslabs/macos-sequoia-xcode:16)")
            if p.get("network", "bridged") not in ("bridged", "nat"):
                probs.append(f"{where}: network bridged or nat")
            if p.get("filevault") is not None and not isinstance(p["filevault"], bool):
                probs.append(f"{where}: filevault true or false")
            if p.get("filevault") and not USER_RE.match(str(p.get("job_user") or "")):
                probs.append(f"{where}: filevault needs job_user (the standard user jobs run as, e.g. job)")
            if p.get("job_user") is not None and (not USER_RE.match(str(p["job_user"])) or p["job_user"] == p.get("vm_user", "admin")):
                probs.append(f"{where}: job_user is a separate account name (not the admin vm_user)")
        if p["provider"] == "nutanix":
            t = p.get("template") if isinstance(p.get("template"), dict) else {}
            if not (t.get("vm") or t.get("recovery_point")):
                probs.append(f"{where}: template: {{vm: <extId>}} or {{recovery_point: <extId>}}")
            if not p.get("subnet"):
                probs.append(f"{where}: subnet (the clone subnet's extId)")
            if not isinstance(p.get("ips"), list) or not p["ips"]:
                probs.append(f"{where}: ips (the reserved clone addresses)")
            lg = p.get("login") if isinstance(p.get("login"), dict) else {}
            if not (lg.get("user") and lg.get("password")):
                probs.append(f"{where}: login: {{user, password}} (Vault refs of the launcher's Prism user)")
            if not isinstance(p.get("slots"), int) or p["slots"] < 1:
                probs.append(f"{where}: slots (a whole number, 1 or more)")
            if p.get("platform") not in ("windows", "linux"):
                probs.append(f"{where}: platform windows or linux")
        if p["provider"] == "arc" and not p.get("scale_set"):
            probs.append(f"{where}: scale_set (the ARC runner scale set it reports)")
    return probs


def check_sources(raw: Any, pools: Any = None) -> list[str]:
    """Pure: problems in Settings > Launcher > Sources."""
    if raw in (None, {}):
        return []
    if not isinstance(raw, dict):
        return ["launcher.sources: a mapping of name -> {type, ...}"]
    known = set(pools or {}) if isinstance(pools, dict) else set()
    probs = []
    for name, s in raw.items():
        where = f"source {name}"
        if not NAME_RE.match(str(name)):
            probs.append(f"{where}: lowercase letters, digits and '-'")
            continue
        if not isinstance(s, dict) or s.get("type") not in SOURCE_TYPES:
            probs.append(f"{where}: type is one of {', '.join(SOURCE_TYPES)}")
            continue
        if s["type"] == "github":
            if not (s.get("org") or s.get("repo")):
                probs.append(f"{where}: org (or repo: owner/name)")
            app = s.get("app") if isinstance(s.get("app"), dict) else {}
            for k in ("id", "key"):                     # no app: ShipOps' own App (git.app_id / git.app_private_key)
                if s.get("app") is not None and not app.get(k):
                    probs.append(f"{where}: app.{k} (a Vault ref for the key), or leave app out for ShipOps' own App")
            labels = s.get("labels")
            if not isinstance(labels, list) or not labels or not all(LABEL_RE.match(str(x)) for x in labels):
                probs.append(f"{where}: labels: [the runs-on labels it serves]")
        for p in s.get("pools") or []:
            if known and p not in known:
                probs.append(f"{where}: unknown pool {p}")
        mp = s.get("max_parallel", 1)
        if not isinstance(mp, int) or mp < 1:
            probs.append(f"{where}: max_parallel 1 or more")
    return probs


def pools(settings) -> dict[str, dict]:
    raw = (settings.get("launcher.pools") if settings else None) or {}
    return {n: p for n, p in raw.items() if not check_pools({n: p})} if isinstance(raw, dict) else {}


def sources(settings) -> dict[str, dict]:
    raw = (settings.get("launcher.sources") if settings else None) or {}
    ps = (settings.get("launcher.pools") if settings else None) or {}
    return {n: s for n, s in raw.items() if not check_sources({n: s}, ps)} if isinstance(raw, dict) else {}


def slots(pool: dict) -> int:
    """Pure: how many VMs the pool may hold at once (warm ones included). A clean pool leaves one slot of each Mac to
    the others: its VM encrypts for an hour before its job, and two of them kept every other Mac job waiting for
    80 minutes (22 Dec 2026)."""
    if pool["provider"] == "tart":
        per_mac = [min(int(h.get("max_vms", TART_MAX_VMS)), TART_MAX_VMS) for h in pool.get("hosts") or []]
        return sum(max(1, n - 1) if pool.get("filevault") else n for n in per_mac)
    return int(pool.get("slots") or 0)


def failure_reason(error: str) -> str:
    """Pure: the part of a hypervisor error that says why, without ids: it is cut short wherever it is shown."""
    text = re.sub(r"\s*(on|for|of) the VM with UUID '?[0-9a-f-]{36}'?", "", str(error))
    text = re.sub(r"'?\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b'?", "a VM", text)
    text = re.sub(r"^task FAILED:\s*([A-Z]+-\d+\s*)?", "", text)
    return " ".join(text.split())[:300]


def pools_for(ps: dict[str, dict], srcs: dict[str, dict], wanted: str) -> list[str]:
    """Pure: the pools that can run a job, named by its pool or by its labels (comma separated)."""
    names = {x for x in wanted.split(",") if x}
    hit = [n for n in ps if n in names]
    if hit:
        return hit
    own = {str(x) for s in srcs.values() for x in s.get("labels") or []}
    for s in srcs.values():
        if set(s.get("labels") or []) & names & own:
            hit += [n for n in s.get("pools") or [] if n in ps and n not in hit]
    return hit


def pool_full(ps: dict[str, dict], name: str, vms: list[dict]) -> bool:
    """Pure: no slot is free, so a new job waits for its turn. Tart pools on the same Mac share its slots."""
    p = ps[name]
    live = [v for v in vms if v["state"] in LIVE_STATES and v["pool"] in ps]
    if sum(1 for v in live if v["pool"] == name) >= slots(p):
        return True
    if p["provider"] != "tart":
        return False
    hosts = {h["host"]: min(int(h.get("max_vms", TART_MAX_VMS)), TART_MAX_VMS) for h in p.get("hosts") or []}
    return bool(hosts) and all(sum(1 for v in live if v.get("host") == h) >= n for h, n in hosts.items())


def status_text(ps: dict[str, dict], srcs: dict[str, dict], vms: list[dict], now: float | None = None,
                arc: dict[str, dict] | None = None) -> str:
    """Pure: pools with slots in use and warm VMs, sources, and the live VMs."""
    now = now if now is not None else time.time()
    if not ps and not srcs:
        return "Launcher: no pools or sources set up (Settings > Launcher).\n"
    lines = ["Pools:"]
    for n, p in ps.items():
        if p["provider"] == "arc":              # reported only: runners GitHub lists for the scale set's labels
            a = (arc or {}).get(n) or {}
            if a.get("error"):
                lines.append(f"  {n:12} arc      not readable: {a['error']}")
            elif a:
                lines.append(f"  {n:12} arc      {a['busy']}/{a.get('max') or '-'} busy, {a['idle']} idle, {a['queued']} queued"
                             f"  labels {', '.join(a['labels'])}")
            else:
                lines.append(f"  {n:12} arc      labels {', '.join(p.get('labels') or [p.get('scale_set')])} (not read)")
            continue
        live = [v for v in vms if v["pool"] == n and v["state"] in LIVE_STATES]
        warm = sum(1 for v in live if v["state"] == "warm")
        lines.append(f"  {n:12} {p['provider']:8} {len(live)}/{slots(p) if p['provider'] != 'arc' else '-'} in use, "
                     f"{warm}/{p.get('warm', 1 if p['provider'] != 'arc' else 0)} warm")
    lines.append("Sources:")
    for n, s in srcs.items():
        what = s.get("org") or s.get("repo") or "build queue"
        lines.append(f"  {n:12} {s['type']:8} {what}  labels {', '.join(s.get('labels') or []) or '-'}  "
                     f"max {s.get('max_parallel', 1)}")
    live = [v for v in vms if v["state"] in LIVE_STATES]
    lines.append("Live VMs:" if live else "Live VMs: none")
    for v in live:
        age = int(now - float(v["created"])) // 60
        lines.append(f"  #{v['id']} {v['pool']:10} {v['name']:24} {v['state']:10} {v.get('source') or '-':10} "
                     f"{v.get('job') or '-'}  {age} min")
    return "\n".join(lines) + "\n"


def on_demand(pool: dict, reg, pool_name: str, demand: int) -> int:
    """Pure-ish: how many ready VMs the pool should have for the queued jobs waiting on it (within its slots).
    `warm: 0` pools start a VM only when a job is queued for them; a busy VM counts against the slots."""
    if demand <= 0:
        return 0
    busy = len(reg.vms(pool=pool_name, states=("preparing", "running")))
    return max(0, min(demand, slots(pool) - busy))


_LAST: dict[str, str] = {}


def turns(ps: dict[str, dict], reg) -> list[tuple[str, dict]]:
    """The pools in the order they may start VMs: the one that has waited longest since its last VM goes first. Two
    tart pools share one Mac's 2 slots; in a fixed order a busy macos pool took every slot that came free and a
    macos-clean job never got one (acme, 22 Dec 2026)."""
    last = {name: max((float(v["created"]) for v in reg.vms(pool=name, limit=1)), default=0.0) for name in ps}
    return sorted(ps.items(), key=lambda kv: last[kv[0]])


def tick(settings, reg, live: bool, out=print) -> None:
    """Each pool: sweep leftovers and keep its warm VMs (tart now; nutanix in phase 2)."""
    if not live:
        return
    from . import ghsource, ntxpool, runners, tartpool, vmsource
    plain = out

    def out(line: str) -> None:                              # also kept for the Runners page (once per change)
        plain(line)
        try:
            parts = line.split()
            runners.log_line(reg, parts[1].rstrip(":") if len(parts) > 1 else "", line, _LAST)
        except Exception:  # noqa: BLE001 - logging never stops a tick
            pass
    clients: dict = {}

    def ntx(name, p):
        if name not in clients:
            clients[name] = ntxpool.client(settings, p)
        return clients[name]
    demand = ghsource.demand(settings, reg, out=out)        # queued jobs with no ready VM, per pool
    for k, n in vmsource.demand(settings, reg).items():      # and work repos' jobs, sent by their project VMs
        demand[k] = demand.get(k, 0) + n
    for name, p in turns(pools(settings), reg):
        try:
            if p["provider"] == "tart":
                tartpool.tick(name, p, reg, out=out, demand=demand.get(name, 0),
                              password=vmsource.clean_password(settings, name, p))
            elif p["provider"] == "nutanix":
                ntxpool.tick(name, p, reg, ntx(name, p), out=out, demand=demand.get(name, 0))
        except Exception as exc:  # noqa: BLE001 - one pool must not stop the others
            out(f"launcher  {name}: skipped: {str(exc)[:160]}")

    def vm_exec(p, v, cmd, input=None):
        if p["provider"] == "tart":
            return tartpool.vm_exec(p, v, cmd, input=input)
        if p["provider"] == "nutanix":
            return ntxpool.vm_exec(p, v, cmd)
        raise RuntimeError(f"provider {p['provider']} cannot run jobs")

    def destroy(pool_name, p, v):
        if p["provider"] == "tart":
            tartpool.destroy(p, v, reg)
        elif p["provider"] == "nutanix":
            ntxpool.destroy(ntx(pool_name, p), v, reg)
    ghsource.tick(settings, reg, vm_exec, destroy, out=out)
    vmsource.tick(settings, reg, vm_exec, destroy, out=out)
