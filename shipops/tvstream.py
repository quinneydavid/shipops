"""ShipOps TV on demand: a tiny always-on HLS server that only renders while someone is watching.

  shipops tv serve [--host 0.0.0.0] [--port 8750]

GET /tv/stream.ts is the same channel as one raw MPEG-TS stream (for tuners that want a TS URL, e.g. Dispatcharr's
proxy): a per-viewer `ffmpeg -c copy` reads our own playlist and writes continuous transport stream (timestamps
re-based at every discontinuity), so it behaves like an HDHomeRun channel.

GET /tv/stream.m3u8 answers at once. With nobody watching, the first request starts the renderer (shipops tv render:
Chromium on the GPU -> ffmpeg -> HLS in <workdir>/live) and the playlist carries the pre-rendered "tuning" loop
(static + "Establishing uplink", made by `shipops tv tuning`) until the renderer has its first segments; then it
switches to the live segments. No playlist or segment request for `idle` seconds (default 300) -> the renderer is
stopped and GPU/CPU go back to zero. If the renderer dies while people watch, the tuning loop comes back and the
renderer is restarted with a growing back-off.

In relay mode the station keeps three completed segments in reserve. If the next segment is late after those
run out, the tuning film plays while the same renderer catches up. Resume at a film boundary with fresh footage.

One playlist, one media sequence: the server keeps its own rolling window (Timeline) over tuning and live segments
and marks every jump (loop wrap, tuning -> live, live -> tuning) with EXT-X-DISCONTINUITY, so players (hls.js,
Safari, ffmpeg in Plex/Dispatcharr) see one continuous live stream.

Pure decision logic (Timeline, Tuner, parse_playlist, options) is separated from the process/HTTP glue and tested.
Settings: environment first (SHIPOPS_TV_*, set by the container), then shipops.yaml tv.stream.*, then defaults.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

SEG_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.ts$")       # the only segment names the server will hand out
LIVE_PLAYLIST = "live.m3u8"
TUNING_PLAYLIST = "tuning.m3u8"

# --- options -----------------------------------------------------------------------------------------------------
DEFAULTS: dict[str, Any] = {
    "kiosk_url": "",                  # the War Room in broadcast mode, e.g. https://shipops.example.org/#/war?broadcast=1
    "kiosk_headers": "",              # optional "Header=secret-ref;Other=secret-ref" sent with every kiosk request
    "encoder": "h264_nvenc",          # h264_nvenc on the GPU node; libx264 for tests without a GPU
    "gl": "auto",                     # vulkan | gl-egl | auto (vulkan, then gl-egl if Chromium reports a software GPU)
    "browser_channel": "chromium",    # Playwright channel: chromium (new headless) | chromium-headless-shell
    "capture": "screencast",          # how pictures leave the page: tab | screencast | auto (tab, then screencast)
    "profile": "standard",
    "width": 1280, "height": 720, "fps": 30, "bitrate": "4M", "segment": 2,
    "idle": 300,                      # seconds without playlist/segment requests before the renderer stops
    "workdir": "/tmp/shipops-tv",     # live segments (an emptyDir in k8s)
    "tuning_dir": "",                 # pre-rendered tuning loop; default <workdir>/tuning (the image bakes one in)
    "cors_origin": "",                # set when the dashboard plays the stream from another origin
    "ffmpeg": "ffmpeg",
}
ENV = {k: "SHIPOPS_TV_" + k.upper() for k in DEFAULTS}
INTS = ("width", "height", "fps", "segment", "idle")


@dataclass
class TvOptions:
    kiosk_url: str = ""
    kiosk_headers: str = ""
    encoder: str = "h264_nvenc"
    gl: str = "auto"
    browser_channel: str = "chromium"
    capture: str = "screencast"
    profile: str = "standard"
    width: int = 1280
    height: int = 720
    fps: int = 30
    bitrate: str = "4M"
    segment: int = 2
    idle: int = 300
    workdir: str = "/tmp/shipops-tv"
    tuning_dir: str = ""
    cors_origin: str = ""
    ffmpeg: str = "ffmpeg"

    @property
    def live_dir(self) -> Path:
        return Path(self.workdir) / "live"

    @property
    def tuning_path(self) -> Path:
        base = Path(self.tuning_dir or Path(self.workdir) / "tuning")
        return base.with_name(base.name + "-native") if self.profile in ("native", "relay") else base

    def headers(self) -> dict[str, str]:
        """Kiosk request headers; values are secret references (env:/file:/vault:), resolved here, never logged."""
        from . import config
        out = {}
        for part in filter(None, (p.strip() for p in self.kiosk_headers.split(";"))):
            name, _, ref = part.partition("=")
            if not re.fullmatch(r"[A-Za-z0-9-]+", name.strip()):
                raise ValueError(f"bad kiosk header name: {name!r}")
            out[name.strip()] = config.resolve_secret(ref.strip())
        return out


def options(settings_raw: dict | None = None, env: dict | None = None, **overrides) -> TvOptions:
    """Pure: defaults <- shipops.yaml tv.stream.* <- SHIPOPS_TV_* <- explicit overrides (CLI flags)."""
    env = os.environ if env is None else env
    yaml_tv = ((settings_raw or {}).get("tv") or {}).get("stream") or {}
    vals = dict(DEFAULTS)
    for k in DEFAULTS:
        if yaml_tv.get(k) not in (None, ""):
            vals[k] = yaml_tv[k]
        if env.get(ENV[k], "") != "":
            vals[k] = env[ENV[k]]
        if overrides.get(k) not in (None, ""):
            vals[k] = overrides[k]
    if vals["profile"] not in ("standard", "native", "relay"):
        raise ValueError("tv profile must be standard, native or relay")
    if vals["profile"] in ("native", "relay"):
        # A fixed profile keeps the tuning loop and live HLS segments compatible.
        vals.update(width=1920, height=1080, fps=30, bitrate="8M", segment=2)
    for k in INTS:
        vals[k] = int(vals[k])
    if vals["gl"] not in ("auto", "vulkan", "gl-egl"):
        raise ValueError(f"tv gl must be auto, vulkan or gl-egl, not {vals['gl']!r}")
    if vals["capture"] not in ("auto", "tab", "screencast"):
        raise ValueError(f"tv capture must be auto, tab or screencast, not {vals['capture']!r}")
    if vals["idle"] < 30 or vals["segment"] < 1 or vals["fps"] < 1:
        raise ValueError("tv idle must be >= 30 s, segment >= 1 s, fps >= 1")
    return TvOptions(**{k: (str(v) if k not in INTS else v) for k, v in vals.items()})


# --- HLS playlists -----------------------------------------------------------------------------------------------
@dataclass
class Seg:
    uri: str
    duration: float
    disc: bool = False         # EXT-X-DISCONTINUITY before this segment
    seq: int = 0


def parse_playlist(text: str) -> list[Seg]:
    """Pure: the segments of an HLS media playlist (ffmpeg's live.m3u8 or our tuning.m3u8), with media sequence."""
    segs, seq, dur, disc = [], 0, None, False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            seq = int(line.split(":", 1)[1])
        elif line.startswith("#EXTINF:"):
            dur = float(line.split(":", 1)[1].split(",")[0])
        elif line == "#EXT-X-DISCONTINUITY":
            disc = True
        elif line and not line.startswith("#") and dur is not None:
            segs.append(Seg(line, dur, disc, seq))
            seq, dur, disc = seq + 1, None, False
    return segs


class Timeline:
    """Our live playlist: a rolling window over tuning + live segments with ONE media sequence. Segments that left the
    window are forgotten; their discontinuities are counted for EXT-X-DISCONTINUITY-SEQUENCE (players need it)."""

    def __init__(self, window: int = 6, target: int = 2):
        self.window, self.target = window, target
        self.segs: list[Seg] = []
        self.next_seq = 0
        self.disc_gone = 0

    def add(self, uri: str, duration: float, disc: bool = False) -> None:
        self.segs.append(Seg(uri, duration, disc, self.next_seq))
        self.next_seq += 1
        while len(self.segs) > self.window:
            self.disc_gone += self.segs.pop(0).disc

    def render(self) -> str:
        target = max([self.target] + [math.ceil(s.duration) for s in self.segs])
        first = self.segs[0].seq if self.segs else self.next_seq
        out = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}", f"#EXT-X-MEDIA-SEQUENCE:{first}",
               f"#EXT-X-DISCONTINUITY-SEQUENCE:{self.disc_gone}"]
        for s in self.segs:
            if s.disc:
                out.append("#EXT-X-DISCONTINUITY")
            out += [f"#EXTINF:{s.duration:.3f},", s.uri]
        return "\n".join(out) + "\n"           # live: never an ENDLIST


class TuningLoop:
    """The pre-rendered tuning segments, round and round; every wrap is a timestamp jump, so it is a discontinuity."""

    def __init__(self, segs: list[Seg]):
        if not segs:
            raise ValueError("tuning loop is empty")
        self.segs, self.i = segs, 0

    def next(self, force_disc: bool = False) -> Seg:
        s = self.segs[self.i]
        out = Seg("seg/tuning/" + s.uri, s.duration, force_disc or self.i == 0 or s.disc)
        self.i = (self.i + 1) % len(self.segs)
        return out

    def restart(self) -> None:
        self.i = 0


@dataclass
class Tuner:
    """Pure state machine for the renderer. States: off (nobody watching, nothing running), tuning (renderer starting
    or restarting, the tuning loop plays), live (renderer segments play). Time is passed in; actions come back:
      start  launch the renderer          stop  stop it (idle, or hung while starting)
      live   switch the playlist to it    tuning  back to the tuning loop (renderer died)"""
    idle_after: float = 300
    start_timeout: float = 90
    backoff: tuple = (2, 5, 15, 30, 60)
    state: str = "off"
    last_seen: float = 0.0
    started: float = 0.0
    failures: int = 0
    retry_at: float = 0.0

    def touch(self, now: float) -> list[str]:
        """A playlist or segment request."""
        self.last_seen = now
        if self.state == "off":
            self.state, self.started, self.failures, self.retry_at = "tuning", now, 0, 0.0
            return ["start"]
        return []

    def _fail(self, now: float) -> None:
        self.failures += 1
        self.retry_at = now + self.backoff[min(self.failures, len(self.backoff)) - 1]

    def tick(self, now: float, alive: bool, ready: bool) -> list[str]:
        if self.state == "off":
            return ["stop"] if alive else []          # a leftover renderer never outlives the viewers
        if now - self.last_seen >= self.idle_after:
            self.state, self.retry_at = "off", 0.0
            return ["stop"]
        if self.state == "live":
            if alive:
                return []
            self.state = "tuning"
            self._fail(now)
            return ["tuning"]
        # tuning
        if alive and ready:
            self.state, self.failures, self.retry_at = "live", 0, 0.0
            return ["live"]
        if alive and now - self.started > self.start_timeout:   # hung (no segments): kill it, retry after back-off
            self._fail(now)
            return ["stop"]
        if not alive:
            if not self.retry_at:
                self._fail(now)
            elif now >= self.retry_at:
                self.retry_at, self.started = 0.0, now
                return ["start"]
        return []

    def idle_for(self, now: float) -> float:
        return now - self.last_seen if self.last_seen else float("inf")


# --- raw MPEG-TS for tuners ---------------------------------------------------------------------------------------
def ts_args(ffmpeg: str, playlist_url: str) -> list[str]:
    """Pure: our HLS playlist -> one continuous MPEG-TS on stdout (copy, no re-encode; small probe so the first bytes
    leave within a second or two; PAT/PMT repeated so a tuner can join at any point)."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats",
            "-probesize", "1000000", "-analyzeduration", "1000000", "-live_start_index", "-3",
            "-i", playlist_url, "-map", "0", "-c", "copy",
            "-f", "mpegts", "-mpegts_flags", "+resend_headers", "-muxdelay", "0", "-muxpreload", "0", "pipe:1"]


# --- who is watching (the server's own request log) ---------------------------------------------------------------
class Viewers:
    """Pure: one log line when a tuner/player starts fetching, one when it stops (with what it fetched), so a failed
    tune can be read from the TV log (uvicorn's access log stays off: a playlist every 2 s per viewer is noise)."""

    def __init__(self, gone_after: float = 30.0):
        self.gone_after = gone_after
        self.seen_: dict[str, dict] = {}

    def seen(self, now: float, who: str, kind: str) -> list[str]:
        v = self.seen_.get(who)
        lines = []
        if v is None:
            v = self.seen_[who] = {"first": now, "playlist": 0, "tuning": 0, "live": 0, "missing": 0}
            lines.append(f"tune: {who}")
        v["last"] = now
        v[kind] = v.get(kind, 0) + 1
        if kind == "missing" and v["missing"] <= 3:
            lines.append(f"missing segment asked by {who}")
        return lines

    def sweep(self, now: float) -> list[str]:
        lines = []
        for who, v in list(self.seen_.items()):
            if now - v["last"] >= self.gone_after:
                del self.seen_[who]
                lines.append(f"left: {who} after {v['last'] - v['first']:.0f} s: {v['playlist']} playlists, "
                             f"{v['tuning']} tuning + {v['live']} live segments" + (f", {v['missing']} missing" if v["missing"] else ""))
        return lines


def log(msg: str) -> None:
    print(f"tv: {msg}", file=sys.stderr, flush=True)


# --- the station: timeline + tuner + renderer process ------------------------------------------------------------
class Station:
    """Glue between requests, the clock, the tuner, the timeline and the renderer process. Thread-safe; tick() is
    called every half second by the server. spawn/clock are injectable for tests."""

    def __init__(self, opts: TvOptions, render_cmd: list[str] | None = None, clock: Callable[[], float] = time.monotonic,
                 spawn: Callable[..., Any] | None = None, prefill: int = 3, min_ready: int = 2):
        self.opts, self.clock, self.prefill, self.min_ready = opts, clock, prefill, min_ready
        self.reserve = 3 if opts.profile == "relay" else 0
        self.min_ready += self.reserve
        self.render_cmd = render_cmd or render_command(opts)
        self._spawn = spawn or (lambda cmd: subprocess.Popen(cmd, start_new_session=True))  # own group: kill it whole
        self.tuner = Tuner(idle_after=opts.idle)
        self.timeline = Timeline(window=8, target=opts.segment)   # ffmpeg keeps 6 listed + 6 more on disk
        self.loop = TuningLoop(load_tuning(opts.tuning_path, opts))
        self.mode = "tuning"          # what the playlist is fed from right now
        self.edge = 0.0               # when the next tuning or delayed segment is due
        self.last_live = -1           # media sequence of the newest live segment already published
        self.proc = None
        self.lock = threading.Lock()
        self.viewers = Viewers()
        self.log = log
        self.started_at = 0.0

    # requests
    def request(self, who: str = "", kind: str = "playlist") -> None:
        with self.lock:
            now = self.clock()
            for line in self.viewers.seen(now, who or "unknown", kind):
                self.log(line)
            self._apply(self.tuner.touch(now), now)
            self._advance(now)

    def playlist(self, who: str = "") -> str:
        self.request(who)
        with self.lock:
            return self.timeline.render()

    def segment_path(self, kind: str, name: str, who: str = "") -> Path | None:
        if kind not in ("tuning", "live") or not SEG_NAME.match(name):
            return None
        path = (self.opts.tuning_path if kind == "tuning" else self.opts.live_dir) / name
        found = path.is_file()
        self.request(who, kind if found else "missing")
        return path if found else None

    def tick(self) -> None:
        with self.lock:
            now = self.clock()
            for line in self.viewers.sweep(now):
                self.log(line)
            self._apply(self.tuner.tick(now, self.alive(), self.ready()), now)
            self._advance(now)

    def status(self) -> dict:
        with self.lock:
            now = self.clock()
            return {"state": self.tuner.state, "feed": self.mode, "renderer": self.alive(),
                    "idle_s": round(min(self.tuner.idle_for(now), 1e9), 1), "failures": self.tuner.failures,
                    "media_sequence": self.timeline.next_seq, "profile": self.opts.profile,
                    "buffer_s": round(sum(s.duration for s in self.live_segments() if s.seq > self.last_live), 2)
                    if self.tuner.state == "live" else 0}

    # renderer process
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def live_segments(self) -> list[Seg]:
        try:
            text = (self.opts.live_dir / LIVE_PLAYLIST).read_text()
        except OSError:
            return []
        return [s for s in parse_playlist(text) if (self.opts.live_dir / s.uri).is_file() and SEG_NAME.match(s.uri)]

    def ready(self) -> bool:
        return len(self.live_segments()) >= self.min_ready

    def _start(self) -> None:
        self._stop()
        live = self.opts.live_dir
        shutil.rmtree(live, ignore_errors=True)          # never serve segments from an earlier run
        live.mkdir(parents=True, exist_ok=True)
        self.last_live = -1
        self.proc = self._spawn(self.render_cmd)

    def _stop(self) -> None:
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            threading.Thread(target=stop_process, args=(p,), daemon=True).start()

    def _apply(self, actions: list[str], now: float) -> None:
        for a in actions:
            self.log({"start": "renderer starting (tuning loop on air)", "stop": f"renderer stopped ({self._why_stop(now)})",
                      "tuning": "renderer died: tuning loop back on air, restarting",
                      "live": f"live after {now - self.started_at:.1f} s"}[a])
            if a == "start":
                self.started_at = now
                self._start()
                if self.mode != "tuning" or not self.timeline.segs or now - self.edge > 30:
                    self._to_tuning(now)
            elif a == "stop":
                self._stop()
                self.mode = "tuning"
            elif a == "tuning":
                self._stop()
                self._to_tuning(now)
            elif a == "live":
                self.mode = "live"
                available = self.live_segments()
                if self.reserve:
                    available = available[:-self.reserve]
                segs = available[-self.prefill:]
                for i, s in enumerate(segs):
                    self.timeline.add("seg/live/" + s.uri, s.duration, disc=i == 0)
                    self.last_live = s.seq
                self.edge = now + (segs[-1].duration if segs else self.opts.segment)

    def _why_stop(self, now: float) -> str:
        if self.tuner.state == "off":
            return f"nobody watching for {self.opts.idle} s"
        return "no live segments in time" if self.alive() else "exited"

    def _to_tuning(self, now: float) -> None:
        """(Re)start the tuning loop: a few segments at once so a player can start right away, then real time."""
        self.mode = "tuning"
        self.loop.restart()
        for i in range(self.prefill):
            s = self.loop.next(force_disc=i == 0)
            self.timeline.add(s.uri, s.duration, s.disc)
        self.edge = now + s.duration

    def _advance(self, now: float) -> None:
        if self.tuner.state == "off":
            return
        if self.mode == "tuning":
            while now >= self.edge:
                # A running renderer can still be catching up after an underrun.
                # Finish the film, then take one new segment and keep a full reserve.
                if self.reserve and self.tuner.state == "live" and self.loop.i == 0:
                    fresh = [s for s in self.live_segments() if s.seq > self.last_live]
                    if len(fresh) > self.reserve:
                        s = fresh[-1 - self.reserve]
                        self.timeline.add("seg/live/" + s.uri, s.duration, disc=True)
                        self.last_live = s.seq
                        self.edge = now + s.duration
                        self.mode = "live"
                        self.log("relay reserve refilled, back on air")
                        return
                s = self.loop.next()
                self.timeline.add(s.uri, s.duration, s.disc)
                self.edge += s.duration
        elif not self.reserve or now >= self.edge:
            available = self.live_segments()
            # Publish muxed audio and video together on a steady clock. During
            # a short encoder stall the withheld segments keep going on air.
            for s in available:
                if s.seq <= self.last_live:
                    continue
                gap = self.last_live >= 0 and s.seq != self.last_live + 1
                self.timeline.add("seg/live/" + s.uri, s.duration, s.disc or gap)
                self.last_live = s.seq
                if self.reserve:
                    self.edge = max(now + .75 * s.duration, self.edge + s.duration)
                    return
            if self.reserve:
                # Keep the renderer and its sequence cursor. Only the on-air
                # source changes. Add one shot, without a startup prefill burst.
                self.log("relay reserve empty, playing the tuning film")
                self.mode = "tuning"
                self.loop.restart()
                s = self.loop.next(force_disc=True)
                self.timeline.add(s.uri, s.duration, s.disc)
                self.edge = now + s.duration

    def shutdown(self) -> None:
        with self.lock:
            p, self.proc = self.proc, None
        if p is not None:
            stop_process(p)


def stop_process(p, grace: float = 8.0) -> None:
    """SIGTERM the renderer's process group (Chromium + ffmpeg), SIGKILL after the grace period."""
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, AttributeError):
        p.terminate()
    try:
        p.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            p.kill()
        p.wait(timeout=5)


def render_command(opts: TvOptions) -> list[str]:
    """The renderer child process; serve's own options are passed on as flags (the environment is inherited too)."""
    cmd = [sys.executable, "-m", "shipops", "tv", "render", "--encoder", opts.encoder, "--gl", opts.gl,
           "--capture", opts.capture, "--workdir", opts.workdir]
    return cmd + ["--profile", opts.profile] + (["--kiosk-url", opts.kiosk_url] if opts.kiosk_url else [])


def load_tuning(path: Path, opts: TvOptions | None = None) -> list[Seg]:
    """The tuning loop's segments; missing -> make it now (ffmpeg, a few seconds) so `serve` works out of the box."""
    pl = path / TUNING_PLAYLIST
    if not pl.is_file():
        from . import tvrender
        tvrender.make_tuning(opts or options(tuning_dir=str(path)), path)
    segs = [s for s in parse_playlist(pl.read_text()) if SEG_NAME.match(s.uri) and (path / s.uri).is_file()]
    if not segs:
        raise ValueError(f"no tuning segments in {path}")
    return segs


# --- HTTP --------------------------------------------------------------------------------------------------------
def build_app(station: Station, tick_every: float = 0.5, self_url: str = "http://127.0.0.1:8750"):
    import asyncio
    from contextlib import asynccontextmanager
    from starlette.applications import Starlette
    from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
    from starlette.routing import Route

    cors = {"Access-Control-Allow-Origin": station.opts.cors_origin} if station.opts.cors_origin else {}

    def who(request) -> str:
        ua = (request.headers.get("user-agent") or "?")[:60]
        return f"{request.client.host if request.client else '?'} ({ua})"

    async def playlist(request):
        text = await asyncio.to_thread(station.playlist, who(request))
        return Response(text, media_type="application/vnd.apple.mpegurl", headers={"Cache-Control": "no-cache", **cors})

    async def segment(request):
        path = await asyncio.to_thread(station.segment_path, request.path_params["kind"], request.path_params["name"], who(request))
        if path is None:
            return PlainTextResponse("not found", status_code=404, headers=cors)
        return FileResponse(path, media_type="video/mp2t", headers={"Cache-Control": "public, max-age=60", **cors})

    async def stream_ts(request):
        """One raw MPEG-TS stream per viewer, remuxed from our own playlist; the ffmpeg goes when the viewer does."""
        from starlette.responses import StreamingResponse
        viewer = who(request)
        log(f"tune (raw TS): {viewer}")
        proc = await asyncio.create_subprocess_exec(*ts_args(station.opts.ffmpeg, self_url + "/tv/stream.m3u8"),
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)

        async def body():
            sent = 0
            try:
                while True:
                    chunk = await proc.stdout.read(188 * 348)
                    if not chunk:
                        break
                    sent += len(chunk)
                    yield chunk
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
                err = (await proc.stderr.read()).decode(errors="replace").strip().splitlines()[-2:] if proc.stderr else []
                log(f"raw TS ended for {viewer}: {sent / 1e6:.1f} MB" + (f" ({' | '.join(err)[:200]})" if err and not sent else ""))
        return StreamingResponse(body(), media_type="video/mp2t", headers={"Cache-Control": "no-cache", **cors})

    async def status(request):
        return JSONResponse(station.status(), headers=cors)

    async def health(request):
        return JSONResponse({"ok": True})

    @asynccontextmanager
    async def lifespan(app):
        async def ticker():
            while True:
                await asyncio.to_thread(station.tick)
                await asyncio.sleep(tick_every)
        task = asyncio.create_task(ticker())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.to_thread(station.shutdown)

    return Starlette(lifespan=lifespan, routes=[
        Route("/tv/stream.m3u8", playlist), Route("/tv/stream.ts", stream_ts), Route("/tv/seg/{kind}/{name}", segment), Route("/tv/status", status),
        Route("/healthz", health),
    ])


def serve(opts: TvOptions, host: str, port: int) -> None:
    import uvicorn
    station = Station(opts)
    print(f"shipops tv on http://{host}:{port}/tv/stream.m3u8 and /tv/stream.ts  (renderer on demand, stops after {opts.idle} s idle; "
          f"encoder {opts.encoder}, gl {opts.gl}, capture {opts.capture})", flush=True)
    uvicorn.run(build_app(station, self_url=f"http://127.0.0.1:{port}"), host=host, port=port, log_level="warning")


# --- CLI ---------------------------------------------------------------------------------------------------------
def add_parser(sub) -> None:
    tv = sub.add_parser("tv", help="ShipOps TV: on-demand HLS stream of the War Room")
    tsub = tv.add_subparsers(dest="tv_cmd", required=True)
    common = dict(encoder=None, gl=None, capture=None, kiosk_url=None, workdir=None, tuning_dir=None)
    for name, helptext in (("serve", "on-demand HLS server (/tv/stream.m3u8)"),
                           ("render", "the renderer: Chromium -> ffmpeg -> HLS until stopped (started by serve)"),
                           ("tuning", "pre-render the tuning loop"),
                           ("check", "GPU check: renderer string, capture method, new pictures/s in the finished video (demo War Room)")):
        p = tsub.add_parser(name, help=helptext)
        p.add_argument("--profile", choices=["standard", "native", "relay"],
                       help="native selects 1080p30 at 8 Mbps, relay adds broadcast delay")
        p.add_argument("--encoder", help="h264_nvenc (default) or libx264")
        p.add_argument("--gl", choices=["auto", "vulkan", "gl-egl"])
        p.add_argument("--capture", choices=["auto", "tab", "screencast"],
                       help="how pictures leave the page (default auto: tab capture, else the screencast)")
        p.add_argument("--kiosk-url", dest="kiosk_url")
        p.add_argument("--workdir")
        p.add_argument("--tuning-dir", dest="tuning_dir")
        if name == "serve":
            p.add_argument("--host", default=os.environ.get("SHIPOPS_TV_HOST", "127.0.0.1"))
            p.add_argument("--port", type=int, default=int(os.environ.get("SHIPOPS_TV_PORT", "8750")))
        if name == "tuning":
            p.add_argument("--out", help="output folder (default: the tuning dir)")
        if name == "check":
            p.add_argument("--seconds", type=int, default=20, help="how long to render (default 20)")
            p.add_argument("--json", action="store_true", help="print only the JSON report")
    tv.set_defaults(**common)


def cli(args) -> int:
    """`shipops tv ...` runs without a shipops.yaml (the container has none); one is used when present."""
    from . import config
    try:
        raw = config.load(getattr(args, "config", None)).raw
    except config.ConfigError:
        raw = {}
    opts = options(raw, profile=args.profile, encoder=args.encoder, gl=args.gl, capture=args.capture, kiosk_url=args.kiosk_url, workdir=args.workdir,
                   tuning_dir=args.tuning_dir)
    from . import tvrender
    if args.tv_cmd == "serve":
        serve(opts, args.host, args.port)
        return 0
    if args.tv_cmd == "render":
        return tvrender.render_main(opts)
    if args.tv_cmd == "tuning":
        out = Path(args.out) if args.out else opts.tuning_path
        tvrender.make_tuning(opts, out)
        print(f"tuning loop in {out}")
        return 0
    if args.tv_cmd == "check":
        return tvrender.check_main(opts, args.seconds, args.json)
    return 2
