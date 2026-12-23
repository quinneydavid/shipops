# ShipOps

One VM per coding project, from idea to deployed app.

You describe an idea. ShipOps creates a fresh VM for it, installs the coding agent (Claude Code or OpenCode),
gives the agent your lab's context and skills, and hands you a link to the agent session on your phone. The VM
stays with the project for its whole life, so later changes go back to the same place.

Status: in active use on one lab. Live VM creation is off until `hypervisor.allow_create: true` is set; every
command that changes infrastructure also has a dry run.

## Screenshots

Every picture shows made-up sample data. For the dashboard, run `shipops dashboard --demo`.

**Home**: what needs you, which agents are working, and the release pipeline.

![The ShipOps home page, with the items that need the owner and the projects that are working now](docs/screenshots/dashboard.png)

**Builds**: each release from tag to live, with the step it waits on.

![The Builds page, with releases under way and recent results](docs/screenshots/builds.png)

### The War Room

The same projects as a strategy game: each one is a base on a live 3D map. Nothing on it is decoration that pretends to be news: a fight, a
fire or a convoy starts only when a real reading says so. It runs in the browser, as a TV channel and as a laptop
screensaver.

![The War Room from above: four walled bases with projects in them, a river, a harbour and the machines' ground in the west](docs/screenshots/war-room.jpg)

| | |
| --- | --- |
| ![Machines attack a wire fence guarded by riflemen, under a sign with three counts](docs/screenshots/tour/fence.jpg) | ![Two trench lines face each other, with two merge conflicts named between them](docs/screenshots/tour/front.jpg) |
| **The outer fence**: blocked traffic, refused logins and serious alerts from [Wazuh or VictoriaLogs](docs/war-room-defence.md#the-outer-fence) | **The front line** moves with the share of commits that passed their checks. Merge conflicts are fought over by name. |
| ![Two bases at night with their floodlights shot out, under signs that say Storage down](docs/screenshots/tour/outage.jpg) | ![A gantry crane at a harbour quay beside stacked containers](docs/screenshots/tour/harbour.jpg) |
| **An outage**: storage is down, so the bases that live on it go dark | **The harbour**: a new image arrives by ship, and a published project leaves by ship |

More: [feed and token pressure](docs/war-room-feed.md), [defence](docs/war-room-defence.md),
[close-up camera](docs/war-room-closeups.md), [voices](docs/war-room-speech.md).

## Requirements

- A hypervisor with an API ShipOps supports. Nutanix AHV through Prism Central v4 is supported today.
- A GitHub organization or account and a GitHub App for ShipOps. The dashboard sets up the App.
- For deployed apps: a Kubernetes cluster managed by Flux from a GitOps repository, a container registry, and
  optionally Shipwright for in-cluster image builds.
- Optional: an OpenAI-compatible gateway (for example LiteLLM) for project AI keys, Vault for secrets, and a reverse
  proxy with single sign-on in front of the dashboard.

## What works today

- `shipops new <name> --idea "..."`: plans the VM (size, cluster, cloud-init) and shows the exact API request.
  With `--yes` and `hypervisor.allow_create: true` it creates the VM, powers it on and waits for its address.
- Per-project SSH key and an `ssh <name>` entry; every interactive SSH login lands in the project's tmux session.
- `shipops login <name>`: starts the agent's login on the VM and prints the sign-in link to relay to your phone
  (a short `<dashboard>/l/<code>` link when `dashboard.public_url` is set, valid 30 minutes; the dashboard also shows
  a Log in button); `shipops login <name> --code ...` finishes it.
- `shipops health`: checks the agent login on every VM (logged in, subscription not API billing, days left).
- `shipops session <name>`: starts Remote Control named after the project.
- `shipops stop|start <name>`, `shipops capacity`, `shipops list|status`.
- Idle VMs shrink at night and power off after three idle days (`autoscale.cold_days`). VMs that serve something stay on.
- The launcher runs CI jobs in fresh macOS, Windows and Linux machines that are deleted after the job.
- Releases follow the owner's word in the session, from the version tag through the image and the deploy PR to live.

## Settings

Everything specific to your environment is in `shipops.yaml`. Start from `shipops.example.yaml`. Secrets are
references (`env:`, `file:`, `vault:`), never values. Keep your real settings in a private repository.

## Pipeline view

The dashboard shows each project's latest change as a pipeline: commit, pull request, checks, image built, deployed
and live. Every step has a state (waiting, running, passed, failed or skipped), times and a link. The project page
shows the steps; Home and Projects show a short badge; failing checks appear under Needs you; the War Room animates
new check results, images and deploys. Each source is optional and only read:

- GitHub: pull requests, check runs and commit statuses through the GitHub App (`git.app_id`, `git.app_private_key`,
  `git.org`).
- Container registry: whether a tag for the commit exists (`pipeline.registry_url`, `pipeline.registry_credential`
  as a reference). Any OCI v2 registry, Harbor included.
- GitOps: the Flux Kustomization or HelmRelease Ready condition and applied revision, through a read-only
  kubeconfig (`pipeline.kubeconfig`) and `kubectl get`.
- Live: an HTTP GET of `pipeline.projects.<name>.live_url`.

A source that is not configured or not reachable shows as a skipped step with the reason. Results are collected in
the background, at most once a minute per project. See the `pipeline:` section of `shipops.example.yaml`; the API is
`/api/pipeline/<name>` (a summary is also in `/api/projects`).

## Repositories

Each project belongs to an owner and is public or private: `shipops new <name> --owner work --public`. Under
`git.owners` every owner lists its accounts and organizations for private and for public repos, as many as you like
(the first of each is the default; `--account` picks another). For example, personal code private in an organization
and public under your own account, and work code the other way round. An organization's repos are created by
ShipOps' own GitHub App (set up once from the dashboard at `/setup/github-app`), a personal account's with that
account's `gh` login, because GitHub Apps cannot create repos in personal accounts. Every new repo starts from the
project template and gets main protected where the account's plan allows it. Agents only ever get a one-hour token for
their own project's repo.

Setup, once, all from the dashboard (Settings > GitHub): Create the ShipOps App (one click on GitHub), then Install it
on each account and organization. Installing on a personal account also authorizes the App, which gives ShipOps a
self-renewing user token for creating repos there. ShipOps stores keys and tokens itself and switches over when the
App is installed on `git.org`. (`shipops github app|check|token` do the same from a terminal.) Credentials go to `secrets.store` (Vault or a private folder);
what ShipOps learns (references, ids, expiry dates) goes to `shipops.d/github.yaml` next to your settings file, which
ShipOps never rewrites.

Without the App's authorization, a personal account can use a fine-grained token instead (Administration read and
write, nothing else), used only to create the empty repo. The Settings page lists every owner and account, whether the App is installed,
how repos are created there and when tokens expire; doctor warns 30 days before a token expires.

Project VMs never hold a GitHub credential: their git credential helper asks the ShipOps gate for a one-hour token
for that project's repo only, each time it needs one.

## Publishing

`shipops publish <name>` makes a project public as a new repo in its owner's public account. The private repo is not
flipped or transferred: a snapshot of main (files, no history) is scanned with gitleaks (your rules via
`publish.gitleaks_config`), trufflehog and an internal-names check (private IP ranges, `*.lan`, `publish.forbidden`),
and any finding stops it. Without `--yes` it only reports. From a project VM, `shipops publish` goes through the gate
and needs the owner to have said `publish <name>` in that session.

## What a project agent can do from its VM

Everything goes through the gate, scoped to the calling project; no credentials live on the VM.

- `shipops gitops-clone` / `shipops gitops-pr <topic>`: change the app's own deploy config. The agent commits in a
  read-only clone of the GitOps repo; the gate checks the patch (only the project's folders, new folders under
  `gitops.project_paths`, only its own line in shared index files, no binary or mode changes, no plain Secrets,
  gitleaks on the added lines), pushes `shipops/<project>/<topic>` and opens or updates the PR with ShipOps' App. The
  owner merges it with "merge N" like any other; the merge guard only merges GitOps PRs ShipOps checked at that head.
- `shipops observe [flux|workloads|pods|events]`, `shipops observe logs <workload|pod>`: Flux status and errors,
  workloads, pods and restarts, recent warnings and capped, redacted logs, for the project's own namespaces (and in a
  shared namespace only its own workloads). A read-only ServiceAccount per cluster (`observe.clusters`) that never
  reads Secrets; its token is minted for one hour by Vault, or read from a mounted file.
- `shipops facts`: the project's lab facts (namespaces, in-cluster service names, routes, registry, live URL, shared
  services from `facts.services`), also kept current on the VM as `~/.config/shipops/facts.md`.
- `shipops overview`: open PRs for the project in every repo (its own, GitOps, infra) with CI state, the last release
  and the version running now, pending needs, requests and what waits on the owner. Same view on the project page.
- `shipops request <kind> "<what>" --why ... --change ...`: host-side work for the operator (a model download, a
  one-off lab change). It shows under Needs you; the operator (or a chat bot through the operator door) runs
  `shipops requests`, `request-take`, `request-note <id> "<progress>"`, `request-done <id> --note`, `request-reject`;
  the VM is told on its next prompt. A taken request with no update for 2 hours (`requests.taken_hours`) goes back
  to open, so the waiting alert fires again.
- `shipops build <target> --ref <ref> [--check|--upload]`: a build on a shared builder (a Mac, a Windows machine) set
  up once in Settings > Builders; the project names its targets in project.yaml `builds:`. Each builder runs one job at
  a time; the result goes to the project's inbox and wakes the agent. `shipops builds` shows the queue. Plan and the
  builder script contract: docs/plans/builders.md.
- `needs:` also takes `gpu`, `models`, `connections` (additive Cilium policies in a GitOps PR; LAN flows as firewall
  requests), `integrations` and `requests` (free text, a Needs you item for the owner).
- The project page offers an ssh config block for the owner's laptop (VM user, DNS name, the VM's host key).
- Lab repos are read-only for project tokens; the project repo stays read/write.

`shipops scope <project>` shows what a project owns in the GitOps repo. `shipops sync-context [names]` pushes the VM
client, hooks, credential helper, agent guide, Claude Code settings and facts to running project VMs (the hourly job
refreshes facts when they change).

## Importing existing apps

`shipops import` lists apps that already exist: the GitHub repositories of `import.github_owners`, matched to the
workloads in a local checkout of your GitOps repository (`import.gitops_path`). A repository matches a workload when
an image is named after it (`shop`, or `shop-api` and `shop-web`) or is listed under `import.aliases`. Each row shows
whether the app runs, on which cluster, whether its code is public, and its URL. Discovery only reads.

`shipops import --apply <name> ...` registers the named apps. A running app arrives as Deployed (Public when its code
is public) with its pipeline facts filled in: repository, image, the Flux object to watch (with the cluster as the
kube context) and the live URL. A repository with nothing running arrives as parked. No VM is created; the first
`shipops change <name>` creates one. Running it again refreshes imported apps and leaves other projects alone.

## ShipOps TV

The War Room as a live HLS channel (Plex Live TV via Dispatcharr, or the TV button in the dashboard), rendered on
demand on an NVIDIA GPU.

- `shipops tv serve`: always-on, tiny. `GET /tv/stream.m3u8` answers at once with a pre-rendered tuning loop,
  starts the renderer, switches to the live segments when they are ready (about 10-20 s), and stops the renderer
  after 5 minutes without playlist or segment requests. Also `/tv/seg/...`, `/tv/status`, `/healthz`.
- `shipops tv render` starts Chromium in broadcast mode at `#/war?broadcast=1`. The GPU renders the scene
  directly at the selected resolution. The stream uses H.264, AAC and two-second segments by default.
  Pictures leave the page by the DevTools screencast. `SHIPOPS_TV_CAPTURE=auto` uses tab capture instead: a helper
  tab on 127.0.0.1 hands raw pictures to ffmpeg, so a detailed scene costs no more than a plain one, and each
  drawing of the scene is shown once ([how](docs/war-room-draw-rate.md)). If that does
  not start within 20 seconds, or dies, the screencast takes over and the log says why.
  If the browser itself dies during tab capture, the renderer restarts behind the tuning loop and uses the
  screencast; a renderer started ten minutes later or more tries tab capture again.
- The renderer keeps under three quarters of its container's memory limit. Above that it starts the capture
  afresh. If that does not help it exits, and `serve` starts a new one while the tuning loop plays. The capture
  needs `/dev/shm` of at least 256 MiB to stay off `/tmp`; the example manifest mounts 1 GiB.
- `shipops tv check --profile native --seconds 60` checks the GPU, the 1920×1080 canvas, the encoder and
  HLS output. Run this on the TV worker with the updated dashboard. For a demo, leave the kiosk URL unset.
  A pass needs at least 28.5 new frames per second and at most 5% repeats. The check runs the channel's own
  path, sound included, and counts the different pictures in the finished video. It prints the capture method
  it used, why if it fell back, and the CPU and memory it took. It cannot measure the viewer's display or network.
- Choose `SHIPOPS_TV_PROFILE=native` on the TV service after a successful check under representative load.
  Native fixes the output at 1080p30, 8 Mbps and two-second segments. It uses the matching
  tuning loop baked into the updated image. The standard profile keeps individual stream settings and
  the lighter 720p defaults. `peak_triangles` and `peak_calls` help compare scenes on the same GPU.
- Add `&quality=full` to the kiosk URL (`#/war?broadcast=1&quality=full`) to stream the desktop picture: detailed
  models, contact shadows, glow and smooth edges. If the GPU cannot hold the frame rate for about 16 seconds, the
  page drops the contact shadows first, then the other effects, and logs it. Restarting the renderer tries again.
- For a delayed programme, use `shipops tv check --profile relay --seconds 60` and
  `SHIPOPS_TV_PROFILE=relay` on the service. This uses native video settings. After the first snapshot
  the director has four seconds to move to the next confirmed event. The scene, captions and sound
  start together. The station holds three additional two-second segments of muxed audio and video to
  ride out short stalls. `/tv/status` reports the available buffer in seconds. The picture shows
  the time the displayed feed was received. Polling, encoding and player buffering add their own delay.
  A prolonged GPU slowdown still needs a lighter workload. The interactive map remains immediate.
- `deploy/tv/Dockerfile`: the image (Chromium, ffmpeg 7.1.x, the NVIDIA Vulkan/EGL ICD files, non-root).
  Build from the repo root: `docker build -f deploy/tv/Dockerfile -t <registry>/shipops-tv:<tag> .`
- `deploy/tv/k8s/`: example manifests (namespace with Pod Security restricted, lowest priority class,
  Deployment with `runtimeClassName: nvidia`, the `nvidia.com/gpu` toleration and a `nvidia.com/gpu: 1` limit,
  Service). `deploy/tv/gpucheck.sh --kubeconfig <file> --image <ref> [--node <gpu node>]` runs the check as a
  throwaway pod in a temporary namespace.

Settings come from the environment (the container) or `tv.stream.*` in `shipops.yaml`:

| Setting | Environment | Default |
|---|---|---|
| kiosk URL (placeholder: `https://shipops.example.org/#/war?broadcast=1`) | `SHIPOPS_TV_KIOSK_URL` | none (required to render) |
| kiosk request headers, values are secret references | `SHIPOPS_TV_KIOSK_HEADERS` (`Name=env:VAR;...`) | none |
| encoder | `SHIPOPS_TV_ENCODER` | `h264_nvenc` (`libx264` without a GPU) |
| GL mode | `SHIPOPS_TV_GL` | `auto` (vulkan, then gl-egl) |
| how pictures leave the page | `SHIPOPS_TV_CAPTURE` | `screencast`; `auto` is `tab`, then `screencast` |
| idle timeout (s) | `SHIPOPS_TV_IDLE` | `300` |
| profile | `SHIPOPS_TV_PROFILE` | `standard` by default, `native` or `relay` for 1080p30 |
| standard size, rate, bitrate, segment | `SHIPOPS_TV_WIDTH/HEIGHT/FPS/BITRATE/SEGMENT` | 1280, 720, 30, `4M`, 2 |
| CORS origin (when the dashboard is on another origin) | `SHIPOPS_TV_CORS_ORIGIN` | none |

The dashboard's TV button appears on the War Room when `tv.stream_url` (or `SHIPOPS_TV_STREAM_URL`) is set, for
example `/tv/stream.m3u8` with your reverse proxy sending `/tv/stream.m3u8` and `/tv/seg/` to the TV service.
The renderer must be able to load the kiosk URL; allow its source at your proxy or the dashboard's
`SHIPOPS_ALLOW_CIDRS`.

### As a channel in Dispatcharr and Plex Live TV

Any project can ask for a TV channel in `project.yaml`:

    needs:
      integrations:
        - {service: iptv, channel: "ShipOps War Room", tvg_id: shipops.war-room,
           stream: "http://<tv service>:8750/tv/stream.m3u8", guide: "http://<dashboard service>:8740/tv/guide.xml"}

With Settings > Integrations set to `dispatcharr` (Dispatcharr address + the API key of an admin user for ShipOps),
ShipOps makes it itself after the merge: an XMLTV guide source, a custom stream, the channel group and the channel,
linked to the guide once Dispatcharr has imported it. Every step is find-or-create, so re-runs change nothing. With a
Plex address and token as well, ShipOps enables the channel on the Plex DVR whose tuner is that Dispatcharr and reloads
its guide; the channel map is read back, and if Plex turned any other channel off the previous map is restored. Without
a provider, the integration becomes a request for the operator.

## War Room screensaver

The War Room can run as the desktop screensaver on Hyprland, for example on Omarchy. Download the installer from
Settings > War Room Screensaver, then run it on the laptop:

    bash ~/Downloads/shipops-screensaver-install.sh     # install or update

The installer adds `shipops-screensaver` to `~/.local/bin`, writes `~/.config/shipops/screensaver.env` and replaces
the screensaver command in `~/.config/hypr/hypridle.conf`. A backup of that file is kept, and `--uninstall` restores
it. Lock and screen-off timeouts are not changed. Any key closes the screensaver. When the dashboard is unreachable
for 3 seconds, the system's own screensaver runs instead.

Without a sign-in: run the dashboard with `--saver-port <port>`, route a separate address without single sign-on to
that port, and set Dashboard > Screensaver Address. Each installer download then carries its own screensaver key.
That listener serves only the War Room, read-only. Keys are listed and revoked on the Settings page. Without this
setup, run `shipops-screensaver setup` once to sign in through the reverse proxy. Sources: `shipops/screensaver/`.

## Hypervisor

Nutanix AHV via the Prism Central v4 API (`hypervisor.vmm_version`, default `v4.0`). Other hypervisors can be
added behind the same small interface.

## Development

    python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
    .venv/bin/python -m pytest

## License

Apache-2.0
