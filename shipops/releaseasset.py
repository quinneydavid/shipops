"""Release assets: a file the project VM built (e.g. a signed Android APK) attached to the public copy's GitHub release.

The project's agent sends `release-asset <tag> <file name>` with the file (base64) on stdin. ShipOps checks that the
project has a public copy (`shipops publish`), that the tag is published there, and that the file name matches one of
project.yaml `publish.assets` (glob patterns, e.g. `satmux-*.apk`). It then attaches the file to that tag's release
(made when missing), replacing an asset of the same name. Signing stays in the lab; the public repo never holds a key.
"""
from __future__ import annotations

import fnmatch
import json
import re
import urllib.parse
import urllib.request
from typing import Any

MAX_BYTES = 110 * 1024 * 1024        # GitHub takes up to 2 GB; the gate's stdin is the limit here
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,120}$")
CONTENT_TYPES = {".apk": "application/vnd.android.package-archive", ".aab": "application/octet-stream",
                 ".sha256": "text/plain", ".txt": "text/plain", ".zip": "application/zip",
                 ".dmg": "application/x-apple-diskimage", ".exe": "application/vnd.microsoft.portable-executable",
                 ".msi": "application/x-msi", ".gz": "application/gzip"}


def patterns(project_yaml: str | None) -> list[str]:
    """Pure: project.yaml `publish.assets` as a list of glob patterns."""
    import yaml
    try:
        doc = yaml.safe_load(project_yaml or "") or {}
    except yaml.YAMLError:
        return []
    pub = doc.get("publish") if isinstance(doc, dict) else None
    raw = pub.get("assets") if isinstance(pub, dict) else None
    return [str(x) for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []


def check(name: str, tag: str, pats: list[str]) -> str | None:
    """Pure: why this file can't go up, or None."""
    from .publish import TAG_RE
    if not TAG_RE.match(tag):
        return f"{tag!r} is not a release tag (vX.Y.Z)"
    if not NAME_RE.match(name) or "/" in name or ".." in name:
        return f"{name!r} is not a plain file name"
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in CONTENT_TYPES:
        return f"{name!r}: only {', '.join(sorted(CONTENT_TYPES))} files"
    if not pats:
        return "project.yaml has no publish.assets (glob patterns of the files that may go on the release)"
    if not any(fnmatch.fnmatchcase(name, p) for p in pats):
        return f"{name!r} matches none of publish.assets {pats}"
    return None


def upload(gh, repo: str, tag: str, name: str, data: bytes) -> dict[str, Any]:
    """Attach `data` as `name` to `repo`'s release for `tag` (owner/repo; the App's client for that owner)."""
    owner, rname = repo.split("/", 1)
    try:
        gh.api("GET", f"/repos/{owner}/{rname}/git/ref/tags/{tag}")
    except Exception:  # noqa: BLE001
        raise ValueError(f"{tag} is not on {repo} yet: publish it first (`shipops publish`)") from None
    try:
        rel = gh.api("GET", f"/repos/{owner}/{rname}/releases/tags/{tag}")
    except Exception as exc:  # noqa: BLE001
        if "404" not in str(exc):
            raise
        rel = gh.api("POST", f"/repos/{owner}/{rname}/releases", {"tag_name": tag, "name": tag})
    for a in rel.get("assets") or []:
        if a.get("name") == name:
            gh.api("DELETE", f"/repos/{owner}/{rname}/releases/assets/{a['id']}")
    ext = "." + name.rsplit(".", 1)[-1].lower()
    url = (f"https://uploads.github.com/repos/{owner}/{rname}/releases/{rel['id']}/assets?"
           + urllib.parse.urlencode({"name": name}))
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Bearer {gh._full_token()}", "Accept": "application/vnd.github+json",
        "Content-Type": CONTENT_TYPES[ext], "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "shipops"})
    with urllib.request.urlopen(req, timeout=600) as resp:  # noqa: S310
        out = json.loads(resp.read() or b"{}")
    return {"ok": True, "release": rel.get("html_url"), "asset": out.get("browser_download_url"), "bytes": len(data)}


def gate(settings, reg, project: str, p: dict, rest: list[str], stdin_text: str, org_gh) -> dict[str, Any]:
    """Gate `release-asset <tag> <file name>` (stdin: the file, base64)."""
    import base64
    if len(rest) != 2:
        return {"ok": False, "error": "usage: release-asset <vX.Y.Z> <file name>  (the file, base64, on stdin)"}
    tag, name = rest
    public = (p.get("extra") or {}).get("public_repo")
    if not public or "/" not in str(public):
        return {"ok": False, "error": f"{project} has no public copy yet: `shipops publish` first"}
    src = p.get("repo") or ""
    try:
        pyaml = org_gh.for_owner(src.split("/")[0]).file(src.split("/")[1], "project.yaml") if "/" in src else None
    except Exception:  # noqa: BLE001
        pyaml = None
    why = check(name, tag, patterns(pyaml))
    if why:
        return {"ok": False, "error": why}
    try:
        data = base64.b64decode(stdin_text or "", validate=False)
    except ValueError:
        return {"ok": False, "error": "the file on stdin is not base64"}
    if not data:
        return {"ok": False, "error": "no file on stdin (base64)"}
    if len(data) > MAX_BYTES:
        return {"ok": False, "error": f"{name} is {len(data) // 2**20} MB; the limit is {MAX_BYTES // 2**20} MB"}
    try:
        res = upload(org_gh.for_owner(str(public).split("/")[0]), str(public), tag, name, data)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"upload failed: {str(exc)[:300]}"}
    reg.audit("gate", "release-asset", project, repo=public, tag=tag, name=name, bytes=len(data))
    return res
