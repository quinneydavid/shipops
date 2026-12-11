"""Pipeline view: pure stage functions with fixtures, plus the collectors against fakes (no network, no cluster)."""
import io
import json
import time
import urllib.error

from shipops import pipeline as pl

REPO = "https://github.com/example-org/demo"
SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
MAIN = "ffffeeee0000111122223333444455556666aaaa"


def pr(**kw):
    base = {"number": 7, "state": "open", "title": "Add tyre wear", "html_url": f"{REPO}/pull/7",
            "created_at": "2026-11-16T10:00:00Z", "merged_at": None, "head": {"sha": SHA}, "merge_commit_sha": None}
    base.update(kw)
    return base


def run(name="build", status="completed", conclusion="success", start="2026-11-16T10:01:00Z",
        end="2026-11-16T10:04:00Z"):
    return {"name": name, "status": status, "conclusion": conclusion, "started_at": start, "completed_at": end,
            "html_url": f"{REPO}/runs/{name}"}


def flux(status="True", reason="ReconciliationSucceeded", rev="main@sha1:0123456789abcdef", msg="", suspend=False):
    return {"spec": {"suspend": suspend}, "status": {"lastAppliedRevision": rev, "conditions": [
        {"type": "Ready", "status": status, "reason": reason, "message": msg,
         "lastTransitionTime": "2026-11-16T10:10:00Z"}]}}


def states(p):
    return {s["key"]: s["state"] for s in p["stages"]}


# --- pure stage functions --------------------------------------------------------------------------------------
def test_tracked_change_follows_open_pr_then_main():
    assert pl.tracked_change([pr()], MAIN) == {"sha": SHA, "pr": pr(), "merged": False}
    merged = pr(state="closed", merged_at="2026-11-16T11:00:00Z", merge_commit_sha=MAIN)
    assert pl.tracked_change([merged], MAIN)["pr"] is merged
    moved = pr(state="closed", merged_at="2026-11-16T11:00:00Z", merge_commit_sha="0" * 40)
    out = pl.tracked_change([moved], MAIN)
    assert out["sha"] == MAIN and out["pr"] is None
    assert pl.tracked_change([], MAIN)["sha"] == MAIN


def test_pr_stage_states():
    assert pl.pr_stage({"pr": pr()})["state"] == "running"
    m = pl.pr_stage({"pr": pr(state="closed", merged_at="2026-11-16T11:00:00Z")})
    assert m["state"] == "passed" and m["finished"] - m["started"] == 3600 and m["link"].endswith("/pull/7")
    assert pl.pr_stage({"pr": None})["state"] == "skipped"
    closed = pl.pr_stage({"pr": None, "last_pr": pr(state="closed")})
    assert closed["state"] == "skipped" and "closed without merge" in closed["detail"]


def test_ci_stage_rollup():
    assert pl.ci_stage([], [], SHA, REPO)["state"] == "pending"
    ok = pl.ci_stage([run(), run("tests", end="2026-11-16T10:06:00Z")], [], SHA, REPO)
    assert ok["state"] == "passed" and ok["finished"] - ok["started"] == 300 and ok["passed"] == 2
    assert ok["link"] == f"{REPO}/commit/{SHA}/checks"
    going = pl.ci_stage([run(), run("tests", status="in_progress", conclusion=None, end=None)], [], SHA, REPO)
    assert going["state"] == "running" and "tests running" in going["detail"] and going["finished"] is None
    bad = pl.ci_stage([run(), run("secretscan", conclusion="failure"), run("lint", conclusion="timed_out")], [],
                      SHA, REPO)
    assert bad["state"] == "failed" and bad["failing"] == "secretscan" and "+1 more" in bad["detail"]
    assert bad["link"] == f"{REPO}/runs/secretscan"
    status_only = pl.ci_stage([], [{"context": "ci/legacy", "state": "error", "target_url": "https://ci.example/1",
                                    "created_at": "2026-11-16T10:00:00Z"}], SHA, REPO)
    assert status_only["state"] == "failed" and status_only["link"] == "https://ci.example/1"
    assert pl.ci_stage([run(conclusion="skipped"), run("x", conclusion="neutral")], [], SHA, REPO)["state"] == "passed"


def test_image_stage():
    assert pl.image_stage({"configured": False})["state"] == "skipped"
    assert pl.image_stage({"configured": True, "error": "HTTP 500"})["state"] == "skipped"
    hit = pl.image_stage({"configured": True, "found": True, "image": "apps/demo", "tag": "a1b2c3d"})
    assert hit["state"] == "passed" and hit["detail"] == "apps/demo:a1b2c3d" and hit["tag"] == "a1b2c3d"
    wait = pl.image_stage({"configured": True, "found": False, "image": "apps/demo", "merged": False})
    assert wait["state"] == "pending" and "after merge" in wait["detail"]


def test_gitops_stage():
    assert pl.gitops_stage({"configured": False})["state"] == "skipped"
    g = {"configured": True, "kind": "Kustomization", "name": "demo", "namespace": "flux-system"}
    ok = pl.gitops_stage({**g, "object": flux()})
    assert ok["state"] == "passed" and ok["revision"].startswith("main@") and ok["matches"] is False
    assert pl.gitops_stage({**g, "object": flux(rev=f"main@sha1:{SHA}")}, SHA)["matches"] is True
    assert pl.gitops_stage({**g, "object": flux("False", "Progressing")})["state"] == "running"
    assert pl.gitops_stage({**g, "object": flux("Unknown", "Progressing")})["state"] == "running"
    bad = pl.gitops_stage({**g, "object": flux("False", "BuildFailed", msg="kustomize build failed")})
    assert bad["state"] == "failed" and "kustomize build failed" in bad["detail"]
    assert pl.gitops_stage({**g, "object": flux(suspend=True)})["state"] == "skipped"
    hr = {"status": {"history": [{"chartVersion": "1.4.0"}], "conditions": [{"type": "Ready", "status": "True"}]}}
    assert pl.gitops_stage({**g, "kind": "HelmRelease", "object": hr})["revision"] == "1.4.0"
    assert pl.gitops_stage({**g, "error": "kubectl not installed"})["state"] == "skipped"


def test_live_stage():
    assert pl.live_stage({})["state"] == "skipped"
    assert pl.live_stage({"url": "https://demo.example.org", "status": 200, "ms": 41})["detail"] == "answers 200 in 41 ms"
    assert pl.live_stage({"url": "https://demo.example.org", "status": 403})["state"] == "passed"
    assert pl.live_stage({"url": "https://demo.example.org", "status": 502})["state"] == "failed"
    assert pl.live_stage({"url": "https://demo.example.org", "error": "URLError: timed out"})["detail"].startswith("URLError")


# --- assemble / build ------------------------------------------------------------------------------------------
def facts(**kw):
    base = {"repo_url": REPO, "pulls": [pr(state="closed", merged_at="2026-11-16T10:30:00Z", merge_commit_sha=MAIN)],
            "main_sha": MAIN, "commit": {"sha": MAIN, "html_url": f"{REPO}/commit/{MAIN}",
                                         "commit": {"message": "Add tyre wear (#7)\n\nbody",
                                                    "committer": {"date": "2026-11-16T10:30:00Z"}}},
            "check_runs": [run()], "statuses": [],
            "image": {"configured": True, "found": True, "image": "apps/demo", "tag": "ffffeee"},
            "gitops": {"configured": True, "kind": "Kustomization", "name": "demo", "namespace": "flux-system",
                       "object": flux()},
            "live": {"url": "https://demo.example.org", "status": 200, "ms": 30, "at": 1.0}}
    base.update(kw)
    return base


def test_build_all_green_is_live():
    p = pl.build(facts(), now=100.0)
    assert states(p) == {k: "passed" for k in pl.STAGES}
    assert p["state"] == "passed" and p["label"] == "Live" and p["sha"] == MAIN
    assert p["stages"][0]["detail"] == "ffffeee Add tyre wear (#7)"
    s = pl.summary(p)
    assert s["stages"]["live"] == "passed" and s["sha"] == "ffffeee" and s["ci_failing"] is None


def test_build_ci_failure_stops_the_line():
    p = pl.build(facts(check_runs=[run(), run("tests", conclusion="failure")],
                       image={"configured": True, "found": False, "image": "apps/demo"}))
    st = states(p)
    assert st["ci"] == "failed" and st["image"] == "skipped" and st["deploy"] == "skipped"
    assert p["state"] == "failed" and p["label"] == "Checks failed"
    dep = p["stages"][4]
    assert dep["detail"] == "stopped at Checks" and dep["note"].startswith("now: Kustomization")
    assert pl.summary(p)["ci_failing"] == "tests"


def test_build_open_pr_waits_for_merge_and_keeps_what_runs_now():
    p = pl.build(facts(pulls=[pr()], commit=None, image={"configured": True, "found": False, "image": "apps/demo"}))
    st = states(p)
    assert st["pr"] == "running" and st["ci"] == "passed" and st["image"] == "pending"
    assert st["deploy"] == "pending" and st["live"] == "pending"
    assert p["label"] == "Waiting for merge" and p["sha"] == SHA
    assert p["stages"][4]["detail"] == "waits for pull request" and "ready" in p["stages"][4]["note"]


def test_build_deploy_matching_revision_counts_even_with_gate_closed():
    p = pl.build(facts(check_runs=[run(status="in_progress", conclusion=None, end=None)],
                       gitops={"configured": True, "kind": "Kustomization", "name": "demo", "namespace": "flux-system",
                               "object": flux(rev=f"main@sha1:{MAIN}")}))
    assert states(p)["deploy"] == "passed" and states(p)["ci"] == "running" and p["label"] == "Checks running"


def test_build_nothing_configured_is_all_skipped_not_an_error():
    p = pl.build({"github_error": "GitHub App not configured", "image": {"configured": False},
                  "gitops": {"configured": False}, "live": {}})
    assert set(states(p).values()) == {"skipped"} and p["state"] == "skipped" and p["label"] == "No pipeline"
    assert p["stages"][0]["detail"] == "GitHub App not configured"


def test_since_is_kept_while_state_holds():
    a = pl.build(facts(image={"configured": True, "found": False, "image": "apps/demo"}), now=100.0)
    b = pl.build(facts(image={"configured": True, "found": False, "image": "apps/demo"}), prev=a, now=160.0)
    c = pl.build(facts(), prev=b, now=220.0)
    img = lambda p: p["stages"][3]
    assert img(b)["since"] == 100.0 and img(c)["since"] == 220.0 and img(c)["finished"] == 220.0
    other = pl.build(facts(pulls=[pr()]), prev=c, now=300.0)        # another commit: times start over
    assert other["stages"][2]["since"] == 300.0


# --- configuration ---------------------------------------------------------------------------------------------
def test_project_config_defaults_and_overrides():
    row = {"name": "demo", "repo": "example-org/demo", "extra": {"runs_on": "core"}}
    c = pl.project_config({}, row, "example-org")
    assert c["repo"] == "example-org/demo" and c["image"] == "demo" and c["gitops"] is None and c["live_url"] is None
    c = pl.project_config({"registry_project": "apps", "kubeconfig": "~/.kube/ro.yaml"}, row, "example-org")
    assert c["image"] == "apps/demo"
    assert c["gitops"] == {"kind": "Kustomization", "name": "demo", "namespace": "flux-system"}
    cfg = {"kubeconfig": "~/k", "gitops_namespace": "apps", "projects": {"demo": {
        "live_url": "https://demo.example.org", "image": "team/demo-web", "gitops": {"kind": "HelmRelease"}}}}
    c = pl.project_config(cfg, row, "example-org")
    assert c["live_url"] == "https://demo.example.org" and c["image"] == "team/demo-web"
    assert c["gitops"] == {"kind": "HelmRelease", "name": "demo", "namespace": "apps"}
    assert pl.project_config({}, {"name": "x", "repo": "not a repo", "extra": {}}, None)["repo"] is None
    assert pl.tag_candidates(list(pl.DEFAULT_TAGS), SHA) == [SHA, "a1b2c3d", "sha-a1b2c3d"]


def test_parse_challenge():
    ch = pl.parse_challenge('Bearer realm="https://registry.example.com/service/token",service="harbor-registry",'
                            'scope="repository:apps/demo:pull"')
    assert ch == {"scheme": "bearer", "realm": "https://registry.example.com/service/token",
                  "service": "harbor-registry", "scope": "repository:apps/demo:pull"}


# --- collectors against fakes ----------------------------------------------------------------------------------
class Resp(io.BytesIO):
    def __init__(self, status=200, body=b""):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(url, code, headers=None):
    import email.message
    h = email.message.Message()
    for k, v in (headers or {}).items():
        h[k] = v
    return urllib.error.HTTPError(url, code, "x", h, io.BytesIO(b""))


def test_registry_token_flow_with_basic_credential():
    seen = []

    def opener(req, timeout=10):
        seen.append((req.get_method(), req.full_url, req.headers.get("Authorization")))
        if "/service/token" in req.full_url:
            return Resp(200, json.dumps({"token": "t0k"}).encode())
        if req.headers.get("Authorization") == "Bearer t0k":
            if req.full_url.endswith("/a1b2c3d"):
                return Resp(200)
            raise http_error(req.full_url, 404)
        raise http_error(req.full_url, 401, {"WWW-Authenticate": 'Bearer realm="https://registry.example.com/service/token",service="r"'})

    cfg = {"registry_url": "https://registry.example.com", "registry_credential": "env:REG",
           "registry_link": "https://registry.example.com/ui/{image}/{tag}"}
    pcfg = {"image": "apps/demo", "tags": list(pl.DEFAULT_TAGS)}
    out = pl.collect_image(cfg, pcfg, SHA, lambda ref: "robot:pw", opener)
    assert out["found"] and out["tag"] == "a1b2c3d" and out["link"].endswith("/apps/demo/a1b2c3d")
    token_calls = [s for s in seen if "/service/token" in s[1]]
    assert token_calls and token_calls[0][2].startswith("Basic ") and "scope=repository%3Aapps%2Fdemo%3Apull" in token_calls[0][1]


def test_collectors_skip_cleanly():
    assert pl.collect_image({}, {"image": "x", "tags": []}, SHA, lambda r: "")["configured"] is False

    def boom(req, timeout=10):
        raise http_error(req.full_url, 500)
    out = pl.collect_image({"registry_url": "https://registry.example.com"}, {"image": "x", "tags": ["{short}"]},
                           SHA, lambda r: "", boom)
    assert out["error"] == "registry answered HTTP 500"
    assert pl.collect_gitops({}, {"gitops": {"kind": "Kustomization"}})["configured"] is False
    g = {"gitops": {"kind": "Kustomization", "name": "demo", "namespace": "flux-system"}}

    def no_kubectl(*a, **k):
        raise FileNotFoundError
    assert pl.collect_gitops({"kubeconfig": "/k"}, g, no_kubectl)["error"] == "kubectl not installed"

    class Done:
        returncode, stdout, stderr = 0, json.dumps(flux()), ""
    calls = []
    got = pl.collect_gitops({"kubeconfig": "/k"}, g, lambda cmd, **k: calls.append(cmd) or Done())
    assert got["object"]["status"]["lastAppliedRevision"].startswith("main@")
    assert calls[0][:3] == ["kubectl", "--kubeconfig", "/k"] and "get" in calls[0] and "-o" in calls[0]
    assert pl.probe_url(None) == {}
    assert pl.probe_url("https://x.example", lambda r, timeout=10: Resp(204))["status"] == 204
    assert pl.probe_url("https://x.example", lambda r, timeout=10: (_ for _ in ()).throw(http_error("u", 503)))["status"] == 503
    assert "error" in pl.probe_url("ftp://x")


class FakeGH:
    def repo_info(self, repo):
        return {"default_branch": "main"}

    def commit(self, repo, ref):
        sha = MAIN if ref == "main" else ref
        return {"sha": sha, "html_url": f"{REPO}/commit/{sha}", "commit": {"message": "msg", "committer": {"date": "2026-11-16T10:30:00Z"}}}

    def pulls(self, repo):
        return [pr()]

    def check_runs(self, repo, sha):
        assert sha == SHA
        return [run()]

    def statuses(self, repo, sha):
        return []


class Settings:
    def __init__(self, raw):
        self.raw = raw

    def get(self, dotted, default=None):
        node = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def secret(self, ref):
        raise AssertionError("no secret needed")


def test_collect_end_to_end_with_fakes():
    row = {"name": "demo", "repo": "example-org/demo", "extra": {}}
    p = pl.collect(row, Settings({"git": {"org": "example-org"}}), lambda: FakeGH())
    assert states(p)["pr"] == "running" and states(p)["ci"] == "passed" and states(p)["image"] == "skipped"
    assert p["sha"] == SHA and p["repo_url"] == REPO
    broken = pl.collect(row, Settings({}), lambda: (_ for _ in ()).throw(RuntimeError("no key")))
    assert broken["stages"][0]["state"] == "skipped" and "not available" in broken["stages"][0]["detail"]
    assert pl.collect(row, None, None)["stages"][2]["detail"] == "GitHub App not configured"


def test_cache_background_and_rate_limit():
    calls = []

    def slow(row, prev):
        calls.append(row["name"])
        time.sleep(0.1)
        return {"sha": "x", "stages": [], "state": "passed"}

    c = pl.PipelineCache(slow, ttl=60)
    assert c.get({"name": "demo"}) is None                 # never blocks
    for _ in range(100):
        if c.results.get("demo"):
            break
        time.sleep(0.02)
    assert c.get({"name": "demo"})["state"] == "passed"
    assert calls == ["demo"]                                # second get within ttl: no second run

    c2 = pl.PipelineCache(lambda row, prev: 1 / 0, ttl=0)
    c2.get({"name": "demo"})
    for _ in range(100):
        if c2.results.get("demo"):
            break
        time.sleep(0.02)
    assert c2.results["demo"]["state"] == "skipped"


def test_gitops_context_per_project_wins():
    """One kubeconfig, several clusters: an imported app carries its cluster as the kube context."""
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        import subprocess
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    pcfg = pl.project_config({"kubeconfig": "~/k", "kube_context": "core"},
                                   {"name": "shop", "extra": {"gitops": {"kind": "HelmRelease", "name": "shop",
                                                                         "namespace": "retail", "context": "edge"}}}, None)
    assert pcfg["gitops"]["context"] == "edge"
    pl.collect_gitops({"kubeconfig": "~/k", "kube_context": "core"}, pcfg, run=run)
    assert seen["cmd"][seen["cmd"].index("--context") + 1] == "edge"
