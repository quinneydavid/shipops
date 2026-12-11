"""`shipops publish <name>`: make a project public as a FRESH repo in its owner's public account.

The private repo is never flipped or transferred: its history can hold things that must not go out. Publishing takes a
snapshot of main (files only, no history), scans it, and pushes it as the first commit of a new public repo:
  1. snapshot of <private repo>@main through ShipOps' App (read-only token for that repo)
  2. exclusions removed (publish.exclude, default: .shipops/)
  3. scans, any finding stops everything:
       - gitleaks (publish.gitleaks_config: your rules, e.g. personal data) on the files
       - trufflehog filesystem (verified and unverified)
       - internal names: private IP ranges, *.lan, and every pattern in publish.forbidden (hostnames, domains, names)
  4. the public repo (owner's public account, or --to) created and seeded with the snapshot, main protected
Only the owner says when: run with --yes on their word (from a project VM, the gate needs "publish <name>" said in
the session). Later changes go to the public repo as pull requests, never as history.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from . import github as ghmod, repos

_O = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"          # one address octet, 0-255 (so version or DOI numbers do not match)
INTERNAL = [rf"\b10\.{_O}\.{_O}\.{_O}\b(?!\.\d)", rf"\b192\.168\.{_O}\.{_O}\b(?!\.\d)",
            rf"\b172\.(1[6-9]|2\d|3[01])\.{_O}\.{_O}\b(?!\.\d)", r"\b[a-z0-9-]+\.lan\b"]
TEXT_LIMIT = 2_000_000          # bytes; larger files are binary or data and skipped by the name scan


def internal_hits(root: Path, extra: list[str]) -> list[str]:
    """Pure: 'path:line: match' for every internal name in the snapshot's text files."""
    pats = [re.compile(p, re.I) for p in INTERNAL + list(extra or [])]
    hits = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.stat().st_size > TEXT_LIMIT:
            continue
        try:
            text = f.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for p in pats:
                m = p.search(line)
                if m:
                    hits.append(f"{f.relative_to(root)}:{n}: {m.group(0)}")
                    break
    return hits


def scans(root: Path, settings, run: Callable = subprocess.run) -> list[str]:
    """Every problem found; empty = clean. A missing scanner is a problem (never publish unscanned)."""
    problems = []
    cfg = settings.get("publish.gitleaks_config")
    cmd = ["gitleaks", "detect", "--no-git", "--source", str(root), "--redact", "--no-banner", "--exit-code", "3",
           "--report-format", "json", "--report-path", "/dev/stdout"] + (["--config", os.path.expanduser(cfg)] if cfg else [])
    try:
        r = run(cmd, capture_output=True, text=True, timeout=300)
        if r.returncode == 3:
            try:
                found = json.loads(r.stdout or "[]")
            except ValueError:
                found = []
            problems += [f"gitleaks: {x.get('RuleID')} in {x.get('File', '').replace(str(root) + '/', '')}:{x.get('StartLine')}"
                         for x in found] or ["gitleaks: findings (report unreadable)"]
        elif r.returncode:
            problems.append(f"gitleaks failed: {(r.stderr or '').strip()[:160]}")
    except FileNotFoundError:
        problems.append("gitleaks not installed")
    try:
        r = run(["trufflehog", "filesystem", str(root), "--json", "--no-update", "--fail"], capture_output=True, text=True, timeout=600)
        if r.returncode == 183:
            for line in (r.stdout or "").splitlines():
                try:
                    x = json.loads(line)
                except ValueError:
                    continue
                f = ((x.get("SourceMetadata") or {}).get("Data") or {}).get("Filesystem", {}).get("file", "")
                problems.append(f"trufflehog: {x.get('DetectorName')} in {f.replace(str(root) + '/', '')}"
                                + (" (verified)" if x.get("Verified") else ""))
        elif r.returncode:
            problems.append(f"trufflehog failed: {(r.stderr or '').strip()[:160]}")
    except FileNotFoundError:
        problems.append("trufflehog not installed")
    problems += [f"internal name: {h}" for h in internal_hits(root, settings.get("publish.forbidden") or [])]
    return problems


def snapshot(gh: ghmod.GitHub, repo: str, dest: Path, exclude: list[str], run: Callable = subprocess.run) -> str:
    """Files of <gh.org>/<repo>@main into dest (no .git). Returns the commit it came from."""
    tok = gh.token(repositories=[repo], permissions={"contents": "read", "metadata": "read"})["token"]
    auth = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    r = run(["git", "-c", f"http.extraHeader=Authorization: Basic {auth}", "clone", "-q", "--depth", "1",
             f"https://github.com/{gh.org}/{repo}.git", str(dest)], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise ghmod.GitHubError(f"clone {gh.org}/{repo}: {(r.stderr or '').strip()[:200]}")
    sha = run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    shutil.rmtree(dest / ".git", ignore_errors=True)
    for pat in exclude:
        for p in list(dest.glob(pat.rstrip("/"))):
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return sha


def publish(settings, project: dict, gh_factory: Callable[[], ghmod.GitHub], *, to: str | None = None,
            as_name: str | None = None, yes: bool = False, run: Callable = subprocess.run) -> dict[str, Any]:
    src = project.get("repo")
    if not src or "/" not in src:
        return {"ok": False, "error": f"{project['name']} has no repo"}
    name = as_name or src.split("/")[1]
    try:
        t = repos.target(settings, to, "public", project.get("owner") if not to else None)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    dest_repo = f"{t['account']}/{name}"
    if dest_repo.lower() == src.lower():
        return {"ok": False, "error": f"{src} is already where public repos of {t['owner']} go; nothing to publish"}
    work = Path(tempfile.mkdtemp(prefix="shipops-publish-"))
    try:
        app = gh_factory()
        sha = snapshot(app.for_owner(src.split("/")[0]), src.split("/")[1], work / "s",
                       list(settings.get("publish.exclude") or [".shipops/"]), run)
        problems = scans(work / "s", settings, run)
        files = sum(1 for f in (work / "s").rglob("*") if f.is_file())
        plan = {"from": f"{src}@{sha[:12]}", "to": dest_repo, "files": files, "owner": t["owner"]}
        if problems:
            return {"ok": False, "refused": problems[:40], "more": max(0, len(problems) - 40), **plan}
        if not yes:
            return {"ok": True, "dry_run": True, **plan}
        res = repos.create(settings, name, t["account"], "public", gh_factory=gh_factory, run=run, seed_from=str(work / "s"),
                           seed_message=f"Public release of {name} from {src.split('/')[1]}@{sha[:12]}")
        return {**res, **plan}
    except ghmod.GitHubError as exc:
        return {"ok": False, "error": str(exc)[:300]}
    finally:
        shutil.rmtree(work, ignore_errors=True)
