"""Builders and the build queue: a project agent queues a build on a shared builder (a Mac, a Windows machine) instead of
filing a request. Plan: docs/plans/builders.md.

  settings  builders: {<name>: {kind: apple|windows, host, user, command, timeout_minutes}}
  project   project.yaml builds: [{name, builder}]
  VM        shipops build <target> --ref <ref> [--check|--upload]  ->  gate `build <target> <ref> <mode>`
            shipops builds                                         ->  gate `builds`
  tick      each builder runs one job at a time, oldest first; the result goes to the project's inbox (wakes the agent)

On the builder, ShipOps starts the configured command detached (apple: nohup sh; windows: Win32_Process Create, since
OpenSSH kills a session's processes when it closes) with {repo} {ref} {refname} {target} {mode} filled in, and a
read-only GitHub token in the file named by SHIPOPS_GIT_TOKEN_FILE. The log ends with `exit=<code>`; lines
`shipops-result: key=value` are passed to the agent. Pure parts are unit-tested; ssh is injected.
"""
from __future__ import annotations

import base64
import re
import subprocess
import time
from typing import Any, Callable

import yaml

KINDS = ("apple", "windows")          # linux (the build service) comes with the next step of the plan
MODES = ("check", "upload")
STATES = ("queued", "running", "done", "failed")
TIMEOUT_MINUTES = 120
TARGET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")
REFNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.:-]{1,253}$")
USER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
RESULT_RE = re.compile(r"shipops-result:\s*([A-Za-z0-9_.-]{1,40})=(\S.{0,300})")
EXIT_RE = re.compile(r"^exit=(-?\d+)\s*$")
PLACEHOLDERS = ("repo", "ref", "refname", "target", "mode")


class BuildError(ValueError):
    pass


def check_builders(value: Any) -> list[str]:
    """Pure: problems in Settings > Builders."""
    if not isinstance(value, dict):
        return ["builders: a mapping of name -> {kind, host, user, command}"]
    problems = []
    for name, b in value.items():
        if not TARGET_RE.match(str(name)):
            problems.append(f"builder '{name}': lowercase letters, digits, '.', '_' and '-'")
            continue
        if not isinstance(b, dict) or b.get("kind") not in KINDS:
            problems.append(f"builder {name}: kind is one of {', '.join(KINDS)}")
            continue
        if not HOST_RE.match(str(b.get("host") or "")):
            problems.append(f"builder {name}: host (a name or address)")
        if not USER_RE.match(str(b.get("user") or "")):
            problems.append(f"builder {name}: user (the account ShipOps logs in as)")
        cmd = str(b.get("command") or "")
        if not cmd.strip() or "\n" in cmd:
            problems.append(f"builder {name}: command (one line)")
        unknown = set(re.findall(r"\{(\w+)\}", cmd)) - set(PLACEHOLDERS)
        if unknown:
            problems.append(f"builder {name}: unknown placeholder {', '.join(sorted(unknown))}")
        t = b.get("timeout_minutes")
        if t is not None and (not isinstance(t, int) or not 5 <= t <= 1440):
            problems.append(f"builder {name}: timeout_minutes 5-1440")
    return problems


def builders(settings) -> dict[str, dict]:
    """The valid builders from settings (an invalid entry is left out, never half used)."""
    raw = (settings.get("builders") if settings else None) or {}
    return {n: b for n, b in raw.items() if not check_builders({n: b})} if isinstance(raw, dict) else {}


def targets(project_yaml: str | None) -> dict[str, dict]:
    """Pure: build targets from project.yaml `builds:` (name -> entry)."""
    try:
        raw = yaml.safe_load(project_yaml or "") or {}
    except yaml.YAMLError:
        return {}
    out = {}
    for t in (raw.get("builds") if isinstance(raw, dict) else None) or []:
        if isinstance(t, dict) and TARGET_RE.match(str(t.get("name") or "")) and t.get("builder"):
            out[str(t["name"])] = {"name": str(t["name"]), "builder": str(t["builder"])}
    return out


def render_command(template: str, values: dict[str, str]) -> str:
    """Pure: the builder command with placeholders filled. Every value is checked first, so nothing a project sends can
    change what runs (no spaces, quotes or shell characters get through)."""
    checks = {"repo": re.compile(r"^https://github\.com/[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}\.git$"),
              "ref": SHA_RE, "refname": REFNAME_RE, "target": TARGET_RE, "mode": re.compile(r"^(check|upload)$")}
    for k, rx in checks.items():
        if not rx.match(values.get(k, "")):
            raise BuildError(f"{k}: not allowed ({values.get(k, '')[:60]!r})")
    return re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)] if m.group(1) in values else m.group(0), template)


def start_script(kind: str, job: int, command: str) -> str:
    """Pure: what runs on the builder to start a job detached. The token comes on stdin and goes to a file only the
    builder user can read; the job's own script removes it when it ends."""
    if kind == "apple":
        inner = (f'export SHIPOPS_GIT_TOKEN_FILE="$HOME/.shipops-jobs/{job}.token" SHIPOPS_JOB={job}\n'
                 f"( {command}\n)\nrc=$?\nrm -f \"$SHIPOPS_GIT_TOKEN_FILE\"\necho \"exit=$rc\"\n")
        b64 = base64.b64encode(inner.encode()).decode()
        return (f'set -e; d="$HOME/.shipops-jobs"; mkdir -p "$d"; chmod 700 "$d"; umask 077; cat > "$d/{job}.token"; '
                f'printf %s {b64} | base64 -d > "$d/{job}.sh"; '
                f'nohup sh "$d/{job}.sh" > "$d/{job}.log" 2>&1 < /dev/null & echo STARTED')
    if kind == "windows":
        inner = (f"$d = Join-Path $env:USERPROFILE '.shipops-jobs'; $log = \"$d\\{job}.log\"\n"
                 f"$env:SHIPOPS_GIT_TOKEN_FILE = \"$d\\{job}.token\"; $env:SHIPOPS_JOB = '{job}'\n"
                 f"& powershell -NoProfile -ExecutionPolicy Bypass -File \"$d\\{job}.cmd.ps1\" *>&1 | "
                 f"Out-File -FilePath $log -Append -Encoding utf8\n"
                 f"$rc = $LASTEXITCODE\n"
                 f"Remove-Item -Force $env:SHIPOPS_GIT_TOKEN_FILE -ErrorAction SilentlyContinue\n"
                 f"Add-Content -Path $log -Value \"exit=$rc\" -Encoding utf8\n")
        cmd64 = base64.b64encode(command.encode("utf-8")).decode()
        b64 = base64.b64encode(inner.encode("utf-8")).decode()
        outer = (f"$d = Join-Path $env:USERPROFILE '.shipops-jobs'; New-Item -ItemType Directory -Force $d | Out-Null\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.token\", [Console]::In.ReadToEnd())\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.ps1\", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')))\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.cmd.ps1\", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{cmd64}')))\n"
                 f"$cl = 'powershell -NoProfile -ExecutionPolicy Bypass -File \"' + \"$d\\{job}.ps1\" + '\"'\n"
                 f"$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{{CommandLine = $cl}}\n"
                 f"if ($r.ReturnValue -eq 0) {{ 'STARTED' }} else {{ \"start failed: $($r.ReturnValue)\" }}\n")
        return powershell(outer)
    raise BuildError(f"kind: one of {', '.join(KINDS)}")


def poll_script(kind: str, job: int) -> str:
    """Pure: result lines, a separator, then the last 40 log lines."""
    if kind == "apple":
        f = f'"$HOME/.shipops-jobs/{job}.log"'
        return f"grep 'shipops-result:' {f} 2>/dev/null; echo ---; tail -n 40 {f} 2>/dev/null"
    return powershell(f"$log = Join-Path $env:USERPROFILE '.shipops-jobs\\{job}.log'\n"
                      f"if (Test-Path $log) {{ (Select-String -Path $log -Pattern 'shipops-result:').Line; '---'; "
                      f"Get-Content -Tail 40 $log }} else {{ '---' }}\n")


def powershell(script: str) -> str:
    """Pure: one command line that runs a PowerShell script whatever the account's default SSH shell is."""
    return "powershell -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()


def parse_poll(out: str) -> dict[str, Any]:
    """Pure: {finished, exit, result, tail} from the poll output."""
    results, _, tail = (out or "").partition("---")
    lines = [ln.rstrip("\r") for ln in tail.strip("\n").splitlines()]
    code = next((int(m.group(1)) for ln in reversed(lines[-3:]) if (m := EXIT_RE.match(ln.strip()))), None)
    res = {}
    for ln in results.splitlines():
        if m := RESULT_RE.search(ln):
            res[m.group(1)] = m.group(2).strip()
    return {"finished": code is not None, "exit": code, "result": res, "tail": "\n".join(lines[-40:])}


def queue_text(jobs: list[dict], project: str | None = None) -> str:
    if not jobs:
        return f"No builds{' for ' + project if project else ''}.\n"
    out = []
    for j in jobs:
        res = j.get("result") or {}
        extra = ", ".join(f"{k}={v}" for k, v in res.items()) if isinstance(res, dict) else ""
        out.append(f"#{j['id']} [{j['state']}] {j['target']} on {j['builder']} ({j['mode']}) at {j['refname']} "
                   f"{j['sha'][:10]}" + (f": {extra}" if extra else ""))
    return "\n".join(out) + "\n"


def finished_text(job: dict, poll: dict) -> str:
    ok = poll["exit"] == 0
    t = f"build #{job['id']} ({job['target']} {job['mode']} at {job['refname']}) {'passed' if ok else 'failed, exit ' + str(poll['exit'])}"
    if poll["result"]:
        t += ": " + ", ".join(f"{k}={v}" for k, v in poll["result"].items())
    if not ok and poll["tail"]:
        t += "\n  last lines:\n    " + "\n    ".join(poll["tail"].splitlines()[-20:])
    return t


# --- side effects --------------------------------------------------------------------------------------------------

def ssh_run(name: str, b: dict, command: str, stdin: str = "", timeout: int = 60) -> str:
    from . import keys
    key, _ = keys.ensure_key("builders")
    kh = keys.key_dir() / "known_hosts.d" / f"builder-{name}"
    kh.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ssh", "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes",
                        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={kh}",
                        f"{b['user']}@{b['host']}", command], input=stdin, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise BuildError(f"ssh {name}: exit {r.returncode}: {r.stderr.strip()[:200]}")
    return r.stdout


def queue(settings, reg, project: str, target: str, refname: str, mode: str, project_yaml: str | None,
          resolve_sha: Callable[[str], str]) -> dict[str, Any]:
    """Gate `build`: check the target, resolve the ref and queue a job (the same job already waiting is reused)."""
    if mode not in MODES:
        raise BuildError("mode: check or upload")
    if not REFNAME_RE.match(refname or ""):
        raise BuildError("ref: a tag, branch or commit")
    tg = targets(project_yaml).get(target)
    if not tg:
        known = ", ".join(sorted(targets(project_yaml))) or "none"
        raise BuildError(f"no build target '{target}' in project.yaml builds: (targets on main: {known})")
    bs = builders(settings)
    b = bs.get(tg["builder"])
    if not b:
        raise BuildError(f"builder '{tg['builder']}' is not set up in Settings > Builders (set up: {', '.join(sorted(bs)) or 'none'})")
    sha = resolve_sha(refname)
    if not SHA_RE.match(sha or ""):
        raise BuildError(f"could not find {refname} in the repo")
    jid = reg.job_add(project, target, tg["builder"], refname, sha, mode)
    ahead = [j for j in reg.jobs(builder=tg["builder"], states=("queued", "running")) if j["id"] < jid]
    reg.audit("gate", "build-queued", project, id=jid, target=target, builder=tg["builder"], sha=sha[:12], mode=mode)
    where = "next" if not ahead else f"{len(ahead)} ahead of it"
    return {"id": jid, "ahead": len(ahead),
            "text": f"build #{jid} queued on {tg['builder']} ({where}). You will be told here when it ends; "
                    f"`shipops builds` shows where it is."}


def tick(settings, reg, token_for: Callable[[str], str], notify: Callable[[str, str], Any], live: bool,
         ssh: Callable = ssh_run, now: float | None = None, out: Callable = print) -> None:
    """Each builder: check the running job; when none runs, start the oldest queued one."""
    now = now if now is not None else time.time()
    for name, b in builders(settings).items():
        running = reg.jobs(builder=name, states=("running",))
        for j in running:
            try:
                poll = parse_poll(ssh(name, b, poll_script(b["kind"], j["id"])))
            except Exception as exc:  # noqa: BLE001 - the builder may be rebooting: check again next tick
                poll = {"finished": False, "error": str(exc)[:200]}
            limit = int(b.get("timeout_minutes") or TIMEOUT_MINUTES) * 60
            if not poll["finished"] and now - float(j["started"] or now) > limit:
                poll = {"finished": True, "exit": -1, "result": {}, "tail": poll.get("tail") or poll.get("error") or "",
                        "timed_out": True}
            if not poll["finished"]:
                continue
            state = "done" if poll["exit"] == 0 else "failed"
            reg.job_set(j["id"], state=state, result=poll["result"], log=poll["tail"], finished=now)
            reg.audit("shipops", f"build-{state}", j["project"], id=j["id"], exit=poll["exit"])
            text = finished_text(j, poll) + (f" (timed out after {limit // 60} min)" if poll.get("timed_out") else "")
            out(f"builds    #{j['id']} {j['project']} {state}")
            if live:
                notify(j["project"], text)
        if not live or reg.jobs(builder=name, states=("running",)):
            continue
        nxt = reg.jobs(builder=name, states=("queued",), oldest_first=True, limit=1)
        if not nxt:
            continue
        j = nxt[0]
        p = reg.get(j["project"]) or {}
        repo = p.get("repo") or ""
        try:
            cmd = render_command(b["command"], {"repo": f"https://github.com/{repo}.git", "ref": j["sha"],
                                                "refname": j["refname"], "target": j["target"], "mode": j["mode"]})
            said = ssh(name, b, start_script(b["kind"], j["id"], cmd), stdin=token_for(repo))
            if "STARTED" not in said:
                raise BuildError(said.strip()[:200] or "the builder did not start the job")
            reg.job_set(j["id"], state="running", started=now)
            out(f"builds    #{j['id']} {j['project']} started on {name}")
        except Exception as exc:  # noqa: BLE001 - one bad job must not block the builder
            reg.job_set(j["id"], state="failed", log=str(exc)[:500], finished=now)
            reg.audit("shipops", "build-failed", j["project"], id=j["id"], reason=str(exc)[:200])
            notify(j["project"], f"build #{j['id']} ({j['target']}) could not start on {name}: {str(exc)[:300]}")
