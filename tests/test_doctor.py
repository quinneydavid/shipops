from shipops import config, doctor, registry


def test_settings_check_reports_missing(tmp_path):
    s = config.Settings(raw={"hypervisor": {"clusters": {"a": {"ext_id": "x"}}}}, path="s.yaml")
    r = doctor.check_settings(s)
    assert not r.ok and "missing" in r.detail


def test_example_settings_pass_shape():
    s = config.load("shipops.example.yaml")
    assert doctor.check_settings(s).ok


def test_run_all_never_crashes_offline(tmp_path):
    s = config.load("shipops.example.yaml")
    reg = registry.Registry(tmp_path / "r.db")
    results = doctor.run_all(s, reg, prism_factory=None, live=False)
    names = [r.name for r in results]
    assert "golden image" in names and "prism" not in names
    assert all(isinstance(r.ok, bool) for r in results)
