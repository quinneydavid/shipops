"""`observe` at the gate: what a project's own workloads are doing, read-only, without kubectl on the VM.

  observe                 summary: Flux, workloads, pods, recent warnings
  observe flux            Flux Kustomizations / HelmReleases of the project: Ready, revision, error
  observe pods            pods: phase, ready, restarts, last termination reason, image
  observe events          Warning events of the last hour for the project's objects
  observe logs <pod|workload> [--tail N] [--container C] [--previous]

Scope: only the project's namespaces and, in a shared namespace, only its own workloads (scope.Scope.owns_object).
Credentials: a dedicated read-only ServiceAccount per cluster (settings `observe.clusters.<cluster>`), which can get/
list workloads, pods, pod logs, events and Flux objects and nothing else: no Secrets, no ConfigMaps, no exec.
Its token is either minted for one hour by Vault's Kubernetes secrets engine with ShipOps' own AppRole (`vault_role`,
nothing long-lived stored) or read from a mounted file (`token_file`).

  observe:
    clusters:
      core: {server: https://kubernetes.default.svc, ca_file: /var/run/secrets/kubernetes.io/serviceaccount/ca.crt,
             vault_role: k8s-core/creds/shipops-observe, namespace: bots}
      edge: {server: https://edge.example:6443, ca: "-----BEGIN CERTIFICATE-----...", token_file: /run/secrets/...}
    log_tail_max: 300

Logs pass a redaction filter (bearer tokens, key=value secrets, well-known token shapes) before leaving the gate.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Callable

import yaml

from .scope import Scope

FLUX_KS = "kustomizations.kustomize.toolkit.fluxcd.io"
FLUX_HR = "helmreleases.helm.toolkit.fluxcd.io"
WORKLOAD_RES = "deployments.apps,statefulsets.apps,daemonsets.apps,cronjobs.batch"
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")

REDACT = [
    (re.compile(r"(?i)(authorization:\s*(?:bearer|basic|token)\s+)\S+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"), r"\1[redacted]"),
    (re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;&]{4,}"),
     r"\1[redacted]"),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}\b"), "[redacted]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[redacted-jwt]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[redacted]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[redacted-key]"),
    (re.compile(r"(?i)(://[^/\s:@]+:)[^@\s/]+@"), r"\1[redacted]@"),
]


class ObserveError(ValueError):
    pass


def redact(text: str) -> str:
    """Pure: strip things that look like credentials from log text."""
    for rx, rep in REDACT:
        text = rx.sub(rep, text)
    return text


def kubeconfig(server: str, token_file: str, ca_file: str | None) -> str:
    """Pure: a kubeconfig that reads the token from a file at every call (rotations just work, nothing copied)."""
    cluster = {"server": server, **({"certificate-authority": ca_file} if ca_file else {})}
    return yaml.safe_dump({"apiVersion": "v1", "kind": "Config", "current-context": "observe",
                           "clusters": [{"name": "c", "cluster": cluster}],
                           "users": [{"name": "observe", "user": {"tokenFile": token_file}}],
                           "contexts": [{"name": "observe", "context": {"cluster": "c", "user": "observe"}}]})


def _age(ts: str | None, now: float) -> str:
    if not ts:
        return "?"
    try:
        s = now - datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return "?"
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n:
            return f"{int(s // n)}{unit}"
    return f"{int(s)}s"


def _ready(obj: dict) -> tuple[str, str]:
    c = next((c for c in (obj.get("status") or {}).get("conditions") or [] if c.get("type") == "Ready"), {})
    return c.get("status", "Unknown"), (c.get("message") or c.get("reason") or "")[:300]


# --- pure views over kubectl JSON ----------------------------------------------------------------------------------

def flux_rows(sc: Scope, kustomizations: list[dict], helmreleases: list[dict]) -> list[dict]:
    want_ks = {(k["namespace"], k["name"]) for k in sc.kustomizations}
    want_hr = {(h["namespace"], h["name"]) for h in sc.helmreleases}
    out = []
    for o in kustomizations:
        md = o.get("metadata") or {}
        if (md.get("namespace"), md.get("name")) in want_ks:
            st, msg = _ready(o)
            out.append({"kind": "Kustomization", "name": md["name"], "namespace": md["namespace"], "ready": st,
                        "revision": (o.get("status") or {}).get("lastAppliedRevision", ""), "message": msg,
                        "suspended": bool((o.get("spec") or {}).get("suspend"))})
    for o in helmreleases:
        md = o.get("metadata") or {}
        if (md.get("namespace"), md.get("name")) in want_hr:
            st, msg = _ready(o)
            hist = ((o.get("status") or {}).get("history") or [{}])[0]
            out.append({"kind": "HelmRelease", "name": md["name"], "namespace": md["namespace"], "ready": st,
                        "revision": f"{hist.get('chartName', '')} {hist.get('chartVersion', '')}".strip(), "message": msg,
                        "suspended": bool((o.get("spec") or {}).get("suspend"))})
    return out


def workload_rows(sc: Scope, items: list[dict]) -> list[dict]:
    out = []
    for o in items:
        md, st, spec = o.get("metadata") or {}, o.get("status") or {}, o.get("spec") or {}
        if not sc.owns_object(md.get("namespace", ""), md.get("name", "")):
            continue
        kind = o.get("kind")
        if kind == "CronJob":
            state = f"schedule {spec.get('schedule')}, last {st.get('lastScheduleTime', 'never')}" + \
                    (f", last success {st['lastSuccessfulTime']}" if st.get("lastSuccessfulTime") else "") + \
                    (" (suspended)" if spec.get("suspend") else "")
        elif kind == "DaemonSet":
            state = f"{st.get('numberReady', 0)}/{st.get('desiredNumberScheduled', 0)} ready"
        else:
            state = f"{st.get('readyReplicas', 0)}/{spec.get('replicas', 0)} ready" + \
                    (f", {st.get('updatedReplicas', 0)} updated" if st.get("updatedReplicas") != spec.get("replicas") else "")
        images = sorted({c.get("image", "") for c in ((spec.get("template") or (spec.get("jobTemplate") or {}).get("spec", {}).get("template") or {})
                                                     .get("spec") or {}).get("containers") or []})
        out.append({"kind": kind, "name": md.get("name"), "namespace": md.get("namespace"), "state": state, "images": images})
    return out


def pod_rows(sc: Scope, pods: list[dict], now: float) -> list[dict]:
    out = []
    for p in pods:
        md, st = p.get("metadata") or {}, p.get("status") or {}
        if not sc.owns_object(md.get("namespace", ""), md.get("name", "")):
            continue
        cs = st.get("containerStatuses") or []
        restarts = sum(int(c.get("restartCount") or 0) for c in cs)
        ready = sum(1 for c in cs if c.get("ready"))
        why = ""
        for c in cs:
            w = (c.get("state") or {}).get("waiting") or {}
            t = (c.get("lastState") or {}).get("terminated") or {}
            if w.get("reason"):
                why = f"{c.get('name')}: {w['reason']}" + (f" ({w.get('message', '')[:120]})" if w.get("message") else "")
                break
            if t.get("reason") and not why:
                why = f"{c.get('name')} last exit: {t['reason']} (code {t.get('exitCode')}, {_age(t.get('finishedAt'), now)} ago)"
        out.append({"name": md.get("name"), "namespace": md.get("namespace"), "phase": st.get("phase"),
                    "ready": f"{ready}/{len(cs)}", "restarts": restarts, "age": _age(md.get("creationTimestamp"), now),
                    "node": (p.get("spec") or {}).get("nodeName"), "why": why,
                    "containers": [c.get("name") for c in (p.get("spec") or {}).get("containers") or []],
                    "images": sorted({c.get("image", "") for c in cs}),
                    "created": md.get("creationTimestamp", "")})
    return sorted(out, key=lambda r: (r["namespace"] or "", r["name"] or ""))


def event_rows(sc: Scope, events: list[dict], now: float, window_s: int = 3600, limit: int = 30) -> list[dict]:
    out = []
    for e in events:
        io = e.get("involvedObject") or e.get("regarding") or {}
        if e.get("type") != "Warning" or not sc.owns_object(io.get("namespace", ""), io.get("name", "")):
            continue
        ts = e.get("lastTimestamp") or e.get("eventTime") or (e.get("metadata") or {}).get("creationTimestamp")
        try:
            t = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
        except ValueError:
            t = 0
        if now - t > window_s:
            continue
        out.append({"t": t, "age": _age(ts, now), "object": f"{io.get('kind')}/{io.get('name')}", "reason": e.get("reason"),
                    "message": redact((e.get("message") or e.get("note") or "")[:300]), "count": e.get("count") or 1})
    return sorted(out, key=lambda r: -r["t"])[:limit]


def pick_pod(target: str, pods: list[dict]) -> dict | None:
    """Pure: a pod by exact name, else the newest pod of the workload named `target`."""
    exact = next((p for p in pods if p["name"] == target), None)
    if exact:
        return exact
    mine = [p for p in pods if p["name"].startswith(target + "-")]
    # the workload's own pods (Deployment <t>-<rs>-<id>, StatefulSet <t>-<n>, Job/CronJob <t>-<n>-<id>), not those of
    # another workload whose name merely starts with it (shipops-tick-... for shipops); running ones first
    own = [p for p in mine if re.fullmatch(r"([a-z0-9]{6,10}-[a-z0-9]{5}|\d+|\d+-[a-z0-9]{5}|[a-z0-9]{5})", p["name"][len(target) + 1:])]
    pool = own or mine
    return max(pool, key=lambda p: (p.get("phase") == "Running", p.get("created") or ""), default=None)


def text(view: dict) -> str:
    """Pure: the human/agent-readable form of a view."""
    out: list[str] = []
    sc = view.get("scope") or {}
    if sc:
        out.append(f"{view.get('project')}: cluster {sc.get('cluster') or '?'}, namespaces {', '.join(sc.get('namespaces') or []) or '(none)'}")
    if "flux" in view:
        out.append("Flux:" if view["flux"] else "Flux: no Kustomization/HelmRelease of this project found")
        for f in view["flux"]:
            out.append(f"  {f['kind']}/{f['name']}: Ready={f['ready']}{' SUSPENDED' if f['suspended'] else ''} {f['revision']}"
                       + (f"\n    {f['message']}" if f["ready"] != "True" and f["message"] else ""))
    if "workloads" in view:
        out.append("Workloads:" if view["workloads"] else "Workloads: none")
        for w in view["workloads"]:
            out.append(f"  {w['kind']}/{w['name']} ({w['namespace']}): {w['state']}  {' '.join(w['images'])}")
    if "pods" in view:
        out.append("Pods:" if view["pods"] else "Pods: none running")
        for p in view["pods"]:
            out.append(f"  {p['name']}: {p['phase']} {p['ready']} restarts {p['restarts']} age {p['age']}"
                       + (f"  <- {p['why']}" if p["why"] else ""))
    if "events" in view:
        out.append("Warnings (last hour):" if view["events"] else "Warnings (last hour): none")
        for e in view["events"]:
            out.append(f"  {e['age']} {e['object']} {e['reason']} x{e['count']}: {e['message']}")
    if "logs" in view:
        out.append(f"Logs {view.get('pod')} [{view.get('container') or 'default'}] (last {view.get('tail')} lines"
                   f"{', previous container' if view.get('previous') else ''}):")
        out.append(view["logs"].rstrip("\n"))
    for e in view.get("errors") or []:
        out.append(f"(could not read: {e})")
    return "\n".join(out) + "\n"


# --- collector -------------------------------------------------------------------------------------------------------

class Cluster:
    """kubectl against one cluster with the read-only observe credentials."""

    def __init__(self, name: str, cfg: dict | str, settings=None, run: Callable = subprocess.run, mint: Callable | None = None):
        self.name, self.run = name, run
        if not isinstance(cfg, dict) or not cfg.get("server") or not (cfg.get("token_file") or cfg.get("vault_role")):
            raise ObserveError(f"observe.clusters.{name} needs server and vault_role (or token_file)")
        self._cfg, self._settings, self._mint = cfg, settings, mint or vault_token
        self._dir = os.path.join(tempfile.gettempdir(), f"shipops-observe-{name}")    # reused: no leftovers per call
        os.makedirs(self._dir, mode=0o700, exist_ok=True)
        os.chmod(self._dir, 0o700)

    def _token_file(self) -> str:
        if self._cfg.get("token_file"):
            if not os.path.exists(self._cfg["token_file"]):
                raise ObserveError(f"observe.clusters.{self.name}: token file not mounted")
            return self._cfg["token_file"]
        cache = os.path.join(self._dir, "token")
        try:
            meta = json.load(open(cache + ".json"))
            if meta.get("exp", 0) - time.time() > 300 and os.path.exists(cache):
                return cache
        except (OSError, ValueError):
            pass
        token, ttl = self._mint(self._settings, self._cfg["vault_role"], self._cfg.get("namespace", "bots"))
        fd = os.open(cache + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
        os.replace(cache + ".tmp", cache)
        json.dump({"exp": time.time() + ttl}, open(cache + ".json", "w"))
        return cache

    def _ca_file(self) -> str | None:
        if self._cfg.get("ca"):
            path = os.path.join(self._dir, "ca.crt")
            open(path, "w").write(self._cfg["ca"])
            return path
        return self._cfg.get("ca_file")

    def kubectl(self, *args: str, timeout: int = 30, stdin: str | None = None) -> str:
        cfg_path = os.path.join(self._dir, f"kubeconfig-{os.getpid()}")
        with open(cfg_path, "w") as f:
            f.write(kubeconfig(self._cfg["server"], self._token_file(), self._ca_file()))
        try:
            r = self.run(["kubectl", "--kubeconfig", cfg_path, "--request-timeout", f"{timeout}s", *args],
                         capture_output=True, text=True, timeout=timeout + 10, **({"input": stdin} if stdin is not None else {}))
        finally:
            try:
                os.remove(cfg_path)
            except OSError:
                pass
        if r.returncode != 0:
            raise ObserveError((r.stderr or "").strip().splitlines()[-1][:200] if r.stderr else f"kubectl {args[0]} failed")
        return r.stdout

    def items(self, resource: str, namespace: str | None, extra: tuple[str, ...] = ()) -> list[dict]:
        ns = ("-n", namespace) if namespace else ("-A",)
        return json.loads(self.kubectl("get", resource, *ns, "-o", "json", *extra) or "{}").get("items") or []


def vault_token(settings, role_path: str, namespace: str) -> tuple[str, int]:
    """A 1 h ServiceAccount token from Vault's Kubernetes secrets engine, with ShipOps' own AppRole."""
    from .vault import KV, VaultError
    from .config import resolve_secret
    try:
        kv = KV.approle(settings.require("vault.addr"), resolve_secret(settings.require("vault.shipops_role_id"), settings),
                        resolve_secret(settings.require("vault.shipops_secret_id"), settings))
        out = kv._call("POST", f"/v1/{role_path.strip('/')}", {"kubernetes_namespace": namespace})
    except VaultError as exc:
        raise ObserveError(f"Vault {role_path}: {str(exc)[:160]}") from None
    return out["data"]["service_account_token"], int(out.get("lease_duration") or 3600)


def collect(sc: Scope, settings, what: str = "summary", args: list[str] | None = None, now: float | None = None,
            cluster_factory: Callable[..., Cluster] = Cluster) -> dict[str, Any]:
    """Run the read-only view. Returns {ok, view..., text}."""
    now = now or time.time()
    view: dict[str, Any] = {"project": sc.project, "scope": {"cluster": sc.cluster, "namespaces": sc.namespaces}, "errors": []}
    if not sc.namespaces:
        return {"ok": False, "error": "this project has nothing in the GitOps repo yet (no namespaces): nothing to observe"}
    cname = sc.cluster or ""
    cfg = (settings.get("observe.clusters") or {}).get(cname)
    if not cfg:
        return {"ok": False, "error": f"ShipOps cannot read cluster {cname or '?'} (observe.clusters.{cname} is not set)"}
    try:
        k = cluster_factory(cname, cfg, settings)
    except ObserveError as exc:
        return {"ok": False, "error": str(exc)}

    def each_ns(resource: str, extra: tuple[str, ...] = ()) -> list[dict]:
        out = []
        for ns in sc.namespaces:
            try:
                out += k.items(resource, ns, extra)
            except ObserveError as exc:
                view["errors"].append(f"{resource} in {ns}: {exc}")
        return out

    if what in ("summary", "flux"):
        ks, hr = [], []
        for ns in sorted({x["namespace"] for x in sc.kustomizations}):
            try:
                ks += k.items(FLUX_KS, ns)
            except ObserveError as exc:
                view["errors"].append(f"Flux Kustomizations: {exc}")
        for ns in sorted({x["namespace"] for x in sc.helmreleases}):
            try:
                hr += k.items(FLUX_HR, ns)
            except ObserveError as exc:
                view["errors"].append(f"HelmReleases: {exc}")
        view["flux"] = flux_rows(sc, ks, hr)
    if what in ("summary", "workloads"):
        view["workloads"] = workload_rows(sc, each_ns(WORKLOAD_RES))
    pods: list[dict] = []
    if what in ("summary", "pods", "logs"):
        pods = pod_rows(sc, each_ns("pods"), now)
        if what != "logs":
            view["pods"] = pods
    if what in ("summary", "events"):
        view["events"] = event_rows(sc, each_ns("events", ("--field-selector", "type=Warning")), now,
                                    limit=10 if what == "summary" else 50)
    if what == "logs":
        a = list(args or [])
        if not a or not NAME_RE.match(a[0]):
            return {"ok": False, "error": "usage: observe logs <pod|workload> [--tail N] [--container C] [--previous]"}
        target, tail, container, previous = a[0], 100, None, False
        i = 1
        while i < len(a):
            if a[i] == "--tail" and i + 1 < len(a) and a[i + 1].isdigit():
                tail, i = int(a[i + 1]), i + 2
            elif a[i] in ("--container", "-c") and i + 1 < len(a) and NAME_RE.match(a[i + 1]):
                container, i = a[i + 1], i + 2
            elif a[i] in ("--previous", "-p"):
                previous, i = True, i + 1
            else:
                return {"ok": False, "error": f"unknown option {a[i]}"}
        tail = max(1, min(tail, int(settings.get("observe.log_tail_max", 300))))
        pod = pick_pod(target, pods)
        if not pod:
            return {"ok": False, "error": f"no pod of this project named {target} (pods: {', '.join(p['name'] for p in pods) or 'none'})"}
        if container and container not in pod["containers"]:
            return {"ok": False, "error": f"{pod['name']} has containers {', '.join(pod['containers'])}"}
        try:
            raw = k.kubectl("logs", "-n", pod["namespace"], pod["name"], f"--tail={tail}", "--timestamps",
                            *(["-c", container or pod["containers"][0]] if pod["containers"] else []),
                            *(["--previous"] if previous else []), timeout=40)
        except ObserveError as exc:
            return {"ok": False, "error": f"logs {pod['name']}: {exc}"}
        view.update({"pod": pod["name"], "container": container or (pod["containers"][0] if pod["containers"] else None),
                     "tail": tail, "previous": previous, "logs": redact(raw[-200_000:])})
    elif what not in ("summary", "flux", "workloads", "pods", "events"):
        return {"ok": False, "error": "usage: observe [summary|flux|workloads|pods|events|logs <pod|workload> ...]"}
    return {"ok": True, **view, "text": text(view)}


def health(view: dict) -> str:
    """Pure: one word for status/overview: ok | degraded | failing | unknown."""
    return health_reason(view)[0]


def health_reason(view: dict) -> tuple[str, str]:
    """Pure: (ok | degraded | failing | unknown, why in a few words). Warning events alone do not make it degraded
    (e.g. a policy audit on a backup job's pod): they are counted in the reason."""
    if not view.get("ok"):
        return "unknown", (view.get("error") or "")[:120]
    bad_flux = [f["name"] for f in view.get("flux") or [] if f["ready"] == "False"]
    if bad_flux:
        return "failing", "Flux not ready: " + ", ".join(bad_flux[:3])
    pods = view.get("pods") or []
    crash = [p["name"] for p in pods if p["why"] and ("CrashLoop" in p["why"] or "ImagePull" in p["why"] or "Err" in p["why"])]
    if crash:
        return "failing", "pods failing: " + ", ".join(crash[:3])
    odd = [f"{p['name']} {p['phase']}" for p in pods if p["phase"] not in ("Running", "Succeeded")]
    if odd:
        return "degraded", "pods not running: " + ", ".join(odd[:3])
    n = len(view.get("events") or [])
    return "ok", (f"{n} warning event{'s' if n != 1 else ''} in the last hour (`shipops observe events`)" if n else "")
