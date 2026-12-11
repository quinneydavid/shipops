from shipops import dashboard as d


def row(**kw):
    base = {"name": "gt8", "state": "active", "extra": {}}
    base.update(kw)
    return base


def test_building_kind_rules_and_stable_hash():
    assert d.building_kind("smokehouse") == "factory"
    assert d.building_kind("miles-advisor") == "vault"
    assert d.building_kind("race-wall") == "garage"
    assert d.building_kind("home-assistant") == "dome"
    assert d.building_kind("zebra") == d.building_kind("zebra") and d.building_kind("zebra") in d.BUILDING_POOL
    assert d.building_kind("smokehouse", override="tower") == "tower"


def test_stage_and_percent():
    assert d.stage_and_percent(row(state="imported")) == ("Idea", 0)
    assert d.stage_and_percent(row(state="booting")) == ("VM up", 10)
    assert d.stage_and_percent(row(extra={"todo_done": 5, "todo_total": 10})) == ("Building", 35)
    assert d.stage_and_percent(row(extra={"prs_open": 1})) == ("PR open", 70)
    assert d.stage_and_percent(row(extra={"deployed": True, "code": "publish_later"})) == ("Deployed", 90)
    assert d.stage_and_percent(row(extra={"public": True})) == ("Public", 100)


def test_waiting_list():
    v = d.project_view(row(extra={"login": "needs_login", "agents": 1, "secrets_needed": ["api_key"], "prs_waiting": ["gitops#741"]}))
    assert v["waiting"] == ["Claude login lost on gt8 in the middle of a job", "secret api_key for gt8", "merge gitops#741"]
    assert v["login_alert"] is True


def test_login_warns_only_in_the_middle_of_a_job():
    import time
    now = time.time()
    idle = row(extra={"login": "needs_login", "agents": 0, "last_activity": now - 7200})
    assert not d.login_alert(idle, now) and d.project_view(idle)["waiting"] == []     # logged out while idle: no nagging
    assert d.project_view(idle)["login"] == "needs_login"                            # still shown on the project page
    assert d.login_alert(row(extra={"login": "needs_login", "last_activity": now - 600}), now)          # busy 10 min ago
    assert d.login_alert(row(extra={"login": "wrong_auth", "agents": 2, "agents_waiting": 1}), now)    # a turn in progress
    assert not d.login_alert(row(extra={"login": "needs_login", "agents": 2, "agents_waiting": 2}), now)   # turns over
    assert not d.login_alert(row(extra={"login": "ok", "agents": 3}), now)
    assert not d.login_alert({**row(extra={"login": "needs_login", "agents": 1}), "harness": "opencode"}, now)


def test_api_demo_and_events_hide_requests(tmp_path):
    import asyncio, json
    from shipops import registry
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("gt8", extra={"idea": "x"})
    reg.audit("cli", "change", "gt8", request="private words", cluster="a")
    seen = []
    app = d.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: seen.append(row["name"]) or None)

    async def call(path):
        out = {}
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(msg):
            if msg["type"] == "http.response.start":
                out["status"] = msg["status"]
            elif msg["type"] == "http.response.body":
                out["body"] = out.get("body", b"") + msg.get("body", b"")
        scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
                 "headers": [], "scheme": "http", "server": ("t", 80), "client": ("c", 1), "root_path": ""}
        await app(scope, receive, send)
        return out

    r = asyncio.run(call("/api/projects"))
    assert r["status"] == 200 and json.loads(r["body"])["projects"][0]["name"] == "gt8"
    ev = json.loads(asyncio.run(call("/api/events"))["body"])["events"][0]
    assert ev["action"] == "change" and "request" not in ev["detail"] and ev["detail"]["cluster"] == "a"
    p = json.loads(asyncio.run(call("/api/pipeline/gt8"))["body"])
    assert p["name"] == "gt8" and "pipeline" in p
    assert asyncio.run(call("/api/pipeline/nope"))["status"] == 404
    demo = d.build_app(demo=True)
    app = demo
    projects = json.loads(asyncio.run(call("/api/projects"))["body"])["projects"]
    assert len(projects) == len(d.DEMO)
    by = {x["name"]: x for x in projects}
    assert by["shipops-dashboard"]["pipeline"]["ci_failing"] == "secretscan" and by["shipops-dashboard"]["ci"] == "failing"
    assert by["smokehouse"]["pipeline"]["label"] == "Live" and by["pantry-scan"]["pipeline"] is None
    full = json.loads(asyncio.run(call("/api/pipeline/gt8"))["body"])["pipeline"]
    assert [s["key"] for s in full["stages"]] == list(d.pipelinemod.STAGES) and full["state"] == "running"


def test_with_pipeline_fills_ci_only_when_unset():
    pipe = d.pipelinemod.build({"github_error": "x", "image": {}, "gitops": {}, "live": {}})
    v = d.with_pipeline(d.project_view(row()), pipe)
    assert v["pipeline"]["state"] == "skipped" and v["ci"] is None
    pipes = d.demo_pipelines(now=1_800_000_000)
    v = d.with_pipeline(d.project_view(row(extra={"ci": "passing"})), pipes["shipops-dashboard"])
    assert v["ci"] == "passing"                         # an explicit value wins
    assert d.with_pipeline(d.project_view(row()), pipes["shipops-dashboard"])["ci"] == "failing"
    assert pipes["race-wall"]["label"] == "Deploying" and pipes["smokehouse"]["label"] == "Live"


def test_weather_normalize_and_kinds():
    raw = {"timezone": "Europe/Amsterdam", "current": {"temperature_2m": 30, "weather_code": 95, "cloud_cover": 90,
           "precipitation": 4.2, "wind_speed_10m": 20, "wind_direction_10m": 200, "is_day": 0, "time": "t"},
           "daily": {"sunrise": ["2026-11-16T06:55"], "sunset": ["2026-11-16T19:02"]}}
    w = d.normalize_weather(raw)
    assert w["kind"] == "storm" and w["is_day"] is False and w["sunset"].endswith("19:02")
    assert d.weather_kind(0) == "clear" and d.weather_kind(61) == "rain" and d.weather_kind(45) == "fog"


def test_source_allowlist(monkeypatch):
    import asyncio
    monkeypatch.setenv("SHIPOPS_ALLOW_CIDRS", "198.51.100.0/24")
    app = d.build_app(demo=True)

    def call(ip, path="/api/projects"):
        out = {}
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(msg):
            if msg["type"] == "http.response.start":
                out["status"] = msg["status"]
        scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
                 "headers": [], "scheme": "http", "server": ("t", 80), "client": (ip, 1), "root_path": ""}
        asyncio.run(app(scope, receive, send))
        return out["status"]

    assert call("198.51.100.20") == 200 and call("127.0.0.1") == 200
    assert call("203.0.113.50") == 403 and call("192.0.2.10") == 403
    assert call("203.0.113.50", "/healthz") == 200


def test_parked_means_imported_code_without_a_deployment():
    assert d.project_view({**row(), "state": "imported", "extra": {"imported": True}})["parked"] is True
    assert d.project_view({**row(), "state": "imported", "extra": {"imported": True, "deployed": True}})["parked"] is False
    assert d.project_view({**row(), "state": "idea", "extra": {}})["parked"] is False


def test_owner_style_from_settings_with_defaults():
    from shipops import config
    s = config.Settings(raw={"git": {"owners": {"home": {"label": "Home lab", "tone": "gold"}, "work": {}}}})
    st = d.owner_style(s, ["work", "home", "other"])
    assert st["home"] == {"label": "Home lab", "tone": "gold"} and st["work"] == {"label": "Work", "tone": "violet"}
    assert st["other"]["label"] == "Other"
    view = {**d.project_view({"name": "a", "owner": "home", "state": "idea", "extra": {}}), "owner_label": "Home lab", "owner_tone": "gold"}
    summ = d.summary([view], [])
    assert summ["owners"] == [{"name": "home", "label": "Home lab", "tone": "gold"}]


def test_ssh_user_defaults_to_dev_and_follows_adopted_user():
    assert d.project_view(row())["ssh_user"] == "dev"
    assert d.project_view(row(extra={"adopted": True, "ssh_user": "ubuntu"}))["ssh_user"] == "ubuntu"
