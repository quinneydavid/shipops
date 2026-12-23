import json

import pytest

from shipops import config, gate, registry, release as rl

REG = "registry.example.com/apps"
D_OLD = "sha256:" + "1" * 64
D_NEW = "sha256:" + "2" * 64


# --- project.yaml -------------------------------------------------------------------------------------------------

def test_spec_defaults_to_the_imported_image():
    s = rl.parse_spec(None, "apps/sg-card-advisor")
    assert [i.name for i in s.images] == ["sg-card-advisor"] and s.registries == ["harbor"] and s.version_file is None


def test_spec_release_block():
    s = rl.parse_spec("name: x\nrelease:\n  version_file: app/__init__.py\n  registries: [harbor, ghcr]\n"
                      "  images:\n    - name: miles-planner\n      replaces: sg-card-advisor\n    - web\n")
    assert s.version_file == "app/__init__.py" and s.registries == ["harbor", "ghcr"]
    assert [(i.name, i.replaces) for i in s.images] == [("miles-planner", "sg-card-advisor"), ("web", None)]


@pytest.mark.parametrize("text", ["release:\n  registries: [ghcr]\n", "release:\n  registries: [harbor, dockerhub]\n",
                                  "release:\n  images: ['Bad Name']\n", "release: [1]\n"])
def test_spec_refuses(text):
    with pytest.raises(rl.ReleaseError):
        rl.parse_spec(text)


def test_version_in_file():
    assert rl.version_in_file('__version__ = "0.10.13"\n', "0.10.13")
    assert not rl.version_in_file('__version__ = "0.10.130"\n', "0.10.13")
    assert not rl.version_in_file('__version__ = "10.10.13"\n', "0.10.13")
    assert not rl.version_in_file(None, "1.0.0")


# --- build ---------------------------------------------------------------------------------------------------------

BUILD = {"metadata": {"name": "miles-planner"},
         "spec": {"source": {"type": "Git", "git": {"url": "https://github.com/o/r", "revision": "main"}},
                  "strategy": {"kind": "BuildStrategy", "name": "buildkit"},
                  "output": {"image": f"{REG}/miles-planner", "pushSecret": "harbor-push"}}}


def test_buildrun_pins_tag_and_version():
    br = rl.buildrun(BUILD, "0.10.13", "miles-planner")
    spec = br["spec"]["build"]["spec"]
    assert spec["source"]["git"]["revision"] == "v0.10.13"
    assert spec["output"]["image"] == f"{REG}/miles-planner:0.10.13"
    assert br["metadata"]["labels"]["shipops.dev/started-by"] == "shipops"
    b2 = {"metadata": {"name": "app"}, "spec": {"source": {"git": {"revision": "main"}}, "output": {"image": "r.example.org/app"}}}
    assert "example.org/project" in rl.buildrun(b2, "1.0.0", "app", label_prefix="example.org/")["metadata"]["labels"]
    assert BUILD["spec"]["source"]["git"]["revision"] == "main"          # the Build itself is untouched


def test_buildrun_result():
    ok = {"status": {"conditions": [{"type": "Succeeded", "status": "True"}], "output": {"digest": D_NEW}}}
    bad = {"status": {"conditions": [{"type": "Succeeded", "status": "False", "reason": "Failed"}],
                      "failureDetails": {"message": "RUN pip install: exit 1"}}}
    assert rl.buildrun_result(ok) == ("passed", D_NEW, "")
    assert rl.buildrun_result(bad) == ("failed", "", "RUN pip install: exit 1")
    assert rl.buildrun_result({})[0] == "running"


# --- deploy PR -----------------------------------------------------------------------------------------------------

PLAIN = f"""      containers:
        - name: web
          image: {REG}/sg-card-advisor:0.10.10@{D_OLD}
        - name: other
          image: {REG}/sg-card-advisor-extra:1.0.0@{D_OLD}
"""
HELM = f"""        image:
          repository: {REG}/race-wall
          tag: 0.14.0@{D_OLD}
          pullPolicy: IfNotPresent
"""


def test_bump_plain_image_lines_and_rename():
    new, n = rl.bump(PLAIN, REG, "sg-card-advisor", "miles-planner", "0.10.13", D_NEW)
    assert n == 1 and f"image: {REG}/miles-planner:0.10.13@{D_NEW}" in new
    assert f"{REG}/sg-card-advisor-extra:1.0.0@{D_OLD}" in new          # a longer name is a different image


def test_bump_helm_repository_and_tag():
    new, n = rl.bump(HELM, REG, "race-wall", "race-wall", "0.14.1", D_NEW)
    assert n == 1 and f"repository: {REG}/race-wall\n" in new and f"tag: 0.14.1@{D_NEW}\n" in new


def test_a_release_leaves_jobs_alone():
    """A Job's pod template never changes: a new image in a finished one stopped every app of the Kustomization."""
    image = f"{REG}/shipops-tv:0.3.88@{D_NEW}"
    job = f"# one-off\napiVersion: batch/v1\nkind: Job\nmetadata:\n  name: tv-test\nspec: {{template: {{}}}}\nx:\n  image: {image}\n"
    cron = job.replace("kind: Job", "kind: CronJob")
    forced = job.replace("  name: tv-test", '  name: tv-test\n  annotations: {kustomize.toolkit.fluxcd.io/force: "enabled"}')
    new = "sha256:" + "e" * 64

    def bump(text):
        return rl.bump(text, REG, "shipops-tv", "shipops-tv", "0.3.89", new)
    assert bump(job) == (job, 0)
    for text in (cron, forced):
        assert bump(text) == (text.replace(f"0.3.88@{D_NEW}", f"0.3.89@{new}"), 1)
    assert bump(f"{job}---\n{cron}---\n{job}") == (f"{job}---\n{bump(cron)[0]}---\n{job}", 1)


def test_find_refs():
    files = {"a/app.yaml": PLAIN, "b/hr.yaml": HELM, "c/x.yaml": "image: docker.io/nginx:1"}
    assert rl.find_refs(files, REG, ["sg-card-advisor", "race-wall"]) == {
        "a/app.yaml": ["sg-card-advisor"], "b/hr.yaml": ["race-wall"]}


def test_running_digests_only_ready_pods():
    pod = lambda ready, d: {"status": {"conditions": [{"type": "Ready", "status": "True" if ready else "False"}],  # noqa: E731
                                       "containerStatuses": [{"ready": ready, "imageID": f"{REG}/x@{d}"}]}}
    assert rl.running_digests({"items": [pod(True, D_NEW), pod(False, D_OLD)]}) == {D_NEW}


# --- state machine -------------------------------------------------------------------------------------------------

def rel(**kw):
    base = rl.begin("0.10.13", "a" * 40, rl.parse_spec("release:\n  images:\n    - name: miles-planner\n"
                                                        "      replaces: sg-card-advisor\n"), 1000.0)
    base.update(kw)
    return base


def test_tagged_without_a_build_opens_a_build_pr_then_builds_after_the_merge():
    new, acts = rl.step(rel(), rl.Facts(builds={"miles-planner": None}), 1001)
    assert new["state"] == "tagged" and acts == ["open-build-pr"]
    waiting = rel(state="build-pr", build_pr=12)
    assert rl.step(waiting, rl.Facts(builds={"miles-planner": None}, pr={"state": "open"}), 1002) == (waiting, [])
    assert rl.step(waiting, rl.Facts(builds={"miles-planner": BUILD}), 1003)[1] == ["create-buildruns"]
    closed = rl.step(waiting, rl.Facts(builds={"miles-planner": None}, pr={"state": "closed"}), 1004)[0]
    assert closed["state"] == "failed" and "closed without merging" in closed["error"]
    assert rl.next_command(waiting) == "merge 12" and "#12" in rl.status_text("x", {**waiting, "version": "1.0.0"})
    new, acts = rl.step(rel(), rl.Facts(builds={"miles-planner": BUILD}), 1001)
    assert new["state"] == "tagged" and acts == ["create-buildruns"]


def test_building_to_built_to_pr():
    r = rel(state="building", buildruns=["br-1"], image_base={"miles-planner": f"{REG}/miles-planner"})
    running = {"br-1": {"status": {"conditions": [{"type": "Succeeded", "status": "Unknown"}]}}}
    assert rl.step(r, rl.Facts(buildruns=running), 1002) == (r, [])
    done = {"br-1": {"status": {"conditions": [{"type": "Succeeded", "status": "True"}], "output": {"digest": D_NEW}}}}
    new, acts = rl.step(r, rl.Facts(buildruns=done), 1003)
    assert new["state"] == "built" and acts == ["open-pr"]
    assert new["built"] == [{"name": "miles-planner", "replaces": "sg-card-advisor", "buildrun": "br-1",
                             "digest": D_NEW, "image": f"{REG}/miles-planner:0.10.13"}]


def test_build_failure_is_reported():
    r = rel(state="building", buildruns=["br-1"], image_base={})
    bad = {"br-1": {"status": {"conditions": [{"type": "Succeeded", "status": "False", "message": "push denied"}]}}}
    new, _ = rl.step(r, rl.Facts(buildruns=bad), 1003)
    assert new["state"] == "failed" and new["failed_at"] == "build" and "push denied" in new["error"]


def test_pr_merged_then_live_or_stuck():
    built = [{"name": "miles-planner", "digest": D_NEW, "image": "x"}]
    r = rel(state="pr-open", pr=812, built=built)
    assert rl.step(r, rl.Facts(pr={"state": "open"}), 1004)[0]["state"] == "pr-open"
    assert rl.step(r, rl.Facts(pr={"state": "closed", "merged": False}), 1004)[0]["state"] == "failed"
    merged, _ = rl.step(r, rl.Facts(pr={"state": "closed", "merged": True}), 2000)
    assert merged["state"] == "merged"
    assert rl.step(merged, rl.Facts(digests={D_OLD}), 2100)[0]["state"] == "merged"
    assert rl.step(merged, rl.Facts(digests={D_NEW, D_OLD}), 2100)[0]["state"] == "live"
    assert rl.step(merged, rl.Facts(digests={D_OLD}), 2000 + 3 * 3600)[0]["state"] == "stuck"


def test_status_text_ends_with_the_next_command():
    t = rl.status_text("cards", rel(state="pr-open", pr=812, pr_url="https://x/812", deploy_repo="gitops",
                                    built=[{"image": f"{REG}/miles-planner:0.10.13", "digest": D_NEW}]))
    assert t.splitlines()[-1] == "merge 812" and "Deploy PR #812" in t
    assert rl.next_command(rel(state="live")) is None
    assert "FAILED at build" in rl.status_text("cards", rel(state="failed", failed_at="build", error="boom"))
    assert "No release" in rl.status_text("cards", None)


# --- gate ----------------------------------------------------------------------------------------------------------

class FakeGH:
    org = "example-org"

    def __init__(self, files):
        self.files, self.tags = files, []

    def branch_sha(self, repo, branch="main"):
        return "c" * 40

    def file(self, repo, path, ref="main"):
        return self.files.get(path)

    def tag(self, repo, name, sha):
        self.tags.append(name)
        return {}


@pytest.fixture
def env(tmp_path):
    s = config.Settings(raw={"git": {"org": "example-org", "lab_repos": ["gitops"]}})
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("cards", repo="example-org/cards")
    reg.update("cards", extra={"image": "apps/sg-card-advisor", "runs_on": "edge"})
    return s, reg


def test_gate_release_checks_version_file_and_starts_the_release(env):
    s, reg = env
    gate.handle("cards", "log-prompt", s, reg, stdin_text="release 0.10.13")
    gh = FakeGH({"project.yaml": "name: cards\nrelease:\n  version_file: cards/__init__.py\n",
                 "cards/__init__.py": '__version__ = "0.10.12"\n'})
    out = gate.handle("cards", "release 0.10.13", s, reg, gh=gh)
    assert out["ok"] is False and "does not say 0.10.13" in out["refused"][0] and not gh.tags
    gh.files["cards/__init__.py"] = '__version__ = "0.10.13"\n'
    out = gate.handle("cards", "release 0.10.13", s, reg, gh=gh)
    assert out["ok"] and gh.tags == ["v0.10.13"] and "shipops status" in out["next"]
    r = reg.get("cards")["extra"]["release"]
    assert r["state"] == "tagged" and r["images"] == [{"name": "sg-card-advisor", "replaces": "sg-card-advisor"}]
    st = gate.handle("cards", "status", s, reg)
    assert st["ok"] and st["release"]["version"] == "0.10.13" and "tagged v0.10.13" in st["text"]


def test_gate_status_without_release(env):
    s, reg = env
    st = gate.handle("cards", "status", s, reg)
    assert st["ok"] and st["release"] is None and st["next"] is None


def test_tick_dry_run_reads_but_changes_nothing(env, tmp_path):
    s, reg = env
    s.raw["release"] = {"build": {"registry": REG}, "deploy_repo": "gitops"}
    reg.update("cards", extra={"release": rel()})
    calls, out = [], []

    class R:
        def __init__(self, stdout, rc=0):
            self.stdout, self.returncode, self.stderr = stdout, rc, ""

    def run(cmd, **kw):
        calls.append(cmd)
        return R(json.dumps(BUILD))
    rl.tick(s, reg, lambda: None, live=False, out=out.append, run=run)
    assert any("get" in c and "builds.shipwright.io" in c for c in calls)
    assert all("--kubeconfig" not in c for c in calls)          # in-cluster by default
    assert not any("create" in c for c in calls)
    assert reg.get("cards")["extra"]["release"]["state"] == "tagged" and "dry run" in out[0]


def test_kubectl_in_cluster_has_no_client_flags():
    assert rl.kubectl_cmd("in-cluster", "get", "pods") == ["kubectl", "get", "pods"]
    assert rl.kubectl_cmd(None, "get", "pods") == ["kubectl", "get", "pods"]
    assert rl.kubectl_cmd("/k", "get", "pods") == ["kubectl", "--kubeconfig", "/k", "get", "pods"]


def test_merged_on_a_cluster_shipops_cannot_see_ends_as_deployed():
    r = rel(state="merged", pr=812, t_merged=2000, built=[{"digest": D_NEW, "image": "x"}])
    new, _ = rl.step(r, rl.Facts(can_check=False), 2100)
    assert new["state"] == "deployed" and "deployed" in rl.DONE
    assert "did not check" in rl.status_text("cards", new)


def test_build_manifest_and_kustomization_line():
    import yaml
    doc = yaml.safe_load(rl.build_manifest("shipops-tv", "https://github.com/o/shipops", "reg.example/apps",
                                           "deploy/tv/Dockerfile", ".", project="shipops"))
    assert doc["kind"] == "Build" and doc["metadata"]["name"] == "shipops-tv"
    assert doc["spec"]["paramValues"] == [{"name": "dockerfile", "value": "deploy/tv/Dockerfile"}]
    assert doc["spec"]["output"] == {"image": "reg.example/apps/shipops-tv", "pushSecret": "harbor-push"}
    assert "contextDir" not in doc["spec"]["source"]
    sub = yaml.safe_load(rl.build_manifest("x", "u", "r", context="app/"))
    assert sub["spec"]["source"]["contextDir"] == "app" and sub["spec"]["paramValues"][0]["value"] == "Dockerfile"
    k = "kind: Kustomization\nnamespace: build\nresources:\n  - harbor-push.yaml\n  - a.yaml\n"
    out = rl.add_resource(k, "b.yaml")
    assert out.endswith("  - a.yaml\n  - b.yaml\n") and rl.add_resource(out, "b.yaml") == out


def test_release_images_dockerfile_must_stay_in_the_repo():
    spec = rl.parse_spec("release:\n  images:\n    - {name: tv, dockerfile: deploy/tv/Dockerfile}\n")
    assert spec.images[0].dockerfile == "deploy/tv/Dockerfile"
    import pytest
    for bad in ("/etc/passwd", "../x/Dockerfile", "a b"):
        with pytest.raises(rl.ReleaseError, match="path inside the repo"):
            rl.parse_spec(f"release:\n  images:\n    - {{name: tv, dockerfile: '{bad}'}}\n")
    rec = rl.begin("1.0.0", "abc", spec, 1.0)
    assert rec["images"] == [{"name": "tv", "replaces": "tv", "dockerfile": "deploy/tv/Dockerfile"}]


def test_merged_release_goes_live_through_observe_when_release_clusters_do_not_list_it(tmp_path):
    from shipops import config, registry
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("app", repo="o/app", state="active")
    r = rel(state="merged", t_merged=1000, built=[{"name": "app", "replaces": "app", "digest": "sha256:aa", "image": "x"}])
    reg.update("app", extra={"release": r, "runs_on": "core"})
    s = config.Settings(raw={"release": {"build": {"registry": "reg.example/apps"}, "deploy_repo": "gitops", "clusters": {}}})
    rl.tick(s, reg, lambda: object(), live=True, out=lambda *_: None, digests_fn=lambda *a: {"sha256:aa"})
    assert reg.get("app")["extra"]["release"]["state"] == "live"
    reg.update("app", extra={"release": r})
    rl.tick(s, reg, lambda: object(), live=True, out=lambda *_: None, digests_fn=lambda *a: None)
    assert reg.get("app")["extra"]["release"]["state"] == "deployed"           # cannot see at all: said plainly


def test_health_url_confirms_live_and_is_shown():
    assert rl.health_says_version("ok 0.10.16", "0.10.16") and not rl.health_says_version("ok 0.10.160", "0.10.16")
    r = rel(state="merged", t_merged=1000, health_url="http://app/healthz",
            built=[{"name": "a", "replaces": "a", "digest": "sha256:aa", "image": "x"}])
    new, _ = rl.step(r, rl.Facts(can_check=False, health="ok " + r["version"]), 1001)
    assert new["state"] == "live" and new["live_by"] == "health" and "Health: ok" in rl.status_text("x", new)
    old, _ = rl.step(r, rl.Facts(can_check=False, health="ok 0.0.1"), 1001)
    assert old["state"] == "merged"                                     # old version still answering: keep waiting
    no_health = {k: v for k, v in r.items() if k != "health_url"}
    assert rl.step(no_health, rl.Facts(can_check=False), 1001)[0]["state"] == "deployed"
    spec = rl.parse_spec("release:\n  health_url: http://cards.cards.svc.cluster.local:8000/healthz\n")
    assert rl.begin("1.0.0", "s", spec, 1)["health_url"].endswith("/healthz")


def test_shipops_keeps_its_own_clone_secret():
    import json as _json
    from shipops import config
    assert rl.clone_secret_name({}) == "shipops-git-clone"
    assert rl.clone_secret_name({"clone_secret": "mine"}) == "mine"
    assert rl.clone_secret_name({"manage_clone_secret": False}) is None
    import datetime as dt
    t = dt.datetime(2026, 11, 18, 10, 0, tzinfo=dt.timezone.utc).timestamp()
    assert rl.needs_renewal(None, t) and rl.needs_renewal("2026-11-18T10:10:00Z", t)          # 10 min left
    assert not rl.needs_renewal("2026-11-18T10:50:00Z", t)                                    # 50 min left
    doc = rl.clone_secret_doc("shipops-git-clone", "build", "ghs_x", "2026-11-18T11:00:00Z")
    assert doc["type"] == "kubernetes.io/basic-auth" and doc["stringData"]["username"] == "x-access-token"

    calls = []

    class R:
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout, self.stderr = rc, out, ""

    def run(cmd, input=None, **k):
        calls.append((cmd, input))
        return R(0, "") if "get" in cmd else R(0, "secret/shipops-git-clone configured")

    class GH:
        def token(self, permissions=None, repositories=None):
            assert permissions == {"contents": "read", "metadata": "read"} and repositories is None
            return {"token": "ghs_secret", "expires_at": "2099-01-01T00:00:00Z"}
    s = config.Settings(raw={"release": {"build": {"registry": "r", "namespace": "build"}}})
    assert rl.keep_clone_secret(s, lambda: GH(), run=run) == "shipops-git-clone"
    applied = [c for c in calls if "apply" in c[0]]
    assert applied and _json.loads(applied[0][1])["stringData"]["password"] == "ghs_secret"
    assert all("ghs_secret" not in " ".join(c[0]) for c in calls)          # never on a command line

    def run_fresh(cmd, input=None, **k):
        return R(0, "2099-01-01T00:00:00Z") if "get" in cmd else R(1, "")
    assert rl.keep_clone_secret(s, lambda: GH(), run=run_fresh) == "shipops-git-clone"   # fresh: nothing renewed

    def run_denied(cmd, input=None, **k):
        return R(1, "") if True else None
    assert rl.keep_clone_secret(s, lambda: GH(), run=run_denied) is None      # no RBAC yet: Builds go without
