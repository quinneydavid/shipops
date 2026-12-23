"""GitHub App adapter: short-lived, repo-scoped tokens for VMs, PR facts for the merge guard, merges and tags.

The App private key never leaves this host: it is read through a secret reference, handed to openssl over a pipe
(never written to disk), and only the resulting tokens travel.
"""
from __future__ import annotations

import base64
import json
import re
import os
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign_rs256(message: bytes, private_key_pem: str) -> bytes:
    """RS256 with openssl; the key goes through an anonymous pipe (no file)."""
    r_fd, w_fd = os.pipe()
    os.write(w_fd, private_key_pem.encode() + (b"" if private_key_pem.endswith("\n") else b"\n"))
    os.close(w_fd)
    try:
        out = subprocess.run(["openssl", "dgst", "-sha256", "-sign", f"/dev/fd/{r_fd}"], input=message,
                             capture_output=True, pass_fds=(r_fd,), check=True)
    finally:
        os.close(r_fd)
    return out.stdout


def app_jwt(app_id: str, private_key_pem: str, now: int | None = None) -> str:
    now = now or int(time.time())
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": str(app_id)}).encode())
    signing_input = f"{header}.{payload}".encode()
    return f"{header}.{payload}.{_b64(sign_rs256(signing_input, private_key_pem))}"


class GitHub:
    def __init__(self, app_id: str, private_key_pem: str, org: str):
        self.app_id, self._key, self.org = app_id, private_key_pem, org
        self._inst: int | None = None
        self._full: tuple[str, float] | None = None

    # --- transport ------------------------------------------------------------------------------------------
    def _call(self, method: str, path: str, token: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "shipops"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raise GitHubError(f"{method} {path} -> {exc.code}: {exc.read().decode(errors='replace')[:300]}") from exc

    def installation_id(self) -> int:
        """The App's installation on `org`: an organization, or a personal account (the owner's own repos)."""
        if self._inst is None:
            jwt = app_jwt(self.app_id, self._key)
            try:
                self._inst = int(self._call("GET", f"/orgs/{self.org}/installation", jwt)["id"])
            except GitHubError as exc:
                if "-> 404" not in str(exc):
                    raise
                self._inst = int(self._call("GET", f"/users/{self.org}/installation", jwt)["id"])
        return self._inst

    def for_owner(self, owner: str) -> "GitHub":
        """The same App on another account (e.g. the owner's personal repos next to the org)."""
        return self if owner == self.org else GitHub(self.app_id, self._key, owner)

    # --- repositories (needs the App's administration permission) -----------------------------------------------
    def create_from_template(self, name: str, template: str, private: bool = True) -> dict[str, Any]:
        """New repo in the org from <org>/<template>. A repo created by the App joins an all-repositories install."""
        return self.api("POST", f"/repos/{self.org}/{template}/generate",
                        {"owner": self.org, "name": name, "private": private, "include_all_branches": False})

    def protect_main(self, repo: str, check: str = "ci") -> None:
        self.api("PUT", f"/repos/{self.org}/{repo}/branches/main/protection", {
            "required_status_checks": {"strict": False, "contexts": [check]}, "enforce_admins": False,
            "required_pull_request_reviews": {"required_approving_review_count": 0}, "restrictions": None,
            "allow_force_pushes": False, "allow_deletions": False})

    def token(self, repositories: list[str] | None = None,
              permissions: dict[str, str] | None = None) -> dict[str, Any]:
        """Installation token, optionally restricted to repos (names without owner) and permissions. 1 hour."""
        body: dict[str, Any] = {}
        if repositories:
            body["repositories"] = repositories
        if permissions:
            body["permissions"] = permissions
        jwt = app_jwt(self.app_id, self._key)
        out = self._call("POST", f"/app/installations/{self.installation_id()}/access_tokens", jwt, body or None)
        return {"token": out["token"], "expires_at": out.get("expires_at")}

    def _full_token(self) -> str:
        if not self._full or self._full[1] < time.time() + 120:
            t = self.token()
            self._full = (t["token"], time.time() + 3300)
        return self._full[0]

    def api(self, method: str, path: str, body: Any = None) -> Any:
        return self._call(method, path, self._full_token(), body)

    # --- facts for the guard ----------------------------------------------------------------------------------
    def pr(self, repo: str, number: int) -> dict[str, Any]:
        return self.api("GET", f"/repos/{self.org}/{repo}/pulls/{number}")

    def pr_files(self, repo: str, number: int) -> list[str]:
        """Every path the PR touches (renames: both names)."""
        out, page = [], 1
        while True:
            batch = self.api("GET", f"/repos/{self.org}/{repo}/pulls/{number}/files?per_page=100&page={page}") or []
            for f in batch:
                out.append(f["filename"])
                if f.get("previous_filename"):
                    out.append(f["previous_filename"])
            if len(batch) < 100:
                return out
            page += 1

    def checks(self, repo: str, sha: str) -> list[dict[str, Any]]:
        runs = self.api("GET", f"/repos/{self.org}/{repo}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
        status = self.api("GET", f"/repos/{self.org}/{repo}/commits/{sha}/status").get("statuses", [])
        out = [{"name": r["name"], "state": r.get("conclusion") or r.get("status")} for r in runs]
        out += [{"name": s["context"], "state": s["state"]} for s in status]
        return out

    # --- facts for the pipeline view (read-only) ------------------------------------------------------------------
    def repo_info(self, repo: str) -> dict[str, Any]:
        return self.api("GET", f"/repos/{self.org}/{repo}")

    def pulls(self, repo: str, limit: int = 5) -> list[dict[str, Any]]:
        """Newest pull requests first (open and closed)."""
        return self.api("GET", f"/repos/{self.org}/{repo}/pulls?state=all&sort=created&direction=desc&per_page={limit}")

    def commit(self, repo: str, ref: str) -> dict[str, Any]:
        return self.api("GET", f"/repos/{self.org}/{repo}/commits/{ref}")

    def check_runs(self, repo: str, sha: str) -> list[dict[str, Any]]:
        """Raw check runs (status, conclusion, started_at, completed_at, html_url) for the pipeline view."""
        return self.api("GET", f"/repos/{self.org}/{repo}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])

    def statuses(self, repo: str, sha: str) -> list[dict[str, Any]]:
        """Raw commit statuses (combined view: newest per context)."""
        return self.api("GET", f"/repos/{self.org}/{repo}/commits/{sha}/status").get("statuses", [])

    def job_log(self, repo: str, job_id: int, max_bytes: int = 2_000_000) -> str:
        """The plain-text log of one GitHub Actions job (the API answers with a redirect to a short-lived URL, which is
        fetched WITHOUT our token)."""
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        req = urllib.request.Request(f"{API}/repos/{self.org}/{repo}/actions/jobs/{int(job_id)}/logs", headers={
            "Authorization": f"Bearer {self._full_token()}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "shipops"})
        try:
            urllib.request.build_opener(NoRedirect).open(req, timeout=30)  # noqa: S310
            raise GitHubError("job log: expected a redirect")
        except urllib.error.HTTPError as exc:
            loc = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) else None
            if not loc:
                raise GitHubError(f"job log {job_id} -> {exc.code}") from exc
        with urllib.request.urlopen(urllib.request.Request(loc, headers={"User-Agent": "shipops"}), timeout=60) as r:  # noqa: S310
            return r.read(max_bytes).decode(errors="replace")

    def merge(self, repo: str, number: int, sha: str, method: str = "squash") -> dict[str, Any]:
        path, body = f"/repos/{self.org}/{repo}/pulls/{number}/merge", {"sha": sha, "merge_method": method}
        if method == "rebase":
            # each commit lands with its own author (a squash is credited to whoever opened the PR: the App). GitHub
            # answers 405 when the repo does not allow rebase merges or the branch cannot be rebased (merge commits,
            # conflicts): squash instead
            try:
                return {**self.api("PUT", path, body), "method": "rebase"}
            except GitHubError as exc:
                if not re.search(r"-> 405", str(exc)):
                    raise
                why = str(exc)[-160:]
            return {**self.merge(repo, number, sha, "squash"), "method": "squash", "rebase_refused": why}
        try:
            return self.api("PUT", path, body)
        except GitHubError as exc:
            # GitHub can answer 500 when it builds the squash message from a long PR (many commits): give it the
            # message ourselves (title + PR number, a short body) and try once more
            if method != "squash" or not re.search(r"-> 5\d\d", str(exc)):
                raise
            pr = self.pr(repo, number)
            title = f"{(pr.get('title') or f'PR {number}').strip()[:200]} (#{number})"
            return self.api("PUT", path, {**body, "commit_title": title,
                                          "commit_message": f"Squashed from {pr.get('commits', '?')} commits."})

    def tag(self, repo: str, name: str, sha: str) -> dict[str, Any]:
        return self.api("POST", f"/repos/{self.org}/{repo}/git/refs", {"ref": f"refs/tags/{name}", "sha": sha})

    def pr_patches(self, repo: str, number: int) -> list[dict]:
        """Each file of the PR with its unified diff ('patch'; absent for binary or very large files)."""
        out, page = [], 1
        while True:
            batch = self.api("GET", f"/repos/{self.org}/{repo}/pulls/{number}/files?per_page=100&page={page}") or []
            out += [{"filename": f["filename"], "patch": f.get("patch") or ""} for f in batch]
            if len(batch) < 100:
                return out
            page += 1

    def file(self, repo: str, path: str, ref: str = "main") -> str | None:
        try:
            out = self.api("GET", f"/repos/{self.org}/{repo}/contents/{path}?ref={ref}")
        except GitHubError:
            return None
        return base64.b64decode(out.get("content", "")).decode()

    def branch_sha(self, repo: str, branch: str = "main") -> str:
        return self.api("GET", f"/repos/{self.org}/{repo}/git/ref/heads/{branch}")["object"]["sha"]
