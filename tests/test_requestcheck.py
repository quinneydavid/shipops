"""Requests checked when filed: needs covers it, another project's repo, the same ask again (through the gate)."""
import json
import time

from shipops import config, gate
from shipops.registry import Registry

S = config.Settings(raw={"git": {"org": "example-org"}})


def ask(reg, project, kind, what, change="", why="the emulators need it"):
    return gate.handle(project, "request", S, reg, stdin_text=json.dumps({"kind": kind, "what": what, "why": why, "change": change}))


def lab(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("android-lab", extra={})
    reg.create("satmux", extra={})
    return reg


def test_kvm_and_resize_are_needs_with_live_status(tmp_path):
    reg = lab(tmp_path)
    out = ask(reg, "android-lab", "lab-change", "Enable CPU virtualisation passthrough (/dev/kvm) and resize to 8 vCPU / 16 GiB RAM")
    assert not out["ok"] and "runtime: {kvm: true}" in out["error"] and "vcpu: <n>" in out["error"]
    assert "not declared in project.yaml yet" in out["error"] and reg.requests("android-lab") == []
    reg.update("android-lab", extra={"needs_pending": [{"name": "vm.kvm", "how": "downtime", "what": "kvm", "note": ""}]})
    out = ask(reg, "android-lab", "lab-change", "Please turn on KVM for the emulators")
    assert "vm.kvm: waiting for the owner's approval on the dashboard" in out["error"]


def test_another_projects_repo_points_to_provides(tmp_path):
    reg = lab(tmp_path)
    out = ask(reg, "android-lab", "access", "Read access for the project token to example-org/satmux", "contents:read on satmux")
    assert not out["ok"] and "needs.provides" in out["error"] and "integrations: [{service: satmux}]" in out["error"]


def test_same_ask_goes_onto_the_open_or_recent_request(tmp_path):
    reg = lab(tmp_path)
    first = ask(reg, "android-lab", "other", "TestFlight invite for the external tester of the iOS app")
    again = ask(reg, "android-lab", "other", "Invite the external tester to TestFlight for the iOS app again")
    assert again["reused"] and again["id"] == first["id"] and len(reg.requests("android-lab")) == 1
    assert "Asked again" in reg.request_get(first["id"])["note"]
    reg.request_set(first["id"], "done", "invited", "op")                     # finished: never reopened by a merge
    third = ask(reg, "android-lab", "other", "TestFlight invite for the external tester of the iOS app")
    assert third["id"] != first["id"] and reg.request_get(first["id"])["state"] == "done"
    fourth = third
    long = ask(reg, "android-lab", "other", "Feedback: TestFlight invite flow, build logs held open, results missing, "
               "summaries show bundler noise, request filter refuses disk, requests command hangs sometimes")
    assert long["id"] != third["id"]                                          # a big new report is its own request
    assert ask(reg, "android-lab", "other", "A model card for the tablet demo")["id"] not in (first["id"], fourth["id"])


def test_feedback_mentioning_disk_is_not_a_needs_refusal():
    from shipops import requestcheck
    body = {"kind": "other", "what": "Feedback on builds: logs, held-open jobs", "why": "the disk filled once", "change": "more disk space for logs"}
    assert requestcheck.covered(body, {"name": "acme", "extra": {}}, []) is None
    body = {"kind": "lab-change", "what": "A bigger disk for the VM", "why": "", "change": ""}
    assert requestcheck.covered(body, {"name": "acme", "extra": {}}, []) is not None


def test_requests_does_not_read_stdin():
    class Never:
        def read(self, n):
            raise AssertionError("read stdin")
    assert gate.stdin_for("requests", Never()) == ""
    assert gate.stdin_for("request-take 4", Never()) == ""
    import io
    assert gate.stdin_for("request", io.StringIO("{}")) == "{}"
    assert gate.stdin_for("gitops-pr topic", io.StringIO("p")) == "p"
