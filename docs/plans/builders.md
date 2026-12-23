# Builders and the build queue

Status: plan, 10 Dec 2026. Nothing here is built yet.

## Problem

A project agent that needs a build ShipOps can't run files a request and stops until someone handles it. Over two
weeks, about 70% of one project's requests were the same three jobs: build an image from a tag, run a check build on
the Mac, upload to TestFlight. Every project with an iOS, macOS or Windows app will hit the same wall.

Release to live already builds lab images from a tag (`release.images`, Shipwright). What's missing:

- Builds outside a release: a check build of a branch, or an image built from a tag without a deploy PR.
- Builders that aren't the cluster: a Mac for iOS and macOS, a Windows machine for Windows apps.
- A queue, so two projects never use one builder at the same time.

## Design

### Builders (Settings > Builders)

```yaml
builders:
  mac:
    kind: apple            # apple | windows | linux
    host: 192.0.2.28        # apple and windows: reached over SSH with ShipOps' builder key
    user: ci
    command: ~/ci/shipops-build {repo} {ref} {target} {mode}
    timeout_minutes: 120
  win:
    kind: windows
    host: 192.0.2.40
    user: ci
    command: C:\ci\shipops-build.ps1 {repo} {ref} {target} {mode}
  lab:
    kind: linux            # the build service from release.build (Shipwright); no host, no command
```

- `shipops builder-key` prints ShipOps' builder public key. The owner adds it to the builder account once.
- `{repo}` is the HTTPS clone URL, `{ref}` the commit SHA, `{target}` and `{mode}` come from the request. ShipOps
  checks every value against a strict pattern before it goes into the command.
- For a private repo, ShipOps writes a read-only GitHub token (contents: read, about 1 hour) to a file only that user
  can read. The command finds the path in `SHIPOPS_GIT_TOKEN_FILE`. ShipOps deletes the file when the job ends.

### The builder's side

The command is the owner's script on the builder: clone, build, sign, upload. ShipOps needs only two things from it:

- Exit code 0 for success.
- Result lines on stdout, for example `shipops-result: build=261210.1405` or `shipops-result: url=...`. ShipOps passes
  these to the agent.

ShipOps starts the command detached and checks the log on every tick (5 minutes). The log ends with `exit=<code>`.

- apple: `nohup sh -c` in the builder user's home. Signing that needs the login keychain is the script's job, for
  example a launchd job in the user's GUI session.
- windows: a one-off scheduled task in the builder user's desktop session (`schtasks /create /it`, then `/run`; the
  job deletes the task when it starts). A process started from an OpenSSH session is killed when the session closes,
  and WMI (`Win32_Process Create`) refuses a non-admin who logged in over SSH. The builder user must be logged in at
  the console (autologon), as on the Mac: the job runs in that desktop, so it can open app windows. If nobody is
  logged in, the job fails at once with "the builder user is not logged in at the console".

### Build targets (project.yaml)

```yaml
builds:
  - name: ios              # what the agent asks for
    builder: mac
  - name: windows
    builder: win
  - name: satmuxctl        # linux: a Build of this name in the build service
    builder: lab
```

### Queueing a build (project VM)

```
shipops build <target> --ref <tag|branch|sha> [--check | --upload]
shipops builds                    # this project's jobs and where they are in the queue
```

The gate checks that the target is in project.yaml, resolves the ref to a commit and queues a job. Each builder runs
one job at a time, oldest first. When a job ends, ShipOps writes the result to the project's inbox (state, result
lines, the last 40 log lines on failure) and wakes the agent if it is idle. The agent doesn't wait or poll.

`--check` and `--upload` pass straight through as `{mode}` (default `check`). For linux, a job builds and pushes the
image (tagged with the version for a `vX.Y.Z` tag, otherwise `sha-<12 chars>`), and the result is `image@digest`.

### Screens and alerts

- Builds page: a Build jobs section (queued, running, recent, with duration and why a job failed).
- `/metrics`: `shipops_build_jobs{builder,state}` and the age of the oldest queued job, for a "builder stuck" alert.
- A job that runs past `timeout_minutes` fails with "timed out", and the builder moves to the next job.

## What stays with people

- Setting up each builder machine: account, toolchain, signing identities, the build script. This is done once per
  machine, not once per project.
- Anything that sends something outside the lab beyond what the script does (inviting external testers, store
  submission review). These stay requests.

## Pull requests

1. This plan.
2. Queue and SSH builders: `build_jobs` table, gate `build` and `builds`, VM client, Settings > Builders,
   `builder-key`, apple and windows runners, inbox and wake on finish. Tests cover the queue order, the command
   rendering and the result parsing.
3. Linux builder (BuildRun from the target's Build, like `hack/labbuild`) and the Build jobs section on the Builds
   page, with metrics.

After 2 ships: the agent guide tells agents to use `shipops build` and to file a request only for what it can't do.
