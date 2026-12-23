"""`needs:` in project.yaml: what a project needs to run, declared next to its code and changed with it.

  needs:
    runtime: {target: this-vm, vcpu: 8, memory_gib: 16, disk_gib: 100} # a deploy target from settings (deploy.targets);
                                                                       # this-vm = built and runs on the project VM;
                                                                       # gpu: true for a GPU slot; backup: false opts out;
                                                                       # kvm: true = /dev/kvm on the project VM (emulators)
    storage:
      - {name: content, size_gib: 800, use: content}                   # database | sqlite | files | content | shared | cache
    network:
      - {to: storage}                                                  # flows from the runtime: storage | llm | <host>:<port>
      - {to: llm}
      - {from: lan, port: 8080}                                        # flows into the runtime
    route: {name: nomad, port: 8080, lan_only: true}
    llm: {models: local}                                               # local | all | [model, ...]
    gpu: {priority: normal, on_demand: true}                           # a GPU slot: low | normal | high
    models:                                                            # models the app needs
      - {name: whisper-large-v3-turbo, kind: stt}                      # llm | tts | stt | embeddings | other
      - {name: some-org/some-model, kind: other, source: https://huggingface.co/some-org/some-model, size_gib: 8,
         revision: <commit SHA>, licence: apache-2.0}                  # both needed to use it in a generate GPU job
    connections:                                                       # who may talk to whom
      - {allow_from: smokehouse, port: 8080}                          # another project, a namespace (ns:media), lan or a CIDR
      - {allow_to: ns:ai, port: 4000}                                  # another project, a namespace, host:port or a CIDR
    integrations:                                                      # register with an existing lab service,
                                                                       # or use a service another project provides
      - {service: iptv, channel: "ShipOps TV",                         # services from settings needs.integrations;
         stream: "http://<app>.<ns>.svc.cluster.local:8750/tv/stream.m3u8"}  # addresses as the lab service reaches them
    provides:                                                          # a service this project offers the others:
      - {service: android-lab, port: 8080, keys_file: /etc/android-lab/keys}   # each user gets its own key (provides.py)
    requests:                                                          # anything else, in words: becomes a "Needs you"
      - "a read-only share of the photo library"                       # item for the owner instead of a dead end

The project agent writes it; ShipOps validates it, works out where each need goes from settings (needs.* policy and
providers), shows the difference against what exists on every PR, and makes it after the merge: API-managed pieces
directly, infrastructure-as-code pieces as one infra PR. Removals are planned but never done without a separate OK;
storage is only removed when the project is retired.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
USES = ("database", "sqlite", "files", "content", "shared", "cache")
RUNTIMES = ("vm", "k8s", "docker")
HOSTPORT_RE = re.compile(r"^[a-z0-9.-]+:\d{1,5}$")
ANYPORT_RE = re.compile(r"^(\*|internet):(\d{1,5})$")        # outbound to the internet on a port (downloads, updates)

# where each use goes unless settings say otherwise (needs.storage.policy): tier + speed
DEFAULT_POLICY = {
    "vm": {"database": ("local-disk", "fast"), "sqlite": ("local-disk", "fast"), "cache": ("local-disk", "fast"),
           "files": ("nfs", "fast"), "shared": ("nfs", "fast"), "content": ("nfs", "bulk")},
    "k8s": {"database": ("iscsi", "fast"), "sqlite": ("iscsi", "fast"), "cache": ("nfs", "fast"),
            "files": ("nfs", "fast"), "shared": ("nfs", "fast"), "content": ("nfs", "bulk")},
    "docker": {"database": ("local-disk", "fast"), "sqlite": ("local-disk", "fast"), "cache": ("local-disk", "fast"),
               "files": ("nfs", "fast"), "shared": ("nfs", "fast"), "content": ("nfs", "bulk")},
}
BACKUP_DEFAULT = {"database": "standard", "sqlite": "standard", "files": "standard", "shared": "standard",
                  "content": "none", "cache": "none"}


class NeedsError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    """One concrete thing to exist: kind (runtime | storage | flow | route | llm), a stable key, and its settings."""
    kind: str
    key: str
    spec: tuple = field(default_factory=tuple)        # sorted (name, value) pairs: comparable, hashable

    def get(self, k: str, default: Any = None) -> Any:
        return dict(self.spec).get(k, default)

    def describe(self) -> str:
        d = dict(self.spec)
        if self.kind == "storage":
            return f"storage {self.key}: {d['size_gib']} GiB {d['tier']} on {d['speed']} ({d['use']}, backup {d['backup']})"
        if self.kind == "runtime":
            where = ("this project's VM (built and runs here, kept running)" if d["kind"] == "vm"
                     else f"{d.get('target') or d['kind']} ({d['kind']})")
            return f"runtime: {where}, {d.get('vcpu', '?')} vCPU / {d.get('memory_gib', '?')} GiB / {d.get('disk_gib', '?')} GiB" + \
                   (" + GPU" if d.get("gpu") else "")
        if self.kind == "flow":
            return f"firewall: {d['src']} -> {d['dst']}" + (f" :{d['port']}" if d.get("port") else "")
        if self.kind == "route":
            return f"route: {d['name']} -> :{d['port']} ({'LAN only' if d['lan_only'] else 'public'})"
        if self.kind == "llm":
            return f"AI key: {d['models']}"
        if self.kind == "gpu":
            return f"GPU slot: priority {d['priority']}, {d['count']} GPU" + (", on demand (scaled to zero when idle)" if d["on_demand"] else "")
        if self.kind == "model":
            return f"model {d['name']} ({d['model_kind']})" + (f" from {d['source']}" if d.get("source") else "")
        if self.kind == "connection":
            arrow = f"{d['target']} -> this app" if d["direction"] == "from" else f"this app -> {d['target']}"
            return f"connection: {arrow}" + (f" :{d['port']}/{d['protocol']}" if d.get("port") else "")
        if self.kind == "integration":
            return f"integration: {d['service']}" + (f" ({d['params']})" if d.get("params") else "")
        if self.kind == "request":
            return f"request to the owner: {d['text']}"
        if self.kind == "secrets":
            return "secrets from Vault on the VM: " + ", ".join(f"{e['as']} ({e['vault']})" for e in d["entries"])
        if self.kind == "provides":
            return f"provides {d['service']} on :{d['port']} to other projects (keys in {d['keys_file']})"
        if self.kind == "kvm":
            return "KVM on the project VM: hardware virtualization for the guest (/dev/kvm, dev user in group kvm)"
        if self.kind == "backup":
            return "backup: this VM, the standard VM policy" if d["on"] else "backup: excluded (backup: false)"
        return f"{self.kind} {self.key}"


def _item(item_kind: str, item_key: str, /, **spec: Any) -> Item:
    return Item(item_kind, item_key, tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in spec.items())))


def resolve(raw: dict | None, settings=None, project: str | None = None) -> list[Item]:
    """Pure: validate `needs:` and turn it into concrete items using the storage policy from settings.
    Raises NeedsError listing every problem."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise NeedsError("needs must be a mapping")
    problems: list[str] = []
    items: list[Item] = []
    get = (lambda k, d=None: settings.get(k, d)) if settings else (lambda k, d=None: d)
    unknown = set(raw) - {"runtime", "storage", "network", "route", "llm", "links", "gpu", "models", "connections",
                          "integrations", "requests", "provides", "secrets"}
    if unknown:
        problems.append(f"unknown needs: {', '.join(sorted(unknown))}")
    rt = raw.get("runtime") or {}
    targets = get("deploy.targets") or {}
    target = rt.get("target") or (get("deploy.default") if rt and "kind" not in rt else None)
    if target is not None and targets and target not in targets:
        problems.append(f"runtime target '{target}': one of {', '.join(targets)}")
        target = None
    tkind = (targets.get(target) or {}).get("kind") if target else None
    kind = {"docker-host": "docker"}.get(tkind, tkind) or rt.get("kind", "vm")
    if kind not in RUNTIMES:
        problems.append(f"runtime kind must be one of {', '.join(RUNTIMES)}")
        kind = "vm"
    if "kvm" in rt:
        if not isinstance(rt["kvm"], bool):
            problems.append("runtime kvm: true or false")
        elif rt["kvm"]:
            items.append(_item("kvm", "vm", on=True))      # the project VM itself, whatever the deploy target
    if rt:
        spec = {"kind": kind, **({"target": target} if target else {})}
        for k, lo, hi in (("vcpu", 1, 64), ("memory_gib", 1, 512), ("disk_gib", 10, 4096)):
            if k in rt:
                try:
                    v = int(rt[k])
                except (TypeError, ValueError):
                    problems.append(f"runtime {k}: a whole number")
                    continue
                if not lo <= v <= hi:
                    problems.append(f"runtime {k}: {lo}-{hi}")
                spec[k] = v
        if rt.get("gpu"):
            spec["gpu"] = True
        items.append(_item("runtime", "runtime", **spec))
        if kind == "vm":                    # VM backups: one policy for every VM; a project can only opt out
            if "backup" in rt and not isinstance(rt["backup"], bool):
                problems.append("runtime backup: true or false")
            items.append(_item("backup", "vm", on=rt.get("backup", True) is not False))
    policy = {**DEFAULT_POLICY.get(kind, DEFAULT_POLICY["vm"]), **(get("needs.storage.policy") or {}).get(kind, {})}
    seen = set()
    for s in raw.get("storage") or []:
        name, use = str(s.get("name", "")), s.get("use")
        if not NAME_RE.match(name):
            problems.append(f"storage '{name}': lowercase letters, digits and '-'")
        if name in seen:
            problems.append(f"storage '{name}' declared twice")
        seen.add(name)
        if use not in USES:
            problems.append(f"storage '{name}': use must be one of {', '.join(USES)}")
            continue
        try:
            size = int(s.get("size_gib"))
        except (TypeError, ValueError):
            problems.append(f"storage '{name}': size_gib, a whole number")
            continue
        if not 1 <= size <= 20000:
            problems.append(f"storage '{name}': size_gib 1-20000")
        tier, speed = policy[use]
        tier, speed = s.get("tier", tier), s.get("speed", speed)          # explicit override, still checked below
        if use in ("database", "sqlite") and tier == "nfs":
            problems.append(f"storage '{name}': a {use} never goes on NFS (file locking corrupts it)")
        backup = s.get("backup", BACKUP_DEFAULT[use])
        if backup not in ("critical", "standard", "none"):
            problems.append(f"storage '{name}': backup must be critical, standard or none")
        items.append(_item("storage", name, use=use, size_gib=size, tier=tier, speed=speed, backup=backup,
                           access=s.get("access", "rw")))
    for f in raw.get("network") or []:
        if "to" in f:
            dst = str(f["to"])
            any_port = ANYPORT_RE.match(dst)
            if any_port:
                dst, port = "internet", int(any_port.group(2))
                items.append(_item("flow", f"out:internet:{port}", src="runtime", dst="internet", port=port))
                continue
            if dst not in ("storage", "llm") and not HOSTPORT_RE.match(dst):
                problems.append(f"network to '{dst}': storage, llm, host:port or *:port (internet)")
            items.append(_item("flow", f"out:{dst}", src="runtime", dst=dst, port=f.get("port")))
        elif "from" in f:
            src = str(f["from"])
            if src not in ("lan", "internet") and not re.match(r"^[a-z0-9.-]+$", src):
                problems.append(f"network from '{src}': lan, internet or a host")
            try:
                port = int(f.get("port"))
            except (TypeError, ValueError):
                problems.append(f"network from '{src}': port, a number")
                continue
            items.append(_item("flow", f"in:{src}:{port}", src=src, dst="runtime", port=port))
        else:
            problems.append("network entries need 'to' or 'from'")
    routes = raw.get("route") or []
    for r in ([routes] if isinstance(routes, dict) else routes):       # one route or a list of them
        if not isinstance(r, dict):
            problems.append("route entries need name and port")
            continue
        name = str(r.get("name", ""))
        if not NAME_RE.match(name):
            problems.append(f"route name '{name}': lowercase letters, digits and '-'")
        try:
            port = int(r.get("port"))
        except (TypeError, ValueError):
            problems.append("route port: a number")
            port = 0
        lan = bool(r.get("lan_only", not r.get("public", False)))
        # public (internet) routes only for deploy kinds allowed to publish (default: Kubernetes); a VM app is internal
        public_kinds = get("needs.public.kinds") or ["k8s"]
        if not lan and kind not in public_kinds:
            problems.append(f"route '{name}' is public, but {kind} apps are internal only (public: {', '.join(public_kinds)} "
                            "deploy targets); keep it LAN-only or deploy to a Kubernetes target")
            lan = True
        login = r.get("login", get("needs.public.default_groups") or ["admin"]) if not lan else r.get("login")
        if login is not None and not (login is False or (isinstance(login, list) and all(isinstance(g, str) for g in login))):
            problems.append(f"route '{name}' login: a list of groups (e.g. [admin, household]) or false")
        if not any(i.kind == "flow" and i.get("dst") == "runtime" and i.get("port") == port for i in items):
            items.append(_item("flow", f"in:{'lan' if lan else 'internet'}:{port}", src="lan" if lan else "internet",
                               dst="runtime", port=port))                # a route implies its own inbound flow
        tile = {k: str(r[k]) for k in ("title", "description", "icon", "health") if r.get(k)}
        items.append(_item("route", name, name=name, port=port, lan_only=lan, tile=tile, login=login, homepage=r.get("homepage", True) is not False))
    for ln in raw.get("links") or []:          # dashboard tiles for things opened on the VM directly: give the PORT,
        ok = isinstance(ln, dict) and ln.get("title") and (                       # ShipOps fills in the VM's name
            str(ln.get("port", "")).isdigit() or str(ln.get("url", "")).startswith(("http://", "https://")))
        if not ok:
            problems.append("links entries need title and port (or a full http(s) url)")
            continue
        items.append(_item("link", str(ln["title"]), **{k: str(ln[k]) for k in ("title", "url", "port", "path", "scheme", "description", "icon") if ln.get(k)}))
    if raw.get("llm"):
        m = raw["llm"].get("models", "local")
        if not (m in ("local", "all") or isinstance(m, list)):
            problems.append("llm models: local, all or a list")
        items.append(_item("llm", "llm", models=m))
        if not any(i.kind == "flow" and i.get("dst") == "llm" for i in items):
            items.append(_item("flow", "out:llm", src="runtime", dst="llm", port=None))
    items += _extended(raw, kind, get, problems, project)
    if any(i.kind == "storage" and i.get("tier") == "nfs" for i in items) and \
            not any(i.kind == "flow" and i.get("dst") == "storage" for i in items):
        items.append(_item("flow", "out:storage", src="runtime", dst="storage", port=None))   # NFS implies the flow
    if problems:
        raise NeedsError("; ".join(problems))
    return items


GPU_PRIORITIES = ("low", "normal", "high")
MODEL_KINDS = ("llm", "tts", "stt", "embeddings", "other")
TARGET_RE = re.compile(r"^(ns:[a-z0-9-]{1,63}|lan|internet|[a-z][a-z0-9-]{1,62}|\d{1,3}(\.\d{1,3}){3}(/\d{1,2})?|[a-z0-9.-]+:\d{1,5})$")


def _extended(raw: dict, kind: str, get, problems: list[str], project: str | None = None) -> list[Item]:
    """gpu, models, connections, integrations, requests (validated; provisioned by apply.py)."""
    import hashlib
    items: list[Item] = []
    g = raw.get("gpu")
    if g:
        g = {"priority": "normal"} if g is True else g
        if not isinstance(g, dict):
            problems.append("gpu: true or {priority, on_demand}")
        else:
            pr = g.get("priority", "normal")
            if pr not in GPU_PRIORITIES:
                problems.append(f"gpu priority: one of {', '.join(GPU_PRIORITIES)}")
            try:
                count = int(g.get("count", 1))
            except (TypeError, ValueError):
                count = 0
            if not 1 <= count <= 4:
                problems.append("gpu count: 1-4")
            items.append(_item("gpu", "gpu", priority=pr, count=count, on_demand=g.get("on_demand", True) is not False, runtime=kind))
    seen = set()
    for m in raw.get("models") or []:
        m = {"name": m} if isinstance(m, str) else m
        if not isinstance(m, dict) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,120}", str(m.get("name", ""))):
            problems.append(f"models: each needs a name (got {m!r})")
            continue
        mk = m.get("kind", "llm")
        if mk not in MODEL_KINDS:
            problems.append(f"model {m['name']}: kind one of {', '.join(MODEL_KINDS)}")
        if m["name"] in seen:
            problems.append(f"model {m['name']} listed twice")
        seen.add(m["name"])
        spec = {"name": m["name"], "model_kind": mk}
        if m.get("source"):
            spec["source"] = str(m["source"])[:300]
        if m.get("revision") is not None:
            spec["revision"] = str(m["revision"])
            if not re.fullmatch(r"[0-9a-f]{40}", spec["revision"]):
                problems.append(f"model {m['name']}: revision is the full commit SHA of the model repository")
        if m.get("licence") or m.get("license"):
            spec["licence"] = str(m.get("licence") or m["license"])[:100]
        if m.get("size_gib") is not None:
            try:
                spec["size_gib"] = int(m["size_gib"])
            except (TypeError, ValueError):
                problems.append(f"model {m['name']}: size_gib a whole number")
        items.append(_item("model", m["name"], **spec))
    for c in raw.get("connections") or []:
        if not isinstance(c, dict) or len({"allow_from", "allow_to"} & set(c)) != 1:
            problems.append("connections: each entry is {allow_from: X} or {allow_to: X}, with an optional port")
            continue
        direction = "from" if "allow_from" in c else "to"
        target = str(c.get(f"allow_{direction}", "")).strip()
        if not TARGET_RE.match(target):
            problems.append(f"connection {direction} '{target}': a project name, ns:<namespace>, lan, a CIDR or host:port")
            continue
        port = c.get("port")
        if port is not None:
            try:
                port = int(port)
                assert 1 <= port <= 65535
            except (TypeError, ValueError, AssertionError):
                problems.append(f"connection {direction} {target}: port 1-65535")
                continue
        proto = str(c.get("protocol", "TCP")).upper()
        if proto not in ("TCP", "UDP"):
            problems.append(f"connection {direction} {target}: protocol TCP or UDP")
        items.append(_item("connection", f"{direction}:{target}:{port or 'any'}", direction=direction, target=target,
                           port=port, protocol=proto))
    known = get("needs.integrations") or {}
    for it in raw.get("integrations") or []:
        if not isinstance(it, dict) or not it.get("service"):
            problems.append("integrations: each entry needs service: <name>")
            continue
        svc = str(it["service"])
        if known and svc not in known and not re.match(r"^[a-z][a-z0-9-]{1,40}$", svc):
            problems.append(f"integration '{svc}': one of {', '.join(sorted(known))} (settings needs.integrations) "
                            "or a service another project provides")
            continue
        params = {k: str(v)[:200] for k, v in it.items() if k != "service" and isinstance(v, (str, int, float, bool))}
        ident = params.get("channel") or params.get("name") or params.get("id")      # the thing registered, not its details
        key = f"{svc}:" + (re.sub(r"[^a-z0-9-]+", "-", ident.lower()).strip("-")[:40] if ident else
                           hashlib.sha256(repr(sorted(params.items())).encode()).hexdigest()[:8])
        items.append(_item("integration", key, service=svc, params="; ".join(f"{k}={v}" for k, v in sorted(params.items()))))
    from . import provides as providesmod
    offered, pp = providesmod.validate(raw.get("provides"))
    problems += pp
    for o in offered:
        items.append(_item("provides", o["service"], **o))
    from . import vmsecrets
    sec, sp = vmsecrets.validate(raw.get("secrets"), list(get("needs.secrets.allowed") or []), project or "{project}")
    problems += sp
    if sec:
        items.append(_item("secrets", vmsecrets.refs_id(sec), entries=sec))
    for r in raw.get("requests") or []:
        t = str(r).strip()
        if not 5 <= len(t) <= 500:
            problems.append("requests: each a sentence (5-500 characters)")
            continue
        items.append(_item("request", hashlib.sha256(t.encode()).hexdigest()[:10], text=t))
    return items


@dataclass
class Plan:
    add: list[Item] = field(default_factory=list)
    change: list[tuple[Item, Item]] = field(default_factory=list)      # (old, new)
    remove: list[Item] = field(default_factory=list)

    def empty(self) -> bool:
        return not (self.add or self.change or self.remove)

    def lines(self) -> list[str]:
        out = [f"+ {i.describe()}" for i in self.add]
        for old, new in self.change:
            out.append(f"~ {new.describe()}   (was: {old.describe().split(': ', 1)[-1]})")
        out += [f"- {i.describe()}   (needs a separate OK{'; storage only on retire' if i.kind == 'storage' else ''})"
                for i in self.remove]
        return out


def diff(current: list[Item], wanted: list[Item]) -> Plan:
    """Pure: what has to change to go from `current` to `wanted`. Storage may grow, never shrink in place."""
    cur = {(i.kind, i.key): i for i in current}
    new = {(i.kind, i.key): i for i in wanted}
    plan = Plan()
    for k, i in new.items():
        if k not in cur:
            plan.add.append(i)
        elif cur[k] != i:
            plan.change.append((cur[k], i))
    plan.remove = [i for k, i in cur.items() if k not in new]
    return plan


def shrink_problems(plan: Plan) -> list[str]:
    """Changes ShipOps refuses: a smaller storage size or a different tier would lose data in place."""
    out = []
    for old, new in plan.change:
        if old.kind == "storage":
            if new.get("size_gib") < old.get("size_gib"):
                out.append(f"storage {new.key}: {old.get('size_gib')} -> {new.get('size_gib')} GiB would shrink it (not done in place)")
            if new.get("tier") != old.get("tier"):
                out.append(f"storage {new.key}: moving {old.get('tier')} -> {new.get('tier')} needs a migration, not an edit")
    return out


# --- what exists (recorded in the registry when ShipOps made it) and reading the repo -------------------------------
def to_json(items: list[Item]) -> list:
    return [[i.kind, i.key, [list(p) for p in i.spec]] for i in items]


def from_json(rows: list | None) -> list[Item]:
    return [Item(k, key, tuple((a, tuple(b) if isinstance(b, list) else b) for a, b in spec)) for k, key, spec in rows or []]


def project_from_repo(gh, repo: str, ref: str) -> dict | None:
    """Read a single revision so project metadata and needs refer to the same commit."""
    import yaml
    text = gh.file(repo, "project.yaml", ref)
    if text is None:
        return None
    doc = yaml.safe_load(text) or {}
    if not isinstance(doc, dict):
        raise NeedsError("project.yaml must be a mapping")
    return doc


def from_repo(gh, repo: str, ref: str = "main") -> dict:
    """The `needs:` section of project.yaml in the repo at `ref` (a branch, tag or commit)."""
    return (project_from_repo(gh, repo, ref) or {}).get("needs") or {}


def volume(settings, speed: str) -> str | None:
    """The NAS volume for a speed class (needs.storage.volumes.fast|bulk)."""
    return ((settings.get("needs.storage.volumes") if settings else None) or {}).get(speed)
