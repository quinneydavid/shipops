"""Jobs in the render namespace: Blender (`shipops render`) and the parts every GPU job uses (gpujobs.py).
Only the gate and the controller run kubectl, with their in-cluster identity."""
from __future__ import annotations

import json
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone

from . import github
from .render_client import RUN, RenderError, parse

def image_pattern(worker):
    return (r"^[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?/(?:[a-z0-9][a-z0-9._-]*/)*"
            + worker + r"-worker(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?@sha256:[a-f0-9]{64}$")
IMAGE_PATTERN = image_pattern("blender")
LABEL_PATTERN = (r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
                 r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")
APP = "app.kubernetes.io/name"


def worker_image(settings, worker="blender"):
    key = "render.image" if worker == "blender" else f"gpu_jobs.{worker}_image"
    image = settings.get(key)
    if not isinstance(image, str) or not re.fullmatch(image_pattern(worker), image):
        raise RenderError(f"configure {key} with the approved {worker}-worker digest")
    return image


def pod_spec(image, io=False, readonly=False):
    scratch = "tmp" if io else "scratch"
    container = {
        "name": "io" if io else "worker", "image": image,
        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]}},
        "resources": {"requests": {"cpu": "100m", "memory": "128Mi"} if io else {"cpu": "2", "memory": "4Gi"},
                      "limits": {"cpu": "1", "memory": "512Mi"} if io else {"cpu": "4", "memory": "8Gi"}},
        "volumeMounts": [{"name": scratch, "mountPath": "/" + scratch}],
    }
    spec = {
        "restartPolicy": "Never", "serviceAccountName": "render-worker",
        "automountServiceAccountToken": False, "enableServiceLinks": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000, "fsGroup": 1000,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [container],
        "volumes": [{"name": "store", "persistentVolumeClaim": {"claimName": "render-store"}},
                    {"name": scratch, "emptyDir": {"sizeLimit": "1Gi" if io else "20Gi"}}],
    }
    if io:
        spec["activeDeadlineSeconds"] = 1800
        container["command"] = ["sleep", "1800"]
        container["volumeMounts"].append({"name": "store", "mountPath": "/store", "readOnly": readonly})
    return spec


def output_path(run):
    return f"out/{run['rev']}/{run['asset']}/{run['id']}"


def job_name(run, step):
    return f"render-{step}-{run['id']}"


def on_gpu(spec):
    """One slot of the lab GPU, never on the node of the TV renderer."""
    spec.update(runtimeClassName="nvidia", priorityClassName="gpu-low")
    spec["containers"][0]["resources"]["limits"]["nvidia.com/gpu"] = 1
    spec["affinity"] = {"podAntiAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": [
        {"topologyKey": "kubernetes.io/hostname", "namespaces": ["shipops"],
         "labelSelector": {"matchLabels": {APP: "shipops-tv"}}}]}}


def job(run, step):
    preview = step == "preview"
    spec = pod_spec(run["image"])
    worker = spec["containers"][0]
    args = [step, "--asset", run["asset"]]
    if preview:
        args.extend(["--samples", str(run["samples"])])
        for key in ("turntable", "no_stills", "allow_cpu"):
            if run[key]:
                args.append("--" + key.replace("_", "-"))
        if run["frames"]:
            args.extend(["--frames", run["frames"]])
        if not run["allow_cpu"]:
            on_gpu(spec)
    worker["args"] = args
    worker["env"] = [{"name": "RW_" + k, "value": v} for k, v in (
        ("RUN_ID", run["id"]), ("SOURCE_REVISION", run["rev"]), ("SOURCE_TRUST", run["trust"]),
        ("ALLOW_CPU", "1" if run["allow_cpu"] else "0"))]
    worker["volumeMounts"].extend([
        {"name": "store", "mountPath": "/src", "subPath": "src/" + run["rev"], "readOnly": True},
        {"name": "store", "mountPath": "/out", "subPath": output_path(run)}])
    prefix = run["prefix"] + "/"
    labels = {APP: "blender-worker", prefix + "asset": run["asset"].rstrip("-_"),
              prefix + "step": step, prefix + "run": run["id"]}
    return {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": job_name(run, step), "namespace": "render", "labels": labels,
                     "annotations": {prefix + "revision": run["rev"]}},
        "spec": {"backoffLimit": 1, "activeDeadlineSeconds": run["timeout"], "ttlSecondsAfterFinished": 86400,
                 "podFailurePolicy": {"rules": [
                     {"action": "FailJob", "onExitCodes": {"containerName": "worker", "operator": "In", "values": [3]}},
                     {"action": "Ignore", "onPodConditions": [{"type": "DisruptionTarget"}]}]},
                 "template": {"metadata": {"labels": labels}, "spec": spec}},
    }


def reason(stderr: str) -> str:
    """Pure: the API server's own reason, one line, short: the last non-empty stderr line without URLs or tokens."""
    lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    if not lines:
        return "no reason given"
    line = re.sub(r"https?://\S+", "<url>", lines[-1])
    line = re.sub(r"(?i)(bearer|token)[=: ]+\S+", r"\1 <hidden>", line)
    return line[:240]


def kubectl(*args, data=None, stdin=None, stdout=None, timeout=60, optional=False):
    try:
        result = subprocess.run(["kubectl", "-n", "render", *args], input=data, stdin=stdin,
                                stdout=stdout if stdout is not None else subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RenderError(f"kubectl {args[0]} unavailable or timed out") from exc
    if result.returncode:
        error = result.stderr.decode(errors="replace")
        if optional and "AlreadyExists" in error:
            return None
        if "render-pods" in error or "render-jobs" in error:
            raise RenderError("render admission denied by render-pods/render-jobs. Check the worker pin and pod limits.")
        if "Forbidden" in error or "forbidden" in error:
            raise RenderError("render permission denied (403). Check that the ShipOps render Role is reconciled.")
        if "NotFound" in error:
            raise RenderError("render job missing or expired. Logs expire after 24 hours, artifacts may still be fetched.")
        raise RenderError(f"kubectl {args[0]} failed in render: {reason(error)}")
    return result.stdout


@contextmanager
def io_pod(image, readonly=False):
    name = "render-io-" + secrets.token_hex(6)
    pod = {"apiVersion": "v1", "kind": "Pod",
           "metadata": {"namespace": "render", "name": name, "labels": {APP: "render-io"}},
           "spec": pod_spec(image, io=True, readonly=readonly)}
    kubectl("create", "-f", "-", data=json.dumps(pod).encode())
    try:
        kubectl("wait", "--for=condition=Ready", "pod/" + name, "--timeout=180s", timeout=200)
        yield name
    finally:
        kubectl("delete", "pod", name, "--ignore-not-found", "--wait=false")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(repo, rev, token, out):
    """Follow the GitHub archive redirect without forwarding the installation token."""
    req = urllib.request.Request(f"{github.API}/repos/{repo}/tarball/{rev}",
                                 headers={"Authorization": "Bearer " + token, "User-Agent": "shipops"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60):
            raise RenderError("expected GitHub archive redirect")
    except urllib.error.HTTPError as exc:
        url = exc.headers.get("Location", "")
        parsed = urllib.parse.urlsplit(url)
        if exc.code not in (301, 302, 307, 308) or parsed.scheme != "https" or parsed.hostname != "codeload.github.com":
            raise RenderError("GitHub did not return a source archive") from exc
    with urllib.request.urlopen(url, timeout=120) as response:
        shutil.copyfileobj(response, out)
    out.seek(0)


def source(gh, a, allow_unmerged):
    owner, repo = a.repo.split("/")
    if gh.org != owner:
        gh = gh.for_owner(owner)
    token = gh.token(repositories=[repo], permissions={"contents": "read"})["token"]
    base = "/repos/" + a.repo
    branch = gh._call("GET", base, token)["default_branch"]
    comparison = gh._call("GET", base + "/compare/" + urllib.parse.quote(branch, safe="") + "..." + a.rev, token)
    if comparison.get("status") in ("identical", "behind"):
        return "merged:" + branch, token
    if a.allow_unmerged and allow_unmerged and comparison.get("status") in ("ahead", "diverged"):
        return "unmerged", token
    raise RenderError("revision is not on the default branch")


def stage(run, token):
    stage_source(run, token, [f"tools/blender/{run['asset']}.py"], [output_path(run)])


def stage_source(run, token, need, folders):
    """Put the repository at the run's commit on the store once, read-only, and make the run's output folders."""
    sha, subdir = run["rev"], run["subdir"]
    root = "/store/src/" + sha
    with io_pod(run["image"]) as pod:
        def shell(script, **kw):
            return kubectl("exec", "-i", pod, "--", "sh", "-ec", script, timeout=600, **kw)

        def present(root):
            return "".join(f"test -f {shlex.quote(root + '/' + f)} || {{ echo 'missing in this commit: '{shlex.quote(f)} >&2; exit 1; }}; "
                           for f in need)

        meta = {"repo": run["repo"], "subdir": subdir, "trust": run["trust"]}
        existing = shell(f'if test -d {root}; then cat {root}.json; fi')
        if existing:
            cached = json.loads(existing)
            if any(cached.get(k) != v for k, v in meta.items()):
                raise RenderError("staged revision has a different repository, subdirectory or trust level")
        else:
            strip = 1 + len(subdir.split("/")) if subdir else 1
            member = f" --wildcards '*/{subdir}/'" if subdir else ""
            temp = f"/store/src/.{sha}.{run['id']}.tmp"
            with tempfile.TemporaryFile() as archive:
                download(run["repo"], sha, token, archive)
                shell(f"mkdir -p /store/src; mkdir {temp}; "
                      f"tar -xz --no-same-owner -C {temp} --strip-components={strip}{member}; "
                      f"{present(temp)}chmod -R a-w {temp}; "
                      f"mv -T {temp} {root}", stdin=archive)
            meta["staged"] = datetime.now(timezone.utc).isoformat()
            shell(f"cat > {root}.json", data=json.dumps(meta).encode())
        shell(present(root) + "mkdir -p " + " ".join("/store/" + f for f in folders))


def job_status(run, step):
    name = job_name(run, step)
    result = json.loads(kubectl("get", "job", name, "-o", "json"))
    st = result.get("status", {})
    failed = next((c for c in st.get("conditions", []) if c["type"] == "Failed" and c["status"] == "True"), None)
    if failed:
        reason = failed.get("reason", "failed")
        try:
            log = kubectl("logs", "job/" + name, "--tail=40").decode(errors="replace")
        except RenderError:
            log = ""
        for marker, message in (("no working GPU", "no working GPU backend (exit 3)"),
                                ("out of memory", "out of memory"), ("generator failed", "generator failed"),
                                ("glb not in", "GLB missing from run")):
            if marker.lower() in log.lower():
                reason = message
                break
        else:                                                # the worker's own last word, e.g. "mw: ERROR build command failed"
            said = re.findall(r"^[a-z]{2}: ERROR (.+)$", log, re.M)
            if said:
                reason = said[-1][:300]
        return "failed", reason
    if st.get("succeeded"):
        return "done", "complete"
    if st.get("active"):
        try:                                                 # the worker's progress, e.g. "frame 120/1800, 9.1 per second"
            last = kubectl("logs", "job/" + name, "--tail=1").decode(errors="replace").strip()
        except RenderError:                                  # the pod is still being created
            last = ""
        return "running", re.sub(r"^[a-z]{2}: ", "", last)[:160] if re.match(r"[a-z]{2}: (frame|\d+/)", last) else "active"
    events = json.loads(kubectl("get", "events", "--field-selector", "involvedObject.name=" + name, "-o", "json"))
    for event in reversed(events.get("items", [])):
        msg = event.get("message", "")
        if "exceeded quota" in msg and "nvidia.com/gpu" in msg:
            return "queued", "waiting for GPU quota"
        if "render-pods" in msg:
            return "failed", "worker pod denied by render-pods"
    return "queued", "pending"


def save(reg, project, run, state, message):
    with reg.db:
        reg.db.execute("INSERT INTO render_runs(id, project, spec, state, message) VALUES(?,?,?,?,?) "
                       "ON CONFLICT(id) DO UPDATE SET state=excluded.state, message=excluded.message",
                       (run["id"], project, json.dumps(run), state, message))


def response(run, state, message):
    return {"ok": True, "run": run["id"], "state": state, "text": f"{run['id']} · {run.get('target') or run['asset']} · {message}"}


def check_repo(repo):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or repo.split("/")[-1] in (".", ".."):
        raise RenderError("this project has no usable registered repository")


def label_prefix(settings):
    prefix = settings.get("render.label_prefix") or "render.shipops"
    if not isinstance(prefix, str) or not re.fullmatch(LABEL_PATTERN, prefix):
        raise RenderError("render.label_prefix must be a DNS subdomain")
    return prefix


def new_id(project):
    # Keep the run within the VM client's 41-character limit and the Job name within 63.
    tag = re.sub("[^a-z0-9-]", "-", project.lower())[:19].strip("-") or "project"
    return f"{tag}-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(6)}"


def handle(project, repo, args, settings, reg, gh_factory, stream=None):
    """The blender kind with its own arguments; runs are followed by the same code as every GPU job (gpujobs.py)."""
    from . import gpujobs
    if args and args[0] in gpujobs.VERBS:
        return gpujobs.follow(project, args, settings, reg, stream)
    a = parse(args)
    if a.repo != repo:
        raise RenderError("render requires this project's registered repository")
    check_repo(repo)
    image, prefix = worker_image(settings), label_prefix(settings)
    allowed = settings.get("render.unmerged_projects")
    trust, token = source(gh_factory(), a, isinstance(allowed, list) and project in allowed)
    run = dict(vars(a), id=new_id(project), image=image, trust=trust, prefix=prefix)
    stage(run, token)
    gpujobs.start(run, "generate")
    save(reg, project, run, "generate", "generate submitted")
    reg.audit("gate", "render-submit", project, run=run["id"], rev=a.rev, asset=a.asset, trust=trust)
    return response(run, "generate", "generate submitted")
