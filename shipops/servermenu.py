"""The server menu on the steward VM, tmux mouse scrolling on every project VM, and the SSH firewall requests that let
the steward VM reach the project VMs.

- Every project VM gets `vm.tmux_conf` (default: mouse on, a long history) merged into ~/.tmux.conf: only the options
  the user's file does not set yet are added (cloud-init on new VMs; sync-context and adopt-vm on existing ones).
- The steward VM (gate.steward) shows a menu at an interactive SSH login, before its own tmux session: Enter = this
  VM's session (as before), a project = `ssh -t <project>` into that VM's session, Esc = a plain shell. Inside tmux,
  `s` (or prefix + S) swaps the client for the menu; the session keeps running. The menu reads its rows from
  `shipops ops menu-data <steward>` and writes ~/.ssh/config.d/shipops from them. No private keys on the VM: the owner
  connects with `ssh -A` and the menu uses the forwarded agent.
- A VM outside the steward VM's own subnet needs a firewall rule for port 22 from the steward VM. Firewall rules stay
  reviewed infra: ShipOps files an operator request (`network`) naming the exact line to add, remove or change
  (`menu.firewall_file` / `menu.firewall_map` say where that line lives); it never edits the firewall.

The pure parts (tmux merge, login guard, menu rows, ssh config, request text) are unit-tested.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import shlex
from typing import Any

TMUX_DEFAULT = ["set -g mouse on", "set -g history-limit 50000"]
SUBNET_PREFIX_DEFAULT = 24
HIDDEN_STATES = ("retired", "idea", "imported")
OFF_STATES = ("cold", "stopped")
MENU_BIN = "/usr/local/bin/shipops-menu"


# --- tmux --------------------------------------------------------------------------------------------------------
def tmux_lines(settings) -> list[str]:
    lines = settings.get("vm.tmux_conf")
    if lines is None:
        return list(TMUX_DEFAULT)
    return [str(x).strip() for x in ([lines] if isinstance(lines, str) else lines) if str(x).strip()]


# Runs here (tested) and on the VMs (sync-context sends this source to python3 there), so both agree.
VM_SRC = r'''
import re

BASHRC_BEGIN = "# >>> shipops server menu >>>"
BASHRC_END = "# <<< shipops server menu <<<"
AUTOTMUX_MARK = "# shipops: every interactive SSH login lands"
_OPT_RE = re.compile(r"^\s*(?:set|set-option|setw|set-window-option)\s+(?:-[a-zA-Z]+\s+)*([\w@-]+)")
_BIND_RE = re.compile(r"^\s*(?:bind|bind-key)\s+(?:-[a-zA-Z]+\s+)*(\S+)")


def tmux_key(line):
    """What a tmux.conf line sets (an option or a key binding), to tell whether the user already has it."""
    m = _OPT_RE.match(line)
    if m:
        return "opt:" + m.group(1)
    m = _BIND_RE.match(line)
    return "bind:" + m.group(1) if m else None


def tmux_merge(existing, lines):
    """The user's ~/.tmux.conf with only the lines it does not set yet appended (never changes theirs)."""
    old = (existing or "").splitlines()
    have = {tmux_key(x) for x in old if not x.lstrip().startswith("#")} - {None}
    have_lines = {x.strip() for x in old}
    add = [x for x in lines if x.strip() not in have_lines and (tmux_key(x) is None or tmux_key(x) not in have)]
    if not add:
        return existing or ""
    out = existing or ""
    if out and not out.endswith("\n"):
        out += "\n"
    return out + "# shipops (vm.tmux_conf)\n" + "".join(x + "\n" for x in add)


def bashrc_merge(existing, block):
    """~/.bashrc with the menu block replaced in place, else put before the autotmux lines, else at the end;
    block None (or empty) removes it."""
    text = existing or ""
    pat = re.compile(re.escape(BASHRC_BEGIN) + r".*?" + re.escape(BASHRC_END) + r"\n?", re.S)
    text = pat.sub("", text)
    if not block:
        return text
    i = text.find(AUTOTMUX_MARK)
    if i >= 0:
        return text[:i] + block + text[i:]
    if text and not text.endswith("\n"):
        text += "\n"
    return text + block


def write_if_changed(path, new, cur):
    import os
    if new != cur:
        tmp = path + ".shipops-tmp"
        with open(tmp, "w") as f:
            f.write(new)
        os.replace(tmp, path)
        return True
    return False


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except FileNotFoundError:
        return ""
'''
exec(VM_SRC)  # noqa: S102 - our own source, defines tmux_key, tmux_merge, bashrc_merge, write_if_changed, read


def tmux_script(lines: list[str]) -> str:
    """Pure: shell that merges the lines into the dev user's ~/.tmux.conf on a VM (python3 is on every VM) and reloads
    a running tmux server."""
    run = VM_SRC + ("\nimport os, json, sys\np = os.path.expanduser('~/.tmux.conf')\ncur = read(p)\n"
                    "if write_if_changed(p, tmux_merge(cur, json.loads(sys.argv[1])), cur):\n"
                    "    os.system('tmux source-file ~/.tmux.conf >/dev/null 2>&1')\n")
    return f"python3 -c {shlex.quote(run)} {shlex.quote(json.dumps(lines))}"


# --- the menu ------------------------------------------------------------------------------------------------------
def show_menu(env: dict[str, str]) -> bool:
    """Pure: does this shell start the menu? Interactive SSH login only, not inside tmux, not a remote command."""
    return bool(env.get("SSH_TTY")) and not env.get("TMUX") and not env.get("SSH_ORIGINAL_COMMAND") \
        and not env.get("SHIPOPS_NO_TMUX") and not env.get("SHIPOPS_NO_MENU")


def menu_rows(projects: list[dict], self_name: str) -> list[dict[str, Any]]:
    """Pure: every other project with a VM (name, description, address, login, state, off), live first, then by name."""
    rows = []
    for p in projects:
        x = p.get("extra") or {}
        if p["name"] == self_name or p.get("state") in HIDDEN_STATES or not p.get("ip") or \
                not (p.get("vm_ext_id") or x.get("adopted") or x.get("runs_on_host")):
            continue
        desc = re.sub(r"\s+", " ", str(x.get("title") or x.get("idea") or "")).strip()
        rows.append({"name": p["name"], "desc": desc[:60], "ip": p["ip"], "user": x.get("ssh_user") or "dev",
                     "state": p.get("state") or "?", "off": p.get("state") in OFF_STATES})
    rows.sort(key=lambda r: (r["off"], r["name"]))
    return rows


def ssh_config(rows: list[dict]) -> str:
    """Pure: ~/.ssh/config.d/shipops on the steward VM. Agent forwarding stops here (ForwardAgent no)."""
    out = ["# shipops server menu: generated, do not edit (shipops-menu rewrites it)"]
    for r in rows:
        if not re.match(r"^[a-z][a-z0-9-]*$", r["name"]) or not re.match(r"^[0-9a-fA-F.:]+$", r["ip"]):
            continue
        out += [f"Host {r['name']}", f"  HostName {r['ip']}", f"  User {r['user']}", "  ForwardAgent no",
                "  StrictHostKeyChecking accept-new", "  ConnectTimeout 5", ""]
    return "\n".join(out) + "\n"


def menu_data(projects: list[dict], self_name: str) -> dict[str, Any]:
    rows = menu_rows(projects, self_name)
    return {"self": self_name, "rows": rows, "ssh_config": ssh_config(rows)}


MENU_SCRIPT = r"""#!/bin/bash
# shipops server menu (steward VM): this VM's session, another project VM's session, or a plain shell.
# Rows: `shipops ops menu-data <this project>` (cached for when the gate does not answer). Search: fzf, else numbers.
self=$(cat /etc/shipops/project 2>/dev/null || hostname)
cache=~/.cache/shipops/menu.json
mkdir -p ~/.cache/shipops ~/.ssh/config.d
plain() { SHIPOPS_NO_MENU=1 SHIPOPS_NO_TMUX=1 exec bash -l; }
here() { exec tmux new-session -A -s "$self"; }
command -v tmux >/dev/null || plain
while :; do
  if data=$(timeout 8 shipops ops menu-data "$self" 2>/dev/null) && printf '%s' "$data" | jq -e .rows >/dev/null 2>&1; then
    printf '%s' "$data" > "$cache"
  else
    data=$(cat "$cache" 2>/dev/null || echo '{"rows":[]}')
  fi
  printf '%s' "$data" | jq -r '.ssh_config // empty' > ~/.ssh/config.d/shipops.tmp && mv ~/.ssh/config.d/shipops.tmp ~/.ssh/config.d/shipops
  mapfile -t rows < <(printf '%s' "$data" | jq -r '.rows[] | [.name, .ip, (if .off then "off" else .state end), .desc] | @tsv')
  # which VMs answer on port 22 (1 s, all at once): the others show as unreachable instead of hanging
  tmpd=$(mktemp -d)
  for r in "${rows[@]}"; do ip=$(cut -f2 <<<"$r"); ( timeout 1 bash -c "</dev/tcp/$ip/22" 2>/dev/null && touch "$tmpd/$ip" ) & done; wait
  lines=("$(printf '%-22s %-15s %-20s %s' "$self" "this VM" "" "(shipops session)")")
  for r in "${rows[@]}"; do
    IFS=$'\t' read -r n ip st d <<<"$r"
    [ -e "$tmpd/$ip" ] || st="$st, unreachable"
    lines+=("$(printf '%-22s %-15s %-20s %s' "$n" "$ip" "$st" "$d")")
  done
  rm -rf "$tmpd"
  head="shipops: pick a VM (Enter = this VM, Esc = plain shell)"
  ssh-add -l >/dev/null 2>&1; agent=$?   # 0 keys forwarded, 1 agent without keys, 2 no agent forwarded
  [ "$agent" -ne 0 ] && head="$head  |  no SSH key forwarded: connect with ssh -A to reach the others"
  if command -v fzf >/dev/null; then
    pick=$(printf '%s\n' "${lines[@]}" | fzf --header="$head" --no-sort --layout=reverse --height=~60% --prompt="vm> ") || plain
  else
    echo "$head"; i=0; for l in "${lines[@]}"; do printf '%3d  %s\n' "$i" "$l"; i=$((i+1)); done
    read -r -p "number (Enter = 0, q = shell): " k || plain
    case "$k" in "") k=0 ;; q|Q) plain ;; esac
    [[ "$k" =~ ^[0-9]+$ ]] && [ "$k" -lt "${#lines[@]}" ] || continue
    pick=${lines[$k]}
  fi
  name=${pick%% *}
  [ "$name" = "$self" ] && here
  if [ "$agent" -ne 0 ]; then
    if [ "$agent" -eq 2 ]; then echo "No SSH agent came with this login, so there is no key to open $name with."
    else echo "Your SSH agent reached this VM but holds no key, so there is no key to open $name with."; fi
    echo "This VM keeps no private keys: it uses the one your computer forwards. On your computer:"
    echo "  ssh-add -l                      lists the keys in your agent (\"Could not open\" = no agent running:"
    echo "                                  eval \"\$(ssh-agent -s)\"; then ssh-add)"
    echo "  ssh -A $(whoami)@$self          connect with the agent forwarded"
    echo "  or once, in ~/.ssh/config:      Host $self / ForwardAgent yes / AddKeysToAgent yes"
    read -r -p "Enter to go back " _ || plain; continue
  fi
  st=""; for r in "${rows[@]}"; do IFS=$'\t' read -r n ip st _ <<<"$r"; [ "$n" = "$name" ] && break; done
  if [ "$st" = off ]; then
    read -r -p "$name is powered off (idle). Start it? [Y/n] " k || plain
    case "$k" in n*|N*) continue ;; esac
    shipops ops start "$name" || { read -r -p "Enter to go back " _ || plain; continue; }
    echo "starting $name (about a minute)..."
    for _ in $(seq 60); do timeout 1 bash -c "</dev/tcp/$ip/22" 2>/dev/null && break; sleep 2; done
  fi
  ssh -t "$name" || { echo "could not open $name: \"Permission denied\" = your key is not on that VM; a timeout = firewall request pending or the VM is off"; read -r -p "Enter to go back " _ || plain; }
done
"""

BASHRC_BLOCK = f"""{BASHRC_BEGIN}
# Steward VM: an interactive SSH login shows the server menu first (SHIPOPS_NO_MENU=1 skips it).
if [ -n "$SSH_TTY" ] && [ -z "$TMUX" ] && [ -z "$SSH_ORIGINAL_COMMAND" ] && [ -z "$SHIPOPS_NO_TMUX" ] \\
   && [ -z "$SHIPOPS_NO_MENU" ] && [ -x {MENU_BIN} ]; then
  exec {MENU_BIN}
fi
if [ -n "$TMUX" ]; then alias s='tmux detach-client -E {MENU_BIN}'; fi   # s: leave this session (it keeps running), back to the menu
{BASHRC_END}
"""

TMUX_MENU_KEY = f"bind-key S detach-client -E {MENU_BIN}"


def menu_script(on: bool) -> str:
    """Pure: shell for sync-context: install (on) or remove (off) the menu, its bashrc block and its ssh Include."""
    run = VM_SRC + ("\nimport os, sys\np = os.path.expanduser('~/.bashrc')\ncur = read(p)\n"
                    "write_if_changed(p, bashrc_merge(cur, sys.argv[1]), cur)\n")
    bashrc = f"python3 -c {shlex.quote(run)} {shlex.quote(BASHRC_BLOCK if on else '')}"
    if not on:
        return "\n".join([bashrc, f"if [ -e {MENU_BIN} ]; then sudo rm -f {MENU_BIN}; fi", "rm -f ~/.ssh/config.d/shipops"])
    b64 = base64.b64encode(MENU_SCRIPT.encode()).decode()
    return "\n".join([
        f"printf '%s' {shlex.quote(b64)} | base64 -d | sudo tee {MENU_BIN}.shipops-tmp >/dev/null && "
        f"sudo chmod 0755 {MENU_BIN}.shipops-tmp && sudo mv {MENU_BIN}.shipops-tmp {MENU_BIN}",
        bashrc,
        "mkdir -p ~/.ssh/config.d && touch ~/.ssh/config && chmod 600 ~/.ssh/config && "
        "(grep -qx 'Include config.d/\\*' ~/.ssh/config || sed -i '1i Include config.d/*' ~/.ssh/config)",
        "command -v fzf >/dev/null || (sudo DEBIAN_FRONTEND=noninteractive timeout 90 apt-get install -y -qq fzf "
        ">/dev/null 2>&1 || true)",
    ])


# --- firewall requests (port 22 from the steward VM) ---------------------------------------------------------------
def stewards(settings) -> list[str]:
    s = settings.get("gate.steward") or []
    return [s] if isinstance(s, str) else list(s)


def needs_rule(steward_ip: str | None, ip: str | None, prefix: int = SUBNET_PREFIX_DEFAULT) -> bool:
    """Pure: a VM outside the steward VM's own subnet needs a firewall rule (inside it they share one segment)."""
    if not steward_ip or not ip:
        return False
    try:
        net = ipaddress.ip_network(f"{steward_ip}/{prefix}", strict=False)
        return ipaddress.ip_address(ip) not in net
    except ValueError:
        return False


def map_line(project: str, ip: str) -> str:
    return f'{project} = "{ip}"'


def request_text(action: str, steward_name: str, project: str, ip: str, old_ip: str | None = None,
                 where: dict | None = None) -> dict[str, str]:
    """Pure: the operator request (what, why, change) for opening, closing or moving port 22 from the steward VM."""
    w = where or {}
    loc = ""
    if w.get("file") or w.get("map"):
        loc = " in " + " ".join(x for x in (w.get("file"), f"map `{w['map']}`" if w.get("map") else None) if x)
    if action == "add":
        what = f"allow {steward_name} VM -> {ip}:22/tcp for {project}"
        change = f"add the line `{map_line(project, ip)}`{loc}"
    elif action == "remove":
        what = f"remove {steward_name} VM -> {ip}:22/tcp for {project} (VM retired)"
        change = f"remove the line `{map_line(project, ip)}`{loc}"
    else:
        what = f"move {steward_name} VM -> :22/tcp for {project} from {old_ip} to {ip}"
        change = f"change the line `{map_line(project, old_ip or '?')}` to `{map_line(project, ip)}`{loc}"
    why = (f"the server menu on the {steward_name} VM opens SSH sessions on the project VMs; {project}'s VM is outside "
           f"its subnet, so the firewall must let port 22 through (only that port, only from the {steward_name} VM)")
    return {"what": what, "why": why, "change": change}


def file_ssh_access(settings, reg, project: str, new_ip: str | None, old_ip: str | None = None) -> list[int]:
    """File the request(s) for a VM registered (new_ip), retired (old_ip) or moved (both). Returns the request ids.
    Nothing without a steward, for the steward itself, or for VMs inside the steward VM's subnet."""
    names = stewards(settings)
    if not names or project in names:
        return []
    prefix = int(settings.get("menu.subnet_prefix") or SUBNET_PREFIX_DEFAULT)
    where = {"file": settings.get("menu.firewall_file"), "map": settings.get("menu.firewall_map")}
    ids = []
    for s in names:
        st = reg.get(s)
        sip = (st or {}).get("ip")
        if not sip:
            continue
        old_in, new_in = needs_rule(sip, old_ip, prefix), needs_rule(sip, new_ip, prefix)
        if old_ip and new_ip and old_ip != new_ip and old_in and new_in:
            jobs = [("change", new_ip, old_ip)]
        else:
            jobs = ([("remove", old_ip, None)] if old_in and old_ip != new_ip else []) + \
                   ([("add", new_ip, None)] if new_in and old_ip != new_ip else [])
        for action, ip, was in jobs:
            t = request_text(action, s, project, ip, was, where)
            rid, made = reg.request_add(s, "network", t["what"], t["why"], t["change"], source="shipops",
                                        key=f"ssh22:{project}:{action}:{ip}")
            if made:
                reg.audit("shipops", "request", s, id=rid, step="ssh22", vm=project, rule=action, ip=ip)
            ids.append(rid)
    return ids
