"""Builders and the build queue: a project agent queues a build on a shared builder (a Mac, a Windows machine) instead of
filing a request. Plan: docs/plans/builders.md.

  settings  builders: {<name>: {kind: apple|windows, host, user, command, timeout_minutes}}
  project   project.yaml builds: [{name, builder}]
  VM        shipops build <target> --ref <ref> [--check|--upload]  ->  gate `build <target> <ref> <mode>`
            shipops builds                                         ->  gate `builds`
            shipops run <builder> [--ref <ref>] -- <cmd>           ->  gate `run <builder> <ref>` (stdin = the command):
                                                                   one command in a fresh checkout, as a job (mode run)
  tick      each builder runs one job at a time, oldest first; the result goes to the project's inbox (wakes the agent)

On the builder, ShipOps starts the configured command detached (apple: nohup sh; windows: a one-off scheduled task in
the builder user's desktop session, since OpenSSH kills a session's processes when it closes and WMI refuses a
non-admin who logged in over SSH) with {repo} {ref} {refname} {target} {mode} filled in, and a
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

KINDS = ("apple", "windows", "test")  # test: a revertable VM for clean-install tests (testmachine.py)
MODES = ("check", "upload")
STATES = ("queued", "running", "done", "failed", "cancelled")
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
        if b.get("kind") == "test":
            from . import testmachine
            problems += testmachine.check(str(name), b)
            continue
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


RUNNER_DEFAULTS = {   # the builder's GitHub Actions runner, as ShipOps' builder account sees it (override per builder: runner:)
    "apple": {"dir": "~/actions-runner",
              "status": "cd {dir} && ./svc.sh status",
              "restart": "cd {dir} && ./svc.sh stop; ./svc.sh start && ./svc.sh status",
              "logs": "cd {dir} && tail -n 60 \"$(ls -t _diag/Runner_*.log | head -1)\""},
    "windows": {"dir": "C:\\actions-runner",
                "status": "powershell -NoProfile -Command \"Get-Service actions.runner.* | Format-Table -AutoSize Name,Status\"",
                "restart": "powershell -NoProfile -Command \"Get-Service actions.runner.* | Restart-Service -PassThru | Format-Table -AutoSize Name,Status\"",
                "logs": "powershell -NoProfile -Command \"Get-ChildItem {dir}\\_diag\\Runner_*.log | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content -Tail 60\""},
}
RUNNER_ACTIONS = ("status", "logs", "restart")


def busy_check(kind: str, path: str) -> str:
    """Pure: prints BUSY when the runner's busy file exists on the builder."""
    if kind == "windows":
        return powershell(f"if (Test-Path '{path}') {{ 'BUSY' }} else {{ 'FREE' }}")
    return f"if [ -e '{path}' ]; then echo BUSY; else echo FREE; fi"


def lock_command(kind: str, path: str, on: bool) -> str:
    """Pure: create (on) or remove ShipOps' own lock file on the builder, so the runner orchestrator holds off."""
    if kind == "windows":
        return powershell(f"New-Item -ItemType File -Force '{path}' | Out-Null" if on else
                          f"Remove-Item -Force '{path}' -ErrorAction SilentlyContinue")
    return f"touch '{path}'" if on else f"rm -f '{path}'"


def runner_command(b: dict, action: str) -> str:
    """Pure: the one-line command for the builder's Actions runner (builders.<name>.runner overrides the defaults)."""
    if action not in RUNNER_ACTIONS:
        raise BuildError(f"runner action: {', '.join(RUNNER_ACTIONS)}")
    conf = {**RUNNER_DEFAULTS.get(b.get("kind"), {}), **(b.get("runner") if isinstance(b.get("runner"), dict) else {})}
    cmd = str(conf.get(action) or "")
    if not cmd or "\n" in cmd:
        raise BuildError(f"no runner {action} command for this builder (builders.<name>.runner.{action})")
    return cmd.replace("{dir}", str(conf.get("dir") or ""))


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
            out[str(t["name"])] = {"name": str(t["name"]), "builder": str(t["builder"]),
                                   **({"script": str(t["script"])} if t.get("script") else {})}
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


RUN_MAX = 2000


def run_script(kind: str, repo: str, sha: str, command: str) -> str:
    """Pure: `shipops run`: check out the commit in the job's own folder (token from SHIPOPS_GIT_TOKEN_FILE, never on
    the command line or in the log) and run the project's command there. The project's own builder command is not
    involved: only builders the project names in project.yaml builds: are allowed (queue_run)."""
    if not SHA_RE.match(sha) or not re.match(r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}$", repo):
        raise BuildError("run: bad repo or commit")
    if kind == "apple":
        cmd64 = base64.b64encode(command.encode()).decode()
        return ('set -e; w="$HOME/.shipops-jobs/$SHIPOPS_JOB.src"; rm -rf "$w"; mkdir -p "$w"; cd "$w"; git init -q; '
                f'git -c credential.helper= -c "http.extraHeader=Authorization: Basic $(printf \'x-access-token:%s\' '
                f'"$(cat "$SHIPOPS_GIT_TOKEN_FILE")" | base64 | tr -d \'\\n\')" fetch -q --depth 1 https://github.com/{repo}.git {sha}; '
                f'git checkout -q FETCH_HEAD; echo "shipops: running in {repo} at {sha[:12]}"; set +e; '
                f'printf %s {cmd64} | base64 -d > "$w/.shipops-run.sh"; sh "$w/.shipops-run.sh"; rc=$?; cd; rm -rf "$w"; exit $rc')
    if kind == "windows":
        return ("$ErrorActionPreference = 'Stop'\n"
                "$w = Join-Path $env:USERPROFILE \".shipops-jobs\\$env:SHIPOPS_JOB.src\"\n"
                "if (Test-Path $w) { Remove-Item -Recurse -Force $w }; New-Item -ItemType Directory -Force $w | Out-Null; Set-Location $w\n"
                "$tok = (Get-Content -Raw $env:SHIPOPS_GIT_TOKEN_FILE).Trim()\n"
                "$auth = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes(\"x-access-token:$tok\"))\n"
                "git init -q; if ($LASTEXITCODE) { exit $LASTEXITCODE }\n"
                f"git -c credential.helper= -c \"http.extraHeader=Authorization: Basic $auth\" fetch -q --depth 1 https://github.com/{repo}.git {sha}; if ($LASTEXITCODE) {{ exit $LASTEXITCODE }}\n"
                "git checkout -q FETCH_HEAD; if ($LASTEXITCODE) { exit $LASTEXITCODE }\n"
                f"'shipops: running in {repo} at {sha[:12]}'\n"
                "$ErrorActionPreference = 'Continue'; $global:LASTEXITCODE = 0\n"
                f"{command}\n"
                "$rc = if ($?) { $LASTEXITCODE } else { if ($LASTEXITCODE) { $LASTEXITCODE } else { 1 } }\n"
                "Set-Location $env:USERPROFILE; Remove-Item -Recurse -Force $w -ErrorAction SilentlyContinue; exit $rc\n")
    raise BuildError(f"run: not on a {kind} builder")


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
                 f"New-Item -ItemType File -Force \"$d\\{job}.started\" | Out-Null\n"
                 f"schtasks /delete /tn shipops-job-{job} /f 2>&1 | Out-Null\n"
                 f"$env:SHIPOPS_GIT_TOKEN_FILE = \"$d\\{job}.token\"; $env:SHIPOPS_JOB = '{job}'\n"
                 # the script runs as its own process; ShipOps waits for IT (not for every handle its children keep open),
                 # then ends whatever it left running, so leftover processes never hold the job open until the time limit
                 f"$p = Start-Process -FilePath powershell -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',\"$d\\{job}.cmd.ps1\") "
                 f"-RedirectStandardOutput \"$d\\{job}.out\" -RedirectStandardError \"$d\\{job}.err\" -NoNewWindow -PassThru; $null = $p.Handle\n"
                 f"$tail = 0; while (-not $p.HasExited) {{ Start-Sleep -Seconds 5; if (Test-Path \"$d\\{job}.out\") {{ "
                 f"$all = @(Get-Content \"$d\\{job}.out\" -ErrorAction SilentlyContinue); if ($all.Count -gt $tail) {{ "
                 f"$all[$tail..($all.Count-1)] | Out-File -FilePath $log -Append -Encoding utf8; $tail = $all.Count }} }} }}\n"
                 f"$p.WaitForExit(); $rc = $p.ExitCode\n"
                 f"$all = @(Get-Content \"$d\\{job}.out\" -ErrorAction SilentlyContinue); if ($all.Count -gt $tail) {{ $all[$tail..($all.Count-1)] | Out-File -FilePath $log -Append -Encoding utf8 }}\n"
                 f"Get-Content \"$d\\{job}.err\" -ErrorAction SilentlyContinue | Out-File -FilePath $log -Append -Encoding utf8\n"
                 f"function Kids($id) {{ Get-CimInstance Win32_Process -Filter \"ParentProcessId=$id\" | ForEach-Object {{ Kids $_.ProcessId; $_ }} }}\n"
                 f"$left = @(Kids $p.Id); if ($left) {{ Add-Content -Path $log -Value (\"shipops: ended leftover processes: \" + "
                 f"(($left | ForEach-Object {{ $_.Name }}) -join ', ')) -Encoding utf8; $left | ForEach-Object {{ "
                 f"Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }} }}\n"
                 f"Remove-Item -Force $env:SHIPOPS_GIT_TOKEN_FILE -ErrorAction SilentlyContinue\n"
                 f"Add-Content -Path $log -Value \"exit=$rc\" -Encoding utf8\n")
        cmd64 = base64.b64encode(command.encode("utf-8")).decode()
        b64 = base64.b64encode(inner.encode("utf-8")).decode()
        outer = (f"$d = Join-Path $env:USERPROFILE '.shipops-jobs'; New-Item -ItemType Directory -Force $d | Out-Null\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.token\", [Console]::In.ReadToEnd())\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.ps1\", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')))\n"
                 f"[IO.File]::WriteAllText(\"$d\\{job}.cmd.ps1\", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{cmd64}')))\n"
                 # A one-off task in the user's desktop session (/it): it outlives this SSH session, needs no admin
                 # and no WMI, and the job gets the desktop (app windows, WebView2). The job deletes the task at once.
                 f"$tr = 'powershell -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File \\\"' + \"$d\\{job}.ps1\" + '\\\"'\n"
                 f"$null = schtasks /create /tn shipops-job-{job} /tr $tr /sc once /st 23:59 /it /f 2>&1\n"
                 f"if ($LASTEXITCODE -ne 0) {{ 'start failed: could not create the task'; exit }}\n"
                 f"$null = schtasks /run /tn shipops-job-{job} 2>&1\n"
                 f"for ($i = 0; $i -lt 30 -and -not (Test-Path \"$d\\{job}.started\"); $i++) {{ Start-Sleep -Milliseconds 500 }}\n"
                 f"if (Test-Path \"$d\\{job}.started\") {{ 'STARTED' }} else {{\n"
                 f"  schtasks /delete /tn shipops-job-{job} /f 2>&1 | Out-Null; Remove-Item -Force \"$d\\{job}.token\" -ErrorAction SilentlyContinue\n"
                 f"  'start failed: the builder user is not logged in at the console (Windows jobs run in that desktop session)' }}\n")
        return powershell(outer)
    raise BuildError(f"kind: one of {', '.join(KINDS)}")


def poll_script(kind: str, job: int) -> str:
    """Pure: result lines, a separator, then the last 40 log lines."""
    if kind == "apple":
        f = f'"$HOME/.shipops-jobs/{job}.log"'
        # one read of the log: grep and tail on the same snapshot (two reads raced a job that was just ending)
        return (f"c=$(cat {f} 2>/dev/null); printf '%s\\n' \"$c\" | grep 'shipops-result:'; echo ---; "
                f"printf '%s\\n' \"$c\" | tail -n 40")
    return powershell(f"$log = Join-Path $env:USERPROFILE '.shipops-jobs\\{job}.log'\n"
                      f"if (Test-Path $log) {{ $c = @(Get-Content $log); ($c | Select-String -Pattern 'shipops-result:').Line; "
                      f"'---'; $c | Select-Object -Last 40 }} else {{ '---' }}\n")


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


LOG_CHUNK = 1_000_000          # bytes fetched per tick
LOG_MAX = 50_000_000           # a build log kept by ShipOps is cut at this size


def log_dir():
    import os
    from pathlib import Path
    d = Path(os.environ.get("SHIPOPS_BUILD_LOGS") or Path.home() / ".local/share/shipops/build-logs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_path(job: int):
    return log_dir() / f"{int(job)}.log"


def fetch_script(kind: str, job: int, offset: int, limit: int = LOG_CHUNK) -> str:
    """Pure: the job's log from byte `offset` on (at most `limit` bytes), so ShipOps keeps the whole log while the
    build runs; it survives a time-limit kill or a builder that goes away."""
    if kind == "apple":
        return f'tail -c +{int(offset) + 1} "$HOME/.shipops-jobs/{int(job)}.log" 2>/dev/null | head -c {int(limit)}'
    return powershell(
        f"$f = Join-Path $env:USERPROFILE '.shipops-jobs\\{int(job)}.log'\n"
        f"if (Test-Path $f) {{ $s = [IO.File]::Open($f, 'Open', 'Read', 'ReadWrite'); try {{\n"
        f"  if ($s.Length -gt {int(offset)}) {{ [void]$s.Seek({int(offset)}, 'Begin');"
        f" $b = New-Object byte[] ([Math]::Min({int(limit)}, $s.Length - {int(offset)})); $n = $s.Read($b, 0, $b.Length);"
        f" $o = [Console]::OpenStandardOutput(); $o.Write($b, 0, $n); $o.Flush() }} }} finally {{ $s.Close() }} }}\n")


def pull_log(ssh, name: str, b: dict, kind: str, job: int) -> int:
    """Append what is new in the builder's log to ShipOps' copy. Returns the bytes added (0 on any error)."""
    p = log_path(job)
    have = p.stat().st_size if p.exists() else 0
    if have >= LOG_MAX:
        return 0
    try:
        chunk = ssh(name, b, fetch_script(kind, job, have), timeout=60)
    except Exception:  # noqa: BLE001 - the builder may be busy or rebooting: next tick
        return 0
    if chunk:
        with open(p, "ab") as f:
            f.write(chunk.encode("utf-8", errors="replace") if isinstance(chunk, str) else chunk)
    return len(chunk or "")


def read_log(job: int, tail: int | None = None, max_bytes: int = 200_000) -> str:
    """ShipOps' copy of a build log (secrets redacted), the last `tail` lines or the last max_bytes."""
    from .observe import redact
    p = log_path(job)
    if not p.exists():
        return ""
    raw = p.read_bytes()[-max_bytes:].decode("utf-8", errors="replace")
    lines = raw.splitlines()
    return redact("\n".join(lines[-tail:] if tail else lines))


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


ERROR_RE = re.compile(r"\b(error|failed|failure|exception|traceback|fatal)\b", re.I)


def results_from_log(text: str) -> dict[str, str]:
    """Pure: every `shipops-result: key=value` line in a log (the last value of a key wins)."""
    res = {}
    for ln in (text or "").splitlines():
        if m := RESULT_RE.search(ln):
            res[m.group(1)] = m.group(2).strip()
    return res


def failure_excerpt(text: str, before: int = 25, limit: int = 60) -> list[str]:
    """Pure: the lines leading up to the last error-looking line (what failed), else the last lines."""
    lines = [ln for ln in (text or "").splitlines() if not ln.startswith("exit=")]
    idx = max((i for i, ln in enumerate(lines) if ERROR_RE.search(ln)), default=None)
    if idx is None:
        return lines[-limit:]
    return lines[max(0, idx - before): idx + 5][-limit:]


def finished_text(job: dict, poll: dict) -> str:
    ok = poll["exit"] == 0
    what = f"run `{(job.get('command') or '')[:80]}`" if job.get("mode") == "run" else f"{job['target']} {job['mode']}"
    t = f"build #{job['id']} ({what} at {job['refname']}) {'passed' if ok else 'failed, exit ' + str(poll['exit'])}"
    if poll["result"]:
        t += ": " + ", ".join(f"{k}={v}" for k, v in poll["result"].items())
    if not ok:
        full = read_log(job["id"]) if job.get("id") else ""
        lines = failure_excerpt(full or poll.get("tail") or "")
        if poll.get("held_open"):
            t += "\n  the script reported its result, but leftover processes held the job open until the time limit"
        if lines:
            t += "\n  what failed:\n    " + "\n    ".join(lines)
        t += f"\n  full log: shipops build-log {job['id']}"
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


def queue_run(settings, reg, project: str, builder: str, refname: str, command: str, project_yaml: str | None,
              resolve_sha: Callable[[str], str]) -> dict[str, Any]:
    """Gate `run`: one command in a fresh checkout on a builder this project builds on (named in builds:)."""
    command = (command or "").strip()
    if not command or len(command) > RUN_MAX or "\0" in command:
        raise BuildError(f"run: give a command of 1-{RUN_MAX} characters after --")
    if not REFNAME_RE.match(refname or ""):
        raise BuildError("ref: a tag, branch or commit")
    mine = sorted({t["builder"] for t in targets(project_yaml).values()})
    if builder not in mine:
        raise BuildError(f"run: {builder} is not a builder of this project (project.yaml builds: names {', '.join(mine) or 'none'})")
    b = builders(settings).get(builder)
    if not b:
        raise BuildError(f"builder '{builder}' is not set up in Settings > Builders")
    if b["kind"] not in ("apple", "windows"):
        raise BuildError(f"run: not on a {b['kind']} builder (test machines run only their script)")
    sha = resolve_sha(refname)
    if not SHA_RE.match(sha or ""):
        raise BuildError(f"could not find {refname} in the repo")
    jid = reg.job_add(project, "run", builder, refname, sha, "run", command)
    ahead = [j for j in reg.jobs(builder=builder, states=("queued", "running")) if j["id"] < jid]
    reg.audit("gate", "run-queued", project, id=jid, builder=builder, sha=sha[:12], command=command[:200])
    where = "next" if not ahead else f"{len(ahead)} ahead of it"
    return {"id": jid, "ahead": len(ahead),
            "text": f"run #{jid} queued on {builder} ({where}). You will be told here when it ends; "
                    f"`shipops build-log {jid} --follow` shows its output."}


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


def cancel(reg, project: str, jid: int) -> dict[str, Any]:
    """Take one of the project's waiting builds out of the queue. A running one ends by itself (or at its time limit)."""
    j = reg.job_get(jid)
    if not j or j["project"] != project:
        return {"ok": False, "error": f"no build #{jid} of {project}"}
    if not reg.job_cancel(jid):
        return {"ok": False, "error": f"build #{jid} is {reg.job_get(jid)['state']}: only a waiting build can be cancelled"}
    reg.audit("gate", "build-cancelled", project, id=jid, builder=j["builder"])
    return {"ok": True, "id": jid, "text": f"build #{jid} on {j['builder']} cancelled"}


def tick(settings, reg, token_for: Callable[[str], str], notify: Callable[[str, str], Any], live: bool,
         ssh: Callable = ssh_run, now: float | None = None, out: Callable = print,
         file_for: Callable[[str, str, str], str | None] | None = None, tm=None) -> None:
    """Each builder: check the running job; when none runs, start the oldest queued one. A test machine is reverted
    to its clean recovery point before and after each job (testmachine.py)."""
    from . import testmachine as _tm
    tm = tm or _tm
    now = now if now is not None else time.time()
    for name, b in builders(settings).items():
        test = b["kind"] == "test"
        kind = tm.script_kind(b) if test else b["kind"]
        running = reg.jobs(builder=name, states=("running",))
        for j in running:
            pull_log(ssh, name, b, kind, j["id"])
            try:
                poll = parse_poll(ssh(name, b, poll_script(kind, j["id"])))
            except Exception as exc:  # noqa: BLE001 - the builder may be rebooting: check again next tick
                poll = {"finished": False, "error": str(exc)[:200]}
            limit = int(b.get("timeout_minutes") or TIMEOUT_MINUTES) * 60
            if not poll["finished"] and now - float(j["started"] or now) > limit:
                poll = {"finished": True, "exit": -1, "result": {}, "tail": poll.get("tail") or poll.get("error") or "",
                        "timed_out": True}
            if not poll["finished"]:
                continue
            while pull_log(ssh, name, b, kind, j["id"]) >= LOG_CHUNK:   # the rest of the log before anything is reverted
                pass
            kept = read_log(j["id"], max_bytes=LOG_MAX)
            poll["result"] = {**results_from_log(kept), **(poll.get("result") or {})}   # timed-out builds keep their results
            if poll.get("timed_out") and poll["result"]:
                poll["held_open"] = True
            state = "done" if poll["exit"] == 0 else "failed"
            if test:
                try:
                    tm.revert(tm.client(settings, b), b)
                except Exception as exc:  # noqa: BLE001 - never another job on a dirty machine
                    tm.take_out(reg, name, f"revert after job #{j['id']} failed: {str(exc)[:150]}")
            reg.job_set(j["id"], state=state, result=poll["result"], log=poll["tail"], finished=now)
            if b.get("lock_file"):
                try:
                    ssh(name, b, lock_command(kind, b["lock_file"], False), timeout=20)
                except Exception:  # noqa: BLE001 - a stale lock only makes the runner wait; the next start rewrites it
                    pass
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
        if test and tm.out_of_service(reg, name):
            continue
        if b.get("busy_file"):                     # a GitHub runner job is using the machine: wait for it
            try:
                if "BUSY" in ssh(name, b, busy_check(kind, b["busy_file"]), timeout=20):
                    out(f"builds    {name}: a runner job is active; the next build waits")
                    continue
            except Exception:  # noqa: BLE001 - cannot tell: try the start as before
                pass
        if test and b.get("lock_users") and b.get("os") == "windows":
            try:
                busy = tm.owner_busy(ssh(name, b, "quser", timeout=20), list(b["lock_users"]))
            except Exception:  # noqa: BLE001 - quser exits non-zero when nobody is logged in
                busy = None
            if busy:
                out(f"builds    {name}: {busy} is logged in; the next job waits")
                continue
        j = nxt[0]
        p = reg.get(j["project"]) or {}
        repo = p.get("repo") or ""
        try:
            if test:
                path = tm.script_of(file_for(repo, j["sha"], "project.yaml") if file_for else None, j["target"])
                if not path:
                    raise BuildError(f"target {j['target']}: no script (builds: [{{name, builder, script: <path>.ps1}}])")
                cmd = file_for(repo, j["sha"], path) if file_for else None
                if not cmd:
                    raise BuildError(f"{path} not found at {j['sha'][:12]}")
                try:
                    tm.revert(tm.client(settings, b), b)
                except Exception as exc:  # noqa: BLE001
                    tm.take_out(reg, name, f"revert before job #{j['id']} failed: {str(exc)[:150]}")
                    raise BuildError(f"{name} could not be reverted to its clean state; it is out of service") from exc
                if not tm.wait_ssh(ssh, name, b):
                    raise BuildError(f"{name} did not answer over SSH after the revert")
            elif j["mode"] == "run":
                cmd = run_script(kind, repo, j["sha"], j.get("command") or "")
            else:
                cmd = render_command(b["command"], {"repo": f"https://github.com/{repo}.git", "ref": j["sha"],
                                                    "refname": j["refname"], "target": j["target"], "mode": j["mode"]})
            if b.get("lock_file"):
                ssh(name, b, lock_command(kind, b["lock_file"], True), timeout=20)
            said = ssh(name, b, start_script(kind, j["id"], cmd), stdin=token_for(repo))
            if "STARTED" not in said:
                raise BuildError(said.strip()[:200] or "the builder did not start the job")
            reg.job_set(j["id"], state="running", started=now)
            out(f"builds    #{j['id']} {j['project']} started on {name}")
        except Exception as exc:  # noqa: BLE001 - one bad job must not block the builder
            reg.job_set(j["id"], state="failed", log=str(exc)[:500], finished=now)
            reg.audit("shipops", "build-failed", j["project"], id=j["id"], reason=str(exc)[:200])
            notify(j["project"], f"build #{j['id']} ({j['target']}) could not start on {name}: {str(exc)[:300]}")
