"""Build queue: a project queues a build through the gate; each builder runs one job at a time (buildq.py)."""
import base64
import subprocess

import pytest

from shipops import buildq, config, gate, registry, settings_edit

SHA1, SHA2 = "a" * 40, "b" * 40
PY = "builds:\n  - {name: ios, builder: mac}\n  - {name: win, builder: winbox}\n"


class GH:
    org = "example-org"

    def file(self, repo, path, ref="main"):
        return PY if path == "project.yaml" else None

    def commit(self, repo, ref):
        return {"sha": {"v1.0.0": SHA1, "main": SHA2}[ref]}


@pytest.fixture
def env(tmp_path):
    r = registry.Registry(tmp_path / "r.db")
    for n in ("shop", "blog"):
        r.create(n, repo=f"example-org/{n}", ip="192.0.2.5", state="active")
    s = config.Settings(raw={"git": {"org": "example-org"}, "builders": {
        "mac": {"kind": "apple", "host": "mac.example", "user": "ci", "command": "~/ci/build {repo} {ref} {target} {mode}"},
        "winbox": {"kind": "windows", "host": "192.0.2.9", "user": "ci", "command": "C:\\ci\\build.ps1 {target}"}}})
    return r, s


def test_queue_runs_one_job_per_builder_and_tells_the_project(env, tmp_path):
    reg, s = env
    q = lambda p, *a: gate.handle(p, "build " + " ".join(a), s, reg, gh=GH())   # noqa: E731
    assert q("shop", "ios", "v1.0.0", "upload")["text"].startswith("build #1 queued on mac (next)")
    assert q("blog", "ios", "main", "check")["ahead"] == 1
    assert q("shop", "ios", "v1.0.0", "upload")["id"] == 1                       # the same job waiting is reused
    assert "no build target 'tv'" in q("shop", "tv", "main", "check")["error"]
    calls, told = [], []

    def ssh(name, b, command, stdin="", timeout=60):
        calls.append((name, command, stdin))
        if "nohup" in command:
            return "STARTED\n"
        return "shipops-result: build=261210.1405\n---\nuploading\nexit=0\n"

    buildq.tick(s, reg, lambda repo: "tok-" + repo, lambda p, t: told.append((p, t)), True, ssh=ssh, now=1000)
    assert [j["state"] for j in reg.jobs(oldest_first=True)] == ["running", "queued"]
    assert calls[0][2] == "tok-example-org/shop" and "example-org/shop.git" not in calls[0][1]   # command travels base64
    buildq.tick(s, reg, lambda repo: "tok-" + repo, lambda p, t: told.append((p, t)), True, ssh=ssh, now=1300)
    assert reg.job_get(1)["state"] == "done" and reg.job_get(1)["result"] == {"build": "261210.1405"}
    assert told[0][0] == "shop" and "passed: build=261210.1405" in told[0][1]
    assert reg.job_get(2)["state"] == "running"                                   # the next job starts once the Mac is free
    assert "[running] ios on mac (check) at main" in gate.handle("blog", "builds", s, reg)["text"]


def test_apple_scripts_start_detached_and_report(env, tmp_path):
    cmd = buildq.render_command("echo cloning {repo} {ref}; cat \"$SHIPOPS_GIT_TOKEN_FILE\"; echo; "
                                "echo shipops-result: build=7; exit 3",
                                {"repo": "https://github.com/example-org/shop.git", "ref": SHA1, "refname": "v1.0.0",
                                 "target": "ios", "mode": "check"})
    run = lambda c, stdin="": subprocess.run(["sh", "-c", c], input=stdin, capture_output=True, text=True,   # noqa: E731
                                             env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}, timeout=20).stdout
    assert "STARTED" in run(buildq.start_script("apple", 7, cmd), stdin="secret-token")
    for _ in range(50):
        poll = buildq.parse_poll(run(buildq.poll_script("apple", 7)))
        if poll["finished"]:
            break
        subprocess.run(["sleep", "0.1"])
    assert poll["exit"] == 3 and poll["result"] == {"build": "7"} and "secret-token" in poll["tail"]
    assert not (tmp_path / ".shipops-jobs" / "7.token").exists()                 # the token file goes when the job ends


def test_windows_jobs_start_in_the_users_desktop_session():
    script = base64.b64decode(buildq.start_script("windows", 7, "exit 0").split()[-1]).decode("utf-16-le")
    assert "schtasks /create /tn shipops-job-7" in script and " /it " in script and "Win32_Process" not in script
    assert "not logged in at the console" in script                    # no desktop session: fail at once, say why


def test_values_and_settings_are_checked(env):
    with pytest.raises(buildq.BuildError):
        buildq.render_command("{refname}", {"repo": "https://github.com/o/r.git", "ref": SHA1, "refname": "x;rm -rf ~",
                                            "target": "ios", "mode": "check"})
    with pytest.raises(settings_edit.EditError) as e:
        settings_edit.section("builders", {"builders": "mac: {kind: apple, host: 'a b', user: ci, command: 'x {secret}'}"}, {})
    assert "host" in str(e.value) and "placeholder secret" in str(e.value)


def test_build_log_streams_and_is_kept(env, tmp_path):
    assert buildq.fetch_script("apple", 7, 120) == 'tail -c +121 "$HOME/.shipops-jobs/7.log" 2>/dev/null | head -c 1000000'
    log = {"v": "step 1\n"}

    def ssh(name, b, cmd, stdin="", timeout=60):
        if cmd.startswith("tail -c"):
            off = int(cmd.split()[2][1:]) - 1
            return log["v"][off:]
        return "---\nstep\n"
    b = {"kind": "apple"}
    assert buildq.pull_log(ssh, "mac", b, "apple", 7) == 7
    log["v"] += "step 2 token=abc123secret\nexit=1\n"
    buildq.pull_log(ssh, "mac", b, "apple", 7)
    text = buildq.read_log(7)
    assert text.startswith("step 1\nstep 2") and "abc123secret" not in text
    msg = buildq.finished_text({"id": 7, "target": "ios", "mode": "check", "refname": "v1"}, {"exit": 1, "result": {}, "tail": ""})
    assert "step 2" in msg and "shipops build-log 7" in msg


def test_results_and_failure_excerpt_from_the_kept_log():
    log = "setup\nshipops-result: build=1.2.3\nstep a\nstep b\nERROR: link failed\nmore noise\nexit=1\n"
    assert buildq.results_from_log(log) == {"build": "1.2.3"}
    ex = buildq.failure_excerpt(log, before=2)
    assert ex[0] == "step a" and "ERROR: link failed" in ex and "exit=1" not in ex
    assert buildq.failure_excerpt("a\nb\n") == ["a", "b"]


def test_windows_job_ends_leftover_processes():
    import base64 as b64
    outer = b64.b64decode(buildq.start_script("windows", 7, "exit 0").split()[-1]).decode("utf-16-le")
    inner = b64.b64decode(outer.split("FromBase64String('")[1].split("'")[0]).decode()
    assert "Start-Process -FilePath powershell" in inner and "ended leftover processes" in inner and "Stop-Process" in inner


def test_a_waiting_build_can_be_cancelled_by_its_project_only(env):
    reg, s = env
    ask = lambda p, line: gate.handle(p, line, s, reg, gh=GH())   # noqa: E731
    ask("shop", "build ios v1.0.0 check"), ask("shop", "build ios main check")
    reg.job_set(1, state="running")
    assert "no build #2 of blog" in ask("blog", "build-cancel 2")["error"]
    assert "is running" in ask("shop", "build-cancel 1")["error"]
    assert ask("shop", "build-cancel 2")["text"] == "build #2 on mac cancelled"
    assert "is cancelled" in ask("shop", "build-cancel 2")["error"] and "usage" in ask("shop", "build-cancel")["error"]
    buildq.tick(s, reg, lambda repo: "t", lambda p, t: None, True, ssh=lambda *a, **k: "---\nexit=0\n", now=1000)
    assert [(j["id"], j["state"]) for j in reg.jobs(oldest_first=True)] == [(1, "done"), (2, "cancelled")]
