import os
import subprocess

import yaml

from shipops import cloudinit, context, registry, servermenu as sm


class S:
    def __init__(self, d):
        self.d = d

    def get(self, path, default=None):
        node = self.d
        for p in path.split("."):
            if not isinstance(node, dict) or p not in node:
                return default
            node = node[p]
        return node


STEWARD = S({"gate": {"steward": ["shipops"]}, "menu": {"firewall_file": "stacks/fw/ssh.tf", "firewall_map": "ssh_targets"}})


# --- tmux ------------------------------------------------------------------------------------------------------
def test_tmux_lines_default_and_setting():
    assert sm.tmux_lines(S({})) == sm.TMUX_DEFAULT
    assert sm.tmux_lines(S({"vm": {"tmux_conf": ["set -g mouse on", " "]}})) == ["set -g mouse on"]
    assert sm.tmux_lines(S({"vm": {"tmux_conf": []}})) == []


def test_tmux_merge_adds_only_what_is_missing_and_keeps_the_users_choice():
    assert sm.tmux_merge("", sm.TMUX_DEFAULT) == "# shipops (vm.tmux_conf)\nset -g mouse on\nset -g history-limit 50000\n"
    mine = "set-option -g mouse off\nset -g status-left 'x'"
    out = sm.tmux_merge(mine, sm.TMUX_DEFAULT)
    assert out.startswith(mine + "\n") and "mouse on" not in out and "history-limit 50000" in out
    assert sm.tmux_merge(out, sm.TMUX_DEFAULT) == out                     # idempotent
    assert sm.tmux_merge("# set -g mouse off\n", ["set -g mouse on"]).endswith("set -g mouse on\n")   # a comment is not a setting
    assert "bind-key S" not in sm.tmux_merge("bind S choose-session\n", [sm.TMUX_MENU_KEY])          # the user's key binding stays


def test_tmux_script_runs_on_a_vm(tmp_path):
    (tmp_path / ".tmux.conf").write_text("set -g mouse off\n")
    for _ in range(2):
        subprocess.run(["bash", "-c", sm.tmux_script(sm.TMUX_DEFAULT)], env={**os.environ, "HOME": str(tmp_path)}, check=True)
    assert (tmp_path / ".tmux.conf").read_text() == "set -g mouse off\n# shipops (vm.tmux_conf)\nset -g history-limit 50000\n"


def test_cloudinit_writes_tmux_conf_and_installs_fzf():
    doc = yaml.safe_load(cloudinit.render(cloudinit.VmUserData(
        name="demo", ssh_public_keys=["ssh-ed25519 AAAA x"], git_name="a", git_email="a@b", tmux_conf=["set -g mouse on"])))
    f = next(x for x in doc["write_files"] if x["path"].endswith(".tmux.conf"))
    assert f["append"] and "set -g mouse on" in f["content"] and f["owner"] == "dev:dev"
    assert "fzf" in doc["packages"]
    doc = yaml.safe_load(cloudinit.render(cloudinit.VmUserData(
        name="demo", ssh_public_keys=["ssh-ed25519 AAAA x"], git_name="a", git_email="a@b", tmux_conf=[])))
    assert not any(x["path"].endswith(".tmux.conf") for x in doc["write_files"])


# --- menu ------------------------------------------------------------------------------------------------------
def test_show_menu_only_at_an_interactive_ssh_login():
    base = {"SSH_TTY": "/dev/pts/0"}
    assert sm.show_menu(base)
    assert not sm.show_menu({})
    for k in ("TMUX", "SSH_ORIGINAL_COMMAND", "SHIPOPS_NO_TMUX", "SHIPOPS_NO_MENU"):
        assert not sm.show_menu({**base, k: "1"})


PROJECTS = [
    {"name": "shipops", "state": "active", "ip": "198.51.100.5", "vm_ext_id": "a", "extra": {"idea": "the steward"}},
    {"name": "zeta", "state": "active", "ip": "198.51.100.9", "vm_ext_id": "b", "extra": {"idea": "a\nsurvival   game"}},
    {"name": "alpha", "state": "cold", "ip": "198.18.7.4", "vm_ext_id": "c", "extra": {}},
    {"name": "adopted", "state": "active", "ip": "198.18.7.5", "extra": {"adopted": True, "ssh_user": "pi", "title": "Pi"}},
    {"name": "gone", "state": "retired", "ip": "198.51.100.7", "vm_ext_id": None, "extra": {}},
    {"name": "parked", "state": "imported", "ip": None, "extra": {}},
    {"name": "nameonly", "state": "active", "ip": None, "vm_ext_id": "d", "extra": {}},
]


def test_menu_rows_hide_self_retired_and_no_vm_and_put_off_ones_last():
    rows = sm.menu_rows(PROJECTS, "shipops")
    assert [r["name"] for r in rows] == ["adopted", "zeta", "alpha"]
    assert rows[1]["desc"] == "a survival game" and rows[2]["off"] and rows[0]["user"] == "pi" and rows[0]["desc"] == "Pi"


def test_ssh_config_per_vm_without_agent_forwarding():
    cfg = sm.ssh_config(sm.menu_rows(PROJECTS, "shipops") + [{"name": "bad name", "ip": "1.2.3.4", "user": "dev"},
                                                               {"name": "inj", "ip": "1.2.3.4\n  ProxyCommand x", "user": "dev"}])
    assert "Host zeta\n  HostName 198.51.100.9\n  User dev\n  ForwardAgent no\n  StrictHostKeyChecking accept-new" in cfg
    assert "Host adopted\n  HostName 198.18.7.5\n  User pi" in cfg
    assert "bad name" not in cfg and "ProxyCommand" not in cfg


def test_menu_data_shape():
    d = sm.menu_data(PROJECTS, "shipops")
    assert d["self"] == "shipops" and len(d["rows"]) == 3 and d["ssh_config"].startswith("# shipops server menu")


BASHRC = "echo mine\n\n# shipops: every interactive SSH login lands in the project's one tmux session.\nexec tmux\n"


def test_bashrc_block_goes_before_autotmux_replaces_in_place_and_comes_out():
    once = sm.bashrc_merge(BASHRC, sm.BASHRC_BLOCK)
    assert once.index(sm.BASHRC_BEGIN) < once.index(sm.AUTOTMUX_MARK) and once.startswith("echo mine")
    assert sm.bashrc_merge(once, sm.BASHRC_BLOCK) == once
    assert sm.bashrc_merge(once, None) == BASHRC
    assert sm.bashrc_merge("x", sm.BASHRC_BLOCK) == "x\n" + sm.BASHRC_BLOCK


def test_menu_script_is_valid_shell_and_guards_the_login():
    subprocess.run(["bash", "-n", "-c", sm.MENU_SCRIPT], check=True)
    for on in (True, False):
        subprocess.run(["bash", "-n", "-c", sm.menu_script(on)], check=True)
    assert 'exec tmux new-session -A -s "$self"' in sm.MENU_SCRIPT and "fzf" in sm.MENU_SCRIPT
    assert "connect with ssh -A" in sm.MENU_SCRIPT and "No SSH agent came with this login" in sm.MENU_SCRIPT and "unreachable" in sm.MENU_SCRIPT
    assert 'SSH_ORIGINAL_COMMAND' in sm.BASHRC_BLOCK and "detach-client -E" in sm.BASHRC_BLOCK
    assert "Include config.d/" in sm.menu_script(True) and sm.MENU_BIN not in sm.menu_script(False).split("\n")[0][:20]


def test_sync_context_installs_menu_only_on_the_steward():
    on = context.extra_for({"name": "shipops"}, STEWARD)
    off = context.extra_for({"name": "survival"}, STEWARD)
    assert "shipops-menu" in on[1] and "base64 -d" in on[1] and sm.TMUX_MENU_KEY.split()[0] in on[0]
    assert "sudo rm -f /usr/local/bin/shipops-menu" in off[1] and "base64 -d" not in off[1]
    assert context.version([], {}, on) != context.version([], {}, off)
    body = context.script([], None, None, "v1", off)
    assert body.index("tmux.conf") < body.index("context-version")


# --- firewall requests -----------------------------------------------------------------------------------------
def test_needs_rule_outside_the_steward_subnet_only():
    assert not sm.needs_rule("198.51.100.5", "198.51.100.200")
    assert sm.needs_rule("198.51.100.5", "203.0.113.1")
    assert not sm.needs_rule("198.51.100.5", "198.51.7.1", prefix=16)
    assert not sm.needs_rule(None, "203.0.113.1") and not sm.needs_rule("198.51.100.5", None) and not sm.needs_rule("x", "y")


def test_request_text_names_the_exact_line():
    w = {"file": "stacks/fw/ssh.tf", "map": "ssh_targets"}
    a = sm.request_text("add", "shipops", "arlo", "198.18.7.9", where=w)
    assert a["what"] == "allow shipops VM -> 198.18.7.9:22/tcp for arlo"
    assert a["change"] == 'add the line `arlo = "198.18.7.9"` in stacks/fw/ssh.tf map `ssh_targets`'
    assert "port 22" in a["why"]
    assert sm.request_text("remove", "shipops", "arlo", "198.18.7.9")["change"] == 'remove the line `arlo = "198.18.7.9"`'
    c = sm.request_text("change", "shipops", "arlo", "198.18.7.10", "198.18.7.9", w)
    assert c["change"].startswith('change the line `arlo = "198.18.7.9"` to `arlo = "198.18.7.10"`')


def test_file_ssh_access_add_remove_move_and_dedupe(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    reg.create("shipops", owner="personal", harness="claude", state="active", ip="198.51.100.5")
    reg.create("arlo", owner="personal", harness="claude", state="active", ip="198.18.7.9")
    assert sm.file_ssh_access(STEWARD, reg, "near", "198.51.100.50") == []            # same subnet: no rule
    assert sm.file_ssh_access(STEWARD, reg, "shipops", "198.18.8.9") == []          # the steward itself
    assert sm.file_ssh_access(S({}), reg, "arlo", "198.18.7.9") == []               # no steward
    first = sm.file_ssh_access(STEWARD, reg, "arlo", "198.18.7.9")
    assert len(first) == 1 and sm.file_ssh_access(STEWARD, reg, "arlo", "198.18.7.9") == first   # filed once
    r = reg.request_get(first[0])
    assert r["project"] == "shipops" and r["kind"] == "network" and r["for_whom"] == "operator"
    assert "ssh_targets" in r["change"]
    moved = sm.file_ssh_access(STEWARD, reg, "arlo", "198.18.7.10", "198.18.7.9")
    assert reg.request_get(moved[0])["what"].startswith("move shipops VM")
    into = sm.file_ssh_access(STEWARD, reg, "arlo", "198.51.100.77", "198.18.7.10")    # moved into the subnet: remove only
    assert [reg.request_get(i)["what"].split()[0] for i in into] == ["remove"]
    gone = sm.file_ssh_access(STEWARD, reg, "arlo", None, "198.18.7.10")
    assert "retired" in reg.request_get(gone[0])["what"]


def test_xs_project_runs_and_tops_out_at_its_burst_size():
    from shipops import cli, config

    class Sz(S):
        def sizes(self):
            return dict(config.SIZES_DEFAULT)
    base, top, name = cli._base_ceiling(Sz({"vm": {"base_size": "s"}}), "xs")
    assert base == top and name == "s"          # the provision line then says no "grows up to" (it used to print xs)
