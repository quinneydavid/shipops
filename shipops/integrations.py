"""needs.integrations made by ShipOps itself (instead of a request for the operator), when settings name a provider.

  settings  needs.integrations.iptv: {provider: dispatcharr, url: <Dispatcharr base URL>, api_key: <secret ref>,
                                      group: ShipOps, plex: {url: <Plex base URL>, token: <secret ref>}}
  project   needs.integrations: [{service: iptv, channel: "ShipOps War Room", stream: <stream URL>,
                                  guide: <XMLTV URL>, tvg_id: shipops.war-room, number: 900}]

Dispatcharr (its REST API, X-API-Key of a ShipOps user): an XMLTV EPG source for the guide, a custom stream, a channel
group and the channel (stream + the guide's EPG entry once Dispatcharr has imported it). Every call is a find-or-create,
so a re-run changes nothing; an existing object with our name is updated only where it differs.

Plex (optional, X-Plex-Token): reload the guide of the DVR whose tuner is this Dispatcharr and enable the channel in
the tuner's channel map. The map is written as it was plus our channel, and read back: if any channel that was enabled
before is not any more, the previous map is written again and the step fails loudly.

Values are never logged; the step's result is one line of what changed.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Callable

Http = Callable[[str, str, dict | None], object]          # (method, path with query, json body) -> parsed JSON


class IntegrationError(Exception):
    pass


def _rows(data) -> list[dict]:
    return data if isinstance(data, list) else (data or {}).get("results", [])


def http_client(base: str, headers: dict, timeout: int = 30) -> Http:
    base = base.rstrip("/")

    def call(method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Accept": "application/json", "Content-Type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        return json.loads(raw) if raw.strip() else {}
    return call


# --- Dispatcharr ------------------------------------------------------------------------------------------------------
def dispatcharr_ensure(call: Http, *, channel: str, stream: str, guide: str | None, tvg_id: str | None,
                       group: str = "ShipOps", number: float | None = None, source_name: str | None = None,
                       logo: str | None = None) -> dict:
    """Find-or-create the EPG source, stream, group and channel. Returns {changes: [...], channel: {...}, epg_ready}."""
    changes: list[str] = []
    q = urllib.parse.quote

    src_id = None
    if guide:
        src_name = source_name or f"{channel} (ShipOps)"
        src = next((s for s in _rows(call("GET", "/api/epg/sources/", None)) if s.get("name") == src_name), None)
        if not src:
            src = call("POST", "/api/epg/sources/", {"name": src_name, "source_type": "xmltv", "url": guide,
                                                     "is_active": True, "refresh_interval": 1})
            changes.append(f"guide source '{src_name}'")
            call("POST", "/api/epg/import/", {"id": src["id"]})
        elif src.get("url") != guide or not src.get("is_active", True):
            src = call("PATCH", f"/api/epg/sources/{src['id']}/", {"url": guide, "is_active": True})
            changes.append(f"guide source '{src_name}' updated")
            call("POST", "/api/epg/import/", {"id": src["id"]})
        src_id = src["id"]

    grp = next((g for g in _rows(call("GET", "/api/channels/groups/", None)) if g.get("name") == group), None)
    if not grp:
        grp = call("POST", "/api/channels/groups/", {"name": group})
        changes.append(f"group '{group}'")

    st = next((s for s in _rows(call("GET", f"/api/channels/streams/?name={q(channel)}&page_size=100", None))
               if s.get("name") == channel and s.get("is_custom", True)), None)
    want_st = {"name": channel, "url": stream, "channel_group": grp["id"], **({"tvg_id": tvg_id} if tvg_id else {})}
    if not st:
        st = call("POST", "/api/channels/streams/", want_st)
        changes.append(f"stream '{channel}'")
    elif any(st.get(k) != v for k, v in want_st.items()):
        st = call("PATCH", f"/api/channels/streams/{st['id']}/", want_st)
        changes.append(f"stream '{channel}' updated")

    epg_id = None
    if src_id is not None and tvg_id:
        epg_id = next((e["id"] for e in _rows(call("GET", "/api/epg/epgdata/", None))
                       if e.get("epg_source") == src_id and e.get("tvg_id") == tvg_id), None)

    logo_id = None
    if logo:                                       # the channel's icon in Dispatcharr (it caches it and hands it to Plex)
        lg = next((x for x in _rows(call("GET", f"/api/channels/logos/?name={q(channel)}", None)) if x.get("url") == logo), None)
        if not lg:
            lg = call("POST", "/api/channels/logos/", {"name": channel, "url": logo})
            changes.append(f"logo '{channel}'")
        logo_id = lg["id"]

    ch = next((c for c in _rows(call("GET", f"/api/channels/channels/?name={q(channel)}", None)) if c.get("name") == channel), None)
    want_ch = {"name": channel, "channel_group_id": grp["id"], "streams": [st["id"]],
               **({"tvg_id": tvg_id} if tvg_id else {}), **({"epg_data_id": epg_id} if epg_id else {}),
               **({"logo_id": logo_id} if logo_id else {})}
    if not ch:
        ch = call("POST", "/api/channels/channels/", {**want_ch, **({"channel_number": number} if number else {})})
        changes.append(f"channel '{channel}' (number {ch.get('channel_number')})")
    else:
        diff = {k: v for k, v in want_ch.items() if (ch.get(k) if k != "streams" else [_sid(s) for s in ch.get("streams") or []]) != v}
        if diff:
            ch = call("PATCH", f"/api/channels/channels/{ch['id']}/", diff)
            changes.append(f"channel '{channel}' updated ({', '.join(sorted(diff))})")
    return {"changes": changes, "channel": ch, "epg_ready": bool(epg_id) or not guide}


def _sid(s) -> int:
    return s if isinstance(s, int) else (s or {}).get("id")


def _number(n) -> str:
    """Pure: Dispatcharr's channel number as tuners show it (900.0 -> "900", 900.5 -> "900.5")."""
    f = float(n)
    return str(int(f)) if f.is_integer() else str(f)


# --- Plex -------------------------------------------------------------------------------------------------------------
def plex_channelmap_plan(mappings: list[dict], number: str) -> tuple[dict, list[str]] | None:
    """Pure: the full channel map with our channel enabled, from the tuner's current ChannelMapping rows
    [{deviceIdentifier, lineupIdentifier, enabled}]. None when it is already enabled. Our channel maps to the same
    identifier on both sides, as Dispatcharr's EPG and lineup both use the channel number; if the existing rows do not
    follow that pattern we refuse rather than guess."""
    rows = [m for m in mappings if m.get("deviceIdentifier")]
    mine = next((m for m in rows if m["deviceIdentifier"] == number), None)
    if mine and str(mine.get("enabled")) in ("1", "true", "True"):
        return None
    mapped = [m for m in rows if m.get("lineupIdentifier")]
    if mapped and not all(m["lineupIdentifier"] == m["deviceIdentifier"] for m in mapped):
        raise IntegrationError("Plex maps this tuner's channels to other guide ids; enable the channel in Plex once by hand")
    mapping = {m["deviceIdentifier"]: m.get("lineupIdentifier") or m["deviceIdentifier"] for m in rows}
    mapping[number] = number
    enabled = [m["deviceIdentifier"] for m in rows if str(m.get("enabled")) in ("1", "true", "True")]
    return mapping, enabled + [number]


def plex_channelmap_query(mapping: dict, enabled: list[str]) -> str:
    """Pure: the query string Plex's channel map endpoint takes."""
    parts = []
    for dev, lineup in mapping.items():
        parts.append((f"channelMapping[{dev}]", lineup))
        parts.append((f"channelMappingByKey[{dev}]", lineup))
    parts.append(("channelsEnabled", ",".join(enabled)))
    return urllib.parse.urlencode(parts)


def plex_ensure(call: Http, *, dispatcharr_url: str, number: str, changed: bool = False) -> list[str]:
    """Enable our channel in the map of the DVR whose tuner points at Dispatcharr, and reload that DVR's guide when
    anything changed (here or in Dispatcharr); a run with nothing to do touches nothing."""
    host = urllib.parse.urlparse(dispatcharr_url).hostname or dispatcharr_url
    dvrs = (call("GET", "/livetv/dvrs", None).get("MediaContainer") or {}).get("Dvr") or []
    hits = [(d, dev) for d in dvrs for dev in d.get("Device") or [] if host in (dev.get("uri") or "")]
    if not hits:
        hosts = sorted({urllib.parse.urlparse(dev.get("uri") or "").hostname or "?" for d in dvrs for dev in d.get("Device") or []})
        raise IntegrationError(f"no Plex DVR tuner points at {host} (tuners: {', '.join(hosts) or 'none'}); "
                               "set plex.tuner_host to the address Plex uses for Dispatcharr")
    out = []
    for dvr, dev in hits:
        before = dev.get("ChannelMapping") or []
        plan = plex_channelmap_plan(before, number)
        if plan:
            mapping, enabled = plan
            call("PUT", f"/media/grabbers/devices/{dev['key']}/channelmap?{plex_channelmap_query(mapping, enabled)}", None)
            after = _device(call, dvr["key"], dev["key"])
            was = {m["deviceIdentifier"] for m in before if str(m.get("enabled")) in ("1", "true", "True")}
            now = {m["deviceIdentifier"] for m in after if str(m.get("enabled")) in ("1", "true", "True")}
            if not was <= now:                                   # never leave a channel switched off: put it back
                old = {m["deviceIdentifier"]: m.get("lineupIdentifier") or m["deviceIdentifier"] for m in before}
                call("PUT", f"/media/grabbers/devices/{dev['key']}/channelmap?{plex_channelmap_query(old, sorted(was))}", None)
                raise IntegrationError(f"Plex dropped {len(was - now)} enabled channel(s) when adding ours; previous map restored")
            out.append(f"Plex: channel {number} enabled" + ("" if number in now else " (not listed yet; tried again next run)"))
        if plan or changed:
            call("POST", f"/livetv/dvrs/{dvr['key']}/reloadGuide", None)
            out.append("Plex: guide reloaded")
    return out


def _device(call: Http, dvr_key, dev_key) -> list[dict]:
    for d in (call("GET", "/livetv/dvrs", None).get("MediaContainer") or {}).get("Dvr") or []:
        if str(d.get("key")) == str(dvr_key):
            for dev in d.get("Device") or []:
                if str(dev.get("key")) == str(dev_key):
                    return dev.get("ChannelMapping") or []
    return []


# --- the step ---------------------------------------------------------------------------------------------------------
def params(it) -> dict:
    """The integration's parameters from a needs Item (`params` is "k=v; k=v")."""
    out = {}
    for part in filter(None, (p.strip() for p in (it.get("params") or "").split(";"))):
        k, _, v = part.partition("=")
        out[k.strip()] = v.strip()
    return out


def run_iptv(settings, svc: dict, p: dict, dispatcharr: Http | None = None, plex: Http | None = None,
             wait_tries: int = 12, sleep: Callable[[float], None] = time.sleep) -> str:
    """Make the iptv integration with Dispatcharr (+ Plex). Returns one line of what changed ("unchanged" if nothing)."""
    for k in ("channel", "stream"):
        if not p.get(k):
            raise IntegrationError(f"iptv: the integration needs {k}=")
    url = svc.get("url")
    if not (url and svc.get("api_key")):
        raise IntegrationError("iptv: settings needs.integrations.iptv needs url and api_key (Settings > Integrations)")
    d = dispatcharr or http_client(url, {"X-API-Key": settings.secret(svc["api_key"])})
    args = dict(channel=p["channel"], stream=p["stream"], guide=p.get("guide"), tvg_id=p.get("tvg_id"), logo=p.get("logo"),
                group=svc.get("group") or "ShipOps", number=float(p["number"]) if p.get("number") else None)
    res = dispatcharr_ensure(d, **args)
    lines = list(res["changes"])
    for _ in range(wait_tries if not res["epg_ready"] else 0):   # Dispatcharr imports the new guide in the background
        sleep(5)
        again = dispatcharr_ensure(d, **args)
        lines += again["changes"]
        res = {**again, "changes": lines}
        if again["epg_ready"]:
            break
    changed = bool(lines)
    if not res["epg_ready"]:                       # fail so the next tick runs it again (everything else is kept)
        raise IntegrationError("; ".join(lines + ["guide not imported by Dispatcharr yet: the channel is linked to it on the next run"]))
    px = svc.get("plex") or {}
    if px.get("url") and px.get("token") and res["channel"].get("channel_number") is not None:
        pc = plex or http_client(px["url"], {"X-Plex-Token": settings.secret(px["token"])})
        lines += plex_ensure(pc, dispatcharr_url=px.get("tuner_host") or url, number=_number(res["channel"]["channel_number"]),
                            changed=changed)
    return "; ".join(lines) or "unchanged"


PROVIDERS = {"dispatcharr": run_iptv}
