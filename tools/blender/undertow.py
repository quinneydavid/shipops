"""Undertow. Original music, percussion and a machine transmission made from oscillators.

blender -b -P tools/blender/undertow.py -- --out shipops/web/static/audio --sample Undertow.ogg

Uses Blender's NumPy and Audaspace packages. No sample libraries or voices are required.
"""
import argparse
import sys
from pathlib import Path

import bpy  # noqa: F401  Blender provides Audaspace
import aud
import numpy as np

RATE = 24000
TAU = np.pi * 2
BAR = 2  # 6/8, dotted quarter = 60
LENGTH = 16 * BAR * RATE


def time(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def hz(note):
    return 440 * 2 ** ((note-69)/12)


def normal(x, peak):
    return x * (peak / np.max(np.abs(x)))


def add(mix, at, sound, pan=0):
    """Write a note and wrap its release across the stereo loop boundary."""
    start = round(at * RATE) % len(mix)
    n = min(len(sound), len(mix)-start)
    stereo = sound[:, None] * np.sqrt([1-pan, 1+pan])
    mix[start:start+n] += stereo[:n]
    mix[:len(sound)-n] += stereo[n:]


def window(t, rise, release):
    return np.minimum(1, np.minimum(t/rise, (t[-1]-t)/release)) ** 2


def score():
    # C-sharp minor. The tonic stays in the inner voices while low brass
    # moves underneath it. The second phrase changes the last two chords.
    chords = [(37, 44, 52, 63), (33, 40, 49, 59), (30, 42, 49, 57), (35, 42, 51, 61),
              (37, 44, 52, 59), (33, 40, 49, 64), (38, 45, 54, 61), (32, 44, 51, 60)]
    music = np.zeros((LENGTH, 2))
    engine = np.zeros_like(music)
    rng = np.random.default_rng(1773)
    for i, (root, *upper) in enumerate(chords):
        start = i * 2 * BAR
        t = time(5.6)
        env = window(t, 1.42, 1.6)
        # The low reed stays centred. Let the upper partials drift apart.
        phase = TAU * hz(root) * t - .24 * np.exp(-9*t)
        bass = np.sin(phase) + .26*np.sin(phase*2) + .145*np.sin(phase*3)
        add(music, start-.8, .269*bass*env)
        for j, note in enumerate(upper):
            for side in (-1, 1):
                speed = hz(note) * (1 + side*.0027)
                a = TAU*speed*t + .26*np.sin((4.7+j*.43)*t+side*i)
                air = .5+.5*np.cos(2.7*t + i + 2*j)
                bowed = np.sin(a) + .29*np.sin(a*2+.2*air) + .21*air*np.sin(3*a)
                add(music, start-.71+j*.07, bowed*env*(.046-.006*j), .77*side)
        # A soft glass beacon against a descending, detuned answering voice.
        for step, note, gain in [(1.5, [68, 71, 69, 66, 68, 73, 69, 68][i], 1),
                                 (4.5, [75, 76, 73, 68, 75, 76, 78, 72][i], .62),
                                 (8, [76, 73, 68, 71, 80, 75, 73, 63][i], .73)]:
            t = time(3.91)
            a = TAU*hz(note)*t - .11*np.sin(19*t)
            bell = np.sin(a+.52*np.sin(a*2.01)*np.exp(-9*t)) + .187*np.sin(a*2.004)
            bell *= .131*gain*np.exp(-1.61*t)*window(t,.052,.42)
            add(music, start+step/3, bell, -.26)
            add(music, start+step/3+.504, bell*.34, .74)
            add(music, start+step/3+1.017, bell*.175, -.69)
        if i in (1, 3, 5, 6):
            t = time(3.87)
            tone = TAU*hz(upper[1])*t + 4*np.exp(-1.61*t) + .28*np.sin(8*t)
            call = np.sin(tone+.3*np.sin(tone)) + .22*np.sin(1.996*tone)
            add(music, start+.68, .073*call*window(t,1.8,1.72), .36)

        # Separate stress layer. Engine strokes and paired braked-chain taps
        # leave room in the middle of the bar for radio transmissions.
        for step in ([0, 2.5, 3, 5, 6, 8, 9, 11.5] if i%2 else [0, 2, 3, 4.5, 6, 8.5, 9]):
            t = time(.84)
            accent = 1 if step%3 == 0 else .59
            drum = np.sin(TAU*(46*t + 2.55*(1-np.exp(-45*t))))
            grit = np.tanh(2.1*np.sin(TAU*hz(root+12)*t)) * np.exp(-6*t)
            shape = window(t, .004, .3)
            add(engine, start+step/3, (drum*np.exp(-11*t)+.34*grit)*shape*accent)
        for step in [1, 2.5, 4, 5, 7, 8.5, 10, 11]:
            t = time(.47)
            phase = TAU * (285*t + .31*(1-np.exp(-32*t)))
            clang = np.sin(phase) + .43*np.sin(phase*3.12) + .34*np.sin(phase*5.46)
            hiss = np.diff(rng.normal(size=len(t)), prepend=0)
            strike = (.14*clang*np.exp(-15*t) + .07*hiss*np.exp(-57*t)) * window(t, .002, .11)
            add(engine, start+step/3, strike * (.98 if step in (4, 10) else .51), .42)
            add(engine, start+step/3+.076, strike*.32, -.58)
        if i%2:
            t = time(1.4)
            # Inhale before the downbeat. Reverse the entire envelope, including the tail.
            swell = np.sin(TAU*hz(root+19)*t + .61*np.sin(TAU*hz(root+31)*t))
            add(engine, start+2.57, (.23*swell*np.exp(-3*t)*window(t,.045,.14))[::-1], -.33)
    return normal(music, .66), normal(np.tanh(engine*1.52), .77)


def intercept():
    """A vowel synthesiser with two detuned copies and a receiver latch."""
    # /j u:/, /a: r/, /au r s/. Frequencies control three vocal tract resonances.
    frames = [(0, 214, 2234, 3092, 0), (.074, 282, 1913, 2841, .8), (.231, 295, 876, 2240, 1),
              (.435, 301, 837, 2281, .87), (.499, 287, 839, 2201, 0),
              (.58, 641, 1173, 2500, 0), (.697, 755, 1241, 2512, 1), (.928, 493, 1192, 1511, .8),
              (1.06, 441, 1262, 1491, 0), (1.12, 710, 1069, 2511, 0),
              (1.233, 739, 1071, 2484, 1), (1.451, 461, 803, 2067, .97),
              (1.64, 398, 1171, 1537, .96), (1.79, 321, 1335, 1537, 0)]
    ts, *formants, amp = np.array(frames).T
    t = time(ts[-1])
    gain = np.interp(t, ts, amp)
    bands = [np.interp(t, ts, y) for y in formants]
    pitch = np.interp(t, [0,.4,.6,1.1,1.28,1.8], [118,101,125,93,87,69])
    out = np.zeros((round(2.76*RATE), 2))
    for ratio, weight, offset, pan in [(1, 1, .14, -.08), (.72, .51, .216, .6), (1.052, .41, .182, -.59)]:
        f = pitch*ratio*(1+.009*np.sin(TAU*22*t))
        phase = TAU*np.cumsum(f)/RATE
        voice = np.zeros_like(t)
        for n in range(1, 51):
            harmonics = .43/n
            for center, width, power in zip(bands, [74, 93, 133], [1, .69, .32]):
                harmonics += power*np.exp(-.5*((n*f-center)/width)**2)
            voice += harmonics * np.sin(n*phase)
        voice = np.tanh(.47*voice) * gain * (.82+.18*np.cos(TAU*39*t))
        add(out, offset, voice*weight, pan)
        add(out, offset+.218, voice*weight*.203, -pan)
    rng = np.random.default_rng(635)
    t = time(.38)
    hiss = np.diff(rng.normal(size=len(t)), prepend=0)
    add(out, 1.839, .083*window(t,.067,.277)*hiss)
    t = time(.087)
    for start, f in [(0, 1324), (.074, 951), (2.303, 658)]:
        add(out, start, .15*np.sin(TAU*f*t)*window(t,.014,.058))
    return normal(out, .72)


def write(path, mix):
    samples = np.ascontiguousarray(mix, dtype=np.float32)
    assert np.isfinite(samples).all() and np.max(np.abs(samples)) < 1
    aud.Sound.buffer(samples, RATE).write(str(path), RATE, 2, aud.FORMAT_S16, aud.CONTAINER_OGG,
                                        aud.CODEC_VORBIS, 80000, 4096)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    music, pulse = score()
    machine = intercept()
    write(args.out / "undertow.ogg", music)
    write(args.out / "turbine.ogg", pulse)
    if args.sample:
        t = np.arange(LENGTH)[:, None]/RATE
        tension = np.clip((t-5)/7, 0, 1)*np.clip((29-t)/5, 0, 1)
        mix = .71*music + .42*pulse*tension
        mix *= 1-.59*np.exp(-((t-17.2)/1.64)**6)
        mix[16*RATE:16*RATE+len(machine)] += .8*machine
        mix *= np.clip((32-t)/2, 0, 1)*np.clip(t*2, 0, 1)
        write(args.sample, normal(mix, .84))


if __name__ == "__main__":
    main()
