"""OpenCode projects as Paseo workspaces on one shared "OpenCode host" (instead of a VM per project).

Everything here is done by the script, deterministically, over SSH (never left to the agent or Paseo defaults):
  folder   exactly <root>/<name> (default ~/shipops/<name>), a git repo with origin = the project repo, branch main
  git      per-repo credential helper that asks the ShipOps gate for a short-lived token with this project's gate
           key (the helper takes the project from the repo folder name, so a project can only get its own token)
  model    per-project LiteLLM key in ~/.config/shipops/projects/<name>/llm.key (0600) and an OpenCode config next
           to it that reads the key with {file:...}; the key is never on a command line, in a repo or in a log
  paseo    project + workspace registered on that exact path with --isolation local (no managed worktrees
           elsewhere), agent started with --title <name> and the label shipops=<name>
Existing OpenCode/Paseo projects on the host are never touched: ShipOps only looks at paths under <root>.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
PROVIDER_ID = "shipops"      # provider name inside each project's OpenCode config
HELPER_PATH = "~/.local/bin/shipops-git-credential-host"

HOST_GIT_CREDENTIAL = r"""#!/bin/sh
# shipops (OpenCode host): short-lived GitHub token for the project this repo belongs to.
# The project is the repo folder name under ~/shipops; its gate key only ever yields that project's token.
[ "$1" = get ] || exit 0
top=$(git rev-parse --show-toplevel 2>/dev/null) || exit 1
case "$top" in "$HOME/shipops/"*) ;; *) exit 1 ;; esac
name=$(basename "$top")
printf '%s' "$name" | grep -Eq '^[a-z][a-z0-9-]{1,30}[a-z0-9]$' || exit 1
cache="$HOME/.cache/shipops/git-token-$name.json"
now=$(date +%s)
if [ -f "$cache" ] && [ $(( $(jq -r .exp "$cache") - now )) -gt 300 ]; then
  tok=$(jq -r .token "$cache")
else
  out=$(ssh -o BatchMode=yes "shipops-gate-$name" git-token) || exit 1
  tok=$(printf '%s' "$out" | jq -r .token)
  exp=$(date -d "$(printf '%s' "$out" | jq -r .expires_at)" +%s)
  mkdir -p "$(dirname "$cache")"; umask 077
  printf '{"token":"%s","exp":%s}' "$tok" "$exp" > "$cache"
fi
printf 'username=x-access-token\npassword=%s\n' "$tok"
"""


class HostError(RuntimeError):
    pass


def check_name(name: str) -> str:
    if not NAME_RE.fullmatch(name):
        raise ValueError("bad project name")
    return name


def opencode_config(name: str, base_url: str, models: list[str], default: str, auto: bool = True) -> str:
    """Pure: the project's OpenCode config. The key is read from a file next to it, never inlined."""
    if default not in models:
        raise ValueError("default model must be on the allow-list")
    keyfile = f"~/.config/shipops/projects/{check_name(name)}/llm.key"
    return json.dumps({
        "$schema": "https://opencode.ai/config.json",
        "provider": {PROVIDER_ID: {"npm": "@ai-sdk/openai-compatible", "name": f"ShipOps ({name})",
                                   "options": {"baseURL": base_url, "apiKey": "{file:" + keyfile + "}"},
                                   "models": {m: {"name": m} for m in models}}},
        "model": f"{PROVIDER_ID}/{default}",
        "share": "disabled", "autoupdate": False,
        # auto mode (Settings agent.auto_mode): no approval prompts; otherwise OpenCode asks before edits and commands
        "permission": {"edit": "allow", "bash": "allow", "webfetch": "allow"} if auto else
                      {"edit": "ask", "bash": "ask", "webfetch": "ask"},
    }, indent=2) + "\n"


def gate_ssh_block(name: str, gate_host: str, gate_user: str, gate_port: int | str | None = None) -> str:
    from .gate import ssh_block
    return ssh_block(f"shipops-gate-{check_name(name)}", gate_host, gate_user, f"~/.ssh/shipops-gate/{name}", gate_port)


def _items(obj: Any) -> list[dict]:
    """Paseo JSON lists come as a list or wrapped in an object; accept both."""
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for v in obj.values():
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


def _path(item: dict) -> str | None:
    for k in ("path", "directory", "cwd", "root", "rootPath", "sourcePath"):
        if isinstance(item.get(k), str):
            return item[k].rstrip("/")
    return None


def _id(item: dict) -> str | None:
    for k in ("id", "projectId", "workspaceId", "agentId"):
        if item.get(k):
            return str(item[k])
    return None


@dataclass
class Facts:
    """What the host reports about one project (gathered in one SSH call)."""
    path: str
    exists: bool
    is_git: bool
    origin: str | None
    branch: str | None
    unpushed: int | None
    dirty: int | None
    projects: list[dict]
    workspaces: list[dict]


def drift(f: Facts, name: str, repo: str | None) -> list[str]:
    """Pure: what is wrong with a project's setup on the host. Empty list = healthy. Unit-tested."""
    out = []
    if not f.exists:
        return [f"folder {f.path} is missing"]
    if not f.is_git:
        return [f"{f.path} is not a git repo"]
    if repo and (f.origin or "").removesuffix(".git").split("github.com/")[-1] != repo:
        out.append(f"origin is {f.origin or 'unset'}, expected github.com/{repo}")
    if f.branch and f.branch != "main" and not f.branch.startswith(f"shipops/{name}/"):
        out.append(f"on branch {f.branch} (expected main or shipops/{name}/<topic>)")
    if f.unpushed:
        out.append(f"{f.unpushed} commit(s) not pushed")
    mine = [p for p in f.projects if _path(p) == f.path]
    if not mine:
        out.append("not registered as a Paseo project")
    ws = [w for w in f.workspaces if (w.get("title") == name or w.get("name") == name)]
    if not ws:
        out.append("no Paseo workspace titled " + name)
    for w in ws:
        if _path(w) and _path(w) != f.path:
            out.append(f"workspace {_id(w)} points at {_path(w)}, not {f.path}")
    return out


class Host:
    def __init__(self, target: str, root: str = "~/shipops",
                 runner: Callable[[list[str], str | None, int], tuple[int, str, str]] | None = None,
                 run_as: str | None = None):
        self.target = target
        self.root = root.rstrip("/")
        self._run = runner or _ssh_runner
        if run_as and not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", run_as):
            raise HostError(f"run_as {run_as!r} is not a user name")
        self.run_as = run_as      # the account that owns Paseo on the host (e.g. the operator's own account, paseo.service)

    def remote_command(self, command: str) -> str:
        """Pure: what runs on the host. With run_as, the SSH login switches to that account (sudo -n: never a
        password prompt) so Paseo, project folders and keys all belong to the daemon's owner. Unit-tested."""
        if self.run_as:
            return f"sudo -n -u {self.run_as} -H bash -lc {shlex.quote(command)}"
        return "bash -lc " + shlex.quote(command)

    def sh(self, command: str, stdin: str | None = None, timeout: int = 120, check: bool = True) -> str:
        rc, out, err = self._run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", self.target,
                                  self.remote_command(command)], stdin, timeout)
        if check and rc != 0:
            raise HostError(f"{self.target}: exit {rc}: {err.strip()[:300]}")
        return out

    def put(self, path: str, content: str, mode: str = "600") -> None:
        """Write a file from stdin (contents never appear on a command line)."""
        d = path.rsplit("/", 1)[0]
        self.sh(f"umask 077; mkdir -p {d} && cat > {path} && chmod {mode} {path}", stdin=content)

    def paseo(self, args: str) -> Any:
        raw = self.sh(f"paseo {args} --json", check=False)
        try:
            data = json.loads(raw or "null")
        except json.JSONDecodeError:
            raise HostError(f"paseo {args.split()[0]}: not JSON: {raw[:200]}") from None
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            raise HostError(f"paseo: {data['error'].get('code')}: {data['error'].get('message', '')[:200]}")
        return data

    def dir(self, name: str) -> str:
        return f"{self.root}/{check_name(name)}"

    # --- health -------------------------------------------------------------------------------------------
    def status(self) -> dict:
        self.sh("true", timeout=20)          # unreachable -> HostError (not a silent "unknown")
        try:
            st = json.loads(self.sh("paseo status --json", check=False) or "{}")
        except json.JSONDecodeError:
            st = {}
        daemon = st.get("localDaemon") or "unknown"
        owner = None
        if daemon != "running":
            # the host may run Paseo as a system service under another account (e.g. paseo.service as the operator's account,
            # 14 Nov); then this login's own daemon is "stopped" but the host is not down - and ShipOps can't drive it
            owner = self.sh("systemctl show -p User --value paseo.service 2>/dev/null; "
                            "systemctl is-active paseo.service 2>/dev/null", check=False).split()
            owner = owner[0] if len(owner) == 2 and owner[1] == "active" else None
            if owner:
                daemon = f"runs as {owner} (paseo.service), not as this login"
        return {"daemon": daemon, "listen": st.get("listen"), "service_user": owner,
                "opencode": self.sh("opencode --version 2>/dev/null | head -1", check=False).strip() or None}

    # --- setup steps (each safe to re-run) -------------------------------------------------------------------
    def install_helper(self) -> None:
        self.put(HELPER_PATH, HOST_GIT_CREDENTIAL, mode="755")
        self.sh("mkdir -p ~/.ssh/config.d ~/.ssh/shipops-gate && chmod 700 ~/.ssh/shipops-gate && "
                "touch ~/.ssh/config && (grep -q '^Include config.d/\\*' ~/.ssh/config || "
                "sed -i '1i Include config.d/*' ~/.ssh/config)")

    def install_gate_key(self, name: str, private_key: str, gate_host: str, gate_user: str,
                         gate_port: int | str | None = None) -> None:
        self.put(f"~/.ssh/shipops-gate/{check_name(name)}", private_key.rstrip("\n") + "\n")
        self.put(f"~/.ssh/config.d/shipops-gate-{name}", gate_ssh_block(name, gate_host, gate_user, gate_port))

    def prepare_repo(self, name: str, repo: str, author_name: str, author_email: str) -> str:
        if not REPO_RE.fullmatch(repo):
            raise ValueError("repo must be owner/name")
        d, url = self.dir(name), f"https://github.com/{repo}.git"
        q = shlex.quote
        self.sh(" && ".join([
            f"mkdir -p {d}", f"cd {d}", "{ [ -d .git ] || git init -q -b main; }",
            f"git config user.name {q(author_name)}", f"git config user.email {q(author_email)}",
            "git config --replace-all credential.helper ''",
            f"git config --add credential.helper {HELPER_PATH}",
            f"{{ git remote get-url origin >/dev/null 2>&1 && git remote set-url origin {q(url)} || git remote add origin {q(url)}; }}",
            "git fetch -q origin",
            "{ git rev-parse -q --verify HEAD >/dev/null || ! git rev-parse -q --verify origin/main >/dev/null || git checkout -q -B main origin/main; }",
        ]))
        return d

    def write_llm(self, name: str, key: str, base_url: str, models: list[str], default: str, auto: bool = True) -> str:
        base = f"~/.config/shipops/projects/{check_name(name)}"
        self.put(f"{base}/llm.key", key.strip() + "\n")
        self.put(f"{base}/opencode.json", opencode_config(name, base_url, models, default, auto))
        return f"{base}/opencode.json"

    def update_llm_config(self, name: str, base_url: str, models: list[str], default: str, auto: bool = True) -> None:
        self.put(f"~/.config/shipops/projects/{check_name(name)}/opencode.json", opencode_config(name, base_url, models, default, auto))

    def register(self, name: str) -> tuple[str, str]:
        """Paseo project + workspace on exactly <root>/<name>; reuses existing ones. Returns (project_id, workspace_id)."""
        d = self.dir(name)
        abs_d = self.sh(f"cd {d} && pwd").strip()
        proj = next((p for p in _items(self.paseo("project ls")) if _path(p) == abs_d), None)
        if not proj:
            proj = self.paseo(f"project create {shlex.quote(abs_d)}")
            proj = proj if isinstance(proj, dict) and _id(proj) else next(iter(_items(proj)), {})
            self.sh(f"paseo project rename {shlex.quote(_id(proj) or '')} {shlex.quote(name)}")
        pid = _id(proj)
        if not pid:
            raise HostError("paseo did not return a project id")
        ws = next((w for w in _items(self.paseo("workspace ls")) if _path(w) == abs_d), None)
        if not ws:
            ws = self.paseo(f"workspace create --project {shlex.quote(pid)} --path {shlex.quote(abs_d)} "
                            f"--isolation local --title {shlex.quote(name)}")
            ws = ws if isinstance(ws, dict) and _id(ws) else next(iter(_items(ws)), {})
        wid = _id(ws)
        if not wid:
            raise HostError("paseo did not return a workspace id")
        return pid, wid

    def find_agent(self, name: str) -> dict | None:
        agents = _items(self.paseo(f"ls -g --label shipops={check_name(name)}"))
        return agents[0] if agents else None

    def start_agent(self, name: str, workspace_id: str, model: str, prompt: str) -> str:
        cfg = f"$HOME/.config/shipops/projects/{check_name(name)}/opencode.json"
        out = self.paseo(" ".join([
            "run -d", f"--title {shlex.quote(name)}", "--provider opencode", f"--model {shlex.quote(PROVIDER_ID + '/' + model)}",
            f"--workspace {shlex.quote(workspace_id)}", f"--cwd {self.dir(name)}", f"--env OPENCODE_CONFIG={cfg}",
            f"--label shipops={name}", shlex.quote(prompt)]))
        aid = _id(out) if isinstance(out, dict) else None
        if not aid:
            raise HostError("paseo run did not return an agent id")
        return aid

    def send(self, agent_id: str, prompt: str) -> None:
        self.sh(f"paseo send {shlex.quote(agent_id)} {shlex.quote(prompt)}")

    def archive(self, name: str) -> None:
        """Retire: stop + archive the agent and archive the workspace. The folder and repo stay."""
        abs_d = self.sh(f"cd {self.dir(name)} 2>/dev/null && pwd", check=False).strip()
        agent = self.find_agent(name)
        if agent and _id(agent):
            self.sh(f"paseo stop {shlex.quote(_id(agent))}; paseo archive {shlex.quote(_id(agent))}", check=False)
        for w in _items(self.paseo("workspace ls")):
            if abs_d and _path(w) == abs_d and _id(w):
                self.sh(f"paseo workspace archive {shlex.quote(_id(w))}", check=False)
        self.sh(f"rm -f ~/.config/shipops/projects/{name}/llm.key ~/.ssh/shipops-gate/{name} ~/.ssh/config.d/shipops-gate-{name}",
                check=False)

    def facts(self, name: str) -> Facts:
        d = self.dir(name)
        raw = self.sh(f"""d={d}; p=$(cd "$d" 2>/dev/null && pwd)
if [ -z "$p" ]; then echo '{{"exists":false}}'; exit 0; fi
cd "$p"; g=false; git rev-parse --git-dir >/dev/null 2>&1 && g=true
o=$(git remote get-url origin 2>/dev/null); b=$(git branch --show-current 2>/dev/null)
u=$(git rev-list --count @{{u}}..HEAD 2>/dev/null || git rev-list --count HEAD --not --remotes 2>/dev/null || echo 0)
c=$(git status --porcelain 2>/dev/null | wc -l)
jq -n --arg p "$p" --argjson g $g --arg o "$o" --arg b "$b" --argjson u "${{u:-0}}" --argjson c "${{c:-0}}" \
  '{{exists:true, path:$p, is_git:$g, origin:$o, branch:$b, unpushed:$u, dirty:$c}}'""")
        f = json.loads(raw)
        if not f.get("exists"):
            return Facts(d, False, False, None, None, None, None, [], [])
        return Facts(f["path"], True, f["is_git"], f["origin"] or None, f["branch"] or None, f["unpushed"], f["dirty"],
                     _items(self.paseo("project ls")), _items(self.paseo("workspace ls")))


def _ssh_runner(cmd: list[str], stdin: str | None, timeout: int) -> tuple[int, str, str]:
    r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr
