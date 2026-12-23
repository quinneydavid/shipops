"""Settings saved outside the dashboard (`shipops settings set`, through the gate) reach a running dashboard."""
import pytest

from shipops import config

pytest.importorskip("starlette")
from starlette.testclient import TestClient  # noqa: E402

from shipops import dashboard, registry, tvsources  # noqa: E402


def test_the_stamp_follows_every_file_that_is_read(tmp_path, monkeypatch):
    main = tmp_path / "shipops.yaml"
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    main.write_text("a: 1\n")
    seen = [config.stamp()]
    over = tmp_path / "shipops.d"
    over.mkdir()
    (over / "x.yaml").write_text("a: 2\n")
    seen.append(config.stamp())
    (over / "x.yaml").write_text("a: 23\n")
    seen.append(config.stamp())
    (over / "x.yaml").unlink()
    seen.append(config.stamp())
    assert len(set(seen[:3])) == 3 and seen[3] == seen[0]


def test_a_running_dashboard_reads_a_setting_saved_outside_it(tmp_path, monkeypatch):
    main, db = tmp_path / "shipops.yaml", tmp_path / "registry.db"
    main.write_text("tv: {}\n")
    monkeypatch.setenv("SHIPOPS_CONFIG", str(main))
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    registry.Registry(str(db)).db.close()
    seen = []

    class Sources(tvsources.Sources):
        def nas(self, settings, now):
            seen.append(settings and settings.get("tv.nas_monitor"))

    client = TestClient(dashboard.build_app(str(db), pipeline_collect=lambda row, prev: None, shared={"tv_sources": Sources()}), client=("127.0.0.1", 1))
    assert client.get("/api/tv/feed").status_code == 200
    over = tmp_path / "shipops.d"
    over.mkdir()
    (over / "settings.yaml").write_text("tv: {nas_monitor: one}\n")
    client.get("/api/tv/feed")
    (over / "settings.yaml").write_text("tv: {nas_monitor: [half\n")     # caught half written
    client.get("/api/tv/feed")
    (over / "settings.yaml").write_text("tv: {nas_monitor: two}\n")
    client.get("/api/tv/feed")
    assert seen == [None, "one", "one", "two"]
