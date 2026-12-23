"""Optional War Room collectors: storage, blocked requests, open CVEs and local AI, read from monitors that already run.

Each one is off until its settings are complete, works in a background thread only while a War Room is watched, and
keeps its last answer in memory. Nothing is written to disk: the volume may be the storage that just failed. A report
file (docs/war-room-nas-health.md, docs/war-room-defence.md) takes precedence over the matching collector.

  tv.nas_monitor        {namespace, selector, port, metric, clock}: pods that test the storage service from each node
  tv.edge_zones         Cloudflare zone IDs, with tv.edge_token (analytics read) and tv.public_routes (host: project)
  tv.local_models       {model alias: {url, metric}}: the metrics page of the server behind each local model
  tv.gpu_monitor        {url, metric} or {namespace, selector, port, metric}: percent busy per graphics card
  tv.wazuh, tv.log_counts   security events, see tvsecurity.py
  tv.cve_registry       true = Harbor's own scan summaries of the released images (pipeline.registry_url)

A failed read is never an outage, a block or a clean scan. The last good answer expires by its own time, then the
reading is unknown. Host names, addresses, image names and
error texts stay in this process. Only tv.py can turn the counts into public fields.
"""
from __future__ import annotations

import base64
import json
import math
import re
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config, tv, tvfeed

TIMEOUT = 5
NAS_SECONDS, EDGE_SECONDS, CVE_SECONDS = 10, 60, 600
NAS_REPORTERS = 2       # one node alone may only have lost its own network
CLOCK_SKEW = 15
LOCAL_SECONDS = GPU_SECONDS = 30
LOCAL_HOLD = 120        # seconds a local reading outlives a failed read
REFUSED_AGAIN = 20      # a restart refuses for a moment; an outage still refuses this much later
EDGE_SETTLE = 120       # seconds the provider gets to finish a bucket
EDGE_ROWS = 5000
CLOUDFLARE = "https://api.cloudflare.com/client/v4/graphql"
SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_METRIC = r"[a-zA-Z_:][a-zA-Z0-9_:]{0,199}"
_SELECTOR = r"[A-Za-z0-9./_-]{1,200}=[A-Za-z0-9._-]{1,63}(?:,[A-Za-z0-9./_-]{1,200}=[A-Za-z0-9._-]{1,63}){0,4}"
NAS_FIELDS = {"namespace": _LABEL, "selector": _SELECTOR, "metric": _METRIC, "clock": _METRIC}
ZONE = re.compile(r"[a-f0-9]{32}")
_IMAGE = re.compile(r"([a-z0-9.-]+(?::\d+)?)/([a-z0-9._-]+)/([a-z0-9._/-]+?)(?::[\w.-]+)?")
_DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


class Unknown(Exception):
    """No usable answer. The text is ours and safe to log."""


# --- settings ----------------------------------------------------------------------------------------------------

def check_nas_monitor(value) -> bool:
    return (isinstance(value, dict) and value.keys() == {*NAS_FIELDS, "port"}
            and type(value["port"]) is int and 0 < value["port"] < 65536
            and all(isinstance(value[k], str) and re.fullmatch(rx, value[k]) for k, rx in NAS_FIELDS.items()))


_URL = re.compile(r"https?://(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::\d{1,5})?(?:/[A-Za-z0-9._~/-]*)?")


def _check_page(value) -> bool:
    return (isinstance(value, dict) and value.keys() == {"url", "metric"} and all(isinstance(v, str) for v in value.values())
            and bool(_URL.fullmatch(value["url"])) and bool(re.fullmatch(_METRIC, value["metric"])))


def check_local_models(value) -> bool:
    return (isinstance(value, dict) and 0 < len(value) <= 10
            and all(tv.model_label(alias) and _check_page(page) for alias, page in value.items()))


def check_gpu_monitor(value) -> bool:
    if isinstance(value, dict) and "url" in value:
        return _check_page(value)
    return isinstance(value, dict) and "clock" not in value and check_nas_monitor({**value, "clock": "unused"})


def check_zones(value) -> bool:
    return (isinstance(value, list) and 0 < len(value) <= 10 and len(set(map(str, value))) == len(value)
            and all(isinstance(z, str) and ZONE.fullmatch(z) for z in value))


# --- transport ---------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None             # a redirect would carry the credential to another host


def fetch(url, *, headers=None, body=None, limit=1024 * 1024, cafile=None, context=None) -> bytes:
    """One bounded request, straight to the address given: no redirects and no proxy."""
    handlers = [_NoRedirect, urllib.request.ProxyHandler({})]
    if cafile or context:
        handlers.append(urllib.request.HTTPSHandler(context=context or ssl.create_default_context(cafile=cafile)))
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "shipops", **(headers or {})})
    with urllib.request.build_opener(*handlers).open(req, timeout=TIMEOUT) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise Unknown("answer too large")
    return data


# --- storage -----------------------------------------------------------------------------------------------------

def monitor_hosts(cfg, get=fetch) -> list[str]:
    """Addresses of the running monitor pods, with this pod's own ServiceAccount (list pods)."""
    query = urllib.parse.urlencode({"labelSelector": cfg["selector"], "limit": 200})
    token = (SERVICE_ACCOUNT / "token").read_text().strip()
    raw = get(f"https://kubernetes.default.svc/api/v1/namespaces/{cfg['namespace']}/pods?{query}",
              headers={"Authorization": f"Bearer {token}"}, limit=8 * 1024 * 1024, cafile=str(SERVICE_ACCOUNT / "ca.crt"))
    status = [p.get("status") or {} for p in json.loads(raw)["items"]]
    return sorted({s["podIP"] for s in status if s.get("phase") == "Running" and s.get("podIP")})


def metric_values(text: str, name: str) -> list[float]:
    """Samples of one metric in the Prometheus text format, whatever their labels."""
    found = re.findall(rf"^{re.escape(name)}(?:\{{[^\n]*\}})?[ \t]+([^\s]+)(?:[ \t]+-?\d+)?[ \t]*$", text, re.M)
    return [float(v) for v in found]


def portal_reading(text: str, cfg, now) -> tuple[float, bool] | None:
    """(when, reachable) from one monitor, or None if it is stale, contradictory or not there."""
    try:
        values, clocks = metric_values(text, cfg["metric"]), metric_values(text, cfg["clock"])
    except ValueError:
        return None
    if len(values) != 1 or len(clocks) != 1 or values[0] not in (0, 1) or not math.isfinite(clocks[0]):
        return None
    if not -CLOCK_SKEW <= now - clocks[0] <= tvfeed.NAS_TTL:
        return None
    return min(clocks[0], now), values[0] == 1


class Storage:
    """One monitor that reaches the storage proves it is up. An outage needs most monitors to agree, in two tests each."""

    def __init__(self):
        self._restart()

    def _restart(self):
        self.first, self.newest = {}, None

    def judge(self, readings: dict) -> tuple[float, bool] | None:
        """`readings`: one entry per running monitor, None for one that gave no usable answer."""
        valid = {host: r for host, r in readings.items() if r}
        up = [at for at, ok in valid.values() if ok]
        if up:
            self._restart()
            return max(up), True
        need = max(NAS_REPORTERS, len(readings) // 2 + 1)
        if len(valid) < need:
            self._restart()
            return None
        newest = max(at for at, _ in valid.values())
        if self.newest is None or newest - self.newest > tvfeed.NAS_TTL:        # nobody watched in between
            self.first = {host: at for host, (at, _) in valid.items()}
        self.newest = newest
        again = [host for host, (at, _) in valid.items() if at > self.first.get(host, at)]
        for host, (at, _) in valid.items():
            self.first.setdefault(host, at)
        return (newest, False) if len(again) >= need else None

    def __call__(self, cfg, get=fetch):
        try:
            hosts = monitor_hosts(cfg, get)
            readings = dict.fromkeys(hosts)

            def read(host):
                address = f"[{host}]" if ":" in host else host
                try:
                    text = get(f"http://{address}:{cfg['port']}/metrics").decode("utf-8")
                    readings[host] = portal_reading(text, cfg, time.time())
                except Exception:  # noqa: BLE001 - a silent monitor says nothing about the storage
                    pass

            workers = [threading.Thread(target=read, args=(h,), daemon=True) for h in hosts]
            for w in workers:
                w.start()
            deadline = time.monotonic() + 2 * TIMEOUT
            for w in workers:
                w.join(max(0, deadline - time.monotonic()))
            result = self.judge(dict(readings))
        except Exception:
            self._restart()
            raise
        if result is None:
            raise Unknown("the storage monitors do not agree yet")
        return result


# --- blocked requests --------------------------------------------------------------------------------------------

EDGE_QUERY = """query Blocks($zone: string, $filter: FirewallEventsAdaptiveFilter_InputObject) {
  viewer { zones(filter: {zoneTag: $zone}) {
    firewallEventsAdaptive(filter: $filter, limit: %d, orderBy: [datetime_ASC]) {
      action source clientRequestHTTPHost datetime
    }
  } }
}""" % EDGE_ROWS


def _iso(at) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def settled_bucket(now) -> int:
    return int(now - EDGE_SETTLE) // 300 * 300 - 300


def edge_report(zones, token, start, get=fetch) -> dict:
    """One closed five-minute bucket over every zone, in the shape tvdefence.edge() checks. All zones or nothing.

    The query asks for no address, path, user agent or country. Few requests from one country can point at a person.
    """
    counts = {}
    for zone in zones:
        window = {"datetime_geq": _iso(start), "datetime_lt": _iso(start + 300), "action": "block"}
        body = {"query": EDGE_QUERY, "variables": {"zone": zone, "filter": window}}
        raw = get(CLOUDFLARE, body=json.dumps(body).encode(), limit=4 * 1024 * 1024,
                  headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        answer = json.loads(raw)
        if answer.get("errors"):
            raise Unknown("the analytics query was refused")
        found = answer["data"]["viewer"]["zones"]
        if len(found) != 1:                 # a token without access to the zone gets an empty list, not an error
            raise Unknown("a zone is not readable with this token")
        events = found[0]["firewallEventsAdaptive"]
        if not isinstance(events, list) or len(events) >= EDGE_ROWS:
            raise Unknown("the bucket is incomplete")
        for e in events:
            at = tv.timestamp(e["datetime"])
            host, source = e["clientRequestHTTPHost"], e["source"]
            if e["action"] != "block" or at is None or not start <= at < start + 300 or not isinstance(host, str) \
                    or not isinstance(source, str):
                raise Unknown("the analytics answer has an unexpected shape")
            key = host.lower(), source
            counts[key] = counts.get(key, 0) + 1
    return {"start": start, "complete": True, "groups": [
        {"count": n, "dimensions": {"datetimeFiveMinutes": _iso(start), "clientRequestHTTPHost": host,
                                    "securityAction": "block", "securitySource": source, "clientCountryName": "XX"}}
        for (host, source), n in sorted(counts.items())]}


class Edge:
    """Each bucket is read once. A failed one is tried again until the next bucket settles."""

    def __init__(self):
        self.last = None

    def __call__(self, zones, token_ref, settings, get=fetch):
        start, key = settled_bucket(time.time()), tuple(zones)
        if self.last is None or self.last[0] != (start, key):
            self.last = (start, key), edge_report(zones, config.resolve_secret(token_ref, settings), start, get)
        return self.last[1]


# --- open CVEs --------------------------------------------------------------------------------------------------

def released_images(row) -> list[tuple[str, str]]:
    """(image, digest) of the project's finished release. None while another one is under way: what runs is unsure."""
    rel = (row.get("extra") or {}).get("release")
    if row.get("state") == "retired" or not isinstance(rel, dict) or rel.get("state") not in ("live", "deployed"):
        return []
    built = rel.get("built")
    if not isinstance(built, list) or not built or not all(isinstance(b, dict) for b in built):
        return []
    return [(str(b.get("image")), str(b.get("digest"))) for b in built]


def scan_summary(artifact) -> dict:
    """{observed_at, open, critical} from Harbor's scan overview of one artifact. Anything but a finished scan fails."""
    overview = artifact.get("scan_overview")
    if not isinstance(overview, dict) or len(overview) != 1:
        raise Unknown("an image has no scan")
    report = next(iter(overview.values()))
    ended = tv.timestamp(report.get("end_time"))
    if report.get("scan_status") != "Success" or report.get("complete_percent", 100) != 100 or not ended:
        raise Unknown("a scan has not finished")
    total = report["summary"]["total"]
    levels = report["summary"].get("summary")
    if levels is None and total == 0:
        levels = {}
    if not tv.count(total) or not isinstance(levels, dict) or not all(tv.count(n) for n in levels.values()) \
            or sum(levels.values()) != total:
        raise Unknown("a scan summary does not add up")
    return {"observed_at": ended, "open": total, "critical": levels.get("Critical", 0)}


def registry_scan(images, base, credential, get=fetch) -> dict:
    """The sum over a project's images, as old as the oldest scan. Every image must have one."""
    parts = urllib.parse.urlsplit(base)
    if parts.scheme != "https":
        raise Unknown("the registry address must use https")
    headers = {"X-Accept-Vulnerabilities": "application/vnd.security.vulnerability.report; version=1.1"}
    if credential:
        headers["Authorization"] = "Basic " + base64.b64encode(credential.encode()).decode()
    found = []
    for image, digest in images:
        m = _IMAGE.fullmatch(image)
        if not m or m.group(1) != parts.netloc.lower() or not _DIGEST.fullmatch(digest):
            raise Unknown("an image is not in this registry")
        repo = urllib.parse.quote(urllib.parse.quote(m.group(3), safe=""), safe="")     # Harbor wants / encoded twice
        found.append(scan_summary(json.loads(get(
            f"https://{parts.netloc}/api/v2.0/projects/{m.group(2)}/repositories/{repo}/artifacts/{digest}"
            "?with_scan_overview=true", headers=headers))))
    return {"observed_at": min(s["observed_at"] for s in found), "open": sum(s["open"] for s in found),
            "critical": sum(s["critical"] for s in found)}


def registry_scans(rows, settings, previous, get=fetch) -> dict:
    """{project: (images, scan)}. Each project on its own: one missing scan never hides or clears another project.

    A project that cannot be read keeps the last scan of the same images. That scan expires by its own time."""
    base = settings.require("pipeline.registry_url")
    ref = settings.get("tv.cve_credential") or settings.get("pipeline.registry_credential")
    credential = config.resolve_secret(ref, settings) if ref else None
    out, failed = {}, None
    for row in rows:
        if not (images := released_images(row)):
            continue
        try:
            out[row["name"]] = images, registry_scan(images, base, credential, get)
        except Exception as exc:  # noqa: BLE001
            failed = exc
            if (last := previous.get(row["name"])) and last[0] == images:
                out[row["name"]] = last
    if failed and not out:
        raise failed
    return out


# --- local models and graphics cards ------------------------------------------------------------------------------

class LocalModels:
    """Is the server behind each local model up? {alias: (when, True or False)}, without the ones nobody knows.

    Up: the page answers and holds the server's own metric. Down: the machine actively refuses the connection, twice, on
    a route that has worked since this process started. A timeout or an error page says nothing. How busy the server is
    does not matter here."""

    def __init__(self):
        self.last, self.refused = {}, {}

    def _read(self, alias, page, get):
        key = alias, page["url"]
        try:
            found = metric_values(get(page["url"], limit=4 * 1024 * 1024).decode("utf-8"), page["metric"])
            at = time.time()
            if found and all(math.isfinite(v) for v in found):
                self.last[key] = at, True
                self.refused.pop(key, None)
                return
        except Exception as exc:  # noqa: BLE001 - only a refusal is an answer
            at = time.time()
            if key in self.last and isinstance(getattr(exc, "reason", exc), ConnectionRefusedError):
                first, latest = self.refused.get(key, (at, at))
                if not 0 <= at - latest <= LOCAL_HOLD:
                    first = at
                self.refused[key] = first, at
                if at - first >= REFUSED_AGAIN:
                    self.last[key] = at, False
                return
        self.refused.pop(key, None)
        if key in self.last and not self.last[key][1]:
            self.last[key] = 0, True            # the route is still proven; the outage is not

    def __call__(self, pages, get=fetch):
        for alias, page in pages.items():
            self._read(alias, page, get)
        now = time.time()
        known = {a: r for a, p in pages.items() if (r := self.last.get((a, p["url"]))) and 0 <= now - r[0] <= LOCAL_HOLD}
        if not known:
            raise Unknown("no local model server gives an answer")
        return known


def cards_busy(text: str, metric: str) -> dict[str, float]:
    """Percent busy per card. An exporter can repeat a card once for each program on it."""
    cards = {}
    for line in text.splitlines():
        if not re.match(rf"{re.escape(metric)}[ \t{{]", line):
            continue
        values = metric_values(line, metric)
        if len(values) != 1 or not 0 <= values[0] <= 100:
            raise Unknown("a graphics card gives no valid load")
        card = re.search(r'[{,]\s*UUID="([^"]*)"', line) or re.search(r'[{,]\s*gpu="([^"]*)"', line)
        name = card.group(1) if card else ""
        cards[name] = max(values[0], cards.get(name, 0))
    if not cards:
        raise Unknown("no graphics card in the answer")
    return cards


def gpu_free(cfg, get=fetch) -> tuple[float, int]:
    """(when, percent of computing time free), averaged over every card. All exporters or nothing.

    Memory is left out on purpose: model servers reserve it whether or not they work."""
    if "url" in cfg:
        pages = [cfg["url"]]
    else:
        pages = [f"http://{f'[{h}]' if ':' in h else h}:{cfg['port']}/metrics" for h in monitor_hosts(cfg, get)]
    at, busy = time.time(), []
    for page in pages:
        busy += cards_busy(get(page, limit=4 * 1024 * 1024).decode("utf-8"), cfg["metric"]).values()
    if not busy:
        raise Unknown("no graphics card monitor is running")
    return at, int(100 - sum(busy) / len(busy))


# --- background -------------------------------------------------------------------------------------------------

def _held(at, now) -> float | None:
    """The observation time while a local reading is young enough. A read can end just after the poll took its time."""
    return min(at, now) if -CLOCK_SKEW <= now - at <= LOCAL_HOLD else None


def reason(exc) -> str:
    """Never the exception's text: it can hold an address or a path."""
    code = getattr(exc, "code", None)
    return str(exc) if isinstance(exc, Unknown) else f"HTTP {code}" if type(code) is int else type(exc).__name__


class Sources:
    """The last answer per source. A poll starts a due read in the background and never waits for it."""

    def __init__(self, get=fetch, log=None):
        self._get, self._log = get, log or (lambda line: print(line, file=sys.stderr, flush=True))
        self._lock = threading.Lock()
        self._state = {}
        self.storage, self.edge, self.models = Storage(), Edge(), LocalModels()
        from . import tvsecurity              # it builds on this module
        self._security = tvsecurity.Security()

    def _poll(self, name, key, every, read, keep=lambda value: True):
        """`key` names the configuration: a changed one drops the old answer, also one still being read.

        After a failed read the last answer stays until its own observation time expires, unless `keep` says no."""
        now = time.monotonic()
        with self._lock:
            s = self._state.get(name)
            if s is None or s["key"] != key:
                s = self._state[name] = {"key": key, "value": None, "due": 0, "running": False, "said": None}
            start = now >= s["due"] and not s["running"]
            if start:
                s.update(running=True, due=now + every)
            value = s["value"]
        if start:
            threading.Thread(target=self._run, args=(name, s, read, keep), daemon=True).start()
        return value

    def _run(self, name, s, read, keep):
        value, said = s["value"], "ok"
        try:
            value = read()
        except Exception as exc:  # noqa: BLE001 - every failure is an unknown reading
            said = "unknown: " + reason(exc)
            value = value if value and keep(value) else None
        with self._lock:
            s.update(value=value, running=False)
            changed, s["said"] = s["said"] != said, said
        if changed:
            self._log(f"war room source {name}: {said}")

    def nas(self, settings, now):
        cfg = settings.get("tv.nas_monitor") if settings else None
        if not check_nas_monitor(cfg):
            return None
        # A healthy reading bridges the second test, so the change to an outage is seen as one. An outage is never held.
        value = self._poll("nas", json.dumps(cfg, sort_keys=True), NAS_SECONDS, lambda: self.storage(cfg, self._get),
                           keep=lambda reading: reading[1])
        return value if value and 0 <= now - value[0] <= tvfeed.NAS_TTL else None

    def blocks(self, settings):
        zones, ref = (settings.get("tv.edge_zones"), settings.get("tv.edge_token")) if settings else (None, None)
        if not check_zones(zones) or not ref or not settings.get("tv.public_routes"):
            return {}
        return self._poll("edge", json.dumps([zones, ref]), EDGE_SECONDS,
                          lambda: self.edge(zones, ref, settings, self._get)) or {}

    def security(self, settings):
        """{kind: (window end, count)} from Wazuh and the log store."""
        return self._security(settings, self._poll, self._get)

    def scans(self, settings, rows):
        if not settings or settings.get("tv.cve_registry") is not True or not settings.get("pipeline.registry_url"):
            return {}
        previous = (self._state.get("cve") or {}).get("value") or {}
        value = self._poll("cve", str(settings.get("pipeline.registry_url")), CVE_SECONDS,
                           lambda: registry_scans(rows, settings, previous, self._get)) or {}
        return {r["name"]: value[r["name"]][1] for r in rows
                if r["name"] in value and value[r["name"]][0] == released_images(r)}

    def supply(self, settings, rows, now):
        """Entries for tvfeed's supply contract. A model alias counts only for projects that tvfeed also calls local."""
        pages = settings.get("tv.local_models") if settings else None
        if not check_local_models(pages):
            return {}
        known = self._poll("local models", json.dumps(pages, sort_keys=True), LOCAL_SECONDS,
                           lambda: self.models(pages, self._get), keep=lambda value: False) or {}
        known = {a: (at, up) for a, (seen, up) in known.items() if (at := _held(seen, now)) is not None}
        return {r["name"]: {"provider": "local", "harness": r.get("harness"), "observed_at": known[r["model"]][0],
                            "local_available": known[r["model"]][1]} for r in rows if r.get("model") in known}

    def gpu(self, settings, now):
        """(when, free percent) of the local graphics cards."""
        cfg = settings.get("tv.gpu_monitor") if settings else None
        if not check_gpu_monitor(cfg):
            return None
        value = self._poll("gpu", json.dumps(cfg, sort_keys=True), GPU_SECONDS, lambda: gpu_free(cfg, self._get))
        at = _held(value[0], now) if value else None
        return None if at is None else (at, value[1])
