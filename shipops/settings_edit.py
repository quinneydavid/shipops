"""Edits made on the dashboard's Settings page. Pure validation + writing shipops.d/dashboard.yaml.

The owner's shipops.yaml is never rewritten. A section edited on the page replaces that section as a whole (so removing
an owner or account on the page removes it), via the overlay's `_replace` list; other overlays (e.g. github.yaml with
token references) still merge on top. Every save keeps the previous dashboard.yaml in shipops.d/.history/.
No secret values: fields that look like secrets are refused; tokens and keys keep their own flows.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import yaml

from . import config
from .render import IMAGE_PATTERN, LABEL_PATTERN, image_pattern

OWNER_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
ACCOUNT_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")      # GitHub login rules
TONES = ("blue", "violet", "gold", "ok")
DNS_PROVIDERS = ("firewalla-api", "dnsmasq-ssh")
SECRETISH = re.compile(r"(gh[pousr]_|github_pat_|-----BEGIN|AKIA[0-9A-Z]{16}|xox[bap]-)")


TV_SWITCHES = ("tv.collect_quota", "tv.cve_registry")


class EditError(ValueError):
    pass


def github(body: dict) -> dict:
    """Pure: validate the GitHub section from the page; returns the overlay fragment (git.owners, git.accounts,
    git.default_owner). Raises EditError with every problem found."""
    problems: list[str] = []
    accounts_in = body.get("accounts") or []
    owners_in = body.get("owners") or []
    if SECRETISH.search(str(body)):
        raise EditError("that looks like a secret value; tokens and keys are never entered here")
    accounts: dict[str, dict] = {}
    for a in accounts_in:
        name, kind = str(a.get("name", "")).strip(), a.get("kind")
        if not ACCOUNT_RE.match(name):
            problems.append(f"account '{name}': not a valid GitHub name")
        elif name.lower() in {k.lower() for k in accounts}:
            problems.append(f"account '{name}' is listed twice")
        if kind not in ("org", "user"):
            problems.append(f"account '{name}': kind must be organization or personal account")
        accounts[name] = {"kind": kind}
        if kind == "org":
            access = a.get("access") or "app"
            if access not in ("app", "token"):
                problems.append(f"account '{name}': access must be the ShipOps App or your token")
            if access == "token":
                accounts[name]["access"] = "token"
    owners: dict[str, dict] = {}
    for o in owners_in:
        name = str(o.get("name", "")).strip()
        if not OWNER_RE.match(name):
            problems.append(f"owner '{name}': lowercase letters, digits and '-' (up to 31)")
        elif name in owners:
            problems.append(f"owner '{name}' is listed twice")
        entry: dict[str, Any] = {}
        for vis in ("private", "public"):
            picked = [str(x) for x in o.get(vis) or []]
            unknown = [x for x in picked if x not in accounts]
            if unknown:
                problems.append(f"owner '{name}' {vis}: unknown account {', '.join(unknown)}")
            default = o.get(f"{vis}_default")
            if picked and default not in picked:
                default = picked[0]
            entry[vis] = ([default] + [x for x in picked if x != default]) if picked else []   # first = default
        if not entry["private"] and not entry["public"]:
            problems.append(f"owner '{name}': pick at least one account")
        label = str(o.get("label") or "").strip()[:40]
        if label:
            entry["label"] = label
        if o.get("tone"):
            if o["tone"] not in TONES:
                problems.append(f"owner '{name}': colour must be one of {', '.join(TONES)}")
            entry["tone"] = o["tone"]
        owners[name] = entry
    if not owners:
        problems.append("at least one owner")
    default_owner = body.get("default_owner") or (next(iter(owners)) if owners else None)
    if owners and default_owner not in owners:
        problems.append(f"default owner '{default_owner}' is not an owner")
    if problems:
        raise EditError("; ".join(problems))
    return {"git": {"owners": owners, "accounts": accounts, "default_owner": default_owner},
            "_replace": ["git.owners", "git.accounts"]}


def save(settings: config.Settings, fragment: dict) -> Path:
    """Write the fragment into shipops.d/dashboard.yaml (keeping the previous file in .history/) and reload."""
    d = config.overlay_dir(settings.path)
    d.mkdir(mode=0o700, exist_ok=True)
    f = d / "dashboard.yaml"
    cur = (yaml.safe_load(f.read_text()) or {}) if f.exists() else {}
    if f.exists():
        h = d / ".history"
        h.mkdir(mode=0o700, exist_ok=True)
        (h / f"dashboard-{time.strftime('%Y%m%d-%H%M%S')}.yaml").write_text(f.read_text())
    replace = sorted(set(cur.get("_replace") or []) | set(fragment.get("_replace") or []))
    body = {k: v for k, v in fragment.items() if k != "_replace"}
    new = config.deep_merge({k: v for k, v in cur.items() if k != "_replace"}, body)
    for path in fragment.get("_replace") or []:              # a replaced section is exactly what the page sent
        node, src = new, body
        *parents, leaf = path.split(".")
        for p in parents:
            node, src = node.setdefault(p, {}), (src or {}).get(p, {})
        node[leaf] = (src or {}).get(leaf)
    new["_replace"] = replace
    f.write_text("# written by the ShipOps dashboard's Settings page (no secret values)\n" + yaml.safe_dump(new, sort_keys=False))
    f.chmod(0o600)
    return f


# --- the other sections: one schema drives the form, the checks and what is saved ----------------------------------
# type: str | url | path | ref (secret reference, never a value) | list | regexlist | int | number | choice | sizes
# Connection settings (hypervisor endpoint, Vault, secrets store, gate, state) stay file-only: a typo there would cut
# ShipOps off from what it needs to repair itself; the page shows them read-only.
SCHEMA: dict[str, dict] = {
    "render": {"title": "Blender rendering", "fields": [
        {"path": "render.image", "label": "Pinned worker image", "type": "str", "pattern": IMAGE_PATTERN,
         "help": "Use the approved blender-worker image including its registry and SHA-256 digest."},
        {"path": "render.label_prefix", "label": "Job label prefix", "type": "str", "pattern": LABEL_PATTERN,
         "help": "DNS subdomain for job labels, such as render.example"},
        {"path": "render.unmerged_projects", "label": "Projects allowed to render unmerged commits",
         "type": "list", "check": "render_projects", "help": "Leave empty to require the default branch."}]},
    "gpu_jobs": {"title": "GPU jobs", "fields": [
        {"path": "gpu_jobs.media_image", "label": "Pinned media worker image", "type": "str", "pattern": image_pattern("media"),
         "help": "Needed by every kind of GPU job: the approved media-worker image including its registry and SHA-256 digest."},
        {"path": "gpu_jobs.generate_image", "label": "Pinned generate worker image", "type": "str",
         "pattern": image_pattern("generate"), "help": "For the generate kind (pictures and videos from a model)."}]},
    "publish": {"title": "Publishing", "fields": [
        {"path": "publish.forbidden", "label": "Never public (patterns)", "type": "regexlist",
         "help": "Regular expressions that stop a publish when found (private IPs and *.lan are always checked)"},
        {"path": "publish.exclude", "label": "Left out of the public copy", "type": "list", "help": "Paths, e.g. .shipops/"},
        {"path": "publish.gitleaks_config", "label": "gitleaks rules file", "type": "path", "help": "Empty = gitleaks' own rules"},
        {"path": "publish.author", "label": "Author of public commits", "type": "str",
         "pattern": r"[^<>\n]+ <[^<>\s]+@[^<>\s]+>\Z",
         "help": "'Name <email>' (e.g. your GitHub noreply address); empty = ShipOps. Per project: publish.projects.<p>.author"},
        {"path": "publish.projects", "label": "Per project", "type": "yaml",
         "help": "Where one project goes and what it leaves out, e.g. satmux: {to: myaccount/satmux-go, exclude: [project.yaml]}"}]},
    "llm": {"title": "AI models", "fields": [
        {"path": "llm.base_url", "label": "Gateway URL", "type": "url", "help": "OpenAI-compatible gateway, e.g. LiteLLM"},
        {"path": "llm.models", "label": "Models projects may use", "type": "list"},
        {"path": "llm.local_models", "label": "Local models (sensitive projects)", "type": "list", "subset_of": "llm.models"},
        {"path": "llm.default_model", "label": "Default model", "type": "choice", "options_from": "llm.models"},
        {"path": "llm.max_budget", "label": "Budget per project (USD)", "type": "number"},
        {"path": "llm.budget_duration", "label": "Budget period", "type": "str", "pattern": r"^\d+[dhm]$", "help": "e.g. 30d"},
        {"path": "llm.service_key", "label": "Service key", "type": "ref", "secret_name": "LITELLM_SHIPOPS_KEY"},
        {"path": "llm.team_id", "label": "Team id", "type": "str"}]},
    "tv": {"title": "ShipOps TV", "fields": [
        {"path": "tv.collect_quota", "label": "Collect Claude quota windows", "type": "choice",
         "options_from": "_bool", "help": "Opt in for managed Claude VMs on the next sync-context. Custom status lines stay in place."},
        {"path": "tv.model_tiers", "label": "War Room model tiers", "type": "yaml", "check": "tier",
         "help": "Map public model aliases to scout, standard or artillery."},
        {"path": "tv.model_providers", "label": "War Room compute source", "type": "yaml", "check": "provider",
         "help": "Map public aliases to local, claude, openai, gemini or api. Display only. Does not change routing."},
        {"path": "tv.quota_low", "label": "Low quota remaining (%)", "type": "number"},
        {"path": "tv.quota_critical", "label": "Critical quota remaining (%)", "type": "number"},
        {"path": "tv.model", "label": "Caster model", "type": "choice", "options_from": "llm.models"},
        {"path": "tv.llm_key", "label": "Caster key", "type": "ref", "secret_name": "LITELLM_TV_KEY"},
        {"path": "tv.voice.model", "label": "Caster voice model", "type": "str",
         "help": "Text-to-speech model in the gateway; empty = Kokoro (speaches-ai/Kokoro-82M-v1.0-ONNX)"},
        {"path": "tv.voice.rook", "label": "Rook's voice", "type": "str", "help": "Kokoro voice id; empty = am_michael"},
        {"path": "tv.voice.vera", "label": "Vera's voice", "type": "str", "help": "Kokoro voice id; empty = bf_emma"},
        {"path": "tv.voice.machine", "label": "Machine intercept voice", "type": "str",
         "help": "Voice ID for machine dialogue only. Defaults to af_alloy."},
        {"path": "tv.nas_monitor", "label": "Storage monitor", "type": "yaml", "check": "nas_monitor",
         "help": "Pods that test the storage from each node: {namespace, selector, port, metric, clock}. Empty = off."},
        {"path": "tv.local_models", "label": "Local model servers", "type": "yaml", "check": "local_models",
         "help": "Model alias: {url, metric}, the metrics page of the server behind it. Shows whether it is up. Empty = off."},
        {"path": "tv.gpu_monitor", "label": "Graphics card monitor", "type": "yaml", "check": "gpu_monitor",
         "help": "Percent busy per card: {url, metric} or {namespace, selector, port, metric}. Empty = off."},
        {"path": "tv.edge_zones", "label": "Cloudflare zones", "type": "list", "check": "edge_zones",
         "help": "Zone IDs whose blocked requests the War Room counts. Needs the token and the map below. Empty = off."},
        {"path": "tv.edge_token", "label": "Cloudflare analytics token", "type": "ref", "secret_name": "CLOUDFLARE_ANALYTICS_TOKEN",
         "help": "Read-only analytics for those zones, nothing else."},
        {"path": "tv.public_routes", "label": "Public host names", "type": "yaml", "check": "public_routes",
         "help": "Exact public host name: project, approved by the owner. Never shown."},
        {"path": "tv.wazuh", "label": "Wazuh alerts", "type": "yaml", "check": "wazuh",
         "help": "The indexer: {url: https://..., level: 12}. Optional: probes and fence (rule groups or numbers), index, "
                 "ca (file) and server_name for a private certificate. Only counts are read. Empty = off."},
        {"path": "tv.wazuh_credential", "label": "Wazuh reader", "type": "ref", "secret_name": "WAZUH_READER",
         "help": "user:password that may only read the alert index."},
        {"path": "tv.log_counts", "label": "Security events in VictoriaLogs", "type": "yaml", "check": "log_counts",
         "help": "{url, alerts, probes, fence}: one LogsQL filter for each kind you want. Only counts are read. Empty = off."},
        {"path": "tv.log_token", "label": "VictoriaLogs token", "type": "ref", "secret_name": "LOGS_READ_TOKEN",
         "help": "Bearer token of the proxy in front of it; empty = none."},
        {"path": "tv.cve_registry", "label": "Open CVEs from the registry", "type": "choice", "options_from": "_bool",
         "help": "Read Harbor's own scan summaries of released images. Uses the container registry address and credential."},
        {"path": "tv.cve_credential", "label": "Registry scan credential", "type": "ref", "secret_name": "HARBOR_SCAN_READER",
         "help": "user:password that may read artifacts; empty = the container registry credential."},
        {"path": "tv.stream_url", "label": "Stream URL", "type": "str", "help": "Shows the War Room's TV button, e.g. /tv/stream.m3u8"}]},
    "sizes": {"title": "Project VM sizes", "fields": [
        {"path": "hypervisor.sizes", "label": "Sizes", "type": "sizes", "help": "vCPU, memory and disk for s, m, l"}]},
    "image": {"title": "Golden image (every project VM)", "fields": [
        {"path": "image.tools", "label": "Common tools", "type": "list", "options_from": "_image_tools",
         "help": "Installed from their vendors and checked by the smoke test"},
        {"path": "image.packages", "label": "Ubuntu packages", "type": "list", "help": "One per line; empty = ShipOps' default list"}]},
    "needs": {"title": "Where needs go", "fields": [
        {"path": "needs.storage.volumes.fast", "label": "Fast volume (databases, app files, hot data)", "type": "path",
         "help": "e.g. /volume1 (with SSD cache)"},
        {"path": "needs.storage.volumes.bulk", "label": "Bulk volume (large, re-downloadable content)", "type": "path",
         "help": "e.g. /volume2 (more space, slower)"},
        {"path": "needs.route.homepage.file", "label": "Dashboard file (Homepage services list)", "type": "path",
         "help": "In the routes repo, e.g. kubernetes/apps/.../homepage/helmrelease.yaml; the routes PR adds a tile per route. Empty: no tiles"},
        {"path": "needs.route.homepage.group", "label": "Dashboard group for project tiles", "type": "str", "help": "e.g. Projects"},
        {"path": "needs.public.kinds", "label": "Deploy kinds that may be public", "type": "list",
         "help": "Internet routes are refused for other kinds, e.g. k8s (VM apps stay internal)"},
        {"path": "needs.public.default_groups", "label": "Who can log in to a public app by default", "type": "list",
         "help": "Login groups when a public route names none, e.g. admin"},
        {"path": "needs.gpu", "label": "GPU slots", "type": "yaml", "shape": "mapping",
         "help": "priority_classes: {low, normal, high}, runtime_class, resource (default nvidia.com/gpu), note (how on-demand scaling works here)"},
        {"path": "needs.models.gateway", "label": "Models in the AI gateway (besides the chat models)", "type": "list",
         "help": "e.g. embeddings, speech-to-text and text-to-speech models a project's key may be given"},
        {"path": "needs.integrations", "label": "Lab services projects can register with", "type": "yaml", "shape": "mapping",
         "help": "<service>: {note: what the operator does, for: operator|owner}, e.g. iptv, dashboard"}]},
    "backup": {"title": "VM backups", "fields": [
        {"path": "backup.provider", "label": "Backup system", "type": "choice", "options_from": "_backup_providers",
         "help": "Every project VM gets the same policy; a project can opt out with backup: false"},
        {"path": "backup.hycu.url", "label": "HYCU address", "type": "url"},
        {"path": "backup.hycu.api_key", "label": "HYCU API key", "type": "ref", "secret_name": "HYCU_API_KEY",
         "help": "ShipOps' own key from HYCU (Administration > API keys); paste it once, it goes to the secret store"},
        {"path": "backup.hycu.policy", "label": "Policy for every VM", "type": "str", "help": "e.g. Daily-7days"},
        {"path": "backup.hycu.exclude_policy", "label": "Policy for opted-out VMs", "type": "str", "help": "e.g. Exclude"}]},
    "dns": {"title": "DNS names for project VMs", "fields": [
        {"path": "dns.provider", "label": "How names are made", "type": "choice", "options_from": "_dns_providers",
         "help": "firewalla-api: the router names each device after its project and answers <name>.<domain> itself"},
        {"path": "dns.domain", "label": "Domain", "type": "str", "pattern": r"^[a-z0-9][a-z0-9.-]{0,62}$",
         "help": "e.g. lan: a project VM is then <project>.lan"},
        {"path": "dns.firewalla.api_domain", "label": "Firewalla MSP domain", "type": "str",
         "pattern": r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", "help": "e.g. yourname.firewalla.net (MSP portal)"},
        {"path": "dns.firewalla.box", "label": "Firewalla box id", "type": "str", "pattern": r"^[0-9a-f-]{36}$",
         "help": "the box's gid (MSP portal or GET /v2/boxes)"},
        {"path": "dns.firewalla.token", "label": "Firewalla MSP API token", "type": "ref",
         "secret_name": "FIREWALLA_API_KEY", "help": "paste it once, it goes to the secret store"},
        {"path": "dns.host", "label": "DNS server (dnsmasq-ssh only)", "type": "str",
         "help": "user@host whose ShipOps key may only run shipops-dns.sh"}]},
    "builders": {"title": "Builders (shared by all projects)", "fields": [
        {"path": "builders", "label": "Builders", "type": "yaml", "shape": "mapping", "check": "builders",
         "help": "<name>: {kind: apple|windows, host, user, command, timeout_minutes, runner: {dir, status, logs, restart}, busy_file, lock_file}. busy_file = a GitHub runner job is active (builds wait); lock_file = ShipOps writes it while a build runs (the runner orchestrator holds off). runner = its GitHub Actions runner (defaults: svc.sh in ~/actions-runner / the actions.runner.* service; `shipops builder <name> status|logs|restart`). command placeholders: {repo} {ref} "
                 "{refname} {target} {mode}. ShipOps logs in with its builder key (shipops builder-key); one job per "
                 "builder at a time. Projects name targets in project.yaml builds: [{name, builder}]"}]},
    "release": {"title": "Lab builds (release)", "fields": [
        {"path": "release.build.clone_secret", "label": "Clone secret for private repos", "type": "str",
         "pattern": r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$",
         "help": "empty = ShipOps keeps its own (shipops-git-clone: a read-only GitHub App token it renews); or the name of a Secret in the build namespace someone else keeps"},
        {"path": "release.builds_path", "label": "Where Build PRs add builds", "type": "str", "pattern": r"^[A-Za-z0-9._/-]{1,200}$",
         "help": "folder in the GitOps repo with the Builds and their kustomization (default platform/core/build-stack/builds)"},
        {"path": "release.push_secret", "label": "Push secret", "type": "str", "pattern": r"^[a-z0-9.-]{1,253}$",
         "help": "the registry push Secret generated Builds use (default harbor-push)"},
        {"path": "release.label_prefix", "label": "Build Label Prefix", "type": "str",
         "pattern": r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?/$",
         "help": "Prefix for the labels on build runs, ending in a slash. Default: shipops.dev/"}]},
    "gpu": {"title": "GPU slots (needs.gpu)", "fields": [
        {"path": "needs.gpu.priority_classes", "label": "Priority class per level", "type": "yaml", "shape": "mapping",
         "help": "e.g. {low: gpu-low, normal: gpu-normal, high: gpu-high}; set = ShipOps records the slot in the app's facts instead of filing a request"},
        {"path": "needs.gpu.runtime_class", "label": "Runtime class", "type": "str", "pattern": r"^[a-z0-9-]{1,63}$", "help": "e.g. nvidia"},
        {"path": "needs.gpu.resource", "label": "GPU resource name", "type": "str", "pattern": r"^[a-z0-9./-]{1,63}$",
         "help": "default nvidia.com/gpu"},
        {"path": "needs.gpu.note", "label": "Note for agents", "type": "str", "pattern": r"^[^\n]{0,300}$",
         "help": "shown in the facts, e.g. which node and how many slots"},
        {"path": "needs.secrets.allowed", "label": "Vault paths projects may copy to their VM (needs.secrets)", "type": "list",
         "help": "path prefixes, {project} = the project's name, e.g. k8s/edge/{project}. Empty = none. Each new set still needs your approval on the dashboard"}]},
    "requests": {"title": "Requests (host-side work for projects)", "fields": [
        {"path": "requests.operator_name", "label": "Who handles requests", "type": "str", "pattern": r"^[^\n]{0,60}$",
         "help": "shown instead of \"the operator\" on Needs you and to project agents, e.g. the person or the session on the lab host that takes them"},
        {"path": "requests.operator_about", "label": "Where it runs and what it can do", "type": "str", "pattern": r"^[^\n]{0,300}$",
         "help": "shown to project agents with each request, e.g. \"an agent on the ShipOps host: host shell, NAS, firewall, SSH to the Mac and Windows builders\""},
        {"path": "requests.taken_hours", "label": "Back to open after (hours without an update)", "type": "int", "min": 0,
         "help": "a taken request with no request-note or other update goes back to open, so the waiting alert fires again; default 2, 0 = never"},
        {"path": "requests.handlers", "label": "Handlers, in turn", "type": "list",
         "help": "names as they act (the steward project, an operator-door label), first to last, e.g. shipops then labbot; empty = one operator as above"},
        {"path": "requests.handover_minutes", "label": "Next handler after (minutes untaken)", "type": "int", "min": 1,
         "help": "an open request moves to the next handler after this long; a handler with no sign of life for 6 h is skipped at once; default 30"},
        {"path": "requests.owner_after_minutes", "label": "Owner after (minutes since filed)", "type": "int", "min": 1,
         "help": "when no handler has taken it this long after it was filed, it waits for the owner (waiting-owner); default 120"}]},
    "integrations": {"title": "Lab services ShipOps registers apps with", "fields": [
        {"path": "needs.integrations.iptv.provider", "label": "IPTV: who adds channels", "type": "str", "pattern": r"^(dispatcharr|request)$",
         "help": "dispatcharr = ShipOps adds a project's channel itself (needs.integrations: iptv); request = the operator does"},
        {"path": "needs.integrations.iptv.url", "label": "Dispatcharr address (as ShipOps reaches it)", "type": "url",
         "help": "e.g. the in-cluster service, http://dispatcharr.<namespace>.svc.cluster.local:9191"},
        {"path": "needs.integrations.iptv.api_key", "label": "Dispatcharr API key", "type": "ref", "secret_name": "DISPATCHARR_API_KEY",
         "help": "a Dispatcharr admin user for ShipOps > API key; paste it once, it goes to the secret store"},
        {"path": "needs.integrations.iptv.group", "label": "Channel group", "type": "str", "pattern": r"^[^\n]{1,60}$",
         "help": "the Dispatcharr group ShipOps' channels go in (default ShipOps)"},
        {"path": "needs.integrations.iptv.plex.url", "label": "Plex address (optional)", "type": "url",
         "help": "set with the token to enable new channels in Plex Live TV and reload its guide"},
        {"path": "needs.integrations.iptv.plex.token", "label": "Plex token", "type": "ref", "secret_name": "PLEX_TOKEN",
         "help": "an X-Plex-Token of the server owner; paste it once, it goes to the secret store"},
        {"path": "needs.integrations.iptv.plex.tuner_host", "label": "Dispatcharr host as Plex sees it", "type": "str",
         "pattern": r"^[A-Za-z0-9.-]+$", "help": "the host in Plex's tuner address, when it differs from the Dispatcharr address above"}]},
    "vm": {"title": "Project VMs", "fields": [
        {"path": "vm.timezone", "label": "Time zone", "type": "str", "pattern": r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$"},
        {"path": "vm.apt_mirror", "label": "Package mirror", "type": "url"},
        {"path": "vm.base_sizes", "label": "Base size per project", "type": "yaml", "shape": "mapping",
         "help": "<project>: xs|s|m|l, or {size, disk_gib} (the disk grown online too, never shrunk): that project runs at this size from the start instead of waiting for load to grow "
                 "it (e.g. a compiler build that needs 16 vCPU / 32 GiB). Applied live (hot-add) on the next tick "
                 "and kept while the VM is on (not shrunk at night; still powered off after the cold days)"},
        {"path": "vm.base_size", "label": "Size VMs run at", "type": "str", "pattern": r"^(xs|s|m|l)$",
         "help": "every project VM runs at this size (default s) and grows one step at a time, up to its own size, only while an agent is short of CPU or memory"},
        {"path": "access.owner_ssh_keys", "label": "Your SSH public keys (on every VM)", "type": "list", "check": "ssh_public_key",
         "help": "one authorized_keys line each; options before the key are fine (from=\"<address>\" ssh-ed25519 AAAA... name). New VMs get them; `shipops sync-keys` adds missing ones to existing VMs (never removes)"},
        {"path": "vm.tmux_conf", "label": "tmux settings on every VM", "type": "list",
         "help": "lines added to ~/.tmux.conf when the user's own file does not set them; empty = set -g mouse on, set -g history-limit 50000"},
        {"path": "autoscale.cold_days", "label": "Power off a project VM after this many idle days", "type": "number",
         "help": "default 3. Idle = no commit, no agent at work, nobody connected. A VM that serves something (a route, a "
                 "dashboard tile, a service, a running container) stays on. The next change to the project starts it again"},
        {"path": "autoscale.pressure_load_per_cpu", "label": "Grow when load per vCPU is at least", "type": "number",
         "help": "default 0.85"},
        {"path": "autoscale.pressure_mem_pct", "label": "Grow when memory use (%) is at least", "type": "int", "help": "default 85"},
        {"path": "autoscale.pressure_ticks", "label": "...for this many checks in a row", "type": "int", "min": 1,
         "help": "default 2 (a check every 5 minutes)"}]},
    "import": {"title": "Importing apps", "fields": [
        {"path": "import.github_owners", "label": "GitHub owners to look at", "type": "list"},
        {"path": "import.gitops_path", "label": "GitOps checkout", "type": "path"},
        {"path": "import.apps_dirs", "label": "Workload folders", "type": "list"},
        {"path": "import.internet_suffixes", "label": "Internet domains", "type": "list", "help": "e.g. .example.org"},
        {"path": "import.internet_host_files", "label": "Tunnel host files", "type": "list"},
        {"path": "import.ignore", "label": "Repos never offered", "type": "list"}]},
    "pipeline": {"title": "Pipeline view", "fields": [
        {"path": "pipeline.registry_url", "label": "Container registry", "type": "url"},
        {"path": "pipeline.registry_project", "label": "Registry project", "type": "str"},
        {"path": "pipeline.registry_credential", "label": "Registry credential", "type": "ref", "secret_name": "REGISTRY_PULL"},
        {"path": "pipeline.kubeconfig", "label": "Read-only kubeconfig", "type": "path"},
        {"path": "pipeline.poll_seconds", "label": "Check every (seconds)", "type": "int", "min": 60}]},
    "merge": {"title": "Merging", "fields": [
        {"path": "merge.owner_only_labels", "label": "Owner-Only Labels", "type": "list",
         "help": "ShipOps refuses to merge a PR with any of these labels; the owner merges those directly. Default: owner-only"},
        {"path": "git.vm_merge_owners", "label": "Owners whose repos merge on the VM", "type": "list",
         "help": "e.g. a work org the ShipOps App is not installed on: the project's agent merges with the VM's gh login, "
                 "only after the owner's own 'merge N' (a hook checks it)"}]},
    "gitops": {"title": "GitOps changes from projects", "fields": [
        {"path": "gitops.repo", "label": "GitOps repo", "type": "str", "pattern": r"^[A-Za-z0-9._-]{1,100}$",
         "help": "In the GitHub organization; empty = the deploy repo (release.deploy_repo)"},
        {"path": "gitops.project_paths", "label": "New folders a project may create", "type": "list",
         "help": "Patterns with {project}, e.g. kubernetes/apps/*/{project}; only while that folder does not exist yet"},
        {"path": "gitops.shared_files", "label": "Shared index files", "type": "list",
         "help": "A project may only change the line naming its own folder here; default **/kustomization.yaml"},
        {"path": "gitops.reviewers", "label": "Reviewers asked on every GitOps PR", "type": "list", "help": "GitHub logins"},
        {"path": "gitops.max_patch_kib", "label": "Largest patch (KiB)", "type": "int", "min": 1},
        {"path": "gitops.gitleaks_config", "label": "gitleaks rules file (on the ShipOps host)", "type": "path",
         "help": "Empty = gitleaks' own rules. A file that does not exist refuses every GitOps PR (fails closed)"},
        {"path": "projects", "label": "Per-project scope overrides", "type": "yaml", "shape": "mapping",
         "help": "When discovery gets a project's folders wrong: <project>: {scope: {paths: [...], namespaces: [...], cluster: ...}}"}]},
    "observe": {"title": "Read-only cluster view for projects", "fields": [
        {"path": "observe.clusters", "label": "Clusters", "type": "yaml", "shape": "mapping",
         "help": "<cluster>: {server, ca_file or ca (PEM), vault_role (1 h token, e.g. k8s-core/creds/shipops-observe) or token_file}"},
        {"path": "observe.log_tail_max", "label": "Most log lines per request", "type": "int", "min": 10}]},
    "facts": {"title": "Lab facts for project agents", "fields": [
        {"path": "facts.services", "label": "Shared services", "type": "yaml", "shape": "list",
         "help": "- {name, url, note, from: [k8s, vm]}: what agents may use, as they should address it"},
        {"path": "facts.clusters", "label": "Clusters", "type": "yaml", "shape": "mapping",
         "help": "<cluster>: {route_domain, note}: how apps on that cluster are reached"},
        {"path": "facts.cluster_domain", "label": "Cluster DNS domain", "type": "str", "help": "default cluster.local"}]},
    "agent": {"title": "Agent Guide Standards", "fields": [
        {"path": "agent.auto_mode", "label": "Auto mode (no permission prompts)", "type": "choice", "options_from": "_bool",
         "help": "default true: Claude sessions start with --permission-mode bypassPermissions and OpenCode allows edits and "
                 "commands without asking. Deny rules and gate refusals still apply. A project turns it off with "
                 "auto_mode: false on its record"},
        {"path": "agent.standards", "label": "Standards", "type": "yaml", "shape": "list", "check": "standards",
         "help": "- {name, text}: appended to the agent guide on every project VM. <PRODUCT> is replaced with the "
                 "project's product name. Projects opt out with agent_standards: false in project.yaml"}]},
    "launcher": {"title": "Launcher (CI jobs and builds in fresh VMs)", "fields": [
        {"path": "launcher.pools", "label": "Pools", "type": "yaml", "shape": "mapping", "check": "launcher_pools",
         "help": "<name>: {provider: tart|nutanix|arc, ...}: tart = macOS VMs on Macs over SSH {hosts: [{host, user, max_vms}], "
                 "template, vm: {cpu, ram_gib}, warm, cache_root, network: bridged}; nutanix = {platform, template: {vm|recovery_point}, "
                 "slots, vm, warm, login: {user, password}}; arc = {scale_set, labels, max, org} (reported only: runners and queued jobs from GitHub). See docs/plans/launcher.md"},
        {"path": "launcher.sources", "label": "Sources", "type": "yaml", "shape": "mapping", "check": "launcher_sources",
         "help": "<name>: {type: github, org|repo, app: {id, installation, key (Vault ref)}, labels, pools, max_parallel, "
                 "priority, public_repos: false} or {type: shipops} (the build queue)"},
        {"path": "launcher.stuck_minutes", "label": "Alert when a pool job waits (minutes)", "type": "int", "min": 5,
         "help": "default 15: a CI job no pool VM has run for this long becomes an owner request; it closes when the job moves on"},
        {"path": "launcher.min_free_gib", "label": "Alert when a Mac host has less free (GiB)", "type": "int", "min": 10,
         "help": "default 60: free space where a tart host keeps its VMs; cached images unused for 14 days are pruned daily"},
        {"path": "launcher.canary", "label": "Canary", "type": "yaml", "shape": "mapping",
         "help": "{repo: org/name, every_hours: 6, max_minutes: 60}: ShipOps commits .canary/trigger to the repo (its workflow "
                 "runs on push) after each ShipOps release and every every_hours; a failed or unfinished run is an owner request. Empty = off"}]},
    "infra": {"title": "Infra applies (shipops infra apply)", "fields": [
        {"path": "operator.infra_apply_image", "label": "infra-apply image (with digest)", "type": "str",
         "pattern": r"^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$",
         "help": "the image the pinned Job runs; a new image = bump it here AND in the GitOps admission policy (platform/core/iac/infra-apply.yaml)"},
        {"path": "operator.infra_apply_cluster", "label": "Cluster ShipOps starts the Job in", "type": "yaml", "shape": "mapping",
         "help": "empty = the cluster ShipOps runs in, with its own ServiceAccount; else {server, token_file|vault_role, ca_file|ca}"}]},
    "operators": {"title": "Operator access (chat bots)", "fields": [
        {"path": "gate.cli_allow", "label": "Commands an operator key may run", "type": "list",
         "help": "ShipOps subcommands allowed through the gate for keys added with `shipops gate-cli-key`; empty = list, status, new, change, login, stop, start, health, capacity, retire, doctor, secrets"}]},
    "steward": {"title": "Steward (ShipOps for every project, from one project VM)", "fields": [
        {"path": "gate.steward", "label": "Steward projects", "type": "list",
         "help": "Projects whose agent may run ShipOps commands for every project (`shipops ops ...` on the VM), normally ShipOps' own project. Empty = none"},
        {"path": "gate.steward_allow", "label": "Commands the steward may run", "type": "list",
         "help": "Empty = see, nudge, read replies, start, log in, repair, requests, plus new/retire/stop/adopt/vm/publish and any --yes/--apply on the owner's `run <command>`"},
        {"path": "menu.subnet_prefix", "label": "Steward VM's own subnet (prefix length)", "type": "int", "min": 8,
         "help": "default 24. VMs inside it are reached directly; for others ShipOps files a firewall request (port 22 from the steward VM)"},
        {"path": "menu.firewall_file", "label": "Firewall file the request names", "type": "str",
         "help": "where the operator adds the line, e.g. the IaC file with the steward's SSH targets; empty = not named"},
        {"path": "menu.firewall_map", "label": "Map in that file", "type": "str",
         "help": "the variable the line goes in (project = \"ip\"); empty = not named"}]},
    "dashboard": {"title": "Dashboard", "fields": [
        {"path": "dashboard.public_url", "label": "Public URL", "type": "url"},
        {"path": "dashboard.screensaver_url", "label": "Screensaver address", "type": "url",
         "help": "The read-only screensaver listener (dashboard --saver-port) on a route without login. Set = the "
                 "installer carries a screensaver key, so the laptop never signs in"},
        {"path": "dashboard.user_header", "label": "Signed-in user header", "type": "str", "help": "From your sign-in proxy, for the audit log"}]},
}
REF_RE = re.compile(r"^(vault:[\w./-]+#\w+|env:[A-Z_][A-Z0-9_]*|file:[~/][^\s]*)$")
URL_RE = re.compile(r"^https?://[^\s]+$|^/[^\s]*$")


def _get(raw: dict, path: str):
    node = raw
    for p in path.split("."):
        if not isinstance(node, dict) or p not in node:
            return None
        node = node[p]
    return node


def options(field: dict, raw: dict) -> list[str]:
    if field.get("options_from") == "_bool":
        return ["true", "false"]
    if field.get("options_from") == "_backup_providers":
        return ["hycu", "none"]
    if field.get("options_from") == "_dns_providers":
        return list(DNS_PROVIDERS)
    if field.get("options_from") == "_image_tools":
        from . import image
        return list(image.TOOLS)
    src = _get(raw, field["options_from"]) if field.get("options_from") else None
    return list(src) if isinstance(src, (list, dict)) else []


def section_view(name: str, raw: dict) -> dict:
    """The form for one section: fields with their current values and options."""
    sch = SCHEMA[name]
    return {"name": name, "title": sch["title"],
            "fields": [{**{k: v for k, v in f.items() if k in ("path", "label", "type", "help", "min")}, "pasteable": f["type"] == "ref",
                        "value": _get(raw, f["path"]), "options": options(f, raw)} for f in sch["fields"]]}


def store_pasted(name: str, body: dict, settings) -> dict:
    """New secret values pasted on the page (body["__new_secrets__"] = {path: value}) go straight to secrets.store; the
    field becomes the returned reference. Only `ref` fields; values are never logged or written to a settings file."""
    from . import secretstore
    new = body.pop("__new_secrets__", None) or {}
    fields = {f["path"]: f for f in SCHEMA.get(name, {}).get("fields", [])}
    for path, value in new.items():
        f = fields.get(path)
        if not f or f["type"] != "ref":
            raise EditError(f"{path} does not take a secret")
        value = str(value or "").strip()
        if not value:
            continue
        if len(value) > 8192 or "\n" in value and "BEGIN" not in value:
            raise EditError(f"{f['label']}: that does not look like a key")
        body[path] = secretstore.put(settings, f.get("secret_name") or path.replace(".", "_"), value)
    return body


def section(name: str, body: dict, raw: dict) -> dict:
    """Pure: validate one section from the page (body = {path: value}); returns the overlay fragment."""
    if name not in SCHEMA:
        raise EditError(f"unknown section {name}")
    if SECRETISH.search(json_dump(body)):
        raise EditError("that looks like a secret value; enter a reference (vault:..., env:..., file:...) instead")
    problems, values = [], {}
    for f in SCHEMA[name]["fields"]:
        p, t, v = f["path"], f["type"], body.get(f["path"])
        if v in ("", None, []):
            values[p] = None
            continue
        if p in TV_SWITCHES and type(v) is bool:
            v = str(v).lower()
        if t in ("list", "regexlist"):
            items = [str(x).strip() for x in (v if isinstance(v, list) else str(v).splitlines()) if str(x).strip()]
            if t == "regexlist":
                for x in items:
                    try:
                        re.compile(x)
                    except re.error as e:
                        problems.append(f"{f['label']}: '{x}' is not a valid pattern ({e})")
            if f.get("check") == "render_projects":
                from .cloudinit import NAME_RE
                if any(not NAME_RE.fullmatch(x) for x in items):
                    problems.append("Rendering requires valid project names")
            if f.get("check") == "ssh_public_key":
                from . import authkeys
                problems += [f"{f['label']}: '{x[:40]}...' is not one public key line" for x in items
                             if not authkeys.is_public_key(x)]
            if f.get("check") == "edge_zones":
                from . import tvsources
                if not tvsources.check_zones(items):
                    problems.append(f"{f['label']}: up to 10 different zone IDs of 32 hexadecimal characters")
            v = items
        elif t in ("int", "number"):
            try:
                v = int(v) if t == "int" else float(v)
            except (TypeError, ValueError):
                problems.append(f"{f['label']}: a number")
                continue
            if f.get("min") is not None and v < f["min"]:
                problems.append(f"{f['label']}: at least {f['min']}")
        elif t == "yaml":
            try:
                v = yaml.safe_load(v) if isinstance(v, str) else v
            except yaml.YAMLError as e:
                problems.append(f"{f['label']}: not valid YAML ({str(e).splitlines()[0]})")
                continue
            want = {"mapping": dict, "list": list}.get(f.get("shape", "mapping"), dict)
            if v is not None and not isinstance(v, want):
                problems.append(f"{f['label']}: must be a {'mapping' if want is dict else 'list'}")
                continue
            if f.get("check") in ("tier", "provider") and v:
                from . import tv
                if any(not tv.model_label(alias) or value not in tv.ENUMS[f["check"]] for alias, value in v.items()):
                    problems.append(f"{f['label']}: use public model aliases and one of the listed values")
                    continue
            if f.get("check") == "nas_monitor" and v:
                from . import tvsources
                if not tvsources.check_nas_monitor(v):
                    problems.append(f"{f['label']}: exactly namespace, selector (label=value), port, metric and clock")
                    continue
            if f.get("check") in ("local_models", "gpu_monitor") and v:
                from . import tvsources
                if not {"local_models": tvsources.check_local_models, "gpu_monitor": tvsources.check_gpu_monitor}[f["check"]](v):
                    problems.append(f"{f['label']}: {f['help']}")
                    continue
            if f.get("check") in ("wazuh", "log_counts") and v:
                from . import tvsecurity
                if not {"wazuh": tvsecurity.check_wazuh, "log_counts": tvsecurity.check_log_counts}[f["check"]](v):
                    problems.append(f"{f['label']}: {f['help']}")
                    continue
            if f.get("check") == "public_routes" and v:
                from . import tvdefence
                if not tvdefence.routes_valid(v):
                    problems.append(f"{f['label']}: exact host names, each once, with a project name")
                    continue
            if f.get("check") in ("launcher_pools", "launcher_sources") and v:
                from . import launcher
                bad = launcher.check_pools(v) if f["check"] == "launcher_pools" else launcher.check_sources(v)
                if bad:
                    problems += bad
                    continue
            if f.get("check") == "builders" and v:
                from . import buildq
                if (bad := buildq.check_builders(v)):
                    problems += bad
                    continue
            if SECRETISH.search(json_dump(v)):
                problems.append(f"{f['label']}: that looks like a secret value")
                continue
            if f.get("check") == "standards" and v and not all(
                    isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip()
                    and isinstance(x.get("text"), str) and x["text"].strip() for x in v):
                problems.append(f"{f['label']}: each entry needs a name and a text")
                continue
        elif t == "sizes":
            out = {}
            for k, row in (v or {}).items():
                if k not in ("s", "m", "l"):
                    problems.append(f"sizes: only s, m and l")
                    continue
                try:
                    out[k] = {x: int(row[x]) for x in ("vcpu", "memory_gib", "disk_gib")}
                except (KeyError, TypeError, ValueError):
                    problems.append(f"size {k}: vCPU, memory and disk as whole numbers")
                    continue
                if not (1 <= out[k]["vcpu"] <= 64 and 1 <= out[k]["memory_gib"] <= 512 and 10 <= out[k]["disk_gib"] <= 4096):
                    problems.append(f"size {k}: 1-64 vCPU, 1-512 GiB memory, 10-4096 GiB disk")
            v = out
        else:
            v = str(v).strip()
            if p == "publish.author":
                from .repos import normalize_author
                v = normalize_author(v)
            if t == "ref" and not REF_RE.match(v):
                problems.append(f"{f['label']}: a reference like vault:path#KEY, env:NAME or file:/path, never the value")
            elif t == "url" and not URL_RE.match(v):
                problems.append(f"{f['label']}: a URL (https://...)")
            elif f.get("pattern") and not re.match(f["pattern"], v):
                problems.append(f"{f['label']}: {f.get('help') or 'wrong format'}")
        values[p] = v
    for f in SCHEMA[name]["fields"]:                         # cross-field: options and subsets
        p, v = f["path"], values.get(f["path"])
        src = f.get("options_from") or ""
        pool = values[src] if values.get(src) is not None else _get(raw, src)     # what is being saved, else what is set
        if src == "_bool":
            pool = ["true", "false"]
        if src == "_backup_providers":
            pool = ["hycu", "none"]
        if src == "_dns_providers":
            pool = list(DNS_PROVIDERS)
        if src == "_image_tools":
            from . import image
            pool = list(image.TOOLS)
        pool = list(pool or [])
        if v and f["type"] == "choice" and pool and v not in pool:
            problems.append(f"{f['label']}: one of {', '.join(map(str, pool))}")
        if v and f["type"] == "list" and f.get("options_from") and pool and not set(v) <= set(pool):
            problems.append(f"{f['label']}: only {', '.join(map(str, pool))}")
        if v and f.get("subset_of"):
            sup = values.get(f["subset_of"]) or _get(raw, f["subset_of"]) or []
            if not set(v) <= set(sup):
                problems.append(f"{f['label']}: must also be in the first list")
    if name == "tv":
        for p in TV_SWITCHES:
            if values.get(p) is not None:
                values[p] = values[p] == "true"
        low, critical = values.get("tv.quota_low"), values.get("tv.quota_critical")
        if not 0 <= (5 if critical is None else critical) <= (20 if low is None else low) <= 100:
            problems.append("Quota thresholds require 0 ≤ critical ≤ low ≤ 100 (defaults 5 and 20)")
    if problems:
        raise EditError("; ".join(problems))
    frag: dict = {}
    for p, v in values.items():
        node = frag
        *parents, leaf = p.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = v
    return {**frag, "_replace": list(values)}


PAGE_ONLY = {"operators", "steward"}   # who may run what: changed on the page only, never through a door it would widen


def field_of(key: str) -> tuple[str, dict, str | None]:
    """Pure: (section, field, sub-key) for a key the Settings page can edit. A key one level under a YAML mapping
    field (publish.projects.satmux) edits that one entry. Connection settings are not on the page and not here."""
    for name, sch in SCHEMA.items():
        for f in sch["fields"]:
            if name in PAGE_ONLY and (key == f["path"] or key.startswith(f["path"] + ".")):
                raise EditError(f"{key} decides who may run what: change it on the Settings page")
            if key == f["path"]:
                return name, f, None
            if f["type"] == "yaml" and f.get("shape", "mapping") == "mapping" and key.startswith(f["path"] + "."):
                sub = key[len(f["path"]) + 1:]
                if sub and "." not in sub:
                    return name, f, sub
    raise EditError(f"{key} is not a setting the Settings page edits (see `shipops settings show`)")


def set_value(key: str, text: str | None, raw: dict) -> tuple[dict, Any, Any]:
    """Pure: the overlay fragment that sets one key (text parsed as YAML; None clears it), checked exactly like the
    Settings page checks its section. Returns (fragment, before, after)."""
    name, f, sub = field_of(key)
    try:
        value = None if text is None else (yaml.safe_load(text) if f["type"] in ("list", "regexlist", "yaml", "sizes")
                                           else text)
    except yaml.YAMLError as e:
        raise EditError(f"{key}: not valid YAML ({str(e).splitlines()[0]})")
    body = {g["path"]: _get(raw, g["path"]) for g in SCHEMA[name]["fields"]}
    before = _get(raw, key)
    if sub is not None:
        cur = dict(body[f["path"]] or {})
        if value is None:
            cur.pop(sub, None)
        else:
            cur[sub] = value
        body[f["path"]] = cur or None
    else:
        body[f["path"]] = value
    frag = section(name, body, raw)
    return frag, before, _get(frag, key)


def json_dump(x) -> str:
    import json
    return json.dumps(x)
