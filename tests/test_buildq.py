"""Build queue: a project queues a build through the gate; each builder runs one job at a time (buildq.py)."""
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


def test_values_and_settings_are_checked(env):
    with pytest.raises(buildq.BuildError):
        buildq.render_command("{refname}", {"repo": "https://github.com/o/r.git", "ref": SHA1, "refname": "x;rm -rf ~",
                                            "target": "ios", "mode": "check"})
    with pytest.raises(settings_edit.EditError) as e:
        settings_edit.section("builders", {"builders": "mac: {kind: apple, host: 'a b', user: ci, command: 'x {secret}'}"}, {})
    assert "host" in str(e.value) and "placeholder secret" in str(e.value)
