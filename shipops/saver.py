"""Screensaver keys: the War Room on a laptop's screensaver without a sign-in at the proxy.

The dashboard runs a second, read-only listener (`shipops dashboard --saver-port N`) that a route without the
proxy's login points at. That listener answers only what the War Room needs (the page, its static files, project
status, weather, the casters), only GET/HEAD, and only with a valid screensaver key: `?k=<key>` once (it sets a
cookie and redirects the key out of the address), then the cookie. Keys are made when the owner downloads the
installer (behind the normal sign-in), stored as sha256 only, listed and revoked on the Settings page.
Nothing on that listener can change anything, and settings, request text and sign-in links never leave it.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from typing import Any

COOKIE = "shipops_saver"
PREFIX = "ssk_"
KEY_RE = re.compile(r"^ssk_[A-Za-z0-9_-]{43}$")
SEEN_EVERY = 300                       # seconds between last_seen writes for one key
COOKIE_MAX_AGE = 400 * 86400           # Chromium's cap; the launcher sends ?k= on every start anyway

# Paths the saver listener serves (everything else: 404). Exact paths, plus the static mount.
PATHS = {"/", "/war", "/api/projects", "/api/weather", "/api/tv", "/api/tv/colour", "/api/tv/voice", "/healthz"}
STATIC = "/static/"
OPEN = {"/healthz"}                    # no key needed (the launcher's reachability check)

# What /api/projects carries on the saver listener: no CSRF token, no operator/system notes; per project no sign-in
# links, session links, request text or login buttons.
DROP_TOP = ("csrf", "operator", "system")
DROP_PROJECT = ("login_link", "session_url", "requests", "can_login", "can_session")


def new_key() -> str:
    return PREFIX + secrets.token_urlsafe(32)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def valid_shape(key: str | None) -> bool:
    return bool(key) and bool(KEY_RE.match(key))


def allowed_path(path: str) -> bool:
    """Pure: does the saver listener serve this path at all?"""
    return path in PATHS or (path.startswith(STATIC) and ".." not in path)


def sanitize_projects(out: dict[str, Any]) -> dict[str, Any]:
    """Pure: the /api/projects answer as the saver listener sends it."""
    clean = {k: v for k, v in out.items() if k not in DROP_TOP}
    clean["projects"] = [{k: v for k, v in p.items() if k not in DROP_PROJECT} for p in out.get("projects") or []]
    clean["saver"] = True
    return clean


def key_name(name: str | None, user_agent: str | None, now: float | None = None) -> str:
    """Pure: a label for a new key: what the owner typed, else the browser's platform and the date."""
    n = re.sub(r"[^\w .@-]", "", (name or "")).strip()[:40]
    if n:
        return n
    ua = user_agent or ""
    plat = next((p for p in ("Linux", "Mac OS X", "Windows", "CrOS") if p in ua), "laptop")
    return f"{plat.replace('Mac OS X', 'Mac')} {time.strftime('%d %b %Y', time.localtime(now or time.time()))}"


def strip_key(url_path: str, query: str) -> str:
    """Pure: the address without the k= parameter (the redirect after the key became a cookie)."""
    rest = "&".join(q for q in query.split("&") if q and not q.startswith("k="))
    return url_path + (f"?{rest}" if rest else "")


class Checker:
    """Looks keys up in the registry, remembers good ones for a minute (a page load is dozens of requests)."""

    def __init__(self, registry_factory, ttl: float = 60.0):
        self._reg = registry_factory
        self._ttl = ttl
        self._cache: dict[str, tuple[float, int]] = {}
        self._seen: dict[int, float] = {}

    def check(self, key: str | None) -> int | None:
        """The key's id when it is valid (and not revoked), else None."""
        if not valid_shape(key):
            return None
        h = key_hash(key)  # type: ignore[arg-type]
        now = time.time()
        hit = self._cache.get(h)
        if hit and now - hit[0] < self._ttl:
            return hit[1]
        reg = self._reg()
        row = reg.saver_key_find(h)
        if not row:
            self._cache.pop(h, None)
            return None
        self._cache[h] = (now, row["id"])
        if now - self._seen.get(row["id"], 0) > SEEN_EVERY:
            self._seen[row["id"]] = now
            reg.saver_key_seen(row["id"])
        return row["id"]

    def forget(self) -> None:
        """After a revoke: the next request looks the key up again."""
        self._cache.clear()
