import base64
import json
from datetime import datetime, timezone

import pytest
import yaml

from shipops import cloudinit, config, nutanix, registry, session

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleOnly test@example"


def render(name="demo-app"):
    return cloudinit.render(cloudinit.VmUserData(name=name, ssh_public_keys=[KEY], git_name="dev",
                                                 git_email="1+dev@users.noreply.github.com"))


def test_user_data_is_valid_cloud_config():
    text = render()
    assert text.startswith("#cloud-config\n")
    doc = yaml.safe_load(text)
    assert doc["hostname"] == "demo-app"
    assert doc["users"][0]["ssh_authorized_keys"] == [KEY]
    assert doc["ssh_pwauth"] is False
    assert "geoip" not in doc["apt"] and doc["apt"]["primary"][0]["uri"]   # geoip is rejected by current cloud-init
    paths = {f["path"] for f in doc["write_files"]}
    assert "/etc/udev/rules.d/99-shipops-hotplug.rules" in paths
    bashrc = next(f for f in doc["write_files"] if f["path"].endswith(".bashrc"))
    assert "tmux new-session -A -s demo-app" in bashrc["content"] and bashrc["defer"] is True


def test_user_data_unsets_api_keys():
    assert "unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN" in render()


@pytest.mark.parametrize("bad", ["Demo", "a", "1abc", "has_underscore", "x" * 40, "trailing-"])
def test_bad_names_rejected(bad):
    with pytest.raises(ValueError):
        cloudinit.validate_name(bad)


def test_private_key_rejected():
    with pytest.raises(ValueError):
        cloudinit.render(cloudinit.VmUserData(name="demo-app", ssh_public_keys=["-----BEGIN OPENSSH PRIVATE KEY-----"],
                                              git_name="d", git_email="d@example.com"))


def test_vm_spec_shape():
    spec = nutanix.build_vm_spec(nutanix.VmRequest(
        name="shipops-demo", cluster_ext_id="c", subnet_ext_id="s", storage_container_ext_id="sc",
        image_ext_id="img", vcpu=8, memory_gib=16, disk_gib=80, user_data="#cloud-config\n"))
    assert spec["numSockets"] == 8 and spec["numCoresPerSocket"] == 1
    assert spec["isCpuHotplugEnabled"] is True
    assert spec["memorySizeBytes"] == 16 * nutanix.GIB
    assert spec["nics"][0]["networkInfo"]["ipv4Config"]["shouldAssignIp"] is True
    assert spec["nics"][0]["backingInfo"]["$objectType"].endswith("EmulatedNic")
    disk = spec["disks"][0]["backingInfo"]
    assert disk["dataSource"]["reference"]["imageExtId"] == "img"
    ci = spec["guestCustomization"]["config"]
    assert ci["datasourceType"] == "CONFIG_DRIVE_V2"
    assert base64.b64decode(ci["cloudInitScript"]["value"]).decode() == "#cloud-config\n"
    assert "machineType" in spec and "bootConfig" in spec   # never machineType without bootConfig (VMM-30104)


def test_vm_ip_from_learned_and_static():
    assert nutanix.vm_ipv4({"nics": [{"networkInfo": {"ipv4Info": {"learnedIpAddresses": [{"value": "192.0.2.5"}]}}}]}) == "192.0.2.5"
    assert nutanix.vm_ipv4({"nics": [{"nicNetworkInfo": {"ipv4Config": {"ipAddress": {"value": "192.0.2.6"}}}}]}) == "192.0.2.6"
    assert nutanix.vm_ipv4({"nics": []}) is None


NOW = datetime(2026, 11, 16, tzinfo=timezone.utc)


@pytest.mark.parametrize("payload,state", [
    ({"loggedIn": False}, "needs_login"),
    ({"loggedIn": True, "authMethod": "api_key"}, "wrong_auth"),
    ({"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2026-12-11T11:35:19.824Z"}, "ok"),
    ({"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2026-11-17T00:00:00Z"}, "renew_soon"),
    ({"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2026-11-15T00:00:00Z"}, "needs_login"),
])
def test_auth_status_parsing(payload, state):
    assert session.parse_auth_status(json.dumps(payload), now=NOW).state == state


def test_auth_status_garbage():
    assert session.parse_auth_status("not json").state == "unknown"      # no answer is not a logout
    assert session.parse_auth_status("{}").state == "unknown"            # the probe's stand-in when claude failed


def test_registry_roundtrip(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("demo-app", owner="personal", extra={"idea": "x"})
    with pytest.raises(ValueError):
        reg.create("demo-app")
    reg.update("demo-app", state="active", extra={"login": "ok"})
    p = reg.get("demo-app")
    assert p["state"] == "active" and p["extra"] == {"idea": "x", "login": "ok"}
    reg.audit("test", "create", "demo-app", a=1)
    assert reg.audit_log("demo-app")[0]["action"] == "create"


def test_secret_must_be_reference():
    with pytest.raises(config.ConfigError):
        config.resolve_secret("plain-value")


def test_secret_env(monkeypatch):
    monkeypatch.setenv("SHIPOPS_TEST_SECRET", "s3cret")
    assert config.resolve_secret("env:SHIPOPS_TEST_SECRET") == "s3cret"


def test_example_config_loads():
    s = config.load("shipops.example.yaml")
    assert set(s.sizes()) >= {"s", "m", "l"}
    assert "cluster-a" in s.clusters()


def test_vm_spec_newer_api_nic_names():
    spec = nutanix.build_vm_spec(nutanix.VmRequest(
        name="x", cluster_ext_id="c", subnet_ext_id="s", storage_container_ext_id="sc",
        image_ext_id="img", vcpu=1, memory_gib=2, disk_gib=40, user_data="#cloud-config\n"), vmm_version="v4.3")
    nic = spec["nics"][0]
    assert "nicBackingInfo" in nic and nic["nicNetworkInfo"]["subnet"]["extId"] == "s"


from shipops import tofu


def test_agent_command_named_remote_control_with_prompt():
    cmd = session.agent_command("gt8", "opus", "add tyre warnings", resume=False)
    assert cmd.startswith("cd ~/shipops/gt8 && claude --remote-control gt8 --model opus ")
    assert cmd.endswith("'add tyre warnings'")
    assert "--continue" in session.agent_command("gt8", None, None, resume=True)


def test_agent_command_quotes_hostile_prompt():
    cmd = session.agent_command("gt8", None, "x'; rm -rf / #", resume=False)
    assert "rm -rf / #'" in cmd and cmd.count("claude") == 1


def test_tofu_entry_and_removed():
    line = tofu.map_entry("gt8-app", "shipops-gt8-app", "uuid-1", "a")
    assert 'gt8_app = { ext_id = "uuid-1", name = "shipops-gt8-app", cluster = "a" }' in line
    assert 'project["gt8_app"]' in tofu.removed_block("gt8-app") and "destroy = false" in tofu.removed_block("gt8-app")
    assert "prevent_destroy" not in tofu.PROJECT_VMS_TF.split("lifecycle")[1].split("ignore_changes")[0]
    assert "memory_size_bytes" in tofu.PROJECT_VMS_TF.split("ignore_changes")[1]


def test_tofu_add_to_locals():
    text = tofu.add_to_locals("", tofu.map_entry("a-b", "n", "e", "a"))
    assert "project_vms = {" in text and "a_b" in text
    text2 = tofu.add_to_locals(text, tofu.map_entry("c-d", "n2", "e2", "b"))
    assert "a_b" in text2 and "c_d" in text2


def test_cli_adopt_and_list(tmp_path, capsys):
    from shipops import cli
    cfg = tmp_path / "s.yaml"
    cfg.write_text(open("shipops.example.yaml").read().replace("~/.local/share/shipops/registry.db",
                                                               str(tmp_path / "r.db")))
    assert cli.main(["--config", str(cfg), "adopt", "home-assistant", "--repo", "example-org/infra-repo",
                     "--subdir", "stacks/home-assistant"]) == 0
    assert cli.main(["--config", str(cfg), "list"]) == 0
    out = capsys.readouterr().out
    assert "home-assistant" in out and "imported" in out
    assert cli.main(["--config", str(cfg), "adopt", "home-assistant", "--repo", "x/y"]) == 1


def test_cli_new_is_dry_run_without_yes(tmp_path, capsys):
    from shipops import cli
    cfg = tmp_path / "s.yaml"
    cfg.write_text(open("shipops.example.yaml").read().replace("~/.local/share/shipops/registry.db",
                                                               str(tmp_path / "r.db")))
    assert cli.main(["--config", str(cfg), "new", "demo-app", "--idea", "x"]) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert cli.main(["--config", str(cfg), "list"]) == 0
    assert "no projects yet" in capsys.readouterr().out


def test_registry_expands_home(tmp_path, monkeypatch):
    from shipops import registry
    monkeypatch.setenv("HOME", str(tmp_path))
    r = registry.Registry("~/state/registry.db")
    assert str(r.path) == str(tmp_path / "state/registry.db") and "~" not in str(r.path)


def test_host_entry_resets_project_known_hosts(tmp_path, monkeypatch):
    from shipops import keys
    monkeypatch.setenv("SHIPOPS_KEY_DIR", str(tmp_path / "k")); monkeypatch.setenv("SHIPOPS_SSH_CONFIG", str(tmp_path / "cfg"))
    kh = tmp_path / "k" / "known_hosts.d" / "gt8"
    kh.parent.mkdir(parents=True); kh.write_text("192.0.2.5 ssh-ed25519 OLDKEY\n")
    keys.write_host_entry("gt8", "192.0.2.5")
    assert not kh.exists() and f"UserKnownHostsFile {kh}" in (tmp_path / "cfg").read_text()


def test_claude_linked_onto_path():
    import yaml
    doc = yaml.safe_load(render())
    assert any("ln -sf" in " ".join(c) and "/usr/local/bin/claude" in " ".join(c) for c in doc["runcmd"] if isinstance(c, list))


def test_login_url_found_on_claude_com():
    from shipops import session
    pane = ("Opening browser to sign in…\nIf the browser didn't open, visit: https://claude.com/cai/oauth/authorize?code=true&client_id=x"
            "&state=abc\nPaste code here if prompted >")
    m = session.URL_RE.search(pane)
    assert m and m.group(0).startswith("https://claude.com/cai/oauth/authorize") and m.group(0).endswith("state=abc")


def test_gate_sessions_in_a_pod_get_the_incluster_kubectl_env():
    from shipops import gate
    assert gate.incluster_env({}, True) == {"KUBERNETES_SERVICE_HOST": "kubernetes.default.svc", "KUBERNETES_SERVICE_PORT": "443"}
    assert gate.incluster_env({"KUBERNETES_SERVICE_HOST": "198.18.2.1"}, True) == {} and gate.incluster_env({}, False) == {}
