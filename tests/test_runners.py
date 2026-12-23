"""The Runners page: pools with resources given, live VMs, sources, builders, log."""
from shipops import config, runners, tv, tvfeed
from shipops.registry import Registry

S = config.Settings(raw={
    "launcher": {"pools": {"windows": {"provider": "nutanix", "platform": "windows", "template": {"vm": "t"}, "subnet": "s",
                                       "ips": ["192.0.2.240", "192.0.2.241"], "slots": 2, "warm": 0, "vm": {"cpu": 4, "ram_gib": 8},
                                       "login": {"user": "vault:a#U", "password": "vault:a#P"}}},
                 "sources": {"lab": {"type": "github", "org": "example-org", "labels": ["ci-windows"], "pools": ["windows"]}}},
    "builders": {"mac": {"kind": "apple", "host": "192.0.2.5", "user": "b", "command": "x"}}})


def test_view(tmp_path):
    reg = Registry(tmp_path / "r.db")
    vid = reg.vm_add("windows", "launcher-windows-1", state="running")
    jid = reg.job_add("acme", "ios", "mac", "main", "a" * 40, "check")
    reg.job_set(jid, state="running", started=1.0)
    last = {}
    runners.log_line(reg, "windows", "launcher  windows: warm VM #1 ready", last)
    runners.log_line(reg, "windows", "launcher  windows: warm VM #1 ready", last)          # once per change
    v = runners.view(S, reg, now=100.0)
    p = v["pools"][0]
    assert p["slots"] == 2 and p["cpu"]["max"] == 8 and p["ram_gib"]["max"] == 16
    assert v["sources"][0]["labels"] == ["ci-windows"]
    assert v["builders"][0]["running"][0]["id"] == jid
    assert [l["text"] for l in v["log"]].count("launcher  windows: warm VM #1 ready") == 1
    assert v["vms"][0]["id"] == vid and p["busy"] == 1 and p["cpu"]["used"] == 4


def test_builder_activity_survives_long_queue(tmp_path):
    reg = Registry(tmp_path / "r.db")
    journal = tvfeed.Journal()

    def poll(cursor=None):
        view = runners.view(S, reg)
        infra = tv.infrastructure([], view, [])
        feed = journal.poll(cursor, [], {}, None, {"health": {}}, infra, [])
        return view["builders"][0], feed

    running = reg.job_add("private", "ios", "mac", "internal-ref", "a" * 40, "check", "private command")
    reg.job_set(running, state="running", result={"branch": "internal-ref"})
    _, first = poll()
    assert first["builders"] == [{"kind": "apple", "running": [running], "queued": 0, "cancelled_total": 0,
                                  "passed_total": 0, "failed_total": 0}]

    # Bury the live job below both finished history and more than one default page of queued jobs.
    finished = []
    for n in range(7):
        jid = reg.job_add("private", "ios", "mac", "main", f"{n:040x}", "check")
        reg.job_set(jid, state="done" if n % 2 else "failed")
        finished.append(jid)
    for n in range(60):
        reg.job_add("private", "ios", "mac", "main", f"{n:040x}", "check")
    reg.job_add("other", "desktop", "another-builder", "main", "b" * 40, "check")

    builder, busy = poll(first["cursor"])
    assert [j["id"] for j in builder["running"]] == [running]
    assert builder["queued"] == 60
    assert [j["id"] for j in builder["recent"]] == finished[::-1][:5]
    assert busy["builders"] == [{"kind": "apple", "running": [running], "queued": 60, "cancelled_total": 0,
                                 "passed_total": 3, "failed_total": 4}]
    assert busy["events"] == []  # Queue growth must not signal a finished job.

    reg.job_set(running, state="done")
    _, idle = poll(busy["cursor"])
    assert idle["builders"] == [{"kind": "apple", "running": [], "queued": 60, "cancelled_total": 0,
                                 "passed_total": 4, "failed_total": 4}]
    assert [(e["type"], e["job"]) for e in idle["events"]] == [("builder-end", running)]


def test_live_stats():
    from shipops import nutanix
    resp = {"data": {"stats": [{"timestamp": "2026-12-16T10:00:00Z", "hypervisorCpuUsagePpm": 250000, "memoryUsagePpm": 500000},
                               {"timestamp": "2026-12-16T10:00:30Z", "hypervisorCpuUsagePpm": 410000, "memoryUsagePpm": 520000}]}}
    assert nutanix.vm_stats_from(resp) == {"cpu_pct": 41.0, "mem_pct": 52.0}
    assert nutanix.vm_stats_from({"data": {"stats": []}}) == {}
    out = {"vms": [{"pool": "w", "ext_id": "a"}, {"pool": "w", "ext_id": "b"}], "pools": [{"name": "w"}]}
    runners.add_live(out, {"a": {"cpu_pct": 40.0, "mem_pct": 50.0}, "b": {"cpu_pct": 20.0, "mem_pct": 30.0}})
    assert out["pools"][0]["live"] == {"cpu_pct": 30.0, "mem_pct": 40.0, "vms": 2}


def test_host_stats_parse():
    mac = "CPU usage: 12.5% user, 7.5% sys, 80.0% idle\nMEM 17179869184 8589934592\nDISK 494384795648 247192397824\n"
    s = runners.parse_host_stats(mac)
    assert s["cpu_pct"] == 20.0 and s["mem_total_gib"] == 16.0 and s["mem_pct"] == 50.0 and s["disk_pct"] == 50.0
    w = runners.parse_host_stats("CPU 33\nMEM 34359738368 17179869184\nDISK 1000000000000 250000000000\n")
    assert w["cpu_pct"] == 33.0 and w["mem_pct"] == 50.0 and w["disk_pct"] == 25.0
    got = runners.builder_stats(S, ssh=lambda n, b, c, timeout=30: mac)
    assert got["mac"]["cpu_pct"] == 20.0
