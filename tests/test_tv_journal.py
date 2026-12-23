"""Cache lifecycle and replay checks with separate dashboard instances."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
import time

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_view, tv, tvfeed, tvjournal


@pytest.fixture
def database(tmp_path):
    reg = registry.Registry(tmp_path / "lab.db")
    reg.create("alpha", state="active", extra={"tokens": 20})
    try:
        yield reg
    finally:
        reg.db.close()


def test_reconnect_after_dashboard_restart(database, monkeypatch):
    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(database.path)

    def view(cursor=None):
        app = dashboard.build_app(path, pipeline_collect=lambda row, prev: None)
        with TestClient(app) as client:
            response = client.get("/api/tv/feed", params={} if cursor is None else {"since": cursor})
            assert response.status_code == 200
            return response.json()

    before = view()
    database.update("alpha", extra={"tokens": 41, "idea": "private input"})
    database.audit("gate", "merged", "alpha", url="https://private.example/demo", text="not for the TV")
    database.audit("gate", "scan", "alpha", findings=3, detail="private input")
    after = view(before["cursor"])
    assert [e["type"] for e in after["events"]] == ["harvest", "merge", "scan-blocked"]
    assert after["events"][0]["amount"] == 21
    assert view(before["cursor"]) == after
    assert view(after["cursor"])["events"] == []
    assert view()["events"] == []
    cache = database.path.with_name("lab.db.tv-cache")
    assert cache.stat().st_mode & 0o077 == 0
    assert b"private" not in cache.read_bytes()
    assert "private" not in json.dumps(after)


def read(reg, cursor=None, *, at=100., amount=1, marker="private", infra=None):
    return tvjournal.publish(tvfeed.Journal(), at, cursor, [{"name":"alpha", "tokens":amount}],
                             {"alpha":{"revision":marker, "stages":{"deploy":"passed"}}},
                             reg, {"health":{}}, infra, [])


def test_private_markers_never_reach_the_cache(database):
    first = read(database)
    one = {"builders":[{"running":[33]}], "pools":[{"id":0, "units":[{"id":8, "state":"running"}]}]}
    two = {"builders":[], "pools":[]}
    read(database, first["cursor"], at=101, infra=one)
    second = read(database, first["cursor"], at=102, marker="private-two", infra=two)
    assert [e["type"] for e in second["events"]] == ["deploy", "runner-end", "builder-end"]
    assert second["events"][1]["pool"] == 0 and second["events"][1]["unit"] == 8
    assert second["events"][2]["job"] == 33
    assert read(database, first["cursor"], at=103, marker="private-two", infra=two)["events"] == second["events"]
    assert b"private" not in database.path.with_name("lab.db.tv-cache").read_bytes()


def test_gap_starts_quiet_and_a_late_snapshot_cannot_replace_a_newer_one(database):
    start = read(database)["cursor"]
    database.audit("gate","merged","alpha")
    fresh = read(database, start, at=115, amount=2)
    with pytest.raises(tvjournal.Behind):
        read(database, start, at=110, amount=1)
    assert read(database, start, at=120, amount=2)["events"] == fresh["events"]
    database.audit("gate","merged","alpha")
    reset = read(database, fresh["cursor"], at=166, amount=9)
    assert reset["events"] == [] and reset["cursor"].split(".")[0] != start.split(".")[0]
    assert read(database, reset["cursor"], at=168, amount=10)["events"][0]["amount"] == 1


def test_old_events_expire_even_when_polling_continues(database):
    cursor = read(database)["cursor"]
    read(database, cursor, at=102, amount=2)
    for now in (112, 127, 142):
        assert read(database, cursor, at=now, amount=2)["events"]
    assert read(database, cursor, at=150, amount=2)["events"] == []


def test_bound_history_and_independent_workers(database):
    base = read(database)["cursor"]
    for _ in range(260):
        database.audit("gate","merged","alpha")
    assert read(database, base, at=101)["events"] == []
    latest = read(database, at=102)["cursor"]
    database.audit("gate","merged","alpha")

    def worker(_):
        other = registry.Registry(database.path)
        with closing(other.db):
            return read(other, latest, at=103)
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(worker, range(4)))
    assert len(responses[0]["events"]) == 1 and all(r == responses[0] for r in responses)
    assert len(responses[0]["cursor"].split(".")[0]) == 16


def test_cached_fields_are_reprojected_and_unknown_format_is_quiet(database):
    cursor = read(database)["cursor"]
    second = read(database, cursor, at=101, amount=2)
    with closing(sqlite3.connect(str(database.path) + ".tv-cache")) as cache:
        saved = json.loads(cache.execute("select state from replay").fetchone()[0])
        saved["events"][0][1].update(id="untrusted", url="private.example", detail="untrusted")
        with cache:
            cache.execute("update replay set state=?", (json.dumps(saved),))
        assert read(database, cursor, at=102, amount=2)["events"] == second["events"]
        with cache:
            cache.execute("update replay set state='{}'")
        assert read(database, cursor, at=103, amount=2)["events"] == []
    assert tv.replay({"type":"health-failed","system":"nas","text":"raw"}) == {
        "type":"health-failed","system":"nas"}


def test_demo_never_uses_disk(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the demo must never open a real journal")
    monkeypatch.setattr(tvjournal.os, "open", fail)
    first = read(None)
    assert first["events"] == [] and first["cursor"].endswith(".0")


def test_exhausted_window_survives_gaps_and_out_of_order_updates(database):
    cursor = None

    def publish(now, observed, short=None, weekly=20, **fields):
        nonlocal cursor
        quota = {"observed_at": observed, "seven_day": {"used_percentage": weekly, "resets_at": 9000}}
        if short:
            quota["five_hour"] = dict(zip(("used_percentage", "resets_at"), short))
        project = tv.project({"name": "alpha", "quota": quota, **fields}, now)
        original = project.copy()
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [project], {}, database, {"health": {}}, None, [])
        assert project == original
        cursor = feed["cursor"]
        return feed["projects"][0], [e["type"] for e in feed["events"]]

    assert publish(100, 100, (100, 102))[0]["pressure"] == "empty"
    # A weekly reading alone cannot clear the five-hour hold, even across workers.
    waiting = {"name": "alpha", "supply_pending": ["five_hour"], "quota_hold_until": {"five_hour": 1000}}
    assert publish(102, 100, (100, 102)) == (waiting, [])
    assert publish(103, 103) == (waiting, [])
    # A late snapshot must not replace the measured baseline or hide other evidence.
    assert publish(104, 101, (1, 500), rate_limited=True) == (
        {**waiting, "rate_limited": True, "pressure": "empty"}, [])
    assert publish(105, 102, (2, 500)) == ({**waiting, "supply_pending": ["rate_limit", "five_hour"]}, [])
    fresh, events = publish(106, 106, (3, 500))
    assert fresh["pressure"] == "normal" and events == []
    assert "rate_limited" not in fresh
    assert fresh["supply_pending"] == ["rate_limit"]
    assert publish(107, 100, (100, 500)) == ({"name": "alpha", "supply_pending": ["rate_limit"]}, [])
    assert publish(108, 106, (3, 500)) == (fresh, [])
    assert publish(109, 109, (4, 500), rate_limited=False)[1] == ["limit-cleared"]
    assert publish(110, 110, (4, 500), rate_limited=False)[1] == []
    assert publish(111, 111, (100, 500))[1] == ["tokens-empty"]
    assert publish(112, 110, (4, 500)) == ({**waiting, "quota_hold_until":{"five_hour":1011}}, [])
    assert publish(113, 113, (1, 800))[1] == ["quota-reset"]


def test_late_checks_do_not_reopen_supply_or_double_count_work(database, monkeypatch):
    from time import time

    settings = config.Settings({"tv": {"quota_low": 35, "quota_critical": 15}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    stamp = int(time()) - 40
    cursor = None

    def poll(**extra):
        nonlocal cursor
        database.update("alpha", harness="claude", extra=extra)
        # Start a different worker each time. The HTTP poll is newer even
        # when one of the instruments it reads has gone backwards.
        app = dashboard.build_app(str(database.path), pipeline_collect=lambda row, prev: None)
        with TestClient(app) as client:
            response = client.get("/api/tv/feed", params={} if cursor is None else {"since": cursor})
        assert response.status_code == 200
        feed = response.json()
        cursor = feed["cursor"]
        assert "private" not in response.text
        project, = feed["projects"]
        return project, [(e["type"], e.get("amount")) for e in feed["events"]]

    blocked = dict(probe_at=stamp, busyness="busy", load=1.5, agents=3, agents_waiting=1,
                   tokens=120, commits_today=4, login="needs_login", login_at=stamp,
                   limit_at=stamp, rate_limited=True, local_at=stamp, local_available=False)
    assert poll(**blocked)[1] == []
    late, events = poll(probe_at=stamp-1, tokens=20, commits_today=1, agents=1, agents_waiting=0,
                        busyness="overloaded", login="ok", login_at=stamp-2, login_expires=stamp+600,
                        rate_limited=False, limit_at=stamp-3, local_available=True, local_at=stamp-4,
                        prs_waiting=["private"], needs_pending=[{"what":"private"}])
    assert events == []
    assert not late.keys() & {"probe_at", "agents", "agents_waiting", "tokens", "commits_today", "load",
                              "busyness", "login", "login_alert", "login_expires", "login_valid_until",
                              "rate_limited", "pressure", "limit_valid_until", "local_available", "local_valid_until"}
    assert late["supply_pending"] == ["login", "rate_limit"]
    assert late["prs_waiting"] == late["needs_count"] == 1
    # The original measurements may repeat. They have already been counted.
    restored, events = poll(**blocked)
    assert restored["tokens"] == 120 and restored["pressure"] == "empty" and not events
    # A current login and VM cannot make a late API limit or GPU check current.
    fresh, events = poll(probe_at=stamp+1, tokens=128, commits_today=5, login="ok", login_at=stamp+1,
                         limit_at=stamp-3, rate_limited=False, local_at=stamp-2, local_available=True)
    assert fresh["login"] == "ok" and "rate_limited" not in fresh and "local_available" not in fresh
    assert events == [("harvest", 8), ("commit", 1), ("login-restored", None)]
    # A late alarm must not turn a current 12% reserve into an empty field.
    poll(limit_at=stamp+3, rate_limited=False)
    quota = {"observed_at":stamp+5, "five_hour":{"used_percentage":88,"resets_at":stamp+500}}
    fresh, events = poll(limit_at=stamp+2, rate_limited=True, quota=quota)
    assert fresh["pressure"] == "critical" and fresh["quota_at"] == stamp+5
    assert "rate_limited" not in fresh and events == []


def test_check_order_survives_a_dropout_and_stays_scoped_to_the_source():
    journal = tvfeed.Journal()
    cursor = None

    def poll(*rows):
        nonlocal cursor
        original = json.dumps(rows)
        result = journal.poll(cursor, rows, {}, None, {"health": {}}, None, [])
        assert json.dumps(rows) == original
        cursor = result["cursor"]
        return result["projects"], [e["type"] for e in result["events"]]

    stop = tv.project({"name":"alpha","rate_limited":True,"limit_at":100}, 100)
    late = tv.project({"name":"alpha","rate_limited":False,"limit_at":90}, 100)
    assert poll(stop) == ([stop], [])
    waiting = {"name":"alpha", "supply_pending":["rate_limit"]}
    assert poll({"name":"alpha"}) == ([waiting], [])
    beta = {**late, "name":"beta"}
    assert poll(late, beta) == ([waiting, beta], ["new"])
    current = tv.project({"name":"alpha","rate_limited":False,"limit_at":105}, 105)
    assert poll(current) == ([current], ["limit-cleared"])
    assert poll(current) == ([current], [])
    moved = {**late,"provider":"openai"}
    assert poll(moved) == ([moved], [])
    assert poll(stop) == ([stop], [])
    assert poll() == ([], [])
    assert poll(late) == ([late], ["new"])


def test_late_vm_counter_cannot_erase_a_real_delta_or_create_a_trip(database):
    cursor = None

    def poll(at, **extra):
        nonlocal cursor
        row = {"name":"alpha", "harness":"claude", "extra":extra}
        p = tvfeed.observe(row, dashboard.project_view(row), None, at)
        result = tvjournal.publish(tvfeed.Journal(), at, cursor, [p], {}, database, {"health": {}}, None, [])
        cursor = result["cursor"]
        return result["projects"][0], [(e["type"], e.get("amount")) for e in result["events"]]

    poll(100, probe_at=100, tokens=200, commits_today=5)
    # Discard an earlier tick even when its counters look higher.
    rejected, events = poll(102, probe_at=95, tokens=700, commits_today=40, login="ok", login_at=102)
    assert rejected["login"] == "ok" and not events
    assert not rejected.keys() & {"probe_at", "tokens", "commits_today", "login_alert"}
    assert poll(103, probe_at=103, tokens=209, commits_today=6)[1] == [("harvest", 9), ("commit", 1)]
    assert poll(104, probe_at=103, tokens=209, commits_today=6)[1] == []
    # A genuine counter reset on a later probe remains a valid new baseline.
    assert poll(105, probe_at=105, tokens=4, commits_today=0)[1] == []
    assert poll(106, probe_at=106, tokens=7, commits_today=0)[1] == [("harvest", 3)]
    # A failed measurement cannot bridge a real gap in coverage.
    poll(107, probe_at=107)
    assert poll(108, probe_at=108, tokens=47, commits_today=1)[1] == []
    future, events = poll(109, probe_at=10000, tokens=900, commits_today=90)
    assert not future.keys() & {"probe_at", "tokens", "commits_today"} and events == []
    assert poll(110, probe_at=110, tokens=50)[0]["tokens"] == 50


def test_check_order_outlives_replay_without_extending_event_history(database):
    def publish(now, stamp, stopped, tokens, cursor=None):
        p = tv.project({"name":"alpha", "probe_at":stamp, "tokens":tokens, "login_at":stamp,
                        "login":"needs_login" if stopped else "ok", "rate_limited":stopped, "limit_at":stamp,
                        "local_at":stamp, "local_available":not stopped, "quota":{"observed_at":stamp,
                        "five_hour":{"used_percentage":90 if stopped else 1, "resets_at":2000}}}, now)
        return tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])

    first = publish(100, 100, True, 25)
    # Still within the measurements' lifetime, well outside the replay window.
    late = publish(300, 95, False, 50, first["cursor"])
    assert late["cursor"] != first["cursor"] and not late["events"]
    assert late["projects"] == [{"name":"alpha", "supply_pending":["login","rate_limit"]}]
    # A reconnect starts with no comparison counts, warnings, or recovery events.
    fresh = publish(301, 301, False, 87, late["cursor"])
    assert fresh["projects"][0]["tokens"] == 87 and not fresh["events"]
    next_tick = publish(302, 302, False, 89, fresh["cursor"])
    assert [(e["type"], e["amount"]) for e in next_tick["events"]] == [("harvest", 2)]


@pytest.mark.parametrize("remove", [False, True])
def test_delayed_viewer_cannot_replay_a_previous_supply(database, remove):
    # Each call restores the disk cache in a different dashboard worker.
    def poll(at, *rows, since=None):
        return tvjournal.publish(tvfeed.Journal(), at, since, list(rows), {}, database, {"health":{}}, None, [])

    a = {"name":"alpha", "provider":"claude", "tokens":100, "commits_today":1,
         "rate_limited":False, "pressure":"normal", "login":"ok"}
    b = {"name":"beta", "tokens":200}
    start = poll(100, a, b)["cursor"]
    blocked = {**a, "tokens":105, "commits_today":2, "rate_limited":True, "pressure":"empty", "login":"needs_login"}
    b = {**b, "tokens":201}
    first = poll(101, blocked, b, since=start)
    assert [e["type"] for e in first["events"]] == ["harvest", "commit", "login", "tokens-empty", "harvest"]
    keep = [first["events"][1], first["events"][-1]]
    if remove:
        poll(102, b)
    else:
        local = {**blocked, "provider":"local", "tokens":900}
        switched = poll(102, local, b, since=start)
        assert switched["events"] == keep and switched["cursor"] == first["cursor"]
        poll(103, {**local, "tokens":907}, b)
    # Even a return to the original source must start a new baseline.
    back = poll(104, blocked, b, since=first["cursor"])
    assert [e["type"] for e in back["events"]] == (["new"] if remove else [])
    current = {**blocked, "tokens":112, "rate_limited":False, "pressure":"normal", "login":"ok"}
    latest = poll(105, current, b, since=back["cursor"])
    assert [e["type"] for e in latest["events"]] == ["harvest", "login-restored", "limit-cleared"]
    assert latest["events"][0]["amount"] == 7
    assert poll(106, current, b, since=start)["events"] == keep + back["events"] + latest["events"]
    assert poll(107, current, b, since=latest["cursor"])["events"] == []


@pytest.mark.parametrize("persistent", [False, True])
def test_historical_counters_are_for_inspection_only(database, persistent):
    j = tvfeed.Journal()

    def poll(now, stamp, total, cursor=None, **fields):
        row = {"name":"alpha", "harness":"claude", "extra":{
            "probe_at":stamp, "tokens":total, "commits_today":total, **fields}}
        p = tvfeed.observe(row, dashboard.project_view(row), None, now)
        feed = tvjournal.publish(j, now, cursor, [p], {}, database if persistent else None, {"health":{}}, None, [])
        assert feed["projects"][0]["tokens"] == feed["projects"][0]["commits_today"] == total
        return feed

    start = poll(1003, 100, 100, prs_open=1)
    old = poll(1004, 101, 107, start["cursor"], prs_open=2)
    assert [(e["type"], e["amount"]) for e in old["events"]] == [("pr", 1)]
    first = poll(1005, 1005, 905, old["cursor"], prs_open=2)
    assert first["events"] == []
    next_tick = poll(1006, 1006, 907, first["cursor"], prs_open=2)
    assert [(e["type"], e["amount"], e["probe_at"]) for e in next_tick["events"]] == [
        ("harvest", 2, 1006), ("commit", 2, 1006)]


def test_replay_expires_with_original_probe_even_on_a_fresh_board(database):
    def poll(now, stamp, total, cursor=None):
        p = {"name":"alpha", "probe_at":stamp, "tokens":total, "commits_today":total, "prs_open":total}
        return tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])

    start = poll(995, 99, 3)["cursor"]
    fresh = poll(996, 100, 4, start)
    assert [e["type"] for e in fresh["events"]] == ["harvest", "commit", "pr"]
    assert poll(999, 999, 4, start)["events"] == fresh["events"]
    # Right at the deadline only the unrelated PR and the new deltas remain.
    resumed = poll(1000, 1000, 5, start)
    assert resumed["events"][0] == fresh["events"][2]
    assert resumed["events"][1:] == poll(1001, 1000, 5, fresh["cursor"])["events"]
    assert [e["type"] for e in resumed["events"][1:]] == ["harvest", "commit", "pr"]


def test_expired_probe_cannot_bridge_a_gap_between_good_polls(database):
    def poll(now, stamp, total, cursor=None):
        p = {"name":"alpha", "probe_at":stamp, "tokens":total}
        return tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])

    cursor = poll(999, 100, 100)["cursor"]
    assert poll(1000, 1000, 155, cursor)["events"] == []
    assert poll(1001, 1001, 156, cursor)["events"][0]["amount"] == 1


def test_probe_stamp_is_only_allowed_on_measured_counter_events():
    for kind in ("harvest", "commit"):
        event = {"type":kind, "project":"alpha", "amount":2}
        assert tv.replay({**event, "probe_at":125.5, "details":"discard"}) == {**event, "probe_at":125.5}
        for bad in (True, -1, "125", {}, float("nan"), float("inf"), 2**60):
            assert tv.replay({**event, "probe_at":bad}) == event
    assert tv.replay({"type":"pr", "project":"alpha", "amount":2, "probe_at":100}) == {
        "type":"pr", "project":"alpha", "amount":2}


def test_rejected_expired_probe_keeps_the_newer_counter_baseline(database):
    def poll(now, stamp, total, cursor=None):
        p = {"name":"alpha", "probe_at":stamp, "tokens":total, "commits_today":total}
        return tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])

    start = poll(1000, 1000, 90)
    rejected = poll(1001, 75, 999, start["cursor"])
    assert rejected["projects"] == [{"name":"alpha"}] and not rejected["events"]
    fresh = poll(1002, 1002, 93, rejected["cursor"])
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 3), ("commit", 3)]


@pytest.mark.parametrize("stop,clear", [
    ({"login":"wrong_auth"}, {"login":"ok"}),
    ({"rate_limited":True, "pressure":"empty"}, {"rate_limited":False}),
    ({"pressure":"empty"}, {"pressure":"normal"}),
    ({"provider":"local", "local_available":False}, {"provider":"local", "local_available":True}),
    ({"power":"OFF"}, {"power":"ON"}),
    ({"state":"cold"}, {"state":"active"}),
    ({"state":"imported","parked":True}, {"state":"active","parked":False}),
])
def test_replay_does_not_dispatch_old_pickups_after_a_stop(database, stop, clear):
    def poll(at, total, patch, cursor=None):
        a = {"name":"alpha", "tokens":total, "commits_today":total, "probe_at":at, **patch}
        b = {"name":"beta", "tokens":min(at, 102)}
        return tvjournal.publish(tvfeed.Journal(), at, cursor, [a, b], {}, database, {"health":{}}, None, [])

    start = poll(100, 10, clear)["cursor"]
    poll(101, 12, clear)
    stopped = poll(102, 15, stop, start)
    # The measured increment is still real while operations are blocked.
    assert stopped["projects"][0]["tokens"] == 15
    keep = [e for e in stopped["events"] if e["type"] == "commit" or e["project"] == "beta"]
    assert len(keep) == 4
    resumed = poll(103, 15, clear, start)
    assert [e for e in resumed["events"] if e["type"] in ("harvest", "commit")] == keep
    later = poll(104, 18, clear, start)
    pickups = [e for e in later["events"] if e["type"] == "harvest" and e["project"] == "alpha"]
    assert [e["amount"] for e in pickups] == [3]
    assert pickups[0]["probe_at"] == 104


def test_missing_limit_survives_spend_while_login_is_cut(database):
    def poll(at, total, cursor=None, **fields):
        p = tv.project({"name":"alpha","probe_at":at,"tokens":total,"login_at":at,"limit_at":at,**fields},at)
        return tvjournal.publish(tvfeed.Journal(), at, cursor, [p], {}, database, {"health":{}}, None, [])

    poll(100, 10, login="needs_login", rate_limited=True)
    poll(101, 20, login="needs_login")
    restored = poll(102, 20, login="ok")
    assert restored["projects"][0]["supply_pending"] == ["rate_limit"]
    assert "rate_limited" not in restored["projects"][0]
    cleared = poll(103, 20, restored["cursor"], login="ok", rate_limited=False)
    assert [e["type"] for e in cleared["events"]] == ["limit-cleared"]


@pytest.mark.parametrize("check,stop", [
    ("login", {"login":"needs_login", "login_at":110}),
    ("rate_limit", {"rate_limited":True, "limit_at":110}),
    ("five_hour", {"quota":{"observed_at":110, "five_hour":{"used_percentage":100, "resets_at":180}}}),
    ("local_gpu", {"provider":"local", "local_available":False, "local_at":110}),
])
def test_late_spend_cannot_prove_recovery_from_a_newer_stop(database, check, stop):
    def poll(at, stamp, total, cursor=None, **fields):
        p = tv.project({"name":"alpha", "provider":stop.get("provider","claude"),
                        "probe_at":stamp, "tokens":total, "commits_today":total, **fields}, at)
        feed = tvjournal.publish(tvfeed.Journal(), at, cursor, [p], {}, database, {"health":{}}, None, [])
        expected = {**p, "supply_pending":[check]} if not fields and stamp <= 110 else p
        if check == "five_hour" and "supply_pending" in expected:
            expected["quota_hold_until"] = {"five_hour": 1010}
        assert feed["projects"] == [expected]
        return feed

    poll(110, 100, 10, **stop)
    gap = poll(111, 100, 10)
    late = poll(112, 105, 17, gap["cursor"])
    assert [e["type"] for e in late["events"]] == ["commit"]
    same = poll(113, 110, 19, late["cursor"])
    assert [e["type"] for e in same["events"]] == ["commit"]
    current = poll(114, 114, 21, same["cursor"])
    assert [(e["type"], e["amount"]) for e in current["events"]] == [("harvest", 2), ("commit", 2)]


def test_stop_order_survives_replay_expiry_and_stays_with_the_source(database):
    def poll(now, stamp, total, cursor=None, **fields):
        p = tv.project({"name":"alpha", "provider":"claude", "probe_at":stamp, "tokens":total, **fields}, now)
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])
        assert "_stop_at" not in json.dumps(feed)
        return feed

    first = poll(200, 80, 5, login="wrong_auth", login_at=120, rate_limited=True, limit_at=180)
    # A new journal still needs both measurement clocks. The unrelated
    # local GPU check must not become a stop on this subscription.
    gap = poll(260, 100, 10, first["cursor"])
    assert first["cursor"] != gap["cursor"]
    late = poll(261, 160, 20, gap["cursor"], local_available=False, local_at=260)
    assert not late["events"]
    fresh = poll(262, 181, 25, late["cursor"])
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 5)]
    moved = poll(263, 100, 900, fresh["cursor"], provider="local", local_available=True, local_at=263)
    assert not moved["events"]
    current = poll(264, 101, 903, moved["cursor"], provider="local", local_available=True, local_at=264)
    assert [(e["type"], e["amount"]) for e in current["events"]] == [("harvest", 3)]


def test_new_viewer_gets_only_unresolved_checks_across_workers(database):
    def join(at, **fields):
        project = tv.project({"name":"alpha", "provider":"claude", "harness":"claude",
                              "probe_at":at, "agents":6, "tokens":423, **fields}, at)
        feed = tvjournal.publish(tvfeed.Journal(), at, None, [project], {}, database, {"health":{}}, None, [])
        assert not feed["events"] and "_holds" not in json.dumps(feed)
        return feed["projects"][0]

    stopped = join(100, rate_limited=True, limit_at=100, quota={"observed_at":100,
                   "seven_day":{"used_percentage":100, "resets_at":101}})
    assert stopped["pressure"] == "empty" and "supply_pending" not in stopped
    gap = join(102, runs_on="edge")
    assert gap["supply_pending"] == ["rate_limit", "seven_day"]
    assert not gap.keys() & {"pressure", "rate_limited", "limit_valid_until", "quota", "quota_at"}
    assert join(103, rate_limited=False, limit_at=103)["supply_pending"] == ["seven_day"]
    assert "supply_pending" not in join(104, quota={"observed_at":104,
                                       "seven_day":{"used_percentage":4, "resets_at":500}})
    assert "supply_pending" not in join(105)
    join(106, login="wrong_auth", login_at=106)
    assert join(107, login="unknown")["supply_pending"] == ["login"]
    assert "supply_pending" not in join(108, provider="local")
    assert "supply_pending" not in join(109)


def test_pending_checks_are_journal_only_and_reprojected(database):
    assert tv.project({"supply_pending":["login"], "_holds":["rate_limit"]}) == {}
    assert tv.supply_pending("login") == []
    assert tv.supply_pending({"login": True}) == []
    read(database)
    with closing(sqlite3.connect(str(database.path) + ".tv-cache")) as cache:
        saved = json.loads(cache.execute("select state from replay").fetchone()[0])
        saved["projects"][0]["_holds"] = ["seven_day", "private.example", "login", "login", {}, None]
        with cache:
            cache.execute("update replay set state=?", (json.dumps(saved),))
    result = read(database, at=101)
    assert result["projects"] == [{"name":"alpha", "tokens":1, "supply_pending":["login", "seven_day"],
                                   "quota_hold_until":{"seven_day":1001}}]
    assert "private" not in json.dumps(result)


def test_partial_balance_cannot_restart_a_crew_after_the_replay_expires(database):
    def join(now, **windows):
        p = tv.project({"name":"alpha", "quota":{"observed_at":now, **windows}}, now)
        feed = tvjournal.publish(tvfeed.Journal(), now, None, [p], {}, database, {"health":{}}, None, [])
        assert not feed["events"]
        return feed["projects"][0]

    join(100, five_hour={"used_percentage":100, "resets_at":130})
    assert join(160, seven_day={"used_percentage":8, "resets_at":500}) == {
        "name":"alpha", "supply_pending":["five_hour"], "quota_hold_until":{"five_hour":1000}}
    assert join(161, five_hour={"used_percentage":4, "resets_at":500})["pressure"] == "normal"
    join(162, five_hour={"used_percentage":100, "resets_at":500})
    assert join(162 + tv.READING_TTL + 1) == {"name":"alpha"}


@pytest.mark.parametrize("first,second", [("five_hour","seven_day"), ("seven_day","five_hour")])
@pytest.mark.parametrize("sibling_reported", [False, True])
def test_exhausted_windows_can_recover_on_different_polls(database, first, second, sibling_reported):
    cursor = None

    def poll(now, windows, **fields):
        nonlocal cursor
        quota = {"observed_at":now, **windows}
        project = tv.project({"name":"alpha", "quota":quota, "tokens":42, **fields}, now)
        original = json.dumps(project)
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [project], {}, database, {"health":{}}, None, [])
        assert json.dumps(project) == original
        cursor = feed["cursor"]
        return feed["projects"][0], [e["type"] for e in feed["events"]]

    empty = {"used_percentage":100, "resets_at":104}
    restored = {"used_percentage":8, "resets_at":500}
    poll(100, {first:empty, second:empty})
    windows = {first:restored}
    if sibling_reported:
        windows[second] = {**empty, "resets_at":106}
    partial, events = poll(105, windows)
    assert not events
    gap = {"name":"alpha", "tokens":42, "supply_pending":[second], "quota_clear_until":{first:500},
           "quota_hold_until":{second:1005 if sibling_reported else 1000}}
    if sibling_reported:
        assert partial["pressure"] == "empty" and "quota_clear_until" not in partial
    else:
        assert partial == gap
    assert poll(106, {}) == (gap, [])
    # The later board must work even for a viewer that skipped the partial poll.
    complete, events = poll(107, {second:restored})
    assert events == ["quota-reset"]
    assert "supply_pending" not in complete and complete["quota_clear_until"] == {first:500}
    assert complete["quota"] == {second:{**restored, "level":"normal"}} and complete["pressure"] == "normal"
    assert poll(108, {second:restored})[1] == []
    blocked, events = poll(109, {first:{**empty, "resets_at":600}})
    assert events == ["tokens-empty"] and "quota_clear_until" not in blocked
    assert poll(110, {}) == ({"name":"alpha","tokens":42,"supply_pending":[first],"quota_hold_until":{first:1009}}, [])


def test_hidden_quota_clearance_respects_order_expiry_and_source(database):
    def poll(now, at, **fields):
        windows = {key:{"used_percentage":fields.pop(key), "resets_at":4000}
                   for key in ("five_hour","seven_day") if key in fields}
        project = tv.project({"name":"alpha", "quota":{"observed_at":at, **windows}, **fields}, now)
        result = tvjournal.publish(tvfeed.Journal(), now, None, [project], {}, database, {"health":{}}, None, [])
        return result["projects"][0]

    poll(1000, 1000, five_hour=100, seven_day=100)
    late = poll(1001, 999, five_hour=12)
    assert late == {"name":"alpha","supply_pending":["five_hour","seven_day"],
                    "quota_hold_until":{"five_hour":1900,"seven_day":1900}}
    first = poll(1002, 1002, five_hour=12, probe_at=200)
    assert first["quota_clear_until"] == {"five_hour":1100}
    # A new event epoch cannot renew the first reading's VM clock.
    assert poll(1099, 1099)["quota_clear_until"] == {"five_hour":1100}
    assert "quota_clear_until" not in poll(1100, 1100)
    poll(1101, 1101, five_hour=100, seven_day=100)
    second = poll(1103, 1102, seven_day=10)
    assert second["quota_clear_until"] == {"seven_day":1102 + tv.READING_TTL}
    assert "quota_clear_until" not in poll(1104, 1104, provider="local")
    assert poll(1105, 1105) == {"name":"alpha"}


def test_hidden_quota_deadlines_are_journal_only_and_whitelisted(database):
    assert tv.project({"quota_clear_until":{"five_hour":120}}) == {}
    read(database)
    with closing(sqlite3.connect(str(database.path) + ".tv-cache")) as cache:
        saved = json.loads(cache.execute("select state from replay").fetchone()[0])
        saved["projects"][0]["quota_clear_until"] = {"private.example":150, "five_hour":"raw", "seven_day":3000}
        with cache:
            cache.execute("update replay set state=?", (json.dumps(saved),))
    assert read(database, at=101)["projects"] == [{"name":"alpha", "tokens":1}]


@pytest.mark.parametrize("dry,live", [("five_hour", "seven_day"), ("seven_day", "five_hour")])
@pytest.mark.parametrize("delay", [1, 60])
@pytest.mark.parametrize("with_balance", [True, False])
def test_fresh_spend_retires_only_the_missing_exhausted_window(database, dry, live, delay, with_balance):
    cursor = None

    def poll(now, total, windows=None):
        nonlocal cursor
        p = tv.project({"name":"alpha", "provider":"claude", "probe_at":now, "tokens":total,
                        "quota":{"observed_at":now, **(windows or {})}}, now)
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health":{}}, None, [])
        cursor = feed["cursor"]
        return feed["projects"][0], [(e["type"], e.get("amount")) for e in feed["events"]]

    at = 101 + delay
    exhausted = {"used_percentage":100, "resets_at":101}
    low = {"used_percentage":88, "resets_at":at+4}
    critical = {"used_percentage":98, "resets_at":at+4}
    poll(100, 40, {dry:exhausted})
    # A new event epoch keeps the hold even though it drops the old balance.
    gap, events = poll(at, 40, {live:low})
    assert gap["supply_pending"] == [dry] and "quota" not in gap and not events
    # A new probe has measured actual work. It proves the hold cleared,
    # but cannot provide a balance for either missing window.
    resumed, events = poll(at+1, 47, {live:low} if with_balance else None)
    assert events == [("harvest", 7)] and "supply_pending" not in resumed
    if with_balance:
        assert resumed["quota"] == {live:{**low, "level":"low"}}
    else:
        assert not resumed.keys() & {"pressure", "quota", "quota_at"}
    again, events = poll(at+2, 47, {live:low})
    assert again["pressure"] == "low" and not events
    warning, events = poll(at+3, 47, {live:critical})
    assert warning["quota"] == {live:{**critical, "level":"critical"}}
    assert events == [("tokens-critical", None)]
    # The retired zero must not suppress a real rollover of the other window.
    fresh, events = poll(at+4, 47, {live:{"used_percentage":2, "resets_at":1200}})
    assert fresh["pressure"] == "normal" and events == [("quota-reset", None)]
    blocked, events = poll(at+5, 47, {dry:{**exhausted, "resets_at":1400}})
    assert blocked["pressure"] == "empty" and events == [("tokens-empty", None)]
    assert poll(at+6, 47, {live:{**low, "resets_at":1200}})[0]["supply_pending"] == [dry]


def test_late_or_blocked_spend_keeps_the_other_quota_hidden(database):
    def poll(now, probe, total, **fields):
        p = tv.project({"name":"alpha", "tokens":total, "probe_at":probe, "limit_at":now,
                        "quota":{"observed_at":now, "seven_day":{"used_percentage":96, "resets_at":500}},
                        **fields}, now)
        return tvjournal.publish(tvfeed.Journal(), now, None, [p], {}, database, {"health":{}}, None, [])["projects"][0]

    poll(100, 95, 40, quota={"observed_at":100, "five_hour":{"used_percentage":100, "resets_at":101}})
    late = poll(102, 100, 42)
    blocked = poll(103, 103, 45, rate_limited=True)
    cleared = poll(104, 104, 45, rate_limited=False)
    for row in (late, blocked, cleared):
        assert row["supply_pending"] == ["five_hour"]
        assert "quota" not in row and "quota_at" not in row
    assert blocked["pressure"] == "empty"
    assert "pressure" not in late and "pressure" not in cleared
    fresh = poll(105, 105, 46)
    assert fresh["pressure"] == "critical" and "supply_pending" not in fresh
    assert set(fresh["quota"]) == {"seven_day"}


def test_spend_does_not_erase_evidence_of_a_later_measured_refill(database):
    cursor = None

    def poll(now, total, used=None, reset=None):
        nonlocal cursor
        p = {"name":"alpha", "probe_at":now, "tokens":total}
        if used is not None:
            p["quota"] = {"observed_at":now, "five_hour":{"used_percentage":used, "resets_at":reset}}
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [tv.project(p, now)], {}, database, {"health":{}}, None, [])
        cursor = feed["cursor"]
        return [e["type"] for e in feed["events"]]

    assert poll(100, 40, 100, 102) == []
    assert poll(103, 47) == ["harvest"]
    assert poll(104, 47, 3, 500) == ["quota-reset"]
    assert poll(105, 47, 3, 500) == []


def test_feed_clamps_clock_step_without_losing_replay(database, monkeypatch):
    import time

    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    now = [time.time()]
    monkeypatch.setattr(time, "time", lambda: now[0])
    app = dashboard.build_app(str(database.path), pipeline_collect=lambda row, prev: None)
    with TestClient(app) as client:
        def feed(cursor=None):
            response = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
            assert response.status_code == 200
            return response.json()

        cursor = feed()["cursor"]
        now[0] += 10
        database.update("alpha", extra={"tokens": 22})
        first = feed(cursor)
        assert [e["amount"] for e in first["events"]] == [2]
        high = now[0]
        now[0] -= 30
        database.update("alpha", extra={"tokens": 25})
        second = feed(first["cursor"])
        assert [e["amount"] for e in second["events"]] == [3]
        now[0] += 5
        assert feed(cursor)["events"] == first["events"] + second["events"]
        # While replay time is pinned, an older worker still cannot lower
        # the baseline and cause the next poll to dispatch a duplicate pickup.
        with pytest.raises(tvjournal.Behind):
            read(database, second["cursor"], at=now[0] - 3, amount=22)
        assert feed(second["cursor"])["events"] == []
        with closing(sqlite3.connect(str(database.path) + ".tv-cache")) as cache:
            observed, saved = cache.execute("SELECT observed, state FROM replay").fetchone()
            assert observed == high
            assert [stamp for stamp, _ in json.loads(saved)["events"]] == [high, high]
        now[0] = high + 1
        assert feed(second["cursor"])["events"] == []
        now[0] += tvjournal.TTL
        assert feed(cursor)["events"] == []


@pytest.fixture(params=["disk", "read-only", "broken", "demo"])
def replay_feed(request, database, monkeypatch):
    """Exercise each storage route with the same viewer and observation clock."""
    if request.param == "read-only":
        original = tvjournal.os.open

        def deny(path, *args, **kwargs):
            if path == database.path.with_name("lab.db.tv-cache"):
                raise PermissionError
            return original(path, *args, **kwargs)

        monkeypatch.setattr(tvjournal.os, "open", deny)
    elif request.param == "broken":
        database.path.with_name("lab.db.tv-cache").write_bytes(b"bad cache")
    reg = None if request.param == "demo" else database
    journal = tvfeed.Journal()

    def poll(now, tokens, cursor=None, **checks):
        p = tv.project({"name": "alpha", "probe_at": now, "tokens": tokens, **checks}, now)
        return tvjournal.publish(journal, now, cursor, [p], {}, reg, {"health": {}}, None, [])
    return poll


def test_replay_drops_old_pickups_while_other_viewers_poll(replay_feed):
    start = replay_feed(100, 20)["cursor"]
    pickup = replay_feed(101, 24, start)
    assert [e["amount"] for e in pickup["events"]] == [4]
    # At the boundary the original event is still valid. A viewer past
    # that slot must start quietly, even with a newer event in the ring.
    assert replay_feed(146, 24, start)["events"] == pickup["events"]
    assert replay_feed(147, 27, start)["events"] == []
    latest = replay_feed(148, 27, pickup["cursor"])
    assert [e["amount"] for e in latest["events"]] == [3]


def test_reconnect_keeps_the_stop_but_never_compares_across_an_outage(replay_feed):
    first = replay_feed(100, 20, rate_limited=True, limit_at=100)
    # A delayed healthy check and a higher total cannot confirm recovery.
    back = replay_feed(146, 75, first["cursor"], rate_limited=False, limit_at=99)
    assert back["events"] == [] and back["cursor"].endswith(".0")
    assert back["cursor"] != first["cursor"]
    assert back["projects"][0]["supply_pending"] == ["rate_limit"]
    assert "rate_limited" not in back["projects"][0]
    fresh = replay_feed(147, 78, back["cursor"])
    assert "supply_pending" not in fresh["projects"][0]
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 3)]


def test_replay_rejects_late_workers_during_a_clock_correction(replay_feed, monkeypatch):
    start = replay_feed(100, 20)["cursor"]
    pickup = replay_feed(110, 24, start)
    # The replay clock stays pinned at 110. Project readings are still
    # ordered by probe time, so an earlier counter cannot set a new baseline.
    monkeypatch.setattr(tvjournal.time, "time", lambda: 97)
    back = replay_feed(96, 90, start)
    # The order remains in the journal but its probe is now in the future.
    assert back["cursor"] == pickup["cursor"] and back["events"] == []
    assert "tokens" not in back["projects"][0]
    with pytest.raises(tvjournal.Behind):
        replay_feed(95, 95, start)
    monkeypatch.setattr(tvjournal.time, "time", lambda: 111)
    assert replay_feed(110, 24, start)["events"] == pickup["events"]
    new = replay_feed(111, 27, back["cursor"])
    assert [e["amount"] for e in new["events"]] == [3]


def test_replay_forgets_unresolved_checks_after_the_reading_window(replay_feed):
    first = replay_feed(100, 20, rate_limited=True, limit_at=100)
    quiet = replay_feed(101 + tv.READING_TTL, 20, first["cursor"])
    assert quiet["events"] == []
    assert "supply_pending" not in quiet["projects"][0]


def test_local_refinery_recovery_and_replay(database):
    def poll(at, available, cursor=None, *, provider="local", stamp=None):
        attrs = {"name": "alpha", "provider": provider, "harness": "opencode", "tokens": 90}
        if available is not None:
            attrs.update(local_available=available, local_at=stamp if stamp is not None else at)
        p = tv.project(attrs, at)
        return tvjournal.publish(tvfeed.Journal(), at, cursor, [p], {}, database, {"health": {}}, None, [])

    start = poll(100, True)["cursor"]
    stopped = poll(101, False, start)
    event, = stopped["events"]
    assert event == {"id": stopped["cursor"], "project": "alpha", "type": "local-unavailable"}
    assert poll(102, False, start)["events"] == [event]
    # Monitor loss and out-of-order success must silence the report without releasing the crew.
    for gap in (poll(103, None, start), poll(104, True, start, stamp=100)):
        assert not gap["events"]
        assert gap["projects"][0]["supply_pending"] == ["local_gpu"]
    restored = poll(105, True, start)
    assert restored["events"] == [{"id": restored["cursor"], "project": "alpha", "type": "local-restored"}]
    assert not poll(106, True, restored["cursor"])["events"]
    # A delayed viewer sees only the current transition, even after two cycles.
    latest = poll(107, False, start)
    assert [e["type"] for e in latest["events"]] == ["local-unavailable"]
    assert not poll(108, False, start, provider="openai")["events"]
    assert not poll(109, False, start)["events"]
    assert not poll(110, None, start)["events"]
    assert not poll(111, False, start)["events"]


@pytest.mark.parametrize("kind", ["local-unavailable", "local-restored"])
def test_refinery_events_use_only_the_existing_public_project_slug(kind):
    event = {"type": kind, "project": "forge"}
    assert tv.replay({**event, "local_at": 101, "detail": "private.example", "provider": "local"}) == event
    with pytest.raises(ValueError):
        tv.event(kind, "private.example")


@pytest.mark.parametrize("gap", [1, tvjournal.TTL + 1])
def test_disputed_checks_wait_for_a_new_sample_across_workers(database, gap):
    cursor = None

    def poll(now, **fields):
        nonlocal cursor
        p = tv.project({"name": "alpha", "provider": "claude", "probe_at": now, "tokens": 40,
                        "quota": {"observed_at": now, "five_hour": {"used_percentage": 88, "resets_at": 800}},
                        **fields}, now, (25, 15))
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health": {}}, None, [],
                                 quota_thresholds=(25, 15))
        cursor = feed["cursor"]
        assert "_check_values" not in json.dumps(feed)
        return feed["projects"][0], [e["type"] for e in feed["events"]]

    original = dict(rate_limited=False, limit_at=100, login="needs_login", login_at=100)
    opposite = dict(rate_limited=True, limit_at=100, login="ok", login_at=100)
    poll(100, **original)
    repeat, events = poll(101, **original)
    assert repeat["rate_limited"] is False and repeat["login"] == "needs_login" and not events
    poll(102)
    # Neither version can resolve a tie, even after a new event epoch.
    for i, fields in enumerate([opposite, original, opposite]):
        now = 102 + gap + i * gap
        row, events = poll(now, **fields)
        assert not events and row["supply_pending"] == ["login"]
        assert not row.keys() & {"login", "login_valid_until", "rate_limited", "limit_valid_until"}
        assert row["pressure"] == "critical" and row["quota_at"] == row["probe_at"] == now
    row, events = poll(now+1, **{**original, "limit_at": 101})
    assert row["rate_limited"] is False and row["supply_pending"] == ["login"] and not events
    row, events = poll(now+2, login="ok", login_at=101, limit_at=101, rate_limited=False)
    assert row["login"] == "ok" and "supply_pending" not in row and not events
    # A different source has its own ordering history.
    row, events = poll(now+3, provider="openai", **opposite)
    assert row["rate_limited"] is True and row["pressure"] == "empty" and not events


@pytest.mark.parametrize("persistent", [False, True])
@pytest.mark.parametrize("conflict", [0, 925])
def test_repeated_probe_cannot_release_crew_or_replace_counters(database, persistent, conflict):
    journal = tvfeed.Journal()

    def poll(now, stamp, total, cursor=None, **extra):
        row = {"name": "alpha", "harness": "claude", "extra": {
            "provider": "local", "agents": 4, "probe_at": stamp, "tokens": total,
            "tokens_today": 25, "commits_today": 2, "tokens_per_minute": 3, **extra}}
        p = tvfeed.observe(row, dashboard.project_view(row), None, now)
        feed = tvjournal.publish(tvfeed.Journal() if persistent else journal, now, cursor, [p], {},
                                 database if persistent else None, {"health": {}}, None, [])
        return feed["projects"][0], feed["cursor"], [(e["type"], e["amount"]) for e in feed["events"]]

    # An outage precedes a baseline probe. Its repeated timestamp is later
    # than the stop, but it cannot also be evidence that work resumed.
    _, start, _ = poll(100, 100, 425, local_at=99, local_available=False)
    for now in (101, 102):
        row, cursor, events = poll(now, 100, conflict, start, tokens_today=conflict, commits_today=conflict)
        assert cursor == start and events == []
        assert row["supply_pending"] == ["local_gpu"]
        assert row["agents"] == 4 and row["probe_at"] == 100
        assert not row.keys() & {"tokens", "tokens_today", "tokens_per_minute", "commits_today"}
    # A late packet must not undo the comparison baseline either.
    assert poll(103, 97, 630, start)[2] == []
    partial, _, events = poll(104, 100, 425, start, commits_today=9)
    assert not events and "commits_today" not in partial
    assert partial["tokens"] == 425 and partial["tokens_today"] == 25 and partial["tokens_per_minute"] == 3
    fresh, cursor, events = poll(105, 105, 432, start, tokens_today=32, commits_today=3)
    assert "supply_pending" not in fresh and events == [("harvest", 7), ("commit", 1)]
    # A delayed viewer gets the true deltas once. The tied correction neither
    # appends another trip nor erases the first one from the replay.
    tied, again, replay = poll(106, 105, 900, start, tokens_today=32, commits_today=3)
    assert "tokens" not in tied and tied["commits_today"] == 3
    assert again == cursor and replay == events
    assert poll(107, 107, 434, cursor, tokens_today=34, commits_today=3)[2] == [("harvest", 2)]


@pytest.mark.parametrize("dry,other", [("five_hour", "seven_day"), ("seven_day", "five_hour")])
@pytest.mark.parametrize("gap", [1, tvjournal.TTL + 1])
def test_tied_quota_cannot_restart_a_waiting_crew(database, dry, other, gap):
    cursor = None

    def poll(now, stamp, **windows):
        nonlocal cursor
        p = tv.project({"name": "alpha", "probe_at": now, "tokens": 425,
                        "quota": {"observed_at": stamp, **windows}}, now)
        original = json.dumps(p)
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health": {}}, None, [])
        assert json.dumps(p) == original and "_quota_checks" not in json.dumps(feed)
        cursor = feed["cursor"]
        return feed["projects"][0], [e["type"] for e in feed["events"]]

    empty = {"used_percentage": 100, "resets_at": 500}
    healthy = {"used_percentage": 20, "resets_at": 1000}
    refill = {"used_percentage": 2, "resets_at": 800}
    assert poll(100, 100, **{dry: empty})[0]["pressure"] == "empty"
    # A gap, worker change or new replay epoch cannot turn a conflicting
    # balance into evidence of a refill. Neither version resolves the tie.
    poll(101, 101)
    for i, window in enumerate([refill, empty, refill]):
        now = 101 + gap + i
        row, events = poll(now, 100, **{dry: window, other: healthy})
        assert not events and row["supply_pending"] == [dry]
        assert not row.keys() & {"quota", "pressure", "quota_at", "quota_clear_until"}
        assert row["tokens"] == 425 and row["probe_at"] == now
    row, events = poll(now+1, now+1, **{dry: refill, other: healthy})
    assert row["pressure"] == "normal" and "supply_pending" not in row
    # Long outages intentionally discard the previous event baseline.
    assert events == (["quota-reset"] if gap == 1 else [])
    assert poll(now+2, now+1, **{dry: refill, other: healthy})[1] == []


@pytest.mark.parametrize("change", [{"used_percentage": 100}, {"resets_at": 900}])
def test_quota_conflict_is_scoped_to_window_and_source(database, change):
    cursor = None

    def poll(now, windows, thresholds=(35, 15), **fields):
        nonlocal cursor
        p = tv.project({"name": "alpha", "quota": {"observed_at": 100, **windows}, **fields}, now, thresholds)
        feed = tvjournal.publish(tvfeed.Journal(), now, cursor, [p], {}, database, {"health": {}}, None, [],
                                 quota_thresholds=thresholds)
        cursor = feed["cursor"]
        return feed["projects"][0], [e["type"] for e in feed["events"]]

    first = {"used_percentage": 30, "resets_at": 500}
    weekly = {"used_percentage": 72, "resets_at": 2000}
    poll(100, {"five_hour": first}, (20, 5))
    # Adding a sibling is valid. A threshold change is not a different sample.
    both = {"five_hour": first, "seven_day": weekly}
    assert set(poll(101, both)[0]["quota"]) == set(both)
    tied = {**both, "five_hour": {**first, **change}}
    row, events = poll(102, tied)
    assert not events and row["pressure"] == "low"
    assert row["quota"] == {"seven_day": {**weekly, "level": "low"}}
    limited, events = poll(103, tied, rate_limited=True, limit_at=103)
    assert limited["pressure"] == "empty" and events == ["tokens-empty"]
    assert set(limited["quota"]) == {"seven_day"}
    poll(104, {}, provider="local")
    assert set(poll(105, tied)[0]["quota"]) == set(tied)


def test_tied_partial_refill_withdraws_its_cached_clearance(database):
    def poll(now, stamp, **windows):
        p = tv.project({"name": "alpha", "quota": {"observed_at": stamp, **windows}}, now)
        feed = tvjournal.publish(tvfeed.Journal(), now, None, [p], {}, database, {"health": {}}, None, [])
        return feed["projects"][0]

    empty = {"used_percentage": 100, "resets_at": 400}
    healthy = {"used_percentage": 4, "resets_at": 800}
    poll(100, 100, five_hour=empty, seven_day=empty)
    assert poll(101, 101, five_hour=healthy)["quota_clear_until"] == {"five_hour": 800}
    disputed = poll(102, 101, five_hour=empty)
    assert disputed == {"name": "alpha", "supply_pending": ["five_hour", "seven_day"],
                        "quota_hold_until": {"five_hour": 1000, "seven_day": 1000}}
    # A viewer joining after the weekly recovery should still wait for
    # the disputed five-hour check, even after a fresh event epoch.
    waiting = poll(160, 160, seven_day=healthy)
    assert waiting == {"name": "alpha", "supply_pending": ["five_hour"], "quota_clear_until": {"seven_day": 800},
                       "quota_hold_until": {"five_hour": 1000}}
    ready = poll(161, 161, five_hour=healthy)
    assert ready["pressure"] == "normal" and "supply_pending" not in ready


@pytest.mark.parametrize("stamp", [96, None])
def test_clock_step_keeps_last_verified_probe_until_the_next_sample(replay_feed, monkeypatch, stamp):
    start = replay_feed(100, 20, commits_today=1)
    good = replay_feed(110, 24, start["cursor"], commits_today=2)
    # The VM may report an earlier timestamp or the dashboard may hide a
    # now-future reading. Neither is evidence of a reset or a new total.
    monkeypatch.setattr(tvjournal.time, "time", lambda: 96)
    back = replay_feed(96, 900, good["cursor"], probe_at=stamp, commits_today=99)
    assert back["events"] == [] and back["projects"] == [{"name": "alpha"}]
    # The original sample is never repeated. Count only the unreported work.
    monkeypatch.setattr(tvjournal.time, "time", lambda: 111)
    fresh = replay_feed(111, 27, back["cursor"], commits_today=3)
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 3), ("commit", 1)]
    assert replay_feed(112, 27, fresh["cursor"], commits_today=3)["events"] == []


def test_clock_step_cannot_carry_a_probe_across_a_source_change_or_outage(replay_feed, monkeypatch):
    first = replay_feed(110, 24, provider="claude")
    monkeypatch.setattr(tvjournal.time, "time", lambda: 96)
    changed = replay_feed(96, 90, first["cursor"], provider="local")
    assert changed["projects"][0]["tokens"] == 90 and changed["events"] == []
    monkeypatch.setattr(tvjournal.time, "time", lambda: 111)
    fresh = replay_feed(111, 92, changed["cursor"], provider="local")
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 2)]
    monkeypatch.setattr(tvjournal.time, "time", lambda: 98)
    back = replay_feed(98, 999, fresh["cursor"], provider="local")
    resumed = replay_feed(112 + tvjournal.TTL, 104, back["cursor"], provider="local")
    assert resumed["events"] == [] and resumed["cursor"] != back["cursor"]


@pytest.mark.parametrize("key,stamp", [
    *(("_stop_at", stamp) for stamp in ("invalid", [], None, True, -1, 101)),
    ("_hold_until", []), ("_hold_until", {"five_hour": True}),
    ("_hold_until", {"seven_day": 1001}), ("_hold_until", {"private.example": 120}),
])
def test_invalid_cached_stop_clock_restarts_quietly(database, key, stamp):
    start = read(database, at=100, amount=20)
    with closing(sqlite3.connect(str(database.path) + ".tv-cache")) as cache:
        saved = json.loads(cache.execute("select state from replay").fetchone()[0])
        saved["projects"][0][key] = stamp
        with cache:
            cache.execute("update replay set state=?", (json.dumps(saved),))
    # A bad comparison must neither crash the poll nor dispatch a truck.
    back = read(database, start["cursor"], at=101, amount=25)
    assert back["events"] == [] and back["cursor"] != start["cursor"]
    assert back["projects"] == [{"name": "alpha", "tokens": 25}]
    resumed = read(database, back["cursor"], at=102, amount=26)
    assert [(e["type"], e["amount"]) for e in resumed["events"]] == [("harvest", 1)]


@pytest.mark.parametrize("provider,status,clock,hold,stopped", [
    ("claude", "rate_limited", "limit_at", "rate_limit", True),
    ("local", "local_available", "local_at", "local_gpu", False),
])
def test_idle_project_can_clear_after_a_missing_supply_reading(replay_feed, provider, status, clock, hold, stopped):
    site = {"provider": provider, "agents": 0}
    first = replay_feed(100, 20, **site, **{status: stopped, clock: 100})
    pending = replay_feed(101, 20, first["cursor"], **site)
    assert pending["projects"][0]["supply_pending"] == [hold]
    # A new viewer joins after the event history expires. An explicit
    # healthy reading can clear the hold with no new spend or pickup.
    now = 102 + tvjournal.TTL
    ready = replay_feed(now, 20, pending["cursor"], **site, **{status: not stopped, clock: now})
    assert ready["projects"][0][status] is not stopped
    assert "supply_pending" not in ready["projects"][0] and ready["events"] == []


@pytest.mark.parametrize("missing,other", [("five_hour", "seven_day"), ("seven_day", "five_hour")])
def test_idle_quota_hold_expires_despite_continuous_sibling_polls(replay_feed, missing, other):
    empty = {"used_percentage": 100, "resets_at": 2000}
    healthy = {"used_percentage": 20, "resets_at": 3000}
    stop = replay_feed(100, 20, agents=0, quota={"observed_at": 100, missing: empty})
    cursor = stop["cursor"]
    for now in range(101, 100 + tv.READING_TTL, 30):
        gap = replay_feed(now, 20, cursor, agents=0, quota={"observed_at": now, other: healthy})
        assert gap["projects"][0]["supply_pending"] == [missing] and not gap["events"]
    end = 100 + tv.READING_TTL
    expired = replay_feed(end, 20, cursor, agents=0, quota={"observed_at": end, other: healthy})
    row, = expired["projects"]
    assert "supply_pending" not in row and set(row["quota"]) == {other}
    assert expired["events"] == [] and expired["cursor"] == cursor
    # A long-retired zero must not turn a new baseline into a reset bulletin.
    fresh = replay_feed(end+1, 20, cursor, agents=0, quota={"observed_at": end+1, missing: healthy})
    assert fresh["events"] == []


def test_idle_quota_deadlines_follow_independent_failure_times(replay_feed):
    empty = {"used_percentage": 100, "resets_at": 5000}
    replay_feed(100, 20, quota={"observed_at": 100, "five_hour": empty, "seven_day": empty})
    replay_feed(140, 20, quota={"observed_at": 140, "seven_day": empty})
    # Cross an event epoch, then join while both windows are still missing.
    gap = replay_feed(999, 20)
    assert gap["projects"][0]["quota_hold_until"] == {"five_hour": 1000, "seven_day": 1040}
    weekly = replay_feed(1000, 20, gap["cursor"], rate_limited=True, limit_at=1000)
    assert weekly["projects"][0]["supply_pending"] == ["seven_day"]
    assert weekly["projects"][0]["quota_hold_until"] == {"seven_day": 1040}
    end = replay_feed(1040, 20, weekly["cursor"], rate_limited=True, limit_at=1040)
    assert end["projects"][0]["pressure"] == "empty"
    assert not end["projects"][0].keys() & {"supply_pending", "quota_hold_until", "quota"}
    assert not end["events"]


def test_quota_hold_deadlines_are_journal_only_and_bounded():
    raw = {"five_hour": 120, "seven_day": 9000, "private.example": 200}
    keys = list(raw)
    assert tv.project({"quota_hold_until": raw, "_hold_until": raw}) == {}
    assert tv.quota_hold_until(raw, keys, 100) == {"five_hour": 120}
    assert tv.quota_hold_until(raw, ["seven_day"], 100) == {}
    assert tv.quota_hold_until(raw, keys, 120) == {}
    assert tv.quota_hold_until({"five_hour": True, "seven_day": "raw"}, keys, 100) == {}


def test_cloud_replay_keeps_only_the_current_interruption(replay_feed):
    start = replay_feed(100, 20, login="ok", login_at=100, limit_at=100, rate_limited=False)["cursor"]

    def poll(at, stopped):
        return replay_feed(at, 20, start, login="needs_login" if stopped else "ok", login_at=at,
                           limit_at=at, rate_limited=stopped)

    first = poll(101, True)
    assert [e["type"] for e in first["events"]] == ["login", "tokens-empty"]
    assert poll(102, True)["events"] == first["events"]
    clear = poll(103, False)
    assert [e["type"] for e in clear["events"]] == ["login-restored", "limit-cleared"]
    again = poll(104, True)
    assert [e["type"] for e in again["events"]] == ["login", "tokens-empty"]
    assert {e["id"] for e in first["events"]}.isdisjoint(e["id"] for e in again["events"])
    latest = poll(105, False)
    assert [e["type"] for e in latest["events"]] == ["login-restored", "limit-cleared"]
    assert latest["cursor"].endswith(".8")
    # Missing reports withdraw the speech, including from earlier cursors.
    gap = replay_feed(106, 20, start)
    assert gap["events"] == [] and gap["cursor"] == latest["cursor"]
    assert poll(107, False)["events"] == []


def test_quota_replay_cannot_move_a_warning_to_a_different_window(replay_feed):
    def window(used, reset):
        return {"used_percentage": used, "resets_at": reset}

    def poll(at, short, weekly, cursor=None, **fields):
        quota = {"observed_at": at, "five_hour": window(short, 500), "seven_day": window(weekly, 800)}
        return replay_feed(at, 20, cursor, quota=quota, **fields)

    start = poll(100, 10, 20)["cursor"]
    warning = poll(101, 99, 20, start)
    assert [e["type"] for e in warning["events"]] == ["tokens-critical"]
    assert poll(102, 99, 21, start)["events"] == warning["events"]
    assert poll(103, 98, 99, start)["events"] == []
    assert poll(104, 99, 20, start)["events"] == []
    dry = poll(105, 100, 20, start)
    assert [e["type"] for e in dry["events"]] == ["tokens-empty"]
    # Same colour, different reason. A rate limit must not borrow the quota alarm.
    assert poll(106, 100, 20, start, rate_limited=True, limit_at=106)["events"] == []


def test_replayed_refill_needs_continuous_evidence_across_workers(database):
    def poll(at, used, reset, cursor=None, login="ok"):
        quota = {"observed_at": at, "five_hour": {"used_percentage": used, "resets_at": reset}}
        a = tv.project({"name": "alpha", "login": login, "login_at": at, "quota": quota if used is not None else None}, at)
        b = tv.project({"name": "beta", "tokens": min(at, 101), "probe_at": at}, at)
        return tvjournal.publish(tvfeed.Journal(), at, cursor, [a, b], {}, database, {"health": {}}, None, [])

    start = poll(100, 96, 110)["cursor"]
    reset = poll(101, 4, 600, start, "renew_soon")
    assert [e["type"] for e in reset["events"]] == ["login-expiring", "quota-reset", "harvest"]
    login, refill, pickup = reset["events"]
    assert poll(102, 5, 600, start, "renew_soon")["events"] == reset["events"]
    gap = poll(103, None, 600, start, "renew_soon")
    assert gap["events"] == [login, pickup] and gap["cursor"] == reset["cursor"]
    assert poll(104, 5, 600, start, "renew_soon")["events"] == [login, pickup]
    assert poll(105, 5, 600, refill["id"], "renew_soon")["events"] == [pickup]
    # A different allocation replaces the earlier report without renumbering the pickup.
    fresh = poll(106, 1, 900, start, "renew_soon")
    assert fresh["events"][:2] == [login, pickup]
    assert fresh["events"][2:] == [{"id": fresh["cursor"], "type": "quota-reset", "project": "alpha"}]
    assert poll(107, 1, 900, fresh["cursor"], "renew_soon")["events"] == []


def test_bad_cached_display_window_restarts_quietly(database):
    def poll(at, used, cursor=None):
        quota = {"observed_at": at, "five_hour": {"used_percentage": used, "resets_at": 500}}
        p = tv.project({"name": "alpha", "quota": quota}, at)
        return tvjournal.publish(tvfeed.Journal(), at, cursor, [p], {}, database, {"health": {}}, None, [])

    start = poll(100, 10)["cursor"]
    assert poll(101, 99, start)["events"]
    with closing(sqlite3.connect(database.path.with_name("lab.db.tv-cache"))) as cache:
        state = json.loads(cache.execute("select state from replay").fetchone()[0])
        state["projects"][0]["quota"]["five_hour"] = "invalid"
        with cache:
            cache.execute("update replay set state=?", (json.dumps(state),))
    fresh = poll(102, 99, start)
    assert fresh["events"] == [] and fresh["cursor"].endswith(".0")
    assert fresh["projects"][0]["pressure"] == "critical"


@pytest.mark.parametrize("provider,field,clock,failed", [
    ("claude", "rate_limited", "limit_at", True),
    ("local", "local_available", "local_at", False),
    ("claude", "login", "login_at", "needs_login"),
])
def test_already_expired_stop_never_creates_standby(replay_feed, provider, field, clock, failed):
    now = 100 + tv.READING_TTL
    first = replay_feed(now, 20, provider=provider, **{field: failed, clock: 100})
    assert field not in first["projects"][0]
    gap = replay_feed(now+1, 20, first["cursor"], provider=provider)
    assert "supply_pending" not in gap["projects"][0]
    fresh = replay_feed(now+2, 23, gap["cursor"], provider=provider)
    assert [(e["type"], e["amount"]) for e in fresh["events"]] == [("harvest", 3)]


def test_replay_cache_on_another_disk_leaves_the_registry_directory_alone(tmp_path, monkeypatch):
    """The registry's volume may be the storage that failed. A quiet or failing board must not write to it."""
    data, local = tmp_path / "data", tmp_path / "local"
    data.mkdir()
    local.mkdir()
    monkeypatch.setenv("SHIPOPS_TV_REPLAY_DIR", str(local))
    reg = registry.Registry(data / "registry.db")
    now = time.time()
    pipes = {f"p{i}": {"stages": {"ci": "passed"}, "ci_finished": now - 60, "sha": str(i)} for i in range(6)}
    projects = [{"name": n} for n in pipes]

    def publish(at, nas=True, pipelines=pipes, cursor=None):
        env = {"tz": "UTC", "health": {"nas": nas}}
        return tvjournal.publish(tvfeed.Journal(), at, cursor, projects, pipelines, reg, env, None, [], nas_at=at)

    first = publish(now)
    assert first["environment"]["ci_week"] == {"passed": 6, "failed": 0}
    assert [f.name for f in local.iterdir()] == ["registry.db.tv-cache"]

    def files():
        return {f.name: (f.stat().st_mtime_ns, f.stat().st_ino) for f in data.iterdir()}

    before, folder = files(), data.stat().st_mtime_ns
    publish(now + 1)
    late = {**pipes, "p0": {**pipes["p0"], "stages": {"ci": "failed"}, "ci_finished": now + 1}}
    down = publish(now + 2, nas=False, pipelines=late, cursor=first["cursor"])
    assert [(e["type"], e["system"]) for e in down["events"]] == [("health-failed", "nas")]
    assert "ci_week" not in down["environment"]
    assert files() == before and data.stat().st_mtime_ns == folder      # not even a journal file came and went
    assert publish(now + 3, pipelines=late)["environment"]["ci_week"] == {"passed": 5, "failed": 1}
