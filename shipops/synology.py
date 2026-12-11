"""Synology DSM storage provider: a project's NAS share and the NFS rule for its storage NIC.

Settings (needs.storage.*):
  provider: synology
  synology:
    url: http://nas.example.internal:5000          # DSM WebAPI base (http or https)
    user: shipops                             # ShipOps' own DSM account (DSM only lets administrators create shares)
    password: vault:...#NAS_PASSWORD          # reference; set by `shipops storage account` or pasted on the Settings page
    nfs: {privilege: rw, root_squash: root, async: true}   # the rule's options (root_squash 'root' = no mapping)
Share = <bulk|fast volume>/<project>, no recycle bin; the NFS rule allows only the project's storage NIC address.
After creation the share root is made root:root 0755 from the VM (clears DSM's default ACL, which also denies listing).
"""
from __future__ import annotations

import json
import secrets as pysecrets
import ssl
import string
import urllib.parse
import urllib.request
from typing import Any


class DSMError(Exception):
    pass


class DSM:
    def __init__(self, url: str, user: str, password: str, verify_tls: bool = False, timeout: int = 120):
        self.base, self.user, self.pw, self.timeout = url.rstrip("/") + "/webapi", user, password, timeout
        self.ctx = ssl.create_default_context()
        if not verify_tls:
            self.ctx.check_hostname, self.ctx.verify_mode = False, ssl.CERT_NONE
        self.sid: str | None = None

    @classmethod
    def from_settings(cls, settings) -> "DSM":
        c = settings.get("needs.storage.synology") or {}
        return cls(c["url"], c["user"], settings.secret(c["password"]), bool(c.get("verify_tls", False)))

    def call(self, api: str, method: str, version: int, path: str = "entry.cgi", **params: Any) -> dict:
        if self.sid:
            params["_sid"] = self.sid
        data = urllib.parse.urlencode({"api": api, "method": method, "version": version, **params}).encode()
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/{path}", data=data), timeout=self.timeout,
                                    context=self.ctx) as r:  # noqa: S310
            return json.load(r)

    def __enter__(self) -> "DSM":
        r = self.call("SYNO.API.Auth", "login", 7, "auth.cgi", account=self.user, passwd=self.pw, session="ShipOps", format="sid")
        if not r.get("success"):
            raise DSMError(f"DSM login failed for {self.user}: {r.get('error')}")
        self.sid = r["data"]["sid"]
        return self

    def __exit__(self, *a) -> None:
        try:
            self.call("SYNO.API.Auth", "logout", 7, "auth.cgi", session="ShipOps")
        except Exception:  # noqa: BLE001
            pass

    # --- shares + NFS -----------------------------------------------------------------------------------------------
    def shares(self) -> set[str]:
        r = self.call("SYNO.Core.Share", "list", 1, additional=json.dumps(["vol_path"]))
        return {x["name"] for x in (r.get("data") or {}).get("shares", [])}

    def create_share(self, name: str, volume: str, desc: str) -> bool:
        """Create the share once; False when it already exists."""
        if name in self.shares():
            return False
        info = {"name": name, "vol_path": volume, "desc": desc[:60], "enable_recycle_bin": False, "hidden": False,
                "enable_share_cow": True, "enable_share_compress": False}
        r = self.call("SYNO.Core.Share", "create", 1, name=name, shareinfo=json.dumps(info))
        if not r.get("success"):
            raise DSMError(f"create share {name}: {r.get('error')}")
        return True

    def nfs_allow(self, share: str, client: str, opts: dict) -> bool:
        """Add an NFS rule for one client address; False when it is already allowed."""
        cur = self.call("SYNO.Core.FileServ.NFS.SharePrivilege", "load", 1, share_name=share)
        rules = (cur.get("data") or {}).get("rule", []) if cur.get("success") else []
        if any(x.get("client") == client for x in rules):
            return False
        rule = {"client": client, "privilege": opts.get("privilege", "rw"), "root_squash": opts.get("root_squash", "root"),
                "async": bool(opts.get("async", True)), "crossmnt": False, "insecure": False,
                "security_flavor": {"kerberos": False, "kerberos_integrity": False, "kerberos_privacy": False, "sys": True}}
        r = self.call("SYNO.Core.FileServ.NFS.SharePrivilege", "save", 1, share_name=share, rule=json.dumps(rules + [rule]))
        if not r.get("success"):
            raise DSMError(f"NFS rule for {client} on {share}: {r.get('error')}")
        return True

    # --- ShipOps' own account (setup, with an administrator's login) ------------------------------------------------
    def create_account(self, name: str) -> str:
        """Create a DSM user for ShipOps in `administrators` (DSM requires it to create shares) with a long random
        password; returns the password (the caller stores it, never prints it)."""
        pw = "".join(pysecrets.choice(string.ascii_letters + string.digits) for _ in range(40)) + "!9a"
        r = self.call("SYNO.Core.User", "create", 1, name=name, password=pw,
                      description="ShipOps: creates project shares and NFS rules (API only)", email="", expired="normal",
                      cannot_chg_passwd="true")
        if not r.get("success"):
            raise DSMError(f"create user {name}: {r.get('error')}")
        g = self.call("SYNO.Core.Group.Member", "add", 1, group="administrators", name=json.dumps([name]))
        if not g.get("success"):
            raise DSMError(f"add {name} to administrators: {g.get('error')}")
        return pw
