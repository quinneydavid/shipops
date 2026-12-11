"""ShipOps' own GitHub App: manifest, setup pages, owner-aware installations, repo creation, gate routing."""

from shipops import github, githubapp
from shipops.github import GitHub, GitHubError


def test_manifest_has_no_webhook_and_the_needed_permissions():
    m = githubapp.manifest("ShipOps org", "https://shipops.example.org/")
    assert m["redirect_url"] == "https://shipops.example.org/setup/github-app/done"
    assert m["hook_attributes"]["active"] is False and m["public"] is True and m["default_events"] == []
    p = m["default_permissions"]
    assert p["administration"] == "write" and p["organization_self_hosted_runners"] == "write" and p["actions"] == "read"


def test_pages_escape_and_hold_no_secret():
    page = githubapp.start_page("example-org", "ShipOps <x>", "https://s.example.org", state="st")
    assert "organizations/example-org/settings/apps/new?state=st" in page and "ShipOps &lt;x&gt;" in page and "private_key" not in page
    page = githubapp.start_page("example-org", "S", "https://s.example.org", state="st", owners=[("me", "user"), ("example-org", "org")])
    assert 'action="https://github.com/settings/apps/new?state=st"' in page and "me (personal account)" in page
    assert "organizations/example-org/settings/apps/new?state=st" in page


def test_installation_falls_back_to_a_personal_account(monkeypatch):
    calls = []

    def call(self, method, path, token, body=None):
        calls.append(path)
        if path.startswith("/orgs/"):
            raise GitHubError(f"GET {path} -> 404: Not Found")
        return {"id": 42}
    monkeypatch.setattr(GitHub, "_call", call)
    monkeypatch.setattr(github, "app_jwt", lambda *a, **k: "jwt")
    gh = GitHub("1", "key", "org").for_owner("someone")
    assert gh.org == "someone" and gh.installation_id() == 42
    assert calls == ["/orgs/someone/installation", "/users/someone/installation"]


def test_create_from_template_and_protect(monkeypatch):
    seen = []
    monkeypatch.setattr(GitHub, "api", lambda self, m, path, body=None: seen.append((m, path, body)) or {})
    gh = GitHub("1", "key", "org")
    gh.create_from_template("shop", "tmpl")
    gh.protect_main("shop")
    assert seen[0][:2] == ("POST", "/repos/org/tmpl/generate") and seen[0][2]["private"] is True
    assert seen[1][1] == "/repos/org/shop/branches/main/protection"
    assert seen[1][2]["required_status_checks"]["contexts"] == ["ci"]


class FakeGH:
    def __init__(self, org):
        self.org, self.tokens = org, []

    def for_owner(self, owner):
        return FakeGH(owner)

    def token(self, repositories=None, permissions=None):
        return {"token": f"{self.org}:{','.join(repositories)}", "expires_at": None}


def test_git_token_for_a_personal_fork_covers_only_that_repo(tmp_path):
    from shipops import gate
    from shipops.registry import Registry

    class S:
        def get(self, k, d=None):
            return {"git.lab_repos": ["gitops", "infra-repo"]}.get(k, d)

        def require(self, k):
            return "org"
    reg = Registry(tmp_path / "r.db")
    reg.create("fork", repo="someone/fork", extra={})
    reg.create("app", repo="org/app", extra={})
    out = gate.handle("fork", "git-token", S(), reg, gh=FakeGH("org"))
    assert out["token"] == "someone:fork"
    out = gate.handle("app", "git-token", S(), reg, gh=FakeGH("org"))
    assert out["token"] == "org:app"                       # the project token never covers the lab repos
    out = gate.handle("fork", "git-token gitops", S(), reg, gh=FakeGH("org"))
    assert out["token"] == "org:gitops,infra-repo"  # read-only lab token from the org install, also for a fork


def test_setup_links_per_account():
    from shipops import repos
    assert repos.links("lab", "org", None, None, "app", None) == []                     # no own App yet: nothing
    assert repos.links("lab", "org", "shipops-x", None, "app", None)[0]["url"] == "https://github.com/apps/shipops-x/installations/new"
    assert repos.links("lab", "org", "shipops-x", 7, "app", None)[0]["url"].endswith("/organizations/lab/settings/installations/7")
    me = repos.links("me", "user", "shipops-x", 8, "manual", None)
    assert me[0]["url"] == "https://github.com/settings/installations/8"
    assert me[1]["label"] == "Create token" and "target_name=me" in me[1]["url"] and me[1]["paste"] is True
    assert [l["label"] for l in repos.links("me", "user", "shipops-x", 8, "token", 400)] == ["Configure"]
    assert repos.links("me", "user", "shipops-x", 8, "token", 12)[1]["label"] == "Renew token"
