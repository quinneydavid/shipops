"""The Claude login of a project nobody works on is no news in the War Room."""
from shipops import tv, tvfeed

NOW = 1_800_000_000.0


def seen(login, last, **x):
    row = {"name": "a", "harness": "claude", "model": None, "state": "active", "created": NOW - 9e5,
           "extra": {"login": login, "login_at": NOW - 5, "probe_at": NOW - 5, "last_activity": last, **x}}
    return tvfeed.observe(row, {"name": "a", "harness": "claude", "login": login, "login_expires": NOW + 1e5}, None, NOW)


def test_a_login_only_counts_while_somebody_works_there():
    for login in ("needs_login", "wrong_auth", "renew_soon"):
        idle = seen(login, NOW - 2 * 86400)
        assert "login" not in idle and "login_expires" not in idle and idle["login_idle"] is True
        assert seen(login, NOW - 3600)["login"] == login
        assert seen(login, None)["login"] == login                                      # no reading: unchanged
        assert seen(login, NOW - 2 * 86400, agents=1, agents_waiting=0)["login"] == login
    assert seen("ok", NOW - 2 * 86400)["login"] == "ok"


def test_an_idle_project_ends_an_earlier_login_stop():
    pending, holds, _ = tvfeed._supply_holds({"login_idle": True}, {}, ["login"], NOW)
    assert pending == [] and holds == []
    assert tvfeed._supply_holds({}, {}, ["login"], NOW)[0] == ["login"]                 # a missing check still holds
    assert tv.login_idle({}, NOW) is False
