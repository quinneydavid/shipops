"""Launcher provider `tart`: macOS VMs on Macs over SSH (docs/plans/launcher.md, phase 1 part 2).

ShipOps logs in to each Mac host with its launcher key (`shipops launcher key`) as the host's launcher account and
drives tart there: clone the template, run it headless (bridged, so the VM gets an address on the LAN that
Guacamole and ShipOps can reach), wait for its address and SSH, and delete it afterwards. VMs are named
`launcher-<pool>-<id>`, so the sweep knows which are ShipOps'. At most 2 VMs per Mac (Apple's licence).

The tick keeps `warm` VMs booted and idle per pool (within the slots) and sweeps: tart VMs named launcher-* that
ShipOps has no live record of are deleted; records whose VM is gone are closed; warm VMs older than 24 h are recycled.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from typing import Any, Callable

from . import launcher

PREFIX = "launcher-"
WARM_MAX_AGE = 24 * 3600
NAME_RE = re.compile(r"^launcher-[a-z0-9-]+-\d+$")


class TartError(Exception):
    pass


def vm_name(pool: str, vid: int) -> str:
    return f"{PREFIX}{pool}-{vid}"


# --- pure commands run on the host -----------------------------------------------------------------------------------

def clone_cmd(template: str, name: str, cpu: int | None = None, ram_gib: int | None = None) -> str:
    c = f"tart clone {shlex.quote(template)} {shlex.quote(name)}"
    if cpu or ram_gib:
        c += f" && tart set {shlex.quote(name)}" + (f" --cpu {int(cpu)}" if cpu else "") + \
             (f" --memory {int(ram_gib) * 1024}" if ram_gib else "")
    return c


def set_mac_cmd(name: str, mac: str) -> str:
    """Pure: give a fresh clone its slot's fixed MAC (config.json, before the first boot), so the firewall's DHCP
    reservation gives it the slot's address."""
    q = shlex.quote(name)
    return (f'cfg="${{TART_HOME:-$HOME/.tart}}/vms/{name}/config.json"; [ -f "$cfg" ] || {{ echo "no config for {name}"; exit 1; }}; '
            f"/usr/bin/sed -i '' -E 's/\"macAddress\"[[:space:]]*:[[:space:]]*\"[^\"]*\"/\"macAddress\":\"{mac}\"/' \"$cfg\" && "
            f'grep -q \'"macAddress":"{mac}"\' "$cfg" && echo MAC-OK')


GUI_CHECK = 'launchctl print gui/$(id -u) >/dev/null 2>&1 && echo GUI-OK || echo NO-GUI'


def run_cmd(name: str, network: str = "bridged", iface: str | None = None, dirs: dict[str, str] | None = None) -> str:
    """Start the VM headless as a LaunchAgent in the host user's GUI (Aqua) domain: Virtualization.framework needs a
    logged-in session, which a plain SSH login does not have. The agent runs once (no KeepAlive); its output goes to
    ~/tartpool/<name>.log. Prints STARTED, or NO-GUI when the user has no session (log it in on the Mac)."""
    args = ["/opt/homebrew/bin/tart", "run", name, "--no-graphics"]
    if network == "bridged":
        args.append(f"--net-bridged={iface or 'en0'}")
    for k, v in (dirs or {}).items():
        args.append(f"--dir={k}:{v}")
    arr = "".join(f"<string>{a}</string>" for a in args)
    plist = ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
             '"http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>'
             f"<key>Label</key><string>tartpool.{name}</string><key>ProgramArguments</key><array>{arr}</array>"
             "<key>RunAtLoad</key><true/><key>KeepAlive</key><false/>"
             "<key>EnvironmentVariables</key><dict><key>TART_HOME</key><string>__TART_HOME__</string></dict>"
             f"<key>StandardOutPath</key><string>__HOME__/tartpool/{name}.log</string>"
             f"<key>StandardErrorPath</key><string>__HOME__/tartpool/{name}.log</string></dict></plist>")
    q = shlex.quote(plist)
    return (f"launchctl print gui/$(id -u) >/dev/null 2>&1 || {{ echo NO-GUI; exit 0; }}; mkdir -p ~/tartpool; "
            f"printf '%s' {q} | sed -e \"s#__HOME__#$HOME#g\" -e \"s#__TART_HOME__#${{TART_HOME:-$HOME/.tart}}#g\" "
            f"> ~/tartpool/{name}.plist && launchctl bootout gui/$(id -u)/tartpool.{name} >/dev/null 2>&1; "
            f"launchctl bootstrap gui/$(id -u) ~/tartpool/{name}.plist && echo STARTED")


def ip_cmd(name: str, network: str = "bridged", wait_s: int = 180) -> str:
    resolver = " --resolver=arp" if network == "bridged" else ""
    return f"tart ip{resolver} --wait {int(wait_s)} {shlex.quote(name)}"


def delete_cmd(name: str) -> str:
    q = shlex.quote(name)
    return (f"tart stop {q} --timeout 60 >/dev/null 2>&1; launchctl bootout gui/$(id -u)/tartpool.{name} >/dev/null 2>&1; "
            f"tart delete {q} && rm -f ~/tartpool/{name}.plist ~/tartpool/{name}.log")


LIST_CMD = "tart list --format json"


def parse_list(out: str) -> list[str]:
    """Pure: names of the local tart VMs that are ShipOps' (launcher-<pool>-<id>)."""
    try:
        rows = json.loads(out or "[]")
    except ValueError:
        return []
    return [r.get("Name") or r.get("name") for r in rows
            if r.get("Source", r.get("source", "local")) == "local" and NAME_RE.match(str(r.get("Name") or r.get("name") or ""))]


# --- the host connection ---------------------------------------------------------------------------------------------

def ssh_host(h: dict, command: str, timeout: int = 120, input: str | None = None) -> str:
    from . import keys
    key, _ = keys.ensure_key("launcher")
    kh = keys.key_dir() / "known_hosts.d" / f"launcher-{h['host']}"
    kh.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ssh", "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes",
                        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={kh}",
                        f"{h['user']}@{h['host']}", command], input=input, capture_output=True, text=True, errors="replace",
                       timeout=timeout)
    if r.returncode != 0:
        raise TartError(f"{h['host']}: exit {r.returncode}: {(r.stderr or '').strip()[:200]}")
    return r.stdout


def vm_exec(pool: dict, v: dict, command: str, timeout: int = 120, input: str | None = None) -> str:
    """Run a command in a VM: SSH with the launcher key, through its Mac host (ProxyJump), as the template's admin
    account (pool `vm_user`, default admin). Each clone has its own host key: pinned at first contact."""
    from . import keys
    key, _ = keys.ensure_key("launcher")
    h = next(x for x in pool.get("hosts") or [] if x["host"] == v["host"])
    kh = keys.key_dir() / "known_hosts.d" / f"launcher-vm-{v['name']}"
    kh.parent.mkdir(parents=True, exist_ok=True)
    jump = (f"ssh -i {key} -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new "
            f"-o UserKnownHostsFile={keys.key_dir() / 'known_hosts.d' / ('launcher-' + h['host'])} -W %h:%p {h['user']}@{h['host']}")
    try:
        r = subprocess.run(["ssh", "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "IdentitiesOnly=yes",
                            "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={kh}",
                            "-o", f"ProxyCommand={jump}", f"{pool.get('vm_user', 'admin')}@{(v.get('info') or {})['ip']}", command],
                           input=input, capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:                       # its own text is the whole command, cut before the reason
        raise TartError(f"{v['name']}: no answer within {timeout} s") from None
    if r.returncode != 0:
        raise TartError(f"{v['name']}: exit {r.returncode}: {(r.stderr or '').strip()[:200]}")
    return r.stdout


BASE_PASSWORD = "admin"      # the public cirruslabs images' admin password


def template_steps(image: str, name: str, pubkey: str, network: str = "bridged", iface: str | None = None,
                   keep_password: bool = False) -> list[tuple[str, str]]:
    """Pure: the host commands that turn a public macOS image into this pool's template: pull/clone, boot once,
    put ShipOps' launcher key on the guest's admin account and replace the image's default password (password SSH
    off), shut down. (label, command) pairs, run in order.

    The new password is random and kept nowhere, unless `keep_password`: then it is read from the prepare step's
    stdin (ShipOps stores it in its secret store first) and set with the old one, because macOS refuses to reset a
    secure-token user's password without it. A clean pool needs it per job to turn FileVault on."""
    q = shlex.quote(name)
    key = shlex.quote(pubkey)
    pw = (f"IFS= read -r p; [ -n \"$p\" ] || {{ echo NO-PASSWORD; exit 1; }}; "
          f"dscl . -passwd /Users/admin {BASE_PASSWORD} \"$p\" && dscl . -authonly admin \"$p\" || {{ echo PASSWORD-FAIL; exit 1; }}; "
          if keep_password else "sudo dscl . -passwd /Users/admin \"$(openssl rand -hex 24)\"; ")
    guest = ("mkdir -p ~/.ssh && chmod 700 ~/.ssh && grep -qxF " + key + " ~/.ssh/authorized_keys 2>/dev/null || echo " + key +
             " >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys; " + pw +
             "echo 'PasswordAuthentication no' | sudo tee /etc/ssh/sshd_config.d/99-launcher.conf >/dev/null; echo TEMPLATE-OK")
    return [
        ("clone", f"tart delete {q} >/dev/null 2>&1; tart clone {shlex.quote(image)} {q}"),
        ("boot", run_cmd(name, network, iface)),
        ("address", ip_cmd(name, network)),
        ("prepare", f"tart exec {'-i ' if keep_password else ''}{q} sh -c {shlex.quote(guest)}"),
        ("stop", f"tart stop {q}"),
    ]


# --- a clean pool (filevault: true, job_user): a standard user on the desktop, FileVault on, per VM -------------

def clean_runner_dir(job_user: str) -> str:
    return f"/Users/{job_user}/actions-runner"


def kcpassword(password: str) -> bytes:
    """Pure: the content of macOS' /etc/kcpassword (its automatic login): the password and a NUL, padded to 12, XORed
    with Apple's fixed key. It hides nothing, so only root may read the file and the password is random per VM."""
    key = bytes((0x7D, 0x89, 0x52, 0x23, 0xD2, 0xBC, 0xDD, 0xEA, 0xA3, 0xB9, 0x1F))
    raw = password.encode() + b"\0"
    raw += b"\0" * (-len(raw) % 12)
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))


# macOS greets a new user with Setup Assistant windows over the desktop; these say they were seen
SEEN = ("DidSeeCloudSetup", "DidSeePrivacy", "DidSeeSiriSetup", "DidSeeScreenTime", "DidSeeAppearanceSetup",
        "DidSeeTouchIDSetup", "DidSeeAccessibility", "DidSeeiCloudLoginForStorageServices", "DidSeeLockdownMode")


def desktop_cmd(job_user: str = "job") -> str:
    """Pure: as a fresh clone's admin, before FileVault is on (which ends automatic login), with stdin = the job user's
    password, then its kcpassword (base64): make `job_user` a standard user, let it log in at boot in place of the
    admin, and restart. Prints LOGIN-SET, or USER-FAIL."""
    u = shlex.quote(job_user)
    return "\n".join([
        "IFS= read -r pw; IFS= read -r kc",
        f"id -u {u} >/dev/null 2>&1 || sudo -n sysadminctl -addUser {u} -password \"$pw\" >/dev/null 2>&1",
        "unset pw",
        f"id -u {u} >/dev/null 2>&1 || {{ echo USER-FAIL; exit 0; }}",
        f"sudo -n createhomedir -c -u {u} >/dev/null 2>&1",
        f"sudo -n -u {u} touch /Users/{job_user}/.skipbuddy",
        f"for k in {' '.join(SEEN)}; do sudo -n -u {u} -H defaults write com.apple.SetupAssistant $k -bool true; done",
        f"sudo -n -u {u} -H defaults -currentHost write com.apple.screensaver idleTime -int 0",
        "sudo -n pmset -a sleep 0 displaysleep 0 disksleep 0 >/dev/null 2>&1",
        "printf %s \"$kc\" | base64 -d | sudo -n sh -c 'umask 077; cat > /etc/kcpassword'",
        f"sudo -n defaults write /Library/Preferences/com.apple.loginwindow autoLoginUser {u}",
        "echo LOGIN-SET",
        # after this session has ended, or SSH reports a failure
        "(sleep 2; sudo -n shutdown -r now) > /dev/null 2>&1 < /dev/null &",
    ])


def desktop_check(job_user: str = "job") -> str:
    """Pure: DESKTOP-OK once `job_user` is the one logged in on the VM's screen."""
    u = shlex.quote(job_user)
    return (f'[ "$(stat -f %Su /dev/console)" = {u} ] && sudo -n launchctl print "gui/$(id -u {u})" >/dev/null 2>&1 '
            "&& echo DESKTOP-OK || echo NO-DESKTOP")


def desktop_login(pool: dict, v: dict, guest: Callable, sleep: Callable = time.sleep, tries: int = 40) -> None:
    """Log the job user in on a fresh clone's desktop: an app's window and a per-user login agent need that session
    (request #205). Raises TartError when it does not come up."""
    import base64
    import secrets
    password = secrets.token_hex(11)
    given = password + "\n" + base64.b64encode(kcpassword(password)).decode() + "\n"
    said, why = "", ""
    for _ in range(12):                                     # SSH comes up a little after the address
        try:
            said = guest(pool, v, desktop_cmd(pool["job_user"]), input=given)
            break
        except Exception as exc:  # noqa: BLE001
            why = str(exc)[:120]
            sleep(5)
    if "LOGIN-SET" not in said:
        raise TartError(f"could not set the desktop login: {(said.strip() or why)[:160]}")
    for _ in range(tries):
        sleep(6)
        try:
            if "DESKTOP-OK" in guest(pool, v, desktop_check(pool["job_user"]), timeout=30):
                return
        except Exception:  # noqa: BLE001 - restarting
            pass
    raise TartError(f"{pool['job_user']} did not get a desktop session after the restart")


FV_PLIST_INPUT = ('<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>Username</key><string>admin</string>'
                  '<key>Password</key><string>%s</string></dict></plist>')
FV_STATUS = "sudo -n fdesetup status 2>&1; true"
# Measured in a job on 22 Dec 2026: 10% after 9 min, 26% after 17 min and slowing down, so an hour or more for the Xcode
# image. A clean VM still encrypting after this is thrown away.
FV_MAX = 3 * 3600


def encrypted(said: str) -> bool:
    """Pure: FileVault is on and has finished. While it still encrypts, macOS says so on a second line (request #211)."""
    return said.strip().startswith("FileVault is On.") and "in progress" not in said.lower()


def filevault_cmd() -> str:
    """Pure: as the clone's admin, with stdin = its password: turn FileVault on (headless, no reboot; the recovery key
    is thrown away with the VM) and print its status."""
    return "\n".join([
        "IFS= read -r pw",
        # encryption is background work that macOS slows down; nobody else uses this VM yet. Whether it helps here is not
        # known: the launcher log shows the percentage per tick.
        "sudo -n sysctl debug.lowpri_throttle_enabled=0 >/dev/null 2>&1",
        f"sudo -n fdesetup isactive >/dev/null 2>&1 || printf {shlex.quote(FV_PLIST_INPUT)} \"$pw\" | "
        "sudo -n fdesetup enable -inputplist >/dev/null 2>&1",
        "unset pw",
        FV_STATUS,
    ])


def filevault(pool: dict, v: dict, password: str, guest: Callable, sleep: Callable = time.sleep, tries: int = 6) -> bool:
    """Turn FileVault on in a clean VM and wait about a minute. True once the disk is encrypted, False while it still
    encrypts (later ticks look again). Raises TartError when it does not come on."""
    said = guest(pool, v, filevault_cmd(), input=password + "\n")
    for _ in range(tries):
        if encrypted(said) or not said.strip().startswith("FileVault is On."):
            break
        sleep(10)
        said = guest(pool, v, FV_STATUS, timeout=30)
    if not said.strip().startswith("FileVault is On."):
        raise TartError(f"FileVault did not come on: {' '.join(said.split())[:160]}")
    return encrypted(said)


def runner_agent(job_user: str = "job") -> str:
    """Pure: the launchd agent that runs the runner inside the job user's desktop session."""
    d = clean_runner_dir(job_user)
    # caffeinate: no sleep, no dark screen and so no lock while the job runs. The login keychain never locks itself.
    run = ('security set-keychain-settings; '
           'caffeinate -dims ./run.sh --jitconfig "$(cat .jit)"; rm -f .jit')
    return ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>'
            "<key>Label</key><string>shipops.runner</string>"
            f"<key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string><string>{run}</string></array>"
            f"<key>WorkingDirectory</key><string>{d}</string><key>RunAtLoad</key><true/>"
            "<key>LimitLoadToSessionType</key><string>Aqua</string><key>ProcessType</key><string>Interactive</string>"
            "<key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>"
            f"<key>StandardOutPath</key><string>{d}/runner.log</string>"
            f"<key>StandardErrorPath</key><string>{d}/runner.log</string></dict></plist>")


def clean_start_cmd(job_user: str = "job", src_dir: str = "~/actions-runner") -> str:
    """Pure: as the clone's admin (passwordless sudo), with stdin = the admin password, then the JIT config
    (base64), one per line: turn FileVault on with the admin password (headless, no reboot; the recovery key is
    thrown away with the VM), give `job_user` (a standard user, logged in on the desktop by desktop_login) its own copy
    of the runner and start the runner in that user's desktop session. Prints STARTED once the runner process is up, or
    FV-FAIL / USER-FAIL / DESKTOP-FAIL / RUNNER-FAIL with the end of its log.
    A failure exits 0 too: vm_exec drops the output of a command that does not. Nothing secret is on a command line."""
    u = shlex.quote(job_user)
    d = clean_runner_dir(job_user)
    return "\n".join([
        "IFS= read -r pw; IFS= read -r jit",
        "if ! sudo -n fdesetup isactive >/dev/null 2>&1; then",
        f"  printf {shlex.quote(FV_PLIST_INPUT)} \"$pw\" | sudo -n fdesetup enable -inputplist >/dev/null 2>&1",
        "fi",
        "unset pw",
        "fv=\"$(sudo -n fdesetup status 2>&1)\"",             # all of it: still encrypting is a second line
        "case \"$fv\" in *'in progress'*) echo FV-FAIL \"$fv\"; exit 0 ;; 'FileVault is On.'*) ;; *) echo FV-FAIL \"$fv\"; exit 0 ;; esac",
        f"uid=$(id -u {u} 2>/dev/null) || {{ echo USER-FAIL; exit 0; }}",
        f"dsmemberutil checkmembership -U {u} -G admin | grep -q 'is a member' && {{ echo USER-FAIL admin; exit 0; }}",
        "sudo -n launchctl print gui/$uid >/dev/null 2>&1 || { echo DESKTOP-FAIL; exit 0; }",
        f"sudo -n rm -rf {d} && sudo -n ditto {src_dir} {d} && sudo -n chown -R {u}:staff {d}",
        f"printf %s \"$jit\" | base64 -d | sudo -n -u {u} sh -c 'umask 077; cat > {d}/.jit'",
        f"printf %s {shlex.quote(runner_agent(job_user))} | sudo -n -u {u} sh -c 'umask 022; cat > {d}/runner.plist'",
        f"sudo -n launchctl bootstrap gui/$uid {d}/runner.plist 2>&1",
        # a runner that dies at once must say why, not look started (its VM is deleted with the log)
        "for i in 1 2 3 4 5 6 7 8 9 10; do sleep 2; sudo -n pgrep -f '[R]unner.Listener' >/dev/null && { echo STARTED; exit 0; }; done",
        f"echo RUNNER-FAIL; sudo -n tail -n 15 {d}/runner.log 2>&1",
    ])


def clean_start_input(admin_password: str, jit: str) -> str:
    import base64
    return admin_password + "\n" + base64.b64encode(jit.encode()).decode() + "\n"


def admin_password_name(pool_name: str) -> str:
    """The secret store key that holds a clean pool's admin password."""
    return f"TART_{re.sub(r'[^A-Z0-9]', '_', pool_name.upper())}_ADMIN_PASSWORD"


# --- a one-off trial in a throwaway clone (owner's word): can a pool VM run with FileVault on? ---------------------

FV_PLIST = ('<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>Username</key><string>admin</string>'
            '<key>Password</key><string>%s</string></dict></plist>')


# the public macOS images (cirruslabs) ship admin/admin; a template replaces that password with a random one that
# nobody keeps, and macOS refuses to reset a secure-token user's password without the old one
BASE_IMAGE_FIND = ("tart list 2>/dev/null | awk '$1==\"OCI\" || $1==\"oci\" {print $2}' | grep -m1 -E 'cirruslabs/macos'")


def fv_trial_script(template: str, name: str, from_image: bool = False) -> str:
    """Pure: one host script. Clone the template (NAT, no slot MAC: it never takes a job and the sweep ignores it, as
    it is not named launcher-*), boot it, give admin a random password that is never printed, turn FileVault on with
    it, add a standard user, check the VM still answers without a reboot, then delete the clone whatever happened.
    The recovery key fdesetup prints is filtered out (the VM is deleted anyway)."""
    q, t = shlex.quote(name), shlex.quote(template)
    return "\n".join([
        f"trap {shlex.quote(delete_cmd(name))} EXIT",
        *([f"img=$({BASE_IMAGE_FIND})", '[ -n "$img" ] || { echo TRIAL-FAIL no cached cirruslabs macOS image on this host; exit 1; }',
           'echo "base image: $img"', f'tart clone "$img" {q} || {{ echo TRIAL-FAIL clone; exit 1; }}']
          if from_image else [f"tart clone {t} {q} || {{ echo TRIAL-FAIL clone; exit 1; }}"]),
        run_cmd(name, network="nat"),
        f"up=; for i in $(seq 1 60); do tart exec {q} true >/dev/null 2>&1 && up=1 && break; sleep 5; done",
        '[ -n "$up" ] || { echo TRIAL-FAIL boot; exit 1; }',
        *(['pw=admin; echo "password: the base image default"'] if from_image else [
            'pw=$(openssl rand -hex 12)',
            f'tart exec {q} sudo dscl . -passwd /Users/admin "$pw" && echo "password: set (not shown)"']),
        f"echo '--- secure token'; tart exec {q} sudo sysadminctl -secureTokenStatus admin 2>&1 | tail -n 1",
        f"echo '--- fdesetup enable'; printf {shlex.quote(FV_PLIST)} \"$pw\" | "
        f"tart exec -i {q} sudo fdesetup enable -inputplist 2>&1 | grep -vi 'recovery key'",
        f"echo '--- fdesetup status'; tart exec {q} sudo fdesetup status 2>&1",
        f"echo '--- standard user'; tart exec {q} sudo sysadminctl -addUser job -password \"$(openssl rand -hex 12)\" 2>&1 | tail -n 1; "
        f"tart exec {q} sudo -u job id 2>&1; tart exec {q} dsmemberutil checkmembership -U job -G admin 2>&1",
        f"echo '--- still answering, no reboot'; tart exec {q} echo still-here 2>&1",
        "echo TRIAL-DONE",
    ])


def fv_trial(pool_name: str, pool: dict, reg, ssh: Callable = ssh_host, out: Callable = print,
             from_image: bool = False) -> bool:
    """Run fv_trial_script on a host with a free slot (Apple allows 2 VMs per Mac; the pool's own VMs count)."""
    h = pick_host(pool_name, pool, reg)
    if not h:
        out("no host has a free VM slot now (the pool's runners use them): try again when a job ends")
        return False
    name = f"fvtrial-{int(time.time())}"
    out(f"{h['host']}: throwaway VM {name} from " + ("the cached public base image" if from_image else pool["template"]))
    res = ssh(h, fv_trial_script(pool["template"], name, from_image=from_image), timeout=1800)
    out(res.strip())
    return "TRIAL-DONE" in res


def make_template(h: dict, pool: dict, image: str, name: str, pubkey: str, ssh: Callable = ssh_host,
                  out: Callable = print, password: str | None = None) -> bool:
    """Build the template on one host; on any failure the half-made VM is deleted. `password`: the admin password to
    keep (a clean pool's), sent on stdin, never on a command line."""
    for label, cmd in template_steps(image, name, pubkey, pool.get("network", "bridged"), pool.get("iface"),
                                     keep_password=bool(password)):
        try:
            kw = {"input": password + "\n"} if password and label == "prepare" else {}
            res = ssh(h, cmd, timeout=7200 if label == "clone" else 600, **kw)
        except Exception as exc:  # noqa: BLE001
            out(f"  {label}: FAILED {str(exc)[:300]}")
            if label in ("address", "prepare"):         # why the VM did not come up: tart's own output and its state
                try:
                    diag = ssh(h, f"tail -n 30 ~/tartpool/{name}.log 2>/dev/null; echo '--- agent'; "
                                  f"launchctl print gui/$(id -u)/tartpool.{name} 2>&1 | grep -E 'state|pid|last exit' ; "
                                  f"echo '--- tart list'; tart list 2>&1 | tail -n 5", timeout=60)
                    out("  boot log and state:\n    " + "\n    ".join(diag.strip().splitlines()[-40:]))
                except Exception:  # noqa: BLE001
                    pass
            try:
                ssh(h, delete_cmd(name))
            except Exception:  # noqa: BLE001
                pass
            return False
        if label == "boot" and "NO-GUI" in res:
            out(f"  boot: FAILED: {h['user']} has no GUI session on {h['host']}: log it in once on the Mac (user menu)")
            ssh(h, delete_cmd(name))
            return False
        if label == "boot" and "STARTED" not in res:
            out(f"  boot: FAILED ({res.strip()[:200]})")
            ssh(h, delete_cmd(name))
            return False
        if label == "prepare" and "TEMPLATE-OK" not in res:
            out(f"  prepare: FAILED ({res.strip()[-200:]})")
            ssh(h, delete_cmd(name))
            return False
        out(f"  {label}: ok" + (f" ({res.strip().splitlines()[-1]})" if label == "address" and res.strip() else ""))
    return True


def host_counts(pool_name: str, pool: dict, reg) -> dict[str, int]:
    """Live VMs per host of this pool's hosts, from EVERY pool on them: two tart pools on one Mac share its 2 VMs
    (Apple's licence) and its slot MACs."""
    counts = {h["host"]: 0 for h in pool.get("hosts") or []}
    for v in reg.vms(states=launcher.LIVE_STATES, limit=1000):
        if v.get("host") in counts:
            counts[v["host"]] += 1
    return counts


def free_mac(pool_name: str, h: dict, reg) -> str | None | bool:
    """The host's first slot MAC no live VM uses. False when the host has slots but all are taken; None when the host
    has no fixed slots (a random MAC, as tart gives)."""
    macs = h.get("macs") or []
    if not macs:
        return None
    used = {(v.get("info") or {}).get("mac") for v in reg.vms(states=launcher.LIVE_STATES, limit=1000) if v.get("host") == h["host"]}
    return next((m for m in macs if m not in used), False)


def pick_host(pool_name: str, pool: dict, reg) -> dict | None:
    """The host with a free slot and the fewest VMs, or None when the pool is full."""
    counts = host_counts(pool_name, pool, reg)
    free = [h for h in pool.get("hosts") or []
            if counts.get(h["host"], 0) < min(int(h.get("max_vms", launcher.TART_MAX_VMS)), launcher.TART_MAX_VMS)
            and free_mac(pool_name, h, reg) is not False]
    return min(free, key=lambda h: counts.get(h["host"], 0)) if free else None


def create(pool_name: str, pool: dict, reg, ssh: Callable = ssh_host, state: str = "warm",
           guest: Callable = vm_exec, password: str | None = None) -> int | None:
    """Clone and boot one VM on a free host; record it. Returns the VM id, or None when the pool is full. A clean pool
    needs its admin `password` for FileVault; its VM stays `cloning` until the disk is encrypted."""
    h = pick_host(pool_name, pool, reg)
    if not h:
        return None
    mac = free_mac(pool_name, h, reg)
    vid = reg.vm_add(pool_name, "pending", host=h["host"], state="cloning")
    name = vm_name(pool_name, vid)
    reg.vm_set(vid, name=name, info={"mac": mac} if mac else {})
    vm = pool.get("vm") or {}
    try:
        ssh(h, clone_cmd(pool["template"], name, vm.get("cpu"), vm.get("ram_gib")), timeout=1800)
        if mac and "MAC-OK" not in ssh(h, set_mac_cmd(name, mac)):
            raise TartError(f"could not give {name} the slot MAC {mac}")
        said = ssh(h, run_cmd(name, pool.get("network", "bridged"), pool.get("iface")))
        if "NO-GUI" in said:
            raise TartError(f"{h['user']} has no GUI session on {h['host']}: log it in once on the Mac")
        if "STARTED" not in said:
            raise TartError("tart run did not start")
        ip = ssh(h, ip_cmd(name, pool.get("network", "bridged")), timeout=240).strip().splitlines()[-1:]
        if not ip:
            raise TartError("no address")
        if pool.get("filevault") and pool.get("job_user"):  # a clean pool: its user must be on the desktop
            if not password:
                raise TartError("no admin password for FileVault: make the pool's template again")
            v = {"name": name, "host": h["host"], "info": {"ip": ip[0]}}
            desktop_login(pool, v, guest)                   # first: FileVault ends automatic login
            if not filevault(pool, v, password, guest):
                state = "cloning"
        reg.vm_set(vid, state=state, info={"ip": ip[0], **({"mac": mac} if mac else {}),
                                           **({"encrypting": True} if state == "cloning" else {})})
        reg.audit("launcher", "vm-created", None, pool=pool_name, vm=name, host=h["host"])
        return vid
    except Exception as exc:  # noqa: BLE001 - never leave a half-made VM behind
        try:
            ssh(h, delete_cmd(name))
        except Exception:  # noqa: BLE001
            pass
        reg.vm_set(vid, state="failed", info={"error": str(exc)[:300]})
        reg.audit("launcher", "vm-failed", None, pool=pool_name, vm=name, error=str(exc)[:200])
        return None


def destroy(pool: dict, v: dict, reg, ssh: Callable = ssh_host) -> None:
    h = next((x for x in pool.get("hosts") or [] if x["host"] == v["host"]), None)
    reg.vm_set(v["id"], state="destroying")
    if h:
        ssh(h, delete_cmd(v["name"]))
    reg.vm_set(v["id"], state="gone")
    reg.audit("launcher", "vm-destroyed", None, pool=v["pool"], vm=v["name"])


def sweep(pool_name: str, pool: dict, reg, ssh: Callable = ssh_host, now: float | None = None) -> list[str]:
    """Delete tart VMs ShipOps has no live record of; close records whose VM is gone; recycle old warm VMs."""
    now = now if now is not None else time.time()
    done = []
    live = {v["name"]: v for v in reg.vms(pool=pool_name, states=launcher.LIVE_STATES)}
    for h in pool.get("hosts") or []:
        try:
            names = parse_list(ssh(h, LIST_CMD))
        except Exception:  # noqa: BLE001 - host down: nothing to sweep there now
            continue
        for n in names:
            if re.fullmatch(rf"{PREFIX}{re.escape(pool_name)}-\d+", n) and n not in live:
                ssh(h, delete_cmd(n))
                done.append(f"deleted leftover {n} on {h['host']}")
        for v in [v for v in live.values() if v["host"] == h["host"]]:
            if v["state"] in ("warm", "running", "held", "preparing") and v["name"] not in names:
                reg.vm_set(v["id"], state="gone")
                done.append(f"{v['name']} is gone")
            elif v["state"] == "warm" and now - float(v["created"]) > WARM_MAX_AGE:
                destroy(pool, v, reg, ssh)
                done.append(f"recycled warm {v['name']}")
    return done


def encrypting(pool_name: str, pool: dict, reg, ssh: Callable = ssh_host, guest: Callable = vm_exec,
               now: float | None = None) -> list[str]:
    """Clean VMs that were still encrypting: offer the finished ones to jobs, throw away one that takes too long."""
    now = now if now is not None else time.time()
    done = []
    for v in reg.vms(pool=pool_name, states=("cloning",)):
        info = v.get("info") or {}
        if not info.get("encrypting"):
            continue
        try:
            said = guest(pool, v, FV_STATUS, timeout=30)
        except Exception as exc:  # noqa: BLE001 - asked again on the next tick
            said = str(exc)
        age = int(now - float(v["created"]))
        said = said.strip()
        if encrypted(said):
            reg.vm_set(v["id"], state="warm", info={**info, "encrypting": False})
            done.append(f"{v['name']} finished encrypting, {age // 60} min after it was made")
        elif age > FV_MAX:
            reg.audit("launcher", "vm-failed", None, pool=pool_name, vm=v["name"], error=f"still encrypting: {said[:160]}")
            destroy(pool, v, reg, ssh)
            done.append(f"{v['name']} still encrypting after {age // 60} min; destroyed")
        else:
            done.append(f"{v['name']} is encrypting, {age // 60} min: {' '.join(said.split())[:120]}")
    return done


def tick(pool_name: str, pool: dict, reg, ssh: Callable = ssh_host, out: Callable = print, demand: int = 0,
         password: str | None = None, guest: Callable = vm_exec) -> None:
    for line in sweep(pool_name, pool, reg, ssh):
        out(f"launcher  {pool_name}: {line}")
    for line in encrypting(pool_name, pool, reg, ssh, guest):
        out(f"launcher  {pool_name}: {line}")
    want = max(int(pool.get("warm", 1)), launcher.on_demand(pool, reg, pool_name, demand))   # queued jobs start VMs
    warm = [v for v in reg.vms(pool=pool_name, states=("warm", "cloning"))]
    for _ in range(max(0, want - len(warm))):
        vid = create(pool_name, pool, reg, ssh, guest=guest, password=password)
        if vid is None:
            break
        ready = any(v["id"] == vid for v in reg.vms(pool=pool_name, states=("warm",)))
        out(f"launcher  {pool_name}: warm VM #{vid} ready" if ready else f"launcher  {pool_name}: VM #{vid} is up, still encrypting")
