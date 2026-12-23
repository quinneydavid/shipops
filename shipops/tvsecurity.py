"""Optional War Room collectors for security events: alert counts from Wazuh, line counts from VictoriaLogs.

Both ask the product's own search API for totals of one closed five-minute window, never for an alert or a log line.
What reaches the feed is up to three numbers per window (KINDS):

  alerts    serious security alerts (Wazuh: rule level at or above `level`)
  probes    refused logins and other knocking on the door
  fence     traffic a firewall blocked

  tv.wazuh            {url, level, probes, fence, index, ca, server_name}: the Wazuh indexer (OpenSearch API)
  tv.wazuh_credential reference to user:password that may only read the alert index
  tv.log_counts       {url, alerts, probes, fence}: VictoriaLogs and one LogsQL filter per kind
  tv.log_token        optional reference to a bearer token (an auth proxy such as vmauth in front of it)

A kind with a log filter is not read from Wazuh, so an event that reaches both is counted once. A failed or partial
answer is unknown, never a quiet window. Addresses, users, rules and texts are never asked for.
"""
from __future__ import annotations

import base64
import json
import re
import ssl
import time
import urllib.parse

from . import config, tv, tvsources

KINDS = ("alerts", "probes", "fence")
SECONDS = 60
LEVEL = 12
INDEX = "wazuh-alerts-*"
GROUPS = {"probes": ["authentication_failed", "authentication_failures", "invalid_login"], "fence": ["firewall_drop"]}
_URL = re.compile(r"https?://(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::\d{1,5})?(?:/[A-Za-z0-9._~/-]*)?")
_GROUP = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_WAZUH = {"url", "level", "probes", "fence", "index", "ca", "server_name"}


def _rules(value) -> bool:
    """Rule groups (names) and rule numbers."""
    return (isinstance(value, list) and 0 < len(value) <= 50
            and all((type(v) is int and 0 < v < 10**7) or (isinstance(v, str) and bool(_GROUP.fullmatch(v))) for v in value))


def check_wazuh(value) -> bool:
    if not isinstance(value, dict) or not {"url"} <= value.keys() <= _WAZUH or not isinstance(value["url"], str):
        return False
    level = value.get("level", LEVEL)
    return (bool(_URL.fullmatch(value["url"])) and value["url"].startswith("https://")      # the login goes with it
            and type(level) is int and 1 <= level <= 16
            and all(_rules(value[k]) for k in ("probes", "fence") if k in value)
            and isinstance(value.get("index", INDEX), str) and bool(re.fullmatch(r"[a-z0-9][a-z0-9.*_-]{0,99}", value.get("index", INDEX)))
            and all(isinstance(value[k], str) and value[k] for k in ("ca", "server_name") if k in value)
            and ("server_name" not in value or "ca" in value))


def check_log_counts(value) -> bool:
    return (isinstance(value, dict) and "url" in value and {"url"} < value.keys() <= {"url", *KINDS}
            and all(isinstance(v, str) for v in value.values()) and bool(_URL.fullmatch(value["url"]))
            and all(0 < len(value[k].strip()) <= 2000 for k in KINDS if k in value))


class _Named(ssl.SSLContext):
    """Trust one private CA, and check the certificate against the name it was made for, not the address used."""
    name = None

    def wrap_socket(self, sock, server_hostname=None, **kwargs):
        return super().wrap_socket(sock, server_hostname=self.name or server_hostname, **kwargs)


def trust(ca: str, name: str | None = None) -> ssl.SSLContext:
    context = _Named(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=ca)
    context.name = name
    return context


def _total(value) -> int:
    if not tv.count(value):
        raise tvsources.Unknown("the answer holds no valid count")
    return value


def _match(rules) -> dict:
    groups, ids = [r for r in rules if isinstance(r, str)], [str(r) for r in rules if type(r) is int]
    found = [{"terms": {field: values}} for field, values in (("rule.groups", groups), ("rule.id", ids)) if values]
    return {"bool": {"should": found, "minimum_should_match": 1}}


def wazuh_counts(cfg, credential, start, kinds=KINDS, get=tvsources.fetch) -> dict[str, int]:
    """Totals of one window. Every shard has to answer: a part of the index would be too low a count."""
    wanted = {"alerts": {"range": {"rule.level": {"gte": cfg.get("level", LEVEL)}}},
              **{k: _match(cfg.get(k) or GROUPS[k]) for k in GROUPS}}
    body = {"size": 0, "track_total_hits": False,
            "query": {"range": {"timestamp": {"gte": tvsources._iso(start), "lt": tvsources._iso(start + 300)}}},
            "aggs": {k: {"filter": wanted[k]} for k in kinds}}
    more = {"context": trust(cfg["ca"], cfg.get("server_name"))} if cfg.get("ca") else {}
    answer = json.loads(get(f"{cfg['url'].rstrip('/')}/{cfg.get('index', INDEX)}/_search", body=json.dumps(body).encode(),
                            headers={"Authorization": "Basic " + base64.b64encode(credential.encode()).decode(),
                                     "Content-Type": "application/json"}, **more))
    shards = answer["_shards"]
    if answer["timed_out"] or shards["failed"] or not shards["total"]:        # no shards: no such index, or none readable
        raise tvsources.Unknown("the alert index did not answer in full")
    return {k: _total(answer["aggregations"][k]["doc_count"]) for k in kinds}


def log_counts(cfg, token, start, get=tvsources.fetch) -> dict[str, int]:
    out = {}
    for kind in KINDS:
        if kind not in cfg:
            continue
        # The filter ends on its own line, so a comment in it cannot reach the count.
        query = f"_time:[{tvsources._iso(start)}, {tvsources._iso(start + 300)}) ({cfg[kind]}\n) | stats count() hits"
        body = urllib.parse.urlencode({"query": query, "time": tvsources._iso(start + 300)}).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", **({"Authorization": f"Bearer {token}"} if token else {})}
        answer = json.loads(get(f"{cfg['url'].rstrip('/')}/select/logsql/stats_query", body=body, headers=headers))
        if answer["status"] != "success" or answer["data"]["resultType"] != "vector":
            raise tvsources.Unknown("the log query was refused")
        rows = answer["data"]["result"]
        if len(rows) > 1 or (rows and not re.fullmatch(r"\d{1,15}", rows[0]["value"][1])):
            raise tvsources.Unknown("the log answer is not one count")
        out[kind] = _total(int(rows[0]["value"][1])) if rows else 0
    return out


class Window:
    """Reads each closed window once. A failed one is tried again until the next window closes."""

    def __init__(self):
        self.last = None

    def __call__(self, key, read) -> tuple[int, dict]:
        start = tvsources.settled_bucket(time.time())
        if self.last is None or self.last[0] != (start, key):
            self.last = (start, key), (start + 300, read(start))
        return self.last[1]


class Security:
    """Joins both products. `poll` is Sources._poll: background reads, last answer kept, one log line per change."""

    def __init__(self):
        self.wazuh, self.logs = Window(), Window()

    def __call__(self, settings, poll, get=tvsources.fetch) -> dict[str, tuple[int, int]]:
        """{kind: (window end, count)}. Old windows expire in tv.environment()."""
        if not settings:
            return {}
        out = {}
        logs, wazuh = settings.get("tv.log_counts"), settings.get("tv.wazuh")
        logs = logs if check_log_counts(logs) else None
        kinds = tuple(k for k in KINDS if not logs or k not in logs)
        ref = settings.get("tv.wazuh_credential")
        if check_wazuh(wazuh) and ref and kinds:
            key = json.dumps([wazuh, ref, kinds], sort_keys=True)
            self._add(out, poll("wazuh", key, SECONDS, lambda: self.wazuh(
                key, lambda start: wazuh_counts(wazuh, config.resolve_secret(ref, settings), start, kinds, get))))
        if logs:
            token = settings.get("tv.log_token")
            key = json.dumps([logs, token], sort_keys=True)
            self._add(out, poll("logs", key, SECONDS, lambda: self.logs(
                key, lambda start: log_counts(logs, config.resolve_secret(token, settings) if token else None, start, get))))
        return out

    @staticmethod
    def _add(out, value):
        if value:
            out.update({kind: (value[0], n) for kind, n in value[1].items()})
