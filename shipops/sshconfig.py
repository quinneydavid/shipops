"""The owner's way onto a project VM from their own laptop: a downloadable ssh config block (dashboard, project page).

  Host <project>
    HostName <project>.<dns.domain>      (or the VM's address when there is no DNS name)
    User dev                             (the VM user; your laptop's username is refused)
    HostKeyAlias shipops-<project>
    UserKnownHostsFile ~/.ssh/known_hosts.d/shipops
  + the VM's host key line(s) for that file, so the first connection is verified instead of trust-on-first-use.

Your own public key must be on the VM: `access.owner_ssh_keys` in settings puts it there when the VM is created.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

KEY_RE = re.compile(r"^(ssh-ed25519|ecdsa-sha2-nistp\d+|ssh-rsa) [A-Za-z0-9+/=]+$")


def host_keys(project: str, ip: str | None, known_hosts: Path | None = None, run=subprocess.run) -> list[str]:
    """The VM's host public keys as ShipOps knows them (its own known_hosts for the project, the file `keys.py` keeps),
    falling back to ssh-keyscan of the address. Returns '<type> <base64>' strings."""
    from . import keys
    own = known_hosts or keys.key_dir() / "known_hosts.d" / project      # one file per project: every line is this VM
    out: list[str] = []
    for f, all_lines in ((own, True), (Path.home() / ".ssh/known_hosts", False)):
        try:
            for line in Path(f).read_text().splitlines():
                parts = line.split()
                if len(parts) >= 3 and (all_lines or project in parts[0].split(",") or (ip and ip in parts[0].split(","))):
                    k = f"{parts[1]} {parts[2]}"
                    if KEY_RE.match(k) and k not in out:
                        out.append(k)
        except OSError:
            continue
    if not out and ip:
        try:
            r = run(["ssh-keyscan", "-T", "5", "-t", "ed25519", ip], capture_output=True, text=True, timeout=15)
            for line in r.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 3 and KEY_RE.match(f"{parts[1]} {parts[2]}"):
                    out.append(f"{parts[1]} {parts[2]}")
        except Exception:  # noqa: BLE001
            pass
    return out


def snippet(project: str, row: dict, settings, keys_: list[str]) -> str:
    """Pure: the text the owner downloads."""
    x = row.get("extra") or {}
    domain = settings.get("dns.domain") if settings else None
    host = f"{project}.{domain}" if domain else row.get("ip")
    user = x.get("ssh_user") or "dev"
    alias = f"shipops-{project}"
    L = [f"# ShipOps: {project}. Add the block below to ~/.ssh/config, then the key line(s) to ~/.ssh/known_hosts.d/shipops",
         "#   mkdir -p ~/.ssh/known_hosts.d   (first time only)",
         f"Host {project}",
         f"  HostName {host}",
         f"  User {user}",
         f"  HostKeyAlias {alias}",
         "  UserKnownHostsFile ~/.ssh/known_hosts.d/shipops",
         "  StrictHostKeyChecking yes",
         ""]
    if keys_:
        L += ["# ~/.ssh/known_hosts.d/shipops:"] + [f"{alias} {k}" for k in keys_]
    else:
        L += ["# The VM's host key is not known to ShipOps yet: connect once with StrictHostKeyChecking accept-new instead."]
    L += ["", f"# Then: ssh {project}   (lands in the project's tmux session)",
          "# Your public key must be on the VM (settings access.owner_ssh_keys, added when the VM is created)."]
    return "\n".join(L) + "\n"
