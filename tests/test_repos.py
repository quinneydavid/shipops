"""Repos in any of the owner's accounts and orgs, public or private."""
import subprocess

import pytest

from shipops import repos
from shipops.github import GitHubError


class S:
    def __init__(self, **kv):
        self.kv = {"git.org": "lab", "git.repo_helper.template_path": "TPL",
                   "git.accounts": {"lab": {"kind": "org", "owner": "personal"},
                                    "work-org": {"kind": "org", "owner": "nutanix"},
                                    "me": {"kind": "user", "owner": "personal", "gh_config_dir": "~/.gh-me"},
                                    "work-me": {"kind": "user", "owner": "nutanix"}}, **kv}

    def get(self, k, d=None):
        return self.kv.get(k, d)

    def require(self, k):
        return self.kv[k]


class FakeGH:
    def __init__(self, org, existing=(), protect_ok=True):
        self.org, self.existing, self.protect_ok, self.calls = org, set(existing), protect_ok, []

    def for_owner(self, owner):
        self.org = owner
        return self

    def repo_info(self, name):
        if name not in self.existing:
            raise GitHubError("GET -> 404")
        return {}

    def api(self, method, path, body=None):
        self.calls.append((method, path, body))
        self.existing.add(body["name"])
        return {}

    def branch_sha(self, name):
        raise GitHubError("-> 404")

    def token(self, repositories=None, permissions=None):
        return {"token": "t"}

    def protect_main(self, name):
        if not self.protect_ok:
            raise GitHubError("PUT -> 403: Upgrade to GitHub Pro")
        self.calls.append(("protect", name, None))


@pytest.fixture
def seeded(monkeypatch):
    monkeypatch.setattr(repos, "_seed", lambda gh, repo, path, run: True)




def test_target_defaults_and_owner_type():
    s = S()
    assert repos.target(s)["account"] == "lab" and repos.target(s)["visibility"] == "private"
    assert repos.target(s, "work-me", "public")["owner"] == "nutanix"
    with pytest.raises(ValueError):
        repos.target(s, "stranger")


def test_org_repo_made_by_the_app(seeded):
    gh = FakeGH("lab")
    out = repos.create(S(), "shop", "work-org", "public", gh_factory=lambda: gh)
    assert out["ok"] and out["repo"] == "work-org/shop" and out["protected"] and out["owner"] == "nutanix"
    assert gh.calls[0] == ("POST", "/orgs/work-org/repos", {"name": "shop", "private": False, "auto_init": False})


def test_personal_account_uses_its_gh_login_and_reports_no_protection(seeded):
    gh, seen = FakeGH("lab", protect_ok=False), []

    def run(cmd, **kw):
        seen.append((cmd, kw["env"]["GH_CONFIG_DIR"]))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    out = repos.create(S(), "tool", "me", "private", gh_factory=lambda: gh, run=run)
    assert seen[0][0] == ["gh", "repo", "create", "me/tool", "--private"] and seen[0][1].endswith(".gh-me")
    assert out["ok"] and out["protected"] is False and "Pro" in out["protect_error"]


def test_personal_account_without_login_asks_the_owner(seeded):
    out = repos.create(S(), "tool", "work-me", "public", gh_factory=lambda: FakeGH("lab"))
    assert not out["ok"] and out["needs_owner"] and "EMPTY public repo work-me/tool" in out["error"]






class O(S):
    def __init__(self):
        super().__init__()
        self.kv["git.owners"] = {"personal": {"private": ["lab"], "public": ["me"]},
                                 "work": {"private": "work-me", "public": ["work-org", "work-org2"]}}
        self.kv["git.accounts"] = {"lab": {"kind": "org"}, "me": {"kind": "user", "gh_config_dir": "~/.gh-me"},
                                   "work-me": {"kind": "user"}}


def test_owner_and_visibility_pick_the_account():
    s = O()
    assert repos.target(s)["account"] == "lab"                                       # first owner, private
    assert repos.target(s, visibility="public")["account"] == "me"
    t = repos.target(s, owner="work", visibility="private")
    assert (t["account"], t["kind"]) == ("work-me", "user")
    t = repos.target(s, owner="work", visibility="public")
    assert (t["account"], t["kind"], t["owner"]) == ("work-org", "org", "work")      # unlisted kind = org
    assert repos.target(s, account="work-org2")["owner"] == "work"                   # second public org, explicit
    with pytest.raises(ValueError):
        repos.target(s, account="lab", owner="work")                                 # account of another owner
    with pytest.raises(ValueError):
        repos.target(s, owner="nobody")


def test_default_owner_setting():
    s = O()
    s.kv["git.default_owner"] = "work"
    assert repos.target(s, visibility="public")["account"] == "work-org"
