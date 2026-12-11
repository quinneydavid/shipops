"""The merge guard: pure rules, unit-tested. Callers fetch the facts; this decides.

A merge is allowed only when every rule passes:
- the owner named this PR (a logged `merge <n>` prompt from this project's session in the last N minutes);
- the PR belongs to the project (branch shipops/<project>/... in the project repo or a lab repo);
- not a draft, mergeable, open;
- the head is the exact SHA the owner was shown;
- every check is green (success / neutral / skipped), none pending or failed, and at least one check ran;
- no `owner-only` label;
- order: every "after <repo> #N" in the PR body is merged, and for infra repos also applied.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

# The PR label that keeps a PR for the owner to merge directly.

OWNER_ONLY_LABELS = ("owner-only",)
GREEN = {"success", "neutral", "skipped"}
ORDER_RE = re.compile(r"after\s+([a-z0-9._-]+)\s*#(\d+)", re.I)
MERGE_PROMPT_RE = re.compile(r"\bmerge\s+((?:#?\d+[\s,]*(?:and\s+)?)+)", re.I)


@dataclass
class MergeFacts:
    project: str
    repo: str
    number: int
    shown_sha: str
    pr: dict
    checks: list[dict]
    prompts: list[dict]                       # [{"ts": float, "text": str}] logged from the project's session
    deps: dict[str, dict] = field(default_factory=dict)   # "repo#N" -> {"merged": bool, "applied": bool}
    project_repo: str = ""
    lab_repos: tuple[str, ...] = ()          # git.lab_repos: the GitOps/infra repos any project may open PRs in
    apply_repos: tuple[str, ...] = ()        # git.apply_repos: repos whose merged PRs must also be applied
    prompt_window_s: int = 900
    now: float | None = None
    paths: tuple[str, ...] = ()              # project's path limit in its own repo (a shared repo, e.g. infra)
    files: tuple[str, ...] = ()              # paths the PR touches
    owner_only_labels: tuple[str, ...] = OWNER_ONLY_LABELS   # merge.owner_only_labels: PRs only the owner merges


OWNER_CMD_RE = re.compile(r"^\s*(?:(?:ok|okay|yes|yep|go|please)[,!.]?\s+)*(merge|release|publish|run)\s+(.{1,70}?)"
                          r"(?:\s+please)?\s*[.!]?\s*$", re.I)


def owner_command(text: str) -> tuple[str, str] | None:
    """Pure: (verb, argument) when the WHOLE message is an owner command ("merge 1", "merge #3 and 4",
    "release 1.2.0", "publish survival", "run retire pitops --yes" for the steward, optionally "please ..."). A longer message that merely mentions the words, a
    ShipOps note typed into the session, or pasted text never counts."""
    t = (text or "").strip()
    if len(t) > 80 or "\n" in t or t.lower().startswith("shipops note") or "<pasted_content" in t:
        return None
    m = OWNER_CMD_RE.match(t)
    return (m.group(1).lower(), m.group(2).strip()) if m else None


def prompt_numbers(text: str) -> set[int]:
    cmd = owner_command(text)
    if not cmd or cmd[0] != "merge" or not re.fullmatch(r"(?:#?\d+(?:\s*(?:,|and|&)?\s*))+", cmd[1], re.I):
        return set()
    return {int(n) for n in re.findall(r"\d+", cmd[1])}


def order_requirements(body: str | None) -> list[str]:
    return [f"{repo}#{num}" for repo, num in ORDER_RE.findall(body or "")]


def check_merge(f: MergeFacts) -> list[str]:
    problems: list[str] = []
    now = f.now or time.time()
    recent = [p for p in f.prompts if now - p["ts"] <= f.prompt_window_s]
    if not any(f.number in prompt_numbers(p["text"]) for p in recent):
        problems.append(f"Unable to merge #{f.number}. The owner has not sent `merge {f.number}` in this session in the "
                        f"last {f.prompt_window_s // 60} minutes. The command counts only as a message of its own: "
                        f"ask the owner to send `merge {f.number}` alone.")
    head_ref = (f.pr.get("head") or {}).get("ref", "")
    if f.repo not in (f.project_repo, *f.lab_repos):
        problems.append(f"{f.repo} is not this project's repo or a lab repo")
    if not head_ref.startswith(f"shipops/{f.project}/"):
        problems.append(f"branch {head_ref!r} is not shipops/{f.project}/... (not this project's PR)")
    if f.paths and f.repo == f.project_repo:
        outside = [x for x in f.files if not any(x == p.rstrip("/") or x.startswith(p if p.endswith("/") or "*" not in p else p.split("*")[0]) for p in f.paths)]
        if outside:
            problems.append(f"PR touches files outside this project's paths ({', '.join(f.paths)}): {', '.join(outside[:5])}")
    if f.pr.get("state") != "open":
        problems.append(f"PR is {f.pr.get('state')}")
    if f.pr.get("draft"):
        problems.append("PR is a draft")
    if f.pr.get("mergeable") is False:
        problems.append("PR has conflicts")
    head_sha = (f.pr.get("head") or {}).get("sha", "")
    if head_sha != f.shown_sha:
        problems.append(f"Unable to merge. The PR changed after the owner reviewed it (head {head_sha[:7]}, shown {f.shown_sha[:7]}). Show it again.")
    if not f.checks:
        problems.append("no checks have run")
    for c in f.checks:
        state = str(c.get("state", "")).lower()
        if state not in GREEN:
            problems.append(f"check {c.get('name')} is {state or 'unknown'}")
    if any(lbl.get("name") in f.owner_only_labels for lbl in f.pr.get("labels") or []):
        problems.append("Unable to merge. The PR is labelled for the owner to merge directly.")
    for dep in order_requirements(f.pr.get("body")):
        state = f.deps.get(dep, {})
        if not state.get("merged"):
            problems.append(f"{dep} must be merged first")
        elif dep.split("#")[0] in f.apply_repos and not state.get("applied"):
            problems.append(f"Unable to merge. {dep} is merged but not applied yet. Run the apply first.")
    return problems
