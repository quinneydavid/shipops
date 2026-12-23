"""Pool health: stuck jobs, capacity and the canary become owner requests that close themselves."""
from shipops import poolwatch, registry


class S:
    def __init__(self, **kv):
        self.kv = {"launcher.pools": {"macos": {"provider": "tart", "hosts": [{"host": "mac1", "user": "launcher"}], "template": "img"}},
                   "launcher.sources": {}, **kv}

    def get(self, k, d=None):
        return self.kv.get(k, d)


def owner_open(reg):
    return [r for r in reg.requests(project="shipops", states=poolwatch.OPEN) if r["for_whom"] == "owner"]


def test_a_stuck_work_job_alerts_once_and_closes_when_it_runs(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    rid = reg.runner_job_add("acme", "77", "ci-windows", "windows", "ci-windows-77")
    reg.runner_job_set(rid, state="expired")
    reg.db.execute("UPDATE runner_jobs SET created = created - 1200 WHERE id = ?", (rid,))
    reg.runner_job_add("acme", "77", "ci-windows", "windows", "ci-windows-77-2")       # the VM still asks
    now = reg.runner_jobs()[-1]["created"] + 1
    stuck = poolwatch.stuck_vm_jobs(reg, now, 15)
    assert [(s["job"], s["failed_starts"]) for s in stuck] == [("77", 1)]
    for _ in range(2):
        poolwatch.alert(reg, poolwatch.stuck_problems(reg, stuck), (poolwatch.STUCK_KEY,), "why")
    assert len(owner_open(reg)) == 1 and "acme job 77" in owner_open(reg)[0]["what"]
    reg.runner_job_set(reg.runner_jobs()[-1]["id"], state="started")
    poolwatch.alert(reg, poolwatch.stuck_problems(reg, poolwatch.stuck_vm_jobs(reg, now, 15)), (poolwatch.STUCK_KEY,), "why")
    assert owner_open(reg) == []


def test_a_lab_job_counts_from_githubs_created_at():
    jobs = [{"id": 5, "repo": "o/satmux", "labels": ["self-hosted", "ci-macos"], "created_at": "2026-12-16T17:30:30Z"},
            {"id": 6, "repo": "o/satmux", "labels": ["ci-macos"], "created_at": "2026-12-17T05:00:00Z"}]
    now = poolwatch._ts("2026-12-17T05:10:00Z")
    assert [s["job"] for s in poolwatch.stuck_lab_jobs(jobs, now, 15, taken=set())] == ["5"]
    assert poolwatch.stuck_lab_jobs(jobs, now, 15, taken={"5"}) == []                 # on a VM already


def test_a_job_whose_clean_mac_is_still_encrypting_is_not_stuck(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    stuck = [{"job": "8", "where": "o/shipops", "pool": "self-hosted,ci-macos-clean", "age_min": 40, "failed_starts": 0},
             {"job": "9", "where": "acme", "pool": "macos-clean", "age_min": 40, "failed_starts": 1}]
    vid = reg.vm_add("macos-clean", "launcher-macos-clean-1", host="mac1")
    assert len(poolwatch.stuck_problems(reg, stuck)) == 2                             # only booting: still counts
    reg.vm_set(vid, info={"ip": "192.0.2.9", "encrypting": True})
    assert poolwatch.stuck_problems(reg, stuck) == []
    assert len(poolwatch.stuck_problems(reg, [{**stuck[0], "pool": "self-hosted,ci-macos"}])) == 1


def test_low_disk_alerts_and_caches_are_pruned_once_a_day(tmp_path):
    reg, ran = registry.Registry(tmp_path / "r.db"), []

    def ssh(h, cmd):
        ran.append(cmd)
        return "" if "prune" in cmd else str(20 * 1024 * 1024)                         # 20 GiB free (df -k)
    probs = poolwatch.capacity(S(), reg, 1000.0, ssh=ssh, out=lambda l: None)
    assert [p["key"] for p in probs] == ["pool-disk:mac1"]
    poolwatch.capacity(S(), reg, 2000.0, ssh=ssh, out=lambda l: None)
    assert sum("tart prune" in c for c in ran) == 1


def test_a_vm_past_the_job_limit_is_an_alert(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    vid = reg.vm_add("windows", "launcher-windows-9", state="running")
    created = reg.vms()[0]["created"]
    assert poolwatch.overdue_vms(reg, created + 3600) == []
    assert [v["id"] for v in poolwatch.overdue_vms(reg, created + 8 * 3600)] == [vid]


class GH:
    def __init__(self, run, jobs):
        self.run, self.jobs, self.puts = run, jobs, []

    def api(self, method, path, body=None):
        if method == "PUT":
            self.puts.append(body)
            return {"commit": {"sha": f"sha{len(self.puts)}"}}
        if "head_sha=" in path:
            return {"workflow_runs": [self.run] if self.run else []}
        if path.endswith("/jobs"):
            return {"jobs": self.jobs}
        return {}


def test_canary_failure_alerts_and_a_pass_closes_it(tmp_path):
    reg, s = registry.Registry(tmp_path / "r.db"), S(**{"launcher.canary": {"repo": "o/runner-canary", "every_hours": 6}})
    gh = GH(None, [])
    poolwatch.canary_tick(s, reg, lambda o: gh, 1000.0, out=lambda l: None)
    assert len(gh.puts) == 1                                                            # first run
    gh.run = {"id": 1, "status": "completed", "conclusion": "failure", "html_url": "u"}
    gh.jobs = [{"name": "windows", "status": "completed", "conclusion": "failure"},
               {"name": "macos", "status": "completed", "conclusion": "success"}]
    poolwatch.canary_tick(s, reg, lambda o: gh, 1100.0, out=lambda l: None)
    assert len(owner_open(reg)) == 1 and "windows failure" in owner_open(reg)[0]["what"]
    reg.audit("controller", "release-live", "shipops", version="0.3.52")
    poolwatch.canary_tick(s, reg, lambda o: gh, 1200.0, out=lambda l: None)
    assert len(gh.puts) == 2 and "release 0.3.52" in __import__("base64").b64decode(gh.puts[1]["content"]).decode()
    gh.run = {"id": 2, "status": "completed", "conclusion": "success"}
    gh.jobs = [{"name": "windows", "status": "completed", "conclusion": "success"}]
    poolwatch.canary_tick(s, reg, lambda o: gh, 1300.0, out=lambda l: None)
    assert owner_open(reg) == []


POOLS = {"windows": {"provider": "nutanix", "platform": "windows", "template": {"vm": "t"}, "subnet": "s", "ips": ["192.0.2.1", "192.0.2.2"],
                     "slots": 2, "warm": 0, "login": {"user": "env:U", "password": "env:P"}}}
SOURCES = {"lab": {"type": "github", "org": "o", "labels": ["ci-windows"], "pools": ["windows"]}}
FULL = ("task FAILED: VMM-34403 Failed to perform the operation 'PowerOnVm' on the VM with UUID "
        "'b1cb8a32-16f0-4c55-9d53-0f0d3a3a0001', because of not enough memory.")


def job(age=21, n="5"):
    return {"job": n, "where": "o/canary", "pool": "self-hosted,ci-windows", "age_min": age, "failed_starts": 0}


def test_the_test_settings_are_real_pools():
    s = S(**{"launcher.pools": POOLS, "launcher.sources": SOURCES})
    assert list(poolwatch.launcher.pools(s)) == ["windows"] and list(poolwatch.launcher.sources(s)) == ["lab"]


def test_a_job_that_waits_for_its_turn_is_quiet_for_an_hour(tmp_path):
    reg, s = registry.Registry(tmp_path / "r.db"), S(**{"launcher.pools": POOLS, "launcher.sources": SOURCES})
    assert len(poolwatch.stuck_problems(reg, [job()], s)) == 1                          # nothing runs, nothing starts
    one = reg.vm_add("windows", "launcher-windows-1", state="running")
    assert len(poolwatch.stuck_problems(reg, [job()], s)) == 1                          # a slot is free: why no VM?
    two = reg.vm_add("windows", "launcher-windows-2")
    assert poolwatch.stuck_problems(reg, [job()], s) == []                              # its VM is starting
    reg.vm_set(two, state="running")
    assert poolwatch.stuck_problems(reg, [job()], s) == []                              # both slots are in use
    assert len(poolwatch.stuck_problems(reg, [job(61)], s)) == 1
    reg.vm_set(one, state="gone")
    assert len(poolwatch.stuck_problems(reg, [job()], s)) == 1


def test_vms_that_cannot_start_are_one_alert_that_says_why(tmp_path):
    reg, s = registry.Registry(tmp_path / "r.db"), S(**{"launcher.pools": POOLS, "launcher.sources": SOURCES})
    for n in range(3):
        reg.audit("launcher", "vm-failed", None, pool="windows", vm=f"v{n}", error=FULL)
    now = float(reg.audit_log(None, limit=1)[0]["ts"]) + 1
    probs = poolwatch.stuck_problems(reg, [job(), job(30, "6")], s, now)
    assert [p["key"] for p in probs] == ["pool-stuck:pool:windows"]
    assert "because of not enough memory" in probs[0]["what"] and "b1cb8a32" not in probs[0]["what"]
    assert "3 failed" in probs[0]["change"] and "job 6 (30 min)" in probs[0]["change"]
    vid = reg.vm_add("windows", "launcher-windows-9", state="running")                  # one fits: the job is next
    assert poolwatch.stuck_problems(reg, [job()], s, now) == []
    assert "cannot start" in poolwatch.stuck_problems(reg, [job(61)], s, now)[0]["what"]
    reg.vm_set(vid, state="gone")
    later = poolwatch.stuck_problems(reg, [job()], s, now + 3600)                       # old failures explain nothing
    assert "cannot start" not in later[0]["what"]


def test_macs_share_their_slots_between_pools(tmp_path):
    mac = {"provider": "tart", "hosts": [{"host": "mac1", "user": "launcher", "max_vms": 2}], "template": "img"}
    ps = {"macos": mac, "macos-clean": {**mac, "filevault": True}}
    live = [{"pool": "macos", "state": "running", "host": "mac1"}, {"pool": "macos-clean", "state": "running", "host": "mac1"}]
    assert poolwatch.launcher.pool_full(ps, "macos", live) and not poolwatch.launcher.pool_full(ps, "macos", live[:1])


def test_a_canary_that_waits_behind_real_jobs_is_not_stuck(tmp_path):
    s = S(**{"launcher.pools": POOLS, "launcher.sources": SOURCES, "launcher.canary": {"repo": "o/runner-canary", "every_hours": 99}})
    reg, gh = registry.Registry(tmp_path / "r.db"), GH(None, [])
    poolwatch.canary_tick(s, reg, lambda o: gh, 1000.0, out=lambda l: None)
    at = float(reg.audit_log(None, limit=1)[0]["ts"])
    gh.run = {"id": 1, "status": "queued"}
    gh.jobs = [{"name": "windows", "status": "queued", "labels": ["self-hosted", "ci-windows"]},
               {"name": "macos", "status": "completed", "conclusion": "success"}]
    vms = [reg.vm_add("windows", f"launcher-windows-{n}", state="running") for n in (1, 2)]
    poolwatch.canary_tick(s, reg, lambda o: gh, at + 3700, out=lambda l: None)
    assert owner_open(reg) == []
    reg.vm_set(vms[0], state="gone")
    poolwatch.canary_tick(s, reg, lambda o: gh, at + 3700, out=lambda l: None)
    assert len(owner_open(reg)) == 1
