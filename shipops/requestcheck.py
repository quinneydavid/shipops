"""Checks when a project files a request (the VM's `shipops request`), before it reaches anyone.

1. What `needs:` covers is refused, with the line to add and its live status from the plan: VM infrastructure
   (KVM, vCPU / memory / disk, storage, network paths, routes, a service another project provides) is declared in
   project.yaml, never asked for.
2. Access to another project's repo is refused: using another project's work goes through needs.provides /
   needs.integrations.
3. The same ask as an open request, or one from the last 7 days, goes onto that request (a note, reopened if it was
   closed) instead of a new id. Word overlap or the same kind and target is enough.
All pure: the gate passes the request, the project row, the project's recent requests and the other project names.
"""
from __future__ import annotations

import re
from typing import Any

DUP_WINDOW = 7 * 86400
DUP_OVERLAP = 0.5

# (step names in the plan, what it is, the needs line, patterns that mean it)
COVERED = [
    (("vm.kvm",), "KVM / hardware virtualization", "runtime: {kvm: true}",
     r"\bkvm\b|/dev/kvm|nested virtuali|cpu virtuali|hardware virtuali|\bvmx\b|\bsvm\b|virtuali[sz]ation passthrough"),
    (("vm.size",), "more vCPU or memory", "runtime: {vcpu: <n>, memory_gib: <n>}",
     r"\bresize\b|\b\d+\s*v?cpus?\b|\bvcpus?\b|\b\d+\s*gi?b\s*(of\s*)?(ram|memory)\b|\bmore (ram|memory|cpu)\b"),
    (("vm.disk",), "a bigger disk", "runtime: {disk_gib: <n>}",
     r"\b(grow|bigger|larger|more)\b.{0,20}\bdisk\b|\bdisk (space|size)\b"),
    (("storage.share", "storage.nic"), "storage (NAS share, NFS)", "storage: [{name: <name>, size_gib: <n>, use: files}]",
     r"\bnas\b|\bnfs\b|\bshare on\b|\bstorage nic\b"),
    (("route",), "a route / LAN address", "route: {name: <name>, port: <port>}",
     r"\broute\b|\breverse proxy\b|\bdns name\b|\bingress\b"),
    (("connections", "connection", "service.network"), "a network path", "connections: [{allow_to: <project|host:port>, port: <port>}]",
     r"\bfirewall\b|\bopen (the )?port\b|\ballow\b.{0,40}\bport\b|\bnetwork polic"),
]
REPO_RE = r"\b(repo|repository|clone|github token|contents:\s*read|read access)\b"
STATUS = {"downtime": "waiting for the owner's approval on the dashboard (it stops the VM for a moment)",
          "approve": "waiting for the owner's approval on the dashboard",
          "manual": "waiting for the operator", "auto": "ShipOps makes it on the next tick", "done": "in place"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9./_-]{2,}", text.lower()) if w not in STOP}


STOP = {"the", "and", "for", "with", "this", "that", "from", "into", "please", "need", "needs", "project", "vm"}


def status(steps: tuple[str, ...], project: dict) -> str:
    """Live state of the matching plan step, from what the last needs run recorded."""
    x = project.get("extra") or {}
    for p in x.get("needs_pending") or []:
        if p.get("name") in steps:
            return f"{p['name']}: {STATUS.get(p.get('how'), p.get('how'))}" + (f" ({p['note']})" if p.get("note") else "")
    return "not declared in project.yaml yet: add it there (a PR); ShipOps shows the plan on the PR and makes it after the merge"


def covered(body: dict, project: dict, others: list[str]) -> str | None:
    """Pure: the refusal text when needs covers the ask, else None."""
    text = " ".join(str(body.get(k) or "") for k in ("what", "change")).lower()
    named = [o for o in others if o != project["name"] and re.search(rf"\b{re.escape(o)}\b", text)]
    if named and re.search(REPO_RE, text):
        return (f"Not filed: access to {named[0]}'s repo is not a request. To use what {named[0]} makes, {named[0]} offers "
                f"it with `needs.provides` and this project declares `needs: integrations: [{{service: {named[0]}}}]` "
                "(its own key and address, delivered by ShipOps). If you need its code, ask the owner in this chat.")
    if body.get("kind") not in ("lab-change", "storage", "network", "access"):   # feedback / other: never a needs refusal
        return None
    head = str(body.get("what") or "").lower()          # the ask itself; words in the reasoning or change don't count
    hits = []
    for steps, what, line, pat in COVERED:
        if re.search(pat, head):
            hits.append(f"- {what}: add `{line}` under needs: in project.yaml. Now: {status(steps, project)}")
    if named and re.search(r"\b(api|service|endpoint|key)\b", text):
        hits.append(f"- {named[0]}'s service: add `integrations: [{{service: {named[0]}}}]` under needs: "
                    f"(works when {named[0]} declares needs.provides)")
    if not hits:
        return None
    return ("Not filed: `needs:` in project.yaml covers this; requests are for what needs cannot express.\n" + "\n".join(hits))


def duplicate(body: dict, rows: list[dict], now: float) -> dict | None:
    """Pure: an UNFINISHED request asking the same thing (most recent first). The overlap counts against the larger
    of the two asks, so a long new report that merely touches an old short request is filed as its own request (it
    was merged into the old one and lost when that one was closed). Finished requests are never reopened by a merge."""
    mine = _words(f"{body.get('what', '')} {body.get('change', '')}")
    for r in rows:
        if r["state"] not in ("open", "taken", "waiting-owner"):
            continue
        theirs = _words(f"{r.get('what', '')} {r.get('change', '')}")
        if not mine or not theirs:
            continue
        overlap = len(mine & theirs) / max(len(mine), len(theirs))
        if overlap >= DUP_OVERLAP:
            return r
    return None


def merge_note(r: dict, body: dict) -> str:
    add = f"Asked again: {body['what']}" + (f" ({body['why'][:300]})" if body.get("why") else "") + \
        (f" Change: {str(body['change'])[:300]}" if body.get("change") else "")
    return (f"{add}\n{(r.get('note') or '').strip()}").strip()[:1000]      # the new ask first: never cut off


def check(body: dict, project: dict, rows: list[dict], others: list[str], now: float) -> dict[str, Any]:
    """{action: refuse, text} | {action: reuse, request} | {action: file}."""
    why = covered(body, project, others)
    if why:
        return {"action": "refuse", "text": why}
    dup = duplicate(body, rows, now)
    if dup:
        return {"action": "reuse", "request": dup}
    return {"action": "file"}
