"""`shipops sync-context`: bring every running project VM up to the current ShipOps context.

Pushed in one SSH call per VM (files land atomically, nothing is read back except a version line):
  /usr/local/bin/shipops                  the VM client (cloudinit.VM_CLIENT)
  /usr/local/bin/shipops-log-prompt       the prompt hook (owner commands + ShipOps news)
  /usr/local/bin/shipops-git-credential   the token helper (project repo read/write, lab repos read-only)
  /usr/local/bin/gh                       gh with the project's token (only where the real gh is installed)
  /etc/shipops/lab-repos                  which repos get read-only tokens
  ~/.claude/CLAUDE.md                     the agent guide (vmtools.AGENT_GUIDE)
  ~/.claude/settings.json                 ShipOps' hook + permissions merged in; the agent's own entries are kept
  ~/.config/shipops/docs/*.md             longer guides an agent opens when it needs one (guides/)
  ~/.config/shipops/facts.md              the project's lab facts (facts.py)
  git config credential.useHttpPath       so the helper sees which repo a token is for
  ~/.tmux.conf                            vm.tmux_conf lines the user's file does not set yet (mouse, history)
  server menu (steward VM only)           /usr/local/bin/shipops-menu, its ~/.bashrc block, ssh Include (servermenu.py)

The version (a hash of everything except the facts) is recorded per project (extra.context) and shown by doctor and
the dashboard. `--facts-only` refreshes just the facts (the hourly job does that when they changed).
"""
from __future__ import annotations

import base64
import hashlib
import json
import shlex
import time
from pathlib import Path
from typing import Any, Callable

from . import cloudinit, servermenu, steward, vmtools, secretguard, vmsource, workmerge

# Installed only on managed Claude VMs when enabled. Never store the status-line input.
QUOTA_COMMAND = "/usr/local/bin/shipops-quota"
QUOTA_SCRIPT = r"""#!/usr/bin/env python3
import json, os, pathlib, sys, tempfile, time

path = pathlib.Path.home() / ".shipops" / "quota.json"
reading = {}
try:
    read = "--read" in sys.argv
    data = json.loads(path.read_text()) if read else json.load(sys.stdin).get("rate_limits") or {}
    for key in ("five_hour", "seven_day"):
        window = data.get(key) or {}
        used, reset = window.get("used_percentage"), window.get("resets_at")
        if type(used) in (int, float) and 0 <= used <= 100 and type(reset) is int and reset > time.time():
            reading[key] = {"used_percentage": used, "resets_at": reset}
    if reading:
        at = data.get("observed_at") if read else int(time.time())
        if type(at) is int:
            reading["observed_at"] = at
    if not read:
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            json.dump(reading, f)
        os.replace(f.name, path)
except (OSError, ValueError, TypeError, AttributeError):
    reading = {}
if "--read" in sys.argv:
    print(json.dumps(reading))
else:
    print("  ".join(label + " " + str(round(100 - reading[key]["used_percentage"], 1)) + "% left"
                    for key, label in (("five_hour", "5h"), ("seven_day", "7d")) if key in reading))
"""


SETTINGS_MERGE = r"""
import json, os, sys
p = os.path.expanduser("~/.claude/settings.json")
try:
    cur = json.load(open(p))
except Exception:
    cur = {}
want = json.loads(sys.argv[1])
drop = set(want.pop("_drop", []))
perms = cur.setdefault("permissions", {})
for k in ("allow", "deny", "ask"):
    have = [x for x in perms.get(k, []) if x not in drop]
    perms[k] = have + [x for x in want.get("permissions", {}).get(k, []) if x not in have]
    if not perms[k]:
        perms.pop(k)
for k, v in want.get("permissions", {}).items():
    if k not in ("allow", "deny", "ask"):
        perms[k] = v
for k, v in want.get("env", {}).items():            # ShipOps' env (TMPDIR on disk); the agent's other keys are kept
    v = os.path.expanduser(v) if isinstance(v, str) else v   # this VM's own home (an adopted VM's user is not dev)
    cur.setdefault("env", {})[k] = v
    if k == "TMPDIR":
        os.makedirs(v, exist_ok=True)
if "skipDangerousModePermissionPrompt" in want:   # auto mode starts sessions in bypassPermissions: no confirm screen
    cur["skipDangerousModePermissionPrompt"] = want["skipDangerousModePermissionPrompt"]
if "statusLine" in want:
    cur.setdefault("statusLine", want["statusLine"])
elif isinstance(cur.get("statusLine"), dict) and cur["statusLine"].get("command") == "/usr/local/bin/shipops-quota":
    cur.pop("statusLine")
hooks = cur.setdefault("hooks", {})
for ev, entries in want.get("hooks", {}).items():
    mine = [e for e in hooks.get(ev, []) if not any("/usr/local/bin/shipops" in h.get("command", "") for h in e.get("hooks", []))]
    hooks[ev] = mine + entries
os.makedirs(os.path.dirname(p), exist_ok=True)
tmp = p + ".shipops-tmp"
json.dump(cur, open(tmp, "w"), indent=2)
open(tmp, "a").write("\n")
os.replace(tmp, p)
"""


def guides() -> list[tuple[str, str, str, bool]]:
    """The guides in shipops/guides, for ~/.config/shipops/docs on every VM."""
    return [(f"~/.config/shipops/docs/{f.name}", "0644", f.read_text(), False)
            for f in sorted((Path(__file__).parent / "guides").glob("*.md"))]


def files_for(project: dict, settings, public: bool, spec: dict | None = None) -> list[tuple[str, str, str, bool]]:
    """Pure: (path, mode, content, needs root) for the managed files (facts excluded). spec: the project's parsed
    project.yaml (product name and opt-out for agent.standards), None when unknown."""
    name = project["name"]
    labs = " ".join(r for r in settings.get("git.lab_repos") or [] if r != (project.get("repo") or "").split("/")[-1] and r != name)
    return [
        ("/usr/local/bin/shipops", "0755", cloudinit.VM_CLIENT, True),
        ("/usr/local/bin/shipops-log-prompt", "0755", cloudinit.PROMPT_HOOK, True),
        ("/usr/local/bin/shipops-git-credential", "0755", cloudinit.GIT_CREDENTIAL, True),
        ("/etc/shipops/lab-repos", "0644", labs + "\n", True),
        ("~/.claude/CLAUDE.md", "0644", vmtools.guide(public, steward.is_steward(settings, name), vmtools.standards(settings, name, spec))
         + (workmerge.GUIDE if workmerge.on_vm(project, settings) else ""), False),
    ] + guides() + secretguard.hook_files() + ([(workmerge.HOOK_PATH, "0755", workmerge.HOOK, True),
                                     ("/usr/local/bin/shipops-runner-poll", "0755", vmsource.POLLER, True),
                                     ("/etc/shipops/runner-repo", "0644", (project.get("repo") or "") + "\n", True)]
                                    if workmerge.on_vm(project, settings) else [])


def extra_for(project: dict, settings) -> list[str]:
    """Pure: shell steps after the files: tmux mouse scrolling (every VM), the server menu (on the steward VM, removed
    elsewhere)."""
    return [servermenu.tmux_script(servermenu.tmux_lines(settings) +
                                   ([servermenu.TMUX_MENU_KEY] if steward.is_steward(settings, project["name"]) else [])),
            servermenu.menu_script(steward.is_steward(settings, project["name"])), secretguard.INSTALL,
            vmsource.CRON if workmerge.on_vm(project, settings) else vmsource.CRON_OFF]


def version(files: list[tuple[str, str, str, bool]], claude_settings: dict, extra: list[str] | None = None) -> str:
    h = hashlib.sha256()
    for step in extra or []:
        h.update(f"{step}\0".encode())
    for path, mode, content, _ in files:
        h.update(f"{path}\0{mode}\0{content}\0".encode())
    h.update(json.dumps(claude_settings, sort_keys=True).encode())
    return h.hexdigest()[:12]


def script(files: list[tuple[str, str, str, bool]], claude_settings: dict | None, facts_md: str | None,
           ver: str | None, extra: list[str] | None = None) -> str:
    """Pure: the one shell script run on the VM (as the dev user, sudo for system paths)."""
    out = ["set -e", "mkdir -p ~/.claude ~/.config/shipops/docs ~/.cache/shipops"]
    for path, mode, content, root in files:
        b64 = base64.b64encode(content.encode()).decode()
        dest = path.replace("~/", "$HOME/", 1)
        if root:
            out.append(f"sudo mkdir -p {dest.rsplit('/', 1)[0]} && printf '%s' {shlex.quote(b64)} | base64 -d | sudo tee {dest}.shipops-tmp >/dev/null "
                       f"&& sudo chmod {mode} {dest}.shipops-tmp && sudo mv {dest}.shipops-tmp {dest}")
        else:
            out.append(f"printf '%s' {shlex.quote(b64)} | base64 -d > {dest}.shipops-tmp && chmod {mode} {dest}.shipops-tmp && mv {dest}.shipops-tmp {dest}")
    if files:
        # the gh wrapper only where the real gh exists (install_gh puts it there on the first change)
        b64 = base64.b64encode(vmtools.GH_WRAPPER.encode()).decode()
        out.append(f"if [ -x /usr/bin/gh ]; then printf '%s' {shlex.quote(b64)} | base64 -d | sudo tee /usr/local/bin/gh >/dev/null && sudo chmod 0755 /usr/local/bin/gh; fi")
        # add ShipOps' helper next to any the VM already has (an adopted VM's own gh login stays first); never replace them
        out.append("git config --global --get-all credential.https://github.com.helper 2>/dev/null | grep -qx /usr/local/bin/shipops-git-credential "
                   "|| git config --global --add credential.https://github.com.helper /usr/local/bin/shipops-git-credential")
        out.append("git config --global credential.https://github.com.useHttpPath true")
        out.append("rm -f ~/.cache/shipops/git-token.json")          # the old single-token cache
    if claude_settings is not None:
        out.append(f"python3 -c {shlex.quote(SETTINGS_MERGE)} {shlex.quote(json.dumps(claude_settings))}")
    if facts_md is not None:
        b64 = base64.b64encode(facts_md.encode()).decode()
        out.append(f"printf '%s' {shlex.quote(b64)} | base64 -d > ~/.config/shipops/facts.md")
    out += list(extra or [])
    if ver:
        out.append(f"echo {shlex.quote(ver)} > ~/.config/shipops/context-version")
    out.append("echo SHIPOPS-SYNC-OK")
    return "\n".join(out) + "\n"


def targets(reg, names: list[str] | None = None) -> list[dict]:
    from . import keys
    out = []
    for p in reg.all():
        if names and p["name"] not in names:
            continue
        if p.get("state") in ("retired", "imported", "idea") or not p.get("ip") or p.get("harness") == "opencode":
            continue
        if not keys.key_exists(f"{p['name']}-gate"):
            continue
        out.append(p)
    return out


def project_yaml(gh, project: dict) -> dict | None:
    """The project's project.yaml from its repo (main), parsed; None without GitHub access or when unreadable."""
    repo = (project.get("repo") or "").split("/")[-1]
    if gh is None or not repo:
        return None
    try:
        import yaml
        raw = yaml.safe_load(gh.file(repo, "project.yaml") or "")
        return raw if isinstance(raw, dict) else None
    except Exception:  # noqa: BLE001 - the guide still goes out, with the project's name
        return None


def sync(settings, reg, names: list[str] | None = None, facts_only: bool = False, dry_run: bool = False,
         ssh: Callable | None = None, gh=None, files_cache: dict | None = None, out=print) -> list[dict[str, Any]]:
    """Push the context to each target VM. One VM failing never stops the others."""
    from . import facts as factsmod, scope as scopemod, session
    ssh = ssh or session.ssh
    results = []
    gitops_files = files_cache
    for p in targets(reg, names):
        name, x = p["name"], p.get("extra") or {}
        try:
            sc = None
            if gh is not None and scopemod.gitops_repo(settings):
                if gitops_files is None:
                    from . import release
                    gitops_files = release.repo_yaml_files(gh, scopemod.gitops_repo(settings), "main",
                                                           prefixes=scopemod.GITOPS_PREFIXES)
                sc = scopemod.load(settings, reg, p, gh, files=gitops_files)
            facts_md = factsmod.markdown(factsmod.build(settings, reg.get(name), sc))
            facts_hash = hashlib.sha256(facts_md.split("\n", 3)[-1].encode()).hexdigest()[:12]   # minus the timestamp line
            if facts_only:
                if facts_hash == (x.get("context") or {}).get("facts"):
                    results.append({"name": name, "ok": True, "detail": "facts unchanged"})
                    continue
                body = script([], None, facts_md, None)
                ver = (x.get("context") or {}).get("version")
            else:
                files = files_for(p, settings, vmtools.is_public(p), project_yaml(gh, p))
                extra = extra_for(p, settings)
                cs = workmerge.claude_settings(cloudinit.CLAUDE_SETTINGS, p, settings)
                if settings.get("tv.collect_quota") is True and p.get("harness") == "claude" and not x.get("adopted"):
                    files.append((QUOTA_COMMAND, "0755", QUOTA_SCRIPT, True))
                    cs = {**cs, "statusLine": {"type": "command", "command": QUOTA_COMMAND}}
                ver = version(files, cs, extra)
                body = script(files, cs, facts_md, ver, extra)
            if dry_run:
                results.append({"name": name, "ok": True, "detail": f"would push context {ver} ({len(body)} bytes)"})
                continue
            from . import gate as gatemod, keys as keysmod
            if keysmod.key_exists(f"{name}-gate") and settings.get("gate.host"):   # the gate's ssh alias, always current
                host, user, port = gatemod.gate_target(settings)
                fix = gatemod.replace_block_command("~/.ssh/config", "shipops-gate",
                                                    gatemod.ssh_block("shipops-gate", host, user, "~/.ssh/shipops-gate", port))
                body = f"if ! grep -qs '^Host shipops-gate$' ~/.ssh/config; then\n{fix}\nfi\n" + body   # only when missing
            res = ssh(name, body, timeout=90, check=False)
            ok = "SHIPOPS-SYNC-OK" in res
            if ok:
                reg.update(name, extra={"context": {"version": ver, "at": time.time(), "facts": facts_hash}})
            reg.audit("sync-context", "pushed" if ok else "push-failed", name, version=ver, facts_only=facts_only)
            results.append({"name": name, "ok": ok, "detail": f"context {ver}" if ok else (res.strip()[-160:] or "no answer")})
        except Exception as exc:  # noqa: BLE001
            results.append({"name": name, "ok": False, "detail": str(exc)[:160]})
    for r in results:
        out(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['name']:20} {r['detail']}")
    return results


WAKE_NOTE = ("ShipOps note: news from ShipOps arrived (shown above this message). If it unblocks your work, carry on "
             "with it now, and tell the owner in one line what changed.")


def wake_command(project: str, note: str = WAKE_NOTE) -> str:
    """Pure: shell for the VM that types the note into the project's tmux session, only when its agent is idle (every
    live Claude Code session's last hook said "waiting", none "working"). The note goes through the prompt hook, which
    shows the inbox: the agent acts by itself instead of waiting for the owner's next message. Prints WOKE if typed."""
    t = shlex.quote(f"{project}:0")
    return (f'd="$HOME/.shipops/agents"; '
            f'if tmux has-session -t {shlex.quote(project)} 2>/dev/null && ! grep -qlx working "$d"/* 2>/dev/null '
            f'&& grep -qlx waiting "$d"/* 2>/dev/null; then '
            f'tmux send-keys -t {t} -l {shlex.quote(note)} && tmux send-keys -t {t} Enter && echo WOKE; fi')


def notify(settings, reg, project: str, text: str, ssh: Callable | None = None, wake: bool = True) -> bool:
    """Append a line to the VM's ShipOps inbox and, when the agent is idle, prompt its session so it reads the news now
    (the prompt hook shows the inbox). A busy agent sees it with its next prompt, as before."""
    from . import session
    ssh = ssh or session.ssh
    line = f"- {time.strftime('%d %b %H:%M')}: {text.strip()}\n"
    b64 = base64.b64encode(line.encode()).decode()
    cmd = f"mkdir -p ~/.config/shipops && printf '%s' {shlex.quote(b64)} | base64 -d >> ~/.config/shipops/inbox.md && echo OK"
    if wake:
        cmd += f"; {wake_command(project)}"
    try:
        res = ssh(project, cmd, timeout=30, check=False)
    except Exception:  # noqa: BLE001 - VM off: the news waits in ShipOps (shown by overview)
        return False
    if "WOKE" in (res or ""):
        try:
            reg.audit("shipops", "agent-woken", project, reason=text.strip()[:120])
        except Exception:  # noqa: BLE001 - the audit is a nicety
            pass
    return "OK" in res
