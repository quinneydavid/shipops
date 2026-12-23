"""Private per-project observations enter through the existing TV projection."""
import json
import os
import time
from contextlib import closing

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_view, tv, tvfeed


ENV = "SHIPOPS_TV_SUPPLY_FILE"
CLOUD = {"provider": "claude", "harness": "claude", "rate_limited": True, "observed_at": 1000}


def test_monitor_rejects_ambiguous_or_unsafe_input(tmp_path, monkeypatch):
    path = tmp_path / "reading"
    payload = json.dumps({"alpha": CLOUD}).encode()
    for raw in (b"", b"[]", b"not JSON", b"\xff", payload + b" " * 65536,
                b'{"alpha":{},"alpha":{}}', b'{"alpha":{"rate_limited":true,"rate_limited":false}}'):
        path.write_bytes(raw)
        assert tvfeed.supply_observations(str(path)) == {}
    path.write_bytes(payload)
    assert tvfeed.supply_observations(str(path)) == {"alpha": CLOUD}
    monkeypatch.chdir(tmp_path)
    link, pipe = tmp_path / "link", tmp_path / "pipe"
    link.symlink_to(path)
    os.mkfifo(pipe)
    for bad in (None, "reading", str(tmp_path), str(link), str(pipe)):
        assert tvfeed.supply_observations(bad) == {}


@pytest.mark.parametrize("changes", [
    {"provider": "openai"}, {"harness": "codex"}, {"observed_at": 1001}, {"observed_at": 99},
    {"observed_at": 100}, {"observed_at": "1000"}, {"rate_limited": 1}, {"rate_limited": None}, {"rate_limited": "false"},
    {"local_available": True}, {"owner": "company"}, {"pressure": "empty"},
])
def test_invalid_observations_are_silent(changes):
    row = {"name": "alpha", "harness": "claude", "extra": {"provider": "claude"}}
    project = tvfeed.observe(row, dashboard.project_view(row), None, 1000, {**CLOUD, **changes})
    assert not project.keys() & {"rate_limited", "local_available", "pressure", "limit_valid_until"}


def test_monitor_respects_project_identity_and_independent_clocks():
    def read(created=5, provider="claude", **extra):
        row = {"name": "alpha", "created": created, "harness": "claude",
               "extra": dict(provider=provider, **extra)}
        return tvfeed.observe(row, dashboard.project_view(row), None, 1010, CLOUD)

    assert "rate_limited" not in read(created=1001)
    assert "rate_limited" not in read(provider=None)
    for stamp in (1000, 1002):
        clear = read(rate_limited=False, limit_at=stamp)
        assert clear["rate_limited"] is False and clear["limit_valid_until"] == stamp + tv.READING_TTL
    latest = read(rate_limited=False, limit_at=999, local_at=1004, local_available=False)
    assert latest["pressure"] == "empty" and latest["limit_valid_until"] == 1900
    assert latest["local_available"] is False and latest["local_valid_until"] == 1904


def test_feed_reads_supply_once_per_poll_and_holds_through_missing_checks(tmp_path, monkeypatch):
    path, db = tmp_path / "private.example", tmp_path / "registry.db"
    settings = config.Settings({"tv": {"supply_file": str(path), "model_providers": {"worker": "local"}}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    now = int(time.time())
    reg = registry.Registry(str(db))
    with closing(reg.db), monkeypatch.context() as clock:
        clock.setattr(time, "time", lambda: now-100)
        reg.create("alpha", state="active", extra={"provider": "claude"})
        reg.create("beta", state="active", harness="opencode", model="worker")
        reg.create("other", state="active", extra={"provider": "claude"})
    reads = []
    read = tvfeed.supply_observations

    def track(name):
        reads.append(name)
        return read(name)

    monkeypatch.setattr(tvfeed, "supply_observations", track)
    cursor = None

    def poll(stamp, stopped, expected=()):
        nonlocal cursor
        if stopped is None:
            path.unlink()
        else:
            path.write_text(json.dumps({
                "alpha": dict(CLOUD, observed_at=stamp, rate_limited=stopped),
                "beta": dict(provider="local", harness="opencode", observed_at=stamp, local_available=not stopped),
                "other": dict(CLOUD, observed_at=stamp, detail="192.0.2.20"),
                "unknown": {"text": "private.example"},
            }))
        # A new application each time exercises shared journal ordering.
        app = dashboard.build_app(str(db), pipeline_collect=lambda *args: None)
        with TestClient(app) as client:
            response = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
        assert response.status_code == 200
        for private in ("192.0.2.20", "private.example", str(tmp_path), "observed_at", "limit_at", "local_at", "_check_values"):
            assert private not in response.text
        feed = response.json()
        cursor = feed["cursor"]
        assert sorted(e["type"] for e in feed["events"]) == sorted(expected)
        rows = {p["name"]: p for p in feed["projects"]}
        assert set(rows) == {"alpha", "beta", "other"}
        assert "rate_limited" not in rows["other"]
        return rows["alpha"], rows["beta"]

    monkeypatch.setenv(ENV, "")
    cloud, local = poll(now-20, True)
    assert not reads and "rate_limited" not in cloud and "local_available" not in local
    monkeypatch.delenv(ENV)
    cloud, local = poll(now-18, False)
    assert reads == [str(path)]
    assert cloud["rate_limited"] is False and local["local_available"] is True
    cloud, local = poll(now-13, True, ("tokens-empty", "local-unavailable"))
    assert cloud["pressure"] == "empty" and cloud["limit_valid_until"] == now-13+tv.READING_TTL
    assert local["local_available"] is False and "pressure" not in local
    for stamp, value in ((now-12, None), (now-16, False), (now-13, False), (now-13, True)):
        cloud, local = poll(stamp, value)
        assert "rate_limited" not in cloud and cloud["supply_pending"] == ["rate_limit"]
        assert "local_available" not in local and local["supply_pending"] == ["local_gpu"]
    monkeypatch.setenv(ENV, str(path))
    cloud, local = poll(now-2, False, ("limit-cleared", "local-restored"))
    assert all("supply_pending" not in p for p in (cloud, local))
    assert cloud["rate_limited"] is False and local["local_available"] is True
    assert reads == [str(path)]*7
    with TestClient(dashboard.build_app(demo=True)) as demo:
        assert demo.get("/api/tv/feed").status_code == 200
    assert len(reads) == 7
