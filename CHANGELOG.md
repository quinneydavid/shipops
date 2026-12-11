# Changelog

## 0.3.18 (11 Dec 2026)

### Added
- `shipops publish` now updates a public copy that already exists. It adds the new scanned snapshot as one commit
  on a branch, opens a pull request, and squash-merges it when CI passes. Public history is kept, and the main
  branch stays protected. If CI is still running, publish again to finish the merge.
- A project can now offer a service to other projects with `needs.provides`. A project that names it in
  `needs.integrations` gets its own API key and the service address in `~/.config/shipops/<service>.env`, and the
  service is listed in its facts. ShipOps keeps a keys file on the provider VM with one SHA-256 hash per user, so
  the provider never sees a plain key. When the two VMs are on different networks, ShipOps files a firewall request.
- Projects can now declare `needs.runtime.kvm: true` to get hardware virtualization on their project VM, for
  Android or other emulators. ShipOps sets the CPU feature with the VM briefly off, after the owner approves it on
  the dashboard, then checks that `/dev/kvm` exists and that the dev user is in group `kvm`. `shipops new --kvm`
  creates a VM with it from the first boot.

## 0.3.17 (11 Dec 2026)

### Added
- Administrators can now set the label prefix for build runs in the `release.label_prefix` setting, on the Settings
  page under Lab Builds. The default is `shipops.dev/`. To keep existing label selectors working, set the prefix your
  cluster already uses before you upgrade.
- Administrators can now choose which labels reserve a PR for the owner to merge, in the `merge.owner_only_labels`
  setting, on the Settings page under Merging. The default is `owner-only`.

### Changed
- The gate and the merge checks now refer to the owner by role in refusal messages. Each message starts with
  "Unable to" and states the cause.
- The default label that reserves a PR for the owner to merge is now `owner-only`. If your repositories use another
  label, add it to `merge.owner_only_labels` before you upgrade to keep that protection.
- The expired sign-in link page now names the ways to get a new link without referring to a specific chat bot.
- The README now lists the requirements and describes the screensaver key setup.

### Fixed
- The publish scan no longer reports version or DOI numbers such as `10.1.1.577` as private network addresses.
- The publish scan no longer flags the private key header that a test uses as input.

## 0.3.16 (10 Dec 2026)

### Added
- Administrators can now define agent guide standards in the `agent.standards` setting, on the Settings page under
  Agent Guide Standards. ShipOps appends each standard to the agent guide on every project VM and replaces
  `<PRODUCT>` with the project's product name.
- Projects can set `product_name` in `project.yaml` to name the product in these standards, or set
  `agent_standards: false` to exclude them. After you change a standard, run `shipops sync-context` to update
  running VMs.
- Taken requests no longer wait forever. A request that has been taken but has had no update for 2 hours goes back
  to open with a note, and the waiting alert fires again. `shipops request-note <id> "<progress>"` records progress and
  keeps the request taken; the steward and the operator door may run it. Settings > Requests sets the hours
  (`requests.taken_hours`, 0 turns this off).
- Shared builders. Settings > Builders sets up Mac (`apple`) and Windows (`windows`) machines once for every project:
  host, user and the command that builds. A project names its targets in project.yaml (`builds: [{name, builder}]`)
  and its agent runs `shipops build <target> --ref <ref> [--check|--upload]` instead of filing a request. Each builder
  runs one job at a time, oldest first. ShipOps starts the command detached over SSH with a read-only GitHub token in
  a file, checks it every tick, and sends the result (`shipops-result: key=value` lines, or the last log lines on a
  failure) to the project's inbox, waking the agent. A job that runs past `timeout_minutes` (default 120) fails.
  `shipops builds` lists the queue and `shipops builder-key` prints the key to add on each builder. Builders also show
  in each project's lab facts.

## 0.3.15 (3 Dec 2026)
- Server menu: picking another VM without a forwarded SSH key now says so and how to fix it on your computer
  (`ssh-add -l`, start an agent, `ssh -A`, or `ForwardAgent yes` in ~/.ssh/config) instead of trying and blaming the
  firewall; a failed ssh names the likely cause (key not on that VM, or firewall/VM off) and waits for Enter.
- Screensaver without sign-in: a screensaver key per installer download (Settings > War Room screensaver lists and
  revokes them; only a sha256 is stored). `shipops dashboard --saver-port N` adds a read-only listener for a route
  without the proxy's login: GET only, the War Room's paths only, a valid key on every request (`?k=` once, then an
  HttpOnly cookie), no CSRF token, settings, sign-in links or request text. Set Dashboard > Screensaver address to
  turn it on; without it the screensaver signs in as before. Revoking takes effect within 30 s.
- Owner keys on every VM, not only new ones: `shipops sync-keys [<project>]` (steward-allowed, `--dry-run`) adds the
  `access.owner_ssh_keys` lines a project VM is missing to its user's authorized_keys (never changes or removes a line;
  a key counts as there whatever its options or comment). `adopt-vm` runs it, and `import` for an app that has a VM.
- `access.owner_ssh_keys` may carry authorized_keys options before the key type (e.g. `from="<address>"`, so a key
  works only from one machine); VM builds used to refuse such a key. Private keys and multi-line values are still
  refused. The keys are on the Settings page (Project VMs) and checked there.
- `shipops ops reply <project>` (steward, read-only): what a project's agent last said, the end of its screen
  (`--lines N`, at most 300; credentials redacted). The steward can now ask another project's agent something with
  `change` and relay the answer instead of sending the owner to that session.
- Screensaver: any key closes it (mouse moves and clicks do not): while it runs, Hyprland gets a temporary key mode
  set with hyprctl (nothing in ~/.config/hypr changes) that ends with the first key, when the window closes another
  way, or on a config reload. `SHIPOPS_SCREENSAVER_KEY_CLOSES=0` in screensaver.env keeps only the Close button.
- New VMs: the size line says what the VM really runs at. An xs project runs at its burst size (s, 4 vCPU / 8 GiB,
  the base size) and does not grow further; the line used to say "grows up to 1 vCPU / 4 GiB".

## 0.3.14 (28 Nov 2026)
- Builds page: "Built on their own VM" for projects that build on their VM rather than in the lab build service (adopted
  VMs): the repo's newest release tags (tag, commit, message, when) and the newest entries in its dist/ folder, read
  by the 5-minute probe on the VM itself (no access to the repo's host needed).
- Adopted VMs get ShipOps' own SSH key: adopt-vm creates and uses it and prints the authorized_keys line when it can't
  log in yet. Before, adopted VMs used the operator's usual key and silently stopped reporting where there is none
  (ShipOps in a container). An IP change keeps the key.
- The probe and the login check find claude in ~/.local/bin (the native installer's place, not on a non-interactive PATH).
- Gate commands in a pod set the in-cluster kubectl variables sshd drops: `doctor` saw no CronJobs (false FAIL timers).
- Screensaver: click around in the War Room while it runs (camera, sound, cards); it now ends only from its Close
  button (top right) or `shipops-screensaver stop`, not on the first mouse move. Re-run the installer to update:
  it removes the old close-on-input line from hypridle.conf.
- Prism: guest-shutdown sends a JSON body (VMM v4.2 answers 415 without one): the nightly shrink works again.

## 0.3.13 (25 Nov 2026)
- Server menu on the steward VM: `ssh -A` to it shows a menu before its tmux session: Enter = this VM's session (as
  before), any project VM (name, description, address, state; off ones last, unreachable ones marked) = its own tmux
  session through your forwarded agent, Esc = a plain shell. Search as you type (fzf; a numbered list without it).
  In tmux, `s` (or prefix + S) leaves the session running and brings the menu back. No private keys on the VM: it
  says "connect with ssh -A" when no agent is forwarded. Rows come from `shipops ops menu-data` (new, read-only);
  ~/.ssh/config.d/shipops is written from them. Only on steward VMs (gate.steward); sync-context installs or removes it.
- tmux mouse scrolling on every project VM: `vm.tmux_conf` (default mouse on, 50 000 lines of history) is added to
  ~/.tmux.conf where the user's file does not set it yet: cloud-init on new VMs, sync-context and adopt-vm on the
  others. fzf is in the VM packages.
- SSH from the steward VM to VMs outside its subnet: when a VM is created, adopted, retired or changes address,
  ShipOps files an operator `network` request naming the exact line to add, remove or change (Settings > Steward:
  subnet prefix, firewall file, map). It never edits the firewall. The controller now keeps a VM's new address.

## 0.3.12 (20 Nov 2026)
- Steward: a project in Settings > Steward (`gate.steward`, normally ShipOps itself) runs ShipOps for every project
  through its gate key: `shipops ops <command>`. Looking things up and routine work (list, show, audit, overview,
  requests, doctor, change, start, login, session, repair, sync-context, request-take/done/reject) run at once;
  anything that creates, removes, stops or changes the lab (new, retire, stop, adopt, vm, publish, or any --yes /
  --apply) only after the owner sends `run <that exact command>` alone in the steward's chat (15 minutes, like
  `merge N`). Never: secret values, secret-set, gate keys, the settings file. Audited as `steward:<project>`.
- New commands: `shipops show <project>` (what the dashboard shows about a project and why, with its requests and
  history), `shipops audit` (the history log), `shipops repair` (labels follow the real VMs).
- Labels follow the VM: the tick corrects a project's label from its VM's power state (no more VMs stuck on
  "booting", "imported" or "idea"), and the dashboard never shows "Idea" or "Parked" for a project with a VM.

## 0.3.11 (19 Nov 2026)
- Builds page (dashboard > Builds): every project's lab releases. Under way first, with the step it is at (tag, build,
  deploy PR, live), what it waits for (and the `merge N` to say when it waits on the owner), the BuildRuns and how
  long so far; then the recent ones: result, why a failed one failed, images, build time and tag-to-live time; and
  the VM golden images (CVEs, smoke test). ShipOps now keeps each project's last 20 releases
  (extra.release_history); `/api/builds`.
- ShipOps TV tuning loop has sound: a low pulsing hum, a radar ping every 2 s and a little radio static (made by
  ffmpeg, loops without a click) instead of silence while the War Room starts.

## 0.3.10 (19 Nov 2026)
- Requests say who handles them: "for <name>, last seen 2 h ago" instead of a bare "for the operator", on Needs you,
  in `shipops requests`/overview and in the reply a project agent gets when it files one. The name is Settings >
  Requests (requests.operator_name); "last seen" is the operator's last request taken/done or command through the
  operator door. Nobody around: the agent is told to show the owner the exact change (Needs you shows it too, "to do
  it yourself: ...") or the setting that would let ShipOps do it.
- Repo: test scratch files (.pytest-tmp, fixtures only) that slipped into the TV commit are removed and ignored.
- ShipOps TV has sound: the renderer gives Chromium a sound card (a private PulseAudio null sink, recorded by parec
  into ffmpeg), so the War Room's own music, radio callouts and casters are in the stream; before, the page was
  muted (Playwright mutes Chromium by default) and only the caster mixer reached the stream. Without pulseaudio
  the mixer path stays. The War Room starts its sound by itself in broadcast mode with `sound=1`.
- ShipOps TV picture: 1280x720 by default (SHIPOPS_TV_WIDTH/HEIGHT; the page delivers about twice the frames it does
  at 1080p), and the renderer logs once a minute how many new frames per second the page really gives
  ("picture: 12.3 new frames/s ... choppy" when it is under half the stream's rate).
- ShipOps TV icon: the guide (XMLTV) names the channel's icon (/static/tv/logo.png), and the iptv integration takes
  `logo:` and sets it on the Dispatcharr channel (Plex shows it). project.yaml gives the War Room's.

## 0.3.9 (19 Nov 2026)
- ShipOps TV tunes in Plex: `/tv/stream.ts` serves the channel as one raw MPEG-TS stream (a per-viewer `ffmpeg -c
  copy` of our own playlist, continuous timestamps, first bytes at once). Dispatcharr's proxy only takes a TS URL;
  given the HLS playlist it got 0 bytes and Plex said "Could not tune channel". The War Room channel now points at
  it (project.yaml needs.integrations); the HLS playlist stays for the browser.

## 0.3.8 (19 Nov 2026)
- TV log: the stream server says who tuned in (address and player), what it fetched (playlists, tuning and live
  segments, missing ones), when it went live and why the renderer stopped, so a failed Plex/Dispatcharr tune can be
  read from `shipops observe logs shipops-tv`.
- Claude login warnings only when it matters: "Waiting on you", the beacons, the ticker and the casters warn only when
  the login is lost in the middle of a job (an agent turn in progress, or busy in the last 30 minutes). A logged-out
  idle VM shows a quiet tag on its page and is asked for the login when work starts. OpenCode projects never get the
  Claude warning. The login is re-read every tick (5 min) instead of hourly (the hourly skipped VMs that were off, so
  a login made on the VM could stay "needed" for hours), and a VM where `claude auth status` gave no answer no longer
  counts as logged out.
- Caster voices: Rook and Vera speak with Kokoro voices (text-to-speech through the AI gateway, `tv.voice.*`, default
  am_michael and bf_emma) instead of the browser's speech. The browser War Room plays them (browser speech stays the
  fallback); the TV channel now carries them: the renderer mixes each caster line into the stream's audio track,
  which was silent. Tokens are read as "1.2 million" (browser speech said "metres"). `/api/tv/voice` (cached, capped per minute), and `/api/tv` says whether voices are on and why not.

## 0.3.7 (18 Nov 2026)
- Small VMs by default: every project VM runs at `vm.base_size` (default s, 4 vCPU / 8 GiB); its own size is now the
  ceiling. It grows one step at a time (s -> m -> l) only while an agent works and the VM is short of CPU (load per
  vCPU >= 0.85) or memory (>= 85%) for two checks in a row; the nightly shrink and power-off stay. New VMs are
  created at the base size (disk of the ceiling); the morning pre-warm and `change` go back to the base, not the
  ceiling. Settings > Project VMs.
- ShipOps keeps its own clone Secret in the build namespace (shipops-git-clone: a read-only GitHub App token it
  renews before it expires) and names it on the Builds it writes, so private repos build with nobody setting anything
  up (release.build.manage_clone_secret, default on; release.build.clone_secret overrides).
- connections: policies only in namespaces where the project runs workloads (not where it only has a Role).

## 0.3.6 (18 Nov 2026)
- Scope: a workload in a subfolder of the project's folder (e.g. shipops/tv) no longer makes its namespace
  "shared"; facts name the project's own namespace.
- News in a project's inbox (a request done, a needs item made) now prompts the agent's session when it is idle, so it
  acts by itself instead of waiting for the owner's next message.
- Generated Builds clone private repos with `release.build.clone_secret` (Settings > Lab builds).
- doctor and apply check that the LiteLLM team allows every model in llm.models + needs.models.gateway, add missing
  ones when the service key may, and otherwise say which ones are missing.
- gitops-pr titles no longer double the project prefix.
- `release.health_url`: the app's own answer ("ok 1.2.3") confirms a release live, also where ShipOps cannot read
  the cluster; status shows it.

## 0.3.5 (18 Nov 2026)
- Release: an image the build service has no Build for gets a build PR from ShipOps (`release.images`: name,
  dockerfile, context) instead of failing; the release continues after the merge. `release X` can be re-run on an
  existing tag of the same commit, and `runs_on` in project.yaml decides whether a release deploys.
- `shipops status` reads the open deploy/build PR live (head, CI, failing log hint) and sees a merge at once; the gate
  marks the release merged when it merges the deploy PR, so `status --wait` follows it to live. Live check falls back
  to the `observe` access when `release.clusters` does not list the cluster.
- `shipops merge <gitops-repo> <n>` without a sha for PRs ShipOps opened; new `shipops ci-log <repo> <n>`.
- Facts: runs-on and live URL from the GitOps repo when the registry has none. Overview: the health has a reason, and
  warning events alone no longer make it "degraded".
- Generated GitOps manifests (connections, routes, builds) are checked with kubeconform (strict, CRDs catalog) before
  ShipOps opens a PR; the image ships kubeconform 0.7.0.
- project.yaml declares both images with their Dockerfiles (shipops, shipops-tv), so releases build both.
- `/metrics` on the dashboard: open requests and the oldest untaken one (for an alert that reaches the operator).
- `shipops gitops-close <n>` closes the project's own superseded GitOps PR. Integration requests are keyed on the
  channel, so editing a URL no longer files a duplicate. Settings: an editable GPU section (needs.gpu).
- Project VMs: TMPDIR on disk (/tmp is a small RAM disk), force-with-lease allowed on the agent's own shipops/*
  branches (the old deny also matched it). `uv run pytest` works; a test keeps uv.lock's version in step.
- The merge refusal for a command sent with other text says to send `merge N` alone. CLAUDE.md: GitOps merges without
  sha, ci-log, /tmp is a small RAM disk.

## 0.3.4 (18 Nov 2026)
- IPTV integration made by ShipOps: with Settings > Integrations set to `dispatcharr`, a project's
  `needs.integrations: iptv` becomes a Dispatcharr channel (guide source, stream, group, channel) and, with a Plex
  address and token, an enabled channel in Plex Live TV with its guide reloaded. Find-or-create, re-runnable; Plex's
  channel map is read back and restored if any other channel was turned off.
- needs: the steps re-run when the integration/GPU/model settings change, not only after a merge.
- connections: generated CiliumNetworkPolicies are valid (ports under `toPorts`) and keep every port when several
  connections share a peer.
- ShipOps TV declared in project.yaml: GPU slot, Kokoro TTS model, Dispatcharr access, the "ShipOps War Room" channel.
