"""ShipOps TV pieces that need no GPU: the sanitised feed, two casters written by the local model, the XMLTV guide.

Feed      only whitelisted numbers and labels per project (name, stage, percent, load, agents, tokens, model name,
          commits, CI). Never ideas, requests, prompts, repo URLs, code or secrets; all owners use the same projection.
Casters   two original personas. "Rook" calls the play (the War Room's template line, instant); "Vera" adds colour
          written by the local model through LiteLLM (own low-rate key). Every model line is checked: one sentence,
          short, no links/code, every number in it must appear in the facts (no invented numbers), every project
          name must be a real one. Anything that fails is dropped; the template line stands alone.
Voices    Kokoro TTS through the AI gateway (tv.voice.*): Rook and Vera each have a voice; the browser War Room plays
          them and the TV renderer mixes them into the stream's audio.
Guide     XMLTV for Dispatcharr / Plex: one channel, "now" from the latest big moment, then hourly blocks.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
import urllib.request
import wave
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from . import config

CHANNEL_ID = "shipops.war-room"
CHANNEL_NAME = "ShipOps War Room"
PERSONAS = {
    "Rook": "field correspondent reporting confirmed action in short sentences",
    "Vera": "former engineer on the front line who explains the technical stakes with dry wit",
}
SAFE_FIELDS = ("name", "owner", "stage", "percent", "busyness", "load", "agents", "tokens", "model", "harness",
               "commits_today", "ci", "state")
# Every value crossing the screen boundary is reconstructed from typed scalars.
# Project and owner slugs are public identifiers. Model aliases may contain version dots.
ENUMS = {
    "stage": ("Idea", "VM up", "Building", "PR open", "Deployed", "Public", "live"),
    "owner_tone": ("blue", "violet", "gold", "ok"),
    "building": ("factory", "vault", "garage", "dome", "hangar", "lab", "depot", "tower", "command"),
    "runs_on": ("core", "edge", "lab-docker", "vm-only"),
    "busyness": ("idle", "light", "busy", "overloaded"),
    "login": ("ok", "renew_soon", "needs_login", "wrong_auth", "unreachable", "unknown"),
    "ci": ("passing", "failing", "running"),
    "state": ("idea", "imported", "creating", "created", "booting", "active", "warm", "cold", "retired"),
    "harness": ("claude", "opencode", "codex"),
    "power": ("ON", "OFF"),
    "release": ("tagged", "build-pr", "building", "built", "pr-open", "merged", "deployed", "live", "failed", "stuck"),
    "tier": ("scout", "artillery", "standard"),
    "provider": ("claude", "openai", "gemini", "local", "api"),
}
COUNTERS = ("tokens", "tokens_today", "commits_today", "agents", "agents_waiting", "vcpu",
            "memory_gib", "prs_open", "needs_count", "prs_waiting", "tokens_per_minute")
EVENT_TYPES = {"deploy", "pr", "attack", "repelled", "new", "stage", "login", "ci-pass", "ci-fail", "commit",
               "weather", "tokens-low", "tokens-critical", "tokens-empty", "quota-reset", "budget", "merge",
               "release", "image", "live", "gate-refused", "scan-blocked", "vault-open"}
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def slug(v) -> bool:
    return (isinstance(v, str) and bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", v))
            and not v.lower().startswith(("sk-", "ghp_", "github_pat_", "ssk_", "akia")))


def number(v, maximum=2**53 - 1) -> bool:
    return type(v) in (int, float) and 0 <= v <= maximum


def count(v) -> bool:
    return type(v) is int and number(v)


def timestamp(v):
    if isinstance(v, str):
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
            v = dt.timestamp() if dt.tzinfo else None
        except (ValueError, OverflowError, OSError):
            return None
    return v if number(v, 253402300799) else None


def scalars(data, **allowed):
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k, valid in allowed.items() if k in data and valid(data[k])}


READING_TTL = 900
DEFAULT_THRESHOLDS = (20, 5)


def fresh(at, now):
    # The renderer expires an observation at its absolute deadline.
    return number(at) and 0 <= now - at < READING_TTL


def quota_windows(data, now):
    """A window expires to unknown. Only a new provider reading can confirm a refill."""
    if not isinstance(data, dict) or not fresh(data.get("observed_at"), now):
        return {}
    windows = {}
    expired_empty = False
    for key in ("five_hour", "seven_day"):
        w = scalars(data.get(key), used_percentage=lambda v: number(v, 100), resets_at=count)
        if len(w) == 2 and now < w["resets_at"] <= now + 8 * 86400:
            windows[key] = w
        elif len(w) == 2 and w["resets_at"] <= now and w["used_percentage"] == 100:
            expired_empty = True
    # A first viewer can arrive after the exhausted window has expired.
    # Its sibling alone cannot prove the subscription is usable again.
    if expired_empty and not any(w["used_percentage"] == 100 for w in windows.values()):
        return {}
    return windows


def model_label(model) -> bool:
    return bool(isinstance(model, str) and slug(model.replace(".", "-")) and re.fullmatch(r"[A-Za-z][\w-]*(?:\.\d+[\w-]*)*", model))


def quota_level(used, thresholds):
    low, critical = thresholds
    return "empty" if used == 100 else "critical" if used >= 100-critical else "low" if used >= 100-low else "normal"


def quota_pressure(windows, thresholds):
    return quota_level(max(w["used_percentage"] for w in windows.values()), thresholds)


def supply_pending(checks):
    """Only the journal can report missing checks. Never pass through cached labels or values."""
    if not isinstance(checks, list):
        return []
    return [key for key in ("login", "rate_limit", "local_gpu", "five_hour", "seven_day") if key in checks]


def quota_hold_until(deadlines, pending, now):
    """Only bounded deadlines for missing quota checks may reach a viewer."""
    if not isinstance(deadlines, dict) or not number(now):
        return {}
    return {key: deadlines[key] for key in ("five_hour", "seven_day")
            if key in pending and number(deadlines.get(key), now + READING_TTL) and deadlines[key] > now}


def quota_clear_until(p, cached, held, now):
    """Proof of one quota window recovering while the other still blocks work.

    Keep only the deadline so a viewer that missed the first check can
    release that specific hold without reusing a previous balance.
    """
    if p.get("provider") not in (None, "claude") or p.get("harness") not in (None, "claude"):
        return {}
    now = p.get("quota_at") if now is None else now
    if not number(now):
        return {}
    clear = {}
    for key in ("five_hour", "seven_day"):
        until = cached.get(key) if isinstance(cached, dict) else None
        window = p.get("quota", {}).get(key)
        if window is not None:
            if window["used_percentage"] >= 100 or not fresh(p.get("quota_at"), now):
                continue
            if key in held:
                until = min(window["resets_at"], p["quota_at"] + READING_TTL)
                if "probe_at" in p:
                    until = min(until, p["probe_at"] + READING_TTL)
            elif number(until):
                # A repeat poll must never extend the original proof.
                until = min(until, window["resets_at"])
        if number(until, now + READING_TTL) and until > now:
            clear[key] = until
    return clear


WAF_TTL = 600
SCAN_TTL = 86400
EDGE_SOURCES = ("firewallCustom", "firewallManaged", "ratelimit", "l7ddos", "botFight", "bic")


def _defence(out, waf, scan, now):
    """Expose counts and closed categories only. Both clocks come from the monitor."""
    if isinstance(waf, dict):
        at, blocked = waf.get("observed_at"), waf.get("blocked")
        if (number(at) and at % 300 == 0 and 0 <= now - at < WAF_TTL and count(blocked) and blocked):
            out["waf"] = {"blocked": blocked, "ended": at}
            out["waf_valid_until"] = at + WAF_TTL
            country = waf.get("country")
            if isinstance(country, str) and re.fullmatch("[A-Z]{2}", country) and country not in ("XX", "ZZ"):
                out["waf"]["country"] = country
            if waf.get("source") in EDGE_SOURCES:
                out["waf"]["source"] = waf["source"]
    if isinstance(scan, dict):
        at, total = scan.get("observed_at"), scan.get("open")
        if (number(at) and at <= now and count(total)
                and scan.keys() <= {"observed_at", "open", "critical"}
                and ("critical" not in scan or (count(scan["critical"]) and scan["critical"] <= total))):
            if now - at >= SCAN_TTL:
                out["cve_pending"] = True
                return
            out["cve"] = {"scanned": at, **scalars(scan, open=count, critical=count)}
            out["cve_valid_until"] = at + SCAN_TTL


LOGIN_IDLE = 86400


def login_idle(x: dict, now: float) -> bool:
    """Pure: nobody has worked on the project for a day, so its Claude login does not matter now. It is asked for when
    work starts there. Without a time of the last work this says no."""
    at = x.get("last_activity")
    if int(x.get("agents") or 0) > int(x.get("agents_waiting") or 0) or type(at) not in (int, float):
        return False
    return now - at > LOGIN_IDLE


def project(p: dict, now=None, thresholds=DEFAULT_THRESHOLDS) -> dict:
    """The shared project projection for the game, saver, guide and commentary."""
    now = time.time() if now is None else now
    out = {k: p[k] for k, choices in ENUMS.items() if p.get(k) in choices}
    out.update({k: p[k] for k in COUNTERS if count(p.get(k))})
    out.update(scalars(p, name=slug, owner=slug, percent=lambda v: number(v, 100), mem_pct=lambda v: number(v, 100),
                       load=number, parked=lambda v: type(v) is bool, login_alert=lambda v: type(v) is bool,
                       login_idle=lambda v: v is True,
                       rate_limited=lambda v: type(v) is bool, local_available=lambda v: type(v) is bool))
    _defence(out, p.get("waf"), p.get("cve"), now)
    model = p.get("model")
    if model_label(model):
        out["model"] = model
    for key in ("updated", "login_expires", "probe_at"):
        if (value := timestamp(p.get(key))) is not None:
            out[key] = value
    pipe = p.get("pipeline")
    if isinstance(pipe, dict) and isinstance(pipe.get("stages"), dict):
        out["pipeline"] = {k: pipe["stages"][k] for k in ("commit", "pr", "ci", "image", "deploy", "live")
                           if pipe["stages"].get(k) in ("pending", "running", "passed", "failed", "skipped")}
    # Pull requests that conflict with the default branch. An unread or old
    # answer is left out, so a viewer never sees it as "no conflict".
    if isinstance(pipe, dict) and count(pipe.get("conflicts")) and fresh(pipe.get("updated"), now):
        out["prs_conflicted"] = pipe["conflicts"]
    budget = scalars(p.get("llm"), spend=number, max_budget=number)
    if budget:
        reset = timestamp(p["llm"].get("budget_reset_at"))
        if reset is not None:
            budget["resets_at"] = reset
        out["budget"] = budget
    # Managed Claude status lines describe only that subscription. Never apply
    # a cached window to a local refinery or to another provider.
    subscription = p.get("provider") in (None, "claude") and p.get("harness") in (None, "claude")
    windows = quota_windows(p.get("quota"), now) if subscription else {}
    if p.get("provider") == "local":
        out.pop("rate_limited", None)
    # A check can expire between polls or in the TV queue. Derive these
    # deadlines here, never from caller-supplied display fields.
    # Login check freshness is independent of the session's expiry date.
    if "login_at" in p:
        if "login" in out and fresh(p["login_at"], now):
            out["login_valid_until"] = p["login_at"] + READING_TTL
        else:
            for key in ("login", "login_alert", "login_expires"):
                out.pop(key, None)
    for field, clock, deadline in (("rate_limited", "limit_at", "limit_valid_until"),
                                   ("local_available", "local_at", "local_valid_until")):
        if field in out and clock in p:
            if fresh(p[clock], now):
                out[deadline] = p[clock] + READING_TTL
            else:
                del out[field]
    if windows:
        # Each window can outlive the other or an independent rate limit.
        # Derive the label after sanitising, never trust a producer's label.
        for window in windows.values():
            window["level"] = quota_level(window["used_percentage"], thresholds)
        out["quota"] = windows
        out["quota_at"] = p["quota"]["observed_at"]
        out["pressure"] = quota_pressure(windows, thresholds)
    if out.get("rate_limited"):
        out["pressure"] = "empty"
    if isinstance(p.get("requests"), list):
        dispatches = [d for r in p["requests"] if len(d := scalars(
            r, id=count, created=number, state=lambda v: v in ("open", "taken", "waiting-owner"))) == 3]
        if dispatches:
            out["dispatches"] = dispatches
    return out


def sanitize(p: dict) -> dict:
    safe = project(p)
    out = {k: safe[k] for k in SAFE_FIELDS if k in safe}
    if "tokens" in out:
        t = out["tokens"]
        out["tokens"] = f"{t / 1e6:.1f}M" if t >= 1e6 else f"{round(t / 1e3)}K" if t >= 1e3 else str(t)
    return out


GPU_TTL = 300
SECURITY_KINDS = ("alerts", "probes", "fence")
SECURITY_TTL = 600


def security(readings, now) -> dict:
    """Security events of the last closed five-minute window, per kind and with its own deadline. Counts only."""
    out = {}
    for kind in SECURITY_KINDS:
        reading = readings.get(kind) if isinstance(readings, dict) else None
        if isinstance(reading, tuple) and len(reading) == 2:
            ended, total = reading
            if number(ended) and 0 <= now - ended < SECURITY_TTL and count(total):
                out[kind] = {"count": total, "ended": ended, "valid_until": ended + SECURITY_TTL}
    return out


def environment(checks, tz, *, unmatched=None, now=None, gpu=None, events=None):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError, TypeError):
        tz = "UTC"
    names = {"prism": "cluster", "nas": "nas", "gate": "gate", "vault secrets": "vault"}
    health = {names[c["name"]]: c["ok"] for c in checks if c.get("name") in names and type(c.get("ok")) is bool}
    out = {"tz": tz, "health": health}
    if unmatched:
        cleaned = {}
        _defence(cleaned, unmatched, None, time.time() if now is None else now)
        if "waf" in cleaned:
            out["unassigned_blocks"] = cleaned["waf"]["blocked"]
            out["unassigned_valid_until"] = cleaned["waf_valid_until"]
    # The free share of the local graphics card, (measured at, percent). No card name and no user of it.
    if isinstance(gpu, tuple) and len(gpu) == 2:
        at, free = gpu
        now = time.time() if now is None else now
        if number(at) and 0 <= now - at < GPU_TTL and count(free) and free <= 100:
            out["gpu_free"], out["gpu_valid_until"] = free, at + GPU_TTL
    if found := security(events, time.time() if now is None else now):
        out["security"] = found
    return out


CI_WEEK = 7 * 86400
CI_WEEK_MIN = 5


def ci_week(passed, failed):
    """Commits whose checks ended in the past week, by their last result. Too few say nothing about a trend."""
    if count(passed) and count(failed) and passed + failed >= CI_WEEK_MIN:
        return {"passed": passed, "failed": failed}
    return None


def infrastructure(images, runners, queued, cancelled=()):
    """Pool indices are local to this snapshot. Never pass through runner labels, logs, names or job references."""
    pools = []
    for index, pool in enumerate(runners.get("pools", [])):
        platform = pool.get("platform")
        if platform not in ("linux", "macos", "windows"):
            continue
        arc = pool.get("arc") or {}
        stats = scalars(arc if pool.get("provider") == "arc" else pool,
                        busy=count, slots=count, warm=count, starting=count, online=count, queued=count, max=count,
                        cancelled_total=count, passed_total=count, failed_total=count)
        if pool.get("provider") == "arc":
            confirmed = arc.get("confirmed_running")
            if count(confirmed) and 0 < confirmed <= stats.get("busy", 0):
                stats["confirmed_running"] = confirmed
            if stats.get("queued", 0):
                stats.update(scalars(arc, oldest_queued_age_s=count))
        jobs = []
        for v in runners.get("vms", []):
            if v.get("pool") == pool["name"] and v.get("state") in ("preparing", "running") and count(v.get("id")):
                jobs.append({"id": v["id"], "state": v["state"]})
        requests = [q for q in queued if q.get("pool") == pool["name"]]
        waiting = [q["id"] for q in requests if count(q.get("id"))]
        gone = [c["id"] for c in cancelled if c.get("pool") == pool["name"] and count(c.get("id"))]
        if requests and pool.get("provider") != "arc":
            total = requests[0].get("total")
            if count(total) and total > len(waiting):
                stats["waiting_total"] = total
        pools.append({"id": index, "platform": platform, **stats, "units": jobs, "waiting": waiting,
                      **({"cancelled": gone} if gone else {})})
    builders = [{"kind": b["kind"], "running": [j["id"] for j in b["running"] if count(j.get("id"))],
                 **scalars(b, queued=count, cancelled_total=count, passed_total=count, failed_total=count)} for b in runners.get("builders", []) if b.get("kind") in ("apple", "windows")]
    golden = [scalars(i, created=number, state=lambda s: s in ("building", "testing", "ready", "failed")) for i in images]
    return {"pools": pools, "builders": builders, "golden_images": [i for i in golden if "state" in i]}


def facts_text(event: str, project: dict | None, board: list[dict]) -> str:
    me = sanitize(project) if project else {}
    others = [sanitize(p) for p in board if not project or p.get("name") != project.get("name")][:6]
    return json.dumps({"event": event, "project": me,
                       "board": [{k: o[k] for k in ("name", "stage", "busyness") if k in o} for o in others]},
                      separators=(",", ":"))


def messages(event: str, project: dict | None, board: list[dict], last_line: str) -> list[dict]:
    """Pure: the chat request for Vera's colour line."""
    return [
        {"role": "system", "content": (
            "You are Vera, a war correspondent for ShipOps TV in 2028. Software projects are "
            "human bases. Overload means machine contact, a deployment sends a convoy and quota powers the base. "
            "Commits supply crates. A pull request dispatches a convoy to the Gate. Only a confirmed merge clears it. "
            f"Style: {PERSONAS['Vera']}. Rook just reported from the field. Reply with ONE sentence, at most 22 "
            "words, that adds colour or context. Use ONLY the facts given; do not invent numbers, names or events. "
            "Speak like a field engineer talking to a colleague. Lead with the consequence. "
            "Skip praise, apologies, offers of help and chatbot catchphrases. "
            "No links, no code, no emojis, no quotes, no hashtags.")},
        {"role": "user", "content": f"Rook said: {last_line}\nFacts: {facts_text(event, project, board)}"},
    ]


def validate(line: str | None, facts: str, names: set[str]) -> str | None:
    """Pure: accept a model line only if it is short, plain and grounded in the facts."""
    if not line:
        return None
    line = line.strip().strip('"').strip()
    line = re.sub(r"^(Vera|VERA)\s*:\s*", "", line)
    if not line or "\n" in line or len(line) > 200 or len(line.split()) > 30:
        return None
    if re.search(r"https?://|www\.|`|<|>|\{|\}|#", line):
        return None
    if re.search(r"\b(?:you(?: are|['’]re) absolutely right|great question|as an ai|would you like me to|"
                 r"thanks for (?:asking|pointing)|good catch|happy to help)\b", line, re.I):
        return None
    # AI-speak belongs to the machines. The human reporters talk plainly.
    if re.search(r"\b(?:delv\w+|leverag\w+|utili[sz]\w+|facilitat\w+|foster\w*|empower\w*|underscor\w+|bolster\w*|"
                 r"embark\w*|harness\w*|streamlin\w+|nuanced|multifaceted|pivotal|paramount|seamless\w*|robust|"
                 r"transformative|groundbreaking|cutting.edge|unprecedented|tapestry|realm|testament|cornerstone|"
                 r"load.bearing|moreover|furthermore|additionally|notably|it['’]s worth noting|in conclusion|at its core)\b|—",
                 line, re.I):
        return None
    fact_nums = set(NUM_RE.findall(facts))
    if any(n not in fact_nums for n in NUM_RE.findall(line)):
        return None
    lowered = line.lower()
    for token in re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+)+\b", lowered):     # hyphenated words look like project names
        if token not in {n.lower() for n in names} and token not in ("play-by-play", "real-time", "follow-up", "build-up"):
            return None
    return line


class Caster:
    """Thread-safe, rate-limited, cached colour lines from the local model. Disabled when not configured."""

    def __init__(self, settings: config.Settings | None, min_interval: float = 6.0, timeout: float = 8.0,
                 opener=None):
        self.enabled = False
        self._lock, self._last, self._cache = threading.Lock(), 0.0, {}
        self.min_interval, self.timeout = min_interval, timeout
        self._open = opener or urllib.request.urlopen
        if settings is None:
            return
        try:
            self.url = settings.get("tv.base_url") or settings.require("llm.base_url")
            self.model = settings.get("tv.model") or settings.require("llm.default_model")
            self._key = settings.secret(settings.require("tv.llm_key"))
            self.enabled = True
        except Exception:  # noqa: BLE001 - TV commentary is optional; templates keep working
            self.enabled = False

    def colour(self, event: str, project: dict | None, board: list[dict], last_line: str) -> str | None:
        if not self.enabled or event not in EVENT_TYPES:
            return None
        key = (event, (project or {}).get("name"), last_line[:60])
        now = time.time()
        with self._lock:
            if key in self._cache and now - self._cache[key][0] < 60:
                return self._cache[key][1]
            if now - self._last < self.min_interval:
                return None
            self._last = now
        facts = facts_text(event, project, board)
        body = {"model": self.model, "messages": messages(event, project, board, last_line), "max_tokens": 80,
                "temperature": 0.8}
        req = urllib.request.Request(self.url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        try:
            with self._open(req, timeout=self.timeout) as r:
                text = json.loads(r.read())["choices"][0]["message"]["content"]
        except Exception:  # noqa: BLE001 - busy GPU / timeout: stay silent, the template line stands
            return None
        line = validate(text, facts + " " + last_line, {p.get("name", "") for p in board})
        with self._lock:
            self._cache[key] = (now, line)
        return line


def segment_title(projects: list[dict]) -> tuple[str, str]:
    """Pure: the 'now' programme from the board's state (title, description)."""
    safe = [sanitize(p) for p in projects if slug(p.get("name"))]
    hot = [p for p in safe if p.get("busyness") == "overloaded"]
    building = [p for p in safe if p.get("stage") in ("Idea", "VM up", "Building")]
    prs = [p for p in safe if p.get("stage") == "PR open"]
    if hot:
        return f"Base under attack: {hot[0]['name']}", f"{len(hot)} base(s) under heavy load. Live coverage from the War Room."
    if prs:
        return f"Pull request watch: {prs[0]['name']}", f"{len(prs)} pull request(s) open across the map."
    if building:
        return f"Construction: {building[0]['name']} {building[0].get('percent', 0)}%", f"{len(building)} base(s) under construction."
    return "Patrol: quiet on the map", f"{len(safe)} projects on the map, nothing urgent."


QUOTE = {'"': "&quot;"}


def guide_xml(projects: list[dict], now: datetime | None = None, hours: int = 12, tz: str = "UTC",
              briefing_hour: int = 7, icon: str | None = None) -> str:
    """Pure: XMLTV with the live segment now and hourly blocks after it (morning briefing at briefing_hour local)."""
    from zoneinfo import ZoneInfo
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    fmt = lambda d: d.strftime("%Y%m%d%H%M%S +0000")
    start = now.replace(minute=0)
    title, desc = segment_title(projects)
    progs = [(start, start + timedelta(hours=1), title, desc)]
    for h in range(1, hours):
        s = start + timedelta(hours=h)
        local_hour = s.astimezone(ZoneInfo(tz)).hour
        t, d = ("Morning briefing", "Overnight summary: deploys, PRs and what is waiting on you.") if local_hour == briefing_hour else \
               ("ShipOps Live", "Live from the War Room: builds, pull requests, deploys and battles as they happen.")
        progs.append((s, s + timedelta(hours=1), t, d))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="shipops">',
           f'  <channel id="{CHANNEL_ID}"><display-name>{escape(CHANNEL_NAME)}</display-name>'
           + (f'<icon src="{escape(icon, QUOTE)}"/>' if icon else "") + '</channel>']
    for s, e, t, d in progs:
        out.append(f'  <programme start="{fmt(s)}" stop="{fmt(e)}" channel="{CHANNEL_ID}">'
                   f'<title>{escape(t)}</title><desc>{escape(d)}</desc><category>Technology</category></programme>')
    out.append("</tv>")
    return "\n".join(out) + "\n"


# --- caster voices (Kokoro TTS through the AI gateway) ------------------------------------------------------------
DEFAULT_TTS_MODEL = "speaches-ai/Kokoro-82M-v1.0-ONNX"
VOICES = {"ROOK": "am_michael", "VERA": "bf_emma", "MACHINE": "af_alloy"}
SPEEDS = {"ROOK": 1.12, "VERA": 1.0, "MACHINE": 1.0}
_SAY = [(re.compile(r"\bPRs\b"), "P.R.s"), (re.compile(r"\bPR\b"), "P.R."), (re.compile(r"\bCI\b"), "C.I."),
        (re.compile(r"\bCPU\b"), "C.P.U."), (re.compile(r"\bVM\b"), "V.M."), (re.compile(r"(\d)M\b"), r"\1 million"),
        (re.compile(r"(\d)K\b"), r"\1 thousand")]


def speakable(text: str | None) -> str | None:
    """Pure: a caster line as the voice should read it, or None if it is not one (empty, too long, control chars).
    Shouted names (SHIPOPS) are lowered so they are read as words, not spelled; PR/CI/CPU are spelled."""
    if not isinstance(text, str):
        return None
    text = " ".join(text.split())
    if not text or len(text) > 240 or any(ord(c) < 32 for c in text):
        return None
    for rx, rep in _SAY:
        text = rx.sub(rep, text)
    return re.sub(r"\b[A-Z][A-Z0-9-]{2,}\b", lambda m: m.group(0).lower(), text)


@lru_cache(maxsize=1)
def machine_lines() -> frozenset[str]:
    """Only the reviewed intercept script can speak in the machines' voice."""
    try:
        script = Path(__file__).parent / "web/static/audio/voices.json"
        lines = json.loads(script.read_text(encoding="utf-8"))["lines"]
        return frozenset(text for role, text in lines.values() if role == "MACHINE")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return frozenset()


VOICE_REFRESH_SECONDS = 15
MAX_VOICE_BYTES = 4 * 1024 * 1024


def _voice_wav(data: bytes) -> bytes | None:
    """Validate PCM for both mixers, finalising a streamed WAV after the bounded read."""
    if len(data) > MAX_VOICE_BYTES or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    # Kokoro's streaming encoder cannot seek back to write the two lengths.
    # Walk padded chunks (including LIST metadata) to find the real data header.
    unknown = 0xffffffff
    size = int.from_bytes(data[4:8], "little")
    if size not in (len(data) - 8, unknown):
        return None
    pos = 12
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos + 4:pos + 8], "little")
        if data[pos:pos + 4] == b"data":
            if size == unknown and length == unknown:
                length = len(data) - pos - 8
                header = bytearray(data[:pos + 8])
                header[4:8] = (len(data) - 8).to_bytes(4, "little")
                header[pos + 4:] = length.to_bytes(4, "little")
                data = bytes(header) + data[pos + 8:]
            elif size == unknown or pos + 8 + length > len(data):
                return None
            break
        pos += 8 + length + length % 2
    else:
        return None
    try:
        with wave.open(io.BytesIO(data)) as audio:
            channels, frames, rate = audio.getnchannels(), audio.getnframes(), audio.getframerate()
            if (audio.getsampwidth() == 2 and channels in (1, 2) and 8000 <= rate <= 96000
                    and 0 < frames <= rate * 60 and length == frames * channels * 2
                    and len(audio.readframes(frames)) == length):
                return data
    except (wave.Error, EOFError, ValueError, RuntimeError):
        pass
    return None


class Voice:
    """Cached gateway speech shared by the dashboard and screensaver. None means use the fallback."""

    def __init__(self, settings: config.Settings | None, per_minute: int = 40, cache: int = 256, timeout: float = 7.0,
                 opener=None):
        self._lock, self._cache, self._times = threading.Lock(), {}, []
        self.per_minute, self.cache_size, self.timeout = per_minute, cache, timeout
        self._open = opener or urllib.request.urlopen
        self._gateway, self.voices = None, {}
        self.refresh(settings)

    def refresh(self, settings: config.Settings | None) -> None:
        """Resolve credentials outside the speech lock. Keep the rate budget across all edits."""
        gateway, voices, error = None, {}, None
        try:
            if settings is not None and settings.get("tv.voice.enabled") is not False:
                url = (settings.get("tv.base_url") or settings.require("llm.base_url")).rstrip("/")
                model = settings.get("tv.voice.model") or DEFAULT_TTS_MODEL
                key = settings.secret(settings.get("tv.voice.key") or settings.require("tv.llm_key"))
                voices = {role: settings.get("tv.voice." + role.lower()) or default for role, default in VOICES.items()}
                if not url.startswith(("https://", "http://")) or not key or not all(
                        isinstance(x, str) for x in (model, key, *voices.values())):
                    raise ValueError
                gateway = (url, model, key)
        except Exception:  # configuration and secret provider errors can contain private details
            voices, error = {}, "voice not configured"
        with self._lock:
            if gateway != self._gateway:
                self._cache.clear()
            elif voices != self.voices:
                self._cache = {k: wav for k, wav in self._cache.items() if voices.get(k[0]) == self.voices.get(k[0])}
            elif gateway:
                return
            self._gateway, self.voices, self.last_error = gateway, voices, error
            self.enabled, self.model = bool(gateway), gateway[1] if gateway else None

    def status(self) -> dict:
        with self._lock:
            # Custom model aliases may themselves be addresses or other private settings.
            model = self.model if self.model in (None, DEFAULT_TTS_MODEL) else "custom"
            return {"enabled": self.enabled, "model": model, "last_error": self.last_error}

    def speak(self, who: str, text: str) -> bytes | None:
        who = who.upper() if isinstance(who, str) else ""
        line = speakable(text)
        if who not in VOICES or not line or (who == "MACHINE" and text not in machine_lines()):
            return None
        key = (who, line)
        with self._lock:
            gateway = self._gateway
            if not gateway:
                return None
            voice = self.voices[who]
            if key in self._cache:
                self._cache[key] = self._cache.pop(key)          # most recently used last
                return self._cache[key]
            now = time.monotonic()
            self._times = [t for t in self._times if now - t < 60]
            if len(self._times) >= self.per_minute:
                return None
            self._times.append(now)
        url, model, token = gateway
        body = {"model": model, "voice": voice, "input": line, "response_format": "wav", "speed": SPEEDS[who]}
        try:
            req = urllib.request.Request(url + "/audio/speech", data=json.dumps(body).encode(),
                                         headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            with self._open(req, timeout=self.timeout) as r:
                wav = _voice_wav(r.read(MAX_VOICE_BYTES + 1))
            error = None if wav else "the gateway did not return a valid WAV"
        except Exception:  # gateway errors can include keys, addresses and the original request
            error = "voice gateway unavailable"
        with self._lock:
            if gateway != self._gateway or voice != self.voices.get(who):
                return None  # the request finished after a settings edit
            self.last_error = error
            if error:
                return None
            self._cache[key] = wav
            while len(self._cache) > self.cache_size:
                self._cache.pop(next(iter(self._cache)))
        return wav


AUDIT_EVENTS = {
    "merge-refused": "gate-refused", "request-refused": "gate-refused", "publish-refused": "gate-refused",
    "refused": "gate-refused", "merged": "merge", "released": "release", "secrets-given": "vault-open",
    "needs-approve": "approval", "request": "dispatch", "request-done": "filed", "request-rejected": "filed",
    "image-build-start": "golden-start", "image-build-done": "golden-ready", "image-build-failed": "golden-failed",
    "retire": "retired", "release-live": "release-live", "release-deployed": "release-deployed",
    "published": "export",
}
FEED_EVENTS = EVENT_TYPES | set(AUDIT_EVENTS.values()) | {
    "harvest", "login-expiring", "login-restored", "resize", "power", "release-state", "needs", "agents",
    "health-restored", "health-failed", "local-model", "runner-start", "runner-end", "builder-start", "builder-end",
    "limit-cleared", "local-unavailable", "local-restored", "ci-job-start", "ci-job-end",
}


COUNTER_EVENTS = frozenset({"harvest", "commit"})
# Past events the TV may recall. Counters, dispatches and security findings are never recalled.
DELIVERY_ACTIONS = {"merged": "merge", "released": "release", "release-deployed": "release-deployed",
                    "release-live": "release-live"}
RECAP_OBSERVED = frozenset({"attack", "repelled", "ci-pass", "ci-fail", "tokens-empty", "limit-cleared",
                            "login", "login-restored", "deploy", "live", "export"})
RECAP_EVENTS = RECAP_OBSERVED | frozenset(DELIVERY_ACTIONS.values())
RECAP_WINDOW = 86400


def recap(kind, name, at, now):
    """One past event: a fixed word, a public project name and a whole second in the last day, or None."""
    if (not isinstance(kind, str) or kind not in RECAP_EVENTS or not slug(name)
            or not number(at) or not 0 <= now - at < RECAP_WINDOW):
        return None
    return {"type": kind, "project": name, "at": int(at)}


def local_day(now, tz):
    """The first second of today and of tomorrow in the lab's time zone. A clock change makes a 23 or 25 hour day."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        zone = ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError, TypeError):
        zone = timezone.utc
    today = datetime.fromtimestamp(now, zone).date()
    return tuple(int(datetime(d.year, d.month, d.day, tzinfo=zone).timestamp()) for d in (today, today + timedelta(days=1)))


def event(kind, name=None, amount=None, source=None):
    if kind not in FEED_EVENTS or (name is not None and not slug(name)):
        raise ValueError("unknown event or project")
    if kind in ("ci-job-start", "ci-job-end"):
        if (not isinstance(source, tuple) or len(source) != 2 or source[0] not in ("macos", "windows", "linux")
                or not count(source[1]) or source[1] == 0):
            raise ValueError("missing CI execution evidence")
        return {"type": kind, "platform": source[0], "unit": source[1]}
    out = {"type": kind}
    if name:
        out["project"] = name
    if count(amount):
        out["amount"] = amount
    # A later board or TV cut must not renew the probe behind this delta.
    if kind in COUNTER_EVENTS and count(amount) and number(source) and timestamp(source) is not None:
        out["probe_at"] = source
    if kind.startswith("health-") and source in ("cluster", "nas", "gate", "vault"):
        out["system"] = source
    if kind.startswith("runner-") and isinstance(source, tuple) and len(source) == 2 and all(map(count, source)):
        out["pool"], out["unit"] = source
    if kind.startswith("builder-") and count(source):
        out["job"] = source
    return out


def replay(record):
    """Re-project a cached event. The journal supplies its own validated ID."""
    kind = record["type"]
    source = None
    if kind in COUNTER_EVENTS:
        source = record.get("probe_at")
    elif kind in ("health-failed", "health-restored"):
        source = record.get("system")
    elif kind in ("ci-job-start", "ci-job-end"):
        source = record.get("platform"), record.get("unit")
    elif kind in ("runner-start", "runner-end"):
        source = record.get("pool"), record.get("unit")
    elif kind in ("builder-start", "builder-end"):
        source = record.get("job")
    return event(kind, record.get("project"), record.get("amount"), source)
