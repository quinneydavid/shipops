"""Live TTS reloads and fallbacks without a speech service."""
import io
import json
import time
import wave
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, tv


def clip(samples=30, width=2, rate=24000):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, width, rate, samples, "NONE", ""))
        wav.writeframes(b"\x01" * width * samples)
    return out.getvalue()


def settings(**values):
    return config.Settings(raw={"tv": {"base_url": "https://speech.example/v1", "llm_key": "env:TEST_TTS",
                                       "voice": values}})


def test_reload_live_settings_and_keep_unaffected_voices(monkeypatch):
    now, calls, shared = [0], [], {}
    current = {}

    def gateway(req, timeout):
        calls.append((json.loads(req.data)["voice"], req.headers["Authorization"]))
        return io.BytesIO(clip())

    monkeypatch.setattr(tv.urllib.request, "urlopen", gateway)
    monkeypatch.setattr(config, "load", lambda: config.Settings(raw=current))
    monkeypatch.setattr(dashboard, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))
    monkeypatch.setenv("TEST_TTS", "first")
    a, b = [TestClient(dashboard.build_app(shared=shared, pipeline_collect=lambda _: None)) for _ in range(2)]
    role = {"who": "MACHINE", "text": next(iter(tv.machine_lines()))}
    path = "/api/tv/voice"
    result = a.get(path, params=role)
    assert result.status_code == 204 and result.headers["X-Shipops-Voice"] == "none"
    current.update(settings().raw)
    assert a.get(path, params=role).status_code == 204
    now[0] += tv.VOICE_REFRESH_SECONDS
    result = b.get(path, params=role)
    assert result.content == clip() and "no-store" in result.headers["cache-control"]
    assert a.get(path, params=role).content == clip()
    assert a.get(path, params={"text": "Signal clear"}).content == clip()
    current["tv"]["voice"]["machine"] = "af_sarah"
    now[0] += tv.VOICE_REFRESH_SECONDS
    assert a.get(path, params=role).content == clip()
    assert b.get(path, params={"text": "Signal clear"}).content == clip()
    assert [voice for voice, _ in calls] == ["af_alloy", "am_michael", "af_sarah"]
    monkeypatch.setenv("TEST_TTS", "second")
    now[0] += tv.VOICE_REFRESH_SECONDS
    assert a.get(path, params=role).content == clip()
    assert calls[-1] == ("af_sarah", "Bearer second")
    current["tv"]["voice"]["enabled"] = False
    now[0] += tv.VOICE_REFRESH_SECONDS
    assert b.get(path, params=role).status_code == 204 and len(calls) == 4


def test_live_failure_reports_only_safe_status_and_recovers(monkeypatch):
    attempts = []

    def gateway(req, timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            raise OSError("private message at speech.example 192.0.2.8 Bearer sensitive")
        return io.BytesIO(clip())

    monkeypatch.setenv("TEST_TTS", "sensitive")
    monkeypatch.setattr(tv.urllib.request, "urlopen", gateway)
    monkeypatch.setattr(config, "load", lambda: settings(model="private.example/sensitive"))
    client = TestClient(dashboard.build_app(pipeline_collect=lambda _: None))
    line = "/api/tv/voice?text=Signal"
    response = client.get(line)
    assert response.status_code == 204 and response.content == b""
    assert response.headers["X-Shipops-Voice"] == "none"
    assert client.get("/api/tv").json()["voice"] == {
        "enabled": True, "model": "custom", "last_error": "voice gateway unavailable"}
    assert client.get(line).content == clip()
    assert client.get("/api/tv").json()["voice"]["last_error"] is None
    assert len(attempts) == 2 and max(attempts) < 9
    monkeypatch.delenv("TEST_TTS")
    assert tv.Voice(settings()).status() == {"enabled": False, "model": None, "last_error": "voice not configured"}


@pytest.mark.parametrize("invalid", [
    b"RIFF\x04\x00\x00\x00WAVE", clip()[:-2], clip(samples=0), clip(width=1), clip(rate=1),
    clip()[:40] + (1024).to_bytes(4, "little") + clip()[44:],
    b"x" * (tv.MAX_VOICE_BYTES + 1),
])
def test_bad_audio_is_never_cached(monkeypatch, invalid):
    monkeypatch.setenv("TEST_TTS", "test")
    replies = iter((invalid, clip()))
    voice = tv.Voice(settings(), opener=lambda req, timeout: io.BytesIO(next(replies)))
    assert voice.speak("VERA", "Ready") is None
    assert "WAV" in voice.status()["last_error"]
    assert voice.speak("VERA", "Ready") == clip() == voice.speak("VERA", "Ready")
    assert voice.status()["last_error"] is None


def test_edit_during_synthesis_discards_old_response_and_preserves_budget(monkeypatch):
    monkeypatch.setenv("TEST_TTS", "test")
    calls = []

    def gateway(req, timeout):
        calls.append(json.loads(req.data)["voice"])
        if len(calls) == 1:
            voice.refresh(settings(rook="am_adam"))
        return io.BytesIO(clip())

    voice = tv.Voice(settings(), opener=gateway, per_minute=2)
    assert voice.speak("ROOK", "Signal") is None
    assert voice.speak("ROOK", "Signal") == clip()
    voice.refresh(settings(rook="am_adam"))
    assert voice.speak("ROOK", "Other") is None
    assert calls == ["am_michael", "am_adam"]


def test_streaming_encoder_lengths_are_finalised_before_caching(monkeypatch):
    monkeypatch.setenv("TEST_TTS", "test")
    # A padded chunk even contains a decoy marker. Only chunk boundaries count.
    meta = b"JUNK" + (5).to_bytes(4, "little") + b"data!\x00"
    normal = clip()
    expected = b"RIFF" + (len(normal) + len(meta) - 8).to_bytes(4, "little") + normal[8:36] + meta + normal[36:]
    unknown = b"\xff" * 4
    streamed = b"RIFF" + unknown + normal[8:36] + meta + b"data" + unknown + normal[44:]
    replies = iter([streamed])
    voice = tv.Voice(settings(), opener=lambda req, timeout: io.BytesIO(next(replies)))
    assert voice.speak("VERA", "Ready") == expected
    assert voice.speak("VERA", "Ready") == expected
    assert tv._voice_wav(streamed[:-1]) is None
    assert tv._voice_wav(streamed[:4] + expected[4:8] + streamed[8:]) is None
    assert tv._voice_wav(streamed[:8] + expected[8:]) is None


@pytest.mark.parametrize("blocked", ["settings", "key"])
def test_tv_status_uses_shared_cache_while_voice_refresh_is_blocked(monkeypatch, blocked):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    now, calls, shared = [0], [], {}
    waiting, release = Event(), Event()

    def record(step):
        calls.append(step)
        if now[0] and step == blocked and not waiting.is_set():
            waiting.set()
            release.wait(10)

    def load():
        record("settings")
        s = settings(model="new-model" if now[0] else tv.DEFAULT_TTS_MODEL)
        s.raw["tv"]["stream_url"] = "/tv/stream.m3u8"
        return s

    def resolve(ref, cfg):
        record("key")
        return "test"

    monkeypatch.delenv("SHIPOPS_TV_STREAM_URL", raising=False)
    monkeypatch.setattr(config, "load", load)
    monkeypatch.setattr(config, "resolve_secret", resolve)
    monkeypatch.setattr(dashboard, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))
    monkeypatch.setattr(tv.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(clip()))
    a, b = [TestClient(dashboard.build_app(shared=shared, pipeline_collect=lambda _: None)) for _ in range(2)]
    assert a.get("/api/tv/voice?text=Ready").content == clip()
    now[0] += tv.VOICE_REFRESH_SECONDS
    with ThreadPoolExecutor(max_workers=2) as pool:
        refresh = pool.submit(a.get, "/api/tv/voice?text=Ready")
        try:
            assert waiting.wait(3)
            status = pool.submit(b.get, "/api/tv").result(timeout=3).json()
            assert status["voice"]["model"] == tv.DEFAULT_TTS_MODEL
            assert status["stream_url"] == "/tv/stream.m3u8"
        finally:
            release.set()
        assert refresh.result().content == clip()
    assert b.get("/api/tv").json()["voice"]["model"] == "custom"
    assert calls.count("key") == 2
    assert calls.count("settings") == 4  # two speech refreshes and two independent status reads


def test_player_reads_current_settings_during_first_voice_load_and_between_refreshes(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    waiting, release = Event(), Event()
    shared, reads, resolutions = {}, [], []
    player = {"enabled": True, "stream_url": "/tv/one.m3u8"}

    def load():
        reads.append(1)
        if not player:
            raise config.ConfigError("unavailable")
        s = settings()
        s.raw["tv"].update(player)
        return s

    def resolve(*args):
        resolutions.append(1)
        waiting.set()
        release.wait(10)
        return "test"

    monkeypatch.delenv("SHIPOPS_TV_STREAM_URL", raising=False)
    monkeypatch.setattr(config, "load", load)
    monkeypatch.setattr(config, "resolve_secret", resolve)
    monkeypatch.setattr(dashboard, "time", SimpleNamespace(monotonic=lambda: 100, time=time.time))
    a, b = [TestClient(dashboard.build_app(shared=shared, pipeline_collect=lambda _: None)) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(a.get, "/api/tv")
        try:
            assert waiting.wait(3)
            status = pool.submit(b.get, "/api/tv").result(timeout=3).json()
            assert status["enabled"] and status["stream_url"] == "/tv/one.m3u8"
        finally:
            release.set()
        assert first.result().json()["voice"]["enabled"]
    player["stream_url"] = "/tv/two.m3u8"
    assert b.get("/api/tv").json()["stream_url"] == "/tv/two.m3u8"
    player["enabled"] = False
    assert not a.get("/api/tv").json()["enabled"]
    player.clear()
    monkeypatch.setenv("SHIPOPS_TV_STREAM_URL", "/tv/backup.m3u8")
    assert a.get("/api/tv").json()["stream_url"] == "/tv/backup.m3u8"
    assert len(reads) == 5 and len(resolutions) == 1
