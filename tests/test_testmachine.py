"""Test machines (builder kind test): revert before and after, owner lock, only the target's script."""
from shipops import buildq, testmachine

B = {"kind": "test", "os": "windows", "host": "192.0.2.10", "user": "shipops-test", "lock_users": ["david"],
     "prism": {"vm": "vm-1", "recovery_point": "rp-1", "user": "vault:a#U", "password": "vault:a#P"}}
YAML = "builds:\n  - {name: windows-install, builder: wintest, script: scripts/install-test.ps1}\n"


class S:
    def get(self, k, d=None):
        return {"builders": {"wintest": B}}.get(k, d)


def test_settings_check():
    assert buildq.check_builders({"wintest": B}) == []
    bad = dict(B, prism={"vm": "x"})
    assert any("prism.recovery_point" in p for p in buildq.check_builders({"wintest": bad}))


def test_script_of_and_owner_busy():
    assert testmachine.script_of(YAML, "windows-install") == "scripts/install-test.ps1"
    assert testmachine.script_of("builds: [{name: t, builder: w, script: ../x.ps1}]", "t") is None
    q = " USERNAME   SESSIONNAME  ID  STATE\n>david      rdp-tcp#0     2  Active\n shipops-test            3  Disc\n"
    assert testmachine.owner_busy(q, ["david"]) == "david"
    assert testmachine.owner_busy(q.replace("Active", "Disc"), ["david"]) is None


class Reg:
    def __init__(self, jobs):
        self.jobs_, self.audits, self.reqs, self.set = jobs, [], [], []

    def jobs(self, builder=None, states=None, oldest_first=False, limit=None):
        return [j for j in self.jobs_ if j["state"] in states]

    def job_set(self, jid, **kw):
        self.set.append((jid, kw))
        for j in self.jobs_:
            if j["id"] == jid:
                j.update(kw)

    def get(self, p):
        return {"repo": "lab/acme"}

    def audit(self, *a, **k):
        self.audits.append((a, k))

    def audit_log(self, *a, **k):
        return []

    def request_add(self, *a, **k):
        self.reqs.append((a, k))
        return 1, True


class TM:
    script_kind = staticmethod(testmachine.script_kind)
    owner_busy = staticmethod(testmachine.owner_busy)
    script_of = staticmethod(testmachine.script_of)
    out_of_service = staticmethod(lambda reg, name: False)
    take_out = staticmethod(testmachine.take_out)

    def __init__(self, fail=False):
        self.reverts, self.fail = 0, fail

    def client(self, settings, b):
        return None

    def revert(self, c, b):
        self.reverts += 1
        if self.fail:
            raise RuntimeError("revert refused")

    def wait_ssh(self, ssh, name, b, **k):
        return True


def files(repo, sha, path):
    return {"project.yaml": YAML, "scripts/install-test.ps1": "Write-Output 'shipops-result: ok=1'"}.get(path)


def test_start_reverts_then_runs_only_the_script():
    reg, tm, sent = Reg([{"id": 7, "state": "queued", "project": "acme", "target": "windows-install", "sha": "a" * 40,
                          "refname": "v1", "mode": "check"}]), TM(), []

    def ssh(name, b, cmd, stdin="", timeout=60):
        sent.append(cmd)
        if cmd == "quser":
            raise RuntimeError("no users")
        return "STARTED"
    buildq.tick(S(), reg, lambda r: "tok", lambda p, t: None, True, ssh=ssh, file_for=files, tm=tm, out=lambda l: None)
    assert tm.reverts == 1 and reg.jobs_[0]["state"] == "running" and sent[0] == "quser"
    assert sent[-1].startswith("powershell -NoProfile")


def test_owner_logged_in_waits():
    reg, tm = Reg([{"id": 7, "state": "queued", "project": "acme", "target": "windows-install", "sha": "a" * 40,
                    "refname": "v1", "mode": "check"}]), TM()
    ssh = lambda name, b, cmd, stdin="", timeout=60: ">david rdp-tcp#0 2 Active"  # noqa: E731
    buildq.tick(S(), reg, lambda r: "tok", lambda p, t: None, True, ssh=ssh, file_for=files, tm=tm, out=lambda l: None)
    assert tm.reverts == 0 and reg.jobs_[0]["state"] == "queued"


def test_failed_revert_takes_the_machine_out():
    reg, tm = Reg([{"id": 7, "state": "queued", "project": "acme", "target": "windows-install", "sha": "a" * 40,
                    "refname": "v1", "mode": "check"}]), TM(fail=True)

    def ssh(name, b, cmd, stdin="", timeout=60):
        raise RuntimeError("no users")
    buildq.tick(S(), reg, lambda r: "tok", lambda p, t: None, True, ssh=ssh, file_for=files, tm=tm, out=lambda l: None)
    assert reg.jobs_[0]["state"] == "failed" and reg.reqs and any(a[0][1] == "builder-out" for a in reg.audits)


def test_runner_busy_file_makes_builds_wait_and_lock_is_written():
    mac = {"kind": "apple", "host": "mac.example", "user": "ci", "command": "make {mode}",
           "busy_file": "/Users/Shared/runner-busy", "lock_file": "/Users/Shared/shipops-build-busy"}

    class S2:
        def get(self, k, d=None):
            return {"builders": {"mac": mac}}.get(k, d)
    reg = Reg([{"id": 3, "state": "queued", "project": "satmux", "target": "ios", "sha": "b" * 40, "refname": "v1", "mode": "check"}])
    sent = []
    busy = {"v": "BUSY"}

    def ssh(name, b, cmd, stdin="", timeout=60):
        sent.append(cmd)
        return busy["v"] if "runner-busy" in cmd else "STARTED"
    buildq.tick(S2(), reg, lambda r: "t", lambda p, t: None, True, ssh=ssh, out=lambda l: None)
    assert reg.jobs_[0]["state"] == "queued"
    busy["v"] = "FREE"
    buildq.tick(S2(), reg, lambda r: "t", lambda p, t: None, True, ssh=ssh, out=lambda l: None)
    assert reg.jobs_[0]["state"] == "running" and "touch '/Users/Shared/shipops-build-busy'" in sent
