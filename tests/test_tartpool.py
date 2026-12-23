"""Launcher tart provider: clone/run/ip/delete commands, warm VMs within slots, sweep."""
import functools
import json

from shipops import registry, tartpool
from shipops.registry import Registry

POOL = {"provider": "tart", "hosts": [{"host": "mac1.example", "user": "launcher", "max_vms": 2}],
        "template": "ghcr.io/cirruslabs/macos-sequoia-xcode:16", "warm": 1, "vm": {"cpu": 4, "ram_gib": 8}}


def test_commands():
    assert tartpool.clone_cmd("img:1", "launcher-macos-3", 4, 8) == \
        "tart clone img:1 launcher-macos-3 && tart set launcher-macos-3 --cpu 4 --memory 8192"
    rc = tartpool.run_cmd("launcher-macos-3")
    assert "<string>--net-bridged=en0</string>" in rc and "launchctl bootstrap gui/$(id -u) ~/tartpool/launcher-macos-3.plist" in rc
    assert rc.startswith("launchctl print gui/$(id -u) >/dev/null 2>&1 || { echo NO-GUI; exit 0; }")
    assert tartpool.ip_cmd("x") == "tart ip --resolver=arp --wait 180 x"
    assert tartpool.parse_list(json.dumps([{"Name": "launcher-macos-3", "Source": "local"},
                                           {"Name": "my-own-vm", "Source": "local"},
                                           {"Name": "ghcr.io/x", "Source": "OCI"}])) == ["launcher-macos-3"]


class Host:
    def __init__(self):
        self.vms, self.cmds = set(), []

    def __call__(self, h, cmd, timeout=120):
        self.cmds.append(cmd)
        if cmd.startswith("tart clone"):
            self.vms.add(cmd.split()[3])
            return ""
        if "launchctl bootstrap" in cmd:
            return "STARTED"
        if cmd.startswith("tart ip"):
            return "192.0.2.50\n"
        if cmd == tartpool.LIST_CMD:
            return json.dumps([{"Name": n, "Source": "local"} for n in sorted(self.vms)])
        if "tart delete" in cmd:
            self.vms.discard(cmd.split()[2])
        return ""


def test_tick_keeps_one_warm_and_respects_slots(tmp_path):
    reg, host = registry.Registry(tmp_path / "r.db"), Host()
    tartpool.tick("macos", POOL, reg, ssh=host, out=lambda l: None)
    warm = reg.vms(states=("warm",))
    assert len(warm) == 1 and warm[0]["info"]["ip"] == "192.0.2.50" and warm[0]["name"] in host.vms
    tartpool.tick("macos", POOL, reg, ssh=host, out=lambda l: None)
    assert len(reg.vms(states=("warm",))) == 1                  # still one
    reg.vm_set(warm[0]["id"], state="running")                  # a job took it: a new warm one, then the pool is full
    tartpool.tick("macos", POOL, reg, ssh=host, out=lambda l: None)
    assert len(reg.vms(states=("warm",))) == 1 and len(host.vms) == 2
    assert tartpool.pick_host("macos", POOL, reg) is None


def test_sweep_deletes_leftovers_and_closes_gone(tmp_path):
    reg, host = registry.Registry(tmp_path / "r.db"), Host()
    host.vms.add("launcher-macos-99")                           # no record: a leftover
    vid = reg.vm_add("macos", "launcher-macos-1", host="mac1.example", state="running")   # record without a VM
    done = tartpool.sweep("macos", POOL, reg, ssh=host)
    assert "launcher-macos-99" not in host.vms and reg.vms(states=("gone",))[0]["id"] == vid
    assert any("leftover" in d for d in done)


def test_failed_create_cleans_up(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")

    def ssh(h, cmd, timeout=120):
        if "launchctl bootstrap" in cmd:
            return "nope"
        return ""
    assert tartpool.create("macos", POOL, reg, ssh=ssh) is None
    assert reg.vms(states=("failed",))


def test_template_steps_and_failure_cleanup():
    steps = tartpool.template_steps("ghcr.io/cirruslabs/macos-x-xcode:27.2", "macos-ci", "ssh-ed25519 AAA shipops-launcher")
    assert [s[0] for s in steps] == ["clone", "boot", "address", "prepare", "stop"]
    assert "tart exec macos-ci" in steps[3][1] and "PasswordAuthentication no" in steps[3][1]
    cmds = []

    def ssh(h, cmd, timeout=120):
        cmds.append(cmd)
        return "nope" if "launchctl bootstrap" in cmd else ""
    assert not tartpool.make_template({"host": "m", "user": "launcher"}, {}, "img", "macos-ci", "k", ssh=ssh, out=lambda l: None)
    assert "tart delete macos-ci" in cmds[-1]


def test_fixed_mac_slots(tmp_path):
    pool = {**POOL, "warm": 2, "hosts": [{"host": "mac1.example", "user": "launcher", "max_vms": 2,
                                          "macs": ["7e:53:68:00:00:01", "7e:53:68:00:00:02"]}]}
    from shipops import launcher
    assert launcher.check_pools({"macos": pool}) == []
    assert any("macs" in p for p in launcher.check_pools({"macos": {**pool, "hosts": [{"host": "m", "user": "u", "macs": ["XX"]}]}}))
    reg, host, macs = registry.Registry(tmp_path / "r.db"), Host(), []
    orig = host.__call__

    def ssh(h, cmd, timeout=120):
        if "macAddress" in cmd:
            macs.append(cmd.split('"macAddress":"')[1][:17])
            return "MAC-OK"
        return orig(h, cmd, timeout)
    tartpool.tick("macos", pool, reg, ssh=ssh, out=lambda l: None)
    assert macs == ["7e:53:68:00:00:01", "7e:53:68:00:00:02"]
    assert sorted(v["info"]["mac"] for v in reg.vms(states=("warm",))) == macs
    assert tartpool.pick_host("macos", pool, reg) is None


def test_no_gui_session_is_named():
    lines = []

    def ssh(h, cmd, timeout=120):
        return "NO-GUI" if "launchctl bootstrap" in cmd else ""
    assert not tartpool.make_template({"host": "m", "user": "launcher"}, {}, "img", "macos-ci", "k", ssh=ssh, out=lines.append)
    assert any("no GUI session" in l for l in lines)


def test_fv_trial_script_never_prints_secrets_and_always_cleans_up():
    s = tartpool.fv_trial_script("macos-ci", "fvtrial-1")
    lines = s.splitlines()
    assert lines[0].startswith("trap ") and "tart delete fvtrial-1" in lines[0]        # deleted whatever happens
    assert "--net-bridged" not in s                                                     # NAT: never takes a slot address
    assert "grep -vi 'recovery key'" in s and "fdesetup enable -inputplist" in s
    assert 'echo "$pw"' not in s and "password: set (not shown)" in s
    assert s.rstrip().endswith("echo TRIAL-DONE")
    assert not tartpool.NAME_RE.match("fvtrial-1")                                       # the sweep leaves it alone


def test_fv_trial_needs_a_free_slot(tmp_path):
    from shipops import registry
    reg = registry.Registry(tmp_path / "r.db")
    pool = {"provider": "tart", "template": "macos-ci", "hosts": [{"host": "mac.example", "user": "launcher", "max_vms": 1}]}
    reg.vm_add("macos", "launcher-macos-1", host="mac.example", state="running")
    said = []
    assert tartpool.fv_trial("macos", pool, reg, ssh=lambda *a, **k: "TRIAL-DONE", out=said.append) is False
    assert "no host has a free VM slot" in said[0]
    reg2 = registry.Registry(tmp_path / "r2.db")
    assert tartpool.fv_trial("macos", pool, reg2, ssh=lambda h, c, timeout=0: "x\nTRIAL-DONE", out=said.append) is True


def test_fv_trial_from_the_base_image_uses_its_known_password():
    s = tartpool.fv_trial_script("macos-ci", "fvtrial-2", from_image=True)
    assert "cirruslabs/macos" in s and 'tart clone "$img" fvtrial-2' in s and "tart clone macos-ci" not in s
    assert "pw=admin" in s and "dscl . -passwd" not in s and s.splitlines()[0].startswith("trap ")


def test_two_pools_on_one_mac_share_its_slots_macs_and_sweep(tmp_path):
    host = {"host": "mac1.example", "user": "launcher", "max_vms": 2, "macs": ["7e:53:68:00:00:01", "7e:53:68:00:00:02"]}
    ci = {"provider": "tart", "hosts": [host], "template": "macos-ci", "warm": 0}
    clean = {**ci, "template": "macos-clean", "filevault": True, "job_user": "job"}
    reg = registry.Registry(tmp_path / "r.db")
    a = reg.vm_add("macos", "launcher-macos-1", host="mac1.example", state="running")
    reg.vm_set(a, info={"mac": "7e:53:68:00:00:01"})
    assert tartpool.free_mac("macos-clean", host, reg) == "7e:53:68:00:00:02"
    b = reg.vm_add("macos-clean", "launcher-macos-clean-2", host="mac1.example", state="running")
    reg.vm_set(b, info={"mac": "7e:53:68:00:00:02"})
    assert tartpool.pick_host("macos", ci, reg) is None and tartpool.pick_host("macos-clean", clean, reg) is None
    deleted = []
    def ssh(h, c, timeout=0):
        if c == tartpool.LIST_CMD:
            return json.dumps([{"Name": "launcher-macos-1", "Source": "local"}, {"Name": "launcher-macos-clean-2", "Source": "local"}])
        deleted.append(c)
        return ""
    tartpool.sweep("macos", ci, reg, ssh)                   # the macos sweep leaves macos-clean's VM alone
    assert not any("launcher-macos-clean-2" in c for c in deleted)


def test_clean_template_keeps_a_password_given_on_stdin():
    steps = dict(tartpool.template_steps("img:1", "macos-clean", "ssh-ed25519 AAAA k", keep_password=True))
    assert steps["prepare"].startswith("tart exec -i macos-clean ") and "read -r p" in steps["prepare"]
    assert "dscl . -passwd /Users/admin admin" in steps["prepare"] and "openssl rand" not in steps["prepare"]
    plain = dict(tartpool.template_steps("img:1", "macos-ci", "k"))["prepare"]
    assert "openssl rand -hex 24" in plain and "-i " not in plain.split(" sh -c")[0]
    seen = []
    ok = tartpool.make_template({"host": "h", "user": "u"}, {}, "img:1", "macos-clean", "k",
                                ssh=lambda h, c, timeout=0, input=None: (seen.append(input), "STARTED TEMPLATE-OK 192.0.2.9")[1],
                                out=lambda *_: None, password="PW")
    assert ok and seen.count("PW\n") == 1 and seen.count(None) == 4
    assert tartpool.admin_password_name("macos-clean") == "TART_MACOS_CLEAN_ADMIN_PASSWORD"


def test_kcpassword_is_what_macos_reads():
    assert tartpool.kcpassword("admin").hex() == "1ced3f4abcbcddeaa3b91f7d"     # "admin", NUL, padding
    assert len(tartpool.kcpassword("x" * 22)) == 24 and len(tartpool.kcpassword("x" * 12)) == 24


CLEAN = {"provider": "tart", "template": "macos-clean", "filevault": True, "job_user": "job", "hosts": [{"host": "192.0.2.28", "user": "u"}]}


def _guest(answers, seen):
    def guest(pool, v, cmd, timeout=120, input=None):
        seen.append((cmd, input))
        a = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(a, Exception):
            raise a
        return a
    return guest


def test_a_clean_vm_is_warm_only_with_its_user_on_the_desktop(tmp_path):
    host = lambda h, cmd, timeout=120, input=None: "192.0.2.50\n" if cmd.startswith("tart ip") else "STARTED"   # noqa: E731
    reg, seen = Registry(tmp_path / "r.db"), []
    down = tartpool.TartError("no answer")
    quick = tartpool.desktop_login
    try:
        tartpool.desktop_login = lambda p, v, g: quick(p, v, g, sleep=lambda s: None, tries=4)
        vid = tartpool.create("macos-clean", CLEAN, reg, host, password="PW",
                              guest=_guest([down, "LOGIN-SET\n", down, "NO-DESKTOP", "DESKTOP-OK", "FileVault is On.\n"], seen))
        assert vid and reg.vms(states=("warm",))[0]["id"] == vid
        cmd, given = seen[1]
        password = given.splitlines()[0]
        assert len(password) == 22 and password not in cmd and "autoLoginUser job" in cmd and "-admin" not in cmd
        cmd, given = seen[-1]
        assert "fdesetup enable" in cmd and given == "PW\n" and "PW" not in cmd
        # no password, or FileVault stays off: never offered
        assert tartpool.create("macos-clean", CLEAN, reg, host, guest=_guest(["LOGIN-SET", "DESKTOP-OK"], seen)) is None
        assert tartpool.create("macos-clean", CLEAN, reg, host, password="PW", guest=_guest(["LOGIN-SET", "DESKTOP-OK", "FileVault is Off."], seen)) is None
        # never comes up: the VM is deleted, not offered to a job
        assert tartpool.create("macos-clean", CLEAN, reg, host, password="PW", guest=_guest(["LOGIN-SET", "NO-DESKTOP"], seen)) is None
        assert tartpool.create("macos-clean", CLEAN, reg, host, password="PW", guest=_guest(["USER-FAIL"], seen)) is None
        assert [v["state"] for v in reg.vms(limit=9)].count("failed") == 4
    finally:
        tartpool.desktop_login = quick


ENCRYPTING = "FileVault is On.\nEncryption in progress: Percent completed = 40\n"


def test_filevault_status_counts_only_without_a_progress_line():
    assert tartpool.encrypted("FileVault is On.\n")
    for said in (ENCRYPTING, "FileVault is Off.\n", "", "FileVault is On.\nDecryption in progress: Percent completed = 3"):
        assert not tartpool.encrypted(said)


def test_a_clean_vm_still_encrypting_waits_for_a_later_tick(tmp_path, monkeypatch):
    names = ["launcher-macos-clean-1"]

    def host(h, cmd, timeout=120, input=None):
        if cmd.startswith("tart ip"):
            return "192.0.2.50\n"
        return "\n".join(names) if cmd == tartpool.LIST_CMD else "STARTED"
    monkeypatch.setattr(tartpool, "parse_list", lambda out: names)
    for wait in ("desktop_login", "filevault"):              # their real waits are up to minutes
        monkeypatch.setattr(tartpool, wait, functools.partial(getattr(tartpool, wait), sleep=lambda s: None))
    reg, seen, lines = Registry(tmp_path / "r.db"), [], []

    def tick(*answers, demand=1):
        tartpool.tick("macos-clean", {**CLEAN, "warm": 0}, reg, ssh=host, out=lines.append, demand=demand, password="PW",
                      guest=_guest(list(answers), seen))
        return [(v["id"], v["state"]) for v in reg.vms(limit=9)]
    assert tick("LOGIN-SET", "DESKTOP-OK", ENCRYPTING) == [(1, "cloning")] and "still encrypting" in lines[-1]
    assert tick(ENCRYPTING) == [(1, "cloning")] and "Percent completed = 40" in lines[-1]      # no second VM for the same job
    assert tick(tartpool.TartError("no answer")) == [(1, "cloning")]
    assert tick("FileVault is On.\n") == [(1, "warm")] and "finished encrypting" in lines[-1]
    v = reg.vms()[0]
    assert v["info"]["ip"] == "192.0.2.50" and not v["info"]["encrypting"]
    # one that never finishes is thrown away
    reg.vm_set(1, state="cloning", info={**v["info"], "encrypting": True})
    late = float(v["created"]) + tartpool.FV_MAX + 1
    assert "destroyed" in tartpool.encrypting("macos-clean", CLEAN, reg, host, _guest([ENCRYPTING], seen), now=late)[0]
    assert reg.vms()[0]["state"] == "gone"
