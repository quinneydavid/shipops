"""Configured project classifications remain display-only and flow through tv.project."""
import pytest

from shipops import config, dashboard, settings_edit, tvfeed


def test_model_mapping_and_boolean_round_trip():
    model = "example-2.5"
    frag = settings_edit.section("tv", {
        "tv.model_tiers": {model: "artillery"},
        "tv.model_providers": "example-2.5: local",
        "tv.collect_quota": "true",
        "tv.quota_low": "23.5",
    }, {})
    assert frag["tv"]["collect_quota"] is True
    row = {"name": "alpha", "model": model, "harness": "claude",
           "extra": {"quota": {"observed_at": 100, "five_hour": {"used_percentage": 99, "resets_at": 800}},
                     "login_at": 100, "login": "ok", "rate_limited": True, "limit_at": 100}}
    settings = config.Settings(raw=frag)
    p = tvfeed.observe(row, dashboard.project_view(row), settings, 101)
    assert p["tier"] == "artillery" and p["provider"] == "local"
    assert not p.keys() & {"quota", "rate_limited", "login", "pressure", "local_available"}
    assert "provider" not in row["extra"]
    row["extra"]["provider"] = "claude"
    p = tvfeed.observe(row, dashboard.project_view(row), settings, 101)
    assert p["provider"] == "claude" and p["pressure"] == "empty"
    after, before, low = settings_edit.set_value("tv.quota_low", "25", frag)
    assert after["tv"]["collect_quota"] is True and before == 23.5 and low == 25
    after, _, value = settings_edit.set_value("tv.collect_quota", "false", frag)
    assert after["tv"]["collect_quota"] is value is False
    assert after["tv"]["model_providers"] == {model: "local"}


@pytest.mark.parametrize("values", [
    {"tv.model_providers": {"test": "custom"}}, {"tv.model_providers": {"speech.example/path": "local"}},
    {"tv.model_tiers": {"test": "local"}}, {"tv.model_tiers": {3: "standard"}},
    {"tv.quota_critical": 25}, {"tv.quota_critical": -1}, {"tv.quota_low": 101},
    {"tv.quota_low": "nan"}, {"tv.collect_quota": "yes"},
])
def test_reject_inconsistent_settings(values):
    with pytest.raises(settings_edit.EditError):
        settings_edit.section("tv", values, {})


def test_unmapped_harness_or_permitted_model_never_establishes_locality():
    settings = config.Settings(raw={"llm": {"local_models": ["alpha"]}, "tv": {"model_providers": {"beta": "local"}}})
    row = {"name": "app", "model": "alpha", "harness": "opencode", "extra": {}}
    assert "provider" not in tvfeed.observe(row, dashboard.project_view(row), settings, 100)
    assert settings_edit.section("tv", {"tv.quota_critical": 0, "tv.quota_low": 0}, {})["tv"]["quota_low"] == 0
