"""ShipOps on Kubernetes: gate blocks, moving the gate, the operator door, CronJob rows, own Vault paths."""
import subprocess

import pytest

from shipops import config, gate, settings_view
from shipops.cloudinit import VmUserData, render


def test_ssh_block_default_port_left_out():
    b = gate.ssh_block("shipops-gate", "192.0.2.9", "shipops", "~/.ssh/shipops-gate", 22)
    assert "Port" not in b
    assert b.startswith("Host shipops-gate\n  HostName 192.0.2.9\n  User shipops\n")


def test_ssh_block_custom_port():
    assert "  Port 2222\n" in gate.ssh_block("g", "h", "u", "~/k", "2222")


def test_cloudinit_gate_block_has_port():
    doc = render(VmUserData(name="demo", ssh_public_keys=["ssh-ed25519 AAAA x"], git_name="n", git_email="e@x",
                            gate_host="192.0.2.9", gate_user="shipops", gate_port=2200))
    assert "Port 2200" in doc


def test_replace_block_keeps_other_hosts(tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text("Host other\n  HostName 1.2.3.4\n\nHost shipops-gate\n  HostName old.example\n  User alex\n"
                   "  IdentityFile ~/.ssh/shipops-gate\n\nHost last\n  User x\n")
    new = gate.ssh_block("shipops-gate", "192.0.2.9", "shipops", "~/.ssh/shipops-gate")
    cmd = gate.replace_block_command(str(cfg), "shipops-gate", new)
    py = cmd.split("<<'SHIPOPS_PY'\n", 1)[1].split("SHIPOPS_PY\n", 1)[0]
    subprocess.run(["python3", "-c", py], check=True)
    text = cfg.read_text()
    assert "old.example" not in text and "User alex" not in text
    assert "Host other\n  HostName 1.2.3.4" in text and "Host last\n  User x" in text
    assert text.count("Host shipops-gate") == 1 and "HostName 192.0.2.9" in text


def test_replace_block_on_missing_file(tmp_path):
    cfg = tmp_path / "nope"
    cmd = gate.replace_block_command(str(cfg), "shipops-gate", "Host shipops-gate\n  HostName h\n")
    py = cmd.split("<<'SHIPOPS_PY'\n", 1)[1].split("SHIPOPS_PY\n", 1)[0]
    subprocess.run(["python3", "-c", py], check=True)
    assert cfg.read_text() == "Host shipops-gate\n  HostName h\n"


@pytest.mark.parametrize("original,want", [
    ("shipops list", ["list"]),
    ("HOME=/home/x shipops status demo", ["status", "demo"]),
    ("change demo 'fix the login page' --yes", ["change", "demo", "fix the login page", "--yes"]),
])
def test_cli_args_allowed(original, want):
    assert gate.cli_args(original, gate.CLI_ALLOW_DEFAULT) == want


@pytest.mark.parametrize("original", ["", "shipops", "bash -i", "shipops gate demo", "shipops dashboard",
                                      "list --config /tmp/x.yaml", "list --config=/tmp/x.yaml"])
def test_cli_args_refused(original):
    with pytest.raises(ValueError):
        gate.cli_args(original, gate.CLI_ALLOW_DEFAULT)


def test_cli_authorized_line():
    line = gate.cli_authorized_line("opsbot", "ssh-ed25519 AAAAkey opsbot", "/usr/local/bin/shipops")
    assert line.startswith('command="/usr/local/bin/shipops gate-cli opsbot",no-pty,')
    with pytest.raises(ValueError):
        gate.cli_authorized_line("Bad Label", "ssh-ed25519 AAAA", "shipops")
    with pytest.raises(ValueError):
        gate.cli_authorized_line("opsbot", "ssh-rsa AAAA", "shipops")


def test_write_authorized_kinds_do_not_clash(tmp_path):
    f = tmp_path / "ak"
    gate.write_authorized(str(f), "opsbot", "line-a", kind="shipops-cli")
    gate.write_authorized(str(f), "opsbot", "line-b")                 # a project called opsbot: separate line
    gate.write_authorized(str(f), "opsbot", "line-c", kind="shipops-cli")
    lines = f.read_text().splitlines()
    assert lines == ["line-b shipops-gate:opsbot", "line-c shipops-cli:opsbot"]


def test_cronjob_rows():
    doc = {"items": [
        {"metadata": {"name": "shipops-tick"}, "spec": {"schedule": "*/5 * * * *"},
         "status": {"lastScheduleTime": "2026-11-18T01:00:00Z", "lastSuccessfulTime": "2026-11-18T01:00:20Z"}},
        {"metadata": {"name": "shipops-nightly"}, "spec": {"schedule": "0 3 * * *"},
         "status": {"lastScheduleTime": "2026-11-18T03:00:00Z", "lastSuccessfulTime": "2026-11-17T03:00:30Z"}},
        {"metadata": {"name": "shipops-image"}, "spec": {"schedule": "30 1 * * *"},
         "status": {"lastScheduleTime": "2026-11-18T01:30:00Z", "active": [{"name": "x"}]}},
        {"metadata": {"name": "shipops-morning"}, "spec": {"schedule": "30 7 * * *"}, "status": {}},
        {"metadata": {"name": "other"}, "status": {}},
    ]}
    rows = {r["name"]: r for r in settings_view.cronjob_rows(doc)}
    assert set(rows) == {"tick", "nightly", "image", "morning"}
    assert rows["tick"]["result"] == "success"
    assert rows["nightly"]["result"] == "failed"
    assert rows["image"]["result"] == "running"
    assert rows["morning"]["result"] is None


def test_own_vault_paths_from_settings():
    s = config.Settings({"secrets": {"store": "vault:secret/apps/ops"}, "vault": {"own_paths": ["secret/x"]}})
    assert config.own_vault_paths(s) == ("secret/x", "secret/apps/ops")
    assert config.own_vault_paths(config.Settings({"secrets": {"store": "file:~/s"}})) == ()
    assert config.own_vault_paths(None) == ()
