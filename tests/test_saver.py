"""Screensaver keys and the read-only screensaver listener (shipops/saver.py, dashboard saver_mode)."""
import os
import subprocess
from pathlib import Path

from starlette.testclient import TestClient

from shipops import dashboard as d, registry, saver, screensaver


def test_key_shape_hash_and_strip():
    k = saver.new_key()
    assert saver.valid_shape(k) and screensaver.KEY_RE.match(k)
    assert not saver.valid_shape("ssk_short") and not saver.valid_shape(None) and not saver.valid_shape(k + "x")
    assert saver.key_hash(k) == saver.key_hash(k) and k not in saver.key_hash(k)
    assert saver.strip_key("/", "k=abc") == "/" and saver.strip_key("/war", "a=1&k=abc&b=2") == "/war?a=1&b=2"


def test_allowed_paths_and_sanitize():
    assert saver.allowed_path("/api/projects") and saver.allowed_path("/static/js/app.js")
    for p in ("/api/settings", "/api/projects/x", "/screensaver/install.sh", "/api/events", "/l/abc", "/static/../x"):
        assert not saver.allowed_path(p), p
    out = saver.sanitize_projects({"csrf": "t", "operator": {"name": "x"}, "system": [1], "summary": {},
                                   "projects": [{"name": "a", "login_link": "/l/x", "requests": [{"what": "w"}],
                                                 "session_url": "u", "stage": "live"}]})
    assert "csrf" not in out and "operator" not in out and "system" not in out and out["saver"] is True
    assert out["projects"] == [{"name": "a", "stage": "live"}]


def test_key_name():
    assert saver.key_name("  my laptop<script> ", None) == "my laptopscript"
    assert saver.key_name("", "Mozilla/5.0 (X11; Linux x86_64)", 0).startswith("Linux ")


def _setup(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("gt8", extra={"idea": "x"})
    key = saver.new_key()
    kid = reg.saver_key_add("laptop", saver.key_hash(key))
    app = d.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None, saver_mode=True)
    return reg, key, kid, TestClient(app, base_url="https://saver.example.org")


def test_saver_listener_needs_a_key_then_a_cookie(tmp_path):
    reg, key, kid, c = _setup(tmp_path)
    assert c.get("/healthz").status_code == 200                       # the launcher's reachability check
    assert c.get("/").status_code == 401 and c.get("/api/projects").status_code == 401
    assert c.get("/", params={"k": saver.new_key()}).status_code == 401
    r = c.get("/", params={"k": key}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/" and saver.COOKIE in r.headers["set-cookie"]
    assert "httponly" in r.headers["set-cookie"].lower()
    c.cookies.set(saver.COOKIE, key)
    assert c.get("/").status_code == 200
    data = c.get("/api/projects").json()
    assert data["saver"] and "csrf" not in data and data["projects"][0]["name"] == "gt8"
    assert c.get("/api/tv").json()["stream_url"] is None
    assert reg.saver_keys()[0]["last_seen"]


def test_saver_listener_is_read_only_and_narrow(tmp_path):
    reg, key, kid, c = _setup(tmp_path)
    c.cookies.set(saver.COOKIE, key)
    for p in ("/api/settings", "/api/projects/gt8", "/screensaver/install.sh", "/api/screensaver/keys", "/metrics"):
        assert c.get(p).status_code == 404, p
    assert c.post("/api/requests/1", json={}).status_code == 405
    assert c.post("/api/settings/section/dashboard", json={}).status_code == 405


def test_revoked_key_stops_working(tmp_path):
    reg, key, kid, _ = _setup(tmp_path)
    assert reg.saver_key_revoke(kid) and not reg.saver_key_revoke(kid)
    app = d.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None, saver_mode=True)
    c = TestClient(app)
    c.cookies.set(saver.COOKIE, key)
    assert c.get("/api/projects").status_code == 401


def test_main_app_lists_keys_but_never_the_key(tmp_path):
    reg, key, kid, _ = _setup(tmp_path)
    c = TestClient(d.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    body = c.get("/api/screensaver/keys").text
    assert "laptop" in body and key not in body and saver.key_hash(key) not in body
    assert c.post(f"/api/screensaver/keys/{kid}/revoke").status_code == 403      # no CSRF token / origin


def test_bundle_with_key_installs_without_sign_in(tmp_path):
    key = saver.new_key()
    script = tmp_path / "i.sh"
    script.write_text(screensaver.bundle("https://saver.example.org", key))
    env = {**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config")}
    r = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    conf = tmp_path / ".config/shipops/screensaver.env"
    assert conf.read_text() == f"SHIPOPS_URL=https://saver.example.org\nSHIPOPS_SCREENSAVER_KEY={key}\n"
    assert oct(conf.stat().st_mode & 0o777) == "0o600" and "no sign-in needed" in r.stdout
    try:
        screensaver.bundle("https://saver.example.org", "ssk_$(rm -rf ~)")
        raise AssertionError("odd key accepted")
    except ValueError:
        pass
    launcher = (Path(screensaver.HERE) / "shipops-screensaver").read_text()
    assert '--app="$URL/$KEYQ#/war' in launcher


def test_installer_download_makes_a_key_when_the_saver_address_is_set(tmp_path, monkeypatch):
    from shipops import config

    class S:
        raw = {}
        def get(self, path, default=None):
            return {"dashboard.screensaver_url": "https://saver.example.org"}.get(path, default)
    monkeypatch.setattr(config, "load", lambda *a, **k: S())
    reg = registry.Registry(tmp_path / "r.db")
    c = TestClient(d.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    body = c.get("/screensaver/install.sh", headers={"user-agent": "X11; Linux"}).text
    keys = reg.saver_keys()
    assert len(keys) == 1 and keys[0]["name"].startswith("Linux")
    assert "install.sh https://saver.example.org ssk_" in body
    assert c.get("/api/screensaver/keys").json()["enabled"] is True
