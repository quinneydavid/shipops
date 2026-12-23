"""App builds (docs/plans/app-builds.md), phase 1: personal Android signing.

project.yaml:
  apps:
    - {platform: android, name: Satmux, package: com.example.satmux, account: personal, deliver: [releases]}

`shipops apps keystore <project> [--yes]` (on the owner's word): for each Android app whose account is personal, a
signing (upload) key is generated ONCE: RSA 4096, a self-signed certificate valid ~27 years, packed as a PKCS12
keystore. It goes into the project's Vault path (only keys that are missing are added; an existing key is never
replaced), and the owner gets one task: register the package name with the certificate's SHA-256 fingerprint in his
verified Android developer account. Work apps never come here (their keys stay in the work organisation).

Vault keys per app (KEY = the package, upper-cased, dots -> _):
  ANDROID_<KEY>_KEYSTORE_B64, ANDROID_<KEY>_KEYSTORE_PASSWORD, ANDROID_<KEY>_KEY_ALIAS, ANDROID_<KEY>_CERT_SHA256
"""
from __future__ import annotations

import base64
import re
import secrets as pysecrets
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

import yaml

PLATFORMS = ("macos", "ios", "android")
DELIVER = {"macos": {"notarized-dmg", "testflight", "releases", "app-store"}, "ios": {"testflight", "app-store"},
           "android": {"releases", "play"}}
PACKAGE_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
WORK = "work"


def parse(project_yaml: str | None) -> tuple[list[dict], list[str]]:
    """Pure: the valid `apps:` entries and the problems (bad entries are left out)."""
    try:
        raw = (yaml.safe_load(project_yaml or "") or {}).get("apps") or []
    except (yaml.YAMLError, AttributeError):
        return [], ["project.yaml is not valid YAML"]
    if not isinstance(raw, list):
        return [], ["apps: a list of {platform, name, bundle_id|package, account, deliver}"]
    out, probs = [], []
    for a in raw:
        if not isinstance(a, dict) or a.get("platform") not in PLATFORMS or not a.get("name"):
            probs.append("apps: each entry needs platform (macos|ios|android) and name")
            continue
        ident = a.get("package") if a["platform"] == "android" else a.get("bundle_id")
        if not ident or not PACKAGE_RE.match(str(ident)):
            probs.append(f"app {a['name']} ({a['platform']}): " + ("package" if a["platform"] == "android" else "bundle_id")
                         + " like com.example.app")
            continue
        bad = set(a.get("deliver") or []) - DELIVER[a["platform"]]
        if bad:
            probs.append(f"app {a['name']} ({a['platform']}): deliver one of {', '.join(sorted(DELIVER[a['platform']]))}")
            continue
        out.append({"platform": a["platform"], "name": str(a["name"]), "id": str(ident),
                    "account": str(a.get("account") or "personal"), "deliver": list(a.get("deliver") or [])})
    return out, probs


def key_prefix(package: str) -> str:
    return "ANDROID_" + re.sub(r"[^A-Z0-9]", "_", package.upper())


def keystore(name: str, package: str, alias: str = "upload", run: Callable = subprocess.run) -> dict[str, str]:
    """A new signing key as Vault values (never written anywhere but a private temp dir, removed at once)."""
    pw = pysecrets.token_urlsafe(24)
    p = key_prefix(package)
    with tempfile.TemporaryDirectory(prefix="shipops-ks-") as d:
        dd = Path(d)
        (dd / "pw").write_text(pw)
        subj = "/CN=" + re.sub(r"[^A-Za-z0-9 .-]", "", name)[:60] + "/O=" + package
        for cmd in (["openssl", "req", "-x509", "-newkey", "rsa:4096", "-nodes", "-keyout", str(dd / "k.pem"),
                     "-out", str(dd / "c.pem"), "-days", "10000", "-subj", subj, "-sha256"],
                    ["openssl", "pkcs12", "-export", "-inkey", str(dd / "k.pem"), "-in", str(dd / "c.pem"), "-name", alias,
                     "-out", str(dd / "ks.p12"), "-passout", f"file:{dd / 'pw'}"]):
            r = run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode:
                raise RuntimeError(f"openssl failed: {(r.stderr or '').strip()[:200]}")
        fp = run(["openssl", "x509", "-in", str(dd / "c.pem"), "-noout", "-fingerprint", "-sha256"],
                 capture_output=True, text=True, timeout=60).stdout.strip().split("=", 1)[-1]
        ks = base64.b64encode((dd / "ks.p12").read_bytes()).decode()
    return {f"{p}_KEYSTORE_B64": ks, f"{p}_KEYSTORE_PASSWORD": pw, f"{p}_KEY_ALIAS": alias, f"{p}_CERT_SHA256": fp}


def owner_task(app: dict, fingerprint: str) -> tuple[str, str]:
    """Pure: (what, change) for the owner's one task per Android app."""
    what = f"Register Android app {app['name']} ({app['id']}) in your verified Android developer account"
    change = (f"Android Developer Console > your developer account > register an app (package name ownership):\n"
              f"  package name: {app['id']}\n  signing certificate SHA-256: {fingerprint}\n"
              f"Then mark this request done.")
    return what, change
