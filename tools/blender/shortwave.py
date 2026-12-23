"""Original War Room score and machine radio. Run in Blender 4.5.

blender -b -P tools/blender/shortwave.py -- --out shipops/web/static/audio
Use --sample out.ogg for an audition mix. All offsets are seconds.
"""
import argparse
import sys
from pathlib import Path

import bpy  # noqa: F401  Blender provides Audaspace
import aud
import numpy as np

RATE = 24000
BEAT = .625  # 96 bpm
BAR = 4 * BEAT
LENGTH = round(8 * BAR * RATE)
TAU = np.pi * 2


def clock(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def normal(x, peak):
    return x * (peak / np.max(np.abs(x)))


def add(track, start, signal, pan=0):
    # Wrap the release of each voice through bar one, including delay tails.
    offset = round(start * RATE) % len(track)
    stereo = signal[:, None] * np.sqrt([1 - pan, 1 + pan])
    n = min(len(track) - offset, len(signal))
    track[offset:offset + n] += stereo[:n]
    track[:len(signal) - n] += stereo[n:]


def synth():
    bed = np.zeros((LENGTH, 2))
    pulse = np.zeros_like(bed)
    rng = np.random.default_rng(2028)
    # D minor, with a suspended second held above the change of bass.
    for bar, root in enumerate([38, 38, 34, 34, 41, 36, 31, 33]):
        start = BAR * bar
        freq = 440 * 2 ** ((root - 69) / 12)
        t = clock(BAR + 1)
        shape = np.minimum(1, t * 2) * np.clip(BAR + 1 - t, 0, 1)
        add(bed, start - .4, .28 * np.sin(TAU * freq * t) * shape)
        for interval in [12, 19, 26 if bar != 7 else 25]:
            hz = freq * 2 ** (interval / 12)
            for side in [-1, 1]:
                a = TAU * hz * (1 + side * .002) * t + .18 * np.sin(26 * t + side)
                strings = np.sin(a) + .31 * np.sin(2 * a) + .13 * np.sin(3 * a)
                add(bed, start - .3, strings * shape * .041, side * .78)
        # Resonant struck steel and a pair of scattered echoes.
        for beat, note in [(0, [69, 65, 64, 62, 69, 72, 67, 64][bar]),
                           (2.5, [76, 69, 65, 57, 64, 67, 62, 61][bar])]:
            t = clock(3)
            a = TAU * 440 * 2 ** ((note - 69) / 12) * t
            strike = np.sin(a) + .33 * np.sin(2.013 * a) + .25 * np.sin(4.15 * a) * np.exp(-11*t)
            strike *= np.exp(-2.6*t) * (1 - np.exp(-210*t))
            for lag, vol, pan in [(0, .109, -.23), (.75, .039, .73), (1.5, .021, -.8)]:
                add(bed, start + (beat + lag) * BEAT, strike * vol, pan)
        # Same clock and key, isolated percussion for the stressed state.
        for beat in [0, .75, 1.5, 2, 2.75, 3.5]:
            t = clock(.56)
            kick = np.sin(TAU * (47*t + 3.2 * (1 - np.exp(-47*t))))
            grit = np.tanh(3 * np.sin(TAU * (freq * 2) * t)) * .18
            add(pulse, start + beat * BEAT, (kick + grit) * np.exp(-14*t) * (.7 if beat % 1 else 1))
        for step in range(16):
            t = clock(.19)
            hiss = np.diff(rng.normal(size=len(t)), prepend=0)
            add(pulse, start + step * BEAT / 4, hiss * np.exp(-45*t) * (.06 if step % 2 else .024),
                .58 if step % 2 else -.58)
            if step in (4, 12) or (bar % 4 == 3 and step == 15):
                hit = np.sin(TAU * 157*t) + .42 * np.sin(TAU * 331*t) + .53 * hiss
                add(pulse, start + step * BEAT / 4, .32 * hit * np.exp(-19*t), .12)
    return normal(bed, .62), normal(np.tanh(pulse), .76)


def read(path):
    return aud.Sound(str(path)).resample(RATE, False).data().mean(axis=1)


def machine(source):
    # Isolate "online" from our Kokoro status recording. A delayed lower
    # register slips out of sync with the centre, as if two boards are talking.
    voice = normal(read(source)[round(.325 * RATE):round(.91 * RATE)], .72)
    voice[:240] *= np.linspace(0, 1, 240)
    mix = np.zeros((2 * RATE, 2))
    for speed, start, level, pan in [(.68, .13, .68, 0), (.52, .16, .43, -.46), (.655, .19, .35, .61)]:
        t = clock(len(voice) / RATE / speed)
        pos = RATE * (speed * t + .00053 * np.sin(93*t))
        y = np.interp(pos, np.arange(len(voice)), voice, right=0)
        y = np.tanh(y * 3) * (.81 + .19*np.cos(TAU * 35*t))
        for delay, vol in [(0, 1), (.136, .18), (.275, .09)]:
            add(mix, start + delay, y * level * vol, pan)
    return normal(mix, .68)


def write(path, mix):
    samples = np.ascontiguousarray(mix, dtype=np.float32)
    assert np.isfinite(samples).all() and np.max(np.abs(samples)) < 1
    aud.Sound.buffer(samples, RATE).write(str(path), RATE, 2, aud.FORMAT_S16,
                                         aud.CONTAINER_OGG, aud.CODEC_VORBIS, 96000, 4096)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    bed, pulse = synth()
    voice = machine(args.out / "ops-online.ogg")
    write(args.out / "signal.ogg", bed)
    write(args.out / "pressure.ogg", pulse)
    if args.sample:
        t = np.arange(LENGTH)[:, None] / RATE
        mix = bed * .62 + pulse * .48 * np.clip((t - 5) / 5, 0, 1)
        mix *= (1 - .67 * np.exp(-((t-14)/1.24)**4))
        mix[13*RATE:15*RATE] += voice
        add(mix, 4.5, normal(read(args.out / "ops-tokens-low.ogg"), .56))
        mix *= np.clip((20 - t) / 2, 0, 1) * np.clip(t * 2, 0, 1)
        write(args.sample, normal(mix, .83))


if __name__ == "__main__":
    main()
