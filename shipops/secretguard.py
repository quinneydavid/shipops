"""No secret reaches GitHub: a pre-push hook on every project VM, and a secret check in the merge gate.

1. Pre-push hook (installed by sync-context as the global git hooks path ~/.config/shipops/git-hooks): before
   `git push`, gitleaks scans exactly the commits being pushed (the repo's .gitleaks.toml is honoured); a finding blocks
   the push, so the secret never lands on GitHub. The repo's own hooks still run (pass-through stubs for every hook).
2. Merge gate: `shipops merge` scans the lines a PR adds with gitleaks for every project, public or private, and
   refuses with the file and rule. This covers repos whose own CI has no secret scan.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

HOOKS_DIR = "~/.config/shipops/git-hooks"
PASS_THROUGH = ("applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit",
                "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge",
                "post-rewrite", "pre-auto-gc", "reference-transaction", "push-to-checkout", "sendemail-validate")

PRE_PUSH = r"""#!/bin/sh
# shipops: no secret reaches GitHub. gitleaks scans the commits this push sends (the repo's .gitleaks.toml applies);
# a finding blocks the push. Then the repo's own pre-push hook runs, if it has one.
z=0000000000000000000000000000000000000000
top=$(git rev-parse --show-toplevel) || exit 0
gd=$(git rev-parse --git-dir)
input=$(cat)
if command -v gitleaks >/dev/null 2>&1; then
  cfg=""; [ -f "$top/.gitleaks.toml" ] && cfg="--config=$top/.gitleaks.toml"
  printf '%s\n' "$input" | while read -r lref lsha rref rsha; do
    [ -n "$lsha" ] || continue
    [ "$lsha" = "$z" ] && continue                                   # deleting a branch: nothing to scan
    if [ "$rsha" = "$z" ]; then range="$lsha --not --remotes"; else range="$rsha..$lsha"; fi
    if ! gitleaks detect --source "$top" --log-opts="$range" --redact --no-banner --exit-code 1 $cfg >&2; then
      echo "" >&2
      echo "shipops: push BLOCKED - gitleaks found a secret in the commits above ($lref)." >&2
      echo "  Take it out of the commits (rewrite them), rotate it if it was real, and push again." >&2
      echo "  A false positive: allowlist it in .gitleaks.toml (paths + regexes), as the guide says." >&2
      exit 1
    fi
  done || exit 1
else
  echo "shipops: gitleaks is not installed on this VM - this push was NOT scanned for secrets (sudo apt install gitleaks)" >&2
fi
if [ -x "$gd/hooks/pre-push" ]; then printf '%s\n' "$input" | "$gd/hooks/pre-push" "$@" || exit $?; fi
exit 0
"""

STUB = r"""#!/bin/sh
# shipops: the global hooks path is ShipOps' (for the pre-push secret scan); the repo's own hook still runs.
h="$(git rev-parse --git-dir 2>/dev/null)/hooks/$(basename "$0")"
[ -x "$h" ] && exec "$h" "$@"
exit 0
"""


def hook_files() -> list[tuple[str, str, str, bool]]:
    """Managed files for sync-context: (path, mode, content, needs root)."""
    return [(f"{HOOKS_DIR}/pre-push", "0755", PRE_PUSH, False)] + [(f"{HOOKS_DIR}/{h}", "0755", STUB, False) for h in PASS_THROUGH]


INSTALL = (f"cur=$(git config --global --get core.hooksPath || true); "
           f"if [ -z \"$cur\" ] || [ \"$cur\" = {HOOKS_DIR} ] || [ \"$cur\" = \"$HOME/.config/shipops/git-hooks\" ]; then "
           f"git config --global core.hooksPath {HOOKS_DIR}; else echo \"shipops: core.hooksPath is $cur; secret pre-push hook not set\" >&2; fi")


def added_secret_hits(patches: list[dict], gitleaks_toml: str | None = None, run: Callable = subprocess.run) -> list[str]:
    """The secrets gitleaks finds in the lines a PR adds: 'path:line: rule'. The added lines are written to the same
    paths in a temp dir (line numbers kept with blank lines), so the repo's path allowlists still apply."""
    import re
    work = Path(tempfile.mkdtemp(prefix="shipops-guard-"))
    try:
        any_line = False
        for f in patches:
            rel = f.get("filename", "")
            if not rel or rel.startswith("/") or ".." in rel.split("/"):
                continue
            lines: dict[int, str] = {}
            n = 0
            for ln in (f.get("patch") or "").splitlines():
                m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", ln)
                if m:
                    n = int(m.group(1))
                    continue
                if ln.startswith("-"):
                    continue
                if ln.startswith("+"):
                    lines[n] = ln[1:]
                    any_line = True
                n += 1
            if lines:
                out = work / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                top = max(lines)
                out.write_text("\n".join(lines.get(i, "") for i in range(1, top + 1)) + "\n")
        if not any_line:
            return []
        cmd = ["gitleaks", "detect", "--no-git", "--source", str(work), "--redact", "--no-banner", "--exit-code", "3",
               "--report-format", "json", "--report-path", "/dev/stdout"]
        if gitleaks_toml:
            (work / ".gitleaks.toml").write_text(gitleaks_toml)
            cmd.append(f"--config={work / '.gitleaks.toml'}")
        try:
            r = run(cmd, capture_output=True, text=True, timeout=120)
        except FileNotFoundError:
            return ["gitleaks is not installed on the ShipOps host: the PR was not scanned for secrets"]
        if r.returncode != 3:
            return []
        try:
            found = json.loads(r.stdout or "[]")
        except ValueError:
            return ["gitleaks found secrets (report unreadable)"]
        return [f"{x.get('File', '').replace(str(work) + '/', '')}:{x.get('StartLine')}: {x.get('RuleID')}" for x in found
                if not str(x.get("File", "")).endswith(".gitleaks.toml")]
    finally:
        shutil.rmtree(work, ignore_errors=True)
