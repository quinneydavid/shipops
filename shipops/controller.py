"""The controller: keeps every project VM in the right state. Decisions are pure functions (unit-tested); the CLI
probes the VMs, asks `decide`, and carries the actions out.

States: active (base size or above) -> warm (floor size, still on) -> cold (powered off) ; retired only on request.
Small by default: every VM runs at the BASE size (settings vm.base_size, default s); the project's own
size is its CEILING. It grows one step at a time (s -> m -> l, never past the ceiling) only when it needs to: an agent
is working and the VM is short of CPU or memory for two ticks in a row.
  tick (every ~5 min):   live (hot-add): back to base when an agent starts on a warm VM; one step up under pressure
  nightly (03:00 local): shrink idle VMs to the floor (power cycle; also takes pending reboots)
                         power off VMs idle for `cold_days` that serve nothing (keep_on); the next change starts them
                         optional morning pre-warm handled by `morning` (to the base size, not the ceiling)
  hourly:                login health + reachability (recorded for the dashboard)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

# Token use from Claude Code's own transcripts (~/.claude/projects/<dir>/*.jsonl, usage on assistant messages),
# counted once per message (a message spans several lines), ccusage's definition: input + output + cache writes +
# cache reads. Today = the VM's local date (owner's timezone). Shipped base64 so PROBE's .format() braces stay simple.
TOKENS_PY = r"""
import json, os, sys, time, glob, datetime
root, name = sys.argv[1], sys.argv[2]
seen, total, today = set(), 0, 0
day = time.strftime("%Y-%m-%d")
keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
dated = True
for f in glob.iglob(os.path.join(root, name, "*.jsonl")):
    with open(f, errors="replace") as stream:
        for line in stream:
            try:
                d = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(d, dict) or d.get("type") != "assistant":
                continue
            m = d.get("message")
            u = m.get("usage") if isinstance(m, dict) else None
            if not isinstance(u, dict):
                continue
            key = (m.get("id"), d.get("requestId"))
            if not any(key) or not all(v is None or isinstance(v, str) for v in key) or key in seen:
                continue
            values = [u[k] for k in keys if u.get(k) is not None]
            if not values:
                continue
            if any(type(v) is not int or v < 0 for v in values):
                # A partial sum would turn later corrections into apparent spend.
                print("null null")
                sys.exit()
            seen.add(key)
            n = sum(values)
            total += n
            try:
                stamp = datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
                if stamp.astimezone().strftime("%Y-%m-%d") == day:
                    today += n
            except (KeyError, AttributeError, ValueError, OverflowError, OSError):
                if n:
                    dated = False
# An empty transcript or a session with only user messages has no meter reading.
# A real all-zero usage object is a valid sample.
print(total if seen else "null", today if seen and dated else "null")
"""
TOKENS_B64 = __import__("base64").b64encode(TOKENS_PY.encode()).decode()

# Builds on the VM itself (projects that don't release through the lab build service): the repo's newest release tags
# and the newest entries in its dist/ folder. Read locally on the VM, so it needs no access to the repo's host.
VM_BUILDS_PY = r"""
import json, os, subprocess, sys
repo = sys.argv[1]
fmt = "%(refname:short)%09%(creatordate:unix)%09%(if)%(*objectname)%(then)%(*objectname:short)%(else)%(objectname:short)%(end)%09%(contents:subject)"
try:
    out = subprocess.run(["git", "-C", repo, "for-each-ref", "refs/tags", "--sort=-creatordate", "--count=10", "--format=" + fmt],
                         capture_output=True, text=True, timeout=15).stdout
except Exception:
    out = ""
tags = []
for line in out.splitlines():
    f = line.split("\t", 3) + [""] * 4
    if f[0]:
        tags.append({"tag": f[0], "t": int(f[1] or 0), "sha": f[2], "subject": f[3][:120]})
arts = []
d = os.path.join(repo, "dist")
try:
    for e in os.scandir(d):
        st = e.stat()
        arts.append({"name": e.name + ("/" if e.is_dir() else ""), "size": st.st_size if e.is_file() else None, "t": int(st.st_mtime)})
except OSError:
    pass
arts.sort(key=lambda a: -a["t"])
print(json.dumps({"tags": tags, "artifacts": arts[:8]}, separators=(",", ":")))
"""
VM_BUILDS_B64 = __import__("base64").b64encode(VM_BUILDS_PY.encode()).decode()

PROBE = r"""
p="{path}"
la=$(cut -d' ' -f1 /proc/loadavg)
cl=$(tmux list-clients {clients_target} 2>/dev/null | wc -l)
ag=$(tmux display-message -p -t {name}:0 '#{{pane_current_command}}' 2>/dev/null)
rb=$([ -f /var/run/reboot-required ] && echo 1 || echo 0)
lc=$(git -C "$p" log -1 --format=%ct 2>/dev/null || echo 0)
nc=$(nproc)
mu=$(awk '/MemTotal/{{t=$2}}/MemAvailable/{{a=$2}}END{{printf "%d", (t-a)*100/t}}' /proc/meminfo)
sa=$(pgrep -c -x 'claude|opencode' 2>/dev/null); sa=${{sa:-0}}   # -x: process name (-f matched this probe)
wt=$(grep -lx waiting "$HOME"/.shipops/agents/* 2>/dev/null | wc -l)   # sessions whose turn is over (hooks)
ct=$(git -C "$p" rev-list --all --count --since=midnight 2>/dev/null); ct=${{ct:-null}}   # VM clock = owner's timezone
read -r tk tt <<<"$(echo {tokens_b64} | base64 -d | python3 - "$HOME/.claude/projects" '{token_glob}' 2>/dev/null)"; tk=${{tk:-null}}; tt=${{tt:-null}}
quota=$(/usr/local/bin/shipops-quota --read 2>/dev/null); [ -n "$quota" ] || quota='{{}}'
la2=$(stat -c %Y "$p/.git/index" 2>/dev/null || echo 0)
dk=$(timeout 5 docker ps -q 2>/dev/null | wc -l)   # running containers: something may be served from here
vb=$(echo {vm_builds_b64} | base64 -d | python3 - "$p" 2>/dev/null); [ -n "$vb" ] || vb='{{}}'
au=$("$(command -v claude || echo "$HOME/.local/bin/claude")" auth status --json 2>/dev/null | tr -d '\n'); [ -n "$au" ] || au='{{}}'
printf '{{"load":%s,"cpus":%s,"mem_pct":%s,"agents":%s,"waiting":%s,"clients":%s,"agent":"%s","reboot":%s,"last_commit":%s,"last_index":%s,"containers":%s,"commits_today":%s,"tokens":%s,"tokens_today":%s,"auth":%s,"vm_builds":%s,"quota":%s}}\n' \
  "$la" "$nc" "$mu" "$sa" "$wt" "$cl" "$ag" "$rb" "$lc" "$la2" "$dk" "$ct" "$tk" "$tt" "$au" "$vb" "$quota"
"""


@dataclass
class Probe:
    load: float = 0.0
    clients: int = 0
    agent: str = ""
    reboot: bool = False
    last_commit: float = 0.0
    last_index: float = 0.0
    containers: int = 0         # running docker containers
    auth: dict = field(default_factory=dict)
    cpus: int = 1
    mem_pct: int = 0
    agents: int = 0
    waiting: int = 0            # agents whose turn is over: waiting for the owner (capped at agents)
    commits_today: int = 0
    tokens: int = 0
    tokens_today: int = 0
    quota: dict = field(default_factory=dict)
    measured: bool = False
    has_tokens: bool = False
    has_today: bool = False
    has_commits: bool = False
    vm_builds: dict = field(default_factory=dict)   # adopted VMs: release tags + dist/ entries

    @property
    def busyness(self) -> str:
        """For the dashboard / War Room: idle | light | busy | overloaded (load per CPU)."""
        per = self.load / max(self.cpus, 1)
        return "idle" if per < 0.1 else "light" if per < 0.5 else "busy" if per < 1.0 else "overloaded"

    @property
    def working(self) -> int:
        return max(0, self.agents - self.waiting)

    @property
    def agent_running(self) -> bool:
        return self.agent in ("claude", "node", "opencode")


def probe_command(name: str, path: str | None = None, any_session: bool = False) -> str:
    """The probe for a project VM. Adopted VMs: their own repo path, and clients of any tmux session count."""
    # Claude Code names a session folder after the working directory, '/' -> '-'
    token_glob = ("*" + path.replace("$HOME", "*").replace("/", "-")) if path else f"*shipops-{name}"
    return PROBE.format(name=name, tokens_b64=TOKENS_B64, vm_builds_b64=VM_BUILDS_B64, path=path or f"$HOME/shipops/{name}",
                        clients_target="" if any_session else f"-t {name}", token_glob=token_glob)


def parse_probe(raw: str) -> Probe:
    try:
        d = json.loads(raw.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return Probe()
    if not isinstance(d, dict):
        return Probe()

    def token_count(key):
        value = d.get(key)
        return value if type(value) is int and 0 <= value < 2**53 else None

    tokens, today = token_count("tokens"), token_count("tokens_today")
    return Probe(measured=type(d.get("load")) in (float, int), has_tokens=tokens is not None,
                 has_today=today is not None, has_commits=type(d.get("commits_today")) is int,
                 quota=d.get("quota") if isinstance(d.get("quota"), dict) else {}, load=float(d.get("load") or 0), clients=int(d.get("clients") or 0), agent=str(d.get("agent") or ""),
                 reboot=bool(d.get("reboot")), last_commit=float(d.get("last_commit") or 0),
                 last_index=float(d.get("last_index") or 0), containers=int(d.get("containers") or 0), auth=d.get("auth") or {},
                 cpus=int(d.get("cpus") or 1), mem_pct=int(d.get("mem_pct") or 0), agents=int(d.get("agents") or 0),
                 waiting=min(int(d.get("waiting") or 0), int(d.get("agents") or 0)),   # crashed sessions leave files
                 commits_today=int(d.get("commits_today") or 0), tokens=tokens or 0,
                 tokens_today=today or 0,
                 vm_builds=d.get("vm_builds") if isinstance(d.get("vm_builds"), dict) else {})


def telemetry(probe, previous, now):
    """Keep the probe timestamp distinct from unrelated registry updates."""
    if not probe or not probe.measured:
        return {"probe_ok": False}
    out = {"probe_ok": True, "probe_at": now, "busyness": probe.busyness, "load": probe.load, "cpus": probe.cpus,
           "mem_pct": probe.mem_pct, "agents": probe.agents, "agents_waiting": probe.waiting,
           "commits_today": probe.commits_today if probe.has_commits else None, "quota": probe.quota,
           "tokens": probe.tokens if probe.has_tokens else None, "tokens_today": probe.tokens_today if probe.has_today else None,
           "tokens_per_minute": None}
    before = previous.get("tokens")
    elapsed = now - (previous.get("probe_at") or 0)
    if previous.get("probe_ok") is not False and probe.has_tokens and type(before) is int and probe.tokens >= before and 0 < elapsed <= 900:
        out["tokens_per_minute"] = round(60 * (probe.tokens - before) / elapsed)
    return out


@dataclass
class VmState:
    name: str
    power: str                  # ON | OFF
    vcpu: int
    memory_gib: int
    full_vcpu: int
    full_memory_gib: int
    last_activity: float        # registry: last change/session/login/probe-busy time
    probe: Probe | None = None
    serving: bool = False       # the app runs on this VM for real (needs.runtime: vm): never stopped or shrunk when idle
    pressure_ticks: int = 0     # consecutive ticks (before this one) that saw the VM short of CPU or memory
    can_grow: bool = False      # a bigger size under the ceiling exists
    keep_on: bool = False       # others use something on this VM (serves()): may shrink when idle, never powered off
    pinned: bool = False        # its own base size (vm.base_sizes): brought up to it while ON, busy or not


@dataclass
class Policy:
    floor_vcpu: int = 1
    floor_memory_gib: int = 2
    idle_hours_for_warm: float = 6
    cold_days: float = 3
    busy_load: float = 0.8      # load average that counts as "agent working"
    pressure_load_per_cpu: float = 0.85   # load per vCPU that counts as short of CPU
    pressure_mem_pct: int = 85            # memory use that counts as short of memory
    pressure_ticks: int = 2               # this many ticks in a row before growing a step


def is_busy(p: Probe | None, policy: Policy) -> bool:
    return bool(p) and (p.clients > 0 or (p.agent_running and p.load >= policy.busy_load))


def worked(p: Probe | None, previous: dict, policy: Policy) -> bool:
    """Pure: someone worked on the VM since the last look: it is busy, or its agents used tokens (a quiet agent that
    waits for the model has almost no load)."""
    before = previous.get("tokens")
    return is_busy(p, policy) or bool(p and p.has_tokens and type(before) is int and p.tokens > before)


def serves(extra: dict) -> bool:
    """Pure: other people or projects use something on this VM (a route or tile to it, a service it offers)."""
    return bool(extra.get("serving") or extra.get("routes") or extra.get("provides"))


def activity_time(vm: VmState, now: float, policy: Policy) -> float:
    t = vm.last_activity
    if vm.probe:
        t = max(t, vm.probe.last_commit)     # not the git index: a plain `git status` touches it
        if is_busy(vm.probe, policy):
            t = now
    return t


def under_pressure(p: Probe | None, policy: Policy) -> bool:
    """Pure: an agent is working and the VM is short of CPU (load per vCPU) or memory."""
    if not p or not p.agent_running:
        return False
    return p.load / max(p.cpus, 1) >= policy.pressure_load_per_cpu or p.mem_pct >= policy.pressure_mem_pct


def decide_tick(vm: VmState, now: float, policy: Policy) -> list[str]:
    """Live scale-up only. Never shrinks (that needs a power cycle and waits for the night).
    scale-up = back to the base size (full_*) when an agent works on a smaller (warm) VM;
    grow     = one size step up (under the ceiling) after `pressure_ticks` ticks in a row short of CPU or memory."""
    if vm.power != "ON":
        return []
    if vm.pinned and (vm.vcpu < vm.full_vcpu or vm.memory_gib < vm.full_memory_gib):
        return ["scale-up"]            # a pinned base is wanted before the load comes (a build that needs it all)
    if not is_busy(vm.probe, policy):
        return []
    if vm.vcpu < vm.full_vcpu or vm.memory_gib < vm.full_memory_gib:
        return ["scale-up"]
    if vm.can_grow and under_pressure(vm.probe, policy) and vm.pressure_ticks + 1 >= policy.pressure_ticks:
        return ["grow"]
    return []


def ladder(sizes: dict[str, dict]) -> list[str]:
    """Pure: the size names smallest first (by vCPU, then memory); 'floor' is not a size you run at."""
    return sorted((k for k in sizes if k != "floor"), key=lambda k: (sizes[k]["vcpu"], sizes[k]["memory_gib"]))


def base_and_ceiling(sizes: dict[str, dict], project_size: str | None, base_size: str = "s") -> tuple[str, str]:
    """Pure: (base, ceiling). The project's size is its ceiling; the base is vm.base_size, never above the ceiling."""
    order = ladder(sizes)
    ceiling = project_size if project_size in sizes and project_size != "floor" else "m"
    base = base_size if base_size in sizes else "s"
    if order.index(base) > order.index(ceiling):
        base = ceiling
    return base, ceiling


def next_step(sizes: dict[str, dict], vcpu: int, memory_gib: int, ceiling: str) -> str | None:
    """Pure: the smallest size above the VM's current CPU/memory, up to the ceiling (None: already at the ceiling)."""
    order = ladder(sizes)
    for k in order[: order.index(ceiling) + 1]:
        if sizes[k]["vcpu"] > vcpu or sizes[k]["memory_gib"] > memory_gib:
            if sizes[k]["vcpu"] >= vcpu and sizes[k]["memory_gib"] >= memory_gib:
                return k
    return None


def decide_nightly(vm: VmState, now: float, policy: Policy) -> list[str]:
    idle_s = now - activity_time(vm, now, policy)
    if vm.power != "ON":
        return []
    if vm.serving:                     # the project VM is the app's home: only take a pending reboot at night
        return ["reboot"] if vm.probe and vm.probe.reboot else []
    # Off only when we could look at it: an unreachable VM may be running something we cannot see.
    if idle_s >= policy.cold_days * 86400 and vm.probe and not vm.keep_on and not vm.probe.containers:
        return ["power-off"]
    if idle_s >= policy.idle_hours_for_warm * 3600:
        if (vm.vcpu > policy.floor_vcpu or vm.memory_gib > policy.floor_memory_gib) and not vm.pinned:
            return ["shrink"]          # (a pinned VM keeps its size: the next tick would only grow it back)          # shrink = shutdown, resize to floor, start (pending reboot taken too)
        if vm.probe and vm.probe.reboot:
            return ["reboot"]
    return []


def decide_morning(vm: VmState, now: float, policy: Policy, active_within_hours: float = 30) -> list[str]:
    """Optional pre-warm: VMs used in the last day get their full size back before the first prompt."""
    if vm.power == "ON" and now - vm.last_activity <= active_within_hours * 3600 and (
            vm.vcpu < vm.full_vcpu or vm.memory_gib < vm.full_memory_gib):
        return ["scale-up"]
    return []
