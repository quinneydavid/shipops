"""needs.secrets: values from Vault delivered to the project VM, after the owner approves them once.

project.yaml:
  needs:
    secrets:
      - {vault: k8s/edge/satmux, key: VULTR_API_KEY}            # -> VULTR_API_KEY=... in ~/.config/shipops/secrets.env
      - {vault: k8s/edge/satmux, key: CF_API_TOKEN, as: CLOUDFLARE_API_TOKEN}

Only paths under Settings needs.secrets.allowed (prefixes; `{project}` = the project's name) may be named. The set of
references is approved on the dashboard (an `approve` step, like downtime); after that ShipOps re-delivers it when a value
changed in Vault, whenever it re-plans (a merge, a settings change, `shipops apply`). Values are never logged, audited or shown: only names and a short fingerprint.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable

PATH_RE = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)+$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
ENV_FILE = "~/.config/shipops/secrets.env"


def allowed(path: str, prefixes: list[str], project: str) -> bool:
    for p in prefixes or []:
        p = str(p).replace("{project}", project).rstrip("/")
        if p and (path == p or path.startswith(p + "/")):
            return True
    return False


def validate(raw: Any, prefixes: list[str], project: str) -> tuple[list[dict], list[str]]:
    """Pure: the valid entries [{vault, key, as}] and the problems (bad or not-allowed entries are left out)."""
    if raw in (None, []):
        return [], []
    if not isinstance(raw, list):
        return [], ["secrets: a list of {vault: <path>, key: <NAME>, as: <ENV_NAME>}"]
    out, probs, names = [], [], set()
    for e in raw:
        if not isinstance(e, dict) or not e.get("vault") or not e.get("key"):
            probs.append("secrets: each entry needs vault: <path> and key: <NAME>")
            continue
        path, key, as_ = str(e["vault"]).strip("/"), str(e["key"]), str(e.get("as") or e["key"])
        if not PATH_RE.match(path) or ".." in path.split("/"):
            probs.append(f"secret {key}: vault path like k8s/edge/{project}")
            continue
        if not NAME_RE.match(key) or not NAME_RE.match(as_):
            probs.append(f"secret {key}: key and as are variable names (letters, digits, _)")
            continue
        if not allowed(path, prefixes, project):
            probs.append(f"secret {key}: {path} is not a path projects may use (Settings > Needs: secrets.allowed)")
            continue
        if as_ in names:
            probs.append(f"secret {as_}: named twice")
            continue
        names.add(as_)
        out.append({"vault": path, "key": key, "as": as_})
    return out, probs


def refs_id(entries: list[dict]) -> str:
    """Pure: what the owner approved (paths and names, no values)."""
    return hashlib.sha256(repr(sorted((e["vault"], e["key"], e["as"]) for e in entries)).encode()).hexdigest()[:16]


def values_id(values: dict[str, str]) -> str:
    """Pure: a fingerprint of the values, to see a change in Vault without keeping the values."""
    return hashlib.sha256(repr(sorted(values.items())).encode()).hexdigest()[:16]


def read(entries: list[dict], secret: Callable[[str], str]) -> dict[str, str]:
    """{as: value} read from Vault through settings.secret('vault:<path>#<key>')."""
    return {e["as"]: secret(f"vault:{e['vault']}#{e['key']}") for e in entries}


def env_body(values: dict[str, str]) -> str:
    """Pure: the env file; values single-quoted for sh (a quote inside is escaped)."""
    q = lambda v: "'" + str(v).replace("'", "'\\''") + "'"  # noqa: E731
    return "# written by ShipOps from Vault (needs.secrets); do not edit, do not commit\n" + \
        "".join(f"{k}={q(v)}\n" for k, v in sorted(values.items()))


def deliver(ssh: Callable, host: str, values: dict[str, str]) -> None:
    body = env_body(values)
    ssh(host, "umask 077; mkdir -p ~/.config/shipops && cat > ~/.config/shipops/secrets.env.new <<'SHIPOPS_SECRETS'\n" + body +
        "SHIPOPS_SECRETS\nchmod 600 ~/.config/shipops/secrets.env.new && mv ~/.config/shipops/secrets.env.new ~/.config/shipops/secrets.env")


def remove(ssh: Callable, host: str) -> None:
    ssh(host, "rm -f ~/.config/shipops/secrets.env")
