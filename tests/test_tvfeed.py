"""War Room feed contract, including the screensaver and the VM-to-controller path."""
import json
import subprocess
import sys
import time

import pytest
from starlette.testclient import TestClient

from shipops import config, context, controller, dashboard, registry, settings_view, tv, tvfeed


def test_public_projection():
    p = dict(name="outpost", owner="work", state="active", stage="PR open", owner_tone="gold",
             building="command", percent=70, busyness="busy", agents=2, agents_waiting=1, tokens=42,
             tokens_today=12, commits_today=3, load=1.1, mem_pct=55, model="glm-5.3", harness="opencode",
             login="ok", login_alert=False, login_expires=123456, vcpu=8, memory_gib=16, runs_on="vm-only",
             updated=120, probe_at=110, parked=False, power="ON", tier="artillery", provider="local",
             local_available=True, tokens_per_minute=11, ci="passing", release="building",
             prs_open=3, needs_count=4, prs_waiting=2)
    assert tv.project(p) == p
    assert tv.project(dict(model="192.0.2.9", name="private.example", owner="team@example", power="unknown",
                           tokens=True, mem_pct=102, vcpu=-1, login_expires="text", load=float("nan"),
                           stage="other", login="unconfirmed", tags=["text"], agents={"text": 1})) == {}
    assert tv.project({"llm": {"alias": "hidden", "spend": 12.5, "max_budget": 22, "budget_reset_at": 400}}) == {
        "budget": {"spend": 12.5, "max_budget": 22, "resets_at": 400}}
    assert tv.project({"pipeline": {"sha": "hidden", "stages": {"ci": "passed", "pr": "title", "extra": "passed"}}}) == {
        "pipeline": {"ci": "passed"}}
    assert tv.environment([{"name": "prism", "ok": False, "detail": "hidden"},
                           {"name": "private.example", "ok": True}], "bad zone") == {"tz": "UTC", "health": {"cluster": False}}


def test_quota_capture_is_numeric_only_and_preserves_custom_status(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    now = int(time.time())
    w = {"used_percentage": 96, "resets_at": now + 4000}
    data = {"rate_limits": {"five_hour": {**w, "hidden": "private"}, "other": w}, "directory": "private"}
    cmd = [sys.executable, "-c", context.QUOTA_SCRIPT]
    subprocess.run(cmd, input=json.dumps(data), text=True, check=True)
    path = tmp_path / ".shipops" / "quota.json"
    assert "private" not in path.read_text()
    record = json.loads(subprocess.check_output(cmd + ["--read"]))
    assert record.pop("observed_at") >= now and record == {"five_hour": w}
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"statusLine":{"command":"mine"}}')
    want = {"statusLine": {"command": context.QUOTA_COMMAND}}
    subprocess.run([sys.executable, "-c", context.SETTINGS_MERGE, json.dumps(want)], check=True)
    assert json.loads(settings.read_text())["statusLine"]["command"] == "mine"


def test_metrics_and_missing_readings():
    previous = {"probe_at": 40, "tokens": 500}
    probe = controller.parse_probe('{"load":1,"tokens":700,"tokens_today":220,"commits_today":0,"quota":{}}')
    observed = controller.telemetry(probe, previous, 160)
    assert observed["tokens_per_minute"] == 100 and observed["commits_today"] == 0
    assert controller.telemetry(controller.parse_probe(""), observed, 200) == {"probe_ok": False}
    assert controller.telemetry(controller.parse_probe('{"load":1}'), observed, 200)["tokens"] is None
    assert controller.telemetry(probe, previous, 2000)["tokens_per_minute"] is None
    assert controller.telemetry(probe, {"probe_at": 80, "tokens": 900}, 100)["tokens_per_minute"] is None


def test_quota_pressure_reset_and_limits():
    def sample(used, reset=5000, at=100, now=101):
        return tv.project({"quota": {"observed_at": at, "five_hour": {"used_percentage": used, "resets_at": reset},
                                     "seven_day": {"used_percentage": 4, "resets_at": 50000}}}, now)
    assert [sample(n)["pressure"] for n in (79, 80, 95, 100)] == ["normal", "low", "critical", "empty"]
    assert sample(98, now=1200) == {}
    assert sample(98, reset=101)["quota"].keys() == {"seven_day"}
    assert sample(100, reset=101) == {}
    assert list(tvfeed.changes(sample(96), {})) == []
    assert list(tvfeed.changes(sample(100), sample(4, 23000))) == [("quota-reset", None)]
    assert list(tvfeed.changes(sample(80), sample(97))) == [("tokens-critical", None)]
    assert tv.project({"rate_limited": True})["pressure"] == "empty"
    assert list(tvfeed.changes({"rate_limited": True}, {"rate_limited": False})) == [("limit-cleared", None)]
    s = config.Settings(raw={"tv": {"quota_low": 30, "quota_critical": 10, "model_tiers": {"opus": "artillery"}}}, path="x")
    row = {"name": "a", "model": "opus", "extra": {"probe_ok": False, "load": 3, "agents": 2}}
    assert tvfeed.thresholds(s) == (30, 10)
    p = tvfeed.observe(row, dashboard.project_view(row), s, 100)
    assert p["tier"] == "artillery" and "load" not in p and "agents" not in p


def test_pool_projection():
    raw = {"pools": [{"name": "hidden", "platform": "macos", "busy": 1, "warm": 1, "starting": 2, "slots": 4},
                     {"name": "other", "platform": "linux", "provider": "arc",
                      "arc": {"queued": 2, "busy": 3, "online": 4, "max": 7, "org": "hidden"}}],
           "vms": [{"id": 7, "pool": "hidden", "state": "running", "job": "hidden"}],
           "builders": [{"kind": "windows", "running": [{"id": 5, "target": "hidden"}], "queued": 1}]}
    out = tv.infrastructure([{"state": "testing", "created": 8, "name": "hidden"}], raw, [{"pool": "hidden", "id": 9}])
    assert out == {"golden_images": [{"state": "testing", "created": 8}],
                   "builders": [{"kind": "windows", "running": [5], "queued": 1}],
                   "pools": [{"id": 0, "platform": "macos", "busy": 1, "warm": 1, "starting": 2, "slots": 4,
                              "units": [{"id": 7, "state": "running"}], "waiting": [9]},
                             {"id": 1, "platform": "linux", "queued": 2, "busy": 3, "online": 4, "max": 7,
                              "units": [], "waiting": []}]}


def test_feed_real_registry_and_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "tv.db")
    reg = registry.Registry(path)
    reg.create("alpha", owner="work", repo="private.example/team", ip="192.0.2.10", state="active",
               extra={"idea": "private", "tokens": 23, "load": 1.5, "secrets_needed": ["private"],
                      "needs_pending": [{"what": "private"}], "prs_waiting": ["private"]})
    reg.create("old", state="retired")
    reg.request_add("alpha", "help", "private")
    reg.audit("gate", "merged", "alpha", repo="private")
    with TestClient(dashboard.build_app(path, pipeline_collect=lambda row, prev: None)) as c:
        first = c.get("/api/tv/feed").json()
        assert first["retired"] == ["old"] and first["events"] == []
        p, = first["projects"]
        assert p["load"] == 1.5 and p["tokens"] == 23 and p["needs_count"] == p["prs_waiting"] == 1
        assert set(p["dispatches"][0]) == {"created", "id", "state"}
        reg.update("alpha", extra={"tokens": 44})
        for action in ("scan", "merge-refused", "secrets-given", "merged", "request-done", "image-build-start"):
            reg.audit("gate", action, "alpha", findings=2, text="private")
        reg.audit("gate", "scan", "alpha", findings=0)
        reg.audit("gate", "command", "alpha", text="private")
        url = "/api/tv/feed?since=" + first["cursor"]
        second = c.get(url).json()
        assert [e["type"] for e in second["events"]] == [
            "harvest", "scan-blocked", "gate-refused", "vault-open", "merge", "filed", "golden-start"]
        assert second["events"][0]["amount"] == 21
        assert second["events"] == c.get(url).json()["events"]
        for suffix in ("", "?since=stale.5", "?since=" + second["cursor"]):
            assert not c.get("/api/tv/feed" + suffix).json()["events"]
        for value in ("192.0.2.", "private", "csrf", "session_url", "repo"):
            assert value not in json.dumps([first, second])


def test_release_rollout_state_survives_without_details():
    from shipops import release

    def observe(state):
        record = {"state": state, "version": "private", "health": "private", "hours": 5,
                  "built": [{"digest": "private"}], "error": "private"}
        return tvfeed.observe({"extra": {"release": record}}, {"name": "outpost"}, None, 100)

    for state in release.STATES:
        assert observe(state) == {"name": "outpost", "release": state}
    assert observe("unrecognised") == {"name": "outpost"}
    assert list(tvfeed.changes(observe("merged"), observe("stuck"))) == [("release-state", None)]


def test_shipping_needs_evidence_for_each_leg():
    journal = tvfeed.Journal()
    cursor = None

    def poll(image, deploy, tag="private-a", revision="private-a", release="building"):
        nonlocal cursor
        project = {"name": "outpost", "release": release}
        pipe = {"stages": {"image": image, "deploy": deploy}, "image_tag": tag, "revision": revision}
        result = journal.poll(cursor, [project], {"outpost": pipe}, None, {"health": {}}, None, [])
        cursor = result["cursor"]
        assert "private" not in json.dumps(result)
        return [event["type"] for event in result["events"]]

    assert poll("passed", "passed") == []
    assert poll("running", "failed", "private-b", "private-b") == []
    assert poll("failed", "pending", "private-b", "private-b") == []
    assert poll("passed", "pending", "private-b", release="built") == ["release-state", "image"]
    assert poll("passed", "passed", "private-b", "private-b", "built") == ["deploy"]
    assert poll("passed", "passed", "private-b", "private-b", "built") == []
    assert poll("passed", "passed", None, None, "deployed") == ["release-state"]


def test_pipeline_markers_stay_private():
    j = tvfeed.Journal()
    def poll(tag, cursor=None):
        pipe = {"stages": {"image": "passed", "deploy": "passed"}, "image_tag": tag, "revision": tag}
        return j.poll(cursor, [{"name": "a"}], {"a": pipe}, None, {"health": {}}, None, [])
    first = poll("private")
    second = poll("private-next", first["cursor"])
    assert [e["type"] for e in second["events"]] == ["image", "deploy"]
    assert "private" not in json.dumps(second)
    with pytest.raises(ValueError):
        tv.event("unknown", "a")


def test_saver_and_broadcast_contract():
    with TestClient(dashboard.build_app(demo=True, saver_mode=True)) as c:
        payload = c.get("/api/tv/feed").json()
        assert payload["demo"] and not payload["events"]
        assert next(p for p in payload["projects"] if p["owner"] == "work")["tokens"] == 190000
        for route in ("/api/tv/feed", "/api/projects"):
            assert all(key not in c.get(route).text for key in ("192.0.2.", "repo", "idea\": \"", "session_url", "links"))


def test_confirmed_events_and_missing_observations():
    old = dict(agents=1, power="OFF", vcpu=1, stage="Building", login="ok", commits_today=40,
               busyness="busy", tokens=210, ci="running", budget={"max_budget": 20, "spend": 18},
               pipeline={"pr": "skipped"}, local_available=False)
    new = dict(agents=2, power="ON", vcpu=4, stage="PR open", login="needs_login", commits_today=0,
               busyness="overloaded", tokens=10, ci="failing", budget={"max_budget": 20, "spend": 20},
               pipeline={"pr": "running"}, local_available=True)
    assert {kind for kind, _ in tvfeed.changes(old, new)} == {
        "agents", "power", "resize", "stage", "login", "attack", "ci-fail", "budget", "pr", "local-model"}
    assert list(tvfeed.changes(new, {})) == []
    assert set(tvfeed.changes(new, old)) >= {("commit", 40), ("harvest", 200), ("repelled", None), ("login-restored", None)}


def test_jobs_health_and_quota_after_gap():
    journal = tvfeed.Journal()

    def poll(cursor, quota, active):
        infra = {"pools": [{"id": 0, "units": [{"id": 4, "state": "running"}] if active else []}],
                 "builders": [{"running": [8] if active else []}]}
        p = {"name": "base", "quota": {"five_hour": quota} if quota else {}}
        return journal.poll(cursor, [p], {}, None, {"health": {"cluster": not active}}, infra, [])

    first = poll(None, {"used_percentage": 97, "resets_at": 500}, False)
    gap = poll(first["cursor"], None, True)
    assert [{k: v for k, v in e.items() if k != "id"} for e in gap["events"]] == [
        {"type": "health-failed", "system": "cluster"}, {"type": "runner-start", "pool": 0, "unit": 4},
        {"type": "builder-start", "job": 8}]
    next_read = poll(gap["cursor"], {"used_percentage": 10, "resets_at": 18500}, False)
    assert [e["type"] for e in next_read["events"]] == ["quota-reset", "health-restored", "runner-end", "builder-end"]


def test_measured_pr_delta_survives_simultaneous_pipeline_event():
    journal = tvfeed.Journal()

    def poll(cursor, count, stage):
        project = {"name": "alpha", "prs_open": count, "pipeline": {"pr": stage}}
        return journal.poll(cursor, [project], {}, None, {"health": {}}, None, [])

    first = poll(None, 3, "passed")
    second = poll(first["cursor"], 5, "running")
    event, = second["events"]
    assert event == {"id": second["cursor"], "type": "pr", "project": "alpha", "amount": 2}
    assert poll(first["cursor"], 5, "running")["events"] == [event]
    assert poll(second["cursor"], 5, "running")["events"] == []


def test_shared_feed_workers_serialize_snapshots_without_blocking_asgi(tmp_path, monkeypatch):
    import asyncio
    import threading

    import httpx

    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "shared.db")
    reg = registry.Registry(path)
    reg.create("alpha", state="active", extra={"tokens": 1})
    shared = {}

    def client():
        app = dashboard.build_app(path, pipeline_collect=lambda row, prev: None, shared=shared)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test.example")

    async def run():
        loop = asyncio.get_running_loop()
        entered, release = asyncio.Event(), threading.Event()
        reads, original = [], registry.Registry.all
        event_loop_thread = threading.get_ident()

        def slow_read(self):
            rows = original(self)
            reads.append(threading.get_ident())
            if len(reads) == 1:
                loop.call_soon_threadsafe(entered.set)
                assert release.wait(5), "the event loop could not serve another request"
            return rows

        async with client() as a, client() as b:
            url = "/api/tv/feed"
            baseline = (await a.get(url)).json()["cursor"]
            reg.update("alpha", extra={"tokens": 3})
            monkeypatch.setattr(registry.Registry, "all", slow_read)
            first = asyncio.create_task(a.get(url, params={"since": baseline}))
            try:
                await asyncio.wait_for(entered.wait(), 3)
                reg.update("alpha", extra={"tokens": 6})
                second = asyncio.create_task(b.get(url, params={"since": baseline}))
                assert (await asyncio.wait_for(a.get("/healthz"), 2)).status_code == 200
                assert len(reads) == 1
            finally:
                release.set()
            early, late = [r.json() for r in await asyncio.gather(first, second)]
            assert [e["amount"] for e in early["events"]] == [2]
            assert [e["amount"] for e in late["events"]] == [2, 3]
            assert early["events"][0] == late["events"][0]
            assert len(reads) == 2 and event_loop_thread not in reads
            assert (await a.get(url, params={"since": late["cursor"]})).json()["events"] == []

    asyncio.run(run())


def test_arc_reading_shared_with_runners_page(tmp_path, monkeypatch):
    from shipops import ghsource, runners

    calls = []
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    monkeypatch.setattr(config, "load", lambda: config.Settings({}))
    monkeypatch.setattr(runners, "view", lambda settings, reg: {
        "pools": [{"provider": "arc", "name": "private", "platform": "linux"}], "vms": [], "builders": []})

    def report(settings, history=None):
        calls.append(1)
        return {"private": {"busy": 2, "online": 3, "queued": 4}}

    monkeypatch.setattr(ghsource, "arc_report", report)
    app = dashboard.build_app(str(tmp_path / "arc.db"), pipeline_collect=lambda row, prev: None)
    with TestClient(app) as c:
        assert c.get("/api/runners").json()["pools"][0]["arc"]["queued"] == 4
        feed = c.get("/api/tv/feed").json()
        assert feed["pools"][0]["queued"] == 4
        assert "private" not in json.dumps(feed)
        assert calls == [1]


def test_one_export_for_a_publish_that_went_out(tmp_path):
    from shipops import tvjournal
    reg = registry.Registry(tmp_path / "lab.db")
    journal = tvfeed.Journal()

    def poll(at, cursor=None):
        return tvjournal.publish(journal, at, cursor, [{"name": "alpha"}], {}, reg, {"tz": "UTC", "health": {}}, None, [])

    reg.audit("steward", "published", "alpha", repo="private/copy", sent=True)
    first = poll(1000)                                             # an old publish is history, not an event
    assert first["events"] == []
    for detail in ({"sent": False}, {"sent": None}, {"sent": "yes"}, {}):   # e.g. the public copy's checks still run
        reg.audit("gate", "published", "alpha", repo="private/copy", **detail)
    reg.audit("gate", "published", None, sent=True)
    reg.audit("gate", "published", "elsewhere", sent=True)
    quiet = poll(1010, first["cursor"])
    assert quiet["events"] == [] and quiet["recap"] == []
    reg.audit("gate", "publish-refused", "alpha", repo="private/copy", findings=2, sent=False)
    refused = poll(1020, quiet["cursor"])
    assert [e["type"] for e in refused["events"]] == ["gate-refused"]
    reg.audit("steward", "published", "alpha", source="private/alpha@abc", repo="private/copy", sent=True)
    out = poll(1030, refused["cursor"])
    event, = out["events"]
    assert event == {"id": event["id"], "type": "export", "project": "alpha"}
    assert out["recap"] == [{"type": "export", "project": "alpha", "at": 1030}]
    assert poll(1040, out["cursor"])["events"] == []
    assert poll(1040, refused["cursor"])["events"] == [event]      # a slow viewer gets the same event again
    assert "private" not in json.dumps(out)
    reg.db.close()
