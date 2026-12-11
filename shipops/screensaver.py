"""The War Room screensaver as one download: GET /screensaver/install.sh on the dashboard returns a self-contained
installer (the launcher + install.sh from shipops/screensaver/) with this dashboard's address filled in, so the owner
runs `bash shipops-screensaver-install.sh` on their laptop. Re-run to update; `... --uninstall` to remove."""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent / "screensaver"
URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")
EOF_MARK = "SHIPOPS_SCREENSAVER_EOF"


def base_url(public_url: str | None, headers: dict, scheme: str, host: str) -> str | None:
    """Pure: the dashboard's address as the laptop sees it: dashboard.public_url, else the proxy's forwarded
    host/proto, else the request's own. None when it does not look like a plain origin (never trust odd input)."""
    if public_url:
        url = public_url.rstrip("/")
    else:
        h = (headers.get("x-forwarded-host") or host or "").split(",")[0].strip()
        p = (headers.get("x-forwarded-proto") or scheme or "https").split(",")[0].strip()
        url = f"{p}://{h}"
    return url if URL_RE.match(url) else None


KEY_RE = re.compile(r"^ssk_[A-Za-z0-9_-]{43}$")


def bundle(url: str, key: str | None = None) -> str:
    """Pure: the single-file installer. Unit-tested (it is run against a temporary HOME). With a screensaver key, url
    is the screensaver listener's address and the laptop never signs in."""
    if not URL_RE.match(url):
        raise ValueError("bad dashboard address")
    if key is not None and not KEY_RE.match(key):
        raise ValueError("bad screensaver key")
    launcher = (HERE / "shipops-screensaver").read_text()
    installer = (HERE / "install.sh").read_text()
    if EOF_MARK in launcher or EOF_MARK in installer:
        raise ValueError("heredoc marker inside a bundled file")
    return f"""#!/usr/bin/env bash
# ShipOps War Room screensaver installer for Hyprland (Omarchy), downloaded from {url}
#   bash shipops-screensaver-install.sh               install or update
#   bash shipops-screensaver-install.sh --uninstall   remove (hypridle.conf restored from its backup)
set -euo pipefail
D=$(mktemp -d); trap 'rm -rf "$D"' EXIT
cat > "$D/shipops-screensaver" <<'{EOF_MARK}'
{launcher.rstrip()}
{EOF_MARK}
cat > "$D/install.sh" <<'{EOF_MARK}'
{installer.rstrip()}
{EOF_MARK}
chmod +x "$D/shipops-screensaver" "$D/install.sh"
if [ "${{1:-}}" = "--uninstall" ]; then bash "$D/install.sh" --uninstall; else bash "$D/install.sh" {url}{" " + key if key else ""}; fi
"""
