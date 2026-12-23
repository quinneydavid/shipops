"""shipops publish: snapshot + scans + fresh public repo; refusals; the gate needs the owner's word."""
import json
import subprocess
from pathlib import Path

import pytest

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
    assert out["ok"] and seen == {"name": "shop", "account": "me", "vis": "public", "seed": "s", "msg": "Public release of shop from shop@abc123def456"}


AUTHOR = "Pat Example <1+pat@users.noreply.github.com>"


def test_publish_author_from_settings_or_project(monkeypatch):
    monkeypatch.setattr(publish, "scans", lambda root, s, run: [])
    monkeypatch.setattr(publish, "snapshot", fake_snapshot({"README.md": "hi"}))
    seen = {}
    monkeypatch.setattr(repos, "create", lambda *a, **kw: seen.update(author=kw.get("seed_author")) or {"ok": True})
    proj = {"name": "shop", "repo": "lab/shop", "owner": "personal"}
    publish.publish(S(), proj, lambda: App(), yes=True)
    assert seen["author"] is None                                  # not set: ShipOps stays the author
    assert publish.publish(S(**{"publish.author": AUTHOR}), proj, lambda: App())["author"] == AUTHOR
    publish.publish(S(**{"publish.author": AUTHOR}), proj, lambda: App(), yes=True)
    assert seen["author"] == AUTHOR
    other = "Sam Example <sam@example.org>"
    publish.publish(S(**{"publish.author": AUTHOR, "publish.projects": {"shop": {"author": other}}}), proj, lambda: App(), yes=True)
    assert seen["author"] == other                                 # per project wins
    publish.publish(S(**{"publish.author": "Sam Example sam@example.org"}), proj, lambda: App(), yes=True)
    assert seen["author"] == other                                 # brackets lost on the way: put back
    out = publish.publish(S(**{"publish.author": "just a name"}), proj, lambda: App(), yes=True)
    assert not out["ok"] and "Name <email>" in out["error"]


def test_normalize_author():
    assert repos.normalize_author("Pat Example 1+pat@users.noreply.github.com") == "Pat Example <1+pat@users.noreply.github.com>"
    assert repos.normalize_author(" Pat Example <pat@example.org> ") == "Pat Example <pat@example.org>"
    assert repos.normalize_author("Pat pat@example.org>") == "Pat <pat@example.org>"
    assert repos.normalize_author("pat@example.org") == "pat@example.org"            # no name: left to be refused
    assert repos.normalize_author("just a name") == "just a name"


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
    monkeypatch.setattr(publish, "publish", lambda s, p, f, yes: {"ok": True, "dry_run": True, "from": "lab/shop@abc",
                                                                   "to": "me/shop", "files": 3})
    out = gate.handle("shop", "publish", S(), reg, gh=App())        # no word: on the owner's list instead
    assert out["asked"] and "run publish shop --yes" in out["next"]
    r = reg.requests("shop")[0]
    assert r["for_whom"] == "owner" and "publish shop: lab/shop@abc -> me/shop" in r["what"]
    assert gate.handle("shop", "publish", S(), reg, gh=App())["request"] == r["id"]   # asked again: the same item
    gate.handle("shop", "log-prompt", S(), reg, stdin_text="publish shop", gh=App())
    monkeypatch.setattr(publish, "publish", lambda s, p, f, yes: {"ok": True, "repo": "me/shop"})
    assert gate.handle("shop", "publish", S(), reg, gh=App())["ok"]
    assert reg.get("shop")["extra"]["public_repo"] == "me/shop"


@pytest.mark.parametrize("res, sent", [({"seeded": True}, True), ({"updated": True, "pr": 4}, True), ({"tags": ["v1.0.0"]}, True),
                                       ({"updated": False, "pr": 4, "note": "CI still running on the public copy"}, False),
                                       ({"updated": False, "tags": [], "note": "the public copy already matches this snapshot"}, False)])
def test_one_audit_row_a_publish_says_whether_anything_went_out(tmp_path, monkeypatch, res, sent):
    from types import SimpleNamespace

    from shipops import cli, gate
    from shipops.registry import Registry
    reg = Registry(tmp_path / "r.db")
    reg.create("shop", repo="lab/shop", owner="personal", extra={})
    monkeypatch.setattr(publish, "publish", lambda *a, **k: {"ok": True, "from": "lab/shop@abc", "repo": "me/shop", **res})
    gate.handle("shop", "log-prompt", S(), reg, stdin_text="publish shop", gh=App())
    gate.handle("shop", "publish", S(), reg, gh=App())
    rows = [a for a in reg.audit_log("shop") if a["action"] == "published"]
    assert [json.loads(a["detail"])["sent"] for a in rows] == [sent]
    cli.cmd_publish(SimpleNamespace(name="shop", to=None, as_name=None, yes=True), S(), reg)
    rows = [a for a in reg.audit_log("shop") if a["action"] == "published"]
    assert [json.loads(a["detail"])["sent"] for a in rows] == [sent, sent]
    assert not publish.went_out({"ok": False, "updated": True})


def test_a_publish_that_waits_does_not_say_published(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from shipops import cli
    from shipops.registry import Registry
    reg = Registry(tmp_path / "r.db")
    reg.create("shop", repo="lab/shop", owner="personal", extra={})
    monkeypatch.setattr(publish, "publish", lambda *a, **k: {
        "ok": True, "from": "lab/shop@abc", "repo": "me/shop", "updated": False, "pr": 4, "note": "CI failed (ci); not merged"})
    assert cli.cmd_publish(SimpleNamespace(name="shop", to=None, as_name=None, yes=True), S(), reg) == 1
    out = capsys.readouterr().out
    assert "NOT live yet" in out and "CI failed" in out and "published me/shop" not in out


def test_existing_public_copy_gets_a_pr_and_a_squash_merge(tmp_path):
    """Publishing again: the snapshot becomes one commit on a branch, a PR, merged when CI is green."""
    import subprocess as sp
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "old.txt").write_text("old")
    sp.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    g = ["git", "-C", str(seed)]
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "first"],
              ["push", "-q", str(origin), "main"]):
        sp.run(g + c, check=True, capture_output=True)
    snap = tmp_path / "s"
    snap.mkdir()
    (snap / "new.txt").write_text("new")

    def run(cmd, **kw):          # point GitHub at the local bare repo
        cmd = [str(origin) if isinstance(x, str) and x.startswith("https://github.com/") else x for x in cmd]
        return sp.run(cmd, **kw)

    calls = []

    class GH:
        org = "me"

        def token(self, **kw):
            return {"token": "t"}

        def api(self, method, path, body=None):
            calls.append((method, path.split("?")[0], body))
            if method == "GET" and path.endswith("check-runs"):
                return {"check_runs": [{"name": "ci", "status": "completed", "conclusion": "success"}]}
            if method == "GET" and path.endswith("per_page=50"):       # after the merge: what else is open
                return [{"number": n, "head": {"ref": ref, "repo": {"full_name": repo}}} for n, ref, repo in
                        [(5, "shipops-publish/aaaaaaaaaaaa", "me/shop"), (6, "a-visitor", "me/shop"),
                         (8, "shipops-publish/bbbbbbbbbbbb", "stranger/shop")]]
            if method == "GET":
                return []
            if path.endswith("/pulls"):
                return {"number": 7, "head": {"sha": "f" * 40}, "html_url": "u"}
            return {}
    msg = "Public release of shop from shop@abc123def456"
    out = repos.update_from_snapshot(GH(), "shop", str(snap), run, msg, sleep=lambda s: None)
    assert out == {"updated": True, "pr": 7, "pr_url": "u"}
    branch = "shipops-publish/abc123def456"
    files = sp.run(["git", "--git-dir", str(origin), "ls-tree", "--name-only", branch], capture_output=True, text=True).stdout.split()
    assert files == ["new.txt"]                                   # old files gone, snapshot only
    assert ("PUT", "/repos/me/shop/pulls/7/merge", {"sha": "f" * 40, "merge_method": "squash", "commit_title": msg}) in calls
    # an older snapshot that never merged is closed; other people's PRs are left alone
    assert [c for c in calls if c[0] == "PATCH"] == [("PATCH", "/repos/me/shop/pulls/5", {"state": "closed"})]
    # the same snapshot again: no new commit, the public copy already matches
    sp.run(["git", "--git-dir", str(origin), "update-ref", "refs/heads/main", branch], check=True)
    assert repos.update_from_snapshot(GH(), "shop", str(snap), run, msg, sleep=lambda s: None)["updated"] is False
    # with an author: the commit is theirs (committer ShipOps) and the squash merge carries Co-authored-by
    (snap / "new.txt").write_text("newer")
    calls.clear()
    msg2 = "Public release of shop from shop@0123456789ab"
    repos.update_from_snapshot(GH(), "shop", str(snap), run, msg2, sleep=lambda s: None, author=AUTHOR)
    who = sp.run(["git", "--git-dir", str(origin), "log", "-1", "--format=%an <%ae>|%cn", "shipops-publish/0123456789ab"],
                 capture_output=True, text=True).stdout.strip()
    assert who == f"{AUTHOR}|ShipOps"
    assert ("PUT", "/repos/me/shop/pulls/7/merge", {"sha": "f" * 40, "merge_method": "rebase"}) in calls


def test_repo_gitleaks_allowlist_clears_name_hits(tmp_path):
    (tmp_path / "router").mkdir()
    (tmp_path / "router" / "net.sh").write_text("uci set network.lan.ipaddr=x\n")
    (tmp_path / "app.py").write_text("host = 'db.lan'\n")
    (tmp_path / ".gitleaks.toml").write_text(
        '[extend]\nuseDefault = true\n[[allowlists]]\npaths = [\'^router/\']\nregexTarget = "line"\nregexes = [\'\\.lan\\b\']\n')
    assert publish.internal_hits(tmp_path, []) == ["app.py:1: db.lan"]


def test_per_project_target_and_exclusions(monkeypatch):
    monkeypatch.setattr(publish, "scans", lambda root, s, run: [])
    seen = {}

    def snap(gh, repo, dest, exclude, run):
        seen["exclude"] = exclude
        return fake_snapshot({"README.md": "hi"})(gh, repo, dest, exclude, run)
    monkeypatch.setattr(publish, "snapshot", snap)
    s = S(**{"publish.projects": {"shop": {"to": "me/shop-go", "exclude": ["project.yaml"]}}})
    out = publish.publish(s, {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: App())
    assert out["to"] == "me/shop-go" and seen["exclude"] == [".shipops/", "project.yaml"]
    out = publish.publish(s, {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: App(), to="me")
    assert out["to"] == "me/shop"


def test_added_hits_only_new_lines_with_allowlist():
    patch = ("@@ -1,2 +1,3 @@\n keep 10.0.0.1\n-old 10.0.0.2\n+new 192.168.8.1\n+fine\n"
             "@@ -10 +11,1 @@\n+uci set network.lan.x\n")
    toml = "[[allowlists]]\npaths = ['^router/']\nregexes = ['\\.lan\\b']\n"
    out = publish.added_hits([{"filename": "a.py", "patch": patch}, {"filename": "router/x.sh", "patch": patch},
                              {"filename": ".shipops/n", "patch": "@@ -0,0 +1 @@\n+10.1.1.1\n"}],
                             [], toml, [".shipops/"])
    assert out == ["a.py:2: 192.168.8.1", "a.py:11: network.lan", "router/x.sh:2: 192.168.8.1"]


def test_report_groups_by_fix():
    txt = publish.report(["internal name: a.py:2: 192.168.8.1", "internal name: b.md:1: nas.lan",
                          "gitleaks: generic-api-key in c.py:3"])
    assert "3 finding(s)" in txt and "192.0.2.x" in txt and "<name>.example" in txt and "rotate" in txt
    assert publish.report([]).startswith("clean")


def test_is_published():
    assert publish.is_published(S(), {"name": "a", "extra": {"public": True}})
    assert not publish.is_published(S(), {"name": "a", "extra": {}})
    assert publish.is_published(S(**{"publish.projects": {"a": {"to": "me"}}}), {"name": "a", "extra": {}})


def test_gate_scan_reads_a_tarball(tmp_path, monkeypatch):
    import base64, io, tarfile
    from shipops import gate
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, text in {"app.py": "h = '10.0.0.5'\n", ".shipops/x": "10.0.0.6\n"}.items():
            data = text.encode()
            info = tarfile.TarInfo(name); info.size = len(data); t.addfile(info, io.BytesIO(data))
    monkeypatch.setattr(publish, "scans", lambda root, s, run=None: [f"internal name: {h}" for h in publish.internal_hits(root, [])])

    class Reg:
        def get(self, n): return {"name": n, "repo": "lab/shop", "extra": {}}
        def audit(self, *a, **k): pass
    out = gate.handle("shop", "scan", S(), Reg(), base64.b64encode(buf.getvalue()).decode(), gh=object())
    assert not out["ok"] and out["findings"] == 1 and "app.py:1: 10.0.0.5" in out["text"]


def test_carry_tags_puts_release_tag_on_public_main():
    class Src:
        org = "lab"
        def api(self, m, path, body=None):
            if "matching-refs" in path:
                return [{"ref": "refs/tags/v1.2.0", "object": {"sha": "abc", "type": "commit"}},
                        {"ref": "refs/tags/v1.1.0", "object": {"sha": "old", "type": "commit"}},
                        {"ref": "refs/tags/v1.2.1", "object": {"sha": "tagobj", "type": "tag"}},
                        {"ref": "refs/tags/nightly", "object": {"sha": "abc", "type": "commit"}}]
            return {"object": {"sha": "abc"}}

    class Dst:
        made = []
        def branch_sha(self, repo): return "pub123"
        def tag(self, repo, n, sha):
            if n == "v1.2.1":
                raise publish.ghmod.GitHubError("exists")
            self.made.append((repo, n, sha))
    d = Dst()
    assert publish.carry_tags(Src(), "shop", d, "shop-go", "abc") == {"tags": ["v1.2.0"], "tags_existing": ["v1.2.1"]}
    assert d.made == [("shop-go", "v1.2.0", "pub123")]
    assert publish.carry_tags(Src(), "shop", d, "shop-go", "zzz") == {}

def test_project_yaml_publish_block():
    c, probs = publish.yaml_conf("publish: {name: shop-go, exclude: [project.yaml, /etc, ../x]}\n")
    assert c == {"to": "/shop-go", "exclude": ["project.yaml"]} and probs == ["publish.exclude: relative paths inside the repo only"]
    assert publish.yaml_conf("name: x\n") == ({}, [])
    s = S(**{"publish.projects": {"shop": {"exclude": ["docs/"]}}})
    assert publish.project_conf(s, "shop", "publish: {name: shop-go, exclude: [project.yaml]}") == \
        {"to": "/shop-go", "exclude": ["project.yaml", "docs/"]}


def test_publish_uses_project_yaml(monkeypatch):
    monkeypatch.setattr(publish, "scans", lambda root, s, run: [])
    seen = {}

    def snap(gh, repo, dest, exclude, run):
        seen["exclude"] = exclude
        return fake_snapshot({"README.md": "hi"})(gh, repo, dest, exclude, run)
    monkeypatch.setattr(publish, "snapshot", snap)

    class G:
        def for_owner(self, o): return self
        def file(self, repo, path, ref="main"): return "publish: {name: shop-go, exclude: [project.yaml]}\n"
    out = publish.publish(S(), {"name": "shop", "repo": "lab/shop", "owner": "personal"}, lambda: G())
    assert out["to"] == "me/shop-go" and "project.yaml" in seen["exclude"]


def test_carry_tag_when_only_excluded_paths_changed_since_it():
    class Src:
        org = "lab"
        def api(self, m, path, body=None):
            if "matching-refs" in path:
                return [{"ref": "refs/tags/v0.9.0", "object": {"sha": "t90", "type": "commit"}},
                        {"ref": "refs/tags/v0.9.1", "object": {"sha": "t91", "type": "commit"}}]
            if path.endswith("compare/t91...head"):
                return {"status": "ahead", "files": [{"filename": "project.yaml"}]}
            if path.endswith("compare/t91...head2"):
                return {"status": "ahead", "files": [{"filename": "project.yaml"}, {"filename": "src/x.go"}]}
            return {}

    class Dst:
        def __init__(self): self.made = []
        def branch_sha(self, repo): return "pub"
        def tag(self, repo, n, sha): self.made.append(n)
    d = Dst()
    assert publish.carry_tags(Src(), "s", d, "s-go", "head", [".shipops/", "project.yaml"]) == {"tags": ["v0.9.1"]}
    assert publish.carry_tags(Src(), "s", Dst(), "s-go", "head2", [".shipops/", "project.yaml"]) == {}
    assert publish.carry_tags(Src(), "s", Dst(), "s-go", "head") == {}


def test_repo_allowlist_applies_to_platform_gitleaks_findings(tmp_path):
    from shipops import publish
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("x\nmail me at someone@example.test\n")
    (tmp_path / ".gitleaks.toml").write_text('[extend]\nuseDefault = true\n[[allowlists]]\npaths = ["^docs/a\\\\.md$"]\n'
                                             'regexTarget = "line"\nregexes = ["someone@"]\n')
    f = {"RuleID": "personal-email-gmail", "File": str(tmp_path / "docs" / "a.md"), "StartLine": 2}
    assert publish.gitleaks_allowed(tmp_path, f)
    assert not publish.gitleaks_allowed(tmp_path, {**f, "StartLine": 1})


def test_submodule_links_survive_the_public_copy(tmp_path):
    """A gitlink (mode 160000) in the private repo is in the public commit too, on the first publish and on updates."""
    sp = subprocess
    sub = "1" * 40
    src = tmp_path / "src"
    g = ["git", "-C", str(src)]
    src.mkdir()
    (src / "README.md").write_text("hi")
    (src / ".gitmodules").write_text('[submodule "vendor/lib"]\n\tpath = vendor/lib\n\turl = https://example.org/lib.git\n')
    for c in (["init", "-q", "-b", "main"], ["add", "-A"],
              ["update-index", "--add", "--cacheinfo", f"160000,{sub},vendor/lib"],
              ["update-index", "--add", "--cacheinfo", f"160000,{'2' * 40},private/skip"],
              ["-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "src"]):
        sp.run(g + c, check=True, capture_output=True)
    origin = tmp_path / "origin.git"
    sp.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)

    def run(cmd, **kw):          # GitHub URLs: the source repo for clones of "src", else the bare public origin
        cmd = [(str(src) if x.endswith("/src.git") else str(origin)) if isinstance(x, str) and x.startswith("https://github.com/")
               else x for x in cmd]
        return sp.run(cmd, **kw)

    class GH:
        org = "me"

        def token(self, **kw):
            return {"token": "t"}

        def branch_sha(self, repo):
            if not sp.run(["git", "--git-dir", str(origin), "rev-parse", "-q", "--verify", "main"], capture_output=True).stdout:
                raise publish.ghmod.GitHubError("-> 404")
            return "x"

        def api(self, method, path, body=None):
            if path.endswith("check-runs"):
                return {"check_runs": [{"name": "ci", "status": "completed", "conclusion": "success"}]}
            if path.endswith("/pulls") and method == "POST":
                return {"number": 1, "head": {"sha": "f" * 40}}
            return [] if method == "GET" else {}

    def tree(ref):
        return sp.run(["git", "--git-dir", str(origin), "ls-tree", "-r", ref], capture_output=True, text=True).stdout

    snap = tmp_path / "w" / "s"
    snap.parent.mkdir()
    publish.snapshot(GH(), "src", snap, ["private/"], run)
    assert repos.gitlinks_file(snap).read_text() == f"{sub} vendor/lib\n"        # the excluded one is left out
    assert repos._seed(GH(), "pub", str(snap), run, "First", is_template=False) is True
    assert f"160000 commit {sub}\tvendor/lib" in tree("main") and "private" not in tree("main")
    # an update keeps the link (the clone of the public copy has only an empty folder there)
    (snap / "README.md").write_text("hi again")
    out = repos._seed(GH(), "pub", str(snap), run, "Public release of pub from src@0123456789ab", is_template=False)
    assert out["pr"] == 1
    assert f"160000 commit {sub}\tvendor/lib" in tree("shipops-publish/0123456789ab")
