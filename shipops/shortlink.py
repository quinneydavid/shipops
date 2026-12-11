"""Short sign-in links. Claude's sign-in URL is long (OAuth + PKCE) and gets cut off when pasted into a phone chat
("Missing redirect_uri"). ShipOps keeps the full URL in the registry and hands out <dashboard>/l/<code>; the
dashboard (behind the sign-in proxy) answers that with a redirect. Nothing else: the code goes back with
`shipops login <name> --code ...` as before.
"""
from __future__ import annotations

import secrets
import time

TTL = 1800          # 30 min: a sign-in that takes longer just gets a fresh link from `shipops login <name>`


def new_code() -> str:
    return secrets.token_urlsafe(6)          # 8 URL-safe characters, 48 bits


def remember(url: str, now: float | None = None) -> dict:
    """Registry `extra` fields for a fresh sign-in link."""
    return {"login_url": url, "login_code": new_code(), "login_url_at": now if now is not None else time.time()}


FORGET = {"login_url": None, "login_code": None, "login_url_at": None}


def fresh(extra: dict, now: float | None = None, ttl: int = TTL) -> bool:
    now = time.time() if now is None else now
    return bool(extra.get("login_url") and extra.get("login_code")
                and now - float(extra.get("login_url_at") or 0) < ttl
                and extra.get("login") in (None, "needs_login", "wrong_auth"))


def resolve(rows: list[dict], code: str, now: float | None = None) -> str | None:
    """The full sign-in URL for a short code, or None (unknown, expired, or the project is logged in by now)."""
    if not code:
        return None
    for r in rows:
        x = r.get("extra") or {}
        if secrets.compare_digest(str(x.get("login_code") or ""), code) and fresh(x, now):
            return x["login_url"]
    return None


def short_url(base: str | None, code: str) -> str | None:
    return f"{base.rstrip('/')}/l/{code}" if base else None
