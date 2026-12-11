"""Gaps found by the host operator after 0.3.5: wake idle agents, private-repo builds, LiteLLM team models, PR titles."""
import os
import subprocess

from shipops import context


def run_wake(tmp_path, states, has_session=True):
    """Run wake_command in a sandbox with a fake tmux that records what it would type."""
    home = tmp_path / "home"
    (home / ".shipops/agents").mkdir(parents=True)
    for i, st in enumerate(states):
        (home / f".shipops/agents/s{i}").write_text(st + "\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "typed"
    (bin_ / "tmux").write_text(f'#!/bin/sh\n[ "$1" = has-session ] && exit {0 if has_session else 1}\necho "$@" >> {log}\n')
    (bin_ / "tmux").chmod(0o755)
    out = subprocess.run(["sh", "-c", context.wake_command("app")], env={"HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin"},
                         capture_output=True, text=True).stdout
    return out, (log.read_text() if log.exists() else "")


def test_wakes_only_an_idle_agent(tmp_path):
    out, typed = run_wake(tmp_path / "a", ["waiting"])
    assert "WOKE" in out and "send-keys -t app:0 -l ShipOps note: news from ShipOps" in typed and typed.rstrip().endswith("Enter")
    assert run_wake(tmp_path / "b", ["waiting", "working"]) == ("", "")          # one session busy: do not type into it
    assert run_wake(tmp_path / "c", []) == ("", "")                               # no agent at all
    assert run_wake(tmp_path / "d", ["waiting"], has_session=False) == ("", "")


def test_notify_audits_a_wake(tmp_path):
    from shipops import registry
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("app", repo="o/app", state="active")
    seen = {}
    ok = context.notify(None, reg, "app", "request #5 is done", ssh=lambda h, c, **k: seen.setdefault("cmd", c) and "OK\nWOKE\n")
    assert ok and "inbox.md" in seen["cmd"] and "tmux has-session" in seen["cmd"]
    assert any(a["action"] == "agent-woken" for a in reg.audit_log("app"))
    context.notify(None, reg, "app", "x", ssh=lambda h, c, **k: seen.update(c2=c) or "OK", wake=False)
    assert "tmux" not in seen["c2"]


def test_generated_builds_clone_private_repos_with_the_configured_secret():
    import yaml
    from shipops import release as rl
    doc = yaml.safe_load(rl.build_manifest("app", "https://github.com/o/app", "reg/apps", clone_secret="github-clone"))
    assert doc["spec"]["source"]["git"]["cloneSecret"] == "github-clone"
    assert "cloneSecret" not in yaml.safe_load(rl.build_manifest("app", "u", "r"))["spec"]["source"]["git"]


def test_litellm_team_must_allow_every_model_shipops_hands_out():
    import pytest
    from shipops import config, litellm
    s = config.Settings(raw={"llm": {"models": ["qwen"]}, "needs": {"models": {"gateway": ["kokoro", "bge-m3"]}}})
    assert litellm.wanted_models(s) == ["bge-m3", "kokoro", "qwen"]
    assert litellm.missing_from_team(["qwen"], litellm.wanted_models(s)) == ["bge-m3", "kokoro"]
    assert litellm.missing_from_team([], ["x"]) == [] and litellm.missing_from_team(["all-proxy-models"], ["x"]) == []

    class Api:
        team_id = "t1"

        def __init__(self, can):
            self.can, self.added = can, []

        def team_models(self):
            return ["qwen"]

        def add_team_models(self, m):
            if not self.can:
                raise litellm.LiteLLMError("POST /team/model/add: HTTP 403")
            self.added += m
    ok = Api(True)
    assert litellm.ensure_team_models(ok, s) == ["bge-m3", "kokoro"] and ok.added == ["bge-m3", "kokoro"]
    with pytest.raises(litellm.LiteLLMError, match="does not allow bge-m3, kokoro and the service key cannot add them"):
        litellm.ensure_team_models(Api(False), s)


def test_gitops_pr_title_does_not_double_the_project_prefix():
    from shipops.gitops_pr import pr_title
    assert pr_title("shipops", ["shipops: ShipOps TV renderer"], "tv") == "shipops: ShipOps TV renderer"
    assert pr_title("shipops", ["add the TV"], "tv") == "shipops: add the TV"
    assert pr_title("shipops", ["a", "b"], "deploy-0-3-5") == "shipops: deploy 0 3 5"


def test_connections_from_an_older_generator_are_regenerated(tmp_path):
    from shipops import apply, config, registry
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("app", repo="o/app", state="active")
    inside = [{"direction": "from", "target": "ns:iptv", "port": 8750, "protocol": "TCP"}]
    key = repr(sorted((c["direction"], c["target"], c.get("port")) for c in inside))

    class GH:
        def pr(self, repo, n):
            return {"state": "open"}
    s = config.Settings(raw={"gitops": {"repo": "gitops"}})
    reg.update("app", extra={"needs_prs": {"connections": {"repo": "gitops", "number": 796, "key": key, "merged": False}}})
    st = apply.connections_step(s, reg, reg.get("app"), inside, lambda: GH())
    assert st.how == "auto" and st.what.startswith("open a PR")              # old output (no gen): written again
    from shipops import connections as cx
    reg.update("app", extra={"needs_prs": {"connections": {"repo": "gitops", "number": 797, "key": key, "merged": False, "gen": cx.GEN}}})
    st = apply.connections_step(s, reg, reg.get("app"), inside, lambda: GH())
    assert st.how == "done" and "waiting for merge" in st.what


def test_subfolder_workloads_keep_the_namespace_the_projects_own():
    from shipops import scope
    files = {
        "kubernetes/apps/core/app/kustomization.yaml": "resources: [deployment.yaml, tv]\n",
        "kubernetes/apps/core/app/deployment.yaml": "kind: Deployment\nmetadata: {name: app, namespace: app}\n",
        "kubernetes/apps/core/app/tv/kustomization.yaml": "resources: [hr.yaml]\n",
        "kubernetes/apps/core/app/tv/hr.yaml": "apiVersion: helm.toolkit.fluxcd.io/v2\nkind: HelmRelease\nmetadata: {name: app-tv, namespace: app}\n",
        "kubernetes/apps/core/other/deployment.yaml": "kind: Deployment\nmetadata: {name: other, namespace: shared}\n",
        "kubernetes/apps/core/app/job.yaml": "kind: CronJob\nmetadata: {name: app-job, namespace: shared}\n",
    }
    sc = scope.derive("app", files, ["kubernetes/apps/core/app"])
    assert "app" in sc.exclusive and "shared" not in sc.exclusive


def test_connections_only_where_the_project_runs_workloads():
    import yaml
    from shipops import connections as cx
    from shipops.scope import Scope
    sc = Scope(project="app", cluster="core", namespaces=["app", "build"], exclusive=["app"],
               workloads=[{"kind": "Deployment", "name": "app", "namespace": "app"}],
               helmreleases=[{"name": "app-tv", "namespace": "app", "target": "app"}])
    assert cx.workload_namespaces(sc) == ["app"]                       # a Role in build is not a reason for a policy
    text, _ = cx.manifests("app", sc, [{"direction": "from", "target": "ns:iptv", "port": 8750, "protocol": "TCP"}], {})
    assert {d["metadata"]["namespace"] for d in yaml.safe_load_all(text)} == {"app"}
