"""`shipops doctor`: is everything in place before a VM is created or a deploy is merged? Each check is small,
independent and says what to do when it fails. Checks never change anything.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config, image, keys, registry


@dataclass
class Result:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def _run(fn: Callable[[], Result], name: str) -> Result:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - a crashing check is a failed check, with the reason
        return Result(name, False, f"{type(exc).__name__}: {str(exc)[:160]}")


def check_settings(settings: config.Settings) -> Result:
    missing = [k for k in ("hypervisor.endpoint", "hypervisor.username", "hypervisor.password", "hypervisor.clusters",
                           "git.author_name", "git.author_email") if settings.get(k) in (None, "", {}, [])]
    if missing:
        return Result("settings", False, f"missing: {', '.join(missing)}", f"edit {settings.path}")
    for name, c in settings.clusters().items():
        for k in ("ext_id", "subnet_ext_id", "storage_container_ext_id", "image_ext_id"):
            if not c.get(k):
                return Result("settings", False, f"cluster {name}: {k} missing", f"edit {settings.path}")
    return Result("settings", True, f"{settings.path} ({len(settings.clusters())} clusters)")


def check_prism(settings: config.Settings, prism_factory) -> Result:
    client = prism_factory(settings)
    body, _ = client.request("GET", "/api/clustermgmt/v4.0/config/clusters", params={"$limit": 1})
    return Result("prism", bool(body.get("data")), f"{settings.get('hypervisor.endpoint')} answers",
                  "check endpoint / credentials")


def check_allow_create(settings: config.Settings) -> Result:
    on = bool(settings.get("hypervisor.allow_create", False))
    return Result("allow_create", True, "ON: VMs can be created" if on else "off: every create is a dry run",
                  "" if on else "set hypervisor.allow_create: true when ready")


def check_golden(settings: config.Settings, reg: registry.Registry) -> Result:
    g = image.gate(reg.images(), max_age_days=int(settings.get("image.max_age_days", 7)))
    return Result("golden image", g.ok, g.reason, "" if g.ok else "shipops image build --yes")


def check_ssh_include() -> Result:
    ok = keys.main_config_includes_ours()
    return Result("ssh config", ok, "~/.ssh/config includes config.d/*" if ok else "no Include for config.d/*",
                  "" if ok else "add `Include config.d/*` at the top of ~/.ssh/config")


def check_cli_on_path(settings: config.Settings) -> Result:
    want = settings.get("gate.shipops_bin", "shipops")
    found = shutil.which("shipops") or (want if os.path.exists(os.path.expanduser(want)) else None)
    return Result("shipops on PATH", bool(found), found or "not found", "" if found else "run shipopsinstall")


def check_timers(settings: config.Settings | None = None) -> Result:
    if settings is not None and settings.get("host.scheduler") == "kubernetes":
        from . import settings_view
        rows = settings_view.cronjobs(settings)
        bad = [r["name"] for r in rows if r["result"] == "failed"]
        if not rows:
            return Result("timers", False, "no shipops-* CronJobs visible", "check the Role in host.namespace")
        return Result("timers", not bad, f"{len(rows)} CronJobs" + (f", last run failed: {', '.join(bad)}" if bad else ", last runs ok"),
                      "kubectl -n " + settings.get("host.namespace", "shipops") + " get jobs" if bad else "")
    units = Path.home() / ".config/systemd/user"
    present = sorted(p.stem for p in units.glob("shipops-*.timer")) if units.exists() else []
    if not present:
        return Result("timers", False, "no shipops timers installed", "run shipopsinstall")
    out = subprocess.run(["systemctl", "--user", "is-active", *[f"{p}.timer" for p in present]],
                         capture_output=True, text=True).stdout.split()
    active = sum(1 for s in out if s == "active")
    return Result("timers", active == len(present), f"{active}/{len(present)} active", "systemctl --user status 'shipops-*'")


def check_vault_approle(settings: config.Settings) -> Result:
    rid, sid = settings.get("vault.shipops_role_id"), settings.get("vault.shipops_secret_id")
    if not rid or not sid:
        return Result("vault approle", False, "vault.shipops_role_id / secret_id not set", "infra PR + vault-bot-creds")
    from .vault import KV, VaultError
    try:
        KV.approle(settings.get("vault.addr"), settings.secret(rid), settings.secret(sid))
    except VaultError as exc:     # files readable is not enough: 16 Nov the role refused every login (CIDR binding)
        return Result("vault approle", False, f"login refused ({exc})", "check the AppRole in foundation/vault")
    return Result("vault approle", True, "AppRole login works (values not shown)")


def vault_policy_rule(prefixes: list[str]) -> str:
    """Pure: the Vault policy lines ShipOps' AppRole needs to read the needs.secrets paths (KV v2: data/ after the mount)."""
    out = []
    for p in prefixes:
        mount, _, sub = str(p).rstrip("/").partition("/")
        sub = sub.replace("{project}", "*") if "{project}" in sub else (sub + "/*" if sub else "*")
        rule = f'path "{mount}/data/{sub}" {{ capabilities = ["read"] }}'
        if rule not in out:
            out.append(rule)
    return "\n".join(out)


def check_vault_secrets(settings: config.Settings, reg: registry.Registry, call=None) -> Result:
    """needs.secrets.allowed: can ShipOps' AppRole read there? 404 (nothing at that path) counts as allowed, 403 not."""
    prefixes = list(settings.get("needs.secrets.allowed") or [])
    names = [p["name"] for p in reg.all()] or ["shipops"]
    if call is None:
        from .vault import KV, VaultError
        kv = KV.approle(settings.get("vault.addr"), settings.secret(settings.get("vault.shipops_role_id")),
                        settings.secret(settings.get("vault.shipops_secret_id")))

        def call(path):
            try:
                kv._call("GET", path)
                return 200
            except VaultError as exc:
                return 403 if "403" in str(exc) else 500
    denied = []
    for p in prefixes:
        path = str(p).rstrip("/").replace("{project}", names[0])
        mount, _, sub = path.partition("/")
        if call(f"/v1/{mount}/data/{sub}") == 403:
            denied.append(p)
    if denied:
        return Result("vault secrets", False, f"ShipOps' AppRole cannot read {', '.join(denied)} (needs.secrets copies fail with 403)",
                      "add to the AppRole's Vault policy: " + vault_policy_rule(denied).replace("\n", "  "))
    return Result("vault secrets", True, f"AppRole can read {', '.join(prefixes)}")


def check_github_app(settings: config.Settings) -> Result:
    for k in ("git.app_id", "git.app_private_key", "git.org"):
        if not settings.get(k):
            return Result("github app", False, f"{k} not set", f"edit {settings.path}")
    settings.secret(settings.get("git.app_id"))
    return Result("github app", True, f"App configured for {settings.get('git.org')} (token not minted by doctor)")


def check_github_accounts(settings: config.Settings) -> Result:
    """Every account an owner uses can get repos, and no personal-account token expires within 30 days."""
    import datetime as dt
    from . import repos
    problems = []
    for name, a in repos.accounts(settings).items():
        how = repos.creation_method(settings, name)
        if how == "manual":
            problems.append(f"{name}: no token (repos there are created by hand)")
        exp = str(a.get("user_token_until") or a.get("token_expires") or "")
        if exp and exp != "never":
            try:
                left = (dt.date.fromisoformat(exp[:10]) - dt.date.today()).days
            except ValueError:
                continue
            if left < 30:
                problems.append(f"{name}: authorization ends in {left} days")
    if any("ends in" in p for p in problems):
        return Result("github accounts", False, "; ".join(problems), "renew: ssh -t <shipops host> shipopsgithubtoken <account>")
    n = len(repos.accounts(settings))
    return Result("github accounts", True, f"{n} account{'s' if n != 1 else ''}" + (f"; {'; '.join(problems)}" if problems else ""))


def check_gate(settings: config.Settings) -> Result:
    host = settings.get("gate.host")
    return Result("gate", bool(host), f"VMs call back to {host}" if host else "gate.host not set",
                  "" if host else "set gate.host / gate.user")


def check_opencode_host(settings: config.Settings) -> Result:
    from . import hostflow
    h = hostflow.host(settings)
    st = h.status()
    ok = st["daemon"] == "running" and bool(st["opencode"])
    hint = (f"Paseo runs as {st['service_user']} on {h.target}; ShipOps logs in as another account and can't drive "
            "it: run ShipOps' host steps as that account (opencode_host.ssh) or give this login its own daemon"
            if st.get("service_user") else f"on {h.target}: paseo daemon start (and install opencode)")
    return Result("opencode host", ok, f"{h.target}: paseo daemon {st['daemon']}, opencode {st['opencode'] or 'missing'}",
                  "" if ok else hint)


def check_llm(settings: config.Settings) -> Result:
    for k in ("llm.base_url", "llm.service_key", "llm.team_id", "llm.models"):
        if not settings.get(k) or str(settings.get(k)).startswith("TBD"):
            return Result("litellm keys", False, f"{k} not set", "token session: LiteLLM team shipops + service key")
    settings.secret(settings.get("llm.service_key"))
    from . import litellm
    try:
        api = litellm.LiteLLM.from_settings(settings)
        missing = litellm.missing_from_team(api.team_models(), litellm.wanted_models(settings))
    except Exception as exc:  # noqa: BLE001 - say what failed, never the key
        return Result("litellm keys", False, f"cannot read team {settings.get('llm.team_id')}: {str(exc)[:120]}",
                      "check llm.base_url / llm.service_key")
    if missing:
        return Result("litellm keys", False, f"team {settings.get('llm.team_id')} does not allow {', '.join(missing)} "
                      "(in llm.models / needs.models.gateway): they can never reach a project key",
                      "add them to the team in LiteLLM (Teams), or drop them from settings")
    return Result("litellm keys", True, f"service key readable, team {settings.get('llm.team_id')} allows all "
                  f"{len(litellm.wanted_models(settings))} models ShipOps hands out (values not shown)")


def run_all(settings: config.Settings, reg: registry.Registry, prism_factory, live: bool = True) -> list[Result]:
    checks: list[tuple[str, Callable[[], Result]]] = [
        ("settings", lambda: check_settings(settings)),
        ("allow_create", lambda: check_allow_create(settings)),
        ("golden image", lambda: check_golden(settings, reg)),
        ("ssh config", check_ssh_include),
        ("shipops on PATH", lambda: check_cli_on_path(settings)),
        ("timers", lambda: check_timers(settings)),
        ("gate", lambda: check_gate(settings)),
        ("github app", lambda: check_github_app(settings)),
        ("github accounts", lambda: check_github_accounts(settings)),
        ("vault approle", lambda: check_vault_approle(settings)),
    ]
    if settings.get("needs.secrets.allowed") and settings.get("vault.shipops_role_id") and live:
        checks.append(("vault secrets", lambda: check_vault_secrets(settings, reg)))
    if settings.get("llm.team_id"):
        checks.append(("litellm keys", lambda: check_llm(settings)))
    if settings.get("opencode_host.ssh"):
        if live:
            checks.append(("opencode host", lambda: check_opencode_host(settings)))
    if live:
        checks.insert(1, ("prism", lambda: check_prism(settings, prism_factory)))
    return [_run(fn, name) for name, fn in checks]
