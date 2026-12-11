import asyncio
import json

from shipops import dashboard as d
from shipops import registry, shortlink

URL = "https://claude.com/cai/oauth/authorize?code=true&client_id=x&redirect_uri=https%3A%2F%2Fplatform.claude.com%2Foauth%2Fcode%2Fcallback&state=s"


def test_codes_are_short_and_random():
    a, b = shortlink.new_code(), shortlink.new_code()
    assert len(a) == 8 and a != b and all(c.isalnum() or c in "-_" for c in a)


def test_fresh_and_resolve():
    x = {**shortlink.remember(URL, now=1000), "login": "needs_login"}
    rows = [{"name": "p", "extra": x}]
    assert shortlink.resolve(rows, x["login_code"], now=1000 + 60) == URL
    assert shortlink.resolve(rows, x["login_code"], now=1000 + shortlink.TTL + 1) is None      # expired
    assert shortlink.resolve(rows, "wrongcode", now=1060) is None
    assert shortlink.resolve(rows, "", now=1060) is None
    done = [{"name": "p", "extra": {**x, "login": "ok"}}]                                    # signed in by now
    assert shortlink.resolve(done, x["login_code"], now=1060) is None
    gone = [{"name": "p", "extra": {**x, **shortlink.FORGET}}]                              # cleared after login
    assert shortlink.resolve(gone, x["login_code"], now=1060) is None


def test_short_url():
    assert shortlink.short_url("https://shipops.example/", "abcd1234") == "https://shipops.example/l/abcd1234"
    assert shortlink.short_url(None, "abcd1234") is None


def _call(app, path):
    out = {}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = {k.decode(): v.decode() for k, v in msg["headers"]}
        elif msg["type"] == "http.response.body":
            out["body"] = out.get("body", b"") + msg.get("body", b"")

    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [], "scheme": "http", "server": ("t", 80), "client": ("127.0.0.1", 1), "root_path": ""}
    asyncio.run(app(scope, receive, send))
    return out


def test_dashboard_redirects_fresh_link_and_hides_full_url(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    fields = shortlink.remember(URL)
    reg.create("gt8", extra={"login": "needs_login", **fields})
    app = d.build_app(str(tmp_path / "r.db"))
    r = _call(app, f"/l/{fields['login_code']}")
    assert r["status"] == 302 and r["headers"]["location"] == URL and r["headers"]["cache-control"] == "no-store"
    api = json.loads(_call(app, "/api/projects")["body"])
    p = api["projects"][0]
    assert p["login_link"] == f"/l/{fields['login_code']}"
    assert "claude.com" not in json.dumps(api)                      # the full sign-in URL never reaches the page
    assert _call(app, "/l/nope1234")["status"] == 410
    reg.update("gt8", extra={"login": "ok", **shortlink.FORGET})
    assert _call(app, f"/l/{fields['login_code']}")["status"] == 410
    assert json.loads(_call(app, "/api/projects")["body"])["projects"][0]["login_link"] is None


def test_onboarding_script_merges_into_existing_claude_json(tmp_path, monkeypatch):
    import subprocess
    from shipops import session
    home = tmp_path / "home"; home.mkdir()
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": "x"}, "theme": "light"}))
    script = session.onboarding_script("hello-shipops")
    subprocess.run(["bash", "-c", script], check=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    d = json.loads((home / ".claude.json").read_text())
    assert d["oauthAccount"] == {"emailAddress": "x"}          # the login is kept
    assert d["theme"] == "light" and d["hasCompletedOnboarding"] is True   # an existing choice is kept
    assert d["fullscreenUpsellSeenCount"] >= 99
    pr = d["projects"][str(home / "shipops" / "hello-shipops")]
    assert pr["hasTrustDialogAccepted"] is True and pr["hasCompletedProjectOnboarding"] is True
    assert oct((home / ".claude.json").stat().st_mode & 0o777) == "0o600"
