"""Settings: everything lab-specific lives in shipops.yaml, never in code.

Secrets are references, resolved at use time:
  env:NAME                     environment variable
  file:/path/to/file           first line of a file
  vault:secret/path#KEY        Vault KV v2 (VAULT_ADDR + token from settings.vault.token_file or VAULT_TOKEN)
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATHS = [
    os.environ.get("SHIPOPS_CONFIG", ""),
    str(Path.home() / ".config/shipops/shipops.yaml"),
    "/etc/shipops/shipops.yaml",
]

SIZES_DEFAULT = {
    "xs": {"vcpu": 1, "memory_gib": 4, "disk_gib": 40, "burst": "s"},   # mostly idle projects: bursts to s while an agent works
    "s": {"vcpu": 4, "memory_gib": 8, "disk_gib": 40},
    "m": {"vcpu": 8, "memory_gib": 16, "disk_gib": 80},
    "l": {"vcpu": 16, "memory_gib": 32, "disk_gib": 120},
}


class ConfigError(Exception):
    pass


@dataclass
class Settings:
    raw: dict[str, Any]
    path: str = ""
    _secret_cache: dict[str, str] = field(default_factory=dict, repr=False)

    # --- generic access -------------------------------------------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return default if node is None else node      # None (e.g. cleared on the Settings page) = not set

    def require(self, dotted: str) -> Any:
        value = self.get(dotted)
        if value in (None, "", [], {}):
            raise ConfigError(f"missing setting: {dotted} (in {self.path or 'shipops.yaml'})")
        return value

    # --- typed helpers --------------------------------------------------------------------------------------
    def sizes(self) -> dict[str, dict[str, int]]:
        return {**SIZES_DEFAULT, **(self.get("hypervisor.sizes") or {})}

    def clusters(self) -> dict[str, dict[str, Any]]:
        clusters = self.require("hypervisor.clusters")
        if not isinstance(clusters, dict):
            raise ConfigError("hypervisor.clusters must be a map of name -> {ext_id, subnet_ext_id, ...}")
        return clusters

    def secret(self, ref: str) -> str:
        if ref in self._secret_cache:
            return self._secret_cache[ref]
        value = resolve_secret(ref, self)
        self._secret_cache[ref] = value
        return value


def deep_merge(base: dict, over: dict) -> dict:
    """Pure: `over` on top of `base`, maps merged key by key."""
    out = dict(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def apply_overlay(raw: dict, over: dict) -> dict:
    """Pure: merge an overlay; sections named in its `_replace` list (dotted paths) replace the base as a whole."""
    out = deep_merge(raw, {k: v for k, v in over.items() if k != "_replace"})
    for path in over.get("_replace") or []:
        *parents, leaf = str(path).split(".")
        node, src = out, over
        for p in parents:
            node = node.setdefault(p, {}) if isinstance(node.get(p), dict) else node.setdefault(p, {})
            src = (src or {}).get(p) if isinstance(src, dict) else None
        if isinstance(src, dict) and leaf in src:
            node[leaf] = src[leaf]
    return out


def overlay_dir(path: str | Path) -> Path:
    """Settings ShipOps writes itself (setup results: references, ids, dates; never values) live next to the main
    file in shipops.d/*.yaml, merged on top in name order. The owner's file is never rewritten."""
    return Path(path).parent / "shipops.d"


def load(path: str | None = None) -> Settings:
    candidates = [path] if path else [p for p in DEFAULT_PATHS if p]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            with open(candidate, encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
            if not isinstance(raw, dict):
                raise ConfigError(f"{candidate}: top level must be a mapping")
            d = overlay_dir(candidate)
            for f in sorted(d.glob("*.yaml")) if d.is_dir() else []:
                over = yaml.safe_load(f.read_text()) or {}
                if not isinstance(over, dict):
                    raise ConfigError(f"{f}: top level must be a mapping")
                raw = apply_overlay(raw, over)
            return Settings(raw=raw, path=candidate)
    raise ConfigError("no shipops.yaml found (set SHIPOPS_CONFIG or create ~/.config/shipops/shipops.yaml)")


def stamp() -> tuple:
    """Changes when a file that `load()` reads is written, added or removed. Take it before the read."""
    out = []
    for main in (Path(p) for p in DEFAULT_PATHS if p):
        d = overlay_dir(main)
        for f in [main, *(sorted(d.glob("*.yaml")) if d.is_dir() else [])]:
            try:
                st = f.stat()
            except OSError:
                continue
            out.append((str(f), st.st_ino, st.st_mtime_ns, st.st_size))
    return tuple(out)


def write_overlay(settings: Settings, name: str, data: dict) -> Path:
    """Merge `data` into shipops.d/<name>.yaml (created 0600). For setup results only: references, never values."""
    d = overlay_dir(settings.path)
    d.mkdir(mode=0o700, exist_ok=True)
    f = d / f"{name}.yaml"
    cur = (yaml.safe_load(f.read_text()) or {}) if f.exists() else {}
    f.write_text("# written by ShipOps (setup results: references and ids, never secret values)\n"
                 + yaml.safe_dump(deep_merge(cur, data), sort_keys=False))
    f.chmod(0o600)
    settings.raw = deep_merge(settings.raw, data)
    return f


def resolve_secret(ref: str, settings: Settings | None = None) -> str:
    if not isinstance(ref, str) or ":" not in ref:
        raise ConfigError("secret must be a reference like env:NAME, file:/path or vault:path#KEY, never a value")
    kind, _, rest = ref.partition(":")
    if kind == "env":
        value = os.environ.get(rest, "")
        if not value:
            raise ConfigError(f"environment variable {rest} is not set")
        return value
    if kind == "file":
        with open(os.path.expanduser(rest), encoding="utf-8") as fh:
            return fh.readline().strip()
    if kind == "vault":
        return _vault_read(rest, settings)
    raise ConfigError(f"unknown secret reference type: {kind}")


_approle_tokens: dict[str, str] = {}


def own_vault_paths(settings: Settings | None) -> tuple[str, ...]:
    """ShipOps' own config secrets (secrets.store when it is a vault: ref, plus vault.own_paths): read with its own
    AppRole, never with a bot's token."""
    if not settings:
        return ()
    paths = list(settings.get("vault.own_paths") or [])
    store = settings.get("secrets.store") or ""
    if isinstance(store, str) and store.startswith("vault:"):
        paths.append(store.removeprefix("vault:").split("#")[0])
    return tuple(paths)


def secrets_path(path: str, settings: Settings | None) -> bool:
    """A path under Settings needs.secrets.allowed ({project} = any one segment): ShipOps reads it with its own
    AppRole to copy it to a project VM (needs.secrets), after the owner approved that."""
    import re as _re
    for p in (settings.get("needs.secrets.allowed") if settings else None) or []:
        pat = _re.escape(str(p).rstrip("/")).replace(_re.escape("{project}"), "[^/]+")
        if _re.fullmatch(pat + "(/.*)?", path):
            return True
    return False


def _own_approle_token(path: str, addr: str, settings: Settings | None) -> str | None:
    """For ShipOps' own paths, log in with the shipops AppRole (vault.shipops_role_id / _secret_id refs); the
    token is cached for this process. Other paths keep vault.token_file."""
    if not settings or not settings.get("vault.shipops_role_id") or \
            (path not in own_vault_paths(settings) and not secrets_path(path, settings)):
        return None
    if addr not in _approle_tokens:
        from .vault import KV
        kv = KV.approle(addr, resolve_secret(settings.get("vault.shipops_role_id"), settings),
                        resolve_secret(settings.get("vault.shipops_secret_id"), settings))
        _approle_tokens[addr] = kv.token
    return _approle_tokens[addr]


def _vault_read(spec: str, settings: Settings | None) -> str:
    path, _, key = spec.partition("#")
    if not key:
        raise ConfigError(f"vault reference needs #KEY: {spec}")
    addr = (settings.get("vault.addr") if settings else None) or os.environ.get("VAULT_ADDR")
    if not addr:
        raise ConfigError("vault.addr (or VAULT_ADDR) is not set")
    token = os.environ.get("VAULT_TOKEN", "")
    own = _own_approle_token(path, addr, settings)
    if own:
        token = own
    token_file = settings.get("vault.token_file") if settings else None
    if not token and token_file:
        with open(os.path.expanduser(token_file), encoding="utf-8") as fh:
            token = fh.read().strip()
    if not token:
        raise ConfigError("no Vault token (vault.token_file or VAULT_TOKEN)")
    mount, _, sub = path.partition("/")
    url = f"{addr.rstrip('/')}/v1/{mount}/data/{sub}"
    req = urllib.request.Request(url, headers={"X-Vault-Token": token})
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 (addr comes from settings)
        data = json.load(resp)
    try:
        return data["data"]["data"][key]
    except KeyError as exc:
        raise ConfigError(f"key {key} not found at vault path {path}") from exc
