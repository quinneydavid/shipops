"""shipops publish: snapshot + scans + fresh public repo; refusals; the gate needs the owner's word."""
import json
import subprocess
from pathlib import Path

from shipops import publish, repos


class S:
    def __init__(self, **kv):
        self.kv = {"git.org": "lab", "publish.forbidden": [r"example\.internal"],
                   "git.owners": {"personal": {"private": ["lab"], "public": ["me"]}},
                   "git.accounts": {"lab": {"kind": "org"}, "me": {"kind": "user", "token": "vault:x#T"}}, **kv}

    def get(self, k, d=None):
        return self.kv.get(k, d)

    def require(self, k):
        return self.kv[k]

    def secret(self, ref):
        return "github_pat_x"


def test_internal_names(tmp_path):
    lan, ip = "db" + ".lan", ".".join(["10", "1", "2", "3"])        # built here so this file itself scans clean
    (tmp_path / "a.md").write_text(f"host {lan} here\nok line\nsee {ip}\nDOI 10.1.1.577\n")
    (tmp_path / "b.py").write_text("URL = 'https://app.corp.example'\n")
    (tmp_path / "c.bin").write_bytes(b"\xff\xfe\x00")
    hits = publish.internal_hits(tmp_path, [r"corp\.example"])
    assert hits == [f"a.md:1: {lan}", f"a.md:3: {ip}", "b.py:1: corp.example"]


def scanners_clean(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 0, "[]", "")


def test_missing_scanner_is_a_problem(tmp_path):
    def run(cmd, **kw):
        raise FileNotFoundError
    probs = publish.scans(tmp_path, S(), run)
    assert "gitleaks not installed" in probs and "trufflehog not installed" in probs


def test_gitleaks_findings_are_listed(tmp_path):
    def run(cmd, **kw):
        if cmd[0] == "gitleaks":
            return subprocess.CompletedProcess(cmd, 3, json.dumps([{"RuleID": "aws-key", "File": f"{tmp_path}/x.env", "StartLine": 2}]), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    assert publish.scans(tmp_path, S(), run) == ["gitleaks: aws-key in x.env:2"]


class App:
    org = "lab"

    def for_owner(self, o):
        return self


def fake_snapshot(files):
    def snap(gh, repo, dest, exclude, run):
        dest.mkdir(parents=True)
        for k, v in files.items():
            (dest / k).write_text(v)
        return "abc123def4567890"
    return snap


def test_dry_run_then_refusal(monkeypatch):
    monkeypatch.setattr(publish, "scans", lambda root, s, run: [])
    monkeypatch.setattr(publish, "snapshot", fake_snapshot({"README.md": "hi"}))
    out = publish.publish(S(), {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: App())
    assert out["dry_run"] and out["to"] == "me/shop" and out["from"] == "lab/shop@abc123def456" and out["files"] == 1
    monkeypatch.setattr(publish, "scans", lambda root, s, run: ["internal name: README.md:1: db.example.internal"])
    out = publish.publish(S(), {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: App(), yes=True)
    assert not out["ok"] and out["refused"] == ["internal name: README.md:1: db.example.internal"]


def test_publish_creates_the_public_repo_from_the_snapshot(monkeypatch):
    monkeypatch.setattr(publish, "scans", lambda root, s, run: [])
    monkeypatch.setattr(publish, "snapshot", fake_snapshot({"README.md": "hi"}))
    seen = {}

    def create(settings, name, account, vis, **kw):
        seen.update(name=name, account=account, vis=vis, seed=Path(kw["seed_from"]).name, msg=kw["seed_message"])
        return {"ok": True, "repo": f"{account}/{name}", "protected": True}
    monkeypatch.setattr(repos, "create", create)
    out = publish.publish(S(), {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: App(), yes=True)
    assert out["ok"] and seen == {"name": "shop", "account": "me", "vis": "public", "seed": "s", "msg": "Public release of shop"}


def test_no_repo():
    assert "no repo" in publish.publish(S(), {"name": "x", "repo": None}, lambda: App())["error"]


def test_user_account_repo_made_with_its_token(monkeypatch):
    calls = []
    monkeypatch.setattr(repos, "user_api", lambda tok, m, path, body=None: calls.append((tok, m, path, body)) or {})
    monkeypatch.setattr(repos, "_seed", lambda *a, **k: True)

    class GH:
        org = "lab"

        def for_owner(self, o):
            self.org = o
            return self

        def repo_info(self, n):
            from shipops.github import GitHubError
            raise GitHubError("-> 404")

        def protect_main(self, n):
            pass
    out = repos.create(S(), "tool", owner="personal", visibility="public", gh_factory=lambda: GH())
    assert out["ok"] and calls == [("github_pat_x", "POST", "/user/repos", {"name": "tool", "private": False, "auto_init": False})]
    assert repos.creation_method(S(), "me") == "token" and repos.creation_method(S(), "lab") == "app"


def test_gate_publish_needs_the_word(tmp_path, monkeypatch):
    from shipops import gate
    from shipops.registry import Registry
    reg = Registry(tmp_path / "r.db")
    reg.create("shop", repo="lab/shop", owner="personal", extra={})
    out = gate.handle("shop", "publish", S(), reg, gh=App())
    assert out["refused"] and "publish shop" in out["refused"][0]
    gate.handle("shop", "log-prompt", S(), reg, stdin_text="publish shop", gh=App())
    monkeypatch.setattr(publish, "publish", lambda s, p, f, yes: {"ok": True, "repo": "me/shop"})
    assert gate.handle("shop", "publish", S(), reg, gh=App())["ok"]
    assert reg.get("shop")["extra"]["public_repo"] == "me/shop"
