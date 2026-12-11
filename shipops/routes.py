"""Route provider: a LAN route for a project, delivered as ONE PR to the GitOps repo (merge on the owner's word).

Settings (needs.route.*):
  provider: gitops-traefik
  repo: gitops                  # in git.org; ShipOps' App opens the PR
  dir: kubernetes/apps/core/infra    # the file goes here and into dir/kustomization.yaml
  namespace: infra
  domain: example.internal                # <route name>.<domain>
  entrypoint: websecure
  allow: [192.0.2.0/24, ...]          # Traefik ipAllowList (a second guard on an internal-only proxy)

  homepage: {file: path/to/homepage-config.yaml, group: Projects}   # optional: dashboard tiles in the same PR
                                     # (gethomepage services.yaml, inline in a values file or plain); one tile per
                                     # route (title/description/icon/health from the route) plus needs.links

For a this-vm project the backend is the project VM's address (ExternalName by IP); the route never adds a login
of its own (a project that wants one declares it later).
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any


def manifest(project: str, ip: str, routes: list[dict], cfg: dict) -> str:
    """Pure: Services (ExternalName by IP), the allow-list Middleware and one IngressRoute for the project."""
    ns, dom = cfg.get("namespace", "default"), cfg["domain"]
    allow = cfg.get("allow") or []
    docs = [f"# {project} (ShipOps): LAN routes to its project VM {ip}. Generated from the project's needs.route;\n"
            "# change the project's project.yaml, not this file."]
    for r in routes:
        docs.append(f"apiVersion: v1\nkind: Service\nmetadata: {{name: {project}-{r['name']}, namespace: {ns}}}\n"
                    f"spec: {{type: ExternalName, externalName: {ip}, ports: [{{name: http, port: {r['port']}, "
                    f"targetPort: {r['port']}, protocol: TCP}}]}}")
    mw = []
    if allow:
        docs.append(f"apiVersion: traefik.io/v1alpha1\nkind: Middleware\nmetadata: {{name: {project}-lan-only, namespace: {ns}}}\n"
                    "spec:\n  ipAllowList:\n    sourceRange:\n" + "".join(f"      - {c}\n" for c in allow).rstrip("\n"))
        mw = [f"{project}-lan-only"]
    rules = "".join(f"    - match: Host(`{r['name']}.{dom}`)\n      kind: Rule\n"
                    + (f"      middlewares: [{', '.join('{name: ' + m + '}' for m in mw)}]\n" if mw else "")
                    + f"      services: [{{name: {project}-{r['name']}, port: {r['port']}}}]\n" for r in routes)
    docs.append(f"apiVersion: traefik.io/v1alpha1\nkind: IngressRoute\nmetadata: {{name: {project}, namespace: {ns}}}\n"
                f"spec:\n  entryPoints: [{cfg.get('entrypoint', 'websecure')}]\n  routes:\n{rules}  tls: {{}}")
    return "\n---\n".join(docs) + "\n"


def tiles(project: str, routes: list[dict], links: list[dict], domain: str, about: str = "", host: str = "") -> list[dict]:
    """Pure: dashboard tiles {title, href, description, icon, monitor} for a project's routes and links."""
    out = []
    for r in routes:
        if r.get("homepage", True) is False:
            continue
        t, href = r.get("tile") or {}, f"https://{r['name']}.{domain}"
        out.append({"title": t.get("title") or f"{project} {r['name']}".replace("-", " ").title(), "href": href,
                    "description": t.get("description") or about or f"{project} ({r['name']})",
                    "icon": t.get("icon") or "mdi-application", "monitor": href + t["health"] if t.get("health", "").startswith("/") else href})
    for ln in links:
        url = ln.get("url") or (f"{ln.get('scheme', 'http')}://{host}:{ln['port']}/{ln.get('path', '').lstrip('/')}".rstrip("/")
                                if host else None)
        if not url:
            continue
        out.append({"title": ln["title"], "href": url, "description": ln.get("description") or about or project,
                    "icon": ln.get("icon") or "mdi-link-variant", "monitor": None})
    return out


def _q(v: str) -> str:
    return v if re.fullmatch(r"[A-Za-z0-9 ./:_()+,-]*", v) and not v.startswith(("-", " ")) and ": " not in v else json.dumps(v)


def add_tiles(text: str, group: str, items: list[dict]) -> str:
    """Pure: add tiles (by title, once) to `group` in a gethomepage services list - plain, or inline under a
    `services.yaml: |` key. The group is created as the first group when missing. Existing tiles are left alone."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if re.match(r"^\s*services\.yaml:\s*\|", l)), None)
    lo = start + 1 if start is not None else 0
    first = next((i for i in range(lo, len(lines)) if re.match(r"^\s*- [^:]+:\s*$", lines[i])), None)
    if first is None:
        raise ValueError("no services group found in the dashboard file")
    gind = len(lines[first]) - len(lines[first].lstrip())
    gi = next((i for i in range(lo, len(lines)) if lines[i] == " " * gind + f"- {group}:"), None)
    if gi is None:
        lines.insert(first, " " * gind + f"- {group}:"); gi = first
    end = gi + 1                                   # end of this group: next line at group indent or less (non-empty)
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > gind):
        end += 1
    while end > gi + 1 and not lines[end - 1].strip():
        end -= 1
    have = {re.sub(r"^\s*- (.*):\s*$", r"\1", l) for l in lines[gi + 1:end] if re.match(r"^\s*- [^:]+:\s*$", l)}
    t, f = " " * (gind + 2), " " * (gind + 6)
    new = []
    for it in items:
        if it["title"] in have:
            continue
        new += [f"{t}- {it['title']}:", f"{f}icon: {_q(it['icon'])}", f"{f}href: {_q(it['href'])}",
                f"{f}description: {_q(it['description'])}"] + ([f"{f}siteMonitor: {_q(it['monitor'])}"] if it.get("monitor") else [])
    lines[end:end] = new
    return "\n".join(lines)


def add_to_kustomization(text: str, filename: str) -> str:
    """Pure: add `- filename` to the resources list once."""
    if f"- {filename}" in text:
        return text
    lines = text.rstrip("\n").split("\n")
    idx = max((i for i, l in enumerate(lines) if l.strip().startswith("- ")), default=len(lines) - 1)
    lines.insert(idx + 1, f"  - {filename}")
    return "\n".join(lines) + "\n"


def vm_host(settings, project: str, ip: str) -> str:
    """How a person reaches the project VM: its DNS name when ShipOps keeps DNS names, else its address."""
    d = settings.get("dns") or {}
    return f"{project}.{d.get('domain', 'lan')}" if d.get("provider") else ip


def open_pr(gh, settings, project: str, ip: str, routes: list[dict], links: list[dict] | None = None,
            about: str = "", write_routes: bool = True) -> dict[str, Any]:
    """Branch, file, kustomization entry and PR in the GitOps repo through the App. Returns {"pr": url, "number"}."""
    cfg = settings.get("needs.route") or {}
    repo, d = cfg["repo"], cfg["dir"].rstrip("/")
    fname = f"shipops-{project}.yaml"
    base = gh.branch_sha(repo, "main")
    branch = f"shipops/{project}/routes"
    try:
        gh.api("POST", f"/repos/{gh.org}/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    except Exception:  # noqa: BLE001 - the branch exists from an earlier run: reuse it
        pass

    def put(path: str, content: str, message: str) -> None:
        cur = None
        try:
            cur = gh.api("GET", f"/repos/{gh.org}/{repo}/contents/{path}?ref={branch}")
        except Exception:  # noqa: BLE001 - new file
            pass
        if cur and cur.get("content") and base64.b64decode(cur["content"]).decode(errors="replace") == content:
            return                                  # unchanged (e.g. routes merged earlier, only tiles are new)
        body = {"message": message, "branch": branch, "content": base64.b64encode(content.encode()).decode()}
        if cur and cur.get("sha"):
            body["sha"] = cur["sha"]
        gh.api("PUT", f"/repos/{gh.org}/{repo}/contents/{path}", body)

    if write_routes:                      # False: the routes exist already (merged earlier); only tiles are new
        put(f"{d}/{fname}", manifest(project, ip, routes, cfg), f"{project}: LAN routes (ShipOps, from needs.route)")
        kust = gh.file(repo, f"{d}/kustomization.yaml", branch) or ""
        new = add_to_kustomization(kust, fname)
        if new != kust:
            put(f"{d}/kustomization.yaml", new, f"{project}: add {fname}")
    hp, tiled = cfg.get("homepage") or {}, []
    if hp.get("file"):
        items = tiles(project, routes, links or [], cfg["domain"], about, vm_host(settings, project, ip))
        cur = gh.file(repo, hp["file"], branch) or ""
        if items and cur:
            upd = add_tiles(cur, hp.get("group", "Projects"), items)
            if upd != cur:
                put(hp["file"], upd, f"{project}: dashboard tiles (ShipOps)")
                tiled = [i["title"] for i in items]
    hosts = ", ".join(f"`{r['name']}.{cfg['domain']}`" for r in routes)
    try:
        pr = gh.api("POST", f"/repos/{gh.org}/{repo}/pulls", {
            "title": f"{project}: " + ("LAN routes (" + ", ".join(r["name"] for r in routes) + ")" if routes and write_routes else "dashboard tiles"), "head": branch, "base": "main",
            "body": (f"LAN routes for the ShipOps project **{project}**, from its `needs.route`: {hosts} -> {ip}.\n\n" if write_routes
                     else f"Dashboard tiles for the ShipOps project **{project}** (its routes exist already).\n\n")
                    + (f"Dashboard tiles: {', '.join(tiled)}.\n\n" if tiled else "")
                    + "Generated by ShipOps; merge on your word (\"merge <number>\")."})
    except Exception:  # noqa: BLE001 - a PR for this branch is already open
        prs = gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?head={gh.org}:{branch}&state=open")
        pr = prs[0] if prs else {}
    return {"pr": pr.get("html_url"), "number": pr.get("number"), "repo": repo, "file": f"{d}/{fname}", "tiles": tiled}
