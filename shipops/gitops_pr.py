"""`gitops-pr <topic>` at the gate: a project changes its own deploy config in the GitOps repo, through ShipOps.

The VM sends a patch series (`git format-patch --stdout origin/main`, made in its read-only clone of the GitOps repo)
on stdin. The gate:
  1. reads the patch and refuses binary changes, file modes, and anything outside what the project may touch:
     - its own app folders (scope.paths) and new folders under `gitops.project_paths` that do not exist yet;
     - shared index files (`gitops.shared_files`, default every kustomization.yaml): only lines naming one of the
       project's own folders (e.g. `- ./myapp` in the parent kustomization), nothing else;
  2. refuses secrets: gitleaks on the added lines, and plain `kind: Secret` objects (use the secret store's
     ExternalSecret or the project's `secrets:`);
  3. applies it on top of the GitOps repo's main, pushes branch shipops/<project>/<topic> (force: the same topic
     replaces its earlier series) and opens the PR, or updates the open one, with ShipOps' App;
  4. records the PR (number, head) so the merge guard knows it is a ShipOps-checked PR. The owner merges it from the
     project chat with "merge N" like any other.

Settings:
  gitops:
    repo: <name in git.org>                 # default release.deploy_repo
    project_paths: ["kubernetes/apps/*/{project}", "kubernetes/apps/*/*/{project}"]
    shared_files: ["**/kustomization.yaml"]
    reviewers: [<github login>]             # asked to review each PR (optional)
    gitleaks_config: <path>                 # own gitleaks rules on the ShipOps host (default: gitleaks' built-in rules)
    max_patch_kib: 512
"""
from __future__ import annotations

import base64
import fnmatch
import json
import os
import posixpath
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any

from . import scope as scopemod

TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
DIFF_RE = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
SECRET_KIND_RE = re.compile(r"^\s*kind:\s*[\"']?Secret[\"']?\s*$")
DEFAULT_SHARED = ["**/kustomization.yaml"]


class PatchError(ValueError):
    pass


@dataclass
class FileChange:
    old: str
    new: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    binary: bool = False
    mode: bool = False
    new_file: bool = False
    deleted: bool = False

    @property
    def paths(self) -> set[str]:
        return {p for p in (self.old, self.new) if p and p != "/dev/null"}


HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def parse(patch: str) -> list[FileChange]:
    """Pure: every file a patch series (format-patch mbox or plain `git diff`) touches, with its added/removed lines.
    Hunk lines are counted from the @@ header, exactly as git applies them: nothing after a hunk can hide in it."""
    out: list[FileChange] = []
    cur: FileChange | None = None
    old_left = new_left = 0
    for line in patch.splitlines():
        if old_left > 0 or new_left > 0:                     # inside a hunk: every line belongs to it
            if line.startswith("\\"):                       # "\ No newline at end of file"
                continue
            tag, body = (line[:1], line[1:]) if line else (" ", "")
            if tag == "+":
                cur.added.append(body)
                new_left -= 1
            elif tag == "-":
                cur.removed.append(body)
                old_left -= 1
            elif tag == " ":
                old_left -= 1
                new_left -= 1
            else:
                raise PatchError(f"malformed hunk in {cur.new}")
            continue
        m = DIFF_RE.match(line)
        if line.startswith("diff ") and not m:
            raise PatchError(f"unsupported diff header (quoted or unusual path): {line[:100]}")
        if m:
            cur = FileChange(m.group(1), m.group(2))
            out.append(cur)
            continue
        if cur is None:
            continue
        h = HUNK_RE.match(line)
        if h:
            old_left = int(h.group(1)) if h.group(1) is not None else 1
            new_left = int(h.group(2)) if h.group(2) is not None else 1
            continue
        if line.startswith(("GIT binary patch", "Binary files ")):
            cur.binary = True
        elif line.startswith(("old mode", "new mode")) or (line.startswith("new file mode") and not line.endswith("100644")):
            cur.mode = True
        if line.startswith("new file mode"):
            cur.new_file = True
        elif line.startswith("deleted file mode"):
            cur.deleted = True
        elif line.startswith(("rename from", "rename to", "copy from", "copy to")):
            p = line.split(" ", 2)[2]
            if line.startswith(("rename from", "copy from")):
                cur.old = p
            else:
                cur.new = p
    if old_left > 0 or new_left > 0:
        raise PatchError("the patch ends inside a hunk (truncated?)")
    if not out:
        raise PatchError("no file changes in the patch (send `git format-patch --stdout origin/main`)")
    return out


def _line_names(line: str) -> str:
    """'  - ./myapp/  # comment' -> 'myapp'."""
    t = line.split("#", 1)[0].strip()
    t = re.sub(r"^-\s*", "", t).strip().strip("\"'")
    t = re.sub(r"^\./", "", t).rstrip("/")
    return t


def own_folder_names(changes: list[FileChange], sc: scopemod.Scope, files: dict[str, str]) -> set[str]:
    """Pure: the last part of every folder the project owns or creates in this patch."""
    names = {p.rstrip("/").rsplit("/", 1)[-1] for p in sc.paths}
    for c in changes:
        for p in c.paths:
            for pat in sc.new_paths:
                depth = pat.count("/") + 1
                parts = p.split("/")
                if len(parts) > depth and fnmatch.fnmatchcase("/".join(parts[:depth]), pat):
                    names.add(parts[depth - 1])
    return names


def index_of_own(path: str, changes: list[FileChange], sc: scopemod.Scope) -> bool:
    """Pure: is this shared index file in the folder directly above one of the project's folders (existing, or new in
    this patch)? Only that index lists the project; every other app's index stays out of reach."""
    parent = posixpath.dirname(path)
    folders = list(sc.paths)
    for c in changes:
        for p in c.paths:
            for pat in sc.new_paths:
                depth = pat.count("/") + 1
                parts = p.split("/")
                if len(parts) > depth and fnmatch.fnmatchcase("/".join(parts[:depth]), pat):
                    folders.append("/".join(parts[:depth]))
    return any(posixpath.dirname(f.rstrip("/")) == parent for f in folders)


def check(changes: list[FileChange], sc: scopemod.Scope, files: dict[str, str],
          shared: list[str] | None = None) -> list[str]:
    """Pure: every reason to refuse this patch (empty = allowed)."""
    problems: list[str] = []
    shared = shared or DEFAULT_SHARED
    names = own_folder_names(changes, sc, files)
    for c in changes:
        if c.binary:
            problems.append(f"{c.new}: binary changes are not accepted")
        if c.mode:
            problems.append(f"{c.new}: file mode changes are not accepted")
        for p in sorted(c.paths):
            if scopemod.allowed(p, sc, files):
                continue
            if any(fnmatch.fnmatchcase(p, g) or fnmatch.fnmatchcase(p, g.removeprefix("**/")) for g in shared) \
                    and not c.new_file and not c.deleted and index_of_own(p, changes, sc):
                bad = [ln for ln in c.added + c.removed if ln.strip() and _line_names(ln).split("/")[0] not in names]
                if bad:
                    problems.append(f"{p}: shared file, only lines naming this project's own folder ({', '.join(sorted(names)) or 'none yet'}) "
                                    f"may change; refused: {bad[0].strip()[:80]!r}")
                continue
            problems.append(f"{p}: outside this project's folders ({', '.join(sc.paths) or 'none yet'}; new folders: "
                            f"{', '.join(x + '/' for x in sc.new_paths)}). For another app's or the platform's config, declare it in "
                            "project.yaml needs (connections, integrations) or needs.requests, or file `shipops request`")
        for i, ln in enumerate(c.added):
            if SECRET_KIND_RE.match(ln) and not any(c.added[j].strip().startswith(("apiVersion: external-secrets", "apiVersion: bitnami"))
                                                     for j in range(max(0, i - 3), min(len(c.added), i + 3))):
                problems.append(f"{c.new}: a plain `kind: Secret` is not accepted (secret values never go through Git: "
                                "use an ExternalSecret from the secret store, or declare `secrets:` in project.yaml)")
                break
    return problems


def scan_secrets(changes: list[FileChange], run=subprocess.run, config: str | None = None) -> list[str]:
    """gitleaks over the added lines only (file by file, so findings name the file). Fails closed."""
    with tempfile.TemporaryDirectory(prefix="shipops-gl-") as d:
        for i, c in enumerate(changes):
            if c.added:
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", c.new)[-120:]
                with open(os.path.join(d, f"{i:03d}-{safe}"), "w") as f:
                    f.write("\n".join(c.added) + "\n")
        report = os.path.join(d, "report.json")
        cmd = ["gitleaks", "detect", "--no-git", "--source", d, "--redact", "--no-banner", "--exit-code", "3",
               "--report-format", "json", "--report-path", report]
        if config:
            cmd += ["--config", config]
        try:
            r = run(cmd, capture_output=True, text=True, timeout=120)
        except FileNotFoundError:
            return ["secret scan unavailable (gitleaks is not installed on the ShipOps host): refused"]
        if r.returncode == 0:
            return []
        if r.returncode != 3:
            return [f"secret scan failed ({(r.stderr or '').strip()[-160:]}): refused"]
        try:
            found = json.load(open(report))
        except (OSError, ValueError):
            found = []
        files = sorted({re.sub(r"^\d{3}-", "", os.path.basename(f.get("File", ""))) for f in found}) or ["?"]
        rules = sorted({f.get("RuleID", "?") for f in found})
        return [f"possible secret in the patch ({', '.join(rules)}; {', '.join(files)}): refused. Secrets never go through Git"]


def pr_body(project: str, topic: str, changes: list[FileChange], sc: scopemod.Scope, subjects: list[str]) -> str:
    files = sorted({p for c in changes for p in c.paths})
    commits = "\n".join(f"- {s}" for s in subjects) or "- (no commit messages)"
    return (f"Deploy config change for **{project}** (`{topic}`), sent by the project's agent through the ShipOps gate.\n\n"
            f"{commits}\n\nFiles ({len(files)}):\n" + "\n".join(f"- `{f}`" for f in files) +
            f"\n\nChecked by ShipOps: only this project's folders ({', '.join(f'`{p}`' for p in sc.paths) or 'new folder'})"
            " and its own lines in shared index files; no secrets (gitleaks).\n\n"
            "Merge on the owner's word: \"merge <number>\" in the project chat.")


def subjects(patch: str) -> list[str]:
    return [ln[len("Subject:"):].strip().removeprefix("[PATCH]").strip()
            for ln in patch.splitlines() if ln.startswith("Subject:")][:20]


# --- applying and pushing (side effects) -----------------------------------------------------------------------------

def _git_env(token: str) -> dict[str, str]:
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}"}


def push_series(org: str, repo: str, branch: str, patch: str, token: str, committer: tuple[str, str],
                expected: set[str] | None = None, run=subprocess.run) -> str:
    """Clone main (blobs on demand), `git am -3` the series, check that git changed exactly the files that were
    checked, force-push to the branch. Returns the new head SHA."""
    env = _git_env(token)
    env.update({"GIT_COMMITTER_NAME": committer[0], "GIT_COMMITTER_EMAIL": committer[1]})
    with tempfile.TemporaryDirectory(prefix="shipops-gitops-") as d:
        def git(*a: str, inp: str | None = None) -> str:
            r = run(["git", *a], cwd=d, env=env, input=inp, capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                raise PatchError(f"git {a[0]}: {(r.stderr or r.stdout).strip()[-300:]}")
            return r.stdout
        git("clone", "--quiet", "--filter=blob:none", "--branch", "main", "--single-branch",
            f"https://github.com/{org}/{repo}.git", ".")
        try:
            git("am", "-3", "--keep-cr", "--committer-date-is-author-date", inp=patch)
        except PatchError as exc:
            raise PatchError(f"the patch does not apply on {repo} main ({exc}). Fetch the GitOps repo, rebase your "
                             "branch on origin/main and send it again") from None
        changed = set(git("diff", "--name-only", "--no-renames", "origin/main", "HEAD").split())
        if expected is not None and not changed <= expected:
            raise PatchError(f"git changed files the check did not see: {', '.join(sorted(changed - expected))[:200]}: refused")
        git("push", "--quiet", "--force", "origin", f"HEAD:refs/heads/{branch}")
        return git("rev-parse", "HEAD").strip()


def pr_title(project: str, subjects: list[str], topic: str) -> str:
    """Pure: "<project>: <what>", without doubling a prefix the commit subject already has ("shipops: x" stays one)."""
    what = subjects[0] if len(subjects) == 1 else topic.replace("-", " ")
    prefix = f"{project}:"
    while what.lower().startswith(prefix.lower()):
        what = what[len(prefix):].lstrip()
    return f"{project}: {what}"[:120]


def open_or_update(gh, repo: str, branch: str, title: str, body: str, reviewers: list[str] | None = None) -> dict[str, Any]:
    prs = gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?head={gh.org}:{branch}&state=open") or []
    if prs:
        pr = prs[0]
        gh.api("PATCH", f"/repos/{gh.org}/{repo}/pulls/{pr['number']}", {"title": title, "body": body})
        return {"number": pr["number"], "url": pr.get("html_url"), "updated": True}
    pr = gh.api("POST", f"/repos/{gh.org}/{repo}/pulls", {"title": title, "head": branch, "base": "main", "body": body})
    if reviewers:
        try:
            gh.api("POST", f"/repos/{gh.org}/{repo}/pulls/{pr['number']}/requested_reviewers", {"reviewers": reviewers})
        except Exception:  # noqa: BLE001 - a missing reviewer never fails the PR
            pass
    return {"number": pr["number"], "url": pr.get("html_url"), "updated": False}


def submit(settings, reg, project: dict, topic: str, patch: str, gh, files: dict[str, str] | None = None,
           run=subprocess.run) -> dict[str, Any]:
    """The whole gate command. Returns the gate's JSON answer."""
    name = project["name"]
    if not TOPIC_RE.match(topic or ""):
        return {"ok": False, "error": "usage: gitops-pr <topic>  (topic: lowercase letters, digits, '-'; e.g. add-worker)"}
    repo = scopemod.gitops_repo(settings)
    if not repo:
        return {"ok": False, "error": "no GitOps repo configured (gitops.repo)"}
    if len(patch.encode()) > int(settings.get("gitops.max_patch_kib", 512)) * 1024:
        return {"ok": False, "refused": ["patch too large (gitops.max_patch_kib)"]}
    try:
        changes = parse(patch)
    except PatchError as exc:
        return {"ok": False, "error": str(exc)}
    if files is None:
        from . import release
        files = release.repo_yaml_files(gh, repo, "main", prefixes=scopemod.GITOPS_PREFIXES)
    sc = scopemod.load(settings, reg, project, gh, files=files)
    problems = check(changes, sc, files, settings.get("gitops.shared_files"))
    problems += scan_secrets(changes, run=run, config=settings.get("gitops.gitleaks_config"))   # default: gitleaks' rules
    if problems:
        reg.audit("gate", "gitops-pr-refused", name, topic=topic, problems=problems[:10])
        return {"ok": False, "refused": problems}
    branch = f"shipops/{name}/{topic}"
    subj = subjects(patch)
    token = gh.token(repositories=[repo], permissions={"contents": "write", "metadata": "read"})["token"]
    try:
        sha = push_series(gh.org, repo, branch, patch, token,
                          (settings.get("git.author_name") or "ShipOps", settings.get("git.author_email") or "shipops@localhost"),
                          expected={p for c in changes for p in c.paths}, run=run)
    except PatchError as exc:
        return {"ok": False, "error": str(exc)}
    title = pr_title(name, subj, topic)
    pr = open_or_update(gh, repo, branch, title, pr_body(name, topic, changes, sc, subj), settings.get("gitops.reviewers"))
    x = (reg.get(name) or {}).get("extra") or {}
    new_folders = sorted({"/".join(p.split("/")[:pat.count("/") + 1]) for c in changes for p in c.paths
                          for pat in sc.new_paths if scopemod.may_create(p, sc, files)
                          and fnmatch.fnmatchcase("/".join(p.split("/")[:pat.count("/") + 1]), pat)})
    reg.update(name, extra={"gitops_prs": {**(x.get("gitops_prs") or {}), str(pr["number"]): {
        "repo": repo, "branch": branch, "sha": sha, "topic": topic, "files": sorted({p for c in changes for p in c.paths})[:50]}},
        **({"gitops_paths": sorted(set(x.get("gitops_paths") or []) | set(new_folders))} if new_folders else {})})
    reg.audit("gate", "gitops-pr", name, repo=repo, number=pr["number"], sha=sha, topic=topic)
    return {"ok": True, "repo": repo, "number": pr["number"], "url": pr["url"], "branch": branch, "sha": sha,
            "updated": pr["updated"],
            "next": f"CI runs on {repo}#{pr['number']}; when green, the owner says \"merge {pr['number']}\" "
                    f"(you run: shipops merge {repo} {pr['number']} {sha[:12]})"}


def owned(project_extra: dict, repo: str, number: int, head_sha: str) -> bool:
    """Pure: is this GitOps PR one ShipOps made or checked for the project, at this exact head?"""
    rec = (project_extra.get("gitops_prs") or {}).get(str(number))
    if rec and rec.get("repo") == repo and rec.get("sha") == head_sha:
        return True
    rel = project_extra.get("release") or {}
    if rel.get("deploy_repo") == repo and number in (rel.get("pr"), rel.get("build_pr")):
        return True
    rpr = (project_extra.get("routes") or {}).get("_pr") or {}
    if rpr.get("number") == number and rpr.get("repo") == repo:
        return True
    npr = project_extra.get("needs_prs") or {}
    return any(v.get("number") == number and v.get("repo") == repo for v in npr.values() if isinstance(v, dict))


def known_head(project_extra: dict, repo: str, number: int) -> str | None:
    """The head sha ShipOps recorded when it opened or checked this GitOps PR for the project (None: not one of its)."""
    rec = (project_extra.get("gitops_prs") or {}).get(str(number))
    if rec and rec.get("repo") == repo and rec.get("sha"):
        return rec["sha"]
    rel = project_extra.get("release") or {}
    if rel.get("deploy_repo") == repo:
        if rel.get("build_pr") == number and rel.get("build_pr_head"):
            return rel["build_pr_head"]
        if rel.get("pr") == number and rel.get("pr_head"):
            return rel["pr_head"]
    return None
