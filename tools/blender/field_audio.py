"""Service crew Foley from original resonators, filters and seeded noise.

blender -b -P tools/blender/field_audio.py -- --out shipops/web/static/audio --sample Field-Audio.ogg

Mono 24 kHz. Blender supplies both NumPy and the Audaspace Vorbis encoder.
"""
import argparse
import sys
from pathlib import Path

import bpy  # noqa: F401  loads Audaspace for the Python module build
import aud
import numpy as np

RATE = 24000
TAU = 2 * np.pi


def time(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def mix(out, start, samples):
    i = round(start * RATE)
    out[i:i+len(samples)] += samples


def noise(t, rng, center, width):
    bins = np.fft.rfftfreq(len(t), 1/RATE)
    band = np.exp(-.5 * ((bins-center)/width)**2)
    band[0] = 0
    samples = np.fft.irfft(np.fft.rfft(rng.normal(size=len(t))) * band, n=len(t))
    return samples / samples.std()


def radio():
    """Thumb switch, narrow receiver hiss and a clipped carrier locking in."""
    rng = np.random.default_rng(331)
    t = time(.46)
    switch = (.8*np.sin(TAU*573*t) + noise(t, rng, 3060, 1440)) * np.exp(-293*t)
    hiss = noise(t, rng, 2040, 634) + .46*noise(t, rng, 962, 209)
    gate = np.interp(t, [0,.022,.031,.084,.108,.211,.23,.252,.277,.34,.383,.386],
                     [0,0,.97,.65,.18,.08,.11,.34,.05,.21,.35,0])
    phase = TAU * (1180*t + .45*np.sin(47*t)*np.exp(-11*t))
    carrier = np.sin(phase) + .26*np.sin(2*phase)
    key = np.interp(t, [.087,.099,.132,.143,.157,.216,.22], [0,.5,.52,.04,.23,.16,0])
    return np.tanh(switch + .44*hiss*gate + carrier*key) * np.minimum(t/.0005, 1)


def breaker():
    """Steel contacts hit in sequence. The lighter return follows the lever at 2.22 s."""
    rng = np.random.default_rng(487)
    out = np.zeros_like(time(.98))
    for at, force, pitch in [(0, .46, 2.7), (.017, 1, 1), (.053, .32, 1.55),
                             (.116, .36, .73), (.704, .39, 2.2), (.723, .22, 2.65)]:
        t = time(.24)
        plate = np.zeros_like(t)
        for hz, level, decay in [(113,.66,26), (284,.55,26), (811,.21,44), (1770,.14,31), (2820,.11,47)]:
            phase = TAU * (pitch*hz*t + .145*(1-np.exp(-140*t)))
            plate += level * np.sin(phase) * np.exp(-decay*t)
        snap = noise(t, rng, 3150, 2080) * np.exp(-211*t)
        mix(out, at, force * (plate + .63*snap) * np.minimum(1, t/.0006))
    t = time(.43)
    spring = noise(t, rng, 1075, 185) * np.sin(np.pi*t/t[-1])**3
    mix(out, .269, .034*spring*(1+.48*np.sin(TAU*(12*t+32*t*t))))
    return np.tanh(1.54*out)


def warning():
    """A falling fourth in the key of the score. Muted cabinet speaker, no siren."""
    out = np.zeros_like(time(.84))
    for start, pitch, strength in [(0,659.25,.78), (.246,493.88,1)]:
        t = time(.53)
        phase = TAU*pitch*t + .22*np.sin(38*t)*np.exp(-8*t)
        body = np.sin(phase) + .15*np.sin(phase*2.012) + .077*np.sin(phase*3.1)
        fade = np.interp(t, [0,.021,.105,.18,.33,.53], [0,1,.82,.18,.044,0])
        tone = body*strength*fade
        mix(out, start, tone)
        mix(out, start+.059, tone*.103)
    return out


def write(path, samples):
    data = np.ascontiguousarray(samples[:, None], dtype=np.float32)
    assert np.isfinite(data).all() and np.max(np.abs(data)) < 1
    aud.Sound.buffer(data, RATE).write(str(path), RATE, 1, aud.FORMAT_S16,
                                      aud.CONTAINER_OGG, aud.CODEC_VORBIS, 56000, 4096)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    demo = np.zeros_like(time(4))
    for cue, peak, start in [(warning, .34, .16), (radio, .71, 1.55), (breaker, .82, 2.78)]:
        sound = cue()
        sound *= peak / np.max(np.abs(sound))
        write(args.out / f"crew-{cue.__name__}.ogg", sound)
        mix(demo, start, sound)
    if args.sample:
        write(args.sample, demo)


if __name__ == "__main__":
    main()
