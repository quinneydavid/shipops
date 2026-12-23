"""`shipops publish <name>`: make a project public as a FRESH repo in its owner's public account.

The private repo is never flipped or transferred: its history can hold things that must not go out. Publishing takes a
snapshot of main (files only, no history), scans it, and pushes it as the first commit of a new public repo:
  1. snapshot of <private repo>@main through ShipOps' App (read-only token for that repo)
  2. exclusions removed (publish.exclude, default: .shipops/)
  3. scans, any finding stops everything:
       - gitleaks (publish.gitleaks_config: your rules, e.g. personal data) on the files
       - trufflehog filesystem (verified and unverified)
       - internal names: private IP ranges, *.lan, and every pattern in publish.forbidden (hostnames, domains, names)
     A finding the repo's own .gitleaks.toml allowlists (paths + regexes) is not one for the name scan either.
  4. the public repo (owner's public account, or --to, or publish.projects.<name>.to) created and seeded with the snapshot, main protected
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


def repo_allowlists(root: Path) -> list[dict[str, list]]:
    """The [[allowlists]] / [allowlist] entries of the repo's own .gitleaks.toml: compiled paths and regexes."""
    f = root / ".gitleaks.toml"
    if not f.is_file():
        return []
    try:
        import tomllib
        doc = tomllib.loads(f.read_text())
    except (ValueError, OSError):
        return []
    raw = list(doc.get("allowlists") or []) + ([doc["allowlist"]] if isinstance(doc.get("allowlist"), dict) else [])
    out = []
    for a in raw:
        try:
            out.append({"paths": [re.compile(x) for x in a.get("paths") or []],
                        "regexes": [re.compile(x) for x in a.get("regexes") or []]})
        except re.error:
            continue
    return [a for a in out if a["paths"] or a["regexes"]]


def allowed(rel: str, line: str, match: str, lists: list[dict[str, list]]) -> bool:
    """True when one allowlist covers this hit: its paths (if any) match the file and its regexes (if any) the line."""
    for a in lists:
        if a["paths"] and not any(p.search(rel) for p in a["paths"]):
            continue
        if a["regexes"] and not any(r.search(line) or r.search(match) for r in a["regexes"]):
            continue
        return True
    return False


def internal_hits(root: Path, extra: list[str]) -> list[str]:
    """Pure: 'path:line: match' for every internal name in the snapshot's text files (the repo's own
    .gitleaks.toml allowlists apply)."""
    pats = [re.compile(p, re.I) for p in INTERNAL + list(extra or [])]
    lists = repo_allowlists(root)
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
                    rel = str(f.relative_to(root))
                    if not allowed(rel, line, m.group(0), lists):
                        hits.append(f"{rel}:{n}: {m.group(0)}")
                    break
    return hits


def _lists_from_text(text: str | None) -> list[dict[str, list]]:
    if not text:
        return []
    d = Path(tempfile.mkdtemp(prefix="shipops-gl-"))
    try:
        (d / ".gitleaks.toml").write_text(text)
        return repo_allowlists(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def excluded(rel: str, exclude: list[str]) -> bool:
    """True when rel is under one of the publish exclusions (glob or directory prefix)."""
    from fnmatch import fnmatch
    for pat in exclude or []:
        p = pat.rstrip("/")
        if rel == p or rel.startswith(p + "/") or fnmatch(rel, p):
            return True
    return False


def added_hits(patches: list[dict], extra: list[str], gitleaks_toml: str | None = None,
               exclude: list[str] | None = None) -> list[str]:
    """Pure: internal names on the lines a PR ADDS ('path:+line: match'), the repo allowlists and exclusions applied."""
    pats = [re.compile(p, re.I) for p in INTERNAL + list(extra or [])]
    lists = _lists_from_text(gitleaks_toml)
    hits = []
    for f in patches:
        rel = f.get("filename", "")
        if excluded(rel, exclude or []):
            continue
        n = 0
        for line in (f.get("patch") or "").splitlines():
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
            if m:
                n = int(m.group(1))
                continue
            if line.startswith("-"):
                continue
            if line.startswith("+"):
                body = line[1:]
                for p in pats:
                    mm = p.search(body)
                    if mm:
                        if not allowed(rel, body, mm.group(0), lists):
                            hits.append(f"{rel}:{n}: {mm.group(0)}")
                        break
            n += 1
    return hits


def hint(problem: str) -> str:
    """What to do about one finding, in a few words."""
    if problem.startswith(("gitleaks", "trufflehog")):
        return "a secret: take it out, rotate it, load it from the environment or a secret store"
    m = problem.rsplit(": ", 1)[-1]
    if re.fullmatch(r"[\d.]+", m):
        return ("a private address: in code read it from config or an env var; in tests and docs use a documentation "
                "address (192.0.2.x, 198.51.100.x, 203.0.113.x)")
    if m.lower().endswith(".lan"):
        return "a LAN name: read it from config or an env var; in tests and docs use <name>.example"
    return "matches publish.forbidden: take it out or read it from config"


def report(problems: list[str], limit: int = 200) -> str:
    """Findings grouped by what to do, each with its file and line."""
    if not problems:
        return "clean: nothing that may not go public"
    groups: dict[str, list[str]] = {}
    for p in problems:
        groups.setdefault(hint(p), []).append(p)
    out = [f"{len(problems)} finding(s) that may not go public:"]
    shown = 0
    for h, ps in groups.items():
        out.append(f"\n{h} ({len(ps)}):")
        for p in ps:
            if shown >= limit:
                break
            out.append(f"  {p}")
            shown += 1
    if shown < len(problems):
        out.append(f"\n... and {len(problems) - shown} more")
    out.append("\nA real false positive: allowlist it in the repo's .gitleaks.toml ([[allowlists]] paths + regexes).")
    return "\n".join(out)


def is_published(settings, project: dict, project_yaml: str | None = None) -> bool:
    """Public now or meant to go public: the public mark, a public copy, or a publish.projects entry."""
    x = project.get("extra") or {}
    return bool(x.get("public") or x.get("public_repo") or x.get("release_repo")
                or project_conf(settings, project["name"], project_yaml))


def scan_tree(root: Path, settings, project_name: str, run: Callable = subprocess.run) -> list[str]:
    """The publish scans on a working tree, publish exclusions removed first."""
    py = root / "project.yaml"
    pyaml = py.read_text(errors="replace") if py.is_file() else None
    ex = list(settings.get("publish.exclude") or [".shipops/"]) + list(project_conf(settings, project_name, pyaml).get("exclude") or [])
    for pat in ex:
        for p in list(root.glob(pat.rstrip("/"))):
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return scans(root, settings, run)


def gitleaks_allowed(root: Path, finding: dict) -> bool:
    """A gitleaks finding the repo's own .gitleaks.toml allowlists. With the platform config (--config) gitleaks reads
    only that file, so the repo's [[allowlists]] are applied here, to every rule (acme request #95)."""
    lists = repo_allowlists(root)
    if not lists:
        return False
    rel = str(finding.get("File") or "").replace(str(root) + "/", "")
    line = ""
    try:
        lines = (root / rel).read_text(errors="replace").splitlines()
        n = int(finding.get("StartLine") or 0)
        line = lines[n - 1] if 0 < n <= len(lines) else ""
    except (OSError, ValueError):
        pass
    return allowed(rel, line, "", lists)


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
            kept = [x for x in found if not gitleaks_allowed(root, x)]
            problems += [f"gitleaks: {x.get('RuleID')} in {x.get('File', '').replace(str(root) + '/', '')}:{x.get('StartLine')}"
                         for x in kept] or ([] if found else ["gitleaks: findings (report unreadable)"])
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
    """Files of <gh.org>/<repo>@main into dest (no .git), submodule links in repos.gitlinks_file(dest). Returns the
    commit it came from."""
    tok = gh.token(repositories=[repo], permissions={"contents": "read", "metadata": "read"})["token"]
    auth = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    r = run(["git", "-c", f"http.extraHeader=Authorization: Basic {auth}", "clone", "-q", "--depth", "1",
             f"https://github.com/{gh.org}/{repo}.git", str(dest)], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise ghmod.GitHubError(f"clone {gh.org}/{repo}: {(r.stderr or '').strip()[:200]}")
    sha = run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    # submodule links (mode 160000) are no files to copy: keep them beside the snapshot for the public commit
    staged = run(["git", "-C", str(dest), "ls-files", "-s", "-z"], capture_output=True, text=True).stdout
    links = [(path, meta.split()[1]) for meta, _, path in (e.partition("\t") for e in staged.split("\0") if e)
             if meta.startswith("160000 ") and not excluded(path, exclude)]
    if links:
        repos.gitlinks_file(dest).write_text("".join(f"{sha_} {path}\n" for path, sha_ in links))
    shutil.rmtree(dest / ".git", ignore_errors=True)
    for pat in exclude:
        for p in list(dest.glob(pat.rstrip("/"))):
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return sha


TAG_RE = re.compile(r"^v\d+\.\d+\.\d+([-.][0-9A-Za-z.-]+)?$")


def _tag_commit(src_gh, src_repo: str, r: dict) -> str:
    o = r.get("object") or {}
    if o.get("type") == "tag":
        return ((src_gh.api("GET", f"/repos/{src_gh.org}/{src_repo}/git/tags/{o['sha']}") or {}).get("object") or {}).get("sha", "")
    return o.get("sha", "")


def same_public_tree(src_gh, src_repo: str, tag_sha: str, src_sha: str, exclude: list[str]) -> bool:
    """True when every file changed between the tagged commit and the published one is left out of the public copy
    (e.g. only project.yaml changed after the release tag): the public tree is the tagged release's."""
    cmp = src_gh.api("GET", f"/repos/{src_gh.org}/{src_repo}/compare/{tag_sha}...{src_sha}") or {}
    if cmp.get("status") not in ("ahead", "identical"):
        return False
    files = cmp.get("files") or []
    if len(files) >= 300:                                 # the API caps the list: never guess
        return False
    return all(excluded(f.get("filename", ""), exclude) and
               (not f.get("previous_filename") or excluded(f["previous_filename"], exclude)) for f in files)


def carry_tags(src_gh, src_repo: str, dst_gh, dst_repo: str, src_sha: str, exclude: list[str] | None = None) -> dict[str, Any]:
    """The private repo's release tags (vX.Y.Z) on the published commit go onto the public copy's main, so its own
    tag-triggered workflows (GitHub releases, installers) run there. Also the newest release tag behind the published
    commit when only left-out paths changed since it (same public tree). A tag already on the public copy is left alone."""
    try:
        refs = src_gh.api("GET", f"/repos/{src_gh.org}/{src_repo}/git/matching-refs/tags/v") or []
        names = [r["ref"].split("/", 2)[2] for r in refs
                 if (r.get("object") or {}).get("sha") == src_sha and TAG_RE.match(r["ref"].split("/", 2)[2])]
        for r in refs:                                   # annotated tags: the tag object points at the commit
            n = r["ref"].split("/", 2)[2]
            if (r.get("object") or {}).get("type") == "tag" and TAG_RE.match(n) and n not in names:
                obj = src_gh.api("GET", f"/repos/{src_gh.org}/{src_repo}/git/tags/{r['object']['sha']}") or {}
                if (obj.get("object") or {}).get("sha") == src_sha:
                    names.append(n)
        if not names and exclude is not None:
            def ver(n):
                return tuple(int(x) for x in re.findall(r"\d+", n)[:3])
            newest = sorted((r for r in refs if TAG_RE.match(r["ref"].split("/", 2)[2])),
                            key=lambda r: ver(r["ref"].split("/", 2)[2]), reverse=True)[:1]
            for r in newest:
                sha = _tag_commit(src_gh, src_repo, r)
                if sha and same_public_tree(src_gh, src_repo, sha, src_sha, exclude):
                    names.append(r["ref"].split("/", 2)[2])
        if not names:
            return {}
        head = dst_gh.branch_sha(dst_repo)
        made, kept = [], []
        for n in sorted(names):
            try:
                dst_gh.tag(dst_repo, n, head)
                made.append(n)
            except ghmod.GitHubError:
                kept.append(n)                           # already there (never moved)
        return {"tags": made, **({"tags_existing": kept} if kept else {})}
    except ghmod.GitHubError as exc:
        return {"tag_error": str(exc)[:200]}


def went_out(res: dict[str, Any]) -> bool:
    """Pure: this publish put something new on the public copy: its first commit, a merged update or a release tag."""
    return bool(res.get("ok") and (res.get("seeded") or res.get("updated") or res.get("tags")))


NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def yaml_conf(text: str | None) -> tuple[dict[str, Any], list[str]]:
    """Pure: project.yaml `publish: {name, account, exclude}` as {to, exclude}, plus problems (bad entries left out).
    The project chooses its public repo's name and what stays out; the account must be one of its owner's."""
    import yaml
    try:
        doc = yaml.safe_load(text or "") or {}
    except yaml.YAMLError:
        return {}, ["project.yaml is not valid YAML"]
    pub = doc.get("publish") if isinstance(doc, dict) else None
    if not pub:
        return {}, []
    if not isinstance(pub, dict):
        return {}, ["project.yaml publish: a mapping {name, account, exclude}"]
    out: dict[str, Any] = {}
    probs = []
    name, acct = pub.get("name"), pub.get("account")
    if name is not None and not NAME_RE.match(str(name)):
        probs.append("publish.name: letters, digits, '.', '_' and '-'")
        name = None
    if acct is not None and not NAME_RE.match(str(acct)):
        probs.append("publish.account: a GitHub account name")
        acct = None
    if name or acct:
        out["to"] = f"{acct or ''}/{name or ''}"
    ex = pub.get("exclude") or []
    if not isinstance(ex, list):
        probs.append("publish.exclude: a list of paths")
        ex = []
    good = [str(x) for x in ex if isinstance(x, str) and x and not x.startswith("/") and ".." not in x.split("/")]
    if len(good) != len(ex):
        probs.append("publish.exclude: relative paths inside the repo only")
    if good:
        out["exclude"] = good
    return out, probs


def project_conf(settings, name: str, project_yaml: str | None = None) -> dict[str, Any]:
    """Where one project publishes and what it leaves out: project.yaml `publish:` (the project's own choice), with
    Settings publish.projects.<name> ({to: account[/repo], exclude}) winning per key; exclusions add up."""
    c = (settings.get("publish.projects") or {}).get(name) or {}
    c = c if isinstance(c, dict) else {}
    y, _ = yaml_conf(project_yaml)
    out = {**y, **{k: v for k, v in c.items() if k != "exclude"}}
    ex = list(y.get("exclude") or []) + [x for x in (c.get("exclude") or []) if x not in (y.get("exclude") or [])]
    if ex:
        out["exclude"] = ex
    return out


def publish(settings, project: dict, gh_factory: Callable[[], ghmod.GitHub], *, to: str | None = None,
            as_name: str | None = None, yes: bool = False, run: Callable = subprocess.run) -> dict[str, Any]:
    src = project.get("repo")
    if not src or "/" not in src:
        return {"ok": False, "error": f"{project['name']} has no repo"}
    try:
        app = gh_factory()
        pyaml = app.for_owner(src.split("/")[0]).file(src.split("/")[1], "project.yaml")
    except Exception:  # noqa: BLE001 - no project.yaml or not readable: settings only
        app, pyaml = None, None
    conf = project_conf(settings, project["name"], pyaml)
    if not to and not as_name and conf.get("to"):
        to, _, as_name = str(conf["to"]).partition("/")
        to, as_name = to or None, as_name or None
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
        app = app or gh_factory()
        sha = snapshot(app.for_owner(src.split("/")[0]), src.split("/")[1], work / "s",
                       list(settings.get("publish.exclude") or [".shipops/"]) + list(conf.get("exclude") or []), run)
        problems = scans(work / "s", settings, run)
        files = sum(1 for f in (work / "s").rglob("*") if f.is_file())
        plan = {"from": f"{src}@{sha[:12]}", "to": dest_repo, "files": files, "owner": t["owner"]}
        if problems:
            return {"ok": False, "refused": problems[:40], "more": max(0, len(problems) - 40), **plan}
        author = repos.normalize_author(str(conf.get("author") or settings.get("publish.author") or "")) or None
        if author and not repos.AUTHOR_RE.fullmatch(author):
            return {"ok": False, "error": f"publish author {author!r} is not 'Name <email>'", **plan}
        if author:
            plan["author"] = author
        if not yes:
            return {"ok": True, "dry_run": True, **plan}
        res = repos.create(settings, name, t["account"], "public", gh_factory=gh_factory, run=run, seed_from=str(work / "s"),
                           seed_message=f"Public release of {name} from {src.split('/')[1]}@{sha[:12]}",
                           seed_author=author)
        if res.get("ok") and (res.get("seeded") or res.get("updated") or "already matches" in str(res.get("note") or "")):
            res.update(carry_tags(app.for_owner(src.split("/")[0]), src.split("/")[1],
                                  app.for_owner(t["account"]), name, sha,
                                  list(settings.get("publish.exclude") or [".shipops/"]) + list(conf.get("exclude") or [])))
        return {**res, **plan}
    except ghmod.GitHubError as exc:
        return {"ok": False, "error": str(exc)[:300]}
    finally:
        shutil.rmtree(work, ignore_errors=True)
