from shipops import settings_view as sv


def test_masked_keeps_references_and_hides_values():
    raw = {"hypervisor": {"password": "vault:secret/x#PW", "username": "admin"},
           "llm": {"service_key": "vault:secret/bots/shipops#K", "api_key": "sk-live-123", "team_id": "t1"},
           "notify": {"token": "plain-token-value"}, "list": [{"secret": "abc"}]}
    m = sv.masked(raw)
    assert m["hypervisor"]["password"] == "vault:secret/x#PW" and m["hypervisor"]["username"] == "admin"
    assert m["llm"]["service_key"].startswith("vault:") and m["llm"]["api_key"] == "(hidden)"
    assert m["notify"]["token"] == "(hidden)" and m["list"][0]["secret"] == "(hidden)"
    assert m["llm"]["team_id"] == "t1"


def test_doctor_cache_runs_in_background_and_rate_limits():
    import time
    calls = []

    class R:
        name, ok, detail, fix = "x", True, "fine", ""

    c = sv.DoctorCache(lambda: calls.append(1) or time.sleep(0.2) or [R()])
    first = c.snapshot()
    assert first["checks"] is None                    # never blocks the page
    for _ in range(100):
        if c.at:
            break
        time.sleep(0.02)
    assert c.snapshot()["checks"][0]["name"] == "x"
    c.snapshot(refresh=True)                          # within the minimum gap: no second run
    time.sleep(0.05)
    assert len(calls) == 1
