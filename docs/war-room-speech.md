# War Room speech

The live dashboard uses the configured speech gateway. It keeps the key server side.
The web player and the TV mixer both use `/api/tv/voice`. No browser connects to
the model directly. Rook reports measured events and Vera explains the impact.
The machine speaks a separate set of reviewed lines. Its delivery stays calm.
Only the machine gets the exaggerated assistant mannerisms: it delves, leverages
and calls things load-bearing, in an even assistant voice with no effects.
Each situation has three lines that take turns (`critical`, `criticalb`, `criticalc`).
The `prowl` lines play when you select a base with a machine in it, or track that machine.

The voice model is set in ShipOps TV settings. The default voices are
`am_michael` for Rook, `bf_emma` for Vera and `af_alloy` for the machine.
Choose a compatible voice ID in each field when changing models.
The gateway must return complete 16-bit PCM WAV audio, mono or stereo at
8–96 kHz, up to 60 seconds and 4 MiB per line. The default is 24 kHz mono.

The TV button reads `tv.enabled` and `tv.stream_url` on every status request,
even during a speech refresh on the other listener.

The dashboard checks voice settings and credentials on the first request
after each 15-second interval. No restart is needed. Both listeners share
a 40-request-per-minute limit. Editing the machine voice preserves cached
human lines. Changing the gateway, model or key clears all cached lines.

An unavailable gateway or invalid clip returns HTTP 204. The browser can
retry after 20 seconds. The status endpoint shows a generic error and
labels a custom model as `custom`. Credentials, addresses and gateway
errors stay off the screen.

When the TV renderer has no sound card, it sends speech through its own
PCM mixer. The mixer never cuts a line either: it plays what it was given,
one after another, and tells the page when each line will end. `HOLD` drops
a voice that is still being prepared. Only `STOP` silences one on air, and
the page sends that only when the viewer leaves it.

## One voice at a time

Every voice with words asks `airtime.js` for the air: Rook, Vera, the machines,
the base computer, unit replies, the score's radio fragments, the recap, the
league table and the field tour. Crew cues are sounds without words and need
no turn.

- A line that has been heard is always finished. Two voices never overlap.
  There is a pause of about 0.4 seconds between them.
- Rank decides who speaks next: alerts (outages, supply stops, attacks, failed
  checks), other reports, Vera's follow-up and her reports between events, the base
  computer and units, a machine at a base, the recap and league table, mutters.
- An alert waits for the voice on air and for earlier alerts, nothing else. In
  the simulated busy hours that was at most 6.8 seconds for the first, and 11
  behind other alerts. No line waits longer than 12 seconds.
- A waiting line is dropped when its reading is no longer current, when it has
  waited too long, or when newer ones fill its rank (three alerts, two reports,
  two crew calls, one of the others). The event feed on screen still shows it.
- Unit replies, a machine's remark on a click and radio fragments speak at once
  or not at all. A mutter never waits in line.
- A voice still being prepared has not been heard. It gives way to a more
  urgent line.
- The caption bar changes when the voice gets its turn. It stays until the last
  word, also when its reading has gone in the meantime. A voice without a
  caption clears the bar first.
- When the feed goes stale, the line on air is finished and nothing else starts.
- Only the viewer stops a voice: sound off, a drill or tour that ends or moves
  to another stop, or leaving the page.

A withdrawn reading can therefore stay on air for the rest of one sentence.
When live news ends the recap, its `PREVIOUSLY` tag stays with the voice until
that sentence is over.

Without sound there is no voice to protect, so a new report replaces the caption.

Run `node tools/check_airtime.mjs` for two busy hours in every sound path.

## Muttering

On a quiet board the enemy now and then talks to itself on its own ground, and
the humans' radio picks it up. The bar shows `MACHINE` with `INTERCEPTED`, in
italics on a dashed line. About half the time a free camera looks at the
machines' territory meanwhile. Anything measured keeps the camera.

- There are 28 mutters in seven moods, six of them in two parts. The texts are
  the `mutter…` lines in `voices.json`; the moods are in `mutter.js`.
- One plays every 2 to 5 minutes, and every 3 to 7.5 minutes at night. None
  plays in the first minute after the page opens.
- All 28 are used before one returns, and no mood comes twice in a row.
- It is silent while someone talks, waits or is about to answer, during heavy load
  or a raid at a base, the recap, the league table, a tour or a vault delivery,
  with a stale or missing feed and with sound off. A scout that only watches
  does not stop it. After a story it waits 20 seconds.
- A mutter that has started is finished. Its second part is dropped when anyone
  else wants the air.
- The lines are character only. They hold no numbers, names or events, because
  nothing measured them.

Run `node tools/check_mutter.mjs` for the script, the rhythm and the silences.

## Offline speech

The offline pack contains original lines in `shipops/web/static/audio/voices.json`.
These lines are also the complete allowlist for live machine speech.
The generator uses the [Kokoro voices](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)
and [Kokoro ONNX model files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0).
The model and voice weights stay outside the repo. Place `kokoro-v1.0.onnx` and
`voices-v1.0.bin` in a local model directory and run in a separate Python environment.

```sh
python -m pip install kokoro-onnx==0.6.1 soundfile==0.14.0
python tools/render_radio.py --models "$MODEL_DIR" --sample /path/to/listening-test.ogg
python tools/render_radio.py --models "$MODEL_DIR" --only mutter   # one group of lines
```

The generated clips are mono Ogg Vorbis at 24 kHz. They contain no lab records.

## Listening check

In the offline map, **Radio check** plays Rook, Vera and an intercepted reply in
sequence. **Hear intercept** plays the machine on its own. The four crew drills
use their own dialogue when sound is on. Ending a drill cancels the response.
These actions never enter the live desk or the event journal.

The machines are the enemy. Apart from its muttering, one speaks only after it has come
through the gate and taken its position at a base, never on the approach and never when
no machine is there.
Its line fits the reason it came (overload, a failed check or a lost login) or a
token stop or owner decision measured at that base. The field report takes priority.
A scout for a lost login is called out first: "Contact at the gate, Core Base. Guards, open fire." This is ordinary field
desk text for the gateway or browser voice. There is no recording of it. The machine answers with its existing lines.
Only one such line may air in a minute. A machine that leaves or falls, or a stale feed,
cancels a line that has not started. The machine never gets the model prompt or project text.
A matching recording can cover a missing gateway voice in Web Audio. A dynamic
report with a project name needs the gateway or a local browser voice.

## Live reports

One event leads each poll. Outages, supply stops and active threats take priority
over routine activity. Independent scene reactions and inspection records still
update. Replayed event IDs do not trigger a second call. Unchanged background
observations have a three-minute cooldown.

Quota calls can name the most constrained current window and the remaining
percentage. A rate limit has its own announcement. The field desk never derives
a reset time or a forecast from the token rate. Only the existing TV projection
is used. Run `node tools/check_fielddesk.mjs` for selection and freshness checks.

### Downloadable field tour

Choose **Field tour** in the portable preview for ten narrated stops. Use the
arrows to skip or revisit a stop. Escape or manual camera control ends the tour.
These recorded descriptions run only in the preview. They never enter the live
journal or require a connection at playback.

To regenerate the tour with Kokoro, set `OPENAI_BASE_URL` and `OPENAI_API_KEY`
in the rendering environment and run `python tools/render_radio.py --gateway --tour-only`
with numpy and soundfile installed. Only the checked-in tour script goes to
the speech service. Keep credentials outside the build and the preview.
Run `node tools/check_tour.mjs` to check navigation and interruption.
