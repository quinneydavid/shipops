"""shipops apply: steps from a plan, free storage addresses, downtime only with permission (fakes, no Prism)."""
import os
from shipops import apply, needs
from shipops.registry import Registry


class S:
    def __init__(self):
        self.kv = {"hypervisor.storage_static.range": ["198.18.1.240", "198.18.1.242"], "hypervisor.clusters": {"a": {}},
                   "needs.storage.volumes": {"bulk": "/volume2"}, "backup.provider": "hycu",
                   "backup.hycu.policy": "Daily-7days", "backup.hycu.exclude_policy": "Exclude"}

    def get(self, k, d=None):
        return self.kv.get(k, d)

    def clusters(self):
        return {"a": {"serve_subnet_ext_id": "serve", "storage_subnet_ext_id": "stor"}}


class Prism:
    def __init__(self):
        self.vm = {"numSockets": 4, "numCoresPerSocket": 1, "memorySizeBytes": 8 * 2**30, "powerState": "ON",
                   "nics": [{"extId": "n1", "nicBackingInfo": {"macAddress": "aa"}, "nicNetworkInfo": {"subnet": {"extId": "dev"}}}]}
        self.calls = []

    def get_vm(self, vid):
        return self.vm, "etag"

    def resize(self, vid, vcpu=None, memory_gib=None):
        self.calls.append(("resize", vcpu, memory_gib))


def test_next_storage_ip_skips_held_addresses(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("a", extra={"storage_nic": {"ip": "198.18.1.240"}})
    assert apply.next_storage_ip(S(), reg) == "198.18.1.241"
    assert apply.next_storage_ip(S(), reg, exclude={"198.18.1.241", "198.18.1.242"}) is None


def test_plan_for_a_fresh_vm_project_and_run_rules(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("shop", cluster="a", vm_ext_id="v1", extra={})
    wanted = needs.resolve({"runtime": {"kind": "vm", "vcpu": 8, "memory_gib": 16},
                            "storage": [{"name": "content", "size_gib": 10, "use": "content"}],
                            "route": {"name": "shop", "port": 8080}})
    pr = Prism()
    steps = {s.name: s for s in apply.plan_steps(S(), reg, reg.get("shop"), wanted, client=pr, ssh=lambda *a, **k: "")}
    assert steps["vm.serving"].how == "auto" and steps["vm.size"].how == "auto" and "now 4 / 8" in steps["vm.size"].what
    assert steps["vm.network"].how == "downtime" and steps["storage.nic"].how == "downtime" and "198.18.1.240" in steps["storage.nic"].what
    assert steps["storage.share"].how == "manual" and steps["route"].how == "manual"
    lines = []
    apply.run(list(steps.values()), yes=True, allow_downtime=False, out=lines.append)
    assert ("resize", 8, 16) in pr.calls and reg.get("shop")["extra"]["serving"] is True
    assert not any("vm.network: applied" in l for l in lines)                  # downtime steps wait for permission


class GH:
    org = "lab"

    def __init__(self, needs_yaml):
        self.files, self.comments, self.posted = {"main": needs_yaml, "h1": needs_yaml}, [], []

    def for_owner(self, o):
        return self

    def pulls(self, repo, limit=10):
        return [{"number": 7, "state": "open", "head": {"sha": "h1"}}]

    def file(self, repo, path, ref="main"):
        return self.files.get(ref)

    def branch_sha(self, repo, b="main"):
        return "main"

    def repo_info(self, repo):
        return {"default_branch": "main"}

    def api(self, method, path, body=None):
        if method == "GET":
            return self.comments
        self.posted.append((method, path, body))
        if method == "POST":
            self.comments.append({"id": 1, "body": body["body"]})
        return {}


def test_needs_tick_comments_once_applies_auto_and_keeps_pending(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.create("shop", cluster="a", vm_ext_id="v1", repo="lab/shop", extra={})
    gh = GH("needs:\n  runtime: {kind: vm, vcpu: 8, memory_gib: 16}\n  storage: [{name: c, size_gib: 5, use: content}]\n")
    pr = Prism()
    apply.needs_tick(S(), reg, lambda: gh, lambda: pr, live=True, out=lambda *_: None)
    assert len([p for p in gh.posted if p[0] == "POST"]) == 1 and "storage c: 5 GiB nfs on bulk" in gh.comments[0]["body"]
    x = reg.get("shop")["extra"]
    assert x["serving"] is True and ("resize", 8, 16) in pr.calls
    assert {n["name"] for n in x["needs_pending"]} >= {"vm.network", "storage.nic", "storage.share"}
    apply.needs_tick(S(), reg, lambda: gh, lambda: pr, live=True, out=lambda *_: None)    # nothing changed: no new comment
    assert len([p for p in gh.posted if p[0] == "POST"]) == 1


def test_importvm_helpers(tmp_path):
    from shipops import importvm
    assert importvm.claude_dir("/home/dev/shipops/open.brisket") == "-home-dev-shipops-open-brisket"
    (tmp_path / "a.jsonl").write_text("projects/shop\n" * 25)
    (tmp_path / "b.jsonl").write_text("projects/shop\n" * 3 + "other\n")
    assert [os.path.basename(f) for f in importvm.pick_sessions(str(tmp_path), "projects/shop")] == ["a.jsonl"]
