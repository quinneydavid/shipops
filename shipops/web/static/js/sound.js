// War Room sound. Everything here is original: synthesised effects, a generative industrial/breakbeat score that
// follows the action, and pre-rendered radio voices (open-source Kokoro TTS + a radio chain, see audio/voices.json):
//   OPS      the base computer: flat, clipped status lines on events
//   units    gruff, terse radio replies when units are sent out or a base is selected
//   chatter  radio fragments cut into the music when things get busy
// The casters (Rook, Vera) speak with Kokoro voices from the dashboard (/api/tv/voice), browser speech as fallback.
export function createSound() {
  let ctx = null, outComp = null, master = null, music = null, crushIn = null, voiceBus = null, on = false, intensity = 0, timer = null;
  let voices = null, loading = null;
  const buf = new Map();
  const ensure = () => {
    if (ctx) return;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    master = ctx.createGain(); master.gain.value = 0.7;
    const comp = ctx.createDynamicsCompressor(); comp.threshold.value = -14; comp.ratio.value = 6;
    master.connect(comp); comp.connect(ctx.destination); outComp = comp;
    // music bus: a lo-fi crush (stepped wave shaper, mixed in) and a gentle top cut, like early-90s samplers
    music = ctx.createGain(); music.gain.value = 0.32; music.connect(master);
    crushIn = ctx.createGain();
    const crush = ctx.createWaveShaper(), steps = 48, curve = new Float32Array(1024);
    for (let i = 0; i < 1024; i++) { const x = i / 511.5 - 1; curve[i] = Math.round(x * steps) / steps; }
    crush.curve = curve;
    const dry = ctx.createGain(), wet = ctx.createGain(); dry.gain.value = 0.7; wet.gain.value = 0.45;
    const top = ctx.createBiquadFilter(); top.type = "lowpass"; top.frequency.value = 9500;
    crushIn.connect(dry); crushIn.connect(crush); crush.connect(wet); dry.connect(top); wet.connect(top); top.connect(music);
    voiceBus = ctx.createGain(); voiceBus.gain.value = 1.1; voiceBus.connect(master);
  };

  // --- voices -----------------------------------------------------------------------------------------------------
  async function loadVoices() {
    if (loading) return loading;
    loading = (async () => {
      try {
        voices = await (await fetch("/static/audio/voices.json")).json();
        const all = [...Object.values(voices.ops), ...voices.units, ...voices.special, ...voices.chatter];
        await Promise.all(all.map(async (f) => {
          try { buf.set(f, await ctx.decodeAudioData(await (await fetch(`/static/audio/${f}`)).arrayBuffer())); } catch { /* skip one clip */ }
        }));
      } catch { voices = null; }
    })();
    return loading;
  }
  function clip(f, out, { gain = 1, rate = 1, dur = 0, at = 0 } = {}) {
    const b = buf.get(f); if (!b) return 0;
    const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = b; s.playbackRate.value = rate; g.gain.value = gain;
    s.connect(g); g.connect(out); const t = at || ctx.currentTime + 0.02;
    if (dur) s.start(t, 0, dur); else s.start(t);
    return b.duration / rate;
  }
  const duck = (sec) => { const t = ctx.currentTime; music.gain.cancelScheduledValues(t); music.gain.setTargetAtTime(0.12, t, 0.05);
    music.gain.setTargetAtTime(0.32, t + sec, 0.4); };
  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  let opsBusyUntil = 0; const opsLast = new Map(), opsQueue = [];
  function announce(ev) {                      // the base computer: one line at a time, no repeats within 10 s
    if (!on || !voices || !voices.ops[ev]) return;
    const now = performance.now();
    if (now - (opsLast.get(ev) || 0) < 10000 || opsQueue.includes(ev)) return;
    opsLast.set(ev, now); opsQueue.push(ev); drainOps();
  }
  function drainOps() {
    if (!opsQueue.length || ctx.currentTime < opsBusyUntil) { if (opsQueue.length) setTimeout(drainOps, 300); return; }
    const ev = opsQueue.shift();
    SFX.blip(ctx.currentTime + 0.01);
    const d = clip(voices.ops[ev], voiceBus, { gain: 1.0, at: ctx.currentTime + 0.12 });
    opsBusyUntil = ctx.currentTime + 0.12 + d + 0.35; duck(d + 0.3);
    if (opsQueue.length) setTimeout(drainOps, (d + 0.5) * 1000);
  }
  let ackLast = 0;
  function ack(special = false) {              // a unit's radio reply (not more than one every 2.5 s)
    if (!on || !voices) return;
    const now = performance.now(); if (now - ackLast < 2500 || ctx.currentTime < opsBusyUntil) return; ackLast = now;
    const f = special && voices.special.length ? pick(voices.special) : pick(voices.units);
    SFX.radio(ctx.currentTime + 0.01); clip(f, voiceBus, { gain: 0.9, at: ctx.currentTime + 0.06, rate: 0.97 + Math.random() * 0.06 });
  }

  // --- synth parts --------------------------------------------------------------------------------------------------
  const noiseBuf = () => { const b = ctx.createBuffer(1, ctx.sampleRate * 1.5, ctx.sampleRate), d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; return b; };
  let nb = null;
  function noise(t, dur, freq, gain, type = "lowpass", out = master, q = 1) {
    nb = nb || noiseBuf(); const s = ctx.createBufferSource(); s.buffer = nb;
    const f = ctx.createBiquadFilter(); f.type = type; f.Q.value = q; f.frequency.setValueAtTime(freq, t);
    if (type === "lowpass") f.frequency.exponentialRampToValueAtTime(Math.max(40, freq / 6), t + dur);
    const g = ctx.createGain(); g.gain.setValueAtTime(gain, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
    s.connect(f); f.connect(g); g.connect(out); s.start(t, Math.random()); s.stop(t + dur + 0.02);
  }
  function tone(t, freq, dur, gain, type = "sawtooth", out = master, slide = 0) {
    const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.frequency.setValueAtTime(freq, t);
    if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(20, freq * slide), t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + 0.005); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(out); o.start(t); o.stop(t + dur + 0.05);
  }
  // drum machine
  const kick = (t, g = 1) => { tone(t, 160, 0.28, 0.9 * g, "sine", crushIn, 0.27); noise(t, 0.02, 4000, 0.25 * g, "highpass", crushIn); };
  const snare = (t, g = 1) => { noise(t, 0.2, 1900, 0.55 * g, "bandpass", crushIn, 0.8); tone(t, 210, 0.09, 0.3 * g, "triangle", crushIn, 0.6); };
  const hat = (t, g = 1, open = false) => noise(t, open ? 0.22 : 0.035, 8500, 0.16 * g, "highpass", crushIn);
  const clank = (t) => { tone(t, 1240, 0.12, 0.07, "square", crushIn, 0.9); tone(t, 1870, 0.1, 0.05, "square", crushIn, 0.85); };
  // distorted guitar: detuned saws + sub square into a hard clipper and a speaker-cabinet filter; `mute` = palm mute
  let shaper = null;
  function guitar(t, freq, dur, mute, gain = 0.16) {
    if (!shaper) { shaper = ctx.createWaveShaper(); const c = new Float32Array(2048); for (let i = 0; i < 2048; i++) { const x = (i / 1023.5 - 1) * 14; c[i] = Math.tanh(x); } shaper.curve = c; shaper.oversample = "2x";
      const cab = ctx.createBiquadFilter(); cab.type = "lowpass"; cab.frequency.value = 3200; cab.Q.value = 0.9;
      const lo = ctx.createBiquadFilter(); lo.type = "highpass"; lo.frequency.value = 90;
      const g = ctx.createGain(); g.gain.value = 0.33; shaper.connect(cab); cab.connect(lo); lo.connect(g); g.connect(crushIn); }
    const pre = ctx.createGain(), f = ctx.createBiquadFilter(); f.type = "lowpass"; f.frequency.setValueAtTime(mute ? 700 : 2600, t);
    pre.gain.setValueAtTime(0.0001, t); pre.gain.exponentialRampToValueAtTime(gain, t + 0.004); pre.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    for (const [m, ty] of [[1, "sawtooth"], [1.006, "sawtooth"], [0.5, "square"], [1.4983, "sawtooth"]]) {   // root, detune, sub, fifth
      if (m === 1.4983 && mute) continue;
      const o = ctx.createOscillator(); o.type = ty; o.frequency.value = freq * m; o.connect(f); o.start(t); o.stop(t + dur + 0.05);
    }
    f.connect(pre); pre.connect(shaper);
  }
  function bass(t, freq, dur, gain = 0.22) {
    const o = ctx.createOscillator(), f = ctx.createBiquadFilter(), g = ctx.createGain(); o.type = "sawtooth"; o.frequency.value = freq;
    f.type = "lowpass"; f.Q.value = 9; f.frequency.setValueAtTime(1400, t); f.frequency.exponentialRampToValueAtTime(140, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + 0.005); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(f); f.connect(g); g.connect(crushIn); o.start(t); o.stop(t + dur + 0.05);
  }
  function pad(t, freqs, dur, gain = 0.035) {
    const f = ctx.createBiquadFilter(), g = ctx.createGain(); f.type = "lowpass"; f.frequency.setValueAtTime(500, t); f.frequency.linearRampToValueAtTime(1100, t + dur / 2); f.frequency.linearRampToValueAtTime(500, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(gain, t + dur * 0.3); g.gain.linearRampToValueAtTime(0.0001, t + dur);
    for (const fr of freqs) for (const d of [0.996, 1.004]) { const o = ctx.createOscillator(); o.type = "sawtooth"; o.frequency.value = fr * d; o.connect(f); o.start(t); o.stop(t + dur + 0.05); }
    f.connect(g); g.connect(music);
  }

  const SFX = {
    explosion: (t) => { noise(t, 1.2, 1800, 0.9); tone(t, 90, 0.6, 0.6, "sine", master, 0.3); },
    cannon: (t) => { tone(t, 140, 0.25, 0.7, "square", master, 0.25); noise(t, 0.3, 3000, 0.4, "bandpass"); },
    alarm: (t) => { for (let i = 0; i < 3; i++) { tone(t + i * 0.5, 740, 0.24, 0.2, "square"); tone(t + i * 0.5 + 0.25, 560, 0.24, 0.2, "square"); } },
    fanfare: (t) => { [330, 392, 494, 659].forEach((f, i) => tone(t + i * 0.1, f, i === 3 ? 0.5 : 0.12, 0.18, "square")); },
    ready: (t) => { tone(t, 880, 0.06, 0.12, "square"); tone(t + 0.07, 1320, 0.08, 0.12, "square"); },
    radio: (t) => { noise(t, 0.12, 3500, 0.12, "bandpass", master, 2); tone(t, 1800, 0.03, 0.05, "square"); },
    blip: (t) => { tone(t, 1560, 0.05, 0.08, "square"); tone(t + 0.06, 1170, 0.06, 0.08, "square"); },
    horn: (t) => { const f = ctx.createBiquadFilter(); f.type = "lowpass"; f.frequency.value = 700; f.connect(master);
      for (const [fr, g] of [[98, 0.2], [147, 0.12], [196, 0.05]]) { const o = ctx.createOscillator(), a = ctx.createGain(); o.type = "sawtooth";
        o.frequency.setValueAtTime(fr * 0.96, t); o.frequency.linearRampToValueAtTime(fr, t + 0.3);
        a.gain.setValueAtTime(0.0001, t); a.gain.exponentialRampToValueAtTime(g, t + 0.2); a.gain.setValueAtTime(g, t + 1.1); a.gain.exponentialRampToValueAtTime(0.0001, t + 1.6);
        o.connect(a); a.connect(f); o.start(t); o.stop(t + 1.7); } },
  };

  // --- the score --------------------------------------------------------------------------------------------------
  // Three moods chosen by intensity, each with an A and B section that alternate every 8 bars:
  //   brooding  (~98 bpm)  cold pad, pulsing bass, sparse mechanical percussion
  //   groove    (~112 bpm) syncopated breakbeat, funky bass, muted guitar stabs
  //   assault   (~128 bpm) four-on-the-floor + 16th hats, chugging palm-muted riff with open accents
  const E = 41.2, st = (n) => 2 ** (n / 12);
  const PROG = [[0, 7, 12, 15], [-4, 3, 8, 12], [-2, 5, 10, 14], [-5, 2, 7, 10]];       // i - VI - VII - v (E minor)
  // riffs: [step, semitone above E2, length in steps, muted]
  const RIFF = {
    A: [[0, 0, 1, 1], [1, 0, 1, 1], [2, 0, 1, 1], [3, 3, 2, 0], [6, 0, 1, 1], [7, 0, 1, 1], [8, 5, 2, 0], [10, 0, 1, 1], [11, 0, 1, 1], [12, 6, 1, 0], [13, 5, 1, 0], [14, 3, 2, 0]],
    B: [[0, 0, 1, 1], [1, 0, 1, 1], [2, 12, 1, 0], [3, 0, 1, 1], [4, 0, 1, 1], [5, 10, 1, 0], [6, 0, 1, 1], [7, 0, 1, 1], [8, -2, 3, 0], [11, 0, 1, 1], [12, 0, 1, 1], [13, 1, 3, 0]],
  };
  const STAB = [[0, 0], [3, 0], [6, 3], [10, -2], [11, 0]];
  const BREAK = { kick: [0, 7, 10], snare: [4, 12], ghost: [9, 15] };
  let step = 0, next = 0, mood = "brooding", chatterBar = 0;
  function moodFor(i) { return i > 0.6 ? "assault" : i > 0.2 ? "groove" : "brooding"; }
  function playStep(t, s16, bar, len) {
    const sec = (bar >> 3) & 1 ? "B" : "A", chord = PROG[bar % 4], root = E * st(chord[0]);
    if (mood === "brooding") {
      if (s16 === 0 && bar % 2 === 0) pad(t, chord.slice(1).map((n) => E * 4 * st(n)), len * 32, 0.03);
      if (s16 % 4 === 0) bass(t, root, len * 2.5, 0.12);
      if (s16 === 10 || (sec === "B" && s16 === 14)) clank(t);
      if (s16 % 8 === 4) hat(t, 0.5, true);
      if (sec === "B" && s16 === 0) kick(t, 0.6);
    } else if (mood === "groove") {
      if (BREAK.kick.includes(s16) || (sec === "B" && s16 === 2)) kick(t, 0.85);
      if (BREAK.snare.includes(s16)) snare(t); if (BREAK.ghost.includes(s16)) snare(t, 0.25);
      if (s16 % 2 === 0) hat(t, s16 % 4 === 2 ? 0.9 : 0.5); if (s16 === 14) hat(t, 0.6, true);
      if ([0, 3, 6, 8, 11, 14].includes(s16)) bass(t, root * (s16 === 11 ? 2 : 1), len * 1.6, 0.2);
      const stab = STAB.find((x) => x[0] === s16); if (stab && sec === "B") guitar(t, E * 2 * st(chord[0] + stab[1]), len * 0.9, true, 0.12);
      if (s16 === 0 && bar % 4 === 0) pad(t, chord.slice(1).map((n) => E * 4 * st(n)), len * 64, 0.02);
    } else {
      if (s16 % 4 === 0) kick(t); if (s16 === 4 || s16 === 12) snare(t); if (sec === "B" && s16 === 15) snare(t, 0.5);
      hat(t, s16 % 2 ? 0.45 : 0.8, s16 % 4 === 2);
      const r = RIFF[sec].find((x) => x[0] === s16);
      if (r) guitar(t, E * 2 * st(r[1] + (bar % 4 === 3 ? 5 : 0)), len * r[2] * (r[3] ? 0.8 : 0.95), !!r[3], 0.17);
      if (s16 % 2 === 0) bass(t, E * st(bar % 4 === 3 ? 5 : 0), len * 1.2, 0.18);
      if (bar % 8 === 7 && s16 >= 12) snare(t, 0.7);                        // fill into the next phrase
    }
    // radio fragments cut into the mix: on busy bars, now and then, sometimes stuttered
    if (s16 === 8 && mood !== "brooding" && voices && bar !== chatterBar && bar % 4 === 2 && Math.random() < 0.55) {
      chatterBar = bar; const f = pick(voices.chatter);
      const band = ctx.createBiquadFilter(); band.type = "bandpass"; band.frequency.value = 1500; band.Q.value = 0.9; band.connect(crushIn);
      if (Math.random() < 0.4) { clip(f, band, { gain: 0.8, dur: len * 2, at: t }); clip(f, band, { gain: 0.8, dur: len * 2, at: t + len * 2 }); clip(f, band, { gain: 0.8, at: t + len * 4 }); }
      else clip(f, band, { gain: 0.8, at: t });
    }
  }
  function schedule() {
    if (!on) return;
    while (next < ctx.currentTime + 0.15) {
      const s16 = step % 16, bar = step >> 4;
      if (s16 === 0 && bar % 4 === 0) mood = moodFor(intensity);            // change mood only at phrase starts
      const bpm = { brooding: 98, groove: 112, assault: 128 }[mood], len = 60 / bpm / 4;
      playStep(Math.max(next, ctx.currentTime + 0.01), s16, bar, len);
      next += len * (s16 % 2 && mood === "groove" ? 0.9 : s16 % 2 === 0 && mood === "groove" ? 1.1 : 1);   // a little swing
      step++;
    }
    timer = setTimeout(schedule, 25);
  }

  // the casters' running commentary: Kokoro voices from the dashboard (/api/tv/voice), the browser's speech when
  // there is no voice. Rook cuts in; Vera waits for whoever is talking.
  let voiceOffUntil = 0, talking = null, talkEnd = 0;
  // as the voice should read it (same rules as tv.speakable on the server): 1.2M -> "1.2 million" (not metres),
  // 800K -> "800 thousand", PR/CI/CPU spelled, shouted names (SHIPOPS) lowered so they are read as words
  const spoken = (t) => t.replace(/\bPRs\b/g, "P.R.s").replace(/\bPR\b/g, "P.R.").replace(/\bCI\b/g, "C.I.").replace(/\bCPU\b/g, "C.P.U.")
    .replace(/\bVM\b/g, "V.M.").replace(/(\d)M\b/g, "$1 million").replace(/(\d)K\b/g, "$1 thousand")
    .replace(/\b[A-Z][A-Z0-9-]{2,}\b/g, (w) => w.toLowerCase());
  function browserSpeak(text, who) {
    if (!("speechSynthesis" in window)) return;
    if (who === "ROOK") speechSynthesis.cancel();
    const vera = who === "VERA";
    const u = new SpeechSynthesisUtterance(spoken(text)); u.rate = vera ? 0.98 : 1.08; u.pitch = vera ? 1.15 : 0.75; u.volume = 0.8;
    const vs = speechSynthesis.getVoices().filter((x) => x.lang.startsWith("en"));
    const v = (vera ? vs.find((x) => /female|samantha|karen|moira|serena|libby|sonia/i.test(x.name)) : vs.find((x) => /male|daniel|george|arthur|ryan/i.test(x.name)))
      || vs[vera ? Math.min(1, vs.length - 1) : 0];
    if (v) u.voice = v; speechSynthesis.speak(u);
  }
  async function voiceClip(text, who) {
    if (Date.now() < voiceOffUntil) return null;
    const r = await fetch(`/api/tv/voice?who=${who}&text=${encodeURIComponent(text)}`);
    if (r.status !== 200) { voiceOffUntil = Date.now() + (r.headers.get("X-Shipops-Voice") === "off" ? 600000 : 20000); return null; }
    return ctx.decodeAudioData(await r.arrayBuffer());
  }
  function speak(text, who = "ROOK") {
    if (!on) return;
    voiceClip(text, who).then((b) => {
      if (!b) return browserSpeak(text, who);
      if (!on) return;
      if (who === "ROOK" && talking) { try { talking.stop(); } catch { /* ended */ } talking = null; talkEnd = 0; }
      const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = b; g.gain.value = 0.95; s.connect(g); g.connect(voiceBus);
      const at = Math.max(ctx.currentTime + 0.02, talkEnd); s.start(at); talking = s; talkEnd = at + b.duration + 0.15;
      s.onended = () => { if (talking === s) talking = null; };
      duck(talkEnd - ctx.currentTime);
    }).catch(() => browserSpeak(text, who));
  }
  return {
    get on() { return on; },
    toggle() {
      ensure(); on = !on;
      if (on) { ctx.resume(); step = 0; next = ctx.currentTime + 0.1; mood = moodFor(intensity); loadVoices().then(() => announce("login")); schedule(); }
      else { clearTimeout(timer); window.speechSynthesis?.cancel(); try { talking?.stop(); } catch { /* ended */ } talking = null; talkEnd = 0; }
      return on;
    },
    play(name) { if (on && SFX[name]) SFX[name](ctx.currentTime + 0.02); },
    announce, ack, speak,
    get mood() { return mood; },
    tap() { ensure(); const d = ctx.createMediaStreamDestination(); outComp.connect(d); return d.stream; },   // recording a sample (checks)
    force(v) { intensity = v; step = Math.ceil(step / 64) * 64; },                                          // checks: jump to a mood
    setIntensity(v) { intensity += (Math.max(0, Math.min(1, v)) - intensity) * 0.5; },
  };
}
