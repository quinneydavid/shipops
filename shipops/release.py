"""Release to live: one path for every project. After the owner says "release X.Y.Z" (the gate tags vX.Y.Z):

  tagged -> building  (a BuildRun in the lab build service: Shipwright, its own Build per image)
         -> built     (image in the lab registry, digest known)
         -> pr-open   (deploy PR in the GitOps repo: every line of that image -> X.Y.Z@digest)
         -> merged    (the owner said "merge N"; GitOps rolls it out)
         -> live      (a Ready pod runs that digest)
  any step can end in `failed` (with the reason) or `stuck` (merged but not live after release.live_timeout_hours).

Registries stay separate (decided 18 Nov): the lab registry is always built here from the tag; a public registry
(ghcr) is the repo's own release job. Nothing is ever copied between them.

project.yaml, optional (defaults come from the import: the image the GitOps repo runs):
  release:
    version_file: app/__init__.py      # the gate refuses "release X" unless this file mentions X
    registries: [harbor, ghcr]         # [harbor] = lab only
    images:
      - name: miles-planner         # the Build in the build service; lab image <release.build.registry>/<name>
        replaces: sg-card-advisor      # optional: the image name the GitOps repo uses today (renamed in the deploy PR)
        dockerfile: deploy/Dockerfile  # optional: when the Build does not exist yet, ShipOps opens a GitOps PR that
        context: .                     # adds it (source = the project repo, this Dockerfile and context); default
                                       # Dockerfile at the repo root
    health_url: http://app.app.svc.cluster.local:8000/healthz   # optional: an address ShipOps can reach whose answer
                                       # contains the running version ("ok 1.2.3"); confirms "live" when the cluster
                                       # cannot be read, and is shown with the live status

Settings (shipops.yaml):
  release:
    build: {namespace: build, kubeconfig: in-cluster, registry: registry.example.com/apps}
    deploy_repo: gitops          # in git.org; the deploy PR is opened there with the App
    clusters: {core: in-cluster, edge: <kubeconfig>}     # read-only, for the live check; a cluster not listed here
                                      # is checked through `observe` (observe.clusters) when that can read it, else
                                      # the release ends as "deployed", said plainly
    builds_path: platform/core/build-stack/builds        # where Build PRs add builds/<name>.yaml (+ its kustomization)
    # release.build.clone_secret: Secret in the build namespace for cloning private repos (Build source.git.cloneSecret).
    # ShipOps keeps it itself (release.build.manage_clone_secret, default on): a read-only GitHub App installation
    # token (contents:read), renewed by the tick before it expires; default name shipops-git-clone. Nobody pastes it.
    build_strategy: buildkit           # BuildStrategy for generated Builds
    push_secret: harbor-push           # output pushSecret for generated Builds
  "in-cluster" (or empty) = the pod's service account: kubectl then runs with NO client flags at all, because any
  override (--kubeconfig, --request-timeout...) makes it skip the in-cluster config and dial localhost:8080.
    live_timeout_hours: 2

Pure functions (parse, bump, state machine, status text) are unit-tested; the collectors are thin.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import tarfile
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

import yaml

STATES = ("tagged", "build-pr", "building", "built", "pr-open", "merged", "live", "deployed", "failed", "stuck")
DONE = ("live", "deployed", "failed")     # deployed = merged, but ShipOps cannot see that cluster to check the rollout
VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?(-rc\d+)?(-q\d+)?$")    # what Renovate and labbuild accept
REGISTRIES = ("harbor", "ghcr")


class ReleaseError(ValueError):
    pass


@dataclass
class Image:
    name: str
    replaces: str | None = None
    dockerfile: str | None = None
    context: str | None = None


@dataclass
class ReleaseSpec:
    health_url: str | None = None
    version_file: str | None = None
    registries: list[str] = field(default_factory=lambda: ["harbor"])
    images: list[Image] = field(default_factory=list)


def parse_spec(project_yaml: str | None, default_image: str | None = None) -> ReleaseSpec:
    """Pure: the `release:` block of project.yaml. Without one, the image the GitOps repo already runs (from the import,
    e.g. "apps/sg-card-advisor") is the one image."""
    raw = (yaml.safe_load(project_yaml or "") or {}).get("release") or {}
    if not isinstance(raw, dict):
        raise ReleaseError("release: must be a mapping")
    regs = raw.get("registries") or ["harbor"]
    bad = [r for r in regs if r not in REGISTRIES]
    if bad or "harbor" not in regs:
        raise ReleaseError(f"release.registries: harbor plus optionally ghcr (got {regs})")
    images = []
    for it in raw.get("images") or []:
        if isinstance(it, str):
            it = {"name": it}
        if not isinstance(it, dict) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", str(it.get("name", ""))):
            raise ReleaseError(f"release.images: bad entry {it!r}")
        for k in ("dockerfile", "context"):
            v = it.get(k)
            if v is not None and (not isinstance(v, str) or v.startswith("/") or ".." in v.split("/") or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", v)):
                raise ReleaseError(f"release.images {it['name']}: {k} must be a path inside the repo")
        images.append(Image(name=it["name"], replaces=it.get("replaces"), dockerfile=it.get("dockerfile"), context=it.get("context")))
    if not images and default_image:
        images = [Image(name=default_image.rsplit("/", 1)[-1])]
    hu = raw.get("health_url")
    if hu is not None and not (isinstance(hu, str) and re.fullmatch(r"https?://[A-Za-z0-9.:-]+(/[A-Za-z0-9._~/-]*)?", hu)):
        raise ReleaseError("release.health_url: an http(s) URL")
    return ReleaseSpec(version_file=raw.get("version_file"), registries=list(regs), images=images, health_url=hu)


def version_in_file(text: str | None, version: str) -> bool:
    """Pure: does the version file carry this version (as a whole token)?"""
    return bool(text) and re.search(rf"(?<![\d.]){re.escape(version)}(?![\d.])", text) is not None


# --- the build ---------------------------------------------------------------------------------------------------

LABEL_PREFIX = "shipops.dev/"


def buildrun(build: dict, version: str, project: str, tag: str | None = None, label_prefix: str | None = None) -> dict:
    """Pure: one BuildRun for a release - the Build's own spec with the git tag as revision and the version as tag.
    Its labels use label_prefix (settings release.label_prefix, default shipops.dev/)."""
    lp = label_prefix or LABEL_PREFIX
    spec = json.loads(json.dumps(build["spec"]))
    spec["source"]["git"]["revision"] = tag or f"v{version}"
    base = spec["output"]["image"].split("@")[0]
    if re.search(r":[^/]+$", base):
        base = base.rsplit(":", 1)[0]
    spec["output"]["image"] = f"{base}:{version}"
    name = build["metadata"]["name"]
    return {"apiVersion": "shipwright.io/v1beta1", "kind": "BuildRun",
            "metadata": {"generateName": f"{name}-{version.replace('.', '-')}-",
                         "labels": {f"{lp}build": name, f"{lp}version": version,
                                    f"{lp}started-by": "shipops", f"{lp}project": project}},
            "spec": {"build": {"spec": spec}, "retention": {"ttlAfterSucceeded": "720h", "ttlAfterFailed": "720h"}}}


def buildrun_result(br: dict) -> tuple[str, str, str]:
    """Pure: (running | passed | failed, digest, reason) from a BuildRun."""
    st = br.get("status") or {}
    cond = next((c for c in st.get("conditions") or [] if c.get("type") == "Succeeded"), {})
    if cond.get("status") == "True":
        return "passed", (st.get("output") or {}).get("digest", ""), ""
    if cond.get("status") == "False":
        fr = st.get("failureDetails") or {}
        return "failed", "", (fr.get("message") or cond.get("message") or cond.get("reason") or "build failed")[:300]
    return "running", "", ""


# --- the deploy PR -----------------------------------------------------------------------------------------------

def bump(text: str, registry: str, old: str, new: str, version: str, digest: str) -> tuple[str, int]:
    """Pure: point every reference to <registry>/<old> at <registry>/<new>:<version>@<digest>. Handles both forms:
         image: reg/old:1.2.3@sha256:...                 (plain manifests, app-template `image:` strings)
         repository: reg/old  +  tag: 1.2.3@sha256:...   (Helm values: the tag line follows within 3 lines)
    A Job is left alone: its pod template can never change, so a new image there makes Flux fail on the whole
    Kustomization, and with it every app in it (23 Dec 2026). Flux may replace one that carries its force annotation.
    Returns (text, number of references changed)."""
    parts = re.split(r"(?m)^(---[^\n]*\n)", text)
    if len(parts) > 1:
        done = [(p, 0) if i % 2 else bump(p, registry, old, new, version, digest) for i, p in enumerate(parts)]
        return "".join(p for p, _ in done), sum(k for _, k in done)
    if re.search(r"^kind:\s*[\"']?Job[\"']?\s*(#.*)?$", text, re.M) and not re.search(
            r"kustomize\.toolkit\.fluxcd\.io/force[\"']?:\s*[\"']?[Ee]nabled", text):
        return text, 0
    reg, n = re.escape(registry.rstrip("/")), 0
    ref = re.compile(rf"({reg}/){re.escape(old)}:[A-Za-z0-9._-]+(@sha256:[a-f0-9]{{64}})?(?=[\s\"']|$)", re.M)
    text, k = ref.subn(lambda m: f"{m.group(1)}{new}:{version}@{digest}", text)
    n += k
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(rf"^(\s*repository:\s*[\"']?){reg}/{re.escape(old)}([\"']?\s*(#.*)?)$", line)
        if not m:
            continue
        lines[i] = f"{m.group(1)}{registry.rstrip('/')}/{new}{m.group(2)}"
        for j in range(i + 1, min(i + 4, len(lines))):
            t = re.match(r"^(\s*tag:\s*)([\"']?)[A-Za-z0-9._-]+(@sha256:[a-f0-9]{64})?\2(\s*(#.*)?)$", lines[j])
            if t:
                lines[j] = f"{t.group(1)}{t.group(2)}{version}@{digest}{t.group(2)}{t.group(4)}"
                n += 1
                break
    return "\n".join(lines), n


def find_refs(files: dict[str, str], registry: str, names: list[str]) -> dict[str, list[str]]:
    """Pure: which GitOps files reference which of these images (path -> names)."""
    out: dict[str, list[str]] = {}
    for path, text in files.items():
        hit = [n for n in names if re.search(rf"{re.escape(registry.rstrip('/'))}/{re.escape(n)}(?=[:\s\"']|$)", text, re.M)]
        if hit:
            out[path] = hit
    return out


def repo_yaml_files(gh, repo: str, ref: str = "main", prefixes: tuple[str, ...] = ("kubernetes/", "platform/")) -> dict[str, str]:
    """All YAML files of the GitOps repo at `ref`, from one tarball download (not one API call per file)."""
    req = urllib.request.Request(f"https://api.github.com/repos/{gh.org}/{repo}/tarball/{ref}", headers={
        "Authorization": f"Bearer {gh._full_token()}", "Accept": "application/vnd.github+json", "User-Agent": "shipops"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed GitHub API host
        data = resp.read()
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            path = m.name.split("/", 1)[1] if "/" in m.name else ""
            if m.isfile() and path.startswith(prefixes) and path.endswith((".yaml", ".yml")):
                out[path] = tar.extractfile(m).read().decode(errors="replace")
    return out


def pr_body(project: str, version: str, built: list[dict], old_live: str | None, files: list[str]) -> str:
    """Pure: the deploy PR text."""
    imgs = "\n".join(f"- `{b['image']}@{b['digest']}` (BuildRun `{b['buildrun']}`)" for b in built)
    was = f" (live now: {old_live})" if old_live else ""
    return (f"Deploy **{project} {version}**{was}.\n\n"
            f"Built in the lab build service from git tag `v{version}`:\n{imgs}\n\n"
            f"Files: {', '.join(f'`{f}`' for f in files)}.\n\n"
            "Opened by ShipOps after the release; merge on the owner's word (\"merge <number>\" in the project session). "
            "ShipOps reports when it is live.")


def open_deploy_pr(gh, repo: str, project: str, version: str, registry: str, built: list[dict],
                   files: dict[str, str]) -> dict[str, Any]:
    """Branch shipops/<project>/release-<version>, bumped files, PR. Returns {number, url, files} or {error}."""
    import base64
    changed: dict[str, str] = {}
    old_live = None
    for path, text in files.items():
        new = text
        for b in built:
            for old in {b["replaces"], b["name"]}:
                if old_live is None:
                    m = re.search(rf"{re.escape(registry.rstrip('/'))}/{re.escape(old)}:([A-Za-z0-9._-]+)", text)
                    old_live = m.group(1) if m else None
                new, _ = bump(new, registry, old, b["name"], version, b["digest"])
        if new != text:
            changed[path] = new
    if not changed:
        return {"error": f"no file in {repo} references {', '.join(b['replaces'] for b in built)}: nothing to deploy"}
    branch = f"shipops/{project}/release-{version}"
    base = gh.branch_sha(repo, "main")
    try:
        gh.api("POST", f"/repos/{gh.org}/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    except Exception:  # noqa: BLE001 - branch from an earlier attempt: reuse it
        pass
    for path, content in changed.items():
        cur = gh.api("GET", f"/repos/{gh.org}/{repo}/contents/{path}?ref={branch}")
        gh.api("PUT", f"/repos/{gh.org}/{repo}/contents/{path}", {
            "message": f"{project} {version}: {path.rsplit('/', 1)[-1]}", "branch": branch, "sha": cur["sha"],
            "content": base64.b64encode(content.encode()).decode()})
    try:
        pr = gh.api("POST", f"/repos/{gh.org}/{repo}/pulls", {
            "title": f"{project}: {version}", "head": branch, "base": "main",
            "body": pr_body(project, version, built, old_live, sorted(changed))})
    except Exception:  # noqa: BLE001 - already open
        prs = gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?head={gh.org}:{branch}&state=open")
        pr = prs[0] if prs else {}
    return {"number": pr.get("number"), "url": pr.get("html_url"), "files": sorted(changed), "was": old_live}


# --- the clone secret (private repos) ------------------------------------------------------------------------------

CLONE_SECRET = "shipops-git-clone"
CLONE_RENEW_S = 20 * 60                 # renew when the token has less than this left (tokens live 1 h; the tick is 5 min)


def clone_secret_name(b: dict) -> str | None:
    """Pure: the Secret generated Builds clone with: release.build.clone_secret, else ShipOps' own when it manages it."""
    if b.get("clone_secret"):
        return b["clone_secret"]
    return CLONE_SECRET if b.get("manage_clone_secret", True) is not False else None


def clone_secret_doc(name: str, namespace: str, token: str, expires_at: str) -> dict:
    """Pure: the Secret Shipwright clones HTTPS repos with (basic-auth; GitHub takes x-access-token + the token)."""
    return {"apiVersion": "v1", "kind": "Secret", "type": "kubernetes.io/basic-auth",
            "metadata": {"name": name, "namespace": namespace,
                         "labels": {"app.kubernetes.io/managed-by": "shipops"},
                         "annotations": {"shipops.io/expires-at": expires_at,
                                         "shipops.io/what": "read-only GitHub App token for cloning private repos; renewed by ShipOps"}},
            "stringData": {"username": "x-access-token", "password": token}}


def needs_renewal(expires_at: str | None, now: float) -> bool:
    """Pure: no token yet, unreadable, or less than CLONE_RENEW_S left."""
    if not expires_at:
        return True
    try:
        import datetime as dt
        exp = dt.datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return True
    return exp - now < CLONE_RENEW_S


def keep_clone_secret(settings, gh_factory: Callable, run: Callable = subprocess.run, now: float | None = None) -> str | None:
    """Renew ShipOps' clone Secret in the build namespace when due. Returns the Secret's name when it is usable (so
    generated Builds may name it), None when ShipOps does not manage it or cannot write it (Builds then go without)."""
    cfg = settings.get("release") or {}
    b = cfg.get("build") or {}
    if b.get("clone_secret") or b.get("manage_clone_secret", True) is False:
        return b.get("clone_secret")                   # someone else keeps it (or nobody: public repos only)
    ns, kc = b.get("namespace", "build"), b.get("kubeconfig")
    try:
        cur = _kubectl(kc, "-n", ns, "get", "secret", CLONE_SECRET, "-o",
                       "jsonpath={.metadata.annotations.shipops\\.io/expires-at}", run=run).strip()
    except Exception:  # noqa: BLE001 - not there yet, no RBAC, no kubectl here: renew (or give up below)
        cur = ""
    if not needs_renewal(cur, now or time.time()):
        return CLONE_SECRET
    try:
        tok = gh_factory().token(permissions={"contents": "read", "metadata": "read"})
        _kubectl(kc, "-n", ns, "apply", "-f", "-", input=json.dumps(clone_secret_doc(CLONE_SECRET, ns, tok["token"],
                                                                                      tok["expires_at"])), run=run)
    except Exception:  # noqa: BLE001 - no RBAC or no App: Builds go without; the token is never printed
        return CLONE_SECRET if cur else None
    return CLONE_SECRET


# --- Build PR (an image the build service has no Build for yet) ----------------------------------------------------

def health_says_version(body: str | None, version: str) -> bool:
    """Pure: does the health answer name this version as a whole word ("ok 0.10.16"; not 0.10.160)?"""
    return bool(body and version and re.search(rf"(?<![\w.]){re.escape(version)}(?![\w.])", body))


def probe(url: str, timeout: int = 10) -> str | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "shipops"}), timeout=timeout) as r:  # noqa: S310
            return r.read(2000).decode(errors="replace").strip()
    except Exception:  # noqa: BLE001 - unreachable: not an answer
        return None


def build_manifest(name: str, repo_url: str, registry: str, dockerfile: str | None = None, context: str | None = None,
                   strategy: str = "buildkit", push_secret: str = "harbor-push", project: str = "",
                   clone_secret: str | None = None) -> str:
    """Pure: a Shipwright Build for one image of a project (same shape as the hand-written ones). clone_secret: the
    Secret in the build namespace the build service clones private repos with (release.build.clone_secret)."""
    params = [{"name": "dockerfile", "value": dockerfile or "Dockerfile"}]
    src: dict[str, Any] = {"type": "Git", "git": {"url": repo_url, "revision": "main",
                                                  **({"cloneSecret": clone_secret} if clone_secret else {})}}
    if context and context not in (".", "./"):
        src["contextDir"] = context.strip("/")
    doc = {"apiVersion": "shipwright.io/v1beta1", "kind": "Build",
           "metadata": {"name": name, "labels": {"app.kubernetes.io/managed-by": "shipops", "shipops.io/project": project or name}},
           "spec": {"source": src, "strategy": {"kind": "BuildStrategy", "name": strategy}, "paramValues": params,
                    "output": {"image": f"{registry.rstrip('/')}/{name}", "pushSecret": push_secret}, "timeout": "30m"}}
    head = (f"# {name}: written by ShipOps for project {project or name} (release.images in its project.yaml).\n"
            "# A release tag vX.Y.Z builds <image>:X.Y.Z from it.\n")
    return head + yaml.safe_dump(doc, sort_keys=False)


def add_resource(kustomization: str, filename: str) -> str:
    """Pure: the kustomization with `- filename` added to resources (unchanged when it is there already)."""
    lines = kustomization.rstrip("\n").split("\n")
    if any(ln.strip() == f"- {filename}" for ln in lines):
        return kustomization
    try:
        i = next(n for n, ln in enumerate(lines) if ln.startswith("resources:"))
    except StopIteration:
        return kustomization.rstrip("\n") + f"\nresources:\n  - {filename}\n"
    j = i + 1
    while j < len(lines) and lines[j].startswith(("  -", "  #")):
        j += 1
    lines.insert(j, f"  - {filename}")
    return "\n".join(lines) + "\n"


def open_build_pr(gh, repo: str, project: str, version: str, path: str, builds: dict[str, str]) -> dict[str, Any]:
    """Branch shipops/<project>/builds, the Build files + kustomization line, PR. Returns {number, url, head} or {error}."""
    import base64
    branch = f"shipops/{project}/builds"
    base = gh.branch_sha(repo, "main")
    try:
        gh.api("POST", f"/repos/{gh.org}/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    except Exception:  # noqa: BLE001 - branch from an earlier attempt: reuse it
        pass

    def put(fpath: str, content: str, msg: str):
        try:
            cur = gh.api("GET", f"/repos/{gh.org}/{repo}/contents/{fpath}?ref={branch}")
        except Exception:  # noqa: BLE001 - a new file
            cur = {}
        if cur.get("content") and base64.b64decode(cur["content"]).decode() == content:
            return
        gh.api("PUT", f"/repos/{gh.org}/{repo}/contents/{fpath}", {
            "message": msg, "branch": branch, **({"sha": cur["sha"]} if cur.get("sha") else {}),
            "content": base64.b64encode(content.encode()).decode()})
    from . import validate
    validate.check({f"{path.rstrip('/')}/{n}.yaml": t for n, t in builds.items()})
    kpath = f"{path.rstrip('/')}/kustomization.yaml"
    kust = gh.file(repo, kpath, branch)
    if kust is None:
        return {"error": f"{kpath} not found in {repo}: set release.builds_path"}
    for name, text in builds.items():
        put(f"{path.rstrip('/')}/{name}.yaml", text, f"build: {name} (for {project})")
        kust = add_resource(kust, f"{name}.yaml")
    put(kpath, kust, f"build: list {', '.join(builds)}")
    body = (f"ShipOps adds the lab build for **{project}**: `{', '.join(builds)}` (from `release.images` in its project.yaml).\n\n"
            f"Release {version} is waiting for it: after the merge, ShipOps builds the image from the tag and opens the deploy PR.\n\n"
            "Opened by ShipOps.")
    try:
        pr = gh.api("POST", f"/repos/{gh.org}/{repo}/pulls", {"title": f"{project}: lab build for {', '.join(builds)}",
                                                                "head": branch, "base": "main", "body": body})
    except Exception:  # noqa: BLE001 - already open
        prs = gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?head={gh.org}:{branch}&state=open")
        pr = prs[0] if prs else {}
    return {"number": pr.get("number"), "url": pr.get("html_url"), "head": (pr.get("head") or {}).get("sha")}


# --- live check --------------------------------------------------------------------------------------------------

def running_digests(pods: dict) -> set[str]:
    """Pure: digests of images in Ready pods (kubectl get pods -A -o json)."""
    out = set()
    for p in pods.get("items") or []:
        st = p.get("status") or {}
        ready = any(c.get("type") == "Ready" and c.get("status") == "True" for c in st.get("conditions") or [])
        for cs in st.get("containerStatuses") or []:
            m = re.search(r"@(sha256:[a-f0-9]{64})", cs.get("imageID") or "")
            if m and ready and cs.get("ready"):
                out.add(m.group(1))
    return out


# --- the state machine -------------------------------------------------------------------------------------------

def next_command(rel: dict | None) -> str | None:
    """Pure: the one thing the owner says next, if anything."""
    if rel and rel.get("state") == "pr-open" and rel.get("pr"):
        return f"merge {rel['pr']}"
    if rel and rel.get("state") == "build-pr" and rel.get("build_pr"):
        return f"merge {rel['build_pr']}"
    return None


def status_text(project: str, rel: dict | None) -> str:
    """Pure: what `shipops status` shows in the project session (plain sentences, then the next command alone)."""
    if not rel:
        return f"No release of {project} tracked yet. The owner starts one with \"release X.Y.Z\"."
    v, s = rel.get("version"), rel.get("state")
    imgs = ", ".join(f"{b['image']}@{b['digest'][:19]}" for b in rel.get("built") or [])
    lines = {
        "tagged": f"{v}: tagged v{v}. The lab build starts within a few minutes.",
        "build-pr": f"{v}: the build service has no Build for this image yet. ShipOps opened #{rel.get('build_pr')} in "
                    f"{rel.get('deploy_repo')} to add it ({rel.get('build_pr_url')}); after the merge it builds the tag.",
        "building": f"{v}: building in the lab build service ({', '.join(rel.get('buildruns') or [])}).",
        "built": f"{v}: built ({imgs}). Opening the deploy PR.",
        "pr-open": f"{v}: built ({imgs}). Deploy PR #{rel.get('pr')} is open in {rel.get('deploy_repo')}: {rel.get('pr_url')}.",
        "merged": f"{v}: deploy PR #{rel.get('pr')} merged. Rolling out; ShipOps reports when a pod runs it.",
        "live": f"{v} is live (running {imgs})." + (f" Health: {rel['health']}." if rel.get("health") else ""),
        "deployed": f"{v}: deploy PR #{rel.get('pr')} merged. ShipOps cannot see that cluster, so it did not check the "
                    "rollout: look at the app itself (its /healthz says the version).",
        "failed": f"{v}: FAILED at {rel.get('failed_at', '?')}: {rel.get('error', '')}",
        "stuck": f"{v}: merged {rel.get('hours', '?')} h ago but no pod runs it yet. Check the rollout (Flux, pod events).",
    }
    out = lines.get(s, f"{v}: {s}")
    if s in ("failed", "stuck", "deployed") and not (s == "failed" and rel.get("failed_at") in ("build", "tag", "deploy PR")):
        out += "\nSee what runs: `shipops observe` (Flux, pods, warnings), then `shipops observe logs <workload>`."
    if rel.get("ghcr"):
        out += f"\nPublic image (ghcr): the repo's own release job, {rel['ghcr']}."
    nxt = next_command(rel)
    return out + (f"\n\n{nxt}" if nxt else "")


def begin(version: str, sha: str, spec: ReleaseSpec, now: float) -> dict:
    """Pure: the release record the gate stores when it tags."""
    return {"version": version, "sha": sha, "state": "tagged", "t_tagged": now,
            "images": [{"name": i.name, "replaces": i.replaces or i.name,
                        **({"dockerfile": i.dockerfile} if i.dockerfile else {}), **({"context": i.context} if i.context else {})}
                       for i in spec.images],
            "registries": spec.registries, **({"health_url": spec.health_url} if spec.health_url else {})}


@dataclass
class Facts:
    """What the tick saw for one release (collected by thin, failure-tolerant readers)."""
    builds: dict[str, dict] = field(default_factory=dict)         # build name -> Build object (None = missing)
    buildruns: dict[str, dict] = field(default_factory=dict)      # buildrun name -> BuildRun object
    pr: dict | None = None                                        # the deploy PR
    digests: set[str] = field(default_factory=set)                # digests running in Ready pods
    can_check: bool = True                                        # ShipOps can read pods where the project runs
    health: str | None = None                                     # the health_url's answer (None: not set / unreachable)


def step(rel: dict, facts: Facts, now: float, live_timeout_h: float = 2) -> tuple[dict, list[str]]:
    """Pure: advance one release by what the facts say. Returns (new record, actions for the caller):
    actions: "create-buildruns", "open-pr" (the caller fills buildruns / pr fields afterwards)."""
    r, acts = dict(rel), []
    s = r.get("state")
    if s == "tagged":
        missing = [i["name"] for i in r["images"] if not facts.builds.get(i["name"])]
        if missing:
            return r, ["open-build-pr"]                  # ShipOps writes the Build; the owner merges it
        return r, ["create-buildruns"]
    if s == "build-pr":
        missing = [i["name"] for i in r["images"] if not facts.builds.get(i["name"])]
        if not missing:
            return r, ["create-buildruns"]
        pr = facts.pr or {}
        if pr.get("state") == "closed" and not (pr.get("merged") or pr.get("merged_at")):
            return {**r, "state": "failed", "failed_at": "build", "t_failed": now,
                    "error": f"build PR #{r.get('build_pr')} was closed without merging"}, []
        return r, []
    if s == "building":
        res = {n: buildrun_result(facts.buildruns.get(n) or {}) for n in r.get("buildruns") or []}
        bad = [(n, x[2]) for n, x in res.items() if x[0] == "failed"]
        if bad:
            return {**r, "state": "failed", "failed_at": "build", "t_failed": now,
                    "error": "; ".join(f"{n}: {why}" for n, why in bad)}, []
        if res and all(x[0] == "passed" for x in res.values()):
            built = []
            for img, n in zip(r["images"], r["buildruns"]):
                built.append({**img, "buildrun": n, "digest": res[n][1], "image": r["image_base"].get(img["name"], img["name"]) + f":{r['version']}"})
            return {**r, "state": "built", "built": built, "t_built": now}, ["open-pr"]
        return r, []
    if s == "built":
        return r, ["open-pr"]
    if s == "pr-open":
        pr = facts.pr or {}
        if pr.get("merged") or pr.get("merged_at"):
            return {**r, "state": "merged", "t_merged": now}, []
        if pr.get("state") == "closed":
            return {**r, "state": "failed", "failed_at": "deploy PR", "t_failed": now,
                    "error": f"deploy PR #{r.get('pr')} was closed without merging"}, []
        return r, []
    if s in ("merged", "stuck"):
        says = health_says_version(facts.health, r.get("version", ""))
        h = {"health": facts.health[:80]} if facts.health else {}
        want = {b["digest"] for b in r.get("built") or []}
        if facts.can_check and want and want <= facts.digests:
            return {**r, **h, "state": "live", "t_live": now}, []
        if says:                                         # the app itself answers with the released version
            return {**r, **h, "state": "live", "t_live": now, "live_by": "health"}, []
        if not facts.can_check and not r.get("health_url"):
            return {**r, "state": "deployed", "t_deployed": now}, []
        hours = (now - float(r.get("t_merged") or now)) / 3600
        if hours >= live_timeout_h:
            return {**r, "state": "stuck", "hours": round(hours, 1)}, []
        return r, []
    return r, []


# --- the tick (thin) ---------------------------------------------------------------------------------------------

def kubectl_cmd(kubeconfig: str | None, *args: str) -> list[str]:
    """Pure: the kubectl command. In-cluster: no --kubeconfig (or any other client flag), see the module docstring."""
    flag = [] if not kubeconfig or kubeconfig == "in-cluster" else ["--kubeconfig", kubeconfig]
    return ["kubectl", *flag, *args]


def _kubectl(kubeconfig: str | None, *args: str, input: str | None = None, run: Callable = subprocess.run) -> str:
    res = run(kubectl_cmd(kubeconfig, *args), input=input, capture_output=True, text=True, timeout=60)
    if res.returncode:
        raise ReleaseError(f"kubectl {' '.join(args[:3])}: {res.stderr.strip()[:200]}")
    return res.stdout


def observe_digests(settings, reg, p: dict, gh) -> set[str] | None:
    """Digests running in the project's own namespaces, through the read-only observe access; None if it cannot see."""
    from . import observe as obs, scope as scopemod
    try:
        sc = scopemod.load(settings, reg, p, gh)
        cfg = (settings.get("observe.clusters") or {}).get(sc.cluster or "")
        if not sc.namespaces or not cfg:
            return None
        k = obs.Cluster(sc.cluster, cfg, settings)
        pods = [it for ns in sc.namespaces for it in k.items("pods", ns)]
    except Exception:  # noqa: BLE001 - cannot see: the caller says so
        return None
    return running_digests({"items": pods})


def tick(settings, reg, gh_factory: Callable, live: bool, out: Callable = print, run: Callable = subprocess.run,
         digests_fn: Callable | None = None, probe_fn: Callable | None = None) -> None:
    """Advance every project's open release one step. Read-only when not live."""
    cfg = settings.get("release") or {}
    b = cfg.get("build") or {}
    if not b.get("registry"):
        return
    ns, registry = b.get("namespace", "build"), b["registry"].rstrip("/")
    repo = cfg.get("deploy_repo")
    clone = keep_clone_secret(settings, gh_factory, run=run) if live else clone_secret_name(b)
    timeout_h = float(cfg.get("live_timeout_hours", 2))
    gh = None
    for p in reg.all():
        rel = p["extra"].get("release")
        if not rel or rel.get("state") in DONE:
            continue
        facts = Facts()
        try:
            if rel["state"] in ("tagged", "build-pr"):
                for i in rel["images"]:
                    try:
                        facts.builds[i["name"]] = json.loads(_kubectl(b.get("kubeconfig"), "-n", ns, "get", "builds.shipwright.io",
                                                                       i["name"], "-o", "json", run=run))
                    except ReleaseError:
                        facts.builds[i["name"]] = None
            if rel["state"] == "building":
                for n in rel.get("buildruns") or []:
                    facts.buildruns[n] = json.loads(_kubectl(b.get("kubeconfig"), "-n", ns, "get", "buildruns.shipwright.io", n,
                                                             "-o", "json", run=run))
            if rel["state"] == "pr-open" and rel.get("pr"):
                gh = gh or gh_factory()
                facts.pr = gh.pr(repo, int(rel["pr"]))
            if rel["state"] == "build-pr" and rel.get("build_pr"):
                gh = gh or gh_factory()
                facts.pr = gh.pr(repo, int(rel["build_pr"]))
            if rel["state"] in ("merged", "stuck"):
                clusters = cfg.get("clusters") or {}
                ctx = (p["extra"].get("gitops") or {}).get("context") or p["extra"].get("runs_on")
                facts.can_check = ctx in clusters
                if facts.can_check:
                    facts.digests = running_digests(json.loads(_kubectl(clusters[ctx], "get", "pods", "-A", "-o", "json", run=run)))
                else:                                    # the same read-only access `shipops observe` uses
                    gh = gh or gh_factory()
                    seen = (digests_fn or observe_digests)(settings, reg, p, gh)
                    facts.can_check = seen is not None
                    facts.digests = seen or set()
                if rel.get("health_url"):
                    facts.health = (probe_fn or probe)(rel["health_url"])
        except Exception as exc:  # noqa: BLE001 - a reader failed: try again next tick
            out(f"release   {p['name']}: {str(exc)[:160]}")
            continue
        new, acts = step(rel, facts, time.time(), timeout_h)
        if not live:
            out(f"release   {p['name']} {rel['version']}: {rel['state']} -> {new['state']} {acts or ''} (dry run)")
            continue
        try:
            if "open-build-pr" in acts:
                gh = gh or gh_factory()
                missing = [i for i in rel["images"] if not facts.builds.get(i["name"])]
                url = f"https://github.com/{p.get('repo') or ''}"
                texts = {i["name"]: build_manifest(i["name"], url, registry, i.get("dockerfile"), i.get("context"),
                                                   cfg.get("build_strategy", "buildkit"), cfg.get("push_secret", "harbor-push"), p["name"],
                                                   clone_secret=clone)
                         for i in missing}
                res = open_build_pr(gh, repo, p["name"], rel["version"], cfg.get("builds_path", "platform/core/build-stack/builds"), texts)
                if res.get("error") or not res.get("number"):
                    new = {**new, "state": "failed", "failed_at": "build", "t_failed": time.time(),
                           "error": res.get("error") or "could not open the build PR"}
                else:
                    new = {**new, "state": "build-pr", "build_pr": res["number"], "build_pr_url": res["url"],
                           "build_pr_head": res.get("head"), "deploy_repo": repo, "t_build_pr": time.time()}
            if "create-buildruns" in acts:
                names, bases = [], {}
                for i in rel["images"]:
                    br = buildrun(facts.builds[i["name"]], rel["version"], p["name"],
                                  label_prefix=settings.get("release.label_prefix"))
                    names.append(_kubectl(b.get("kubeconfig"), "-n", ns, "create", "-f", "-", "-o", "jsonpath={.metadata.name}",
                                          input=json.dumps(br), run=run).strip())
                    bases[i["name"]] = br["spec"]["build"]["spec"]["output"]["image"].rsplit(":", 1)[0]
                new = {**new, "state": "building", "buildruns": names, "image_base": bases, "t_building": time.time()}
            if "open-pr" in acts:
                gh = gh or gh_factory()
                files = repo_yaml_files(gh, repo)
                names = [x for bb in new["built"] for x in {bb["replaces"], bb["name"]}]
                hit = find_refs(files, registry, names)
                res = open_deploy_pr(gh, repo, p["name"], rel["version"], registry, new["built"],
                                     {f: files[f] for f in hit})
                if res.get("error"):
                    new = {**new, "state": "failed", "failed_at": "deploy PR", "error": res["error"], "t_failed": time.time()}
                else:
                    new = {**new, "state": "pr-open", "pr": res["number"], "pr_url": res["url"], "deploy_repo": repo,
                           "files": res["files"], "was": res.get("was"), "t_pr": time.time()}
        except Exception as exc:  # noqa: BLE001
            new = {**new, "state": "failed", "failed_at": "build" if "create-buildruns" in acts else "deploy PR",
                   "error": str(exc)[:300], "t_failed": time.time()}
        if new != rel:
            reg.update(p["name"], extra={"release": new})
            reg.audit("controller", f"release-{new['state']}", p["name"], version=rel["version"],
                      **({"pr": new.get("pr")} if new.get("pr") else {}), **({"error": new["error"]} if new.get("error") else {}))
            out(f"release   {p['name']} {rel['version']}: {rel['state']} -> {new['state']}")
