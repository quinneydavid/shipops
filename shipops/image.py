"""Golden image: fresh, patched, scanned, smoke-tested. VM creation refuses anything stale or failing.

Nightly `shipops image build --yes`:
  1. builder VM from the verified Ubuntu cloud image (the base image record is Tofu-managed and fetched by URL)
  2. cloud-init: full upgrade + the common toolchain (image.packages + image.tools, from settings) + Claude Code +
     OpenCode + Paseo + trivy
  3. CVE scan on the builder (trivy rootfs, fixable CRITICAL/HIGH only)
  4. clean (cloud-init clean, machine-id, logs, ssh host keys), shut down, snapshot the disk -> shipops-golden-YYYYMMDD
  5. smoke test: a throwaway VM from the new image must boot, take cloud-init, answer SSH, run `claude --version` and
     every tool's version check (a broken tool fails the image)
  6. keep the newest N images, delete older; record everything in the registry
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

PREFIX = "shipops-golden-"

# Ubuntu packages every project VM gets (settings image.packages replaces this list; the Settings page edits it)
DEFAULT_PACKAGES = ["git", "tmux", "fzf", "curl", "wget", "jq", "ripgrep", "fd-find", "unzip", "zip", "make", "build-essential",
                    "python3-pip", "python3-venv", "sqlite3", "postgresql-client", "shellcheck", "ca-certificates", "gnupg",
                    "unattended-upgrades"]

# Common tools from their vendors (settings image.tools picks which; all on by default). Each: install commands for
# the builder (root) and a version check for the smoke test (as the dev user).
TOOLS = {
    "docker": {"label": "Docker (engine, compose, buildx)", "check": "docker --version && docker compose version", "install": [
        "install -m 0755 -d /etc/apt/keyrings && curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc && chmod a+r /etc/apt/keyrings/docker.asc",
        'echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list',
        "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin",
        "usermod -aG docker dev && systemctl enable docker"]},
    "gh": {"label": "GitHub CLI (gh)", "check": "/usr/bin/gh --version", "install": [
        "mkdir -p -m 755 /etc/apt/keyrings && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli-archive-keyring.gpg && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg",
        'echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list',
        "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gh"]},
    "node": {"label": "Node.js LTS (with pnpm/yarn via corepack)", "check": "node --version && npm --version", "install": [
        "curl -fsSL https://deb.nodesource.com/setup_lts.x | bash - && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nodejs",
        "corepack enable || true"]},
    "uv": {"label": "uv (Python packages and versions)", "check": "uv --version", "install": [
        "curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin INSTALLER_NO_MODIFY_PATH=1 sh"]},
    "yq": {"label": "yq (YAML)", "check": "yq --version", "install": [
        'curl -fsSL "https://github.com/mikefarah/yq/releases/latest/download/yq_linux_$(dpkg --print-architecture)" -o /usr/local/bin/yq && chmod 755 /usr/local/bin/yq']},
    "gitleaks": {"label": "gitleaks (secret scan)", "check": "gitleaks version", "install": [
        'v=$(curl -fsSL https://api.github.com/repos/gitleaks/gitleaks/releases/latest | jq -r .tag_name | sed s/^v//) && '
        'curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${v}/gitleaks_${v}_linux_x64.tar.gz" | tar -xz -C /usr/local/bin gitleaks']},
    "trufflehog": {"label": "trufflehog (secret scan)", "check": "trufflehog --version", "install": [
        "curl -sSfL https://raw.githubusercontent.com/trufflesecurity/trufflehog/main/scripts/install.sh | sh -s -- -b /usr/local/bin"]},
}


def packages(settings=None) -> list[str]:
    got = settings.get("image.packages") if settings else None
    return sorted(set(got or DEFAULT_PACKAGES))


def tools(settings=None) -> list[str]:
    got = settings.get("image.tools") if settings else None
    return [t for t in (got if got is not None else list(TOOLS)) if t in TOOLS]


def runcmd(settings=None) -> list[str]:
    return [c for t in tools(settings) for c in TOOLS[t]["install"]] + BUILDER_RUNCMD


def smoke_cmd(settings=None) -> str:
    """One shell line for the smoke VM: the agent plus every tool's check; prints FAIL:<tool> for each broken one."""
    parts = ["(~/.local/bin/claude --version || claude --version) >/dev/null 2>&1 || echo FAIL:claude"]
    parts += [f"({TOOLS[t]['check']}) >/dev/null 2>&1 || echo FAIL:{t}" for t in tools(settings)]
    return "; ".join(parts) + "; echo SMOKE-DONE"


BUILDER_PACKAGES = DEFAULT_PACKAGES   # kept for callers that do not pass settings

BUILDER_RUNCMD = [
    "curl -fsSL https://claude.ai/install.sh | su - dev -c bash",
    "ln -sf /home/dev/.local/bin/claude /usr/local/bin/claude",   # on PATH for tmux windows and non-login ssh too
    "su - dev -c 'curl -fsSL https://opencode.ai/install | bash' || true",
    "npm install -g @getpaseo/cli || true",
    "curl -sfL https://raw.githubusercontent.com/aquasecurity/trivy/main/contrib/install.sh | sh -s -- -b /usr/local/bin",
]

# guest tools (NGT) from the ISO Prism inserted (shipops never downloads it): install, then check the agent runs
NGT_INSTALL_CMD = ("d=$(blkid -L NUTANIX_TOOLS 2>/dev/null); [ -n \"$d\" ] || { echo NGT-NO-ISO; exit 0; }; "
                   "sudo mkdir -p /mnt/ngt && sudo mount -o ro \"$d\" /mnt/ngt && "
                   "sudo python3 /mnt/ngt/installer/linux/install_ngt.py >/tmp/ngt-install.log 2>&1; rc=$?; "
                   "sudo umount /mnt/ngt; tail -n 3 /tmp/ngt-install.log; "
                   "systemctl is-active --quiet ngt_guest_agent && echo NGT-OK || echo NGT-FAIL rc=$rc")
# the image must not carry the builder's NGT identity: each VM gets its own config ISO from Prism
NGT_FORGET = ("sudo systemctl stop ngt_guest_agent 2>/dev/null; "
              "sudo rm -f /usr/local/nutanix/ngt/config/ca-cert.pem /usr/local/nutanix/ngt/config/client-cert.pem "
              "/usr/local/nutanix/ngt/config/client-key.pem; true")
# on a VM from the image after Prism inserted its config ISO: the agent picks it up on restart
NGT_CONFIGURE_CMD = ("sudo systemctl restart ngt_guest_agent 2>/dev/null; sleep 20; "
                     "systemctl is-active --quiet ngt_guest_agent && echo NGT-OK || echo NGT-FAIL")


def has_ngt(img: dict | None) -> bool:
    """Pure: was this golden image built with working guest tools?"""
    d = (img or {}).get("detail") or {}
    if isinstance(d, str):                                  # the registry keeps it as JSON text
        try:
            d = json.loads(d)
        except ValueError:
            return False
    return isinstance(d, dict) and d.get("ngt") == "ok"


def ngt_result(out: str) -> str:
    """Pure: ok / no-iso / failed from an NGT command's output."""
    return "ok" if "NGT-OK" in out else "no-iso" if "NGT-NO-ISO" in out else "failed"


CLEAN_SCRIPT = ("sudo cloud-init clean --logs --seed && sudo rm -f /etc/ssh/ssh_host_* && "
                "sudo truncate -s 0 /etc/machine-id && sudo rm -rf /home/dev/.cache /home/dev/.bash_history "
                "/var/lib/shipops/scan.json && sudo sync")

SCAN_CMD = ("sudo trivy rootfs / --scanners vuln --severity CRITICAL,HIGH --ignore-unfixed --quiet --format json "
            "--skip-dirs /proc,/sys,/dev,/run 2>/dev/null")


@dataclass
class Gate:
    ok: bool
    image: dict | None
    reason: str


def image_name(day: str) -> str:
    return f"{PREFIX}{day}"


def summarize_scan(trivy_json: str) -> dict[str, int]:
    """Pure: count fixable CRITICAL/HIGH findings from trivy JSON. Unit-tested.

    critical/high = operating-system packages (Ubuntu): we can always fix these (upgrade, reboot, purge old kernels),
    so the gate blocks on them. app_critical/app_high = libraries bundled inside third-party tools (npm modules, Go
    binaries): only an upstream release fixes those, so they are recorded and shown, not blocking.
    """
    data = json.loads(trivy_json or "{}")
    counts = {("os", "CRITICAL"): 0, ("os", "HIGH"): 0, ("app", "CRITICAL"): 0, ("app", "HIGH"): 0}
    for result in data.get("Results") or []:
        kind = "os" if result.get("Class") == "os-pkgs" else "app"
        for v in result.get("Vulnerabilities") or []:
            sev = v.get("Severity")
            if (kind, sev) in counts and v.get("FixedVersion"):
                counts[(kind, sev)] += 1
    return {"critical": counts[("os", "CRITICAL")], "high": counts[("os", "HIGH")],
            "app_critical": counts[("app", "CRITICAL")], "app_high": counts[("app", "HIGH")]}


# after cloud-init: take every update, boot the new kernel, then purge the old kernels (a running kernel can't be
# removed, and an old kernel left behind carries thousands of fixed CVEs)
UPGRADE_CMD = "sudo DEBIAN_FRONTEND=noninteractive apt-get -y -q update && sudo DEBIAN_FRONTEND=noninteractive apt-get -y -q full-upgrade"
PURGE_CMD = ("sudo DEBIAN_FRONTEND=noninteractive apt-get -y -q autoremove --purge && "
             "for p in $(dpkg-query -W -f='${db:Status-Abbrev} ${Package}\\n' 'linux-*' | awk '$1==\"ii\"{print $2}' | grep -E -- '-[0-9]+\\.[0-9]+\\.[0-9]+-[0-9]+' | grep -v -- \"$(uname -r | sed 's/-generic$//')\"); do "
             "sudo DEBIAN_FRONTEND=noninteractive apt-get -y -q purge \"$p\"; done; sudo apt-get -q clean; uname -r")


def gate(images: list[dict], now: float | None = None, max_age_days: int = 7,
         max_critical: int = 0, max_high: int = 0) -> Gate:
    """Pure: may a VM be created from the newest passing golden image? Unit-tested.

    images: registry rows {name, ext_id, created, critical, high, smoke_ok}.
    """
    now = now or time.time()
    # only a finished build counts: state must be "ready" (a re-used row must never pass on an old smoke result)
    passing = [i for i in images if i.get("state") == "ready" and i.get("ext_id") and i.get("smoke_ok")
               and (i.get("critical") if i.get("critical") is not None else 99) <= max_critical
               and (i.get("high") if i.get("high") is not None else 99) <= max_high]
    if not passing:
        newest = max(images, key=lambda i: i["created"], default=None)
        why = "no golden image yet" if not newest else (
            f"newest image {newest['name']} failed: smoke={'ok' if newest.get('smoke_ok') else 'failed'}, "
            f"critical={newest.get('critical')}, high={newest.get('high')}")
        return Gate(False, None, why + " - run `shipops image build --yes`")
    best = max(passing, key=lambda i: i["created"])
    age_days = (now - best["created"]) / 86400
    if age_days > max_age_days:
        return Gate(False, best, f"newest passing image {best['name']} is {age_days:.0f} days old "
                                 f"(limit {max_age_days}) - rebuild first")
    return Gate(True, best, f"{best['name']} ({age_days:.1f} d old, 0 fixable critical/high, smoke ok)")


def to_delete(images: list[dict], keep: int = 3) -> list[dict]:
    """Pure: images beyond the newest `keep` (by creation). Unit-tested."""
    ordered = sorted(images, key=lambda i: i["created"], reverse=True)
    return ordered[keep:]
