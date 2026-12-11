"""Working / waiting agents: the hooks the onboarding step installs, the state script, and the probe's count."""
import json
import subprocess

from shipops import controller, session


def run_onboarding(home):
    subprocess.run(["bash", "-c", session.onboarding_script("demo")], check=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})


def test_hooks_installed_once_and_existing_hooks_kept(tmp_path):
    home = tmp_path / "home"; (home / ".claude").mkdir(parents=True)
    mine = {"type": "command", "command": "/usr/local/bin/shipops-log-prompt"}
    (home / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [mine]}]}, "permissions": {"deny": ["x"]}}))
    run_onboarding(home); run_onboarding(home)                       # runs before every agent start: must not pile up
    s = json.loads((home / ".claude" / "settings.json").read_text())
    assert s["permissions"] == {"deny": ["x"]}
    ups = [h["command"] for e in s["hooks"]["UserPromptSubmit"] for h in e["hooks"]]
    assert ups[0] == mine["command"] and sum("agent-state working" in c for c in ups) == 1
    for ev in ("PostToolUse", "Stop", "Notification", "SessionEnd"):
        assert len(s["hooks"][ev]) == 1
    assert s["hooks"]["Notification"][0]["matcher"] == "permission_prompt|idle_prompt"
    assert (home / ".shipops" / "agent-state").stat().st_mode & 0o111


def test_state_script_tracks_a_session(tmp_path):
    home = tmp_path / "home"; home.mkdir(); run_onboarding(home)
    st = str(home / ".shipops" / "agent-state")
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    ev = json.dumps({"session_id": "abc-123", "hook_event_name": "Stop"})
    f = home / ".shipops" / "agents" / "abc-123"
    subprocess.run([st, "waiting"], input=ev, text=True, env=env, check=True); assert f.read_text().strip() == "waiting"
    subprocess.run([st, "working"], input=ev, text=True, env=env, check=True); assert f.read_text().strip() == "working"
    subprocess.run([st, "end"], input=ev, text=True, env=env, check=True); assert not f.exists()
    # junk on stdin or an odd id never fails the hook and never writes outside the folder
    assert subprocess.run([st, "waiting"], input="not json", text=True, env=env).returncode == 0
    assert subprocess.run([st, "waiting"], input='{"session_id": "../../x"}', text=True, env=env).returncode == 0
    assert not (home / "x").exists()


def test_probe_waiting_is_capped_by_running_agents():
    p = controller.parse_probe('{"agents": 3, "waiting": 1}')
    assert (p.agents, p.waiting, p.working) == (3, 1, 2)
    p = controller.parse_probe('{"agents": 1, "waiting": 4}')          # files left by crashed sessions
    assert (p.waiting, p.working) == (1, 0)
    assert controller.parse_probe('{"agents": 2}').waiting == 0        # VMs without the hooks yet


def test_probe_command_counts_waiting_files(tmp_path):
    home = tmp_path / "home"; d = home / ".shipops" / "agents"; d.mkdir(parents=True)
    (d / "a").write_text("waiting\n"); (d / "b").write_text("working\n"); (d / "c").write_text("waiting\n")
    line = next(l for l in controller.probe_command("demo").splitlines() if l.startswith("wt="))
    out = subprocess.run(["bash", "-c", line + '\necho "$wt"'], capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"}).stdout
    assert out.strip() == "2"
