"""Work-org merges on the VM (owners in `git.vm_merge_owners`, e.g. a work org the ShipOps App is not installed on).

There the project's agent merges with the VM's own gh login, so the two merge denies are left out (and removed by
sync-context), and a PreToolUse hook lets `gh pr merge <n>` through only when the owner's last message in that session
is exactly "merge <n>" (the gate's rule, from the session transcript) and the command pins the head commit
(--match-head-commit). Everything else about merging (CI green, the shown commit) is in the guide.
"""
from __future__ import annotations

import copy

MERGE_DENIES = ("Bash(gh pr merge:*)", "Bash(gh api:*merge*)")
HOOK_PATH = "/usr/local/bin/shipops-merge-guard"

HOOK = r'''#!/usr/bin/env python3
# shipops: on work-org projects, `gh pr merge` runs only after the owner's own "merge <n>" (the last message) and with
# --match-head-commit. Any other merge attempt is refused (exit 2: Claude Code shows the reason to the agent).
import json, re, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
cmd = ((data.get("tool_input") or {}).get("command") or "")
if not re.search(r"\bgh\s+(pr\s+merge|api\b.*merge)", cmd):
    sys.exit(0)
def refuse(why):
    print("shipops: " + why, file=sys.stderr)
    sys.exit(2)
if re.search(r"\bgh\s+api\b", cmd):
    refuse("merge with `gh pr merge <n> --match-head-commit <sha>` after the owner's \"merge <n>\", not the API")
m = re.search(r"\bgh\s+pr\s+merge\s+#?(\d+)", cmd)
if not m:
    refuse("name the PR number: gh pr merge <n> --match-head-commit <sha>")
n = int(m.group(1))
if not re.search(r"--match-head-commit[ =][0-9a-f]{7,40}", cmd):
    refuse("pin the commit the owner was shown: add --match-head-commit <sha>")
last = ""
try:
    for line in open(data.get("transcript_path") or ""):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("type") != "user" or e.get("isMeta"):
            continue
        c = (e.get("message") or {}).get("content")
        if isinstance(c, list):
            if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                continue
            c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
        if isinstance(c, str) and c.strip() and not c.lstrip().startswith("<"):
            last = c.strip()
except Exception:
    pass
w = re.fullmatch(r"(?:(?:ok|okay|yes|yep|go|please)[,!.]?\s+)*merge\s+((?:#?\d+(?:\s*(?:,|and|&)?\s*))+)(?:\s+please)?\s*[.!]?", last, re.I)
if not w or n not in {int(x) for x in re.findall(r"\d+", w.group(1))}:
    refuse(f"the owner's last message is not \"merge {n}\" (as a message of its own): ask them to send it")
sys.exit(0)
'''


def owners(settings) -> set[str]:
    raw = (settings.get("git.vm_merge_owners") if settings else None) or []
    return {raw} if isinstance(raw, str) else set(raw)


def on_vm(project: dict, settings) -> bool:
    return (project.get("owner") or "") in owners(settings)


def claude_settings(base: dict, project: dict, settings) -> dict:
    """Pure: the VM's Claude settings for this project (work-org merge: no merge denies, the guard hook)."""
    if not on_vm(project, settings):
        return base
    s = copy.deepcopy(base)
    s["permissions"]["deny"] = [d for d in s["permissions"]["deny"] if d not in MERGE_DENIES]
    s["_drop"] = list(s.get("_drop", [])) + list(MERGE_DENIES)
    s["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [{"type": "command", "command": HOOK_PATH}]}]
    return s


GUIDE = """
## Merging in a work org (this project)
ShipOps' gate can't reach this repo's org, so you merge with this VM's own gh login, the same way: only after the
owner sends `merge <n>` in this chat as a message of its own, only with CI green, and pinned to the commit you showed:
`gh pr merge <n> --squash --match-head-commit <sha>`. A ShipOps hook refuses any other merge. Never push to main.
- Nothing in this repo may show ShipOps or an AI: commits and PRs as the owner only, no Co-Authored-By / session
  trailers, no "Generated with" lines, plain branch names, no ShipOps files.
- CI and builds on ShipOps' throwaway pool VMs: `runs-on: [self-hosted, ci-windows]` (or ci-macos, ci-linux) and
  `actions/checkout` with the job token. This VM's runner poller hands each queued job to a pool VM as a single-use
  runner registered with your gh login; no other setup and no tokens.
"""
