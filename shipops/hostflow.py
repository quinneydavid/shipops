"""CLI flows for OpenCode projects on the shared OpenCode host (see opencode_host.py).

new     repo (template) -> folder + git + gate key -> LiteLLM key + OpenCode config -> Paseo project/workspace -> verify
change  wake/verify -> model change updates the key's allow-list and the config -> send to the agent or start one
retire  archive agent + workspace, delete the LiteLLM key and the gate key; folder and repo stay
check   host health + drift per project (dashboard + daily health)
"""
from __future__ import annotations

from typing import Any

from . import config, keys, litellm, registry, session
from .opencode_host import Host, HostError, drift

ACTOR = "shipops-cli"


def enabled(settings: config.Settings) -> bool:
    return bool(settings.get("opencode_host.ssh"))


def host(settings: config.Settings) -> Host:
    return Host(settings.require("opencode_host.ssh"), settings.get("opencode_host.root", "~/shipops"),
                run_as=settings.get("opencode_host.run_as"))


def _models(settings: config.Settings, model: str | None, sensitive: bool) -> tuple[list[str], str]:
    allow = litellm.allowed_models(settings, model, sensitive)
    default = model or (settings.get("llm.default_model") if settings.get("llm.default_model") in allow else allow[0])
    return allow, default


def new(name: str, idea: str, owner: str, model: str | None, sensitive: bool, live: bool,
        settings: config.Settings, reg: registry.Registry, repo_create) -> int:
    allow, default = _models(settings, model, sensitive)
    h = host(settings)
    print(f"runs on   OpenCode host {h.target}:{h.dir(name)} (Paseo workspace, no VM)")
    print(f"model     {default}  (allowed: {', '.join(allow)}{'; sensitive: local only' if sensitive else ''})")
    if not live:
        print("DRY RUN. Re-run with --yes.")
        return 0
    st = h.status()
    if st["daemon"] != "running":
        print(f"STOP      Paseo daemon on {h.target} is {st['daemon']}: start it there (paseo daemon start), then re-run")
        return 1
    reg.create(name, owner=owner, harness="opencode", model=default, state="creating", workdir=h.dir(name),
               extra={"idea": idea, "runs_on_host": h.target, "sensitive": sensitive})
    res = repo_create(settings, name)
    if not res.get("ok"):
        print(f"repo      NOT created: {res.get('error')}")
        return 1
    repo = res["repo"]
    reg.update(name, repo=repo)
    print(f"repo      {repo}")
    h.install_helper()
    priv = keys.ensure_key(f"{name}-gate")[0]
    h.install_gate_key(name, priv.read_text(), settings.get("gate.host", ""), settings.get("gate.user", ""),
                       settings.get("gate.port"))
    print(f"gate      key installed; authorized_keys line: shipops gate-key {name}")
    h.prepare_repo(name, repo, settings.require("git.author_name"), settings.require("git.author_email"))
    key = litellm.LiteLLM.from_settings(settings).create(
        name, allow, owner=owner, max_budget=settings.get("llm.max_budget"), budget_duration=settings.get("llm.budget_duration"))
    h.write_llm(name, key, settings.require("llm.base_url"), allow, default, session.auto_mode(settings, reg.get(name)))
    del key
    reg.audit(ACTOR, "llm-key-create", name, alias=litellm.alias(name), models=allow)
    pid, wid = h.register(name)
    reg.update(name, state="ready", extra={"paseo_project": pid, "paseo_workspace": wid})
    problems = drift(h.facts(name), name, repo)
    for prob in problems:
        print(f"check     {prob}")
    print(f"next      shipops change {name} \"{idea}\"   (starts the agent in Paseo)")
    return 0 if not [p for p in problems if "not pushed" not in p] else 1


def change(p: dict[str, Any], request: str, model: str | None, settings: config.Settings, reg: registry.Registry) -> int:
    name, h = p["name"], host(settings)
    sensitive = bool(p["extra"].get("sensitive"))
    if model and model != p.get("model"):
        allow, default = _models(settings, model, sensitive)
        litellm.LiteLLM.from_settings(settings).update_models(name, allow)
        h.update_llm_config(name, settings.require("llm.base_url"), allow, default, session.auto_mode(settings, p))
        reg.update(name, model=default)
        reg.audit(ACTOR, "model-change", name, model=default)
    model = model or p.get("model")
    problems = [x for x in drift(h.facts(name), name, p.get("repo")) if "not pushed" not in x]
    if problems:
        print("STOP      setup drift on the OpenCode host:\n  " + "\n  ".join(problems))
        return 1
    agent = h.find_agent(name)
    if agent and (agent.get("status") or agent.get("state")) not in ("archived", "deleted"):
        h.send(str(agent.get("id")), request)
        aid = str(agent.get("id"))
    else:
        aid = h.start_agent(name, p["extra"].get("paseo_workspace") or h.register(name)[1], model, request)
    reg.update(name, state="active", extra={"paseo_agent": aid})
    reg.audit(ACTOR, "change", name, request=request[:500], model=model, agent=aid)
    print(f"SESSION   Paseo: workspace {name}, agent {aid} (open the Paseo app)")
    return 0


def retire(p: dict[str, Any], live: bool, settings: config.Settings, reg: registry.Registry) -> int:
    name = p["name"]
    print(f"retire    {name}: archive Paseo agent + workspace, delete LiteLLM key {litellm.alias(name)} and the gate key; folder + repo stay")
    if not live:
        print("DRY RUN. Re-run with --yes.")
        return 0
    host(settings).archive(name)
    removed = litellm.LiteLLM.from_settings(settings).delete(name)
    keys.remove_key(f"{name}-gate")
    reg.update(name, state="retired")
    reg.audit(ACTOR, "retire", name, llm_key_deleted=removed)
    print(f"retired   {name}")
    return 0


def check(settings: config.Settings, reg: registry.Registry) -> int:
    """Host health + drift for every active OpenCode-host project. Exit 1 if anything needs attention."""
    h = host(settings)
    try:
        st = h.status()
    except HostError as e:
        print(f"host      {h.target}: unreachable ({e})")
        return 1
    bad = st["daemon"] != "running"
    print(f"host      {h.target}: paseo daemon {st['daemon']}, opencode {st['opencode'] or 'missing'}")
    for p in reg.all():
        if p.get("harness") != "opencode" or not p["extra"].get("runs_on_host") or p["state"] == "retired":
            continue
        try:
            problems = drift(h.facts(p["name"]), p["name"], p.get("repo")) if not bad else ["paseo daemon not running"]
        except HostError as e:
            problems = [str(e)]
        reg.update(p["name"], extra={"host_drift": problems})
        print(f"  {p['name']:24} {'ok' if not problems else '; '.join(problems)}")
        bad = bad or bool(problems)
    return 1 if bad else 0


def record_usage(settings: config.Settings, reg: registry.Registry) -> None:
    """Hourly: spend / budget / models / last use of each OpenCode project's key into the registry (dashboard)."""
    try:
        api = litellm.LiteLLM.from_settings(settings)
    except Exception as e:  # noqa: BLE001 - not configured yet (token session pending): skip quietly
        print(f"llm usage skipped: {type(e).__name__}")
        return
    for p in reg.all():
        if p.get("harness") != "opencode" or p["state"] == "retired":
            continue
        try:
            u = api.usage(p["name"])
        except litellm.LiteLLMError as e:
            print(f"  {p['name']:24} llm usage: {e}")
            continue
        if u:
            reg.update(p["name"], extra={"llm": u})
            budget = f" of {u['max_budget']}" if u.get("max_budget") else ""
            print(f"  {p['name']:24} llm spend {u['spend']:.2f}{budget}, models {', '.join(u['models'])}")

