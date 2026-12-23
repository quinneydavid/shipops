import json

import pytest

from shipops import opencode_host as oh


def test_config_reads_key_from_file_never_inline():
    cfg = json.loads(oh.opencode_config("gt8", "https://llm/v1", ["a", "b"], "b"))
    opts = cfg["provider"]["shipops"]["options"]
    assert opts["apiKey"] == "{file:~/.config/shipops/projects/gt8/llm.key}"
    assert cfg["model"] == "shipops/b" and set(cfg["provider"]["shipops"]["models"]) == {"a", "b"}
    assert cfg["share"] == "disabled"
    with pytest.raises(ValueError):
        oh.opencode_config("gt8", "u", ["a"], "zzz")


def facts(**kw):
    base = dict(path="/home/re/shipops/gt8", exists=True, is_git=True, origin="https://github.com/org/gt8.git",
                branch="main", unpushed=0, dirty=0, projects=[{"id": "p1", "path": "/home/re/shipops/gt8"}],
                workspaces=[{"id": "w1", "title": "gt8", "path": "/home/re/shipops/gt8"}])
    base.update(kw)
    return oh.Facts(**base)


def test_drift_healthy_and_problems():
    assert oh.drift(facts(), "gt8", "org/gt8") == []
    assert oh.drift(facts(exists=False), "gt8", "org/gt8") == ["folder /home/re/shipops/gt8 is missing"]
    probs = oh.drift(facts(origin="https://github.com/evil/x.git", branch="feature", unpushed=2, projects=[],
                           workspaces=[{"id": "w9", "title": "gt8", "path": "/home/re/.paseo/worktrees/gt8"}]), "gt8", "org/gt8")
    text = " | ".join(probs)
    assert "origin" in text and "branch feature" in text and "2 commit" in text and "not registered" in text and "w9" in text
    assert oh.drift(facts(branch="shipops/gt8/tyres"), "gt8", "org/gt8") == []


class FakeRunner:
    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}

    def __call__(self, cmd, stdin, timeout):
        remote = cmd[-1]
        self.calls.append((remote, stdin))
        for needle, out in self.answers.items():
            if needle in remote:
                return 0, out, ""
        return 0, "", ""


def test_put_sends_content_on_stdin_only():
    r = FakeRunner()
    h = oh.Host("opencode", runner=r)
    h.write_llm("gt8", "sk-very-secret", "https://llm/v1", ["a"], "a")
    assert all("sk-very-secret" not in remote for remote, _ in r.calls)
    assert any(stdin and "sk-very-secret" in stdin for _, stdin in r.calls)


def test_register_reuses_existing_paseo_entries():
    r = FakeRunner({"pwd": "/home/re/shipops/gt8\n",
                    "project ls": json.dumps([{"id": "p1", "path": "/home/re/shipops/gt8"}, {"id": "p0", "path": "/home/re/other"}]),
                    "workspace ls": json.dumps({"workspaces": [{"id": "w1", "path": "/home/re/shipops/gt8", "title": "gt8"}]})})
    assert oh.Host("opencode", runner=r).register("gt8") == ("p1", "w1")
    assert not any("create" in remote for remote, _ in r.calls)


def test_start_agent_uses_config_file_and_label():
    r = FakeRunner({"paseo run": json.dumps({"id": "a7"})})
    aid = oh.Host("opencode", runner=r).start_agent("gt8", "w1", "glm-5.3", "build the tyre warnings; it's fine")
    run = next(remote for remote, _ in r.calls if "paseo run" in remote)
    assert aid == "a7" and "--label shipops=gt8" in run and "OPENCODE_CONFIG=" in run and "--model shipops/glm-5.3" in run


def test_paseo_error_is_raised():
    r = FakeRunner({"project ls": json.dumps({"error": {"code": "DAEMON_NOT_RUNNING", "message": "down"}}), "pwd": "/x\n"})
    with pytest.raises(oh.HostError, match="DAEMON_NOT_RUNNING"):
        oh.Host("opencode", runner=r).register("gt8")


def test_names_and_repos_validated():
    h = oh.Host("opencode", runner=FakeRunner())
    with pytest.raises(ValueError):
        h.dir("../etc")
    with pytest.raises(ValueError):
        h.prepare_repo("gt8", "org/gt8; rm -rf ~", "n", "e")


def test_helper_derives_project_from_folder():
    s = oh.HOST_GIT_CREDENTIAL
    assert '"$HOME/shipops/"*' in s and 'shipops-gate-$name' in s and "grep -Eq" in s


def test_record_usage_writes_registry(monkeypatch, tmp_path):
    from shipops import config, hostflow, litellm, registry
    reg = registry.Registry(str(tmp_path / "r.db"))
    reg.create("gt8", owner="personal", harness="opencode", state="active")
    reg.create("cc", owner="personal", harness="claude", state="active")

    class Fake:
        def usage(self, name):
            assert name == "gt8"
            return {"alias": "shipops-gt8", "models": ["a"], "spend": 1.5, "max_budget": 20}
    monkeypatch.setattr(litellm.LiteLLM, "from_settings", classmethod(lambda cls, s: Fake()))
    hostflow.record_usage(config.Settings(raw={}, path="x"), reg)
    assert reg.get("gt8")["extra"]["llm"]["spend"] == 1.5 and "llm" not in reg.get("cc")["extra"]


def test_run_as_switches_account_without_prompt():
    from shipops.opencode_host import Host, HostError
    import pytest
    h = Host("opencode-host", run_as="alex")
    assert h.remote_command("paseo status --json") == "sudo -n -u alex -H bash -lc 'paseo status --json'"
    assert Host("opencode-host").remote_command("true") == "bash -lc true"
    with pytest.raises(HostError):
        Host("opencode-host", run_as="alex; rm -rf /")


def test_opencode_auto_mode_allows_without_asking():
    assert json.loads(oh.opencode_config("gt8", "u", ["a"], "a"))["permission"]["bash"] == "allow"
    assert json.loads(oh.opencode_config("gt8", "u", ["a"], "a", auto=False))["permission"]["bash"] == "ask"
