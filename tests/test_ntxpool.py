"""Launcher nutanix provider: clone body, slots/addresses, create/destroy, sweep; Windows runner start."""
import base64

from shipops import ghsource, launcher, ntxpool, registry

POOL = {"provider": "nutanix", "platform": "windows", "template": {"vm": "tmpl"}, "subnet": "sub-1",
        "ips": ["192.0.2.240", "192.0.2.241"], "slots": 2, "warm": 1, "vm": {"cpu": 4, "ram_gib": 8},
        "login": {"user": "vault:a#U", "password": "vault:a#P"}}


def test_pool_checks():
    assert launcher.check_pools({"windows": POOL}) == []
    bad = launcher.check_pools({"windows": {k: v for k, v in POOL.items() if k not in ("ips", "login")}})
    assert any("ips" in p for p in bad) and any("login" in p for p in bad)


def test_clone_body():
    b = ntxpool.clone_body(POOL, "launcher-windows-3", "192.0.2.240")
    nic = b["nics"][0]["networkInfo"]
    assert b["name"] == "launcher-windows-3" and b["numSockets"] == 4 and b["memorySizeBytes"] == 8 * 1024 ** 3
    assert nic["subnet"]["extId"] == "sub-1" and nic["ipv4Config"]["ipAddress"]["value"] == "192.0.2.240"


class C:
    vmm = "v4.0"

    def __init__(self):
        self.vms, self.n = {}, 0

    def get_vm(self, ext):
        v = self.vms.get(ext, {})
        return {"powerState": v.get("power", "OFF"), "name": v.get("name", "")}, "etag"

    def find_vms(self, name):
        return [{"name": v["name"], "extId": k} for k, v in self.vms.items() if v["name"] == name]

    def request(self, method, path, body=None, etag=None):
        self.n += 1
        ext = f"vm-{self.n}"
        self.vms[ext] = {"name": body["name"], "power": "OFF"}
        return {"data": {"extId": "task"}}, {}

    def wait_task(self, body):
        return {"entitiesAffected": [{"rel": "vmm:ahv:config:vm", "extId": f"vm-{self.n}"}]}

    def affected_vm(self, task, exclude=()):
        return task["entitiesAffected"][0]["extId"]

    def power(self, ext, action):
        self.vms[ext]["power"] = "ON" if action == "power-on" else "OFF"

    def delete_vm(self, ext):
        self.vms.pop(ext, None)

    def paged(self, path, filter_=None):
        pre = filter_.split("'")[1] if filter_ and "'" in filter_ else ""
        return [{"name": v["name"], "extId": k} for k, v in self.vms.items() if v["name"].startswith(pre)]


def test_tick_creates_warm_within_addresses_and_destroys(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    ssh = lambda pool, ip, name, cmd, timeout=120: "ready TASKS-READY"   # noqa: E731
    ntxpool.tick("windows", POOL, reg, c, out=lambda l: None, ssh=ssh)
    assert reg.vms(states=("warm",)) == [] and len(reg.vms(states=("cloning",))) == 1   # booting: no wait in a tick
    ntxpool.tick("windows", POOL, reg, c, out=lambda l: None, ssh=ssh)
    w = reg.vms(states=("warm",))
    assert len(w) == 1 and w[0]["info"]["ip"] == "192.0.2.240" and c.vms[w[0]["info"]["ext_id"]]["power"] == "ON"
    reg.vm_set(w[0]["id"], state="running")
    for _ in range(2):                                                      # clone, then ready
        ntxpool.tick("windows", POOL, reg, c, out=lambda l: None, ssh=ssh)
    assert reg.vms(states=("warm",))[0]["info"]["ip"] == "192.0.2.241"
    assert ntxpool.free_ip("windows", POOL, reg) is None
    ntxpool.destroy(c, reg.vms(states=("running",))[0], reg)
    assert len(c.vms) == 1


def test_a_windows_clone_is_warm_only_once_task_scheduler_runs_tasks(tmp_path):
    reg, c, answer = registry.Registry(tmp_path / "r.db"), C(), {"tasks": "not yet"}
    ssh = lambda pool, ip, name, cmd, timeout=120: "ready" if cmd == "echo ready" else answer["tasks"]   # noqa: E731
    vid = ntxpool.create("windows", POOL, reg, c, ssh=ssh)
    created = reg.vms()[0]["created"]
    ntxpool.ready("windows", POOL, reg, c, ssh=ssh, now=created + 60)
    assert reg.vms()[0]["state"] == "cloning"                               # SSH answers, Task Scheduler not yet
    answer["tasks"] = "TASKS-READY"
    ntxpool.ready("windows", POOL, reg, c, ssh=ssh, now=created + 120)
    assert reg.vms()[0]["state"] == "warm" and reg.vms()[0]["id"] == vid


def test_no_clones_while_the_template_is_powered_on(tmp_path):
    reg, c, said = registry.Registry(tmp_path / "r.db"), C(), []
    c.vms["tmpl"] = {"name": "wintpl", "power": "ON"}
    ntxpool.tick("windows", POOL, reg, c, out=said.append, ssh=lambda *a, **k: "")
    assert reg.vms() == [] and any("template VM is powered on" in s for s in said)


def test_a_clone_never_ready_is_deleted(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    ntxpool.create("windows", POOL, reg, c, ssh=lambda *a, **k: "")
    ntxpool.ready("windows", POOL, reg, c, ssh=lambda *a, **k: "", now=reg.vms()[0]["created"] + 21 * 60)
    assert reg.vms()[0]["state"] == "failed" and c.vms == {}


def test_sweep_leftover_clone(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    c.vms["x"] = {"name": "launcher-windows-99", "power": "ON"}
    assert any("leftover" in d for d in ntxpool.sweep("windows", POOL, reg, c)) and "x" not in c.vms


def test_a_stuck_destroying_record_is_finished_by_the_sweep(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    vid = ntxpool.create("windows", POOL, reg, c, ssh=lambda *a, **k: "")
    reg.vm_set(vid, state="destroying")                                     # an earlier delete raised
    said = ntxpool.sweep("windows", POOL, reg, c)
    assert reg.vms()[0]["state"] == "gone" and c.vms == {} and any("finished deleting" in d for d in said)
    gone = reg.vm_add("windows", "pending", state="destroying")             # the VM itself is already gone
    reg.vm_set(gone, name="launcher-windows-77")
    ntxpool.sweep("windows", POOL, reg, c)
    assert [v["state"] for v in reg.vms() if v["id"] == gone] == ["gone"]


def test_a_clone_never_recorded_frees_its_slot(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    vid = reg.vm_add("windows", "pending", state="cloning")                  # tick died before the clone's id came back
    reg.vm_set(vid, name="launcher-windows-5", info={"ip": "192.0.2.240"})
    c.vms["orphan"] = {"name": "launcher-windows-5", "power": "ON"}
    created = reg.vms()[0]["created"]
    ntxpool.ready("windows", POOL, reg, c, ssh=lambda *a, **k: "", now=created + 60)
    assert reg.vms()[0]["state"] == "cloning"                                # within the boot limit: wait
    ntxpool.ready("windows", POOL, reg, c, ssh=lambda *a, **k: "", now=created + 21 * 60)
    assert reg.vms()[0]["state"] == "failed"
    ntxpool.sweep("windows", POOL, reg, c)
    assert c.vms == {}                                                       # the clone itself goes as a leftover


def test_windows_runner_start_keeps_the_config_off_command_lines():
    cmd = ghsource.start_runner_cmd_windows("C:\\\\actions-runner", "SECRETJIT")
    script = base64.b64decode(cmd.split()[-1]).decode("utf-16-le")
    assert "SECRETJIT" not in script and "schtasks /create /tn shipops-runner" in script
    assert "/ru $u /rp $pw /rl highest" in script and "/it" not in script and "SYSTEM" not in script   # job, no desktop


def test_windows_launcher_reads_a_long_config():
    import re
    cmd = ghsource.start_runner_cmd_windows("C:\\actions-runner", "J" * 3000)
    script = base64.b64decode(cmd.split()[-1]).decode("utf-16-le")
    bat = base64.b64decode(re.findall(r"FromBase64String\('([^']+)'\)", script)[1]).decode()
    assert "set /p" not in bat and "Get-Content -Raw .jit" in bat and "--jitconfig $j" in bat
    assert "Git\\bin" in bat                                     # bash for `shell: bash` steps
    assert "C:\\rp" not in bat and "Move-Item $src $d" in script and "Add-LocalGroupMember Administrators $u" in script


def test_a_vm_no_job_wants_any_more_is_deleted(tmp_path):
    reg, c = registry.Registry(tmp_path / "r.db"), C()
    cold, said = {**POOL, "warm": 0}, []
    ssh = lambda pool, ip, name, cmd, timeout=120: "ready TASKS-READY"   # noqa: E731
    for _ in range(2):
        ntxpool.tick("windows", cold, reg, c, out=said.append, ssh=ssh, demand=1)
    assert len(reg.vms(states=("warm",))) == 1
    ntxpool.tick("windows", cold, reg, c, out=said.append, ssh=ssh, demand=0)
    assert len(c.vms) == 1                                                  # its job may come back in a moment
    reg.db.execute("UPDATE launcher_vms SET created = created - 3600")
    ntxpool.tick("windows", cold, reg, c, out=said.append, ssh=ssh, demand=1)
    ntxpool.tick("windows", {**cold, "warm": 1}, reg, c, out=said.append, ssh=ssh, demand=0)
    assert len(c.vms) == 1                                                  # wanted, by a job or by the pool itself
    ntxpool.tick("windows", cold, reg, c, out=said.append, ssh=ssh, demand=0)
    assert c.vms == {} and reg.vms(states=("warm",)) == [] and "no job wants it" in said[-1]


def test_a_vm_that_cannot_start_says_why(tmp_path):
    reg, c, said = registry.Registry(tmp_path / "r.db"), C(), []

    def power(ext, action):
        if action == "power-on":
            raise RuntimeError("task FAILED: VMM-34403 Failed to perform the operation 'PowerOnVm' on the VM with UUID "
                               "'b1cb8a32-16f0-4c55-9d53-0f0d3a3a0001', because the host has no memory left")
    c.power = power
    ntxpool.tick("windows", POOL, reg, c, out=said.append, demand=1)
    assert any("could not start" in x and "no memory left" in x and "b1cb8a32" not in x for x in said) and c.vms == {}
