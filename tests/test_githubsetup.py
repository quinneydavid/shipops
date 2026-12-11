"""GitHub setup from settings: overlay file, ShipOps' credential store, app/check/token commands (no network)."""
import stat

import pytest

from shipops import config, githubsetup, secretstore
from shipops.github import GitHubError


@pytest.fixture
def settings(tmp_path):
    main = tmp_path / "shipops.yaml"
    main.write_text(f"git:\n  org: lab\n  accounts:\n    me: {{kind: user, gh_config_dir: ~/.gh}}\n"
                    f"  owners:\n    personal: {{private: [lab], public: [me]}}\nsecrets:\n  store: file:{tmp_path}/secrets\n")
    return config.load(str(main))


def test_overlay_merges_on_top_and_never_touches_the_main_file(settings, tmp_path):
    before = (tmp_path / "shipops.yaml").read_text()
    f = config.write_overlay(settings, "github", {"git": {"accounts": {"me": {"token": "file:x"}}}})
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and (tmp_path / "shipops.yaml").read_text() == before
    s = config.load(str(tmp_path / "shipops.yaml"))
    assert s.get("git.accounts")["me"] == {"kind": "user", "gh_config_dir": "~/.gh", "token": "file:x"}


def test_file_store_is_private_and_returns_a_reference(settings, tmp_path):
    ref = secretstore.put(settings, "GITHUB_TOKEN_me", "github_pat_v")
    path = tmp_path / "secrets" / "GITHUB_TOKEN_ME"
    assert ref == f"file:{path}" and path.read_text() == "github_pat_v"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert settings.secret(ref) == "github_pat_v"


def test_app_stores_id_and_key_and_writes_references(settings, tmp_path, capsys):
    rc = githubsetup.app(settings, "abc123", exchange=lambda code: {"id": 99, "pem": "PEM-VALUE-42", "slug": "shipops-lab"})
    assert rc == 0
    s = config.load(str(tmp_path / "shipops.yaml"))
    assert s.get("git.app_name") == "shipops-lab" and s.secret(s.get("git.app_private_key")) == "PEM-VALUE-42"
    assert s.secret(s.get("git.app_id")) == "99" and "PEM-VALUE-42" not in capsys.readouterr().out
    assert githubsetup.app(settings, "bad code!") == 2


def test_token_checks_owner_and_self_tests(settings, tmp_path):
    calls = []

    def call(tok, method, path, body=None):
        calls.append((method, path))
        if path == "/user":
            return {"login": "me"}, {"github-authentication-token-expiration": "2027-11-18 00:00:00 UTC"}
        return {}, {}
    assert githubsetup.token(settings, "me", "github_pat_ok", call=call) == 0
    assert [c[0] for c in calls] == ["GET", "POST", "DELETE"]
    s = config.load(str(tmp_path / "shipops.yaml"))
    acc = s.get("git.accounts")["me"]
    assert acc["token_expires"] == "2027-11-18" and s.secret(acc["token"]) == "github_pat_ok"


def test_token_refusals(settings):
    who = lambda tok, m, p, b=None: ({"login": "someone"}, {})   # noqa: E731
    assert githubsetup.token(settings, "me", "github_pat_x", call=who) == 1
    assert githubsetup.token(settings, "me", "ghp_classic") == 1
    ok, msg = githubsetup.store_token(settings, "lab", "github_pat_x")         # an org on the App: no token
    assert not ok and "uses ShipOps" in msg

    def no_create(tok, m, p, b=None):
        if p == "/user":
            return {"login": "me"}, {}
        raise GitHubError("-> 403")
    assert githubsetup.token(settings, "me", "github_pat_x", call=no_create) == 1


class FakeApp:
    app_id, _key = "1", "k"

    def __init__(self, perms):
        self.perms = perms

    def _call(self, method, path, jwt, body=None):
        if path == "/app/installations":
            return [{"account": {"login": "lab"}, "id": 5}]
        return {"permissions": self.perms}


def test_check_switches_only_for_an_app_that_can_create_repos(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(githubsetup.ghmod, "app_jwt", lambda *a: "jwt")
    monkeypatch.setattr("shipops.repos.ghmod.app_jwt", lambda *a: "jwt")
    settings.raw["git"].update(app_id="file:x", app_private_key="file:y", app_name="shipops-lab")
    assert githubsetup.check(settings, gh_factory=lambda: FakeApp({"contents": "write"})) == 0
    assert settings.get("git.repo_helper.host") is None
    assert githubsetup.check(settings, gh_factory=lambda: FakeApp({"administration": "write"})) == 0
    assert config.load(str(tmp_path / "shipops.yaml")).get("git.repo_helper.host") == "app"


def test_store_refusing_a_test_write_leaves_the_code_unused(settings, monkeypatch):
    used = []
    monkeypatch.setattr(secretstore, "preflight", lambda s: (_ for _ in ()).throw(RuntimeError("403")))
    assert githubsetup.app(settings, "abc123", exchange=lambda c: used.append(c)) == 1 and used == []


def test_key_is_rescued_when_the_store_fails_after_the_exchange(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(secretstore, "preflight", lambda s: None)
    monkeypatch.setattr(secretstore, "put", lambda s, n, v: (_ for _ in ()).throw(RuntimeError("403")))
    assert githubsetup.app(settings, "abc123", exchange=lambda c: {"id": 7, "pem": "PEM-RESCUE", "slug": "s"}) == 0
    f = tmp_path / "rescued-secrets" / "GITHUB_APP_PRIVATE_KEY"
    assert f.read_text() == "PEM-RESCUE" and oct(f.stat().st_mode & 0o777) == "0o600"
    assert config.load(str(tmp_path / "shipops.yaml")).get("git.app_private_key") == f"file:{f}"


def oauth_ok(data):
    from urllib.parse import parse_qs
    q = parse_qs(data.decode())
    assert q["client_id"] == ["cid"] and q["client_secret"] == ["csecret"]
    return {"access_token": "ghu_new" if "refresh_token" in q else "ghu_first", "expires_in": 28800,
            "refresh_token": "ghr_next", "refresh_token_expires_in": 15897600}


def app_settings(settings, tmp_path):
    ref = secretstore.put(settings, "GITHUB_APP_CLIENT_SECRET", "csecret")
    settings.raw["git"].update(app_client_id="cid", app_client_secret=ref)
    return settings


def test_authorized_keeps_a_user_token_only_for_a_configured_personal_account(settings, tmp_path):
    s = app_settings(settings, tmp_path)
    me = lambda tok, m, p, b=None: ({"login": "Me"}, {})          # noqa: E731  (case differs from settings: still me)
    assert githubsetup.authorized(s, "abc123", post=oauth_ok, call=me, now=1000.0) == "me"
    acc = config.load(str(tmp_path / "shipops.yaml")).get("git.accounts")["me"]
    import json
    blob = json.loads(s.secret(acc["user_token"]))
    assert blob["access"] == "ghu_first" and blob["refresh"] == "ghr_next" and acc["user_token_until"]
    other = lambda tok, m, p, b=None: ({"login": "stranger"}, {})  # noqa: E731
    assert githubsetup.authorized(s, "abc123", post=oauth_ok, call=other) is None
    org = lambda tok, m, p, b=None: ({"login": "lab"}, {})        # noqa: E731  an org is not a person
    assert githubsetup.authorized(s, "abc123", post=oauth_ok, call=org) is None


def test_user_access_renews_when_expired(settings, tmp_path):
    s = app_settings(settings, tmp_path)
    githubsetup.authorized(s, "abc123", post=oauth_ok, call=lambda *a, **k: ({"login": "me"}, {}), now=1000.0)
    assert githubsetup.user_access(s, "me", post=oauth_ok, now=2000.0) == "ghu_first"           # still fresh
    assert githubsetup.user_access(s, "me", post=oauth_ok, now=1000.0 + 28800) == "ghu_new"     # renewed
    with pytest.raises(ValueError, match="Authorize"):
        githubsetup.user_access(s, "me", post=oauth_ok, now=1e12)                               # refresh expired too


def test_links_prefer_authorize_once_the_app_exists():
    from shipops import repos
    assert [l["label"] for l in repos.links("me", "user", "app", None, "manual", None, "cid")] == ["Install App"]
    got = repos.links("me", "user", "app", 8, "manual", None, "cid")
    assert [l["label"] for l in got] == ["Configure", "Authorize"] and got[1]["url"].endswith("client_id=cid")
    assert [l["label"] for l in repos.links("me", "user", "app", 8, "oauth", 120, "cid")] == ["Configure"]
    assert [l["label"] for l in repos.links("me", "user", "app", 8, "oauth", 10, "cid")] == ["Configure", "Renew authorization"]
    assert [l["label"] for l in repos.links("me", "user", None, None, "manual", None)] == ["Create token"]   # no App yet


def test_manifest_asks_for_authorization_on_install():
    from shipops import githubapp
    m = githubapp.manifest("S", "https://s.example.org")
    assert m["request_oauth_on_install"] is True and m["callback_urls"] == ["https://s.example.org/setup/github-app/installed"]
