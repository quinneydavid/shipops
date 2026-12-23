"""Past events and daily delivery counts for the TV's recap and league table."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from shipops import registry, tv, tvfeed, tvjournal

ZONE = ZoneInfo("Europe/Amsterdam")
NOON = datetime(2026, 12, 22, 12, tzinfo=ZONE).timestamp()


@pytest.fixture
def reg(tmp_path):
    r = registry.Registry(tmp_path / "lab.db")
    yield r
    r.db.close()


def log(reg, at, action, project, **detail):
    reg.db.execute("INSERT INTO audit VALUES (?,?,?,?,?)", (at, "gate", action, project, json.dumps(detail)))
    reg.db.commit()


def poll(reg, at, *projects, cursor=None, tz="Europe/Amsterdam"):
    return tvjournal.publish(tvfeed.Journal(), at, cursor, [{"name": "alpha", **p} for p in projects], {}, reg,
                             {"tz": tz, "health": {}}, None, [])


def counts(feed):
    return {b["project"]: (b["releases"], b["merges"]) for b in feed["league"]["bases"]}


def test_the_day_follows_the_lab_time_zone_and_its_clock_changes():
    start, end = tv.local_day(NOON, "Europe/Amsterdam")
    assert (start, end) == (int(NOON) - 43200, int(NOON) + 43200)
    assert tv.local_day(end, "Europe/Amsterdam")[0] == end and tv.local_day(end - 1, "Europe/Amsterdam")[0] == start
    for month, day, hours in ((3, 29, 23), (10, 25, 25)):
        a, b = tv.local_day(datetime(2026, month, day, 15, tzinfo=ZONE).timestamp(), "Europe/Amsterdam")
        assert b - a == hours * 3600
    assert tv.local_day(NOON, "bad zone") == tv.local_day(NOON, "UTC")


def test_league_counts_today_only_and_each_version_once(reg):
    midnight = NOON - 43200
    log(reg, midnight - 1, "merged", "alpha")
    log(reg, midnight, "merged", "alpha", repo="private/repo", sha="abc123")
    log(reg, NOON - 60, "release-deployed", "alpha", version="1.2.3")
    log(reg, NOON - 30, "release-live", "alpha", version="1.2.3")
    log(reg, NOON - 20, "release-live", "alpha", version="1.2.4")
    log(reg, NOON - 20, "released", "alpha", version="1.2.5")   # a tag alone delivers nothing
    log(reg, NOON - 20, "release-failed", "alpha", version="1.2.5")
    log(reg, NOON - 10, "merged", "gone")
    log(reg, NOON - 10, "merged", None)
    log(reg, NOON + 60, "merged", "alpha")
    feed = poll(reg, NOON, {}, {"name": "beta"})
    assert counts(feed) == {"alpha": (2, 1), "beta": (0, 0)}
    assert feed["events"] == []
    assert set(feed["league"]) == {"start", "end", "bases"}
    assert all(set(b) == {"project", "releases", "merges"} for b in feed["league"]["bases"])
    assert not any(word in json.dumps(feed) for word in ("private", "abc123", "1.2.", "gone"))
    # The table empties at local midnight, while the recap still reaches back a day.
    after = poll(reg, feed["league"]["end"], {})
    assert counts(after) == {"alpha": (0, 0)}
    assert {b["type"] for b in after["recap"]} == {"merge", "release", "release-deployed", "release-live"}


def test_delivery_counts_use_the_partial_index(reg):
    seen = []
    reg.db.set_trace_callback(seen.append)
    tvfeed.deliveries(reg, ["alpha"], "UTC", NOON)
    reg.db.set_trace_callback(None)
    plan = " ".join(r[3] for r in reg.db.execute("EXPLAIN QUERY PLAN " + seen[0]))
    assert "audit_delivery" in plan


def test_recap_remembers_observed_events_across_a_gap_without_replaying_them(reg):
    calm, hot = {"busyness": "busy", "tokens": 5}, {"busyness": "overloaded", "tokens": 9}
    first = poll(reg, NOON, calm)
    assert first["recap"] == []
    during = poll(reg, NOON + 15, hot, cursor=first["cursor"])
    assert [e["type"] for e in during["events"]] == ["harvest", "attack"]
    # The stream was idle for hours. The old epoch is gone, the fact is not.
    later = poll(reg, NOON + 7200, calm, cursor=during["cursor"])
    assert later["events"] == [] and later["cursor"] != during["cursor"]
    assert later["recap"] == [{"type": "attack", "project": "alpha", "at": int(NOON) + 15}]
    assert poll(reg, NOON + 7200, {"name": "beta"})["recap"] == []
    # A project that left does not come back into the story.
    assert poll(reg, NOON + 7215, calm)["recap"] == []


def test_recap_expires_after_a_day_and_keeps_the_latest_of_each_kind(reg):
    log(reg, NOON - 90000, "merged", "alpha")
    log(reg, NOON - 5000, "merged", "alpha")
    log(reg, NOON - 4000.5, "merged", "alpha")
    assert poll(reg, NOON, {})["recap"] == [{"type": "merge", "project": "alpha", "at": int(NOON - 4000.5)}]
    assert poll(reg, NOON - 4001 + 86402, {})["recap"] == []


@pytest.mark.parametrize("row", [["scan-blocked", "alpha", 1], ["harvest", "alpha", 1], ["attack", "two words", 1],
                                 ["attack", "alpha", "soon"], ["attack", "alpha", NOON + 900], ["attack"], "text", None,
                                 [["attack"], "alpha", 1]])
def test_a_damaged_cache_adds_nothing_to_the_recap(row):
    assert tvjournal.history(json.dumps({"history": [row]}), NOON) == {}
    assert tvjournal.history("[]", NOON) == tvjournal.history("{", NOON) == {}


def test_without_a_registry_there_are_no_counts():
    journal = tvfeed.Journal()
    feed = tvjournal.publish(journal, NOON, None, [{"name": "alpha"}], {}, None, {"health": {}}, None, [])
    assert "league" not in feed and feed["recap"] == []
