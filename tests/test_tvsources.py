"""The optional War Room collectors: made-up answers, no network. A failed read is unknown, never an event."""
import json
import threading
import time
import urllib.error

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_edit, settings_view, tv, tvdefence, tvsources
from shipops.tvsources import Storage, Unknown

MONITOR = {"namespace": "storage", "selector": "app=portal-check", "port": 9000, "metric": "portal_up", "clock": "portal_last_run"}
ZONE = "0123456789abcdef" * 2
DIGEST = "sha256:" + "a" * 64
IMAGE = "registry.example/apps/demo:1.2.3"


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if (value := check()):
            return value
        time.sleep(.01)
    raise AssertionError("timed out")


# --- storage -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("portal_up 1\nportal_last_run 995\n", (995, True)),
    ('portal_up{node="private"} 0\nportal_last_run{node="private"} 9.95e2\n', (995, False)),
    ("# TYPE portal_up gauge\nportal_up 1 995000\nportal_last_run 1010\n", (1000, True)),      # a slightly fast clock
    ("portal_up 0\nportal_last_run 909\n", None), ("portal_up 0\nportal_last_run 1016\n", None),
    ("portal_up 0\n", None), ("portal_last_run 995\n", None), ("", None), ("portal_up_total 0\nportal_last_run 995\n", None),
    ("portal_up 2\nportal_last_run 995\n", None), ("portal_up NaN\nportal_last_run 995\n", None),
    ("portal_up 0\nportal_last_run NaN\n", None), ("portal_up down\nportal_last_run 995\n", None),
    ("portal_up 0\nportal_up 1\nportal_last_run 995\n", None),
])
def test_one_storage_monitor(text, expected):
    assert tvsources.portal_reading(text, MONITOR, 1000) == expected


def test_outage_needs_most_monitors_in_two_tests():
    s = Storage()
    assert s.judge({"a": (1000, True), "b": (990, False), "c": None}) == (1000, True)
    down = {"a": (1010, False), "b": (1005, False), "c": (1012, False)}
    assert s.judge(down) is None                                    # first test
    assert s.judge(down) is None                                    # the same test again proves nothing
    assert s.judge({**down, "a": (1030, False)}) is None            # one monitor tested again, two did not
    again = {"a": (1030, False), "b": (1026, False), "c": None}
    assert s.judge(again) == (1030, False)
    assert s.judge({"a": (1050, False), "b": (1046, True), "c": None}) == (1050 - 4, True)
    assert s.judge({"a": (1070, False), "b": (1066, False)}) is None  # a recovery starts the count again


def test_too_few_monitors_or_a_pause_cannot_confirm_an_outage():
    for readings in ({}, {"a": None, "b": None}, {"a": (1000, False)}, {"a": (1000, False), "b": None, "c": None},
                     {"a": (1000, False), "b": (1000, False), "c": None, "d": None}):
        s = Storage()
        assert s.judge(readings) is None
        assert s.judge({h: r and (r[0] + 20, False) for h, r in readings.items()}) is None
    s = Storage()
    assert s.judge({"a": (1000, False), "b": (1000, False)}) is None
    assert s.judge({"a": (2000, False), "b": (2000, False)}) is None  # nobody watched in between
    assert s.judge({"a": (2020, False), "b": (2020, False)}) == (2020, False)


@pytest.fixture
def account(tmp_path, monkeypatch):
    (tmp_path / "token").write_text("made-up\n")
    monkeypatch.setattr(tvsources, "SERVICE_ACCOUNT", tmp_path)


def pods(*ips):
    items = [{"status": {"phase": "Running", "podIP": ip}} for ip in ips]
    return json.dumps({"items": [*items, {"status": {"phase": "Pending"}}, {"status": {"phase": "Failed", "podIP": "192.0.2.99"}}]}).encode()


def test_storage_reads_every_running_monitor(account):
    seen, up = [], {"192.0.2.1": 1, "192.0.2.2": 0}

    def get(url, **kw):
        seen.append((url, kw))
        if "/api/v1/" in url:
            return pods(*up, "192.0.2.3")
        host = url.split("/")[2].split(":")[0]
        if host not in up:
            raise TimeoutError
        return f"portal_up {up[host]}\nportal_last_run {time.time()}\n".encode()

    s = Storage()
    assert s(MONITOR, get)[1] is True
    url, kw = seen[0]
    assert url == "https://kubernetes.default.svc/api/v1/namespaces/storage/pods?labelSelector=app%3Dportal-check&limit=200"
    assert kw["headers"] == {"Authorization": "Bearer made-up"} and kw["cafile"].endswith("ca.crt")
    assert all("headers" not in kw for _, kw in seen[1:])           # the token goes to the API only
    assert sorted(u for u, _ in seen[1:]) == [f"http://192.0.2.{i}:9000/metrics" for i in (1, 2, 3)]
    up["192.0.2.1"] = 0
    with pytest.raises(Unknown):
        s(MONITOR, get)
    time.sleep(.01)
    assert s(MONITOR, get)[1] is False


# --- blocked requests --------------------------------------------------------------------------------------------

START = 1797855300


def event(at=START, host="app.demo.example", source="firewallCustom", action="block"):
    return {"action": action, "source": source, "clientRequestHTTPHost": host, "datetime": tvsources._iso(at)}


def answer(*events, zones=1):
    return json.dumps({"data": {"viewer": {"zones": [{"firewallEventsAdaptive": list(events)}] * zones}}, "errors": None}).encode()


def test_bucket_of_every_zone_joins_the_approved_map():
    asked = []

    def get(url, **kw):
        asked.append((url, kw))
        return answer(event(), event(START + 299, "APP.demo.example"), event(host="", source="l7ddos"), event(host="other.example"))

    report = tvsources.edge_report([ZONE, "f" * 32], "made-up", START, get)
    rows = [{"name": "demo", "state": "active", "created": 0, "extra": {"runs_on": "core"}}]
    blocks, other = tvdefence.edge(report, {"app.demo.example": "demo"}, rows, START + 420)
    assert tv.project({"waf": blocks["demo"]}, START + 420)["waf"] == {"blocked": 4, "ended": START + 300, "source": "firewallCustom"}
    assert other == {"observed_at": START + 300, "blocked": 4}
    assert [u for u, _ in asked] == [tvsources.CLOUDFLARE] * 2
    body = json.loads(asked[0][1]["body"])
    assert body["variables"] == {"zone": ZONE, "filter": {
        "datetime_geq": "2026-12-21T12:15:00Z", "datetime_lt": "2026-12-21T12:20:00Z", "action": "block"}}
    for personal in ("clientIP", "Country", "Path", "Query", "userAgent", "Asn"):
        assert personal not in body["query"]
    assert tvsources.edge_report([ZONE], "x", START, lambda *a, **k: answer())["groups"] == []


@pytest.mark.parametrize("raw", [
    answer(event(START - 1)), answer(event(START + 300)), answer(event(action="log")), answer(event(host=None)),
    answer(event(source=3)), answer(zones=0), answer(zones=2), answer(*[event()] * tvsources.EDGE_ROWS),
    json.dumps({"data": None, "errors": [{"message": "private"}]}).encode(), b"{}", b"<html>",
])
def test_incomplete_analytics_are_unknown(raw):
    with pytest.raises((Unknown, KeyError, ValueError)):
        tvsources.edge_report([ZONE], "x", START, lambda *a, **k: raw)


def test_only_a_settled_bucket_is_read_and_only_once(monkeypatch):
    assert tvsources.settled_bucket(START + 419) == START - 300
    assert tvsources.settled_bucket(START + 420) == START
    calls = []

    def get(url, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError
        return answer(event())

    monkeypatch.setenv("MADE_UP", "x")
    monkeypatch.setattr(time, "time", lambda: START + 420)
    edge = tvsources.Edge()
    with pytest.raises(TimeoutError):
        edge([ZONE], "env:MADE_UP", None, get)
    first = edge([ZONE], "env:MADE_UP", None, get)
    assert edge([ZONE], "env:MADE_UP", None, get) is first and len(calls) == 2


# --- open CVEs --------------------------------------------------------------------------------------------------

def scan(total=5, critical=1, ended="2026-12-21T12:15:00.000Z", **changes):
    levels = {"Critical": critical, "Low": total - critical} if total else None
    report = {"scan_status": "Success", "complete_percent": 100, "end_time": ended,
              "summary": {"total": total, "fixable": 1, "summary": levels}, **changes}
    return {"scan_overview": {"application/vnd.security.vulnerability.report; version=1.1": report}}


def released(*images, state="live", name="demo"):
    return {"name": name, "state": "active", "extra": {"release": {"state": state, "built": [
        {"image": i, "digest": DIGEST} for i in images]}}}


def test_scan_summary():
    assert tvsources.scan_summary(scan()) == {"observed_at": START, "open": 5, "critical": 1}
    assert tvsources.scan_summary(scan(0, 0)) == {"observed_at": START, "open": 0, "critical": 0}
    for bad in ({}, {"scan_overview": None}, scan(scan_status="Running"), scan(scan_status="Error"), scan(complete_percent=50),
                scan(end_time=None), scan(summary={"total": 5, "summary": None}), scan(summary={"total": 9, "summary": {"Low": 1}}),
                scan(summary={"total": True, "summary": {"Low": 1}}), {"scan_overview": {"a": {}, "b": {}}}):
        with pytest.raises(Unknown):
            tvsources.scan_summary(bad)


def test_every_released_image_counts_and_the_oldest_scan_sets_the_time():
    asked = []

    def get(url, headers):
        asked.append((url, headers))
        return json.dumps(scan(2, 0, "2026-12-21T12:14:00Z") if "worker" in url else scan()).encode()

    images = tvsources.released_images(released(IMAGE, "registry.example/apps/team/worker:1.2.3"))
    assert tvsources.registry_scan(images, "https://registry.example", "reader:x", get) == {
        "observed_at": START - 60, "open": 7, "critical": 1}
    assert asked[0][0] == f"https://registry.example/api/v2.0/projects/apps/repositories/demo/artifacts/{DIGEST}?with_scan_overview=true"
    assert "/repositories/team%252Fworker/" in asked[1][0]
    assert asked[0][1]["Authorization"].startswith("Basic ")


@pytest.mark.parametrize("image, digest, base", [
    ("elsewhere.example/apps/demo:1", DIGEST, "https://registry.example"), ("demo", DIGEST, "https://registry.example"),
    (IMAGE, "None", "https://registry.example"), (IMAGE, DIGEST, "http://registry.example"),
    ("registry.example/apps/../../x?y:1", DIGEST, "https://registry.example"),
])
def test_the_credential_only_goes_to_the_registry(image, digest, base):
    with pytest.raises(Unknown):
        tvsources.registry_scan([(image, digest)], base, "reader:x", lambda *a, **k: pytest.fail("no request expected"))


def test_what_runs_is_unsure_during_a_release():
    for state in tvsources_states():
        assert bool(tvsources.released_images(released(IMAGE, state=state))) is (state in ("live", "deployed"))
    assert tvsources.released_images(dict(released(IMAGE), state="retired")) == []
    assert tvsources.released_images({"name": "x", "extra": None}) == []
    assert tvsources.released_images(released()) == []


def tvsources_states():
    from shipops import release
    return release.STATES


def test_a_failed_project_keeps_only_its_own_earlier_scan():
    settings = config.Settings(raw={"pipeline": {"registry_url": "https://registry.example"}})
    rows = [released(IMAGE), released("registry.example/apps/other:1", name="other")]

    def get(url, **kw):
        if "/other/" in url:
            raise TimeoutError
        return json.dumps(scan()).encode()

    first = tvsources.registry_scans(rows, settings, {}, get)
    assert set(first) == {"demo"}
    old = {"other": ([("registry.example/apps/other:1", DIGEST)], {"open": 1, "observed_at": 5})}
    assert tvsources.registry_scans(rows, settings, old, get)["other"] == old["other"]
    old = {"other": ([("registry.example/apps/other:0", DIGEST)], {"open": 1, "observed_at": 5})}
    assert "other" not in tvsources.registry_scans(rows, settings, old, get)
    with pytest.raises(TimeoutError):
        tvsources.registry_scans(rows[1:], settings, {}, get)


# --- local models and graphics cards ------------------------------------------------------------------------------

PAGE = {"url": "http://ai.example:8000/metrics", "metric": "vllm:num_requests_running"}
SERVING = b'# HELP x\nvllm:num_requests_running{engine="0",model_name="private"} 0.0\n'
REFUSED = urllib.error.URLError(ConnectionRefusedError(111, "refused"))


@pytest.fixture
def local(monkeypatch):
    clock, reply, reader = [1000.0], [None], tvsources.LocalModels()
    monkeypatch.setattr(time, "time", lambda: clock[0])

    def get(url, **kw):
        if isinstance(reply[0], Exception):
            raise reply[0]
        return reply[0]

    def step(answer, seconds=30):
        clock[0] += seconds
        reply[0] = answer
        try:
            return reader({"demo": PAGE}, get).get("demo")
        except Unknown:
            return None
    return step


def test_local_model_up_and_confirmed_down(local):
    assert local(SERVING) == (1030, True)                           # idle is still up
    assert local(REFUSED) == (1030, True)                           # a restart refuses for a moment
    assert local(REFUSED, 10) == (1030, True)
    assert local(REFUSED, 10) == (1080, False)
    assert local(REFUSED) == (1110, False)
    assert local(TimeoutError()) is None                            # an outage is never held
    assert local(REFUSED) is None and local(REFUSED) == (1200, False)
    assert local(SERVING) == (1230, True)


@pytest.mark.parametrize("answer", [
    TimeoutError(), urllib.error.URLError(TimeoutError()), urllib.error.HTTPError("x", 502, "bad", {}, None), OSError(113, "no route"),
    b"", b"other_metric 1\n", b"vllm:num_requests_running NaN\n", b"vllm:num_requests_running x\n", b"\xff",
])
def test_no_clear_answer_from_a_model_server_is_unknown(local, answer):
    assert local(answer) is None and local(answer) is None
    assert local(SERVING) == (1090, True)
    assert local(answer, 60) == (1090, True) and local(answer, 60) == (1090, True)
    assert local(answer, 1) is None


def test_a_refusal_needs_a_route_that_worked_and_a_recent_first_one(local):
    assert [local(REFUSED) for _ in range(4)] == [None] * 4         # perhaps a firewall
    assert local(SERVING)
    assert local(REFUSED)
    assert local(REFUSED, 1000) is None                             # nobody watched in between
    assert local(REFUSED)[1] is False


def test_free_share_of_the_cards(account):
    metric = "DCGM_FI_DEV_GPU_UTIL"
    line = metric + '{gpu="0",UUID="GPU-%s",pod="private%s"} %s\n'
    text = "# TYPE x gauge\n" + line % ("a", 1, 40) + line % ("a", 2, 40) + line % ("b", 1, 81) + metric + "_OTHER 7\n"
    assert tvsources.cards_busy(text, metric) == {"GPU-a": 40, "GPU-b": 81}
    page = {"url": "http://ai.example:9400/metrics", "metric": metric}
    at, free = tvsources.gpu_free(page, lambda url, **kw: (metric + ' 12.5\n').encode())
    assert free == 87 and abs(time.time() - at) < 5
    for bad in (b"", b"other 1\n", (metric + " 101\n").encode(), (metric + " NaN\n").encode(), (metric + " -1\n").encode()):
        with pytest.raises((Unknown, ValueError)):
            tvsources.gpu_free(page, lambda url, **kw: bad)
    loads = {"192.0.2.1": 0, "192.0.2.2": 50}

    def get(url, **kw):
        if "/api/v1/" in url:
            return pods(*loads)
        if (load := loads[url.split("/")[2].split(":")[0]]) is None:
            raise TimeoutError
        return f"{metric} {load}\n".encode()

    cfg = {"namespace": "gpu", "selector": "app=exporter", "port": 9400, "metric": metric}
    assert tvsources.gpu_free(cfg, get)[1] == 75
    loads["192.0.2.2"] = None
    with pytest.raises(TimeoutError):
        tvsources.gpu_free(cfg, get)
    loads.clear()
    with pytest.raises(Unknown):
        tvsources.gpu_free(cfg, get)


def test_gpu_reading_expires(monkeypatch):
    settings = config.Settings(raw={"tv": {"gpu_monitor": {"url": "http://ai.example/metrics", "metric": "busy"}}})
    s = tvsources.Sources(get=lambda *a, **k: b"busy 25\n", log=lambda line: None)
    at, free = wait(lambda: s.gpu(settings, time.time()))
    assert free == 75 and s.gpu(settings, at + 121) is None and s.gpu(settings, at - 60) is None
    assert s.gpu(settings, at - 1) == (at - 1, 75)                  # read while the poll was under way


def test_local_models_reach_only_local_projects_in_the_feed(tmp_path, monkeypatch):
    monkeypatch.delenv("SHIPOPS_TV_SUPPLY_FILE", raising=False)
    monkeypatch.setattr(tvsources, "LOCAL_SECONDS", 0)
    monkeypatch.setattr(tvsources, "REFUSED_AGAIN", 0)
    settings = config.Settings(raw={"tv": {"model_providers": {"model-1.5": "local", "cloud": "api"},
                                           "local_models": {"model-1.5": PAGE, "cloud": PAGE}}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "tv.db")
    reg = registry.Registry(path)
    for name, harness, model in (("alpha", "opencode", "model-1.5"), ("beta", "opencode", "cloud"), ("gamma", "claude", "opus")):
        reg.create(name, state="active", harness=harness, model=model)
    reply = [SERVING]

    def get(url, **kw):
        if isinstance(reply[0], Exception):
            raise reply[0]
        return reply[0]

    shared = {"tv_sources": tvsources.Sources(get=get, log=lambda line: None)}
    with TestClient(dashboard.build_app(path, shared=shared, pipeline_collect=lambda row, prev: None)) as client:
        cursor, events = None, []

        def feed():
            nonlocal cursor
            r = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
            assert ".example" not in r.text and "private" not in r.text and "vllm" not in r.text
            cursor = r.json()["cursor"]
            events.extend((e["type"], e.get("project")) for e in r.json()["events"])
            return {p["name"]: p.get("local_available") for p in r.json()["projects"]}

        assert wait(lambda: (f := feed())["alpha"] is not None and f) == {"alpha": True, "beta": None, "gamma": None}
        reply[0] = REFUSED
        wait(lambda: feed()["alpha"] is False)
        reply[0] = SERVING
        wait(lambda: feed()["alpha"] is True)
        assert events == [("local-unavailable", "alpha"), ("local-restored", "alpha")]
        monkeypatch.setenv("SHIPOPS_TV_SUPPLY_FILE", "")
        assert feed()["alpha"] is None


def test_the_free_share_reaches_the_feed(tmp_path, monkeypatch):
    monkeypatch.delenv("SHIPOPS_TV_GPU_FILE", raising=False)
    settings = config.Settings(raw={"tv": {"gpu_monitor": {"url": "http://ai.example/metrics", "metric": "busy"}}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "tv.db")
    registry.Registry(path)
    shared = {"tv_sources": tvsources.Sources(get=lambda *a, **k: b'busy{UUID="GPU-private"} 38\n', log=lambda line: None)}
    with TestClient(dashboard.build_app(path, shared=shared, pipeline_collect=lambda row, prev: None)) as client:
        def env():
            r = client.get("/api/tv/feed")
            assert ".example" not in r.text and "private" not in r.text
            return r.json()["environment"]

        found = wait(lambda: (e := env()).get("gpu_free") is not None and e)
        assert found["gpu_free"] == 62 and found["gpu_valid_until"] > time.time()
        monkeypatch.setenv("SHIPOPS_TV_GPU_FILE", "")                   # an empty path turns both off
        assert "gpu_free" not in env()


# --- background, settings and feed -----------------------------------------------------------------------------

def test_sources_never_wait_and_log_no_private_text():
    gate, log, fail = threading.Event(), [], []

    def read():
        gate.wait(5)
        if fail:
            raise fail[0]
        return "answer"

    s = tvsources.Sources(log=log.append)
    assert s._poll("x", "a", 0, read) is None
    assert s._poll("x", "a", 0, read) is None
    gate.set()
    assert wait(lambda: s._poll("x", "a", 0, read)) == "answer"
    fail.append(urllib.error.HTTPError("https://private.example", 403, "private", {}, None))
    wait(lambda: s._poll("x", "a", 0, read) and len(log) == 2)
    assert s._poll("x", "a", 0, read) == "answer"                   # its own time still limits it
    fail[0] = OSError("private.example refused")
    wait(lambda: s._poll("x", "a", 0, read, keep=lambda v: False) is None and len(log) == 3)
    assert log == ["war room source x: ok", "war room source x: unknown: HTTP 403", "war room source x: unknown: OSError"]
    assert s._poll("x", "b", 0, read) is None                       # other settings, no old answer


def test_off_without_complete_settings():
    s = tvsources.Sources(get=lambda *a, **k: pytest.fail("no request expected"))
    rows = [released(IMAGE)]
    for raw in ({}, {"tv": {"nas_monitor": {"namespace": "storage"}}}, {"tv": {"edge_zones": [ZONE], "edge_token": "env:X"}},
                {"tv": {"edge_zones": ["short"], "edge_token": "env:X", "public_routes": {"a.example": "demo"}}},
                {"tv": {"cve_registry": True}}, {"tv": {"cve_registry": "true"}, "pipeline": {"registry_url": "https://registry.example"}}):
        settings = config.Settings(raw=raw)
        assert s.nas(settings, 1) is None and s.blocks(settings) == {} and s.scans(settings, rows) == {}
    assert s.nas(None, 1) is None and s.blocks(None) == {} and s.scans(None, rows) == {}
    assert not s._state


def test_settings_page_round_trip():
    values = {"tv.nas_monitor": MONITOR, "tv.edge_zones": [ZONE], "tv.edge_token": "file:/run/secrets/edge",
              "tv.public_routes": "app.demo.example: demo", "tv.cve_registry": "true", "tv.cve_credential": "env:SCAN_READER"}
    saved = settings_edit.section("tv", values, {})["tv"]
    assert saved["nas_monitor"] == MONITOR and saved["edge_zones"] == [ZONE] and saved["cve_registry"] is True
    assert saved["public_routes"] == {"app.demo.example": "demo"}
    pods_form = {k: v for k, v in MONITOR.items() if k != "clock"}
    for good in ({"tv.local_models": {"model-1.5": PAGE}}, {"tv.gpu_monitor": PAGE}, {"tv.gpu_monitor": pods_form}):
        assert settings_edit.section("tv", good, {})
    for bad in ({"tv.local_models": PAGE}, {"tv.local_models": {"a/b": PAGE}}, {"tv.local_models": {"a": {**PAGE, "url": "file:/x"}}},
                {"tv.local_models": {"a": {**PAGE, "url": "http://user:pw@ai.example/"}}}, {"tv.gpu_monitor": MONITOR},
                {"tv.gpu_monitor": {"url": PAGE["url"]}}, {"tv.gpu_monitor": {**PAGE, "port": 1}}):
        with pytest.raises(settings_edit.EditError):
            settings_edit.section("tv", bad, {})
    for bad in ({"tv.nas_monitor": {**MONITOR, "port": "9000"}}, {"tv.nas_monitor": {**MONITOR, "url": "x"}},
                {"tv.nas_monitor": {**MONITOR, "namespace": "a/b"}}, {"tv.edge_zones": [ZONE, ZONE]}, {"tv.edge_zones": ["zone"]},
                {"tv.edge_token": "a-plain-value"}, {"tv.public_routes": {"*.example": "demo"}}, {"tv.public_routes": {3: "demo"}},
                {"tv.public_routes": {"a.example": "demo", "A.example": "other"}}, {"tv.cve_registry": "yes"}):
        with pytest.raises(settings_edit.EditError):
            settings_edit.section("tv", bad, {})


def test_transport_does_not_follow_redirects_or_read_without_limit():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(302 if self.path == "/redirect" else 200)
            self.send_header("Location", "/target")
            self.end_headers()
            self.wfile.write(b"x" * 50)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        assert tvsources.fetch(base + "/ok") == b"x" * 50
        with pytest.raises(urllib.error.HTTPError):
            tvsources.fetch(base + "/redirect", headers={"Authorization": "Bearer made-up"})
        with pytest.raises(Unknown):
            tvsources.fetch(base + "/large", limit=49)
        assert hits == ["/ok", "/redirect", "/large"]
    finally:
        server.shutdown()
        server.server_close()


def test_feed_end_to_end(tmp_path, monkeypatch, account):
    """Outage, blocks and CVEs reach the public feed as counts and fixed words only."""
    for key in ("NAS_HEALTH", "CVE", "EDGE", "PUBLIC_ROUTES"):
        monkeypatch.delenv(f"SHIPOPS_TV_{key}_FILE", raising=False)
    monkeypatch.setenv("MADE_UP", "x")
    monkeypatch.setattr(tvsources, "NAS_SECONDS", 0)
    settings = config.Settings(raw={
        "tv": {"nas_monitor": MONITOR, "edge_zones": [ZONE], "edge_token": "env:MADE_UP", "cve_registry": True,
               "public_routes": {"app.demo.example": "alpha"}},
        "pipeline": {"registry_url": "https://registry.example"}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "tv.db")
    reg = registry.Registry(path)
    reg.create("alpha", state="active", extra={"runs_on": "core", "release": released(IMAGE)["extra"]["release"]})
    with reg.db:
        reg.db.execute("UPDATE projects SET created=?", (time.time() - 9000,))
    up = [1]
    scanned = tvsources._iso(time.time() - 60)

    def get(url, **kw):
        if "/api/v1/" in url:
            return pods("192.0.2.1", "192.0.2.2")
        if url.endswith("/metrics"):
            if up[0] is None:
                raise TimeoutError
            return f"portal_up {up[0]}\nportal_last_run {time.time()}\n".encode()
        if url == tvsources.CLOUDFLARE:
            at = tv.timestamp(json.loads(kw["body"])["variables"]["filter"]["datetime_geq"])
            return answer(event(at), event(at, "private.example"))
        return json.dumps(scan(ended=scanned)).encode()

    shared = {"tv_sources": tvsources.Sources(get=get, log=lambda line: None)}
    app = dashboard.build_app(path, shared=shared, pipeline_collect=lambda row, prev: None)
    with TestClient(app) as client:
        cursor, events = None, []

        def feed():
            nonlocal cursor
            r = client.get("/api/tv/feed", params={"since": cursor} if cursor else {})
            for private in (".example", "192.0.2", "sha256", ZONE, "storage", "portal", "made-up"):
                assert private not in r.text
            cursor = r.json()["cursor"]
            events.extend((e["type"], e.get("system")) for e in r.json()["events"])
            return r.json()

        def ready():
            f = feed()
            p = f["projects"][0]
            return f if f["environment"]["health"].get("nas") and "waf" in p and "cve" in p else None

        f = wait(ready)
        assert f["projects"][0]["cve"] == {"open": 5, "critical": 1, "scanned": tv.timestamp(scanned)}
        assert f["projects"][0]["waf"] == {"blocked": 1, "ended": f["projects"][0]["waf"]["ended"], "source": "firewallCustom"}
        assert f["environment"]["unassigned_blocks"] == 1 and not events
        up[0] = 0
        wait(lambda: feed()["environment"]["health"].get("nas") is False)
        assert events == [("health-failed", "nas")]                 # no gap between healthy and failed
        up[0] = None
        wait(lambda: "nas" not in feed()["environment"]["health"])  # an outage is never held on a failed read
        up[0] = 1
        wait(lambda: feed()["environment"]["health"].get("nas"))
        monkeypatch.setenv("SHIPOPS_TV_NAS_HEALTH_FILE", "")        # the file setting still switches it off
        monkeypatch.setenv("SHIPOPS_TV_EDGE_FILE", "")
        monkeypatch.setenv("SHIPOPS_TV_CVE_FILE", "")
        f = feed()
        assert "nas" not in f["environment"]["health"] and not f["projects"][0].keys() & {"waf", "cve"}
