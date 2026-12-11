"""Per-project LiteLLM virtual keys (OpenCode projects).

ShipOps holds one *service* key that may only manage keys inside one LiteLLM team (never the master key). Each
project gets its own key, alias `shipops-<project>`, limited to the project's model allow-list and budget. Keys are
looked up by alias, so ShipOps never stores a key: the value is shown exactly once (at create) and goes straight to
the machine that uses it.

Settings (shipops.yaml):
  llm:
    base_url: https://litellm.example/v1        # what OpenCode talks to
    admin_url: https://litellm.example          # key management API (default: base_url without /v1)
    service_key: vault:secret/...#LITELLM_SHIPOPS_KEY
    team_id: <team id>
    models: [model-a, model-b, ...]             # everything a project may pick
    local_models: [model-a]                     # data: sensitive -> only these (nothing leaves the lab)
    default_model: model-a
    max_budget: 25                              # per key, in LiteLLM's currency; optional
    budget_duration: 30d                        # optional
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable

from . import config

ALIAS_PREFIX = "shipops-"
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]$")


class LiteLLMError(RuntimeError):
    pass


def missing_from_team(team: list[str], wanted: list[str]) -> list[str]:
    """Pure: the wanted models the team does not allow (an empty team list or 'all-proxy-models' allows everything)."""
    if not team or "all-proxy-models" in team:
        return []
    return sorted(set(wanted) - set(team))


def wanted_models(settings: config.Settings) -> list[str]:
    """Every model ShipOps may put on a project key: llm.models plus needs.models.gateway."""
    return sorted(set(settings.get("llm.models") or []) | set(settings.get("needs.models.gateway") or []))


def ensure_team_models(api, settings: config.Settings) -> list[str]:
    """Make sure the team allows every model ShipOps hands out: add the missing ones if the service key may, else
    raise saying which ones (a model the team lacks can never reach a project key)."""
    missing = missing_from_team(api.team_models(), wanted_models(settings))
    if not missing:
        return []
    try:
        api.add_team_models(missing)
    except LiteLLMError as exc:
        raise LiteLLMError(f"the LiteLLM team {api.team_id} does not allow {', '.join(missing)} and the service key "
                           f"cannot add them ({str(exc)[:80]}): add them to the team (LiteLLM admin, Teams)") from None
    return missing


def alias(project: str) -> str:
    if not NAME_RE.fullmatch(project):
        raise ValueError("bad project name")
    return ALIAS_PREFIX + project


def allowed_models(settings: config.Settings, wanted: str | None = None, sensitive: bool = False) -> list[str]:
    """The project's allow-list. Pure. Sensitive data -> local models only; a wanted model must be on the list."""
    pool = list(settings.get("llm.local_models") or []) if sensitive else list(settings.get("llm.models") or [])
    if not pool:
        raise config.ConfigError("llm.models (and llm.local_models for sensitive projects) must be set")
    if wanted and wanted not in pool:
        raise ValueError(f"model {wanted} is not allowed{' for sensitive data (local models only)' if sensitive else ''}: "
                         f"choose from {', '.join(pool)}")
    return pool


class LiteLLM:
    def __init__(self, admin_url: str, service_key: str, team_id: str, timeout: int = 20,
                 opener: Callable[..., Any] | None = None):
        self.url = admin_url.rstrip("/")
        self._key = service_key
        self.team_id = team_id
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen

    @classmethod
    def from_settings(cls, settings: config.Settings) -> "LiteLLM":
        base = settings.require("llm.base_url")
        admin = settings.get("llm.admin_url") or re.sub(r"/v1/?$", "", base)
        return cls(admin, settings.secret(settings.require("llm.service_key")), settings.require("llm.team_id"))

    def _call(self, method: str, path: str, body: dict | None = None) -> Any:
        req = urllib.request.Request(self.url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        try:
            with self._open(req, timeout=self.timeout) as r:
                raw = r.read().decode() or "null"
        except urllib.error.HTTPError as e:   # never echo request bodies (they can hold keys)
            raise LiteLLMError(f"{method} {path}: HTTP {e.code} {e.read().decode(errors='replace')[:200]}") from None
        except urllib.error.URLError as e:
            raise LiteLLMError(f"{method} {path}: {e.reason}") from None
        return json.loads(raw)

    def team_models(self) -> list[str]:
        """The models ShipOps' team allows ([] or 'all-proxy-models' = every model on the proxy)."""
        data = self._call("GET", f"/team/info?team_id={self.team_id}") or {}
        return list(((data.get("team_info") or data).get("models")) or [])

    def add_team_models(self, models: list[str]) -> None:
        """Ask LiteLLM to allow more models for the team (works only if the service key may manage the team)."""
        self._call("POST", "/team/model/add", {"team_id": self.team_id, "models": models})

    def find(self, project: str) -> dict | None:
        """The key record (hashed token, models, spend, budget) by alias, or None. Never the key itself."""
        data = self._call("GET", f"/key/list?key_alias={alias(project)}&return_full_object=true&team_id={self.team_id}")
        for k in (data or {}).get("keys", []):
            if isinstance(k, dict) and k.get("key_alias") == alias(project):
                return k
        return None

    def create(self, project: str, models: list[str], owner: str = "personal",
               max_budget: float | None = None, budget_duration: str | None = None) -> str:
        """Create the project's key and return its value (the only time it is visible). Refuses a second key."""
        if self.find(project):
            raise LiteLLMError(f"{alias(project)} already exists (use update or rotate)")
        body: dict[str, Any] = {"key_alias": alias(project), "team_id": self.team_id, "models": models,
                                "metadata": {"project": project, "owner": owner, "managed_by": "shipops"}}
        if max_budget is not None:
            body["max_budget"] = max_budget
        if budget_duration:
            body["budget_duration"] = budget_duration
        out = self._call("POST", "/key/generate", body)
        key = (out or {}).get("key")
        if not key:
            raise LiteLLMError("key/generate returned no key")
        return key

    def update_models(self, project: str, models: list[str]) -> None:
        rec = self.find(project)
        if not rec:
            raise LiteLLMError(f"{alias(project)} not found")
        self._call("POST", "/key/update", {"key": rec.get("token"), "models": models})

    def delete(self, project: str) -> bool:
        if not self.find(project):
            return False
        self._call("POST", "/key/delete", {"key_aliases": [alias(project)]})
        return True

    def usage(self, project: str) -> dict | None:
        """For the dashboard: alias, models, spend, budget, last use. No secrets."""
        rec = self.find(project)
        if not rec:
            return None
        return {"alias": rec.get("key_alias"), "models": rec.get("models") or [], "spend": rec.get("spend") or 0,
                "max_budget": rec.get("max_budget"), "budget_reset_at": rec.get("budget_reset_at"),
                "last_used": rec.get("last_active") or rec.get("updated_at")}
