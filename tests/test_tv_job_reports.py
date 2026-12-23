"""Job execution on a known platform can be reported even after the VM exits."""
from contextlib import closing
import json

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, runners, settings_view, tv


def test_jobs_between_polls_keep_identity_private_and_replay_in_order(tmp_path, monkeypatch):
    path = tmp_path / "jobs.db"
    monkeypatch.setattr(config, "load", lambda: config.Settings({}))
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    pools = [{"name": "private-key", "platform": "windows", "provider": "nutanix"},
             {"name": "extra", "platform": "macos", "provider": "mac"}]
    monkeypatch.setattr(runners, "view", lambda settings, reg: {"pools": pools, "vms": [], "builders": []})
    monkeypatch.setattr("shipops.ghsource.arc_report", lambda settings, history=None: {})

    def poll(cursor=None):
        with TestClient(dashboard.build_app(path, pipeline_collect=lambda row, prev: None)) as client:
            return client.get("/api/tv/feed", params={} if cursor is None else {"since": cursor}).json()

    baseline = poll()
    reg = registry.Registry(path)
    with closing(reg.db):
        for job in (123456789, 234567891):
            reg.observe_ci_job(job, "private-key", 17, started=True, completed=True)
        for action in ("job-started", "job-finished"):
            reg.audit("launcher", action, None, job=123456789, pool="private-key", unit=17)
        reg.audit("other", "ci-job-started", None, job=7, pool="private-key", unit=17)
        reg.audit("launcher", "ci-job-started", None, job=8, pool="unknown", unit=17)
        reg.audit("launcher", "ci-job-started", None, job=True, pool="private-key", unit=17)
        reg.audit("launcher", "ci-job-finished", None, job=9, pool="private-key", unit="private.example")

    response = poll(baseline["cursor"])
    events = response["events"]
    assert len({e["id"] for e in events}) == 4
    assert [e["type"] for e in events] == ["ci-job-start", "ci-job-end"] * 2
    for event in events:
        assert set(event) == {"id", "type", "unit", "platform"}
        assert event["unit"] == 17 and event["platform"] == "windows"
    pools.reverse()
    assert poll(baseline["cursor"])["events"] == events
    assert poll(response["cursor"])["events"] == []
    for value in ("private", "123456789", "234567891", "unknown"):
        assert value not in json.dumps(response)
        assert value.encode() not in (tmp_path / "jobs.db.tv-cache").read_bytes()


@pytest.mark.parametrize("source", [("private", 1), ("macos", True), ("linux", 0), ("windows", -1), 42, None])
def test_invalid_job_event(source):
    with pytest.raises(ValueError):
        tv.event("ci-job-start", source=source)
