"""HYCU (Nutanix VM backups): read a VM's policy and assign one. Settings: backup.hycu {url, api_key, verify_tls,
policy, exclude_policy}. ShipOps uses its OWN API key (created in HYCU for ShipOps, stored in secrets.store), never
another tool's. Assigning to the exclude policy is a normal assign, not an unassign (which would leave the VM
unprotected). Policy and VM are found by name. API: POST /rest/v1.0/policies/{policy-uuid}/assign {vmUuidList}."""
from __future__ import annotations

import json
import ssl
import urllib.request
from typing import Any


class Hycu:
    def __init__(self, url: str, api_key: str, verify_tls: bool = False, timeout: int = 30):
        self.url, self.key, self.timeout = url.rstrip("/") + "/rest/v1.0", api_key, timeout
        self.ctx = ssl.create_default_context()
        if not verify_tls:                                  # the appliance ships a self-signed certificate
            self.ctx.check_hostname, self.ctx.verify_mode = False, ssl.CERT_NONE

    @classmethod
    def from_settings(cls, settings) -> "Hycu":
        return cls(settings.require("backup.hycu.url"), settings.secret(settings.require("backup.hycu.api_key")),
                   bool(settings.get("backup.hycu.verify_tls", False)))

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        req = urllib.request.Request(self.url + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                                              "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx) as r:  # noqa: S310
            raw = r.read()
            return json.loads(raw) if raw else {}

    def _items(self, path: str) -> list[dict]:
        out = self._call("GET", path)
        return out if isinstance(out, list) else (out.get("entities") or out.get("items") or [])

    def policy_uuid(self, name: str) -> str | None:
        return next((p.get("uuid") for p in self._items("/policies?pageSize=200") if p.get("name") == name), None)

    def vm(self, name: str) -> dict | None:
        """The live (not deleted) VM record with this name: {uuid, policy, status}."""
        for v in self._items("/vms?pageSize=500"):
            if v.get("vmName") == name and "DELETED" not in str(v.get("status", "")).upper():
                return {"uuid": v.get("uuid"), "policy": v.get("protectionGroupName"), "status": v.get("status")}
        return None

    def assign(self, policy_name: str, vm_uuid: str) -> None:
        pid = self.policy_uuid(policy_name)
        if not pid:
            raise ValueError(f"HYCU has no policy named {policy_name}")
        self._call("POST", f"/policies/{pid}/assign", {"vmUuidList": [vm_uuid]})
