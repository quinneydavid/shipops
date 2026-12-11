"""needs.runtime.kvm: validation, the VM spec at creation, and the downtime step (fakes, no Prism)."""
import pytest

from shipops import apply, cloudinit, needs, nutanix
from shipops.registry import Registry

from tests.test_apply import S


def test_resolve_kvm():
    items = needs.resolve({"runtime": {"kind": "vm", "kvm": True}})
    kvm = [i for i in items if i.kind == "kvm"]
    assert len(kvm) == 1 and "/dev/kvm" in kvm[0].describe()
    assert not [i for i in needs.resolve({"runtime": {"kind": "vm", "kvm": False}}) if i.kind == "kvm"]
    with pytest.raises(needs.NeedsError, match="kvm: true or false"):
        needs.resolve({"runtime": {"kind": "vm", "kvm": "yes"}})


def test_new_vm_spec_and_user_data_with_kvm():
    req = dict(name="x", cluster_ext_id="c", subnet_ext_id="s", storage_container_ext_id="sc", image_ext_id="i",
               vcpu=2, memory_gib=4, disk_gib=20, user_data="#cloud-config\n")
    assert "enabledCpuFeatures" not in nutanix.build_vm_spec(nutanix.VmRequest(**req))
    assert nutanix.build_vm_spec(nutanix.VmRequest(**req, kvm=True))["enabledCpuFeatures"] == ["HARDWARE_VIRTUALIZATION"]
    ud = cloudinit.render(cloudinit.VmUserData(name="android-x", ssh_public_keys=[
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIG9G9pVTa149435am1CEogKex89ndhC1TbqcvvDuAcKz t"],
        git_name="t", git_email="t@example.org", kvm=True))
    assert "- kvm" in ud


class Prism:
    def __init__(self):
        self.vm = {"powerState": "ON", "enabledCpuFeatures": []}
        self.calls = []

    def get_vm(self, vid):
        return self.vm, "etag"

    def power(self, vid, action):
        self.calls.append(action)
        self.vm["powerState"] = "ON" if action == "power-on" else "OFF"
        if action == "power-on":
            self.vm["nics"] = [{"nicNetworkInfo": {"ipv4Info": {"learnedIpAddresses": [{"value": "192.0.2.9"}]}}}]

    def wait_power(self, vid, state, timeout=0):
        assert self.vm["powerState"] == state

    def enable_kvm(self, vid):
        assert self.vm["powerState"] == "OFF"            # AHV only takes it with the VM off
        self.calls.append("enable_kvm")
        self.vm["enabledCpuFeatures"] = ["HARDWARE_VIRTUALIZATION"]


def test_kvm_step_is_downtime_then_done(tmp_path, monkeypatch):
    monkeypatch.setattr(apply.time, "sleep", lambda s: None)
    monkeypatch.setattr(nutanix, "vm_ipv4", lambda vm: "192.0.2.9" if vm.get("powerState") == "ON" else None)
    reg = Registry(tmp_path / "r.db")
    reg.create("android-x", cluster="a", vm_ext_id="v1", extra={})
    wanted = needs.resolve({"runtime": {"kind": "vm", "kvm": True}})
    pr, cmds = Prism(), []

    def ssh(host, cmd, **kw):
        cmds.append(cmd)
        return "kvm-ok" if "test -c /dev/kvm" in cmd else "ok"
    step = {s.name: s for s in apply.plan_steps(S(), reg, reg.get("android-x"), wanted, client=pr, ssh=ssh)}["vm.kvm"]
    assert step.how == "downtime"
    lines = []
    apply.run([step], yes=True, allow_downtime=False, out=lines.append)
    assert "enable_kvm" not in pr.calls                                   # waits for the owner's approval
    apply.run([step], yes=True, allow_downtime=True, out=lines.append)
    assert pr.calls[-2:] == ["enable_kvm", "power-on"] and "usermod -aG kvm" in cmds[0]
    assert reg.get("android-x")["extra"]["kvm"] is True
    again = {s.name: s for s in apply.plan_steps(S(), reg, reg.get("android-x"), wanted, client=pr, ssh=ssh)}["vm.kvm"]
    assert again.how == "done"


def test_kvm_step_fails_when_the_guest_has_no_dev_kvm(monkeypatch):
    monkeypatch.setattr(apply.time, "sleep", lambda s: None)
    monkeypatch.setattr(nutanix, "vm_ipv4", lambda vm: "192.0.2.9")
    with pytest.raises(ValueError, match="no /dev/kvm"):
        apply.enable_kvm(Prism(), "v1", "android-x", lambda h, c, **k: "")
