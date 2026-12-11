"""A service one project provides to the others (e.g. android-lab's emulator API), declared in project.yaml.

  provider   needs.provides: [{service: android-lab, port: 8080, keys_file: /etc/android-lab/keys,
                               description: "Android emulators on demand"}]
  consumer   needs.integrations: [{service: android-lab}]

For each consumer ShipOps (after the merge, step `service`):
  1. makes a random API key, keeps it in ShipOps' secret store (secrets.store: Vault or files) and writes it to the
     consumer's VM as ~/.config/shipops/<service>.env (0600): <SERVICE>_URL and <SERVICE>_KEY;
  2. lists the service in the consumer's facts ("Shared services you may use");
  3. writes the provider's keys file (keys_file, default /etc/<service>/keys): one line per consumer,
     `<project> sha256:<hex>`; the provider never sees a plain key and reloads the file when it changes;
  4. opens the network path: VMs on the same /24 reach each other directly; otherwise a firewall request.
The address is <provider>.<dns.domain> when DNS names are on, else the provider VM's address.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
from typing import Any, Callable

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._/-]{1,200}$")


def env_prefix(service: str) -> str:
    return re.sub(r"[^A-Z0-9]", "_", service.upper())


def default_keys_file(service: str) -> str:
    return f"/etc/{service}/keys"


def new_key() -> str:
    return "svk_" + secrets.token_urlsafe(32)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def validate(raw: Any) -> tuple[list[dict], list[str]]:
    """Pure: needs.provides -> ([{service, port, keys_file, description}], problems)."""
    out, problems = [], []
    for p in raw or []:
        if not isinstance(p, dict) or not NAME_RE.match(str(p.get("service", ""))):
            problems.append("provides: each entry needs service: <lowercase name>")
            continue
        svc = p["service"]
        try:
            port = int(p.get("port"))
            if not 1 <= port <= 65535:
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"provides {svc}: port 1-65535")
            continue
        kf = str(p.get("keys_file") or default_keys_file(svc))
        if not PATH_RE.match(kf) or ".." in kf:
            problems.append(f"provides {svc}: keys_file must be an absolute path")
            continue
        out.append({"service": svc, "port": port, "keys_file": kf, "description": str(p.get("description") or "")[:200]})
    return out, problems


def providers(reg) -> dict[str, dict]:
    """service -> {project, port, keys_file, description, ip} from what provider projects recorded on apply."""
    found = {}
    for row in reg.all():
        for svc, rec in ((row.get("extra") or {}).get("provides") or {}).items():
            found[svc] = {**rec, "project": row["name"], "ip": row.get("ip")}
    return found


def address(settings, prov: dict) -> str | None:
    domain = settings.get("dns.domain")
    host = f"{prov['project']}.{domain}" if domain and prov.get("ip") else prov.get("ip")
    return f"http://{host}:{prov['port']}" if host else None


def keys_lines(reg, service: str) -> list[str]:
    """Pure-ish: the provider's keys file, from the hashes recorded on each consumer (sorted, stable)."""
    rows = []
    for row in reg.all():
        rec = ((row.get("extra") or {}).get("services") or {}).get(service)
        if rec and rec.get("hash"):
            rows.append(f"{row['name']} sha256:{rec['hash']}")
    return sorted(rows)


def write_keys_file(ssh: Callable, provider: str, keys_file: str, lines: list[str]) -> None:
    d = keys_file.rsplit("/", 1)[0] or "/"
    body = "".join(f"{l}\n" for l in lines)
    ssh(provider, f"sudo install -d -m 755 '{d}' && sudo tee '{keys_file}.new' >/dev/null <<'SHIPOPS_KEYS'\n{body}SHIPOPS_KEYS\n"
                  f"sudo chmod 644 '{keys_file}.new' && sudo mv '{keys_file}.new' '{keys_file}'")


def env_body(service: str, url: str, key: str) -> str:
    p = env_prefix(service)
    return f"{p}_URL={url}\n{p}_KEY={key}\n"


def same_subnet(a: str | None, b: str | None) -> bool:
    try:
        return bool(a and b) and ipaddress.ip_network(f"{a}/24", strict=False) == ipaddress.ip_network(f"{b}/24", strict=False)
    except ValueError:
        return False


def give(settings, reg, consumer: dict, prov: dict, ssh: Callable, put: Callable) -> dict[str, Any]:
    """Make the consumer's key, deliver it, record the hash, rewrite the provider's keys file. Re-run = a new key."""
    name, svc = consumer["name"], prov["service"]
    url = address(settings, prov)
    if not url:
        raise ValueError(f"{prov['project']} has no address yet")
    key = new_key()
    ref = put(settings, f"SERVICE_{svc}_{name}", key)
    ssh(name, f"umask 077; mkdir -p ~/.config/shipops && cat > ~/.config/shipops/{svc}.env <<'SHIPOPS_ENV'\n"
              + env_body(svc, url, key) + "SHIPOPS_ENV")
    rec = {"provider": prov["project"], "url": url, "hash": key_hash(key), "ref": ref,
           "env_file": f"~/.config/shipops/{svc}.env", "env": [f"{env_prefix(svc)}_URL", f"{env_prefix(svc)}_KEY"]}
    services = {**((reg.get(name) or {}).get("extra") or {}).get("services", {}), svc: rec}
    reg.update(name, extra={"services": services})
    write_keys_file(ssh, prov["project"], prov["keys_file"], keys_lines(reg, svc))
    reg.audit("apply", "service-key", name, service=svc, provider=prov["project"])
    return rec
