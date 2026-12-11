"""ShipOps TV pieces that need no GPU: the sanitised feed, two casters written by the local model, the XMLTV guide.

Feed      only whitelisted numbers and labels per project (name, stage, percent, load, agents, tokens, model name,
          commits, CI). Never ideas, requests, prompts, repo URLs, code or secrets; Nutanix (work) projects show
          only their name, stage and busy label (no numbers).
Casters   two original personas. "Rook" calls the play (the War Room's template line, instant); "Vera" adds colour
          written by the local model through LiteLLM (own low-rate key). Every model line is checked: one sentence,
          short, no links/code, every number in it must appear in the facts (no invented numbers), every project
          name must be a real one. Anything that fails is dropped; the template line stands alone.
Voices    Kokoro TTS through the AI gateway (tv.voice.*): Rook and Vera each have a voice; the browser War Room plays
          them and the TV renderer mixes them into the stream's audio.
Guide     XMLTV for Dispatcharr / Plex: one channel, "now" from the latest big moment, then hourly blocks.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from . import config

CHANNEL_ID = "shipops.war-room"
CHANNEL_NAME = "ShipOps War Room"
PERSONAS = {
    "Rook": "play-by-play caster: fast, punchy, excited, short sentences",
    "Vera": "colour commentator: dry wit, a former engineer, explains why a moment matters",
}
SAFE_FIELDS = ("name", "owner", "stage", "percent", "busyness", "load", "agents", "tokens", "model", "harness",
               "commits_today", "ci", "state")
EVENT_TYPES = {"deploy", "pr", "attack", "repelled", "new", "stage", "login", "ci-pass", "ci-fail", "commit", "weather"}
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def sanitize(p: dict) -> dict:
    """Pure: the only project facts that may reach the model, the screen or the guide."""
    out = {k: p.get(k) for k in SAFE_FIELDS if p.get(k) not in (None, "", [])}
    if p.get("discreet"):                     # owners in tv.discreet_owners (e.g. work): name, stage, busy label; no numbers
        out = {k: out[k] for k in ("name", "owner", "stage", "state", "busyness") if k in out}
    if isinstance(out.get("tokens"), (int, float)):
        t = out["tokens"]
        out["tokens"] = f"{t / 1e6:.1f}M" if t >= 1e6 else f"{round(t / 1e3)}K" if t >= 1e3 else str(t)
    return out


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
            "You are Vera, the colour commentator on ShipOps TV, a live esports-style show where software projects are "
            "bases in a strategy game (commits = soldiers, pull requests = tanks, deploys = convoys, high CPU = raiders). "
            f"Style: {PERSONAS['Vera']}. Your partner Rook just called the play. Reply with ONE sentence, at most 22 "
            "words, that adds colour or context. Use ONLY the facts given; do not invent numbers, names or events. "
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
    safe = [sanitize(p) for p in projects]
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
VOICES = {"ROOK": "am_michael", "VERA": "bf_emma"}        # Rook: American, fast; Vera: British, dry
SPEEDS = {"ROOK": 1.12, "VERA": 1.0}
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


class Voice:
    """The casters' voices: a line -> WAV (24 kHz mono) from the gateway's /audio/speech. Cached, capped per minute,
    off when not configured (tv.voice.enabled: false, or no gateway/key). Never raises: None = no voice now."""

    def __init__(self, settings: config.Settings | None, per_minute: int = 40, cache: int = 256, timeout: float = 20.0,
                 opener=None):
        self.enabled, self.last_error, self.model = False, None, None
        self._lock, self._cache, self._times = threading.Lock(), {}, []
        self.per_minute, self.cache_size, self.timeout = per_minute, cache, timeout
        self._open = opener or urllib.request.urlopen
        if settings is None:
            return
        try:
            if settings.get("tv.voice.enabled") is False:
                return
            self.url = settings.get("tv.base_url") or settings.require("llm.base_url")
            self.model = settings.get("tv.voice.model") or DEFAULT_TTS_MODEL
            self._key = settings.secret(settings.get("tv.voice.key") or settings.require("tv.llm_key"))
            self.voices = {"ROOK": settings.get("tv.voice.rook") or VOICES["ROOK"],
                           "VERA": settings.get("tv.voice.vera") or VOICES["VERA"]}
            self.enabled = True
        except Exception as exc:  # noqa: BLE001 - voices are optional; the browser falls back to its own speech
            self.last_error = f"not configured: {exc}"

    def status(self) -> dict:
        return {"enabled": self.enabled, "model": self.model, "last_error": self.last_error}

    def speak(self, who: str, text: str) -> bytes | None:
        who = who.upper() if isinstance(who, str) else ""
        line = speakable(text)
        if not self.enabled or who not in VOICES or not line:
            return None
        key = (who, line)
        now = time.time()
        with self._lock:
            if key in self._cache:
                self._cache[key] = self._cache.pop(key)          # most recently used last
                return self._cache[key]
            self._times = [t for t in self._times if now - t < 60]
            if len(self._times) >= self.per_minute:
                return None
            self._times.append(now)
        body = {"model": self.model, "voice": self.voices[who], "input": line, "response_format": "wav",
                "speed": SPEEDS[who]}
        req = urllib.request.Request(self.url.rstrip("/") + "/audio/speech", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        try:
            with self._open(req, timeout=self.timeout) as r:
                wav = r.read()
        except Exception as exc:  # noqa: BLE001 - busy GPU, model not on the key: no voice for this line
            self.last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
            return None
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            self.last_error = "the gateway did not return a WAV"
            return None
        self.last_error = None
        with self._lock:
            self._cache[key] = wav
            while len(self._cache) > self.cache_size:
                self._cache.pop(next(iter(self._cache)))
        return wav
