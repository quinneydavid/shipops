# GPU jobs

One queue on the lab GPU for every project. A project declares targets in `project.yaml`, and its VM runs them:

```sh
shipops gpu-job film-web --rev "$(git rev-parse HEAD)" --preview
shipops gpu-job status RUN --wait
shipops gpu-job log RUN
shipops gpu-job cancel RUN
shipops gpu-job fetch RUN ./out
```

A run uses the project's own repository at a full commit SHA on the default branch. A local edit is invisible to it.
One GPU step runs at a time, whatever its kind, so a queued job is normal. After a disconnect the run continues; follow
it again with `status RUN --wait`. Logs and jobs are kept for 24 hours.

`shipops render` is the blender kind with its own arguments (see [render.md](../../docs/render.md)). It uses the same queue, and
`status`, `log`, `cancel` and `fetch` work on its runs too.

## Targets

```yaml
gpu_jobs:
  - name: film
    kind: capture
    build: npm ci && npm run build
    serve: dist
    page: index.html?film=1
    fps: 60
    size: [1920, 1080]
    duration_s: 90
    audio: media/track.wav
  - name: film-web
    kind: encode
    from: film
    loudness: -14
    contact_sheet: [5, 4]
```

`film-web` runs capture and then encode, because of `from`. Each target's files land in a folder with its name, next to a
`manifest.json` with the commit, sizes and checksums. `fetch` checks them.

For every kind:

| Setting | Meaning |
|---|---|
| `name`, `kind` | required |
| `from` | another target whose steps run first; its files are this target's input |
| `outputs` | patterns that must exist at the end, such as `["*.mp4"]`, or the run fails |
| `max_minutes` | working time per GPU step, 1-360, default 60. Waiting for the GPU does not count |

`--set key=value` changes a setting of the named target for one run. Settings that decide what code, model or image runs
(`build`, `audio`, `command`, `image`, `model`, ...) can only change in a commit.

### capture

Records the project's web page frame by frame, so a scene too heavy for real time still gives a smooth, exactly synced
video. The page provides:

```js
window.__capture = {
  ready: Promise,              // everything is loaded
  frames: 5400, fps: 60,       // must match duration_s and fps in project.yaml
  seek: async (frame) => {},   // draw exactly this frame, then resolve
};
```

`seek` works out the state from the frame number, never from the clock, and it also positions CSS animations
(`document.getAnimations().forEach(a => { a.pause(); a.currentTime = frame / fps * 1000 })`). The page draws everything
that should appear, such as titles. The video shows what is on the screen.

`build` runs in bash in a copy of the repository, without `.git` or LFS files. It may use the public internet, but no lab
service. The page itself is recorded without any network. `audio` is a file in the repository or in `serve`; anything
else is run as a command that writes a sound file to `$CAPTURE_AUDIO`. `--preview` records the whole film at half the
size and about 10 frames per second.

### encode

ffmpeg on the GPU, on the files of `from` or on `inputs` (patterns, joined in this order).

| Setting | Meaning |
|---|---|
| `codec`, `quality` | `h264` (default) or `hevc`; 1-51, lower is better, default 19 |
| `size`, `fps` | default: those of the first input |
| `seconds_each` | how long each picture shows, default 2 |
| `audio` | a sound file from the repository that replaces the sound |
| `loudness` | target in LUFS, such as `-14`, measured first and then set |
| `thumbnails` | times in seconds, one JPEG each |
| `contact_sheet` | `[columns, rows]` |
| `video: false` | only thumbnails or a contact sheet |

### generate

Pictures or short videos from a diffusers model in the lab model store.

```yaml
needs:
  models:
    - {name: stabilityai/sd-turbo, kind: other, revision: <commit SHA>, licence: <as on its model card>}
gpu_jobs:
  - {name: pack, kind: generate, model: stabilityai/sd-turbo, prompts_file: art/prompts.txt, count: 4, steps: 1,
     guidance: 0, size: [512, 512], seed: 7}
```

The model must be in `needs.models` with `revision` and `licence`. The run stops if the store does not have that revision
or the model card names another licence. `prompts` is a list; `prompts_file` has one prompt per line. `--preview` makes one
picture.

### container

The project's own image from `release.images`, for GPU work that fits no other kind.

```yaml
  - {name: sim, kind: container, image: shop-gpu, command: simulate --out /out, env: {STEPS: 100}, outputs: ["result.bin"]}
```

It runs the build of the release for this commit, else the newest one, or the one in `version`. The image runs as user
1000 with a read-only root filesystem and no network. It reads `$GPU_JOB_SOURCE` and `/in` and writes to `/out`,
`/scratch` and `/tmp`. `GPU_JOB_PREVIEW` is 1 for a preview. `--set` can change the values in `env`.

### blender

`asset`, `samples`, `turntable`, `frames`, `no_stills`, as in [render.md](../../docs/render.md). `--preview` adds the pictures to the
model.

## Deployment settings

Settings > GPU jobs takes the pinned `gpu_jobs.media_image` (every kind needs it) and `gpu_jobs.generate_image`. The blender
kind uses `render.image`, and all kinds use `render.label_prefix`. The render namespace needs its GPU quota, storage,
network rules, the model share and the admission policy.
