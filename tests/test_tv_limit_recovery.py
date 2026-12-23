"""Quota, local capacity and login checks have independent clocks."""
import json

import pytest

from shipops import config, dashboard, session, tv, tvfeed

NOW = 2_000_000


def quota(used=99, reset=100, weekly=23, at=NOW):
    return {"observed_at": at, "five_hour": {"used_percentage": used, "resets_at": NOW+reset},
            "seven_day": {"used_percentage": weekly, "resets_at": NOW+30000}}


def read(name="alpha", harness="claude", **extra):
    row = {"name": name, "owner": "team", "harness": harness, "updated": NOW, "extra": extra}
    return tvfeed.observe(row, dashboard.project_view(row), None, NOW)


def changes(old, new):
    return [kind for kind, _ in tvfeed.changes(old, new)]


def test_active_limit_and_recovery_require_usable_capacity():
    old = read(quota=quota(), limit_at=NOW-1, rate_limited=False)
    blocked = read(quota=quota(), limit_at=NOW, rate_limited=True)
    assert changes(old, blocked) == ["tokens-empty"]
    assert changes(old, read(limit_at=NOW, rate_limited=True)) == ["tokens-empty"]
    assert changes(blocked, read(limit_at=NOW, rate_limited=False)) == ["limit-cleared"]
    renewed = read(quota=quota(2, 18000), limit_at=NOW, rate_limited=True)
    assert renewed["pressure"] == "empty"
    assert changes(blocked, renewed) == []
    weekly_empty = read(quota=quota(2, 18000, 100), limit_at=NOW, rate_limited=False)
    assert weekly_empty["pressure"] == "empty"
    assert changes(blocked, weekly_empty) == []
    cleared = read(quota=quota(2, 18000), limit_at=NOW, rate_limited=False)
    assert cleared["pressure"] == "normal" and changes(renewed, cleared) == ["limit-cleared"]
    assert "limit_at" not in cleared
    assert changes(blocked, read()) == []


def test_quota_evidence_and_pressure():
    s = config.Settings({"tv": {"quota_low": 25.5, "quota_critical": 4.9}})
    for amount, expected in [(74.4, "normal"), (74.5, "low"), (95.1, "critical"), (100, "empty")]:
        assert tv.project({"quota":quota(amount)}, NOW, tvfeed.thresholds(s))["pressure"] == expected
    assert changes(read(quota=quota(80)),read(quota=quota(96))) == ["tokens-critical"]
    assert changes(read(quota=quota(80)),read(quota=quota(97, at=NOW-5))) == []
    assert changes(read(quota=quota(95, weekly=99)), read(quota=quota(1,18000,99))) == []
    assert changes(read(quota=quota(95)),read(quota=quota(11,18000))) == ["quota-reset"]


@pytest.mark.parametrize("at",[None, NOW-901, NOW+1, str(NOW), True])
def test_missing_and_expired_measurements_do_not_rearm_warnings(at):
    missing = read(quota=quota(at=at), limit_at=at, rate_limited=True, local_available=True, local_at=at)
    assert not missing.keys() & {"pressure", "quota", "quota_at", "local_available", "rate_limited"}
    critical = read(quota=quota())
    assert not changes(critical,missing) and not changes(missing,critical)


def test_private_readings_do_not_follow_a_project_to_another_provider():
    cloud = read(provider="claude", quota=quota(100), local_available=True, local_at=NOW)
    assert cloud["pressure"] == "empty" and cloud["local_available"]
    local = read(provider="local", quota=quota(100), limit_at=NOW, rate_limited=True,
                 local_available=False, local_at=NOW, login="needs_login", login_at=NOW, probe_at=NOW)
    assert not local.keys() & {"quota", "pressure", "rate_limited", "login", "login_alert", "local_at"}
    assert local["local_available"] is False
    assert "quota" not in read(provider="openai", quota=quota())
    assert "quota" not in read(harness="opencode", quota=quota())
    assert "quota" not in read(probe_ok=False, quota=quota())
    # A separately measured local inference service can outlive a VM probe.
    assert read(probe_ok=False, local_at=NOW, local_available=True)["local_available"]
    assert changes(read(local_at=NOW, local_available=False), read(local_at=NOW, local_available=True)) == ["local-model"]


def test_no_pooling_or_cross_provider_refills():
    journal = tvfeed.Journal()
    cursor = None

    def poll(*rows):
        nonlocal cursor
        feed = journal.poll(cursor, rows, {}, None, {"health": {}}, None, [])
        cursor = feed["cursor"]
        return [(e["type"],e["project"]) for e in feed["events"]]

    # Matching owner and equal snapshots cannot establish a shared subscription.
    a, b = read(quota=quota(55, at=NOW-1)), read("beta", quota=quota(55, at=NOW-1))
    assert poll(a,b) == [] and a["pressure"] == b["pressure"] == "normal"
    # Only a newer observation can confirm the changed percentage.
    assert poll(read(quota=quota(at=NOW-1)), b) == []
    assert poll(read(quota=quota()),b) == [("tokens-critical","alpha")]
    assert poll(read(),b) == []
    assert poll(read(quota=quota()),b) == []
    assert poll(read(provider="local"),b) == []
    assert poll(read(quota=quota(1,18000)),b) == []


@pytest.mark.parametrize("bad", [{"login_at":None}, {"login_at":NOW+1}, {"login_at":NOW-901},
                                  {"probe_ok":False}, {"probe_at":NOW-901}, {"probe_at":NOW+1},
                                  {"power":"OFF"}, {"harness":"opencode"}])
def test_stale_login_does_not_create_or_restore_a_link(bad):
    fields = dict(login="needs_login", login_at=NOW, login_expires=NOW-500, agents=2, probe_at=NOW)
    stale = read(**{**fields, **bad})
    assert not stale.keys() & {"login", "login_expires", "login_alert", "login_at"}
    good = read(login="ok", login_at=NOW, probe_at=NOW)
    assert "login" not in changes(good, stale) and "login-restored" not in changes(stale, good)


def test_login_observation_keeps_metadata_private(monkeypatch):
    monkeypatch.setattr(dashboard.time, "time", lambda: NOW)
    check = session.LoginHealth("needs_login", None, "private.example")
    fields = check.observation()
    assert fields == {"login":"needs_login", "login_expires":None, "login_at":NOW}
    lost = read(**fields, agents=2, probe_at=NOW)
    assert lost["login_alert"] and "login_at" not in lost
    assert "private.example" not in json.dumps(lost)
    assert "login_alert" not in read(**fields, agents=2)
    assert not read(**fields, probe_at=NOW, last_activity=NOW+300)["login_alert"]
    for auth in ({}, {"loggedIn":None}, {"loggedIn":True},
                 {"loggedIn":True,"authMethod":"claude.ai","loginExpiresAt":"invalid"}):
        assert session.parse_auth_status(json.dumps(auth)).state == "unknown"


def test_supply_deadlines_come_only_from_fresh_checked_observations():
    extra = dict(rate_limited=True, local_available=False, limit_at=NOW-899, local_at=NOW-740,
                 limit_valid_until=NOW+50000, local_valid_until=NOW+50000)
    sample = read(**extra)
    assert sample["limit_valid_until"] == NOW+1
    assert sample["local_valid_until"] == NOW+160
    assert not sample.keys() & {"local_at", "limit_at"}
    local = read(provider="local", **extra)
    assert local["local_valid_until"] == NOW+160
    assert "limit_valid_until" not in local
    for bad in (None, True, NOW-901, NOW+1, str(NOW)):
        missing = read(**{**extra, "limit_at": bad, "local_at": bad})
        assert not missing.keys() & {"limit_valid_until", "local_valid_until", "rate_limited", "local_available"}
    assert tv.project({"limit_valid_until": NOW+2, "local_valid_until": NOW+3}, NOW) == {}
    invalid = read(limit_at=NOW, local_at=NOW, rate_limited=1, local_available="no")
    assert not invalid.keys() & {"limit_valid_until", "local_valid_until"}


def test_login_check_deadline_is_independent_of_session_expiry_and_vm_refresh():
    auth = dict(login="ok", login_at=NOW-895, login_expires=NOW+20000, probe_at=NOW,
                login_valid_until=NOW+60000)
    project = read(**auth)
    assert project["login_valid_until"] == NOW+5
    assert project["login_expires"] == NOW+20000
    assert "login_at" not in project
    assert "login_valid_until" not in tv.project({"login_valid_until": NOW+60000}, NOW)
    for patch in ({"login_at": None}, {"login_at": NOW-901}, {"login_at": NOW+1},
                  {"probe_ok": False}, {"provider": "local"}, {"login": "unknown"}):
        assert "login_valid_until" not in read(**{**auth, **patch})


def test_expired_vm_readings_leave_independent_project_evidence():
    observed = read(probe_at=NOW-901, agents=3, agents_waiting=1, load=1.5, mem_pct=70, busyness="overloaded",
                    tokens=220, tokens_per_minute=88, quota=quota(100), login="needs_login", login_at=NOW,
                    prs_waiting=[1], local_at=NOW, local_available=True, limit_at=NOW, rate_limited=False)
    assert not observed.keys() & {"agents", "agents_waiting", "load", "mem_pct", "busyness", "tokens_per_minute",
                                  "login", "login_alert", "login_expires", "login_valid_until", "quota", "pressure"}
    assert observed["probe_at"] == NOW-901 and observed["tokens"] == 220
    assert observed["prs_waiting"] == 1 and observed["local_available"] and not observed["rate_limited"]


@pytest.mark.parametrize("start,finish", [
    ({"provider":"claude"}, {"provider":"local"}),
    ({"provider":"openai"}, {"provider":"gemini"}),
    ({"provider":"api"}, {"provider":"api", "harness":"opencode"}),
    ({"provider":"claude"}, {}),
    ({}, {"provider":"claude"}),
])
def test_source_switch_restarts_only_supply_comparisons(start, finish):
    old = read(**start, tokens=100, commits_today=4, prs_open=1, probe_at=NOW,
               login="needs_login", login_at=NOW, local_available=False, local_at=NOW)
    new = read(**finish, tokens=900, commits_today=5, prs_open=3, probe_at=NOW,
               login="ok", login_at=NOW, local_available=True, local_at=NOW)
    assert list(tvfeed.changes(old, new)) == [("commit", 1), ("pr", 2), ("local-model", None)]
    assert new["tokens"] == 900
    assert list(tvfeed.changes(new, {**new, "tokens":907})) == [("harvest", 7)]


def test_each_quota_window_has_its_own_sanitised_warning():
    raw = quota(91, weekly=74.5)
    raw["five_hour"].update(level="private.example", extra="ignored")
    raw["seven_day"]["level"] = "empty"
    raw["other"] = raw["five_hour"]
    p = {"quota": raw, "level": "private.example", "rate_limited": True}
    original = json.dumps(p)
    view = tv.project(p, NOW, (25.5, 9))
    assert view == {"quota_at": NOW, "pressure": "empty", "rate_limited": True, "quota": {
        "five_hour": {"used_percentage": 91, "resets_at": NOW+100, "level": "critical"},
        "seven_day": {"used_percentage": 74.5, "resets_at": NOW+30000, "level": "low"},
    }}
    assert json.dumps(p) == original
    assert tv.project(p, NOW+100)["quota"] == {
        "seven_day": {"used_percentage": 74.5, "resets_at": NOW+30000, "level": "normal"}}
    assert "quota" not in tv.project(p, NOW+901)
    assert "quota" not in tv.project({**p, "provider": "local"}, NOW)
    assert read(quota=quota(100))["quota"]["five_hour"]["level"] == "empty"


def test_last_instant_of_supply_and_vm_readings():
    stamp = NOW - tv.READING_TTL

    def snapshot(at):
        return read(probe_at=at, agents=3, tokens=42, quota=quota(100, at=at),
                    login="needs_login", login_at=at, login_alert=True, login_expires=NOW+10,
                    limit_at=at, rate_limited=True, local_at=at, local_available=False)

    fields = {"agents", "quota", "quota_at", "pressure", "login", "login_alert", "login_expires",
              "login_valid_until", "rate_limited", "limit_valid_until", "local_available", "local_valid_until"}
    assert fields <= snapshot(stamp+.25).keys()
    expired = snapshot(stamp)
    assert not fields.intersection(expired)
    assert expired["tokens"] == 42 and expired["probe_at"] == stamp
    # An old VM sample does not invalidate an independent, newer service check.
    mixed = read(probe_at=stamp, agents=3, limit_at=NOW, rate_limited=True)
    assert "agents" not in mixed and mixed["pressure"] == "empty"
