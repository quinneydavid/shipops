"""Only fresh, privately joined defensive aggregates can reach the War Room."""
import json
import os
import time
from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, registry, settings_view, tv, tvdefence


def group(start, host="app.demo.example", amount=42, country="FR", source="firewallCustom", action="block"):
    stamp = datetime.fromtimestamp(start, timezone.utc).isoformat().replace("+00:00", "Z")
    return {"dimensions": {"datetimeFiveMinutes": stamp, "clientRequestHTTPHost": host, "securityAction": action,
                           "securitySource": source, "clientCountryName": country}, "count": amount}


def snapshot(*groups, start=900):
    return {"start": start, "complete": True, "groups": list(groups)}


ROUTES = {"app.demo.example": "alpha", "other.demo.example": "alpha", "vm.demo.example": "vm"}
ROWS = [{"name": "alpha", "created": 0, "state": "active", "extra": {"runs_on": "core"}},
        {"name": "vm", "created": 0, "state": "active", "extra": {"runs_on": "vm-only"}}]


def test_only_attributed_blocks_on_explicit_routes():
    report = snapshot(group(900), group(900, "OTHER.demo.example", 3, "DE", "firewallManaged"),
                      group(900, "vm.demo.example", 4), group(900, "app.demo.example.bad.example", 6),
                      *(group(900, action=k) for k in ("log", "challenge", "managedChallenge", "skip", "jschallenge")))
    blocks, other = tvdefence.edge(report, ROUTES, ROWS, 1200)
    assert set(blocks) == {"alpha"}
    assert tv.project({"waf": blocks["alpha"]}, 1200) == {"waf": {"blocked": 45, "ended": 1200}, "waf_valid_until": 1800}
    assert other == {"blocked": 10, "observed_at": 1200}
    assert tvdefence.edge(report, {}, ROWS, 1200) == ({}, None)
    for overrides in ({"created": 901}, {"state": "retired"}, {"extra": {"public": True}}):
        assert not tvdefence.edge(report, ROUTES, [dict(ROWS[0], **overrides)], 1200)[0]


@pytest.mark.parametrize("report", [
    snapshot(group(900), group(900)), snapshot(group(600)), snapshot(group(900), None),
    snapshot(group(900, amount=False)), snapshot(group(900, amount=1.5)), snapshot(group(900, amount=-1)),
    snapshot(group(900, amount=2**53)), snapshot(group(900, amount=2**53-1), group(900, country="DE")),
    snapshot(group(901), start=901), dict(snapshot(group(900)), complete=False),
])
def test_incomplete_or_ambiguous_edge_windows_fail_closed(report):
    assert tvdefence.edge(report, ROUTES, ROWS, 1300) == ({}, None)


def test_no_renewal_no_attribution_and_no_raw_fields():
    assert tvdefence.edge(snapshot(group(900)), ROUTES, ROWS, 1199) == ({}, None)
    assert tvdefence.edge(snapshot(group(900)), ROUTES, ROWS, 1800) == ({}, None)
    for country in ["XX", "ZZ", "192.0.2.9", "free text", [], None]:
        waf = {"country": country, "source": "private", "blocked": 2, "observed_at": 1200, "host": "demo.example"}
        assert tv.project({"waf": waf}, 1300)["waf"] == {"blocked": 2, "ended": 1200}
        for at in [1199, 1800]:
            assert tv.project({"waf": waf, "waf_valid_until": 9999}, at) == {}
    for source in tv.EDGE_SOURCES:
        waf = {"observed_at": 1200, "blocked": 2, "source": source}
        assert tv.project({"waf": waf}, 1200)["waf"]["source"] == source


def test_independent_scan_clock_and_zero():
    scan = {"observed_at": 100, "open": 0}
    assert tv.project({"cve": scan}, 100) == {"cve": {"open": 0, "scanned": 100}, "cve_valid_until": 86500}
    assert tv.project({"cve": scan, "cve_valid_until": 100000}, 99) == {}
    assert tv.project({"cve": scan}, 86500) == {"cve_pending": True}
    assert tv.project({"cve_pending": True}, 100) == {}
    for bad in [{"open": True}, {"open": 2**53}, {"open": -1}, {"critical": 1}, {"critical": False},
                {"observed_at": "private"}, {"details": "private"}, {"open": 2.5}]:
        assert tv.project({"cve": dict(scan, **bad)}, 100) == {}


def test_feed_end_to_end_and_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    path = str(tmp_path / "tv.db")
    reg = registry.Registry(path)
    reg.create("alpha", state="active", extra={"runs_on": "core"})
    reg.create("vm", state="active", extra={"runs_on": "vm-only"})
    start = int(time.time()) // 300 * 300 - 300
    with reg.db:
        reg.db.execute("UPDATE projects SET created=?", (start-600,))
    def put(key, data):
        dest = tmp_path / key
        dest.write_text(json.dumps(data))
        monkeypatch.setenv("SHIPOPS_TV_" + key + "_FILE", str(dest))
    put("PUBLIC_ROUTES", ROUTES)
    put("EDGE", snapshot(group(start), group(start, "private.example", 7), start=start))
    put("CVE", {"alpha": {"observed_at": start, "open": 3, "critical": 1},
                "vm": {"observed_at": start, "open": 0}, "private": {"open": 5}})

    parses = []
    loads = json.loads

    def count_loads(data, **kwargs):
        if kwargs.get("object_pairs_hook"):
            parses.append(1)
        return loads(data, **kwargs)

    monkeypatch.setattr(json, "loads", count_loads)

    def read(shared=None):
        with TestClient(dashboard.build_app(path, shared=shared, pipeline_collect=lambda row, prev: None)) as client:
            result = client.get("/api/tv/feed")
            assert result.status_code == 200
            assert ".example" not in result.text and "private" not in result.text
            feed = result.json()
            assert not feed["events"]
            return {p["name"]: p for p in feed["projects"]}, feed["environment"]

    shared = {}
    board, env = read(shared)
    assert len(parses) == 3
    assert read(shared) == (board, env)
    assert len(parses) == 3
    assert board["alpha"]["waf"] == {"blocked": 42, "ended": start + 300, "source": "firewallCustom", "country": "FR"}
    assert board["alpha"]["waf_valid_until"] == start + 900
    assert env["unassigned_blocks"] == 7 and env["unassigned_valid_until"] == start + 900
    assert board["alpha"]["cve"] == {"open": 3, "critical": 1, "scanned": start}
    assert board["vm"]["cve"] == {"open": 0, "scanned": start} and "waf" not in board["vm"]
    assert read() == (board, env)
    assert len(parses) == 6  # a fresh dashboard reads all three files again
    reg.update("alpha", extra={"provider": "claude"})
    put("CVE", {"alpha": {"observed_at": start - 10, "open": 0}})
    put("EDGE", snapshot(group(start, amount=8), start=start))
    alpha = read()[0]["alpha"]
    assert "cve" not in alpha and "waf" not in alpha
    put("CVE", {"alpha": {"observed_at": start + 1, "open": 0}})
    put("EDGE", {})
    board, env = read()
    assert board["alpha"]["cve"] == {"open": 0, "scanned": start + 1} and "unassigned_blocks" not in env


def test_cached_reports_follow_replacements_eligibility_and_expiry(tmp_path, monkeypatch):
    cache = {}

    def put(key, data):
        path = tmp_path / key
        path.write_text(json.dumps(data))
        monkeypatch.setenv("SHIPOPS_TV_" + key + "_FILE", str(path))
        return path

    def poll(rows=ROWS, now=1200):
        return tvdefence.observations(rows, now, cache=cache)

    routes = put("PUBLIC_ROUTES", ROUTES)
    report = put("EDGE", snapshot(group(900)))
    scan = put("CVE", {"alpha": {"open": 1, "observed_at": 100}})
    scans, blocks, _ = poll()
    assert blocks["alpha"]["blocked"] == 42
    assert poll()[1] is blocks
    assert poll(now=1800)[1:] == ({}, None)
    assert poll([dict(ROWS[0], state="retired")])[1:] == ({}, {"observed_at": 1200, "blocked": 42})
    assert poll()[1] == blocks

    # A new inode can have the exact same size and modification time.
    stamp = report.stat().st_mtime_ns
    replacement = tmp_path / "new"
    replacement.write_text(json.dumps(snapshot(group(900, amount=43))))
    os.utime(replacement, ns=(stamp, stamp))
    replacement.replace(report)
    current = poll()
    assert current[1]["alpha"]["blocked"] == 43 and current[0] is scans
    stamp = scan.stat().st_mtime_ns + 10**9
    scan.write_text(json.dumps({"alpha": {"open": 0, "observed_at": 101}}))
    os.utime(scan, ns=(stamp, stamp))
    assert poll()[0]["alpha"]["open"] == 0
    routes.write_text(json.dumps({"app.demo.example": "vm"}))
    assert poll()[1:] == ({}, {"observed_at": 1200, "blocked": 43})
    routes.unlink()
    assert poll()[1:] == ({}, None)


def test_cached_reports_never_mask_missing_or_rejected_files(tmp_path, monkeypatch):
    path = tmp_path / "scans"
    monkeypatch.setenv("SHIPOPS_TV_CVE_FILE", str(path))
    for key in ("EDGE", "PUBLIC_ROUTES"):
        monkeypatch.delenv("SHIPOPS_TV_" + key + "_FILE", raising=False)
    cache = {}

    def scans():
        return tvdefence.observations(ROWS, 1200, cache=cache)[0]

    path.write_text('{"alpha": {"open": 2, "observed_at": 100}}')
    assert scans()["alpha"]["open"] == 2
    saved = tmp_path / "saved"
    path.rename(saved)
    assert scans() == {}
    path.symlink_to(saved)
    assert scans() == {}
    path.unlink()
    os.mkfifo(path)
    assert scans() == {}
    path.unlink()
    saved.rename(path)
    assert scans()["alpha"]["open"] == 2
    path.write_text('{"alpha": {}, "alpha": {}}')
    assert scans() == {}
    path.write_text(" " * 65537)
    assert scans() == {}
