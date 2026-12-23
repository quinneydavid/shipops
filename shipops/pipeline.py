"""Live CI/CD pipeline per project: commit -> pull request -> checks -> image built -> deployed -> live.

Pure functions turn raw facts (GitHub pull request, commit and check runs; a registry tag lookup; a GitOps object;
a URL probe) into stages, each with a state (pending | running | passed | failed | skipped), times, a detail line and
a link. They are unit-tested with fixtures. The collectors around them are thin, read-only and failure-tolerant:
anything not configured, or not reachable, becomes a skipped stage with the reason, never an exception. Results are
cached and refreshed in the background (at most once a minute per project), like the doctor cache.

Settings (all optional, see shipops.example.yaml):
  pipeline.poll_seconds          60
  pipeline.registry_url          OCI distribution API base (any v2 registry, Harbor included)
  pipeline.registry_project      image path prefix: image = <registry_project>/<project> unless set per project
  pipeline.registry_credential   secret REFERENCE (env:/file:/vault:) to "user:password" or a bearer token
  pipeline.registry_link         optional UI link template with {image} and {tag}
  pipeline.tag_formats           tags tried for a commit, default ["{sha}", "{short}", "sha-{short}"]
  pipeline.kubeconfig            path to a READ-ONLY kubeconfig (Flux objects); unset = deploy stage skipped
  pipeline.gitops_namespace      default flux-system
  pipeline.projects.<name>:      repo, branch, image, live_url, gitops: {kind: Kustomization|HelmRelease, name, namespace}
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Callable

STAGES = ("commit", "pr", "ci", "image", "deploy", "live")
LABELS = {"commit": "Commit", "pr": "Pull request", "ci": "Checks", "image": "Image", "deploy": "Deployed",
          "live": "Live"}
STATES = ("pending", "running", "passed", "failed", "skipped")
DEFAULT_TAGS = ("{sha}", "{short}", "sha-{short}")
POLL_SECONDS = 60
CONFLICT_RECHECK = 900

FAIL_CONCLUSIONS = {"failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}
OK_CONCLUSIONS = {"success", "neutral", "skipped"}


def ts(value: Any) -> float | None:
    """GitHub/Kubernetes ISO time -> epoch seconds (None when missing or unreadable)."""
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def stage(key: str, state: str, detail: str = "", started: float | None = None, finished: float | None = None,
          link: str | None = None, **more: Any) -> dict[str, Any]:
    assert state in STATES, state
    return {"key": key, "label": LABELS[key], "state": state, "detail": detail, "started": started,
            "finished": finished, "link": link, **more}


def skipped(key: str, reason: str) -> dict[str, Any]:
    return stage(key, "skipped", reason)


def short(sha: str | None) -> str:
    return (sha or "")[:7]


# --- pure: facts -> stages ----------------------------------------------------------------------------------------
def tracked_change(pulls: list[dict] | None, main_sha: str | None) -> dict[str, Any]:
    """Which change the pipeline follows: the newest pull request while it is open (its head commit), otherwise the
    default branch's head (with the newest PR when that PR's merge produced it)."""
    pr = (pulls or [None])[0]
    if pr and pr.get("state") == "open":
        return {"sha": (pr.get("head") or {}).get("sha"), "pr": pr, "merged": False}
    if pr and pr.get("merged_at") and pr.get("merge_commit_sha") and pr.get("merge_commit_sha") == main_sha:
        return {"sha": main_sha, "pr": pr, "merged": True}
    return {"sha": main_sha, "pr": None, "merged": True, "last_pr": pr}


def commit_stage(commit: dict | None, sha: str | None, repo_url: str | None) -> dict[str, Any]:
    if not sha:
        return skipped("commit", "no commit found")
    c = (commit or {}).get("commit") or {}
    when = ts((c.get("committer") or {}).get("date") or (c.get("author") or {}).get("date"))
    title = (c.get("message") or "").splitlines()[0][:120] if c.get("message") else ""
    link = (commit or {}).get("html_url") or (f"{repo_url}/commit/{sha}" if repo_url else None)
    return stage("commit", "passed", f"{short(sha)} {title}".strip(), started=when, finished=when, link=link,
                 sha=sha)


def pr_stage(change: dict[str, Any]) -> dict[str, Any]:
    pr = change.get("pr")
    if not pr:
        last = change.get("last_pr")
        if last and last.get("state") == "closed" and not last.get("merged_at"):
            return skipped("pr", f"#{last.get('number')} closed without merge; following the default branch")
        return skipped("pr", "pushed to the default branch, no pull request")
    num, opened, link = pr.get("number"), ts(pr.get("created_at")), pr.get("html_url")
    title = (pr.get("title") or "")[:120]
    if pr.get("merged_at"):
        return stage("pr", "passed", f"#{num} merged: {title}", started=opened, finished=ts(pr.get("merged_at")),
                     link=link, number=num)
    if pr.get("state") == "open":
        word = "draft" if pr.get("draft") else "open, waiting for merge"
        return stage("pr", "running", f"#{num} {word}: {title}", started=opened, link=link, number=num)
    return stage("pr", "skipped", f"#{num} closed without merge", started=opened, finished=ts(pr.get("closed_at")),
                 link=link, number=num)


def _check_state(run: dict) -> str:
    """One check run or commit status -> pending | running | passed | failed."""
    if "context" in run:                                   # commit status
        return {"success": "passed", "failure": "failed", "error": "failed"}.get(run.get("state"), "running")
    if run.get("status") != "completed":
        return "running" if run.get("status") in ("in_progress", "queued", "waiting", "requested", "pending") \
            else "pending"
    concl = run.get("conclusion")
    return "failed" if concl in FAIL_CONCLUSIONS else "passed" if concl in OK_CONCLUSIONS else "running"


def ci_stage(runs: list[dict] | None, statuses: list[dict] | None, sha: str | None,
             repo_url: str | None) -> dict[str, Any]:
    if not sha:
        return skipped("ci", "no commit to check")
    items = list(runs or []) + list(statuses or [])
    page = f"{repo_url}/commit/{sha}/checks" if repo_url else None
    if not items:
        return stage("ci", "pending", "no checks reported yet", link=page, total=0)
    states = [(_check_state(r), r) for r in items]
    starts = [t for _, r in states for t in [ts(r.get("started_at") or r.get("created_at"))] if t]
    ends = [t for _, r in states for t in [ts(r.get("completed_at") or r.get("updated_at"))] if t]
    started = min(starts) if starts else None
    failed = [r for s, r in states if s == "failed"]
    running = [r for s, r in states if s in ("running", "pending")]
    passed = sum(1 for s, _ in states if s == "passed")
    name = lambda r: r.get("name") or r.get("context") or "check"
    url = lambda r: r.get("html_url") or r.get("target_url") or page
    counts = {"total": len(items), "passed": passed, "failed": len(failed), "running": len(running)}
    if failed:
        first = failed[0]
        more = f" (+{len(failed) - 1} more)" if len(failed) > 1 else ""
        return stage("ci", "failed", f"{name(first)} failed{more}", started=started,
                     finished=max(ends) if ends else None, link=url(first), failing=name(first), **counts)
    if running:
        return stage("ci", "running", f"{passed} of {len(items)} checks done, {name(running[0])} running",
                     started=started, link=page, **counts)
    return stage("ci", "passed", f"{passed} check{'s' if passed != 1 else ''} passed", started=started,
                 finished=max(ends) if ends else None, link=page, **counts)


def image_stage(fact: dict | None) -> dict[str, Any]:
    """fact: {configured, image, found, tag, error, link, merged}."""
    f = fact or {}
    if not f.get("configured"):
        return skipped("image", f.get("reason") or "no container registry configured (pipeline.registry_url)")
    if f.get("error"):
        return skipped("image", f"registry not checked: {f['error']}")
    if f.get("found"):
        return stage("image", "passed", f"{f.get('image')}:{f.get('tag')}", link=f.get("link"), tag=f.get("tag"))
    return stage("image", "pending", f"{f.get('image')}: no tag for this commit yet"
                 + ("" if f.get("merged", True) else " (built after merge)"))


def _ready(obj: dict) -> dict:
    for c in ((obj.get("status") or {}).get("conditions") or []):
        if c.get("type") == "Ready":
            return c
    return {}


def gitops_stage(fact: dict | None, sha: str | None = None, tag: str | None = None) -> dict[str, Any]:
    """fact: {configured, kind, name, namespace, object (the Flux object as JSON), error}."""
    f = fact or {}
    if not f.get("configured"):
        return skipped("deploy", f.get("reason") or "GitOps not configured (pipeline.kubeconfig)")
    if f.get("error"):
        return skipped("deploy", f"GitOps not checked: {f['error']}")
    obj = f.get("object") or {}
    st = obj.get("status") or {}
    rev = st.get("lastAppliedRevision") or ""
    if not rev and isinstance(st.get("history"), list) and st["history"]:     # HelmRelease v2
        h = st["history"][0]
        rev = h.get("chartVersion") or h.get("appVersion") or ""
    ready = _ready(obj)
    what = f"{f.get('kind')} {f.get('namespace')}/{f.get('name')}"
    matches = bool(rev) and any(x and len(x) >= 7 and x in rev for x in (sha, short(sha), tag))
    more = {"revision": rev or None, "matches": matches}
    when = ts(ready.get("lastTransitionTime"))
    if (obj.get("spec") or {}).get("suspend"):
        return stage("deploy", "skipped", f"{what} is suspended", finished=when, **more)
    if ready.get("status") == "True":
        return stage("deploy", "passed", f"{what} ready" + (f" at {rev[:40]}" if rev else ""), finished=when, **more)
    if ready.get("status") == "False" and ready.get("reason") not in ("Progressing", "ProgressingWithRetry",
                                                                       "DependencyNotReady"):
        return stage("deploy", "failed", f"{what}: {(ready.get('message') or ready.get('reason') or 'not ready')[:160]}",
                     finished=when, **more)
    return stage("deploy", "running", f"{what} reconciling", started=when, **more)


def live_stage(fact: dict | None) -> dict[str, Any]:
    """fact: {url, status, ms, error, at}. 2xx/3xx answers; 401/403 count too (a sign-in proxy in front)."""
    f = fact or {}
    if not f.get("url"):
        return skipped("live", "no live URL configured (pipeline.projects.<name>.live_url)")
    code, at = f.get("status"), f.get("at")
    ms = f" in {f['ms']} ms" if f.get("ms") is not None else ""
    if code and (200 <= code < 400 or code in (401, 403)):
        note = " (behind sign-in)" if code in (401, 403) else ""
        return stage("live", "passed", f"answers {code}{ms}{note}", finished=at, link=f["url"], status=code)
    why = f"HTTP {code}" if code else (f.get("error") or "no answer")
    return stage("live", "failed", f"{why}{ms}", finished=at, link=f["url"], status=code)


def assemble(stages: dict[str, dict], sha: str | None, prev: dict | None = None,
             now: float | None = None) -> dict[str, Any]:
    """Order the stages, apply the line rules and keep when each state was first seen.

    Rules: after a failed stage, pending stages are skipped ("stopped at ..."). Deploy and live describe what runs
    now, not a commit: unless the deployed revision names this commit, they only count for this change once every
    earlier stage passed (or was skipped); until then they wait, with what runs now kept as a note."""
    now = now or time.time()
    out, stopped, gate_open, waiting_for = [], None, True, ""
    for key in STAGES:
        s = dict(stages.get(key) or skipped(key, "not collected"))
        if key in ("deploy", "live") and s["state"] in ("passed", "failed") and not gate_open \
                and not (key == "deploy" and s.get("matches")):
            s = {**s, "state": "pending", "note": f"now: {s['detail']}", "detail": f"waits for {waiting_for}",
                 "started": None, "finished": None}
        if stopped and s["state"] == "pending":
            s = {**s, "state": "skipped", "detail": f"stopped at {LABELS[stopped]}", "started": None, "finished": None}
        if s["state"] == "failed" and not stopped:
            stopped = key
        if gate_open and s["state"] not in ("passed", "skipped"):
            gate_open, waiting_for = False, LABELS[key].lower()
        out.append(s)
    old = {s["key"]: s for s in (prev or {}).get("stages", [])} if prev and prev.get("sha") == sha else {}
    for s in out:
        o = old.get(s["key"])
        s["since"] = o["since"] if o and o.get("state") == s["state"] and o.get("since") else now
        if s["state"] == "passed" and not s.get("finished"):
            s["finished"] = s["since"]
    return {"sha": sha, "stages": out, "updated": now, **overall(out)}


def overall(stages: list[dict]) -> dict[str, Any]:
    by = {s["key"]: s for s in stages}
    failed = next((s for s in stages if s["state"] == "failed"), None)
    if failed:
        return {"state": "failed", "label": f"{failed['label']} failed", "stage": failed["key"]}
    running = next((s for s in stages if s["state"] == "running"), None)
    if running:
        label = "Waiting for merge" if running["key"] == "pr" and by["ci"]["state"] == "passed" else \
            "In review" if running["key"] == "pr" else "Deploying" if running["key"] == "deploy" else \
            f"{running['label']} running"
        return {"state": "running", "label": label, "stage": running["key"]}
    pending = next((s for s in stages if s["state"] == "pending"), None)
    if pending:
        return {"state": "pending", "label": f"Waiting: {pending['label'].lower()}", "stage": pending["key"]}
    done = [s for s in stages if s["state"] == "passed"]
    if not done:
        return {"state": "skipped", "label": "No pipeline", "stage": None}
    last = done[-1]
    return {"state": "passed", "label": {"live": "Live", "deploy": "Deployed", "image": "Image built",
                                         "ci": "Checks passed"}.get(last["key"], last["label"]), "stage": last["key"]}


def summary(p: dict | None) -> dict[str, Any] | None:
    """Compact form for /api/projects (badges, Needs you, War Room diff)."""
    if not p:
        return None
    by = {s["key"]: s for s in p.get("stages", [])}
    ci = by.get("ci") or {}
    return {"state": p.get("state"), "label": p.get("label"), "stage": p.get("stage"), "sha": short(p.get("sha")),
            "updated": p.get("updated"), "stages": {k: (by.get(k) or {}).get("state") for k in STAGES},
            "ci_failing": ci.get("failing") if ci.get("state") == "failed" else None,
            "ci_link": ci.get("link") if ci.get("state") == "failed" else None,
            "ci_finished": ci.get("finished") if ci.get("state") in ("passed", "failed") else None,
            "conflicts": p.get("conflicts"),
            "image_tag": (by.get("image") or {}).get("tag"), "revision": (by.get("deploy") or {}).get("revision")}


def build(facts: dict[str, Any], prev: dict | None = None, now: float | None = None) -> dict[str, Any]:
    """All facts -> the pipeline. facts: repo_url, pulls, main_sha, commit, check_runs, statuses, image, gitops,
    live, github_error."""
    if facts.get("github_error") or not facts.get("repo_url"):
        why = facts.get("github_error") or "no repository"
        st = {k: skipped(k, why) for k in ("commit", "pr", "ci")}
        sha = None
        change = {"merged": True}
    else:
        change = tracked_change(facts.get("pulls"), facts.get("main_sha"))
        sha = change.get("sha")
        st = {"commit": commit_stage(facts.get("commit"), sha, facts["repo_url"]), "pr": pr_stage(change),
              "ci": ci_stage(facts.get("check_runs"), facts.get("statuses"), sha, facts["repo_url"])}
    img = {**(facts.get("image") or {}), "merged": change.get("merged", True)}
    st["image"] = image_stage(img)
    st["deploy"] = gitops_stage(facts.get("gitops"), sha, st["image"].get("tag"))
    st["live"] = live_stage(facts.get("live"))
    out = assemble(st, sha, prev, now)
    out["repo_url"] = facts.get("repo_url")
    out.update({k: facts[k] for k in ("conflicts", "conflict_checks") if facts.get(k) is not None})
    return out


# --- configuration (pure) -----------------------------------------------------------------------------------------
def project_config(pipeline_cfg: dict | None, row: dict, org: str | None) -> dict[str, Any]:
    """Where each fact for one project comes from. Per-project settings win; then the registry record."""
    cfg = pipeline_cfg or {}
    own = ((cfg.get("projects") or {}).get(row["name"]) or {})
    x = row.get("extra") or {}
    repo = own.get("repo") or row.get("repo") or (f"{org}/{row['name']}" if org else None)
    image = own.get("image") or x.get("image") or (
        f"{cfg['registry_project'].strip('/')}/{row['name']}" if cfg.get("registry_project") else row["name"])
    gitops = own.get("gitops") or x.get("gitops")
    if gitops is None and cfg.get("kubeconfig") and cfg.get("gitops_default", True) and x.get("runs_on") in ("core", "edge"):
        gitops = {"kind": "Kustomization", "name": row["name"]}
    if isinstance(gitops, dict):
        gitops = {"kind": gitops.get("kind") or "Kustomization", "name": gitops.get("name") or row["name"],
                  "namespace": gitops.get("namespace") or cfg.get("gitops_namespace") or "flux-system",
                  **({"context": gitops["context"]} if gitops.get("context") else {})}
    return {"repo": repo if repo and re.match(r"^[\w.-]+/[\w.-]+$", repo) else None, "branch": own.get("branch"),
            "image": image, "tags": list(cfg.get("tag_formats") or DEFAULT_TAGS), "gitops": gitops or None,
            "live_url": own.get("live_url") or x.get("live_url")}


def tag_candidates(formats: list[str], sha: str) -> list[str]:
    seen: list[str] = []
    for f in formats:
        t = f.format(sha=sha, short=short(sha))
        if t not in seen:
            seen.append(t)
    return seen


def parse_challenge(header: str) -> dict[str, str]:
    """WWW-Authenticate: Bearer realm="...",service="...",scope="..." -> dict. Unit-tested."""
    scheme, _, rest = (header or "").partition(" ")
    out = {k.lower(): v for k, v in re.findall(r'(\w+)="([^"]*)"', rest)}
    out["scheme"] = scheme.lower()
    return out


# --- collectors (thin; each one optional and failure-tolerant) ------------------------------------------------------
def _short_error(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if type(exc) is RuntimeError:              # our own, already worded
        return str(exc)[:160]
    return f"{type(exc).__name__}: {str(exc)[:120]}"


def collect_conflicts(gh: Any, name: str, branch: str, pulls: list[dict], main_sha: str | None,
                      prev: dict | None = None, now: float | None = None) -> dict[str, Any]:
    """How many of the listed open pull requests conflict with the default branch.

    The list already read for the pipeline carries no merge state, so each open pull request needs one read of its
    own. An answer holds for one pair of commits: keep it until either side moves, or for CONFLICT_RECHECK at most.
    GitHub answers null while it still computes. Then the count is unknown, never zero."""
    now = time.time() if now is None else now
    known, checks, total = (prev or {}).get("conflict_checks") or {}, {}, 0
    try:
        for pr in pulls or []:
            if pr.get("state") != "open" or (pr.get("base") or {}).get("ref") != branch:
                continue
            key, pair = str(pr["number"]), [(pr.get("head") or {}).get("sha"), main_sha]
            last = known.get(key)
            if last and last["pair"] == pair and 0 <= now - last["at"] < CONFLICT_RECHECK:
                checks[key] = last
                continue
            one = gh.pr(name, pr["number"]) or {}
            if type(one.get("mergeable")) is bool and (one.get("head") or {}).get("sha") == pair[0]:
                checks[key] = {"pair": pair, "at": now, "conflict": not one["mergeable"]}
            else:
                total = None
    except Exception:  # noqa: BLE001 - an unread pull request leaves the count unknown, the pipeline still shows
        total = None
    if total is not None:
        total = sum(c["conflict"] for c in checks.values())
    return {"conflicts": total, "conflict_checks": checks}


def collect_github(gh: Any, repo: str, branch: str | None = None, prev: dict | None = None) -> dict[str, Any]:
    name = repo.split("/")[-1]
    try:
        branch = branch or gh.repo_info(name).get("default_branch") or "main"
        head = gh.commit(name, branch)
        pulls = gh.pulls(name)
        change = tracked_change(pulls, head.get("sha"))
        sha = change.get("sha")
        commit = head if sha == head.get("sha") else gh.commit(name, sha) if sha else None
        return {"repo_url": f"https://github.com/{repo}", "pulls": pulls, "main_sha": head.get("sha"),
                "commit": commit, "check_runs": gh.check_runs(name, sha) if sha else [],
                "statuses": gh.statuses(name, sha) if sha else [],
                **collect_conflicts(gh, name, branch, pulls, head.get("sha"), prev)}
    except Exception as exc:  # noqa: BLE001 - shown as a skipped stage
        return {"repo_url": f"https://github.com/{repo}", "github_error": f"GitHub not reachable: {_short_error(exc)}"}


ACCEPT = ", ".join(["application/vnd.oci.image.index.v1+json", "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.docker.distribution.manifest.v2+json"])


def registry_has_tag(base: str, image: str, tag: str, credential: str | None = None,
                     opener: Callable = urllib.request.urlopen) -> bool:
    """HEAD the manifest through the OCI distribution API. Answers 401 with a Bearer challenge are followed once
    (token service, basic auth from a "user:password" credential), so Harbor and other v2 registries work alike."""
    url = f"{base.rstrip('/')}/v2/{image}/manifests/{urllib.parse.quote(tag, safe='')}"

    def head(auth: str | None) -> int:
        h = {"Accept": ACCEPT, "User-Agent": "shipops"}
        if auth:
            h["Authorization"] = auth
        try:
            with opener(urllib.request.Request(url, method="HEAD", headers=h), timeout=10) as r:  # noqa: S310
                return r.status
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                head.challenge = exc.headers.get("WWW-Authenticate", "")
            return exc.code

    head.challenge = ""
    basic = None
    if credential:
        basic = ("Basic " + base64.b64encode(credential.encode()).decode()) if ":" in credential \
            else f"Bearer {credential}"
    code = head(basic if basic and basic.startswith("Bearer") else None)
    if code == 401:
        ch = parse_challenge(head.challenge)
        if ch.get("scheme") == "bearer" and ch.get("realm"):
            q = {"service": ch.get("service", ""), "scope": ch.get("scope") or f"repository:{image}:pull"}
            h = {"User-Agent": "shipops"}
            if basic and basic.startswith("Basic"):
                h["Authorization"] = basic
            with opener(urllib.request.Request(f"{ch['realm']}?{urllib.parse.urlencode(q)}", headers=h),
                        timeout=10) as r:  # noqa: S310
                tok = json.loads(r.read() or b"{}")
            token = tok.get("token") or tok.get("access_token")
            code = head(f"Bearer {token}") if token else 401
        elif ch.get("scheme") == "basic" and basic:
            code = head(basic)
    if code in (200,):
        return True
    if code == 404:
        return False
    raise RuntimeError(f"registry answered HTTP {code}")


def collect_image(cfg: dict, pcfg: dict, sha: str | None, secret: Callable[[str], str],
                  opener: Callable = urllib.request.urlopen) -> dict[str, Any]:
    base = cfg.get("registry_url")
    if not base:
        return {"configured": False}
    if not sha:
        return {"configured": False, "reason": "no commit to look up"}
    out: dict[str, Any] = {"configured": True, "image": pcfg["image"]}
    try:
        cred = secret(cfg["registry_credential"]) if cfg.get("registry_credential") else None
        for tag in tag_candidates(pcfg["tags"], sha):
            if registry_has_tag(base, pcfg["image"], tag, cred, opener):
                link = cfg.get("registry_link")
                return {**out, "found": True, "tag": tag,
                        "link": link.format(image=pcfg["image"], tag=tag) if link else None}
        return {**out, "found": False}
    except Exception as exc:  # noqa: BLE001
        return {**out, "error": _short_error(exc)}


KINDS = {"kustomization": "kustomizations.kustomize.toolkit.fluxcd.io",
         "helmrelease": "helmreleases.helm.toolkit.fluxcd.io"}


def collect_gitops(cfg: dict, pcfg: dict, run: Callable = subprocess.run) -> dict[str, Any]:
    g, kubeconfig = pcfg.get("gitops"), cfg.get("kubeconfig")
    if not kubeconfig:
        return {"configured": False}
    if not g:
        return {"configured": False, "reason": "no GitOps object for this project (pipeline.projects.<name>.gitops)"}
    kind = KINDS.get(str(g["kind"]).lower())
    out = {"configured": True, **g}
    if not kind:
        return {**out, "error": f"unknown kind {g['kind']}"}
    import os
    cmd = ["kubectl", "--kubeconfig", os.path.expanduser(kubeconfig), "--request-timeout", "10s", "get", kind,
           g["name"], "-n", g["namespace"], "-o", "json"]
    if g.get("context") or cfg.get("kube_context"):            # per project (one kubeconfig, several clusters)
        cmd[3:3] = ["--context", g.get("context") or cfg["kube_context"]]
    try:
        res = run(cmd, capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        return {**out, "error": "kubectl not installed"}
    except Exception as exc:  # noqa: BLE001
        return {**out, "error": _short_error(exc)}
    if res.returncode != 0:
        return {**out, "error": (res.stderr or "kubectl failed").strip().splitlines()[-1][:160]}
    try:
        return {**out, "object": json.loads(res.stdout)}
    except ValueError:
        return {**out, "error": "unreadable kubectl output"}


def probe_url(url: str | None, opener: Callable = urllib.request.urlopen) -> dict[str, Any]:
    if not url:
        return {}
    if not re.match(r"^https?://", url):
        return {"url": url, "error": "live_url must start with http:// or https://", "at": time.time()}
    t0 = time.time()
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "shipops-probe"}), timeout=10) as r:  # noqa: S310
            code = r.status
    except urllib.error.HTTPError as exc:
        code = exc.code
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "error": _short_error(exc), "ms": int((time.time() - t0) * 1000), "at": time.time()}
    return {"url": url, "status": code, "ms": int((time.time() - t0) * 1000), "at": time.time()}


def collect(row: dict, settings: Any, gh_factory: Callable[[], Any] | None, prev: dict | None = None,
            opener: Callable = urllib.request.urlopen, run: Callable = subprocess.run) -> dict[str, Any]:
    """All facts for one project, then build(). Never raises."""
    cfg = (settings.get("pipeline") if settings else None) or {}
    org = settings.get("git.org") if settings else None
    pcfg = project_config(cfg, row, org)
    if not pcfg["repo"]:
        facts: dict[str, Any] = {"github_error": "no repository for this project"}
    elif not gh_factory:
        facts = {"repo_url": f"https://github.com/{pcfg['repo']}", "github_error": "GitHub App not configured"}
    else:
        try:
            gh = gh_factory()
        except Exception as exc:  # noqa: BLE001
            gh, facts = None, {"repo_url": f"https://github.com/{pcfg['repo']}",
                               "github_error": f"GitHub App not available: {_short_error(exc)}"}
        if gh is not None:
            facts = collect_github(gh, pcfg["repo"], pcfg["branch"], prev)
    sha = None if facts.get("github_error") else tracked_change(facts.get("pulls"), facts.get("main_sha")).get("sha")
    secret = settings.secret if settings else (lambda ref: "")
    facts["image"] = collect_image(cfg, pcfg, sha, secret, opener)
    facts["gitops"] = collect_gitops(cfg, pcfg, run)
    facts["live"] = probe_url(pcfg["live_url"], opener)
    return build(facts, prev)


class PipelineCache:
    """Last pipeline per project, refreshed in a background thread at most every `ttl` seconds per project. The page
    always gets the last result at once and never waits on GitHub, the registry or the cluster."""

    def __init__(self, collector: Callable[[dict, dict | None], dict], ttl: float = POLL_SECONDS):
        self._collect, self.ttl, self._lock = collector, ttl, threading.Lock()
        self.results: dict[str, dict] = {}
        self._started: dict[str, float] = {}
        self._running: set[str] = set()

    def get(self, row: dict) -> dict | None:
        name, now = row["name"], time.time()
        with self._lock:
            due = now - self._started.get(name, 0) >= self.ttl and name not in self._running
            if due:
                self._running.add(name)
                self._started[name] = now
        if due:
            threading.Thread(target=self._run, args=(dict(row),), daemon=True).start()
        return self.results.get(name)

    def _run(self, row: dict) -> None:
        name = row["name"]
        try:
            self.results[name] = self._collect(row, self.results.get(name))
        except Exception as exc:  # noqa: BLE001 - a collector bug must not kill the page
            st = {k: skipped(k, f"pipeline error: {type(exc).__name__}") for k in STAGES}
            self.results[name] = assemble(st, None, self.results.get(name))
        finally:
            with self._lock:
                self._running.discard(name)
