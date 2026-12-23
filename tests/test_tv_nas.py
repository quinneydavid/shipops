"""The local NAS monitor is optional and the TV sees only current, confirmed status."""
import json
import os
import time
from contextlib import closing

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_view, tvfeed, tvjournal


def test_local_monitor(tmp_path):
    path = tmp_path / "reading"
    assert tvfeed.nas_health(str(path), 1000) is None
    for status, at, expected in [
        ("healthy", 1000, True), ("unavailable", 910, False),
        ("healthy", 909, None), ("unavailable", 909, None),
        ("unavailable", 1001, None), ("unknown", 1000, None),
        ("error", 1000, None), (False, 1000, None), ([], 1000, None),
        ("unavailable", "1000", None), ("unavailable", float("nan"), None),
    ]:
        path.write_text(json.dumps({"status": status, "observed_at": at}))
        assert tvfeed.nas_health(str(path), 1000) is expected
    path.write_text('{"status":"unavailable","observed_at":true}')
    assert tvfeed.nas_health(str(path), 2) is None


@pytest.mark.parametrize("payload", [
    b"", b"unavailable", b"[]", b"null", b"\xff", b'{"status":"unavailable"}',
    b'{"observed_at":1000,"status":"healthy","status":"unavailable"}',
    b'{"observed_at":1000,"status":"unavailable","error":"monitor failed"}',
    b'{"observed_at":1000,"status":"unavailable"}' + b" "*1024,
])
def test_malformed_is_unknown(tmp_path, payload):
    path = tmp_path / "reading"
    path.write_bytes(payload)
    assert tvfeed.nas_health(str(path), 1000) is None


def test_reject_indirect_and_special_files(tmp_path, monkeypatch):
    path = tmp_path / "reading"
    path.write_text('{"status":"unavailable","observed_at":1000}')
    monkeypatch.chdir(tmp_path)
    assert tvfeed.nas_health("reading", 1000) is None
    link = tmp_path / "alias"
    link.symlink_to(path)
    assert tvfeed.nas_health(str(link), 1000) is None
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    assert tvfeed.nas_health(str(pipe), 1000) is None
    assert tvfeed.nas_health(str(tmp_path), 1000) is None


def test_feed_nas_opt_in_freshness_and_privacy(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "load", lambda: None)
    cached = [{"name": "prism", "ok": True, "detail": "192.0.2.8"},
              {"name": "nas", "ok": False, "detail": "private.example"}]
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {"checks": cached})
    key = "SHIPOPS_TV_NAS_HEALTH_FILE"
    monkeypatch.delenv(key, raising=False)
    path = tmp_path / "private.example"
    now = int(time.time())

    def publish(status, at=now):
        path.write_text(json.dumps({"status": status, "observed_at": at}))

    publish("unavailable")
    app = dashboard.build_app(str(tmp_path / "test.db"), pipeline_collect=lambda row, prev: None)
    with TestClient(app) as client:
        cursor = None

        def poll(expected, event=None):
            nonlocal cursor
            response = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
            assert response.status_code == 200
            feed = response.json()
            cursor = feed["cursor"]
            health = {"cluster": True}
            if expected is not None:
                health["nas"] = expected
            assert feed["environment"]["health"] == health
            changes = [{k: v for k, v in e.items() if k != "id"} for e in feed["events"]]
            assert changes == ([{"type": event, "system": "nas"}] if event else [])
            for private in ("private.example", str(tmp_path), "192.0.2.8", "observed_at", "unavailable"):
                assert private not in response.text

        poll(None)  # disabled, despite an old failure in the Doctor cache
        monkeypatch.setenv(key, str(path))
        publish("healthy")
        poll(True)
        publish("unavailable")
        poll(False, "health-failed")
        poll(False)
        publish("healthy")
        poll(True, "health-restored")
        publish("unavailable", now-120)
        poll(None)
        publish("unavailable")
        poll(False)  # first confirmed report after a gap is a baseline
        path.unlink()
        poll(None)
        publish("healthy")
        poll(True)
        assert len(cached) == 2

    with TestClient(dashboard.build_app(demo=True)) as demo:
        assert "nas" not in demo.get("/api/tv/feed").json()["environment"]["health"]


def test_local_setting_precedence_and_late_reports_after_restart(tmp_path, monkeypatch):
    key = "SHIPOPS_TV_NAS_HEALTH_FILE"
    monkeypatch.delenv(key, raising=False)
    path = tmp_path / "private.example"
    settings = config.Settings(raw={"tv": {"nas_health_file": str(path)}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {"checks": [{"name": "prism", "ok": True}]})
    now, cursor = int(time.time()), None
    db = tmp_path / "registry.db"

    def poll(status, offset, expected, transition=None):
        nonlocal cursor
        path.write_text(json.dumps({"status": status, "observed_at": now + offset}))
        # A new application on each request exercises the shared journal.
        client = TestClient(dashboard.build_app(str(db), pipeline_collect=lambda *args: None))
        response = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
        assert response.status_code == 200
        feed = response.json()
        cursor = feed["cursor"]
        expected_health = {"cluster": True} if expected is None else {"cluster": True, "nas": expected}
        assert feed["environment"]["health"] == expected_health
        assert [(e["system"], e["type"]) for e in feed["events"]] == ([("nas", transition)] if transition else [])
        assert not any(field in response.text for field in ("nas_at", "observed_at", "private.example", str(tmp_path)))

    poll("healthy", -30, True)
    poll("unavailable", -25, False, "health-failed")
    poll("healthy", -26, None)  # delayed success never restores a failed service
    poll("unavailable", -23, False)
    poll("healthy", -21, True, "health-restored")
    poll("unavailable", -22, None)  # delayed failure cannot cause a storm
    poll("unknown", -12, None)
    poll("healthy", -13, None)
    poll("healthy", -10, True)
    monkeypatch.setenv(key, "")
    poll("unavailable", -9, None)
    monkeypatch.setenv(key, str(tmp_path / "missing"))
    poll("unavailable", -8, None)
    monkeypatch.delenv(key)
    settings.raw["tv"]["nas_health_file"] = ["bad setting"]
    poll("unavailable", -7, None)
    assert b"private.example" not in (tmp_path / "registry.db.tv-cache").read_bytes()


def test_report_order_outlasts_the_short_event_history(tmp_path):
    reg = registry.Registry(tmp_path / "lab.db")
    with closing(reg.db):
        def poll(now, at, ok, cursor=None):
            return tvjournal.publish(tvfeed.Journal(), now, cursor, [], {}, reg,
                                     {"health": {"nas": ok}}, None, [], nas_at=at)

        first = poll(100, 99, False)
        late = poll(150, 98, True, first["cursor"])
        assert late["cursor"] != first["cursor"]
        assert late["environment"]["health"] == {} and not late["events"]
        fresh = poll(152, 151, True, late["cursor"])
        assert fresh["environment"]["health"] == {"nas": True} and not fresh["events"]
