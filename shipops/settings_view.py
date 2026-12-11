"""Read-only system view for the dashboard's Settings tab: the effective settings (secret references shown as
references, anything that looks like a value under a secret-ish key masked), ShipOps' timers, golden images and the
doctor checks (cached, refreshed in the background; doctor only reads).
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

SECRET_KEY = re.compile(r"(pass(word)?|secret|token|api_?key|private_?key|credential)", re.I)
REF = re.compile(r"^(vault|env|file):")
DOCTOR_TTL = 600            # seconds a doctor run stays fresh
DOCTOR_MIN_GAP = 60         # never more than one run a minute, whatever the page asks


def masked(node: Any, key: str = "") -> Any:
    """Pure: settings with secret values hidden. References (vault:/env:/file:) are not secrets and stay readable,
    so the page shows WHERE a secret comes from, never what it is; so are file paths (token_file). Unit-tested."""
    if isinstance(node, dict):
        return {k: masked(v, k) for k, v in node.items()}
    if isinstance(node, list):
        return [masked(v, key) for v in node]
    if isinstance(node, str) and SECRET_KEY.search(key) and not REF.match(node) and not node.startswith(("/", "~/")):
        return "(hidden)"
    return node


def timers(settings=None) -> list[dict]:
    """The scheduled jobs and their last result. host.scheduler: systemd (user timers, default) or kubernetes
    (CronJobs in host.namespace, read with the pod's own service account)."""
    if settings is not None and settings.get("host.scheduler") == "kubernetes":
        return cronjobs(settings)
    try:
        raw = subprocess.run(["systemctl", "--user", "list-timers", "--all", "-o", "json"], capture_output=True,
                             text=True, timeout=10).stdout
        rows = json.loads(raw or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    out = []
    for t in rows:
        unit = t.get("unit", "")
        if not unit.startswith("shipops-"):
            continue
        svc = t.get("activates") or unit.replace(".timer", ".service")
        try:
            result = subprocess.run(["systemctl", "--user", "show", svc, "-p", "Result", "--value"], capture_output=True,
                                    text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            result = ""
        us = lambda v: (v / 1e6) if isinstance(v, (int, float)) and v > 0 else None
        out.append({"name": unit.removeprefix("shipops-").removesuffix(".timer"), "next": us(t.get("next")),
                    "last": us(t.get("last")), "result": result or None})
    return sorted(out, key=lambda r: r["next"] or 9e18)


def cronjob_rows(doc: dict, prefix: str = "shipops-") -> list[dict]:
    """Pure: `kubectl get cronjobs -o json` -> timer rows (next is not in the API: left empty). Unit-tested."""
    from datetime import datetime

    def ts(v):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp() if v else None
        except ValueError:
            return None
    out = []
    for cj in doc.get("items") or []:
        name = (cj.get("metadata") or {}).get("name", "")
        if not name.startswith(prefix):
            continue
        st = cj.get("status") or {}
        last, ok = ts(st.get("lastScheduleTime")), ts(st.get("lastSuccessfulTime"))
        result = None if last is None else ("running" if st.get("active") else
                                           "success" if ok is not None and ok >= last else "failed")
        out.append({"name": name.removeprefix(prefix), "next": None, "last": last, "result": result,
                    "schedule": (cj.get("spec") or {}).get("schedule")})
    return sorted(out, key=lambda r: r["name"])


def cronjobs(settings) -> list[dict]:
    ns = settings.get("host.namespace", "shipops")
    try:
        # no --request-timeout: any client override makes kubectl skip the in-cluster config and dial localhost:8080
        # (18 Nov, first run on core: doctor "no shipops-* CronJobs visible"). subprocess' timeout bounds the call.
        raw = subprocess.run(["kubectl", "get", "cronjobs", "-n", ns, "-o", "json"],
                             capture_output=True, text=True, timeout=15).stdout
        return cronjob_rows(json.loads(raw or "{}"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def version() -> str | None:
    import os
    if os.environ.get("SHIPOPS_VERSION"):           # set at image build time (no .git inside the container)
        return os.environ["SHIPOPS_VERSION"]
    root = Path(__file__).resolve().parent.parent
    try:
        return subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%h %cs"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


class DoctorCache:
    """Runs `doctor` in a background thread; the page always gets the last result at once (never waits on Prism/SSH)."""

    def __init__(self, runner):
        self._runner, self._lock = runner, threading.Lock()
        self.results: list[dict] | None = None
        self.at: float | None = None
        self.running = False
        self._started = 0.0

    def snapshot(self, refresh: bool = False) -> dict:
        now = time.time()
        stale = self.at is None or now - self.at > DOCTOR_TTL
        if (stale or refresh) and not self.running and now - self._started > DOCTOR_MIN_GAP:
            self._start()
        return {"checks": self.results, "at": self.at, "running": self.running}

    def _start(self) -> None:
        with self._lock:
            if self.running:
                return
            self.running, self._started = True, time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            self.results = [{"name": r.name, "ok": r.ok, "detail": r.detail, "fix": r.fix} for r in self._runner()]
            self.at = time.time()
        except Exception as exc:  # noqa: BLE001 - the page shows why
            self.results = [{"name": "doctor", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:160]}", "fix": ""}]
            self.at = time.time()
        finally:
            self.running = False
