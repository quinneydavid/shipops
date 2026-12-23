"""A project's status from ShipOps itself, so the agent (and the owner) never rebuild it from notes:

  - open PRs for the project in every repo it touches (its own repo; GitOps and infra PRs on shipops/<project>/...
    branches) with CI state, and whether each is waiting for the owner's "merge N"
  - the last release and the version that runs now (from the cluster when ShipOps can read it)
  - needs still pending (waiting for the owner, not automatic yet)
  - requests (open or taken) and recent ones that were finished

`shipops overview` on the VM and the project page on the dashboard show the same thing. The agent reads it at the
start of every session.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from . import requests as reqmod

GREEN = {"success", "neutral", "skipped"}
RED = {"failure", "cancelled", "timed_out", "action_required", "error", "startup_failure", "stale"}


def ci_state(checks: list[dict]) -> str:
    """Pure: passed | failed | running | none."""
    if not checks:
        return "none"
    states = {str(c.get("state", "")).lower() for c in checks}
    if states & RED:
        return "failed"
    if states <= GREEN:
        return "passed"
    return "running"


def pr_row(repo: str, pr: dict, checks: list[dict], kind: str) -> dict:
    head = pr.get("head") or {}
    ci = ci_state(checks)
    failing = [c["name"] for c in checks if str(c.get("state", "")).lower() in RED]
    return {"repo": repo, "number": pr["number"], "title": pr.get("title", "")[:120], "url": pr.get("html_url"),
            "branch": head.get("ref"), "sha": (head.get("sha") or "")[:12], "draft": bool(pr.get("draft")),
            "ci": ci, "failing": failing[:5], "kind": kind,
            "waiting_on_owner": ci == "passed" and not pr.get("draft")}


def version_of(image: str) -> str | None:
    """Pure: 'reg/x/app:1.2.3@sha256:..' -> '1.2.3'."""
    m = re.search(r":([A-Za-z0-9._-]+)(?:@sha256:[a-f0-9]+)?$", image.split("/")[-1])
    return m.group(1) if m else None


def build(project: dict, prs: list[dict], requests: list[dict], live: dict | None = None,
          now: float | None = None) -> dict[str, Any]:
    """Pure: the overview from collected facts."""
    x = project.get("extra") or {}
    rel = x.get("release") or None
    open_req = [reqmod.view(r) for r in requests if r["state"] in reqmod.OPEN]
    recent = [reqmod.view(r) for r in requests if r["state"] not in reqmod.OPEN and (now or time.time()) - r["updated"] < 7 * 86400]
    pending = list(x.get("needs_pending") or [])
    route_pr = ((x.get("routes") or {}).get("_pr") or {})
    you = []
    for p in prs:
        if p["waiting_on_owner"]:
            you.append(f"merge {p['number']}  ({p['repo']}: {p['title']})")
    for n in pending:
        you.append(f"{n.get('what')}" + (" (approve on the dashboard: stops the VM for a moment)" if n.get("how") == "downtime" else
                                       " (approve on the dashboard)" if n.get("how") == "approve" else
                                          f" ({n.get('note') or 'not automatic yet'})"))
    you += [f"request #{r['id']}: {r['what']}" for r in reqmod.for_owner(open_req)]
    return {
        "project": project["name"], "repo": project.get("repo"), "state": project.get("state"),
        "prs": prs, "release": rel, "live": live or {},
        "needs_pending": pending, "routes_pr": route_pr if route_pr.get("number") and not route_pr.get("merged") else None,
        "requests": open_req, "requests_recent": recent[:5], "needs_you": you,
        "context": x.get("context") or {},
    }


def text(ov: dict) -> str:
    """Pure: what `shipops overview` prints."""
    L = [f"{ov['project']} ({ov.get('repo') or 'no repo'}), state {ov.get('state')}"]
    L.append("")
    L.append("Open PRs:" if ov["prs"] else "Open PRs: none")
    for p in ov["prs"]:
        ci = {"passed": "CI green", "failed": f"CI RED ({', '.join(p['failing']) or 'see checks'})", "running": "CI running",
              "none": "no CI yet"}[p["ci"]]
        L.append(f"  {p['repo']}#{p['number']} {p['title']} [{ci}{', draft' if p['draft'] else ''}] head {p['sha']}  {p.get('url') or ''}")
        if p["ci"] == "failed":
            L.append(f"    failing log: shipops ci-log {p['repo']} {p['number']}")
    rel = ov.get("release")
    L.append("")
    if rel:
        L.append(f"Last release: {rel.get('version')} ({rel.get('state')})" + (f", deploy PR #{rel['pr']}" if rel.get("pr") else ""))
    else:
        L.append("Last release: none tracked")
    live = ov.get("live") or {}
    if live.get("versions"):
        L.append(f"Running now: {', '.join(live['versions'])} ({live.get('health', 'unknown')}"
                 + (f": {live['health_why']}" if live.get("health_why") else "") + ")")
    elif live.get("error"):
        L.append(f"Running now: unknown ({live['error']})")
    if ov.get("needs_pending"):
        L += ["", "Needs pending:"] + [f"  {n.get('what')} [{n.get('how')}]" + (f" - {n['note']}" if n.get("note") else "") for n in ov["needs_pending"]]
    if ov.get("routes_pr"):
        L.append(f"Routes PR waiting: {ov['routes_pr'].get('repo')}#{ov['routes_pr'].get('number')}")
    L += ["", "Requests:" if ov["requests"] else "Requests: none open"]
    L += [f"  {reqmod.line(r, ov.get('operator'))}" for r in ov["requests"]]
    if ov["requests"] and ov.get("operator"):
        L.append(f"  {reqmod.operator_text(ov['operator'])}")
    if ov.get("requests_recent"):
        L += ["Finished this week:"] + [f"  {reqmod.line(r)}" for r in ov["requests_recent"]]
    L += ["", "Waiting on the owner:" if ov["needs_you"] else "Waiting on the owner: nothing"]
    L += [f"  {y}" for y in ov["needs_you"]]
    return "\n".join(L) + "\n"


def next_command(ov: dict) -> str | None:
    """The one owner command due now (the first green PR), for the reply's last line."""
    p = next((p for p in ov["prs"] if p["waiting_on_owner"]), None)
    return f"merge {p['number']}" if p else None


# --- collector -------------------------------------------------------------------------------------------------------

def collect(settings, reg, project: dict, proj_gh, org_gh, observe_fn: Callable | None = None) -> dict[str, Any]:
    """Read the PRs (project repo + lab repos, shipops/<project>/ branches) and the live version; build the overview."""
    name = project["name"]
    full = project.get("repo") or ""
    project_repo = full.split("/")[-1] if full else None
    prs: list[dict] = []
    errors: list[str] = []
    targets = []
    if project_repo:
        targets.append((proj_gh, project_repo, "project", lambda pr: True))
    for lab in settings.get("git.lab_repos") or []:
        if lab != project_repo:
            targets.append((org_gh, lab, "lab", lambda pr, n=name: ((pr.get("head") or {}).get("ref") or "").startswith(f"shipops/{n}/")))
    for gh, repo, kind, mine in targets:
        try:
            for pr in gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?state=open&per_page=50") or []:
                if not mine(pr):
                    continue
                sha = (pr.get("head") or {}).get("sha")
                try:
                    checks = gh.checks(repo, sha) if sha else []
                except Exception:  # noqa: BLE001
                    checks = []
                prs.append(pr_row(repo, pr, checks, kind))
        except Exception as exc:  # noqa: BLE001 - one unreadable repo never hides the rest
            errors.append(f"{repo}: {str(exc)[:120]}")
    live: dict[str, Any] = {}
    if observe_fn:
        try:
            v = observe_fn()
            if v.get("ok"):
                from . import observe as obs
                imgs = sorted({i for w in v.get("workloads") or [] for i in w.get("images") or []})
                word, why = obs.health_reason(v)
                live = {"versions": sorted({f"{i.split('/')[-1].split(':')[0]} {version_of(i) or '?'}" for i in imgs}),
                        "health": word, "health_why": why}
            else:
                live = {"error": v.get("error", "")[:160]}
        except Exception as exc:  # noqa: BLE001
            live = {"error": str(exc)[:160]}
    ov = build(project, prs, reg.requests(name, limit=50), live)
    try:
        ov["operator"] = reqmod.operator_of(settings, reg)
    except Exception:  # noqa: BLE001 - the overview still answers
        pass
    ov["errors"] = errors
    return ov
