"""A project's footprint in the GitOps repo: which folders are its own, on which cluster, in which namespaces, which
workloads, services, routes and Flux objects. One answer used by the gate's GitOps PRs (what a project may change),
the read-only cluster view (what it may see) and the lab facts (what it is told).

Where the answer comes from, first match wins:
  1. settings `projects.<name>.scope: {paths: [...], namespaces: [...], workloads: [...], cluster: ...}`
  2. the folders recorded when the app was imported (registry extra.import_source.paths)
  3. the folders of the GitOps repo that reference the project's images
  4. nothing yet: a new app gets its folder from `gitops.project_paths` the first time it opens a GitOps PR

A folder is an app folder: the nearest folder holding a kustomization.yaml below `<apps_dir>/<cluster>/`.
A namespace is the project's own (`exclusive`) when every workload of that namespace in the repo lives in the project's
folders; in a shared namespace the project only sees its own workloads.

Pure functions over {path: text} (the GitOps repo's YAML files); the collector downloads one tarball.
"""
from __future__ import annotations

import fnmatch
import posixpath
import time
from dataclasses import dataclass, field, asdict
from typing import Any

import yaml

from .importer import FLUX_HR, FLUX_KS, doc_hosts, image_name, walk_images

WORKLOAD_KINDS = ("Deployment", "StatefulSet", "DaemonSet", "CronJob", "Job")
DEFAULT_PROJECT_PATHS = ["kubernetes/apps/*/{project}", "kubernetes/apps/*/*/{project}"]
CACHE_S = 600
GITOPS_PREFIXES = ("kubernetes/", "platform/", "clusters/")


@dataclass
class Scope:
    project: str
    paths: list[str] = field(default_factory=list)           # app folders (no trailing slash)
    cluster: str | None = None
    clusters: list[str] = field(default_factory=list)
    namespaces: list[str] = field(default_factory=list)
    exclusive: list[str] = field(default_factory=list)       # namespaces that hold nothing else
    workloads: list[dict] = field(default_factory=list)      # {kind, name, namespace}
    helmreleases: list[dict] = field(default_factory=list)   # {name, namespace, target}
    kustomizations: list[dict] = field(default_factory=list) # Flux: {name, namespace, path}
    services: list[dict] = field(default_factory=list)       # {name, namespace, ports}
    hosts: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    new_paths: list[str] = field(default_factory=list)       # patterns for folders it may create
    source: str = "none"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Scope":
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__})

    def names(self) -> set[str]:
        """Workload names (incl. Helm release names) the project owns: pods/events are matched against these."""
        return {w["name"] for w in self.workloads} | {h["name"] for h in self.helmreleases}

    def owns_object(self, namespace: str, name: str) -> bool:
        """Pure: is this pod/event object the project's? Exclusive namespace: everything in it. Shared: names that are
        a workload name or start with '<workload>-' (pods of Deployments/StatefulSets/Jobs, Helm-named objects)."""
        if namespace not in self.namespaces:
            return False
        if namespace in self.exclusive:
            return True
        return any(name == n or name.startswith(n + "-") for n in self.names())


def _docs(text: str) -> list[dict]:
    try:
        return [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]
    except yaml.YAMLError:
        return []


def app_dir(path: str, files: dict[str, str], apps_dirs: tuple[str, ...]) -> str | None:
    """Pure: the app folder of a file: nearest folder with a kustomization.yaml, at least two levels below the
    apps dir (<apps_dir>/<cluster>/<app...>). None when the file is not under an apps dir."""
    top = next((a.rstrip("/") for a in apps_dirs if path.startswith(a.rstrip("/") + "/")), None)
    if not top:
        return None
    d = posixpath.dirname(path)
    while d.startswith(top + "/") and d.count("/") > top.count("/") + 1:
        if f"{d}/kustomization.yaml" in files:
            return d
        d = posixpath.dirname(d)
    return posixpath.dirname(path) if posixpath.dirname(path).count("/") > top.count("/") + 1 else None


def cluster_of(path: str, apps_dirs: tuple[str, ...]) -> str | None:
    for a in apps_dirs:
        a = a.rstrip("/")
        if path.startswith(a + "/"):
            rest = path[len(a) + 1:].split("/")
            return rest[0] if len(rest) > 1 else None
    return None


def _inside(path: str, folders: list[str]) -> bool:
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in folders)


def folders_with_images(files: dict[str, str], images: list[str], apps_dirs: tuple[str, ...]) -> list[str]:
    """Pure: app folders whose manifests run one of these images (by last path part, like the import)."""
    want = {image_name(i) for i in images if i}
    out = []
    for path, text in files.items():
        if not want or not path.endswith((".yaml", ".yml")):
            continue
        for doc in _docs(text):
            if doc.get("kind") == "Secret":
                continue
            if any(image_name(i) in want for i in walk_images(doc.get("spec") or {})):
                d = app_dir(path, files, apps_dirs)
                if d and d not in out:
                    out.append(d)
                break
    return sorted(out)


def derive(project: str, files: dict[str, str], paths: list[str], *, apps_dirs: tuple[str, ...] = ("kubernetes/apps",),
           new_paths: list[str] | None = None, override: dict | None = None, source: str = "gitops") -> Scope:
    """Pure: the full scope for these app folders, read from the repo files."""
    ov = override or {}
    paths = sorted({p.rstrip("/") for p in (ov.get("paths") or paths)})
    sc = Scope(project=project, paths=paths, source="settings" if ov.get("paths") else source,
               new_paths=[p.format(project=project) for p in (new_paths or DEFAULT_PROJECT_PATHS)])
    ns_all: dict[str, set[str]] = {}         # namespace -> folders with workloads in it (whole repo)
    folder_ns: dict[str, str] = {}           # folder -> kustomization `namespace:` override
    for path, text in files.items():
        if posixpath.basename(path) == "kustomization.yaml":
            for doc in _docs(text):
                if doc.get("namespace") and doc.get("kind", "Kustomization") == "Kustomization" and "apiVersion" in doc \
                        and str(doc["apiVersion"]).startswith("kustomize.config"):
                    folder_ns[posixpath.dirname(path)] = str(doc["namespace"])
    for path, text in sorted(files.items()):
        if not path.endswith((".yaml", ".yml")) or path.endswith(".sops.yaml"):
            continue
        folder = app_dir(path, files, apps_dirs)
        mine = _inside(path, paths)
        for doc in _docs(text):
            kind, md, spec = doc.get("kind"), doc.get("metadata") or {}, doc.get("spec") or {}
            if not isinstance(md, dict):
                continue
            ns = md.get("namespace") or next((v for f, v in folder_ns.items() if _inside(path, [f])), None)
            if kind == "Kustomization" and str(doc.get("apiVersion", "")).startswith(FLUX_KS):
                kpath = str(spec.get("path") or "").lstrip("./").rstrip("/")
                if kpath and any(p == kpath or p.startswith(kpath + "/") for p in paths):
                    sc.kustomizations.append({"name": md.get("name"), "namespace": md.get("namespace") or "flux-system",
                                              "path": kpath})
                continue
            if kind in WORKLOAD_KINDS or (kind == "HelmRelease" and str(doc.get("apiVersion", "")).startswith(FLUX_HR)):
                target = spec.get("targetNamespace") or ns if kind == "HelmRelease" else ns
                if target and folder:
                    ns_all.setdefault(target, set()).add(folder)
            if not mine:
                continue
            if kind in WORKLOAD_KINDS and md.get("name"):
                sc.workloads.append({"kind": kind, "name": md["name"], "namespace": ns})
            elif kind == "HelmRelease" and md.get("name"):
                sc.helmreleases.append({"name": md["name"], "namespace": md.get("namespace") or ns,
                                        "target": spec.get("targetNamespace") or md.get("namespace") or ns})
            elif kind == "Service" and md.get("name"):
                sc.services.append({"name": md["name"], "namespace": ns,
                                    "ports": [p.get("port") for p in spec.get("ports") or [] if isinstance(p, dict)]})
            elif kind == "Namespace" and md.get("name"):
                ns_all.setdefault(md["name"], set())
                if md["name"] not in sc.namespaces:
                    sc.namespaces.append(md["name"])
            if ns and kind not in ("Namespace",) and ns not in sc.namespaces:
                sc.namespaces.append(ns)
            for h in doc_hosts(doc):
                if h.lower() not in sc.hosts:
                    sc.hosts.append(h.lower())
            for img in walk_images(spec):
                if img not in sc.images:
                    sc.images.append(img)
    if ov.get("namespaces"):
        sc.namespaces = list(ov["namespaces"])
    if ov.get("workloads"):
        sc.workloads += [{"kind": "Deployment", "name": w, "namespace": None} if isinstance(w, str) else w
                         for w in ov["workloads"]]
    sc.namespaces = sorted(set(sc.namespaces))
    # own = every workload folder of that namespace is inside the project's folders (subfolders too, e.g. <app>/tv)
    sc.exclusive = sorted(ns for ns in sc.namespaces if all(_inside(f, paths) for f in ns_all.get(ns, set())))
    sc.clusters = sorted({c for c in (cluster_of(p, apps_dirs) for p in paths) if c})
    sc.cluster = ov.get("cluster") or (sc.clusters[0] if sc.clusters else None)
    if ov.get("cluster") and ov["cluster"] not in sc.clusters:
        sc.clusters.append(ov["cluster"])
    return sc


# --- what a GitOps change may touch ---------------------------------------------------------------------------------

def may_create(path: str, sc: Scope, files: dict[str, str]) -> bool:
    """Pure: a path under a new folder the project may create (gitops.project_paths), as long as that folder does not
    exist yet in the repo (an existing folder that happens to match the pattern may be someone else's)."""
    for pat in sc.new_paths:
        depth = pat.count("/") + 1
        parts = path.split("/")
        if len(parts) <= depth:
            continue
        folder = "/".join(parts[:depth])
        if fnmatch.fnmatchcase(folder, pat) and not any(f.startswith(folder + "/") for f in files):
            return True
    return False


def allowed(path: str, sc: Scope, files: dict[str, str]) -> bool:
    return _inside(path, sc.paths) or may_create(path, sc, files)


# --- collector -------------------------------------------------------------------------------------------------------

def gitops_repo(settings) -> str | None:
    return settings.get("gitops.repo") or settings.get("release.deploy_repo") or settings.get("needs.route.repo")


def compute(settings, project: dict, files: dict[str, str]) -> Scope:
    name, x = project["name"], project.get("extra") or {}
    apps_dirs = tuple(settings.get("import.apps_dirs") or ["kubernetes/apps"])
    ov = (settings.get(f"projects.{name}.scope") or {}) if settings else {}
    paths, source = list(ov.get("paths") or []), "settings"
    if not paths:
        paths, source = [p for p in (x.get("import_source") or {}).get("paths") or [] if any(f.startswith(p.rstrip("/") + "/") for f in files)], "import"
    if not paths:
        imgs = list((x.get("import_source") or {}).get("images") or []) + ([x["image"]] if x.get("image") else []) + [name]
        paths, source = folders_with_images(files, imgs, apps_dirs), "images"
    if not paths:
        paths, source = [p for p in x.get("gitops_paths") or [] if any(f.startswith(p + "/") for f in files)], "created"
    return derive(name, files, paths, apps_dirs=apps_dirs, new_paths=settings.get("gitops.project_paths"),
                  override=ov, source=source if paths else "none")


def load(settings, reg, project: dict, gh, refresh: bool = False, files: dict[str, str] | None = None) -> Scope:
    """The project's scope, cached in the registry for CACHE_S (the GitOps tarball is one download)."""
    x = project.get("extra") or {}
    cached = x.get("scope_cache") or {}
    if not refresh and files is None and cached.get("at", 0) > time.time() - CACHE_S and cached.get("scope"):
        return Scope.from_dict(cached["scope"])
    if files is None:
        from . import release
        files = release.repo_yaml_files(gh, gitops_repo(settings), "main", prefixes=GITOPS_PREFIXES)
    sc = compute(settings, project, files)
    reg.update(project["name"], extra={"scope_cache": {"at": time.time(), "scope": sc.to_dict()}})
    return sc


def describe(sc: Scope) -> list[str]:
    """Pure: short lines for humans."""
    out = [f"folders: {', '.join(sc.paths) or '(none yet)'}  (from {sc.source})"]
    if sc.cluster:
        out.append(f"cluster: {', '.join(sc.clusters) or sc.cluster}")
    if sc.namespaces:
        out.append("namespaces: " + ", ".join(f"{n}{' (own)' if n in sc.exclusive else ' (shared: own workloads only)'}"
                                              for n in sc.namespaces))
    if sc.workloads or sc.helmreleases:
        out.append("workloads: " + ", ".join(sorted({f"{w['kind']}/{w['name']}" for w in sc.workloads} |
                                                    {f"HelmRelease/{h['name']}" for h in sc.helmreleases})))
    out.append("may create: " + ", ".join(p + "/" for p in sc.new_paths))
    return out


def dig(d: Any, *keys: str) -> Any:
    for k in keys:
        d = (d or {}).get(k) if isinstance(d, dict) else None
    return d
