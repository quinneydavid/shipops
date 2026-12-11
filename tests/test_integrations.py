"""ShipOps makes needs.integrations itself: Dispatcharr channel (+ Plex) against in-memory fakes of both APIs."""
import urllib.parse

import pytest

from shipops import integrations as ig


class FakeDispatcharr:
    """Just enough of Dispatcharr 0.31's REST API: lists, create, patch, EPG import (imports on the Nth poll)."""

    def __init__(self, import_after: int = 0):
        self.db = {"sources": [], "groups": [{"id": 1, "name": "News"}], "streams": [], "channels": [], "epgdata": [], "logos": []}
        self.calls, self.n, self.import_after, self.polls = [], 100, import_after, 0

    def _new(self, kind, body):
        self.n += 1
        row = {"id": self.n, **body}
        self.db[kind].append(row)
        return row

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        u = urllib.parse.urlparse(path)
        q = dict(urllib.parse.parse_qsl(u.query))
        parts = [p for p in u.path.split("/") if p][1:]          # drop "api"
        kind = {"epg/sources": "sources", "channels/groups": "groups", "channels/streams": "streams",
                "channels/channels": "channels", "epg/epgdata": "epgdata", "channels/logos": "logos"}.get("/".join(parts[:2]))
        if u.path == "/api/epg/import/":
            return {"success": True}
        if method == "GET":
            if kind == "epgdata":
                self.polls += 1
                if self.polls > self.import_after:
                    for s in self.db["sources"]:
                        if not any(e["epg_source"] == s["id"] for e in self.db["epgdata"]):
                            self.db["epgdata"].append({"id": 900 + s["id"], "tvg_id": "shipops.war-room", "epg_source": s["id"]})
            rows = self.db[kind]
            if "name" in q:
                rows = [r for r in rows if q["name"].lower() in r["name"].lower()]
            return {"results": rows} if kind == "streams" else rows
        if method == "POST":
            if kind == "channels":
                body = {"channel_number": 501.0, **body}
            if kind == "streams":
                body = {"is_custom": True, **body}
            return self._new(kind, body)
        if method == "PATCH":
            row = next(r for r in self.db[kind] if r["id"] == int(parts[2]))
            row.update(body)
            return row
        raise AssertionError(path)


P = {"channel": "ShipOps War Room", "stream": "http://tv.example:8750/tv/stream.m3u8",
     "guide": "http://ops.example:8740/tv/guide.xml", "tvg_id": "shipops.war-room"}
SVC = {"provider": "dispatcharr", "url": "http://dispatcharr.example:9191", "api_key": "env:K"}


def test_dispatcharr_creates_everything_once_and_rerun_is_a_noop():
    d = FakeDispatcharr()
    line = ig.run_iptv(None, SVC, P, dispatcharr=d, sleep=lambda _: None)
    assert "guide source 'ShipOps War Room (ShipOps)'" in line and "group 'ShipOps'" in line
    assert "stream 'ShipOps War Room'" in line and "channel 'ShipOps War Room' (number 501.0)" in line
    ch = d.db["channels"][0]
    assert ch["streams"] == [d.db["streams"][0]["id"]] and ch["epg_data_id"] == 900 + d.db["sources"][0]["id"]
    assert ch["channel_group_id"] == d.db["groups"][1]["id"] and "channel_profile_ids" not in ch   # all profiles: Plex sees it
    assert d.db["sources"][0]["source_type"] == "xmltv" and d.db["sources"][0]["url"] == P["guide"]
    n = len(d.calls)
    assert ig.run_iptv(None, SVC, P, dispatcharr=d, sleep=lambda _: None) == "unchanged"
    assert not any(m in ("POST", "PATCH") for m, _ in d.calls[n:])


def test_guide_imported_later_links_the_channel_or_fails_for_a_retry():
    d = FakeDispatcharr(import_after=2)                # Dispatcharr imports the XMLTV in the background
    line = ig.run_iptv(None, SVC, P, dispatcharr=d, sleep=lambda _: None)
    assert "epg_data_id" in line and d.db["channels"][0]["epg_data_id"]
    slow = FakeDispatcharr(import_after=99)
    with pytest.raises(ig.IntegrationError, match="linked to it on the next run"):
        ig.run_iptv(None, SVC, P, dispatcharr=slow, wait_tries=2, sleep=lambda _: None)
    assert slow.db["channels"]                         # everything else is made already


def test_changed_stream_url_is_updated_not_duplicated():
    d = FakeDispatcharr()
    ig.run_iptv(None, SVC, P, dispatcharr=d, sleep=lambda _: None)
    line = ig.run_iptv(None, SVC, {**P, "stream": "http://tv2.example/tv/stream.m3u8"}, dispatcharr=d, sleep=lambda _: None)
    assert line == "stream 'ShipOps War Room' updated" and len(d.db["streams"]) == 1
    assert d.db["streams"][0]["url"] == "http://tv2.example/tv/stream.m3u8"


def test_missing_settings_or_params_are_clear():
    with pytest.raises(ig.IntegrationError, match="url and api_key"):
        ig.run_iptv(None, {"provider": "dispatcharr"}, P, dispatcharr=FakeDispatcharr())
    with pytest.raises(ig.IntegrationError, match="needs stream="):
        ig.run_iptv(None, SVC, {"channel": "x"}, dispatcharr=FakeDispatcharr())


class FakePlex:
    def __init__(self, enabled=("1", "2"), host="dispatcharr.example", drop=False):
        self.rows = [{"deviceIdentifier": n, "lineupIdentifier": n, "enabled": "1" if n in enabled else "0"} for n in ("1", "2", "3")]
        self.host, self.drop, self.calls = host, drop, []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        if method == "GET" and path == "/livetv/dvrs":
            return {"MediaContainer": {"Dvr": [{"key": "7", "Device": [{"key": "12", "uri": f"http://{self.host}:9191", "ChannelMapping": self.rows}]}]}}
        if method == "PUT":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
            on = q["channelsEnabled"][0].split(",")
            if self.drop:                                 # misbehaves once, like a Plex that ignored part of the map
                on, self.drop = on[-1:], False
            ids = {k[len("channelMapping["):-1] for k in q if k.startswith("channelMapping[")}
            self.rows = [{"deviceIdentifier": i, "lineupIdentifier": i, "enabled": "1" if i in on else "0"} for i in sorted(ids)]
            return {}
        if method == "POST":
            return {}
        raise AssertionError(path)


def test_plex_enables_our_channel_keeps_the_others_and_reloads_the_guide():
    px = FakePlex()
    out = ig.plex_ensure(px, dispatcharr_url="http://dispatcharr.example:9191", number="501")
    assert out == ["Plex: channel 501 enabled", "Plex: guide reloaded"]
    assert {r["deviceIdentifier"] for r in px.rows if r["enabled"] == "1"} == {"1", "2", "501"}
    n = len(px.calls)
    assert ig.plex_ensure(px, dispatcharr_url="http://dispatcharr.example:9191", number="501") == []   # nothing to do
    assert all(m == "GET" for m, _ in px.calls[n:])


def test_plex_restores_the_map_if_channels_were_dropped():
    px = FakePlex(drop=True)
    with pytest.raises(ig.IntegrationError, match="previous map restored"):
        ig.plex_ensure(px, dispatcharr_url="http://dispatcharr.example:9191", number="501")
    assert {r["deviceIdentifier"] for r in px.rows if r["enabled"] == "1"} == {"1", "2"}


def test_plex_refuses_to_guess_unusual_maps_and_unknown_tuners():
    with pytest.raises(ig.IntegrationError, match="other guide ids"):
        ig.plex_channelmap_plan([{"deviceIdentifier": "1", "lineupIdentifier": "bbc.uk", "enabled": "1"}], "501")
    with pytest.raises(ig.IntegrationError, match="no Plex DVR tuner points at"):
        ig.plex_ensure(FakePlex(host="other.example"), dispatcharr_url="http://dispatcharr.example:9191", number="501")


def test_whole_step_with_plex():
    class S:
        def secret(self, ref):
            return "x"
    d, px = FakeDispatcharr(), FakePlex()
    svc = {**SVC, "plex": {"url": "http://plex.example:32400", "token": "env:T"}}
    line = ig.run_iptv(S(), svc, P, dispatcharr=d, plex=px, sleep=lambda _: None)
    assert line.endswith("Plex: channel 501 enabled; Plex: guide reloaded")
    assert ig._number(501.0) == "501" and ig._number(501.5) == "501.5"


def test_params_from_needs_item():
    from shipops import config, needs
    s = config.Settings(raw={"needs": {"integrations": {"iptv": {}}}})
    it = next(i for i in needs.resolve({"integrations": [{"service": "iptv", **P}]}, s) if i.kind == "integration")
    assert ig.params(it) == P


def test_apply_makes_the_integration_and_closes_the_old_request(tmp_path, monkeypatch):
    from shipops import apply, config, needs, registry
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("shop", repo="example-org/shop", ip="192.0.2.5", state="active")
    s0 = config.Settings(raw={"needs": {"integrations": {"iptv": {}}}})
    wanted = needs.resolve({"integrations": [{"service": "iptv", **P}]}, s0)
    old = apply.extended_steps(s0, reg, reg.get("shop"), wanted, None)            # before: a request for the operator
    apply.run(old, yes=True, allow_downtime=False, out=lambda *_: None)
    assert [r["state"] for r in reg.requests("shop")] == ["open"]
    s1 = config.Settings(raw={"needs": {"integrations": {"iptv": SVC}}})
    assert apply.settings_fingerprint(s0) != apply.settings_fingerprint(s1)       # the tick re-runs on this change
    seen = {}
    monkeypatch.setitem(ig.PROVIDERS, "dispatcharr", lambda settings, svc, p: seen.update(p) or "channel 'x'")
    steps = apply.extended_steps(s1, reg, reg.get("shop"), wanted, None)
    assert [(st.name, st.how) for st in steps] == [("integration", "auto")]
    assert apply.run(steps, yes=True, allow_downtime=False, out=lambda *_: None) == 0
    assert seen == P and [r["state"] for r in reg.requests("shop", ("done",))] == ["done"]


def test_logo_is_made_once_and_set_on_the_channel():
    d = FakeDispatcharr()
    p = {**P, "logo": "http://ops.example:8740/static/tv/logo.png"}
    line = ig.run_iptv(None, SVC, p, dispatcharr=d, sleep=lambda _: None)
    assert "logo 'ShipOps War Room'" in line and d.db["channels"][0]["logo_id"] == d.db["logos"][0]["id"]
    assert ig.run_iptv(None, SVC, p, dispatcharr=d, sleep=lambda _: None) == "unchanged" and len(d.db["logos"]) == 1
    d2 = FakeDispatcharr()
    ig.run_iptv(None, SVC, P, dispatcharr=d2, sleep=lambda _: None)                   # an existing channel gets it later
    assert ig.run_iptv(None, SVC, p, dispatcharr=d2, sleep=lambda _: None) == "logo 'ShipOps War Room'; channel 'ShipOps War Room' updated (logo_id)"
