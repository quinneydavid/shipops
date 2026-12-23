"""Security events for the War Room: made-up answers, counts only. A partial answer is unknown, never a quiet window."""
import json
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_edit, settings_view, tv, tvsecurity, tvsources
from shipops.tvsources import Unknown

NOW = 1_800_000_000
START = tvsources.settled_bucket(NOW)
WAZUH = {"url": "https://indexer.example:9200"}
LOGS = {"url": "http://logs.example:9428/base", "probes": '"Failed password"'}


def alerts(shards=None, timed_out=False, **counts):
    return {"timed_out": timed_out, "_shards": shards or {"total": 3, "failed": 0},
            "aggregations": {k: {"doc_count": n} for k, n in counts.items()}}


def lines(*values, status="success"):
    return {"status": status, "data": {"resultType": "vector", "result": [{"metric": {"__name__": "hits"}, "value": [1, v]} for v in values]}}


def replies(*answers, seen=None):
    left = list(answers)

    def get(url, **kw):
        if seen is not None:
            seen.append((url, kw))
        return json.dumps(left.pop(0)).encode()
    return get


def test_wazuh_is_asked_for_totals_of_one_window_only():
    seen = []
    cfg = {**WAZUH, "level": 10, "fence": ["firewall_drop", 110201]}
    assert tvsecurity.wazuh_counts(cfg, "reader:pw", START, get=replies(alerts(alerts=2, probes=7, fence=0), seen=seen)) \
        == {"alerts": 2, "probes": 7, "fence": 0}
    (url, kw), = seen
    body = json.loads(kw["body"])
    assert url == "https://indexer.example:9200/wazuh-alerts-*/_search" and kw["headers"]["Authorization"].startswith("Basic ")
    assert body["size"] == 0 and body["query"]["range"]["timestamp"] == {"gte": tvsources._iso(START), "lt": tvsources._iso(START + 300)}
    assert body["aggs"]["alerts"]["filter"] == {"range": {"rule.level": {"gte": 10}}}
    assert body["aggs"]["fence"]["filter"]["bool"]["should"] == [{"terms": {"rule.groups": ["firewall_drop"]}}, {"terms": {"rule.id": ["110201"]}}]


@pytest.mark.parametrize("answer", [
    alerts(alerts=1, probes=1, fence=1, timed_out=True), alerts({"total": 3, "failed": 1}, alerts=1, probes=1, fence=1),
    alerts({"total": 0, "failed": 0}, alerts=0, probes=0, fence=0), alerts(alerts=1, probes=1), alerts(alerts=-1, probes=1, fence=1),
    alerts(alerts=1.5, probes=1, fence=1), {"error": "private"}, []])
def test_a_partial_wazuh_answer_is_unknown(answer):
    with pytest.raises((Unknown, KeyError, TypeError)):
        tvsecurity.wazuh_counts(WAZUH, "reader:pw", START, get=replies(answer))


def test_each_log_filter_becomes_one_count():
    seen = []
    cfg = {**LOGS, "fence": "action:drop # a comment"}
    assert tvsecurity.log_counts(cfg, "made-up", START, get=replies(lines("12"), lines(), seen=seen)) == {"probes": 12, "fence": 0}
    asked = [urllib.parse.parse_qs(kw["body"].decode())["query"][0] for _, kw in seen]
    assert seen[0][0] == "http://logs.example:9428/base/select/logsql/stats_query" and seen[0][1]["headers"]["Authorization"] == "Bearer made-up"
    window = f"_time:[{tvsources._iso(START)}, {tvsources._iso(START + 300)}) "
    assert asked == [window + '("Failed password"\n) | stats count() hits', window + "(action:drop # a comment\n) | stats count() hits"]


@pytest.mark.parametrize("answer", [lines("1", status="error"), lines("1", "2"), lines("many"), lines("-1"), {}, []])
def test_an_unclear_log_answer_is_unknown(answer):
    with pytest.raises((Unknown, KeyError, TypeError)):
        tvsecurity.log_counts(LOGS, None, START, get=replies(answer))


def test_a_log_filter_takes_the_place_of_wazuh_for_that_kind(monkeypatch):
    monkeypatch.setenv("MADE_UP", "reader:pw")
    asked = []

    def get(url, **kw):
        if "_search" in url:
            kinds = json.loads(kw["body"])["aggs"]
            asked.append(set(kinds))
            return json.dumps(alerts(**{k: 3 for k in kinds})).encode()
        return json.dumps(lines("9")).encode()

    def now(name, key, every, read):
        return read()

    settings = config.Settings(raw={"tv": {"wazuh": WAZUH, "wazuh_credential": "env:MADE_UP", "log_counts": LOGS}})
    found = tvsecurity.Security()(settings, now, get)
    assert {k: n for k, (_, n) in found.items()} == {"alerts": 3, "fence": 3, "probes": 9} and asked == [{"alerts", "fence"}]
    for raw in ({}, {"tv": {"wazuh": WAZUH}}, {"tv": {"wazuh_credential": "env:MADE_UP"}}, {"tv": {"log_counts": {"url": LOGS["url"]}}}):
        assert tvsecurity.Security()(config.Settings(raw=raw), now, lambda *a, **k: pytest.fail("no request expected")) == {}


def test_a_window_is_read_once_and_a_failed_one_again(monkeypatch):
    clock, calls = [NOW], []
    monkeypatch.setattr(tvsecurity.time, "time", lambda: clock[0])

    def read(start):
        calls.append(start)
        if len(calls) == 1:
            raise Unknown("made up")
        return {"alerts": 1}

    w = tvsecurity.Window()
    with pytest.raises(Unknown):
        w("a", read)
    assert w("a", read) == w("a", read) == (START + 300, {"alerts": 1}) and calls == [START, START]
    clock[0] += 300
    assert w("a", read)[0] == START + 600 and w("b", read) and calls[2:] == [START + 300, START + 300]


def test_the_feed_carries_counts_with_a_deadline_and_nothing_else():
    env = tv.environment([], "UTC", now=NOW, events={"alerts": (NOW - 100, 2), "probes": (NOW - 100, 0), "private": (NOW, 1)})
    assert env["security"] == {"alerts": {"count": 2, "ended": NOW - 100, "valid_until": NOW - 100 + tv.SECURITY_TTL},
                               "probes": {"count": 0, "ended": NOW - 100, "valid_until": NOW - 100 + tv.SECURITY_TTL}}
    for bad in (None, {}, [], {"alerts": (NOW + 5, 1)}, {"alerts": (NOW - tv.SECURITY_TTL, 1)}, {"alerts": (NOW, "1")}, {"alerts": (NOW, True)},
                {"alerts": 3}, {"alerts": (NOW,)}):
        assert "security" not in tv.environment([], "UTC", now=NOW, events=bad)


def test_settings_page_checks_both_products():
    good = {"tv.wazuh": "{url: 'https://indexer.example:9200', level: 10, fence: [firewall_drop, 4101], ca: /run/ca.pem, server_name: wazuh}",
            "tv.wazuh_credential": "file:/run/secrets/wazuh", "tv.log_counts": LOGS, "tv.log_token": "env:LOGS"}
    saved = settings_edit.section("tv", good, {})["tv"]
    assert saved["wazuh"]["fence"] == ["firewall_drop", 4101] and saved["log_counts"] == LOGS
    for bad in ({"tv.wazuh": {"url": "http://indexer.example:9200"}}, {"tv.wazuh": {**WAZUH, "level": 0}}, {"tv.wazuh": {**WAZUH, "level": True}},
                {"tv.wazuh": {**WAZUH, "probes": []}}, {"tv.wazuh": {**WAZUH, "fence": ["a b"]}}, {"tv.wazuh": {**WAZUH, "index": "../x"}},
                {"tv.wazuh": {**WAZUH, "server_name": "x"}}, {"tv.wazuh": {**WAZUH, "password": "x"}}, {"tv.wazuh": {"level": 12}},
                {"tv.wazuh_credential": "reader:pw-in-clear"[:6]}, {"tv.log_counts": {"url": LOGS["url"]}}, {"tv.log_counts": {"probes": "x"}},
                {"tv.log_counts": {**LOGS, "probes": " "}}, {"tv.log_counts": {**LOGS, "url": "http://user:pw@logs.example"}},
                {"tv.log_counts": {**LOGS, "other": "x"}}):
        with pytest.raises(settings_edit.EditError):
            settings_edit.section("tv", bad, {})


def test_a_private_certificate_is_checked_by_its_own_name(tmp_path):
    import ssl
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2",
                    "-subj", "/CN=wazuh-indexer", "-addext", "subjectAltName=DNS:wazuh-indexer"], check=True, capture_output=True)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps(alerts(alerts=4, probes=0, fence=0)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cfg = {"url": f"https://127.0.0.1:{server.server_port}", "ca": str(cert), "server_name": "wazuh-indexer"}
        assert tvsecurity.wazuh_counts(cfg, "reader:pw", START)["alerts"] == 4
        for wrong in ({"server_name": "other"}, {"server_name": None}, {"ca": None}):
            with pytest.raises(OSError):
                tvsecurity.wazuh_counts({**cfg, **wrong}, "reader:pw", START)
    finally:
        server.shutdown()
        server.server_close()


def test_the_whole_way_to_the_public_feed(tmp_path, monkeypatch):
    monkeypatch.setenv("MADE_UP", "reader:pw")
    settings = config.Settings(raw={"tv": {"wazuh": WAZUH, "wazuh_credential": "env:MADE_UP", "log_counts": LOGS}})
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path, log = str(tmp_path / "tv.db"), []
    registry.Registry(path)

    def get(url, **kw):
        return json.dumps(alerts(alerts=1, fence=40) if "_search" in url else lines("5")).encode()

    app = dashboard.build_app(path, shared={"tv_sources": tvsources.Sources(get=get, log=log.append)}, pipeline_collect=lambda row, prev: None)
    with TestClient(app) as client:
        for _ in range(500):
            r = client.get("/api/tv/feed")
            found = r.json()["environment"].get("security") or {}
            if len(found) == 3:
                break
            time.sleep(.01)
    assert {k: v["count"] for k, v in found.items()} == {"alerts": 1, "fence": 40, "probes": 5}
    assert not any(x in r.text for x in ("indexer", "logs.example", "reader", "Failed"))
    assert sorted(log) == ["war room source logs: ok", "war room source wazuh: ok"]
