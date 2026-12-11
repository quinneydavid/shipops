"""The Builds page: release history kept by the registry, the page's view, the API."""
from shipops import builds, registry


def test_registry_keeps_a_release_history(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("shop", repo="example-org/shop", ip="192.0.2.5", state="active")
    reg.update("shop", extra={"release": {"version": "1.0.0", "sha": "aaa", "state": "tagged", "t_tagged": 100}})
    reg.update("shop", extra={"release": {"version": "1.0.0", "sha": "aaa", "state": "live", "t_tagged": 100, "t_live": 900,
                                          "files": ["x"] * 50, "error": "e" * 999}})
    reg.update("shop", extra={"release": {"version": "1.1.0", "sha": "bbb", "state": "tagged", "t_tagged": 1000}})
    h = reg.get("shop")["extra"]["release_history"]
    assert [(x["version"], x["state"]) for x in h] == [("1.1.0", "tagged"), ("1.0.0", "live")]
    assert "files" not in h[1] and len(h[1]["error"]) == 300
    hist = []
    for i in range(30):
        hist = registry.remember_release(hist, {"version": f"0.{i}", "sha": str(i), "state": "live", "t_tagged": i})
    assert len(hist) == registry.HISTORY_KEEP and hist[0]["version"] == "0.29"


def test_view_puts_under_way_first_with_steps_times_and_failures():
    now = 10_000.0
    v = builds.demo(now)
    assert [r["project"] for r in v["active"]] == ["blog", "shop"]
    blog, shop = v["active"]
    assert blog["step"] == 1 and blog["waiting_on"] == "building in the lab build service" and blog["total_s"] == 240
    assert shop["next"] == "merge 812" and shop["step"] == 2 and shop["images"][0]["image"] == "shop"
    notes = next(r for r in v["recent"] if r["project"] == "notes")
    assert notes["state"] == "live" and notes["build_s"] == 230 and notes["total_s"] == 700
    bad = next(r for r in v["recent"] if r["failed"])
    assert bad["step"] == 1 and bad["failed_at"] == "build" and "npm ci" in bad["error"]
    assert v["summary"]["under_way"] == 2 and v["summary"]["failed_recently"] == 1
    assert v["summary"]["last_ok"]["project"] == "notes" and v["steps"] == ["tag", "build", "deploy PR", "live"]


def test_current_release_shows_without_history():
    v = builds.view([{"name": "a", "extra": {"release": {"version": "1", "sha": "s", "state": "live", "t_tagged": 1, "t_live": 5}}},
                     {"name": "b", "extra": {}}], [{"name": "golden-1", "state": "ready", "created": 1, "critical": 0,
                                                    "high": 2, "smoke_ok": 1}], 10)
    assert [r["project"] for r in v["recent"]] == ["a"] and v["images"][0]["high"] == 2 and v["images"][0]["smoke_ok"] is True


def test_builds_api_demo():
    from shipops import dashboard
    from tests.test_tvstream import asgi_get
    app = dashboard.build_app(None, demo=True)
    r = asgi_get(app, "/api/builds")
    d = r.json()
    assert r.status_code == 200 and d["demo"] and d["active"]


def test_vm_builds_show_tags_and_dist_newest_first():
    v = builds.demo(10_000_000.0)
    assert [r["project"] for r in v["vm"]] == ["factory"]
    f = v["vm"][0]
    assert f["latest"]["tag"] == "desktop-v1.0.5" and [t["tag"] for t in f["earlier"]] == ["desktop-v1.0.4"]
    assert f["artifacts"][0]["name"] == "factory-1.0.5-setup.exe"
    assert builds.vm_view([{"name": "shop", "extra": {}}]) == []          # lab-release projects are not listed here
