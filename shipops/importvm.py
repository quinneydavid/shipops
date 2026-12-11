"""Bring a project into its new build VM AS IT IS: the working copy (uncommitted changes, untracked files, local
branches) and the Claude sessions it was built in, so `claude --resume` on the VM continues where you left off.

  code      the local folder is copied over a fresh clone (dependency/build folders left out). If the folder has
            its own .git with a remote (so shared history) it comes too (local branches, stashes); otherwise the
            clone's history stays and the local files show up as changes.
  sessions  Claude stores sessions per working directory (~/.claude/projects/<dir with / as ->). A per-project folder
            is copied whole; from a shared folder (sessions run from the home directory) only sessions where the
            project is a large part of the conversation are copied. They land in the VM's folder for its repo path.
  notes     NOTES.local.md in the working copy, excluded from Git (.git/info/exclude): never committed or published.
"""
from __future__ import annotations

import glob
import os
import shlex
import subprocess
from typing import Callable

EXCLUDES = ["node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build", ".next", "target",
            ".cache", ".mypy_cache", ".ruff_cache", "*.pyc"]


def claude_dir(path: str) -> str:
    """Pure: Claude Code's session folder name for a working directory (/home/dev/shipops/x -> -home-dev-shipops-x)."""
    return path.rstrip("/").replace("/", "-").replace(".", "-")


def pick_sessions(folder: str, needle: str, min_mentions: int = 20, min_share: float = 0.0) -> list[str]:
    """Session files in `folder` that mention `needle` (e.g. "projects/smokehouse") at least min_mentions times."""
    out = []
    for f in sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*.jsonl"))):
        try:
            text = open(f, errors="replace").read()
        except OSError:
            continue
        n = text.count(needle)
        if n >= min_mentions and (not min_share or n / max(1, text.count("\n")) >= min_share):
            out.append(f)
    return out


def copy_tree(src: str, host: str, dst: str, run: Callable = subprocess.run) -> str:
    """rsync a local folder over the VM's working copy (over SSH with the project's host entry)."""
    args = ["rsync", "-a", "--info=stats1"] + [f"--exclude={e}" for e in EXCLUDES]
    src_x = os.path.expanduser(src)
    has_git = os.path.isdir(os.path.join(src_x, ".git")) and bool(
        run(["git", "-C", src_x, "remote"], capture_output=True, text=True).stdout.strip())   # no remote = unrelated history
    if not has_git:
        args.append("--exclude=.git")          # keep the clone's history; local files show up as changes
    args += ["-e", "ssh -o BatchMode=yes", os.path.expanduser(src).rstrip("/") + "/", f"{host}:{dst.rstrip('/')}/"]
    r = run(args, capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(f"copy {src} -> {host}:{dst}: {(r.stderr or '').strip()[-300:]}")
    return "with its own .git" if has_git else "over the clone"


def copy_sessions(files: list[str], host: str, vm_repo: str, ssh: Callable, run: Callable = subprocess.run) -> int:
    if not files:
        return 0
    target = f".claude/projects/{claude_dir(vm_repo)}"
    ssh(host, f"mkdir -p ~/{target} && chmod 700 ~/.claude")
    r = run(["rsync", "-a", "-e", "ssh -o BatchMode=yes", *files, f"{host}:{target}/"], capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(f"copy sessions -> {host}: {(r.stderr or '').strip()[-300:]}")
    return len(files)


def write_notes(host: str, vm_repo: str, text: str, ssh: Callable) -> None:
    """NOTES.local.md in the working copy, excluded from Git."""
    ssh(host, f"cd {shlex.quote(vm_repo)} && cat > NOTES.local.md <<'SHIPOPS_NOTES'\n{text.rstrip()}\nSHIPOPS_NOTES\n"
              "grep -qx 'NOTES.local.md' .git/info/exclude 2>/dev/null || echo NOTES.local.md >> .git/info/exclude")
