import json
import time

import yaml

from shipops import cloudinit, image, nutanix

DAY = 86400
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleOnly test@example"


def img(name, age_days, crit=0, high=0, smoke=True):
    return {"name": name, "ext_id": name + "-id", "created": time.time() - age_days * DAY, "critical": crit,
            "high": high, "smoke_ok": smoke, "state": "ready"}


def test_gate_ok_with_fresh_passing_image():
    g = image.gate([img("shipops-golden-1", 1), img("shipops-golden-0", 3)])
    assert g.ok and g.image["name"] == "shipops-golden-1"


def test_gate_blocks_stale():
    g = image.gate([img("old", 9)])
    assert not g.ok and "days old" in g.reason


def test_gate_skips_failing_newest_uses_older_passing():
    g = image.gate([img("new", 0.5, crit=2), img("ok", 2)])
    assert g.ok and g.image["name"] == "ok"


def test_gate_blocks_when_nothing_passes():
    assert not image.gate([]).ok
    g = image.gate([img("bad", 1, smoke=False)])
    assert not g.ok and "smoke=failed" in g.reason


def test_summarize_scan_counts_only_fixable():
    data = {"Results": [{"Class": "os-pkgs", "Vulnerabilities": [
        {"Severity": "CRITICAL", "FixedVersion": "1.2"}, {"Severity": "CRITICAL", "FixedVersion": ""},
        {"Severity": "HIGH", "FixedVersion": "2"}, {"Severity": "MEDIUM", "FixedVersion": "3"}]}]}
    out = image.summarize_scan(json.dumps(data))
    assert (out["critical"], out["high"]) == (1, 1)
    assert image.summarize_scan("") == {"critical": 0, "high": 0, "app_critical": 0, "app_high": 0}


def test_summarize_scan_splits_os_and_bundled():
    data = {"Results": [
        {"Class": "os-pkgs", "Vulnerabilities": [{"Severity": "CRITICAL", "FixedVersion": "1"}, {"Severity": "HIGH", "FixedVersion": "1"}]},
        {"Class": "lang-pkgs", "Vulnerabilities": [{"Severity": "HIGH", "FixedVersion": "2"}, {"Severity": "CRITICAL", "FixedVersion": ""}]}]}
    assert image.summarize_scan(json.dumps(data)) == {"critical": 1, "high": 1, "app_critical": 0, "app_high": 1}


def test_to_delete_keeps_newest():
    imgs = [img(f"i{n}", n) for n in range(5)]
    assert [i["name"] for i in image.to_delete(imgs, keep=3)] == ["i3", "i4"]


def test_image_from_disk_body():
    b = nutanix.image_from_disk_body("shipops-golden-20261116", "disk-1", ["c1", "c2"])
    assert b["type"] == "DISK_IMAGE" and b["source"]["$objectType"] == "vmm.v4.content.VmDiskSource"
    assert b["source"]["extId"] == "disk-1" and b["clusterLocationExtIds"] == ["c1", "c2"]


def test_builder_user_data():
    doc = yaml.safe_load(cloudinit.render_builder([KEY], packages=image.packages(), runcmd=image.runcmd()))
    assert doc["package_upgrade"] is True and "postgresql-client" in doc["packages"] and "podman" not in doc["packages"]
    assert any("download.docker.com" in " ".join(c) for c in doc["runcmd"]) and any("cli.github.com" in " ".join(c) for c in doc["runcmd"])
    assert any("claude.ai/install.sh" in " ".join(c) for c in doc["runcmd"])
    assert any("trivy" in " ".join(c) for c in doc["runcmd"])


def test_gate_requires_ready_state():
    ok = img("a", 0.5)
    assert image.gate([ok]).ok
    for state in ("building", "testing", "failed"):
        assert not image.gate([{**ok, "state": state}]).ok
    assert not image.gate([{**ok, "critical": None}]).ok


def test_tools_and_packages_from_settings_and_smoke():
    from shipops import config
    s = config.Settings(raw={"image": {"tools": ["docker", "nope"], "packages": ["git", "htop"]}})
    assert image.tools(s) == ["docker"] and image.packages(s) == ["git", "htop"]
    assert not any("cli.github.com" in c for c in image.runcmd(s)) and any("docker" in c for c in image.runcmd(s))
    smoke = image.smoke_cmd(s)
    assert "FAIL:docker" in smoke and "FAIL:claude" in smoke and "FAIL:gh" not in smoke and smoke.endswith("SMOKE-DONE")
    assert image.tools(config.Settings(raw={"image": {"tools": []}})) == []          # all off is allowed
