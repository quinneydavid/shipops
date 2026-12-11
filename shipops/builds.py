"""The Builds page: every project's lab releases (tag -> build -> deploy PR -> live), the ones under way first, then
the recent ones with how long each step took and why a failed one failed; and the VM golden images.

Data: the release record ShipOps keeps per project (extra.release, advanced by the tick and the gate) and its history
(extra.release_history, kept by Registry.update). No cluster reads here: the page shows what ShipOps knows.
"""
from __future__ import annotations

from typing import Any

from . import release as rl
from .registry import remember_release

ACTIVE = ("tagged", "build-pr", "building", "built", "pr-open", "merged")
STEPS = ("tag", "build", "deploy PR", "live")
STEP_OF = {"tagged": 1, "build-pr": 1, "building": 1, "built": 2, "pr-open": 2, "merged": 3, "deployed": 4, "live": 4,
           "stuck": 3}
WAIT = {"tagged": "waiting for the lab build to start", "build-pr": "the owner merges the build PR",
        "building": "building in the lab build service", "built": "ShipOps opens the deploy PR",
        "pr-open": "the owner merges the deploy PR", "merged": "rolling out"}


def _span(a: float | None, b: float | None) -> int | None:
    return int(b - a) if a and b and b >= a else None


def entry(project: str, rel: dict, now: float) -> dict[str, Any]:
    """Pure: one release as the page shows it."""
    st = rel.get("state") or "?"
    t0 = rel.get("t_tagged")
    end = rel.get("t_live") or rel.get("t_deployed") or rel.get("t_failed")
    built_at = rel.get("t_built")
    failed_step = {"tag": 0, "build": 1, "deploy PR": 2}.get(rel.get("failed_at") or "", 3) if st == "failed" else None
    return {
        "project": project, "version": rel.get("version"), "sha": (rel.get("sha") or "")[:7], "state": st,
        "active": st in ACTIVE, "step": failed_step if failed_step is not None else STEP_OF.get(st, 0), "failed": st == "failed",
        "failed_at": rel.get("failed_at"), "error": (rel.get("error") or "")[:300] or None,
        "waiting_on": WAIT.get(st), "next": rl.next_command(rel) if st in ACTIVE else None,
        "images": [{"image": (b.get("image") or "").rsplit("/", 1)[-1], "digest": (b.get("digest") or "")[:19]}
                   for b in rel.get("built") or []],
        "buildruns": list(rel.get("buildruns") or []),
        "pr": rel.get("pr"), "build_pr": rel.get("build_pr"), "deploy_repo": rel.get("deploy_repo"),
        "started": t0, "ended": end,
        "build_s": _span(rel.get("t_building") or t0, built_at),
        "total_s": _span(t0, end) if end else _span(t0, now) if st in ACTIVE else None,
        "live_by": rel.get("live_by"),
    }


def vm_view(projects: list[dict]) -> list[dict[str, Any]]:
    """Pure: projects that build on their own VM (adopted): their release tags and newest dist/ entries, newest tag first."""
    out = []
    for p in projects:
        vb = (p.get("extra") or {}).get("vm_builds") or {}
        tags, arts = list(vb.get("tags") or []), list(vb.get("artifacts") or [])
        if not tags and not arts:
            continue
        out.append({"project": p["name"], "latest": tags[0] if tags else None, "earlier": tags[1:6], "artifacts": arts[:5],
                    "seen": (p.get("extra") or {}).get("vm_builds_at")})
    out.sort(key=lambda r: -max((r["latest"] or {}).get("t") or 0, max((a.get("t") or 0 for a in r["artifacts"]), default=0)))
    return out


def view(projects: list[dict], images: list[dict], now: float, recent: int = 30) -> dict[str, Any]:
    """Pure: the Builds page from registry rows (projects with extra) and golden images."""
    rows = []
    for p in projects:
        x = p.get("extra") or {}
        hist = list(x.get("release_history") or [])
        if x.get("release"):                       # releases from before the history existed show too
            hist = remember_release(hist, x["release"])
        rows += [entry(p["name"], r, now) for r in hist]
    rows.sort(key=lambda r: -(r["started"] or 0))
    active = [r for r in rows if r["active"]]
    done = [r for r in rows if not r["active"]][:recent]
    finished = [r for r in done if r["state"] in ("live", "deployed", "failed")]
    imgs = [{"name": i.get("name"), "state": i.get("state"), "created": i.get("created"), "critical": i.get("critical"),
             "high": i.get("high"), "smoke_ok": bool(i.get("smoke_ok"))} for i in images[:10]]
    return {
        "active": active, "recent": done, "images": imgs, "steps": list(STEPS), "vm": vm_view(projects),
        "summary": {"under_way": len(active), "failed_recently": sum(1 for r in finished[:10] if r["failed"]),
                    "last_ok": next((r for r in finished if not r["failed"]), None)},
    }


def demo(now: float) -> dict[str, Any]:
    """Sample data for the demo dashboard (labelled DEMO there)."""
    h = 3600
    rows = [
        {"name": "blog", "extra": {"release": {"version": "1.4.0", "sha": "a1b2c3d4", "state": "building", "t_tagged": now - 240,
                                               "t_building": now - 200, "buildruns": ["blog-1-4-0-x7k2"]}}},
        {"name": "shop", "extra": {"release": {"version": "2.1.0", "sha": "d4e5f6a7", "state": "pr-open", "t_tagged": now - 900,
                                               "t_built": now - 600, "pr": 812, "deploy_repo": "gitops",
                                               "built": [{"image": "registry.example/apps/shop", "digest": "sha256:3f9a0c1e2b4d"}]},
                                   "release_history": [
            {"version": "2.0.1", "sha": "99aa88bb", "state": "live", "t_tagged": now - 26 * h, "t_built": now - 26 * h + 300,
             "t_live": now - 26 * h + 900, "built": [{"image": "registry.example/apps/shop", "digest": "sha256:77e1d2c3b4a5"}]},
            {"version": "2.0.0", "sha": "11cc22dd", "state": "failed", "failed_at": "build", "t_tagged": now - 50 * h,
             "t_failed": now - 50 * h + 200, "error": "BuildRun shop-2-0-0-q8: step-build-and-push failed: npm ci exited 1"}]}},
        {"name": "notes", "extra": {"release": {"version": "0.9.2", "sha": "5566eeff", "state": "live", "t_tagged": now - 5 * h,
                                                "t_building": now - 5 * h + 30, "t_built": now - 5 * h + 260, "t_live": now - 5 * h + 700,
                                                "built": [{"image": "registry.example/apps/notes", "digest": "sha256:0a1b2c3d4e5f"}]}}},
        {"name": "factory", "extra": {"adopted": True, "vm_builds_at": now - 120, "vm_builds": {
            "tags": [{"tag": "desktop-v1.0.5", "t": now - 30 * h, "sha": "403fefdb", "subject": "Desktop 1.0.5"},
                     {"tag": "desktop-v1.0.4", "t": now - 80 * h, "sha": "fcc86891", "subject": "Desktop 1.0.4"}],
            "artifacts": [{"name": "factory-1.0.5-setup.exe", "size": 48_000_000, "t": now - 30 * h}, {"name": "kit-engine/", "size": None, "t": now - 2 * h}]}}},
    ]
    return view(rows, [], now)
