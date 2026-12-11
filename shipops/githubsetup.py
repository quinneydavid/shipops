"""`shipops github ...`: set up ShipOps' GitHub access from settings. The owner runs these; values are never shown.

  shipops github app <code>     after Create on <dashboard>/setup/github-app: exchanges the one-time code for the App's
                                id and private key, stores both in secrets.store, writes the references to
                                shipops.d/github.yaml, prints the install link
  shipops github check          the App's installs on every account in git.owners/git.accounts; once git.org is
                                installed, ShipOps creates repos with the App (git.repo_helper.host: app)
  shipops github token <acct>   a fine-grained token for a PERSONAL account (Apps cannot create repos there): typed once
                                in a real terminal, checked (whose token, create + delete a throwaway repo), stored
"""
from __future__ import annotations

import getpass
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, github as ghmod, repos, secretstore

API = ghmod.API


def _post_conversion(code: str) -> dict:
    req = urllib.request.Request(f"{API}/app-manifests/{code}/conversions", method="POST", data=b"",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "shipops-setup"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.load(r)


def app(settings: config.Settings, code: str, exchange=_post_conversion) -> int:
    if not re.fullmatch(r"[A-Za-z0-9]+", code or ""):
        print("that is not a GitHub manifest code", file=sys.stderr)
        return 2
    try:
        secretstore.preflight(settings)              # the code works once: make sure the key can be stored first
    except Exception as exc:  # noqa: BLE001
        print(f"the secret store refused a test write ({exc}); the code was NOT used, fix secrets.store / secrets.writer and run again",
              file=sys.stderr)
        return 1
    try:
        a = exchange(code)
    except urllib.error.HTTPError as e:
        print(f"GitHub refused the code (HTTP {e.code}); a code works once and for one hour. Start again from the page.",
              file=sys.stderr)
        return 1
    try:
        id_ref = secretstore.put(settings, "GITHUB_APP_ID", str(a["id"]))
        key_ref = secretstore.put(settings, "GITHUB_APP_PRIVATE_KEY", a["pem"])
    except Exception as exc:  # noqa: BLE001 - the key exists only in this process: keep it
        id_ref = secretstore.rescue(settings, "GITHUB_APP_ID", str(a["id"]))
        key_ref = secretstore.rescue(settings, "GITHUB_APP_PRIVATE_KEY", a["pem"])
        print(f"the secret store failed after the exchange ({exc}); the App's id and key are kept in {key_ref.split(':', 1)[1].rsplit('/', 1)[0]} (0600)")
    extra = {}
    if a.get("client_id") and a.get("client_secret"):
        try:
            extra = {"app_client_id": a["client_id"], "app_client_secret": secretstore.put(settings, "GITHUB_APP_CLIENT_SECRET", a["client_secret"])}
        except Exception:  # noqa: BLE001
            extra = {"app_client_id": a["client_id"], "app_client_secret": secretstore.rescue(settings, "GITHUB_APP_CLIENT_SECRET", a["client_secret"])}
    f = config.write_overlay(settings, "github", {"git": {"app_id": id_ref, "app_private_key": key_ref, "app_name": a["slug"], **extra}})
    print(f"App {a['slug']} created; id and key stored ({key_ref.split('#')[0]}), references in {f}")
    print(f"Install it (All repositories) on each account and org ShipOps may use: https://github.com/apps/{a['slug']}/installations/new")
    print(f"   {', '.join(repos.accounts(settings))}")
    print("Then: shipops github check")
    return 0


def check(settings: config.Settings, gh_factory=None) -> int:
    from . import gate
    if not (settings.get("git.app_id") and settings.get("git.app_private_key")):
        print("no GitHub App yet: create it from the dashboard (/setup/github-app), then shipops github app <code>")
        return 1
    st = repos.status(settings, gh_factory or (lambda: gate._github(settings)))
    if st.get("app_error"):
        print(f"App: {st['app_error']}", file=sys.stderr)
        return 1
    for a in st["accounts"]:
        print(f"  {a['account']:24} {'installed' if a['installed'] else 'NOT installed':14} repos created {a['create']}"
              + (f", token until {a['token_expires']}" if a.get("token_expires") else ""))
    org = settings.get("git.org")
    if not any(a["account"] == org and a["installed"] for a in st["accounts"]):
        print(f"Install the App on {org} (git.org) first; ShipOps keeps the current way of creating repos until then.")
        return 1
    if settings.get("git.repo_helper.host") != "app":
        perms = app_permissions(settings, gh_factory or (lambda: gate._github(settings)))
        if perms.get("administration") != "write":
            print("This App cannot create repos (no administration write): ShipOps keeps the current way of creating repos.")
            return 0
        config.write_overlay(settings, "github", {"git": {"repo_helper": {"host": "app"}}})
        print("ShipOps now creates repos with its App.")
    return 0


def app_permissions(settings: config.Settings, gh_factory) -> dict:
    """The App's own permissions (GET /app with its JWT)."""
    app = gh_factory()
    return app._call("GET", "/app", ghmod.app_jwt(app.app_id, app._key)).get("permissions") or {}


def _call(token: str, method: str, path: str, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "shipops-setup"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            raw = r.read()
            return (json.loads(raw) if raw else {}), dict(r.headers)
    except urllib.error.HTTPError as e:
        raise ghmod.GitHubError(f"{method} {path} -> {e.code}: {e.read().decode(errors='replace')[:160]}") from None


def token_link(account: str, kind: str = "user") -> str:
    """GitHub's new fine-grained token page, pre-filled. Personal account: create repos (the App seeds them). An org
    reached with the owner's own token (no App): create, push the first commit / a publish, protect main."""
    perms = {"administration": "write"} if kind == "user" else {"administration": "write", "contents": "write", "workflows": "write"}
    return "https://github.com/settings/personal-access-tokens/new?" + urllib.parse.urlencode({
        "name": f"ShipOps ({account})", "description": "ShipOps creates and publishes repos here",
        "target_name": account, "expires_in": "366", **perms})


def store_token(settings: config.Settings, account: str, value: str, call=_call) -> tuple[bool, str]:
    """Check and store a fine-grained token for an account (personal account, or an org with `access: token`).
    Personal account: it must be that account's token, and it must create + delete a throwaway repo there. Org: it
    must see the org's repos (no throwaway repo in someone else's org). Returns (ok, message); never echoes the value."""
    acc = repos.accounts(settings).get(account)
    if not acc:
        return False, f"{account} is not in git.accounts"
    kind = acc.get("kind", "org")
    if kind == "org" and acc.get("access") != "token":
        return False, f"{account} uses ShipOps' GitHub App; set its access to 'your token' first"
    value = (value or "").strip()
    if not value.startswith("github_pat_"):
        return False, "not a fine-grained token (they start with github_pat_)"
    try:
        me, headers = call(value, "GET", "/user")
    except ghmod.GitHubError as e:
        return False, f"GitHub did not accept the token ({str(e)[:80]})"
    expires = (headers.get("github-authentication-token-expiration") or headers.get("GitHub-Authentication-Token-Expiration") or "").strip()
    if kind == "user":
        if str(me.get("login", "")).lower() != account.lower():
            return False, f"the token belongs to {me.get('login')}, not {account}"
        name = f"shipops-selftest-{int(time.time())}"
        try:
            call(value, "POST", "/user/repos", {"name": name, "private": True, "auto_init": False})
        except ghmod.GitHubError:
            return False, "the token cannot create repos: give it Administration read and write on All repositories"
        try:
            call(value, "DELETE", f"/repos/{account}/{name}")
        except ghmod.GitHubError:
            pass
    else:
        try:
            call(value, "GET", f"/orgs/{account}/repos?per_page=1")
        except ghmod.GitHubError:
            return False, f"the token cannot see {account}'s repos: create it with {account} as the resource owner"
    ref = secretstore.put(settings, f"GITHUB_TOKEN_{account}", value)
    config.write_overlay(settings, "github", {"git": {"accounts": {account: {"token": ref, "token_expires": expires[:10] or "never"}}}})
    return True, f"token for {account} stored (works until {expires[:10] or 'it is revoked'}; from {me.get('login')})"


def token(settings: config.Settings, account: str, value: str | None = None, call=_call) -> int:
    """Terminal version of the Settings page's Add token."""
    acc = repos.accounts(settings).get(account) or {}
    print(f"Create the token here (signed in to GitHub): {token_link(account, acc.get('kind', 'user'))}")
    if value is None:
        if not sys.stdin.isatty():
            print(f"needs a real terminal for the hidden prompt: ssh -t <shipops host> shipops github token {account}", file=sys.stderr)
            return 2
        value = getpass.getpass(f"token for {account} (not shown): ")
    ok, msg = store_token(settings, account, value, call)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


# --- user authorization (personal accounts): a GitHub App user token that renews itself --------------------------
def _oauth(settings: config.Settings, body: dict, post=None) -> dict:
    data = urllib.parse.urlencode({"client_id": settings.require("git.app_client_id"),
                                   "client_secret": settings.secret(settings.require("git.app_client_secret")), **body}).encode()
    if post:
        return post(data)
    req = urllib.request.Request("https://github.com/login/oauth/access_token", data=data, method="POST",
                                 headers={"Accept": "application/json", "User-Agent": "shipops"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.load(r)


def _keep(settings: config.Settings, login: str, t: dict, now: float) -> str:
    """Store access + refresh token for a personal account; settings get the reference and the refresh expiry date."""
    import datetime as dt
    blob = {"access": t["access_token"], "access_expires": now + int(t.get("expires_in") or 28800),
            "refresh": t.get("refresh_token"), "refresh_expires": now + int(t.get("refresh_token_expires_in") or 15897600)}
    ref = secretstore.put(settings, f"GITHUB_USER_{login}", json.dumps(blob))
    until = dt.date.fromtimestamp(blob["refresh_expires"]).isoformat()
    config.write_overlay(settings, "github", {"git": {"accounts": {login: {"user_token": ref, "user_token_until": until}}}})
    return ref


def authorized(settings: config.Settings, code: str, post=None, call=_call, now: float | None = None) -> str | None:
    """After an install (or Authorize): turn the code into a user token for the person, if they are one of the personal
    accounts in settings. Returns the login it was kept for, else None (an org install, or someone else)."""
    if not (settings.get("git.app_client_id") and settings.get("git.app_client_secret")) or not re.fullmatch(r"[A-Za-z0-9]+", code or ""):
        return None
    t = _oauth(settings, {"code": code}, post)
    if not t.get("access_token"):
        return None
    me, _ = call(t["access_token"], "GET", "/user")
    login = str(me.get("login") or "")
    acc = {k.lower(): (k, v) for k, v in repos.accounts(settings).items()}.get(login.lower())
    if not acc or acc[1].get("kind") != "user":
        return None
    _keep(settings, acc[0], t, now or time.time())
    return acc[0]


def user_access(settings: config.Settings, account: str, post=None, now: float | None = None) -> str:
    """A working user access token for a personal account, renewed with the refresh token when it is (nearly) expired."""
    now = now or time.time()
    ref = (repos.accounts(settings).get(account) or {}).get("user_token")
    if not ref:
        raise ValueError(f"{account} has not authorized ShipOps' App")
    blob = json.loads(settings.secret(ref))
    if blob["access_expires"] - 300 > now:
        return blob["access"]
    if not blob.get("refresh") or blob.get("refresh_expires", 0) < now:
        raise ValueError(f"{account}: the App's authorization expired; open Settings and press Authorize")
    t = _oauth(settings, {"grant_type": "refresh_token", "refresh_token": blob["refresh"]}, post)
    if not t.get("access_token"):
        raise ValueError(f"{account}: GitHub refused to renew the authorization ({t.get('error', 'unknown')})")
    settings._secret_cache.pop(ref, None)
    _keep(settings, account, t, now)
    return t["access_token"]
