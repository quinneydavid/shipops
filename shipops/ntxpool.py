"""Launcher provider `nutanix`: Windows/Linux VMs cloned from a template VM in Prism, destroyed after the job
(docs/plans/launcher.md, phase 2).

  pools:
    windows:
      provider: nutanix
      platform: windows
      template: {vm: <template VM extId>}        # sysprepped, category-tagged; the template contract in the plan
      subnet: <subnet extId>
      ips: [192.0.2.240, 192.0.2.241, ...]       # the reserved clone range: one address per live VM
      slots: 2
      warm: 1
      vm: {cpu: 4, ram_gib: 8}
      login: {user: vault:..., password: vault:...}   # a Prism user that may clone the template, power/delete its clones
      vm_user: launcher                          # the template's admin account (SSH key = ShipOps' launcher key)
      runner_dir: C:\\actions-runner

Lifecycle: clone (address from `ips` set on the clone's NIC) -> wait for the clone task -> power on -> wait for SSH as
vm_user -> warm. Destroy: power off, delete (the clone is owned by the launcher user, which may delete it). The sweep
deletes `launcher-<pool>-*` clones ShipOps has no live record of and closes records whose VM is gone.
Clone request shapes follow VMM v4; check them live the first time (`shipops launcher status` shows failures).
"""
from __future__ import annotations

import subprocess
import time
from typing import Any, Callable

from . import launcher, nutanix
from .tartpool import PREFIX, vm_name

WARM_MAX_AGE = 24 * 3600
UNUSED_AFTER = 30 * 60     # a VM made for a job that went away is deleted: another pool may be waiting for its memory


def client(settings, pool: dict):
    lg = pool["login"]
    return nutanix.PrismClient(settings.require("hypervisor.endpoint"), settings.secret(lg["user"]), settings.secret(lg["password"]),
                               verify_tls=bool(settings.get("hypervisor.verify_tls", True)),
                               vmm_version=settings.get("hypervisor.vmm_version", "v4.0"))


def free_ip(pool_name: str, pool: dict, reg) -> str | None:
    used = {(v.get("info") or {}).get("ip") for v in reg.vms(pool=pool_name, states=launcher.LIVE_STATES)}
    return next((ip for ip in pool.get("ips") or [] if ip not in used), None)


def clone_body(pool: dict, name: str, ip: str, vmm: str = "v4.0") -> dict[str, Any]:
    """Pure: the v4 clone override: name, size, and the NIC on the clone subnet with the chosen address."""
    nic = nutanix._nic(pool["subnet"], vmm, assign_ip=True)
    info = nic.get("networkInfo") or nic.get("nicNetworkInfo")
    info["ipv4Config"]["ipAddress"] = {"$objectType": "common.v1.config.IPv4Address", "value": ip}
    vm = pool.get("vm") or {}
    body: dict[str, Any] = {"name": name, "nics": [nic]}
    if vm.get("cpu"):
        body.update(numSockets=int(vm["cpu"]), numCoresPerSocket=1)
    if vm.get("ram_gib"):
        body["memorySizeBytes"] = int(vm["ram_gib"]) * 1024 ** 3
    return body


def ssh_vm(pool: dict, ip: str, name: str, command: str, timeout: int = 120) -> str:
    from . import keys
    key, _ = keys.ensure_key("launcher")
    kh = keys.key_dir() / "known_hosts.d" / f"launcher-vm-{name}"
    kh.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ssh", "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "IdentitiesOnly=yes",
                        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={kh}",
                        f"{pool.get('vm_user', 'launcher')}@{ip}", command], capture_output=True, text=True, errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{name}: exit {r.returncode}: {(r.stderr or '').strip()[:200]}")
    return r.stdout


def vm_exec(pool: dict, v: dict, command: str, timeout: int = 120) -> str:
    return ssh_vm(pool, (v.get("info") or {})["ip"], v["name"], command, timeout)


def tasks_ready_cmd() -> str:
    """Windows: a no-op SYSTEM task that must really run. Right after boot SSH answers while Task Scheduler still drops
    runs it reports as started (17 Dec 2026), so 'SSH answers' alone is not ready."""
    from .buildq import powershell
    return powershell("$f = \"$env:ProgramData\\shipops-ready.txt\"; Remove-Item $f -ErrorAction SilentlyContinue\n"
                      "$null = schtasks /create /tn shipops-ready /tr \"cmd /c echo ok > $f\" /sc once /st 23:59 /ru SYSTEM /f 2>&1\n"
                      "$null = schtasks /run /tn shipops-ready 2>&1\n"
                      "for ($i = 0; $i -lt 5 -and -not (Test-Path $f); $i++) { Start-Sleep 2 }\n"
                      "if (Test-Path $f) { $null = schtasks /delete /tn shipops-ready /f 2>&1; 'TASKS-READY' } else { 'not yet' }\n")


def template_on(pool: dict, c) -> bool:
    """A template that is running is being refreshed (booted from its sealed state to update it): a clone of it now
    would be an unsealed half-update, so the pool waits until it is off again."""
    tmpl = (pool.get("template") or {}).get("vm")
    if not tmpl:
        return False
    try:
        return str(c.get_vm(tmpl)[0].get("powerState", "")).upper() == "ON"
    except Exception:  # noqa: BLE001 - unreadable: create() reports it
        return False


BOOT_MAX = 20 * 60     # a clone not ready this long after it was made is deleted


def ready(pool_name: str, pool: dict, reg, c, ssh=ssh_vm, now: float | None = None) -> list[str]:
    """One quick check per booting clone (a tick must never wait for a boot: ticks end at 10 min and a killed tick
    leaves VMs half-handed-out): SSH as the admin account, then on Windows a SYSTEM task that really runs."""
    now = now if now is not None else time.time()
    said = []
    for v in reg.vms(pool=pool_name, states=("cloning",)):
        info = v.get("info") or {}
        if not info.get("ext_id"):
            # a tick that died mid-clone never recorded the id: give the slot back after the boot limit (the sweep
            # then deletes the clone by name, since no live record holds it any more)
            if now - float(v["created"]) > BOOT_MAX:
                reg.vm_set(v["id"], state="failed", info={**info, "error": "clone never recorded (tick ended mid-clone)"})
                reg.audit("launcher", "vm-failed", None, pool=pool_name, vm=v["name"], error="clone never recorded")
                said.append(f"{v['name']} was never recorded; slot freed")
            continue
        ok = False
        try:
            ok = "ready" in ssh(pool, info["ip"], v["name"], "echo ready", 20) and (
                pool.get("platform") != "windows" or "TASKS-READY" in ssh(pool, info["ip"], v["name"], tasks_ready_cmd(), 60))
        except Exception:  # noqa: BLE001 - still booting / sysprep specialize
            pass
        if ok:
            reg.vm_set(v["id"], state="warm")
            reg.audit("launcher", "vm-created", None, pool=pool_name, vm=v["name"], ip=info["ip"])
            said.append(f"warm VM #{v['id']} ready")
        elif now - float(v["created"]) > BOOT_MAX:
            try:
                delete(c, info["ext_id"])
            except Exception:  # noqa: BLE001 - the sweep retries
                pass
            reg.vm_set(v["id"], state="failed", info={**info, "error": "not ready 20 min after the clone"})
            reg.audit("launcher", "vm-failed", None, pool=pool_name, vm=v["name"], error="not ready 20 min after the clone")
            said.append(f"{v['name']} never got ready; deleted")
    return said


def create(pool_name: str, pool: dict, reg, c, ssh=ssh_vm, sleep: Callable = time.sleep, out: Callable = print) -> int | None:
    live = reg.vms(pool=pool_name, states=launcher.LIVE_STATES)
    if len(live) >= launcher.slots(pool):
        return None
    ip = free_ip(pool_name, pool, reg)
    if not ip:
        return None
    vid = reg.vm_add(pool_name, "pending", state="cloning")
    name = vm_name(pool_name, vid)
    reg.vm_set(vid, name=name, info={"ip": ip})
    try:
        tmpl = pool["template"].get("vm")
        if not tmpl:
            raise RuntimeError("template.vm (a template VM extId) is needed for clones")
        _, etag = c.get_vm(tmpl)
        body, _ = c.request("POST", f"/api/vmm/{c.vmm}/ahv/config/vms/{tmpl}/$actions/clone", clone_body(pool, name, ip, c.vmm), etag=etag)
        task = c.wait_task(body)
        ext = c.affected_vm(task, exclude=(tmpl,))
        state = c.get_vm(ext)[0] if ext else {}
        if not ext or state.get("name") != name:       # never trust the task order: the clone is the VM with our name
            found = [x for x in c.find_vms(name) if x.get("name") == name and x.get("extId") != tmpl]
            if len(found) != 1:
                raise RuntimeError(f"clone finished but {name} was not found exactly once ({len(found)})")
            ext = found[0]["extId"]
            state, _ = c.get_vm(ext)
        reg.vm_set(vid, info={"ip": ip, "ext_id": ext})
        if str(state.get("powerState", "")).upper() != "ON":
            c.power(ext, "power-on")
        return vid                     # still 'cloning' (booting): ready() checks it on the next ticks, never waits here
    except Exception as exc:  # noqa: BLE001 - never leave a half-made clone behind
        ext = next((x.get("info", {}).get("ext_id") for x in reg.vms(pool=pool_name) if x["id"] == vid), None)
        if ext:
            try:
                delete(c, ext)
            except Exception:  # noqa: BLE001
                pass
        reg.vm_set(vid, state="failed", info={"ip": ip, "error": str(exc)[:300]})
        reg.audit("launcher", "vm-failed", None, pool=pool_name, vm=name, error=str(exc)[:500])
        out(f"launcher  {pool_name}: a VM could not start: {launcher.failure_reason(str(exc))}")
        return None


def delete(c, ext: str) -> None:
    """Power off and delete one of ShipOps' clones. Refuses any VM whose name isn't a launcher clone (the template
    above all): a wrong id must never reach a power or delete call."""
    vm, _ = c.get_vm(ext)
    if not str(vm.get("name") or "").startswith(PREFIX):
        raise RuntimeError(f"refused to delete {vm.get('name') or ext}: not a launcher clone")
    try:
        st, _ = c.get_vm(ext)
        if str(st.get("powerState", "")).upper() == "ON":
            c.power(ext, "power-off")
    except nutanix.NutanixError:
        pass
    c.delete_vm(ext)


def destroy(c, v: dict, reg) -> None:
    reg.vm_set(v["id"], state="destroying")
    ext = (v.get("info") or {}).get("ext_id")
    if ext:
        delete(c, ext)
    reg.vm_set(v["id"], state="gone")
    reg.audit("launcher", "vm-destroyed", None, pool=v["pool"], vm=v["name"])


def sweep(pool_name: str, pool: dict, reg, c, now: float | None = None) -> list[str]:
    now = now if now is not None else time.time()
    done = []
    live = {v["name"]: v for v in reg.vms(pool=pool_name, states=launcher.LIVE_STATES)}
    vms = c.find_vms_prefix(f"{PREFIX}{pool_name}-") if hasattr(c, "find_vms_prefix") else \
        [x for x in c.paged(f"/api/vmm/{c.vmm}/ahv/config/vms", filter_=f"startswith(name, '{PREFIX}{pool_name}-')")]
    names = {x.get("name"): x.get("extId") for x in vms}
    for n, ext in names.items():
        if n not in live and ext:
            delete(c, ext)
            done.append(f"deleted leftover {n}")
    for v in live.values():
        if v["state"] in ("warm", "running", "held", "preparing") and v["name"] not in names:
            reg.vm_set(v["id"], state="gone")
            done.append(f"{v['name']} is gone")
        elif v["state"] == "warm" and now - float(v["created"]) > WARM_MAX_AGE:
            destroy(c, v, reg)
            done.append(f"recycled warm {v['name']}")
        elif v["state"] == "destroying":          # an earlier delete failed: finish it, or the slot stays taken for good
            ext = names.get(v["name"])
            try:
                if ext:
                    delete(c, ext)
                reg.vm_set(v["id"], state="gone")
                reg.audit("launcher", "vm-destroyed", None, pool=pool_name, vm=v["name"])
                done.append(f"finished deleting {v['name']}")
            except Exception as exc:  # noqa: BLE001 - tried again next tick
                done.append(f"could not delete {v['name']}: {str(exc)[:120]}")
    return done


def drop_unused(pool_name: str, pool: dict, reg, c, demand: int, now: float | None = None) -> list[str]:
    """Delete ready VMs above the pool's own `warm` number that no queued job wants any more. They were made for a job
    that was cancelled or that ran elsewhere (a wintest VM held 8 GiB for over an hour while no Windows VM could
    start, 23 Dec 2026)."""
    now = now if now is not None else time.time()
    ready_vms = sorted(reg.vms(pool=pool_name, states=("warm",)), key=lambda v: float(v["created"]))
    keep = max(int(pool.get("warm", 1)), demand)
    said = []
    for v in ready_vms[:max(0, len(ready_vms) - keep)]:
        if now - float(v["created"]) < UNUSED_AFTER:
            continue
        try:
            destroy(c, v, reg)
            said.append(f"{v['name']} deleted: no job wants it any more")
        except Exception as exc:  # noqa: BLE001 - the sweep finishes it
            said.append(f"could not delete {v['name']}: {str(exc)[:120]}")
    return said


def tick(pool_name: str, pool: dict, reg, c, out: Callable = print, ssh=ssh_vm, demand: int = 0) -> None:
    for line in sweep(pool_name, pool, reg, c):
        out(f"launcher  {pool_name}: {line}")
    want = max(int(pool.get("warm", 1)), launcher.on_demand(pool, reg, pool_name, demand))   # queued jobs start VMs
    have = len(reg.vms(pool=pool_name, states=("warm", "cloning")))
    for line in ready(pool_name, pool, reg, c, ssh=ssh):
        out(f"launcher  {pool_name}: {line}")
    for line in drop_unused(pool_name, pool, reg, c, demand):
        out(f"launcher  {pool_name}: {line}")
    if want > have and template_on(pool, c):
        out(f"launcher  {pool_name}: the template VM is powered on (being refreshed?): no clones until it is off")
        return
    for _ in range(max(0, want - have)):
        vid = create(pool_name, pool, reg, c, ssh=ssh, out=out)
        if vid is None:
            break
        out(f"launcher  {pool_name}: VM #{vid} cloned, booting")
