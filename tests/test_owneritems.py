"""Owner items: only four kinds, exact actions, deduped (docs/plans/owner-list.md part 1)."""
import json

import pytest

from shipops import config, gate, owneritems
from shipops.registry import Registry

S = config.Settings(raw={"git": {"org": "example-org"}})


def file(reg, **kw):
    body = {"kind": "word", "ask": "Approve the release of 1.2.3", "action": "release 1.2.3", **kw}
    return gate.handle("acme", "owner", S, reg, stdin_text=json.dumps(body))


def test_owner_items(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", extra={})
    a = file(reg, blocks="acme 1.2.3 live")
    assert a["ok"] and not a["reused"]
    r = reg.request_get(a["id"])
    assert r["for_whom"] == "owner" and r["state"] == "waiting-owner" and r["change"] == "release 1.2.3"
    b = file(reg, blocks="sdk-forge CI")
    assert b["reused"] and b["id"] == a["id"] and "sdk-forge CI" in reg.request_get(a["id"])["why"]
    assert not file(reg, kind="chore", action="x")["ok"]                               # not one of the four
    assert not file(reg, action="please merge it")["ok"]                               # not a gate word
    assert not file(reg, kind="third-party", ask="Colleague review of #36", action="https://example.test/pr/36")["ok"]
    assert file(reg, kind="third-party", ask="Colleague review of #36", action="https://example.test/pr/36",
                check="review:example-org/acme#36")["ok"]
    assert not file(reg, kind="decision", ask="Resize the VM to 8 vCPU", action="yes or no")["ok"]   # needs covers it


def test_validate_pure():
    with pytest.raises(owneritems.OwnerItemError, match="kind"):
        owneritems.validate({"kind": "", "ask": "hello there", "action": "x"})
