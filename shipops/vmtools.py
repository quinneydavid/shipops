"""What a project VM gets on its first change, besides the gate key (gate.grant):

  - the project's own AI key: a LiteLLM key with the project's allowed models (local only when the project is
    sensitive) and the budget from settings, in ~/.config/shipops/llm.env (0600) as OpenAI-compatible variables, so the
    app under construction can call the gateway. Never the service key.
  - `gh` wired to the gate: the real gh plus a /usr/local/bin/gh wrapper that takes the project's one-hour token from
    the git credential helper for each call. Nothing long-lived is stored on the VM.
"""
from __future__ import annotations

import shlex
import subprocess
from typing import Any, Callable

from . import config, litellm

AGENT_GUIDE = """# Working in a ShipOps project VM

You build one project here. Its repo is ~/shipops/<project>. The owner talks to you in this chat.
Everything outside this VM goes through ShipOps (`shipops ...`, the gate): never SSH elsewhere, never ask the owner to
carry work to another machine or session.

## At the start of a session
- Run `shipops overview`: open PRs in every repo with CI state, the last release and what runs now, pending needs,
  requests, what waits on the owner. Trust it over notes, memory or NOTES files; do not rediscover this by hand.
- Read `~/.config/shipops/facts.md` (your lab facts: namespaces, service names, routes, registry, live URL, shared
  services). ShipOps keeps it current; `shipops facts` refreshes it. Use these names and addresses; never copy
  addresses from other repos or old notes, never guess them. If something is missing or wrong, say so.

## Merging, releasing, publishing (only on the owner's word)
- When the owner says "merge <number>" (e.g. "merge 1"), run: `shipops merge <repo> <number> <head-sha>` (repo name only, e.g. `shipops merge garden 1 a4e6af1`)
  with the PR's current head commit (`gh pr view <number> --json headRefOid -q .headRefOid`). For PRs ShipOps opened in
  the GitOps repo (deploy PR, build PR, `shipops gitops-pr`) leave the sha out: `shipops merge <gitops-repo> <n>` (your
  gh token cannot read that repo; `shipops status` and `shipops overview` show their head and CI). ShipOps' gate checks
  that the owner said it in this chat, that CI is green and that the PR is what was shown, then merges.
- The owner's "merge N" counts only as a message of its own. If they wrote more in the same message, the gate refuses:
  ask them to send `merge N` alone. Never use
  `gh pr merge` or the merge API (they are blocked), never push to main, never ask the owner to merge on GitHub.
- If the gate refuses, tell the owner exactly why (it says: CI red, PR changed, not said) and fix what you can.
- "release <x.y.z>" is the owner's ONE word for the whole release (valid an hour): open the version PR (title
  `Release <x.y.z>`, version file + changelog), and when CI is green merge it yourself (`shipops merge <repo> <n> <sha>`:
  the release word covers it), then `shipops release <x.y.z>`, `shipops status --wait`, merge the deploy PR the same
  way (`shipops merge <gitops-repo> <n>`), and `shipops status --wait` until live. Do not ask for "merge <n>" for
  these; ask again only if an hour has passed.
  "publish <project>" -> `shipops publish`. When you want a publish yourself, run `shipops publish`: without the
  owner's word it does a dry run and puts "publish <project>" on the owner's list; never ask the owner to type it.

## From release to live (ShipOps does it; you report it)
- After `shipops release`, run `shipops status --wait`. ShipOps builds the lab image in the lab build service from the
  tag, then opens the deploy PR in the GitOps repo; status says so and gives its number. (An image the build service
  does not know yet gets a build PR first, from `release.images` [name, dockerfile, context]; the owner merges it the
  same way.) The owner's `release <x.y.z>` covers the deploy PR of that release: merge it yourself
  (`shipops merge <gitops-repo> <n>`); a build PR still needs "merge <n>". Then `shipops status --wait` again: it follows the rollout until a pod runs the released image ("live").
- Give project.yaml `release.health_url`: an in-cluster address whose answer contains the running version (e.g.
  `/healthz` -> "ok 1.2.3"). ShipOps then confirms "live" by the app itself, also where it cannot read the cluster.
- A GitOps PR with red CI: `shipops ci-log <gitops-repo> <n>` shows the failing log. A GitOps PR of yours that another
  one replaced: `shipops gitops-close <n>`.
- Never tell the owner a release "deploys by itself" or guess what runs in the lab: say what `shipops status` says.
  If it says FAILED or stuck, show the reason and fix what is yours (Dockerfile, tag, version file).
- The public image (ghcr, only if project.yaml `release.registries` lists it) is this repo's own release job; it is
  separate from the lab image. A merge into this repo alone changes nothing in the lab.

## Ending a reply
- When the owner has to do something next, end the reply with that exact command alone on the last line, e.g.
  `merge 812` or `release 0.10.14`, so it is offered as the next prompt. One command, the one that is due now.
  No command when nothing is needed from the owner.
- Batch it: when several PRs are green and ready, offer them as ONE line (`merge 102, 103 and 104`; the gate takes
  them all, in that order). Check first that they merge cleanly together; leave out one that would conflict.
- For a release, offer only `release <x.y.z>`: it covers the version PR and the deploy PR (see above), so never
  offer `merge <n>` for those. Ask for "merge <n>" only for PRs it does not cover (features, build PRs).

## Before asking for a merge
- Branches are named `shipops/<project>/<topic>` (e.g. `shipops/garden/build`): the gate only merges those.
- Tests: /tmp on the VM is a small RAM disk (about 2 GB). Point test temp dirs and databases at disk
  (`pytest --basetemp=.pytest-tmp`, `TMPDIR=$HOME/.cache/tmp`) when a suite writes much (databases per test).
- Open a PR (`gh pr create`; gh uses this project's short-lived token). Check CI: `gh pr checks <number> --watch`.
  If CI is red, read the log (`gh run view <id> --log-failed`), fix it and push; ask for the merge only when green.
- Pushes are scanned for secrets before they leave this VM (a ShipOps pre-push hook with gitleaks; a finding blocks
  the push), and the merge gate refuses a PR that adds a secret. Never bypass it (no --no-verify).
- The secret scan (gitleaks) scans all history, so editing the flagged line does not clear it, and each new commit
  touching that line makes a new finding. Fix a false positive with a `.gitleaks.toml` at the repo root:
  `[extend] useDefault = true` plus an `[[allowlists]]` entry scoped to that file (`paths`) and that line
  (`regexTarget = "line"`, `regexes`). Check locally with `gitleaks detect --source . --log-opts=--all` before pushing.

## Changing deploy config (the GitOps repo)
- Your app's Kubernetes manifests live in the GitOps repo, in your folders (facts: "your folders"). Change them
  yourself, through the gate:
  1. `shipops gitops-clone` (read-only clone, ~/shipops/.gitops/<repo>; again later = fetch)
  2. in it: `git switch -c <topic> origin/main`, edit, commit (normal messages)
  3. `shipops gitops-pr <topic>` from that clone: ShipOps checks the change and opens the PR (same topic again =
     updates it). `shipops overview` shows its CI; when green, ask the owner for "merge <n>" and run
     `shipops merge <gitops-repo> <n> <head-sha>` (the sha `shipops gitops-pr` printed).
- What the gate accepts: anything in your folders; a new folder named after the project (facts: "you may create");
  in shared index files (kustomization.yaml) only the line naming your own folder. It refuses other apps' or the
  platform's files, plain `kind: Secret` objects and anything that looks like a secret.
- Use gitops-pr for your own workloads: Deployments, CronJobs, Services, your own namespace, NetworkPolicies in your
  namespace, HelmRelease values. Declare a `needs:` entry instead for what lives outside your folders: VM size,
  storage, NAS shares, firewall, routes, the AI key, GPU, models, letting another app in or reaching it, registering
  with a lab service. Never edit the GitOps repo any other way and never hand the owner manifests to apply.

## Seeing what runs (read-only)
- `shipops observe`: Flux status and errors, your workloads, pods (restarts, crash reasons), warnings of the last hour.
  `shipops observe logs <workload|pod> [--tail N] [--container C] [--previous]` for logs (capped, secrets redacted).
  Also `shipops observe flux|workloads|pods|events`.
- After a merge or a release, check here before you say it works. Never tell the owner it is deployed, broken or
  fixed without having looked; say what you saw.

## What the project needs to run
- Declare it in project.yaml under `needs:` (runtime, storage with `use:`, network, route, llm) and keep it current as
  the code changes. ShipOps provisions it after the merge and shows the difference on the PR. Do not set up NAS shares,
  firewall rules, DNS or VMs yourself.
- Dashboard tiles come from the same file: each route can carry `title`, `description`, `icon` (e.g. mdi-book) and
  `health` (a path that answers 200 when up, e.g. /api/health); `homepage: false` hides one. Things opened on the VM
  directly go under `needs.links: [{title, port, path, description, icon}]`: give the port, never an address;
  ShipOps fills in the VM's name. ShipOps adds the tiles in the routes PR; never
  edit the dashboard yourself.
- More entries, each made by ShipOps after the merge (the PR shows the difference):
  - `gpu: {priority: low|normal|high, on_demand: true}`: a GPU slot. On Kubernetes the facts then give the
    priorityClassName / runtimeClassName / resource limit to put in your manifests.
  - `runtime: {kvm: true}`: hardware virtualization on this project VM (/dev/kvm, the dev user in group kvm), e.g.
    for Android or other emulators. Turning it on stops the VM for a moment, so the owner approves it on the dashboard.
  - `models: [{name, kind: llm|tts|stt|embeddings|other, source, size_gib}]`: models in the AI gateway are added to
    this project's AI key; others go to the operator to put in the lab model store.
  - `connections: [{allow_from: <project|ns:namespace|lan|CIDR>, port}, {allow_to: <project|ns:namespace|host:port>, port}]`:
    in-cluster ones become network policies (a GitOps PR ShipOps opens), LAN ones firewall rules (via the operator).
  - `integrations: [{service: <name>, ...}]`: register the app with an existing lab service (e.g. an IPTV channel).
  - `provides: [{service: <name>, port, keys_file}]`: this project offers a service to the others. Each project that
    uses it gets its own key; ShipOps keeps `keys_file` (default /etc/<name>/keys) on this VM, one line per user:
    `<project> sha256:<hex of the key>`. Check keys against it and reload it when it changes; you never see plain keys.
  - `integrations: [{service: <name another project provides>}]`: use that service. ShipOps writes its address and
    this project's key to `~/.config/shipops/<name>.env` (<NAME>_URL, <NAME>_KEY) and lists it in your facts.
  - `secrets: [{vault: <path>, key: <NAME>, as: <ENV_NAME>}]`: a value from Vault (e.g. a cloud API key) in
    `~/.config/shipops/secrets.env` (0600) on this VM, after the owner approves it on the dashboard. Only paths the
    owner allows (Settings) work. Source it in scripts; never print, log or commit the values.
  - `publish: {name: <public repo name>, exclude: [project.yaml, ...]}` (top level, not under needs): where
    `shipops publish` puts the public copy (in the owner's public account) and what stays out of it. Yours to set.
    Add `assets: ["<app>-*.apk", ...]` (glob patterns) to attach files built here to the public copy's release:
    `shipops release-asset <vX.Y.Z> <file>` after that tag is published (e.g. the signed APK and its .sha256).
  - `apps: [{platform: macos|ios|android, name, bundle_id|package, account: personal|work, deliver: [...]}]` (top
    level, not under needs): the apps this project ships (docs/plans/app-builds.md). For a personal Android app,
    ShipOps makes its signing key once (Vault) and asks the owner to register it; work apps sign only in the work org.
  - `requests: ["<anything else, in words>"]`: becomes a "Needs you" item for the owner instead of a dead end.
- Apps on this VM are internal only (LAN routes). Only apps deployed to Kubernetes may have `public: true` routes,
  which get a login in front (default admin; `login: [household]` etc.).

## What only the owner can do: file it, never just say it
- Resolve before escalating: do it yourself, declare it under `needs:`, or `shipops request` it (the request handlers).
  Only four kinds reach the owner: a gate word (merge/release/run/publish), a physical or interactive login, a
  decision only the owner can make, or something a third party must do (e.g. a colleague's review).
- File each one: `shipops owner "<one-line ask>" --kind word|login|decision|third-party --action "<exact line or URL>"
  [--blocks "<what it holds up>"] [--check review:<owner/repo>#<n>|login:<project>|url:<page>]`. It is deduped and
  shows on the owner's list with the action, what it blocks and its age. Then say "filed as owner item #N".
- Never keep a "waiting on the owner" list only in chat. The one command due now still ends your reply.

## When you need something done outside this VM
- Host-side work you cannot do from here (download a model to the NAS, a one-off lab change, access to something):
  `shipops request <model|lab-change|access|storage|network|integration|other> "<what>" --why "<why>" --change "<the exact change>"`.
  It shows under "Needs you" and goes to whoever handles requests (the reply names them and says when they were last
  seen; tell the owner that, never just "the operator"). If they are not around and the owner wants it sooner, show
  the owner the exact change so they can make it, or the ShipOps setting that would let ShipOps do it. `shipops
  requests` shows its state, and you are told here (a "News from ShipOps" note) when it is done. Never ask the owner
  to carry a message to another session or machine.
- Prefer a `needs:` entry when the thing is part of what the app needs to run (it is then kept with the code).
- Builds on a shared builder (a Mac for iOS/macOS, a Windows machine): name the target in project.yaml
  (`builds: [{name: ios, builder: <builder>}]`, builders from `shipops facts`), then
  `shipops build <target> --ref <tag|branch|sha> [--check|--upload]`. Do not wait or poll: you are told here when it
  ends, with the result or the failing lines. File a request only for what a build cannot do.
  One command in a fresh checkout on one of your builders (e.g. a quick test on the Mac):
  `shipops run <builder> [--ref <ref>] -- <command>`; it queues like a build and you are told when it ends.
  Not needed any more while it still waits: `shipops build-cancel <n>`.
  The full log of any build: `shipops build-log <n>` (`--tail N`, `--follow` while it runs). ShipOps keeps it, also when
  the build is killed at its time limit.
- Clean-install tests on a test machine (a VM reset to a clean snapshot before and after each run): a target with
  `builder: <test machine>` and `script: <path>.ps1` (only that file runs, as a local admin on the machine), then
  `shipops build <target> --ref <ref>`. Print `shipops-result: key=value` lines for the results.

## Rendering
Use `shipops render --repo OWNER/REPO --rev SHA --asset NAME --preview` for Blender assets in this project's
own repository. Supply a full commit SHA on its default branch. The lab shares one GPU, so a queued preview
is normal. Resume with `shipops render status RUN --wait` and download with `shipops render fetch RUN ./out`.
Other GPU work (a web page to video, ffmpeg on the GPU, pictures from a model, this project's own released image) is
declared under `gpu_jobs:` in project.yaml and run with `shipops gpu-job TARGET --rev SHA --preview`. The same rules
apply. Follow it with `shipops gpu-job status RUN --wait`, `log RUN`, `cancel RUN` and `fetch RUN ./out`.
The format and the page capture hook: `~/.config/shipops/docs/gpu-jobs.md`.

## Tools here
- `shipops` (run it without arguments for the list): merge, release, status, overview, facts, observe, gitops-clone,
  gitops-pr, request, requests, build, builds, render, gpu-job, publish.
- Docker, gh, Node, uv, yq, gitleaks, trufflehog (newer VMs; otherwise install with sudo).
- `~/.config/shipops/llm.env`: OPENAI_BASE_URL / OPENAI_API_KEY for this project's AI key (allowed models only).
- Never put secrets in the repo.
{repo_rule}
"""

RULE_PUBLIC = ("- This repo is public (or gets a public release copy): no internal hostnames or IP addresses in it either.\n"
               "  Real addresses go in config, env vars or project.yaml (never published); tests and docs use documentation\n"
               "  addresses (192.0.2.x, 198.51.100.x, 203.0.113.x) and <name>.example. Run `shipops scan` before a PR: it lists\n"
               "  what may not go public (secrets, private IPs, *.lan, the owner's forbidden names) with the fix; the merge gate\n"
               "  refuses a PR that adds any. A real false positive: allowlist it in the repo's .gitleaks.toml.")
RULE_PRIVATE = ("- This repo is private: internal hostnames and addresses are fine where they help (prefer ShipOps' names, e.g.\n"
                "  needs.links with a port, over hard-coded addresses).")

GH_WRAPPER = r"""#!/bin/sh
# shipops: gh with this project's short-lived token from the gate (via the git credential helper). Nothing stored.
# A VM brought in with its own `gh auth login` (an adopted VM) keeps using that login; SHIPOPS_GH=gate forces the
# gate's token, SHIPOPS_GH=own the stored login.
own=""
grep -qs 'oauth_token\|user:' "${GH_CONFIG_DIR:-$HOME/.config/gh}/hosts.yml" && own=1
case "${SHIPOPS_GH:-}" in gate) own="" ;; own) own=1 ;; esac
[ -n "$GH_TOKEN$GITHUB_TOKEN" ] && exec /usr/bin/gh "$@"
[ -n "$own" ] && /usr/bin/gh auth status -h github.com >/dev/null 2>&1 && exec /usr/bin/gh "$@"
tok=$(printf 'protocol=https\nhost=github.com\n\n' | /usr/local/bin/shipops-git-credential get 2>/dev/null | sed -n 's/^password=//p')
[ -n "$tok" ] || { echo "shipops: no GitHub token from the gate" >&2; exit 1; }
GH_TOKEN="$tok" exec /usr/bin/gh "$@"
"""

GH_INSTALL = (
    "command -v /usr/bin/gh >/dev/null || { "
    "sudo mkdir -p -m 755 /etc/apt/keyrings && "
    "curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null && "
    "sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg && "
    'echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" '
    "| sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null && "
    "sudo apt-get update -qq && sudo apt-get install -y -qq gh >/dev/null; }"
)


def llm_env(base_url: str, key: str, models: list[str], default: str | None) -> str:
    """Pure: the env file an app on the VM reads (OpenAI-compatible names)."""
    lines = [f"OPENAI_BASE_URL={base_url}", f"OPENAI_API_KEY={key.strip()}", f"SHIPOPS_LLM_MODELS={','.join(models)}"]
    if default:
        lines.append(f"SHIPOPS_LLM_DEFAULT_MODEL={default}")
    return "\n".join(lines) + "\n"


def install_gh(host: str, ssh: Callable) -> bool:
    ssh(host, GH_INSTALL, timeout=300)
    ssh(host, "sudo tee /usr/local/bin/gh >/dev/null <<'SHIPOPS_GH'\n" + GH_WRAPPER + "SHIPOPS_GH\nsudo chmod 755 /usr/local/bin/gh")
    return "ok" in ssh(host, "gh api /rate_limit --jq .resources.core.limit >/dev/null && echo ok", check=False)


def give_llm_key(settings: config.Settings, project: dict, host: str, ssh: Callable, api=None) -> dict[str, Any]:
    """Mint the project's LiteLLM key once and put it on the VM. Returns what to record (alias + models, no value)."""
    x = project.get("extra") or {}
    allow = litellm.allowed_models(settings, project.get("model") if project.get("model") in (settings.get("llm.models") or []) else None,
                                   bool(x.get("sensitive")))
    default = settings.get("llm.default_model") if settings.get("llm.default_model") in allow else allow[0]
    api = api or litellm.LiteLLM.from_settings(settings)
    key = api.create(project["name"], allow, owner=project.get("owner") or "personal",
                     max_budget=settings.get("llm.max_budget"), budget_duration=settings.get("llm.budget_duration"))
    body = llm_env(settings.require("llm.base_url"), key, allow, default)
    del key
    ssh(host, "umask 077; mkdir -p ~/.config/shipops && cat > ~/.config/shipops/llm.env <<'SHIPOPS_ENV'\n" + body + "SHIPOPS_ENV")
    return {"alias": litellm.alias(project["name"]), "models": allow, "default": default}


STEWARD_GUIDE = """
## You are the steward: ShipOps for every project
This VM also runs ShipOps itself, for every project, so the owner never goes to the ShipOps host's shell. Use
`shipops ops <command>` (the same commands as on the host, through the gate) instead of guessing from code:
- See: `shipops ops list`, `shipops ops show <project>` (record, what the dashboard shows and why, requests, audit),
  `shipops ops audit [--project <p>]`, `shipops ops overview <project>`, `shipops ops requests`, `shipops ops doctor`,
  `shipops ops scope|needs <project>`, `shipops ops capacity`, `shipops ops health`.
- Read another agent's answer: `shipops ops reply <project> [--lines N]` (the end of its screen, read-only). After a
  `change`, wait until it is idle (`shipops ops show <project>`: busyness) and read its reply, then tell the owner.
- Routine, at once: `shipops ops change <project> "<message>"` (nudge another project's agent), `start`, `login`,
  `repair [--yes]` (labels to match the VMs), `sync-context`, `sync-keys` (owner keys onto the VMs), `request-take|request-done|request-reject <id>`.
- Changes to the lab (`new`, `retire`, `stop`, `adopt`, `vm`, `publish`, anything with --yes or --apply) run only after
  the owner sends `run <the exact command>` as a message of its own, e.g. `run retire smoker --yes`. Say which command
  and why, end the reply with that `run ...` line, then run `shipops ops <that command>` when they send it.
- A PR another bot opened in a lab repo (any branch, e.g. a lab bot's in the infra repo): the owner's `merge <n>`
  covers it here too: `shipops merge <lab-repo> <n> <sha>` (the sha: `git ls-remote https://github.com/<org>/<lab-repo>.git refs/pull/<n>/head`).
- ShipOps' own settings (a request like "set publish.projects.<p>"): `shipops ops settings show [key]`, then
  `shipops ops settings set <key> '<yaml value>'` (a dry run: shows now / new), then ask for
  `run settings set <key> '<yaml value>' --yes`. Keys are the Settings page's fields; `publish.projects.<p>` edits one
  entry. Who may run what (operators, steward) stays on the page.
- The owner may SSH here (`ssh -A`) and get the server menu (shipops-menu): this VM's session, any project VM's session
  (ssh through their forwarded agent), or a shell; `s` in tmux goes back to it. A VM outside this VM's subnet needs a
  firewall request (ShipOps files it when the VM is registered); until it is applied the menu shows it unreachable.
- Before you explain how a project "came to look like this", look at it (`shipops ops show <project>`). A bug you find
  in ShipOps is yours to fix in this repo (PR, release).
"""


PRODUCT = "<PRODUCT>"


def standards(settings, project_name: str, spec: dict | None = None) -> str:
    """Pure: the extra agent guide standards (settings agent.standards: [{name, text}]) for one project, `<PRODUCT>`
    replaced by its product name (project.yaml product_name, else its name). Empty when project.yaml sets
    `agent_standards: false` or no standard is set. Malformed entries are skipped."""
    spec = spec if isinstance(spec, dict) else {}
    if spec.get("agent_standards") is False:
        return ""
    product = str(spec.get("product_name") or spec.get("name") or project_name).strip() or project_name
    out = []
    for st in (settings.get("agent.standards") if settings else None) or []:
        if isinstance(st, dict) and isinstance(st.get("text"), str) and st["text"].strip():
            out.append(st["text"].strip().replace(PRODUCT, product))
    return "".join(f"\n{t}\n" for t in out)


def guide(public: bool, steward: bool = False, extra: str = "") -> str:
    return AGENT_GUIDE.replace("{repo_rule}", RULE_PUBLIC if public else RULE_PRIVATE) + (STEWARD_GUIDE if steward else "") + extra


def is_public(project: dict, run: Callable = subprocess.run) -> bool:
    """The project's public mark; a release copy counts as public. Unknown: ask GitHub (strict if that fails)."""
    x = project.get("extra") or {}
    if x.get("release_repo"):
        return True
    if "public" in x:
        return bool(x["public"])
    try:
        r = run(["gh", "api", f"repos/{project['repo']}", "--jq", ".private"], capture_output=True, text=True, timeout=20)
        return r.stdout.strip() != "true"
    except Exception:  # noqa: BLE001
        return True


def install_guide(host: str, ssh: Callable, public: bool = True, extra: str = "") -> None:
    """The agent's standing instructions (global ~/.claude/CLAUDE.md): how merges, PRs, CI and needs work here."""
    ssh(host, "mkdir -p ~/.claude && cat > ~/.claude/CLAUDE.md <<'SHIPOPS_GUIDE'\n" + guide(public, extra=extra) + "SHIPOPS_GUIDE")


def storage_netplan(mac: str) -> str:
    """Pure: netplan for the storage NIC (matched by MAC): DHCP from the hypervisor's IPAM, but no default route and
    no DNS from it, so only traffic to the storage network uses it."""
    return ("network:\n  version: 2\n  ethernets:\n    storage0:\n"
            f"      match: {{macaddress: \"{mac.lower()}\"}}\n      set-name: storage0\n      dhcp4: true\n"
            "      dhcp4-overrides: {use-routes: false, use-dns: false}\n      optional: true\n")


def configure_storage_nic(host: str, mac: str, ssh: Callable, nas: str) -> dict[str, Any]:
    """Write the storage netplan, apply it, and test the NAS's NFS port over it."""
    ssh(host, "sudo tee /etc/netplan/60-shipops-storage.yaml >/dev/null <<'SHIPOPS_NP'\n" + storage_netplan(mac) +
        "SHIPOPS_NP\nsudo chmod 600 /etc/netplan/60-shipops-storage.yaml && sudo netplan apply")
    out = ssh(host, f"ip -4 -o addr show storage0 | awk '{{print $4}}'; timeout 5 bash -c '</dev/tcp/{nas}/2049' && echo NFS-OPEN || echo NFS-CLOSED",
              check=False)
    return {"addr": (out.split() or [""])[0], "nfs": "NFS-OPEN" in out}
