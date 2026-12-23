import json
import time

from shipops import controller as c

H = 3600
NOW = 1_800_000_000.0
POL = c.Policy()


def vm(power="ON", vcpu=8, mem=16, idle_h=0.0, probe=None):
    return c.VmState(name="gt8", power=power, vcpu=vcpu, memory_gib=mem, full_vcpu=8, full_memory_gib=16,
                     last_activity=NOW - idle_h * H, probe=probe)


def busy():
    return c.Probe(load=2.5, agent="claude")


def test_tick_scales_up_busy_small_vm():
    assert c.decide_tick(vm(vcpu=1, mem=2, probe=busy()), NOW, POL) == ["scale-up"]


def test_tick_never_shrinks_and_ignores_idle():
    assert c.decide_tick(vm(vcpu=1, mem=2, probe=c.Probe(load=0.1, agent="claude")), NOW, POL) == []
    assert c.decide_tick(vm(probe=busy()), NOW, POL) == []
    assert c.decide_tick(vm(power="OFF", vcpu=1, mem=2, probe=busy()), NOW, POL) == []


def test_tick_attached_human_counts_as_busy():
    assert c.decide_tick(vm(vcpu=1, mem=2, probe=c.Probe(clients=1)), NOW, POL) == ["scale-up"]


def test_nightly_shrinks_idle_full_size_vm():
    assert c.decide_nightly(vm(idle_h=7), NOW, POL) == ["shrink"]


def test_nightly_leaves_recently_used_vm():
    assert c.decide_nightly(vm(idle_h=2), NOW, POL) == []


def test_nightly_recent_commit_counts_as_activity():
    p = c.Probe(last_commit=NOW - 1 * H)
    assert c.decide_nightly(vm(idle_h=30, probe=p), NOW, POL) == []


def test_nightly_powers_off_cold_vm():
    assert c.decide_nightly(vm(idle_h=15 * 24, vcpu=1, mem=2, probe=c.Probe()), NOW, POL) == ["power-off"]


def test_nightly_reboots_warm_vm_with_pending_reboot():
    assert c.decide_nightly(vm(idle_h=8, vcpu=1, mem=2, probe=c.Probe(reboot=True)), NOW, POL) == ["reboot"]


def test_morning_prewarm():
    assert c.decide_morning(vm(idle_h=12, vcpu=1, mem=2), NOW, POL) == ["scale-up"]
    assert c.decide_morning(vm(idle_h=50, vcpu=1, mem=2), NOW, POL) == []


def test_parse_probe():
    raw = json.dumps({"load": 1.5, "clients": 1, "agent": "claude", "reboot": 1, "last_commit": 5,
                      "last_index": 6, "auth": {"loggedIn": True}})
    p = c.parse_probe("noise\n" + raw)
    assert p.agent_running and p.reboot and p.clients == 1 and p.auth["loggedIn"]
    assert c.parse_probe("garbage").load == 0.0


def test_probe_script_formats():
    s = c.probe_command("gt8")
    assert "tmux list-clients -t gt8" in s and "{name}" not in s


def test_probe_script_is_valid_bash(tmp_path):
    import subprocess
    f = tmp_path / "p.sh"
    f.write_text(c.probe_command("gt8"))
    assert subprocess.run(["bash", "-n", str(f)]).returncode == 0


def test_busyness_levels():
    assert c.Probe(load=0.05, cpus=8).busyness == "idle"
    assert c.Probe(load=2, cpus=8).busyness == "light"
    assert c.Probe(load=6, cpus=8).busyness == "busy"
    assert c.Probe(load=12, cpus=8).busyness == "overloaded"
    p = c.parse_probe('{"load": 6, "cpus": 8, "mem_pct": 71, "agents": 4}')
    assert p.busyness == "busy" and p.mem_pct == 71 and p.agents == 4


def test_probe_counts_by_process_name_and_reads_commits_today():
    from shipops import controller
    assert "pgrep -c -x 'claude|opencode'" in controller.PROBE       # -f also counted the probe's own shell
    assert controller.TOKENS_B64 in controller.probe_command("demo") and "{" not in controller.TOKENS_B64
    assert "--since=midnight" in controller.PROBE
    p = controller.parse_probe('{"load":0.2,"cpus":2,"mem_pct":10,"agents":1,"clients":0,"agent":"claude",'
                               '"reboot":0,"last_commit":1,"last_index":1,"commits_today":3,"auth":{}}')
    assert p.agents == 1 and p.commits_today == 3


def test_token_script_counts_each_message_once(tmp_path):
    import json, subprocess, sys, time
    from shipops import controller
    d = tmp_path / "-home-dev-shipops-demo"; d.mkdir()
    now = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".000Z"
    msg = {"type": "assistant", "requestId": "r1", "timestamp": now,
           "message": {"id": "m1", "usage": {"input_tokens": 2, "output_tokens": 10, "cache_creation_input_tokens": 100,
                                             "cache_read_input_tokens": 1000}}}
    old = {**msg, "requestId": "r0", "timestamp": "2020-01-01T00:00:00.000Z", "message": {**msg["message"], "id": "m0"}}
    (d / "s.jsonl").write_text("\n".join(json.dumps(x) for x in (msg, msg, old, {"type": "user"})) + "\nnot json\n")
    out = subprocess.run([sys.executable, "-", str(tmp_path), "*shipops-demo"], input=controller.TOKENS_PY, capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["2224", "1112"]          # m1 once (duplicate line ignored) + m0 in total; only m1 today


def test_serving_vm_is_never_stopped_or_shrunk():
    from shipops import controller as c
    vm = c.VmState("garden", "ON", 8, 16, 8, 16, last_activity=0.0, serving=True)
    assert c.decide_nightly(vm, 365 * 86400, c.Policy()) == []          # a year idle: still left running
    vm.serving, vm.probe = False, c.Probe()
    assert c.decide_nightly(vm, 365 * 86400, c.Policy()) == ["power-off"]  # a plain build VM would be stopped


def test_probe_for_an_adopted_vm_uses_its_repo_and_any_session():
    from shipops import controller
    p = controller.probe_command("sdk", "/home/alex/example-sdk", any_session=True)
    assert 'p="/home/alex/example-sdk"' in p and "tmux list-clients  2>" in p and "'*-home-alex-example-sdk'" in p
    q = controller.probe_command("shop")
    assert 'p="$HOME/shipops/shop"' in q and "list-clients -t shop" in q and "'*shipops-shop'" in q
    assert '|| echo "$HOME/.local/bin/claude")" auth status' in q      # native installer: not on a non-interactive PATH
    raw = '{"load":1,"cpus":2,"vm_builds":{"tags":[{"tag":"v1.0","t":5,"sha":"abc","subject":"x"}],"artifacts":[]}}'
    assert controller.parse_probe(raw).vm_builds["tags"][0]["tag"] == "v1.0" and controller.parse_probe('{"load":1}').vm_builds == {}


# --- small by default (18 Nov): run at the base size, grow one step under pressure, up to the project's ceiling -----
from shipops import config as _config, controller


def _sizes():
    return {k: v for k, v in _config.SIZES_DEFAULT.items()}


def test_base_and_ceiling():
    s = _sizes()
    assert controller.ladder(s) == ["xs", "s", "m", "l"]
    assert controller.base_and_ceiling(s, "m") == ("s", "m")
    assert controller.base_and_ceiling(s, "l", "s") == ("s", "l")
    assert controller.base_and_ceiling(s, "xs", "s") == ("xs", "xs")          # base never above the ceiling
    assert controller.base_and_ceiling(s, None) == ("s", "m")


def test_next_step_up_to_the_ceiling():
    s = _sizes()
    assert controller.next_step(s, 4, 8, "l") == "m"
    assert controller.next_step(s, 8, 16, "l") == "l"
    assert controller.next_step(s, 8, 16, "m") is None
    assert controller.next_step(s, 1, 2, "m") == "xs"                         # from the floor, the next real size


def _vm(**k):
    base = dict(name="a", power="ON", vcpu=4, memory_gib=8, full_vcpu=4, full_memory_gib=8, last_activity=0,
                probe=controller.Probe(load=4.0, cpus=4, mem_pct=50, agent="claude"), can_grow=True)
    base.update(k)
    return controller.VmState(**base)


def test_grow_only_after_sustained_pressure_while_an_agent_works():
    pol = controller.Policy()
    assert controller.decide_tick(_vm(pressure_ticks=0), 0, pol) == []           # first tick under pressure: wait
    assert controller.decide_tick(_vm(pressure_ticks=1), 0, pol) == ["grow"]     # second in a row: one step up
    calm = controller.Probe(load=1.0, cpus=4, mem_pct=40, agent="claude")
    assert controller.decide_tick(_vm(pressure_ticks=5, probe=calm), 0, pol) == []
    full_mem = controller.Probe(load=1.0, cpus=4, mem_pct=92, agent="claude")
    assert controller.decide_tick(_vm(pressure_ticks=1, probe=full_mem), 0, pol) == ["grow"]
    assert controller.decide_tick(_vm(pressure_ticks=3, can_grow=False), 0, pol) == []   # at the ceiling
    idle = controller.Probe(load=4.0, cpus=4, mem_pct=95, agent="")
    assert not controller.under_pressure(idle, pol)                              # no agent: not our work, no growth
    warm = _vm(vcpu=1, memory_gib=2, pressure_ticks=0)
    assert controller.decide_tick(warm, 0, pol) == ["scale-up"]                  # warm VM, agent busy: back to base


def test_morning_prewarm_is_the_base_size():
    vm = _vm(vcpu=1, memory_gib=2, last_activity=1000)
    assert controller.decide_morning(vm, 2000, controller.Policy()) == ["scale-up"]   # full_* = base in the CLI
