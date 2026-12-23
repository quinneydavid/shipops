"""status/merge/ci-log on the gate, health reasons, facts derivation (found releasing miles-planner + shipops)."""
import json

from shipops import config, facts, gate, observe, registry


class GH:
    org = "o"

    def __init__(self, pr):
        self._pr, self.merged = pr, []

    def pr(self, repo, n):
        return self._pr

    def checks(self, repo, sha):
        return [{"name": "validate", "state": "failure"}]

    def merge(self, repo, n, sha, method="squash"):
        self.merged.append((repo, n, sha))
        return {"merged": True, "sha": "m1"}

    def check_runs(self, repo, sha):
        return [{"id": 7, "name": "validate", "conclusion": "failure", "html_url": "u"}]

    def job_log(self, repo, job):
        return "2026-11-18T10:00:00.0Z line one\n2026-11-18T10:00:01.0Z error: ports not allowed\n"

    def pr_files(self, repo, n):
        return []

    def for_owner(self, o):
        return self


def setup(tmp_path, rel):
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("app", repo="o/app", state="active")
    reg.update("app", extra={"release": rel})
    s = config.Settings(raw={"git": {"org": "o", "lab_repos": ["gitops"]}, "gitops": {"repo": "gitops"}})
    return reg, s


REL = {"version": "1.0.0", "state": "pr-open", "pr": 795, "deploy_repo": "gitops", "built": [], "images": []}


def test_status_reads_the_pr_live_and_sees_a_merge_at_once(tmp_path):
    reg, s = setup(tmp_path, REL)
    out = gate.handle("app", "status", s, reg, gh=GH({"head": {"sha": "abc123def4567"}, "state": "open"}))
    assert "PR #795 head abc123def456, CI failed" in out["text"] and "shipops ci-log gitops 795" in out["text"]
    assert out["text"].endswith("merge 795")
    out = gate.handle("app", "status", s, reg, gh=GH({"head": {"sha": "abc"}, "merged": True}))
    assert out["release"]["state"] == "merged" and reg.get("app")["extra"]["release"]["state"] == "merged"


def test_merge_without_sha_for_a_deploy_pr_and_release_marked_merged(tmp_path):
    reg, s = setup(tmp_path, REL)
    reg.audit("session:app", "owner-prompt", "app", text="merge 795")
    g = GH({"head": {"sha": "abc123", "ref": "shipops/app/release-1.0.0"}, "state": "open", "body": ""})
    g.checks = lambda repo, sha: [{"name": "validate", "state": "success"}]
    out = gate.handle("app", "merge gitops 795", s, reg, gh=g)
    assert out["ok"] and g.merged == [("gitops", 795, "abc123")]
    assert reg.get("app")["extra"]["release"]["state"] == "merged"
    refused = gate.handle("app", "merge app 3", s, reg, gh=g)                       # project PRs still need the sha
    assert not refused["ok"] and "give the head sha" in refused["error"]


def test_ci_log_only_for_prs_shipops_made_and_strips_timestamps(tmp_path):
    reg, s = setup(tmp_path, REL)
    out = gate.handle("app", "ci-log gitops 795", s, reg, gh=GH({"head": {"sha": "abc123"}}))
    assert out["ok"] and "## validate: failure" in out["text"] and "\nerror: ports not allowed" in out["text"]
    assert "2026-11-18T" not in out["text"]
    other = gate.handle("app", "ci-log gitops 12", s, reg, gh=GH({"head": {"sha": "zzz"}}))
    assert not other["ok"] and "not a PR ShipOps opened" in other["error"]


def test_health_ignores_warning_events_alone_and_gives_reasons():
    ok = {"ok": True, "flux": [], "pods": [{"name": "a", "phase": "Running", "why": ""}], "events": [{}, {}]}
    assert observe.health_reason(ok) == ("ok", "2 warning events in the last hour (`shipops observe events`)")
    bad = {**ok, "pods": [{"name": "b", "phase": "Pending", "why": ""}]}
    assert observe.health_reason(bad) == ("degraded", "pods not running: b Pending")


def test_facts_derive_runs_on_and_live_url_from_the_gitops_repo():
    from shipops.scope import Scope
    sc = Scope(project="app", cluster="core", namespaces=["app"], exclusive=["app"], hosts=["app.example.org"])
    f = facts.build(config.Settings(raw={}), {"name": "app", "extra": {}}, sc)
    assert f["runs_on"] == "core (Kubernetes, namespace app)" and f["live_url"] == "https://app.example.org"


def test_request_metrics_for_an_alert():
    from shipops import requests as reqmod
    rows = [{"state": "open", "for_whom": "operator", "kind": "model", "created": 100},
            {"state": "taken", "for_whom": "operator", "kind": "other", "created": 50},
            {"state": "open", "for_whom": "owner", "kind": "other", "created": 900}]
    t = reqmod.metrics_text(rows, 1000)
    assert 'shipops_requests_open{for_whom="operator",kind="model",state="open"} 1' in t
    assert 'shipops_request_oldest_open_seconds{for_whom="operator"} 900' in t      # taken ones do not count as waiting
    assert 'shipops_request_oldest_open_seconds{for_whom="owner"} 100' in t
    assert "what" not in t and reqmod.metrics_text([], 1).count(" 0\n") == 2


def test_integration_request_key_follows_the_channel_not_its_urls():
    from shipops import needs
    s = config.Settings(raw={"needs": {"integrations": {"iptv": {}}}})
    a = needs.resolve({"integrations": [{"service": "iptv", "channel": "ShipOps War Room", "stream": "/a"}]}, s)[0]
    b = needs.resolve({"integrations": [{"service": "iptv", "channel": "ShipOps War Room", "stream": "http://x/b"}]}, s)[0]
    assert a.key == b.key == "iptv:shipops-war-room"


def test_gitops_close_only_own_prs(tmp_path):
    reg, s = setup(tmp_path, REL)
    calls = []
    g = GH({"head": {"ref": "shipops/app/tv", "sha": "x"}, "state": "open"})
    g.api = lambda m, path, body=None: calls.append((m, path)) or {}
    out = gate.handle("app", "gitops-close 761", s, reg, gh=g)
    assert out["ok"] and calls[0][0] == "PATCH" and calls[1] == ("DELETE", "/repos/o/gitops/git/refs/heads/shipops/app/tv")
    other = GH({"head": {"ref": "someone-else", "sha": "y"}, "state": "open"})
    assert not gate.handle("app", "gitops-close 5", s, reg, gh=other)["ok"]


def test_generated_manifests_are_checked_before_a_pr():
    import subprocess
    import pytest
    from shipops import validate

    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout, self.stderr = rc, out, ""
    bad = lambda *a, **k: R(1, "stdin - CiliumNetworkPolicy x is invalid: additional properties 'ports' not allowed\nSummary: 1 resource\n")
    with pytest.raises(validate.ManifestError, match="'ports' not allowed"):
        validate.check({"a/x.yaml": "kind: CiliumNetworkPolicy"}, run=bad, which=lambda b: "/usr/bin/kubeconform")
    assert validate.problems("x", run=lambda *a, **k: R(0, ""), which=lambda b: "/k") == []
    assert validate.problems("x", which=lambda b: None) is None                      # no binary: not checked, not blocked
    validate.check({"a/kustomization.yaml": "x", "a/readme.md": "y"}, run=bad, which=lambda b: "/k")   # nothing to check
