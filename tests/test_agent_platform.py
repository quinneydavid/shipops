"""Gaps 1, 2, 4 + context sync: scope, GitOps PRs through the gate, the read-only cluster view, lab facts."""
import json
import subprocess
import time

import pytest

from shipops import config, context, facts, gate, gitops_pr, observe, registry, scope

APP = """apiVersion: apps/v1
kind: Deployment
metadata: {name: shop, namespace: shared}
spec:
  replicas: 1
  template:
    spec:
      containers: [{name: shop, image: registry.example.org/team/shop:1.0.0}]
---
apiVersion: v1
kind: Service
metadata: {name: shop, namespace: shared}
spec:
  ports: [{port: 8080}]
---
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata: {name: shop, namespace: shared}
spec:
  routes: [{match: "Host(`shop.example.org`)"}]
"""
OTHER = """apiVersion: apps/v1
kind: Deployment
metadata: {name: other, namespace: shared}
spec:
  template:
    spec:
      containers: [{name: o, image: registry.example.org/team/other:2}]
"""
OWN_NS = """apiVersion: v1
kind: Namespace
metadata: {name: blog}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: blog, namespace: blog}
spec:
  template:
    spec:
      containers: [{name: b, image: registry.example.org/team/blog:3}]
"""
FILES = {
    "kubernetes/apps/core/shared/kustomization.yaml": "resources:\n  - ./shop\n  - ./other\n",
    "kubernetes/apps/core/shared/shop/kustomization.yaml": "resources: [app.yaml]\n",
    "kubernetes/apps/core/shared/shop/app.yaml": APP,
    "kubernetes/apps/core/shared/other/kustomization.yaml": "resources: [app.yaml]\n",
    "kubernetes/apps/core/shared/other/app.yaml": OTHER,
    "kubernetes/apps/core/kustomization.yaml": "resources:\n  - ./shared\n  - ./blog\n",
    "kubernetes/apps/core/blog/kustomization.yaml": "resources: [app.yaml]\n",
    "kubernetes/apps/core/blog/app.yaml": OWN_NS,
    "clusters/core/apps.yaml": "apiVersion: kustomize.toolkit.fluxcd.io/v1\nkind: Kustomization\n"
                               "metadata: {name: apps, namespace: flux-system}\nspec: {path: ./kubernetes/apps/core}\n",
}


def shop_scope():
    return scope.derive("shop", FILES, scope.folders_with_images(FILES, ["shop"], ("kubernetes/apps",)))


# --- scope ------------------------------------------------------------------------------------------------------------

def test_scope_shared_namespace_sees_only_own_workloads():
    sc = shop_scope()
    assert sc.paths == ["kubernetes/apps/core/shared/shop"] and sc.cluster == "core"
    assert sc.namespaces == ["shared"] and sc.exclusive == []
    assert sc.owns_object("shared", "shop-7d9f-abc") and sc.owns_object("shared", "shop")
    assert not sc.owns_object("shared", "other-5c-xyz") and not sc.owns_object("kube-system", "shop-1")
    assert sc.services == [{"name": "shop", "namespace": "shared", "ports": [8080]}]
    assert sc.hosts == ["shop.example.org"]
    assert sc.kustomizations == [{"name": "apps", "namespace": "flux-system", "path": "kubernetes/apps/core"}]


def test_scope_own_namespace_is_exclusive():
    sc = scope.derive("blog", FILES, ["kubernetes/apps/core/blog"])
    assert sc.exclusive == ["blog"] and sc.owns_object("blog", "anything-at-all")


def test_scope_settings_override_and_may_create():
    sc = scope.derive("shop", FILES, [], override={"paths": ["kubernetes/apps/core/shared/shop"]})
    assert sc.source == "settings"
    # a new folder named after the project may be created; an existing folder matching the pattern may not
    assert scope.may_create("kubernetes/apps/core/shop/x.yaml", sc, FILES)
    assert not scope.may_create("kubernetes/apps/core/blog/x.yaml", scope.derive("blog", {}, []), FILES)
    assert scope.allowed("kubernetes/apps/core/shared/shop/new.yaml", sc, FILES)
    assert not scope.allowed("kubernetes/apps/core/shared/other/app.yaml", sc, FILES)


def test_scope_compute_from_import_record():
    s = config.Settings(raw={})
    sc = scope.compute(s, {"name": "shop", "extra": {"import_source": {"paths": ["kubernetes/apps/core/shared/shop"]}}}, FILES)
    assert sc.source == "import" and sc.paths == ["kubernetes/apps/core/shared/shop"]


# --- GitOps PR: patch checks --------------------------------------------------------------------------------------------

def patch_for(path, added, removed=(), new=False, context_lines=()):
    hdr = [f"diff --git a/{path} b/{path}"]
    if new:
        hdr += ["new file mode 100644", "--- /dev/null"]
    else:
        hdr += [f"--- a/{path}"]
    hdr += [f"+++ b/{path}", f"@@ -1,{len(removed) + len(context_lines)} +1,{len(added) + len(context_lines)} @@"]
    return "\n".join(hdr + [" " + c for c in context_lines] + ["-" + r for r in removed] + ["+" + a for a in added]) + "\n"


def mbox(*patches):
    return "From abc Mon Sep 17 00:00:00 2001\nSubject: [PATCH] shop: add a worker\n\n---\n" + "".join(patches) + "-- \n2.43.0\n"


def test_patch_inside_own_folder_and_own_line_in_shared_file_is_allowed():
    sc = shop_scope()
    p = mbox(patch_for("kubernetes/apps/core/shared/shop/worker.yaml", ["kind: Deployment", "metadata: {name: shop-worker}"], new=True),
             patch_for("kubernetes/apps/core/shared/kustomization.yaml", ["  - ./shop"], ["  - ./shop-old"], context_lines=["resources:"]))
    changes = gitops_pr.parse(p)
    assert [c.new for c in changes] == ["kubernetes/apps/core/shared/shop/worker.yaml", "kubernetes/apps/core/shared/kustomization.yaml"]
    probs = gitops_pr.check(changes, sc, FILES)
    assert any("shop-old" in x for x in probs)          # removing a line naming another folder: refused
    ok = gitops_pr.parse(mbox(patch_for("kubernetes/apps/core/shared/kustomization.yaml", ["  - ./shop  # mine"], context_lines=["resources:"])))
    assert gitops_pr.check(ok, sc, FILES) == []


def test_patch_new_folder_and_its_index_line():
    sc = shop_scope()
    p = mbox(patch_for("kubernetes/apps/core/shop/ns.yaml", ["kind: Namespace"], new=True),
             patch_for("kubernetes/apps/core/kustomization.yaml", ["  - ./shop"], context_lines=["resources:"]))
    assert gitops_pr.check(gitops_pr.parse(p), sc, FILES) == []


@pytest.mark.parametrize("patch,needle", [
    (patch_for("kubernetes/apps/core/shared/other/app.yaml", ["replicas: 0"], ["replicas: 1"]), "outside this project's folders"),
    (patch_for("kubernetes/apps/core/shared/kustomization.yaml", ["  - ./evil"], context_lines=["resources:"]), "shared file"),
    (patch_for("kubernetes/apps/core/shared/shop/s.yaml", ["apiVersion: v1", "kind: Secret", "stringData: {a: b}"], new=True), "plain `kind: Secret`"),
    (patch_for("platform/core/cilium/values.yaml", ["x: 1"]), "outside"),
])
def test_patch_refusals(patch, needle):
    probs = gitops_pr.check(gitops_pr.parse(mbox(patch)), shop_scope(), FILES)
    assert any(needle in x for x in probs), probs


def test_patch_binary_and_modes_refused():
    p = ("diff --git a/kubernetes/apps/core/shared/shop/x.bin b/kubernetes/apps/core/shared/shop/x.bin\n"
         "new file mode 100755\nGIT binary patch\nliteral 3\nabc\n")
    probs = gitops_pr.check(gitops_pr.parse(p), shop_scope(), FILES)
    assert any("binary" in x for x in probs) and any("mode" in x for x in probs)


def test_patch_cannot_hide_lines_from_the_check():
    # a removed line "- " looks like a signature separator; hunk counting keeps it inside the hunk
    p = ("diff --git a/kubernetes/apps/core/shared/shop/a.yaml b/kubernetes/apps/core/shared/shop/a.yaml\n"
         "--- a/kubernetes/apps/core/shared/shop/a.yaml\n+++ b/kubernetes/apps/core/shared/shop/a.yaml\n"
         "@@ -1,2 +1,1 @@\n- \n-x\n+y\n"
         "diff --git a/kubernetes/apps/core/shared/other/app.yaml b/kubernetes/apps/core/shared/other/app.yaml\n"
         "--- a/kubernetes/apps/core/shared/other/app.yaml\n+++ b/kubernetes/apps/core/shared/other/app.yaml\n"
         "@@ -1 +1 @@\n-a\n+b\n")
    changes = gitops_pr.parse(p)
    assert len(changes) == 2 and any("outside" in x for x in gitops_pr.check(changes, shop_scope(), FILES))
    with pytest.raises(gitops_pr.PatchError):
        gitops_pr.parse('diff --git "a/x y" "b/x y"\n')
    with pytest.raises(gitops_pr.PatchError):
        gitops_pr.parse("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@\n a\n")    # truncated


def test_secret_scan_fails_closed():
    changes = gitops_pr.parse(mbox(patch_for("kubernetes/apps/core/shared/shop/a.yaml", ["x: 1"], new=True)))

    def missing(*a, **k):
        raise FileNotFoundError
    assert "unavailable" in gitops_pr.scan_secrets(changes, run=missing)[0]
    found = lambda cmd, **k: subprocess.CompletedProcess(cmd, 3, "", "")       # noqa: E731
    assert "possible secret" in gitops_pr.scan_secrets(changes, run=found)[0]
    clean = lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, "", "")       # noqa: E731
    assert gitops_pr.scan_secrets(changes, run=clean) == []


def test_owned_prs():
    x = {"gitops_prs": {"5": {"repo": "gitops", "sha": "s1"}}, "release": {"pr": 9, "deploy_repo": "gitops"},
         "routes": {"_pr": {"repo": "gitops", "number": 11}}}
    assert gitops_pr.owned(x, "gitops", 5, "s1") and not gitops_pr.owned(x, "gitops", 5, "s2")
    assert gitops_pr.owned(x, "gitops", 9, "any") and gitops_pr.owned(x, "gitops", 11, "any")
    assert not gitops_pr.owned(x, "gitops", 12, "s1")


# --- GitOps PR through the gate (fakes for GitHub, git and gitleaks) ---------------------------------------------------

class FakeGH:
    org = "example-org"

    def __init__(self):
        self.calls, self.merged, self.head = [], [], "f" * 40

    def token(self, repositories=None, permissions=None):
        return {"token": "ghs_x", "expires_at": "2026-11-16T12:00:00Z", "repos": repositories, "perm": permissions}

    def api(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and "/pulls?head=" in path:
            return []
        if method == "POST" and path.endswith("/pulls"):
            return {"number": 77, "html_url": "https://github.com/example-org/gitops/pull/77"}
        return {}

    def pr(self, repo, number):
        return {"state": "open", "draft": False, "mergeable": True, "labels": [], "body": "",
                "head": {"ref": "shipops/shop/add-worker", "sha": self.head}}

    def checks(self, repo, sha):
        return [{"name": "ci", "state": "success"}]

    def merge(self, repo, number, sha, method="squash"):
        self.merged.append((repo, number))
        return {"merged": True, "sha": "m" * 40}


def fake_run(cmd, **kw):
    if cmd[0] == "gitleaks":
        return subprocess.CompletedProcess(cmd, 0, "", "")
    if cmd[:2] == ["git", "rev-parse"]:
        return subprocess.CompletedProcess(cmd, 0, "f" * 40 + "\n", "")
    if cmd[:2] == ["git", "diff"]:
        return subprocess.CompletedProcess(cmd, 0, "kubernetes/apps/core/shared/shop/worker.yaml\n", "")
    return subprocess.CompletedProcess(cmd, 0, "", "")


@pytest.fixture
def env(tmp_path):
    s = config.Settings(raw={"git": {"org": "example-org", "lab_repos": ["gitops"]}, "gitops": {"repo": "gitops"}})
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("shop", repo="example-org/shop")
    return s, reg


def test_gitops_pr_opens_pr_and_merge_guard_knows_it(env):
    s, reg = env
    gh = FakeGH()
    p = mbox(patch_for("kubernetes/apps/core/shared/shop/worker.yaml", ["kind: Deployment"], new=True))
    out = gitops_pr.submit(s, reg, reg.get("shop"), "add-worker", p, gh, files=FILES, run=fake_run)
    assert out["ok"] and out["number"] == 77 and out["branch"] == "shipops/shop/add-worker"
    assert "merge 77" in out["next"]
    assert reg.get("shop")["extra"]["gitops_prs"]["77"]["sha"] == "f" * 40
    gate.handle("shop", "log-prompt", s, reg, stdin_text="merge 77", gh=gh)
    assert gate.handle("shop", f"merge gitops 77 {'f' * 12}", s, reg, gh=gh)["ok"]
    gh.head = "e" * 40                                  # pushed by someone else afterwards: not the checked content
    out = gate.handle("shop", f"merge gitops 77 {'e' * 12}", s, reg, gh=gh)
    assert not out["ok"] and any("not opened through ShipOps" in r for r in out["refused"])


def test_gitops_pr_refuses_other_apps_config(env):
    s, reg = env
    p = mbox(patch_for("kubernetes/apps/core/shared/other/app.yaml", ["replicas: 0"], ["replicas: 1"]))
    out = gitops_pr.submit(s, reg, reg.get("shop"), "x", p, FakeGH(), files=FILES, run=fake_run)
    assert not out["ok"] and "needs" in out["refused"][0]
    assert gitops_pr.submit(s, reg, reg.get("shop"), "Bad Topic", p, FakeGH(), files=FILES)["ok"] is False


def test_push_series_refuses_files_git_changed_but_check_did_not_see():
    def run(cmd, **kw):
        if cmd[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(cmd, 0, "a.yaml\nsneaky.yaml\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    with pytest.raises(gitops_pr.PatchError, match="sneaky"):
        gitops_pr.push_series("o", "r", "b", "patch", "t", ("n", "e"), expected={"a.yaml"}, run=run)


# --- observe -----------------------------------------------------------------------------------------------------------

NOW = 1_800_000_000.0
TS = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 120))


def pod(name, ns="shared", reason=None, restarts=0, containers=("app",)):
    st = {"name": containers[0], "ready": reason is None, "restartCount": restarts, "image": "img:1",
          "state": {"waiting": {"reason": reason}} if reason else {"running": {}}}
    return {"metadata": {"name": name, "namespace": ns, "creationTimestamp": TS},
            "spec": {"nodeName": "n1", "containers": [{"name": c} for c in containers]},
            "status": {"phase": "Running", "containerStatuses": [st]}}


class FakeCluster:
    def __init__(self, name, cfg, settings=None):
        self.logs_args = None

    def items(self, resource, namespace, extra=()):
        if resource == "pods":
            return [pod("shop-abc-1", reason="CrashLoopBackOff", restarts=4), pod("other-xyz-1")]
        if resource == "events":
            return [{"type": "Warning", "involvedObject": {"kind": "Pod", "name": "shop-abc-1", "namespace": "shared"},
                     "reason": "BackOff", "message": "Back-off restarting; token=supersecretvalue", "lastTimestamp": TS},
                    {"type": "Warning", "involvedObject": {"kind": "Pod", "name": "other-xyz-1", "namespace": "shared"},
                     "reason": "BackOff", "message": "not mine", "lastTimestamp": TS}]
        if resource.startswith("kustomizations"):
            return [{"metadata": {"name": "apps", "namespace": "flux-system"},
                     "status": {"conditions": [{"type": "Ready", "status": "True"}], "lastAppliedRevision": "main@sha1:abc"}}]
        if resource.startswith("deployments"):
            return [{"kind": "Deployment", "metadata": {"name": "shop", "namespace": "shared"}, "spec": {"replicas": 1},
                     "status": {"readyReplicas": 0, "updatedReplicas": 1}},
                    {"kind": "Deployment", "metadata": {"name": "other", "namespace": "shared"}, "spec": {"replicas": 1}, "status": {}}]
        return []

    def kubectl(self, *args, timeout=30):
        FakeCluster.last = args
        return "2026-11-18T10:00:00Z boot\n2026-11-18T10:00:01Z Authorization: Bearer abcdefghijklmnop123\n"


def obs_settings():
    return config.Settings(raw={"observe": {"clusters": {"core": {"server": "https://k", "token_file": "/t"}}, "log_tail_max": 50}})


def test_observe_summary_only_shows_the_projects_objects():
    res = observe.collect(shop_scope(), obs_settings(), "summary", now=NOW, cluster_factory=FakeCluster)
    assert res["ok"]
    assert [p["name"] for p in res["pods"]] == ["shop-abc-1"] and "CrashLoopBackOff" in res["pods"][0]["why"]
    assert [w["name"] for w in res["workloads"]] == ["shop"]
    assert len(res["events"]) == 1 and "supersecretvalue" not in res["events"][0]["message"]
    assert res["flux"][0]["ready"] == "True"
    assert observe.health(res) == "failing"
    assert "shop-abc-1" in res["text"] and "other" not in res["text"].split("Workloads:")[1].split("Pods:")[0]


def test_observe_logs_by_workload_capped_and_redacted():
    res = observe.collect(shop_scope(), obs_settings(), "logs", ["shop", "--tail", "9999"], now=NOW, cluster_factory=FakeCluster)
    assert res["ok"] and res["pod"] == "shop-abc-1" and res["tail"] == 50
    assert "--tail=50" in FakeCluster.last and "abcdefghijklmnop123" not in res["logs"]
    bad = observe.collect(shop_scope(), obs_settings(), "logs", ["other-xyz-1"], now=NOW, cluster_factory=FakeCluster)
    assert not bad["ok"] and "no pod of this project" in bad["error"]
    assert not observe.collect(shop_scope(), obs_settings(), "logs", ["shop; rm -rf"], cluster_factory=FakeCluster)["ok"]


def test_observe_needs_cluster_credentials():
    res = observe.collect(shop_scope(), config.Settings(raw={}), "summary", cluster_factory=FakeCluster)
    assert not res["ok"] and "observe.clusters.core" in res["error"]


def test_cluster_mints_and_caches_a_vault_token(tmp_path, monkeypatch):
    monkeypatch.setattr(observe.tempfile, "gettempdir", lambda: str(tmp_path))
    minted, runs = [], []

    def mint(settings, role, ns):
        minted.append((role, ns))
        return "sa-token", 3600

    def run(cmd, **kw):
        runs.append(open(cmd[2]).read())
        return subprocess.CompletedProcess(cmd, 0, '{"items": []}', "")
    cfg = {"server": "https://edge:6443", "ca": "-----BEGIN CERTIFICATE-----\nx\n", "vault_role": "k8s-edge/creds/shipops-observe"}
    k = observe.Cluster("edge", cfg, run=run, mint=mint)
    assert k.items("pods", "kitchen") == [] and k.items("pods", "kitchen") == []
    assert minted == [("k8s-edge/creds/shipops-observe", "bots")]          # second call used the cached token
    assert "sa-token" not in runs[0] and "tokenFile:" in runs[0]           # the token never sits in the kubeconfig
    assert oct((tmp_path / "shipops-observe-edge" / "token").stat().st_mode & 0o777) == "0o600"
    with pytest.raises(observe.ObserveError):
        observe.Cluster("x", {"server": "https://k"})


def test_redact_and_kubeconfig():
    assert observe.redact("password=hunter22 ok") == "password=[redacted] ok"
    assert "ghp_" not in observe.redact("tok ghp_" + "a" * 30)
    assert "[redacted]@" in observe.redact("postgres" + "://u:pw@db:5432")   # split: secret scanners read this file
    kc = observe.kubeconfig("https://k:6443", "/run/t", "/run/ca")
    assert "tokenFile: /run/t" in kc and "certificate-authority: /run/ca" in kc


# --- facts + context ---------------------------------------------------------------------------------------------------

def test_facts_from_scope_and_settings():
    s = config.Settings(raw={"git": {"org": "example-org"}, "gitops": {"repo": "gitops"}, "dns": {"domain": "example.internal"},
                             "llm": {"base_url": "https://llm.example.org/v1"},
                             "release": {"build": {"registry": "registry.example.org/team"}},
                             "facts": {"services": [{"name": "S3", "url": "http://s3.example.internal:9000"}]}})
    p = {"name": "shop", "repo": "example-org/shop", "ip": "192.0.2.5",
         "extra": {"image": "team/shop", "live_url": "https://shop.example.org", "runs_on": "core"}}
    f = facts.build(s, p, shop_scope(), now=NOW)
    assert f["kubernetes"]["services"][0]["dns"] == "shop.shared.svc.cluster.local"
    assert f["kubernetes"]["gitops_repo"] == "example-org/gitops"
    assert f["images"]["lab_images"] == ["registry.example.org/team/shop"]
    assert f["vm"]["name"] == "shop.example.internal" and f["services"][0]["url"] == "https://llm.example.org/v1"
    md = facts.markdown(f)
    assert "shop.shared.svc.cluster.local" in md and "S3: http://s3.example.internal:9000" in md and "https://shop.example.org" in md


def test_context_script_and_version():
    s = config.Settings(raw={"git": {"lab_repos": ["gitops", "infra"]}})
    p = {"name": "shop", "repo": "example-org/shop", "extra": {}}
    files = context.files_for(p, s, public=True)
    assert ("/etc/shipops/lab-repos", "0644", "gitops infra\n", True) in files
    v1 = context.version(files, {"a": 1})
    assert v1 == context.version(files, {"a": 1}) and v1 != context.version(files, {"a": 2})
    body = context.script(files, {"permissions": {}}, "# facts\n", v1)
    assert "useHttpPath true" in body and "SHIPOPS-SYNC-OK" in body and "facts.md" in body
    only = context.script([], None, "# facts\n", None)
    assert "/usr/local/bin/shipops" not in only and "facts.md" in only


def test_context_sync_records_version(tmp_path, monkeypatch):
    s = config.Settings(raw={"git": {"lab_repos": ["gitops"]}})
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("shop", repo="example-org/shop", ip="192.0.2.5", state="active", extra={"public": True})
    monkeypatch.setattr("shipops.keys.key_exists", lambda n: True)
    sent = []
    res = context.sync(s, reg, ssh=lambda h, body, **k: sent.append((h, body)) or "SHIPOPS-SYNC-OK\n", out=lambda *_: None)
    assert res[0]["ok"] and sent[0][0] == "shop"
    assert reg.get("shop")["extra"]["context"]["version"]
    res = context.sync(s, reg, facts_only=True, ssh=lambda h, body, **k: "SHIPOPS-SYNC-OK\n", out=lambda *_: None)
    assert res[0]["detail"] == "facts unchanged"


def test_shared_file_rule_only_for_the_index_above_own_folder():
    sc = shop_scope()
    other_index = gitops_pr.parse(mbox(patch_for("kubernetes/apps/core/shared/other/kustomization.yaml", ["# not mine"],
                                                 context_lines=["resources: [app.yaml]"])))
    assert any("outside" in x for x in gitops_pr.check(other_index, sc, FILES))
    comment = gitops_pr.parse(mbox(patch_for("kubernetes/apps/core/shared/kustomization.yaml", ["# hi"], context_lines=["resources:"])))
    assert any("shared file" in x for x in gitops_pr.check(comment, sc, FILES))       # comments count too


def test_pick_pod_prefers_the_workloads_own_pods():
    pods = [{"name": "shop-tick-2991-abcde", "created": "2026-11-18T11:00:00Z", "phase": "Succeeded"},
            {"name": "shop-7d9f6c8b5-x2k4p", "created": "2026-11-18T10:00:00Z", "phase": "Running"}]
    assert observe.pick_pod("shop", pods)["name"] == "shop-7d9f6c8b5-x2k4p"
    assert observe.pick_pod("shop-tick", pods)["name"] == "shop-tick-2991-abcde"
