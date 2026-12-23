"""Agent session on a VM over SSH: Claude login health, login relay, Remote Control start + link."""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone

URL_RE = re.compile(r"https://(?:claude\.ai|claude\.com|[\w.-]*\.claude\.com|[\w.-]*anthropic\.com)/\S+")   # login moved to claude.com (Nov 2026)
SESSION_URL_RE = re.compile(r"https://claude\.ai/code/\S+")


class SessionError(Exception):
    pass


@dataclass
class LoginHealth:
    state: str          # ok | renew_soon | needs_login | wrong_auth | unreachable | unknown
    expires_at: str | None
    detail: str

    def observation(self, now: float | None = None) -> dict:
        """Timestamp the login check independently of VM activity. Never persist the detail."""
        return {"login": self.state, "login_expires": self.expires_at,
                "login_at": time.time() if now is None else now}


def ssh(host: str, command: str, timeout: int = 60, check: bool = True) -> str:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host,
                        f"SHIPOPS_NO_TMUX=1 bash -lc {shlex.quote(command)}"],
                       capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise SessionError(f"ssh {host}: exit {r.returncode}: {r.stderr.strip()[:300]}")
    if r.returncode != 0 and not r.stdout.strip():          # unchecked and silent: say why, instead of "no answer"
        return f"[exit {r.returncode}] {r.stderr.strip()[-300:]}"
    return r.stdout


def parse_auth_status(raw: str, now: datetime | None = None, renew_days: int = 3) -> LoginHealth:
    """Interpret `claude auth status --json`. Pure, unit-tested."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return LoginHealth("unknown", None, "auth status did not return JSON")
    if not isinstance(data, dict) or type(data.get("loggedIn")) is not bool:      # claude not found / failed: no answer is not a logout
        return LoginHealth("unknown", None, "no answer from claude auth status")
    if not data.get("loggedIn"):
        return LoginHealth("needs_login", None, "not logged in")
    if not isinstance(data.get("authMethod"), str) or not data["authMethod"].strip():
        return LoginHealth("unknown", None, "no auth method reported")
    if data.get("authMethod") != "claude.ai":
        return LoginHealth("wrong_auth", None, f"authMethod={data.get('authMethod')} (API billing risk)")
    exp = data.get("loginExpiresAt")
    if exp is not None:
        try:
            when = datetime.fromisoformat(exp.replace("Z", "+00:00"))
            left = (when - (now or datetime.now(timezone.utc))).total_seconds() / 86400
        except (AttributeError, TypeError, ValueError, OverflowError):
            return LoginHealth("unknown", None, "invalid login expiry")
        if left <= 0:
            return LoginHealth("needs_login", exp, "login expired")
        if left <= renew_days:
            return LoginHealth("renew_soon", exp, f"expires in {left:.1f} days")
    return LoginHealth("ok", exp, f"plan {data.get('planTier') or data.get('subscriptionType')}")


# claude on PATH, else where the native installer puts it (not on PATH for non-interactive SSH logins)
CLAUDE_BIN = '"$(command -v claude || echo "$HOME/.local/bin/claude")"'


def login_health(host: str) -> LoginHealth:
    try:
        raw = ssh(host, f"{CLAUDE_BIN} auth status --json", timeout=30, check=False)
    except (subprocess.TimeoutExpired, SessionError) as exc:
        return LoginHealth("unreachable", None, str(exc))
    return parse_auth_status(raw)


def workdir_path(project: str, workdir: str | None = None) -> str:
    """Pure: the shell path of the project's working copy: its recorded workdir (an adopted VM keeps its own, e.g.
    ~/projects/<name>), else ~/shipops/<project>. A leading ~ stays unquoted so the shell expands it."""
    w = (workdir or "").strip() or f"~/shipops/{project}"
    if w.startswith("~/"):
        return "~/" + shlex.quote(w[2:])
    return shlex.quote(w)


def tmux(host: str, project: str, *args: str) -> str:
    return ssh(host, "tmux " + " ".join(shlex.quote(a) for a in args), check=False)


def ensure_tmux(host: str, project: str, workdir: str | None = None) -> None:
    ssh(host, f"tmux has-session -t {shlex.quote(project)} 2>/dev/null || "
              f"tmux new-session -d -s {shlex.quote(project)} -c {workdir_path(project, workdir)}")


def pane_text(host: str, project: str, window: str = "login") -> str:
    return tmux(host, project, "capture-pane", "-p", "-J", "-S", "-200", "-t", f"{project}:{window}")


def start_login(host: str, project: str, timeout: int = 60) -> str:
    """Start `claude auth login` in a tmux window and return the sign-in URL to relay to the user."""
    ensure_tmux(host, project)
    tmux(host, project, "kill-window", "-t", f"{project}:login")
    tmux(host, project, "new-window", "-d", "-n", "login", "-t", project, "claude auth login")
    deadline = time.time() + timeout
    while time.time() < deadline:
        m = URL_RE.search(pane_text(host, project))
        if m:
            return m.group(0)
        time.sleep(2)
    raise SessionError("no sign-in URL appeared; check the login window in tmux")


def finish_login(host: str, project: str, code: str) -> LoginHealth:
    """Type the code the user pasted back into the waiting prompt, then confirm the login."""
    if not re.fullmatch(r"[A-Za-z0-9_\-#.]{6,400}", code.strip()):
        raise SessionError("that does not look like a login code")
    tmux(host, project, "send-keys", "-t", f"{project}:login", code.strip(), "Enter")
    for _ in range(15):
        time.sleep(2)
        health = login_health(host)
        if health.state in ("ok", "renew_soon"):
            tmux(host, project, "kill-window", "-t", f"{project}:login")
            return health
    return login_health(host)


def ensure_repo(host: str, project: str, repo: str | None, workdir: str | None = None) -> str:
    """Clone the project repo to exactly ~/shipops/<project> once (never elsewhere). Returns a status word.

    Private repos need the VM's git credential helper (scoped short-lived token from the ShipOps broker, built in
    the merge/secrets step); until that exists a private clone fails with a clear message.
    """
    target = workdir_path(project, workdir)
    if workdir and workdir.rstrip("/") not in (f"~/shipops/{project}",):       # an adopted VM: its own working copy
        out = ssh(host, f"git -C {target} rev-parse --git-dir >/dev/null 2>&1 && echo present", check=False)
        if "present" in out:
            return "present"
    if not repo:
        ssh(host, f"mkdir -p {target} && cd {target} && (git rev-parse --git-dir >/dev/null 2>&1 || git init -q -b main)")
        return "local-only"
    out = ssh(host, f"if [ -d {target}/.git ]; then git -C {target} remote get-url origin; else "
                    f"git clone -q https://github.com/{shlex.quote(repo)}.git {target} && echo cloned; fi",
              timeout=300, check=False)
    if "cloned" in out:
        return "cloned"
    if f"github.com/{repo}" in out:
        return "present"
    raise SessionError(f"could not clone {repo} into {target} (private repo needs the git credential helper)")


def agent_running(host: str, project: str) -> bool:
    """True when window 0 of the project's tmux session is running the agent (claude/opencode)."""
    out = tmux(host, project, "display-message", "-p", "-t", f"{project}:0", "#{pane_current_command}").strip()
    # newer Claude Code shows its version as the process title (e.g. "2.1.42"): that is the agent too
    return out in {"claude", "node", "opencode"} or bool(re.fullmatch(r"\d+\.\d+\.\d+\S*", out))


def auto_mode(settings, p: dict | None = None) -> bool:
    """Whether agent sessions run without permission prompts: the project's `auto_mode` (record extra) if set, else
    Settings `agent.auto_mode` (default on: project VMs are disposable sandboxes, and a prompt stalls unattended
    work). Deny rules, the gate's refusals and the other non-prompt safety stay either way."""
    own = ((p or {}).get("extra") or {}).get("auto_mode")
    if isinstance(own, bool):
        return own
    v = settings.get("agent.auto_mode", True) if settings is not None else True
    return v if isinstance(v, bool) else str(v).lower() not in ("false", "no", "off", "0")


def agent_command(project: str, model: str | None, prompt: str | None, resume: bool, workdir: str | None = None,
                  auto: bool = True) -> str:
    """Pure: the command that starts an interactive, remotely controllable, named session. Unit-tested."""
    parts = ["claude", "--remote-control", shlex.quote(project)]
    if auto:
        parts += ["--permission-mode", "bypassPermissions"]
    if model:
        parts += ["--model", shlex.quote(model)]
    if resume:
        parts.append("--continue")
    if prompt:
        parts.append(shlex.quote(prompt))
    return f"cd {workdir_path(project, workdir)} && " + " ".join(parts)


# Claude Code hooks -> session state. Stop = the turn is over (waiting for the next message); Notification = a
# permission prompt or the idle reminder; a prompt or a finished tool call = working again; SessionEnd = gone.
AGENT_STATE = r"""#!/bin/sh
# shipops: record this Claude Code session as working / waiting (read by the ShipOps probe). Never fails the hook.
d="$HOME/.shipops/agents"; mkdir -p "$d" 2>/dev/null
id=$(sed -n 's/.*"session_id" *: *"\([A-Za-z0-9_-]*\)".*/\1/p' | head -n 1)
[ -n "$id" ] || exit 0
case "$1" in end) rm -f "$d/$id" ;; working|waiting) echo "$1" > "$d/$id" ;; esac
exit 0
"""
STATE_HOOKS = [("UserPromptSubmit", "", "working"), ("PostToolUse", "*", "working"), ("Stop", "", "waiting"),
               ("Notification", "permission_prompt|idle_prompt", "waiting"), ("SessionEnd", "", "end")]


def hooks_script() -> str:
    """Pure: only the working/waiting hooks (for VMs ShipOps adopts: nothing else in their Claude config changes)."""
    return ("python3 - <<'PY'\n"
            "import json, os, pathlib\n"
            "st = pathlib.Path.home() / '.shipops' / 'agent-state'\n"
            "st.parent.mkdir(exist_ok=True)\n"
            f"st.write_text({AGENT_STATE!r})\n"
            "os.chmod(st, 0o755)\n"
            "sp = pathlib.Path.home() / '.claude' / 'settings.json'\n"
            "sp.parent.mkdir(exist_ok=True)\n"
            "s = json.loads(sp.read_text()) if sp.exists() else {}\n"
            "hooks = s.setdefault('hooks', {})\n"
            f"for ev, matcher, arg in {STATE_HOOKS!r}:\n"
            "    cmd = f'{st} {arg}'\n"
            "    lst = hooks.setdefault(ev, [])\n"
            "    if not any(h.get('command') == cmd for e in lst for h in e.get('hooks', [])):\n"
            "        lst.append(dict({'hooks': [{'type': 'command', 'command': cmd}]}, **({'matcher': matcher} if matcher else {})))\n"
            "tmp = sp.with_suffix('.json.shipops-tmp')\n"
            "tmp.write_text(json.dumps(s, indent=2))\n"
            "os.replace(tmp, sp)\n"
            "print('hooks ok')\n"
            "PY")


def onboarding_script(project: str) -> str:
    """Pure: a python3 one-shot that pre-answers Claude Code's first-run questions in ~/.claude.json (theme picker,
    onboarding, trust for the project folder), merged into the file the login wrote, never replacing it.
    Without it a fresh VM's session waits forever on the theme screen (16 Nov, hello-app). Unit-tested."""
    return ("python3 - <<'PY'\n"
            "import json, os, pathlib\n"
            "p = pathlib.Path.home() / '.claude.json'\n"
            "d = json.loads(p.read_text()) if p.exists() else {}\n"
            "d.setdefault('theme', 'dark')\n"
            "d['hasCompletedOnboarding'] = True\n"
            "d['fullscreenUpsellSeenCount'] = max(int(d.get('fullscreenUpsellSeenCount') or 0), 99)\n"   # 'try the new renderer?' menu

            f"repo = str(pathlib.Path.home() / 'shipops' / {project!r})\n"
            "proj = d.setdefault('projects', {}).setdefault(repo, {})\n"
            "proj['hasTrustDialogAccepted'] = True\n"
            "proj['hasCompletedProjectOnboarding'] = True\n"
            "tmp = p.with_suffix('.json.shipops-tmp')\n"
            "tmp.write_text(json.dumps(d, indent=2))\n"
            "os.chmod(tmp, 0o600)\n"
            "os.replace(tmp, p)\n"
            # working / waiting per session: hooks write ~/.shipops/agents/<session id>, the controller's probe counts them
            "st = pathlib.Path.home() / '.shipops' / 'agent-state'\n"
            "st.parent.mkdir(exist_ok=True)\n"
            f"st.write_text({AGENT_STATE!r})\n"
            "os.chmod(st, 0o755)\n"
            "sp = pathlib.Path.home() / '.claude' / 'settings.json'\n"
            "sp.parent.mkdir(exist_ok=True)\n"
            "s = json.loads(sp.read_text()) if sp.exists() else {}\n"
            "hooks = s.setdefault('hooks', {})\n"
            f"for ev, matcher, arg in {STATE_HOOKS!r}:\n"
            "    cmd = f'{st} {arg}'\n"
            "    lst = hooks.setdefault(ev, [])\n"
            "    if not any(h.get('command') == cmd for e in lst for h in e.get('hooks', [])):\n"
            "        lst.append(dict({'hooks': [{'type': 'command', 'command': cmd}]}, **({'matcher': matcher} if matcher else {})))\n"
            "tmp = sp.with_suffix('.json.shipops-tmp')\n"
            "tmp.write_text(json.dumps(s, indent=2))\n"
            "os.replace(tmp, sp)\n"
            "PY")


def prepare_claude(host: str, project: str) -> None:
    ssh(host, onboarding_script(project))


def start_agent(host: str, project: str, model: str | None, prompt: str | None = None,
                resume: bool = False, timeout: int = 90, workdir: str | None = None, auto: bool = True) -> str | None:
    """Start the agent in tmux window 0 and return the claude.ai/code session link if it is printed."""
    prepare_claude(host, project)
    ensure_tmux(host, project, workdir)
    tmux(host, project, "send-keys", "-t", f"{project}:0", agent_command(project, model, prompt, resume, workdir, auto), "Enter")
    deadline = time.time() + timeout
    while time.time() < deadline:
        m = SESSION_URL_RE.search(pane_text(host, project, "0"))
        if m:
            return m.group(0)
        time.sleep(3)
    return None


def send_request(host: str, project: str, text: str) -> None:
    """Type a new request into the running interactive session (it then shows up in the app too)."""
    one_line = " ".join(text.split())
    if not one_line.lower().startswith("shipops note"):     # never mistaken for the owner's words by the gate
        one_line = "ShipOps note: " + one_line
    tmux(host, project, "send-keys", "-t", f"{project}:0", "-l", one_line)
    tmux(host, project, "send-keys", "-t", f"{project}:0", "Enter")


def session_link(host: str, project: str) -> str | None:
    m = SESSION_URL_RE.search(pane_text(host, project, "0"))
    return m.group(0) if m else None
