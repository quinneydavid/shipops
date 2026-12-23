"""No secret reaches GitHub: the pre-push hook and the merge-gate check."""
import os
import shutil
import subprocess

import pytest

from shipops import context, secretguard

FAKE_KEY = "AKIA" + "IOSFODNN7EXAMPLQ"     # an AWS-key shape, split so this file never holds one whole


def test_hook_files_and_install_in_sync():
    files = secretguard.hook_files()
    assert files[0][0].endswith("/pre-push") and all(m == "0755" for _, m, _, _ in files)
    assert any(f[0].endswith("/pre-commit") for f in files)
    assert secretguard.INSTALL in context.extra_for({"name": "shop"}, None if False else type("S", (), {"get": lambda self, k, d=None: d})())


@pytest.mark.skipif(not shutil.which("gitleaks"), reason="no gitleaks")
def test_pre_push_blocks_a_secret(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig")}
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-push").write_text(secretguard.PRE_PUSH)
    (hooks / "pre-push").chmod(0o755)
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    run = lambda *a, cwd=work: subprocess.run(a, cwd=cwd, env=env, capture_output=True, text=True)  # noqa: E731
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], env=env, check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], env=env, check=True)
    for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("core.hooksPath", str(hooks))):
        run("git", "config", k, v)
    run("git", "remote", "add", "origin", str(remote))
    (work / "ok.txt").write_text("hello\n")
    run("git", "add", "."); run("git", "commit", "-qm", "ok")
    assert run("git", "push", "-q", "origin", "main").returncode == 0
    (work / "cfg.py").write_text(f'aws_key = "{FAKE_KEY}"\n')
    run("git", "add", "."); run("git", "commit", "-qm", "oops")
    r = run("git", "push", "-q", "origin", "main")
    assert r.returncode != 0 and "push BLOCKED" in r.stderr


@pytest.mark.skipif(not shutil.which("gitleaks"), reason="no gitleaks")
def test_gate_finds_a_secret_in_added_lines():
    patch = f'@@ -0,0 +1,2 @@\n+x = 1\n+aws_key = "{FAKE_KEY}"\n'
    hits = secretguard.added_secret_hits([{"filename": "app/cfg.py", "patch": patch}])
    assert hits and hits[0].startswith("app/cfg.py:2:")
    assert secretguard.added_secret_hits([{"filename": "a.py", "patch": "@@ -1 +1 @@\n-old\n+x = 1\n"}]) == []


def test_gate_without_gitleaks_says_so():
    def run(*a, **k):
        raise FileNotFoundError
    assert "not installed" in secretguard.added_secret_hits([{"filename": "a.py", "patch": "@@ -0,0 +1 @@\n+x\n"}], run=run)[0]
