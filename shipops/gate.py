"""The gate: the only way a project VM talks back to the ShipOps host.

Each VM has its own SSH key, registered on the host with a forced command bound to its project:
  command="shipops gate <project>",no-pty,no-port-forwarding,no-agent-forwarding,no-X11-forwarding ssh-ed25519 ...
so a VM can only ask for things for its own project, and gets no shell. Requests arrive in SSH_ORIGINAL_COMMAND:
  git-token                       -> JSON {token, expires_at}, scoped to the project repo + lab repos
  log-prompt                      -> stdin = the owner's prompt text (from the session hook); stored host-side
  merge <repo> <number> <sha>     -> merge guard, then merge with the host's App token
  release <version>               -> tag main of the project repo as v<version>; starts the release to live (release.py)
  status                          -> where the current release is (build, deploy PR, live) and the owner's next command
  git-token [<repo>]              -> the project repo: read/write; a lab repo (git.lab_repos): read-only
  gitops-pr <topic>               -> stdin = patch series; checked + opened as a PR in the GitOps repo (gitops_pr.py)
  observe [view] [args]           -> read-only view of the project's own workloads (observe.py)
  facts                           -> the project's lab facts (facts.py)
  overview                        -> open PRs (all repos) + CI, release, live version, pending needs, requests (overview.py)
  request                         -> stdin = JSON {kind, what, why, change}: host-side work for the operator (requests.py)
  requests                        -> the project's requests and their state
  build <target> <ref> <mode>     -> queue a build on a shared builder (project.yaml builds:, Settings > Builders; buildq.py)
  render ...                      -> project-scoped Blender Jobs (the blender kind with its own arguments)
  gpu-job <target> | <verb> <run> -> a gpu_jobs: target of project.yaml on the lab GPU; status, fetch, log, cancel (gpujobs.py)
  builds                          -> the project's builds and where they are in the queue
  ops <shipops command ...>       -> steward projects only (gate.steward): ShipOps for every project (steward.py)
"""
from __future__ import annotations

import contextlib
import json
import re
import shlex
import sys
import time
from typing import Any

from . import config, github, guard, registry

AUTH_LINE_OPTS = "no-pty,no-port-forwarding,no-agent-forwarding,no-X11-forwarding"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+([-.][a-z0-9.]+)?$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def authorized_keys_line(project: str, public_key: str, shipops_bin: str) -> str:
    """Pure: the authorized_keys entry for a project's gate key. Unit-tested."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", project):
        raise ValueError("bad project name")
    if not public_key.startswith("ssh-ed25519 ") or "\n" in public_key:
        raise ValueError("gate key must be a single ssh-ed25519 public key")
    return f'command="{shipops_bin} gate {project}",{AUTH_LINE_OPTS} {public_key.strip()}'


def credential_helper_output(token: str) -> str:
    """Pure: what a git credential helper prints. Unit-tested."""
    return f"username=x-access-token\npassword={token}\n"


def _github(settings: config.Settings) -> github.GitHub:
    return github.GitHub(settings.secret(settings.require("git.app_id")),
                         settings.secret(settings.require("git.app_private_key")),
                         settings.require("git.org"))


STDIN_CMDS = {"log-prompt": 4 * 1024 * 1024, "gitops-pr": 4 * 1024 * 1024, "request": 4 * 1024 * 1024, "owner": 64 * 1024, "runner-job": 64 * 1024, "run": 64 * 1024,
              "release-asset": 150 * 1024 * 1024}
SCAN_LIMIT = 160 * 1024 * 1024     # base64 characters of a scan upload; it goes to disk, never into memory as a whole
SCAN_WAIT = 300                    # seconds a scan waits for the one before it


def _is_steward(settings, project: str) -> bool:
    from . import steward
    return steward.is_steward(settings, project)


def stdin_for(original: str, stream) -> str:
    """Only the commands that take stdin read it, matched by the whole first word: `requests` once matched
    "request" and waited forever on a caller whose stdin stayed open (the agent's shell)."""
    word = original.split(maxsplit=1)[0] if original.strip() else ""
    return stream.read(STDIN_CMDS[word]) if word in STDIN_CMDS else ""


def save_upload(stream, path, limit: int = SCAN_LIMIT) -> None:
    """Base64 from `stream` (bytes) into the file `path`, a piece at a time. Raises ValueError on anything else."""
    import base64
    rest, left = b"", limit
    with open(path, "wb") as f:
        while left > 0 and (piece := stream.read(min(left, 1024 * 1024))):
            left -= len(piece)
            piece = rest + b"".join(piece.split())
            cut = len(piece) // 4 * 4
            f.write(base64.b64decode(piece[:cut], validate=True))
            rest = piece[cut:]
        if rest and left > 0:
            raise ValueError("the upload stopped early")


@contextlib.contextmanager
def one_scan(path: str, wait: float = SCAN_WAIT):
    """One scan at a time in this container: the scanners and the unpacked trees are large, and running out of memory
    ends every other gate command too, also a merge."""
    import fcntl
    with open(path, "a") as f:
        end = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise TimeoutError from None
                time.sleep(0.2)
        yield


def handle(project: str, original: str, settings: config.Settings, reg: registry.Registry,
           stdin_text: str = "", gh: github.GitHub | None = None, *, render_stream=None, upload=None) -> dict[str, Any]:
    p = reg.get(project)
    if not p:
        return {"ok": False, "error": f"unknown project {project}"}
    args = shlex.split(original or "")
    if not args:
        return {"ok": False, "error": "no command"}
    cmd, rest = args[0], args[1:]
    lab_repos = tuple(settings.get("git.lab_repos") or ())
    apply_repos = tuple(settings.get("git.apply_repos") or ())
    full_repo = p.get("repo") or f"{settings.require('git.org')}/{project}"
    project_repo, project_owner = full_repo.split("/")[-1], full_repo.split("/")[0]

    if cmd == "ping":                          # a VM checks it can reach the gate (no token, no side effects)
        return {"ok": True, "project": project}

    if cmd == "log-prompt":
        text = stdin_text.strip()[:2000]
        if guard.owner_command(text):           # only messages that ARE an owner command (never notes or pastes)
            reg.audit(f"session:{project}", registry.OWNER_PROMPT, project, text=text)
        return {"ok": True}

    if cmd == "status":                        # the release record, with the open GitOps PR read live
        from . import release as rl
        rel = p["extra"].get("release")
        extra_text = ""
        if rel and rel.get("state") in ("pr-open", "build-pr") and rel.get("deploy_repo"):
            num = rel.get("pr") if rel["state"] == "pr-open" else rel.get("build_pr")
            try:
                g_ = gh or _github(settings)
                pr = g_.pr(rel["deploy_repo"], int(num))
                head = (pr.get("head") or {}).get("sha", "")
                if pr.get("merged") or pr.get("merged_at"):
                    if rel["state"] == "pr-open":         # merged since the last tick: say so now, not in 5 minutes
                        rel = {**rel, "state": "merged", "t_merged": time.time()}
                        reg.update(project, extra={"release": rel})
                    else:
                        extra_text = f"\nBuild PR #{num} is merged: the build starts on the next tick (within 5 minutes)."
                else:
                    from . import overview as ovmod
                    checks = g_.checks(rel["deploy_repo"], head) if head else []
                    ci = ovmod.ci_state(checks)
                    failing = [c["name"] for c in checks if str(c.get("state", "")).lower() in ovmod.RED]
                    extra_text = (f"\nPR #{num} head {head[:12]}, CI {ci}" + (f" (failing: {', '.join(failing)}; "
                                  f"`shipops ci-log {rel['deploy_repo']} {num}`)" if failing else "") + ".")
            except Exception as exc:  # noqa: BLE001 - the record still answers
                extra_text = f"\n(could not read the PR just now: {str(exc)[:120]})"
        text_ = rl.status_text(project, rel)
        if extra_text:
            nxt = rl.next_command(rel)
            body, _, tail = text_.rpartition("\n\n") if nxt and text_.endswith(nxt) else (text_, "", "")
            text_ = body + extra_text + (f"\n\n{tail}" if tail else "")
        return {"ok": True, "release": rel, "text": text_, "next": rl.next_command(rel)}

    if cmd == "request":
        from . import requests as reqmod
        try:
            body = reqmod.validate(json.loads(stdin_text or "{}"))
        except (ValueError, reqmod.RequestError) as exc:
            return {"ok": False, "error": str(exc)}
        import time as _t
        from . import requestcheck
        verdict = requestcheck.check(body, reg.get(project) or {"name": project}, reg.requests(project, limit=100),
                                     [r["name"] for r in reg.all()], _t.time())
        if verdict["action"] == "refuse":
            reg.audit("gate", "request-refused", project, what=body["what"][:120])
            return {"ok": False, "error": verdict["text"]}
        if verdict["action"] == "reuse":
            old = verdict["request"]
            state = old["state"] if old["state"] in reqmod.OPEN + ("waiting-owner",) else "open"
            reg.request_set(old["id"], state, requestcheck.merge_note(old, body), old.get("by") or "")
            reg.audit("gate", "request-again", project, id=old["id"], was=old["state"])
            return {"ok": True, "id": old["id"], "reused": True,
                    "next": f"same as request #{old['id']} ({old['state']}): added to it instead of a new request"
                            + ("; reopened" if state != old["state"] else "") + ". `shipops requests` shows its state."}
        rid, _ = reg.request_add(project, body["kind"], body["what"], body["why"], body["change"], source="agent")
        reg.audit("gate", "request", project, id=rid, kind=body["kind"])
        return {"ok": True, "id": rid, "next": reqmod.filed_text(rid, reqmod.operator_of(settings, reg))}

    if cmd == "owner":                         # an owner item (docs/plans/owner-list.md): only what the owner can do
        from . import owneritems
        try:
            item = owneritems.validate(json.loads(stdin_text or "{}"))
        except (owneritems.OwnerItemError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, **owneritems.file(reg, project, item)}

    if cmd == "runner-job":                    # a work repo's queued pool job, from the project VM (vmsource.py)
        from . import vmsource, workmerge
        if not workmerge.on_vm(p, settings):
            return {"ok": False, "error": "runner-job is for work-org projects (git.vm_merge_owners)"}
        return vmsource.gate_runner_job(settings, reg, project, rest, stdin_text)

    if cmd == "requests":
        from . import requests as reqmod
        rows = reg.requests(project, limit=30)
        op = reqmod.operator_of(settings, reg)
        return {"ok": True, "requests": [reqmod.view(r) for r in rows], "operator": op, "text": reqmod.text(rows, project, op)}

    if cmd == "build-log":                     # the full log of one of this project's builds (kept by ShipOps)
        from . import buildq
        if not rest or not rest[0].isdigit():
            return {"ok": False, "error": "usage: build-log <number> [<tail lines>]"}
        j = reg.job_get(int(rest[0]))
        if not j or j["project"] != project:
            return {"ok": False, "error": f"no build #{rest[0]} of {project}"}
        tail = int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else None
        text = buildq.read_log(j["id"], tail=tail)
        return {"ok": True, "state": j["state"], "size": len(text),
                "text": text or f"(no log yet for build #{j['id']}, state {j['state']})"}

    if cmd == "build-cancel":                  # a waiting build of this project out of the queue
        from . import buildq
        if len(rest) != 1 or not rest[0].isdigit():
            return {"ok": False, "error": "usage: build-cancel <number>"}
        return buildq.cancel(reg, project, int(rest[0]))

    if cmd in ("render", "gpu-job"):
        from . import gpujobs, render
        if not p.get("repo") or p.get("state") == "retired":
            return {"ok": False, "error": f"{cmd} requires an active project with a registered repository"}
        try:
            if cmd == "gpu-job":
                return gpujobs.handle(p, full_repo, rest, settings, reg, lambda: gh or _github(settings), render_stream)
            return render.handle(project, full_repo, rest, settings, reg, lambda: gh or _github(settings), render_stream)
        except render.RenderError as exc:
            reg.audit(f"vm:{project}", "render-failed", project, args=" ".join(rest[:1]), error=str(exc)[:300])
            return {"ok": False, "error": str(exc)}
        except (github.GitHubError, OSError, ValueError, KeyError) as exc:
            return {"ok": False, "error": f"{cmd} failed ({type(exc).__name__}). Check source access and run metadata."}

    if cmd == "builds":
        from . import buildq
        rows = reg.jobs(project, limit=15)
        return {"ok": True, "builds": rows, "text": buildq.queue_text(rows, project)}

    gh = gh or _github(settings)
    org_gh = gh
    # a project on the owner's personal account (e.g. a public fork): the same App, installed there
    on_owner = project_owner != getattr(gh, "org", project_owner) and hasattr(gh, "for_owner")
    proj_gh = gh.for_owner(project_owner) if on_owner else gh
    pick = lambda repo: proj_gh if repo == project_repo else org_gh   # noqa: E731
    if cmd == "run":
        from . import buildq
        if len(rest) != 2:
            return {"ok": False, "error": "usage: run <builder> <ref>  (the command on stdin)"}
        try:
            out = buildq.queue_run(settings, reg, project, rest[0], rest[1], stdin_text,
                                   proj_gh.file(project_repo, "project.yaml"),
                                   lambda ref: (proj_gh.commit(project_repo, ref) or {}).get("sha", ""))
        except (buildq.BuildError, github.GitHubError) as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, **out}
    if cmd == "build":
        from . import buildq
        if len(rest) != 3:
            return {"ok": False, "error": "usage: build <target> <ref> <check|upload>"}
        try:
            out = buildq.queue(settings, reg, project, rest[0], rest[1], rest[2], proj_gh.file(project_repo, "project.yaml"),
                               lambda ref: (proj_gh.commit(project_repo, ref) or {}).get("sha", ""))
        except (buildq.BuildError, github.GitHubError) as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, **out}
    if cmd == "git-token":
        want = (rest[0].removesuffix(".git").rsplit("/", 1)[-1] if rest else "")
        if want and want != project_repo and want in lab_repos:
            # lab repos (GitOps, infra): read-only. Changes go through `gitops-pr` (checked) or a project's needs.
            others = [r for r in lab_repos if r != project_repo]
            tok = org_gh.token(repositories=others, permissions={"contents": "read", "pull_requests": "read", "metadata": "read",
                                                                 "checks": "read", "statuses": "read", "actions": "read"})
            reg.audit("gate", "git-token", project, repos=others, access="read")
            return {"ok": True, **tok, "scope": "lab"}
        tok = proj_gh.token(repositories=[project_repo], permissions={"contents": "write", "pull_requests": "write",
                                                                      "workflows": "write",  # the VM pushes .github/workflows (its own builds)
                                                                      "metadata": "read",
                                                                      # read CI: gh pr checks / gh run view (never merge: the gate does)
                                                                      "checks": "read", "statuses": "read", "actions": "read"})
        reg.audit("gate", "git-token", project, repos=[project_repo])
        return {"ok": True, **tok, "scope": "project"}

    if cmd == "gitops-pr":
        from . import gitops_pr
        return gitops_pr.submit(settings, reg, p, rest[0] if len(rest) == 1 else "", stdin_text, org_gh)

    if cmd == "overview":
        from . import observe as obs, overview as ovmod, scope as scopemod

        def live():
            sc = scopemod.load(settings, reg, p, org_gh)
            return obs.collect(sc, settings, "summary") if sc.namespaces else {"ok": False, "error": "nothing deployed in the GitOps repo"}
        ov = ovmod.collect(settings, reg, p, proj_gh, org_gh, observe_fn=live if settings.get("observe.clusters") else None)
        return {"ok": True, "overview": ov, "text": ovmod.text(ov), "next": ovmod.next_command(ov)}

    if cmd in ("observe", "facts"):
        from . import scope as scopemod
        try:
            sc = scopemod.load(settings, reg, p, org_gh, refresh=bool(rest and rest[-1] == "--refresh"))
        except Exception as exc:  # noqa: BLE001 - GitOps repo unreadable: say so
            return {"ok": False, "error": f"cannot read the GitOps repo: {str(exc)[:160]}"}
        if cmd == "facts":
            from . import facts as factsmod
            f = factsmod.build(settings, reg.get(project), sc)
            return {"ok": True, "facts": f, "text": factsmod.markdown(f)}
        from . import observe as obs
        args_ = [a for a in rest if a != "--refresh"]
        res = obs.collect(sc, settings, args_[0] if args_ else "summary", args_[1:])
        reg.audit("gate", "observe", project, view=args_[0] if args_ else "summary")
        return res

    if cmd == "gitops-close":                  # close a GitOps PR of this project that something else replaced
        from . import gitops_pr as gp
        if len(rest) != 1 or not rest[0].isdigit():
            return {"ok": False, "error": "usage: gitops-close <number>"}
        from . import scope as scopemod
        repo, number = scopemod.gitops_repo(settings), int(rest[0])
        pr = org_gh.pr(repo, number)
        head = pr.get("head") or {}
        if not str(head.get("ref", "")).startswith(f"shipops/{project}/") and not gp.owned(p["extra"], repo, number, head.get("sha", "")):
            return {"ok": False, "error": f"{repo}#{number} is not this project's (branch shipops/{project}/... or opened by ShipOps for it)"}
        if pr.get("state") != "open":
            return {"ok": True, "text": f"{repo}#{number} is already {pr.get('state')}."}
        org_gh.api("PATCH", f"/repos/{org_gh.org}/{repo}/pulls/{number}", {"state": "closed"})
        if str(head.get("ref", "")).startswith(f"shipops/{project}/"):
            try:
                org_gh.api("DELETE", f"/repos/{org_gh.org}/{repo}/git/refs/heads/{head['ref']}")
            except Exception:  # noqa: BLE001 - branch already gone
                pass
        reg.audit("gate", "gitops-close", project, repo=repo, number=number)
        return {"ok": True, "text": f"closed {repo}#{number}" + (f" and deleted {head.get('ref')}" if head.get("ref") else "")}

    if cmd == "ci-log":                        # the failing CI of a PR the project may see: its repo, or GitOps PRs ShipOps made
        from . import gitops_pr as gp
        if len(rest) < 2 or not REPO_RE.match(rest[0]) or not rest[1].isdigit():
            return {"ok": False, "error": "usage: ci-log <repo> <number> [--tail N]"}
        repo, number = rest[0], int(rest[1])
        tail = int(rest[3]) if len(rest) >= 4 and rest[2] == "--tail" and rest[3].isdigit() else 120
        tail = max(10, min(tail, 400))
        if repo != project_repo and repo not in lab_repos:
            return {"ok": False, "error": f"{repo} is not this project's repo or a lab repo"}
        g_ = pick(repo)
        pr = g_.pr(repo, number)
        head = (pr.get("head") or {}).get("sha", "")
        if repo != project_repo and not gp.owned(p["extra"], repo, number, head):
            return {"ok": False, "error": f"{repo}#{number} is not a PR ShipOps opened or checked for this project"}
        runs = g_.check_runs(repo, head)
        bad = [r for r in runs if r.get("conclusion") in ("failure", "timed_out", "cancelled", "action_required", "startup_failure")]
        if not bad:
            states = ", ".join(f"{r['name']}: {r.get('conclusion') or r.get('status')}" for r in runs) or "no checks yet"
            return {"ok": True, "text": f"{repo}#{number} head {head[:12]}: nothing failed ({states})."}
        from . import observe as obs
        parts = []
        for r in bad[:3]:
            try:
                log = g_.job_log(repo, r["id"])
                lines = [ln.split(" ", 1)[1] if re.match(r"^\d{4}-\d\d-\d\dT", ln) else ln for ln in log.splitlines()]
                body = "\n".join(lines[-tail:])
            except Exception as exc:  # noqa: BLE001 - not an Actions job, or the log expired: say where to look
                body = f"(no log: {str(exc)[:120]}; see {r.get('html_url')})"
            parts.append(f"## {r['name']}: {r.get('conclusion')}  {r.get('html_url') or ''}\n{obs.redact(body)}")
        reg.audit("gate", "ci-log", project, repo=repo, number=number)
        return {"ok": True, "text": f"{repo}#{number} head {head[:12]}\n\n" + "\n\n".join(parts)}

    if cmd == "merge":
        from . import gitops_pr as gp
        if rest and "/" in rest[0] and rest[0].lower() == str(p["extra"].get("public_repo") or "").lower():
            rest = [rest[0].split("/", 1)[1], *rest[1:]]          # owner/name of the public copy: its name
        if len(rest) not in (2, 3) or not REPO_RE.match(rest[0]) or not rest[1].isdigit() or \
                (len(rest) == 3 and not re.fullmatch(r"[0-9a-f]{7,40}", rest[2])):
            return {"ok": False, "error": "usage: merge <repo> <number> [<sha>]  (the sha may be left out for PRs ShipOps opened)"}
        repo, number = rest[0], int(rest[1])
        pub_full = str(p["extra"].get("public_repo") or "")
        pub_owner, _, pub_name = pub_full.partition("/")
        if pub_name and repo == pub_name and repo != project_repo and hasattr(org_gh, "for_owner"):
            gh = org_gh.for_owner(pub_owner)            # the public copy lives in the owner's public account
        else:
            pub_name = ""
            gh = pick(repo)
        pr = gh.pr(repo, number)
        full_sha = (pr.get("head") or {}).get("sha", "")
        if len(rest) == 3:
            sha = rest[2]
        elif repo != project_repo and gp.owned(p["extra"], repo, number, full_sha):
            sha = gp.known_head(p["extra"], repo, number) or full_sha     # what ShipOps opened/checked
        else:
            return {"ok": False, "error": f"give the head sha for {repo}#{number} (it is not a PR ShipOps opened for this project)"}
        shown = full_sha if full_sha.startswith(sha) else sha
        prompts = [{"ts": a["ts"], "text": json.loads(a["detail"]).get("text", "")}
                   for a in reg.audit_log(project, limit=200) if a["action"] in registry.PROMPT_ACTIONS]
        deps = {d: dep_state(reg, gh, d) for d in guard.order_requirements(pr.get("body"))}
        facts = guard.MergeFacts(project=project, repo=repo, number=number, shown_sha=shown, pr=pr,
                                 checks=gh.checks(repo, full_sha), prompts=prompts, deps=deps,
                                 project_repo=project_repo, lab_repos=lab_repos, apply_repos=apply_repos,
                                 paths=tuple(p["extra"].get("paths") or ()),
                                 owner_only_labels=tuple(settings.get("merge.owner_only_labels") or guard.OWNER_ONLY_LABELS),
                                 public_repo=pub_name, steward=_is_steward(settings, project),
                                 release_pr=release_of(p, pr, repo, number, project, project_repo),
                                 files=tuple(gh.pr_files(repo, number)) if p["extra"].get("paths") and repo == project_repo else ())
        problems = guard.check_merge(facts)
        from . import publish as pubmod, secretguard
        if repo == project_repo:                    # every project, public or private: no secret in what the PR adds
            secrets_found = secretguard.added_secret_hits(gh.pr_patches(repo, number), gh.file(repo, ".gitleaks.toml", full_sha))
            if secrets_found:
                problems.append(f"this PR adds {len(secrets_found)} secret(s) (gitleaks): " + "; ".join(secrets_found[:10])
                                + ". Take them out of the commits, rotate any real one; a false positive goes in .gitleaks.toml")
        pyaml = gh.file(repo, "project.yaml", full_sha) if repo == project_repo else None
        if repo == project_repo and pubmod.is_published(settings, p, pyaml):
            ex = list(settings.get("publish.exclude") or [".shipops/"]) + list(pubmod.project_conf(settings, project, pyaml).get("exclude") or [])
            hits = pubmod.added_hits(gh.pr_patches(repo, number), settings.get("publish.forbidden") or [],
                                     gh.file(repo, ".gitleaks.toml", full_sha), ex)
            if hits:
                problems.append(f"{repo} is public: this PR adds {len(hits)} internal name(s) that may not go public "
                                f"(run `shipops scan` for what to do): " + "; ".join(hits[:10]) + (" ..." if len(hits) > 10 else ""))
        from . import gitops_pr, scope as scopemod
        if repo == scopemod.gitops_repo(settings) and repo != project_repo and \
                not gitops_pr.owned(p["extra"], repo, number, full_sha):
            problems.append(f"{repo}#{number} was not opened through ShipOps for this project (shipops gitops-pr), "
                            "or it changed after ShipOps checked it: send it again with `shipops gitops-pr <topic>`")
        if problems:
            reg.audit("gate", "merge-refused", project, repo=repo, number=number, problems=problems)
            return {"ok": False, "refused": problems}
        # the project's own repo: rebase, so main shows the PR's commit authors (the owner), not the App
        result = gh.merge(repo, number, full_sha, "rebase" if repo == project_repo else "squash")
        reg.audit("gate", "merged", project, repo=repo, number=number, sha=full_sha, method=result.get("method", "squash"))
        rel = p["extra"].get("release") or {}
        if rel.get("pr") == number and rel.get("deploy_repo") == repo and rel.get("state") == "pr-open" and result.get("merged"):
            reg.update(project, extra={"release": {**rel, "state": "merged", "t_merged": time.time()}})   # status --wait sees it at once
        if repo == project_repo:
            nxt = "merged into the project repo; it reaches the lab only through a release (\"release X.Y.Z\")"
        elif repo in apply_repos:
            nxt = "apply needed (owner)"
        elif rel.get("pr") == number and rel.get("deploy_repo") == repo:
            nxt = "deploy PR merged: GitOps rolls it out; `shipops status` says when it is live"
        else:
            nxt = "GitOps applies it"
        return {"ok": True, "merged": bool(result.get("merged")), "sha": result.get("sha"), "next": nxt}

    if cmd == "release":
        if len(rest) != 1 or not VERSION_RE.match(rest[0]):
            return {"ok": False, "error": "usage: release <x.y.z>"}
        recent = [a for a in reg.audit_log(project, limit=50) if a["action"] in registry.PROMPT_ACTIONS
                  and time.time() - a["ts"] < guard.RELEASE_WINDOW_S
                  and guard.owner_command(json.loads(a["detail"]).get("text", "")) in (("release", rest[0]), ("release", "v" + rest[0]))]
        if not recent:
            return {"ok": False, "refused": [f"Unable to release {rest[0]}. The owner has not sent `release {rest[0]}` in this session recently."]}
        from . import release as rl
        version = rest[0].lstrip("v")
        sha = proj_gh.branch_sha(project_repo)
        try:
            spec = rl.parse_spec(proj_gh.file(project_repo, "project.yaml", sha), p["extra"].get("image"))
        except rl.ReleaseError as exc:
            return {"ok": False, "refused": [f"project.yaml: {exc}"]}
        if spec.version_file and not rl.version_in_file(proj_gh.file(project_repo, spec.version_file, sha), version):
            return {"ok": False, "refused": [f"{spec.version_file} on main does not say {version}: bump it (PR, merge) first"]}
        try:
            proj_gh.tag(project_repo, f"v{version}", sha)
        except Exception as exc:  # noqa: BLE001 - the tag exists: fine when it is this commit (a release re-run)
            try:
                ref = proj_gh.api("GET", f"/repos/{proj_gh.org}/{project_repo}/git/ref/tags/v{version}")
            except Exception:  # noqa: BLE001
                raise exc from None
            if (ref.get("object") or {}).get("sha") != sha:
                return {"ok": False, "refused": [f"tag v{version} already exists on another commit: use a new version"]}
        reg.audit("gate", "released", project, version=version, sha=sha)
        import yaml as _yaml
        try:
            declared = (_yaml.safe_load(proj_gh.file(project_repo, "project.yaml", sha) or "") or {}).get("runs_on")
        except Exception:  # noqa: BLE001
            declared = None
        runs_on = p["extra"].get("runs_on") or declared
        deploys = bool(spec.images) and runs_on in ("core", "edge")
        if deploys and not p["extra"].get("runs_on"):
            reg.update(project, extra={"runs_on": runs_on})          # project.yaml says where it runs: remember it
        if deploys:
            reg.update(project, extra={"release": rl.begin(version, sha, spec, time.time())})
        return {"ok": True, "tag": f"v{version}", "sha": sha,
                "next": "lab build started: run `shipops status` (it says when the deploy PR is open)" if deploys
                        else "tagged (this project does not deploy to the lab)"}

    if cmd == "release-asset":                 # a built file onto the public copy's release (releaseasset.py)
        from . import releaseasset
        return releaseasset.gate(settings, reg, project, p, rest, stdin_text, org_gh)

    if cmd == "scan":                          # the publish scans on the VM's working tree (tar.gz, base64, on stdin)
        import io, tarfile, tempfile as tf, shutil as sh
        from pathlib import Path
        from . import publish as pubmod
        work = Path(tf.mkdtemp(prefix="shipops-scan-"))
        try:
            save_upload(upload or io.BytesIO((stdin_text or "").encode()), work / "upload")
            with one_scan(str(Path(tf.gettempdir()) / "shipops-scan.lock")):
                (work / "tree").mkdir()
                with tarfile.open(work / "upload", mode="r:gz") as t:
                    t.extractall(work / "tree", filter="data")
                (work / "upload").unlink()
                problems = pubmod.scan_tree(work / "tree", settings, project)
        except TimeoutError:
            return {"ok": False, "error": "other scans are still running; try again in a few minutes"}
        except (ValueError, tarfile.TarError, OSError, EOFError) as exc:
            return {"ok": False, "error": f"could not scan the files sent ({exc}); the upload is cut at 160 MB of base64 "
                                          "- add big folders to publish.exclude or .gitignore"}
        finally:
            sh.rmtree(work, ignore_errors=True)
        reg.audit("gate", "scan", project, findings=len(problems))
        return {"ok": not problems, "findings": len(problems), "text": pubmod.report(problems)}

    if cmd == "publish":                       # fresh public repo after scans, only on the owner's word in this session
        said = [a for a in reg.audit_log(project, limit=50) if a["action"] in registry.PROMPT_ACTIONS
                and time.time() - a["ts"] < 900 and guard.owner_command(json.loads(a["detail"]).get("text", "")) == ("publish", project)]
        from . import publish as pub
        if not said:                           # no word here: a dry run, and one approval item on the owner's list
            dry = pub.publish(settings, p, lambda: org_gh, yes=False)
            if dry.get("refused"):
                return {"ok": False, "refused": [f"publish {project} would be refused: {len(dry['refused']) + dry.get('more', 0)} "
                                                 f"finding(s), e.g. {dry['refused'][0]}. Run `shipops scan` and fix them first."]}
            if not dry.get("ok"):
                return dry
            what = (f"publish {project}: {dry.get('from')} -> {dry.get('to')} ({dry.get('files')} files, scans clean)")
            rid, _ = reg.request_add(project, "other", what, why="the project's agent asked for a publish",
                                     change=f"approve in the steward session: run publish {project} --yes",
                                     for_whom="owner", source="agent", key="publish")
            reg.audit("gate", "publish-asked", project, request=rid, to=dry.get("to"))
            return {"ok": True, "asked": True, "request": rid,
                    "next": f"publish {project} is on the owner's list (request #{rid}): {what}. The owner approves it with "
                            f"`run publish {project} --yes` in the steward session; you are told here when it is done."}
        res = pub.publish(settings, p, lambda: org_gh, yes=True)
        reg.audit("gate", "published" if res.get("ok") else "publish-refused", project,
                  repo=res.get("repo"), findings=len(res.get("refused") or []), sent=pub.went_out(res))
        if res.get("ok"):
            reg.update(project, extra={"public_repo": res["repo"], "public": True, "code": "public"})
        return res

    return {"ok": False, "error": f"unknown command {cmd}"}


def release_of(p: dict, pr: dict, repo: str, number: int, project: str, project_repo: str) -> str:
    """The version a PR belongs to, when the owner's `release X` may cover it: the project's version PR (title
    "Release X", on a shipops/<project>/ branch) or ShipOps' deploy PR of the current release X. Else ""."""
    rel = (p.get("extra") or {}).get("release") or {}
    if rel.get("pr") == number and rel.get("deploy_repo") == repo and rel.get("version"):
        return str(rel["version"])
    m = re.fullmatch(r"Release v?(\d+\.\d+\.\d+)", (pr.get("title") or "").strip())
    if m and repo == project_repo and ((pr.get("head") or {}).get("ref") or "").startswith(f"shipops/{project}/"):
        return m.group(1)
    return ""


def dep_state(reg: registry.Registry, gh: github.GitHub, dep: str) -> dict[str, bool]:
    repo, num = dep.split("#")
    try:
        pr = gh.pr(repo, int(num))
    except github.GitHubError:
        return {"merged": False, "applied": False}
    applied = any(a["action"] == "applied" and f'"{dep}"' in (a["detail"] or "")
                  for a in reg.audit_log(None, limit=500))
    return {"merged": bool(pr.get("merged")), "applied": applied}


def main(project: str, settings: config.Settings, reg: registry.Registry) -> int:
    import os
    os.environ.update(incluster_env(dict(os.environ), os.path.exists(SA_TOKEN)))   # kubectl (render, observe) in-cluster
    original = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    if original.split(" ", 1)[0] == "ops":     # steward: a ShipOps command for any project, output streams (steward.py)
        from . import steward
        try:
            rest = shlex.split(original)[1:]
        except ValueError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
        return steward.run(project, rest, settings, reg)
    stdin_text = stdin_for(original, sys.stdin)
    binary = original.split()[:2] in (["render", "fetch"], ["gpu-job", "fetch"])
    try:
        out = handle(project, original, settings, reg, stdin_text, render_stream=sys.stdout.buffer if binary else None,
                     upload=sys.stdin.buffer if original.split()[:1] == ["scan"] else None)
    except (github.GitHubError, config.ConfigError) as exc:
        out = {"ok": False, "error": str(exc)}
    if binary:
        if not out.get("ok"):
            print(out.get("error", "fetch failed"), file=sys.stderr)
    else:
        print(json.dumps(out))
    return 0 if out.get("ok") else 1


# --- giving a project VM its way to the gate -----------------------------------------------------------------------
def write_authorized(path: str, project: str, line: str, kind: str = "shipops-gate") -> None:
    """Keep exactly one line per project in ShipOps' own authorized-keys file (default ~/.ssh/authorized_keys2, which
    OpenSSH reads by default). Lines of other projects and anything ShipOps did not write are left alone."""
    import os
    from pathlib import Path
    f = Path(os.path.expanduser(path))
    f.parent.mkdir(mode=0o700, exist_ok=True)
    tag = f"{kind}:{project}"
    keep = [ln for ln in (f.read_text().splitlines() if f.exists() else []) if not ln.rstrip().endswith(tag)]
    f.write_text("\n".join(keep + [f"{line} {tag}"]) + "\n")
    f.chmod(0o600)


def grant(settings: config.Settings, project: str, host: str, ssh=None) -> dict[str, Any]:
    """Give the project's VM its gate key: key pair on the ShipOps host, private half to the VM (~/.ssh/shipops-gate),
    public half allowed on the ShipOps host for `shipops gate <project>` only. Then the VM pings the gate."""
    from . import keys, session
    ssh = ssh or session.ssh
    priv_path, pub = keys.ensure_key(f"{project}-gate")
    import shlex
    priv = open(priv_path).read()
    ssh(host, "umask 077; mkdir -p ~/.ssh && cat > ~/.ssh/shipops-gate <<'SHIPOPS_KEY'\n" + priv.rstrip("\n") + "\nSHIPOPS_KEY\nchmod 600 ~/.ssh/shipops-gate")
    write_authorized(settings.get("gate.authorized_keys_file") or "~/.ssh/authorized_keys2", project,
                     authorized_keys_line(project, pub, settings.get("gate.shipops_bin", "shipops")))
    out = ssh(host, "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 shipops-gate ping", check=False)
    return {"ok": '"ok": true' in out, "detail": out.strip()[-200:] or "no answer from the gate"}


# --- where the gate lives: SSH config blocks + moving the host -----------------------------------------------------
def ssh_block(alias: str, host: str, user: str, identity: str, port: int | str | None = None) -> str:
    """Pure: the client-side SSH config block for reaching the gate. Unit-tested."""
    lines = [f"Host {alias}", f"  HostName {host}", f"  User {user}"]
    if port and str(port) != "22":
        lines.append(f"  Port {int(port)}")
    lines += [f"  IdentityFile {identity}", "  IdentitiesOnly yes", "  StrictHostKeyChecking accept-new"]
    return "\n".join(lines) + "\n"


def gate_target(settings: config.Settings) -> tuple[str, str, int | None]:
    return settings.require("gate.host"), settings.require("gate.user"), settings.get("gate.port")


def replace_block_command(path: str, alias: str, block: str) -> str:
    """Pure: a shell command for the VM that swaps the `Host <alias>` block in an SSH config file for `block`
    (everything else in the file stays) and forgets the old gate host key. Unit-tested."""
    script = (
        "import pathlib, re, sys\n"
        f"p = pathlib.Path({path!r}).expanduser()\n"
        "text = p.read_text() if p.exists() else ''\n"
        f"pat = re.compile(r'^Host {re.escape(alias)}\\s*\\n(?:(?!Host\\s).*\\n?)*', re.M)\n"
        "text = pat.sub('', text).rstrip('\\n')\n"
        f"p.write_text((text + '\\n\\n' if text else '') + {block!r})\n"
        "p.chmod(0o600)\n")
    return f"python3 - <<'SHIPOPS_PY'\n{script}SHIPOPS_PY\nssh-keygen -R {alias} >/dev/null 2>&1 || true"


def repoint(settings: config.Settings, reg: registry.Registry, ssh=None, oc_host=None) -> list[dict[str, Any]]:
    """After the ShipOps host moved (new gate.host / gate.user / gate.port): rewrite the gate block on every project
    VM that has a gate key, then ping. OpenCode projects on the shared host get their per-project block rewritten."""
    from . import keys, session
    ssh = ssh or session.ssh
    host, user, port = gate_target(settings)
    out: list[dict[str, Any]] = []
    for p in reg.all():
        name = p["name"]
        if not keys.key_exists(f"{name}-gate"):
            continue
        try:
            if p.get("harness") == "opencode" and not p.get("ip"):
                from . import opencode_host
                h = oc_host or opencode_host.Host(settings.require("opencode_host.ssh"),
                                                  settings.get("opencode_host.root", "~/shipops"),
                                                  run_as=settings.get("opencode_host.run_as"))
                h.put(f"~/.ssh/config.d/shipops-gate-{name}", opencode_host.gate_ssh_block(name, host, user, port))
                res = h.sh(f"ssh -o BatchMode=yes -o ConnectTimeout=10 shipops-gate-{name} ping", check=False)
            elif p.get("ip"):
                ssh(name, replace_block_command("~/.ssh/config", "shipops-gate",
                                                ssh_block("shipops-gate", host, user, "~/.ssh/shipops-gate", port)))
                res = ssh(name, "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "
                                "shipops-gate ping", check=False)
            else:
                continue
            ok = '"ok": true' in res
            out.append({"name": name, "ok": ok, "detail": res.strip()[-200:] or "no answer from the gate"})
        except Exception as exc:  # noqa: BLE001 (one unreachable VM must not stop the others)
            out.append({"name": name, "ok": False, "detail": str(exc)[:200]})
        reg.audit("gate", "repoint", name, host=host, ok=out[-1]["ok"])
    return out


# --- the operator's door: a chat bot (or a person) running ShipOps commands through the gate -----------------------
CLI_ALLOW_DEFAULT = ["list", "status", "new", "change", "login", "stop", "start", "health", "capacity", "retire",
                     "doctor", "secrets", "requests", "request-take", "request-note", "request-done", "request-reject", "request-pass",
                     "request-wait", "overview", "needs", "note", "notes", "note-rm"]


def cli_authorized_line(label: str, public_key: str, shipops_bin: str) -> str:
    """Pure: authorized_keys entry for an operator key (gate.cli_allow decides which subcommands). Unit-tested."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", label):
        raise ValueError("bad label")
    if not public_key.startswith("ssh-ed25519 ") or "\n" in public_key.strip():
        raise ValueError("operator key must be a single ssh-ed25519 public key")
    return f'command="{shipops_bin} gate-cli {label}",{AUTH_LINE_OPTS} {public_key.strip()}'


def cli_args(original: str, allow: list[str]) -> list[str]:
    """Pure: SSH_ORIGINAL_COMMAND -> argv for the CLI, or ValueError. A leading `shipops` and leading VAR=value
    words (old `HOME=... shipops ...` habits) are dropped; --config is refused. Unit-tested."""
    args = shlex.split(original or "")
    while args and re.fullmatch(r"[A-Z_][A-Z0-9_]*=.*", args[0]):
        args = args[1:]
    if args and args[0] in ("shipops", "/usr/local/bin/shipops"):
        args = args[1:]
    if not args:
        raise ValueError("no command")
    if args[0] not in allow:
        raise ValueError(f"'{args[0]}' is not allowed through the gate (gate.cli_allow: {', '.join(allow)})")
    if any(a == "--config" or a.startswith("--config=") for a in args):
        raise ValueError("--config is not allowed through the gate")
    return args


SA_TOKEN = "/var/run/secrets/kubernetes.io/serviceaccount/token"


def incluster_env(env: dict, token_exists: bool) -> dict:
    """Pure: an SSH session in a pod lacks the KUBERNETES_SERVICE_* variables kubectl needs for its in-cluster config
    (sshd does not pass the container's env), so kubectl dials localhost:8080 and e.g. doctor saw no CronJobs."""
    if not token_exists or env.get("KUBERNETES_SERVICE_HOST"):
        return {}
    return {"KUBERNETES_SERVICE_HOST": "kubernetes.default.svc", "KUBERNETES_SERVICE_PORT": "443"}


def cli_main(label: str, settings: config.Settings, reg: registry.Registry) -> int:
    import os
    os.environ.update(incluster_env(dict(os.environ), os.path.exists(SA_TOKEN)))
    allow = list(settings.get("gate.cli_allow") or CLI_ALLOW_DEFAULT)
    try:
        args = cli_args(os.environ.get("SSH_ORIGINAL_COMMAND", ""), allow)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        reg.audit(f"gate-cli:{label}", "refused", None, command=os.environ.get("SSH_ORIGINAL_COMMAND", "")[:200])
        return 2
    reg.audit(f"gate-cli:{label}", "command", args[1] if len(args) > 1 and not args[1].startswith("-") else None,
              command=" ".join(args)[:200])
    os.environ["SHIPOPS_ACTOR"] = f"gate-cli:{label}"    # requests, passes and notes name the operator, like the steward
    from . import cli
    return cli.main(args)
