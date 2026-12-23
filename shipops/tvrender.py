"""ShipOps TV renderer: headless Chromium on the GPU renders the War Room in broadcast mode, ffmpeg encodes it to HLS.

  shipops tv render            until SIGTERM (started and stopped by `shipops tv serve`)
  shipops tv tuning            pre-render the tuning loop (the image does this at build time)
  shipops tv check             one-shot GPU check against the built-in demo War Room; prints a JSON report

Rendering  Playwright Chromium, 720p standard or 1080p native, `--use-gl=angle --use-angle=vulkan` (gl-egl as the fallback). A software
           renderer (SwiftShader: ~0.7 fps for the War Room) is detected from the WebGL renderer string and the next
           GL mode is tried. Needs the NVIDIA ICD files in the image (Vulkan + EGL vendor JSON), see deploy/tv.
Frames     Tab capture (raw YUV from a helper tab, see tvtab) into a pacer that writes the next frame to ffmpeg at a
           constant rate (duplicates when the page is slower, so the stream always runs in real time). If it does not
           start within 20 s or dies: the CDP screencast (JPEG), about half the pictures at 1080p.
Memory     Near the container's limit the capture starts afresh; if that does not help, the renderer exits and
           `shipops tv serve` starts a new one behind the tuning loop. The pod stays.
Encoding   ffmpeg 7.1.x h264_nvenc 720p30 4 Mbps or 1080p30 8 Mbps CBR, GOP = one segment, 2 s HLS segments (temp file + rename, so
           the server never hands out half-written segments), 6 in the list.
Audio      the casters: the page calls window.shipopsTvSay(line, who) for each line; the renderer fetches the voice
           (/api/tv/voice, Kokoro) and a mixer writes 24 kHz mono PCM to ffmpeg through a pipe, paced on the same clock
           as the frames; silence between lines (players and Plex expect an audio track). Chromium stays muted.
Pure pieces (flags, ffmpeg arguments, the pacer, software-GPU detection, the check verdict) are unit-tested.
"""
from __future__ import annotations

import asyncio
import base64
import fcntl
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import struct
import tempfile
import termios
import threading
import time
import urllib.parse
import wave
from array import array
from collections import Counter, deque
from pathlib import Path

from . import tvtab
from .tvstream import LIVE_PLAYLIST, TUNING_PLAYLIST, TvOptions, parse_playlist

CHROMIUM_COMMON = [
    "--ignore-gpu-blocklist",                    # datacenter GPUs (Tesla) are often on the blocklist
    "--enable-gpu-rasterization",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",  # headless pages count as hidden: keep rAF at full speed
    "--hide-scrollbars",
]
SOFTWARE = ("swiftshader", "llvmpipe", "softpipe", "software", "basic render")
RENDERER_JS = """() => { const c = document.createElement('canvas'); const gl = c.getContext('webgl2') || c.getContext('webgl');
  if (!gl) return null; const e = gl.getExtension('WEBGL_debug_renderer_info');
  return e ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); }"""
TRIANGLE_BUDGET = 300_000
LONGEST_STILL_MS = 1000          # the check fails on a longer still in the finished video, whatever the profile
FILM_TRIANGLES = 2_500_000       # the full-quality picture (kiosk URL with quality=full), shadow and depth passes included
FPS_JS = """(ms) => new Promise((done) => {
  const tv = window.__shipopsTV, first = tv?.frames, t0 = performance.now();
  let callbacks = 0, frame;
  function finish() {
    clearTimeout(timeout);
    cancelAnimationFrame(frame);
    const last = window.__shipopsTV?.frames, seconds = (performance.now() - t0) / 1000;
    const valid = tv === window.__shipopsTV && Number.isSafeInteger(first) && first >= 0 &&
                  Number.isSafeInteger(last) && last >= first;
    done({raf_fps: callbacks / seconds, draw_fps: valid ? (last - first) / seconds : null});
  }
  function count() {
    callbacks++;
    if (performance.now() - t0 < ms) frame = requestAnimationFrame(count);
    else finish();
  }
  // Complete a sample even if the page stops scheduling animation callbacks.
  const timeout = setTimeout(finish, ms + 500);
  frame = requestAnimationFrame(count);
})"""
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSansMono-Bold.ttf"]
ICD_FILES = ["/usr/share/vulkan/icd.d/nvidia_icd.json", "/usr/share/glvnd/egl_vendor.d/10_nvidia.json"]


# --- pure helpers ------------------------------------------------------------------------------------------------
def gl_modes(gl: str) -> list[str]:
    return ["vulkan", "gl-egl"] if gl == "auto" else [gl]


def capture_methods(capture: str) -> list[str]:
    """Pure: the ways to get pictures, in the order they are tried."""
    return ["tab", "screencast"] if capture == "auto" else [capture]


def roomy_shm(path: str = "/dev/shm", need: int = 256 << 20) -> bool:
    """Pictures pass through shared memory (93 MB/s at 1080p): use the real one when it is big enough, not /tmp."""
    try:
        return shutil.disk_usage(path).total >= need
    except OSError:
        return False


def chromium_args(mode: str, sound: bool = False, tab: tuple[int, int] | None = None, shm: bool = False) -> list[str]:
    """ANGLE on the GPU. Plain --use-gl=egl falls back to SwiftShader on NVIDIA in headless; ANGLE does not.
    sound: the page plays into the TV's sound card (no click needed to start audio); else it is muted.
    tab: the picture size for tab capture. shm: /dev/shm is big enough (containers have 64 MiB by default)."""
    if mode not in ("vulkan", "gl-egl"):
        raise ValueError(f"unknown GL mode {mode!r}")
    audio = ["--autoplay-policy=no-user-gesture-required"] if sound else ["--mute-audio", "--autoplay-policy=no-user-gesture-required"]
    return (["--use-gl=angle", f"--use-angle={mode}"] + CHROMIUM_COMMON + ([] if shm else ["--disable-dev-shm-usage"])
            + (tvtab.chromium_flags(*tab) if tab else []) + audio)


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


# Start at once: by default ffmpeg first analyses about four seconds of sound, and the pictures pile up meanwhile.
NO_PROBE = ["-probesize", "32", "-analyzeduration", "0"]


def audio_input(fd: int | None, pulse: str | None = None) -> list[str]:
    """Pure: the page's sound (the sound card, recorded by parec into pipe `fd`), the caster mixer's PCM on pipe
    `fd`, or a silent track."""
    if pulse and fd is not None:
        return [*NO_PROBE, "-f", "s16le", "-ar", "48000", "-ac", "2", "-thread_queue_size", "1024", "-i", f"pipe:{fd}"]
    if fd is None:
        return SILENCE
    return [*NO_PROBE, "-f", "s16le", "-ar", str(VOICE_RATE), "-ac", "1", "-thread_queue_size", "1024", "-i", f"pipe:{fd}"]


def picture_input(opts: TvOptions, pix_fmt: str | None) -> tuple[list[str], str]:
    """Pure: the pictures on stdin and the filter for them. pix_fmt: raw pictures of the channel's size from tab
    capture (Chromium gives BT.709, limited range); None: JPEGs from the screencast (full range)."""
    w, h = opts.width, opts.height
    if pix_fmt:
        keep = "nv12" if (pix_fmt, opts.encoder) == ("nv12", "h264_nvenc") else "yuv420p"
        return ([*NO_PROBE, "-f", "rawvideo", "-pix_fmt", pix_fmt, "-video_size", f"{w}x{h}", "-framerate", str(opts.fps),
                 "-thread_queue_size", str(opts.fps), "-i", "pipe:0"],        # one second: the encoder's own start
                f"setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,format={keep}")
    return (["-f", "image2pipe", "-thread_queue_size", "64", "-framerate", str(opts.fps), "-c:v", "mjpeg", "-i", "pipe:0"],
            f"scale={w}:{h}:force_original_aspect_ratio=decrease:in_range=full:out_range=limited,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p")


def ffmpeg_args(opts: TvOptions, out: Path, audio_fd: int | None = None, pulse: str | None = None,
                pix_fmt: str | None = None, resume: bool = False, sound_later: float = 0) -> list[str]:
    """Live: pictures on stdin at a constant rate + the casters (or silence) -> HLS in `out`.
    resume: go on with the playlist of an earlier ffmpeg (next number, a discontinuity).
    sound_later: s of silence before the sound, as the pictures take longer. ffmpeg adds it: sound written ahead of
    the pictures (0.1 s is enough) makes ffmpeg 7.1 stop reading raw pictures for ten seconds at the start."""
    keep = "12" if opts.profile == "relay" else "6"
    pictures, look = picture_input(opts, pix_fmt)
    return [opts.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostats", *pictures, *audio_input(audio_fd, pulse),
            "-map", "0:v", "-map", "1:a", "-shortest", "-vf", look,
            *(["-af", f"adelay={round(1000 * sound_later)}:all=1"] if sound_later and audio_fd is not None else []),
            *video_encoder_args(opts), *AUDIO,
            "-f", "hls", "-hls_time", str(opts.segment), "-hls_list_size", keep, "-hls_delete_threshold", keep,
            "-hls_flags", "delete_segments+independent_segments+temp_file" + ("+append_list" if resume else ""),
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


def recognition_filter(font: str) -> str:
    """Present the field guide at the clip's native size inside a 1080p slate."""
    filters = ["fps=30", "scale=896:504", "setsar=1", "pad=1920:1080:152:288:color=0x0b1116",
               "drawbox=x=152:y=265:w=896:h=3:color=0xffc857:t=fill",
               "drawbox=x=152:y=824:w=1616:h=1:color=0x37454d:t=fill"]
    for label, x, y, size, color in (
        ("SHIPOPS   /   THE TOKEN WARS   /   2028", 152, 175, 29, "ffc857"),
        ("RECORDED PATROL", 1136, 315, 29, "a0b5c5"),
        ("R-28", 1136, 392, 104, "eff3eb"),
        ("Recon rover at the", 1136, 578, 32, "d2dce1"),
        ("outpost checkpoint.", 1136, 628, 32, "d2dce1"),
        ("ESTABLISHING UPLINK TO THE WAR ROOM", 152, 864, 32, "eff3eb"),
        ("SHIPOPS TV", 1536, 867, 26, "ffc857"),
    ):
        filters.append(f"drawtext=fontfile={font}:text='{label}':fontsize={size}:fontcolor=0x{color}:x={x}:y={y}")
    return ",".join(filters + ["format=yuv420p"])


def tuning_args(opts: TvOptions, out: Path, font: str | None, seconds: int = 8, film: Path | None = None) -> list[str]:
    """The tuning loop: same size, rate, GOP, profile and audio layout as the live stream, CPU-encoded once."""
    gop = str(opts.fps * opts.segment)
    if film and font and opts.profile in ("native", "relay"):
        seconds = 6  # two complete shots, exactly three HLS segments
        source = ["-stream_loop", "-1", "-i", str(film)]
        filters = recognition_filter(font)
    else:
        source = ["-f", "lavfi", "-i", f"color=c=0x0d1117:s={opts.width}x{opts.height}:r={opts.fps}:d={seconds}"]
        filters = tuning_filter(opts, font)
    return [opts.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *source,
            *tuning_sound(seconds),
            "-filter_complex", f"[0:v]{filters}[v]", "-map", "[v]", "-map", "1:a", "-t", str(seconds),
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


def page_rates(sample: dict, suffix: str = "") -> dict:
    """Keep page_fps compatible with older kiosks without a direct draw counter."""
    raf, draw = sample["raf_fps"], sample["draw_fps"]
    page = draw if draw is not None else raf
    return {"page_fps" + suffix: round(page, 1), "raf_fps" + suffix: round(raf, 2),
            "draw_fps" + suffix: round(draw, 2) if draw is not None else None}


def verdict(report: dict, fps_target: int) -> dict:
    """Pure: the check's pass/fail from the measured report."""
    gpu = not is_software(report.get("renderer"))
    seg = report.get("segments", 0) >= 1 and report.get("segment_bytes", 0) > 10_000
    native = report.get("profile") in ("native", "relay")
    # Legacy reports only have page_fps. An explicitly missing counter in a
    # new report must never let a fast callback loop certify a native stream.
    draw = report.get("draw_fps", report.get("page_fps"))
    size_ok = (report.get("canvas_width"), report.get("canvas_height")) == (1920, 1080)
    peak = report.get("peak_triangles")
    budget = FILM_TRIANGLES if report.get("film") else TRIANGLE_BUDGET
    budget_ok = peak < budget if type(peak) is int and peak > 0 else None
    problems = []
    if not gpu:
        problems.append("Chromium uses a software renderer (check the ICD files and NVIDIA_DRIVER_CAPABILITIES)")
    if not seg:
        problems.append("no HLS segment was produced (see ffmpeg errors above)")
    if report.get("ffmpeg_exit", 0):
        problems.append("ffmpeg exited with an error")
    if report.get("film") and report.get("film_level") != 2:
        problems.append("full quality was too slow here: the page dropped effects to keep its frame rate")
    if (report.get("longest_still_ms") or 0) > LONGEST_STILL_MS:
        problems.append(f"the picture stood still for {report['longest_still_ms'] / 1000:.1f} s")
    if native:
        fresh = min(draw or 0, report.get("fresh_fps") or 0)
        fps_ok = fresh >= .95 * fps_target and report.get("repeat_pct", 100) <= 5
        if "fresh_fps" not in report:
            problems.append("the new pictures in the finished video could not be counted")
        if not size_ok:
            problems.append("expected a 1920 by 1080 War Room canvas")
        if draw is None:
            problems.append("War Room draw counter missing or reset during capture")
        elif not fps_ok:
            problems.append("native needs at least 95% drawn and fresh frames and at most 5% repeats")
        if not report.get("direct"):
            problems.append("TV renderer is missing or not in direct broadcast mode")
        if budget_ok is False:
            problems.append(f"War Room reached {peak} triangles (budget below {budget})")
    else:
        fps_ok = (draw or 0) >= fps_target * .8
    ok = not problems
    if not native and not fps_ok:  # The standard profile only warns about frame rate.
        problems.append("War Room draw counter unavailable" if draw is None else f"page renders below {int(fps_target * .8)} fps")
    return {"gpu": gpu, "segment_ok": seg, "fps_ok": fps_ok, "ok": ok, "problems": problems,
            "canvas_1080p": size_ok, "triangle_budget": budget, "triangle_budget_ok": budget_ok}


class PictureQueue:
    """One frame of jitter tolerance. Drop stale frames before decoding their JPEGs."""

    def __init__(self):
        self.pending = deque(maxlen=2)
        self.last = None
        self.got = self.fresh = self.dropped = 0
        self.trace: dict | None = None               # the check's times

    def push(self, encoded, stamp=None):
        self.got += 1
        if self.trace is not None and stamp is not None:
            self.trace.setdefault("captured", []).append(stamp)
        if len(self.pending) == self.pending.maxlen:
            self.dropped += 1
        self.pending.append(encoded)

    def take(self):
        if self.pending:
            self.last = base64.b64decode(self.pending.popleft())
            self.fresh += 1
        return self.last

    def settle(self) -> None:
        """The stream starts now. Two pictures at most are waiting, so none is too old."""


def picture_rates(stats: dict) -> dict:
    # Use only the active capture interval. Browser and encoder teardown can take seconds.
    elapsed = max(.001, stats.get("elapsed", 0))
    sent, fresh = stats.get("frames_out", 0), stats.get("fresh", 0)
    return {"capture_fps": round(stats.get("frames_in", 0) / elapsed, 2),
            "fed_fps": round(fresh / elapsed, 2), "frames_out": sent,
            "fed_repeats": max(0, sent - fresh), "fed_repeat_pct": round(100 * max(0, sent - fresh) / sent, 2) if sent else 100,
            "dropped": stats.get("dropped", 0)}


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
    """The stream's audio: lines one after another, silence between them. Thread-safe. The page decides who speaks
    next (airtime.js); here a line that has started is always finished. A correspondent goes before a machine that is
    still waiting. Lines queued for longer than `stale` seconds are dropped (the moment has passed)."""

    def __init__(self, rate: int = VOICE_RATE, stale: float = 12.0, clock=time.monotonic):
        self.rate, self.stale, self.clock = rate, stale, clock
        self._lock = threading.Lock()
        self._cur, self._pos = b"", 0
        self._queue: deque[tuple[float, bytes, str]] = deque()
        self.spoken = 0

    def drop_waiting(self, who: str | None = None) -> None:
        """Forget lines nobody has heard yet (only `who`'s when given). The line on air goes on."""
        with self._lock:
            self._queue = deque(item for item in self._queue if who and item[2] != who)

    def add(self, pcm: bytes, who: str = "ROOK") -> float:
        """Seconds until the line ends, including other voices ahead of it."""
        with self._lock:
            now = self.clock()
            self._queue = deque(item for item in self._queue if now - item[0] <= self.stale)
            ahead = len(self._cur) - self._pos
            ahead += sum(len(data) for _, data, _ in self._queue)
            self._queue.append((now, pcm + GAP, who))
            return (ahead + len(pcm)) / (2 * self.rate)

    def silence(self) -> None:
        with self._lock:
            self._cur, self._pos = b"", 0
            self._queue.clear()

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
                    _, self._cur, _ = self._queue.popleft()
                    self._pos = 0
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
        film = Path(__file__).parent / "web/static/tv/patrol.mp4"
        args = tuning_args(opts, tmp, font, film=film if film.is_file() else None)
        r = subprocess.run(args, capture_output=True, text=True, timeout=600)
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
    tab = (opts.width, opts.height) if "tab" in capture_methods(opts.capture) else None
    for i, mode in enumerate(modes):
        args = chromium_args(mode, bool(pulse), tab, roomy_shm())
        browser = await pw.chromium.launch(channel=launch_channel(opts.browser_channel), args=args,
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
    delay = 4000 if opts.profile == "relay" else 0
    await page.add_init_script(script=f"window.__shipopsTVFPS = {int(opts.fps)}; window.__shipopsLead = {delay};")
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

    sequence = 0

    async def hook(line, who="ROOK"):
        # The page fires this promise without blocking the render loop. Return
        # the duration so a cached response cannot outrun a cold human voice.
        nonlocal sequence
        if who in ("HOLD", "STOP"):
            # HOLD drops a voice that is still being prepared. Only STOP, when
            # the viewer's page ends, may silence one that is already talking.
            sequence += 1
            if who == "STOP":
                mixer.silence()
            else:
                mixer.drop_waiting()
            return 0
        if who not in ("ROOK", "VERA", "MACHINE") or not isinstance(line, str) or not line.strip():
            return 0
        turn = sequence
        if who != "MACHINE":
            mixer.drop_waiting("MACHINE")
        try:
            r = await page.request.get(voice_url(kiosk_url, who, line[:240]), timeout=10_000)
            if r.status == 200:
                pcm = pcm_from_wav(await r.body())
                if turn != sequence:
                    return 0
                duration = mixer.add(pcm, who)
                state["said"] += 1
                if state["said"] == 1:
                    log(f"casters on air ({who}: {len(pcm) / 2 / mixer.rate:.1f}s)")
                return duration
            state["quiet"] += 1
            why = r.headers.get("x-shipops-voice", str(r.status))
        except Exception as exc:  # noqa: BLE001 - one silent line, the stream goes on
            state["quiet"] += 1
            why = f"{type(exc).__name__}: {str(exc)[:120]}"
        if time.time() - state["last_log"] > 600:
            state["last_log"] = time.time()
            log(f"no voice for a caster line ({why}); {state['said']} spoken, {state['quiet']} silent so far")

        return 0

    return hook


class CastSource:
    """Pictures by CDP screencast: JPEGs, one devtools round trip each."""
    name, pix_fmt = "screencast", None
    sound_later = 0.14                               # s from the page's sound to its picture reaching ffmpeg (measured)

    def __init__(self, page, opts: TvOptions):
        self.page, self.opts, self.queue, self.failed = page, opts, PictureQueue(), ""

    def take(self, at=None):
        return self.queue.take()                     # these carry no drawing number: the next one, whatever it shows

    async def start(self) -> None:
        self.cdp = await self.page.context.new_cdp_session(self.page)
        first, loop = asyncio.Event(), asyncio.get_running_loop()

        def on_frame(params):
            self.queue.push(params["data"], params.get("metadata", {}).get("timestamp"))
            first.set()
            loop.create_task(self.cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]}))

        self.cdp.on("Page.screencastFrame", on_frame)
        await self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": 90 if self.opts.profile in ("native", "relay") else 80,
            "maxWidth": self.opts.width, "maxHeight": self.opts.height, "everyNthFrame": 1})
        await first.wait()

    async def close(self) -> None:
        try:
            await asyncio.wait_for(self.cdp.send("Page.stopScreencast"), 5)
        except Exception:  # noqa: BLE001 - the page may be gone already
            pass


def make_source(method: str, page, opts: TvOptions):
    if method == "tab":
        return tvtab.TabSource(page.context.browser, page, opts.width, opts.height, log)
    return CastSource(page, opts)


START_LIMIT = {"tab": 20, "screencast": 30}      # s until the first picture


async def start_source(methods: list[str], page, opts: TvOptions, stats: dict, make=make_source):
    """The first method that gives a picture; the ones that do not are taken off `methods`. stats: which and why."""
    while methods:
        method = methods[0]
        source, why = make(method, page, opts), ""
        try:
            await asyncio.wait_for(source.start(), START_LIMIT[method])
            note = f" ({stats['capture_reason']})" if stats.get("capture_reason") else ""
            stats["capture"] = method
            log(f"pictures by {method}{note}")
            return source
        except asyncio.TimeoutError:
            why = f"no picture within {START_LIMIT[method]} s"
        except Exception as exc:  # noqa: BLE001 - the next method may work
            why = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}"
        await source.close()
        give_up(methods, method, f"did not start: {why}", stats)
    raise RuntimeError(f"no pictures from the page ({stats.get('capture_reason')})")


def give_up(methods: list[str], method: str, why: str, stats: dict) -> None:
    methods.remove(method)
    stats["capture_reason"] = f"{method} capture {why}"
    log(stats["capture_reason"] + (f"; falling back to {methods[0]}" if methods else "; no other method left"))


# --- memory ------------------------------------------------------------------------------------------------------
CGROUP = Path("/sys/fs/cgroup")
MEMORY_SHARE = 0.75                                  # of the container's limit: 2.25 of 3 GiB
MEMORY_AGAIN = 60.0                                  # s: over the limit again this soon = the capture is not the cause


def memory_now(root: Path = CGROUP) -> tuple[int, int] | None:
    """(bytes in use, bytes allowed) of this container, without file cache the kernel can drop. In the TV pod that is
    the browser, ffmpeg and ShipOps, shared memory included: what the OOM killer counts. None: no limit to keep to."""
    try:
        limit = (root / "memory.max").read_text().strip()
        if limit == "max":
            return None
        stat = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
        used = int((root / "memory.current").read_text())
        return max(0, used - int(stat["inactive_file"]) - int(stat["active_file"])), int(limit)
    except (OSError, ValueError, KeyError):
        return None


def memory_action(memory: tuple[int, int] | None, method: str, since_renewed: float) -> str:
    """Pure: '' (fine), 'renew' (start tab capture afresh: Chromium lets go of its pictures) or 'exit' (a new
    renderer: the page itself grew, or renewing did not help)."""
    if memory is None or memory[0] < memory[1] * MEMORY_SHARE:
        return ""
    return "renew" if method == "tab" and since_renewed > MEMORY_AGAIN else "exit"


# --- pictures and sound into ffmpeg --------------------------------------------------------------------------------
STALE = 10.0                                         # s without a new picture before asking the page whether it draws
STUCK = 20.0                                         # s ffmpeg may take for one picture
DRAWN_JS = "() => window.__shipopsTV?.frames ?? null"


async def page_draws(page) -> bool:
    """Is the War Room still drawing? A page that hangs is not the capture's fault (another method will not help)."""
    try:
        a = await asyncio.wait_for(page.evaluate(DRAWN_JS), 5)
        await asyncio.sleep(1)
        return a is None or await asyncio.wait_for(page.evaluate(DRAWN_JS), 5) != a
    except Exception:  # noqa: BLE001 - hung or gone
        return False


def write_all(fd: int, data) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def unread(fd: int) -> int:
    """Bytes in the pipe that its reader has not taken yet."""
    return struct.unpack("i", fcntl.ioctl(fd, termios.FIONREAD, b"\0\0\0\0"))[0]


def tally(stats: dict, source) -> None:
    """Add a finished source's counts (a capture can have several, one after another)."""
    q = source.queue
    for key, n in (("frames_in", q.got), ("fresh", q.fresh), ("dropped", q.dropped)):
        stats[key] = stats.get(key, 0) + n


class Feed:
    """One ffmpeg with its pictures and sound, until stop, ffmpeg's end, or the pictures' end. `end` says why:
    stopped | ffmpeg | source | memory."""

    def __init__(self, source, page, opts: TvOptions, out: Path, stop: asyncio.Event, stats: dict,
                 mixer: Mixer | None, pulse: str | None, memory=memory_now):
        self.source, self.page, self.opts, self.out, self.stop, self.stats = source, page, opts, out, stop, stats
        self.mixer, self.pulse, self.memory = mixer, pulse, memory
        self.end = self.why = ""
        self.renewed = float("-inf")

    def finish(self, end: str, why: str = "") -> None:
        if not self.end:
            self.end, self.why = end, why

    async def renew(self) -> None:
        """A fresh start of the capture behind the running ffmpeg; the last picture stays on air meanwhile."""
        self.stats["renewed"] = self.stats.get("renewed", 0) + 1
        try:
            await asyncio.wait_for(self.source.renew(), START_LIMIT["tab"])
        except Exception as exc:  # noqa: BLE001
            return self.finish("source", f"did not start again: {type(exc).__name__}: {str(exc)[:200]}")
        self.renewed = asyncio.get_running_loop().time()

    async def watch(self, every: float = 2.0) -> None:
        """The capture's health and the container's memory."""
        loop = asyncio.get_running_loop()
        seen, seen_at = -1, loop.time()
        while not self.end:
            await asyncio.sleep(every)
            source = self.source
            if source.failed:
                return self.finish("source", f"died: {source.failed}")
            if source.queue.fresh != seen:
                seen, seen_at = source.queue.fresh, loop.time()
            elif loop.time() - seen_at > STALE:
                seen_at = loop.time()
                if await page_draws(self.page):
                    return self.finish("source", f"died: no new picture for {STALE:.0f} s while the page draws")
                log("no new picture: the page does not draw either")
            memory = self.memory()
            if memory:
                self.stats["memory_peak_mb"] = max(self.stats.get("memory_peak_mb", 0), memory[0] >> 20)
            action = memory_action(memory, source.name, loop.time() - self.renewed)
            if action:
                text = f"memory {memory[0] >> 20} MiB of {memory[1] >> 20} MiB"
                if action == "exit":
                    return self.finish("memory", text)
                log(f"{text}: starting the capture afresh")
                await self.renew()
                seen, seen_at = -1, loop.time()

    async def run(self, resume: bool = False) -> int:
        """Returns ffmpeg's exit code."""
        opts, stats, loop = self.opts, self.stats, asyncio.get_running_loop()
        sound = self.mixer is not None or bool(self.pulse)
        vr, vw = os.pipe()
        ar, aw = os.pipe() if sound else (None, None)
        try:
            fcntl.fcntl(vw, fcntl.F_SETPIPE_SZ, 1 << 20)          # a raw 1080p picture is 3 MB: fewer wake-ups
        except OSError:
            pass                                                   # over the user's pipe quota: only slower
        audio_stop, audio, rec, watcher, proc = threading.Event(), None, None, None, None
        t0 = None
        sent = 0
        trace = self.source.queue.trace = stats.get("trace")
        try:
            proc = await asyncio.create_subprocess_exec(
                *ffmpeg_args(opts, self.out, ar, self.pulse, self.source.pix_fmt, resume, self.source.sound_later), stdin=vr,
                pass_fds=(ar,) if sound else ())
            os.close(vr)
            vr = None
            if sound:
                os.close(ar)
                ar = None
            watcher = asyncio.create_task(self.watch())

            async def write(picture) -> None:
                begun = loop.time()
                job = asyncio.ensure_future(asyncio.to_thread(write_all, vw, picture))
                done, _ = await asyncio.wait({job}, timeout=STUCK)
                if not done:
                    log(f"ffmpeg took no picture for {STUCK:.0f} s: stopping it")
                    if proc.returncode is None:
                        proc.kill()                                 # breaks the pipe, so the writer returns
                stats["slowest_write_ms"] = max(stats.get("slowest_write_ms", 0), round(1000 * (loop.time() - begun)))
                await job

            # The clock starts when ffmpeg reads: until then pictures would only pile up and be thrown away.
            await write(self.source.take(loop.time()))
            sent = 1
            while unread(vw) and proc.returncode is None and not self.stop.is_set():
                await asyncio.sleep(0.005)
            self.source.queue.settle()
            t0 = loop.time()
            stats["on_air"] = True
            if self.pulse:                                         # sound and pictures start together
                rec = subprocess.Popen(parec_args(self.pulse), stdout=aw, stderr=subprocess.DEVNULL)
                os.close(aw)
                aw = None
            elif sound:                                            # loop.time() is time.monotonic(): one clock for both
                audio = threading.Thread(target=pump_audio, args=(aw, self.mixer, audio_stop, t0), daemon=True)
                audio.start()
            rate_at, rate_in = t0, self.total_fresh()
            while not self.stop.is_set() and proc.returncode is None and not self.end:
                now = loop.time()
                if now - rate_at >= RATE_EVERY:                    # how smooth the picture really is
                    log(frame_rate_line(self.total_fresh() - rate_in, now - rate_at, opts.fps))
                    rate_at, rate_in = now, self.total_fresh()
                n = frames_due(t0, now, opts.fps, sent, burst=3)
                for _ in range(n):
                    before = self.source.queue.fresh
                    picture = self.source.take(t0 + sent / opts.fps)    # by the stream's time, also when catching up
                    if trace is not None and self.source.queue.fresh != before:
                        trace.setdefault("fed", []).append(loop.time())
                    await write(picture)
                    sent += 1
                await asyncio.sleep(max(0.0, t0 + sent / opts.fps - loop.time()))
        except (BrokenPipeError, ConnectionResetError):
            log("ffmpeg closed its input")
        finally:
            self.finish("stopped" if self.stop.is_set() else "ffmpeg")
            stats["elapsed"] = stats.get("elapsed", 0) + (loop.time() - t0 if t0 is not None else 0)
            stats["frames_out"] = stats.get("frames_out", 0) + sent
            if watcher is not None:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
            os.close(vw)
            audio_stop.set()                                       # then EOF on the audio pipe, so ffmpeg can finish
            if audio is not None:
                await asyncio.to_thread(audio.join, 1)
            for fd in (vr, ar, aw):
                if fd is not None:
                    os.close(fd)
            if rec is not None:
                rec.terminate()
                try:
                    await asyncio.to_thread(rec.wait, 2)
                except subprocess.TimeoutExpired:
                    rec.kill()
            await self.source.close()
            tally(stats, self.source)
            if proc is not None:
                try:
                    await asyncio.wait_for(proc.wait(), timeout=15)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
        return proc.returncode or 0

    def total_fresh(self) -> int:
        return self.stats.get("fresh", 0) + self.source.queue.fresh


TAB_DIED = "tab-capture-died"                        # in the workdir: a crash must not repeat with every new renderer
TAB_REST = 600.0                                     # s before tab capture is tried again after one


def rest(diary: Path, why: str) -> None:
    try:
        diary.parent.mkdir(parents=True, exist_ok=True)
        diary.write_text(why)
    except OSError as exc:
        log(f"could not note it for the next renderer: {exc}")


def recently(diary: Path, within: float = TAB_REST) -> float | None:
    """Seconds since the file was written, if that is not long ago."""
    try:
        ago = time.time() - diary.stat().st_mtime
    except OSError:
        return None
    return max(0.0, ago) if ago < within else None


async def capture(page, opts: TvOptions, out: Path, stop: asyncio.Event, stats: dict, mixer: Mixer | None = None,
                  pulse: str | None = None, make=make_source, feed=Feed) -> int:
    """Pictures and sound -> ffmpeg -> HLS until `stop` is set, the page crashes or ffmpeg exits. When the capture
    dies the next method takes over with a new ffmpeg on the same playlist. Returns ffmpeg's code."""
    out.mkdir(parents=True, exist_ok=True)
    methods, resume, lost = capture_methods(opts.capture), False, []
    diary = Path(opts.workdir) / TAB_DIED
    ago = recently(diary)
    if len(methods) > 1 and ago is not None:
        give_up(methods, "tab", f"ended the last renderer {ago:.0f} s ago", stats)

    def gone(*_) -> None:                                  # serve starts a new renderer
        if not stop.is_set():
            lost.append(True)
            log("the browser or the War Room page is gone")
            if stats.get("capture") == "tab":
                rest(diary, "the browser ended during tab capture\n")
            stop.set()
    page.on("crash", gone)
    page.on("close", gone)
    while True:
        source = await start_source(methods, page, opts, stats, make)
        run = feed(source, page, opts, out, stop, stats, mixer, pulse)
        code = await run.run(resume)
        if run.end == "source" and not stop.is_set():
            give_up(methods, source.name, run.why, stats)
            if methods:
                resume = True
                continue
            return code or 1
        if run.end == "memory":
            log(f"{run.why}: the renderer starts over")
            if source.name == "tab":                       # a fresh start did not help: let the next one rest it too
                rest(diary, "tab capture did not free its memory\n")
            return code or 1
        return code or int(bool(lost))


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
    return rc if stop.is_set() else (rc or 1)       # an exit without being asked to stop is a failure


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


# The number of the drawn picture as 20 black or white squares in the corner, written by the same statement that counts
# the picture. It goes through the capture, the encoder and the segments, so the finished video itself says how many
# different pictures it shows. Only the check adds it.
STRIP_JS = """() => { const tv = window.__shipopsTV; if (!tv || !Number.isSafeInteger(tv.frames)) return false;
  const c = document.createElement('canvas'); c.width = 320; c.height = 16;
  c.style.cssText = 'position:fixed;left:0;top:0;width:320px;height:16px;z-index:2147483647';
  document.body.append(c); const x = c.getContext('2d'); let n = tv.frames;
  const drawn = window.__shipopsDrawn = [];
  const show = () => { if (drawn.push(performance.now()) > 40000) drawn.shift();
    for (let i = 0; i < 20; i++) { x.fillStyle = n >> i & 1 ? '#fff' : '#000'; x.fillRect(i * 16, 0, 16, 16); } };
  Object.defineProperty(tv, 'frames', {configurable: true, get: () => n, set: (v) => { n = v; show(); }}); show(); return true; }"""
STRIP_ROW = 640                                      # bytes per picture: 320 x 2 grey pixels from the strip's middle
KEEP_SEGMENTS = 90                                   # of the finished video, for the count (three minutes)


def strip_numbers(rows: bytes) -> list[int]:
    """Pure: the picture numbers in the decoded strip."""
    return [sum(1 << i for i in range(20) if rows[at + i * 16 + 8] > 127)
            for at in range(0, len(rows) - STRIP_ROW + 1, STRIP_ROW)]


def video_rates(numbers: list[int], fps: int) -> dict:
    """Pure: new pictures per second and repeats in a finished constant-rate video."""
    if not numbers:
        return {}
    shown = Counter(numbers)
    new, run, longest = len(shown), 1, 1
    for a, b in zip(numbers, numbers[1:]):
        run = run + 1 if a == b else 1
        longest = max(longest, run)
    return {"video_pictures": len(numbers), "fresh_fps": round(new * fps / len(numbers), 2),
            "repeat_pct": round(100 * (len(numbers) - new) / len(numbers), 2),
            "longest_still_ms": round(1000 * (longest - 1) / fps),
            "drawings_unused": max(shown) - min(shown) + 1 - new, "drawings_twice": sum(n > 1 for n in shown.values()),
            "out_of_order": sum(b < a for a, b in zip(numbers, numbers[1:]))}


def spacing(times: list[float]) -> dict | None:
    """Pure: ms between neighbours (times in seconds, in order): median, 95th percentile, longest."""
    gaps = sorted(1000 * (b - a) for a, b in zip(times, times[1:]))
    if not gaps:
        return None
    return {"median": round(gaps[len(gaps) // 2], 1), "p95": round(gaps[min(len(gaps) - 1, len(gaps) * 95 // 100)], 1),
            "longest": round(gaps[-1], 1)}


def trace_report(trace: dict, drawn: list[float]) -> dict:
    """Pure: the spacing at each step from the drawing to ffmpeg. `copied`: the first picture of each drawing (tab
    capture). drawings_missed: drawings the capture never gave; the rest of the unused ones were dropped here."""
    copied = sorted(trace.get("copied", []), key=lambda c: c[0])      # posts can overtake each other
    out = {f"{step}_ms": spacing(times) for step, times in
           (("drawn", drawn), ("captured", sorted(trace.get("captured", []))), ("copied", [at for at, _ in copied]),
            ("fed", trace.get("fed", [])))}
    numbers = [n for _, n in copied]
    known = [n for n in numbers if n is not None]
    if numbers:
        out["marks_unread"] = len(numbers) - len(known)
    if known:                                          # the mark counts to 4095 and starts again
        out["drawings_missed"] = sum(max(0, (b - a) % 4096 - 1) for a, b in zip(known, known[1:]))
    return out


def keep_segments(live: Path, kept: Path) -> None:
    """Hold on to finished segments that ffmpeg will delete (hard links; the oldest go)."""
    kept.mkdir(parents=True, exist_ok=True)
    try:
        listed = parse_playlist((live / LIVE_PLAYLIST).read_text())
    except OSError:
        return
    for seg in listed:
        try:
            os.link(live / seg.uri, kept / seg.uri)
        except OSError:                                # kept already, or gone
            pass
    for old in sorted(kept.glob("seg_*.ts"))[:-KEEP_SEGMENTS]:
        old.unlink()


def count_video(ffmpeg: str, kept: Path, fps: int) -> dict:
    rows = b""
    for seg in sorted(kept.glob("seg_*.ts")):
        rows += subprocess.run([ffmpeg, "-loglevel", "error", "-i", str(seg), "-map", "0:v", "-fps_mode", "passthrough",
                                "-vf", "crop=320:2:0:7,format=gray", "-f", "rawvideo", "-"],
                               stdout=subprocess.PIPE, timeout=60).stdout
    return video_rates(strip_numbers(rows), fps)


def cpu_seconds(root: Path = CGROUP) -> float | None:
    try:
        return int((root / "cpu.stat").read_text().split("usage_usec", 1)[1].split()[0]) / 1e6
    except (OSError, ValueError, IndexError):
        return None


async def check(opts: TvOptions, seconds: int) -> dict:
    """The channel's own path (browser, capture method, sound card, encoder, segments) for `seconds`, measured."""
    from playwright.async_api import async_playwright
    report: dict = {"encoder": opts.encoder, "profile": opts.profile, "size": f"{opts.width}x{opts.height}",
                    **ffmpeg_facts(opts.ffmpeg), "icd_files": {f: os.path.isfile(f) for f in ICD_FILES},
                    "nvidia_driver_capabilities": os.environ.get("NVIDIA_DRIVER_CAPABILITIES", "")}
    url = opts.kiosk_url or f"http://127.0.0.1:{start_demo_dashboard()}/#/war?broadcast=1"
    report["kiosk"] = "custom" if opts.kiosk_url else "built-in demo War Room"
    out, kept = Path(opts.workdir) / "check", Path(opts.workdir) / "check-kept"
    for folder in (out, kept):
        shutil.rmtree(folder, ignore_errors=True)
    stop, stats, task = asyncio.Event(), {"trace": {}}, None
    drawn: list[float] = []
    card = start_pulse(Path(opts.workdir))
    pulse = card[1] if card else None
    try:
        async with async_playwright() as pw:
            browser, mode, renderer = await open_browser(pw, opts, pulse)
            report.update(gl=mode, renderer=renderer, sound="page" if pulse else "casters")
            try:
                mixer = None if pulse else Mixer()
                page = await open_kiosk(browser, opts, with_sound(url) if pulse else url, mixer)
                await asyncio.sleep(8)                                # the War Room settles its auto quality
                strip = await page.evaluate(STRIP_JS)
                report.update(page_rates(await page.evaluate(FPS_JS, 5000), "_idle"))
                task = asyncio.create_task(capture(page, opts, out, stop, stats, mixer, pulse))

                async def wait(length: float) -> None:
                    end = time.monotonic() + length
                    while time.monotonic() < end and not task.done():
                        keep_segments(out, kept)
                        await asyncio.sleep(min(1, max(0, end - time.monotonic())))

                for _ in range(80):                                   # a fallback can take its time to start
                    if task.done() or stats.get("on_air"):
                        break
                    await asyncio.sleep(1)
                await page.evaluate("() => { if (window.__shipopsDrawn) window.__shipopsDrawn.length = 0; }")
                cpu, began = cpu_seconds(), time.monotonic()
                await wait(3)
                report.update(page_rates(await page.evaluate(FPS_JS, 5000)))   # while capturing + encoding
                await wait(max(0, seconds - 8))
                if cpu is not None:
                    report["cpu_cores"] = round((cpu_seconds() - cpu) / (time.monotonic() - began), 2)
                report.update(await page.evaluate("""() => {
                  const c = document.querySelector('#war canvas'), tv = window.__shipopsTV;
                  return {canvas_width: c?.width, canvas_height: c?.height, direct: !!tv?.direct, film: !!tv?.film, film_level: tv?.level,
                          peak_triangles: tv?.peakTriangles, peak_calls: tv?.peakCalls};
                }"""))
                drawn = [ms / 1000 for ms in await page.evaluate("() => window.__shipopsDrawn ?? []")]
                stop.set()
                report["ffmpeg_exit"] = await task
            except Exception as exc:
                if task and task.done() and not task.cancelled() and task.exception() is None:
                    raise RuntimeError(f"the renderer ended during {stats.get('capture')} capture "
                                       f"(exit {task.result()}): {str(exc)[:150]}") from exc
                raise
            finally:
                await browser.close()
    finally:
        if card:
            card[0].kill()
    keep_segments(out, kept)
    report.update(picture_rates(stats))
    report.update(trace_report(stats["trace"], drawn))
    report.update({k: stats[k] for k in ("capture", "capture_reason", "renewed", "memory_peak_mb", "slowest_write_ms") if k in stats})
    segs = sorted(kept.glob("seg_*.ts"))
    listed = parse_playlist((out / LIVE_PLAYLIST).read_text()) if (out / LIVE_PLAYLIST).is_file() else []
    report.update(segments=len(segs), listed=len(listed), segment_bytes=segs[0].stat().st_size if segs else 0)
    if strip:
        report.update(await asyncio.to_thread(count_video, opts.ffmpeg, kept, opts.fps))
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
              f"captured {report.get('capture_fps')}, fed to ffmpeg {report.get('fed_fps')}")
        print(f"capture    {report.get('capture')}" + (f"  ({report['capture_reason']})" if report.get("capture_reason") else ""))
        print(f"video      {report.get('fresh_fps')} new pictures/s in the finished {report.get('size')} video, "
              f"repeats {report.get('repeat_pct')}%, longest still {report.get('longest_still_ms')} ms, "
              f"out of order {report.get('out_of_order')}")
        for step, what in (("drawn", "between drawings"), ("captured", "between captured pictures"),
                           ("copied", "between new drawings captured"), ("fed", "between new pictures given to ffmpeg")):
            gap = report.get(step + "_ms")
            if gap:
                print(f"spacing    {gap['median']} ms median, {gap['p95']} p95, {gap['longest']} longest  {what}")
        print(f"drawings   {report.get('drawings_unused')} never shown, {report.get('drawings_twice')} shown twice or more"
              + (f"; {report.get('drawings_missed')} never captured, {report['marks_unread']} marks not readable"
                 if "marks_unread" in report else ""))
        print(f"cost       {report.get('cpu_cores')} cores, memory peak {report.get('memory_peak_mb')} MiB, "
              f"capture renewed {report.get('renewed', 0)} times")
        print(f"draw fps   {report.get('draw_fps_idle')} idle / {report.get('draw_fps')} while encoding, "
              f"rAF {report.get('raf_fps_idle')} idle / {report.get('raf_fps')} while encoding")
        print(f"canvas     {report.get('canvas_width')} x {report.get('canvas_height')}, "
              f"peak triangles {report.get('peak_triangles')}, below {report.get('triangle_budget')}: {report.get('triangle_budget_ok')}")
        print(f"encoder    {report.get('encoder')}  ({report.get('ffmpeg')}; nvenc listed: {report.get('nvenc_listed')})")
        print(f"segments   {report.get('segments')} written, first {report.get('segment_bytes')} bytes")
        print(f"icd files  {report.get('icd_files')}")
        print("result     " + ("PASS" if report.get("ok") else "FAIL") +
              "".join(f"\n  - {p}" for p in report.get("problems", [])))
    print("SHIPOPS_TV_CHECK " + json.dumps(report, separators=(",", ":")), flush=True)
    return 0 if report.get("ok") else 1
