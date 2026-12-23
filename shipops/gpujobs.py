"""GPU jobs for every project: one queue on the lab GPU, several kinds of work (shipops/guides/gpu-jobs.md).

project.yaml declares targets under `gpu_jobs:`; `shipops gpu-job <target> --rev <sha>` runs one. A run is a list of
steps, each one Kubernetes Job in the render namespace, started when the step before it succeeded (by a status poll or
the controller tick). `from: <target>` puts another target's steps in front and gives this one its files, so kinds chain
in one run. All GPU steps share the namespace's GPU quota with `shipops render`, which runs on the same engine.

  blender    the project's Blender asset (the same worker as `shipops render`)
  capture    the project's own web page to video, frame by frame
  encode     ffmpeg on NVENC: stitch, scale, sound, loudness, thumbnails, contact sheet
  generate   pictures or short videos from a model in the lab store that needs.models declares
  container  the project's own released image with a command
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import urllib.parse
from argparse import Namespace
from datetime import datetime, timezone

import yaml

from . import release, render
from .render_client import ASSET, RUN, SHA, RenderError, parse_job

KINDS = ("blender", "capture", "encode", "generate", "container")
VERBS = ("status", "fetch", "log", "cancel")                 # never target names
ENDED = ("done", "failed", "cancelled")
MAX_MINUTES, BUILD_MINUTES, QUEUE_HOURS = 360, 60, 24
MAX_FRAMES = 60 * 60 * 30                                    # 30 minutes at 60 fps
DIGEST_IMAGE = re.compile(r"[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?/[a-z0-9._/-]+(?::[A-Za-z0-9_.-]+)?@sha256:[a-f0-9]{64}")


# --- project.yaml: what each kind may say --------------------------------------------------------------------------
def _text(n=2000):
    return lambda v: isinstance(v, str) and 0 < len(v) <= n and "\0" not in v


def _path(v):
    return (isinstance(v, str) and re.fullmatch(r"[^\0\\]{1,300}", v) is not None
            and not v.startswith("/") and ".." not in v.split("/"))


def _whole(low, high):
    return lambda v: type(v) is int and low <= v <= high


def _number(low, high):
    return lambda v: type(v) in (int, float) and low <= v <= high


def _bool(v):
    return type(v) is bool


def _list(check, most):
    return lambda v: isinstance(v, list) and 0 < len(v) <= most and all(check(x) for x in v)


def _size(v):
    return (isinstance(v, list) and len(v) == 2 and all(type(x) is int and 256 <= x <= 3840 and x % 2 == 0 for x in v)
            and v[0] * v[1] <= 3840 * 2160)


def _page(v):
    return isinstance(v, str) and len(v) <= 500 and not re.match(r"[a-z][a-z0-9+.-]*:|//|\\", v, re.I) and v.isprintable()


def _env(v):
    return (isinstance(v, dict) and len(v) <= 40
            and all(re.fullmatch(r"[A-Z][A-Z0-9_]{0,60}", str(k)) and not str(k).startswith("GPU_JOB_")
                    and type(x) in (str, int, float) and len(str(x)) <= 1000 for k, x in v.items()))


def _command(v):
    return _text()(v) or _list(_text(), 60)(v)


# kind -> setting -> (check, required, may be changed with --set). Whatever can run a command or pick code, a model or an
# image is never changeable: it comes from the reviewed commit.
SETTINGS = {
    "blender": {"asset": (lambda v: isinstance(v, str) and ASSET.fullmatch(v), True, False),
                "samples": (_whole(1, 4096), False, True), "turntable": (_bool, False, True),
                "frames": (lambda v: isinstance(v, str) and re.fullmatch(r"[0-9]{1,3}-[0-9]{1,3}", v), False, True),
                "no_stills": (_bool, False, True)},
    "capture": {"build": (_text(), False, False), "serve": (_path, True, False), "page": (_page, True, True),
                "fps": (_whole(1, 60), True, True), "size": (_size, True, True), "audio": (_text(), False, False),
                "duration_s": (_number(0.1, 7200), True, True)},
    "encode": {"inputs": (_list(_path, 200), False, False), "video": (_bool, False, True),
               "codec": (lambda v: v in ("h264", "hevc"), False, True), "size": (_size, False, True),
               "fps": (_whole(1, 60), False, True), "quality": (_whole(1, 51), False, True),
               "seconds_each": (_number(0.1, 600), False, True), "audio": (_path, False, False),
               "loudness": (_number(-40, -5), False, True), "thumbnails": (_list(_number(0, 7200), 50), False, True),
               "contact_sheet": (lambda v: _list(_whole(1, 12), 2)(v) and len(v) == 2, False, True)},
    "generate": {"model": (lambda v: isinstance(v, str) and re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*", v), True, False),
                 "prompts": (_list(_text(), 500), False, False), "prompts_file": (_path, False, False),
                 "count": (_whole(1, 100), False, True), "seed": (_whole(0, 2**31), False, True),
                 "steps": (_whole(1, 150), False, True), "guidance": (_number(0, 30), False, True),
                 "size": (_size, False, True), "frames": (_whole(1, 200), False, True), "fps": (_whole(1, 60), False, True)},
    "container": {"image": (lambda v: isinstance(v, str) and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", v), True, False),
                  "version": (lambda v: isinstance(v, str) and re.fullmatch(r"\d+\.\d+\.\d+", v), False, False),
                  "command": (_command, True, False), "env": (_env, False, False)},
}
COMMON = {"name": (lambda v: isinstance(v, str) and ASSET.fullmatch(v) and v not in VERBS, True, False),
          "kind": (lambda v: v in KINDS, True, False),
          "from": (lambda v: isinstance(v, str) and ASSET.fullmatch(v), False, False),
          "outputs": (_list(_path, 50), False, False), "max_minutes": (_whole(1, MAX_MINUTES), False, False)}


def check(entry) -> tuple[dict, list[str]]:
    """Pure: one gpu_jobs entry -> (target, problems)."""
    if not isinstance(entry, dict) or not isinstance(entry.get("kind"), str) or entry["kind"] not in KINDS:
        return {}, [f"gpu_jobs: each entry needs a name and a kind ({', '.join(KINDS)})"]
    kind, label = entry["kind"], f"gpu_jobs {entry.get('name')}"
    known = {**COMMON, **SETTINGS[kind]}
    bad = [f"{label}: unknown setting {k}" for k in entry if k not in known]
    for k, (ok, required, _) in known.items():
        if k not in entry:
            bad += [f"{label}: {k} is required"] if required else []
        elif not ok(entry[k]):
            bad.append(f"{label}: {k} is not valid")
    if bad:
        return {}, bad
    if kind == "blender" and ("from" in entry or "outputs" in entry):
        bad.append(f"{label}: the blender kind has fixed files (no from, no outputs)")
    if kind in ("capture", "generate") and "from" in entry:
        bad.append(f"{label}: {kind} starts a chain, it cannot take another target's files")
    if kind == "blender" and "frames" in entry:
        first, last = (int(x) for x in entry["frames"].split("-"))
        if not 1 <= first <= last <= 120:
            bad.append(f"{label}: frames must be A-B within 1-120")
    if kind == "blender" and ("frames" in entry or entry.get("no_stills")) and not entry.get("turntable"):
        bad.append(f"{label}: frames and no_stills need turntable")
    if kind == "capture" and entry["fps"] * entry["duration_s"] > MAX_FRAMES:
        bad.append(f"{label}: at most {MAX_FRAMES} frames")
    if kind == "encode":
        if not ("from" in entry or "inputs" in entry):
            bad.append(f"{label}: encode needs from or inputs")
        if entry.get("video") is False and not ("thumbnails" in entry or "contact_sheet" in entry):
            bad.append(f"{label}: without video it needs thumbnails or contact_sheet")
    if kind == "generate" and ("prompts" in entry) == ("prompts_file" in entry):
        bad.append(f"{label}: generate needs prompts or prompts_file")
    return dict(entry), bad


def override(target: dict, sets: list[str]) -> dict:
    """Pure: --set key=value on the target the user named; only settings that cannot change what code runs."""
    out = dict(target)
    for item in sets:
        key, _, text = item.partition("=")
        if out["kind"] == "container" and key in (out.get("env") or {}):
            out["env"] = {**out["env"], key: text}
            continue
        rule = SETTINGS[out["kind"]].get(key)
        if not rule or not rule[2]:
            can = [k for k, r in SETTINGS[out["kind"]].items() if r[2]] or sorted(out.get("env") or {})
            raise RenderError(f"--set {key}: not changeable for {out['kind']} (possible: {', '.join(can) or 'nothing'})")
        if key == "size" and re.fullmatch(r"\d+x\d+", text):
            out[key] = [int(x) for x in text.split("x")]
        else:
            out[key] = text if key in ("page", "frames") and out["kind"] in ("capture", "blender") else yaml.safe_load(text)
    out, bad = check(out)
    if bad:
        raise RenderError("; ".join(bad))
    return out


def chain(project_yaml: str | None, name: str, sets: list[str] = ()) -> list[dict]:
    """Pure: the targets of a run, first to last, from project.yaml at the run's commit."""
    try:
        raw = yaml.safe_load(project_yaml or "") or {}
    except yaml.YAMLError as exc:
        raise RenderError("project.yaml is not valid YAML") from exc
    entries = raw.get("gpu_jobs") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise RenderError("project.yaml has no gpu_jobs: at this commit")
    targets, problems = {}, []
    for e in entries:
        t, bad = check(e)
        problems += bad
        if not bad and t["name"] in targets:
            problems.append(f"gpu_jobs {t['name']}: listed twice")
        elif not bad:
            targets[t["name"]] = t
    if problems:
        raise RenderError("; ".join(problems[:10]))
    if name not in targets:
        raise RenderError(f"no gpu_jobs target '{name}' at this commit (targets: {', '.join(targets) or 'none'})")
    out, at = [override(targets[name], list(sets))], targets[name].get("from")
    while at:
        if at not in targets:
            raise RenderError(f"gpu_jobs {out[0]['name']}: from names '{at}', which is not a target")
        if any(t["name"] == at for t in out):
            raise RenderError(f"gpu_jobs {at}: from goes in a circle")
        out.insert(0, targets[at])
        at = targets[at].get("from")
    if len(out) > 5:
        raise RenderError("a run chains at most 5 targets")
    for t in out:
        if t["kind"] == "generate":
            t.update(declared_model(raw, t["model"]))
        if t["kind"] == "container":
            try:
                mine = [i.name for i in release.parse_spec(project_yaml).images]
            except release.ReleaseError as exc:
                raise RenderError(str(exc)) from exc
            if t["image"] not in mine:
                raise RenderError(f"gpu_jobs {t['name']}: image {t['image']} is not in this project's release.images")
    return out


def declared_model(raw: dict, model: str) -> dict:
    """Pure: {revision, licence} the project declared for a model. The worker holds the store's copy to them."""
    needs = raw.get("needs")
    models = (needs.get("models") if isinstance(needs, dict) else None) or []
    entry = next((m for m in models if isinstance(m, dict) and m.get("name") == model), None)
    if not entry:
        raise RenderError(f"model {model} is not in needs.models")
    revision, licence = str(entry.get("revision", "")), entry.get("licence") or entry.get("license")
    if not SHA.fullmatch(revision) or not isinstance(licence, str) or len(licence) > 100:
        raise RenderError(f"model {model}: needs.models must name its revision (full commit SHA) and licence")
    return {"revision": revision, "licence": licence}


def released_image(project: dict, t: dict, rev: str) -> str:
    """Pure: the project's own image by digest, from ShipOps' release records: the version the target names, else the
    release of this commit, else the newest one built."""
    x = project.get("extra") or {}
    found = []
    for r in [x.get("release") or {}, *(x.get("release_history") or [])]:
        for b in r.get("built") or []:
            if b.get("name") == t["image"] and b.get("digest"):
                found.append((r, f"{b['image']}@{b['digest']}"))
    if t.get("version"):
        found = [f for f in found if f[0].get("version") == t["version"]]
    found.sort(key=lambda f: (f[0].get("sha") == rev, f[0].get("t_built") or 0), reverse=True)
    if not found:
        raise RenderError(f"gpu_jobs {t['name']}: no released build of {t['image']}"
                          + (f" {t['version']}" if t.get("version") else "") + "; release it first")
    if not DIGEST_IMAGE.fullmatch(found[0][1]):
        raise RenderError(f"gpu_jobs {t['name']}: the release record of {t['image']} has no usable digest")
    return found[0][1]


# --- steps and their Jobs ------------------------------------------------------------------------------------------
def plan(targets: list[dict], preview: bool) -> list[dict]:
    """Pure: the run's steps in order. worker: which image; gpu: takes the slot."""
    out = []

    def add(t, cmd, worker, gpu, minutes=None):
        out.append({"name": f"{len(out) + 1}-{cmd}", "target": t["name"], "cmd": cmd, "worker": worker, "gpu": gpu,
                    "minutes": minutes or t.get("max_minutes", 60)})
    for t in targets:
        kind = t["kind"]
        if kind == "blender":
            add(t, "generate", "blender", False)
            if preview:
                add(t, "preview", "blender", True)
        elif kind == "capture":
            add(t, "build", "media", False, BUILD_MINUTES)
            add(t, "record", "media", True)
        elif kind == "encode":
            add(t, "encode", "media", True)
        else:
            add(t, "generate" if kind == "generate" else "run", "generate" if kind == "generate" else t["name"], True)
            add(t, "seal", "media", False, 30)
    return out


def folder(run: dict, target: str | None = None) -> str:
    return render.output_path({"rev": run["rev"], "asset": run["target"], "id": run["id"]}) + (f"/{target}" if target else "")


def literal(v) -> str:
    """Kubernetes expands $(NAME) in env values and commands; a project's text must arrive as written."""
    return str(v).replace("$", "$$")


def manifest(run: dict, step: dict) -> dict:
    """Pure: the Job of one step."""
    t = next(x for x in run["targets"] if x["name"] == step["target"])
    image, seconds = run["images"][step["worker"]], step["minutes"] * 60
    if step["worker"] == "blender":
        r = {"samples": 64, "turntable": False, "no_stills": False, "frames": None, **t, "allow_cpu": False, "image": image,
             "timeout": seconds, **{k: run[k] for k in ("id", "rev", "trust", "prefix")}}
        job = render.job(r, step["cmd"])
        worker = job["spec"]["template"]["spec"]["containers"][0]
        for m in worker["volumeMounts"]:
            if m["mountPath"] == "/src" and run["project_dir"]:
                m["subPath"] += "/" + run["project_dir"]
            if m["mountPath"] == "/out":
                m["subPath"] = folder(run, t["name"])
    else:
        job = _job(run, t, step, image)
    spec = job["spec"]["template"]["spec"]
    job["metadata"]["name"] = render.job_name(run, step["name"])
    # The pod's limit counts work only; the Job's also covers the time it waits for the GPU.
    spec["activeDeadlineSeconds"] = seconds
    job["spec"]["activeDeadlineSeconds"] = QUEUE_HOURS * 3600
    return job


def _job(run: dict, t: dict, step: dict, image: str) -> dict:
    spec = render.pod_spec(image)
    worker, own = spec["containers"][0], t["kind"] == "container" and step["cmd"] == "run"
    spec["volumes"].append({"name": "tmp", "emptyDir": {"sizeLimit": "5Gi"}})
    mounts = [{"name": "tmp", "mountPath": "/tmp"},
              {"name": "store", "mountPath": "/src", "subPath": "src/" + run["rev"], "readOnly": True},
              {"name": "store", "mountPath": "/out", "subPath": folder(run, t["name"])}]
    if t.get("from"):
        mounts.append({"name": "store", "mountPath": "/in", "subPath": folder(run, t["from"]), "readOnly": True})
    if step["gpu"]:
        render.on_gpu(spec)
        spec["volumes"].append({"name": "shm", "emptyDir": {"medium": "Memory", "sizeLimit": "1Gi"}})
        mounts.append({"name": "shm", "mountPath": "/dev/shm"})
    if step["worker"] == "generate":
        spec["volumes"].append({"name": "models", "persistentVolumeClaim": {"claimName": "aimodels", "readOnly": True}})
        mounts.append({"name": "models", "mountPath": "/models", "readOnly": True})
    worker["volumeMounts"].extend(mounts)
    if own:
        command = t["command"]
        worker["command"] = ["sh", "-ec", literal(command)] if isinstance(command, str) else [literal(c) for c in command]
        env = {"HOME": "/scratch", **(t.get("env") or {}), "GPU_JOB_PREVIEW": int(run["preview"]), "GPU_JOB_RUN": run["id"],
               "GPU_JOB_REVISION": run["rev"], "GPU_JOB_SOURCE": "/src" + (f"/{run['project_dir']}" if run["project_dir"] else "")}
        name = "gpu-job-container"
    else:
        if step["worker"] != "generate":
            worker["args"] = [step["cmd"]]
        told = {k: v for k, v in t.items() if k != "env"}
        if t["kind"] == "container":
            told["image"] = run["images"][t["name"]]
        env = {"GJ_SPEC": json.dumps({**told, "preview": run["preview"], "subdir": run["project_dir"]}), "GJ_RUN_ID": run["id"],
               "GJ_SOURCE_REVISION": run["rev"], "GJ_SOURCE_TRUST": run["trust"]}
        name = "gpu-job-build" if step["cmd"] == "build" else "gpu-job"           # -build: may reach the internet (npm ci)
    worker["env"] = [{"name": k, "value": literal(v)} for k, v in env.items()]
    prefix = run["prefix"] + "/"
    labels = {render.APP: name, prefix + "target": t["name"].rstrip("-_"), prefix + "kind": t["kind"],
              prefix + "step": step["cmd"], prefix + "run": run["id"]}
    return {"apiVersion": "batch/v1", "kind": "Job",
            "metadata": {"namespace": "render", "labels": labels, "annotations": {prefix + "revision": run["rev"]}},
            "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 86400,
                     "podFailurePolicy": {"rules": [{"action": "Ignore", "onPodConditions": [{"type": "DisruptionTarget"}]}]},
                     "template": {"metadata": {"labels": labels}, "spec": spec}}}


# --- runs ----------------------------------------------------------------------------------------------------------
def step_names(run: dict) -> list[str]:
    return [s["name"] for s in run["steps"]] if "steps" in run else ["generate"] + (["preview"] if run["preview"] else [])


def start(run: dict, name: str) -> None:
    """Create a step's Job. Its name is fixed, so two callers at the same time still make one."""
    job = manifest(run, next(s for s in run["steps"] if s["name"] == name)) if "steps" in run else render.job(run, name)
    render.kubectl("create", "-f", "-", data=json.dumps(job).encode(), optional=True)


def move(reg, run: dict, old: str, new: str, message: str) -> bool:
    """Change a run's state only if nobody else did meanwhile."""
    with reg.db:
        return reg.db.execute("UPDATE render_runs SET state=?, message=? WHERE id=? AND state=?",
                              (new, message, run["id"], old)).rowcount == 1


def stop(run: dict, name: str) -> None:
    render.kubectl("delete", "job", render.job_name(run, name), "--ignore-not-found", "--wait=false")


def advance(reg, row) -> dict:
    """Look at a run's current step; start the next one when it is done."""
    run, step = json.loads(row["spec"]), row["state"]
    if step in ENDED:
        return render.response(run, step, row["message"])
    names = step_names(run)
    state, why = render.job_status(run, step)
    if state == "done" and step != names[-1]:
        after = names[names.index(step) + 1]
        start(run, after)
        if not move(reg, run, step, after, f"{after} submitted"):
            now = reg.db.execute("SELECT state, message FROM render_runs WHERE id=?", (run["id"],)).fetchone()
            if now["state"] == "cancelled":                  # cancelled while this step was starting
                stop(run, after)
            return render.response(run, now["state"], now["message"])
        return render.response(run, after, f"{after} submitted")
    message = f"{step} {why}"
    if state in ENDED and move(reg, run, step, state, message):
        reg.audit("gate", "render-" + state, row["project"], run=run["id"], step=step)
    return render.response(run, state, message)


def tick(reg) -> list[str]:
    """Controller: move every open run on, so a chain does not need a client that waits."""
    said = []
    marks = ",".join("?" * len(ENDED))
    for row in reg.db.execute(f"SELECT * FROM render_runs WHERE state NOT IN ({marks})", ENDED).fetchall():
        try:
            out = advance(reg, row)
            if out["state"] != "running" and out["state"] != "queued":
                said.append(out["text"])
        except RenderError as exc:
            if "missing or expired" in str(exc):
                move(reg, {"id": row["id"]}, row["state"], "failed", f"{row['state']} job is gone")
            said.append(f"{row['id']} · {exc}")
    return said


def follow(project: str, args: list[str], settings, reg, stream=None) -> dict:
    """status | fetch | log | cancel of a run, only by the project that owns it."""
    if len(args) != 2 or not RUN.fullmatch(args[1]):
        raise RenderError("expected a run ID")
    row = reg.db.execute("SELECT * FROM render_runs WHERE project=? AND id=?", (project, args[1])).fetchone()
    if not row:
        raise RenderError("no such run for this project")
    run = json.loads(row["spec"])
    if args[0] == "status":
        return advance(reg, row)
    if args[0] == "fetch":
        if stream is None:
            raise RenderError("fetch requires a binary output stream")
        mine = "steps" in run
        with render.io_pod(render.worker_image(settings, "media" if mine else "blender"), readonly=True) as pod:
            render.kubectl("exec", pod, "--", "tar", "-C", "/store/" + (folder(run) if mine else render.output_path(run)),
                           "--exclude=.site", "-c", ".", stdout=stream, timeout=1800)
        return {"ok": True}
    if args[0] == "log":
        text = []
        for name in step_names(run):
            try:
                log = render.kubectl("logs", "job/" + render.job_name(run, name), "--tail=400").decode(errors="replace")
            except RenderError:
                log = "(no log: not started, or older than 24 hours)\n"
            text.append(f"--- {name}\n{log}")
        return {"ok": True, "run": run["id"], "state": row["state"], "text": "".join(text)[-200_000:].rstrip()}
    if row["state"] in ENDED:
        raise RenderError(f"the run has already ended ({row['state']})")
    for _ in range(len(step_names(run)) + 1):                 # the step may change while this runs
        now = reg.db.execute("SELECT state FROM render_runs WHERE id=?", (run["id"],)).fetchone()["state"]
        if now in ENDED:
            raise RenderError(f"the run has already ended ({now})")
        if move(reg, run, now, "cancelled", "cancelled"):
            stop(run, now)
            reg.audit("gate", "render-cancelled", project, run=run["id"], step=now)
            break
    return render.response(run, "cancelled", "cancelled")


def handle(project: dict, repo: str, args: list[str], settings, reg, gh_factory, stream=None) -> dict:
    if args and args[0] in VERBS:
        return follow(project["name"], args, settings, reg, stream)
    a = parse_job(args)
    render.check_repo(repo)
    prefix = render.label_prefix(settings)
    sub = ((project.get("extra") or {}).get("subdir") or "").strip("/")
    if sub and not _path(sub):
        raise RenderError("the project's folder in the repository is not usable")
    gh = gh_factory()
    trust, token = render.source(gh, Namespace(repo=repo, rev=a.rev, allow_unmerged=False), False)
    path = urllib.parse.quote(f"{sub}/project.yaml" if sub else "project.yaml")
    got = gh._call("GET", f"/repos/{repo}/contents/{path}?ref={a.rev}", token)
    targets = chain(base64.b64decode(got.get("content", "")).decode(), a.target, a.set)
    steps = plan(targets, a.preview)
    images = {"media": render.worker_image(settings, "media")}
    for t in targets:
        if t["kind"] in ("blender", "generate"):
            images[t["kind"]] = render.worker_image(settings, t["kind"])
        elif t["kind"] == "container":
            images[t["name"]] = released_image(project, t, a.rev)
    run = {"id": render.new_id(project["name"]), "target": a.target, "rev": a.rev, "preview": a.preview, "repo": repo,
           "subdir": "", "project_dir": sub, "trust": trust, "prefix": prefix, "targets": targets, "steps": steps,
           "images": images, "image": images["media"]}
    need = [f"{sub + '/' if sub else ''}tools/blender/{t['asset']}.py" for t in targets if t["kind"] == "blender"]
    render.stage_source(run, token, need, [folder(run, t["name"]) for t in targets])
    first = steps[0]["name"]
    start(run, first)
    render.save(reg, project["name"], run, first, f"{first} submitted")
    reg.audit("gate", "render-submit", project["name"], run=run["id"], rev=a.rev, target=a.target,
              kinds=[t["kind"] for t in targets], trust=trust)
    return render.response(run, first, f"{first} submitted ({len(steps)} steps)")
