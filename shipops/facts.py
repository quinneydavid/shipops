"""A project's lab facts: what its agent needs to know about where the app lives, generated from ShipOps' own
knowledge instead of dug out of other repos or guessed. Served by the gate (`facts`) and kept current on the VM as
~/.config/shipops/facts.md (outside the repo, never committed).

  - the project: name, repo, where it runs, live URL, VM name and address
  - Kubernetes: cluster, namespaces, the in-cluster DNS name of each of its Services, its route hosts, Flux objects
  - images: where the lab build puts them (release.build.registry/<name>), the image each workload runs now
  - shared services it may use, from settings `facts.services` plus what ShipOps knows itself (AI gateway, registry)
  - how others reach the app: its route hosts, or the VM name plus the ports from needs

Settings:
  facts:
    cluster_domain: cluster.local
    services:                      # shared lab services, as the agent should address them
      - {name: AI gateway, url: https://llm.example.org/v1, note: OpenAI-compatible; key in ~/.config/shipops/llm.env}
      - {name: S3, url: http://s3.example.internal:9000, from: [k8s, vm]}
    clusters:                      # per cluster: how its apps are reached
      core: {route_domain: example.internal, note: internal only}
"""
from __future__ import annotations

import time
from typing import Any

from .scope import Scope
from . import buildq


def _full_repo(settings) -> str | None:
    from .scope import gitops_repo
    r = gitops_repo(settings)
    return f"{settings.get('git.org')}/{r}" if r and "/" not in r and settings.get("git.org") else r


def build(settings, project: dict, sc: Scope | None, now: float | None = None) -> dict[str, Any]:
    """Pure (settings + registry row + scope): the facts as data."""
    x = project.get("extra") or {}
    name = project["name"]
    get = settings.get
    domain = get("dns.domain")
    vm_name = f"{name}.{domain}" if domain and project.get("ip") else None
    cdom = get("facts.cluster_domain", "cluster.local")
    reg_base = (get("release.build.registry") or "").rstrip("/")
    try:
        from . import release
        images = [i.name for i in release.parse_spec(None, x.get("image")).images]
    except Exception:  # noqa: BLE001
        images = []
    services = list(get("facts.services") or [])
    if get("llm.base_url") and not any(s.get("url") == get("llm.base_url") for s in services):
        services.insert(0, {"name": "AI gateway (LiteLLM, OpenAI-compatible)", "url": get("llm.base_url"),
                            "note": "this project's own key: ~/.config/shipops/llm.env (allowed models only)"})
    if reg_base and not any(str(s.get("url", "")).rstrip("/") == reg_base for s in services):
        services.append({"name": "lab container registry (lab build pushes here)", "url": reg_base})
    for svc, rec in sorted((x.get("services") or {}).items()):
        services.append({"name": f"{svc} (from {rec.get('provider')})", "url": rec.get("url"),
                         "note": f"your key: {rec.get('env_file')} ({', '.join(rec.get('env') or [])})"})
    k8s: dict[str, Any] = {}
    if sc and (sc.paths or sc.namespaces):
        cl = (get("facts.clusters") or {}).get(sc.cluster or "", {})
        k8s = {
            "cluster": sc.cluster, "clusters": sc.clusters, "gitops_repo": _full_repo(settings),
            "folders": sc.paths, "may_create": [p + "/" for p in sc.new_paths],
            "namespaces": [{"name": n, "own": n in sc.exclusive} for n in sc.namespaces],
            "services": [{"name": s["name"], "dns": f"{s['name']}.{s['namespace']}.svc.{cdom}", "ports": s.get("ports") or []}
                         for s in sc.services],
            "routes": [f"https://{h}" for h in sc.hosts],
            "flux": [f"Kustomization {k['namespace']}/{k['name']} ({k['path']})" for k in sc.kustomizations] +
                    [f"HelmRelease {h['namespace']}/{h['name']}" for h in sc.helmreleases],
            "images_running": sc.images,
            "cluster_note": cl.get("note"), "route_domain": cl.get("route_domain"),
        }
    elif sc:
        k8s = {"folders": [], "may_create": [p + "/" for p in sc.new_paths],
               "gitops_repo": _full_repo(settings)}
    reached = [f"https://{h}" for h in (sc.hosts if sc else [])]
    if not reached and x.get("live_url"):
        reached = [x["live_url"]]
    if vm_name:
        ports: list[str] = []                         # route + link ports from what ShipOps made
        for kind, key, spec in x.get("needs_made") or []:
            d = dict((a, b) for a, b in spec)
            if kind == "route" and d.get("port"):
                ports.append(str(d["port"]))
            if kind == "link" and d.get("port"):
                ports.append(str(d["port"]))
        reached += [f"{vm_name}:{p}" for p in sorted(set(ports))]
    return {
        "project": name, "repo": project.get("repo"),
        # where it runs: what ShipOps recorded, else what the GitOps repo shows (its own namespaces on a cluster)
        "runs_on": x.get("runs_on") or project.get("runs_on") or
                   (f"{sc.cluster} (Kubernetes, namespace {', '.join(n for n in sc.namespaces if n in sc.exclusive) or (name if name in sc.namespaces else sc.namespaces[0])})"
                    if sc and sc.cluster and sc.namespaces else None),
        "live_url": x.get("live_url") or (f"https://{sc.hosts[0]}" if sc and sc.hosts else None), "vm": {"name": vm_name, "address": project.get("ip")} if project.get("ip") else None,
        "kubernetes": k8s,
        "images": {"registry": reg_base or None, "lab_images": [f"{reg_base}/{i}" for i in images] if reg_base else images},
        "reached_at": reached, "services": services, "gpu": x.get("gpu"),
        "ai_models": (x.get("llm") or {}).get("models") or [],
        "builders": {n: b["kind"] for n, b in buildq.builders(settings).items()},
        "generated": time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(now or time.time())),
    }


def markdown(f: dict) -> str:
    """Pure: the facts as the file the agent reads."""
    L = [f"# Lab facts for {f['project']}", "",
         f"Generated by ShipOps {f['generated']}. Current, unlike notes: trust this over memory or other repos. "
         "Refresh: `shipops facts`.", ""]
    L += ["## The project", f"- repo: {f.get('repo') or '-'}", f"- runs on: {f.get('runs_on') or 'not deployed yet'}",
          f"- live URL: {f.get('live_url') or '-'}"]
    if f.get("vm"):
        L.append(f"- this VM: {f['vm'].get('name') or '-'} ({f['vm'].get('address')})")
    k = f.get("kubernetes") or {}
    if k:
        L += ["", "## Kubernetes", f"- GitOps repo: {k.get('gitops_repo') or '-'} (change it with `shipops gitops-pr <topic>`)"]
        if k.get("cluster"):
            L.append(f"- cluster: {', '.join(k.get('clusters') or [k['cluster']])}" + (f" ({k['cluster_note']})" if k.get("cluster_note") else ""))
        L.append(f"- your folders: {', '.join(k.get('folders') or []) or '(none yet)'}; you may create: {', '.join(k.get('may_create') or [])}")
        if k.get("namespaces"):
            L.append("- namespaces: " + ", ".join(f"{n['name']} ({'yours' if n['own'] else 'shared: your workloads only'})" for n in k["namespaces"]))
        for s in k.get("services") or []:
            L.append(f"- service {s['name']}: {s['dns']}" + (f" ports {', '.join(map(str, s['ports']))}" if s.get("ports") else "")
                     + " (in-cluster only)")
        if k.get("routes"):
            L.append(f"- routes: {', '.join(k['routes'])}")
        if k.get("flux"):
            L.append(f"- Flux: {'; '.join(k['flux'])}")
        if k.get("images_running"):
            L.append(f"- images in the manifests now: {', '.join(k['images_running'])}")
    im = f.get("images") or {}
    L += ["", "## Images", f"- lab registry: {im.get('registry') or '(not set)'}; the lab build pushes "
          f"{', '.join(im.get('lab_images') or []) or '<registry>/<image>'} from a release tag (\"release X.Y.Z\"). Never push there yourself."]
    if f.get("builders"):
        L += ["", "## Builders", "- " + ", ".join(f"{n} ({k})" for n, k in f["builders"].items()) +
              ": `shipops build <target> --ref <ref> [--check|--upload]` with the target in project.yaml builds:"]
    if f.get("ai_models"):
        L += ["", "## AI models", f"- your AI key allows: {', '.join(f['ai_models'])} (OpenAI-compatible, ~/.config/shipops/llm.env)"]
    g = f.get("gpu")
    if g:
        L += ["", "## GPU slot", f"- priorityClassName: {g.get('priority_class')}" + (f", runtimeClassName: {g['runtime_class']}" if g.get("runtime_class") else ""),
              f"- resources.limits: {{{g.get('resource')}: {g.get('count')}}}" + ("; on demand: scale to zero when idle" if g.get("on_demand") else "")]
        if g.get("note"):
            L.append(f"- {g['note']}")
    if f.get("reached_at"):
        L += ["", "## How others reach the app", *[f"- {r}" for r in f["reached_at"]]]
    if f.get("services"):
        L += ["", "## Shared services you may use"]
        for s in f["services"]:
            L.append(f"- {s.get('name')}: {s.get('url') or s.get('host') or ''}" + (f" ({s['note']})" if s.get("note") else "")
                     + (f" [from: {', '.join(s['from'])}]" if s.get("from") else ""))
    L += ["", "Anything missing or wrong here: say so in a `shipops request`, do not guess."]
    return "\n".join(L) + "\n"
