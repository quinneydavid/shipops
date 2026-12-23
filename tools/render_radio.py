"""Bake the offline radio pack with Kokoro ONNX. Model files stay outside Git."""
import argparse
import io
import os
import urllib.error
import urllib.request
import json
from pathlib import Path
import re

AUDIO = Path(__file__).resolve().parents[1] / "shipops/web/static/audio"
# Offline defaults mirror tv.Voice. Keep the machine's delivery conversational.
READERS = {"ROOK": ("am_michael", 1.12, "en-us"),
           "VERA": ("bf_emma", 1.0, "en-gb"),
           "MACHINE": ("af_alloy", 1.0, "en-us")}


def gateway(text, voice, speed):
    """Send one public script line to the configured speech service."""
    import soundfile as sf
    base, key = os.getenv("OPENAI_BASE_URL"), os.getenv("OPENAI_API_KEY")
    if not base or not key:
        raise SystemExit("Set OPENAI_BASE_URL and OPENAI_API_KEY in the environment.")
    body = {"model": "speaches-ai/Kokoro-82M-v1.0-ONNX", "input": text,
            "voice": voice, "speed": speed, "response_format": "wav"}
    # Never forward authorization through a redirect.
    class Direct(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    try:
        request = urllib.request.Request(base.rstrip("/") + "/audio/speech", data=json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.build_opener(Direct).open(request, timeout=60) as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000 or not data.startswith(b"RIFF") or data[8:12] != b"WAVE":
            raise ValueError
        return sf.read(io.BytesIO(data), dtype="float32")
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"Speech service returned HTTP {exc.code}") from None
    except (OSError, RuntimeError, ValueError):
        raise SystemExit("Speech service unavailable or invalid WAV returned") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--models", type=Path)
    source.add_argument("--gateway", action="store_true", help="Use the configured speech gateway")
    parser.add_argument("--out", type=Path, default=AUDIO)
    parser.add_argument("--sample", type=Path, help="Write a separate three-speaker listening test")
    parser.add_argument("--machine-only", action="store_true", help="Bake only the machine's lines")
    parser.add_argument("--tour-only", action="store_true", help="Bake only the recorded field tour")
    parser.add_argument("--only", default="", help="Bake only the lines whose key starts with this, such as mutter")
    opts = parser.parse_args()
    import numpy as np
    import soundfile as sf
    if opts.models:
        from kokoro_onnx import Kokoro
        engine = Kokoro(str(opts.models / "kokoro-v1.0.onnx"), str(opts.models / "voices-v1.0.bin"))
    opts.out.mkdir(exist_ok=True, parents=True)
    clips = {}
    for key, (role, text) in json.loads((AUDIO / "voices.json").read_text())["lines"].items():
        if not key.startswith(opts.only):
            continue
        if opts.tour_only and not key.startswith("tour"):
            continue
        if opts.machine_only and role != "MACHINE":
            continue
        if not re.fullmatch("[a-z]+", key):
            raise ValueError("Unexpected line key")
        voice, speed, lang = READERS[role]
        if opts.gateway:
            pcm, rate = gateway(text, voice, speed)
        else:
            pcm, rate = engine.create(text, voice=voice, speed=speed, lang=lang)
        if (rate != 24000 or pcm.ndim != 1 or not rate * .5 < len(pcm) < 12*rate
                or not np.isfinite(pcm).all() or np.max(np.abs(pcm)) < .001):
            raise ValueError(f"Invalid speech for {key}")
        pcm = pcm * (.82 / np.max(np.abs(pcm)))
        clips[key] = pcm
        sf.write(opts.out / f"field-{key}.ogg", pcm, rate, subtype="VORBIS")
        print(key, role, round(len(pcm)/rate, 2), flush=True)
    if opts.sample:
        mix = []
        order = list(clips) if opts.tour_only or opts.machine_only or opts.only else ["rook", "vera", "intercept", "signal", "critical", "stop", "empty"]
        for key in order:
            mix.extend((clips[key], np.zeros(10800)))
        # The Vorbis encoder runs out of stack on minutes of audio in one write.
        with sf.SoundFile(opts.sample, "w", 24000, 1, subtype="VORBIS", format="OGG") as out:
            for part in mix:
                for i in range(0, len(part), 24000):
                    out.write(part[i:i + 24000])


if __name__ == "__main__":
    main()
