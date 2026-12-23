"""The steward: one project VM (normally ShipOps' own) that runs ShipOps for every project, so the owner never has to go
back to the ShipOps host's shell for ShipOps work.

A project in settings `gate.steward` gets one more gate command, `ops <shipops command ...>`. It runs that ShipOps
command on the host, for any project, like the operator door (gate-cli) but from the steward's own gate key:
  - commands in `gate.steward_allow` only (default STEWARD_ALLOW_DEFAULT); --config is refused;
  - read-only and routine commands run at once (list, show, audit, overview, change, start, repair, requests ...);
  - commands that create, remove, stop or change the lab (OWNER_WORD_CMDS, or any --yes / --apply) run only when the
    owner sent `run <that exact command>` as a message of its own in the steward's session in the last 15 minutes
    (logged by the prompt hook, like "merge N");
  - every command is audited as `steward:<project>`. Secret values are never shown (no command prints them) and
    secret-set needs a terminal, so it stays with the owner.

Pure parts (allow, owner word, label repair) are unit-tested; `run` and `repair` call the CLI and Prism.
"""
from __future__ import annotations

import os
import re
import sys
import time
from typing import Any, Callable

from . import guard, registry

STEWARD_ALLOW_DEFAULT = [
    # see
    "list", "status", "show", "audit", "health", "capacity", "doctor", "overview", "scope", "needs", "requests", "builds",
    "secrets", "image", "menu-data",
    # routine: nudge, wake, log in, fix labels, keep VM context and owner keys current, work requests
    "change", "reply", "start", "login", "session", "repair", "sync-context", "sync-keys",
    "request-take", "request-note", "request-done", "request-reject", "request-pass", "request-wait",
    "note", "notes", "note-rm",
    # shared builders' Actions runners: status / logs at once, restart only with --yes on the owner's word
    "builder",
    # infra applies of merged PRs through the pinned Job: dry run at once, --yes on the owner's word
    "infra",
    # the launcher: status at once
    "launcher",
    # app builds: signing keys (dry run at once, --yes on the owner's word)
    "apps",
    # only on the owner's word (OWNER_WORD_CMDS) or as a dry run (no --yes / --apply); settings set --yes too
    "settings", "repo", "new", "retire", "stop", "adopt", "adopt-vm", "vm", "import", "apply", "dns", "publish",
]
OWNER_WORD_CMDS = {"repo", "new", "retire", "stop", "adopt", "adopt-vm", "vm", "publish"}
WRITE_FLAGS = ("--yes", "--apply")
NO_WORD_FLAGS = {"repair"}            # repair --yes only makes a label match the VM it describes
PROMPT_WINDOW_S = 900


def is_steward(settings, project: str) -> bool:
    s = settings.get("gate.steward") or []
    return project in ([s] if isinstance(s, str) else list(s))


def allow_list(settings) -> list[str]:
    return list(settings.get("gate.steward_allow") or STEWARD_ALLOW_DEFAULT)


def needs_owner_word(args: list[str]) -> bool:
    """Pure: does this command change the lab beyond routine work?"""
    if not args:
        return False
    if args[0] in OWNER_WORD_CMDS:
        return True
    return args[0] not in NO_WORD_FLAGS and any(a in WRITE_FLAGS or a.split("=")[0] in WRITE_FLAGS for a in args[1:])


def command_text(args: list[str]) -> str:
    return " ".join(args)


def _norm(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip().strip("`")).strip()
    return t[len("shipops "):] if t.startswith("shipops ") else t


def _words(text: str) -> list[str] | None:
    """Pure: the command as the shell splits it (quotes around a value don't matter), or None if it can't be split."""
    import shlex
    try:
        return shlex.split(_norm(text))
    except ValueError:
        return None


def owner_said(args: list[str], prompts: list[dict], now: float | None = None,
               window_s: int = PROMPT_WINDOW_S) -> bool:
    """Pure: did the owner send `run <this exact command>` (alone, recently)? prompts = [{"ts", "text"}]."""
    want = _norm(command_text(args))
    now = now or time.time()
    for p in prompts:
        if now - p["ts"] > window_s:
            continue
        cmd = guard.owner_command(p["text"])
        if cmd and cmd[0] == "run" and (_norm(cmd[1]) == want or _words(cmd[1]) == [a for a in args if a]):
            return True
    return False


REPLY_LINES_DEFAULT, REPLY_LINES_MAX = 60, 300


def reply_text(raw: str, lines: int = REPLY_LINES_DEFAULT) -> str:
    """Pure: the tail of a project agent's screen (its tmux window 0) as `shipops ops reply` shows it: trailing blank
    lines and the empty input box dropped, at most REPLY_LINES_MAX lines, credentials redacted."""
    from .observe import redact
    rows = [r.rstrip() for r in (raw or "").splitlines()]
    while rows and not rows[-1].strip():
        rows.pop()
    n = max(1, min(int(lines or REPLY_LINES_DEFAULT), REPLY_LINES_MAX))
    return redact("\n".join(rows[-n:]))


def true_state(label: str, has_vm: bool, power: str | None) -> str | None:
    """Pure: the label a project should have given its VM's real power state, or None when it is right (or cannot be
    judged). Labels from before the VM existed (idea, imported) or from its first boot (created, booting) never stay
    once there is a VM; a VM that is on is active (warm = on at the floor size), one that is off is cold (stopped =
    the owner stopped it)."""
    if not has_vm or label in ("retired", "creating") or power not in ("ON", "OFF"):
        return None
    on = power == "ON"
    if label in ("idea", "imported", "created", "booting"):
        return "active" if on else "cold"
    if label in ("cold", "stopped") and on:
        return "active"
    if label in ("active", "warm") and not on:
        return "cold"
    return None


def check(settings, project: str, args: list[str], prompts: list[dict], now: float | None = None) -> str | None:
    """Pure-ish: why this steward command is refused, or None. prompts = the steward session's logged owner prompts."""
    if not is_steward(settings, project):
        return f"{project} is not a steward project (settings gate.steward)"
    if not args:
        return "no command"
    allow = allow_list(settings)
    if args[0] not in allow:
        return f"'{args[0]}' is not allowed for the steward (gate.steward_allow: {', '.join(allow)})"
    if any(a == "--config" or a.startswith("--config=") for a in args):
        return "--config is not allowed through the gate"
    if needs_owner_word(args) and not owner_said(args, prompts, now):
        return (f"this changes the lab: the owner must send `run {command_text(args)}` as a message of its own "
                f"in this chat first (valid {PROMPT_WINDOW_S // 60} minutes)")
    return None


def owner_prompts(reg, project: str) -> list[dict]:
    import json
    out = []
    for a in reg.audit_log(project, limit=100):
        if a["action"] in registry.PROMPT_ACTIONS:
            try:
                out.append({"ts": a["ts"], "text": json.loads(a["detail"]).get("text", "")})
            except ValueError:
                continue
    return out


def run(project: str, rest: list[str], settings, reg) -> int:
    """The gate's `ops`: check, audit, then run the ShipOps CLI in this process (output streams to the VM)."""
    args = list(rest)
    if args and args[0] in ("shipops", "/usr/local/bin/shipops"):
        args = args[1:]
    why = check(settings, project, args, owner_prompts(reg, project))
    actor = f"steward:{project}"
    if why:
        print(f"refused: {why}", file=sys.stderr)
        reg.audit(actor, "refused", None, command=command_text(args)[:200], reason=why[:200])
        return 2
    target = args[1] if len(args) > 1 and not args[1].startswith("-") else None
    reg.audit(actor, "command", target, command=command_text(args)[:200], owner_word=needs_owner_word(args))
    os.environ["SHIPOPS_ACTOR"] = actor          # requests taken/done name the steward
    from . import cli
    return cli.main(args)


def repair(settings, reg, get_vm: Callable[[str], dict], names: list[str] | None, live: bool,
           out: Callable[[str], None] = print) -> list[dict[str, Any]]:
    """Make every project's label match its VM (Prism power state). Dry run unless live."""
    fixed = []
    for p in reg.all():
        if names and p["name"] not in names:
            continue
        if not p.get("vm_ext_id"):
            continue
        try:
            power = (get_vm(p["vm_ext_id"]) or {}).get("powerState")
        except Exception as exc:  # noqa: BLE001 (one VM Prism cannot find must not stop the rest)
            out(f"{p['name']:24} {p['state']:10} cannot read the VM: {str(exc)[:100]}")
            continue
        want = true_state(p["state"], True, power)
        if not want:
            continue
        out(f"{p['name']:24} {p['state']:10} -> {want:10} (VM {power}){'' if live else '  (dry run: --yes fixes it)'}")
        if live:
            reg.update(p["name"], state=want)
            reg.audit(os.environ.get("SHIPOPS_ACTOR", "shipops-cli"), "label", p["name"], was=p["state"], now=want,
                      power=power)
        fixed.append({"name": p["name"], "was": p["state"], "now": want, "power": power})
    if not fixed:
        out("every label matches its VM")
    return fixed
