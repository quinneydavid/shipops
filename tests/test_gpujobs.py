import base64
import hashlib
import io
import json
import subprocess
import tarfile

import pytest

from shipops import cloudinit, config, gate, gpujobs, registry, render, render_client

SHA, MODEL_SHA = "a" * 40, "c" * 40
REPO = "example-org/shop"
IMAGES = {w: f"registry.example/tools/{w}-worker:1.0.0@sha256:" + d * 64 for w, d in (("blender", "b"), ("media", "d"), ("generate", "e"))}
SETTINGS = config.Settings(raw={"git": {"org": "example-org"}, "render": {"image": IMAGES["blender"]},
                                "gpu_jobs": {"media_image": IMAGES["media"], "generate_image": IMAGES["generate"]}})
PROJECT_YAML = f"""
name: shop
release: {{images: [{{name: shop-gpu}}]}}
needs:
  models:
    - {{name: some-org/pictures, kind: other, revision: {MODEL_SHA}, licence: apache-2.0}}
    - {{name: some-org/undated, kind: other}}
gpu_jobs:
  - {{name: bison, kind: blender, asset: bison}}
  - {{name: film, kind: capture, build: "npm ci && V=$(cat v) npm run build", serve: dist, page: "index.html?film=1", fps: 30, size: [1920, 1080], duration_s: 60, max_minutes: 120}}
  - {{name: film-web, kind: encode, from: film, loudness: -14, contact_sheet: [4, 3], outputs: ["*.mp4"]}}
  - {{name: pack, kind: generate, model: some-org/pictures, prompts: [a red kite], count: 4}}
  - {{name: undated, kind: generate, model: some-org/undated, prompts: [x]}}
  - {{name: undeclared, kind: generate, model: some-org/other, prompts: [x]}}
  - {{name: sim, kind: container, image: shop-gpu, command: "simulate --out $HOME", env: {{STEPS: 100}}, outputs: ["result.bin"]}}
  - {{name: foreign, kind: container, image: other-app, command: [run]}}
"""


class Source:
    org = "example-org"
    status = "behind"

    def token(self, repositories, permissions):
        assert repositories == ["shop"] and permissions == {"contents": "read"}
        return {"token": "fixture-only"}

    def _call(self, method, path, token):
        assert method == "GET" and token == "fixture-only"
        if path.endswith("/shop"):
            return {"default_branch": "main"}
        if "/contents/" in path:
            assert path == f"/repos/{REPO}/contents/project.yaml?ref={SHA}"
            return {"content": base64.b64encode(PROJECT_YAML.encode()).decode()}
        return {"status": self.status}


class Cluster:
    """What the gate asks of kubectl; one Job status for whatever runs now."""
    def __init__(self):
        self.jobs, self.calls, self.status = [], [], {"active": 1}

    def __call__(self, *args, data=None, stdout=None, **kw):
        self.calls.append(args)
        if args[0] == "create" and json.loads(data)["kind"] == "Job":
            self.jobs.append(json.loads(data))
        if args[:2] == ("get", "job"):
            return json.dumps({"status": self.status}).encode()
        if args[:2] == ("get", "events"):
            return b'{"items":[{"message":"exceeded quota: requests.nvidia.com/gpu"}]}'
        if args[0] == "logs":
            return b"mw: frame 120/1800, 9.1 per second\n"
        if stdout:
            stdout.write(b"archive")
        return b""


@pytest.fixture
def cluster(monkeypatch):
    kube = Cluster()
    monkeypatch.setattr(render, "kubectl", kube)
    monkeypatch.setattr(render, "download", lambda repo, rev, token, out: out.write(b"archive"))
    return kube


@pytest.fixture
def reg(tmp_path):
    db = registry.Registry(tmp_path / "db")
    db.create("shop", repo=REPO)
    db.create("other", repo="example-org/other")
    return db


def ask(reg, cmd, project="shop", **kw):
    return gate.handle(project, "gpu-job " + cmd, SETTINGS, reg, gh=Source(), **kw)


def pod(job):
    return job["spec"]["template"]["spec"]


def test_a_chain_runs_step_by_step_in_the_shared_queue(reg, cluster):
    out = ask(reg, f"film-web --rev {SHA} --preview")
    assert out["ok"], out
    run = out["run"]
    assert render_client.RUN.fullmatch(run) and ask(reg, f"status {run}")["text"].endswith("frame 120/1800, 9.1 per second")
    cluster.status = {"succeeded": 1}
    assert ask(reg, f"status {run}")["state"] == "2-record"          # a waiting client moves it on
    assert gpujobs.tick(reg)                                         # and so does the controller without one
    cluster.status = {}
    assert "waiting for GPU quota" in ask(reg, f"status {run}")["text"]
    cluster.status = {"succeeded": 1}
    assert ask(reg, f"status {run}")["state"] == "done" and len(cluster.jobs) == 3

    build, record, encode = cluster.jobs
    assert [j["metadata"]["name"] for j in cluster.jobs] == [f"render-{s}-{run}" for s in ("1-build", "2-record", "3-encode")]
    assert all(len(j["metadata"]["name"]) <= 63 for j in cluster.jobs)
    # only the build step carries the label that the internet rule selects, and it never holds the GPU
    assert [j["spec"]["template"]["metadata"]["labels"][render.APP] for j in cluster.jobs] == ["gpu-job-build", "gpu-job", "gpu-job"]
    assert ["nvidia.com/gpu" in str(pod(j)) for j in cluster.jobs] == [False, True, True]
    # waiting for the GPU does not eat the target's own minutes
    assert pod(record)["activeDeadlineSeconds"] == 120 * 60 and record["spec"]["activeDeadlineSeconds"] == 86400
    spec = pod(build)["containers"][0]["env"][0]["value"]
    assert "V=$$(cat v)" in spec                                     # Kubernetes must not expand the project's text
    mounts = {m["mountPath"]: m for m in pod(encode)["containers"][0]["volumeMounts"]}
    base = f"out/{SHA}/film-web/{run}"
    assert mounts["/in"] == {"name": "store", "mountPath": "/in", "subPath": base + "/film", "readOnly": True}
    assert mounts["/out"]["subPath"] == base + "/film-web" and mounts["/src"]["readOnly"]
    assert "fixture-only" not in str(cluster.jobs) + str(cluster.calls) + str(reg.audit_log())


def test_only_the_owning_project_reaches_a_run(reg, cluster):
    run = ask(reg, f"film --rev {SHA}")["run"]
    for verb in ("status", "log", "cancel", "fetch"):
        assert "no such run" in ask(reg, f"{verb} {run}", project="other", render_stream=io.BytesIO())["error"]
    stream = io.BytesIO()
    assert ask(reg, f"fetch {run}", render_stream=stream)["ok"] and stream.getvalue() == b"archive"
    assert "--- 1-build\nmw: frame" in ask(reg, f"log {run}")["text"]


def test_cancel_ends_the_run_and_frees_the_slot(reg, cluster):
    run = ask(reg, f"film --rev {SHA}")["run"]
    assert ask(reg, f"cancel {run}")["state"] == "cancelled"
    assert ("delete", "job", f"render-1-build-{run}", "--ignore-not-found", "--wait=false") in cluster.calls
    cluster.status = {"succeeded": 1}
    assert not gpujobs.tick(reg) and ask(reg, f"status {run}")["state"] == "cancelled" and len(cluster.jobs) == 1
    assert "already ended" in ask(reg, f"cancel {run}")["error"]


@pytest.mark.parametrize("cmd,why", [
    ("film --rev main", "40-character"), ("nothing --rev " + SHA, "no gpu_jobs target"),
    (f"film --rev {SHA} --set build=evil", "not changeable"), (f"film --rev {SHA} --set fps=500", "fps is not valid"),
    (f"film --rev {SHA} --set page=https://example.com", "page is not valid"),
    (f"pack --rev {SHA} --set model=a/b", "not changeable"), (f"undeclared --rev {SHA}", "not in needs.models"),
    (f"undated --rev {SHA}", "revision"), (f"foreign --rev {SHA}", "not in this project's release.images"),
    (f"sim --rev {SHA}", "release it first")])
def test_refused(reg, cluster, cmd, why):
    out = ask(reg, cmd)
    assert not out["ok"] and why in out["error"] and not cluster.jobs


def test_only_merged_commits(reg, cluster, monkeypatch):
    monkeypatch.setattr(Source, "status", "ahead")
    assert "default branch" in ask(reg, f"film --rev {SHA}")["error"]


def test_generate_gets_the_declared_model_read_only(reg, cluster):
    assert ask(reg, f"pack --rev {SHA} --set count=2 --set size=512x512")["ok"]
    worker = pod(cluster.jobs[0])["containers"][0]
    spec = json.loads(worker["env"][0]["value"])
    assert (spec["revision"], spec["licence"], spec["count"], spec["size"]) == (MODEL_SHA, "apache-2.0", 2, [512, 512])
    assert worker["image"] == IMAGES["generate"]
    assert {"name": "models", "mountPath": "/models", "readOnly": True} in worker["volumeMounts"]


def test_container_runs_the_projects_released_image_by_digest(reg, cluster):
    def built(version, sha, digit):
        return {"version": version, "sha": sha, "t_built": int(digit), "t_tagged": int(digit), "state": "live",
                "built": [{"name": "shop-gpu", "image": f"registry.example/apps/shop-gpu:{version}", "digest": "sha256:" + digit * 64}]}
    reg.update("shop", extra={"release": built("1.0.0", SHA, "1")})
    reg.update("shop", extra={"release": built("1.1.0", "f" * 40, "2")})
    assert ask(reg, f"sim --rev {SHA} --set STEPS=5")["ok"]
    worker = pod(cluster.jobs[0])["containers"][0]
    assert worker["image"].endswith("shop-gpu:1.0.0@sha256:" + "1" * 64)        # the release of this commit, not the newest
    assert worker["command"] == ["sh", "-ec", "simulate --out $$HOME"]
    assert {"name": "STEPS", "value": "5"} in worker["env"]
    cluster.status = {"succeeded": 1}
    gpujobs.tick(reg)
    seal = pod(cluster.jobs[1])["containers"][0]                                # the checked manifest is not the project's to write
    assert seal["image"] == IMAGES["media"] and seal["args"] == ["seal"] and "result.bin" in seal["env"][0]["value"]


def test_blender_kind_uses_the_blender_worker(reg, cluster):
    assert ask(reg, f"bison --rev {SHA} --preview")["ok"]
    cluster.status = {"succeeded": 1}
    gpujobs.tick(reg)
    first, second = (pod(j)["containers"][0] for j in cluster.jobs)
    assert first["image"] == IMAGES["blender"] and first["args"][:3] == ["generate", "--asset", "bison"]
    assert second["args"][0] == "preview" and second["resources"]["limits"]["nvidia.com/gpu"] == 1


def test_vm_client_offers_both_commands():
    for command in ("render", "gpu-job"):
        out = subprocess.check_output(["sh", "-c", cloudinit.VM_CLIENT, "shipops", command, "--help"], text=True)
        assert f"shipops {command} cancel RUN" in out


@pytest.mark.parametrize("bad", [None, "extra", "changed", "unfinished"])
def test_fetch_checks_every_targets_manifest(tmp_path, bad):
    files = {}
    for part in ("film", "film-web"):
        data = part.encode()
        files[f"{part}/{part}.mp4"] = data
        files[f"{part}/manifest.json"] = json.dumps({
            "run_id": "r1", "source_revision": SHA, "target": part,
            "files": {f"{part}.mp4": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}}}).encode()
    if bad == "extra":
        files["film/more.bin"] = b"x"
    elif bad == "changed":
        files["film/film.mp4"] = b"filn"
    elif bad == "unfinished":
        del files["film-web/manifest.json"]
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for name, data in files.items():
            member = tarfile.TarInfo("./" + name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    archive.seek(0)
    if not bad:
        return render_client.unpack(archive, tmp_path, "r1", "gpu-job")
    with pytest.raises(render.RenderError):
        render_client.unpack(archive, tmp_path, "r1", "gpu-job")
