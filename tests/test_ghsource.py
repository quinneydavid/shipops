"""Launcher github source: queued jobs -> warm VM + JIT runner -> destroy when done."""
from shipops import ghsource, registry

POOLS = {"macos": {"provider": "tart", "hosts": [{"host": "mac1.example", "user": "launcher"}],
                   "template": "img", "warm": 1}}
SRC = {"type": "github", "org": "my-org", "app": {"id": "1", "installation": "2", "key": "vault:a#K"},
       "labels": ["lab-macos"], "pools": ["macos"], "max_parallel": 1}


class S:
    def get(self, k, d=None):
        return {"launcher.pools": POOLS, "launcher.sources": {"personal": SRC}}.get(k, d)


class GH:
    org = "my-org"

    def __init__(self):
        self.done, self.calls, self.runners = False, [], [{"id": 9, "name": "launcher-macos-1"}]

    def api(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/installation/repositories"):
            return {"repositories": [{"name": "app", "full_name": "my-org/app", "private": True},
                                     {"name": "pub", "full_name": "my-org/pub", "private": False}]}
        if "/actions/runs?status=" in path:                      # GitHub's filter can miss queued runs: not used
            return {"workflow_runs": []}
        if "/actions/runs?per_page=50" in path:
            return {"workflow_runs": [{"id": 4, "status": "completed"}, {"id": 5, "status": "queued"},
                                      {"id": 6, "status": "in_progress"}]}
        if path.endswith("/runs/6/jobs?per_page=100"):
            return {"jobs": [{"id": 80, "status": "completed", "labels": ["self-hosted", "lab-macos"]},
                             {"id": 81, "status": "queued", "labels": ["self-hosted", "lab-macos"]}]}
        if path.endswith("/runs/5/jobs?per_page=100"):
            return {"jobs": [{"id": 77, "status": "queued", "labels": ["self-hosted", "lab-macos"]},
                             {"id": 78, "status": "queued", "labels": ["ubuntu-latest"]}]}
        if "generate-jitconfig" in path:
            return {"encoded_jit_config": "JITCFG"}
        if "/actions/jobs/77" in path:
            return {"status": "completed" if self.done else "in_progress"}
        if path.endswith("/actions/runners?per_page=100"):
            return {"runners": self.runners}
        return {}


def test_serves():
    assert ghsource.serves(SRC, ["self-hosted", "lab-macos"]) and not ghsource.serves(SRC, ["ubuntu-latest"])
    assert not ghsource.serves(SRC, ["self-hosted"])


def test_job_lifecycle(tmp_path):
    reg, gh, ran, destroyed = registry.Registry(tmp_path / "r.db"), GH(), [], []
    vid = reg.vm_add("macos", "launcher-macos-1", host="mac1.example", state="warm")
    reg.vm_set(vid, info={"ip": "192.0.2.9"})
    exec_ = lambda p, v, cmd: ran.append(cmd) or "STARTED"   # noqa: E731
    kill = lambda name, p, v: destroyed.append(v["name"])     # noqa: E731
    ghsource.tick(S(), reg, exec_, kill, now=1000, out=lambda l: None, gh_for=lambda s: gh)
    v = reg.vms()[0]
    assert v["state"] == "running" and v["job"] == "77" and v["source"] == "personal"
    assert "JITCFG" not in ran[0] and "--jitconfig" in ran[0]                    # the config travels base64, into a file
    jit = [c for c in gh.calls if "generate-jitconfig" in c[1]][0]
    assert jit[1] == "/orgs/my-org/actions/runners/generate-jitconfig" and jit[2]["name"] == "launcher-macos-1"
    assert not any("my-org/pub" in c[1] for c in gh.calls if "/actions/runs" in c[1])   # public repo skipped
    ghsource.tick(S(), reg, exec_, kill, now=1100, out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == []                                                        # still running
    gh.done = True
    ghsource.tick(S(), reg, exec_, kill, now=1200, out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == ["launcher-macos-1"] and ("DELETE", "/orgs/my-org/actions/runners/9", None) in gh.calls


def test_no_warm_vm_no_assignment(tmp_path):
    reg, gh = registry.Registry(tmp_path / "r.db"), GH()
    ghsource.tick(S(), reg, lambda *a: "STARTED", lambda *a: None, out=lambda l: None, gh_for=lambda s: gh)
    assert not any("generate-jitconfig" in c[1] for c in gh.calls)


def test_queued_jobs_of_runs_in_progress():
    gh = GH()
    ids = [j["id"] for j in ghsource.queued_jobs(gh, {"org": "my-org", "labels": ["lab-macos"], "pools": ["macos"]})]
    assert sorted(ids) == [77, 81]


def test_a_runner_that_ran_another_job_frees_its_vm(tmp_path):
    reg, gh, destroyed = registry.Registry(tmp_path / "r.db"), GH(), []
    reg.vm_add("macos", "launcher-macos-1", host="mac1.example", state="warm")
    kill = lambda name, p, v: destroyed.append(v["name"])     # noqa: E731
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1000, out=lambda l: None, gh_for=lambda s: gh)
    gh.runners = []                                             # it took another job, finished, GitHub dropped it
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1060, out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == []                                      # young: may not have registered yet
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1000 + ghsource.RUNNER_GONE_AFTER + 1,
                  out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == ["launcher-macos-1"]                   # job 77 still in_progress, but the VM is free


def test_arc_pools_are_reported_from_github():
    from shipops import launcher
    p = {"provider": "arc", "scale_set": "ci-linux", "max": 3}
    runners = [{"name": "a", "status": "online", "busy": True, "labels": [{"name": "ci-linux"}]},
               {"name": "b", "status": "online", "busy": False, "labels": [{"name": "self-hosted"}, {"name": "ci-linux"}]},
               {"name": "c", "status": "offline", "busy": False, "labels": [{"name": "ci-linux"}]},
               {"name": "d", "status": "online", "busy": True, "labels": [{"name": "lab-macos"}]}]
    a = ghsource.arc_counts(p, runners, 2)
    assert (a["busy"], a["idle"], a["online"], a["queued"], a["labels"]) == (1, 1, 2, 2, ["ci-linux"])
    txt = launcher.status_text({"linux": p}, {}, [], arc={"linux": a})
    assert "linux        arc      1/3 busy, 1 idle, 2 queued  labels ci-linux" in txt
    assert "not readable: boom" in launcher.status_text({"linux": p}, {}, [], arc={"linux": {"error": "boom"}})


def test_arc_report_reads_the_org(tmp_path):
    class Set:
        def get(self, k, d=None):
            return {"launcher.pools": {**POOLS, "linux": {"provider": "arc", "scale_set": "lab-macos", "max": 2}},
                    "launcher.sources": {"personal": SRC}}.get(k, d)
    gh = GH()
    gh.runners = [{"name": "x", "status": "online", "busy": False, "labels": [{"name": "lab-macos"}]}]
    out = ghsource.arc_report(Set(), gh_for=lambda s: gh)
    assert list(out) == ["linux"] and out["linux"]["idle"] == 1 and out["linux"]["queued"] == 4   # 77 and 81, in app and pub (ARC serves public repos too)
    assert ("GET", "/orgs/my-org/actions/runners?per_page=100", None) in gh.calls


def test_a_busy_runner_keeps_its_vm_when_its_job_ran_elsewhere(tmp_path):
    reg, gh, destroyed = registry.Registry(tmp_path / "r.db"), GH(), []
    reg.vm_add("macos", "launcher-macos-1", host="mac1.example", state="warm")
    kill = lambda name, p, v: destroyed.append(v["name"])     # noqa: E731
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1000, out=lambda l: None, gh_for=lambda s: gh)
    gh.done, gh.runners = True, [{"id": 9, "name": "launcher-macos-1", "busy": True}]   # job 77 ran on another runner
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1100, out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == []                                      # this runner is mid-way through a different job
    gh.runners = []                                             # that job ended, GitHub dropped the runner
    ghsource.tick(S(), reg, lambda *a: "STARTED", kill, now=1000 + ghsource.RUNNER_GONE_AFTER + 1,
                  out=lambda l: None, gh_for=lambda s: gh)
    assert destroyed == ["launcher-macos-1"]


def test_a_lab_job_on_a_clean_mac_starts_on_the_desktop_not_as_admin(tmp_path, monkeypatch):
    from shipops import config
    raw = {"launcher": {
        "pools": {"macos-clean": {"provider": "tart", "template": "t", "warm": 0, "labels": ["lab-macos"], "filevault": True,
                                  "job_user": "job", "admin_password": "vault:a#P", "hosts": [{"host": "mac1.example", "user": "u"}]}},
        "sources": {"lab": {"type": "github", "org": "my-org", "labels": ["lab-macos"], "pools": ["macos-clean"]}}}}
    monkeypatch.setattr(config.Settings, "secret", lambda self, ref: "ADMINPW")
    reg, gh, ran, lines = registry.Registry(tmp_path / "r.db"), GH(), [], []
    reg.vm_add("macos-clean", "launcher-macos-clean-1", host="mac1.example", state="warm")
    ghsource.tick(config.Settings(raw=raw), reg, lambda p, v, cmd, input=None: ran.append((cmd, input)) or "STARTED",
                  lambda *a: None, now=1000, out=lines.append, gh_for=lambda s: gh)
    assert reg.vms()[0]["state"] == "running", lines
    cmd, given = ran[0]
    assert "launchctl bootstrap gui/$uid" in cmd and "fdesetup enable" in cmd
    assert "ADMINPW" not in cmd and given.startswith("ADMINPW\n")
