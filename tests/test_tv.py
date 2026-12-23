import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from shipops import config, tv

GT8 = {"name": "gt8", "owner": "personal", "stage": "PR open", "percent": 70, "load": 6.1, "agents": 6,
       "tokens": 410000, "idea": "secret plan", "repo": "org/gt8", "session_url": "https://x"}
WORK = {"name": "wheel-forge", "owner": "nutanix", "stage": "Building", "load": 9.4, "idea": "internal thing"}


def test_sanitize_whitelist_and_work_projects():
    s = tv.sanitize(GT8)
    assert s["tokens"] == "410K" and "idea" not in s and "repo" not in s and "session_url" not in s
    assert tv.sanitize(WORK) == {"name": "wheel-forge", "owner": "nutanix", "stage": "Building", "load": 9.4}


def test_validate_grounding():
    facts = tv.facts_text("pr", GT8, [GT8, WORK])
    names = {"gt8", "wheel-forge"}
    assert tv.validate("Six agents and 70 percent done, gt8 is cooking.", facts, names)
    assert tv.validate("Vera: gt8 at 70 percent, lovely.", facts, names) == "gt8 at 70 percent, lovely."
    assert tv.validate("gt8 just hit 99 percent!", facts, names) is None          # invented number
    assert tv.validate("Watch out for mega-corp-api next.", facts, names) is None  # invented project
    assert tv.validate("see https://evil.example", facts, names) is None
    assert tv.validate("line one\nline two", facts, names) is None
    assert tv.validate("word " * 40, facts, names) is None


def settings():
    return config.Settings(raw={"llm": {"base_url": "https://llm.example/v1", "default_model": "local"},
                                "tv": {"llm_key": "env:TV_TEST_KEY"}}, path="x")


def test_caster_disabled_without_key():
    assert tv.Caster(None).colour("pr", GT8, [GT8], "x") is None
    assert tv.Caster(settings()).enabled is False          # env var not set


def test_caster_calls_model_validates_and_rate_limits(monkeypatch):
    monkeypatch.setenv("TV_TEST_KEY", "k")
    sent = []

    def opener(req, timeout=0):
        sent.append(json.loads(req.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "Rook, gt8 has 6 agents on it, that's a siege."}}]}).encode())
    c = tv.Caster(settings(), min_interval=60, opener=opener)
    line = c.colour("pr", GT8, [GT8, WORK], "GT8 opens a PR!")
    assert line and "siege" in line
    prompt = json.dumps(sent[0])
    assert "secret plan" not in prompt and "internal thing" not in prompt and "org/gt8" not in prompt
    assert c.colour("deploy", GT8, [GT8], "other") is None          # rate limited
    assert c.colour("pr", GT8, [GT8, WORK], "GT8 opens a PR!") == line  # cached


def test_guide_is_valid_xmltv_with_briefing():
    xml = tv.guide_xml([{**WORK, "busyness": "overloaded"}, GT8], now=datetime(2026, 11, 16, 20, 10, tzinfo=timezone.utc),
                       tz="Australia/Perth")
    root = ET.fromstring(xml)
    progs = root.findall("programme")
    assert root.find("channel").get("id") == tv.CHANNEL_ID and len(progs) == 12
    assert progs[0].find("title").text == "Base under attack: wheel-forge"
    briefing = [p for p in progs if p.find("title").text == "Morning briefing"]
    assert briefing and briefing[0].get("start").startswith("20261116230000")   # 07:00 AWST
    assert "internal thing" not in xml


def test_dashboard_tv_routes_demo():
    import asyncio
    from shipops import dashboard as d
    app = d.build_app(demo=True)

    def get(path, qs=b""):
        out = {"body": b""}
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(m):
            if m["type"] == "http.response.start":
                out["status"] = m["status"]
            elif m["type"] == "http.response.body":
                out["body"] += m.get("body", b"")
        asyncio.run(app({"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": qs,
                         "headers": [], "scheme": "http", "server": ("t", 80), "client": ("127.0.0.1", 1), "root_path": ""}, receive, send))
        return out
    r = get("/api/tv/colour", b"type=pr&project=gt8&said=hi")
    assert r["status"] == 200 and json.loads(r["body"])["line"] is None
    g = get("/tv/guide.xml")
    assert g["status"] == 200 and ET.fromstring(g["body"]).tag == "tv"


# --- caster voices -----------------------------------------------------------------------------------------------
import io as _io
import json as _json
import wave as _wave


def _wav(samples=2400, rate=24000, ch=1) -> bytes:
    b = _io.BytesIO()
    with _wave.open(b, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x10\x00" * samples * ch)
    return b.getvalue()


class _Resp:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, limit=None):
        return self.data[:limit]


def _voice_settings(**tv_extra):
    from shipops import config
    return config.Settings(raw={"llm": {"base_url": "http://gw.example/v1"},
                                "tv": {"llm_key": "env:TVK", **tv_extra}})


def test_speakable_reads_names_as_words_and_spells_acronyms():
    from shipops import tv
    assert tv.speakable("SHIPOPS opens a PR, 1.2M tokens!") == "shipops opens a P.R., 1.2 million tokens!"
    assert tv.speakable("CI fails at MILES-PLANNER, load on the CPU") == "C.I. fails at miles-planner, load on the C.P.U."
    assert tv.speakable("  two   spaces ") == "two spaces"
    assert tv.speakable("") is None and tv.speakable("x" * 241) is None and tv.speakable("a\x07b") is None
    assert tv.speakable(None) is None


def test_voice_calls_the_gateway_once_per_line_with_each_casters_voice(monkeypatch):
    from shipops import tv
    monkeypatch.setenv("TVK", "k")
    sent = []

    def opener(req, timeout):
        sent.append((req.full_url, _json.loads(req.data), req.headers["Authorization"]))
        return _Resp(_wav())
    v = tv.Voice(_voice_settings(), opener=opener)
    assert v.enabled and v.model == tv.DEFAULT_TTS_MODEL
    assert v.speak("ROOK", "SHIPOPS goes live!")[:4] == b"RIFF"
    assert v.speak("rook", "SHIPOPS goes live!")                     # cached
    v.speak("VERA", "Clean deploy.")
    assert [b["voice"] for _, b, _ in sent] == ["am_michael", "bf_emma"]
    assert sent[0][0] == "http://gw.example/v1/audio/speech" and sent[0][2] == "Bearer k"
    assert sent[0][1]["input"] == "shipops goes live!" and sent[0][1]["response_format"] == "wav"
    assert v.speak("BOB", "who?") is None and v.speak("ROOK", "") is None


def test_voice_is_off_or_silent_without_raising(monkeypatch):
    from shipops import tv
    monkeypatch.setenv("TVK", "k")
    assert not tv.Voice(None).enabled
    assert not tv.Voice(_voice_settings(voice={"enabled": False})).enabled
    off = tv.Voice(__import__("shipops.config", fromlist=["Settings"]).Settings(raw={}))
    assert not off.enabled and "not configured" in off.status()["last_error"]

    def boom(req, timeout):
        raise OSError("model not allowed for this key")
    v = tv.Voice(_voice_settings(voice={"rook": "am_adam"}), opener=boom)
    assert v.speak("ROOK", "hello") is None and v.status()["last_error"] == "voice gateway unavailable"
    html = tv.Voice(_voice_settings(), opener=lambda req, timeout: _Resp(b"<html>"))
    assert html.speak("ROOK", "hello") is None and "WAV" in html.status()["last_error"]
    capped = tv.Voice(_voice_settings(), per_minute=2, opener=lambda req, timeout: _Resp(_wav()))
    assert capped.speak("ROOK", "a") and capped.speak("ROOK", "b") and capped.speak("ROOK", "c") is None
    assert capped.speak("ROOK", "a")                                    # cached lines still play



def test_machine_voice_reads_only_the_reviewed_script(monkeypatch):
    from shipops import settings_edit
    from tools.render_radio import AUDIO, READERS

    monkeypatch.setenv("TVK", "k")
    calls = []

    def speech(req, timeout):
        calls.append(json.loads(req.data))
        return _Resp(_wav())

    lines = json.loads((AUDIO / "voices.json").read_text())["lines"]
    engine = tv.Voice(_voice_settings(), opener=speech, per_minute=len(lines))
    for key, (role, line) in lines.items():
        assert (AUDIO / f"field-{key}.ogg").read_bytes().startswith(b"OggS")
        assert engine.speak(role, line)
        assert (calls[-1]["voice"], calls[-1]["speed"]) == READERS[role][:2]
        assert (line in tv.machine_lines()) == (role == "MACHINE")
    assert not engine.speak("machine", "read this unreviewed text")
    assert not engine.speak("MACHINE", lines["rook"][1])
    assert len(calls) == len(lines)
    saved = settings_edit.section("tv", {"tv.voice.machine": "af_sarah"}, {})
    assert saved["tv"]["voice"]["machine"] == "af_sarah"
    other = tv.Voice(_voice_settings(voice={"machine": "af_sarah"}), opener=speech)
    assert other.speak("machine", lines["empty"][1])
    assert calls[-1]["voice"] == "af_sarah"
    assert other.speak("vera", lines["vera"][1])
    assert calls[-1]["voice"] == "bf_emma"


def test_muttered_lines_are_reviewed_and_say_nothing_about_the_lab(monkeypatch):
    from shipops import dashboard
    from tools.render_radio import AUDIO

    monkeypatch.setenv("TVK", "k")
    lines = json.loads((AUDIO / "voices.json").read_text())["lines"]
    muttered = [text for key, (_, text) in lines.items() if key.startswith("mutter")]
    names = {str(p["name"]).lower() for p in (tv.project(dashboard.project_view(r)) for r in dashboard.DEMO)}
    engine = tv.Voice(_voice_settings(), opener=lambda req, timeout: _Resp(_wav()), per_minute=len(muttered))
    assert len(muttered) == 34
    for text in muttered:
        assert text in tv.machine_lines() and engine.speak("MACHINE", text)
        assert not engine.speak("MACHINE", text + " Really.")
        assert not re.search(r"\d|[{}]", text)
        assert not names & set(re.findall(r"[a-z0-9-]+", text.lower()))


def test_human_field_reports_stay_in_character():
    for line in ("You're absolutely right.", "You’re absolutely right.", "Good catch!",
                 "Great question.", "Would you like me to explain?", "As an AI, I can help.",
                 "Let us delve into the queue.", "That gate is load bearing.", "Leveraging the reserve now.",
                 "It's not a delay — it's a pause."):
        assert tv.validate(line, "", set()) is None
    assert tv.validate("The crew is waiting on the commander.", "", set())
