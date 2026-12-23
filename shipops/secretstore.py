"""Where ShipOps keeps its OWN credentials (its GitHub App key, personal-account tokens): set in settings.

  secrets.store: vault:<mount>/<path>     KV v2 path; written with secrets.writer (an AppRole allowed to write there)
  secrets.store: file:~/.config/shipops/secrets    one 0600 file per key in a 0700 folder (no Vault)
  secrets.writer.role_id / secret_id      references (file:/env:) to the writing AppRole; vault.addr is the server

put() stores a value and returns the reference to put in settings (vault:<path>#KEY or file:<dir>/<KEY>). Values are
never printed or logged. Re-putting a key replaces it (rotation).
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from . import config, vault


def _key(name: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", name.upper())


def preflight(settings: config.Settings) -> None:
    """Prove the store takes a write BEFORE anything unrepeatable happens (a GitHub manifest code works once)."""
    put(settings, "SHIPOPS_STORE_CHECK", str(int(__import__("time").time())))


def rescue(settings: config.Settings, name: str, value: str) -> str:
    """Last resort when the store fails after a one-time exchange: a 0600 file next to the settings, never lost."""
    d = Path(settings.path).parent / "rescued-secrets"
    d.mkdir(mode=0o700, exist_ok=True)
    f = d / _key(name)
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(value)
    return f"file:{f}"


def ref(settings: config.Settings, name: str) -> str:
    """The reference put(name) returns (vault:<path>#KEY or file:<dir>/<KEY>), without writing anything."""
    store = settings.get("secrets.store")
    if not store or ":" not in store:
        raise config.ConfigError("secrets.store is not set (vault:<mount>/<path> or file:<folder>)")
    kind, _, where = store.partition(":")
    if kind == "file":
        return f"file:{Path(os.path.expanduser(where)) / _key(name)}"
    if kind == "vault":
        return f"vault:{where}#{_key(name)}"
    raise config.ConfigError(f"secrets.store: unknown kind {kind} (vault or file)")


def put(settings: config.Settings, name: str, value: str) -> str:
    store = settings.get("secrets.store")
    if not store or ":" not in store:
        raise config.ConfigError("secrets.store is not set (vault:<mount>/<path> or file:<folder>)")
    kind, _, where = store.partition(":")
    key = _key(name)
    if kind == "file":
        d = Path(os.path.expanduser(where))
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        f = d / key
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(value)
        return f"file:{f}"
    if kind == "vault":
        addr = settings.require("vault.addr")
        kv = vault.KV.approle(addr, settings.secret(settings.require("secrets.writer.role_id")),
                              settings.secret(settings.require("secrets.writer.secret_id")))
        mount, _, sub = where.partition("/")
        url = f"{addr.rstrip('/')}/v1/{mount}/data/{sub}"

        def call(method, body=None, ctype="application/json"):
            req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"X-Vault-Token": kv.token, "Content-Type": ctype})
            with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
                raw = r.read()
                return json.loads(raw) if raw else {}
        try:                                                  # 1. merge-patch (needs the "patch" capability)
            call("PATCH", {"data": {key: value}}, "application/merge-patch+json")
            return f"vault:{where}#{key}"
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 404, 405):
                raise vault.VaultError(f"PATCH {where} -> {exc.code}") from exc
        try:                                                  # 2. read, merge, write with check-and-set (like `vault kv patch`)
            cur = call("GET")
            data, ver = (cur.get("data") or {}).get("data") or {}, ((cur.get("data") or {}).get("metadata") or {}).get("version", 0)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise vault.VaultError(f"GET {where} -> {exc.code} (the writer needs read+update, or patch)") from exc
            data, ver = {}, 0
        try:
            call("POST", {"options": {"cas": ver}, "data": {**data, key: value}})
        except urllib.error.HTTPError as exc:
            raise vault.VaultError(f"POST {where} -> {exc.code}") from exc
        return f"vault:{where}#{key}"
    raise config.ConfigError(f"secrets.store: unknown kind {kind} (vault or file)")
