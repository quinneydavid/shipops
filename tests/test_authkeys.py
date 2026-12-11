import subprocess

import pytest
import yaml

from shipops import authkeys, cloudinit, settings_edit

B64 = "AAAAC3NzaC1lZDI1NTE5AAAAIExampleOnlyKeyForTestsNotARealKeyAtAll01"
B64_2 = "AAAAC3NzaC1lZDI1NTE5AAAAIE1Rm3dyQ0g9oZ4RmUG0oZ5n9u0yLpYwJbVQx4mJmCq7"
PLAIN = f"ssh-ed25519 {B64} me@laptop"
OPTS = f'from="192.0.2.5",no-agent-forwarding ssh-ed25519 {B64_2} fleet key'


@pytest.mark.parametrize("line", [PLAIN, OPTS, f"ssh-ed25519 {B64}", f'command="echo a b",restrict ssh-ed25519 {B64} x'])
def test_public_key_lines_accepted(line):
    assert authkeys.is_public_key(line)


@pytest.mark.parametrize("line", [
    "-----BEGIN OPENSSH " "PRIVATE KEY-----", f"ssh-ed25519 {B64}\nssh-ed25519 {B64}", "junk", f"ssh-dss {B64}",
    f'from="192.0.2.5 ssh-ed25519 {B64}', f"bad opt ssh-ed25519 {B64}", "ssh-ed25519 not*base64", "ssh-ed25519", "",
])
def test_bad_lines_refused(line):
    assert not authkeys.is_public_key(line)


def test_cloudinit_accepts_option_prefixed_owner_key():
    cfg = cloudinit.VmUserData(name="demo-app", ssh_public_keys=[PLAIN, OPTS], git_name="Dev", git_email="dev@example.org")
    for text in (cloudinit.render(cfg), cloudinit.render_builder([PLAIN, OPTS])):
        doc = yaml.safe_load(text.split("\n", 1)[1] if text.startswith("#cloud-config") else text)
        assert OPTS in doc["users"][0]["ssh_authorized_keys"]
    with pytest.raises(ValueError):
        cloudinit.render_builder(["-----BEGIN OPENSSH PRIVATE KEY----- x"])


def test_merge_adds_only_missing_and_keeps_existing():
    existing = f'restrict ssh-ed25519 {B64} old comment\n# mine\n'
    assert authkeys.missing(existing, [PLAIN, OPTS, OPTS]) == [OPTS]    # same key with other options/comment = present
    out = authkeys.merged(existing, [PLAIN, OPTS])
    assert out.startswith(existing) and out.endswith(f"{authkeys.MARK}\n{OPTS}\n")
    assert authkeys.merged(out, [PLAIN, OPTS]) == out                   # idempotent
    assert authkeys.merged("x", [OPTS]) == f"x\n{authkeys.MARK}\n{OPTS}\n"


def test_script_runs_against_a_home(tmp_path):
    (tmp_path / ".ssh").mkdir()
    ak = tmp_path / ".ssh/authorized_keys"
    ak.write_text(PLAIN + "\n")
    run = lambda: subprocess.run(["bash", "-c", authkeys.script([PLAIN, OPTS])], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
                                 capture_output=True, text=True, check=True).stdout
    assert "SHIPOPS-KEYS-OK 1" in run()
    assert ak.read_text() == f"{PLAIN}\n{authkeys.MARK}\n{OPTS}\n" and (ak.stat().st_mode & 0o777) == 0o600
    assert "SHIPOPS-KEYS-OK 0" in run()


class Reg:
    def __init__(self, rows):
        self.rows, self.audits, self.updates = rows, [], []

    def all(self):
        return self.rows

    def update(self, name, **kw):
        self.updates.append((name, kw))

    def audit(self, *a, **kw):
        self.audits.append(a)


class S(dict):
    def get(self, k, d=None):
        return super().get(k, d)


def test_sync_targets_vms_and_reports():
    rows = [{"name": "a", "state": "active", "ip": "192.0.2.1", "vm_ext_id": "x", "extra": {}},
            {"name": "b", "state": "active", "ip": "192.0.2.2", "extra": {"adopted": True}},
            {"name": "c", "state": "imported", "ip": None, "extra": {}},
            {"name": "d", "state": "cold", "ip": "192.0.2.4", "vm_ext_id": "y", "extra": {}}]
    reg, sent = Reg(rows), []

    def ssh(name, body, timeout, check):
        sent.append(name)
        return "SHIPOPS-KEYS-OK 2\n" if name == "a" else "Permission denied"
    res = authkeys.sync(S({"access.owner_ssh_keys": [PLAIN, "junk"]}), reg, ssh=ssh, out=lambda m: None)
    assert sent == ["a", "b"]
    assert [(r["name"], r["ok"]) for r in res] == [("a", True), ("b", False)] and "2 key(s) added" in res[0]["detail"]
    assert authkeys.sync(S({}), reg, ssh=ssh, out=lambda m: None) == []


def test_settings_page_checks_keys():
    assert settings_edit.section("vm", {"access.owner_ssh_keys": [OPTS]}, {})
    with pytest.raises(settings_edit.EditError):
        settings_edit.section("vm", {"access.owner_ssh_keys": ["junk"]}, {})
