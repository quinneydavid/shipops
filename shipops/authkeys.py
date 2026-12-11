"""The owner's public keys (settings `access.owner_ssh_keys`) on every project VM.

New VMs get them from cloud-init. `shipops sync-keys [<project>]` adds the ones a VM is missing to its user's
~/.ssh/authorized_keys (adopt-vm runs it too): lines are only ever added, never changed or removed, and a key counts as
present when its type and base64 match, whatever options or comment the existing line has. Lines may carry
authorized_keys options before the key type (e.g. `from="192.0.2.5",no-agent-forwarding ssh-ed25519 AAAA... note`).
"""
from __future__ import annotations

import json
import shlex
import time
from typing import Any, Callable

# Runs here (tested) and on the VMs (sync-keys sends this source to python3 there), so both agree.
VM_SRC = r'''
import re

KEY_TYPES = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
             "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com")
_B64 = re.compile(r"^[A-Za-z0-9+/]+={0,3}$")
_OPTS = re.compile(r'^(?:[A-Za-z0-9-]+(?:="(?:[^"\\]|\\.)*")?)(?:,[A-Za-z0-9-]+(?:="(?:[^"\\]|\\.)*")?)*$')
MARK = "# added by shipops (access.owner_ssh_keys)"


def split_options(line):
    """(options, rest): the authorized_keys options before the key type (quotes may hold spaces), else ("", line)."""
    first = line.split(None, 1)[0] if line.split() else ""
    if first in KEY_TYPES:
        return "", line
    q = False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and q:
            i += 2
            continue
        if c == '"':
            q = not q
        elif c in " \t" and not q:
            return line[:i], line[i:].lstrip()
        i += 1
    return line, ""


def parse(line):
    """(options, type, base64, comment) for an authorized_keys line holding one public key, else None."""
    if not isinstance(line, str) or "\n" in line or "\r" in line or "\0" in line or "PRIVATE KEY" in line:
        return None
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    opts, rest = split_options(line)
    if opts and not _OPTS.match(opts):
        return None
    parts = rest.split(None, 2)
    if len(parts) < 2 or parts[0] not in KEY_TYPES or not _B64.match(parts[1]):
        return None
    return opts, parts[0], parts[1], parts[2] if len(parts) > 2 else ""


def identity(line):
    p = parse(line)
    return (p[1], p[2]) if p else None


def missing(existing, wanted):
    """The wanted lines whose key (type + base64) is not in the existing authorized_keys text, in order, once each."""
    have = {identity(x) for x in (existing or "").splitlines()} - {None}
    out = []
    for w in wanted:
        k = identity(w)
        if k and k not in have:
            have.add(k)
            out.append(w.strip())
    return out


def merged(existing, wanted):
    """The authorized_keys text with the missing lines appended under MARK (existing lines untouched)."""
    add = missing(existing, wanted)
    if not add:
        return existing or ""
    out = existing or ""
    if out and not out.endswith("\n"):
        out += "\n"
    return out + MARK + "\n" + "".join(x + "\n" for x in add)
'''

_ns: dict[str, Any] = {}
exec(VM_SRC, _ns)            # noqa: S102 - our own source, shared with the VMs
parse: Callable[[str], tuple[str, str, str, str] | None] = _ns["parse"]
missing: Callable[[str, list[str]], list[str]] = _ns["missing"]
merged: Callable[[str, list[str]], str] = _ns["merged"]
MARK: str = _ns["MARK"]


def is_public_key(line: str) -> bool:
    """Pure: one public key line, options allowed before the key type; private keys, newlines and junk are refused."""
    return parse(line) is not None


def owner_keys(settings) -> list[str]:
    """The valid lines of access.owner_ssh_keys (a single string counts as one line)."""
    v = settings.get("access.owner_ssh_keys") or []
    return [str(x).strip() for x in ([v] if isinstance(v, str) else v) if is_public_key(str(x).strip())]


def script(keys_: list[str]) -> str:
    """Pure: shell for the VM: append the missing keys to ~/.ssh/authorized_keys (python3 is on every VM), print
    SHIPOPS-KEYS-OK <number added>."""
    run = VM_SRC + (
        "\nimport os, json, sys\n"
        "d = os.path.expanduser('~/.ssh'); os.makedirs(d, mode=0o700, exist_ok=True)\n"
        "p = os.path.join(d, 'authorized_keys')\n"
        "try:\n    cur = open(p).read()\nexcept FileNotFoundError:\n    cur = ''\n"
        "want = json.loads(sys.argv[1]); add = missing(cur, want)\n"
        "if add:\n"
        "    tmp = p + '.shipops-tmp'\n"
        "    with open(tmp, 'w') as f:\n        f.write(merged(cur, want))\n"
        "    os.chmod(tmp, 0o600); os.replace(tmp, p)\n"
        "print('SHIPOPS-KEYS-OK', len(add))\n")
    return f"python3 -c {shlex.quote(run)} {shlex.quote(json.dumps(keys_))}"


SKIP_STATES = {"retired", "imported", "idea", "cold", "stopped"}     # off or no VM: run again once it is up


def targets(reg, names: list[str] | None = None) -> list[dict]:
    """Projects with a VM ShipOps reaches over SSH (created, adopted or on the host), optionally only the named ones."""
    out = []
    for p in reg.all():
        x = p.get("extra") or {}
        if names and p["name"] not in names:
            continue
        if p.get("state") in SKIP_STATES or not p.get("ip") or \
                not (p.get("vm_ext_id") or x.get("adopted") or x.get("runs_on_host")):
            continue
        out.append(p)
    return out


def sync(settings, reg, names: list[str] | None = None, dry_run: bool = False, ssh: Callable | None = None,
         out=print) -> list[dict[str, Any]]:
    """Add the missing owner keys on each target VM. One VM failing never stops the others."""
    from . import session
    ssh = ssh or session.ssh
    want = owner_keys(settings)
    results: list[dict[str, Any]] = []
    if not want:
        out("  access.owner_ssh_keys is empty: nothing to add")
        return results
    body = script(want)
    for p in targets(reg, names):
        name = p["name"]
        if dry_run:
            results.append({"name": name, "ok": True, "detail": f"would check {len(want)} key(s)"})
            continue
        try:
            res = ssh(name, body, timeout=60, check=False)
            line = next((x for x in res.splitlines() if x.startswith("SHIPOPS-KEYS-OK")), None)
            ok = line is not None
            added = int(line.split()[1]) if ok and len(line.split()) > 1 else 0
            if ok:
                reg.update(name, extra={"owner_keys": {"at": time.time(), "count": len(want)}})
            reg.audit("sync-keys", "pushed" if ok else "push-failed", name, added=added)
            results.append({"name": name, "ok": ok,
                            "detail": (f"{added} key(s) added" if added else "all keys present") if ok
                            else (res.strip()[-160:] or "no answer")})
        except Exception as exc:  # noqa: BLE001
            results.append({"name": name, "ok": False, "detail": str(exc)[:160]})
    for r in results:
        out(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['name']:20} {r['detail']}")
    return results
