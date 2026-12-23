"""The launcher, phase 1 part 1: pools, sources, VM records, status."""
from shipops import launcher, registry

POOLS = {"macos": {"provider": "tart", "hosts": [{"host": "mac1.example", "user": "launcher", "max_vms": 2}],
                   "template": "ghcr.io/cirruslabs/macos-sequoia-xcode:16", "warm": 1},
         "windows": {"provider": "nutanix", "platform": "windows", "template": {"vm": "tmpl-1"}, "slots": 2,
                     "subnet": "sub-1", "ips": ["192.0.2.240"], "login": {"user": "vault:a#U", "password": "vault:a#P"}},
         "linux": {"provider": "arc", "scale_set": "lab"}}
SOURCES = {"personal": {"type": "github", "org": "my-org", "app": {"id": "vault:a#ID", "installation": "1", "key": "vault:a#KEY"},
                        "labels": ["lab-macos"], "pools": ["macos"], "max_parallel": 2},
           "builds": {"type": "shipops"}}


def test_valid_settings():
    assert launcher.check_pools(POOLS) == [] and launcher.check_sources(SOURCES, POOLS) == []


def test_problems_named():
    bad = launcher.check_pools({"macos": {"provider": "tart", "hosts": [{"host": "m", "user": "u", "max_vms": 3}]},
                                "w": {"provider": "nutanix"}, "X": {"provider": "tart"}})
    assert any("max_vms 1-2" in p for p in bad) and any("template" in p for p in bad)
    assert any("slots" in p for p in bad) and any("pool X" in p for p in bad)
    bs = launcher.check_sources({"s": {"type": "github", "org": "o", "labels": [], "app": {"id": "1"}, "pools": ["nope"]}}, POOLS)
    assert any("app.key" in p for p in bs) and any("labels" in p for p in bs) and any("unknown pool nope" in p for p in bs)


def test_slots():
    assert launcher.slots(POOLS["macos"]) == 2 and launcher.slots(POOLS["windows"]) == 2
    assert launcher.slots({**POOLS["macos"], "filevault": True}) == 1      # the other slot is for the other pools


def test_clean_macs_never_take_both_slots(tmp_path, monkeypatch):
    """Two clean jobs wait and both slots are free: one clean VM encrypts, and a normal job gets the other slot."""
    from shipops import config, ghsource, tartpool, vmsource
    tart = {"provider": "tart", "hosts": [{"host": "192.0.2.28", "user": "launcher", "max_vms": 2}], "warm": 0}
    s = config.Settings(raw={"launcher": {"pools": {
        "macos": {**tart, "template": "macos-ci"},
        "macos-clean": {**tart, "template": "macos-clean", "filevault": True, "job_user": "job"}}}})
    reg = registry.Registry(tmp_path / "r.db")
    wanted = {"macos-clean": 2}
    monkeypatch.setattr(ghsource, "demand", lambda *a, **k: dict(wanted))
    monkeypatch.setattr(vmsource, "demand", lambda *a: {})
    monkeypatch.setattr(vmsource, "clean_password", lambda *a: "PW")
    for source in (ghsource, vmsource):
        monkeypatch.setattr(source, "tick", lambda *a, **k: None)
    monkeypatch.setattr(tartpool, "sweep", lambda *a, **k: [])
    monkeypatch.setattr(tartpool, "encrypting", lambda *a, **k: [])
    monkeypatch.setattr(tartpool, "create", lambda name, p, reg, ssh=None, **kw: reg.vm_add(
        name, "x", host="192.0.2.28", state="cloning") if tartpool.pick_host(name, p, reg) else None)

    def tick():
        launcher.tick(s, reg, True, out=lambda line: None)
        return sorted(v["pool"] for v in reg.vms(states=launcher.LIVE_STATES))
    assert tick() == ["macos-clean"] and tick() == ["macos-clean"]
    reg.vm_set(1, state="running")                       # its job runs: the second clean job still waits
    assert tick() == ["macos-clean"]
    wanted["macos"] = 1
    assert tick() == ["macos", "macos-clean"]
    reg.vm_set(1, state="gone")
    assert tick() == ["macos", "macos-clean"]            # now the second clean job has its turn


def test_vm_records_and_status(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    vid = reg.vm_add("macos", "launcher-1", host="mac1.example", state="warm")
    reg.vm_set(vid, info={"ip": "192.0.2.5"})
    v = reg.vms(states=("warm",))[0]
    assert v["info"] == {"ip": "192.0.2.5"} and v["name"] == "launcher-1"
    txt = launcher.status_text(POOLS, SOURCES, reg.vms())
    assert "macos        tart     1/2 in use, 1/1 warm" in txt and "launcher-1" in txt and "personal" in txt
    assert launcher.status_text({}, {}, []).startswith("Launcher: no pools")


def test_clean_pool_settings_are_checked():
    from shipops import launcher
    base = {"provider": "tart", "hosts": [{"host": "192.0.2.28", "user": "launcher"}], "template": "macos-clean"}
    assert launcher.check_pools({"macos-clean": {**base, "filevault": True, "job_user": "job"}}) == []
    assert any("needs job_user" in p for p in launcher.check_pools({"c": {**base, "filevault": True}}))
    assert any("separate account" in p for p in launcher.check_pools({"c": {**base, "job_user": "admin"}}))
    assert any("true or false" in p for p in launcher.check_pools({"c": {**base, "filevault": "yes", "job_user": "job"}}))


def test_secret_ref_matches_put(tmp_path):
    from shipops import config, secretstore
    s = config.Settings(raw={"secrets": {"store": f"file:{tmp_path}/s"}})
    assert secretstore.ref(s, "tart-macos-clean") == secretstore.put(s, "tart-macos-clean", "x")
    assert secretstore.ref(config.Settings(raw={"secrets": {"store": "vault:secret/shipops"}}), "a b") == "vault:secret/shipops#A_B"


def test_pools_on_one_mac_take_turns(tmp_path, monkeypatch):
    """A busy macos pool must not keep a macos-clean job waiting: a freed slot goes to whoever waited longest."""
    from shipops import config, ghsource, tartpool, vmsource
    host = [{"host": "192.0.2.28", "user": "launcher", "max_vms": 2}]
    tart = {"provider": "tart", "hosts": host, "warm": 0}
    s = config.Settings(raw={"launcher": {"pools": {"macos": {**tart, "template": "macos-ci"},
                                                    "macos-clean": {**tart, "template": "macos-clean"}}}})
    reg = registry.Registry(tmp_path / "r.db")
    for n in (1, 2):
        reg.vm_add("macos", f"launcher-macos-{n}", host="192.0.2.28", state="running")
    monkeypatch.setattr(ghsource, "demand", lambda *a, **k: {"macos": 3, "macos-clean": 1})
    monkeypatch.setattr(vmsource, "demand", lambda *a: {})
    monkeypatch.setattr(ghsource, "tick", lambda *a, **k: None)
    monkeypatch.setattr(vmsource, "tick", lambda *a, **k: None)
    monkeypatch.setattr(tartpool, "sweep", lambda *a, **k: [])
    monkeypatch.setattr(tartpool, "create", lambda name, p, reg, ssh=None, state="warm", **kw:
                        reg.vm_add(name, "x", host="192.0.2.28", state="running") if tartpool.pick_host(name, p, reg) else None)
    started = []
    for _ in range(4):                                   # one slot comes free before each tick
        old = min(reg.vms(states=launcher.LIVE_STATES), key=lambda v: v["id"])
        reg.vm_set(old["id"], state="gone")
        before = {v["id"] for v in reg.vms()}
        launcher.tick(s, reg, True, out=lambda line: None)
        started += [v["pool"] for v in reg.vms() if v["id"] not in before]
    assert started == ["macos-clean", "macos", "macos-clean", "macos"]
