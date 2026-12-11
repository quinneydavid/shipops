"""DNS names for project VMs: <project>.<domain> -> its address.

Two providers (settings `dns.provider`):
  firewalla-api  The router names the device after the project through the Firewalla MSP API
                 (PATCH /v2/boxes/<box>/devices/<id> {"name"}); the box then answers <name>.<domain> and the reverse
                 lookup itself. Settings: dns {provider: firewalla-api, domain: lan,
                 firewalla: {api_domain: <you>.firewalla.net, box: <box gid>, token: <secret ref>}}.
                 Devices are matched by the VM's address; a retired project's device becomes <name>-retired.
  dnsmasq-ssh    ShipOps writes host-records on the DNS server over SSH: dns {provider: dnsmasq-ssh,
                 host: user@dns-server, domain: lan}; server side deploy/dns/shipops-dns.sh (forced command).
"""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request
from typing import Callable

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def records(reg, domain: str) -> list[str]:
    """Pure-ish: one host-record per project with a VM address (adopted VMs too), sorted."""
    out = []
    for p in reg.all():
        ip, name = p.get("ip"), p.get("name", "")
        if ip and p.get("state") != "retired" and NAME_RE.match(name) and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip):
            out.append(f"host-record={name}.{domain},{ip}")
    return sorted(set(out))


FW_NAME_MAX = 32          # the MSP API's limit for a device name
IP_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


def firewalla_plan(projects: list[dict], devices: list[dict]) -> list[tuple[str, str, str]]:
    """Pure: renames that make the router's device names match the projects -> [(device id, old name, new name)].
    A live project's device is found by its address (an online device wins over stale offline entries with the same
    address) and renamed only while its name is blank or the router's default (the NIC maker): a name someone chose
    stays. A retired project's device is renamed <name>-retired only while it still carries the project's name."""
    by_ip: dict[str, dict] = {}
    for d in devices:
        ip = d.get("ip")
        if ip and (ip not in by_ip or (d.get("online") and not by_ip[ip].get("online"))):
            by_ip[ip] = d
    out = []
    for p in projects:
        name, ip = p.get("name", ""), p.get("ip")
        if not (ip and IP_RE.match(ip) and NAME_RE.match(name)) or ip not in by_ip:
            continue
        dev = by_ip[ip]
        old = dev.get("name") or ""
        want = f"{name}-retired"[:FW_NAME_MAX] if p.get("state") == "retired" else name[:FW_NAME_MAX]
        if p.get("state") == "retired" and old != name:
            continue
        # Never overwrite a name someone chose (adopted VMs keep theirs, e.g. a work VM's existing <name>.lan):
        # only a blank name or the router's default (the NIC maker, e.g. "Nutanix") is replaced.
        if p.get("state") != "retired" and old and old.lower() != (dev.get("macVendor") or "").lower():
            continue
        if old != want:
            out.append((dev["id"], old, want))
    return out


def _firewalla(settings, projects: list[dict], http: Callable | None = None) -> str:
    cfg = (settings.get("dns") or {}).get("firewalla") or {}
    api, box, ref = cfg.get("api_domain"), cfg.get("box"), cfg.get("token")
    if not (api and box and ref):
        return "dns: firewalla-api needs dns.firewalla.api_domain, .box and .token"
    token = settings.secret(ref)

    def call(method: str, path: str, body: dict | None = None):
        if http:
            return http(method, path, body)
        req = urllib.request.Request(f"https://{api}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Token {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    devices = call("GET", f"/v2/devices?box={box}")
    devices = devices if isinstance(devices, list) else devices.get("results", [])
    plan = firewalla_plan(projects, devices)
    for dev_id, old, new in plan:              # one write at a time: the box applies MSP writes asynchronously
        call("PATCH", f"/v2/boxes/{box}/devices/{dev_id}", {"name": new})
    if not plan:
        return "unchanged"
    return "renamed " + ", ".join(f"{old or '?'} -> {new}" for _, old, new in plan)


def sync(settings, reg, run: Callable = subprocess.run, http: Callable | None = None) -> str:
    cfg = settings.get("dns") or {}
    if cfg.get("provider") == "firewalla-api":
        return _firewalla(settings, list(reg.all()), http)
    if cfg.get("provider") != "dnsmasq-ssh" or not cfg.get("host"):
        return "dns: not set up (dns.provider: firewalla-api or dnsmasq-ssh)"
    body = "\n".join(records(reg, cfg.get("domain", "lan"))) + "\n"
    r = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", cfg["host"], "sync"], input=body,
            capture_output=True, text=True, timeout=120)
    return (r.stdout or r.stderr or "").strip().splitlines()[-1] if (r.stdout or r.stderr) else f"exit {r.returncode}"
