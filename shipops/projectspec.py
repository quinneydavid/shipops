"""project.yaml: what a project is. Lives in the repo root; the agent keeps it current; ShipOps reads it.

  name: gt8
  owner: personal            # an owner from git.owners
  runs_on: core              # core | edge | lab-docker | vm-only | other
  reach: home                # internet | home | none
  access: owner_only         # owner_only | owner_and_partner | everyone | [group, ...]
  code: publish_later        # private | publish_later | public
  data: normal               # normal | sensitive
  harness: claude            # claude | opencode
  model: opus
  building: garage           # optional War Room override
  product_name: Gt8 Console  # optional: the product's display name (<PRODUCT> in agent guide standards); default name
  agent_standards: true      # optional: false = no agent.standards from the settings in this VM's agent guide
  secrets:
    - key: db_password
      generate: true         # ShipOps creates it; nobody sees it (generate: hex32 = 32 random bytes as hex)
    - key: openai_api_key
      from: owner            # only the owner has it: asked for once (dashboard form / prompt)
      note: "OpenAI key for summaries"
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{1,62}$")      # db_password or DB_PASSWORD, as the app reads it
GENERATE = {"urlsafe", "hex"}
RUNS_ON = {"core", "edge", "lab-docker", "vm-only", "other"}


class SpecError(ValueError):
    pass


@dataclass
class SecretSpec:
    key: str
    generate: bool = False
    length: int = 32                  # characters of the value
    encoding: str = "urlsafe"         # urlsafe | hex  (generate: hex32 = 32 random bytes as 64 hex characters)
    source: str = "generate"          # generate | owner
    note: str = ""


@dataclass
class ProjectSpec:
    name: str
    owner: str = "personal"
    runs_on: str = "vm-only"
    reach: str = "none"
    access: Any = "owner_only"
    code: str = "private"
    data: str = "normal"
    harness: str = "claude"
    model: str | None = None
    building: str | None = None
    secrets: list[SecretSpec] = field(default_factory=list)

    def vault_path(self, mount: str = "secret") -> str | None:
        """Where the app's secrets live (KV v2 logical path), by the lab convention k8s/<cluster>/<app>."""
        if self.runs_on in ("core", "edge"):
            return f"{mount}/k8s/{self.runs_on}/{self.name}"
        return None


def parse(text: str) -> ProjectSpec:
    raw = yaml.safe_load(text) or {}
    if not isinstance(raw, dict) or not raw.get("name"):
        raise SpecError("project.yaml needs at least `name`")
    if raw.get("runs_on", "vm-only") not in RUNS_ON:
        raise SpecError(f"runs_on must be one of {sorted(RUNS_ON)}")
    secrets = []
    seen = set()
    for item in raw.get("secrets") or []:
        if not isinstance(item, dict) or not KEY_RE.match(str(item.get("key", ""))):
            raise SpecError(f"bad secret entry {item!r}: key is a variable name (letters, digits, _)")
        if item["key"] in seen:
            raise SpecError(f"secret {item['key']} listed twice")
        seen.add(item["key"])
        if "value" in item:
            raise SpecError(f"secret {item['key']}: never put a value in project.yaml")
        gen, encoding, length = item.get("generate"), "urlsafe", int(item.get("length", 32))
        m = re.fullmatch(r"(hex|urlsafe)(\d+)?", str(gen)) if isinstance(gen, str) else None
        if isinstance(gen, str) and not m:
            raise SpecError(f"secret {item['key']}: generate is true, hex32 (random bytes as hex) or urlsafe<length>")
        if m:
            encoding = m.group(1)
            if m.group(2):
                length = int(m.group(2)) * (2 if encoding == "hex" else 1)     # hexN = N bytes
        generate = bool(gen)
        source = "generate" if generate else str(item.get("from", "owner"))
        if source not in ("generate", "owner"):
            raise SpecError(f"secret {item['key']}: from must be owner (or set generate: true)")
        if not 16 <= length <= 128:
            raise SpecError(f"secret {item['key']}: length 16..128")
        secrets.append(SecretSpec(key=item["key"], generate=generate, length=length, source=source,
                                  note=str(item.get("note", ""))[:200], encoding=encoding))
    known = {k: raw[k] for k in ("owner", "runs_on", "reach", "access", "code", "data", "harness", "model",
                                 "building") if k in raw}
    return ProjectSpec(name=str(raw["name"]), secrets=secrets, **known)
