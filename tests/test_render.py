import hashlib
import io
import json
import re
import subprocess
import tarfile
from argparse import Namespace

import pytest

from shipops import cloudinit, config, gate, registry, render, render_client

SHA = "a" * 40
REPO = "example-org/shop"
CMD = f"render --repo {REPO} --rev {SHA} --asset bison --preview --turntable --frames 1-12"
IMAGE = "registry.example/tools/blender-worker:4.5@sha256:" + "b" * 64
SETTINGS = config.Settings(raw={"git": {"org": "example-org"}, "render": {"image": IMAGE}})


class Source:
    org = "example-org"
    status = "behind"

    def token(self, repositories, permissions):
        assert repositories == ["shop"] and permissions == {"contents": "read"}
        return {"token": "fixture-only"}

    def _call(self, method, path, token):
        assert method == "GET" and token == "fixture-only"
        if path.endswith("shop"):
            return {"default_branch": "main"}
        assert path == f"/repos/{REPO}/compare/main...{SHA}"
        return {"status": self.status}


@pytest.fixture
def reg(tmp_path):
    db = registry.Registry(tmp_path / "db")
    db.create("shop", repo=REPO)
    db.create("other", repo="example-org/other")
    return db


def test_vm_client_help():
    assert "render fetch" in subprocess.check_output(["sh", "-c", cloudinit.VM_CLIENT, "shipops", "render", "--help"], text=True)


@pytest.mark.parametrize("bad", [CMD.replace(SHA, "main"), CMD.replace(REPO, "example-org/other"),
                                 CMD.replace("bison", "../bad"), CMD + " --subdir ../bad", CMD + " --timeout 21601",
                                 CMD + " --image bad", CMD + " --frames 12-1", "render fetch ../run", CMD + " --timeout 0"])
def test_refuse_bad_input_before_github(reg, bad):
    assert not gate.handle("shop", bad, SETTINGS, reg, gh=object())["ok"]


def test_unmerged_rejected(reg):
    gh = Source()
    gh.status = "ahead"
    assert "default branch" in gate.handle("shop", CMD + " --allow-unmerged", SETTINGS, reg, gh=gh)["error"]
    assert render.source(gh, render_client.parse((CMD + " --allow-unmerged").split()[1:]), True)[0] == "unmerged"


def test_render_round_trip(reg, monkeypatch):
    calls, specs = [], []
    status = {"active": 1}

    def kube(*args, **kw):
        calls.append(args)
        if args[0] == "create":
            specs.append(json.loads(kw["data"]))
        if args[:2] == ("get", "job"):
            return json.dumps({"status": status}).encode()
        if args[:2] == ("get", "events"):
            return b'{"items":[{"message":"exceeded quota: requests.nvidia.com/gpu"}]}'
        if kw.get("stdout"):
            kw["stdout"].write(b"archive")
        return b""

    monkeypatch.setattr(render, "kubectl", kube)
    monkeypatch.setattr(render, "download", lambda repo, rev, token, out: out.write(b"archive"))
    def call(cmd):
        return gate.handle("shop", cmd, SETTINGS, reg, gh=Source())

    result = call(CMD)
    assert result["ok"] and result["state"] == "generate"
    run = result["run"]
    assert re.fullmatch(r"shop-[0-9]{8}-[0-9a-f]{12}", run) and render_client.RUN.fullmatch(run)
    assert specs[1]["metadata"]["name"] == f"render-generate-{run}"
    assert "fixture-only" not in str(specs) + str(calls) + str(reg.audit_log())
    assert specs[0]["spec"]["containers"][0]["command"] == ["sleep", "1800"]
    assert not specs[0]["spec"]["containers"][0]["volumeMounts"][-1]["readOnly"]
    generate = specs[1]["spec"]["template"]["spec"]
    assert "nvidia.com/gpu" not in str(generate) and "runtimeClassName" not in generate
    assert generate["containers"][0]["args"] == ["generate", "--asset", "bison"]
    assert not gate.handle("other", "render status " + run, SETTINGS, reg)["ok"]
    assert not gate.handle("other", "render fetch " + run, SETTINGS, reg, render_stream=io.BytesIO())["ok"]
    check = "render status " + run
    assert call(check)["state"] == "running"
    status = {"succeeded": 1}
    assert call(check)["state"] == "preview"
    assert len(specs) == 3
    assert specs[-1]["metadata"]["name"] == f"render-preview-{run}"
    job = specs[-1]["spec"]
    preview = job["template"]["spec"]
    assert preview["runtimeClassName"] == "nvidia" and preview["priorityClassName"] == "gpu-low"
    assert "shipops-tv" in str(preview["affinity"])
    assert preview["containers"][0]["resources"]["limits"]["nvidia.com/gpu"] == 1
    assert "--frames" in preview["containers"][0]["args"]
    assert job["ttlSecondsAfterFinished"] == 86400 and job["activeDeadlineSeconds"] == 3600
    assert job["podFailurePolicy"]["rules"][0]["onExitCodes"]["values"] == [3]
    for pod in (generate, preview, specs[0]["spec"]):
        assert pod["serviceAccountName"] == "render-worker" and pod["automountServiceAccountToken"] is False
        assert pod["securityContext"]["runAsUser"] == 1000
        assert pod["containers"][0]["securityContext"]["capabilities"]["drop"] == ["ALL"]
    for pod in (generate, preview):
        mounts = {m["mountPath"]: m for m in pod["containers"][0]["volumeMounts"]}
        assert mounts["/src"]["readOnly"] and mounts["/src"]["subPath"] == "src/" + SHA
        assert mounts["/out"]["subPath"] == f"out/{SHA}/bison/{run}"
    status = {}
    assert "GPU quota" in call(check)["text"]
    status = {"succeeded": 1}
    assert call(check)["state"] == "done"
    stream = io.BytesIO()
    assert gate.handle("shop", "render fetch " + run, SETTINGS, reg, render_stream=stream)["ok"]
    assert stream.getvalue() == b"archive"
    assert specs[-1]["spec"]["containers"][0]["volumeMounts"][-1]["readOnly"]
    assert len([c for c in calls if c[0] == "delete"]) == 2


def test_io_cleanup_on_timeout(monkeypatch):
    calls = []
    def kube(*args, **kw):
        calls.append(args[0])
        if args[0] == "wait":
            raise render.RenderError("timeout")
    monkeypatch.setattr(render, "kubectl", kube)
    with pytest.raises(render.RenderError, match="timeout"):
        with render.io_pod("image"):
            pytest.fail("unready")
    assert calls == ["create", "wait", "delete"]


def test_failure_no_gpu(monkeypatch):
    def kube(*args):
        if args[0] == "logs":
            return b"rw: ERROR no working GPU backend"
        return b'{"status":{"conditions":[{"type":"Failed","status":"True","reason":"PodFailurePolicy"}]}}'
    monkeypatch.setattr(render, "kubectl", kube)
    assert render.job_status({"id": "demo"}, "preview") == ("failed", "no working GPU backend (exit 3)")


@pytest.mark.parametrize("name", ["bison.glb", "../escape", "corrupt.glb", "link"])
def test_archive(tmp_path, name):
    data = b"model"
    fields = {"asset": "bison", "run_id": "r1", "source_revision": SHA,
              "files": {"bison.glb": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}}}
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for path, body in ((name, data), ("manifest.json", json.dumps(fields).encode())):
            member = tarfile.TarInfo(path)
            if path == "link":
                member.type = tarfile.SYMTYPE
                member.linkname = "../escape"
            member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
    archive.seek(0)
    if name == "bison.glb":
        render_client.unpack(archive, tmp_path, "r1")
        assert (tmp_path / name).read_bytes() == data
    else:
        with pytest.raises(render.RenderError):
            render_client.unpack(archive, tmp_path, "r1")


def test_render_settings_round_trip(tmp_path, reg, monkeypatch):
    from shipops import cli, settings_edit

    main = tmp_path / "shipops.yaml"
    main.write_text("pipeline:\n  registry_url: https://registry.example\n")

    def load():
        return config.load(str(main))

    def change(key, value):
        args = Namespace(action="set", key="render." + key, value=value, clear=value is None, yes=True)
        return cli.cmd_settings(args, load(), reg)

    with pytest.raises(render.RenderError, match="configure render.image"):
        render.worker_image(load())
    assert change("image", IMAGE) == 0
    assert change("label_prefix", "render.example") == 0
    assert change("unmerged_projects", "[shop]") == 0
    assert change("image", IMAGE[:-1]) == 2
    form = settings_edit.section_view("render", load().raw)
    assert {f["path"]: f["value"] for f in form["fields"]} == {
        "render.image": IMAGE, "render.label_prefix": "render.example", "render.unmerged_projects": ["shop"]}

    # Use the reloaded settings to submit an explicitly permitted unmerged build.
    source = Source()
    source.status = "ahead"
    jobs = []
    monkeypatch.setattr(render, "stage", lambda run, token: None)
    monkeypatch.setattr(render, "kubectl", lambda *args, **kw: jobs.append(json.loads(kw["data"])))
    result = gate.handle("shop", CMD + " --allow-unmerged", load(), reg, gh=source)
    assert result["ok"]
    assert jobs[0]["metadata"]["labels"]["render.example/run"] == result["run"]
    assert jobs[0]["spec"]["template"]["spec"]["containers"][0]["image"] == IMAGE
    assert change("unmerged_projects", None) == 0
    assert not gate.handle("shop", CMD + " --allow-unmerged", load(), reg, gh=source)["ok"]
    assert len(jobs) == 1
    assert change("image", None) == 0
    with pytest.raises(render.RenderError, match="configure render.image"):
        render.worker_image(load())


@pytest.mark.parametrize("public", [True, False])
def test_render_guide_shipped_by_sync_context(public):
    from shipops import context

    files = context.files_for({"name": "shop", "repo": REPO}, SETTINGS, public)
    guide = next(text for path, _, text, _ in files if path == "~/.claude/CLAUDE.md")
    section = guide.split("## Rendering", 1)[1].split("## ", 1)[0]
    for term in ("shipops render --repo", "own repository", "full commit SHA", "default branch",
                 "one GPU", "queued", "shipops render status", "shipops render fetch"):
        assert term in section


@pytest.mark.parametrize("key,value", [
    ("image", IMAGE[:-1]), ("image", IMAGE.split("@")[0]), ("image", IMAGE.replace("blender-worker", "other")),
    ("label_prefix", "a..b"), ("label_prefix", "a/b"), ("unmerged_projects", "[shop/other]"),
])
def test_render_settings_invalid(key, value):
    from shipops import settings_edit as edit
    with pytest.raises(edit.EditError):
        edit.set_value("render." + key, value, {})


def test_kubectl_failure_says_why_without_urls_or_tokens():
    from shipops import render
    err = ("Warning: something\nError from server (BadRequest): pods \"x\" is invalid: spec.containers[0].image: "
           "Required value; see https://k8s.example/x token=abc123")
    r = render.reason(err)
    assert r.startswith("Error from server (BadRequest)") and "<url>" in r and "abc123" not in r
    assert render.reason("") == "no reason given" and len(render.reason("y" * 999)) == 240


def test_the_vm_gate_restores_the_in_cluster_api_address(monkeypatch):
    import inspect
    from shipops import gate
    src = inspect.getsource(gate.main)
    assert "incluster_env(" in src.split("SSH_ORIGINAL_COMMAND", 1)[0]     # before any command runs
    assert gate.incluster_env({}, True) == {"KUBERNETES_SERVICE_HOST": "kubernetes.default.svc", "KUBERNETES_SERVICE_PORT": "443"}
