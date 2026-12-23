"""Vault KV v2, create-only. ShipOps can see which keys exist and add missing ones; it cannot read or change values.

Policy it is designed for (shipops-writer, as code in the infra repo):
  path "secret/data/k8s/*"     { capabilities = ["create", "patch"] }            # no read, no full update
  path "secret/metadata/k8s/*" { capabilities = ["read", "list", "update"] }     # key names, never values
A new path is written with cas=0 (fails if it exists). Keys are added to an existing ShipOps-managed path with a
merge PATCH of ONLY keys the metadata says are missing, so existing values are never touched. A path ShipOps did
not create (no key list in its metadata) is never written: it is reported for the owner instead.
"""
from __future__ import annotations

import json
import secrets as pysecrets
import urllib.error
import urllib.request
from typing import Any

from . import projectspec


class VaultError(Exception):
    pass


class KV:
    def __init__(self, addr: str, token: str, timeout: int = 15):
        self.addr, self.token, self.timeout = addr.rstrip("/"), token, timeout

    @classmethod
    def approle(cls, addr: str, role_id: str, secret_id: str) -> "KV":
        out = cls(addr, "")._call("POST", "/v1/auth/approle/login", {"role_id": role_id, "secret_id": secret_id})
        return cls(addr, out["auth"]["client_token"])

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        req = urllib.request.Request(f"{self.addr}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Vault-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise VaultError(f"{method} {path} -> {exc.code}") from exc

    @staticmethod
    def _split(path: str) -> tuple[str, str]:
        mount, _, sub = path.partition("/")
        return mount, sub

    def existing_keys(self, path: str) -> set[str] | None:
        """Key names at a KV v2 path from metadata only. set() = path absent; None = exists but not ShipOps-managed."""
        mount, sub = self._split(path)
        meta = self._call("GET", f"/v1/{mount}/metadata/{sub}")
        if not meta:
            return set()
        custom = (meta.get("data") or {}).get("custom_metadata") or {}
        if custom.get("managed_by") != "shipops":
            return None
        return {k for k in (custom.get("keys") or "").split(",") if k}

    def key_names(self, path: str) -> set[str]:
        """The key names at a path from its current version (values are read by Vault but never kept or shown)."""
        mount, sub = self._split(path)
        data = self._call("GET", f"/v1/{mount}/data/{sub}") or {}
        return set(((data.get("data") or {}).get("data") or {}).keys())

    def adopt(self, path: str) -> set[str]:
        """Mark a path written by hand as ShipOps-managed (custom metadata: its key names). Returns the key names."""
        names = self.key_names(path)
        if not names:
            raise VaultError(f"nothing at {path} to adopt")
        mount, sub = self._split(path)
        self._call("POST", f"/v1/{mount}/metadata/{sub}",
                   {"custom_metadata": {"keys": ",".join(sorted(names)), "managed_by": "shipops"}})
        return names

    def add(self, path: str, values: dict[str, str], existing: set[str]) -> None:
        """Create the path, or merge-patch in keys that are not there yet. Never touches existing keys."""
        clash = set(values) & existing
        if clash:
            raise VaultError(f"refusing to overwrite existing keys {sorted(clash)}")
        if not existing:
            self.create(path, values)
            return
        mount, sub = self._split(path)
        req = urllib.request.Request(f"{self.addr}/v1/{mount}/data/{sub}", method="PATCH",
                                     data=json.dumps({"data": values}).encode(),
                                     headers={"X-Vault-Token": self.token,
                                              "Content-Type": "application/merge-patch+json"})
        try:
            urllib.request.urlopen(req, timeout=self.timeout).read()  # noqa: S310
        except urllib.error.HTTPError as exc:
            raise VaultError(f"PATCH {path} -> {exc.code}") from exc
        self._call("POST", f"/v1/{mount}/metadata/{sub}",
                   {"custom_metadata": {"keys": ",".join(sorted(existing | set(values))), "managed_by": "shipops"}})

    def create(self, path: str, values: dict[str, str]) -> None:
        """Create the secret (cas=0: fails if it already exists) and record key names in custom metadata."""
        mount, sub = self._split(path)
        if self._call("POST", f"/v1/{mount}/data/{sub}", {"options": {"cas": 0}, "data": values}) is None:
            raise VaultError(f"could not create {path}")
        self._call("POST", f"/v1/{mount}/metadata/{sub}",
                   {"custom_metadata": {"keys": ",".join(sorted(values)), "managed_by": "shipops"}})


def plan(spec: projectspec.ProjectSpec, existing: set[str] | None) -> dict[str, list[str]]:
    """Pure: which keys exist, which ShipOps will generate, which need the owner. Unit-tested.

    existing=None (path exists but not ShipOps-managed): nothing is written; every key is reported as `unknown`.
    """
    out: dict[str, list[str]] = {"present": [], "generate": [], "owner": [], "unknown": []}
    if existing is None:
        out["unknown"] = [s.key for s in spec.secrets]
        return out
    for s in spec.secrets:
        if s.key in existing:
            out["present"].append(s.key)
        elif s.generate:
            out["generate"].append(s.key)
        else:
            out["owner"].append(s.key)
    return out


def generated_values(spec: projectspec.ProjectSpec, keys: list[str]) -> dict[str, str]:
    by_key = {s.key: s for s in spec.secrets}
    def one(sp):
        if sp.encoding == "hex":
            return pysecrets.token_hex((sp.length + 1) // 2)[: sp.length]
        return pysecrets.token_urlsafe(sp.length)[: sp.length]
    return {k: one(by_key[k]) for k in keys}
