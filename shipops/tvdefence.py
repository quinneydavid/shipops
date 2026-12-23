"""Private join of a completed edge analytics bucket with explicit tunnel bindings.

No remote calls here. The upstream monitor, or tvsources.py, owns sampling, pagination and publication.
Only tv.py can turn these aggregates into public fields.
"""
from __future__ import annotations

import os
import re

from . import tv, tvfeed

_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_DIMENSIONS = {"datetimeFiveMinutes", "clientRequestHTTPHost", "securityAction",
               "securitySource", "clientCountryName"}


def _bindings(routes, rows, start):
    eligible = set()
    for row in rows:
        target = (row.get("extra") or {}).get("runs_on")
        created = tv.timestamp(row.get("created"))
        if (row.get("state") != "retired" and tv.slug(row.get("name"))
                and target in ("core", "edge", "lab-docker") and created is not None and created <= start):
            eligible.add(row["name"])
    owners = {}
    for host, project in routes.items():
        if not isinstance(host, str) or not host.isascii() or not _HOST.fullmatch(host.lower()) or not tv.slug(project):
            return {}
        # Case variants must never give two projects the same hostname.
        host = host.lower()
        if host in owners:
            return {}
        owners[host] = project if project in eligible else None
    return owners


def edge(report, routes, rows, now, *, cache=None):
    """Accept one complete five-minute group set. Never total rolling windows."""
    if cache is not None and cache.get("report") is not report:
        cache.clear()
    start = tv.timestamp(report.get("start"))
    groups = report.get("groups")
    if (report.get("complete") is not True or start is None or start % 300
            or not 0 <= now - (start + 300) < tv.WAF_TTL or not isinstance(groups, list)):
        return {}, None
    owners = _bindings(routes, rows, start)
    if not owners:
        return {}, None
    # Parsed snapshots are read-only. Reuse a group walk only after
    # checking this poll's clock and eligible project bindings.
    if cache is not None and cache.get("owners") == owners:
        return cache["result"]
    result = _aggregate(groups, start, owners)
    if cache is not None:
        cache.update(report=report, owners=owners, result=result)
    return result


def _aggregate(groups, start, owners):
    totals = {}
    seen = set()
    for group in groups:
        if not isinstance(group, dict):
            return {}, None
        dims, amount = group.get("dimensions"), group.get("count")
        if (not isinstance(dims, dict) or set(dims) != _DIMENSIONS or not tv.count(amount)
                or not all(isinstance(v, str) for v in dims.values())
                or tv.timestamp(dims["datetimeFiveMinutes"]) != start):
            return {}, None
        if dims["securityAction"] != "block" or not amount:
            continue
        key = tuple(sorted(dims.items()))
        if key in seen:
            return {}, None
        seen.add(key)
        host = dims["clientRequestHTTPHost"]
        name = owners.get(host.lower()) if host.isascii() else None
        bucket = totals.setdefault(name, {"observed_at": start + 300, "blocked": 0})
        bucket["blocked"] += amount
        if not tv.count(bucket["blocked"]):
            return {}, None
        for field, value in (("country", dims["clientCountryName"]), ("source", dims["securitySource"])):
            if bucket.setdefault(field, value) != value:
                bucket[field] = None
    # Sparse analytics never proves a clean window. Keep unassigned counts
    # off every project's gate and discard their extra dimensions.
    unmatched = totals.pop(None, None)
    if unmatched:
        unmatched = {k: unmatched[k] for k in ("observed_at", "blocked")}
    return totals, unmatched


def routes_valid(routes) -> bool:
    """Exact host names to project names, each host once. For the setting tv.public_routes."""
    return isinstance(routes, dict) and bool(routes) and len(_bindings(routes, [], 0)) == len(routes)


def observations(rows, now, *, cache=None, settings=None, sources=None):
    """Both listeners share a private cache under the dashboard feed lock. A report file, once named, is the only source."""
    if cache is None:
        cache = {}

    def read(key, limit=65536):
        return tvfeed._monitor_report(os.environ.get(key), limit, cache=cache.setdefault(key, {}))

    scans = read("SHIPOPS_TV_CVE_FILE")
    edge_data = read("SHIPOPS_TV_EDGE_FILE", 1024 * 1024)
    routes = read("SHIPOPS_TV_PUBLIC_ROUTES_FILE")
    if settings and "SHIPOPS_TV_PUBLIC_ROUTES_FILE" not in os.environ:
        approved = settings.get("tv.public_routes")
        routes = approved if routes_valid(approved) else {}
    if sources and "SHIPOPS_TV_CVE_FILE" not in os.environ:
        scans = sources.scans(settings, rows)
    if sources and "SHIPOPS_TV_EDGE_FILE" not in os.environ:
        edge_data = sources.blocks(settings)
    blocks, unmatched = edge(edge_data, routes, rows, now, cache=cache.setdefault("edge", {}))
    return scans, blocks, unmatched
