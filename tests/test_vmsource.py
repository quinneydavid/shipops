"""Work repos' pool jobs from the project VM: may-I, the JIT config kept until a VM is ready, run, finish."""
import subprocess
import json
import time

from shipops import config, gate, tartpool, vmsource
from shipops.registry import Registry

S = config.Settings(raw={"git": {"org": "example-org", "vm_merge_owners": ["nutanix"]}, "launcher": {"pools": {
    "windows": {"provider": "nutanix", "platform": "windows", "template": {"vm": "t"}, "subnet": "s", "ips": ["192.0.2.240"],
                "slots": 1, "warm": 0, "login": {"user": "vault:a#U", "password": "vault:a#P"}}}}})


def test_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-work/acme", extra={})
    reg.create("satmux", owner="personal", extra={})
    ask = gate.handle("acme", "runner-job 77 ci-windows", S, reg, stdin_text="")
    assert ask["need"] and ask["name"] == "ci-windows-77"
    assert not gate.handle("satmux", "runner-job 77 ci-windows", S, reg, stdin_text="")["ok"]     # personal: the App path
    assert not gate.handle("acme", "runner-job 77 ci-solaris", S, reg, stdin_text="")["ok"]
    sent = gate.handle("acme", "runner-job 77 ci-windows", S, reg, stdin_text="JITCONFIG")
    assert sent["queued"] and gate.handle("acme", "runner-job 77 ci-windows", S, reg, stdin_text="")["have"]
    assert vmsource.demand(S, reg) == {"windows": 1}
    vid = reg.vm_add("windows", "launcher-windows-1", state="warm")
    ran, gone = [], []
    vmsource.tick(S, reg, lambda p, v, c: (ran.append(c), "STARTED")[1], lambda n, p, v: gone.append(v["id"]))
    assert ran and reg.runner_job("acme", "77")["state"] == "started"
    t = time.time()
    vmsource.tick(S, reg, lambda p, v, c: "GONE", lambda n, p, v: gone.append(v["id"]), now=t)
    assert gone == []                                   # a self-update restarts the listener: wait a bit
    vmsource.tick(S, reg, lambda p, v, c: "ALIVE", lambda n, p, v: gone.append(v["id"]), now=t + 30)
    vmsource.tick(S, reg, lambda p, v, c: "GONE", lambda n, p, v: gone.append(v["id"]), now=t + 40)
    assert gone == []
    logged = []
    vmsource.tick(S, reg, lambda p, v, c: "GONE\nexit 1" if c == vmsource.RUNNER_LOG["windows"] else "GONE",
                  lambda n, p, v: gone.append(v["id"]), now=t + 40 + vmsource.GONE_GRACE, out=logged.append)
    assert any("runner: exit 1" in x for x in logged)
    assert gone == [vid] and reg.runner_job("acme", "77")["state"] == "done"


def test_expired_config_is_asked_again(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", extra={})
    import time
    vmsource.gate_runner_job(S, reg, "acme", ["5", "ci-windows"], "JIT")
    assert vmsource.gate_runner_job(S, reg, "acme", ["5", "ci-windows"], "")["have"]
    assert vmsource.gate_runner_job(S, reg, "acme", ["5", "ci-windows"], "", now=time.time() + vmsource.JIT_TTL + 1)["need"]


def test_task_error_readable():
    from shipops import nutanix
    t = {"errorMessages": [{"$reserved": {"$fv": "v4.r3"}, "code": "VMM-30100", "message": "IP 192.0.2.240 is already in use"}]}
    assert nutanix.task_error(t) == "VMM-30100 IP 192.0.2.240 is already in use"


def test_queued_work_jobs_keep_their_vm(tmp_path, monkeypatch):
    from shipops import ghsource
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    s = config.Settings(raw={**S.raw, "launcher": {**S.raw["launcher"], "sources": {
        "lab": {"type": "github", "org": "example-org", "labels": ["ci-windows"], "pools": ["windows"], "app": {"id": "1", "key": "k"}}}}})
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", extra={})
    vmsource.gate_runner_job(s, reg, "acme", ["9", "ci-windows"], "JIT")
    reg.vm_add("windows", "launcher-windows-1", state="warm")
    monkeypatch.setattr(ghsource, "queued_jobs", lambda gh, src: [{"id": 1, "repo": "example-org/x", "labels": ["ci-windows"]}])
    started = []
    ghsource.tick(s, reg, lambda p, v, c: (started.append(v["name"]), "STARTED")[1], lambda *a: None,
                  gh_for=lambda src: object())
    assert started == []                                         # the warm VM stays for acme's queued job
    vmsource.tick(s, reg, lambda p, v, c: "STARTED", lambda *a: None)
    assert reg.runner_job("acme", "9")["state"] == "started"


def test_clone_never_takes_the_template():
    from shipops import ntxpool, nutanix
    task = {"entitiesAffected": [{"extId": "TMPL", "rel": "vmm:ahv:config:vm"}, {"extId": "NEW", "rel": "vmm:ahv:config:vm"},
                                 {"extId": "D1", "rel": "vmm:ahv:config:vm:disk"}]}
    assert nutanix.PrismClient.affected_vm(task, exclude=("TMPL",)) == "NEW"

    class C:
        vmm = "v4.0"

        def get_vm(self, ext):
            return ({"name": "wintpl" if ext == "TMPL" else "launcher-windows-1", "powerState": "OFF"}, "e")
        deleted = []

        def delete_vm(self, ext):
            self.deleted.append(ext)
    c = C()
    import pytest
    with pytest.raises(RuntimeError, match="not a launcher clone"):
        ntxpool.delete(c, "TMPL")
    ntxpool.delete(c, "NEW")
    assert c.deleted == ["NEW"]


def test_a_retry_gets_a_new_runner_name(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    assert vmsource.gate_runner_job(S, reg, "acme", ["9", "ci-windows"], "")["name"] == "ci-windows-9"
    vmsource.gate_runner_job(S, reg, "acme", ["9", "ci-windows"], "JIT")
    reg.runner_job_set(reg.runner_job("acme", "9")["id"], state="done")
    assert vmsource.gate_runner_job(S, reg, "acme", ["9", "ci-windows"], "")["name"] == "ci-windows-9-2"
    assert "runs?per_page=50" in vmsource.POLLER and "runs?status" not in vmsource.POLLER   # ?status= can miss queued runs


def test_a_vm_left_preparing_by_a_killed_tick_is_adopted_or_destroyed(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    rid = reg.runner_job_add("acme", "77", "ci-windows", "windows", "ci-windows-77")
    reg.runner_job_set(rid, state="expired")
    live = reg.vm_add("windows", "launcher-windows-1", state="preparing")
    reg.vm_set(live, source="vm:acme", job="77")
    dead = reg.vm_add("windows", "launcher-windows-2", state="preparing")
    reg.vm_set(dead, source="vm:acme", job="78")
    later, gone = time.time() + vmsource.ORPHAN_AFTER + 1, []
    vmsource.tick(S, reg, lambda p, v, c: "ALIVE" if v["id"] == live else "GONE", lambda n, p, v: gone.append(v["id"]),
                  now=later, out=lambda l: None)
    assert reg.runner_job("acme", "77")["state"] == "started" and gone == [dead]
    assert [v["id"] for v in reg.vms(states=("running",))] == [live]


def test_a_pools_own_label_reaches_that_pool(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    s = config.Settings(raw={**S.raw, "launcher": {"pools": {**S.raw["launcher"]["pools"], "clean": {
        **S.raw["launcher"]["pools"]["windows"], "labels": ["ci-windows-clean"], "ips": ["192.0.2.241"]}}}})
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-work/acme", extra={})
    gate.handle("acme", "runner-job 78 ci-windows-clean", s, reg, stdin_text="JITCONFIG")
    assert vmsource.demand(s, reg) == {"clean": 1}
    assert "case \"$label\" in ci-*)" in vmsource.POLLER


def test_a_runner_that_never_got_a_job_is_cleaned_up(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-work/acme", extra={})
    gate.handle("acme", "runner-job 79 ci-windows", S, reg, stdin_text="JITCONFIG")
    vid = reg.vm_add("windows", "launcher-windows-1", state="warm")
    gone = []
    vmsource.tick(S, reg, lambda p, v, c: "STARTED", lambda n, p, v: gone.append(v["id"]))
    t = time.time()
    idle = lambda p, v, c: "IDLE" if c == vmsource.RUNNER_WORKED["windows"] else "ALIVE"
    vmsource.tick(S, reg, idle, lambda n, p, v: gone.append(v["id"]), now=t + 60)
    assert gone == []                                                  # young: GitHub may still hand it the job
    vmsource.tick(S, reg, idle, lambda n, p, v: gone.append(v["id"]), now=t + vmsource.IDLE_AFTER + 60)
    assert gone == [vid] and reg.runner_job("acme", "79")["state"] == "idle"
    assert gate.handle("acme", "runner-job 79 ci-windows", S, reg, stdin_text="")["need"]   # asked again if it waits


def test_the_oldest_job_gets_the_next_warm_vm(tmp_path, monkeypatch):
    from shipops import ghsource
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    s = config.Settings(raw={**S.raw, "launcher": {**S.raw["launcher"], "sources": {
        "lab": {"type": "github", "org": "example-org", "labels": ["ci-windows"], "pools": ["windows"], "app": {"id": "1", "key": "k"}}}}})
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", extra={})
    vmsource.gate_runner_job(s, reg, "acme", ["9", "ci-windows"], "JIT")         # queued now
    reg.vm_add("windows", "launcher-windows-1", state="warm")
    monkeypatch.setattr(ghsource, "queued_jobs", lambda gh, src: [{"id": 1, "repo": "example-org/x", "labels": ["ci-windows"],
                                                                   "created_at": "2020-01-01T00:00:00Z"}])   # waiting longer
    started = []
    ghsource.tick(s, reg, lambda p, v, c: (started.append(v["name"]), "STARTED")[1], lambda *a: None,
                  gh_for=lambda src: type("G", (), {"api": lambda *a, **k: {"encoded_jit_config": "J"}})())
    assert started == ["launcher-windows-1"]                                    # the lab job queued first goes first


def test_a_hot_resize_sends_cpu_then_memory():
    from shipops import nutanix
    sent = []

    class C(nutanix.PrismClient):
        vmm = "v4.0"

        def __init__(self):
            self.vm = {"powerState": "ON", "numSockets": 4, "numCoresPerSocket": 1, "memorySizeBytes": 8 * nutanix.GIB}

        def get_vm(self, ext):
            return dict(self.vm), "e"

        def request(self, method, path, body=None, etag=None):
            sent.append((body["numSockets"], body["memorySizeBytes"] // nutanix.GIB))
            self.vm.update(numSockets=body["numSockets"], memorySizeBytes=body["memorySizeBytes"])
            return {}, None

        def wait_task(self, resp):
            return {}
    C().resize("v", vcpu=16, memory_gib=32)
    assert sent == [(16, 8), (16, 32)]                     # two hot-adds, CPU first


def test_shutdown_falls_back_to_acpi_without_guest_tools():
    from shipops import nutanix
    done = []

    class C(nutanix.PrismClient):
        def __init__(self):
            pass

        def power(self, ext, action):
            if action == "guest-shutdown":
                raise nutanix.NutanixError("task FAILED: VMM-10000 Failed to perform the operation due to an internal error.")
            done.append(action)
    assert C().shutdown("v") == "shutdown" and done == ["shutdown"]


CLEAN = {"provider": "tart", "hosts": [{"host": "192.0.2.28", "user": "launcher", "max_vms": 2}], "template": "macos-clean",
         "warm": 0, "labels": ["ci-macos-clean"], "filevault": True, "job_user": "job",
         "admin_password": "file:/nonexistent/ADMIN"}
SC = config.Settings(raw={"git": {"org": "example-org", "vm_merge_owners": ["nutanix"]}, "launcher": {"pools": {
    "macos": {"provider": "tart", "hosts": CLEAN["hosts"], "template": "macos-ci", "warm": 0},
    "macos-clean": CLEAN}}})


def test_clean_pool_label_filevault_and_standard_user(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    monkeypatch.setattr(config.Settings, "secret", lambda self, ref: "ADMINPW" if ref == "file:/nonexistent/ADMIN" else "?")
    assert vmsource.pool_for(SC, "ci-macos-clean") == "macos-clean" and vmsource.pool_for(SC, "ci-macos") == "macos"
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-work/acme", extra={})
    assert gate.handle("acme", "runner-job 5 ci-macos-clean", SC, reg, stdin_text="JIT5")["queued"]
    reg.vm_add("macos-clean", "launcher-macos-clean-1", host="192.0.2.28", state="warm")
    calls = []
    vmsource.tick(SC, reg, lambda p, v, c, input=None: (calls.append((c, input)), "STARTED")[1], lambda n, p, v: None)
    cmd, given = calls[0]
    assert "fdesetup enable -inputplist" in cmd and "launchctl bootstrap gui/$uid" in cmd and "sudo -n -u job" in cmd
    assert "ADMINPW" not in cmd and "JIT5" not in cmd                       # secrets only on stdin
    assert given.startswith("ADMINPW\n") and reg.runner_job("acme", "5")["state"] == "started"
    worked = vmsource.check_cmd(vmsource.RUNNER_WORKED, "posix", CLEAN)
    assert "sudo -n sh -c 'ls /Users/job/actions-runner/_diag/Worker_*.log'" in worked
    assert vmsource.check_cmd(vmsource.RUNNER_WORKED, "posix", SC.get("launcher.pools")["macos"]) == vmsource.RUNNER_WORKED["posix"]
    assert "/Users/job/actions-runner" in vmsource.check_cmd(vmsource.RUNNER_LOG, "posix", CLEAN)


def _mac(tmp_path, runner: str, listener: str, desktop: bool = True, filevault: str = "FileVault is On."):
    """Stand-ins for the macOS tools, so the real start script can run here."""
    import os
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in {"sudo": 'while [ $# -gt 0 ]; do case "$1" in -n|-H) shift;; -u) shift 2;; *) break;; esac; done; exec "$@"',
                       "fdesetup": f'[ "$1" = status ] && printf "%b\\n" "{filevault}"; exit 0', "chown": "exit 0", "security": "exit 0", "caffeinate": 'shift; exec "$@"', "sleep": "exit 0", "id": "echo 502", "pgrep": listener,
                       # launchd: starts the agent's program apart from the caller, with its folder and log
                       "launchctl": f'[ "$1" = bootstrap ] || exit {0 if desktop else 1}; exec python3 {tmp_path}/launchd.py "$3"',
                       "dsmemberutil": "echo user is not a member of the group", "ditto": 'cp -a "$1" "$2"',
                       "sh": 'exec bash --posix "$@"'}.items():          # macOS' sh is bash, which backgrounds differently
        (tools / name).write_text(f"#!/bin/bash\n{body}\n")
        (tools / name).chmod(0o755)
    (tmp_path / "launchd.py").write_text(
        "import plistlib, subprocess, sys\n"
        "p = plistlib.load(open(sys.argv[1], 'rb')); log = open(p['StandardOutPath'], 'a')\n"
        "subprocess.Popen(p['ProgramArguments'], cwd=p['WorkingDirectory'], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)\n")
    src = tmp_path / "src"
    src.mkdir()
    (src / "run.sh").write_text(f"#!/bin/sh\n{runner}\n")
    (src / "run.sh").chmod(0o755)
    (tmp_path / "job").mkdir()

    def run(cmd, given=""):
        r = subprocess.run([str(tools / "sh"), "-c", cmd.replace("/Users/job", str(tmp_path / "job"))], input=given, text=True,
                           capture_output=True, env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}, timeout=30)
        return r.returncode, r.stdout
    return src, run


def test_clean_runner_that_dies_at_once_says_why(tmp_path):
    src, run = _mac(tmp_path, "echo cannot start: bad image", "exit 1")
    code, said = run(tartpool.clean_start_cmd("job", str(src)), tartpool.clean_start_input("pw", "JIT"))
    assert code == 0 and "STARTED" not in said and "RUNNER-FAIL" in said and "cannot start: bad image" in said
    # no _diag folder yet: the log is still read, and the check does not fail
    code, log = run(vmsource.check_cmd(vmsource.RUNNER_LOG, "posix", CLEAN))
    assert code == 0 and "cannot start: bad image" in log


def test_clean_runner_does_not_start_on_a_disk_still_encrypting(tmp_path):
    src, run = _mac(tmp_path, "echo up > ran", "echo 77", filevault=r"FileVault is On.\nEncryption in progress: Percent completed = 12")
    code, said = run(tartpool.clean_start_cmd("job", str(src)), tartpool.clean_start_input("pw", "JIT"))
    assert code == 0 and "FV-FAIL" in said and "Percent completed = 12" in said and "STARTED" not in said
    assert not (tmp_path / "job" / "actions-runner").exists()
    code, said = run(tartpool.filevault_cmd(), "pw\n")
    assert code == 0 and said.startswith("FileVault is On.") and not tartpool.encrypted(said)


def test_clean_runner_that_comes_up_is_started(tmp_path):
    # up only once run.sh really ran, got its config
    ran = tmp_path / "job" / "actions-runner" / "ran"
    src, run = _mac(tmp_path, 'echo "$*" > ran', f'/bin/sleep 0.2; test -s {ran} && echo 77')
    code, said = run(tartpool.clean_start_cmd("job", str(src)), tartpool.clean_start_input("pw", "JIT"))
    assert code == 0 and said.strip() == "STARTED" and ran.read_text().strip() == "--jitconfig JIT"
    alive = vmsource.check_cmd(vmsource.RUNNER_ALIVE, "posix", CLEAN)
    assert alive.startswith("sudo -n pgrep -f ") and run(alive)[1].strip() == "ALIVE"
    assert vmsource.check_cmd(vmsource.RUNNER_ALIVE, "posix", SC.get("launcher.pools")["macos"]) == vmsource.RUNNER_ALIVE["posix"]


def test_clean_runner_that_keeps_running_lets_the_ssh_session_end(tmp_path):
    # a real runner lives for the whole job: nothing it leaves behind may hold the session's output open
    ran = tmp_path / "job" / "actions-runner" / "ran"
    src, run = _mac(tmp_path, 'echo up > ran; exec /bin/sleep 12', f'/bin/sleep 0.2; test -s {ran} && echo 77')
    t = time.monotonic()
    code, said = run(tartpool.clean_start_cmd("job", str(src)), tartpool.clean_start_input("pw", "JIT"))
    assert code == 0 and said.strip() == "STARTED" and time.monotonic() - t < 8


def test_clean_runner_needs_the_job_user_on_the_desktop(tmp_path):
    src, run = _mac(tmp_path, "echo up > ran", "echo 77", desktop=False)
    code, said = run(tartpool.clean_start_cmd("job", str(src)), tartpool.clean_start_input("pw", "JIT"))
    assert code == 0 and said.strip() == "DESKTOP-FAIL" and not (tmp_path / "job" / "actions-runner").exists()


def test_a_failed_start_reaches_the_launcher_log(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    monkeypatch.setattr(config.Settings, "secret", lambda self, ref: "ADMINPW")
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-work/acme", extra={})
    gate.handle("acme", "runner-job 5 ci-macos-clean", SC, reg, stdin_text="JIT5")
    reg.vm_add("macos-clean", "launcher-macos-clean-1", host="192.0.2.28", state="warm")
    lines, gone = [], []
    vmsource.tick(SC, reg, lambda p, v, c, input=None: "RUNNER-FAIL\nbad image", lambda n, p, v: gone.append(v["name"]), out=lines.append)
    assert any("runner: bad image" in x for x in lines) and gone == ["launcher-macos-clean-1"]
    assert reg.runner_job("acme", "5")["state"] == "expired"


def test_a_cancelled_job_leaves_the_queue_and_starts_no_builder(tmp_path, monkeypatch):
    monkeypatch.setattr(vmsource, "_dir", lambda: tmp_path)
    reg = Registry(tmp_path / "r.db")
    for p in ("acme", "other"):
        reg.create(p, owner="nutanix", repo=f"example-work/{p}", extra={})
    ask = lambda p, line: gate.handle(p, line, S, reg)      # noqa: E731
    gate.handle("acme", "runner-job 5 ci-windows", S, reg, stdin_text="JIT5")
    gate.handle("acme", "runner-job 6 ci-windows", S, reg, stdin_text="JIT6")
    rid = reg.runner_job("acme", "5")["id"]
    assert ask("acme", "runner-job waiting")["jobs"] == ["5", "6"] and ask("other", "runner-job waiting")["jobs"] == []
    assert ask("other", "runner-job 5 cancelled")["cancelled"] is False         # not theirs
    assert ask("acme", "runner-job 5 cancelled")["cancelled"] is True
    assert reg.runner_job("acme", "5")["state"] == "cancelled" and vmsource._take(rid) in (None, "")
    assert ask("acme", "runner-job 5 cancelled")["cancelled"] is False          # said once
    assert vmsource.demand(S, reg) == {reg.runner_job("acme", "6")["pool"]: 1}
    assert [r["id"] for r in reg.runner_cancelled()] == [rid]
    reg.runner_job_set(reg.runner_job("acme", "6")["id"], state="started")
    assert ask("acme", "runner-job 6 cancelled")["cancelled"] is False          # its runner ends by itself


def test_the_poller_reports_only_cancelled_jobs(tmp_path):
    import os
    log, tools = tmp_path / "log", tmp_path / "bin"
    tools.mkdir()
    for name, body in {"gh": 'case "$*" in "auth status") exit 0;; *runs?per_page*) exit 0;; */jobs/5*) echo cancelled;; */jobs/6*) echo success;; */jobs/7*) ;; */jobs/8*) exit 1;; esac',
                       "ssh": f'echo "$*" >> {log}; case "$*" in *waiting) echo \'{{"ok":true,"jobs":["5","6","7","8"]}}\';; esac'}.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    (tmp_path / "repo").write_text("example-work/acme")
    r = subprocess.run(["sh", "-c", vmsource.POLLER.replace("/etc/shipops/runner-repo", str(tmp_path / "repo"))],
                       capture_output=True, text=True, env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}, timeout=20)
    assert r.returncode == 0, r.stderr
    assert [x.split("shipops-gate ")[1] for x in log.read_text().splitlines()] == ["runner-job waiting", "runner-job 5 cancelled"]
