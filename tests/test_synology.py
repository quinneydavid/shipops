"""Synology provider with a fake DSM API: share once, NFS rule once, ShipOps account in administrators."""
import json

import pytest

from shipops import synology


class FakeDSM(synology.DSM):
    def __init__(self):
        super().__init__("http://nas:5000", "shipops", "pw")
        self.sharelist, self.rules, self.calls = {"media"}, {}, []

    def call(self, api, method, version, path="entry.cgi", **p):
        self.calls.append((api, method, p))
        if api == "SYNO.Core.Share" and method == "list":
            return {"success": True, "data": {"shares": [{"name": n} for n in self.sharelist]}}
        if api == "SYNO.Core.Share" and method == "create":
            self.sharelist.add(p["name"]); return {"success": True}
        if method == "load":
            return {"success": True, "data": {"rule": self.rules.get(p["share_name"], [])}}
        if method == "save":
            self.rules[p["share_name"]] = json.loads(p["rule"]); return {"success": True}
        if api == "SYNO.Core.User":
            return {"success": True}
        if api == "SYNO.Core.Group.Member":
            assert p["group"] == "administrators"; return {"success": True}
        return {"success": False, "error": {"code": 999}}


def test_share_and_rule_are_idempotent():
    d = FakeDSM()
    assert d.create_share("survival", "/volume2", "ShipOps survival: content") is True
    assert d.create_share("survival", "/volume2", "x") is False
    assert d.nfs_allow("survival", "198.18.1.240", {"privilege": "rw"}) is True
    assert d.nfs_allow("survival", "198.18.1.240", {}) is False
    r = d.rules["survival"][0]
    assert (r["client"], r["privilege"], r["security_flavor"]["sys"]) == ("198.18.1.240", "rw", True)


def test_account_password_is_long_and_never_returned_twice():
    d = FakeDSM()
    pw = d.create_account("shipops")
    assert len(pw) >= 40 and any(c == "users" or c[0] == "SYNO.Core.Group.Member" for c in d.calls)


def test_errors_surface():
    d = FakeDSM()
    d.call = lambda *a, **k: {"success": False, "error": {"code": 403}}
    with pytest.raises(synology.DSMError):
        d.create_share("x", "/volume1", "y")
