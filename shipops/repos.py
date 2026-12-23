"""Where a project's repo lives and how it is created: any of the owner's GitHub accounts or orgs, public or private.

Settings:
  git.owners.<owner>:          private: [account, ...]; public: [account, ...]  (the first of each list is the default)
                               e.g. personal: {private: [my-org], public: [my-user]}; work: {private: [work-user],
                               public: [work-org]}. A project picks an owner + visibility; the account follows.
  git.default_owner            owner for new projects (default: the first under git.owners)
  git.accounts.<name>:         kind: org | user; gh_config_dir: a `gh` login for a personal account (GitHub Apps
                               cannot create repos in a personal account; without a login the owner creates the
                               empty repo themselves)
  git.org                      the App's home org (lab repos); also the fallback when git.owners is not set
  git.repo_helper.template_path  local checkout of the project template, pushed as the first commit of a new repo

An org repo is created by ShipOps' own GitHub App; every repo is seeded from the template by the App and gets main
protected when the account's GitHub plan allows it (private repos on a free personal account cannot be protected;
the result says so).
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import github as ghmod


def owners(settings) -> dict[str, dict[str, list[str]]]:
    """owner -> {private: [accounts], public: [accounts]}; without git.owners, one owner 'personal' on git.org."""
    raw = settings.get("git.owners") or {}
    out = {}
    for name, v in raw.items():
        v = v or {}
        out[name] = {vis: ([v[vis]] if isinstance(v.get(vis), str) else list(v.get(vis) or [])) for vis in ("private", "public")}
    if not out and settings.get("git.org"):
        out = {"personal": {"private": [settings.get("git.org")], "public": [settings.get("git.org")]}}
    return out


def accounts(settings) -> dict[str, dict]:
    acc = dict(settings.get("git.accounts") or {})
    for o in owners(settings).values():                 # every account an owner names exists (kind org by default)
        for a in o["private"] + o["public"]:
            acc.setdefault(a, {"kind": "org"})
    return acc


def owner_of(settings, account: str) -> str | None:
    for name, o in owners(settings).items():
        if account in o["private"] or account in o["public"]:
            return name
    return (settings.get("git.accounts") or {}).get(account, {}).get("owner")


def target(settings, account: str | None = None, visibility: str | None = None, owner: str | None = None) -> dict[str, Any]:
    """Where a new repo goes. An explicit account wins; else the owner's default account for that visibility."""
    own, acc = owners(settings), accounts(settings)
    vis = visibility or "private"
    if vis not in ("public", "private"):
        raise ValueError("visibility: public or private")
    if not own and not account:                          # nothing configured (no git.org, no git.owners): no repo
        return {"account": None, "kind": "org", "owner": owner or "personal", "visibility": vis, "gh_config_dir": None}
    if account:
        if account not in acc:
            raise ValueError(f"unknown GitHub account {account}: add it under git.owners or git.accounts ({', '.join(acc) or 'none'})")
        found = owner_of(settings, account)
        if owner and found and owner != found:
            raise ValueError(f"{account} belongs to owner {found}, not {owner}")
        owner = owner or found or settings.get("git.default_owner") or next(iter(own), "personal")
    else:
        owner = owner or settings.get("git.default_owner") or next(iter(own), None)
        if owner not in own:
            raise ValueError(f"unknown owner {owner}: pick one of {', '.join(own) or 'none'} (git.owners)")
        if not own[owner][vis]:
            raise ValueError(f"owner {owner} has no {vis} account (git.owners.{owner}.{vis})")
        account = own[owner][vis][0]
    a = acc.get(account, {})
    return {"account": account, "kind": a.get("kind", "org"), "owner": owner, "visibility": vis,
            "gh_config_dir": a.get("gh_config_dir"), "token": a.get("token"), "user_token": a.get("user_token"),
            "access": a.get("access", "app")}


def user_api(token: str, method: str, path: str, body: Any = None) -> Any:
    """A call with a personal account's fine-grained token (repo creation only)."""
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"{ghmod.API}{path}", method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "shipops"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise ghmod.GitHubError(f"{method} {path} -> {exc.code}: {exc.read().decode(errors='replace')[:200]}") from exc


class TokenGH:
    """The few App operations ShipOps needs, done with an account's own fine-grained token instead (an org whose owners
    will not install Apps: `access: token`). The token never leaves the ShipOps host."""

    def __init__(self, org: str, token: str):
        self.org, self._tok = org, token

    def api(self, method: str, path: str, body: Any = None) -> Any:
        return user_api(self._tok, method, path, body)

    def repo_info(self, repo: str) -> dict:
        return self.api("GET", f"/repos/{self.org}/{repo}")

    def branch_sha(self, repo: str, branch: str = "main") -> str:
        return self.api("GET", f"/repos/{self.org}/{repo}/branches/{branch}")["commit"]["sha"]

    def token(self, repositories=None, permissions=None) -> dict:
        return {"token": self._tok}

    def pulls(self, repo: str, limit: int = 5) -> list:
        return self.api("GET", f"/repos/{self.org}/{repo}/pulls?state=all&per_page={limit}") or []

    def pr(self, repo: str, number: int) -> dict:
        return self.api("GET", f"/repos/{self.org}/{repo}/pulls/{number}")

    def file(self, repo: str, path: str, ref: str = "main") -> str | None:
        import base64 as b64
        try:
            d = self.api("GET", f"/repos/{self.org}/{repo}/contents/{path}?ref={ref}")
        except Exception:  # noqa: BLE001 - missing file
            return None
        return b64.b64decode(d.get("content", "")).decode() if isinstance(d, dict) and d.get("content") else None

    def protect_main(self, repo: str, check: str = "ci") -> None:
        self.api("PUT", f"/repos/{self.org}/{repo}/branches/main/protection", {
            "required_status_checks": {"strict": False, "contexts": [check]}, "enforce_admins": False,
            "required_pull_request_reviews": {"required_approving_review_count": 0}, "restrictions": None,
            "allow_force_pushes": False, "allow_deletions": False})


def creation_method(settings, account: str) -> str:
    """How a repo gets created in this account: app | token | oauth | gh | manual."""
    a = accounts(settings).get(account, {})
    if a.get("kind", "org") == "org":
        if a.get("access") == "token":
            return "token" if a.get("token") else "manual"
        return "app"
    return "oauth" if a.get("user_token") else "token" if a.get("token") else "gh" if a.get("gh_config_dir") else "manual"


def links(account: str, kind: str, slug: str | None, install_id: int | None, create: str, token_days: int | None,
          client_id: str | None = None, access: str = "app") -> list[dict]:
    """Pure: one-click GitHub pages for this account's setup. App accounts: Install (a personal account authorizes the
    App during the install) or Configure, plus Authorize for a personal account without a user token. Accounts reached
    with the owner's own token (an org whose owners do not install Apps, or no App yet): Create / Renew token, pasted
    into the Settings page (`paste`)."""
    from .githubsetup import token_link
    out = []
    soon = token_days is not None and token_days < 30
    token_way = (kind == "org" and access == "token") or (kind == "user" and not (slug and client_id))
    if not (kind == "org" and access == "token"):
        if slug and install_id:
            url = (f"https://github.com/organizations/{account}/settings/installations/{install_id}" if kind == "org"
                   else f"https://github.com/settings/installations/{install_id}")
            out.append({"label": "Configure", "url": url, "kind": "ghost"})
        elif slug:
            out.append({"label": "Install App", "url": f"https://github.com/apps/{slug}/installations/new", "kind": "primary"})
    if kind == "user" and slug and client_id and install_id and (create != "oauth" or soon):
        out.append({"label": "Renew authorization" if create == "oauth" else "Authorize",
                    "url": f"https://github.com/login/oauth/authorize?client_id={client_id}", "kind": "primary"})
    if token_way and (create not in ("token", "oauth") or (create == "token" and soon)):
        out.append({"label": "Renew token" if create == "token" else "Create token", "url": token_link(account, kind),
                    "kind": "primary", "paste": True})
    return out


def status(settings, gh_factory: Callable[[], ghmod.GitHub] | None) -> dict[str, Any]:
    """For the Settings page: every owner and account, the App's installs, how repos are created, token expiry."""
    import datetime as dt
    installed: dict[str, int] | None = None
    slug = settings.get("git.app_name")          # set by `shipops github app`: ShipOps' own App only (never a borrowed one)
    app_error = None
    if gh_factory and slug:                        # installs of ShipOps' own App only
        try:
            app = gh_factory()
            jwt = ghmod.app_jwt(app.app_id, app._key)
            installed = {i["account"]["login"].lower(): i["id"] for i in app._call("GET", "/app/installations", jwt)}
        except Exception as exc:  # noqa: BLE001 - shown on the page
            app_error = str(exc)[:160]
    rows, today = [], dt.date.today()
    for name, a in accounts(settings).items():
        roles = [f"{o} {vis}" for o, v in owners(settings).items() for vis in ("private", "public") if name in v[vis]]
        exp = str(a.get("user_token_until") or a.get("token_expires") or "") or None
        days = None
        if exp and exp != "never":
            try:
                days = (dt.date.fromisoformat(exp[:10]) - today).days
            except ValueError:
                pass
        how, inst = creation_method(settings, name), (installed or {}).get(name.lower())
        access = a.get("access", "app") if a.get("kind", "org") == "org" else "app"
        rows.append({"account": name, "kind": a.get("kind", "org"), "roles": roles, "create": how, "access": access,
                     "installed": None if installed is None or access == "token" else name.lower() in installed,
                     "token_expires": exp, "token_days": days, "links": links(name, a.get("kind", "org"), slug, inst, how, days, settings.get("git.app_client_id"), access)})
    return {"app": bool(gh_factory) and app_error is None, "app_error": app_error, "accounts": rows, "app_slug": slug}


def _seed(gh: ghmod.GitHub, repo: str, template_path: str, run: Callable, message: str = "Start from the ShipOps project template",
          is_template: bool = True, author: str | None = None) -> bool:
    """First commit = the template's files, or a publish snapshot (fresh history). Main already there: False for a
    template, the update (update_from_snapshot) for a publish snapshot."""
    try:
        gh.branch_sha(repo)
        has_main = True
    except ghmod.GitHubError:
        has_main = False
    if has_main:
        return False if is_template else update_from_snapshot(gh, repo, template_path, run, message, author=author)
    src = Path(os.path.expanduser(template_path))
    if is_template and not (src / "project.yaml").exists():
        raise ValueError(f"template not found at {src} (git.repo_helper.template_path)")
    if not src.is_dir():
        raise ValueError(f"nothing to push at {src}")
    tok = gh.token(repositories=[repo], permissions={"contents": "write", "workflows": "write", "metadata": "read"})["token"]
    auth = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    work = Path(tempfile.mkdtemp(prefix="shipops-seed-"))
    try:
        shutil.copytree(src, work / "r", ignore=shutil.ignore_patterns(".git"))
        g = ["git", "-C", str(work / "r")]
        for cmd in (g + ["init", "-q", "-b", "main"], g + ["add", "-A"], "gitlinks",
                    g + ["-c", "user.name=ShipOps", "-c", "user.email=shipops@users.noreply.github.com",
                         "commit", "-q", *author_args(author), "-m", message],
                    g + ["-c", f"http.extraHeader=Authorization: Basic {auth}", "push", "-q",
                         f"https://github.com/{gh.org}/{repo}.git", "main"]):
            if cmd == "gitlinks":
                if not is_template:
                    add_gitlinks(g, src, run)
                continue
            res = run(cmd, capture_output=True, text=True, timeout=120)
            if res.returncode:
                raise ghmod.GitHubError(f"seed: {' '.join(cmd[3:5])} failed: {(res.stderr or '').strip()[:200]}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return True


PUBLISH_BRANCH = "shipops-publish/"
GREEN = {"success", "neutral", "skipped"}
AUTHOR_RE = re.compile(r"[^<>\n]+ <[^<>\s]+@[^<>\s]+>")
LOOSE_AUTHOR_RE = re.compile(r"([^<>\n]*[^<>\s])\s+<?([^<>\s]+@[^<>\s]+?)>?")


def normalize_author(text: str) -> str:
    """'Name <email>' as git wants it; 'Name email' (angle brackets lost on the way, e.g. by a chat client) gets them."""
    t = (text or "").strip()
    m = None if AUTHOR_RE.fullmatch(t) else LOOSE_AUTHOR_RE.fullmatch(t)
    return f"{m.group(1)} <{m.group(2)}>" if m else t


def gitlinks_file(snapshot: str | Path) -> Path:
    """Beside a publish snapshot: its submodule links, one '<sha> <path>' a line (a copy of files cannot hold them)."""
    p = Path(os.path.expanduser(str(snapshot)))
    return p.with_name(p.name + ".gitlinks")


def add_gitlinks(g: list[str], snapshot: str | Path, run: Callable) -> None:
    """Stage the snapshot's submodule links (mode 160000) as they were in the private repo."""
    f = gitlinks_file(snapshot)
    for line in (f.read_text().splitlines() if f.exists() else []):
        sha, _, path = line.partition(" ")
        res = run(g + ["update-index", "--add", "--cacheinfo", f"160000,{sha},{path}"], capture_output=True, text=True, timeout=60)
        if res.returncode:
            raise ghmod.GitHubError(f"submodule link {path}: {(res.stderr or '').strip()[:200]}")


def author_args(author: str | None) -> list[str]:
    """`--author` for the commit when the owner wants the public commits credited to them (committer stays ShipOps)."""
    return ["--author", author] if author else []


def update_from_snapshot(gh, repo: str, snapshot_path: str, run: Callable, message: str,
                         wait_s: int = 600, sleep: Callable[[float], None] = time.sleep,
                         author: str | None = None) -> dict[str, Any]:
    """A repo that already has main (a public copy published before): the new snapshot becomes one commit on a
    branch on top of main, a PR, and (CI green) a squash merge. Main stays protected; no force push, history kept.
    Again with the same snapshot = the same branch and PR (finishes a merge that waited on CI)."""
    src = Path(os.path.expanduser(snapshot_path))
    branch = PUBLISH_BRANCH + (message.rsplit("@", 1)[-1] if "@" in message else src.name)[:40]
    full = f"{gh.org}/{repo}"
    open_prs = gh.api("GET", f"/repos/{full}/pulls?state=open&head={gh.org}:{branch}") or []
    if not open_prs:
        tok = gh.token(repositories=[repo], permissions={"contents": "write", "workflows": "write",
                                                         "pull_requests": "write", "metadata": "read"})["token"]
        auth = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        work = Path(tempfile.mkdtemp(prefix="shipops-update-"))
        try:
            r = work / "r"
            hdr = ["-c", f"http.extraHeader=Authorization: Basic {auth}"]
            url = f"https://github.com/{full}.git"
            res = run(["git", *hdr, "clone", "-q", "--depth", "1", url, str(r)], capture_output=True, text=True, timeout=300)
            if res.returncode:
                raise ghmod.GitHubError(f"update: clone failed: {(res.stderr or '').strip()[:200]}")
            for p in r.iterdir():
                if p.name != ".git":
                    shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
            shutil.copytree(src, r, ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)
            g = ["git", "-C", str(r)]
            run(g + ["add", "-A"], capture_output=True, text=True, timeout=120)
            add_gitlinks(g, src, run)
            if not run(g + ["status", "--porcelain"], capture_output=True, text=True, timeout=60).stdout.strip():
                return {"updated": False, "note": "the public copy already matches this snapshot"}
            for cmd in (g + ["switch", "-q", "-c", branch],
                        g + ["-c", "user.name=ShipOps", "-c", "user.email=shipops@users.noreply.github.com",
                             "commit", "-q", *author_args(author), "-m", message],
                        g + hdr + ["push", "-q", url, branch]):
                res = run(cmd, capture_output=True, text=True, timeout=300)
                if res.returncode:
                    raise ghmod.GitHubError(f"update: {' '.join(cmd[3:5])} failed: {(res.stderr or '').strip()[:200]}")
        finally:
            shutil.rmtree(work, ignore_errors=True)
        pr = gh.api("POST", f"/repos/{full}/pulls", {"title": message, "head": branch, "base": "main",
                                                     "body": "New public snapshot, scanned by ShipOps."})
    else:
        pr = open_prs[0]
    number, sha = pr["number"], pr["head"]["sha"]
    out = {"updated": False, "pr": number, "pr_url": pr.get("html_url", "")}
    waited = 0
    while True:
        runs = (gh.api("GET", f"/repos/{full}/commits/{sha}/check-runs") or {}).get("check_runs", [])
        done = runs and all(c.get("status") == "completed" for c in runs)
        if done:
            bad = [c["name"] for c in runs if c.get("conclusion") not in GREEN]
            if bad:
                return {**out, "note": f"CI failed on the public copy ({', '.join(bad)}); not merged"}
            break
        if waited >= wait_s:
            return {**out, "note": "CI still running on the public copy; publish again to merge when it passes"}
        sleep(15)
        waited += 15
    merge = f"/repos/{full}/pulls/{number}/merge"
    rebased = False
    if author:    # rebase: the one snapshot commit lands as it is, authored by publish.author
        try:
            gh.api("PUT", merge, {"sha": sha, "merge_method": "rebase"})
            rebased = True
        except ghmod.GitHubError as exc:
            if "-> 405" not in str(exc):          # 405: rebase not allowed there; anything else is a real failure
                raise
    if not rebased:
        # a squash commit is authored by whoever opened the PR (the App): a Co-authored-by trailer credits the owner
        gh.api("PUT", merge, {"sha": sha, "merge_method": "squash", "commit_title": message,
                              **({"commit_message": f"Co-authored-by: {author}"} if author else {})})
    try:
        gh.api("DELETE", f"/repos/{full}/git/refs/heads/{branch}")
        # An older snapshot that never merged (CI failed) is replaced by this one: close its PR.
        for old in gh.api("GET", f"/repos/{full}/pulls?state=open&per_page=50") or []:
            head = old.get("head") or {}
            if str(head.get("ref", "")).startswith(PUBLISH_BRANCH) and old["number"] != number \
                    and (head.get("repo") or {}).get("full_name") == full:
                gh.api("PATCH", f"/repos/{full}/pulls/{old['number']}", {"state": "closed"})
    except ghmod.GitHubError:
        pass
    return {**out, "updated": True}


def create(settings, name: str, account: str | None = None, visibility: str | None = None,
           gh_factory: Callable[[], ghmod.GitHub] | None = None, run: Callable = subprocess.run,
           owner: str | None = None, seed_from: str | None = None, seed_message: str | None = None,
           seed_author: str | None = None) -> dict[str, Any]:
    try:
        t = target(settings, account, visibility, owner)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    full = f"{t['account']}/{name}"
    private = t["visibility"] == "private"
    try:
        if t["kind"] == "org" and t["access"] == "token":     # the org's owners do not install Apps: the owner's own token
            if not t.get("token"):
                return {"ok": False, "error": f"{t['account']} uses your own token, and none is stored yet: Settings > GitHub > Add token"}
            gh = TokenGH(t["account"], settings.secret(t["token"]))
        else:
            app = gh_factory() if gh_factory else None
            gh = app.for_owner(t["account"]) if app else None
        existed = True
        try:
            if not gh:
                raise ghmod.GitHubError("no App")
            gh.repo_info(name)
        except ghmod.GitHubError:
            existed = False
            if t["kind"] == "org":
                if not gh:
                    return {"ok": False, "error": "ShipOps' GitHub App is not configured (git.app_id)"}
                gh.api("POST", f"/orgs/{t['account']}/repos", {"name": name, "private": private, "auto_init": False})
            elif t.get("user_token"):                    # the person authorized ShipOps' App: self-renewing user token
                from . import githubsetup
                user_api(githubsetup.user_access(settings, t["account"]), "POST", "/user/repos",
                         {"name": name, "private": private, "auto_init": False})
            elif t.get("token"):                         # fine-grained token of that personal account
                tok = settings.secret(t["token"])
                user_api(tok, "POST", "/user/repos", {"name": name, "private": private, "auto_init": False})
            elif t["gh_config_dir"]:
                env = {**os.environ, "GH_CONFIG_DIR": os.path.expanduser(t["gh_config_dir"])}
                res = run(["gh", "repo", "create", full, "--private" if private else "--public"],
                          capture_output=True, text=True, timeout=60, env=env)
                if res.returncode and "already exists" not in (res.stderr or ""):
                    return {"ok": False, "error": f"gh repo create {full}: {(res.stderr or '').strip()[:200]}"}
            else:
                return {"ok": False, "needs_owner": True, "repo": full, "visibility": t["visibility"],
                        "error": f"create an EMPTY {t['visibility']} repo {full} on GitHub (no README), then run "
                                 f"`shipops repo-create {name} --account {t['account']} --yes`"}
        if not gh:
            return {"ok": True, "repo": full, "existed": existed, "seeded": False, "protected": False,
                    "note": "ShipOps' GitHub App is not configured: not seeded or protected"}
        if seed_from:
            seeded = _seed(gh, name, seed_from, run, seed_message or "First public release", is_template=False,
                           author=seed_author)
        else:
            seeded = _seed(gh, name, settings.get("git.repo_helper.template_path", "~/projects/shipops-template"), run)
        update = None
        if isinstance(seeded, dict):
            update, seeded = seeded, False
        try:
            gh.protect_main(name)
            protected, why = True, None
        except ghmod.GitHubError as exc:            # e.g. a private repo on a free personal account
            protected, why = False, str(exc)[:160]
        return {"ok": True, "repo": full, "visibility": t["visibility"], "owner": t["owner"], "existed": existed,
                "seeded": seeded, "protected": protected, **({"protect_error": why} if why else {}),
                **(update or {})}
    except (ghmod.GitHubError, ValueError) as exc:
        return {"ok": False, "error": str(exc)[:300]}
