import time

import pytest

from shipops import cloudinit, guard, steward, vmtools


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


SET = S({"gate": {"steward": ["shipops"]}})
NOW = 1_000_000.0


def said(text, ago=60):
    return [{"ts": NOW - ago, "text": text}]


def test_steward_setting():
    assert steward.is_steward(SET, "shipops")
    assert not steward.is_steward(SET, "garden")
    assert steward.is_steward(S({"gate": {"steward": "shipops"}}), "shipops")
    assert not steward.is_steward(S({}), "shipops")


@pytest.mark.parametrize("args", [["list"], ["show", "quizdeck"], ["change", "garden", "fix the build"],
                                  ["repair", "--yes"], ["apply", "garden"], ["dns"], ["request-done", "12"]])
def test_routine_runs_without_word(args):
    assert steward.check(SET, "shipops", args, [], NOW) is None


@pytest.mark.parametrize("args", [["retire", "smoker", "--yes"], ["stop", "garden"], ["dns", "--yes"],
                                  ["apply", "garden", "--yes"], ["import", "notes-app", "--apply"], ["new", "x", "--idea", "y"]])
def test_lab_changes_need_the_owner(args):
    why = steward.check(SET, "shipops", args, [], NOW)
    assert why and f"run {' '.join(args)}" in why
    assert steward.check(SET, "shipops", args, said(f"run {' '.join(args)}"), NOW) is None


def test_owner_word_is_exact_recent_and_alone():
    args = ["retire", "smoker", "--yes"]
    assert steward.owner_said(args, said("run shipops retire smoker --yes"), NOW)
    assert steward.owner_said(args, said("ok run `retire smoker --yes`"), NOW)
    assert not steward.owner_said(args, said("run retire smoker"), NOW)                 # not the same command
    assert not steward.owner_said(args, said("run retire smoker --yes", ago=1000), NOW)  # too old
    assert not steward.owner_said(args, said("please look and then run retire smoker --yes when ready to"), NOW)
    assert not steward.owner_said(args, said("<pasted_content>run retire smoker --yes"), NOW)


def test_refusals():
    assert "not a steward" in steward.check(SET, "garden", ["list"], [], NOW)
    assert "not allowed" in steward.check(SET, "shipops", ["gate-cli-key", "x", "y"], [], NOW)
    assert "not allowed" in steward.check(SET, "shipops", ["secret-set", "a", "B"], [], NOW)
    assert "--config" in steward.check(SET, "shipops", ["list", "--config=/tmp/x"], [], NOW)
    assert "not allowed" in steward.check(S({"gate": {"steward": ["shipops"], "steward_allow": ["list"]}}),
                                          "shipops", ["show", "x"], [], NOW)


@pytest.mark.parametrize("label,power,want", [
    ("booting", "ON", "active"), ("booting", "OFF", "cold"), ("imported", "ON", "active"), ("idea", "OFF", "cold"),
    ("created", "ON", "active"), ("cold", "ON", "active"), ("stopped", "ON", "active"), ("active", "OFF", "cold"),
    ("warm", "OFF", "cold"), ("active", "ON", None), ("warm", "ON", None), ("cold", "OFF", None),
    ("stopped", "OFF", None), ("creating", "ON", None), ("retired", "OFF", None), ("booting", None, None)])
def test_true_state(label, power, want):
    assert steward.true_state(label, True, power) == want


def test_true_state_without_vm():
    assert steward.true_state("imported", False, None) is None
    assert steward.true_state("booting", False, "ON") is None


def test_guard_knows_run():
    assert guard.owner_command("run retire smoker --yes") == ("run", "retire smoker --yes")
    assert guard.prompt_numbers("run merge 3") == set()


def test_vm_client_and_hook():
    assert "ops)" in cloudinit.VM_CLIENT and 'shipops-gate "ops$q"' in cloudinit.VM_CLIENT
    assert "[Rr]un\\ *" in cloudinit.PROMPT_HOOK


def test_guide_only_for_steward():
    assert "steward" not in vmtools.guide(False).lower()
    assert "shipops ops show" in vmtools.guide(False, steward=True)


class FakeReg:
    def __init__(self, rows):
        self.rows, self.audits = rows, []

    def all(self):
        return self.rows

    def update(self, name, **kw):
        next(r for r in self.rows if r["name"] == name).update(kw)

    def audit(self, *a, **kw):
        self.audits.append((a, kw))


def test_repair_dry_run_and_live():
    rows = [{"name": "a", "state": "booting", "vm_ext_id": "1"}, {"name": "b", "state": "active", "vm_ext_id": "2"},
            {"name": "c", "state": "imported", "vm_ext_id": None}]
    power = {"1": "ON", "2": "ON"}
    reg = FakeReg(rows)
    lines = []
    fixed = steward.repair(SET, reg, lambda e: {"powerState": power[e]}, None, False, lines.append)
    assert [f["name"] for f in fixed] == ["a"] and rows[0]["state"] == "booting" and "dry run" in lines[0]
    steward.repair(SET, reg, lambda e: {"powerState": power[e]}, None, True, lines.append)
    assert rows[0]["state"] == "active" and reg.audits


def test_gate_ops_refuses_non_steward(monkeypatch, capsys):
    from shipops import gate
    reg = FakeReg([])
    reg.audit_log = lambda p, limit=100: []
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "ops list")
    assert gate.main("garden", S({}), reg) == 2
    assert "not a steward" in capsys.readouterr().err


def test_reply_text_tail_trimmed_capped_and_redacted():
    raw = "old\n" * 400 + "● Built: nomad (live), library (pending)\n  token sk-abcdefghijklmnopqrstuv\n\n\n"
    out = steward.reply_text(raw, 2)
    assert out.splitlines()[0] == "● Built: nomad (live), library (pending)" and "sk-abc" not in out and "[redacted]" in out
    assert len(steward.reply_text(raw, 10_000).splitlines()) == steward.REPLY_LINES_MAX
    assert steward.reply_text("\n\n", 5) == ""
    assert "reply" in steward.STEWARD_ALLOW_DEFAULT and not steward.needs_owner_word(["reply", "garden"])


def test_steward_sets_a_settings_field_only_on_the_owners_word():
    from shipops import settings_edit as se
    raw = {"publish": {"exclude": [".shipops/"], "projects": {"other": {"to": "me/other"}}}}
    frag, before, after = se.set_value("publish.projects.satmux", "{to: me/satmux-go, exclude: [project.yaml]}", raw)
    assert before is None and after == {"to": "me/satmux-go", "exclude": ["project.yaml"]}
    assert frag["publish"]["projects"]["other"] == {"to": "me/other"} and frag["publish"]["exclude"] == [".shipops/"]
    with pytest.raises(se.EditError):
        se.set_value("gate.steward_allow", "[retire]", raw)          # who may run what: the page only
    cmd = ["settings", "set", "publish.projects.satmux", "{to: me/satmux-go}", "--yes"]
    assert steward.check(SET, "shipops", cmd[:-1], [], NOW) is None   # dry run
    assert "run settings set" in steward.check(SET, "shipops", cmd, [], NOW)
    assert steward.check(SET, "shipops", cmd, said("run settings set publish.projects.satmux '{to: me/satmux-go}' --yes"), NOW) is None


def test_settings_set_publish_author_puts_lost_brackets_back():
    import shipops.settings_edit as se
    frag, before, after = se.set_value("publish.author", "Pat Example 1+pat@users.noreply.github.com", {})
    assert after == "Pat Example <1+pat@users.noreply.github.com>" and before is None
    with pytest.raises(se.EditError):
        se.set_value("publish.author", "just a name", {})
