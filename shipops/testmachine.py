"""Test machines: a builder of kind `test` is a revertable VM for clean-install tests.

  settings  builders: {wintest: {kind: test, os: windows, host: wintest.example, user: shipops-test,
                                 prism: {vm: <VM extId>, recovery_point: <VM recovery point extId>,
                                         user: vault:secret/bots/shipops#WINTEST_PRISM_USER,
                                         password: vault:secret/bots/shipops#WINTEST_PRISM_PASSWORD},
                                 lock_users: [david], timeout_minutes: 30}}
  project   builds: [{name: windows-install, builder: wintest, script: scripts/install-test-windows.ps1}]

A job: (owner logged in on the machine = wait) -> revert to the clean recovery point -> power on -> wait for SSH ->
run ONLY the target's script from the ref as the runner (detached, like a Windows builder job) -> result lines -> revert
again. A revert that fails puts the machine out of service (no job runs on a dirty machine) and asks the owner.
The hypervisor and runner credentials stay with ShipOps; projects never see them.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

SCRIPT_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}\.(ps1|sh)$")


def check(name: str, b: dict) -> list[str]:
    """Pure: problems in a test builder's settings (the shared host/user checks run in buildq)."""
    probs = []
    if b.get("os") not in ("windows", "macos"):
        probs.append(f"builder {name}: os windows or macos")
    pr = b.get("prism") if isinstance(b.get("prism"), dict) else {}
    for k in ("vm", "recovery_point", "user", "password"):
        if not pr.get(k):
            probs.append(f"builder {name}: prism.{k}")
    return probs


def script_kind(b: dict) -> str:
    """The start/poll scripts a test machine uses (buildq's apple / windows)."""
    return "windows" if b.get("os") == "windows" else "apple"


def client(settings, b: dict):
    from . import nutanix
    pr = b["prism"]
    return nutanix.PrismClient(settings.require("hypervisor.endpoint"), settings.secret(pr["user"]),
                               settings.secret(pr["password"]), verify_tls=bool(settings.get("hypervisor.verify_tls", True)),
                               vmm_version=settings.get("hypervisor.vmm_version", "v4.0"))


def revert(c, b: dict) -> None:
    """Revert the VM to its clean recovery point (If-Match from a fresh GET), then power it on."""
    vm = b["prism"]["vm"]
    _, etag = c.get_vm(vm)
    body, _ = c.request("POST", f"/api/vmm/{c.vmm}/ahv/config/vms/{vm}/$actions/revert",
                        {"vmRecoveryPointExtId": b["prism"]["recovery_point"]}, etag=etag)
    c.wait_task(body)
    state, _ = c.get_vm(vm)
    if str(state.get("powerState", "")).upper() != "ON":
        c.power(vm, "power-on")


def wait_ssh(ssh: Callable, name: str, b: dict, timeout_s: int = 600, sleep: Callable = time.sleep) -> bool:
    """True once the runner answers over SSH."""
    waited = 0
    while waited <= timeout_s:
        try:
            if "ready" in ssh(name, b, "echo ready", timeout=20):
                return True
        except Exception:  # noqa: BLE001 - still booting
            pass
        sleep(15)
        waited += 15
    return False


def owner_busy(quser_output: str, users: list[str]) -> str | None:
    """Pure: the lock user with an ACTIVE session in `quser` output (Windows), else None."""
    for line in (quser_output or "").splitlines():
        parts = line.lstrip(">").split()
        if parts and parts[0].lower() in {u.lower() for u in users} and "Active" in line:
            return parts[0]
    return None


def script_of(project_yaml: str | None, target: str) -> str | None:
    """Pure: the target's script path from project.yaml (validated), or None."""
    import yaml
    try:
        raw = yaml.safe_load(project_yaml or "") or {}
    except yaml.YAMLError:
        return None
    for t in (raw.get("builds") if isinstance(raw, dict) else None) or []:
        if isinstance(t, dict) and t.get("name") == target and SCRIPT_RE.match(str(t.get("script") or "")) \
                and ".." not in str(t["script"]).split("/"):
            return str(t["script"])
    return None


def out_of_service(reg, name: str) -> bool:
    """The last builder-out / builder-ok audit for this machine says out."""
    for a in reg.audit_log(None, limit=500):
        if a["action"] in ("builder-out", "builder-ok") and f'"builder": "{name}"' in (a.get("detail") or ""):
            return a["action"] == "builder-out"
    return False


def take_out(reg, name: str, why: str) -> None:
    reg.audit("shipops", "builder-out", None, builder=name, reason=why[:200])
    rid, _ = reg.request_add("shipops", "lab-change", f"Test machine {name} is out of service: {why[:200]}",
                             why="a revert to the clean recovery point failed; no job runs on a dirty machine",
                             change=f"check the VM and its recovery point in Prism, then `shipops builder {name} ok --yes`",
                             for_whom="owner")
    return rid
