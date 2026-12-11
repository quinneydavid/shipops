"""`shipops import`: bring apps that already exist into ShipOps without touching them.

Discovery reads two things and never writes to either:
  - the GitHub repos of the configured owners (`gh repo list`, read-only), and
  - a local checkout of the GitOps repo: every workload image, Flux HelmRelease, Flux Kustomization and route host.
A repo matches a deployment when an image's last path part is the repo name, starts with `<repo>-` (one repo, several
images: `shop-api`, `shop-web`), or is listed under import.aliases.<repo>. The result is a list of candidates; nothing is
registered until `--apply` names them. An imported project gets no VM: the first `shipops change` creates one.

Settings (all optional):
  import.github_owners      [org, user, ...]            default: [git.org]
  import.gitops_path        ~/src/gitops                local checkout; omit = repos only, nothing marked deployed
  import.apps_dirs          ["kubernetes/apps"]         where workloads live; the folder below it names the cluster
  import.internet_suffixes  [".example.org"]            hosts under these are reachable from the internet
  import.internet_host_files ["platform/tunnel.yaml"]   files whose `hostname:` values are internet hosts (tunnels)
  import.aliases            {repo: [image-name, ...]}   when the image is not named after the repo
  import.ignore             [repo, ...]                 never offered (infra repos, forks you do not run)
  import.overrides          {name: {live_url, runs_on, owner, image, idea, internet}}   facts discovery cannot know
                            (apps outside GitOps: a Docker host behind a tunnel, a VM)
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

HOST_RE = re.compile(r"Host\(`([^`]+)`\)")
FLUX_KS = "kustomize.toolkit.fluxcd.io"
FLUX_HR = "helm.toolkit.fluxcd.io"


@dataclass
class Deployment:
    path: str                                   # app folder, relative to the GitOps root
    cluster: str | None
    images: set[str] = field(default_factory=set)
    helmreleases: list[tuple[str, str]] = field(default_factory=list)      # (namespace, name)
    hosts: list[str] = field(default_factory=list)


# --- pure helpers ---------------------------------------------------------------------------------------------------
def image_name(ref: str) -> str:
    """'registry.example.com/team/shop-api:1.2@sha256:..' -> 'shop-api'."""
    ref = ref.split("@", 1)[0]
    last = ref.rsplit("/", 1)[-1]
    return last.split(":", 1)[0].lower()


def repository(ref: str) -> str:
    """'registry.example.com/team/shop-api:1.2@sha256:..' -> 'registry.example.com/team/shop-api'."""
    ref = ref.split("@", 1)[0]
    head, _, last = ref.rpartition("/")
    return (head + "/" if head else "") + last.split(":", 1)[0]


def walk_images(node: Any) -> Iterable[str]:
    """Every container image in a manifest: `image: x` strings and app-template style {repository, tag} maps."""
    if isinstance(node, dict):
        img = node.get("image")
        if isinstance(img, str) and img and "{" not in img:
            yield img
        elif isinstance(img, dict) and isinstance(img.get("repository"), str):
            yield img["repository"]
        for k, v in node.items():
            if k != "image":
                yield from walk_images(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_images(v)


def doc_hosts(doc: dict) -> list[str]:
    kind, spec = doc.get("kind"), doc.get("spec") or {}
    out: list[str] = []
    if kind in ("IngressRoute", "IngressRouteTCP"):
        for r in spec.get("routes") or []:
            out += HOST_RE.findall(str(r.get("match") or ""))
    elif kind == "Ingress":
        out += [r["host"] for r in spec.get("rules") or [] if isinstance(r, dict) and r.get("host")]
    elif kind == "HTTPRoute":
        out += [h for h in spec.get("hostnames") or [] if isinstance(h, str)]
    return out


def tunnel_hosts(node: Any) -> Iterable[str]:
    if isinstance(node, dict):
        h = node.get("hostname")
        if isinstance(h, str) and h:
            yield h.lower()
        for v in node.values():
            yield from tunnel_hosts(v)
    elif isinstance(node, list):
        for v in node:
            yield from tunnel_hosts(v)


def load_docs(path: Path) -> list[dict]:
    try:
        return [d for d in yaml.safe_load_all(path.read_text()) if isinstance(d, dict)]
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return []


# --- GitOps scan ----------------------------------------------------------------------------------------------------
def app_dir(file: Path, top: Path) -> Path:
    """The nearest folder (at or above the file, below `top`) holding a kustomization.yaml: one app."""
    d = file.parent
    while d != top and top in d.parents:
        if (d / "kustomization.yaml").exists() and d.parent != top:
            return d
        d = d.parent
    return file.parent


def scan_gitops(root: str | Path, apps_dirs: Iterable[str] = ("kubernetes/apps",)) -> tuple[list[Deployment], list[dict]]:
    """Workloads per app folder, plus every Flux Kustomization (name, namespace, path, cluster)."""
    root = Path(root).expanduser()
    found: dict[str, Deployment] = {}
    for rel in apps_dirs:
        top = root / rel
        if not top.is_dir():
            continue
        for f in sorted(top.rglob("*.y*ml")):
            if f.suffix not in (".yaml", ".yml") or f.name.endswith(".sops.yaml"):
                continue
            docs = load_docs(f)
            if not docs:
                continue
            d = app_dir(f, top)
            key = str(d.relative_to(root))
            parts = d.relative_to(top).parts
            dep = found.setdefault(key, Deployment(path=key, cluster=parts[0] if len(parts) > 1 else None))
            for doc in docs:
                if doc.get("kind") == "Secret":
                    continue
                dep.images.update(walk_images(doc.get("spec") or {}))
                if doc.get("kind") == "HelmRelease" and str(doc.get("apiVersion", "")).startswith(FLUX_HR):
                    md = doc.get("metadata") or {}
                    dep.helmreleases.append((md.get("namespace") or "default", md.get("name") or ""))
                dep.hosts += [h.lower() for h in doc_hosts(doc) if h.lower() not in dep.hosts]
    flux = []
    for f in sorted(root.rglob("*.y*ml")):
        if ".git" in f.parts or f.suffix not in (".yaml", ".yml"):
            continue
        for doc in load_docs(f):
            if doc.get("kind") == "Kustomization" and str(doc.get("apiVersion", "")).startswith(FLUX_KS):
                md, spec = doc.get("metadata") or {}, doc.get("spec") or {}
                rel = f.relative_to(root).parts
                flux.append({"name": md.get("name"), "namespace": md.get("namespace") or "flux-system",
                             "path": str(spec.get("path") or "").lstrip("./").rstrip("/"),
                             "cluster": rel[1] if len(rel) > 2 and rel[0] == "clusters" else None})
    return [d for d in found.values() if d.images], flux


def internet_hosts(root: str | Path | None, files: Iterable[str]) -> set[str]:
    out: set[str] = set()
    if not root:
        return out
    for rel in files:
        for doc in load_docs(Path(root).expanduser() / rel):
            out.update(tunnel_hosts(doc))
    return out


# --- matching (pure) ------------------------------------------------------------------------------------------------
def matches(repo: str, deployment: Deployment, aliases: dict[str, list[str]] | None = None) -> bool:
    repo = repo.lower()
    wanted = {a.lower() for a in (aliases or {}).get(repo, [])}
    for img in deployment.images:
        n = image_name(img)
        if n == repo or n.startswith(repo + "-") or n in wanted:
            return True
    return False


def gitops_object(dep: Deployment, repo: str, flux: list[dict]) -> dict | None:
    """The Flux object whose Ready condition says this app is deployed: its own HelmRelease if it has one (the one
    named after the repo when there are several), else the Flux Kustomization whose path covers the app folder."""
    hrs = [h for h in dep.helmreleases if h[1]]
    if hrs:
        ns, name = next((h for h in hrs if h[1] == repo or h[1].startswith(repo)), hrs[0])
        return {"kind": "HelmRelease", "name": name, "namespace": ns, **({"context": dep.cluster} if dep.cluster else {})}
    best = None
    for k in flux:
        if k["path"] and (dep.path == k["path"] or dep.path.startswith(k["path"] + "/")):
            if best is None or len(k["path"]) > len(best["path"]):
                best = k
    if not best:
        return None
    ctx = best.get("cluster") or dep.cluster
    return {"kind": "Kustomization", "name": best["name"], "namespace": best["namespace"], **({"context": ctx} if ctx else {})}


def pick_live_url(hosts: list[str], internet: set[str], suffixes: list[str]) -> tuple[str | None, bool]:
    """(url, reachable from the internet). An internet name wins (a suffix match, or a tunnel host with the same first
    label as one of the app's hosts); else the shortest internal name."""
    labels = {h.split(".", 1)[0] for h in hosts}
    pub = [h for h in hosts if any(h.endswith(s) for s in suffixes)]
    pub += sorted(h for h in internet if h.split(".", 1)[0] in labels and h not in pub)
    if pub:
        return f"https://{pub[0]}", True
    if hosts:
        return f"https://{min(hosts, key=lambda h: (h.count('.'), len(h)))}", False
    return None, False


def candidates(repos: list[dict], deployments: list[Deployment], flux: list[dict], *, aliases=None, ignore=(),
               internet: set[str] | None = None, suffixes: list[str] | None = None,
               overrides: dict | None = None) -> list[dict]:
    """One row per repo: deployed ones first, then code-only repos; forks and archived repos only when deployed."""
    out, seen = [], set()
    ignore = {i.lower() for i in ignore}
    for r in repos:                              # owners in settings order: the first owner with that name wins
        name = r["name"].lower()
        if name in ignore or name in seen:
            continue
        seen.add(name)
        deps = [d for d in deployments if matches(name, d, aliases)]
        if not deps and (r.get("isFork") or r.get("isArchived")):
            continue
        dep = deps[0] if deps else None
        hosts = [h for d in deps for h in d.hosts]
        url, on_internet = pick_live_url(hosts, internet or set(), suffixes or [])
        ov = (overrides or {}).get(name) or {}
        if ov.get("live_url"):                   # an app outside GitOps (a Docker host behind a tunnel, a VM)
            host = re.sub(r"^https?://", "", ov["live_url"]).split("/", 1)[0].lower()
            on_internet = bool(ov.get("internet", any(host.endswith(x) for x in suffixes or []) or host in (internet or set())))
        out.append({
            "name": name, "repo": f"{r['owner']}/{r['name']}", "private": bool(r.get("isPrivate")),
            "description": (r.get("description") or "").strip()[:200], "pushed": r.get("pushedAt"),
            "deployed": bool(deps) or bool(ov.get("live_url")),
            "runs_on": ov.get("runs_on") or (dep.cluster if dep else None),
            "paths": [d.path for d in deps], "images": sorted({repository(i) for d in deps for i in d.images
                                                              if matches(name, Deployment("", None, {i}), aliases)}),
            "gitops": gitops_object(dep, name, flux) if dep else None,
            "live_url": ov.get("live_url") or url, "internet": on_internet, "idea": ov.get("idea"),
            "owner": ov.get("owner"), "image_override": ov.get("image"),
        })
    return sorted(out, key=lambda c: (not c["deployed"], c["name"]))


def record(c: dict) -> dict:
    """The registry `extra` for an imported app. Public = its code is public and it runs; Deployed = it runs (Live).
    `image` is the repository path inside its registry (the pipeline's image step), the shortest-named one when an app
    has several (shop, not shop-worker)."""
    image = c.get("image_override")
    if not image and c["images"]:
        ref = min(c["images"], key=lambda i: (len(image_name(i)), i))
        first, _, rest = ref.partition("/")
        image = rest if rest and ("." in first or ":" in first or first == "localhost") else ref
    x = {"imported": True, "idea": c.get("idea") or c["description"] or f"imported {c['repo']}",
         "deployed": c["deployed"], "final": c["deployed"] or None, "public": not c["private"] and c["deployed"], "code": "private" if c["private"] else "public",
         "runs_on": c["runs_on"], "live_url": c["live_url"], "image": image, "gitops": c["gitops"],
         "access": "internet" if c["internet"] else ("lan" if c["deployed"] else None),
         "import_source": {"paths": c["paths"], "images": c["images"]}}
    return {k: v for k, v in x.items() if v is not None}


# --- collectors (side effects) --------------------------------------------------------------------------------------
def github_repos(owners: Iterable[str], run: Callable | None = None) -> list[dict]:
    run, out = run or subprocess.run, []
    for owner in owners:
        res = run(["gh", "repo", "list", owner, "--limit", "300", "--json",
                   "name,description,isPrivate,isFork,isArchived,pushedAt"], capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(f"gh repo list {owner}: {(res.stderr or '').strip()[:200]}")
        out += [{**r, "owner": owner} for r in json.loads(res.stdout or "[]")]
    return out


def discover(settings, run: Callable | None = None) -> list[dict]:
    g = lambda k, d=None: settings.get(f"import.{k}") or d
    owners = g("github_owners") or ([settings.get("git.org")] if settings.get("git.org") else [])
    if not owners:
        raise ValueError("import.github_owners (or git.org) is not set")
    root = g("gitops_path")
    deps, flux = scan_gitops(root, g("apps_dirs", ["kubernetes/apps"])) if root else ([], [])
    return candidates(github_repos(owners, run), deps, flux, aliases=g("aliases", {}), ignore=g("ignore", []),
                      internet=internet_hosts(root, g("internet_host_files", [])), suffixes=g("internet_suffixes", []),
                      overrides=g("overrides", {}))
