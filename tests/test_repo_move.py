"""shipops repo <project> <OWNER/REPO>: point a project at another repo (owner word)."""
import argparse

from shipops import cli, config, steward
from shipops.registry import Registry

S = config.Settings(raw={"git": {"owners": {"nutanix": {"private": ["nutanixservices"], "public": []},
                                            "personal": {"private": ["example-org"], "public": []}}}})


def test_repo_move(tmp_path, capsys):
    reg = Registry(tmp_path / "r.db")
    reg.create("acme", owner="nutanix", repo="example-org/acme", extra={"release_repo": "nutanixservices/acme"})
    a = argparse.Namespace(name="acme", repo="nutanixservices/acme", yes=False)
    assert cli.cmd_repo(a, S, reg) == 0 and reg.get("acme")["repo"] == "example-org/acme"
    a.yes = True
    assert cli.cmd_repo(a, S, reg) == 0
    p = reg.get("acme")
    assert p["repo"] == "nutanixservices/acme" and p["owner"] == "nutanix" and p["extra"]["previous_repo"] == "example-org/acme"
    assert not p["extra"].get("release_repo")
    assert cli.cmd_repo(argparse.Namespace(name="acme", repo="elsewhere/x", yes=True), S, reg) == 1
    assert "repo" in steward.OWNER_WORD_CMDS


def test_queued_job_starts_a_vm_in_a_warm_0_pool(tmp_path):
    from shipops import ghsource, launcher
    reg = Registry(tmp_path / "r.db")
    s = config.Settings(raw={"launcher": {
        "pools": {"windows": {"provider": "nutanix", "platform": "windows", "template": {"vm": "t"}, "subnet": "s",
                              "ips": ["192.0.2.240", "192.0.2.241"], "slots": 2, "warm": 0,
                              "login": {"user": "vault:a#U", "password": "vault:a#P"}}},
        "sources": {"lab": {"type": "github", "org": "example-org", "labels": ["ci-windows"], "pools": ["windows"],
                            "max_parallel": 2}}}})
    assert launcher.check_sources(s.get("launcher.sources"), s.get("launcher.pools")) == []   # no app: ShipOps' own

    class GH:
        pass
    orig = ghsource.queued_jobs
    ghsource.queued_jobs = lambda gh, src: [{"id": 7, "repo": "example-org/x", "labels": ["ci-windows"]}]
    try:
        d = ghsource.demand(s, reg, gh_for=lambda src: GH())
    finally:
        ghsource.queued_jobs = orig
    assert d == {"windows": 1}
    assert launcher.on_demand(s.get("launcher.pools")["windows"], reg, "windows", 1) == 1
    assert launcher.on_demand(s.get("launcher.pools")["windows"], reg, "windows", 0) == 0
