"""ShipOps TV renderer: headless Chromium on the GPU renders the War Room in broadcast mode, ffmpeg encodes it to HLS.

  shipops tv render            until SIGTERM (started and stopped by `shipops tv serve`)
  shipops tv tuning            pre-render the tuning loop (the image does this at build time)
  shipops tv check             one-shot GPU check against the built-in demo War Room; prints a JSON report

Rendering  Playwright Chromium, 1280x720 (SHIPOPS_TV_WIDTH/HEIGHT; 1080p roughly halves the frames the page delivers), `--use-gl=angle --use-angle=vulkan` (gl-egl as the fallback). A software
           renderer (SwiftShader: ~0.7 fps for the War Room) is detected from the WebGL renderer string and the next
           GL mode is tried. Needs the NVIDIA ICD files in the image (Vulkan + EGL vendor JSON), see deploy/tv.
Frames     CDP screencast (JPEG) into a pacer that writes the newest frame to ffmpeg at a constant rate (duplicates
           when the page is slower, so the stream always runs in real time).
Encoding   ffmpeg 7.1.x h264_nvenc 720p30 4 Mbps CBR, GOP = one segment, 2 s HLS segments (temp file + rename, so
           the server never hands out half-written segments), 6 in the list.
Audio      the casters: the page calls window.shipopsTvSay(line, who) for each line; the renderer fetches the voice
           (/api/tv/voice, Kokoro) and a mixer writes 24 kHz mono PCM to ffmpeg through a pipe, paced on the same clock
           as the frames; silence between lines (players and Plex expect an audio track). Chromium stays muted.
Pure pieces (flags, ffmpeg arguments, the pacer, software-GPU detection, the check verdict) are unit-tested.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import wave
from array import array
from collections import deque
from pathlib import Path

from .tvstream import LIVE_PLAYLIST, TUNING_PLAYLIST, TvOptions, parse_playlist

CHROMIUM_COMMON = [
    "--ignore-gpu-blocklist",                    # datacenter GPUs (Tesla) are often on the blocklist
    "--enable-gpu-rasterization",
    "--disable-dev-shm-usage",                   # small /dev/shm in containers (k8s mounts a memory emptyDir anyway)
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",  # headless pages count as hidden: keep rAF at full speed
    "--hide-scrollbars",
]
SOFTWARE = ("swiftshader", "llvmpipe", "softpipe", "software", "basic render")
RENDERER_JS = """() => { const c = document.createElement('canvas'); const gl = c.getContext('webgl2') || c.getContext('webgl');
  if (!gl) return null; const e = gl.getExtension('WEBGL_debug_renderer_info');
  return e ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); }"""
FPS_JS = """(ms) => new Promise((done) => { let n = 0; const t0 = performance.now();
  const f = () => { n++; if (performance.now() - t0 < ms) requestAnimationFrame(f); else done(n * 1000 / (performance.now() - t0)); };
  requestAnimationFrame(f); })"""
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSansMono-Bold.ttf"]
ICD_FILES = ["/usr/share/vulkan/icd.d/nvidia_icd.json", "/usr/share/glvnd/egl_vendor.d/10_nvidia.json"]


# --- pure helpers ------------------------------------------------------------------------------------------------
def gl_modes(gl: str) -> list[str]:
    return ["vulkan", "gl-egl"] if gl == "auto" else [gl]


def chromium_args(mode: str, sound: bool = False) -> list[str]:
    """ANGLE on the GPU. Plain --use-gl=egl falls back to SwiftShader on NVIDIA in headless; ANGLE does not.
    sound: the page plays into the TV's sound card (no click needed to start audio); else it is muted."""
    if mode not in ("vulkan", "gl-egl"):
        raise ValueError(f"unknown GL mode {mode!r}")
    audio = ["--autoplay-policy=no-user-gesture-required"] if sound else ["--mute-audio", "--autoplay-policy=no-user-gesture-required"]
    return ["--use-gl=angle", f"--use-angle={mode}"] + CHROMIUM_COMMON + audio


# --- the TV's sound card: a PulseAudio null sink the page plays into and ffmpeg records ----------------------------
PULSE_SINK = "shipops_tv"


def pulse_args(sock: str) -> list[str]:
    """Pure: a private PulseAudio (no system daemon, no config files) with one null sink and a unix socket."""
    return ["pulseaudio", "--daemonize=no", "--exit-idle-time=-1", "--disallow-exit", "-n", "--use-pid-file=no",
            "--log-target=stderr", "--log-level=error",
            f"--load=module-null-sink sink_name={PULSE_SINK} rate=48000 channels=2",
            f"--load=module-native-protocol-unix socket={sock} auth-anonymous=1",
            "--load=module-always-sink"]


def with_sound(url: str) -> str:
    """Pure: the kiosk URL with sound=1 (the War Room starts its sound by itself in broadcast mode)."""
    base, sep, frag = url.partition("#")
    if not sep:
        return url + ("&" if "?" in url else "?") + "sound=1"
    return f"{base}#{frag}{'&' if '?' in frag else '?'}sound=1"


def start_pulse(workdir: Path, wait: float = 5.0):
    """Start the sound card. Returns (process, server address) or None (no pulseaudio: the mixer path is used)."""
    if not shutil.which("pulseaudio"):
        return None
    run = Path(workdir) / "pulse"
    run.mkdir(parents=True, exist_ok=True)
    sock = run / "native"
    sock.unlink(missing_ok=True)
    env = {**os.environ, "HOME": str(run), "XDG_RUNTIME_DIR": str(run), "XDG_CONFIG_HOME": str(run)}
    proc = subprocess.Popen(pulse_args(str(sock)), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if sock.exists():
            return proc, f"unix:{sock}"
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    err = (proc.stderr.read().decode(errors="replace") if proc.poll() is not None else "no socket")[-300:]
    proc.kill()
    log(f"sound card did not start ({err.strip()}); casters through the mixer only")
    return None


def launch_channel(channel: str) -> str | None:
    """Playwright: channel 'chromium' = full Chromium in new headless mode; no channel = chromium-headless-shell."""
    return None if channel in ("", "chromium-headless-shell", "headless-shell") else channel


def is_software(renderer: str | None) -> bool:
    return not renderer or any(w in renderer.lower() for w in SOFTWARE)


def double_rate(rate: str) -> str:
    """'4M' -> '8M' (VBV buffer = two seconds of bitrate)."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kKmM]?)", rate.strip())
    if not m:
        raise ValueError(f"bad bitrate {rate!r} (like 4M or 3500k)")
    n = float(m.group(1)) * 2
    return (str(int(n)) if n == int(n) else str(n)) + m.group(2)


def video_encoder_args(opts: TvOptions) -> list[str]:
    gop = str(opts.fps * opts.segment)                 # one keyframe per segment: every segment starts clean
    rate = ["-b:v", opts.bitrate, "-maxrate", opts.bitrate, "-bufsize", double_rate(opts.bitrate)]
    if opts.encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-profile:v", "high", "-rc", "cbr", *rate,
                "-g", gop, "-bf", "0", "-forced-idr", "1", "-strict_gop", "1", "-no-scenecut", "1"]
    if opts.encoder == "libx264":
        return ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-profile:v", "high", *rate,
                "-g", gop, "-keyint_min", gop, "-sc_threshold", "0", "-bf", "0"]
    raise ValueError(f"encoder must be h264_nvenc or libx264, not {opts.encoder!r}")


AUDIO = ["-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]
SILENCE = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]


def parec_args(server: str) -> list[str]:
    """Pure: record the sound card as raw PCM on stdout (ffmpeg's own pulse input records silence from a null sink)."""
    return ["parec", "--server", server, "-d", f"{PULSE_SINK}.monitor", "--raw", "--format=s16le", "--rate=48000",
            "--channels=2", "--latency-msec=40"]


def audio_input(fd: int | None, pulse: str | None = None) -> list[str]:
    """Pure: the page's sound (the sound card, recorded by parec into pipe `fd`), the caster mixer's PCM on pipe
    `fd`, or a silent track."""
    if pulse and fd is not None:
        return ["-f", "s16le", "-ar", "48000", "-ac", "2", "-thread_queue_size", "1024", "-i", f"pipe:{fd}"]
    if fd is None:
        return SILENCE
    return ["-f", "s16le", "-ar", str(VOICE_RATE), "-ac", "1", "-thread_queue_size", "1024", "-i", f"pipe:{fd}"]


def ffmpeg_args(opts: TvOptions, out: Path, audio_fd: int | None = None, pulse: str | None = None) -> list[str]:
    """Live: JPEG frames on stdin at a constant rate + the casters (or silence) -> HLS in `out`."""
    w, h = opts.width, opts.height
    return [opts.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostats",
            "-f", "image2pipe", "-thread_queue_size", "64", "-framerate", str(opts.fps), "-c:v", "mjpeg", "-i", "pipe:0",
            *audio_input(audio_fd, pulse),
            "-map", "0:v", "-map", "1:a", "-shortest",
            "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease:in_range=full:out_range=limited,"   # JPEG = full range
                  f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
            *video_encoder_args(opts), *AUDIO,
            "-f", "hls", "-hls_time", str(opts.segment), "-hls_list_size", "6", "-hls_delete_threshold", "6",
            "-hls_flags", "delete_segments+independent_segments+temp_file",
            "-hls_segment_filename", str(out / "seg_%05d.ts"), str(out / LIVE_PLAYLIST)]


def tuning_filter(opts: TvOptions, font: str | None) -> str:
    """Retro static on the dark page colour, a band with 'ESTABLISHING UPLINK TO THE WAR ROOM' and walking dots."""
    w, h = opts.width, opts.height
    f = [f"noise=alls=26:allf=t+u", f"drawbox=x=0:y=ih*0.40:w=iw:h=ih*0.20:color=0x010409@0.88:t=fill",
         f"drawbox=x=0:y=ih*0.40:w=iw:h=2:color=0xd29922@0.9:t=fill"]
    if font:
        fs = max(16, h // 22)
        x = int((w - 38 * 0.602 * fs) / 2)           # monospace: same x for 1, 2 or 3 dots (no jitter)
        main = "ESTABLISHING UPLINK TO THE WAR ROOM"
        for dots, when in ((".", "lt(mod(t,1.5),0.5)"), ("..", "between(mod(t,1.5),0.5,1)"), ("...", "gte(mod(t,1.5),1)")):
            f.append(f"drawtext=fontfile={font}:text='{main}{dots}':fontsize={fs}:fontcolor=0xe6edf3:"
                     f"x={x}:y=h*0.47:enable='{when}'")
        f.append(f"drawtext=fontfile={font}:text='SHIPOPS TV  -  LIVE IN A FEW SECONDS':fontsize={max(12, fs // 2)}:"
                 f"fontcolor=0x9198a1:x=(w-text_w)/2:y=h*0.54")
    return ",".join(f + ["format=yuv420p"])


def tuning_sound(seconds: int = 8) -> list[str]:
    """Pure: the tuning loop's sound, made by ffmpeg (original, no files): a low pulsing drone, a radar ping every
    2 s with a softer echo between, and a little radio static. Every part repeats a whole number of times in the
    loop's length, so the loop joins without a click."""
    drone = "0.16*(0.6+0.4*sin(2*PI*0.25*t))*(sin(2*PI*55*t)+0.5*sin(2*PI*110*t))"
    ping = "0.22*sin(2*PI*1320*t)*exp(-7*mod(t\\,2))"
    echo = "0.08*sin(2*PI*990*t)*exp(-9*mod(t+1\\,2))"
    static = "0.012*(random(0)-0.5)"
    left, right = f"{drone}+{ping}+{echo}+{static}", f"{drone}+0.85*{ping}+1.15*{echo}+{static}"
    return ["-f", "lavfi", "-i", f"aevalsrc=exprs='{left}|{right}':s=48000:d={seconds}"]


def tuning_args(opts: TvOptions, out: Path, font: str | None, seconds: int = 8) -> list[str]:
    """The tuning loop: same size, rate, GOP, profile and audio layout as the live stream, CPU-encoded once."""
    gop = str(opts.fps * opts.segment)
    return [opts.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=0x0d1117:s={opts.width}x{opts.height}:r={opts.fps}:d={seconds}",
            *tuning_sound(seconds),
            "-filter_complex", f"[0:v]{tuning_filter(opts, font)}[v]", "-map", "[v]", "-map", "1:a", "-t", str(seconds),
            "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-b:v", opts.bitrate, "-maxrate", opts.bitrate,
            "-bufsize", double_rate(opts.bitrate), "-g", gop, "-keyint_min", gop, "-sc_threshold", "0", "-bf", "0", *AUDIO,
            "-f", "hls", "-hls_time", str(opts.segment), "-hls_list_size", "0", "-hls_playlist_type", "vod",
            "-hls_flags", "independent_segments", "-hls_segment_filename", str(out / "tune_%03d.ts"),
            str(out / TUNING_PLAYLIST)]


RATE_EVERY = 60.0


def frame_rate_line(new_frames: int, seconds: float, fps: int) -> str:
    """Pure: the log line on how many new pictures the War Room gave per second (the rest are repeats)."""
    got = new_frames / seconds if seconds > 0 else 0.0
    out = f"picture: {got:.1f} new frames/s from the page (stream {fps} fps)"
    if got < fps * 0.5:
        out += ": choppy, the page renders slower than the stream (CPU or GPU short; try a smaller SHIPOPS_TV_WIDTH/HEIGHT)"
    return out


def frames_due(t0: float, now: float, fps: int, sent: int, burst: int | None = None) -> int:
    """Pure pacer: frames to write now so the stream keeps real time (frame n is due at t0 + n/fps). Behind by more
    than `burst` frames (a stalled page): write at most `burst` duplicates per call."""
    due = int((now - t0) * fps) + 1 - sent
    return max(0, min(due, burst if burst is not None else fps))


def verdict(report: dict, fps_target: int) -> dict:
    """Pure: the check's pass/fail from the measured report."""
    gpu = not is_software(report.get("renderer"))
    seg = report.get("segments", 0) >= 1 and report.get("segment_bytes", 0) > 10_000
    fps_ok = (report.get("page_fps") or 0) >= fps_target * 0.8
    problems = ([] if gpu else ["Chromium uses a software renderer (check the ICD files and NVIDIA_DRIVER_CAPABILITIES)"]) + \
               ([] if seg else ["no HLS segment was produced (see ffmpeg errors above)"]) + \
               ([] if fps_ok else [f"page renders below {int(fps_target * 0.8)} fps"])
    return {"gpu": gpu, "segment_ok": seg, "fps_ok": fps_ok, "ok": gpu and seg, "problems": problems}


# --- caster audio -------------------------------------------------------------------------------------------------
VOICE_RATE = 24000                                  # Kokoro's rate; ffmpeg resamples to the stream's 48 kHz stereo
GAP = b"\0\0" * (VOICE_RATE * 15 // 100)          # a breath between lines


def pcm_from_wav(data: bytes, rate: int = VOICE_RATE) -> bytes:
    """Pure: a 16-bit WAV (any rate, mono or stereo) as 16-bit mono PCM at `rate`. ValueError if it is not one."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            ch, width, src_rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.readframes(w.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"not a WAV: {exc}") from exc
    if width != 2:
        raise ValueError(f"{8 * width}-bit WAV (want 16-bit)")
    a = array("h", frames[:len(frames) - len(frames) % 2])
    if sys.byteorder == "big":
        a.byteswap()
    if ch > 1:
        a = array("h", (sum(a[i:i + ch]) // ch for i in range(0, len(a) - ch + 1, ch)))
    if src_rate != rate and len(a) > 1:             # linear resampling; speech only, short clips
        n = int(len(a) * rate / src_rate)
        step = (len(a) - 1) / max(1, n - 1)
        out = array("h", bytes(2 * n))
        for i in range(n):
            x = i * step
            j = int(x)
            k = min(j + 1, len(a) - 1)
            out[i] = int(a[j] + (a[k] - a[j]) * (x - j))
        a = out
    if sys.byteorder == "big":
        a.byteswap()
    return a.tobytes()


class Mixer:
    """The stream's audio: caster lines one after another, silence between them. Thread-safe. Rook cuts in when the
    line on air still has more than `cut_after` seconds to go (otherwise he follows it); Vera waits her turn.
    Lines queued for longer than `stale` seconds are dropped (the moment has passed)."""

    def __init__(self, rate: int = VOICE_RATE, cut_after: float = 3.0, stale: float = 12.0, clock=time.monotonic):
        self.rate, self.cut_after, self.stale, self.clock = rate, cut_after, stale, clock
        self._lock = threading.Lock()
        self._cur, self._pos = b"", 0
        self._queue: deque = deque()
        self.spoken = 0

    def add(self, pcm: bytes, who: str = "ROOK") -> None:
        with self._lock:
            if who == "ROOK":
                self._queue.clear()
                if (len(self._cur) - self._pos) / 2 / self.rate > self.cut_after:
                    self._cur, self._pos = b"", 0
            self._queue.append((self.clock(), pcm + GAP))

    def busy(self) -> bool:
        with self._lock:
            return self._pos < len(self._cur) or bool(self._queue)

    def read(self, samples: int) -> bytes:
        """Exactly `samples` samples (16-bit mono): the line on air, the next ones, then silence."""
        need, parts = samples * 2, []
        with self._lock:
            while need:
                if self._pos >= len(self._cur):
                    while self._queue and self.clock() - self._queue[0][0] > self.stale:
                        self._queue.popleft()
                    if not self._queue:
                        break
                    self._cur, self._pos = self._queue.popleft()[1], 0
                    self.spoken += 1
                take = self._cur[self._pos:self._pos + need]
                self._pos += len(take)
                need -= len(take)
                parts.append(take)
        parts.append(bytes(need))
        return b"".join(parts)


def pump_audio(fd: int, mixer: Mixer, stop: threading.Event, t0: float, clock=time.monotonic, sleep=time.sleep,
               chunk: float = 0.02) -> int:
    """Write the mixer to `fd` in real time from t0 (same clock as the frames) until stop or ffmpeg goes away.
    Returns the samples written."""
    sent = 0
    try:
        while not stop.is_set():
            due = min(int((clock() - t0) * mixer.rate) - sent, mixer.rate)
            if due > 0:
                buf = memoryview(mixer.read(due))
                while buf:
                    buf = buf[os.write(fd, buf):]
                sent += due
            sleep(chunk)
    except (BrokenPipeError, OSError):
        pass
    return sent


def voice_url(kiosk_url: str, who: str, text: str) -> str:
    """Pure: /api/tv/voice on the kiosk's own origin (same sign-in headers as the page)."""
    u = urllib.parse.urlsplit(kiosk_url)
    return urllib.parse.urlunsplit((u.scheme, u.netloc, "/api/tv/voice", urllib.parse.urlencode({"who": who, "text": text}), ""))


# --- tuning loop -------------------------------------------------------------------------------------------------
def make_tuning(opts: TvOptions, out: Path) -> None:
    """Render the tuning loop into `out` (atomically: a temp folder, then renamed). Text needs ffmpeg drawtext +
    a DejaVu font; without them the loop is static + the band only."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".tuning-", dir=out.parent))
    font = next((f for f in FONTS if os.path.isfile(f)), None)
    try:
        r = subprocess.run(tuning_args(opts, tmp, font), capture_output=True, text=True, timeout=600)
        if r.returncode != 0 and font:          # ffmpeg without drawtext/freetype: no text, still a tuning loop
            r = subprocess.run(tuning_args(opts, tmp, None), capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg could not make the tuning loop: {r.stderr.strip()[-400:]}")
        shutil.rmtree(out, ignore_errors=True)
        tmp.chmod(0o755)                           # mkdtemp makes 0700; the image builds as root, runs as non-root
        tmp.rename(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- rendering ---------------------------------------------------------------------------------------------------
def log(msg: str) -> None:
    print(f"tv-render: {msg}", file=sys.stderr, flush=True)


async def open_browser(pw, opts: TvOptions, pulse: str | None = None):
    """Launch Chromium with the first GL mode that gives a real GPU. Returns (browser, mode, renderer string).
    pulse: the TV's sound card; the page plays into it."""
    modes = gl_modes(opts.gl)
    env = {**os.environ, "PULSE_SERVER": pulse} if pulse else None
    for i, mode in enumerate(modes):
        browser = await pw.chromium.launch(channel=launch_channel(opts.browser_channel), args=chromium_args(mode, bool(pulse)),
                                           env=env, ignore_default_args=["--mute-audio"] if pulse else None)   # Playwright mutes by default
        page = await browser.new_page()
        renderer = await page.evaluate(RENDERER_JS)
        await page.close()
        if not is_software(renderer) or i == len(modes) - 1:
            log(f"gl {mode}: {renderer}" + ("  (SOFTWARE: expect < 1 fps)" if is_software(renderer) else ""))
            return browser, mode, renderer
        log(f"gl {mode} gave a software renderer ({renderer}); trying the next mode")
        await browser.close()
    raise RuntimeError("no GL mode")  # pragma: no cover


async def open_kiosk(browser, opts: TvOptions, url: str, mixer: Mixer | None = None):
    ctx = await browser.new_context(viewport={"width": opts.width, "height": opts.height}, device_scale_factor=1,
                                    extra_http_headers=opts.headers() or None)
    page = await ctx.new_page()
    if mixer is not None:
        await page.expose_function("shipopsTvSay", caster_hook(page, url, mixer))
    seen: list[str] = []                                              # why the War Room did not start, if it doesn't
    page.on("pageerror", lambda e: seen.append(f"page error: {e}"))
    page.on("console", lambda m: seen.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("requestfailed", lambda r: seen.append(f"request failed: {r.url} ({r.failure})"))
    await page.goto(url, wait_until="load", timeout=60_000)
    try:
        await page.wait_for_selector("#war canvas", state="attached", timeout=90_000)   # the War Room is up
    except Exception as exc:
        raise RuntimeError("the War Room did not start: " + (" | ".join(seen[-8:]) or "no page errors")[:1500]) from exc
    return page


def caster_hook(page, kiosk_url: str, mixer: Mixer):
    """window.shipopsTvSay(line, who) in the page: fetch the voice in the background and queue it on the mixer."""
    state = {"said": 0, "quiet": 0, "last_log": 0.0}

    async def fetch(line: str, who: str) -> None:
        try:
            r = await page.request.get(voice_url(kiosk_url, who, line), timeout=25_000)
            if r.status == 200:
                pcm = pcm_from_wav(await r.body())
                mixer.add(pcm, who)
                state["said"] += 1
                if state["said"] == 1:
                    log(f"casters on air ({who}: {len(pcm) / 2 / mixer.rate:.1f}s)")
                return
            state["quiet"] += 1
            why = r.headers.get("x-shipops-voice", str(r.status))
        except Exception as exc:  # noqa: BLE001 - one silent line, the stream goes on
            state["quiet"] += 1
            why = f"{type(exc).__name__}: {str(exc)[:120]}"
        if time.time() - state["last_log"] > 600:
            state["last_log"] = time.time()
            log(f"no voice for a caster line ({why}); {state['said']} spoken, {state['quiet']} silent so far")

    def hook(line, who="ROOK"):
        if isinstance(line, str) and line.strip():
            asyncio.get_running_loop().create_task(fetch(line[:240], str(who or "ROOK").upper()))
    return hook


async def capture(page, opts: TvOptions, out: Path, stop: asyncio.Event, stats: dict, mixer: Mixer | None = None,
                  pulse: str | None = None) -> int:
    """Screencast -> pacer -> ffmpeg (+ the mixer's audio through a pipe) until `stop` is set, the page crashes or
    ffmpeg exits. Returns ffmpeg's code."""
    out.mkdir(parents=True, exist_ok=True)
    afd_r = afd_w = None
    rec = None
    if mixer is not None or pulse:
        afd_r, afd_w = os.pipe()
    try:
        proc = await asyncio.create_subprocess_exec(*ffmpeg_args(opts, out, afd_r, pulse), stdin=asyncio.subprocess.PIPE,
                                                    pass_fds=(afd_r,) if afd_r is not None else ())
    finally:
        if afd_r is not None:
            os.close(afd_r)
    audio_stop, audio = threading.Event(), None
    cdp = await page.context.new_cdp_session(page)
    latest: dict = {"jpg": None}
    stats.update(frames_in=0, frames_out=0)
    first = asyncio.Event()
    loop = asyncio.get_running_loop()

    def on_frame(params):
        latest["jpg"] = base64.b64decode(params["data"])
        stats["frames_in"] += 1
        first.set()
        loop.create_task(cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]}))

    cdp.on("Page.screencastFrame", on_frame)
    page.on("crash", lambda *_: stop.set())
    await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 80, "maxWidth": opts.width,
                                            "maxHeight": opts.height, "everyNthFrame": 1})
    try:
        await asyncio.wait_for(first.wait(), timeout=30)
        t0, sent = loop.time(), 0
        stats["t0"] = time.time()
        if pulse:                                          # from the first picture on: sound and picture start together
            rec = subprocess.Popen(parec_args(pulse), stdout=afd_w, stderr=subprocess.DEVNULL)
            os.close(afd_w)
            afd_w = None
        elif afd_w is not None:                            # loop.time() is time.monotonic(): one clock for both
            audio = threading.Thread(target=pump_audio, args=(afd_w, mixer, audio_stop, t0), daemon=True)
            audio.start()
        rate_at, rate_in = loop.time(), stats["frames_in"]
        while not stop.is_set() and proc.returncode is None:
            if loop.time() - rate_at >= RATE_EVERY:          # how smooth the picture really is (new frames per second)
                log(frame_rate_line(stats["frames_in"] - rate_in, loop.time() - rate_at, opts.fps))
                rate_at, rate_in = loop.time(), stats["frames_in"]
            n = frames_due(t0, loop.time(), opts.fps, sent)
            for _ in range(n):
                proc.stdin.write(latest["jpg"])
            sent += n
            stats["frames_out"] = sent
            await proc.stdin.drain()
            await asyncio.sleep(max(0.0, t0 + sent / opts.fps - loop.time()))
    except (BrokenPipeError, ConnectionResetError):
        log("ffmpeg closed its input")
    finally:
        try:
            await cdp.send("Page.stopScreencast")
        except Exception:  # noqa: BLE001 - the page may be gone already
            pass
        if proc.stdin and not proc.stdin.is_closing():
            proc.stdin.close()
        audio_stop.set()                                   # then EOF on the audio pipe, so ffmpeg can finish
        if audio is not None:
            await asyncio.to_thread(audio.join, 1)
        if afd_w is not None:
            os.close(afd_w)
        if rec is not None:
            rec.terminate()
            try:
                await asyncio.to_thread(rec.wait, 2)
            except subprocess.TimeoutExpired:
                rec.kill()
        try:
            await asyncio.wait_for(proc.wait(), timeout=15)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
    return proc.returncode or 0


async def render(opts: TvOptions) -> int:
    from playwright.async_api import async_playwright
    if not opts.kiosk_url:
        log("no kiosk URL (SHIPOPS_TV_KIOSK_URL or --kiosk-url): nothing to render")
        return 2
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    card = start_pulse(Path(opts.workdir))            # the page's own sound: music, radio, casters
    pulse = card[1] if card else None
    try:
        async with async_playwright() as pw:
            browser, mode, renderer = await open_browser(pw, opts, pulse)
            try:
                mixer = None if pulse else Mixer()        # no sound card: only the casters, mixed here
                page = await open_kiosk(browser, opts, with_sound(opts.kiosk_url) if pulse else opts.kiosk_url, mixer)
                log(f"War Room loaded, encoding with {opts.encoder} to {opts.live_dir}; sound: "
                    + ("the page (music, radio, casters)" if pulse else "casters only (no sound card)"))
                rc = await capture(page, opts, opts.live_dir, stop, {}, mixer, pulse)
            finally:
                await browser.close()
    finally:
        if card:
            card[0].kill()
    return 0 if stop.is_set() else (rc or 1)        # an exit without being asked to stop is a failure


def render_main(opts: TvOptions) -> int:
    try:
        return asyncio.run(render(opts))
    except Exception as exc:  # noqa: BLE001 - serve restarts us with a back-off; say why
        log(f"failed: {type(exc).__name__}: {str(exc)[:300]}")
        return 1


# --- check -------------------------------------------------------------------------------------------------------
def ffmpeg_facts(ffmpeg: str) -> dict:
    try:
        ver = subprocess.run([ffmpeg, "-hide_banner", "-version"], capture_output=True, text=True, timeout=20).stdout
        enc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ffmpeg": f"missing ({type(exc).__name__})", "nvenc_listed": False}
    return {"ffmpeg": (ver.splitlines() or [""])[0][:80], "nvenc_listed": " h264_nvenc " in enc}


def start_demo_dashboard() -> int:
    """The built-in demo War Room on a free localhost port (no lab, no settings), in a background thread."""
    import socket
    import threading
    import uvicorn
    from . import dashboard
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(dashboard.build_app(None, demo=True), host="127.0.0.1", port=port,
                                           log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return port
        time.sleep(0.1)
    raise RuntimeError("demo dashboard did not start")


async def check(opts: TvOptions, seconds: int) -> dict:
    from playwright.async_api import async_playwright
    report: dict = {"encoder": opts.encoder, **ffmpeg_facts(opts.ffmpeg),
                    "icd_files": {f: os.path.isfile(f) for f in ICD_FILES},
                    "nvidia_driver_capabilities": os.environ.get("NVIDIA_DRIVER_CAPABILITIES", "")}
    url = opts.kiosk_url or f"http://127.0.0.1:{start_demo_dashboard()}/#/war?broadcast=1"
    report["kiosk"] = "custom" if opts.kiosk_url else "built-in demo War Room"
    out = Path(opts.workdir) / "check"
    shutil.rmtree(out, ignore_errors=True)
    stop, stats = asyncio.Event(), {}
    async with async_playwright() as pw:
        browser, mode, renderer = await open_browser(pw, opts)
        report.update(gl=mode, renderer=renderer)
        try:
            mixer = Mixer()
            page = await open_kiosk(browser, opts, url, mixer)
            await asyncio.sleep(8)                                    # the War Room settles its auto quality
            report["page_fps_idle"] = round(await page.evaluate(FPS_JS, 5000), 1)
            task = asyncio.create_task(capture(page, opts, out, stop, stats, mixer))
            await asyncio.sleep(3)
            report["page_fps"] = round(await page.evaluate(FPS_JS, 5000), 1)   # while capturing + encoding
            await asyncio.sleep(max(0, seconds - 8))
            stop.set()
            report["ffmpeg_exit"] = await task
        finally:
            await browser.close()
    took = max(0.001, time.time() - stats.get("t0", time.time()))
    report["capture_fps"] = round(stats.get("frames_in", 0) / took, 1)        # distinct frames from the page
    segs = sorted(out.glob("seg_*.ts")) if out.is_dir() else []
    listed = parse_playlist((out / LIVE_PLAYLIST).read_text()) if (out / LIVE_PLAYLIST).is_file() else []
    report.update(segments=len(segs), listed=len(listed), segment_bytes=segs[0].stat().st_size if segs else 0)
    report.update(verdict(report, opts.fps))
    return report


def check_main(opts: TvOptions, seconds: int, json_only: bool) -> int:
    try:
        report = asyncio.run(check(opts, max(10, seconds)))
    except Exception as exc:  # noqa: BLE001 - always end with a report line the script can read
        report = {"ok": False, "problems": [f"{type(exc).__name__}: {str(exc)[:300]}"]}
    if not json_only:
        print(f"renderer   {report.get('renderer')}  (gl {report.get('gl')}){'  SOFTWARE' if not report.get('gpu') else ''}")
        print(f"fps        page {report.get('page_fps_idle')} idle / {report.get('page_fps')} while encoding, "
              f"capture {report.get('capture_fps')}")
        print(f"encoder    {report.get('encoder')}  ({report.get('ffmpeg')}; nvenc listed: {report.get('nvenc_listed')})")
        print(f"segments   {report.get('segments')} written, first {report.get('segment_bytes')} bytes")
        print(f"icd files  {report.get('icd_files')}")
        print("result     " + ("PASS" if report.get("ok") else "FAIL") +
              "".join(f"\n  - {p}" for p in report.get("problems", [])))
    print("SHIPOPS_TV_CHECK " + json.dumps(report, separators=(",", ":")), flush=True)
    return 0 if report.get("ok") else 1
