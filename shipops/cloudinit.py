"""cloud-init user-data for a project VM. Pure functions, unit-tested (valid YAML, no secrets inside)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import authkeys

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]$")

AUTOTMUX = """
# shipops: every interactive SSH login lands in the project's one tmux session.
# Escape hatch: ssh -t <vm> SHIPOPS_NO_TMUX=1 bash
if [ -n "$SSH_TTY" ] && [ -z "$TMUX" ] && [ -z "$SHIPOPS_NO_TMUX" ] && command -v tmux >/dev/null; then
  exec tmux new-session -A -s {name}
fi
"""

NO_API_KEYS = """# shipops: these switch Claude Code to API billing or shadow the subscription login. Never set them here.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN
"""

HOTPLUG_RULES = """# shipops: bring hot-added memory and vCPUs online automatically
SUBSYSTEM=="memory", ACTION=="add", TEST=="state", ATTR{state}=="offline", ATTR{state}="online"
SUBSYSTEM=="cpu", ACTION=="add", TEST=="online", ATTR{online}=="0", ATTR{online}="1"
"""


GIT_CREDENTIAL = r"""#!/bin/sh
# shipops: short-lived GitHub token from the gate, cached until near expiry. git sends the repo path
# (credential.useHttpPath): this project's repo -> read/write token; a lab repo (GitOps, infra) -> read-only token.
[ "$1" = get ] || exit 0
path=$(sed -n 's/^path=//p')
repo=$(basename "${path%.git}" 2>/dev/null)
kind=project
case " $(cat /etc/shipops/lab-repos 2>/dev/null) " in *" $repo "*) [ -n "$repo" ] && kind=lab ;; esac
cache="$HOME/.cache/shipops/git-token-$kind.json"
now=$(date +%s)
if [ -f "$cache" ] && [ $(( $(jq -r .exp "$cache") - now )) -gt 300 ]; then
  tok=$(jq -r .token "$cache")
else
  if [ "$kind" = lab ]; then out=$(ssh -o BatchMode=yes shipops-gate git-token "$repo") || exit 1
  else out=$(ssh -o BatchMode=yes shipops-gate git-token) || exit 1; fi
  tok=$(printf '%s' "$out" | jq -r .token)
  exp=$(date -d "$(printf '%s' "$out" | jq -r .expires_at)" +%s)
  mkdir -p "$(dirname "$cache")"; umask 077
  printf '{"token":"%s","exp":%s}' "$tok" "$exp" > "$cache"
fi
printf 'username=x-access-token\npassword=%s\n' "$tok"
"""

VM_CLIENT = r"""#!/bin/sh
# shipops on the VM: everything goes through the gate on the ShipOps host (guards run there; no credentials here)
g() { ssh -o BatchMode=yes shipops-gate "$@"; }
txt() { out=$(g "$@"); rc=$?; printf '%s' "$out" | jq -r 'if .text then .text elif .ok then ([.url, .next] | map(select(. != null)) | join("\n")) else ("refused: " + ((.refused // [.error]) | join("\n  "))) end' 2>/dev/null || printf '%s\n' "$out"; return $rc; }
gitops_dir() { printf '%s/shipops/.gitops/%s' "$HOME" "$(basename "$1")"; }
case "$1" in
  merge)   shift; exec ssh -o BatchMode=yes shipops-gate merge "$@" ;;
  release) shift; exec ssh -o BatchMode=yes shipops-gate release "$@" ;;
  publish) exec ssh -o BatchMode=yes shipops-gate publish ;;
  status)  # where the release is. --wait: keep checking while ShipOps works (build, deploy PR, rollout); stop when
           # the owner has to act (a PR to merge) or it is done/failed, or after an hour with a plain message
    i=0; first=""
    while :; do
      out=$(g status) || { echo "$out"; exit 1; }
      st=$(printf '%s' "$out" | jq -r '.release.state // "none"'); [ -n "$first" ] || first=$st
      [ "$2" = "--wait" ] || break
      case "$st" in tagged|building|built|merged|stuck) ;; *) break ;; esac
      i=$((i+1))
      if [ "$i" -gt 120 ]; then                       # 30 s x 120 = 1 hour
        printf '%s\n' "$out" | jq -r '.text'
        echo "(still $st after an hour of waiting; it was $first when the wait began. Look with: shipops observe)"; exit 3
      fi
      sleep 30
    done
    printf '%s\n' "$out" | jq -r '.text' ;;
  ci-log) shift; txt ci-log "$@" ;;
  gitops-close) shift; txt gitops-close "$@" ;;
  overview) txt overview ;;
  facts)   shift
    if [ "$1" = "--json" ]; then g facts | jq .facts; else
      out=$(g facts) || { printf '%s\n' "$out"; exit 1; }
      mkdir -p "$HOME/.config/shipops"; printf '%s' "$out" | jq -r .text > "$HOME/.config/shipops/facts.md"; cat "$HOME/.config/shipops/facts.md"; fi ;;
  observe) shift; txt observe "$@" ;;
  gitops-clone)   # a read-only clone of the GitOps repo, refreshed to its main
    repo=$(g facts | jq -r '.facts.kubernetes.gitops_repo // empty'); [ -n "$repo" ] || { echo "no GitOps repo configured" >&2; exit 1; }
    d=$(gitops_dir "$repo")
    if [ -d "$d/.git" ]; then git -C "$d" fetch -q origin && echo "$d (fetched; branch from origin/main)"
    else mkdir -p "$(dirname "$d")" && git clone -q "https://github.com/$repo.git" "$d" && echo "$d"; fi ;;
  gitops-pr)      # commits on a branch in the GitOps clone -> PR in the GitOps repo, checked by the gate
    topic="$2"; [ -n "$topic" ] || { echo "usage: shipops gitops-pr <topic>   (run in the GitOps clone: shipops gitops-clone)" >&2; exit 2; }
    d=$(git rev-parse --show-toplevel 2>/dev/null); case "$d" in "$HOME"/shipops/.gitops/*) ;; *) d=$(ls -d "$HOME"/shipops/.gitops/*/ 2>/dev/null | head -1); d=${d%/} ;; esac
    [ -d "$d/.git" ] || { echo "no GitOps clone: run shipops gitops-clone first" >&2; exit 1; }
    git -C "$d" fetch -q origin main
    n=$(git -C "$d" rev-list --count origin/main..HEAD); [ "$n" -gt 0 ] || { echo "no commits on top of origin/main in $d" >&2; exit 1; }
    git -C "$d" format-patch --stdout origin/main..HEAD | txt gitops-pr "$topic" ;;
  request) shift  # a typed request for host-side work: shipops request <kind> "<what>" --why "<why>" [--change "<exact change>"]
    kind="$1"; what="$2"; [ $# -ge 2 ] && shift 2; why=""; change=""
    while [ $# -gt 0 ]; do case "$1" in --why) why="$2"; shift 2 ;; --change) change="$2"; shift 2 ;; *) echo "unknown option $1" >&2; exit 2 ;; esac; done
    [ -n "$kind" ] && [ -n "$what" ] && [ -n "$why" ] || { echo 'usage: shipops request <model|lab-change|access|storage|other> "<what>" --why "<why>" [--change "<exact change>"]' >&2; exit 2; }
    jq -n --arg k "$kind" --arg w "$what" --arg y "$why" --arg c "$change" '{kind:$k, what:$w, why:$y, change:$c}' | txt request ;;
  requests) txt requests ;;
  owner)   shift  # an owner item: shipops owner "<ask>" --kind word|login|decision|third-party --action "<exact>" [--blocks ..] [--check ..]
    ask="$1"; [ $# -ge 1 ] && shift; kind=""; action=""; blocks=""; check=""
    while [ $# -gt 0 ]; do case "$1" in --kind) kind="$2"; shift 2 ;; --action) action="$2"; shift 2 ;; --blocks) blocks="$2"; shift 2 ;; --check) check="$2"; shift 2 ;; *) echo "unknown option $1" >&2; exit 2 ;; esac; done
    jq -n --arg a "$ask" --arg k "$kind" --arg x "$action" --arg b "$blocks" --arg c "$check" '{ask:$a, kind:$k, action:$x, blocks:$b, check:$c}' | txt owner ;;
  scan)    # the publish scans (secrets, private IPs, *.lan, forbidden names) on this repo's files, before a commit or PR
    d=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "run it inside the project repo" >&2; exit 2; }
    # only text-sized files (the name scan skips files over 2 MB anyway); big repos stay under the gate's limit
    out=$(cd "$d" && git ls-files -z -co --exclude-standard \
          | python3 -c 'import os,sys; [sys.stdout.buffer.write(f+b"\0") for f in sys.stdin.buffer.read().split(b"\0") if f and os.path.isfile(f) and os.path.getsize(f) < 2000000]' \
          | xargs -0 -r tar --ignore-failed-read -czf - 2>/dev/null | base64 -w0 \
          | ssh -o BatchMode=yes shipops-gate scan); rc=$?
    printf '%s' "$out" | jq -r '.text // ("refused: " + (.error // "?"))' 2>/dev/null || printf '%s\n' "$out"; exit $rc ;;
  release-asset) shift  # attach a built file (e.g. the signed APK) to the public copy's release: shipops release-asset <vX.Y.Z> <file>
    [ $# -eq 2 ] && [ -f "$2" ] || { echo 'usage: shipops release-asset <vX.Y.Z> <file>  (names allowed by project.yaml publish.assets)' >&2; exit 2; }
    out=$(base64 -w0 "$2" | ssh -o BatchMode=yes shipops-gate release-asset "$1" "$(basename "$2")"); rc=$?
    printf '%s' "$out" | jq -r 'if .ok then "attached: " + (.asset // "?") else "refused: " + (.error // "?") end' 2>/dev/null || printf '%s\n' "$out"; exit $rc ;;
  build)   shift  # queue a build on a shared builder: shipops build <target> --ref <ref> [--check|--upload]
    target="$1"; [ $# -ge 1 ] && shift; ref=""; mode=check
    while [ $# -gt 0 ]; do case "$1" in --ref) ref="$2"; shift 2 ;; --check) mode=check; shift ;; --upload) mode=upload; shift ;; *) echo "unknown option $1" >&2; exit 2 ;; esac; done
    [ -n "$target" ] && [ -n "$ref" ] || { echo 'usage: shipops build <target> --ref <tag|branch|sha> [--check|--upload]' >&2; exit 2; }
    txt build "$target" "$ref" "$mode" ;;
  builds)  txt builds ;;
  build-cancel) shift; txt build-cancel "$@" ;;  # a build that still waits: shipops build-cancel <n>
  render|gpu-job) exec python3 - "$@" <<'SHIPOPS_RENDER_PY'
__RENDER_CLIENT__
SHIPOPS_RENDER_PY
    ;;
  run)     shift  # one command in a fresh checkout on a builder: shipops run <builder> [--ref <ref>] -- <cmd>
    b="$1"; [ $# -ge 1 ] && shift; ref=main
    while [ $# -gt 0 ]; do case "$1" in --ref) ref="$2"; shift 2 ;; --) shift; break ;; *) echo "unknown option $1 (the command goes after --)" >&2; exit 2 ;; esac; done
    [ -n "$b" ] && [ $# -gt 0 ] || { echo 'usage: shipops run <builder> [--ref <tag|branch|sha>] -- <command>' >&2; exit 2; }
    printf '%s' "$*" | txt run "$b" "$ref" ;;
  build-log) shift  # the full log of a build: shipops build-log <n> [--tail N] [--follow]
    n="$1"; [ -n "$n" ] && shift; tail=""; follow=""
    while [ $# -gt 0 ]; do case "$1" in --tail) tail="$2"; shift 2 ;; --follow|-f) follow=1; shift ;; *) echo "unknown option $1" >&2; exit 2 ;; esac; done
    [ -n "$n" ] || { echo 'usage: shipops build-log <number> [--tail N] [--follow]' >&2; exit 2; }
    if [ -z "$follow" ]; then g build-log "$n" $tail | jq -r '.text // ("refused: " + (.error // "?"))'; exit; fi
    seen=0
    while :; do
      out=$(g build-log "$n") || { printf '%s\n' "$out" | jq -r '.error // .' ; exit 1; }
      printf '%s' "$out" | jq -r '.text' | tail -n +$((seen + 1)); seen=$(printf '%s' "$out" | jq -r '.text' | wc -l)
      case "$(printf '%s' "$out" | jq -r '.state')" in queued|running) sleep 30 ;; *) exit 0 ;; esac
    done ;;
  ops)     shift  # steward projects only: any ShipOps command, for any project, run on the ShipOps host
    [ $# -gt 0 ] || { echo "usage: shipops ops <shipops command ...>   (e.g. shipops ops list)" >&2; exit 2; }
    q=""; for a in "$@"; do q="$q '$(printf '%s' "$a" | sed "s/'/'\\\\''/g")'"; done   # quoted for the gate's shlex
    exec ssh -o BatchMode=yes shipops-gate "ops$q" ;;
  *) cat >&2 <<'USAGE'
usage: shipops merge <repo> <number> [<sha>]    merge a PR on the owner's word ("merge N"); sha optional for PRs ShipOps opened
       shipops release <x.y.z>                  tag a release on the owner's word ("release X")
       shipops status [--wait]                  where the current release is (with the open PR's head and CI)
       shipops ci-log <repo> <number> [--tail N]   the failing CI log of your PR or a GitOps PR ShipOps made
       shipops gitops-close <number>            close your GitOps PR that another one replaced (and its branch)
       shipops overview                         open PRs (all repos) + CI, release, live version, needs, requests
       shipops facts [--json]                   this project's lab facts (also ~/.config/shipops/facts.md)
       shipops observe [flux|workloads|pods|events]   what runs in the cluster (read-only)
       shipops observe logs <pod|workload> [--tail N] [--container C] [--previous]
       shipops gitops-clone                     read-only clone of the GitOps repo (~/shipops/.gitops/<repo>)
       shipops gitops-pr <topic>                send the commits in that clone as a GitOps PR (checked by the gate)
       shipops request <kind> "<what>" --why "<why>" [--change "<exact change>"]   host-side work for the operator
       shipops requests                         your requests and their state
       shipops owner "<ask>" --kind <k> --action "<exact>"   put what only the owner can do on the owner's list
       shipops scan                             what in this repo may not go public (secrets, private IPs, *.lan), with fixes
       shipops build <target> --ref <ref> [--check|--upload]   queue a build on a shared builder (project.yaml builds:)
       shipops render --repo OWNER/REPO --rev SHA --asset NAME [--preview [--turntable]]
       shipops gpu-job TARGET --rev SHA [--preview] [--set K=V]   a gpu_jobs: target on the lab GPU (capture, encode, ...)
       shipops gpu-job status RUN [--wait] | fetch RUN DEST | log RUN | cancel RUN   (the same for shipops render)
       shipops builds                           your builds and where they are in the queue
       shipops run <builder> [--ref <ref>] -- <cmd>   one command in a fresh checkout on a builder of yours
       shipops build-log <n> [--tail N] [--follow]   the full log of a build (kept by ShipOps, also after a time-out)
       shipops publish                          on the owner's word ("publish <name>")
       shipops ops <command ...>                steward only: ShipOps for every project (ops list, ops show <p>, ...)
USAGE
     exit 2 ;;
esac
""".replace("__RENDER_CLIENT__", Path(__file__).with_name("render_client.py").read_text())

PROMPT_HOOK = r"""#!/bin/sh
# shipops: Claude Code UserPromptSubmit hook. Logs the owner's "merge N" / "release X" / "publish <name>" / "run <command>" prompts at the gate (audit +
# merge guard), and shows news from ShipOps (a request done, a needs item made) as context. Never blocks the prompt.
p=$(jq -r '.prompt // empty' 2>/dev/null)
case "$p" in
  *[Mm]erge*[0-9]*|[Rr]elease*|[Pp]ublish*|[Rr]un\ *) printf '%s' "$p" | ssh -o BatchMode=yes shipops-gate log-prompt >/dev/null 2>&1 || true ;;
esac
inbox="$HOME/.config/shipops/inbox.md"
if [ -s "$inbox" ]; then
  echo "News from ShipOps since your last turn (tell the owner what changed if it matters):"
  cat "$inbox"
  cat "$inbox" >> "$HOME/.config/shipops/inbox-read.md" 2>/dev/null; : > "$inbox"
fi
exit 0
"""

GITCONFIG_CREDENTIAL = "[credential \"https://github.com\"]\n\thelper = /usr/local/bin/shipops-git-credential\n\tuseHttpPath = true\n"

# The agent's Claude Code permissions on a project VM. Read-only inspection never asks; edits inside the project dir
# are accepted (acceptEdits); writes elsewhere and anything not listed ask. Merges/pushes to main are blocked (the gate
# merges). Private keys and the AI key file are never read; public keys, authorized_keys and ssh config may be.
READONLY_BASH = [
    # prefixes only for commands that cannot write with any argument (no find -delete, awk system(), sed w, curl -d)
    "which", "command -v", "type", "ls", "cat", "head", "tail", "grep", "rg", "stat", "file",
    "wc", "du", "df", "free", "uptime", "uname", "hostname", "id", "whoami", "date", "ps", "pgrep",
    "ss", "ip addr show", "ip -br", "ip route show", "getent", "dig", "host", "nslookup", "ping -c",
    "jq", "diff", "cut", "basename", "dirname", "realpath", "readlink",
    "systemctl status", "systemctl list-units", "systemctl is-active", "journalctl -u", "journalctl -n", "lsblk", "findmnt",
    "docker ps", "docker images", "docker logs", "docker inspect", "docker compose ps", "docker compose logs",
    "git status", "git log", "git diff", "git show", "git branch", "git remote", "git rev-parse", "git ls-files",
    "git blame", "git fetch", "gh pr view", "gh pr list", "gh pr checks", "gh pr diff", "gh run view", "gh run list",
    "gh issue view", "gh issue list", "gh repo view",
    "shipops status", "shipops overview", "shipops facts", "shipops observe", "shipops requests", "shipops gitops-clone",
    "shipops ci-log",
    "python3 --version", "node --version", "uv --version", "kubectl version",
]
CLAUDE_SETTINGS = {
    "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "/usr/local/bin/shipops-log-prompt"}]}]},
    # /tmp is a small RAM disk on project VMs: temp files of everything the agent runs (test databases...) go to disk
    "env": {"TMPDIR": "~/.cache/tmp"},
    # sessions start in bypassPermissions (Settings agent.auto_mode): skip its one-time "are you sure" screen, which
    # nobody is there to answer. Harmless when a project turns auto mode off.
    "skipDangerousModePermissionPrompt": True,          # made absolute on the VM (adopted VMs have another home than /home/dev)
    "permissions": {
        "defaultMode": "acceptEdits",
        "allow": [f"Bash({c}:*)" for c in READONLY_BASH] + [
            "Read(~/.ssh/*.pub)", "Read(~/.ssh/authorized_keys)", "Read(~/.ssh/config)", "Read(~/.ssh/known_hosts)",
            "Read(~/.config/shipops/facts.md)", "Read(/etc/**)", "Read(/var/log/**)", "Read(~/shipops/**)",
            # rewriting the agent's own PR branches (rebase, stacked PRs); main is guarded by the gate and denied below
            "Bash(git push --force-with-lease origin shipops/:*)", "Bash(git push --force-with-lease -u origin shipops/:*)"],
        # `git push --force:*` would also match --force-with-lease (a prefix): deny plain force and anything at main
        "deny": ["Bash(gh pr merge:*)", "Bash(gh api:*merge*)", "Bash(git push origin main:*)",
                 "Bash(git push --force :*)", "Bash(git push --force origin:*)", "Bash(git push -f:*)",
                 "Bash(git push --force-with-lease origin main:*)", "Bash(git push --force-with-lease origin HEAD:main:*)", "Read(~/.ssh/id_*)", "Read(~/.ssh/shipops-gate)", "Read(~/.ssh/*_ed25519)",
                 "Read(~/.config/shipops/llm.env)", "Read(~/.claude/.credentials.json)", "Read(/etc/shadow)"],
    },
    "_drop": ["Read(~/.ssh/**)", "Bash(git push --force:*)"],   # old rules sync-context removes: blocked public keys / force-with-lease
}


def claude_settings_file() -> dict:
    """What a new VM's ~/.claude/settings.json holds (the _drop list is only for merging into existing files)."""
    return {k: v for k, v in CLAUDE_SETTINGS.items() if not k.startswith("_")}


@dataclass
class VmUserData:
    name: str
    ssh_public_keys: list[str]
    git_name: str
    git_email: str
    timezone: str = "UTC"
    apt_mirror: str = "http://archive.ubuntu.com/ubuntu"
    username: str = "dev"
    extra_packages: list[str] = field(default_factory=list)
    install_claude: bool = True
    gate_host: str = ""          # ShipOps host address for the gate (empty = no gate files)
    gate_user: str = ""
    gate_port: int | None = None
    lab_repos: list[str] = field(default_factory=list)   # git.lab_repos: the credential helper asks for read-only tokens
    tmux_conf: list[str] = field(default_factory=lambda: ["set -g mouse on", "set -g history-limit 50000"])   # vm.tmux_conf
    kvm: bool = False            # needs.runtime.kvm / `shipops new --kvm`: the user joins group kvm (/dev/kvm)


def _gate_block(cfg: "VmUserData") -> str:
    from .gate import ssh_block
    return ssh_block("shipops-gate", cfg.gate_host, cfg.gate_user, "~/.ssh/shipops-gate", cfg.gate_port)


def validate_name(name: str) -> str:
    if not NAME_RE.match(name):
        raise ValueError("project name: 3-32 chars, lowercase letters, digits and '-', starting with a letter")
    return name


def render(cfg: VmUserData) -> str:
    validate_name(cfg.name)
    if not cfg.ssh_public_keys:
        raise ValueError("at least one SSH public key is required")
    for key in cfg.ssh_public_keys:
        if not authkeys.is_public_key(key):          # authorized_keys options (from="...") before the type are fine
            raise ValueError("ssh_public_keys must contain public keys only")
    home = f"/home/{cfg.username}"
    doc = {
        "hostname": cfg.name,
        "timezone": cfg.timezone,
        "apt": {"primary": [{"arches": ["default"], "uri": cfg.apt_mirror}]},
        **({"groups": ["kvm"]} if cfg.kvm else {}),
        "package_update": True,
        "package_upgrade": True,
        "packages": sorted({"git", "tmux", "fzf", "curl", "jq", "python3-pip", "unattended-upgrades",
                            *cfg.extra_packages}),
        "users": [{
            "name": cfg.username,
            "groups": ["sudo", "kvm"] if cfg.kvm else ["sudo"],
            "shell": "/bin/bash",
            "sudo": "ALL=(ALL) NOPASSWD:ALL",
            "lock_passwd": True,
            "ssh_authorized_keys": list(cfg.ssh_public_keys),
        }],
        "ssh_pwauth": False,
        "write_files": [
            {"path": "/etc/udev/rules.d/99-shipops-hotplug.rules", "content": HOTPLUG_RULES},
            {"path": "/etc/profile.d/zz-shipops-no-api-keys.sh", "content": NO_API_KEYS},
            {"path": f"{home}/.bashrc", "content": AUTOTMUX.format(name=cfg.name), "append": True,
             "defer": True, "owner": f"{cfg.username}:{cfg.username}"},
            *([{"path": f"{home}/.tmux.conf", "append": True, "defer": True, "owner": f"{cfg.username}:{cfg.username}",
                 "content": "# shipops (vm.tmux_conf)\n" + "".join(x + "\n" for x in cfg.tmux_conf)}] if cfg.tmux_conf else []),
            {"path": f"{home}/.gitconfig", "defer": True, "owner": f"{cfg.username}:{cfg.username}",
             "content": f"[user]\n\tname = {cfg.git_name}\n\temail = {cfg.git_email}\n"
                        "[init]\n\tdefaultBranch = main\n[pull]\n\trebase = true\n"},
            {"path": "/etc/shipops/project", "content": f"{cfg.name}\n"},
        ],
        "runcmd": [
            ["systemctl", "enable", "--now", "unattended-upgrades"],
            ["install", "-d", "-o", cfg.username, "-g", cfg.username, f"{home}/shipops"],
            ["install", "-d", "-o", cfg.username, "-g", cfg.username, f"{home}/.cache", f"{home}/.cache/tmp"],   # TMPDIR
        ],
        "final_message": "shipops: cloud-init finished",
    }
    if cfg.gate_host:
        import json as _json
        doc["write_files"] += [
            {"path": "/usr/local/bin/shipops-git-credential", "permissions": "0755", "content": GIT_CREDENTIAL},
            {"path": "/usr/local/bin/shipops", "permissions": "0755", "content": VM_CLIENT},
            {"path": "/usr/local/bin/shipops-log-prompt", "permissions": "0755", "content": PROMPT_HOOK},
            {"path": "/etc/shipops/lab-repos", "content": " ".join(cfg.lab_repos) + "\n"},
            {"path": f"{home}/.ssh/config", "defer": True, "owner": f"{cfg.username}:{cfg.username}",
             "permissions": "0600", "content": _gate_block(cfg)},
            {"path": f"{home}/.claude/settings.json", "defer": True, "owner": f"{cfg.username}:{cfg.username}",
             "content": _json.dumps(claude_settings_file(), indent=2) + "\n"},
        ]
        gc = next(f for f in doc["write_files"] if f["path"].endswith(".gitconfig"))
        gc["content"] += GITCONFIG_CREDENTIAL
    if cfg.install_claude:
        # Claude Code native installer, as the dev user. The golden image will preinstall it (Phase 1 step: image).
        doc["runcmd"].append(["su", "-", cfg.username, "-c",
                              "curl -fsSL https://claude.ai/install.sh | bash"])
    # the installer puts claude in ~/.local/bin, which only login shells see; tmux windows and plain ssh commands
    # don't, so link it into /usr/local/bin (the link follows Claude Code's own self-updates)
    doc["runcmd"].append(["bash", "-c", f"[ -e {home}/.local/bin/claude ] && ln -sf {home}/.local/bin/claude /usr/local/bin/claude || true"])
    return "#cloud-config\n" + yaml.safe_dump(doc, sort_keys=False, width=120)


def render_builder(ssh_public_keys: list[str], apt_mirror: str = "http://archive.ubuntu.com/ubuntu",
                   packages: list[str] | None = None, runcmd: list[str] | None = None) -> str:
    """cloud-init for the golden-image builder VM. Pure, unit-tested."""
    for key in ssh_public_keys:
        if not authkeys.is_public_key(key):
            raise ValueError("ssh_public_keys must contain public keys only")
    doc = {
        "hostname": "shipops-golden-builder",
        "apt": {"primary": [{"arches": ["default"], "uri": apt_mirror}]},
        "package_update": True,
        "package_upgrade": True,
        "packages": sorted(set(packages or [])),
        "users": [{"name": "dev", "groups": ["sudo"], "shell": "/bin/bash", "sudo": "ALL=(ALL) NOPASSWD:ALL",
                   "lock_passwd": True, "ssh_authorized_keys": list(ssh_public_keys)}],
        "ssh_pwauth": False,
        "write_files": [{"path": "/etc/udev/rules.d/99-shipops-hotplug.rules", "content": HOTPLUG_RULES},
                        {"path": "/etc/profile.d/zz-shipops-no-api-keys.sh", "content": NO_API_KEYS},
                        {"path": "/etc/shipops/golden", "content": "built by shipops image build\n"}],
        "runcmd": [["bash", "-c", cmd] for cmd in (runcmd or [])],
        "final_message": "shipops golden builder: cloud-init finished",
    }
    return "#cloud-config\n" + yaml.safe_dump(doc, sort_keys=False, width=120)
