"""Per-project SSH keys and an ssh config entry, so `ssh <project>` just works."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


def key_dir() -> Path:
    return Path(os.environ.get("SHIPOPS_KEY_DIR") or Path.home() / ".ssh/shipops")


def config_file() -> Path:
    return Path(os.environ.get("SHIPOPS_SSH_CONFIG") or Path.home() / ".ssh/config.d/shipops")


def ensure_key(project: str) -> tuple[Path, str]:
    """Create (once) an ed25519 key pair for the project. Returns (private key path, public key text)."""
    d = key_dir()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    priv = d / f"{project}_ed25519"
    if not priv.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"shipops-{project}",
                        "-f", str(priv)], check=True)
    return priv, (priv.with_suffix(".pub")).read_text().strip()


def key_exists(project: str) -> bool:
    return (key_dir() / f"{project}_ed25519").exists()


def remove_key(project: str) -> None:
    for suffix in ("", ".pub"):
        p = key_dir() / f"{project}_ed25519{suffix}"
        if p.exists():
            p.unlink()


def write_host_entry(project: str, ip: str, user: str = "dev", own_key: bool = True) -> Path:
    """Add or replace `Host <project>` in ~/.ssh/config.d/shipops (only that file is ever edited)."""
    cfg = config_file()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    text = cfg.read_text() if cfg.exists() else "# managed by shipops: one block per project\n"
    # each project has its own known_hosts, reset here: this is only called for a freshly created VM, and the lab's
    # DHCP pools hand out addresses again, so a new VM on an old IP must not trip over the previous VM's host key
    kh = key_dir() / "known_hosts.d" / project
    kh.parent.mkdir(parents=True, exist_ok=True)
    if kh.exists():
        kh.unlink()
    ident = f"  IdentityFile {key_dir() / (project + '_ed25519')}\n  IdentitiesOnly yes\n" if own_key else ""   # adopted: your usual key
    block = (f"Host {project}\n  HostName {ip}\n  User {user}\n{ident}"
             f"  StrictHostKeyChecking accept-new\n  UserKnownHostsFile {kh}\n")
    pattern = re.compile(rf"^Host {re.escape(project)}\n(?:  .*\n)*", re.M)
    text = pattern.sub(block, text) if pattern.search(text) else text.rstrip("\n") + "\n\n" + block
    cfg.write_text(text)
    os.chmod(cfg, 0o600)
    return cfg


def remove_host_entry(project: str) -> None:
    kh = key_dir() / "known_hosts.d" / project
    if kh.exists():
        kh.unlink()
    cfg = config_file()
    if cfg.exists():
        cfg.write_text(re.sub(rf"^Host {re.escape(project)}\n(?:  .*\n)*\n?", "", cfg.read_text(), flags=re.M))


def main_config_includes_ours() -> bool:
    main = Path.home() / ".ssh/config"
    return main.exists() and re.search(r"^\s*Include\s+.*config\.d/", main.read_text(), re.M) is not None
