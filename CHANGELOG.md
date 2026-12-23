# Changelog

## 0.3.94

- GPU jobs: a project declares `gpu_jobs:` in project.yaml and runs them with `shipops gpu-job`, all in one queue on the lab GPU. Kinds: blender, capture (a web page to video, frame by frame), encode, generate and container. Kinds can follow each other in one run. Off until `gpu_jobs.media_image` is set. (#285)
- `shipops render` uses the same engine. New: `log` and `cancel`, and a preview starts without a client waiting for it. (#285)
- `needs.models` takes `revision` and `licence`. (#285)

## 0.3.93

- War Room: security events from Wazuh and VictoriaLogs appear at a new outer fence. Blocked traffic, refused logins and serious alerts each have their own fight, and Operations shows the counts. ShipOps only reads five-minute totals. Off until `tv.wazuh` or `tv.log_counts` is set (#283).
- War Room: the close-up camera no longer stands where a machine is about to come out of the ground (#283).

## 0.3.92

- Project VMs are powered off after 3 idle days (was 14; `autoscale.cold_days`). Idle is judged by real work: commits, a busy or attached session, tokens used. VMs that serve something (a route, tile, service or running container) stay on (#281).
- VMs without a recorded activity never counted as idle; they do now (#281).
- `shipops stop --idle` powers off the idle VMs right away, and the server menu offers to start a VM that is off (#281).
- Alarms: a pool that cannot start VMs raises one alert with the reason; a job that only waits its turn stays quiet for up to an hour (#280).
- A ready Windows VM that no job wants any more is deleted after half an hour instead of 24 hours (#280).
- Logins of projects without work for a day no longer raise attention (#280).

## 0.3.91

- Dashboard: a setting saved with `shipops settings set` applies at once. Before, the dashboard only noticed it after a restart (#277).

## 0.3.90

- War Room: a field camera cuts to ground-level shots of what is really happening, such as guards firing, a convoy, a recovery crew or a finished build. `closeups=0` turns it off (#275).
- War Room: on quiet evenings people off duty sit at a fire, and an alarm sends them inside. Fallen machines stay as wrecks until a crane truck takes them away (#275).
- War Room: finished Mac, Windows and Linux builds come out on a conveyor and are stacked; failed ones go in the scrap skip (#275).
- War Room: scout drones fly by the measured free share of the graphics card. Without that reading they stay on their pad (#275).
- War Room: the wide TV views draw about a quarter fewer triangles (#275).
- TV: with tab capture each drawing is shown once, so motion is even. `shipops tv check` fails when the picture stands still for a second (#274).
- TV: optional readers for storage health, blocked requests, open CVEs, local model servers and graphics card load. All are off until set (#272).
- Gate: secret scans keep an upload on disk and run one at a time, so several large ones no longer exhaust its memory (#273).
- Releases leave Jobs in the GitOps repo alone (#271).

## 0.3.89

- TV: a second way to film the War Room, by tab capture, which keeps up with a detailed 1080p picture. `SHIPOPS_TV_CAPTURE=auto` turns it on, with today's screencast as the fallback. It is off until it is measured on the GPU (#269).
- TV: `shipops tv check` films the way the channel does and counts different pictures in the finished video. The stream no longer stalls for four seconds at its start (#269).

## 0.3.88

- War Room: concrete, steel, roads and ground look weathered under an open sky, and rain leaves them wet. `?look=plain` brings the old picture back, and a slow device steps down by itself (#266).
- War Room: the river runs in long, slow swells and no longer sparkles. Trucks keep one size parked, on the road and in a queue (#266).
- War Room: in a cluster or storage outage a sign names what is down, three machines shoot out the compound's floodlights, and an engineer repairs them on recovery (#266).
- War Room: a newly lost Claude login sends one scout, and the guards fire on it at the gate. A LOGIN NEEDED sign stays until the project is logged in (#266).
- War Room: one voice speaks at a time and always finishes its line. On a quiet board the enemy AI mutters to itself (#266).
- Launcher: a clean macOS pool takes at most one of a Mac's two slots, so other Mac jobs keep starting while its VM encrypts (#267, request #216).

## 0.3.87

- Launcher: a clean macOS VM may take up to three hours to finish encrypting before it takes a job, and the launcher log shows how far it is. 0.3.86 gave up after 45 minutes and never went live (#263, requests #210 and #211).
- Launcher: a job whose clean macOS VM is still encrypting no longer raises a "Pool job stuck" request (#263).

## 0.3.86

- Launcher: a clean macOS VM takes a job only once FileVault has finished encrypting its disk. `fdesetup isactive` already succeeds while it still encrypts (#261, requests #210 and #211).
- War Room: when a project is published, its truck brings a container to the harbour and a ship carries it off the map (#259).
- War Room: the TV page can draw the full desktop picture with `quality=full` on the kiosk URL, and drops effects when that is too slow. The live channel does not use it yet. Bright glints on the river no longer turn into pale squares (#260).

## 0.3.85

- Launcher: jobs from the lab's own repos start on a clean macOS pool like a work repo's: a standard user in the desktop session, FileVault on (#257, request #205).
- Launcher: a clean macOS VM stays awake and unlocked for the whole job. The `clean-mac` workflow proves the pool's promises from inside a real job (#257).

## 0.3.84

- War Room: a storage or cluster outage, two systems down at once, low AI tokens and a blocked secret each bring their own attack. An officer carries urgent items to the map table, and failed checks and deploys leave holes that an engineer repairs (#254).
- War Room: the front line moves with the week's check results, pull requests with merge conflicts show as skirmishes, and token use flies as a drone swarm. The TV channel has a recap and a league table (#254).
- War Room: waiting build jobs line up as trucks behind their barracks lane or beside the workshops, with the true count on a sign (#254). A drone burns the truck of a cancelled job (#255).
- Launcher: a waiting job that is cancelled leaves the queue and no longer starts a builder. `shipops build-cancel <n>` takes a waiting build off a shared builder (#255).
- Launcher: clean macOS VMs log their job user in on the desktop, and the runner works in that session (#253, request #205).

## 0.3.83

- Launcher: the clean macOS pool's start command returns while the runner works, so its VM is no longer deleted two minutes into a job (#251, requests #195 and #203).
- Launcher: pools that share one Mac take turns at its VM slots (#250, request #195).

## 0.3.82

- Launcher: the clean macOS pool starts its runner without `nohup`, which macOS refuses for a user without a login session (#248, request #195).

## 0.3.81

- War Room: soldiers guard each base (#245). A passing live check and passing CI each earn a pair; a failed reading costs it. Recruits come up a lift beside the barracks and ride to their base. Merges bring an equipment truck, deployments an armoured carrier.
- War Room: machines march out of the Foundry, raid the token lift when a base runs short, and speak only from a position at a base (#244). They have their own voice (#242).
- War Room: every building is drawn at one size, and forward bases open as projects are added (#243).
- Launcher: a clean macOS pool waits for its runner to come up and logs why when it does not (#246, request #195).

## 0.3.80

- War Room: the machines have their own ground west of the power station (#240). The Foundry, Heap, Cortex and Stripper follow threats, failed checks and measured token use. The old front line (wrecks, craters, trenches, a ruined city) is scenery; it smokes and guns light the horizon only while a base is under threat. Both have map buttons.
- War Room: a failed check brings two saboteurs to the damaged defence, a lost login brings a lone scout that does not fire, and overload brings the assault as before (#239).
- War Room (by Astra, #238): every queued Bison says what blocks it, supply holds and alerts expire with their reading, crew view and camera fixes, project labels are escaped, delayed TV replies are rechecked before airtime.

## 0.3.79

- War Room (by Astra, #235): review fixes from 0.3.78 (indexed CI observations, speech key outside the shared lock, clock rollback, validated restored times, idle quota holds expire per window); supply monitor, Bison recalls, landing pads and Courier landings, carrier grades, refinery readings, human speech first on TV; crew and road clearance, parking and unloading order, shipment evidence, stuck rollouts shown; five Blender building designs, construction frame, image packaging machine and salvage lift. A project's `building:` in project.yaml on the default branch is honoured. Optional sanitised perimeter and maintenance readings from local report files (silent without them).

## 0.3.78

- War Room (by Astra): the rest of the War Room work since #219 (#232, #233). Patrols, night watch, breakwater, interlock, causeway, airwaves, dispatch, supply and Bison logistics; measured token-shortage and recovery behaviour with quota windows; crews, radio and their freshness; job observations and runner evidence from GitHub (platform and unit only on the TV); live machine voice from reviewed lines; usage meter and supply settings; return routing, road reservations, bridge queues, Bison suspension on ramps and lamp clearance. The feed stays sanitised (allowlisted fields only).

## 0.3.77

- Gate: PRs in a project's own repo are merged with "rebase", so each commit on main keeps its author (the VM's git identity: the owner) instead of the ShipOps App that opened the PR (request #183). When GitHub refuses a rebase (not allowed in the repo, merge commits in the branch, conflicts) the gate squashes as before; the audit records the method. Lab and GitOps repos keep squash. A PR now lands as all its commits.
- Publish: with `publish.author` set, a public-copy update is rebased too, so its commit is the owner's (squash with Co-authored-by as fallback).

## 0.3.76

- Publish: `publish.author` also takes `Name email` and adds the angle brackets (a chat client can drop `<...>` from the owner's `run settings set` line).

## 0.3.75

- Publish: setting `publish.author` (`Name <email>`, per project `publish.projects.<p>.author`) makes the owner the author of the public copy's commits; the committer stays ShipOps, and the squash merge of an update (authored by the App) carries a `Co-authored-by` trailer. Unset: as before (request #182).
- Publish: git submodule links (mode 160000) are kept in the public copy, on the first publish and on updates; excluded paths stay out (request #181).

## 0.3.74

- Launcher: clean macOS pools (acme #146). A tart pool with `filevault: true` and `job_user: job` turns FileVault on in each fresh clone before its job (headless, no reboot), makes `job_user` a standard non-admin user, and runs the GitHub runner as that user from its own copy of the runner. The clone is still deleted after the job. The admin password FileVault needs is kept in ShipOps' secret store (`TART_<POOL>_ADMIN_PASSWORD`) instead of thrown away: `shipops launcher template <pool> --image <image> --yes` makes it, sets it in the template and stores it. It, and the runner's single-use config, reach the VM only on stdin. Runner checks read the job user's runner folder with sudo.
- Launcher: tart pools on the same Mac share its two VM slots and its slot MACs (they were counted per pool), and a pool's sweep only deletes its own VMs (`launcher-macos-` was a prefix of `launcher-macos-clean-`).
## 0.3.73

- War Room (by Astra): the map is driven by the sanitised TV feed and measured token pressure (#210); work projects show their numbers on the TV; feed work runs off the web server's loop.
- War Room: the H-28 Bison carrier with a lightweight TV model (#212), loading at GPU exchanges from measured quota (#218); trucks that stop (power off, cold, a long quota pause) free their exchange bay (#219).
- Render: when Kubernetes refuses a render step, `shipops render` now says why (the API server's own reason, one line, with URLs and tokens removed) instead of only "kubectl create failed in render", and the failure is recorded in the audit (`render-failed`).
- Gate: a VM's gate session now restores the in-cluster API address (sshd drops `KUBERNETES_SERVICE_*`), as the steward entry point already did. Without it every `shipops render` step's kubectl dialled localhost and failed ("kubectl create failed in render"). Found by Astra.

## 0.3.72

- Render: `shipops render` for every project (#211). A project agent submits a Blender job for its own repo at a full commit SHA (the default branch, unless Settings allows that project unmerged commits); the generate step makes the GLB, an optional GPU preview renders stills or a turntable on the lab render worker, and `shipops render status` / `fetch` follow and collect a run. Only the project that submitted a run can see or fetch it; run ids carry the project name. The lab has one GPU slot, so runs show "queued" while another renders. Settings: `render.image` (the digest-pinned worker), `render.label_prefix`, `render.unmerged_projects`. Every VM's context gets a Rendering guide.
- Launcher: `fv-trial --from-image` clones the host's cached public macOS base image (admin/admin) instead of the pool template. The first trial showed the template's admin password is random and unknown, and macOS won't reset a secure-token user's password without the old one, so FileVault couldn't be authorised from the template.

## 0.3.71

- Launcher: `shipops launcher fv-trial <tart pool> --yes` (owner's word) answers whether a Mac pool VM can run with FileVault on. It makes one throwaway clone of the template on a host with a free slot (NAT, never a runner, ignored by the sweep), sets a random admin password that is never printed, runs `fdesetup enable` and `status`, adds a standard user, checks the VM still answers without a reboot, and always deletes the clone. The recovery key is filtered out. This is the feasibility test for the clean macOS pool (requests #146 and #147).

## 0.3.70

- VMs: Nutanix Guest Tools in the golden image, from the cluster's own NGT ISO (Prism inserts it into an empty CD-ROM on the builder; nothing is downloaded). The builder's NGT identity is removed before the snapshot; the smoke VM and every new project VM get their own config ISO from Prism before first boot, so a clean guest shutdown works without the power-button fallback. Every NGT step is optional: a cluster that refuses the CD-ROM or the ISO gets the image and VMs as before, and the image records the result (`ngt`). Setting `image.guest_tools` (default on).

## 0.3.69

- Launcher: a VM whose runner is busy with another job is kept until that job ends, even when the job it was made for finished on another runner (GitHub hands a JIT runner any matching job). Seen: a satmux signing trial killed mid-archive when its VM was destroyed (#206).

## 0.3.68

- Launcher (Windows pool): a VM whose delete failed no longer keeps its slot forever (the sweep finishes the delete), and a clone whose tick ended before Prism returned its id frees its slot after the 20-minute boot limit. Seen: all 4 ci-windows slots held for a day by three `destroying` records and one `cloning` record.

## 0.3.67

- VMs: `stop`, the nightly shrink and power-off fall back to the ACPI power button when the guest-tools shutdown fails (VMM-10000 on VMs without Nutanix Guest Tools), instead of failing. A hot resize that works from `change` clears the old `resize_pending` flag.

## 0.3.66

- VMs: a hot-add AHV refused is tried again after an hour instead of only at the next start from off.
- VMs: a hot resize sends CPU and memory as two updates, CPU first, since AHV may refuse one that changes both at once.

## 0.3.65

- VMs: when AHV refuses a hot-add resize (seen: VMM-30102 raising formly from 4/8 to 16/32 while on), the tick no longer crashes at that VM and stops scaling the projects after it. It records `resize_pending`, logs `resize-refused` and stops retrying. `change` goes on at the current size. `shipops start` from off sizes the VM first (a resize while off always takes), so stop and then start applies a refused or pinned size.

## 0.3.64

- VMs: a project can have its own base size (Settings `vm.base_sizes: {<project>: l}`). The VM is brought up to that size on the next tick while it is on, busy or not (hot-add), and isn't shrunk at night. With `{size, disk_gib}` the disk also grows online. This is for compiler-heavy builds that can't wait for load-based growth, which needs 2 ticks in a row at load ≥ 0.85 per vCPU or memory ≥ 85% per size step.

## 0.3.63

- Agents: sessions run in auto mode by default, so no permission prompts stall unattended work. Claude Code starts with `--permission-mode bypassPermissions`, its one-time confirmation is pre-accepted (also synced to existing VMs), and OpenCode allows edits, commands and fetches without asking. Settings `agent.auto_mode` (default true) turns it off for all projects, and a project record's `auto_mode: false` for one. Deny rules and gate refusals still apply.

## 0.3.62

- Runners: Linux runner scale sets (`provider: arc` pools, reported only) show on the Runners page and in `shipops launcher status`. Each shows runners busy and idle, against its `max`, and jobs queued for its labels, read from GitHub's org runners list (pool keys: scale_set, labels, max, org).
- Launcher: lab jobs and work repos' jobs share a pool oldest-first. A warm VM is held back only for work-repo jobs queued before the lab job, so a busy work repo no longer starves lab jobs and the canary.

## 0.3.61

- Launcher: a lab runner that took a different job than the one it was started for (GitHub hands a JIT runner any matching job) frees its VM once GitHub drops the runner, instead of holding it for 6 h while its own job stays queued.

## 0.3.60 (18 Dec 2026)

### Fixed
- Merges: a squash merge GitHub answers with a server error is tried once more with ShipOps' own short commit message.

## 0.3.59 (17 Dec 2026)

### Fixed
- Work-repo pool runners that get no job within 30 minutes (GitHub gave it to another runner) are cleaned up instead of holding a slot.

## 0.3.58 (17 Dec 2026)

### Fixed
- Work-repo pool jobs: a pool's own ci-* label (e.g. ci-windows-clean) reaches that pool.

## 0.3.57 (17 Dec 2026)

### Added
- `shipops release-asset <vX.Y.Z> <file>`: a file built on the project VM (e.g. a signed APK) goes onto the public copy's GitHub release, for names project.yaml `publish.assets` allows.

## 0.3.56 (17 Dec 2026)

### Fixed
- Windows pool runners run as the job account (an administrator with its own profile, a one-time password made on the VM), not SYSTEM, which can't create AppContainer profiles or keep 32-bit tools out of system32.

## 0.3.55 (17 Dec 2026)

### Fixed
- Windows pool runners live in a real C:\\r folder, not a junction (the job tree had two names and broke vite builds).
- 0.3.54 was never tagged; its change (no clones while the template VM is on) ships here.

## 0.3.54 (17 Dec 2026)

### Fixed
- Windows pool: no clones are made while the template VM is powered on (so the template can be refreshed safely).

## 0.3.53 (17 Dec 2026)

### Fixed
- Windows pool: a clone's boot is no longer waited for inside one controller tick (ticks hit their 10-minute limit, lost their output, skipped pool health and left VMs 'preparing'); each tick checks once, slow clones go after 20 min, stuck 'preparing' VMs are adopted or removed.
- Windows pool runners work in C:\\r\\_work with a profile under C:\\rp, so long build paths (NSIS's 260-character limit) fit.
- Pool health runs before the launcher; tick output is line-buffered; `launcher logs` reads non-UTF-8 Windows output.

## 0.3.52 (17 Dec 2026)

### Fixed
- Windows pool runners always start as SYSTEM (the job account's fresh sign-in made its tasks report success without running), retry the task start, and have Git's bash on PATH.
- A Windows clone counts as warm only once a SYSTEM test task really runs.

### Added
- Pool health (poolwatch): owner items for pool jobs stuck too long, low Mac disk, VMs past the job limit and a failed canary; a daily tart cache prune. The canary is set with `launcher.canary`.

## 0.3.51 (17 Dec 2026)

### Fixed
- Windows pool runners: wait for the job account's desktop (else run as SYSTEM) and count a start only when the runner really took its config.
- Pool runners: a dead runner's VM is cleaned up after a minute (the grace is kept on the VM record, not in one tick's memory).
- Pool jobs: runs are read without GitHub's status filter, which could leave out a queued run.
- Failed runner checks and unreadable job lists go to the launcher log.

## 0.3.50 (17 Dec 2026)

### Fixed
- Pool runners: the alive check no longer matches its own command line (a dead runner's VM was kept).
- Lab-repo pool jobs in runs that are already in progress get VMs.

### Added
- `shipops launcher logs <vm>`: a live pool VM's runner log, processes and task.

## 0.3.49 (17 Dec 2026)

### Fixed
- Work-repo pool jobs: a retried job gets a fresh runner name, and runs with a finished job are still polled.
- Pool runners: a runner restarting to update itself no longer ends the job; the runner's last log lines go to the launcher log.

## 0.3.48 (17 Dec 2026)

### Fixed
- Windows pool runners: the single-use runner config is read in full (cmd's `set /p` cut it at 1023 characters, so the runner quit before taking its job).

## 0.3.47 (17 Dec 2026)

### Fixed
- Launcher (Windows pool): the clone is never mistaken for its template (a clone task lists its source first). ShipOps never powers on or deletes a VM that isn't a launcher clone.
- Pools: VMs that queued work-repo jobs wait for stay theirs, so a busy repo can't take every slot.

## 0.3.46 (17 Dec 2026)

### Fixed
- Work VMs run the runner poller from a systemd timer every 30 s (cron was missing on some images, so queued jobs never reached the pools).
- A failed Prism task (e.g. a Windows pool clone) shows its code and message.

## 0.3.45 (16 Dec 2026)

### Added
- Pool runners for work-org repos: the project VM is the job source. Its gh login mints a single-use runner per queued `ci-*` job; ShipOps runs it on a throwaway pool VM. No work credential reaches ShipOps.

## 0.3.44 (16 Dec 2026)

### Added
- Dashboard Runners page: launcher pools (VMs in use, vCPU / RAM given, live CPU / memory from Prism), live VMs, job sources, shared builders (live CPU / memory / disk over SSH, running and recent jobs with their logs) and the launcher log.
- Home: "Needs you" folds open or closed (remembered per browser).

## 0.3.43 (16 Dec 2026)

### Added
- `shipops owner "<ask>" --kind word|login|decision|third-party --action "<exact>"`: owner items on one list (deduped, with action and what they block). The guide says to resolve before escalating and to file instead of listing in chat.
- Work-org merges on the VM: owners in `git.vm_merge_owners` keep `gh pr merge`, behind a hook that wants the owner's own "merge N" and a pinned commit.

## 0.3.42 (16 Dec 2026)

### Added
- `shipops repo <project> <OWNER/REPO>`: point a project at another repo (e.g. a work org), on the owner's word.

### Fixed
- Launcher: a queued job a source serves starts a VM in its pool (within slots), so `warm: 0` pools run jobs. A github source may leave out `app` to use ShipOps' own GitHub App.

## 0.3.41 (16 Dec 2026)

### Changed
- In the steward session the owner's own `merge N` also covers a PR another bot opened in a lab repo (any branch). CI, the shown commit and the other checks still apply; never a project repo, never the release word.

### Fixed
- The publish scan applies the repo's `.gitleaks.toml` allowlists to findings from the platform gitleaks rules too.

## 0.3.40 (16 Dec 2026)

### Added
- `shipops run <builder> [--ref <ref>] -- <cmd>`: one command in a fresh checkout on a builder the project names in `builds:`, queued like a build; output via `shipops build-log <n>`.

### Fixed
- `shipops requests` no longer hangs: the gate read stdin for every command starting with "request".

## 0.3.39 (16 Dec 2026)

### Fixed
- Messages to a project reach its running agent: Claude shows its version as the process title, which ShipOps did not recognise, so every `ops change` started a new session.
- A new request is merged only into an unfinished one asking the same thing (overlap counted against the larger ask), with the new ask first in the note. Feedback is no longer lost in an old or closed request.

## 0.3.38 (16 Dec 2026)

### Added
- No secret reaches GitHub.
  - Every project VM gets a pre-push hook: gitleaks scans exactly the commits being pushed, using the repo's `.gitleaks.toml`, and a finding blocks the push. The repo's own hooks still run.
  - The merge gate scans the lines a PR adds for secrets on every project, public or private, and refuses with file, line and rule.

### Fixed
- `shipops scan` sends only files under 2 MB and the gate accepts up to 160 MB, so big repos (acme) no longer crash it. A cut-off upload gives a clear error.
- Windows builds run the script as its own process and end whatever it leaves running, so leftover processes no longer hold a finished build open until the time limit.
- Results are read from ShipOps' kept log, so timed-out builds keep them. A failure's message shows the lines leading up to the error.
- The request filter refuses on needs only for lab-change, storage, network and access requests, and only on the ask itself. Feedback that mentions "disk" is no longer refused.

## 0.3.37 (16 Dec 2026)

### Added
- App builds, phase 1 (docs/plans/app-builds.md):
  - `apps:` in project.yaml lists the apps a project ships.
  - `shipops apps keystore <project> [--yes]` makes each personal Android app's signing key once (RSA 4096, PKCS12, in the project's Vault path; never replaces an existing key) and files one owner task: register the package with the key's SHA-256 fingerprint in the verified Android developer account. Work apps are never touched.
  - The image now includes `openssl`.

### Changed
- tart pools start each VM as a LaunchAgent in the host user's GUI session (`~/tartpool/<vm>.plist`, `launchctl bootstrap gui/<uid>`), because Virtualization.framework needs a logged-in session. When the user has no session, ShipOps says "log it in once on the Mac" instead of a VM that never gets an address. Stopping a VM also removes its agent.
- A failed template boot prints the VM's tart log, the agent's state and `tart list`.

## 0.3.36 (15 Dec 2026)

### Fixed
- An owner's `run <command>` counts at up to 2000 characters (was 300), so a settings value with several launcher pools can be approved in one message. `merge`, `release` and `publish` keep the 80-character limit.

## 0.3.35 (15 Dec 2026)

### Added
- `shipops launcher template <pool> --image <public image> [--yes]` builds a tart pool's template on its host(s). It clones the image, boots it once, adds ShipOps' launcher key to the guest's admin account, replaces the image's default password with a random one, turns password SSH off and stops the VM. A failure deletes the half-made VM. It is a dry run without `--yes`, which needs the owner's `run`.
- tart pools: fixed MAC slots per host (`macs: [..]`). Each clone gets a free slot's MAC before its first boot, so a DHCP reservation gives every slot a fixed address that firewall and Guacamole rules can name.

### Fixed
- Agent sessions start in the project's recorded workdir. Adopted VMs keep their own working copy (e.g. `~/projects/<name>`) and get no second clone in `~/shipops/<name>`.
- ShipOps' own CI runs lint and tests without `make`, which the lab runner image doesn't have.

## 0.3.34 (15 Dec 2026)

### Fixed
- The agent settings put TMPDIR under the VM's own home (`~/.cache/tmp`, made absolute on the VM), not `/home/dev`. Adopted VMs run as another user, so the refresh failed there with "Permission denied: '/home/dev'".

## 0.3.33 (15 Dec 2026)

### Fixed
- sync-context adds ShipOps' git credential helper alongside a VM's own helpers and never replaces them. On adopted VMs (acme, sdk-forge), overwriting failed with "cannot overwrite multiple values", so the whole refresh stopped there.

## 0.3.32 (15 Dec 2026)

### Added
- Launcher, phase 1 part 3: the `github` source. Each tick, ShipOps reads the queued workflow jobs whose `runs-on` labels the source serves; public repos are skipped unless `public_repos: true`. Each such job gets a warm VM, within `max_parallel`.
  - The job's single-use JIT runner config goes into a 0600 file in the VM, and the runner is started there through the Mac host.
  - When the job completes (or after 6 h), the VM is destroyed and any leftover runner registration with its name is removed. A VM that got a config is never reused.
  - The source's GitHub App needs Self-hosted runners read & write (org) plus Actions read and Metadata read (repos).
- Launcher, phase 1 part 1 (docs/plans/launcher.md): Settings > Launcher with pools (`tart` for macOS VMs on Macs, at most 2 per Mac; `nutanix` for Windows/Linux clones; `arc` for an existing runner scale set, reported only) and sources (`github` org or repo with an App, or `shipops`, the build queue), each checked when saved. ShipOps keeps a record of launcher VMs, and `shipops launcher` shows the pools (slots in use, warm VMs), the sources and the live VMs. Nothing is started yet; the tart provider and the GitHub source come next.
- Launcher, phase 1 part 2: the `tart` provider. Over SSH with ShipOps' launcher key (`shipops launcher key` prints it for the Mac's launcher account), ShipOps clones the template, runs the VM headless and bridged (an address on the LAN), waits for its address, and deletes it afterwards. Each tick it keeps `warm` VMs booted within the slots (at most 2 per Mac). The sweep deletes `launcher-*` VMs that ShipOps has no record of, closes records whose VM is gone, and recycles warm VMs older than 24 h. The GitHub source, which hands a warm VM to a queued job, comes next.
- Build logs (request #91: "build failures are running blind").
  - While a build runs, ShipOps copies its log from the builder every tick, then the rest once it ends. The log survives a time-limit kill or a builder that goes away, and it is kept on the ShipOps host (cut at 50 MB).
  - On a project VM, `shipops build-log <n>` (`--tail N`, `--follow` while it runs) shows a project's own build logs, with secrets redacted.
  - A failed build's message now carries the last 100 lines (was 20) and the `build-log` command.
- Launcher, phase 2: the `nutanix` provider for Windows and Linux. It clones the pool's template VM in Prism, giving each clone a free address from the pool's reserved `ips`, waits for the clone task, powers on, and waits for SSH as the template's admin account. A clone is warm until a job takes it, and is powered off and deleted afterwards. The sweep deletes leftover clones and closes records whose VM is gone; warm VMs are recycled after 24 h. Pool settings need `subnet`, `ips` and the launcher's Prism `login`. GitHub jobs on Windows pools start the runner as the template's job account, in its desktop session; the JIT config is never on a command line. The clone request shapes follow VMM v4 and are to be checked live on the first run.

### Changed
- One word per release: the owner's `release X` (valid an hour) also covers that release's version PR (`Release X` on a `shipops/<project>/` branch) and ShipOps' deploy PR for X. The agent merges both itself, with the usual checks (green CI, the head that was shown). Build PRs and everything else still need `merge N`. The agent guide describes the one-word flow.
- `shipops publish` from a project VM without the owner's word no longer just refuses. It does a dry run and, if the scans are clean, puts "publish <project>" on the owner's list (one request, reused if asked again) with the summary. The owner approves with `run publish <project> --yes` in the steward session. A dry run with findings is refused, with the first finding named. The agent guide says to do this rather than ask the owner to type `publish`.
- Runner labels are generic: `ci-linux`, `ci-macos`, `ci-windows`. ShipOps' own CI reads `RUNNER_LINUX`; the launcher plan and settings examples use the same names.

### Fixed
- Build queue: the poll reads a job's log once. It used to read it twice (result lines, then the tail), so a job finishing between the two reads could be reported as done with no results. This also fixes a test that failed now and then.
- `gh` on a project VM: a VM brought in with its own `gh auth login` (an adopted VM, e.g. acme) keeps using that login instead of being switched to the gate's project token. An explicit `GH_TOKEN`/`GITHUB_TOKEN` is passed through, and `SHIPOPS_GH=gate|own` forces either. VMs without a stored login use the gate's token as before.
- sync-context writes the `Host shipops-gate` entry on a VM that lacks it (sdk-forge could not reach the gate), and an unchecked ssh that fails without output now reports `[exit N] <error>` instead of an empty "no answer".

## 0.3.31 (15 Dec 2026)

### Added
- Builders can share a machine with a GitHub Actions runner. `busy_file` is the file the runner orchestrator writes while a job runs; ShipOps' next build waits while it exists. `lock_file` is a file ShipOps writes while a build runs and removes when it ends, so the orchestrator holds off. Both work on macOS and Windows.

## 0.3.30 (14 Dec 2026)

### Added
- project.yaml `secrets:` (the app's Vault path `secret/k8s/<cluster>/<app>`):
  - Keys may be written as the app reads them, e.g. `VULTR_API_KEY`. Before, only lower_snake_case was accepted.
  - `generate: hex32` makes ShipOps create 32 random bytes as hex; `urlsafe<N>` is also accepted. `generate: true` stays as before.
- `shipops secrets <project> --adopt --yes`, on the owner's word, takes over the project's own Vault path when it was written by hand. ShipOps records the key names and from then on only adds missing keys there; it never changes or removes existing ones.

With these, a request like "generate a token in Vault" becomes a `secrets:` entry with `generate: hex32`. The owner approves with `run secrets <project> --yes`, and nobody runs openssl.

### From 0.3.29 (never tagged)

### Added
- Test machines: a builder of kind `test` (Settings > Builders) is a VM that is reset to a clean recovery point before and after every job, for clean-install tests. Its settings give `os` and the Prism VM, recovery point and login (Vault refs).
  - A project target names the machine and a `script:`. Only that file, taken from the ref, runs as the runner, using the usual detached Windows/macOS job.
  - When a `lock_users` account (e.g. the owner's RDP user) is logged in, the next job waits.
  - If a reset fails, the machine goes out of service: no job runs on it again, and a request goes to the owner. `shipops builder <name> ok --yes` puts it back.

## 0.3.28 (14 Dec 2026)

### Fixed
- Publish also carries over the newest release tag when the published commit is a later one but only left-out paths changed since the tag (e.g. a `project.yaml`-only commit after `release`). The public copy is then identical to that release, and its release workflow runs. Running publish again on an unchanged copy adds the missing tag.

## 0.3.27 (14 Dec 2026)

### Added
- `shipops infra apply <repo> <PR> [<stack> "<summary>"]` applies a merged infra PR.
  - It checks that the PR is merged and reads its `hack/apply-reviewed <stack> "<N to add, N to change, N to destroy>"` lines.
  - The owner approves in chat: the steward runs `--yes` only on the owner's `run`.
  - For each stack, in the order the PR lists them, it starts the Job that the GitOps repo pins in `platform/core/iac/infra-apply.yaml`. That Job applies only when the plan matches the approved summary exactly. ShipOps never holds the apply credentials.
  - It reports each Job's last log line, stops at the first failure, and records the PR as applied when every stack succeeds.
- New Settings section "Infra applies": `operator.infra_apply_image` (the image with its digest) and `operator.infra_apply_cluster` (empty means the cluster ShipOps runs in, with its own ServiceAccount).

## 0.3.26 (14 Dec 2026)

### Added
- `shipops doctor` (and the Settings health list) checks that ShipOps' Vault login can read the `needs.secrets.allowed` paths. When it can't, the fix names the exact policy rule, e.g. `path "secret/data/k8s/edge/*" { capabilities = ["read"] }`, so a missing permission shows up before an approval fails.

### Fixed
- An owner's `run <command>` now counts at up to 300 characters, e.g. a `settings set` with a list value. Before, any message over 80 characters was ignored, so the gate kept asking for a word the owner had already sent. `merge`, `release` and `publish` keep the 80-character limit.

## 0.3.25 (14 Dec 2026)

### Fixed
- `needs.secrets`: ShipOps now reads the allowed Vault paths with its own login (the AppRole). Before, it looked for a separate Vault token that isn't set, so the copy failed with "no Vault token". ShipOps' Vault policy must allow reading those paths.

## 0.3.24 (14 Dec 2026)

### Added
- `needs.secrets` in project.yaml copies Vault values to the project VM, e.g. a cloud API key for test servers: `secrets: [{vault: <path>, key: <NAME>, as: <ENV_NAME>}]`.
  - The values land in `~/.config/shipops/secrets.env` (0600) on the VM.
  - Only paths under the new setting `needs.secrets.allowed` (Settings > Needs) can be used; `{project}` stands for the project's name, e.g. `k8s/edge/{project}`.
  - Each new set waits for the owner's approval on the dashboard, a new `approve` step that works like downtime approval but doesn't stop the VM.
  - After approval, ShipOps delivers the values again whenever it re-plans and a value has changed in Vault. Removing the entry deletes the file.
  - Values are never logged or audited: only names, and fingerprints to detect changes.

## 0.3.23 (14 Dec 2026)

### Fixed
- When a request is handed over, the handler is told. A handler that is a ShipOps project (e.g. the steward) gets the request in its VM inbox, and an idle agent is woken, with what to do: take it and finish it, or pass it on at once saying why. The same happens on `request-pass`. Before this, handovers were silent, so requests sat with each handler until they timed out and landed with the owner. The audit records whether the handler was told.

## 0.3.22 (13 Dec 2026)

### Added
- Publish carries release tags over. When the published commit has a `vX.Y.Z` tag in the private repo (from `shipops release`), publish puts the same tag on the public copy's new main. The public repo's own tag-triggered workflows then run there (GitHub releases, installer downloads). Running publish again adds the tag when the copy already matches. A tag that already exists on the public copy is never moved.
- A project can set its own publish settings in project.yaml: `publish: {name, account, exclude}`. `name` is the public repo's name, `account` must be one of the owner's accounts, and `exclude` lists paths left out of the public copy. Nobody has to edit Settings for this anymore. Settings `publish.projects` still takes priority for each key, and exclusions from both are combined.
- The publish exclusions also apply to `shipops scan` and to the merge check, and the agent guide documents the `publish:` block.
- `shipops settings show [key]` and `shipops settings set <key> <value> [--yes]` (`--clear` to empty it): the Settings page's fields from the command line, checked the same way as the page. A key one level under a per-project YAML field (e.g. `publish.projects.satmux`) changes only that entry. Without `--yes` it shows the current and new value. The steward may run it; `--yes` needs the owner's `run <command>`. Fields that decide who may run what (operator access, steward) are changed on the page only.

### Fixed
- `shipops merge` can merge a project's publish PR in its public copy (e.g. `merge satmux-go 2 <sha>`, or `quinneydavid/satmux-go`). The gate reaches the repo through the owner's public account. Only `shipops-publish/...` branches merge there, with the same checks as any other merge (the owner's word, green CI, an unchanged head).
- Settings > Requests has fields for the handler settings from 0.3.21: handlers in turn, minutes before the next handler, minutes before the owner.
- With the steward as a handler, `shipops requests` and the overview no longer describe it as an extra that "can take ShipOps changes too".

## 0.3.21 (13 Dec 2026)

### Changed
- Requests go to handlers in turn (Settings > Requests `handlers`, e.g. the steward, then a lab bot): an open request moves to the next handler after `requests.handover_minutes` (30) untaken, or at once when its handler has shown no sign of life for 6 h; after the last handler it waits for the owner once `requests.owner_after_minutes` (120) have passed since it was filed. Without `handlers`, nothing changes.
- New state `waiting-owner` (`shipops request-wait <id> --note "what the owner must do"`): never goes back to open, shows under Needs you and in the overview.
- `shipops request-pass <id> --note "why"`: a handler that can't do a request hands it to the next handler, or the owner. It is never closed for that.
- `shipops requests --for owner [--json]`: only what waits for the owner, for a notification script.
- The operator door allows `request-pass`, `request-wait` and `needs` by default (also `request-pass` / `request-wait` for the steward).
- Operator notes: `shipops note <kind>:<name> "<fact>"`, `shipops notes [topic]`, `shipops note-rm <id>`. Facts a request handler learned about a builder, host or service, kept by ShipOps. `shipops requests -v` shows the notes for the topics each request mentions, so every handler starts from the same facts instead of its own memory. Secret values are refused. Allowed through the operator door and for the steward.
- The operator door names the operator (`gate-cli:<label>`) on what it does: requests taken, passed or noted through it no longer show as a generic "operator".
- Requests now say who handles them. When Settings > Requests has no name, the operator is shown by the name it acts under (e.g. "opsbot (the lab operator)").
- New setting `requests.operator_about`: where the operator runs and what it can do. Project agents see it when they file a request and in `shipops requests`, and it shows in the overview.
- `shipops requests` and the overview also say that the steward can take ShipOps changes but cannot reach other machines.

- The steward VM can be the operator: set `requests.operator_name` to the steward project's name. Its own actions then count as the operator being active.

### Added
- New command `shipops builder <name> status|logs|restart` manages a shared builder's GitHub Actions runner over ShipOps' builder key. Status and logs run at once. Restart needs `--yes`, which the steward runs only on the owner's `run`. The per-builder setting `runner: {dir, status, logs, restart}` overrides the defaults (`svc.sh` on macOS, the `actions.runner.*` service on Windows).

### Fixed
- The steward's request notes no longer count as the operator being active, so "last seen" is the operator's own.
- Windows builders: a build could never start for a builder user that isn't an administrator ("start failed:"), because WMI refuses a non-admin who logged in over SSH. ShipOps now starts the job as a one-off task in the builder user's desktop session, so the build can also open app windows. The builder user must be logged in at the console (autologon); if not, the build fails at once and says so.

## 0.3.20 (12 Dec 2026)

### Added
- `shipops scan` on a project VM runs the publish scans on the repo's files: secrets, private IPs, `*.lan` names and `publish.forbidden` patterns. It lists the file and line of each finding, grouped by how to fix it.
- Merge gate: for a project that is public, has a public copy or has a `publish.projects` entry, `shipops merge` refuses a PR whose added lines contain an internal name. Lines already on main are not checked.
- The agent guide for public repos now says where real addresses belong, which placeholder addresses to use in tests and docs, and to run `shipops scan` before opening a PR.
- Publish: per-project settings `publish.projects.<name>` (`to: account[/repo]`, `exclude: [paths]`), on Settings > Publishing. `--to` still wins.

### Fixed
- Publish: the internal-name scan honours the repo's own `.gitleaks.toml` allowlists (paths + regexes), as gitleaks does.

## 0.3.19 (12 Dec 2026)

### Changed
- `shipops request` now checks a request before filing it. When project.yaml `needs:` covers the ask (KVM, vCPU,
  memory, disk, storage, routes, network paths, or a service another project provides), it refuses and prints the
  `needs:` line to add with that need's current status, for example "vm.kvm: waiting for the owner's approval on the
  dashboard". A request for access to another project's repository is refused and points to `needs.provides` and
  `needs.integrations`.
- Asking for the same thing again adds a note to the matching request instead of creating a new one. This applies to
  an open request or one updated in the last 7 days; a closed one is reopened.
- Project agents can push changes to `.github/workflows` again: the GitHub token a project VM gets now includes the
  workflows permission.

### Fixed
- After `shipops apply --yes --allow-downtime` or an approval on the dashboard, the steps that were applied no longer
  show as waiting on the owner until the next background check.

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
