"""A service one project provides to others: validation, keys, delivery, keys file, facts (fakes, no VMs)."""
from shipops import apply, facts, needs, provides as pv
from shipops.registry import Registry


class S:
    def __init__(self, **kv):
        self.kv = {"dns.domain": "example.internal", **kv}

    def get(self, k, d=None):
        return self.kv.get(k, d)


def test_validate_provides_and_items():
    ok, probs = pv.validate([{"service": "android-lab", "port": 8080}])
    assert probs == [] and ok[0]["keys_file"] == "/etc/android-lab/keys"
    assert pv.validate([{"service": "x1", "port": 0}])[1] and pv.validate([{"service": "ab", "port": 1, "keys_file": "../k"}])[1]
    items = needs.resolve({"provides": [{"service": "android-lab", "port": 8080}], "integrations": [{"service": "android-lab"}]})
    assert {i.kind for i in items} == {"provides", "integration"}


def _lab(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("android-lab", ip="192.0.2.28", extra={})
    reg.create("game", ip="192.0.2.40", extra={})
    reg.create("far", ip="198.51.100.7", extra={})
    return reg


def test_provider_then_consumer(tmp_path, monkeypatch):
    reg = _lab(tmp_path)
    sent = []
    ssh = lambda host, cmd, **k: sent.append((host, cmd)) or ""
    from shipops import session
    monkeypatch.setattr(session, "ssh", ssh)
    prov_wanted = needs.resolve({"provides": [{"service": "android-lab", "port": 8080}]})
    st = [s for s in apply.extended_steps(S(), reg, reg.get("android-lab"), prov_wanted, None) if s.name == "provides"][0]
    assert st.how == "auto"
    st.run()
    assert reg.get("android-lab")["extra"]["provides"]["android-lab"]["port"] == 8080
    assert sent[-1][0] == "android-lab" and "/etc/android-lab/keys.new" in sent[-1][1]

    stored = {}
    monkeypatch.setattr("shipops.secretstore.put", lambda s, n, v: stored.setdefault(n, v) and f"vault:x#{n}")
    want = needs.resolve({"integrations": [{"service": "android-lab"}]})
    steps = {s.name: s for s in apply.extended_steps(S(), reg, reg.get("game"), want, None)}
    assert steps["service.network"].how == "done"                    # same /24
    steps["service"].run()
    key = stored["SERVICE_android-lab_game"]
    env = [c for h, c in sent if h == "game"][-1]
    assert "ANDROID_LAB_URL=http://android-lab.example.internal:8080" in env and f"ANDROID_LAB_KEY={key}" in env
    keys = [c for h, c in sent if h == "android-lab"][-1]
    assert f"game sha256:{pv.key_hash(key)}" in keys and key not in keys        # the provider never gets the plain key
    rec = reg.get("game")["extra"]["services"]["android-lab"]
    assert key not in str(rec)
    again = {s.name: s for s in apply.extended_steps(S(), reg, reg.get("game"), want, None)}
    assert again["service"].how == "done"
    f = facts.build(S(), reg.get("game"), None)
    assert any(s["url"] == "http://android-lab.example.internal:8080" and "android-lab.env" in s["note"] for s in f["services"])
    far = {s.name: s for s in apply.extended_steps(S(), reg, reg.get("far"), want, None)}
    assert far["service.network"].how == "request" and "firewall" in far["service.network"].what
