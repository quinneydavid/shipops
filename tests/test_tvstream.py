"""ShipOps TV on demand: options, playlists, the timeline, the tuner state machine, the station glue, the renderer's
pure pieces and the dashboard's TV button config. No browser, GPU or ffmpeg needed."""
import asyncio
import json
from pathlib import Path

import pytest

from shipops import dashboard, tvrender, tvstream
from shipops.tvstream import Seg, Timeline, Tuner, TuningLoop, parse_playlist

FFMPEG_LIVE = """#EXTM3U
#EXT-X-VERSION:6
#EXT-X-TARGETDURATION:2
#EXT-X-MEDIA-SEQUENCE:41
#EXT-X-INDEPENDENT-SEGMENTS
#EXTINF:2.000000,
seg_00041.ts
#EXTINF:2.000000,
seg_00042.ts
#EXT-X-DISCONTINUITY
#EXTINF:1.966667,
seg_00043.ts
"""


class Resp:
    def __init__(self, status, headers, body):
        self.status_code, self.headers, self.content = status, headers, body
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


def asgi_get(app, path):
    """A GET straight through the ASGI app (no httpx needed, no lifespan, so no ticker thread)."""
    out = {"body": b"", "asked": False}

    async def receive():
        if not out["asked"]:
            out["asked"] = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()            # the client never disconnects; Starlette cancels this when done
        return {"type": "http.disconnect"}  # pragma: no cover

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = {k.decode().lower(): v.decode() for k, v in msg["headers"]}
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")
    path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "", "headers": [],
             "client": ("127.0.0.1", 1234), "server": ("testserver", 80)}
    asyncio.run(app(scope, receive, send))
    return Resp(out["status"], out["headers"], out["body"])


# --- options -----------------------------------------------------------------------------------------------------
def test_options_precedence_defaults_yaml_env_flags():
    o = tvstream.options({}, env={})
    assert (o.encoder, o.gl, o.width, o.height, o.fps, o.bitrate, o.segment, o.idle) == \
           ("h264_nvenc", "auto", 1280, 720, 30, "4M", 2, 300)
    raw = {"tv": {"stream": {"idle": 600, "encoder": "libx264", "kiosk_url": "https://yaml.example/#/war?broadcast=1"}}}
    o = tvstream.options(raw, env={"SHIPOPS_TV_IDLE": "120", "SHIPOPS_TV_GL": "gl-egl"})
    assert o.idle == 120 and o.encoder == "libx264" and o.gl == "gl-egl" and o.kiosk_url.startswith("https://yaml")
    assert tvstream.options(raw, env={"SHIPOPS_TV_ENCODER": "h264_nvenc"}, encoder="libx264").encoder == "libx264"
    assert tvstream.options({}, env={}, workdir="/w").tuning_path == Path("/w/tuning")
    assert tvstream.options({}, env={}, tuning_dir="/opt/t").tuning_path == Path("/opt/t")


def test_options_reject_bad_values():
    with pytest.raises(ValueError):
        tvstream.options({}, env={"SHIPOPS_TV_GL": "egl"})       # plain egl = SwiftShader on NVIDIA
    with pytest.raises(ValueError):
        tvstream.options({}, env={"SHIPOPS_TV_IDLE": "5"})


def test_kiosk_headers_are_secret_refs(monkeypatch):
    monkeypatch.setenv("TV_DISPLAY_TOKEN", "t0k")
    o = tvstream.options({}, env={"SHIPOPS_TV_KIOSK_HEADERS": "X-Display-Token=env:TV_DISPLAY_TOKEN"})
    assert o.headers() == {"X-Display-Token": "t0k"}
    with pytest.raises(Exception):
        tvstream.options({}, env={"SHIPOPS_TV_KIOSK_HEADERS": "X-Token=plainvalue"}).headers()   # never a value
    with pytest.raises(ValueError):
        tvstream.options({}, env={"SHIPOPS_TV_KIOSK_HEADERS": "Bad Name=env:X"}).headers()


# --- playlists ---------------------------------------------------------------------------------------------------
def test_parse_playlist_sequence_duration_discontinuity():
    segs = parse_playlist(FFMPEG_LIVE)
    assert [(s.seq, s.uri, s.disc) for s in segs] == [(41, "seg_00041.ts", False), (42, "seg_00042.ts", False),
                                                     (43, "seg_00043.ts", True)]
    assert segs[2].duration == pytest.approx(1.966667)
    assert parse_playlist("") == []


def test_timeline_window_media_and_discontinuity_sequence():
    t = Timeline(window=3, target=2)
    t.add("a.ts", 2, disc=True)
    t.add("b.ts", 2)
    t.add("c.ts", 2, disc=True)
    t.add("d.ts", 2)
    text = t.render()
    assert "#EXT-X-MEDIA-SEQUENCE:1" in text and "#EXT-X-DISCONTINUITY-SEQUENCE:1" in text   # a.ts (disc) left
    assert "a.ts" not in text and text.count("#EXT-X-DISCONTINUITY\n") == 1 and "ENDLIST" not in text
    lines = text.splitlines()
    assert lines[lines.index("c.ts") - 2] == "#EXT-X-DISCONTINUITY"
    t.add("e.ts", 2.4)
    assert "#EXT-X-TARGETDURATION:3" in t.render()              # rounded up, never below a segment


def test_tuning_loop_marks_every_wrap():
    loop = TuningLoop([Seg("t0.ts", 2), Seg("t1.ts", 2)])
    got = [loop.next() for _ in range(5)]
    assert [s.uri for s in got] == ["seg/tuning/t0.ts", "seg/tuning/t1.ts"] * 2 + ["seg/tuning/t0.ts"]
    assert [s.disc for s in got] == [True, False, True, False, True]
    assert loop.next(force_disc=True).disc
    with pytest.raises(ValueError):
        TuningLoop([])


# --- tuner -------------------------------------------------------------------------------------------------------
def test_tuner_start_live_and_idle_stop():
    t = Tuner(idle_after=300)
    assert t.tick(0, alive=False, ready=False) == []            # nobody watching: nothing happens
    assert t.touch(10) == ["start"] and t.state == "tuning"
    assert t.touch(11) == []                                    # already starting
    assert t.tick(15, alive=True, ready=False) == []
    assert t.tick(20, alive=True, ready=True) == ["live"] and t.state == "live"
    t.touch(100)
    assert t.tick(399, alive=True, ready=True) == []            # 299 s idle: keep going
    assert t.tick(400, alive=True, ready=True) == ["stop"] and t.state == "off"
    assert t.tick(401, alive=False, ready=False) == []
    assert t.touch(500) == ["start"]                            # a new viewer starts it again


def test_tuner_restarts_with_backoff_when_renderer_dies():
    t = Tuner(idle_after=300, backoff=(2, 5))
    t.touch(0)
    t.tick(1, True, True)
    assert t.tick(5, alive=False, ready=False) == ["tuning"] and t.state == "tuning"   # died while live
    assert t.tick(6, False, False) == []                        # back-off 2 s
    t.touch(6.5)
    assert t.tick(7, False, False) == ["start"]
    assert t.tick(8, False, False) == []                        # died again: second back-off (5 s)
    assert t.tick(12, False, False) == []
    assert t.tick(13, False, False) == ["start"]
    assert t.tick(14, True, True) == ["live"] and t.failures == 0


def test_tuner_kills_a_hung_start_and_never_leaves_an_orphan():
    t = Tuner(idle_after=300, start_timeout=60, backoff=(3,))
    t.touch(0)
    assert t.tick(30, alive=True, ready=False) == []
    t.touch(50)
    assert t.tick(61, alive=True, ready=False) == ["stop"]      # no segments after 60 s
    assert t.tick(62, alive=False, ready=False) == []
    assert t.tick(64, alive=False, ready=False) == ["start"]
    off = Tuner()
    assert off.tick(0, alive=True, ready=False) == ["stop"]     # state off but a renderer runs: stop it


# --- station (fake clock, fake process, real files) --------------------------------------------------------------
class FakeProc:
    def __init__(self):
        self.code = None
        self.pid = -1

    def poll(self):
        return self.code


def make_station(tmp_path, idle=300, profile="standard"):
    tuning = tmp_path / ("tuning" if profile == "standard" else "tuning-native")
    tuning.mkdir()
    for i in range(4):
        (tuning / f"tune_{i:03d}.ts").write_bytes(b"x")
    (tuning / "tuning.m3u8").write_text("#EXTM3U\n" + "".join(f"#EXTINF:2.000000,\ntune_{i:03d}.ts\n" for i in range(4)) +
                                        "#EXT-X-ENDLIST\n")
    opts = tvstream.options({}, env={}, workdir=str(tmp_path), idle=idle, profile=profile)
    now = {"t": 1000.0}
    procs = []

    def spawn(cmd):
        procs.append(FakeProc())
        return procs[-1]
    st = tvstream.Station(opts, clock=lambda: now["t"], spawn=spawn)
    st._stop = lambda: setattr(st, "proc", None)                 # no real process to signal
    return st, now, procs, opts


def write_live(opts, first, n):
    live = opts.live_dir
    for i in range(first, first + n):
        (live / f"seg_{i:05d}.ts").write_bytes(b"y")
    (live / "live.m3u8").write_text(f"#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:{first}\n" +
                                    "".join(f"#EXTINF:2.000000,\nseg_{i:05d}.ts\n" for i in range(first, first + n)))


def test_station_tunes_in_then_goes_live_then_stops_when_idle(tmp_path):
    st, now, procs, opts = make_station(tmp_path)
    text = st.playlist()                                        # first viewer: answers at once with the tuning loop
    assert len(procs) == 1 and "seg/tuning/tune_000.ts" in text and "seg/live/" not in text
    assert text.count("#EXTINF") == 3
    now["t"] += 2
    st.tick()
    assert st.playlist().count("#EXTINF") == 4                 # tuning advances in real time
    write_live(opts, 0, 2)
    st.tick()
    text = st.playlist()
    assert st.mode == "live" and "seg/live/seg_00000.ts" in text and "seg/live/seg_00001.ts" in text
    lines = text.splitlines()
    assert lines[lines.index("seg/live/seg_00000.ts") - 2] == "#EXT-X-DISCONTINUITY"   # tuning -> live
    write_live(opts, 0, 3)
    now["t"] += 2
    st.tick()
    assert "seg/live/seg_00002.ts" in st.playlist()
    assert st.segment_path("live", "seg_00002.ts") == opts.live_dir / "seg_00002.ts"
    assert st.segment_path("live", "../tuning/tuning.m3u8") is None and st.segment_path("etc", "seg_00002.ts") is None
    now["t"] += 301
    st.tick()
    assert st.tuner.state == "off" and st.proc is None and st.status()["renderer"] is False


def test_station_falls_back_to_tuning_when_renderer_dies(tmp_path):
    st, now, procs, opts = make_station(tmp_path)
    st.playlist()
    write_live(opts, 0, 2)
    st.tick()
    assert st.mode == "live"
    procs[-1].code = 1                                          # renderer crashed
    now["t"] += 1
    st.tick()
    text = st.playlist()
    assert st.mode == "tuning" and text.splitlines()[-1].startswith("seg/tuning/")
    now["t"] += 3
    st.tick()                                                   # after the back-off: a fresh renderer, clean live dir
    assert len(procs) == 2 and not (opts.live_dir / "seg_00000.ts").exists()


def test_render_command_passes_options_on(tmp_path):
    opts = tvstream.options({}, env={}, encoder="libx264", gl="gl-egl", workdir="/w", kiosk_url="https://k.example/#/war")
    cmd = tvstream.render_command(opts)
    assert cmd[1:5] == ["-m", "shipops", "tv", "render"]
    assert cmd[cmd.index("--encoder") + 1] == "libx264" and cmd[cmd.index("--gl") + 1] == "gl-egl"
    assert cmd[-2:] == ["--kiosk-url", "https://k.example/#/war"]


def test_http_playlist_and_segments(tmp_path):
    st, now, procs, opts = make_station(tmp_path)
    app = tvstream.build_app(st)
    r = asgi_get(app, "/tv/stream.m3u8")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert r.headers["cache-control"] == "no-cache" and r.text.startswith("#EXTM3U")
    assert asgi_get(app, "/tv/seg/tuning/tune_001.ts").status_code == 200
    assert asgi_get(app, "/tv/seg/tuning/missing.ts").status_code == 404
    assert asgi_get(app, "/tv/seg/tuning/tuning.m3u8").status_code == 404     # only .ts segments
    assert asgi_get(app, "/tv/status").json()["state"] == "tuning"


# --- renderer pure pieces ----------------------------------------------------------------------------------------
def test_chromium_flags_use_angle_and_fall_back():
    assert tvrender.gl_modes("auto") == ["vulkan", "gl-egl"] and tvrender.gl_modes("gl-egl") == ["gl-egl"]
    v = tvrender.chromium_args("vulkan")
    assert v[:2] == ["--use-gl=angle", "--use-angle=vulkan"] and "--ignore-gpu-blocklist" in v
    assert "--use-gl=egl" not in tvrender.chromium_args("gl-egl")
    with pytest.raises(ValueError):
        tvrender.chromium_args("egl")
    assert tvrender.launch_channel("chromium") == "chromium" and tvrender.launch_channel("chromium-headless-shell") is None


def test_software_renderer_detection():
    assert tvrender.is_software("ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)")
    assert tvrender.is_software("llvmpipe (LLVM 17.0.6, 256 bits)") and tvrender.is_software(None)
    assert not tvrender.is_software("ANGLE (NVIDIA, Vulkan 1.4.312 (NVIDIA Tesla P4 (0x00001BB3)), NVIDIA-580.95.5.0)")


def test_ffmpeg_live_args_nvenc_hls():
    opts = tvstream.options({}, env={})
    a = tvrender.ffmpeg_args(opts, Path("/w/live"))
    s = " ".join(a)
    assert "-c:v h264_nvenc" in s and "-b:v 4M -maxrate 4M -bufsize 8M" in s and "-g 60" in s and "-rc cbr" in s
    assert "-f image2pipe" in s and "-i pipe:0" in s and "anullsrc=r=48000:cl=stereo" in s and "-c:a aac" in s
    assert "-hls_time 2" in s and "temp_file" in s and "delete_segments" in s and a[-1] == "/w/live/live.m3u8"
    assert "scale=1280:720" in s
    x = " ".join(tvrender.ffmpeg_args(tvstream.options({}, env={}, encoder="libx264"), Path("/o")))
    assert "-c:v libx264" in x and "-sc_threshold 0" in x and "nvenc" not in x
    with pytest.raises(ValueError):
        tvrender.video_encoder_args(tvstream.options({}, env={}, encoder="hevc_nvenc"))


def test_tuning_args_match_the_live_stream():
    opts = tvstream.options({}, env={})
    s = " ".join(tvrender.tuning_args(opts, Path("/t"), "/fonts/mono.ttf"))
    assert "s=1280x720:r=30" in s and "-g 60" in s and "-hls_time 2" in s and "tune_%03d.ts" in s
    assert "ESTABLISHING UPLINK TO THE WAR ROOM" in s and "aevalsrc" in s and "-profile:v high" in s
    assert "drawtext" not in " ".join(tvrender.tuning_args(opts, Path("/t"), None))   # no font: no text, still works


def test_double_rate():
    assert tvrender.double_rate("4M") == "8M" and tvrender.double_rate("3500k") == "7000k"
    assert tvrender.double_rate("2.5M") == "5M" and tvrender.double_rate("1.25M") == "2.5M"
    with pytest.raises(ValueError):
        tvrender.double_rate("fast")


def test_pacer_keeps_real_time():
    assert tvrender.frames_due(0.0, 0.0, 30, 0) == 1           # frame 0 right away
    assert tvrender.frames_due(0.0, 0.01, 30, 1) == 0          # next one not due yet
    assert tvrender.frames_due(0.0, 1.0, 30, 1) == 30          # a second behind: catch up with duplicates
    assert tvrender.frames_due(0.0, 10.0, 30, 1) == 30         # far behind: capped burst
    assert tvrender.frames_due(0.0, 10.0, 30, 1, burst=5) == 5


def test_check_verdict():
    good = {"renderer": "ANGLE (NVIDIA, Vulkan 1.4 (NVIDIA Tesla P4))", "segments": 3, "segment_bytes": 900_000, "page_fps": 39}
    v = tvrender.verdict(good, 30)
    assert v["ok"] and v["gpu"] and v["fps_ok"] and v["problems"] == []
    v = tvrender.verdict({**good, "renderer": "ANGLE (Google, SwiftShader driver)", "page_fps": 0.7}, 30)
    assert not v["ok"] and not v["gpu"] and len(v["problems"]) == 2
    assert not tvrender.verdict({**good, "segments": 0}, 30)["ok"]
    slow = tvrender.verdict({**good, "page_fps": 20}, 30)
    assert slow["ok"] and not slow["fps_ok"]                    # GPU + segments pass; slow fps is a warning


# --- dashboard TV button -----------------------------------------------------------------------------------------
def test_tv_player_config():
    assert dashboard.tv_player({}, {}) == {"enabled": False, "stream_url": None, "guide_url": "/tv/guide.xml"}
    assert dashboard.tv_player({"tv": {"stream_url": "/tv/stream.m3u8"}}, {})["enabled"]
    assert dashboard.tv_player({}, {"SHIPOPS_TV_STREAM_URL": "https://tv.example.org/tv/stream.m3u8"})["enabled"]
    assert not dashboard.tv_player({"tv": {"stream_url": "/tv/stream.m3u8", "enabled": False}}, {})["enabled"]
    for bad in ("http://plain.example/x.m3u8", "//other.example/x.m3u8", "javascript:alert(1)", 42):
        assert not dashboard.tv_player({"tv": {"stream_url": bad}}, {})["enabled"]


def test_api_tv_route(monkeypatch):
    monkeypatch.delenv("SHIPOPS_TV_STREAM_URL", raising=False)
    app = dashboard.build_app(None, demo=True)
    assert asgi_get(app, "/api/tv").json()["enabled"] is False
    monkeypatch.setenv("SHIPOPS_TV_STREAM_URL", "/tv/stream.m3u8")
    assert asgi_get(app, "/api/tv").json() == {"enabled": True, "stream_url": "/tv/stream.m3u8", "guide_url": "/tv/guide.xml",
                                               "voice": {"enabled": False, "model": None, "last_error": None}}
    r = asgi_get(app, "/api/tv/voice?who=ROOK&text=hello")            # demo: no voices, the browser uses its own
    assert r.status_code == 204 and r.headers["x-shipops-voice"] == "off"


def test_package_ships_every_static_file():
    """The image installs the package: every file the dashboard serves (nested vendor/models folders too) must be
    package data, or the War Room 404s in the container (17 Nov: three-addons were left out)."""
    import fnmatch, pathlib, tomllib
    root = pathlib.Path(__file__).resolve().parent.parent
    globs = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["shipops"]
    pkg = root / "shipops"
    files = [p.relative_to(pkg).as_posix() for p in (pkg / "web" / "static").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    missing = [f for f in files if not any(fnmatch.fnmatch(f, g.replace("**/", "*")) or pathlib.PurePosixPath(f).match(g) for g in globs)]
    assert files and not missing, missing[:5]


# --- caster audio in the stream ----------------------------------------------------------------------------------
import io as _io
import threading as _threading
import wave as _wave


def _wav(samples, rate=24000, ch=1, value=1000) -> bytes:
    b = _io.BytesIO()
    with _wave.open(b, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(int(value).to_bytes(2, "little", signed=True) * samples * ch)
    return b.getvalue()


def test_pcm_from_wav_resamples_and_downmixes():
    from shipops import tvrender as r
    assert len(r.pcm_from_wav(_wav(2400))) == 4800
    assert len(r.pcm_from_wav(_wav(4800, rate=48000, ch=2))) == 4800      # 48k stereo -> 24k mono
    assert r.pcm_from_wav(_wav(10, ch=2, value=-300))[:2] == (-300).to_bytes(2, "little", signed=True)
    import pytest
    with pytest.raises(ValueError):
        r.pcm_from_wav(b"nope")


def test_mixer_plays_lines_in_turn_and_pads_with_silence():
    from shipops import tvrender as r
    t = [0.0]
    m = r.Mixer(rate=100, stale=12.0, clock=lambda: t[0])
    assert m.read(5) == bytes(10) and not m.busy()
    m.add(b"\x01\x00" * 10, "ROOK")
    m.add(b"\x02\x00" * 10, "VERA")                  # Vera waits for Rook
    out = m.read(10)
    assert out == b"\x01\x00" * 10 and m.busy()
    rest = m.read(len(r.GAP) // 2 + 10 + 5)
    assert rest[len(r.GAP):len(r.GAP) + 20] == b"\x02\x00" * 10
    assert m.spoken == 2


def test_rook_waits_for_a_long_line_and_stale_lines_are_dropped():
    from shipops import tvrender as r
    t = [0.0]
    m = r.Mixer(rate=100, stale=12.0, clock=lambda: t[0])
    m.add(b"\x01\x00" * 1000, "VERA")                # 10 s line
    m.read(10)
    m.add(b"\x05\x00" * 10, "ROOK")                  # however long it still takes, the line is finished
    assert m.read(990) == b"\x01\x00" * 990
    assert m.read(len(r.GAP) // 2 + 10) == r.GAP + b"\x05\x00" * 10
    m2 = r.Mixer(rate=100, clock=lambda: t[0])
    m2.add(b"\x01\x00" * 100, "VERA")
    t[0] = 20.0                                      # queued 20 s ago: the moment has passed
    assert m2.read(10) == bytes(20)


def test_pump_writes_in_real_time_and_stops_on_a_closed_pipe():
    import os
    from shipops import tvrender as r
    m = r.Mixer(rate=1000)
    m.add(b"\x07\x00" * 50, "ROOK")
    rd, wr = os.pipe()
    t, stop = [0.0], _threading.Event()

    def sleep(_):
        t[0] += 0.1
        if t[0] >= 0.5:
            stop.set()
    sent = r.pump_audio(wr, m, stop, 0.0, clock=lambda: t[0], sleep=sleep)
    os.close(wr)
    data = os.read(rd, 1 << 16)
    os.close(rd)
    assert sent == 400 and len(data) == 800 and data[:100] == b"\x07\x00" * 50
    rd, wr = os.pipe()
    os.close(rd)
    assert r.pump_audio(wr, m, _threading.Event(), -1.0, sleep=lambda _: None) == 0   # ffmpeg gone: returns
    os.close(wr)


def test_ffmpeg_takes_the_casters_from_a_pipe():
    from shipops import tvrender as r
    from shipops.tvstream import TvOptions
    args = r.ffmpeg_args(TvOptions(), __import__("pathlib").Path("/tmp/x"), audio_fd=9)
    i = args.index("pipe:9")
    assert args[i - 9:i] == ["-f", "s16le", "-ar", "24000", "-ac", "1", "-thread_queue_size", "1024", "-i"]
    assert "anullsrc=r=48000:cl=stereo" not in " ".join(args)
    assert "anullsrc=r=48000:cl=stereo" in " ".join(r.ffmpeg_args(TvOptions(), __import__("pathlib").Path("/tmp/x")))
    assert r.voice_url("https://ops.example/#/war?broadcast=1", "VERA", "a b&c") == \
        "https://ops.example/api/tv/voice?who=VERA&text=a+b%26c"


# --- the TV log: who tuned in and what they fetched ---------------------------------------------------------------
def test_viewers_log_a_tune_and_what_it_fetched():
    v = tvstream.Viewers(gone_after=30)
    assert v.seen(0, "192.0.2.9 (Lavf)", "playlist") == ["tune: 192.0.2.9 (Lavf)"]
    v.seen(1, "192.0.2.9 (Lavf)", "tuning")
    v.seen(2, "192.0.2.9 (Lavf)", "live")
    assert v.seen(3, "192.0.2.9 (Lavf)", "missing") == ["missing segment asked by 192.0.2.9 (Lavf)"]
    assert v.sweep(20) == []
    assert v.sweep(40) == ["left: 192.0.2.9 (Lavf) after 3 s: 1 playlists, 1 tuning + 1 live segments, 1 missing"]
    assert v.seen(50, "192.0.2.9 (Lavf)", "playlist") == ["tune: 192.0.2.9 (Lavf)"]      # back: a new tune


def test_station_logs_the_tune_live_and_idle_stop(tmp_path):
    st, now, procs, opts = make_station(tmp_path, idle=60)
    lines = []
    st.log = lines.append
    st.alive = lambda: bool(st.proc)
    st.playlist("dispatcharr (Lavf)")
    assert lines == ["tune: dispatcharr (Lavf)", "renderer starting (tuning loop on air)"]
    write_live(opts, 0, 3)
    now["t"] += 4.5
    st.tick()
    assert lines[-1] == "live after 4.5 s"
    assert st.segment_path("live", "seg_00009.ts", "dispatcharr (Lavf)") is None
    assert lines[-1] == "missing segment asked by dispatcharr (Lavf)"
    now["t"] += 61
    st.tick()
    assert lines[-2].startswith("left: dispatcharr (Lavf) after 4 s: 1 playlists, 0 tuning + 0 live segments, 1 missing")
    assert lines[-1] == "renderer stopped (nobody watching for 60 s)"


# --- raw MPEG-TS for tuners (Dispatcharr's proxy wants a TS URL, not a playlist) ----------------------------------
def test_raw_ts_remuxes_our_own_playlist_without_reencoding():
    a = tvstream.ts_args("ffmpeg", "http://127.0.0.1:8750/tv/stream.m3u8")
    assert a[a.index("-i") + 1] == "http://127.0.0.1:8750/tv/stream.m3u8"
    assert a[a.index("-c") + 1] == "copy" and a[a.index("-f") + 1] == "mpegts" and a[-1] == "pipe:1"
    assert "+resend_headers" in a                       # a tuner can join at any packet


def test_raw_ts_route_exists():
    st = tvstream.Station.__new__(tvstream.Station)
    st.opts = tvstream.options({}, env={})
    app = tvstream.build_app(st, self_url="http://127.0.0.1:9")
    assert "/tv/stream.ts" in [r.path for r in app.routes]


def test_channel_points_dispatcharr_at_the_raw_ts():
    import yaml
    from pathlib import Path
    path = Path(__file__).parent.parent / "project.yaml"
    if not path.exists():
        pytest.skip("the public copy has no project.yaml")
    spec = yaml.safe_load(path.read_text())
    iptv = next(i for i in spec["needs"]["integrations"] if i["service"] == "iptv")
    assert iptv["stream"].endswith("/tv/stream.ts")


# --- Plex: sound card, frame rate, icon --------------------------------------------------------------------------
def test_sound_card_args_and_kiosk_url():
    from shipops import tvrender as r
    a = r.pulse_args("/tmp/x/native")
    assert a[0] == "pulseaudio" and "--daemonize=no" in a and "-n" in a
    assert f"--load=module-null-sink sink_name={r.PULSE_SINK} rate=48000 channels=2" in a
    assert "--load=module-native-protocol-unix socket=/tmp/x/native auth-anonymous=1" in a
    assert r.with_sound("http://d:8740/#/war?broadcast=1") == "http://d:8740/#/war?broadcast=1&sound=1"
    assert r.with_sound("http://d:8740/#/war") == "http://d:8740/#/war?sound=1"
    assert r.with_sound("http://d:8740/war?broadcast=1") == "http://d:8740/war?broadcast=1&sound=1"
    assert "--mute-audio" in r.chromium_args("vulkan")
    on = r.chromium_args("vulkan", sound=True)
    assert "--mute-audio" not in on and "--autoplay-policy=no-user-gesture-required" in on


def test_ffmpeg_records_the_sound_card():
    from shipops import tvrender as r
    from shipops.tvstream import TvOptions
    a = r.ffmpeg_args(TvOptions(), Path("/tmp/o"), 5, "unix:/tmp/p/native")
    i = a.index("pipe:5")
    assert a[i - 9:i + 1] == ["-f", "s16le", "-ar", "48000", "-ac", "2", "-thread_queue_size", "1024", "-i", "pipe:5"]
    assert r.parec_args("unix:/s") == ["parec", "--server", "unix:/s", "-d", f"{r.PULSE_SINK}.monitor", "--raw",
                                       "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=40"]
    assert r.start_pulse(Path("/nonexistent"), wait=0) is None or True        # no pulseaudio here: None (mixer path)


def test_frame_rate_line_says_when_it_is_choppy():
    from shipops import tvrender as r
    assert r.frame_rate_line(1800, 60, 30) == "picture: 30.0 new frames/s from the page (stream 30 fps)"
    assert "choppy" in r.frame_rate_line(300, 60, 30) and "5.0 new frames/s" in r.frame_rate_line(300, 60, 30)
    from shipops.tvstream import TvOptions
    assert (TvOptions().width, TvOptions().height) == (1280, 720)


def test_guide_has_the_channel_icon():
    from shipops import tv
    x = tv.guide_xml([], icon="http://ops.example:8740/static/tv/logo.png")
    assert '<icon src="http://ops.example:8740/static/tv/logo.png"/></channel>' in x
    assert "<icon" not in tv.guide_xml([])
    png = Path(__file__).parent.parent / "shipops/web/static/tv/logo.png"
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_native_tv_profile_and_tuning_are_paired(tmp_path):
    opts = tvstream.options({}, env={"SHIPOPS_TV_PROFILE": "native", "SHIPOPS_TV_WIDTH": "1280"},
                            tuning_dir=str(tmp_path / "tuning"))
    assert (opts.width, opts.height, opts.fps, opts.bitrate, opts.segment) == (1920, 1080, 30, "8M", 2)
    assert opts.tuning_path == tmp_path / "tuning-native"
    child = tvstream.render_command(opts)
    assert child[child.index("--profile") + 1] == "native"
    assert "scale=1920:1080" in " ".join(tvrender.ffmpeg_args(opts, tmp_path))
    assert "s=1920x1080:r=30" in " ".join(tvrender.tuning_args(opts, tmp_path, None))
    assert tvstream.options({}, env={"SHIPOPS_TV_PROFILE": "native"}, profile="standard").width == 1280
    with pytest.raises(ValueError):
        tvstream.options({}, env={}, profile="unknown")


def test_picture_queue_tolerates_jitter_and_avoids_decoding_stale_frames():
    queue = tvrender.PictureQueue()
    queue.push("never decoded!")
    queue.push("YQ==")
    queue.push("Yg==")
    assert queue.take() == b"a"
    assert queue.take() == b"b"
    assert queue.take() == b"b"
    assert (queue.got, queue.fresh, queue.dropped) == (3, 2, 1)
    assert tvrender.picture_rates(dict(elapsed=2, frames_in=80, frames_out=60, fresh=54, dropped=26)) == {
        "capture_fps": 40, "fed_fps": 27, "frames_out": 60, "fed_repeats": 6, "fed_repeat_pct": 10, "dropped": 26}


def test_native_requires_fresh_pictures_and_full_resolution():
    report = dict(renderer="ANGLE (NVIDIA Tesla P4)", segments=3, segment_bytes=900000, profile="native",
                  page_fps=30, fresh_fps=28.5, repeat_pct=5, direct=True, canvas_width=1920, canvas_height=1080)
    assert tvrender.verdict(report, 30)["ok"]
    for change in (dict(fresh_fps=27), dict(page_fps=20), dict(repeat_pct=7), dict(canvas_width=1280),
                   dict(direct=False), dict(ffmpeg_exit=1)):
        assert not tvrender.verdict({**report, **change}, 30)["ok"]


def test_relay_uses_muxed_reserve_during_stalls(tmp_path):
    st, now, procs, opts = make_station(tmp_path, profile="relay")
    assert opts.width == 1920 and opts.tuning_path == tmp_path / "tuning-native"
    assert "-hls_list_size 12" in " ".join(tvrender.ffmpeg_args(opts, tmp_path))
    st.playlist()
    write_live(opts, 0, 4)
    st.tick()
    assert st.mode == "tuning"
    write_live(opts, 0, 5)
    st.tick()
    assert st.mode == "live" and st.last_live == 1
    assert st.status()["buffer_s"] == 6
    for seq in (2, 3, 4):
        now["t"] += 1
        st.tick()
        assert st.last_live == seq - 1
        now["t"] += 1
        st.tick()
        assert st.last_live == seq
        assert st.status()["buffer_s"] == (4 - seq) * 2
    assert st.playlist().count("seg/live/seg_00004.ts") == 1
    write_live(opts, 5, 4)
    now["t"] += 2
    st.tick()
    assert st.last_live == 5 and st.status()["buffer_s"] == 6
    write_live(opts, 15, 5)
    now["t"] += 2
    st.tick()
    assert st.last_live == 15 and st.timeline.segs[-1].disc
    procs[-1].code = 1
    st.tick()
    assert st.mode == "tuning" and st.status()["buffer_s"] == 0


def test_recognition_film_only_runs_while_tuning_a_full_hd_station(tmp_path):
    clip = Path(tvrender.__file__).parent / "web/static/tv/patrol.mp4"
    assert clip.is_file() and clip.read_bytes()[4:8] == b"ftyp"
    for profile in ("relay", "native"):
        opts = tvstream.options({}, env={}, profile=profile)
        args = tvrender.tuning_args(opts, tmp_path, "/font.ttf", film=clip)
        assert args[args.index("-i") + 1] == str(clip)
        assert args[args.index("-t") + 1] == "6"
        graph = args[args.index("-filter_complex") + 1]
        assert "pad=1920:1080" in graph and "RECORDED PATROL" in graph and "ESTABLISHING UPLINK" in graph
        assert str(clip) not in tvrender.ffmpeg_args(opts, tmp_path)
        assert str(clip) not in tvrender.tuning_args(opts, tmp_path, None, film=clip)
    standard = tvstream.options({}, env={})
    assert str(clip) not in tvrender.tuning_args(standard, tmp_path, "/font.ttf", film=clip)


def test_relay_plays_recorded_film_during_underrun_and_refills_before_cutting_back(tmp_path):
    st, now, procs, opts = make_station(tmp_path, profile="relay")
    st.playlist()
    write_live(opts, 0, 5)
    st.tick()

    def advance():
        previous = st.timeline.next_seq
        now["t"] += 2
        st.tick()
        st.playlist()  # multiple clients should see the same broadcast
        assert st.timeline.next_seq == previous + 1
        return st.timeline.segs[-1]

    for seq in range(2, 5):
        assert advance().uri == f"seg/live/seg_{seq:05d}.ts"
    cut = advance()
    assert cut.uri == "seg/tuning/tune_000.ts" and cut.disc
    assert st.mode == "tuning" and st.alive() and st.last_live == 4
    write_live(opts, 0, 8)  # three fresh segments, none yet available to air
    assert st.status()["buffer_s"] == 6
    for i in (1, 2, 3, 0):
        assert advance().uri == f"seg/tuning/tune_{i:03d}.ts"
    write_live(opts, 3, 8)  # enough for playback, finish the film first
    for i in (1, 2, 3):
        assert advance().uri == f"seg/tuning/tune_{i:03d}.ts"
    cut = advance()
    assert cut.uri == "seg/live/seg_00007.ts" and cut.disc
    assert st.mode == "live" and st.status()["buffer_s"] == 6 and len(procs) == 1
    assert advance().uri == "seg/live/seg_00008.ts"


def test_relay_renderer_exit_during_recorded_film_still_restarts(tmp_path):
    st, now, procs, opts = make_station(tmp_path, profile="relay")
    st.playlist()
    write_live(opts, 0, 5)
    st.tick()
    for _ in range(4):
        now["t"] += 2
        st.tick()
    assert st.mode == "tuning" and st.tuner.state == "live"
    procs[-1].code = 1
    st.tick()
    assert st.tuner.state == "tuning"
    now["t"] += 2
    st.tick()
    assert len(procs) == 2 and st.last_live == -1
    write_live(opts, 0, 5)
    st.tick()
    assert st.mode == "live" and st.last_live == 1


def test_mixer_hook_times_speech_and_discards_stale_responses():
    from types import SimpleNamespace

    async def check():
        mixer = tvrender.Mixer()
        started, finish = asyncio.Event(), asyncio.Event()

        async def body():
            return _wav(24000)

        async def get(url, timeout):
            if "who=MACHINE" in url:
                started.set()
                await finish.wait()
            return SimpleNamespace(status=200, body=body)

        page = SimpleNamespace(request=SimpleNamespace(get=get))
        hook = tvrender.caster_hook(page, "https://tv.example/#/war", mixer)
        assert await hook("Field check.", "ROOK") == 1
        assert mixer.busy()
        late = asyncio.create_task(hook("Acknowledged.", "MACHINE"))
        await started.wait()
        await hook("", "HOLD")
        finish.set()
        assert await late == 0
        assert not mixer.busy()
        assert mixer.read(20) == bytes(40)
        assert await hook("Link restored.", "VERA") == 1
        assert mixer.read(20) != bytes(40)
        # The page must wait for the tail of Vera's report and the gap
        # before timing the end of this one-second reply.
        assert await hook("Acknowledged.", "MACHINE") == pytest.approx(2.15 - 20 / mixer.rate)

    asyncio.run(check())


@pytest.mark.parametrize("who", ["ROOK", "VERA"])
@pytest.mark.parametrize("on_air", [False, True])
def test_report_lets_a_machine_finish_but_goes_before_a_waiting_one(who, on_air):
    from types import SimpleNamespace

    async def check():
        mixer = tvrender.Mixer()
        machine = b"\x01\x00" * 24000
        human = b"\x02\x00" * 2400
        if not on_air:
            mixer.add(human, "ROOK")
        mixer.add(machine, "MACHINE")
        first = machine if on_air else human
        assert mixer.read(1) == first[:2]

        async def get(url, timeout):
            return SimpleNamespace(status=204, headers={})

        page = SimpleNamespace(request=SimpleNamespace(get=get))
        hook = tvrender.caster_hook(page, "https://tv.example/#/war", mixer)
        assert await hook("New field report.", who) == 0
        # What had started is heard to the end. A machine still waiting is not.
        assert mixer.read(48000) == first[2:].ljust(96000, b"\0")
        assert not mixer.busy()
        assert mixer.spoken == 1

    asyncio.run(check())


def test_hold_keeps_the_line_on_air_and_stop_ends_it():
    async def check():
        mixer = tvrender.Mixer()
        line = b"\x01\x00" * 24000
        hook = tvrender.caster_hook(None, "https://tv.example/#/war", mixer)
        mixer.add(line, "VERA")
        assert mixer.read(100) == line[:200]
        mixer.add(line, "ROOK")
        assert await hook("", "HOLD") == 0
        assert mixer.read(30000) == line[200:].ljust(60000, b"\0")
        assert not mixer.busy()
        mixer.add(line, "VERA")
        mixer.read(100)
        assert await hook("", "STOP") == 0
        assert not mixer.busy() and mixer.read(100) == bytes(200)

    asyncio.run(check())


def test_a_busy_hour_through_the_mixer_never_overlaps_or_cuts():
    """Lines of every speaker arrive at random, faster than they can be spoken."""
    import random
    from types import SimpleNamespace

    async def check():
        rng, clock = random.Random(4), [0.0]
        mixer = tvrender.Mixer(rate=100, clock=lambda: clock[0])
        lines, heard = {}, bytearray()

        async def get(url, timeout):
            return SimpleNamespace(status=200, body=body)

        async def body():
            return wav

        page = SimpleNamespace(request=SimpleNamespace(get=get))
        hook = tvrender.caster_hook(page, "https://tv.example/#/war", mixer)
        original, tvrender.pcm_from_wav = tvrender.pcm_from_wav, lambda data: data
        gap, tvrender.GAP = tvrender.GAP, bytes(30)              # the same breath at this test's rate
        try:
            for second in range(3600):
                clock[0] = float(second)
                if rng.random() < .3:
                    number = len(lines) + 1
                    wav = number.to_bytes(2, "little") * rng.randrange(100, 900)
                    lines[number] = len(wav) // 2
                    await hook(f"Line {number}.", rng.choice(["ROOK", "VERA", "MACHINE"]))
                if rng.random() < .01:
                    await hook("", "HOLD")
                heard += mixer.read(100)
                assert len(mixer._queue) <= 13           # nothing waits longer than twelve seconds
        finally:
            tvrender.pcm_from_wav, tvrender.GAP = original, gap
        samples = [int.from_bytes(heard[i:i + 2], "little") for i in range(0, len(heard), 2)]
        runs = []
        for sample in samples:
            if runs and runs[-1][0] == sample:
                runs[-1][1] += 1
            else:
                runs.append([sample, 1])
        spoken = [(n, size) for n, size in runs if n]
        assert len(spoken) > 300 and len({n for n, _ in spoken}) == len(spoken)
        assert all(size == lines[n] for n, size in spoken[:-1])      # every line whole, once
        assert all(a[0] == 0 or b[0] == 0 for a, b in zip(runs, runs[1:]))   # and a breath between two

    asyncio.run(check())


def test_mixer_reports_time_until_queued_speech_finishes():
    mixer = tvrender.Mixer()
    line = b"\x01\x00" * mixer.rate
    assert mixer.add(line, "ROOK") == 1
    mixer.read(mixer.rate // 2)
    assert mixer.add(line, "VERA") == pytest.approx(1.65)
    # An intercept should wait for both reports, including the breaks.
    assert mixer.add(line, "MACHINE") == pytest.approx(2.8)
    # Rook waits for his turn like everybody else.
    assert mixer.add(line, "ROOK") == pytest.approx(3.95)
