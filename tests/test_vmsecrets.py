"""needs.secrets: Vault values on the project VM after the owner's approval."""
import pytest

from shipops import apply, needs, vmsecrets


class S:
    def __init__(self, **kv):
        self.kv = {"needs.secrets.allowed": ["k8s/edge/{project}"], **kv}

    def get(self, k, d=None):
        return self.kv.get(k, d)

    def secret(self, ref):
        return {"vault:k8s/edge/shop#VULTR_API_KEY": "v-1", "vault:k8s/edge/shop#CF": "c'x"}[ref]


def test_validate_paths_names_and_allowlist():
    ok, probs = vmsecrets.validate([{"vault": "k8s/edge/shop", "key": "VULTR_API_KEY"},
                                    {"vault": "k8s/edge/shop/sub", "key": "CF", "as": "CLOUDFLARE"},
                                    {"vault": "k8s/edge/other", "key": "X"},
                                    {"vault": "k8s/../x", "key": "Y"},
                                    {"vault": "k8s/edge/shop", "key": "bad-name"}], ["k8s/edge/{project}"], "shop")
    assert [e["as"] for e in ok] == ["VULTR_API_KEY", "CLOUDFLARE"] and len(probs) == 3
    assert vmsecrets.validate([{"vault": "k8s/edge/shop", "key": "A"}], [], "shop")[0] == []


def test_needs_resolve_makes_one_item():
    items = needs.resolve({"secrets": [{"vault": "k8s/edge/shop", "key": "VULTR_API_KEY"}]}, S(), "shop")
    assert [i.kind for i in items if i.kind == "secrets"] == ["secrets"]
    with pytest.raises(needs.NeedsError):
        needs.resolve({"secrets": [{"vault": "k8s/edge/other", "key": "A"}]}, S(), "shop")


def test_env_body_quotes():
    assert vmsecrets.env_body({"B": "c'x", "A": "1"}).splitlines()[1:] == ["A='1'", "B='c'\\''x'"]


class Reg:
    def __init__(self):
        self.extra, self.audits = {}, []

    def update(self, name, extra):
        self.extra.update(extra)

    def audit(self, *a, **k):
        self.audits.append((a, k))


def test_steps_approve_then_done_then_update_then_remove():
    s, reg, sent = S(), Reg(), []
    items = needs.resolve({"secrets": [{"vault": "k8s/edge/shop", "key": "VULTR_API_KEY"}]}, s, "shop")
    ssh = lambda host, cmd, **k: sent.append((host, cmd)) or ""  # noqa: E731
    st = apply.secrets_steps(s, reg, {"name": "shop", "extra": {}}, [i for i in items if i.kind == "secrets"], ssh)
    assert st[0].how == "approve"
    st[0].run()
    assert "VULTR_API_KEY='v-1'" in sent[0][1] and reg.extra["secrets_given"]["names"] == ["VULTR_API_KEY"]
    assert all("v-1" not in repr(a) for a in reg.audits)
    st = apply.secrets_steps(s, reg, {"name": "shop", "extra": dict(reg.extra)}, [i for i in items if i.kind == "secrets"], ssh)
    assert st[0].how == "done"
    reg.extra["secrets_given"] = {**reg.extra["secrets_given"], "values": "old"}
    st = apply.secrets_steps(s, reg, {"name": "shop", "extra": dict(reg.extra)}, [i for i in items if i.kind == "secrets"], ssh)
    assert st[0].how == "auto"
    st = apply.secrets_steps(s, reg, {"name": "shop", "extra": dict(reg.extra)}, [], ssh)
    st[0].run()
    assert "rm -f" in sent[-1][1] and reg.extra["secrets_given"] == {}


def test_approve_steps_wait_like_downtime():
    ran = []
    steps = [apply.Step("secrets", "x", "approve", lambda: ran.append(1))]
    apply.run(steps, yes=True, allow_downtime=False, out=lambda l: None)
    assert ran == [] and apply.pending_of(steps)[0]["how"] == "approve"
    apply.run(steps, yes=True, allow_downtime=True, out=lambda l: None)
    assert ran == [1]


def test_secrets_paths_use_the_approle():
    from shipops import config
    s = config.Settings(raw={"needs": {"secrets": {"allowed": ["k8s/edge/{project}"]}}})
    assert config.secrets_path("k8s/edge/satmux", s) and config.secrets_path("k8s/edge/satmux/x", s)
    assert not config.secrets_path("k8s/core/satmux", s) and not config.secrets_path("k8s/edge", s)


def test_doctor_vault_secrets_names_the_policy_rule():
    from shipops import doctor

    class R:
        def all(self): return [{"name": "satmux"}]
    s = S(**{"needs.secrets.allowed": ["k8s/edge/{project}"]})
    seen = []
    res = doctor.check_vault_secrets(s, R(), call=lambda p: seen.append(p) or 403)
    assert not res.ok and seen == ["/v1/k8s/data/edge/satmux"] and 'path "k8s/data/edge/*" { capabilities = ["read"] }' in res.fix
    assert doctor.check_vault_secrets(s, R(), call=lambda p: 200).ok


def test_projectspec_upper_keys_and_hex():
    from shipops import projectspec, vault
    sp = projectspec.parse("name: satmux\nruns_on: edge\nsecrets:\n  - {key: VULTR_API_KEY}\n"
                           "  - {key: SATMUX_AUTOMATION_TOKEN, generate: hex32}\n  - {key: db_password, generate: true}\n")
    by = {s.key: s for s in sp.secrets}
    assert by["SATMUX_AUTOMATION_TOKEN"].encoding == "hex" and by["SATMUX_AUTOMATION_TOKEN"].length == 64
    vals = vault.generated_values(sp, ["SATMUX_AUTOMATION_TOKEN", "db_password"])
    assert len(vals["SATMUX_AUTOMATION_TOKEN"]) == 64 and all(c in "0123456789abcdef" for c in vals["SATMUX_AUTOMATION_TOKEN"])
    assert len(vals["db_password"]) == 32
    with pytest.raises(projectspec.SpecError):
        projectspec.parse("name: x\nsecrets: [{key: A_B, generate: base99}]\n")


def test_vault_adopt_records_key_names():
    from shipops import vault
    calls = []

    class KV(vault.KV):
        def _call(self, method, path, body=None):
            calls.append((method, path, body))
            if method == "GET":
                return {"data": {"data": {"VULTR_API_KEY": "x", "CF_API_TOKEN": "y"}}}
            return {}
    kv = KV("https://vault.example", "t")
    assert kv.adopt("secret/k8s/edge/satmux") == {"VULTR_API_KEY", "CF_API_TOKEN"}
    assert calls[-1] == ("POST", "/v1/secret/metadata/k8s/edge/satmux",
                         {"custom_metadata": {"keys": "CF_API_TOKEN,VULTR_API_KEY", "managed_by": "shipops"}})
